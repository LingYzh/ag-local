"""Owned, journaled JSON-to-SQLite control promotion; invoked only by the desktop guard."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import uuid
import re
import stat
import threading
from contextlib import ExitStack

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

try:
    from tools.deploy.sqlite_activation_journal import prepare as prepare_journal, apply as apply_journal, recover as recover_journal
    from tools.deploy.sqlite_activation_journal import _validate as validate_journal
    from tools.deploy.sqlite_promotion_source import verify_old_profile, validate_catalog, _pinned
    from tools.deploy.sqlite_promotion_verify import verify_pair, verify_refresh
    from tools.lab import local_service_binding as b, run_local_service as service, current_user_runtime as client
    from v5_server.business.h09_sqlite_store import SQLiteStateStore
except Exception:
    raise SystemExit(1) from None

STAGE_FIELDS = {'valid','qa_only','installation_id','profile','deployment','desktop_runtime','store_revision',
                'store_commit_id','database','desktop_user_data','output','source_profile','baseline_sha256',
                'source_database','old_runtime','catalog','old_binding_hashes','staged_data','lineage'}
ACTIVATION_DATA_FILES = (b.MANIFEST_NAME, b.SETTINGS_CONFIG_NAME, b.PLAN_NAME)
CERTIFICATE_PLAN_FIELDS = tuple(prefix + field for prefix in ('', 'open_') for field in (
    'certificate_thumbprint', 'certificate_der_sha256', 'trust_ownership_sha256', 'trust_tool_sha256'))


def _json(raw, maximum=16 * 1024 * 1024):
    return b._strict_json(raw, maximum, 'promotion-json-invalid')


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _read_spec(spec, maximum=16 * 1024 * 1024):
    return _pinned(spec, maximum)[1]


def _activation_data_files(stage, profile):
    if profile['guard_hashes'][b.SDK_CONFIG_NAME] == stage['old_binding_hashes'][b.SDK_CONFIG_NAME]:
        return ACTIVATION_DATA_FILES
    if stage['lineage']['format'] != 'sqlite-runtime-refresh-v1':
        raise ValueError('certificate-rotation-requires-sqlite-refresh')
    return (*ACTIVATION_DATA_FILES, b.SDK_CONFIG_NAME)


def _validate_certificate_rotation(deployment, approved, old_plan, new_plan, old_raw, new_raw):
    old_config = _json(old_raw, b.MAX_CONFIG_BYTES)
    new_config = _json(new_raw, b.MAX_CONFIG_BYTES)
    for name, prefix in (('base', ''), ('open', 'open_')):
        config_field = name + '_certificate_der_sha256'
        plan_field = prefix + 'certificate_der_sha256'
        if old_config[config_field] != old_plan[plan_field] or new_config[config_field] != new_plan[plan_field]:
            raise ValueError('promotion-certificate-config-drift')
        old_config[config_field] = new_config[config_field]
        directory = Path(deployment[name + '_certificate_directory'])
        for role, filename in (('certificate', 'cert'), ('private_key', 'key')):
            spec = approved['artifacts'][f'{name}_tls_{role}_pem']
            if Path(spec['path']) != directory / f'{name}-{filename}.pem':
                raise ValueError('promotion-certificate-layout-drift')
    if old_config != new_config or _sha(new_raw) != approved['artifacts']['sdk_probe_config']['sha256']:
        raise ValueError('promotion-certificate-config-drift')
    client.verify_trust({'approved': approved}, {'route': new_plan})


def _load(stage_path, stage_sha):
    path, raw = _pinned({'path': str(stage_path), 'sha256': stage_sha}, 128 * 1024)
    stage = _json(raw, 128 * 1024)
    if (type(stage) is not dict or set(stage) != STAGE_FIELDS or stage['valid'] is not True
            or stage['qa_only'] is not False or stage['desktop_user_data'] is not None
            or not b._valid_uuid(stage['installation_id']) or not b._is_sha(stage['baseline_sha256'])
            or type(stage['old_binding_hashes']) is not dict
            or set(stage['old_binding_hashes']) != set(b.DATA_BINDING_NAMES)
            or any(not b._is_sha(value) for value in stage['old_binding_hashes'].values())):
        raise ValueError('promotion-stage-invalid')
    lineage = stage['lineage']
    refresh = type(lineage) is dict and lineage.get('format') == 'sqlite-runtime-refresh-v1'
    if (type(lineage) is not dict or type(stage['store_revision']) is not int or stage['store_revision'] < 0
            or lineage.get('revision') != str(stage['store_revision'])
            or lineage.get('commit_id') != stage['store_commit_id']
            or (refresh and (lineage.get('save_id') != stage['installation_id'] or stage['source_database'] != stage['database']))
            or (not refresh and (lineage.get('target_save_id') != stage['installation_id']
                                 or lineage.get('source_save_id') == stage['installation_id']))
            or lineage.get('baseline_sha256') != stage['baseline_sha256']):
        raise ValueError('promotion-lineage-invalid')
    output = b._check_path_text(stage['output'], must_exist='directory')
    source_db = b._check_path_text(stage['source_database'])
    target_db = b._check_path_text(stage['database'])
    b._check_regular_file(source_db, 2**63 - 1)
    b._check_regular_file(target_db, 2**63 - 1)
    if (os.path.normcase(str(source_db)) == os.path.normcase(str(target_db))) != refresh:
        raise ValueError('promotion-database-invalid')
    control = b._check_path_text(str(output / 'control'), must_exist='directory')
    if path != control / 'formal-stage.json' or stage['staged_data'] != str(output / 'staged-data'):
        raise ValueError('promotion-stage-path-invalid')
    profile = _json(_read_spec(stage['profile'], 128 * 1024))
    deployment = _json(_read_spec(stage['deployment'], 128 * 1024))
    old = _json(_read_spec(stage['source_profile'], 128 * 1024))
    old_deployment = _json(_read_spec(old['deployment_instance'], 128 * 1024))
    if (profile.get('format_version') != 4 or profile.get('store_kind') != 'sqlite-events-v1'
            or profile.get('deployment_instance') != stage['deployment']
            or deployment.get('installation_id') != stage['installation_id']
            or old_deployment.get('installation_id') != stage['installation_id']
            or any(deployment.get(k) != old_deployment.get(k) for k in ('data_root','state_root','registry_key','current_user_sid'))
            or deployment.get('current_user_sid') != client.actual_sid()
            or profile.get('data_root') != old_deployment.get('data_root')
            or profile.get('store_path') != stage['database'] or old.get('format_version') != (4 if refresh else 3)
            or (refresh and old.get('store_path') != stage['database'])
            or (not refresh and (Path(old.get('store_path', '')).suffix.lower() != '.json'
                                 or stage['database'] != str(output / 'promoted.sqlite3')))
            or deployment.get('control_root') != str(control)
            or deployment.get('runtime_root') != str(output / 'runtime')
            or deployment.get('reference_root') != str(output / 'reference')
            or stage['profile']['path'] != str(control / 'profile.json')
            or stage['deployment']['path'] != str(control / 'deployment.json')):
        raise ValueError('promotion-layout-invalid')
    protected = [Path(old_deployment[key]) for key in
                 ('data_root','state_root','control_root','application_root','runtime_root','reference_root','client_root',
                  'base_certificate_directory','open_certificate_directory')]
    protected.append(Path(old_deployment['application_root']).parent / 'artifacts')
    protected.append(Path(old['store_path']))
    protected.append(source_db)
    if any(output == item or output.is_relative_to(item) or item.is_relative_to(output) for item in protected):
        raise ValueError('promotion-output-overlap')
    approved_raw = _read_spec(profile['approved_manifest'])
    approved = _json(approved_raw)
    b._manifest_shape(approved)
    b._manifest_run_paths(approved)
    if approved['runtime']['executable'] != profile['python']:
        raise ValueError('promotion-runtime-invalid')
    _read_spec(profile['python'], 512 * 1024 * 1024)
    app = b._check_path_text(deployment['application_root'], must_exist='directory')
    if app != output / 'application':
        raise ValueError('promotion-app-invalid')
    for relative, digest in profile['launch_files'].items():
        if relative not in service.V4_LAUNCH_PATHS:
            raise ValueError('promotion-launch-invalid')
        _read_spec({'path': str(app / relative), 'sha256': digest}, 2 * 1024 * 1024)
    if set(profile['launch_files']) != set(service.V4_LAUNCH_PATHS):
        raise ValueError('promotion-launch-invalid')
    for name, spec in approved['modules'].items():
        if spec['path'] != str(app / (name.replace('.', '/') + '.py')) and not (
                name in ('v5_server', 'v5_server.business', 'v5_server.network')
                and spec['path'] == str(app / name.replace('.', '/') / '__init__.py')):
            raise ValueError('promotion-module-path-invalid')
        _read_spec(spec, 32 * 1024 * 1024)
    if approved['bootstrap']['path'] != str(app / 'v5_server/bootstrap/phase_runtime.py'):
        raise ValueError('promotion-bootstrap-invalid')
    _read_spec(approved['bootstrap'], 32 * 1024 * 1024)
    for spec in approved['runtime']['files']:
        if not Path(spec['path']).is_relative_to(output / 'runtime'):
            raise ValueError('promotion-runtime-invalid')
        _read_spec({'path': spec['path'], 'sha256': spec['sha256']}, 512 * 1024 * 1024)
    for spec in approved['artifacts'].values():
        _read_spec(spec, 64 * 1024 * 1024)
    runtime = _json(_read_spec(stage['desktop_runtime'], 128 * 1024), 128 * 1024)
    if (runtime.get('profilePath') != stage['profile']['path'] or runtime.get('profileSha256') != stage['profile']['sha256']
            or runtime.get('entryPoint') != str(app / 'tools/lab/run_local_service.py')):
        raise ValueError('promotion-runtime-invalid')
    return stage, profile, deployment, old, old_deployment, approved, approved_raw, control


def _binding_changes(stage, profile, deployment, old, approved, approved_raw):
    refresh = stage['lineage']['format'] == 'sqlite-runtime-refresh-v1'
    names = _activation_data_files(stage, profile)
    data = b._check_path_text(deployment['data_root'], must_exist='directory')
    staged = b._check_path_text(stage['staged_data'], must_exist='directory')
    old_raw = {name: b._stable_read(data / name, b.MAX_MANIFEST_BYTES) for name in b.DATA_BINDING_NAMES}
    if any(_sha(raw) != stage['old_binding_hashes'][name] for name, raw in old_raw.items()):
        raise ValueError('promotion-old-binding-drift')
    plan = b._validate_plan(_json(old_raw[b.PLAN_NAME]), 'promotion-old-plan-invalid')
    old_manifest = _json(old_raw[b.MANIFEST_NAME]); b._manifest_shape(old_manifest, previous_binding=True)
    b._manifest_run_paths(old_manifest)
    if (_sha(old_raw[b.MANIFEST_NAME]) != plan['manifest_sha256']
            or b._read_hash(Path(old_manifest['cwd']) / 'binding/phase-manifest.json', b.MAX_MANIFEST_BYTES) != plan['manifest_sha256']
            or _sha(old_raw[b.SETTINGS_CONFIG_NAME]) != plan['settings_store_config_sha256']):
        raise ValueError('promotion-old-binding-drift')
    old_settings = _json(old_raw[b.SETTINGS_CONFIG_NAME])
    b._validate_settings_config(old_settings, Path(old['store_path']), old_manifest, 'promotion-old-config-invalid')
    if old_settings.get('format_version') != (8 if refresh else 7):
        raise ValueError('promotion-old-config-invalid')
    b._validate_plan_matches_manifest(plan, old_manifest, 'promotion-old-plan-invalid')
    new_raw = {name: b._stable_read(staged / name, b.MAX_MANIFEST_BYTES) for name in names}
    new_manifest = _json(new_raw[b.MANIFEST_NAME]); new_plan = b._validate_plan(_json(new_raw[b.PLAN_NAME]), 'promotion-new-plan-invalid')
    new_settings = _json(new_raw[b.SETTINGS_CONFIG_NAME])
    if refresh and new_raw[b.SETTINGS_CONFIG_NAME] != old_raw[b.SETTINGS_CONFIG_NAME]:
        raise ValueError('refresh-config-drift')
    if new_raw[b.MANIFEST_NAME] != approved_raw or new_manifest != approved:
        raise ValueError('promotion-new-manifest-drift')
    b._validate_settings_config(new_settings, Path(stage['database']), approved, 'promotion-new-config-invalid')
    if (new_settings.get('format_version') != 8 or new_settings.get('save_id') != stage['installation_id']
            or new_settings.get('binding') != old_settings.get('binding')
            or (not refresh and {k: v for k, v in new_settings.items() if k not in ('format_version','path','storage_kind','save_id')}
               != {k: v for k, v in old_settings.items() if k not in ('format_version','path')})
            or _sha(new_raw[b.MANIFEST_NAME]) != new_plan['manifest_sha256']
            or _sha(new_raw[b.SETTINGS_CONFIG_NAME]) != new_plan['settings_store_config_sha256']):
        raise ValueError('promotion-new-binding-invalid')
    b._validate_plan_matches_manifest(new_plan, approved, 'promotion-new-plan-invalid')
    template = b._validate_plan(_json(_read_spec(profile['client_plan_template'], b.MAX_PLAN_BYTES)), 'promotion-template-invalid')
    if new_raw[b.PLAN_NAME] != _read_spec(profile['client_plan_template'], b.MAX_PLAN_BYTES):
        raise ValueError('promotion-new-plan-drift')
    b._plan_matches_template(new_plan, template)
    guards = b._validate_guard_map(profile['guard_hashes'])
    old_guards = b._validate_guard_map(old['guard_hashes'])
    if b.SDK_CONFIG_NAME in names:
        _validate_certificate_rotation(deployment, approved, plan, new_plan,
                                       old_raw[b.SDK_CONFIG_NAME], new_raw[b.SDK_CONFIG_NAME])
        b._plan_matches_template(plan, dict(template, **{key: plan[key] for key in CERTIFICATE_PLAN_FIELDS}))
    else:
        b._plan_matches_template(plan, template)
    if {name for name in guards if guards[name] != old_guards[name]} != set(names) - set(ACTIVATION_DATA_FILES):
        raise ValueError('promotion-guard-mismatch')
    b._read_guards(data, old_guards)
    b._read_guards(staged, guards)
    for name, field in b.GUARD_PLAN_FIELDS.items():
        if plan[field] != guards[name] or new_plan[field] != guards[name]:
            raise ValueError('promotion-guard-mismatch')
    seed = _json(b._stable_read(data / 'local-sdk-cache-seed.json', b.MAX_GUARD_BYTES))
    if seed.get('seed_id') != template.get('local_seed_id'):
        raise ValueError('promotion-seed-mismatch')
    return [(data / name, _sha(old_raw[name]), new_raw[name]) for name in names], new_settings


def _new_catalog_bytes(stage, raw):
    catalog = validate_catalog(_json(raw, 128 * 1024), stage['installation_id'])
    entries = catalog.get('entries') if type(catalog) is dict else None
    if type(entries) is not list or catalog.get('active_id') != stage['installation_id']:
        raise ValueError('promotion-catalog-invalid')
    rows = [row for row in entries if type(row) is dict and row.get('id') == stage['installation_id']]
    if len(rows) != 1 or rows[0].get('runtimePath') != stage['old_runtime']['path'] or rows[0].get('runtimeSha256') != stage['old_runtime']['sha256']:
        raise ValueError('promotion-catalog-drift')
    old_runtime = _json(_read_spec(stage['old_runtime'], 128 * 1024), 128 * 1024)
    if (old_runtime.get('profilePath') != stage['source_profile']['path']
            or old_runtime.get('profileSha256') != stage['source_profile']['sha256']):
        raise ValueError('promotion-old-runtime-invalid')
    rows[0]['runtimePath'] = stage['desktop_runtime']['path']
    rows[0]['runtimeSha256'] = stage['desktop_runtime']['sha256']
    raw_new = (json.dumps(catalog, ensure_ascii=True, separators=(',', ':')) + '\n').encode('ascii')
    return raw_new


def _catalog_change(stage):
    path, raw = _pinned(stage['catalog'], 128 * 1024)
    return path, _sha(raw), _new_catalog_bytes(stage, raw)


def _validate_recovery_intent(directory, owner, targets, stage, profile, approved):
    journal = validate_journal(directory, owner, targets)
    names = _activation_data_files(stage, profile)
    if (b.SDK_CONFIG_NAME not in names and b._read_hash(targets[0].parent / b.SDK_CONFIG_NAME, b.MAX_CONFIG_BYTES)
            != stage['old_binding_hashes'][b.SDK_CONFIG_NAME]):
        raise ValueError('promotion-journal-invalid')
    expected_old = [stage['old_binding_hashes'][name] for name in names] + [stage['catalog']['sha256']]
    expected_new = [profile['approved_manifest']['sha256'],
                    approved['artifacts']['settings_store_config']['sha256'],
                    profile['client_plan_template']['sha256']]
    if b.SDK_CONFIG_NAME in names:
        expected_new.append(profile['guard_hashes'][b.SDK_CONFIG_NAME])
    old_catalog = b._stable_read(directory / journal['rows'][-1]['old_file'], 128 * 1024)
    if _sha(old_catalog) != stage['catalog']['sha256']:
        raise ValueError('promotion-journal-invalid')
    expected_new.append(_sha(_new_catalog_bytes(stage, old_catalog)))
    if ([row['old_sha256'] for row in journal['rows']] != expected_old
            or [row['new_sha256'] for row in journal['rows']] != expected_new):
        raise ValueError('promotion-journal-invalid')


def _verify_new_profile(profile, stage):
    code = ("import sys;sys.path.insert(0,sys.argv[1]);from tools.lab import run_local_service as s;"
            "p,a,t,h=s.load_profile(sys.argv[2]);assert h==sys.argv[3] and p['format_version']==4;print('verified')")
    import subprocess
    r = subprocess.run([profile['python']['path'], '-I','-S','-B','-X','utf8','-c',code,
                        str(Path(stage['output']) / 'application'), stage['profile']['path'], stage['profile']['sha256']],
                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90,
                       creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0)
    if r.returncode or r.stdout.strip() != b'verified' or r.stderr:
        raise ValueError('promotion-new-profile-rejected')


def _check_old_owner(old, old_deployment):
    approved = _json(_read_spec(old['approved_manifest']))
    seed_spec = approved['artifacts']['local_sdk_cache_seed']
    seed_raw = _read_spec(seed_spec, 128 * 1024)
    module_spec = approved['modules']['v5_server.business.local_sdk_cache_seed']
    if module_spec['path'] != str(Path(old_deployment['application_root']) / 'v5_server/business/local_sdk_cache_seed.py'):
        raise ValueError('promotion-seed-module-invalid')
    module = client.load_code(Path(module_spec['path']), module_spec['sha256'], 'promotion_pinned_seed')
    client.check_state({'layout':old_deployment,'seedSha256':seed_spec['sha256'],'seed':module.parse_seed(seed_raw)})


def execute(stage_path, stage_sha, operation, *, check_guard=lambda: None, publish=lambda _result: None):
    stage, profile, deployment, old, old_deployment, approved, approved_raw, control = _load(stage_path, stage_sha)
    refresh = stage['lineage']['format'] == 'sqlite-runtime-refresh-v1'
    old_version = 4 if refresh else 3
    check_guard()
    verify_old_profile(stage['source_profile']['path'], stage['source_profile']['sha256'], static_only=operation == 'recover', expected_version=old_version)
    catalog_path = Path(stage['catalog']['path']); lockdir = Path(str(catalog_path) + '.write-lock')
    owner_file = lockdir / 'owner.json'; owner_evidence = control / 'activation-owner.json'
    preflight_journal = control / 'activation-preflight.json'
    journal_dir = control / 'activation-journal'
    with ExitStack() as stack:
        stack.enter_context(service.owner_lock(Path(old['store_path']), Path(old_deployment['control_root'])))
        stack.enter_context(client.Lease(Path(old_deployment['state_root'])))
        if not refresh:
            for store_path in sorted((Path(stage['source_database']), Path(stage['database'])), key=lambda p: os.path.normcase(str(p))):
                stack.enter_context(service._lock_file(store_path.parent / (store_path.name + '.service.lock')))
        check_guard()
        if operation == 'recover':
            verify_old_profile(stage['source_profile']['path'], stage['source_profile']['sha256'], static_only=True, expected_version=old_version)
            _check_old_owner(old, old_deployment)
        else:
            verify_old_profile(stage['source_profile']['path'], stage['source_profile']['sha256'], check_owner=True, expected_version=old_version)
        refresh_store = None
        if refresh:
            refresh_config = _json(_read_spec(approved['artifacts']['settings_store_config']))
            refresh_store = stack.enter_context(SQLiteStateStore(stage['database'], binding=refresh_config['binding'], save_id=stage['installation_id']))
            stack.enter_context(refresh_store._mutex)
            stack.enter_context(refresh_store._transaction())
            verify_refresh(refresh_store, stage['lineage'])
        if operation == 'activate':
            owner = str(uuid.uuid4())
            owner_raw = (json.dumps({'version':1,'kind':'sqlite-activation','owner':owner,'stage_sha256':stage_sha})+'\n').encode('ascii')
            b._write_exclusive(owner_evidence, owner_raw)
            b._write_exclusive(preflight_journal, owner_raw)
            lockdir.mkdir()
            b._write_exclusive(owner_file, owner_raw)
        else:
            owner_raw = b._stable_read(owner_evidence, 4096)
            owner_row = _json(owner_raw, 4096)
            if (set(owner_row) != {'version','kind','owner','stage_sha256'} or owner_row['version'] != 1
                    or owner_row['kind'] != 'sqlite-activation' or owner_row['stage_sha256'] != stage_sha
                    or not b._valid_uuid(owner_row['owner'])):
                raise ValueError('promotion-lock-invalid')
            owner = owner_row['owner']
            b._check_path_text(str(lockdir), must_exist='directory')
            if owner_file.exists():
                if b._stable_read(owner_file, 4096) != owner_raw:
                    raise ValueError('promotion-lock-invalid')
            elif any(lockdir.iterdir()):
                raise ValueError('promotion-lock-invalid')
        changes, config = _binding_changes(stage, profile, deployment, old, approved, approved_raw) if operation == 'activate' else (None, None)
        names = _activation_data_files(stage, profile)
        rotate_sdk_config = b.SDK_CONFIG_NAME in names
        targets = [Path(deployment['data_root']) / name for name in names] + [catalog_path]
        if operation == 'recover':
            if (journal_dir / 'journal.json').exists():
                _validate_recovery_intent(journal_dir, owner, targets, stage, profile, approved)
                new_config = _json(_read_spec(approved['artifacts']['settings_store_config']))
                lineage = stage['lineage']
                def check_recovery():
                    check_guard()
                    if refresh:
                        verify_refresh(refresh_store, stage['lineage'])
                    elif b._read_hash(Path(old['store_path']), b.MAX_SAVE_BYTES) != stage['baseline_sha256']:
                        raise ValueError('promotion-baseline-drift')
                check_recovery()
                if refresh:
                    recover_journal(journal_dir, owner, targets, check_guard=check_recovery)
                else:
                    with SQLiteStateStore(stage['source_database'], binding=new_config['binding'], save_id=lineage['source_save_id']) as source:
                        with source._mutex, source._transaction():
                            with SQLiteStateStore(stage['database'], binding=new_config['binding'], save_id=stage['installation_id']) as target:
                                with target._mutex, target._transaction():
                                    # Never roll back after either fork acquired progress.
                                    verify_pair(source, target, lineage)
                                    recover_journal(journal_dir, owner, targets, check_guard=check_recovery)
                check_recovery()
            else:
                # No target can be written before the full journal is durable.
                # A matching preflight owner plus unchanged stage-pinned inputs
                # permits recovery from an interrupted pre-journal preparation.
                if b._stable_read(preflight_journal, 4096) != owner_raw:
                    raise ValueError('promotion-lock-invalid')
                for name in b.DATA_BINDING_NAMES:
                    if b._read_hash(Path(deployment['data_root']) / name, b.MAX_MANIFEST_BYTES) != stage['old_binding_hashes'][name]:
                        raise ValueError('promotion-preflight-drift')
                if (b._read_hash(catalog_path, 128 * 1024) != stage['catalog']['sha256']
                        or (not refresh and b._read_hash(Path(old['store_path']), b.MAX_SAVE_BYTES) != stage['baseline_sha256'])):
                    raise ValueError('promotion-preflight-drift')
                if refresh: verify_refresh(refresh_store, stage['lineage'])
                check_guard()
            verify_old_profile(stage['source_profile']['path'], stage['source_profile']['sha256'], check_owner=True, expected_version=old_version)
        else:
            legacy_raw = None if refresh else b._stable_read(Path(old['store_path']), b.MAX_SAVE_BYTES)
            if not refresh and _sha(legacy_raw) != stage['baseline_sha256']:
                raise ValueError('promotion-baseline-drift')
            lineage = stage['lineage']
            def apply_changes(check_store):
                check_store()
                changes.append(_catalog_change(stage))
                check_guard()
                prepare_journal(journal_dir, owner, changes, allow_noop_config=refresh, rotate_sdk_config=rotate_sdk_config)
                if not refresh:
                    backup = control / 'legacy-before.private.json'
                    b._write_exclusive(backup, legacy_raw)
                    if b._read_hash(backup, b.MAX_SAVE_BYTES) != stage['baseline_sha256']:
                        raise ValueError('promotion-backup-invalid')
                sdk_raw = b._stable_read(Path(deployment['data_root']) / b.SDK_CONFIG_NAME, b.MAX_CONFIG_BYTES)
                if _sha(sdk_raw) != stage['old_binding_hashes'][b.SDK_CONFIG_NAME]:
                    raise ValueError('promotion-guard-mismatch')
                sdk_backup = control / 'sdk-before.private.json'
                b._write_exclusive(sdk_backup, sdk_raw)
                if b._read_hash(sdk_backup, b.MAX_CONFIG_BYTES) != _sha(sdk_raw):
                    raise ValueError('promotion-backup-invalid')
                def verify_installed():
                    check_guard()
                    _verify_new_profile(profile, stage)
                    if not refresh and b._read_hash(Path(old['store_path']), b.MAX_SAVE_BYTES) != stage['baseline_sha256']:
                        raise ValueError('promotion-baseline-drift')
                    b._read_guards(Path(deployment['data_root']), b._validate_guard_map(profile['guard_hashes']))
                    check_store()
                apply_journal(journal_dir, owner, targets, verify_installed=verify_installed, check_guard=check_guard)
            if refresh:
                apply_changes(lambda: verify_refresh(refresh_store, lineage))
            else:
                with SQLiteStateStore(stage['source_database'], binding=config['binding'], save_id=lineage['source_save_id']) as source:
                    with source._mutex, source._transaction():
                        with SQLiteStateStore(stage['database'], binding=config['binding'], save_id=stage['installation_id']) as target, target._mutex, target._transaction():
                            apply_changes(lambda: verify_pair(source, target, lineage))
        # A failure deliberately leaves the owner lock/journal for reviewed recovery.
        check_guard()
        result = {'format_version':1,'valid':True,'operation':operation,
                  'status':'activated' if operation == 'activate' else 'recovered',
                  'catalog_sha256':b._read_hash(catalog_path, 128 * 1024),'installation_id':stage['installation_id']}
        publish(result)
        check_guard()
        if owner_file.exists(): owner_file.unlink()
        lockdir.rmdir()
        return result


def _guard_handshake(args):
    if sys.platform == 'win32':
        import ctypes, msvcrt
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.GetFileType.argtypes = [ctypes.c_void_p]
        kernel.GetFileType.restype = ctypes.c_uint32
        if kernel.GetFileType(msvcrt.get_osfhandle(0)) != 3:
            raise ValueError('guard-pipe-required')
    elif not stat.S_ISFIFO(os.fstat(0).st_mode):
        raise ValueError('guard-pipe-required')
    pipe = getattr(sys.stdin.buffer, 'raw', sys.stdin.buffer)
    raw = pipe.readline(8193)
    if not raw.endswith(b'\n') or len(raw) > 8192:
        raise ValueError('guard-handshake-invalid')
    message = _json(raw, 8192)
    if (type(message) is not dict or set(message) != {'format_version','kind','attempt_id','stage_sha256','operation','user_data','nonce'}
            or type(message['format_version']) is not int or message['format_version'] != 1
            or message['kind'] != 'electron-sqlite-activation-guard'
            or message['attempt_id'] != args.attempt_id or message['stage_sha256'] != args.stage_sha
            or message['operation'] != args.operation or type(message['nonce']) is not str
            or re.fullmatch(r'[0-9a-f]{64}', message['nonce']) is None):
        raise ValueError('guard-handshake-invalid')
    stage = _json(_read_spec({'path': args.stage, 'sha256': args.stage_sha}, 128 * 1024), 128 * 1024)
    user_data = b._check_path_text(message['user_data'], must_exist='directory')
    if Path(stage['catalog']['path']) != user_data / 'deployment-catalog-v1.json':
        raise ValueError('guard-catalog-invalid')
    lost = threading.Event()
    def monitor():
        try: pipe.read(1)
        finally: lost.set()
    threading.Thread(target=monitor, daemon=True).start()
    def check():
        if lost.is_set():
            raise ValueError('guard-disconnected')
    return check


def main():
    class QuietParser(argparse.ArgumentParser):
        def error(self, _message):
            raise ValueError('arguments-invalid')
    parser = QuietParser()
    parser.add_argument('--stage', required=True); parser.add_argument('--stage-sha', required=True)
    parser.add_argument('--operation', choices=('activate','recover'), required=True)
    parser.add_argument('--attempt-id', required=True)
    parser.add_argument('--bundle', required=True); parser.add_argument('--bundle-sha', required=True)
    result_path = None
    check_guard = None
    try:
        args = parser.parse_args()
        if not b._valid_uuid(args.attempt_id):
            return 1
        check_guard = _guard_handshake(args)
        stage_raw = _read_spec({'path': args.stage, 'sha256': args.stage_sha}, 128 * 1024)
        stage_shape = _json(stage_raw, 128 * 1024)
        stage_path = b._check_path_text(args.stage, must_exist='file')
        if stage_path != Path(stage_shape['output']) / 'control/formal-stage.json':
            raise ValueError('promotion-stage-path-invalid')
        result_path = stage_path.parent / ('activation-result-' + args.attempt_id + '.json')
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import first_run
        bundle, manifest, files = first_run.bundle_inputs(Path(args.bundle), args.bundle_sha)
        if (Path(sys.executable) != bundle / 'runtime/python.exe'
                or Path(__file__).resolve() != bundle / 'application/tools/deploy/activate_sqlite_instance.py'
                or manifest['runtime']['executable']['sha256'] != files['runtime/python.exe']['sha256']):
            raise ValueError('promotion-bundle-invalid')
        check_guard()
        def publish(result):
            result.update(attempt_id=args.attempt_id, stage_sha256=args.stage_sha)
            b._write_exclusive(result_path,
                               (json.dumps(result, sort_keys=True, separators=(',', ':'))+'\n').encode('ascii'))
        execute(Path(args.stage), args.stage_sha, args.operation, check_guard=check_guard, publish=publish)
        return 0
    except Exception:
        if result_path is not None and check_guard is not None:
            try:
                check_guard()
                failure = {'format_version':1,'valid':False,'operation':args.operation,'attempt_id':args.attempt_id,
                           'stage_sha256':args.stage_sha,'status':'failed','reason':'promotion-failed'}
                b._write_exclusive(result_path, (json.dumps(failure, sort_keys=True, separators=(',', ':'))+'\n').encode('ascii'))
            except Exception:
                pass
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
