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

from v5_server.business import h09_hodur_data as hodur

HELPER_PATH = ROOT / "qa/resume-20261114/skuld-catalog.generate.py"
HELPER_SPEC = importlib.util.spec_from_file_location("skuld_catalog_generation_helpers", HELPER_PATH)
HELPERS = importlib.util.module_from_spec(HELPER_SPEC)
sys.modules[HELPER_SPEC.name] = HELPERS
HELPER_SPEC.loader.exec_module(HELPERS)

CONTRACT_PATH = "qa/upstream-20261109/v5_server/hodur_contract.json"
SERVICE_PATH = "qa/upstream-20261109/v5_server/hodur_service.py"
CHALLENGE_PATH = "qa/upstream-20261109/v5_server/hodur_challenge.py"
EXPORTER_PATH = "qa/upstream-20261109/v5_server/tools/export_hodur_contract.py"
FROZEN_TRIAL_PATH = "qa/upstream-20261109/v5_server/trial_system_data.json"
HODUR_DIR = "qa/h07/hodur-catalog-static-20261114"
STATIC_DIR = "qa/h07/skuld-catalog-static-20261114"
TRIAL_DIR = "qa/h07/skuld-catalog-trial-static-20261114"
ITEM_DIR = "qa/h07/shop-remaining-mapping-20261027"
SCHEMA_PATH = "v5_server/artifacts/app307-resource321-static/schema.json"
FIXED_BUNDLE_SHA256 = "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019"
EXPECTED_CONTRACT_SHA256 = "ca0d17560348dfec472864c002f12e4d4bcda2ff21b6344e6a82e7918db80dd0"
HISTORICAL_EVIDENCE_PATH = "ignoredqa/resume-20261114/hodur-catalog.evidence.json"
HISTORICAL_EVIDENCE_SHA256 = "9a9d5444bfdf66f4cfb3431692d82b647774f6571d324fe0821b84bad30f14b1"
HISTORICAL_CODEC_COPY = (
    "qa/h08-collected-integration-20261031/before/sources/v5_server/network/codec.py"
)

HODUR_ASSETS = {
    "ActivityHodurChapterCfg.lua",
    "ActivityHodurCfg.lua",
    "ActivityHodurEventCfg.lua",
    "ActivityHodurEventOptionCfg.lua",
    "BattleHodurStageCfg.lua",
    "PublicBuffCfg.lua",
    "ActivityAffixPoolCfg.lua",
}
STATIC_ASSETS = {"AssignmentCfg.lua", "ActivityCfg.lua", "ActivityPointRewardCfg.lua"}
TRIAL_ASSETS = {
    "HeroStandardSystemCfg.lua",
    "HeroCfg.lua",
    "GameLevelSetting.lua",
    "EquipCfg.lua",
    "EquipCfg2.lua",
    "EquipSkillPoolCfg.lua",
    "EquipExpCfg.lua",
    "EquipSuitCfg.lua",
    "EquipEffectCfg.lua",
}
ITEM_ASSETS = {"ItemCfg.lua"}

