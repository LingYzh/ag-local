import json
import random
import unittest
from unittest.mock import patch

from v5_server.business import h09_rogueteam_random as tape
from v5_server.business import h09_rogueteam_events as events


class RogueRandomTests(unittest.TestCase):
    def test_integer_weights_bind_exact_domains_and_boundary_buckets(self):
        # Actual APC default program quality buckets. Replay uses the same
        # integer draw even when floating-point RNG/choices are unavailable.
        values, weights = [1, 2, 3, 4], [750, 200, 50, 10]
        positions = iter((0, 749, 750, 949, 950, 999, 1000, 1009))
        sampler = type('Sampler', (), {'randrange': lambda self, limit: next(positions)})()
        prepared = tape.Tape(rng=sampler)
        result = [prepared.weighted_choice(values, weights) for _ in range(8)]
        self.assertEqual(result, [1, 1, 2, 2, 3, 3, 4, 4])
        prepared.finish()
        with patch.object(tape, 'SystemRandom', side_effect=AssertionError('cold sampled')):
            replay = tape.Tape(tokens=json.loads(json.dumps(prepared.tokens)))
            self.assertEqual([replay.weighted_choice(values, weights) for _ in range(8)], result)
            replay.finish()
        for domain, changed_weights in ((values, [749, 201, 50, 10]),
                                        ([2, 1, 3, 4], weights)):
            with self.assertRaisesRegex(ValueError, 'domain-mismatch'):
                tape.Tape(tokens=prepared.tokens).weighted_choice(domain, changed_weights)

    def test_zero_weights_and_invalid_weight_vectors(self):
        prepared = tape.Tape(rng=random.Random(1))
        self.assertEqual(prepared.weighted_choice([7, 9], [0, 1]), 9)
        for values, weights in (([1], []), ([1], [True]), ([1], [-1]),
                                ([1], [0]), ([1], [0.5]), ([1, 1], [1, 2])):
            with self.assertRaisesRegex(ValueError, 'weights-invalid'):
                prepared.weighted_choice(values, weights)

    def test_durable_tape_replays_all_decisions_without_sampling(self):
        def decisions(rng):
            return [rng.choice([7, 11, 18]), rng.sample([21, 22, 23, 24], 3),
                    rng.randint(10, 15), rng.randrange(50), rng.random(), rng.sample([], 0)]
        prepared = tape.Tape(rng=random.Random(20261114))
        expected = decisions(prepared)
        prepared.finish()
        saved = json.loads(json.dumps(prepared.tokens))
        with patch.object(tape, 'SystemRandom', side_effect=AssertionError('replay sampled')):
            replay = tape.Tape(tokens=saved)
            self.assertEqual(decisions(replay), expected)
            replay.finish()
        saved[0][2] = 999
        self.assertNotEqual(saved, prepared.tokens)
        exposed = prepared.tokens
        exposed[0][2] = 999
        self.assertNotEqual(exposed, prepared.tokens)

    def test_same_length_changed_order_missing_and_extra_draws_reject(self):
        rng = tape.Tape(rng=random.Random(1))
        rng.choice([10, 20, 30])
        tokens = rng.tokens
        for changed in ([20, 10, 30], [10, 20, 31]):
            with self.assertRaisesRegex(ValueError, 'domain-mismatch'):
                tape.Tape(tokens=tokens).choice(changed)
        with self.assertRaisesRegex(ValueError, 'unused-tokens'):
            tape.Tape(tokens=tokens).finish()
        with self.assertRaisesRegex(ValueError, 'tape-exhausted'):
            tape.Tape(tokens=[]).choice([10])
        with self.assertRaises(ValueError):
            tape.Tape(tokens=[[tokens[0][0], 3, True]])
        with self.assertRaises(ValueError):
            tape.Tape(tokens=tokens, rng=random.Random(1))
        with self.assertRaises(ValueError):
            tape.Tape(tokens=tokens * (tape.MAX_DRAWS + 1))

    def test_real_event_pool_preparation_is_replayable_and_bounded(self):
        prepared = tape.Tape(rng=random.Random(311))
        chosen = events.sample_pool302_relic([], rng=prepared)
        prepared.finish()
        replay = tape.Tape(tokens=prepared.tokens)
        self.assertEqual(events.sample_pool302_relic([], rng=replay), chosen)
        replay.finish()
        for values in ([True], [], list(range(513))):
            with self.assertRaises(ValueError):
                tape.Tape().choice(values)
        for values, count in (([1, 1], 1), ([1, 2], True), ([1], 2)):
            with self.assertRaises(ValueError):
                tape.Tape().sample(values, count)
        with self.assertRaises(ValueError):
            tape.Tape().randrange(0)


if __name__ == '__main__':
    unittest.main()
