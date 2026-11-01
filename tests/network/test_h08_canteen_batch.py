"""Synthetic batch dispatch replay; this is not captured native success evidence."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests/network')]
from test_h08_canteen_dispatch import setup, fixture
from v5_server.business import h08_canteen_claim as canteen


def batch(entries):
    return {'architecture_id': 4, 'entrust_list': entries}


def entry(pos, heroes, duration=480):
    return {'pos': pos, 'hero_list': heroes, 'duration': duration}


class BatchTests(unittest.TestCase):
    def test_atomic_multi_slot_and_failure(self):
        values, own, balances, sources = setup()
        slots = values[58001]['canteens'][0]['entrust']
        ids = [slots[0]['hero_list'][0], slots[1]['hero_list'][0]]
        for slot in slots[:2]:
            slot.update(start_time=0, hero_list=[])
        now = fixture.FIXTURE['claim_timestamp']
        projector = canteen.Projector(values)
        request = batch([entry(1, [ids[0]]), entry(2, [ids[1]])])
        txn = canteen.batch_transaction(request, now)
        snapshot = deepcopy((projector.__dict__, balances, sources, values))
        invalid = deepcopy(values)
        next(h for h in invalid[58001]['backhome_hero'] if h['hero_id'] == ids[1])['fatigue'] = 119
        with self.assertRaisesRegex(ValueError, 'fatigue-insufficient'):
            projector.apply(txn, own, invalid, balances, sources)
        self.assertEqual((projector.__dict__, balances, sources, values), snapshot)
        projector.apply(txn, own, values, balances, sources)
        self.assertEqual(len(projector._notifications), 1)
        self.assertEqual(projector._notifications[0][0], 58027)
        rendered = projector.render_into(deepcopy(values))
        for slot in rendered[58001]['canteens'][0]['entrust'][:2]:
            self.assertEqual(slot['start_time'], now)
        fatigue = {h['hero_id']: h['fatigue'] for h in rendered[58001]['backhome_hero']}
        self.assertEqual([fatigue[h] for h in ids], [20, 20])
        before = deepcopy((projector.__dict__, balances, sources))
        with self.assertRaisesRegex(ValueError, 'not-idle'):
            projector.apply(txn, own, values, balances, sources)
        self.assertEqual((projector.__dict__, balances, sources), before)
        for pos in (1, 2):
            cancel = canteen.transaction({'architecture_id': 4, 'pos': pos}, now + 1)
            projector.apply(cancel, own, values, balances, sources)
        fatigue = {h['hero_id']: h['fatigue'] for h in projector.render_into(deepcopy(values))[58001]['backhome_hero']}
        self.assertEqual([fatigue[h] for h in ids], [140, 140])

    def test_shape_and_overlap_rejection(self):
        now = fixture.FIXTURE['claim_timestamp']
        for bad in ([], [entry(1, [1148]), entry(1, [1094])],
                    [entry(1, [1148]), entry(2, [1148])],
                    [entry(1, [])], [entry(1, [1148], 999)],
                    [{'pos': 1}], [entry(i, [1148 + i]) for i in range(1, 6)]):
            self.assertIsNone(canteen.batch_transaction(batch(bad), now))
        values, own, balances, sources = setup()
        slots = values[58001]['canteens'][0]['entrust']
        slots[0].update(start_time=0, hero_list=[])
        occupied = slots[1]['hero_list'][0]
        tx = canteen.batch_transaction(batch([entry(1, [occupied])]), now)
        with self.assertRaisesRegex(ValueError, 'hero-occupied'):
            canteen.Projector(values).apply(tx, own, values, balances, sources)

    def test_claim_then_batch_and_cold_replay(self):
        values, own, initial, sources = setup()
        slots = values[58001]['canteens'][0]['entrust']
        ids = [slots[0]['hero_list'][0], slots[1]['hero_list'][0]]
        now = fixture.FIXTURE['claim_timestamp']
        claim = fixture.transaction_for([1, 2])
        dispatch = canteen.batch_transaction(batch([entry(1, [ids[0]]), entry(2, [ids[1]])]), now + 1)
        def replay():
            balances, namespace = deepcopy(initial), deepcopy(sources)
            projector = canteen.Projector(values)
            projector.apply(claim, own, values, balances, namespace)
            projector.apply(dispatch, own, values, balances, namespace)
            return projector.render_into(deepcopy(values)), balances, namespace, projector._reserves
        first, second = replay(), replay()
        self.assertEqual(first, second)
        self.assertEqual(len(first[3]), 2)


if __name__ == '__main__':
    unittest.main()
