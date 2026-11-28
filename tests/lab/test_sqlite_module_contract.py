import unittest

from tools.deploy.import_current_user_instance import CORE_BUSINESS_MODULE_PATHS
from tools.lab.local_service_binding import (BUSINESS_INTEGRATION_AUTHENTICATION_HANDLERS,
                                             CORE_BUSINESS_AUTHENTICATION_HANDLERS, CORE_BUSINESS_MODULE_NAMES,
                                             CORE_AUTHENTICATION_HANDLERS, CORE_SQLITE_MODULE_NAMES,
                                             PRE_BIRTHDAY_MAIL_SQLITE_MODULE_NAMES, PRE_BIRTHDAY_SQLITE_MODULE_NAMES,
                                             PRE_BUSINESS_INTEGRATION_AUTHENTICATION_HANDLERS,
                                             PRE_BUSINESS_INTEGRATION_SQLITE_MODULE_NAMES,
                                             PRE_CULTIVATE_SQLITE_MODULE_NAMES, PRE_DRAW_TASK_SQLITE_MODULE_NAMES, PRE_ORDER_SQLITE_MODULE_NAMES, PRE_ORDINARY_CHAPTER_MODULES,
                                             PRE_VEHICLE_SQLITE_MODULE_NAMES)
from tools.runtime.build_phase_manifest import (H09_RUNTIME_MODULES, CORE_H09_RUNTIME_MODULES,
                                                PRE_ACTUAL_LOGIN_H09_MODULES, PRE_BIRTHDAY_MAIL_H09_MODULES,
                                                PRE_BIRTHDAY_H09_MODULES, PRE_CULTIVATE_H09_MODULES,
                                                _validate_initialization_config)


