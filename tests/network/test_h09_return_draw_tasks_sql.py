"""Cumulative detection on the native return-task screen, using a disposable SQLite save."""
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch

from tests.network.test_h09_newbie_v3_sql import (
    _ModernSqlFixture, _modern_factory_namespace, _NOW, _QA_DIR,
)
from v5_server.business.h09_confirmed_effects import verify_reconstruction
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h09_sqlite_store import StoreError


class ReturnDrawTaskSqlTests(TestCase):
    TASKS = (60101, 60102, 60103, 60104)

    def test_draw_acquired_hero_unlocks_archive_text_read_and_cold_projects_it(self):
        temp = tempfile.TemporaryDirectory(dir=_QA_DIR, prefix="archive-draw-")
        self.addCleanup(temp.cleanup)
        ns = _modern_factory_namespace(Path(temp.name), _NOW)
        self.addCleanup(setattr, ns["auth"], "NOW", ns["previous_auth_now"])
        fx = _ModernSqlFixture(ns, skip=True)
        self.addCleanup(fx.close)
        fx.open()

        initial_own = fx.state_summary()["own"]
        initial_ids = {row["hero_base_info"]["id"] for row in initial_own["hero_info_list"]
                       if row.get("unlock") == 1}
        self.assertNotIn(1066, initial_ids)

        self.assertEqual(fx.call(59012, {})[0]["result"], 0)
        for _day in (2, 3):
            fx.auth.NOW += 86400
            fx.reconnect()
            self.assertEqual(fx.call(59012, {})[0]["result"], 0)

        class FirstSupportedHero:
            def random(self):
                return 0.0

            def choice(self, values):
                return 1066 if 1066 in values else values[0]

        with patch("secrets.SystemRandom", return_value=FirstSupportedHero()):
            result, _frames, _ = fx.call(16010, {
                "type": 1, "pool": 3000801, "cost": {"id": 5, "num": 1},
            })
        self.assertEqual(result["result"], 0)
        self.assertIn(1066, {row["hero_base_info"]["id"]
                             for row in fx.state_summary()["own"]["hero_info_list"]
                             if row.get("unlock") == 1})

        request = {"archive_id": 1066, "text_list": [1]}
        self.assertEqual(fx.call(14102, request)[0], {"result": 0})
        after_first = fx.state_summary()
        self.assertEqual(next(row for row in after_first["own"]["archives"]
                              if row["archive_id"] == 1066)["text_list"], [1])
        self.assertEqual(fx.call(14102, request)[0], {"result": 0})
        after_repeat = fx.state_summary()
        self.assertEqual(after_repeat["settings_revision"], after_first["settings_revision"])

        fx.cold()
        cold_own = fx.plan._codec.decode(
            "p14_pb.sc_14009", next(row for row in fx.init_frames if row.command == 14009).body,
        )
        self.assertIn(1066, {row["hero_base_info"]["id"] for row in cold_own["hero_info_list"]})
        self.assertEqual(next(row for row in cold_own["archives"]
                              if row["archive_id"] == 1066)["text_list"], [1])

    def test_native_draw_count_claim_and_cold_login(self):
        temp = tempfile.TemporaryDirectory(dir=_QA_DIR, prefix="return-draw-")
        self.addCleanup(temp.cleanup)
        ns = _modern_factory_namespace(Path(temp.name), _NOW)
        self.addCleanup(setattr, ns["auth"], "NOW", ns["previous_auth_now"])
        fx = _ModernSqlFixture(ns, skip=True)
        self.addCleanup(fx.close)

        def login_rows():
            rows = []
            for frame in fx.init_frames:
                if frame.command == 28001:
                    payload = fx.plan._codec.decode("p28_pb.sc_28001", frame.body)
                    rows.extend(row for row in payload["assignment_list"] if row["id"] in self.TASKS)
            return rows

        def task_rows():
            snapshot = fx.state_summary()
            published = snapshot["published_tasks"]
            self.assertEqual([published[i] for i in self.TASKS],
                             [snapshot["role_tasks"][i] for i in self.TASKS])
            return [published[i] for i in self.TASKS]

        fx.open()
        self.assertFalse(login_rows())
        self.assertEqual(fx.call(59012, {})[0]["result"], 0)
        for _day in (2, 3):
            fx.auth.NOW += 86400
            fx.reconnect()
            self.assertEqual(fx.call(59012, {})[0]["reward_list"], [{"id": 5, "num": 10}])
        fx.auth.NOW += 14 * 86400
        fx.cold()
        rows = login_rows()
        self.assertCountEqual([row["id"] for row in rows], self.TASKS)
        self.assertEqual({row["progress"] for row in rows}, {0})
        end, = {row["expired_timestamp"] for row in rows}
        self.assertGreater(end, fx.auth.NOW)
        self.assertFalse(fx.call(28010, {"id": 60101})[0].get("reward_list"))

        result, frames, packet = fx.call(16010, {
            "type": 10, "pool": 3000801, "cost": {"id": 5, "num": 10},
        })
        self.assertEqual(result["result"], 0)
        self.assertEqual(len(result["item"]), 10)
        changes = [row for frame in frames if frame.command == 28007
                   for row in fx.plan._codec.decode("p28_pb.sc_28007", frame.body)["progress_list"]
                   if row["id"] in self.TASKS]
        self.assertCountEqual([(row["id"], row["progress"]) for row in changes],
                              [(ident, 10) for ident in self.TASKS])
        self.assertEqual([row["progress"] for row in task_rows()], [10] * 4)
        revision = fx.plan._sqlite_runtime.store.revision
        fx.game.responses_sent(fx.handle(packet))
        self.assertEqual(fx.plan._sqlite_runtime.store.revision, revision)
        # A read of an ineligible tier acknowledges the draw before faulting the claim itself.
        self.assertFalse(fx.call(28010, {"id": 60102})[0].get("reward_list"))
        before_fault = fx.state_summary()
        with patch.object(fx.plan._sqlite_runtime.store, "commit", side_effect=StoreError("injected")):
            with self.assertRaises(InitializationError):
                fx.call(28010, {"id": 60101})
        fx.cold()
        self.assertEqual(fx.state_summary()["receipts"], before_fault["receipts"])
        self.assertEqual(task_rows()[0]["complete_flag"], 0)
        self.assertEqual(fx.call(28010, {"id": 60101})[0]["reward_list"], [{"id": 19, "num": 6}])
        self.assertEqual(fx.call(16016, {"id": 10002, "up": 2590000})[0]["result"], 0)
        self.assertEqual(fx.call(16010, {
            "type": 1, "pool": 10002, "cost": {"id": 19, "num": 1},
        })[0]["result"], 0)
        self.assertEqual(task_rows()[0]["progress"], 11)
        self.assertEqual(task_rows()[0]["complete_flag"], 1)
        # ACK the draw before establishing the balance and receipt baseline.
        self.assertFalse(fx.call(28014, {"type": 207, "id_list": []})[0].get("reward_list"))
        before = fx.state_summary()
        store = fx.plan._sqlite_runtime.store
        self.assertEqual(store.return_window_draw_count(fx.auth.NOW, fx.auth.NOW + 1), 11)
        self.assertEqual(store.return_window_draw_count(fx.auth.NOW - 1, fx.auth.NOW), 0)
        fx.cold()
        self.assertEqual({row["id"]: row for row in login_rows()},
                         {row["id"]: row for row in task_rows()})
        self.assertFalse(fx.call(28010, {"id": 60101})[0].get("reward_list"))
        after = fx.state_summary()
        self.assertEqual(after["receipts"], before["receipts"])
        self.assertEqual(after["published_tasks"][60101], before["published_tasks"][60101])
        self.assertEqual(fx.plan._sqlite_runtime.role_state["balances"][19], 5)
        verify_reconstruction(fx.plan._sqlite_runtime.store)
        fx.auth.NOW = end + 1
        fx.cold()
        next_rows = login_rows()
        self.assertCountEqual([row["id"] for row in next_rows], self.TASKS)
        self.assertTrue(all(row["expired_timestamp"] > end and row["complete_flag"] == 0
                            and row["progress"] == 0 for row in next_rows))
        self.assertFalse(fx.call(28010, {"id": 60101})[0].get("reward_list"))
        self.assertEqual(fx.call(16010, {
            "type": 10, "pool": 3000801, "cost": {"id": 5, "num": 10},
        })[0]["result"], 0)
        self.assertEqual(fx.call(28014, {"type": 207, "id_list": []})[0]["reward_list"],
                         [{"id": 19, "num": 6}])
        fx.cold()
        self.assertFalse(fx.call(28010, {"id": 60101})[0].get("reward_list"))
