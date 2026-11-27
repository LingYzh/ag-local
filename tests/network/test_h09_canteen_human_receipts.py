"""Strict proof & receipt verification tests for Human Canteen v2 claims."""
from copy import deepcopy
import unittest

from tests.network import test_h09_canteen_business_v2 as v2_support
from v5_server.business import (
    h08_canteen_business as canteen_business,
    h09_canteen_human as quantum,
    h09_canteen_human_receipts as human_receipts,
    h09_receipts,
)

BASE_TS = v2_support.BASE_TS


def _setup_human_projector(*, forms=(1084,), fatigue=200, stock_each=500, include_coin39=False):
    values, balances, sources = v2_support._fixture(
        forms=forms, fatigue=fatigue, stock_each=stock_each, include_coin39=include_coin39
    )
    proj = canteen_business.Projector(values)
    proj.apply(
        {"kind": "canteen_human_job", "target_id": 4, "items": [], "timestamp": BASE_TS,
         "request": {"architecture_id": 4, "type": 1, "hero_id": forms[0]}},
        values[14009], values, balances, sources,
    )
    proj.apply(
        {"kind": "canteen_human_menu", "target_id": 4, "items": [], "timestamp": BASE_TS,
         "request": {"architecture_id": 4, "food_id": 101, "sell_num": 50}},
        values[14009], proj.replay_into(deepcopy(values)), balances, sources,
    )
    return proj, values, balances, sources


def _settle_proj(proj, values, balances, sources, timestamp):
    changes = proj.advance_human(timestamp, balances, sources, values[58001], values[14009])
    for aid, delta in changes.items():
        for row in values[58001]["backhome_hero"]:
            if row["archives_id"] == aid:
                row["fatigue"] = delta["after"]
    return proj


def _build_claim_proof(before, own, values, before_balances, before_sources, *,
                       timestamp, claim_sequence):
    tx = canteen_business.make_human_transaction(
        58106, {"architecture_id": 4}, timestamp, claim_sequence=claim_sequence
    )
    after = deepcopy(before)
    after_balances = deepcopy(before_balances)
    after_sources = deepcopy(before_sources)
    event_result = after.apply(tx, deepcopy(own), deepcopy(values), after_balances, after_sources)
    proof_values = deepcopy(values)
    proof_values.update({
        "canteen_human_before_own": deepcopy(own),
        "canteen_human_before_balances": deepcopy(before_balances),
        "canteen_human_before_sources": deepcopy(before_sources),
        "canteen_human_after_balances": deepcopy(after_balances),
        "canteen_human_after_sources": deepcopy(after_sources),
    })
    proof = {
        "transaction": deepcopy(tx),
        "before_projector": deepcopy(before),
        "after_projector": after,
        "values": proof_values,
    }
    return tx, proof, event_result, after, after_balances, after_sources


