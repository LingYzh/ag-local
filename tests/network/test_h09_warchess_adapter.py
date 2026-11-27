"""Real private SQLite index/context tests; no production service or save."""
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch
from v5_server.business import h09_warchess as chess, h09_warchess_adapter as adapter
from v5_server.business.h09_sqlite_store import SQLiteStateStore, import_validated_legacy, canonical
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec,CodecError

ROOT=Path(__file__).resolve().parents[2]
SCHEMA=(ROOT/'docs/refactor/validation/long-term-save-sqlite-schema-v1.sql').read_text('utf-8')
BINDING={'session_config_sha256':'1'*64,'seed_sha256':'2'*64,'content_config_sha256':'3'*64}
SAVE='12345678-1234-4abc-8def-123456789abc'

class WarChessAdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'test.sqlite3'
        self.state={'format_version':7,'binding':dict(BINDING),'revision':0,'skins':{},
            'role_transactions':[],'daily_sign_claims':[],'seven_day_sign_claims':[],'monthly_card_claims':[]}
        import_validated_legacy(self.path,schema_sql=SCHEMA,state=self.state,original_json=canonical(self.state),
            save_id=SAVE,binding=BINDING,domains={})
        self.store=SQLiteStateStore(self.path,binding=BINDING,save_id=SAVE)
        self.addCleanup(lambda:self.store.close())
        runtime=SimpleNamespace(store=self.store,role_state={'gear_projectors':{}})
        self.plan=SimpleNamespace(_sqlite_runtime=runtime)
        self.values={0:{'fresh_policy_version':10},24009:{'user_chapter_list':[]}}
        self.own={'hero_info_list':[]}
    def pending(self):
        p=chess.Projector(self.values)
        tx=chess.make_intent(p,'warchess_enter',{'chapter_id':4040101},1800000000,self.own,self.values,save_id=SAVE)
        return {'role_transactions':SimpleNamespace(pending=[tx])}
    def test_real_bounded_index_and_cold_read(self):
        key=(4040101,10203,20,7,0)
        index=self.store.index_map('warchess-chests:4040101');index[adapter.chest_index_key(key)]=key
        self.store.commit(expected_revision=0,fields={},appended={},domains={},indexes=[index])
        context=adapter.context_for_settings(self.plan,self.pending(),1800000000,self.values)
        self.assertEqual(context,{'format_version':1,'save_id':SAVE,'receipts':[key],'cleared_stages':[]})
        self.assertEqual(self.store.metrics['history_rows_read'],0)
        self.store.close();self.store=SQLiteStateStore(self.path,binding=BINDING,save_id=SAVE)
        self.plan._sqlite_runtime.store=self.store
        self.assertEqual(adapter.context_for_settings(self.plan,self.pending(),1800000000,self.values),context)
    def test_wrong_index_key_and_excess_reject(self):
        index=self.store.index_map('warchess-chests:4040101');index['wrong']=(4040101,10203,20,7,0)
        self.store.commit(expected_revision=0,fields={},appended={},domains={},indexes=[index])
        with self.assertRaisesRegex(ValueError,'index-invalid'):
            adapter.context_for_settings(self.plan,self.pending(),1800000000,self.values)
    def test_more_than_ten_receipts_fail_before_projection(self):
        index=self.store.index_map('warchess-chests:4040101')
        for x in range(11):
            key=(4040101,10203,x,0,0);index[adapter.chest_index_key(key)]=key
        self.store.commit(expected_revision=0,fields={},appended={},domains={},indexes=[index])
        with self.assertRaisesRegex(ValueError,'index-overflow'):
            adapter.context_for_settings(self.plan,self.pending(),1800000000,self.values)
    def test_nonstring_index_key_is_not_silently_ignored(self):
        index=self.store.index_map('warchess-chests:4040101');index[7]=(4040101,10203,20,7,0)
        self.store.commit(expected_revision=0,fields={},appended={},domains={},indexes=[index])
        with self.assertRaisesRegex(ValueError,'index-invalid'):
            adapter.context_for_settings(self.plan,self.pending(),1800000000,self.values)
    def test_story_prerequisite_reads_only_current_provider(self):
        story=SimpleNamespace(_provider={'user_chapter_list':[{'id':5030104,'clear_times':1},
                                                               {'id':5010104,'clear_times':0}]})
        self.plan._sqlite_runtime.role_state['gear_projectors'][24009]=story
        context=adapter.context_for_settings(self.plan,self.pending(),1800000000,self.values)
        self.assertEqual(context['cleared_stages'],[5030104])
        self.assertEqual(self.store.metrics['history_rows_read'],0)
    def test_sql_only_rpc_returns_rejection_without_a_role_write(self):
        class Connection:
            _plan=SimpleNamespace(_sqlite_runtime=None,_role_transactions_enabled=True)
            def _decode_owned_rpc(self,*args,**kwargs):return {'chapter_id':4040101}
            def _encode_owned_rpc_reply(self,*args,**kwargs):return kwargs
        result=adapter.handle_rpc(Connection(),SimpleNamespace(command=49002))
        self.assertEqual(result['response_values'],{'result':2})
        self.assertIsNone(result['setting'])
    def test_corrupt_context_and_stale_state_are_not_user_rejections(self):
        self.assertTrue(adapter._rejected('warchess-path-invalid'))
        self.assertTrue(adapter._rejected('warchess-global-unsupported-5'))
        self.assertFalse(adapter._rejected('warchess-context-index-invalid'))
        self.assertFalse(adapter._rejected('warchess-stale-run'))
        self.assertFalse(adapter._rejected('warchess-private-response'))
    def test_ordinary_enter_real_codec_preflight_before_candidate_publication(self):
        codec=Codec((ROOT/'v5_server/artifacts/app307-resource321-static/schema.json').read_bytes(),SCHEMA_SHA256)
        values=self.values;own=self.own;store=self.store
        class Tail(list):
            @property
            def pending(self):return list(self)
        class Plan:
            _role_transactions_enabled=True
            _sqlite_runtime=SimpleNamespace(store=store,role_state={'gear_projectors':{}},task_checkpoint=None)
            _settings_store=SimpleNamespace(snapshot=lambda:{'revision':0,'role_transactions':Tail()})
            _codec=codec
            def _now(self):return 1800000000
            def _daily_sign_snapshot(self,*args,**kwargs):return 0,0,{},{}
            def _role_projection(self,now,settings,initial,sources,**kwargs):
                if settings['role_transactions'].pending:
                    tx=settings['role_transactions'].pending[-1]
                    ctx=adapter.context_for_settings(self,settings,now,values)
                    project=chess.Projector(values)
                    _,dto=project.preview(tx,own,{**values,-49:ctx},receipts=ctx['receipts'],save_id=ctx['save_id'])
                    kwargs['private_projectors'][chess.REPLAY_KEY]=dto
                return deepcopy(own),{},{},[]
        class Connection:
            _plan=Plan()
            saved=[]
            def _decode_owned_rpc(self,frame,message,code,fields,**kwargs):return codec.decode(message,frame.body)
            def _encode_owned_rpc_reply(self,frame,command,message,status,*,setting,notifications,response_values):
                for _,note_message,note in notifications:codec.encode(note_message,note)
                raw=codec.encode(message,response_values)
                if setting is not None:self.saved.append(setting)
                return raw
        from copy import deepcopy
        frame=SimpleNamespace(command=49002,body=codec.encode('p49_pb.cs_49002',{'chapter_id':4040101}))
        connection=Connection()
        with patch('v5_server.business.h07_gear_rpc._seed_values',return_value=values), \
             patch('v5_server.business.h07_task_rewards.task_progress_notifications',return_value=None):
            raw=adapter.handle_rpc(connection,frame)
            self.assertEqual(codec.decode('p49_pb.sc_49003',raw)['result'],0)
            self.assertEqual(len(connection.saved),1)
            connection.saved.clear()
            encode=codec.encode
            def broken(message,payload):
                if message=='p49_pb.sc_49003':raise CodecError('synthetic-encode-failure')
                return encode(message,payload)
            with patch.object(codec,'encode',side_effect=broken),self.assertRaises(CodecError):
                adapter.handle_rpc(connection,frame)
            self.assertEqual(connection.saved,[])
            self.assertEqual(store.snapshot()['revision'],0)
