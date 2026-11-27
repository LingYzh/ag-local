from copy import deepcopy
from pathlib import Path
import unittest

from tools.research.current_config_tables import plain, read_constant_return
from v5_server.business import h08_hero_choice_rules as rules, h08_item_use as use
from v5_server.business.h08_item_grants import _locked_hero_row
from tests.network import test_h08_item_use as harness

ROOT = Path(__file__).resolve().parents[2]
QA = ROOT / 'qa/h08-contract-exhaustion-20261029/fragment-choice-research'
NOW = 1792896000

def request(box=30204, count=1, index=1):
    return {'use_item_list': [{'item_info': {'id': box, 'num': count}, 'use_list': [index]}]}

class HeroChoiceTests(unittest.TestCase):
    def test_all_boxes_and_default_weapon_join_match_frozen_config(self):
        a = plain(read_constant_return('ItemCfg.lua', (QA / 'ItemCfg.lua.bytes').read_bytes()))
        b = plain(read_constant_return('ItemCfg2.lua', (QA / 'ItemCfg2.lua.bytes').read_bytes()))
        actual = {int(k): tuple(tuple(x) for x in v['param']) for k, v in a.items()
                  if type(v) is dict and v.get('sub_type') == 515 and v.get('param')
                  and all(type(x) is list and str(x[0]) in b and b[str(x[0])].get('type') == 2 for x in v['param'])}
        self.assertEqual(actual, rules.HERO_CHOICE_PACKAGES)
        self.assertEqual(len(actual), 20)
        self.assertEqual((len(actual[30204]), len(actual[30022])), (33, 6))
        for hero, weapon in rules.DEFAULT_PORTRAITS.items():
            found = [int(k) for k,v in b.items() if type(v) is dict and v.get('type') == 11
                     and v.get('sub_type') == 1 and v.get('icon') == b[str(hero)]['icon']]
            self.assertEqual(found, [weapon])
        choice_heroes = {x[0] for options in actual.values() for x in options}
        self.assertLessEqual(choice_heroes, set(rules.DEFAULT_PORTRAITS))
        self.assertEqual(rules.DEFAULT_PORTRAITS[1066], 2110661)
        hero_cfg = plain(read_constant_return('HeroCfg.lua', (ROOT / 'qa/h07/prologue-player-current-assets-20261023/HeroCfg.lua.bytes').read_bytes()))
        self.assertEqual(rules.HERO_TEMPLATES, {ident: (hero_cfg[str(ident)]['unlock_star'], tuple(hero_cfg[str(ident)]['skills'])) for ident in rules.DEFAULT_PORTRAITS})

    def test_projection_preserves_hero_and_notifications_and_atomic_failures(self):
        hero = _locked_hero_row(1066)
        hero['custom_extension'] = {'keep': [3]}
        own = {'hero_info_list': [hero], 'other': [9]}
        values = {17009: {'material_list': [{'id': 30204, 'num': 1}]}, 32009: {'icon_list': []}}
        tx = use.make_transaction(17012, request(), NOW)
        self.assertEqual(tx['kind'], 'hero_item_use')
        balances, sources = {30204: 1}, {30204: 17009}
        trial = use.Projector(values)
        self.assertEqual(trial.apply(tx, own, values, balances, sources), [{'id':1066,'num':1}])
        expected = deepcopy(hero); expected['unlock'] = 1
        self.assertEqual(own, {'hero_info_list':[expected], 'other':[9]})
        self.assertEqual((balances, sources), ({30204:0}, {30204:17009}))
        self.assertEqual(trial._provider_updates[32009]['icon_list'], [{'id':2110661,'lasted_time':0,'obtain_time':NOW}])
        self.assertEqual([x[2] for x in trial._notifications], [
            {'normal_items':[{'id':2110661,'num':1,'time_valid':0}]}, {'normal_items':[{'id':1066,'num':1}]}])
        for invalid_own, balance in [({'hero_info_list': []}, 1), (own, 1),
                ({'hero_info_list':[hero,hero]}, 1), ({'hero_info_list':[{'hero_base_info': {'id':1066}, 'unlock':0}]}, 1),
                ({'hero_info_list':[hero]}, 0)]:
            o=deepcopy(invalid_own); b={30204:balance}; src={30204:17009}; snapshot=deepcopy((o,b,src))
            with self.assertRaises(ValueError): use.Projector(values).apply(tx,o,values,b,src)
            self.assertEqual((o,b,src),snapshot)

    def test_invalid_requests_never_make_intent(self):
        for req in [request(count=2),request(index=0),request(index=34),
                    {'use_item_list': request()['use_item_list'] + request(30022)['use_item_list']},
                    {'use_item_list':[{'item_info':{'id':30204,'num':1,'time_valid':2},'use_list':[1]}]}]:
            self.assertIsNone(use.make_transaction(17012,req,NOW))
        old = use.make_transaction(17012, request(), NOW)
        old['kind']='asset_item_use'; old['request'].update(servant_uids=[],equipment_uids=[])
        with self.assertRaises(ValueError): use.validate_intent(old)

    def test_wire_reply_and_replay_with_cas_failure(self):
        from v5_server.network.codec import Codec
        from v5_server.business.h06_session import SCHEMA_SHA256
        codec=Codec((ROOT/'v5_server/artifacts/app307-resource321-static/schema.json').read_bytes(), SCHEMA_SHA256)
        values={14009:{'hero_info_list':[_locked_hero_row(1066)]},17009:{'material_list':[{'id':30204,'num':1}]},32009:{'icon_list':[]}}
        plan=harness._Plan(codec,values); conn=harness._connection(plan)
        frame, decoded=harness._request(codec,request())
        output=use.handle_item_use_rpc(conn,frame,decoded)
        frames=output
        self.assertEqual([f.command for f in frames], [17023,17023,17023,17013])
        self.assertEqual([codec.decode('p17_pb.sc_17023',f.body) for f in frames[:3]], [
            {'normal_items':[{'id':2110661,'num':1,'time_valid':0}]}, {'normal_items':[{'id':1066,'num':1}]},
            {'normal_items':[{'id':30204,'num':0}]}])
        self.assertEqual(codec.decode('p17_pb.sc_17013',frames[3].body),{'result':0,'drop_list':[{'id':1066,'num':1}]})
        state=plan._settings_store.snapshot(); _,_,base,src=plan._daily_sign_snapshot(NOW,state)
        own,balances,_,drops=plan._role_projection(NOW,state,base,src)
        self.assertEqual((own['hero_info_list'][0]['unlock'],balances[30204],drops),(1,0,[[{'id':1066,'num':1}]]))
        plan2=harness._Plan(codec,values);plan2._settings_store.fail_commit='revision-conflict'
        conn2=harness._connection(plan2);frame2,decoded2=harness._request(codec,request())
        rejected=use.handle_item_use_rpc(conn2,frame2,decoded2)
        self.assertEqual([f.command for f in rejected],[17013])
        self.assertEqual(codec.decode('p17_pb.sc_17013',rejected[0].body)['result'],2)
        self.assertEqual(plan2._settings_store.state['role_transactions'],[])
    def test_durable_reopen_interleaved_fragment_servant_and_ordinary(self):
        import tempfile
        from tests.network import test_h07_gear_rpc, test_h07_character_growth
        from v5_server.network.codec import Codec
        from v5_server.business.h06_session import SCHEMA_SHA256
        codec=Codec((ROOT/'v5_server/artifacts/app307-resource321-static/schema.json').read_bytes(), SCHEMA_SHA256)
        fixture=test_h07_gear_rpc.GearAtomicRpcTests();fixture.codec=codec
        fixture.addCleanup=lambda *_args,**_kwargs: None
        hero=test_h07_character_growth._hero(1075);hero['hero_base_info']['star']=100
        skin_hero=_locked_hero_row(1037);skin_hero['unlock']=1
        own={'hero_info_list':[hero,_locked_hero_row(1066),skin_hero], 'piece_list':[]}
        extra={14009:own,17009:{'material_list':[{'id':30204,'num':1},{'id':30009,'num':1},
                                                  {'id':30059,'num':1},{'id':30024,'num':1},{'id':22003,'num':1}]},
               32009:{'icon_list':[]}}
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'settings.json'; plan=fixture._plan(path,extra)
            try:
                conn=fixture._connection(plan)
                initial=plan._settings_store.snapshot()
                for bad in (request(count=2),request(index=34),
                            {'use_item_list':[{'item_info':{'id':30204,'num':1,'time_valid':7},'use_list':[1]}]}):
                    response, frames=fixture._send(conn,17012,bad)
                    self.assertEqual(response['result'],2)
                    self.assertEqual([f.command for f in frames],[17013])
                    self.assertEqual(plan._settings_store.snapshot(),initial)
                for req in (request(), request(30009), request(30059), request(30024),
                            {'use_item_list':[{'item_info':{'id':22003,'num':1}}]}):
                    result, frames=fixture._send(conn,17012,req)
                    self.assertEqual(result['result'],0)
                state=plan._settings_store.snapshot()
                self.assertEqual([x['kind'] for x in state['role_transactions']],
                                 ['hero_item_use','asset_item_use','asset_item_use','asset_item_use','ordinary_item_use'])
                before=plan._role_projection(plan._now(),state,dict(plan._base_balances),dict(plan._base_sources))
                self.assertEqual(before[0]['hero_info_list'][1]['unlock'],1)
                self.assertEqual(before[0]['piece_list'],[{'id':1075,'num':1}])
                self.assertEqual(before[1][30204],0)
                self.assertEqual(before[0]['hero_info_list'][2]['unlocked_skin'][0]['skin_id'],103701)
                plan._settings_store.close()
                cold=fixture._plan(path,extra)
                try:
                    after=cold._role_projection(cold._now(),cold._settings_store.snapshot(),dict(cold._base_balances),dict(cold._base_sources))
                    self.assertEqual(before,after)
                finally: cold._settings_store.close()
            finally: plan._settings_store.close()
    def test_existing_and_temporary_portrait_and_invalid_provider_atomicity(self):
        hero=_locked_hero_row(1066);tx=use.make_transaction(17012,request(),NOW)
        for previous, expected_time, expected_count in [
                ({'id':2110661,'lasted_time':0,'obtain_time':NOW-5},NOW-5,1),
                ({'id':2110661,'lasted_time':NOW+30,'obtain_time':NOW-5},NOW,2)]:
            values={17009:{'material_list':[{'id':30204,'num':1}]},
                    32009:{'icon_list':[{'id':123,'lasted_time':0,'obtain_time':NOW-10},previous], 'extra':{'x':1}}}
            own={'hero_info_list':[deepcopy(hero)]};balances={30204:1};sources={30204:17009}
            projector=use.Projector(values);projector.apply(tx,own,values,balances,sources)
            self.assertEqual(len(projector._notifications),expected_count)
            updated=projector._provider_updates.get(32009,values[32009])
            self.assertEqual(updated['icon_list'][0],values[32009]['icon_list'][0])
            self.assertEqual(updated['icon_list'][1],{'id':2110661,'lasted_time':0,'obtain_time':expected_time})
            self.assertEqual(updated['extra'],{'x':1})
        for provider in (None, {'icon_list':'bad'},
                         {'icon_list':[{'id':2110661,'lasted_time':0,'obtain_time':NOW+1}]},
                         {'icon_list':[{'id':2110661,'lasted_time':0,'obtain_time':NOW},
                                       {'id':2110661,'lasted_time':0,'obtain_time':NOW}]}):
            values={17009:{'material_list':[{'id':30204,'num':1}]},32009:provider}
            own={'hero_info_list':[deepcopy(hero)]};balances={30204:1};sources={30204:17009}
            before=deepcopy((own,values,balances,sources))
            with self.assertRaises(ValueError): use.Projector(values).apply(tx,own,values,balances,sources)
            self.assertEqual((own,values,balances,sources),before)

    def test_hero_or_skin_then_profile_edit_then_ordinary_cold_preserves_provider(self):
        import tempfile
        from tests.network import test_h07_gear_rpc, test_h08_profile
        from v5_server.network.codec import Codec
        from v5_server.business.h06_session import SCHEMA_SHA256
        codec=Codec((ROOT/'v5_server/artifacts/app307-resource321-static/schema.json').read_bytes(),SCHEMA_SHA256)
        fixture=test_h07_gear_rpc.GearAtomicRpcTests();fixture.codec=codec
        fixture.addCleanup=lambda *_args,**_kwargs: None
        for first in ('hero','skin'):
            with self.subTest(first=first), tempfile.TemporaryDirectory() as tmp:
                skin_hero=_locked_hero_row(1037);skin_hero['unlock']=1
                own={'hero_info_list':[_locked_hero_row(1066),skin_hero], 'piece_list':[]}
                profile=test_h08_profile._profile_provider()
                extra={14009:own,32009:profile,17009:{'material_list':[{'id':30204,'num':1},
                                  {'id':30024,'num':1},{'id':22003,'num':1}]}}
                path=Path(tmp)/'settings.json';plan=fixture._plan(path,extra)
                try:
                    conn=fixture._connection(plan)
                    for command,req in ((17012,request() if first=='hero' else request(30024)),
                                        (32012,{'sign':'changed after grant'}),
                                        (17012,{'use_item_list':[{'item_info':{'id':22003,'num':1}}]})):
                        response,_=fixture._send(conn,command,req)
                        self.assertEqual(response['result'],0)
                    overlay={};before=plan._role_projection(plan._now(),plan._settings_store.snapshot(),
                                   dict(plan._base_balances),dict(plan._base_sources),provider_overlays=overlay)
                    self.assertEqual(overlay[32009]['sign'],'changed after grant')
                    expected=2110661 if first=='hero' else 2110372
                    matched=[x for x in overlay[32009]['icon_list'] if x['id']==expected]
                    self.assertEqual(len(matched),1)
                    self.assertEqual(matched[0],{'id':expected,'lasted_time':0,'obtain_time':plan._now()})
                    plan._settings_store.close();cold=fixture._plan(path,extra)
                    try:
                        cold_overlay={};after=cold._role_projection(cold._now(),cold._settings_store.snapshot(),
                                          dict(cold._base_balances),dict(cold._base_sources),provider_overlays=cold_overlay)
                        self.assertEqual((before,overlay),(after,cold_overlay))
                    finally: cold._settings_store.close()
                finally: plan._settings_store.close()

    def test_every_hero_choice_routes_to_its_configured_portrait(self):
        seen=set()
        for box, options in rules.HERO_CHOICE_PACKAGES.items():
            for index,(hero_id,quantity) in enumerate(options,1):
                if hero_id in seen: continue
                seen.add(hero_id)
                row=_locked_hero_row(1066);row['hero_base_info']['id']=hero_id
                own={'hero_info_list':[row]}
                values={17009:{'material_list':[{'id':box,'num':1}]},32009:{'icon_list':[]}}
                balances={box:1};sources={box:17009};projection=use.Projector(values)
                tx=use.make_transaction(17012,request(box,index=index),NOW)
                self.assertEqual(projection.apply(tx,own,values,balances,sources),[{'id':hero_id,'num':quantity}])
                self.assertEqual(projection._provider_updates[32009]['icon_list'],[{
                    'id':rules.DEFAULT_PORTRAITS[hero_id],'lasted_time':0,'obtain_time':NOW}])
                self.assertEqual(own['hero_info_list'][0]['unlock'],1)
        self.assertLessEqual(seen, set(rules.DEFAULT_PORTRAITS))
