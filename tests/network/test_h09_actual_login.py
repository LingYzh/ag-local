from copy import deepcopy
from datetime import datetime, timezone
import unittest

from v5_server.business.h09_actual_login import initialize, logical_day, overlay, preview, receipt_key, validate


def utc(year, month, day, hour=0, minute=0, second=0):
    return int(datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc).timestamp())


def provider(version=2, days=3, **extra):
    return {'version':version,'open_sign':False,'login_days':days,**extra}


class ActualLoginTests(unittest.TestCase):
    def test_local_boundary_and_receipt_key_are_version_independent(self):
        before=utc(2026,11,9,20,59,59)
        after=utc(2026,11,9,21,0,0)
        self.assertEqual(logical_day(before),'2026-11-09')
        self.assertEqual(logical_day(after),'2026-11-10')
        self.assertEqual(receipt_key(logical_day(after)),['actual_login','2026-11-10'])
        state=initialize(None,None,True)
        state,fact=preview(state,before)
        self.assertEqual((state['login_days'],fact['logical_day']),(1,'2026-11-09'))
        state,fact=preview(state,after)
        self.assertEqual((state['login_days'],fact['logical_day']),(2,'2026-11-10'))

    def test_same_day_rollback_and_multi_day_gap_only_one_observation(self):
        original=initialize(None,None,True)
        first,fact=preview(original,utc(2026,11,10,0))
        self.assertEqual(original['login_days'],0)
        self.assertEqual(fact,{'logical_day':'2026-11-10','before':0,'after':1,'version':2})
        for timestamp in (utc(2026,11,10,1),utc(2026,11,9,0)):
            same,fact=preview(first,timestamp)
            self.assertEqual(same,first);self.assertIsNone(fact)
        later,fact=preview(first,utc(2026,11,20,0))
        self.assertEqual((later['login_days'],fact['before'],fact['after']),(2,1,2))
        earlier,fact=preview(later,utc(2026,11,19,0))
        self.assertEqual(earlier,later);self.assertIsNone(fact)

    def test_captured_baseline_excludes_baseline_and_earlier_day(self):
        for version in (1,2):
            with self.subTest(version=version):
                p=provider(version,9,award_ids=[999999],unknown={'x':[1]})
                state=initialize(p,utc(2026,11,9,22),False)
                self.assertEqual(state['baseline_logical_day'],'2026-11-10')
                self.assertIsNone(state['last_observed_day'])
                result,fact=preview(state,utc(2026,11,9,0))
                self.assertEqual(result,state);self.assertIsNone(fact)
                same_day,fact=preview(state,utc(2026,11,9,22))
                self.assertEqual(fact,{'logical_day':'2026-11-10','before':9,'after':9,'version':version})
                self.assertEqual(same_day['last_observed_day'],'2026-11-10')
                self.assertEqual(receipt_key(fact['logical_day']),['actual_login','2026-11-10'])
                again,fact=preview(same_day,utc(2026,11,9,23));self.assertEqual(again,same_day);self.assertIsNone(fact)
                result,fact=preview(same_day,utc(2026,11,11,0))
                self.assertEqual(result['login_days'],10);self.assertEqual(fact['version'],version)
                rendered=overlay(result,p)
                self.assertEqual(rendered['version'],version);self.assertEqual(rendered['award_ids'],[999999])
                rendered['unknown']['x'].append(2);self.assertEqual(p['unknown']['x'],[1])

    def test_generated_and_missing_history_first_actual_day(self):
        for generated in (True,False):
            state=initialize(None,utc(2026,11,10,0),generated)
            self.assertEqual(state['source'],'generated' if generated else 'missing_legacy')
            self.assertIsNone(state['baseline_logical_day'])
            updated,fact=preview(state,utc(2026,11,10,0))
            self.assertEqual(updated['login_days'],1);self.assertIsNotNone(fact)
            self.assertEqual(overlay(updated,None),{'version':2,'open_sign':False,'login_days':1})
        generated=initialize(provider(1,8),utc(2026,11,10,0),True)
        updated,fact=preview(generated,utc(2026,11,10,0))
        self.assertEqual((updated['business_version'],updated['login_days'],fact['before']),(1,9,8))

    def test_overlay_uses_state_count_but_preserves_live_awards_and_fields(self):
        state=initialize(provider(1,4,award_ids=[30001]),utc(2026,11,9,0),False)
        state,_=preview(state,utc(2026,11,10,0))
        current=provider(1,4,award_ids=[30001,30002], extra={'n':[1]})
        current['open_sign']=True
        rendered=overlay(state,current)
        self.assertEqual(rendered['login_days'],5);self.assertTrue(rendered['open_sign'])
        self.assertEqual(rendered['award_ids'],[30001,30002]);self.assertEqual(current['login_days'],4)
        rendered['award_ids'].append(30003);self.assertEqual(current['award_ids'],[30001,30002])
        no_awards=provider(1,4)
        self.assertNotIn('award_ids',overlay(state,no_awards))

    def test_invalid_provider_and_state_are_rejected_without_mutation(self):
        invalid_providers=[provider(0,0),provider(3,0),provider(True,0),provider(2,True),
                           {'version':2,'open_sign':1,'login_days':0},
                           provider(2,0,award_ids=[1,1]),provider(2,0,award_ids=[0]),
                           provider(2,0,award_ids=[True]),provider(2,0,extra=float('nan'))]
        for item in invalid_providers:
            with self.subTest(item=item),self.assertRaises(ValueError):initialize(item,utc(2026,11,10),False)
        with self.assertRaises(ValueError):initialize(provider(),None,False)
        with self.assertRaises(ValueError):initialize(None,None,1)
        state=initialize(provider(),utc(2026,11,9),False)
        for key,value in [('format_version',True),('business_version',3),('login_days',True),
                          ('source','unknown'),('baseline_logical_day','2026-2-01'),
                          ('last_observed_day','2026-11-08')]:
            damaged=deepcopy(state);damaged[key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):validate(damaged)
        damaged=deepcopy(state);damaged['extra']=1
        with self.assertRaises(ValueError):validate(damaged)
        for timestamp in (-1,True,1.5,10**30):
            with self.assertRaises(ValueError):preview(state,timestamp)
        for day in ('2026-11-9','2026-02-30',None):
            with self.assertRaises(ValueError):receipt_key(day)

    def test_overflow_rejects_only_new_observation(self):
        state=initialize(provider(2,2**32-1),utc(2026,11,9,22),False)
        unchanged,fact=preview(state,utc(2026,11,9,22))
        self.assertEqual(unchanged['login_days'],state['login_days']);self.assertEqual(fact['before'],fact['after'])
        with self.assertRaises(ValueError):preview(unchanged,utc(2026,11,11))
        self.assertEqual(state['login_days'],2**32-1)


if __name__=='__main__':unittest.main()
