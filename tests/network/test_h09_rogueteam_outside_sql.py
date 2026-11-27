"""Bounded RogueTeam outside RPC checks on a disposable policy10 SQL save.

Scope: generated disposable SQL account, no native client; zero-balance
rejection and initialization only. Positive reward claiming is exercised by
the coordinator's separate real-SQL coverage.
"""
from copy import deepcopy
from itertools import count
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from v5_server.business import h09_rogueteam_activity_rules as activities
from v5_server.business import h09_rogueteam_projector as mode
from v5_server.network.framing import ClientFrame


class RogueTeamOutsideSqlTests(TestCase):
    def setUp(self):
        source = Path("qa/resume-20261110/policy10_sql_qa.py").read_text(
            encoding="utf-8",
        ).split("cases = []")[0]
        source = source.replace("OUT.mkdir()", "pass").replace(
            "h09_state_parts.StateParts._check_aliases = debug_check", "pass",
        ).replace("auth.NOW = NOW", "pass")
        namespace = {"__name__": "rogueteam_outside_sql_fixture"}
        exec(compile(source, "rogueteam_outside_sql_fixture", "exec"), namespace)
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        namespace["OUT"] = Path(temporary.name)
        self.auth = namespace["auth"]
        self.addCleanup(setattr, self.auth, "NOW", self.auth.NOW)
        self.auth.NOW = namespace["NOW"]

        self.path, _identity, self.inputs, self.config = namespace["prepare"](True)
        self.plan, self.session = self.auth.make_plan(
            self.inputs, self.config, self.path / "save.sqlite3",
        )
        self.addCleanup(lambda: self.plan.close())
        self.ids = count(2**40)
        self.before_first_login = self.auth.summary(self.plan)
        self.open()
        self.after_first_login = self.auth.summary(self.plan)

    def open(self):
        self.plan._clock = lambda: self.auth.NOW
        self.game, self.broker = self.auth.authenticate(self.plan, self.session)
        self.index = 0
        frames = self.handle(ClientFrame(10200, 0, 0, b"", 8))
        self.game.responses_sent(frames)
        self.init_frames = frames
        commands = [frame.command for frame in frames]
        for command in (88305, 88309, 89401, 11001):
            self.assertIn(command, commands)
        self.assertEqual(commands.count(89401), 1)
        self.assertEqual(commands.count(11001), 1)
        for command in (88305, 88309):
            self.assertEqual(commands.count(command), 1)
            self.assertLess(commands.index(command), commands.index(10201))
        self.assertEqual(commands.count(10201), 1)

    def handle(self, frame):
        first, second = self.auth.forbid_scan()
        with first, second:
            return self.game.handle(frame)

    def call(self, command, request):
        package = command // 1000
        self.index += 1
        body = self.plan._codec.encode(f"p{package}_pb.cs_{command}", request)
        frame = ClientFrame(
            command, self.index, self.game._highest_server_index, body, 8,
        )
        frames = self.handle(frame)
        self.game.responses_sent(frames)
        response_frame = next(item for item in frames if item.command == command + 1)
        response = self.plan._codec.decode(
            f"p{package}_pb.sc_{command + 1}", response_frame.body,
        )
        return response, frames, frame

    def cold(self):
        self.game.close()
        self.plan.close()
        first, second = self.auth.forbid_scan()
        with first, second:
            self.plan, self.session = self.auth.make_plan(
                self.inputs, self.config, self.path / "save.sqlite3",
            )
            self.open()

    def reconnect(self):
        self.game.close()
        self.open()

    def _rogue_projector_state(self):
        projectors = self.plan._sqlite_runtime.role_state.get("gear_projectors", {})
        projector = projectors.get(mode.REPLAY_KEY)
        return None if projector is None else projector.private_state_dto()

    def _wallet_balances(self):
        settings = self.plan._settings_store.snapshot()
        _day, _signed, balances, _sources = self.plan._daily_sign_snapshot(
            self.auth.NOW, settings, include_role_transactions=False,
        )
        return balances

    def _no_write_snapshot(self):
        settings = self.plan._settings_store.snapshot()
        return {
            "summary": self.auth.summary(self.plan),
            "settings_revision": settings["revision"],
            "projector": deepcopy(self._rogue_projector_state()),
            "wallet": self._wallet_balances(),
        }

    def test_init_projects_native_activity_tree_and_same_day_login_is_idempotent(self):
        before = self.before_first_login
        after = self.after_first_login
        self.assertEqual(before["days"], 0)
        self.assertEqual(before["heads"]["login"], 0)
        self.assertEqual(before["receipts"], 0)
        self.assertEqual(after["days"], 1)
        self.assertEqual(after["heads"]["login"], 1)
        # Empty Dream menu adoption is owned by its period transaction; it
        # does not create a Rogue run or turn a read into Rogue progression.
        self.assertEqual(after["receipts"], before["receipts"] + 2)
        families = self.plan._settings_store.backend._conn.execute(
            'SELECT family, COUNT(*) FROM claim_receipts GROUP BY family ORDER BY family',
        ).fetchall()
        self.assertEqual(families, [('actual_login', 1), ('weekly_period', 1)])
        from v5_server.business.h08_weekly_mode_rules import period_bounds
        from v5_server.business.h09_sqlite_store import canonical
        period = period_bounds('dream', self.auth.NOW)[0]
        adopted = self.plan._settings_store.backend.receipt(
            canonical(['weekly_period', 'dream', period]).decode('ascii'))
        self.assertTrue(adopted['result']['adopted'])
        self.assertIsNone(adopted['result']['previous_period'])
        self.assertIsNone(self._rogue_projector_state())

        outside_frame = next(frame for frame in self.init_frames if frame.command == 88305)
        points_frame = next(frame for frame in self.init_frames if frame.command == 88309)
        outside = self.plan._codec.decode("p88_pb.sc_88305", outside_frame.body)
        points = self.plan._codec.decode("p88_pb.sc_88309", points_frame.body)
        self.assertEqual(outside["template_id"], 100001)
        self.assertEqual(outside["difficult"], 0)
        self.assertEqual(outside.get("tree_list", []), [])
        self.assertEqual(outside.get("his_difficult", []), [])
        self.assertEqual(outside.get("his_avg", []), [])
        self.assertEqual(outside.get("collection_list", []), [])
        self.assertEqual(outside.get("last_id", 0), 0)
        self.assertEqual(points["template_id"], 100001)
        self.assertEqual(points["point"], 0)
        self.assertEqual(points.get("reward_list", []), [])

        activity_frame = next(frame for frame in self.init_frames if frame.command == 11001)
        activity = self.plan._codec.decode("p11_pb.sc_11001", activity_frame.body)
        rows = activity["activity_list"]
        by_id = {row["activity_id"]: row for row in rows}
        self.assertEqual(len(by_id), len(rows))
        self.assertTrue(set(activities.ACTIVITIES) <= set(by_id))
        self.assertEqual(len(activities.ACTIVITIES), 15)
        for activity_id, (template, children) in activities.ACTIVITIES.items():
            with self.subTest(activity_id=activity_id):
                expected_row = {
                    "activity_id": activity_id,
                    "start_time": 0,
                    "stop_time": 0xFFFFFFFF,
                    "state": 1,
                    "theme": 0,
                    "template": template,
                    "sub_activity_id_list": list(children),
                }
                if not children:
                    expected_row.pop("sub_activity_id_list")
                self.assertEqual(by_id[activity_id], expected_row)

        balances = self._wallet_balances()
        self.assertEqual(balances.get(70, 0), 0)
        self.assertEqual(balances.get(71, 0), 0)

        first = self.auth.summary(self.plan)
        self.reconnect()
        self.assertEqual(self.auth.summary(self.plan), first)
        self.assertEqual(self.auth.summary(self.plan)["heads"]["login"], 1)
        self.cold()
        self.assertEqual(self.auth.summary(self.plan), first)
        self.assertEqual(self.auth.summary(self.plan)["heads"]["login"], 1)
        self.assertEqual(
            self.auth.summary(self.plan)["heads"]["role"], first["heads"]["role"],
        )

    def test_zero_balance_rejections_are_atomic_and_keep_rpc_indexes_single(self):
        self.assertEqual(self._wallet_balances().get(70, 0), 0)
        self.assertEqual(self._wallet_balances().get(71, 0), 0)
        cases = (
            (88300, {"template_id": 100001, "tree_id": 10101}, "legal zero-71 tech"),
            (88300, {"template_id": 100002, "tree_id": 10101}, "wrong template"),
            (88300, {"template_id": 100001, "tree_id": 99999}, "unknown tree"),
            (60054, {"point_reward_id_list": [110101]}, "legal full ID zero-70 claim"),
            (60054, {"point_reward_id_list": [110101, 110102]}, "insufficient whole claim batch"),
            (60054, {"point_reward_id_list": [1]}, "short ordinal"),
            (60054, {"point_reward_id_list": [1, 110101]}, "short ordinal mixed with Rogue ID"),
            (60054, {"point_reward_id_list": [110101, 110999]}, "unknown mixed ID batch"),
            (60054, {"point_reward_id_list": [363970101, 110101]}, "Ash plus Rogue batch"),
            (60054, {"point_reward_id_list": [110101, 110101]}, "duplicate Rogue ID"),
        )
        for command, body, label in cases:
            with self.subTest(case=label):
                before = self._no_write_snapshot()
                previous_index = self.game._last_request_index
                response, frames, request = self.call(command, body)
                self.assertEqual(response.get("result"), 2)
                if command == 60054:
                    self.assertEqual(response.get("reward_list", []), [])
                self.assertEqual([frame.command for frame in frames], [command + 1])
                self.assertEqual(request.index, previous_index + 1)
                self.assertEqual(self.game._last_request_index, request.index)
                self.assertEqual(self.game._last_ack, request.server_index)
                self.assertEqual(self._no_write_snapshot(), before)

    def test_pure_ash_60054_falls_through_without_duplicate_transport_advance(self):
        before = self._no_write_snapshot()
        previous_index = self.game._last_request_index
        response, frames, request = self.call(
            60054, {"point_reward_id_list": [363970101]},
        )
        self.assertEqual(response.get("result"), 2)
        self.assertEqual(response.get("reward_list", []), [])
        self.assertEqual([frame.command for frame in frames], [60055])
        self.assertEqual(request.index, previous_index + 1)
        self.assertEqual(self.game._last_request_index, request.index)
        self.assertEqual(self.game._last_ack, request.server_index)
        self.assertEqual(self._no_write_snapshot(), before)

        # A subsequent Rogue request on the same connection advances once and
        # still reaches its own insufficient-item rejection.
        previous_index = self.game._last_request_index
        response, frames, request = self.call(
            88300, {"template_id": 100001, "tree_id": 10101},
        )
        self.assertEqual(response.get("result"), 2)
        self.assertEqual([frame.command for frame in frames], [88301])
        self.assertEqual(request.index, previous_index + 1)
        self.assertEqual(self.game._last_request_index, request.index)
        self.assertEqual(self._no_write_snapshot(), before)


if __name__ == "__main__":
    import unittest

    unittest.main()
