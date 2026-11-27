"""Walk the first native seal puzzle using p49 and an isolated SQLite account."""
from unittest import TestCase
from unittest.mock import patch

from tests.network import test_h09_warchess_battle_sql as fixtures
from v5_server.business import h09_warchess as chess
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h09_sqlite_store import StoreError


def reach_north_seal(fx):
    def rpc(cmd, body):
        result = fx.call(cmd, body)[0]
        fx.assertEqual(result["result"], 0, (cmd, body))
        return result
    def walk(*coords):
        rpc(49004, {"path":[chess.pos(*p) for p in coords]})

    fx.assertEqual(rpc(49002, {"chapter_id":4040501})["map_info"]["pos"], chess.pos(3,5))
    walk((4,6),(5,7))
    rpc(49006, {"pos":chess.pos(5,8), "type":1, "param":0})
    team = fx.common()
    team["index"] = 8 * chess.rules.MAPS["4040501"]["width"] + 6
    rpc(54030, {"common_info":team,"is_restarted_battle":0})
    rpc(54032, {"battle_id":fx.report().battle_id})
    rpc(49006, {"pos":chess.pos(5,8), "type":1, "param":0})
    artifact = fx.projector()._run["pending"]["choices"][0]
    rpc(49006, {"pos":chess.pos(5,8), "type":1, "param":artifact})
    walk((5,8),(6,9),(7,10),(8,11),(9,12))
    walk((8,12),(7,11),(7,10),(8,10),(8,11))
    walk((8,10),(8,9),(7,8),(7,7),(8,7),(8,6),(8,5),(9,5),(9,4))


class SealRoute(TestCase):
    def test_twenty_hex_seal_at_4040504(self):
        fx = fixtures.WarChessBattleSqlTests()
        fx.setUp()
        self.addCleanup(fx.doCleanups)
        def walk(path):
            self.assertEqual(fx.call(49004, {"path": [chess.pos(*p) for p in path]})[0]["result"], 0)

        self.assertEqual(fx.call(49002, {"chapter_id": 4040504})[0]["result"], 0)
        walk([(11,9), (12,10), (13,11), (14,12), (15,12), (16,12), (17,12), (18,12)])
        route = [(18,13), (17,12), (17,11), (16,10), (15,10), (16,11), (16,12),
                 (16,13), (15,12), (14,12), (13,11), (14,11), (14,10), (13,9),
                 (13,10), (12,10), (11,10), (11,9), (10,8)]
        walk(route[:9])
        fx.cold()
        active = fx.projector()._run["map"]["event_list"]
        self.assertIn({"id":10540901, "progress":10}, active)
        walk(route[9:])
        fx.cold()
        projector = fx.projector()
        for point in [(18,12), *route, (18,15)]:
            self.assertEqual(projector._grid(point)["status"], 2, point)

    def test_reset_solve_retry_and_restore(self):
        fx = fixtures.WarChessBattleSqlTests()
        fx.setUp()
        self.addCleanup(fx.doCleanups)
        event = 10510902
        marked = [(9, 6), (8, 5), (9, 5), (9, 4), (10, 5)]

        def walk(*path):
            response, _ = fx.call(49004, {"path": [chess.pos(*p) for p in path]})
            self.assertEqual(response["result"], 0, path)

        def check(position, remaining, states):
            response, _ = fx.call(49002, {"chapter_id": 4040501})
            self.assertEqual(response["result"], 0)
            info = response["map_info"]
            self.assertEqual(info["pos"], chess.pos(*position))
            active = {row["id"]: row.get("progress", 0) for row in info.get("event_list", [])}
            self.assertEqual(active.get(event), remaining)
            projector = fx.projector()
            self.assertEqual([projector._grid(p)["status"] for p in marked], states)

        reach_north_seal(fx)
        check((9, 4), None, [0]*5)
        walk((9, 5), (9, 6))
        check((9, 6), 4, [1,0,0,0,0])
        walk((8, 5))
        fx.cold()
        check((8, 5), 3, [1,1,0,0,0])
        walk((9, 6))
        check((8, 6), None, [0]*5)
        walk((9, 6))
        walk(*marked[1:-1])
        check((9, 4), 1, [1,1,1,1,0])
        with patch.object(fx.plan._settings_store.backend, "commit", side_effect=StoreError("injected")), \
                self.assertRaises((StoreError, InitializationError)):
            walk((10, 5))
        fx.cold()
        check((9, 4), 1, [1,1,1,1,0])
        walk((10, 5), (9, 4))
        check((10, 5), None, [2]*5)
        fx.cold()
        check((10, 5), None, [2]*5)
        self.assertEqual(fx.projector()._grid((12, 11))["status"], 2)
