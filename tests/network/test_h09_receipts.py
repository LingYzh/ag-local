from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import unittest

from v5_server.business import h09_receipts


def _legacy_state(*, role=None, daily=None, seven=None, monthly=None):
    return {
        "format_version": 7,
        "binding": {
            "session_config_sha256": "a" * 64,
            "seed_sha256": "b" * 64,
            "content_config_sha256": "c" * 64,
        },
        "revision": 670,
        "role_transactions": [] if role is None else role,
        "daily_sign_claims": [] if daily is None else daily,
        "seven_day_sign_claims": [] if seven is None else seven,
        "monthly_card_claims": [] if monthly is None else monthly,
    }


class ReceiptKeyTests(unittest.TestCase):
    def test_canonical_keys_preserve_json_scalar_types(self):
        self.assertNotEqual(h09_receipts.canonical_key(["claim", True]),
                            h09_receipts.canonical_key(["claim", 1]))
        self.assertNotEqual(h09_receipts.canonical_key(["claim", 1]),
                            h09_receipts.canonical_key(["claim", "1"]))

    def test_daily_seven_and_small_month_card_scopes_are_distinct(self):
        first = _legacy_state(
            daily=[{"day": "2026-11-09", "reward_id": 2, "reward_num": 5000}],
            seven=[{"day": "2026-11-09", "activity_id": 4400101,
                    "reward_id": 38, "reward_num": 20}],
            monthly=[{"day": "2026-11-09", "reward_id": 1, "reward_num": 90}],
        )
        report = h09_receipts.extract_validated_legacy(
            first, seed={}, base_role_targets={},
        )
        by_family = {row["family"]: row for row in report["receipts"]}
        self.assertEqual(set(by_family), {"daily_sign", "seven_day_sign", "small_month_card"})
        self.assertIn(",3,", by_family["daily_sign"]["key"])
        self.assertIn(",4400101,", by_family["seven_day_sign"]["key"])
        self.assertEqual(by_family["daily_sign"]["source"], ("daily", 1))
        self.assertEqual(by_family["seven_day_sign"]["source"], ("seven", 1))
        self.assertEqual(by_family["small_month_card"]["source"], ("monthly", 1))

        same_daily_later_claim = _legacy_state(
            daily=[{"day": "2026-11-09", "reward_id": 2, "reward_num": 5000}],
        )
        different_daily_day = _legacy_state(
            daily=[{"day": "2026-11-10", "reward_id": 2, "reward_num": 5000}],
        )
        self.assertEqual(
            h09_receipts.extract_validated_legacy(
                same_daily_later_claim, seed={}, base_role_targets={},
            )["receipts"][0]["key"],
            by_family["daily_sign"]["key"],
        )
        self.assertNotEqual(
            h09_receipts.extract_validated_legacy(
                different_daily_day, seed={}, base_role_targets={},
            )["receipts"][0]["key"],
            by_family["daily_sign"]["key"],
        )

    def test_month_card_key_is_global_for_the_logical_day(self):
        one = _legacy_state(monthly=[{
            "day": "2026-11-09", "reward_id": 1, "reward_num": 90,
        }])
        two = _legacy_state(monthly=[{
            "day": "2026-11-09", "reward_id": 1, "reward_num": 180,
        }])
        first = h09_receipts.extract_validated_legacy(
            one, seed={}, base_role_targets={},
        )["receipts"][0]
        second = h09_receipts.extract_validated_legacy(
            two, seed={}, base_role_targets={},
        )["receipts"][0]
        self.assertEqual(first["key"], second["key"])
        self.assertNotEqual(first["input_sha256"], second["input_sha256"])


