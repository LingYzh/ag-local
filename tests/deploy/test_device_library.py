from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
LIBRARY = ROOT / 'tools/deploy/device-library.ps1'
CERTIFICATES = ROOT / 'tools/deploy/device-certificates.ps1'
PS = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe'


@unittest.skipUnless(os.name == 'nt', 'Windows PowerShell 5.1 required')
class DeviceLibraryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sid = subprocess.check_output([str(PS), '-NoProfile', '-EP', 'Bypass', '-Command',
            '[Security.Principal.WindowsIdentity]::GetCurrent().User.Value'], text=True).strip()
        cls.qa_root = Path(tempfile.mkdtemp(prefix='masurca-device-qa-'))

    def make_parent(self, name):
        parent = self.qa_root / name
        parent.mkdir()
        return parent

    def invoke(self, parent, mode='Prepare', script=LIBRARY):
        env = {key: value for key, value in os.environ.items() if key.casefold() != 'psmodulepath'}
        return subprocess.run([str(PS), '-NoProfile', '-EP', 'Bypass', '-File', str(script),
                               '-Mode', mode, '-ParentDirectory', str(parent), '-ExpectedSid', self.sid],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=30, env=env)

    def test_drive_root_and_drive_relative_path(self):
        root = Path.cwd().anchor
        self.assertRegex(root, r'^[A-Za-z]:\\$')
        for script, function, end in ((LIBRARY, 'Plain', 'PrivateAcl'), (CERTIFICATES, 'PlainDirectory', 'CheckAcl')):
            source = script.read_text(encoding='ascii')
            reject = source[source.index('function Reject'):source.index('function ' + function)]
            definition = source[source.index('function ' + function):source.index('function ' + end)]
            command = ("$ErrorActionPreference='Stop'\n" + reject + definition +
                       "$root='" + root + "'\n" +
                       "$actual=" + function + " $root\n" +
                       "if ($actual -cne $root) { throw 'root-mismatch' }\n" +
                       "try { $null=" + function + " ($root.Substring(0,2)+'relative'); throw 'accepted-relative' } " +
                       "catch { if ($_.Exception.Message -cne 'path-invalid') { throw } }\n" +
                       "[Console]::Write('ok')")
            result = subprocess.run([str(PS), '-NoProfile', '-EP', 'Bypass', '-Command', command],
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, 'ok')

    def test_prepare_then_inspect_has_same_identity(self):
        parent = self.make_parent('normal')
        first = self.invoke(parent); self.assertEqual(first.returncode, 0, first.stderr)
        second = self.invoke(parent, 'Inspect'); self.assertEqual(second.returncode, 0, second.stderr)
        a, b = json.loads(first.stdout), json.loads(second.stdout)
        self.assertTrue(a['valid'] and b['valid'])
        self.assertEqual(a['library_id'], b['library_id'])
        self.assertEqual(a['library_root'], str(parent / 'MasurcaRegulus'))
        self.assertEqual(list(parent.glob('.MasurcaRegulus-setup-*')), [])

    def test_unknown_existing_root_is_never_adopted(self):
        parent = self.make_parent('unknown'); existing = parent / 'MasurcaRegulus'; existing.mkdir()
        sentinel = existing / 'sentinel.txt'; sentinel.write_text('keep', encoding='ascii')
        result = self.invoke(parent)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(sentinel.read_text(encoding='ascii'), 'keep')
        self.assertFalse((existing / 'library.json').exists())

    def test_interrupted_staging_is_preserved_and_prepare_can_retry(self):
        parent = self.make_parent('interrupted')
        source = LIBRARY.read_text(encoding='ascii')
        self.assertEqual(source.count('$checked=ReadMarker $staging $sid'), 1)
        interrupted = self.qa_root / 'interrupted-library.ps1'
        interrupted.write_text(source.replace('$checked=ReadMarker $staging $sid', "Reject 'test-interruption'", 1), encoding='ascii')
        failed = self.invoke(parent, script=interrupted)
        self.assertNotEqual(failed.returncode, 0)
        stages = list(parent.glob('.MasurcaRegulus-setup-*'))
        self.assertEqual(len(stages), 1)
        marker = stages[0] / 'library.json'; original = marker.read_bytes()
        self.assertFalse((parent / 'MasurcaRegulus').exists())
        retried = self.invoke(parent); self.assertEqual(retried.returncode, 0, retried.stderr)
        self.assertEqual(marker.read_bytes(), original)
        self.assertEqual(len(list(parent.glob('.MasurcaRegulus-setup-*'))), 1)
        inspected = self.invoke(parent, 'Inspect'); self.assertEqual(inspected.returncode, 0, inspected.stderr)
        self.assertEqual(json.loads(retried.stdout)['library_id'], json.loads(inspected.stdout)['library_id'])


if __name__ == '__main__':
    unittest.main()
