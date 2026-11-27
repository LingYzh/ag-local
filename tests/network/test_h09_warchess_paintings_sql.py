"""Enter the painting through p49 and recover its countdown from SQLite."""
from unittest import TestCase
from unittest.mock import patch

from tests.network import test_h09_warchess_battle_sql as fixtures
from v5_server.business import h09_warchess as chess
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h09_sqlite_store import StoreError


class WarChessPaintingSqlTests(TestCase):
    def test_painting_walk_counts_executed_hexes_after_cold_login(self):
        fx = fixtures.WarChessBattleSqlTests()
        fx.setUp()
        self.addCleanup(fx.doCleanups)

        def enter():
            reply, _ = fx.call(49002, {"chapter_id": 4040303})
            self.assertEqual(reply["result"], 0)
            return reply["map_info"]

        def timers(wire):
            return [(row["id"], row.get("progress", 0)) for row in wire.get("event_list", [])
                    if row["id"] in chess.rules.PAINTING_TIMERS]

        self.assertEqual(timers(enter()), [])
        opened, _ = fx.call(49006, {"pos": chess.pos(17, 1), "type": 1, "param": 0})
        self.assertEqual(opened["result"], 0)
        info = enter()
        self.assertEqual(info["pos"], chess.pos(5, 13))
        self.assertEqual(timers(info), [(10230601, 9)])

        # Include the current hex as a path prefix, then walk nine genuine steps.
        a, b = chess.pos(5, 13), chess.pos(6, 14)
        walk = {"path": [a] + [b, a] * 4 + [b]}
        reply, _ = fx.call(49004, walk)
        self.assertEqual(reply["result"], 0)
        fx.cold()
        self.assertEqual(timers(enter()), [(10230601, 0)])
        self.assertEqual(enter()["pos"], b)

        # The tenth step returns the player to the entrance and stops the trailing path.
        final_path = {"path": [b, a, b]}
        with patch.object(fx.plan._settings_store.backend, "commit", side_effect=StoreError("injected")), \
                self.assertRaises((StoreError, InitializationError)):
            fx.call(49004, final_path)
        fx.cold()
        self.assertEqual(timers(enter()), [(10230601, 0)])
        reply, _ = fx.call(49004, final_path)
        self.assertEqual(reply["result"], 0)
        fx.cold()
        info = enter()
        self.assertEqual(info["pos"], chess.pos(18, 2))
        self.assertEqual(timers(info), [])
        self.assertEqual(fx.call(49004, final_path)[0]["result"], 2)
