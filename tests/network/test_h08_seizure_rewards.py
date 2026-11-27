from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h08_seizure_rewards as seizure
from v5_server.business import h08_seizure_rules as rules
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec


_UTC8 = timezone(timedelta(hours=8))
_UINT32_MAX = 0xFFFFFFFF
_SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
_RESET = int(datetime(2026, 10, 29, 5, tzinfo=_UTC8).timestamp())


def _values(*, score: int = 4000, reset: int = _RESET,
            claimed: list[int] | None = None) -> dict:
    return {
        35011: {
            "stage_id": 3070101,
            "challenge_rate": 1.0,
            "affix_info": {"affix_id_list": [9201, 9215], "refresh_timestamp": reset},
            "today_max_score": 5000,
            "sum_score": score,
            "refresh_timestamp": reset,
            "got_reward_id_list": [] if claimed is None else list(claimed),
            "provider_extension": {"preserve": [1, "opaque"]},
        },
        15009: {"currency_list": [
            {"id": 2, "num": 10000}, {"id": 47, "num": 100},
        ]},
        17009: {"material_list": [{"id": 40504, "num": 40}]},
    }


def _inventory(values: dict) -> tuple[dict[int, int], dict[int, int]]:
    balances = {
        row["id"]: row["num"]
        for command, field in ((15009, "currency_list"), (17009, "material_list"))
        for row in values[command][field]
    }
    sources = {
        row["id"]: command
        for command, field in ((15009, "currency_list"), (17009, "material_list"))
        for row in values[command][field]
    }
    return balances, sources


def _transaction(reward_ids: list[int], timestamp: int = _RESET - 60) -> dict:
    transaction = seizure.make_transaction(35014, {"id_list": reward_ids}, timestamp)
    if transaction is None:
        raise AssertionError("valid reward claim was rejected by the request contract")
    return transaction


class SeizureRewardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def test_fresh_provider_uses_utc8_rotation_and_separate_reset_anchors(self):
        def at(day):
            return int(datetime(2026, 1, day, 5, tzinfo=_UTC8).timestamp())

        thursday = seizure.fresh_provider(at(1))
        self.assertEqual(thursday, {
            'stage_id': 3070101, 'challenge_rate': 1.0,
            'affix_info': {'affix_id_list': [9207, 9221], 'refresh_timestamp': at(3)},
            'today_max_score': 0, 'sum_score': 0,
            'refresh_timestamp': at(8), 'got_reward_id_list': [],
        })
        values = {35011: thursday, 10503: {'timestamp': at(1)}}
        legacy = seizure.Projector(values)
        current = seizure.Projector(values)
        current.advance(at(3) - 1, local_schedule=True)
        self.assertEqual(current.render_into({})[35011]['stage_id'], 3070102)
        current.advance(at(3), local_schedule=True)
        saturday = current.render_into({})[35011]
        self.assertEqual(saturday, seizure.fresh_provider(at(3)))
        self.assertEqual(saturday['stage_id'], 3070103)
        self.assertEqual(saturday['challenge_rate'], 1.2)
        self.assertEqual(saturday['affix_info'], {'affix_id_list': [9208, 9222], 'refresh_timestamp': at(5)})
        self.assertEqual(saturday['refresh_timestamp'], at(8))
        legacy.advance(at(3))
        self.assertEqual(legacy.render_into({})[35011]['stage_id'], 3070101)

    def test_fixed_contract_and_protobuf_shape(self):
        self.assertEqual(seizure.PROVIDER_COMMAND, 35011)
        self.assertEqual(seizure.RPC_SPECS[35014], (
            "seizure_reward", "p35_pb.cs_35014", "p35_pb.sc_35015",
            {"id_list"}, {"id_list"},
        ))
        self.assertTrue(seizure.NO_TASK_EFFECT)
        self.assertTrue(seizure.NOTIFY_PROVIDER)
        self.assertEqual(set(rules.REWARD_RULES), set(range(10001, 10013)))
        self.assertEqual(rules.ITEM_SOURCES, {2: 15009, 47: 15009, 40504: 17009})
        self.assertEqual(len(seizure.RULES_SHA256), 64)

        request = {"id_list": [10001, 10002]}
        encoded_request = self.codec.encode("p35_pb.cs_35014", request)
        self.assertEqual(self.codec.decode("p35_pb.cs_35014", encoded_request), request)
        response = {"result": 0, "reward_list": [
            {"id": 2, "num": 4000}, {"id": 40504, "num": 8},
        ]}
        self.assertTrue(seizure.validate_response(35014, request, response))
        encoded_response = self.codec.encode("p35_pb.sc_35015", response)
        decoded_response = self.codec.decode("p35_pb.sc_35015", encoded_response)
        self.assertEqual(decoded_response, response)
        self.assertFalse(seizure.validate_response(35014, request, {
            "result": 0, "reward_list": [{"id": 2, "num": 4001}, {"id": 40504, "num": 8}],
        }))

    def test_multi_id_claim_is_atomic_and_replays_from_the_same_seed(self):
        values = _values(score=4000)
        original_values = deepcopy(values)
        balances, sources = _inventory(values)
        original_balances, original_sources = deepcopy(balances), deepcopy(sources)
        transaction = _transaction([10001, 10002])

        projector = seizure.Projector(values)
        rewards = projector.apply(transaction, {}, values, balances, sources)
        expected_rewards = [{"id": 2, "num": 4000}, {"id": 40504, "num": 8}]
        self.assertEqual(rewards, expected_rewards)
        self.assertEqual(projector._response, {"result": 0, "reward_list": expected_rewards})
        self.assertEqual(projector.render_into({})[35011]["got_reward_id_list"], [10001, 10002])
        self.assertEqual(projector.render_into({})[35011]["sum_score"], 4000)
        self.assertEqual(balances[2], original_balances[2] + 4000)
        self.assertEqual(balances[40504], original_balances[40504] + 8)
        self.assertEqual(sources, original_sources)
        self.assertEqual(values, original_values)

        reopened_balances, reopened_sources = _inventory(original_values)
        reopened = seizure.Projector(original_values)
        replayed = reopened.apply(transaction, {}, original_values,
                                  reopened_balances, reopened_sources)
        self.assertEqual(replayed, rewards)
        self.assertEqual(reopened.render_into({}), projector.render_into({}))
        self.assertEqual(reopened_balances, balances)
        self.assertEqual(reopened_sources, sources)

        before = (deepcopy(projector.render_into({})), deepcopy(balances), deepcopy(sources))
        with self.assertRaisesRegex(ValueError, "already-claimed"):
            projector.apply(transaction, {}, values, balances, sources)
        self.assertEqual((projector.render_into({}), balances, sources), before)

    def test_empty_duplicate_unknown_and_partially_unqualified_requests_fail_closed(self):
        for ids in ([], [10001, 10001], [10001, 99999], [True], ["10001"]):
            with self.subTest(ids=ids):
                self.assertIsNone(seizure.make_transaction(35014, {"id_list": ids}, _RESET - 60))
        self.assertIsNone(seizure.make_transaction(
            35014, {"id_list": [10001], "extra": 1}, _RESET - 60,
        ))

        cases = (
            (_values(score=4000), [10001, 10003], "score-insufficient"),
            (_values(score=24000, claimed=[10001]), [10001, 10002], "already-claimed"),
        )
        for values, ids, error in cases:
            with self.subTest(error=error):
                balances, sources = _inventory(values)
                before = (deepcopy(values), deepcopy(balances), deepcopy(sources))
                projector = seizure.Projector(values)
                with self.assertRaisesRegex(ValueError, error):
                    projector.apply(_transaction(ids), {}, values, balances, sources)
                self.assertEqual(values, before[0])
                self.assertEqual(balances, before[1])
                self.assertEqual(sources, before[2])
                self.assertEqual(projector.render_into({}), {35011: values[35011]})

    def test_week_boundary_resets_only_due_week_state_and_expired_claim_fails(self):
        original = _values(score=24000, claimed=[10001])
        provider_before = deepcopy(original[35011])
        advanced = seizure._advance_provider_clock(provider_before, _RESET)
        self.assertEqual(advanced["refresh_timestamp"], _RESET + rules.WEEK_SECONDS)
        self.assertEqual(advanced["sum_score"], 0)
        self.assertEqual(advanced["today_max_score"], 0)
        self.assertEqual(advanced["got_reward_id_list"], [])
        self.assertEqual(advanced["stage_id"], provider_before["stage_id"])
        self.assertEqual(advanced["affix_info"], provider_before["affix_info"])
        self.assertEqual(advanced["provider_extension"], provider_before["provider_extension"])
        self.assertEqual(provider_before, original[35011])

        balances, sources = _inventory(original)
        before = (deepcopy(original), deepcopy(balances), deepcopy(sources))
        projector = seizure.Projector(original)
        expired = _transaction([10002], _RESET)
        with self.assertRaisesRegex(ValueError, "score-insufficient"):
            projector.apply(expired, {}, original, balances, sources)
        self.assertEqual(original, before[0])
        self.assertEqual(balances, before[1])
        self.assertEqual(sources, before[2])
        self.assertEqual(projector.render_into({}), {35011: original[35011]})

        stale_time = _RESET - rules.WEEK_SECONDS - 1
        with self.assertRaisesRegex(ValueError, "provider-clock-stale"):
            seizure._advance_provider_clock(original[35011], stale_time)
        invalid_clock = _values(reset=_RESET + 1)
        with self.assertRaisesRegex(ValueError, "provider-clock-or-score-invalid"):
            seizure.Projector(invalid_clock).apply(
                _transaction([10001]), {}, invalid_clock,
                *_inventory(invalid_clock),
            )

    def test_advance_is_detached_idempotent_and_preserves_current_week(self):
        values = _values(score=24000, claimed=[10001])
        original_values = deepcopy(values)
        projector = seizure.Projector(values)
        original_seed = deepcopy(projector._provider)

        rendered = projector.render_into({})
        rendered[35011]["got_reward_id_list"].clear()
        self.assertEqual(projector._provider, original_seed)
        self.assertEqual(values, original_values)

        same_week = _RESET - 60
        projector.advance(same_week)
        after_first_advance = deepcopy(projector._provider)
        self.assertEqual(after_first_advance, original_seed)
        projector.advance(same_week)
        self.assertEqual(projector._provider, after_first_advance)
        self.assertEqual(values, original_values)

        projector.advance(_RESET)
        after_reset = deepcopy(projector._provider)
        self.assertEqual(after_reset["refresh_timestamp"], _RESET + rules.WEEK_SECONDS)
        self.assertEqual(after_reset["sum_score"], 0)
        self.assertEqual(after_reset["today_max_score"], 0)
        self.assertEqual(after_reset["got_reward_id_list"], [])
        projector.advance(_RESET)
        self.assertEqual(projector._provider, after_reset)
        self.assertEqual(values, original_values)

    def test_advance_rejects_invalid_clock_without_partial_update(self):
        invalid_values = _values(reset=_RESET + 1, score=24000, claimed=[10001])
        projector = seizure.Projector(invalid_values)
        before = deepcopy(projector._provider)
        with self.assertRaisesRegex(ValueError, "provider-clock-or-score-invalid"):
            projector.advance(_RESET)
        self.assertEqual(projector._provider, before)

        with self.assertRaisesRegex(ValueError, "timestamp-invalid"):
            seizure.Projector(_values()).advance(True)

    def test_inventory_overflow_and_source_conflict_do_not_partially_commit(self):
        overflow_values = _values(score=2000)
        overflow_balances, overflow_sources = _inventory(overflow_values)
        overflow_balances[2] = _UINT32_MAX - 1999
        before_overflow = (
            deepcopy(overflow_values), deepcopy(overflow_balances), deepcopy(overflow_sources),
        )
        projector = seizure.Projector(overflow_values)
        with self.assertRaisesRegex(ValueError, "inventory-overflow"):
            projector.apply(_transaction([10001]), {}, overflow_values,
                           overflow_balances, overflow_sources)
        self.assertEqual(overflow_values, before_overflow[0])
        self.assertEqual(overflow_balances, before_overflow[1])
        self.assertEqual(overflow_sources, before_overflow[2])
        self.assertEqual(projector.render_into({}), {35011: overflow_values[35011]})

        source_values = _values(score=2000)
        source_balances, source_map = _inventory(source_values)
        source_map[40504] = 15009
        before_source = (deepcopy(source_values), deepcopy(source_balances), deepcopy(source_map))
        projector = seizure.Projector(source_values)
        with self.assertRaisesRegex(ValueError, "inventory-source-conflict"):
            projector.apply(_transaction([10001]), {}, source_values,
                           source_balances, source_map)
        self.assertEqual(source_values, before_source[0])
        self.assertEqual(source_balances, before_source[1])
        self.assertEqual(source_map, before_source[2])

    def test_rare_currency_is_added_to_the_currency_provider_source(self):
        values = _values(score=20000)
        balances, sources = _inventory(values)
        del balances[47]
        del sources[47]
        before = balances[47] if 47 in balances else 0
        projector = seizure.Projector(values)
        rewards = projector.apply(_transaction([10010]), {}, values, balances, sources)
        self.assertEqual(rewards, [{"id": 2, "num": 2000}, {"id": 47, "num": 20}])
        self.assertEqual(balances[47], before + 20)
        self.assertEqual(sources[47], 15009)


if __name__ == "__main__":
    unittest.main()
