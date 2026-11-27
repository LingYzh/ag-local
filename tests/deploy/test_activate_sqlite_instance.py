import contextlib
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from tools.deploy import activate_sqlite_instance as activation
from tools.deploy.sqlite_promotion_verify import refresh_lineage
from tools.lab import local_service_binding as b
from v5_server.business.h09_confirmed_effects import capture_initial, build_delta
from v5_server.business.h09_sqlite_store import SQLiteStateStore, canonical, digest, fork_verified_save, import_validated_legacy
from v5_server.business.h09_state_codec import schema_fingerprint


class _Store:
    def __init__(self, *_args, **_kwargs): self._mutex = contextlib.nullcontext()
    def __enter__(self): return self
    def __exit__(self, *_args): pass
    def _transaction(self): return contextlib.nullcontext()


class ActivationIntegrationTests(unittest.TestCase):
    def test_refresh_recovery_rejects_new_committed_progress(self):
        binding = {'session_config_sha256':'1'*64, 'seed_sha256':'2'*64, 'content_config_sha256':'3'*64}
        value = {'format_version':7,'binding':binding,'revision':2,'skins':{},'role_transactions':[],
                 'daily_sign_claims':[],'seven_day_sign_claims':[],'monthly_card_claims':[]}
        original = canonical(value)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve(); control = root/'control'; control.mkdir()
            data = root/'data'; data.mkdir(); old_control = root/'old-control'; old_control.mkdir()
            state = root/'state'; state.mkdir(); database = root/'save.sqlite3'; ident = str(uuid.uuid4())
            import_validated_legacy(database, state=value, original_json=original, save_id=ident, binding=binding, domains={})
            with SQLiteStateStore(database, binding=binding, save_id=ident) as store:
                store.install_initial_checkpoint(capture_initial(store), schema_fingerprint()); store.seal_import()
                lineage = refresh_lineage(store, digest(original))
            old_runtime = root/'old-runtime.json'; old_runtime.write_text(json.dumps({'profilePath':'old-profile','profileSha256':'a'*64}))
            catalog = root/'deployment-catalog-v1.json'
            catalog_raw = json.dumps({'format_version':1,'active_id':ident,'entries':[{'id':ident,'name':'Player',
                'runtimePath':str(old_runtime),'runtimeSha256':digest(old_runtime.read_bytes())}]}).encode()
            catalog.write_bytes(catalog_raw)
            targets = [data/b.MANIFEST_NAME, data/b.SETTINGS_CONFIG_NAME, data/b.PLAN_NAME]
            for index, path in enumerate(targets): path.write_bytes(f'old-{index}'.encode())
            (data/b.SDK_CONFIG_NAME).write_bytes(b'sdk')
            changes = [(path, digest(path.read_bytes()), path.read_bytes() if path.name == b.SETTINGS_CONFIG_NAME
                        else f'new-{index}'.encode()) for index,path in enumerate(targets)]
            stage = {'catalog':{'path':str(catalog),'sha256':digest(catalog_raw)},'installation_id':ident,
                     'old_runtime':{'path':str(old_runtime),'sha256':digest(old_runtime.read_bytes())},
                     'source_profile':{'path':'old-profile','sha256':'a'*64},'desktop_runtime':{'path':'new-runtime','sha256':'b'*64},
                     'source_database':str(database),'database':str(database),'baseline_sha256':digest(original),'lineage':lineage,
                     'old_binding_hashes':{b.SDK_CONFIG_NAME:digest(b'sdk')}}
            loaded = (stage, {'guard_hashes':{b.SDK_CONFIG_NAME:digest(b'sdk')}}, {'data_root':str(data)},
                      {'store_path':str(database)}, {'control_root':str(old_control),'state_root':str(state)},
                      {'artifacts':{'settings_store_config':{}}}, b'approved', control)
            read_spec = activation._read_spec
            def read_refresh_spec(spec, *args):
                return canonical({'binding':binding}) if spec == {} else read_spec(spec, *args)
            with (patch.object(activation, '_load', return_value=loaded), patch.object(activation, 'verify_old_profile'),
                  patch.object(activation, '_binding_changes', return_value=(changes, {'binding':binding})),
                  patch.object(activation, '_read_spec', side_effect=read_refresh_spec),
                  patch.object(activation.b, '_validate_guard_map', return_value={}), patch.object(activation.b, '_read_guards'),
                  patch.object(activation, '_verify_new_profile')):
                self.assertEqual(activation.execute(control/'formal-stage.json', '2'*64, 'activate')['status'], 'activated')
            lockdir = Path(str(catalog)+'.write-lock'); lockdir.mkdir()
            (lockdir/'owner.json').write_bytes((control/'activation-owner.json').read_bytes())
            with SQLiteStateStore(database, binding=binding, save_id=ident) as changed:
                appended = {'role':[{'kind':'fixture','timestamp':5}]}
                prepared = {'fields':{'skins':{}},'domains':{},'appended':appended,'receipts':[],'indexes':[]}
                delta = build_delta({}, {'skins':{}}, prepared, changed.heads)
                changed.commit(expected_revision=2,fields=prepared['fields'],appended=appended,domains={},receipts=[],
                    effects={('role',1):{'format':'ag-local-effect-v1','delta':delta}},indexes=[])
            with (patch.object(activation,'_load',return_value=loaded), patch.object(activation,'verify_old_profile'),
                  patch.object(activation,'_check_old_owner'), patch.object(activation,'_validate_recovery_intent'),
                  patch.object(activation,'_read_spec',return_value=canonical({'binding':binding}))):
                with self.assertRaisesRegex(ValueError, 'refresh-source-changed'):
                    activation.execute(control/'formal-stage.json','2'*64,'recover')
            self.assertEqual(json.loads(catalog.read_bytes())['entries'][0]['runtimePath'], 'new-runtime')
            self.assertTrue(lockdir.exists())

    def test_immutable_pin_uses_declared_limit_not_manifest_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory).resolve()/'large-artifact.bin'; raw = b'x'*(16*1024*1024+1); path.write_bytes(raw)
            spec = {'path':str(path),'sha256':digest(raw)}
            self.assertEqual(len(activation._read_spec(spec, 20*1024*1024)), len(raw))
            with self.assertRaises(Exception): activation._read_spec(spec, 16*1024*1024)

    def test_pre_journal_failure_recovers_only_unchanged_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory).resolve();control=root/'control';control.mkdir();data=root/'data';data.mkdir()
            old_control=root/'old-control';old_control.mkdir();state=root/'state';state.mkdir()
            legacy=root/'save.json';legacy.write_bytes(b'legacy');catalog=root/'deployment-catalog-v1.json';catalog.write_bytes(b'old-catalog')
            hashes={}
            for name in b.DATA_BINDING_NAMES:
                (data/name).write_bytes(name.encode());hashes[name]=digest(name.encode())
            stage={'catalog':{'path':str(catalog),'sha256':digest(b'old-catalog')},'installation_id':str(uuid.uuid4()),
                   'source_profile':{'path':'old','sha256':'a'*64},'source_database':str(root/'qa.sqlite3'),
                   'database':str(root/'target.sqlite3'),'baseline_sha256':digest(b'legacy'),'old_binding_hashes':hashes,
                   'lineage':{'format':'sqlite-verified-fork-v1'}}
            loaded=(stage,{'guard_hashes':{b.SDK_CONFIG_NAME:hashes[b.SDK_CONFIG_NAME]}}, {'data_root':str(data)},{'store_path':str(legacy)},
                    {'control_root':str(old_control),'state_root':str(state)},{},b'approved',control)
            with (patch.object(activation,'_load',return_value=loaded),patch.object(activation,'verify_old_profile'),
                  patch.object(activation,'_check_old_owner'),
                  patch.object(activation,'_binding_changes',side_effect=ValueError('preflight-failed')),
                  patch.object(activation.service,'owner_lock',return_value=contextlib.nullcontext()),
                  patch.object(activation.service,'_lock_file',side_effect=lambda *_:contextlib.nullcontext()),
                  patch.object(activation.client,'Lease',side_effect=lambda *_:contextlib.nullcontext())):
                with self.assertRaisesRegex(ValueError,'preflight-failed'):
                    activation.execute(control/'formal-stage.json','2'*64,'activate')
                self.assertEqual(activation.execute(control/'formal-stage.json','2'*64,'recover')['status'],'recovered')
                self.assertFalse(Path(str(catalog)+'.write-lock').exists())

    def test_real_database_and_os_locks_with_synthetic_control_files(self):
        binding = {'session_config_sha256':'1'*64, 'seed_sha256':'2'*64, 'content_config_sha256':'3'*64}
        state_value = {'format_version':7,'binding':binding,'revision':2,'skins':{},'role_transactions':[],
                       'daily_sign_claims':[],'seven_day_sign_claims':[],'monthly_card_claims':[]}
        original = canonical(state_value)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve(); control = root/'control'; control.mkdir(); data = root/'data'; data.mkdir()
            old_control = root/'old-control'; old_control.mkdir(); state = root/'state'; state.mkdir()
            legacy = root/'save.json'; legacy.write_bytes(original)
            source = root/'source.sqlite3'; target = root/'target.sqlite3'; ident = str(uuid.uuid4())
            import_validated_legacy(source, state=state_value, original_json=original, save_id='qa', binding=binding, domains={})
            with SQLiteStateStore(source, binding=binding, save_id='qa') as store:
                store.install_initial_checkpoint(capture_initial(store), schema_fingerprint()); store.seal_import()
            lineage = fork_verified_save(source, target, binding=binding, source_save_id='qa', target_save_id=ident,
                                         baseline_sha256=digest(original))
            old_runtime = root/'old-runtime.json'; old_runtime.write_text(json.dumps({'profilePath':'old-profile','profileSha256':'a'*64}))
            catalog = root/'deployment-catalog-v1.json'
            catalog_raw = json.dumps({'format_version':1,'active_id':ident,'entries':[{'id':ident,'name':'Player',
                'runtimePath':str(old_runtime),'runtimeSha256':hashlib.sha256(old_runtime.read_bytes()).hexdigest()}]}).encode()
            catalog.write_bytes(catalog_raw)
            targets = [data/b.MANIFEST_NAME, data/b.SETTINGS_CONFIG_NAME, data/b.PLAN_NAME]
            for index, path in enumerate(targets): path.write_bytes(f'old-{index}'.encode())
            (data/b.SDK_CONFIG_NAME).write_bytes(b'sdk')
            changes = [(path, hashlib.sha256(path.read_bytes()).hexdigest(), f'new-{index}'.encode())
                       for index,path in enumerate(targets)]
            stage = {'catalog':{'path':str(catalog),'sha256':digest(catalog_raw)},'installation_id':ident,
                     'old_runtime':{'path':str(old_runtime),'sha256':digest(old_runtime.read_bytes())},
                     'source_profile':{'path':'old-profile','sha256':'a'*64},'desktop_runtime':{'path':'new-runtime','sha256':'b'*64},
                     'source_database':str(source),'database':str(target),'baseline_sha256':digest(original),'lineage':lineage,
                     'old_binding_hashes':{b.SDK_CONFIG_NAME:digest(b'sdk')}}
            loaded = (stage, {'guard_hashes':{b.SDK_CONFIG_NAME:digest(b'sdk')}}, {'data_root':str(data)}, {'store_path':str(legacy)},
                      {'control_root':str(old_control),'state_root':str(state)}, {'artifacts':{'settings_store_config':{}}}, b'approved', control)
            with (patch.object(activation, '_load', return_value=loaded), patch.object(activation, 'verify_old_profile'),
                  patch.object(activation, '_binding_changes', return_value=(changes, {'binding':binding})),
                  patch.object(activation.b, '_validate_guard_map', return_value={}), patch.object(activation.b, '_read_guards'),
                  patch.object(activation, '_verify_new_profile')):
                result = activation.execute(control/'formal-stage.json', '2'*64, 'activate')
            self.assertEqual(result['status'], 'activated')
            self.assertEqual((control/'legacy-before.private.json').read_bytes(), original)
            self.assertEqual(json.loads(catalog.read_bytes())['entries'][0]['runtimePath'], 'new-runtime')
            # Simulate guard loss after commit followed by real new target progress.
            lockdir = Path(str(catalog)+'.write-lock'); lockdir.mkdir()
            (lockdir/'owner.json').write_bytes((control/'activation-owner.json').read_bytes())
            with SQLiteStateStore(target, binding=binding, save_id=ident) as changed:
                appended = {'role':[{'kind':'fixture','timestamp':5}]}
                prepared = {'fields':{'skins':{}},'domains':{},'appended':appended,'receipts':[],'indexes':[]}
                delta = build_delta({}, {'skins':{}}, prepared, changed.heads)
                changed.commit(expected_revision=2,fields=prepared['fields'],appended=appended,domains={},receipts=[],
                    effects={('role',1):{'format':'ag-local-effect-v1','delta':delta}},indexes=[])
            with (patch.object(activation,'_load',return_value=loaded), patch.object(activation,'verify_old_profile'),
                  patch.object(activation,'_check_old_owner'), patch.object(activation,'_validate_recovery_intent'),
                  patch.object(activation,'_read_spec',return_value=canonical({'binding':binding}))):
                with self.assertRaises(ValueError):
                    activation.execute(control/'formal-stage.json','2'*64,'recover')
            self.assertEqual(json.loads(catalog.read_bytes())['entries'][0]['runtimePath'], 'new-runtime')

    def test_direct_or_invalid_guard_input_fails_before_writes(self):
        script = Path(__file__).resolve().parents[2] / 'tools/deploy/activate_sqlite_instance.py'
        with tempfile.TemporaryDirectory() as directory:
            stage = Path(directory) / 'formal-stage.json'
            stage.write_bytes(b'{}')
            args = [sys.executable, '-I', '-B', str(script), '--stage', str(stage), '--stage-sha', '0'*64,
                    '--operation', 'activate', '--attempt-id', str(uuid.uuid4()), '--bundle', directory, '--bundle-sha', '1'*64]
            for supplied in (None, b'{"invalid":true}\n'):
                result = subprocess.run(args, input=supplied, stdin=subprocess.DEVNULL if supplied is None else None,
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stderr, b'')
                self.assertEqual(list(Path(directory).iterdir()), [stage])

    def test_real_pipe_handshake_reports_safe_bundle_failure(self):
        script = Path(__file__).resolve().parents[2] / 'tools/deploy/activate_sqlite_instance.py'
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve(); control = root/'control'; control.mkdir()
            stage = control/'formal-stage.json'; stage_raw = json.dumps({'output':str(root),
                'catalog':{'path':str(root/'deployment-catalog-v1.json')}}).encode(); stage.write_bytes(stage_raw)
            stage_sha = hashlib.sha256(stage_raw).hexdigest(); attempt = str(uuid.uuid4())
            args = [sys.executable, '-I', '-S', '-B', str(script), '--stage', str(stage), '--stage-sha', stage_sha,
                    '--operation', 'activate', '--attempt-id', attempt, '--bundle', str(root), '--bundle-sha', '1'*64]
            child = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            message = {'format_version':1,'kind':'electron-sqlite-activation-guard','attempt_id':attempt,
                       'stage_sha256':stage_sha,'operation':'activate','user_data':str(root),'nonce':'a'*64}
            try:
                child.stdin.write((json.dumps(message)+'\n').encode()); child.stdin.flush()
                self.assertEqual(child.wait(timeout=10), 1)
                self.assertEqual(child.stderr.read(), b'')
                result = json.loads((control/('activation-result-'+attempt+'.json')).read_bytes())
                self.assertFalse(result['valid']); self.assertEqual(result['reason'], 'promotion-failed')
            finally:
                child.stdin.close(); child.stdout.close(); child.stderr.close()

    def test_owned_transaction_commits_or_recovers_after_profile_rejection(self):
        for fail in (False, True):
            with self.subTest(fail=fail), tempfile.TemporaryDirectory() as directory:
                root = Path(directory).resolve(); control = root / 'control'; control.mkdir()
                data = root / 'data'; data.mkdir(); old_control = root / 'old-control'; old_control.mkdir()
                state = root / 'state'; state.mkdir(); legacy = root / 'save.json'; legacy.write_bytes(b'legacy')
                old_runtime = root / 'old-runtime.json'; old_runtime.write_text(json.dumps({'profilePath':'old-profile','profileSha256':'a'*64}))
                catalog = root / 'deployment-catalog-v1.json'; ident = str(uuid.uuid4())
                catalog_raw = json.dumps({'format_version':1,'active_id':ident,'entries':[{'id':ident,'name':'Player',
                    'runtimePath':str(old_runtime),'runtimeSha256':hashlib.sha256(old_runtime.read_bytes()).hexdigest()}]}).encode()
                catalog.write_bytes(catalog_raw)
                targets = [data / b.MANIFEST_NAME, data / b.SETTINGS_CONFIG_NAME, data / b.PLAN_NAME]
                for index, target in enumerate(targets): target.write_bytes(f'old-{index}'.encode())
                (data/b.SDK_CONFIG_NAME).write_bytes(b'sdk')
                changes = [(target, hashlib.sha256(target.read_bytes()).hexdigest(), f'new-{index}'.encode())
                           for index, target in enumerate(targets)]
                stage_sha = '2'*64
                stage = {'catalog':{'path':str(catalog),'sha256':hashlib.sha256(catalog_raw).hexdigest()},
                    'installation_id':ident,'old_runtime':{'path':str(old_runtime),'sha256':hashlib.sha256(old_runtime.read_bytes()).hexdigest()},
                    'source_profile':{'path':'old-profile','sha256':'a'*64}, 'desktop_runtime':{'path':'new-runtime','sha256':'b'*64},
                    'source_database':str(root/'qa.sqlite3'),'database':str(root/'target.sqlite3'),
                    'baseline_sha256':hashlib.sha256(b'legacy').hexdigest(),'lineage':{'format':'sqlite-verified-fork-v1','source_save_id':'qa'},
                    'old_binding_hashes':{b.SDK_CONFIG_NAME:digest(b'sdk')}}
                deployment = {'data_root':str(data)}; old = {'store_path':str(legacy)}
                old_deployment = {'control_root':str(old_control),'state_root':str(state)}
                loaded = (stage, {'guard_hashes':{b.SDK_CONFIG_NAME:digest(b'sdk')}}, deployment, old, old_deployment,
                          {'artifacts':{'settings_store_config':{}}}, b'approved', control)
                def verify_new(*_args):
                    self.assertEqual(catalog.read_bytes(), catalog_raw)
                    if fail: raise ValueError('invalid-new-profile')
                with (patch.object(activation, '_load', return_value=loaded),
                      patch.object(activation, 'verify_old_profile'), patch.object(activation, 'verify_pair'),
                      patch.object(activation, '_check_old_owner'),
                      patch.object(activation, '_binding_changes', return_value=(changes, {'binding':{}})),
                      patch.object(activation.b, '_validate_guard_map', return_value={}), patch.object(activation.b, '_read_guards'),
                      patch.object(activation, '_verify_new_profile', side_effect=verify_new),
                      patch.object(activation, '_validate_recovery_intent'),
                      patch.object(activation.service, 'owner_lock', return_value=contextlib.nullcontext()),
                      patch.object(activation.service, '_lock_file', side_effect=lambda *_: contextlib.nullcontext()),
                      patch.object(activation.client, 'Lease', side_effect=lambda *_: contextlib.nullcontext()),
                      patch.object(activation, 'SQLiteStateStore', _Store)):
                    if fail:
                        with self.assertRaisesRegex(ValueError, 'invalid-new-profile'):
                            activation.execute(control/'formal-stage.json', stage_sha, 'activate')
                        self.assertEqual([p.read_bytes() for p in targets], [f'old-{i}'.encode() for i in range(3)])
                        # Crash after owner unlink but before lock-directory removal.
                        (Path(str(catalog)+'.write-lock')/'owner.json').unlink()
                        with patch.object(activation, '_read_spec', return_value=b'{"binding":{}}'):
                            legacy.write_bytes(b'changed')
                            with self.assertRaisesRegex(ValueError, 'promotion-baseline-drift'):
                                activation.execute(control/'formal-stage.json', stage_sha, 'recover')
                            legacy.write_bytes(b'legacy')
                            result = activation.execute(control/'formal-stage.json', stage_sha, 'recover')
                        self.assertEqual(result['status'], 'recovered')
                        self.assertEqual(catalog.read_bytes(), catalog_raw)
                    else:
                        result = activation.execute(control/'formal-stage.json', stage_sha, 'activate')
                        self.assertEqual(result['status'], 'activated')
                        self.assertEqual(json.loads(catalog.read_bytes())['entries'][0]['runtimePath'], 'new-runtime')
                    self.assertFalse(Path(str(catalog)+'.write-lock').exists())

    def test_recovery_intent_is_anchored_to_stage_hashes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve(); data = root/'data'; data.mkdir(); ident = str(uuid.uuid4())
            old_runtime = root/'old-runtime.json'; old_runtime.write_text(json.dumps({'profilePath':'old-profile','profileSha256':'a'*64}))
            catalog = root/'deployment-catalog-v1.json'
            catalog_raw = json.dumps({'format_version':1,'active_id':ident,'entries':[{'id':ident,'name':'Player',
                'runtimePath':str(old_runtime),'runtimeSha256':digest(old_runtime.read_bytes())}]}).encode(); catalog.write_bytes(catalog_raw)
            stage = {'installation_id':ident,'old_runtime':{'path':str(old_runtime),'sha256':digest(old_runtime.read_bytes())},
                     'source_profile':{'path':'old-profile','sha256':'a'*64},'desktop_runtime':{'path':'new-runtime','sha256':'b'*64},
                     'catalog':{'path':str(catalog),'sha256':digest(catalog_raw)}}
            targets = [data/b.MANIFEST_NAME, data/b.SETTINGS_CONFIG_NAME, data/b.PLAN_NAME, catalog]
            for index,path in enumerate(targets[:3]): path.write_bytes(f'old-{index}'.encode())
            stage['old_binding_hashes'] = {name:digest((data/name).read_bytes()) for name in
                                           (b.MANIFEST_NAME,b.SETTINGS_CONFIG_NAME,b.PLAN_NAME)}
            (data/b.SDK_CONFIG_NAME).write_bytes(b'sdk')
            stage['old_binding_hashes'][b.SDK_CONFIG_NAME] = digest(b'sdk')
            new = [b'new-0',b'new-1',b'new-2',activation._new_catalog_bytes(stage,catalog_raw)]
            changes = [(path,digest(path.read_bytes()),raw) for path,raw in zip(targets,new)]
            owner = str(uuid.uuid4()); journal_dir = root/'journal'
            activation.prepare_journal(journal_dir,owner,changes)
            profile = {'approved_manifest':{'sha256':digest(new[0])},'client_plan_template':{'sha256':digest(new[2])},
                       'guard_hashes':{b.SDK_CONFIG_NAME:digest(b'sdk')}}
            approved = {'artifacts':{'settings_store_config':{'sha256':digest(new[1])}}}
            activation._validate_recovery_intent(journal_dir,owner,targets,stage,profile,approved)
            stage['old_binding_hashes'][b.PLAN_NAME] = 'f'*64
            with self.assertRaisesRegex(ValueError, 'promotion-journal-invalid'):
                activation._validate_recovery_intent(journal_dir,owner,targets,stage,profile,approved)