class RoleReceiptTests(unittest.TestCase):
    def test_task_claim_retries_share_period_key_but_new_period_does_not(self):
        from v5_server.business import h07_task_rewards

        before_daily_reset = int(
            __import__("datetime").datetime(2026, 11, 9, 4, 59,
                                             tzinfo=h07_task_rewards.UTC8).timestamp()
        )
        after_daily_reset = before_daily_reset + 60
        self.assertNotEqual(
            h09_receipts._period_for_task(before_daily_reset, 6001),
            h09_receipts._period_for_task(after_daily_reset, 6001),
        )

        tx = {"kind": "task_reward", "target_id": 6001, "items": [],
              "timestamp": after_daily_reset}
        result = [{"id": 12, "num": 10}]
        first = h09_receipts.extract_validated_legacy(
            _legacy_state(role=[tx]), seed={}, base_role_targets={},
            replay_outputs={"role_results": {("role", 1): result}},
        )["receipts"][0]
        same_period_tx = dict(tx, timestamp=after_daily_reset + 120)
        same_period = h09_receipts.extract_validated_legacy(
            _legacy_state(role=[same_period_tx]), seed={}, base_role_targets={},
            replay_outputs={"role_results": {("role", 1): result}},
        )["receipts"][0]
        next_period_tx = dict(tx, timestamp=after_daily_reset + 86400)
        next_period = h09_receipts.extract_validated_legacy(
            _legacy_state(role=[next_period_tx]), seed={}, base_role_targets={},
            replay_outputs={"role_results": {("role", 1): result}},
        )["receipts"][0]
        self.assertEqual(first["key"], same_period["key"])
        self.assertNotEqual(first["key"], next_period["key"])

    def test_gm_operation_id_with_changed_payload_is_a_conflict(self):
        payload_one = "1" * 64
        payload_two = "2" * 64
        rows = [
            {"kind": "gm_message", "target_id": 1, "items": [], "timestamp": 10,
             "operation_id": "operation-1", "payload_sha256": payload_one,
             "message_id": 900001, "character_id": 1, "body": "first"},
            {"kind": "gm_message", "target_id": 1, "items": [], "timestamp": 11,
             "operation_id": "operation-1", "payload_sha256": payload_two,
             "message_id": 900002, "character_id": 1, "body": "second"},
        ]
        report = h09_receipts.extract_transaction_batch({"role": rows})
        self.assertTrue(any(item["reason"] == "receipt-key-conflict"
                            and item.get("family") == "gm_operation"
                            for item in report["unsupported"]))
        self.assertEqual(len(report["receipts"]), 1)

    def test_repeatable_purchase_has_an_explicit_no_receipt_classification(self):
        tx = {"kind": "fixed_shop_purchase", "target_id": 11,
              "items": [{"id": 8, "num": 1}], "timestamp": 100}
        report = h09_receipts.extract_transaction_batch({"role": [tx]})
        self.assertEqual(report["receipts"], [])
        self.assertFalse(report["unsupported"])
        self.assertEqual(report["no_receipt"][0]["reason"],
                         "repeatable_purchase_or_consumption")

    def test_weekly_and_recharge_claims_use_frozen_configured_rewards(self):
        from v5_server.business import h08_recharge_rewards as recharge
        from v5_server.business import h08_weekly_mode_rules as weekly

        weekly_tx = {
            "kind": "weekly_black_zone_claim", "target_id": 1,
            "items": [], "timestamp": 1_800_000_000,
            "request": {"claim_ids": [1]},
        }
        weekly_items = weekly.claim_rewards(True, [1])
        weekly_report = h09_receipts.extract_transaction_batch(
            {"role": [weekly_tx]},
            role_results={("role", 1): weekly_items},
        )
        weekly_receipt = next(row for row in weekly_report["receipts"]
                              if row["family"] == "weekly_black_zone_claim")
        self.assertEqual(json.loads(weekly_receipt["key"]),
                         ["weekly_black_zone_claim", 1])
        self.assertEqual(weekly_report["unsupported"], [])

        total_id = next(item_id for item_id, row in recharge.rules.TOTAL_RECHARGE_ROWS.items()
                        if row[0] == recharge.rules.TOTAL_TARGET_VERSION
                        and recharge._grantable(34012, item_id))
        total_tx = {
            "kind": "total_recharge_claim", "target_id": total_id,
            "items": [], "timestamp": 1_800_000_000,
            "request": {"id_list": [total_id]},
        }
        total_report = h09_receipts.extract_transaction_batch(
            {"role": [total_tx]},
            role_results={("role", 1): recharge._reward_list(34012, [total_id])},
        )
        receipt = total_report["receipts"][0]
        self.assertEqual(json.loads(receipt["key"]),
                         ["total_recharge_claim",
                          recharge.rules.TOTAL_RECHARGE_ROWS[total_id][0], total_id])
        self.assertEqual(total_report["unsupported"], [])

    def test_chat_ack_is_indexed_as_durable_no_receipt_fact(self):
        report = h09_receipts.extract_transaction_batch({"role": [{
            "kind": "gm_chat_read", "target_id": 900001,
            "items": [], "timestamp": 10,
        }]})
        self.assertEqual(report["receipts"], [])
        self.assertEqual(report["unsupported"], [])
        self.assertEqual(report["no_receipt"][0]["reason"],
                         "durable-chat-ack-without-reward-receipt")
        index = next(row for row in report["indexes"]
                     if row["namespace"] == "gm-chat-read")
        self.assertEqual(index["entries"], [(900001, True)])

    def test_canteen_business_receipt_uses_prior_bank_interval(self):
        from v5_server.business import h08_canteen_business as canteen

        values = {
            58001: {"canteens": [{"id": 4, "careers": [],
                                  "signature_dish": [], "accruing_earnings": 0}]},
            58003: {"canteens": [{"id": 4, "careers": [],
                                  "signature_dish": [],
                                  "business": {"earnings": 250,
                                               "last_earnings_update_time": 120,
                                               "last_receive_earnings_time": 100}}],
                    "food": []},
        }
        before = canteen.Projector(values)
        before._active = True
        before._accruing = 500
        transaction = {
            "kind": "canteen_business_claim", "target_id": 4,
            "items": [], "timestamp": 200,
            "request": {"architecture_id": 4},
        }
        after = deepcopy(before)
        applied = after.apply(transaction, {}, values, {39: 1000}, {39: 15009})
        report = h09_receipts.extract_transaction_batch(
            {"role": [transaction]}, role_results={("role", 1): applied},
            event_proofs={("role", 1): {
                "before_projector": before, "after_projector": after,
                "values": deepcopy(values),
            }},
        )
        self.assertEqual(applied, [])
        self.assertEqual(report["unsupported"], [])
        receipt = next(row for row in report["receipts"]
                       if row["family"] == "canteen_business_claim")
        self.assertEqual(json.loads(receipt["key"]),
                         ["canteen_business_claim", 4, 100, 120, 250])

    def test_expired_material_receipt_uses_queue_batch_and_transition(self):
        from v5_server.business import h08_expired_materials as expired

        values = {
            15009: {"currency_list": [{"id": 2, "num": 1000}]},
            17007: {"invalid_item_list": [
                {"id": 53153, "num": 2, "time_valid": 12345},
            ]},
            17009: {"material_list": [{"id": 53153, "num": 17}]},
        }
        transaction = expired.make_transaction(17018, {}, 1_800_000_000)
        before = expired.Projector(values)
        after = deepcopy(before)
        balances, sources = {2: 1000, 53153: 17}, {2: 15009, 53153: 17009}
        applied = after.apply(transaction, {}, values, balances, sources)
        report = h09_receipts.extract_transaction_batch(
            {"role": [transaction]}, role_results={("role", 1): applied},
            event_proofs={("role", 1): {
                "before_projector": before, "after_projector": after,
                "values": deepcopy(values),
            }},
        )
        self.assertEqual(report["unsupported"], [])
        receipt = next(row for row in report["receipts"]
                       if row["family"] == "expired_material_claim")
        self.assertEqual(json.loads(receipt["key"])[0],
                         "expired_material_claim")
        self.assertEqual(after._provider["invalid_item_list"], [])

    def test_station_finish_receipt_is_scoped_to_consumed_dispatch_generation(self):
        from tests.network.test_h07_station import (
            _balances, _epoch, _queue, _transaction as station_transaction,
            _values as station_values,
        )
        from v5_server.business import h07_station as station

        start = _epoch()
        first_values = station_values(anchor=start,
                                      queue=[_queue(start=start)])
        first_tx = station_transaction(67006, {"area_id": 10001},
                                       start + 20 * 3600 + 60)
        first_before = station.Projector(first_values)
        first_after = deepcopy(first_before)
        first_own = deepcopy(first_values[14009])
        first_balances, first_sources = _balances(first_values)
        first_rewards = first_after.apply(first_tx, first_own, first_values,
                                          first_balances, first_sources)
        first_report = h09_receipts.extract_transaction_batch(
            {"role": [first_tx]}, role_results={("role", 1): first_rewards},
            event_proofs={("role", 1): {
                "before_projector": first_before,
                "after_projector": first_after,
                "values": deepcopy(first_values),
            }},
        )
        self.assertEqual(first_report["unsupported"], [])
        first_receipt = next(row for row in first_report["receipts"]
                             if row["family"] == "station_finish")
        first_key = json.loads(first_receipt["key"])
        self.assertEqual(first_key[:2], ["station_finish", 10001])

        next_start = start + 1
        next_values = station_values(anchor=next_start,
                                     queue=[_queue(start=next_start)])
        next_tx = station_transaction(67006, {"area_id": 10001},
                                      next_start + 20 * 3600 + 60)
        next_before = station.Projector(next_values)
        next_after = deepcopy(next_before)
        next_own = deepcopy(next_values[14009])
        next_balances, next_sources = _balances(next_values)
        next_rewards = next_after.apply(next_tx, next_own, next_values,
                                        next_balances, next_sources)
        next_report = h09_receipts.extract_transaction_batch(
            {"role": [next_tx]}, role_results={("role", 1): next_rewards},
            event_proofs={("role", 1): {
                "before_projector": next_before,
                "after_projector": next_after,
                "values": deepcopy(next_values),
            }},
        )
        next_receipt = next(row for row in next_report["receipts"]
                            if row["family"] == "station_finish")
        self.assertNotEqual(first_receipt["key"], next_receipt["key"])

    def test_battle_update_accepts_bounded_map_get_without_iteration(self):
        class IndexedSignatures:
            def get(self, battle_id):
                return (77, 1234) if battle_id == 77 else None

            def __iter__(self):
                raise AssertionError("lifetime battle map must not be iterated")

        tx = {"kind": "resource_battle", "target_id": 10,
              "items": [], "timestamp": 20,
              "request": {"battle_id": 77}}
        report = h09_receipts.extract_transaction_batch(
            {"role": [tx]}, battle_index_updates={"resource": IndexedSignatures()},
        )
        index = next(row for row in report["indexes"]
                     if row["namespace"] == "settled-battles:resource")
        self.assertEqual(index["entries"], [(77, (77, 1234))])
        self.assertEqual(report["no_receipt"][0]["reason"],
                         "settled_battle_signature_index")

    def test_seizure_receipt_uses_projected_reset_period_and_apply_rewards(self):
        from v5_server.business import h08_seizure_rewards as seizure

        utc8 = timezone(timedelta(hours=8))
        reset = int(datetime(2026, 11, 5, 5, tzinfo=utc8).timestamp())
        timestamp = reset - 60
        values = {
            10503: {"timestamp": timestamp - 1,
                    "next_weekly_refresh_time": timestamp + 604800},
            35011: {"stage_id": 3070101, "today_max_score": 4000,
                    "sum_score": 4000, "refresh_timestamp": reset,
                    "got_reward_id_list": []},
            15009: {"currency_list": [{"id": 2, "num": 10000}]},
            17009: {"material_list": [{"id": 40504, "num": 40}]},
        }
        transaction = seizure.make_transaction(
            35014, {"id_list": [10001]}, timestamp,
        )
        before = seizure.Projector(values)
        after = deepcopy(before)
        balances, sources = {2: 10000, 40504: 40}, {2: 15009, 40504: 17009}
        applied = after.apply(transaction, {}, values, balances, sources)
        report = h09_receipts.extract_transaction_batch(
            {"role": [transaction]}, role_results={("role", 1): applied},
            event_proofs={("role", 1): {
                "before_projector": before, "after_projector": after,
                "values": deepcopy(values),
            }},
        )
        self.assertEqual(report["unsupported"], [])
        receipt = next(row for row in report["receipts"]
                       if row["family"] == "seizure_reward")
        self.assertEqual(json.loads(receipt["key"]),
                         ["seizure_reward", reset, 10001])
        self.assertEqual(applied, seizure._reward_list([10001]))

    def test_canteen_task_receipt_uses_exact_dispatched_row_generation(self):
        from tests.network.test_h08_canteen_claim import (
            balances_and_sources, transaction_for, values_from_fixture,
        )
        from v5_server.business import h08_canteen_claim as canteen

        values = values_from_fixture()
        transaction = transaction_for([1])
        before = canteen.Projector(values)
        after = deepcopy(before)
        balances, sources = balances_and_sources(values)
        applied = after.apply(transaction, {}, values, balances, sources)
        proof = {"before_projector": before, "after_projector": after,
                 "values": deepcopy(values)}
        report = h09_receipts.extract_transaction_batch(
            {"role": [transaction]}, role_results={("role", 1): applied},
            event_proofs={("role", 1): proof},
        )
        self.assertEqual(report["unsupported"], [])
        first = next(row for row in report["receipts"]
                     if row["family"] == "canteen_task_claim")
        self.assertEqual(json.loads(first["key"])[0:3],
                         ["canteen_task_claim", 4, 1])

        next_values = deepcopy(values)
        next_values[58001]["canteens"][0]["entrust"][0]["start_time"] += 1
        next_transaction = transaction_for([1], now=transaction["timestamp"] + 1)
        next_before = canteen.Projector(next_values)
        next_after = deepcopy(next_before)
        next_balances, next_sources = balances_and_sources(next_values)
        next_applied = next_after.apply(next_transaction, {}, next_values,
                                        next_balances, next_sources)
        next_report = h09_receipts.extract_transaction_batch(
            {"role": [next_transaction]}, role_results={("role", 1): next_applied},
            event_proofs={("role", 1): {
                "before_projector": next_before, "after_projector": next_after,
                "values": deepcopy(next_values),
            }},
        )
        next_receipt = next(row for row in next_report["receipts"]
                            if row["family"] == "canteen_task_claim")
        self.assertNotEqual(first["key"], next_receipt["key"])

    def test_domain_claims_without_transition_proof_are_explicitly_unsupported(self):
        tx = {"kind": "expired_material_claim", "target_id": 1,
              "items": [], "timestamp": 1_800_000_000, "request": {}}
        report = h09_receipts.extract_transaction_batch(
            {"role": [tx]}, role_results={("role", 1): []},
        )
        self.assertEqual(report["receipts"], [])
        self.assertEqual(report["unsupported"][0]["reason"],
                         "receipt-extraction-typed-transition-proof-missing-expired_material_claim")

    def test_missing_typed_task_result_is_explicit_unsupported(self):
        tx = {"kind": "task_reward", "target_id": 6001,
              "items": [], "timestamp": 1_800_000_000}
        report = h09_receipts.extract_transaction_batch({"role": [tx]})
        self.assertEqual(report["receipts"], [])
        self.assertEqual(report["unsupported"][0]["reason"],
                         "receipt-extraction-typed-result-missing-task_reward")


