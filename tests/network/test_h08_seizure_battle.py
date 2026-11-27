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

from test_h08_seizure_reward_rpc import (
    _NOW,
    _RESET,
    _SCHEMA_PATH,
    _SeizureRewardRpcHarness,
    _values as _reward_values,
)
from test_h07_role_collection_rpc import _FakeBaseConnection
from v5_server.business import h07_chips_rules
from v5_server.business import h08_seizure_battle as battle_rpc
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import OwnAccountConnection
from v5_server.business.h07_settings_store import SettingsStoreError
from v5_server.business.h08_battle_session import (
    BattleSessionError,
    BattleSessions,
    MAX_SESSION_SECONDS,
)
from v5_server.network.battle_report import BattleReport, parse_battle_report
from v5_server.network.codec import Codec, CodecError
from v5_server.network.framing import ClientFrame


_PLAYER_ID = 223344
_HERO_ID = 1095
_CHANNEL_ID = 6
_SERVER_ID = 4
_BATTLE_UDP_PORT = 43127
_TEST_MIMIR_ID = min(
    chip_id for chip_id, row in h07_chips_rules.CHIPS.items() if row[0] == 1
)
_TEST_MIMIR_CHIP_ID = min(
    chip_id for chip_id, row in h07_chips_rules.CHIPS.items() if row[0] == 2
)
_TEST_HERO_CHIP_ID = next(
    chip_id for chip_id, row in sorted(h07_chips_rules.CHIPS.items())
    if row[0] == 3 and row[1] == _HERO_ID
)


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


def _report_body(battle_id: int, player_id: int, *, outcome: int = 1,
                 elapsed_ms: int = 120_000, wave_index: int | None = 19) -> bytes:
    nested = _field_varint(2, elapsed_ms)
    if wave_index is not None:
        nested += _field_bytes(14, _varint(42)) + _field_bytes(15, _varint(wave_index))
    return (
        _field_varint(1, battle_id)
        + _field_varint(2, player_id)
        + _field_varint(3, outcome)
        + _field_bytes(4, nested)
    )


def _common_info(stage_id: int = 3_070_120) -> dict:
    return {
        "type": 53,
        "dest": stage_id,
        "activity_id": 0,
        "cooperate_unique_skill_id": 0,
        "cooperate_unique_skill_level": 0,
        "hero_list": [{"hero_id": _HERO_ID, "hero_type": 1, "owner_id": _PLAYER_ID}],
        "mimir_info": [{
            "mimir_id": _TEST_MIMIR_ID,
            "chip_list": [_TEST_MIMIR_CHIP_ID],
            "hero_id": 0,
            "hero_chip_list": [],
        }],
    }


