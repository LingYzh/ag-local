from copy import deepcopy
import unittest

from tools.deploy.save_inventory import inventory_rows
from v5_server.business.h07_archive_texts import ARCHIVE_HERO_IDS
from v5_server.business.h08_item_grant_rules import ITEM_RULES


class InventoryRowsTests(unittest.TestCase):
    def test_actual_quantities_instances_and_expiry_are_preserved_without_mutation(self):
        archive,forms=next(iter(ARCHIVE_HERO_IDS.items()));hero=next(iter(forms))
        fragment=next(item for item,rule in ITEM_RULES.items() if rule.get('type')==3 and rule.get('hero_id')==hero)
        providers={15009:{'currency_list':[{'id':1,'num':42},{'id':2,'num':0}]},
            17009:{'material_list':[{'id':40102,'num':3},{'id':1010490205,'num':2,'time_valid':1796504400}]},
            13009:{'equip_list':[{'prefab_id':410029,'equip_id':1},{'prefab_id':410029,'equip_id':2}]},
            46011:{'servant_list':[{'id':2000001,'uid':1}]},
            58001:{'furnitures':[{'furniture_id':951013,'num':3,'give_num':2}]},
            14009:{'piece_list':[{'id':hero,'num':7}], 'archives':[{'archive_id':archive,'exp':123}],
                'hero_info_list':[{'hero_base_info':{'id':hero,'star':200,'level':12,'weapon':{'exp':0}}},
                    {'hero_base_info':{'id':9999,'star':0}}]}}
        before=deepcopy(providers);items,heroes=inventory_rows(providers)
        by_id={row['id']:row for row in items}
        self.assertEqual(by_id[1]['quantity'],42);self.assertNotIn(2,by_id)
        self.assertEqual(by_id[410029]['quantity'],2)
        self.assertEqual(by_id[951013]['quantity'],1)
        self.assertEqual(by_id[fragment]['quantity'],7)
        self.assertEqual(by_id[1010490205]['quantity'],2)
        self.assertEqual(by_id[1010490205]['expiresLabel'],'2026-12-06 05:00')
        self.assertEqual(heroes,[{'id':hero,'name':heroes[0]['name'],'level':12,'rarity':'2★','favor':123,'weaponLevel':1}])
        self.assertEqual(providers,before)

    def test_invalid_quantity_and_duplicate_wire_identity_fail_closed(self):
        for rows in ([{'id':1,'num':-1}], [{'id':1,'num':2**53}], [{'id':1,'num':True}],
                     [{'id':1,'num':2},{'id':1,'num':3}]):
            with self.subTest(rows=rows),self.assertRaises(ValueError):
                inventory_rows({15009:{'currency_list':rows}})

    def test_equal_item_ids_with_distinct_expirations_remain_distinct(self):
        items,heroes=inventory_rows({17009:{'material_list':[{'id':40102,'num':1},
            {'id':40102,'num':2,'time_valid':1796504400}]}})
        self.assertEqual(len(items),2);self.assertNotEqual(items[0]['key'],items[1]['key'])
        self.assertEqual(heroes,[])


if __name__=='__main__':unittest.main()
