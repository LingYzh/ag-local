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
    if not isinstance(listeners, list) or len(listeners) not in (3, 4):
        raise ValueError("initialization requires three TCP groups and optional battle_udp")
    expected = INITIALIZATION_LISTENERS | ({"battle_udp"} if len(listeners) == 4 else set())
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
    if set(capabilities) != expected or len(set(capabilities)) != len(capabilities):
        raise ValueError("initialization listener capabilities must be sdk, gateway, and authentication")
    if len(set(ports)) != len(ports):
        raise ValueError("initialization listener ports must be unique")
    handlers = config["handlers"]
    if (not isinstance(handlers, dict) or set(handlers) != expected
            or any(not isinstance(value, list) or not value for value in handlers.values())):
        raise ValueError("initialization handlers must match the three listener groups")
    artifacts = config["artifacts"]
    if not isinstance(artifacts, dict) or not INITIALIZATION_REQUIRED_ROLES <= set(artifacts):
        raise ValueError("initialization requires schema, login_plan, seed, and content_config roles")


def _runtime_spec_shape(spec):
    return (type(spec) is dict and set(spec) == {"path", "sha256"}
            and type(spec["path"]) is str and Path(spec["path"]).is_absolute()
            and type(spec["sha256"]) is str and len(spec["sha256"]) == 64
            and all(character in "0123456789abcdef" for character in spec["sha256"]))


def _read_approved_lock(spec):
    if not _runtime_spec_shape(spec):
        raise ValueError("approved runtime lock declaration invalid")
    path = Path(spec["path"])
    if ".." in path.parts or path.resolve(strict=True) != path:
        raise ValueError("approved runtime lock path invalid")
    for item in (path, *path.parents):
        metadata = item.lstat()
        if item.is_symlink() or getattr(metadata, "st_file_attributes", 0) & 0x400:
            raise ValueError("approved runtime lock reparse point")
    with path.open("rb") as stream:
        before = os.fstat(stream.fileno())
        raw = stream.read(65537)
        after = os.fstat(stream.fileno())
    if len(raw) > 65536 or (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError("approved runtime lock size or drift invalid")
    if hashlib.sha256(raw).hexdigest() != spec["sha256"]:
        raise ValueError("approved runtime lock hash mismatch")

    def unique_pairs(rows):
        result = {}
        for key, value in rows:
            if key in result:
                raise ValueError("approved runtime lock duplicate key")
            result[key] = value
        return result

    try:
        lock = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_pairs,
                          parse_constant=lambda _value: (_ for _ in ()).throw(ValueError()))
    except (UnicodeError, json.JSONDecodeError, RecursionError, ValueError) as error:
        raise ValueError("approved runtime lock structure invalid") from error
    if (type(lock) is not dict
            or set(lock) != {"format_version", "implementation", "python", "installed_dependencies", "site_enabled"}
            or type(lock["format_version"]) is not int or lock["format_version"] != 1
            or type(lock["implementation"]) is not str or not lock["implementation"]
            or type(lock["python"]) is not str or not lock["python"]
            or lock["installed_dependencies"] != [] or type(lock["installed_dependencies"]) is not list
            or lock["site_enabled"] is not False):
        raise ValueError("approved runtime lock structure invalid")
    return raw


