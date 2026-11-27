from copy import deepcopy
import unittest

from v5_server.business import h09_rogueteam_progression as progression
from v5_server.business.h09_rogueteam_progression_data import DATA, DATA_SHA256


class RogueProgressionTests(unittest.TestCase):
    def test_all_28_upgrades_exact_cost_prerequisites_and_duplicate_no_debit(self):
        self.assertEqual(DATA_SHA256, '603fa65facf6c93396278acb6ba66f957af89bd5bfb91e8caa77926e72479f24')
        nodes, balance, paid = [], 204, 0
        for node_id in sorted(progression.NODE_IDS):
            result = progression.unlock_node(nodes, node_id, balance)
            self.assertTrue(result['changed'])
            self.assertEqual(result['item_id'], 71)
            paid += result['cost']
            nodes, balance = result['nodes'], result['balance']
            duplicate = progression.unlock_node(nodes, node_id, balance)
            self.assertEqual(duplicate, {'nodes': nodes, 'item_id': 71,
                                        'cost': 0, 'balance': balance, 'changed': False})
        self.assertEqual((len(nodes), paid, balance), (28, 204, 0))
        for values, node, funds, error in (([], 10399, 100, 'prerequisite'),
                                           ([10201, 10202], 10399, 100, 'prerequisite'),
                                           ([], 10101, 2, 'insufficient-research')):
            before = deepcopy(values)
            with self.assertRaisesRegex(ValueError, error):
                progression.unlock_node(values, node, funds)
            self.assertEqual(values, before)
        for values in ([10101, 10101], [True], [99999], {10101: 1}):
            with self.assertRaisesRegex(ValueError, 'nodes-invalid'):
                progression.unlocked_nodes(values)

    def test_native_effect_attributes_and_local_zero_revive_policy(self):
        base = progression.run_configuration([], 1, 1, 1)
        self.assertEqual(base['attrs'][3], 1)
        self.assertEqual((base['attrs'][4], base['attrs'][5], base['attrs'][6]), (0, 2, 100))
        self.assertEqual(base['effects'], [])
        self.assertEqual(base['score_rate'], 100)
        self.assertEqual((DATA['native_attribute_defaults']['4'],
                          DATA['native_attribute_defaults']['18']), (2, 50))
        self.assertEqual(base['attrs'][18], 0)
        first_shop = progression.run_configuration([10503], 1, 1, 2)
        second_shop = progression.run_configuration([10803], 1, 1, 2)
        self.assertEqual((first_shop['attrs'][12], first_shop['attrs'][13]), (2, 4))
        self.assertEqual((second_shop['attrs'][12], second_shop['attrs'][13]), (4, 2))
        all_nodes = progression.run_configuration(sorted(progression.NODE_IDS), 4, 4, 3)
        self.assertEqual({key: all_nodes['attrs'][key] for key in (3, 4, 5, 6, 7, 12, 13, 16, 17, 18, 23, 28, 29)},
                         {3: 3, 4: 0, 5: 3, 6: 420, 7: 4, 12: 4, 13: 4,
                          16: 70, 17: 30, 18: 80, 23: 1400, 28: 2, 29: 1})
        self.assertEqual(len(all_nodes['effects']), 30)
        for row in all_nodes['effects']:
            self.assertEqual(row['source_type'], 1)
            self.assertIn(row['effect_id'], DATA['skill_tree'][str(row['source_id'])]['effects'])
            self.assertEqual((row['calc_value'], row['moment_time']), (0, 0))
        # Periodic11103 and passive damage are metadata, never fired at start.
        self.assertIn(111031, {row['effect_id'] for row in all_nodes['effects']})

    def test_difficulty_boundaries_native_optional_affixes_and_multiplier_cap(self):
        for difficulty, rate in ((1, 100), (2, 125), (3, 150), (4, 150)):
            result = progression.run_configuration([], difficulty, difficulty, 3)
            self.assertEqual(result['score_rate'], rate)
            self.assertEqual(result['enemy_params'], DATA['difficulties'][difficulty-1]['params'])
        selected = progression.run_configuration([], 4, 4, 3, [800000, 800001])
        self.assertEqual(selected['score_rate'], 170)
        self.assertEqual(selected['optional_affixes'], [[321, 1, 3], [321, 2, 3]])
        self.assertEqual(DATA['optional_affixes']['800018']['affix'], [187, 1, 0])
        self.assertTrue(all(len(row['affix']) == 3 for row in DATA['optional_affixes'].values()))
        self.assertEqual(progression.run_configuration([], 4, 4, 3,
            sorted(progression.OPTIONAL_AFFIX_IDS))['score_rate'], 250)
        for difficulty, maximum, heroes, affixes in (
                (2, 1, 1, []), (True, 4, 1, []), (1, True, 1, []),
                (1, 1, True, []), (1, 1, 0, []), (1, 1, 4, []),
                (1, 1, 1, [800000]), (4, 4, 1, [800000, 800000]),
                (4, 4, 1, [True]), (4, 4, 1, [99999])):
            with self.assertRaises(ValueError):
                progression.run_configuration([], difficulty, maximum, heroes, affixes)


if __name__ == '__main__':
    unittest.main()
