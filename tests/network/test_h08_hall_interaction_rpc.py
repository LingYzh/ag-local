from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = ROOT / "tests" / "network"
for _path in (ROOT, NETWORK_TESTS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from test_h07_task_reward_rpc import _TaskRewardPlan, _row
from test_h08_profile import _profile_provider
from v5_server.business import h07_role_transactions as role_transactions
from v5_server.business.h06_session import SCHEMA_SHA256, SessionBroker, SessionConfig
from v5_server.business.h07_account_snapshot import OwnAccountConnection, OwnAccountPlan
from v5_server.business.h07_initialization import InitializationPlan
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame


_SCHEMA_PATH = (
    ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
)
_ZONE = timezone(timedelta(hours=8))
_DAY_ONE = int(datetime(2026, 10, 25, 5, 1, tzinfo=_ZONE).timestamp())
_DAY_TWO = _DAY_ONE + 24 * 60 * 60
_PROFILE = _profile_provider(_DAY_ONE)
_PROFILE["sticker_show_info"] = [{
    "page_id": 50601,
    "foreground": 50801,
    "sticker_display_info": [{
        "sticker_id": 50701,
        "location_x": 17,
        "location_y": 29,
        "scale": 100,
        "layer": 1,
        "rotate": 0,
    }],
}]


def _values(*, progress: int = 0, flag: int = 0, expiry: int = 0,
            include_task: bool = True):
    values = _values_base()
    values[10503] = {
        "timestamp": _DAY_ONE,
        "next_weekly_refresh_time": _DAY_TWO + 100000,
    }
    values[28001]["assignment_list"] = (
        [_row(6013, progress, flag=flag, expiry=expiry)] if include_task else []
    )
    values[32009] = deepcopy(_PROFILE)
    return values


def _values_base():
    # Keep the role/account seed shape used by the neighboring task RPC tests.
    from test_h07_task_reward_rpc import _values as role_values

    return role_values()


class _HallPlan(_TaskRewardPlan):
    def __init__(self, path: Path, codec: Codec, values: dict, now: int):
        original = role_transactions.allowed_role_targets

        def allowed_targets(own):
            targets = original(own)
            targets["hall_interaction"] = {1} if type(values.get(32009)) is dict else set()
            return targets

        with patch.object(role_transactions, "allowed_role_targets", side_effect=allowed_targets):
            super().__init__(path, codec, values, progression=True)
        self._now_value = now
        self._role_transactions_enabled = True
        self._role_projection = OwnAccountPlan._role_projection.__get__(self)
        self._initialize_resume_state = InitializationPlan._initialize_resume_state.__get__(self)
        self._resume_state = InitializationPlan._resume_state.__get__(self)
        self._initialize_resume_state()


def _attach_initialized_game(plan: _HallPlan, now: int):
    config = SessionConfig(
        account="synthetic-hall-account",
        gateway_password="synthetic-hall-secret",
        channel_id=17,
        app_id="synthetic-hall-app",
        platform_type=4,
        server_id=9,
        game_ip="127.0.0.1",
        game_port=18105,
        user_id=(1 << 63) + 17,
        register_timestamp=now,
        uid_sign="synthetic-hall-sign",
    )
    broker = SessionBroker(
        plan._codec, config, clock=lambda: now,
        token_factory=lambda: "synthetic-hall-ticket",
    )
    base = broker.new_connection("game", "authentication")
    connection = OwnAccountConnection(plan, base, "game")
    connection._state = "initialized"
    state = plan._resume_state(broker)
    connection._resume_generation = state.generation
    state.active_connection = connection
    state.active_generation = state.generation
    return connection, broker


def _projected_state(plan: _HallPlan, now: int):
    settings = plan._settings_store.snapshot()
    _day, _days, balances, sources = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False,
    )
    overlays = {}
    own, projected_balances, projected_sources, _rewards = plan._role_projection(
        now, settings, balances, sources,
        provider_overlays=overlays, provider_commands={32009},
    )
    baseline = OwnAccountPlan._role_replay_values(plan, settings)
    return own, projected_balances, projected_sources, overlays.get(32009, baseline[32009])


def _task_row(plan: _HallPlan, now: int):
    values = {
        command: value
        for (command, _provider, _message), value
        in zip(plan._items, plan._provider_values(now), strict=True)
    }
    return next(row for row in values[28001]["assignment_list"] if row["id"] == 6013)


