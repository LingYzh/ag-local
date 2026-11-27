"""RogueTeam selected-player projection on a pure policy10 seed view."""
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h06_session
from v5_server.business import h07_account_snapshot as account_snapshot
from v5_server.business import h07_chips_rules, h07_formations_rules
from v5_server.business import h09_rogueteam_player as player_builder
from v5_server.business import h09_rogueteam_trial_rules as trial_rules
from v5_server.network.codec import Codec


SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
PLAYER_ID = 2**40 + 9001
CHANNEL = 9
SERVER = 1
NODE_ID = 101
NODE_STAGE = 4101101
TRIALS = (
    (3061049, 1049),
    (3061055, 1055),
    (3061138, 1138),
    (3061061, 1061),
)
KERNEL_ID = min(ident for ident, row in h07_chips_rules.CHIPS.items() if row[0] == 1)
GENERIC_CHIP_ID = min(ident for ident, row in h07_chips_rules.CHIPS.items() if row[0] == 2)


def _policy10_values():
    """Build the same skip-prologue seed as policy10_sql_qa, without SQL."""
    built = account_snapshot.build_fresh_save(
        account_snapshot.FRESH_PRESET,
        "e" * 64,
        "QA",
        True,
        SCHEMA_PATH.read_bytes(),
        now=datetime(2026, 11, 14, tzinfo=timezone.utc),
    )
    return {
        row["command"]: deepcopy(row["values"])
        for row in built["seed"]["records"]
    }


def _active(*roster_rows):
    return {
        "phase": "active",
        "save_id": "f8b92d94-d246-405b-888e-92f2a8e42eb7",
        "run_id": 1,
        "floor": 1,
        "hidden": False,
        "map_id": 1,
        "node_id": NODE_ID,
        "tactic_camp": 0,
        "nodes": [{
            "node_id": NODE_ID,
            "node_type": 1,
            "state": 0,
            "param": NODE_STAGE,
        }],
        "heroes": [deepcopy(row) for row in roster_rows],
    }


def _roster_row(hero_id, temp_id=0, hp_ratio=10000):
    return {"hero_id": hero_id, "temp_id": temp_id, "hp_ratio": hp_ratio}


def _ref(hero_id, hero_type=1, owner_id=0):
    return {"hero_id": hero_id, "hero_type": hero_type, "owner_id": owner_id}


def _common(*refs, combo_id=0, combo_level=0, mimir_id=0, chip_list=None):
    mimir = {"mimir_id": mimir_id, "hero_id": 0}
    if chip_list is not None:
        mimir["chip_list"] = list(chip_list)
    return {
        "type": 78,
        "dest": NODE_ID,
        "activity_id": 0,
        "battle_times": 1,
        "battle_vs": 305,
        "hero_list": [deepcopy(row) for row in refs],
        "cooperate_unique_skill_id": combo_id,
        "cooperate_unique_skill_level": combo_level,
        "mimir_info": [mimir],
    }


class RogueTeamPlayerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(SCHEMA_PATH.read_bytes(), h06_session.SCHEMA_SHA256)
        # policy10_sql_qa.prepare(True) uses this exact pure save builder before
        # it creates/migrates a database. Tests retain the provider view only.
        cls.policy10_values = _policy10_values()

    def values(self):
        return deepcopy(self.policy10_values)

    def test_all_four_exact_trial_templates_round_trip_through_real_sc54003_codec(self):
        values = self.values()
        owned_before = deepcopy(values[14009]["hero_info_list"])
        for standard_id, hero_id in TRIALS:
            with self.subTest(standard_id=standard_id):
                active = _active(_roster_row(hero_id, standard_id, 7250))
                common = _common(_ref(standard_id, hero_type=2))
                before = (deepcopy(values), deepcopy(active), deepcopy(common))

                body, engine_team = player_builder.build_player(
                    values, active, common, PLAYER_ID,
                    channel=CHANNEL, server=SERVER,
                )
                self.assertEqual(body["player_info"]["player_battle_info"]["hero_list"],
                                 [trial_rules.trial_hero(standard_id)])
                self.assertEqual(engine_team, [{"hero_id": hero_id, "temp_id": standard_id}])

                wire = self.codec.encode("p54_pb.sc_54003", body)
                decoded = self.codec.decode("p54_pb.sc_54003", wire)
                info = decoded["player_info"]["player_battle_info"]
                self.assertEqual(decoded["player_info"]["player_id"], PLAYER_ID)
                self.assertEqual((info["channel"], info["server"], info["level"]),
                                 (CHANNEL, SERVER, values[12009]["user_level"]))
                card = info["hero_list"][0]
                self.assertEqual(card["hero_type"], 2)
                self.assertEqual(card["hero_base_info"]["id"], standard_id)
                self.assertEqual(len(card["equip_list"]), 6)
                self.assertEqual((values, active, common), before)
                self.assertEqual(values[14009]["hero_info_list"], owned_before)

    def test_mixed_team_uses_normal_payload_and_trial_template_without_grants(self):
        values = self.values()
        normal_id = 1084
        normal = next(row for row in values[14009]["hero_info_list"]
                      if row["hero_base_info"]["id"] == normal_id)
        normal["hero_base_info"]["weapon"]["servant_uid"] = 7001
        normal["equip"] = [{"pos": 1, "equip_id": 9001}]
        values[13009]["equip_list"].append({
            "equip_id": 9001,
            "prefab_id": 4001,
            "hero_id": normal_id,
            "exp": 37,
            "is_lock": True,
            "now_break_level": 3,
            "race": 2,
            "enchant_slot_list": [{
                "id": 1,
                "effect_list": [{"id": 51001, "level": 4}],
            }],
        })
        values[46011]["servant_list"].append({
            "uid": 7001, "id": 8001, "stage": 3, "is_locked": 0,
        })
        values[50001]["unlock_kernel_chip"] = [KERNEL_ID]
        values[50001]["unlock_secondary_chip"] = [GENERIC_CHIP_ID]
        combo_id = 42
        values[73001] = {"info": {"skill_list": [{
            "id": combo_id, "level": 2, "progress_list": [],
        }]}}

        trial_a, trial_b = TRIALS[:2]
        active = _active(
            _roster_row(normal_id),
            _roster_row(trial_a[1], trial_a[0], 6400),
            _roster_row(trial_b[1], trial_b[0], 8300),
        )
        common = _common(
            _ref(trial_a[0], hero_type=2, owner_id=PLAYER_ID),
            _ref(normal_id, owner_id=0),
            _ref(trial_b[0], hero_type=2),
            combo_id=combo_id,
            combo_level=2,
            mimir_id=KERNEL_ID,
            chip_list=[GENERIC_CHIP_ID],
        )
        before = (deepcopy(values), deepcopy(active), deepcopy(common))

        body, engine_team = player_builder.build_player(
            values, active, common, PLAYER_ID,
            channel=CHANNEL, server=SERVER,
        )
        info = body["player_info"]["player_battle_info"]
        cards = info["hero_list"]
        self.assertEqual([card["hero_type"] for card in cards], [2, 1, 2])
        self.assertEqual([card["hero_base_info"]["id"] for card in cards],
                         [trial_a[0], normal_id, trial_b[0]])
        self.assertEqual(cards[0], trial_rules.trial_hero(trial_a[0]))
        self.assertEqual(cards[2], trial_rules.trial_hero(trial_b[0]))
        self.assertEqual(cards[1]["hero_base_info"]["id"], normal_id)
        self.assertEqual(cards[1]["hero_base_info"]["servant"], {"id": 8001, "stage": 3})
        self.assertEqual(cards[1]["equip_list"][0]["equip_id"], 9001)
        self.assertEqual(cards[1]["equip_list"][0]["enchant_slot_list"], [{
            "id": 1, "effect_list": [{"id": 51001, "level": 4}],
        }])
        self.assertEqual(engine_team, [
            {"hero_id": trial_a[1], "temp_id": trial_a[0]},
            {"hero_id": normal_id, "temp_id": 0},
            {"hero_id": trial_b[1], "temp_id": trial_b[0]},
        ])
        decoded = self.codec.decode(
            "p54_pb.sc_54003", self.codec.encode("p54_pb.sc_54003", body),
        )
        self.assertEqual(len(decoded["player_info"]["player_battle_info"]["hero_list"]), 3)
        self.assertEqual((values, active, common), before)
        owned_after = {
            row["hero_base_info"]["id"] for row in values[14009]["hero_info_list"]
            if row["unlock"] == 1
        }
        self.assertNotIn(1049, owned_after)
        self.assertNotIn(1055, owned_after)

        stale_combo = deepcopy(common)
        stale_combo["cooperate_unique_skill_level"] = 1
        with self.assertRaisesRegex(ValueError, "cooperate-skill-unsupported"):
            player_builder.build_player(
                values, active, stale_combo, PLAYER_ID,
                channel=CHANNEL, server=SERVER,
            )

    def test_locked_real_trial_row_is_replaced_only_inside_detached_loadout_view(self):
        values = self.values()
        standard_id, hero_id = TRIALS[0]
        locked = {"unlock": 0, "hero_base_info": {"id": hero_id}}
        values[14009]["hero_info_list"].append(locked)
        before = deepcopy(values)
        active = _active(_roster_row(hero_id, standard_id))
        common = _common(_ref(standard_id, hero_type=2))

        body, selected = player_builder.build_player(
            values, active, common, PLAYER_ID,
            channel=CHANNEL, server=SERVER,
        )
        self.assertEqual(body["player_info"]["player_battle_info"]["hero_list"],
                         [trial_rules.trial_hero(standard_id)])
        self.assertEqual(selected, [{"hero_id": hero_id, "temp_id": standard_id}])
        self.assertEqual(values, before)
        self.assertEqual(values[14009]["hero_info_list"][-1], locked)

    def test_trial_view_cannot_supply_chip_or_combo_ownership(self):
        values = self.values()
        standard_id, hero_id = TRIALS[0]
        active = _active(_roster_row(hero_id, standard_id))

        unowned_chip = _common(
            _ref(standard_id, hero_type=2),
            mimir_id=KERNEL_ID,
            chip_list=[GENERIC_CHIP_ID],
        )
        with self.assertRaisesRegex(ValueError, "team-loadout-invalid"):
            player_builder.build_player(
                values, active, unowned_chip, PLAYER_ID,
                channel=CHANNEL, server=SERVER,
            )

        pair = TRIALS[:2]
        active_pair = _active(*[
            _roster_row(real_id, trial_id) for trial_id, real_id in pair
        ])
        unowned_combo = _common(
            *[_ref(trial_id, hero_type=2) for trial_id, _real_id in pair],
            combo_id=42,
            combo_level=2,
        )
        with self.assertRaisesRegex(ValueError, "cooperate-skill-unsupported"):
            player_builder.build_player(
                values, active_pair, unowned_combo, PLAYER_ID,
                channel=CHANNEL, server=SERVER,
            )

    def test_rejects_dead_outside_forged_or_foreign_team_and_invalid_entry_fields(self):
        values = self.values()
        normal_id = 1084
        trial_id, trial_hero_id = TRIALS[0]
        normal_active = _active(_roster_row(normal_id))
        valid_normal = _common(_ref(normal_id))

        bad_active_common_pairs = [
            (_active(_roster_row(normal_id, hp_ratio=0)), valid_normal),
            (normal_active, _common()),
            (normal_active, _common(_ref(1039))),  # owned by account, outside this run roster
            (_active(_roster_row(trial_hero_id, trial_id)), _common(_ref(trial_hero_id))),
            (_active(_roster_row(trial_hero_id, 7)), _common(_ref(7, hero_type=2))),
            (_active(_roster_row(normal_id)), _common(_ref(normal_id, owner_id=PLAYER_ID + 1))),
            (_active(_roster_row(normal_id)), _common(_ref(normal_id, hero_type=True))),
        ]
        for active, common in bad_active_common_pairs:
            with self.subTest(active=active, common=common), self.assertRaises(ValueError):
                player_builder.build_player(
                    values, active, common, PLAYER_ID,
                    channel=CHANNEL, server=SERVER,
                )

        invalid_common_mutations = (
            ("type", True),
            ("type", 1),
            ("dest", NODE_STAGE),
            ("dest", True),
            ("activity_id", 1100),
            ("battle_times", True),
            ("battle_times", 2),
            ("index", True),
            ("index", 1),
            ("battle_vs", 304),
            ("opts", [{"key": 1}]),
        )
        for field, value in invalid_common_mutations:
            common = deepcopy(valid_normal)
            common[field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                player_builder.build_player(
                    values, normal_active, common, PLAYER_ID,
                    channel=CHANNEL, server=SERVER,
                )

        bool_unlock = self.values()
        bool_unlock[14009]["hero_info_list"][0]["unlock"] = True
        with self.assertRaisesRegex(ValueError, "hero-unlock-invalid"):
            player_builder.build_player(
                bool_unlock, normal_active, valid_normal, PLAYER_ID,
                channel=CHANNEL, server=SERVER,
            )


if __name__ == "__main__":
    unittest.main()
