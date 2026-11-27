"""A weekly ticket must be earned, survive cold login, and pay once."""
from unittest import TestCase

from tests.network.test_h09_rogueteam_run_sql import _borrow_policy10_fixture
from v5_server.business.h08_idol_weekly import week_end


class IdolWeeklySqlTests(TestCase):
    def test_rhythm_task_and_rank_balance_after_cold_login(self):
        fx = _borrow_policy10_fixture(self)
        fx.auth.NOW = week_end(fx.auth.NOW) + 60
        for stage in (1, 2, 3):
            fx.cold()
            request = {"stage_id": stage, "hero_id": 1084, "percentage_complete": 100}
            reply, frames, _ = fx.call(58154, request)
            self.assertEqual(reply["result"], 0)
            self.assertIn(28007, [frame.command for frame in frames])
            state = fx.plan._sqlite_runtime
            self.assertEqual(state.role_state["task_projector"].tasks[10010]["progress"], stage)
            revision = state.store.revision
            self.assertFalse(fx.call(58154, request)[0].get("reward_list"))
            self.assertEqual(state.store.revision, revision)
            fx.auth.NOW += 86400
        fx.cold()
        reply, frames, _ = fx.call(28010, {"id": 10010})
        self.assertEqual(reply["result"], 0)
        rank = next(frame for frame in frames if frame.command == 58191)
        self.assertEqual(fx.plan._codec.decode("p58_pb.sc_58191", rank.body)["point"], 20)
        fx.cold()
        state = fx.plan._sqlite_runtime
        revision = state.store.revision
        self.assertEqual(state.role_state["balances"][61], 20)
        self.assertEqual(state.role_state["task_projector"].tasks[10010]["complete_flag"], 1)
        self.assertNotEqual(fx.call(58192, {"id": 1, "select_list": []})[0]["result"], 0)
        self.assertEqual(state.store.revision, revision)