class ExtractionAndIndexTests(unittest.TestCase):
    def test_legacy_and_batch_extraction_are_deterministic_and_use_expected_sources(self):
        daily = {"day": "2026-11-09", "reward_id": 2, "reward_num": 5000}
        mail = {"kind": "mail_attachment_claim", "target_id": 123,
                "items": [{"id": 2, "num": 5000}], "timestamp": 1_800_000_000}
        state = _legacy_state(role=[mail], daily=[daily])
        imported_a = h09_receipts.extract_validated_legacy(
            state, seed={}, base_role_targets={},
        )
        imported_b = h09_receipts.extract_validated_legacy(
            state, seed={}, base_role_targets={},
        )
        self.assertEqual(imported_a["receipts"], imported_b["receipts"])
        self.assertEqual(imported_a["receipts"][0]["source"], ("daily", 1))
        self.assertEqual(imported_a["receipts"][1]["source"], ("role", 1))
        self.assertTrue(all(row["origin"] == "legacy_state"
                            for row in imported_a["receipts"]))

        appended = {"daily": [daily], "role": [mail]}
        batch_a = h09_receipts.extract_transaction_batch(appended)
        batch_b = h09_receipts.extract_transaction_batch(appended)
        self.assertEqual(batch_a["receipts"], batch_b["receipts"])
        self.assertEqual([row["source"] for row in batch_a["receipts"]],
                         [("daily", 1), ("role", 1)])
        self.assertTrue(all(row["origin"] == "mutation"
                            for row in batch_a["receipts"]))

    def test_unknown_business_kind_blocks_instead_of_getting_generic_key(self):
        report = h09_receipts.extract_transaction_batch({"role": [{
            "kind": "future_reward_like_event", "target_id": 17,
            "items": [], "timestamp": 1,
        }]})
        self.assertEqual(report["receipts"], [])
        self.assertEqual(report["unsupported"][0]["reason"],
                         "enabled-kind-has-no-extractor-policy")

    def test_role_capability_delta_uses_existing_highwater_without_history_scan(self):
        transaction = {"kind": "servant_merge", "request": {"new_uid": 42}}
        delta = h09_receipts.extract_role_capability_delta(
            transaction, highwater={"servant": 41, "equipment": 7},
        )
        self.assertEqual(delta["granted"], {
            "servant_lock": [42], "servant_refine": [42],
        })
        self.assertEqual(delta["highwater"], {"servant": 42, "equipment": 7})

    def test_legacy_seed_claims_have_no_fabricated_stream_source(self):
        seed = {17027: {"version": 2, "open_sign": True,
                        "login_days": 0, "award_ids": [9]}}
        report = h09_receipts.extract_validated_legacy(
            _legacy_state(), seed=seed, base_role_targets={},
        )
        login_receipt = next(row for row in report["receipts"]
                             if row["family"] == "accumulate_sign_reward")
        self.assertIsNone(login_receipt["source"])
        self.assertEqual(login_receipt["origin"], "legacy_seed")

    def test_missing_seed_award_ids_are_reported_without_inference(self):
        seed = {17027: {"version": 2, "open_sign": True, "login_days": 0}}
        report = h09_receipts.extract_validated_legacy(
            _legacy_state(), seed=seed, base_role_targets={},
        )
        self.assertFalse(any(row["family"] == "accumulate_sign_reward"
                             for row in report["receipts"]))
        self.assertFalse(any(row["kind"] == "accumulate_sign_seed"
                             for row in report["unsupported"]))

    def test_current_registry_marks_every_enabled_kind(self):
        snapshot = h09_receipts.registry_snapshot()
        self.assertEqual(set(snapshot["streams"]), {"role", "daily", "seven", "monthly"})
        self.assertGreater(snapshot["counts"]["receipt"], 0)
        self.assertGreater(snapshot["counts"]["no_receipt"], 0)
        self.assertEqual(snapshot["counts"]["unsupported"], 0)
        self.assertEqual(snapshot["role_kinds"]["idol_rank_claim"],
                         {"status": "receipt", "family_or_reason": "idol_rank_claim"})
        self.assertIn("weekly_black_zone_claim", snapshot["role_kinds"])
        self.assertEqual(snapshot['role_kinds']['summer_pub_v1']['family_or_reason'], 'summer_pub_first')
        self.assertEqual(snapshot["role_kinds"]["weekly_black_zone_claim"]["status"],
                         "receipt")
        self.assertEqual(
            snapshot["role_kinds"]["resource_battle"]["family_or_reason"],
            "settled_battle_signature_index",
        )
        self.assertEqual(
            snapshot["role_kinds"]["gm_chat_read"]["family_or_reason"],
            "durable-chat-ack-without-reward-receipt",
        )


if __name__ == "__main__":
    unittest.main()