class _BattleHarness:
    def __init__(self, path: Path, codec: Codec, *, score: int = 4000,
                 stage_id: int = 3_070_120):
        values = _reward_values(now=_NOW, score=score, reset=_RESET)
        values[35011]["stage_id"] = stage_id
        # The small reward-RPC fixture intentionally omits unrelated account
        # providers. Supply only the owned hero's current battle dependencies
        # so entry exercises the real builder against coherent owned state.
        values[12009] = {"user_level": 1}
        values[13009] = {"equip_list": [
            {"equip_id": 9001, "prefab_id": 77, "hero_id": _HERO_ID},
        ]}
        values[46011] = {"servant_list": [
            {"uid": 7001, "id": 4001, "stage": 1, "is_locked": 0},
        ]}
        values[50001] = {
            "unlock_kernel_chip": [_TEST_MIMIR_ID],
            "unlock_secondary_chip": [_TEST_MIMIR_CHIP_ID],
            "unlock_hero_chip": [_TEST_HERO_CHIP_ID],
            "unlock_reviser_chip": [],
            "hero_chip_state": [{
                "hero_id": _HERO_ID, "secondary": [_TEST_HERO_CHIP_ID],
            }],
        }
        values[63005] = {
            "teams_info_list": [
                {"team_type": 11, "cont_teams": [{
                    "cont_id": 0,
                    "teams": [{
                        "team_index": 0,
                        "hero_list": [{
                            "hero_id": _HERO_ID, "hero_type": 1, "owner_id": 0,
                        }],
                        "cooperate_unique_skill_id": 0,
                        "mimir_info": {
                            "mimir_id": _TEST_MIMIR_ID,
                            "chip_list": [_TEST_MIMIR_CHIP_ID],
                            "hero_id": 0,
                        },
                    }],
                }]},
                {"team_type": 0, "cont_teams": [{"cont_id": 0, "teams": []}]},
            ],
            "chess_teams_info_list": [{"team_type": 101, "cont_teams": [], "data": {}}],
            "solo_challenge_teams_info_list": [
                {"team_type": 210, "cont_teams": [], "data": []},
            ],
            "formation_teams_info_list": [{
                "team_type": 9999,
                "cont_teams": [{"cont_id": 1, "teams": []}],
                "data": [{"cont_id": 1, "name": "Sibling", "tags": [2]}],
            }],
            "provider_extension": {"preserve": True},
        }
        self.seed_values = deepcopy(values)
        self.rpc = _SeizureRewardRpcHarness(path, codec, values)
        self.plan = self.rpc.plan
        self.connection = self.rpc.connection
        self.codec = codec
        self.connection._base._broker = SimpleNamespace(_config=SimpleNamespace(
            user_id=_PLAYER_ID, channel_id=_CHANNEL_ID, server_id=_SERVER_ID,
        ))
        self.plan._battle_udp_port = _BATTLE_UDP_PORT
        self.clock = [100.0]
        self._next_battle_id = 1_000_000
        self.plan._battle_sessions = BattleSessions(
            lambda owner: owner is self.connection and self.connection._state == "initialized",
            clock=lambda: self.clock[0],
            id_factory=self._issue_id,
        )

    def _issue_id(self) -> int:
        self._next_battle_id += 1
        return self._next_battle_id

    def frame(self, command: int, message: str, values: dict) -> ClientFrame:
        return ClientFrame(
            command,
            self.connection._last_request_index + 1,
            self.connection._highest_server_index,
            self.codec.encode(message, values),
            8,
        )

    def enter(self, common: dict | None = None, *, restarted: int = 0):
        request = {
            "common_info": _common_info() if common is None else common,
            "is_restarted_battle": restarted,
        }
        frame = self.frame(54030, "p54_pb.cs_54030", request)
        return battle_rpc.handle_battle_rpc(self.connection, frame)

    def result_request(self, battle_id: int):
        frame = self.frame(54032, "p54_pb.cs_54032", {"battle_id": battle_id})
        return battle_rpc.handle_battle_rpc(self.connection, frame)

    def attach_report(self, *, outcome: int = 1, elapsed_ms: int = 120_000,
                      wave_index: int = 19, peer: object = ("udp-test", 1)):
        session = self.plan._battle_sessions.current()
        if session is None:
            raise AssertionError("entry did not issue a battle session")
        self.plan._battle_sessions.ready(peer, _PLAYER_ID, session.battle_id)
        report = parse_battle_report(_report_body(
            session.battle_id, _PLAYER_ID, outcome=outcome,
            elapsed_ms=elapsed_ms, wave_index=wave_index,
        ))
        self.plan._battle_sessions.accept_report(peer, report)
        return session, report, peer


class SeizureBattleRpcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _harness(self, directory: tempfile.TemporaryDirectory, *, score: int = 4000,
                 stage_id: int = 3_070_120) -> _BattleHarness:
        harness = _BattleHarness(
            Path(directory.name) / "battle-settings.json", self.codec,
            score=score, stage_id=stage_id,
        )
        self.addCleanup(harness.plan._settings_store.close)
        return harness

    def _decode(self, message: str, frame) -> dict:
        return self.codec.decode(message, frame.body)

    def _enter(self, harness: _BattleHarness, common: dict | None = None,
               *, restarted: int = 0):
        return harness.enter(common, restarted=restarted)

    def _successful_entry(self, harness: _BattleHarness):
        frames = self._enter(harness)
        self.assertEqual([frame.command for frame in frames], [54031, 54003, 54007])
        self.assertTrue(all(frame.index == 1 for frame in frames))
        self.assertEqual([frame.server_index for frame in frames], [1, 2, 3])
        self.assertEqual(self._decode("p54_pb.sc_54031", frames[0]), {"result": 0})
        return frames

    def _success_result(self, harness: _BattleHarness, *, outcome: int = 1,
                        elapsed_ms: int = 120_000, wave_index: int = 19):
        entry = self._successful_entry(harness)
        session, report, peer = harness.attach_report(
            outcome=outcome, elapsed_ms=elapsed_ms, wave_index=wave_index,
        )
        frames = harness.result_request(session.battle_id)
        return entry, session, report, peer, frames

    def test_entry_reply_order_indices_and_real_codec_without_persisting(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)
        seed_before = deepcopy(harness.plan._seed)
        settings_before = harness.plan._settings_store.snapshot()

        frames = self._successful_entry(harness)
        player_info = self._decode("p54_pb.sc_54003", frames[1])["player_info"]
        self.assertEqual(player_info["player_id"], _PLAYER_ID)
        player_battle_info = player_info["player_battle_info"]
        self.assertEqual(player_battle_info["channel"], _CHANNEL_ID)
        self.assertEqual(player_battle_info["server"], _SERVER_ID)
        self.assertEqual(
            [row["hero_base_info"]["id"] for row in player_battle_info["hero_list"]],
            [_HERO_ID],
        )
        battle_start = self._decode("p54_pb.sc_54007", frames[2])["battle_start"]
        session = harness.plan._battle_sessions.current()
        self.assertIsNotNone(session)
        self.assertEqual(battle_start, {
            "result": 0,
            "battle_id": session.battle_id,
            "battle_server_ip": "127.0.0.1",
            "battle_server_port": str(_BATTLE_UDP_PORT),
        })
        self.assertEqual(session.stage_id, 3_070_120)
        self.assertEqual(session.hero_ids, (_HERO_ID,))
        self.assertEqual(harness.plan._settings_store.snapshot(), settings_before)
        self.assertEqual(settings_before["revision"], 0)
        self.assertEqual(settings_before["role_transactions"], [])
        self.assertEqual(harness.plan._seed, seed_before)
        self.assertEqual(harness.connection._state, "initialized")

    def test_changed_entry_persists_only_selected_team_and_cold_replay_is_idempotent(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)
        path = harness.plan._settings_store._path
        seed_before = deepcopy(harness.plan._seed)
        provider_before = deepcopy(harness.seed_values[63005])
        mimir_state_before = deepcopy(harness.seed_values[50001])
        changed = _common_info()
        changed["mimir_info"] = [{
            "mimir_id": _TEST_MIMIR_ID, "chip_list": [_TEST_HERO_CHIP_ID],
            "hero_id": 0, "hero_chip_list": [],
        }]

        first = self._enter(harness, changed)

        self.assertEqual([frame.command for frame in first], [54031, 54003, 54007])
        self.assertIsNotNone(harness.plan._battle_sessions.current())
        committed = harness.plan._settings_store.snapshot()
        committed_bytes = path.read_bytes()
        self.assertEqual(committed["revision"], 1)
        self.assertEqual(len(committed["role_transactions"]), 1)
        transaction = committed["role_transactions"][0]
        self.assertEqual(transaction["kind"], "formation_battle")
        self.assertEqual(transaction["target_id"], 3_070_120)
        self.assertEqual(transaction["request"]["team_type"], 11)
        self.assertEqual(transaction["request"]["cont_team"]["cont_id"], 0)
        saved_team = transaction["request"]["cont_team"]["teams"][0]
        self.assertEqual(saved_team["team_index"], 0)
        self.assertEqual(saved_team["hero_list"], [{
            "hero_id": _HERO_ID, "hero_type": 1, "owner_id": 0,
        }])
        self.assertEqual(saved_team["mimir_info"]["mimir_id"], _TEST_MIMIR_ID)
        self.assertEqual(saved_team["mimir_info"]["chip_list"], [])
        self.assertEqual(harness.plan._seed, seed_before)

        projected = battle_rpc._projection(
            harness.plan, committed, harness.plan._now(),
        )[63005]
        self.assertEqual(projected["teams_info_list"][0]["cont_teams"][0]["teams"][0],
                         saved_team)
        self.assertEqual(projected["teams_info_list"][1], provider_before["teams_info_list"][1])
        for field in ("chess_teams_info_list", "solo_challenge_teams_info_list",
                      "formation_teams_info_list", "provider_extension"):
            self.assertEqual(projected[field], provider_before[field])
        self.assertEqual(harness.seed_values[50001], mimir_state_before)

        retry_entry = self._enter(harness, changed)
        self.assertEqual([frame.command for frame in retry_entry], [54031, 54003, 54007])
        self.assertEqual(harness.plan._settings_store.snapshot(), committed)
        self.assertEqual(path.read_bytes(), committed_bytes)

        harness.plan._settings_store.close()
        reopened = _SeizureRewardRpcHarness(path, self.codec, deepcopy(harness.seed_values))
        self.addCleanup(reopened.plan._settings_store.close)
        cold = battle_rpc._projection(
            reopened.plan, reopened.plan._settings_store.snapshot(), reopened.plan._now(),
        )[63005]
        self.assertEqual(cold, projected)

    def test_54032_before_udp_report_fails_without_persisting_or_disconnect(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)
        self._successful_entry(harness)
        session = harness.plan._battle_sessions.current()
        before_state = harness.plan._settings_store.snapshot()
        before_bytes = harness.plan._settings_store._path.read_bytes()

        frames = harness.result_request(session.battle_id)

        self.assertEqual([frame.command for frame in frames], [54033])
        self.assertEqual(frames[0].index, 2)
        response = self._decode("p54_pb.sc_54033", frames[0])
        self.assertEqual(response, {"result": 2})
        self.assertIsNone(session.report)
        self.assertFalse(session.settled)
        self.assertEqual(harness.plan._settings_store.snapshot(), before_state)
        self.assertEqual(harness.plan._settings_store._path.read_bytes(), before_bytes)
        self.assertEqual(harness.connection._state, "initialized")

    def test_wrong_owner_battle_id_and_conflicting_report_are_rejected(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)
        self._successful_entry(harness)
        session, report, peer = harness.attach_report()
        before_state = harness.plan._settings_store.snapshot()
        before_bytes = harness.plan._settings_store._path.read_bytes()

        other_connection = OwnAccountConnection(
            harness.plan, _FakeBaseConnection(), "game",
        )
        other_connection._state = "initialized"
        other_frame = ClientFrame(
            54032, 1, 0,
            self.codec.encode("p54_pb.cs_54032", {"battle_id": session.battle_id}),
            8,
        )
        wrong_owner = battle_rpc.handle_battle_rpc(other_connection, other_frame)
        self.assertEqual([frame.command for frame in wrong_owner], [54033])
        self.assertEqual(self._decode("p54_pb.sc_54033", wrong_owner[0]), {"result": 2})

        wrong_id = harness.result_request(session.battle_id + 1)
        self.assertEqual([frame.command for frame in wrong_id], [54033])
        self.assertEqual(self._decode("p54_pb.sc_54033", wrong_id[0]), {"result": 2})

        conflict = BattleReport(
            report.battle_id, report.player_id, 3, report.elapsed_ms,
            report.seizure_wave_index,
        )
        with self.assertRaisesRegex(BattleSessionError, "battle-result-conflict"):
            harness.plan._battle_sessions.accept_report(peer, conflict)
        self.assertIs(session.report, report)
        self.assertFalse(session.settled)
        self.assertEqual(harness.plan._settings_store.snapshot(), before_state)
        self.assertEqual(harness.plan._settings_store._path.read_bytes(), before_bytes)
        self.assertEqual(harness.connection._state, "initialized")

    def test_accepted_report_settles_high_delta_and_retry_replays_same_body(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary, score=4000)
        _entry, session, _report, _peer, frames = self._success_result(harness)

        self.assertEqual([frame.command for frame in frames], [35013, 54033])
        self.assertEqual([frame.index for frame in frames], [2, 2])
        self.assertEqual([frame.server_index for frame in frames], [4, 5])
        score = self._decode("p35_pb.sc_35013", frames[0])
        self.assertEqual(score, {
            "is_valid": True, "score": 5700,
            "today_max_score": 5700, "sum_score": 5700,
        })
        reply = self._decode("p54_pb.sc_54033", frames[1])
        self.assertEqual(reply["result"], 0)
        battle_result = reply["battle_result"]
        self.assertEqual(battle_result["battle_id"], session.battle_id)
        self.assertEqual(battle_result["result"], 1)
        self.assertEqual(battle_result["dest"], 3_070_120)
        self.assertEqual(battle_result["clear_times"], 1)
        self.assertEqual(battle_result["target_times"], 1)
        self.assertEqual(battle_result["use_seconds"], 120)
        self.assertEqual(battle_result["hero_id_list"], [_HERO_ID])
        self.assertEqual(len(battle_result.get("all_drop_list", [])), 1)
        self.assertEqual(battle_result["all_drop_list"][0]["battle_times"], 1)
        self.assertEqual(battle_result["all_drop_list"][0].get("gain_list", []), [])
        self.assertTrue(session.settled)

        committed = harness.plan._settings_store.snapshot()
        committed_bytes = harness.plan._settings_store._path.read_bytes()
        self.assertEqual(committed["revision"], 1)
        self.assertEqual(len(committed["role_transactions"]), 1)
        self.assertEqual(committed["role_transactions"][0]["kind"],
                         "seizure_battle_result")

        retry = harness.result_request(session.battle_id)
        self.assertEqual([frame.command for frame in retry], [35013, 54033])
        self.assertEqual([frame.index for frame in retry], [3, 3])
        first_semantics = (
            self._decode("p35_pb.sc_35013", frames[0]),
            self._decode("p54_pb.sc_54033", frames[1]),
        )
        retry_semantics = (
            self._decode("p35_pb.sc_35013", retry[0]),
            self._decode("p54_pb.sc_54033", retry[1]),
        )
        self.assertEqual(retry_semantics, first_semantics)
        self.assertEqual(harness.plan._settings_store.snapshot(), committed)
        self.assertEqual(harness.plan._settings_store._path.read_bytes(), committed_bytes)
        self.assertEqual(harness.connection._state, "initialized")

    def test_partial_outcome_three_reports_failure_without_clear(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary, score=6000)
        _entry, session, _report, _peer, frames = self._success_result(
            harness, outcome=3, elapsed_ms=41_000, wave_index=8,
        )

        self.assertEqual([frame.command for frame in frames], [35013, 54033])
        score = self._decode("p35_pb.sc_35013", frames[0])
        self.assertEqual(score, {
            "is_valid": True, "score": 2400,
            "today_max_score": 6000, "sum_score": 6000,
        })
        battle_result = self._decode("p54_pb.sc_54033", frames[1])["battle_result"]
        self.assertEqual(battle_result["result"], 2)
        self.assertEqual(battle_result["clear_times"], 0)
        self.assertEqual(battle_result["use_seconds"], 41)
        self.assertEqual(battle_result["battle_id"], session.battle_id)
        self.assertTrue(session.settled)

    def test_cold_ledger_replay_restores_score_and_reward_claim(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)
        path = harness.plan._settings_store._path
        _entry, session, _report, _peer, score_frames = self._success_result(harness)
        self.assertEqual(self._decode("p35_pb.sc_35013", score_frames[0])["sum_score"], 5700)
        claim_frames = harness.rpc.request([10001])
        self.assertEqual([frame.command for frame in claim_frames], [17023, 35011, 35015])
        self.assertEqual(self._decode("p17_pb.sc_17023", claim_frames[0]), {
            "normal_items": [{"id": 2, "num": 12000}, {"id": 40504, "num": 44}],
        })
        provider = self._decode("p35_pb.sc_35011", claim_frames[1])
        self.assertEqual(provider["sum_score"], 5700)
        self.assertEqual(provider["got_reward_id_list"], [10001])
        self.assertEqual(self._decode("p35_pb.sc_35015", claim_frames[2]), {
            "result": 0,
            "reward_list": [{"id": 2, "num": 2000}, {"id": 40504, "num": 4}],
        })
        committed = harness.plan._settings_store.snapshot()
        committed_bytes = path.read_bytes()
        self.assertEqual(committed["revision"], 2)
        self.assertEqual(
            [row["kind"] for row in committed["role_transactions"]],
            ["seizure_battle_result", "seizure_reward"],
        )
        harness.plan._settings_store.close()

        reopened_values = _reward_values(now=_NOW, score=4000, reset=_RESET)
        reopened_values[35011]["stage_id"] = 3_070_120
        reopened = _SeizureRewardRpcHarness(path, self.codec, reopened_values)
        self.addCleanup(reopened.plan._settings_store.close)
        settings = reopened.plan._settings_store.snapshot()
        overlays = {}
        _day, _days, balances, sources = reopened.plan._daily_sign_snapshot(
            _NOW, settings, include_role_transactions=False,
        )
        _own, balances, sources, rewards = reopened.plan._role_projection(
            _NOW, settings, balances, sources,
            provider_overlays=overlays, provider_commands={35011},
        )
        self.assertEqual(settings, committed)
        self.assertEqual(path.read_bytes(), committed_bytes)
        self.assertEqual(overlays[35011]["today_max_score"], 5700)
        self.assertEqual(overlays[35011]["sum_score"], 5700)
        self.assertEqual(overlays[35011]["got_reward_id_list"], [10001])
        self.assertEqual(balances, {2: 12000, 47: 100, 40504: 44})
        self.assertEqual(sources, reopened.plan._base_sources)
        self.assertEqual(rewards, [[], [{"id": 2, "num": 2000}, {"id": 40504, "num": 4}]])

    def test_invalid_or_unowned_stage_does_not_issue_a_session(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)
        before = harness.plan._settings_store.snapshot()
        before_bytes = harness.plan._settings_store._path.read_bytes()

        mismatch = self._enter(harness, _common_info(3_070_121))
        self.assertEqual([frame.command for frame in mismatch], [54031])
        self.assertEqual(self._decode("p54_pb.sc_54031", mismatch[0]), {"result": 2})
        self.assertIsNone(harness.plan._battle_sessions.current())

        invalid_entry = self._enter(harness, restarted=1)
        self.assertEqual([frame.command for frame in invalid_entry], [54031])
        self.assertEqual(self._decode("p54_pb.sc_54031", invalid_entry[0]), {"result": 2})
        self.assertIsNone(harness.plan._battle_sessions.current())

        unsupported_temporary = tempfile.TemporaryDirectory()
        self.addCleanup(unsupported_temporary.cleanup)
        unsupported = self._harness(unsupported_temporary, stage_id=3_070_999)
        unsupported_before = unsupported.plan._settings_store.snapshot()
        unsupported_path = unsupported.plan._settings_store._path
        unsupported_bytes = unsupported_path.read_bytes()
        no_owned_stage = self._enter(unsupported, _common_info(3_070_999))
        self.assertEqual([frame.command for frame in no_owned_stage], [54031])
        self.assertEqual(self._decode("p54_pb.sc_54031", no_owned_stage[0]), {"result": 2})
        self.assertIsNone(unsupported.plan._battle_sessions.current())
        self.assertEqual(unsupported.plan._settings_store.snapshot(), unsupported_before)
        self.assertEqual(unsupported_path.read_bytes(), unsupported_bytes)

        self.assertEqual(harness.plan._settings_store.snapshot(), before)
        self.assertEqual(harness.plan._settings_store._path.read_bytes(), before_bytes)
        self.assertEqual(harness.connection._state, "initialized")

    def test_entry_rejects_missing_formation_provider_without_persisting(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)
        path = harness.plan._settings_store._path
        before_state = harness.plan._settings_store.snapshot()
        before_bytes = path.read_bytes()
        harness.plan._seed["records"] = [
            row for row in harness.plan._seed["records"] if row["command"] != 63005
        ]

        frames = self._enter(harness)

        self.assertEqual([frame.command for frame in frames], [54031])
        self.assertEqual(self._decode("p54_pb.sc_54031", frames[0]), {"result": 2})
        self.assertIsNone(harness.plan._battle_sessions.current())
        self.assertEqual(harness.plan._settings_store.snapshot(), before_state)
        self.assertEqual(path.read_bytes(), before_bytes)
        self.assertEqual(harness.connection._state, "initialized")

    def test_changed_entry_failures_do_not_persist_or_leave_a_session(self):
        changed = _common_info()
        changed["mimir_info"] = [{
            "mimir_id": _TEST_MIMIR_ID, "chip_list": [_TEST_HERO_CHIP_ID],
            "hero_id": 0, "hero_chip_list": [],
        }]
        cases = ("ownership", "codec", "cas")
        for failure in cases:
            with self.subTest(failure=failure):
                temporary = tempfile.TemporaryDirectory()
                self.addCleanup(temporary.cleanup)
                harness = self._harness(temporary)
                path = harness.plan._settings_store._path
                before_state = harness.plan._settings_store.snapshot()
                before_bytes = path.read_bytes()

                if failure == "ownership":
                    invalid = deepcopy(changed)
                    invalid["hero_list"][0]["hero_id"] = _HERO_ID + 1
                    frames = self._enter(harness, invalid)
                elif failure == "codec":
                    original_encode = harness.plan._codec.encode

                    def fail_entry_response(message, values):
                        if message == "p54_pb.sc_54007":
                            raise CodecError("test-battle-entry-encode-failure")
                        return original_encode(message, values)

                    with patch.object(harness.plan._codec, "encode",
                                      side_effect=fail_entry_response):
                        frames = self._enter(harness, changed)
                else:
                    with patch.object(
                        harness.plan._settings_store, "commit_role_transaction",
                        side_effect=SettingsStoreError("settings-store-role-revision-conflict"),
                    ):
                        frames = self._enter(harness, changed)

                self.assertEqual([frame.command for frame in frames], [54031])
                self.assertEqual(self._decode("p54_pb.sc_54031", frames[0]), {"result": 2})
                self.assertIsNone(harness.plan._battle_sessions.current())
                self.assertEqual(harness.plan._settings_store.snapshot(), before_state)
                self.assertEqual(path.read_bytes(), before_bytes)
                self.assertEqual(harness.connection._state, "initialized")

    def test_codec_and_revision_cas_failures_do_not_save_score(self):
        for failure in ("codec", "cas"):
            with self.subTest(failure=failure):
                temporary = tempfile.TemporaryDirectory()
                self.addCleanup(temporary.cleanup)
                harness = self._harness(temporary)
                self._successful_entry(harness)
                session, _report, _peer = harness.attach_report()
                path = harness.plan._settings_store._path
                before_state = harness.plan._settings_store.snapshot()
                before_bytes = path.read_bytes()

                if failure == "codec":
                    original_encode = harness.plan._codec.encode

                    def fail_score_response(message, values):
                        if message == "p35_pb.sc_35013":
                            raise CodecError("test-score-response-encode-failure")
                        return original_encode(message, values)

                    with patch.object(harness.plan._codec, "encode",
                                      side_effect=fail_score_response):
                        frames = harness.result_request(session.battle_id)
                else:
                    with patch.object(
                        harness.plan._settings_store, "commit_role_transactions",
                        side_effect=SettingsStoreError("settings-store-role-revision-conflict"),
                    ):
                        frames = harness.result_request(session.battle_id)

                self.assertEqual([frame.command for frame in frames], [54033])
                self.assertEqual(self._decode("p54_pb.sc_54033", frames[0]), {"result": 2})
                self.assertEqual(harness.plan._settings_store.snapshot(), before_state)
                self.assertEqual(path.read_bytes(), before_bytes)
                self.assertFalse(session.settled)
                self.assertIsNotNone(session.report)
                self.assertEqual(harness.connection._state, "initialized")

    def test_commit_stays_successful_if_session_expires_after_atomic_save(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)
        self._successful_entry(harness)
        session, _report, _peer = harness.attach_report()
        original_save = harness.plan._save_setting

        def save_then_expire(*args, **kwargs):
            result = original_save(*args, **kwargs)
            harness.clock[0] = session.started_at + MAX_SESSION_SECONDS + 1
            return result

        with patch.object(harness.plan, "_save_setting", side_effect=save_then_expire):
            frames = harness.result_request(session.battle_id)

        self.assertEqual([frame.command for frame in frames], [35013, 54033])
        self.assertEqual(self._decode("p54_pb.sc_54033", frames[1])["result"], 0)
        self.assertTrue(session.settled)
        self.assertEqual(harness.plan._settings_store.snapshot()["revision"], 1)
        self.assertIsNone(harness.plan._battle_sessions.current())


