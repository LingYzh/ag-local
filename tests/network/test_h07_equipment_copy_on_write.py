"""Isolation and equivalence contract for private equipment replay candidates."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT),str(ROOT/'tests/network')]
from test_h07_equipment import _fixture
from v5_server.business import h07_equipment as gear, h07_equipment_plans as plans

class EquipmentCowTests(unittest.TestCase):
    def test_cross_hero_shared_wear_matches_detached_and_owns_all_changed_slots(self):
        values,own=_fixture()
        projector=gear.Projector(values,shared=True)
        before=deepcopy((values,own,projector._provider))
        tx=gear.make_transaction(13012,{'equip_id':11,'hero_id':111,'pos':1},100)
        public=projector.preview(tx,own,values)
        shared=projector.preview(tx,own,values,shared=True)
        self.assertEqual((public[0]._provider,public[1:]),(shared[0]._provider,shared[1:]))
        self.assertEqual((values,own,projector._provider),before)
        for candidate,source in zip(shared[1]['hero_info_list'],own['hero_info_list']):
            self.assertIsNot(candidate,source)
            self.assertIsNot(candidate['equip'],source['equip'])
            self.assertIsNot(candidate['equip'][0],source['equip'][0])
        shared[1]['hero_info_list'][0]['equip'][0]['equip_id']=777
        shared[0]._provider['equip_list'][0]['hero_id']=777
        self.assertEqual((values,own,projector._provider),before)

    def test_plan_late_failure_keeps_borrowed_provider_own_and_projector_unchanged(self):
        values,own=_fixture()
        projector=plans.Projector(values)
        before=deepcopy((values,own,projector.__dict__))
        # First slot performs a cross-hero swap; the second fails afterward.
        tx=plans.make_transaction(13026,{'hero_id':111,'use_equip_list':[
            {'pos':1,'equip_id':11},{'pos':2,'equip_id':999999}]},100)
        for shared in (False,True):
            with self.assertRaises(ValueError):
                projector.preview(tx,own,values,shared=shared)
            self.assertEqual((values,own,projector.__dict__),before)

    def test_plan_crud_equivalence_and_public_outputs_remain_fully_detached(self):
        values,own=_fixture()
        own['proposal_list']=[{'id':1,'name':'old','equip':[{'pos':1,'equip_id':10}]}]
        for command,request in ((13036,{'hero_id':111,'proposal_name':'saved'}),
                (13038,{'hero_id':0,'proposal_id':1,'proposal_name':'renamed'}),
                (13040,{'proposal_id':1}),(13026,{'hero_id':111,'use_equip_list':[{'pos':1,'equip_id':11}]})):
            with self.subTest(command=command):
                projector=plans.Projector(values)
                before=deepcopy((values,own,projector.__dict__))
                tx=plans.make_transaction(command,request,100)
                public=projector.preview(tx,own,values)
                shared=projector.preview(tx,own,values,shared=True)
                self.assertEqual((public[0]._provider,public[0]._response,public[1:]),
                    (shared[0]._provider,shared[0]._response,shared[1:]))
                self.assertEqual((values,own,projector.__dict__),before)
                public[0]._provider['equip_list'][0]['enchant_slot_list'].append({'test':1})
                public[1]['hero_info_list'][0]['hero_base_info']['id']=999
                if public[1]['proposal_list']:
                    public[1]['proposal_list'][0]['equip'][0]['equip_id']=999
                self.assertEqual((values,own,projector.__dict__),before)

if __name__=='__main__':
    unittest.main()
