from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import unittest

from tools.research.current_config_tables import plain, read_constant_return
from v5_server.business import h09_core_verification_data as data


ROOT = Path(__file__).resolve().parents[2]
OLD_NATIVE = "qa/h07/newbie-core-producers-static-20261116"
NEW_NATIVE = "qa/resume-20261116/core-verification-native-static-20261117"
UPSTREAM = "qa/upstream-20261109/v5_server"
CHALLENGE_BATTLE_TABLES = {
    1: "BattleCoreVerificationClCfg",
    2: "BattleCoreVerificationCl2Cfg",
    3: "BattleCoreVerificationCl3Cfg",
    4: "BattleCoreVerificationCl4Cfg",
}
CHALLENGE_MODE_TABLES = {
    1: "CoreVerificationClMode1Cfg",
    2: "CoreVerificationClMode2Cfg",
    3: "CoreVerificationClMode3Cfg",
    4: "CoreVerificationClMode4Cfg",
}
AFFIX_REFERENCE_FIELDS = (
    "stage_com_affix",
    "stage_affix",
    "stage_buff",
    "stage_debuff",
    "stage_affix_buff",
    "stage_affix_debuff",
    "type_affix",
)
NPC_CANDIDATE_FIELDS = {
    "npc", "npc_id", "npc_ids", "monster_id", "monster_ids",
    "enemy", "enemies", "enemy_id", "enemy_ids", "npc_list", "monster_list",
}


def json_file(relative):
    return json.loads((ROOT / relative).read_text(encoding="utf-8"))


def native_table(directory, name):
    path = ROOT / directory / (name + ".lua.bytes")
    return plain(read_constant_return(name, path.read_bytes()))


def native_rows(directory, name, key_field="id"):
    table = native_table(directory, name)
    return {
        str(row[key_field]): row
        for row in table.values()
        if type(row) is dict and type(row.get(key_field)) is int
    }


def native_activity_pool_refs(value, refs):
    if isinstance(value, list):
        if value and all(isinstance(item, list) for item in value):
            for pair in value:
                if pair and type(pair[0]) is int and pair[0] > 0:
                    refs.add(pair[0])
                else:
                    native_activity_pool_refs(pair, refs)
            return
        for item in value:
            if type(item) is int and item > 0:
                refs.add(item)
            elif isinstance(item, (list, dict)):
                native_activity_pool_refs(item, refs)
    elif isinstance(value, dict):
        for item in value.values():
            native_activity_pool_refs(item, refs)


