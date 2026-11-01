"""Verify star changes through the account ledger, achievements and task events."""
from copy import deepcopy
import unittest

from tests.network import test_h07_character_growth as fixture
from v5_server.business import h07_role_transactions as role
from v5_server.business import h07_task_rewards as tasks
from v5_server.business.h07_gear_rpc import ReplayCheckpoint
from v5_server.business.h08_achievement import progress_notification

NOW = 1800000000


def values():
    own = fixture._own(fixture._hero())
    own['hero_info_list'][0]['hero_base_info']['star'] = 204
    own['piece_list'] = [{'id': 1012, 'num': 50}]
    result = fixture._achievement_values(own, NOW - 100)
    result[15009]['currency_list'] = [{'id': 2, 'num': 10000}]
    return result


def intent(timestamp=NOW):
    return {'kind': 'hero_star', 'target_id': 1012, 'items': [], 'timestamp': timestamp}


class HeroStarIntegrationTests(unittest.TestCase):
    def test_achievement_crossing_uses_transaction_time_in_cold_and_cached_replay(self):
        source = values()
        original = deepcopy(source)
        checkpoint = ReplayCheckpoint()

        def project(ledger, now, cache=None):
            overlays = {}
            result = role.project_role_transactions(source, {'role_transactions': ledger},
                now, {2: 10000}, {2: 15009}, provider_overlays=overlays,
                provider_commands={53001}, checkpoint=cache)
            return result, overlays[53001]

        before, before_achievement = project([], NOW, checkpoint)
        changed, after = project([intent()], NOW, checkpoint)
        cold, cold_after = project([intent()], NOW + 60)
        restored, restored_after = project([intent()], NOW + 60, checkpoint)
        self.assertEqual(changed, cold)
        self.assertEqual(restored, cold)
        self.assertEqual(after, cold_after)
        self.assertEqual(restored_after, cold_after)
        row = next(r for r in after['achievement_list'] if r['id'] == 10501)
        self.assertEqual((row['progress'], row['achieve_time']), (1, NOW))
        self.assertEqual(changed[0]['hero_info_list'][0]['hero_base_info']['star'], 300)
        self.assertEqual(changed[0]['piece_list'], [{'id': 1012, 'num': 44}])
        self.assertEqual(changed[1][2], 8000)
        self.assertEqual(progress_notification(before_achievement, after)[0], 53003)
        self.assertEqual(source, original)

    def test_gold_tasks_follow_actual_cost_without_inventing_daily_event(self):
        source = values()
        source[28001]['assignment_list'] = [
            {'id': task, 'progress': 0, 'complete_flag': 0, 'expired_timestamp': 0}
            for task in (6013, 100014, 81006)]
        projected = tasks.project_task_state(source, {'role_transactions': [intent()]}, NOW)
        self.assertEqual(projected.tasks[6013]['progress'], 0)
        self.assertEqual(projected.tasks[100014]['progress'], 2000)
        self.assertEqual(projected.tasks[81006]['progress'], 2000)
        update = tasks.task_progress_notifications(source, {'role_transactions': []},
            {'role_transactions': [intent()]}, NOW)
        self.assertEqual(update[0], 28007)
        self.assertEqual({r['id'] for r in update[2]['progress_list']}, {100014, 81006})

    def test_two_new_intents_advance_twice_with_each_stage_cost(self):
        source = values()
        result = role.project_role_transactions(source,
            {'role_transactions': [intent(), intent(NOW + 1)]}, NOW + 1,
            {2: 10000}, {2: 15009})
        self.assertEqual(result[0]['hero_info_list'][0]['hero_base_info']['star'], 301)
        self.assertEqual(result[0]['piece_list'], [{'id': 1012, 'num': 39}])
        self.assertEqual(result[1][2], 7700)


if __name__ == '__main__':
    unittest.main()
