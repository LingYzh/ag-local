"""Focused transport checks for the SQL-backed teaching battle route.

These checks use disposable local SQL fixtures and synthetic bounded battle
reports. They do not start the game client or a service.
"""
from copy import deepcopy
from datetime import datetime, timezone
from itertools import count
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from v5_server.business import h08_hero_trial as hero_trial
from v5_server.business import h08_seizure_battle as seizure_battle
from v5_server.business import h09_teaching_adapter as teaching_adapter
from v5_server.business import h09_teaching_battle as teaching_battle
from v5_server.business import h09_teaching_data as teaching_data
from v5_server.business import h09_teaching_progress as teaching_progress
from v5_server.business.h08_battle_session import BattleSessionError, BattleSessions
from v5_server.network.battle_endpoint import BattleEndpoint
from v5_server.network.battle_report import ModeReport, PrologueReport
from v5_server.network.battle_wire import AppFrame


_NOW = int(datetime(2026, 11, 18, 22, 0, tzinfo=timezone.utc).timestamp())


def _varint(value):
    output = bytearray()
    while value >= 0x80:
        output.append((value & 0x7F) | 0x80)
        value >>= 7
    output.append(value)
    return bytes(output)


def _varint_field(number, value):
    return _varint(number << 3) + _varint(value)


def _bytes_field(number, value):
    return _varint((number << 3) | 2) + _varint(len(value)) + value


def _entry_request(stage_id):
    stage = teaching_data.get_stage(stage_id)
    refs = sorted(stage["npc_refs"], key=lambda row: row["slot"])
    return {
        "common_info": {
            "type": stage["type"],
            "dest": stage_id,
            "activity_id": 0,
            "battle_times": 1,
            "index": 0,
            "battle_vs": 305,
            "cooperate_unique_skill_id": stage["native"].get("combo_skill_id", 0),
            "cooperate_unique_skill_level": 1,
            "hero_list": [
                {"hero_id": row["standard_system_id"], "hero_type": 2,
                 "owner_id": 0}
                for row in refs
            ],
            "mimir_info": [{"mimir_id": 0, "hero_id": 0}],
            "opts": [],
        },
        "is_restarted_battle": 0,
    }


def _report_body(session, *, outcome, elapsed_ms=2_100):
    nested = (_varint_field(2, elapsed_ms) + _varint_field(3, 0)
              + _bytes_field(14, _varint(93))
              + _bytes_field(15, _varint(100))
              + _varint_field(9, 0) + _varint_field(11, 0))
    return (_varint_field(1, session.battle_id)
            + _varint_field(2, session.player_id)
            + _varint_field(3, outcome)
            + _bytes_field(4, nested))


