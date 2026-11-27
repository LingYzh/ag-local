from copy import deepcopy
import json
import unittest

from v5_server.business import h09_rogueteam_outside as outside
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec
from pathlib import Path

SAVE_ID = '11111111-1111-4111-8111-111111111111'


class RogueOutsideTests(unittest.TestCase):
    def test_gray_and_viewed_slots_are_never_acquisition_or_history(self):
        state = outside.fresh_outside(SAVE_ID)
        incoming = {'unlock_collection': [1310001], 'view_collection': [1310001]}
        rendered = outside.render_outside(state, incoming)
        self.assertEqual(set(rendered['unlock_collection']), outside.RELIC_IDS)
        self.assertEqual(rendered['view_collection'], [1310001])
        self.assertEqual(rendered['collection_list'], [])
        self.assertEqual((state['collections'], state['difficulty_clears'], state['ending_clears']), ({}, {}, {}))
        self.assertEqual(outside.adopt_outside(SAVE_ID, rendered,
                         outside.render_points(state)), state)
        # View changes belong to the incoming sole owner, never cached in DTO.
        next_view = outside.render_outside(state, {'view_collection': [1310002]})
        self.assertEqual(next_view['view_collection'], [1310002])
        self.assertNotIn('view_collection', state)

    def test_collection_type_namespace_and_event_vs_real_item_unlocks(self):
        state = outside.fresh_outside(SAVE_ID)
        program = min(outside.COLLECTION_IDS[1])
        event = min(outside.ILLUSTRATED_EVENT_IDS)
        after, additions = outside.collect(state, [program, 1310001, 1200001], [event])
        self.assertEqual(after['collections'], {
            '1': [program], '2': [event], '3': [1310001], '4': [1200001]})
        self.assertEqual(additions, [program, 1310001, 1200001])
        duplicate, additions = outside.collect(after, [program, 1310001], [event])
        self.assertEqual(duplicate, after)
        self.assertEqual(additions, [])
        wire = outside.render_outside(after, None)
        self.assertNotIn(event, wire['unlock_collection'])
        self.assertEqual(state['collections'], {})
        with self.assertRaisesRegex(ValueError, 'item-fact-invalid'):
            outside.collect(after, [1])
        with self.assertRaisesRegex(ValueError, 'event-fact-invalid'):
            outside.collect(after, [], [True])

    def test_clear_counts_and_points_are_distinct_and_failure_does_not_clear(self):
        state = outside.fresh_outside(SAVE_ID)
        failure = outside.record_settlement(state, 1000)
        self.assertEqual(failure['points'], 1000)
        self.assertEqual((failure['difficulty_clears'], failure['ending_clears']), ({}, {}))
        self.assertEqual(outside.maximum_difficulty(failure), 1)
        victory = outside.record_settlement(failure, 6500, victory_difficulty=1, ending_id=2)
        self.assertEqual((victory['points'], victory['difficulty_clears'], victory['ending_clears']),
                         (7500, {'1': 1}, {'2': 1}))
        self.assertEqual(victory['collections']['5'], [2])
        self.assertEqual(outside.maximum_difficulty(victory), 2)
        self.assertNotIn(2, outside.render_outside(victory, None)['unlock_collection'])
        for difficulty, ending in ((1, 4), (1, 5), (True, 1), (1, None)):
            with self.assertRaisesRegex(ValueError, 'victory-invalid'):
                outside.record_settlement(state, 1, victory_difficulty=difficulty, ending_id=ending)
        self.assertEqual(state, outside.fresh_outside(SAVE_ID))

    def test_only_native_49_illustrated_roots_create_new_collection_facts(self):
        self.assertEqual(len(outside.ILLUSTRATED_EVENT_IDS), 49)
        self.assertIn(10000, outside.ILLUSTRATED_EVENT_IDS)
        self.assertIn(10011, outside.COLLECTION_IDS[2])
        self.assertNotIn(10011, outside.ILLUSTRATED_EVENT_IDS)
        state = outside.fresh_outside(SAVE_ID)
        before = deepcopy(state)
        with self.assertRaisesRegex(ValueError, 'event-fact-invalid'):
            outside.collect(state, [], [10010, 10011])
        self.assertEqual(state, before)
        actual, _ = outside.collect(state, [], sorted(outside.ILLUSTRATED_EVENT_IDS))
        self.assertEqual(len(actual['collections']['2']), 49)
        # A known legacy child stays readable, without creating new root progress.
        raw = {'template_id': 100001, 'difficult': 0, 'last_id': 0,
               'collection_list': [{'type': 2, 'item_list': [10011]}]}
        legacy = outside.adopt_outside(SAVE_ID, raw, {'template_id': 100001, 'point': 0})
        self.assertEqual(legacy['collections']['2'], [10011])
        self.assertEqual(set(legacy['collections']['2']) & outside.ILLUSTRATED_EVENT_IDS, set())

    def test_adoption_missing_repeated_codec_cold_and_actual_claim_flags(self):
        raw = {'template_id': 100001, 'difficult': 2, 'last_id': 5,
               'his_difficult': [{'key': 1, 'value': 7}]}
        points = {'template_id': 100001, 'point': 17000, 'reward_list': [110101, 110102]}
        state = outside.adopt_outside(SAVE_ID, raw, points)
        self.assertTrue(state['legacy_active'])
        self.assertEqual((state['difficulty_clears'], state['points'], state['point_claims']),
                         ({'1': 7}, 17000, [110101, 110102]))
        outside.validate_outside(json.loads(json.dumps(state)))
        codec = Codec(Path('v5_server/artifacts/app307-resource321-static/schema.json').read_bytes(), SCHEMA_SHA256)
        for command, provider in ((88305, outside.render_outside(state, raw)),
                                  (88309, outside.render_points(state))):
            codec.decode(f'p88_pb.sc_{command}', codec.encode(f'p88_pb.sc_{command}', provider))

    def test_opaque_or_malformed_legacy_is_not_rewritten_into_fresh_progress(self):
        raw = {'template_id': 100001, 'difficult': 0, 'last_id': 0}
        points = {'template_id': 100001, 'point': 0}
        for field, value in (('unexpected', 1), ('tree_list', [99999]),
                             ('view_collection', None), ('unlock_collection', [1]),
                             ('collection_list', [{'type': 4, 'item_list': [1310001]}]),
                             ('his_avg', [{'key': 1, 'value': True}])):
            candidate = deepcopy(raw)
            candidate[field] = value
            snapshot = deepcopy(candidate)
            with self.assertRaises(ValueError):
                outside.adopt_outside(SAVE_ID, candidate, points)
            self.assertEqual(candidate, snapshot)
        with self.assertRaises(ValueError):
            outside.adopt_outside(SAVE_ID, raw, {})

    def test_counter_overflow_or_bad_dto_fails_without_changes(self):
        state = outside.fresh_outside(SAVE_ID)
        state['points'] = 0xffffffff
        before = deepcopy(state)
        with self.assertRaisesRegex(ValueError, 'point-overflow'):
            outside.record_settlement(state, 1)
        self.assertEqual(state, before)
        state['points'] = 0
        state['difficulty_clears'] = {'1': 0xffffffff}
        before = deepcopy(state)
        with self.assertRaisesRegex(ValueError, 'history-overflow'):
            outside.record_settlement(state, 1, victory_difficulty=1, ending_id=1)
        self.assertEqual(state, before)
        for field, value in (('collections', {'1': 7}), ('collections', {1: []}),
                             ('ending_clears', {'1': -1}), ('point_claims', [True])):
            bad = outside.fresh_outside(SAVE_ID)
            bad[field] = value
            with self.assertRaises(ValueError):
                outside.validate_outside(bad)


if __name__ == '__main__':
    unittest.main()
