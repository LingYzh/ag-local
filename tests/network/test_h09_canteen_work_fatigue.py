"""The canteen worker writes absolute fatigue only through its existing owner."""
import unittest

from v5_server.business.h08_canteen_claim import Projector
from v5_server.business import h08_canteen_business as business
from v5_server.business import h08_dorm_preferences as dorm
from v5_server.business.h08_backhome_details import fresh_backhome


class CanteenWorkFatigueTests(unittest.TestCase):
    def test_archive_to_current_hero_and_atomic_validation(self):
        projector = Projector.__new__(Projector)
        projector._fatigue = {100: 5}
        home = {'backhome_hero': [
            {'archives_id': 1, 'hero_id': 100, 'fatigue': 5},
            {'archives_id': 2, 'hero_id': 200, 'fatigue': 7},
        ]}
        projector.apply_canteen_work_fatigue(home, {1: {'before': 5, 'after': 4}})
        self.assertEqual(projector._fatigue, {100: 4})
        with self.assertRaises(ValueError):
            projector.apply_canteen_work_fatigue(home, {
                1: {'before': 5, 'after': 3},
                2: {'before': 8, 'after': 6},
            })
        self.assertEqual(projector._fatigue, {100: 4})

    def test_rejects_increase_and_unknown_archive(self):
        projector = Projector.__new__(Projector)
        projector._fatigue = {}
        home = {'backhome_hero': [{'archives_id': 1, 'hero_id': 100, 'fatigue': 5}]}
        for changes in ({1: {'before': 5, 'after': 6}}, {2: {'before': 5, 'after': 4}}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                projector.apply_canteen_work_fatigue(home, changes)
        self.assertEqual(projector._fatigue, {})

    def test_detached_business_produces_actual_fatigue_delta(self):
        own = {'hero_info_list': [{'hero_base_info': {'id': 1084, 'level': 70}, 'unlock': 1}]}
        home, rich = fresh_backhome(own, 1800000000)
        jobs = [{'type': 1, 'hero_id': 9601}, {'type': 2, 'hero_id': 9602},
                {'type': 3, 'hero_id': 9603}]
        home['canteens'][0]['careers'] = jobs
        rich['canteens'][0]['careers'] = jobs
        projector = business.Projector({58001: home, 58003: rich})
        projector._adopt_human(1800000000)
        projector._careers[0] = {'type': 1, 'hero_id': 1084}
        projector._menu = [{'food_id': 101, 'sell_num': 1000, 'sold_num': 0, 'sell_earnings': 0}]
        projector._human_state['phases'][101] = {'sold': 0, 'cooked': 0, 'income': 0,
                                                'ingredients': {51013: 0, 51022: 0}}
        inventory = {51013: 10000, 51022: 10000}
        changes = projector.advance_human(1800005000, inventory, {51013: 58001, 51022: 58001}, home, own)
        self.assertIn(1084, changes)
        self.assertLess(changes[1084]['after'], changes[1084]['before'])
        self.assertLess(inventory[51013], 10000)
        claim = Projector({58001: home})
        claim.apply_canteen_work_fatigue(home, changes)
        hero = next(row for row in home['backhome_hero'] if row['archives_id'] == 1084)
        self.assertEqual(claim._fatigue[hero['hero_id']], changes[1084]['after'])

    def test_fresh_job_adopts_once_and_supplies_npc_defaults(self):
        own = {'hero_info_list': [{'hero_base_info': {'id': 1084, 'level': 70}, 'unlock': 1}]}
        home, rich = fresh_backhome(own, 1800000000)
        projector = business.Projector({58001: home, 58003: rich})
        values = {58001: home, 58169: {'exercise_times_info': {}, 'pvp_stage_info': {}}}
        intent = {'kind': 'canteen_human_job', 'target_id': 4, 'items': [], 'timestamp': 1800000000,
                  'request': {'architecture_id': 4, 'type': 1, 'hero_id': 1284}}
        projector._apply_human(intent, own, values, {}, {})
        self.assertEqual(projector._careers, [
            {'type': 1, 'hero_id': 1284}, {'type': 2, 'hero_id': 9602}, {'type': 3, 'hero_id': 9603}])
        self.assertEqual(projector._business['earnings'], 0)
        self.assertEqual(len(own['hero_info_list']), 1)
        self.assertEqual(home['canteens'][0]['careers'], [])

    def test_room_occupancy_preserves_private_and_respects_public_capacity(self):
        own = {'hero_info_list': [{'hero_base_info': {'id': 1084, 'level': 70}, 'unlock': 1}]}
        home, rich = fresh_backhome(own, 1800000000)
        home['dorm'] = [{'id': 5, 'archives_id': [1084]}, {'id': 6, 'archives_id': [1084]}]
        rich['dorms'] = [{'id': 5, 'archives_id': [1084]}, {'id': 6, 'archives_id': [1084]}]
        projector = dorm.Projector({58001: home, 58003: rich})
        self.assertTrue(projector.apply_canteen_occupancy(home, rich, 9601, 1284, 1))
        self.assertEqual(projector._dorm_state['dorm'][0]['archives_id'], [])
        self.assertEqual(projector._dorm_state['dorm'][1]['archives_id'], [1084])
        after_home = dict(home, dorm=projector._dorm_state['dorm'])
        after_rich = projector._provider_updates[58003]
        self.assertFalse(projector.apply_canteen_occupancy(after_home, after_rich, 1284, 9601, 1))
        self.assertEqual(home['dorm'][0]['archives_id'], [1084])


if __name__ == '__main__':
    unittest.main()
