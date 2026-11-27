"""Authenticated dorm templates and the native details query over real SQLite."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from tests.network.test_h09_rogueteam_run_sql import _borrow_policy10_fixture
from v5_server.business import h08_backhome_details as details
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h09_sqlite_store import StoreError


class DormTemplateSqlTests(TestCase):
    def test_save_copy_rename_delete_and_cold_details(self):
        original = details.fresh_backhome
        placement = {"furniture_id": 951114, "x": 125, "y": -125, "rotation": 90000}
        groups = [{"type": 5, "default_suit_id": 0, "furniture_pos": [placement]}]

        def with_owned_room(own, now):
            home, rich = original(own, now)
            inventory = [{"furniture_id": 951114, "num": 2, "give_num": 0}]
            room = {"id": 5, "pos_id": 101, "archives_id": [], "exp": 0,
                    "give_furnitures": [], "liked_num": 0}
            home.update(dorm=[room], furnitures=deepcopy(inventory))
            rich.update(dorms=[dict(room, layout={"temp_id": 0, "furniture_pos_list": deepcopy(groups)})],
                        furnitures=inventory)
            return home, rich

        source = patch.object(details, "fresh_backhome", with_owned_room)
        source.start()
        self.addCleanup(source.stop)
        fx = _borrow_policy10_fixture(self)
        def read():
            result, _, _ = fx.call(58002, {"nothing": 1})
            self.assertEqual(result["result"], 0)
            return result
        def mutate(command, request):
            result, frames, _ = fx.call(command, request)
            self.assertEqual(result, {"result": 0})
            return frames

        baseline = read()
        rev = fx.plan._sqlite_runtime.store.revision
        request = {"id": 1, "pos": 1, "name": "Living", "type": 2, "architecture_id": 0,
                   "furniture_pos_list": groups}
        self.assertEqual([f.command for f in mutate(58040, request)], [58041])
        mutate(58040, request)
        self.assertEqual(fx.plan._sqlite_runtime.store.revision, rev + 1)
        mutate(58040, dict(id=2, pos=1, name="Copied", type=3, architecture_id=5))
        active = read()
        self.assertEqual([row["id"] for row in active["template"]], [1, 2])
        self.assertEqual([row["furniture_pos_list"] for row in active["template"]], [groups, groups])
        for field in ("dorms", "canteens", "food", "furnitures"):
            self.assertEqual(active.get(field), baseline.get(field))
        rejected = fx.call(58040, dict(request, id=3))[0]
        self.assertNotEqual(rejected["result"], 0)
        altered = deepcopy(request)
        altered["furniture_pos_list"][0]["furniture_pos"] *= 3
        self.assertNotEqual(fx.call(58040, altered)[0]["result"], 0)
        with patch.object(fx.plan._sqlite_runtime.store, "commit", side_effect=StoreError("injected")):
            with self.assertRaises(InitializationError):
                fx.call(58142, {"id": 2, "name": "Renamed"})
        fx.cold()
        self.assertEqual(read(), active)
        self.assertNotEqual(fx.call(58142, {"id": 2, "name": "x" * 17})[0]["result"], 0)
        self.assertEqual([f.command for f in mutate(58142, {"id": 2, "name": "Renamed"})], [58143])
        mutate(58144, {"id": 1})
        self.assertNotEqual(fx.call(58144, {"id": 1})[0]["result"], 0)
        fx.cold()
        final = read()
        self.assertEqual(final["template"], [dict(active["template"][1], name="Renamed")])
        self.assertEqual(fx.plan._sqlite_runtime.store.revision, rev + 4)
        self.assertEqual(final["dorms"], baseline["dorms"])

    def test_native_doors_open_swap_retry_and_cold_reopen(self):
        fx = _borrow_policy10_fixture(self)
        def positions():
            response = fx.call(58002, {"nothing": 1})[0]
            self.assertEqual(response["result"], 0)
            return {row["id"]: row["pos_id"] for row in response.get("dorms", [])}

        for room, pos in ((5, 101), (6, 102), (7, 103)):
            response, _, _ = fx.call(58130, {"architecture_id": room, "pos_id": pos})
            self.assertEqual(response["result"], 0)
        original = positions()
        store = fx.plan._sqlite_runtime.store
        start = store.revision
        receipts = store._conn.execute("select count(*) from claim_receipts").fetchone()[0]
        def move(*pairs):
            return fx.call(58146, {"dorm_pos_list": [
                {"architecture_id": room, "pos_id": pos} for room, pos in pairs
            ]})[0]["result"]
        for pairs in (((6, 103),), ((5, 104),), ((8, 104),), ((6, 109),),
                      ((6, 104), (7, 104)), ((6, 104), (6, 105))):
            self.assertNotEqual(move(*pairs), 0)
        with patch.object(store, "commit", side_effect=StoreError("injected")):
            with self.assertRaises(InitializationError):
                move((6, 103), (7, 102))
        fx.cold()
        self.assertEqual(positions(), original)
        self.assertEqual(fx.plan._sqlite_runtime.store.revision, start)
        self.assertEqual(move((6, 103), (7, 102)), 0)
        self.assertEqual(move((7, 102), (6, 103)), 0)
        fx.cold()
        self.assertEqual(positions(), {5: 101, 6: 103, 7: 102})
        summary = fx.plan._codec.decode("p58_pb.sc_58001", next(f.body for f in fx.init_frames if f.command == 58001))
        self.assertEqual({r["id"]: r["pos_id"] for r in summary["dorm"]}, positions())
        store = fx.plan._sqlite_runtime.store
        self.assertEqual(store.revision, start + 1)
        self.assertEqual(store._conn.execute("select count(*) from claim_receipts").fetchone()[0], receipts)
