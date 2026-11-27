"""Return recommendation task admission and regular Kadas claims."""
from copy import deepcopy
import unittest

from tests.network.test_h09_rogueteam_run_sql import _borrow_policy10_fixture
from v5_server.business import h08_return_rewards as comeback
from v5_server.business.h09_confirmed_effects import verify_reconstruction


class ReturnRecommendTaskTests(unittest.TestCase):
    def test_versioned_admit_only_initializes_or_reopens_unclaimed_window_rows(self):
        now = 1_800_000_000
        old_end = now
        end = now + comeback.DURATION
        tasks = {
            60546: dict(id=60546, progress=1, complete_flag=0,
                        expired_timestamp=old_end),
            60547: dict(id=60547, progress=1, complete_flag=1,
                        expired_timestamp=old_end),
            60548: dict(id=60548, progress=0, complete_flag=0,
                        expired_timestamp=0),
        }
        before_claimed = deepcopy(tasks[60547])
        before_permanent = deepcopy(tasks[60548])
        for ident in sorted(comeback.RECOMMEND_TASKS):
            intent = comeback._tx(comeback.ADMIT, ident, now,
                                  {'window_end': end, 'version': 2}, [])
            comeback.validate_intent(intent)
            comeback.observe_task(tasks, intent)

        self.assertEqual(tasks[60545], dict(id=60545, progress=0, complete_flag=0,
                                           expired_timestamp=end))
        self.assertEqual(tasks[60546], dict(id=60546, progress=0, complete_flag=0,
                                           expired_timestamp=end))
        self.assertEqual(tasks[60547], before_claimed)
        self.assertEqual(tasks[60548], before_permanent)

        still_live = {60545: dict(id=60545, progress=1, complete_flag=0,
                                  expired_timestamp=now + 1)}
        self.assertFalse(comeback.needs_recommend_task_admit(still_live[60545], now, end))
        active_window = comeback._tx(comeback.ADMIT, 60545, now,
                                     {'window_end': end, 'version': 2}, [])
        comeback.observe_task(still_live, active_window)
        self.assertEqual(still_live[60545]['progress'], 1)
        self.assertEqual(still_live[60545]['expired_timestamp'], now + 1)
        self.assertTrue(comeback.needs_recommend_task_admit(still_live[60545], now + 1, end))
        expired_window = comeback._tx(comeback.ADMIT, 60545, now + 1,
                                      {'window_end': end, 'version': 2}, [])
        comeback.observe_task(still_live, expired_window)
        self.assertEqual(still_live[60545], dict(id=60545, progress=0, complete_flag=0,
                                                 expired_timestamp=end))

        # The old unversioned ADMIT remains replay-compatible and keeps its
        # special source-progress preservation rule for task 60401.
        legacy = comeback._tx(comeback.ADMIT, comeback.TASK, now,
                              {'window_end': end, 'preserve_source': True}, [])
        comeback.validate_intent(legacy)
        legacy_tasks = {comeback.TASK: dict(id=comeback.TASK, progress=37,
                                            complete_flag=0, expired_timestamp=0)}
        comeback.observe_task(legacy_tasks, legacy)
        self.assertEqual(legacy_tasks[comeback.TASK]['progress'], 37)
        self.assertEqual(legacy_tasks[comeback.TASK]['expired_timestamp'], end)

        bad_version = comeback._tx(comeback.ADMIT, 60545, now,
                                  {'window_end': end, 'version': True}, [])
        with self.assertRaises(ValueError):
            comeback.validate_intent(bad_version)

    def test_batch_candidates_use_matching_type_and_half_open_return_window(self):
        from types import SimpleNamespace
        from v5_server.business import h07_task_rewards as tasks

        end = 1_800_000_000
        rows = {
            ident: dict(id=ident, progress=1, complete_flag=0, expired_timestamp=end)
            for ident in comeback.RECOMMEND_TASKS
        }
        projector = SimpleNamespace(tasks=rows, _growth_values={})
        self.assertEqual(tasks._batch_task_candidates(
            projector, {'id_list': [], 'type': 211}, end - 1), sorted(comeback.RECOMMEND_TASKS))
        self.assertEqual(tasks._batch_task_candidates(
            projector, {'id_list': [], 'type': 211}, end), [])
        with self.assertRaises(ValueError):
            tasks._batch_task_candidates(
                projector, {'id_list': [60545], 'type': 999}, end - 1)
        with self.assertRaises(ValueError):
            tasks._batch_task_candidates(
                projector, {'id_list': [60545], 'type': 211}, end)

    def test_real_sql_return_window_admits_tasks_once_and_survives_cold_restore(self):
        fx = _borrow_policy10_fixture(self)
        now = fx.auth.NOW + 14 * comeback.DAY
        fx.auth.NOW = now
        fx.cold()

        tasks = fx.plan._sqlite_runtime.task_state['projector'].tasks
        provider = fx.plan._sqlite_runtime.role_state['gear_projectors'][comeback.REPLAY_KEY]._provider
        end = provider['end_timestamps']
        self.assertTrue(comeback._active(provider, now))
        for ident in comeback.RECOMMEND_TASKS:
            self.assertEqual(tasks[ident], dict(id=ident, progress=0, complete_flag=0,
                                                expired_timestamp=end))

        settings = fx.plan._settings_store.snapshot()
        admits = [tx for tx in settings['role_transactions']
                  if tx['kind'] == comeback.ADMIT and tx['request'].get('version') == 2]
        self.assertEqual({tx['target_id'] for tx in admits}, set(comeback.RECOMMEND_TASKS))
        self.assertTrue(all(tx['request'] == {'window_end': end, 'version': 2} for tx in admits))

        revision = settings['revision']
        fx.cold()
        cold_tasks = fx.plan._sqlite_runtime.task_state['projector'].tasks
        self.assertEqual({ident: cold_tasks[ident] for ident in comeback.RECOMMEND_TASKS},
                         {ident: tasks[ident] for ident in comeback.RECOMMEND_TASKS})
        restored = fx.plan._settings_store.snapshot()
        self.assertEqual(restored['revision'], revision)
        self.assertEqual(sum(tx['kind'] == comeback.ADMIT and tx['request'].get('version') == 2
                             for tx in restored['role_transactions']), len(comeback.RECOMMEND_TASKS))
        verify_reconstruction(fx.plan._sqlite_runtime.store)

    def test_kadas_settlement_and_task_claim_enforce_half_open_window(self):
        from tests.network.test_h09_kadas_sql import KadasSqlTests
        from v5_server.business.h09_kadas_race import STAGES

        kadas = KadasSqlTests('test_login_emits_fresh_provider_and_preserves_old_omissions')
        kadas.setUp()
        self.addCleanup(kadas.doCleanups)
        kadas.auth.NOW += 14 * comeback.DAY
        kadas.cold()
        return_row = kadas.plan._sqlite_runtime.role_state['gear_projectors'][
            comeback.REPLAY_KEY]._provider
        end = return_row['end_timestamps']
        rows = kadas.plan._sqlite_runtime.task_state['projector'].tasks
        self.assertEqual(rows[60547]['expired_timestamp'], end)
        self.assertEqual(rows[60548]['expired_timestamp'], end)

        for stage_id in sorted(STAGES):
            response, _, _ = kadas.call(84332, {
                'activity_id': 4343601, 'stage_id': stage_id, 'result': 0,
            })
            self.assertEqual(response['result'], 0, stage_id)
        task_rows = kadas.plan._sqlite_runtime.task_state['projector'].tasks
        self.assertEqual(task_rows[60547]['progress'], 1)
        self.assertEqual(task_rows[60548]['progress'], 1)
        first_claim = kadas.call(28010, {'id': 60545})[0]
        second_claim = kadas.call(28010, {'id': 60546})[0]
        self.assertEqual(first_claim['result'], 0)
        self.assertEqual(second_claim['result'], 0)
        self.assertEqual(first_claim['reward_list'], [{'id': 41302, 'num': 50}])
        self.assertEqual(second_claim['reward_list'], [{'id': 40603, 'num': 100}])
        window_claim = kadas.call(28014, {'id_list': [60547], 'type': 211})[0]
        self.assertEqual(window_claim['result'], 0)
        self.assertEqual(window_claim['reward_list'], [{'id': 40104, 'num': 80}])
        kadas.cold()
        duplicate = kadas.call(28010, {'id': 60546})[0]
        self.assertEqual(duplicate['result'], 0)
        self.assertFalse(duplicate.get('reward_list'))
        revision = kadas.plan._sqlite_runtime.store.revision
        duplicate_window = kadas.call(28010, {'id': 60547})[0]
        self.assertEqual(duplicate_window['result'], 0)
        self.assertFalse(duplicate_window.get('reward_list'))
        self.assertEqual(kadas.plan._sqlite_runtime.store.revision, revision)

        before_receipts = kadas.plan._settings_store.backend._conn.execute(
            "SELECT receipt_key,result_payload FROM claim_receipts "
            "WHERE family='task_reward_permanent' ORDER BY receipt_key").fetchall()
        kadas.auth.NOW = end
        single = kadas.call(28010, {'id': 60548})[0]
        batch = kadas.call(28014, {'id_list': [60548], 'type': 211})[0]
        self.assertEqual(single.get('result'), 2)
        self.assertEqual(batch.get('result'), 2)
        self.assertFalse(single.get('reward_list'))
        self.assertFalse(batch.get('reward_list'))
        after_receipts = kadas.plan._settings_store.backend._conn.execute(
            "SELECT receipt_key,result_payload FROM claim_receipts "
            "WHERE family='task_reward_permanent' ORDER BY receipt_key").fetchall()
        self.assertEqual(after_receipts, before_receipts)
        after_tasks = kadas.plan._sqlite_runtime.task_state['projector'].tasks
        self.assertEqual(after_tasks[60547]['complete_flag'], 1)
        self.assertEqual(after_tasks[60548]['complete_flag'], 0)


if __name__ == '__main__':
    unittest.main()
