"""Deterministic natural fatigue recovery; no real account or clock."""
from copy import deepcopy
import unittest
from v5_server.business import h08_canteen_claim as canteen
from v5_server.business.h08_backhome_details import fresh_backhome

NOW=1800000000

def fixture():
    forms=(1084,1039,1148,1095)
    own={'hero_info_list':[{'hero_base_info':{'id':i},'unlock':1} for i in forms],
         'archives':[{'archive_id':i} for i in (1084,1039,1048,1095)]}
    home,_=fresh_backhome(own,NOW)
    for row in home['backhome_hero']:
        if row['archives_id'] in (1084,1039,1048,1095): row['fatigue']=100
    home['dorm']=[{'id':6,'pos_id':1,'archives_id':[1084],'exp':400,'liked_num':0,'give_furnitures':[]}]
    home['canteens'][0]['careers']=[{'type':1,'hero_id':1039}]
    entrust=home['canteens'][0]['entrust'][0]
    entrust.update(hero_list=[1095], start_time=NOW, duration=10)
    values={0:{'fresh_policy_version':10},10503:{'timestamp':0},58001:home,58169:{'hero_pos_list':[]}}
    return own,values,canteen.Projector(values)


class DormRecoveryTests(unittest.TestCase):
    def test_preview_across_day_boundary_preserves_confirmed_fatigue_and_dispatch_rows(self):
        own, values, projector = fixture()
        first = canteen.recovery_intent(projector, own, values, NOW)
        projector.apply(first, own, values, {}, {})
        hero = values[58001]['backhome_hero'][0]
        projector._fatigue[hero['hero_id']] = 90
        projector._feed[hero['archives_id']] = {'feed_times': 2}
        values[58001]['canteens'][0]['entrust'][0]['refresh_times'] = 1
        before = deepcopy((vars(projector), values, own))
        observe, _ = canteen.recovery_intents(projector, own, values, NOW + 86400, boundary=True)
        self.assertIsNotNone(observe)
        self.assertEqual((vars(projector), values, own), before)

    def test_recovery_does_not_copy_unrelated_provider_roots(self):
        own, values, projector = fixture()
        class UnrelatedProvider:
            def __deepcopy__(self, memo):
                raise AssertionError('unrelated provider was copied')
        values[61047] = UnrelatedProvider()
        normal, boundary = canteen.recovery_intents(projector, own, values, NOW, boundary=True)
        self.assertIsNotNone(normal)
        self.assertIsNone(boundary)

    def test_inherited_partial_home_skips_unobserved_owned_archive(self):
        own,values,p=fixture()
        values[58001]['backhome_hero']=[row for row in values[58001]['backhome_hero'] if row['archives_id'] != 1048]
        p=canteen.Projector(values)
        tx=canteen.recovery_intent(p,own,values,NOW)
        self.apply(p,tx,own,values)
        self.assertNotIn(1048,p._recovery_state)
        self.assertIn(1084,p._recovery_state)

    def apply(self,p,tx,own,values):
        p.apply(tx,own,values,{}, {})
        return p.render_into(deepcopy(values))

    def test_adopt_then_rates_fraction_and_entrust_due(self):
        own,values,p=fixture()
        adopt,provisional=canteen.recovery_intents(p,own,values,NOW,boundary=False)
        self.assertIsNotNone(adopt);self.assertIsNone(provisional)
        current=self.apply(p,adopt,own,values)
        self.assertIsNone(canteen.recovery_notification(values[58001],current[58001]))
        tx=canteen.recovery_intent(p,own,current,NOW+600)
        current=self.apply(p,tx,own,current)
        rows={x['archives_id']:x['fatigue'] for x in current[58001]['backhome_hero']}
        self.assertEqual([rows[x] for x in (1084,1039,1048,1095)],[101,100,100,100])
        self.assertEqual(p._recovery_state[1084]['carry'],300000)
        tx=canteen.recovery_intent(p,own,current,NOW+3000)
        current=self.apply(p,tx,own,current)
        rows={x['archives_id']:x['fatigue'] for x in current[58001]['backhome_hero']}
        self.assertEqual([rows[x] for x in (1084,1039,1048,1095)],[105,100,101,101])

    def test_boundary_fraction_old_rate_no_credit_on_backward_and_cap(self):
        own,values,p=fixture()
        self.apply(p,canteen.recovery_intent(p,own,values,NOW),own,values)
        normal,boundary=canteen.recovery_intents(p,own,values,NOW+300,boundary=True)
        self.assertIsNone(normal);self.assertIsNotNone(boundary)
        current=self.apply(p,boundary,own,values)
        self.assertEqual(p._recovery_state[1084]['carry'],3150000)
        current[58001]['dorm'][0]['archives_id']=[]
        tx=canteen.recovery_intent(p,own,current,NOW+2100)
        current=self.apply(p,tx,own,current)
        row=next(x for x in current[58001]['backhome_hero'] if x['archives_id']==1084)
        self.assertEqual(row['fatigue'],101)
        self.assertEqual(p._recovery_state[1084]['carry'],1650000)
        self.assertIsNone(canteen.recovery_intent(p,own,current,NOW+100))
        p._fatigue[row['hero_id']]=140
        capped=p.render_into(deepcopy(current))
        tx=canteen.recovery_intent(p,own,capped,NOW+5000,boundary=True)
        capped=self.apply(p,tx,own,capped)
        self.assertEqual(next(x for x in capped[58001]['backhome_hero'] if x['archives_id']==1084)['fatigue'],140)

    def skill_fixture(self, level=70):
        own = {'hero_info_list': [{'hero_base_info': {'id': 1053, 'level': level}, 'unlock': 1}],
               'archives': [{'archive_id': 1053}]}
        home, _ = fresh_backhome(own, NOW)
        row = next(row for row in home['backhome_hero'] if row['archives_id'] == 1053)
        row['hero_id'] = 1053
        row['fatigue'] = 100
        home['dorm'] = [{'id': 6, 'pos_id': 1, 'archives_id': [1053], 'exp': 400,
                         'liked_num': 0, 'give_furnitures': []}]
        values = {0: {'fresh_policy_version': 10}, 10503: {'timestamp': 0},
                  58001: home, 58169: {'hero_pos_list': []}}
        return own, values, canteen.Projector(values)

    def test_native_private_skill_level_boundary_preserves_old_partial_rate(self):
        own, values, p = self.skill_fixture(69)
        current = self.apply(p, canteen.recovery_intent(p, own, values, NOW), own, values)
        tx = canteen.recovery_intent(p, own, current, NOW + 300, boundary=True)
        current = self.apply(p, tx, own, current)
        self.assertEqual(p._recovery_state[1053]['carry'], 3150000)
        # Isolated rule boundary, not a claimed native or formal-save upgrade.
        own['hero_info_list'][0]['hero_base_info']['level'] = 70
        current = self.apply(p, canteen.recovery_intent(p, own, current, NOW + 600), own, current)
        row = next(row for row in current[58001]['backhome_hero'] if row['archives_id'] == 1053)
        self.assertEqual(row['fatigue'], 101)
        self.assertEqual(p._recovery_state[1053], {'version': 2, 'anchor': NOW + 600, 'carry': 1245000})

    def test_legacy_carry_migration_does_not_backfill_new_skill(self):
        own, values, p = self.skill_fixture()
        p._recovery_state[1053] = {'anchor': NOW, 'carry': 4500}
        self.assertIsNone(canteen.recovery_intent(p, own, values, NOW - 1))
        tx = canteen.recovery_intent(p, own, values, NOW + 300)
        current = self.apply(p, tx, own, values)
        self.assertEqual(p._recovery_state[1053], {'version': 2, 'anchor': NOW + 300, 'carry': 3600000})
        self.assertEqual(next(row for row in current[58001]['backhome_hero'] if row['archives_id'] == 1053)['fatigue'], 100)
        current = self.apply(p, canteen.recovery_intent(p, own, current, NOW + 900), own, current)
        self.assertEqual(p._recovery_state[1053]['carry'], 5790000)
        self.assertEqual(next(row for row in current[58001]['backhome_hero'] if row['archives_id'] == 1053)['fatigue'], 101)

