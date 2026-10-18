"""Safely bind an already prepared local initialization manifest to client DATA.

This module deliberately uses only the standard library. It does not import
the service or client implementation and never opens a settings store for
writing.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import uuid


MAX_MANIFEST_BYTES = 16 * 1024 * 1024
MAX_CONFIG_BYTES = 4096
MAX_PLAN_BYTES = 64 * 1024
MAX_SAVE_BYTES = 256 * 1024
MAX_GUARD_BYTES = 32 * 1024 * 1024
MAX_JSON_DEPTH = 64
REPARSE_POINT_FLAG = 0x400
SHA256_RE = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)
UUID_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z",
    re.ASCII,
)

PLAN_NAME = "sdk-initialization-login.json"
MANIFEST_NAME = "sdk-initialization-login-phase-manifest.json"
SDK_CONFIG_NAME = "sdk-initialization-login-config.json"
SETTINGS_CONFIG_NAME = "h07-settings-store-config-v7.json"
DATA_BINDING_NAMES = (PLAN_NAME, MANIFEST_NAME, SDK_CONFIG_NAME, SETTINGS_CONFIG_NAME)

PLAN_DYNAMIC_FIELDS = frozenset(
    {"instance_id", "manifest_sha256", "settings_store_config_sha256"}
)
PLAN_FIELDS = frozenset(
    """
    format_version tuple address port instance_id manifest_sha256 prior_run_id
    prior_summary_sha256 probe_mode certificate_thumbprint certificate_der_sha256
    trust_ownership_sha256 base_response_sha256 trust_tool_sha256
    open_certificate_thumbprint open_certificate_der_sha256
    open_trust_ownership_sha256 open_trust_tool_sha256 update_response_sha256
    resource_index_sha256 local_sdk_cache_seed_sha256 local_seed_id
    cache_initializer_sha256 sdk_token_response_sha256 local_mix_identity_sha256
    local_session_config_sha256 schema_sha256 voice_package_list_sha256
    voice_hash_ja_sha256 voice_hash_zh_sha256 gateway_port game_port
    content_config_sha256 seed_sha256 login_plan_sha256
    settings_store_config_sha256 navigation_catalog_sha256
    progression_catalog_sha256
    """.split()
)

ROLE_HEALTH = {
    "local_sdk_cache_seed": "local_sdk_cache_seed_sha256",
    "sdk_token_response": "sdk_token_response_sha256",
    "local_mix_identity": "local_mix_identity_sha256",
    "local_session_config": "local_session_config_sha256",
    "schema": "schema_sha256",
    "voice_package_list": "voice_package_list_sha256",
    "voice_hash_ja": "voice_hash_ja_sha256",
    "voice_hash_zh": "voice_hash_zh_sha256",
    "content_config": "content_config_sha256",
    "seed": "seed_sha256",
    "login_plan": "login_plan_sha256",
    "settings_store_config": "settings_store_config_sha256",
    "navigation_catalog": "navigation_catalog_sha256",
    "progression_catalog": "progression_catalog_sha256",
}
GUARD_NAMES = frozenset(
    {
        "SDK-cache-ownership.json",
        "local-sdk-cache-seed.json",
        "local-initialization-session.json",
        "local-hall-seed-v5.json",
        "h07-content-config-v5.json",
        "sdk-initialization-login-config.json",
    }
)
GUARD_PLAN_FIELDS = {
    "local-sdk-cache-seed.json": "local_sdk_cache_seed_sha256",
    "local-initialization-session.json": "local_session_config_sha256",
    "local-hall-seed-v5.json": "seed_sha256",
    "h07-content-config-v5.json": "content_config_sha256",
}
SETTINGS_CONFIG_FIELDS = frozenset(
    {
        "format_version",
        "path",
        "binding",
        "archive_text_policy",
        "navigation_catalog_sha256",
        "progression_catalog_sha256",
        "daily_sign_asset_sha256",
        "seven_day_activity_asset_sha256",
        "reward_capture_sha256",
        "role_gift_rules_sha256",
    }
)
SETTINGS_BINDING_ROLES = {
    "session_config_sha256": "local_session_config",
    "seed_sha256": "seed",
    "content_config_sha256": "content_config",
}
MANIFEST_PHASES = ["sdk", "gateway", "authentication", "initialization"]


class BindingError(RuntimeError):
    """A fixed, non-sensitive binding failure code."""

    def __init__(self, code: str):
        if type(code) is not str or re.fullmatch(r"[a-z0-9-]{1,64}", code, re.ASCII) is None:
            code = "binding-failed"
        self.code = code
        super().__init__(code)


def _fail(code: str) -> None:
    raise BindingError(code)


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _is_sha(value: object) -> bool:
    return type(value) is str and SHA256_RE.fullmatch(value) is not None


def _path_equal(left: Path, right: Path) -> bool:
    return os.path.normcase(os.path.normpath(os.fspath(left))) == os.path.normcase(
        os.path.normpath(os.fspath(right))
    )


def _reject_reparse_path(path: Path) -> None:
    try:
        absolute = Path(os.path.abspath(os.fspath(path)))
        if not path.is_absolute() or not _path_equal(path, absolute) or ".." in path.parts:
            _fail("path-not-absolute-canonical")
        for candidate in (path, *path.parents):
            try:
                state = candidate.lstat()
            except FileNotFoundError:
                continue
            if stat.S_ISLNK(state.st_mode) or (
                getattr(state, "st_file_attributes", 0) & REPARSE_POINT_FLAG
            ):
                _fail("reparse-path")
    except BindingError:
        raise
    except (OSError, TypeError, ValueError):
        _fail("path-inspection-failed")


def _check_path_text(value: object, *, must_exist: str | None = None) -> Path:
    if type(value) is not str or not value or "\x00" in value:
        _fail("invalid-manifest-path")
    try:
        path = Path(value)
    except (OSError, TypeError, ValueError):
        _fail("invalid-manifest-path")
    _reject_reparse_path(path)
    if str(path) != value:
        _fail("path-not-absolute-canonical")
    if must_exist == "file":
        _check_regular_file(path, MAX_MANIFEST_BYTES)
    elif must_exist == "directory":
        _check_directory(path)
    return path


def _check_directory(path: Path) -> None:
    _reject_reparse_path(path)
    try:
        state = path.stat()
    except OSError:
        _fail("directory-unavailable")
    if not stat.S_ISDIR(state.st_mode):
        _fail("directory-unavailable")
    try:
        resolved = path.resolve(strict=True)
    except OSError:
        _fail("directory-unavailable")
    if not _path_equal(path, resolved):
        _fail("path-not-canonical")


def _check_regular_file(path: Path, max_bytes: int) -> os.stat_result:
    _reject_reparse_path(path)
    try:
        state = path.stat()
    except OSError:
        _fail("file-unavailable")
    if not stat.S_ISREG(state.st_mode) or state.st_size < 0 or state.st_size > max_bytes:
        _fail("file-size-or-type")
    try:
        resolved = path.resolve(strict=True)
    except OSError:
        _fail("file-unavailable")
    if not _path_equal(path, resolved):
        _fail("path-not-canonical")
    return state


def _stable_read(path: Path, max_bytes: int) -> bytes:
    initial = _check_regular_file(path, max_bytes)
    chunks: list[bytes] = []
    total = 0
    try:
        with path.open("rb") as stream:
            opened = os.fstat(stream.fileno())
            if (initial.st_dev, initial.st_ino) != (opened.st_dev, opened.st_ino):
                _fail("file-changed-during-read")
            while True:
                chunk = stream.read(min(1024 * 1024, max_bytes + 1 - total))
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    _fail("file-size-or-type")
                chunks.append(chunk)
            after = os.fstat(stream.fileno())
        final = path.stat()
    except BindingError:
        raise
    except OSError:
        _fail("file-unavailable")

    def identity(value: os.stat_result) -> tuple[int, int, int, int]:
        return (
            value.st_dev,
            value.st_ino,
            value.st_size,
            getattr(value, "st_mtime_ns", int(value.st_mtime * 1_000_000_000)),
        )

    if identity(initial) != identity(after) or identity(initial) != identity(final) or total != initial.st_size:
        _fail("file-changed-during-read")
    return b"".join(chunks)


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate-key")
        result[key] = value
    return result


def _reject_constant(_value: str):
    raise ValueError("non-finite-number")


def _parse_integer(text: str) -> int:
    digits = text[1:] if text.startswith("-") else text
    if len(digits) > 19:
        raise ValueError("integer-out-of-range")
    value = int(text)
    if value < -(2**63) or value > (2**63 - 1):
        raise ValueError("integer-out-of-range")
    return value


def _parse_float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("non-finite-number")
    return value


def _check_json_value(value: object, depth: int = 0) -> None:
    if depth > MAX_JSON_DEPTH:
        _fail("json-depth-limit")
    if value is None or type(value) in (str, bool):
        return
    if type(value) is int:
        if value < -(2**63) or value > (2**63 - 1):
            _fail("json-integer-limit")
        return
    if type(value) is float:
        if not math.isfinite(value):
            _fail("json-number-invalid")
        return
    if type(value) is list:
        for item in value:
            _check_json_value(item, depth + 1)
        return
    if type(value) is dict:
        for key, item in value.items():
            if type(key) is not str:
                _fail("json-key-invalid")
            _check_json_value(item, depth + 1)
        return
    _fail("json-value-invalid")


def _strict_json(raw: bytes, max_bytes: int, code: str) -> object:
    if type(raw) is not bytes or not raw or len(raw) > max_bytes:
        _fail(code)
    try:
        value = json.loads(
            raw.decode("utf-8-sig", errors="strict"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
            parse_int=_parse_integer,
            parse_float=_parse_float,
        )
        _check_json_value(value)
        return value
    except BindingError:
        raise
    except (ValueError, UnicodeError, RecursionError, OverflowError):
        _fail(code)


def _json_bytes(value: object) -> bytes:
    _check_json_value(value)
    try:
        return json.dumps(
            value,
            ensure_ascii=True,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("ascii")
    except (TypeError, ValueError, RecursionError, OverflowError):
        _fail("json-value-invalid")


def _same_json(left: object, right: object) -> bool:
    if type(left) is not type(right):
        return False
    if type(left) is dict:
        return left.keys() == right.keys() and all(
            _same_json(left[key], right[key]) for key in left
        )
    if type(left) is list:
        return len(left) == len(right) and all(
            _same_json(a, b) for a, b in zip(left, right)
        )
    return left == right


def _validate_sha_row(row: object, code: str) -> None:
    if type(row) is not dict or set(row) != {"path", "sha256"} or not _is_sha(row.get("sha256")):
        _fail(code)
    _check_path_text(row.get("path"))


def _manifest_shape(manifest: object) -> None:
    if type(manifest) is not dict:
        _fail("manifest-invalid")
    _check_json_value(manifest)
    if len(_json_bytes(manifest)) > MAX_MANIFEST_BYTES:
        _fail("manifest-size-limit")
    if (
        type(manifest.get("format_version")) is not int
        or manifest.get("format_version") != 2
        or manifest.get("phase") != "initialization"
        or manifest.get("enabled_phases") != MANIFEST_PHASES
        or manifest.get("disabled_phases") != ["hall"]
        or manifest.get("entry") != "v5_server.business.h07_local_initialization"
    ):
        _fail("manifest-phase-invalid")
    roles = manifest.get("required_roles")
    artifacts = manifest.get("artifacts")
    modules = manifest.get("modules")
    if (
        type(roles) is not list
        or len(roles) != 22
        or any(type(role) is not str for role in roles)
        or len(set(roles)) != 22
        or type(artifacts) is not dict
        or len(artifacts) != 22
        or set(roles) != set(artifacts)
        or type(modules) is not dict
        or len(modules) != 32
    ):
        _fail("manifest-role-count-invalid")
    for row in artifacts.values():
        _validate_sha_row(row, "manifest-artifact-invalid")
    for row in modules.values():
        _validate_sha_row(row, "manifest-module-invalid")
    listeners = manifest.get("listeners")
    handlers = manifest.get("handlers")
    if (
        type(listeners) is not list
        or len(listeners) != 3
        or type(handlers) is not dict
        or set(handlers) != {"sdk", "gateway", "authentication"}
        or any(type(handlers.get(key)) is not list for key in handlers)
        or len(handlers["authentication"]) != 39
        or len(handlers["gateway"]) != 2
    ):
        _fail("manifest-handler-count-invalid")
    for listener in listeners:
        if (
            type(listener) is not dict
            or set(listener) != {"capability", "address", "port"}
            or type(listener.get("capability")) is not str
            or listener.get("address") != "127.0.0.1"
            or type(listener.get("port")) is not int
            or not 1 <= listener["port"] <= 65535
        ):
            _fail("manifest-listener-invalid")

    cwd = _check_path_text(manifest.get("cwd"), must_exist="directory")
    runtime = manifest.get("runtime")
    environment = manifest.get("environment")
    bootstrap = manifest.get("bootstrap")
    if (
        type(runtime) is not dict
        or set(runtime) != {"executable", "base_prefix", "search_paths", "files", "lock"}
        or type(environment) is not dict
        or type(bootstrap) is not dict
    ):
        _fail("manifest-runtime-invalid")
    _validate_sha_row(runtime.get("executable"), "manifest-runtime-invalid")
    _check_path_text(runtime.get("base_prefix"))
    search_paths = runtime.get("search_paths")
    runtime_files = runtime.get("files")
    if (
        type(search_paths) is not list
        or not search_paths
        or any(type(path) is not str for path in search_paths)
        or type(runtime_files) is not list
        or not runtime_files
    ):
        _fail("manifest-runtime-invalid")
    for path in search_paths:
        _check_path_text(path)
    for row in runtime_files:
        _validate_sha_row(row, "manifest-runtime-invalid")
    _validate_sha_row(runtime.get("lock"), "manifest-runtime-invalid")
    _validate_sha_row(bootstrap, "manifest-bootstrap-invalid")
    if "TEMP" not in environment or "TMP" not in environment:
        _fail("manifest-environment-invalid")
    for name in ("TEMP", "TMP"):
        _check_path_text(environment.get(name))
    for name in ("SYSTEMROOT", "WINDIR"):
        if name in environment:
            _check_path_text(environment[name])
    probe = artifacts.get("sdk_probe_config")
    if type(probe) is not dict:
        _fail("manifest-probe-invalid")
    _check_path_text(probe.get("path"))
    _ = cwd


def _manifest_run_paths(manifest: dict) -> None:
    cwd = Path(manifest["cwd"])
    binding = cwd / "binding"
    temp = binding / "temp"
    runtime_lock = binding / "runtime-lock.json"
    sdk_config = cwd / "sdk-probe-config.json"
    if (
        manifest["runtime"]["lock"]["path"] != str(runtime_lock)
        or manifest["environment"]["TEMP"] != str(temp)
        or manifest["environment"]["TMP"] != str(temp)
        or manifest["artifacts"]["sdk_probe_config"]["path"] != str(sdk_config)
    ):
        _fail("manifest-run-path-invalid")
    _check_path_text(str(temp), must_exist="directory")
    _check_path_text(str(runtime_lock), must_exist="file")
    _check_path_text(str(sdk_config), must_exist="file")
    lock_raw = _stable_read(runtime_lock, MAX_CONFIG_BYTES)
    sdk_raw = _stable_read(sdk_config, MAX_CONFIG_BYTES)
    if _sha256(lock_raw) != manifest["runtime"]["lock"]["sha256"]:
        _fail("manifest-lock-hash-invalid")
    if _sha256(sdk_raw) != manifest["artifacts"]["sdk_probe_config"]["sha256"]:
        _fail("manifest-probe-hash-invalid")
    if type(_strict_json(lock_raw, MAX_CONFIG_BYTES, "manifest-lock-json-invalid")) is not dict:
        _fail("manifest-lock-json-invalid")
    if type(_strict_json(sdk_raw, MAX_CONFIG_BYTES, "manifest-probe-json-invalid")) is not dict:
        _fail("manifest-probe-json-invalid")


def validate_prepared_manifest(actual: dict, approved: dict) -> None:
    """Require a prepared manifest to match the approved r26 snapshot.

    Only cwd, runtime lock path, TEMP/TMP, and SDK probe config path may vary.
    Their replacement locations must match the isolated run's exact layout.
    """
    _manifest_shape(actual)
    _manifest_shape(approved)
    _manifest_run_paths(actual)
    _manifest_run_paths(approved)
    if _path_equal(Path(actual["cwd"]), Path(approved["cwd"])):
        _fail("manifest-cwd-not-isolated")

    actual_copy = json.loads(json.dumps(actual, ensure_ascii=True, allow_nan=False))
    approved_copy = json.loads(json.dumps(approved, ensure_ascii=True, allow_nan=False))
    actual_copy["cwd"] = approved_copy["cwd"]
    actual_copy["runtime"]["lock"]["path"] = approved_copy["runtime"]["lock"]["path"]
    for name in ("TEMP", "TMP"):
        actual_copy["environment"][name] = approved_copy["environment"][name]
    actual_copy["artifacts"]["sdk_probe_config"]["path"] = approved_copy["artifacts"]["sdk_probe_config"]["path"]
    if not _same_json(actual_copy, approved_copy):
        _fail("manifest-drift")


def _valid_uuid(value: object) -> bool:
    if type(value) is not str or UUID_RE.fullmatch(value) is None:
        return False
    try:
        return str(uuid.UUID(value)) == value
    except (ValueError, AttributeError):
        return False


def _validate_plan(value: object, code: str) -> dict:
    if type(value) is not dict or set(value) != PLAN_FIELDS:
        _fail(code)
    if (
        type(value.get("format_version")) is not int
        or type(value.get("tuple")) is not dict
        or type(value.get("address")) is not str
        or type(value.get("port")) is not int
        or type(value.get("gateway_port")) is not int
        or type(value.get("game_port")) is not int
        or not _valid_uuid(value.get("local_seed_id"))
        or not _valid_uuid(value.get("instance_id"))
        or not _is_sha(value.get("manifest_sha256"))
        or not _is_sha(value.get("settings_store_config_sha256"))
    ):
        _fail(code)
    for field, item in value.items():
        if field.endswith("sha256") and not _is_sha(item):
            _fail(code)
    return value


def _validate_plan_matches_manifest(plan: dict, manifest: dict, code: str) -> None:
    artifacts = manifest["artifacts"]
    for role, field in ROLE_HEALTH.items():
        row = artifacts.get(role)
        if type(row) is not dict or plan.get(field) != row.get("sha256"):
            _fail(code)


def _validate_settings_config(config: object, expected_path: Path, manifest: dict, code: str) -> dict:
    if (
        type(config) is not dict
        or set(config) != SETTINGS_CONFIG_FIELDS
        or type(config.get("format_version")) is not int
        or config.get("format_version") != 7
    ):
        _fail(code)
    config_path = _check_path_text(config.get("path"), must_exist="file")
    if not _path_equal(config_path, expected_path):
        _fail(code)
    artifacts = manifest["artifacts"]
    binding = config.get("binding")
    expected_binding = {
        field: artifacts[role]["sha256"] for field, role in SETTINGS_BINDING_ROLES.items()
    }
    if (
        type(binding) is not dict
        or set(binding) != set(SETTINGS_BINDING_ROLES)
        or any(not _is_sha(value) for value in binding.values())
        or binding != expected_binding
        or config.get("navigation_catalog_sha256") != artifacts["navigation_catalog"]["sha256"]
        or config.get("progression_catalog_sha256") != artifacts["progression_catalog"]["sha256"]
    ):
        _fail(code)
    for field in (
        "navigation_catalog_sha256",
        "progression_catalog_sha256",
        "daily_sign_asset_sha256",
        "seven_day_activity_asset_sha256",
        "reward_capture_sha256",
        "role_gift_rules_sha256",
    ):
        if not _is_sha(config.get(field)):
            _fail(code)
    policy = config.get("archive_text_policy")
    if (
        type(policy) is not dict
        or set(policy) != {"format_version", "capture_sha256", "decoded_sha256", "seed_sha256", "archives"}
        or type(policy.get("format_version")) is not int
        or policy.get("format_version") != 1
        or not _is_sha(policy.get("capture_sha256"))
        or not _is_sha(policy.get("decoded_sha256"))
        or policy.get("seed_sha256") != expected_binding["seed_sha256"]
        or type(policy.get("archives")) is not dict
        or not policy["archives"]
        or len(policy["archives"]) > 4096
    ):
        _fail(code)
    for archive_id, slots in policy["archives"].items():
        if (
            type(archive_id) is not str
            or re.fullmatch(r"[1-9][0-9]{0,9}", archive_id, re.ASCII) is None
            or int(archive_id) > 0xFFFFFFFF
            or type(slots) is not list
            or not slots
            or any(type(slot) is not int or slot < 1 or slot > 5 for slot in slots)
            or slots != sorted(set(slots))
        ):
            _fail(code)
    return config


def _validate_guard_map(guard_hashes: object) -> dict[str, str]:
    if type(guard_hashes) is not dict or set(guard_hashes) != GUARD_NAMES:
        _fail("guard-map-invalid")
    for name, digest in guard_hashes.items():
        if (
            type(name) is not str
            or Path(name).is_absolute()
            or Path(name).name != name
            or name in ("", ".", "..")
            or ".." in Path(name).parts
            or not _is_sha(digest)
        ):
            _fail("guard-map-invalid")
    return dict(guard_hashes)


def _read_guards(data_root: Path, guard_hashes: dict[str, str]) -> dict[str, bytes]:
    raw_by_name = {}
    for name, digest in guard_hashes.items():
        path = data_root / name
        raw = _stable_read(path, MAX_GUARD_BYTES)
        if _sha256(raw) != digest:
            _fail("guard-hash-mismatch")
        raw_by_name[name] = raw

    seed = _strict_json(raw_by_name["local-sdk-cache-seed.json"], MAX_GUARD_BYTES, "guard-json-invalid")
    owner = _strict_json(raw_by_name["SDK-cache-ownership.json"], MAX_GUARD_BYTES, "guard-json-invalid")
    session = _strict_json(raw_by_name["local-initialization-session.json"], MAX_GUARD_BYTES, "guard-json-invalid")
    hall_seed = _strict_json(raw_by_name["local-hall-seed-v5.json"], MAX_GUARD_BYTES, "guard-json-invalid")
    content_config = _strict_json(raw_by_name["h07-content-config-v5.json"], MAX_GUARD_BYTES, "guard-json-invalid")
    sdk_config = _strict_json(raw_by_name[SDK_CONFIG_NAME], MAX_CONFIG_BYTES, "guard-json-invalid")
    if (
        type(seed) is not dict
        or type(seed.get("seed_id")) is not str
        or not _valid_uuid(seed.get("seed_id"))
        or type(owner) is not dict
        or owner.get("sdk_acceptance_confirmed") is not False
        or owner.get("seed_sha256") != guard_hashes["local-sdk-cache-seed.json"]
        or owner.get("seed_id") != seed.get("seed_id")
        or type(session) is not dict
        or session.get("mode") != "tls-local-initialization"
        or type(hall_seed) is not dict
        or type(content_config) is not dict
        or type(sdk_config) is not dict
    ):
        _fail("guard-binding-invalid")
    return raw_by_name


def _write_exclusive(path: Path, raw: bytes) -> None:
    try:
        with path.open("xb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError:
        _fail("output-already-exists")
    except BindingError:
        raise
    except OSError:
        _fail("write-failed")


def _serialised_json(value: object, *, pretty: bool = True) -> bytes:
    _check_json_value(value)
    try:
        text = json.dumps(
            value,
            ensure_ascii=True,
            allow_nan=False,
            indent=2 if pretty else None,
            separators=None if pretty else (",", ":"),
        )
        return (text + "\n").encode("ascii")
    except (TypeError, ValueError, RecursionError, OverflowError):
        _fail("json-value-invalid")


def _temporary_path(target: Path, label: str) -> Path:
    return target.with_name(f"{target.name}.client-binding-{label}-{uuid.uuid4().hex}.tmp")


def _write_temp(target: Path, raw: bytes, label: str) -> Path:
    temp = _temporary_path(target, label)
    _write_exclusive(temp, raw)
    return temp


def _read_hash(path: Path, max_bytes: int) -> str:
    return _sha256(_stable_read(path, max_bytes))


def _rollback_targets(
    targets: tuple[Path, ...],
    old_raw: dict[Path, bytes],
    old_hashes: dict[Path, str],
    new_hashes: dict[Path, str],
) -> None:
    for target in reversed(targets):
        try:
            current_hash = _read_hash(target, max(len(old_raw[target]), MAX_MANIFEST_BYTES))
            if current_hash == old_hashes[target]:
                continue
            if current_hash != new_hashes[target]:
                continue
            temp = _write_temp(target, old_raw[target], "rollback")
            if _read_hash(target, max(len(old_raw[target]), MAX_MANIFEST_BYTES)) != new_hashes[target]:
                try:
                    temp.unlink()
                except OSError:
                    pass
                continue
            os.replace(temp, target)
        except (BindingError, OSError):
            continue


def _write_failure_record(cwd: Path, code: str) -> None:
    try:
        path = cwd / f"client-binding-failure-{uuid.uuid4().hex}.json"
        _write_exclusive(
            path,
            _serialised_json({"format_version": 1, "status": "failed", "code": code}),
        )
    except (BindingError, OSError):
        return


def _validate_manifest_raw(manifest: dict, manifest_raw: bytes) -> str:
    parsed = _strict_json(manifest_raw, MAX_MANIFEST_BYTES, "manifest-json-invalid")
    _manifest_shape(parsed)
    if not _same_json(parsed, manifest):
        _fail("manifest-raw-mismatch")
    digest = _sha256(manifest_raw)
    _manifest_run_paths(manifest)
    disk_path = Path(manifest["cwd"]) / "binding" / "phase-manifest.json"
    if _sha256(_stable_read(disk_path, MAX_MANIFEST_BYTES)) != digest:
        _fail("manifest-drift")
    return digest


def _plan_matches_template(plan: dict, template: dict) -> None:
    if set(plan) != set(template) or set(plan) != PLAN_FIELDS:
        _fail("plan-template-invalid")
    for field in PLAN_FIELDS - PLAN_DYNAMIC_FIELDS:
        if not _same_json(plan[field], template[field]):
            _fail("plan-template-drift")


def install_client_binding(
    data_root: Path,
    manifest: dict,
    manifest_raw: bytes,
    instance: str,
    template_raw: bytes,
    guard_hashes: dict[str, str],
    store_path: Path,
) -> dict:
    """CAS-install a prepared manifest and its format-7 config into DATA.

    Save bytes are read for a bounded backup and checked unchanged, never
    instantiated or written. DATA rollback only replaces files still carrying
    this call's own new hash.
    """
    if not isinstance(data_root, Path) or not isinstance(store_path, Path):
        _fail("path-input-invalid")
    _check_directory(data_root)
    _check_path_text(str(data_root), must_exist="directory")
    _check_regular_file(store_path, MAX_SAVE_BYTES)
    if not _valid_uuid(instance):
        _fail("instance-invalid")
    guard_map = _validate_guard_map(guard_hashes)

    template = _validate_plan(
        _strict_json(template_raw, MAX_PLAN_BYTES, "template-json-invalid"),
        "plan-template-invalid",
    )
    for name, field in GUARD_PLAN_FIELDS.items():
        if guard_map[name] != template[field]:
            _fail("guard-template-mismatch")

    manifest_hash = _validate_manifest_raw(manifest, manifest_raw)
    config_row = manifest["artifacts"].get("settings_store_config")
    _validate_sha_row(config_row, "manifest-settings-config-invalid")
    master_config_path = _check_path_text(config_row["path"], must_exist="file")
    master_config_raw = _stable_read(master_config_path, MAX_CONFIG_BYTES)
    settings_config_hash = _sha256(master_config_raw)
    if settings_config_hash != config_row["sha256"]:
        _fail("manifest-settings-config-drift")
    master_config = _strict_json(master_config_raw, MAX_CONFIG_BYTES, "settings-config-json-invalid")
    _validate_settings_config(master_config, store_path, manifest, "settings-config-invalid")
    new_plan = dict(template)
    new_plan.update(
        {
            "instance_id": instance,
            "manifest_sha256": manifest_hash,
            "settings_store_config_sha256": settings_config_hash,
        }
    )
    _validate_plan(new_plan, "plan-template-invalid")
    _validate_plan_matches_manifest(new_plan, manifest, "plan-artifact-mismatch")
    plan_raw = _serialised_json(new_plan)
    plan_hash = _sha256(plan_raw)

    data_paths = {name: data_root / name for name in DATA_BINDING_NAMES}
    raw_by_name = {
        PLAN_NAME: _stable_read(data_paths[PLAN_NAME], MAX_PLAN_BYTES),
        MANIFEST_NAME: _stable_read(data_paths[MANIFEST_NAME], MAX_MANIFEST_BYTES),
        SDK_CONFIG_NAME: _stable_read(data_paths[SDK_CONFIG_NAME], MAX_CONFIG_BYTES),
        SETTINGS_CONFIG_NAME: _stable_read(data_paths[SETTINGS_CONFIG_NAME], MAX_CONFIG_BYTES),
    }
    if type(_strict_json(raw_by_name[SDK_CONFIG_NAME], MAX_CONFIG_BYTES, "current-sdk-config-invalid")) is not dict:
        _fail("current-sdk-config-invalid")
    old_hashes_by_name = {name: _sha256(raw) for name, raw in raw_by_name.items()}
    if old_hashes_by_name[SDK_CONFIG_NAME] != guard_map[SDK_CONFIG_NAME]:
        _fail("guard-hash-mismatch")
    old_plan = _validate_plan(
        _strict_json(raw_by_name[PLAN_NAME], MAX_PLAN_BYTES, "current-plan-invalid"),
        "current-plan-invalid",
    )
    _plan_matches_template(old_plan, template)
    if old_plan["instance_id"] == instance and old_plan["manifest_sha256"] == manifest_hash:
        _fail("instance-already-bound")

    old_manifest_hash = old_plan["manifest_sha256"]
    if old_hashes_by_name[MANIFEST_NAME] != old_manifest_hash:
        _fail("current-manifest-drift")
    current_manifest = _strict_json(
        raw_by_name[MANIFEST_NAME], MAX_MANIFEST_BYTES, "current-manifest-invalid"
    )
    _manifest_shape(current_manifest)
    _manifest_run_paths(current_manifest)
    previous_manifest_path = Path(current_manifest["cwd"]) / "binding" / "phase-manifest.json"
    if _read_hash(previous_manifest_path, MAX_MANIFEST_BYTES) != old_manifest_hash:
        _fail("current-manifest-drift")
    old_settings_hash = old_plan["settings_store_config_sha256"]
    if old_hashes_by_name[SETTINGS_CONFIG_NAME] != old_settings_hash:
        _fail("current-settings-config-drift")
    current_settings = _strict_json(
        raw_by_name[SETTINGS_CONFIG_NAME], MAX_CONFIG_BYTES, "current-settings-config-invalid"
    )
    _validate_settings_config(
        current_settings, store_path, current_manifest, "current-settings-config-invalid"
    )
    if current_manifest["artifacts"]["settings_store_config"]["sha256"] != old_settings_hash:
        _fail("current-settings-config-drift")
    _validate_plan_matches_manifest(old_plan, current_manifest, "current-plan-artifact-mismatch")
    for name, field in GUARD_PLAN_FIELDS.items():
        if guard_map[name] != old_plan[field]:
            _fail("guard-current-plan-mismatch")

    guard_raw_before = _read_guards(data_root, guard_map)
    guard_hashes_before = {name: _sha256(raw) for name, raw in guard_raw_before.items()}
    seed_value = _strict_json(
        guard_raw_before["local-sdk-cache-seed.json"], MAX_GUARD_BYTES, "guard-json-invalid"
    )
    if type(seed_value) is not dict or seed_value.get("seed_id") != template.get("local_seed_id"):
        _fail("guard-template-mismatch")
    save_raw = _stable_read(store_path, MAX_SAVE_BYTES)
    save_value = _strict_json(save_raw, MAX_SAVE_BYTES, "save-json-invalid")
    if (
        type(save_value) is not dict
        or type(save_value.get("format_version")) is not int
        or save_value.get("format_version") != 7
        or type(save_value.get("revision")) is not int
        or save_value.get("revision") < 0
    ):
        _fail("save-schema-invalid")
    save_hash = _sha256(save_raw)

    cwd = Path(manifest["cwd"])
    backup_dir = cwd / "previous-client-binding"
    receipt_path = cwd / "client-binding-receipt.json"
    _reject_reparse_path(backup_dir)
    _reject_reparse_path(receipt_path)
    if backup_dir.exists() or receipt_path.exists():
        _fail("binding-output-exists")

    payloads = {
        data_paths[MANIFEST_NAME]: manifest_raw,
        data_paths[SETTINGS_CONFIG_NAME]: master_config_raw,
        data_paths[PLAN_NAME]: plan_raw,
    }
    old_raw_by_path = {data_paths[name]: raw_by_name[name] for name in DATA_BINDING_NAMES}
    old_hash_by_path = {data_paths[name]: old_hashes_by_name[name] for name in DATA_BINDING_NAMES}
    new_hash_by_path = {path: _sha256(raw) for path, raw in payloads.items()}
    replace_order = tuple(payloads)
    created_backup = False
    temp_paths: dict[Path, Path] = {}
    replaced: list[Path] = []

    try:
        backup_dir.mkdir(parents=False, exist_ok=False)
        created_backup = True
        backup_payload = {
            **raw_by_name,
            f"save-{store_path.name}": save_raw,
        }
        for name, raw in backup_payload.items():
            backup_file = backup_dir / name
            _write_exclusive(backup_file, raw)
            if _read_hash(backup_file, max(len(raw), 1)) != _sha256(raw):
                _fail("backup-verification-failed")

        for target, raw in payloads.items():
            temp_paths[target] = _write_temp(target, raw, "install")

        # Recheck the prepared run's source files after the DATA snapshot and
        # temp writes, immediately before the first compare-and-swap.
        if _read_hash(Path(manifest["cwd"]) / "binding" / "phase-manifest.json", MAX_MANIFEST_BYTES) != manifest_hash:
            _fail("manifest-drift")
        if _read_hash(master_config_path, MAX_CONFIG_BYTES) != settings_config_hash:
            _fail("manifest-settings-config-drift")

        for target in replace_order:
            current_hash = _read_hash(target, max(len(old_raw_by_path[target]), MAX_MANIFEST_BYTES))
            if current_hash == new_hash_by_path[target]:
                continue
            if current_hash != old_hash_by_path[target]:
                _fail("data-cas-mismatch")
            os.replace(temp_paths[target], target)
            temp_paths.pop(target, None)
            replaced.append(target)

        for temp in temp_paths.values():
            temp.unlink()
        temp_paths.clear()

        for target, expected in new_hash_by_path.items():
            if _read_hash(target, max(len(payloads[target]), MAX_MANIFEST_BYTES)) != expected:
                _fail("post-install-data-mismatch")
        if _read_hash(data_paths[SDK_CONFIG_NAME], MAX_CONFIG_BYTES) != old_hashes_by_name[SDK_CONFIG_NAME]:
            _fail("sdk-config-changed")

        guard_raw_after = _read_guards(data_root, guard_map)
        guard_hashes_after = {name: _sha256(raw) for name, raw in guard_raw_after.items()}
        if guard_hashes_after != guard_hashes_before:
            _fail("guard-changed-during-install")
        if _read_hash(store_path, MAX_SAVE_BYTES) != save_hash:
            _fail("save-changed-during-install")

        installed_plan_raw = _stable_read(data_paths[PLAN_NAME], MAX_PLAN_BYTES)
        installed_plan = _strict_json(installed_plan_raw, MAX_PLAN_BYTES, "post-install-plan-invalid")
        if not _same_json(installed_plan, new_plan):
            _fail("post-install-plan-mismatch")

        receipt = {
            "format_version": 1,
            "status": "manual-client-binding-installed",
            "instance": instance,
            "manifest_sha256": manifest_hash,
            "plan_sha256": plan_hash,
            "settings_store_config_sha256": settings_config_hash,
            "old_binding_hashes": old_hashes_by_name,
            "guard_hashes": guard_map,
            "save_sha256": save_hash,
            "save_revision": save_value["revision"],
            "backup_directory": str(backup_dir),
            "module_count": len(manifest["modules"]),
            "authentication_handler_count": len(manifest["handlers"]["authentication"]),
            "save_unchanged": True,
        }
        _write_exclusive(receipt_path, _serialised_json(receipt))
        return {
            "instance": instance,
            "manifest_sha256": manifest_hash,
            "plan_sha256": plan_hash,
            "settings_store_config_sha256": settings_config_hash,
            "old_binding_hashes": old_hashes_by_name,
            "guard_hashes": guard_map,
            "save_sha256": save_hash,
            "save_revision": save_value["revision"],
            "backup_directory": str(backup_dir),
            "module_count": len(manifest["modules"]),
            "authentication_handler_count": len(manifest["handlers"]["authentication"]),
            "save_unchanged": True,
        }
    except BindingError as exc:
        _rollback_targets(tuple(replaced), old_raw_by_path, old_hash_by_path, new_hash_by_path)
        for temp in temp_paths.values():
            try:
                temp.unlink()
            except OSError:
                pass
        if created_backup:
            _write_failure_record(cwd, exc.code)
        raise
    except BaseException as exc:
        _rollback_targets(tuple(replaced), old_raw_by_path, old_hash_by_path, new_hash_by_path)
        for temp in temp_paths.values():
            try:
                temp.unlink()
            except OSError:
                pass
        if created_backup:
            _write_failure_record(cwd, "install-failed")
        if not isinstance(exc, Exception):
            raise
        _fail("install-failed")


__all__ = [
    "BindingError",
    "install_client_binding",
    "validate_prepared_manifest",
]