class TeachingTransportTests(TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="teaching-transport-")
        self.addCleanup(self.temp.cleanup)
        from tests.network.test_h09_fresh_core_sql import _core_factory_namespace
        from tests.network.test_h09_newbie_v3_sql import _ModernSqlFixture

        output_dir = Path(self.temp.name) / "core"
        output_dir.mkdir()
        namespace = _core_factory_namespace(output_dir, _NOW)
        self.addCleanup(setattr, namespace["auth"], "NOW", namespace["previous_auth_now"])
        self.fx = _ModernSqlFixture(namespace, skip=True)
        self.addCleanup(self.fx.close)
        self.fx.open()

        self.sessions = BattleSessions(
            lambda owner: owner is self.fx.game,
            id_factory=lambda: next(self._battle_ids),
        )
        self._battle_ids = count(2**40)
        self.fx.plan._battle_sessions = self.sessions
        self.fx.plan._battle_udp_port = 32101
        self.events = []
        self.endpoint = BattleEndpoint(
            self.sessions,
            event=lambda name, **values: self.events.append((name, values)),
        )

    def test_teaching_session_and_udp_use_mode_report(self):
        with self.assertRaisesRegex(BattleSessionError, "battle-stage-invalid"):
            self.sessions.issue(self.fx.game, 123, stage_id=9, mode="teaching",
                                selection_snapshot={})
        with self.assertRaisesRegex(BattleSessionError, "battle-selection-required"):
            self.sessions.issue(self.fx.game, 123, stage_id=4020007, mode="teaching")

        session = self.sessions.issue(
            self.fx.game, self.fx.game._base._broker._config.user_id, stage_id=4020007,
            mode="teaching", selection_snapshot={},
        )
        peer_key = (("127.0.0.1", 32102), 0x1234)
        peer = SimpleNamespace(ready=False)
        ready_body = (_varint_field(1, session.player_id)
                      + _varint_field(2, session.battle_id))
        self.endpoint._application(peer_key, peer, AppFrame(1, 130, ready_body, 1))
        self.endpoint._application(
            peer_key, peer,
            AppFrame(1, 132, _report_body(session, outcome=3), 2),
        )

        self.assertTrue(peer.ready)
        self.assertIs(type(session.report), ModeReport)
        self.assertEqual(session.report.outcome, 3)
        self.assertIn(("battle_result_received", {
            "code": "teaching-report-accepted", "outcome": 3,
        }), self.events)

    def test_new_member_is_reserved_before_generic_battle_entry(self):
        marker = object()
        request = _entry_request(4020007)
        with patch.object(teaching_battle, "enter", return_value=marker) as enter:
            result = seizure_battle._enter(None, None, request, self.sessions)
        self.assertIs(result, marker)
        enter.assert_called_once_with(None, None, request, self.sessions)

    def test_legacy_4031170_first_clear_stays_original_and_repeat_uses_teaching(self):
        request = _entry_request(hero_trial.STAGE)
        first_response, first_frames, _ = self.fx.call(54030, request)
        self.assertEqual(first_response["result"], 0)
        session = self.sessions.current()
        self.assertEqual(session.mode, "hero_trial")
        player_frame = next(row for row in first_frames if row.command == 54003)
        player = self.fx.plan._codec.decode("p54_pb.sc_54003", player_frame.body)
        skills = player["player_info"]["player_battle_info"]["hero_list"][0][
            "hero_base_info"]["skill"]
        self.assertEqual([row["skill_level"] for row in skills], [35, 35, 35, 35, 35, 1])

        peer_key = ("legacy-first-clear", session.battle_id)
        self.sessions.ready(peer_key, session.player_id, session.battle_id)
        self.sessions.accept_report(peer_key, PrologueReport(
            session.battle_id, session.player_id, 1, 2_100, (1,), (1,), 0,
        ))
        first_result, _, _ = self.fx.call(54032, {"battle_id": session.battle_id})
        self.assertEqual(first_result["battle_result"]["all_drop_list"][0]["gain_list"],
                         list(hero_trial.REWARDS))

        before_repeat = self.fx.state_summary()
        repeat_response, repeat_frames, _ = self.fx.call(54030, request)
        self.assertEqual(repeat_response["result"], 0)
        self.assertEqual(self.fx.state_summary(), before_repeat,
                         "entry must remain transient")
        session = self.sessions.current()
        self.assertEqual(session.mode, "teaching")
        repeated_player = self.fx.plan._codec.decode(
            "p54_pb.sc_54003",
            next(row for row in repeat_frames if row.command == 54003).body,
        )
        repeated_skills = repeated_player["player_info"]["player_battle_info"][
            "hero_list"][0]["hero_base_info"]["skill"]
        self.assertEqual([row["skill_level"] for row in repeated_skills],
                         [35, 35, 35, 35, 35, 1])

        before_loss = self.fx.state_summary()
        peer_key = (("127.0.0.1", 32103), 0x5678)
        peer = SimpleNamespace(ready=False)
        ready_body = (_varint_field(1, session.player_id)
                      + _varint_field(2, session.battle_id))
        self.endpoint._application(peer_key, peer, AppFrame(1, 130, ready_body, 3))
        self.endpoint._application(
            peer_key, peer,
            AppFrame(1, 132, _report_body(session, outcome=3), 4),
        )
        loss_result, _, _ = self.fx.call(54032, {"battle_id": session.battle_id})
        result = loss_result["battle_result"]
        self.assertEqual((result["result"], result["dest"], result["clear_times"]),
                         (3, hero_trial.STAGE, 0))
        self.assertEqual(result["all_drop_list"][0]["battle_times"], 1)
        self.assertEqual(result["all_drop_list"][0].get("gain_list", []), [])
        self.assertEqual(result["all_drop_list"][0].get("extra_list", []), [])
        self.assertEqual(self.fx.state_summary(), before_loss,
                         "repeat loss must not persist an entry or result")

    def test_unknown_legacy_progress_cannot_be_admitted_as_zero(self):
        plan = SimpleNamespace(
            _sqlite_runtime=object(),
            _settings_store=SimpleNamespace(snapshot=lambda: {}),
            _now=lambda: _NOW,
        )
        connection = SimpleNamespace(_plan=plan)
        marker = object()
        with patch.object(teaching_adapter, "observe", return_value={"values": {}}), \
                patch.object(seizure_battle, "_failure", return_value=marker), \
                patch.object(hero_trial, "validate_entry_state") as validate, \
                patch.object(teaching_battle, "enter") as enter:
            result = seizure_battle._enter_hero_trial(
                connection, object(), _entry_request(hero_trial.STAGE), object(),
            )
        self.assertIs(result, marker)
        validate.assert_not_called()
        enter.assert_not_called()

    def test_initialization_replaces_progress_and_missing_legacy_is_skipped(self):
        commands = [frame.command for frame in self.fx.init_frames]
        for command in (47001, 47003):
            self.assertEqual(commands.count(command), 1)
        settings = self.fx.plan._settings_store.snapshot()
        now = self.fx.plan._settings_store.runtime.projection_time(self.fx.plan._now())
        expected = teaching_adapter.initialization_notifications(
            self.fx.plan, settings, now,
        )
        for command, message, values in expected:
            frame = next(row for row in self.fx.init_frames if row.command == command)
            self.assertEqual(self.fx.plan._codec.decode(message, frame.body), values)

        with patch.object(teaching_adapter, "initialization_notifications", return_value=[]):
            frames, _ = self.fx.game._prepare_initialization_frames(self.fx.plan._now())
        self.assertFalse({47001, 47003} & {frame.command for frame in frames})

        runtime = SimpleNamespace(
            role_state={"gear_projectors": {}},
            projection_time=lambda value: value,
        )
        unknown_plan = SimpleNamespace(
            _sqlite_runtime=runtime,
            _role_replay_values=lambda settings, now: {},
        )
        self.assertEqual(teaching_adapter.initialization_notifications(
            unknown_plan, {}, _NOW,
        ), [], "missing inherited providers stay omitted")


if __name__ == "__main__":
    import unittest

    unittest.main()
