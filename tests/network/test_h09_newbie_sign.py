"""Synthetic SQLite signup: real days only, shared hero acquisition and receipt."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from v5_server.business import h07_account_snapshot as account
from v5_server.network.framing import ClientFrame, FramingError
from v5_server.network.codec import CodecError
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h09_sqlite_store import StoreError

class NewbieSignSqlTests(TestCase):
    def test_paid_unknown_expired_and_future_rights_are_rejected(self):
        from v5_server.business import h09_newbie_sign as newbie
        now = 1800000000
        own = {'hero_info_list':[], 'piece_list':[]}
        tx = lambda branch: {'kind':'newbie_paid_claim','target_id':branch,'items':[],
                             'timestamp':now,'request':{'type':branch,'reward_type':0}}
        recharge = {'first_recharge_reward':{'first_gear_recharge_reward':0},
                    'first_monthly_card_reward':{'flag':True,'role_reward_flag':False},
                    'first_battlepass_reward':{'first_battlepass_reward':1}}
        values = {59001:{'is_completed':0,'newbie_recharge_reward':recharge},
                  34023:{'monthly_card_num':1,'monthly_card_timestamp':now-1},
                  34031:{'pay_level':201,'is_start':1,'start_timestamp':now+1,'end_timestamp':now+100}}
        for branch in (1,2,3):
            with self.assertRaisesRegex(ValueError,'paid-not-eligible'):
                newbie.Projector(values).preview(tx(branch),own,values)

    def test_paid_branches_require_captured_qualification_and_never_regrant(self):
        source = Path('qa/resume-20261110/policy10_sql_qa.py').read_text(encoding='utf-8').split('cases = []')[0]
        source = source.replace('OUT.mkdir()', 'pass').replace(
            'h09_state_parts.StateParts._check_aliases = debug_check','pass').replace('auth.NOW = NOW','pass')
        ns = {'__name__':'paid_fixture'}; exec(compile(source,'paid_fixture','exec'),ns)
        temp = TemporaryDirectory(); self.addCleanup(temp.cleanup); ns['OUT'] = Path(temp.name)
        old = ns['auth'].NOW; self.addCleanup(setattr,ns['auth'],'NOW',old); ns['auth'].NOW = ns['NOW']
        from v5_server.network.codec import Codec
        from v5_server.business.h06_session import SCHEMA_SHA256
        schema = Path('v5_server/artifacts/app307-resource321-static/schema.json').read_bytes()
        codec = Codec(schema, SCHEMA_SHA256)
        original = account._build_fresh_save
        def fixture(*args, **kwargs):
            built = original(*args, **kwargs)
            values = {r['command']:r['values'] for r in built['seed']['records']}
            recharge = account._fresh_minimum(codec, 'p59_pb.newbie_recharge_reward_net_rec')
            recharge['first_recharge_reward']['first_gear_recharge_reward'] = 1
            recharge['first_monthly_card_reward']['flag'] = True
            recharge['first_battlepass_reward']['first_battlepass_reward'] = 1
            values[59001]['newbie_recharge_reward'] = recharge
            values[34023].update(monthly_card_num=1, monthly_card_timestamp=ns['NOW']+86400)
            values[34031].update(pay_level=201, is_start=1, start_timestamp=ns['NOW']-10, end_timestamp=ns['NOW']+86400)
            seed = account.fresh_digest(built['seed'])
            built['navigation']['seed_sha256'] = seed; built['navigation']['backhome_details']['seed_sha256'] = seed
            built['progression']['seed_sha256'] = seed
            return built
        fresh_patch=patch.object(account,'_build_fresh_save',side_effect=fixture)
        fresh_patch.start(); self.addCleanup(fresh_patch.stop)
        path,_,inputs,config=ns['prepare'](True)
        plan,session=ns['auth'].make_plan(inputs,config,path/'save.sqlite3')
        try:
            game,_=ns['auth'].authenticate(plan,session)
            init=game.handle(ClientFrame(10200,0,0,b'',8)); game.responses_sent(init)
            index=1; ack=init[-1].server_index
            first_body=plan._codec.encode('p59_pb.cs_59006',{'type':1,'reward_type':0})
            before=plan._settings_store.backend.revision
            encode,frame_encode=plan._codec.encode,account.encode_server_frame
            def fail_body(name,value):
                if name=='p59_pb.sc_59007': raise CodecError('injected')
                return encode(name,value)
            def fail_frame(frame):
                if frame.command==59007: raise FramingError('injected')
                return frame_encode(frame)
            for failure in (patch.object(plan._codec,'encode',side_effect=fail_body),
                            patch.object(account,'encode_server_frame',side_effect=fail_frame),
                            patch.object(plan._settings_store.backend,'commit',side_effect=StoreError('injected'))):
                with failure, self.assertRaises((InitializationError,CodecError,FramingError)):
                    game.handle(ClientFrame(59006,index,ack,first_body,8))
                self.assertEqual(plan._settings_store.backend.revision,before)
                game.close(); game,_=ns['auth'].authenticate(plan,session)
                init=game.handle(ClientFrame(10200,0,0,b'',8)); game.responses_sent(init); ack=init[-1].server_index
            for branch, expected in ((1,[{'id':30202,'num':1}]),(2,[{'id':30204,'num':1}]),
                                     (3,[{'id':107301,'num':1},{'id':6033,'num':1}])):
                body=plan._codec.encode('p59_pb.cs_59006',{'type':branch,'reward_type':0})
                reply=game.handle(ClientFrame(59006,index,ack,body,8)); game.responses_sent(reply); index+=1; ack=reply[-1].server_index
                self.assertEqual(plan._codec.decode('p59_pb.sc_59007',reply[-1].body),{'result':0,'reward_list':expected})
                before=plan._settings_store.backend.revision
                repeated=game.handle(ClientFrame(59006,index,ack,body,8)); game.responses_sent(repeated); index+=1; ack=repeated[-1].server_index
                self.assertEqual(plan._codec.decode('p59_pb.sc_59007',repeated[-1].body)['result'],2)
                self.assertEqual(plan._settings_store.backend.revision,before)
            invalid=plan._codec.encode('p59_pb.cs_59006',{'type':1,'reward_type':1})
            reply=game.handle(ClientFrame(59006,index,ack,invalid,8))
            self.assertEqual(plan._codec.decode('p59_pb.sc_59007',reply[-1].body)['result'],2)
            from v5_server.business.h09_confirmed_effects import verify_reconstruction
            self.assertGreater(verify_reconstruction(plan._settings_store.backend)['commits'],0)
            game.close(); plan._settings_store.close()
            plan,session=ns['auth'].make_plan(inputs,config,path/'save.sqlite3')
            game,_=ns['auth'].authenticate(plan,session)
            init=game.handle(ClientFrame(10200,0,0,b'',8)); game.responses_sent(init)
            revision=plan._settings_store.backend.revision; ack=init[-1].server_index
            for index,branch in enumerate((1,2,3),1):
                body=plan._codec.encode('p59_pb.cs_59006',{'type':branch,'reward_type':0})
                reply=game.handle(ClientFrame(59006,index,ack,body,8)); game.responses_sent(reply); ack=reply[-1].server_index
                self.assertEqual(plan._codec.decode('p59_pb.sc_59007',reply[-1].body)['result'],2)
            self.assertEqual(plan._settings_store.backend.revision,revision)
        finally:
            plan._settings_store.close()

    def test_free_passport_track_does_not_count_as_the_first_paid_pass_purchase(self):
        source = Path('qa/resume-20261110/policy10_sql_qa.py').read_text(encoding='utf-8').split('cases = []')[0]
        source = source.replace('OUT.mkdir()', 'pass').replace(
            'h09_state_parts.StateParts._check_aliases = debug_check','pass').replace('auth.NOW = NOW','pass')
        ns = {'__name__':'newbie_free_passport_fixture'}
        exec(compile(source,'newbie_free_passport_fixture','exec'),ns)
        temp = TemporaryDirectory(); self.addCleanup(temp.cleanup); ns['OUT'] = Path(temp.name)
        old = ns['auth'].NOW; self.addCleanup(setattr,ns['auth'],'NOW',old); ns['auth'].NOW = ns['NOW']
        original = account._build_fresh_save
        def fixture(*args, **kwargs):
            built = original(*args, **kwargs)
            values = {row['command']:row['values'] for row in built['seed']['records']}
            recharge = account._fresh_minimum(plan_codec, 'p59_pb.newbie_recharge_reward_net_rec')
            recharge['first_battlepass_reward']['first_battlepass_reward'] = 1
            values[59001]['newbie_recharge_reward'] = recharge
            values[34031].update(pay_level=0, is_start=1,
                                 start_timestamp=ns['NOW'] - 10,
                                 end_timestamp=ns['NOW'] + 86400,
                                 next_refresh_timestamp=ns['NOW'] + 86401)
            seed = account.fresh_digest(built['seed'])
            built['navigation']['seed_sha256'] = seed
            built['navigation']['backhome_details']['seed_sha256'] = seed
            built['progression']['seed_sha256'] = seed
            return built
        from v5_server.network.codec import Codec
        from v5_server.business.h06_session import SCHEMA_SHA256
        schema = Path('v5_server/artifacts/app307-resource321-static/schema.json').read_bytes()
        plan_codec = Codec(schema, SCHEMA_SHA256)
        with patch.object(account, '_build_fresh_save', side_effect=fixture):
            path, _, inputs, config = ns['prepare'](True)
            plan, session = ns['auth'].make_plan(inputs, config, path / 'save.sqlite3')
        try:
            game, _ = ns['auth'].authenticate(plan, session)
            init = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(init)
            status_body = plan._codec.encode('p34_pb.cs_34030', {})
            status = game.handle(ClientFrame(34030, 1, init[-1].server_index, status_body, 8))
            game.responses_sent(status)
            self.assertEqual(plan._codec.decode('p34_pb.sc_34031', status[-1].body)['pay_level'], 201)

            revision = plan._settings_store.backend.revision
            balances = deepcopy(plan._sqlite_runtime.role_state['balances'])
            paid_body = plan._codec.encode('p59_pb.cs_59006', {'type':3,'reward_type':0})
            paid = game.handle(ClientFrame(59006, 2, status[-1].server_index, paid_body, 8))
            game.responses_sent(paid)
            paid_response = plan._codec.decode('p59_pb.sc_59007', paid[-1].body)
            self.assertEqual(paid_response['result'], 2)
            self.assertEqual(paid_response.get('reward_list', []), [])
            self.assertEqual(plan._settings_store.backend.revision, revision)
            self.assertEqual(plan._sqlite_runtime.role_state['balances'], balances)
            role_head = plan._settings_store.backend.heads['role']
            rows = plan._settings_store.backend.read_history(role_head, 0, role_head.count)
            self.assertFalse(any(row['kind'] == 'newbie_paid_claim' and row['target_id'] == 3
                                 for row in rows))
        finally:
            game.close(); plan._settings_store.close()

    def test_first_hero_failure_atomic_retry_day_and_cold(self):
        source = Path('qa/resume-20261110/policy10_sql_qa.py').read_text(encoding='utf-8').split('cases = []')[0]
        source = source.replace('OUT.mkdir()', 'pass').replace(
            'h09_state_parts.StateParts._check_aliases = debug_check','pass').replace('auth.NOW = NOW','pass')
        ns = {'__name__':'newbie_fixture'}; exec(compile(source,'newbie_fixture','exec'),ns)
        temp = TemporaryDirectory(); self.addCleanup(temp.cleanup); ns['OUT'] = Path(temp.name)
        old = ns['auth'].NOW; self.addCleanup(setattr,ns['auth'],'NOW',old); ns['auth'].NOW = ns['NOW']
        path,_,inputs,config = ns['prepare'](True)
        plan,session = ns['auth'].make_plan(inputs,config,path/'save.sqlite3'); clock=[ns['NOW']]; plan._clock=lambda:clock[0]
        try:
            game,_ = ns['auth'].authenticate(plan,session)
            init=game.handle(ClientFrame(10200,0,0,b'',8)); game.responses_sent(init)
            body=plan._codec.encode('p59_pb.cs_59002',{}); before=plan._settings_store.backend.revision
            encode,frame_encode=plan._codec.encode,account.encode_server_frame
            def fail_body(name,value):
                if name=='p59_pb.sc_59003': raise CodecError('injected')
                return encode(name,value)
            def fail_frame(frame):
                if frame.command==59003: raise FramingError('injected')
                return frame_encode(frame)
            for failure in (patch.object(plan._codec,'encode',side_effect=fail_body),
                            patch.object(account,'encode_server_frame',side_effect=fail_frame),
                            patch.object(plan._settings_store.backend,'commit',side_effect=StoreError('injected'))):
                with failure, self.assertRaises((InitializationError,CodecError,FramingError)):
                    game.handle(ClientFrame(59002,1,0,body,8))
                self.assertEqual(plan._settings_store.backend.revision,before)
                game.close(); game,_=ns['auth'].authenticate(plan,session)
                init=game.handle(ClientFrame(10200,0,0,b'',8)); game.responses_sent(init)
            result=game.handle(ClientFrame(59002,1,0,body,8)); game.responses_sent(result)
            self.assertIn(14007,[f.command for f in result])
            self.assertEqual(plan._codec.decode('p59_pb.sc_59003',result[-1].body),
                             {'result':0,'reward_list':[{'id':1037,'num':1}]})
            revision=plan._settings_store.backend.revision
            role_head=plan._settings_store.backend.heads['role'].count
            again=game.handle(ClientFrame(59002,2,result[-1].server_index,body,8)); game.responses_sent(again)
            self.assertEqual(plan._codec.decode('p59_pb.sc_59003',again[-1].body)['result'],2)
            head=plan._settings_store.backend.heads['role']
            extra=list(plan._settings_store.backend.read_history(head,role_head,head.count-role_head))
            self.assertTrue(all(row['kind']=='canteen_recovery' for row in extra))
            revision=plan._settings_store.backend.revision
            game.close(); plan._settings_store.close()
            plan,session=ns['auth'].make_plan(inputs,config,path/'save.sqlite3'); plan._clock=lambda:clock[0]
            game,_=ns['auth'].authenticate(plan,session)
            init=game.handle(ClientFrame(10200,0,0,b'',8)); game.responses_sent(init)
            rejected=game.handle(ClientFrame(59002,1,0,body,8)); game.responses_sent(rejected)
            self.assertEqual(plan._codec.decode('p59_pb.sc_59003',rejected[-1].body)['result'],2)
            self.assertEqual(plan._settings_store.backend.revision,revision)
            clock[0] += 86400
            second=game.handle(ClientFrame(59002,2,rejected[-1].server_index,body,8)); game.responses_sent(second)
            self.assertEqual(plan._codec.decode('p59_pb.sc_59003',second[-1].body)['reward_list'],[{'id':5,'num':10}])
            from v5_server.business import h09_newbie_sign as newbie
            from copy import deepcopy
            # An independently constructed candidate with an already owned 1037
            # must convert the configured hero to the explicit local fragments.
            own = deepcopy(plan._sqlite_runtime.role_state['own'])
            seed = {r['command']:deepcopy(r['values']) for r in plan._seed['records']}
            seed[59001]['newbie_sign'] = {'now_sign_times':0,'last_sign_timestamp':0}
            tx = {'kind':'newbie_sign_claim','target_id':1,'items':[], 'timestamp':clock[0],
                  'request':{'day':newbie.day(clock[0])}}
            duplicate, changed, _, _ = newbie.Projector(seed).preview(tx,own,seed)
            self.assertEqual(duplicate._response['reward_list'],[{'id':11037,'num':18}])
            self.assertEqual(next(r['num'] for r in changed['piece_list'] if r['id']==1037),18)
            ack = second[-1].server_index
            for step in range(3,16):
                clock[0] += 86400
                reply=game.handle(ClientFrame(59002,step,ack,body,8)); game.responses_sent(reply); ack=reply[-1].server_index
                self.assertEqual(plan._codec.decode('p59_pb.sc_59003',reply[-1].body)['result'],0)
            clock[0] += 86400
            done=game.handle(ClientFrame(59002,16,ack,body,8)); game.responses_sent(done)
            self.assertEqual(plan._codec.decode('p59_pb.sc_59003',done[-1].body)['result'],2)
            from v5_server.business.h09_confirmed_effects import verify_reconstruction
            self.assertGreater(verify_reconstruction(plan._settings_store.backend)['commits'],0)
        finally:
            plan._settings_store.close()
