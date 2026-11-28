from __future__ import annotations

import asyncio
import copy
import hashlib
import json
from dataclasses import replace
from pathlib import Path
import sys
import unittest
from unittest.mock import patch, Mock


ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = Path(__file__).resolve().parent
for path in (str(ROOT), str(NETWORK_TESTS)):
    if path not in sys.path:
        sys.path.insert(0, path)

import test_h06_local_login as login_support
import test_h06_local_voice_login as voice_support
from v5_server.business import h05_tls_resources_probe as resources
from v5_server.business import h06_local_login as login
from v5_server.business import h06_local_voice_login as voice
from v5_server.business import h07_local_initialization as initialization
from v5_server.business.h06_session import SCHEMA_SHA256, SessionEvent
from v5_server.network.framing import ClientFrame, ServerFrame, encode_client_frame
from tools.lab import run_sdk_initialization_login as initialization_controller


_REGISTER_TIMESTAMP = 1_700_000_000
_UID_SIGN = "0123456789abcdef" * 2


_GEAR_HANDLERS = (
    13012, 13014, 13016, 13022, 13058, 46012, 46014, 46020, 46034,
    67002, 67004, 67006, 67008, 67010, 13028, 13030, 13032, 13034,
    13044, 13046, 13052, 13060,
)


def _initialization_context():
    package = voice_support._synthetic_package()
    indexes = {
        language: voice_support._synthetic_index(language)
        for language in ("ja", "zh")
    }
    context, mix_identity = voice_support._voice_context(package, indexes)
    context = copy.deepcopy(context)

    session_config = json.loads(context["artifacts"]["local_session_config"])
    identity = login_support._identity(mix_identity, 18185)
    identity.update(
        register_timestamp=_REGISTER_TIMESTAMP,
        uid_sign=_UID_SIGN,
    )
    session_config["mode"] = initialization.MODE
    session_config["identity"] = identity
    session_raw = json.dumps(
        session_config, separators=(",", ":"), allow_nan=False
    ).encode("ascii")
    context["artifacts"]["local_session_config"] = session_raw

    manifest = context["manifest"]
    manifest["format_version"] = 2
    manifest["phase"] = "initialization"
    manifest["entry"] = initialization.ENTRY
    manifest["enabled_phases"] = [
        "sdk",
        "gateway",
        "authentication",
        "initialization",
    ]
    manifest["disabled_phases"] = list(initialization.DISABLED_PHASES)
    manifest["required_roles"] = list(initialization.ARTIFACT_ROLES)
    manifest["handlers"] = dict(manifest["handlers"])
    manifest["handlers"]["sdk"] = list(initialization.HANDLERS)
    manifest["handlers"]["gateway"] = [10038, 10050]
    source_admission = initialization_controller.source_admission
    manifest["handlers"]["authentication"] = list(
        source_admission.CORE_AUTHENTICATION_HANDLERS
    )
    manifest["modules"] = {
        name: {
            "path": str((ROOT / relative_path).resolve()),
            "sha256": hashlib.sha256((ROOT / relative_path).read_bytes()).hexdigest(),
        }
        for name, relative_path in initialization_controller.MODULE_PATHS.items()
    }
    manifest["artifacts"] = dict(manifest["artifacts"])
    manifest["artifacts"]["local_session_config"] = dict(
        manifest["artifacts"]["local_session_config"],
        sha256=hashlib.sha256(session_raw).hexdigest(),
    )

    extra_artifacts = {
        "content_config": b"synthetic-content-config",
        "seed": b"synthetic-initialization-seed",
        "login_plan": b"synthetic-login-plan",
        "settings_store_config": b"synthetic-settings-config",
        "navigation_catalog": b"synthetic-navigation-catalog",
        "progression_catalog": b"synthetic-progression-catalog",
    }
    for role, raw in extra_artifacts.items():
        context["artifacts"][role] = raw
        manifest["artifacts"][role] = {
            "path": f"synthetic-{role}.bytes",
            "sha256": hashlib.sha256(raw).hexdigest(),
        }
    return context, mix_identity, package, indexes


