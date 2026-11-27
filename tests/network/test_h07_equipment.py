from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h07_astrolabe_rules as astrolabe_rules
from v5_server.business import h07_equipment as equipment
from v5_server.business import h07_equipment_rules as rules


def _prefab(predicate):
    return next(prefab_id for prefab_id, config in rules.PREFABS.items() if predicate(config))


_WEAR_A = _prefab(lambda row: row["pos"] == 1 and row["max_level"] == (10,))
_WEAR_B = _WEAR_A
_BREAK = _prefab(lambda row: bool(row["break_cost"]) and row["max_level"][0] == 10)
_ONE_KEY = _prefab(lambda row: not row["break_cost"] and row["star"] == 2 and row["max_level"] == (10,))
_DONOR_STAR_3 = _prefab(lambda row: row["star"] == 3)
_DONOR_STAR_4 = _prefab(lambda row: row["star"] == 4)
_HIGH_LEVEL = _prefab(
    lambda row: row["star"] == 5 and row["max_level"] == (10, 20, 30, 40, 50, 60)
)


def _fixture():
    cap_exp = rules.EXP_THRESHOLDS[rules.PREFABS[_BREAK]["star"]][9]
    gear_list = [
        {"equip_id": 10, "prefab_id": _WEAR_A, "exp": 0, "hero_id": 111,
         "is_lock": False, "now_break_level": 0, "enchant_slot_list": []},
        {"equip_id": 11, "prefab_id": _WEAR_B, "exp": 0, "hero_id": 222,
         "is_lock": False, "now_break_level": 0, "enchant_slot_list": []},
        {"equip_id": 12, "prefab_id": _ONE_KEY, "exp": 0, "hero_id": 0,
         "is_lock": False, "now_break_level": 0, "enchant_slot_list": []},
        {"equip_id": 13, "prefab_id": _BREAK, "exp": cap_exp, "hero_id": 0,
         "is_lock": False, "now_break_level": 0, "enchant_slot_list": []},
        {"equip_id": 14, "prefab_id": _ONE_KEY, "exp": 0, "hero_id": 0,
         "is_lock": False, "now_break_level": 0, "enchant_slot_list": []},
        {"equip_id": 15, "prefab_id": _DONOR_STAR_4, "exp": 50, "hero_id": 0,
         "is_lock": False, "now_break_level": 0, "enchant_slot_list": []},
        {"equip_id": 16, "prefab_id": _DONOR_STAR_3, "exp": 25, "hero_id": 0,
         "is_lock": False, "now_break_level": 0, "enchant_slot_list": []},
        # Older accounts can contain prefabs outside this pinned config map.
        {"equip_id": 99, "prefab_id": 999999, "exp": 0, "hero_id": 0,
         "is_lock": False, "now_break_level": 0, "enchant_slot_list": []},
    ]
    own = {"hero_info_list": [
        {"hero_base_info": {"id": 111}, "unlock": 1,
         "equip": [{"pos": 1, "equip_id": 10}]},
        {"hero_base_info": {"id": 222}, "unlock": 1,
         "equip": [{"pos": 1, "equip_id": 11}]},
    ], "proposal_list": []}
    values = {
        13009: {"equip_list": gear_list, "is_init": 0},
        14009: deepcopy(own),
        12009: {"user_level": 100},
        15009: {},
        17009: {},
    }
    return values, own


def _wallet():
    balance = {2: 100000, 40501: 1000, 40502: 1000, 40503: 1000,
               40504: 1000, 40801: 1000, 40802: 1000, 40803: 1000}
    source = {item_id: rules.ITEM_SOURCES[item_id] for item_id in balance}
    return balance, source


def _material_plan(exp_amount):
    remaining = exp_amount
    result = {item_id: 0 for item_id in rules.EXP_ITEMS}
    for item_id in sorted(rules.EXP_ITEMS,
                          key=lambda configured_id: rules.EXP_ITEMS[configured_id],
                          reverse=True):
        count, remaining = divmod(remaining, rules.EXP_ITEMS[item_id])
        result[item_id] = count
    if remaining:
        raise AssertionError(f"fixture XP {exp_amount} cannot be composed exactly")
    return [{"id": item_id, "num": result[item_id]}
            for item_id in sorted(result)]


def _gear(values, equip_id):
    provider = values.get(13009, values)
    return next(row for row in provider["equip_list"] if row["equip_id"] == equip_id)


