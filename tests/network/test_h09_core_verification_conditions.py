from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import unittest

from tools.research.current_config_tables import plain, read_constant_return
from v5_server.business import h09_core_verification_conditions as conditions
from v5_server.business import h09_core_verification_data as core

ROOT = Path(__file__).resolve().parents[2]
ASSET_DIR = "qa/h07/core-condition-closure-static-20261118"
QA_DIR = "qa/resume-20261117"
EXPECTED_ZERO_REWARD_IDS = frozenset({
    40309, 40310, 40311,
    40406, 40407, 40408,
    40506, 40507, 40508,
    40606, 40607, 40608,
    40707, 40708, 40709,
    40806, 40807, 40808,
    40906, 40907, 40908,
    41006, 41007, 41008,
    50107, 50108, 50109, 50116, 50117, 50118,
    50206, 50207, 50208, 50215, 50216, 50217,
})


def json_file(relative):
    return json.loads((ROOT / relative).read_text(encoding="utf-8"))


def native_conditions():
    path = ROOT / ASSET_DIR / "ConditionCfg.lua.bytes"
    table = plain(read_constant_return("ConditionCfg", path.read_bytes()))
    return {
        str(row["id"]): row
        for row in table.values()
        if type(row) is dict and type(row.get("id")) is int
    }


