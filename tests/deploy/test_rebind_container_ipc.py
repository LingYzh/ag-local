"""Exercise the real Windows PowerShell/Python JSON boundary."""
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('rebind_ipc_first_run', ROOT / 'tools/deploy/first_run.py')
FIRST_RUN = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(FIRST_RUN)


@unittest.skipUnless(os.name == 'nt', 'Windows ACL and PowerShell integration')
class RebindContainerIpcTests(unittest.TestCase):
    def assert_safe_temp_fixture(self, directory, prefix):
        root = Path(directory)
        self.assertTrue(root.name.startswith(prefix))
        self.assertFalse(root.is_symlink())
        resolved = root.resolve(strict=True)
        temp_root = Path(tempfile.gettempdir()).resolve(strict=True)
        self.assertEqual(resolved.parent, temp_root)
        for current in (resolved, *resolved.rglob('*')):
            self.assertFalse(current.is_symlink(), str(current))
            attributes = getattr(current.lstat(), 'st_file_attributes', 0)
            self.assertFalse(attributes & 0x400, str(current))

    def test_non_ascii_directory_round_trips_through_redirected_powershell(self):
        with tempfile.TemporaryDirectory(prefix='ag-rebind-ipc-') as directory:
            native = Path(directory) / '\u4e2d\u6587 \u7ee7\u627f\u6863\U0001f31f'
            native.mkdir()
            result = FIRST_RUN.powershell(ROOT / 'tools/deploy/rebind-container.ps1',
                                         '-NativeDirectory', native, '-ExpectedSid', FIRST_RUN.sid())
            self.assertIs(result['valid'], True)
            self.assertEqual(result['container'], str(native / 'client-bindings'))
            self.assertTrue(Path(result['container']).is_dir())
            self.assert_safe_temp_fixture(directory, 'ag-rebind-ipc-')

    def test_device_library_and_preview_paths_round_trip_as_utf8(self):
        with tempfile.TemporaryDirectory(prefix='ag-device-ipc-') as directory:
            parent = Path(directory) / '\u4e2d\u6587 \u81ea\u9009\u4f4d\u7f6e \U0001f680'
            parent.mkdir()
            sid = FIRST_RUN.sid()
            library_script = ROOT / 'tools/deploy/device-library.ps1'
            prepare = FIRST_RUN.powershell(library_script, '-Mode', 'Prepare',
                                           '-ParentDirectory', parent, '-ExpectedSid', sid)
            library_root = Path(prepare['library_root'])
            expected_root = parent / 'MasurcaRegulus'
            self.assertIs(prepare['valid'], True)
            self.assertEqual(prepare['mode'], 'Prepare')
            self.assertEqual(prepare['library_root'], str(expected_root))
            self.assertTrue(library_root.is_dir())
            self.assertIn('\u4e2d\u6587 \u81ea\u9009\u4f4d\u7f6e \U0001f680', prepare['library_root'])

            inspected = FIRST_RUN.powershell(library_script, '-Mode', 'Inspect',
                                             '-ParentDirectory', parent, '-ExpectedSid', sid)
            self.assertIs(inspected['valid'], True)
            self.assertEqual(inspected['library_root'], str(library_root))
            self.assertEqual(inspected['library_id'], prepare['library_id'])

            # first_run.device_certificates() passes the MasurcaRegulus library
            # root itself as DeviceDirectory; device.json and certificates live there.
            preview = FIRST_RUN.powershell(ROOT / 'tools/deploy/device-certificates.ps1',
                                           '-Mode', 'Preview', '-DeviceDirectory', library_root,
                                           '-ExpectedSid', sid)
            self.assertIs(preview['valid'], True)
            self.assertEqual(preview['mode'], 'Preview')
            self.assertEqual(preview['device_directory'], str(library_root))
            self.assertEqual(preview['hosts'], ['prod-api-activity.ys4fun.com', 'open.ys4fun.com'])
            self.assertEqual({item.name for item in library_root.iterdir()}, {'library.json'})
            self.assertFalse((library_root / 'device.json').exists())
            self.assertFalse(list(library_root.glob('certificates-*')))
            self.assert_safe_temp_fixture(directory, 'ag-device-ipc-')


if __name__ == '__main__':
    unittest.main()
