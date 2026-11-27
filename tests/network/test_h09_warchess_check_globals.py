"""Contract tests for warchess type-10 CHECK globals and native actions 12001/12002/13005/15002/16007."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sqlite3
import time
import unittest
from unittest.mock import patch

from v5_server.business import h09_warchess as chess
from v5_server.business import h09_warchess_hex_rules as hex_rules
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec

OWN = {'hero_info_list': [{'hero_base_info': {'id': 1084}, 'unlock': 1}]}
VALUES = {0: {'fresh_policy_version': 10}}
SAVE = '12345678-1234-4abc-8def-123456789abc'
TYPE10_MAPS = (4040601, 4040602, 4040603, 4040604, 4040605)
REFUSED_WITHOUT_ARGUMENTS_ON_CHECK_MAP = (
    10207, 11003, 11004, 11005, 11006, 12003, 13001, 13002, 13003, 13004,
    13006, 13007, 13009, 13010, 15001, 16001, 16002, 16003, 16004, 16005, 16006,
)


def forbid_rng_clock_sql():
    """Patch RNG, wall/monotonic clocks, and SQLite open to fail if invoked."""
    return (
        patch.object(chess.secrets, 'randbelow', side_effect=AssertionError('rng-forbidden')),
        patch.object(chess.secrets, 'choice', side_effect=AssertionError('rng-forbidden')),
        patch.object(time, 'time', side_effect=AssertionError('clock-forbidden')),
        patch.object(time, 'monotonic', side_effect=AssertionError('clock-forbidden')),
        patch.object(time, 'time_ns', side_effect=AssertionError('clock-forbidden')),
        patch.object(sqlite3, 'connect', side_effect=AssertionError('sql-forbidden')),
    )


class WarchessCheckGlobalsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        schema = Path(__file__).resolve().parents[2] / 'v5_server/artifacts/app307-resource321-static/schema.json'
        cls.codec = Codec(schema.read_bytes(), SCHEMA_SHA256)

    def _preview_step(self, projector, kind, body, *, receipts=()):
        tx = chess.make_intent(
            projector, kind, body, 1800000000, OWN, VALUES,
            receipts=receipts, save_id=SAVE,
        )
        candidate, dto = projector.preview(tx, OWN, VALUES, receipts=receipts, save_id=SAVE)
        for _cmd, msg, payload in dto['notifications']:
            self.codec.encode(msg, payload)
        return candidate, dto, tx

    def _enter(self, chapter_id):
        projector = chess.Projector(VALUES)
        candidate, dto, tx = self._preview_step(projector, 'warchess_enter', {'chapter_id': chapter_id})
        self.codec.encode('p49_pb.sc_49003', dto['response'])
        return candidate, dto, tx

    def _battle_win(self, projector, hero_ids=(1084,), result=1):
        pending = projector._run['pending']
        run = projector._run
        width = chess.rules.MAPS[str(run['chapter'])]['width']
        candidate, dto, _ = self._preview_step(
            projector,
            'warchess_battle_enter',
            {
                'save_id': SAVE,
                'run': run['id'],
                'chapter': run['chapter'],
                'type': 15,
                'stage_id': pending['stage_id'],
                'index': pending['pos'][1] * width + pending['pos'][0] + 1,
                'battle_times': 1,
                'activity_id': 0,
                'hero_ids': list(hero_ids),
                'bid': 2 ** 32 + run['id'] * 100000 + pending['node'] * 100 + pending['attempt'] + 1,
            },
        )
        candidate, res_dto, _ = self._preview_step(
            candidate,
            'warchess_battle_result',
            {'identity': dto['response'], 'result': result, 'characters': None},
        )
        return candidate, res_dto

    def test_enter_admits_type10_maps_keeps_5_6_7_9_closed_and_start_skips_check(self):
        for chapter_id in TYPE10_MAPS:
            with self.subTest(chapter_id=chapter_id):
                p, dto, _ = self._enter(chapter_id)
                expected_type10 = {
                    int(gid) for gid, cfg in chess.CFG['globals'].items()
                    if cfg['map_id'] == chapter_id and cfg['type'] == 10
                }
                remaining_ids = {row['id'] for row in p._run['map']['event_list']}
                self.assertTrue(expected_type10)
                self.assertTrue(expected_type10.issubset(remaining_ids))
                self.assertEqual(p._run['event_counts'].get('16007', 0), 0)

                # Cold re-enter only renders _map_wire without evaluating CHECK even when overlay tags are nonzero.
                target_cfg = next(
                    cfg for cfg in chess.CFG['globals'].values()
                    if cfg['map_id'] == chapter_id and cfg['type'] == 10
                )
                for px, pz in target_cfg['params']:
                    p._change((px, pz), tag=1)
                before_cold = p.private_state_dto()
                p2, cold_dto, _ = self._preview_step(p, 'warchess_enter', {'chapter_id': chapter_id})
                self.codec.encode('p49_pb.sc_49003', cold_dto['response'])
                self.assertEqual(p2.private_state_dto(), before_cold)

        rejected_maps = {
            row['map_id']: row['type']
            for row in chess.CFG['globals'].values()
            if row['type'] in (5, 6, 7, 9) and row['id'] not in chess.rules.DYNAMIC_EVENTS
            and row['id'] not in chess.rules.AREA_EVENTS
        }
        self.assertEqual(len(rejected_maps), 7)
        for chapter_id in sorted(rejected_maps):
            with self.subTest(rejected_chapter=chapter_id):
                p = chess.Projector(VALUES)
                before = p.private_state_dto()
                with self.assertRaises(ValueError) as caught:
                    self._preview_step(p, 'warchess_enter', {'chapter_id': chapter_id})
                self.assertRegex(
                    str(caught.exception),
                    r'warchess-(global-unsupported-(5|6|7|9)|story-prerequisite|chapter-predecessor)',
                )
                self.assertEqual(p.private_state_dto(), before)

        for unsupported_kind in (5, 6, 7, 9):
            with self.subTest(synthetic_global_kind=unsupported_kind):
                with patch.dict(chess.CFG['globals'], {
                    '990500': {
                        'id': 990500, 'map_id': 4040101, 'type': unsupported_kind,
                        'sub_type': 1001, 'params': [1], 'event_list': [], 'event_list2': '',
                    },
                }):
                    p = chess.Projector(VALUES)
                    before = p.private_state_dto()
                    with self.assertRaisesRegex(ValueError, f'warchess-global-unsupported-{unsupported_kind}'):
                        self._preview_step(p, 'warchess_enter', {'chapter_id': 4040101})
                    self.assertEqual(p.private_state_dto(), before)

        # Synthetic start=True check must stay False even when all configured coords already have nonzero tag.
        p, _, _ = self._enter(4040101)
        g_id = 990001
        with patch.dict(chess.CFG['globals'], {
            str(g_id): {
                'id': g_id, 'map_id': 4040101, 'type': 10, 'sub_type': 1001,
                'params': [[17, 1]], 'event_list': [[10311, 18, 2, 1]], 'event_list2': '',
            },
        }):
            p._run['map']['event_list'].append({'id': g_id, 'progress': 0})
            p._change((17, 1), tag=1)
            before = p.private_state_dto()
            p._globals(start=True)
            self.assertEqual(p.private_state_dto(), before)

    def test_check_condition_any_coord_match_and_all_nonzero_tags(self):
        p, _, _ = self._enter(4040101)
        # Spawn=(17,1), walkable neighbors=(18,2),(18,1); interactive neighbor (18,3) from (18,2).
        g_id = 990002
        fake_globals = {
            str(g_id): {
                'id': g_id, 'map_id': 4040101, 'type': 10, 'sub_type': 1001,
                'params': [[18, 1], [18, 2]],
                'event_list': [[16007, 18, 2, 1], [10311, 17, 2, 1]],
                'event_list2': '',
            },
        }
        with patch.dict(chess.CFG['globals'], fake_globals):
            p._run['map']['event_list'].append({'id': g_id, 'progress': 0})
            p._change((18, 1), tag=1)

            # Only one of two coords has nonzero tag -> moving onto (18, 1) must NOT trigger.
            p, _, _ = self._preview_step(p, 'warchess_move', {'path': [chess.pos(18, 1)]})
            self.assertIn({'id': g_id, 'progress': 0}, p._run['map']['event_list'])
            self.assertEqual(p._grid((17, 2))['tag'], 0)

        # Both coords nonzero, but executing_coord does not match -> does NOT trigger; matching EITHER coord triggers.
        p2, _, _ = self._enter(4040101)
        with patch.dict(chess.CFG['globals'], fake_globals):
            p2._run['map']['event_list'].append({'id': g_id, 'progress': 0})
            p2._change((18, 1), tag=1)
            p2._change((18, 2), tag=1)
            p2, _, _ = self._preview_step(p2, 'warchess_move', {'path': [chess.pos(17, 2)]})
            self.assertIn({'id': g_id, 'progress': 0}, p2._run['map']['event_list'])
            self.assertEqual(p2._run['event_counts'].get('16007', 0), 0)

            p2, _, _ = self._preview_step(p2, 'warchess_move', {'path': [chess.pos(18, 2)]})
            self.assertNotIn({'id': g_id, 'progress': 0}, p2._run['map']['event_list'])
            self.assertEqual(p2._grid((17, 2))['tag'], 1)
            self.assertEqual(p2._run['event_counts'].get('16007'), 1)
            self.assertEqual(p2._run['event_counts'].get('10311'), 1)

        p3, _, _ = self._enter(4040101)
        with patch.dict(chess.CFG['globals'], fake_globals):
            p3._run['map']['event_list'].append({'id': g_id, 'progress': 0})
            p3._change((18, 1), tag=1)
            p3._change((18, 2), tag=1)
            p3, _, _ = self._preview_step(p3, 'warchess_move', {'path': [chess.pos(18, 1)]})
            self.assertNotIn({'id': g_id, 'progress': 0}, p3._run['map']['event_list'])
            self.assertEqual(p3._grid((17, 2))['tag'], 1)

    def test_status_rotation_or_tag0_overlay_never_triggers_check(self):
        # Verify base tile with nonzero status is never treated as changed via _grid fallback.
        p_status, _, _ = self._enter(4040100)
        self.assertFalse(p_status._grid_is_changed((8, 8)))
        self.assertGreater(p_status._grid((8, 8))['status'], 0)

        p, _, _ = self._enter(4040101)
        g_id = 990003

        with patch.dict(chess.CFG['globals'], {
            str(g_id): {
                'id': g_id, 'map_id': 4040101, 'type': 10, 'sub_type': 1001,
                'params': [[18, 2]], 'event_list': [[16007, 18, 2, 1]], 'event_list2': '',
            },
        }):
            p._run['map']['event_list'].append({'id': g_id, 'progress': 0})

            # State change with tag=0 and rotation change with tag=0 both populate run.overlay with tag==0.
            p._queue([[10304, 18, 2, [1, 2]], [10306, 18, 2, 1]], (18, 2), None, [])
            self.assertEqual(p._run['overlay']['18,2']['tag'], 0)
            self.assertNotEqual(p._run['overlay']['18,2']['state'], 0)
            self.assertNotEqual(p._run['overlay']['18,2']['rotation'], 0)
            self.assertFalse(p._grid_is_changed((18, 2)))

            p, _, _ = self._preview_step(p, 'warchess_move', {'path': [chess.pos(18, 2)]})
            self.assertIn({'id': g_id, 'progress': 0}, p._run['map']['event_list'])
            self.assertEqual(p._run['event_counts'].get('16007', 0), 0)

            # Set nonzero tag then reset back to tag=0 via 10311 -> must not trigger.
            p._queue([[10311, 18, 2, 1], [10311, 18, 2, 0]], (18, 2), None, [])
            self.assertEqual(p._run['overlay']['18,2']['tag'], 0)
            self.assertFalse(p._grid_is_changed((18, 2)))
            p._globals(executing_coord=(18, 2))
            self.assertIn({'id': g_id, 'progress': 0}, p._run['map']['event_list'])

    def test_duplicate_step0_skipped_and_adjacent_interact_uses_target_coord(self):
        p, _, _ = self._enter(4040101)
        # Walk to (18, 2), adjacent to interactive tile (18, 3) (pool 1021803 sets (18,3) tag=1).
        p, _, _ = self._preview_step(p, 'warchess_move', {'path': [chess.pos(18, 2)]})

        g_pos_id = 990004
        g_adj_id = 990005
        with patch.dict(chess.CFG['globals'], {
            str(g_pos_id): {
                'id': g_pos_id, 'map_id': 4040101, 'type': 10, 'sub_type': 1001,
                'params': [[18, 2]], 'event_list': [[16007, 18, 2, 9]], 'event_list2': '',
            },
            str(g_adj_id): {
                'id': g_adj_id, 'map_id': 4040101, 'type': 10, 'sub_type': 1001,
                'params': [[18, 3]], 'event_list': [[16007, 18, 3, 2], [10311, 17, 2, 1]], 'event_list2': '',
            },
        }):
            p._run['map']['event_list'].extend([
                {'id': g_pos_id, 'progress': 0},
                {'id': g_adj_id, 'progress': 0},
            ])
            p._change((18, 2), tag=1)

            # Duplicate step 0 (target == current == (18, 2)) must NOT trigger g_pos_id.
            p, _, _ = self._preview_step(p, 'warchess_move', {'path': [chess.pos(18, 2)]})
            self.assertIn({'id': g_pos_id, 'progress': 0}, p._run['map']['event_list'])

            # Adjacent interact on (18, 3) from (18, 2): executes with executing_coord=(18, 3) (NOT (18, 2)!).
            # Must trigger g_adj_id (since pool 1021803 sets (18,3) tag=1) and must NOT trigger g_pos_id!
            p, _, _ = self._preview_step(p, 'warchess_interact', {'pos': chess.pos(18, 3), 'param': 0, 'type': 1})
            self.assertNotIn({'id': g_adj_id, 'progress': 0}, p._run['map']['event_list'])
            self.assertIn({'id': g_pos_id, 'progress': 0}, p._run['map']['event_list'])
            self.assertEqual(p._grid((17, 2))['tag'], 1)
            self.assertEqual(p._run['event_counts'].get('16007'), 1)
            self.assertEqual(p._run['event_counts'].get('10311'), 1)

    def test_pending_blocks_check_until_queue_finishes_and_defeat_or_quit_skips(self):
        p, _, _ = self._enter(4040101)
        p, _, _ = self._preview_step(p, 'warchess_move', {'path': [chess.pos(18, 2)]})
        p, _, _ = self._preview_step(p, 'warchess_interact', {'pos': chess.pos(18, 3), 'param': 0, 'type': 1})
        p, _, _ = self._preview_step(p, 'warchess_move', {'path': [chess.pos(18, 3)]})

        # Custom pool on (18, 4) sets (18,4) tag=1 BEFORE battle, then triggers battle (10201),
        # and in rest triggers artifact (10202) BEFORE completing the queue!
        g_id = 990006
        pool_id = str(chess.rules.MAPS['4040101']['tiles']['18,4']['paramList'][0])
        patched_pool = deepcopy(chess.CFG['pools'][pool_id])
        patched_pool['event_group'] = [[10310, 1], [10201, 4040101, [0, 0]], [10202, 1]]

        with patch.dict(chess.CFG['pools'], {pool_id: patched_pool}), \
             patch.dict(chess.CFG['globals'], {
                 str(g_id): {
                     'id': g_id, 'map_id': 4040101, 'type': 10, 'sub_type': 1001,
                     'params': [[18, 4]], 'event_list': [[16007, 18, 4, 3], [10311, 17, 2, 1]], 'event_list2': '',
                 },
             }):
            p._run['map']['event_list'].append({'id': g_id, 'progress': 0})

            # Interact starts battle pending; even though 10310 already set (18,4) tag=1, CHECK must NOT fire!
            p, _, _ = self._preview_step(p, 'warchess_interact', {'pos': chess.pos(18, 4), 'param': 0, 'type': 1})
            self.assertEqual(p._run['pending']['kind'], 'battle')
            self.assertEqual(p._grid((18, 4))['tag'], 1)
            self.assertIn({'id': g_id, 'progress': 0}, p._run['map']['event_list'])
            self.assertEqual(p._run['event_counts'].get('16007', 0), 0)

            # Battle defeat (result=2) clears battle attempt only, pending stays, CHECK must NOT fire.
            p_defeat, _ = self._battle_win(p, result=2)
            self.assertIsNotNone(p_defeat._run['pending'])
            self.assertIn({'id': g_id, 'progress': 0}, p_defeat._run['map']['event_list'])

            # Quit while pending also must NOT fire CHECK.
            p_quit, _, _ = self._preview_step(deepcopy(p_defeat), 'warchess_quit', {})
            self.assertIsNone(p_quit._run)

            # Battle victory (result=1) continues rest -> hits 10202 artifact pending -> CHECK STILL must NOT fire!
            p_win, _ = self._battle_win(p_defeat, result=1)
            self.assertEqual(p_win._run['pending']['kind'], 'artifact')
            self.assertIn({'id': g_id, 'progress': 0}, p_win._run['map']['event_list'])
            self.assertEqual(p_win._run['event_counts'].get('16007', 0), 0)

            # Querying pending artifact prompt (param=0) must NOT fire CHECK.
            p_repoll, _, _ = self._preview_step(
                p_win, 'warchess_interact', {'pos': chess.pos(18, 4), 'param': 0, 'type': 1},
            )
            self.assertIn({'id': g_id, 'progress': 0}, p_repoll._run['map']['event_list'])

            # Resolving artifact choice completes queue (pending is now None) -> CHECK fires with coord=(18,4)!
            selected_choice = p_win._run['pending']['choices'][0]
            p_done, _, _ = self._preview_step(
                p_win, 'warchess_interact',
                {'pos': chess.pos(18, 4), 'param': selected_choice, 'type': 1},
            )
            self.assertIsNone(p_done._run['pending'])
            self.assertNotIn({'id': g_id, 'progress': 0}, p_done._run['map']['event_list'])
            self.assertEqual(p_done._grid((17, 2))['tag'], 1)
            self.assertEqual(p_done._run['event_counts'].get('16007'), 1)
            self.assertEqual(p_done._run['event_counts'].get('10311'), 1)

        # Also check battle_result win ending queue immediately with pending=None triggers CHECK with pending['pos'].
        p_direct, _, _ = self._enter(4040101)
        p_direct, _, _ = self._preview_step(p_direct, 'warchess_move', {'path': [chess.pos(18, 2)]})
        p_direct, _, _ = self._preview_step(p_direct, 'warchess_interact', {'pos': chess.pos(18, 3), 'param': 0, 'type': 1})
        p_direct, _, _ = self._preview_step(p_direct, 'warchess_move', {'path': [chess.pos(18, 3)]})
        with patch.dict(chess.CFG['globals'], {
            str(g_id): {
                'id': g_id, 'map_id': 4040101, 'type': 10, 'sub_type': 1001,
                'params': [[18, 4]], 'event_list': [[16007, 18, 4, 5]], 'event_list2': '',
            },
        }):
            p_direct._run['map']['event_list'].append({'id': g_id, 'progress': 0})
            p_direct, _, _ = self._preview_step(p_direct, 'warchess_interact', {'pos': chess.pos(18, 4), 'param': 0, 'type': 1})
            self.assertIn({'id': g_id, 'progress': 0}, p_direct._run['map']['event_list'])
            p_direct, _ = self._battle_win(p_direct)
            self.assertNotIn({'id': g_id, 'progress': 0}, p_direct._run['map']['event_list'])
            self.assertEqual(p_direct._run['event_counts'].get('16007'), 1)

    def test_once_removal_and_duplicate_requests_never_retrigger(self):
        p, _, _ = self._enter(4040101)
        g_id = 990007
        with patch.dict(chess.CFG['globals'], {
            str(g_id): {
                'id': g_id, 'map_id': 4040101, 'type': 10, 'sub_type': 1001,
                'params': [[18, 2]], 'event_list': [[16007, 18, 2, 1], [10311, 17, 2, 1]], 'event_list2': '',
            },
        }):
            p._run['map']['event_list'].append({'id': g_id, 'progress': 0})
            p._change((18, 2), tag=1)

            p, _, _ = self._preview_step(p, 'warchess_move', {'path': [chess.pos(18, 2)]})
            self.assertNotIn({'id': g_id, 'progress': 0}, p._run['map']['event_list'])
            self.assertEqual(p._run['event_counts'].get('16007'), 1)
            self.assertEqual(p._run['event_counts'].get('10311'), 1)

            # Move away and move back onto (18, 2), plus cold re-enter: CHECK must NOT re-trigger.
            p, _, _ = self._preview_step(p, 'warchess_move', {'path': [chess.pos(17, 1)]})
            p, _, _ = self._preview_step(p, 'warchess_move', {'path': [chess.pos(18, 2)]})
            p, _, _ = self._preview_step(p, 'warchess_enter', {'chapter_id': 4040101})
            self.assertEqual(p._run['event_counts'].get('16007'), 1)
            self.assertEqual(p._run['event_counts'].get('10311'), 1)

    def test_clear_actions_12001_12002_15002_clear_list_only_without_executing(self):
        p, _, _ = self._enter(4040101)
        fake_globals = {
            '991006': {
                'id': 991006, 'map_id': 4040101, 'type': 6, 'sub_type': 1001,
                'params': [1], 'event_list': [[16001, 1], [10311, 17, 2, 1]], 'event_list2': '',
            },
            '991007': {
                'id': 991007, 'map_id': 4040101, 'type': 7, 'sub_type': 1001,
                'params': [1], 'event_list': [[16001, 2], [10311, 18, 1, 1]], 'event_list2': '',
            },
            '991010': {
                'id': 991010, 'map_id': 4040101, 'type': 10, 'sub_type': 1001,
                'params': [[18, 2]], 'event_list': [[15002, 10], [16007, 18, 2, 1]], 'event_list2': '',
            },
            '991011': {
                'id': 991011, 'map_id': 4040101, 'type': 10, 'sub_type': 1001,
                'params': [[18, 2]], 'event_list': [[10311, 17, 2, 1]], 'event_list2': '',
            },
        }
        with patch.dict(chess.CFG['globals'], fake_globals):
            # 12001 removes only type 6 rows; 12002 removes only type 7 rows; never executes removed event_list.
            p1 = deepcopy(p)
            before_counts = dict(p1._run['event_counts'])
            p1._run['map']['event_list'] = [
                {'id': 991006, 'progress': 0},
                {'id': 991007, 'progress': 0},
                {'id': 991010, 'progress': 0},
            ]
            p1._queue([[12001]], (17, 1), None, [])
            self.assertEqual([r['id'] for r in p1._run['map']['event_list']], [991007, 991010])
            self.assertEqual(p1._run['event_counts'], {**before_counts, '12001': 1})
            self.assertEqual(p1._run['overlay'], {})
            self.assertEqual((p1._claims, p1._rewards), ([], []))

            p1._queue([[12002]], (17, 1), None, [])
            self.assertEqual([r['id'] for r in p1._run['map']['event_list']], [991010])
            self.assertEqual(p1._run['event_counts'], {**before_counts, '12001': 1, '12002': 1})

            # 15002(type) clears matching type rows mid-_globals dispatch so later ready CHECK is skipped.
            p2 = deepcopy(p)
            p2._run['map']['event_list'] = [
                {'id': 991006, 'progress': 0},
                {'id': 991010, 'progress': 0},
                {'id': 991011, 'progress': 0},
            ]
            p2._queue([[15002, 6]], (17, 1), None, [])
            self.assertEqual([r['id'] for r in p2._run['map']['event_list']], [991010, 991011])

            p2._change((18, 2), tag=1)
            p2, _, _ = self._preview_step(p2, 'warchess_move', {'path': [chess.pos(18, 2)]})
            # 991010 fired and ran [15002, 10] + [16007]; 991011 was cleared before evaluation so 10311 did NOT run!
            self.assertEqual([r['id'] for r in p2._run['map']['event_list']], [])
            self.assertEqual(p2._run['event_counts'].get('15002'), 2)
            self.assertEqual(p2._run['event_counts'].get('16007'), 1)
            self.assertEqual(p2._run['event_counts'].get('10311', 0), 0)
            self.assertEqual(p2._grid((17, 2))['tag'], 0)

    def test_13005_stops_remaining_move_path_but_continues_current_queue(self):
        # 4040601 walkable 2-step path: (3,9) -> (4,10) -> (5,11).
        # Make (4,10) hex interact==2 via patched pool so moving along [(4,10), (5,11)] hits 13005 on step 0.
        p, _, _ = self._enter(4040601)
        tile_4_10 = deepcopy(chess.rules.MAPS['4040601']['tiles']['4,10'])
        tile_5_11 = deepcopy(chess.rules.MAPS['4040601']['tiles']['5,11'])
        # Copy an existing interact==2 walkable typeID if available or patch lookup_hex? Better: patch tiles paramList
        # and native_hex.DATA or use a real interact==2 tile on 4040101! Let's patch MAPS tiles cleanly or _hex!
        # Wait: let's avoid patching _hex; patch a real interact==2 walkable typeID into a copied tile dict via patch.dict on tiles.
        auto_type = next(
            int(k) for k, v in hex_rules.DATA.items()
            if v['move'] > 0 and v['interact'] == 2 and int(k) < 100000
        )
        tile_4_10_mod = {**tile_4_10, 'typeID': auto_type, 'status': 0, 'paramList': [995001]}
        tile_5_11_mod = {**tile_5_11, 'typeID': auto_type, 'status': 0, 'paramList': [995002]}
        g_step2 = 990008
        with patch.dict(chess.rules.MAPS['4040601']['tiles'], {'4,10': tile_4_10_mod, '5,11': tile_5_11_mod}), \
             patch.dict(chess.CFG['pools'], {
                 '995001': {'id': 995001, 'event_group': [[13005], [16007, 4, 10, 1], [10311, 5, 11, 1]],
                            'event_group_second': '', 'event_group_third': '', 'click_form': ''},
                 '995002': {'id': 995002, 'event_group': [[16007, 5, 11, 9]],
                            'event_group_second': '', 'event_group_third': '', 'click_form': ''},
             }), \
             patch.dict(chess.CFG['globals'], {
                 str(g_step2): {
                     'id': g_step2, 'map_id': 4040601, 'type': 10, 'sub_type': 1001,
                     'params': [[5, 11]], 'event_list': [[16007, 5, 11, 2]], 'event_list2': '',
                 },
             }):
            p._run['map']['event_list'].append({'id': g_step2, 'progress': 0})
            before_10311 = p._run['event_counts'].get('10311', 0)
            p, _, _ = self._preview_step(
                p, 'warchess_move', {'path': [chess.pos(4, 10), chess.pos(5, 11)]},
            )
            self.assertTrue(p._run['stop'])
            self.assertEqual(chess.position(p._run['map']['pos']), (4, 10))
            self.assertEqual(p._run['event_counts'].get('13005'), 1)
            self.assertEqual(p._run['event_counts'].get('16007'), 1)
            self.assertEqual(p._run['event_counts'].get('10311'), before_10311 + 1)
            # Even though 10311 gave (5,11) tag=1, step 2 never ran so g_step2 did NOT trigger!
            self.assertIn({'id': g_step2, 'progress': 0}, p._run['map']['event_list'])

    def test_16007_pure_presentation_strict_params_and_invalid_actions_are_rejected(self):
        p, _, _ = self._enter(4040601)
        coord = (3, 9)
        before_map = deepcopy(p._run['map'])
        before_overlay = deepcopy(p._run['overlay'])
        before_events = deepcopy(p._run['events'])
        before_counts = deepcopy(p._run['counts'])

        for anim in (0, 1, 0xffffffff):
            cand = deepcopy(p)
            cand._queue([[16007, 4, 10, anim], [10311, 6, 12, 3]], coord, None, [])
            self.assertEqual(cand._run['map'], before_map)
            self.assertEqual(cand._run['events'], before_events)
            self.assertEqual(cand._run['counts'], before_counts)
            self.assertEqual((cand._claims, cand._rewards), ([], []))
            self.assertNotEqual(cand._run['overlay'], before_overlay)
            self.assertEqual(cand._grid((6, 12))['tag'], 3)
            self.assertEqual(cand._run['event_counts'].get('16007'), 1)

        with self.assertRaisesRegex(ValueError, 'warchess-outside-map'):
            deepcopy(p)._queue([[16007, 999, 999, 1]], coord, None, [])

        bad_actions = (
            [12001, 1], [12001, True],
            [12002, 0], [12002, False],
            [13005, 1], [13005, False],
            [15002], [15002, 6, 7], [15002, True], [15002, False], [15002, -1], [15002, 1.0], [15002, 0x100000000],
            [16007], [16007, 3, 9], [16007, 3, 9, 1, 2],
            [16007, True, 9, 1], [16007, 3, False, 1], [16007, 3, 9, True],
            [16007, 3, 9, -1], [16007, 3, 9, 0x100000000], [16007, 1.0, 9, 1],
        )
        for action in bad_actions:
            with self.subTest(bad_action=action):
                cand = deepcopy(p)
                snapshot = cand.private_state_dto()
                with self.assertRaisesRegex(ValueError, 'warchess-event-parameters'):
                    cand._queue([action], coord, None, [])
                self.assertEqual(cand.private_state_dto(), snapshot)

        for bad_exec in (True, (True, 1), (1,), '1,2'):
            with self.assertRaisesRegex(ValueError, 'warchess-position'):
                deepcopy(p)._globals(executing_coord=bad_exec)

        with patch.dict(chess.CFG['globals'], {
            '999001': {'id': 999001, 'map_id': 4040601, 'type': 10, 'sub_type': 1001, 'params': [], 'event_list': [], 'event_list2': ''},
        }):
            cand = deepcopy(p)
            cand._run['map']['event_list'].append({'id': 999001, 'progress': 0})
            with self.assertRaisesRegex(ValueError, 'warchess-global-config'):
                cand._globals(executing_coord=coord)

        # Failed move path must not evaluate CHECK globals either.
        with patch.dict(chess.CFG['globals'], {
            '999002': {'id': 999002, 'map_id': 4040601, 'type': 10, 'sub_type': 1001, 'params': [[4, 10]], 'event_list': [[16007, 4, 10, 1]], 'event_list2': ''},
        }):
            cand = deepcopy(p)
            cand._run['map']['event_list'].append({'id': 999002, 'progress': 0})
            cand._change((4, 10), tag=1)
            snap = cand.private_state_dto()
            with self.assertRaisesRegex(ValueError, 'warchess-path-invalid'):
                self._preview_step(cand, 'warchess_move', {'path': [chess.pos(4, 10), chess.pos(999, 999)]})
            self.assertEqual(cand.private_state_dto(), snap)

        # Synthetic type-10 CHECK whose event_list produces pending keeps hard-fail gate.
        with patch.dict(chess.CFG['globals'], {
            '999003': {
                'id': 999003, 'map_id': 4040601, 'type': 10, 'sub_type': 1001,
                'params': [[4, 10]], 'event_list': [[10206]], 'event_list2': '',
            },
        }):
            cand = deepcopy(p)
            cand._run['map']['event_list'].append({'id': 999003, 'progress': 0})
            cand._change((4, 10), tag=3)
            with self.assertRaisesRegex(ValueError, 'warchess-global-pending-unsupported'):
                cand._globals(executing_coord=(4, 10))

        # These actions have no valid empty-argument form on the CHECK map.
        self.assertEqual(len(REFUSED_WITHOUT_ARGUMENTS_ON_CHECK_MAP), 21)
        for eid in REFUSED_WITHOUT_ARGUMENTS_ON_CHECK_MAP:
            with self.subTest(unsupported_eid=eid):
                cand = deepcopy(p)
                reason = 'warchess-stage-unknown' if eid == 10207 else 'warchess-event-unsupported-' + str(eid)
                with self.assertRaisesRegex(ValueError, reason):
                    cand._queue([[eid]], coord, None, [])

    def test_input_immutability_and_deterministic_prepare_cold_replay_without_rng_clock_sql(self):
        guards = forbid_rng_clock_sql()
        with guards[0], guards[1], guards[2], guards[3], guards[4], guards[5]:
            own = deepcopy(OWN)
            values = deepcopy(VALUES)
            receipts = ()
            req_enter = {'chapter_id': 4040601}
            req_move_1 = {'path': [chess.pos(4, 10), chess.pos(5, 11)]}
            req_move_2 = {'path': [chess.pos(4, 10)]}

            p0 = chess.Projector(values)
            p1, dto1, tx1 = self._preview_step(p0, 'warchess_enter', req_enter, receipts=receipts)
            p2, dto2, tx2 = self._preview_step(p1, 'warchess_move', req_move_1, receipts=receipts)
            p3, dto3, tx3 = self._preview_step(p2, 'warchess_move', req_move_2, receipts=receipts)
            p4, dto4, tx4 = self._preview_step(p3, 'warchess_enter', req_enter, receipts=receipts)

            # Inputs must remain completely unmutated.
            self.assertEqual(own, OWN)
            self.assertEqual(values, VALUES)
            self.assertEqual(req_enter, {'chapter_id': 4040601})
            self.assertEqual(req_move_1, {'path': [chess.pos(4, 10), chess.pos(5, 11)]})
            self.assertEqual(req_move_2, {'path': [chess.pos(4, 10)]})

            # Cold replay with identical intents produces byte-identical DTO and wire render without RNG/clock/SQL.
            c0 = chess.Projector(values)
            c1, cdto1 = c0.preview(deepcopy(tx1), own, values, receipts=receipts, save_id=SAVE)
            c2, cdto2 = c1.preview(deepcopy(tx2), own, values, receipts=receipts, save_id=SAVE)
            c3, cdto3 = c2.preview(deepcopy(tx3), own, values, receipts=receipts, save_id=SAVE)
            c4, cdto4 = c3.preview(deepcopy(tx4), own, values, receipts=receipts, save_id=SAVE)

            self.assertEqual((cdto1, cdto2, cdto3, cdto4), (dto1, dto2, dto3, dto4))
            self.assertEqual(c4.private_state_dto(), p4.private_state_dto())
            self.assertEqual(c4.render_into({}), p4.render_into({}))
            self.assertEqual(c4.replay_into({}), p4.replay_into({}))

            # Also verify deterministic cold replay with a CHECK triggering 16007 + 10311 + 15002 + 13005.
            g_id = 990009
            with patch.dict(chess.CFG['globals'], {
                str(g_id): {
                    'id': g_id, 'map_id': 4040601, 'type': 10, 'sub_type': 1001,
                    'params': [[4, 10]], 'event_list': [[15002, 6], [16007, 6, 12, 1], [10311, 6, 12, 3], [13005]],
                    'event_list2': '',
                },
            }):
                a_init, _, _ = self._preview_step(chess.Projector(values), 'warchess_enter', {'chapter_id': 4040601})
                a_init._run['map']['event_list'].append({'id': g_id, 'progress': 0})
                # Extend tag 3 on 4040601 is typeID=10101, status=0 (walkable move=1).
                a_init._change((4, 10), tag=3)
                snapshot = a_init.private_state_dto()

                tx_step = chess.make_intent(a_init, 'warchess_move', {'path': [chess.pos(4, 10), chess.pos(5, 11)]},
                                            1800000000, own, values, save_id=SAVE)
                run_a, res_a = a_init.preview(deepcopy(tx_step), own, values, save_id=SAVE)

                b_init = chess.Projector(values)
                b_init._provider = deepcopy(snapshot['provider'])
                b_init._next_run = snapshot['next_run']
                b_init._run = deepcopy(snapshot['run'])
                b_init._fresh = snapshot['fresh']
                run_b, res_b = b_init.preview(deepcopy(tx_step), own, values, save_id=SAVE)

                self.assertEqual(res_a, res_b)
                self.assertEqual(run_a.private_state_dto(), run_b.private_state_dto())
                run_b.validate_current()
                self.assertEqual(chess.position(run_b._run['map']['pos']), (4, 10))
                self.assertEqual(run_b._grid((6, 12))['tag'], 3)

    def test_static_validation_of_all_32_real_type10_configs_and_rules_contract(self):
        type10_rows = [(gid, cfg) for gid, cfg in chess.CFG['globals'].items() if cfg['type'] == 10]
        self.assertEqual(len(type10_rows), 32)

        coords_by_map = {}
        projectors = {cid: self._enter(cid)[0] for cid in TYPE10_MAPS}
        for gid, cfg in type10_rows:
            cid = cfg['map_id']
            self.assertIn(cid, TYPE10_MAPS)
            self.assertEqual(cfg['sub_type'], 1001)
            self.assertEqual(cfg['event_list2'], '')
            native = chess.rules.MAPS[str(cid)]

            self.assertIsInstance(cfg['params'], list)
            self.assertTrue(cfg['params'])
            for pair in cfg['params']:
                self.assertEqual(len(pair), 2)
                self.assertTrue(all(type(v) is int for v in pair))
                key = f'{pair[0]},{pair[1]}'
                self.assertIn(key, native['tiles'])
                self.assertNotIn(tuple(pair), coords_by_map.setdefault(cid, set()), (cid, gid, pair))
                coords_by_map[cid].add(tuple(pair))

            for action in cfg['event_list']:
                self.assertIn(action[0], (16007, 10311))
                self.assertEqual(len(action), 4)
                self.assertIn(f'{action[1]},{action[2]}', native['tiles'])
                if action[0] == 10311:
                    self.assertTrue(0 <= action[3] <= len(native['extend']))

            trial = deepcopy(projectors[cid])
            trial._queue(cfg['event_list'], chess.rules.SPAWN[cid], None, [])
            self.assertIsNone(trial._run['pending'])

        # Rules document & SHA256 pin verification.
        self.assertEqual(
            chess.SEED_RULES_SHA256,
            'c957aae203246085559c1afaebccc62e6767a51c106adf77d550cdde65a79e87',
        )
        self.assertEqual(chess.RULES_DOCUMENT['version'], 5)
        expected_sha = hashlib.sha256(
            json.dumps(chess.RULES_DOCUMENT, sort_keys=True, separators=(',', ':')).encode()
        ).hexdigest()
        self.assertEqual(chess.RULES_SHA256, expected_sha)
        for eid in REFUSED_WITHOUT_ARGUMENTS_ON_CHECK_MAP:
            self.assertIn(str(eid), chess.RULES_DOCUMENT['unsupported'])


if __name__ == '__main__':
    unittest.main()
