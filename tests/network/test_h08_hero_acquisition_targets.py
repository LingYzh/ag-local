from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests/network')]
from tests.network import test_h07_gear_rpc, test_h07_equipment
from v5_server.business import h07_settings_store, h08_hero_choice, h08_item_use
from v5_server.business.h08_item_grants import _locked_hero_row
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business import h07_servants_rules
from v5_server.network.codec import Codec


def selection():
    return {'use_item_list':[{'item_info':{'id':30204,'num':1},'use_list':[1]}]}

class AcquiredHeroTargetsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec=Codec((ROOT/'v5_server/artifacts/app307-resource321-static/schema.json').read_bytes(),SCHEMA_SHA256)

    def test_capabilities_are_from_valid_acquisition_only_and_rule_filtered(self):
        tx=h08_item_use.make_transaction(17012,selection(),1792896000)
        targets=h08_hero_choice.earned_hero_targets(tx)
        expected={'hero_break','hero_one_key','hero_exp','hero_star','hero_skill','hero_attribute',
                  'weapon_break','weapon_exp','weapon_one_key','equip_wear','equip_unload_all',
                  'servant_wear','trust_gift','trust_upgrade','dorm_hero_lock'}
        self.assertTrue(expected.issubset(targets))
        self.assertTrue(all(ids=={1066} for ids in targets.values()))
        for key in ('favor_gift','hero_story_reward','super_story_read','picture_view','archive_wallpaper_hero','servant_lock'):
            self.assertNotIn(key,targets)
        bad=deepcopy(tx);bad['request']['use_item_list'][0]['selection_index']=99
        for invalid in (bad,{'kind':'asset_item_use'},{}):
            with self.assertRaises(ValueError):h08_hero_choice.earned_hero_targets(invalid)
        store_targets={'hero_item_use':{1},'hero_exp':set()}
        h07_settings_store._extend_granted_role_targets(store_targets,tx)
        self.assertEqual(store_targets['hero_exp'],{1066})
        self.assertNotIn(1093,store_targets['hero_exp'])

    def test_real_store_prior_acquire_growth_equipment_and_servant_cold_replay(self):
        fixture=test_h07_gear_rpc.GearAtomicRpcTests();fixture.codec=self.codec
        fixture.addCleanup=lambda *_args,**_kwargs: None
        servant_id=next(k for k,v in h07_servants_rules.SERVANT_CONFIG.items()
                        if v[1]!=h07_servants_rules.SLEEP_SERVANT_TYPE and v[2]==h07_servants_rules.HERO_RACE[1066])
        hero=_locked_hero_row(1066);other=_locked_hero_row(1093)
        own={'hero_info_list':[hero,other],'piece_list':[],'archives':[]}
        gear={'equip_id':12,'prefab_id':test_h07_equipment._WEAR_A,'exp':0,'hero_id':0,
              'is_lock':False,'now_break_level':0,'enchant_slot_list':[]}
        extra={14009:own,13009:{'equip_list':[gear],'is_init':0},
               46011:{'servant_list':[{'uid':301,'id':servant_id,'stage':1,'is_locked':0}]},
               32009:{'icon_list':[]},17009:{'material_list':[{'id':30204,'num':1},
               {'id':40102,'num':20},{'id':40203,'num':20}]}}
        original=h07_settings_store.SettingsStore
        def store_factory(*args,**kwargs):
            kwargs['allowed_role_item_ids']=set(kwargs['allowed_role_item_ids'])|{40102,40203}
            return original(*args,**kwargs)
        with tempfile.TemporaryDirectory() as tmp, patch.object(h07_settings_store,'SettingsStore',side_effect=store_factory):
            path=Path(tmp)/'settings.json';plan=fixture._plan(path,extra)
            try:
                conn=fixture._connection(plan)
                operations=[(14014,{'id':1066,'item_list':[{'id':40102,'num':1}]}),
                            (13012,{'equip_id':12,'hero_id':1066,'pos':1}),
                            (46020,{'hero_id':1066,'servant_id':301})]
                before=plan._settings_store.snapshot()
                for command,req in operations:
                    result,_=fixture._send(conn,command,req)
                    self.assertEqual(result['result'],2,(command,result))
                    self.assertEqual(plan._settings_store.snapshot(),before)
                result,_=fixture._send(conn,17012,selection());self.assertEqual(result['result'],0)
                after_acquire=plan._settings_store.snapshot()
                for command,req in ((14014,{'id':1093,'item_list':[{'id':40102,'num':1}]}),
                                    (13012,{'equip_id':12,'hero_id':1093,'pos':1}),
                                    (46020,{'hero_id':1093,'servant_id':301})):
                    result,_=fixture._send(conn,command,req)
                    self.assertEqual(result['result'],2,(command,result))
                    self.assertEqual(plan._settings_store.snapshot(),after_acquire)
                result,_=fixture._send(conn,14014,{'id':1066,'item_list':[{'id':40102,'num':21}]})
                self.assertEqual(result['result'],2)
                self.assertEqual(plan._settings_store.snapshot(),after_acquire)
                valid=((14014,{'id':1066,'item_list':[{'id':40102,'num':1}]}),
                       (46016,{'hero_id':1066,'material_list':[{'id':40203,'num':1}],'servant_list':[]}),
                       (13012,{'equip_id':12,'hero_id':1066,'pos':1}),
                       (46020,{'hero_id':1066,'servant_id':301}))
                from v5_server.business import h07_character_growth as growth
                from v5_server.business.h07_gear_rpc import ReplayCheckpoint
                probe=growth._request_transaction(14014,valid[0][1],"hero_exp",plan._now())
                with self.assertRaises(h07_settings_store.SettingsStoreError):
                    h07_settings_store._validate_role_transactions(
                        [probe, after_acquire['role_transactions'][0]],
                        allowed_role_targets=plan._settings_store._allowed_role_targets,
                        allowed_role_item_ids=plan._settings_store._allowed_role_item_ids)
                plan._role_replay_checkpoint=ReplayCheckpoint()
                def project_acquired():
                    return plan._role_projection(plan._now(),after_acquire,dict(plan._base_balances),dict(plan._base_sources))
                from v5_server.business import h07_task_rewards as task_rules
                with patch.object(task_rules, '_TASK_OBSERVATION_MIN_LEDGER', 1):
                    acquired_first=project_acquired();acquired_second=project_acquired()
                    self.assertEqual(acquired_first,acquired_second)
                    checkpoint=plan._role_replay_checkpoint
                    frozen=checkpoint._entry[3]['task_projector']
                    self.assertEqual(frozen._growth_own['hero_info_list'][0]['unlock'],1)
                    observation_cache=checkpoint._task_observation_cache
                    self.assertGreater(len(observation_cache._entries),0)
                    # Exercise the trace hit independent of a whole-role prefix hit.
                    checkpoint._entries=[];checkpoint._entry=None
                    lookup=observation_cache.get;hits=[]
                    def capture_lookup(key):
                        value=lookup(key);hits.append(value);return value
                    with patch.object(observation_cache,'get',side_effect=capture_lookup):
                        self.assertEqual(project_acquired(),acquired_first)
                    self.assertTrue(any(hit is not None for hit in hits))
                    self.assertEqual(observation_cache._mismatches,0)
                    frozen=checkpoint._entry[3]['task_projector']
                    self.assertEqual(frozen._growth_own['hero_info_list'][0]['unlock'],1)
                for command,req in valid:
                    result,_=fixture._send(conn,command,req)
                    self.assertEqual(result['result'],0,(command,result))
                state=plan._settings_store.snapshot()
                self.assertEqual(state['format_version'],7)
                self.assertEqual([t['kind'] for t in state['role_transactions']],
                                 ['hero_item_use','hero_exp','weapon_exp','equip_wear','servant_wear'])
                before_projection=plan._role_projection(plan._now(),state,dict(plan._base_balances),dict(plan._base_sources))
                row=before_projection[0]['hero_info_list'][0]
                self.assertEqual(row['unlock'],1);self.assertEqual(row['equip'][0]['equip_id'],12)
                self.assertEqual(row['hero_base_info']['weapon']['servant_uid'],301)
                self.assertFalse(any(x.get('archive_id')==1066 for x in before_projection[0].get('archives',[])))
                plan._settings_store.close();cold=fixture._plan(path,extra)
                try:
                    after=cold._role_projection(cold._now(),cold._settings_store.snapshot(),dict(cold._base_balances),dict(cold._base_sources))
                    self.assertEqual(before_projection,after)
                finally:cold._settings_store.close()
            finally:plan._settings_store.close()

    def test_task_shadow_changes_only_existing_hero_unlock(self):
        from v5_server.business.h07_task_rewards import TaskProjector, _task_public_snapshot
        seed={'hero_info_list':[_locked_hero_row(1066)], 'archives':[]}
        values={14009:deepcopy(seed), 28001:{'assignment_list':[]}}
        projector=TaskProjector(values);before=deepcopy(_task_public_snapshot(projector))
        tx=h08_item_use.make_transaction(17012,selection(),1792896000)
        self.assertEqual(projector.observe_transaction(tx),[])
        self.assertEqual(_task_public_snapshot(projector),before)
        expected=deepcopy(seed);expected['hero_info_list'][0]['unlock']=1
        self.assertEqual(projector._growth_own,expected)
        self.assertEqual(values[14009],seed)
