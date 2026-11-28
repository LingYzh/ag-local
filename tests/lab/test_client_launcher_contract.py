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
        self.assertFalse(names_block.group(1).rstrip().endswith(','))
        self.assertFalse(paths_block.group(1).rstrip().endswith(','))
        names = re.findall(r"'([^']+)'", names_block.group(1))
        paths = re.findall(r"Join-Path \$taskRepo '([^']+)'", paths_block.group(1))
        self.assertEqual(names, list(MODULE_PATHS))
        self.assertEqual([p.replace('\\', '/') for p in paths], list(MODULE_PATHS.values()))
        self.assertEqual(names[-1], 'v5_server.business.h09_local_orders')
        self.assertEqual(len(names), 411)
        self.assertIn('if ($taskModuleCount -notin @(151,161,162,316,317,318,325,333,334,339,356,372,404,405,409,410,411))', source)
        self.assertIn("$taskModuleName -ceq 'v5_server.business.h09_birthday_mail'", source)
        self.assertIn("$taskModuleName -ceq 'v5_server.business.h09_birthday_rules'", source)
        pairs = re.findall(r'\$Manifest\.handlers\.authentication\[(\d+)\] -ne (\d+)', source)
        self.assertEqual([(int(i), int(value)) for i, value in pairs],
                         list(enumerate(local_service_binding.CURRENT_AUTHENTICATION_HANDLERS)))
        legacy_business = re.search(
            r'\$taskExpectedCoreBusinessHandlers = @\((.*?)\n\s*\)', source, re.S)
        current_business = re.search(
            r'\$taskExpectedCoreBusinessHandlers \+= @\((.*?)\)', source, re.S)
        self.assertIsNotNone(legacy_business)
        self.assertIsNotNone(current_business)
        legacy_handlers = tuple(map(int, re.findall(r'\d+', legacy_business.group(1))))
        current_handlers = tuple(map(int, re.findall(r'\d+', current_business.group(1))))
        self.assertEqual(legacy_handlers,
                         local_service_binding.CURRENT_PRE_BUSINESS_INTEGRATION_BUSINESS_HANDLERS)
        self.assertEqual(current_handlers,
                         local_service_binding.BUSINESS_INTEGRATION_AUTHENTICATION_HANDLERS)
        self.assertEqual(local_service_binding.PRE_BUSINESS_INTEGRATION_AUTHENTICATION_HANDLERS,
                         (*local_service_binding.CURRENT_AUTHENTICATION_HANDLERS,
                          *local_service_binding.PRE_BUSINESS_INTEGRATION_BUSINESS_HANDLERS))
        self.assertEqual(len(local_service_binding.PRE_BIG_MONTH_CARD_AUTHENTICATION_HANDLERS), 423)
        self.assertNotIn(34114, local_service_binding.PRE_BIG_MONTH_CARD_AUTHENTICATION_HANDLERS)
        self.assertEqual(local_service_binding.CORE_AUTHENTICATION_HANDLERS,
                         (*local_service_binding.CURRENT_AUTHENTICATION_HANDLERS,
                          *local_service_binding.CURRENT_PRE_BUSINESS_INTEGRATION_BUSINESS_HANDLERS,
                          *current_handlers))


if __name__ == '__main__':
    unittest.main()
