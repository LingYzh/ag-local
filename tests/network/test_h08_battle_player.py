from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business import h07_chips_rules, h07_formations_rules
from v5_server.business import h08_chapter19_map, h08_chapter_v2_map
from v5_server.business.h08_battle_player import (
    BattlePlayerError,
    build_player,
    build_prologue_player,
)
from v5_server.network.codec import Codec
from v5_server.business import h08_prologue_rules


SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
PLAYER_ID = 9_000_001
DEFAULT_MIMIR_ID = min(chip_id for chip_id, row in h07_chips_rules.CHIPS.items()
                       if row[0] == 1)
DEFAULT_MIMIR_CHIP_ID = min(chip_id for chip_id, row in h07_chips_rules.CHIPS.items()
                            if row[0] == 2)


def _minimum(codec: Codec, name: str, depth: int = 0) -> dict:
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


def _hero(codec: Codec, hero_id: int, *, servant_uid: int = 0, equip_slots=None) -> dict:
    row = _minimum(codec, "p14_pb.hero_net_rec")
    base = row["hero_base_info"]
    base.update(
        id=hero_id,
        level=42 + hero_id % 7,
        star=3,
        exp=17,
        using_skin=hero_id + 100,
        break_level=4,
        weapon_module_level=5,
        battle_using_skin=hero_id + 100,
    )
    base["skill"] = [{"skill_id": hero_id + 1, "skill_level": 8}]
    base["using_astrolabe"] = [hero_id + 2]
    base["unlock_astrolabe"] = [hero_id + 3]
    base["weapon"]["exp"] = 11
    base["weapon"]["breakthrough"] = 2
    if servant_uid:
        base["weapon"]["servant_uid"] = servant_uid
    row["unlock"] = 1
    row["equip"] = list(equip_slots or [])
    row["trust"]["level"] = 5
    row["trust"]["exp"] = 81
    row["trust"]["mood"] = 92
    row["trust"]["relation"]["tier_list"] = [{"tier": 2, "upgrade_complete_list": [1, 2]}]
    return row


def _values(codec: Codec) -> dict:
    first = _hero(codec, 1001, servant_uid=7001, equip_slots=[
        {"pos": 2, "equip_id": 9002}, {"pos": 1, "equip_id": 9001},
    ])
    second = _hero(codec, 1002, equip_slots=[{"pos": 1, "equip_id": 9003}])
    third = _hero(codec, 1003)

    equip1 = _minimum(codec, "p13_pb.equip")
    equip1.update(equip_id=9001, prefab_id=4001, exp=37, hero_id=1001,
                  is_lock=True, now_break_level=3, race=2, race_preview=99)
    equip1["enchant_slot_list"] = [{
        "id": 1,
        "effect_list": [{"id": 51001, "level": 4}],
        "preview_list": [{"effect_list": [{"id": 51002, "level": 9}]}],
    }]
    equip2 = _minimum(codec, "p13_pb.equip")
    equip2.update(equip_id=9002, prefab_id=4002, exp=38, hero_id=1001, race=3)
    equip3 = _minimum(codec, "p13_pb.equip")
    equip3.update(equip_id=9003, prefab_id=4003, hero_id=1002)

    return {
        14009: {"hero_info_list": [first, second, third]},
        13009: {"equip_list": [equip2, equip3, equip1]},
        46011: {"servant_list": [
            {"uid": 7001, "id": 8001, "stage": 3, "is_locked": 0},
        ]},
        12009: {"user_level": 46},
        # Loadout admission checks current owned/installed chips even though
        # the resulting p54_pb.sc_54003 payload carries no Mimir fields.
        50001: {
            "unlock_kernel_chip": [DEFAULT_MIMIR_ID],
            "unlock_secondary_chip": [DEFAULT_MIMIR_CHIP_ID],
            "unlock_hero_chip": [],
            "unlock_reviser_chip": [],
            "hero_chip_state": [],
        },
    }


def _common(*hero_entries: dict, combo_id: int = 0, combo_level: int = 0,
            mimir_id: int = DEFAULT_MIMIR_ID, chip_list=None,
            mimir_hero_id: int = 0, hero_chip_list=None) -> dict:
    return {
        "hero_list": [deepcopy(row) for row in hero_entries],
        "cooperate_unique_skill_id": combo_id,
        "cooperate_unique_skill_level": combo_level,
        "mimir_info": [{
            "mimir_id": mimir_id,
            "chip_list": list([DEFAULT_MIMIR_CHIP_ID] if chip_list is None else chip_list),
            "hero_id": mimir_hero_id,
            "hero_chip_list": list([] if hero_chip_list is None else hero_chip_list),
        }],
    }


def _add_hero_chip(values: dict, codec: Codec, chip_id: int) -> int:
    hero_id = h07_chips_rules.CHIPS[chip_id][1]
    values[14009]["hero_info_list"].append(_hero(codec, hero_id))
    values[50001]["unlock_hero_chip"] = [chip_id]
    values[50001]["hero_chip_state"] = [{"hero_id": hero_id, "secondary": [chip_id]}]
    return hero_id


def _entry(hero_id: int, *, hero_type: int = 1, owner_id: int = 0) -> dict:
    return {"hero_id": hero_id, "hero_type": hero_type, "owner_id": owner_id}


def _prologue_common(stage_id: int, *, owner_id: int = 0,
                     combo_level: int = 1) -> dict:
    stage = h08_prologue_rules.STAGES[stage_id]
    entry = h08_prologue_rules.ENTRY_RULES[stage_id]
    entry_combo_level = entry["cooperate_unique_skill_level"]
    if entry_combo_level is None:
        entry_combo_level = combo_level
    return {
        "dest": stage_id,
        "type": entry["type"],
        "activity_id": entry["activity_id"],
        "battle_times": entry["battle_times"],
        "battle_vs": entry["battle_vs"],
        "hero_list": [
            {"hero_id": standard_id, "hero_type": entry["hero_type"], "owner_id": owner_id}
            for standard_id in stage["standard_ids"]
        ],
        "cooperate_unique_skill_id": entry["cooperate_unique_skill_id"],
        "cooperate_unique_skill_level": entry_combo_level,
        "mimir_info": deepcopy(list(entry["mimir_info"])),
    }


