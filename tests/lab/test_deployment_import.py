import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools.deploy import import_legacy_instance as importer
from tools.runtime import build_phase_manifest as builder


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class ImportFixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.repo = self.root / 'repo'
        self.reference = self.root / 'reference'
        self.data = self.root / 'data'
        self.runtime = self.root / 'runtime'
        self.control = self.root / 'old-control'
        for directory in (self.repo, self.reference, self.data, self.runtime, self.control):
            directory.mkdir()
        self.dest = self.root / 'new-installation'
        self.launch = ('tools/lab/run_sdk_initialization_login.py', 'tools/runtime/build_phase_manifest.py')
        self.extra = ('tools/lab/deployment_instance.py',)
        self.write(self.repo / self.launch[0], b'MODULE_PATHS = {"v5_server": "v5_server/__init__.py", "v5_server.business.h05_tls_resources_probe": "v5_server/business/h05_tls_resources_probe.py"}\n')
        for relative in (*self.launch[1:], *self.extra):
            self.write(self.repo / relative, relative.encode())
        bootstrap = self.write(self.repo / 'v5_server/bootstrap/phase_runtime.py', b'bootstrap')
        module = self.write(self.repo / 'v5_server/__init__.py', b'module')
        changeable_module = self.write(self.repo / 'v5_server/business/h05_tls_resources_probe.py', b'original')
        self.write(self.runtime / 'python.exe', b'python')
        self.write(self.runtime / 'Lib/stdlib.py', b'stdlib')
        runtime_lock = self.write(self.control / 'runtime-lock.json', b'{"format_version":1,"implementation":"CPython","python":"3.13","installed_dependencies":[],"site_enabled":false}')
        python = self.spec(self.runtime / 'python.exe')
        for name in importer.GUARDS:
            self.write(self.data / name, ('guard:' + name).encode())
        store = self.write(self.root / 'formal-save.json', b'{"format_version":7,"binding":"fixture"}')
        settings = self.write(self.reference / importer.MASTER_PATHS['settings_store_config'], json.dumps({
            'format_version': 7, 'path': str(store), 'binding': 'fixture'}).encode())
        schema = self.write(self.repo / 'v5_server/artifacts/app307-resource321-static/schema.json', b'schema')
        artifacts = {}
        for role in importer.HEALTH_ROLES:
            file = (settings if role == 'settings_store_config' else schema if role == 'schema'
                    else self.data / 'local-sdk-cache-seed.json' if role == 'local_sdk_cache_seed'
                    else self.write(self.reference / importer.MASTER_PATHS.get(role, role + '.json'), role.encode()))
            artifacts[role] = self.spec(file)
        self.write(self.reference / 'probe/sdk-probe-config.json', b'probe')
        artifacts['sdk_probe_config'] = self.spec(self.reference / 'probe/sdk-probe-config.json')
        for role, filename in importer.DATA_ARTIFACT_PATHS.items():
            if filename in importer.GUARDS:
                self.write(self.data / filename, Path(artifacts[role]['path']).read_bytes())
        listeners = [{'capability': role, 'address': '127.0.0.1', 'port': 13000 + i}
                     for i, role in enumerate(('sdk', 'gateway', 'authentication', 'battle_udp'))]
        manifest = {'format_version': 3, 'phase': 'initialization', 'entry': 'v5_server.business.h07_local_initialization',
                    'listeners': listeners, 'handlers': {'sdk': ['GET /sdk/config'], 'gateway': [10038, 10050],
                    'authentication': [10042], 'battle_udp': [100]},
                    'bootstrap': self.spec(bootstrap), 'modules': {'v5_server': self.spec(module),
                    'v5_server.business.h05_tls_resources_probe': self.spec(changeable_module)},
                    'artifacts': artifacts, 'runtime': {'executable': python, 'base_prefix': str(self.runtime),
                    'search_paths': [str(self.runtime)], 'lock': self.spec(runtime_lock),
                    'files': [self.spec(self.runtime / 'Lib/stdlib.py'), self.spec(self.runtime / 'python.exe')]}}
        approved = self.write(self.control / 'approved.json', json.dumps(manifest).encode())
        prior = self.root / 'prior'; prior.mkdir()
        records = []
        for name in importer.PRIOR:
            file = self.write(prior / name, name.encode())
            records.append({'name': name, 'sha256': sha(file.read_bytes())})
        summary = self.write(self.root / 'summary.json', json.dumps({'input_records': records}).encode())
        owner = self.write(self.root / 'owner.json', b'owner')
        network = self.write(self.root / 'network.json', b'network')
        plan = {role + '_sha256': spec['sha256'] for role, spec in artifacts.items() if role in importer.HEALTH_ROLES}
        plan['prior_summary_sha256'] = sha(summary.read_bytes())
        cert_dirs = []
        for prefix in ('', 'open_'):
            directory = self.root / (prefix + 'cert'); directory.mkdir(); cert_dirs.append(directory)
            for name, field in (('server-cert.cer', 'certificate_der_sha256'), ('trust-ownership.json', 'trust_ownership_sha256')):
                cert = self.write(directory / name, (prefix + name).encode())
                plan[prefix + field] = sha(cert.read_bytes())
        while len(plan) < 38:
            plan['extra' + str(len(plan))] = None
        client_plan = self.write(self.control / 'template.json', json.dumps(plan).encode())
        profile = {'format_version': 1, 'python': python, 'approved_manifest': self.spec(approved),
                   'client_plan_template': self.spec(client_plan),
                   'launch_files': {relative: sha((self.repo / relative).read_bytes()) for relative in self.launch},
                   'guard_hashes': {name: sha((self.data / name).read_bytes()) for name in importer.GUARDS},
                   'data_root': str(self.data), 'store_path': str(store), 'ttl_seconds': None}
        self.profile = self.write(self.control / 'profile.json', json.dumps(profile).encode())
        layout = {key: str(self.root) for key in importer.FIELDS}
        layout.update(format_version=1, installation_id='123e4567-e89b-42d3-a456-426614174000',
                      strategy='legacy-account', account_name='AGLocalLab', application_root=str(self.repo),
                      reference_root=str(self.reference), account_ownership_path=str(owner), network_guard_path=str(network),
                      base_certificate_directory=str(cert_dirs[0]), open_certificate_directory=str(cert_dirs[1]),
                      prior_summary_path=str(summary), prior_run_directory=str(prior))
        self.template = self.write(self.root / 'layout.json', json.dumps(layout).encode())
        self.store = store
        self.patchers = [patch.object(importer, 'ROOT', self.repo), patch.object(importer, 'LAUNCH', self.launch),
                         patch.object(importer, 'V2_EXTRA', self.extra)]
        for item in self.patchers:
            item.start(); self.addCleanup(item.stop)

    @staticmethod
    def write(path, raw):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        return path

    @staticmethod
    def spec(path):
        return {'path': str(path), 'sha256': sha(path.read_bytes())}

    def plan(self):
        return importer.plan_import(self.profile, self.dest, self.template)

    def test_plan_is_read_only_and_preserves_reference_and_save_paths(self):
        before = self.store.read_bytes()
        plan = self.plan()
        self.assertFalse(self.dest.exists())
        self.assertEqual(plan['profile']['store_path'], str(self.store))
        self.assertEqual(plan['artifacts']['settings_store_config'], str(self.dest / 'reference' / importer.MASTER_PATHS['settings_store_config']))
        self.assertEqual(plan['artifacts']['local_sdk_cache_seed'], str(self.dest / 'data/local-sdk-cache-seed.json'))
        self.assertEqual(plan['layout']['control_root'], str(self.dest / 'control'))
        self.assertEqual(self.store.read_bytes(), before)
        self.assertNotIn(self.store, plan['copies'])

    def test_rejects_drift_existing_destination_and_extra_runtime_file(self):
        (self.reference / importer.MASTER_PATHS['seed']).write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'file-binding-changed'):
            self.plan()
        (self.reference / importer.MASTER_PATHS['seed']).write_bytes(b'seed')
        self.dest.mkdir()
        with self.assertRaisesRegex(ValueError, 'destination-exists'):
            self.plan()
        self.dest.rmdir()
        self.write(self.runtime / 'unlisted', b'unlisted')
        with self.assertRaisesRegex(ValueError, 'runtime-file-set-changed'):
            self.plan()

    def test_application_copy_has_no_source_tree_dependency(self):
        # Include only admitted modules, bootstrap and launch tools, never the development tree.
        with patch.object(importer, 'PROVENANCE_TOOLS', ()):
            plan = importer.plan_import(self.profile, self.dest, self.template, copy_application=True)
        application = self.dest / 'application'
        self.assertEqual(plan['layout']['application_root'], str(application))
        for value in plan['modules'].values():
            self.assertTrue(Path(value).is_relative_to(application))
            self.assertIn(Path(value), plan['copies'])
        self.assertEqual(plan['artifacts']['schema'], str(application / 'v5_server/artifacts/app307-resource321-static/schema.json'))
        self.assertIn(application / 'v5_server/bootstrap/phase_runtime.py', plan['copies'])
        self.assertNotIn(self.store, (source for source, _ in plan['copies'].values()))
        self.assertFalse(self.dest.exists())

    def test_synthetic_apply_copies_bound_files_and_never_writes_save(self):
        plan = self.plan()
        before = self.store.read_bytes()
        def fake_build(config, interpreter, expected, output, cwd):
            self.assertEqual(config['artifacts']['sdk_probe_config'], str(cwd / 'sdk-probe-config.json'))
            self.assertEqual((cwd / 'sdk-probe-config.json').read_bytes(), b'probe')
            output.mkdir()
            observed = [{'path': str(self.dest / 'runtime' / relative), 'sha256': digest}
                        for relative, digest in plan['inventory'].items()]
            lock = output / 'runtime-lock.json'
            lock.write_text(json.dumps(plan['runtime_lock']), encoding='utf-8')
            manifest = dict(config, cwd=str(cwd), runtime={'base_prefix': str(self.dest / 'runtime'), 'files': observed,
                                             'search_paths': plan['runtime_search_paths'], 'lock': self.spec(lock),
                                             'executable': {'path': str(interpreter), 'sha256': expected}})
            manifest['modules'] = {name: self.spec(Path(file)) for name, file in config['modules'].items()}
            manifest['artifacts'] = {name: self.spec(Path(file)) for name, file in config['artifacts'].items()}
            manifest['bootstrap'] = plan['approved']['bootstrap']
            file = output / 'phase-manifest.json'
            file.write_text(json.dumps(manifest), encoding='utf-8')
            return self.spec(file), {}
        with patch.object(builder, 'build', side_effect=fake_build):
            result = importer.apply_import(plan)
        self.assertEqual(self.store.read_bytes(), before)
        self.assertEqual((self.dest / 'runtime/Lib/stdlib.py').read_bytes(), b'stdlib')
        self.assertEqual(json.loads(Path(result['profile']).read_text())['store_path'], str(self.store))
        self.assertEqual(json.loads((self.dest / 'control/desktop-runtime.json').read_text())['version'], 1)
        initial = json.loads((self.dest / 'data/sdk-initialization-login.json').read_bytes())
        approved = json.loads(Path(json.loads(Path(result['profile']).read_bytes())['approved_manifest']['path']).read_bytes())
        self.assertEqual(initial['manifest_sha256'], sha((self.dest / 'data/sdk-initialization-login-phase-manifest.json').read_bytes()))
        self.assertEqual(initial['instance_id'], Path(approved['cwd']).name[-36:])
        for role, filename in importer.DATA_ARTIFACT_PATHS.items():
            self.assertEqual(sha((self.dest / 'data' / filename).read_bytes()), approved['artifacts'][role]['sha256'])

    def test_opt_in_only_accepts_designated_source_changes(self):
        changeable = self.repo / 'v5_server/business/h05_tls_resources_probe.py'
        changeable.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'module-changed'):
            self.plan()
        importer.plan_import(self.profile, self.dest, self.template, True)
        (self.repo / 'v5_server/__init__.py').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'module-changed'):
            importer.plan_import(self.profile, self.dest, self.template, True)

    def test_handler_types_reject_bad_sdk_and_boolean_numeric_handler(self):
        profile = json.loads(self.profile.read_text())
        approved_path = Path(profile['approved_manifest']['path'])
        original = json.loads(approved_path.read_text())
        for capability, invalid in (('sdk', ['']), ('sdk', [7]), ('gateway', [True]),
                                    ('authentication', [False]), ('battle_udp', ['100'])):
            with self.subTest(capability=capability, invalid=invalid):
                modified = json.loads(json.dumps(original))
                modified['handlers'][capability] = invalid
                approved_path.write_text(json.dumps(modified))
                profile['approved_manifest'] = self.spec(approved_path)
                self.profile.write_text(json.dumps(profile))
                with self.assertRaisesRegex(ValueError, 'handlers-invalid'):
                    self.plan()


if __name__ == '__main__':
    unittest.main()
