from __future__ import annotations

import ast
import hashlib
import json
from collections import Counter
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research.current_client_static import _parse_dump_with_nested, BytecodeLimits
from tools.research.current_config_tables import plain, read_constant_return
from v5_server.tools.static_protocol import static_vm as vm
from v5_server.business import h09_skuld_data as skuld

CONTRACT_PATH = "qa/upstream-20261109/v5_server/skuld_contract.json"
FIXED_BUNDLE_SHA256 = "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019"
STATIC_DIR = "qa/h07/skuld-catalog-static-20261114"
PUZZLE_DIR = "qa/h07/skuld-puzzle-catalog-static-20261114"
TRIAL_DIR = "qa/h07/skuld-catalog-trial-static-20261114"
SCHEMA_PATH = "v5_server/artifacts/app307-resource321-static/schema.json"

EXPECTED_SOURCE_PATHS = {
    CONTRACT_PATH,
    "qa/upstream-20261109/v5_server/skuld_service.py",
    "qa/upstream-20261109/v5_server/tools/export_skuld_contract.py",
    "qa/upstream-20261109/v5_server/tools/verify_skuld.py",
    "qa/upstream-20261109/v5_server/docs/repair_20261105_skuld.md",
    f"{STATIC_DIR}/manifest.json",
    f"{STATIC_DIR}/BattleSkuldStageCfg.lua.bytes",
    f"{STATIC_DIR}/AssignmentCfg.lua.bytes",
    f"{STATIC_DIR}/ActivityCfg.lua.bytes",
    f"{STATIC_DIR}/ActivityPointRewardCfg.lua.bytes",
    f"{PUZZLE_DIR}/manifest.json",
    f"{PUZZLE_DIR}/SkuldPuzzleStageCfg.lua.bytes",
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
    "tools/research/current_config_tables.py",
    "tools/research/current_client_static.py",
    "tools/research/extract_current_client_assets.py",
    "v5_server/tools/static_protocol/bytecode.py",
    "v5_server/tools/static_protocol/static_vm.py",
    "v5_server/tools/static_protocol/extract.py",
    "v5_server/business/h08_chapter19_map.py",
    "v5_server/business/h08_chapter19_rules.py",
    SCHEMA_PATH,
    "qa/resume-20261114/skuld-catalog.extract.py",
    "qa/resume-20261114/skuld-catalog.generate.py",
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _canonical_sha256(value: object) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(payload.encode("ascii")).hexdigest()


def _static_table(asset_name: str, relative_path: str) -> dict:
    return plain(read_constant_return(asset_name, (ROOT / relative_path).read_bytes()))


def _static_table_expanded(asset_name: str, relative_path: str) -> dict:
    raw = (ROOT / relative_path).read_bytes()
    limits = BytecodeLimits(
        max_table_entries=1_000_000,
        max_table_entries_per_asset=1_000_000,
        max_static_nodes_per_asset=500_000,
        max_static_table_entries_per_asset=1_000_000,
    )
    dump = _parse_dump_with_nested(asset_name, raw, limits)
    if len(dump.prototypes) != 1:
        raise ValueError("constant configuration requires one prototype")
    proto = dump.prototypes[0]
    if proto.upvalue_count:
        raise ValueError("configuration upvalues unsupported")
    context = vm._AnalysisContext(
        asset_name,
        limits,
        vm._AnalysisBudget(limits.max_static_nodes_per_asset, limits.max_static_table_entries_per_asset),
    )
    registers = [None] * proto.framesize

    def reg(index):
        if type(index) is not int or not 0 <= index < len(registers):
            raise ValueError("configuration register outside frame")
        return registers[index]

    def put(index, value):
        reg(index)
        registers[index] = value

    for position, instruction in enumerate(proto.instructions):
        op = instruction.opcode
        a, b, c, d, offset = (
            instruction.a,
            instruction.b,
            instruction.c,
            instruction.d,
            instruction.byte_offset,
        )
        if op == "TDUP":
            put(a, vm._constant_table(proto, d, context, offset))
        elif op == "TNEW":
            put(a, context.new_table("configuration", offset))
        elif op == "KSTR":
            put(a, vm._source_string(proto, d, asset_name, offset))
        elif op == "KSHORT":
            put(a, d - 65536 if d & 32768 else d)
        elif op == "KNUM":
            if d >= len(proto.number_constants):
                raise ValueError("configuration numeric constant")
            put(a, proto.number_constants[d].value)
        elif op == "KPRI":
            if d not in (0, 1, 2):
                raise ValueError("configuration primitive")
            put(a, (None, False, True)[d])
        elif op == "MOV":
            put(a, reg(c))
        elif op in ("TSETS", "TSETB", "TSETV"):
            table = reg(b)
            if not isinstance(table, vm.StaticTable):
                raise ValueError("configuration target not literal table")
            key = (
                vm._source_string(proto, c, asset_name, offset)
                if op == "TSETS"
                else c if op == "TSETB" else reg(c)
            )
            table.set(key, reg(a), offset=offset)
        elif op == "RET1":
            if position != len(proto.instructions) - 1 or not isinstance(reg(a), vm.StaticTable):
                raise ValueError("configuration return not terminal literal table")
            return plain(reg(a))
        else:
            raise ValueError(f"configuration unsupported opcode {op} at {offset}")
    raise ValueError("configuration missing terminal return")


def _rows_by_native_id(table: dict) -> dict[int, dict]:
    return {
        row["id"]: row
        for row in table.values()
        if isinstance(row, dict) and type(row.get("id")) is int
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


class SkuldDataTests(unittest.TestCase):
    def test_contract_shape_and_canonical_data_hashes(self):
        contract_path = ROOT / CONTRACT_PATH
        self.assertEqual(
            _sha256(contract_path),
            "4f79cd55940f58e14ec128d1eef3c02133644e059aebb74b9e1266e406319ddd",
        )
        frozen = json.loads(contract_path.read_text(encoding="utf-8"))
        self.assertEqual(skuld.CONTRACT, frozen)
        self.assertEqual(skuld.CONTRACT["activity_id"], 321201)
        self.assertEqual(skuld.CONTRACT["parent_activity"], 321001)
        self.assertEqual(skuld.CONTRACT["marks"], list(range(1, 11)))
        self.assertEqual(len(skuld.CONTRACT["nodes"]), 36)
        self.assertEqual(len(skuld.CONTRACT["archives"]), 9)
        self.assertEqual(len(skuld.CONTRACT["limited_tasks"]), 25)
        self.assertEqual(Counter(row["type"] for row in skuld.CONTRACT["nodes"].values()), {1: 17, 2: 19})

        direct_battles = {
            row["param"] for row in skuld.CONTRACT["nodes"].values() if row["type"] == 1
        }
        puzzle_params = {
            row["param"] for row in skuld.CONTRACT["nodes"].values() if row["type"] == 2
        }
        self.assertEqual(len(direct_battles), 17)
        self.assertEqual(len(puzzle_params), 19)
        self.assertEqual(len(skuld.NATIVE_BATTLES), 30)
        self.assertEqual(skuld.NATIVE_BATTLE_IDS, frozenset(skuld.NATIVE_BATTLES))
        self.assertEqual(skuld.DIRECT_BATTLE_IDS, frozenset(direct_battles))
        self.assertEqual(skuld.PUZZLE_PARAMS, frozenset(puzzle_params))
        self.assertEqual(skuld.BATTLE_ROWS, skuld.NATIVE_BATTLES)
        self.assertIs(skuld.BATTLE_ROWS, skuld.NATIVE_BATTLES)
        self.assertEqual(skuld.ACTIVITIES, skuld.ACTIVITY_ROWS)
        self.assertIs(skuld.ACTIVITIES, skuld.ACTIVITY_ROWS)
        self.assertEqual(set(skuld.ACTIVITY_ROWS), {321001, 321201, 320041, 320042, 320043, 320044, 320045})
        self.assertEqual(set(skuld.POINT_REWARDS), set(range(32120101, 32120111)))
        self.assertEqual(skuld.LIMITED_TASK_IDS, frozenset(skuld.CONTRACT["limited_tasks"]))
        self.assertEqual(len(skuld.LIMITED_TASK_IDS), 25)
        self.assertEqual(skuld.RESIDENT_TASK_IDS, frozenset())

        data_document = {
            "CONTRACT": skuld.CONTRACT,
            "TASKS": skuld.TASKS,
            "NATIVE_BATTLES": skuld.NATIVE_BATTLES,
            "ACTIVITY_ROWS": skuld.ACTIVITY_ROWS,
            "POINT_REWARDS": skuld.POINT_REWARDS,
            "TRIAL_DATA": skuld.TRIAL_DATA,
        }
        self.assertEqual(skuld.CONTRACT_SHA256, _canonical_sha256(skuld.CONTRACT))
        self.assertEqual(skuld.TASKS_SHA256, _canonical_sha256(skuld.TASKS))
        self.assertEqual(skuld.NATIVE_BATTLES_SHA256, _canonical_sha256(skuld.NATIVE_BATTLES))
        self.assertEqual(skuld.ACTIVITY_ROWS_SHA256, _canonical_sha256(skuld.ACTIVITY_ROWS))
        self.assertEqual(skuld.POINT_REWARDS_SHA256, _canonical_sha256(skuld.POINT_REWARDS))
        self.assertEqual(skuld.TRIAL_DATA_SHA256, _canonical_sha256(skuld.TRIAL_DATA))
        self.assertEqual(skuld.DATA_SHA256, _canonical_sha256(data_document))
        self.assertEqual(skuld.DATA_SHA, skuld.DATA_SHA256)
        self.assertEqual(
            skuld.SOURCE_PINS_SHA256,
            _canonical_sha256({"files": skuld.SOURCE_PINS, "bundle": skuld.BUNDLE_EVIDENCE}),
        )

    def test_all_pins_bundle_and_static_manifests_match(self):
        self.assertEqual(set(skuld.SOURCE_PINS), EXPECTED_SOURCE_PATHS)
        for relative_path, expected_sha in skuld.SOURCE_PINS.items():
            with self.subTest(source=relative_path):
                self.assertEqual(_sha256(ROOT / relative_path), expected_sha)

        self.assertEqual(skuld.FIXED_CLIENT_BUNDLE_SHA256, FIXED_BUNDLE_SHA256)
        self.assertEqual(skuld.BUNDLE_EVIDENCE["sha256"], FIXED_BUNDLE_SHA256)
        self.assertEqual(skuld.BUNDLE_EVIDENCE["static_table_entry_limit"], 1_000_000)
        self.assertEqual(_sha256(Path(skuld.BUNDLE_EVIDENCE["path"])), FIXED_BUNDLE_SHA256)

        manifests = {
            STATIC_DIR: {
                "BattleSkuldStageCfg.lua": f"{STATIC_DIR}/BattleSkuldStageCfg.lua.bytes",
                "AssignmentCfg.lua": f"{STATIC_DIR}/AssignmentCfg.lua.bytes",
                "ActivityCfg.lua": f"{STATIC_DIR}/ActivityCfg.lua.bytes",
                "ActivityPointRewardCfg.lua": f"{STATIC_DIR}/ActivityPointRewardCfg.lua.bytes",
            },
            PUZZLE_DIR: {
                "SkuldPuzzleStageCfg.lua": f"{PUZZLE_DIR}/SkuldPuzzleStageCfg.lua.bytes",
            },
            TRIAL_DIR: {
                "HeroStandardSystemCfg.lua": f"{TRIAL_DIR}/HeroStandardSystemCfg.lua.bytes",
                "HeroCfg.lua": f"{TRIAL_DIR}/HeroCfg.lua.bytes",
                "GameLevelSetting.lua": f"{TRIAL_DIR}/GameLevelSetting.lua.bytes",
                "EquipCfg.lua": f"{TRIAL_DIR}/EquipCfg.lua.bytes",
                "EquipCfg2.lua": f"{TRIAL_DIR}/EquipCfg2.lua.bytes",
                "EquipSkillPoolCfg.lua": f"{TRIAL_DIR}/EquipSkillPoolCfg.lua.bytes",
                "EquipExpCfg.lua": f"{TRIAL_DIR}/EquipExpCfg.lua.bytes",
                "EquipSuitCfg.lua": f"{TRIAL_DIR}/EquipSuitCfg.lua.bytes",
                "EquipEffectCfg.lua": f"{TRIAL_DIR}/EquipEffectCfg.lua.bytes",
            },
        }
        extractor_sha = skuld.SOURCE_PINS["tools/research/extract_current_client_assets.py"]
        for directory, expected_assets in manifests.items():
            path = ROOT / directory / "manifest.json"
            manifest = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["source_sha256"], FIXED_BUNDLE_SHA256)
            self.assertEqual(manifest["tool_sha256"], extractor_sha)
            self.assertFalse(manifest["lua_executed"])
            self.assertFalse(manifest["client_started"])
            actual_assets = {row["name"]: row for row in manifest["assets"]}
            for asset_name, relative_path in expected_assets.items():
                row = actual_assets[asset_name]
                asset_path = ROOT / relative_path
                self.assertTrue(row["found"])
                self.assertEqual(row["sha256"], skuld.SOURCE_PINS[relative_path])
                self.assertEqual(row["bytes"], asset_path.stat().st_size)

    def test_native_battle_and_puzzle_rows_close_every_frozen_reference(self):
        battle_source = _rows_by_native_id(
            _static_table("BattleSkuldStageCfg.lua", f"{STATIC_DIR}/BattleSkuldStageCfg.lua.bytes")
        )
        expected_battle_ids = {int(battle_id) for battle_id in skuld.CONTRACT["battles"]}
        self.assertEqual(expected_battle_ids, set(skuld.NATIVE_BATTLES))
        self.assertEqual(
            skuld.NATIVE_BATTLES,
            {battle_id: battle_source[battle_id] for battle_id in sorted(expected_battle_ids)},
        )

        puzzle_source = _rows_by_native_id(
            _static_table("SkuldPuzzleStageCfg.lua", f"{PUZZLE_DIR}/SkuldPuzzleStageCfg.lua.bytes")
        )
        puzzle_refs = {
            row["param"] for row in skuld.CONTRACT["nodes"].values() if row["type"] == 2
        }
        self.assertEqual(puzzle_refs, set(puzzle_source))
        self.assertEqual(skuld.PUZZLE_PARAMS, frozenset(puzzle_refs))

        direct_battle_refs = {
            row["param"] for row in skuld.CONTRACT["nodes"].values() if row["type"] == 1
        }
        self.assertEqual(len(direct_battle_refs), 17)
        self.assertTrue(direct_battle_refs <= set(skuld.NATIVE_BATTLES))
        unreferenced = expected_battle_ids - direct_battle_refs
        self.assertEqual(skuld.UNREFERENCED_NATIVE_BATTLE_IDS, frozenset(unreferenced))
        self.assertEqual(
            unreferenced,
            {
                5240103, 5240107, 5240109, 5240110, 5240112, 5240113, 5240115,
                5240116, 5240118, 5240120, 5240122, 5240124, 5240127,
            },
        )

        self.assertEqual(Counter(row["type"] for row in skuld.NATIVE_BATTLES.values()), {602: 30})
        self.assertEqual(Counter(row["tag"] for row in skuld.NATIVE_BATTLES.values()), {2: 27, 0: 2, 1: 1})
        self.assertTrue(all(row["team_type"] == [1, -1] for row in skuld.NATIVE_BATTLES.values()))
        self.assertTrue(all("story" not in row and "reserve" not in row for row in skuld.NATIVE_BATTLES.values()))
        self.assertEqual(
            {battle_id: row["hero_list"] for battle_id, row in skuld.NATIVE_BATTLES.items() if row["hero_list"]},
            {
                5240102: [[1085, 220], [0, 1], [0, 1]],
                5240106: [[1085, 220], [0, 1], [0, 1]],
                5240126: [[1085, 108501], [1156, 218], [0, 1]],
            },
        )
        self.assertEqual(
            {battle_id: row["can_switch_restrict_hero_list"] for battle_id, row in skuld.NATIVE_BATTLES.items()
             if row["can_switch_restrict_hero_list"]},
            {5240102: [1, 0, 0], 5240106: [1, 0, 0]},
        )

    def test_task_activity_and_point_rows_are_complete_native_rows(self):
        assignment_source = _rows_by_native_id(
            _static_table("AssignmentCfg.lua", f"{STATIC_DIR}/AssignmentCfg.lua.bytes")
        )
        limited_ids = set(skuld.CONTRACT["limited_tasks"])
        self.assertEqual(set(skuld.TASKS), limited_ids)
        self.assertEqual(
            skuld.TASKS,
            {task_id: assignment_source[task_id] for task_id in sorted(limited_ids)},
        )
        condition_329001 = {
            row["id"] for row in assignment_source.values() if row.get("condition") == 329001
        }
        self.assertEqual(len(condition_329001), 21)
        self.assertTrue(condition_329001 <= limited_ids)
        self.assertEqual({task_id for task_id in limited_ids if skuld.TASKS[task_id]["condition"] == 501},
                         {40001021, 40001022, 40001023, 40001024})
        self.assertEqual(
            {task_id for task_id in limited_ids if skuld.TASKS[task_id]["condition"] == 329001},
            condition_329001,
        )
        self.assertEqual(
            skuld.TASKS[40005003]["source"],
            [16101, 321001, 321201],
        )
        self.assertEqual(skuld.TASKS[40005003]["activity_id"], 320048)
        self.assertTrue(all("progress" not in row and "claimed_ts" not in row for row in skuld.TASKS.values()))
        self.assertEqual(skuld.get_resident_tasks(), [])

        activity_source = _rows_by_native_id(
            _static_table("ActivityCfg.lua", f"{STATIC_DIR}/ActivityCfg.lua.bytes")
        )
        self.assertEqual(
            skuld.ACTIVITY_ROWS,
            {
                activity_id: activity_source[activity_id]
                for activity_id in (320041, 320042, 320043, 320044, 320045, 321001, 321201)
            },
        )
        self.assertIn(321201, skuld.ACTIVITY_ROWS[321001]["sub_activity_list"])
        self.assertEqual(skuld.ACTIVITY_ROWS[321201]["sub_activity_list"], [320041])
        self.assertEqual(skuld.ACTIVITY_ROWS[320041]["sub_activity_list"], [320042, 320043, 320044, 320045])
        self.assertEqual(
            {
                activity_id: (
                    skuld.ACTIVITY_ROWS[activity_id]["activity_template"],
                    skuld.ACTIVITY_ROWS[activity_id]["activity_theme"],
                    skuld.ACTIVITY_ROWS[activity_id]["name"],
                    skuld.ACTIVITY_ROWS[activity_id]["sub_activity_list"],
                )
                for activity_id in range(320041, 320046)
            },
            {
                320041: (4, 32, "诗蔻蒂限时任务", [320042, 320043, 320044, 320045]),
                320042: (4, 32, "诗蔻蒂-剧情关卡任务", {}),
                320043: (4, 32, "诗蔻蒂-挑战关卡任务", {}),
                320044: (4, 32, "诗蔻蒂-照片收集任务", {}),
                320045: (4, 32, "诗蔻蒂-当前进度任务", {}),
            },
        )

        point_source = _rows_by_native_id(
            _static_table("ActivityPointRewardCfg.lua", f"{STATIC_DIR}/ActivityPointRewardCfg.lua.bytes")
        )
        expected_points = {
            reward_id: row
            for reward_id, row in sorted(point_source.items())
            if row.get("activity_id") == 321201
        }
        self.assertEqual(len(expected_points), 10)
        self.assertEqual(skuld.POINT_REWARDS, expected_points)
        self.assertTrue(all(row["need_item_id"] == 76 for row in skuld.POINT_REWARDS.values()))
        self.assertTrue(all("need" in row and "reward_item_list" in row for row in skuld.POINT_REWARDS.values()))
        self.assertTrue(all("rewards" not in row for row in skuld.POINT_REWARDS.values()))

    def test_trial_data_is_the_static_standard_hero_equipment_and_level_closure(self):
        standard_source = _static_table("HeroStandardSystemCfg.lua", f"{TRIAL_DIR}/HeroStandardSystemCfg.lua.bytes")
        hero_source = _static_table("HeroCfg.lua", f"{TRIAL_DIR}/HeroCfg.lua.bytes")
        level_source = _static_table("GameLevelSetting.lua", f"{TRIAL_DIR}/GameLevelSetting.lua.bytes")
        equip_source = _static_table_expanded("EquipCfg.lua", f"{TRIAL_DIR}/EquipCfg.lua.bytes")
        equip_source2 = _static_table("EquipCfg2.lua", f"{TRIAL_DIR}/EquipCfg2.lua.bytes")
        pool_source = _static_table("EquipSkillPoolCfg.lua", f"{TRIAL_DIR}/EquipSkillPoolCfg.lua.bytes")
        exp_source = _static_table("EquipExpCfg.lua", f"{TRIAL_DIR}/EquipExpCfg.lua.bytes")

        standard_ids = (220, 108501, 218)
        expected_standards = {str(item): standard_source[str(item)] for item in standard_ids}
        self.assertEqual(skuld.TRIAL_DATA["standard"], expected_standards)
        self.assertEqual(skuld.TRIAL_DATA["standard"]["108501"]["equip_list"], {})
        self.assertEqual(skuld.TRIAL_DATA["standard"]["108501"]["equip_pool_list"], {})

        expected_heroes = {
            str(hero_id): {"avoid": hero_source[str(hero_id)]["avoid"], "skills": hero_source[str(hero_id)]["skills"]}
            for hero_id in (1085, 1156)
        }
        self.assertEqual(skuld.TRIAL_DATA["heroes"], expected_heroes)
        expected_levels = {
            str(level_id): {
                "hero_exp": level_source[str(level_id)]["hero_lv_exp_sum"],
                "weapon_exp": level_source[str(level_id)]["weapon_lv_exp_sum"],
            }
            for level_id in (60, 80)
        }
        self.assertEqual(skuld.TRIAL_DATA["levels"], expected_levels)

        equip_ids = sorted({
            prefab
            for row in expected_standards.values()
            if isinstance(row.get("equip_list"), list)
            for prefab in row["equip_list"]
        })
        expected_stars = {}
        for prefab in equip_ids:
            matches = [table[str(prefab)] for table in (equip_source, equip_source2) if str(prefab) in table]
            self.assertEqual(len(matches), 1)
            expected_stars[str(prefab)] = matches[0]["starlevel"]
        self.assertEqual(len(equip_ids), 12)
        self.assertEqual(skuld.TRIAL_DATA["equip_stars"], expected_stars)
        self.assertEqual(set(skuld.TRIAL_DATA["equip_stars"].values()), {5})

        pool_ids = sorted({
            pool_id
            for row in expected_standards.values()
            if isinstance(row.get("equip_pool_list"), list)
            for pair in row["equip_pool_list"]
            for pool_id in pair
        })
        expected_pools = {str(pool_id): pool_source[str(pool_id)]["skill_id"] for pool_id in pool_ids}
        self.assertEqual(len(pool_ids), 9)
        self.assertEqual(skuld.TRIAL_DATA["pools"], expected_pools)
        self.assertEqual(skuld.TRIAL_DATA["equip_exp_by_level"], {"60": exp_source["60"]})

    def test_trial_builder_outputs_encode_with_fixed_54003_schema(self):
        from v5_server.business import h08_chapter19_map
        from v5_server.network.codec import Codec

        schema_path = ROOT / SCHEMA_PATH
        schema_bytes = schema_path.read_bytes()
        codec = Codec(schema_bytes, hashlib.sha256(schema_bytes).hexdigest())
        expected_equip_counts = {220: 6, 108501: 0, 218: 6}
        for standard_id, equip_count in expected_equip_counts.items():
            with self.subTest(standard_id=standard_id):
                hero = h08_chapter19_map.trial_hero(standard_id, skuld.TRIAL_DATA)
                self.assertEqual(hero["hero_type"], 2)
                self.assertEqual(hero["hero_base_info"]["id"], standard_id)
                self.assertEqual(hero["hero_base_info"]["level"], 80)
                self.assertEqual(hero["hero_base_info"]["exp"], skuld.TRIAL_DATA["levels"]["80"]["hero_exp"])
                self.assertEqual(hero["hero_base_info"]["weapon"]["exp"], skuld.TRIAL_DATA["levels"]["60"]["weapon_exp"])
                self.assertEqual(len(hero["equip_list"]), equip_count)

                payload = _minimum(codec, "p54_pb.sc_54003")
                battle = payload["player_info"]["player_battle_info"]
                battle.update(channel=1, server=1, level=1, hero_list=[hero])
                self.assertTrue(codec.encode("p54_pb.sc_54003", payload))

    def test_getters_are_strict_and_return_detached_nested_values(self):
        getters = (
            skuld.get_node,
            skuld.get_task,
            skuld.get_native_battle,
            skuld.get_activity,
            skuld.get_point_reward,
            skuld.get_archive,
        )
        for getter in getters:
            for invalid in (True, "1", 1.0):
                with self.subTest(getter=getter.__name__, invalid=invalid):
                    with self.assertRaises(TypeError):
                        getter(invalid)
        self.assertIsNone(skuld.get_node(999999))
        self.assertIsNone(skuld.get_task(999999))
        self.assertIsNone(skuld.get_native_battle(999999))
        self.assertIsNone(skuld.get_activity(999999))
        self.assertIsNone(skuld.get_point_reward(999999))
        self.assertIsNone(skuld.get_archive(999999))

        node = skuld.get_node(1001)
        node["rewards"][0][0] = -1
        self.assertNotEqual(skuld.get_node(1001)["rewards"][0][0], -1)
        task = skuld.get_task(40001001)
        task["additional_parameter"].append(999)
        self.assertNotIn(999, skuld.get_task(40001001)["additional_parameter"])
        battle = skuld.get_native_battle(5240102)
        battle["hero_list"][0][0] = -1
        self.assertEqual(skuld.get_native_battle(5240102)["hero_list"][0][0], 1085)
        activity = skuld.get_activity(321001)
        activity["sub_activity_list"].append(999)
        self.assertNotIn(999, skuld.get_activity(321001)["sub_activity_list"])
        point = skuld.get_point_reward(32120101)
        point["reward_item_list"][0][0] = -1
        self.assertEqual(skuld.get_point_reward(32120101)["reward_item_list"][0][0], 1)
        trial = skuld.get_trial_data()
        trial["standard"]["220"]["equip_list"].append(999)
        self.assertNotIn(999, skuld.get_trial_data()["standard"]["220"]["equip_list"])
        battles = skuld.get_native_battles()
        battles[5240102]["hero_list"].clear()
        self.assertTrue(skuld.get_native_battles()[5240102]["hero_list"])

    def test_runtime_module_is_a_pure_in_memory_data_module(self):
        module_path = ROOT / "v5_server/business/h09_skuld_data.py"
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
