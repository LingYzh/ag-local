from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h07_equipment
from v5_server.business import h07_equipment_rules as gear_rules
from v5_server.business import h07_task_rewards as tasks
from v5_server.business import h08_equip_battle_rules as rules
from v5_server.business import h08_equip_battles as battle


def fixture():
    stage_ids = sorted(rules.SUPPORTED_STAGE_IDS)
    values = {
        12009: {"user_level": 100},
        13009: {"is_init": 0, "provider_extension": "keep",
                "equip_list": [{
                    "equip_id": 9001, "prefab_id": 210080, "exp": 0,
                    "hero_id": 0, "is_lock": False, "now_break_level": 0,
                    "race": 0, "enchant_slot_list": [],
                }]},
        13057: {"type_list": [], "provider_extension": "keep"},
        15009: {"last_fatigue_recover_time": 10,
                "currency_list": [{"id": 4, "num": 1000}],
                "provider_extension": "keep"},
        17009: {"material_list": [], "provider_extension": "keep"},
        23009: {"total_exp": sum(tasks.USER_LEVEL_EXP)},
        25009: {"daily_battle_list": [{"id": ident, "clear_times": 1}
                                       for ident in stage_ids],
                "provider_extension": "keep"},
        43001: {"stage_base_id": 2020070, "equip_suit_id": 80,
                "next_refresh_time": 1234567890,
                "insure_list": [{"difficulty": ident, "insure_times": 0,
                                 "extension": ident} for ident in range(1, 6)],
                "provider_extension": "keep"},
    }
    own = {"hero_info_list": []}
    balances = {4: 1000}
    sources = {4: 15009}
    return values, own, balances, sources


def transaction(values, stage_id=2020071, count=1, *, sweep=False,
                seed="1234567890abcdef1234567890abcdef", battle_id=123):
    with patch.object(battle.secrets, "token_hex", return_value=seed):
        tx = battle.make_transaction(
            stage_id, battle_id, 20, battle_times=count, sweep=sweep,
            values=values, reserved_equipment_ids={9001},
        )
    if tx is None:
        raise AssertionError("fixed fixture should produce a valid battle intent")
    return tx


class FixedRandom:
    def __init__(self, values=(), default=0, choice=None):
        self.values = list(values)
        self.default = default
        self.choice_value = choice

    def randrange(self, *args):
        value = self.values.pop(0) if self.values else self.default
        start = args[0] if len(args) == 2 else 0
        stop = args[-1]
        return start + (value % (stop - start))

    def choice(self, choices):
        if self.choice_value is None:
            return choices[0]
        return self.choice_value


