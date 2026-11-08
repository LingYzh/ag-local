"""Plan or import one pinned legacy installation; never writes the existing save.

--apply requires --private-parent-ready: caller attests that the destination's
existing parent has already been restricted and verified for the current user,
AGLocalLab and SYSTEM. This flag is an attestation, not an ACL inspection.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import types
import uuid

ROOT = Path(__file__).resolve().parents[2]
HASH = re.compile(r"[0-9a-f]{64}\Z")
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\Z")
FIELDS = {"format_version", "installation_id", "strategy", "application_root", "data_root", "control_root",
          "client_root", "client_logs_root", "reference_root", "lab_root", "runtime_root", "account_name",
          "account_profile", "account_ownership_path", "network_guard_path", "base_certificate_directory",
          "open_certificate_directory", "prior_summary_path", "prior_run_directory"}
PROFILE_FIELDS = {"format_version", "python", "approved_manifest", "client_plan_template", "launch_files",
                  "guard_hashes", "data_root", "store_path", "ttl_seconds"}
LAUNCH = ("tools/lab/run_local_service.py", "tools/lab/local_service_binding.py",
          "tools/lab/run_sdk_initialization_login.py", "tools/runtime/build_phase_manifest.py",
          "tools/lab/start-local-service.ps1", "tools/lab/start-client-initialization-login.ps1",
          "Start-Local-Service.bat")
V2_EXTRA = ("tools/lab/deployment_instance.py", "tools/lab/deployment-instance.ps1",
            "tools/lab/deployment-client-verification.ps1", "tools/lab/client-network-guard.ps1")
PROVENANCE_TOOLS = ("tools/lab/initialize-client-sdk-cache.ps1", "tools/lab/client-certificate-trust.ps1",
                    "tools/lab/client-startup-certificate-trust.ps1")
CHANGED_LAUNCH = {"tools/lab/run_local_service.py", "tools/lab/run_sdk_initialization_login.py",
                  "tools/lab/start-local-service.ps1", "tools/lab/start-client-initialization-login.ps1"}
CHANGED_MODULES = {"v5_server.business.h07_local_initialization", "v5_server.business.h05_tls_resources_probe"}
GUARDS = {"SDK-cache-ownership.json", "local-sdk-cache-seed.json", "local-initialization-session.json",
          "local-hall-seed-v5.json", "h07-content-config-v5.json", "sdk-initialization-login-config.json"}
PRIOR = ("profile-probe.json", "helper-status.json", "client-observation.json")
HEALTH_ROLES = ("local_sdk_cache_seed", "sdk_token_response", "local_mix_identity", "local_session_config",
                "schema", "voice_package_list", "voice_hash_ja", "voice_hash_zh", "content_config", "seed",
                "login_plan", "settings_store_config", "navigation_catalog", "progression_catalog")
MASTER_PATHS = {
    "sdk_token_response": "token-response-policy-v2.json", "local_mix_identity": "local-mix-identity-v2.json",
    "local_session_config": "local-initialization-session.json", "content_config": "h07-content-config-v5.json",
    "seed": "local-hall-seed-v5.json", "login_plan": "h07-login-plan-v5.json",
    "settings_store_config": "h07-settings-store-config-v7.json",
    "navigation_catalog": "h07-navigation-catalog-v5-backhome-20261031.json",
    "progression_catalog": "h07-progression-catalog-v1.json",
    "voice_package_list": "voice-manifest-source-20261016-b/voice_package_list_307_321.bytes",
    "voice_hash_ja": "voice-index-source-20261016-a/voice_hash_ja_30700321.bytes",
    "voice_hash_zh": "voice-index-source-20261016-a/voice_hash_zh_30700321.bytes",
}
DATA_ARTIFACT_PATHS = {
    "sdk_token_response": "sdk-token-response.json", "local_mix_identity": "local-mix-identity-v2.json",
    "local_session_config": "local-initialization-session.json", "content_config": "h07-content-config-v5.json",
    "seed": "local-hall-seed-v5.json", "login_plan": "h07-login-plan-v5.json",
    "settings_store_config": "h07-settings-store-config-v7.json",
    "navigation_catalog": "h07-navigation-catalog-v4-supplies-20261022.json",
    "progression_catalog": "h07-progression-catalog-v1.json",
    "voice_package_list": "voice_package_list_307_321.bytes",
    "voice_hash_ja": "voice_hash_ja_30700321.bytes", "voice_hash_zh": "voice_hash_zh_30700321.bytes",
}


def fail(code):
    raise ValueError(code)


def pairs(rows):
    result = {}
    for key, value in rows:
        if key in result:
            fail("duplicate-json-key")
        result[key] = value
    return result


def parse(raw):
    try:
        return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=pairs,
                          parse_constant=lambda _: fail("invalid-json-number"))
    except (UnicodeError, ValueError, RecursionError):
        fail("invalid-json")


def path_text(value):
    if type(value) is not str or not value or "\0" in value:
        fail("path-invalid")
    path = Path(value)
    if (not path.is_absolute() or ".." in path.parts or str(path) != value
            or (os.name == "nt" and (value.startswith(("\\\\", "//")) or not path.drive))):
        fail("path-invalid")
    return path


def existing(value, directory=False):
    path = path_text(str(value))
    for part in (path, *path.parents):
        info = part.lstat()
        if part.is_symlink() or getattr(info, "st_file_attributes", 0) & 0x400:
            fail("reparse-path")
    if path.resolve(strict=True) != path or (not path.is_dir() if directory else not path.is_file()):
        fail("path-invalid")
    return path


def read(path, limit):
    path = existing(path)
    with path.open("rb") as stream:
        before = os.fstat(stream.fileno())
        if before.st_size > limit:
            fail("input-size-invalid")
        raw = stream.read(before.st_size + 1)
        after = os.fstat(stream.fileno())
    if len(raw) != before.st_size or (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        fail("input-drift")
    return raw


def digest(path):
    path = existing(path)
    result = hashlib.sha256()
    with path.open("rb") as stream:
        before = os.fstat(stream.fileno())
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
        after = os.fstat(stream.fileno())
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        fail("input-drift")
    return result.hexdigest()


def verified(spec):
    if (type(spec) is not dict or set(spec) != {"path", "sha256"} or type(spec["sha256"]) is not str
            or not HASH.fullmatch(spec["sha256"])):
        fail("file-binding-invalid")
    path = existing(path_text(spec["path"]))
    if digest(path) != spec["sha256"]:
        fail("file-binding-changed")
    return path


def _copy(plan, source, target, expected=None):
    source = existing(source)
    actual = digest(source)
    if expected is not None and actual != expected:
        fail("file-binding-changed")
    if target in plan and plan[target][1] != actual:
        fail("destination-collision")
    plan[target] = (source, actual)


def expected_hash(value):
    if type(value) is not str or not HASH.fullmatch(value):
        fail("file-binding-invalid")
    return value


def plan_import(source_profile, destination, deployment_template, accept_current=False, copy_application=False):
    dest = path_text(str(destination))
    existing(dest.parent, directory=True)
    if os.path.lexists(dest):
        fail("destination-exists")
    profile_path = existing(source_profile)
    profile = parse(read(profile_path, 128 * 1024))
    template = parse(read(existing(deployment_template), 32 * 1024))
    if (type(profile) is not dict or set(profile) != PROFILE_FIELDS or type(profile["format_version"]) is not int
            or profile["format_version"] != 1 or type(profile["launch_files"]) is not dict
            or set(profile["launch_files"]) != set(LAUNCH) or type(profile["guard_hashes"]) is not dict
            or set(profile["guard_hashes"]) != GUARDS or (profile["ttl_seconds"] is not None
            and (type(profile["ttl_seconds"]) is not int or not 30 <= profile["ttl_seconds"] <= 3600))):
        fail("profile-invalid")
    if (type(template) is not dict or set(template) != FIELDS or type(template["format_version"]) is not int
            or template["format_version"] != 1 or type(template["installation_id"]) is not str
            or not UUID.fullmatch(template["installation_id"]) or template["strategy"] != "legacy-account"
            or template["account_name"] != "AGLocalLab" or template["application_root"] != str(ROOT)):
        fail("deployment-template-invalid")
    for field in ("client_root", "account_profile", "reference_root", "base_certificate_directory",
                  "open_certificate_directory", "prior_run_directory"):
        existing(path_text(template[field]), directory=True)
    for field in ("account_ownership_path", "network_guard_path", "prior_summary_path"):
        existing(path_text(template[field]))
    for field in ("data_root", "control_root", "client_logs_root", "lab_root", "runtime_root"):
        path_text(template[field])
    source_reference = Path(template["reference_root"])
    source_data = existing(path_text(profile["data_root"]), directory=True)
    store = existing(path_text(profile["store_path"]))
    for relative, old_hash in profile["launch_files"].items():
        actual = digest(ROOT / relative)
        if type(old_hash) is not str or not HASH.fullmatch(old_hash):
            fail("launch-hash-invalid")
        if actual != old_hash and not (accept_current and relative in CHANGED_LAUNCH):
            fail("launch-source-changed")
    launch = {relative: digest(ROOT / relative) for relative in (*LAUNCH, *V2_EXTRA)}
    verified(profile["python"])
    approved_path = verified(profile["approved_manifest"])
    approved = parse(read(approved_path, 16 * 1024 * 1024))
    template_path = verified(profile["client_plan_template"])
    client_template = parse(read(template_path, 128 * 1024))
    if (type(approved) is not dict or approved.get("format_version") != 3 or approved.get("phase") != "initialization"
            or approved.get("entry") != "v5_server.business.h07_local_initialization"
            or type(approved.get("modules")) is not dict or type(approved.get("artifacts")) is not dict
            or type(approved.get("runtime")) is not dict or type(client_template) is not dict
            or len(client_template) != 38 or approved["runtime"].get("executable") != profile["python"]):
        fail("approved-invalid")
    listeners = approved.get("listeners")
    capabilities = ("sdk", "gateway", "authentication", "battle_udp")
    if type(listeners) is not list or len(listeners) != 4:
        fail("listeners-invalid")
    ports = set()
    for row, capability in zip(listeners, capabilities):
        if (type(row) is not dict or set(row) != {"capability", "address", "port"}
                or row["capability"] != capability or row["address"] != "127.0.0.1"
                or type(row["port"]) is not int or not 1024 <= row["port"] <= 65535 or row["port"] in ports):
            fail("listeners-invalid")
        ports.add(row["port"])
    handlers = approved.get("handlers")
    if (type(handlers) is not dict or set(handlers) != set(capabilities)
            or any(type(handlers[key]) is not list or not handlers[key]
                   for key in capabilities)
            or any(type(item) is not str or not item for item in handlers["sdk"])
            or any(type(item) is not int for key in capabilities[1:] for item in handlers[key])):
        fail("handlers-invalid")
    for role in HEALTH_ROLES:
        if role == "settings_store_config":
            continue
        if (role not in approved["artifacts"] or type(approved["artifacts"][role]) is not dict
                or client_template.get(role + "_sha256") != approved["artifacts"][role].get("sha256")):
            fail("client-template-mismatch")
    if approved["bootstrap"].get("path") != str(ROOT / "v5_server/bootstrap/phase_runtime.py"):
        fail("bootstrap-path-invalid")
    verified(approved["bootstrap"])
    copies = {}
    modules = {}
    module_hashes = {}
    source_tree = ast.parse(read(ROOT / "tools/lab/run_sdk_initialization_login.py", 2 * 1024 * 1024))
    assignments = [node for node in source_tree.body if isinstance(node, ast.Assign)
                   and any(isinstance(target, ast.Name) and target.id == "MODULE_PATHS" for target in node.targets)]
    if len(assignments) != 1:
        fail("module-contract-invalid")
    expected_modules = ast.literal_eval(assignments[0].value)
    if type(expected_modules) is not dict or set(approved["modules"]) != set(expected_modules):
        fail("module-contract-invalid")
    for name, spec in approved["modules"].items():
        if type(name) is not str or not re.fullmatch(r"v5_server(?:\.[a-zA-Z0-9_]+)*", name):
            fail("module-invalid")
        expected = ROOT / expected_modules[name]
        if type(spec) is not dict or set(spec) != {"path", "sha256"} or spec.get("path") != str(expected) or not HASH.fullmatch(str(spec.get("sha256", ""))):
            fail("module-binding-invalid")
        current = digest(expected)
        if current != spec["sha256"] and not (accept_current and name in CHANGED_MODULES):
            fail("module-changed")
        modules[name] = str(expected)
        module_hashes[name] = current
    runtime = approved["runtime"]
    if set(runtime) != {"executable", "base_prefix", "search_paths", "files", "lock"}:
        fail("runtime-invalid")
    base = existing(path_text(runtime["base_prefix"]), directory=True)
    if any(dest.is_relative_to(parent) for parent in (ROOT, base, source_data, source_reference)):
        fail("destination-inside-source")
    runtime_lock = parse(read(verified(runtime["lock"]), 65536))
    if (type(runtime_lock) is not dict or set(runtime_lock) != {"format_version", "implementation", "python", "installed_dependencies", "site_enabled"}
            or type(runtime_lock["format_version"]) is not int or runtime_lock["format_version"] != 1
            or type(runtime_lock["implementation"]) is not str or not runtime_lock["implementation"]
            or type(runtime_lock["python"]) is not str or not runtime_lock["python"]
            or type(runtime_lock["installed_dependencies"]) is not list or runtime_lock["installed_dependencies"] != []
            or runtime_lock["site_enabled"] is not False):
        fail("runtime-lock-invalid")
    if type(runtime["files"]) is not list or not runtime["files"]:
        fail("runtime-invalid")
    inventory = {}
    for spec in runtime["files"]:
        source = verified(spec)
        try:
            relative = source.relative_to(base)
        except ValueError:
            fail("runtime-outside-base")
        if str(relative) in inventory:
            fail("runtime-duplicate")
        inventory[str(relative)] = spec["sha256"]
        _copy(copies, source, dest / "runtime" / relative, spec["sha256"])
    actual_files = set()
    def walk_error(error):
        raise error
    for directory, dirs, files in os.walk(base, followlinks=False, onerror=walk_error):
        for name in (*dirs, *files):
            item = Path(directory) / name
            info = item.lstat()
            if item.is_symlink() or getattr(info, "st_file_attributes", 0) & 0x400:
                fail("runtime-reparse")
        actual_files.update(str((Path(directory) / name).relative_to(base)) for name in files)
    if actual_files != set(inventory) or "python.exe" not in inventory:
        fail("runtime-file-set-changed")
    if (type(runtime["search_paths"]) is not list or not runtime["search_paths"]
            or any(not path_text(item).is_relative_to(base) for item in runtime["search_paths"])
            or len(set(runtime["search_paths"])) != len(runtime["search_paths"])):
        fail("runtime-search-path-invalid")
    artifacts = {}
    for role, spec in approved["artifacts"].items():
        if type(role) is not str or not re.fullmatch(r"[a-z][a-z0-9_]*", role):
            fail("artifact-role-invalid")
        source = verified(spec)
        if role == "schema":
            if source != ROOT / "v5_server/artifacts/app307-resource321-static/schema.json":
                fail("schema-path-invalid")
            target = source
        elif role == "local_sdk_cache_seed":
            target = dest / "data" / "local-sdk-cache-seed.json"
            _copy(copies, source, target, spec["sha256"])
        else:
            if role in MASTER_PATHS and source != source_reference / MASTER_PATHS[role]:
                fail("master-artifact-path-invalid")
            target = (dest / "reference" / source.relative_to(source_reference)
                      if role != "sdk_probe_config" and source.is_relative_to(source_reference)
                      else dest / "reference" / "imported" / role / source.name)
            _copy(copies, source, target, spec["sha256"])
        artifacts[role] = str(target)
    for name, expected in profile["guard_hashes"].items():
        _copy(copies, source_data / name, dest / "data" / name, expected_hash(expected))
    settings = parse(read(verified(approved["artifacts"]["settings_store_config"]), 256 * 1024))
    save = parse(read(store, 256 * 1024))
    if (type(settings) is not dict or settings.get("format_version") != 7 or settings.get("path") != str(store)
            or type(save) is not dict or save.get("format_version") != 7 or save.get("binding") != settings.get("binding")):
        fail("store-binding-invalid")
    summary_source = Path(template["prior_summary_path"])
    summary_raw = read(summary_source, 16 * 1024 * 1024)
    if hashlib.sha256(summary_raw).hexdigest() != client_template.get("prior_summary_sha256"):
        fail("prior-summary-mismatch")
    summary = parse(summary_raw)
    records = summary.get("input_records") if type(summary) is dict else None
    if type(records) is not list:
        fail("prior-records-invalid")
    rows = [row for row in records if type(row) is dict and row.get("name") in PRIOR]
    if len(rows) != 3 or {row["name"] for row in rows} != set(PRIOR):
        fail("prior-records-invalid")
    for row in rows:
        _copy(copies, Path(template["prior_run_directory"]) / row["name"], dest / "reference" / "prior" / row["name"], expected_hash(row.get("sha256")))
    _copy(copies, summary_source, dest / "reference" / "prior" / "summary.json", client_template["prior_summary_sha256"])
    for field in ("account_ownership_path", "network_guard_path"):
        _copy(copies, Path(template[field]), dest / "reference" / "ownership" / (field + ".json"))
    for prefix, field in (("", "base_certificate_directory"), ("open_", "open_certificate_directory")):
        source = Path(template[field])
        target = dest / "reference" / "ownership" / ("open-certificate" if prefix else "base-certificate")
        for name, key in (("server-cert.cer", prefix + "certificate_der_sha256"),
                          ("trust-ownership.json", prefix + "trust_ownership_sha256")):
            _copy(copies, source / name, target / name, expected_hash(client_template.get(key)))
    _copy(copies, template_path, dest / "control" / "client-plan-template.json", profile["client_plan_template"]["sha256"])
    if any(source == store for source, _ in copies.values()):
        fail("save-copy-forbidden")
    app_root = dest / "application" if copy_application else ROOT
    if copy_application:
        app_files = set((*LAUNCH, *V2_EXTRA, *PROVENANCE_TOOLS, "v5_server/bootstrap/phase_runtime.py",
                         "v5_server/artifacts/app307-resource321-static/schema.json", *expected_modules.values()))
        provenance_hashes = dict(zip(PROVENANCE_TOOLS, (client_template.get("cache_initializer_sha256"),
                                client_template.get("trust_tool_sha256"), client_template.get("open_trust_tool_sha256"))))
        for relative in sorted(app_files):
            _copy(copies, ROOT / relative, app_root / relative,
                  expected_hash(provenance_hashes[relative]) if relative in provenance_hashes else None)
        modules = {name: str(app_root / relative) for name, relative in expected_modules.items()}
        artifacts["schema"] = str(app_root / "v5_server/artifacts/app307-resource321-static/schema.json")
    layout = dict(template, application_root=str(app_root), data_root=str(dest / "data"), control_root=str(dest / "control"),
                  reference_root=str(dest / "reference"), runtime_root=str(dest / "runtime"),
                  client_logs_root=str(dest / "client-logs"), lab_root=str(dest),
                  account_ownership_path=str(dest / "reference/ownership/account_ownership_path.json"),
                  network_guard_path=str(dest / "reference/ownership/network_guard_path.json"),
                  prior_summary_path=str(dest / "reference/prior/summary.json"),
                  prior_run_directory=str(dest / "reference/prior"),
                  base_certificate_directory=str(dest / "reference/ownership/base-certificate"),
                  open_certificate_directory=str(dest / "reference/ownership/open-certificate"))
    return {"destination": dest, "profile": profile, "approved": approved, "layout": layout,
            "copies": copies, "modules": modules, "module_hashes": module_hashes, "artifacts": artifacts, "inventory": inventory,
            "runtime_lock": runtime_lock,
            "runtime_search_paths": [str(dest / "runtime" / path_text(item).relative_to(base)) for item in runtime["search_paths"]],
            "launch": launch, "source_profile_sha256": digest(profile_path), "store_sha256": digest(store)}


def apply_import(plan):
    dest = plan["destination"]
    existing(dest.parent, directory=True)
    dest.mkdir(exist_ok=False)
    for target, (source, expected) in plan["copies"].items():
        target.parent.mkdir(parents=True, exist_ok=True)
        # Exclusive creation prevents overwriting another copied asset.
        with existing(source).open("rb") as reader, target.open("xb") as writer:
            shutil.copyfileobj(reader, writer, 1024 * 1024)
        if digest(target) != expected or digest(source) != expected:
            fail("copy-hash-mismatch")
    for name in ("data", "control", "reference", "runtime", "client-logs"):
        (dest / name).mkdir(exist_ok=True)
    if digest(Path(plan["profile"]["store_path"])) != plan["store_sha256"]:
        fail("store-changed")
    for relative, expected in plan["launch"].items():
        if digest(ROOT / relative) != expected:
            fail("launch-source-changed")
    app_root = Path(plan["layout"]["application_root"])
    builder_path = app_root / "tools/runtime/build_phase_manifest.py"
    # Load the exact copied builder, so its bootstrap root belongs to this instance.
    if app_root != ROOT:
        builder_raw = read(builder_path, 2 * 1024 * 1024)
        if hashlib.sha256(builder_raw).hexdigest() != plan["launch"]["tools/runtime/build_phase_manifest.py"]:
            fail("copied-builder-changed")
        builder = types.ModuleType("deployment_manifest_builder")
        builder.__file__ = str(builder_path)
        exec(compile(builder_raw, str(builder_path), "exec"), builder.__dict__)
    else:
        sys.path.insert(0, str(ROOT))
        from tools.runtime import build_phase_manifest as builder
    run = dest / "control" / ("initialization-login-approved-" + str(uuid.uuid4()))
    run.mkdir()
    approved = plan["approved"]
    config = {key: approved[key] for key in ("phase", "entry", "listeners", "handlers")}
    artifacts = dict(plan["artifacts"])
    # Both approved and live manifests must carry their probe config directly in cwd.
    # Moving it to the reference store breaks the exact per-run layout contract.
    probe_raw = read(Path(artifacts["sdk_probe_config"]), 4096)
    probe_path = run / "sdk-probe-config.json"
    with probe_path.open("xb") as stream:
        stream.write(probe_raw)
    artifacts["sdk_probe_config"] = str(probe_path)
    config.update(modules=plan["modules"], artifacts=artifacts)
    python = dest / "runtime" / "python.exe"
    binding, _ = builder.build(config, python, plan["inventory"]["python.exe"], run / "binding", run)
    manifest = parse(read(Path(binding["path"]), 16 * 1024 * 1024))
    observed = {str(Path(row["path"]).relative_to(dest / "runtime")): row["sha256"] for row in manifest["runtime"]["files"]}
    if (manifest["runtime"]["base_prefix"] != str(dest / "runtime") or observed != plan["inventory"]
            or manifest["runtime"]["search_paths"] != plan["runtime_search_paths"]
            or parse(read(verified(manifest["runtime"]["lock"]), 65536)) != plan["runtime_lock"]
            or manifest["listeners"] != approved["listeners"] or manifest["handlers"] != approved["handlers"]
            or set(manifest["modules"]) != set(approved["modules"]) or set(manifest["artifacts"]) != set(approved["artifacts"])
            or any(manifest["modules"][name]["sha256"] != expected for name, expected in plan["module_hashes"].items())
            or any(manifest["artifacts"][role]["sha256"] != spec["sha256"] for role, spec in approved["artifacts"].items())
            or manifest["bootstrap"]["sha256"] != approved["bootstrap"]["sha256"]):
        fail("generated-manifest-mismatch")
    # Establish a complete initial DATA binding. Runtime's CAS installer upgrades
    # an existing, verified binding; it deliberately cannot invent missing inputs.
    initial_plan = parse(read(dest / "control/client-plan-template.json", 128 * 1024))
    initial_plan.update(instance_id=run.name[-36:], manifest_sha256=binding["sha256"],
                        settings_store_config_sha256=manifest["artifacts"]["settings_store_config"]["sha256"])
    initial_data = {"sdk-initialization-login.json": (json.dumps(initial_plan, indent=2) + "\n").encode("utf-8"),
                    "sdk-initialization-login-phase-manifest.json": read(Path(binding["path"]), 16 * 1024 * 1024)}
    for role, filename in DATA_ARTIFACT_PATHS.items():
        initial_data[filename] = read(verified(manifest["artifacts"][role]), 32 * 1024 * 1024)
    for filename, raw in initial_data.items():
        target = dest / "data" / filename
        if target.exists():
            if read(target, 32 * 1024 * 1024) != raw:
                fail("initial-data-collision")
        else:
            with target.open("xb") as stream:
                stream.write(raw)
    if digest(Path(plan["profile"]["store_path"])) != plan["store_sha256"]:
        fail("store-changed")
    deployment_path = dest / "control" / "deployment.json"
    deployment_raw = (json.dumps(plan["layout"], indent=2) + "\n").encode("utf-8")
    deployment_path.write_bytes(deployment_raw)
    profile = dict(plan["profile"], format_version=2, python=manifest["runtime"]["executable"],
                   approved_manifest=binding, client_plan_template={"path": str(dest / "control/client-plan-template.json"),
                   "sha256": plan["profile"]["client_plan_template"]["sha256"]}, launch_files=plan["launch"],
                   data_root=str(dest / "data"), deployment_instance={"path": str(deployment_path),
                   "sha256": hashlib.sha256(deployment_raw).hexdigest()})
    profile_path = dest / "control" / "profile.json"
    profile_raw = (json.dumps(profile, indent=2) + "\n").encode("utf-8")
    profile_path.write_bytes(profile_raw)
    desktop = {"version": 1, "profilePath": str(profile_path), "profileSha256": hashlib.sha256(profile_raw).hexdigest(),
               "entryPoint": str(app_root / "tools/lab/run_local_service.py")}
    (dest / "control" / "desktop-runtime.json").write_text(json.dumps(desktop, indent=2) + "\n", encoding="utf-8")
    return {"destination": str(dest), "profile": str(profile_path), "profile_sha256": desktop["profileSha256"],
            "deployment": str(deployment_path), "deployment_sha256": profile["deployment_instance"]["sha256"],
            "store_sha256": plan["store_sha256"], "copied_files": len(plan["copies"]),
            "runtime_files": len(plan["inventory"]), "installation_id": plan["layout"]["installation_id"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-profile", required=True)
    parser.add_argument("--destination", required=True)
    parser.add_argument("--deployment-template", required=True)
    parser.add_argument("--accept-current-launch-sources", action="store_true")
    parser.add_argument("--copy-application", action="store_true", help="copy only the admitted application sources and schema into the new instance")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--private-parent-ready", action="store_true", help="attest that the existing parent ACL is restricted and verified; no automatic ACL validation")
    args = parser.parse_args()
    if args.apply and not args.private_parent_ready:
        parser.error("--apply requires --private-parent-ready (caller must first restrict and verify the parent ACL)")
    try:
        plan = plan_import(args.source_profile, args.destination, args.deployment_template, args.accept_current_launch_sources, args.copy_application)
        result = apply_import(plan) if args.apply else {"mode": "plan", "destination": str(plan["destination"]),
                 "source_profile_sha256": plan["source_profile_sha256"], "store_sha256": plan["store_sha256"],
                 "copied_files": len(plan["copies"]), "runtime_files": len(plan["inventory"]),
                 "installation_id": plan["layout"]["installation_id"]}
        print(json.dumps(result, ensure_ascii=True))
        return 0
    except Exception as error:
        code = str(error) if isinstance(error, ValueError) and re.fullmatch(r"[a-z][a-z0-9-]{0,63}", str(error)) else type(error).__name__
        print("Import failed; original save was not written. Any destination created is retained for review: " + code, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
