import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools.lab import deployment_instance as deployment
from tools.lab import run_local_service as service


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.layout = {key: str(self.root) for key in deployment.PATH_FIELDS}
        for key in deployment.FILE_FIELDS:
            path = self.root / (key + '.json')
            path.write_text('{}', encoding='utf-8')
            self.layout[key] = str(path)
        self.layout.update(format_version=1, installation_id='123e4567-e89b-42d3-a456-426614174000',
                           strategy='legacy-account', account_name='AGLocalLab')
        self.path = self.root / 'deployment.json'

    def current_user_layout(self):
        installation_id = '123e4567-e89b-42d3-a456-426614174000'
        application = self.root / 'application'
        data = self.root / 'data'
        state = data / 'client-state' / installation_id
        application.mkdir()
        state.mkdir(parents=True)
        adapter_manifest = application / 'adapter-manifest.json'
        adapter_manifest.write_text('{}', encoding='utf-8')
        network_guard = self.root / 'network-guard.json'
        prior_summary = self.root / 'prior-summary.json'
        network_guard.write_text('{}', encoding='utf-8')
        prior_summary.write_text('{}', encoding='utf-8')
        return {
            'format_version': 2,
            'installation_id': installation_id,
            'strategy': 'current-user-lightweight',
            'application_root': str(application),
            'data_root': str(data),
            'control_root': str(self.root),
            'client_root': str(self.root),
            'client_logs_root': str(self.root),
            'reference_root': str(self.root),
            'runtime_root': str(self.root),
            'network_guard_path': str(network_guard),
            'base_certificate_directory': str(self.root),
            'open_certificate_directory': str(self.root),
            'prior_summary_path': str(prior_summary),
            'prior_run_directory': str(self.root),
            'state_root': str(state),
            'registry_key': f'Software\\AGLocal\\Instances\\{installation_id}\\PlayerPrefs',
            'adapter_manifest_path': str(adapter_manifest),
            'current_user_sid': 'S-1-5-21-123456789-234567890-345678901-1001',
        }

    def adapter_manifest_fixture(self):
        application = self.root / 'adapter-app'
        (application / 'tools' / 'lab').mkdir(parents=True)
        (application / 'bin').mkdir()
        assets = {
            'broker': ('bin/broker.bin', b'synthetic broker bytes'),
            'adapter': ('bin/adapter.bin', b'synthetic adapter bytes'),
            'policy': ('tools/lab/login_state_policy.py', b'synthetic policy bytes'),
        }
        manifest = {
            'format_version': 1,
            'tuple': '5.3.1-307-321',
            'abi_version': 1,
            **{name: {'path': relative, 'sha256': hashlib.sha256(content).hexdigest()}
               for name, (relative, content) in assets.items()},
            'client_sha256': 'a' * 64,
            'qualification_sha256': 'b' * 64,
        }
        for relative, content in assets.values():
            target = application.joinpath(*relative.split('/'))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        path = application / 'adapter-manifest.json'
        raw = json.dumps(manifest, separators=(',', ':')).encode()
        path.write_bytes(raw)
        return application, path, manifest, raw

    def write(self, raw=None):
        raw = raw if raw is not None else json.dumps(self.layout).encode()
        self.path.write_bytes(raw)
        return hashlib.sha256(raw).hexdigest()

    def test_valid_and_invalid_content(self):
        self.assertEqual(len(deployment.FIELDS), 19)
        self.assertEqual(len(deployment.CURRENT_USER_FIELDS), 19)
        digest = self.write()
        self.assertEqual(deployment.load(self.path, digest), self.layout)
        with self.assertRaisesRegex(ValueError, 'hash-mismatch'):
            deployment.load(self.path, '0' * 64)
        self.layout['strategy'] = 'current-user-profile'
        with self.assertRaisesRegex(ValueError, 'strategy-unsupported'):
            deployment.load(self.path, self.write())
        self.layout['strategy'] = 'legacy-account'
        self.layout['data_root'] = str(self.root / '..' / self.root.name)
        with self.assertRaisesRegex(ValueError, 'path-invalid'):
            deployment.load(self.path, self.write())
        raw = b'{"format_version":1,"format_version":1}'
        with self.assertRaises(ValueError):
            deployment.load(self.path, self.write(raw))
        with self.assertRaisesRegex(ValueError, 'size-invalid'):
            deployment.load(self.path, self.write(b' ' * 32769))

    def test_current_user_lightweight_exact_contract_and_boundaries(self):
        layout = self.current_user_layout()
        self.assertEqual(set(layout), deployment.CURRENT_USER_FIELDS)
        digest = self.write(json.dumps(layout).encode())
        self.assertEqual(deployment.load(self.path, digest), layout)

        invalid = dict(layout, registry_key=layout['registry_key'].replace('AGLocal', 'aglocal'))
        with self.assertRaisesRegex(ValueError, 'registry-key-invalid'):
            deployment.load(self.path, self.write(json.dumps(invalid).encode()))

        invalid = dict(layout, current_user_sid='S-1-not-a-sid')
        with self.assertRaisesRegex(ValueError, 'sid-invalid'):
            deployment.load(self.path, self.write(json.dumps(invalid).encode()))
        invalid = dict(layout, current_user_sid='S-1-5-' + ('1' * 184))
        with self.assertRaisesRegex(ValueError, 'sid-invalid'):
            deployment.load(self.path, self.write(json.dumps(invalid).encode()))

        outside_state = self.root / 'outside-state'
        outside_state.mkdir()
        invalid = dict(layout, state_root=str(outside_state))
        with self.assertRaisesRegex(ValueError, 'path-outside-root'):
            deployment.load(self.path, self.write(json.dumps(invalid).encode()))

        wrong_instance_state = self.root / 'data' / 'client-state' / '123e4567-e89b-42d3-a456-426614174001'
        wrong_instance_state.mkdir(parents=True)
        invalid = dict(layout, state_root=str(wrong_instance_state))
        with self.assertRaisesRegex(ValueError, 'path-outside-root'):
            deployment.load(self.path, self.write(json.dumps(invalid).encode()))

        outside_manifest = self.root / 'outside-adapter-manifest.json'
        outside_manifest.write_text('{}', encoding='utf-8')
        invalid = dict(layout, adapter_manifest_path=str(outside_manifest))
        with self.assertRaisesRegex(ValueError, 'path-outside-root'):
            deployment.load(self.path, self.write(json.dumps(invalid).encode()))

        invalid = dict(layout, strategy='future-strategy')
        with self.assertRaisesRegex(ValueError, 'strategy-unsupported'):
            deployment.load(self.path, self.write(json.dumps(invalid).encode()))
        invalid = dict(layout, format_version=3)
        with self.assertRaisesRegex(ValueError, 'strategy-unsupported'):
            deployment.load(self.path, self.write(json.dumps(invalid).encode()))

        invalid = dict(layout)
        del invalid['registry_key']
        with self.assertRaisesRegex(ValueError, 'contract-invalid'):
            deployment.load(self.path, self.write(json.dumps(invalid).encode()))

    def test_adapter_manifest_exact_contract_assets_and_bounds(self):
        application, path, manifest, raw = self.adapter_manifest_fixture()
        digest = hashlib.sha256(raw).hexdigest()
        self.assertEqual(deployment.load_adapter_manifest(path, digest, application), manifest)
        with self.assertRaisesRegex(ValueError, 'hash-mismatch'):
            deployment.load_adapter_manifest(path, '0' * 64, application)

        invalid_values = [
            dict(manifest, extra='rejected'),
            {key: value for key, value in manifest.items() if key != 'qualification_sha256'},
            dict(manifest, format_version=2),
            dict(manifest, tuple='5.3.1-307-322'),
            dict(manifest, abi_version=True),
            dict(manifest, client_sha256='A' * 64),
            dict(manifest, policy=dict(manifest['policy'], path='tools/lab/not-policy.py')),
            dict(manifest, broker=dict(manifest['broker'], path='../outside.bin')),
            dict(manifest, broker=dict(manifest['broker'], path='tools/lab/broker.bin:stream')),
            dict(manifest, adapter=dict(manifest['adapter'], path=str(self.root / 'outside.bin'))),
            dict(manifest, broker=dict(manifest['broker'], sha256='c' * 64)),
        ]
        for invalid in invalid_values:
            invalid_raw = json.dumps(invalid, separators=(',', ':')).encode()
            path.write_bytes(invalid_raw)
            with self.assertRaises(ValueError):
                deployment.load_adapter_manifest(path, hashlib.sha256(invalid_raw).hexdigest(), application)

        reparse_target = application / 'bin' / 'broker.bin'
        reparse_path = application / 'bin' / 'broker-link.bin'
        try:
            reparse_path.symlink_to(reparse_target)
        except OSError:
            pass
        else:
            invalid = dict(manifest, broker=dict(manifest['broker'], path='bin/broker-link.bin'))
            invalid_raw = json.dumps(invalid, separators=(',', ':')).encode()
            path.write_bytes(invalid_raw)
            with self.assertRaises(ValueError):
                deployment.load_adapter_manifest(path, hashlib.sha256(invalid_raw).hexdigest(), application)

        duplicate_raw = b'{"format_version":1,"format_version":1}'
        path.write_bytes(duplicate_raw)
        with self.assertRaisesRegex(ValueError, 'json-invalid'):
            deployment.load_adapter_manifest(path, hashlib.sha256(duplicate_raw).hexdigest(), application)
        oversized = b' ' * (deployment.ADAPTER_MANIFEST_MAX_BYTES + 1)
        path.write_bytes(oversized)
        with self.assertRaisesRegex(ValueError, 'size-invalid'):
            deployment.load_adapter_manifest(path, hashlib.sha256(oversized).hexdigest(), application)

    def test_adapter_manifest_v2_process_network_policy_is_exact(self):
        application, path, manifest, _ = self.adapter_manifest_fixture()
        manifest_v2 = dict(manifest, format_version=2, network_policy={
            'mode': deployment.PROCESS_NETWORK_POLICY,
            'receipt_sha256': 'c' * 64,
        })
        raw = json.dumps(manifest_v2, separators=(',', ':')).encode()
        path.write_bytes(raw)
        self.assertEqual(
            manifest_v2,
            deployment.load_adapter_manifest(path, hashlib.sha256(raw).hexdigest(), application),
        )

        invalid_cases = [
            dict(manifest_v2, network_policy={'mode': 'other', 'receipt_sha256': 'c' * 64}),
            dict(manifest_v2, network_policy={'mode': deployment.PROCESS_NETWORK_POLICY,
                                             'receipt_sha256': 'C' * 64}),
            dict(manifest_v2, network_policy={'mode': deployment.PROCESS_NETWORK_POLICY,
                                             'receipt_sha256': 'c' * 64, 'extra': True}),
            {key: value for key, value in manifest_v2.items() if key != 'network_policy'},
        ]
        for invalid in invalid_cases:
            invalid_raw = json.dumps(invalid, separators=(',', ':')).encode()
            path.write_bytes(invalid_raw)
            with self.assertRaises(ValueError):
                deployment.load_adapter_manifest(path, hashlib.sha256(invalid_raw).hexdigest(), application)

    def test_process_network_receipt_binds_exact_client_images_and_artifacts(self):
        client_root = self.root / 'selected-client'
        client_root.mkdir()
        common = {relative: hashlib.sha256(('common:' + relative).encode()).hexdigest()
                  for relative in deployment.CLIENT_IMAGE_COMMON}
        variants = {
            'baseline-307-321': {
                'GameAssembly.dll': hashlib.sha256(b'baseline assembly').hexdigest(),
                'AetherGazer_Data/il2cpp_data/Metadata/global-metadata.dat':
                    hashlib.sha256(b'baseline metadata').hexdigest(),
            },
            'native-hotfix-20261020-307-321': {
                'GameAssembly.dll': hashlib.sha256(b'hotfix assembly').hexdigest(),
                'AetherGazer_Data/il2cpp_data/Metadata/global-metadata.dat':
                    hashlib.sha256(b'hotfix metadata').hexdigest(),
            },
        }
        all_images = dict(common, **variants['baseline-307-321'])
        for relative, expected in all_images.items():
            content = next((raw for raw in (b'baseline assembly', b'baseline metadata')
                            if hashlib.sha256(raw).hexdigest() == expected),
                           ('common:' + relative).encode())
            target = client_root.joinpath(*relative.split('/'))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)

        with (patch.object(deployment, 'CLIENT_IMAGE_COMMON', common),
              patch.object(deployment, 'CLIENT_IMAGE_VARIANTS', variants)):
            identified = deployment.identify_client_images(client_root, common['AetherGazer.exe'])
            self.assertEqual('baseline-307-321', identified['client_build'])
            receipt = {
                'format_version': 2,
                'policy': deployment.PROCESS_NETWORK_POLICY,
                'client_root': str(client_root),
                **identified,
                'adapter_sha256': 'a' * 64,
                'broker_sha256': 'b' * 64,
                'configuration_lifetime': 'owned-client-process',
            }
            receipt_path = self.root / 'network-guard.json'
            raw = json.dumps(receipt, separators=(',', ':')).encode()
            receipt_path.write_bytes(raw)
            actual = deployment.load_process_network_config(
                receipt_path, hashlib.sha256(raw).hexdigest(), client_root,
                common['AetherGazer.exe'], 'a' * 64, 'b' * 64,
            )
            self.assertEqual(receipt, actual)

            invalid = dict(receipt, client_root=str(self.root))
            with self.assertRaisesRegex(ValueError, 'client-root-mismatch'):
                deployment.validate_process_network_config(
                    invalid, client_root, common['AetherGazer.exe'], 'a' * 64, 'b' * 64,
                )
            invalid = dict(receipt, broker_sha256='c' * 64)
            with self.assertRaisesRegex(ValueError, 'adapter-binding-mismatch'):
                deployment.validate_process_network_config(
                    invalid, client_root, common['AetherGazer.exe'], 'a' * 64, 'b' * 64,
                )
            changed_images = dict(receipt['client_images'], **{'AetherGazer.exe': '0' * 64})
            invalid = dict(receipt, client_images=changed_images)
            with self.assertRaisesRegex(ValueError, 'client-images-mismatch'):
                deployment.validate_process_network_config(
                    invalid, client_root, common['AetherGazer.exe'], 'a' * 64, 'b' * 64,
                )
            with self.assertRaisesRegex(ValueError, 'hash-mismatch'):
                deployment.load_process_network_config(
                    receipt_path, '0' * 64, client_root,
                    common['AetherGazer.exe'], 'a' * 64, 'b' * 64,
                )

    def test_shared_store_lock_across_distinct_control_roots(self):
        a, b = self.root / 'a', self.root / 'b'
        a.mkdir(); b.mkdir()
        store = self.root / 'store.json'
        store.write_text('{}')
        with service.owner_lock(store, a):
            with self.assertRaisesRegex(service.ServiceError, 'manual-service-already-running'):
                with service.owner_lock(store, b):
                    pass
        with service.owner_lock(store, b):
            pass

    def test_v2_runtime_and_control_boundaries_checked_before_approval(self):
        profile_path = self.root / 'profile.json'
        profile_path.write_text('{}')
        spec = {'path': str(self.path), 'sha256': self.write()}
        profile = dict(format_version=2, python={'path': str(self.root / 'python.exe')},
                       approved_manifest={'path': str(self.root / 'approved.json')},
                       client_plan_template={}, launch_files={key: 'a' * 64 for key in service.V2_LAUNCH_PATHS},
                       guard_hashes={}, data_root=str(self.root), store_path='', ttl_seconds=None,
                       deployment_instance=spec)
        layout = dict(self.layout, application_root=str(service.ROOT), runtime_root=str(self.root / 'other'))
        with (patch.object(service, '_read', return_value=json.dumps(profile).encode()),
              patch.object(service, '_verified', return_value=b''),
              patch.object(service, '_deployment', return_value=layout)):
            with self.assertRaisesRegex(service.ServiceError, 'deployment-layout-mismatch'):
                service.load_profile(profile_path)
        layout['runtime_root'] = str(self.root)
        with (patch.object(service, '_read', return_value=json.dumps(profile).encode()),
              patch.object(service, '_verified', return_value=b''),
              patch.object(service, '_deployment', return_value=layout),
              patch.object(service.sys, 'executable', str(self.root / 'python.exe'))):
            # Passing layout admission reaches the approved manifest parser.
            with self.assertRaisesRegex(service.ServiceError, 'invalid-json'):
                service.load_profile(profile_path)

    def test_profile_v1_and_v2_complete_admission(self):
        python = self.root / 'python.exe'
        python.write_bytes(b'python')
        store = self.root / 'store.json'
        store.write_text('{"format_version":7,"binding":"synthetic"}')
        approved_path = self.root / 'approved.json'
        template_path = self.root / 'template.json'
        approved = {'format_version': 3, 'entry': 'v5_server.business.h07_local_initialization',
                    'phase': 'initialization', 'runtime': {'executable': {'path': str(python), 'sha256': 'a' * 64}},
                    'bootstrap': {}, 'modules': {}, 'artifacts': {},
                    'listeners': [{'capability': role, 'address': '127.0.0.1', 'port': 12000 + index}
                                  for index, role in enumerate(('sdk', 'gateway', 'authentication', 'battle_udp'))]}
        for role in service.HEALTH_ROLES:
            approved['artifacts'][role] = {'path': str(self.root / role), 'sha256': 'a' * 64}
        approved['artifacts']['settings_store_config'] = {'path': str(self.root / 'config'), 'sha256': 'a' * 64}
        template = {field: 'a' * 64 for field in service.HEALTH_ROLES.values()}
        while len(template) < 38:
            template['extra' + str(len(template))] = None
        def verified(spec):
            path = spec.get('path', '')
            if path == str(approved_path):
                return json.dumps(approved).encode()
            if path == str(template_path):
                return json.dumps(template).encode()
            if path == str(self.root / 'config'):
                return json.dumps({'format_version': 7, 'path': str(store), 'binding': 'synthetic'}).encode()
            return b'verified'
        for version in (1, 2):
            profile = {'format_version': version, 'python': approved['runtime']['executable'],
                       'approved_manifest': {'path': str(approved_path), 'sha256': 'a' * 64},
                       'client_plan_template': {'path': str(template_path), 'sha256': 'a' * 64},
                       'launch_files': {p: 'a' * 64 for p in (service.LAUNCH_PATHS if version == 1 else service.V2_LAUNCH_PATHS)},
                       'guard_hashes': {n: 'a' * 64 for n in service.DATA_GUARD_NAMES},
                       'data_root': str(self.root), 'store_path': str(store), 'ttl_seconds': None}
            layout = dict(self.layout, application_root=str(service.ROOT))
            if version == 2:
                profile['deployment_instance'] = {'path': str(self.path), 'sha256': self.write()}
            profile_path = self.root / 'profile.json'
            profile_path.write_text(json.dumps(profile))
            with (patch.object(service, 'DATA_ROOT', self.root), patch.object(service, 'PRIVATE_ROOT', self.root),
                  patch.object(service.sys, 'executable', str(python)), patch.object(service, '_verified', side_effect=verified),
                  patch.object(service, '_deployment', return_value=layout)):
                result = service.load_profile(profile_path)
            self.assertEqual(result[0], profile)
            self.assertEqual(len(result), 4)

    def test_verified_v2_deployment_module_remains_compatible(self):
        app_source = self.root / 'tools' / 'lab' / 'deployment_instance.py'
        app_source.parent.mkdir(parents=True)
        app_source.write_bytes(Path(deployment.__file__).read_bytes())
        layout = dict(self.layout, application_root=str(self.root))
        deployment_raw = json.dumps(layout, separators=(',', ':')).encode()
        self.path.write_bytes(deployment_raw)
        profile = {
            'deployment_instance': {'path': str(self.path), 'sha256': hashlib.sha256(deployment_raw).hexdigest()},
            'launch_files': {'tools/lab/deployment_instance.py': hashlib.sha256(app_source.read_bytes()).hexdigest()},
        }
        with patch.object(service, 'ROOT', self.root):
            self.assertEqual(service._deployment(profile), layout)

    def test_profile_v3_current_user_adapter_manifest_admission(self):
        layout = self.current_user_layout()
        application = Path(layout['application_root'])
        python = self.root / 'python.exe'
        python.write_bytes(b'synthetic python bytes')
        python_spec = {'path': str(python), 'sha256': hashlib.sha256(python.read_bytes()).hexdigest()}

        launch_files = {}
        for relative in service.V3_LAUNCH_PATHS:
            source = application.joinpath(*relative.split('/'))
            source.parent.mkdir(parents=True, exist_ok=True)
            if relative == 'tools/lab/deployment_instance.py':
                source.write_bytes(Path(deployment.__file__).read_bytes())
            elif relative == 'tools/lab/login_state_policy.py':
                source.write_bytes(b'synthetic policy source bytes')
            else:
                source.write_bytes(('synthetic source ' + relative).encode())
            launch_files[relative] = hashlib.sha256(source.read_bytes()).hexdigest()

        assets = {
            'broker': ('tools/lab/broker.bin', b'synthetic broker bytes'),
            'adapter': ('tools/lab/adapter.bin', b'synthetic adapter bytes'),
            'policy': ('tools/lab/login_state_policy.py', b'synthetic policy source bytes'),
        }
        adapter_manifest = {
            'format_version': 1, 'tuple': '5.3.1-307-321', 'abi_version': 1,
            **{name: {'path': relative, 'sha256': hashlib.sha256(content).hexdigest()}
               for name, (relative, content) in assets.items()},
            'client_sha256': 'a' * 64, 'qualification_sha256': 'b' * 64,
        }
        for relative, content in assets.values():
            asset_path = application.joinpath(*relative.split('/'))
            asset_path.parent.mkdir(parents=True, exist_ok=True)
            asset_path.write_bytes(content)
        adapter_path = Path(layout['adapter_manifest_path'])
        adapter_raw = json.dumps(adapter_manifest, separators=(',', ':')).encode()
        adapter_path.write_bytes(adapter_raw)

        deployment_path = self.root / 'deployment-v3.json'
        deployment_raw = json.dumps(layout, separators=(',', ':')).encode()
        deployment_path.write_bytes(deployment_raw)
        profile_path = self.root / 'profile-v3.json'
        approved_path = self.root / 'approved-v3.json'
        template_path = self.root / 'template-v3.json'
        store_path = self.root / 'store-v3.json'
        config_path = self.root / 'settings-config-v3.json'
        bindings = {'session_config_sha256': '1' * 64, 'seed_sha256': '2' * 64,
                    'content_config_sha256': '3' * 64}
        store_path.write_text(json.dumps({'format_version': 7, 'binding': bindings}), encoding='utf-8')
        config_raw = json.dumps({'format_version': 7, 'path': str(store_path), 'binding': bindings}).encode()
        config_path.write_bytes(config_raw)

        approved = {'format_version': 3, 'entry': 'v5_server.business.h07_local_initialization',
                    'phase': 'initialization', 'runtime': {'executable': python_spec},
                    'bootstrap': {'path': str(self.root / 'bootstrap.bin'), 'sha256': 'd' * 64},
                    'modules': {}, 'artifacts': {},
                    'listeners': [{'capability': role, 'address': '127.0.0.1', 'port': 12000 + index}
                                  for index, role in enumerate(('sdk', 'gateway', 'authentication', 'battle_udp'))]}
        for role in service.HEALTH_ROLES:
            approved['artifacts'][role] = {'path': str(self.root / (role + '.bin')), 'sha256': 'a' * 64}
        approved['artifacts']['settings_store_config'] = {'path': str(config_path), 'sha256': hashlib.sha256(config_raw).hexdigest()}
        approved_raw = json.dumps(approved, separators=(',', ':')).encode()
        template = {field: 'a' * 64 for field in service.HEALTH_ROLES.values()}
        while len(template) < 38:
            template['extra' + str(len(template))] = None
        template_raw = json.dumps(template, separators=(',', ':')).encode()

        profile = {'format_version': 3, 'python': python_spec,
                   'approved_manifest': {'path': str(approved_path), 'sha256': hashlib.sha256(approved_raw).hexdigest()},
                   'client_plan_template': {'path': str(template_path), 'sha256': hashlib.sha256(template_raw).hexdigest()},
                   'launch_files': launch_files, 'guard_hashes': {name: 'e' * 64 for name in service.DATA_GUARD_NAMES},
                   'data_root': layout['data_root'], 'store_path': str(store_path), 'ttl_seconds': None,
                   'deployment_instance': {'path': str(deployment_path), 'sha256': hashlib.sha256(deployment_raw).hexdigest()},
                   'client_adapter_manifest': {'path': str(adapter_path), 'sha256': hashlib.sha256(adapter_raw).hexdigest()}}
        profile_path.write_text(json.dumps(profile), encoding='utf-8')

        original_verified = service._verified
        source_paths = {str(application.joinpath(*relative.split('/'))) for relative in service.V3_LAUNCH_PATHS}
        def verified(spec):
            path = spec.get('path', '')
            if path in source_paths or path == str(python):
                return original_verified(spec)
            if path == str(approved_path):
                return approved_raw
            if path == str(template_path):
                return template_raw
            if path == str(config_path):
                return config_raw
            return b'verified synthetic input'

        with (patch.object(service, 'ROOT', application), patch.object(service, '_verified', side_effect=verified),
              patch.object(service.sys, 'executable', str(python))):
            result = service.load_profile(profile_path)
            self.assertEqual(result[0], profile)
            self.assertEqual(len(result), 4)

            profile['client_adapter_manifest']['path'] = str(self.root / 'other-manifest.json')
            profile_path.write_text(json.dumps(profile), encoding='utf-8')
            with self.assertRaisesRegex(service.ServiceError, 'client-adapter-manifest-binding-invalid'):
                service.load_profile(profile_path)

            profile['client_adapter_manifest'] = {'path': str(adapter_path), 'sha256': '0' * 64}
            profile_path.write_text(json.dumps(profile), encoding='utf-8')
            with self.assertRaisesRegex(service.ServiceError, 'client-adapter-manifest-invalid'):
                service.load_profile(profile_path)

    def test_prepare_receives_deployment_control_root(self):
        from tools.lab import run_sdk_initialization_login as controller
        import contextlib
        from types import SimpleNamespace

        profile = {'format_version': 2, 'store_path': str(self.root / 'store'),
                   'deployment_instance': {'path': str(self.path), 'sha256': 'a' * 64}}
        layout = {'data_root': str(self.root), 'control_root': str(self.root)}
        marker = RuntimeError('prepare reached')
        with (patch.object(service, 'load_profile', return_value=(profile, {'listeners': [], 'runtime': {}}, b'{}', 'a' * 64)),
              patch.object(service, '_deployment', return_value=layout),
              patch.object(service, 'assert_ports_free'),
              patch.object(service, 'owner_lock', return_value=contextlib.nullcontext()),
              patch.object(service, 'build_arguments', return_value=SimpleNamespace()),
              patch.object(controller, '_validate_module_contract'),
              patch.object(controller, '_prepare', side_effect=marker) as prepare,
              contextlib.redirect_stdout(__import__('io').StringIO())):
            with self.assertRaisesRegex(RuntimeError, 'prepare reached'):
                service.run(self.root / 'profile.json')
        self.assertEqual(prepare.call_args.kwargs['output_root'], self.root)

    def test_preview_forwards_only_v2_binding(self):
        from types import SimpleNamespace
        output = json.dumps(dict(mode='Preview', plan_valid=True, static_bindings_verified=True,
                                 listeners_available=True, service_health_verified=True,
                                 client_started=False, helper_started=False, credentials_requested=False))
        with patch.object(service.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout=output)) as run:
            service._preview_launcher({'path': str(self.path), 'sha256': 'a' * 64})
            self.assertEqual(run.call_args.args[0][-4:], ['-DeploymentPath', str(self.path), '-DeploymentSha256', 'a' * 64])
            service._preview_launcher()
            self.assertNotIn('-DeploymentPath', run.call_args.args[0])


if __name__ == '__main__':
    unittest.main()
