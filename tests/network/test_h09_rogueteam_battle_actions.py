"""Pure battle-intent fixtures; these reports are not native-game evidence."""
from copy import deepcopy
import random
import unittest
from unittest.mock import patch

from tests.network.test_h09_rogueteam_run_actions import (
    SAVE_ID, NOW, _context, _prepare_start, _forbid_impure_replay,
)
from v5_server.business import h09_rogueteam as engine
from v5_server.business import h09_rogueteam_intents as intents
from v5_server.business import h09_rogueteam_random as random_rules
from v5_server.business import h09_rogueteam_run_state as run_state
from v5_server.business import h09_rogueteam_task_data as catalog


class BattleActionsTests(unittest.TestCase):
    def setUp(self):
        self.context = _context()
        _, self.state, _ = _prepare_start(intents.fresh_state(SAVE_ID, NOW), self.context)
        before_node = deepcopy(self.state)
        event, self.state, effects = intents.prepare_intent(before_node, 'node',
            {'node_id': 102}, NOW + 2, self.context, rng=random.Random(1))
        with _forbid_impure_replay():
            self.assertEqual(intents.apply_intent(before_node, event, self.context), (self.state, effects))
        self.assertEqual(event['random_tape'], [])
        self.assertEqual(effects['response'], {'result': 0})
        run_state.validate_state(self.state)

    def enter(self, state=None, *, bid=701):
        state = self.state if state is None else state
        active = state['metadata']['active']
        body = {'battle_type': 78, 'destination': 102, 'battle_times': 1,
            'bid': bid, 'attempt': active['next_attempt'],
            'team': [{key: active['heroes'][0][key] for key in ('hero_id', 'temp_id')}]}
        event, entered, effects = intents.prepare_intent(
            state, 'battle_enter', body, NOW + 2, self.context)
        with _forbid_impure_replay():
            self.assertEqual(intents.apply_intent(state, event, self.context), (entered, effects))
        self.assertEqual(event['random_tape'], [])
        return entered, effects['battle']

    def result(self, entered, identity, result=1, *, stats=(), characters=None):
        body = {'identity': deepcopy(identity), 'result': result,
            'report': {'record_data_ids': [row[0] for row in stats],
                'record_data_numbers': [row[1] for row in stats],
                'characters': characters, 'resurrect_times': 0}}
        event, after, effects = intents.prepare_intent(entered, 'battle_result',
            body, NOW + 3, self.context, rng=random.Random(190))
        with _forbid_impure_replay():
            self.assertEqual(intents.apply_intent(entered, event, self.context), (after, effects))
        return after, effects, event

    def test_actual_report_and_complete_drop_are_one_replayable_candidate(self):
        original = deepcopy(self.state)
        entered, identity = self.enter()
        after, effects, event = self.result(entered, identity)
        current = after['metadata']['active']
        self.assertIsNone(current['battle_attempt'])
        self.assertIsNone(current['battle_victory'])
        self.assertEqual(current['pending']['kind'], 'reward')
        self.assertEqual(current['attrs'][6], 140)
        self.assertEqual(after['stats']['gold_acquired'], 40)
        self.assertEqual(after['stats']['programs_acquired'], 0)
        self.assertEqual(after['outside'], original['outside'])
        self.assertEqual(effects['rewards'], [])
        self.assertEqual(effects['run_receipts'], [])
        self.assertEqual(effects['battle']['identity'], identity)
        self.assertEqual([row[0] for row in effects['mode_frames']][0], 88033)
        self.assertEqual(self.state, original)
        tampered = deepcopy(event)
        tampered['body']['report']['record_data_ids'] = [80]
        tampered['body']['report']['record_data_numbers'] = [0]
        with self.assertRaises(ValueError):
            intents.apply_intent(entered, tampered, self.context)
        with patch.object(random_rules, 'SystemRandom', side_effect=AssertionError('must not draw')):
            with self.assertRaises(ValueError):
                intents.apply_intent(after, event, self.context)

    def test_loss_preserves_actual_hp_zero_energy_and_max_without_drops(self):
        active = self.state['metadata']['active']
        ids = [ident for ident in engine.ALL_PROGRAM_IDS if 1 in catalog.get_program(ident)['camp']][:6]
        self.assertEqual(len(ids), 6)
        active['treasures'] = [{'id': ident, 'rare': engine._treasure_rarity(ident)} for ident in ids]
        active['other_items'] = [1500101]
        active['tactic_camp'], active['tactic_energy'] = 1, 500
        run_state.validate_state(self.state)
        entered, identity = self.enter()
        hero = active['heroes'][0]['hero_id']
        after, effects, event = self.result(entered, identity, 3, stats=((80, 0), (88, 8)),
            characters=[{'hero_id': hero, 'hp': 25, 'max_hp': 100}])
        current = after['metadata']['active']
        self.assertEqual(current['heroes'][0]['hp_ratio'], 2500)
        self.assertEqual(current['tactic_energy'], 0)
        self.assertEqual(current['single_cast_max'], 8)
        self.assertEqual(after['metadata']['single_cast_max'], 8)
        self.assertEqual(after['stats']['single_cast_max'], 8)
        self.assertEqual(after['stats']['gold_acquired'], 0)
        self.assertEqual(current['room_passed_count'], 0)
        self.assertIsNone(current['pending'])
        self.assertEqual(event['random_tape'], [])
        self.assertEqual(effects['rewards'], [])
        self.assertIn((88211, {'id': 1, 'value': 0}), effects['mode_frames'])

    def test_explicit_new_entry_replaces_orphan_attempt_without_reusing_id(self):
        entered, first = self.enter()
        cold_before = deepcopy(entered)
        replacement, second = self.enter(entered, bid=702)
        self.assertEqual(second['attempt'], first['attempt'] + 1)
        self.assertEqual(replacement['metadata']['active']['next_attempt'], first['attempt'] + 2)
        self.assertEqual(entered, cold_before)
        with self.assertRaises(ValueError):
            self.result(replacement, first)
        with self.assertRaises(ValueError):
            self.enter(entered, bid=701)


if __name__ == '__main__':
    unittest.main()
