"""Stable period adoption/rollover and permanent SQL receipts; synthetic clocks."""
from copy import deepcopy
from datetime import datetime, timezone, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from v5_server.business import h08_weekly_mode_rules as weekly
from v5_server.business import h08_weekly_modes as modes
from v5_server.business.h08_battle_session import BattleSessionError
from v5_server.business.h09_receipts import extract_transaction_batch
from v5_server.business.h09_runtime_state import mutation_receipts
from v5_server.business.h09_sqlite_store import SQLiteStateStore, StoreError,canonical,import_validated_legacy

ZONE = timezone(timedelta(hours=8))
def instant(day,hour=5,minute=0,second=0):
    return int(datetime(2026,11,day,hour,minute,second,tzinfo=ZONE).timestamp())

def values():
    return {44023:{'now_difficulty':1,'difficulty_id_can_choose':[1,2],
                   'receive_reward':[1],'clear_list':[1],'is_new_difficulty':False,
                   'challenge_info':[{'team_id':1,'clear_state':1,'use_time':20}]},
            45201:{'mode':2,'next_refresh_time':0,'difficulty_list':list(weekly.DIFFICULTY_LIST)}}


class WeeklyPeriodTests(unittest.TestCase):
    def test_normal_exact_stars_and_same_period_claim_dedup(self):
        current = values()
        current[44019] = {'difficulty':1, 'open_difficulty_list':[1,2], 'is_new_difficulty':True}
        current[44009] = {'clear_partition_id_list':[], 'main_partition_star_list':[], 'star_reward_provide_list':[]}
        current[15009] = {'currency_list':[]}; current[17009] = {'material_list':[]}
        p = weekly.Projector(current); p.advance_periods(instant(10), current)
        period = weekly.period_bounds('mythic',instant(10))[0]
        begin = {'kind':'weekly_normal_begin','target_id':3026001,'items':[],'timestamp':instant(10),
                 'request':{'difficulty':1,'period_id':period,'generation':0,'battle_id':10,'hero_ids':[1084]}}
        p.apply(begin, {}, current, {}, {})
        changed = deepcopy(p)
        for difficulty in (2,1):
            tx = {'kind':'weekly_normal_select','target_id':difficulty,'items':[],
                  'timestamp':instant(10),'request':{}}
            changed.apply(tx, {}, current, {}, {})
        complete = {'kind':'weekly_normal_complete','target_id':3026001,'items':[],'timestamp':instant(10),
                    'request':{'difficulty':1,'period_id':period,'generation':1,'battle_id':10,
                    'outcome':1,'elapsed_ms':181000,'stat_ids':[60001],'stat_values':[1],'hero_ids':[1084]}}
        with self.assertRaisesRegex(ValueError, 'normal-battle-stale'):
            changed.preview(complete, {}, current)
        p.apply(complete, {}, current, {}, {})
        self.assertEqual(p._normal_state['stars']['1'], [1,2])
        self.assertEqual(p._normal_state['cleared'], [1])
        claim = {'kind':'weekly_normal_claim','target_id':2,'items':[],'timestamp':instant(10),
                 'request':{'difficulty':1,'period_id':period}}
        balances, sources = {}, {}
        self.assertEqual(p.apply(claim, {}, current, balances, sources), weekly.normal_rules.REWARDS[1])
        with self.assertRaisesRegex(ValueError, 'normal-claim-not-eligible'):
            p.preview(claim, {}, current)
        select = {'kind':'weekly_normal_select','target_id':2,'items':[],'timestamp':instant(10),'request':{}}
        p.apply(select, {}, current, balances, sources)
        self.assertEqual(p._provider_updates[44009]['main_partition_star_list'], [])
        self.assertEqual(p._provider_updates[44009]['star_reward_provide_list'], [2])

    def test_advance_101_intent_is_fixed_and_switch_preserves_progress(self):
        current = values(); p = weekly.Projector(current)
        current[15009] = {'currency_list': []}
        p.advance_periods(instant(10), current)
        tx = weekly.make_mode_select_transaction(101, instant(10))
        roster = list(tx['request']['roster'])
        self.assertEqual(len(set(roster)), 3)
        with patch('random.Random', side_effect=AssertionError('replay sampled')):
            p.apply(tx, {}, current, {}, {})
        current.update(p._provider_updates)
        p._provider['boss_list'][0]['max_point'] = 7000
        claim = weekly.make_claim_transaction(45102, {'point': 7000},
                    {**current, 45101: p._provider}, instant(10), period_id=instant(5))
        p.apply(claim, {}, current, {1:0, 37:0, 41:0, 42:0}, {1:15009, 37:15009, 41:15009, 42:15009})
        self.assertEqual(p._paid_points_101, {7000})
        p.apply(weekly.make_mode_select_transaction(102, instant(10)), {}, current, {}, {})
        current.update(p._provider_updates)
        with patch('random.Random', side_effect=AssertionError('switch sampled')):
            again = weekly.make_mode_select_transaction(101, instant(10), roster=roster)
            p.apply(again, {}, current, {}, {})
        self.assertEqual([row['id'] for row in p._provider['boss_list']], roster)
        self.assertEqual(p._provider['boss_list'][0]['max_point'], 7000)
        self.assertEqual(p._provider['receive_point_list'], [7000])
        next_roster = weekly.make_mode_select_transaction(101, instant(12))['request']['roster']
        p.advance_periods(instant(12), current, roster_101=next_roster)
        self.assertEqual([row['id'] for row in p._provider['boss_list']], next_roster)
        self.assertEqual(p._paid_points_101, set())

    def test_boss_team_owned_locks_and_generation(self):
        current = values(); p = weekly.Projector(current)
        p.advance_periods(instant(10), current)
        p.apply(weekly.make_mode_select_transaction(101, instant(10)), {}, current, {}, {})
        current.update(p._provider_updates)
        own = {'hero_info_list':[{'unlock':1, 'hero_base_info':{'id':1084}}]}
        first, second = p._provider['boss_list'][:2]
        p._provider['boss_list'][1]['used_heroes'] = [1084]
        tx = weekly.make_boss_team_transaction(2, first['id'], [1084,0,0], instant(10))
        with self.assertRaisesRegex(ValueError, 'team-hero-locked'):
            p.preview(tx, own, current)
        p._provider['boss_list'][1]['used_heroes'] = []
        before = p._attempt_generation['dream']
        p.apply(tx, own, current, {}, {})
        self.assertEqual(p._provider['boss_list'][0]['last_heroes_cfg'], [1084,0,0])
        self.assertEqual(p._attempt_generation['dream'], before + 1)
        tx = weekly.make_boss_team_transaction(2, second['id'], [9999], instant(10))
        with self.assertRaisesRegex(ValueError, 'team-hero-not-owned'):
            p.preview(tx, own, current)

    def test_attempt_generation_survives_switch_back_and_team_reset(self):
        current = values()
        current[44021] = {'stage_list': [
            {'difficulty_id': tier, 'stage_id': list(weekly.BLACK_ZONE_RULES[tier]['stage_groups'][0])}
            for tier in (1, 2)]}
        p = weekly.Projector(current)
        balances, sources = {}, {}
        p.apply(weekly.make_black_zone_select_transaction(2, instant(10)), {}, current, balances, sources)
        current.update(p._provider_updates)
        self.assertEqual(p._attempt_generation['mythic'], 1)
        p.apply(weekly.make_black_zone_select_transaction(1, instant(10)), {}, current, balances, sources)
        current.update(p._provider_updates)
        self.assertEqual(p._attempt_generation['mythic'], 2)
        current[44023]['challenge_info'] = [{'team_id': 1, 'clear_state': 1, 'use_time': 12}]
        p.apply(weekly.make_black_zone_reset_transaction(instant(10)), {}, current, balances, sources)
        self.assertEqual(p._attempt_generation['mythic'], 3)
        self.assertEqual(p._provider_updates[44023]['challenge_info'], [])
        self.assertEqual(p._provider_updates[44023]['receive_reward'], [1])
    def test_calendar_exact_boundaries_and_host_timezone_independence(self):
        monday,thursday,next_monday = instant(9),instant(12),instant(16)
        for point,start,end in ((monday-1,instant(5),monday),(monday,monday,thursday),
                                (thursday-1,monday,thursday),(thursday,thursday,next_monday),
                                (thursday+12*3600,thursday,next_monday)):
            self.assertEqual(weekly.period_bounds('mythic',point),(start,end))
        self.assertEqual(weekly.period_bounds('dream',thursday-1),(instant(5),thursday))
        self.assertEqual(weekly.period_bounds('dream',thursday),(thursday,instant(19)))

    def test_inherited_dream_rolls_only_when_its_verified_upper_bound_is_old(self):
        deadline = instant(5)
        current = values()
        for watermark, reset in ((instant(10), True), (instant(12, 6), False)):
            with self.subTest(watermark=watermark):
                projector = weekly.Projector(current)
                projector._provider = weekly.initial_provider()
                projector._provider['boss_list'][0]['max_point'] = 10000
                projector._paid_points = {min(weekly.DREAM_REWARDS)}
                projector._provider['receive_point_list'] = sorted(projector._paid_points)
                inherited = weekly.inherited_dream_period(deadline, watermark)
                projector.advance_periods(instant(12, 7), current, legacy_dream_period=inherited)
                self.assertEqual(projector._period_state['dream'], instant(12))
                self.assertEqual(projector._provider['boss_list'][0]['max_point'], 0 if reset else 10000)
                self.assertEqual(bool(projector._paid_points), not reset)
        self.assertIsNone(weekly.inherited_dream_period(deadline + 1, instant(10)))

    def test_first_adoption_preserves_claims_then_rollover_holds_new_progress(self):
        current = values(); projector = weekly.Projector(current)
        projector._provider = weekly.initial_provider()
        projector._provider['boss_list'][0]['max_point'] = 10000
        projector._paid_points = {min(weekly.DREAM_REWARDS)}
        projector._provider['receive_point_list'] = sorted(projector._paid_points)
        before = deepcopy(projector._provider)
        transitions = projector.advance_periods(instant(10),current)
        self.assertEqual(len(transitions),2)
        self.assertTrue(all(row['adopted'] for row in transitions))
        self.assertEqual(projector._provider,before)
        self.assertNotIn(44023,projector._provider_updates)
        current.update(projector._provider_updates);projector._provider_updates={}
        transitions = projector.advance_periods(instant(12),current)
        self.assertTrue(all(not row['adopted'] for row in transitions))
        self.assertEqual(projector._paid_points,set())
        black = projector._provider_updates[44023]
        self.assertEqual((black['clear_list'],black['receive_reward'],black['challenge_info']),([],[],[]))
        self.assertEqual(black['difficulty_id_can_choose'],[1,2])
        current.update(projector._provider_updates);projector._provider_updates={}
        projector._provider['boss_list'][0]['max_point'] = 5000
        current[44023]['clear_list'] = [2]
        self.assertEqual(projector.advance_periods(instant(12,17),current),[])
        self.assertEqual(projector._provider['boss_list'][0]['max_point'],5000)
        self.assertNotIn(44023,projector._provider_updates)
        held = deepcopy(projector._period_state)
        self.assertEqual(projector.advance_periods(instant(10),current),[])
        self.assertEqual(projector._period_state,held)

    def test_claim_cannot_use_another_period_and_legacy_shape_remains_valid(self):
        current=values();projector=weekly.Projector(current)
        current[44023]['clear_list'].append(2)
        projector.advance_periods(instant(10),current)
        claim=weekly.make_claim_transaction(44028,{'difficulty_id':2},current,instant(10),
                                            period_id=instant(9))
        self.assertIsNotNone(claim)
        stale=deepcopy(claim);stale['request']['period_id']=instant(5)
        with self.assertRaises(ValueError):weekly.validate_intent(stale)
        # An adopted SQL state requires a period identity. Old JSON shapes stay
        # readable as legacy producer facts, never as new SQL claim intents.
        legacy=deepcopy(claim);legacy['request'].pop('period_id')
        weekly.validate_intent(legacy)
        with self.assertRaisesRegex(ValueError,'claim-period-mismatch'):
            projector.preview(legacy,{},current)

    def test_encoded_boundary_crossing_does_not_commit_or_publish_indexes(self):
        clock=[instant(12)-1];writes=[]
        def encode(message,body):
            clock[0]=instant(12)
            return b'encoded'
        plan=SimpleNamespace(_now=lambda:clock[0],_codec=SimpleNamespace(encode=encode),
                             _save_setting=lambda *args:writes.append(args))
        connection=SimpleNamespace(_plan=plan,_next_server_index=1,
            _server_frame=lambda *args,**kwargs:args,_last_request_index=0,_last_ack=0)
        frame=SimpleNamespace(command=54032,index=1,server_index=0)
        with self.assertRaisesRegex(BattleSessionError,'period-crossed'):
            modes._battle_batch(connection,frame,[(54033,'p54_pb.sc_54033',{'result':0})],
                                transaction={'fake':'candidate'},revision=0,
                                period=('mythic',instant(9)))
        self.assertEqual(writes,[])
        self.assertEqual(connection._last_request_index,0)
        self.assertEqual(connection._next_server_index,1)

    def test_sql_period_claim_keys_survive_cold_reopen_and_keep_old_period_receipt(self):
        binding={key:'1'*64 for key in ('session_config_sha256','seed_sha256','content_config_sha256')}
        state={'format_version':7,'binding':binding,'revision':0,'skins':{},'role_transactions':[],
               'daily_sign_claims':[],'seven_day_sign_claims':[],'monthly_card_claims':[]}
        with TemporaryDirectory() as temp:
            path=Path(temp)/'periods.sqlite3'
            import_validated_legacy(path,state=state,original_json=canonical(state),save_id='period-fixture',
                                    binding=binding,domains={})
            receipts=[]
            for now in (instant(10),instant(12)):
                current=values();current[44023]['clear_list'].append(2)
                tx=weekly.make_claim_transaction(44028,{'difficulty_id':2},current,now,
                    period_id=weekly.period_bounds('mythic',now)[0])
                rewards=weekly.claim_rewards(True,[2])
                report=extract_transaction_batch({'role':[tx]},role_results={('role',1):rewards},
                                                  seed_values={},role_highwater={'servant':0,'equipment':0})
                self.assertFalse(report['unsupported'])
                receipt=mutation_receipts(report['receipts'])
                with SQLiteStateStore(path,binding=binding,save_id='period-fixture') as store:
                    store.commit(expected_revision=store.revision,fields={'skins':{}},
                                 appended={'role':[tx]},domains={},receipts=receipt,
                                 effects={('role',1):{'fixture':'period-receipt-uniqueness'}})
                    for key in receipts:self.assertIsNotNone(store.receipt(key))
                    receipts.extend(row['key'] for row in receipt)
                    revision=store.revision
                    with self.assertRaises(StoreError):
                        store.commit(expected_revision=revision,fields={'skins':{}},
                                     appended={'role':[tx]},domains={},receipts=receipt,
                                     effects={('role',1):{'fixture':'period-receipt-uniqueness'}})
                    self.assertEqual(store.revision,revision)
            self.assertEqual(len(set(receipts)),2)

    def test_sql_101_and_102_rewards_have_separate_permanent_keys(self):
        binding={key:'1'*64 for key in ('session_config_sha256','seed_sha256','content_config_sha256')}
        state={'format_version':7,'binding':binding,'revision':0,'skins':{},'role_transactions':[],
               'daily_sign_claims':[],'seven_day_sign_claims':[],'monthly_card_claims':[]}
        with TemporaryDirectory() as temp:
            path=Path(temp)/'advance.sqlite3'
            import_validated_legacy(path,state=state,original_json=canonical(state),save_id='advance-fixture',
                                    binding=binding,domains={})
            keys=[]
            for advance,point in ((101,7000),(102,10000)):
                tx={'kind':'weekly_dream_claim','target_id':advance,'items':[],'timestamp':instant(10),
                    'request':{'claim_ids':[point], 'period_id':instant(5)}}
                rewards=weekly.claim_rewards(False,[point],advance_id=advance)
                report=extract_transaction_batch({'role':[tx]},role_results={('role',1):rewards},
                    seed_values={},role_highwater={'servant':0,'equipment':0})
                self.assertFalse(report['unsupported']); receipts=mutation_receipts(report['receipts'])
                with SQLiteStateStore(path,binding=binding,save_id='advance-fixture') as store:
                    store.commit(expected_revision=store.revision,fields={'skins':{}},appended={'role':[tx]},
                        domains={},receipts=receipts,effects={('role',1):{'fixture':'advance-claim'}})
                    keys.append(receipts[0]['key'])
                    self.assertTrue(all(store.receipt(key) is not None for key in keys))
            self.assertEqual(len(set(keys)),2)


if __name__ == '__main__':unittest.main()
