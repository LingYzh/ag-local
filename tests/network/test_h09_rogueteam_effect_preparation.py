"""Intent-time choices against actual pure effect consumers; no formal account."""
from copy import deepcopy
import random
import unittest
from unittest.mock import patch

from v5_server.business import h09_rogueteam as engine
from v5_server.business import h09_rogueteam_events as events
from v5_server.business import h09_rogueteam_pool301 as relics
from v5_server.business import h09_rogueteam_preparation as preparation
from v5_server.business import h09_rogueteam_random as random_rules
from tests.network import test_h09_rogueteam_configured_run as configured


class RogueEffectPreparationTests(unittest.TestCase):
    def state(self, *, tech=()):
        _before, started = configured._start_configured(
            unlocked=configured._tech_closure(tech), difficulty=2, maximum=2)
        return started['active']

    def cold(self, function, tape):
        with patch.object(random_rules, 'SystemRandom', side_effect=AssertionError('cold RNG')):
            replay = random_rules.Tape(tokens=tape.tokens)
            result = function(replay)
            replay.finish()
        return result

    def test_all_positive_relic_acquisitions_use_accepted_domains_and_replay(self):
        state = self.state()
        state['treasures'] = [{'id': ident, 'rare': 1}
                              for ident in sorted(engine.ALL_PROGRAM_ID_SET)
                              if engine.ITEMS[str(ident)]['sub_type'] == 1][:5]
        before = deepcopy(state)
        for item in relics.POOL301_IDS:
            tape = random_rules.Tape(rng=random.Random(item))
            intent = preparation.prepare_relic_intent(state, item, tape)
            self.assertEqual(intent, self.cold(
                lambda replay: preparation.prepare_relic_intent(state, item, replay), tape))
            candidate = deepcopy(state)
            relics.apply_relic_acquisition(candidate, item, frozenset(), relic_intent=intent)
            self.assertIn(item, candidate['other_items'])
        self.assertEqual(state, before)

    def test_finish_order_technology_gift_and_upgrade_is_consumable(self):
        state = self.state(tech=(11103,))
        programs = [ident for ident in sorted(engine.ALL_PROGRAM_ID_SET)
                    if engine.ITEMS[str(ident)]['sub_type'] == 1][:4]
        state['treasures'] = [{'id': ident, 'rare': 1} for ident in programs]
        for item in (1310016, 1310022):
            relics.apply_relic_acquisition(state, item, frozenset())
        node = next(row for row in state['nodes'] if row['node_id'] == 302)
        node.update(node_type=7, param=10010, state=3)
        state['node_id'] = 302
        state['room_passed_count'] = 5
        runtime = relics.ensure_runtime(state)
        runtime['counters']['13100161']['moment_time'] = 2
        runtime['counters']['13100222']['moment_time'] = 2
        before = deepcopy(state)
        owned = frozenset(state['other_items'])
        tape = random_rules.Tape(rng=random.Random(120))
        make = lambda source: preparation.prepare_finish_intent(
            state, 302, 7, owned, frozenset(), source)
        intent = make(tape)
        self.assertEqual(intent, self.cold(make, tape))
        self.assertIn('pool301_gift', intent)
        self.assertIn('upgrade_target', intent)
        candidate = deepcopy(state)
        relics.apply_room_finish_effects(candidate, 302, 7, prior_owned=owned,
            collection=frozenset(), finish_intent=intent)
        self.assertIn(intent['pool301_gift'], candidate['other_items'])
        self.assertGreaterEqual(next(row['rare'] for row in candidate['treasures']
                                     if row['id'] == programs[0]), 2)
        self.assertEqual(candidate['effect_runtime']['counters']['13100161']['moment_time'], 3)
        self.assertEqual(candidate['effect_runtime']['counters']['13100222']['moment_time'], 3)
        self.assertEqual(state, before)

    def test_configured_drop_enters_the_real_reward_reducer(self):
        state = engine.select_battle_node(self.state(), 102)
        fighting, identity = engine.prepare_battle(state, battle_type=78,
            destination=102, battle_times=1, bid=100001, attempt=1)
        won, _evidence, _notes = engine.apply_battle_result(fighting, identity, 1, None)
        before = deepcopy(won)
        tape = random_rules.Tape(rng=random.Random(91))
        make = lambda source: preparation.prepare_configured_drop(won, source)
        drop = make(tape)
        self.assertEqual(drop, self.cold(make, tape))
        result = engine.prepare_configured_battle_reward(
            won, drop['drop_intent'], drop['choices'], 10)
        self.assertEqual(result['pending']['payload']['candidates'], drop['choices'])
        self.assertEqual(won, before)

    def test_exemption_preparation_does_not_spend_the_actual_quota(self):
        state = self.state(tech=(10699,))
        before = deepcopy(state)
        tape = random_rules.Tape(rng=random.Random(66))
        make = lambda source: preparation.prepare_configured_drop(state, source, exempt_node=102)
        drop = make(tape)
        self.assertEqual(drop, self.cold(make, tape))
        candidate, _effect, _notes = engine.enter_configured_exempt_room(
            state, 102, drop['drop_intent'], drop['choices'], 10)
        self.assertEqual(candidate['attrs'][28], state['attrs'][28] - 1)
        self.assertEqual(state, before)

    def test_candidate_bias_uses_exact_rarity_and_removes_each_draw(self):
        state = self.state()
        for item in (1310008, 1320005):
            events.apply_any_relic_acquisition(state, item, frozenset())
        candidates = []
        for tier in (1, 2, 4):
            candidates.append(next(item for item in sorted(engine.ALL_PROGRAM_ID_SET)
                                   if relics.treasure_default_rarity(item) == tier))
        class First:
            def randrange(self, limit):
                self.assert_limit = limit
                return 0
        tape = random_rules.Tape(rng=First())
        result = preparation.sample_candidates(state, candidates, 3, tape, programs=True)
        self.assertEqual(result, candidates)
        self.assertEqual([row[1] for row in tape.tokens], [8, 4, 3])
        self.assertEqual(result, self.cold(lambda source: preparation.sample_candidates(
            state, candidates, 3, source, programs=True), tape))
        self.assertEqual(preparation.sample_candidates(state, [], 0, random_rules.Tape()), [])

    def test_invalid_inputs_cannot_consume_random_choices_or_mutate_state(self):
        state = self.state()
        before = deepcopy(state)
        for candidates, count, programs in (([True], 1, True), ([[1]], 1, True),
                                            ([], True, False), ([1410101], 1, 1)):
            tape = random_rules.Tape()
            with self.assertRaises(ValueError):
                preparation.sample_candidates(state, candidates, count, tape, programs=programs)
            self.assertEqual(tape.tokens, [])
        tape = random_rules.Tape()
        with self.assertRaises(ValueError):
            preparation.prepare_finish_intent(state, 102, 1, frozenset(), frozenset(), tape)
        self.assertEqual(tape.tokens, [])
        self.assertEqual(state, before)


if __name__ == '__main__':
    unittest.main()
