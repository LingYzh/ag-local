"""Three exact native callbacks; synthetic queue tests do not open their maps."""
from copy import deepcopy
import unittest

from v5_server.business import h09_warchess as chess

SAVE = '12345678-1234-4abc-8def-123456789abc'


class WarchessNativeActionTests(unittest.TestCase):
    def setUp(self):
        self.values = {0: {'fresh_policy_version': 10}}
        before = chess.Projector(self.values)
        intent = chess.make_intent(before, 'warchess_enter', {'chapter_id': 4040101},
            1800000000, {}, self.values, save_id=SAVE)
        self.projector, _ = before.preview(intent, {}, self.values, save_id=SAVE)
        self.coord = chess.position(self.projector._run['map']['pos'])

    def test_lookup_presentation_variant_persists_identical_actual_grid_transform(self):
        for old_id, new_id, args in ((10301, 10310, [1]),
                                     (10302, 10311, [*self.coord, 1])):
            old, new = deepcopy(self.projector), deepcopy(self.projector)
            old._queue([[old_id, *args]], self.coord, None, [])
            new._queue([[new_id, *args]], self.coord, None, [])
            self.assertEqual(new._run['overlay'], old._run['overlay'])
            self.assertEqual(new._grid(self.coord), old._grid(self.coord))
            self.assertEqual(new._run['event_counts'].get(str(new_id)), 1)
            self.assertEqual((new._claims, new._rewards), ([], []))

    def test_stop_move_continues_event_queue_without_fabricating_completion(self):
        candidate = deepcopy(self.projector)
        candidate._queue([[10405], [10305, 1]], self.coord, None, [])
        self.assertTrue(candidate._run['stop'])
        self.assertEqual(candidate._grid(self.coord)['rotation'],
                         (self.projector._grid(self.coord)['rotation'] + 60) % 360)
        self.assertEqual(candidate._run['event_counts'].get('10405'), 1)
        self.assertIsNone(candidate._run['pending'])
        self.assertEqual((candidate._claims, candidate._rewards), ([], []))
        self.assertFalse(self.projector._run['stop'])

    def test_bad_parameters_reject_and_other_unverified_actions_remain_closed(self):
        for action in ([10310], [10310, 1, 2], [10310, True],
                       [10311, *self.coord], [10311, *self.coord, True], [10405, 1]):
            candidate = deepcopy(self.projector)
            before = candidate.private_state_dto()
            with self.assertRaises(ValueError):
                candidate._queue([action], self.coord, None, [])
            self.assertEqual(candidate.private_state_dto(), before)
        with self.assertRaisesRegex(ValueError, 'warchess-stage-unknown'):
            deepcopy(self.projector)._queue([[10207]], self.coord, None, [])
        for eid in (11003, 12003, 13006, 15001, 16001):
            candidate = deepcopy(self.projector)
            with self.assertRaisesRegex(ValueError, 'event-unsupported-' + str(eid)):
                candidate._queue([[eid]], self.coord, None, [])


if __name__ == '__main__':
    unittest.main()
