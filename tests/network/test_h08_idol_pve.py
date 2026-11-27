"""Synthetic stage-101 controller and persistence tests."""
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import v5_server.business
from v5_server.business import h08_idol_pve as pve
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec
sys.path.insert(0, str(ROOT/'tests/network'))
import test_h07_gear_rpc as gear_support
from test_h07_task_reward_rpc import _values as base_values


def values():
    return {58169:{'attack_hero_id_list':[1084],'hero_list':[{'hero_id':1084,'attribute_list':[240,221,201,220,210]}]},
            58001:{'backhome_hero':[{'archives_id':1084,'hero_id':1284,'fatigue':100}]},
            58189:{'chapter_list':[{'chapter_id':1,'stage_list':[{'stage_id':101,'score':0,'is_clear':False}]}]}}


OWN = {'hero_info_list':[{'unlock':1,'hero_base_info':{'id':1284,'using_skin':0}},
                         {'unlock':1,'hero_base_info':{'id':1084,'using_skin':0}}]}
FINISH = {'battle_type':3,'acc_event':{'give_flower_times':0,'light_fireworks_times':0,'reinforce_times':1}}


def tx(kind, req):
    if kind == 'idol_pve_prepare' and 'attributes' not in req:
        req = dict(req, attributes=[240,221,201,220,210])
    return {'kind':kind,'target_id':101,'items':[],'timestamp':100,'request':req}


class DraftProjectorTests(unittest.TestCase):
    def test_prepare_resume_finish_and_codec(self):
        seed = '01'*32
        prepare = tx('idol_pve_prepare',{'seed':seed})
        finish = tx('idol_pve_finish',deepcopy(FINISH))
        p = pve.Projector(values())
        p.apply(prepare,OWN,values(),{}, {})
        saved = p.private_response_dto()
        self.assertTrue(saved['private_state_changed'])
        self.assertEqual(len(saved['response']['round_list']),9)
        codec = Codec((ROOT/'v5_server/artifacts/app307-resource321-static/schema.json').read_bytes(), SCHEMA_SHA256)
        codec.encode('p58_pb.sc_58187',saved['response'])
        p.apply(prepare,OWN,values(),{}, {})
        resumed = p.private_response_dto()
        self.assertFalse(resumed['private_state_changed'])
        self.assertEqual(resumed['response'],saved['response'])
        before = deepcopy(p._provider)
        p.apply(finish,OWN,values(),{}, {})
        result = p.private_response_dto()
        self.assertTrue(result['private_state_changed'])
        codec.encode('p58_pb.sc_58165',result['response'])
        self.assertIn(result['response']['battle_result'],(1,2))
        self.assertNotEqual(before,p._provider)
        codec.encode('p58_pb.sc_58189',p._provider)
        with self.assertRaises(ValueError): p.apply(finish,OWN,values(),{}, {})
        cold = pve.Projector(values())
        cold.apply(prepare,OWN,values(),{}, {})
        self.assertEqual(cold.private_response_dto()['response'],saved['response'])
        cold.apply(finish,OWN,values(),{}, {})
        self.assertEqual(cold.render_into({}),p.render_into({}))

    def test_invalid_hero_active_skill_and_finish(self):
        p = pve.Projector(values())
        with self.assertRaises(ValueError): p.apply(tx('idol_pve_finish',FINISH),OWN,values(),{}, {})
        bad = values()
        bad[58169]['hero_list'][0]['attribute_list'] = [300]*5
        with self.assertRaises(ValueError): pve._eligible_attributes(bad,OWN)
        with self.assertRaises(ValueError): pve.validate_intent(tx('idol_pve_finish',dict(FINISH,battle_type=2)))

    def test_real_home_identity_and_ownership(self):
        self.assertEqual(pve._eligible_attributes(values(),OWN), [240,221,201,220,210])
        default = values()
        default[58001]['backhome_hero'][0]['hero_id'] = 1084
        self.assertEqual(pve._eligible_attributes(default,OWN), [240,221,201,220,210])
        for field, value in (('archives_id',1284),('hero_id',1095)):
            bad = values()
            bad[58001]['backhome_hero'][0][field] = value
            with self.assertRaises(ValueError): pve._eligible_attributes(bad,OWN)
        duplicate = values()
        duplicate[58001]['backhome_hero'].append(deepcopy(duplicate[58001]['backhome_hero'][0]))
        with self.assertRaises(ValueError): pve._eligible_attributes(duplicate,OWN)
        for missing in (1084,1284):
            unowned = deepcopy(OWN)
            unowned['hero_info_list'] = [h for h in unowned['hero_info_list'] if h['hero_base_info']['id'] != missing]
            with self.assertRaises(ValueError): pve._eligible_attributes(values(),unowned)

    def test_private_response_does_not_alias(self):
        p = pve.Projector(values())
        p.apply(tx('idol_pve_prepare',{'seed':'01'*32}),OWN,values(),{}, {})
        dto = p.private_response_dto()
        dto['response']['round_list'][0]['attack_user_action']['atk_style_id'] = 999
        self.assertNotEqual(p.private_response_dto()['response']['round_list'][0]['attack_user_action']['atk_style_id'],999)


class DraftRpcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec((ROOT/'v5_server/artifacts/app307-resource321-static/schema.json').read_bytes(), SCHEMA_SHA256)

    def test_rpc_commit_resume_finish_and_cold_reopen(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        seed = base_values()
        home_hero = deepcopy(seed[14009]['hero_info_list'][0])
        home_hero['hero_base_info']['id'] = 1284
        seed[14009]['hero_info_list'].append(home_hero)
        hero = deepcopy(seed[14009]['hero_info_list'][0])
        hero['hero_base_info']['id'] = 1084
        seed[14009]['hero_info_list'].append(hero)
        seed.update(values())
        plan = gear_support.GearAtomicRpcTests._plan(self,Path(temp.name)/'settings.json',seed)
        connection = gear_support.GearAtomicRpcTests._connection(self,plan)
        with patch.object(pve.secrets,'token_hex',return_value='01'*32):
            start, _ = gear_support.GearAtomicRpcTests._send(self,connection,58186,{'stage_id':101})
        self.assertEqual(start['result'],0)
        self.assertEqual(plan._settings_store.snapshot()['revision'],1)
        with patch.object(pve.secrets,'token_hex',side_effect=AssertionError('must not draw')) as no_draw:
            resumed, _ = gear_support.GearAtomicRpcTests._send(self,connection,58186,{'stage_id':101})
        no_draw.assert_not_called()
        self.assertEqual(resumed,start)
        self.assertEqual(plan._settings_store.snapshot()['revision'],1)
        plan._settings_store.close()
        # Later training/skin updates do not rewrite an existing battle.
        seed[58169]['hero_list'][0]['attribute_list'] = [300]*5
        seed[14009]['hero_info_list'][-1]['hero_base_info']['using_skin'] = 999
        plan = gear_support.GearAtomicRpcTests._plan(self,Path(temp.name)/'settings.json',seed)
        connection = gear_support.GearAtomicRpcTests._connection(self,plan)
        with patch.object(pve.secrets,'token_hex',side_effect=AssertionError('must not draw')) as no_draw:
            cold_resume, _ = gear_support.GearAtomicRpcTests._send(self,connection,58186,{'stage_id':101})
        no_draw.assert_not_called()
        self.assertEqual(cold_resume,start)
        self.assertEqual(plan._settings_store.snapshot()['revision'],1)
        from v5_server.business.h07_account_snapshot import InitializationError
        with patch.object(plan,'_save_setting',side_effect=InitializationError('settings-store-role-revision-conflict')):
            conflict, _ = gear_support.GearAtomicRpcTests._send(self,connection,58164,FINISH)
        self.assertEqual(conflict['result'],2)
        self.assertEqual(plan._settings_store.snapshot()['revision'],1)
        done, replies = gear_support.GearAtomicRpcTests._send(self,connection,58164,FINISH)
        self.assertEqual(done['result'],0)
        self.assertEqual([r.command for r in replies],[58189,58165])
        snapshot = plan._settings_store.snapshot()
        self.assertEqual(snapshot['revision'],2)
        repeated, _ = gear_support.GearAtomicRpcTests._send(self,connection,58164,FINISH)
        self.assertEqual(repeated['result'],2)
        self.assertEqual(plan._settings_store.snapshot()['revision'],2)
        plan._settings_store.close()
        cold = gear_support.GearAtomicRpcTests._plan(self,Path(temp.name)/'settings.json',seed)
        self.assertEqual(cold._settings_store.snapshot()['role_transactions'],snapshot['role_transactions'])

    def test_encode_and_cas_failures_do_not_commit(self):
        from v5_server.business.h07_account_snapshot import InitializationError
        from v5_server.business.h07_settings_store import SettingsStoreError
        from v5_server.network.codec import CodecError
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        seed = base_values()
        home_hero = deepcopy(seed[14009]['hero_info_list'][0])
        home_hero['hero_base_info']['id'] = 1284
        seed[14009]['hero_info_list'].append(home_hero)
        hero = deepcopy(seed[14009]['hero_info_list'][0])
        hero['hero_base_info']['id'] = 1084
        seed[14009]['hero_info_list'].append(hero)
        seed.update(values())
        plan = gear_support.GearAtomicRpcTests._plan(self,Path(temp.name)/'settings.json',seed)
        connection = gear_support.GearAtomicRpcTests._connection(self,plan)
        original = plan._codec.encode
        def fail_response(name, data):
            if name == 'p58_pb.sc_58187':
                raise CodecError('synthetic')
            return original(name,data)
        with patch.object(pve.secrets,'token_hex',return_value='01'*32), patch.object(plan._codec,'encode',side_effect=fail_response):
            with self.assertRaises(InitializationError):
                gear_support.GearAtomicRpcTests._send(self,connection,58186,{'stage_id':101})
        self.assertEqual(plan._settings_store.snapshot()['revision'],0)
        connection = gear_support.GearAtomicRpcTests._connection(self,plan)
        with patch.object(pve.secrets,'token_hex',return_value='01'*32), patch.object(plan,'_save_setting',side_effect=InitializationError('settings-store-role-revision-conflict')):
            rejected, _ = gear_support.GearAtomicRpcTests._send(self,connection,58186,{'stage_id':101})
        self.assertEqual(rejected['result'],2)
        self.assertEqual(plan._settings_store.snapshot()['revision'],0)
        connection = gear_support.GearAtomicRpcTests._connection(self,plan)
        with patch.object(pve.secrets,'token_hex',return_value='01'*32), patch.object(plan._settings_store,'commit_role_transaction',side_effect=SettingsStoreError('synthetic-io')):
            with self.assertRaises(InitializationError):
                gear_support.GearAtomicRpcTests._send(self,connection,58186,{'stage_id':101})
        self.assertEqual(plan._settings_store.snapshot()['revision'],0)

    def test_private_dto_does_not_mutate_warm_checkpoint(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        seed = base_values()
        home_hero = deepcopy(seed[14009]['hero_info_list'][0])
        home_hero['hero_base_info']['id'] = 1284
        seed[14009]['hero_info_list'].append(home_hero)
        hero = deepcopy(seed[14009]['hero_info_list'][0])
        hero['hero_base_info']['id'] = 1084
        seed[14009]['hero_info_list'].append(hero)
        seed.update(values())
        plan = gear_support.GearAtomicRpcTests._plan(self,Path(temp.name)/'settings.json',seed)
        connection = gear_support.GearAtomicRpcTests._connection(self,plan)
        with patch.object(pve.secrets,'token_hex',return_value='01'*32):
            original, _ = gear_support.GearAtomicRpcTests._send(self,connection,58186,{'stage_id':101})
        settings = plan._settings_store.snapshot()
        now = plan._now()
        _day, _days, initial, sources = plan._daily_sign_snapshot(now,settings,include_role_transactions=False)
        private = {pve.REPLAY_KEY:None}
        plan._role_projection(now,settings,initial,sources,private_projectors=private)
        private[pve.REPLAY_KEY]['response']['round_list'][0]['attack_user_action']['atk_style_id'] = 999
        again, _ = gear_support.GearAtomicRpcTests._send(self,connection,58186,{'stage_id':101})
        self.assertEqual(again,original)

    def test_tie_is_committed_as_non_win(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        seed = base_values()
        home_hero = deepcopy(seed[14009]['hero_info_list'][0])
        home_hero['hero_base_info']['id'] = 1284
        seed[14009]['hero_info_list'].append(home_hero)
        hero = deepcopy(seed[14009]['hero_info_list'][0])
        hero['hero_base_info']['id'] = 1084
        seed[14009]['hero_info_list'].append(hero)
        seed.update(values())
        plan = gear_support.GearAtomicRpcTests._plan(self,Path(temp.name)/'settings.json',seed)
        connection = gear_support.GearAtomicRpcTests._connection(self,plan)
        tie = {'sum_score':100,'peculiarity_score':50,'skill_add_score':0,'skill_decrease_score':0}
        with patch.object(pve.secrets,'randbelow',return_value=0), patch.object(pve,'_settlement',return_value=tie):
            result, _ = gear_support.GearAtomicRpcTests._send(self,connection,58186,{'stage_id':101})
            done, _ = gear_support.GearAtomicRpcTests._send(self,connection,58164,FINISH)
        self.assertEqual(result['result'],0)
        self.assertEqual(done['battle_result'],2)
        self.assertEqual(plan._settings_store.snapshot()['revision'],2)

    def test_unlocked_active_and_unsupported_finish_do_not_commit(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        seed = base_values()
        home_hero = deepcopy(seed[14009]['hero_info_list'][0])
        home_hero['hero_base_info']['id'] = 1284
        seed[14009]['hero_info_list'].append(home_hero)
        hero = deepcopy(seed[14009]['hero_info_list'][0])
        hero['hero_base_info']['id'] = 1084
        seed[14009]['hero_info_list'].append(hero)
        seed.update(values())
        seed[58169]['hero_list'][0]['attribute_list'] = [280]*5
        plan = gear_support.GearAtomicRpcTests._plan(self,Path(temp.name)/'settings.json',seed)
        connection = gear_support.GearAtomicRpcTests._connection(self,plan)
        with patch.object(pve.secrets,'randbelow',return_value=0):
            accepted, _ = gear_support.GearAtomicRpcTests._send(self,connection,58186,{'stage_id':101})
        self.assertEqual(accepted['result'],0)
        bad_finish = dict(FINISH,battle_type=2)
        rejected, _ = gear_support.GearAtomicRpcTests._send(self,connection,58164,bad_finish)
        self.assertEqual(rejected['result'],2)
        self.assertEqual(plan._settings_store.snapshot()['revision'],1)

    def test_finish_updates_only_existing_stage_task_progress(self):
        from v5_server.business.h07_account_snapshot import InitializationError
        from v5_server.network.codec import CodecError
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        seed = base_values()
        home_hero = deepcopy(seed[14009]['hero_info_list'][0])
        home_hero['hero_base_info']['id'] = 1284
        seed[14009]['hero_info_list'].append(home_hero)
        hero = deepcopy(seed[14009]['hero_info_list'][0])
        hero['hero_base_info']['id'] = 1084
        seed[14009]['hero_info_list'].append(hero)
        seed.update(values())
        seed[28001]['assignment_list'] += [
            {'id':i,'progress':0,'complete_flag':0,'expired_timestamp':0}
            for i in (10101,10102,10103)
        ]
        seed[15009] = {'currency_list':[{'id':1,'num':10},{'id':2,'num':10000},{'id':39,'num':20}]}
        seed[17009] = {'material_list':[{'id':41201,'num':40},{'id':22003,'num':30},{'id':41701,'num':40}]}
        plan = gear_support.GearAtomicRpcTests._plan(self,Path(temp.name)/'settings.json',seed)
        connection = gear_support.GearAtomicRpcTests._connection(self,plan)
        with patch.object(pve.secrets,'token_hex',return_value='01'*32):
            _start, _ = gear_support.GearAtomicRpcTests._send(self,connection,58186,{'stage_id':101})
        result, frames = gear_support.GearAtomicRpcTests._send(self,connection,58164,dict(FINISH,acc_event={'give_flower_times':0,'light_fireworks_times':0,'reinforce_times':0}))
        self.assertEqual(result['result'],0)
        points = result['attacker_data']['sum_score']
        expected = {i for i,t in ((10101,3400),(10102,3700),(10103,4500)) if points >= t}
        notices = [f for f in frames if f.command == 28007]
        self.assertEqual(bool(notices),bool(expected))
        self.assertEqual(expected,{10101,10102})
        if expected:
            rows = self.codec.decode('p28_pb.sc_28007',notices[0].body)['progress_list']
            self.assertEqual({r['id'] for r in rows},expected)
            self.assertTrue(all(r['progress'] == 1 and r['complete_flag'] == 0 for r in rows))
        self.assertNotIn(17023,[f.command for f in frames])
        self.assertEqual(plan._settings_store.snapshot()['revision'],2)
        original_encoder = plan._codec.encode
        def fail_claim(name,data):
            if name == 'p28_pb.sc_28011':
                raise CodecError('synthetic')
            return original_encoder(name,data)
        claim_connection = gear_support.GearAtomicRpcTests._connection(self,plan)
        with patch.object(plan._codec,'encode',side_effect=fail_claim):
            with self.assertRaises(InitializationError):
                gear_support.GearAtomicRpcTests._send(self,claim_connection,28010,{'id':10101})
        self.assertEqual(plan._settings_store.snapshot()['revision'],2)
        claim_connection = gear_support.GearAtomicRpcTests._connection(self,plan)
        with patch.object(plan,'_save_setting',side_effect=InitializationError('settings-store-role-revision-conflict')):
            failed, _ = gear_support.GearAtomicRpcTests._send(self,claim_connection,28010,{'id':10101})
        self.assertEqual(failed['result'],2)
        self.assertEqual(plan._settings_store.snapshot()['revision'],2)
        claimed, claim_frames = gear_support.GearAtomicRpcTests._send(self,connection,28010,{'id':10101})
        self.assertEqual(claimed['result'],0)
        self.assertEqual({x['id']:x['num'] for x in claimed['reward_list']},{1:10,39:3000,22003:2})
        self.assertIn(17023,[f.command for f in claim_frames])
        again, _ = gear_support.GearAtomicRpcTests._send(self,connection,28010,{'id':10101})
        self.assertEqual(again.get('reward_list',[]),[])
        self.assertEqual(plan._settings_store.snapshot()['revision'],3)
        second, _ = gear_support.GearAtomicRpcTests._send(self,connection,28010,{'id':10102})
        self.assertEqual(second['result'],0)
        self.assertEqual({x['id']:x['num'] for x in second['reward_list']},{1:20,39:3000,22003:2})
        self.assertEqual(plan._settings_store.snapshot()['revision'],4)

    def test_score_task_boundaries_and_seed_best_not_a_transaction(self):
        from v5_server.business import h07_task_rewards
        class Projector:
            _response = {'result':0,'attacker_data':{'sum_score':0}}
        projector = Projector()
        finish = {'kind':'idol_pve_finish'}
        for points, expected in ((3399,set()),(3400,{10101}),(3699,{10101}),
                                 (3700,{10101,10102}),(4499,{10101,10102}),
                                 (4500,{10101,10102,10103})):
            projector._response['attacker_data']['sum_score'] = points
            self.assertEqual(set(pve.task_progress_for_projector(finish,projector)),expected)
        seed = base_values()
        seed.update(values())
        seed[58189]['chapter_list'][0]['stage_list'][0]['score'] = 5000
        seed[28001]['assignment_list'] += [{'id':i,'progress':0,'complete_flag':0,'expired_timestamp':0} for i in (10101,10102,10103)]
        state = h07_task_rewards.project_task_state(seed,{'role_transactions':[]},seed[10503]['timestamp'])
        self.assertTrue(all(state.tasks[i]['progress'] == 0 for i in (10101,10102,10103)))
        with self.assertRaises(ValueError):
            h07_task_rewards._check_sources({39:0xffffffff},{39:15009},((39,3000),))
        self.assertNotIn(10104,h07_task_rewards.TASK_RULES)
        with self.assertRaises(ValueError):
            h07_task_rewards.validate_claim_period(seed,seed[10503]['timestamp'],task_id=10104)

    def test_high_score_claims_only_configured_material_once(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        seed = base_values()
        home_hero = deepcopy(seed[14009]['hero_info_list'][0])
        home_hero['hero_base_info']['id'] = 1284
        seed[14009]['hero_info_list'].append(home_hero)
        hero = deepcopy(seed[14009]['hero_info_list'][0])
        hero['hero_base_info']['id'] = 1084
        seed[14009]['hero_info_list'].append(hero)
        seed.update(values())
        seed[58169]['hero_list'][0]['attribute_list'] = [275,280,280,280,280]
        seed[28001]['assignment_list'].append({'id':10103,'progress':0,'complete_flag':0,'expired_timestamp':0})
        seed[15009] = {'currency_list':[{'id':2,'num':10000}]}
        seed[17009] = {'material_list':[{'id':41201,'num':40},{'id':41701,'num':40}]}
        plan = gear_support.GearAtomicRpcTests._plan(self,Path(temp.name)/'settings.json',seed)
        connection = gear_support.GearAtomicRpcTests._connection(self,plan)
        with patch.object(pve.secrets,'token_hex',return_value='01'*32):
            started, _ = gear_support.GearAtomicRpcTests._send(self,connection,58186,{'stage_id':101})
        self.assertEqual(started['result'],0)
        result, _ = gear_support.GearAtomicRpcTests._send(self,connection,58164,FINISH)
        self.assertGreaterEqual(result['attacker_data']['sum_score'],4500)
        claim, _ = gear_support.GearAtomicRpcTests._send(self,connection,28010,{'id':10103})
        self.assertEqual(claim['result'],0)
        self.assertEqual(claim['reward_list'],[{'id':41701,'num':50}])
        again, _ = gear_support.GearAtomicRpcTests._send(self,connection,28010,{'id':10103})
        self.assertEqual(again.get('reward_list',[]),[])
        self.assertEqual(plan._settings_store.snapshot()['revision'],3)
