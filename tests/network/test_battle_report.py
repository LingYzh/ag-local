from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.network.battle_report import (
    BattleReport,
    BattleReportError,
    MAX_BATTLE_REPORT_BYTES,
    PrologueReport,
    PrologueReportWithResurrection,
    calculate_seizure_score,
    parse_battle_report,
    parse_prologue_report,
)


UINT32_MAX = 0xFFFF_FFFF


def _varint(value: int) -> bytes:
    output = bytearray()
    while value >= 0x80:
        output.append((value & 0x7F) | 0x80)
        value >>= 7
    output.append(value)
    return bytes(output)


def _key(number: int, wire_type: int) -> bytes:
    return _varint((number << 3) | wire_type)


def _field_varint(number: int, value: int) -> bytes:
    return _key(number, 0) + _varint(value)


def _field_bytes(number: int, value: bytes) -> bytes:
    return _key(number, 2) + _varint(len(value)) + value


def _packed(values: tuple[int, ...]) -> bytes:
    payload = b"".join(_varint(value) for value in values)
    return _field_bytes(14, payload)


def _nested(*, elapsed_ms: int = 120_000,
            stat_ids: tuple[int, ...] = (7, 42, 59),
            stat_values: tuple[int, ...] = (4, 19, 8),
            extra: bytes = b"") -> bytes:
    return (
        _field_varint(2, elapsed_ms)
        + _field_bytes(14, b"".join(_varint(value) for value in stat_ids))
        + _field_bytes(15, b"".join(_varint(value) for value in stat_values))
        + extra
    )


def _body(*, battle_id: int = 11, player_id: int = 22, outcome: int = 1,
          nested: bytes | None = None, extra: bytes = b"") -> bytes:
    if nested is None:
        nested = _nested()
    return (
        _field_varint(1, battle_id)
        + _field_varint(2, player_id)
        + _field_varint(3, outcome)
        + _field_bytes(4, nested)
        + extra
    )


