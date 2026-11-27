from __future__ import annotations

import ast
from collections import Counter
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h09_osiris_data as osiris

HELPER_PATH = ROOT / "qa/resume-20261114/skuld-catalog.generate.py"
HELPER_SPEC = importlib.util.spec_from_file_location("skuld_catalog_generation_helpers", HELPER_PATH)
HELPERS = importlib.util.module_from_spec(HELPER_SPEC)
sys.modules[HELPER_SPEC.name] = HELPERS
HELPER_SPEC.loader.exec_module(HELPERS)

CONTRACT_PATH = "qa/upstream-20261109/v5_server/osiris_contract.json"
STATIC_DIR = "qa/h07/skuld-catalog-static-20261114"
TRIAL_DIR = "qa/h07/skuld-catalog-trial-static-20261114"
OSIRIS_DIR = "qa/h07/osiris-catalog-static-20261114"
ITEM_DIR = "qa/h07/shop-remaining-mapping-20261027"
SCHEMA_PATH = "v5_server/artifacts/app307-resource321-static/schema.json"
FIXED_BUNDLE_SHA256 = "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019"
HISTORICAL_EVIDENCE_PATH = "qa/resume-20261114/osiris-catalog.evidence.json"
HISTORICAL_EVIDENCE_SHA256 = "ab90c9f2baf3d121859c57e0d9d353c1729a3342afdb5969ed6222887cbdd4fb"
HISTORICAL_GENERATED_MODULE_SHA256 = "8f3084e1bfef7ccba01ba96cfc900866aef222a61d32ac1bed3eecc0a0d23433"
HISTORICAL_SOURCE_EVIDENCE_PATH = "ignoredqa/resume-20261114/hodur-catalog.evidence.json"
HISTORICAL_CODEC_COPY = (
    "qa/h08-collected-integration-20261031/before/sources/v5_server/network/codec.py"
)