def _approved_runtime_snapshot(runtime, executable):
    required = {"executable", "base_prefix", "search_paths", "files", "lock"}
    if type(runtime) is not dict or set(runtime) != required:
        raise ValueError("approved runtime declaration invalid")
    if not _runtime_spec_shape(runtime["executable"]) or runtime["executable"] != executable:
        raise ValueError("approved interpreter declaration mismatch")
    base_prefix = runtime["base_prefix"]
    if type(base_prefix) is not str or not Path(base_prefix).is_absolute() or ".." in Path(base_prefix).parts:
        raise ValueError("approved runtime base prefix invalid")
    base = Path(base_prefix)
    if str(base) != base_prefix or base.resolve(strict=True) != base or not base.is_dir():
        raise ValueError("approved runtime base prefix invalid")

    search_paths = runtime["search_paths"]
    if (type(search_paths) is not list or not search_paths
            or any(type(path) is not str or not Path(path).is_absolute()
                   or ".." in Path(path).parts or str(Path(path)) != path
                   or not Path(path).is_relative_to(base)
                   for path in search_paths)
            or len(set(search_paths)) != len(search_paths)):
        raise ValueError("approved runtime search paths invalid")

    files = runtime["files"]
    if type(files) is not list or not files:
        raise ValueError("approved runtime file list invalid")
    file_paths = []
    for row in files:
        if not _runtime_spec_shape(row):
            raise ValueError("approved runtime file declaration invalid")
        path = Path(row["path"])
        if ".." in path.parts or str(path) != row["path"] or not path.is_relative_to(base):
            raise ValueError("approved runtime file path invalid")
        file_paths.append(row["path"])
    if file_paths != sorted(file_paths) or len(set(file_paths)) != len(file_paths):
        raise ValueError("approved runtime file list order invalid")

    lock_raw = _read_approved_lock(runtime["lock"])
    return base_prefix, list(search_paths), [dict(row) for row in files], lock_raw


def build(config: dict, interpreter: Path, expected_interpreter_sha256: str,
          output: Path, cwd: Path, *, approved_runtime=None):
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
    if approved_runtime is not None:
        base_prefix, search_paths, runtime_files, lock_raw = _approved_runtime_snapshot(
            approved_runtime, executable)
    if output.exists() or not cwd.is_dir():
        raise ValueError("output must be new and cwd must exist")
    cwd = cwd.resolve(strict=True)
    output.mkdir(parents=True, exist_ok=False)
    temp = output / "temp"
    temp.mkdir()
    environment = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR") if key in os.environ}
    environment.update(TEMP=str(temp.resolve()), TMP=str(temp.resolve()))
    if approved_runtime is None:
        query = ('import sys,platform,json; print(json.dumps({"base":sys.base_prefix,"paths":sys.path,'
                 '"python":platform.python_version(),"implementation":platform.python_implementation()}))')
        # This read-only probe must not inherit a controller's private input pipe.
        # On Windows a concurrent stdin reader can otherwise block its child startup.
        probe = subprocess.run([executable["path"], "-I", "-S", "-B", "-c", query], stdin=subprocess.DEVNULL, env=environment,
                               cwd=cwd, capture_output=True, text=True, check=True, timeout=20)
        observed = json.loads(probe.stdout)
        base = Path(observed["base"]).resolve(strict=True)
        base_prefix = str(base)
        search_paths = observed["paths"]
        lock = {"format_version": 1, "implementation": observed["implementation"],
                "python": observed["python"], "installed_dependencies": [], "site_enabled": False}
        lock_text = json.dumps(lock, indent=2) + "\n"
        lock_raw = lock_text.replace("\n", os.linesep).encode("utf-8")
    else:
        base = Path(base_prefix)
    lock_path = output / "runtime-lock.json"
    lock_path.write_bytes(lock_raw)
    enabled = {row["capability"] for row in config["listeners"]}
    if phase != INITIALIZATION_PHASE and phase not in enabled:
        raise ValueError("selected phase has no declared listener")
    if approved_runtime is None:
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
        "format_version": (3 if "battle_udp" in enabled else 2) if phase == INITIALIZATION_PHASE else 1, "phase": phase,
        "disabled_phases": (["hall"] if phase == INITIALIZATION_PHASE else
                            [p for p in ("sdk", "gateway", "authentication", "initialization", "hall") if p not in enabled]),
        "listeners": config["listeners"], "handlers": config["handlers"], "entry": config["entry"],
        "required_roles": list(config["artifacts"]),
        "artifacts": {name: file_spec(path) for name, path in config["artifacts"].items()},
        "modules": {name: file_spec(path) for name, path in config["modules"].items()},
        "runtime": {"executable": executable, "base_prefix": base_prefix,
                    "search_paths": search_paths, "files": sorted(runtime_files, key=lambda r: r["path"]),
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
