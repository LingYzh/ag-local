from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business.h07_gear_rpc import ReplayCheckpoint


class ReplayCheckpointTests(unittest.TestCase):
    def test_only_exact_typed_prefix_and_context_can_be_reused(self):
        checkpoint = ReplayCheckpoint()
        context = {'balance': 1, 'settings': {'enabled': True}}
        ledger = [{'kind': 'fixture', 'timestamp': 1, 'target_id': 1}]
        state = {'own': {'rows': [{'id': 1}]}}
        checkpoint.remember(context, ledger, state)
        self.assertEqual(checkpoint.restore(deepcopy(context), deepcopy(ledger), 2), (state, 1))
        # Python equality equates bool/int and int/float. They must not bypass
        # the strict validation that would have run without a checkpoint.
        for bad in (True, 1.0):
            modified = deepcopy(ledger)
            modified[0]['target_id'] = bad
            self.assertIsNone(checkpoint.restore(context, modified, 2))
        modified_context = dict(context, balance=True)
        self.assertIsNone(checkpoint.restore(modified_context, ledger, 2))
        self.assertIsNone(checkpoint.restore(context, ledger, 0))
        self.assertIsNone(checkpoint.restore(context, [], 2))

    def test_input_and_return_mutations_do_not_change_checkpoint(self):
        checkpoint = ReplayCheckpoint()
        context = {'balance': 5}
        ledger = [{'kind': 'fixture', 'timestamp': 2}]
        state = {'own': {'value': 9}}
        checkpoint.remember(context, ledger, state)
        state['own']['value'] = 100
        ledger[0]['timestamp'] = 100
        expected_ledger = [{'kind': 'fixture', 'timestamp': 2}]
        restored, _ = checkpoint.restore(context, expected_ledger, 3)
        self.assertEqual(restored['own']['value'], 9)
        restored['own']['value'] = 200
        again, _ = checkpoint.restore(context, expected_ledger, 3)
        self.assertEqual(again['own']['value'], 9)
        self.assertIsNone(ReplayCheckpoint().restore(context, expected_ledger, 3))

    def test_committed_and_candidate_prefixes_coexist_and_longest_valid_wins(self):
        checkpoint = ReplayCheckpoint()
        context = {"settings": {"poster": 7}, "values": {14009: {"owned": [1]}}}
        committed = [
            {"kind": "touch", "target_id": 1, "timestamp": 10},
        ]
        candidate = committed + [
            {"kind": "touch", "target_id": 2, "timestamp": 11},
        ]
        checkpoint.remember(context, committed, {"state": "committed"})
        checkpoint.remember(context, candidate, {"state": "candidate"})

        for _ in range(5):
            state, offset = checkpoint.restore(context, committed, 20)
            self.assertEqual((state, offset), ({"state": "committed"}, 1))
            state, offset = checkpoint.restore(context, candidate, 20)
            self.assertEqual((state, offset), ({"state": "candidate"}, 2))
        self.assertLessEqual(len(checkpoint._entries), checkpoint._MAX_ENTRIES)

        # A candidate whose final timestamp is in the future cannot hide the
        # shorter committed checkpoint for a request with an earlier clock.
        state, offset = checkpoint.restore(context, candidate, 10)
        self.assertEqual((state, offset), ({"state": "committed"}, 1))

    def test_branch_entries_do_not_cross_context_or_divergent_prefixes(self):
        checkpoint = ReplayCheckpoint()
        ledger = [{"kind": "touch", "target_id": 1, "timestamp": 10}]
        checkpoint.remember({"poster": 7}, ledger, {"state": "poster-7"})
        checkpoint.remember({"poster": 8}, ledger, {"state": "poster-8"})
        self.assertEqual(
            checkpoint.restore({"poster": 7}, ledger, 20),
            ({"state": "poster-7"}, 1),
        )
        self.assertEqual(
            checkpoint.restore({"poster": 8}, ledger, 20),
            ({"state": "poster-8"}, 1),
        )
        divergent = [{"kind": "touch", "target_id": 2, "timestamp": 10}]
        self.assertIsNone(checkpoint.restore({"poster": 7}, divergent, 20))


if __name__ == '__main__':
    unittest.main()
