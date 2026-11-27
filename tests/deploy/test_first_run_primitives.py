from pathlib import Path
import io
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tools.deploy import first_run


class FirstRunPrimitiveTests(unittest.TestCase):
    def test_device_reuse_requires_existing_pointer_without_provisioning(self):
        with tempfile.TemporaryDirectory() as temporary, patch.object(first_run, 'powershell') as invoke:
            root = Path(temporary)
            with self.assertRaisesRegex(ValueError, 'device-binding'):
                first_run.device_certificates(root, 'S-1-5-21-1-2-3-1001', reuse_only=True)
            invoke.assert_not_called()
            self.assertFalse((root / 'device.json').exists())

    def test_sqlite_release_selects_exact_legacy_launch_set_for_json_factory(self):
        from tools.lab.run_local_service import V3_LAUNCH_PATHS, V4_LAUNCH_PATHS
        rows = [{'path':'application/' + name, 'sha256':'a'*64} for name in V4_LAUNCH_PATHS]
        launch = first_run.factory_launch_files(rows, V3_LAUNCH_PATHS, V4_LAUNCH_PATHS)
        self.assertEqual(set(launch), set(V3_LAUNCH_PATHS))
        self.assertNotIn('tools/deploy/save_storage.py', launch)
        with self.assertRaises(ValueError):
            first_run.factory_launch_files(rows + [{'path':'application/unreviewed.py','sha256':'a'*64}], V3_LAUNCH_PATHS, V4_LAUNCH_PATHS)
        with self.assertRaises(ValueError):
            first_run.factory_launch_files(rows + [rows[0]], V3_LAUNCH_PATHS, V4_LAUNCH_PATHS)

    def test_factory_requires_current_module_closure_and_pinned_helper(self):
        from tools.lab.local_service_binding import CURRENT_SQLITE_MODULE_NAMES
        from tools.lab.run_local_service import V3_LAUNCH_PATHS, V4_LAUNCH_PATHS
        helper = 'application/tools/deploy/migrate_sqlite_save.py'
        release = {'modules': {name: {} for name in CURRENT_SQLITE_MODULE_NAMES}}
        files = {helper: {'path': helper, 'sha256': 'a' * 64}}
        self.assertTrue(first_run.factory_sqlite_capable(release, files, CURRENT_SQLITE_MODULE_NAMES))
        self.assertFalse(first_run.factory_sqlite_capable(release, {}, CURRENT_SQLITE_MODULE_NAMES))
        incomplete = {'modules': dict(release['modules'])}
        incomplete['modules'].pop('v5_server.business.h09_actual_login')
        self.assertFalse(first_run.factory_sqlite_capable(incomplete, files, CURRENT_SQLITE_MODULE_NAMES))
        self.assertFalse(first_run.factory_sqlite_capable(release, files, ()))
        self.assertFalse(first_run.factory_sqlite_capable(release, {helper: {'path': helper, 'sha256': 'bad'}},
                                                          CURRENT_SQLITE_MODULE_NAMES))
        rows = [{'path': 'application/' + name, 'sha256': 'a' * 64} for name in V4_LAUNCH_PATHS]
        self.assertEqual(set(first_run.factory_launch_files(rows, V3_LAUNCH_PATHS, V4_LAUNCH_PATHS, sqlite=True)),
                         set(V4_LAUNCH_PATHS))
        with self.assertRaises(ValueError):
            first_run.factory_launch_files(rows[:-1], V3_LAUNCH_PATHS, V4_LAUNCH_PATHS, sqlite=True)
    def test_interrupted_engine_can_retry_without_overwriting_partial_attempt(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            bundle, data, client = (base / name for name in ('bundle', 'data', 'client'))
            for directory in (bundle, data, client):
                directory.mkdir()
            source = bundle / 'runtime/python.exe'
            source.parent.mkdir()
            source.write_bytes(b'fixture-runtime')
            row = {'path': 'runtime/python.exe', 'sha256': first_run.digest(source.read_bytes()),
                   'size': source.stat().st_size, 'role': 'runtime'}
            files = {row['path']: row}
            with patch.object(first_run, 'json_new', side_effect=OSError('seal-failure')):
                with self.assertRaises(OSError):
                    first_run.engine_install(bundle, {}, files, 'a' * 64, data, client)
            incomplete = list((data / 'engines').iterdir())
            self.assertEqual(len(incomplete), 1)
            self.assertTrue(incomplete[0].name.startswith('.prepare-'))
            installed = first_run.engine_install(bundle, {}, files, 'a' * 64, data, client)
            self.assertTrue((installed / 'installation.json').is_file())
            self.assertEqual((incomplete[0] / 'runtime/python.exe').read_bytes(), b'fixture-runtime')
            self.assertEqual((installed / 'runtime/python.exe').read_bytes(), b'fixture-runtime')

    def test_save_name_cannot_be_interpreted_as_a_prologue_option(self):
        arguments = ['first_run.py', '--bundle', 'bundle', '--bundle-sha256', 'a' * 64,
                     '--client', 'client', '--name=--skip-prologue']
        with patch.object(first_run.sys, 'argv', arguments), patch.object(first_run.sys, 'stdout', io.StringIO()), \
                patch.object(first_run, 'create', return_value={'valid': True}) as create:
            self.assertEqual(first_run.main(), 0)
            self.assertEqual(create.call_args.args[4], '--skip-prologue')
            self.assertFalse(create.call_args.args[5])

    def test_windows_powershell_module_path_is_removed_case_insensitively(self):
        for spelling in ("PSMODULEPATH", "PSModulePath", "psmodulepath"):
            result = subprocess.CompletedProcess([], 0, b'{"valid":true}', b'')
            with self.subTest(spelling=spelling), patch.dict(first_run.os.environ, {spelling: "foreign-modules"}), \
                    patch.object(first_run, 'plain', side_effect=lambda value, **_: Path(value)), \
                    patch.object(first_run.subprocess, 'run', return_value=result) as run:
                first_run.powershell(Path('device-library.ps1'), '-Mode', 'Inspect')
                self.assertFalse(any(key.upper() == 'PSMODULEPATH' for key in run.call_args.kwargs['env']))

    def test_existing_file_is_never_replaced(self):
        with tempfile.TemporaryDirectory() as temporary:
            existing = Path(temporary) / 'keep.json'
            existing.write_bytes(b'existing-data')
            with self.assertRaises(FileExistsError):
                first_run.write_new(existing, b'new-data')
            self.assertEqual(existing.read_bytes(), b'existing-data')


if __name__ == '__main__':
    unittest.main()
