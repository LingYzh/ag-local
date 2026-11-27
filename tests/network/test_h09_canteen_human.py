"""Pure v2 fixed-quantum invariants; no account or actual time is touched."""
import unittest
from copy import deepcopy
from fractions import Fraction
import random
import json
from v5_server.business import h09_canteen_human as human, h09_backhome_skills as skills
from v5_server.business.h08_canteen_business_rules import RULES_DOCUMENT as old

class CanteenHumanQuantumTests(unittest.TestCase):
    def test_interval_partial_rate_change_and_held_work(self):
        q = human.PHYSICAL_Q
        row = {'recipe': {'sell': 10, 'ingredients': {51001: 1}}, 'remaining': 10,
               'phase': {'sold': 0, 'cooked': 0, 'income': 0, 'ingredients': {51001: 0}},
               'sold': 0, 'cooked': 0, 'income': 0, 'tick_work': q // 2,
               'price_percent': 0, 'first_work': None}
        args = dict(tick_seconds=10, service_phase=0, pending=[{'work': 0, 'complete': False}],
                    slots=[row], stock={51001: 10}, bank=0, bank_phase=0, capacity=100, workers={})
        first = human.advance_interval(seconds=5, **args)
        self.assertEqual(first['pending'][0]['work'], q // 4)
        second_row = deepcopy(first['slots'][0]); second_row['tick_work'] = q // 4
        second = human.advance_interval(seconds=5, tick_seconds=10,
            service_phase=first['service_phase'], pending=first['pending'], slots=[second_row],
            stock=first['stock'], bank=first['bank'], bank_phase=first['bank_phase'], capacity=100, workers={})
        self.assertEqual(second['slots'][0]['phase']['sold'], q * 3 // 8)
        self.assertEqual(second['pending'][0]['work'], 0)

        # A held first tick survives a long blocked interval and a cold copy.
        blocked = human.advance_interval(seconds=100000, tick_seconds=10, service_phase=0,
            pending=[{'work': q // 2, 'complete': True}], slots=[row], stock={51001: 0},
            bank=0, bank_phase=0, capacity=100, workers={})
        self.assertEqual(blocked['pending'], [{'work': q // 2, 'complete': True}])
        restored = json.loads(json.dumps(blocked['pending']))
        resumed = human.advance_interval(seconds=10, tick_seconds=10, service_phase=0,
            pending=restored, slots=blocked['slots'], stock={51001: 10}, bank=0,
            bank_phase=0, capacity=100, workers={})
        self.assertEqual(resumed['slots'][0]['phase']['sold'], q // 2)
        self.assertEqual(resumed['pending'][0]['work'], 0)

    def furniture(self):return [{'uid':i,'level':3} for i in old['furniture_uids']]
    def test_all_24_npc_recipes_preserve_v1_one_tick_exactly(self):
        for ident,recipe in old['recipes'].items():
            with self.subTest(recipe=ident):
                v1={'sold':1000,'cooked':2000,'income':3000,
                    'ingredients':{iid:100 for iid in recipe['ingredients']}}
                phase,bank=human.from_v1_phase(v1,4000)
                coeff=skills.canteen_coefficients({1:9601,2:9602,3:9603},self.furniture(),recipe)
                stock={iid:100000 for iid in recipe['ingredients']}
                result=human.advance_food(seconds=47,recipe=recipe,coefficients=coeff,phase=phase,
                    bank_phase=bank,remaining=10000,stock=stock,bank=0,capacity=16000)
                scale=human.PHYSICAL_Q//7308;work=recipe['step_units']
                self.assertEqual(result['work'],work*scale)
                self.assertEqual((result['sold'],result['phase']['sold']),
                                 (divmod(v1['sold']+work,7308)[0],divmod(v1['sold']+work,7308)[1]*scale))
                expected_income=divmod(v1['income']+recipe['sell']*115*work,730800)
                self.assertEqual((result['income'],result['phase']['income']),
                                 (expected_income[0],expected_income[1]*scale))
                for iid,quantity in recipe['ingredients'].items():
                    debit,rem=divmod(v1['ingredients'][iid]+quantity*work,7308)
                    self.assertEqual((result['debits'][iid],result['phase']['ingredients'][iid]),(debit,rem*scale))
    def test_split_observation_equals_contiguous_when_no_boundary(self):
        recipe=next(iter(old['recipes'].values()))
        coeff=skills.canteen_coefficients({1:1084,2:9602,3:9603},self.furniture(),recipe)
        phase={'sold':0,'cooked':0,'income':0,'ingredients':{i:0 for i in recipe['ingredients']}}
        stock={i:100000 for i in recipe['ingredients']}
        args=dict(recipe=recipe,coefficients=coeff,phase=phase,bank_phase=0,remaining=10000,stock=stock,bank=0,capacity=16000)
        whole=human.advance_food(seconds=47,**args)
        first=human.advance_food(seconds=13,**args)
        second=human.advance_food(seconds=34,recipe=recipe,coefficients=coeff,phase=first['phase'],
            bank_phase=first['bank_phase'],remaining=10000-first['sold'],stock=first['stock'],bank=first['bank'],capacity=16000)
        self.assertEqual(second['phase'],whole['phase']);self.assertEqual(second['bank_phase'],whole['bank_phase'])
        self.assertEqual(second['bank'],whole['bank']);self.assertEqual(second['stock'],whole['stock'])
        self.assertEqual(first['sold']+second['sold'],whole['sold'])
    def test_full_bank_and_invalid_phase_do_not_mutate_input(self):
        recipe=next(iter(old['recipes'].values()));coeff=skills.canteen_coefficients({1:9601,2:9602,3:9603},self.furniture(),recipe)
        phase={'sold':0,'cooked':0,'income':0,'ingredients':{i:0 for i in recipe['ingredients']}}
        snapshot=deepcopy(phase);stock={i:100 for i in recipe['ingredients']}
        out=human.advance_food(seconds=10**9,recipe=recipe,coefficients=coeff,phase=phase,
                               bank_phase=0,remaining=20,stock=stock,bank=16000,capacity=16000)
        self.assertEqual(out['work'],0);self.assertEqual(phase,snapshot)
        phase['sold']=human.PHYSICAL_Q
        with self.assertRaises(ValueError):human.advance_food(seconds=1,recipe=recipe,coefficients=coeff,phase=phase,
                               bank_phase=0,remaining=20,stock=stock,bank=0,capacity=16000)

    def test_service_is_once_for_all_menus_and_96h_split_is_identical(self):
        workers={1084:{'fatigue':100000,'carry':0,'cost_units':human.fatigue_cost_units(Fraction(1,25))},
                 1053:{'fatigue':100000,'carry':0,'cost_units':human.fatigue_cost_units(Fraction(1,20))}}
        units=human.service_units_for_seconds(96*3600,47)
        whole=human.advance_service(units=units,service_phase=0,workers=workers)
        self.assertEqual(whole['ticks'],(96*3600)//47)
        first=human.advance_service(units=human.service_units_for_seconds(31*3600,47),service_phase=0,workers=workers)
        second=human.advance_service(units=human.service_units_for_seconds(65*3600,47),
                                     service_phase=first['service_phase'],workers=first['workers'])
        self.assertEqual(second['workers'],whole['workers'])
        self.assertEqual(second['service_phase'],whole['service_phase'])
        # Menu count does not enter this shared service input: one tick with
        # one productive dish or two productive dishes charges the same once.
        one=human.advance_service(units=human.PHYSICAL_Q,service_phase=0,workers=workers)
        self.assertEqual(one['ticks'],1)
        self.assertEqual(one['workers'][1084]['carry'],human.PHYSICAL_Q//25)
        self.assertEqual(one['workers'][1053]['carry'],human.PHYSICAL_Q//20)
    def test_service_stops_at_first_worker_fatigue_exhaustion(self):
        workers={1084:{'fatigue':1,'carry':0,'cost_units':human.fatigue_cost_units(Fraction(1,20))}}
        result=human.advance_service(units=1000*human.PHYSICAL_Q,service_phase=0,workers=workers)
        self.assertEqual(result['ticks'],20);self.assertEqual(result['workers'][1084]['fatigue'],0)
        self.assertEqual(result['service_phase'],0)

    def slot(self,recipe,coeff,remaining=10000):
        return {'recipe':deepcopy(recipe),'remaining':remaining,
                'phase':{'sold':0,'cooked':0,'income':0,'ingredients':{i:0 for i in recipe['ingredients']}},
                'sold':0,'cooked':0,'income':0,'tick_work':human.tick_work(coeff),
                'price_percent':coeff['price_percent'],'first_work':None}

    def test_two_slots_share_one_fatigue_charge_and_stable_stock_order(self):
        recipe={'sell':1,'ingredients':{51001:2}}
        row={'recipe':recipe,'remaining':10,'phase':{'sold':0,'cooked':0,'income':0,'ingredients':{51001:0}},
             'sold':0,'cooked':0,'income':0,'tick_work':human.PHYSICAL_Q//2,'price_percent':0,'first_work':None}
        workers={1084:{'fatigue':100,'carry':0,'cost_units':human.fatigue_cost_units(Fraction(1,20))}}
        out=human.advance_ticks(ticks=100,slots=[row,row],stock={51001:3},bank=0,bank_phase=0,capacity=100,workers=workers)
        self.assertEqual(out['productive_ticks'],2)
        self.assertEqual([slot['sold'] for slot in out['slots']],[1,0])
        self.assertEqual(out['slots'][1]['phase']['sold'],human.PHYSICAL_Q//2)
        self.assertEqual(out['stock'][51001],0)
        self.assertEqual(out['workers'][1084]['carry'],human.PHYSICAL_Q//10)
        self.assertLessEqual(out['segments'],6)
        json.dumps(out,allow_nan=False)

    def test_two_slots_stop_on_capacity_before_later_slot(self):
        row={'recipe':{'sell':101,'ingredients':{51001:1}},'remaining':10,
             'phase':{'sold':0,'cooked':0,'income':0,'ingredients':{51001:0}},
             'sold':0,'cooked':0,'income':0,'tick_work':human.PHYSICAL_Q//2,'price_percent':0,'first_work':None}
        workers={1084:{'fatigue':100,'carry':0,'cost_units':human.fatigue_cost_units(Fraction(1,20))}}
        out=human.advance_ticks(ticks=100,slots=[row,row],stock={51001:100},bank=0,bank_phase=0,capacity=50,workers=workers)
        self.assertEqual(out['bank'],50);self.assertEqual(out['productive_ticks'],1)
        self.assertEqual(out['bank_phase'],0)
        self.assertEqual(out['slots'][0]['phase']['income'],human.INCOME_Q//2)
        self.assertEqual(out['slots'][0]['phase']['sold'],human.PHYSICAL_Q//2)
        self.assertEqual(out['slots'][1]['phase']['sold'],0)
        self.assertEqual(out['workers'][1084]['carry'],human.PHYSICAL_Q//20)
        continued=human.advance_ticks(ticks=1,slots=out['slots'],stock=out['stock'],bank=0,
                                      bank_phase=out['bank_phase'],capacity=1000,workers=out['workers'])
        self.assertEqual(continued['bank'],101)
        self.assertEqual(continued['bank_phase'],0)

    def test_exhausted_menu_does_not_charge_idle_tail(self):
        row={'recipe':{'sell':10,'ingredients':{51001:1}},'remaining':1,
             'phase':{'sold':0,'cooked':0,'income':0,'ingredients':{51001:0}},
             'sold':0,'cooked':0,'income':0,'tick_work':human.PHYSICAL_Q//2,'price_percent':0,'first_work':None}
        workers={1084:{'fatigue':100,'carry':0,'cost_units':human.fatigue_cost_units(Fraction(1,20))}}
        out=human.advance_ticks(ticks=10**9,slots=[row],stock={51001:100},bank=0,bank_phase=0,capacity=1000,workers=workers)
        self.assertEqual(out['productive_ticks'],2)
        self.assertEqual(out['workers'][1084]['carry'],human.PHYSICAL_Q//10)
        self.assertEqual(out['slots'][0]['remaining'],0)
        self.assertLessEqual(out['segments'],2)

    def test_zero_first_tick_does_not_charge_but_later_ticks_work(self):
        row={'recipe':{'sell':10,'ingredients':{51001:1}},'remaining':10,
             'phase':{'sold':0,'cooked':0,'income':0,'ingredients':{51001:0}},
             'sold':0,'cooked':0,'income':0,'tick_work':human.PHYSICAL_Q//2,'price_percent':0,'first_work':0}
        workers={1084:{'fatigue':100,'carry':0,'cost_units':human.fatigue_cost_units(Fraction(1,20))}}
        out=human.advance_ticks(ticks=2,slots=[row],stock={51001:100},bank=0,bank_phase=0,capacity=1000,workers=workers)
        self.assertEqual(out['productive_ticks'],1)
        self.assertEqual(out['workers'][1084]['carry'],human.PHYSICAL_Q//20)
        self.assertEqual(out['slots'][0]['phase']['sold'],human.PHYSICAL_Q//2)

    def test_blocked_partial_retained_until_stock_restored(self):
        row={'recipe':{'sell':10,'ingredients':{51001:1}},'remaining':10,
             'phase':{'sold':0,'cooked':0,'income':0,'ingredients':{51001:0}},
             'sold':0,'cooked':0,'income':0,'tick_work':human.PHYSICAL_Q//2,
             'price_percent':0,'first_work':human.PHYSICAL_Q//4}
        blocked=human.advance_ticks(ticks=1000,slots=[row],stock={51001:0},bank=0,bank_phase=0,capacity=1000,workers={})
        self.assertEqual(blocked['slots'][0]['first_work'],human.PHYSICAL_Q//4)
        self.assertEqual(blocked['productive_ticks'],0)
        repeated=human.advance_ticks(ticks=1000,slots=blocked['slots'],stock=blocked['stock'],bank=0,bank_phase=0,capacity=1000,workers={})
        self.assertEqual(repeated['slots'],blocked['slots'])
        restored=human.advance_ticks(ticks=1,slots=repeated['slots'],stock={51001:1},bank=0,bank_phase=0,capacity=1000,workers={})
        self.assertEqual(restored['slots'][0]['phase']['sold'],human.PHYSICAL_Q//4)
        self.assertIsNone(restored['slots'][0]['first_work'])
        import json
        self.assertEqual(json.loads(json.dumps(repeated['slots'][0]))['first_work'],human.PHYSICAL_Q//4)

    def test_96h_two_slots_one_interval_equals_segmented_observations(self):
        recipes=list(old['recipes'].values())[:2]
        coeffs=[skills.canteen_coefficients({1:1084,2:9602,3:9603},self.furniture(),r) for r in recipes]
        rows=[self.slot(recipe,coeff) for recipe,coeff in zip(recipes,coeffs)]
        stock={iid:100000 for recipe in recipes for iid in recipe['ingredients']}
        workers={1084:{'fatigue':10000,'carry':0,'cost_units':human.fatigue_cost_units(Fraction(1,25))}}
        total=human.advance_service(units=human.service_units_for_seconds(96*3600,47),service_phase=0,workers={})
        one=human.advance_ticks(ticks=total['ticks'],slots=rows,stock=stock,bank=0,bank_phase=0,capacity=1000000,workers=workers)
        first_clock=human.advance_service(units=human.service_units_for_seconds(31*3600,47),service_phase=0,workers={})
        second_clock=human.advance_service(units=human.service_units_for_seconds(65*3600,47),service_phase=first_clock['service_phase'],workers={})
        first=human.advance_ticks(ticks=first_clock['ticks'],slots=rows,stock=stock,bank=0,bank_phase=0,capacity=1000000,workers=workers)
        second=human.advance_ticks(ticks=second_clock['ticks'],slots=first['slots'],stock=first['stock'],
            bank=first['bank'],bank_phase=first['bank_phase'],capacity=1000000,workers=first['workers'])
        for field in ('slots','stock','bank','bank_phase','workers'):
            self.assertEqual(second[field],one[field],field)
        self.assertLessEqual(one['segments'],3)
    def test_partial_old_rate_is_not_retroactively_replaced(self):
        recipe=next(iter(old['recipes'].values()))
        before=skills.canteen_coefficients({1:9601,2:9602,3:9603},self.furniture(),recipe)
        after=skills.canteen_coefficients({1:1084,2:9602,3:9603},self.furniture(),recipe)
        partial=human.accrue_partial(seconds=1,tick_seconds=before['tick_seconds'],service_phase=0,
                                     pending_work=[0],coefficients=[before])
        phase=partial['service_phase'];old_work=partial['pending_work'][0]
        combined=human.finish_partial_tick(service_phase=phase,prior_work=old_work,
                                           new_tick_work=human.tick_work(after))
        expected=(before['physical_per_tick']*Fraction(1,47)+after['physical_per_tick']*Fraction(46,47))*human.PHYSICAL_Q
        self.assertEqual(expected.denominator,1);self.assertEqual(combined,expected.numerator)
        self.assertNotEqual(combined,human.tick_work(after))
        row=self.slot(recipe,after);row['first_work']=combined
        out=human.advance_ticks(ticks=1,slots=[row],stock={i:100 for i in recipe['ingredients']},
                                bank=0,bank_phase=0,capacity=16000,workers={})
        self.assertEqual(out['slots'][0]['phase']['sold'],combined)
    def test_all_single_human_job_food_rates_fit_all_old_tick_periods(self):
        periods={row[1] for row in skills.DATA['settings']['canteen_popular_cost_time']}
        checked=0
        for hero in skills.DATA['heroes']:
            for job in (1,2,3):
                jobs={1:9601,2:9602,3:9603};jobs[job]=hero
                for recipe in old['recipes'].values():
                    try:coeff=skills.canteen_coefficients(jobs,self.furniture(),recipe)
                    except ValueError:continue
                    work=human.tick_work(coeff)
                    self.assertTrue(all(work%period==0 for period in periods),(hero,job))
                    checked+=1
        self.assertEqual(checked,6048)
    def test_batched_shared_resource_matches_independent_tick_reference(self):
        rng=random.Random(319)
        for case in range(250):
            slots=[]
            for _ in range(2):
                slots.append({'recipe':{'sell':rng.randint(1,30),'ingredients':{51001:rng.randint(1,3)}},
                    'remaining':rng.randint(1,8),'phase':{'sold':0,'cooked':0,'income':0,'ingredients':{51001:0}},
                    'sold':0,'cooked':0,'income':0,'tick_work':human.PHYSICAL_Q//rng.choice((2,4,5)),
                    'price_percent':0,'first_work':None})
            stocks={51001:rng.randint(1,20)};capacity=rng.randint(1,250);ticks=rng.randint(1,50)
            actual=human.advance_ticks(ticks=ticks,slots=slots,stock=stocks,bank=0,bank_phase=0,capacity=capacity,workers={})
            expected=deepcopy(slots);stock=stocks[51001];bank=0;bank_phase=0;productive_ticks=0
            for _ in range(ticks):
                productive=False
                if bank>=capacity:break
                for row in expected:
                    if bank>=capacity:break
                    phase=row['phase'];quantity=row['recipe']['ingredients'][51001]
                    work=min(row['tick_work'],row['remaining']*human.PHYSICAL_Q-phase['sold'])
                    if work<=0 or stock==0:continue
                    debit=(phase['ingredients'][51001]+quantity*work)//human.PHYSICAL_Q
                    if debit>stock:continue
                    amount=row['recipe']['sell']*100*work
                    income,phase['income']=divmod(phase['income']+amount,human.INCOME_Q)
                    earned,bank_phase=divmod(bank_phase+amount,human.INCOME_Q)
                    bank+=min(earned,capacity-bank)
                    if bank==capacity:bank_phase=0
                    sold,phase['sold']=divmod(phase['sold']+work,human.PHYSICAL_Q)
                    cooked,phase['cooked']=divmod(phase['cooked']+work,human.PHYSICAL_Q)
                    _,phase['ingredients'][51001]=divmod(phase['ingredients'][51001]+quantity*work,human.PHYSICAL_Q)
                    stock-=debit;row['remaining']-=sold;row['sold']+=sold;row['cooked']+=cooked;row['income']+=income
                    productive=True
                if not productive:break
                productive_ticks+=1
            with self.subTest(case=case):
                self.assertEqual(actual['slots'],expected,repr((case,slots,stocks,capacity,ticks,actual['productive_ticks'],productive_ticks)))
                self.assertEqual((actual['stock'][51001],actual['bank'],actual['bank_phase'],actual['productive_ticks']),
                                 (stock,bank,bank_phase,productive_ticks))

    def test_batched_nonzero_phases_multiple_ingredients_and_fatigue(self):
        rng=random.Random(714)
        q=human.PHYSICAL_Q
        for case in range(200):
            slots=[]
            for _ in range(2):
                ingredients={51001:rng.randint(1,3)}
                if rng.choice((True,False)):ingredients[51002]=rng.randint(1,3)
                work=q//rng.choice((2,4,5))
                slots.append({'recipe':{'sell':rng.randint(1,30),'ingredients':ingredients},
                    'remaining':rng.randint(1,8),
                    'phase':{'sold':q//rng.choice((2,4,5)), 'cooked':q//rng.choice((2,4,5)),
                             'income':human.INCOME_Q//rng.choice((2,4,5)),
                             'ingredients':{i:q//rng.choice((2,4,5)) for i in ingredients}},
                    'sold':0,'cooked':0,'income':0,'tick_work':work,'price_percent':0,
                    'first_work':q//rng.choice((2,4,5)) if rng.choice((True,False)) else None})
            stock={51001:rng.randint(4,30),51002:rng.randint(4,30)}
            workers={1084:{'fatigue':rng.randint(1,3),'carry':0,'cost_units':human.fatigue_cost_units(Fraction(1,20))}}
            capacity=rng.randint(1,250);ticks=rng.randint(1,50)
            actual=human.advance_ticks(ticks=ticks,slots=slots,stock=stock,bank=0,bank_phase=0,capacity=capacity,workers=workers)
            expected=deepcopy(slots);wallet=dict(stock);bank=0;bank_phase=0;done=0
            for _ in range(min(ticks,workers[1084]['fatigue']*20)):
                if bank>=capacity:break
                productive=False
                for row in expected:
                    if bank>=capacity:break
                    phase=row['phase'];recipe=row['recipe'];ingredients=recipe['ingredients']
                    work=row['first_work'] if row['first_work'] is not None else row['tick_work']
                    work=min(work,row['remaining']*q-phase['sold'])
                    if work<=0:
                        row['first_work']=None
                        continue
                    if any(wallet[i]==0 for i in ingredients):continue
                    debit={i:(phase['ingredients'][i]+n*work)//q for i,n in ingredients.items()}
                    if any(wallet[i]<v for i,v in debit.items()):continue
                    row['first_work']=None
                    amount=recipe['sell']*100*work
                    income,phase['income']=divmod(phase['income']+amount,human.INCOME_Q)
                    earned,bank_phase=divmod(bank_phase+amount,human.INCOME_Q)
                    bank+=min(earned,capacity-bank)
                    if bank==capacity:bank_phase=0
                    sold,phase['sold']=divmod(phase['sold']+work,q)
                    cooked,phase['cooked']=divmod(phase['cooked']+work,q)
                    for i,n in ingredients.items():
                        used,phase['ingredients'][i]=divmod(phase['ingredients'][i]+n*work,q);wallet[i]-=used
                    row['remaining']-=sold;row['sold']+=sold;row['cooked']+=cooked;row['income']+=income
                    productive=True
                if not productive:break
                done+=1
            carry=(done*q)//20;fatigue=workers[1084]['fatigue']-carry//q;carry%=q
            with self.subTest(case=case):
                self.assertEqual(actual['slots'],expected,repr((case,slots,stock,capacity,ticks)))
                self.assertEqual((actual['stock'],actual['bank'],actual['bank_phase'],actual['productive_ticks']),
                                 (wallet,bank,bank_phase,done))
                self.assertEqual((actual['workers'][1084]['fatigue'],actual['workers'][1084]['carry']),(fatigue,carry))

if __name__=='__main__':unittest.main()
