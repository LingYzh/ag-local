from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from v5_server.business import h09_hero_appearance as appearance


class AppearanceTests(unittest.TestCase):
    def fixture(self):
        own={'hero_info_list':[{'unlock':1,'hero_base_info':{'id':1049,'star':300,'using_skin':1049},'unlocked_skin':[]}],
             'piece_list':[]}
        values={32009:{'icon_list':[],'poster_background_list':[]}}
        return own,values,{1:7},{1:15009}

    def test_unlock_linked_portrait_scene_and_repeat_without_wallet_change(self):
        own,values,balances,sources=self.fixture();before_balances=dict(balances)
        tx=appearance.make_transaction(14110,{'skin_id':104902},1790000000)
        projector=appearance.Projector(values)
        self.assertEqual(projector.apply(tx,own,values,balances,sources),[])
        self.assertEqual(own['hero_info_list'][0]['unlocked_skin'],[{'skin_id':104902,'time':0}])
        self.assertEqual(own['hero_info_list'][0]['hero_base_info']['using_skin'],1049)
        profile=projector._provider_updates[32009]
        self.assertEqual(profile['icon_list'],[{'id':2110493,'lasted_time':0,'obtain_time':1790000000}])
        self.assertEqual(profile['poster_background_list'],[{'id':6012,'lasted_time':0,'obtain_time':1790000000}])
        values[32009]=profile;old=deepcopy(own)
        projector.apply(dict(tx,timestamp=1790000100),own,values,balances,sources)
        self.assertEqual(projector._provider_updates,{})
        self.assertEqual(own,old);self.assertEqual(balances,before_balances)

    def test_temporary_rights_become_permanent_and_existing_permanent_times_are_preserved(self):
        own,values,balances,sources=self.fixture()
        own['hero_info_list'][0]['unlocked_skin']=[{'skin_id':104902,'time':1790500000}]
        values[32009]={'icon_list':[{'id':2110493,'lasted_time':0,'obtain_time':1}],
            'poster_background_list':[{'id':6012,'lasted_time':1790500000,'obtain_time':2}]}
        projector=appearance.Projector(values)
        projector.apply(appearance.make_transaction(14110,{'skin_id':104902},1790000000),own,values,balances,sources)
        self.assertEqual(own['hero_info_list'][0]['unlocked_skin'][0]['time'],0)
        self.assertEqual(projector._provider_updates[32009]['icon_list'][0]['obtain_time'],1)
        self.assertEqual(projector._provider_updates[32009]['poster_background_list'][0]['lasted_time'],0)

    def test_absent_repeated_skin_field_is_empty_and_checkpoint_provider_exists(self):
        own,values,balances,sources=self.fixture()
        del own['hero_info_list'][0]['unlocked_skin']
        projector=appearance.Projector(values)
        self.assertIsNone(projector._provider)
        projector.apply(appearance.make_transaction(14110,{'skin_id':104902},1790000000),own,values,balances,sources)
        self.assertEqual(own['hero_info_list'][0]['unlocked_skin'],[{'skin_id':104902,'time':0}])

    def test_locked_missing_and_nonplayer_skin_are_not_admitted(self):
        for unlock,star in ((0,300),(1,0),(True,300)):
            own,values,balances,sources=self.fixture()
            own['hero_info_list'][0]['unlock']=unlock;own['hero_info_list'][0]['hero_base_info']['star']=star
            original=deepcopy(own)
            with self.assertRaisesRegex(ValueError,'hero-not-owned'):
                appearance.Projector(values).apply(appearance.make_transaction(14110,{'skin_id':104902},1790000000),own,values,balances,sources)
            self.assertEqual(own,original)
        self.assertIsNone(appearance.make_transaction(14110,{'skin_id':6073},1790000000))
        self.assertIsNone(appearance.make_transaction(14110,{'skin_id':999999},1790000000))

    def test_invalid_secondary_provider_is_atomic(self):
        own,values,balances,sources=self.fixture();original=deepcopy(own)
        values[32009]['icon_list']=[{'id':2110493,'lasted_time':0,'obtain_time':1}]*2
        with self.assertRaises(ValueError):
            appearance.Projector(values).apply(appearance.make_transaction(14110,{'skin_id':104902},1790000000),own,values,balances,sources)
        self.assertEqual(own,original);self.assertEqual(balances,{1:7})

    def test_fixed_schema_requests_and_heart_value_encode_without_extension(self):
        from v5_server.network.codec import Codec
        from v5_server.business.h06_session import SCHEMA_SHA256
        schema=Path(__file__).resolve().parents[2]/'v5_server/artifacts/app307-resource321-static/schema.json'
        codec=Codec(schema.read_bytes(),SCHEMA_SHA256)
        for message,value in (('p14_pb.cs_14110',{'skin_id':104902}),('p14_pb.sc_14111',{'result':0}),
                              ('p14_pb.cs_14122',{'hero_id':1049}),('p14_pb.sc_14123',{'result':0,'value':100})):
            self.assertEqual(codec.decode(message,codec.encode(message,value)),value)

    def test_delivery_failures_are_not_converted_into_a_retryable_business_response(self):
        from v5_server.business.h07_initialization import InitializationError
        from v5_server.network.codec import CodecError
        own,values,_balances,_sources=self.fixture()
        plan=SimpleNamespace(_role_transactions_enabled=True,
            _settings_store=SimpleNamespace(snapshot=lambda:{}),_now=lambda:1790000000,
            _daily_sign_snapshot=lambda *_args,**_kwargs:(None,None,{},{}),
            _role_projection=lambda *_args,**_kwargs:(own,{}, {},[]))
        for error in (InitializationError('sqlite-save-transaction-outcome-unknown'),CodecError('encoding failed')):
            def reply(*args,**kwargs):raise error
            connection=SimpleNamespace(_plan=plan,_encode_owned_rpc_reply=reply)
            with patch('v5_server.business.h07_gear_rpc._decode_request',return_value={'hero_id':1049}), \
                 self.subTest(error=type(error).__name__),self.assertRaises(type(error)):
                appearance.handle_rpc(connection,SimpleNamespace(command=14122))


if __name__=='__main__':unittest.main()
