from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.lab import local_service_binding
from tools.lab.run_sdk_initialization_login import MODULE_PATHS


class LauncherContractTest(unittest.TestCase):
    def test_launcher_static_contract_matches_python(self):
        source = (ROOT / 'tools/lab/start-client-initialization-login.ps1').read_text(encoding='ascii')
        names_block = re.search(r'\$taskModuleNames = @\((.*?)\n    \)', source, re.S)
        paths_block = re.search(r'\$taskModulePaths = @\((.*?)\n    \)', source, re.S)
        self.assertIsNotNone(names_block)
        self.assertIsNotNone(paths_block)
        names = re.findall(r"'([^']+)'", names_block.group(1))
        paths = re.findall(r"Join-Path \$taskRepo '([^']+)'", paths_block.group(1))
        self.assertEqual(names, list(MODULE_PATHS))
        self.assertEqual([p.replace('\\', '/') for p in paths], list(MODULE_PATHS.values()))
        pairs = re.findall(r'\$Manifest\.handlers\.authentication\[(\d+)\] -ne (\d+)', source)
        self.assertEqual([(int(i), int(value)) for i, value in pairs],
                         list(enumerate(local_service_binding.CURRENT_AUTHENTICATION_HANDLERS)))


if __name__ == '__main__':
    unittest.main()
