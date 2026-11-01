from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h07_servant_exchange as exchange


_NOW = 1782604800
_STAR3 = 2350001
_STAR4 = 2450001
_STAR5 = 2550001


def _row(uid, servant_id, *, stage=1, locked=0):
    return {"uid": uid, "id": servant_id, "stage": stage, "is_locked": locked}


def _values(rows, materials=None):
    return {
        46011: {"servant_list": [dict(row) for row in rows]},
        17009: {"material_list": deepcopy(
            [{"id": item_id, "num": amount} for item_id, amount in
             sorted(({40201: 9} if materials is None else materials).items())]
        )},
    }


def _own(*, equipped=(), locked_hero=()):
    referenced = list(equipped) + list(locked_hero)
    heroes = [{
        "unlock": 1,
        "hero_base_info": {"id": 1001, "weapon": {"servant_uid": 0}},
    }]
    for index, uid in enumerate(referenced, start=1):
        heroes.append({
            "unlock": 0 if uid in locked_hero else 1,
            "hero_base_info": {
                "id": 1001 + index,
                "weapon": {"servant_uid": uid},
            },
        })
    return {"hero_info_list": heroes}


class ServantDecomposeContractTests(unittest.TestCase):
    def test_rules_and_static_capture_boundary_are_pinned(self):
        self.assertEqual(exchange.PROVIDER_COMMAND, 46011)
        self.assertEqual(exchange.DEPENDENCY_PROVIDER_COMMANDS, (15009, 17009, 12099, 52001))
        self.assertEqual(exchange.EXTRA_PROVIDER_COMMANDS, (52001,))
        self.assertTrue(exchange.NO_TASK_EFFECT)
        self.assertTrue(exchange.REPLAY_TASK_STATE)
        self.assertFalse(exchange.NOTIFY_PROVIDER)
        self.assertFalse(exchange.NOTIFY_HERO)
        self.assertFalse(exchange.RESULT_ONLY_RESPONSE)
        self.assertEqual(exchange.RETURN_BY_STAR, {
            3: ((40201, 1),), 4: ((40201, 3),), 5: ((40201, 5),),
        })
        self.assertIn("no official successful 46030/46031",
                      exchange.RULES_DOCUMENT["scope"])
        payload = json.dumps(
            exchange._RULES_PAYLOAD, sort_keys=True, separators=(",", ":"),
            ensure_ascii=True,
        ).encode("ascii")
        self.assertEqual(hashlib.sha256(payload).hexdigest(), exchange.RULES_SHA256)

    def test_make_transaction_sorts_uids_and_persists_only_canonical_request(self):
        transaction = exchange.make_transaction(
            46032, {"servant_list": [2**32 + 15, 12]}, _NOW,
        )
        self.assertEqual(transaction, {
            "kind": "servant_decompose", "target_id": 1, "items": [],
            "timestamp": _NOW,
            "request": {"servant_list": [12, 2**32 + 15]},
        })
        self.assertIsNone(exchange.validate_intent(transaction))

    def test_intent_rejects_bool_uids_timestamp_extras_duplicates_and_oversize(self):
        bad_requests = (
            {"servant_list": [True]},
            {"servant_list": [2**64]},
            {"servant_list": [1, 1]},
            {"servant_list": []},
            {"servant_list": list(range(1, exchange.MAX_DECOMPOSE_UIDS + 2))},
            {"servant_list": [1], "extra": 2},
        )
        for request in bad_requests:
            with self.subTest(request=request if len(str(request)) < 80 else "oversize"):
                self.assertIsNone(exchange.make_transaction(46032, request, _NOW))
        self.assertIsNone(exchange.make_transaction(46032, {"servant_list": [1]}, True))
        self.assertIsNone(exchange.make_transaction(46032, {"servant_list": [1]}, 2**32))
        valid = exchange.make_transaction(46032, {"servant_list": [1]}, _NOW)
        for mutation in (
            {**valid, "extra": 1},
            {**valid, "timestamp": True},
            {**valid, "target_id": True},
            {**valid, "items": [1]},
            {**valid, "request": {"servant_list": [2, 1]}},
            {**valid, "request": {"servant_list": [1], "extra": 0}},
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(ValueError):
                    exchange.validate_intent(mutation)

    def test_preview_aggregates_mixed_star3_star4_and_removes_selected_uids(self):
        rows = [_row(101, _STAR3), _row(102, _STAR4), _row(103, _STAR3)]
        values = _values(rows)
        own = _own()
        before_values, before_own = deepcopy(values), deepcopy(own)
        transaction = exchange.make_transaction(
            46032, {"servant_list": [102, 101]}, _NOW,
        )
        projector = exchange.Projector(values)
        candidate, own_candidate, costs, rewards = projector.preview(
            transaction, own, values,
        )
        self.assertEqual(costs, {})
        self.assertEqual(rewards, {40201: 4})
        self.assertEqual(candidate._response, {
            "result": 0, "return_list": [{"id": 40201, "num": 4}],
        })
        self.assertTrue(exchange.validate_response(46032, transaction["request"], candidate._response))
        rendered = candidate.render_into({})
        self.assertEqual(rendered[46011]["servant_list"], [_row(103, _STAR3)])
        self.assertEqual(own_candidate, own)
        self.assertEqual(values, before_values)
        self.assertEqual(own, before_own)
        self.assertEqual(projector.render_into({})[46011], before_values[46011])

    def test_locked_equipped_locked_hero_stage2_star5_unknown_and_missing_reject(self):
        cases = (
            ([_row(1, _STAR3, locked=1)], _own(), "servant-locked"),
            ([_row(1, _STAR3)], _own(equipped=(1,)), "servant-equipped"),
            ([_row(1, _STAR3)], _own(locked_hero=(1,)), "servant-equipped"),
            ([_row(1, _STAR4, stage=2)], _own(), "servant-stage-unsupported"),
            ([_row(1, _STAR5)], _own(), "servant-star-unsupported"),
            ([_row(1, 9999999)], _own(), "servant-config-unknown"),
            ([], _own(), "servant-unowned"),
        )
        for rows, own, expected in cases:
            values = _values(rows)
            before = deepcopy(values)
            transaction = exchange.make_transaction(46032, {"servant_list": [1]}, _NOW)
            with self.subTest(expected=expected):
                with self.assertRaisesRegex(ValueError, expected):
                    exchange.Projector(values).preview(transaction, own, values)
                self.assertEqual(values, before)

    def test_apply_commits_provider_and_wallet_atomically_without_mutating_inputs(self):
        values = _values([_row(101, _STAR3), _row(102, _STAR4)])
        own = _own()
        before_values, before_own = deepcopy(values), deepcopy(own)
        balances, sources = {40201: 9}, {40201: 17009}
        transaction = exchange.make_transaction(
            46032, {"servant_list": [102, 101]}, _NOW,
        )
        projector = exchange.Projector(values)
        rewards = projector.apply(transaction, own, values, balances, sources)
        self.assertEqual(rewards, [{"id": 40201, "num": 4}])
        self.assertEqual(balances, {40201: 13})
        self.assertEqual(sources, {40201: 17009})
        self.assertEqual(projector.render_into({})[46011]["servant_list"], [])
        self.assertEqual(values, before_values)
        self.assertEqual(own, before_own)

    def test_apply_accepts_new_permanent_material_and_sets_source_17009(self):
        values = _values([_row(1, _STAR3)], materials={})
        balances, sources = {}, {}
        transaction = exchange.make_transaction(46032, {"servant_list": [1]}, _NOW)
        projector = exchange.Projector(values)
        self.assertEqual(projector.apply(transaction, _own(), values, balances, sources),
                         [{"id": 40201, "num": 1}])
        self.assertEqual(balances, {40201: 1})
        self.assertEqual(sources, {40201: 17009})

    def test_apply_rejects_timed_source_conflict_overflow_and_missing_dependency_atomically(self):
        transaction = exchange.make_transaction(46032, {"servant_list": [1]}, _NOW)
        invalid_cases = (
            (_values([_row(1, _STAR3)], materials={40201: 9}),
             {40201: 9}, {40201: 15009}, "wallet-source-conflict"),
            (_values([_row(1, _STAR3)], materials={40201: 0xFFFFFFFF}),
             {40201: 0xFFFFFFFF}, {40201: 17009}, "wallet-overflow"),
            ({46011: {"servant_list": [_row(1, _STAR3)]},
              17009: {"material_list": [{"id": 40201, "num": 9, "time_valid": 123}]}},
             {40201: 9}, {40201: 17009}, "output-item-not-permanent"),
            ({46011: {"servant_list": [_row(1, _STAR3)]}},
             {}, {}, "material-provider-invalid"),
        )
        for values, balances, sources, expected in invalid_cases:
            before_values = deepcopy(values)
            before_balances, before_sources = dict(balances), dict(sources)
            projector = exchange.Projector(values)
            before_provider = projector.render_into({})[46011]
            with self.subTest(expected=expected):
                with self.assertRaisesRegex(ValueError, expected):
                    projector.apply(transaction, _own(), values, balances, sources)
                self.assertEqual(values, before_values)
                self.assertEqual(balances, before_balances)
                self.assertEqual(sources, before_sources)
                self.assertEqual(projector.render_into({})[46011], before_provider)

    def test_apply_rejects_wallet_provider_divergence_atomically(self):
        transaction = exchange.make_transaction(46032, {"servant_list": [1]}, _NOW)
        invalid_cases = (
            # Provider has stock, but the wallet/source overlay is missing it.
            (_values([_row(1, _STAR3)], materials={40201: 9}), {}, {},
             "wallet-source-missing"),
            # Wallet balance must agree with the current permanent provider row.
            (_values([_row(1, _STAR3)], materials={40201: 9}),
             {40201: 8}, {40201: 17009}, "wallet-provider-conflict"),
            # A nonzero wallet balance cannot be created without a provider row.
            (_values([_row(1, _STAR3)], materials={}),
             {40201: 2}, {40201: 17009}, "wallet-provider-missing"),
        )
        for values, balances, sources, expected in invalid_cases:
            before_values = deepcopy(values)
            before_own = _own()
            before_balances, before_sources = dict(balances), dict(sources)
            projector = exchange.Projector(values)
            before_provider = projector.render_into({})[46011]
            with self.subTest(expected=expected):
                with self.assertRaisesRegex(ValueError, expected):
                    projector.apply(transaction, before_own, values, balances, sources)
                self.assertEqual(values, before_values)
                self.assertEqual(before_own, _own())
                self.assertEqual(balances, before_balances)
                self.assertEqual(sources, before_sources)
                self.assertEqual(projector.render_into({})[46011], before_provider)

    def test_cold_projector_preview_uses_latest_provider_and_render_detaches(self):
        values = _values([_row(1, _STAR3)])
        projector = exchange.Projector(values)
        values[46011]["servant_list"].append(_row(2, _STAR4))
        transaction = exchange.make_transaction(46032, {"servant_list": [2]}, _NOW)
        candidate, _projected_own, _costs, rewards = projector.preview(
            transaction, _own(), values,
        )
        self.assertEqual(rewards, {40201: 3})
        self.assertEqual(candidate.render_into({})[46011]["servant_list"], [_row(1, _STAR3)])
        public = candidate.render_into({})
        public[46011]["servant_list"].clear()
        self.assertEqual(candidate.render_into({})[46011]["servant_list"], [_row(1, _STAR3)])
        self.assertEqual(projector.render_into({})[46011]["servant_list"], [_row(1, _STAR3)])

    def test_allowed_targets_requires_provider_and_material_state(self):
        values = _values([_row(1, _STAR3)])
        allowed = exchange.allowed_targets(values)
        self.assertEqual(allowed["servant_decompose"], {1})
        self.assertEqual(allowed["servant_merge"], set(exchange.MERGE_TARGETS))
        self.assertEqual(exchange.allowed_targets({46011: values[46011]}), {
            "servant_merge": set(exchange.MERGE_TARGETS),
        })

    def test_response_contract_rejects_result_only_or_wrong_item_shape(self):
        request = {"servant_list": [1]}
        self.assertFalse(exchange.validate_response(46032, request, {"result": 0}))
        self.assertFalse(exchange.validate_response(
            46032, request, {"result": 0, "return_list": [{"id": 40201, "number": 1}]},
        ))
        self.assertFalse(exchange.validate_response(
            46032, request, {"result": True, "return_list": [{"id": 40201, "num": 1}]},
        ))
        self.assertTrue(exchange.validate_response(
            46032, request, {"result": 0, "return_list": [{"id": 40201, "num": 1}]},
        ))


def _merge_values(*, donor_uid=3001, donor_id=2520000, stage=1, locked=0,
                  gold=1000, servant_info=None, hidden=None, extra_rows=()):
    values = _values([_row(donor_uid, donor_id, stage=stage, locked=locked)])
    values[46011]["servant_list"].extend(deepcopy(list(extra_rows)))
    values[15009] = {"currency_list": [{"id": 2, "num": gold}]}
    values[12099] = {"hide_list": [] if hidden is None else deepcopy(hidden)}
    values[52001] = {"servant_info": [] if servant_info is None else deepcopy(servant_info)}
    return values


def _merge_transaction(values=None, *, donor_uid=3001, target=2520009, new_uid=3011):
    return {
        "kind": "servant_merge", "target_id": target, "items": [], "timestamp": _NOW,
        "request": {"cost_uid_list": [donor_uid], "new_uid": new_uid},
    }


class ServantMergeContractTests(unittest.TestCase):
    def test_exact_target_and_hero_mapping_sets_are_pinned(self):
        self.assertEqual(len(exchange.MERGE_TARGETS), 82)
        self.assertEqual(len(exchange.HERO_SPEC_SERVANT), 84)
        self.assertEqual(set(exchange.MERGE_TARGETS),
                         set(exchange.HERO_SPEC_SERVANT.values()) - {2550996, 2550997})
        self.assertEqual(exchange._merge_target_race(2520009), 2)
        with self.assertRaisesRegex(ValueError, "merge-target-unsupported"):
            exchange._merge_target_race(2550996)

    def test_plan_factory_reserves_durable_new_servant_uid_and_exact_intent(self):
        store = SimpleNamespace(_allowed_role_targets={"servant_lock": {3010}})
        plan = SimpleNamespace(_settings_store=store)
        transaction = exchange.make_transaction_for_plan(
            46030, {"servant_id": 2520009, "cost_uid_list": [3001]},
            _NOW, plan, {"role_transactions": []},
        )
        self.assertEqual(transaction, {
            "kind": "servant_merge", "target_id": 2520009, "items": [],
            "timestamp": _NOW,
            "request": {"cost_uid_list": [3001], "new_uid": 3011},
        })
        self.assertIsNone(exchange.make_transaction_for_plan(
            46030, {"servant_id": 2520009, "cost_uid_list": [True]}, _NOW,
            plan, {"role_transactions": []},
        ))
        self.assertIsNone(exchange.make_transaction_for_plan(
            46030, {"servant_id": 2520009, "cost_uid_list": [3001], "extra": 1},
            _NOW, plan, {"role_transactions": []},
        ))

    def test_preview_consumes_same_race_sleeping_donor_spends_gold_and_adds_illustration(self):
        values = _merge_values(servant_info=[{"id": 2520001, "is_view": 1}])
        own = _own()
        before_values, before_own = deepcopy(values), deepcopy(own)
        transaction = _merge_transaction()
        candidate, own_candidate, costs, refunds = exchange.Projector(values).preview(
            transaction, own, values,
        )
        self.assertEqual(costs, {2: 100})
        self.assertEqual(refunds, {})
        self.assertEqual(candidate._response, {"result": 0, "servant_uid": 3011})
        self.assertTrue(exchange.validate_response(46030, {}, candidate._response))
        self.assertEqual(candidate.render_into({})[46011]["servant_list"], [
            {"uid": 3011, "id": 2520009, "stage": 1, "is_locked": 0},
        ])
        self.assertEqual(candidate._provider_updates[52001]["servant_info"], [
            {"id": 2520001, "is_view": 1}, {"id": 2520009, "is_view": 0},
        ])
        self.assertEqual(own_candidate, own)
        self.assertEqual(values, before_values)
        self.assertEqual(own, before_own)

    def test_existing_illustration_row_is_preserved_without_overwrite(self):
        values = _merge_values(servant_info=[{"id": 2520009, "is_view": 1}])
        transaction = _merge_transaction()
        candidate, *_ = exchange.Projector(values).preview(transaction, _own(), values)
        self.assertEqual(candidate._provider_updates[52001]["servant_info"], [
            {"id": 2520009, "is_view": 1},
        ])

    def test_rejects_wrong_race_lock_equip_stage_hidden_and_uid_collision(self):
        cases = (
            (_merge_values(donor_id=2510000), _own(), 2520009, 3011,
             "merge-donor-race-mismatch"),
            (_merge_values(locked=1), _own(), 2520009, 3011, "merge-donor-locked"),
            (_merge_values(), _own(equipped=(3001,)), 2520009, 3011,
             "merge-donor-equipped"),
            (_merge_values(), _own(locked_hero=(3001,)), 2520009, 3011,
             "merge-donor-equipped"),
            (_merge_values(stage=2), _own(), 2520009, 3011,
             "merge-donor-stage-unsupported"),
            (_merge_values(hidden=[{"type": 2, "id_list": [2520009]}]), _own(),
             2520009, 3011, "merge-target-hidden"),
            (_merge_values(hidden=[{"type": 1, "id_list": [1095]}]), _own(),
             2520009, 3011, "merge-target-hidden"),
            (_merge_values(), _own(), 2520009, 3001, "merge-uid-invalid"),
            (_merge_values(extra_rows=[_row(3011, 2520001)]), _own(), 2520009, 3011,
             "merge-new-uid-collision"),
            (_merge_values(), _own(), 2550996, 3011, "merge-target-unsupported"),
        )
        for values, own, target, new_uid, expected in cases:
            before_values, before_own = deepcopy(values), deepcopy(own)
            transaction = _merge_transaction(target=target, new_uid=new_uid)
            projector = exchange.Projector(values)
            before_provider = projector.render_into({})[46011]
            with self.subTest(expected=expected):
                with self.assertRaisesRegex(ValueError, expected):
                    projector.preview(transaction, own, values)
                self.assertEqual(values, before_values)
                self.assertEqual(own, before_own)
                self.assertEqual(projector.render_into({})[46011], before_provider)

    def test_merge_input_shapes_bool_uint_timestamp_and_response_are_strict(self):
        store = SimpleNamespace(_allowed_role_targets={"servant_lock": {10}})
        plan = SimpleNamespace(_settings_store=store)
        invalid = (
            {"servant_id": True, "cost_uid_list": [1]},
            {"servant_id": 2520009, "cost_uid_list": [True]},
            {"servant_id": 2520009, "cost_uid_list": []},
            {"servant_id": 2520009, "cost_uid_list": [1, 2]},
            {"servant_id": 2520009, "cost_uid_list": [2**64]},
        )
        for request in invalid:
            self.assertIsNone(exchange.make_transaction_for_plan(
                46030, request, _NOW, plan, {"role_transactions": []},
            ))
        self.assertIsNone(exchange.make_transaction_for_plan(
            46030, {"servant_id": 2520009, "cost_uid_list": [1]}, True,
            plan, {"role_transactions": []},
        ))
        valid = _merge_transaction()
        for mutation in (
            {**valid, "extra": 1},
            {**valid, "timestamp": True},
            {**valid, "items": [1]},
            {**valid, "request": {"cost_uid_list": [True], "new_uid": 3011}},
            {**valid, "request": {"cost_uid_list": [3001], "new_uid": True}},
            {**valid, "request": {"cost_uid_list": [3001], "new_uid": 3011, "extra": 0}},
        ):
            with self.assertRaises(ValueError):
                exchange.validate_intent(mutation)
        self.assertFalse(exchange.validate_response(46030, {}, {"result": 0}))
        self.assertFalse(exchange.validate_response(46030, {}, {"result": True, "servant_uid": 3}))
        self.assertFalse(exchange.validate_response(46030, {}, {"result": 0, "servant_uid": 2**64}))

    def test_apply_commits_wallet_and_providers_atomically_and_rejects_mismatch(self):
        transaction = _merge_transaction()
        cases = (
            (_merge_values(gold=99), {2: 99}, {2: 15009}, "merge-gold-insufficient"),
            (_merge_values(), {}, {}, "wallet-source-missing"),
            (_merge_values(), {2: 999}, {2: 15009}, "wallet-provider-conflict"),
            (_merge_values(), {2: 1000}, {2: 17009}, "wallet-source-conflict"),
            (_merge_values(gold=0), {2: 0}, {2: 15009}, "merge-gold-insufficient"),
        )
        for values, balances, sources, expected in cases:
            before_values = deepcopy(values)
            before_balances, before_sources = dict(balances), dict(sources)
            projector = exchange.Projector(values)
            before_provider = projector.render_into({})[46011]
            before_response = deepcopy(projector._response)
            before_updates = deepcopy(projector._provider_updates)
            with self.subTest(expected=expected):
                with self.assertRaisesRegex(ValueError, expected):
                    projector.apply(transaction, _own(), values, balances, sources)
                self.assertEqual(values, before_values)
                self.assertEqual(balances, before_balances)
                self.assertEqual(sources, before_sources)
                self.assertEqual(projector.render_into({})[46011], before_provider)
                self.assertEqual(projector._response, before_response)
                self.assertEqual(projector._provider_updates, before_updates)

        values = _merge_values()
        balances, sources = {2: 1000}, {2: 15009}
        projector = exchange.Projector(values)
        self.assertEqual(projector.apply(transaction, _own(), values, balances, sources), [])
        self.assertEqual(balances, {2: 900})
        self.assertEqual(sources, {2: 15009})
        self.assertEqual(projector.render_into({})[46011]["servant_list"], [
            {"uid": 3011, "id": 2520009, "stage": 1, "is_locked": 0},
        ])
        self.assertEqual(projector._provider_updates[52001]["servant_info"], [
            {"id": 2520009, "is_view": 0},
        ])

    def test_task_shadow_syncs_uid_and_gold_without_external_qualification(self):
        transaction = _merge_transaction()
        partial = {46011: {"servant_list": [_row(3001, 2520000)]}}
        projector = exchange.Projector({})
        candidate, own_candidate, costs, refunds = projector.preview_for_tasks(
            transaction, _own(), partial,
        )
        self.assertEqual(costs, {2: 100})
        self.assertEqual(refunds, {})
        self.assertEqual(candidate.render_into({})[46011]["servant_list"], [
            {"uid": 3011, "id": 2520009, "stage": 1, "is_locked": 0},
        ])
        self.assertEqual(candidate._provider_updates, {})
        self.assertEqual(own_candidate, _own())
        decompose = exchange.make_transaction(46032, {"servant_list": [3011]}, _NOW)
        candidate._provider_updates = {52001: {"servant_info": [{"id": 1}]}}
        decomp_trial, _own_shadow, no_cost, no_refund = candidate.preview_for_tasks(
            decompose, _own(), candidate.render_into({}),
        )
        self.assertEqual(no_cost, {})
        self.assertEqual(no_refund, {})
        self.assertEqual(decomp_trial._provider_updates, {})
        self.assertEqual(decomp_trial.render_into({})[46011]["servant_list"], [])

    def test_decompose_preview_clears_prior_illustration_overlay(self):
        values = _values([_row(1, _STAR3)])
        projector = exchange.Projector(values)
        projector._provider_updates = {52001: {"servant_info": [{"id": 9, "is_view": 1}]}}
        transaction = exchange.make_transaction(46032, {"servant_list": [1]}, _NOW)
        candidate, *_ = projector.preview(transaction, _own(), values)
        self.assertEqual(candidate._provider_updates, {})


if __name__ == "__main__":
    unittest.main()
