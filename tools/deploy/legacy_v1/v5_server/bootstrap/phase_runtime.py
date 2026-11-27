"""Admission before any business import or listener, for isolated phase trials.

Invoke this trusted entry with -I -S -B and an externally pinned manifest hash.
Business sources and data are read once, checked, and consumed from those bytes.
No site packages are enabled: these phases intentionally use the stdlib only.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.abc
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import stat
import sys
from types import MappingProxyType


class AdmissionError(ValueError):
    pass


MAX_MANIFEST = 16 * 1024 * 1024
MAX_ARTIFACT = 32 * 1024 * 1024
PHASES = ("sdk", "gateway", "authentication", "initialization", "hall")
LEGACY_PHASES = ("sdk", "gateway", "authentication")
INITIALIZATION_ENABLED_PHASES = ("sdk", "gateway", "authentication", "initialization")
INITIALIZATION_REQUIRED_ROLES = frozenset({"schema", "login_plan", "seed", "content_config"})
CAPABILITIES = {"sdk": {"sdk"}, "gateway": {"sdk", "gateway"},
                "authentication": {"sdk", "gateway", "authentication"},
                "initialization": {"sdk", "gateway", "authentication"}}


def _pairs(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise AdmissionError("DUPLICATE_KEY")
        value[key] = item
    return value


def _json(raw):
    try:
        return json.loads(raw, object_pairs_hook=_pairs,
                          parse_constant=lambda _: (_ for _ in ()).throw(AdmissionError("JSON_NUMBER")))
    except (ValueError, UnicodeError, RecursionError):
        raise AdmissionError("JSON_INVALID") from None


def _canonical(path):
    value = Path(path)
    if not value.is_absolute() or value.resolve(strict=True) != value:
        raise AdmissionError("NON_CANONICAL_PATH")
    for parent in (value, *value.parents):
        st = parent.lstat()
        if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & 0x400:
            raise AdmissionError("REPARSE_PATH")
    return value


def _verified(spec, max_bytes=MAX_ARTIFACT, capture=True):
    if set(spec) != {"path", "sha256"} or not re.fullmatch(r"[0-9a-f]{64}", spec["sha256"]):
        raise AdmissionError("FILE_DECLARATION")
    path = _canonical(spec["path"])
    initial = path.stat()
    if not stat.S_ISREG(initial.st_mode) or initial.st_size > max_bytes:
        raise AdmissionError("FILE_LIMIT")
    digest = hashlib.sha256()
    chunks = []
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        if (initial.st_dev, initial.st_ino) != (opened.st_dev, opened.st_ino):
            raise AdmissionError("FILE_CHANGED")
        total = 0
        while chunk := stream.read(1024 * 1024):
            total += len(chunk)
            if total > max_bytes:
                raise AdmissionError("FILE_LIMIT")
            digest.update(chunk)
            if capture:
                chunks.append(chunk)
        after = os.fstat(stream.fileno())
    final = path.stat()
    identity = lambda st: (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)
    # Windows 3.14 path stat's deprecated ctime is creation time; fstat's is
    # change time. Compare each source to itself, and shared identity across them.
    if (identity(initial) != identity(after) or identity(initial) != identity(final)
            or initial.st_ctime_ns != final.st_ctime_ns or opened.st_ctime_ns != after.st_ctime_ns
            or total != initial.st_size):
        raise AdmissionError("FILE_CHANGED")
    if digest.hexdigest() != spec["sha256"]:
        raise AdmissionError("FILE_HASH_MISMATCH")
    return b"".join(chunks) if capture else None


class VerifiedFinder(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def __init__(self, sources):
        self.sources = sources

    def find_spec(self, fullname, path=None, target=None):
        if fullname in self.sources:
            return importlib.util.spec_from_loader(fullname, self,
                                                  is_package=self.sources[fullname][2])
        if fullname == "v5_server" or fullname.startswith("v5_server."):
            raise AdmissionError("UNDECLARED_MODULE")
        return None

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        raw, filename, package = self.sources[module.__name__]
        module.__file__ = filename
        module.__spec__.origin = filename
        if package:
            module.__path__ = []
        exec(compile(raw, filename, "exec", dont_inherit=True), module.__dict__)


def admit(raw: bytes, expected_sha256: str):
    if len(raw) > MAX_MANIFEST or hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise AdmissionError("MANIFEST_HASH_MISMATCH")
    manifest = _json(raw)
    if not isinstance(manifest, dict):
        raise AdmissionError("PHASE_CONTRACT_VERSION")
    required = {"format_version", "phase", "disabled_phases", "listeners", "handlers", "required_roles",
                "artifacts", "entry", "modules", "runtime", "environment", "cwd", "bootstrap"}
    format_version = manifest.get("format_version")
    if format_version == 1:
        if set(manifest) != required:
            raise AdmissionError("PHASE_CONTRACT_VERSION")
    elif type(format_version) is int and format_version in (2, 3):
        if set(manifest) != required | {"enabled_phases"}:
            raise AdmissionError("PHASE_CONTRACT_VERSION")
    else:
        raise AdmissionError("PHASE_CONTRACT_VERSION")
    phase = manifest["phase"]
    if phase not in CAPABILITIES or (format_version == 1 and phase not in LEGACY_PHASES):
        raise AdmissionError("PHASE_UNSUPPORTED")
    if format_version == 1:
        enabled = {row["capability"] for row in manifest["listeners"]}
        if phase not in enabled or not enabled <= CAPABILITIES[phase]:
            raise AdmissionError("PHASE_CAPABILITY_MISMATCH")
        if set(manifest["disabled_phases"]) != set(PHASES) - enabled:
            raise AdmissionError("DISABLED_PHASES_INVALID")
    else:
        if phase != "initialization":
            raise AdmissionError("PHASE_UNSUPPORTED")
        if manifest["enabled_phases"] != list(INITIALIZATION_ENABLED_PHASES):
            raise AdmissionError("ENABLED_PHASES_INVALID")
        if manifest["disabled_phases"] != ["hall"]:
            raise AdmissionError("DISABLED_PHASES_INVALID")
        listener_rows = manifest["listeners"]
        if not isinstance(listener_rows, list) or any(not isinstance(row, dict) for row in listener_rows):
            raise AdmissionError("PHASE_CAPABILITY_MISMATCH")
        capabilities = [row.get("capability") for row in listener_rows]
        enabled = set(capabilities)
        expected_capabilities = CAPABILITIES[phase] | ({"battle_udp"} if format_version == 3 else set())
        if (len(listener_rows) != len(expected_capabilities)
                or len(enabled) != len(capabilities) or enabled != expected_capabilities):
            raise AdmissionError("PHASE_CAPABILITY_MISMATCH")
    if (not sys.flags.isolated or not sys.flags.no_site or not sys.flags.dont_write_bytecode
            or "site" in sys.modules):
        raise AdmissionError("ISOLATION_FLAGS")
    if str(Path.cwd().resolve()) != manifest["cwd"]:
        raise AdmissionError("CWD_MISMATCH")
    _canonical(manifest["cwd"])
    actual_env = {key.upper(): value for key, value in os.environ.items()}
    if actual_env != manifest["environment"]:
        raise AdmissionError("ENVIRONMENT_MISMATCH")
    runtime = manifest["runtime"]
    if set(runtime) != {"executable", "base_prefix", "search_paths", "files", "lock"}:
        raise AdmissionError("RUNTIME_DECLARATION")
    if str(Path(sys.executable).resolve()) != runtime["executable"]["path"]:
        raise AdmissionError("INTERPRETER_ORIGIN")
    _verified(runtime["executable"], capture=False)
    base = _canonical(runtime["base_prefix"])
    if str(Path(sys.base_prefix).resolve()) != str(base) or sys.path != runtime["search_paths"]:
        raise AdmissionError("MODULE_PATH_MISMATCH")
    for path in sys.path:
        if not Path(path).is_relative_to(base):
            raise AdmissionError("MODULE_PATH_ESCAPE")
    expected_runtime = {row["path"] for row in runtime["files"]}
    actual_runtime = set()
    def traversal_error(error):
        raise AdmissionError("RUNTIME_TRAVERSAL") from error
    for directory, dirs, files in os.walk(base, followlinks=False, onerror=traversal_error):
        _canonical(directory)
        for child in dirs:
            _canonical(Path(directory) / child)
        for child in files:
            actual_runtime.add(str(_canonical(Path(directory) / child)))
    if actual_runtime != expected_runtime or len(expected_runtime) != len(runtime["files"]):
        raise AdmissionError("RUNTIME_FILE_SET")
    for row in runtime["files"]:
        _verified(row, max_bytes=512 * 1024 * 1024, capture=False)
    lock = _json(_verified(runtime["lock"]))
    if lock != {"format_version": 1, "implementation": platform.python_implementation(),
                "python": platform.python_version(), "installed_dependencies": [], "site_enabled": False}:
        raise AdmissionError("RUNTIME_LOCK_MISMATCH")
    bootstrap = _canonical(manifest["bootstrap"]["path"])
    if bootstrap != Path(__file__).resolve():
        raise AdmissionError("BOOTSTRAP_ORIGIN")
    _verified(manifest["bootstrap"])
    # Reject preloaded third-party origins even if a custom caller somehow enabled them.
    for module in tuple(sys.modules.values()):
        filename = getattr(module, "__file__", None)
        if filename and module.__name__ != __name__ and not Path(filename).is_relative_to(base):
            raise AdmissionError("PRELOADED_MODULE_ORIGIN")
    modules = manifest["modules"]
    if not isinstance(modules, dict) or not modules or manifest["entry"] not in modules:
        raise AdmissionError("ENTRY_MISSING")
    sources = {}
    for name, spec in modules.items():
        if not re.fullmatch(r"v5_server(?:\.[A-Za-z_]\w*)*", name) or name in sys.modules:
            raise AdmissionError("MODULE_DECLARATION")
        data = _verified(spec)
        package = Path(spec["path"]).name == "__init__.py"
        sources[name] = (data, spec["path"], package)
        parent = name.rpartition(".")[0]
        if parent and parent not in modules:
            raise AdmissionError("PACKAGE_UNDECLARED")
    roles = manifest["required_roles"]
    if not isinstance(roles, list) or len(set(roles)) != len(roles) or set(roles) != set(manifest["artifacts"]):
        raise AdmissionError("ARTIFACT_ROLE_SET")
    if phase != "sdk" and "schema" not in roles:
        raise AdmissionError("SCHEMA_ROLE_REQUIRED")
    if format_version == 1 and {"login_plan", "seed"} & set(roles):
        raise AdmissionError("LATER_STAGE_ARTIFACT")
    if format_version in (2, 3) and not INITIALIZATION_REQUIRED_ROLES <= set(roles):
        raise AdmissionError("INITIALIZATION_ROLES_REQUIRED")
    artifacts = {name: _verified(spec) for name, spec in manifest["artifacts"].items()}
    listener_names = set()
    for row in manifest["listeners"]:
        if (set(row) != {"capability", "address", "port"} or row["capability"] not in enabled
                or row["capability"] in listener_names or row["address"] != "127.0.0.1"
                or type(row["port"]) is not int or not 1 <= row["port"] <= 65535):
            raise AdmissionError("LISTENER_DECLARATION")
        listener_names.add(row["capability"])
    if len({r["port"] for r in manifest["listeners"]}) != len(manifest["listeners"]):
        raise AdmissionError("LISTENER_PORT_COLLISION")
    handlers = manifest["handlers"]
    if set(handlers) != listener_names or any(not isinstance(v, list) or not v for v in handlers.values()):
        raise AdmissionError("HANDLER_DECLARATION")
    return manifest, VerifiedFinder(MappingProxyType(sources)), MappingProxyType(artifacts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--instance-id", required=True)
    args = parser.parse_args()
    try:
        # Bound the manifest before JSON parsing, independently from its digest.
        with args.manifest.open("rb") as stream:
            raw = stream.read(MAX_MANIFEST + 1)
        manifest, finder, artifacts = admit(raw, args.manifest_sha256)
        sys.meta_path.insert(0, finder)
        entry = __import__(manifest["entry"], fromlist=["run"])
        context = {"manifest": manifest, "artifacts": artifacts, "instance_id": args.instance_id,
                   "manifest_sha256": args.manifest_sha256, "hall_passed": False}
        return entry.run(context)
    except (AdmissionError, OSError, KeyError, TypeError, ValueError) as error:
        # No raw paths, environment values or payloads in public diagnostics.
        code = str(error) if isinstance(error, AdmissionError) else "ADMISSION_INVALID"
        print(json.dumps({"event": "admission_failed", "code": code}), file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
