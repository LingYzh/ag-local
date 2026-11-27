"""Personal idol camp placement through the native RPC and a cold SQLite login."""
from unittest import TestCase
from unittest.mock import patch

from tests.network.test_h09_rogueteam_run_sql import _borrow_policy10_fixture
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h09_sqlite_store import StoreError


class IdolCampSqlTests(TestCase):
    def test_replace_move_remove_recovers_and_preserves_training(self):
        fx = _borrow_policy10_fixture(self)
        def overview():
            frame = next(f for f in fx.init_frames if f.command == 58169)
            return fx.plan._codec.decode("p58_pb.sc_58169", frame.body)

        def deploy(*pairs):
            value, frames, _ = fx.call(58174, {"hero_pos_list": [
                {"pos": pos, "hero_id": hero} for pos, hero in pairs
            ]})
            self.assertEqual([f.command for f in frames], [58175])
            return value["result"]

        before = overview()
        selected = [row["hero_id"] for row in before["hero_list"]]
        hero, second = selected[:2]
        invalid_pairs = [((0, hero),), ((6, hero),), ((2, 999999),),
                         ((1, hero), (1, second)), ((1, hero), (2, hero))]
        store = fx.plan._sqlite_runtime.store
        start = store.revision
        receipts = store._conn.execute("select count(*) from claim_receipts").fetchone()[0]
        for pairs in invalid_pairs:
            self.assertNotEqual(deploy(*pairs), 0)
        self.assertEqual(deploy((5, second), (2, hero)), 0)
        self.assertEqual(deploy((2, hero), (5, second)), 0)
        with patch.object(store, "commit", side_effect=StoreError("injected")):
            with self.assertRaises(InitializationError):
                deploy((1, second))
        fx.cold()
        restored = overview()
        self.assertEqual(restored["hero_pos_list"], [{"hero_id": hero, "pos": 2}, {"hero_id": second, "pos": 5}])
        self.assertEqual(restored["exercise_times_info"], before["exercise_times_info"])
        self.assertEqual(deploy((1, second)), 0)
        self.assertEqual(deploy(), 0)
        self.assertEqual(deploy(), 0)
        fx.cold()
        self.assertEqual(overview(), before)
        store = fx.plan._sqlite_runtime.store
        self.assertEqual(store.revision, start + 3)
        self.assertEqual(store._conn.execute("select count(*) from claim_receipts").fetchone()[0], receipts)
