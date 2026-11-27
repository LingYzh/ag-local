from copy import deepcopy
import json
import random
import unittest
from unittest.mock import patch

from v5_server.business import h09_rogueteam as engine
from v5_server.business import h09_rogueteam_random as tape_rules
from v5_server.business import h09_rogueteam_preparation as preparation


class RogueFloorPreparationTests(unittest.TestCase):
    def test_three_real_floor_graphs_and_cold_zero_rng(self):
        tape = tape_rules.Tape(rng=random.Random(20261114))
        floors = [preparation.prepare_floor(floor, tape) for floor in (1, 2, 3)]
        tokens = json.loads(json.dumps(tape.tokens))
        tape.finish()
        with patch.object(tape_rules, 'SystemRandom', side_effect=AssertionError('cold floor sampled')):
            replay = tape_rules.Tape(tokens=tokens)
            self.assertEqual([preparation.prepare_floor(floor, replay) for floor in (1, 2, 3)], floors)
            replay.finish()
        for floor, intent in enumerate(floors, 1):
            self.assertEqual(engine.validate_floor_intent(intent), intent)
            self.assertEqual(len(intent['nodes']), 14)
            nodes = {node['node_id']: node for node in intent['nodes']}
            for node in nodes.values():
                if node['col'] == 1:
                    self.assertEqual(node['node_type'], 1)
                    self.assertEqual(node['state'], 0)
                if node['col'] == 2:
                    self.assertEqual(node['node_type'], 2)
                if node['col'] != 7:
                    self.assertTrue(node['next_id_list'])
                    self.assertTrue(all(nodes[target]['col'] == node['col'] + 1
                                        for target in node['next_id_list']))
            expected_plots = {403: 60020} if floor == 2 else {603: 60010} if floor == 3 else {}
            self.assertEqual({node['node_id']: node['param'] for node in nodes.values()
                              if node['node_type'] == 8}, expected_plots)
        self.assertEqual(floors[2]['nodes'][-1]['param'], 4103303)

    def test_varied_choices_preserve_fixed_room_roles_and_are_detached(self):
        tape = tape_rules.Tape(rng=random.Random(1))
        first = preparation.prepare_floor(1, tape)
        second = preparation.prepare_floor(1, tape)
        self.assertNotEqual(first, second)
        baseline = deepcopy(second)
        first['nodes'][0]['next_id_list'].append(999999)
        self.assertEqual(second, baseline)

    def test_invalid_floor_or_sampler_has_no_draw(self):
        for floor, sampler in ((True, tape_rules.Tape()), (0, tape_rules.Tape()),
                               (4, tape_rules.Tape()), (1, random.Random(1))):
            before = sampler.tokens if type(sampler) is tape_rules.Tape else None
            with self.assertRaises(ValueError):
                preparation.prepare_floor(floor, sampler)
            if before is not None:
                self.assertEqual(sampler.tokens, before)


if __name__ == '__main__':
    unittest.main()
