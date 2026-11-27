from copy import deepcopy
import unittest

from v5_server.business import h09_teaching_progress as progress
from v5_server.business import h09_teaching_tasks as tasks


class TeachingTaskTests(unittest.TestCase):
    def test_unknown_zero_exact_owner_orphan_and_repeat_counts(self):
        self.assertEqual(len(tasks.TASK_IDS), 8)
        self.assertEqual(tasks.lower_bounds({}), {})
        self.assertTrue(all(value == 0 for value in tasks.lower_bounds(progress.fresh_providers()).values()))
        values = {47001: {'base_stage_list': [
            {'id': 4020007, 'clear_times': 3}, {'id': 4020001, 'clear_times': 2},
            {'id': 6020304, 'clear_times': 999}]},
            47003: {'hero_teaching_list': [
                {'hero_id': 1170, 'stage_list': [{'id': 4031170, 'clear_times': 2}]},
                {'hero_id': 1084, 'stage_list': [{'id': 4031170, 'clear_times': 9}]},
            ]}}
        bounds = tasks.lower_bounds(values)
        self.assertEqual(bounds[40102], 5)
        self.assertEqual(bounds[160173], 5)
        self.assertEqual(bounds[160160], 1)
        self.assertEqual(bounds[160225], 1)
        first = progress.apply_win(4031011, values)
        values[first['command']] = first['provider']
        self.assertEqual(tasks.lower_bounds(values)[160160], 2)

    def test_claimed_expired_larger_unknown_and_mutable_inputs_are_preserved(self):
        values = progress.fresh_providers()
        values[47001]['base_stage_list'][0]['clear_times'] = 5
        rows = [
            {'id': 40102, 'progress': 0, 'complete_flag': 0, 'expired_timestamp': 0},
            {'id': 160173, 'progress': 1, 'complete_flag': 1, 'expired_timestamp': 0},
            {'id': 160036, 'progress': 2, 'complete_flag': 0, 'expired_timestamp': 9},
            {'id': 160093, 'progress': 9, 'complete_flag': 0, 'expired_timestamp': 0},
        ]
        before = deepcopy(rows)
        projected = tasks.project_rows(values, rows, 10)
        self.assertEqual(projected[0]['progress'], 5)
        self.assertEqual(projected[1:], rows[1:])
        self.assertEqual(rows, before)
        self.assertEqual(tasks.project_rows({}, rows, 10), rows)
        projected[0]['progress'] = 99
        self.assertEqual(rows, before)
        bad = deepcopy(rows)
        bad[0]['progress'] = True
        with self.assertRaises(ValueError):
            tasks.project_rows(values, bad, 10)


if __name__ == '__main__':
    unittest.main()