class BattleReportTests(unittest.TestCase):
    def test_mainline_hit_counts_select_only_the_native_stage_condition(self):
        from v5_server.business.h08_story_replay import HIT_COUNT_STAGES, battle_stars
        self.assertEqual(HIT_COUNT_STAGES, {1011210, 1011305})
        for ident, limit in ((1011210, 20), (1011305, 30)):
            for hit_count in (0, limit, limit + 1):
                data = _body(nested=_nested(extra=_field_varint(4, hit_count)))
                self.assertIsNone(parse_prologue_report(data).hit_count)
                report = parse_prologue_report(data, preserve_hits=True)
                self.assertEqual(report.hit_count, hit_count)
                stars = battle_stars(1, 1000, 0, stage_id=ident, resurrect_times=0, hit_count=report.hit_count)
                self.assertEqual(stars[2]["is_achieve"], int(hit_count <= limit))
        for field in (_field_bytes(4, b"x"), _field_varint(4, 1)*2, _field_varint(4, 2**32)):
            with self.assertRaises(BattleReportError):
                parse_prologue_report(_body(nested=_nested(extra=field)), preserve_hits=True)

    def test_mainline_fall_scalar_and_historical_missing_counter(self):
        from v5_server.business.h08_story_replay import battle_stars
        for field, expected in ((b"", 0), (_field_varint(6, 8), 8), (_field_varint(6, 9), 9)):
            message = _body(nested=_nested(extra=field))
            report = parse_prologue_report(message, preserve_falls=True)
            self.assertEqual(report.fall_down_num, expected)
            self.assertIsNone(parse_prologue_report(message).fall_down_num)
            stars = battle_stars(1, 2000, 0, stage_id=1011118, resurrect_times=0, fall_down_num=expected)
            self.assertEqual(stars[2]["is_achieve"], int(expected <= 8))
        self.assertEqual(battle_stars(1, 2000, 0, stage_id=1011118, resurrect_times=0)[2]["is_achieve"], 0)
        for malformed in (_field_bytes(6, b"x"), _field_varint(6, 1) * 2, _field_varint(6, 2**32)):
            with self.assertRaises(BattleReportError):
                parse_prologue_report(_body(nested=_nested(extra=malformed)), preserve_falls=True)

    def test_parses_only_minimal_immutable_result_and_skips_unknown_fields(self):
        unknown_group = (
            _key(30, 3)
            + _field_varint(1, 999)
            + _field_bytes(2, b"opaque")
            + _key(30, 4)
        )
        body = _body(
            nested=_nested(extra=_field_varint(10, 123) + _field_varint(10, 456)),
            extra=(
                _field_varint(10, 1)
                + _field_bytes(10, b"repeated opaque hero field")
                + _key(20, 1) + b"12345678"
                + _key(21, 5) + b"1234"
                + unknown_group
            ),
        )
        report = parse_battle_report(body)

        self.assertEqual(report, BattleReport(11, 22, 1, 120_000, 19))
        self.assertEqual(
            {field.name for field in BattleReport.__dataclass_fields__.values()},
            {"battle_id", "player_id", "outcome", "elapsed_ms", "seizure_wave_index"},
        )
        with self.assertRaises(FrozenInstanceError):
            report.seizure_wave_index = 20

    def test_accepts_both_observed_outcomes_and_uint64_identifiers(self):
        report = parse_battle_report(_body(
            battle_id=0xFFFF_FFFF_FFFF_FFFF,
            player_id=0x8000_0000_0000_0000,
            outcome=3,
            nested=_nested(elapsed_ms=UINT32_MAX,
                           stat_ids=(42,), stat_values=(UINT32_MAX,)),
        ))
        self.assertEqual(report.battle_id, 0xFFFF_FFFF_FFFF_FFFF)
        self.assertEqual(report.player_id, 0x8000_0000_0000_0000)
        self.assertEqual(report.outcome, 3)
        self.assertEqual(report.elapsed_ms, UINT32_MAX)
        self.assertEqual(report.seizure_wave_index, UINT32_MAX)

    def test_seizure_defeat_and_quit_can_precede_first_wave(self):
        for outcome in (2, 3):
            for nested in (_field_varint(2, 12_000),
                           _nested(elapsed_ms=12_000, stat_ids=(7,), stat_values=(1,)),
                           _nested(elapsed_ms=12_000, stat_ids=(42,), stat_values=(0,))):
                with self.subTest(outcome=outcome, nested=nested):
                    report = parse_battle_report(_body(outcome=outcome, nested=nested))
                    self.assertEqual(report, BattleReport(11, 22, outcome, 12_000, 0))
            with self.assertRaises(BattleReportError):
                parse_battle_report(_body(outcome=outcome, nested=(
                    _field_varint(2, 12_000) + _field_bytes(15, b"\x01"))))
        with self.assertRaises(BattleReportError):
            parse_prologue_report(_body(outcome=2))

    def test_prologue_parser_retains_bounded_stats_without_requiring_stat_42(self):
        nested = _nested(
            elapsed_ms=37_500,
            stat_ids=(27, 31, 65_000),
            stat_values=(2, 7, UINT32_MAX),
        )
        report = parse_prologue_report(_body(outcome=3, nested=nested))

        self.assertEqual(report, PrologueReport(
            11, 22, 3, 37_500, (27, 31, 65_000), (2, 7, UINT32_MAX),
        ))
        with self.assertRaises(FrozenInstanceError):
            report.stat_values = (1, 2, 3)
        with self.assertRaises(BattleReportError):
            parse_battle_report(_body(outcome=1, nested=nested))
        with self.assertRaises(BattleReportError):
            calculate_seizure_score(
                report, stage_id=3_070_120,
                rate_numerator=1, rate_denominator=1,
            )

    def test_prologue_dead_count_defaults_to_zero_or_reads_explicit_uint32(self):
        absent = parse_prologue_report(_body(nested=_nested(
            stat_ids=(27, 31), stat_values=(2, 7),
        )))
        explicit = parse_prologue_report(_body(nested=_nested(
            stat_ids=(27, 31), stat_values=(2, 7),
            extra=_field_varint(3, 2),
        )))

        self.assertEqual(absent.dead_count, 0)
        self.assertEqual(explicit.dead_count, 2)
        # The seizure parser keeps its original stat-42-only projection.
        seizure = parse_battle_report(_body(nested=_nested(
            stat_ids=(42,), stat_values=(8,), extra=_field_varint(3, 2),
        )))
        self.assertEqual(seizure.seizure_wave_index, 8)

    def test_prologue_dead_count_rejects_duplicate_wrong_wire_and_overflow(self):
        malformed_nested = (
            _nested(extra=_field_varint(3, 1) + _field_varint(3, 2)),
            _nested(extra=_field_bytes(3, b"\x01")),
            _nested(extra=_field_varint(3, UINT32_MAX + 1)),
        )
        for nested in malformed_nested:
            with self.subTest(nested_length=len(nested)):
                with self.assertRaises(BattleReportError):
                    parse_prologue_report(_body(nested=nested))

    def test_resurrection_field_9_is_opt_in_and_absence_stays_unknown(self):
        explicit_zero = parse_prologue_report(
            _body(nested=_nested(extra=_field_varint(9, 0))),
            preserve_resurrection=True,
        )
        explicit_two = parse_prologue_report(
            _body(nested=_nested(extra=_field_varint(9, 2))),
            preserve_resurrection=True,
        )
        absent = parse_prologue_report(_body(), preserve_resurrection=True)
        ignored = parse_prologue_report(_body(nested=_nested(extra=_field_varint(9, 2))))

        self.assertIs(type(explicit_zero), PrologueReportWithResurrection)
        self.assertEqual(explicit_zero.resurrect_times, 0)
        self.assertEqual(explicit_two.resurrect_times, 2)
        self.assertIs(type(absent), PrologueReport)
        self.assertFalse(hasattr(absent, "resurrect_times"))
        self.assertIs(type(ignored), PrologueReport)
        self.assertFalse(hasattr(ignored, "resurrect_times"))

        for malformed in (
            _nested(extra=_field_varint(9, 1) + _field_varint(9, 2)),
            _nested(extra=_field_bytes(9, b"\x01")),
            _nested(extra=_field_varint(9, UINT32_MAX + 1)),
        ):
            with self.subTest(nested=malformed):
                with self.assertRaises(BattleReportError):
                    parse_prologue_report(_body(nested=malformed),
                                          preserve_resurrection=True)

    def test_prologue_parser_shares_report_bounds_and_stat_validation(self):
        malformed = (
            _body(nested=_nested(stat_ids=(7, 7), stat_values=(1, 2))),
            _body(nested=_nested(stat_ids=(7, 31), stat_values=(1,))),
            _body(nested=(
                _field_varint(2, 10)
                + _field_bytes(14, b"\x07")
                + _field_bytes(15, b"\x80")
            )),
            _body(nested=(
                _field_varint(2, 10)
                + _field_bytes(14, b"\x07")
                + _field_bytes(15, b"\x01")
                + _field_bytes(15, b"\x02")
            )),
            _body() + _field_varint(1, 12),
        )
        for payload in malformed:
            with self.subTest(payload_length=len(payload)):
                with self.assertRaises(BattleReportError):
                    parse_prologue_report(payload)

        with self.assertRaises(BattleReportError):
            parse_prologue_report(b"\x00" * (MAX_BATTLE_REPORT_BYTES + 1))

    def test_prologue_report_constructor_rejects_mutable_invalid_or_oversized_stats(self):
        invalid = (
            (11, 22, 1, 10, [7], (1,)),
            (11, 22, 1, 10, (7,), [1]),
            (11, 22, 1, 10, (7, 7), (1, 2)),
            (11, 22, 1, 10, (7,), (True,)),
            (11, 22, 1, 10, (1 << 32,), (1,)),
            (11, 22, 1, 10, (7,) * 257, (1,) * 257),
            (11, 22, 1, 10, (7,), (1,), True),
            (11, 22, 1, 10, (7,), (1,), 1 << 32),
        )
        for values in invalid:
            with self.subTest(values=values[:4]):
                with self.assertRaises(BattleReportError):
                    PrologueReport(*values)

    def test_score_uses_wave_index_and_only_explicit_supported_rates(self):
        report = parse_battle_report(_body(nested=_nested(
            stat_ids=(42,), stat_values=(19,),
        )))
        self.assertEqual(calculate_seizure_score(
            report, stage_id=3_070_120, rate_numerator=1, rate_denominator=1,
        ), 5700)
        self.assertEqual(calculate_seizure_score(
            report, stage_id=3_070_120, rate_numerator=6, rate_denominator=5,
        ), 6840)

    def test_score_rejects_wrong_scope_types_rates_and_overflow(self):
        report = parse_battle_report(_body(nested=_nested(
            stat_ids=(42,), stat_values=(19,),
        )))
        invalid_calls = (
            {"stage_id": 3_070_121, "rate_numerator": 1, "rate_denominator": 1},
            {"stage_id": True, "rate_numerator": 1, "rate_denominator": 1},
            {"stage_id": 3_070_120, "rate_numerator": True, "rate_denominator": 1},
            {"stage_id": 3_070_120, "rate_numerator": 1, "rate_denominator": False},
            {"stage_id": 3_070_120, "rate_numerator": 0, "rate_denominator": 1},
            {"stage_id": 3_070_120, "rate_numerator": -1, "rate_denominator": 1},
            {"stage_id": 3_070_120, "rate_numerator": 2, "rate_denominator": 1},
        )
        for kwargs in invalid_calls:
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(BattleReportError):
                    calculate_seizure_score(report, **kwargs)

        too_large = parse_battle_report(_body(nested=_nested(
            stat_ids=(42,), stat_values=(UINT32_MAX,),
        )))
        with self.assertRaises(BattleReportError):
            calculate_seizure_score(
                too_large, stage_id=3_070_120,
                rate_numerator=1, rate_denominator=1,
            )

    def test_rejects_duplicate_top_level_known_fields(self):
        base = _body()
        duplicate_fields = (
            (1, _field_varint(1, 12)),
            (2, _field_varint(2, 23)),
            (3, _field_varint(3, 3)),
            (4, _field_bytes(4, _nested())),
        )
        for number, duplicate in duplicate_fields:
            with self.subTest(field=number):
                with self.assertRaises(BattleReportError):
                    parse_battle_report(base + duplicate)

    def test_rejects_duplicate_nested_known_fields_and_wrong_wire_types(self):
        valid = _nested()
        duplicate_payloads = (
            valid + _field_varint(2, 1),
            valid + _field_bytes(14, _varint(42)),
            valid + _field_bytes(15, _varint(1)),
        )
        for payload in duplicate_payloads:
            with self.subTest(payload=payload[-4:]):
                with self.assertRaises(BattleReportError):
                    parse_battle_report(_body(nested=payload))

        wrong_wire = (
            _field_bytes(1, b"x") + _field_varint(2, 22)
            + _field_varint(3, 1) + _field_bytes(4, valid),
            _field_varint(1, 11) + _field_varint(2, 22)
            + _field_bytes(3, b"x") + _field_bytes(4, valid),
            _field_varint(1, 11) + _field_varint(2, 22)
            + _field_varint(3, 1) + _field_varint(4, 0),
        )
        for payload in wrong_wire:
            with self.subTest(payload=payload[:4]):
                with self.assertRaises(BattleReportError):
                    parse_battle_report(payload)

        for payload in (
            _field_bytes(2, b"x") + _field_bytes(14, b"\x2a") + _field_bytes(15, b"\x01"),
            _field_varint(2, 1) + _field_varint(14, 42) + _field_bytes(15, b"\x01"),
            _field_varint(2, 1) + _field_bytes(14, b"\x2a") + _field_varint(15, 1),
        ):
            with self.subTest(nested_wrong_wire=payload):
                with self.assertRaises(BattleReportError):
                    parse_battle_report(_body(nested=payload))

    def test_rejects_absent_mismatched_empty_duplicate_or_oversized_stat_arrays(self):
        base_ids = (7, 42)
        cases = (
            _field_varint(2, 1) + _field_bytes(15, b"\x01"),
            _field_varint(2, 1) + _field_bytes(14, b"\x2a"),
            _field_varint(2, 1) + _field_bytes(14, b"") + _field_bytes(15, b"\x01"),
            _field_varint(2, 1) + _field_bytes(14, b"\x2a") + _field_bytes(15, b""),
            _nested(stat_ids=base_ids, stat_values=(1,)),
            _nested(stat_ids=(42, 42), stat_values=(1, 2)),
            _nested(stat_ids=(7,), stat_values=(1,)),
            _nested(stat_ids=(42,) * 257, stat_values=(1,) * 257),
        )
        for payload in cases:
            with self.subTest(payload_length=len(payload)):
                with self.assertRaises(BattleReportError):
                    parse_battle_report(_body(nested=payload))

    def test_rejects_noncanonical_and_overflowing_packed_uint32_values(self):
        for packed in (
            b"\xac\x00",  # noncanonical encoding of 44
            b"\xff\xff\xff\xff\x10",  # uint32 overflow
            b"\x80",  # truncated packed varint
            b"\x80\x00",  # noncanonical zero
        ):
            payload = (
                _field_varint(2, 1)
                + _field_bytes(14, packed)
                + _field_bytes(15, b"\x01")
            )
            with self.subTest(packed=packed):
                with self.assertRaises(BattleReportError):
                    parse_battle_report(_body(nested=payload))

    def test_rejects_malformed_outer_wire_lengths_tags_outcomes_and_limits(self):
        malformed = (
            _body(outcome=4),
            _body() + b"\x22\x05x",  # truncated opaque length-delimited value
            _body() + b"\x00",  # field number zero
            _body() + b"\x06",  # invalid wire type
            _body() + b"\x80\x00",  # noncanonical tag
            _body() + b"\x08\x80",  # truncated unknown varint
            _body() + _key(20, 1) + b"1234",  # truncated fixed64
            _body() + _key(20, 5) + b"123",  # truncated fixed32
            _body() + _key(20, 4),  # unmatched end-group
            _body() + _key(30, 3) + _field_varint(1, 1),  # unterminated group
            b"\x0a\x0b" + b"\xff" * 11,
        )
        for payload in malformed:
            with self.subTest(payload=payload[-6:]):
                with self.assertRaises(BattleReportError):
                    parse_battle_report(payload)
        with self.assertRaises(BattleReportError):
            parse_battle_report(b"\x00" * (MAX_BATTLE_REPORT_BYTES + 1))
        with self.assertRaises(BattleReportError):
            parse_battle_report(bytearray(_body()))

    def test_rejects_noncanonical_and_overflowing_top_level_uint64_values(self):
        for value in (b"\x80\x00", b"\xff" * 9 + b"\x02"):
            body = (
                _key(1, 0) + value
                + _field_varint(2, 22) + _field_varint(3, 1)
                + _field_bytes(4, _nested())
            )
            with self.subTest(value=value):
                with self.assertRaises(BattleReportError):
                    parse_battle_report(body)

    def test_report_constructor_rejects_bool_negative_and_overflow(self):
        invalid = (
            (True, 22, 1, 1, 1),
            (-1, 22, 1, 1, 1),
            (1 << 64, 22, 1, 1, 1),
            (11, False, 1, 1, 1),
            (11, 22, True, 1, 1),
            (11, 22, 1, -1, 1),
            (11, 22, 1, 1, 1 << 32),
        )
        for values in invalid:
            with self.subTest(values=values):
                with self.assertRaises(BattleReportError):
                    BattleReport(*values)


if __name__ == "__main__":
    unittest.main()
