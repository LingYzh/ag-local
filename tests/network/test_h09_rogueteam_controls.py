from copy import deepcopy
import json
import random
import unittest
from unittest.mock import patch

from v5_server.business import h09_rogueteam as engine
from v5_server.business import h09_rogueteam_controls as controls
from tests.network.test_h09_rogueteam_natural_run import (
    NaturalRunDriver, _load_codec, _json_cold_roundtrip,
)


class RogueControlTests(unittest.TestCase):
    def setUp(self):
        self.codec = _load_codec()
        driver = NaturalRunDriver(self.codec, seed=401)
        driver.start({})
        selected = engine.select_battle_node(driver.state, 102)
        fighting, identity = engine.prepare_battle(selected, battle_type=78,
            destination=102, battle_times=1, bid=10001, attempt=1)
        won, _, _ = engine.apply_battle_result(fighting, identity, 1, None)
        self.choices = driver.sample_treasure_choices(1)
        self.state = engine.prepare_battle_treasure_reward(won, self.choices,
            12, frozenset())

    def test_window_before_ack_exact_cost_revision_and_zero_rng_cold(self):
        before = deepcopy(self.state)
        revision = before['pending']['revision']
        # Identical candidates can legitimately be drawn again; still costs1.
        with patch.object(random.Random, 'random', side_effect=AssertionError('rng')), \
                patch.object(random.Random, 'sample', side_effect=AssertionError('rng')):
            after, effect, frames = controls.reroll_treasure(before,
                revision, 1, self.choices, frozenset((self.choices[0],)))
            cold = controls.reroll_treasure(_json_cold_roundtrip(before),
                revision, 1, json.loads(json.dumps(self.choices)),
                frozenset((self.choices[0],)))
        self.assertEqual((after, effect, frames), cold)
        self.assertEqual(self.state, before)
        self.assertEqual(after['attrs'][7], before['attrs'][7] - 1)
        self.assertEqual(after['pending']['revision'], before['next_pending_revision'])
        self.assertEqual(after['pending']['queue'], before['pending']['queue'])
        self.assertEqual(after['pending']['payload']['new_flags'], [0, 1, 1])
        self.assertEqual([command for command, _ in frames], [88015, 88013])
        self.assertEqual(effect, {'reset_cost': 1, 'collection_adds': [], 'requires_outside_frame': False})
        self.assertEqual(after['room_passed_count'], before['room_passed_count'])
        engine.preflight_frames(self.codec, frames + [(88203, {'result': 0})], 1)
        with self.assertRaisesRegex(ValueError, 'head-mismatch'):
            controls.reroll_treasure(after, revision, 1, self.choices)

    def test_bad_selection_or_empty_reset_points_never_consumes_head(self):
        for choices in ([], [self.choices[0]] * 3,
                        [True] + self.choices[1:], [{}] + self.choices[1:]):
            before = deepcopy(self.state)
            with self.assertRaises(ValueError):
                controls.reroll_treasure(self.state, self.state['pending']['revision'],
                                        1, choices)
            self.assertEqual(self.state, before)
        self.state['attrs'][7] = 0
        before = deepcopy(self.state)
        with self.assertRaisesRegex(ValueError, 'insufficient'):
            controls.reroll_treasure(self.state, self.state['pending']['revision'],
                                    1, self.choices)
        self.assertEqual(self.state, before)
        self.state['attrs'][7] = 2
        for event_id in (True, 0, 2):
            before = deepcopy(self.state)
            with self.assertRaisesRegex(ValueError, 'unavailable'):
                controls.reroll_treasure(self.state, self.state['pending']['revision'],
                                        event_id, self.choices)
            self.assertEqual(self.state, before)


if __name__ == '__main__':
    unittest.main()
