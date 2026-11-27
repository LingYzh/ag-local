"""Static-config training, synthetic owned state and deterministic intent."""
from copy import deepcopy
import unittest
from unittest.mock import patch
from v5_server.business import h08_idol_pve as idol
from v5_server.business.h08_backhome_details import fresh_backhome


class IdolTrainingTests(unittest.TestCase):
    def setUp(self):
        self.own={'hero_info_list':[{'hero_base_info':{'id':1084},'unlock':1}]}
        self.home,_=fresh_backhome(self.own,1800000000)
        row=next(row for row in self.home['backhome_hero'] if row['archives_id']==1084)
        row['fatigue']=100
        self.overview,self.pve=idol.fresh_idol_providers(self.own,1800000000)
        self.overview['exercise_times_info']['camp_list']=[1,2]
        self.values={58001:self.home,58169:self.overview,58189:self.pve}

    def transaction(self, **overrides):
        request={'hero_id':1084,'attribute_index':1,'prior_fatigue':100,'prior_attribute':240,'gain':20,'version':1,
                 'camp_match':0,'prior_use_times':0}
        request.update(overrides)
        return {'kind':'idol_train','target_id':1084,'items':[],'timestamp':1800000001,'request':request}

    def test_replay_uses_fixed_gain_and_updates_only_actual_state(self):
        tx=self.transaction()
        before=deepcopy(self.values)
        with patch.object(idol.secrets,'randbelow',side_effect=AssertionError('replay RNG')):
            p=idol.Projector(self.values);p.apply(tx,self.own,self.values,{}, {})
            q=idol.Projector(self.values);q.apply(tx,self.own,self.values,{}, {})
        self.assertEqual(self.values,before)
        self.assertEqual(p._provider_updates,q._provider_updates)
        row=next(x for x in p._provider_updates[58001]['backhome_hero'] if x['archives_id']==1084)
        self.assertEqual(row['fatigue'],80)
        self.assertEqual(p._provider_updates[58169]['hero_list'][0]['attribute_list'][0],260)
        self.assertEqual(p._provider_updates[58169]['exercise_times_info']['use_times'],1)
        self.assertEqual(p._response,{'result':0,'fatigue':80,'attribute_value':260})

    def test_daily_camps_are_chosen_once_and_reset_only_on_forward_day(self):
        self.overview['exercise_times_info']={'use_times':3,'camp_list':[]}
        p=idol.Projector(self.values)
        with patch.object(idol.secrets,'randbelow',side_effect=[0,0]) as rng:
            tx=idol.daily_intent(p,self.values,1800000000)
        self.assertEqual(rng.call_count,2)
        with patch.object(idol.secrets,'randbelow',side_effect=AssertionError('replay RNG')):
            p.apply(tx,self.own,self.values,{}, {})
            current=dict(self.values)
            current[58169]=p._provider_updates[58169]
            self.assertEqual(current[58169]['exercise_times_info'],{'use_times':3,'camp_list':[1,2]})
            self.assertIsNone(idol.daily_intent(p,current,1800000000))
            self.assertIsNone(idol.daily_intent(p,current,1799990000))
        with patch.object(idol.secrets,'randbelow',side_effect=[3,1]):
            tx=idol.daily_intent(p,current,1800086400)
        p.apply(tx,self.own,current,{}, {})
        self.assertEqual(p._provider_updates[58169]['exercise_times_info']['use_times'],0)
        self.assertEqual(p._provider_updates[58169]['exercise_times_info']['camp_list'],[4,2])

    def test_training_daily_limit_and_configured_camp_gain(self):
        high=deepcopy(self.values)
        high[58169]['exercise_times_info']={'use_times':6,'camp_list':[1,2]}
        with self.assertRaises(ValueError):
            idol._training_state(high,self.own,1084,1)
        high[58001]['dorm']=[{'id':i} for i in (6,7,8)]
        self.assertEqual(idol._training_state(high,self.own,1084,1)[-1],6)
        high[58169]['exercise_times_info']={'use_times':0,'camp_list':[4,2]}
        self.assertEqual(idol._training_state(high,self.own,1084,1)[-2],1)
        self.assertEqual(idol._training_gain_range(100,1),(19,25))
        self.assertEqual(idol._training_gain_range(20,1),(10,14))

    def test_stale_invalid_unowned_and_cap_fail_without_changes(self):
        for tx in (self.transaction(attribute_index=6), self.transaction(prior_fatigue=99),
                   self.transaction(gain=23), self.transaction(hero_id=1095)):
            p=idol.Projector(self.values);before=deepcopy(p.__dict__)
            with self.assertRaises(ValueError):p.apply(tx,self.own,self.values,{}, {})
            self.assertEqual(p.__dict__,before)
        high=deepcopy(self.values);high[58169]['hero_list'][0]['attribute_list'][0]=1195
        tx=self.transaction(prior_attribute=1195)
        p=idol.Projector(high);p.apply(tx,self.own,high,{}, {})
        self.assertEqual(p._response['attribute_value'],1200)
        high[58169]['hero_list'][0]['attribute_list'][0]=1200
        with self.assertRaises(ValueError):idol.Projector(high).apply(self.transaction(prior_attribute=1200),self.own,high,{}, {})

