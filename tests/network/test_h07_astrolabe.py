from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h07_astrolabe as astrolabe
from v5_server.business import h07_character_growth_rules as growth_rules
from v5_server.business import h07_gear_rpc as gear_rpc
from v5_server.business import h07_role_transactions as role_transactions


def fixture(hero_ids=(1001, 1011)):
    hero_rows = []
    teaching_rows = []
    for hero_id in hero_ids:
        skills = astrolabe.rules.HEROES[hero_id][1]
        stage_id = astrolabe.rules.HEROES[hero_id][3]
        hero_rows.append({
            "unlock": 1,
            "clear_times": 100,
            "hero_base_info": {
                "id": hero_id,
                "star": 600,
                "break_level": 5,
                "weapon_module_level": 0,
                "weapon": {
                    "exp": growth_rules.WEAPON_LEVEL_EXP_SUM[-1],
                    "breakthrough": len(growth_rules.WEAPON_EXP_LIMITS) - 1,
                },
                "skill": [{"skill_id": skill_id, "skill_level": 20} for skill_id in skills],
                "unlock_astrolabe": [],
                "using_astrolabe": [],
            },
        })
        teaching_rows.append({
            "hero_id": hero_id,
            "stage_list": [{"id": stage_id, "clear_times": 1}],
        })
    chapter_ids = {
        params[0]
        for kind, params in astrolabe.rules.CONDITIONS.values()
        if kind == 1011 and params
    }
    return {
        14009: {"hero_info_list": hero_rows, "archives": []},
        15009: {"currency_list": [{"id": 2, "num": 100000}]},
        24009: {"user_chapter_list": [{"id": stage_id, "clear_times": 1}
                                      for stage_id in sorted(chapter_ids)]},
        47003: {"hero_teaching_list": teaching_rows},
    }


def hero(values, hero_id):
    return next(row for row in values[14009]["hero_info_list"]
                if row["hero_base_info"]["id"] == hero_id)


def node_for(hero_id, *, pos=None, condition_type=None, suit=None):
    rows = []
    for node_id, row in astrolabe.rules.NODES.items():
        owners, suit_id, node_pos, predecessor, condition_id, _item, _amount = row
        if hero_id not in owners:
            continue
        if pos is not None and node_pos != pos:
            continue
        if suit is not None and suit_id != suit:
            continue
        if condition_type is not None and astrolabe.rules.CONDITIONS[condition_id][0] != condition_type:
            continue
        rows.append((node_id, row))
    if not rows:
        raise AssertionError("frozen rules do not contain requested test node")
    return min(rows)


