"""Synthetic form/archive staff eligibility; no account mutation."""
from copy import deepcopy
import unittest
from v5_server.business import h09_canteen_staff as staff
from v5_server.business.h08_backhome_details import fresh_backhome

class CanteenStaffTests(unittest.TestCase):
    def setUp(self):
        self.own={'hero_info_list':[{'hero_base_info':{'id':1084},'unlock':1}]}
        self.home,_=fresh_backhome(self.own,1800000000)
        self.idol={'hero_pos_list':[],'exercise_times_info':{},'pvp_stage_info':{}}
    def check(self,form=1284,job=1):
        return staff.staff_eligibility(self.own,self.home,self.idol,job,form)
    def test_display_variant_is_allowed_without_creating_owned_hero(self):
        before=deepcopy((self.own,self.home,self.idol))
        self.assertEqual(self.check(),{'allowed':True,'form_id':1284,'archive_id':1084,'reason':None})
        self.assertEqual((self.own,self.home,self.idol),before)
        self.assertNotIn(1284,[r['hero_base_info']['id'] for r in self.own['hero_info_list']])
    def test_actual_owned_unlocked_nonprivate_form_required(self):
        self.own['hero_info_list'][0]['unlock']=0
        self.assertEqual(self.check()['reason'],'archive-not-owned')
        self.own['hero_info_list'][0]['unlock']=1
        row=next(r for r in self.home['backhome_hero'] if r['archives_id']==1084)
        row['is_lock']=1
        self.assertEqual(self.check()['reason'],'archive-locked')
    def test_archive_based_entrust_training_and_job_conflicts(self):
        hall=self.home['canteens'][0]
        hall['entrust'][0]['hero_list']=[1084]
        self.assertEqual(self.check()['reason'],'entrust-selected')
        hall['entrust'][0]['hero_list']=[]
        self.idol['hero_pos_list']=[{'hero_id':1084}]
        self.assertEqual(self.check()['reason'],'training-occupied')
        self.idol['hero_pos_list']=[]
        hall['careers']=[{'type':2,'hero_id':1084}]
        self.assertEqual(self.check()['reason'],'other-job')
        hall['careers']=[{'type':1,'hero_id':1084}]
        self.assertEqual(self.check()['reason'],'same-archive-other-form-employed')
        hall['careers']=[{'type':1,'hero_id':1284}]
        self.assertTrue(self.check()['allowed'])
    def test_fatigue_and_npc_job_restrictions(self):
        row=next(r for r in self.home['backhome_hero'] if r['archives_id']==1084)
        row['fatigue']=0
        self.assertEqual(self.check()['reason'],'fatigue-low')
        row['fatigue']=1
        self.assertTrue(self.check()['allowed'])
        self.assertTrue(self.check(form=9601,job=1)['allowed'])
        self.assertEqual(self.check(form=9601,job=2)['reason'],'npc-job-mismatch')
    def test_missing_training_context_rejects_human(self):
        self.idol={}
        self.assertEqual(self.check()['reason'],'training-unavailable')
        self.idol={'exercise_times_info':{},'pvp_stage_info':{}}
        self.assertTrue(self.check()['allowed'])

if __name__=='__main__':unittest.main()
