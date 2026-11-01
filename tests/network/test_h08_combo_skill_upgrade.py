from __future__ import annotations

from contextlib import nullcontext
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = ROOT / "tests" / "network"
for _path in (ROOT, NETWORK_TESTS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from v5_server.business import h07_formations_rules
from v5_server.business import h07_gear_rpc
from v5_server.business import h08_combo_skill_upgrade as upgrade
from v5_server.business import h08_combo_skill_upgrade_rules as rules
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec


_SCHEMA = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
_PROJECTION = ROOT / "qa" / "h08-contract-exhaustion-20261029" / "projection-initial.json"
_COMBO_ASSETS = ROOT / "qa" / "h08-offline-completion-20261028" / "progression" / "contract-assets"
_UI_ASSETS = ROOT / "qa" / "h08-contract-exhaustion-20261029" / "progression" / "combo-skill-ui"
_SUPPORT_ASSETS = ROOT / "qa" / "h08-evidence-implementation-20261027" / "progression-remaining"
_TABLES = ROOT / "qa" / "h08-loadout-implementation-20261022" / "astrolabe"
_COLD_PROJECTION_SHA256 = rules.COLD_PROJECTION_SHA256


def _cold_values() -> dict:
    snapshot = json.loads(_PROJECTION.read_text(encoding="utf-8"))
    return {14009: snapshot["14009"], 73001: snapshot["73001"]}


def _skill_row(values: dict, skill_id: int) -> dict:
    return next(row for row in values[73001]["info"]["skill_list"]
                if row["id"] == skill_id)


def _hero_row(values: dict, hero_id: int) -> dict:
    return next(row for row in values[14009]["hero_info_list"]
                if row["hero_base_info"]["id"] == hero_id)


def _registered_module():
    current = h07_gear_rpc.modules()
    if upgrade in current:
        return nullcontext()
    return patch.object(h07_gear_rpc, "modules", return_value=(*current, upgrade))


class H08ComboSkillUpgradeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA.read_bytes(), SCHEMA_SHA256)

    def test_frozen_callers_tables_schema_and_complete_cap(self):
        self.assertEqual(SCHEMA_SHA256, rules.SCHEMA_SHA256)
        self.assertEqual(sha256(_PROJECTION.read_bytes()).hexdigest(), _COLD_PROJECTION_SHA256)
        self.assertEqual(h07_formations_rules.COMBO_SKILL_ROLES, rules.COMBO_SKILL_ROLES)
        self.assertEqual(len(rules.KNOWN_SKILL_IDS), 85)
        self.assertEqual(set(rules.HERO_COMBO_SKILL_INFO),
                         {hero_id for roles in rules.COMBO_SKILL_ROLES.values()
                          for hero_id in roles})

        manifests = (
            (_COMBO_ASSETS, "ComboSkillAction.lua", "ComboSkillAction.lua"),
            (_COMBO_ASSETS, "ComboSkillData.lua", "ComboSkillData.lua"),
            (_COMBO_ASSETS, "ComboSkillCfg.lua", "ComboSkillCfg.lua"),
            (_COMBO_ASSETS, "ComboSkillLevelCfg.lua", "ComboSkillLevelCfg.lua"),
            (_COMBO_ASSETS, "ComboSkillTools.lua", "ComboSkillTools.lua"),
            (_UI_ASSETS, "HeroTrammelsView.lua", "HeroTrammelsView.lua"),
            (_UI_ASSETS, "HeroStarSkillCfg.lua", "HeroStarSkillCfg.lua"),
            (_SUPPORT_ASSETS / "assets-01", "HeroTools.lua", "HeroTools.lua"),
            (_SUPPORT_ASSETS / "assets-01", "HeroData.lua", "HeroData.lua"),
            (_SUPPORT_ASSETS / "assets-01", "HeroCfg.lua", "HeroCfg.lua"),
            (_SUPPORT_ASSETS / "assets-01", "GameSetting.lua", "GameSetting.lua"),
            (_SUPPORT_ASSETS / "assets-14", "HeroStarUpTemplateCfg.lua",
             "HeroStarUpTemplateCfg.lua"),
            (_SUPPORT_ASSETS / "assets-14", "HeroStarSkillCfg.lua", "HeroStarSkillCfg.lua"),
        )
        for folder, asset, source_key in manifests:
            self.assertEqual(
                sha256((folder / f"{asset}.bytes").read_bytes()).hexdigest(),
                rules.SOURCE_SHA256[source_key],
            )

        for folder in (_UI_ASSETS, _SUPPORT_ASSETS / "assets-01",
                       _SUPPORT_ASSETS / "assets-14"):
            manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["source_sha256"], rules.SOURCE_BUNDLE_SHA256)
            self.assertFalse(manifest["lua_executed"])
            self.assertFalse(manifest["client_started"])

        hero_tools_trace = json.loads(
            (_SUPPORT_ASSETS / "assets-01" / "HeroTools.lua.traces.json")
            .read_text(encoding="utf-8")
        )
        get_skill_level = next(row for row in hero_tools_trace if row["prototype"] == 54)
        fallback = {row["pc"]: row for row in get_skill_level["instructions"]}
        self.assertEqual(fallback[18]["opcode"], "KSHORT")
        self.assertEqual((fallback[18]["a"], fallback[18]["d"]), (3, 0))
        self.assertEqual(fallback[19]["opcode"], "RET1")
        self.assertEqual(fallback[19]["a"], 3)

        combo_data_trace = json.loads(
            (_COMBO_ASSETS / "ComboSkillData.lua.traces.json")
            .read_text(encoding="utf-8")
        )
        get_combo_level = next(row for row in combo_data_trace if row["prototype"] == 14)
        combo_level = {row["pc"]: row for row in get_combo_level["instructions"]}
        self.assertEqual((combo_level[7]["opcode"], combo_level[7]["number"]), ("KSHORT", 1))
        self.assertEqual((combo_level[8]["opcode"], combo_level[8]["a"]), ("RET1", 3))
        get_progress = next(row for row in combo_data_trace if row["prototype"] == 15)
        progress = {row["pc"]: row for row in get_progress["instructions"]}
        self.assertEqual((progress[15]["opcode"], progress[15]["number"]), ("KSHORT", 0))
        self.assertEqual((progress[16]["opcode"], progress[16]["a"]), ("RET1", 4))

        combo_cfg = json.loads((_COMBO_ASSETS.parent / "contract-tables"
                                / "ComboSkillCfg.lua.json").read_text(encoding="utf-8"))
        roles = {
            int(key): tuple(row["cooperate_role_ids"][str(index)]
                            for index in range(1, len(row["cooperate_role_ids"]) + 1))
            for key, row in combo_cfg.items() if key.isdigit()
        }
        self.assertEqual(roles, dict(rules.COMBO_SKILL_ROLES))

        hero_cfg = json.loads((_TABLES / "hero_cfg.json").read_text(encoding="utf-8"))
        for hero_id, (skill_id, template_id) in rules.HERO_COMBO_SKILL_INFO.items():
            row = hero_cfg[str(hero_id)]
            self.assertEqual(row["skills"]["5"], skill_id)
            self.assertEqual(row["star_up_skill_template"], template_id)

        kind, request_message, response_message, fields, repeated = upgrade.RPC_SPECS[73018]
        self.assertEqual((kind, request_message, response_message), (
            "combo_skill_upgrade", "p73_pb.cs_73018", "p73_pb.sc_73019",
        ))
        self.assertEqual(fields, {"cooperate_unique_skill_id"})
        self.assertEqual(repeated, set())
        request = {"cooperate_unique_skill_id": 58}
        response = {"result": 0}
        self.assertEqual(self.codec.decode(
            request_message, self.codec.encode(request_message, request)), request)
        self.assertEqual(self.codec.decode(
            response_message, self.codec.encode(response_message, response)), response)
        self.assertTrue(upgrade.validate_response(73018, request, response))
        self.assertFalse(upgrade.validate_response(73018, request, {"result": True}))
        self.assertEqual(upgrade.allowed_targets(_cold_values())["combo_skill_upgrade"],
                         set(rules.KNOWN_SKILL_IDS))
        empty_repeated_provider = {73001: {"info": {}}}
        self.assertEqual(upgrade.allowed_targets(empty_repeated_provider)["combo_skill_upgrade"],
                         set(rules.KNOWN_SKILL_IDS))
        self.assertEqual(upgrade.TRANSACTION_KINDS, frozenset({"combo_skill_upgrade"}))
        self.assertTrue(upgrade.NO_TASK_EFFECT)
        self.assertTrue(upgrade.RESULT_ONLY_RESPONSE)
        self.assertTrue(upgrade.USE_PROVIDER_UPDATE_NOTIFICATION)
        self.assertFalse(upgrade.NOTIFY_PROVIDER)
        self.assertFalse(upgrade.NOTIFY_HERO)

    def test_frozen_cold_58_upgrades_twice_with_progress_and_other_rows_unchanged(self):
        values = _cold_values()
        original_values = deepcopy(values)
        own = values[14009]
        original_own = deepcopy(own)
        original_rows = deepcopy(values[73001]["info"]["skill_list"])
        row_before = _skill_row(values, 58)
        self.assertEqual(row_before["level"], 1)
        self.assertEqual({entry["id"]: entry["times"] for entry in row_before["progress_list"]},
                         {2: 1137, 4: 15, 7: 15, 8: 207, 3: 10, 6: 10})
        # The captured owner records have no trust requirement for this gate.
        self.assertEqual(_hero_row(values, 1020)["trust"]["level"], 0)
        self.assertEqual(_hero_row(values, 1156)["trust"]["level"], 0)

        projector = upgrade.Projector(values)
        balances, sources = {2: 1234}, {2: 15009}
        original_wallet_state = (deepcopy(balances), deepcopy(sources))
        for expected_level in (2, 3):
            values_before_call = deepcopy(values)
            transaction = upgrade.make_transaction(
                73018, {"cooperate_unique_skill_id": 58}, 1_800_000_000 + expected_level,
            )
            self.assertEqual(transaction["items"], [])
            trial, candidate_own, costs, refunds = projector.preview(
                transaction, own, values, shared=False,
            )
            self.assertEqual(costs, {})
            self.assertEqual(refunds, {})
            self.assertEqual(candidate_own, own)
            self.assertEqual(trial._provider["info"]["skill_list"], [
                dict(row, level=expected_level) if row["id"] == 58 else row
                for row in original_rows
            ])
            note = upgrade.provider_update_notification(transaction, trial._provider)
            self.assertEqual(note, (
                73003, "p73_pb.sc_73003",
                {"skill": dict(row_before, level=expected_level)},
            ))
            self.assertEqual(projector.apply(
                transaction, own, values, balances, sources,
            ), [])
            self.assertEqual(_skill_row({73001: projector._provider}, 58)["level"], expected_level)
            self.assertEqual(_skill_row({73001: projector._provider}, 58)["progress_list"],
                             row_before["progress_list"])
            self.assertEqual((balances, sources), original_wallet_state)
            self.assertEqual(own, original_own)
            self.assertEqual(values, values_before_call)
            values = {**values, 73001: deepcopy(projector._provider)}

        self.assertEqual(_skill_row({73001: projector._provider}, 45),
                         next(row for row in original_rows if row["id"] == 45))
        self.assertEqual(
            [row for row in projector._provider["info"]["skill_list"] if row["id"] != 58],
            [row for row in original_rows if row["id"] != 58],
        )

        rendered = {73001: deepcopy(original_values[73001])}
        projector.render_into(rendered)
        cold = upgrade.Projector(rendered)
        replayed = {}
        cold.replay_into(replayed)
        self.assertEqual(replayed[73001], projector._provider)
        self.assertEqual(cold._provider, projector._provider)

    def test_star_skill_addition_counts_but_transition_addition_does_not(self):
        values = _cold_values()
        row = _skill_row(values, 45)
        for hero_id, skill_id in ((1076, 1076209), (1061, 1061209)):
            hero = _hero_row(values, hero_id)
            hero["hero_base_info"]["star"] = 503
            skill = next(item for item in hero["hero_base_info"]["skill"]
                         if item["skill_id"] == skill_id)
            skill["skill_level"] = 25
            hero["hero_base_info"]["transition_skill_add_level"] = 100
        projector = upgrade.Projector(values)
        transaction = upgrade.make_transaction(
            73018, {"cooperate_unique_skill_id": 45}, 1_800_000_100,
        )
        projector.apply(transaction, values[14009], values, {}, {2: 15009})
        self.assertEqual(_skill_row({73001: projector._provider}, 45)["level"], 2)

        for hero_id in (1076, 1061):
            hero = _hero_row(values, hero_id)
            hero["hero_base_info"]["star"] = 502
        original = deepcopy(values[73001])
        projector = upgrade.Projector(values)
        with self.assertRaisesRegex(ValueError, "upgrade-condition-unmet"):
            projector.apply(transaction, values[14009], values, {}, {2: 15009})
        self.assertEqual(values[73001], original)
        self.assertEqual(row["level"], 1)

    def test_malformed_provider_progress_owner_and_max_level_are_atomic(self):
        request = {"cooperate_unique_skill_id": 58}
        self.assertIsNone(upgrade.make_transaction(73018, {**request, "extra": 1}, 10))
        self.assertIsNone(upgrade.make_transaction(73018, {"cooperate_unique_skill_id": True}, 10))
        self.assertIsNone(upgrade.make_transaction(73018, {"cooperate_unique_skill_id": 999}, 10))
        self.assertIsNone(upgrade.make_transaction(73018, request, True))

        transaction = upgrade.make_transaction(73018, request, 100)
        values = _cold_values()
        row = _skill_row(values, 58)
        row["progress_list"].append(dict(row["progress_list"][0]))
        self.assertEqual(upgrade.allowed_targets(values)["combo_skill_upgrade"], set())
        with self.assertRaisesRegex(ValueError, "provider-progress-row-invalid"):
            upgrade.Projector(values)

        values = _cold_values()
        _skill_row(values, 58)["progress_list"].append({"id": 999, "times": 10})
        with self.assertRaisesRegex(ValueError, "provider-progress-row-invalid"):
            upgrade.Projector(values)

        values = _cold_values()
        _skill_row(values, 58)["progress_list"].append({"id": 5, "times": 10})
        with self.assertRaisesRegex(ValueError, "provider-progress-row-invalid"):
            upgrade.Projector(values)

        values = _cold_values()
        values[73001]["info"]["skill_list"][0]["progress_list"][0]["times"] = True
        with self.assertRaisesRegex(ValueError, "provider-progress-row-invalid"):
            upgrade.Projector(values)

        values = _cold_values()
        provider = values[73001]
        provider["info"]["skill_list"].append(deepcopy(_skill_row(values, 58)))
        with self.assertRaisesRegex(ValueError, "provider-skill-row-duplicate"):
            upgrade.Projector(values)

        values = _cold_values()
        before = deepcopy(values)
        _hero_row(values, 1020)["unlock"] = 0
        malformed_own = values[14009]
        self.assertEqual(
            {entry["id"]: entry["times"] for entry in _skill_row(values, 58)["progress_list"]}[7],
            15,
        )
        projector = upgrade.Projector(values)
        balances, sources = {2: 55}, {2: 15009}
        wallet_before = deepcopy((balances, sources, projector._provider))
        with self.assertRaisesRegex(ValueError, "required-hero-not-owned"):
            projector.apply(transaction, malformed_own, values, balances, sources)
        self.assertEqual((balances, sources, projector._provider), wallet_before)
        self.assertEqual(values[73001], before[73001])

        transaction_level_two = upgrade.make_transaction(
            73018, request, 101,
        )
        values = _cold_values()
        _skill_row(values, 58)["level"] = 2
        for hero_id in (1020, 1156):
            base = _hero_row(values, hero_id)["hero_base_info"]
            base.pop("skill", None)
            base.pop("star", None)
        projector = upgrade.Projector(values)
        projector.apply(transaction_level_two, values[14009], values, {}, {})
        self.assertEqual(_skill_row({73001: projector._provider}, 58)["level"], 3)

        values = _cold_values()
        _skill_row(values, 58)["level"] = 2
        _hero_row(values, 1020)["unlock"] = 0
        projector = upgrade.Projector(values)
        before = deepcopy(projector._provider)
        with self.assertRaisesRegex(ValueError, "required-hero-not-owned"):
            projector.apply(transaction_level_two, values[14009], values, {}, {})
        self.assertEqual(projector._provider, before)

        values = _cold_values()
        _skill_row(values, 58)["progress_list"] = [
            dict(item, times=3) if item["id"] == 3 else item
            for item in _skill_row(values, 58)["progress_list"]
        ]
        projector = upgrade.Projector(values)
        before = deepcopy((values[73001], projector._provider))
        with self.assertRaisesRegex(ValueError, "upgrade-condition-unmet"):
            projector.apply(transaction, values[14009], values, {}, {})
        self.assertEqual((values[73001], projector._provider), before)

        empty_values = _cold_values()
        empty_values[73001] = {"info": {}}
        projector = upgrade.Projector(empty_values)
        before = deepcopy(projector._provider)
        with self.assertRaisesRegex(ValueError, "upgrade-condition-unmet"):
            projector.apply(transaction, empty_values[14009], empty_values, {}, {})
        self.assertEqual(projector._provider, before)

        values = _cold_values()
        _skill_row(values, 58)["level"] = 3
        self.assertIn(58, upgrade.allowed_targets(values)["combo_skill_upgrade"])
        projector = upgrade.Projector(values)
        before = deepcopy((values[73001], projector._provider))
        with self.assertRaisesRegex(ValueError, "max-level"):
            projector.apply(transaction, values[14009], values, {}, {})
        self.assertEqual((values[73001], projector._provider), before)

        values = _cold_values()
        for hero_id, skill_id in ((1020, 1020209), (1156, 1156209)):
            hero = _hero_row(values, hero_id)
            hero["hero_base_info"]["star"] = 503
            skill = next(item for item in hero["hero_base_info"]["skill"]
                         if item["skill_id"] == skill_id)
            skill["skill_level"] = 0xFFFFFFFF
        projector = upgrade.Projector(values)
        before = deepcopy(projector._provider)
        with self.assertRaisesRegex(ValueError, "hero-total-skill-level-overflow"):
            projector.apply(transaction, values[14009], values, {}, {})
        self.assertEqual(projector._provider, before)

    def test_rpc_warm_update_order_two_levels_max_rejection_and_cold_replay(self):
        from test_h07_gear_rpc import GearAtomicRpcTests

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        support = GearAtomicRpcTests("runTest")
        support.codec = self.codec
        self.addCleanup(support.doCleanups)
        extras = _cold_values()
        path = Path(temporary.name) / "combo-skill-settings.json"

        with _registered_module():
            plan = support._plan(path, extras)
            self.addCleanup(plan._settings_store.close)
            connection = support._connection(plan)
            initial_rows = deepcopy(extras[73001]["info"]["skill_list"])
            initial_target = next(row for row in initial_rows if row["id"] == 58)
            initial_wallet = plan._daily_sign_snapshot(
                plan._now(), plan._settings_store.snapshot(), include_role_transactions=False,
            )[2:4]

            for expected_level in (2, 3):
                response, frames = support._send(
                    connection, 73018, {"cooperate_unique_skill_id": 58},
                )
                self.assertEqual(response, {"result": 0})
                self.assertEqual([frame.command for frame in frames], [73003, 73019])
                update = self.codec.decode("p73_pb.sc_73003", frames[0].body)
                self.assertEqual(update, {
                    "skill": dict(initial_target, level=expected_level),
                })
                self.assertEqual(plan._settings_store.snapshot()["role_transactions"][-1]["kind"],
                                 "combo_skill_upgrade")
                settings = plan._settings_store.snapshot()
                overlays = {}
                now = plan._now()
                day, _days, balances, sources = plan._daily_sign_snapshot(
                    now, settings, include_role_transactions=False,
                )
                plan._role_projection(
                    now, settings, balances, sources,
                    provider_overlays=overlays, provider_commands={73001, 14009},
                )
                self.assertEqual(_skill_row({73001: overlays[73001]}, 58)["level"],
                                 expected_level)
                self.assertEqual(_skill_row({73001: overlays[73001]}, 58)["progress_list"],
                                 initial_target["progress_list"])
                self.assertEqual(
                    [row for row in overlays[73001]["info"]["skill_list"] if row["id"] != 58],
                    [row for row in initial_rows if row["id"] != 58],
                )
                _day, _days, current_balances, current_sources = plan._daily_sign_snapshot(
                    now, settings, include_role_transactions=False,
                )
                self.assertEqual((current_balances, current_sources), initial_wallet)

            before_reject = plan._settings_store.snapshot()
            before_reject_bytes = plan._settings_store._path.read_bytes()
            rejected, reject_frames = support._send(
                connection, 73018, {"cooperate_unique_skill_id": 58},
            )
            self.assertEqual(rejected, {"result": 2})
            self.assertEqual([frame.command for frame in reject_frames], [73019])
            self.assertEqual(plan._settings_store.snapshot(), before_reject)
            self.assertEqual(plan._settings_store._path.read_bytes(), before_reject_bytes)
            plan._settings_store.close()

            reopened = support._plan(path, extras)
            self.addCleanup(reopened._settings_store.close)
            cold_settings = reopened._settings_store.snapshot()
            now = reopened._now()
            _day, _days, balances, sources = reopened._daily_sign_snapshot(
                now, cold_settings, include_role_transactions=False,
            )
            cold_overlays = {}
            reopened._role_projection(
                now, cold_settings, balances, sources,
                provider_overlays=cold_overlays, provider_commands={73001, 14009},
            )
            self.assertEqual(_skill_row({73001: cold_overlays[73001]}, 58)["level"], 3)
            self.assertEqual(
                _skill_row({73001: cold_overlays[73001]}, 58)["progress_list"],
                initial_target["progress_list"],
            )
            connection = support._connection(reopened)
            raw_before = reopened._settings_store._path.read_bytes()
            snapshot_before = reopened._settings_store.snapshot()
            rejected, frames = support._send(
                connection, 73018, {"cooperate_unique_skill_id": 58},
            )
            self.assertEqual(rejected, {"result": 2})
            self.assertEqual([frame.command for frame in frames], [73019])
            self.assertEqual(reopened._settings_store.snapshot(), snapshot_before)
            self.assertEqual(reopened._settings_store._path.read_bytes(), raw_before)


if __name__ == "__main__":
    unittest.main()
