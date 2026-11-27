"""Tests for static modern newbie (version 3 / 59011) catalog and hash pins."""
from __future__ import annotations

import ast
import hashlib
import json
import pathlib
from types import MappingProxyType
import unittest

from tools.research import current_config_tables as cct
from v5_server.business import h08_newbie_level_reward_rules as level_rules
from v5_server.business import h09_newbie_task_data as task_data
from v5_server.business import h09_newbie_v3_data as v3_data

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
DATA_MODULE_PATH = REPO_ROOT / "v5_server" / "business" / "h09_newbie_v3_data.py"

ALLOWED_IMPORTS = {
    "__future__",
    "copy",
    "hashlib",
    "json",
    "types",
    "typing",
    "v5_server.business.h08_newbie_level_reward_rules",
    "v5_server.business.h09_newbie_task_data",
}


def _sha256_file(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class NewbieV3DataTests(unittest.TestCase):
    def test_static_only_imports_and_no_runtime_io(self) -> None:
        source = DATA_MODULE_PATH.read_text("utf-8")
        tree = ast.parse(source, filename=str(DATA_MODULE_PATH))

        imported: set[str] = set()
        called_names: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name)
            elif isinstance(node, ast.ImportFrom):
                if node.module == "v5_server.business":
                    for alias in node.names:
                        imported.add(f"v5_server.business.{alias.name}")
                elif node.module:
                    imported.add(node.module)
            elif isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Name):
                    called_names.add(func.id)
                elif isinstance(func, ast.Attribute):
                    called_names.add(func.attr)

        self.assertTrue(
            imported <= ALLOWED_IMPORTS,
            f"unexpected imports in data module: {sorted(imported - ALLOWED_IMPORTS)}",
        )
        forbidden_calls = {
            "open",
            "read_bytes",
            "read_text",
            "Path",
            "eval",
            "exec",
            "__import__",
            "connect",
            "time",
            "sleep",
        }
        self.assertTrue(
            called_names.isdisjoint(forbidden_calls),
            f"forbidden runtime call names: {sorted(called_names & forbidden_calls)}",
        )

    def test_source_pins_manifests_raw_trace_schema_and_apc_hashes(self) -> None:
        self.assertEqual(v3_data.SOURCE_BUNDLE_SHA256, task_data.SOURCE_BUNDLE_SHA256)
        self.assertEqual(v3_data.SOURCE_BUNDLE_SHA256, level_rules.BUNDLE_SHA256)
        self.assertEqual(
            v3_data.SOURCE_BUNDLE_SHA256,
            "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
        )
        self.assertEqual(v3_data.UPSTREAM_TASK_DATA_SHA256, task_data.DATA_SHA256)
        self.assertEqual(v3_data.UPSTREAM_LEVEL_RULES_SHA256, level_rules.RULES_SHA256)
        self.assertEqual(v3_data.SCHEMA_SHA256, level_rules.SCHEMA_SHA256)

        schema_path = REPO_ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
        self.assertEqual(_sha256_file(schema_path), v3_data.SCHEMA_SHA256)
        schema = json.loads(schema_path.read_text("utf-8"))
        p59 = {m["name"]: m["fields"] for m in schema["messages"] if m["name"].startswith("p59_pb.")}
        for name in (
            "p59_pb.sc_59011",
            "p59_pb.newbie_sign_net_rec",
            "p59_pb.newbie_level_reward_net_rec",
            "p59_pb.sc_59013",
            "p59_pb.sc_59005",
            "p59_pb.sc_59015",
            "p59_pb.cs_59012",
            "p59_pb.cs_59004",
            "p59_pb.cs_59014",
        ):
            self.assertIn(name, p59)

        seen_assets: set[str] = set()
        for pin in v3_data.SOURCE_PINS:
            seen_assets.add(pin["asset_name"])
            manifest_path = REPO_ROOT / pin["manifest_path"]
            raw_path = REPO_ROOT / pin["raw_path"]
            trace_path = REPO_ROOT / pin["trace_path"]

            self.assertFalse(pin["manifest_lua_executed"])
            self.assertFalse(pin["manifest_client_started"])
            self.assertEqual(pin["manifest_source_sha256"], v3_data.SOURCE_BUNDLE_SHA256)
            self.assertEqual(_sha256_file(manifest_path), pin["manifest_sha256"])
            self.assertEqual(_sha256_file(raw_path), pin["raw_sha256"])
            self.assertEqual(_sha256_file(trace_path), pin["trace_sha256"])

            manifest = json.loads(manifest_path.read_text("utf-8"))
            self.assertFalse(manifest["lua_executed"])
            self.assertFalse(manifest["client_started"])
            self.assertEqual(manifest["source_sha256"], v3_data.SOURCE_BUNDLE_SHA256)
            matched = [a for a in manifest["assets"] if a["name"] == pin["asset_name"]]
            self.assertEqual(len(matched), 1)
            self.assertEqual(matched[0]["sha256"], pin["raw_sha256"])
            self.assertEqual(matched[0]["trace_sha256"], pin["trace_sha256"])

        self.assertTrue({"SignCfg.lua", "GameSetting.lua", "NoobVersionCfg.lua", "AssignmentCfg.lua"} <= seen_assets)

        for rel_path, expected_sha in v3_data.FROZEN_APC_PINS.items():
            target = REPO_ROOT / rel_path
            self.assertTrue(target.is_file(), rel_path)
            self.assertEqual(_sha256_file(target), expected_sha)

    def test_static_sign_cfg_and_game_setting_parity(self) -> None:
        sign_raw = (
            REPO_ROOT / "qa" / "h07" / "current-daily-sign-20261018-root" / "SignCfg.lua.bytes"
        ).read_bytes()
        sign_tbl = cct.plain(cct.read_constant_return("SignCfg.lua", sign_raw))

        noob_raw = (
            REPO_ROOT / "qa" / "h07" / "current-assets-20261017-m" / "NoobVersionCfg.lua.bytes"
        ).read_bytes()
        noob_tbl = cct.plain(cct.read_constant_return("NoobVersionCfg.lua", noob_raw))
        v3_cfg = noob_tbl["3"]
        self.assertEqual(v3_cfg["id"], 3)
        self.assertEqual(v3_cfg["noob_sign"], [2001, 2002, 2003, 2004, 2005, 2006, 2007, 2008, 2009, 2010, 2011, 2012, 2013, 2015])
        self.assertEqual(len(v3_data.SIGN_SLOTS), 14)
        self.assertEqual(v3_data.SIGN_COUNT, 14)
        self.assertEqual(v3_data.SIGN_SLOT_NUMBERS, tuple(range(1, 15)))
        self.assertEqual(list(v3_data.SIGN_CONFIG_IDS), v3_cfg["noob_sign"])
        self.assertNotIn(2014, v3_data.SIGN_CONFIG_IDS)
        self.assertEqual(sign_tbl["2014"]["day"], 14)
        self.assertEqual(sign_tbl["2014"]["reward"], [1038, 1])

        for slot_idx, row in enumerate(v3_data.SIGN_SLOTS, 1):
            self.assertEqual(row["slot"], slot_idx)
            raw_row = sign_tbl[str(row["id"])]
            self.assertEqual(row["day"], raw_row["day"])
            self.assertEqual(row["month"], raw_row["month"])
            self.assertEqual(row["show_reward"], raw_row["show_reward"])
            self.assertEqual(list(row["reward"]), raw_row["reward"])
        # Preserve original unrenumbered id=2015 / day=15 at slot 14.
        slot14 = v3_data.get_sign_slot(14)
        assert slot14 is not None
        self.assertEqual((slot14["slot"], slot14["id"], slot14["day"], slot14["reward"]), (14, 2015, 15, [19, 10]))

        gs_raw = (
            REPO_ROOT / "qa" / "h07" / "osiris-catalog-static-20261114" / "GameSetting.lua.bytes"
        ).read_bytes()
        gs_tbl = cct.plain(cct.read_constant_return("GameSetting.lua", gs_raw))
        self.assertEqual(gs_tbl["newbie_unlock_level_id"]["value"], [1030007])
        self.assertEqual(v3_data.UNLOCK_STAGE_ID, 1030007)
        self.assertEqual(gs_tbl["newbie_time_limit"]["value"], [60])
        self.assertEqual(v3_data.NATIVE_WINDOW_DAYS, 60)

        gs_levels = gs_tbl["levelup_reward"]["value"]
        self.assertEqual(len(gs_levels), 5)
        self.assertEqual(v3_data.LEVEL_TIERS, (20, 30, 40, 50, 60))
        for lvl, reward in gs_levels:
            self.assertEqual(list(v3_data.LEVEL_REWARDS[lvl]), reward)
            self.assertEqual(v3_data.get_level_reward(lvl), [{"id": reward[0], "num": reward[1]}])
        self.assertEqual(v3_data.get_level_reward(60), [{"id": 2540999, "num": 1}])

    def test_task_sets_and_progress_tiers_parity(self) -> None:
        assign_raw = (
            REPO_ROOT / "qa" / "h07" / "rogue-rewards-config-20261114" / "AssignmentCfg.lua.bytes"
        ).read_bytes()
        assign_tbl = cct.plain(cct.read_constant_return("AssignmentCfg.lua", assign_raw))
        assign2_raw = (
            REPO_ROOT / "qa" / "h07" / "current-assets-20261017-e" / "AssignmentCfg2.lua.bytes"
        ).read_bytes()
        assign2_tbl = cct.plain(cct.read_constant_return("AssignmentCfg2.lua", assign2_raw))

        by_type: dict[int, set[int]] = {603: set(), 604: set(), 605: set(), 606: set(), 10: set()}
        for tbl in (assign_tbl, assign2_tbl):
            for key, row in tbl.items():
                if key.isdigit() and isinstance(row, dict):
                    t = row.get("type")
                    if t in by_type:
                        by_type[t].add(row["id"])

        self.assertEqual(len(by_type[603]), 91)
        self.assertEqual(len(by_type[604]), 67)
        self.assertEqual(len(by_type[605]), 76)
        self.assertEqual(len(by_type[606]), 81)
        self.assertEqual(len(by_type[10]), 15)

        self.assertEqual(set(v3_data.MAIN_TASK_IDS), by_type[603])
        self.assertEqual(len(v3_data.MAIN_TASK_IDS), 91)
        self.assertEqual(set(v3_data.ADVANCED_TASK_IDS), by_type[604] | by_type[605] | by_type[606])
        self.assertEqual(len(v3_data.ADVANCED_TASK_IDS), 224)
        self.assertEqual(len(v3_data.CURRICULUM_TASK_IDS), 315)
        self.assertEqual(set(v3_data.CURRICULUM_TASK_IDS), by_type[603] | by_type[604] | by_type[605] | by_type[606])
        self.assertEqual(set(v3_data.OFFER_TASK_IDS), by_type[10])
        self.assertEqual(len(v3_data.OFFER_TASK_IDS), 15)
        self.assertTrue(v3_data.MAIN_TASK_ID_SET.isdisjoint(v3_data.ADVANCED_TASK_ID_SET))
        self.assertTrue(v3_data.CURRICULUM_TASK_ID_SET.isdisjoint(v3_data.OFFER_TASK_ID_SET))

        v3_raw = v3_data.get_version_3()
        expected_progress = v3_raw["noob_task_progress_reward"]
        self.assertEqual(len(v3_data.PROGRESS_TIERS), 7)
        self.assertEqual(v3_data.PROGRESS_TIER_IDS, (1, 2, 3, 4, 5, 6, 7))
        for tier_id, pair in enumerate(expected_progress, 1):
            threshold, reward = pair
            row = v3_data.get_progress_tier(tier_id)
            assert row is not None
            self.assertEqual(row["tier_id"], tier_id)
            self.assertEqual(row["threshold"], threshold)
            self.assertEqual(row["reward"], reward)
            self.assertEqual(row["rewards"], [{"id": reward[0], "num": reward[1]}])
            self.assertEqual(v3_data.get_progress_reward(tier_id), [{"id": reward[0], "num": reward[1]}])

    def test_frozen_apc_parity_and_local_deadline_policy(self) -> None:
        save_gen_path = REPO_ROOT / "qa" / "upstream-20261109" / "v5_server" / "save_generator.py"
        save_gen_tree = ast.parse(save_gen_path.read_text("utf-8"))
        end_ts_values = []
        for node in save_gen_tree.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "NOOB_END_TS":
                        end_ts_values.append(ast.literal_eval(node.value))
        self.assertEqual(end_ts_values, [2461420799])
        self.assertEqual(v3_data.NOOB_END_TS, 2461420799)
        self.assertEqual(v3_data.LOCAL_COMPLETION_POLICY, "frozen_apc_noob_end_ts_v1")

        service_src = (
            REPO_ROOT / "qa" / "upstream-20261109" / "v5_server" / "new_player_service.py"
        ).read_text("utf-8")
        self.assertIn("noob_task_progress_reward", service_src)
        self.assertIn("points = set(range(1, len(cfg['noob']['noob_task_progress_reward']) + 1))", service_src)
        self.assertIn("elif command == 59014:", service_src)

        apc_cfg = json.loads(
            (REPO_ROOT / "qa" / "upstream-20261109" / "v5_server" / "new_player_cfg.json").read_text("utf-8")
        )
        self.assertEqual(apc_cfg["noob_version"], 3)
        self.assertEqual(apc_cfg["noob"], v3_data.get_version_3())
        self.assertEqual(apc_cfg["settings"]["newbie_unlock_level_id"], [v3_data.UNLOCK_STAGE_ID])
        self.assertEqual(apc_cfg["settings"]["newbie_time_limit"], [v3_data.NATIVE_WINDOW_DAYS])
        for row in v3_data.SIGN_SLOTS:
            self.assertEqual(apc_cfg["sign_rewards"][str(row["id"])], list(row["reward"]))

        apc_tasks = apc_cfg["tasks"]
        for task_type, expected in (
            (603, v3_data.MAIN_TASK_ID_SET),
            (604, set(task_data.TYPE_TASK_IDS[604])),
            (605, set(task_data.TYPE_TASK_IDS[605])),
            (606, set(task_data.TYPE_TASK_IDS[606])),
            (10, v3_data.OFFER_TASK_ID_SET),
        ):
            actual = {int(tid) for tid, row in apc_tasks.items() if row["type"] == task_type}
            self.assertEqual(actual, expected)

    def test_data_sha256_getters_detached_and_strict_types(self) -> None:
        canonical = json.dumps(
            v3_data._plain_json(v3_data.DATA_DOCUMENT),
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("ascii")
        self.assertEqual(hashlib.sha256(canonical).hexdigest(), v3_data.DATA_SHA256)
        self.assertRegex(v3_data.DATA_SHA256, r"^[0-9a-f]{64}$")

        self.assertIsInstance(v3_data.LEVEL_REWARDS, MappingProxyType)
        self.assertIsInstance(v3_data.FROZEN_APC_PINS, MappingProxyType)
        self.assertIsInstance(v3_data.DATA_DOCUMENT, MappingProxyType)
        self.assertIsInstance(v3_data.DATA_DOCUMENT["policy_notes"], MappingProxyType)
        self.assertIsInstance(v3_data.DATA_DOCUMENT["main_task_ids"], tuple)
        with self.assertRaises(TypeError):
            v3_data.DATA_DOCUMENT["newbie_version"] = 99  # type: ignore[index]
        with self.assertRaises(TypeError):
            v3_data.DATA_DOCUMENT["policy_notes"]["completion_window_differs_from_native_60d"] = "changed"  # type: ignore[index]
        with self.assertRaises(AttributeError):
            v3_data.DATA_DOCUMENT["main_task_ids"].append(9999999)  # type: ignore[attr-defined]
        self.assertEqual(hashlib.sha256(canonical).hexdigest(), v3_data.DATA_SHA256)

        r1 = v3_data.get_sign_reward(1)
        r1[0]["num"] = 99999
        self.assertEqual(v3_data.get_sign_reward(1), [{"id": 1037, "num": 1}])

        slot1 = v3_data.get_sign_slot(1)
        assert slot1 is not None
        slot1["reward"][0] = 99999
        self.assertEqual(v3_data.get_sign_slot(1)["reward"], [1037, 1])

        l60 = v3_data.get_level_reward(60)
        assert l60 is not None
        l60[0]["id"] = 1
        self.assertEqual(v3_data.get_level_reward(60), [{"id": 2540999, "num": 1}])

        p1 = v3_data.get_progress_tier(1)
        assert p1 is not None
        p1["rewards"][0]["num"] = 123
        self.assertEqual(v3_data.get_progress_reward(1), [{"id": 11039, "num": 18}])

        contract = v3_data.get_catalog_contract()
        self.assertEqual(contract["data_sha256"], v3_data.DATA_SHA256)
        contract["curriculum_task_ids"].append(9999999)
        self.assertEqual(len(v3_data.get_catalog_contract()["curriculum_task_ids"]), 315)

        for bad_slot in (True, False, 0, 15, 2001, 1.0, "1", None):
            with self.assertRaises(ValueError):
                v3_data.get_sign_slot(bad_slot)  # type: ignore[arg-type]
            with self.assertRaises(ValueError):
                v3_data.get_sign_reward(bad_slot)  # type: ignore[arg-type]

        for bad_level in (True, False, 19, 25, 61, 20.0, "20", None):
            with self.assertRaises(ValueError):
                v3_data.get_level_reward(bad_level)  # type: ignore[arg-type]

        for bad_tier in (True, False, 0, 8, 1.0, "1", None):
            with self.assertRaises(ValueError):
                v3_data.get_progress_tier(bad_tier)  # type: ignore[arg-type]
            with self.assertRaises(ValueError):
                v3_data.get_progress_reward(bad_tier)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
