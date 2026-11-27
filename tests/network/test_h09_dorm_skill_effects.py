"""Native thresholds and integer formulas, without adding skill holders."""
from copy import deepcopy
from unittest import TestCase

from v5_server.business import h09_dorm_skill_effects as rules


class DormSkillEffectsTests(TestCase):
    def test_selected_form_level_and_slot_boundaries(self):
        own = {'hero_info_list': [{'hero_base_info': {'id': 1084, 'level': 80}, 'unlock': 1}]}
        before = deepcopy(own)
        self.assertEqual(rules.owned_level(own, 1084), 80)
        self.assertEqual(rules.owned_level(own, 1284), 0)
        self.assertEqual(rules.active_skills(1137, 39), ())
        self.assertNotIn(136, rules.active_skills(1137, 40))
        self.assertNotIn(136, rules.active_skills(1137, 69))
        self.assertIn(136, rules.active_skills(1137, 70))
        self.assertEqual(own, before)
        own['hero_info_list'][0]['unlock'] = 0
        self.assertEqual(rules.owned_level(own, 1084), 0)
        own['hero_info_list'][0]['unlock'] = 1
        own['hero_info_list'][0]['hero_base_info']['level'] = True
        with self.assertRaisesRegex(ValueError, 'level-invalid'):
            rules.owned_level(own, 1084)

    def test_room_type_condition_and_exact_additive_recovery(self):
        self.assertIn(131, rules.active_skills(1053, 70, room_type=3))
        self.assertNotIn(131, rules.active_skills(1053, 70, room_type=2))
        self.assertNotIn(131, rules.active_skills(1053, 69, room_type=3))
        # Native nil-room condition is open; the out-dorm recovery branch
        # itself must ignore bonuses, as documented by the integration caller.
        self.assertIn(131, rules.active_skills(1053, 70))
        self.assertEqual(rules.character_bonus([(1053, 131)], 5, 1053), 30)
        self.assertEqual(rules.character_bonus([(1053, 131)], 5, 1137), 0)
        self.assertEqual(rules.recovery_numerator(105, 30, 5), 14175)
        # Preserve the 0.25 in a105% base with5% bonus; no early integer truncation.
        self.assertEqual(rules.recovery_numerator(105, 0, 5), 11025)
        self.assertEqual(rules.recovery_numerator(150, 30, 0), 19500)
        # No current producer for132/135; no synthetic holder is authorized.
        for ident in (132, 135):
            self.assertFalse(any(ident in row for row in rules.DATA['heroes'].values()))
            with self.assertRaisesRegex(ValueError, 'records-invalid'):
                rules.character_bonus([(1053, ident)], 6, 1053)

    def test_dispatch_total_reduction_and_real_success_skill(self):
        self.assertEqual(rules.dispatch_cost(120, [1137], []), 120)
        self.assertEqual(rules.dispatch_cost(120, [1137], [(1137, 136)]), 108)
        self.assertEqual(rules.dispatch_cost(120, [1084, 1137], [(1137, 136)]) // 2, 54)
        self.assertEqual(rules.dispatch_cost(120, [1084, 1137, 1039], [(1137, 136)]) // 3, 36)
        self.assertNotIn(134, rules.active_skills(1166, 69))
        self.assertIn(134, rules.active_skills(1166, 70))
        self.assertEqual(rules.character_bonus([(1166, 134)], 8, 1166), 20)
        with self.assertRaisesRegex(ValueError, 'records-invalid'):
            rules.dispatch_cost(120, [1137], [(1137, 136), (1137, 136)])
        with self.assertRaisesRegex(ValueError, 'dispatch-invalid'):
            rules.dispatch_cost(120, [1137, 1137], [(1137, 136)])