class SQLiteModuleContractTests(unittest.TestCase):
    def test_installer_and_manifest_cover_the_admitted_core_modules(self):
        self.assertEqual(set(CORE_BUSINESS_MODULE_PATHS), CORE_BUSINESS_MODULE_NAMES)
        self.assertEqual(CORE_H09_RUNTIME_MODULES, {
            name for name in CORE_SQLITE_MODULE_NAMES if name.startswith('v5_server.business.h09_')
        })
        mail = 'v5_server.business.h09_birthday_mail'
        rules = 'v5_server.business.h09_birthday_rules'
        self.assertEqual(CORE_SQLITE_MODULE_NAMES - PRE_ORDER_SQLITE_MODULE_NAMES, {'v5_server.business.h09_local_orders'})
        self.assertEqual(PRE_ORDER_SQLITE_MODULE_NAMES - PRE_DRAW_TASK_SQLITE_MODULE_NAMES, {'v5_server.business.h09_draw_regression_tasks'})
        self.assertEqual(len(PRE_DRAW_TASK_SQLITE_MODULE_NAMES), 409)
        self.assertEqual(len(CORE_SQLITE_MODULE_NAMES), 411)
        self.assertEqual(len(PRE_BUSINESS_INTEGRATION_SQLITE_MODULE_NAMES), 405)
        self.assertEqual(PRE_CULTIVATE_SQLITE_MODULE_NAMES, PRE_BUSINESS_INTEGRATION_SQLITE_MODULE_NAMES)
        self.assertEqual(len(PRE_ORDINARY_CHAPTER_MODULES), 404)
        self.assertEqual(PRE_ORDINARY_CHAPTER_MODULES, PRE_BUSINESS_INTEGRATION_SQLITE_MODULE_NAMES - {'v5_server.business.h08_ordinary_chapters'})
        self.assertEqual(PRE_DRAW_TASK_SQLITE_MODULE_NAMES - PRE_BUSINESS_INTEGRATION_SQLITE_MODULE_NAMES, {
            'v5_server.business.h09_cultivate_data', 'v5_server.business.h09_cultivate_hero',
            'v5_server.business.h09_cultivate_adapter', 'v5_server.business.h09_canteen_manual_receipts',
        })
        self.assertEqual(len(PRE_BUSINESS_INTEGRATION_AUTHENTICATION_HANDLERS), 417)
        self.assertEqual(len(CORE_AUTHENTICATION_HANDLERS[205:418]), 213)
        self.assertEqual(len(CORE_AUTHENTICATION_HANDLERS), 424)
        self.assertEqual(CORE_AUTHENTICATION_HANDLERS[-6:], (64078, 64084, 58116, 58108, 58120, 63006))
        self.assertEqual(CORE_BUSINESS_AUTHENTICATION_HANDLERS[-6:], BUSINESS_INTEGRATION_AUTHENTICATION_HANDLERS)
        self.assertEqual(len(PRE_VEHICLE_SQLITE_MODULE_NAMES), 318)
        self.assertIn(mail, CORE_SQLITE_MODULE_NAMES)
        self.assertEqual(PRE_BIRTHDAY_MAIL_SQLITE_MODULE_NAMES, PRE_VEHICLE_SQLITE_MODULE_NAMES - {mail})
        self.assertIn(rules, PRE_BIRTHDAY_MAIL_SQLITE_MODULE_NAMES)
        self.assertNotIn(mail, PRE_BIRTHDAY_MAIL_SQLITE_MODULE_NAMES)
        self.assertEqual(PRE_BIRTHDAY_SQLITE_MODULE_NAMES,
                         PRE_BIRTHDAY_MAIL_SQLITE_MODULE_NAMES - {rules})
        self.assertEqual(PRE_CULTIVATE_H09_MODULES, PRE_BUSINESS_INTEGRATION_SQLITE_MODULE_NAMES & CORE_H09_RUNTIME_MODULES)
        self.assertEqual(PRE_BIRTHDAY_MAIL_H09_MODULES,
                         {name for name in PRE_BIRTHDAY_MAIL_SQLITE_MODULE_NAMES
                          if name.startswith('v5_server.business.h09_')})
        self.assertEqual(PRE_BIRTHDAY_H09_MODULES,
                         {name for name in PRE_BIRTHDAY_SQLITE_MODULE_NAMES
                          if name.startswith('v5_server.business.h09_')})

    def test_manifest_builder_rejects_partial_or_unknown_h09_sets(self):
        config = {"modules": {}, "listeners": [{"capability": name, "address": "127.0.0.1", "port": 19000 + i}
                  for i, name in enumerate(("sdk", "gateway", "authentication"))],
                  "handlers": {name: [1] for name in ("sdk", "gateway", "authentication")},
                  "artifacts": {name: "fixture" for name in ("schema", "login_plan", "seed", "content_config")}}
        _validate_initialization_config(config)
        config["modules"] = {name: "fixture" for name in H09_RUNTIME_MODULES}
        _validate_initialization_config(config)
        config["modules"] = {name: "fixture" for name in PRE_ACTUAL_LOGIN_H09_MODULES}
        _validate_initialization_config(config)
        config["modules"].pop('v5_server.business.h09_history')
        with self.assertRaisesRegex(ValueError,"h09 module set"):
            _validate_initialization_config(config)
        config["modules"] = {name: "fixture" for name in H09_RUNTIME_MODULES}
        config["modules"]["v5_server.business.h09_unknown"] = "fixture"
        with self.assertRaisesRegex(ValueError,"h09 module set"):
            _validate_initialization_config(config)
        config['modules'] = {name:'fixture' for name in CORE_H09_RUNTIME_MODULES}
        _validate_initialization_config(config)
        config['modules'] = {name: 'fixture' for name in PRE_CULTIVATE_H09_MODULES}
        _validate_initialization_config(config)
        config['modules'].pop('v5_server.business.h09_draw_rules')
        with self.assertRaisesRegex(ValueError,'h09 module set'):
            _validate_initialization_config(config)
        config['modules'] = {name: 'fixture' for name in PRE_BIRTHDAY_MAIL_H09_MODULES}
        _validate_initialization_config(config)
        config['modules'].pop('v5_server.business.h09_profile_expiry')
        with self.assertRaisesRegex(ValueError, 'h09 module set'):
            _validate_initialization_config(config)
        config['modules'] = {name: 'fixture' for name in PRE_BIRTHDAY_H09_MODULES}
        _validate_initialization_config(config)
        config['modules']['v5_server.business.h09_birthday_mail'] = 'fixture'
        with self.assertRaisesRegex(ValueError, 'h09 module set'):
            _validate_initialization_config(config)
