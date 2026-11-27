"""Teaching NPC player fixtures, pinned catalog closure, and real p54 Codec."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h08_battle_player
from v5_server.business import h09_teaching_data
from v5_server.business import h09_teaching_player as player
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec


SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
PINNED_DATA_SHA256 = "fa21fe2629c300ad429979c5a2d69a3f59b38c3d3b2c7228a68a4dc1624d133c"
PLAYER_ID = 9_000_001
CHANNEL = 1
SERVER = 1


def _common(stage_id):
    stage = h09_teaching_data.get_stage(stage_id)
    refs = sorted(stage["npc_refs"], key=lambda row: row["slot"])
    return {
        "dest": stage_id,
        "type": stage["type"],
        "activity_id": 0,
        "battle_times": 1,
        "index": 0,
        "battle_vs": 305,
        "cooperate_unique_skill_id": stage["native"].get("combo_skill_id", 0),
        "cooperate_unique_skill_level": 1,
        "hero_list": [
            {"hero_id": row["standard_system_id"], "hero_type": 2, "owner_id": 0}
            for row in refs
        ],
        "mimir_info": [{"mimir_id": 0, "hero_id": 0}],
        "opts": [],
    }


def _entry_values(level=5):
    return {12009: {"user_level": level}}


class TeachingPlayerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = h09_teaching_data.get_catalog()
        cls.stage_ids = tuple(sorted(h09_teaching_data.STAGE_IDS))
        cls.member_ids = tuple(
            stage_id for stage_id in cls.stage_ids
            if h09_teaching_data.get_stage(stage_id)["chapter_membership"]["status"] == "member"
        )
        cls.codec = Codec(SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def test_fixed_source_and_all_native_cards_match_config_closure(self):
        self.assertEqual(h09_teaching_data.DATA_SHA256, PINNED_DATA_SHA256)
        self.assertEqual(player.SOURCE_DATA_SHA256, PINNED_DATA_SHA256)
        self.assertEqual(len(self.stage_ids), 96)
        self.assertEqual(len(self.member_ids), 95)
        self.assertEqual(len(self.catalog["npc_references"]), 103)
        self.assertEqual(len(h09_teaching_data.NPC_IDS), 84)
        combo_rows = {}
        for stage_id in self.stage_ids:
            combo_id = h09_teaching_data.get_stage(stage_id)["native"].get("combo_skill_id", 0)
            if combo_id:
                combo_rows[stage_id] = combo_id
        self.assertEqual(combo_rows, {4020007: 2})
        self.assertEqual(player.MIN_ENTRY_USER_LEVEL,
                         h09_teaching_data.get_chapter_client(402)["level"])
        self.assertEqual(player.MIN_ENTRY_USER_LEVEL, 5)
        self.assertEqual(player.MAX_ENTRY_USER_LEVEL, 100)

        ref_count = 0
        seen_standard_ids = set()
        for stage_id in self.stage_ids:
            stage = h09_teaching_data.get_stage(stage_id)
            refs = sorted(stage["npc_refs"], key=lambda row: row["slot"])
            cards = player.native_cards(stage_id)
            self.assertEqual(len(cards), len(refs), stage_id)
            ref_count += len(refs)
            for ref, card in zip(refs, cards):
                npc = h09_teaching_data.get_npc(ref["standard_system_id"])
                standard = npc["standard_system"]
                hero = npc["hero_cfg"]
                base = card["hero_base_info"]
                seen_standard_ids.add(standard["id"])

                self.assertEqual(base["id"], standard["id"])
                self.assertEqual(base["level"], standard["hero_lv"])
                self.assertEqual(base["star"], standard["star_lv"])
                self.assertEqual(base["exp"], npc["hero_level_row"]["hero_exp"])
                expected_skills = [
                    {"skill_id": skill_id,
                     "skill_level": 1 if skill_id in hero["avoid"] else standard["skill_lv"]}
                    for skill_id in hero["skills"] if skill_id
                ]
                self.assertEqual(base["skill"], expected_skills)
                self.assertEqual(base["weapon"], {
                    "exp": npc["weapon_level_row"]["weapon_exp"],
                    "breakthrough": standard["weapon_break"],
                    "servant_uid": 0,
                })
                self.assertEqual(base["servant"], {
                    "id": standard["weapon_key"], "stage": standard["weapon_stage"]})
                self.assertEqual(base["using_astrolabe"], list(standard["astrolabe_id"]))
                self.assertEqual(base["unlock_astrolabe"], list(standard["astrolabe_id"]))
                self.assertEqual(base["using_skin"], standard["skin_id"])
                self.assertEqual(base["battle_using_skin"], standard["skin_id"])
                self.assertEqual(base["break_level"], standard["hero_break"])
                self.assertEqual(base["weapon_module_level"], standard["weapon_module_level"])
                self.assertEqual(base["skill_intensify_attribute_list"], [
                    {"index": index, "level": level}
                    for index, level in enumerate(standard["skill_element"], 1) if level
                ])
                self.assertEqual(card["hero_type"], 2)
                self.assertEqual(card["equip_list"], [])
                self.assertEqual(card["dorm_level"], 0)
                self.assertEqual(card["main_damage_type"], 0)

        self.assertEqual(ref_count, 103)
        self.assertEqual(seen_standard_ids, set(h09_teaching_data.NPC_IDS))

        orphan_cards = player.native_cards(6020304)
        self.assertEqual(len(orphan_cards), 2)
        self.assertEqual(h09_teaching_data.get_stage(6020304)["chapter_membership"]["chapter_ids"], [])
        self.assertIsNone(player.native_cards(9999999))
        with self.assertRaises(TypeError):
            player.native_cards(True)

    def test_all_real_chapter_members_round_trip_through_sc54003(self):
        self.assertEqual(len(self.member_ids), 95)
        for stage_id in self.member_ids:
            with self.subTest(stage_id=stage_id):
                common = _common(stage_id)
                request = {
                    "common_info": common,
                    "is_restarted_battle": 0,
                }
                request_wire = self.codec.encode("p54_pb.cs_54030", request)
                decoded_request = self.codec.decode("p54_pb.cs_54030", request_wire)
                self.assertEqual(
                    self.codec.encode("p54_pb.cs_54030", decoded_request), request_wire)
                decoded_common = decoded_request["common_info"]
                self.assertNotIn("opts", decoded_common)
                body = player.build_player(
                    _entry_values(), decoded_common, PLAYER_ID, CHANNEL, SERVER)
                wire = self.codec.encode("p54_pb.sc_54003", body)
                decoded = self.codec.decode("p54_pb.sc_54003", wire)
                self.assertEqual(self.codec.encode("p54_pb.sc_54003", decoded), wire)
                battle = decoded["player_info"]["player_battle_info"]
                self.assertEqual(decoded["player_info"]["player_id"], PLAYER_ID)
                self.assertEqual((battle["channel"], battle["server"], battle["level"]),
                                 (CHANNEL, SERVER, 5))
                self.assertEqual(
                    [card["hero_base_info"]["id"] for card in battle["hero_list"]],
                    [row["hero_id"] for row in decoded_common["hero_list"]])

    def test_combo_slots_level_policy_and_no_owned_hero_substitution(self):
        stage_id = 4020007
        stage = h09_teaching_data.get_stage(stage_id)
        self.assertEqual(stage["native"]["combo_skill_id"], 2)
        request = {
            "common_info": _common(stage_id),
            "is_restarted_battle": 0,
        }
        request_wire = self.codec.encode("p54_pb.cs_54030", request)
        decoded_request = self.codec.decode("p54_pb.cs_54030", request_wire)
        common = decoded_request["common_info"]
        self.assertNotIn("opts", common)
        self.assertEqual(common["hero_list"], [
            {"hero_id": 108401, "hero_type": 2, "owner_id": 0},
            {"hero_id": 101101, "hero_type": 2, "owner_id": 0},
        ])
        self.assertEqual(common["cooperate_unique_skill_id"], 2)
        self.assertEqual(common["cooperate_unique_skill_level"], 1)

        values = _entry_values(5)
        values[14009] = {"hero_info_list": [{"hero_base_info": {"id": 1084}}]}
        values_before = deepcopy(values)
        common_before = deepcopy(common)
        body = player.build_player(values, common, PLAYER_ID, CHANNEL, SERVER)
        cards = body["player_info"]["player_battle_info"]["hero_list"]
        self.assertEqual([row["hero_base_info"]["id"] for row in cards], [108401, 101101])
        self.assertEqual(cards, player.native_cards(stage_id))
        self.assertEqual(values, values_before)
        self.assertEqual(common, common_before)

        cards[0]["hero_base_info"]["skill"][0]["skill_level"] = 0
        repeated = player.build_player(values, common, PLAYER_ID, CHANNEL, SERVER)
        self.assertGreater(
            repeated["player_info"]["player_battle_info"]["hero_list"][0]
            ["hero_base_info"]["skill"][0]["skill_level"], 0)

        native_117001 = player.native_cards(4020011)[0]
        native_skills = native_117001["hero_base_info"]["skill"]
        self.assertEqual([row["skill_level"] for row in native_skills],
                         [25, 25, 25, 25, 25, 1])

    def test_legacy_4031170_delegates_and_preserves_old_35_skill_fixture(self):
        stage_id = 4031170
        values = _entry_values(1)  # Keep the original builder's lower-level policy.
        request = {
            "common_info": _common(stage_id),
            "is_restarted_battle": 0,
        }
        request_wire = self.codec.encode("p54_pb.cs_54030", request)
        decoded_request = self.codec.decode("p54_pb.cs_54030", request_wire)
        common = decoded_request["common_info"]
        self.assertNotIn("opts", common)
        expected = h08_battle_player.build_hero_trial_player(
            values, common, PLAYER_ID, channel=CHANNEL, server=SERVER)
        actual = player.build_player(values, common, PLAYER_ID, CHANNEL, SERVER)
        expected_wire = self.codec.encode("p54_pb.sc_54003", expected)
        actual_wire = self.codec.encode("p54_pb.sc_54003", actual)
        self.assertEqual(actual, expected)
        self.assertEqual(actual_wire, expected_wire)

        card = actual["player_info"]["player_battle_info"]["hero_list"][0]
        self.assertEqual(card["hero_base_info"]["id"], 117001)
        self.assertEqual([row["skill_level"] for row in card["hero_base_info"]["skill"]],
                         [35, 35, 35, 35, 35, 1])
        self.assertEqual(card["hero_base_info"]["battle_using_skin"], 0)
        self.assertEqual(card["main_damage_type"], 4)
        self.assertEqual(actual["player_info"]["player_battle_info"]["level"], 1)

    def test_new_entry_rejects_invalid_identity_stage_common_and_level(self):
        base_common = _common(4020007)
        values = _entry_values(5)
        bad_commons = []
        for field, value in (
            ("dest", True), ("dest", 9999999), ("type", 13), ("type", True),
            ("activity_id", False), ("battle_times", 2), ("index", True),
            ("battle_vs", 0), ("cooperate_unique_skill_id", 0),
            ("cooperate_unique_skill_level", True),
        ):
            invalid = deepcopy(base_common)
            invalid[field] = value
            bad_commons.append((field, invalid))

        bad_team_rows = (
            ("owner", "owner_id", 99), ("bool-owner", "owner_id", False),
            ("hero-id", "hero_id", 1084), ("bool-hero-id", "hero_id", True),
            ("hero-type", "hero_type", 1), ("bool-hero-type", "hero_type", True),
        )
        for label, field, value in bad_team_rows:
            invalid = deepcopy(base_common)
            invalid["hero_list"][0][field] = value
            bad_commons.append((label, invalid))

        invalid = deepcopy(base_common)
        invalid["hero_list"].reverse()
        bad_commons.append(("team-order", invalid))
        invalid = deepcopy(base_common)
        invalid["hero_list"].pop()
        bad_commons.append(("team-size", invalid))
        invalid = deepcopy(base_common)
        invalid["unexpected"] = 1
        bad_commons.append(("extra-common-field", invalid))
        invalid = deepcopy(base_common)
        del invalid["battle_vs"]
        bad_commons.append(("missing-common-field", invalid))

        bad_mimir_opts = (
            ("mimir-id", "mimir_info", [{"mimir_id": 1, "hero_id": 0}]),
            ("bool-mimir-id", "mimir_info", [{"mimir_id": False, "hero_id": 0}]),
            ("mimir-shape", "mimir_info", [
                {"mimir_id": 0, "hero_id": 0, "chip_list": []}]),
            ("opts", "opts", [1]), ("opts-none", "opts", None),
        )
        for label, field, value in bad_mimir_opts:
            invalid = deepcopy(base_common)
            invalid[field] = value
            bad_commons.append((label, invalid))

        for label, common in bad_commons:
            with self.subTest(common=label), self.assertRaises(player.TeachingPlayerError):
                player.build_player(values, common, PLAYER_ID, CHANNEL, SERVER)

        with self.assertRaises(player.TeachingPlayerError):
            player.build_player(values, _common(6020304), PLAYER_ID, CHANNEL, SERVER)
        for bad_level in (4, 101, True, -1, 0x1_0000_0000):
            with self.subTest(user_level=bad_level), self.assertRaises(player.TeachingPlayerError):
                player.build_player(_entry_values(bad_level), deepcopy(base_common),
                                    PLAYER_ID, CHANNEL, SERVER)
        for bad_identity in (
            (0, CHANNEL, SERVER), (True, CHANNEL, SERVER),
            (1 << 64, CHANNEL, SERVER), (PLAYER_ID, True, SERVER),
            (PLAYER_ID, 1 << 32, SERVER), (PLAYER_ID, -1, SERVER),
            (PLAYER_ID, CHANNEL, True), (PLAYER_ID, CHANNEL, 1 << 32),
        ):
            with self.subTest(identity=bad_identity), self.assertRaises(player.TeachingPlayerError):
                player.build_player(values, deepcopy(base_common), *bad_identity)

    def test_legacy_rejections_remain_owned_by_original_builder(self):
        valid = _common(4031170)
        bad_commons = []
        for field, value in (
            ("dest", True), ("dest", 4031171), ("type", 12),
            ("cooperate_unique_skill_id", 1), ("cooperate_unique_skill_level", 2),
            ("mimir_info", [{"mimir_id": 1, "hero_id": 0}]), ("opts", [1]),
        ):
            invalid = deepcopy(valid)
            invalid[field] = value
            bad_commons.append((field, invalid))
        for field, value in (("owner_id", 99), ("hero_id", 1170), ("hero_type", 1)):
            invalid = deepcopy(valid)
            invalid["hero_list"][0][field] = value
            bad_commons.append((field, invalid))

        for label, common in bad_commons:
            with self.subTest(common=label), self.assertRaises(ValueError):
                player.build_player(_entry_values(5), common, PLAYER_ID, CHANNEL, SERVER)
        for identity in ((True, CHANNEL, SERVER), (PLAYER_ID, True, SERVER),
                         (PLAYER_ID, CHANNEL, True), (PLAYER_ID, CHANNEL, -1)):
            with self.subTest(identity=identity), self.assertRaises(ValueError):
                player.build_player(_entry_values(5), deepcopy(valid), *identity)
        with self.assertRaises(ValueError):
            player.build_player(_entry_values(True), deepcopy(valid), PLAYER_ID, CHANNEL, SERVER)

    def test_catalog_outputs_are_detached_from_callers(self):
        cards = player.native_cards(4020007)
        cards[0]["hero_base_info"]["using_astrolabe"] = [999]
        cards[0]["hero_base_info"]["skill"].clear()
        rebuilt = player.native_cards(4020007)
        self.assertNotEqual(rebuilt[0]["hero_base_info"]["using_astrolabe"], [999])
        self.assertTrue(rebuilt[0]["hero_base_info"]["skill"])

        values = _entry_values(5)
        common = _common(4020007)
        values_before = deepcopy(values)
        common_before = deepcopy(common)
        body = player.build_player(values, common, PLAYER_ID, CHANNEL, SERVER)
        body["player_info"]["player_battle_info"]["hero_list"].clear()
        self.assertEqual(values, values_before)
        self.assertEqual(common, common_before)
        repeated = player.build_player(values, common, PLAYER_ID, CHANNEL, SERVER)
        self.assertEqual(len(repeated["player_info"]["player_battle_info"]["hero_list"]), 2)


if __name__ == "__main__":
    unittest.main()
