from copy import deepcopy
from pathlib import Path
import unittest

from v5_server.business import h09_resident_music as music


class MusicTests(unittest.TestCase):
    def fixture(self,fresh=True):
        own={'hero_info_list':[],'piece_list':[]}
        values={61047:music.fresh_provider(),15009:{'currency_list':[]},17009:{'material_list':[]},
                32009:{'icon_list':[],'all_sticker_list':[],'tag_info_list':[]}}
        if fresh:values[0]={'fresh_policy_version':10}
        return own,values,{},{}

    def record(self,mid,score,state=1):
        return music.make_transaction(61048,{'id':mid,'score':score,'state':state,'other_data':[]},1790000000)

    def claim(self,ids):return music.make_transaction(61050,{'id_list':ids},1790000001)

    def test_best_score_state_pair_and_completion_are_idempotent(self):
        own,values,balances,sources=self.fixture();p=music.Projector(values)
        p.apply(self.record(1,100,3),own,values,balances,sources)
        p.apply(self.record(1,90,1),own,values,balances,sources)
        self.assertEqual(p._provider['challenge_info'][0],{'id':1,'score':100,'sign':3})
        self.assertFalse(p._changed);self.assertEqual(p._completed,{91491})
        p.apply(self.record(1,100,1),own,values,balances,sources)
        self.assertEqual(p._provider['challenge_info'][0],{'id':1,'score':100,'sign':1})
        self.assertTrue(p._changed)
        p.apply(self.record(1,100,1),own,values,balances,sources)
        self.assertFalse(p._changed)

    def test_reward_routes_fragments_and_repeat_is_rejected(self):
        own,values,balances,sources=self.fixture();p=music.Projector(values)
        p.apply(self.record(1,39200),own,values,balances,sources)
        reward=p.apply(self.claim([1]),own,values,balances,sources)
        self.assertEqual(reward,[{'id':1,'num':50},{'id':2,'num':2000},{'id':11033,'num':5}])
        self.assertEqual(own['piece_list'],[{'id':1033,'num':5}])
        self.assertEqual(balances,{1:50,2:2000});self.assertEqual(sources,{1:15009,2:15009})
        before=deepcopy((p.__dict__,own,balances,sources))
        with self.assertRaisesRegex(ValueError,'already-claimed'):p.apply(self.claim([1]),own,values,balances,sources)
        self.assertEqual((p.__dict__,own,balances,sources),before)

    def test_batch_last_invalid_and_overflow_do_not_mutate(self):
        own,values,balances,sources=self.fixture();p=music.Projector(values)
        p.apply(self.record(1,39200),own,values,balances,sources)
        before=deepcopy((p.__dict__,own,balances,sources))
        with self.assertRaisesRegex(ValueError,'score-not-ready'):p.apply(self.claim([1,2]),own,values,balances,sources)
        self.assertEqual((p.__dict__,own,balances,sources),before)
        balances[1]=0xFFFFFFFF;sources[1]=15009
        before=deepcopy((p.__dict__,own,balances,sources))
        with self.assertRaises(ValueError):p.apply(self.claim([1]),own,values,balances,sources)
        self.assertEqual((p.__dict__,own,balances,sources),before)

    def test_legacy_score_does_not_prove_unclaimed_reward(self):
        own,values,balances,sources=self.fixture(False)
        values[61047]['challenge_info'][0].update(score=39200,sign=1)
        p=music.Projector(values)
        with self.assertRaisesRegex(ValueError,'legacy-claim-eligibility-unknown'):p.apply(self.claim([1]),own,values,balances,sources)
        p.apply(self.record(1,39200),own,values,balances,sources)
        with self.assertRaisesRegex(ValueError,'legacy-claim-eligibility-unknown'):p.apply(self.claim([1]),own,values,balances,sources)
        self.assertEqual(p._provider['challenge_info'][0]['score'],39200)
        self.assertEqual(balances,{})

    def test_all_direct_rewards_have_closed_supported_routes(self):
        own,values,balances,sources=self.fixture();p=music.Projector(values)
        mids=[mid for mid,cfg in music.rules.SONGS.items() if cfg['rewards'] and cfg['target']>0]
        self.assertEqual(len(mids),32)
        for mid in mids:p.apply(self.record(mid,music.rules.SONGS[mid]['total_score']),own,values,balances,sources)
        p.apply(self.claim(mids),own,values,balances,sources)
        self.assertEqual(p._claimed,set(mids))
        self.assertIn(3021,p._provider_updates[32009]['all_sticker_list'])
        self.assertNotIn(54116,balances)
        unknown=[mid for mid,cfg in music.rules.SONGS.items() if cfg['rewards'] and cfg['target']==0]
        self.assertEqual(len(unknown),16)
        for mid in unknown:
            p.apply(self.record(mid,music.rules.SONGS[mid]['total_score']),own,values,balances,sources)
            with self.assertRaisesRegex(ValueError,'score-not-ready'):p.apply(self.claim([mid]),own,values,balances,sources)

    def test_task_hooks_only_configured_song_activity_and_no_retry_count(self):
        own,values,*_=self.fixture();p=music.Projector(values)
        mid=next(mid for mid,cfg in music.rules.SONGS.items() if cfg['activity_id']==3814901)
        tx=self.record(mid,0)
        self.assertEqual(music.task_progress_for_projector(tx,p),{40601001:1})
        self.assertEqual(music.task_progress_for_projector(self.claim([1]),p),{})

    def test_invalid_requests_and_typed_intent_are_closed(self):
        for request in ({'id':True,'score':0,'other_data':[],'state':1},
                        {'id':[],'score':0,'other_data':[],'state':1},
                        {'id':1,'score':0,'other_data':[],'state':0}):
            self.assertIsNone(music.make_transaction(61048,request,1790000000))
        for ids in ([],[1,1],[999999],[True]):self.assertIsNone(music.make_transaction(61050,{'id_list':ids},1790000000))
        tx=self.record(1,0);tx['target_id']=True
        with self.assertRaises(ValueError):music.validate_intent(tx)

    def test_exact_fixed_codec_needs_no_schema_extension(self):
        from v5_server.network.codec import Codec
        from v5_server.business.h06_session import SCHEMA_SHA256
        schema=Path(__file__).resolve().parents[2]/'v5_server/artifacts/app307-resource321-static/schema.json'
        codec=Codec(schema.read_bytes(),SCHEMA_SHA256)
        for name,value in (('p61_pb.sc_61047',music.fresh_provider()),
                           ('p61_pb.cs_61048',self.record(1,39200)['request']),
                           ('p61_pb.cs_61050',{'id_list':[1,2]}),
                           ('p61_pb.sc_61051',{'result':0,'reward_list':[{'id':1,'num':50}]})):
            decoded=codec.decode(name,codec.encode(name,value))
            if name=='p61_pb.cs_61048':decoded.setdefault('other_data',[])
            self.assertEqual(decoded,value)

    def test_local_availability_opens_only_native_music_trees(self):
        source={'activity_list':[{'activity_id':3800408,'state':0,'start_time':123,'stop_time':456,
                                 'theme':38,'template':4,'sub_activity_id_list':[]}]}
        before=deepcopy(source);overlay=music.activity_overlay(source)
        self.assertEqual(source,before)
        by_id={row['activity_id']:row for row in overlay['activity_list']}
        self.assertEqual(by_id[3800408],source['activity_list'][0])
        self.assertNotIn(3810001,by_id);self.assertNotIn(4210001,by_id)
        for ident in (3814801,4214801,3800402,4200405,3814901,4214905):
            self.assertEqual(by_id[ident]['stop_time'],0);self.assertEqual(by_id[ident]['state'],1)
        self.assertEqual(music.activity_overlay(overlay),overlay)


if __name__=='__main__':unittest.main()
