"""Opt-in APC field10 reports: bounds, absent values and real lease dispatch."""
from types import SimpleNamespace
from unittest import TestCase
from v5_server.business.h08_battle_session import BattleSessions, BattleSessionError
from v5_server.business.h09_warchess_battle import STAGES
from v5_server.network.battle_endpoint import BattleEndpoint
from v5_server.network.battle_report import (
    BattleReportError, ModeReport, PrologueReport, PrologueReportWithResurrection,
    parse_mode_report, parse_prologue_report)
from v5_server.network.battle_wire import AppFrame


def varint(value):
    out = bytearray()
    while value >= 128:
        out.append((value & 127) | 128); value >>= 7
    out.append(value)
    return bytes(out)


def scalar(field, value):
    return varint(field << 3) + varint(value)


def message(field, value):
    return varint((field << 3) | 2) + varint(len(value)) + value


def report(characters=(), *, extra=b''):
    stats = scalar(2, 120000) + message(14, varint(60001)) + message(15, varint(1))
    for row in characters:
        stats += message(10, row)
    return scalar(1, 2**40) + scalar(2, 123) + scalar(3, 1) + message(4, stats+extra)


def character(hero=1084, hp=25, maximum=100):
    return scalar(1, hero) + scalar(2, hp) + scalar(3, maximum)


