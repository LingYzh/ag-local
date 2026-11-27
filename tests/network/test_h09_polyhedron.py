"""Synthetic pure polyhedron route using actual p18/p54 codec; no live client."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import random
import unittest
import uuid
from unittest.mock import patch
from v5_server.business import h09_polyhedron as poly, h09_polyhedron_rules as rules
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec

NOW=1800000000

class PolyhedronEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec=Codec(Path('v5_server/artifacts/app307-resource321-static/schema.json').read_bytes(),SCHEMA_SHA256)
    def setUp(self):
        self.state=poly.fresh_state(str(uuid.uuid4()),4307301,[1084],NOW)
        self.rng=random.Random(427)
    def apply(self,action,body,now=NOW):
        intent,expected,effects=poly.prepare_intent(self.state,action,body,now,rng=self.rng)
        with patch.object(random,'SystemRandom',side_effect=AssertionError('replay sampled RNG')):
            actual,replayed=poly.apply_intent(self.state,intent)
            for command,message,payload in effects['notifications']:
                self.codec.decode(message,self.codec.encode(message,payload))
        self.assertEqual((actual,replayed),(expected,effects))
        self.state=actual
        return effects
    def begin(self):
        self.apply('start',{'hero_id_list':[1084],'beacon_id_list':[],'difficulty':1})
    def battle_args(self,bid=1):
        run=self.state['run']
        return {'run_id':run['run_id'],'node':run['node'],'stage':run['stage']['stage_id'],
                'attempt':run['attempt']+1,'bid':bid}
    def test_53_actual_system_templates_codec(self):
        self.assertEqual(len(rules.HEROES),53)
        for name,digest in rules.SOURCES.items():
            self.assertEqual(sha256((Path('qa/upstream-20261109/v5_server')/name).read_bytes()).hexdigest(),digest)
        for hero in rules.HEROES:
            payload={'player_info':{'player_id':101,'player_battle_info':{'channel':1,'server':1,
                     'hero_list':[rules.trial_hero(hero)]}}}
            decoded=self.codec.decode('p54_pb.sc_54003',self.codec.encode('p54_pb.sc_54003',payload))
            battle=decoded['player_info']['player_battle_info']['hero_list'][0]
            self.assertEqual((battle['hero_type'],battle['hero_base_info']['id']),(2,rules.HEROES[hero]['standard_id']))
        for command in poly.RPC_ACTIONS:
            reply,message,payload=poly.response_for(command,{'items':[{'id':28,'num':60}]})
            self.assertEqual(reply,command+1)
            decoded=self.codec.decode(message,self.codec.encode(message,payload))
            self.assertEqual(decoded['result'],0)
    def test_full_natural_route_recruit_shop_rewards_and_settlement(self):
        self.begin(); seen=set(); bid=300; end_effect=None
        while self.state['run']['state']==2:
            run=self.state['run']; kind=run['pending']['kind']; seen.add(kind)
            # Native non-combat rooms are also published through 54030.
            # Their p18 choices must remain usable while that scene is open.
            if kind!='battle' and run['latest'] is None:
                bid+=1; self.apply('battle_enter',self.battle_args(bid))
            if kind=='battle':
                bid+=1; args=self.battle_args(bid); battle=self.apply('battle_enter',args)['battle']
                self.assertTrue(all(row['hero_type']==2 for row in battle['templates']))
                end_effect=self.apply('battle_result',{**args,'outcome':1,'characters':None,'kills':1})
            elif kind=='reward': end_effect=self.apply('reward',{'index':1})
            elif kind=='gate': self.apply('gate',{'index':2 if run['tier'] in (1001,1002) else 1})
            elif kind=='recruit': self.apply('recruit',{'hero_id':run['stage']['params'][2]})
            elif kind=='shop':
                if run['stage']['shop']['item_list'][0]['is_available']: self.apply('shop_buy',{'index':1})
                else: self.apply('gate',{'index':1})
            else: self.fail(kind)
        self.assertEqual(seen,{'battle','reward','gate','recruit','shop'})
        self.assertEqual(self.state['run']['tier'],3010)
        self.assertEqual(self.state['cleared_difficulties'],[1])
        self.assertGreater(self.state['end_info']['decision_exp'],0)
        self.assertEqual(end_effect['receipts'],[['polyhedron_run',self.state['run']['run_id']]])
        self.assertEqual({row['id'] for row in end_effect['items']},{29,45,46})
        self.assertNotIn('healthy_difficulty',self.state['lifetime'])
        self.assertEqual(len(poly.initialization_notifications(self.state)),2)
        before=deepcopy(self.state); repeated=self.apply('abandon',{})
        self.assertEqual(self.state,before)
        self.assertEqual((repeated['items'],repeated['receipts']),([],[]))
        old=self.state['run']['run_id']; self.apply('reset',{})
        self.begin(); self.assertEqual(self.state['run']['run_id'],old+1)

    def test_interaction_mutations_invalidate_prior_battle_identity(self):
        self.begin(); args=self.battle_args(100); self.apply('battle_enter',args)
        with self.assertRaisesRegex(ValueError,'battle-pending'):
            self.apply('team',{'fight_id_list':[1084]})
        self.apply('battle_result',{**args,'outcome':1,'characters':None,'kills':0})
        args=self.battle_args(101); self.apply('battle_enter',args)
        self.apply('reward',{'index':1})
        self.assertIsNone(self.state['run']['latest'])
        with self.assertRaisesRegex(ValueError,'attempt-invalid'):
            self.apply('battle_result',{**args,'outcome':1,'characters':None,'kills':0})
    def test_pending_identity_failure_and_rng_sentinel(self):
        self.begin(); before=deepcopy(self.state)
        for action,body in [('gate',{'index':1}),('reward',{'index':0}),('recruit',{'hero_id':0}),('shop_buy',{'index':1}),('reset',{})]:
            with self.assertRaises(ValueError): poly.prepare_intent(self.state,action,body,NOW,rng=self.rng)
            self.assertEqual(self.state,before)
        args=self.battle_args(100)
        for field in ('run_id','node','stage','attempt'):
            bad=deepcopy(args); bad[field]+=1
            with self.assertRaises(ValueError): poly.prepare_intent(self.state,'battle_enter',bad,NOW,rng=self.rng)
            self.assertEqual(self.state,before)
        self.apply('battle_enter',args); before=deepcopy(self.state)
        result={**args,'outcome':1,'characters':None,'kills':1}
        for field in ('run_id','node','stage','attempt','bid'):
            bad=deepcopy(result); bad[field]+=1
            with self.assertRaises(ValueError): poly.prepare_intent(self.state,'battle_result',bad,NOW,rng=self.rng)
            self.assertEqual(self.state,before)
        bad={**result,'characters':[{'hero_id':9999,'health':1,'max_health':1}]}
        with self.assertRaises(ValueError): poly.prepare_intent(self.state,'battle_result',bad,NOW,rng=self.rng)
        self.assertEqual(self.state,before)
        event,_,_=poly.prepare_intent(self.state,'battle_result',result,NOW,rng=self.rng)
        bad=deepcopy(event); bad['random_tape'].append([1,0])
        with self.assertRaises(ValueError): poly.apply_intent(self.state,bad)
        with patch.object(random,'SystemRandom',side_effect=AssertionError('cold sampled RNG')):
            self.codec.encode('p18_pb.sc_18001',poly.render(deepcopy(self.state)))
        self.apply('battle_result',{**result,'outcome':2})
        self.assertEqual(self.state['run']['pending']['kind'],'battle')
        with self.assertRaises(ValueError): poly.prepare_intent(self.state,'battle_result',result,NOW,rng=self.rng)
    def test_terminal_weekly_and_inherited_unknown(self):
        self.state['terminal_exp']=110200
        with self.assertRaisesRegex(ValueError,'terminal-unreachable'): self.apply('terminal',{'upgrade_id_list':[1011,1012]})
        self.apply('terminal',{'upgrade_id_list':[1001,1002]}); self.apply('terminal_reset',{})
        with self.assertRaises(ValueError): self.apply('terminal_reset',{})
        self.state['exp45']=2000
        with self.assertRaisesRegex(ValueError,'period-maintenance-required'):
            poly.prepare_intent(self.state,'claim',{'type':2,'level':1},self.state['period_start']+604800,rng=self.rng)
        paid=self.apply('claim',{'type':2,'level':1})
        self.assertEqual(paid['receipts'],[['polyhedron_week',self.state['period_start'],1]])
        with self.assertRaises(ValueError): self.apply('claim',{'type':2,'level':1})
        start=self.state['period_start']; self.apply('period',{},start+604800)
        self.assertEqual((self.state['exp45'],self.state['reset_times'],self.state['claims']),(0,1,[]))
        self.state['exp45']=60; paid=self.apply('claim',{'type':2,'level':1},start+604800)
        self.assertEqual(paid['receipts'],[['polyhedron_week',start+604800,1]])
        view=poly.render(self.state); view['game']={'state':3}
        legacy=poly.from_legacy(self.state['save_id'],view,{45:60,46:110200},start+604800)
        self.assertEqual(poly.render(legacy),view)
        with self.assertRaisesRegex(ValueError,'legacy-run-unknown'):
            poly.prepare_intent(legacy,'claim',{'type':2,'level':1},start+604800,rng=self.rng)
        event,after,effects=poly.prepare_intent(legacy,'clear_legacy',{},start+604800,rng=self.rng)
        self.assertEqual(effects['items'],[]); self.assertEqual(effects['receipts'],[])
        self.assertIsNone(after['legacy_provider'])
        with self.assertRaisesRegex(ValueError,'legacy-claims-unknown'):
            poly.prepare_intent(after,'claim',{'type':2,'level':1},start+604800,rng=self.rng)

    def test_insufficient_recruit_and_shop_do_not_change_candidate(self):
        self.begin(); args=self.battle_args(1); self.apply('battle_enter',args)
        self.apply('battle_result',{**args,'outcome':1,'characters':None,'kills':1})
        self.apply('reward',{'index':1}); self.apply('gate',{'index':2})
        self.assertEqual(self.state['run']['pending']['kind'],'recruit')
        self.state['run']['coins']=0
        before=deepcopy(self.state); paid=before['run']['stage']['params'][0]
        with self.assertRaisesRegex(ValueError,'coins-insufficient'):
            poly.prepare_intent(self.state,'recruit',{'hero_id':paid},NOW,rng=self.rng)
        self.assertEqual(self.state,before)
        free=before['run']['stage']['params'][2]
        self.apply('recruit',{'hero_id':free}); self.apply('gate',{'index':2})
        self.assertEqual(self.state['run']['pending']['kind'],'shop')
        before=deepcopy(self.state)
        with self.assertRaisesRegex(ValueError,'shop-unavailable'):
            poly.prepare_intent(self.state,'shop_buy',{'index':1},NOW,rng=self.rng)
        self.assertEqual(self.state,before)

    def test_unlock_mapping_astrolabe_beacon_and_slot_evidence(self):
        self.apply('beacon',{'beacon_id':1})
        before=deepcopy(self.state)
        with self.assertRaisesRegex(ValueError,'beacon-slots'):
            self.apply('start',{'hero_id_list':[1084],'beacon_id_list':[1],'difficulty':1})
        self.assertEqual(self.state,before)
        with self.assertRaisesRegex(ValueError,'hero-unavailable'):
            self.apply('unlock_hero',{'hero_id':1094,'owned_heroes':[],'mapping_items':1})
        effects=self.apply('unlock_hero',{'hero_id':1094,'owned_heroes':[1094],'mapping_items':1})
        self.assertEqual(effects['costs'],[{'id':44,'num':1}])
        self.assertEqual(effects['items'],[])
        astro=next(int(k) for k,v in rules.CONTRACT['astrolabes'].items()
                   if v['hero_astrolabe_suit_id']//1000==1094 and v['pre_astrolabe_id']==0)
        self.apply('astrolabe',{'hero_id':1094,'astrolabe_id_list':[astro]})
        self.assertEqual(self.state['heroes']['1094'],[astro])
        with self.assertRaisesRegex(ValueError,'astrolabe-invalid'):
            self.apply('astrolabe',{'hero_id':1084,'astrolabe_id_list':[astro]})

if __name__=='__main__': unittest.main()