class EquipmentTransactionTests(unittest.TestCase):
    def test_rules_cover_both_prefab_tables_and_leave_unknown_rows_lazy(self):
        self.assertEqual(len(rules.PREFABS), 4920)
        self.assertEqual(rules.RACE_EFFECT_ALL, (1, 2, 3, 4, 5, 9))
        values, own = _fixture()
        targets = equipment.allowed_targets(values)
        self.assertIn(99, targets["equip_lock"])
        self.assertIn(111, targets["equip_wear"])
        projector = equipment.Projector(values)
        transaction = equipment.make_transaction(13016, {"equip_id": 99, "is_lock": True}, 100)
        balance, source = _wallet()
        projector.apply(transaction, own, values, balance, source)
        self.assertTrue(_gear(projector.render_into({})[13009], 99)["is_lock"])

    def test_old_fixtures_without_both_providers_disable_equipment_targets(self):
        self.assertEqual(equipment.allowed_targets({}), {})
        self.assertEqual(equipment.allowed_targets({13009: {"equip_list": [], "is_init": 0}}), {})

    def test_make_transaction_canonicalizes_materials_and_equipment_donors(self):
        tx = equipment.make_transaction(13014, {
            "equip_id": 12, "equip_list": [15],
            "mat_list": [{"id": 40803, "num": 0}, {"id": 40801, "num": 2}],
        }, 100)
        self.assertEqual(tx["kind"], "equip_exp")
        self.assertEqual(tx["target_id"], 12)
        self.assertEqual(tx["items"], [{"id": 40801, "num": 2}])
        self.assertEqual([row["id"] for row in tx["request"]["mat_list"]], [40801, 40803])
        self.assertEqual(tx["request"]["equip_list"], [15])
        equipment.validate_intent(tx)
        self.assertIsNone(equipment.make_transaction(13014, {
            "equip_id": 12, "equip_list": [15, 15], "mat_list": [{"id": 40801, "num": 1}],
        }, 100))
        donor_only = equipment.make_transaction(13058, {
            "equip_id": 14, "equip_list": [15], "mat_list": [],
            "target_level": 5, "break_times": 0,
        }, 101)
        self.assertIsNotNone(donor_only)
        self.assertEqual(donor_only["items"], [])
        equipment.validate_intent(donor_only)
        tampered = deepcopy(tx)
        tampered["items"] = [{"id": 40801, "num": 3}]
        with self.assertRaises(ValueError):
            equipment.validate_intent(tampered)
        malformed = deepcopy(tx)
        malformed["kind"] = []
        with self.assertRaises(ValueError):
            equipment.validate_intent(malformed)

    def test_wear_moves_between_heroes_and_displaces_slot_consistently(self):
        values, own = _fixture()
        projector = equipment.Projector(values)
        tx = equipment.make_transaction(13012, {"equip_id": 10, "hero_id": 222, "pos": 1}, 100)
        balance, source = _wallet()
        projector.apply(tx, own, values, balance, source)
        provider = projector.render_into({})[13009]
        self.assertEqual(_gear({13009: provider}, 10)["hero_id"], 222)
        self.assertEqual(_gear({13009: provider}, 11)["hero_id"], 111)
        by_hero = {row["hero_base_info"]["id"]: row for row in own["hero_info_list"]}
        self.assertEqual(by_hero[111]["equip"], [{"pos": 1, "equip_id": 11}])
        self.assertEqual(by_hero[222]["equip"], [{"pos": 1, "equip_id": 10}])

    def test_wearing_bag_item_returns_displaced_gear_to_bag(self):
        values, own = _fixture()
        _gear(values, 12)["prefab_id"] = _WEAR_A
        projector = equipment.Projector(values)
        tx = equipment.make_transaction(13012, {"equip_id": 12, "hero_id": 222, "pos": 1}, 100)
        balance, source = _wallet()
        projector.apply(tx, own, values, balance, source)
        provider = projector.render_into({})[13009]
        self.assertEqual(_gear({13009: provider}, 12)["hero_id"], 222)
        self.assertEqual(_gear({13009: provider}, 11)["hero_id"], 0)
        by_hero = {row["hero_base_info"]["id"]: row for row in own["hero_info_list"]}
        self.assertEqual(by_hero[222]["equip"], [{"pos": 1, "equip_id": 12}])

    def test_zero_equip_id_unloads_current_slot(self):
        values, own = _fixture()
        projector = equipment.Projector(values)
        tx = equipment.make_transaction(13012, {"equip_id": 0, "hero_id": 111, "pos": 1}, 100)
        self.assertEqual(tx["target_id"], 111)
        balance, source = _wallet()
        projector.apply(tx, own, values, balance, source)
        provider = projector.render_into({})[13009]
        self.assertEqual(_gear({13009: provider}, 10)["hero_id"], 0)
        by_hero = {row["hero_base_info"]["id"]: row for row in own["hero_info_list"]}
        self.assertEqual(by_hero[111]["equip"], [{"pos": 1, "equip_id": 0}])

    def test_unload_all_releases_every_target_gear_without_cost(self):
        values, own = _fixture()
        prefab_pos2 = _prefab(lambda row: row["pos"] == 2 and row["max_level"] == (10,))
        values[13009]["equip_list"].append({
            "equip_id": 17, "prefab_id": prefab_pos2, "exp": 0, "hero_id": 111,
            "is_lock": True, "now_break_level": 0, "enchant_slot_list": [],
        })
        own["hero_info_list"][0]["equip"].append({"pos": 2, "equip_id": 17})
        before_balance, before_source = _wallet()
        transaction = equipment.make_transaction(13018, {"hero_id": 111}, 100)

        self.assertEqual(transaction["kind"], "equip_unload_all")
        self.assertEqual(transaction["target_id"], 111)
        self.assertEqual(transaction["items"], [])
        self.assertIn(111, equipment.allowed_targets(values)["equip_unload_all"])
        equipment.validate_intent(transaction)

        projector = equipment.Projector(values)
        balance, source = _wallet()
        projector.apply(transaction, own, values, balance, source)

        provider = projector.render_into({})[13009]
        self.assertEqual(_gear({13009: provider}, 10)["hero_id"], 0)
        self.assertEqual(_gear({13009: provider}, 17)["hero_id"], 0)
        self.assertTrue(_gear({13009: provider}, 17)["is_lock"])
        self.assertEqual(_gear({13009: provider}, 11)["hero_id"], 222)
        by_hero = {row["hero_base_info"]["id"]: row for row in own["hero_info_list"]}
        self.assertEqual(by_hero[111]["equip"], [
            {"pos": 1, "equip_id": 0}, {"pos": 2, "equip_id": 0},
        ])
        self.assertEqual(by_hero[222]["equip"], [{"pos": 1, "equip_id": 11}])
        self.assertEqual((balance, source), (before_balance, before_source))

    def test_unload_all_rejects_empty_and_inconsistent_targets_atomically(self):
        values, own = _fixture()
        own["hero_info_list"].append({
            "hero_base_info": {"id": 333}, "unlock": 1, "equip": [],
        })
        values[14009] = deepcopy(own)
        empty = equipment.make_transaction(13018, {"hero_id": 333}, 100)
        # Seed eligibility is capability-based. Preview checks the dynamic
        # current equipment and provider references before committing.
        self.assertIn(333, equipment.allowed_targets(values)["equip_unload_all"])
        with self.assertRaisesRegex(ValueError, "unload-all-owner-inconsistent"):
            equipment.Projector(values).preview(empty, own, values)

        missing = equipment.make_transaction(13018, {"hero_id": 999}, 100)
        with self.assertRaisesRegex(ValueError, "unload-all-target-unowned"):
            equipment.Projector(values).preview(missing, own, values)

        values, own = _fixture()
        _gear(values, 10)["hero_id"] = 0
        transaction = equipment.make_transaction(13018, {"hero_id": 111}, 100)
        before = deepcopy((values, own))
        with self.assertRaisesRegex(ValueError, "unload-all-owner-inconsistent"):
            equipment.Projector(values).preview(transaction, own, values)
        self.assertEqual((values, own), before)

    def test_unlocked_empty_hero_can_wear_then_unload_all(self):
        values, own = _fixture()
        own["hero_info_list"].append({
            "hero_base_info": {"id": 333}, "unlock": 1, "equip": [],
        })
        values[14009] = deepcopy(own)
        # The selected item starts in the bag and is compatible with slot 1.
        _gear(values, 12)["prefab_id"] = _WEAR_A
        self.assertIn(333, equipment.allowed_targets(values)["equip_unload_all"])

        projector = equipment.Projector(values)
        balance, source = _wallet()
        wear = equipment.make_transaction(13012, {
            "equip_id": 12, "hero_id": 333, "pos": 1,
        }, 100)
        projector.apply(wear, own, values, balance, source)
        self.assertEqual(
            next(row for row in own["hero_info_list"]
                 if row["hero_base_info"]["id"] == 333)["equip"],
            [{"pos": 1, "equip_id": 12}],
        )
        self.assertEqual(_gear(projector.render_into({})[13009], 12)["hero_id"], 333)

        unload = equipment.make_transaction(13018, {"hero_id": 333}, 101)
        projector.apply(unload, own, values, balance, source)
        self.assertEqual(
            next(row for row in own["hero_info_list"]
                 if row["hero_base_info"]["id"] == 333)["equip"],
            [{"pos": 1, "equip_id": 0}],
        )
        # Assert the full commit pair: the 14009 reference and 13009 owner
        # are both cleared by this projection, with no callback replay needed.
        self.assertEqual(_gear(projector.render_into({})[13009], 12)["hero_id"], 0)
        self.assertEqual((balance, source), _wallet())

    def test_unload_all_rule_summary_has_independent_digest(self):
        self.assertEqual(
            equipment.EQUIP_UNLOAD_ALL_RULES_SHA256,
            "1d31ecce1babc6110bfeae4a2e954d54592adce9706d28efe35ed71c93ae2094",
        )

    def test_wearing_same_item_in_same_slot_is_idempotent(self):
        values, own = _fixture()
        before = deepcopy(values[13009]), deepcopy(own)
        projector = equipment.Projector(values)
        tx = equipment.make_transaction(13012, {"equip_id": 10, "hero_id": 111, "pos": 1}, 100)
        balance, source = _wallet()
        projector.apply(tx, own, values, balance, source)
        self.assertEqual(projector.render_into({})[13009], before[0])
        self.assertEqual(own, before[1])

    def test_public_preview_is_detached_and_shared_preview_clones_rows(self):
        values, own = _fixture()
        projector = equipment.Projector(values)
        tx = equipment.make_transaction(13016, {"equip_id": 12, "is_lock": True}, 100)
        before = deepcopy((values, own, projector._provider))

        public, public_own, _costs, _refunds = projector.preview(tx, own, values)
        _gear({13009: public._provider}, 12)["is_lock"] = False
        _gear({13009: public._provider}, 12)["enchant_slot_list"].append({"slot": 1})
        public_own["hero_info_list"][0]["equip"][0]["equip_id"] = 99
        self.assertEqual((values, own, projector._provider), before)

        shared, shared_own, _costs, _refunds = projector.preview(
            tx, own, values, shared=True,
        )
        self.assertIsNot(shared._provider, projector._provider)
        self.assertIsNot(shared._provider["equip_list"], projector._provider["equip_list"])
        self.assertTrue(all(
            candidate is not source
            for candidate, source in zip(
                shared._provider["equip_list"], projector._provider["equip_list"],
            )
        ))
        self.assertIs(
            shared._provider["equip_list"][0]["enchant_slot_list"],
            projector._provider["equip_list"][0]["enchant_slot_list"],
        )
        self.assertIs(shared_own, own)
        self.assertEqual((values, own, projector._provider), before)

        rendered = projector.render_into({})
        _gear(rendered, 12)["enchant_slot_list"].append({"slot": 2})
        self.assertEqual(projector._provider, before[2])

    def test_shared_wear_previews_do_not_interleave_own_mutations(self):
        values, own = _fixture()
        _gear(values, 12)["prefab_id"] = _WEAR_A
        projector = equipment.Projector(values)
        initial_own = deepcopy(own)
        first = equipment.make_transaction(
            13012, {"equip_id": 10, "hero_id": 222, "pos": 1}, 100,
        )
        second = equipment.make_transaction(
            13012, {"equip_id": 12, "hero_id": 222, "pos": 1}, 101,
        )

        after_first, own_after_first, _costs, _refunds = projector.preview(
            first, own, values, shared=True,
        )
        _after_second, own_after_second, _costs, _refunds = after_first.preview(
            second, own_after_first, values, shared=True,
        )

        self.assertIsNot(own_after_first, own)
        self.assertIsNot(own_after_second, own_after_first)
        self.assertEqual(own, initial_own)
        self.assertEqual(
            own_after_first["hero_info_list"][1]["equip"],
            [{"pos": 1, "equip_id": 10}],
        )
        self.assertEqual(
            own_after_second["hero_info_list"][1]["equip"],
            [{"pos": 1, "equip_id": 12}],
        )
        self.assertEqual(
            own_after_first["hero_info_list"][1]["equip"],
            [{"pos": 1, "equip_id": 10}],
        )

    def test_shared_failed_preview_and_apply_leave_all_inputs_unchanged(self):
        values, own = _fixture()
        projector = equipment.Projector(values)
        missing = equipment.make_transaction(
            13016, {"equip_id": 777, "is_lock": True}, 100,
        )
        balances, sources = _wallet()
        before = deepcopy((values, own, projector._provider, balances, sources))
        with self.assertRaisesRegex(ValueError, "lock-equip-unowned"):
            projector.preview(missing, own, values, shared=True)
        self.assertEqual((values, own, projector._provider, balances, sources), before)

        tx = equipment.make_transaction(13014, {
            "equip_id": 12, "equip_list": [], "mat_list": [{"id": 40801, "num": 2}],
        }, 100)
        balances[2] = 50
        before = deepcopy((values, own, projector._provider, balances, sources))
        with self.assertRaises(ValueError):
            projector.apply(tx, own, values, balances, sources)
        self.assertEqual((values, own, projector._provider, balances, sources), before)

    def test_lock_and_expense_update_provider_and_wallet(self):
        values, own = _fixture()
        projector = equipment.Projector(values)
        balance, source = _wallet()
        lock = equipment.make_transaction(13016, {"equip_id": 12, "is_lock": True}, 100)
        projector.apply(lock, own, values, balance, source)
        self.assertTrue(_gear(projector.render_into({})[13009], 12)["is_lock"])
        exp = equipment.make_transaction(13014, {
            "equip_id": 12, "equip_list": [], "mat_list": [{"id": 40801, "num": 2}],
        }, 101)
        projector.apply(exp, own, values, balance, source)
        self.assertEqual(_gear(projector.render_into({})[13009], 12)["exp"], 100)
        self.assertEqual(balance[2], 99900)
        self.assertEqual(balance[40801], 998)

    def test_expense_insufficient_balance_is_atomic(self):
        values, own = _fixture()
        projector = equipment.Projector(values)
        tx = equipment.make_transaction(13014, {
            "equip_id": 12, "equip_list": [], "mat_list": [{"id": 40801, "num": 2}],
        }, 100)
        balance, source = _wallet()
        balance[2] = 50
        provider_before, own_before, balance_before, source_before = (
            deepcopy(projector._provider), deepcopy(own), deepcopy(balance), deepcopy(source),
        )
        with self.assertRaises(ValueError):
            projector.apply(tx, own, values, balance, source)
        self.assertEqual(projector._provider, provider_before)
        self.assertEqual(own, own_before)
        self.assertEqual(balance, balance_before)
        self.assertEqual(source, source_before)

    def test_direct_break_uses_config_cost_and_user_level_gate(self):
        values, own = _fixture()
        projector = equipment.Projector(values)
        tx = equipment.make_transaction(13022, {"equip_id": 13}, 100)
        balance, source = _wallet()
        projector.apply(tx, own, values, balance, source)
        self.assertEqual(_gear(projector.render_into({})[13009], 13)["now_break_level"], 1)
        expected = dict(rules.BREAK_COSTS[rules.PREFABS[_BREAK]["break_cost"][0]])
        for item_id, amount in expected.items():
            self.assertEqual(balance[item_id], _wallet()[0][item_id] - amount)
        low_level_values, low_level_own = _fixture()
        low_level_values[12009]["user_level"] = 0
        low_level = equipment.Projector(low_level_values)
        low_balance, low_source = _wallet()
        before = deepcopy(low_balance)
        with self.assertRaises(ValueError):
            low_level.apply(tx, low_level_own, low_level_values, low_balance, low_source)
        self.assertEqual(low_balance, before)

    def test_one_key_uses_exact_target_threshold_and_rejects_unconfigured_target(self):
        values, own = _fixture()
        projector = equipment.Projector(values)
        tx = equipment.make_transaction(13058, {
            "equip_id": 14, "equip_list": [], "target_level": 5, "break_times": 0,
            "mat_list": [{"id": 40801, "num": 0}, {"id": 40802, "num": 2},
                         {"id": 40803, "num": 0}],
        }, 100)
        balance, source = _wallet()
        projector.apply(tx, own, values, balance, source)
        self.assertEqual(_gear(projector.render_into({})[13009], 14)["exp"],
                         rules.EXP_THRESHOLDS[2][4])
        self.assertEqual(balance[2], 99800)
        unsupported = equipment.make_transaction(13058, {
            "equip_id": 14, "equip_list": [], "target_level": 20, "break_times": 1,
            "mat_list": [{"id": 40803, "num": 1}, {"id": 40802, "num": 2},
                         {"id": 40801, "num": 1}],
        }, 101)
        self.assertIsNotNone(unsupported)
        with self.assertRaises(ValueError):
            projector.preview(unsupported, own, values)

    def test_one_key_break_costs_and_user_gate_are_atomic(self):
        values, own = _fixture()
        multi_break_prefab = _prefab(
            lambda row: row["star"] == 5 and len(row["max_level"]) == 6
            and row["max_level"][:4] == (10, 20, 30, 40)
        )
        row = _gear(values, 13)
        row["prefab_id"] = multi_break_prefab
        row["now_break_level"] = 0
        thresholds = rules.EXP_THRESHOLDS[5]
        row["exp"] = thresholds[9]
        need = thresholds[39] - row["exp"]
        tx = equipment.make_transaction(13058, {
            "equip_id": 13, "equip_list": [], "target_level": 40, "break_times": 3,
            "mat_list": _material_plan(need),
        }, 100)
        projector = equipment.Projector(values)
        balance, source = _wallet()
        before = dict(balance)

        self.assertEqual(projector.apply(tx, own, values, balance, source), [])

        updated = _gear(projector.render_into({})[13009], 13)
        self.assertEqual(updated["now_break_level"], 3)
        self.assertEqual(updated["exp"], thresholds[39])
        expected_costs = {40803: need // rules.EXP_ITEMS[40803],
                          2: need * rules.STRENGTH_GOLD_UNIT}
        for break_level in range(3):
            for item_id, amount in rules.BREAK_COSTS[
                    rules.PREFABS[multi_break_prefab]["break_cost"][break_level]]:
                expected_costs[item_id] = expected_costs.get(item_id, 0) + amount
        for item_id, amount in expected_costs.items():
            self.assertEqual(balance[item_id], before[item_id] - amount)

        for case in ("bad-count", "low-user-level"):
            failed_values, failed_own = _fixture()
            failed_row = _gear(failed_values, 13)
            failed_row["prefab_id"] = multi_break_prefab
            failed_row["now_break_level"] = 0
            failed_row["exp"] = thresholds[9]
            failed_tx = deepcopy(tx)
            failed_tx["timestamp"] = 101
            if case == "bad-count":
                failed_tx["request"]["break_times"] = 2
            else:
                failed_values[12009]["user_level"] = 0
            failed_projector = equipment.Projector(failed_values)
            failed_balance, failed_source = _wallet()
            snapshots = (deepcopy(failed_projector._provider), deepcopy(failed_own),
                         deepcopy(failed_balance), deepcopy(failed_source))
            with self.assertRaises(ValueError):
                failed_projector.apply(failed_tx, failed_own, failed_values,
                                       failed_balance, failed_source)
            self.assertEqual(failed_projector._provider, snapshots[0])
            self.assertEqual(failed_own, snapshots[1])
            self.assertEqual(failed_balance, snapshots[2])
            self.assertEqual(failed_source, snapshots[3])

    def test_one_key_rejects_underfilled_break_target_atomically(self):
        values, own = _fixture()
        row = _gear(values, 13)
        thresholds = rules.EXP_THRESHOLDS[5]
        row.update({"prefab_id": _HIGH_LEVEL, "now_break_level": 3,
                    "exp": thresholds[39], "race": 0})
        needed = thresholds[40] - row["exp"]
        selected = needed - rules.EXP_ITEMS[40801]
        self.assertGreater(selected, 0)
        tx = equipment.make_transaction(13058, {
            "equip_id": 13, "equip_list": [], "target_level": 41,
            "break_times": 1, "mat_list": _material_plan(selected),
        }, 100)
        projector = equipment.Projector(values)
        balance, source = _wallet()
        snapshots = (deepcopy(values), deepcopy(own), deepcopy(projector._provider),
                     deepcopy(balance), deepcopy(source))

        with self.assertRaisesRegex(ValueError, "one-key-material-underfilled"):
            projector.apply(tx, own, values, balance, source)

        self.assertEqual(values, snapshots[0])
        self.assertEqual(own, snapshots[1])
        self.assertEqual(projector._provider, snapshots[2])
        self.assertEqual(balance, snapshots[3])
        self.assertEqual(source, snapshots[4])

    def test_exp_overflow_refunds_material_and_ignores_zero_rows(self):
        values, own = _fixture()
        tx = equipment.make_transaction(13014, {
            "equip_id": 14, "equip_list": [],
            "mat_list": [{"id": 40803, "num": 0}, {"id": 40801, "num": 11}],
        }, 100)
        self.assertEqual(tx["request"]["mat_list"], [
            {"id": 40801, "num": 11}, {"id": 40803, "num": 0},
        ])
        self.assertEqual(tx["items"], [{"id": 40801, "num": 11}])
        projector = equipment.Projector(values)
        balance, source = _wallet()

        refunds = projector.apply(tx, own, values, balance, source)

        self.assertEqual(refunds, [{"id": 40802, "num": 1}])
        self.assertEqual(_gear(projector.render_into({})[13009], 14)["exp"],
                         rules.EXP_THRESHOLDS[2][9])
        self.assertEqual(balance[2], 100000 - rules.EXP_THRESHOLDS[2][9])
        self.assertEqual(balance[40801], 1000 - 11)
        self.assertEqual(balance[40802], 1001)
        self.assertEqual(balance[40803], 1000)

    def test_ordinary_exp_ack_carries_refunds_and_preview_resets_old_rows(self):
        values, own = _fixture()
        cap_exp = rules.EXP_THRESHOLDS[2][9]
        overflowing = equipment.make_transaction(13014, {
            "equip_id": 14, "equip_list": [],
            "mat_list": _material_plan(cap_exp + 100),
        }, 100)
        projector = equipment.Projector(values)
        with_refund, _own, _costs, refunds = projector.preview(
            overflowing, own, values,
        )
        self.assertEqual(refunds, {40802: 1})
        self.assertEqual(with_refund._response, {
            "result": 0, "mat_list": [{"id": 40802, "num": 1}],
        })

        # Reuse the returned projector for a distinct exact-fit upgrade. The
        # acknowledgement must describe this preview, not the earlier refund.
        exact = equipment.make_transaction(13014, {
            "equip_id": 12, "equip_list": [],
            "mat_list": _material_plan(rules.EXP_THRESHOLDS[2][1]),
        }, 101)
        without_refund, _own, _costs, refunds = with_refund.preview(
            exact, own, values,
        )
        self.assertEqual(refunds, {})
        self.assertEqual(without_refund._response, {"result": 0, "mat_list": []})

    def test_one_key_ack_carries_empty_and_nonempty_refund_rows(self):
        need = rules.EXP_THRESHOLDS[2][2]
        exact_values, exact_own = _fixture()
        exact = equipment.make_transaction(13058, {
            "equip_id": 14, "equip_list": [], "target_level": 3,
            "break_times": 0, "mat_list": _material_plan(need),
        }, 100)
        exact_preview, _own, _costs, exact_refunds = equipment.Projector(
            exact_values,
        ).preview(exact, exact_own, exact_values)
        self.assertEqual(exact_refunds, {})
        self.assertEqual(exact_preview._response, {"result": 0, "mat_list": []})

        values, own = _fixture()
        overflowing = equipment.make_transaction(13058, {
            "equip_id": 14, "equip_list": [], "target_level": 3,
            "break_times": 0, "mat_list": _material_plan(need + 100),
        }, 101)
        preview, _own, _costs, refunds = equipment.Projector(values).preview(
            overflowing, own, values,
        )
        self.assertEqual(refunds, {40802: 1})
        self.assertEqual(preview._response, {
            "result": 0, "mat_list": [{"id": 40802, "num": 1}],
        })

        failed = equipment.make_transaction(13058, {
            "equip_id": 14, "equip_list": [], "target_level": 3,
            "break_times": 0, "mat_list": _material_plan(need - 50),
        }, 102)
        with self.assertRaisesRegex(ValueError, "one-key-material-underfilled"):
            equipment.Projector(values).preview(failed, own, values)

    def test_ordinary_exp_consumes_donor_stored_exp_and_returns_overflow(self):
        values, own = _fixture()
        cap_exp = rules.EXP_THRESHOLDS[2][9]
        donor_exp = 50 + rules.BASE_EXP_BY_STAR[4]
        material_exp = cap_exp + 100 - donor_exp
        tx = equipment.make_transaction(13014, {
            "equip_id": 14, "equip_list": [15],
            "mat_list": _material_plan(material_exp),
        }, 100)
        projector = equipment.Projector(values)
        balance, source = _wallet()
        before = dict(balance)

        refunds = projector.apply(tx, own, values, balance, source)

        updated = _gear(projector.render_into({})[13009], 14)
        self.assertEqual(updated["exp"], cap_exp)
        self.assertNotIn(15, {row["equip_id"] for row in projector.render_into({})[13009]["equip_list"]})
        self.assertEqual(projector.consumed_equip_ids, (15,))
        self.assertEqual(refunds, [{"id": 40802, "num": 1}])
        self.assertEqual(balance[2], before[2] - cap_exp)
        mat_counts = {row["id"]: row["num"] for row in tx["request"]["mat_list"]}
        self.assertEqual(balance[40802], before[40802] - mat_counts.get(40802, 0) + 1)

    def test_ordinary_exp_returns_donor_break_costs_and_keeps_apply_atomic(self):
        values, own = _fixture()
        donor = _gear(values, 15)
        donor["now_break_level"] = 2
        donor_config = rules.PREFABS[donor["prefab_id"]]
        self.assertEqual(donor_config["star"], 4)
        self.assertEqual(donor_config["break_cost"][:2], (1001, 1002))

        cap_exp = rules.EXP_THRESHOLDS[2][9]
        donor_exp = donor["exp"] + rules.BASE_EXP_BY_STAR[4]
        material_exp = cap_exp + 100 - donor_exp
        tx = equipment.make_transaction(13014, {
            "equip_id": 14, "equip_list": [15],
            "mat_list": _material_plan(material_exp),
        }, 100)
        projector = equipment.Projector(values)
        balance, source = _wallet()
        before = dict(balance)

        refunds = projector.apply(tx, own, values, balance, source)

        expected_refunds = {40802: 1}
        for cost_id in rules.BREAK_COST_RETURN_COST_IDS_BY_STAR[4][:2]:
            for item_id, amount in rules.BREAK_COSTS[cost_id]:
                expected_refunds[item_id] = expected_refunds.get(item_id, 0) + amount
        self.assertEqual(refunds, [
            {"id": item_id, "num": amount}
            for item_id, amount in sorted(expected_refunds.items())
        ])
        expected_costs = {2: cap_exp}
        for row in tx["request"]["mat_list"]:
            if row["num"]:
                expected_costs[row["id"]] = row["num"]
        for item_id in before:
            self.assertEqual(
                balance[item_id],
                before[item_id] - expected_costs.get(item_id, 0)
                + expected_refunds.get(item_id, 0),
            )
        self.assertEqual(projector.discarded_exp, 0)
        self.assertEqual(projector.consumed_equip_ids, (15,))

        failed_values, failed_own = _fixture()
        _gear(failed_values, 15)["now_break_level"] = 2
        failed = equipment.make_transaction(13014, {
            "equip_id": 14, "equip_list": [15],
            "mat_list": _material_plan(material_exp),
        }, 101)
        failed_projector = equipment.Projector(failed_values)
        failed_balance, failed_source = _wallet()
        failed_balance[40501] = 0xFFFFFFFF
        snapshots = (deepcopy(failed_values), deepcopy(failed_own),
                     deepcopy(failed_projector._provider), deepcopy(failed_balance),
                     deepcopy(failed_source))
        with self.assertRaisesRegex(ValueError, "refund-overflow"):
            failed_projector.apply(failed, failed_own, failed_values,
                                   failed_balance, failed_source)
        self.assertEqual(failed_values, snapshots[0])
        self.assertEqual(failed_own, snapshots[1])
        self.assertEqual(failed_projector._provider, snapshots[2])
        self.assertEqual(failed_balance, snapshots[3])
        self.assertEqual(failed_source, snapshots[4])

    def test_refund_source_conflict_leaves_provider_and_wallet_unchanged(self):
        values, own = _fixture()
        tx = equipment.make_transaction(13014, {
            "equip_id": 14, "equip_list": [], "mat_list": [{"id": 40801, "num": 11}],
        }, 100)
        projector = equipment.Projector(values)
        balance, source = _wallet()
        source[40802] = 15009
        snapshots = (deepcopy(projector._provider), deepcopy(own),
                     deepcopy(balance), deepcopy(source))

        with self.assertRaises(ValueError):
            projector.apply(tx, own, values, balance, source)

        self.assertEqual(projector._provider, snapshots[0])
        self.assertEqual(own, snapshots[1])
        self.assertEqual(balance, snapshots[2])
        self.assertEqual(source, snapshots[3])

    def test_legacy_exact_exp_and_one_key_ledger_rows_keep_semantics(self):
        values, own = _fixture()
        balance, source = _wallet()
        projector = equipment.Projector(values)
        exp_row = {
            "kind": "equip_exp", "target_id": 14,
            "items": [{"id": 40801, "num": 1}], "timestamp": 100,
            "request": {"equip_id": 14, "equip_list": [],
                        "mat_list": [{"id": 40801, "num": 1}]},
        }
        one_key_row = {
            "kind": "equip_one_key", "target_id": 12,
            "items": [{"id": 40802, "num": 2}], "timestamp": 101,
            "request": {"equip_id": 12, "equip_list": [], "target_level": 5,
                        "break_times": 0,
                        "mat_list": [{"id": 40802, "num": 2}]},
        }
        equipment.validate_intent(exp_row)
        equipment.validate_intent(one_key_row)

        self.assertEqual(projector.apply(exp_row, own, values, balance, source), [])
        self.assertEqual(projector.apply(one_key_row, own, values, balance, source), [])

        self.assertEqual(_gear(projector.render_into({})[13009], 14)["exp"], 50)
        self.assertEqual(_gear(projector.render_into({})[13009], 12)["exp"],
                         rules.EXP_THRESHOLDS[2][4])
        self.assertEqual(balance[2], 100000 - 50 - rules.EXP_THRESHOLDS[2][4])
        self.assertEqual(balance[40801], 999)
        self.assertEqual(balance[40802], 998)

    def test_one_key_accepts_captured_50_exp_material_plans(self):
        values, own = _fixture()
        star5_prefab = _prefab(lambda row: row["star"] == 5 and len(row["max_level"]) >= 4
                               and row["max_level"][3] == 40)
        thresholds = rules.EXP_THRESHOLDS[5]
        row = _gear(values, 14)
        row["prefab_id"] = star5_prefab
        row["now_break_level"] = 3
        row["exp"] = thresholds[30] - 350
        projector = equipment.Projector(values)
        balance, source = _wallet()

        # These are the two captured one-key request plans: the client selected
        # only 50-exp materials even though larger denominations exist.
        first = equipment.make_transaction(13058, {
            "equip_id": 14, "equip_list": [], "target_level": 31, "break_times": 0,
            "mat_list": [{"id": 40801, "num": 7}, {"id": 40802, "num": 0},
                         {"id": 40803, "num": 0}],
        }, 100)
        projector.apply(first, own, values, balance, source)
        self.assertEqual(_gear(projector.render_into({})[13009], 14)["exp"], thresholds[30])

        second = equipment.make_transaction(13058, {
            "equip_id": 14, "equip_list": [], "target_level": 40, "break_times": 0,
            "mat_list": [{"id": 40801, "num": 63}, {"id": 40802, "num": 0},
                         {"id": 40803, "num": 0}],
        }, 101)
        projector.apply(second, own, values, balance, source)
        self.assertEqual(_gear(projector.render_into({})[13009], 14)["exp"], thresholds[39])
        self.assertEqual(balance[2], 100000 - 350 - 3150)
        self.assertEqual(balance[40801], 1000 - 7 - 63)

    def test_one_key_donor_overage_and_incremental_break_from_nonzero_stage(self):
        values, own = _fixture()
        row = _gear(values, 13)
        thresholds = rules.EXP_THRESHOLDS[5]
        _gear(values, 15)["now_break_level"] = 1
        row.update({"prefab_id": _HIGH_LEVEL, "now_break_level": 3,
                    "exp": thresholds[39], "race": 3})
        need = thresholds[40] - row["exp"]
        donor_exp = 50 + rules.BASE_EXP_BY_STAR[4]
        material_exp = need + 50 - donor_exp
        self.assertGreaterEqual(material_exp, 0)
        tx = equipment.make_transaction(13058, {
            "equip_id": 13, "equip_list": [15], "target_level": 41,
            "break_times": 1, "mat_list": _material_plan(material_exp),
        }, 100)
        projector = equipment.Projector(values)
        balance, source = _wallet()
        before = dict(balance)

        refunds = projector.apply(tx, own, values, balance, source)

        updated = _gear(projector.render_into({})[13009], 13)
        self.assertEqual(updated["now_break_level"], 4)
        self.assertEqual(updated["exp"], thresholds[40])
        self.assertNotIn(15, {r["equip_id"] for r in projector.render_into({})[13009]["equip_list"]})
        self.assertEqual(projector.consumed_equip_ids, (15,))
        self.assertEqual(projector.discarded_exp, 0)
        self.assertEqual(refunds, [{"id": 40801, "num": 1}])
        self.assertEqual(balance[2], before[2] - need - 2000)
        mat_40801 = next(row["num"] for row in tx["request"]["mat_list"]
                         if row["id"] == 40801)
        self.assertEqual(balance[40801], before[40801] - mat_40801 + 1)
        self.assertEqual(balance[40504], before[40504] - 6)
        self.assertEqual(balance[40501], before[40501])
        self.assertEqual(balance[40502], before[40502])

    def test_donor_experience_remainder_below_50_is_recorded_as_discarded(self):
        values, own = _fixture()
        need = rules.EXP_THRESHOLDS[2][4]
        donor_exp = 25 + rules.BASE_EXP_BY_STAR[3]
        material_exp = need + 25 - donor_exp
        self.assertGreaterEqual(material_exp, 0)
        tx = equipment.make_transaction(13058, {
            "equip_id": 14, "equip_list": [16], "target_level": 5,
            "break_times": 0, "mat_list": _material_plan(material_exp),
        }, 100)
        projector = equipment.Projector(values)
        balance, source = _wallet()

        refunds = projector.apply(tx, own, values, balance, source)

        self.assertEqual(refunds, [])
        self.assertEqual(projector.discarded_exp, 25)
        self.assertEqual(projector.consumed_equip_ids, (16,))
        self.assertEqual(_gear(projector.render_into({})[13009], 14)["exp"], need)
        self.assertEqual(balance[2], 100000 - need)

    def test_donor_validation_rejects_self_missing_locked_hero_proposal_and_quality_atomically(self):
        cases = ("self", "missing", "locked", "hero-owner", "hero-reference",
                 "proposal-reference", "five-star")
        for case in cases:
            with self.subTest(case=case):
                values, own = _fixture()
                donor_id = 15
                if case == "self":
                    donor_id = 14
                elif case == "missing":
                    donor_id = 777
                elif case == "locked":
                    _gear(values, donor_id)["is_lock"] = True
                elif case == "hero-owner":
                    _gear(values, donor_id)["hero_id"] = 111
                elif case == "hero-reference":
                    own["hero_info_list"][1]["equip"].append(
                        {"pos": 2, "equip_id": donor_id},
                    )
                elif case == "proposal-reference":
                    own["proposal_list"].append({
                        "id": 1, "name": "test", "equip": [{"pos": 1, "equip_id": donor_id}],
                    })
                elif case == "five-star":
                    _gear(values, donor_id)["prefab_id"] = _HIGH_LEVEL

                tx = equipment.make_transaction(13014, {
                    "equip_id": 14, "equip_list": [donor_id], "mat_list": [],
                }, 100)
                self.assertIsNotNone(tx)
                projector = equipment.Projector(values)
                balance, source = _wallet()
                before = (deepcopy(values), deepcopy(own), deepcopy(projector._provider),
                          deepcopy(balance), deepcopy(source))

                with self.assertRaises(ValueError):
                    projector.apply(tx, own, values, balance, source)

                self.assertEqual(values, before[0])
                self.assertEqual(own, before[1])
                self.assertEqual(projector._provider, before[2])
                self.assertEqual(balance, before[3])
                self.assertEqual(source, before[4])

    def test_donor_shared_preview_isolated_and_failed_break_cost_is_atomic(self):
        values, own = _fixture()
        tx = equipment.make_transaction(13014, {
            "equip_id": 14, "equip_list": [15], "mat_list": [],
        }, 100)
        projector = equipment.Projector(values)
        trial, own_candidate, _costs, _refunds = projector.preview(
            tx, own, values, shared=True,
        )
        self.assertIs(own_candidate, own)
        self.assertEqual(trial.consumed_equip_ids, (15,))
        self.assertNotIn(15, {r["equip_id"] for r in trial._provider["equip_list"]})
        self.assertIn(15, {r["equip_id"] for r in values[13009]["equip_list"]})
        self.assertIn(15, {r["equip_id"] for r in projector._provider["equip_list"]})

        values, own = _fixture()
        target = _gear(values, 13)
        thresholds = rules.EXP_THRESHOLDS[5]
        target.update({"prefab_id": _HIGH_LEVEL, "now_break_level": 3,
                       "exp": thresholds[39], "race": 3})
        need = thresholds[40] - target["exp"]
        donor_exp = 50 + rules.BASE_EXP_BY_STAR[4]
        material_exp = need + 50 - donor_exp
        failed = equipment.make_transaction(13058, {
            "equip_id": 13, "equip_list": [15], "target_level": 41,
            "break_times": 1, "mat_list": _material_plan(material_exp),
        }, 101)
        projector = equipment.Projector(values)
        balance, source = _wallet()
        balance[40504] = 0
        before = (deepcopy(values), deepcopy(own), deepcopy(projector._provider),
                  deepcopy(balance), deepcopy(source))

        with self.assertRaisesRegex(ValueError, "inventory-insufficient"):
            projector.apply(failed, own, values, balance, source)

        self.assertEqual(values, before[0])
        self.assertEqual(own, before[1])
        self.assertEqual(projector._provider, before[2])
        self.assertEqual(balance, before[3])
        self.assertEqual(source, before[4])

    def test_one_key_above_40_accepts_zero_race_and_preserves_break_count(self):
        values, own = _fixture()
        row = _gear(values, 13)
        thresholds = rules.EXP_THRESHOLDS[5]
        row.update({"prefab_id": _HIGH_LEVEL, "now_break_level": 3,
                    "exp": thresholds[39], "race": 0})
        projector = equipment.Projector(values)
        balance, source = _wallet()
        first_need = thresholds[40] - row["exp"]

        first = equipment.make_transaction(13058, {
            "equip_id": 13, "equip_list": [], "target_level": 41, "break_times": 1,
            "mat_list": _material_plan(first_need),
        }, 100)
        self.assertIsNotNone(first)
        projector.apply(first, own, values, balance, source)
        updated = _gear(projector.render_into({})[13009], 13)
        self.assertEqual(updated["now_break_level"], 4)
        self.assertEqual(updated["exp"], thresholds[40])
        self.assertEqual(balance[2], 100000 - first_need - 2000)
        self.assertEqual(balance[40504], 1000 - 6)

        second_need = thresholds[41] - thresholds[40]
        second = equipment.make_transaction(13058, {
            "equip_id": 13, "equip_list": [], "target_level": 42, "break_times": 0,
            "mat_list": _material_plan(second_need),
        }, 101)
        self.assertIsNotNone(second)
        projector.apply(second, own, values, balance, source)
        updated = _gear(projector.render_into({})[13009], 13)
        self.assertEqual(updated["now_break_level"], 4)
        self.assertEqual(updated["exp"], thresholds[41])
        self.assertEqual(balance[2], 100000 - first_need - 2000 - second_need)

    def test_one_key_level_60_sums_final_two_break_cost_stages(self):
        values, own = _fixture()
        row = _gear(values, 13)
        thresholds = rules.EXP_THRESHOLDS[5]
        row.update({"prefab_id": _HIGH_LEVEL, "now_break_level": 3,
                    "exp": thresholds[39], "race": 3})
        need = thresholds[59] - row["exp"]
        tx = equipment.make_transaction(13058, {
            "equip_id": 13, "equip_list": [], "target_level": 60, "break_times": 2,
            "mat_list": _material_plan(need),
        }, 100)
        self.assertIsNotNone(tx)
        projector = equipment.Projector(values)
        balance, source = _wallet()
        projector.apply(tx, own, values, balance, source)

        updated = _gear(projector.render_into({})[13009], 13)
        self.assertEqual(updated["now_break_level"], 5)
        self.assertEqual(updated["exp"], thresholds[59])
        self.assertEqual(balance[2], 100000 - need - 2000 - 3000)
        self.assertEqual(balance[40504], 1000 - 6 - 18)

    def test_one_key_above_40_rejects_unknown_or_missing_race_atomically(self):
        for race in (6, None):
            with self.subTest(race=race):
                values, own = _fixture()
                row = _gear(values, 13)
                thresholds = rules.EXP_THRESHOLDS[5]
                row.update({"prefab_id": _HIGH_LEVEL, "now_break_level": 3,
                            "exp": thresholds[39]})
                if race is None:
                    row.pop("race", None)
                else:
                    row["race"] = race
                tx = equipment.make_transaction(13058, {
                    "equip_id": 13, "equip_list": [], "target_level": 41,
                    "break_times": 1,
                    "mat_list": _material_plan(thresholds[40] - row["exp"]),
                }, 100)
                self.assertIsNotNone(tx)
                projector = equipment.Projector(values)
                balance, source = _wallet()
                before = (deepcopy(projector._provider), deepcopy(own),
                          deepcopy(balance), deepcopy(source))

                with self.assertRaises(ValueError):
                    projector.apply(tx, own, values, balance, source)

                self.assertEqual(projector._provider, before[0])
                self.assertEqual(own, before[1])
                self.assertEqual(balance, before[2])
                self.assertEqual(source, before[3])

    def test_one_key_level_above_60_remains_outside_the_static_curve(self):
        tx = equipment.make_transaction(13058, {
            "equip_id": 13, "equip_list": [], "target_level": 61, "break_times": 5,
            "mat_list": [{"id": 40803, "num": 1}],
        }, 100)
        self.assertIsNone(tx)


