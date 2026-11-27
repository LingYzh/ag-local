"""Finite skin and oath pools on the generated SQLite account."""
from unittest import TestCase
from unittest.mock import patch

from v5_server.business import h07_account_snapshot as account_snapshot
from v5_server.business import h09_limited_draw as limited_draw


class LimitedDrawSqlTests(TestCase):
    def setUp(self):
        from tests.network.test_h09_rogueteam_run_sql import _borrow_policy10_fixture
        self.fx = _borrow_policy10_fixture(self)

    def _wallet(self):
        plan = self.fx.plan
        settings = plan._settings_store.snapshot()
        now = plan._now()
        _day, _signed, initial, sources = plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        _own, balances, _sources, _rewards = plan._role_projection(
            now, settings, initial, sources,
        )
        return balances

    def _snapshot(self):
        plan = self.fx.plan
        settings = plan._settings_store.snapshot()
        wallet = self._wallet()
        gear_projectors = plan._sqlite_runtime.role_state.get("gear_projectors", {})
        pool_projector = gear_projectors.get(limited_draw.REPLAY_KEY)
        return {
            "revision": settings["revision"],
            "role_count": len(settings["role_transactions"]),
            "wallet": wallet,
            "skin_stock": limited_draw.remaining_from_ledger(
                settings, 1025, projector=pool_projector,
            ),
            "oath_stock": limited_draw.remaining_from_ledger(
                settings, 1026, projector=pool_projector,
            ),
        }

    def _assert_login_activity(self):
        activity_frame = next(row for row in self.fx.init_frames if row.command == 11001)
        provider = self.fx.plan._codec.decode("p11_pb.sc_11001", activity_frame.body)
        rows = {row["activity_id"]: row for row in provider["activity_list"]}
        self.assertNotIn(limited_draw.MAIN_ACTIVITY_ID, rows)
        self.assertTrue(set(limited_draw.POOL_ACTIVITY_IDS).isdisjoint(rows))
        self.assertFalse(any(row.command in (68151, 68185) for row in self.fx.init_frames))

    def test_skin_oath_atomic_finite_stock_replay_and_failures(self):
        self._assert_login_activity()
        class FirstWeightedDrop:
            def randrange(self, start, _stop):
                return start

        skin_request = {"activity_id": 4342401, "pool_id": 1025, "drop_type": 1}
        before_skin = self._snapshot()
        self.assertEqual(before_skin["wallet"].get(1), 350)
        invalid_skin, invalid_frames, _ = self.fx.call(
            68152, {**skin_request, "drop_type": 2},
        )
        self.assertEqual(invalid_skin["result"], 2)
        self.assertEqual([row.command for row in invalid_frames], [68153])
        self.assertEqual(self._snapshot(), before_skin)
        with patch.object(limited_draw, "SystemRandom", FirstWeightedDrop):
            skin_reply, skin_frames, skin_ticket = self.fx.call(68152, skin_request)
        self.assertEqual(skin_reply["result"], 0)
        self.assertEqual(skin_reply["drop_list"], [2501])
        self.assertEqual(skin_frames[0].command, 68153)
        self.assertFalse(any(row.command in (68151, 68185) for row in skin_frames))
        after_skin = self._snapshot()
        self.assertEqual(after_skin["role_count"], before_skin["role_count"] + 1)
        self.assertEqual(after_skin["wallet"].get(1), before_skin["wallet"].get(1, 0) - 120)
        self.assertEqual(after_skin["wallet"].get(30124),
                         before_skin["wallet"].get(30124, 0) + 1)
        self.assertEqual(sum(after_skin["skin_stock"].values()),
                         sum(before_skin["skin_stock"].values()) - 1)

        duplicate_frames = self.fx.handle(skin_ticket)
        self.fx.game.responses_sent(duplicate_frames)
        duplicate_reply = self.fx.plan._codec.decode(
            "p68_pb.sc_68153",
            next(row for row in duplicate_frames if row.command == 68153).body,
        )
        self.assertEqual(duplicate_reply, skin_reply)
        self.assertEqual(self._snapshot(), after_skin)

        self.fx.cold()
        self._assert_login_activity()
        cold_skin = self._snapshot()
        self.assertEqual(cold_skin["skin_stock"], after_skin["skin_stock"])

        oath_request = {"activity_id": 4342402, "pool_id": 1026, "card_index": 1}
        before_oath = self._snapshot()
        backend = self.fx.plan._settings_store.backend
        from v5_server.business.h09_sqlite_store import StoreError
        with patch.object(backend, "commit", side_effect=StoreError("injected-limited-draw-commit")):
            with self.assertRaises(account_snapshot.InitializationError):
                self.fx.call(68186, oath_request)
        self.assertEqual(self._snapshot(), before_oath)
        self.fx.cold()
        self.assertEqual(self._snapshot(), before_oath)

        with patch.object(limited_draw, "SystemRandom", FirstWeightedDrop):
            oath_reply, oath_frames, oath_ticket = self.fx.call(68186, oath_request)
        self.assertEqual(oath_reply["result"], 0)
        self.assertEqual(oath_reply["drop_list"], [{"card_index": 1, "drop_id": 2601}])
        self.assertEqual(oath_frames[0].command, 68187)
        self.assertFalse(any(row.command in (68151, 68185) for row in oath_frames))
        profile_frame = next(row for row in oath_frames if row.command == 32009)
        profile = self.fx.plan._codec.decode("p32_pb.sc_32009", profile_frame.body)
        self.assertTrue(any(row["id"] == 6057
                            for row in profile["poster_background_list"]))
        after_oath = self._snapshot()
        self.assertEqual(after_oath["role_count"], before_oath["role_count"] + 1)
        self.assertEqual(after_oath["wallet"].get(1), before_oath["wallet"].get(1, 0) - 120)
        self.assertEqual(sum(after_oath["oath_stock"].values()),
                         sum(before_oath["oath_stock"].values()) - 1)

        # A durable retry carries the same command/index/body ticket even after a cold open.
        self.fx.cold()
        self._assert_login_activity()
        self.assertFalse(any(row.command in (68151, 68185) for row in self.fx.init_frames))
        after_cold = self._snapshot()
        self.fx.index = oath_ticket.index - 1
        replay_reply, replay_frames, replay_ticket = self.fx.call(68186, oath_request)
        self.assertEqual(replay_ticket.index, oath_ticket.index)
        self.assertEqual(replay_reply, oath_reply)
        self.assertFalse(any(row.command in (68151, 68185) for row in replay_frames))
        self.assertEqual(self._snapshot(), after_cold)

        before_story = self._snapshot()
        story_reply, story_frames, story_ticket = self.fx.call(
            68162, {"activity_id": limited_draw.MAIN_ACTIVITY_ID, "story_id": 1},
        )
        self.assertEqual(story_reply["result"], 2)
        self.assertEqual([row.command for row in story_frames], [68163])
        repeated_story = self.fx.handle(story_ticket)
        self.fx.game.responses_sent(repeated_story)
        self.assertEqual(self.fx.plan._codec.decode(
            "p68_pb.sc_68163", repeated_story[0].body,
        ), story_reply)
        self.assertEqual(self._snapshot(), before_story)

        before_insufficient = self._snapshot()
        insufficient_request = {**skin_request, "drop_type": 10}
        insufficient, insufficient_frames, _ = self.fx.call(68152, insufficient_request)
        self.assertEqual(insufficient["result"], 2)
        self.assertEqual([row.command for row in insufficient_frames], [68153])
        self.assertEqual(self._snapshot(), before_insufficient)

    def test_skin_tenth_draw_requires_core_stock(self):
        pool = limited_draw.POOLS[1025]
        core = next(item for item, row in pool["drops"].items()
                    if row["is_core"] == 1)
        noncore = [item for item, row in pool["drops"].items()
                   if row["is_core"] == 0]
        stock = limited_draw._initial_stock(1025)
        valid = noncore[:9] + [core]
        limited_draw._advance_stock(1025, stock, valid, 10)
        with self.assertRaises(ValueError):
            limited_draw._advance_stock(1025, stock, noncore[:10], 10)


if __name__ == "__main__":
    import unittest
    unittest.main()
