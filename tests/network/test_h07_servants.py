from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h07_servants as servants


def fixture_values():
    return {
        46011: {
            "servant_list": [
                {"uid": 101, "id": 2350001, "stage": 1, "is_locked": 0},
                {"uid": 102, "id": 2450001, "stage": 5, "is_locked": 0},
                {"uid": 201, "id": 2550010, "stage": 1, "is_locked": 0},
            ],
        },
        14009: {
            "hero_info_list": [
                {"unlock": 1, "hero_base_info": {"id": 1156, "weapon": {"servant_uid": 102}}},
                {"unlock": 1, "hero_base_info": {"id": 1012, "weapon": {"servant_uid": 201}}},
            ],
        },
        15009: {"items": []},
        17009: {"normal_items": []},
    }


def owned_state(values):
    return deepcopy(values[14009])


class ServantIntentTests(unittest.TestCase):
    def test_rpc_intents_keep_exact_requests_and_type1_omits_cost_uid(self):
        wear = servants.make_transaction(46020, {"hero_id": 1156, "servant_id": 201}, 100)
        self.assertEqual(wear, {
            "kind": "servant_wear", "target_id": 1156, "items": [], "timestamp": 100,
            "request": {"hero_id": 1156, "servant_id": 201},
        })
        lock = servants.make_transaction(46014, {"uid": 201, "is_lock": 1}, 101)
        self.assertEqual(lock["request"], {"uid": 201, "is_lock": 1})
        refine = servants.make_transaction(46012, {"refined_type": 1, "uid": 201}, 102)
        self.assertEqual(refine["request"], {"refined_type": 1, "uid": 201})
        self.assertNotIn("cost_uid", refine["request"])
        self.assertEqual(
            servants.make_transaction(
                46012, {"refined_type": 1, "uid": 201, "cost_uid": 0}, 102,
            ),
            refine,
        )
        for tx in (wear, lock, refine):
            self.assertIsNone(servants.validate_intent(tx))

    def test_allowed_targets_are_dynamic_and_missing_fixtures_disable_provider(self):
        values = fixture_values()
        targets = servants.allowed_targets(values)
        self.assertEqual(targets["servant_wear"], {1156})
        self.assertEqual(targets["servant_lock"], {101, 102, 201})
        self.assertEqual(targets["servant_refine"], {101, 201})
        self.assertEqual(servants.allowed_targets({46011: values[46011]}), {})
        self.assertEqual(servants.allowed_targets({14009: values[14009]}), {})

    def test_type0_allowed_targets_use_configured_stage_and_duplicate(self):
        values = fixture_values()
        values[46011]["servant_list"][0]["stage"] = 3
        values[46011]["servant_list"].append(
            {"uid": 301, "id": 2350001, "stage": 1, "is_locked": 0},
        )
        self.assertIn(101, servants.allowed_targets(values)["servant_refine"])

    def test_wear_moves_existing_owner_and_preserves_servant_rows(self):
        values = fixture_values()
        own = owned_state(values)
        original_values = deepcopy(values)
        tx = servants.make_transaction(46020, {"hero_id": 1156, "servant_id": 201}, 100)
        projector = servants.Projector(values)
        projected, candidate_own, costs, refunds = projector.preview(tx, own, values)
        self.assertEqual(costs, {})
        self.assertEqual(refunds, {})
        self.assertEqual(own, original_values[14009])
        self.assertEqual(values, original_values)
        self.assertEqual(candidate_own["hero_info_list"][0]["hero_base_info"]["weapon"]["servant_uid"], 201)
        self.assertEqual(candidate_own["hero_info_list"][1]["hero_base_info"]["weapon"]["servant_uid"], 0)

        balances = {2: 5000, 41201: 40}
        sources = {2: 15009, 41201: 17009}
        self.assertEqual(projector.apply(tx, own, values, balances, sources), [])
        self.assertEqual(own, candidate_own)
        self.assertEqual(balances, {2: 5000, 41201: 40})
        rendered = {}
        self.assertIs(projector.render_into(rendered), rendered)
        self.assertEqual(rendered[46011], original_values[46011])

    def test_public_preview_is_detached_and_shared_preview_clones_rows(self):
        values = fixture_values()
        own = owned_state(values)
        projector = servants.Projector(values)
        tx = servants.make_transaction(46014, {"uid": 101, "is_lock": 1}, 100)
        before = deepcopy((values, own, projector._provider))

        public, public_own, _costs, _refunds = projector.preview(tx, own, values)
        public._provider["servant_list"][0]["stage"] = 99
        public_own["hero_info_list"][0]["hero_base_info"]["weapon"]["servant_uid"] = 0
        self.assertEqual((values, own, projector._provider), before)

        shared, shared_own, _costs, _refunds = projector.preview(
            tx, own, values, shared=True,
        )
        self.assertIsNot(shared._provider, projector._provider)
        self.assertIsNot(shared._provider["servant_list"], projector._provider["servant_list"])
        self.assertTrue(all(
            candidate is not source
            for candidate, source in zip(
                shared._provider["servant_list"], projector._provider["servant_list"],
            )
        ))
        self.assertIs(shared_own, own)
        self.assertEqual((values, own, projector._provider), before)

        rendered = projector.render_into({})
        rendered[46011]["servant_list"][0]["stage"] = 99
        self.assertEqual(projector._provider, before[2])

    def test_shared_wear_previews_do_not_interleave_own_mutations(self):
        values = fixture_values()
        own = owned_state(values)
        projector = servants.Projector(values)
        initial_own = deepcopy(own)
        first = servants.make_transaction(
            46020, {"hero_id": 1156, "servant_id": 201}, 100,
        )
        second = servants.make_transaction(
            46020, {"hero_id": 1156, "servant_id": 102}, 101,
        )

        after_first, own_after_first, _costs, _refunds = projector.preview(
            first, own, values, shared=True,
        )
        _after_second, own_after_second, _costs, _refunds = after_first.preview(
            second, own_after_first, values, shared=True,
        )

        by_hero_first = {
            row["hero_base_info"]["id"]: row
            for row in own_after_first["hero_info_list"]
        }
        by_hero_second = {
            row["hero_base_info"]["id"]: row
            for row in own_after_second["hero_info_list"]
        }
        self.assertIsNot(own_after_first, own)
        self.assertIsNot(own_after_second, own_after_first)
        self.assertEqual(own, initial_own)
        self.assertEqual(by_hero_first[1156]["hero_base_info"]["weapon"]["servant_uid"], 201)
        self.assertEqual(by_hero_first[1012]["hero_base_info"]["weapon"]["servant_uid"], 0)
        self.assertEqual(by_hero_second[1156]["hero_base_info"]["weapon"]["servant_uid"], 102)
        self.assertEqual(by_hero_second[1012]["hero_base_info"]["weapon"]["servant_uid"], 0)
        self.assertEqual(by_hero_first[1156]["hero_base_info"]["weapon"]["servant_uid"], 201)

    def test_shared_failed_preview_and_apply_leave_all_inputs_unchanged(self):
        values = fixture_values()
        own = owned_state(values)
        projector = servants.Projector(values)
        missing = servants.make_transaction(46014, {"uid": 999, "is_lock": 1}, 100)
        balances = {2: 5000}
        sources = {2: 15009}
        before = deepcopy((values, own, projector._provider, balances, sources))
        with self.assertRaisesRegex(ValueError, "lock-servant-unowned"):
            projector.preview(missing, own, values, shared=True)
        self.assertEqual((values, own, projector._provider, balances, sources), before)

        refine = servants.make_transaction(
            46012, {"refined_type": 1, "uid": 201}, 101,
        )
        balances[2] = 0
        before = deepcopy((values, own, projector._provider, balances, sources))
        with self.assertRaisesRegex(ValueError, "inventory-insufficient"):
            projector.apply(refine, own, values, balances, sources)
        self.assertEqual((values, own, projector._provider, balances, sources), before)

    def test_wear_requires_same_race_and_rejects_sleep_servants_and_unequip_id(self):
        values = fixture_values()
        own = owned_state(values)
        projector = servants.Projector(values)
        balances = {2: 5000}
        sources = {2: 15009}

        cross_race = servants.make_transaction(
            46020, {"hero_id": 1012, "servant_id": 101}, 100,
        )
        before = deepcopy((own, projector._provider, balances, sources))
        with self.assertRaisesRegex(ValueError, "wear-ineligible"):
            projector.apply(cross_race, own, values, balances, sources)
        self.assertEqual((own, projector._provider, balances, sources), before)

        values[46011]["servant_list"].append(
            {"uid": 303, "id": 2550000, "stage": 1, "is_locked": 0},
        )
        sleep_servant = servants.make_transaction(
            46020, {"hero_id": 1156, "servant_id": 303}, 101,
        )
        with self.assertRaisesRegex(ValueError, "wear-ineligible"):
            servants.Projector(values).preview(sleep_servant, own, values)

        self.assertIsNone(servants.make_transaction(
            46020, {"hero_id": 1156, "servant_id": 0}, 102,
        ))

    def test_unrecognized_legacy_provider_rows_are_preserved_for_lock(self):
        values = fixture_values()
        legacy = {"uid": 999, "id": 999999, "stage": 0, "legacy": "preserve"}
        values[46011]["servant_list"].append(deepcopy(legacy))
        targets = servants.allowed_targets(values)
        self.assertIn(999, targets["servant_lock"])

        own = owned_state(values)
        projector = servants.Projector(values)
        lock = servants.make_transaction(46014, {"uid": 999, "is_lock": 1}, 100)
        projector.apply(lock, own, values, {2: 100}, {2: 15009})
        rendered = projector.render_into({})
        locked = next(row for row in rendered[46011]["servant_list"] if row["uid"] == 999)
        self.assertEqual(locked, {
            "uid": 999, "id": 999999, "stage": 0, "legacy": "preserve", "is_locked": 1,
        })

    def test_lock_is_idempotent_and_updates_only_46011(self):
        values = fixture_values()
        own = owned_state(values)
        balances = {2: 5000}
        sources = {2: 15009}
        projector = servants.Projector(values)
        tx = servants.make_transaction(46014, {"uid": 101, "is_lock": 1}, 100)
        projected, candidate_own, costs, refunds = projector.preview(tx, own, values)
        self.assertEqual(costs, {})
        self.assertEqual(refunds, {})
        self.assertEqual(candidate_own, own)
        self.assertEqual(projected._provider["servant_list"][0]["is_locked"], 1)
        projector.apply(tx, own, values, balances, sources)
        again = servants.Projector(projector.render_into({}))
        repeated, repeated_own, _costs, _refunds = again.preview(tx, own, values)
        self.assertEqual(repeated._provider, projector._provider)
        self.assertEqual(repeated_own, own)

    def test_refinement_material_costs_and_provider_stage_are_derived_from_rules(self):
        values = fixture_values()
        own = owned_state(values)
        tx = servants.make_transaction(46012, {"refined_type": 1, "uid": 201}, 100)
        projector = servants.Projector(values)
        preview, candidate_own, costs, refunds = projector.preview(tx, own, values)
        self.assertEqual(costs, {2: 2000, 41201: 30})
        self.assertEqual(refunds, {})
        self.assertEqual(preview._provider["servant_list"][2]["stage"], 2)
        self.assertEqual(candidate_own, own)

        balances = {2: 5000, 41201: 40}
        sources = {2: 15009, 41201: 17009}
        projector.apply(tx, own, values, balances, sources)
        self.assertEqual(balances, {2: 3000, 41201: 10})
        self.assertEqual(projector._provider["servant_list"][2]["stage"], 2)

        ordinary = servants.make_transaction(46012, {"refined_type": 1, "uid": 101}, 101)
        ordinary_preview, _own, ordinary_cost, _refunds = servants.Projector(values).preview(
            ordinary, owned_state(values), values,
        )
        self.assertEqual(ordinary_cost, {2: 1000, 41201: 1})
        self.assertEqual(ordinary_preview._provider["servant_list"][0]["stage"], 2)

    def test_type0_duplicate_consumes_same_id_donor_and_replays_from_ledger(self):
        values = fixture_values()
        values[46011]["servant_list"].append(
            {"uid": 301, "id": 2350001, "stage": 4, "is_locked": 0},
        )
        own = owned_state(values)
        initial_values = deepcopy(values)
        initial_own = deepcopy(own)
        tx = servants.make_transaction(
            46012, {"refined_type": 0, "uid": 101, "cost_uid": 301}, 100,
        )
        self.assertEqual(tx["request"], {
            "refined_type": 0, "uid": 101, "cost_uid": 301,
        })
        self.assertIsNone(servants.validate_intent(tx))

        projector = servants.Projector(values)
        preview, candidate_own, costs, refunds = projector.preview(
            tx, own, values, shared=True,
        )
        self.assertEqual(costs, {2: 1000})
        self.assertEqual(refunds, {})
        rows = preview._provider["servant_list"]
        self.assertEqual(next(row["stage"] for row in rows if row["uid"] == 101), 2)
        self.assertNotIn(301, {row["uid"] for row in rows})
        self.assertIsNot(preview._provider, projector._provider)
        source_by_uid = {row["uid"]: row for row in projector._provider["servant_list"]}
        self.assertTrue(all(row is not source_by_uid[row["uid"]] for row in rows))
        self.assertIs(candidate_own, own)
        self.assertEqual(values, initial_values)
        self.assertEqual(own, initial_own)
        self.assertEqual(projector._provider, initial_values[46011])

        balances = {2: 5000, 41201: 40}
        sources = {2: 15009, 41201: 17009}
        projector.apply(tx, own, values, balances, sources)
        self.assertEqual(balances, {2: 4000, 41201: 40})
        self.assertNotIn(301, {row["uid"] for row in projector._provider["servant_list"]})

        replay = servants.Projector(initial_values)
        replay_own = deepcopy(initial_own)
        replay_balances = {2: 5000, 41201: 40}
        replay_sources = {2: 15009, 41201: 17009}
        replay.apply(tx, replay_own, initial_values, replay_balances, replay_sources)
        self.assertEqual(replay._provider, projector._provider)
        self.assertEqual(replay_balances, balances)

    def test_type0_upper_stage_boundary_and_overflow_rejection(self):
        values = fixture_values()
        values[46011]["servant_list"][0]["stage"] = 4
        values[46011]["servant_list"].append(
            {"uid": 301, "id": 2350001, "stage": 3, "is_locked": 0},
        )
        own = owned_state(values)
        tx = servants.make_transaction(
            46012, {"refined_type": 0, "uid": 101, "cost_uid": 301}, 100,
        )
        preview, _own, costs, _refunds = servants.Projector(values).preview(tx, own, values)
        self.assertEqual(costs, {2: 4000})
        self.assertEqual(preview._provider["servant_list"][0]["stage"], 5)

        values[46011]["servant_list"][0]["stage"] = 5
        over_cap = servants.make_transaction(
            46012, {"refined_type": 0, "uid": 101, "cost_uid": 301}, 101,
        )
        with self.assertRaisesRegex(ValueError, "refine-maxed"):
            servants.Projector(values).preview(over_cap, own, values)

    def test_type0_rejects_invalid_donors_and_protects_locked_hero_relations(self):
        donor_cases = (
            ("unknown", None, "refine-donor-unowned"),
            ("locked", {"uid": 301, "id": 2350001, "stage": 1, "is_locked": 1},
             "refine-donor-locked"),
            ("missing-lock-state", {"uid": 301, "id": 2350001, "stage": 1},
             "refine-donor-locked"),
            ("different-id", {"uid": 301, "id": 2450001, "stage": 1, "is_locked": 0},
             "refine-donor-mismatch"),
        )
        for label, donor, error in donor_cases:
            with self.subTest(donor=label):
                values = fixture_values()
                if donor is not None:
                    values[46011]["servant_list"].append(donor)
                own = owned_state(values)
                tx = servants.make_transaction(
                    46012,
                    {"refined_type": 0, "uid": 101,
                     "cost_uid": 999 if donor is None else 301},
                    100,
                )
                with self.assertRaisesRegex(ValueError, error):
                    servants.Projector(values).preview(tx, own, values)

        values = fixture_values()
        unknown_target = servants.make_transaction(
            46012, {"refined_type": 0, "uid": 999, "cost_uid": 301}, 100,
        )
        with self.assertRaisesRegex(ValueError, "refine-servant-unowned"):
            servants.Projector(values).preview(unknown_target, owned_state(values), values)

        values[46011]["servant_list"].append(
            {"uid": 303, "id": 2550000, "stage": 1, "is_locked": 0},
        )
        sleep_target = servants.make_transaction(
            46012, {"refined_type": 0, "uid": 303, "cost_uid": 999}, 100,
        )
        with self.assertRaisesRegex(ValueError, "refine-type-unsupported"):
            servants.Projector(values).preview(sleep_target, owned_state(values), values)

        values = fixture_values()
        values[46011]["servant_list"].append(
            {"uid": 301, "id": 2350001, "stage": 1, "is_locked": 0},
        )
        own = owned_state(values)
        own["hero_info_list"].append({
            "unlock": 0,
            "hero_base_info": {"id": 9999, "weapon": {"servant_uid": 301}},
        })
        tx = servants.make_transaction(
            46012, {"refined_type": 0, "uid": 101, "cost_uid": 301}, 100,
        )
        with self.assertRaisesRegex(ValueError, "refine-donor-equipped"):
            servants.Projector(values).preview(tx, own, values)

    def test_type0_gold_only_and_insufficient_balance_is_atomic(self):
        values = fixture_values()
        values[46011]["servant_list"].append(
            {"uid": 301, "id": 2350001, "stage": 1, "is_locked": 0},
        )
        own = owned_state(values)
        projector = servants.Projector(values)
        tx = servants.make_transaction(
            46012, {"refined_type": 0, "uid": 101, "cost_uid": 301}, 100,
        )
        before = deepcopy((own, projector._provider))
        balances, sources = {2: 999, 41201: 40}, {2: 15009, 41201: 17009}
        before_inventory = deepcopy((balances, sources))
        with self.assertRaisesRegex(ValueError, "inventory-insufficient"):
            projector.apply(tx, own, values, balances, sources)
        self.assertEqual((own, projector._provider), before)
        self.assertEqual((balances, sources), before_inventory)

    def test_type_sensitive_cost_uid_normalization_and_malformed_intents(self):
        values = fixture_values()
        old_type1 = servants.make_transaction(
            46012, {"refined_type": 1, "uid": 101}, 100,
        )
        zero_type1 = servants.make_transaction(
            46012, {"refined_type": 1, "uid": 101, "cost_uid": 0}, 100,
        )
        self.assertEqual(old_type1, zero_type1)
        for request in (
            {"refined_type": 0, "uid": 101},
            {"refined_type": 0, "uid": 101, "cost_uid": 0},
            {"refined_type": 1, "uid": 101, "cost_uid": 102},
            {"refined_type": 2, "uid": 101},
        ):
            self.assertIsNone(servants.make_transaction(46012, request, 100))
        self.assertIsNone(servants.make_transaction(
            46012, {"refined_type": 0, "uid": 101, "cost_uid": 101}, 100,
        ))
        self.assertIsNone(servants.make_transaction(
            46020.0, {"hero_id": 1156, "servant_id": 101}, 100,
        ))
        bad_type0 = {
            "kind": "servant_refine", "target_id": 101, "items": [], "timestamp": 100,
            "request": {"refined_type": 0, "uid": 101},
        }
        with self.assertRaises(ValueError):
            servants.validate_intent(bad_type0)
        bad_kind = {
            "kind": [], "target_id": 101, "items": [], "timestamp": 100,
            "request": {"uid": 101, "is_lock": 1},
        }
        with self.assertRaises(ValueError):
            servants.validate_intent(bad_kind)

        tx = servants.make_transaction(46020, {"hero_id": 1156, "servant_id": 999}, 100)
        projector = servants.Projector(values)
        own = owned_state(values)
        balances = {2: 1000}
        sources = {2: 15009}
        before = deepcopy((own, projector._provider, balances, sources))
        with self.assertRaises(ValueError):
            projector.apply(tx, own, values, balances, sources)
        self.assertEqual((own, projector._provider, balances, sources), before)

    def test_insufficient_refinement_balance_is_atomic(self):
        values = fixture_values()
        own = owned_state(values)
        projector = servants.Projector(values)
        tx = servants.make_transaction(46012, {"refined_type": 1, "uid": 201}, 100)
        balances = {2: 1999, 41201: 40}
        sources = {2: 15009, 41201: 17009}
        before = deepcopy((own, projector._provider, balances, sources))
        with self.assertRaises(ValueError):
            projector.apply(tx, own, values, balances, sources)
        self.assertEqual((own, projector._provider, balances, sources), before)


if __name__ == "__main__":
    unittest.main()
