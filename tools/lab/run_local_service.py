"""Run the approved local game service in a user-owned terminal.

The approval is data, never a script. Each start builds a fresh manifest, checks
it against the approved runtime, then installs the client binding after owned
READY/status/HTTP health. Only the existing private control pipe can stop it.
"""
from __future__ import annotations

import argparse
from collections import deque
from contextlib import ExitStack, contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import http.client
import json
import math
import types
import os
from pathlib import Path
import queue
import re
import signal
import socket
import subprocess
import sys
import threading
import time
import uuid


ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(r"D:\ag-local-lab\data\5.3.1-307-321")
PRIVATE_ROOT = ROOT / "qa/h05/local-token-login-20261014-a"
MAX_PROFILE_BYTES = 128 * 1024
MAX_MANIFEST_BYTES = 16 * 1024 * 1024
MAX_STORE_BYTES = 256 * 1024
MODE = "tls-local-initialization"
CAPABILITIES = ["authentication", "battle_udp", "gateway", "sdk"]
HEALTH_ROLES = {
    "local_sdk_cache_seed": "local_sdk_cache_seed_sha256",
    "sdk_token_response": "sdk_token_response_sha256",
    "local_mix_identity": "local_mix_identity_sha256",
    "local_session_config": "local_session_config_sha256",
    "schema": "schema_sha256",
    "voice_package_list": "voice_package_list_sha256",
    "voice_hash_ja": "voice_hash_ja_sha256",
    "voice_hash_zh": "voice_hash_zh_sha256",
    "content_config": "content_config_sha256", "seed": "seed_sha256",
    "login_plan": "login_plan_sha256", "settings_store_config": "settings_store_config_sha256",
    "navigation_catalog": "navigation_catalog_sha256", "progression_catalog": "progression_catalog_sha256",
}
PROFILE_FIELDS = {
    "format_version", "python", "approved_manifest", "client_plan_template",
    "launch_files", "guard_hashes", "data_root", "store_path", "ttl_seconds",
}
LAUNCH_PATHS = (
    "tools/lab/run_local_service.py", "tools/lab/local_service_binding.py",
    "tools/lab/run_sdk_initialization_login.py", "tools/runtime/build_phase_manifest.py",
    "tools/lab/start-local-service.ps1", "tools/lab/start-client-initialization-login.ps1",
    "Start-Local-Service.bat",
)
V2_LAUNCH_PATHS = LAUNCH_PATHS + (
    "tools/lab/deployment_instance.py", "tools/lab/deployment-instance.ps1",
    "tools/lab/deployment-client-verification.ps1",
    "tools/lab/client-network-guard.ps1",
)
V3_LAUNCH_PATHS = V2_LAUNCH_PATHS + (
    "tools/lab/current_user_client.py", "tools/lab/current_user_runtime.py",
    "tools/lab/start-current-user-client.ps1", "tools/lab/login_state_policy.py",
)
V4_LAUNCH_PATHS = V3_LAUNCH_PATHS + ("tools/deploy/save_storage.py",)
DATA_GUARD_NAMES = {
    "SDK-cache-ownership.json", "local-sdk-cache-seed.json", "local-initialization-session.json",
    "local-hall-seed-v5.json", "h07-content-config-v5.json", "sdk-initialization-login-config.json",
}
_HASH = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\Z", re.ASCII)
_DIAGNOSTIC_CODE = re.compile(r"[a-zA-Z][a-zA-Z0-9_-]{0,127}\Z", re.ASCII)
MAX_CONTROL_BYTES = 64 * 1024
# Catalog replies are larger than commands. Keep the input boundary unchanged.
MAX_CONTROL_RESPONSE_BYTES = 1024 * 1024
MAX_SERVICE_EVENT_LOG_BYTES = 16 * 1024 * 1024
SERVICE_EVENT_LOG_BACKUPS = 3
SERVICE_EVENT_LOG_RETRY_INITIAL_SECONDS = 1.0
SERVICE_EVENT_LOG_RETRY_MAX_SECONDS = 30.0
STARTUP_TIMING_STAGES = ("load_profile", "prepare", "phase_start", "health", "binding", "preview", "total")


class ServiceError(RuntimeError):
    """Fixed metadata only; private inputs never become terminal errors."""


def _fail(code):
    raise ServiceError(code)


def _pairs(rows):
    result = {}
    for key, value in rows:
        if key in result:
            _fail("duplicate-json-key")
        result[key] = value
    return result


def _json(raw):
    try:
        return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_pairs,
                          parse_constant=lambda _value: _fail("invalid-json-number"))
    except (UnicodeError, ValueError, RecursionError):
        _fail("invalid-json")


