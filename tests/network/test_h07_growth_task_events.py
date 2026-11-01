from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(Path(__file__).parent)]
import test_h07_character_growth as growth_fixture
from v5_server.business.h07_task_rewards import project_task_state, task_progress_notifications

NOW = 1792519200


def values():
    result = growth_fixture._values(user_level=20)
    result[14009] = growth_fixture._own(growth_fixture._hero())
    result[10503] = {'timestamp': NOW}
    result[28001] = {'assignment_list': [
        {'id': 6013, 'progress': 0, 'complete_flag': 0, 'expired_timestamp': 0},
        {'id': 100014, 'progress': 49500, 'complete_flag': 0, 'expired_timestamp': 0},
    ]}
    return result


def intent(kind, *, timestamp=NOW):
    return {'kind': kind, 'target_id': 1012, 'timestamp': timestamp,
            'items': [{'id': 1012101, 'num': 1}] if kind == 'hero_skill' else []}


class GrowthTaskEventTests(unittest.TestCase):
    def test_cost_event_is_derived_and_daily_saturates(self):
        source = values()
        original = deepcopy(source)
        settings = {'role_transactions': [intent('hero_skill'), intent('hero_break')]}
        projected = project_task_state(source, settings, NOW)
        self.assertEqual(projected.tasks[6013]['progress'], 1)
        self.assertEqual(projected.tasks[100014]['progress'], 50000)
        push = task_progress_notifications(source, {'role_transactions': []}, settings, NOW)
        self.assertEqual(push[0], 28007)
        self.assertEqual({row['id'] for row in push[2]['progress_list']}, {6013, 100014})
        self.assertEqual(source, original)

    def test_bad_growth_cannot_create_task_progress_and_claimed_rows_do_not_advance(self):
        source = values()
        bad = intent('hero_skill')
        bad['items'][0]['id'] = 1156101
        with self.assertRaisesRegex(ValueError, 'skill-not-configured'):
            project_task_state(source, {'role_transactions': [bad]}, NOW)
        for row in source[28001]['assignment_list']:
            row['complete_flag'] = 1
        projected = project_task_state(source, {'role_transactions': [intent('hero_break')]}, NOW)
        self.assertEqual(projected.tasks[6013]['progress'], 0)
        self.assertEqual(projected.tasks[100014]['progress'], 49500)

    def test_next_refresh_day_replays_growth_state_without_reusing_daily_progress(self):
        source = values()
        settings = {'role_transactions': [intent('hero_skill'),
                                         intent('hero_skill', timestamp=NOW + 86400)]}
        projected = project_task_state(source, settings, NOW + 86400)
        self.assertEqual(projected.tasks[6013]['progress'], 1)
        self.assertEqual(projected.tasks[100014]['progress'], 49500)

    def test_exp_events_count_accepted_weapon_gold_and_not_raw_material_experience(self):
        source = values()
        base = source[14009]['hero_info_list'][0]['hero_base_info']
        base.update(level=1, exp=0)
        source[28001]['assignment_list'][1]['progress'] = 0
        original = deepcopy(source)
        settings = {'role_transactions': [
            {'kind': 'hero_exp', 'target_id': 1012, 'timestamp': NOW,
             'items': [{'id': 40102, 'num': 1}]},
            {'kind': 'weapon_exp', 'target_id': 1012, 'timestamp': NOW,
             'items': [{'id': 40201, 'num': 1}, {'id': 40202, 'num': 1},
                       {'id': 40203, 'num': 5}]},
        ]}
        projected = project_task_state(source, settings, NOW)
        self.assertEqual(projected.tasks[6013]['progress'], 1)
        self.assertEqual(projected.tasks[100014]['progress'], 4800)
        self.assertEqual(source, original)


if __name__ == '__main__':
    unittest.main()