class H08HallInteractionRpcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _open_plan(self, path: Path, values: dict, now: int):
        plan = _HallPlan(path, self.codec, values, now)
        self.addCleanup(plan._settings_store.close)
        return plan

    def _send_touch(self, connection: OwnAccountConnection, index: int | None = None):
        request_index = connection._last_request_index + 1 if index is None else index
        frame = ClientFrame(
            32054, request_index, connection._highest_server_index,
            connection._plan._codec.encode("p32_pb.cs_32054", {}), 8,
        )
        responses = connection.handle(frame)
        decoded = connection._plan._codec.decode(
            "p32_pb.sc_32055", next(row for row in responses if row.command == 32055).body,
        )
        return frame, responses, decoded

    def test_handle_records_task_progress_atomically_preserves_profile_and_reopens(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        store = Path(temporary.name) / "settings.json"
        seed = _values()
        plan = self._open_plan(store, seed, _DAY_ONE)
        try:
            connection, _broker = _attach_initialized_game(plan, _DAY_ONE)
            initial = _projected_state(plan, _DAY_ONE)
            initial_settings = plan._settings_store.snapshot()
            initial_provider = deepcopy(plan._seed)

            request, responses, result = self._send_touch(connection)
            self.assertEqual(result, {"result": 0})
            self.assertEqual(request.command, 32054)
            self.assertEqual(
                [(row.command, row.index, row.server_index) for row in responses],
                [(28007, 0, 1), (32055, 1, 2)],
            )
            progress = self.codec.decode("p28_pb.sc_28007", responses[0].body)
            self.assertEqual(progress["progress_list"], [_row(6013, 1)])
            self.assertEqual(_task_row(plan, _DAY_ONE)["progress"], 1)
            self.assertEqual(
                plan._settings_store.snapshot()["role_transactions"],
                [{"kind": "hall_interaction", "target_id": 1, "items": [],
                  "timestamp": _DAY_ONE, "request": {}}],
            )
            committed = plan._settings_store.snapshot()
            self.assertEqual(committed["revision"], initial_settings["revision"] + 1)
            after = _projected_state(plan, _DAY_ONE)
            self.assertEqual(after[0], initial[0])
            self.assertEqual(after[1:3], initial[1:3])
            self.assertEqual(after[3], _PROFILE)
            self.assertEqual(plan._seed, initial_provider)
            self.assertEqual((connection._last_request_index, connection._last_ack,
                              connection._highest_server_index, connection._next_server_index),
                             (1, 0, 2, 3))
            connection.responses_sent(responses)

            _repeat_request, repeated, repeated_result = self._send_touch(connection)
            self.assertEqual(repeated_result, {"result": 0})
            self.assertEqual([row.command for row in repeated], [32055])
            self.assertEqual([(row.index, row.server_index) for row in repeated], [(2, 3)])
            self.assertEqual(plan._settings_store.snapshot(), committed)
            connection.responses_sent(repeated)
            connection.close()
        finally:
            plan._settings_store.close()

        reopened = self._open_plan(store, seed, _DAY_ONE + 10)
        try:
            cold_state = _projected_state(reopened, _DAY_ONE + 10)
            self.assertEqual(cold_state, after)
            self.assertEqual(reopened._settings_store.snapshot(), committed)
            self.assertEqual(_task_row(reopened, _DAY_ONE + 10)["progress"], 1)
            cold_connection, _cold_broker = _attach_initialized_game(reopened, _DAY_ONE + 10)
            _cold_request, cold_repeat, cold_result = self._send_touch(cold_connection)
            self.assertEqual(cold_result, {"result": 0})
            self.assertEqual([row.command for row in cold_repeat], [32055])
            self.assertEqual(reopened._settings_store.snapshot(), committed)
            cold_connection.responses_sent(cold_repeat)

            reopened._now_value = _DAY_TWO
            cold_connection._base._broker._clock = lambda: _DAY_TWO
            before_next_day = _projected_state(reopened, _DAY_TWO)
            _next_request, next_day, next_result = self._send_touch(cold_connection)
            self.assertEqual(next_result, {"result": 0})
            self.assertEqual([row.command for row in next_day], [28007, 32055])
            self.assertEqual(self.codec.decode("p28_pb.sc_28007", next_day[0].body)["progress_list"],
                             [_row(6013, 1)])
            self.assertEqual(_task_row(reopened, _DAY_TWO)["progress"], 1)
            next_state = _projected_state(reopened, _DAY_TWO)
            self.assertEqual(next_state[0], before_next_day[0])
            self.assertEqual(next_state[1:3], before_next_day[1:3])
            self.assertEqual(next_state[3], _PROFILE)
            final = reopened._settings_store.snapshot()
            self.assertEqual(final["revision"], committed["revision"] + 1)
            self.assertEqual(final["role_transactions"][-1], {
                "kind": "hall_interaction", "target_id": 1, "items": [],
                "timestamp": _DAY_TWO, "request": {},
            })
            self.assertFalse(any(row.command == 17023 for row in next_day))
            self.assertEqual((cold_connection._last_request_index, cold_connection._last_ack,
                              cold_connection._highest_server_index, cold_connection._next_server_index),
                             (2, 1, 3, 4))
            cold_connection.responses_sent(next_day)
        finally:
            reopened._settings_store.close()
            if "cold_connection" in locals():
                cold_connection.close()

    def test_completed_missing_and_expired_task_rows_are_noop(self):
        cases = (
            ("completed", 1, 1, 0, True),
            ("missing", 0, 0, 0, False),
            ("expired", 0, 0, _DAY_ONE - 1, True),
        )
        for name, progress, flag, expiry, include_task in cases:
            with self.subTest(case=name):
                temporary = tempfile.TemporaryDirectory()
                self.addCleanup(temporary.cleanup)
                store = Path(temporary.name) / "settings.json"
                plan = self._open_plan(
                    store,
                    _values(progress=progress, flag=flag, expiry=expiry,
                            include_task=include_task),
                    _DAY_ONE,
                )
                connection, _broker = _attach_initialized_game(plan, _DAY_ONE)
                before = plan._settings_store.snapshot()
                _request, responses, result = self._send_touch(connection)
                self.assertEqual(result, {"result": 0})
                self.assertEqual([row.command for row in responses], [32055])
                self.assertEqual(plan._settings_store.snapshot(), before)
                self.assertFalse(any(row.command in (28007, 17023, 14007, 32009)
                                     for row in responses))
                self.assertEqual((connection._last_request_index, connection._last_ack,
                                  connection._highest_server_index, connection._next_server_index),
                                 (1, 0, 1, 2))
                connection.responses_sent(responses)
                connection.close()
                plan._settings_store.close()


if __name__ == "__main__":
    unittest.main()