EXPECTED_SOURCE_PATHS = {
    CONTRACT_PATH,
    SERVICE_PATH,
    CHALLENGE_PATH,
    EXPORTER_PATH,
    FROZEN_TRIAL_PATH,
    f"{HODUR_DIR}/manifest.json",
    *(f"{HODUR_DIR}/{name}.bytes" for name in HODUR_ASSETS),
    f"{STATIC_DIR}/manifest.json",
    f"{STATIC_DIR}/AssignmentCfg.lua.bytes",
    f"{STATIC_DIR}/ActivityCfg.lua.bytes",
    f"{STATIC_DIR}/ActivityPointRewardCfg.lua.bytes",
    f"{TRIAL_DIR}/manifest.json",
    *(f"{TRIAL_DIR}/{name}.bytes" for name in TRIAL_ASSETS),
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
    "ignoredqa/resume-20261114/hodur-catalog.generate.py",
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _canonical_sha256(value: object) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(payload.encode("ascii")).hexdigest()


def _static_table(asset_name: str, relative_path: str, *, expanded: bool = False) -> dict:
    reader = HELPERS._static_table_expanded if expanded else HELPERS._static_table
    return reader(asset_name, relative_path)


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


class HodurDataTests(unittest.TestCase):
    def test_frozen_contract_bytes_and_historical_source_pins(self):
        frozen_path = ROOT / CONTRACT_PATH
        raw = frozen_path.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), EXPECTED_CONTRACT_SHA256)
        self.assertEqual(hodur.CONTRACT_SHA256, EXPECTED_CONTRACT_SHA256)
        self.assertEqual(hodur.FROZEN_CONTRACT_JSON.encode("utf-8"), raw)
        self.assertEqual(hodur.get_contract(), json.loads(raw.decode("utf-8")))
        self.assertEqual(len(hodur.CONTRACT["chapters"]), 4)
        self.assertEqual(len(hodur.CONTRACT["stages"]), 12)
        self.assertEqual(len(hodur.CONTRACT["events"]), 7)
        self.assertEqual(len(hodur.CONTRACT["options"]), 14)
        self.assertEqual(len(hodur.CONTRACT["limited_tasks"]), 22)
        self.assertEqual(
            hodur.CONTRACT["scoring"]["kind"],
            "private_reward_calibrated_v1",
        )
        self.assertEqual(
            set(hodur.HISTORICAL_SOURCE_STATUS),
            set(hodur.CONTRACT["sources"]),
        )
        for path, historical_sha in hodur.CONTRACT["sources"].items():
            status = hodur.HISTORICAL_SOURCE_STATUS[path]
            self.assertEqual(status["historical_sha256"], historical_sha)
            if status["available_at_original_path"]:
                self.assertEqual(status["current_sha256"], _sha256(ROOT / path))
                self.assertEqual(status["revalidated"], status["current_sha256"] == historical_sha)
            else:
                self.assertIs(status["revalidated"], False)
                self.assertNotIn(path, hodur.SOURCE_PINS)

    def test_component_hashes_bundle_and_input_pins(self):
        data_document = {
            "CONTRACT": hodur.CONTRACT,
            "NATIVE_CHAPTER_ROWS": hodur.NATIVE_CHAPTER_ROWS,
            "NATIVE_ACTIVITY_STAGE_ROWS": hodur.NATIVE_ACTIVITY_STAGE_ROWS,
            "NATIVE_EVENT_ROWS": hodur.NATIVE_EVENT_ROWS,
            "NATIVE_OPTION_ROWS": hodur.NATIVE_OPTION_ROWS,
            "NATIVE_BATTLE_ROWS": hodur.NATIVE_BATTLE_ROWS,
            "NATIVE_PUBLIC_BUFF_ROWS": hodur.NATIVE_PUBLIC_BUFF_ROWS,
            "NATIVE_AFFIX_ROWS": hodur.NATIVE_AFFIX_ROWS,
            "NATIVE_PROJECTIONS": hodur.NATIVE_PROJECTIONS,
            "TASKS": hodur.TASKS,
            "FROZEN_LIMITED_TASK_IDS": sorted(hodur.FROZEN_LIMITED_TASK_IDS),
            "LIMITED_TASK_IDS": sorted(hodur.LIMITED_TASK_IDS),
            "MISSING_NATIVE_TASK_IDS": sorted(hodur.MISSING_NATIVE_TASK_IDS),
            "ACTIVITY_ROWS": hodur.ACTIVITY_ROWS,
            "MISSING_NATIVE_ACTIVITY_IDS": sorted(hodur.MISSING_NATIVE_ACTIVITY_IDS),
            "POINT_REWARDS": hodur.POINT_REWARDS,
            "BATTLE_TRIAL_REFS": hodur.BATTLE_TRIAL_REFS,
            "TRIAL_DATA": hodur.TRIAL_DATA,
            "ITEM_CFG_ROWS": hodur.ITEM_CFG_ROWS,
            "ITEM_REWARD_CHECKS": hodur.ITEM_REWARD_CHECKS,
            "ITEM_GRANT_SUPPORTED_TYPES": sorted(hodur.ITEM_GRANT_SUPPORTED_TYPES),
            "HISTORICAL_SOURCE_STATUS": hodur.HISTORICAL_SOURCE_STATUS,
            "HISTORICAL_SOURCE_NOT_REVALIDATED": list(hodur.HISTORICAL_SOURCE_NOT_REVALIDATED),
        }
        for digest, value in (
            (hodur.CONTRACT_DATA_SHA256, hodur.CONTRACT),
            (hodur.NATIVE_CHAPTER_ROWS_SHA256, hodur.NATIVE_CHAPTER_ROWS),
            (hodur.NATIVE_ACTIVITY_STAGE_ROWS_SHA256, hodur.NATIVE_ACTIVITY_STAGE_ROWS),
            (hodur.NATIVE_EVENT_ROWS_SHA256, hodur.NATIVE_EVENT_ROWS),
            (hodur.NATIVE_OPTION_ROWS_SHA256, hodur.NATIVE_OPTION_ROWS),
            (hodur.NATIVE_BATTLE_ROWS_SHA256, hodur.NATIVE_BATTLE_ROWS),
            (hodur.NATIVE_PUBLIC_BUFF_ROWS_SHA256, hodur.NATIVE_PUBLIC_BUFF_ROWS),
            (hodur.NATIVE_AFFIX_ROWS_SHA256, hodur.NATIVE_AFFIX_ROWS),
            (hodur.NATIVE_PROJECTIONS_SHA256, hodur.NATIVE_PROJECTIONS),
            (hodur.TASKS_SHA256, hodur.TASKS),
            (hodur.ACTIVITY_ROWS_SHA256, hodur.ACTIVITY_ROWS),
            (hodur.POINT_REWARDS_SHA256, hodur.POINT_REWARDS),
            (hodur.TRIAL_DATA_SHA256, hodur.TRIAL_DATA),
            (hodur.ITEM_CFG_ROWS_SHA256, hodur.ITEM_CFG_ROWS),
            (hodur.ITEM_REWARD_CHECKS_SHA256, hodur.ITEM_REWARD_CHECKS),
        ):
            with self.subTest(component=digest):
                self.assertEqual(digest, _canonical_sha256(value))
        self.assertEqual(hodur.DATA_SHA256, _canonical_sha256(data_document))
        self.assertEqual(hodur.DATA_SHA, hodur.DATA_SHA256)
        self.assertEqual(
            hodur.SOURCE_PINS_SHA256,
            _canonical_sha256({"files": hodur.SOURCE_PINS, "bundle": hodur.BUNDLE_EVIDENCE}),
        )
        historical_evidence_path = ROOT / HISTORICAL_EVIDENCE_PATH
        historical_evidence = json.loads(historical_evidence_path.read_text(encoding="utf-8"))
        self.assertEqual(_sha256(historical_evidence_path), HISTORICAL_EVIDENCE_SHA256)
        self.assertEqual(historical_evidence["source_pins"], hodur.SOURCE_PINS)
        self.assertEqual(historical_evidence["source_pins_sha256"], hodur.SOURCE_PINS_SHA256)
        self.assertEqual(historical_evidence["data_sha256"], hodur.DATA_SHA256)
        self.assertEqual(set(hodur.SOURCE_PINS), EXPECTED_SOURCE_PATHS)
        for relative_path, digest in hodur.SOURCE_PINS.items():
            with self.subTest(source=relative_path):
                if relative_path == "v5_server/business/h08_item_grant_rules.py":
                    # The 2026-11-14 QA record preserves this historical code
                    # digest; the mutable live module has since been extended.
                    self.assertEqual(historical_evidence["source_pins"][relative_path], digest)
                    continue
                if relative_path == "v5_server/network/codec.py":
                    # Keep checking bytes against the archived source snapshot,
                    # not the separately evolved live codec.
                    self.assertEqual(_sha256(ROOT / HISTORICAL_CODEC_COPY), digest)
                    self.assertEqual(historical_evidence["source_pins"][relative_path], digest)
                    continue
                self.assertEqual(_sha256(ROOT / relative_path), digest)
        self.assertEqual(hodur.FIXED_CLIENT_BUNDLE_SHA256, FIXED_BUNDLE_SHA256)
        self.assertEqual(hodur.BUNDLE_EVIDENCE["sha256"], FIXED_BUNDLE_SHA256)
        self.assertEqual(
            hodur.BUNDLE_EVIDENCE["path"],
            "D:/ag-local-lab/clients/5.3.1-307-321/AetherGazer_Data/StreamingAssets/Windows/f/9/f9468cd00564c3c98e4f819210760be1.ys",
        )
        self.assertEqual(_sha256(Path(hodur.BUNDLE_EVIDENCE["path"])), FIXED_BUNDLE_SHA256)

    def test_manifests_are_static_and_exact_selected_assets_match(self):
        for relative_dir, selected, exact in (
            (HODUR_DIR, HODUR_ASSETS, True),
            (STATIC_DIR, STATIC_ASSETS, False),
            (TRIAL_DIR, TRIAL_ASSETS, False),
            (ITEM_DIR, ITEM_ASSETS, False),
        ):
            manifest = json.loads((ROOT / relative_dir / "manifest.json").read_text(encoding="utf-8"))
            with self.subTest(manifest=relative_dir):
                self.assertEqual(manifest["source_sha256"], FIXED_BUNDLE_SHA256)
                self.assertIs(manifest["lua_executed"], False)
                self.assertIs(manifest["client_started"], False)
                self.assertTrue(selected <= set(manifest["available_assets"]))
                rows = {row["name"]: row for row in manifest["assets"]}
                if exact:
                    self.assertEqual(set(rows), selected)
                for name in selected:
                    row = rows[name]
                    raw = ROOT / relative_dir / (name + ".bytes")
                    self.assertIs(row["found"], True)
                    self.assertEqual(row["sha256"], _sha256(raw))
                    self.assertEqual(row["bytes"], raw.stat().st_size)

    def test_native_rows_equal_current_hodur_raw_tables_and_project_frozen_contract(self):
        chapter_table = _static_table("ActivityHodurChapterCfg.lua", f"{HODUR_DIR}/ActivityHodurChapterCfg.lua.bytes")
        stage_table = _static_table("ActivityHodurCfg.lua", f"{HODUR_DIR}/ActivityHodurCfg.lua.bytes")
        event_table = _static_table("ActivityHodurEventCfg.lua", f"{HODUR_DIR}/ActivityHodurEventCfg.lua.bytes")
        option_table = _static_table("ActivityHodurEventOptionCfg.lua", f"{HODUR_DIR}/ActivityHodurEventOptionCfg.lua.bytes")
        battle_table = _static_table("BattleHodurStageCfg.lua", f"{HODUR_DIR}/BattleHodurStageCfg.lua.bytes")
        buff_table = _static_table("PublicBuffCfg.lua", f"{HODUR_DIR}/PublicBuffCfg.lua.bytes")
        affix_table = _static_table("ActivityAffixPoolCfg.lua", f"{HODUR_DIR}/ActivityAffixPoolCfg.lua.bytes")
        chapters = _rows_by_field(chapter_table, "chapter_id")
        stages = _rows_by_field(stage_table, "stage_id")
        events = _rows_by_field(event_table, "event_id")
        options = _rows_by_field(option_table, "option_id")
        battles = _rows_by_field(battle_table, "id")
        buffs = _rows_by_field(buff_table, "ID")

        chapter_ids = {int(key) for key in hodur.CONTRACT["chapters"]}
        stage_ids = {int(key) for key in hodur.CONTRACT["stages"]}
        event_ids = {int(key) for key in hodur.CONTRACT["events"]}
        option_ids = {int(key) for key in hodur.CONTRACT["options"]}
        battle_ids = {int(key) for key in hodur.CONTRACT["battles"]}
        affix_ids = {int(key) for key in hodur.CONTRACT["affixes"]}
        option_buff_ids = {int(row["buff_id"]) for row in hodur.NATIVE_OPTION_ROWS.values()}
        related_ids = affix_ids | option_buff_ids

        expected = {
            "chapters": {key: chapters[key] for key in sorted(chapter_ids)},
            "stages": {key: stages[key] for key in sorted(stage_ids)},
            "events": {key: events[key] for key in sorted(event_ids)},
            "options": {key: options[key] for key in sorted(option_ids)},
            "battles": {key: battles[key] for key in sorted(battle_ids)},
            "public_buffs": {key: buffs[key] for key in sorted(related_ids)},
        }
        self.assertEqual(hodur.NATIVE_CHAPTER_ROWS, expected["chapters"])
        self.assertEqual(hodur.NATIVE_ACTIVITY_STAGE_ROWS, expected["stages"])
        self.assertEqual(hodur.NATIVE_EVENT_ROWS, expected["events"])
        self.assertEqual(hodur.NATIVE_OPTION_ROWS, expected["options"])
        self.assertEqual(hodur.NATIVE_BATTLE_ROWS, expected["battles"])
        self.assertEqual(hodur.NATIVE_PUBLIC_BUFF_ROWS, expected["public_buffs"])

        affixes_by_ref = {}
        for row in affix_table.values():
            if not isinstance(row, dict):
                continue
            reference = row.get("affix")
            if isinstance(reference, list) and reference and type(reference[0]) is int and reference[0] in related_ids:
                affixes_by_ref.setdefault(reference[0], []).append(row)
        self.assertEqual(set(affixes_by_ref), related_ids)
        self.assertTrue(all(len(rows) == 1 for rows in affixes_by_ref.values()))
        self.assertEqual(
            hodur.NATIVE_AFFIX_ROWS,
            {key: affixes_by_ref[key][0] for key in sorted(related_ids)},
        )
        self.assertEqual(len(hodur.NATIVE_PUBLIC_BUFF_ROWS), 23)
        self.assertEqual(len(hodur.NATIVE_AFFIX_ROWS), 23)

        chapter_projection = {
            str(key): {
                "previous_chapter": row["previous_chapter"],
                "chapter_type": row["chapter_type"],
                "stages": [entry[0] for entry in row["stage_list"]],
            }
            for key, row in sorted(expected["chapters"].items())
        }
        stage_projection = {
            str(key): {
                "chapter_id": row["chapter_id"],
                "previous_stage": row["previous_stage"],
                "event_lock": row["event_lock"],
            }
            for key, row in sorted(expected["stages"].items())
        }
        event_projection = {
            str(key): {"condition": row["condition"], "options": row["event_option"]}
            for key, row in sorted(expected["events"].items())
        }
        option_projection = {
            str(key): {"buff_id": int(row["buff_id"])}
            for key, row in sorted(expected["options"].items())
        }
        battle_projection = {
            str(key): {"type": row["type"]}
            for key, row in sorted(expected["battles"].items())
        }
        affix_projection = {
            str(key): {"point": hodur.NATIVE_AFFIX_ROWS[key]["point"]}
            for key in sorted(affix_ids)
        }
        projected = {
            "chapters": chapter_projection,
            "stages": stage_projection,
            "events": event_projection,
            "options": option_projection,
            "battles": battle_projection,
            "affixes": affix_projection,
        }
        self.assertEqual(hodur.NATIVE_PROJECTIONS, projected)
        for key in projected:
            self.assertEqual(projected[key], hodur.CONTRACT[key])

    def test_current_task_activity_point_and_itemcfg_evidence(self):
        assignment = _rows_by_field(_static_table("AssignmentCfg.lua", f"{STATIC_DIR}/AssignmentCfg.lua.bytes"), "id")
        resident_ids = {
            task_id for task_id, row in assignment.items()
            if type(row.get("condition")) is int and 400001 <= row["condition"] <= 400005
        }
        frozen_limited = set(hodur.CONTRACT["limited_tasks"])
        self.assertEqual(resident_ids, {60529, 60530, 60531, 60532})
        self.assertEqual(hodur.RESIDENT_TASK_IDS, frozenset(resident_ids))
        self.assertEqual(hodur.LIMITED_TASK_IDS, frozenset())
        self.assertEqual(hodur.FROZEN_LIMITED_TASK_IDS, frozenset(frozen_limited))
        self.assertEqual(hodur.MISSING_NATIVE_TASK_IDS, frozenset(frozen_limited - set(assignment)))
        self.assertEqual(hodur.MISSING_NATIVE_TASK_IDS, hodur.FROZEN_LIMITED_TASK_IDS)
        self.assertFalse(set(hodur.TASKS) & frozen_limited)
        self.assertEqual(hodur.TASKS, {task_id: assignment[task_id] for task_id in sorted(resident_ids)})
        self.assertEqual(
            {row["additional_parameter"][0] for row in hodur.TASKS.values()},
            {5310219, 5310211, 5310201, 5310221},
        )

        activity = _rows_by_field(_static_table("ActivityCfg.lua", f"{STATIC_DIR}/ActivityCfg.lua.bytes"), "id")
        self.assertEqual(
            set(hodur.ACTIVITY_ROWS),
            {3910001, 3941101, 3941201, 3900401, 3900402, 3900403, 3900404},
        )
        self.assertEqual(hodur.ACTIVITY_ROWS, {key: activity[key] for key in sorted(hodur.ACTIVITY_ROWS)})
        self.assertEqual(hodur.MISSING_NATIVE_ACTIVITY_IDS, frozenset())
        self.assertEqual(hodur.ACTIVITY_ROWS[3910001], activity[3910001])
        self.assertEqual(len(hodur.ACTIVITY_ROWS[3910001]["sub_activity_list"]), 16)
        self.assertEqual(hodur.ACTIVITY_ROWS[3941101]["sub_activity_list"], [3941201, 3900401])

        points = _rows_by_field(
            _static_table("ActivityPointRewardCfg.lua", f"{STATIC_DIR}/ActivityPointRewardCfg.lua.bytes"),
            "id",
        )
        point_activity_ids = set(hodur.ACTIVITY_ROWS) - {hodur.CONTRACT["parent_activity"]}
        expected_points = {
            key: row for key, row in sorted(points.items())
            if row.get("activity_id") in point_activity_ids
        }
        self.assertEqual(hodur.POINT_REWARDS, expected_points)
        self.assertEqual(hodur.POINT_REWARDS, {})

        itemcfg = _rows_by_field(_static_table("ItemCfg.lua", f"{ITEM_DIR}/ItemCfg.lua.bytes"), "id")
        reward_item_ids = set()
        for row in hodur.TASKS.values():
            reward_item_ids.update(
                pair[0] for pair in row.get("reward", [])
                if isinstance(pair, list) and pair and type(pair[0]) is int
            )
        for row in hodur.POINT_REWARDS.values():
            reward_item_ids.update(
                pair[0] for pair in row.get("reward_item_list", [])
                if isinstance(pair, list) and pair and type(pair[0]) is int
            )
        self.assertEqual(reward_item_ids, {1, 40104, 40603, 41302})
        self.assertEqual(hodur.ITEM_CFG_ROWS, {key: itemcfg[key] for key in sorted(reward_item_ids)})
        rule_path = ROOT / "v5_server/business/h08_item_grant_rules.py"
        tree = ast.parse(rule_path.read_text(encoding="utf-8"))
        declaration = next(
            node.value for node in tree.body
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "SUPPORTED_TYPES" for target in node.targets)
        )
        supported = set(ast.literal_eval(declaration.args[0]))
        self.assertEqual(hodur.ITEM_GRANT_SUPPORTED_TYPES, frozenset(supported))
        self.assertEqual(set(hodur.ITEM_REWARD_CHECKS), reward_item_ids)
        self.assertEqual(
            Counter((itemcfg[item_id]["type"], itemcfg[item_id]["sub_type"]) for item_id in reward_item_ids),
            Counter({(1, 0): 1, (6, 601): 1, (6, 606): 1, (6, 613): 1}),
        )
        for item_id in sorted(reward_item_ids):
            row = itemcfg[item_id]
            check = hodur.ITEM_REWARD_CHECKS[item_id]
            self.assertIs(check["exists_in_item_cfg"], True)
            self.assertEqual(check["type"], row["type"])
            self.assertEqual(check["sub_type"], row["sub_type"])
            self.assertIn(row["type"], supported)
            self.assertIs(check["grant_type_supported"], True)

    def test_trial_reference_closure_and_frozen_trial_projection(self):
        expected_refs = {}
        for stage_id, row in hodur.NATIVE_BATTLE_ROWS.items():
            refs = []
            values = row.get("hero_list")
            if isinstance(values, list):
                for pair in values:
                    if (
                        isinstance(pair, list) and len(pair) >= 2
                        and type(pair[0]) is int and pair[0] > 0
                        and type(pair[1]) is int and pair[1] > 0
                    ):
                        refs.append({"hero_id": pair[0], "standard_id": pair[1]})
            expected_refs[str(stage_id)] = refs
        self.assertEqual(hodur.BATTLE_TRIAL_REFS, expected_refs)
        self.assertEqual(hodur.TRIAL_STANDARD_IDS, frozenset({236}))
        self.assertEqual(hodur.BATTLE_TRIAL_REFS["5310220"], [{"hero_id": 1137, "standard_id": 236}])
        for stage_id in hodur.CONTRACT["chapters"]["4"]["stages"]:
            self.assertEqual(hodur.BATTLE_TRIAL_REFS[str(stage_id)], [])
            self.assertEqual(hodur.NATIVE_BATTLE_ROWS[stage_id]["hero_list"], "")
        challenge_bosses = {
            stage_id: hodur.NATIVE_ACTIVITY_STAGE_ROWS[stage_id]["boss_id"]
            for stage_id in hodur.CONTRACT["chapters"]["4"]["stages"]
        }
        self.assertEqual(challenge_bosses, {
            5310203: 4010,
            5310204: 4043,
            5310205: 4032,
            5310206: 4046,
        })

        trial = hodur.TRIAL_DATA
        standard_source = _rows_by_field(
            _static_table("HeroStandardSystemCfg.lua", f"{TRIAL_DIR}/HeroStandardSystemCfg.lua.bytes"),
            "id",
        )
        hero_source = _rows_by_field(_static_table("HeroCfg.lua", f"{TRIAL_DIR}/HeroCfg.lua.bytes"), "id")
        level_source = _rows_by_field(_static_table("GameLevelSetting.lua", f"{TRIAL_DIR}/GameLevelSetting.lua.bytes"), "id")
        equip_source = _rows_by_field(
            _static_table("EquipCfg.lua", f"{TRIAL_DIR}/EquipCfg.lua.bytes", expanded=True),
            "id",
        )
        equip_source2 = _rows_by_field(_static_table("EquipCfg2.lua", f"{TRIAL_DIR}/EquipCfg2.lua.bytes"), "id")
        pool_source = _rows_by_field(_static_table("EquipSkillPoolCfg.lua", f"{TRIAL_DIR}/EquipSkillPoolCfg.lua.bytes"), "id")
        exp_source = _rows_by_field(_static_table("EquipExpCfg.lua", f"{TRIAL_DIR}/EquipExpCfg.lua.bytes"), "id")
        suit_source = _rows_by_field(_static_table("EquipSuitCfg.lua", f"{TRIAL_DIR}/EquipSuitCfg.lua.bytes"), "id")
        effect_source = _rows_by_field(_static_table("EquipEffectCfg.lua", f"{TRIAL_DIR}/EquipEffectCfg.lua.bytes"), "id")

        standard = standard_source[236]
        self.assertEqual(trial["standard"], {"236": standard})
        self.assertEqual(trial["heroes"], {"1137": hero_source[1137]})
        level_ids = {standard["hero_lv"], standard["weapon_level"]}
        self.assertEqual(trial["level_rows"], {str(key): level_source[key] for key in sorted(level_ids)})
        self.assertEqual(trial["levels"], {
            str(key): {
                "hero_exp": level_source[key]["hero_lv_exp_sum"],
                "weapon_exp": level_source[key]["weapon_lv_exp_sum"],
            }
            for key in sorted(level_ids)
        })
        equip_ids = set(standard["equip_list"])
        expected_equip_rows = {}
        expected_equip_stars = {}
        for prefab in sorted(equip_ids):
            matches = [table[prefab] for table in (equip_source, equip_source2) if prefab in table]
            self.assertEqual(len(matches), 1)
            expected_equip_rows[str(prefab)] = matches[0]
            expected_equip_stars[str(prefab)] = matches[0]["starlevel"]
        self.assertEqual(trial["equip_rows"], expected_equip_rows)
        self.assertEqual(trial["equip_stars"], expected_equip_stars)
        equip_levels = {standard["equip_lv"]}
        self.assertEqual(trial["equip_exp_by_level"], {
            str(key): exp_source[key] for key in sorted(equip_levels)
        })
        pool_ids = {
            pool_id for pair in standard["equip_pool_list"] for pool_id in pair
        }
        expected_pool_rows = {str(key): pool_source[key] for key in sorted(pool_ids)}
        self.assertEqual(trial["pool_rows"], expected_pool_rows)
        self.assertEqual(trial["pools"], {
            str(key): pool_source[key]["skill_id"] for key in sorted(pool_ids)
        })
        suit_ids = {
            row["suit"] for row in expected_equip_rows.values()
            if type(row.get("suit")) is int and row["suit"] > 0
        }
        self.assertEqual(trial["equip_suit_rows"], {
            str(key): suit_source[key] for key in sorted(suit_ids)
        })
        effect_ids = {
            pair[0]
            for row in expected_pool_rows.values()
            for pair in row["skill_id"]
            if isinstance(pair, list) and pair and type(pair[0]) is int
        }
        self.assertEqual(trial["equip_effect_rows"], {
            str(key): effect_source[key] for key in sorted(effect_ids)
        })
        frozen_trial = json.loads((ROOT / FROZEN_TRIAL_PATH).read_text(encoding="utf-8"))
        frozen_standard = frozen_trial["std_cfgs"]["236"]
        for field in (
            "id", "hero_id", "skin_id", "hero_lv", "star_lv", "break_lv", "skill_lv",
            "weapon_level", "weapon_break", "weapon_stage", "weapon_key", "weapon_module_level",
            "equip_lv", "astrolabe_suit_id", "hero_break", "equip_list", "equip_pool_list", "skill_element",
        ):
            self.assertEqual(standard[field], frozen_standard[field])

    def test_fixed_codec_builds_trial_hero_without_granting_or_persisting_it(self):
        from v5_server.business import h08_chapter19_map
        from v5_server.network.codec import Codec

        schema = (ROOT / SCHEMA_PATH).read_bytes()
        codec = Codec(schema, hashlib.sha256(schema).hexdigest())
        trial = hodur.get_trial_data()
        hero = h08_chapter19_map.trial_hero(236, trial)
        standard = trial["standard"]["236"]
        self.assertEqual(hero["hero_type"], 2)
        self.assertEqual(hero["hero_base_info"]["id"], 236)
        self.assertEqual(hero["hero_base_info"]["level"], standard["hero_lv"])
        self.assertEqual(
            hero["hero_base_info"]["exp"],
            trial["levels"][str(standard["hero_lv"])]["hero_exp"],
        )
        self.assertEqual(
            hero["hero_base_info"]["weapon"]["exp"],
            trial["levels"][str(standard["weapon_level"])]["weapon_exp"],
        )
        self.assertEqual(len(hero["equip_list"]), len(standard["equip_list"]))
        payload = _minimum(codec, "p54_pb.sc_54003")
        battle = payload["player_info"]["player_battle_info"]
        battle.update(channel=1, server=1, level=1, hero_list=[hero])
        self.assertTrue(codec.encode("p54_pb.sc_54003", payload))

    def test_strict_getters_and_detached_nested_values(self):
        id_getters = (
            hodur.get_chapter_row,
            hodur.get_stage_row,
            hodur.get_event_row,
            hodur.get_option_row,
            hodur.get_battle_row,
            hodur.get_public_buff_row,
            hodur.get_affix_row,
            hodur.get_task,
            hodur.get_activity_row,
            hodur.get_point_reward,
            hodur.get_battle_trial_refs,
            hodur.get_trial_standard,
            hodur.get_item_cfg_row,
            hodur.get_item_reward_check,
        )
        for getter in id_getters:
            for invalid in (True, "1", 1.0):
                with self.subTest(getter=getter.__name__, invalid=invalid):
                    with self.assertRaises(TypeError):
                        getter(invalid)

        self.assertIsNone(hodur.get_chapter_row(999))
        self.assertIsNone(hodur.get_stage_row(999))
        self.assertIsNone(hodur.get_event_row(999))
        self.assertIsNone(hodur.get_option_row(999))
        self.assertIsNone(hodur.get_battle_row(999))
        self.assertIsNone(hodur.get_public_buff_row(999))
        self.assertIsNone(hodur.get_affix_row(999))
        self.assertIsNone(hodur.get_task(999))
        self.assertIsNone(hodur.get_activity_row(999))
        self.assertIsNone(hodur.get_point_reward(1))
        self.assertIsNone(hodur.get_trial_standard(999))
        self.assertIsNone(hodur.get_item_cfg_row(999))
        self.assertIsNone(hodur.get_item_reward_check(999))
        self.assertEqual(hodur.get_limited_tasks(), [])
        self.assertEqual(hodur.get_resident_tasks(), [hodur.TASKS[key] for key in sorted(hodur.RESIDENT_TASK_IDS)])
        self.assertEqual(hodur.get_point_rewards(), {})
        self.assertEqual(hodur.get_missing_native_task_ids(), tuple(sorted(hodur.MISSING_NATIVE_TASK_IDS)))
        self.assertEqual(hodur.get_missing_native_activity_ids(), ())

        chapter = hodur.get_chapter_row(4)
        chapter["affix"].clear()
        self.assertTrue(hodur.get_chapter_row(4)["affix"])
        stage = hodur.get_stage_row(5310203)
        stage["boss_img"] = "changed"
        self.assertNotEqual(hodur.get_stage_row(5310203)["boss_img"], "changed")
        task = hodur.get_task(60529)
        task["reward"][0][1] = -1
        self.assertGreater(hodur.get_task(60529)["reward"][0][1], 0)
        activity = hodur.get_activity_row(3910001)
        activity["sub_activity_list"].clear()
        self.assertEqual(len(hodur.get_activity_row(3910001)["sub_activity_list"]), 16)
        check = hodur.get_item_reward_check(41302)
        check["grant_type_supported"] = False
        self.assertIs(hodur.get_item_reward_check(41302)["grant_type_supported"], True)
        trial = hodur.get_trial_data()
        trial["standard"]["236"]["equip_list"].append(999)
        self.assertNotIn(999, hodur.get_trial_data()["standard"]["236"]["equip_list"])
        projections = hodur.get_native_projections()
        projections["chapters"]["4"]["stages"].clear()
        self.assertTrue(hodur.get_native_projections()["chapters"]["4"]["stages"])
        contract = hodur.get_contract()
        contract["limited_tasks"].clear()
        self.assertEqual(len(hodur.get_contract()["limited_tasks"]), 22)
        score = hodur.get_scoring_calibration()
        score["reward_thresholds"].clear()
        self.assertEqual(hodur.get_scoring_calibration()["reward_thresholds"], [100000, 300000, 800000])


if __name__ == "__main__":
    unittest.main()