class AstrolabeTests(unittest.TestCase):
    def test_rpc_contract_targets_and_shared_suit_ownership(self):
        values = fixture((1001, 1036, 1037))
        self.assertEqual(set(astrolabe.RPC_SPECS), {14026, 14028, 14038, 14040, 71116})
        targets = astrolabe.allowed_targets(values)
        self.assertEqual(targets["astrolabe_unlock"], set(astrolabe.rules.NODES))
        self.assertEqual(targets["astrolabe_equip_all"], set(astrolabe.rules.HEROES))
        self.assertEqual(targets["astrolabe_equip_by_list"], set(astrolabe.rules.HEROES))
        shared = next(node for node, row in astrolabe.rules.NODES.items()
                      if row[0] == (1036, 1037))
        transaction = astrolabe.make_transaction(14026, {"id": 1037, "astrolabe_id": shared}, 100)
        self.assertIsNotNone(transaction)
        self.assertEqual(transaction["items"], [{"id": 2, "num": astrolabe.rules.NODES[shared][6]}])
        self.assertEqual(astrolabe.make_transaction(
            14026, {"id": 1035, "astrolabe_id": shared}, 100), None)

    def test_batch_equip_replaces_ordered_list_and_empty_list_clears_idempotently(self):
        values = fixture((1001,))
        hero_id = 1001
        suit_id = astrolabe.rules.HEROES[hero_id][4][0]
        suite = [node_id for node_id in astrolabe._SUIT_NODES[suit_id]
                 if hero_id in astrolabe.rules.NODES[node_id][0]]
        self.assertGreaterEqual(len(suite), 2)
        ordered = [suite[1], suite[0]]
        base = hero(values, hero_id)["hero_base_info"]
        base["unlock_astrolabe"] = list(suite)
        initial = deepcopy(values[14009])

        transaction = astrolabe.make_transaction(
            71116, {"hero_id": hero_id, "astrolabe_id_list": ordered}, 100,
        )
        self.assertEqual(transaction["kind"], "astrolabe_equip_by_list")
        self.assertEqual(transaction["target_id"], hero_id)
        self.assertEqual(transaction["items"], [])
        self.assertEqual(transaction["request"]["astrolabe_id_list"], ordered)
        self.assertIs(gear_rpc.module_for_kind(transaction["kind"]), astrolabe)

        projector = astrolabe.Projector(values)
        _next, candidate, costs, refunds = projector.preview(
            transaction, values[14009], values,
        )
        self.assertEqual(values[14009], initial)
        self.assertEqual(costs, {})
        self.assertEqual(refunds, {})
        self.assertEqual(hero({14009: candidate}, hero_id)["hero_base_info"]["using_astrolabe"], ordered)

        balances, sources = {}, {}
        projector.apply(transaction, values[14009], values, balances, sources)
        equipped = deepcopy(values[14009])
        self.assertEqual(hero(values, hero_id)["hero_base_info"]["using_astrolabe"], ordered)
        projector.apply(transaction, values[14009], values, balances, sources)
        self.assertEqual(values[14009], equipped)

        empty = astrolabe.make_transaction(
            71116, {"hero_id": hero_id, "astrolabe_id_list": []}, 101,
        )
        omitted = astrolabe.make_transaction(71116, {"hero_id": hero_id}, 102)
        self.assertEqual(omitted["request"]["astrolabe_id_list"], [])
        projector.apply(empty, values[14009], values, balances, sources)
        cleared = deepcopy(values[14009])
        self.assertEqual(hero(values, hero_id)["hero_base_info"]["using_astrolabe"], [])
        projector.apply(empty, values[14009], values, balances, sources)
        self.assertEqual(values[14009], cleared)
        self.assertEqual((balances, sources), ({}, {}))
        self.assertEqual(astrolabe.HERO_NOTIFY_EXCLUDED_KINDS,
                         frozenset({"astrolabe_equip_by_list"}))

    def test_current_configuration_preserves_missing_fields_and_checks_ownership(self):
        own = fixture((1001,))[14009]
        hero = own["hero_info_list"][0]
        base = hero["hero_base_info"]
        base.pop("unlock_astrolabe", None)
        base.pop("using_astrolabe", None)
        empty = {"hero_id": 1001, "astrolabe_id_list": []}
        self.assertTrue(astrolabe.already_equipped(own, empty))
        self.assertNotIn("unlock_astrolabe", base)
        node, _ = node_for(1001, pos=1)
        base["using_astrolabe"] = [node]
        self.assertFalse(astrolabe.already_equipped(own, empty))
        self.assertTrue(astrolabe.already_equipped(own, dict(empty, astrolabe_id_list=[node])))
        hero["unlock"] = 0
        with self.assertRaisesRegex(ValueError, "hero-unowned"):
            astrolabe.already_equipped(own, empty)

    def test_batch_equip_rejects_bad_lists_and_keeps_failed_projection_atomic(self):
        values = fixture((1001,))
        first, _ = node_for(1001, pos=1)
        other, _ = node_for(1011, pos=1)
        own_nodes = [node for node, row in astrolabe.rules.NODES.items()
                     if 1001 in row[0]]
        capacity = astrolabe._MAX_NODES[astrolabe.rules.HEROES[1001][0]]

        for request in (
            {"hero_id": 1001, "astrolabe_id_list": None},
            {"hero_id": 1001, "astrolabe_id_list": [True]},
            {"hero_id": 1001, "astrolabe_id_list": [1.0]},
            {"hero_id": 1001, "astrolabe_id_list": [999999999]},
            {"hero_id": 1001, "astrolabe_id_list": [other]},
            {"hero_id": 1001, "astrolabe_id_list": [first, first]},
            {"hero_id": 1001, "astrolabe_id_list": own_nodes[:capacity + 1]},
            {"hero_id": 0x100000000, "astrolabe_id_list": []},
            {"hero_id": 999999, "astrolabe_id_list": []},
        ):
            with self.subTest(request=request):
                self.assertIsNone(astrolabe.make_transaction(71116, request, 100))

        transaction = astrolabe.make_transaction(
            71116, {"hero_id": 1001, "astrolabe_id_list": [first]}, 100,
        )
        own = deepcopy(values[14009])
        balances, sources = {2: 100}, {2: 15009}
        before = deepcopy((own, balances, sources))
        with self.assertRaisesRegex(ValueError, "node-locked"):
            astrolabe.Projector(values).apply(transaction, own, values, balances, sources)
        self.assertEqual((own, balances, sources), before)

        base = hero(values, 1001)
        base["unlock"] = 0
        base["hero_base_info"]["unlock_astrolabe"] = [first]
        own = deepcopy(values[14009])
        before = deepcopy((own, balances, sources))
        with self.assertRaisesRegex(ValueError, "hero-unowned"):
            astrolabe.Projector(values).apply(transaction, own, values, balances, sources)
        self.assertEqual((own, balances, sources), before)

    def test_batch_equip_interleaves_with_old_kinds_and_replays_cold(self):
        values = fixture((1001,))
        first, first_rule = node_for(1001, pos=1)
        second, second_rule = node_for(1001, pos=2, suit=first_rule[1])
        self.assertEqual(second_rule[3], first)
        transactions = [
            astrolabe.make_transaction(14026, {"id": 1001, "astrolabe_id": first}, 100),
            astrolabe.make_transaction(14026, {"id": 1001, "astrolabe_id": second}, 101),
            astrolabe.make_transaction(
                14028, {"id": 1001, "astrolabe_id": first, "operation": 1}, 102,
            ),
            astrolabe.make_transaction(
                71116, {"hero_id": 1001, "astrolabe_id_list": [second, first]}, 103,
            ),
            astrolabe.make_transaction(
                14028, {"id": 1001, "astrolabe_id": first, "operation": 2}, 104,
            ),
        ]
        self.assertTrue(all(transaction is not None for transaction in transactions))
        ledger = {"role_transactions": transactions}
        balances, sources = {2: 100000}, {2: 15009}

        first_projection = role_transactions.project_role_transactions(
            deepcopy(values), ledger, 1000, balances, sources,
        )
        cold_ledger = json.loads(json.dumps(ledger))
        cold_projection = role_transactions.project_role_transactions(
            deepcopy(values), {"role_transactions": cold_ledger["role_transactions"]},
            1000, balances, sources,
        )

        self.assertEqual(first_projection, cold_projection)
        projected_hero = hero({14009: first_projection[0]}, 1001)
        self.assertEqual(projected_hero["hero_base_info"]["using_astrolabe"], [second])
        self.assertEqual(projected_hero["hero_base_info"]["unlock_astrolabe"], [first, second])
        self.assertEqual(first_projection[1], {2: 100000 - transactions[0]["items"][0]["num"]
                                               - transactions[1]["items"][0]["num"]})
        self.assertEqual(first_projection[2], {2: 15009})
        self.assertEqual(len(first_projection[3]), len(transactions))

    def test_two_heroes_unlock_independently_and_preview_is_detached(self):
        values = fixture()
        own = deepcopy(values[14009])
        projector = astrolabe.Projector(values)
        tx_a = astrolabe.make_transaction(14026, {"id": 1001, "astrolabe_id": node_for(1001, pos=1)[0]}, 100)
        tx_b = astrolabe.make_transaction(14026, {"id": 1011, "astrolabe_id": node_for(1011, pos=1)[0]}, 101)
        before = deepcopy(own)
        _next, candidate, costs, refunds = projector.preview(tx_a, own, values)
        self.assertEqual(own, before)
        self.assertIsNot(candidate, own)
        self.assertEqual(costs, {2: tx_a["items"][0]["num"]})
        self.assertEqual(refunds, {})
        balances, sources = {2: 10000}, {2: 15009}
        projector.apply(tx_a, own, values, balances, sources)
        projector.apply(tx_b, own, values, balances, sources)
        self.assertEqual(hero({14009: own}, 1001)["hero_base_info"]["unlock_astrolabe"], [tx_a["target_id"]])
        self.assertEqual(hero({14009: own}, 1011)["hero_base_info"]["unlock_astrolabe"], [tx_b["target_id"]])
        self.assertEqual(balances[2], 10000 - sum(item["num"] for tx in (tx_a, tx_b) for item in tx["items"]))

    def test_static_predecessor_blocks_implicit_unlock(self):
        values = fixture((1001,))
        first, first_row = node_for(1001, pos=1)
        second, second_row = node_for(1001, pos=2, suit=first_row[1])
        self.assertEqual(second_row[3], first)
        tx = astrolabe.make_transaction(14026, {"id": 1001, "astrolabe_id": second}, 100)
        with self.assertRaisesRegex(ValueError, "prerequisite-unmet"):
            astrolabe.Projector(values).preview(tx, values[14009], values)
        self.assertEqual(hero(values, 1001)["hero_base_info"]["unlock_astrolabe"], [])

    def test_unowned_hero_and_wrong_node_owner_reject(self):
        values = fixture((1001,))
        values[14009]["hero_info_list"][0]["unlock"] = 0
        node_id, _ = node_for(1001, pos=1)
        tx = astrolabe.make_transaction(14026, {"id": 1001, "astrolabe_id": node_id}, 100)
        with self.assertRaisesRegex(ValueError, "hero-unowned"):
            astrolabe.Projector(values).preview(tx, values[14009], values)
        other_node, _ = node_for(1011, pos=1)
        self.assertIsNone(astrolabe.make_transaction(
            14026, {"id": 1001, "astrolabe_id": other_node}, 100))

    def test_external_conditions_are_strict_but_task_hook_skips_only_seed_progress(self):
        values = fixture((1001,))
        node_id, row = node_for(1001, pos=1)
        self.assertEqual(astrolabe.rules.CONDITIONS[row[4]][0], 1008)
        tx = astrolabe.make_transaction(14026, {"id": 1001, "astrolabe_id": node_id}, 100)
        without_teaching = deepcopy(values)
        without_teaching.pop(47003)
        with self.assertRaisesRegex(ValueError, "teaching-provider-unavailable"):
            astrolabe.Projector(without_teaching).preview(tx, without_teaching[14009], without_teaching)
        _next, own_candidate, costs, _refunds = astrolabe.Projector(without_teaching).preview_for_tasks(
            tx, without_teaching[14009], without_teaching)
        self.assertEqual(own_candidate["hero_info_list"][0]["hero_base_info"]["unlock_astrolabe"], [node_id])
        self.assertEqual(costs, {2: row[6]})
        no_clear = deepcopy(values)
        no_clear[47003]["hero_teaching_list"][0]["stage_list"][0]["clear_times"] = 0
        with self.assertRaisesRegex(ValueError, "condition-unmet"):
            astrolabe.Projector(no_clear).preview(tx, no_clear[14009], no_clear)

    def test_growth_condition_thresholds_use_client_skill_and_break_fields(self):
        for condition_type, field in ((1002, "skill"), (1004, "clear_times"),
                                       (1009, "ex_skill"), (1010, "break_level")):
            with self.subTest(condition_type=condition_type):
                values = fixture((1001,))
                node_id, row = node_for(1001, condition_type=condition_type)
                prerequisite = row[3]
                if prerequisite:
                    hero(values, 1001)["hero_base_info"]["unlock_astrolabe"] = [prerequisite]
                transaction = astrolabe.make_transaction(
                    14026, {"id": 1001, "astrolabe_id": node_id}, 100)
                self.assertIsNotNone(astrolabe.Projector(values).preview(
                    transaction, values[14009], values))
                threshold = astrolabe.rules.CONDITIONS[row[4]][1][0]
                target = hero(values, 1001)
                if field == "skill":
                    target["hero_base_info"]["star"] = 0
                    for skill_row in target["hero_base_info"]["skill"]:
                        skill_row["skill_level"] = 0
                elif field == "clear_times":
                    target["clear_times"] = threshold - 1
                elif field == "ex_skill":
                    target["hero_base_info"]["star"] = 0
                    ex_skill = 1001 * 1000 + 209
                    next(skill_row for skill_row in target["hero_base_info"]["skill"]
                         if skill_row["skill_id"] == ex_skill)["skill_level"] = threshold - 1
                else:
                    target["hero_base_info"][field] = threshold - 1
                with self.assertRaisesRegex(ValueError, "condition-unmet"):
                    astrolabe.Projector(values).preview(transaction, values[14009], values)

    def test_condition_1007_uses_weapon_exp_derived_level_not_module_level(self):
        values = fixture((1001,))
        node_id, row = node_for(1001, condition_type=1007)
        base = hero(values, 1001)["hero_base_info"]
        if row[3]:
            base["unlock_astrolabe"] = [row[3]]
        transaction = astrolabe.make_transaction(
            14026, {"id": 1001, "astrolabe_id": node_id}, 100)
        self.assertIsNotNone(transaction)
        self.assertEqual(astrolabe.growth._weapon_level(base["weapon"]["exp"]), 60)
        self.assertEqual(base["weapon_module_level"], 0)
        self.assertIsNotNone(astrolabe.Projector(values).preview(
            transaction, values[14009], values))

        base["weapon"]["exp"] = growth_rules.WEAPON_LEVEL_EXP_SUM[28]
        base["weapon_module_level"] = 50
        self.assertEqual(astrolabe.growth._weapon_level(base["weapon"]["exp"]), 29)
        with self.assertRaisesRegex(ValueError, "condition-unmet"):
            astrolabe.Projector(values).preview(transaction, values[14009], values)

    def test_condition_1007_requires_exact_weapon_and_uint32_exp_fields(self):
        for invalid_weapon in (
            None,
            [],
            {},
            {"exp": True},
            {"exp": 9300.0},
            {"exp": -1},
            {"exp": 0x100000000},
        ):
            with self.subTest(weapon=invalid_weapon):
                values = fixture((1001,))
                node_id, row = node_for(1001, condition_type=1007)
                base = hero(values, 1001)["hero_base_info"]
                if row[3]:
                    base["unlock_astrolabe"] = [row[3]]
                transaction = astrolabe.make_transaction(
                    14026, {"id": 1001, "astrolabe_id": node_id}, 100)
                base["weapon"] = invalid_weapon
                with self.assertRaisesRegex(ValueError, "hero-state-invalid"):
                    astrolabe.Projector(values).preview(
                        transaction, values[14009], values)

    def test_rules_hash_binds_condition_1007_sources_and_weapon_growth_rules(self):
        canonical = json.dumps(
            astrolabe.RULES_DOCUMENT, sort_keys=True, separators=(",", ":"),
            ensure_ascii=True,
        ).encode("ascii")
        self.assertEqual(astrolabe.RULES_SHA256, sha256(canonical).hexdigest())
        self.assertNotEqual(astrolabe.RULES_SHA256, astrolabe.rules.RULES_SHA256)
        condition = astrolabe.RULES_DOCUMENT["condition_1007"]
        self.assertEqual(condition["consumer"]["source_sha256"],
                         "b5c1c80a3408c48b134fd225d9e9c6d3447de26d2145050be7390043658bf65f")
        self.assertEqual(condition["consumer"]["branch_evidence_sha256"],
                         "feac9b34abe6ef963d7b7c3b71ab1bf4724a26921250487343ee81bbe8acc1ec")
        self.assertEqual(condition["template"]["source_sha256"],
                         "504b85dbc87e0d4fd2ca28fcfe0d86241b0783ae2528238d027192397c11c998")
        self.assertEqual(condition["server_projection"]["growth_rules_sha256"],
                         growth_rules.RULES_SHA256)
        self.assertFalse(condition["server_projection"]["module_level_is_qualification_source"])

    def test_chapter_condition_requires_24009_but_task_hook_accepts_validated_history(self):
        node_id, row = next(
            (node_id, row) for node_id, row in sorted(astrolabe.rules.NODES.items())
            if astrolabe.rules.CONDITIONS[row[4]][0] == 1011
        )
        hero_id = row[0][0]
        values = fixture((hero_id,))
        if row[3]:
            predecessor = row[3]
            values[14009]["hero_info_list"][0]["hero_base_info"]["unlock_astrolabe"] = [predecessor]
        tx = astrolabe.make_transaction(14026, {"id": hero_id, "astrolabe_id": node_id}, 100)
        values.pop(24009)
        with self.assertRaisesRegex(ValueError, "chapter-provider-unavailable"):
            astrolabe.Projector(values).preview(tx, values[14009], values)
        _next, candidate, _costs, _refunds = astrolabe.Projector(values).preview_for_tasks(
            tx, values[14009], values)
        self.assertIn(node_id, candidate["hero_info_list"][0]["hero_base_info"]["unlock_astrolabe"])

    def test_capacity_and_unlock_checks_apply_to_equipping(self):
        values = fixture((1001,))
        suits = astrolabe.rules.HEROES[1001][4]
        unlocked = [node for node, row in astrolabe.rules.NODES.items()
                    if 1001 in row[0] and row[1] in suits]
        unlocked.sort(key=lambda node: (astrolabe.rules.NODES[node][1], astrolabe.rules.NODES[node][2]))
        self.assertEqual(len(unlocked), 9)
        base = hero(values, 1001)["hero_base_info"]
        base["unlock_astrolabe"] = list(unlocked)
        base["using_astrolabe"] = list(unlocked[:3])
        tx = astrolabe.make_transaction(14028, {"id": 1001, "astrolabe_id": unlocked[3], "operation": 1}, 100)
        with self.assertRaisesRegex(ValueError, "capacity-exceeded"):
            astrolabe.Projector(values).preview(tx, values[14009], values)
        base["using_astrolabe"] = []
        locked = astrolabe.make_transaction(14028, {"id": 1001, "astrolabe_id": unlocked[0], "operation": 1}, 100)
        base["unlock_astrolabe"] = []
        with self.assertRaisesRegex(ValueError, "node-locked"):
            astrolabe.Projector(values).preview(locked, values[14009], values)

    def test_14028_explicit_operations_are_idempotent_and_missing_is_rejected(self):
        values = fixture((1001,))
        node_id, _row = node_for(1001, pos=1)
        request = {"id": 1001, "astrolabe_id": node_id}
        for operation in (None, 0, 3, True):
            invalid = dict(request)
            if operation is not None:
                invalid["operation"] = operation
            self.assertIsNone(astrolabe.make_transaction(14028, invalid, 100))
        tx = astrolabe.make_transaction(14028, dict(request, operation=1), 100)
        self.assertEqual(tx["kind"], "astrolabe_equip")
        base = hero(values, 1001)["hero_base_info"]
        base["unlock_astrolabe"] = [node_id]
        projector = astrolabe.Projector(values)
        projector.apply(tx, values[14009], values, {}, {})
        self.assertEqual(hero(values, 1001)["hero_base_info"]["using_astrolabe"], [node_id])
        projector.apply(tx, values[14009], values, {}, {})
        self.assertEqual(hero(values, 1001)["hero_base_info"]["using_astrolabe"], [node_id])
        unload = astrolabe.make_transaction(14028, dict(request, operation=2), 101)
        for _ in range(2):
            projector.apply(unload, values[14009], values, {}, {})
            self.assertEqual(hero(values, 1001)["hero_base_info"]["using_astrolabe"], [])

    def test_equip_all_requires_all_nodes_unlocked_and_unloads_without_cost(self):
        values = fixture((1001,))
        suit_id = astrolabe.rules.HEROES[1001][4][0]
        suite = astrolabe._SUIT_NODES[suit_id]
        own = deepcopy(values[14009])
        equip_all = astrolabe.make_transaction(
            14038, {"hero_id": 1001, "astrolabe_suit_id": suit_id}, 100)
        values[14009] = own
        own["hero_info_list"][0]["hero_base_info"]["unlock_astrolabe"] = suite[:-1]
        with self.assertRaisesRegex(ValueError, "suit-not-fully-unlocked"):
            astrolabe.Projector(values).preview(equip_all, own, values)
        own["hero_info_list"][0]["hero_base_info"]["unlock_astrolabe"] = list(suite)
        projector = astrolabe.Projector(values)
        balances, sources = {}, {}
        projector.apply(equip_all, own, values, balances, sources)
        self.assertEqual(own["hero_info_list"][0]["hero_base_info"]["using_astrolabe"], suite)
        unload_all = astrolabe.make_transaction(14040, {"hero_id": 1001}, 101)
        projector.apply(unload_all, own, values, balances, sources)
        self.assertEqual(own["hero_info_list"][0]["hero_base_info"]["using_astrolabe"], [])
        self.assertEqual(balances, {})

    def test_unload_preserves_unlock_implied_by_older_using_list(self):
        values = fixture((1001,))
        node_id, _row = node_for(1001, pos=1)
        own = deepcopy(values[14009])
        base = own["hero_info_list"][0]["hero_base_info"]
        base.pop("unlock_astrolabe")
        base["using_astrolabe"] = [node_id]
        transaction = astrolabe.make_transaction(14040, {"hero_id": 1001}, 100)
        astrolabe.Projector(values).apply(transaction, own, values, {}, {})
        base = own["hero_info_list"][0]["hero_base_info"]
        self.assertEqual(base["using_astrolabe"], [])
        self.assertEqual(base["unlock_astrolabe"], [node_id])
        equip = astrolabe.make_transaction(
            14028, {"id": 1001, "astrolabe_id": node_id, "operation": 1}, 101)
        astrolabe.Projector(values).preview(equip, own, values)

    def test_insufficient_gold_is_atomic_and_duplicate_unlock_is_free(self):
        values = fixture((1001,))
        node_id, row = node_for(1001, pos=1)
        tx = astrolabe.make_transaction(14026, {"id": 1001, "astrolabe_id": node_id}, 100)
        own = deepcopy(values[14009])
        projector = astrolabe.Projector(values)
        balances, sources = {2: row[6] - 1}, {2: 15009}
        before = deepcopy((own, balances, sources, projector._provider))
        with self.assertRaisesRegex(ValueError, "inventory-insufficient-or-invalid"):
            projector.apply(tx, own, values, balances, sources)
        self.assertEqual((own, balances, sources, projector._provider), before)
        balances[2] += 1
        projector.apply(tx, own, values, balances, sources)
        after_first = deepcopy((own, balances, sources))
        projector.apply(tx, own, values, balances, sources)
        self.assertEqual((own, balances, sources), after_first)
        self.assertEqual(balances[2], 0)

    def test_render_never_writes_14009_and_result_only_contract_is_explicit(self):
        values = {14009: {"sentinel": True}}
        result = astrolabe.Projector(values).render_into(values)
        self.assertIs(result, values)
        self.assertEqual(values, {14009: {"sentinel": True}})
        self.assertTrue(astrolabe.RESULT_ONLY_RESPONSE)
        self.assertTrue(astrolabe.NOTIFY_HERO)
        self.assertFalse(astrolabe.NOTIFY_PROVIDER)
        self.assertNotIn("NO_TASK_EFFECT", vars(astrolabe))


if __name__ == "__main__":
    unittest.main()
