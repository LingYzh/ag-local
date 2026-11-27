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
from v5_server.network.battle_report import BattleReport, BattleReportError, parse_battle_report
from v5_server.network.codec import Codec


_UTC8 = timezone(timedelta(hours=8))
_UINT32_MAX = 0xFFFF_FFFF
_UINT64_MAX = 0xFFFF_FFFF_FFFF_FFFF
_SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
_RESET = int(datetime(2026, 10, 29, 5, tzinfo=_UTC8).timestamp())
_FRIDAY = int(datetime(2026, 10, 30, 5, tzinfo=_UTC8).timestamp())
_SATURDAY = int(datetime(2026, 10, 31, 5, tzinfo=_UTC8).timestamp())
_SUNDAY = int(datetime(2026, 11, 1, 5, tzinfo=_UTC8).timestamp())


def _values(*, today_max: int = 0, sum_score: int = 0,
            reset: int = _RESET, seed_clock: int | None = _RESET - 60,
            claimed: list[int] | None = None, stage_id: int = 3_070_120) -> dict:
    values = {
        35011: {
            "stage_id": stage_id,
            "challenge_rate": 1.0,
            "affix_info": {"affix_id_list": [9201, 9215], "refresh_timestamp": reset},
            "today_max_score": today_max,
            "sum_score": sum_score,
            "refresh_timestamp": reset,
            "got_reward_id_list": [] if claimed is None else list(claimed),
            "provider_extension": {"preserve": [1, "opaque"]},
        },
        15009: {"currency_list": [
            {"id": 2, "num": 10000}, {"id": 47, "num": 100},
        ]},
        17009: {"material_list": [{"id": 40504, "num": 40}]},
    }
    if seed_clock is not None:
        values[10503] = {"timestamp": seed_clock}
    return values


def _report(battle_id: int, wave: int, *, outcome: int = 1,
            elapsed_ms: int = 120_000) -> BattleReport:
    return BattleReport(battle_id, 42, outcome, elapsed_ms, wave)


def _score_transaction(battle_id: int, wave: int, timestamp: int, *, outcome: int = 1,
                       elapsed_ms: int = 120_000,
                       stage_id: int = rules.DEFAULT_SCORE_STAGE_ID) -> dict:
    transaction = seizure.make_score_transaction(
        _report(battle_id, wave, outcome=outcome, elapsed_ms=elapsed_ms), timestamp,
        stage_id=stage_id,
    )
    if transaction is None:
        raise AssertionError("valid server-bound battle report was rejected")
    return transaction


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


def _apply(projector: seizure.Projector, values: dict, transaction: dict,
           balances: dict[int, int] | None = None,
           sources: dict[int, int] | None = None) -> list[dict[str, int]]:
    balances = {} if balances is None else balances
    sources = {} if sources is None else sources
    return projector.apply(transaction, {}, values, balances, sources)


def _varint(value: int) -> bytes:
    output = bytearray()
    while value >= 0x80:
        output.append((value & 0x7F) | 0x80)
        value >>= 7
    output.append(value)
    return bytes(output)


def _field_varint(number: int, value: int) -> bytes:
    return _varint(number << 3) + _varint(value)


def _field_bytes(number: int, value: bytes) -> bytes:
    return _varint((number << 3) | 2) + _varint(len(value)) + value


def _report_body(*, wave_id: bool = True, outcome: int = 1) -> bytes:
    ids = _varint(42) if wave_id else _varint(7)
    nested = (_field_varint(2, 1000) + _field_bytes(14, ids)
              + _field_bytes(15, _varint(4)))
    return (_field_varint(1, 1001) + _field_varint(2, 42)
            + _field_varint(3, outcome) + _field_bytes(4, nested))


class SeizureScorePersistenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def test_internal_score_kind_and_server_bound_request_contract(self):
        self.assertEqual(seizure.TRANSACTION_KINDS,
                         frozenset({"seizure_reward", "seizure_battle_result"}))
        self.assertEqual(set(seizure.RPC_SPECS), {35014})
        self.assertEqual(seizure.allowed_targets(_values()), {
            "seizure_reward": {1}, "seizure_battle_result": {3_070_120},
        })
        self.assertEqual(seizure.allowed_targets(_values(stage_id=3_070_121)), {
            "seizure_reward": {1}, "seizure_battle_result": {3_070_121},
        })
        self.assertEqual(seizure.allowed_targets(_values(stage_id=3_070_127)), {
            "seizure_reward": {1}, "seizure_battle_result": set(),
        })
        self.assertEqual(len(seizure.RULES_SHA256), 64)

        report = _report(_UINT64_MAX, 19, outcome=3)
        transaction = seizure.make_score_transaction(report, _RESET - 30)
        self.assertEqual(transaction, {
            "kind": "seizure_battle_result", "target_id": 3_070_120,
            "items": [], "timestamp": _RESET - 30,
            "request": {"battle_id": _UINT64_MAX, "wave_index": 19,
                        "elapsed_ms": 120_000, "outcome": 3},
        })
        stage15_transaction = seizure.make_score_transaction(
            report, _RESET - 30, stage_id=3_070_115,
        )
        self.assertEqual(stage15_transaction["target_id"], 3_070_115)
        self.assertIsNone(seizure.make_score_transaction(
            report, _RESET - 30, stage_id=3_070_127,
        ))
        self.assertIsNone(seizure.make_score_transaction({"battle_id": 1}, _RESET))
        with self.assertRaisesRegex(ValueError, "score-intent-invalid"):
            seizure.validate_intent({**transaction, "request": {
                **transaction["request"], "wave_index": True,
            }})
        noncurrent_stage = _values(stage_id=3_070_121)
        projector = seizure.Projector(noncurrent_stage)
        before = deepcopy(projector.render_into({}))
        with self.assertRaisesRegex(ValueError, "score-stage-mismatch"):
            _apply(projector, noncurrent_stage, transaction)
        self.assertEqual(projector.render_into({}), before)

    def test_seed_stage_3070115_settles_and_only_matching_current_stage_is_allowed(self):
        values = _values(stage_id=3_070_115)
        transaction = _score_transaction(990, 14, _RESET - 50,
                                         stage_id=3_070_115)
        balances, sources = _inventory(values)
        projector = seizure.Projector(values)
        self.assertEqual(seizure.allowed_targets(values)["seizure_battle_result"],
                         {3_070_115})
        self.assertEqual(_apply(projector, values, transaction, balances, sources), [])
        projected = projector.render_into({})[35011]
        self.assertEqual(projected["stage_id"], 3_070_115)
        self.assertEqual(projected["today_max_score"], 4_200)
        self.assertEqual(projected["sum_score"], 4_200)

        other_current = _values(stage_id=3_070_120)
        projector = seizure.Projector(other_current)
        before = deepcopy(projector.render_into({}))
        with self.assertRaisesRegex(ValueError, "score-stage-mismatch"):
            _apply(projector, other_current, transaction)
        self.assertEqual(projector.render_into({}), before)

    def test_five_observed_wave_scores_match_the_report_contract_and_codec(self):
        values = _values()
        before_values = deepcopy(values)
        balances, sources = _inventory(values)
        before_inventory = (deepcopy(balances), deepcopy(sources))
        projector = seizure.Projector(values)
        observations = ((19, 5700), (18, 5400), (14, 4200), (8, 2400), (17, 5100))

        for index, (wave, expected_score) in enumerate(observations):
            tx = _score_transaction(100 + index, wave, _RESET - 40 + index)
            self.assertEqual(_apply(projector, values, tx, balances, sources), [])
            self.assertEqual(projector._response, {
                "score": expected_score,
                "today_max_score": max(score for _, score in observations[:index + 1]),
                "sum_score": max(score for _, score in observations[:index + 1]),
                "is_valid": True,
            })
            encoded = self.codec.encode("p35_pb.sc_35013", projector._response)
            self.assertEqual(self.codec.decode("p35_pb.sc_35013", encoded),
                             projector._response)

        provider = projector.render_into({})[35011]
        self.assertEqual(provider["today_max_score"], 5700)
        self.assertEqual(provider["sum_score"], 5700)
        self.assertEqual(provider["challenge_rate"], 1.0)
        self.assertEqual(len(projector._settled_battles), 5)
        self.assertEqual(values, before_values)
        self.assertEqual((balances, sources), before_inventory)

    def test_same_day_lower_score_does_not_add_to_weekly_sum(self):
        values = _values(today_max=5000, sum_score=5000)
        projector = seizure.Projector(values)
        transaction = _score_transaction(201, 14, _RESET - 120)

        _apply(projector, values, transaction)

        provider = projector.render_into({})[35011]
        self.assertEqual(projector._response, {
            "score": 4200, "today_max_score": 5000, "sum_score": 5000,
            "is_valid": True,
        })
        self.assertEqual(provider["today_max_score"], 5000)
        self.assertEqual(provider["sum_score"], 5000)

    def test_next_utc8_day_resets_daily_max_but_adds_new_record_to_week(self):
        values = _values(today_max=5700, sum_score=5700,
                         reset=_RESET + rules.WEEK_SECONDS,
                         seed_clock=_FRIDAY - 60)
        projector = seizure.Projector(values)

        projector.advance(_FRIDAY)
        after_advance = projector.render_into({})[35011]
        self.assertEqual(after_advance["today_max_score"], 0)
        self.assertEqual(after_advance["sum_score"], 5700)
        self.assertEqual(after_advance["challenge_rate"], 1.0)

        _apply(projector, values, _score_transaction(202, 8, _FRIDAY + 1))
        provider = projector.render_into({})[35011]
        self.assertEqual(projector._response, {
            "score": 2400, "today_max_score": 2400, "sum_score": 8100,
            "is_valid": True,
        })
        self.assertEqual(provider["today_max_score"], 2400)
        self.assertEqual(provider["sum_score"], 8100)

    def test_thursday_0500_week_reset_clears_claims_scores_and_restarts_week(self):
        values = _values(today_max=12000, sum_score=24000,
                         claimed=[10001], seed_clock=_RESET - 60)
        projector = seizure.Projector(values)

        projector.advance(_RESET)

        provider = projector.render_into({})[35011]
        self.assertEqual(provider["refresh_timestamp"], _RESET + rules.WEEK_SECONDS)
        self.assertEqual(provider["sum_score"], 0)
        self.assertEqual(provider["today_max_score"], 0)
        self.assertEqual(provider["got_reward_id_list"], [])
        self.assertEqual(provider["challenge_rate"], 1.0)
        _apply(projector, values, _score_transaction(203, 8, _RESET + 1))
        self.assertEqual(projector.render_into({})[35011]["sum_score"], 2400)

    def test_weekend_rate_and_score_are_exact_at_utc8_five_oclock(self):
        values = _values(today_max=5700, sum_score=5700,
                         reset=_RESET + rules.WEEK_SECONDS, seed_clock=_FRIDAY)
        projector = seizure.Projector(values)

        projector.advance(_SATURDAY - 1)
        before = projector.render_into({})[35011]
        self.assertEqual(before["challenge_rate"], 1.0)
        self.assertEqual(before["today_max_score"], 5700)

        projector.advance(_SATURDAY)
        saturday = projector.render_into({})[35011]
        self.assertEqual(saturday["challenge_rate"], 1.2)
        self.assertEqual(saturday["today_max_score"], 0)
        self.assertEqual(saturday["sum_score"], 5700)

        projector.advance(_SUNDAY)
        sunday = projector.render_into({})[35011]
        self.assertEqual(sunday["challenge_rate"], 1.2)
        _apply(projector, values, _score_transaction(204, 8, _SUNDAY + 1))
        self.assertEqual(projector._response, {
            "score": 2880, "today_max_score": 2880, "sum_score": 8580,
            "is_valid": True,
        })
        provider = projector.render_into({})[35011]
        self.assertEqual(provider["challenge_rate"], 1.2)
        provider.pop("provider_extension")
        encoded = self.codec.encode("p35_pb.sc_35011", provider)
        decoded = self.codec.decode("p35_pb.sc_35011", encoded)
        # protobuf omits an empty repeated field; it remains present in the
        # in-memory provider projection but is normalized away on the wire.
        expected_wire_shape = dict(provider)
        expected_wire_shape.pop("got_reward_id_list")
        self.assertEqual(decoded, expected_wire_shape)

    def test_missing_seed_clock_fails_closed_for_nonzero_baseline_but_allows_zero(self):
        no_seed_zero = _values(seed_clock=None)
        zero_projector = seizure.Projector(no_seed_zero)
        _apply(zero_projector, no_seed_zero,
               _score_transaction(205, 8, _RESET - 20))
        self.assertEqual(zero_projector._response["score"], 2400)

        no_seed_nonzero = _values(today_max=5000, sum_score=5000, seed_clock=None)
        projector = seizure.Projector(no_seed_nonzero)
        original = deepcopy(projector.render_into({}))
        with self.assertRaisesRegex(ValueError, "score-day-unavailable"):
            _apply(projector, no_seed_nonzero,
                   _score_transaction(206, 19, _RESET - 10))
        self.assertEqual(projector.render_into({}), original)

    def test_zero_missing_statistic_and_invalid_outcome_are_rejected(self):
        self.assertIsNone(seizure.make_score_transaction(_report(1, 0), _RESET - 10))
        with self.assertRaises(BattleReportError):
            parse_battle_report(_report_body(wave_id=False))
        with self.assertRaises(BattleReportError):
            parse_battle_report(_report_body(outcome=4))
        self.assertIsNotNone(seizure.make_score_transaction(
            BattleReport(1, 42, 2, 1000, 0), _RESET - 10))

    def test_duplicate_battle_id_rejects_identical_and_conflicting_replays_atomically(self):
        values = _values()
        projector = seizure.Projector(values)
        transaction = _score_transaction(207, 19, _RESET - 10)
        _apply(projector, values, transaction)
        before = (deepcopy(projector.render_into({})), deepcopy(projector._response),
                  deepcopy(projector._settled_battles))

        with self.assertRaisesRegex(ValueError, "score-battle-duplicate"):
            _apply(projector, values, deepcopy(transaction))
        conflicting = _score_transaction(207, 1, _RESET - 9)
        with self.assertRaisesRegex(ValueError, "score-battle-conflicting"):
            _apply(projector, values, conflicting)
        self.assertEqual((projector.render_into({}), projector._response,
                          projector._settled_battles), before)

    def test_weekly_sum_and_score_overflow_leave_everything_unchanged(self):
        values = _values(sum_score=_UINT32_MAX - 100, today_max=0)
        projector = seizure.Projector(values)
        balances, sources = _inventory(values)
        before = (deepcopy(projector.render_into({})), deepcopy(projector._response),
                  deepcopy(projector._settled_battles), deepcopy(balances), deepcopy(sources))
        with self.assertRaisesRegex(ValueError, "score-weekly-sum-overflow"):
            _apply(projector, values, _score_transaction(208, 1, _RESET - 5),
                   balances, sources)
        self.assertEqual((projector.render_into({}), projector._response,
                          projector._settled_battles, balances, sources), before)
        self.assertIsNone(seizure.make_score_transaction(
            _report(209, _UINT32_MAX // rules.SCORE_PER_WAVE), _SATURDAY + 1,
        ))

    def test_settled_battle_memory_is_bounded(self):
        values = _values()
        projector = seizure.Projector(values)
        projector._settled_battles = {
            battle_id: (1, 1000, 1, _RESET - 100)
            for battle_id in range(1, rules.SCORE_SETTLED_BATTLE_LIMIT + 1)
        }
        before = deepcopy(projector._settled_battles)
        with self.assertRaisesRegex(ValueError, "score-battle-ledger-limit"):
            _apply(projector, values, _score_transaction(9999, 1, _RESET - 10))
        self.assertEqual(projector._settled_battles, before)

    def test_deepcopy_and_cold_ledger_replay_preserve_battle_dedup_and_provider(self):
        values = _values()
        transactions = [
            _score_transaction(210, 19, _RESET - 20),
            _score_transaction(211, 18, _RESET - 19),
        ]
        first = seizure.Projector(values)
        for transaction in transactions:
            _apply(first, values, transaction)
        clone = deepcopy(first)
        self.assertIsNot(clone._settled_battles, first._settled_battles)
        self.assertIsNot(clone._provider, first._provider)
        _apply(clone, values, _score_transaction(212, 14, _RESET - 18))
        self.assertEqual(first.render_into({})[35011]["sum_score"], 5700)

        cold = seizure.Projector(values)
        for transaction in transactions:
            _apply(cold, values, transaction)
        self.assertEqual(cold.render_into({}), first.render_into({}))
        self.assertEqual(cold._response, first._response)
        self.assertEqual(cold._settled_battles, first._settled_battles)

    def test_reward_claim_after_new_score_uses_same_provider_and_keeps_score_state(self):
        values = _values()
        balances, sources = _inventory(values)
        projector = seizure.Projector(values)
        score_tx = _score_transaction(213, 14, _RESET - 20)
        _apply(projector, values, score_tx, balances, sources)
        score_response = deepcopy(projector._response)

        reward_tx = seizure.make_transaction(35014, {"id_list": [10001, 10002]},
                                             _RESET - 19)
        self.assertIsNotNone(reward_tx)
        rewards = _apply(projector, values, reward_tx, balances, sources)

        self.assertEqual(rewards, [{"id": 2, "num": 4000}, {"id": 40504, "num": 8}])
        provider = projector.render_into({})[35011]
        self.assertEqual(provider["today_max_score"], score_response["today_max_score"])
        self.assertEqual(provider["sum_score"], score_response["sum_score"])
        self.assertEqual(provider["got_reward_id_list"], [10001, 10002])
        self.assertEqual(projector._response, {
            "result": 0, "reward_list": [{"id": 2, "num": 4000},
                                         {"id": 40504, "num": 8}],
        })


if __name__ == "__main__":
    unittest.main()
