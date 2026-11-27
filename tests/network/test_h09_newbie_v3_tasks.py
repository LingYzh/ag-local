from copy import deepcopy
import json
import unittest

from v5_server.business import h09_newbie_task_data as catalog
from v5_server.business import h09_newbie_v3 as claims
from v5_server.business import h09_newbie_v3_data as data
from v5_server.business import h09_newbie_v3_tasks as tasks


class ModernTaskLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.now = 1790000000
        self.state = claims.activate(claims.init(
            'b2682f0d-8899-4dfd-a332-e3256a399beb', self.now, fresh=True),
            1030007, self.now)[0]

    def row(self, ident, *, claimed=False, ready=False):
        return {'id': ident, 'progress': tasks.TASK_RULES[ident][1] if ready else 0,
                'complete_flag': int(claimed), 'expired_timestamp': 0}

    def test_exact_catalog_and_active_assignment_are_not_ready(self):
        self.assertEqual(len(tasks.TASK_RULES), 330)
        for ident, rule in tasks.TASK_RULES.items():
            row = catalog.get_task(ident, strict=True)
            self.assertEqual(rule, (row['type'], row['need'],
                                    tuple(tuple(pair) for pair in row['reward']), row['activity_id']))
        rows = tasks.synchronize(self.state, [], 1, self.now, fresh=True)
        self.assertEqual({r['id'] for r in rows}, set(data.MAIN_TASK_IDS) | {110001})
        self.assertEqual(tasks.claimable_ids(self.state, rows, 1, self.now), frozenset())
        self.assertTrue(all(r['complete_flag'] == r['progress'] == 0 for r in rows))

    def test_future_main_row_can_accumulate_but_cannot_be_claimed_early(self):
        ident = next(i for i in data.MAIN_TASK_IDS if tasks.native_task(i)['phase'] == 7)
        rows = tasks.synchronize(self.state, [], 1, self.now, fresh=True,
                                 lower_bounds={ident: tasks.TASK_RULES[ident][1]})
        self.assertNotIn(ident, tasks.claimable_ids(self.state, rows, 1, self.now))
        self.assertIn(ident, tasks.claimable_ids(self.state, rows, 1, self.now + 6 * 86400))
        self.assertEqual(next(r for r in rows if r['id'] == ident)['complete_flag'], 0)

    def test_advanced_needs_real_claims_and_native_level(self):
        kinds = {kind: {i for i in data.ADVANCED_TASK_IDS if tasks.TASK_RULES[i][0] == kind}
                 for kind in (604, 605, 606)}
        self.assertFalse(tasks.eligible_ids(self.state, [], 40, self.now) & kinds[604])
        self.assertTrue(kinds[604] <= tasks.eligible_ids(self.state, [], 41, self.now))
        ready = [self.row(i, ready=True) for i in kinds[604]]
        self.assertFalse(tasks.eligible_ids(self.state, ready, 80, self.now) & kinds[605])
        claimed = [dict(r, complete_flag=1) for r in ready]
        self.assertFalse(tasks.eligible_ids(self.state, claimed, 59, self.now) & kinds[605])
        self.assertTrue(kinds[605] <= tasks.eligible_ids(self.state, claimed, 60, self.now))
        claimed.extend(self.row(i, claimed=True) for i in kinds[605])
        self.assertFalse(tasks.eligible_ids(self.state, claimed, 79, self.now) & kinds[606])
        self.assertTrue(kinds[606] <= tasks.eligible_ids(self.state, claimed, 80, self.now))

    def test_offer_chain_does_not_backfill_earlier_events_or_reset_daily(self):
        rows = tasks.synchronize(self.state, [], 1, self.now, fresh=True)
        rows = [dict(r, progress=5, complete_flag=1) if r['id'] == 110001 else r for r in rows]
        result = tasks.synchronize(self.state, rows, 1, self.now, fresh=True,
                                   increments={110002: 100})
        second = next(r for r in result if r['id'] == 110002)
        self.assertEqual(second['progress'], 0)
        self.assertNotIn(110003, {r['id'] for r in result})
        result = tasks.synchronize(self.state, result, 1, self.now + 86400,
                                   fresh=True, increments={110002: 100})
        self.assertIn(110002, tasks.claimable_ids(self.state, result, 1, self.now + 86400))
        self.assertEqual(next(r for r in result if r['id'] == 110001)['complete_flag'], 1)

    def test_unknown_captured_and_inactive_do_not_create_rights(self):
        unknown = claims.init(self.state['save_id'], self.now)
        self.assertEqual(tasks.synchronize(unknown, [], 80, self.now), [])
        captured = claims.init(self.state['save_id'], self.now,
                               provider=claims.render(self.state, self.now))
        self.assertEqual(tasks.synchronize(captured, [], 80, self.now), [])
        with self.assertRaises(ValueError):
            tasks.synchronize(captured, [], 80, self.now, fresh=True)
        dormant = claims.init(self.state['save_id'], self.now, fresh=True)
        self.assertEqual(tasks.synchronize(dormant, [], 80, self.now, fresh=True), [])
        rows = [self.row(data.MAIN_TASK_IDS[0], ready=True)]
        self.assertEqual(tasks.eligible_ids(self.state, rows, 80, self.state['completed_time']), frozenset())

    def test_progress_is_monotonic_bounded_and_claimed_rows_stay_fixed(self):
        ident = data.MAIN_TASK_IDS[0]
        over = self.row(ident)
        over['progress'] = tasks.TASK_RULES[ident][1] + 8
        rows = [over]
        before = deepcopy(rows)
        self.assertEqual(tasks.synchronize(self.state, rows, 80, self.now,
                                           lower_bounds={ident: 0}, increments={ident: 10}), rows)
        self.assertEqual(rows, before)
        claimed = [dict(over, complete_flag=1)]
        self.assertEqual(tasks.synchronize(self.state, claimed, 80, self.now,
                                           lower_bounds={ident: 99}, increments={ident: 99}), claimed)
        empty = [self.row(ident)]
        changed = tasks.synchronize(self.state, empty, 1, self.now,
                                     increments={ident: 0xffffffff})
        self.assertEqual(changed[0]['progress'], tasks.TASK_RULES[ident][1])
        self.assertEqual(tasks.current_claimed_ids(changed), [])

    def test_strict_inputs_detached_output_and_cold_identity(self):
        rows = tasks.synchronize(self.state, [], 1, self.now, fresh=True)
        before = deepcopy(rows)
        loaded = json.loads(json.dumps(rows))
        self.assertEqual(tasks.eligible_ids(self.state, loaded, 41, self.now),
                         tasks.eligible_ids(self.state, rows, 41, self.now))
        result = tasks.synchronize(self.state, rows, 1, self.now)
        result[0]['progress'] = 999
        self.assertEqual(rows, before)
        for kwargs in ({'fresh': 1}, {'lower_bounds': {True: 1}},
                       {'increments': {data.MAIN_TASK_IDS[0]: True}},
                       {'increments': {data.MAIN_TASK_IDS[0]: 0}},
                       {'lower_bounds': {1: 1}}):
            with self.assertRaises(ValueError):
                tasks.synchronize(self.state, rows, 1, self.now, **kwargs)
        with self.assertRaises(ValueError):
            tasks.synchronize(self.state, rows + [rows[0]], 1, self.now)
        with self.assertRaises(ValueError):
            tasks.eligible_ids(self.state, rows, True, self.now)


if __name__ == '__main__':
    unittest.main()