class H07LocalInitializationAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.context, self.mix_identity, self.package, self.indexes = (
            _initialization_context()
        )
        from tempfile import TemporaryDirectory
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        raw = json.dumps({'path': str(Path(temp.name) / 'settings.json')}).encode()
        self.context['artifacts']['settings_store_config'] = raw
        self.context['manifest']['artifacts']['settings_store_config']['sha256'] = hashlib.sha256(raw).hexdigest()
        patcher = patch.object(initialization._sdk_images, 'LocalImageStore')
        self.image_store_factory = patcher.start()
        self.addCleanup(patcher.stop)

    def _pins(self):
        return voice_support._synthetic_pins(self.package, self.indexes)

    def _mix_digest(self):
        return hashlib.sha256(
            self.context["artifacts"]["local_mix_identity"]
        ).hexdigest()

    def test_reward_asset_modules_are_bound_without_expanding_stage_roles(self):
        initialization_controller._validate_module_contract()
        source_admission = initialization_controller.source_admission
        self.assertEqual(len(initialization.ARTIFACT_ROLES), 22)
        self.assertEqual(len(source_admission.CURRENT_MODULE_NAMES), 151)
        self.assertEqual(len(source_admission.PRE_ACTUAL_LOGIN_SQLITE_MODULE_NAMES), 161)
        self.assertEqual(len(source_admission.CURRENT_SQLITE_MODULE_NAMES), 162)
        self.assertEqual(set(initialization_controller.MODULE_PATHS), source_admission.CORE_SQLITE_MODULE_NAMES)
        self.assertEqual(set(self.context["manifest"]["modules"]), source_admission.CORE_SQLITE_MODULE_NAMES)
        self.assertEqual(
            source_admission.CORE_SQLITE_MODULE_NAMES - source_admission.CURRENT_SQLITE_MODULE_NAMES,
            source_admission.CORE_BUSINESS_MODULE_NAMES,
        )
        self.assertEqual(list(initialization_controller.MODULE_PATHS)[137:151], [
            "v5_server.business.h08_hero_choice_rules",
            "v5_server.business.h08_hero_choice",
            "v5_server.business.h08_unclaimed_tips",
            "v5_server.business.h08_dorm_layout",
            "v5_server.business.h08_sdk_images",
            "v5_server.business.h08_idol_pve",
            "v5_server.business.h08_idol_score",
            "v5_server.business.h08_canteen_claim",
            "v5_server.business.h08_canteen_claim_rules",
            "v5_server.business.h08_canteen_dispatch_rules",
            "v5_server.business.h08_normal_guides",
            "v5_server.business.h08_normal_guides_rules",
            "v5_server.business.h08_canteen_business",
            "v5_server.business.h08_canteen_business_rules",
        ])
        ordered_modules = list(initialization_controller.MODULE_PATHS)
        self.assertEqual(
            set(ordered_modules[151:162]),
            source_admission.CURRENT_SQLITE_MODULE_NAMES - source_admission.CURRENT_MODULE_NAMES,
        )
        self.assertEqual(
            set(ordered_modules[162:]),
            source_admission.CORE_SQLITE_MODULE_NAMES - source_admission.CURRENT_SQLITE_MODULE_NAMES,
        )
        self.assertEqual(
            initialization_controller.MODULE_PATHS[
                "v5_server.business.h08_seizure_rewards"
            ],
            "v5_server/business/h08_seizure_rewards.py",
        )
        self.assertEqual(
            initialization_controller.MODULE_PATHS[
                "v5_server.business.h08_seizure_rules"
            ],
            "v5_server/business/h08_seizure_rules.py",
        )
        self.assertEqual(
            initialization_controller.MODULE_PATHS[
                "v5_server.business.h08_expired_materials"
            ],
            "v5_server/business/h08_expired_materials.py",
        )
        self.assertEqual(
            list(initialization_controller.MODULE_PATHS)[92:135],
            ["v5_server.business.h08_daily_shop",
             "v5_server.business.h08_configured_shop_rules",
             "v5_server.business.h08_configured_shop",
             "v5_server.business.h08_item_grant_rules",
             "v5_server.business.h08_item_grants",
             "v5_server.business.h08_polyhedron_redpoint",
             "v5_server.business.h07_hero_star_rules",
             "v5_server.business.h08_hero_trial",
             "v5_server.business.h07_hero_fragment_exchange",
             "v5_server.business.h07_trust_exchange",
             "v5_server.business.h07_weapon_modules",
             "v5_server.business.h07_servant_exchange",
             "v5_server.business.h08_shop_read_marks",
             "v5_server.business.h08_transition",
             "v5_server.business.h08_transition_rules",
             "v5_server.business.h08_dorm_preferences",
             "v5_server.business.h08_item_exchange",
             "v5_server.business.h08_race_collect",
             "v5_server.business.h08_race_collect_rules",
             "v5_server.business.h08_dance_sequences",
             "v5_server.business.h08_rogue_collection",
             "v5_server.business.h08_letter_read_marks",
             "v5_server.business.h08_accumulate_sign",
             "v5_server.business.h08_month_card_tip",
             "v5_server.business.h08_equipment_decompose",
             "v5_server.business.h08_equipment_decompose_rules",
             "v5_server.business.h08_recharge_rewards",
             "v5_server.business.h08_recharge_rewards_rules",
             "v5_server.business.h08_weekly_read_marks",
             "v5_server.business.h08_diamond_exchange",
             "v5_server.business.h08_relation_story_rewards",
             "v5_server.business.h08_relation_story_reward_rules",
             "v5_server.business.h08_loading_preferences",
             "v5_server.business.h08_combo_skill_upgrade",
             "v5_server.business.h08_combo_skill_upgrade_rules",
             "v5_server.business.h08_newbie_level_rewards",
             "v5_server.business.h08_newbie_level_reward_rules",
             "v5_server.business.h08_activity_point_rewards",
             "v5_server.business.h08_activity_point_reward_rules",
             "v5_server.business.h08_skin_story_rewards",
             "v5_server.business.h08_skin_story_reward_rules",
             "v5_server.business.h08_oath_story_reads",
             "v5_server.business.h08_oath_story_read_rules"],
        )
        self.assertEqual(
            initialization_controller.MODULE_PATHS["v5_server.business.h08_item_use"],
            "v5_server/business/h08_item_use.py",
        )
        for module_name in (
            "h08_draw_queries", "h08_achievement_rules", "h08_achievement",
            "h08_weekly_mode_rules", "h08_weekly_modes",
            "h08_daily_shop_rules", "h08_daily_shop",
            "h08_configured_shop_rules", "h08_configured_shop",
            "h08_item_grant_rules", "h08_item_grants",
            "h07_hero_star_rules", "h08_hero_trial",
            "h07_hero_fragment_exchange",
            "h07_trust_exchange",
            "h08_recharge_rewards", "h08_recharge_rewards_rules",
             "h08_weekly_read_marks", "h08_diamond_exchange",
             "h08_skin_story_rewards", "h08_skin_story_reward_rules",
             "h08_relation_story_rewards", "h08_relation_story_reward_rules",
             "h08_loading_preferences", "h08_combo_skill_upgrade",
             "h08_combo_skill_upgrade_rules", "h08_newbie_level_rewards",
             "h08_newbie_level_reward_rules", "h08_activity_point_rewards",
             "h08_activity_point_reward_rules", "h08_oath_story_reads",
             "h08_oath_story_read_rules", "h08_normal_guides", "h08_normal_guides_rules",
             "h08_canteen_business", "h08_canteen_business_rules",
        ):
            with self.subTest(module=module_name):
                self.assertEqual(
                    initialization_controller.MODULE_PATHS[
                        "v5_server.business." + module_name
                    ],
                    "v5_server/business/" + module_name + ".py",
                )
        self.assertEqual(
            initialization_controller.MODULE_PATHS["v5_server.business.h08_mail_catalog"],
            "v5_server/business/h08_mail_catalog.py",
        )
        self.assertEqual(
            initialization_controller.MODULE_PATHS["v5_server.business.h08_hall_interaction"],
            "v5_server/business/h08_hall_interaction.py",
        )
        self.assertEqual(
            initialization_controller.MODULE_PATHS["v5_server.business.h08_story_chat"],
            "v5_server/business/h08_story_chat.py",
        )
        self.assertEqual(
            initialization_controller.MODULE_PATHS["v5_server.business.h08_gm"],
            "v5_server/business/h08_gm.py",
        )
        self.assertEqual(
            initialization_controller.MODULE_PATHS["v5_server.business.h08_profile"],
            "v5_server/business/h08_profile.py",
        )
        self.assertEqual(
            [initialization_controller.MODULE_PATHS[name] for name in (
                "v5_server.business.h08_equip_battle_rules",
                "v5_server.business.h08_equip_battles",
                "v5_server.business.h08_joint_rotation",
            )],
            [
                "v5_server/business/h08_equip_battle_rules.py",
                "v5_server/business/h08_equip_battles.py",
                "v5_server/business/h08_joint_rotation.py",
            ],
        )
        self.assertEqual(
            initialization_controller.AUTHENTICATION_HANDLERS,
            initialization.STAGE_CONTRACT.authentication_handlers,
        )
        self.assertEqual(
            initialization_controller.AUTHENTICATION_HANDLERS,
            initialization_controller.source_admission.CORE_AUTHENTICATION_HANDLERS,
        )
        self.assertEqual(
            initialization_controller.AUTHENTICATION_HANDLERS[98:116],
            (35014, 54030, 54032, 54300, 54034, 17018, 24014, 13054,
             54038, 15024, 19030, 32042, 56002, 44016, 44024, 42004, 42002, 69002),
        )
        self.assertEqual(
            initialization_controller.AUTHENTICATION_HANDLERS[116:123],
            (32012, 32014, 32032, 32034, 32114, 32116, 32120),
        )
        self.assertEqual(
            initialization_controller.AUTHENTICATION_HANDLERS[123:126],
            (32038, 32056, 19034),
        )
        self.assertEqual(
            initialization_controller.AUTHENTICATION_HANDLERS[126:130],
            (91002, 91006, 91014, 91016),
        )
        self.assertEqual(
            initialization_controller.AUTHENTICATION_HANDLERS[130:147],
            (16012, 16018, 53004, 53006, 45202, 45104, 45102, 45112, 20014, 20016, 45204, 45106, 44028, 44030, 18034, 16016, 16020),
        )
        self.assertEqual(
            len(initialization_controller.source_admission.CURRENT_AUTHENTICATION_HANDLERS),
            205,
        )
        self.assertEqual(
            initialization_controller.AUTHENTICATION_HANDLERS[:205],
            initialization_controller.source_admission.CURRENT_AUTHENTICATION_HANDLERS,
        )
        self.assertEqual(initialization_controller.AUTHENTICATION_HANDLERS[194:197],
                         (58018, 58164, 58186))
        self.assertEqual(initialization_controller.AUTHENTICATION_HANDLERS[197:198], (58102,))
        self.assertEqual(initialization_controller.AUTHENTICATION_HANDLERS[198:199], (12012,))
        self.assertEqual(initialization_controller.AUTHENTICATION_HANDLERS[199:205], (58104, 58114, 58106, 58100, 58012, 58138))
        self.assertEqual(
            initialization_controller.AUTHENTICATION_HANDLERS[205:],
            initialization_controller.source_admission.CORE_BUSINESS_AUTHENTICATION_HANDLERS,
        )
        self.assertEqual(initialization_controller.AUTHENTICATION_HANDLERS[186:189],
                         (58002, 58058, 63000))
        self.assertEqual(
            initialization_controller.AUTHENTICATION_HANDLERS[157:186],
            (20020, 15012, 14112, 14114, 15022, 58218, 52022, 58126, 58200,
             88312, 30018, 17028, 17030, 34116, 13024, 34012, 34118, 71116,
             44014, 44032, 15020, 73022, 52016, 52018, 73018, 59004, 60054, 68156, 14510),
        )
        self.assertEqual(
            initialization_controller.AUTHENTICATION_HANDLERS[172:186],
            (34012, 34118, 71116, 44014, 44032, 15020,
             73022, 52016, 52018, 73018, 59004, 60054, 68156, 14510),
        )
        self.assertEqual(initialization_controller.AUTHENTICATION_HANDLERS[152], 73010)
        self.assertEqual(
            initialization_controller.MODULE_PATHS[
                "v5_server.business.h07_archive_texts"
            ],
            "v5_server/business/h07_archive_texts.py",
        )
        self.assertEqual(
            initialization_controller.MODULE_PATHS[
                "v5_server.business.h07_daily_sign_rewards"
            ],
            "v5_server/business/h07_daily_sign_rewards.py",
        )
        self.assertEqual(
            initialization_controller.MODULE_PATHS["v5_server.business.h07_trust_gifts"],
            "v5_server/business/h07_trust_gifts.py",
        )
        self.assertEqual(
            initialization_controller.MODULE_PATHS["v5_server.business.h07_role_transactions"],
            "v5_server/business/h07_role_transactions.py",
        )
        self.assertEqual(
            [
                initialization_controller.MODULE_PATHS[name]
                for name in (
                    "v5_server.business.h07_favor_gifts",
                    "v5_server.business.h07_role_stories",
                    "v5_server.business.h07_role_collections",
                    "v5_server.business.h07_role_archive_rules",
                )
            ],
            [
                "v5_server/business/h07_favor_gifts.py",
                "v5_server/business/h07_role_stories.py",
                "v5_server/business/h07_role_collections.py",
                "v5_server/business/h07_role_archive_rules.py",
            ],
        )
        self.assertEqual(
            initialization_controller.MODULE_PATHS["v5_server.business.h07_task_rewards"],
            "v5_server/business/h07_task_rewards.py",
        )
        self.assertEqual(
            initialization_controller.MODULE_PATHS["v5_server.business.h07_local_resources"],
            "v5_server/business/h07_local_resources.py",
        )
        self.assertEqual(
            initialization_controller.MODULE_PATHS["v5_server.business.h07_station_shop"],
            "v5_server/business/h07_station_shop.py",
        )
        self.assertEqual(
            [initialization_controller.MODULE_PATHS[name] for name in (
                "v5_server.business.h07_character_growth",
                "v5_server.business.h07_character_growth_rules",
                "v5_server.business.h07_passport",
                "v5_server.business.h07_mail_attachments",
            )],
            [
                "v5_server/business/h07_character_growth.py",
                "v5_server/business/h07_character_growth_rules.py",
                "v5_server/business/h07_passport.py",
                "v5_server/business/h07_mail_attachments.py",
            ],
        )
        self.assertEqual(initialization.STAGE_CONTRACT.authentication_handlers[46:59],
                         (30004, 14036, 46018, 14030, 14044, 34030, 34032, 34036,
                          12112, 14014, 46016, 34034, 14120))
        self.assertEqual(
            initialization.STAGE_CONTRACT.authentication_handlers[59:205],
            (*_GEAR_HANDLERS, 50002, 50018, 14026, 14028, 14038, 14040, 50008, 50010, 50012, 13026, 13036, 13038, 13040, 63002, 63010, 43002, 43004, 35014, 54030, 54032, 54300, 54034, 17018, 24014, 13054, 54038, 15024, 19030, 32042, 56002, 44016, 44024, 42004, 42002, 69002, 32012, 32014, 32032, 32034, 32114, 32116, 32120, 32038, 32056, 19034, 91002, 91006, 91014, 91016, 16012, 16018, 53004, 53006, 45202, 45104, 45102, 45112, 20014, 20016, 45204, 45106, 44028, 44030, 18034, 16016, 16020, 14012, 30006, 50014, 13018, 14032, 73010, 14118, 46032, 14116, 46030, 20020, 15012, 14112, 14114, 15022, 58218, 52022, 58126, 58200, 88312, 30018, 17028, 17030, 34116, 13024, 34012, 34118, 71116, 44014, 44032, 15020, 73022, 52016, 52018, 73018, 59004, 60054, 68156, 14510, 58002, 58058, 63000, 58054, 12024, 58010, 58180, 58216, 58018, 58164, 58186, 58102, 12012, 58104, 58114, 58106, 58100, 58012, 58138),
        )
        self.assertEqual(
            initialization.STAGE_CONTRACT.authentication_handlers[205:],
            initialization_controller.source_admission.CORE_BUSINESS_AUTHENTICATION_HANDLERS,
        )
        for name in ('h07_equipment', 'h07_equipment_rules', 'h07_servants',
                     'h07_servants_rules', 'h07_gear_rpc'):
            self.assertEqual(initialization_controller.MODULE_PATHS['v5_server.business.' + name],
                             'v5_server/business/' + name + '.py')
        for name in ('h07_station', 'h07_station_rules', 'h07_equipment_enchant',
                     'h07_equipment_enchant_rules', 'h07_chips', 'h07_chips_rules'):
            self.assertEqual(initialization_controller.MODULE_PATHS['v5_server.business.' + name],
                             'v5_server/business/' + name + '.py')
        self.assertEqual(
            initialization_controller._daily_sign.SIGN_CFG_ASSET_SHA256,
            "1e4ad411d26298dc3fc7820093caae7634e42a2eecfa552df47d93cc11140225",
        )
        self.assertEqual(
            initialization_controller.MODULE_PATHS[
                "v5_server.business.h07_continuous_rewards"
            ],
            "v5_server/business/h07_continuous_rewards.py",
        )
        self.assertEqual(
            initialization_controller._continuous_rewards.SEVEN_DAY_ACTIVITY_ASSET_SHA256,
            "1a19292437045a29390548201bd811f3ad8a0444ea09cd9fe61fbb4b4df0b313",
        )
        self.assertEqual(
            initialization_controller._continuous_rewards.OFFICIAL_REWARD_CAPTURE_SHA256,
            "b7c9aef770d30634352d2fd40ef7f139377b90fdbeca36c48da1ce6cee8ef3da",
        )

    def test_source_contract_rejects_crossed_module_paths_and_handler_sequences(self):
        wrong_path_map = dict(initialization_controller.MODULE_PATHS)
        wrong_path_map["v5_server.business.h08_achievement"] = (
            "v5_server/business/h08_achievement_rules.py"
        )
        with patch.object(initialization_controller, "MODULE_PATHS", wrong_path_map):
            with self.assertRaises(initialization_controller.ControllerError):
                initialization_controller._validate_module_contract()

        wrong_trust_exchange_path = dict(initialization_controller.MODULE_PATHS)
        wrong_trust_exchange_path["v5_server.business.h07_trust_exchange"] = (
            "v5_server/business/h07_hero_fragment_exchange.py"
        )
        with patch.object(
            initialization_controller, "MODULE_PATHS", wrong_trust_exchange_path
        ):
            with self.assertRaises(initialization_controller.ControllerError):
                initialization_controller._validate_module_contract()

        wrong_members = dict(initialization_controller.MODULE_PATHS)
        wrong_members.pop("v5_server.business.h08_daily_shop")
        wrong_members["v5_server.business.h08_replacement"] = (
            "v5_server/business/h08_replacement.py"
        )
        with patch.object(initialization_controller, "MODULE_PATHS", wrong_members):
            with self.assertRaises(initialization_controller.ControllerError):
                initialization_controller._validate_module_contract()

        wrong_trust_exchange_members = dict(initialization_controller.MODULE_PATHS)
        wrong_trust_exchange_members.pop("v5_server.business.h07_trust_exchange")
        wrong_trust_exchange_members["v5_server.business.h07_unreviewed"] = (
            "v5_server/business/h07_unreviewed.py"
        )
        with patch.object(
            initialization_controller, "MODULE_PATHS", wrong_trust_exchange_members
        ):
            with self.assertRaises(initialization_controller.ControllerError):
                initialization_controller._validate_module_contract()

        original_handlers = initialization_controller.AUTHENTICATION_HANDLERS
        for label, replacement in (
            ("reordered", (original_handlers[1], original_handlers[0], *original_handlers[2:])),
            ("duplicate", (*original_handlers[:-1], original_handlers[-2])),
            ("wrong-trust-exchange", (*original_handlers[:-1], 73011)),
            ("missing", original_handlers[:-1]),
        ):
            with self.subTest(handler_case=label), patch.object(
                initialization_controller, "AUTHENTICATION_HANDLERS", replacement
            ):
                with self.assertRaises(initialization_controller.ControllerError):
                    initialization_controller._validate_module_contract()

    def test_prepare_preserves_legacy_settings_plan_compatibility(self):
        fake_plan = Mock()
        fake_plan._continuous_rewards_enabled = False
        mix_digest = self._mix_digest()
        with (
            self._pins(),
            patch.object(
                login._mix_login,
                "_startup_config",
                return_value={
                    "mode": login._mix_login.MODE,
                    "local_mix_identity_sha256": mix_digest,
                },
            ),
            patch.object(
                login._mix_login,
                "prepare_from_binding",
                side_effect=lambda actual, _binding: login_support._fake_prepared(
                    actual, self.mix_identity, mix_digest
                ),
            ),
            patch.object(
                initialization,
                "InitializationPlan",
                return_value=fake_plan,
            ),
        ):
            result = initialization.prepare(self.context)
        self.assertIs(result[4], fake_plan)
        self.image_store_factory.assert_called_once()
        self.assertIs(fake_plan._sdk_images, self.image_store_factory.return_value)
        fake_plan.configure_settings.assert_called_once_with(
            self.context["artifacts"]["settings_store_config"]
        )
        fake_plan.close.assert_not_called()

    def test_startup_login_lease_requires_sqlite_initialization(self):
        context = {
            'manifest': {'format_version': 3},
            'artifacts': {'settings_store_config':
                          b'{"format_version":8,"storage_kind":"sqlite-events-v1"}'},
        }
        self.assertTrue(initialization._sqlite_login_lease_enabled(context))
        context['manifest']['format_version'] = 2
        self.assertFalse(initialization._sqlite_login_lease_enabled(context))
        context['manifest']['format_version'] = 3
        context['artifacts']['settings_store_config'] = b'{"format_version":7}'
        self.assertFalse(initialization._sqlite_login_lease_enabled(context))

    def test_v2_contract_prepares_resources_health_and_plan_from_bound_artifacts(self):
        fake_plan = Mock()
        fake_plan._continuous_rewards_enabled = True
        mix_digest = self._mix_digest()
        with (
            self._pins(),
            patch.object(
                login._mix_login,
                "_startup_config",
                return_value={
                    "mode": login._mix_login.MODE,
                    "local_mix_identity_sha256": mix_digest,
                },
            ),
            patch.object(
                login._mix_login,
                "prepare_from_binding",
                side_effect=lambda actual, _binding: login_support._fake_prepared(
                    actual, self.mix_identity, mix_digest
                ),
            ),
            patch.object(
                initialization,
                "InitializationPlan",
                return_value=fake_plan,
            ) as plan_factory,
        ):
            broker, local, prepared, rows, plan = initialization.prepare(self.context)

        self.assertIsNotNone(broker)
        settings_path = Path(json.loads(self.context["artifacts"]["settings_store_config"])["path"])
        self.assertEqual(prepared.asset_resolver.cache_root,
                         settings_path.with_name(settings_path.name + ".resources-v1"))
        self.assertIs(plan, fake_plan)
        self.assertEqual(len(initialization.ARTIFACT_ROLES), 22)
        fake_plan.configure_progression.assert_called_once_with(
            self.context["artifacts"]["progression_catalog"],
            hashlib.sha256(self.context["artifacts"]["progression_catalog"]).hexdigest(),
        )
        fake_plan.configure_navigation.assert_called_once_with(
            self.context["artifacts"]["navigation_catalog"],
            hashlib.sha256(self.context["artifacts"]["navigation_catalog"]).hexdigest(),
        )
        fake_plan.configure_settings.assert_called_once_with(self.context["artifacts"]["settings_store_config"])
        self.assertEqual(
            [entry[0] for entry in fake_plan.method_calls[:3]],
            ["configure_progression", "configure_navigation", "configure_settings"],
        )
        self.assertEqual(len(initialization.HANDLERS), 24)
        self.assertEqual(initialization.HANDLERS[-3:], initialization._sdk_images.HANDLERS)
        self.assertEqual(initialization.STAGE_CONTRACT.phase, "initialization")
        self.assertEqual(initialization.STAGE_CONTRACT.broker_mode, "authentication")
        self.assertEqual(
            initialization.STAGE_CONTRACT.gateway_handlers,
            (10038, 10050),
        )
        self.assertEqual(
            initialization.STAGE_CONTRACT.authentication_handlers[:205],
            (10042, 10200, 10050, 32108, 12026, 14034, 32132, 19036, 27012, 38014, 38016, 32054, 14042, 14102, 32044, 14046, 32016, 30002, 30008, 30020, 30014, 30022, 14106, 14108, 12002, 14104, 73020, 73016, 11010, 34024, 73012, 73014, 14100, 52004, 52014, 71106, 71108, 71114, 28010, 28014, 28016, 12046, 15016, 17012, 67012, 20012, 30004, 14036, 46018, 14030, 14044, 34030, 34032, 34036, 12112, 14014, 46016, 34034, 14120) + _GEAR_HANDLERS + (50002, 50018, 14026, 14028, 14038, 14040, 50008, 50010, 50012, 13026, 13036, 13038, 13040, 63002, 63010, 43002, 43004, 35014, 54030, 54032, 54300, 54034, 17018, 24014, 13054, 54038, 15024, 19030, 32042, 56002, 44016, 44024, 42004, 42002, 69002, 32012, 32014, 32032, 32034, 32114, 32116, 32120, 32038, 32056, 19034, 91002, 91006, 91014, 91016, 16012, 16018, 53004, 53006, 45202, 45104, 45102, 45112, 20014, 20016, 45204, 45106, 44028, 44030, 18034, 16016, 16020, 14012, 30006, 50014, 13018, 14032, 73010, 14118, 46032, 14116, 46030, 20020, 15012, 14112, 14114, 15022, 58218, 52022, 58126, 58200, 88312, 30018, 17028, 17030, 34116, 13024, 34012, 34118, 71116, 44014, 44032, 15020, 73022, 52016, 52018, 73018, 59004, 60054, 68156, 14510, 58002, 58058, 63000, 58054, 12024, 58010, 58180, 58216, 58018, 58164, 58186, 58102, 12012, 58104, 58114, 58106, 58100, 58012, 58138),
        )
        self.assertEqual(
            initialization.STAGE_CONTRACT.authentication_handlers,
            initialization_controller.source_admission.CORE_AUTHENTICATION_HANDLERS,
        )
        self.assertEqual(local.register_timestamp, _REGISTER_TIMESTAMP)
        self.assertEqual(local.uid_sign, _UID_SIGN)
        self.assertEqual(rows["authentication"]["port"], local.game_port)
        self.assertEqual(prepared.extension.MODE, initialization.MODE)
        plan_factory.assert_called_once_with(
            schema_raw=self.context["artifacts"]["schema"],
            content_raw=self.context["artifacts"]["content_config"],
            seed_raw=self.context["artifacts"]["seed"],
            plan_raw=self.context["artifacts"]["login_plan"],
            session_config_sha256=hashlib.sha256(
                self.context["artifacts"]["local_session_config"]
            ).hexdigest(),
        )

        self.assertEqual(
            set(prepared.fixed_resources),
            {
                resources.RESOURCE_PATH,
                voice.VOICE_PACKAGE_PATH,
                voice.VOICE_HASH_JA_PATH,
                voice.VOICE_HASH_ZH_PATH,
            },
        )
        self.assertEqual(
            prepared.fixed_resources[voice.VOICE_PACKAGE_PATH], self.package
        )
        self.assertEqual(
            prepared.fixed_resources[voice.VOICE_HASH_JA_PATH],
            self.indexes["ja"],
        )
        self.assertEqual(
            prepared.fixed_resources[voice.VOICE_HASH_ZH_PATH],
            self.indexes["zh"],
        )

        response = prepared.extension.health_response(
            self.context["instance_id"], self.context["manifest_sha256"]
        )
        health = json.loads(response.split(b"\r\n\r\n", 1)[1])
        self.assertEqual(len(health), 22)
        self.assertEqual(health["mode"], initialization.MODE)
        self.assertFalse(health["hall_passed"])
        self.assertEqual(health["schema_sha256"], SCHEMA_SHA256)
        self.assertEqual(
            health["voice_package_list_sha256"], hashlib.sha256(self.package).hexdigest()
        )
        self.assertEqual(
            health["voice_hash_ja_sha256"],
            hashlib.sha256(self.indexes["ja"]).hexdigest(),
        )
        self.assertEqual(
            health["voice_hash_zh_sha256"],
            hashlib.sha256(self.indexes["zh"]).hexdigest(),
        )
        for role, name in (
            ("content_config", "content_config_sha256"),
            ("seed", "seed_sha256"),
            ("login_plan", "login_plan_sha256"),
            ("settings_store_config", "settings_store_config_sha256"),
            ("navigation_catalog", "navigation_catalog_sha256"),
            ("progression_catalog", "progression_catalog_sha256"),
        ):
            self.assertEqual(
                health[name],
                hashlib.sha256(self.context["artifacts"][role]).hexdigest(),
            )
        session_config = json.loads(
            self.context["artifacts"]["local_session_config"]
        )
        self.assertEqual(session_config["mode"], initialization.MODE)
        self.assertEqual(
            set(session_config["identity"]),
            set((*login.LOCAL_IDENTITY_FIELDS, "register_timestamp", "uid_sign")),
        )

    def test_v2_phase_enabled_phases_disabled_phases_and_handlers_are_exact(self):
        cases = []
        bad = copy.deepcopy(self.context)
        bad["manifest"]["format_version"] = 1
        cases.append(("format", bad, "h06-phase-format-binding"))

        bad = copy.deepcopy(self.context)
        bad["manifest"]["enabled_phases"] = [
            "sdk",
            "gateway",
            "initialization",
            "authentication",
        ]
        cases.append(("enabled", bad, "h06-enabled-phase-binding"))

        bad = copy.deepcopy(self.context)
        bad["manifest"]["disabled_phases"] = list(login.DISABLED_PHASES)
        cases.append(("disabled", bad, "h06-disabled-phase-binding"))

        bad = copy.deepcopy(self.context)
        bad["manifest"]["handlers"] = dict(bad["manifest"]["handlers"])
        bad["manifest"]["handlers"]["gateway"] = [10038]
        cases.append(("gateway-handler", bad, "h06-handler-binding"))

        bad = copy.deepcopy(self.context)
        bad["manifest"]["handlers"] = dict(bad["manifest"]["handlers"])
        bad["manifest"]["handlers"]["authentication"] = [10042, 10200]
        cases.append(("authentication-handler", bad, "h06-handler-binding"))

        bad = copy.deepcopy(self.context)
        bad["manifest"]["handlers"]["authentication"] = [10042, 10200, 10050]
        cases.append(("missing-background-handler", bad, "h06-handler-binding"))

        bad = copy.deepcopy(self.context)
        bad["manifest"]["handlers"]["authentication"] = [10042, 10200, 10050, 32108]
        cases.append(("missing-bgm-handler", bad, "h06-handler-binding"))

        for command in initialization.STAGE_CONTRACT.authentication_handlers:
            bad = copy.deepcopy(self.context)
            handlers = bad["manifest"]["handlers"]["authentication"]
            handlers.remove(command)
            cases.append(("missing-batch-%d" % command, bad, "h06-handler-binding"))

        bad = copy.deepcopy(self.context)
        bad["manifest"]["handlers"]["authentication"].append(99999)
        cases.append(("unimplemented-handler", bad, "h06-handler-binding"))

        bad = copy.deepcopy(self.context)
        bad["manifest"]["handlers"]["authentication"][-1] = 73011
        cases.append(("wrong-trust-exchange-handler", bad, "h06-handler-binding"))

        bad = copy.deepcopy(self.context)
        bad["manifest"]["handlers"]["authentication"].pop()
        cases.append(("missing-chip-handler", bad, "h06-handler-binding"))

        for name, context, expected in cases:
            with self.subTest(case=name), self.assertRaises(login.ProbeError) as caught:
                login._validated_manifest_binding(
                    context, initialization.STAGE_CONTRACT
                )
            self.assertEqual(caught.exception.code, expected)

    def test_published_and_core_initialization_contracts_are_exact_pairs(self):
        source_admission = initialization_controller.source_admission
        legacy_contract = replace(
            initialization.STAGE_CONTRACT,
            authentication_handlers=source_admission.CURRENT_AUTHENTICATION_HANDLERS,
        )
        legacy_context = copy.deepcopy(self.context)
        legacy_context["manifest"]["handlers"]["authentication"] = list(
            source_admission.CURRENT_AUTHENTICATION_HANDLERS
        )
        for module_names in (
            source_admission.CURRENT_MODULE_NAMES,
            source_admission.PRE_ACTUAL_LOGIN_SQLITE_MODULE_NAMES,
            source_admission.CURRENT_SQLITE_MODULE_NAMES,
        ):
            with self.subTest(module_count=len(module_names)):
                paired_context = copy.deepcopy(legacy_context)
                paired_context["manifest"]["modules"] = {
                    name: spec
                    for name, spec in paired_context["manifest"]["modules"].items()
                    if name in module_names
                }
                self.assertEqual(
                    set(paired_context["manifest"]["modules"]), module_names
                )
                login._validated_manifest_binding(paired_context, legacy_contract)

        login._validated_manifest_binding(self.context, initialization.STAGE_CONTRACT)

        mixed_context = copy.deepcopy(legacy_context)
        with self.assertRaises(login.ProbeError) as caught:
            login._validated_manifest_binding(
                mixed_context, initialization.STAGE_CONTRACT
            )
        self.assertEqual(caught.exception.code, "h06-handler-binding")

        for handlers in source_admission.PRE_CORE_HANDLER_CONTRACTS:
            with self.subTest(handler_count=len(handlers)):
                previous = replace(initialization.STAGE_CONTRACT, authentication_handlers=handlers)
                previous_context = copy.deepcopy(self.context)
                previous_context['manifest']['handlers']['authentication'] = list(handlers)
                login._validated_manifest_binding(previous_context, previous)
                with self.assertRaises(login.ProbeError) as caught:
                    login._validated_manifest_binding(self.context, previous)
                self.assertEqual(caught.exception.code, 'h06-handler-binding')

        partial_contract = replace(
            initialization.STAGE_CONTRACT,
            authentication_handlers=(
                *source_admission.CURRENT_AUTHENTICATION_HANDLERS,
                *source_admission.CORE_BUSINESS_AUTHENTICATION_HANDLERS[:-1],
                88208,
            ),
        )
        with self.assertRaises(login.ProbeError) as caught:
            login._validated_manifest_binding(self.context, partial_contract)
        self.assertEqual(caught.exception.code, "h06-stage-contract-invalid")

    def test_previous_h06_contract_cannot_admit_initialization_roles(self):
        legacy_shaped = copy.deepcopy(self.context)
        manifest = legacy_shaped["manifest"]
        manifest["phase"] = "authentication"
        manifest["entry"] = login.ENTRY
        manifest["disabled_phases"] = list(login.DISABLED_PHASES)
        manifest.pop("format_version")
        manifest.pop("enabled_phases")

        with self.assertRaises(login.ProbeError) as caught:
            login._validated_manifest_binding(legacy_shaped, login.DEFAULT_CONTRACT)
        self.assertEqual(caught.exception.code, "h06-artifact-role-set")
        self.assertEqual(login.DEFAULT_CONTRACT.artifact_roles, login.ARTIFACT_ROLES)
        self.assertTrue(
            set(initialization.ARTIFACT_ROLES) > set(login.DEFAULT_CONTRACT.artifact_roles)
        )

    def test_progression_catalog_role_is_mandatory_and_hash_bound(self):
        cases = []

        bad = copy.deepcopy(self.context)
        bad["artifacts"].pop("progression_catalog")
        cases.append(("missing-data", bad, "h06-artifact-role-set"))

        bad = copy.deepcopy(self.context)
        bad["manifest"]["required_roles"].remove("progression_catalog")
        cases.append(("missing-role", bad, "h06-artifact-role-set"))

        bad = copy.deepcopy(self.context)
        bad["manifest"]["artifacts"].pop("progression_catalog")
        cases.append(("missing-declaration", bad, "h06-artifact-role-set"))

        bad = copy.deepcopy(self.context)
        bad["artifacts"]["progression_catalog"] += b"tamper"
        cases.append(("tampered-data", bad, "h06-artifact-link-invalid"))

        bad = copy.deepcopy(self.context)
        bad["manifest"]["artifacts"]["progression_catalog"]["sha256"] = "0" * 64
        cases.append(("wrong-hash", bad, "h06-artifact-link-invalid"))

        for name, context, expected in cases:
            with self.subTest(case=name), self.assertRaises(login.ProbeError) as caught:
                login._validated_manifest_binding(
                    context, initialization.STAGE_CONTRACT
                )
            self.assertEqual(caught.exception.code, expected)




