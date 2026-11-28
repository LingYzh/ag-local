"""Plan or build a path-free portable bundle from a pinned profile 3 instance.

Planning is the default. Applying creates a new directory and never removes it
or rolls back partially written output. Private account inputs are validated by
the pinned service loader but are never copied into the bundle.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import types


ROOT = Path(__file__).resolve().parents[2]
MANIFEST_NAME = "bundle-manifest.json"
HASH = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)
MODULE_NAME = re.compile(r"v5_server(?:\.[A-Za-z0-9_]+)*\Z", re.ASCII)
NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*\Z", re.ASCII)
SEGMENT = re.compile(r"[A-Za-z0-9_.][A-Za-z0-9_+.-]*\Z", re.ASCII)
MAX_PROFILE_BYTES = 128 * 1024
MAX_MANIFEST_BYTES = 4 * 1024 * 1024
MAX_SINGLE_FILE_BYTES = 2 * 1024 * 1024 * 1024
MAX_TOTAL_BYTES = 32 * 1024 * 1024 * 1024
MAX_FILE_COUNT = 110_000
PUBLIC_ARTIFACT_ROLES = (
    "schema", "sdk_base_response", "sdk_update_response", "sdk_resource_index",
    "voice_package_list", "voice_hash_ja", "voice_hash_zh",
)
FILE_ROLES = frozenset({
    *PUBLIC_ARTIFACT_ROLES, "runtime", "runtime-lock", "launch", "module",
    "bootstrap", "broker", "adapter", "qualification", "deploy_helper",
})
MANIFEST_FIELDS = {
    "format_version", "files", "phase", "entry", "listeners", "handlers",
    "launch_files", "modules", "bootstrap", "artifacts", "runtime", "native", "preset",
}


def _import_importer():
    path = ROOT / "tools/deploy/import_current_user_instance.py"
    spec = importlib.util.spec_from_file_location("portable_bundle_importer_helpers", path)
    if spec is None or spec.loader is None:
        raise ValueError("importer-helper-unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_IMPORTER = _import_importer()


def fail(code: str) -> None:
    raise ValueError(code)


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _json_bytes(value: object) -> bytes:
    try:
        return (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2,
                            allow_nan=False) + "\n").encode("ascii")
    except (TypeError, ValueError, UnicodeEncodeError):
        fail("bundle-manifest-serialization-invalid")


def _pairs(rows):
    result = {}
    for key, value in rows:
        if key in result:
            fail("bundle-json-duplicate-key")
        result[key] = value
    return result


def parse_json(raw: bytes, limit: int = MAX_MANIFEST_BYTES):
    if type(raw) is not bytes or len(raw) > limit:
        fail("bundle-json-size-invalid")
    try:
        return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_pairs,
                          parse_constant=lambda _value: fail("bundle-json-invalid-number"))
    except (UnicodeError, ValueError, RecursionError):
        fail("bundle-json-invalid")


def _portable_relative(value: object, *, allow_root: bool = False) -> str:
    if (type(value) is not str or not value or not value.isascii()
            or "\x00" in value or "\\" in value or ":" in value
            or value.startswith("/") or value.endswith("/") or "//" in value):
        fail("bundle-relative-path-invalid")
    parts = value.split("/")
    if (any(part in ("", ".", "..") or not SEGMENT.fullmatch(part)
            or part.endswith((".", " ")) or part.split(".", 1)[0].upper() in {
                "CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                *(f"LPT{i}" for i in range(1, 10)),
            } for part in parts)):
        fail("bundle-relative-path-invalid")
    normalized = "/".join(parts)
    if normalized != value or (not allow_root and normalized == MANIFEST_NAME):
        fail("bundle-relative-path-invalid")
    return normalized


def _relative_under(path: Path, root: Path) -> str:
    try:
        relative = path.relative_to(root)
    except ValueError:
        fail("bundle-source-outside-root")
    return _portable_relative(relative.as_posix())


def _no_reparse(path: Path) -> None:
    _IMPORTER._check_plain_components(path)


def _file_spec(path: Path, expected_sha256: str | None = None) -> dict:
    path = _IMPORTER.existing_path(path)
    digest = _IMPORTER.digest_file(path)
    try:
        size = path.stat().st_size
    except OSError:
        fail("bundle-source-unavailable")
    if size < 0 or size > MAX_SINGLE_FILE_BYTES:
        fail("bundle-file-size-limit")
    if expected_sha256 is not None and digest != expected_sha256:
        fail("bundle-source-hash-mismatch")
    return {"source": path, "sha256": digest, "size": size}


def _artifact_rel(role: str, source: Path) -> str:
    if role not in PUBLIC_ARTIFACT_ROLES:
        fail("bundle-artifact-role-forbidden")
    name = source.name
    if not name.isascii() or not SEGMENT.fullmatch(name):
        fail("bundle-artifact-name-invalid")
    return f"artifacts/{role}/{name}"


def _validate_extra_file(value: str) -> tuple[str, str]:
    if type(value) is not str or value.count("=") != 1:
        fail("extra-file-argument-invalid")
    relative, digest = value.split("=", 1)
    relative = _portable_relative(relative)
    if not relative.startswith("tools/deploy/") or not HASH.fullmatch(digest):
        fail("extra-file-argument-invalid")
    return relative, digest


def parse_extra_files(values: list[str] | None) -> dict[str, str]:
    result = {}
    for value in values or []:
        relative, digest = _validate_extra_file(value)
        if relative in result:
            fail("extra-file-duplicate")
        result[relative] = digest
    return dict(sorted(result.items()))


def parse_launch_updates(values: list[str] | None) -> dict[str, str]:
    if values is None:
        return {}
    if type(values) is not list:
        fail("launch-update-arguments-invalid")
    result = {}
    for value in values:
        if type(value) is not str or value.count("=") != 1:
            fail("launch-update-argument-invalid")
        relative, digest = value.split("=", 1)
        relative = _portable_relative(relative)
        if relative in result:
            fail("launch-update-duplicate")
        if not HASH.fullmatch(digest):
            fail("launch-update-sha-invalid")
        result[relative] = digest
    return dict(sorted(result.items()))


def validate_launch_updates(value: dict[str, str] | None,
                            known_paths: tuple[str, ...] | list[str]) -> dict[str, str]:
    if value is None:
        return {}
    if type(value) is not dict:
        fail("launch-updates-invalid")
    known = set(known_paths)
    result = {}
    for relative, digest in value.items():
        relative = _portable_relative(relative)
        if relative not in known:
            fail("launch-update-unknown")
        if type(digest) is not str or not HASH.fullmatch(digest):
            fail("launch-update-sha-invalid")
        result[relative] = digest
    return result


def _add_copy(copies: dict[str, dict], source: Path | None, target: str,
              role: str, expected_sha256: str | None = None,
              raw: bytes | None = None) -> dict:
    target = _portable_relative(target)
    if role not in FILE_ROLES or (source is None) == (raw is None):
        fail("bundle-copy-spec-invalid")
    if source is not None:
        spec = _file_spec(source, expected_sha256)
        source = spec["source"]
        digest, size = spec["sha256"], spec["size"]
    else:
        if type(raw) is not bytes or len(raw) > MAX_SINGLE_FILE_BYTES:
            fail("bundle-copy-bytes-invalid")
        digest, size = sha256_bytes(raw), len(raw)
        if expected_sha256 is not None and digest != expected_sha256:
            fail("bundle-copy-bytes-hash-mismatch")
    row = {"path": target, "sha256": digest, "size": size, "role": role}
    prior = copies.get(target)
    if prior is not None:
        if prior["sha256"] != digest or prior["role"] != role or prior["size"] != size:
            fail("bundle-target-collision")
        return prior
    copies[target] = {**row, "source": source, "raw": raw}
    if len(copies) > MAX_FILE_COUNT:
        fail("bundle-file-count-limit")
    if sum(item["size"] for item in copies.values()) > MAX_TOTAL_BYTES:
        fail("bundle-total-size-limit")
    return copies[target]


def _load_source_profile(profile_value: str, profile_sha256: str) -> dict:
    profile_path = _IMPORTER.existing_path(profile_value)
    if not HASH.fullmatch(profile_sha256):
        fail("profile-sha-invalid")
    profile_raw = _IMPORTER.read_stable(profile_path, MAX_PROFILE_BYTES)
    actual_profile_sha = sha256_bytes(profile_raw)
    if actual_profile_sha != profile_sha256:
        fail("profile-sha-mismatch")
    preliminary = _IMPORTER.parse_json(profile_raw, MAX_PROFILE_BYTES)
    sqlite = type(preliminary) is dict and preliminary.get("format_version") == 4
    if (type(preliminary) is not dict or preliminary.get("format_version") not in (3, 4)
            or type(preliminary.get("launch_files")) is not dict
            or set(preliminary.get("launch_files", {})) != set(_IMPORTER.V4_LAUNCH_PATHS if sqlite else _IMPORTER.V3_LAUNCH_PATHS)
            or (sqlite and preliminary.get("store_kind") != "sqlite-events-v1")):
        fail("profile-v3-or-v4-required")
    if profile_path.parent.name.lower() != "control":
        fail("profile-control-location-invalid")
    source_app = _IMPORTER.existing_path(profile_path.parent.parent / "application", directory=True)
    loader_path = _IMPORTER.existing_path(source_app / "tools/lab/run_local_service.py")
    expected_loader_sha = preliminary["launch_files"].get("tools/lab/run_local_service.py")
    if not HASH.fullmatch(expected_loader_sha or "") or _IMPORTER.digest_file(loader_path) != expected_loader_sha:
        fail("profile-loader-pin-mismatch")
    store_path = _IMPORTER.existing_path(preliminary.get("store_path"))
    store_sha_before = None if sqlite else _IMPORTER.digest_file(store_path)
    raw_loader = _IMPORTER.read_stable(loader_path, 2 * 1024 * 1024)
    loader = types.ModuleType("verified_portable_source_loader")
    loader.__file__ = str(loader_path)
    try:
        exec(compile(raw_loader, str(loader_path), "exec"), loader.__dict__)
        loaded_profile, approved, template_raw, loaded_sha = loader.load_profile(str(profile_path))
        deployment_module = loader._deployment_module(loaded_profile)
        layout = loader._deployment_from_module(loaded_profile, deployment_module)
    except Exception:
        fail("profile-loader-rejected")
    if ((not sqlite and _IMPORTER.digest_file(store_path) != store_sha_before)
            or loaded_sha != actual_profile_sha or loaded_profile != preliminary):
        fail("profile-or-store-drift")
    if (type(layout) is not dict or layout.get("format_version") != 2
            or layout.get("strategy") != "current-user-lightweight"
            or layout.get("application_root") != str(source_app)
            or layout.get("control_root") != str(profile_path.parent)
            or layout.get("data_root") != loaded_profile.get("data_root")):
        fail("profile-deployment-layout-invalid")
    if (type(approved) is not dict or approved.get("format_version") != 3
            or approved.get("phase") != "initialization"
            or approved.get("entry") != "v5_server.business.h07_local_initialization"
            or type(approved.get("runtime")) is not dict
            or type(approved.get("modules")) is not dict
            or type(approved.get("artifacts")) is not dict):
        fail("approved-phase-invalid")
    try:
        adapter_spec = loaded_profile["client_adapter_manifest"]
        adapter_manifest = deployment_module.load_adapter_manifest(
            adapter_spec["path"], adapter_spec["sha256"], layout["application_root"])
    except Exception:
        fail("adapter-manifest-invalid")
    if adapter_manifest.get("format_version") != 2:
        fail("portable-network-policy-required")
    network_policy = adapter_manifest["network_policy"]
    try:
        network_receipt = deployment_module.load_process_network_config(
            layout["network_guard_path"], network_policy["receipt_sha256"],
            layout["client_root"], adapter_manifest["client_sha256"],
            adapter_manifest["adapter"]["sha256"], adapter_manifest["broker"]["sha256"],
        )
    except Exception:
        fail("process-network-receipt-invalid")
    if (type(template_raw) is not bytes or len(template_raw) > 128 * 1024
            or type(network_receipt) is not dict):
        fail("source-profile-context-invalid")
    result = {
        "profile_path": profile_path, "profile_sha256": actual_profile_sha,
        "profile": loaded_profile, "approved": approved, "layout": layout,
        "app_root": source_app, "control_root": profile_path.parent,
        "store_path": store_path, "store_sha256": store_sha_before,
        "loader_module": loader, "deployment_module": deployment_module,
        "adapter_manifest": adapter_manifest, "network_receipt": network_receipt,
    }
    result["sqlite_summary"] = _sqlite_summary(result) if sqlite else None
    return result


def _sqlite_summary(context: dict) -> dict:
    """Revalidate a pinned SQLite source without reading or copying database bytes."""
    return _IMPORTER.inspect_sqlite_reference(context["profile_path"], context["profile_sha256"],
                                              context["profile"], context["app_root"])


def _validated_source_context(profile_path: str, profile_sha256: str,
                              adapter_build_path: str, module_updates: dict[str, str],
                              extras: dict[str, str],
                              launch_updates: dict[str, str] | None = None) -> dict:
    source = _load_source_profile(profile_path, profile_sha256)
    profile, approved, layout = source["profile"], source["approved"], source["layout"]
    launch_paths, expected_modules, supported_client_sha = (
        _IMPORTER.workspace_contract(sqlite=True) if profile["format_version"] == 4
        else _IMPORTER.workspace_contract())
    expected_modules, additions = _IMPORTER.select_source_modules(
        expected_modules, approved['modules'], module_updates, allow_upgrade=profile['format_version'] == 4)
    if (set(launch_paths) != set(profile["launch_files"])
            or (set(approved["modules"]) | additions != set(expected_modules))):
        fail("workspace-source-contract-mismatch")
    launch_updates = validate_launch_updates(launch_updates, launch_paths)
    launch_sources, launch_hashes = {}, {}
    for relative in launch_paths:
        _portable_relative(relative)
        pinned_path = _IMPORTER.existing_path(source["app_root"] / relative)
        if _IMPORTER.digest_file(pinned_path) != profile["launch_files"][relative]:
            fail("launch-source-pin-mismatch")
        if relative in launch_updates:
            workspace_path = _IMPORTER.existing_path(ROOT / relative)
            actual_workspace_sha = _IMPORTER.digest_file(workspace_path)
            if actual_workspace_sha != launch_updates[relative]:
                fail("launch-update-workspace-hash-mismatch")
            launch_sources[relative] = workspace_path
            launch_hashes[relative] = actual_workspace_sha
        else:
            launch_sources[relative] = pinned_path
            launch_hashes[relative] = profile["launch_files"][relative]
    updates = _IMPORTER._validate_module_updates(module_updates, expected_modules)
    modules = {}
    for name, relative in sorted(expected_modules.items()):
        if not MODULE_NAME.fullmatch(name):
            fail("module-name-invalid")
        relative = _portable_relative(relative)
        spec = approved["modules"].get(name)
        if name in additions:
            workspace_module = _IMPORTER.existing_path(ROOT / Path(relative))
            if _IMPORTER.digest_file(workspace_module) != updates[name]:
                fail('workspace-module-pin-mismatch')
            modules[name] = {'source': workspace_module, 'sha256': updates[name], 'relative': relative}
            continue
        if (type(spec) is not dict or set(spec) != {"path", "sha256"}
                or spec["path"] != str(source["app_root"] / Path(relative))
                or not HASH.fullmatch(spec["sha256"])):
            fail("module-binding-invalid")
        source_module = _IMPORTER.existing_path(spec["path"])
        if _IMPORTER.digest_file(source_module) != spec["sha256"]:
            fail("source-module-hash-mismatch")
        workspace_module = _IMPORTER.existing_path(ROOT / Path(relative))
        workspace_sha = _IMPORTER.digest_file(workspace_module)
        selected_sha = updates.get(name, spec["sha256"])
        if (name not in updates and workspace_sha != spec["sha256"]
                or name in updates and workspace_sha != selected_sha):
            fail("workspace-module-pin-mismatch")
        modules[name] = {"source": workspace_module if name in updates else source_module,
                         "sha256": selected_sha, "relative": relative}
    bootstrap_spec = approved.get("bootstrap")
    bootstrap_relative = "v5_server/bootstrap/phase_runtime.py"
    bootstrap_path = source["app_root"] / bootstrap_relative
    if (type(bootstrap_spec) is not dict or set(bootstrap_spec) != {"path", "sha256"}
            or bootstrap_spec["path"] != str(bootstrap_path)
            or _IMPORTER.digest_file(bootstrap_path) != bootstrap_spec["sha256"]
            or _IMPORTER.digest_file(ROOT / bootstrap_relative) != bootstrap_spec["sha256"]):
        fail("bootstrap-pin-invalid")

    runtime = _IMPORTER.verify_runtime_inventory(approved["runtime"], profile["python"])
    build = _IMPORTER.verify_adapter_build(
        adapter_build_path, source["adapter_manifest"]["client_sha256"],
        require_process_network=True,
    )
    adapter_manifest = source["adapter_manifest"]
    if (build["client_sha256"] != adapter_manifest["client_sha256"]
            or build["qualification_sha256"] != adapter_manifest["qualification_sha256"]
            or build["files"]["adapter.dll"]["sha256"] != adapter_manifest["adapter"]["sha256"]
            or build["files"]["broker.exe"]["sha256"] != adapter_manifest["broker"]["sha256"]):
        fail("native-build-manifest-mismatch")

    approved_artifacts = approved["artifacts"]
    if not set(PUBLIC_ARTIFACT_ROLES) <= set(approved_artifacts):
        fail("public-artifact-set-incomplete")
    artifacts = {}
    allowed_roots = (source["app_root"], Path(layout["reference_root"]))
    for role in PUBLIC_ARTIFACT_ROLES:
        spec = approved_artifacts[role]
        path, actual = _IMPORTER.verified_file(spec)
        if not any(_IMPORTER._within(path, root, strict=True) for root in allowed_roots):
            fail("public-artifact-source-outside-public-root")
        target = _artifact_rel(role, path)
        artifacts[role] = {"source": path, "target": target, "sha256": actual,
                           "size": path.stat().st_size}

    extra_rows = []
    for relative, expected in sorted(extras.items()):
        relative = _portable_relative(relative)
        if not relative.startswith("tools/deploy/") or not HASH.fullmatch(expected):
            fail("extra-file-argument-invalid")
        path = _IMPORTER.existing_path(ROOT / Path(relative))
        spec = _file_spec(path, expected)
        extra_rows.append({"source": path, "target": f"application/{relative}",
                           "sha256": spec["sha256"], "size": spec["size"]})

    protected = [ROOT, source["app_root"], source["control_root"], Path(layout["data_root"]),
                 Path(layout["reference_root"]), Path(layout["runtime_root"]),
                 Path(layout["client_root"]), source["store_path"],
                 _IMPORTER.existing_path(adapter_build_path, directory=True)]
    return {**source, "launch_paths": tuple(launch_paths),
            "launch_sources": launch_sources, "launch_hashes": launch_hashes,
            "launch_updates": launch_updates, "modules": modules,
            "bootstrap": {"source": bootstrap_path, "sha256": bootstrap_spec["sha256"],
                          "target": f"application/{bootstrap_relative}"},
            "runtime": runtime, "build": build, "artifacts": artifacts,
            "extra_rows": extra_rows, "protected": protected,
            "supported_client_sha256": supported_client_sha,
            "module_updates": updates}


def _manifest_from_plan(plan: dict) -> dict:
    files = sorted((dict(path=row["path"], sha256=row["sha256"], size=row["size"], role=row["role"])
                    for row in plan["copies"].values()), key=lambda row: row["path"])
    artifact_map = {role: {"path": row["path"], "sha256": row["sha256"]}
                    for role, row in sorted(plan["artifact_records"].items())}
    launch_files = [{"path": row["path"], "sha256": row["sha256"]}
                    for row in sorted(plan["launch_records"], key=lambda row: row["path"])]
    modules = {name: {"path": row["path"], "sha256": row["sha256"]}
               for name, row in sorted(plan["module_records"].items())}
    runtime = plan["runtime_record"]
    native = plan["native_record"]
    manifest = {
        "format_version": 1,
        "files": files,
        "phase": plan["approved"]["phase"],
        "entry": plan["approved"]["entry"],
        "listeners": plan["listeners"],
        "handlers": plan["handlers"],
        "launch_files": launch_files,
        "modules": modules,
        "bootstrap": plan["bootstrap_record"],
        "artifacts": artifact_map,
        "runtime": runtime,
        "native": native,
        "preset": None,
    }
    validate_manifest_shape(manifest)
    return manifest


def _valid_handler(value):
    return ((type(value) is int and 1 <= value <= 99999) or
            (type(value) is str and 1 <= len(value) <= 4096 and value.isascii()
             and all(32 <= ord(character) <= 126 for character in value)))


def _plain_initialization_metadata(approved: dict) -> tuple[list[dict], dict]:
    listeners = approved.get("listeners")
    if type(listeners) is not list or len(listeners) != 4:
        fail("approved-listeners-invalid")
    normalized = []
    seen_caps, seen_ports = set(), set()
    for row in listeners:
        if (type(row) is not dict or set(row) != {"capability", "address", "port"}
                or type(row["capability"]) is not str or not NAME.fullmatch(row["capability"])
                or row["address"] != "127.0.0.1" or type(row["port"]) is not int
                or not 1024 <= row["port"] <= 65535 or row["capability"] in seen_caps
                or row["port"] in seen_ports):
            fail("approved-listeners-invalid")
        seen_caps.add(row["capability"])
        seen_ports.add(row["port"])
        normalized.append({"capability": row["capability"], "address": row["address"],
                           "port": row["port"]})
    if seen_caps != {"sdk", "gateway", "authentication", "battle_udp"}:
        fail("approved-listeners-invalid")
    handlers = approved.get("handlers")
    if (type(handlers) is not dict or set(handlers) != seen_caps
            or any(type(values) is not list or not values
                   or any(not _valid_handler(name) for name in values)
                   for values in handlers.values())):
        fail("approved-handlers-invalid")
    order = ("sdk", "gateway", "authentication", "battle_udp")
    by_capability = {row["capability"]: row for row in normalized}
    return [by_capability[key] for key in order], {key: list(handlers[key]) for key in order}


def core_handlers_for_modules(module_names, handlers, *, upgrade=False):
    """Pair the new business closure with its exact reviewed command tuple."""
    import importlib.util
    spec = importlib.util.spec_from_file_location('_portable_core_binding', ROOT/'tools/lab/local_service_binding.py')
    binding = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(binding)
    names = set(module_names)
    if not names & binding.CORE_BUSINESS_MODULE_NAMES:
        return handlers
    if names != binding.CORE_SQLITE_MODULE_NAMES:
        fail('bundle-core-module-closure-invalid')
    result = {key:list(value) for key,value in handlers.items()}
    auth = tuple(result.get('authentication', ()))
    if upgrade and auth in (binding.CURRENT_AUTHENTICATION_HANDLERS, binding.PRE_VEHICLE_AUTHENTICATION_HANDLERS, binding.PRE_SUMMER_AUTHENTICATION_HANDLERS, binding.PRE_KADAS_AUTHENTICATION_HANDLERS, binding.PRE_AUTOCHESS_AUTHENTICATION_HANDLERS, binding.PRE_BOARD_AUTHENTICATION_HANDLERS, binding.PRE_DANCE_SAVE_AUTHENTICATION_HANDLERS, binding.PRE_STICKER_SUIT_AUTHENTICATION_HANDLERS, binding.PRE_LOBBY_AUTHENTICATION_HANDLERS, binding.PRE_RANDOM_DISPLAY_AUTHENTICATION_HANDLERS, binding.PRE_QUANZHOU_AUTHENTICATION_HANDLERS, binding.PRE_SPECIAL_VIEW_AUTHENTICATION_HANDLERS, binding.PRE_COMMON_PLAN_AUTHENTICATION_HANDLERS, binding.PRE_ROGUE_CARD_AUTHENTICATION_HANDLERS, binding.PRE_EXPIRY_NOTICE_AUTHENTICATION_HANDLERS, binding.PRE_SPHERO_AUTHENTICATION_HANDLERS,
            binding.PRE_DORM_TEMPLATES_AUTHENTICATION_HANDLERS, binding.PRE_ROOM_POSITIONS_AUTHENTICATION_HANDLERS,
            binding.PRE_IDOL_CAMP_AUTHENTICATION_HANDLERS, binding.PRE_CANTEEN_SLOT_AUTHENTICATION_HANDLERS,
            binding.PRE_RETURN_AUTHENTICATION_HANDLERS, binding.PRE_RETURN_POPUP_AUTHENTICATION_HANDLERS, binding.PRE_PT_AUTHENTICATION_HANDLERS, binding.PRE_IDOL_WEEKLY_HANDLERS,
            binding.PRE_BUSINESS_INTEGRATION_AUTHENTICATION_HANDLERS,
            binding.PRE_BIG_MONTH_CARD_AUTHENTICATION_HANDLERS, *binding.PRE_CORE_HANDLER_CONTRACTS):
        result['authentication'] = list(binding.CORE_AUTHENTICATION_HANDLERS)
    elif auth != binding.CORE_AUTHENTICATION_HANDLERS:
        fail('bundle-core-handler-closure-invalid')
    if (tuple(result.get('gateway', ())) != (10038,10050)
            or tuple(result.get('battle_udp', ())) != binding.CURRENT_BATTLE_UDP_HANDLERS):
        fail('bundle-core-handler-closure-invalid')
    return result


def build_portable_plan(profile_path: str, profile_sha256: str, adapter_build_path: str,
                        output: str, *, module_updates: dict[str, str] | None = None,
                        extra_files: dict[str, str] | None = None,
                        launch_updates: dict[str, str] | None = None) -> dict:
    destination = _IMPORTER.validate_destination(output)
    module_updates = module_updates or {}
    extras = dict(extra_files or {})
    context = _validated_source_context(profile_path, profile_sha256, adapter_build_path,
                                        module_updates, extras, launch_updates)
    _IMPORTER.assert_destination_disjoint(destination, context["protected"])
    copies: dict[str, dict] = {}
    app_root = destination / "application"
    launch_records = []
    for relative in context["launch_paths"]:
        row = _add_copy(copies, context["launch_sources"][relative], f"application/{relative}",
                        "launch", context["launch_hashes"][relative])
        launch_records.append({"path": row["path"], "sha256": row["sha256"]})

    module_records = {}
    for name, module in sorted(context["modules"].items()):
        row = _add_copy(copies, module["source"], f"application/{module['relative']}",
                        "module", module["sha256"])
        module_records[name] = {"path": row["path"], "sha256": row["sha256"]}

    bootstrap = context["bootstrap"]
    bootstrap_row = _add_copy(copies, bootstrap["source"], bootstrap["target"],
                              "bootstrap", bootstrap["sha256"])
    bootstrap_record = {"path": bootstrap_row["path"], "sha256": bootstrap_row["sha256"]}

    artifact_records = {}
    for role, artifact in sorted(context["artifacts"].items()):
        row = _add_copy(copies, artifact["source"], artifact["target"], role, artifact["sha256"])
        artifact_records[role] = {"path": row["path"], "sha256": row["sha256"]}

    runtime_base = context["runtime"]["base"]
    runtime_file_records = []
    runtime_path_map = {}
    for relative, row_info in sorted(context["runtime"]["inventory"].items()):
        relative_path = Path(relative)
        if relative_path.is_absolute() or ".." in relative_path.parts:
            fail("runtime-relative-path-invalid")
        target = _portable_relative("runtime/" + relative_path.as_posix())
        row = _add_copy(copies, row_info["source"], target, "runtime", row_info["sha256"])
        runtime_file_records.append({"path": row["path"], "sha256": row["sha256"],
                                     "size": row["size"]})
        runtime_path_map[str(relative_path)] = row["path"]
    lock_row = _add_copy(copies, context["runtime"]["lock_path"], "evidence/runtime-lock.json",
                         "runtime-lock", context["runtime"]["lock_sha256"])
    runtime_root = "runtime"
    executable = runtime_path_map.get("python.exe")
    if executable is None:
        fail("runtime-executable-missing")
    search_paths = []
    for path in context["runtime"]["search_paths"]:
        try:
            relative = Path(path).relative_to(runtime_base)
        except ValueError:
            fail("runtime-search-path-invalid")
        relative_text = relative.as_posix()
        search_paths.append(runtime_root if relative_text == "." else
                            _portable_relative(f"runtime/{relative_text}"))
    runtime_record = {
        "root": runtime_root,
        "executable": {"path": executable,
                       "sha256": runtime_path_map["python.exe"] and
                       context["runtime"]["inventory"]["python.exe"]["sha256"]},
        # Admission compares this sequence with the isolated interpreter's
        # sys.path. Sorting changes import precedence and breaks the binding.
        "search_paths": list(search_paths),
        "files": sorted(runtime_file_records, key=lambda row: row["path"]),
        "lock": {"path": lock_row["path"], "sha256": lock_row["sha256"]},
    }

    build = context["build"]
    for name, role, target in (
        ("broker.exe", "broker", "application/tools/launcher/native/broker.exe"),
        ("adapter.dll", "adapter", "application/tools/launcher/native/adapter.dll"),
    ):
        spec = build["files"][name]
        _add_copy(copies, spec["path"], target, role, spec["sha256"])
    qualification_raw = build["qualification_raw"]
    qualification_row = _add_copy(copies, None, "evidence/native-qualification.json",
                                  "qualification", build["qualification_sha256"],
                                  raw=qualification_raw)
    native = {
        "policy": "process-loopback-v1",
        "client_sha256": build["client_sha256"],
        "client_build": context["network_receipt"]["client_build"],
        "broker": {"path": "application/tools/launcher/native/broker.exe",
                    "sha256": build["files"]["broker.exe"]["sha256"]},
        "adapter": {"path": "application/tools/launcher/native/adapter.dll",
                     "sha256": build["files"]["adapter.dll"]["sha256"]},
        "qualification": {"path": qualification_row["path"],
                          "sha256": qualification_row["sha256"]},
    }
    extra_records = []
    for extra in context["extra_rows"]:
        row = _add_copy(copies, extra["source"], extra["target"], "deploy_helper", extra["sha256"])
        extra_records.append({"path": row["path"], "sha256": row["sha256"]})

    listeners, handlers = _plain_initialization_metadata(context["approved"])
    handlers = core_handlers_for_modules(module_records,handlers,upgrade=True)
    plan = {
        "destination": destination, "copies": copies,
        "launch_records": launch_records, "module_records": module_records,
        "bootstrap_record": bootstrap_record, "artifact_records": artifact_records,
        "runtime_record": runtime_record, "native_record": native,
        "listeners": listeners, "handlers": handlers, "approved": context["approved"],
        "profile_sha256": context["profile_sha256"],
        "adapter_sha256": build["files"]["adapter.dll"]["sha256"],
        "qualification_sha256": build["qualification_sha256"],
        "module_updates": sorted(context["module_updates"].items()),
        "launch_updates": sorted(context["launch_updates"].items()),
        "extra_records": extra_records,
        "protected": context["protected"],
        "source_context": {
            "profile_path": context["profile_path"],
            "profile_sha256": context["profile_sha256"],
            "store_path": context["store_path"],
            "store_sha256": context["store_sha256"],
            "profile": context["profile"], "app_root": context["app_root"],
            "sqlite_summary": context.get("sqlite_summary"),
        },
    }
    plan["manifest"] = _manifest_from_plan(plan)
    plan["manifest_raw"] = _json_bytes(plan["manifest"])
    if len(plan["manifest_raw"]) > MAX_MANIFEST_BYTES:
        fail("bundle-manifest-size-limit")
    return plan


def validate_manifest_shape(value: object) -> dict:
    if type(value) is not dict or set(value) != MANIFEST_FIELDS or value.get("format_version") != 1:
        fail("bundle-manifest-contract-invalid")
    files = value.get("files")
    if type(files) is not list or not files or len(files) > MAX_FILE_COUNT:
        fail("bundle-manifest-files-invalid")
    file_map = {}
    total = 0
    for row in files:
        if (type(row) is not dict or set(row) != {"path", "sha256", "size", "role"}
                or type(row.get("sha256")) is not str or not HASH.fullmatch(row["sha256"])
                or type(row.get("size")) is not int or row["size"] < 0
                or row["size"] > MAX_SINGLE_FILE_BYTES
                or type(row.get("role")) is not str or row["role"] not in FILE_ROLES):
            fail("bundle-manifest-file-row-invalid")
        path = _portable_relative(row["path"])
        if path in file_map:
            fail("bundle-manifest-file-duplicate")
        file_map[path] = row
        total += row["size"]
        if total > MAX_TOTAL_BYTES:
            fail("bundle-total-size-limit")
    if [row["path"] for row in files] != sorted(file_map):
        fail("bundle-manifest-file-order-invalid")
    if value.get("phase") != "initialization" or type(value.get("entry")) is not str \
            or not MODULE_NAME.fullmatch(value["entry"]):
        fail("bundle-manifest-phase-invalid")

    listeners = value.get("listeners")
    if type(listeners) is not list or len(listeners) != 4:
        fail("bundle-manifest-listeners-invalid")
    capabilities, ports = set(), set()
    for row in listeners:
        if (type(row) is not dict or set(row) != {"capability", "address", "port"}
                or type(row.get("capability")) is not str or not NAME.fullmatch(row["capability"])
                or row.get("address") != "127.0.0.1" or type(row.get("port")) is not int
                or not 1024 <= row["port"] <= 65535 or row["capability"] in capabilities
                or row["port"] in ports):
            fail("bundle-manifest-listener-row-invalid")
        capabilities.add(row["capability"])
        ports.add(row["port"])
    expected_capabilities = {"sdk", "gateway", "authentication", "battle_udp"}
    if capabilities != expected_capabilities:
        fail("bundle-manifest-listeners-invalid")
    if (type(value.get("handlers")) is not dict or set(value["handlers"]) != expected_capabilities
            or any(type(names) is not list or not names
                   or any(not _valid_handler(name) for name in names)
                   for names in value["handlers"].values())):
        fail("bundle-manifest-handlers-invalid")

    def require_ref(spec, role):
        if (type(spec) is not dict or set(spec) != {"path", "sha256"}
                or type(spec.get("sha256")) is not str or not HASH.fullmatch(spec["sha256"])):
            fail("bundle-manifest-reference-invalid")
        path = _portable_relative(spec["path"])
        row = file_map.get(path)
        if row is None or row["sha256"] != spec["sha256"] or (role is not None and row["role"] != role):
            fail("bundle-manifest-reference-mismatch")
        return path

    launch = value.get("launch_files")
    if type(launch) is not list or not launch:
        fail("bundle-manifest-launch-invalid")
    launch_paths = []
    for spec in launch:
        launch_paths.append(require_ref(spec, "launch"))
    if launch_paths != sorted(set(launch_paths)):
        fail("bundle-manifest-launch-invalid")
    if any(not path.startswith("application/") for path in launch_paths):
        fail("bundle-manifest-launch-invalid")
    modules = value.get("modules")
    if type(modules) is not dict or not modules or value["entry"] not in modules:
        fail("bundle-manifest-modules-invalid")
    for name, spec in modules.items():
        if type(name) is not str or not MODULE_NAME.fullmatch(name):
            fail("bundle-manifest-module-name-invalid")
        if not require_ref(spec, "module").startswith("application/v5_server/"):
            fail("bundle-manifest-module-path-invalid")
    core_handlers_for_modules(modules,value['handlers'])
    bootstrap_path = require_ref(value.get("bootstrap"), "bootstrap")
    if bootstrap_path != "application/v5_server/bootstrap/phase_runtime.py":
        fail("bundle-manifest-bootstrap-path-invalid")

    artifacts = value.get("artifacts")
    if type(artifacts) is not dict or set(artifacts) != set(PUBLIC_ARTIFACT_ROLES):
        fail("bundle-manifest-artifacts-invalid")
    for role, spec in artifacts.items():
        if not require_ref(spec, role).startswith(f"artifacts/{role}/"):
            fail("bundle-manifest-artifact-path-invalid")

    runtime = value.get("runtime")
    if (type(runtime) is not dict or set(runtime) != {"root", "executable", "search_paths", "files", "lock"}
            or runtime.get("root") != "runtime" or type(runtime.get("files")) is not list
            or not runtime["files"] or type(runtime.get("search_paths")) is not list
            or not runtime["search_paths"]):
        fail("bundle-manifest-runtime-invalid")
    runtime_paths = []
    for row in runtime["files"]:
        if type(row) is not dict or set(row) != {"path", "sha256", "size"}:
            fail("bundle-manifest-runtime-file-invalid")
        path = require_ref({"path": row["path"], "sha256": row["sha256"]}, "runtime")
        if file_map[path]["size"] != row["size"] or not path.startswith("runtime/"):
            fail("bundle-manifest-runtime-file-invalid")
        runtime_paths.append(path)
    if runtime_paths != sorted(set(runtime_paths)):
        fail("bundle-manifest-runtime-file-invalid")
    executable = require_ref(runtime.get("executable"), "runtime")
    if executable not in runtime_paths or not executable.endswith("/python.exe"):
        fail("bundle-manifest-runtime-executable-invalid")
    lock = require_ref(runtime.get("lock"), "runtime-lock")
    if lock != "evidence/runtime-lock.json":
        fail("bundle-manifest-runtime-lock-invalid")
    for item in runtime["search_paths"]:
        path = _portable_relative(item, allow_root=True)
        # CPython includes its conventional python3xx.zip path even when the
        # distribution uses an unpacked Lib directory. Preserve that pinned
        # search-path declaration; inventory verification still forbids extras.
        if path != "runtime" and not path.startswith("runtime/"):
            fail("bundle-manifest-runtime-search-path-invalid")

    native = value.get("native")
    if (type(native) is not dict or set(native) != {
            "policy", "client_sha256", "client_build", "broker", "adapter", "qualification"}
            or native.get("policy") != "process-loopback-v1"
            or type(native.get("client_sha256")) is not str or not HASH.fullmatch(native["client_sha256"])
            or type(native.get("client_build")) is not str or not NAME.fullmatch(native["client_build"])):
        fail("bundle-manifest-native-invalid")
    require_ref(native.get("broker"), "broker")
    require_ref(native.get("adapter"), "adapter")
    require_ref(native.get("qualification"), "qualification")
    if (native["broker"]["path"] != "application/tools/launcher/native/broker.exe"
            or native["adapter"]["path"] != "application/tools/launcher/native/adapter.dll"):
        fail("bundle-manifest-native-path-invalid")
    if native["qualification"]["path"] != "evidence/native-qualification.json":
        fail("bundle-manifest-native-path-invalid")
    if value.get("preset") is not None:
        fail("bundle-manifest-preset-unreviewed")

    if any(MANIFEST_NAME.lower() == p.lower() for p in file_map):
        fail("bundle-manifest-self-listed")
    referenced = set(launch_paths)
    referenced.update(spec["path"] for spec in modules.values())
    referenced.update((bootstrap_path, *(spec["path"] for spec in artifacts.values())))
    referenced.update(runtime_paths)
    referenced.update((executable, lock, native["broker"]["path"], native["adapter"]["path"],
                       native["qualification"]["path"]))
    for path, row in file_map.items():
        role = row["role"]
        if role == "deploy_helper":
            if not path.startswith("application/tools/deploy/"):
                fail("bundle-manifest-helper-path-invalid")
            continue
        if path not in referenced:
            fail("bundle-manifest-file-unreferenced")
        if role == "runtime-lock" and path != "evidence/runtime-lock.json":
            fail("bundle-manifest-runtime-lock-invalid")
    return value


def _read_bundle_manifest(root: Path) -> tuple[dict, bytes]:
    path = _IMPORTER.existing_path(root / MANIFEST_NAME)
    raw = _IMPORTER.read_stable(path, MAX_MANIFEST_BYTES)
    value = parse_json(raw, MAX_MANIFEST_BYTES)
    validate_manifest_shape(value)
    return value, raw


def verify_bundle(bundle_root: str | Path) -> dict:
    root = _IMPORTER.existing_path(str(bundle_root), directory=True)
    manifest, raw = _read_bundle_manifest(root)
    expected = {row["path"]: row for row in manifest["files"]}
    observed = set()
    observed_dirs = set()
    total = 0
    try:
        for directory, dirs, files in os.walk(root, followlinks=False):
            current = Path(directory)
            for name in (*dirs, *files):
                item = current / name
                info = item.lstat()
                if item.is_symlink() or getattr(info, "st_file_attributes", 0) & 0x400:
                    fail("bundle-reparse-path")
            for name in dirs:
                observed_dirs.add(_relative_posix_path((current / name).relative_to(root).as_posix()))
            for name in files:
                item = current / name
                relative_raw = item.relative_to(root).as_posix()
                if relative_raw == MANIFEST_NAME:
                    continue
                relative = _relative_posix_path(relative_raw)
                if relative not in expected:
                    fail("bundle-unexpected-file")
                row = expected[relative]
                spec = _file_spec(item, row["sha256"])
                if spec["size"] != row["size"]:
                    fail("bundle-file-size-mismatch")
                observed.add(relative)
                total += spec["size"]
                if total > MAX_TOTAL_BYTES or len(observed) > MAX_FILE_COUNT:
                    fail("bundle-size-limit")
    except OSError:
        fail("bundle-inventory-unavailable")
    if observed != set(expected):
        fail("bundle-inventory-incomplete")
    required_dirs = set()
    for path in expected:
        parts = path.split("/")
        for idx in range(1, len(parts)):
            required_dirs.add("/".join(parts[:idx]))
    if observed_dirs != required_dirs:
        fail("bundle-directory-inventory-mismatch")
    return {
        "verified": True,
        "manifest_sha256": sha256_bytes(raw),
        "file_count": len(expected),
        "total_bytes": total,
    }


def _relative_posix_path(value: str) -> str:
    return _portable_relative(value, allow_root=False)


def _assert_sources_unchanged(plan: dict) -> None:
    for row in plan["copies"].values():
        if row["source"] is not None:
            spec = _file_spec(row["source"], row["sha256"])
            if spec["size"] != row["size"]:
                fail("bundle-source-size-changed")
        elif sha256_bytes(row["raw"]) != row["sha256"]:
            fail("bundle-generated-input-changed")
    context = plan.get("source_context")
    if context is not None:
        if _IMPORTER.digest_file(context["profile_path"]) != context["profile_sha256"]:
            fail("profile-changed-during-plan")
        if context.get("sqlite_summary") is not None:
            if _sqlite_summary(context) != context["sqlite_summary"]:
                fail("formal-store-changed-during-plan")
        elif _IMPORTER.digest_file(context["store_path"]) != context["store_sha256"]:
            fail("formal-store-changed-during-plan")


def _write_copy(root: Path, row: dict) -> None:
    relative = _portable_relative(row["path"])
    target = root.joinpath(*relative.split("/"))
    cursor = root
    for part in relative.split("/")[:-1]:
        cursor = cursor / part
        if not os.path.lexists(cursor):
            cursor.mkdir()
        try:
            info = cursor.lstat()
        except OSError:
            fail("bundle-directory-create-failed")
        if cursor.is_symlink() or getattr(info, "st_file_attributes", 0) & 0x400 or not cursor.is_dir():
            fail("bundle-directory-create-failed")
    try:
        if os.path.lexists(target):
            fail("bundle-target-exists")
        with target.open("xb") as out:
            digest = hashlib.sha256()
            size = 0
            if row["source"] is None:
                raw = row["raw"]
                out.write(raw)
                digest.update(raw)
                size = len(raw)
            else:
                source = _IMPORTER.existing_path(row["source"])
                with source.open("rb") as stream:
                    before = os.fstat(stream.fileno())
                    identity = (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
                    while True:
                        block = stream.read(1024 * 1024)
                        if not block:
                            break
                        out.write(block)
                        digest.update(block)
                        size += len(block)
                    after = os.fstat(stream.fileno())
                final = source.lstat()
                final_identity = (final.st_dev, final.st_ino, final.st_size, final.st_mtime_ns)
                if identity != final_identity or (after.st_dev, after.st_ino, after.st_size,
                        after.st_mtime_ns) != identity:
                    fail("bundle-source-drift-during-copy")
            out.flush()
            os.fsync(out.fileno())
    except OSError:
        fail("bundle-copy-failed-retained")
    if size != row["size"] or digest.hexdigest() != row["sha256"]:
        fail("bundle-copy-verification-failed-retained")


def apply_bundle_plan(plan: dict) -> dict:
    destination = plan["destination"]
    _IMPORTER.validate_destination(str(destination))
    _IMPORTER.assert_destination_disjoint(destination, plan["protected"])
    _assert_sources_unchanged(plan)
    try:
        destination.mkdir(exist_ok=False)
    except OSError:
        fail("bundle-destination-create-failed")
    try:
        for row in sorted(plan["copies"].values(), key=lambda item: item["path"]):
            _write_copy(destination, row)
        manifest_path = destination / MANIFEST_NAME
        raw = plan["manifest_raw"]
        if sha256_bytes(raw) != sha256_bytes(_json_bytes(plan["manifest"])):
            fail("bundle-manifest-drift-retained")
        with manifest_path.open("xb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        result = verify_bundle(destination)
    except Exception:
        # Preserve an incomplete new output for inspection; never delete or roll back.
        raise
    return result


def plan_summary(plan: dict, *, applied: bool = False, verification: dict | None = None) -> dict:
    manifest_sha = sha256_bytes(plan["manifest_raw"])
    return {
        "format_version": 1,
        "planned": not applied,
        "applied": applied,
        "manifest_sha256": manifest_sha,
        "profile_sha256": plan["profile_sha256"],
        "adapter_sha256": plan["adapter_sha256"],
        "qualification_sha256": plan["qualification_sha256"],
        "file_count": len(plan["copies"]),
        "total_bytes": sum(row["size"] for row in plan["copies"].values()),
        "module_update_count": len(plan["module_updates"]),
        "launch_update_count": len(plan["launch_updates"]),
        "extra_file_count": len(plan["extra_records"]),
        "verified": bool(verification and verification.get("verified")),
    }


SQLITE_ACTIVATION_HELPERS = (
    'tools/deploy/first_run.py',
    'tools/deploy/save_archive.py',
    'tools/deploy/save_inventory.py',
    'tools/deploy/save_inventory_catalog.py',
    'tools/deploy/migrate_sqlite_save.py',
    'tools/deploy/legacy_json_bridge.py',
    'tools/deploy/activate_sqlite_instance.py',
    'tools/deploy/sqlite_activation_journal.py',
    'tools/deploy/sqlite_promotion_source.py',
    'tools/deploy/sqlite_promotion_verify.py',
)


def sqlite_activation_helpers():
    """Exact reviewed historical reader closure, shared by CLI and build QA."""
    from tools.deploy.legacy_json_bridge import verify_reader
    legacy = verify_reader()
    return (*SQLITE_ACTIVATION_HELPERS,
            'tools/deploy/legacy_v1/legacy-manifest.json',
            'tools/deploy/legacy_v1/README.md',
            *('tools/deploy/legacy_v1/' + row['path'] for row in legacy['files']))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--profile-sha", required=True)
    parser.add_argument("--adapter-build", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--module-update", action="append", default=[])
    parser.add_argument("--launch-update", action="append", default=[])
    parser.add_argument("--extra-file", action="append", default=[])
    parser.add_argument("--include-sqlite-activation", action="store_true",
                        help="Include reviewed offline activation helpers in the immutable plan.")
    parser.add_argument("--apply", action="store_true",
                        help="create the new output directory; default is plan-only")
    args = parser.parse_args(argv)
    try:
        updates = _IMPORTER.parse_module_updates(args.module_update)
        launch_updates = parse_launch_updates(args.launch_update)
        extras = parse_extra_files(args.extra_file)
        if args.include_sqlite_activation:
            for relative in sqlite_activation_helpers():
                digest = _IMPORTER.digest_file(_IMPORTER.existing_path(ROOT / relative))
                if relative in extras and extras[relative] != digest:
                    fail("activation-helper-pin-mismatch")
                extras[relative] = digest
        plan = build_portable_plan(args.profile, args.profile_sha, args.adapter_build,
                                   args.output, module_updates=updates, extra_files=extras,
                                   launch_updates=launch_updates)
        if args.include_sqlite_activation and not set(_IMPORTER.SQLITE_MODULE_PATHS) <= set(plan['module_records']):
            fail("activation-sqlite-modules-required")
        verification = None
        applied = False
        if args.apply:
            verification = apply_bundle_plan(plan)
            applied = True
        print(json.dumps(plan_summary(plan, applied=applied, verification=verification),
                         sort_keys=True, separators=(",", ":")))
        return 0
    except (OSError, ValueError, TypeError, KeyError) as error:
        # Error strings are fixed codes; never print paths or input contents.
        code = str(error)
        safe_code = code if re.fullmatch(r"[a-z0-9-]{1,96}", code) else "portable-bundle-failed"
        print(json.dumps({"format_version": 1, "error": safe_code},
                         sort_keys=True, separators=(",", ":")))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
