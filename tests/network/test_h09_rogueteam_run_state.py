from copy import deepcopy
import unittest

from v5_server.business import h09_rogueteam_intents as legacy
from v5_server.business import h09_rogueteam_outside as outside
from v5_server.business import h09_rogueteam_run_state as run_state


SAVE_ID = '11111111-1111-4abc-8def-111111111111'
NOW = 1800000000


class RogueBoundedRunStateTests(unittest.TestCase):
    def fresh(self):
        return run_state.upgrade(legacy.fresh_state(SAVE_ID, NOW), [], [])

    def report_state(self, score=1000):
        state = self.fresh()
        state['metadata']['_next_run'] = 2
        state['outside'] = outside.record_settlement(state['outside'], score)
        report = {
            'result': 0,
            'end_info_list': [{'key': key, 'value': score if key in (100, 101) else 0}
                              for key in run_state.SCORE_KEYS],
            'collection_list': [], 'unlock_collection': [], 'total_time': 1,
        }
        state['recent_report'] = run_state.settlement_record(1, report,
            {'point_delta': score, 'ending_id': 4})
        return state

    def test_explicit_upgrade_keeps_v1_closed_and_does_not_mutate_input(self):
        old = legacy.fresh_state(SAVE_ID, NOW)
        before = deepcopy(old)
        upgraded = run_state.upgrade(old, [], [])
        self.assertEqual(old, before)
        legacy.validate_state(old)
        self.assertEqual(upgraded['version'], 2)
        self.assertEqual(upgraded['metadata'], old['metadata'])
        run_state.validate_state(upgraded)
        with self.assertRaises(ValueError):
            legacy.validate_legacy_state(upgraded)
        with self.assertRaises(ValueError):
            run_state.validate_state(old)

    def test_repeated_upgrade_is_detached_and_does_not_readopt_snapshot(self):
        current = self.fresh()
        current['stats']['gold_acquired'] = 17
        upgraded = run_state.upgrade(current, [{'unknown': 'ignored for current v2'}], [])
        self.assertEqual(upgraded, current)
        upgraded['stats']['gold_acquired'] = 23
        self.assertEqual(current['stats']['gold_acquired'], 17)

    def test_permanent_key_has_own_namespace_and_monotonic_identity(self):
        self.assertEqual(run_state.receipt_key(SAVE_ID, 1),
            ['rogueteam-run-v1', SAVE_ID, 100001, 1])
        self.assertNotEqual(run_state.receipt_key(SAVE_ID, 1), [SAVE_ID, 100001, 1])
        for value in (0, False, '1', (1 << 64) - 1, [], None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                run_state.receipt_key(SAVE_ID, value)

    def test_recent_report_checks_score_and_actual_positive_reward_rows(self):
        state = self.report_state()
        run_state.validate_state(state)
        self.assertEqual(state['recent_report']['items'],
            [{'id': 70, 'num': 6}, {'id': 71, 'num': 1}])
        for mutate in (
            lambda row: row.update(point_delta=1001),
            lambda row: row['items'].append({'id': 71, 'num': 0}),
            lambda row: row['items'][0].update(num=True),
            lambda row: row.update(victory_difficulty=1),
            lambda row: row.update(run_id=2),
            lambda row: row['report']['end_info_list'].reverse(),
            lambda row: row['report'].update(total_time=False),
            lambda row: row.update(unknown=1),
        ):
            candidate = deepcopy(state)
            mutate(candidate['recent_report'])
            before = deepcopy(candidate)
            with self.assertRaises(ValueError):
                run_state.validate_state(candidate)
            self.assertEqual(candidate, before)

    def test_zero_score_has_empty_grant_plan_and_is_still_a_valid_report(self):
        state = self.report_state(0)
        self.assertEqual(state['recent_report']['items'], [])
        run_state.validate_state(state)

    def test_report_collection_must_be_real_acquisition_subset(self):
        state = self.report_state()
        state['outside'], _ = outside.collect(state['outside'], [1410101])
        state['new_items'] = [1410101]
        state['recent_report']['report']['collection_list'] = [
            {'type': 1, 'item_list': [1410101]}]
        state['recent_report']['report']['unlock_collection'] = [1410101]
        run_state.validate_state(state)
        for value in (1500101, True, 1410102):
            candidate = deepcopy(state)
            candidate['recent_report']['report']['collection_list'][0]['item_list'] = [value]
            with self.assertRaises(ValueError):
                run_state.validate_state(candidate)

    def test_stats_maximum_and_exact_state_contract_fail_closed(self):
        state = self.fresh()
        for mutate in (
            lambda s: s.update(version=True),
            lambda s: s.update(history=[]),
            lambda s: s['metadata'].update(_next_run=0),
            lambda s: s['metadata'].update(single_cast_max=1),
            lambda s: s['metadata'].update(all_runs=[]),
            lambda s: s.update(new_items=[True]),
            lambda s: s.update(recent_report={'unknown': 1}),
        ):
            candidate = deepcopy(state)
            mutate(candidate)
            before = deepcopy(candidate)
            with self.assertRaises(ValueError):
                run_state.validate_state(candidate)
            self.assertEqual(candidate, before)


if __name__ == '__main__':
    unittest.main()