class CoreVerificationDataTests(unittest.TestCase):
    def test_data_and_rules_hashes_pin_the_bundle_manifests_and_inputs(self):
        self.assertEqual(data.DATA_SHA256, "409f2c13bf87412d153df5a7d3fc1a121eb111ec3c9ecac61424f250b574153e")
        self.assertEqual(data.RULES_SHA256, "e8156bde7848fb13ce82a355fe6e69f634914b5c4270912b7667bf2de5363bb4")
        self.assertEqual(
            data.BUNDLE_PATH,
            "D:/ag-local-lab/clients/5.3.1-307-321/AetherGazer_Data/StreamingAssets/Windows/f/9/f9468cd00564c3c98e4f819210760be1.ys",
        )
        self.assertEqual(
            data.BUNDLE_SHA256,
            "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
        )
        bundle = Path(data.BUNDLE_PATH)
        self.assertTrue(bundle.is_file())
        self.assertEqual(sha256(bundle.read_bytes()).hexdigest(), data.BUNDLE_SHA256)

        source_pins = data.get_source_pins()
        self.assertEqual(len(source_pins["files"]), 67)
        for relative, expected_hash in source_pins["files"].items():
            with self.subTest(source=relative):
                self.assertEqual(
                    sha256((ROOT / relative).read_bytes()).hexdigest(),
                    expected_hash,
                )

        inventory = data.get_source_inventory()
        for snapshot in inventory["native_manifests"].values():
            manifest = json_file(snapshot["path"])
            self.assertEqual(manifest["source_sha256"], data.BUNDLE_SHA256)
            self.assertIs(manifest["lua_executed"], False)
            self.assertIs(manifest["client_started"], False)
            self.assertEqual(snapshot["bundle_sha256"], data.BUNDLE_SHA256)
            manifest_rows = {
                row["name"].removesuffix(".lua"): row
                for row in manifest["assets"]
                if isinstance(row, dict) and isinstance(row.get("name"), str)
            }
            for asset_name in snapshot["asset_names_pinned"]:
                row = manifest_rows[asset_name]
                byte_path = Path(snapshot["path"]).parent / (asset_name + ".lua.bytes")
                trace_path = Path(snapshot["path"]).parent / (asset_name + ".lua.traces.json")
                self.assertIs(row["found"], True)
                self.assertEqual(row["sha256"], source_pins["files"][byte_path.as_posix()])
                self.assertIn(trace_path.as_posix(), source_pins["files"])

        catalog_path = ROOT / "qa/resume-20261117/core-verification-catalog-20261117.json"
        audit_path = ROOT / "qa/resume-20261117/core-verification-source-audit-20261117.json"
        self.assertEqual(sha256(catalog_path.read_bytes()).hexdigest(), data.DATA_SHA256)
        audit = json.loads(audit_path.read_text(encoding="ascii"))
        self.assertEqual(audit["data_sha256"], data.DATA_SHA256)
        self.assertEqual(audit["rules_sha256"], data.RULES_SHA256)
        self.assertIs(audit["bundle_sha256_verified_from_file"], True)
        self.assertEqual(audit["source_pins"]["files"], source_pins["files"])

    def test_all_ordinary_info_battle_reward_rows_and_type67_identity(self):
        info_rows = native_rows(OLD_NATIVE, "CoreVerificationInfoCfg")
        battle_rows = native_rows(OLD_NATIVE, "BattleCoreVerificationCfg")
        reward_rows = native_rows(NEW_NATIVE, "CoreVerificationRewardCfg")
        self.assertEqual(len(info_rows), 256)
        self.assertEqual(len(battle_rows), 32)
        self.assertEqual(len(reward_rows), 288)
        self.assertEqual(data.NORMAL_INFO_IDS, frozenset(map(int, info_rows)))
        self.assertEqual(data.NORMAL_BATTLE_STAGE_IDS, frozenset(map(int, battle_rows)))
        self.assertEqual(data.NORMAL_REWARD_IDS, frozenset(map(int, reward_rows)))

        infos_by_stage = defaultdict(list)
        rewards_by_join = defaultdict(list)
        for ident, expected in info_rows.items():
            numeric_id = int(ident)
            self.assertEqual(data.get_normal_info(numeric_id), expected)
            infos_by_stage[str(expected["stage_id"])].append(numeric_id)

            boss_type = expected["boss_type"]
            condition_base = {1: 113000, 2: 113010}[boss_type]
            condition = condition_base + expected["difficult"]
            reward_key = (expected["cycle"], boss_type, condition)
            reward_matches = [
                row for row in reward_rows.values()
                if (row["cycle"], row["reward_type"], row["condition"]) == reward_key
            ]
            self.assertEqual(len(reward_matches), 1)
            expected_reward = reward_matches[0]
            rewards_by_join[reward_key].append(expected_reward["id"])
            self.assertEqual(data.get_normal_reward_for_info(numeric_id), expected_reward)

            task = data.get_normal_task(numeric_id)
            self.assertEqual(task["type"], 67)
            self.assertEqual(task["dest"], expected["id"])
            self.assertEqual(task["stage_id"], expected["stage_id"])
            self.assertEqual(task["difficulty"], expected["difficult"])
            self.assertEqual(task["boss_type"], boss_type)
            self.assertIs(task["alpha_c495_candidate"], boss_type == 1)
            self.assertEqual(task["reward_row_id"], expected_reward["id"])
            self.assertEqual(task["reward"], expected_reward)
            self.assertEqual(data.get_normal_battle_stage(expected["stage_id"]), battle_rows[str(expected["stage_id"])])

        for ident, expected in battle_rows.items():
            stage_id = int(ident)
            self.assertEqual(data.get_normal_battle_stage(stage_id), expected)
            self.assertEqual(data.get_normal_battle_info_ids(stage_id), sorted(infos_by_stage.get(ident, [])))

        self.assertEqual(data.get_summary()["normal_info_reward_pairs"], 256)
        self.assertEqual(data.get_summary()["normal_info_stage_ids"], 25)
        self.assertEqual(
            set(data.get_summary()) >= {"normal_info_rows", "normal_battle_rows", "normal_reward_rows"},
            True,
        )
        self.assertEqual(
            data.get_source_inventory()["native_table_sources"]["ordinary_info"],
            OLD_NATIVE + "/CoreVerificationInfoCfg.lua.bytes",
        )
        self.assertEqual(
            data.get_source_inventory()["native_table_sources"]["ordinary_battle"],
            OLD_NATIVE + "/BattleCoreVerificationCfg.lua.bytes",
        )

        expected_unreferenced = sorted(set(battle_rows) - set(infos_by_stage), key=int)
        self.assertEqual(expected_unreferenced, [str(stage) for stage in range(3090012, 3090019)])
        audit = json_file("qa/resume-20261117/core-verification-source-audit-20261117.json")
        self.assertEqual(audit["normal_unreferenced_battle_ids"], list(range(3090012, 3090019)))

        for cycle in range(17):
            expected_cycle_rows = sorted(
                (row for row in reward_rows.values() if row["cycle"] == cycle),
                key=lambda row: row["id"],
            )
            self.assertEqual(data.get_normal_rewards_for_cycle(cycle), expected_cycle_rows)
        self.assertEqual(len(data.get_normal_rewards_for_cycle(0)), 32)
        for cycle in range(1, 17):
            self.assertEqual(len(data.get_normal_rewards_for_cycle(cycle)), 16)

    def test_native_reward_rows_preserve_conditions_and_output_identity(self):
        native_rewards = native_rows(NEW_NATIVE, "CoreVerificationRewardCfg")
        frozen_rewards = json_file(UPSTREAM + "/core_verification_rewards_complete.json")
        compat_catalog = json_file(UPSTREAM + "/core_verification_catalog.json")
        self.assertEqual(len(native_rewards), 288)

        for ident, expected in native_rewards.items():
            self.assertEqual(data.get_normal_reward(int(ident)), expected)
            complete = data.get_compatibility_reward(int(ident))
            self.assertEqual(complete, frozen_rewards[ident])
            for field in ("id", "cycle", "reward_type", "condition"):
                self.assertEqual(complete[field], expected[field])
            self.assertEqual(
                complete["rewards"],
                [{"id": item_id, "num": amount} for item_id, amount in expected["reward"]],
            )
            self.assertEqual(compat_catalog["rewards"][ident]["condition"], expected["condition"])
        self.assertEqual(
            data.get_compatibility_source("core_verification_rewards_complete.json"),
            frozen_rewards,
        )

    def test_all_native_challenge_modes_battles_rewards_conditions_and_affixes(self):
        expected_counts = {1: 15, 2: 9, 3: 8, 4: 24}
        challenge_catalog = json_file(UPSTREAM + "/core_verification_cl_catalog.json")
        ordinary_catalog = json_file(UPSTREAM + "/core_verification_catalog.json")
        mode4_catalog = json_file(UPSTREAM + "/core_mode4_rewards_cfg.json")
        self.assertEqual(dict(data.CHALLENGE_MODE_STAGE_COUNTS), expected_counts)

        for mode, expected_count in expected_counts.items():
            mode_rows = native_rows(NEW_NATIVE, CHALLENGE_MODE_TABLES[mode], "stage_id")
            battle_rows = native_rows(NEW_NATIVE, CHALLENGE_BATTLE_TABLES[mode])
            self.assertEqual(len(mode_rows), expected_count)
            self.assertEqual(set(mode_rows), set(battle_rows))
            self.assertEqual(data.CHALLENGE_MODE_STAGE_IDS[mode], frozenset(map(int, mode_rows)))
            for stage_key, native_mode in mode_rows.items():
                stage_id = int(stage_key)
                result = data.get_challenge_stage(mode, stage_id)
                self.assertEqual(result["native_mode"], native_mode)
                self.assertEqual(result["native_battle"], battle_rows[stage_key])
                self.assertEqual(
                    result["frozen_cl_projection"],
                    challenge_catalog[f"mode{mode}"][stage_key],
                )
                self.assertEqual(
                    result["frozen_catalog_projection"],
                    ordinary_catalog["modes"][f"mode{mode}"].get(stage_key),
                )
                expected_mode4_refs = []
                for profile_id, profile in mode4_catalog["profiles"].items():
                    for task_id, task in profile["tasks"].items():
                        if task.get("params") and task["params"][0] == stage_id:
                            expected_mode4_refs.append({
                                "profile_id": int(profile_id),
                                "task_id": int(task_id),
                                "definition": task,
                            })
                expected_mode4_refs.sort(key=lambda row: (row["profile_id"], row["task_id"]))
                self.assertEqual(result["mode4_reward_refs"], expected_mode4_refs)

        challenge_rewards = native_rows(NEW_NATIVE, "CoreVerificationClRewardCfg", "task_id")
        self.assertEqual(len(challenge_rewards), 124)
        for ident, expected in challenge_rewards.items():
            self.assertEqual(data.get_challenge_reward(int(ident)), expected)
            self.assertIsInstance(expected["condition"], int)
            self.assertIsInstance(expected["reward"], list)
            for item_id, amount in expected["reward"]:
                self.assertIsInstance(item_id, int)
                self.assertIsInstance(amount, int)

        challenge_badges = native_rows(NEW_NATIVE, "CoreVerificationClBadgeCfg")
        self.assertEqual(len(challenge_badges), 80)
        for ident, expected in challenge_badges.items():
            self.assertEqual(data.get_challenge_badge(int(ident)), expected)

        referenced_pool_ids = set()
        for mode, mode_name in CHALLENGE_MODE_TABLES.items():
            mode_rows = native_rows(NEW_NATIVE, mode_name, "stage_id")
            for row in mode_rows.values():
                for field in AFFIX_REFERENCE_FIELDS:
                    native_activity_pool_refs(row.get(field), referenced_pool_ids)
        self.assertEqual(referenced_pool_ids, set(data.AFFIX_POOL_IDS))
        for pool_id in referenced_pool_ids:
            pool_row = data.get_activity_affix_pool(pool_id)
            self.assertEqual(pool_row, native_rows(NEW_NATIVE, "ActivityAffixPoolCfg")[str(pool_id)])
            affix_type_id = pool_row["affix"][0]
            self.assertEqual(data.get_affix_type(affix_type_id), native_rows(NEW_NATIVE, "AffixTypeCfg")[str(affix_type_id)])

        normal_infos = native_rows(OLD_NATIVE, "CoreVerificationInfoCfg")
        info_affix_ids = {
            item[0]
            for row in normal_infos.values()
            for item in row.get("affix_type", [])
            if isinstance(item, list) and item and type(item[0]) is int
        }
        self.assertEqual(info_affix_ids, set(data.NORMAL_INFO_AFFIX_TYPE_IDS))
        native_affixes = native_rows(NEW_NATIVE, "AffixTypeCfg")
        for affix_id in info_affix_ids:
            self.assertEqual(data.get_affix_type(affix_id), native_affixes[str(affix_id)])
        self.assertEqual(len(data.AFFIX_POOL_IDS), 141)
        self.assertEqual(len(data.AFFIX_TYPE_IDS), 153)
        self.assertEqual(
            data.get_compatibility_source("core_verification_affix_custom.json"),
            json_file(UPSTREAM + "/core_verification_affix_custom.json"),
        )

        for profile_id, profile in mode4_catalog["profiles"].items():
            self.assertEqual(data.get_mode4_profile(int(profile_id)), profile)
            for task_id, task in profile["tasks"].items():
                self.assertEqual(data.get_mode4_task(int(profile_id), int(task_id)), task)
                self.assertIn(task["condition_type"], (11304, 11307))
        self.assertEqual(
            data.get_compatibility_source("core_mode4_rewards_cfg.json"),
            mode4_catalog,
        )

        battle_sources = [native_rows(OLD_NATIVE, "BattleCoreVerificationCfg")]
        battle_sources.extend(
            native_rows(NEW_NATIVE, CHALLENGE_BATTLE_TABLES[mode])
            for mode in range(1, 5)
        )
        battle_rows = [
            row for rows in battle_sources for row in rows.values()
        ]
        npc_audit = data.get_npc_reference_audit()
        self.assertEqual(npc_audit["native_battle_row_count"], 88)
        self.assertEqual(npc_audit["monster_level_rows"], 88)
        self.assertEqual(npc_audit["direct_npc_id_fields_present"], [])
        self.assertEqual(npc_audit["direct_npc_ids"], [])
        for row in battle_rows:
            self.assertIn("monster_level", row)
            self.assertFalse(NPC_CANDIDATE_FIELDS.intersection(key.casefold() for key in row))

        activity_rows = native_rows(NEW_NATIVE, "ActivityCfg")
        self.assertLessEqual(data.ACTIVITY_IDS, set(map(int, activity_rows)))
        for activity_id in data.ACTIVITY_IDS:
            self.assertEqual(data.get_activity(activity_id), activity_rows[str(activity_id)])
        self.assertEqual(data.get_activity(3539501), activity_rows["3539501"])
        self.assertEqual(data.get_activity(4443501), activity_rows["4443501"])

    def test_native_and_frozen_compatibility_views_remain_distinct(self):
        catalog = json_file(UPSTREAM + "/core_verification_catalog.json")
        cl_catalog = json_file(UPSTREAM + "/core_verification_cl_catalog.json")
        compat_normal_rewards = json_file(UPSTREAM + "/core_verification_rewards_complete.json")
        self.assertEqual(
            data.get_compatibility_source("core_verification_catalog.json"),
            catalog,
        )
        self.assertEqual(
            data.get_compatibility_source("core_verification_cl_catalog.json"),
            cl_catalog,
        )

        native_info = native_rows(OLD_NATIVE, "CoreVerificationInfoCfg")
        shape_differences = Counter()
        for ident, native in native_info.items():
            compat = data.get_compatibility_info(int(ident))
            self.assertEqual(compat, next(
                row for row in catalog["cycle_info"].values()
                if type(row.get("id")) is int and row["id"] == int(ident)
            ))
            self.assertEqual(native["id"], compat["id"])
            for field, value in compat.items():
                if native.get(field) == value:
                    continue
                self.assertIn(field, ("affix_type", "recommend"))
                self.assertEqual(native.get(field), {})
                self.assertEqual(value, [])
                shape_differences[field] += 1
        self.assertEqual(dict(shape_differences), {"affix_type": 64, "recommend": 64})

        native_rewards = native_rows(NEW_NATIVE, "CoreVerificationRewardCfg")
        self.assertEqual(set(native_rewards), set(compat_normal_rewards))
        for ident, native in native_rewards.items():
            compat = compat_normal_rewards[ident]
            self.assertEqual(native["condition"], compat["condition"])
            self.assertEqual(
                [{"id": item_id, "num": amount} for item_id, amount in native["reward"]],
                compat["rewards"],
            )

        native_cl_rewards = native_rows(NEW_NATIVE, "CoreVerificationClRewardCfg", "task_id")
        compat_cl_reward_ids = {key for key in cl_catalog["rewards"] if str(key).isdigit()}
        shared_reward_ids = set(native_cl_rewards) & compat_cl_reward_ids
        self.assertEqual((len(shared_reward_ids), len(set(native_cl_rewards) - compat_cl_reward_ids),
                          len(compat_cl_reward_ids - set(native_cl_rewards))), (100, 24, 2))
        for ident in shared_reward_ids:
            native = native_cl_rewards[ident]
            compat = cl_catalog["rewards"][ident]
            self.assertEqual(native["activity_id"], compat["activity_id"])
            self.assertEqual(native["reward_type"], compat["reward_type"])
            self.assertEqual(native["condition"], compat["condition"])
            self.assertEqual(
                [{"id": item_id, "num": amount} for item_id, amount in native["reward"]],
                compat["rewards"],
            )

        native_badges = native_rows(NEW_NATIVE, "CoreVerificationClBadgeCfg")
        compat_badge_ids = {key for key in cl_catalog["badges"] if str(key).isdigit()}
        shared_badge_ids = set(native_badges) & compat_badge_ids
        self.assertEqual((len(shared_badge_ids), len(set(native_badges) - compat_badge_ids),
                          len(compat_badge_ids - set(native_badges))), (60, 20, 4))
        for ident in shared_badge_ids:
            native = native_badges[ident]
            compat = cl_catalog["badges"][ident]
            self.assertEqual(native["activity_id"], compat["activity_id"])
            self.assertEqual(native["set_id"], compat["set_id"])
            self.assertEqual(native["unlock_condition"], compat["condition"])

        for mode in range(1, 5):
            native_ids = set(native_rows(NEW_NATIVE, CHALLENGE_MODE_TABLES[mode], "stage_id"))
            compat_mode = cl_catalog[f"mode{mode}"]
            attached_ids = {
                stage_id for stage_id in native_ids if stage_id in compat_mode
            }
            self.assertEqual(attached_ids, native_ids)
            placeholders = data.get_source_inventory()
            self.assertIn("native_manifests", placeholders)
            stored_placeholders = json.loads(
                (ROOT / "qa/resume-20261117/core-verification-catalog-20261117.json")
                .read_text(encoding="ascii")
            )["challenge"]["frozen_cl_placeholders"][str(mode)]
            self.assertEqual(
                stored_placeholders,
                {
                    key: row for key, row in compat_mode.items()
                    if not (str(key).isdigit() and str(key) in native_ids)
                },
            )
            self.assertEqual(len(stored_placeholders), 2)

    def test_getters_are_detached_strict_and_keep_unknown_ids_unknown(self):
        info = data.get_normal_info(1101)
        info["affix_type"][0][0] = -1
        self.assertEqual(data.get_normal_info(1101)["affix_type"][0][0], 421)

        battle = data.get_normal_battle_stage(3090001)
        battle["team_type"][0] = -1
        self.assertNotEqual(data.get_normal_battle_stage(3090001)["team_type"][0], -1)

        reward = data.get_normal_reward(11001)
        reward["reward"][0][0] = -1
        self.assertNotEqual(data.get_normal_reward(11001)["reward"][0][0], -1)

        cycle_rows = data.get_normal_rewards_for_cycle(1)
        cycle_rows[0]["reward"][0][0] = -1
        self.assertNotEqual(data.get_normal_rewards_for_cycle(1)[0]["reward"][0][0], -1)

        stage = data.get_challenge_stage(1, 3092001)
        stage["native_mode"]["stage_buff"][0][0] = -1
        stage["native_battle"]["attribute_factor"][0] = -1
        again = data.get_challenge_stage(1, 3092001)
        self.assertNotEqual(again["native_mode"]["stage_buff"][0][0], -1)
        self.assertNotEqual(again["native_battle"]["attribute_factor"][0], -1)

        challenge_reward = data.get_challenge_reward(40301)
        challenge_reward["reward"][0][0] = -1
        self.assertNotEqual(data.get_challenge_reward(40301)["reward"][0][0], -1)

        badge = data.get_challenge_badge(40302)
        badge["name"] = "mutated"
        self.assertNotEqual(data.get_challenge_badge(40302)["name"], "mutated")

        pool = data.get_activity_affix_pool(720510)
        pool["affix"][0] = -1
        self.assertNotEqual(data.get_activity_affix_pool(720510)["affix"][0], -1)

        affix = data.get_affix_type(421)
        affix["description"][0] = -1
        self.assertNotEqual(data.get_affix_type(421)["description"][0], -1)

        activity = data.get_activity(3539501)
        activity["name"] = "mutated"
        self.assertNotEqual(data.get_activity(3539501)["name"], "mutated")

        mode4_task = data.get_mode4_task(229, 50209)
        mode4_task["params"][0] = -1
        self.assertEqual(data.get_mode4_task(229, 50209)["params"], [3092111])

        compatibility = data.get_compatibility_source("core_verification_catalog.json")
        compatibility["cycle_info"]["1101"]["stage_id"] = -1
        self.assertEqual(data.get_compatibility_info(1101)["stage_id"], 3090008)

        compat_reward = data.get_compatibility_reward(11001)
        compat_reward["rewards"][0]["id"] = -1
        self.assertNotEqual(data.get_compatibility_reward(11001)["rewards"][0]["id"], -1)

        rules = data.get_rules()
        rules["challenge"]["mode_stage_counts"]["1"] = 0
        self.assertEqual(data.get_rules()["challenge"]["mode_stage_counts"]["1"], 15)

        pins = data.get_source_pins()
        pins["files"].clear()
        self.assertTrue(data.get_source_pins()["files"])

        summary = data.get_summary()
        summary["normal_info_rows"] = 0
        self.assertEqual(data.get_summary()["normal_info_rows"], 256)

        for getter in (
            data.get_normal_info,
            data.get_normal_battle_stage,
            data.get_normal_battle_info_ids,
            data.get_normal_reward,
            data.get_normal_reward_for_info,
            data.get_normal_task,
            data.get_challenge_reward,
            data.get_challenge_badge,
            data.get_activity_affix_pool,
            data.get_affix_type,
            data.get_activity,
            data.get_compatibility_info,
            data.get_compatibility_reward,
            data.get_mode4_profile,
        ):
            for invalid in (True, "1101", 1101.0, None):
                with self.subTest(getter=getter.__name__, invalid=invalid):
                    with self.assertRaises(TypeError):
                        getter(invalid)
        for invalid in (True, "1", 1.0, None):
            with self.subTest(mode=invalid):
                with self.assertRaises(TypeError):
                    data.get_challenge_stage(invalid, 3092001)
            with self.subTest(stage=invalid):
                with self.assertRaises(TypeError):
                    data.get_challenge_stage(1, invalid)
            with self.subTest(cycle=invalid):
                with self.assertRaises(TypeError):
                    data.get_normal_rewards_for_cycle(invalid)
            with self.subTest(mode4_profile=invalid):
                with self.assertRaises(TypeError):
                    data.get_mode4_task(invalid, 50209)
            with self.subTest(mode4_task=invalid):
                with self.assertRaises(TypeError):
                    data.get_mode4_task(229, invalid)
        with self.assertRaises(TypeError):
            data.get_compatibility_source(1)

        self.assertIsNone(data.get_normal_info(999999))
        self.assertIsNone(data.get_normal_battle_stage(999999))
        self.assertIsNone(data.get_normal_battle_info_ids(999999))
        self.assertIsNone(data.get_normal_reward(999999))
        self.assertIsNone(data.get_normal_reward_for_info(999999))
        self.assertIsNone(data.get_normal_task(999999))
        self.assertIsNone(data.get_challenge_stage(1, 999999))
        self.assertIsNone(data.get_challenge_stage(9, 3092001))
        self.assertIsNone(data.get_challenge_reward(999999))
        self.assertIsNone(data.get_challenge_badge(999999))
        self.assertIsNone(data.get_activity_affix_pool(999999))
        self.assertIsNone(data.get_affix_type(999999))
        self.assertIsNone(data.get_activity(999999))
        self.assertIsNone(data.get_compatibility_info(999999))
        self.assertIsNone(data.get_compatibility_reward(999999))
        self.assertIsNone(data.get_mode4_profile(999999))
        self.assertIsNone(data.get_mode4_task(229, 999999))
        self.assertIsNone(data.get_normal_rewards_for_cycle(99))
        self.assertIsNone(data.get_compatibility_source("missing.json"))


if __name__ == "__main__":
    unittest.main()
