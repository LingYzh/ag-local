"""Authentication supplies task progress without granting or recreating claims."""
from copy import deepcopy
from datetime import datetime, timezone
import threading
from types import SimpleNamespace
import unittest

from v5_server.business import h09_actual_login as actual
from v5_server.business.h07_task_rewards import TaskProjector
from v5_server.business.h09_runtime_state import SQLiteRuntimeState

NOW = int(datetime(2026,11,10,8,tzinfo=timezone.utc).timestamp())


class LoginTaskTests(unittest.TestCase):
    def setUp(self):
        self.runtime = SQLiteRuntimeState.__new__(SQLiteRuntimeState)
        self.runtime.actual_login_state = actual.initialize(None,NOW,True)
        self.runtime._actual_login_candidate = None
        self.runtime._actual_login_candidate_owner = None
        self.values = {10503:{'timestamp':NOW},28001:{'assignment_list':[
            {'id':ident,'progress':0,'complete_flag':0,'expired_timestamp':0}
            for ident in (6001,71001,6002)]}}

    def projector(self):
        return TaskProjector(deepcopy(self.values))

    def test_previews_before_auth_do_not_produce_first_day_progress(self):
        projector = self.projector()
        self.assertFalse(self.runtime._apply_observed_login_tasks({'projector':projector},NOW))
        self.assertEqual(projector.tasks[6001]['progress'],0)
        state,_fact = actual.preview(self.runtime.actual_login_state,NOW)
        self.runtime._actual_login_candidate = state
        self.runtime._actual_login_candidate_owner = threading.get_ident()
        self.assertTrue(self.runtime._apply_observed_login_tasks({'projector':projector},NOW))
        self.assertEqual([projector.tasks[i]['progress'] for i in (6001,71001,6002)],[1,1,0])
        self.assertEqual([row['complete_flag'] for row in projector.tasks.values()],[0,0,0])
        # Aborting preparation cannot leak candidate progress into another view.
        self.runtime._actual_login_candidate = None
        self.assertFalse(self.runtime._apply_observed_login_tasks({'projector':self.projector()},NOW))

    def test_same_day_preserves_claim_and_gap_only_updates_observed_day(self):
        self.runtime.actual_login_state,_ = actual.preview(self.runtime.actual_login_state,NOW)
        projector = self.projector()
        projector.tasks[6001].update(progress=1,complete_flag=1)
        self.runtime._apply_observed_login_tasks({'task_projector':projector},NOW)
        self.assertEqual(projector.tasks[6001]['complete_flag'],1)
        self.assertEqual(projector.tasks[71001]['progress'],1)
        self.assertFalse(self.runtime._apply_observed_login_tasks({'projector':projector},NOW+3*86400))
        self.runtime.actual_login_state,_ = actual.preview(self.runtime.actual_login_state,NOW+3*86400)
        self.runtime._apply_observed_login_tasks({'projector':projector},NOW+3*86400)
        self.assertEqual(self.runtime.actual_login_state['login_days'],2)
        self.assertEqual(projector.tasks[6001],{'id':6001,'progress':1,'complete_flag':0,'expired_timestamp':0})

    def test_candidate_is_thread_private_and_missing_tasks_stay_missing(self):
        state,_fact = actual.preview(self.runtime.actual_login_state,NOW)
        self.runtime._actual_login_candidate = state
        self.runtime._actual_login_candidate_owner = threading.get_ident()+1
        projector = self.projector()
        self.assertFalse(self.runtime._apply_observed_login_tasks({'projector':projector},NOW))
        self.runtime._actual_login_candidate_owner = threading.get_ident()
        projector.tasks.clear()
        self.assertFalse(self.runtime._apply_observed_login_tasks({'projector':projector},NOW))
        self.assertEqual(projector.tasks,{})

    def test_zero_clock_policy10_adopts_only_on_auth_and_rearms_real_week(self):
        from v5_server.business.h07_account_snapshot import FRESH_POLICY_V10, fresh_digest
        from v5_server.business.h07_task_rewards import _daily_epoch, _weekly_epoch
        self.runtime.plan = SimpleNamespace(_seed={
            'initialization_policy_sha256': fresh_digest(FRESH_POLICY_V10)})
        self.values[0] = {'fresh_policy_version': 10}
        self.values[10503]['timestamp'] = 0
        self.values[24009] = {'user_chapter_list': []}
        self.values[28001]['assignment_list'].append(
            {'id':100007,'progress':0,'complete_flag':0,'expired_timestamp':0})
        projector = self.projector()
        initial_task_ids = set(projector.tasks)
        self.assertIsNone(projector.anchor)
        self.assertFalse(self.runtime._apply_observed_login_tasks({'projector':projector}, NOW))
        self.assertIsNone(projector.anchor)
        self.runtime.actual_login_state,_ = actual.preview(self.runtime.actual_login_state,NOW)
        self.assertTrue(self.runtime._apply_observed_login_tasks({'projector':projector}, NOW))
        self.assertEqual((projector.anchor,projector.current_epoch,projector.current_week_epoch),
                         (NOW,_daily_epoch(NOW),_weekly_epoch(NOW)))
        projector.tasks[100007].update(progress=1,complete_flag=1)
        next_day = NOW+86400
        self.runtime.actual_login_state,_ = actual.preview(self.runtime.actual_login_state,next_day)
        self.runtime._apply_observed_login_tasks({'projector':projector},next_day)
        self.assertEqual(projector.tasks[100007]['complete_flag'],1)
        next_week = NOW+7*86400
        self.runtime.actual_login_state,_ = actual.preview(self.runtime.actual_login_state,next_week)
        self.runtime._apply_observed_login_tasks({'projector':projector},next_week)
        self.assertEqual(projector.tasks[100007]['complete_flag'],0)
        self.assertEqual(projector.tasks[100007]['progress'],0)
        self.assertEqual(self.runtime.actual_login_state['login_days'],3)
        self.assertEqual(set(projector.tasks),initial_task_ids)

    def test_fresh_week_claim_uses_bound_creation_and_inherited_zero_still_refused(self):
        from v5_server.business.h07_task_rewards import validate_claim_period
        values = {0:{'fresh_policy_version':10},10503:{'timestamp':0},
                  58001:{'last_fatigue_update_time':NOW-50}}
        validate_claim_period(values,NOW,100007)
        for bad in ({key:value for key,value in values.items() if key!=0},
                    {**values,58001:{}}, {**values,58001:{'last_fatigue_update_time':True}},
                    {**values,58001:{'last_fatigue_update_time':NOW+1}}):
            with self.assertRaisesRegex(ValueError,'snapshot-week-unavailable'):
                validate_claim_period(bad,NOW,100007)
        # A known new-account creation time does not fabricate a passport season.
        with self.assertRaises(ValueError):
            validate_claim_period(values,NOW,81002)


if __name__ == '__main__':
    unittest.main()
