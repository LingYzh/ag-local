"""Snapshot an explicitly selected stdlib-only trial into a new pinned manifest.

The generated manifest is a reviewable declaration, not business acceptance.
The trusted phase_runtime entry rechecks it before importing the selected code.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[2]
LEGACY_PHASES = {"sdk", "gateway", "authentication"}
INITIALIZATION_PHASE = "initialization"
INITIALIZATION_ENABLED_PHASES = ["sdk", "gateway", "authentication", "initialization"]
INITIALIZATION_LISTENERS = {"sdk", "gateway", "authentication"}
INITIALIZATION_REQUIRED_ROLES = {"schema", "login_plan", "seed", "content_config"}


def file_spec(path):
    path = Path(path).resolve(strict=True)
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return {"path": str(path), "sha256": digest.hexdigest()}


def _validate_initialization_config(config):
    listeners = config["listeners"]
    if not isinstance(listeners, list) or len(listeners) != len(INITIALIZATION_LISTENERS):
        raise ValueError("initialization requires exactly three listener groups")
    capabilities = []
    ports = []
    for row in listeners:
        if not isinstance(row, dict) or set(row) != {"capability", "address", "port"}:
            raise ValueError("invalid initialization listener declaration")
        capability = row["capability"]
        port = row["port"]
        if (not isinstance(capability, str) or row["address"] != "127.0.0.1"
                or type(port) is not int or not 1 <= port <= 65535):
            raise ValueError("initialization listeners must use unique loopback ports")
        capabilities.append(capability)
        ports.append(port)
    if set(capabilities) != INITIALIZATION_LISTENERS or len(set(capabilities)) != len(capabilities):
        raise ValueError("initialization listener capabilities must be sdk, gateway, and authentication")
    if len(set(ports)) != len(ports):
        raise ValueError("initialization listener ports must be unique")
    handlers = config["handlers"]
    if (not isinstance(handlers, dict) or set(handlers) != INITIALIZATION_LISTENERS
            or any(not isinstance(value, list) or not value for value in handlers.values())):
        raise ValueError("initialization handlers must match the three listener groups")
    artifacts = config["artifacts"]
    if not isinstance(artifacts, dict) or not INITIALIZATION_REQUIRED_ROLES <= set(artifacts):
        raise ValueError("initialization requires schema, login_plan, seed, and content_config roles")


def build(config: dict, interpreter: Path, expected_interpreter_sha256: str,
          output: Path, cwd: Path):
    if set(config) != {"phase", "entry", "modules", "artifacts", "listeners", "handlers"}:
        raise ValueError("config requires exact phase, entry, modules, artifacts, listeners, handlers")
    phase = config["phase"]
    if phase not in LEGACY_PHASES | {INITIALIZATION_PHASE}:
        raise ValueError("phase is not implemented by this contract version")
    if phase == INITIALIZATION_PHASE:
        _validate_initialization_config(config)
    executable = file_spec(interpreter)
    if executable["sha256"] != expected_interpreter_sha256:
        raise ValueError("interpreter hash mismatch")
    if output.exists() or not cwd.is_dir():
        raise ValueError("output must be new and cwd must exist")
    cwd = cwd.resolve(strict=True)
    output.mkdir(parents=True, exist_ok=False)
    temp = output / "temp"
    temp.mkdir()
    environment = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR") if key in os.environ}
    environment.update(TEMP=str(temp.resolve()), TMP=str(temp.resolve()))
    query = ('import sys,platform,json; print(json.dumps({"base":sys.base_prefix,"paths":sys.path,'
             '"python":platform.python_version(),"implementation":platform.python_implementation()}))')
    # This read-only probe must not inherit a controller's private input pipe.
    # On Windows a concurrent stdin reader can otherwise block its child startup.
    probe = subprocess.run([executable["path"], "-I", "-S", "-B", "-c", query], stdin=subprocess.DEVNULL, env=environment,
                           cwd=cwd, capture_output=True, text=True, check=True, timeout=20)
    observed = json.loads(probe.stdout)
    base = Path(observed["base"]).resolve(strict=True)
    lock = {"format_version": 1, "implementation": observed["implementation"],
            "python": observed["python"], "installed_dependencies": [], "site_enabled": False}
    lock_path = output / "runtime-lock.json"
    lock_path.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
    enabled = {row["capability"] for row in config["listeners"]}
    if phase != INITIALIZATION_PHASE and phase not in enabled:
        raise ValueError("selected phase has no declared listener")
    runtime_files = []
    def traversal_error(error):
        raise error
    for directory, dirs, files in os.walk(base, followlinks=False, onerror=traversal_error):
        for child in [*dirs, *files]:
            path = Path(directory) / child
            if path.is_symlink() or getattr(path.lstat(), "st_file_attributes", 0) & 0x400:
                raise ValueError("runtime reparse point")
        runtime_files.extend(file_spec(Path(directory) / child) for child in files)
    manifest = {
        "format_version": 2 if phase == INITIALIZATION_PHASE else 1, "phase": phase,
        "disabled_phases": (["hall"] if phase == INITIALIZATION_PHASE else
                            [p for p in ("sdk", "gateway", "authentication", "initialization", "hall") if p not in enabled]),
        "listeners": config["listeners"], "handlers": config["handlers"], "entry": config["entry"],
        "required_roles": list(config["artifacts"]),
        "artifacts": {name: file_spec(path) for name, path in config["artifacts"].items()},
        "modules": {name: file_spec(path) for name, path in config["modules"].items()},
        "runtime": {"executable": executable, "base_prefix": str(base),
                    "search_paths": observed["paths"], "files": sorted(runtime_files, key=lambda r: r["path"]),
                    "lock": file_spec(lock_path)},
        "environment": environment, "cwd": str(cwd),
        "bootstrap": file_spec(ROOT / "v5_server/bootstrap/phase_runtime.py")}
    if phase == INITIALIZATION_PHASE:
        manifest["enabled_phases"] = INITIALIZATION_ENABLED_PHASES
    manifest_path = output / "phase-manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return file_spec(manifest_path), environment


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--python", required=True, type=Path)
    parser.add_argument("--python-sha256", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--cwd", required=True, type=Path)
    args = parser.parse_args()
    if any(not p.is_absolute() for p in (args.config, args.python, args.output, args.cwd)):
        parser.error("all paths must be absolute")
    try:
        config = json.loads(args.config.read_bytes())
        manifest, _ = build(config, args.python, args.python_sha256, args.output, args.cwd)
        print(json.dumps(manifest))
        return 0
    except (ValueError, OSError, subprocess.SubprocessError):
        print("Phase snapshot failed; no service was started.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
