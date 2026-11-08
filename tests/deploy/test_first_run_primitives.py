from pathlib import Path
import io
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tools.deploy import first_run


class FirstRunPrimitiveTests(unittest.TestCase):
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
