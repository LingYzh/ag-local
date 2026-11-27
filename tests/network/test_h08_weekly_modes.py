from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = ROOT / "tests" / "network"
for _path in (ROOT, NETWORK_TESTS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import test_h08_seizure_battle as seizure
from test_h07_role_collection_rpc import _FakeBaseConnection
from v5_server.business import h07_gear_rpc
from v5_server.business import h08_seizure_battle as battle_rpc
from v5_server.business import h08_weekly_mode_rules as rules
from v5_server.business import h08_weekly_modes as modes
from v5_server.business.h07_account_snapshot import OwnAccountConnection
from v5_server.business.h07_settings_store import SettingsStoreError
from v5_server.business.h08_battle_session import BattleSessionError
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.battle_endpoint import BattleEndpoint
from v5_server.network.battle_report import BattleReportError, PrologueReport
from v5_server.network.battle_wire import AppFrame
from v5_server.network.codec import Codec, CodecError
from v5_server.network.framing import ClientFrame


_SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
_PLAYER_ID = seizure._PLAYER_ID
_HERO_ID = seizure._HERO_ID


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


def _udp_report_body(battle_id: int, player_id: int, *, outcome: int,
                     elapsed_ms: int, stat_count: int) -> bytes:
    # Captured mode reports have packed statistics but no seizure stat 42.
    stat_ids = tuple(range(1, stat_count + 1))
    stat_values = tuple((index * 3) % 17 for index in range(stat_count))
    packed_ids = b"".join(_varint(value) for value in stat_ids)
    packed_values = b"".join(_varint(value) for value in stat_values)
    nested = (_field_varint(2, elapsed_ms) + _field_bytes(14, packed_ids)
              + _field_bytes(15, packed_values))
    return (_field_varint(1, battle_id) + _field_varint(2, player_id)
            + _field_varint(3, outcome) + _field_bytes(4, nested))


class WeeklyModeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def test_tier_ack_requires_an_already_delivered_matching_empty_queue(self):
        from v5_server.business.h08_weekly_modes import _tier_ack_updates_menu
        conn = SimpleNamespace(_plan=SimpleNamespace(_codec=self.codec))
        prior = {'difficulty_id_can_choose':list(range(1,31)), 'now_difficulty':1,
                 'is_new_difficulty':False, 'receive_reward':[], 'clear_list':[], 'challenge_info':[]}
        current = dict(prior, now_difficulty=2)
        self.assertFalse(_tier_ack_updates_menu(conn, prior, current))
        conn._sent_black_zone_menu = self.codec.encode('p44_pb.sc_44023', prior)
        self.assertTrue(_tier_ack_updates_menu(conn, prior, current))
        self.assertFalse(_tier_ack_updates_menu(conn, prior, dict(current, receive_reward=[1])))
        self.assertFalse(_tier_ack_updates_menu(conn, dict(prior, challenge_info=[
            {'team_id':1,'clear_state':1,'use_time':20}]), current))
        conn._sent_black_zone_menu = self.codec.encode('p44_pb.sc_44023', dict(prior, clear_list=[1]))
        self.assertFalse(_tier_ack_updates_menu(conn, prior, current))

    def _harness(self, directory: tempfile.TemporaryDirectory | None = None, *,
                 path: Path | None = None, difficulty: int = 1,
                 sparse_black_zone: bool = False,
                 available_tiers: list[int] | None = None, unread_normal=False):
        if directory is None:
            directory = tempfile.TemporaryDirectory()
            self.addCleanup(directory.cleanup)
        if path is None:
            path = Path(directory.name) / "weekly-settings.json"

        allowed_tiers = [1, 2, 29, 30] if available_tiers is None else list(available_tiers)
        providers = {
            44019: {
                "difficulty": 1001,
                "open_difficulty_list": [1001, 1002, 1003],
                "is_new_difficulty": unread_normal,
            },
            44023: {
                "now_difficulty": difficulty,
                "difficulty_id_can_choose": allowed_tiers,
                "receive_reward": [7],
                "clear_list": [2],
                "is_new_difficulty": False,
                "challenge_info": [
                    {"team_id": 1, "clear_state": 0, "use_time": 88,
                     "local_note": "preserve-team-one"},
                    {"team_id": 2, "clear_state": 1, "use_time": 27,
                     "local_note": "preserve-team-two"},
                ],
                "can_choose": 1,
            },
            44021: {"stage_list": [
                {"difficulty_id": tier, "stage_id": list(rule["stage_groups"][0])}
                for tier, rule in rules.BLACK_ZONE_RULES.items()
            ]},
            45201: {
                "mode": 0, "next_refresh_time": 0,
                "difficulty_list": list(rules.DIFFICULTY_LIST),
            },
        }
        if sparse_black_zone:
            providers[44023] = {
                "now_difficulty": difficulty,
                "difficulty_id_can_choose": allowed_tiers,
                "is_new_difficulty": False,
            }

        original_reward_values = seizure._reward_values

        def reward_values_with_weekly_providers(*args, **kwargs):
            values = original_reward_values(*args, **kwargs)
            values.update(deepcopy(providers))
            return values

        self.assertIn(rules, h07_gear_rpc.modules())
        with patch.object(seizure, "_reward_values",
                          side_effect=reward_values_with_weekly_providers):
            harness = seizure._BattleHarness(
                path, self.codec, stage_id=rules.FINAL_MYTHIC_STAGE_ID,
            )
        self.addCleanup(harness.plan._settings_store.close)
        return harness

    def _frame(self, harness, command: int, message: str, values: dict) -> ClientFrame:
        return ClientFrame(
            command,
            harness.connection._last_request_index + 1,
            harness.connection._highest_server_index,
            self.codec.encode(message, values),
            8,
        )

    def _rpc(self, harness, command: int, values: dict):
        frame = self._frame(harness, command, f"p{command // 1000}_pb.cs_{command}", values)
        return modes.handle_weekly_mode_rpc(harness.connection, frame)

    def _gear_rpc(self, harness, command: int, values: dict):
        frame = self._frame(harness, command, f"p{command // 1000}_pb.cs_{command}", values)
        return harness.connection._handle_extension_rpc(frame)

    def _decode(self, frames, command: int) -> dict:
        frame = next(row for row in frames if row.command == command)
        return self.codec.decode(f"p{command // 1000}_pb.sc_{command}", frame.body)

    def _dream_select(self, harness, boss_id=80012, affixes=(9943, 9933), difficulty=1):
        menu = self._rpc(harness, 45202, {"select": 102})
        self.assertEqual([frame.command for frame in menu], [45201, 45101, 45203])
        self.assertEqual(self._decode(menu, 45201), {
            "mode": 2, "next_refresh_time": harness.plan._now() + rules.LOCAL_MENU_WINDOW_SECONDS,
            "difficulty_list": list(rules.DIFFICULTY_LIST),
        })
        provider = self._decode(menu, 45101)
        self.assertEqual(provider["advance_id"], 102)
        self.assertEqual([row["id"] for row in provider["boss_list"]], list(rules.BOSS_IDS))
        self.assertEqual([row["max_point"] for row in provider["boss_list"]], [0, 0, 0, 0])
        selection = self._rpc(harness, 45104, {
            "id": boss_id, "affix_index_list": list(affixes),
            "time_index_list": [], "diffculty_index": difficulty,
        })
        self.assertEqual([frame.command for frame in selection], [45105])
        self.assertEqual(self._decode(selection, 45105), {"result": 0})
        return menu, selection

    def _enter(self, harness, mode: str, boss_id: int = 80012, *,
               black_dest: int = 0, black_index: int = 0, activity_id: int = 0):
        common = seizure._common_info()
        common.update({
            "type": 35 if mode == "black_zone" else 100,
            "dest": black_dest if mode == "black_zone" else rules.BOSS_RULES[boss_id]["stage_id"],
            "activity_id": activity_id,
            "battle_times": 1,
            "index": black_index if mode == "black_zone" else boss_id,
            "battle_vs": 305,
            "opts": [],
        })
        request = {"common_info": common, "is_restarted_battle": 0}
        frame = self._frame(harness, 54030, "p54_pb.cs_54030", request)
        frames = battle_rpc.handle_battle_rpc(harness.connection, frame)
        return frames

    def _udp(self, harness, *, outcome: int, elapsed_ms: int, stat_count: int):
        session = harness.plan._battle_sessions.current()
        endpoint = BattleEndpoint(harness.plan._battle_sessions)
        peer_key = (("127.0.0.1", 32101), 0x223344)
        peer = SimpleNamespace(ready=False)
        ready = endpoint._application(peer_key, peer, AppFrame(
            1, 130,
            _field_varint(1, _PLAYER_ID) + _field_varint(2, session.battle_id),
            74,
        ))
        self.assertEqual(ready, (AppFrame(0, 125),))
        result = endpoint._application(peer_key, peer, AppFrame(
            1, 132,
            _udp_report_body(session.battle_id, _PLAYER_ID, outcome=outcome,
                             elapsed_ms=elapsed_ms, stat_count=stat_count),
            75,
        ))
        self.assertEqual(result, (
            AppFrame(2, 134, b"", 75),
            AppFrame(0, 135, bytes((8, outcome))),
        ))
        self.assertIs(type(session.report), PrologueReport)
        self.assertNotIn(42, session.report.stat_ids)
        return session, result

    def _settle(self, harness, session):
        frame = self._frame(harness, 54032, "p54_pb.cs_54032", {"battle_id": session.battle_id})
        return battle_rpc.handle_battle_rpc(harness.connection, frame)

    def test_advance_101_real_battle_entry_and_settlement(self):
        h = self._harness()
        menu = self._rpc(h, 45202, {'select':101})
        provider = self._decode(menu, 45101)
        boss = provider['boss_list'][0]['id']
        stage = rules.ALL_BOSS_RULES[boss]['stage_id']
        common = seizure._common_info()
        common.update({'type':100, 'dest':stage, 'activity_id':0, 'battle_times':1,
                       'index':boss, 'battle_vs':305, 'opts':[]})
        frame = self._frame(h, 54030, 'p54_pb.cs_54030',
                            {'common_info':common, 'is_restarted_battle':0})
        self.assertEqual([f.command for f in battle_rpc.handle_battle_rpc(h.connection, frame)],
                         [54031,54003,54007])
        session, _ = self._udp(h, outcome=1, elapsed_ms=43000, stat_count=1)
        result = self._settle(h, session)
        self.assertEqual(self._decode(result, 54033)['result'], 0)
        provider = self._decode(result, 45101)
        self.assertEqual(next(row for row in provider['boss_list'] if row['id']==boss)['max_point'],7000)

    def test_config_projection_covers_four_bosses_seven_difficulties_and_affix_bounds(self):
        self.assertEqual(len(rules.BOSS_RULES), 4)
        self.assertEqual(len(rules.DIFFICULTY_POINTS), 7)
        projector = rules.Projector({
            45101: {"advance_id": 102, "boss_list": [
                {**rules.initial_boss_row(boss), "max_point": 9876} for boss in rules.BOSS_IDS
            ], "receive_point_list": [220613]},
        })
        self.assertIsNone(projector._provider)
        own = {}
        values = {45201: {"mode": 0, "next_refresh_time": 0,
                          "difficulty_list": list(rules.DIFFICULTY_LIST)}}
        balances, sources = {}, {}
        select = rules.make_mode_select_transaction(102, 1)
        projector.apply(select, own, values, balances, sources)
        self.assertEqual(projector._provider["receive_point_list"], [])
        self.assertEqual([row["max_point"] for row in projector._provider["boss_list"]], [0] * 4)
        for boss_id, boss_rule in rules.BOSS_RULES.items():
            for difficulty in range(1, 8):
                affix = boss_rule["affix_pool"][:1]
                txn = rules.make_boss_select_transaction(boss_id, affix, [], difficulty, difficulty + 1)
                projector.apply(txn, own, values, balances, sources)
                expected = rules.DIFFICULTY_POINTS[difficulty - 1] + rules.AFFIX_POINTS[affix[0]]
                self.assertEqual(rules.score_for_selection(boss_id, difficulty, affix), expected)
        for invalid in (
            (80012, [9943, 9933, 9934], [], 1),
            (80012, [9943, 9943], [], 1),
            (80012, [99410], [], 1),
            (80012, [9943], [1], 1),
            (80012, [9943], [], 8),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(rules.WeeklyModeError):
                rules.score_for_selection(invalid[0], invalid[3], invalid[1], invalid[2])

    def test_black_zone_intent_updates_only_owned_provider_fields(self):
        h = self._harness()
        values = {record["command"]: deepcopy(record["values"])
                  for record in h.plan._seed["records"]}
        selection = rules.initial_black_zone_selection()
        transaction = rules.make_black_zone_complete_transaction(selection, 1, 33, 100)
        self.assertEqual(transaction, {
            "kind": "weekly_black_zone_complete", "target_id": 1,
            "items": [], "timestamp": 100,
            "request": {"difficulty_id": 1, "team_id": 1,
                        "outcome": 1, "use_seconds": 33},
        })
        projector = rules.Projector(values)
        projector.apply(transaction, {}, values, {}, {})
        projected = projector._provider_updates[44023]
        self.assertIsNone(projector._provider)
        self.assertEqual(projected["clear_list"], [2, 1])
        self.assertEqual(projected["receive_reward"], [7])
        self.assertEqual(projected["now_difficulty"], 1)
        self.assertFalse(projected["is_new_difficulty"])
        self.assertEqual(projected["can_choose"], 1)
        self.assertEqual(projected["challenge_info"], [
            {"team_id": 1, "clear_state": 1, "use_time": 33,
             "local_note": "preserve-team-one"},
            {"team_id": 2, "clear_state": 1, "use_time": 27,
             "local_note": "preserve-team-two"},
        ])
        projector.apply(transaction, {}, values, {}, {})
        self.assertEqual(projector._provider_updates[44023]["clear_list"], [2, 1])
        self.assertEqual(
            rules.black_zone_notification_provider(projected),
            {"difficulty_id_can_choose": list(range(1, 31)), "now_difficulty": 1,
             "receive_reward": [7], "clear_list": [2, 1],
             "is_new_difficulty": False,
             "challenge_info": [
                 {"team_id": 1, "clear_state": 1, "use_time": 33},
                 {"team_id": 2, "clear_state": 1, "use_time": 27},
             ]},
        )

        malformed = deepcopy(values)
        malformed[44023]["clear_list"] = [1, 1]
        with self.assertRaisesRegex(rules.WeeklyModeError, "clear-list-invalid"):
            projector.preview(transaction, {}, malformed)
        malformed = deepcopy(values)
        malformed[44023]["challenge_info"].append(
            {"team_id": 1, "clear_state": 1, "use_time": 1},
        )
        with self.assertRaisesRegex(rules.WeeklyModeError, "challenge-info-invalid"):
            projector.preview(transaction, {}, malformed)
        invalid_tx = deepcopy(transaction)
        invalid_tx["request"]["difficulty_id"] = 2
        with self.assertRaisesRegex(rules.WeeklyModeError, "black-zone-complete-intent-invalid"):
            rules.validate_intent(invalid_tx)
        for field in ("difficulty_id", "team_id"):
            boolean_tx = deepcopy(transaction)
            boolean_tx["request"][field] = True
            with self.subTest(boolean_field=field), self.assertRaisesRegex(
                    rules.WeeklyModeError, "black-zone-complete-intent-invalid"):
                rules.validate_intent(boolean_tx)

        sparse = {
            "now_difficulty": 1, "difficulty_id_can_choose": [1, 2],
            "is_new_difficulty": False, "local_metadata": "keep",
        }
        normalized = rules.validate_black_zone_provider(sparse)
        self.assertEqual(normalized["receive_reward"], [])
        self.assertEqual(normalized["clear_list"], [])
        self.assertEqual(normalized["challenge_info"], [])
        self.assertEqual(normalized["local_metadata"], "keep")
        self.assertNotIn("clear_list", sparse)
        for required in ("now_difficulty", "is_new_difficulty", "difficulty_id_can_choose"):
            malformed = deepcopy(sparse)
            del malformed[required]
            with self.subTest(missing_required=required), self.assertRaises(
                    rules.WeeklyModeError):
                rules.validate_black_zone_provider(malformed)
        for repeated_field, bad_value in (
                ("receive_reward", [7, 7]),
                ("clear_list", None),
                ("challenge_info", {}),
        ):
            malformed = deepcopy(sparse)
            malformed[repeated_field] = bad_value
            with self.subTest(bad_repeated=repeated_field), self.assertRaises(
                    rules.WeeklyModeError):
                rules.validate_black_zone_provider(malformed)
        allowed_subset = deepcopy(sparse)
        allowed_subset["difficulty_id_can_choose"] = [2]
        self.assertEqual(
            rules.validate_black_zone_provider(allowed_subset)["difficulty_id_can_choose"],
            [2],
        )
        unavailable_tier = deepcopy(sparse)
        unavailable_tier["difficulty_id_can_choose"] = [31]
        with self.assertRaisesRegex(rules.WeeklyModeError, "black-zone-tier-unavailable"):
            rules.validate_black_zone_provider(unavailable_tier)

    def test_new_black_zone_duration_limit_is_enforced_at_intent_and_apply(self):
        h = self._harness(difficulty=19, available_tiers=list(range(1, 31)))
        values = {record["command"]: deepcopy(record["values"])
                  for record in h.plan._seed["records"]}
        values[44023]["challenge_info"] = []
        selection = rules.black_zone_battle_selection(values, 1)

        accepted = rules.make_black_zone_complete_transaction(selection, 1, 300, 100)
        self.assertIsNotNone(accepted)
        projector = rules.Projector(values)
        projector.apply(accepted, {}, values, {}, {})
        projected = projector._provider_updates[44023]
        self.assertEqual(projected["challenge_info"], [
            {"team_id": 1, "clear_state": 1, "use_time": 300},
        ])

        self.assertIsNone(rules.make_black_zone_complete_transaction(
            selection, 1, 301, 101,
        ))
        forged = deepcopy(accepted)
        forged["timestamp"] = 101
        forged["request"]["use_seconds"] = 301
        with self.assertRaisesRegex(rules.WeeklyModeError, "black-zone-stage-intent-invalid"):
            rules.validate_intent(forged)
        with self.assertRaisesRegex(rules.WeeklyModeError, "black-zone-stage-intent-invalid"):
            projector.apply(forged, {}, values, {}, {})

        legacy_selection = rules.initial_black_zone_selection()
        legacy = rules.make_black_zone_complete_transaction(legacy_selection, 1, 301, 102)
        self.assertEqual(legacy["kind"], "weekly_black_zone_complete")
        rules.validate_intent(legacy)
        legacy_values = deepcopy(values)
        legacy_values[44023]["now_difficulty"] = 1
        legacy_projector = rules.Projector(legacy_values)
        legacy_projector.apply(legacy, {}, legacy_values, {}, {})
        self.assertEqual(legacy_projector._provider_updates[44023]["challenge_info"][0]["use_time"],
                         301)

    def test_sparse_black_zone_seed_enters_settles_and_replays_with_repeated_defaults(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "black-zone-sparse-seed.json"
        h = self._harness(directory, path=path, sparse_black_zone=True)
        raw_provider = next(
            row["values"] for row in h.plan._seed["records"] if row["command"] == 44023
        )
        self.assertEqual(set(raw_provider), {
            "now_difficulty", "difficulty_id_can_choose", "is_new_difficulty",
        })
        normalized_seed = rules.validate_black_zone_provider(raw_provider)
        self.assertEqual(normalized_seed["receive_reward"], [])
        self.assertEqual(normalized_seed["clear_list"], [])
        self.assertEqual(normalized_seed["challenge_info"], [])
        self.assertNotIn("clear_list", raw_provider)

        entry = self._enter(h, "black_zone")
        self.assertEqual([frame.command for frame in entry], [54031, 54003, 54007])
        session, _acks = self._udp(h, outcome=1, elapsed_ms=33_363, stat_count=22)
        settlement = self._settle(h, session)
        self.assertEqual([frame.command for frame in settlement], [44023, 54033])
        provider = self._decode(settlement, 44023)
        self.assertEqual(provider, {
            "now_difficulty": 1,
            "difficulty_id_can_choose": list(range(1, 31)),
            "is_new_difficulty": False,
            "clear_list": [1],
            "challenge_info": [{"team_id": 1, "clear_state": 1, "use_time": 33}],
        })
        self.assertNotIn("receive_reward", provider)
        result = self._decode(settlement, 54033)["battle_result"]
        self.assertEqual(result["use_seconds"], 33)
        self.assertEqual(result["dest"], 0)
        self.assertTrue(session.settled)
        h.plan._settings_store.close()

        reopened = self._harness(directory, path=path, sparse_black_zone=True)
        cold = modes._state(
            reopened.plan, reopened.plan._settings_store.snapshot(), reopened.plan._now(),
        )[1][44023]
        self.assertEqual(cold["now_difficulty"], 1)
        self.assertEqual(cold["receive_reward"], [])
        self.assertEqual(cold["clear_list"], [1])
        self.assertEqual(cold["challenge_info"], [
            {"team_id": 1, "clear_state": 1, "use_time": 33},
        ])

    def test_reset_projectors_clear_only_the_specified_local_state(self):
        values = {45201: {"mode": 0, "next_refresh_time": 700,
                          "difficulty_list": list(rules.DIFFICULTY_LIST)}}
        projector = rules.Projector(values)
        projector.apply(rules.make_mode_select_transaction(102, 100), {}, values, {}, {})
        values[45201] = deepcopy(projector._provider_updates[45201])
        values[45201]["next_refresh_time"] = 900
        values[45201]["mode"] = 2

        target = next(row for row in projector._provider["boss_list"] if row["id"] == 80012)
        target.update({
            "unlock_timestamp": 77, "max_point": 12345,
            "used_heroes": [_HERO_ID], "last_heroes_cfg": [_HERO_ID],
            "affix_index_list": [9943, 9933], "diffculty_index": 7,
        })
        before_reset = deepcopy(projector._provider)
        boss_reset = rules.make_boss_reset_transaction(80012, 101)
        projector.apply(boss_reset, {}, values, {}, {})
        reset_provider = projector._provider
        before_row = next(row for row in before_reset["boss_list"] if row["id"] == 80012)
        after_row = next(row for row in reset_provider["boss_list"] if row["id"] == 80012)
        expected_row = deepcopy(before_row)
        expected_row["max_point"] = 0
        expected_row["used_heroes"] = []
        self.assertEqual(after_row, expected_row)
        self.assertEqual(
            [row for row in reset_provider["boss_list"] if row["id"] != 80012],
            [row for row in before_reset["boss_list"] if row["id"] != 80012],
        )
        self.assertEqual(reset_provider["receive_point_list"], before_reset["receive_point_list"])

        mode_before_reset = deepcopy(values[45201])
        mode_reset = rules.make_mode_reset_transaction(102)
        projector.apply(mode_reset, {}, values, {}, {})
        self.assertIsNone(projector._provider)
        self.assertEqual(projector._provider_updates[45201], {
            "mode": 0, "next_refresh_time": mode_before_reset["next_refresh_time"],
            "difficulty_list": mode_before_reset["difficulty_list"],
        })
        rendered = {}
        projector.render_into(rendered)
        self.assertNotIn(45101, rendered)
        values[45201] = deepcopy(projector._provider_updates[45201])
        projector.apply(rules.make_mode_select_transaction(102, 103), {}, values, {}, {})
        self.assertEqual(projector._provider, rules.initial_provider())

    def test_menu_and_boss_selection_use_real_schema_and_persist_local_provider(self):
        h = self._harness()
        menu, selection = self._dream_select(h)
        self.assertEqual([(f.index, f.server_index) for f in menu], [(0, 1), (0, 2), (1, 3)])
        self.assertEqual([(f.index, f.server_index) for f in selection], [(2, 4)])
        state = h.plan._settings_store.snapshot()
        self.assertEqual([row["kind"] for row in state["role_transactions"]], [
            "weekly_mode_select", "weekly_boss_select",
        ])
        completion = state["role_transactions"][1]
        self.assertNotIn("score", completion["request"])
        self.assertEqual(completion["request"]["diffculty_index"], 1)
        self.assertEqual(completion["request"]["affix_index_list"], [9943, 9933])
        _, overlays, _, _ = modes._state(h.plan, state, h.plan._now())
        boss = next(row for row in overlays[45101]["boss_list"] if row["id"] == 80012)
        self.assertEqual((boss["diffculty_index"], boss["affix_index_list"]), (1, [9943, 9933]))
        self.assertEqual(h.connection._state, "initialized")

    def test_menu_deadline_replay_is_stable_and_only_explicit_selection_rearms(self):
        h = self._harness()
        selected_at = h.plan._now()
        menu = self._rpc(h, 45202, {"select": 102})
        deadline = self._decode(menu, 45201)["next_refresh_time"]
        self.assertGreater(deadline, selected_at)
        settings = h.plan._settings_store.snapshot()
        _, before, balances, sources = modes._state(h.plan, settings, selected_at)
        _, later, later_balances, later_sources = modes._state(h.plan, settings, deadline + 1)
        self.assertEqual(later[45201]["next_refresh_time"], deadline)
        self.assertEqual(later[45101], before[45101])
        self.assertEqual((later_balances, later_sources), (balances, sources))
        self.assertEqual(h.plan._settings_store.snapshot(), settings)
        h.plan._now_value = deadline + 1
        reselected = self._rpc(h, 45202, {"select": 102})
        self.assertEqual(self._decode(reselected, 45201)["next_refresh_time"],
                         deadline + 1 + rules.LOCAL_MENU_WINDOW_SECONDS)
        self.assertEqual(self._decode(reselected, 45101), self._decode(menu, 45101))

    def test_menu_preserves_future_deadline_and_rejects_overflow_atomically(self):
        future = 100 + rules.LOCAL_MENU_WINDOW_SECONDS
        values = {45201: {"mode": 0, "next_refresh_time": future,
                         "difficulty_list": list(rules.DIFFICULTY_LIST)}}
        original = deepcopy(values)
        projector = rules.Projector(values)
        trial, _, costs, refunds = projector.preview(
            rules.make_mode_select_transaction(102, 100), {}, values)
        self.assertEqual(trial._provider_updates[45201]["next_refresh_time"], future)
        self.assertEqual((costs, refunds), ({}, {}))
        self.assertEqual(values, original)
        self.assertIsNone(projector._provider)
        with self.assertRaises(rules.WeeklyModeError):
            projector.preview(rules.make_mode_select_transaction(102, 0xFFFFFFFF), {}, values)
        self.assertIsNone(projector._provider)
        self.assertEqual(values, original)

    def test_cold_notifications_supply_detached_advance_only_after_local_selection(self):
        h = self._harness()
        self.assertEqual(modes.initialization_notifications(h.plan), [])
        self._dream_select(h)
        before = h.plan._settings_store.snapshot()
        rows = modes.initialization_notifications(h.plan)
        self.assertEqual([(command, message) for command, message, _value in rows],
                         [(45101, "p45_pb.sc_45101")])
        encoded = self.codec.encode(rows[0][1], rows[0][2])
        self.assertEqual(self.codec.decode(rows[0][1], encoded)["advance_id"], 102)
        rows[0][2]["boss_list"][0]["max_point"] = 999999
        again = modes.initialization_notifications(h.plan)
        self.assertEqual(again[0][2]["boss_list"][0]["max_point"], 0)
        self.assertEqual(h.plan._settings_store.snapshot(), before)

    def test_boss_and_full_reset_rpcs_replay_cold_without_resurrecting_old_advance(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "weekly-reset.json"
        h = self._harness(directory, path=path)

        unselected = self._rpc(h, 45204, {})
        self.assertEqual([frame.command for frame in unselected], [45205])
        self.assertEqual(self._decode(unselected, 45205), {"result": 2})
        self.assertEqual(h.plan._settings_store.snapshot()["role_transactions"], [])

        self._dream_select(h)
        self._enter(h, "dream_reconstruction")
        session, _acks = self._udp(h, outcome=1, elapsed_ms=43_065, stat_count=20)
        self._settle(h, session)
        _values, before_overlays, _balances, _sources = modes._state(
            h.plan, h.plan._settings_store.snapshot(), h.plan._now(),
        )
        before_provider = before_overlays[45101]
        target_before = deepcopy(next(row for row in before_provider["boss_list"]
                                      if row["id"] == 80012))
        other_bosses_before = deepcopy([row for row in before_provider["boss_list"]
                                        if row["id"] != 80012])

        boss_reset = self._rpc(h, 45106, {"boss_id": 80012})
        self.assertEqual([frame.command for frame in boss_reset], [45107])
        self.assertEqual(self._decode(boss_reset, 45107), {"result": 0})
        after_boss_reset = h.plan._settings_store.snapshot()
        self.assertEqual(after_boss_reset["role_transactions"][-1]["kind"],
                         "weekly_boss_reset")
        _values, after_boss_overlays, _balances, _sources = modes._state(
            h.plan, after_boss_reset, h.plan._now(),
        )
        after_provider = after_boss_overlays[45101]
        target_after = next(row for row in after_provider["boss_list"] if row["id"] == 80012)
        expected_target = deepcopy(target_before)
        expected_target["max_point"] = 0
        expected_target["used_heroes"] = []
        self.assertEqual(target_after, expected_target)
        self.assertEqual([row for row in after_provider["boss_list"] if row["id"] != 80012],
                         other_bosses_before)
        self.assertEqual(after_provider["receive_point_list"], before_provider["receive_point_list"])

        menu_before_reset = deepcopy(after_boss_overlays[45201])
        full_reset = self._rpc(h, 45204, {})
        self.assertEqual([frame.command for frame in full_reset], [45205])
        self.assertEqual(self._decode(full_reset, 45205), {"result": 0})
        self.assertEqual(h.plan._settings_store.snapshot()["role_transactions"][-1]["kind"],
                         "weekly_mode_reset")
        state_after_reset = h.plan._settings_store.snapshot()
        _values, reset_overlays, _balances, _sources = modes._state(
            h.plan, state_after_reset, h.plan._now(),
        )
        self.assertNotIn(45101, reset_overlays)
        self.assertEqual(reset_overlays[45201], {
            "mode": 0,
            "next_refresh_time": menu_before_reset["next_refresh_time"],
            "difficulty_list": menu_before_reset["difficulty_list"],
        })
        self.assertEqual(modes.initialization_notifications(h.plan), [])

        repeated_reset = self._rpc(h, 45204, {})
        self.assertEqual(self._decode(repeated_reset, 45205), {"result": 2})
        self.assertEqual(h.plan._settings_store.snapshot(), state_after_reset)
        h.plan._settings_store.close()

        reopened = self._harness(directory, path=path)
        cold_settings = reopened.plan._settings_store.snapshot()
        _values, cold_overlays, _balances, _sources = modes._state(
            reopened.plan, cold_settings, reopened.plan._now(),
        )
        self.assertNotIn(45101, cold_overlays)
        self.assertEqual(cold_overlays[45201], reset_overlays[45201])
        self.assertEqual(modes.initialization_notifications(reopened.plan), [])
        reselected = self._rpc(reopened, 45202, {"select": 102})
        self.assertEqual([frame.command for frame in reselected], [45201, 45101, 45203])
        fresh_provider = self._decode(reselected, 45101)
        self.assertEqual([row["max_point"] for row in fresh_provider["boss_list"]], [0, 0, 0, 0])
        fresh_overlay = modes._state(
            reopened.plan, reopened.plan._settings_store.snapshot(), reopened.plan._now(),
        )[1][45101]
        self.assertEqual([row["used_heroes"] for row in fresh_overlay["boss_list"]],
                         [[], [], [], []])

    def test_reset_rpcs_reject_unknown_and_active_battle_without_saving(self):
        h = self._harness()
        no_advance_before = h.plan._settings_store.snapshot()
        no_boss = self._rpc(h, 45106, {"boss_id": 80012})
        self.assertEqual(self._decode(no_boss, 45107), {"result": 2})
        self.assertEqual(h.plan._settings_store.snapshot(), no_advance_before)

        self._dream_select(h)
        selected = h.plan._settings_store.snapshot()
        unknown = self._rpc(h, 45106, {"boss_id": 99999})
        self.assertEqual(self._decode(unknown, 45107), {"result": 2})
        self.assertEqual(h.plan._settings_store.snapshot(), selected)

        self._enter(h, "dream_reconstruction")
        during_battle = h.plan._settings_store.snapshot()
        full_reset = self._rpc(h, 45204, {})
        boss_reset = self._rpc(h, 45106, {"boss_id": 80012})
        self.assertEqual(self._decode(full_reset, 45205), {"result": 2})
        self.assertEqual(self._decode(boss_reset, 45107), {"result": 2})
        self.assertEqual(h.plan._settings_store.snapshot(), during_battle)
        self.assertEqual(h.connection._state, "initialized")

    def test_reset_rpcs_keep_strict_request_schema_decoding(self):
        from v5_server.business.h07_account_snapshot import InitializationError

        h = self._harness()
        before = h.plan._settings_store.snapshot()
        malformed_full = ClientFrame(
            45204, 1, h.connection._highest_server_index, b"\x08\x01", 8,
        )
        with self.assertRaises(InitializationError):
            modes.handle_weekly_mode_rpc(h.connection, malformed_full)
        self.assertEqual(h.plan._settings_store.snapshot(), before)

        h2 = self._harness()
        before = h2.plan._settings_store.snapshot()
        missing_boss = ClientFrame(
            45106, 1, h2.connection._highest_server_index, b"", 8,
        )
        with self.assertRaises(InitializationError):
            modes.handle_weekly_mode_rpc(h2.connection, missing_boss)
        self.assertEqual(h2.plan._settings_store.snapshot(), before)

    def test_invalid_menu_boss_combinations_and_claims_are_soft_rejections(self):
        h = self._harness()
        before = h.plan._settings_store.snapshot()
        unknown = self._rpc(h, 45202, {"select": 999})
        self.assertEqual(self._decode(unknown, 45203), {"result": 2})
        self.assertEqual(h.plan._settings_store.snapshot(), before)

        self._rpc(h, 45202, {"select": 102})
        before = h.plan._settings_store.snapshot()
        invalid_requests = (
            {"id": 80012, "affix_index_list": [9943, 9933, 9934],
             "time_index_list": [], "diffculty_index": 1},
            {"id": 80012, "affix_index_list": [9943, 9943],
             "time_index_list": [], "diffculty_index": 1},
            {"id": 80012, "affix_index_list": [99410],
             "time_index_list": [], "diffculty_index": 1},
            {"id": 80012, "affix_index_list": [9943],
             "time_index_list": [1], "diffculty_index": 1},
            {"id": 80012, "affix_index_list": [9943],
             "time_index_list": [], "diffculty_index": 8},
            {"id": 99999, "affix_index_list": [],
             "time_index_list": [], "diffculty_index": 1},
        )
        for request in invalid_requests:
            with self.subTest(request=request):
                frames = self._rpc(h, 45104, request)
                self.assertEqual(self._decode(frames, 45105), {"result": 2})
        self.assertEqual(h.plan._settings_store.snapshot(), before)
        claim = self._rpc(h, 45102, {"point": 10000})
        self.assertEqual(self._decode(claim, 45103), {"result": 2})
        claim_all = self._rpc(h, 45112, {})
        self.assertEqual(self._decode(claim_all, 45113), {"result": 0})
        self.assertEqual(h.plan._settings_store.snapshot(), before)
        self.assertEqual(h.connection._state, "initialized")

    def test_missing_settings_store_soft_rejects_weekly_selection(self):
        h = self._harness()
        settings_store = h.plan._settings_store
        h.plan._settings_store = None
        try:
            frames = self._rpc(h, 45104, {
                "id": 80012, "affix_index_list": [9943, 9933],
                "time_index_list": [], "diffculty_index": 1,
            })
        finally:
            h.plan._settings_store = settings_store
        self.assertEqual(self._decode(frames, 45105), {"result": 2})
        self.assertEqual(h.connection._state, "initialized")

    def test_replay_three_captured_normal_and_exit_flows(self):
        cases = (
            ("black_zone", 1, 33_363, 22, 0, 1, 1, 33),
            ("dream_reconstruction", 1, 43_065, 20, 3012309, 1, 1, 43),
            ("dream_reconstruction", 3, 627, 3, 3012309, 3, 0, 0),
            ("black_zone", 3, 627, 3, 0, 3, 0, 0),
        )
        for index, (mode, outcome, elapsed, stat_count, wire_dest,
                    result_value, clear_times, seconds) in enumerate(cases):
            with self.subTest(mode=mode, outcome=outcome):
                h = self._harness()
                if mode == "dream_reconstruction":
                    self._dream_select(h)
                entry = self._enter(h, mode)
                self.assertEqual([frame.command for frame in entry], [54031, 54003, 54007])
                session, acknowledgements = self._udp(
                    h, outcome=outcome, elapsed_ms=elapsed, stat_count=stat_count,
                )
                before = h.plan._settings_store.snapshot()
                settlement = self._settle(h, session)
                if mode == "black_zone" and outcome == 1:
                    self.assertEqual([frame.command for frame in settlement], [44023, 54033])
                    provider = self._decode(settlement, 44023)
                    self.assertEqual(provider["clear_list"], [2, 1])
                    self.assertEqual(provider["receive_reward"], [7])
                    self.assertFalse(provider["is_new_difficulty"])
                    self.assertEqual(provider["challenge_info"], [
                        {"team_id": 1, "clear_state": 1, "use_time": 33},
                        {"team_id": 2, "clear_state": 1, "use_time": 27},
                    ])
                    tx = h.plan._settings_store.snapshot()["role_transactions"][-1]
                    self.assertEqual(tx["kind"], "weekly_black_zone_complete")
                    self.assertEqual(tx["request"], {
                        "difficulty_id": 1, "team_id": 1,
                        "outcome": 1, "use_seconds": 33,
                    })
                    _values, overlays, _balances, _sources = modes._state(
                        h.plan, h.plan._settings_store.snapshot(), h.plan._now(),
                    )
                    self.assertEqual(overlays[44023]["can_choose"], 1)
                    self.assertEqual(overlays[44023]["challenge_info"][0]["local_note"],
                                     "preserve-team-one")
                    self.assertEqual(overlays[44023]["challenge_info"][1]["local_note"],
                                     "preserve-team-two")
                elif mode == "dream_reconstruction" and outcome == 1:
                    self.assertEqual([frame.command for frame in settlement], [45101, 54033])
                    provider = self._decode(settlement, 45101)
                    self.assertEqual(provider["advance_id"], 102)
                    row = next(row for row in provider["boss_list"] if row["id"] == 80012)
                    self.assertEqual(row["max_point"], 10000)
                    tx = h.plan._settings_store.snapshot()["role_transactions"][-1]
                    self.assertEqual(tx["kind"], "weekly_boss_complete")
                    self.assertNotIn("score", tx["request"])
                else:
                    self.assertEqual([frame.command for frame in settlement], [54033])
                    self.assertEqual(h.plan._settings_store.snapshot(), before)
                result = self._decode(settlement, 54033)
                self.assertEqual(result["result"], 0)
                battle = result["battle_result"]
                self.assertEqual((battle["dest"], battle["result"], battle["clear_times"],
                                  battle["target_times"], battle["use_seconds"]),
                                 (wire_dest, result_value, clear_times, 1, seconds))
                self.assertEqual(battle["all_drop_list"], [
                    {"battle_times": 1},
                ])
                self.assertEqual(h.connection._state, "initialized")
                if mode == "black_zone":
                    self.assertEqual(session.stage_id, rules.FINAL_MYTHIC_STAGE_ID)
                    self.assertEqual(session.wire_dest, 0)
                    self.assertEqual(session.mode, "black_zone")
                else:
                    self.assertEqual(session.stage_id, 3012309)
                    self.assertEqual(session.wire_dest, 3012309)
                    self.assertEqual(session.mode, "dream_reconstruction")
                self.assertEqual(acknowledgements[0].opcode, 134)
                self.assertEqual(acknowledgements[1].opcode, 135)

    def test_legacy_difficulty_read_clears_only_the_badge_and_retries_without_writing(self):
        harness = self._harness(unread_normal=True)
        self.assertEqual(self._decode(self._gear_rpc(harness, 44014, {}), 44015), {'result': 0})
        cleared = harness.plan._settings_store.snapshot()
        self.assertEqual(cleared['role_transactions'][-1]['kind'], 'mythic_difficulty_read_mark')
        self.assertEqual(self._decode(self._gear_rpc(harness, 44014, {}), 44015), {'result': 0})
        self.assertEqual(harness.plan._settings_store.snapshot(), cleared)

    def test_empty_legacy_choices_stay_open_on_info_and_after_selection(self):
        harness = self._harness(sparse_black_zone=True, available_tiers=[])
        original = harness.plan._settings_store.snapshot()
        info = self._rpc(harness, 44010, {})
        self.assertEqual(self._decode(info, 44023)['difficulty_id_can_choose'], list(range(1, 31)))
        self.assertEqual(harness.plan._settings_store.snapshot(), original)
        selected = self._gear_rpc(harness, 44024, {'difficulty_id': 30})
        self.assertEqual(self._decode(selected, 44025), {'result': 0})
        refreshed = self._decode(self._rpc(harness, 44010, {}), 44023)
        self.assertEqual(refreshed['now_difficulty'], 30)
        self.assertEqual(refreshed['difficulty_id_can_choose'], list(range(1, 31)))
        self.assertFalse(refreshed.get('clear_list'))
        self.assertFalse(refreshed.get('receive_reward'))

    def test_local_tiers_use_client_stages_and_preserve_earned_progress(self):
        current = {'now_difficulty': 1, 'difficulty_id_can_choose': [1, 3], 'is_new_difficulty': False}
        rotation = {'difficulty_id': 3, 'stage_id': list(rules.BLACK_ZONE_RULES[3]['stage_groups'][-1])}
        old_roster = {'stage_list': [rotation]}
        roster = rules.local_black_zone_roster(old_roster)
        self.assertEqual(old_roster['stage_list'], [rotation])
        self.assertEqual(rules.black_zone_stages({44021: roster}, 3), tuple(rotation['stage_id']))
        for tier in range(1, 31):
            selected, changed = rules.select_black_zone_tier({44021: roster, 44023: current}, tier)
            self.assertEqual(changed, tier != 1)
            values = {44021: roster, 44023: selected}
            self.assertEqual(rules.black_zone_battle_selection(values, 1).advance_id, tier)
            self.assertEqual(rules.claim_ids(44030, {}, values, cumulative_black_zone=True), [])
        self.assertEqual(current['difficulty_id_can_choose'], [1, 3])

    def test_black_zone_completion_interleaves_with_44024_choice_and_cold_replay(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "black-zone-interleave.json"
        h = self._harness(directory, path=path, difficulty=2)

        select_tier_one = self._gear_rpc(h, 44024, {"difficulty_id": 1})
        self.assertEqual([frame.command for frame in select_tier_one], [44023, 44025])
        self.assertEqual(self._decode(select_tier_one, 44023).get("challenge_info", []), [])
        self.assertEqual(self._decode(select_tier_one, 44025), {"result": 0})
        self.assertEqual(h.plan._settings_store.snapshot()["role_transactions"][-1]["kind"],
                         "weekly_black_zone_select")

        # A same-tier selection is an idempotent acknowledgement, not a new
        # ledger row or a provider rewrite.
        after_first_select = h.plan._settings_store.snapshot()
        repeated_tier_one = self._gear_rpc(h, 44024, {"difficulty_id": 1})
        self.assertEqual([frame.command for frame in repeated_tier_one], [44025])
        self.assertEqual(self._decode(repeated_tier_one, 44025), {"result": 0})
        self.assertEqual(h.plan._settings_store.snapshot(), after_first_select)

        self._enter(h, "black_zone")
        session, _acks = self._udp(h, outcome=1, elapsed_ms=33_363, stat_count=22)
        settlement = self._settle(h, session)
        self.assertEqual([frame.command for frame in settlement], [44023, 54033])
        current = modes._state(h.plan, h.plan._settings_store.snapshot(), h.plan._now())[1][44023]
        self.assertEqual(current["now_difficulty"], 1)
        self.assertEqual(current["clear_list"], [2, 1])

        select_tier_two = self._gear_rpc(h, 44024, {"difficulty_id": 2})
        self.assertEqual([frame.command for frame in select_tier_two], [44023, 44025])
        self.assertEqual(self._decode(select_tier_two, 44025), {"result": 0})
        switched = modes._state(
            h.plan, h.plan._settings_store.snapshot(), h.plan._now(),
        )[1][44023]
        self.assertEqual(switched["challenge_info"], [])
        self.assertEqual(switched["clear_list"], [2, 1])
        self.assertEqual(switched["receive_reward"], [7])
        select_tier_one_again = self._gear_rpc(h, 44024, {"difficulty_id": 1})
        self.assertEqual([frame.command for frame in select_tier_one_again], [44023, 44025])
        self.assertEqual(self._decode(select_tier_one_again, 44025), {"result": 0})
        settings = h.plan._settings_store.snapshot()
        self.assertEqual([row["kind"] for row in settings["role_transactions"]], [
            "weekly_black_zone_select", "weekly_black_zone_complete",
            "weekly_black_zone_select", "weekly_black_zone_select",
        ])
        current = modes._state(h.plan, settings, h.plan._now())[1][44023]
        self.assertEqual(current["now_difficulty"], 1)
        self.assertEqual(current["clear_list"], [2, 1])
        self.assertEqual(current["challenge_info"], [])
        self.assertEqual(current["can_choose"], 1)
        h.plan._settings_store.close()

        reopened = self._harness(directory, path=path, difficulty=2)
        cold = modes._state(
            reopened.plan, reopened.plan._settings_store.snapshot(), reopened.plan._now(),
        )[1][44023]
        self.assertEqual(cold, current)
        self.assertEqual(modes.initialization_notifications(reopened.plan), [])

    def test_active_black_zone_battle_rejects_tier_change_and_keeps_session(self):
        h = self._harness()
        first_entry = self._enter(h, "black_zone")
        self.assertEqual([frame.command for frame in first_entry], [54031, 54003, 54007])
        session = h.plan._battle_sessions.current()
        before_duplicate_entry = h.plan._settings_store.snapshot()
        duplicate_entry = self._enter(h, "black_zone")
        self.assertEqual([frame.command for frame in duplicate_entry], [54031])
        self.assertEqual(self._decode(duplicate_entry, 54031), {"result": 2})
        self.assertIs(h.plan._battle_sessions.current(), session)
        self.assertEqual(h.plan._settings_store.snapshot(), before_duplicate_entry)

        session, _acks = self._udp(h, outcome=1, elapsed_ms=33_363, stat_count=22)
        before_rejected_select = h.plan._settings_store.snapshot()
        requests = (
            (44024, {"difficulty_id": 2}, 44025),
            (44028, {"difficulty_id": 1}, 44029),
            (44030, {}, 44031),
            (45102, {"point": 10000}, 45103),
            (45112, {}, 45113),
            (45202, {"select": 102}, 45203),
            (45104, {"id": 80012, "affix_index_list": [9943, 9933],
                     "time_index_list": [], "diffculty_index": 1}, 45105),
            (45204, {}, 45205),
            (45106, {"boss_id": 80012}, 45107),
        )
        for request_command, values, response_command in requests:
            with self.subTest(command=request_command):
                frames = (self._gear_rpc(h, request_command, values)
                          if request_command == 44024 else self._rpc(h, request_command, values))
                self.assertEqual([frame.command for frame in frames], [response_command])
                self.assertEqual(self._decode(frames, response_command), {"result": 2})
                self.assertEqual(h.plan._settings_store.snapshot(), before_rejected_select)
                self.assertIs(h.plan._battle_sessions.current(), session)
                self.assertEqual(h.connection._state, "initialized")
                self.assertFalse(session.settled)

        success = self._settle(h, session)
        self.assertEqual([frame.command for frame in success], [44023, 54033])
        self.assertEqual(self._decode(success, 54033)["result"], 0)
        self.assertTrue(session.settled)
        committed = h.plan._settings_store.snapshot()
        self.assertEqual([row["kind"] for row in committed["role_transactions"]], [
            "weekly_black_zone_complete",
        ])

    def test_higher_black_zone_tiers_use_roster_chain_and_team_completion(self):
        h = self._harness(
            difficulty=2, available_tiers=list(range(1, 31)),
        )

        selected_single = self._gear_rpc(h, 44024, {"difficulty_id": 19})
        self.assertEqual([frame.command for frame in selected_single], [44023, 44025])
        single_provider = self._decode(selected_single, 44023)
        self.assertEqual(single_provider.get("challenge_info", []), [])
        self.assertEqual(single_provider["clear_list"], [2])
        self.assertEqual(single_provider["receive_reward"], [7])
        single_stage = rules.BLACK_ZONE_RULES[19]["stage_groups"][0][0]

        invalid_tier_before = h.plan._settings_store.snapshot()
        invalid_tier = self._gear_rpc(h, 44024, {"difficulty_id": 31})
        self.assertEqual(self._decode(invalid_tier, 44025), {"result": 2})
        self.assertEqual(h.plan._settings_store.snapshot(), invalid_tier_before)

        for dest, index in ((2, 0), (1, 1)):
            invalid_entry = self._enter(
                h, "black_zone", black_dest=dest, black_index=index,
            )
            self.assertEqual(self._decode(invalid_entry, 54031), {"result": 2})
            self.assertIsNone(h.plan._battle_sessions.current())

        before_single = h.plan._settings_store.snapshot()
        entry = self._enter(h, "black_zone", black_dest=1)
        self.assertEqual([frame.command for frame in entry], [54031, 54003, 54007])
        session, _acks = self._udp(h, outcome=1, elapsed_ms=33_363, stat_count=22)
        self.assertEqual((session.stage_id, session.wire_dest), (single_stage, 1))
        settlement = self._settle(h, session)
        provider = self._decode(settlement, 44023)
        self.assertEqual(provider["clear_list"], [2, 19])
        self.assertEqual(provider["challenge_info"], [
            {"team_id": 1, "clear_state": 1, "use_time": 33},
        ])
        after_single = h.plan._settings_store.snapshot()
        self.assertEqual(
            after_single["role_transactions"][-1]["kind"],
            "weekly_black_zone_stage_complete",
        )
        self._settle(h, session)
        self.assertEqual(h.plan._settings_store.snapshot(), after_single)
        self.assertGreater(len(after_single["role_transactions"]),
                           len(before_single["role_transactions"]))

        selected_double = self._gear_rpc(h, 44024, {"difficulty_id": 30})
        self.assertEqual([frame.command for frame in selected_double], [44023, 44025])
        self.assertEqual(self._decode(selected_double, 44023).get("challenge_info", []), [])
        double_stages = rules.BLACK_ZONE_RULES[30]["stage_groups"][0]
        self.assertEqual(len(double_stages), 2)

        before_team_chain = h.plan._settings_store.snapshot()
        rejected_zero_dest = self._enter(h, "black_zone", black_dest=0)
        self.assertEqual(self._decode(rejected_zero_dest, 54031), {"result": 2})
        self.assertIs(h.plan._battle_sessions.current(), session)
        rejected_team_two = self._enter(h, "black_zone", black_dest=2)
        self.assertEqual(self._decode(rejected_team_two, 54031), {"result": 2})
        self.assertIs(h.plan._battle_sessions.current(), session)
        malformed_seed = h.plan._seed["records"]
        roster = next(row["values"] for row in malformed_seed if row["command"] == 44021)
        tier_30 = next(row for row in roster["stage_list"] if row["difficulty_id"] == 30)
        original_stages = list(tier_30["stage_id"])
        tier_30["stage_id"] = [999999, 999998]
        try:
            invalid_layout = self._enter(h, "black_zone", black_dest=1)
            self.assertEqual(self._decode(invalid_layout, 54031), {"result": 2})
            self.assertIs(h.plan._battle_sessions.current(), session)
        finally:
            tier_30["stage_id"] = original_stages
        self.assertEqual(h.plan._settings_store.snapshot(), before_team_chain)

        first_entry = self._enter(h, "black_zone", black_dest=1)
        self.assertEqual([frame.command for frame in first_entry], [54031, 54003, 54007])
        first_session, _acks = self._udp(
            h, outcome=1, elapsed_ms=33_363, stat_count=22,
        )
        self.assertEqual((first_session.stage_id, first_session.wire_dest),
                         (double_stages[0], 1))
        first_settlement = self._settle(h, first_session)
        first_provider = self._decode(first_settlement, 44023)
        self.assertEqual(first_provider["clear_list"], [2, 19])
        self.assertEqual(first_provider["challenge_info"], [
            {"team_id": 1, "clear_state": 1, "use_time": 33},
        ])

        second_entry = self._enter(h, "black_zone", black_dest=2)
        self.assertEqual([frame.command for frame in second_entry], [54031, 54003, 54007])
        second_session, _acks = self._udp(
            h, outcome=1, elapsed_ms=43_065, stat_count=22,
        )
        self.assertEqual((second_session.stage_id, second_session.wire_dest),
                         (double_stages[1], 2))
        second_settlement = self._settle(h, second_session)
        second_provider = self._decode(second_settlement, 44023)
        self.assertEqual(second_provider["clear_list"], [2, 19, 30])
        self.assertEqual(second_provider["challenge_info"], [
            {"team_id": 1, "clear_state": 1, "use_time": 33},
            {"team_id": 2, "clear_state": 1, "use_time": 43},
        ])
        self.assertEqual(
            h.plan._settings_store.snapshot()["role_transactions"][-1]["kind"],
            "weekly_black_zone_stage_complete",
        )

        selected_exit = self._gear_rpc(h, 44024, {"difficulty_id": 29})
        self.assertEqual([frame.command for frame in selected_exit], [44023, 44025])
        before_exit = h.plan._settings_store.snapshot()
        exit_entry = self._enter(h, "black_zone", black_dest=1)
        exit_session, _acks = self._udp(
            h, outcome=3, elapsed_ms=627, stat_count=3,
        )
        exit_result = self._settle(h, exit_session)
        self.assertEqual([frame.command for frame in exit_result], [54033])
        self.assertEqual(self._decode(exit_result, 54033)["result"], 0)
        self.assertEqual(h.plan._settings_store.snapshot(), before_exit)
        self.assertEqual(self._decode(exit_entry, 54031), {"result": 0})
        current = modes._state(h.plan, before_exit, h.plan._now())[1][44023]
        self.assertEqual(current["now_difficulty"], 29)
        self.assertEqual(current["clear_list"], [2, 19, 30])
        self.assertEqual(current["challenge_info"], [])

    def test_black_zone_remaining_time_budget_accepts_boundary_and_rejects_overrun(self):
        for team_two_seconds in (100, 101):
            with self.subTest(team_two_seconds=team_two_seconds):
                h = self._harness(
                    difficulty=2, available_tiers=list(range(1, 31)),
                )
                selected = self._gear_rpc(h, 44024, {"difficulty_id": 30})
                self.assertEqual([frame.command for frame in selected], [44023, 44025])

                first_entry = self._enter(h, "black_zone", black_dest=1)
                self.assertEqual([frame.command for frame in first_entry], [54031, 54003, 54007])
                first_session, _acks = self._udp(
                    h, outcome=1, elapsed_ms=200_000, stat_count=22,
                )
                first_settlement = self._settle(h, first_session)
                self.assertEqual([frame.command for frame in first_settlement], [44023, 54033])
                first_provider = self._decode(first_settlement, 44023)
                self.assertEqual(first_provider["challenge_info"], [
                    {"team_id": 1, "clear_state": 1, "use_time": 200},
                ])
                self.assertEqual(first_provider["clear_list"], [2])

                second_entry = self._enter(h, "black_zone", black_dest=2)
                self.assertEqual([frame.command for frame in second_entry], [54031, 54003, 54007])
                second_session, _acks = self._udp(
                    h, outcome=1, elapsed_ms=team_two_seconds * 1000, stat_count=22,
                )
                before_second_settlement = h.plan._settings_store.snapshot()
                second_settlement = self._settle(h, second_session)
                if team_two_seconds == 100:
                    self.assertEqual([frame.command for frame in second_settlement], [44023, 54033])
                    provider = self._decode(second_settlement, 44023)
                    self.assertEqual(provider["challenge_info"], [
                        {"team_id": 1, "clear_state": 1, "use_time": 200},
                        {"team_id": 2, "clear_state": 1, "use_time": 100},
                    ])
                    self.assertEqual(provider["clear_list"], [2, 30])
                    self.assertTrue(second_session.settled)
                else:
                    self.assertEqual([frame.command for frame in second_settlement], [54033])
                    self.assertEqual(self._decode(second_settlement, 54033), {"result": 2})
                    self.assertEqual(h.plan._settings_store.snapshot(), before_second_settlement)
                    self.assertFalse(second_session.settled)
                self.assertEqual(h.connection._state, "initialized")

        h = self._harness(difficulty=2, available_tiers=list(range(1, 31)))
        selected = self._gear_rpc(h, 44024, {"difficulty_id": 30})
        self.assertEqual([frame.command for frame in selected], [44023, 44025])
        first_entry = self._enter(h, "black_zone", black_dest=1)
        self.assertEqual([frame.command for frame in first_entry], [54031, 54003, 54007])
        first_session, _acks = self._udp(
            h, outcome=1, elapsed_ms=300_000, stat_count=22,
        )
        self.assertEqual([frame.command for frame in self._settle(h, first_session)], [44023, 54033])
        before_blocked_team = h.plan._settings_store.snapshot()
        blocked_team = self._enter(h, "black_zone", black_dest=2)
        self.assertEqual([frame.command for frame in blocked_team], [54031])
        self.assertEqual(self._decode(blocked_team, 54031), {"result": 2})
        self.assertIs(h.plan._battle_sessions.current(), first_session)
        self.assertEqual(h.plan._settings_store.snapshot(), before_blocked_team)

    def test_replaying_first_black_zone_team_clears_following_record_but_keeps_paid_history(self):
        h = self._harness(
            difficulty=2, available_tiers=list(range(1, 31)),
        )
        selected = self._gear_rpc(h, 44024, {"difficulty_id": 30})
        self.assertEqual([frame.command for frame in selected], [44023, 44025])
        for team, seconds in ((1, 50), (2, 60)):
            entry = self._enter(h, "black_zone", black_dest=team)
            self.assertEqual([frame.command for frame in entry], [54031, 54003, 54007])
            session, _acks = self._udp(
                h, outcome=1, elapsed_ms=seconds * 1000, stat_count=22,
            )
            settlement = self._settle(h, session)
            self.assertEqual([frame.command for frame in settlement], [44023, 54033])

        completed = self._decode(settlement, 44023)
        self.assertEqual(completed["clear_list"], [2, 30])
        self.assertEqual(completed["challenge_info"], [
            {"team_id": 1, "clear_state": 1, "use_time": 50},
            {"team_id": 2, "clear_state": 1, "use_time": 60},
        ])
        claim = self._rpc(h, 44028, {"difficulty_id": 30})
        self.assertEqual([frame.command for frame in claim], [17023, 44029])
        self.assertEqual(self._decode(claim, 44029), {
            "result": 0, "item_list": rules.claim_rewards(True, [30]),
        })
        _values, claimed_overlays, claimed_balances, claimed_sources = modes._state(
            h.plan, h.plan._settings_store.snapshot(), h.plan._now(),
        )
        self.assertEqual(claimed_overlays[44023]["receive_reward"], [7, 30])
        claims_before_replay = [
            row for row in h.plan._settings_store.snapshot()["role_transactions"]
            if row["kind"] == "weekly_black_zone_claim"
        ]
        self.assertEqual(len(claims_before_replay), 1)

        replay_entry = self._enter(h, "black_zone", black_dest=1)
        self.assertEqual([frame.command for frame in replay_entry], [54031, 54003, 54007])
        replay_session, _acks = self._udp(
            h, outcome=1, elapsed_ms=40_000, stat_count=22,
        )
        replay_settlement = self._settle(h, replay_session)
        self.assertEqual([frame.command for frame in replay_settlement], [44023, 54033])
        replay_provider = self._decode(replay_settlement, 44023)
        self.assertEqual(replay_provider["challenge_info"], [
            {"team_id": 1, "clear_state": 1, "use_time": 40},
        ])
        self.assertEqual(replay_provider["clear_list"], [2, 30])
        self.assertEqual(replay_provider["receive_reward"], [7, 30])
        _values, replay_overlays, replay_balances, replay_sources = modes._state(
            h.plan, h.plan._settings_store.snapshot(), h.plan._now(),
        )
        self.assertEqual(replay_overlays[44023]["clear_list"], [2, 30])
        self.assertEqual(replay_overlays[44023]["receive_reward"], [7, 30])
        self.assertEqual(replay_balances, claimed_balances)
        self.assertEqual(replay_sources, claimed_sources)
        claims_after_replay = [
            row for row in h.plan._settings_store.snapshot()["role_transactions"]
            if row["kind"] == "weekly_black_zone_claim"
        ]
        self.assertEqual(claims_after_replay, claims_before_replay)

    def test_black_zone_settlement_encode_and_cas_failures_are_retryable(self):
        h = self._harness()
        self._enter(h, "black_zone")
        session, _acks = self._udp(h, outcome=1, elapsed_ms=33_363, stat_count=22)
        before = h.plan._settings_store.snapshot()
        path_bytes = h.plan._settings_store._path.read_bytes()
        original_encode = h.plan._codec.encode

        def fail_black_zone_provider(message, values):
            if message == "p44_pb.sc_44023":
                raise CodecError("test-black-zone-provider-encode-failure")
            return original_encode(message, values)

        with patch.object(h.plan._codec, "encode", side_effect=fail_black_zone_provider):
            encode_failure = self._settle(h, session)
        self.assertEqual([frame.command for frame in encode_failure], [54033])
        self.assertEqual(self._decode(encode_failure, 54033), {"result": 2})
        self.assertEqual(h.plan._settings_store.snapshot(), before)
        self.assertEqual(h.plan._settings_store._path.read_bytes(), path_bytes)
        self.assertFalse(session.settled)

        with patch.object(
                h.plan._settings_store, "commit_role_transactions",
                side_effect=SettingsStoreError("settings-store-role-revision-conflict")):
            cas_failure = self._settle(h, session)
        self.assertEqual([frame.command for frame in cas_failure], [54033])
        self.assertEqual(self._decode(cas_failure, 54033), {"result": 2})
        self.assertEqual(h.plan._settings_store.snapshot(), before)
        self.assertEqual(h.plan._settings_store._path.read_bytes(), path_bytes)
        self.assertFalse(session.settled)

        success = self._settle(h, session)
        self.assertEqual([frame.command for frame in success], [44023, 54033])
        committed = h.plan._settings_store.snapshot()
        self.assertEqual(len(committed["role_transactions"]), len(before["role_transactions"]) + 1)
        replay = self._settle(h, session)
        self.assertEqual([frame.command for frame in replay], [44023, 54033])
        self.assertEqual(self._decode(replay, 44023), self._decode(success, 44023))
        self.assertEqual(h.plan._settings_store.snapshot(), committed)

    def test_active_session_blocks_menu_and_uses_bound_selection_snapshot(self):
        h = self._harness()
        self._dream_select(h, boss_id=80012, affixes=(9943, 9933), difficulty=1)
        self.assertEqual([frame.command for frame in self._enter(h, "dream_reconstruction")],
                         [54031, 54003, 54007])
        session = h.plan._battle_sessions.current()
        snapshot = session.selection_snapshot
        self.assertEqual(snapshot.affix_ids, (9943, 9933))
        before = h.plan._settings_store.snapshot()
        frames = self._rpc(h, 45104, {
            "id": 80012, "affix_index_list": [9934],
            "time_index_list": [], "diffculty_index": 7,
        })
        self.assertEqual(self._decode(frames, 45105), {"result": 2})
        self.assertEqual(h.plan._settings_store.snapshot(), before)
        endpoint = BattleEndpoint(h.plan._battle_sessions)
        peer = ("selection-snapshot", 1)
        h.plan._battle_sessions.ready(peer, _PLAYER_ID, session.battle_id)
        report = PrologueReport(session.battle_id, _PLAYER_ID, 1, 43_065, (1,), (1,), 0)
        h.plan._battle_sessions.accept_report(peer, report)
        settled = self._settle(h, session)
        provider = self._decode(settled, 45101)
        boss = next(row for row in provider["boss_list"] if row["id"] == 80012)
        self.assertEqual((boss["affix_index_list"], boss["diffculty_index"], boss["max_point"]),
                         ([9943, 9933], 1, 10000))
        self.assertIsNotNone(endpoint)

    def test_settlement_rejects_snapshot_detached_from_session_stage(self):
        h = self._harness()
        self._dream_select(h)
        self._enter(h, "dream_reconstruction")
        session, _acks = self._udp(h, outcome=1, elapsed_ms=43_065, stat_count=20)
        session.stage_id += 1
        frames = self._settle(h, session)
        self.assertEqual(self._decode(frames, 54033), {"result": 2})
        self.assertFalse(session.settled)

    def test_wrong_owner_malformed_report_conflict_and_cas_keep_state_retryable(self):
        h = self._harness()
        self._dream_select(h)
        self._enter(h, "dream_reconstruction")
        session = h.plan._battle_sessions.current()
        other_peer = ("other", 2)
        report = PrologueReport(session.battle_id, _PLAYER_ID, 1, 43_065, (1,), (1,), 0)
        h.plan._battle_sessions.ready(("owner", 1), _PLAYER_ID, session.battle_id)
        with self.assertRaisesRegex(BattleSessionError, "battle-peer-mismatch"):
            h.plan._battle_sessions.ready(other_peer, _PLAYER_ID, session.battle_id)
        with self.assertRaisesRegex(BattleSessionError, "battle-result-mismatch"):
            h.plan._battle_sessions.accept_report(other_peer, report)
        h.plan._battle_sessions.accept_report(("owner", 1), report)
        with self.assertRaisesRegex(BattleSessionError, "battle-result-conflict"):
            h.plan._battle_sessions.accept_report(("owner", 1), PrologueReport(
                session.battle_id, _PLAYER_ID, 3, 43_065, (1,), (1,), 0,
            ))
        before = h.plan._settings_store.snapshot()
        path_bytes = h.plan._settings_store._path.read_bytes()
        with patch.object(
                h.plan._settings_store, "commit_role_transactions",
                side_effect=SettingsStoreError("settings-store-role-revision-conflict")):
            failure = self._settle(h, session)
        self.assertEqual([frame.command for frame in failure], [54033])
        self.assertEqual(self._decode(failure, 54033), {"result": 2})
        self.assertEqual(h.plan._settings_store.snapshot(), before)
        self.assertEqual(h.plan._settings_store._path.read_bytes(), path_bytes)
        self.assertFalse(session.settled)
        retry = self._settle(h, session)
        self.assertEqual([frame.command for frame in retry], [45101, 54033])
        committed = h.plan._settings_store.snapshot()
        replay = self._settle(h, session)
        self.assertEqual([frame.command for frame in replay], [45101, 54033])
        self.assertEqual(self._decode(replay, 45101), self._decode(retry, 45101))
        self.assertEqual(self._decode(replay, 54033), self._decode(retry, 54033))
        self.assertEqual(h.plan._settings_store.snapshot(), committed)

    def test_cold_reopen_rebuilds_local_best_without_seed_import_or_inventory(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "weekly-cold.json"
        h = self._harness(directory, path=path)
        self._dream_select(h)
        self._enter(h, "dream_reconstruction")
        session, _acks = self._udp(h, outcome=1, elapsed_ms=43_065, stat_count=20)
        self._settle(h, session)
        committed = h.plan._settings_store.snapshot()
        h.plan._settings_store.close()

        reopened = self._harness(directory, path=path)
        settings = reopened.plan._settings_store.snapshot()
        overlays = {}
        _day, _days, balances, sources = reopened.plan._daily_sign_snapshot(
            reopened.plan._now(), settings, include_role_transactions=False,
        )
        reopened.plan._role_projection(
            reopened.plan._now(), settings, balances, sources,
            provider_overlays=overlays, provider_commands={45101, 45201},
        )
        self.assertEqual(settings, committed)
        self.assertEqual(overlays[45201]["mode"], 2)
        self.assertEqual(overlays[45201]["next_refresh_time"],
                         committed["role_transactions"][0]["timestamp"] + rules.LOCAL_MENU_WINDOW_SECONDS)
        row = next(row for row in overlays[45101]["boss_list"] if row["id"] == 80012)
        self.assertEqual(row["max_point"], 10000)
        self.assertEqual(row["affix_index_list"], [9943, 9933])
        self.assertEqual(balances, reopened.plan._base_balances)
        self.assertEqual(sources, reopened.plan._base_sources)

    def test_mythic_final_activity_entry_and_other_activity_boundaries(self):
        for tier in (1, 30):
            with self.subTest(tier=tier):
                h = self._harness(difficulty=tier, available_tiers=list(range(1, 31)))
                before = h.plan._settings_store.snapshot()
                before_bytes = h.plan._settings_store._path.read_bytes()
                balances = deepcopy(h.plan._base_balances)
                rejected = self._enter(h, "black_zone", black_dest=1, activity_id=106)
                self.assertEqual([frame.command for frame in rejected], [54031])
                self.assertEqual(self._decode(rejected, 54031), {"result": 2})
                self.assertIsNone(h.plan._battle_sessions.current())
                self.assertEqual(h.connection._state, "initialized")
                self.assertEqual(h.plan._settings_store.snapshot(), before)
                self.assertEqual(h.plan._settings_store._path.read_bytes(), before_bytes)
                entry = self._enter(h, "black_zone", black_dest=1, activity_id=105)
                self.assertEqual([frame.command for frame in entry], [54031, 54003, 54007])
                self.assertEqual(self._decode(entry, 54031), {"result": 0})
                session = h.plan._battle_sessions.current()
                self.assertIsNotNone(session)
                self.assertEqual((session.mode, session.wire_dest, session.stage_id),
                                 ("black_zone", 1, rules.BLACK_ZONE_RULES[tier]["stage_groups"][0][0]))
                self.assertEqual(self._decode(entry, 54007)["battle_start"]["battle_id"],
                                 session.battle_id)
                self.assertEqual(h.plan._settings_store.snapshot(), before)
                self.assertEqual(h.plan._settings_store._path.read_bytes(), before_bytes)
                self.assertEqual(h.plan._base_balances, balances)

        h = self._harness()
        self._dream_select(h)
        before = h.plan._settings_store.snapshot()
        before_bytes = h.plan._settings_store._path.read_bytes()
        rejected = self._enter(h, "dream_reconstruction", activity_id=105)
        self.assertEqual([frame.command for frame in rejected], [54031])
        self.assertEqual(self._decode(rejected, 54031), {"result": 2})
        self.assertIsNone(h.plan._battle_sessions.current())
        self.assertEqual(h.connection._state, "initialized")
        self.assertEqual(h.plan._settings_store.snapshot(), before)
        self.assertEqual(h.plan._settings_store._path.read_bytes(), before_bytes)

        common = {"type": 35, "dest": 1, "index": 0, "activity_id": True}
        with self.assertRaises(BattleSessionError):
            modes._validate_common(common, expected_type=35, expected_dest=1,
                                   expected_index=0, allowed_activity_ids=(0, 105))

    def test_entry_gate_requires_selected_black_tier_and_exact_dream_stage(self):
        h = self._harness(difficulty=25)
        bad_black = self._enter(h, "black_zone")
        self.assertEqual(self._decode(bad_black, 54031), {"result": 2})
        self.assertIsNone(h.plan._battle_sessions.current())

        self._dream_select(h)
        common = seizure._common_info()
        common.update({"type": 100, "dest": 3012309, "activity_id": 0,
                       "battle_times": 1, "index": 80011, "battle_vs": 305, "opts": []})
        frame = self._frame(h, 54030, "p54_pb.cs_54030", {
            "common_info": common, "is_restarted_battle": 0,
        })
        invalid_stage = battle_rpc.handle_battle_rpc(h.connection, frame)
        self.assertEqual(self._decode(invalid_stage, 54031), {"result": 2})
        self.assertIsNone(h.plan._battle_sessions.current())
        self.assertEqual(h.connection._state, "initialized")


if __name__ == "__main__":
    unittest.main()