EXPECTED_SOURCE_PATHS = {
    CONTRACT_PATH,
    "qa/upstream-20261109/v5_server/osiris_service.py",
    "qa/upstream-20261109/v5_server/tools/export_osiris_contract.py",
    f"{STATIC_DIR}/manifest.json",
    f"{STATIC_DIR}/AssignmentCfg.lua.bytes",
    f"{STATIC_DIR}/ActivityCfg.lua.bytes",
    f"{STATIC_DIR}/ActivityPointRewardCfg.lua.bytes",
    f"{TRIAL_DIR}/manifest.json",
    f"{TRIAL_DIR}/HeroStandardSystemCfg.lua.bytes",
    f"{TRIAL_DIR}/HeroCfg.lua.bytes",
    f"{TRIAL_DIR}/GameLevelSetting.lua.bytes",
    f"{TRIAL_DIR}/EquipCfg.lua.bytes",
    f"{TRIAL_DIR}/EquipCfg2.lua.bytes",
    f"{TRIAL_DIR}/EquipSkillPoolCfg.lua.bytes",
    f"{TRIAL_DIR}/EquipExpCfg.lua.bytes",
    f"{TRIAL_DIR}/EquipSuitCfg.lua.bytes",
    f"{TRIAL_DIR}/EquipEffectCfg.lua.bytes",
    f"{OSIRIS_DIR}/manifest.json",
    f"{OSIRIS_DIR}/ActivityGeneralityStageCfg.lua.bytes",
    f"{OSIRIS_DIR}/ActivityGeneralityChapterCfg.lua.bytes",
    f"{OSIRIS_DIR}/ActivityGeneralityCharactorCfg.lua.bytes",
    f"{OSIRIS_DIR}/GameSetting.lua.bytes",
    f"{ITEM_DIR}/manifest.json",
    f"{ITEM_DIR}/ItemCfg.lua.bytes",
    "tools/research/current_config_tables.py",
    "tools/research/current_client_static.py",
    "tools/research/extract_current_client_assets.py",
    "v5_server/tools/static_protocol/bytecode.py",
    "v5_server/tools/static_protocol/static_vm.py",
    "v5_server/tools/static_protocol/extract.py",
    "v5_server/business/h08_chapter19_map.py",
    "v5_server/business/h08_chapter19_rules.py",
    "v5_server/network/codec.py",
    SCHEMA_PATH,
    "v5_server/business/h08_item_grant_rules.py",
    "qa/resume-20261114/skuld-catalog.generate.py",
    "qa/resume-20261114/osiris-catalog.generate.py",
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _canonical_sha256(value: object) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(payload.encode("ascii")).hexdigest()


def _static_table(asset_name: str, relative_path: str) -> dict:
    return HELPERS._static_table(asset_name, relative_path)


def _static_table_expanded(asset_name: str, relative_path: str) -> dict:
    return HELPERS._static_table_expanded(asset_name, relative_path)


def _rows_by_field(table: dict, field: str) -> dict[int, dict]:
    return {
        row[field]: row
        for row in table.values()
        if isinstance(row, dict) and type(row.get(field)) is int
    }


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


class OsirisDataTests(unittest.TestCase):
    def test_frozen_contract_is_complete_and_byte_pinned(self):
        path = ROOT / CONTRACT_PATH
        self.assertEqual(
            _sha256(path),
            "c9a6a62cd0f2c70a49316ecc646cc6f73663441f1ea8cd1b483e34706f0572bd",
        )
        frozen = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(osiris.CONTRACT, frozen)
        self.assertEqual(osiris.CONTRACT["activity_id"], 323801)
        self.assertEqual(osiris.CONTRACT["parent_activity"], 331001)
        self.assertEqual(len(osiris.CONTRACT["stages"]), 24)
        self.assertEqual(len(osiris.CONTRACT["chapters"]), 7)
        self.assertEqual(len(osiris.CONTRACT["heroes"]), 16)
        self.assertEqual(len(osiris.CONTRACT["limited_tasks"]), 25)
        self.assertEqual(set(osiris.CONTRACT["records"]), {str(i) for i in range(93, 101)})
        self.assertEqual(
            osiris.CONTRACT["mechanic_records"],
            {"340004": 93, "340005": 94, "340006": 95, "340007": 96, "340008": 97, "340009": 98},
        )
        self.assertEqual(osiris.CONTRACT["scoring"], frozen["scoring"])
        self.assertEqual(osiris.CONTRACT["sources"]["archive/enemy_illustration_20261023/native_config.bytes"],
                         "7fc168ed5ba4e9035dab91bcad2a8d9f0b3614c1d4bdbf806ddab645be8c3fc3")
        self.assertNotIn("archive/enemy_illustration_20261023/native_config.bytes", osiris.SOURCE_PINS)

    def test_component_and_canonical_data_hashes(self):
        data_document = {
            "CONTRACT": osiris.CONTRACT,
            "NATIVE_STAGES": osiris.NATIVE_STAGES,
            "NATIVE_CHAPTERS": osiris.NATIVE_CHAPTERS,
            "NATIVE_HEROES": osiris.NATIVE_HEROES,
            "TASKS": osiris.TASKS,
            "ACTIVITY_ROWS": osiris.ACTIVITY_ROWS,
            "POINT_REWARDS": osiris.POINT_REWARDS,
            "TRIAL_DATA": osiris.TRIAL_DATA,
        }
        expected = (
            (osiris.CONTRACT_SHA256, osiris.CONTRACT),
            (osiris.NATIVE_STAGES_SHA256, osiris.NATIVE_STAGES),
            (osiris.NATIVE_CHAPTERS_SHA256, osiris.NATIVE_CHAPTERS),
            (osiris.NATIVE_HEROES_SHA256, osiris.NATIVE_HEROES),
            (osiris.TASKS_SHA256, osiris.TASKS),
            (osiris.ACTIVITY_ROWS_SHA256, osiris.ACTIVITY_ROWS),
            (osiris.POINT_REWARDS_SHA256, osiris.POINT_REWARDS),
            (osiris.TRIAL_DATA_SHA256, osiris.TRIAL_DATA),
        )
        for digest, value in expected:
            with self.subTest(component=digest):
                self.assertEqual(digest, _canonical_sha256(value))
        self.assertEqual(osiris.DATA_SHA256, _canonical_sha256(data_document))
        self.assertEqual(osiris.DATA_SHA, osiris.DATA_SHA256)
        self.assertEqual(
            osiris.SOURCE_PINS_SHA256,
            _canonical_sha256({"files": osiris.SOURCE_PINS, "bundle": osiris.BUNDLE_EVIDENCE}),
        )
        evidence_path = ROOT / HISTORICAL_EVIDENCE_PATH
        evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
        self.assertEqual(_sha256(evidence_path), HISTORICAL_EVIDENCE_SHA256)
        self.assertEqual(evidence["source_pins_sha256"], osiris.SOURCE_PINS_SHA256)
        self.assertEqual(evidence["data_sha256"], osiris.DATA_SHA256)
        self.assertEqual(evidence["generated_module_sha256"], HISTORICAL_GENERATED_MODULE_SHA256)
        self.assertEqual(_sha256(ROOT / "v5_server/business/h09_osiris_data.py"),
                         evidence["generated_module_sha256"])

    def test_source_pins_and_static_manifests_match(self):
        self.assertEqual(set(osiris.SOURCE_PINS), EXPECTED_SOURCE_PATHS)
        hodur_evidence = json.loads(
            (ROOT / HISTORICAL_SOURCE_EVIDENCE_PATH).read_text(encoding="utf-8"),
        )
        for relative_path, expected_sha in osiris.SOURCE_PINS.items():
            with self.subTest(source=relative_path):
                if relative_path == "v5_server/business/h08_item_grant_rules.py":
                    # The Osiris and Hodur captures consumed the same frozen
                    # grant catalog; verify its historical pin in the saved QA
                    # record rather than tying the capture to today's module.
                    self.assertEqual(hodur_evidence["source_pins"][relative_path], expected_sha)
                    continue
                if relative_path == "v5_server/network/codec.py":
                    self.assertEqual(_sha256(ROOT / HISTORICAL_CODEC_COPY), expected_sha)
                    self.assertEqual(hodur_evidence["source_pins"][relative_path], expected_sha)
                    continue
                self.assertEqual(_sha256(ROOT / relative_path), expected_sha)
        self.assertEqual(osiris.FIXED_CLIENT_BUNDLE_SHA256, FIXED_BUNDLE_SHA256)
        self.assertEqual(osiris.BUNDLE_EVIDENCE["sha256"], FIXED_BUNDLE_SHA256)
        self.assertEqual(
            osiris.BUNDLE_EVIDENCE["path"],
            "D:/ag-local-lab/clients/5.3.1-307-321/AetherGazer_Data/StreamingAssets/Windows/f/9/f9468cd00564c3c98e4f819210760be1.ys",
        )
        for relative_dir in (STATIC_DIR, TRIAL_DIR, OSIRIS_DIR, ITEM_DIR):
            manifest = json.loads((ROOT / relative_dir / "manifest.json").read_text(encoding="utf-8"))
            with self.subTest(manifest=relative_dir):
                self.assertEqual(manifest["source_sha256"], FIXED_BUNDLE_SHA256)
                self.assertIs(manifest["lua_executed"], False)
                self.assertIs(manifest["client_started"], False)

    def test_native_stage_chapter_and_hero_rows_equal_current_full_rows(self):
        current_stages = _rows_by_field(
            _static_table("ActivityGeneralityStageCfg.lua", f"{OSIRIS_DIR}/ActivityGeneralityStageCfg.lua.bytes"),
            "stage_id",
        )
        current_chapters = _rows_by_field(
            _static_table("ActivityGeneralityChapterCfg.lua", f"{OSIRIS_DIR}/ActivityGeneralityChapterCfg.lua.bytes"),
            "id",
        )
        current_heroes = _rows_by_field(
            _static_table("ActivityGeneralityCharactorCfg.lua", f"{OSIRIS_DIR}/ActivityGeneralityCharactorCfg.lua.bytes"),
            "charactor_id",
        )
        stage_ids = {int(key) for key in osiris.CONTRACT["stages"]}
        chapter_ids = {int(key) for key in osiris.CONTRACT["chapters"]}
        hero_ids = {row["charactor_id"] for row in osiris.CONTRACT["heroes"].values()}
        self.assertEqual(set(osiris.NATIVE_STAGES), stage_ids)
        self.assertEqual(set(osiris.NATIVE_CHAPTERS), chapter_ids)
        self.assertEqual(set(osiris.NATIVE_HEROES), hero_ids)
        self.assertTrue(all(type(key) is int for key in osiris.NATIVE_STAGES))
        self.assertTrue(all(type(key) is int for key in osiris.NATIVE_CHAPTERS))
        self.assertTrue(all(type(key) is int for key in osiris.NATIVE_HEROES))
        self.assertEqual(osiris.NATIVE_STAGES, {key: current_stages[key] for key in sorted(stage_ids)})
        self.assertEqual(osiris.NATIVE_CHAPTERS, {key: current_chapters[key] for key in sorted(chapter_ids)})
        self.assertEqual(osiris.NATIVE_HEROES, {key: current_heroes[key] for key in sorted(hero_ids)})
        self.assertEqual(
            Counter(row["rank_activity"] for row in osiris.NATIVE_STAGES.values()),
            {0: 18, 1: 6},
        )
        for chapter_id, frozen in osiris.CONTRACT["chapters"].items():
            members = sorted(
                stage_id for stage_id, row in current_stages.items()
                if row.get("chapter_id") == int(chapter_id)
            )
            self.assertEqual(members, sorted(frozen["stages"]))
        setting = _static_table("GameSetting.lua", f"{OSIRIS_DIR}/GameSetting.lua.bytes")
        for field, key in (
            ("base_point", "activity_generality_base_point"),
            ("base_time", "activity_generality_base_time"),
            ("base_factor", "activity_generality_base_factor"),
        ):
            self.assertEqual(setting[key]["value"], [osiris.CONTRACT["scoring"][field]])
    def test_task_activity_and_point_rows_are_exact_native_closures(self):
        assignment = _rows_by_field(
            _static_table("AssignmentCfg.lua", f"{STATIC_DIR}/AssignmentCfg.lua.bytes"),
            "id",
        )
        stage_ids = {int(key) for key in osiris.CONTRACT["stages"]}
        limited_ids = set(osiris.CONTRACT["limited_tasks"])
        resident_ids = {
            row["id"]
            for row in assignment.values()
            if type(row.get("condition")) is int
            and 340001 <= row["condition"] <= 340009
            and row.get("activity_id") == 0
            and isinstance(row.get("additional_parameter"), list)
            and len(row["additional_parameter"]) == 1
            and type(row["additional_parameter"][0]) is int
            and row["additional_parameter"][0] in stage_ids
        }
        mechanic_rows = [
            row for row in assignment.values()
            if type(row.get("condition")) is int and 340001 <= row["condition"] <= 340009
        ]
        self.assertEqual(
            Counter(row["condition"] for row in mechanic_rows),
            {340001: 11, 340002: 6, 340004: 1, 340005: 1, 340006: 1,
             340007: 1, 340008: 1, 340009: 1},
        )
        self.assertEqual(len(mechanic_rows), 23)
        self.assertEqual(resident_ids, {60505, 60506, 60507, 60508})
        self.assertEqual(osiris.LIMITED_TASK_IDS, frozenset(limited_ids))
        self.assertEqual(osiris.RESIDENT_TASK_IDS, frozenset(resident_ids))
        self.assertEqual(osiris.TASKS, {key: assignment[key] for key in sorted(limited_ids | resident_ids)})
        self.assertEqual(len(osiris.LIMITED_TASK_IDS), 25)
        self.assertEqual(len(osiris.RESIDENT_TASK_IDS), 4)
        self.assertEqual(len(osiris.TASKS), 29)
        self.assertEqual(
            {150395, 150396, 40108001} & set(osiris.TASKS),
            {150395, 150396, 40108001},
        )
        self.assertEqual(osiris.TASKS[40108001]["activity_id"], 330049)
        self.assertEqual(osiris.TASKS[40108001]["source"], [16121, 331001, 323801])

        activity_source = _rows_by_field(
            _static_table("ActivityCfg.lua", f"{STATIC_DIR}/ActivityCfg.lua.bytes"),
            "id",
        )
        limited_activities = set(osiris.CONTRACT["limited_activities"])
        activity_ids = {osiris.CONTRACT["parent_activity"], osiris.CONTRACT["activity_id"]}
        activity_ids |= limited_activities
        for activity_id in limited_activities:
            children = activity_source[activity_id].get("sub_activity_list")
            if isinstance(children, list):
                activity_ids.update(child for child in children if type(child) is int)
        self.assertEqual(activity_ids, {331001, 323801, 330043, 330044, 330045, 330046})
        self.assertEqual(osiris.ACTIVITY_ROWS, {key: activity_source[key] for key in sorted(activity_ids)})
        self.assertEqual(activity_source[331001]["sub_activity_list"], [332261, 333501, 333231, 332431,
                                                                          331201, 331891, 323801, 331071,
                                                                          331161, 332131, 331311])
        self.assertEqual(activity_source[323801]["sub_activity_list"], [330043])
        self.assertEqual(activity_source[330043]["sub_activity_list"], [330044, 330045, 330046])

        point_source = _rows_by_field(
            _static_table("ActivityPointRewardCfg.lua", f"{STATIC_DIR}/ActivityPointRewardCfg.lua.bytes"),
            "id",
        )
        expected_points = {
            reward_id: row for reward_id, row in point_source.items()
            if row.get("activity_id") == osiris.CONTRACT["activity_id"]
        }
        self.assertEqual(len(expected_points), 18)
        self.assertEqual(osiris.POINT_REWARDS, expected_points)
        self.assertTrue(all("reward_item_list" in row for row in osiris.POINT_REWARDS.values()))
        self.assertTrue(all("rewards" not in row for row in osiris.POINT_REWARDS.values()))

    def test_trial_data_is_the_exact_sixteen_hero_builder_and_equipment_closure(self):
        standard_source = _rows_by_field(
            _static_table("HeroStandardSystemCfg.lua", f"{TRIAL_DIR}/HeroStandardSystemCfg.lua.bytes"),
            "id",
        )
        hero_source = _rows_by_field(
            _static_table("HeroCfg.lua", f"{TRIAL_DIR}/HeroCfg.lua.bytes"),
            "id",
        )
        level_source = _rows_by_field(
            _static_table("GameLevelSetting.lua", f"{TRIAL_DIR}/GameLevelSetting.lua.bytes"),
            "id",
        )
        equip_source = _rows_by_field(
            _static_table_expanded("EquipCfg.lua", f"{TRIAL_DIR}/EquipCfg.lua.bytes"),
            "id",
        )
        equip_source2 = _rows_by_field(
            _static_table("EquipCfg2.lua", f"{TRIAL_DIR}/EquipCfg2.lua.bytes"),
            "id",
        )
        pool_source = _rows_by_field(
            _static_table("EquipSkillPoolCfg.lua", f"{TRIAL_DIR}/EquipSkillPoolCfg.lua.bytes"),
            "id",
        )
        exp_source = _rows_by_field(
            _static_table("EquipExpCfg.lua", f"{TRIAL_DIR}/EquipExpCfg.lua.bytes"),
            "id",
        )
        suit_source = _rows_by_field(
            _static_table("EquipSuitCfg.lua", f"{TRIAL_DIR}/EquipSuitCfg.lua.bytes"),
            "id",
        )
        effect_source = _rows_by_field(
            _static_table("EquipEffectCfg.lua", f"{TRIAL_DIR}/EquipEffectCfg.lua.bytes"),
            "id",
        )
        trial = osiris.TRIAL_DATA
        standard_ids = sorted({row["charactor_id"] for row in osiris.CONTRACT["heroes"].values()})
        expected_standards = {str(key): standard_source[key] for key in standard_ids}
        self.assertEqual(len(expected_standards), 16)
        self.assertEqual(trial["standard"], expected_standards)
        hero_ids = sorted({row["hero_id"] for row in expected_standards.values()})
        self.assertEqual(trial["heroes"], {str(key): hero_source[key] for key in hero_ids})

        level_ids = sorted({row["hero_lv"] for row in expected_standards.values()}
                           | {row["weapon_level"] for row in expected_standards.values()})
        expected_level_rows = {str(key): level_source[key] for key in level_ids}
        self.assertEqual(trial["level_rows"], expected_level_rows)
        self.assertEqual(
            trial["levels"],
            {str(key): {"hero_exp": level_source[key]["hero_lv_exp_sum"],
                        "weapon_exp": level_source[key]["weapon_lv_exp_sum"]}
             for key in level_ids},
        )
        self.assertEqual(set(level_ids), {60, 80})

        equip_ids = sorted({
            prefab for row in expected_standards.values()
            if isinstance(row.get("equip_list"), list) for prefab in row["equip_list"]
        })
        expected_equip_rows = {}
        expected_equip_stars = {}
        cfg_counts = Counter()
        for prefab in equip_ids:
            matches = [table[prefab] for table in (equip_source, equip_source2) if prefab in table]
            self.assertEqual(len(matches), 1, f"equipment prefab {prefab} must resolve exactly once")
            expected_equip_rows[str(prefab)] = matches[0]
            expected_equip_stars[str(prefab)] = matches[0]["starlevel"]
            cfg_counts["EquipCfg" if prefab in equip_source else "EquipCfg2"] += 1
        self.assertEqual(len(equip_ids), 30)
        self.assertEqual(cfg_counts, {"EquipCfg": 24, "EquipCfg2": 6})
        self.assertEqual(trial["equip_rows"], expected_equip_rows)
        self.assertEqual(trial["equip_stars"], expected_equip_stars)
        self.assertEqual(set(trial["equip_stars"].values()), {5})

        equip_levels = sorted({row["equip_lv"] for row in expected_standards.values() if row.get("equip_list")})
        self.assertEqual(
            trial["equip_exp_by_level"],
            {str(key): exp_source[key] for key in equip_levels},
        )
        pool_ids = sorted({
            pool_id for row in expected_standards.values()
            if isinstance(row.get("equip_pool_list"), list)
            for pair in row["equip_pool_list"] for pool_id in pair
        })
        expected_pool_rows = {str(key): pool_source[key] for key in pool_ids}
        self.assertEqual(trial["pool_rows"], expected_pool_rows)
        self.assertEqual(trial["pools"], {str(key): pool_source[key]["skill_id"] for key in pool_ids})
        suit_ids = sorted({row["suit"] for row in expected_equip_rows.values()})
        self.assertEqual(trial["equip_suit_rows"], {str(key): suit_source[key] for key in suit_ids})
        effect_ids = sorted({
            pair[0] for row in expected_pool_rows.values()
            for pair in row["skill_id"] if isinstance(pair, list) and pair
        })
        self.assertEqual(trial["equip_effect_rows"], {str(key): effect_source[key] for key in effect_ids})
        self.assertEqual(len(pool_ids), 9)
        self.assertEqual(len(suit_ids), 9)
        self.assertEqual(len(effect_ids), 9)
    def test_all_trial_heroes_build_and_encode_with_codec_54003(self):
        from v5_server.business import h08_chapter19_map
        from v5_server.network.codec import Codec

        schema_path = ROOT / SCHEMA_PATH
        schema_bytes = schema_path.read_bytes()
        codec = Codec(schema_bytes, hashlib.sha256(schema_bytes).hexdigest())
        trial = osiris.get_trial_data()
        for standard_id in sorted(int(key) for key in trial["standard"]):
            with self.subTest(standard_id=standard_id):
                standard = trial["standard"][str(standard_id)]
                hero = h08_chapter19_map.trial_hero(standard_id, trial)
                self.assertEqual(hero["hero_type"], 2)
                self.assertEqual(hero["hero_base_info"]["id"], standard_id)
                self.assertEqual(hero["hero_base_info"]["level"], standard["hero_lv"])
                self.assertEqual(hero["hero_base_info"]["exp"],
                                 trial["levels"][str(standard["hero_lv"])]["hero_exp"])
                self.assertEqual(hero["hero_base_info"]["weapon"]["exp"],
                                 trial["levels"][str(standard["weapon_level"])]["weapon_exp"])
                self.assertEqual(len(hero["equip_list"]), len(standard["equip_list"]))
                payload = _minimum(codec, "p54_pb.sc_54003")
                battle = payload["player_info"]["player_battle_info"]
                battle.update(channel=1, server=1, level=1, hero_list=[hero])
                self.assertTrue(codec.encode("p54_pb.sc_54003", payload))

    def test_osiris_reward_itemcfg_coverage_uses_existing_grant_type_catalog(self):
        assignment = _rows_by_field(
            _static_table("AssignmentCfg.lua", f"{STATIC_DIR}/AssignmentCfg.lua.bytes"),
            "id",
        )
        points = _rows_by_field(
            _static_table("ActivityPointRewardCfg.lua", f"{STATIC_DIR}/ActivityPointRewardCfg.lua.bytes"),
            "id",
        )
        itemcfg = _rows_by_field(
            _static_table("ItemCfg.lua", f"{ITEM_DIR}/ItemCfg.lua.bytes"),
            "id",
        )
        item_ids = set()
        for row in osiris.TASKS.values():
            item_ids.update(pair[0] for pair in row.get("reward", [])
                            if isinstance(pair, list) and pair and type(pair[0]) is int)
        for row in osiris.POINT_REWARDS.values():
            item_ids.update(pair[0] for pair in row.get("reward_item_list", [])
                            if isinstance(pair, list) and pair and type(pair[0]) is int)
        self.assertEqual(item_ids, {1, 2, 14, 2928, 7020, 22003, 40103, 40104, 40301, 40603, 41302, 53999})
        self.assertTrue(item_ids <= set(itemcfg))
        type_counts = Counter((itemcfg[item_id]["type"], itemcfg[item_id]["sub_type"])
                              for item_id in item_ids)
        self.assertEqual(type_counts, {
            (1, 0): 3, (4, 402): 1, (6, 601): 2, (6, 603): 1,
            (6, 606): 1, (6, 613): 1, (6, 624): 1, (12, 1201): 1, (22, 0): 1,
        })
        rule_path = ROOT / "v5_server/business/h08_item_grant_rules.py"
        tree = ast.parse(rule_path.read_text(encoding="utf-8"))
        declaration = next(
            node.value for node in tree.body
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "SUPPORTED_TYPES"
                    for target in node.targets)
        )
        supported_types = set(ast.literal_eval(declaration.args[0]))
        self.assertTrue({itemcfg[item_id]["type"] for item_id in item_ids} <= supported_types)

    def test_getters_are_strict_and_return_detached_nested_values(self):
        getters = (
            osiris.get_stage,
            osiris.get_chapter,
            osiris.get_hero,
            osiris.get_task,
            osiris.get_activity,
            osiris.get_point_reward,
        )
        for getter in getters:
            for invalid in (True, "1", 1.0):
                with self.subTest(getter=getter.__name__, invalid=invalid):
                    with self.assertRaises(TypeError):
                        getter(invalid)
        self.assertIsNone(osiris.get_stage(1))
        self.assertIsNone(osiris.get_chapter(99))
        self.assertIsNone(osiris.get_hero(1))
        self.assertIsNone(osiris.get_task(1))
        self.assertIsNone(osiris.get_activity(1))
        self.assertIsNone(osiris.get_point_reward(1))

        stage = osiris.get_stage(5260131)
        stage["desc"] = "changed"
        self.assertNotEqual(osiris.get_stage(5260131)["desc"], "changed")
        chapter = osiris.get_chapter(1)
        chapter["character"]["mutated"] = True
        self.assertNotIn("mutated", osiris.get_chapter(1)["character"])
        hero = osiris.get_hero(121102)
        hero["generality"].append(999)
        self.assertNotIn(999, osiris.get_hero(121102)["generality"])
        task = osiris.get_task(60505)
        task["reward"][0][1] = -1
        self.assertGreater(osiris.get_task(60505)["reward"][0][1], 0)
        activity = osiris.get_activity(323801)
        activity["sub_activity_list"].append(999)
        self.assertNotIn(999, osiris.get_activity(323801)["sub_activity_list"])
        reward_id = min(osiris.POINT_REWARDS)
        reward = osiris.get_point_reward(reward_id)
        reward["reward_item_list"][0][1] = -1
        self.assertGreater(osiris.get_point_reward(reward_id)["reward_item_list"][0][1], 0)

        contract = osiris.get_contract()
        contract["limited_tasks"].clear()
        self.assertEqual(len(osiris.get_contract()["limited_tasks"]), 25)
        stages = osiris.get_stages()
        stages[5260131]["desc"] = "changed"
        self.assertNotEqual(osiris.get_stages()[5260131]["desc"], "changed")
        tasks = osiris.get_tasks()
        tasks[60505]["reward"].clear()
        self.assertTrue(osiris.get_tasks()[60505]["reward"])
        activities = osiris.get_activity_rows()
        activities[323801]["sub_activity_list"].clear()
        self.assertEqual(osiris.get_activity_rows()[323801]["sub_activity_list"], [330043])
        trial = osiris.get_trial_data()
        trial["standard"]["101108"]["equip_list"].append(999)
        self.assertNotIn(999, osiris.get_trial_data()["standard"]["101108"]["equip_list"])
        limited_tasks = osiris.get_limited_tasks()
        limited_tasks[0]["reward"].clear()
        self.assertTrue(osiris.get_limited_tasks()[0]["reward"])
        resident_tasks = osiris.get_resident_tasks()
        resident_tasks[0]["reward"].clear()
        self.assertTrue(osiris.get_resident_tasks()[0]["reward"])

    def test_data_module_is_pure_in_memory_python(self):
        module_path = ROOT / "v5_server/business/h09_osiris_data.py"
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
        self.assertFalse({
            "open", "connect", "read_text", "read_bytes", "write_text", "write_bytes",
            "trial_hero", "now", "time", "random",
        } & calls)


if __name__ == "__main__":
    unittest.main(verbosity=2)
