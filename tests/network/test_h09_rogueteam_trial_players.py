"""Static RogueTeam NPC trial hero builders and p54 Codec contract."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import inspect
import unittest

from v5_server.business import h06_session
from v5_server.business import h09_rogueteam_trial_rules as trials
from v5_server.network.codec import Codec


ROOT = Path(__file__).resolve().parents[2]
PLAYER_ID = 1001
TRIAL_IDS_IN_CONFIG_ORDER = (3061049, 3061055, 3061138, 3061061)


class RogueTeamTrialPlayerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(
            (ROOT / "v5_server/artifacts/app307-resource321-static/schema.json").read_bytes(),
            h06_session.SCHEMA_SHA256,
        )

    def _expected_exclusive_skills(self, standard):
        result = []
        for slot_id, (skill_ids, levels) in enumerate(zip(
                standard["equip_exclusive_id_list"], standard["equip_exclusive_lv_list"]), 1):
            result.append({
                "slot_id": slot_id,
                "skill_list": [
                    {"skill_id": skill_id, "skill_level": level}
                    for skill_id, level in zip(skill_ids, levels)
                ],
                "talent_points": sum(levels),
            })
        return result

    def _expected_equips(self, standard_id):
        standard = trials.DATA["standard"][standard_id]
        hero_id = trials.TRIAL_STANDARD_TO_HERO[standard_id]
        exp = trials.DATA["equip_exp_by_level"][standard["equip_lv"]]["exp_sum_5"]
        expected = []
        for index, (prefab_id, pool_ids) in enumerate(zip(
                standard["equip_list"], standard["equip_pool_list"])):
            expected.append({
                "equip_id": standard_id * 100 + index + 1,
                "prefab_id": prefab_id,
                "exp": exp,
                "hero_id": hero_id,
                "is_lock": True,
                "now_break_level": standard["break_lv"] - 1,
                "enchant_slot_list": [
                    {
                        "id": slot_id,
                        "effect_list": [
                            {"id": effect_id, "level": level}
                            for effect_id, level in trials.DATA["pools"][pool_id]
                        ],
                    }
                    for slot_id, pool_id in enumerate(pool_ids, 1)
                ],
                "race": hero_id,
            })
        return expected

    def _assert_full_trial_hero(self, standard_id, hero):
        standard = trials.DATA["standard"][standard_id]
        hero_id = trials.TRIAL_STANDARD_TO_HERO[standard_id]
        hero_config = trials.DATA["heroes"][hero_id]
        base = hero["hero_base_info"]

        self.assertEqual((base["id"], base["level"], base["star"]),
                         (standard_id, 80, 400))
        self.assertEqual(base["exp"], trials.DATA["levels"][80]["hero_exp"])
        self.assertEqual(base["skill"], [
            {"skill_id": skill_id,
             "skill_level": 1 if skill_id in hero_config["avoid"] else 35}
            for skill_id in hero_config["skills"]
        ])
        self.assertEqual(base["weapon"], {
            "exp": trials.DATA["levels"][60]["weapon_exp"],
            "breakthrough": standard["weapon_break"],
            "servant_uid": 0,
        })
        self.assertEqual(base["servant"], {
            "id": standard["weapon_key"], "stage": standard["weapon_stage"],
        })
        self.assertEqual(base["using_astrolabe"], standard["astrolabe_id"])
        self.assertEqual(base["unlock_astrolabe"], standard["astrolabe_id"])
        self.assertEqual((base["using_skin"], base["battle_using_skin"]),
                         (standard["skin_id"], standard["skin_id"]))
        self.assertEqual(base["break_level"], standard["hero_break"])
        self.assertEqual(base["weapon_module_level"], standard["weapon_module_level"])
        self.assertEqual(base["skill_intensify_attribute_list"], [])
        self.assertEqual(base["exclusive_skill_list"], self._expected_exclusive_skills(standard))
        self.assertTrue(all(slot["talent_points"] == sum(
            row["skill_level"] for row in slot["skill_list"])
            for slot in base["exclusive_skill_list"]))
        self.assertEqual(hero["hero_type"], 2)
        self.assertEqual(len(hero["equip_list"]), 6)
        self.assertEqual(hero["equip_list"], self._expected_equips(standard_id))

    def test_allowlist_matches_the_four_configured_trial_standard_ids_in_order(self):
        self.assertEqual(tuple(trials.TRIAL_STANDARD_TO_HERO), TRIAL_IDS_IN_CONFIG_ORDER)
        self.assertEqual(trials.TRIAL_STANDARD_TO_HERO, {
            3061049: 1049,
            3061055: 1055,
            3061138: 1138,
            3061061: 1061,
        })
        self.assertEqual(set(trials.DATA["standard"]), set(TRIAL_IDS_IN_CONFIG_ORDER))
        self.assertEqual(set(trials.DATA["heroes"]), {1049, 1055, 1138, 1061})

    def test_actual_codec_accepts_entry_ack_and_player_info_for_each_npc(self):
        # 54031 is the entry ACK; the fixed schema carries player_info in 54003.
        ack_wire = self.codec.encode("p54_pb.sc_54031", {"result": 0})
        self.assertEqual(self.codec.decode("p54_pb.sc_54031", ack_wire), {"result": 0})

        for standard_id in TRIAL_IDS_IN_CONFIG_ORDER:
            with self.subTest(standard_id=standard_id):
                hero = trials.trial_hero(standard_id)
                self._assert_full_trial_hero(standard_id, hero)
                response = {"player_info": {
                    "player_id": PLAYER_ID,
                    "player_battle_info": {
                        "channel": 12,
                        "server": 34,
                        "level": 46,
                        "hero_list": [hero],
                    },
                }}
                wire = self.codec.encode("p54_pb.sc_54003", response)
                decoded = self.codec.decode("p54_pb.sc_54003", wire)
                info = decoded["player_info"]["player_battle_info"]
                self.assertEqual(decoded["player_info"]["player_id"], PLAYER_ID)
                self.assertEqual((info["channel"], info["server"], info["level"]), (12, 34, 46))
                self.assertEqual(len(info["hero_list"]), 1)
                self.assertEqual(info["hero_list"][0]["hero_base_info"]["id"], standard_id)
                self.assertEqual(len(info["hero_list"][0]["equip_list"]), 6)
                decoded_hero = deepcopy(info["hero_list"][0])
                decoded_hero["hero_base_info"].setdefault("skill_intensify_attribute_list", [])
                self._assert_full_trial_hero(standard_id, decoded_hero)

    def test_trial_hero_is_deeply_isolated_and_does_not_change_owned_data(self):
        owned = {"hero_list": [{"hero_id": 1049, "hero_type": 1, "equip_list": [77]}]}
        owned_before = deepcopy(owned)
        data_before = deepcopy(trials.DATA)
        expected = trials.trial_hero(3061049)
        first = trials.trial_hero(3061049)
        first["hero_base_info"]["skill"][0]["skill_level"] = 999
        first["hero_base_info"]["exclusive_skill_list"][0]["skill_list"][0]["skill_level"] = 999
        first["equip_list"][0]["enchant_slot_list"][0]["effect_list"][0]["level"] = 999
        first["equip_list"].clear()

        self.assertEqual(trials.trial_hero(3061049), expected)
        self.assertEqual(trials.DATA, data_before)
        self.assertEqual(owned, owned_before)
        self.assertEqual(tuple(inspect.signature(trials.trial_hero).parameters), ("standard_id",))

    def test_only_exact_builtin_int_standard_ids_are_accepted(self):
        for bad_id in (True, False, 1049, 1055, 1138, 1061, 3061001, "3061049", 3061049.0, None):
            with self.subTest(standard_id=bad_id), self.assertRaises(ValueError):
                trials.trial_hero(bad_id)

    def test_rules_hash_covers_the_static_data_and_provenance_document(self):
        expected = sha256(json.dumps(
            trials.RULES_DOCUMENT,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("ascii")).hexdigest()
        self.assertEqual(trials.RULES_SHA256, expected)
        self.assertEqual(trials.RULES_DOCUMENT["data"], trials.DATA)
        self.assertEqual(trials.SOURCE_PINS["trial_system_export"]["sha256"],
                         "28f72cbf97196bc9300addcc0943472dba4421dca5ef5dba1bb0749d35a7535e")


if __name__ == "__main__":
    unittest.main()
