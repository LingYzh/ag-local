"""Threshold mechanism candidate exhaustion and local no-more-grants contract."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import unittest

from v5_server.business import h09_rogueteam as rogue
from v5_server.business import h09_rogueteam_pool301 as p301
from v5_server.network.codec import Codec


_MECHANISMS = (1200001, 1200002, 1200003, 1200004)
_SCHEMA_PATH = Path('v5_server/artifacts/app307-resource321-static/schema.json')


def _load_codec():
    raw = _SCHEMA_PATH.read_bytes()
    return Codec(raw, hashlib.sha256(raw).hexdigest())


def _new_state():
    floor = rogue.floor_intent(1, (
        [dict(node_type=1, param=4101101), dict(node_type=1, param=4101102)] +
        [dict(node_type=2, param=4101201), dict(node_type=2, param=4101202), dict(node_type=2, param=4101203)] +
        [dict(node_type=6, param=50010), dict(node_type=9, param=40010)] +
        [dict(node_type=7, param=10040), dict(node_type=7, param=10010), dict(node_type=1, param=4101103)] +
        [dict(node_type=9, param=40010), dict(node_type=2, param=4101204)] +
        [dict(node_type=5, param=0), dict(node_type=3, param=4101301)]
    ))
    metadata = {'_next_run': 1, 'active': None, 'unlocked_tech': [], 'single_cast_max': 0}
    started = rogue.start_default_run(
        metadata, '11111111-1111-4111-8111-111111111111',
        [{'hero_id': 1049, 'temp_id': 0}], {1049}, floor, started_at=1800000000)
    return started['active']


def _state_with_owned_mechanisms(owned_count):
    """Build a documented pure active-state fixture with consistent mechanism rows/attrs."""
    state = _new_state()
    contributions = {
        1200001: {'25': 1},
        1200002: {'27': 1},
        1200003: {'15': 20, '16': 20, '17': 20},
        1200004: {},
    }
    state['other_items'] = list(_MECHANISMS[:owned_count])
    for acquisition, item_id in enumerate(state['other_items'], 1):
        contribution = contributions[item_id]
        missing = [key for key in contribution if int(key) not in state['attrs']]
        state['mechanisms'][str(item_id)] = {
            'acquisition': acquisition,
            'remaining': 2 if item_id == 1200003 else 1,
            'contribution': dict(contribution),
            'missing': missing,
        }
        for key, amount in contribution.items():
            attr = int(key)
            state['attrs'][attr] = state['attrs'].get(attr, 0) + amount
    state['next_mechanism'] = owned_count + 1
    state['node_id'] = 102
    next(node for node in state['nodes'] if node['node_id'] == 102)['state'] = 1
    state['attrs'][1] = 90
    state['mech_total'] = 90
    if not rogue._basic_state_valid(state):
        raise AssertionError('pure mechanism fixture is not a valid basic run state')
    return state


def _cold_roundtrip(state):
    loaded = json.loads(json.dumps(state, ensure_ascii=True, allow_nan=False, separators=(',', ':')))
    loaded['attrs'] = {int(key): value for key, value in loaded['attrs'].items()}
    return loaded


class RogueMechanismExhaustionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = _load_codec()

    def _preflight(self, frames):
        encoded = rogue.preflight_frames(self.codec, frames, 1)
        self.assertEqual(len(encoded), len(frames))
        return encoded

    def test_pending_candidate_count_tracks_one_two_and_three_unowned_mechanisms(self):
        for unowned_count in (1, 2, 3):
            with self.subTest(unowned_count=unowned_count):
                state = _state_with_owned_mechanisms(4 - unowned_count)
                choices = [item for item in _MECHANISMS if item not in state['other_items']][:3]
                collection = frozenset(set(state['other_items']) | {choices[-1]})
                pending = rogue.prepare_threshold_mechanism(state, 10, choices, collection)
                payload = pending['pending']['payload']
                self.assertEqual(payload['candidates'], choices)
                self.assertEqual(len(payload['candidates']), unowned_count)
                self.assertEqual(payload['new_flags'], [int(item not in collection) for item in choices])
                self.assertTrue(set(payload['candidates']).isdisjoint(state['other_items']))
                self.assertEqual(len(set(payload['candidates'])), unowned_count)

                live_frames = rogue.initialization_notifications({'active': pending})
                self._preflight(live_frames)
                cold_frames = rogue.initialization_notifications({'active': _cold_roundtrip(pending)})
                self.assertEqual(cold_frames, live_frames)
                self._preflight(cold_frames)

    def test_forged_candidates_flags_and_empty_choices_fail_without_mutation(self):
        state = _state_with_owned_mechanisms(1)
        before = deepcopy(state)
        invalid_choices = (
            [],
            [1200001, 1200002, 1200003],  # locally owned candidate
            [1200002, 1200002, 1200004],  # replacement / duplicate
            [True, 1200003, 1200004],
        )
        for choices in invalid_choices:
            with self.subTest(choices=choices), self.assertRaises(ValueError):
                rogue.prepare_threshold_mechanism(state, 10, choices, frozenset(state['other_items']))
            self.assertEqual(state, before)

        for empty_choices in (None, []):
            with self.subTest(empty_choices=empty_choices), self.assertRaises(ValueError):
                rogue._finish_or_queue_threshold(state, 10, empty_choices, frozenset(state['other_items']))
            self.assertEqual(state, before)

        valid = rogue.prepare_threshold_mechanism(
            state, 10, [1200002, 1200003, 1200004], frozenset(state['other_items']))
        forged_payloads = []
        for transform in (
            lambda payload: payload.update(candidates=[1200002, 1200003]),
            lambda payload: payload.update(candidates=[1200001, 1200003, 1200004]),
            lambda payload: payload.update(candidates=[1200002, 1200002, 1200004]),
            lambda payload: payload.update(new_flags=[0, True, 1]),
            lambda payload: payload.update(step_gain=True),
            lambda payload: payload.update(extra=False),
        ):
            forged = deepcopy(valid)
            transform(forged['pending']['payload'])
            forged_payloads.append(forged)
        for forged in forged_payloads:
            before = deepcopy(forged)
            with self.subTest(payload=forged['pending']['payload']), self.assertRaises(ValueError):
                rogue.initialization_notifications({'active': forged})
            self.assertEqual(forged, before)

        exhausted = _state_with_owned_mechanisms(4)
        exhausted['attrs'][1] = 90
        for invalid in (True, False, (), (1200001,), [1200001], 'none'):
            broken = deepcopy(exhausted)
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                rogue._finish_or_queue_threshold(broken, 10, invalid, frozenset(broken['other_items']))
            self.assertEqual(broken, exhausted)

    def test_fourth_mechanism_is_last_claim_then_exhaustion_finishes_periodic_room_once(self):
        state = _state_with_owned_mechanisms(3)
        # Exercise the real mechanism claim boundary for the final locally available ID.
        state['node_id'] = 401
        next(node for node in state['nodes'] if node['node_id'] == 401)['state'] = 1
        state['attrs'][1] = 90
        state['next_pending_revision'] = 1
        pending = rogue.prepare_threshold_mechanism(state, 10, [1200004], frozenset(state['other_items']))
        claimed, effect, claim_frames = rogue.claim_threshold_mechanism(
            pending, pending['pending']['revision'], 1200004, frozenset(state['other_items']))
        self.assertEqual(effect['collection_add'], 1200004)
        self.assertIn(1200004, claimed['other_items'])
        self.assertIsNone(claimed['pending'])
        self._preflight(claim_frames)

        # Test the existing every-third-room upgrade exactly on its trigger boundary.
        treasure_id = 1410101
        self.assertIn(treasure_id, p301.upgradeable_treasure_ids([{'id': treasure_id, 'rare': 1}]))
        claimed['treasures'] = [{'id': treasure_id, 'rare': rogue._treasure_rarity(treasure_id)}]
        p301.apply_relic_acquisition(claimed, 1310022, frozenset(claimed['other_items']))
        runtime = p301.ensure_runtime(claimed)
        runtime['counters']['13100222']['moment_time'] = 2
        p301.sync_effects(claimed)

        # A pure local room fixture marks this as the last unfinished room on the floor.
        claimed['node_id'] = 502
        for node in claimed['nodes']:
            node['state'] = 3
        target = next(node for node in claimed['nodes'] if node['node_id'] == 502)
        target['node_type'], target['param'], target['state'] = 9, 40010, 1
        claimed['attrs'][1] = 90
        before_items = list(claimed['other_items'])
        before_total = claimed['mech_total']
        collection = frozenset(claimed['other_items'])
        finished, finish_effect, finish_frames = rogue.finish_surprise_room(
            claimed, 10, mechanism_choices=None, collection=collection,
            prior_owned=set(claimed['other_items']), finish_intent={'upgrade_target': treasure_id})

        self.assertIsNone(finished['pending'])
        self.assertEqual(finished['attrs'][1], 0)  # exactly one threshold is consumed
        self.assertEqual(finished['mech_total'], before_total + 10)
        self.assertEqual(finished['room_passed_count'], claimed['room_passed_count'] + 1)
        self.assertEqual(finished['other_items'], before_items)  # no replacement or extra mechanism grant
        self.assertEqual(finished['next_mechanism'], claimed['next_mechanism'])
        self.assertEqual(finished['treasures'], [{'id': treasure_id, 'rare': 2}])
        self.assertEqual(finish_effect, {'collection_adds': [], 'requires_outside_frame': False})
        self.assertIn((88221, {'sign': 1}), finish_frames)
        self._preflight(finish_frames)
        self.assertEqual(
            rogue.initialization_notifications({'active': _cold_roundtrip(finished)}),
            rogue.initialization_notifications({'active': finished}),
        )


if __name__ == '__main__':
    unittest.main()