class BattleSessionLifecycleTests(unittest.TestCase):
    def test_expiry_new_entry_invalidation_and_owner_logout(self):
        clock = [20.0]
        owner_state = {"active": True}
        owner = object()
        next_id = iter((101, 102, 103))
        sessions = BattleSessions(
            lambda candidate: candidate is owner and owner_state["active"],
            clock=lambda: clock[0], id_factory=lambda: next(next_id),
        )

        first = sessions.issue(owner, _PLAYER_ID)
        self.assertIs(sessions.current(), first)
        replacement = sessions.issue(owner, _PLAYER_ID)
        self.assertIs(sessions.current(), replacement)
        with self.assertRaisesRegex(BattleSessionError, "battle-session-mismatch"):
            sessions.owned(owner, first.battle_id)

        clock[0] = replacement.started_at + MAX_SESSION_SECONDS
        self.assertIs(sessions.current(), replacement)
        clock[0] += 0.001
        self.assertIsNone(sessions.current())

        clock[0] += 1
        logged_out = sessions.issue(owner, _PLAYER_ID)
        owner_state["active"] = False
        self.assertIsNone(sessions.current())
        with self.assertRaisesRegex(BattleSessionError, "battle-session-mismatch"):
            sessions.owned(owner, logged_out.battle_id)

    def test_wrong_ready_identity_peer_and_conflicting_or_unsettled_session(self):
        clock = [30.0]
        owner = object()
        sessions = BattleSessions(lambda candidate: candidate is owner,
                                  clock=lambda: clock[0], id_factory=lambda: 404)
        session = sessions.issue(owner, _PLAYER_ID)
        with self.assertRaisesRegex(BattleSessionError, "battle-ready-mismatch"):
            sessions.ready(("peer", 1), _PLAYER_ID + 1, session.battle_id)
        with self.assertRaisesRegex(BattleSessionError, "battle-ready-mismatch"):
            sessions.ready(("peer", 1), _PLAYER_ID, session.battle_id + 1)

        peer = ("peer", 1)
        self.assertTrue(sessions.ready(peer, _PLAYER_ID, session.battle_id))
        self.assertFalse(sessions.ready(peer, _PLAYER_ID, session.battle_id))
        with self.assertRaisesRegex(BattleSessionError, "battle-peer-mismatch"):
            sessions.ready(("other-peer", 2), _PLAYER_ID, session.battle_id)

        report = BattleReport(session.battle_id, _PLAYER_ID, 1, 41_000, 8)
        self.assertIs(sessions.accept_report(peer, report), session)
        self.assertIs(sessions.accept_report(peer, report), session)
        with self.assertRaisesRegex(BattleSessionError, "battle-result-conflict"):
            sessions.accept_report(peer, BattleReport(
                session.battle_id, _PLAYER_ID, 3, 41_000, 8,
            ))
        with self.assertRaisesRegex(BattleSessionError, "battle-already-active"):
            sessions.issue(owner, _PLAYER_ID)
        self.assertIs(session.report, report)
        self.assertFalse(session.settled)