class CoreVerificationConditionsTests(unittest.TestCase):
    def test_data_and_rules_hashes_pin_catalog_bundle_asset_and_parser_inputs(self):
        self.assertEqual(
            conditions.DATA_SHA256,
            "dae2f802ed3d4d14cdc30acc24554c5d1138ff4e52a32364bf8e3bb943cb269c",
        )
        self.assertEqual(
            conditions.RULES_SHA256,
            "9dbb57349a109c1e144a6c15b0aa8b43f6e5faa01756f66a93ba5e14296459ee",
        )
        self.assertEqual(
            conditions.CORE_CATALOG_DATA_SHA256,
            "409f2c13bf87412d153df5a7d3fc1a121eb111ec3c9ecac61424f250b574153e",
        )
        pins = conditions.get_source_pins()
        self.assertEqual(pins["bundle"]["sha256"], core.BUNDLE_SHA256)
        self.assertEqual(
            pins["bundle"]["sha256"],
            "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
        )
        self.assertEqual(
            pins["files"][ASSET_DIR + "/ConditionCfg.lua.bytes"],
            "22ab87299cd856bfc7a0fb8e2b447883668ca51a25ba1815f72deb8f103ed580",
        )
        for relative, expected in pins["files"].items():
            with self.subTest(source=relative):
                self.assertEqual(
                    sha256((ROOT / relative).read_bytes()).hexdigest(), expected
                )
        self.assertEqual(
            sha256(Path(pins["bundle"]["path"]).read_bytes()).hexdigest(),
            pins["bundle"]["sha256"],
        )
        self.assertIs(pins["runtime_reads_qa"], False)
        self.assertIs(pins["lua_executed"], False)
        inventory = conditions.get_source_inventory()
        manifest = json_file(inventory["condition_cfg_manifest_path"])
        self.assertEqual(manifest["source_sha256"], pins["bundle"]["sha256"])
        self.assertIs(manifest["lua_executed"], False)
        self.assertIs(manifest["client_started"], False)
        asset = next(row for row in manifest["assets"] if row.get("name") == "ConditionCfg.lua")
        self.assertEqual(asset["sha256"], pins["files"][ASSET_DIR + "/ConditionCfg.lua.bytes"])
        self.assertEqual(
            json_file(QA_DIR + "/core-condition-source-pins-20261118.json"),
            pins,
        )

    def test_all_124_rewards_and_80_badges_have_exact_reference_rows(self):
        summary = conditions.get_summary()
        self.assertEqual(summary["challenge_reward_reference_rows"], 124)
        self.assertEqual(summary["challenge_badge_reference_rows"], 80)
        self.assertEqual(summary["core_condition_reference_rows"], 204)
        self.assertEqual(summary["unique_condition_reference_ids_including_zero"], 105)
        self.assertEqual(summary["defined_core_condition_rows"], 104)

        actual_references = {}
        for task_id in core.CHALLENGE_REWARD_IDS:
            reward = core.get_challenge_reward(task_id)
            condition_id = reward["condition"]
            ref = {"kind": "challenge_reward", "id": task_id, "field": "condition"}
            actual_references.setdefault(condition_id, []).append(ref)
            self.assertIn(ref, conditions.get_condition_references(condition_id))
        for badge_id in core.CHALLENGE_BADGE_IDS:
            badge = core.get_challenge_badge(badge_id)
            condition_id = badge["unlock_condition"]
            ref = {
                "kind": "challenge_badge",
                "id": badge_id,
                "field": "unlock_condition",
            }
            actual_references.setdefault(condition_id, []).append(ref)
            self.assertIn(ref, conditions.get_condition_references(condition_id))

        self.assertEqual(set(actual_references), set(conditions.CONDITION_REFERENCE_IDS))
        for condition_id, refs in actual_references.items():
            expected = sorted(refs, key=lambda row: (row["kind"], row["id"]))
            self.assertEqual(conditions.get_condition_references(condition_id), expected)
            closure = conditions.get_condition_closure(condition_id)
            self.assertEqual(closure["references"], expected)
            if condition_id == 0:
                self.assertIsNone(closure["definition"])
                self.assertIsNone(conditions.get_condition(0))
            else:
                self.assertEqual(conditions.get_condition(condition_id), closure["definition"])

    def test_zero_condition_is_unresolved_and_lists_exact_reward_owners(self):
        refs = conditions.get_condition_references(0)
        self.assertEqual(
            frozenset(row["id"] for row in refs if row["kind"] == "challenge_reward"),
            EXPECTED_ZERO_REWARD_IDS,
        )
        self.assertFalse(any(row["kind"] == "challenge_badge" for row in refs))
        self.assertEqual(len(refs), 36)
        self.assertFalse(conditions.get_condition(0))
        self.assertEqual(
            conditions.get_condition_closure(0),
            {
                "definition": None,
                "references": refs,
                "stage_references": [],
                "affix_pool_references": [],
            },
        )

    def test_all_defined_rows_match_literal_bytes_and_referenced_type_groups(self):
        raw_rows = native_conditions()
        root_literal = json_file(QA_DIR + "/core-condition-literal.json")
        self.assertEqual(len(root_literal), 1379)
        root_closure = json_file(QA_DIR + "/core-condition-reference-closure.json")
        self.assertEqual(set(root_closure), {str(value) for value in conditions.CONDITION_REFERENCE_IDS})
        self.assertEqual(
            conditions.get_summary()["condition_cfg_row_count"], len(raw_rows)
        )
        root_closure = json_file(QA_DIR + "/core-condition-reference-closure.json")
        expected_counts = {11304: 56, 11305: 16, 11306: 16, 11307: 16}
        self.assertEqual(dict(conditions.CONDITION_TYPE_COUNTS), expected_counts)
        self.assertEqual(
            Counter(row["type"] for row in conditions.get_conditions_by_type(11304)),
            {11304: 56},
        )
        for condition_id in conditions.DEFINED_CONDITION_IDS:
            key = str(condition_id)
            self.assertEqual(conditions.get_condition(condition_id), raw_rows[key])
            self.assertEqual(conditions.get_condition(condition_id), root_closure[key])
            self.assertEqual(conditions.get_condition(condition_id), root_literal[key])
        for condition_type, count in expected_counts.items():
            rows = conditions.get_conditions_by_type(condition_type)
            self.assertEqual(len(rows), count)
            self.assertEqual(
                [row["id"] for row in rows],
                sorted(row["id"] for row in rows),
            )

    def test_raw_parameters_and_stage_affix_references_close_to_native_catalog(self):
        expected_examples = {
            1440304: {
                "type": 11304,
                "params": [3092001],
                "progress_show": 0,
                "desc": "通关%s",
            },
            1440308: {
                "type": 11305,
                "params": [3093001, 12000],
                "progress_show": 1,
                "desc": "通关%s，并获得%s积分",
            },
            1440310: {
                "type": 11306,
                "params": [[721510, 721520, 723020], 3093001],
                "progress_show": 0,
                "desc": "选择词缀破甲有利，增伤强化，强化回复通关%s",
            },
            1440705: {
                "type": 11307,
                "params": [3093041, 12000],
                "progress_show": 1,
                "desc": "通过%s且分数总计超过%s",
            },
        }
        for condition_id, expected in expected_examples.items():
            row = conditions.get_condition(condition_id)
            for field, value in expected.items():
                self.assertEqual(row[field], value)

        stage_ids = set()
        pool_ids = set()
        affix_type_ids = set()
        for condition_id in conditions.DEFINED_CONDITION_IDS:
            row = conditions.get_condition(condition_id)
            closure = conditions.get_condition_closure(condition_id)
            params = row["params"]
            if row["type"] == 11304:
                self.assertEqual(len(params), 1)
                stage_id = params[0]
            elif row["type"] in (11305, 11307):
                self.assertEqual(len(params), 2)
                self.assertTrue(all(type(value) is int for value in params))
                stage_id = params[0]
            else:
                self.assertEqual(row["type"], 11306)
                self.assertEqual(len(params), 2)
                self.assertIsInstance(params[0], list)
                self.assertTrue(all(type(value) is int for value in params[0]))
                stage_id = params[1]
                refs = closure["affix_pool_references"]
                self.assertEqual([ref["pool_id"] for ref in refs], params[0])
                for ref in refs:
                    pool_ids.add(ref["pool_id"])
                    affix_type_ids.add(ref["affix_type_id"])
                    pool = core.get_activity_affix_pool(ref["pool_id"])
                    self.assertIsNotNone(pool)
                    self.assertEqual(pool["affix"][0], ref["affix_type_id"])
                    self.assertIsNotNone(core.get_affix_type(ref["affix_type_id"]))
            stage_ids.add(stage_id)
            stage_refs = closure["stage_references"]
            self.assertEqual(len(stage_refs), 1)
            self.assertEqual(stage_refs[0]["stage_id"], stage_id)
            native = core.get_challenge_stage(stage_refs[0]["mode"], stage_id)
            self.assertIsNotNone(native)
            self.assertEqual(
                stage_refs[0]["activity_id"],
                native["native_mode"]["activity_id"],
            )
            self.assertEqual(
                stage_refs[0]["mode_stage_type"],
                native["native_mode"]["stage_type"],
            )
            self.assertEqual(stage_refs[0]["battle_type"], native["native_battle"]["type"])

        self.assertEqual(len(stage_ids), 56)
        self.assertEqual(len(pool_ids), 43)
        self.assertEqual(len(affix_type_ids), 43)
        self.assertEqual(
            conditions.get_summary()["distinct_native_challenge_stages_referenced"], 56
        )

    def test_getters_are_detached_strict_and_unknown_ids_do_not_fallback(self):
        row = conditions.get_condition(1440310)
        row["params"][0].append(999999)
        self.assertEqual(
            conditions.get_condition(1440310)["params"],
            [[721510, 721520, 723020], 3093001],
        )
        refs = conditions.get_condition_references(1440304)
        refs[0]["id"] = -1
        self.assertNotEqual(conditions.get_condition_references(1440304)[0]["id"], -1)
        closure = conditions.get_condition_closure(1440310)
        closure["affix_pool_references"][0]["pool_id"] = 0
        closure["stage_references"][0]["activity_id"] = 0
        fresh = conditions.get_condition_closure(1440310)
        self.assertEqual(fresh["affix_pool_references"][0]["pool_id"], 721510)
        self.assertEqual(fresh["stage_references"][0]["activity_id"], 3539501)
        by_type = conditions.get_conditions_by_type(11306)
        by_type[0]["params"][0].append(999999)
        self.assertNotIn(999999, conditions.get_conditions_by_type(11306)[0]["params"][0])
        summary = conditions.get_summary()
        summary["defined_core_condition_rows"] = 0
        self.assertEqual(conditions.get_summary()["defined_core_condition_rows"], 104)
        pins = conditions.get_source_pins()
        pins["files"].clear()
        self.assertTrue(conditions.get_source_pins()["files"])

        for invalid in (True, False, "1440304", 1440304.0, None):
            with self.subTest(invalid=invalid):
                with self.assertRaises(TypeError):
                    conditions.get_condition(invalid)
                with self.assertRaises(TypeError):
                    conditions.get_condition_references(invalid)
                with self.assertRaises(TypeError):
                    conditions.get_condition_closure(invalid)
                with self.assertRaises(TypeError):
                    conditions.get_conditions_by_type(invalid)
        self.assertIsNone(conditions.get_condition(-1))
        self.assertIsNone(conditions.get_condition(999999999))
        self.assertIsNone(conditions.get_condition_references(999999999))
        self.assertIsNone(conditions.get_condition_closure(999999999))
        self.assertIsNone(conditions.get_conditions_by_type(999999999))


if __name__ == "__main__":
    unittest.main()