class EquipBattlesTests(unittest.TestCase):
    def test_frozen_stage_chapter_and_prefab_coverage(self):
        self.assertEqual(len(rules.STAGES), 35)
        self.assertEqual(rules.SUPPORTED_STAGE_IDS, frozenset(rules.STAGES))
        self.assertEqual({row["battle_type"] for row in rules.STAGES.values()}, {9})
        self.assertEqual({row["chapter_id"] for row in rules.STAGES.values()}, {202})
        self.assertEqual(len(rules.EQUIP_PREFABS), 4320)
        for suit in rules.TARGET_SUIT_IDS:
            for star in (2, 3, 4):
                for position in range(1, 7):
                    self.assertIn((suit, star, position, 0), rules.EQUIP_PREFABS)
            for position in range(1, 7):
                for race in rules.RACE_IDS:
                    self.assertIn((suit, 5, position, race), rules.EQUIP_PREFABS)
        self.assertEqual(len(rules.RULES_SHA256), 64)

    def test_star_package_distribution_membership(self):
        for package_id, package in rules.STAR_PACKAGES.items():
            options = package["options"]
            if package["sub_type"] == 510:
                values = [battle._package_star(package_id, FixedRandom())]
                self.assertEqual(values, [options[0][0]])
            else:
                total = sum(weight for _star, weight in options)
                actual = {battle._package_star(package_id, FixedRandom([value]))
                          for value in range(total)}
                self.assertEqual(actual, {star for star, _weight in options})
        self.assertEqual(rules.STAR_PACKAGES[35105]["options"],
                         ((3, 10), (4, 60), (5, 30)))

    def test_auto_melt_returns_configured_materials_and_skips_uid(self):
        stage = rules.STAGES[2020011]
        result, counter = battle._roll_drop_events(
            2020011, FixedRandom(default=0), 80, True, 0,
        )
        gains = result[0]["gain_list"]
        self.assertEqual(sum(row["num"] for row in gains if row["id"] == 40801), 2)
        self.assertEqual(result[1]["new_gear"], [])
        self.assertEqual(counter, 1)  # low difficulties count misses despite no pity threshold
        self.assertEqual(rules.AUTO_MELT_REWARDS, {
            2: ((40801, 1),), 3: ((40802, 1),),
            4: ((40802, 1), (40801, 1)),
        })
        self.assertEqual(stage["difficulty"], 1)

    def test_force_pity_replaces_first_package_and_preserves_position(self):
        # Difficulty 3: six direct probability checks, then package star/position,
        # a skipped second package, and the locally selected forced race.
        rng = FixedRandom([0, 0, 0, 99, 99, 99, 0, 2, 99], choice=2)
        result, counter = battle._roll_drop_events(2020033, rng, 80, False, 8)
        gear = result[1]["new_gear"]
        self.assertEqual(len(gear), 1)
        self.assertEqual((gear[0]["star"], gear[0]["position"], gear[0]["race"]), (5, 3, 2))
        self.assertEqual(gear[0]["prefab_id"], rules.EQUIP_PREFABS[(80, 5, 3, 2)])
        self.assertEqual(counter, 0)

    def test_target_suit_change_keeps_pity_and_provider_extras(self):
        values, own, balances, sources = fixture()
        values[43001]["equip_suit_id"] = 81
        values[43001]["insure_list"][0]["insure_times"] = 2
        tx = transaction(values, 2020011, seed="00000000000000000000000000000001")
        projector = battle.Projector(values)
        projector.apply(tx, own, values, balances, sources)
        target = projector._provider_updates[43001]
        self.assertEqual(target["equip_suit_id"], 81)
        self.assertEqual(target["insure_list"][0]["insure_times"], 3)
        self.assertEqual(target["provider_extension"], "keep")
        self.assertEqual(target["next_refresh_time"], 1234567890)
        self.assertEqual(projector._provider_updates[15009]["provider_extension"], "keep")
        self.assertEqual(projector._provider_updates[13009]["provider_extension"], "keep")
        for row in projector._provider_updates[13009]["equip_list"][1:]:
            config = gear_rules.PREFABS[row["prefab_id"]]
            self.assertTrue(any(key[0] == 81 and key[1:] ==
                                (config["star"], config["pos"], config["race"])
                                for key in rules.EQUIP_PREFABS))

    def test_sparse_target_pity_rows_treat_missing_difficulty_as_zero(self):
        values, own, balances, sources = fixture()
        original = [{"difficulty": d, "insure_times": d + 4, "extension": d}
                    for d in (1, 3, 4, 5)]
        values[43001]["insure_list"] = deepcopy(original)
        tx = transaction(values, 2020012, seed="00000000000000000000000000000001")
        projector = battle.Projector(values)
        projector.apply(tx, own, values, balances, sources)
        projected = projector._provider_updates[43001]["insure_list"]
        self.assertEqual(projected[:4], original)
        self.assertEqual(projected[4], {"difficulty": 2, "insure_times": 1})

        for invalid in (
            [{"difficulty": 1, "insure_times": 0}, {"difficulty": 1, "insure_times": 1}],
            [{"difficulty": 6, "insure_times": 0}],
            [{"difficulty": 2, "insure_times": -1}],
        ):
            broken, *_ = fixture()
            broken[43001]["insure_list"] = invalid
            self.assertFalse(battle.entry_allowed(broken, 2020012))

    def test_natural_five_star_resets_counter(self):
        values, own, balances, sources = fixture()
        # Seed 2 naturally draws a five-star package on one difficulty-5 clear.
        tx = transaction(values, 2020075, seed="00000000000000000000000000000002")
        projector = battle.Projector(values)
        projector.apply(tx, own, values, balances, sources)
        self.assertEqual(projector._provider_updates[43001]["insure_list"][-1]["insure_times"], 0)
        self.assertEqual(len(projector.response["new_equips"]), 1)
        uid = projector.response["new_equips"][0]["equip_id"]
        row = next(row for row in projector._provider_updates[13009]["equip_list"]
                   if row["equip_id"] == uid)
        self.assertEqual(gear_rules.PREFABS[row["prefab_id"]]["star"], 5)

    def test_batch_pity_uses_clear_chronology_and_reversed_wire_groups(self):
        values, own, balances, sources = fixture()
        values[43001]["insure_list"][-1]["insure_times"] = 3
        # Clear 1 misses (counter 4), clear 2 is forced and resets, clear 3 misses.
        tx = transaction(values, 2020075, 3, sweep=True,
                         seed="00000000000000000000000000000001")
        projector = battle.Projector(values)
        projector.apply(tx, own, values, balances, sources)
        self.assertEqual(projector._provider_updates[43001]["insure_list"][-1]["insure_times"], 1)
        groups = projector.response["drop_groups"]
        self.assertEqual([group["battle_times"] for group in groups], [3, 2, 1])
        stars_by_clear = {}
        for group in groups:
            stars_by_clear[group["battle_times"]] = sorted(
                gear_rules.PREFABS[row["id"]]["star"] for row in group["gain_list"]
                if row["id"] in gear_rules.PREFABS
            )
        self.assertEqual(stars_by_clear, {1: [4], 2: [4, 5], 3: [4]})
        self.assertEqual(balances[4], 1000 - 3 * rules.STAGES[2020075]["cost"])

    def test_manual_and_sweep_cost_experience_and_progress_multiply_by_count(self):
        for sweep in (False, True):
            with self.subTest(sweep=sweep):
                values, own, balances, sources = fixture()
                tx = transaction(values, 2020011, 3, sweep=sweep)
                projector = battle.Projector(values)
                projector.apply(tx, own, values, balances, sources)
                stage = rules.STAGES[2020011]
                self.assertEqual(balances[4], 1000 - 3 * stage["cost"])
                self.assertEqual(battle.account_experience_reward(tx), 3 * stage["user_exp"])
                progress = next(row for row in projector._provider["daily_battle_list"]
                                if row["id"] == 2020011)
                self.assertEqual(progress["clear_times"], 4)
                self.assertEqual(battle.task_progress(tx, {})[6007], 3 * stage["cost"])
                self.assertEqual(battle.task_progress(tx, {})[6002], 3)

    def test_shared_preview_matches_public_and_does_not_mutate_projector(self):
        values, own, _, _ = fixture()
        tx = transaction(values, 2020075, seed="00000000000000000000000000000002")
        projector = battle.Projector(values)
        projector._settled_battles[42] = {"nested": [1]}
        before = deepcopy((projector.__dict__, own, values))
        public = projector.preview(tx, own, values)
        shared = projector.preview(tx, own, values, shared=True)
        self.assertEqual(public[0].__dict__, shared[0].__dict__)
        self.assertEqual(public[1:], shared[1:])
        self.assertEqual((projector.__dict__, own, values), before)
        public[0]._settled_battles[42]["nested"].append(2)
        self.assertEqual(projector._settled_battles[42], {"nested": [1]})
        self.assertNotIn(tx["request"]["new_equip_ids"][0], projector._reserved_ids)
        with self.assertRaisesRegex(ValueError, "fatigue-insufficient"):
            projector.apply(tx, own, values, {4: 0}, {4: 15009})
        self.assertEqual((projector.__dict__, own, values), before)

    def test_global_uid_allocation_collision_overflow_and_wear_shape(self):
        values, own, balances, sources = fixture()
        tx = transaction(values, 2020075, seed="00000000000000000000000000000002")
        self.assertEqual(tx["request"]["new_equip_ids"], [9002])
        projector = battle.Projector(values)
        bad = deepcopy(tx)
        bad["request"]["new_equip_ids"] = [9001]
        with self.assertRaisesRegex(ValueError, "equipment-id-collision"):
            projector.preview(bad, own, values)

        with patch.object(battle.secrets, "token_hex",
                          return_value="00000000000000000000000000000002"):
            self.assertIsNone(battle.make_transaction(
                2020075, 123, 20, values=values, reserved_equipment_ids={_MAX_UID},
            ))

        projector.apply(tx, own, values, balances, sources)
        uid = tx["request"]["new_equip_ids"][0]
        gear_values = deepcopy(values)
        gear_values[13009] = deepcopy(projector._provider_updates[13009])
        lock = h07_equipment.make_transaction(13016, {"equip_id": uid, "is_lock": True}, 21)
        self.assertIsNotNone(lock)
        lock_projector = h07_equipment.Projector(gear_values)
        lock_projector.apply(lock, own, gear_values, balances, sources)
        lock_projector.render_into(gear_values)
        locked = next(row for row in gear_values[13009]["equip_list"]
                      if row["equip_id"] == uid)
        self.assertTrue(locked["is_lock"])

    def test_atomic_insufficient_wallet_and_seeded_cold_replay(self):
        values, own, balances, sources = fixture()
        tx = transaction(values, 2020075, 3, sweep=True)
        projector = battle.Projector(values)
        balances[4] = 3 * rules.STAGES[2020075]["cost"] - 1
        before = deepcopy((values, own, balances, sources, projector.__dict__))
        with self.assertRaisesRegex(ValueError, "fatigue-insufficient"):
            projector.apply(tx, own, values, balances, sources)
        self.assertEqual((values, own, balances, sources, projector.__dict__), before)

        values, own_a, balances_a, sources_a = fixture()
        _values, own_b, balances_b, sources_b = fixture()
        left, right = battle.Projector(values), battle.Projector(values)
        left.apply(tx, own_a, values, balances_a, sources_a)
        right.apply(tx, own_b, values, balances_b, sources_b)
        self.assertEqual(left.response, right.response)
        self.assertEqual(left._provider, right._provider)
        self.assertEqual(left._provider_updates, right._provider_updates)
        self.assertEqual((own_a, balances_a, sources_a), (own_b, balances_b, sources_b))

    def test_entry_gates_unknown_stage_sweep_clear_and_account_level(self):
        values, _own, _balances, _sources = fixture()
        self.assertTrue(battle.entry_allowed(values, 2020071))
        self.assertTrue(battle.entry_allowed(values, 2020071, sweep=True))
        self.assertFalse(battle.entry_allowed(values, 2029999))
        progress = next(row for row in values[25009]["daily_battle_list"]
                        if row["id"] == 2020071)
        progress["clear_times"] = 0
        self.assertTrue(battle.entry_allowed(values, 2020071))
        self.assertFalse(battle.entry_allowed(values, 2020071, sweep=True))
        values[23009]["total_exp"] = 0
        self.assertFalse(battle.entry_allowed(values, 2020071))
        self.assertIn(2020071, battle.allowed_targets(values)["equip_battle"])


_MAX_UID = 0xFFFFFFFF


if __name__ == "__main__":
    unittest.main()
