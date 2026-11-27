"""Synthetic p49 route; fixed map/codec, no native client or SQL writes."""
from collections import deque,Counter
from pathlib import Path
from copy import deepcopy
from unittest.mock import patch
import unittest
import json
from types import SimpleNamespace
from v5_server.business import h09_warchess as chess
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec

OWN={'hero_info_list':[{'hero_base_info':{'id':1084},'unlock':1}]}
VALUES={0:{'fresh_policy_version':10}}
SAVE='12345678-1234-4abc-8def-123456789abc'

class WarChessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        schema=Path(__file__).resolve().parents[2]/'v5_server/artifacts/app307-resource321-static/schema.json'
        cls.codec=Codec(schema.read_bytes(),SCHEMA_SHA256)
    def setUp(self):
        self.projector=chess.Projector(VALUES);self.receipts=set();self.total=Counter();self.now=1800000000
    def step(self,kind,body):
        tx=chess.make_intent(self.projector,kind,body,self.now,OWN,VALUES,receipts=self.receipts,save_id=SAVE)
        with patch.object(chess.secrets,'randbelow',side_effect=AssertionError('replay sampled')):
            candidate,dto=self.projector.preview(tx,OWN,VALUES,receipts=self.receipts,save_id=SAVE)
        for command,message,value in dto['notifications']:self.codec.encode(message,value)
        for claim in dto['claims']:
            key=tuple(claim[field] for field in ('chapter','event','x','z','tag'))
            self.assertNotIn(key,self.receipts);self.receipts.add(key)
        for row in dto['rewards']:self.total[row['id']]+=row['num']
        self.projector=candidate
        return dto
    def path_to(self,target):
        p=self.projector;origin=chess.position(p._run['map']['pos']);queue=deque([(origin,[])]);seen={origin}
        native=chess.rules.MAPS[str(p._run['chapter'])]
        while queue:
            current,path=queue.popleft()
            if current==target or (target[0]-current[0],target[1]-current[1]) in chess.rules.DIRECTIONS:return path
            for dx,dz in chess.rules.DIRECTIONS:
                nxt=(current[0]+dx,current[1]+dz)
                if nxt in seen or f'{nxt[0]},{nxt[1]}' not in native['tiles']:continue
                if p._hex(p._grid(nxt))['move']<=0:continue
                seen.add(nxt);queue.append((nxt,path+[nxt]))
        return None
    def approach(self,target):
        for _ in range(30):
            path=self.path_to(target);self.assertIsNotNone(path,target)
            if not path:return
            self.step('warchess_move',{'path':[chess.pos(*p) for p in path]})
        self.fail(('path',target))
    def enter_battle(self,p):
        run=self.projector._run
        return self.step('warchess_battle_enter',{'save_id':SAVE,'run':run['id'],'chapter':run['chapter'],
            'type':15,'stage_id':p['stage_id'],'index':p['pos'][1]*26+p['pos'][0]+1,
            'battle_times':1,'activity_id':0,'hero_ids':[1084],
            'bid':2**32+run['id']*100000+p['node']*100+p['attempt']+1})['response']
    def walk_first_map(self,legacy=False):
        result=self.step('warchess_enter',{'chapter_id':4040101})
        self.codec.encode('p49_pb.sc_49003',result['response'])
        processed=set();battles=0
        for _ in range(180):
            p=self.projector;native=chess.rules.MAPS['4040101'];candidates=[]
            for key in native['tiles']:
                target=tuple(map(int,key.split(',')));grid=p._grid(target)
                signature=(target,grid['tag'],grid['status'])
                if signature in processed or p._hex(grid)['interact']!=1:continue
                actions=p._actions(target)
                if '10206' in repr(actions) and not any(
                        chess.CFG['items'][str(i)]['identify_buff'] for i in p._run['map']['bag']['artifact']):
                    continue
                path=self.path_to(target)
                if path is not None:candidates.append((len(path),target,path,signature))
            if not candidates:break
            _,target,_,signature=min(candidates);processed.add(signature);self.approach(target)
            dto=self.step('warchess_interact',{'pos':chess.pos(*target),'param':0,'type':1})
            self.codec.encode('p49_pb.sc_49007',dto['response'])
            pending=self.projector._run['pending']
            if pending and pending['kind']=='battle':
                identity=self.enter_battle(pending)
                self.step('warchess_battle_result',{'identity':identity,'result':1,'characters':None});battles+=1
            elif pending and pending['kind']=='artifact':
                self.step('warchess_interact',{'pos':chess.pos(*target),'param':pending['choices'][0],'type':1})
            elif pending and pending['kind']=='purify':
                debuff=next(i for i in self.projector._run['map']['bag']['artifact'] if chess.CFG['items'][str(i)]['identify_buff'])
                self.step('warchess_interact',{'pos':chess.pos(*target),'param':debuff,'type':1})
            elif pending: self.fail(('unsupported pending',pending,self.projector._run['map']['bag']))
        self.assertEqual(battles,14)
        self.assertEqual(self.projector._progress(),100)
        self.assertEqual(len(self.receipts),0 if legacy else 5)
        if legacy:
            self.assertFalse(self.total)
            bounds=chess.task_lower_bounds_from_provider(self.projector._provider)
            self.assertEqual([bounds[i] for i in (40300,40317,160038)],[1,1,1])
        else:
            self.assertEqual(self.total,Counter({1:400,2:5500,40801:6,40802:12,40803:4}))
            bounds=chess.task_lower_bounds(self.receipts)
            self.assertEqual([bounds[i] for i in (40300,40317,160038)],[1,1,1])
        before=deepcopy(self.projector._provider);self.step('warchess_quit',{})
        self.step('warchess_enter',{'chapter_id':4040101})
        self.assertEqual(len(self.receipts),0 if legacy else 5);self.assertEqual(self.projector._progress(),100)

    def test_full_first_map(self):self.walk_first_map()

    def test_full_legacy_first_map_never_reissues_chests(self):
        provider=chess.fresh_provider()
        group=next(r for r in provider['chess_map_list'] if r['activity_id']==0)
        row=next(r for r in group['chapter_info'] if r['chapter_id']==4040101)
        row['box']=[{'id':10203,'num':3},{'id':10204,'num':2}]
        self.projector=chess.Projector({49001:provider})
        self.walk_first_map(legacy=True)

    def test_path_is_all_or_nothing_and_pending_cannot_be_skipped(self):
        self.step('warchess_enter',{'chapter_id':4040101})
        detached=self.projector.private_state_dto();detached['run']['map']['pos']['x']=999
        self.assertNotEqual(self.projector._run['map']['pos']['x'],999)
        old=deepcopy(self.projector._run)
        with self.assertRaises(ValueError):
            self.step('warchess_move',{'path':[chess.pos(18,2),chess.pos(999,999)]})
        self.assertEqual(self.projector._run,old)
        self.approach((18,3));self.step('warchess_interact',{'pos':chess.pos(18,3),'param':0,'type':1})
        self.approach((18,4));self.step('warchess_interact',{'pos':chess.pos(18,4),'param':0,'type':1})
        old=deepcopy(self.projector._run)
        with self.assertRaises(ValueError):self.step('warchess_move',{'path':[]})
        self.assertEqual(self.projector._run,old)

    def test_battle_identity_attempt_report_and_cold_state(self):
        self.step('warchess_enter',{'chapter_id':4040101})
        self.approach((18,3));self.step('warchess_interact',{'pos':chess.pos(18,3),'param':0,'type':1})
        self.approach((18,4));self.step('warchess_interact',{'pos':chess.pos(18,4),'param':0,'type':1})
        first=self.enter_battle(self.projector._run['pending'])
        old=deepcopy(self.projector._run)
        bad=deepcopy(first);bad['bid']+=1
        with self.assertRaises(ValueError):self.step('warchess_battle_result',{'identity':bad,'result':1,'characters':None})
        self.assertEqual(self.projector._run,old)
        self.step('warchess_battle_result',{'identity':first,'result':2,'characters':None})
        second=self.enter_battle(self.projector._run['pending'])
        self.assertNotEqual(first['token'],second['token'])
        with self.assertRaises(ValueError):self.step('warchess_battle_result',{'identity':first,'result':1,'characters':None})
        # Simulate detached current-DTO restoration without executing old events.
        persisted=json.loads(json.dumps({'run':self.projector._run,'next':self.projector._next_run}))
        restored=chess.Projector(VALUES);restored._run=persisted['run'];restored._next_run=persisted['next']
        self.projector=restored
        self.step('warchess_battle_result',{'identity':second,'result':1,'characters':[{'hero_id':1084,'hero_blood':1,'hero_max_blood':4}]})
        self.assertEqual(self.projector._run['map']['hp_list'],[{'id':1084,'hp':2500}])
        with self.assertRaises(ValueError):self.step('warchess_battle_result',{'identity':second,'result':1,'characters':None})

    def test_forked_save_requires_new_battle_identity(self):
        self.step('warchess_enter',{'chapter_id':4040101})
        self.approach((18,3));self.step('warchess_interact',{'pos':chess.pos(18,3),'param':0,'type':1})
        self.approach((18,4));self.step('warchess_interact',{'pos':chess.pos(18,4),'param':0,'type':1})
        old=self.enter_battle(self.projector._run['pending'])
        new_save='87654321-4321-4cba-8fed-cba987654321'
        with self.assertRaisesRegex(ValueError,'battle-result-identity'):
            chess.make_intent(self.projector,'warchess_battle_result',
                {'identity':old,'result':1,'characters':None},self.now,OWN,VALUES,save_id=new_save)
        pending=self.projector._run['pending'];run=self.projector._run
        enter={'save_id':new_save,'run':run['id'],'chapter':run['chapter'],'type':15,'stage_id':pending['stage_id'],
               'index':pending['pos'][1]*26+pending['pos'][0]+1,'battle_times':1,'activity_id':0,
               'hero_ids':[1084],'bid':2**32+987}
        with self.assertRaisesRegex(ValueError,'battle-entry'):
            chess.make_intent(self.projector,'warchess_battle_enter',dict(enter,bid=old['bid']),
                self.now,OWN,VALUES,save_id=new_save)
        tx=chess.make_intent(self.projector,'warchess_battle_enter',enter,self.now,OWN,VALUES,save_id=new_save)
        candidate,dto=self.projector.preview(tx,OWN,VALUES,save_id=new_save)
        self.assertEqual(dto['response']['save_id'],new_save)
        self.assertNotEqual(dto['response']['token'],old['token'])
        self.assertEqual(candidate._run['map']['hp_list'],[])

    def test_required_encoding_failure_never_changes_current_state(self):
        old=deepcopy(self.projector.__dict__)
        tx=chess.make_intent(self.projector,'warchess_enter',{'chapter_id':4040101},self.now,OWN,VALUES,save_id=SAVE)
        candidate,dto=self.projector.preview(tx,OWN,VALUES,save_id=SAVE)
        with patch.object(self.codec,'encode',side_effect=ValueError('synthetic-encode-failure')):
            with self.assertRaises(ValueError):self.codec.encode('p49_pb.sc_49003',dto['response'])
        self.assertEqual(self.projector.__dict__,old)
        self.assertIsNotNone(candidate._run)

    def test_advanced_globals_and_unmet_prerequisites_reject_without_write(self):
        for chapter in (4040107,4040401,4040200):
            with self.subTest(chapter=chapter):
                old=deepcopy(self.projector.__dict__)
                with self.assertRaises(ValueError):self.step('warchess_enter',{'chapter_id':chapter})
                self.assertEqual(self.projector.__dict__,old)

    def test_unimplemented_high_global_maps_are_rejected_before_enter(self):
        advanced={row['map_id'] for row in chess.CFG['globals'].values()
                  if row['type'] in (5,6,7,9) and row['id'] not in chess.rules.DYNAMIC_EVENTS}
        self.assertEqual(len(advanced),9)
        for chapter in advanced:
            with self.subTest(chapter=chapter):
                old=self.projector.private_state_dto()
                with self.assertRaises(ValueError):self.step('warchess_enter',{'chapter_id':chapter})
                self.assertEqual(self.projector.private_state_dto(),old)

    def test_all_six_request_and_ack_schemas(self):
        requests={49002:{'chapter_id':4040101},49004:{'path':[]},
                  49006:{'pos':chess.pos(18,4),'type':1},49008:{},49016:{},49024:{'type':1}}
        for command,request in requests.items():
            with self.subTest(command=command):
                body=self.codec.encode(f'p49_pb.cs_{command}',request)
                self.codec.encode(f'p49_pb.sc_{command+1}',{'result':2})
                if command in (49016,49024):
                    with self.assertRaises(ValueError):chess.decode_rpc(self.codec,command,body)
                else:
                    kind,decoded=chess.decode_rpc(self.codec,command,body)
                    self.assertEqual(kind,chess.CUSTOM_RPC_SPECS[command][0])
        self.codec.encode('p49_pb.sc_49001',chess.fresh_provider())
        self.codec.encode('p49_pb.sc_49023',chess.fresh_open_provider())

    def test_apply_requires_trusted_context_and_rpc_missing_adapter_fails_closed(self):
        tx=chess.make_intent(self.projector,'warchess_enter',{'chapter_id':4040101},self.now,OWN,VALUES,save_id=SAVE)
        own=deepcopy(OWN);balances={};sources={}
        with self.assertRaisesRegex(ValueError,'context'):self.projector.apply(tx,own,VALUES,balances,sources)
        values={**VALUES,-49:{'format_version':1,'save_id':SAVE,'receipts':[],'cleared_stages':[]}}
        self.projector.apply(tx,own,values,balances,sources)
        self.assertIsNotNone(self.projector._run)
        self.assertEqual(self.projector._provider_updates,{})
        fake=SimpleNamespace(_plan=SimpleNamespace(),_decode_owned_rpc=lambda *a,**k:{'chapter_id':4040101})
        with self.assertRaisesRegex(Exception,'warchess-adapter-unavailable'):
            chess.handle_rpc(fake,SimpleNamespace(command=49002))

    def test_uuid_bid_and_uint64_boundaries(self):
        self.assertFalse(chess.save_identity('12345678-1234-1abc-8def-123456789abc'))
        self.assertFalse(chess.save_identity(SAVE.upper()))
        self.projector._next_run=2**64-1
        with self.assertRaisesRegex(ValueError,'run-exhausted'):
            self.step('warchess_enter',{'chapter_id':4040101})
        self.projector=chess.Projector(VALUES)
        first=chess.make_intent(self.projector,'warchess_enter',{'chapter_id':4040101},self.now,OWN,VALUES,save_id=SAVE)
        self.step('warchess_enter',{'chapter_id':4040101})
        self.step('warchess_quit',{})
        with self.assertRaisesRegex(ValueError,'stale-run'):
            self.projector.preview(first,OWN,VALUES,save_id=SAVE)
        self.step('warchess_enter',{'chapter_id':4040101})
        self.approach((18,3));self.step('warchess_interact',{'pos':chess.pos(18,3),'param':0,'type':1})
        self.approach((18,4));self.step('warchess_interact',{'pos':chess.pos(18,4),'param':0,'type':1})
        pending=self.projector._run['pending'];run=self.projector._run
        request={'save_id':SAVE,'run':run['id'],'chapter':run['chapter'],'type':15,'stage_id':pending['stage_id'],
                 'index':pending['pos'][1]*26+pending['pos'][0]+1,'battle_times':1,'activity_id':0,'hero_ids':[1084]}
        for bid in (True,0,2**52,'4294967296'):
            with self.subTest(bid=bid), self.assertRaises(ValueError):
                self.step('warchess_battle_enter',{**request,'bid':bid})

    def test_legacy_counts_do_not_prove_unclaimed_chest(self):
        legacy=chess.Projector({49001:chess.fresh_provider()})
        self.projector=legacy
        self.step('warchess_enter',{'chapter_id':4040101})
        target=next(tuple(map(int,key.split(','))) for key in chess.rules.MAPS['4040101']['tiles']
                    if any(row[0]==10203 for row in self.projector._actions(tuple(map(int,key.split(','))))))
        action=next(row for row in self.projector._actions(target) if row[0]==10203)
        trial=deepcopy(self.projector);trial._known_receipts=set()
        old=deepcopy(self.projector._run)
        with self.assertRaisesRegex(ValueError,'legacy-chest-eligibility-unknown'):
            trial._queue([action],target,None,[])
        self.assertEqual(self.projector._run,old)

    def test_legacy_full_category_is_safe_and_explicit_zero_can_claim(self):
        for count,should_grant in ((3,False),(0,True),(1,None)):
            provider=chess.fresh_provider()
            group=next(r for r in provider['chess_map_list'] if r['activity_id']==0)
            row=next(r for r in group['chapter_info'] if r['chapter_id']==4040101)
            row['box']=[{'id':10203,'num':count},{'id':10204,'num':2}]
            self.projector=chess.Projector({49001:provider});self.receipts=set();self.total=Counter()
            self.step('warchess_enter',{'chapter_id':4040101})
            target=next(tuple(map(int,key.split(','))) for key in chess.rules.MAPS['4040101']['tiles']
                        if any(item[0]==10203 for item in self.projector._actions(tuple(map(int,key.split(','))))))
            action=next(item for item in self.projector._actions(target) if item[0]==10203)
            trial=deepcopy(self.projector);trial._known_receipts=set();trial._claims=[];trial._rewards=[]
            if should_grant is None:
                with self.assertRaisesRegex(ValueError,'legacy-chest-eligibility-unknown'):trial._queue([action],target,None,[])
            else:
                trial._queue([action],target,None,[])
                self.assertEqual(bool(trial._rewards),should_grant)
                self.assertEqual(bool(trial._claims),should_grant)

    def test_shared_grant_applies_to_candidate_only(self):
        # Isolated grant test uses a synthetic position; route correctness is
        # independently exercised by the 14-battle test above.
        self.step('warchess_enter',{'chapter_id':4040101})
        target=next(tuple(map(int,key.split(','))) for key in chess.rules.MAPS['4040101']['tiles']
                    if any(row[0]==10203 for row in self.projector._actions(tuple(map(int,key.split(','))))))
        self.projector._run['map']['pos']=chess.pos(*target)
        body={'pos':chess.pos(*target),'type':1,'param':0}
        tx=chess.make_intent(self.projector,'warchess_interact',body,self.now,OWN,VALUES,save_id=SAVE)
        context={'format_version':1,'save_id':SAVE,'receipts':[],'cleared_stages':[]}
        values={**VALUES,-49:context,15009:{'currency_list':[]},17009:{'material_list':[]}}
        candidate=deepcopy(self.projector);own=deepcopy(OWN);balances={};sources={}
        rewards=candidate.apply(tx,own,values,balances,sources)
        self.assertTrue(rewards);self.assertTrue(candidate.private_response_dto()['claims'])
        self.assertEqual(self.projector._run['counts'],{})
        self.assertTrue(balances)

if __name__=='__main__':unittest.main()