class EngravingRecommendationTests(unittest.TestCase):
    def test_source_fingerprint_preserves_recommendation_values_and_order(self):
        payload = rules.engraving_recommendations()
        actual = sha256(json.dumps(
            payload, separators=(",", ":"), ensure_ascii=True,
        ).encode("ascii")).hexdigest()
        self.assertEqual(
            rules.ENGRAVING_RECOMMENDATION_SOURCE_COMMIT,
            "9702320e9e33bae80e06d411d55520b2bdec2584",
        )
        self.assertEqual(
            rules.ENGRAVING_RECOMMENDATION_SOURCE_FILE,
            "v5_server/data/culture_gravure_12097.json",
        )
        self.assertEqual(rules.ENGRAVING_RECOMMENDATION_LICENSE, "NCR-1.0")
        self.assertEqual(
            rules.ENGRAVING_RECOMMENDATION_SOURCE_SHA256,
            "108e85f431815cc08e862e918edfef25843ce609936c6736842770537ca744e9",
        )
        self.assertEqual(
            rules.ENGRAVING_RECOMMENDATION_DATA_SHA256,
            "7fb981dac6dccb472b62d61ff83350f80977f9272876efb97a626fb73718ec63",
        )
        self.assertEqual(actual, rules.ENGRAVING_RECOMMENDATION_DATA_SHA256)
        self.assertEqual(
            rules.RULES_SHA256,
            "f9c7ff5b6b869833ea305c3212a83845f1cbe25b9a32a06952d80ff607b91d1d",
        )

    def test_wire_shape_is_nonempty_and_includes_the_fresh_starter_role(self):
        payload = rules.engraving_recommendations()
        fields = ("astro", "common_equip", "omega_equip")
        self.assertEqual(tuple(payload), fields)
        role_sets = []
        for field in fields:
            rows = payload[field]
            self.assertEqual(len(rows), 84)
            self.assertEqual(rows[0]["id"], 1013)
            self.assertEqual(rows[-1]["id"], 1132)
            role_ids = [row["id"] for row in rows]
            self.assertEqual(len(role_ids), len(set(role_ids)))
            role_sets.append(set(role_ids))
            for row in rows:
                self.assertEqual(set(row), {"id", "rate_list"})
                self.assertIs(type(row["id"]), int)
                self.assertGreater(row["id"], 0)
                self.assertTrue(row["rate_list"])
                for rate_row in row["rate_list"]:
                    self.assertEqual(set(rate_row), {"rate", "id_list"})
                    self.assertIs(type(rate_row["rate"]), int)
                    self.assertGreaterEqual(rate_row["rate"], 0)
                    self.assertLessEqual(rate_row["rate"], 0xFFFFFFFF)
                    self.assertIs(type(rate_row["id_list"]), list)
                    self.assertTrue(rate_row["id_list"])
                    self.assertTrue(all(type(value) is int and value > 0
                                        for value in rate_row["id_list"]))
        self.assertEqual(role_sets[0], role_sets[1])
        self.assertEqual(role_sets[0], role_sets[2])
        self.assertEqual({
            field: len(next(row["rate_list"] for row in payload[field]
                            if row["id"] == 1084))
            for field in fields
        }, {"astro": 3, "common_equip": 1, "omega_equip": 1})

    def test_recommendations_close_over_fixed_307_321_role_astro_and_prefab_tables(self):
        payload = rules.engraving_recommendations()
        for field in ("astro", "common_equip", "omega_equip"):
            for row in payload[field]:
                hero_id = row["id"]
                self.assertIn(hero_id, astrolabe_rules.HEROES)
                for rate_row in row["rate_list"]:
                    ids = rate_row["id_list"]
                    self.assertEqual(len(ids), len(set(ids)))
                    if field == "astro":
                        for node_id in ids:
                            self.assertIn(node_id, astrolabe_rules.NODES)
                            self.assertIn(hero_id, astrolabe_rules.NODES[node_id][0])
                    else:
                        self.assertEqual(len(ids), 6)
                        self.assertTrue(all(prefab_id in rules.PREFABS
                                            for prefab_id in ids))
                        self.assertTrue(all(prefab_id in rules.PREFAB_SUITS
                                            for prefab_id in ids))
                        self.assertEqual(
                            {rules.PREFABS[prefab_id]["pos"] for prefab_id in ids},
                            {1, 2, 3, 4, 5, 6},
                        )
        # Recommendation lists intentionally mix suits; no same-suit requirement applies.

    def test_builder_returns_detached_wire_values(self):
        first = rules.engraving_recommendations()
        second = rules.engraving_recommendations()
        baseline = deepcopy(second)
        first["astro"][0]["rate_list"][0]["id_list"][0] = 0
        first["common_equip"].clear()
        first["omega_equip"][0]["id"] = 0
        self.assertEqual(second, baseline)
        self.assertEqual(rules.engraving_recommendations(), baseline)


if __name__ == "__main__":
    unittest.main()
