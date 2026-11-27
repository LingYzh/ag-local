"""Recover missing canteen dispatch slots while retaining imported jobs."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from tests.network.test_h09_rogueteam_run_sql import _borrow_policy10_fixture
from v5_server.business import h08_backhome_details as home
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h09_sqlite_store import StoreError


class CanteenSlotSqlTests(TestCase):
    def test_missing_and_locked_slot_roundtrip_and_existing_task(self):
        fresh = home.fresh_backhome
        def sparse(own, now):
            brief, detail = fresh(own, now)
            rooms = [dict(id=i, pos_id=p, archives_id=[], exp=0, give_furnitures=[], liked_num=0)
                     for i,p in ((6, 102), (8, 104))]
            brief["dorm"] = rooms
            detail["dorms"] = [dict(deepcopy(r), layout={"temp_id": 0, "furniture_pos_list": []}) for r in rooms]
            for provider in (brief, detail):
                tasks = provider["canteens"][0]["entrust"]
                provider["canteens"][0]["entrust"] = [dict(tasks[0], refresh_times=1), dict(tasks[3], id=0)]
            return brief, detail
        override = patch.object(home, "fresh_backhome", sparse)
        override.start()
        self.addCleanup(override.stop)
        fx = _borrow_policy10_fixture(self)
        def unlock(pos):
            return fx.call(58024, {"pos": pos})[0]
        def tasks():
            details = fx.call(58002, {"nothing": 1})[0]
            self.assertEqual(details["result"], 0)
            return {r["pos"]: r for r in details["canteens"][0]["entrust"]}
        original = tasks()
        self.assertEqual(unlock(1)["entrust"], original[1])
        for locked in (0, 2, 3, 5):
            self.assertNotEqual(unlock(locked)["result"], 0)
        self.assertEqual(fx.call(58130, {"architecture_id": 7, "pos_id": 103})[0]["result"], 0)
        store = fx.plan._sqlite_runtime.store
        before = store.revision
        receipts = store._conn.execute("select count(*) from claim_receipts").fetchone()[0]
        with patch.object(store, "commit", side_effect=StoreError("injected")):
            with self.assertRaises(InitializationError):
                unlock(2)
        fx.cold()
        self.assertEqual(tasks(), original)
        row = unlock(2)["entrust"]
        self.assertEqual((row["pos"], row["id"]), (2, 20001))
        self.assertEqual(unlock(2)["entrust"], row)
        free = unlock(4)["entrust"]
        self.assertEqual(free["id"], 20003)
        self.assertNotEqual(unlock(3)["result"], 0)
        fx.cold()
        self.assertEqual(tasks(), {1: original[1], 2: row, 4: free})
        self.assertEqual(unlock(1)["entrust"], original[1])
        refreshed = fx.call(58012, {"architecture_id": 4, "pos": 2})[0]
        self.assertEqual(refreshed["result"], 0)
        self.assertNotEqual(refreshed["entrust"]["id"], row["id"])
        self.assertEqual(unlock(2)["entrust"], refreshed["entrust"])
        fx.cold()
        self.assertEqual(tasks()[2], refreshed["entrust"])
        store = fx.plan._sqlite_runtime.store
        self.assertEqual(store.revision, before + 3)
        self.assertEqual(store._conn.execute("select count(*) from claim_receipts").fetchone()[0], receipts)