class H07LocalInitializationTransportTests(unittest.TestCase):
    def _serve_with_io(self, reader_steps, *, write_error=None, drain_error=None):
        events = []

        class Handler:
            state = "initialized"
            events = ()

            def handle(self, frame):
                if write_error is not None or drain_error is not None:
                    return (
                        ServerFrame(
                            command=frame.command + 1,
                            index=0,
                            server_index=0,
                            body=b"response",
                            compress=0,
                        ),
                    )
                return ()

        handler = Handler()

        class Plan:
            def new_connection(self, broker, kind):
                return handler

        class Reader:
            def __init__(self, steps):
                self.steps = iter(steps)

            async def read(self, limit):
                step = next(self.steps)
                if isinstance(step, BaseException):
                    raise step
                return step

        class Writer:
            def write(self, raw):
                if write_error is not None:
                    raise write_error

            async def drain(self):
                if drain_error is not None:
                    raise drain_error

        asyncio.run(
            initialization._serve_tcp_connection(
                Reader(reader_steps),
                Writer(),
                broker=object(),
                initialization_plan=Plan(),
                kind="gateway",
                capability="gateway",
                connection_id=23,
                event=lambda name, **values: events.append(
                    {"event": name, **values}
                ),
            )
        )
        return events

    def _assert_transport_rejection(self, events, code, operation, buffered_bytes):
        rejected = [event for event in events if event["event"] == "connection_rejected"]
        self.assertEqual(len(rejected), 1)
        self.assertEqual(
            {
                key: rejected[0][key]
                for key in (
                    "code",
                    "transport_operation",
                    "state",
                    "buffered_bytes",
                )
            },
            {
                "code": code,
                "transport_operation": operation,
                "state": "initialized",
                "buffered_bytes": buffered_bytes,
            },
        )

    def test_observed_frame_is_redacted_and_all_responses_encode_before_writes(self):
        operations = []
        log_events = []
        request = ClientFrame(
            command=10050,
            marker=8,
            index=5,
            server_index=7,
            body=b"private-session-material",
        )
        responses = (
            ServerFrame(command=10039, index=2, server_index=3, body=b"one", compress=0),
            ServerFrame(command=10043, index=4, server_index=5, body=b"two", compress=0),
        )

        class Handler:
            def __init__(self):
                self._events = []
                self.state = "open"

            @property
            def events(self):
                return tuple(self._events)

            def handle(self, frame):
                operations.append(("handle", frame.command))
                self._events.append(
                    SessionEvent("initialization", frame.command, "request-observed")
                )
                return responses

        handler = Handler()

        class Plan:
            def new_connection(self, broker, kind):
                self.broker = broker
                self.kind = kind
                return handler

        class Reader:
            def __init__(self):
                self.chunks = iter((encode_client_frame(request), b""))

            async def read(self, limit):
                self.asserted_limit = limit
                return next(self.chunks)

        class Writer:
            def write(self, raw):
                operations.append(("write", raw))

            async def drain(self):
                operations.append(("drain", None))

        def event(name, **values):
            operations.append(("event", name))
            log_events.append({"event": name, **values})

        def encode(response):
            operations.append(("encode", response.command))
            return f"encoded-{response.command}".encode("ascii")

        plan = Plan()
        writer = Writer()
        with patch.object(initialization, "encode_server_frame", side_effect=encode):
            asyncio.run(
                initialization._serve_tcp_connection(
                    Reader(),
                    writer,
                    broker=object(),
                    initialization_plan=plan,
                    kind="game",
                    capability="authentication",
                    connection_id=17,
                    event=event,
                )
            )

        observed = next(item for item in log_events if item["event"] == "frame_observed")
        self.assertEqual(
            {key: observed[key] for key in (
                "connection_id",
                "kind",
                "command",
                "marker",
                "index",
                "server_index",
                "body_bytes",
            )},
            {
                "connection_id": 17,
                "kind": "game",
                "command": 10050,
                "marker": 8,
                "index": 5,
                "server_index": 7,
                "body_bytes": len(request.body),
            },
        )
        self.assertNotIn(request.body.decode("ascii"), repr(log_events))
        self.assertLess(
            operations.index(("event", "frame_observed")),
            operations.index(("handle", 10050)),
        )
        first_write = operations.index(("write", b"encoded-10039"))
        self.assertLess(operations.index(("encode", 10039)), first_write)
        self.assertLess(operations.index(("encode", 10043)), first_write)
        self.assertLess(first_write, operations.index(("write", b"encoded-10043")))
        sent = [item for item in log_events if item["event"] == "phase_response_sent"]
        self.assertEqual(
            [
                (item["command"], item["index"], item["server_index"])
                for item in sent
            ],
            [(10039, 2, 3), (10043, 4, 5)],
        )

    def test_read_timeout_with_partial_frame_is_distinguished_and_redacted(self):
        packet = encode_client_frame(
            ClientFrame(command=10050, marker=8, index=0, server_index=0, body=b"")
        )
        events = self._serve_with_io((packet[:2], asyncio.TimeoutError()))
        self._assert_transport_rejection(events, "tcp-read-timeout", "read", 2)
        self.assertNotIn("exception", repr(events).lower())

    def test_malformed_frame_is_distinguished_from_read_timeout(self):
        packet = bytearray(
            encode_client_frame(
                ClientFrame(command=10050, marker=8, index=0, server_index=0, body=b"")
            )
        )
        packet[4] = 9
        events = self._serve_with_io((bytes(packet),))
        self._assert_transport_rejection(events, "tcp-frame-invalid", "decode", 0)

    def test_partial_frame_at_eof_is_distinguished_from_malformed_frame(self):
        events = self._serve_with_io((b"\x01\x00", b""))
        self._assert_transport_rejection(events, "tcp-eof-incomplete", "finish", 2)

    def test_write_drain_timeout_is_distinguished(self):
        packet = encode_client_frame(
            ClientFrame(command=10050, marker=8, index=0, server_index=0, body=b"")
        )
        events = self._serve_with_io((packet,), drain_error=asyncio.TimeoutError())
        self._assert_transport_rejection(events, "tcp-write-timeout", "drain", 0)

    def test_io_errors_report_the_fixed_operation_without_exception_details(self):
        events = self._serve_with_io((OSError("private detail"),))
        self._assert_transport_rejection(events, "tcp-io-error", "read", 0)
        self.assertNotIn("private detail", repr(events))

        packet = encode_client_frame(
            ClientFrame(command=10050, marker=8, index=0, server_index=0, body=b"")
        )
        events = self._serve_with_io((packet,), write_error=OSError("private detail"))
        self._assert_transport_rejection(events, "tcp-io-error", "write", 0)
        self.assertNotIn("private detail", repr(events))

    def test_clean_eof_has_no_rejection_event(self):
        events = self._serve_with_io((b"",))
        self.assertFalse(any(event["event"] == "connection_rejected" for event in events))

    def test_established_game_and_ticketed_gateway_can_wait_at_frame_boundary(self):
        for kind, state in (("game", "authenticated"), ("game", "initialized"),
                            ("gateway", "gateway_issued")):
            with self.subTest(kind=kind, state=state):
                events = []

                class Handler:
                    def __init__(self):
                        self.state = state
                        self.events = ()

                handler = Handler()

                class Plan:
                    def new_connection(self, _broker, _kind):
                        return handler

                class Reader:
                    async def read(self, _limit):
                        return b""

                class Writer:
                    def close(self):
                        pass

                    async def wait_closed(self):
                        pass

                async def run_connection():
                    await initialization._serve_tcp_connection(
                        Reader(), Writer(), object(), Plan(), kind,
                        "authentication" if kind == "game" else "gateway", 41,
                        lambda name, **values: events.append({"event": name, **values}),
                    )

                with patch.object(initialization.asyncio, "wait_for",
                                  side_effect=AssertionError("idle read got a deadline")):
                    asyncio.run(run_connection())
                self.assertFalse(any(item["event"] == "connection_rejected" for item in events))

    def test_unauthenticated_idle_and_established_partial_frames_keep_read_timeout(self):
        packet = encode_client_frame(
            ClientFrame(command=10050, marker=8, index=0, server_index=0, body=b"")
        )

        def serve(kind, state, steps):
            events = []

            class Handler:
                def __init__(self):
                    self.state = state
                    self.events = ()

            handler = Handler()

            class Plan:
                def new_connection(self, _broker, _kind):
                    return handler

            class Reader:
                def __init__(self):
                    self.steps = iter(steps)

                async def read(self, _limit):
                    step = next(self.steps)
                    if isinstance(step, BaseException):
                        raise step
                    return step

            class Writer:
                pass

            asyncio.run(initialization._serve_tcp_connection(
                Reader(), Writer(), object(), Plan(), kind,
                "authentication" if kind == "game" else "gateway", 42,
                lambda name, **values: events.append({"event": name, **values}),
            ))
            return events

        unauthenticated = serve("game", "open", (asyncio.TimeoutError(),))
        rejected = next(item for item in unauthenticated if item["event"] == "connection_rejected")
        self.assertEqual((rejected["code"], rejected["state"], rejected["buffered_bytes"]),
                         ("tcp-read-timeout", "open", 0))

        partial = serve("game", "initialized", (packet[:2], asyncio.TimeoutError()))
        rejected = next(item for item in partial if item["event"] == "connection_rejected")
        self.assertEqual((rejected["code"], rejected["state"], rejected["buffered_bytes"]),
                         ("tcp-read-timeout", "initialized", 2))

    def test_shutdown_cancellation_wakes_an_established_idle_reader(self):
        class Handler:
            state = "initialized"
            events = ()
            closed = False

            def close(self):
                self.closed = True

        handler = Handler()

        class Plan:
            def new_connection(self, _broker, _kind):
                return handler

        class Reader:
            async def read(self, _limit):
                await asyncio.Future()

        class Writer:
            pass

        events = []

        async def exercise():
            class BrokerConfig:
                user_id = 1

            class Broker:
                _config = BrokerConfig()

            class GmControl:
                def __init__(self):
                    self.lock = asyncio.Lock()
                    self.connections = {}

            control = GmControl()
            task = asyncio.create_task(initialization._serve_tcp_connection(
                Reader(), Writer(), Broker(), Plan(), "game", "authentication", 43,
                lambda name, **values: events.append({"event": name, **values}),
                control,
            ))
            await asyncio.sleep(0)
            self.assertIn(handler, control.connections)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            self.assertEqual(control.connections, {})

        asyncio.run(exercise())
        self.assertTrue(handler.closed)
        self.assertFalse(any(item["event"] == "connection_rejected" for item in events))

if __name__ == "__main__":
    unittest.main()
