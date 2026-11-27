from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research.current_config_tables import plain, read_constant_return
from v5_server.business import h09_ash_data as ash


CONTRACT_PATH = "qa/upstream-20261109/v5_server/ash_contract.json"
ASSIGNMENT_PATH = "qa/h07/rogue-rewards-config-20261114/AssignmentCfg.lua.bytes"
STANDARD_PATH = "qa/h07/prologue-player-current-assets-20261023/HeroStandardSystemCfg.lua.bytes"
HERO_PATH = "qa/h07/prologue-player-current-assets-20261023/HeroCfg.lua.bytes"
LEVEL_PATH = "qa/h07/current-progression-cfg-20261018-a/GameLevelSetting.lua.bytes"
FIXED_BUNDLE_SHA256 = "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019"

EXPECTED_CONTRACT_SOURCES = {
    "decompiled_v2/x64/game/config/ashshootstagecfg.lua": "c3c70f409dc0724e052c20d2d58ae7fb7eed8c5b9bb92590e18213ccfcbe1cde",
    "decompiled_v2/x64/game/config/battleashshootstagecfg.lua": "46ba0c4d327c06aa1ea2357166c7378752cac2a7a354520979872ec932e4c0f8",
    "decompiled_v2/x64/game/config/ashshootunlockitemcfg.lua": "8e67dbe1a90d58f8987ff1e4c7801af016e81398d9f57ae32f654a8c40d5bf6d",
    "decompiled_v2/x64/game/config/ashshooteffectcfg.lua": "086975ed578c5a7d1084480ee8bf56d1840efd6708ecd4dad5d8bdc015189f44",
    "decompiled_v2/x64/game/config/dropcfg.lua": "58001c2766fbce644d2b7f0674fff8e1524b0bda9d851996666814cc0bd87b15",
    "v5_server/data/activity_content_cfg.json": "2bc2b4e43e2f247912b4eaec092ceacd51097f975c0efc53ab2240d5c935a2cc",
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _canonical_sha256(value: object) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(payload.encode("ascii")).hexdigest()


def _static_table(asset: str, relative_path: str) -> dict:
    return plain(read_constant_return(asset, (ROOT / relative_path).read_bytes()))


def _minimum(codec, name: str, depth: int = 0) -> dict:
    if depth > 32:
        raise AssertionError("test schema unexpectedly recurses")
    result = {}
    for field in codec.messages[name]:
        if field.label != "required":
            continue
        if field.ref is not None:
            result[field.name] = _minimum(codec, field.ref, depth + 1)
        elif field.type == "string":
            result[field.name] = ""
        elif field.type == "bytes":
            result[field.name] = b""
        elif field.type == "bool":
            result[field.name] = False
        elif field.type in {"float", "double"}:
            result[field.name] = 0.0
        else:
            result[field.name] = 0
    return result


class AshDataTests(unittest.TestCase):
    def test_contract_mapping_and_canonical_hashes(self):
        contract_path = ROOT / CONTRACT_PATH
        self.assertEqual(
            _sha256(contract_path),
            "c0b5f9f7fe0b53c4d43dcbc6b03e5c6be8e478c58821f21bca8619dd83a71ccc",
        )
        frozen = json.loads(contract_path.read_text(encoding="utf-8"))
        self.assertEqual(ash.CONTRACT, frozen)
        self.assertEqual(ash.CONTRACT["sources"], EXPECTED_CONTRACT_SOURCES)

        logical_to_real = {
            int(logical_id): row["stage_id"]
            for logical_id, row in ash.CONTRACT["stages"].items()
        }
        expected = {
            404101: 5280301,
            404102: 5280302,
            404103: 5280304,
            404104: 5280306,
            404201: 5280311,
            404202: 5280312,
            404203: 5280313,
            404204: 5280316,
            404301: 5280322,
            404302: 5280324,
            404303: 5280325,
            404304: 5280326,
            404401: 5280327,
        }
        self.assertEqual(logical_to_real, expected)
        self.assertEqual(ash.REAL_TO_LOGICAL, {real: logical for logical, real in expected.items()})
        self.assertEqual(ash.REAL_STAGE_IDS, frozenset(expected.values()))

        stages = list(ash.CONTRACT["stages"].values())
        normal = [row for row in stages if row["type"] == 1]
        extras = [row for row in stages if row["type"] == 2]
        self.assertEqual(len(stages), 13)
        self.assertEqual(len(normal), 12)
        self.assertEqual(sum(row["film"] for row in normal), 100)
        self.assertEqual([(row["stage_id"], row["film"]) for row in extras], [(5280327, 0)])
        self.assertEqual(len(ash.CONTRACT["skills"]), 2)
        self.assertEqual(len(ash.CONTRACT["notices"]), 2)
        self.assertEqual(ash.CONTRACT["scoring"]["kind"], "private_enemy_count_v1")
        self.assertEqual(ash.CONTRACT["scoring"]["points_per_enemy"], 100)
        self.assertEqual(len(ash.CONTRACT["limited_tasks"]), 24)

        data_document = {
            "CONTRACT": ash.CONTRACT,
            "TASKS": ash.TASKS,
            "TRIAL_DATA": ash.TRIAL_DATA,
        }
        self.assertEqual(ash.CONTRACT_SHA256, _canonical_sha256(ash.CONTRACT))
        self.assertEqual(ash.TASKS_SHA256, _canonical_sha256(ash.TASKS))
        self.assertEqual(ash.TRIAL_SHA256, _canonical_sha256(ash.TRIAL_DATA))
        self.assertEqual(ash.DATA_SHA256, _canonical_sha256(data_document))
        self.assertEqual(ash.DATA_SHA, ash.DATA_SHA256)
        self.assertEqual(ash.SOURCE_PINS_SHA256, _canonical_sha256(ash.SOURCE_PINS))

    def test_every_pinned_input_file_matches_and_uses_the_fixed_bundle(self):
        self.assertEqual(
            set(ash.SOURCE_PINS),
            {
                CONTRACT_PATH,
                "qa/upstream-20261109/v5_server/ash_service.py",
                "qa/upstream-20261109/v5_server/docs/repair_20261104_ash_shoot.md",
                "qa/upstream-20261109/v5_server/tools/export_ash_contract.py",
                "qa/upstream-20261109/v5_server/tools/verify_ash_shoot.py",
                ASSIGNMENT_PATH,
                "qa/h07/rogue-rewards-config-20261114/manifest.json",
                STANDARD_PATH,
                HERO_PATH,
                "qa/h07/prologue-player-current-assets-20261023/manifest.json",
                LEVEL_PATH,
                "qa/h07/current-progression-cfg-20261018-a/manifest.json",
                "tools/research/current_config_tables.py",
                "tools/research/current_client_static.py",
                "v5_server/tools/static_protocol/static_vm.py",
            },
        )
        for relative_path, expected_sha in ash.SOURCE_PINS.items():
            with self.subTest(source=relative_path):
                self.assertEqual(_sha256(ROOT / relative_path), expected_sha)

        manifests = (
            "qa/h07/rogue-rewards-config-20261114/manifest.json",
            "qa/h07/prologue-player-current-assets-20261023/manifest.json",
            "qa/h07/current-progression-cfg-20261018-a/manifest.json",
        )
        for relative_path in manifests:
            manifest = json.loads((ROOT / relative_path).read_text(encoding="utf-8"))
            self.assertEqual(manifest["source_sha256"], FIXED_BUNDLE_SHA256)
            self.assertFalse(manifest["lua_executed"])
            self.assertFalse(manifest["client_started"])

        manifest_assets = {
            "qa/h07/rogue-rewards-config-20261114/manifest.json": {
                "AssignmentCfg.lua": ASSIGNMENT_PATH,
            },
            "qa/h07/prologue-player-current-assets-20261023/manifest.json": {
                "HeroStandardSystemCfg.lua": STANDARD_PATH,
                "HeroCfg.lua": HERO_PATH,
            },
            "qa/h07/current-progression-cfg-20261018-a/manifest.json": {
                "GameLevelSetting.lua": LEVEL_PATH,
            },
        }
        for manifest_path, expected_assets in manifest_assets.items():
            manifest = json.loads((ROOT / manifest_path).read_text(encoding="utf-8"))
            assets = {row["name"]: row for row in manifest["assets"]}
            for asset_name, relative_path in expected_assets.items():
                with self.subTest(manifest=manifest_path, asset=asset_name):
                    self.assertEqual(assets[asset_name]["sha256"], ash.SOURCE_PINS[relative_path])
                    self.assertEqual(assets[asset_name]["bytes"], (ROOT / relative_path).stat().st_size)

        # The Alpha-Persei-Cluster APC JSON is not present in this frozen workspace.
        # Keep its historical pin inside CONTRACT, without claiming row-level equality.
        self.assertEqual(
            ash.CONTRACT["sources"]["v5_server/data/activity_content_cfg.json"],
            EXPECTED_CONTRACT_SOURCES["v5_server/data/activity_content_cfg.json"],
        )

    def test_task_rows_are_exact_native_rows_with_family_ownership(self):
        raw = _static_table("AssignmentCfg.lua", ASSIGNMENT_PATH)
        native_rows = {
            row["id"]: row
            for row in raw.values()
            if isinstance(row, dict) and type(row.get("id")) is int
        }
        limited_ids = frozenset(ash.CONTRACT["limited_tasks"])
        resident_ids = {
            task_id
            for task_id, row in native_rows.items()
            if row.get("condition") == 300
            and row.get("additional_parameter") == [79]
            and row.get("activity_id") in (0, ash.CONTRACT["activity_id"])
        }
        self.assertEqual(limited_ids, frozenset(range(40401001, 40401025)))
        self.assertEqual(resident_ids, frozenset({60517, 60518, 60519, 60520}))
        self.assertEqual(ash.RESIDENT_TASK_IDS, resident_ids)
        self.assertEqual(ash.LIMITED_TASK_IDS, limited_ids)

        expected_ids = limited_ids | resident_ids
        self.assertEqual(set(ash.TASKS), expected_ids)
        self.assertEqual(ash.TASKS, {task_id: native_rows[task_id] for task_id in sorted(expected_ids)})
        self.assertEqual(len(ash.get_limited_tasks()), 24)
        self.assertEqual(len(ash.get_resident_tasks()), 4)

        native_condition_rows = {
            task_id: row
            for task_id, row in native_rows.items()
            if row.get("condition") in (380001, 380002)
        }
        self.assertEqual(len(native_condition_rows), 8)
        self.assertEqual(set(native_condition_rows), {40401001, 40401002, 40401003, 40401004, 40401005, 40401006, 40401017, 40401018})
        self.assertTrue(set(native_condition_rows) <= ash.LIMITED_TASK_IDS)
        self.assertTrue(all(row["activity_id"] in ash.CONTRACT["limited_activities"] for row in native_condition_rows.values()))

        meta = {
            task_id: ash.TASKS[task_id]
            for task_id in ash.LIMITED_TASK_IDS
            if ash.TASKS[task_id]["condition"] == 501
        }
        self.assertEqual(set(meta), set(range(40401019, 40401025)))
        expected_children = set(range(40401001, 40401019))
        self.assertTrue(all(set(row["additional_parameter"]) == expected_children for row in meta.values()))
        self.assertTrue(all("progress" not in row and "claimed_ts" not in row for row in ash.TASKS.values()))
        self.assertNotIn(40412002, ash.TASKS)  # condition 300/79, but activity 3600413 is outside this family.

    def test_trial_data_is_the_raw_614201_standard_hero_and_level_closure(self):
        standard_rows = _static_table("HeroStandardSystemCfg.lua", STANDARD_PATH)
        hero_rows = _static_table("HeroCfg.lua", HERO_PATH)
        level_rows = _static_table("GameLevelSetting.lua", LEVEL_PATH)
        standard = standard_rows["614201"]
        hero = hero_rows["6142"]
        level = level_rows["1"]

        self.assertEqual(ash.TRIAL_DATA["standard"], {"614201": standard})
        self.assertEqual(
            ash.TRIAL_DATA["heroes"],
            {"6142": {"avoid": hero["avoid"], "skills": hero["skills"]}},
        )
        self.assertEqual(
            ash.TRIAL_DATA["levels"],
            {
                "1": {
                    "hero_exp": level["hero_lv_exp_sum"],
                    "weapon_exp": level["weapon_lv_exp_sum"],
                }
            },
        )
        self.assertEqual(level["hero_lv_exp_sum"], 0)
        self.assertEqual(level["weapon_lv_exp_sum"], 0)
        self.assertEqual(level["hero_level_exp1"], 10)  # per-level increment, not cumulative exp
        self.assertEqual(standard["equip_list"], {})
        self.assertEqual(standard["equip_pool_list"], {})
        self.assertIs(type(standard["equip_list"]), dict)
        self.assertIs(type(standard["equip_pool_list"]), dict)
        self.assertEqual(ash.TRIAL_DATA["equip_exp_by_level"], {})
        self.assertEqual(ash.TRIAL_DATA["equip_stars"], {})
        self.assertEqual(ash.TRIAL_DATA["pools"], {})

    def test_trial_builder_output_encodes_with_fixed_codec54003_without_account_state(self):
        from v5_server.business import h08_chapter19_map
        from v5_server.network.codec import Codec

        hero = h08_chapter19_map.trial_hero(614201, ash.TRIAL_DATA)
        self.assertEqual(hero["hero_type"], 2)
        self.assertEqual(hero["hero_base_info"]["id"], 614201)
        self.assertEqual(hero["hero_base_info"]["level"], 1)
        self.assertEqual(hero["hero_base_info"]["exp"], 0)
        self.assertEqual(hero["hero_base_info"]["star"], 300)
        self.assertEqual(
            hero["hero_base_info"]["skill"],
            [
                {"skill_id": 6142201, "skill_level": 1},
                {"skill_id": 6142202, "skill_level": 1},
                {"skill_id": 6142203, "skill_level": 1},
            ],
        )
        self.assertEqual(hero["hero_base_info"]["weapon"]["exp"], 0)
        self.assertEqual(hero["hero_base_info"]["servant"], {"id": 0, "stage": 1})
        self.assertEqual(hero["equip_list"], [])
        self.assertEqual(hero["hero_base_info"]["using_astrolabe"], [])

        schema_path = ROOT / "v5_server/artifacts/app307-resource321-static/schema.json"
        schema_bytes = schema_path.read_bytes()
        codec = Codec(schema_bytes, hashlib.sha256(schema_bytes).hexdigest())
        payload = _minimum(codec, "p54_pb.sc_54003")
        battle = payload["player_info"]["player_battle_info"]
        battle.update(channel=1, server=1, level=1, hero_list=[hero])
        self.assertTrue(codec.encode("p54_pb.sc_54003", payload))

    def test_getters_are_strict_and_return_deep_copies(self):
        for bad_id in (True, "404101", 404101.0):
            with self.subTest(getter="get_stage", value=bad_id):
                with self.assertRaises(TypeError):
                    ash.get_stage(bad_id)
        for bad_id in (False, "5280301", 5280301.0):
            with self.subTest(getter="get_stage_by_real_id", value=bad_id):
                with self.assertRaises(TypeError):
                    ash.get_stage_by_real_id(bad_id)
        for bad_id in (True, "60517", 60517.0):
            with self.subTest(getter="get_task", value=bad_id):
                with self.assertRaises(TypeError):
                    ash.get_task(bad_id)

        self.assertIsNone(ash.get_stage(1))
        self.assertIsNone(ash.get_stage_by_real_id(1))
        self.assertIsNone(ash.get_task(1))
        stage = ash.get_stage(404101)
        self.assertEqual(stage, ash.get_stage_by_real_id(5280301))
        stage["film"] = -1
        self.assertEqual(ash.get_stage(404101)["film"], 5)

        task = ash.get_task(60517)
        task["additional_parameter"].append(999)
        task["reward"][0][1] = -1
        self.assertEqual(ash.get_task(60517)["additional_parameter"], [79])
        self.assertEqual(ash.get_task(60517)["reward"], [[41302, 50]])

        contract = ash.get_contract()
        contract["skills"]["404101"] = -1
        self.assertEqual(ash.get_contract()["skills"]["404101"], 5)
        tasks = ash.get_tasks()
        tasks[40401019]["additional_parameter"].clear()
        self.assertEqual(len(ash.get_limited_tasks()[18]["additional_parameter"]), 18)
        trial_data = ash.get_trial_data()
        trial_data["standard"]["614201"]["hero_lv"] = 99
        self.assertEqual(ash.get_trial_data()["standard"]["614201"]["hero_lv"], 1)

    def test_runtime_module_does_not_read_files_or_import_business_state(self):
        module_path = ROOT / "v5_server/business/h09_ash_data.py"
        tree = ast.parse(module_path.read_text(encoding="utf-8"))
        imports = set()
        calls = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.update(alias.name.split(".", 1)[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.add(node.module.split(".", 1)[0])
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name):
                    calls.add(node.func.id)
                elif isinstance(node.func, ast.Attribute):
                    calls.add(node.func.attr)
        self.assertEqual(imports, {"copy", "hashlib", "json"})
        self.assertFalse({"open", "connect", "read_text", "read_bytes", "trial_hero", "now", "time"} & calls)


if __name__ == "__main__":
    unittest.main(verbosity=2)
