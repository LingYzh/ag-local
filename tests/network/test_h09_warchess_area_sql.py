"""SQLite RPC acceptance for audited type-3 WarChess AREA globals."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from tests.network import test_h09_warchess_battle_sql as fixtures
from v5_server.business import h09_warchess as chess
from v5_server.business.h07_initialization import InitializationError
from v5_server.network.framing import ClientFrame


class AreaRoute(TestCase):
    def test_type3_area_stops_move_once_and_survives_duplicate_and_cold_open(self):
        fx = fixtures.WarChessBattleSqlTests()
        fx.setUp()
        self.addCleanup(fx.doCleanups)

        # This test isolates AREA semantics from the separate story unlock provider.
        level = deepcopy(chess.CFG['levels']['4040401'])
        level['unlock_condition'] = []
        with patch.dict(chess.CFG['levels'], {'4040401': level}):
            response, _ = fx.call(49002, {'chapter_id': 4040401})
        self.assertEqual(response['result'], 0)

        projector = fx.projector()
        expected = {
            10410501: ((16, 19),),
            10410502: ((16, 16), (16, 17), (15, 17), (14, 17), (13, 16)),
            10410503: ((18, 17), (17, 17)),
        }
        self.assertEqual(chess.rules.AREA_MAPS, frozenset((4040401, 4040408)))
        self.assertEqual(chess.rules.AREA_POINTS[10410501], expected[10410501])
        self.assertEqual(chess.rules.AREA_POINTS[10410502], expected[10410502])
        self.assertEqual(chess.rules.AREA_POINTS[10410503], expected[10410503])
        self.assertEqual(chess.rules.AREA_POINTS[10480501], ((2, 6),))
        self.assertEqual(chess.rules.AREA_EVENTS, frozenset(set(expected) | {10480501}))
        active = {row['id'] for row in projector._run['map']['event_list']}
        self.assertTrue(chess.rules.AREA_EVENTS - {10480501} <= active)

        area_count_before = projector._run['event_counts'].get('10103', 0)

        # Seed a valid map position next to a real type-3 area cell. The two-step request is
        # fully valid, but PhraseArea's StopMove semantics must stop on the first matching cell.
        projector._run['map']['pos'] = chess.pos(17, 19)
        fx.index += 1
        body = fx.plan._codec.encode('p49_pb.cs_49004', {
            'path': [chess.pos(16, 19), chess.pos(15, 19)],
        })
        frame = ClientFrame(49004, fx.index, fx.game._highest_server_index, body, 8)
        frames = fx.handle(frame)
        fx.game.responses_sent(frames)
        reply = next(fx.plan._codec.decode('p49_pb.sc_49005', item.body)
                     for item in frames if item.command == 49005)
        self.assertEqual(reply['result'], 0)

        projector = fx.projector()
        run = projector._run
        self.assertEqual(run['map']['pos'], chess.pos(16, 19))
        self.assertTrue(run['stop'])
        self.assertNotIn(10410501, {row['id'] for row in run['map']['event_list']})
        self.assertEqual(run['event_counts'].get('10103'), area_count_before + 1)
        self.assertIn(10410502, {row['id'] for row in run['map']['event_list']})

        after_first = fx.auth.summary(fx.plan)
        state_after_first = projector.private_state_dto()
        with self.assertRaisesRegex(InitializationError, 'invalid-owned-rpc-request-index'):
            fx.handle(frame)
        self.assertEqual(fx.auth.summary(fx.plan), after_first)
        self.assertEqual(fx.projector().private_state_dto(), state_after_first)

        fx.cold()
        projector = fx.projector()
        self.assertEqual(projector._run['map']['pos'], chess.pos(16, 19))
        self.assertNotIn(10410501, {row['id'] for row in projector._run['map']['event_list']})
        self.assertEqual(projector._run['event_counts'].get('10103'), area_count_before + 1)
        self.assertEqual(fx.call(49002, {'chapter_id': 4040401})[0]['result'], 0)
        self.assertNotIn(10410501, {row['id'] for row in fx.projector()._run['map']['event_list']})

        # A fresh, ordinary RPC can cross the same area again after cold open; removal is one-shot.
        self.assertEqual(fx.call(49004, {'path': [chess.pos(15, 19)]})[0]['result'], 0)
        self.assertEqual(fx.call(49004, {'path': [chess.pos(16, 19)]})[0]['result'], 0)
        projector = fx.projector()
        self.assertEqual(projector._run['map']['pos'], chess.pos(16, 19))
        self.assertEqual(projector._run['event_counts'].get('10103'), area_count_before + 1)
        self.assertNotIn(10410501, {row['id'] for row in projector._run['map']['event_list']})
        fx.cold()
        self.assertEqual(fx.projector()._run['event_counts'].get('10103'), area_count_before + 1)
    def test_4040408_area_queue_runs_once_and_cold_keeps_it_removed(self):
        fx = fixtures.WarChessBattleSqlTests()
        fx.setUp()
        self.addCleanup(fx.doCleanups)
        level = deepcopy(chess.CFG['levels']['4040408'])
        level['unlock_condition'] = []
        with patch.dict(chess.CFG['levels'], {'4040408': level}):
            response, _ = fx.call(49002, {'chapter_id': 4040408})
        self.assertEqual(response['result'], 0)
        projector = fx.projector()
        self.assertIn(10480501, {row['id'] for row in projector._run['map']['event_list']})
        self.assertEqual(projector._run['map']['pos'], chess.pos(1, 1))

        # The map queue is supported, and this isolated start cell is adjacent to its area.
        projector._run['map']['pos'] = chess.pos(2, 7)
        before = projector._run['event_counts'].get('10103', 0)
        response, _ = fx.call(49004, {'path': [chess.pos(2, 6)]})
        self.assertEqual(response['result'], 0)
        projector = fx.projector()
        self.assertEqual(projector._run['map']['pos'], chess.pos(2, 6))
        self.assertNotIn(10480501, {row['id'] for row in projector._run['map']['event_list']})
        self.assertEqual(projector._run['event_counts'].get('10103'), before + 1)

        fx.cold()
        projector = fx.projector()
        self.assertEqual(projector._run['map']['pos'], chess.pos(2, 6))
        self.assertNotIn(10480501, {row['id'] for row in projector._run['map']['event_list']})
        self.assertEqual(projector._run['event_counts'].get('10103'), before + 1)