def _configured_trial_common(stage_id: int, slots) -> dict:
    entry = h08_prologue_rules.ENTRY_RULES[stage_id]
    combo_level = entry["cooperate_unique_skill_level"]
    if combo_level is None:
        combo_level = 1
    return {
        "dest": stage_id,
        "type": entry["type"],
        "activity_id": entry["activity_id"],
        "battle_times": entry["battle_times"],
        "battle_vs": entry["battle_vs"],
        "hero_list": [
            {"hero_id": options[0], "hero_type": entry["hero_type"], "owner_id": 0}
            for options in slots
        ],
        "cooperate_unique_skill_id": entry["cooperate_unique_skill_id"],
        "cooperate_unique_skill_level": combo_level,
        "mimir_info": deepcopy(list(entry["mimir_info"])),
    }


class BattlePlayerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def test_builds_schema_valid_player_from_current_providers_in_request_order(self):
        values = _values(self.codec)
        source = deepcopy(values)
        common = _common(_entry(1002), _entry(1001, owner_id=PLAYER_ID))

        body = build_player(values, common, PLAYER_ID, channel=9, server=1)
        self.codec.encode("p54_pb.sc_54003", body)

        player = body["player_info"]
        battle = player["player_battle_info"]
        self.assertEqual(player["player_id"], PLAYER_ID)
        self.assertEqual((battle["channel"], battle["server"], battle["level"]), (9, 1, 46))
        heroes = battle["hero_list"]
        self.assertEqual([hero["hero_base_info"]["id"] for hero in heroes], [1002, 1001])
        self.assertEqual([hero["hero_type"] for hero in heroes], [1, 1])
        self.assertEqual([hero["dorm_level"] for hero in heroes], [0, 0])

        first, second = heroes
        first_base = first["hero_base_info"]
        self.assertEqual(first_base["level"], values[14009]["hero_info_list"][1]["hero_base_info"]["level"])
        self.assertEqual(first_base["skill"], values[14009]["hero_info_list"][1]["hero_base_info"]["skill"])
        self.assertEqual(first["trust"], values[14009]["hero_info_list"][1]["trust"])

        second_base = second["hero_base_info"]
        self.assertEqual(second_base["weapon"]["servant_uid"], 7001)
        self.assertEqual(second_base["servant"], {"id": 8001, "stage": 3})
        self.assertEqual([equip["equip_id"] for equip in second["equip_list"]], [9001, 9002])
        equip = second["equip_list"][0]
        self.assertEqual(equip["prefab_id"], 4001)
        self.assertEqual(equip["enchant_slot_list"], [
            {"id": 1, "effect_list": [{"id": 51001, "level": 4}]},
        ])
        self.assertNotIn("race_preview", equip)
        self.assertNotIn("preview_list", equip["enchant_slot_list"][0])
        self.assertNotIn("mimir_info", battle)
        self.assertNotIn("cooperate_unique_skill_id", battle)
        self.assertEqual(values, source)

    def test_validates_combo_roles_and_supported_level_values(self):
        values = _values(self.codec)
        combo_id, required_heroes = next(
            (combo_id, heroes) for combo_id, heroes in h07_formations_rules.COMBO_SKILL_ROLES.items()
            if len(heroes) <= 3
        )
        for hero_id in required_heroes:
            values[14009]["hero_info_list"].append(_hero(self.codec, hero_id))
        selected = [_entry(hero_id) for hero_id in required_heroes]
        result = build_player(
            values, _common(*selected, combo_id=combo_id, combo_level=1),
            PLAYER_ID, channel=9, server=1,
        )
        self.codec.encode("p54_pb.sc_54003", result)

        with self.assertRaisesRegex(BattlePlayerError, "cooperate-skill-unsupported"):
            build_player(values, _common(*selected, combo_id=combo_id, combo_level=2),
                         PLAYER_ID, channel=9, server=1)
        with self.assertRaisesRegex(BattlePlayerError, "cooperate-skill-unsupported"):
            build_player(values, _common(_entry(1001), combo_id=0xFFFFFFFE, combo_level=1),
                         PLAYER_ID, channel=9, server=1)
        with self.assertRaisesRegex(BattlePlayerError, "team-loadout-invalid"):
            build_player(values, _common(_entry(1001), combo_id=combo_id, combo_level=1),
                         PLAYER_ID, channel=9, server=1)
        for level in (0, 1):
            build_player(values, _common(_entry(1001), combo_level=level),
                         PLAYER_ID, channel=9, server=1)
        with self.assertRaisesRegex(BattlePlayerError, "cooperate-skill-invalid"):
            build_player(values, _common(_entry(1001), combo_level=True),
                         PLAYER_ID, channel=9, server=1)

    def test_selected_combo_level_uses_cold_73001_and_rejects_stale_or_forged_level(self):
        values = _values(self.codec)
        combo_id, required_heroes = next(
            (combo_id, heroes) for combo_id, heroes in h07_formations_rules.COMBO_SKILL_ROLES.items()
            if len(heroes) <= 3
        )
        for hero_id in required_heroes:
            values[14009]["hero_info_list"].append(_hero(self.codec, hero_id))
        selected = [_entry(hero_id) for hero_id in required_heroes]
        for level in (2, 3):
            values[73001] = {"info": {"skill_list": [
                {"id": combo_id, "level": level, "progress_list": [{"id": 7, "times": 10}]}]}}
            result = build_player(values, _common(*selected, combo_id=combo_id, combo_level=level),
                                  PLAYER_ID, channel=9, server=1)
            self.codec.encode("p54_pb.sc_54003", result)
            with self.assertRaisesRegex(BattlePlayerError, "cooperate-skill-unsupported"):
                build_player(values, _common(*selected, combo_id=combo_id, combo_level=1),
                             PLAYER_ID, channel=9, server=1)
        for row in ({"id": combo_id, "level": 4},
                    {"id": combo_id, "level": True},
                    {"id": combo_id, "level": 2, "progress_list": [
                        {"id": 1, "times": 3}, {"id": 1, "times": 3}]}):
            values[73001]["info"]["skill_list"] = [row]
            with self.assertRaisesRegex(BattlePlayerError, "cooperate-skill-provider-invalid"):
                build_player(values, _common(*selected, combo_id=combo_id, combo_level=2),
                             PLAYER_ID, channel=9, server=1)

    def test_validates_mimir_ownership_shape_and_generic_chip_limits(self):
        values = _values(self.codec)
        build_player(values, _common(_entry(1001), mimir_id=0, chip_list=[]),
                     PLAYER_ID, channel=9, server=1)
        build_player(values, _common(_entry(1001), chip_list=[]),
                     PLAYER_ID, channel=9, server=1)

        unowned_mimir = _common(_entry(1001), mimir_id=DEFAULT_MIMIR_ID + 1)
        with self.assertRaisesRegex(BattlePlayerError, "team-loadout-invalid"):
            build_player(values, unowned_mimir, PLAYER_ID, channel=9, server=1)

        unowned_chip = _common(_entry(1001), chip_list=[DEFAULT_MIMIR_CHIP_ID + 1])
        with self.assertRaisesRegex(BattlePlayerError, "team-loadout-invalid"):
            build_player(values, unowned_chip, PLAYER_ID, channel=9, server=1)

        excessive = _common(
            _entry(1001),
            chip_list=[chip_id for chip_id, row in sorted(h07_chips_rules.CHIPS.items())
                       if row[0] == 2][:3],
        )
        with self.assertRaisesRegex(BattlePlayerError, "mimir-chip-limit-exceeded"):
            build_player(values, excessive, PLAYER_ID, channel=9, server=1)

        duplicate = _common(_entry(1001), chip_list=[
            DEFAULT_MIMIR_CHIP_ID, DEFAULT_MIMIR_CHIP_ID,
        ])
        with self.assertRaisesRegex(BattlePlayerError, "mimir-chip-invalid"):
            build_player(values, duplicate, PLAYER_ID, channel=9, server=1)

        zero_sentinel = _common(_entry(1001), chip_list=[0])
        with self.assertRaisesRegex(BattlePlayerError, "mimir-chip-invalid"):
            build_player(values, zero_sentinel, PLAYER_ID, channel=9, server=1)

        unsupported_type = _common(_entry(1001), chip_list=[DEFAULT_MIMIR_ID])
        with self.assertRaisesRegex(BattlePlayerError, "mimir-chip-type-unsupported"):
            build_player(values, unsupported_type, PLAYER_ID, channel=9, server=1)

        bad_mimir_slot = _common(_entry(1001), mimir_hero_id=1001)
        with self.assertRaisesRegex(BattlePlayerError, "mimir-shape-unsupported"):
            build_player(values, bad_mimir_slot, PLAYER_ID, channel=9, server=1)
        bad_hero_chips = _common(_entry(1001), hero_chip_list=[DEFAULT_MIMIR_CHIP_ID])
        with self.assertRaisesRegex(BattlePlayerError, "mimir-shape-unsupported"):
            build_player(values, bad_hero_chips, PLAYER_ID, channel=9, server=1)

        multiple = _common(_entry(1001))
        multiple["mimir_info"].append(deepcopy(multiple["mimir_info"][0]))
        with self.assertRaisesRegex(BattlePlayerError, "mimir-shape-unsupported"):
            build_player(values, multiple, PLAYER_ID, channel=9, server=1)

    def test_validates_hero_chip_ownership_subject_and_installed_state(self):
        chip_id = next(chip_id for chip_id, row in h07_chips_rules.CHIPS.items()
                       if row[0] == 3)
        subject_hero = h07_chips_rules.CHIPS[chip_id][1]
        values = _values(self.codec)
        _add_hero_chip(values, self.codec, chip_id)
        common = _common(_entry(subject_hero), chip_list=[DEFAULT_MIMIR_CHIP_ID, chip_id])
        result = build_player(values, common, PLAYER_ID, channel=9, server=1)
        self.codec.encode("p54_pb.sc_54003", result)

        wrong_team = _common(_entry(1001), chip_list=[DEFAULT_MIMIR_CHIP_ID, chip_id])
        with self.assertRaisesRegex(BattlePlayerError, "hero-chip-subject-not-selected"):
            build_player(values, wrong_team, PLAYER_ID, channel=9, server=1)

        not_installed = deepcopy(values)
        not_installed[50001]["hero_chip_state"] = []
        with self.assertRaisesRegex(BattlePlayerError, "hero-chip-not-installed"):
            build_player(not_installed, common, PLAYER_ID, channel=9, server=1)

        not_unlocked = deepcopy(values)
        not_unlocked[50001]["unlock_hero_chip"] = []
        not_unlocked[50001]["hero_chip_state"] = []
        with self.assertRaisesRegex(BattlePlayerError, "hero-chip-unowned"):
            build_player(not_unlocked, common, PLAYER_ID, channel=9, server=1)

    def test_rejects_invalid_team_shapes_types_ownership_and_locked_heroes(self):
        values = _values(self.codec)
        invalid_teams = (
            [],
            [_entry(1001), _entry(1001)],
            [_entry(1001, hero_type=2)],
            [_entry(1001, owner_id=PLAYER_ID + 1)],
            [_entry(9999)],
            [_entry(1003), _entry(1002), _entry(1001), _entry(1003)],
        )
        for team in invalid_teams:
            with self.subTest(team=team):
                with self.assertRaises(BattlePlayerError):
                    build_player(values, _common(*team), PLAYER_ID, channel=9, server=1)

        locked = deepcopy(values)
        locked[14009]["hero_info_list"][0]["unlock"] = 0
        with self.assertRaisesRegex(BattlePlayerError, "hero-not-owned"):
            build_player(locked, _common(_entry(1001)), PLAYER_ID, channel=9, server=1)

    def test_rejects_equipment_without_current_slot_membership_or_owner_match(self):
        missing = _values(self.codec)
        missing[13009]["equip_list"] = [row for row in missing[13009]["equip_list"]
                                        if row["equip_id"] != 9001]
        with self.assertRaisesRegex(BattlePlayerError, "hero-equipment-missing"):
            build_player(missing, _common(_entry(1001)), PLAYER_ID, channel=9, server=1)

        wrong_owner = _values(self.codec)
        next(row for row in wrong_owner[13009]["equip_list"]
             if row["equip_id"] == 9001)["hero_id"] = 1002
        with self.assertRaisesRegex(BattlePlayerError, "equipment-owner-mismatch"):
            build_player(wrong_owner, _common(_entry(1001)), PLAYER_ID, channel=9, server=1)

        duplicate_slot = _values(self.codec)
        duplicate_slot[14009]["hero_info_list"][0]["equip"][0]["pos"] = 1
        with self.assertRaisesRegex(BattlePlayerError, "hero-equipment-invalid"):
            build_player(duplicate_slot, _common(_entry(1001)), PLAYER_ID, channel=9, server=1)

    def test_skips_empty_slots_and_requires_owned_current_equipment_binding(self):
        values = _values(self.codec)
        values[14009]["hero_info_list"][0]["equip"].append({"pos": 3, "equip_id": 0})
        result = build_player(values, _common(_entry(1001)), PLAYER_ID, channel=9, server=1)
        hero = result["player_info"]["player_battle_info"]["hero_list"][0]
        self.assertEqual([equip["equip_id"] for equip in hero["equip_list"]], [9001, 9002])

        missing_owner = _values(self.codec)
        equip = next(row for row in missing_owner[13009]["equip_list"]
                     if row["equip_id"] == 9001)
        equip.pop("hero_id")
        with self.assertRaisesRegex(BattlePlayerError, "equipment-owner-missing"):
            build_player(missing_owner, _common(_entry(1001)), PLAYER_ID, channel=9, server=1)

        cross_hero = _values(self.codec)
        cross_hero[14009]["hero_info_list"][1]["equip"].append(
            {"pos": 2, "equip_id": 9001}
        )
        with self.assertRaisesRegex(BattlePlayerError, "equipment-owner-mismatch"):
            build_player(cross_hero, _common(_entry(1002), _entry(1001)),
                         PLAYER_ID, channel=9, server=1)

    def test_resolves_servant_from_current_uid_and_rejects_missing_or_conflicting_links(self):
        values = _values(self.codec)
        result = build_player(values, _common(_entry(1001)), PLAYER_ID, channel=9, server=1)
        self.assertEqual(result["player_info"]["player_battle_info"]["hero_list"][0]
                         ["hero_base_info"]["servant"], {"id": 8001, "stage": 3})

        missing = _values(self.codec)
        missing[46011]["servant_list"] = []
        with self.assertRaisesRegex(BattlePlayerError, "hero-servant-reference-invalid"):
            build_player(missing, _common(_entry(1001)), PLAYER_ID, channel=9, server=1)

        conflict = _values(self.codec)
        second = conflict[14009]["hero_info_list"][1]["hero_base_info"]
        second["weapon"]["servant_uid"] = 7001
        with self.assertRaisesRegex(BattlePlayerError, "hero-servant-reference-invalid"):
            build_player(conflict, _common(_entry(1001)), PLAYER_ID, channel=9, server=1)

        mismatch = _values(self.codec)
        mismatch[14009]["hero_info_list"][0]["hero_base_info"]["servant"] = {
            "id": 1234, "stage": 3,
        }
        with self.assertRaisesRegex(BattlePlayerError, "hero-servant-reference-mismatch"):
            build_player(mismatch, _common(_entry(1001)), PLAYER_ID, channel=9, server=1)

    def test_requires_current_profile_and_explicit_session_location(self):
        values = _values(self.codec)
        for args in (
            {"channel": 9, "server": 1, "player_id": 0},
            {"channel": -1, "server": 1, "player_id": PLAYER_ID},
            {"channel": 9, "server": True, "player_id": PLAYER_ID},
        ):
            with self.subTest(args=args):
                with self.assertRaises(BattlePlayerError):
                    build_player(values, _common(_entry(1001)), args["player_id"],
                                 channel=args["channel"], server=args["server"])

        missing_level = deepcopy(values)
        missing_level[12009].pop("user_level")
        with self.assertRaisesRegex(BattlePlayerError, "user-level-invalid"):
            build_player(missing_level, _common(_entry(1001)), PLAYER_ID, channel=9, server=1)

    def test_builds_fixed_prologue_trial_templates_and_encodes(self):
        values = {
            12009: {"user_level": 46},
            73001: {"info": {"skill_list": [{"id": 5, "level": 2}]}},
        }
        before = deepcopy(values)
        stage_ids = set(range(1030001, 1030008))
        owned_ids = ({1030108, 1030109}
                     | set(h08_chapter19_map.OWNED_STAGES)
                     | set(h08_chapter_v2_map.OWNED_STAGES)
                     | set(h08_prologue_rules.CHAPTER_SIX_OWNED_STAGES))
        chapter_mainline_owned_ids = set(h08_prologue_rules.CHAPTER_MAINLINE_OWNED_STAGES)
        chapter_seven_eight_owned_ids = set(
            h08_prologue_rules.CHAPTER_SEVEN_EIGHT_OWNED_STAGES,
        )
        later_trial_ids = (set(h08_chapter19_map.TRIAL_STAGES)
                           | set(h08_chapter_v2_map.TRIAL_STAGES))
        empty_team_ids = set(h08_prologue_rules.EMPTY_TEAM_STAGES)
        legacy_supported_ids = stage_ids | owned_ids | later_trial_ids
        self.assertEqual(len(legacy_supported_ids), 89)
        self.assertFalse(stage_ids & owned_ids)
        self.assertFalse(stage_ids & later_trial_ids)
        self.assertFalse(owned_ids & later_trial_ids)
        self.assertFalse(empty_team_ids & legacy_supported_ids)
        chapter_trials = {
            1030203, 1030206, 1030303, 1030304, 1030305,
            1030401, 1030402, 1030404, 1030405, 1030408, 1030409,
            1030410, 1030411, 1030412,
            1030501, 1030503, 1030504, 1030505, 1030506, 1030507,
            1010602, 1010603, 1010610, 1010611, 1010612, 1010613,
        }
        chapter_trials.update(
            set(h08_prologue_rules.CHAPTER_SEVEN_EIGHT_BATTLE_RULES)
            - chapter_seven_eight_owned_ids
        )
        chapter_trials.update(
            set(h08_prologue_rules.CHAPTER_MAINLINE_BATTLE_RULES)
            - chapter_mainline_owned_ids
        )
        self.assertEqual(set(h08_prologue_rules.STAGES),
                         legacy_supported_ids | empty_team_ids | chapter_trials
                         | chapter_seven_eight_owned_ids | chapter_mainline_owned_ids)

        for stage_id in sorted(stage_ids):
            stage = h08_prologue_rules.STAGES[stage_id]
            expected_ids = list(stage["standard_ids"])
            entry = h08_prologue_rules.ENTRY_RULES[stage_id]
            combo_level = entry["cooperate_unique_skill_level"]
            if combo_level is None:
                combo_level = 2
            with self.subTest(stage_id=stage_id):
                common = _prologue_common(stage_id, owner_id=PLAYER_ID,
                                          combo_level=combo_level)
                result = build_prologue_player(values, common, PLAYER_ID,
                                               channel=9, server=1)
                self.codec.encode("p54_pb.sc_54003", result)
                player = result["player_info"]
                battle = player["player_battle_info"]
                self.assertEqual(player["player_id"], PLAYER_ID)
                self.assertEqual(
                    (battle["channel"], battle["server"], battle["level"]),
                    (9, 1, 46),
                )
                heroes = battle["hero_list"]
                self.assertEqual([row["hero_base_info"]["id"] for row in heroes],
                                 expected_ids)
                self.assertEqual([row["hero_type"] for row in heroes],
                                 [entry["hero_type"]] * len(heroes))
                self.assertEqual(
                    [set(row) for row in heroes],
                    [{"hero_base_info", "hero_type", "dorm_level", "main_damage_type"}]
                    * len(heroes),
                )
                for row in heroes:
                    standard_id = row["hero_base_info"]["id"]
                    template = h08_prologue_rules.TRIAL_HEROES[standard_id]
                    base = row["hero_base_info"]
                    self.assertEqual(base["level"], template["hero_level"])
                    self.assertEqual(base["star"], template["star"])
                    self.assertEqual(base["exp"], template["hero_exp"])
                    self.assertEqual(base["using_skin"], template["skin_id"])
                    self.assertEqual(base["battle_using_skin"], 0)
                    self.assertEqual(base["break_level"], template["break_level"])
                    self.assertEqual(base["weapon_module_level"],
                                     template["weapon_module_level"])
                    self.assertEqual(base["weapon"], {
                        "breakthrough": 0, "exp": 0, "servant_uid": 0,
                    })
                    self.assertEqual(base["servant"], {"id": 0, "stage": 0})
                    self.assertEqual(
                        base["skill"],
                        [{"skill_id": skill_id,
                          "skill_level": 1 if skill_id in template["skill_avoid"] else 11}
                         for skill_id in template["skill_ids"]],
                    )
                    self.assertEqual(base["skill_intensify_attribute_list"], [
                        {"index": index, "level": level}
                        for index, level in enumerate(template["skill_element"], start=1)
                    ])
                    self.assertEqual(row["dorm_level"], 0)
                    self.assertEqual(row["main_damage_type"], 0)
                    self.assertNotIn("equip_list", row)
                    self.assertNotIn("trust", row)

                wrong_team = deepcopy(common)
                for hero in wrong_team["hero_list"]:
                    hero["hero_type"] = 1
                with self.assertRaisesRegex(BattlePlayerError, "standard-id-or-order"):
                    build_prologue_player(values, wrong_team, PLAYER_ID,
                                          channel=9, server=1)

        self.assertEqual(values, before)

    def test_builds_configured_owned_chapter_teams_and_encodes(self):
        stage_ids = ({1030108, 1030109}
                     | set(h08_chapter19_map.OWNED_STAGES)
                     | set(h08_chapter_v2_map.OWNED_STAGES)
                     | set(h08_prologue_rules.CHAPTER_MAINLINE_OWNED_STAGES))
        values = _values(self.codec)
        before = deepcopy(values)

        for stage_id in sorted(stage_ids):
            common = _common(_entry(1002), _entry(1001, owner_id=PLAYER_ID))
            common.update(dest=stage_id, type=1, activity_id=0,
                          battle_times=1, battle_vs=305)
            with self.subTest(stage_id=stage_id):
                result = build_prologue_player(values, common, PLAYER_ID,
                                               channel=9, server=1)
                self.codec.encode("p54_pb.sc_54003", result)
                heroes = result["player_info"]["player_battle_info"]["hero_list"]
                self.assertEqual([row["hero_base_info"]["id"] for row in heroes],
                                 [1002, 1001])
                self.assertEqual([row["hero_type"] for row in heroes], [1, 1])
                self.assertEqual([[equip["equip_id"] for equip in row["equip_list"]]
                                  for row in heroes], [[9003], [9001, 9002]])
                self.assertTrue(all("trust" in row for row in heroes))

                wrong_trial_team = deepcopy(common)
                for hero in wrong_trial_team["hero_list"]:
                    hero["hero_type"] = 2
                with self.assertRaisesRegex(BattlePlayerError,
                                            "team-hero-type-unsupported"):
                    build_prologue_player(values, wrong_trial_team, PLAYER_ID,
                                          channel=9, server=1)

        self.assertEqual(values, before)

    def test_chapter_nine_ten_trial_templates_and_optional_owned_slots(self):
        values = _values(self.codec)
        data = h08_prologue_rules.CHAPTER_NINE_TEN_TRIAL_DATA
        battle_rules = h08_prologue_rules.CHAPTER_NINE_TEN_BATTLE_RULES
        for stage_id in sorted(set(battle_rules) - set(h08_prologue_rules.CHAPTER_NINE_TEN_OWNED_STAGES)):
            common = _prologue_common(stage_id, owner_id=PLAYER_ID)
            with self.subTest(stage_id=stage_id):
                result = build_prologue_player(values, common, PLAYER_ID, channel=9, server=1)
                self.codec.encode("p54_pb.sc_54003", result)
                cards = result["player_info"]["player_battle_info"]["hero_list"]
                expected_heroes = [
                    standard_id
                    for standard_id in h08_prologue_rules.STAGES[stage_id]["standard_ids"]
                ]
                self.assertEqual([card["hero_base_info"]["id"] for card in cards], expected_heroes)
                self.assertTrue(all(card["hero_type"] == 2 for card in cards))

        common = _prologue_common(1011011, owner_id=PLAYER_ID)
        common["hero_list"].extend([
            {"hero_id": 1001, "hero_type": 1, "owner_id": PLAYER_ID},
            {"hero_id": 1002, "hero_type": 1, "owner_id": PLAYER_ID},
        ])
        mixed = build_prologue_player(values, common, PLAYER_ID, channel=9, server=1)
        self.codec.encode("p54_pb.sc_54003", mixed)
        cards = mixed["player_info"]["player_battle_info"]["hero_list"]
        self.assertEqual([card["hero_base_info"]["id"] for card in cards], [1000601, 1001, 1002])
        self.assertEqual([card["hero_type"] for card in cards], [2, 1, 1])

        duplicate = deepcopy(common)
        duplicate["hero_list"][1]["hero_id"] = 10006
        with self.assertRaisesRegex(BattlePlayerError, "trial-owned-hero-duplicate"):
            build_prologue_player(values, duplicate, PLAYER_ID, channel=9, server=1)

        unowned = deepcopy(common)
        unowned["hero_list"][1]["hero_id"] = 999999
        with self.assertRaisesRegex(BattlePlayerError, "hero-not-owned"):
            build_prologue_player(values, unowned, PLAYER_ID, channel=9, server=1)

    def test_builds_later_configured_trial_teams_with_equipment_and_encodes(self):
        chapter19_trials = h08_chapter19_map.TRIAL_STAGES
        chapter_v2_trials = h08_chapter_v2_map.TRIAL_STAGES
        trial_stages = {**chapter19_trials, **chapter_v2_trials}
        values = {12009: {"user_level": 46}}

        for stage_id in sorted(trial_stages):
            slots = trial_stages[stage_id]
            data = (h08_chapter19_map.rules.TRIAL_DATA if stage_id in chapter19_trials
                    else h08_chapter_v2_map.rules.TRIAL_DATA)
            common = _configured_trial_common(stage_id, slots)
            expected_ids = [options[0] for options in slots]
            with self.subTest(stage_id=stage_id):
                result = build_prologue_player(values, common, PLAYER_ID,
                                               channel=9, server=1)
                self.codec.encode("p54_pb.sc_54003", result)
                heroes = result["player_info"]["player_battle_info"]["hero_list"]
                self.assertEqual([row["hero_base_info"]["id"] for row in heroes],
                                 expected_ids)
                self.assertEqual([row["hero_type"] for row in heroes], [2] * len(heroes))

                for standard_id, row in zip(expected_ids, heroes):
                    template = data["standard"][str(standard_id)]
                    base = row["hero_base_info"]
                    self.assertEqual(base["level"], template["hero_lv"])
                    self.assertEqual(base["star"], template["star_lv"])
                    self.assertEqual(base["using_skin"], template["skin_id"])
                    self.assertEqual(base["weapon"]["breakthrough"],
                                     template["weapon_break"])
                    self.assertEqual(base["weapon"]["servant_uid"], 0)

                    expected_equipment = []
                    for index, prefab_id in enumerate(template["equip_list"]):
                        if not prefab_id:
                            continue
                        star = data["equip_stars"][str(prefab_id)]
                        expected_exp = data["equip_exp_by_level"][str(template["equip_lv"])][
                            f"exp_sum_{star}"]
                        expected_equipment.append((
                            standard_id * 100 + index + 1,
                            prefab_id,
                            template["hero_id"],
                            expected_exp,
                            max(0, template["break_lv"] - 1),
                            template["hero_id"],
                        ))
                    self.assertIn("equip_list", row)
                    self.assertEqual([
                        (equip["equip_id"], equip["prefab_id"], equip["hero_id"],
                         equip["exp"], equip["now_break_level"], equip["race"])
                        for equip in row["equip_list"]
                    ], expected_equipment)
                    self.assertEqual([equip["is_lock"] for equip in row["equip_list"]],
                                     [True] * len(expected_equipment))
                    self.assertNotIn("trust", row)

                wrong_owned_team = deepcopy(common)
                for hero in wrong_owned_team["hero_list"]:
                    hero["hero_type"] = 1
                with self.assertRaisesRegex(ValueError, "chapter19-map-invalid"):
                    build_prologue_player(values, wrong_owned_team, PLAYER_ID,
                                          channel=9, server=1)

    def test_prologue_extension_preserves_first_two_stage_rules(self):
        common_stage = {
            "chapter_id": 10300,
            "cost": 10,
            "user_exp": 20,
            "hero_exp": 20,
            "star_conditions": ((8,), (1, 1), (4, 300)),
            "drop_lib_id": 0,
            "team_type": 1,
            "cont_id": 0,
        }
        self.assertEqual(h08_prologue_rules.STAGES[1030001], {
            **common_stage,
            "prerequisites": (),
            "standard_ids": (318,),
        })
        self.assertEqual(h08_prologue_rules.STAGES[1030002], {
            **common_stage,
            "prerequisites": (1030001,),
            "standard_ids": (318, 251),
        })
        expected_entry = {
            "type": 1,
            "activity_id": 0,
            "battle_times": 1,
            "battle_vs": 305,
            "cooperate_unique_skill_id": 0,
            "cooperate_unique_skill_level": 1,
            "mimir_info": ({"mimir_id": 0, "hero_id": 0},),
            "hero_type": 2,
            "hero_owner_id": "0_or_local_player_id",
        }
        self.assertEqual(h08_prologue_rules.ENTRY_RULES[1030001], expected_entry)
        self.assertEqual(h08_prologue_rules.ENTRY_RULES[1030002], expected_entry)

    def test_prologue_combo_level_comes_from_73001_with_client_default_and_validation(self):
        values = {
            12009: {"user_level": 46},
            73001: {"info": {"skill_list": [{"id": 5, "level": 3}]}},
        }
        common = _prologue_common(1030004, combo_level=3)
        result = build_prologue_player(
            values, common, PLAYER_ID, channel=9, server=1,
        )
        self.codec.encode("p54_pb.sc_54003", result)

        wrong_level = deepcopy(common)
        wrong_level["cooperate_unique_skill_level"] = 2
        with self.assertRaisesRegex(BattlePlayerError, "entry-cooperate-unique-skill-level"):
            build_prologue_player(values, wrong_level, PLAYER_ID, channel=9, server=1)

        missing_record = {
            12009: {"user_level": 46},
            73001: {"info": {"skill_list": [{"id": 1, "level": 2}]}},
        }
        fallback = _prologue_common(1030004)
        self.codec.encode("p54_pb.sc_54003", build_prologue_player(
            missing_record, fallback, PLAYER_ID, channel=9, server=1,
        ))
        no_provider = {12009: {"user_level": 46}}
        self.codec.encode("p54_pb.sc_54003", build_prologue_player(
            no_provider, fallback, PLAYER_ID, channel=9, server=1,
        ))

        malformed_rows = (
            [{"id": 5, "level": 1}, {"id": 5, "level": 2}],
            [{"id": 5, "level": 4}],
            [{"id": 5, "level": True}],
            [{"id": 5, "level": 1, "progress_list": {}}],
        )
        for skill_rows in malformed_rows:
            bad_values = deepcopy(values)
            bad_values[73001]["info"]["skill_list"] = skill_rows
            expected = "combo-skill-provider-duplicate" if skill_rows == [
                {"id": 5, "level": 1}, {"id": 5, "level": 2},
            ] else "combo-skill-provider-invalid"
            with self.subTest(skill_rows=skill_rows), self.assertRaisesRegex(
                    BattlePlayerError, expected):
                build_prologue_player(
                    bad_values, _prologue_common(1030004), PLAYER_ID,
                    channel=9, server=1,
                )

    def test_rejects_unsupported_prologue_stage_type_and_template_order(self):
        values = {12009: {"user_level": 46}}
        common = _prologue_common(1030001)
        common["dest"] = 1030008
        with self.assertRaisesRegex(BattlePlayerError, "stage-unsupported"):
            build_prologue_player(values, common, PLAYER_ID, channel=9, server=1)

        for field, bad_value in (("type", 2), ("activity_id", 1),
                                 ("battle_times", 2), ("battle_vs", 0)):
            common = _prologue_common(1030001)
            common[field] = bad_value
            with self.subTest(field=field), self.assertRaises(BattlePlayerError):
                build_prologue_player(values, common, PLAYER_ID, channel=9, server=1)

        wrong_type = _prologue_common(1030001)
        wrong_type["hero_list"][0]["hero_type"] = 1
        with self.assertRaisesRegex(BattlePlayerError, "standard-id-or-order"):
            build_prologue_player(values, wrong_type, PLAYER_ID, channel=9, server=1)

        reversed_team = _prologue_common(1030002)
        reversed_team["hero_list"].reverse()
        with self.assertRaisesRegex(BattlePlayerError, "standard-id-or-order"):
            build_prologue_player(values, reversed_team, PLAYER_ID, channel=9, server=1)

        unknown_trial = _prologue_common(1030001)
        unknown_trial["hero_list"][0]["hero_id"] = 6147
        with self.assertRaisesRegex(BattlePlayerError, "standard-id-or-order"):
            build_prologue_player(values, unknown_trial, PLAYER_ID, channel=9, server=1)

    def test_rejects_foreign_trial_owner_mimir_or_chip_loadout(self):
        values = {12009: {"user_level": 46}}
        foreign_owner = _prologue_common(1030001, owner_id=PLAYER_ID + 1)
        with self.assertRaisesRegex(BattlePlayerError, "team-owner-mismatch"):
            build_prologue_player(values, foreign_owner, PLAYER_ID, channel=9, server=1)

        wrong_mimir = _prologue_common(1030001)
        wrong_mimir["mimir_info"][0]["mimir_id"] = 1
        with self.assertRaisesRegex(BattlePlayerError, "mimir-or-chip-loadout"):
            build_prologue_player(values, wrong_mimir, PLAYER_ID, channel=9, server=1)

        chips = _prologue_common(1030001)
        chips["mimir_info"][0]["chip_list"] = []
        with self.assertRaisesRegex(BattlePlayerError, "mimir-or-chip-loadout"):
            build_prologue_player(values, chips, PLAYER_ID, channel=9, server=1)

        fixed_manager = _prologue_common(1030004)
        fixed_manager["mimir_info"][0]["mimir_id"] = 1
        with self.assertRaisesRegex(BattlePlayerError, "mimir-or-chip-loadout"):
            build_prologue_player(values, fixed_manager, PLAYER_ID, channel=9, server=1)

        fixed_chips = _prologue_common(1030006)
        fixed_chips["mimir_info"][0]["chip_list"] = [104, 105, 106]
        with self.assertRaisesRegex(BattlePlayerError, "mimir-or-chip-loadout"):
            build_prologue_player(values, fixed_chips, PLAYER_ID, channel=9, server=1)

        combo = _prologue_common(1030001)
        combo["cooperate_unique_skill_id"] = 1
        with self.assertRaisesRegex(BattlePlayerError, "entry-cooperate-unique-skill-id"):
            build_prologue_player(values, combo, PLAYER_ID, channel=9, server=1)

    def test_fixed_chip_mimir_accepts_only_omitted_empty_hero_chip_list(self):
        values = {12009: {"user_level": 46}}
        for stage_id in (1030004, 1030006):
            with self.subTest(stage_id=stage_id):
                omitted_empty = _prologue_common(stage_id)
                omitted_empty["mimir_info"][0].pop("hero_chip_list")
                self.codec.encode("p54_pb.sc_54003", build_prologue_player(
                    values, omitted_empty, PLAYER_ID, channel=9, server=1,
                ))

                explicit_empty = _prologue_common(stage_id)
                self.assertEqual(explicit_empty["mimir_info"][0]["hero_chip_list"], [])
                self.codec.encode("p54_pb.sc_54003", build_prologue_player(
                    values, explicit_empty, PLAYER_ID, channel=9, server=1,
                ))

                invalid_rows = (
                    ("hero_chip_list-null", lambda row: row.__setitem__("hero_chip_list", None)),
                    ("nonempty-chip_list-missing", lambda row: row.pop("chip_list")),
                    ("scalar-mimir_id-missing", lambda row: row.pop("mimir_id")),
                )
                for label, mutate in invalid_rows:
                    common = _prologue_common(stage_id)
                    mutate(common["mimir_info"][0])
                    with self.subTest(invalid=label), self.assertRaisesRegex(
                            BattlePlayerError, "mimir-or-chip-loadout-unsupported"):
                        build_prologue_player(
                            values, common, PLAYER_ID, channel=9, server=1,
                        )

    def test_prologue_builder_needs_only_current_user_profile_and_valid_session(self):
        common = _prologue_common(1030001)
        result = build_prologue_player(
            {12009: {"user_level": 22}}, common, PLAYER_ID,
            channel=4, server=2,
        )
        self.codec.encode("p54_pb.sc_54003", result)

        with self.assertRaisesRegex(BattlePlayerError, "user-provider-missing"):
            build_prologue_player({}, common, PLAYER_ID, channel=4, server=2)
        with self.assertRaisesRegex(BattlePlayerError, "user-level-invalid"):
            build_prologue_player({12009: {"user_level": True}}, common, PLAYER_ID,
                                  channel=4, server=2)
        with self.assertRaisesRegex(BattlePlayerError, "session-location-invalid"):
            build_prologue_player({12009: {"user_level": 22}}, common, PLAYER_ID,
                                  channel=True, server=2)

    def test_chapter_five_trial_templates_encode_and_keep_trial_heroes_temporary(self):
        values = {12009: {"user_level": 46}}
        before = deepcopy(values)
        expected_teams = {
            1030501: (107,),
            1030503: (305, 109, 104),
            1030504: (116603,),
            1030505: (305, 109, 104),
            1030506: (305,),
            1030507: (305, 109, 116603),
        }
        expected_new_templates = {
            107: (1037, 25, 17610, 25, 7300, 10, 1800, 1, 1,
                  (514001, 524001, 534001, 544001, 554001, 564001),
                  (1037101, 1037201, 1037202, 1037203, 1037209, 1037305)),
            305: (1019, 30, 28110, 30, 9800, 20, 4300, 1, 2,
                  (512001, 522001, 532001, 542001, 552001, 562001),
                  (1019101, 1019201, 1019202, 1019203, 1019209, 1019305)),
        }

        for stage_id, standard_ids in expected_teams.items():
            slots = tuple((standard_id,) for standard_id in standard_ids)
            common = _configured_trial_common(stage_id, slots)
            with self.subTest(stage_id=stage_id):
                result = build_prologue_player(values, common, PLAYER_ID,
                                               channel=9, server=1)
                self.codec.encode("p54_pb.sc_54003", result)
                heroes = result["player_info"]["player_battle_info"]["hero_list"]
                self.assertEqual([hero["hero_base_info"]["id"] for hero in heroes],
                                 list(standard_ids))
                self.assertEqual([hero["hero_type"] for hero in heroes],
                                 [2] * len(standard_ids))

                for standard_id, hero in zip(standard_ids, heroes, strict=True):
                    if standard_id not in expected_new_templates:
                        continue
                    (hero_id, level, hero_exp, weapon_level, weapon_exp, equip_level,
                     equip_exp, hero_break, equip_break_level, prefab_ids, skill_ids) = expected_new_templates[standard_id]
                    base = hero["hero_base_info"]
                    self.assertEqual((base["level"], base["exp"], base["star"],
                                      base["using_skin"], base["break_level"]),
                                     (level, hero_exp, 600, hero_id, hero_break))
                    self.assertEqual((base["weapon"]["exp"], base["weapon"]["breakthrough"]),
                                     (weapon_exp, 1))
                    self.assertEqual([skill["skill_id"] for skill in base["skill"]],
                                     list(skill_ids))
                    self.assertEqual([skill["skill_level"] for skill in base["skill"]],
                                     [1 if skill_id == skill_ids[-1] else
                                      (7 if standard_id == 107 else 10)
                                      for skill_id in skill_ids])
                    equipment = hero["equip_list"]
                    self.assertEqual([equip["prefab_id"] for equip in equipment],
                                     list(prefab_ids))
                    self.assertEqual([equip["exp"] for equip in equipment],
                                     [equip_exp] * len(prefab_ids))
                    self.assertEqual([equip["equip_id"] for equip in equipment],
                                     [standard_id * 100 + index
                                      for index in range(1, len(prefab_ids) + 1)])
                    self.assertEqual([equip["now_break_level"] for equip in equipment],
                                     [equip_break_level - 1] * len(prefab_ids))
                    self.assertEqual(hero["equip_list"][0]["hero_id"], hero_id)
                    self.assertEqual(hero["equip_list"][0]["race"], hero_id)

        self.assertEqual(values, before)

    def test_chapter_six_fixed_templates_and_optional_owned_slots(self):
        values = _values(self.codec)
        original = deepcopy(values)
        teams = {
            1010602: (111, 113), 1010603: (111,), 1010610: (112,),
            1010611: (113,), 1010612: (113,), 1010613: (113, 115),
        }
        trial_data = h08_prologue_rules.CHAPTER_SIX_TRIAL_DATA
        for stage_id, standard_ids in teams.items():
            common = _prologue_common(stage_id)
            result = build_prologue_player(values, common, PLAYER_ID, channel=9, server=1)
            self.codec.encode("p54_pb.sc_54003", result)
            heroes = result["player_info"]["player_battle_info"]["hero_list"]
            self.assertEqual([hero["hero_base_info"]["id"] for hero in heroes],
                             list(standard_ids))
            self.assertEqual([hero["hero_type"] for hero in heroes], [2] * len(standard_ids))
            for standard_id, battle_hero in zip(standard_ids, heroes, strict=True):
                template = trial_data["standard"][str(standard_id)]
                hero = trial_data["heroes"][str(template["hero_id"])]
                base = battle_hero["hero_base_info"]
                self.assertEqual((base["level"], base["exp"], base["star"], base["using_skin"]),
                                 (template["hero_lv"],
                                  trial_data["levels"][str(template["hero_lv"])]["hero_exp"],
                                  template["star_lv"], template["skin_id"]))
                self.assertEqual((base["weapon"]["exp"], base["weapon"]["breakthrough"]),
                                 (trial_data["levels"][str(template["weapon_level"])]["weapon_exp"],
                                  template["weapon_break"]))
                self.assertEqual([skill["skill_id"] for skill in base["skill"]],
                                 [skill_id for skill_id in hero["skills"] if skill_id])
                self.assertEqual([skill["skill_level"] for skill in base["skill"]],
                                 [1 if skill_id in hero["avoid"] else template["skill_lv"]
                                  for skill_id in hero["skills"] if skill_id])
                equipment = battle_hero["equip_list"]
                self.assertEqual([item["prefab_id"] for item in equipment],
                                 template["equip_list"])
                self.assertEqual([item["exp"] for item in equipment], [4300] * 6)

        mixed = _prologue_common(1010602)
        mixed["hero_list"].append(_entry(1001, hero_type=1, owner_id=PLAYER_ID))
        mixed_result = build_prologue_player(
            values, mixed, PLAYER_ID, channel=9, server=1,
        )
        mixed_heroes = mixed_result["player_info"]["player_battle_info"]["hero_list"]
        self.assertEqual([hero["hero_base_info"]["id"] for hero in mixed_heroes],
                         [111, 113, 1001])
        self.assertEqual([hero["hero_type"] for hero in mixed_heroes], [2, 2, 1])
        self.codec.encode("p54_pb.sc_54003", mixed_result)

        duplicate_real_hero = _prologue_common(1010602)
        duplicate_real_hero["hero_list"].append(
            _entry(1050, hero_type=1, owner_id=PLAYER_ID),
        )
        with self.assertRaisesRegex(
                BattlePlayerError, "team-trial-owned-hero-duplicate"):
            build_prologue_player(values, duplicate_real_hero, PLAYER_ID,
                                  channel=9, server=1)

        unowned = _prologue_common(1010603)
        unowned["hero_list"].append(_entry(9999, hero_type=1, owner_id=PLAYER_ID))
        with self.assertRaisesRegex(BattlePlayerError, "hero-not-owned"):
            build_prologue_player(values, unowned, PLAYER_ID, channel=9, server=1)

        wrong_fixed = _prologue_common(1010602)
        wrong_fixed["hero_list"][0]["hero_id"] = 112
        with self.assertRaisesRegex(BattlePlayerError, "team-standard-id-or-order-invalid"):
            build_prologue_player(values, wrong_fixed, PLAYER_ID, channel=9, server=1)

        owned = _prologue_common(1010604)
        owned["hero_list"] = [_entry(1001, hero_type=1, owner_id=PLAYER_ID)]
        own_result = build_prologue_player(values, owned, PLAYER_ID, channel=9, server=1)
        own_heroes = own_result["player_info"]["player_battle_info"]["hero_list"]
        self.assertEqual([hero["hero_base_info"]["id"] for hero in own_heroes], [1001])
        self.assertEqual([hero["hero_type"] for hero in own_heroes], [1])
        self.codec.encode("p54_pb.sc_54003", own_result)
        self.assertEqual(values, original)


if __name__ == "__main__":
    unittest.main()