class CanteenHumanReceiptsTests(unittest.TestCase):
    def test_valid_pre_settled_claim_missing_coin39_and_captured_bank_ignored(self):
        proj, values, balances, sources = _setup_human_projector(include_coin39=False)
        self.assertNotIn(39, balances)
        t_claim = BASE_TS + 52 * 40
        _settle_proj(proj, values, balances, sources, t_claim)
        expected_amount = proj._business["earnings"]
        self.assertGreater(expected_amount, 0)

        # Leave a misleading frozen historical bank in 58003 to confirm actual captured
        # home does not taint the local recomputed receipt or coin 39 reward.
        values_with_old_bank = deepcopy(values)
        values_with_old_bank[58003]["canteens"][0]["business"]["earnings"] = 999999

        tx, proof, event_result, after, _, _ = _build_claim_proof(
            proj, values[14009], values_with_old_bank, balances, sources,
            timestamp=t_claim, claim_sequence=0,
        )
        tx_snap = deepcopy(tx)
        proof_snap = deepcopy(proof)
        result_snap = deepcopy(event_result)

        specs = human_receipts.receipt_specs(tx, proof, event_result)
        self.assertEqual(event_result, [])
        self.assertEqual(len(specs), 1)
        spec = specs[0]
        self.assertEqual(spec["family"], "canteen_human_claim")
        self.assertEqual(spec["key"], ["canteen_human_claim", 4, 0])
        self.assertEqual(spec["input"], {
            "architecture_id": 4,
            "claim_sequence": 0,
            "before_clock": t_claim,
            "after_clock": t_claim,
            "timestamp": t_claim,
        })
        self.assertEqual(spec["result"], {
            "response": {"result": 0, "earnings": expected_amount},
            "earnings": expected_amount,
            "currency_id": 39,
            "wallet_before": 0,
            "wallet_after": expected_amount,
            "items": [],
        })
        # Inputs must remain completely unmutated.
        self.assertEqual(tx, tx_snap)
        self.assertEqual(proof["transaction"], proof_snap["transaction"])
        self.assertEqual(proof["before_projector"].__dict__, proof_snap["before_projector"].__dict__)
        self.assertEqual(proof["after_projector"].__dict__, proof_snap["after_projector"].__dict__)
        self.assertEqual(proof["values"], proof_snap["values"])
        self.assertEqual(event_result, result_snap)

    def test_unsettled_now_after_clock_recomputes_via_preview_and_verifies_ingredient_debits(self):
        proj, values, balances, sources = _setup_human_projector(include_coin39=True)
        t1 = BASE_TS + 52 * 30
        _settle_proj(proj, values, balances, sources, t1)
        # Complete claim 0 first so bank is 0 and seq=1 at t1.
        tx0, _, _, after0, bal0, src0 = _build_claim_proof(
            proj, values[14009], values, balances, sources, timestamp=t1, claim_sequence=0
        )

        # Do NOT pre-settle t2 on `before`! Claim 1 spans [t1, t2], both debiting ingredients
        # (51013, 51022) and earning bank before minting coin 39.
        t2 = t1 + 52 * 35
        tx1, proof1, event_result1, _, after_bal1, _ = _build_claim_proof(
            after0, values[14009], values, bal0, src0, timestamp=t2, claim_sequence=1
        )
        self.assertLess(after_bal1[51013], bal0[51013])
        self.assertLess(after_bal1[51022], bal0[51022])
        specs = human_receipts.receipt_specs(tx1, proof1, event_result1)
        self.assertEqual(len(specs), 1)
        self.assertEqual(specs[0]["key"], ["canteen_human_claim", 4, 1])
        self.assertEqual(specs[0]["input"]["before_clock"], t1)
        self.assertEqual(specs[0]["input"]["after_clock"], t2)
        self.assertGreater(specs[0]["result"]["earnings"], 0)

        # Tampering ingredient consumption on after_balances must fail even when response & coin39 match.
        bad_ing = deepcopy(proof1)
        bad_ing["values"]["canteen_human_after_balances"][51013] += 1
        with self.assertRaisesRegex(ValueError, "canteen-human-proof-"):
            human_receipts.receipt_specs(tx1, bad_ing, event_result1)

        # Changing captured home furniture in proof['values'][58001] when now > before_clock
        # causes before.preview recomputation to diverge from `after` and reject cleanly.
        bad_home = deepcopy(proof1)
        for furn in bad_home["values"][58001]["canteen_furnitures"]:
            furn["level"] = 3
        with self.assertRaisesRegex(ValueError, "canteen-human-proof-"):
            human_receipts.receipt_specs(tx1, bad_home, event_result1)

    def test_multiple_claims_same_timestamp_distinct_sequence_and_duplicate_rejected(self):
        proj, values, balances, sources = _setup_human_projector(include_coin39=True)
        t_tick = BASE_TS + 52 * 40
        _settle_proj(proj, values, balances, sources, t_tick)

        tx_seq0, proof0, res0, after0, bal0, src0 = _build_claim_proof(
            proj, values[14009], values, balances, sources, timestamp=t_tick, claim_sequence=0
        )
        specs0 = human_receipts.receipt_specs(tx_seq0, proof0, res0)
        self.assertEqual(specs0[0]["key"], ["canteen_human_claim", 4, 0])

        # Second claim at the exact same timestamp `t_tick` with incremented sequence=1
        # (representing another settled claim bank at the same second) must get distinct key [..., 1].
        before1 = deepcopy(after0)
        before1._business["earnings"] = 123
        tx_seq1, proof1, res1, _, _, _ = _build_claim_proof(
            before1, values[14009], values, bal0, src0, timestamp=t_tick, claim_sequence=1
        )
        specs1 = human_receipts.receipt_specs(tx_seq1, proof1, res1)
        self.assertEqual(specs1[0]["key"], ["canteen_human_claim", 4, 1])
        self.assertNotEqual(specs0[0]["key"], specs1[0]["key"])

        # Replaying seq=0 against before1 (where current seq=1) must fail.
        replay_bad_proof = deepcopy(proof1)
        replay_bad_proof["transaction"] = deepcopy(tx_seq0)
        with self.assertRaisesRegex(ValueError, "canteen-human-proof-claim-sequence-mismatch"):
            human_receipts.receipt_specs(tx_seq0, replay_bad_proof, [])

        # Zero-earnings bank claim cannot be accepted.
        empty_proof = deepcopy(proof0)
        empty_proof["before_projector"]._business["earnings"] = 0
        with self.assertRaisesRegex(ValueError, "canteen-human-proof-"):
            human_receipts.receipt_specs(tx_seq0, empty_proof, [])

    def test_v1_and_v2_receipts_never_substitute_and_non_claim_kinds_rejected(self):
        proj, values, balances, sources = _setup_human_projector(include_coin39=True)
        t_tick = BASE_TS + 52 * 40
        _settle_proj(proj, values, balances, sources, t_tick)
        tx, proof, event_result, _, _, _ = _build_claim_proof(
            proj, values[14009], values, balances, sources, timestamp=t_tick, claim_sequence=0
        )

        # Reject non-claim human kinds and v1 legacy claim kind in h09_canteen_human_receipts.
        for other_tx in (
            {"kind": "canteen_human_job", "target_id": 4, "items": [], "timestamp": t_tick,
             "request": {"architecture_id": 4, "type": 1, "hero_id": 0}},
            {"kind": "canteen_human_menu", "target_id": 4, "items": [], "timestamp": t_tick,
             "request": {"architecture_id": 4, "food_id": 102, "sell_num": 5}},
            {"kind": "canteen_business_claim", "target_id": 4, "items": [], "timestamp": t_tick,
             "request": {"architecture_id": 4}},
            {"kind": "canteen_business_start", "target_id": 4, "items": [], "timestamp": t_tick,
             "request": {"architecture_id": 4}},
        ):
            bad = deepcopy(proof)
            bad["transaction"] = deepcopy(other_tx)
            with self.assertRaisesRegex(ValueError, "canteen-human-proof-"):
                human_receipts.receipt_specs(other_tx, bad, [])

        # Also prove existing v1 h09_receipts extractor never produces a canteen_business_claim
        # receipt for a canteen_human_claim fact.
        report = h09_receipts.extract_transaction_batch(
            {"role": [tx]},
            role_results={("role", 1): event_result},
            event_proofs={("role", 1): proof},
        )
        self.assertFalse(any(r.get("family") == "canteen_business_claim" for r in report["receipts"]))

    def test_rejects_bool_int_aliasing_and_all_tampered_proof_fields(self):
        proj, values, balances, sources = _setup_human_projector(include_coin39=True)
        t_tick = BASE_TS + 52 * 40
        _settle_proj(proj, values, balances, sources, t_tick)
        # First earn seq=0, then prepare seq=1 so claim_sequence == 1 (1 == True in naive Python!).
        _, _, _, after0, bal0, src0 = _build_claim_proof(
            proj, values[14009], values, balances, sources, timestamp=t_tick, claim_sequence=0
        )
        t_tick2 = t_tick + 52 * 40
        _settle_proj(after0, values, bal0, src0, t_tick2)
        tx, proof, event_result, _, _, _ = _build_claim_proof(
            after0, values[14009], values, bal0, src0, timestamp=t_tick2, claim_sequence=1
        )
        amount = proof["after_projector"]._response["earnings"]
        self.assertGreater(amount, 0)

        # Bool-vs-int conflation checks:
        bad_bool_tx = deepcopy(tx)
        bad_bool_tx["request"]["claim_sequence"] = True
        with self.assertRaisesRegex(ValueError, "canteen-human-proof-"):
            human_receipts.receipt_specs(bad_bool_tx, proof, event_result)

        bad_bool_proof_tx = deepcopy(proof)
        bad_bool_proof_tx["transaction"]["request"]["claim_sequence"] = True
        with self.assertRaisesRegex(ValueError, "canteen-human-proof-"):
            human_receipts.receipt_specs(tx, bad_bool_proof_tx, event_result)

        bad_bool_bank = deepcopy(proof)
        bad_bool_bank["after_projector"]._business["earnings"] = False  # 0 == False
        with self.assertRaisesRegex(ValueError, "canteen-human-proof-"):
            human_receipts.receipt_specs(tx, bad_bool_bank, event_result)

        bad_bool_res = deepcopy(proof)
        bad_bool_res["after_projector"]._response["result"] = False
        with self.assertRaisesRegex(ValueError, "canteen-human-proof-"):
            human_receipts.receipt_specs(tx, bad_bool_res, event_result)

        bad_bool_key = deepcopy(proof)
        bad_bool_key["values"]["canteen_human_after_balances"][True] = 1
        with self.assertRaisesRegex(ValueError, "canteen-human-proof-"):
            human_receipts.receipt_specs(tx, bad_bool_key, event_result)

        # Tampered event_result (non-empty rewards list or wrong type):
        with self.assertRaisesRegex(ValueError, "canteen-human-proof-"):
            human_receipts.receipt_specs(tx, proof, [{"id": 39, "num": amount}])

        # Tampered target_id (architecture != 4):
        bad_target_tx = {"kind": "canteen_human_claim", "target_id": 5, "items": [],
                         "timestamp": t_tick2, "request": {"architecture_id": 5, "claim_sequence": 1}}
        with self.assertRaisesRegex(ValueError, "canteen-human-proof-"):
            human_receipts.receipt_specs(bad_target_tx, proof, event_result)

        # Tampered after fields (response, seq, phase, accruing, wallet balance, source, missing context):
        mutations = []

        p = deepcopy(proof); p["after_projector"]._response["earnings"] += 1
        mutations.append(p)

        p = deepcopy(proof); p["after_projector"]._human_state["claim_sequence"] += 1
        mutations.append(p)

        p = deepcopy(proof); p["after_projector"]._human_state["bank_phase"] = (p["after_projector"]._human_state["bank_phase"] + 1) % quantum.INCOME_Q
        mutations.append(p)

        p = deepcopy(proof); p["after_projector"]._human_state["phases"][101]["sold"] += 1
        mutations.append(p)

        p = deepcopy(proof); p["after_projector"]._accruing += 1
        mutations.append(p)

        p = deepcopy(proof); p["after_projector"]._business["earnings"] = 1
        mutations.append(p)

        p = deepcopy(proof); p["values"]["canteen_human_after_balances"][39] += 1
        mutations.append(p)

        p = deepcopy(proof); p["values"]["canteen_human_after_sources"][39] = 17009
        mutations.append(p)

        p = deepcopy(proof); p["values"]["canteen_human_after_balances"][2] = 999
        p["values"]["canteen_human_after_sources"][2] = 15009
        mutations.append(p)

        p = deepcopy(proof); p["transaction"]["timestamp"] += 1
        mutations.append(p)

        p = deepcopy(proof); p["values"].pop(58169)
        mutations.append(p)

        p = deepcopy(proof); p["values"].pop("canteen_human_after_balances")
        mutations.append(p)

        p = deepcopy(proof); p["after_projector"]._business["last_receive_earnings_time"] += 1
        mutations.append(p)

        p = deepcopy(proof); p["after_projector"]._response_wallet += 1
        mutations.append(p)

        for bad_proof in mutations:
            with self.assertRaisesRegex(ValueError, "canteen-human-proof-"):
                human_receipts.receipt_specs(tx, bad_proof, event_result)


if __name__ == "__main__":
    unittest.main()