class ModeBattleReportTests(TestCase):
    def test_prologue_resurrection_field9_is_bounded_unique_and_legacy_shaped(self):
        self.assertIs(type(parse_prologue_report(report())), PrologueReport)
        for value in (0, 1, 7, 0xffffffff):
            with self.subTest(value=value):
                parsed = parse_prologue_report(report(extra=scalar(9, value)), preserve_resurrection=True)
                self.assertIs(type(parsed), PrologueReportWithResurrection)
                self.assertEqual(parsed.resurrect_times, value)
        # Existing prologue stages ignored field 9 as an unknown field. Keep
        # that exact report shape and wire-tolerance unless the stage opts in.
        ignored = parse_prologue_report(report(extra=scalar(9, 1) + message(9, b'legacy')))
        self.assertIs(type(ignored), PrologueReport)
        self.assertFalse(hasattr(ignored, "resurrect_times"))

        malformed = (
            scalar(9, 0) + scalar(9, 1),
            message(9, b'\\x01'),
            scalar(9, 2**32),
            scalar(9, 2**64 - 1),  # uint32's wire encoding for a negative int32
        )
        for extra in malformed:
            with self.subTest(extra=extra), self.assertRaises(BattleReportError):
                parse_prologue_report(report(extra=extra), preserve_resurrection=True)
        for value in (True, -1, 2**32):
            with self.subTest(value=value), self.assertRaises(BattleReportError):
                PrologueReportWithResurrection(1, 123, 1, 120000, (60001,), (1,), 0, value)

    def test_hodur_hit_count_preserves_absent_and_zero_and_rejects_bad_wire(self):
        self.assertIsNone(parse_mode_report(report()).total_hitted_num)
        for value in (0, 20, 0xffffffff):
            self.assertEqual(parse_mode_report(report(extra=scalar(4, value))).total_hitted_num, value)
        for extra in (scalar(4, 0) + scalar(4, 1), message(4, b'x'), scalar(4, 2**32)):
            with self.subTest(extra=extra), self.assertRaises(BattleReportError):
                parse_mode_report(report(extra=extra))
        for value in (True, -1, 2**32):
            with self.subTest(value=value), self.assertRaises(BattleReportError):
                ModeReport(1, 123, 1, 120000, (60001,), (1,), total_hitted_num=value)
        self.assertFalse(hasattr(parse_prologue_report(report(extra=scalar(4, 0))), 'total_hitted_num'))

    def test_apc_signed_overkill_health_is_preserved_for_mode_specific_clamping(self):
        # Frozen APC parses these uint64 wire varints as signed int64 HP.
        for value in (-1, -100, -(2**63)):
            encoded = character(hp=value + 2**64)
            self.assertEqual(parse_mode_report(report([encoded])).characters, ((1084, value, 100),))
        with self.assertRaises(BattleReportError):
            ModeReport(1, 123, 1, 120000, (60001,), (1,), characters=((1084, -(2**63)-1, 100),))
        with self.assertRaises(BattleReportError):
            parse_mode_report(report([character(maximum=2**64-1)]))

    def test_missing_unknown_zero_and_large_health_are_distinct(self):
        self.assertIsNone(parse_mode_report(report()).characters)
        zero = scalar(1, 1084) + scalar(3, 100)
        self.assertEqual(parse_mode_report(report([zero])).characters, ((1084, 0, 100),))
        self.assertEqual(parse_mode_report(report([character(maximum=2**40)])).characters,
                         ((1084, 25, 2**40),))
        # Existing captured modes retain their historical parser behavior.
        self.assertFalse(hasattr(parse_prologue_report(report([zero])), 'characters'))

    def test_empty_slots_preserve_occupied_rows_and_count_toward_wire_limit(self):
        zero = scalar(1, 1084) + scalar(3, 100)
        other = character(hero=1099)
        parsed = parse_mode_report(report([b'', zero, b'', other] + [b''] * 28))
        self.assertEqual(parsed.characters, ((1084, 0, 100), (1099, 25, 100)))
        for rows in ([b''] * 3, [b''] * 32 + [zero], [zero, b'', scalar(1, 1099)],
                     [zero, b'', character()]):
            with self.subTest(rows=rows), self.assertRaises(BattleReportError):
                parse_mode_report(report(rows))

    def test_enemy_count_absent_zero_and_rejection_are_explicit(self):
        self.assertIsNone(parse_mode_report(report()).enemy_dead_num)
        for value in (0, 37, 0xffffffff):
            self.assertEqual(parse_mode_report(report(extra=scalar(11, value))).enemy_dead_num, value)
        for extra in (scalar(11, 0) + scalar(11, 1), message(11, b'x'), scalar(11, 2**32)):
            with self.subTest(extra=extra), self.assertRaises(BattleReportError):
                parse_mode_report(report(extra=extra))
        for value in (True, -1, 2**32):
            with self.subTest(value=value), self.assertRaises(BattleReportError):
                ModeReport(1, 123, 1, 120000, (60001,), (1,), enemy_dead_num=value)
        self.assertFalse(hasattr(parse_prologue_report(report(extra=scalar(11, 37))), 'enemy_dead_num'))

    def test_resurrection_field9_is_bounded_unique_and_opt_in(self):
        self.assertEqual(parse_mode_report(report()).resurrect_times, 0)
        for value in (0, 1, 7, 0xffffffff):
            parsed = parse_mode_report(report(extra=scalar(9, value)))
            self.assertEqual(parsed.resurrect_times, value)
        for extra in (scalar(9, 0) + scalar(9, 1), message(9, b'x'), scalar(9, 2**32)):
            with self.subTest(extra=extra), self.assertRaises(BattleReportError):
                parse_mode_report(report(extra=extra))
        for value in (True, -1, 2**32):
            with self.subTest(value=value), self.assertRaises(BattleReportError):
                ModeReport(1, 123, 1, 120000, (60001,), (1,), resurrect_times=value)
        prologue = parse_prologue_report(report(extra=scalar(9, 1)), preserve_resurrection=True)
        self.assertIs(type(prologue), PrologueReportWithResurrection)
        self.assertEqual(prologue.resurrect_times, 1)

    def test_bad_rows_duplicate_ids_and_wire_errors_are_rejected(self):
        invalid = [b'', scalar(1, 1084), character(hp=101), character(maximum=0),
                   character(maximum=2**63), character()+scalar(1, 1084),
                   character()+message(2, b'bad')]
        for raw in invalid:
            with self.subTest(raw=raw), self.assertRaises(BattleReportError):
                parse_mode_report(report([raw]))
        with self.assertRaises(BattleReportError):
            parse_mode_report(report([character(), character()]))
        with self.assertRaises(BattleReportError):
            parse_mode_report(report([character(hero=i+1) for i in range(33)]))
        with self.assertRaises(BattleReportError):
            parse_mode_report(report(extra=scalar(10, 1)))
        with self.assertRaises(BattleReportError):
            parse_mode_report(report(extra=message(10, b'\x08\x80')))

    def test_udp_application_only_accepts_matching_opted_in_report(self):
        owner = object(); key = ('fixture', 1)
        sessions = BattleSessions(lambda candidate: candidate is owner, id_factory=lambda: 2**40)
        session = sessions.issue(owner, 123, stage_id=min(STAGES), mode='warchess', selection_snapshot={})
        sessions.ready(key, 123, session.battle_id)
        endpoint = BattleEndpoint(sessions)
        reply = endpoint._application(key, SimpleNamespace(ready=True),
                                     AppFrame(1, 132, report([b'', character(), b'']), 1))
        self.assertEqual([frame.opcode for frame in reply], [134, 135])
        self.assertIs(type(session.report), ModeReport)
        self.assertEqual(session.report.characters, ((1084, 25, 100),))
        with self.assertRaises(BattleSessionError):
            endpoint._application(key, SimpleNamespace(ready=True),
                                  AppFrame(1, 132, report([character(hp=26)]), 2))

    def test_udp_prologue_preserves_resurrection_only_for_opted_in_chapter_battles(self):
        owner = object()
        for stage_id, expected_type in (
                (1030001, PrologueReport), (1030401, PrologueReportWithResurrection),
                (1030402, PrologueReportWithResurrection),
                (1030501, PrologueReportWithResurrection),
                (1030504, PrologueReportWithResurrection),
                (1030507, PrologueReportWithResurrection)):
            sessions = BattleSessions(lambda candidate: candidate is owner,
                                      id_factory=lambda: 2**40)
            session = sessions.issue(owner, 123, stage_id=stage_id, mode="prologue")
            key = ("fixture", stage_id)
            sessions.ready(key, 123, session.battle_id)
            endpoint = BattleEndpoint(sessions)
            raw = report(extra=scalar(9, 1) + message(9, b'old-unknown'))
            opted_in = expected_type is PrologueReportWithResurrection
            if opted_in:
                # The synthetic mismatch above is rejected only on opt-in stages.
                with self.assertRaises(BattleReportError):
                    endpoint._application(key, SimpleNamespace(ready=True), AppFrame(1, 132, raw, 1))
                raw = report(extra=scalar(9, 1))
            endpoint._application(key, SimpleNamespace(ready=True), AppFrame(1, 132, raw, 1))
            self.assertIs(type(session.report), expected_type)
            if opted_in:
                self.assertEqual(session.report.resurrect_times, 1)
            else:
                self.assertFalse(hasattr(session.report, "resurrect_times"))

    def test_udp_chapter_five_missing_field9_defaults_zero_only_for_complete_battles(self):
        owner = object()
        stages = (1030501, 1030503, 1030504, 1030505, 1030506, 1030507)
        for stage_id in stages:
            for extra in (b"", scalar(9, 0)):
                with self.subTest(stage_id=stage_id, explicit=bool(extra)):
                    sessions = BattleSessions(lambda candidate: candidate is owner,
                                              id_factory=lambda: 2**40)
                    session = sessions.issue(owner, 123, stage_id=stage_id, mode="prologue")
                    key = ("fixture", stage_id, bool(extra))
                    sessions.ready(key, 123, session.battle_id)
                    endpoint = BattleEndpoint(sessions)
                    endpoint._application(key, SimpleNamespace(ready=True),
                                          AppFrame(1, 132, report(extra=extra), 1))
                    self.assertIs(type(session.report), PrologueReportWithResurrection)
                    self.assertEqual(session.report.resurrect_times, 0)

        # Chapter Four keeps its prior unknown-on-absence contract.
        sessions = BattleSessions(lambda candidate: candidate is owner,
                                  id_factory=lambda: 2**40)
        session = sessions.issue(owner, 123, stage_id=1030401, mode="prologue")
        key = ("fixture", 1030401)
        sessions.ready(key, 123, session.battle_id)
        BattleEndpoint(sessions)._application(
            key, SimpleNamespace(ready=True), AppFrame(1, 132, report(), 1),
        )
        self.assertIs(type(session.report), PrologueReport)
        self.assertFalse(hasattr(session.report, "resurrect_times"))

        for extra in (
            scalar(9, 0) + scalar(9, 1),
            message(9, b"bad"),
            scalar(9, 2**32),
            scalar(9, 2**64 - 1),  # uint32's wire encoding for a negative int32
        ):
            sessions = BattleSessions(lambda candidate: candidate is owner,
                                      id_factory=lambda: 2**40)
            session = sessions.issue(owner, 123, stage_id=1030501, mode="prologue")
            key = ("fixture", 1030501, len(extra))
            sessions.ready(key, 123, session.battle_id)
            with self.subTest(malformed=extra), self.assertRaises(BattleReportError):
                BattleEndpoint(sessions)._application(
                    key, SimpleNamespace(ready=True), AppFrame(1, 132, report(extra=extra), 1),
                )
