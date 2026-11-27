from copy import deepcopy
import unittest

from v5_server.business import h09_hodur as engine
from v5_server.business import h09_hodur_tasks as tasks


class HodurTaskTests(unittest.TestCase):
    def state(self):
        return engine.init('12345678-1234-4234-8234-123456789abc', 1794603600)

    def test_fresh_native_level_gate_zero_rows_and_inherited_unknown_are_distinct(self):
        self.assertEqual(tasks.project_tasks(None, [], 1794603600, fresh=False, user_level=80), [])
        self.assertEqual(tasks.project_tasks(None, [], 1794603600, fresh=True, user_level=29), [])
        result = tasks.project_tasks(None, [], 1794603600, fresh=True, user_level=30)
        self.assertEqual([row['id'] for row in result], sorted(tasks.TASK_IDS))
        self.assertTrue(all(row['progress'] == row['complete_flag'] == row['expired_timestamp'] == 0
                            for row in result))
        self.assertEqual(tasks.project_tasks(None, [], 1794603600, fresh=True, user_level=100), result)
        self.assertEqual(tasks.lower_bounds(self.state()), dict.fromkeys(tasks.TASK_IDS, 0))

    def test_captured_history_and_reset_keep_true_bounds_without_claim_or_reward(self):
        state = engine.init('12345678-1234-4234-8234-123456789abc', 1794603600,
                            origin='captured', captured={
                                'normal': {'1': {'clears': {'5310219': 0}}}})
        rows = [{'id': 60529, 'progress': 0, 'complete_flag': 0, 'expired_timestamp': 0},
                {'id': 60530, 'progress': 1, 'complete_flag': 1, 'expired_timestamp': 0},
                {'id': 60531, 'progress': 0, 'complete_flag': 0, 'expired_timestamp': 1},
                {'id': 60532, 'progress': 7, 'complete_flag': 0, 'expired_timestamp': 0}]
        original_state, original_rows = deepcopy(state), deepcopy(rows)
        projected = tasks.project_tasks(state, rows, 1794603600, fresh=False, user_level=80)
        self.assertEqual(projected[0]['progress'], 1)
        self.assertEqual(projected[0]['complete_flag'], 0)
        self.assertEqual(projected[1:], rows[1:])
        self.assertEqual((state, rows), (original_state, original_rows))
        self.assertEqual(tasks.project_tasks(state, [], 1794603600, fresh=False, user_level=80), [])

    def test_strict_rows_context_and_catalog_are_bounded(self):
        with self.assertRaises(ValueError):
            tasks.project_tasks(self.state(), [], 1794603599, fresh=True, user_level=30)
        for kwargs in ({'fresh': 1, 'user_level': 30}, {'fresh': True, 'user_level': True},
                       {'fresh': True, 'user_level': 101}):
            with self.assertRaises(ValueError):
                tasks.project_tasks(None, [], 1794603600, **kwargs)
        row = {'id': 60529, 'progress': 0, 'complete_flag': 0, 'expired_timestamp': 0}
        for rows in ([row, row], [dict(row, id=True)], [dict(row, progress=True)],
                     [dict(row, id=40700001)], [dict(row, arbitrary=1)]):
            with self.assertRaises(ValueError):
                tasks.project_tasks(None, rows, 1794603600, fresh=True, user_level=30)


if __name__ == '__main__':
    unittest.main()
