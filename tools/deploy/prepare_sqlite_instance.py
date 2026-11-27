"""Prepare an isolated, non-active SQLite QA instance from pinned source inputs.

The migration result must name an already validated, sealed SQLite candidate.
Its database is referenced in place and is never copied or hashed by this tool.
The output is exclusive and is not registered in the desktop save catalog.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import uuid

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.deploy import import_current_user_instance as importer
from tools.lab import local_service_binding as binding
from tools.lab import run_sdk_initialization_login as controller
from tools.lab.run_local_service import V4_LAUNCH_PATHS
from v5_server.business.h09_sqlite_store import SQLiteStateStore, fork_verified_save


def _digest(path):
    return importer.digest_file(path)


def _json(raw):
    return importer.parse_json(raw, 32 * 1024 * 1024)


def _bytes(value):
    return (json.dumps(value, ensure_ascii=True, indent=2, allow_nan=False) + "\n").encode("ascii")


def _write(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    return {"path": str(path), "sha256": hashlib.sha256(raw).hexdigest()}


def _copy(source, target, expected=None):
    source = importer.existing_path(source)
    # A reviewed artifact tree must never turn an active database into an
    # ordinary byte copy, including a database hidden under another suffix.
    with source.open('rb') as probe:
        if probe.read(16) == b'SQLite format 3\x00':
            raise ValueError('sqlite-byte-copy-forbidden')
    old = _digest(source)
    if expected is not None and old != expected:
        raise ValueError("source-pin-mismatch")
    target.parent.mkdir(parents=True, exist_ok=True)
    with source.open("rb") as reader, target.open("xb") as writer:
        shutil.copyfileobj(reader, writer, 1024 * 1024)
        writer.flush()
        os.fsync(writer.fileno())
    if _digest(target) != old or _digest(source) != old:
        raise ValueError("copy-drift")
    return {"path": str(target), "sha256": old}


def _tree(source, target):
    source = importer.existing_path(source, directory=True)
    target.mkdir(parents=True, exist_ok=True)
    for directory, children, files in os.walk(source, followlinks=False):
        base = Path(directory)
        importer.existing_path(base, directory=True)
        for child in children:
            importer.existing_path(base / child, directory=True)
        for name in files:
            src = base / name
            _copy(src, target / src.relative_to(source))


def _trusted_device_binding(root, deployment):
    from tools.deploy.first_run import device_certificates
    from tools.lab.current_user_runtime import actual_sid, verify_trust

    root = importer.existing_path(root, directory=True)
    sid = actual_sid()
    if deployment['current_user_sid'] != sid:
        raise ValueError('device-owner-mismatch')
    device = device_certificates(root, sid, reuse_only=True)
    directory = importer.existing_path(device['certificate_directory'], directory=True)
    route = {}
    artifacts = {}
    trust_tool_hash = _digest(ROOT / 'tools/deploy/device-certificates.ps1')
    for row in device['certificates']:
        name = row['name']
        prefix = 'open_' if name == 'open' else ''
        route.update({prefix + 'certificate_thumbprint': row['thumbprint'],
                      prefix + 'certificate_der_sha256': row['public_der_sha256'],
                      prefix + 'trust_ownership_sha256': device['manifest_sha256'],
                      prefix + 'trust_tool_sha256': trust_tool_hash})
        for role, suffix in (('certificate', 'cert'), ('private_key', 'key')):
            filename = f'{name}-{suffix}.pem'
            spec = {'path': str(directory / filename), 'sha256': row['files'][filename]}
            importer.verified_file(spec)
            artifacts[f'{name}_tls_{role}_pem'] = spec
    verify_trust({'approved': {'artifacts': artifacts}}, {'route': route})
    return directory, route, artifacts


def prepare(profile_path, profile_sha, migration_result, destination, *, formal_baseline_sha=None,
            formal_catalog=None, formal_catalog_sha=None, formal_expected_revision=None, formal_expected_commit=None,
            refresh=False, trusted_device_root=None):
    profile_path = importer.existing_path(profile_path)
    raw = importer.read_stable(profile_path, 128 * 1024)
    if hashlib.sha256(raw).hexdigest() != profile_sha:
        raise ValueError("source-profile-pin")
    profile = _json(raw)
    if (type(profile) is not dict or profile.get("format_version") not in ((4,) if refresh else (3, 4))
            or (profile.get('format_version') == 4 and profile.get('store_kind') != 'sqlite-events-v1')):
        raise ValueError("source-profile-invalid")
    source_sqlite_qa = profile['format_version'] == 4 and not refresh
    if source_sqlite_qa:
        if formal_baseline_sha is not None:
            raise ValueError('sqlite-qa-formal-invalid')
        from tools.deploy.sqlite_promotion_source import verify_old_profile
        verify_old_profile(profile_path, profile_sha, expected_version=4)
    deployment_path, _ = importer.verified_file(profile["deployment_instance"])
    deployment = _json(importer.read_stable(deployment_path, 32768))
    if deployment.get("format_version") != 2 or deployment.get("strategy") != "current-user-lightweight":
        raise ValueError("source-deployment-invalid")
    approved_path, _ = importer.verified_file(profile["approved_manifest"])
    approved = _json(importer.read_stable(approved_path, 16 * 1024 * 1024))
    template_path, _ = importer.verified_file(profile["client_plan_template"])
    template_raw = importer.read_stable(template_path, 128 * 1024)
    template = _json(template_raw)
    if refresh:
        if migration_result is not None or profile.get('store_kind') != 'sqlite-events-v1':
            raise ValueError('refresh-source-invalid')
        config_path, config_sha = importer.verified_file(approved['artifacts']['settings_store_config'])
        original_config_raw = importer.read_stable(config_path, 128 * 1024)
        config = _json(original_config_raw)
        if type(config) is not dict or config.get('format_version') != 8:
            raise ValueError('refresh-source-invalid')
    else:
        result = _json(importer.read_stable(importer.existing_path(migration_result), 32 * 1024 * 1024))
        config = result.get("config")
        if result.get("passed") is not True or type(config) is not dict or config.get("format_version") != 8:
            raise ValueError("migration-result-invalid")
    save_id = config.get("save_id")
    if (type(save_id) is not str or not importer.UUID4.fullmatch(save_id)
            or (save_id != deployment['installation_id'] if refresh else save_id == deployment['installation_id'])):
        raise ValueError("qa-save-identity-invalid")
    save_path = importer.existing_path(config.get("path"))
    expected_binding = {key: approved["artifacts"][role]["sha256"] for key, role in (
        ("session_config_sha256", "local_session_config"), ("seed_sha256", "seed"),
        ("content_config_sha256", "content_config"))}
    if config.get("storage_kind") != "sqlite-events-v1" or config.get("binding") != expected_binding:
        raise ValueError("sqlite-config-binding-invalid")
    if source_sqlite_qa:
        from tools.deploy.sqlite_promotion_verify import verify_pair
        backup = importer.existing_path(result.get('fork_source'))
        if (os.path.normcase(str(save_path)) == os.path.normcase(profile['store_path'])
                or os.path.normcase(str(backup)) in (os.path.normcase(str(save_path)), os.path.normcase(profile['store_path']))):
            raise ValueError('sqlite-qa-source-not-isolated')
        with SQLiteStateStore(backup, binding=expected_binding, save_id=deployment['installation_id'], readonly=True) as source:
            with SQLiteStateStore(save_path, binding=expected_binding, save_id=save_id, readonly=True) as target:
                verify_pair(source, target, result.get('fork_lineage'))
    with SQLiteStateStore(save_path, binding=expected_binding, save_id=save_id, readonly=True) as store:
        if not store.is_import_sealed():
            raise ValueError("sqlite-import-unsealed")
        save_revision, save_commit = store.revision, store.commit_id

    output = importer.validate_destination(destination)
    certificate_dir, certificate_route, certificate_artifacts = (
        _trusted_device_binding(trusted_device_root, deployment) if trusted_device_root is not None else (None, {}, {}))
    protected = [ROOT, Path(deployment["application_root"]), Path(deployment["data_root"]),
                 Path(deployment["control_root"]), Path(deployment["reference_root"]),
                 Path(deployment["runtime_root"]), Path(deployment["client_root"]),
                 Path(deployment["base_certificate_directory"]), Path(deployment["open_certificate_directory"]),
                 Path(deployment["application_root"]).parent / 'artifacts', save_path]
    if certificate_dir is not None:
        protected.append(certificate_dir.parent)
    # The workspace is an allowed parent for QA output; all other sources remain disjoint.
    importer.assert_destination_disjoint(output, protected[1:])
    formal = formal_baseline_sha is not None
    if formal and not refresh and certificate_dir is not None:
        raise ValueError('certificate-rotation-requires-sqlite-refresh')
    if refresh and not formal:
        raise ValueError('refresh-baseline-required')
    if formal:
        if (type(formal_expected_revision) is not int or formal_expected_revision < 0
                or type(formal_expected_commit) is not str or not formal_expected_commit
                or (save_revision, save_commit) != (formal_expected_revision, formal_expected_commit)):
            raise ValueError('qa-source-drift')
        from tools.deploy.sqlite_promotion_source import verify_old_profile, validate_catalog
        verify_old_profile(profile_path, profile_sha, check_owner=refresh, expected_version=4 if refresh else 3)
        if (type(formal_baseline_sha) is not str or len(formal_baseline_sha) != 64
                or any(c not in "0123456789abcdef" for c in formal_baseline_sha)):
            raise ValueError("baseline-sha-invalid")
        if refresh:
            from tools.deploy.sqlite_promotion_verify import refresh_lineage
            if profile['store_path'] != str(save_path):
                raise ValueError('refresh-source-invalid')
            with SQLiteStateStore(save_path, binding=expected_binding, save_id=save_id, readonly=True) as store:
                refresh_anchor = refresh_lineage(store, formal_baseline_sha)
                if (store.revision, store.commit_id) != (formal_expected_revision, formal_expected_commit):
                    raise ValueError('qa-source-drift')
        else:
            legacy_path = importer.existing_path(profile["store_path"])
            if hashlib.sha256(importer.read_stable(legacy_path, binding.MAX_SAVE_BYTES)).hexdigest() != formal_baseline_sha:
                raise ValueError("legacy-baseline-drift")
        catalog_path = importer.existing_path(formal_catalog)
        catalog_raw = importer.read_stable(catalog_path, 128 * 1024)
        if hashlib.sha256(catalog_raw).hexdigest() != formal_catalog_sha:
            raise ValueError("catalog-pin-mismatch")
        catalog = validate_catalog(_json(catalog_raw), deployment['installation_id'])
        entries = catalog.get("entries") if type(catalog) is dict else None
        if (type(entries) is not list or catalog.get("active_id") != deployment["installation_id"]):
            raise ValueError("catalog-identity-invalid")
        matches = [entry for entry in entries if type(entry) is dict and entry.get("id") == deployment["installation_id"]]
        if len(matches) != 1:
            raise ValueError("catalog-identity-invalid")
        old_runtime_path, old_runtime_sha = importer.verified_file({"path": matches[0].get("runtimePath"),
                                                                   "sha256": matches[0].get("runtimeSha256")})
        old_runtime = _json(importer.read_stable(old_runtime_path, 128 * 1024))
        if (old_runtime.get("profilePath") != str(profile_path) or old_runtime.get("profileSha256") != profile_sha):
            raise ValueError("catalog-profile-mismatch")
        old_binding_hashes = {name: hashlib.sha256(importer.read_stable(Path(profile['data_root']) / name,
                                                                       binding.MAX_MANIFEST_BYTES)).hexdigest()
                              for name in binding.DATA_BINDING_NAMES}
        if refresh and old_binding_hashes[binding.SETTINGS_CONFIG_NAME] != config_sha:
            raise ValueError('refresh-current-config-drift')
    elif any(value is not None for value in (formal_catalog, formal_catalog_sha, formal_expected_revision, formal_expected_commit)):
        raise ValueError("formal-arguments-invalid")
    output.mkdir(parents=True, exist_ok=False)
    lineage = None
    source_database = str(save_path)
    source_save_id = save_id
    if formal and refresh:
        lineage = refresh_anchor
    elif formal:
        target = output / "promoted.sqlite3"
        lineage = fork_verified_save(save_path, target, binding=expected_binding, source_save_id=save_id,
                                    target_save_id=deployment["installation_id"], baseline_sha256=formal_baseline_sha)
        if (int(lineage['revision']), lineage['commit_id']) != (formal_expected_revision, formal_expected_commit):
            raise ValueError('qa-source-drift')
        config = dict(config, path=str(target), save_id=deployment["installation_id"])
        save_path, save_id = target, deployment["installation_id"]
        save_revision, save_commit = int(lineage["revision"]), lineage["commit_id"]
    app, control, data, ref, runtime = (output / name for name in ("application", "control", "staged-data" if formal else "data", "reference", "runtime"))
    for directory in (app, control, data, ref, runtime, output / "client-logs"):
        directory.mkdir()
    state_root = Path(deployment["state_root"]) if formal else data / "client-state" / save_id
    if not formal:
        state_root.mkdir(parents=True)
    original_ref = Path(deployment["reference_root"])
    _tree(original_ref, ref)
    reference_roots = [(original_ref, ref)]
    reference_files = {}
    certificate_keys = ("base_certificate_directory", "open_certificate_directory")
    if certificate_dir is None:
        for key in certificate_keys:
            source_dir = Path(deployment[key])
            if not source_dir.is_relative_to(original_ref) and all(source_dir != source for source, _ in reference_roots):
                target_dir = ref / ("certificate-source-" + str(len(reference_roots)))
                _tree(source_dir, target_dir)
                reference_roots.append((source_dir, target_dir))
    def mapped_reference(path):
        path = Path(path)
        if path in reference_files:
            return reference_files[path]
        for source, target in reference_roots:
            if path == source or path.is_relative_to(source):
                return target / path.relative_to(source)
        raise ValueError("reference-source-outside-reviewed-roots")

    source_runtime = Path(deployment["runtime_root"])
    runtime_rows = []
    for row in approved["runtime"]["files"]:
        source = Path(row["path"])
        relative = source.relative_to(source_runtime)
        runtime_rows.append(_copy(source, runtime / relative, row["sha256"]))
    exe = _copy_if_missing_runtime_exe(profile["python"], source_runtime, runtime)
    old_search = [Path(item) for item in approved["runtime"]["search_paths"]]
    search = [str(runtime / path.relative_to(source_runtime)) for path in old_search]

    launch = {name: _copy(ROOT / name, app / name)["sha256"] for name in V4_LAUNCH_PATHS}
    modules = {name: _copy(ROOT / path, app / path) for name, path in controller.MODULE_PATHS.items()}
    if set(modules) != binding.CORE_SQLITE_MODULE_NAMES:
        raise ValueError("candidate-module-contract-invalid")
    bootstrap = _copy(ROOT / "v5_server/bootstrap/phase_runtime.py", app / "v5_server/bootstrap/phase_runtime.py")
    original_native = Path(deployment["application_root"]) / "tools/launcher/native"
    _tree(original_native, app / "tools/launcher/native")
    source_adapter = Path(profile["client_adapter_manifest"]["path"])
    if not source_adapter.is_relative_to(original_native):
        raise ValueError("adapter-source-outside-native")
    adapter_path = app / "tools/launcher/native" / source_adapter.relative_to(original_native)
    if _digest(adapter_path) != profile["client_adapter_manifest"]["sha256"]:
        raise ValueError("adapter-pin-mismatch")
    source_guard = Path(deployment['network_guard_path'])
    if not any(source_guard == root or source_guard.is_relative_to(root) for root, _ in reference_roots):
        adapter = _json(importer.read_stable(source_adapter, 128 * 1024))
        policy = adapter.get('network_policy') if type(adapter) is dict else None
        if (type(policy) is not dict or policy.get('mode') != 'process-loopback-v1'
                or type(policy.get('receipt_sha256')) is not str):
            raise ValueError('network-receipt-binding-invalid')
        guard_raw = importer.read_stable(importer.existing_path(source_guard), 128 * 1024)
        if hashlib.sha256(guard_raw).hexdigest() != policy['receipt_sha256']:
            raise ValueError('network-receipt-binding-invalid')
        receipt = _json(guard_raw)
        if (type(receipt) is not dict or receipt.get('format_version') != 2
                or receipt.get('policy') != 'process-loopback-v1'
                or receipt.get('client_root') != deployment['client_root']
                or receipt.get('adapter_sha256') != adapter['adapter']['sha256']
                or receipt.get('broker_sha256') != adapter['broker']['sha256']):
            raise ValueError('network-receipt-binding-invalid')
        target_guard = ref / 'staged-process-network.json'
        _write(target_guard, guard_raw)
        reference_files[source_guard] = target_guard

    for name in profile["guard_hashes"]:
        raw_guard = importer.read_stable(Path(profile["data_root"]) / name, 32 * 1024 * 1024)
        if hashlib.sha256(raw_guard).hexdigest() != profile["guard_hashes"][name]:
            raise ValueError("guard-pin-mismatch")
        if name == binding.SDK_CONFIG_NAME and certificate_route:
            sdk_config = _json(raw_guard)
            sdk_config.update(base_certificate_der_sha256=certificate_route['certificate_der_sha256'],
                              open_certificate_der_sha256=certificate_route['open_certificate_der_sha256'])
            raw_guard = controller._json_bytes(sdk_config)
        if name == "SDK-cache-ownership.json" and not formal:
            owner = _json(raw_guard)
            owner["installation_id"] = save_id
            raw_guard = _bytes(owner)
        _write(data / name, raw_guard)
    if not formal and not source_sqlite_qa:
        for item in Path(profile["data_root"]).iterdir():
            if item.is_file() and item.name not in {*profile["guard_hashes"], *binding.DATA_BINDING_NAMES}:
                _copy(item, data / item.name)
    guard_hashes = {name: _digest(data / name) for name in profile["guard_hashes"]}

    original_config = Path(approved["artifacts"]["settings_store_config"]["path"])
    config_path = mapped_reference(original_config) if original_config.is_relative_to(original_ref) else ref / original_config.name
    # The copied reference contains the old immutable config; use a new candidate file.
    config_path = config_path.with_name(("h09-settings-store-config-v8-" + str(uuid.uuid4()) + ".json")
                                        if refresh or source_sqlite_qa else "h09-settings-store-config-v8.json")
    config_spec = _write(config_path, original_config_raw if refresh else _bytes(config))
    baseline = control / "baseline"
    (baseline / "binding" / "temp").mkdir(parents=True)
    lock_spec = _copy(Path(approved["runtime"]["lock"]["path"]), baseline / "binding/runtime-lock.json",
                      approved["runtime"]["lock"]["sha256"])
    sdk_spec = _copy(data / binding.SDK_CONFIG_NAME, baseline / "sdk-probe-config.json")
    new_approved = deepcopy(approved)
    new_approved.update(cwd=str(baseline), modules=modules, bootstrap=bootstrap)
    new_approved["handlers"]["authentication"] = list(binding.CORE_AUTHENTICATION_HANDLERS)
    new_approved["runtime"] = {"executable": exe, "base_prefix": str(runtime), "search_paths": search,
                               "files": sorted(runtime_rows, key=lambda row: row["path"]), "lock": lock_spec}
    new_approved["environment"]["TEMP"] = str(baseline / "binding/temp")
    new_approved["environment"]["TMP"] = str(baseline / "binding/temp")
    for role, spec in approved["artifacts"].items():
        if role in certificate_artifacts:
            new_approved["artifacts"][role] = certificate_artifacts[role]
        elif role == "sdk_probe_config":
            new_approved["artifacts"][role] = sdk_spec
        elif role == "settings_store_config":
            new_approved["artifacts"][role] = config_spec
        else:
            original, digest = importer.verified_file(spec)
            try:
                target = mapped_reference(original)
            except ValueError:
                allowed = (Path(deployment['application_root']), Path(deployment['data_root']), Path(deployment['control_root']),
                           Path(deployment['application_root']).parent / 'artifacts')
                if not any(original.is_relative_to(root) for root in allowed):
                    raise ValueError('artifact-source-outside-reviewed-roots')
                target = ref / 'approved-artifacts' / role / original.name
                _copy(original, target, digest)
            if _digest(target) != digest:
                raise ValueError("artifact-copy-drift")
            new_approved["artifacts"][role] = {"path": str(target), "sha256": digest}
    approved_spec = _write(baseline / "binding/phase-manifest.json", _bytes(new_approved))
    binding._manifest_shape(new_approved)
    binding._manifest_run_paths(new_approved)
    binding._validate_settings_config(config, save_path, new_approved, "sqlite-config-invalid")
    template.update(certificate_route)
    template.update(instance_id=str(uuid.uuid4()), manifest_sha256=approved_spec["sha256"],
                    settings_store_config_sha256=config_spec["sha256"])
    template_spec = _write(control / "client-plan-template.json", _bytes(template))
    _write(data / binding.PLAN_NAME, _bytes(template))
    _write(data / binding.MANIFEST_NAME, _bytes(new_approved))
    _write(data / binding.SETTINGS_CONFIG_NAME, original_config_raw if refresh else _bytes(config))

    layout = deepcopy(deployment)
    for key in ("network_guard_path", "prior_summary_path", "prior_run_directory"):
        layout[key] = str(mapped_reference(deployment[key]))
    for key in certificate_keys:
        layout[key] = str(certificate_dir if certificate_dir is not None else mapped_reference(deployment[key]))
    active_data = Path(deployment["data_root"]) if formal else data
    layout.update(installation_id=save_id, application_root=str(app), data_root=str(active_data), control_root=str(control),
                  client_logs_root=str(output / "client-logs"), reference_root=str(ref), runtime_root=str(runtime),
                  state_root=str(state_root), registry_key=deployment["registry_key"] if formal else f"Software\\AGLocal\\Instances\\{save_id}\\PlayerPrefs",
                  adapter_manifest_path=str(adapter_path))
    deployment_spec = _write(control / "deployment.json", _bytes(layout))
    new_profile = dict(profile, format_version=4, store_kind="sqlite-events-v1", python=exe,
                       approved_manifest=approved_spec, client_plan_template=template_spec, launch_files=launch,
                       guard_hashes=guard_hashes, data_root=str(active_data), store_path=str(save_path),
                       deployment_instance=deployment_spec,
                       client_adapter_manifest={"path": str(adapter_path), "sha256": profile["client_adapter_manifest"]["sha256"]})
    profile_spec = _write(control / "profile.json", _bytes(new_profile))
    desktop = {"version": 1, "profilePath": profile_spec["path"], "profileSha256": profile_spec["sha256"],
               "entryPoint": str(app / "tools/lab/run_local_service.py")}
    desktop_spec = _write(control / "desktop-runtime.json", _bytes(desktop))
    qa_user_data = output / "desktop-user-data"
    if not formal:
        qa_user_data.mkdir()
        _write(qa_user_data / "deployment-catalog-v1.json", _bytes({
        "format_version": 1, "active_id": save_id,
        "entries": [{"id": save_id, "name": "SQLite QA", "runtimePath": desktop_spec["path"],
                     "runtimeSha256": desktop_spec["sha256"]}]}))
    with SQLiteStateStore(save_path, binding=expected_binding, save_id=save_id, readonly=True) as store:
        if (store.revision, store.commit_id) != (save_revision, save_commit):
            raise ValueError("sqlite-source-drift")
    if formal and not refresh and hashlib.sha256(importer.read_stable(legacy_path, binding.MAX_SAVE_BYTES)).hexdigest() != formal_baseline_sha:
        raise ValueError("legacy-baseline-drift")
    if formal:
        with SQLiteStateStore(source_database, binding=expected_binding, save_id=source_save_id, readonly=True) as source:
            if (source.revision, source.commit_id) != (formal_expected_revision, formal_expected_commit):
                raise ValueError('qa-source-drift')
    if refresh or source_sqlite_qa:
        for name, spec in modules.items():
            if _digest(ROOT / controller.MODULE_PATHS[name]) != spec['sha256']:
                raise ValueError('refresh-source-code-drift')
        for name, digest in launch.items():
            if _digest(ROOT / name) != digest:
                raise ValueError('refresh-source-code-drift')
    result = {"valid": True, "qa_only": not formal, "installation_id": save_id, "profile": profile_spec,
            "deployment": deployment_spec, "desktop_runtime": desktop_spec,
            "store_revision": save_revision, "store_commit_id": save_commit,
            "database": str(save_path), "desktop_user_data": str(qa_user_data) if not formal else None, "output": str(output)}
    if formal:
        result.update(source_profile={"path": str(profile_path), "sha256": profile_sha},
                      baseline_sha256=formal_baseline_sha, source_database=source_database,
                      old_runtime={"path": str(old_runtime_path), "sha256": old_runtime_sha},
                      catalog={"path": str(catalog_path), "sha256": formal_catalog_sha},
                      old_binding_hashes=old_binding_hashes, staged_data=str(data), lineage=lineage)
        result["stage"] = _write(control / "formal-stage.json", _bytes(result))
    return result


def _copy_if_missing_runtime_exe(spec, old_root, new_root):
    path = Path(spec["path"])
    target = new_root / path.relative_to(old_root)
    if target.exists():
        if _digest(target) != spec["sha256"]:
            raise ValueError("runtime-executable-pin")
        return {"path": str(target), "sha256": spec["sha256"]}
    return _copy(path, target, spec["sha256"])


def verify_binding(profile_path, profile_sha):
    """Exercise the SQLite binding CAS on disposable controls with the real DB read-only."""
    from tools.deploy.save_storage import read_sqlite_save
    profile_path = importer.existing_path(profile_path)
    raw = importer.read_stable(profile_path, 128 * 1024)
    if hashlib.sha256(raw).hexdigest() != profile_sha:
        raise ValueError("profile-pin-mismatch")
    profile = _json(raw)
    if profile.get("format_version") != 4 or profile.get("store_kind") != "sqlite-events-v1":
        raise ValueError("profile-invalid")
    deployment_path, _ = importer.verified_file(profile["deployment_instance"])
    deployment = _json(importer.read_stable(deployment_path, 32768))
    approved_path, _ = importer.verified_file(profile["approved_manifest"])
    approved_raw = importer.read_stable(approved_path, 16 * 1024 * 1024)
    approved = _json(approved_raw)
    template_path, _ = importer.verified_file(profile["client_plan_template"])
    template_raw = importer.read_stable(template_path, 128 * 1024)
    with tempfile.TemporaryDirectory(prefix="sqlite-binding-check-", dir=profile_path.parent) as temporary:
        root = Path(temporary)
        data, run = root / "data", root / "run"
        data.mkdir()
        (run / "binding/temp").mkdir(parents=True)
        source_data = Path(profile["data_root"])
        for name in set(profile["guard_hashes"]) | set(binding.DATA_BINDING_NAMES):
            _copy(source_data / name, data / name)
        new_manifest = deepcopy(approved)
        new_manifest["cwd"] = str(run)
        new_manifest["environment"]["TEMP"] = str(run / "binding/temp")
        new_manifest["environment"]["TMP"] = str(run / "binding/temp")
        new_manifest["runtime"]["lock"] = _copy(Path(approved["runtime"]["lock"]["path"]), run / "binding/runtime-lock.json",
                                                 approved["runtime"]["lock"]["sha256"])
        new_manifest["artifacts"]["sdk_probe_config"] = _copy(source_data / binding.SDK_CONFIG_NAME, run / "sdk-probe-config.json")
        new_raw = _bytes(new_manifest)
        _write(run / "binding/phase-manifest.json", new_raw)
        result = binding.install_sqlite_client_binding(data, new_manifest, new_raw, str(uuid.uuid4()),
                 template_raw, profile["guard_hashes"], Path(profile["store_path"]),
                 save_id=deployment["installation_id"], read_header=read_sqlite_save)
        if result.get("save_kind") != "sqlite-events-v1" or "save_sha256" in result:
            raise ValueError("sqlite-binding-check-invalid")
        return {"valid": True, "revision": result["save_revision"], "commit_id": result["save_commit_id"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--profile-sha", required=True)
    parser.add_argument("--migration-result", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--formal-baseline-sha", help="Explicitly stage a formal-ID fork; never activates it.")
    parser.add_argument("--formal-catalog")
    parser.add_argument("--formal-catalog-sha")
    parser.add_argument("--formal-expected-revision", type=int)
    parser.add_argument("--formal-expected-commit")
    parser.add_argument("--trusted-device-root", help="Reuse an existing verified current-user device certificate bundle.")
    args = parser.parse_args()
    print(json.dumps(prepare(args.profile, args.profile_sha, args.migration_result, args.output,
                             formal_baseline_sha=args.formal_baseline_sha, formal_catalog=args.formal_catalog,
                             formal_catalog_sha=args.formal_catalog_sha, formal_expected_revision=args.formal_expected_revision,
                             formal_expected_commit=args.formal_expected_commit,
                             trusted_device_root=args.trusted_device_root), indent=2))


if __name__ == "__main__":
    main()