def _verified_pre_listener_rejection(raw, instance, phase):
    if not raw.endswith(b"\n") or raw.count(b"\n") != 1:
        return False
    try:
        value = _json(raw)
    except ServiceError:
        return False
    if value == {"event": "admission_failed", "code": "MODULE_PATH_MISMATCH"}:
        return True
    if (type(value) is not dict or set(value) != {"event", "instance", "phase", "code"}
            or value.get("event") != "phase_rejected" or value.get("instance") != instance
            or value.get("phase") != phase):
        return False
    code = value.get("code")
    return (type(code) is str and 1 <= len(code) <= 128
            and re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", code) is not None)


def _plain(path, *, directory=False):
    path = Path(path)
    if (not path.is_absolute() or ".." in path.parts
            or (os.name == "nt" and str(path).startswith(("\\\\", "//")))):
        _fail("noncanonical-path")
    try:
        for item in (path, *path.parents):
            metadata = item.lstat()
            if item.is_symlink() or getattr(metadata, "st_file_attributes", 0) & 0x400:
                _fail("reparse-path")
        if path.resolve(strict=True) != path or (not path.is_dir() if directory else not path.is_file()):
            _fail("noncanonical-path")
    except OSError:
        _fail("input-unavailable")
    return path


def _read(path, limit=MAX_MANIFEST_BYTES):
    path = _plain(path)
    with path.open("rb") as stream:
        before = os.fstat(stream.fileno())
        if before.st_size < 0 or before.st_size > limit:
            _fail("input-size-or-drift")
        # Avoid reserving the whole admission limit for every small source.
        # Read one extra byte to detect growth, and retain the metadata check.
        raw = stream.read(before.st_size + 1)
        after = os.fstat(stream.fileno())
    if len(raw) != before.st_size or (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        _fail("input-size-or-drift")
    return raw


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


class DesktopControl:
    """A separate, bounded protocol on this controller's owned parent pipe."""

    def __init__(self, owner, input_stream=None, output_stream=None):
        if type(owner) is not str or not _UUID.fullmatch(owner):
            _fail("desktop-owner-invalid")
        self.owner = owner
        # The controller protocol is UTF-8 JSON bytes. Avoid decoding through
        # sys.stdin's locale-dependent text wrapper (CP936 on some Windows hosts).
        buffered = getattr(sys.stdin, "buffer", sys.stdin)
        self.input = input_stream if input_stream is not None else getattr(buffered, "raw", buffered)
        self.output = output_stream if output_stream is not None else sys.stdout
        self.requests = queue.Queue(maxsize=32)
        self.closed = False
        self.error = False
        self.output_closed = False
        self._seen = set()
        self._seen_order = deque()
        self._reader = None

    def start(self):
        self._reader = threading.Thread(target=self._read_requests, daemon=True)
        self._reader.start()

    def wait_for_reader(self):
        if self._reader is not None:
            self._reader.join(timeout=2)

    def _read_requests(self):
        try:
            while True:
                line = self.input.readline(MAX_CONTROL_BYTES + 1)
                if not line:
                    return
                if isinstance(line, str):
                    raw = line.encode("utf-8", errors="strict")
                    terminated = line.endswith("\n")
                elif isinstance(line, (bytes, bytearray, memoryview)):
                    raw = bytes(line)
                    terminated = raw.endswith(b"\n")
                else:
                    _fail("desktop-control-invalid")
                if not terminated or len(raw) > MAX_CONTROL_BYTES:
                    _fail("desktop-control-invalid")
                request = _json(raw)
                if (type(request) is not dict
                        or set(request) != ({"version", "ownerId", "requestId", "command", "payload"}
                                           if request.get("command") in {"gm", "requests"} else
                                           {"version", "ownerId", "requestId", "command"})
                        or type(request["version"]) is not int or request["version"] != 1
                        or request["ownerId"] != self.owner
                        or type(request["requestId"]) is not str
                        or not _UUID.fullmatch(request["requestId"])
                        or request["requestId"] in self._seen
                        or request["command"] not in ("status", "shutdown", "gm", "requests")
                        or (request["command"] in {"gm", "requests"} and type(request["payload"]) is not dict)):
                    _fail("desktop-control-invalid")
                if request["command"] == "requests":
                    _validate_request_page(request["payload"])
                # Long-lived sessions must not expire after 8192 status/log polls.
                # Correlation remains protected within a bounded replay window.
                if len(self._seen_order) == 8192:
                    self._seen.discard(self._seen_order.popleft())
                self._seen.add(request["requestId"])
                self._seen_order.append(request["requestId"])
                self.requests.put_nowait(request)
                if request["command"] == "shutdown":
                    return
        except Exception:
            # No incoming line or parse error is ever copied into output.
            self.error = True
        finally:
            self.closed = True

    def send(self, kind, **payload):
        if self.output_closed:
            return False
        raw = json.dumps({"kind": kind, "version": 1, "ownerId": self.owner, **payload},
                         ensure_ascii=True, allow_nan=False, separators=(",", ":"))
        if len(raw.encode("utf-8")) + 1 > MAX_CONTROL_RESPONSE_BYTES:
            _fail("desktop-response-too-large")
        try:
            self.output.write(raw + "\n")
            self.output.flush()
        except (OSError, ValueError):
            # Losing the parent must request cleanup, never interrupt cleanup.
            self.output_closed = True
            self.closed = True
            return False
        return True

    def progress(self, stage):
        if stage not in {"checking", "preparing", "starting", "binding", "stopping"}:
            _fail("desktop-stage-invalid")
        self.send("progress", stage=stage, at=datetime.now(timezone.utc).isoformat())
    def check_parent(self):
        if self.error:
            _fail("desktop-control-invalid")
        if self.closed and self.requests.empty():
            _fail("desktop-parent-closed")

    def respond(self, request_id, snapshot):
        self.send("response", requestId=request_id, result={"ok": True, "value": snapshot})

    def respond_gm(self, request_id, result):
        self.send("gm-response", requestId=request_id, result=result)


class _OwnedParser:
    """Translate producer validation failures into the bounded owner protocol."""
    def error(self, _message):
        raise ServiceError("startup-preparation-invalid")


def _progress(desktop, stage, message):
    if desktop is None:
        print(message, flush=True)
    else:
        desktop.progress(stage)


def _service_snapshot(profile, manifest, binding, instance, started_at, expiry, state):
    config = _json(_verified(manifest["artifacts"]["settings_store_config"]))
    store_path = _plain(Path(profile["store_path"]))
    if profile.get("format_version") == 4:
        from tools.deploy.save_storage import read_sqlite_save
        summary = read_sqlite_save(store_path, config["binding"], config["save_id"])
        revision, count = summary["revision"], summary["transaction_count"]
        updated_at = datetime.fromtimestamp(summary["updated_at_ms"] / 1000, timezone.utc).isoformat()
        if not 0 <= revision <= 2**53 - 1 or not 0 <= count <= 2**53 - 1:
            _fail("store-metadata-invalid")
    else:
        with store_path.open("rb") as stream:
            before = os.fstat(stream.fileno())
            raw = stream.read(MAX_STORE_BYTES + 1)
            after = os.fstat(stream.fileno())
        if len(raw) > MAX_STORE_BYTES or (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            _fail("store-metadata-drift")
        store = _json(raw)
        if (type(store) is not dict or store.get("format_version") != 7
                or store.get("binding") != config.get("binding")
                or type(store.get("revision")) is not int or not 0 <= store["revision"] <= 2**53 - 1
                or type(store.get("role_transactions")) is not list):
            _fail("store-metadata-invalid")
        revision, count = store["revision"], len(store["role_transactions"])
        updated_at = datetime.fromtimestamp(before.st_mtime, timezone.utc).isoformat()
    ready = state == "READY"
    listeners = [{"capability": row["capability"], "address": row["address"],
                  "port": row["port"], "ready": ready} for row in manifest["listeners"]]
    return {
        "state": state, "scope": "local-game", "serviceReady": ready,
        "businessReady": False, "hallPassed": False, "instanceId": instance,
        "manifestSha256": binding["sha256"], "profileSha256": profile["_desktop_profile_sha256"],
        "startedAt": started_at.isoformat(), "expiresAt": None,
        "outputDirectory": manifest["cwd"], "listeners": listeners,
        "save": {"verified": True, "revision": revision,
                 "transactionCount": count, "updatedAt": updated_at},
    }


def _verified(spec):
    if (type(spec) is not dict or set(spec) != {"path", "sha256"}
            or type(spec["path"]) is not str or type(spec["sha256"]) is not str
            or not _HASH.fullmatch(spec["sha256"])):
        _fail("file-binding-invalid")
    raw = _read(Path(spec["path"]), 512 * 1024 * 1024)
    if _sha(raw) != spec["sha256"]:
        _fail("approved-file-changed")
    return raw


def _deployment_module(profile):
    # Execute only the exact source bytes admitted by the launch-file binding.
    source = _verified({"path": str(ROOT / "tools/lab/deployment_instance.py"),
                        "sha256": profile["launch_files"]["tools/lab/deployment_instance.py"]})
    module = types.ModuleType("verified_deployment_instance")
    exec(compile(source, str(ROOT / "tools/lab/deployment_instance.py"), "exec"), module.__dict__)
    return module


def _deployment_from_module(profile, module):
    spec = profile["deployment_instance"]
    if type(spec) is not dict or set(spec) != {"path", "sha256"}:
        _fail("deployment-binding-invalid")
    try:
        return module.load(spec["path"], spec["sha256"])
    except ValueError as error:
        if str(error) == "deployment-strategy-unsupported":
            _fail("deployment-strategy-unsupported")
        _fail("deployment-instance-invalid")
    except (OSError, TypeError):
        _fail("deployment-instance-invalid")


def _deployment(profile):
    return _deployment_from_module(profile, _deployment_module(profile))


def _cli_client_runtime(profile):
    relative = "tools/lab/current_user_runtime.py"
    source = ROOT / relative
    raw = _verified({"path": str(source), "sha256": profile["launch_files"][relative]})
    module = types.ModuleType("verified_cli_client_runtime")
    exec(compile(raw, str(source), "exec"), module.__dict__)
    return module


def _inside(path, root):
    try:
        Path(path).relative_to(Path(root))
        return True
    except (ValueError, TypeError):
        return False


def load_profile(path):
    raw = _read(path, MAX_PROFILE_BYTES)
    profile = _json(raw)
    if type(profile) is not dict or type(profile.get("format_version")) is not int:
        _fail("profile-contract-invalid")
    version = profile["format_version"]
    if version == 1:
        fields = PROFILE_FIELDS
        launch_paths = LAUNCH_PATHS
    elif version == 2:
        fields = PROFILE_FIELDS | {"deployment_instance"}
        launch_paths = V2_LAUNCH_PATHS
    elif version in (3, 4):
        fields = PROFILE_FIELDS | {"deployment_instance", "client_adapter_manifest"}
        if version == 4:
            fields |= {"store_kind"}
        launch_paths = V4_LAUNCH_PATHS if version == 4 else V3_LAUNCH_PATHS
    else:
        _fail("profile-contract-invalid")
    if (set(profile) != fields
            or (version == 4 and (profile.get("store_kind") != "sqlite-events-v1"
                                  or type(profile.get("store_path")) is not str
                                  or Path(profile.get("store_path", "")).suffix not in (".sqlite3", ".db")))
            or (profile["ttl_seconds"] is not None and (
                type(profile["ttl_seconds"]) is not int or not 30 <= profile["ttl_seconds"] <= 3600))
            or type(profile["data_root"]) is not str
            or (version == 1 and profile["data_root"] != str(DATA_ROOT))):
        _fail("profile-contract-invalid")
    if type(profile["launch_files"]) is not dict or set(profile["launch_files"]) != set(launch_paths):
        _fail("launch-source-set-invalid")
    for relative, digest in profile["launch_files"].items():
        _verified({"path": str(ROOT / relative), "sha256": digest})
    deployment_module = None
    if version == 1:
        layout = None
    elif version == 2:
        layout = _deployment(profile)
    else:
        deployment_module = _deployment_module(profile)
        layout = _deployment_from_module(profile, deployment_module)
        if (layout.get("format_version") != 2 or layout.get("strategy") != "current-user-lightweight"
                or type(layout.get("adapter_manifest_path")) is not str):
            _fail("deployment-layout-mismatch")
        adapter_spec = profile["client_adapter_manifest"]
        if (type(adapter_spec) is not dict or set(adapter_spec) != {"path", "sha256"}
                or type(adapter_spec["path"]) is not str or type(adapter_spec["sha256"]) is not str
                or not _HASH.fullmatch(adapter_spec["sha256"])
                or adapter_spec["path"] != layout["adapter_manifest_path"]):
            _fail("client-adapter-manifest-binding-invalid")
        load_adapter_manifest = getattr(deployment_module, "load_adapter_manifest", None)
        if not callable(load_adapter_manifest):
            _fail("client-adapter-manifest-loader-invalid")
        try:
            adapter_manifest = load_adapter_manifest(adapter_spec["path"], adapter_spec["sha256"],
                                                     layout["application_root"])
        except (OSError, TypeError, ValueError):
            _fail("client-adapter-manifest-invalid")
        policy_pin = profile["launch_files"].get("tools/lab/login_state_policy.py")
        if type(policy_pin) is not str or adapter_manifest["policy"]["sha256"] != policy_pin:
            _fail("client-adapter-policy-binding-invalid")
    if layout is not None:
        if ((version == 2 and (layout.get("format_version") != 1 or layout.get("strategy") != "legacy-account"))
                or Path(layout["application_root"]) != ROOT or profile["data_root"] != layout["data_root"]
                or type(profile["python"]) is not dict
                or not _inside(profile["python"].get("path", ""), layout["runtime_root"])
                or not _inside(path, layout["control_root"])
                or type(profile["approved_manifest"]) is not dict
                or not _inside(profile["approved_manifest"].get("path", ""), layout["control_root"])
                or not _inside(profile["deployment_instance"]["path"], layout["control_root"])):
            _fail("deployment-layout-mismatch")
    if Path(profile["python"]["path"]) != Path(sys.executable):
        _fail("interpreter-origin-invalid")
    _verified(profile["python"])
    approved = _json(_verified(profile["approved_manifest"]))
    if (type(approved) is not dict or approved.get("format_version") != 3
            or approved.get("entry") != "v5_server.business.h07_local_initialization"
            or approved.get("phase") != "initialization"):
        _fail("approved-stage-invalid")
    listeners = approved.get("listeners")
    expected_capabilities = ("sdk", "gateway", "authentication", "battle_udp")
    if type(listeners) is not list or len(listeners) != len(expected_capabilities):
        _fail("approved-listeners-invalid")
    listener_ports = set()
    for row, capability in zip(listeners, expected_capabilities):
        if (type(row) is not dict or set(row) != {"capability", "address", "port"}
                or row["capability"] != capability or row["address"] != "127.0.0.1"
                or type(row["port"]) is not int or not 1024 <= row["port"] <= 65535
                or row["port"] in listener_ports):
            _fail("approved-listeners-invalid")
        listener_ports.add(row["port"])
    if approved.get("runtime", {}).get("executable") != profile["python"]:
        _fail("approved-runtime-invalid")
    # Verify source and immutable inputs before importing any project module.
    for spec in [approved["bootstrap"], *approved["modules"].values(), *approved["artifacts"].values()]:
        _verified(spec)
    if version == 4:
        names = ("h09_history", "h09_sqlite_schema", "h09_sqlite_store", "h09_state_schema",
                     "h09_state_codec", "h09_state_parts", "h09_runtime_state", "h09_settings_store", "h09_receipts",
                     "h09_confirmed_effects")
        if 'v5_server.business.h09_actual_login' in approved['modules']:
            names += ('h09_actual_login',)
        for name in names:
            spec = approved["modules"].get("v5_server.business." + name)
            if type(spec) is not dict or spec.get("path") != str(ROOT / "v5_server" / "business" / (name + ".py")):
                _fail("sqlite-module-binding-invalid")
        for name, relative in (("v5_server", "v5_server/__init__.py"),
                               ("v5_server.business", "v5_server/business/__init__.py"),
                               ("v5_server.business.h06_session", "v5_server/business/h06_session.py")):
            spec = approved["modules"].get(name)
            if type(spec) is not dict or spec.get("path") != str(ROOT / relative):
                _fail("sqlite-module-binding-invalid")
        sys.path.insert(0, str(ROOT))
    template_raw = _verified(profile["client_plan_template"])
    template = _json(template_raw)
    if type(template) is not dict or len(template) != 38:
        _fail("client-template-invalid")
    _validate_client_template_artifacts(template, approved)
    config = _json(_verified(approved["artifacts"]["settings_store_config"]))
    if config.get("format_version") != (8 if version == 4 else 7) or config.get("path") != profile["store_path"]:
        _fail("store-config-invalid")
    store_path = _plain(Path(profile["store_path"]))
    if version == 4:
        from tools.lab import local_service_binding
        try:
            local_service_binding._validate_settings_config(config, store_path, approved, "store-config-invalid")
        except local_service_binding.BindingError:
            _fail("store-config-invalid")
        if config.get("storage_kind") != "sqlite-events-v1" or config.get("save_id") != layout["installation_id"]:
            _fail("store-config-invalid")
        from tools.deploy.save_storage import read_sqlite_save
        try:
            read_sqlite_save(store_path, config.get("binding"), config["save_id"])
        except (OSError, ValueError, RuntimeError):
            _fail("store-binding-invalid")
    else:
        state = _json(_read(store_path, MAX_STORE_BYTES))
        if type(state) is not dict or state.get("format_version") != 7 or state.get("binding") != config.get("binding"):
            _fail("store-binding-invalid")
    guards = profile["guard_hashes"]
    if type(guards) is not dict or set(guards) != DATA_GUARD_NAMES:
        _fail("guard-set-invalid")
    for name, digest in guards.items():
        if type(name) is not str or Path(name).name != name:
            _fail("guard-name-invalid")
        _verified({"path": str(Path(profile["data_root"]) / name), "sha256": digest})
    _plain(Path(layout["control_root"]) if layout else PRIVATE_ROOT, directory=True)
    return profile, approved, template_raw, _sha(raw)


def _validate_client_template_artifacts(template, approved):
    # Only the settings-config digest is intentionally replaced per run. Other
    # immutable artifact digests must agree before any listeners are opened.
    for role, field in HEALTH_ROLES.items():
        if role == "settings_store_config":
            continue
        if template.get(field) != approved["artifacts"].get(role, {}).get("sha256"):
            _fail("client-template-artifact-mismatch")


def assert_ports_free(listeners):
    reservations = []
    try:
        for row in listeners:
            capability = row.get("capability")
            if (capability not in {"sdk", "gateway", "authentication", "battle_udp"}
                    or row.get("address") != "127.0.0.1"
                    or type(row.get("port")) is not int
                    or not 1 <= row["port"] <= 65535):
                _fail("listener-invalid")
            socket_type = socket.SOCK_DGRAM if capability == "battle_udp" else socket.SOCK_STREAM
            reservation = socket.socket(socket.AF_INET, socket_type)
            reservations.append(reservation)
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                reservation.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            reservation.bind((row["address"], row["port"]))
    except OSError:
        _fail("service-port-in-use")
    finally:
        for reservation in reservations:
            reservation.close()


@contextmanager
def owner_lock(store_path=None, control_root=None):
    path = (control_root or PRIVATE_ROOT) / "manual-service.lock"
    with _lock_file(path):
        if store_path is None:
            yield
        else:
            store = _plain(store_path)
            with _lock_file(store.parent / (store.name + ".service.lock")):
                yield


@contextmanager
def _lock_file(path):
    _plain(path.parent, directory=True)
    if os.path.lexists(path):
        _plain(path)
    with path.open("a+b") as stream:
        stream.seek(0, os.SEEK_END)
        if not stream.tell():
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            _fail("manual-service-already-running")
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == "nt":
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def build_arguments(profile, approved, template, output):
    artifacts = approved["artifacts"]
    roles = {
        "local_seed": "local_sdk_cache_seed", "token_response": "sdk_token_response",
        "mix_identity": "local_mix_identity", "session_config": "local_session_config",
        "certificate": "base_tls_certificate_pem", "private_key": "base_tls_private_key_pem",
        "base_response": "sdk_base_response", "open_certificate": "open_tls_certificate_pem",
        "open_private_key": "open_tls_private_key_pem", "update_response": "sdk_update_response",
        "resource_index": "sdk_resource_index",
        **{name: name for name in ("schema", "voice_package_list", "voice_hash_ja", "voice_hash_zh",
                                    "content_config", "seed", "login_plan", "settings_store_config",
                                    "navigation_catalog", "progression_catalog")},
    }
    args = {name: Path(artifacts[role]["path"]) for name, role in roles.items()}
    for name in ("token_response", "mix_identity", "session_config", "base_response",
                 "update_response", "resource_index", "content_config", "seed", "login_plan",
                 "settings_store_config", "navigation_catalog", "progression_catalog"):
        args[name + "_sha256"] = artifacts[roles[name]]["sha256"]
    ports = {row["capability"]: row["port"] for row in approved["listeners"]}
    args.update(python=Path(profile["python"]["path"]), python_sha256=profile["python"]["sha256"],
                output=output, ttl=900, mode=MODE, self_test=False,
                port=ports["sdk"], gateway_port=ports["gateway"], game_port=ports["authentication"],
                battle_udp_port=ports["battle_udp"],
                certificate_der_sha256=template["certificate_der_sha256"],
                open_certificate_der_sha256=template["open_certificate_der_sha256"])
    return argparse.Namespace(**args)


def _write_record(path, value):
    if path.exists() or path.is_symlink():
        _plain(path)
    temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    raw = (json.dumps(value, indent=2, ensure_ascii=True, allow_nan=False) + "\n").encode("utf-8")
    with temporary.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def _record_startup_timings(path, started_at, durations_ms, failed_stage):
    values = {}
    for name in STARTUP_TIMING_STAGES[:-1]:
        value = durations_ms.get(name)
        values[name] = value if type(value) is int and value >= 0 else None
    values["total"] = max(0, round((time.monotonic() - started_at) * 1000))
    if failed_stage not in (None, *STARTUP_TIMING_STAGES[:-1], "cleanup"):
        failed_stage = "startup"
    try:
        _write_record(path, {"format_version": 1, "durations_ms": values, "failed_stage": failed_stage})
    except OSError:
        # Timing metadata is best-effort and must not change startup admission.
        return False
    return True


def _validate_request_page(payload):
    if (type(payload) is not dict or set(payload) != {"after", "limit"}
            or type(payload["after"]) is not int or not 0 <= payload["after"] <= 2**53 - 1
            or type(payload["limit"]) is not int or not 1 <= payload["limit"] <= 100):
        _fail("desktop-control-invalid")


class RequestJournal:
    """Bounded, metadata-only live view; the complete journal stays on disk."""

    def __init__(self):
        self._rows = deque(maxlen=2000)
        self._sequence = 0
        self._lock = threading.Lock()

    def append(self, event):
        fields = {"event", "instance", "at", "transport", "command", "name", "status",
                  "duration_ms", "result_code", "error"}
        if type(event) is not dict or set(event) != fields or event["event"] != "request_completed":
            return
        if (event["transport"] not in {"game", "http", "battle"}
                or event["status"] not in {"ok", "rejected", "error"}
                or type(event["at"]) is not str or len(event["at"]) > 40
                or type(event["name"]) is not str
                or re.fullmatch(r"[A-Za-z][A-Za-z0-9._-]{0,79}", event["name"]) is None
                or type(event["duration_ms"]) not in (float, int)
                or not math.isfinite(event["duration_ms"]) or event["duration_ms"] < 0):
            return
        for key in ("command", "result_code"):
            if event[key] is not None and (type(event[key]) is not int or not 0 <= event[key] <= 2**32 - 1):
                return
        if event["error"] is not None and (type(event["error"]) is not str
                or re.fullmatch(r"[a-z][a-z0-9-]{0,63}", event["error"]) is None):
            return
        try:
            stamp = datetime.fromisoformat(event["at"].replace("Z", "+00:00"))
            if stamp.utcoffset() != timedelta(0):
                return
        except ValueError:
            return
        with self._lock:
            self._sequence += 1
            self._rows.append({"id": self._sequence, "at": event["at"],
                "transport": event["transport"], "command": event["command"],
                "name": event["name"], "status": event["status"],
                "durationMs": event["duration_ms"], "resultCode": event["result_code"],
                "error": event["error"]})

    def page(self, payload):
        _validate_request_page(payload)
        after, limit = payload["after"], payload["limit"]
        with self._lock:
            oldest = self._rows[0]["id"] if self._rows else self._sequence + 1
            rows = [dict(row) for row in self._rows if row["id"] > after][:limit]
            return {"entries": rows,
                    "nextCursor": rows[-1]["id"] if rows else max(after, oldest - 1),
                    "dropped": max(0, oldest - 1 - after)}


class OwnedPhase:
    def __init__(self, manifest, binding, output, instance):
        self.manifest, self.binding, self.output, self.instance = manifest, binding, output, instance
        self.process = None
        self.events = queue.Queue()
        self.journal = None
        self.stderr = None
        self.thread = None
        self.verified = False
        self.stopped = False
        self.requests = RequestJournal()
        self.journal_write_failed = False
        self.journal_degraded = False
        self.journal_retry_at = 0.0
        self.journal_retry_delay = SERVICE_EVENT_LOG_RETRY_INITIAL_SECONDS
        self.journal_recoveries = 0
        self.stdout_line_count = 0
        self.journal_bytes = 0
        self.journal_rotations = 0

    def start(self):
        self.stderr = (self.output / "service-stderr.txt").open("xb")
        self.journal = (self.output / "service-events.jsonl").open(
            "x", encoding="utf-8", newline=""
        )
        command = [self.manifest["runtime"]["executable"]["path"], "-I", "-S", "-B",
                   self.manifest["bootstrap"]["path"], "--manifest", self.binding["path"],
                   "--manifest-sha256", self.binding["sha256"], "--instance-id", self.instance]
        flags = (subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW) if os.name == "nt" else 0
        self.process = subprocess.Popen(command, env=self.manifest["environment"], cwd=self.output,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.stderr,
            text=True, encoding="utf-8", creationflags=flags)
        self.thread = threading.Thread(target=self._pump, daemon=True)
        self.thread.start()
        self.expect("ready", 120)
        self.status()
        self.verified = True

    def _pump(self):
        try:
            for line in self.process.stdout:
                self.stdout_line_count += 1
                line_bytes = line.encode("utf-8")
                if len(line_bytes) > MAX_CONTROL_RESPONSE_BYTES:
                    self.events.put({"event": "invalid-record"})
                    return
                if self._recover_journal_if_due():
                    try:
                        self._rotate_journal_if_needed(len(line_bytes))
                        self.journal.write(line)
                        self.journal.flush()
                        self.journal_bytes += len(line_bytes)
                        if self.journal_degraded:
                            self._confirm_journal_recovered()
                    except OSError:
                        # Keep draining the owned pipe and verifying lifecycle
                        # identity even if the optional disk journal fills up.
                        self._degrade_journal()
                value = _json(line.encode("utf-8"))
                if type(value) is not dict or value.get("instance") != self.instance:
                    self.events.put({"event": "invalid-record"})
                    return
                if value.get("event") == "request_completed":
                    self.requests.append(value)
                if value.get("event") in {"ready", "status", "stopped", "gm_response"}:
                    self.events.put(value)
        except Exception:
            self.events.put({"event": "invalid-record"})

    def _rotate_journal_if_needed(self, incoming_bytes):
        if self.journal_bytes == 0 or self.journal_bytes + incoming_bytes <= MAX_SERVICE_EVENT_LOG_BYTES:
            return
        self.journal.close()
        self.journal = None
        path = self.output / "service-events.jsonl"
        backup_index = self.journal_rotations % SERVICE_EVENT_LOG_BACKUPS + 1
        backup = path.with_name(path.name + f".{backup_index}")
        # Rename the active log directly to its retention slot first. If a
        # Windows reader holds it open, no existing archive is touched.
        path.replace(backup)
        self.journal_rotations += 1
        self.journal_bytes = 0
        self.journal = path.open("x", encoding="utf-8", newline="")

    def _degrade_journal(self):
        self.journal_write_failed = True
        self.journal_degraded = True
        now = time.monotonic()
        self.journal_retry_at = now + self.journal_retry_delay
        self.journal_retry_delay = min(
            self.journal_retry_delay * 2, SERVICE_EVENT_LOG_RETRY_MAX_SECONDS
        )
        journal, self.journal = self.journal, None
        close = getattr(journal, "close", None)
        if callable(close):
            try:
                close()
            except OSError:
                pass

    def _recover_journal_if_due(self):
        if not self.journal_degraded:
            return True
        now = time.monotonic()
        if now < self.journal_retry_at:
            return False
        path = self.output / "service-events.jsonl"
        journal = None
        try:
            journal = path.open("a", encoding="utf-8", newline="")
            size = path.stat().st_size
        except OSError:
            if journal is not None:
                try:
                    journal.close()
                except OSError:
                    pass
            self.journal_retry_at = now + self.journal_retry_delay
            self.journal_retry_delay = min(
                self.journal_retry_delay * 2, SERVICE_EVENT_LOG_RETRY_MAX_SECONDS
            )
            return False
        self.journal = journal
        self.journal_bytes = size
        return True

    def _confirm_journal_recovered(self):
        if not self.journal_degraded:
            return
        self.journal_degraded = False
        self.journal_retry_delay = SERVICE_EVENT_LOG_RETRY_INITIAL_SECONDS
        self.journal_recoveries += 1

    def send(self, command):
        if self.process is None or self.process.poll() is not None:
            _fail("owned-process-exited")
        self.process.stdin.write(json.dumps({"command": command, "instance": self.instance}) + "\n")
        self.process.stdin.flush()

    def expect(self, name, timeout=15):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                value = self.events.get(timeout=min(0.5, max(0.001, deadline - time.monotonic())))
            except queue.Empty:
                if self.process.poll() is not None:
                    _fail("owned-process-exited-before-signal")
                continue
            if value.get("event") == "invalid-record" or value.get("instance") != self.instance:
                _fail("private-lifecycle-identity-invalid")
            if value.get("event") != name:
                _fail("private-lifecycle-order-invalid")
            if name in {"ready", "status"} and (
                    value.get("manifest_sha256") != self.binding["sha256"] or value.get("mode") != MODE
                    or value.get("capabilities") != CAPABILITIES
                    or any(value.get(flag) is not False for flag in
                           ("sdk_passed", "business_passed", "business_acceptance", "hall_passed"))):
                _fail("private-lifecycle-contract-invalid")
            return value
        _fail("private-lifecycle-timeout")

    def status(self):
        self.send("status")
        return self.expect("status")

    def gm(self, request_id, payload):
        if self.process is None or self.process.poll() is not None or not self.verified:
            _fail("owned-process-exited")
        raw = json.dumps({"command": "gm", "instance": self.instance,
                          "requestId": request_id, "payload": payload},
                         ensure_ascii=True, allow_nan=False, separators=(",", ":"))
        if len(raw.encode("utf-8")) + 1 > MAX_CONTROL_BYTES:
            _fail("desktop-control-invalid")
        self.process.stdin.write(raw + "\n")
        self.process.stdin.flush()
        value = self.expect("gm_response")
        result = value.get("result")
        if (set(value) != {"event", "instance", "requestId", "result"}
                or value["requestId"] != request_id or type(result) is not dict
                or type(result.get("ok")) is not bool
                or set(result) != ({"ok", "value"} if result["ok"] else {"ok", "error"})):
            _fail("private-gm-contract-invalid")
        if not result["ok"]:
            error = result["error"]
            if (type(error) is not dict or set(error) != {"code"}
                    or type(error["code"]) is not str
                    or re.fullmatch(r"(?:gm|order)-[a-z0-9-]{1,64}", error["code"]) is None):
                _fail("private-gm-contract-invalid")
        return result

    def health(self, seed_id):
        sdk_port = next(row["port"] for row in self.manifest["listeners"] if row["capability"] == "sdk")
        client = http.client.HTTPConnection("127.0.0.1", sdk_port, timeout=5)
        try:
            client.request("GET", "/__ag_local_probe/status", headers={"X-AGLocal-Instance": self.instance})
            response = client.getresponse()
            raw = response.read(4097)
            expected = {
                "instance": self.instance, "manifest_sha256": self.binding["sha256"], "mode": MODE,
                "sdk_passed": False, "business_passed": False, "business_acceptance": False,
                "hall_passed": False, "local_seed_id": seed_id,
                **{field: self.manifest["artifacts"][role]["sha256"] for role, field in HEALTH_ROLES.items()},
            }
            if response.status != 200 or len(raw) > 4096 or _json(raw) != expected:
                _fail("http-health-identity-invalid")
        finally:
            client.close()

    def close(self):
        if self.process is None:
            return None
        already_exited = self.process.poll() is not None
        try:
            if not already_exited:
                if self.verified:
                    self.status()
                    self.send("shutdown")
                    self.expect("stopped", 20)
                    self.stopped = True
                else:
                    self.process.stdin.close()
                self.process.wait(timeout=20)
            if self.thread is not None:
                self.thread.join(timeout=3)
                if self.thread.is_alive():
                    _fail("private-journal-not-finished")
            if self.process.returncode == 0 and (not self.verified or self.stopped):
                cleanup_kind = "verified-phase-shutdown" if self.verified else None
            elif (already_exited and self.process.returncode == 1 and not self.verified
                  and self.thread is not None and self.stdout_line_count == 0):
                cleanup_kind = "admission-rejected-no-listener"
            else:
                _fail("owned-shutdown-failed")
        finally:
            if self.process.poll() is not None:
                for stream in (self.process.stdin, self.process.stdout):
                    if stream is not None and not stream.closed:
                        stream.close()
                if self.journal is not None:
                    try:
                        self.journal.close()
                    except OSError:
                        self.journal_write_failed = True
                if self.stderr is not None:
                    self.stderr.close()
        stderr_path = self.output / "service-stderr.txt"
        if cleanup_kind == "admission-rejected-no-listener":
            raw = _read(stderr_path, 4096)
            # The approved initialization runner emits phase_rejected from its
            # prepare-exception path before entering serve(). Require the exact
            # bound phase identity in addition to the drained/exited child below.
            if not _verified_pre_listener_rejection(
                    raw, self.instance, self.manifest.get("phase")):
                _fail("admission-rejection-unverified")
        elif stderr_path.stat().st_size:
            _fail("service-stderr-not-empty")
        assert_ports_free(self.manifest["listeners"])
        if cleanup_kind == "admission-rejected-no-listener":
            assert_ports_free(self.manifest["listeners"])
        return cleanup_kind


def _preview_launcher(deployment=None):
    script = ROOT / "tools/lab/start-client-initialization-login.ps1"
    system_root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    command = [str(system_root / "System32/WindowsPowerShell/v1.0/powershell.exe"), "-NoProfile", "-EP", "Bypass",
               "-File", str(script), "-Mode", "Preview"]
    if deployment is not None:
        command += ["-DeploymentPath", deployment["path"], "-DeploymentSha256", deployment["sha256"]]
    environment = os.environ.copy()
    # PowerShell 7 module paths can break WinPS 5.1 module discovery. Keep the
    # correction local to this child, just as in current-user network checks.
    for name in tuple(environment):
        if name.casefold() == "psmodulepath":
            del environment[name]
    result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                            encoding="utf-8-sig", timeout=60, env=environment)
    if result.returncode != 0:
        error = ServiceError("client-launcher-preview-failed")
        if len(result.stdout) <= 4096:
            try:
                detail = _json(result.stdout.encode("utf-8"))
                code = detail.get("error") if type(detail) is dict else None
                if type(code) is str and _DIAGNOSTIC_CODE.fullmatch(code):
                    error.preview_code = code
            except ServiceError:
                pass
        raise error
    value = _json(result.stdout.encode("utf-8"))
    if (type(value) is not dict or value.get("mode") != "Preview"
            or any(value.get(flag) is not True for flag in
                   ("plan_valid", "static_bindings_verified", "listeners_available", "service_health_verified"))
            or any(value.get(flag) is not False for flag in ("client_started", "helper_started", "credentials_requested"))):
        _fail("client-launcher-preview-invalid")


def _input_commands(commands):
    try:
        for line in sys.stdin:
            commands.put(line.strip().lower())
    finally:
        commands.put("stop")


class CliConsole:
    """One foreground owner with JSON output and bounded command lines."""

    def __init__(self):
        self.closed = False
        self.interrupted = False
        self.stage = None

    def send(self, event, **payload):
        if not self.closed:
            try:
                print(json.dumps({"version": 1, "event": event, **payload},
                                 ensure_ascii=True, allow_nan=False, separators=(",", ":")), flush=True)
            except (OSError, ValueError):
                self.closed = True

    def progress(self, stage):
        self.stage = stage
        self.send("progress", stage=stage)

    def interrupt(self, _signal, _frame):
        self.interrupted = True

    @staticmethod
    def read_commands(commands):
        buffered = getattr(sys.stdin, "buffer", sys.stdin)
        stream = getattr(buffered, "raw", buffered)
        newline = "\n" if stream is sys.stdin else b"\n"
        try:
            while True:
                line = stream.readline(64)
                if not line:
                    break
                if not line.endswith(newline) and len(line) == 64:
                    while line and not line.endswith(newline):
                        line = stream.readline(64)
                    commands.put("invalid")
                else:
                    if isinstance(line, bytes):
                        line = line.decode("ascii", errors="replace")
                    commands.put(line.strip().lower())
        except OSError:
            pass
        finally:
            commands.put(None)


def _cli_order(cli, phase, command):
    parts = command.split()
    request = {"action": "order", "operation": "catalog"}
    if parts != ["orders"]:
        if len(parts) not in (2, 3) or not re.fullmatch(r"[1-9][0-9]{0,9}", parts[1]):
            cli.send("command-rejected", code="cli-order-command-invalid")
            return
        order_id = parts[2] if len(parts) == 3 else str(uuid.uuid4())
        try:
            parsed = uuid.UUID(order_id)
        except ValueError:
            parsed = None
        if parsed is None or parsed.version != 4 or str(parsed) != order_id:
            cli.send("command-rejected", code="cli-order-id-invalid")
            return
        request.update(operation="purchase", productId=int(parts[1]), orderId=order_id)
        cli.send("order-submitted", productId=request["productId"], orderId=order_id)
    result = phase.gm(str(uuid.uuid4()), request)
    if result["ok"]:
        cli.send("order-catalog" if command == "orders" else "order-receipt", **result)
    else:
        cli.send("order-rejected", **result)


def _cli_loop(cli, phase, client_runtime, state_root, seed_id, snapshot, shutdown_guards):
    commands = queue.Queue(maxsize=8)
    threading.Thread(target=cli.read_commands, args=(commands,), daemon=True).start()
    owner_closed = False
    stop_block = None
    while True:
        if phase.process.poll() is not None:
            _fail("owned-process-exited")
        try:
            if cli.closed or owner_closed:
                command = None
            elif cli.interrupted:
                cli.interrupted = False
                command = "stop"
            else:
                command = commands.get(timeout=0.5)
        except queue.Empty:
            continue
        except KeyboardInterrupt:
            command = "stop"
        if command is None or command == "stop":
            owner_closed = command is None
            try:
                shutdown_guards.enter_context(client_runtime.Lease(state_root))
            except (OSError, client_runtime.ClientError) as error:
                code = "client-lease-busy" if str(error) == "client-lease-busy" else "client-lease-unavailable"
                if not owner_closed or code != stop_block:
                    cli.send("stop-blocked", code=code)
                stop_block = code
                if owner_closed:
                    time.sleep(1)
                continue
            return "eof" if owner_closed else "command"
        if command == "status":
            try:
                phase.status()
                phase.health(seed_id)
                cli.send("status", snapshot=snapshot())
            except (ServiceError, OSError, http.client.HTTPException):
                cli.send("command-rejected", code="cli-service-status-unverified")
        elif command == "orders" or command.startswith("buy "):
            _cli_order(cli, phase, command)
        elif command == "diagnostics":
            try:
                cli.send("diagnostics", **_cli_timings(phase.output))
            except (ServiceError, OSError):
                cli.send("command-rejected", code="cli-diagnostics-unavailable")
        elif command:
            cli.send("command-rejected", code="cli-command-invalid")


def _cli_timings(output):
    result = {"outputDirectory": str(output)}
    timings = output / "startup-timings.json"
    if timings.exists():
        row = _json(_read(timings, 4096))
        if type(row) is not dict or type(row.get("durations_ms")) is not dict:
            _fail("cli-startup-timings-invalid")
        durations = {key: row["durations_ms"].get(key) for key in STARTUP_TIMING_STAGES}
        failed_stage = row.get("failed_stage")
        if (any(value is not None and (type(value) is not int or value < 0) for value in durations.values())
                or failed_stage not in (None, *STARTUP_TIMING_STAGES, "cleanup", "startup")):
            _fail("cli-startup-timings-invalid")
        result["startup"] = {"durations_ms": durations, "failed_stage": failed_stage}
    stderr = output / "service-stderr.txt"
    if stderr.exists() and stderr.stat().st_size <= 4096:
        raw = _read(stderr, 4096)
        instance = output.name.removeprefix("initialization-login-manual-")
        if _verified_pre_listener_rejection(raw, instance, "initialization"):
            result["rejectionCode"] = _json(raw)["code"]
    return result


def _cli_inspect(profile_path, cli, action):
    profile, approved, _, profile_digest = load_profile(profile_path)
    if profile["format_version"] not in (3, 4):
        _fail("cli-current-user-profile-required")
    layout = _deployment(profile)
    control = _plain(Path(layout["control_root"]), directory=True)
    record_path = control / "manual-service-current.json"
    if not record_path.exists():
        cli.send(action, state="unobserved", profileSha256=profile_digest)
        return 0
    record = _json(_read(record_path, 128 * 1024))
    instance = record.get("instance") if type(record) is dict else None
    if (instance is None or record.get("profile_sha256") != profile_digest or type(instance) is not str
            or not _UUID.fullmatch(instance) or record.get("status") not in ("running", "stopped", "failed")):
        _fail("cli-service-record-invalid")
    output = _plain(control / ("initialization-login-manual-" + instance), directory=True)
    if record.get("output") != str(output):
        _fail("cli-service-record-invalid")
    state = record["status"]
    diagnostics = _cli_timings(output)
    if action == "status" and state == "running":
        digest = record.get("manifest_sha256")
        raw = _read(output / "binding/phase-manifest.json")
        if record.get("private_identity_verified") is not True or _sha(raw) != digest:
            _fail("cli-service-record-invalid")
        manifest = _json(raw)
        sys.path.insert(0, str(ROOT))
        from tools.lab.local_service_binding import BindingError, validate_prepared_manifest
        try:
            validate_prepared_manifest(manifest, approved)
            seed = _json(_verified(approved["artifacts"]["local_sdk_cache_seed"]))
            OwnedPhase(manifest, {"sha256": digest}, output, instance).health(seed["seed_id"])
        except (BindingError, ServiceError, OSError, http.client.HTTPException):
            _fail("cli-service-status-unverified")
        diagnostics["verification"] = "bound-health"
    for field in ("failure_code", "cleanup_failure_class", "preview_code"):
        value = record.get(field)
        if type(value) is str and _DIAGNOSTIC_CODE.fullmatch(value):
            diagnostics[field] = value
    if type(record.get("graceful_shutdown_exit_code")) is int:
        diagnostics["graceful_shutdown_exit_code"] = record["graceful_shutdown_exit_code"]
    diagnostics["listener_closed_by_exclusive_bind"] = record.get("listener_closed_by_exclusive_bind") is True
    cli.send(action, state=state, instanceId=instance, profileSha256=profile_digest, **diagnostics)
    return 0


def run(profile_path, check=False, desktop=None, cli=None):
    startup_started = time.monotonic()
    startup_durations = {}
    startup_timing_written = False
    failed_stage = None
    _progress(desktop or cli, "checking", "Checking the approved local startup package...")
    stage_started = time.monotonic()
    try:
        profile, approved, template_raw, profile_digest = load_profile(profile_path)
    except BaseException:
        startup_durations["load_profile"] = max(0, round((time.monotonic() - stage_started) * 1000))
        raise
    startup_durations["load_profile"] = max(0, round((time.monotonic() - stage_started) * 1000))
    if desktop is not None:
        profile["_desktop_profile_sha256"] = profile_digest
        desktop.check_parent()
    if cli is not None:
        if profile["format_version"] not in (3, 4):
            _fail("cli-current-user-profile-required")
        profile["_desktop_profile_sha256"] = profile_digest
    layout = _deployment(profile) if profile.get("format_version") in (2, 3, 4) else None
    data_root = Path(layout["data_root"]) if layout else DATA_ROOT
    control_root = Path(layout["control_root"]) if layout else PRIVATE_ROOT
    assert_ports_free(approved["listeners"])
    if check:
        # Full runtime set/content checks remain at manifest creation and the
        # isolated bootstrap before it opens listeners. A read-only Check does
        # not repeat thousands of filesystem ancestry walks.
        if cli is not None:
            cli.send("check", profileSha256=profile_digest, portsFree=True, runtimeVerified=False)
        else:
            print("Check passed. Startup files and save binding are valid; all service ports are free. Full runtime verification runs at startup.")
        return 0
    if cli is not None:
        client_runtime = _cli_client_runtime(profile)
        if client_runtime.actual_sid() != layout["current_user_sid"]:
            _fail("cli-current-user-binding-invalid")
        client_state_root = _plain(Path(layout["state_root"]), directory=True)
    sys.path.insert(0, str(ROOT))
    from tools.lab import run_sdk_initialization_login as controller
    from tools.lab import local_service_binding as binding_helper
    with owner_lock(Path(profile["store_path"]), control_root), ExitStack() as shutdown_guards:
        instance = str(uuid.uuid4())
        output = control_root / ("initialization-login-manual-" + instance)
        stage_started = time.monotonic()
        try:
            args = build_arguments(profile, approved, _json(template_raw), output)
            controller._validate_module_contract()
            _progress(desktop or cli, "preparing", "Preparing a new service instance...")
            prepare_kwargs = {"approved_runtime": approved["runtime"]}
            if layout is not None:
                prepare_kwargs["output_root"] = control_root
            prepared = controller._prepare(args, _OwnedParser(), **prepare_kwargs)
            manifest, binding = prepared["manifest"], prepared["binding"]
            try:
                binding_helper.validate_prepared_manifest(manifest, approved)
            finally:
                prepared["initialization_plan"].close()
        except BaseException as error:
            startup_durations["prepare"] = max(0, round((time.monotonic() - stage_started) * 1000))
            if output.is_dir():
                startup_timing_written = _record_startup_timings(
                    output / "startup-timings.json", startup_started, startup_durations, "prepare")
                if cli is not None:
                    failure_code = str(error) if isinstance(error, ServiceError) else "cli-startup-preparation-failed"
                    _write_record(control_root / "manual-service-current.json", {
                        "format_version": 1, "status": "failed", "profile_sha256": profile_digest,
                        "instance": instance, "output": str(output), "failure_code": failure_code})
            raise
        startup_durations["prepare"] = max(0, round((time.monotonic() - stage_started) * 1000))
        phase = OwnedPhase(manifest, binding, output, instance)
        report = {"format_version": 1, "instance": instance, "manifest_sha256": binding["sha256"],
                  "profile_sha256": profile_digest, "recorded_utc": datetime.now(timezone.utc).isoformat(),
                  "passed": False, "client_started": False, "forced_termination": False,
                  "native_acceptance": False, "h07_passed": False, "h08_passed": False, "g1_passed": False}
        if desktop is not None:
            report.update(controller_mode="desktop", owner_id=desktop.owner)
        stop_request = None
        stop_reason = "command"
        startup_error = False
        desktop_ready_sent = False
        started_at = None
        expiry = None
        current_stage = "phase_start"
        try:
            if desktop is not None:
                desktop.check_parent()
            stage_started = time.monotonic()
            try:
                _progress(desktop or cli, "starting", "Starting the verified local service...")
                phase.start()
            finally:
                startup_durations["phase_start"] = max(0, round((time.monotonic() - stage_started) * 1000))
            current_stage = "health"
            stage_started = time.monotonic()
            try:
                phase.health(prepared["seed"].seed_id)
            finally:
                startup_durations["health"] = max(0, round((time.monotonic() - stage_started) * 1000))
            current_stage = "binding"
            stage_started = time.monotonic()
            try:
                if desktop is not None:
                    desktop.check_parent()
                    desktop.progress("binding")
                elif cli is not None:
                    cli.progress("binding")
                if profile.get("format_version") == 4:
                    from tools.deploy.save_storage import read_sqlite_save
                    receipt = binding_helper.install_sqlite_client_binding(
                        data_root, manifest, _read(Path(binding["path"])), instance, template_raw,
                        profile["guard_hashes"], Path(profile["store_path"]),
                        save_id=layout["installation_id"], read_header=read_sqlite_save)
                else:
                    receipt = binding_helper.install_client_binding(
                        data_root, manifest, _read(Path(binding["path"])), instance, template_raw,
                        profile["guard_hashes"], Path(profile["store_path"]))
                for name, digest in profile["guard_hashes"].items():
                    _verified({"path": str(data_root / name), "sha256": digest})
            finally:
                startup_durations["binding"] = max(0, round((time.monotonic() - stage_started) * 1000))
            current_stage = "preview"
            stage_started = time.monotonic()
            try:
                if layout is None:
                    _preview_launcher()
                else:
                    _preview_launcher(profile["deployment_instance"])
            finally:
                startup_durations["preview"] = max(0, round((time.monotonic() - stage_started) * 1000))
            if desktop is not None:
                desktop.check_parent()
            _record_startup_timings(output / "startup-timings.json", startup_started, startup_durations, None)
            startup_timing_written = True
            started_at = datetime.now(timezone.utc)
            report.update(startup_admission_and_health_passed=True, bindings_installed=True,
                          client_preview_passed=True, private_identity_verified=True,
                          binding_receipt_sha256=_sha(_read(output / "client-binding-receipt.json")),
                          ttl_seconds=None, expires_utc=None)
            _write_record(output / "manual-session.json", {**report, "status": "running"})
            _write_record(control_root / "manual-service-current.json",
                          {**report, "status": "running", "output": str(output)})
            if cli is not None:
                def snapshot():
                    return _service_snapshot(profile, manifest, binding, instance, started_at, expiry, "READY")
                cli.send("ready", snapshot=snapshot())
                stop_reason = _cli_loop(cli, phase, client_runtime, client_state_root,
                                        prepared["seed"].seed_id, snapshot, shutdown_guards)
                report["passed"] = True
            elif desktop is not None:
                desktop.check_parent()
                desktop_ready_sent = desktop.send("ready", snapshot=_service_snapshot(
                    profile, manifest, binding, instance, started_at, expiry, "READY"))
                commands = desktop.requests
            else:
                print("Service ready. Keep this terminal open. Type status or stop; Ctrl+C also stops normally.", flush=True)
                print("Client command: start-client-initialization-login.ps1 -Mode InitializationLogin", flush=True)
                print("Run directory: " + str(output), flush=True)
                print("Session remains running until stopped manually or its owner closes.", flush=True)
                commands = queue.Queue()
                threading.Thread(target=_input_commands, args=(commands,), daemon=True).start()
            try:
                while cli is None:
                    if phase.process.poll() is not None:
                        _fail("owned-process-exited")
                    if desktop is not None and desktop.error:
                        _fail("desktop-control-invalid")
                    try:
                        command = commands.get(timeout=0.5)
                    except queue.Empty:
                        if desktop is not None and desktop.closed:
                            stop_reason = "eof"
                            break
                        continue
                    if desktop is not None:
                        if command["command"] == "requests":
                            desktop.send("requests-response", requestId=command["requestId"],
                                         result={"ok": True, "value": phase.requests.page(command["payload"])})
                            continue
                        if command["command"] == "shutdown":
                            stop_request = command["requestId"]
                            break
                        if command["command"] == "gm":
                            desktop.respond_gm(command["requestId"], phase.gm(command["requestId"], command["payload"]))
                            continue
                        phase.status()
                        phase.health(prepared["seed"].seed_id)
                        desktop.respond(command["requestId"], _service_snapshot(
                            profile, manifest, binding, instance, started_at, expiry, "READY"))
                        continue
                    if command in {"stop", "exit", "quit"}:
                        break
                    if command == "status":
                        phase.status()
                        phase.health(prepared["seed"].seed_id)
                        print("Service is running; private instance and HTTP health verified.", flush=True)
                    elif command:
                        print("Available commands: status, stop", flush=True)
            except KeyboardInterrupt:
                if desktop is None:
                    print("Stopping service normally...", flush=True)
                else:
                    stop_reason = "eof"
            report["passed"] = True
        except BaseException as error:
            startup_error = not desktop_ready_sent
            if not startup_timing_written:
                failed_stage = current_stage
            report["failure_class"] = type(error).__name__
            if isinstance(error, (ServiceError, binding_helper.BindingError)):
                report["failure_code"] = str(error)
            if getattr(error, "preview_code", None):
                report["preview_code"] = error.preview_code
            raise
        finally:
            if not startup_timing_written:
                _record_startup_timings(
                    output / "startup-timings.json", startup_started, startup_durations,
                    failed_stage or current_stage)
                startup_timing_written = True
            try:
                if desktop is not None:
                    desktop.progress("stopping")
                elif cli is not None:
                    cli.progress("stopping")
                cleanup_kind = phase.close()
                if desktop is not None and startup_error and cleanup_kind in (
                        "verified-phase-shutdown", "admission-rejected-no-listener"):
                    desktop.send("startup-cleaned", profileSha256=profile_digest,
                                 instanceId=instance, manifestSha256=binding["sha256"],
                                 listeners=manifest["listeners"], cleanupKind=cleanup_kind,
                                 phaseExitCode=phase.process.returncode)
                report.update(graceful_shutdown_exit_code=getattr(phase.process, "returncode", 0),
                              service_stderr_bytes=((output / "service-stderr.txt").stat().st_size
                                                    if cleanup_kind == "admission-rejected-no-listener" else 0),
                              listener_closed_by_exclusive_bind=True, private_identity_verified=phase.verified,
                              shutdown_requested=phase.stopped,
                              journal_write_failed=getattr(phase, "journal_write_failed", False),
                              journal_degraded=getattr(phase, "journal_degraded", False),
                              journal_rotations=getattr(phase, "journal_rotations", 0),
                              journal_recoveries=getattr(phase, "journal_recoveries", 0))
            except Exception as error:
                report.update(passed=False, cleanup_failure_class=type(error).__name__)
                raise
            finally:
                _write_record(output / "controller-report.json", report)
                _write_record(output / "manual-session.json", {**report, "status": "stopped" if phase.stopped else "failed"})
                _write_record(control_root / "manual-service-current.json",
                              {**report, "status": "stopped" if phase.stopped else "failed", "output": str(output)})
        if desktop is not None:
            snapshot = _service_snapshot(profile, manifest, binding, instance, started_at, expiry, "STOPPED")
            desktop.send("stopped", snapshot=snapshot, reason=stop_reason)
            if stop_request is not None:
                desktop.respond(stop_request, snapshot)
        elif cli is not None:
            cli.send("stopped", reason=stop_reason, snapshot=_service_snapshot(
                profile, manifest, binding, instance, started_at, expiry, "STOPPED"))
        else:
            print("Service stopped normally. Saved progress is preserved.", flush=True)
        return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", required=True, type=Path)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--desktop-control", metavar="OWNER_UUID")
    parser.add_argument("action", nargs="?", choices=("start", "check", "status", "diagnostics"))
    args = parser.parse_args()
    if args.check and args.desktop_control:
        parser.error("--check and --desktop-control cannot be combined")
    if args.action and (args.check or args.desktop_control):
        parser.error("CLI actions cannot be combined with --check or --desktop-control")
    desktop = None
    cli = CliConsole() if args.action else None
    try:
        if args.action in ("status", "diagnostics"):
            return _cli_inspect(args.profile, cli, args.action)
        if args.desktop_control:
            desktop = DesktopControl(args.desktop_control)
            desktop.start()
        if cli is None:
            return run(args.profile, args.check, desktop)
        previous_handler = signal.signal(signal.SIGINT, cli.interrupt) if args.action == "start" else None
        try:
            return run(args.profile, args.check or args.action == "check", desktop, cli)
        finally:
            if previous_handler is not None:
                signal.signal(signal.SIGINT, previous_handler)
    except ServiceError as error:
        if desktop is not None:
            desktop.send("failure", code=str(error))
        elif cli is not None:
            cli.send("failure", code=str(error), stage=cli.stage)
        else:
            print("Local service unavailable: " + str(error) + ".", file=sys.stderr)
    except KeyboardInterrupt:
        if desktop is not None:
            desktop.send("failure", code="desktop-startup-interrupted")
        elif cli is not None:
            cli.send("failure", code="cli-interrupted", stage=cli.stage)
        else:
            print("Startup interrupted; inspect this session's run directory before retrying.", file=sys.stderr)
    except Exception as error:
        if desktop is not None:
            desktop.send("failure", code="desktop-controller-failed")
        elif cli is not None:
            cli.send("failure", code="cli-controller-failed", stage=cli.stage)
        else:
            print("Local service failed (" + type(error).__name__ + "); inspect the private run directory.", file=sys.stderr)
    if desktop is not None:
        # The parent closes its input pipe after receiving failure. Give the
        # daemon reader time to release stdin before interpreter finalization.
        desktop.wait_for_reader()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
