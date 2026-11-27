"""Pure finite bridge checks; no SQL registration or native acceptance."""
from copy import deepcopy
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from v5_server.business import h09_pinball as engine
from v5_server.business import h09_pinball_projector as mode
from v5_server.business import h09_pinball_rules as rules
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec

NOW = 1800000000
SAVE = '11111111-1111-4111-8111-111111111111'


class PinballProjectionTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(Path('v5_server/artifacts/app307-resource321-static/schema.json').read_bytes(), SCHEMA_SHA256)

    def setUp(self):
        self.values = {0: {'fresh_policy_version': 10},
            -89: {'version': 1, 'save_id': SAVE, 'legacy_task_progress': {}}}
        self.own = {'hero_info_list': []}
        self.balances, self.sources = {2: 50}, {2: 15009}
        self.projector = mode.Projector(self.values)

    def apply(self, action, body):
        before = deepcopy((self.own, self.balances, self.sources, self.values))
        tx = mode.make_intent(self.projector, action, body, NOW, self.values)
        expected, balances, sources = self.projector.preview(
            tx, self.own, self.values, self.balances, self.sources)
        self.assertEqual((balances, sources), (self.balances, self.sources))
        self.assertEqual(self.projector.apply(tx, self.own, self.values, self.balances, self.sources), [])
        self.assertEqual(self.projector.__dict__, expected.__dict__)
        self.assertEqual((self.own, self.balances, self.sources, self.values), before)
        dto = self.projector.private_response_dto()
        self.assertEqual(set(dto), {'state', 'effects', 'changed'})
        self.assertEqual(dto['effects']['items'], [])
        self.assertTrue(all(note['cmd'] == 89401 for note in dto['effects']['notifications']))
        self.assertFalse(any('task' in key for key in dto['effects']))
        for note in dto['effects']['notifications']:
            self.codec.decode(note['schema'], self.codec.encode(note['schema'], note['body']))
        ack = dto['effects']['ack']
        if ack is not None:
            self.codec.decode(ack['schema'], self.codec.encode(ack['schema'], ack['body']))
        return tx

    def finish(self, stage, *, score=0, harm=0):
        return self.apply('finish', {'stage_id': stage, 'score': score, 'harm': harm})

    def test_fresh_and_real_legacy_omitted_repeated_fields_remain_readonly(self):
        state = self.projector.current(self.values, NOW)
        self.assertTrue(state['statistics_known'])
        self.assertIsNone(self.projector._state)
        # Actual formal seed has exactly these two scalar fields.
        raw = {'hai_la_level': 1, 'challenge_score': 0}
        values = {-89: self.values[-89], 89401: deepcopy(raw)}
        inherited = mode.Projector(values)
        before = deepcopy(inherited.__dict__)
        view = inherited.current(values, NOW)
        self.assertFalse(view['statistics_known'])
        self.assertEqual(view['cleared_stage_list'], [])
        self.assertEqual(inherited.render_into({})[89401], raw)
        self.assertEqual(inherited.__dict__, before)
        with self.assertRaises(ValueError):
            mode.Projector({})
        bad = mode.Projector({89401: {'hai_la_level': 7, 'challenge_score': 0}})
        with self.assertRaises(ValueError):
            bad.current(values, NOW)
        self.assertEqual(bad.render_into({})[89401], {'hai_la_level': 7, 'challenge_score': 0})

    def test_same_payload_new_performances_add_and_stale_intent_rejects(self):
        tx = self.finish(40601, harm=1000)
        before = deepcopy(self.projector.__dict__)
        with self.assertRaises(ValueError):
            self.projector.apply(tx, self.own, self.values, self.balances, self.sources)
        self.assertEqual(self.projector.__dict__, before)
        self.finish(40601, harm=1000)
        state = self.projector.private_state_dto()
        self.assertEqual((state['story_harm'], state['revision'], state['performance_sequence']), (2000, 2, 2))
        self.assertEqual(state['cleared_stage_list'], [40601])

    def test_natural_stage_boss_and_challenge_bridge_never_grants_task_or_wallet(self):
        for stage in range(40601, 40613):
            if stage == 40605:
                before = deepcopy(self.projector.__dict__)
                with self.assertRaises(ValueError):
                    self.finish(stage)
                self.assertEqual(self.projector.__dict__, before)
                self.apply('boss_finish', {'stage_id': stage, 'barrier_id': 5300105,
                    'from_battle': True, 'win': True})
                self.assertIsNone(self.projector._effects['ack'])
            else:
                self.finish(stage, harm=10)
        self.finish(40650, score=7000, harm=999)
        self.finish(40650, score=6000, harm=999)
        state = self.projector.private_state_dto()
        self.assertEqual((state['challenge_score'], state['challenge_points'], state['story_harm']), (7000, 13000, 110))
        self.assertEqual(state['hai_la_level'], 13)
        active = [ident for ident in state['unlock_skill_list'] if rules.SKILLS[ident]['skill_type'] == 1][:2]
        self.apply('equip', {'activity_id': rules.ACTIVITY_ID, 'skill_list': active})
        self.assertEqual(self.projector._state['select_active_skills'], active)
        with self.assertRaises(ValueError):
            self.apply('equip', {'activity_id': rules.ACTIVITY_ID, 'skill_list': [40614]})
        self.apply('equip', {'activity_id': rules.ACTIVITY_ID, 'skill_list': []})
        self.assertEqual((self.balances, self.sources, self.own), ({2: 50}, {2: 15009}, {'hero_info_list': []}))

    def test_legacy_stat_lower_bounds_are_maxima_and_stay_unknown(self):
        harm_ids = [ident for ident, row in rules.TASKS.items() if row['condition'] == 392002]
        self.values[-89]['legacy_task_progress'] = {harm_ids[0]: 10, harm_ids[1]: 8}
        self.values.pop(0)
        self.values[89401] = {'hai_la_level': 1, 'challenge_score': 0}
        self.projector = mode.Projector(self.values)
        self.assertEqual(self.projector.current(self.values, NOW)['story_harm'], 10)
        self.finish(40601, harm=5)
        self.assertEqual(self.projector._state['story_harm'], 15)
        self.assertFalse(self.projector._state['statistics_known'])

    def test_context_body_and_identity_forgeries_are_atomic(self):
        tx = mode.make_intent(self.projector, 'finish', {'stage_id': 40601, 'score': 0, 'harm': 1}, NOW, self.values)
        for key in ('timestamp', 'body', 'uuid', 'hash', 'pin', 'unknown'):
            forged = deepcopy(tx)
            event = forged['request']['intent']
            if key == 'timestamp':
                forged['timestamp'] += 1
            elif key == 'body':
                event['body']['harm'] = True
            elif key == 'uuid':
                event['save_id'] = '22222222-2222-4222-8222-222222222222'
            elif key == 'hash':
                event['state_sha256'] = '0'*64
            elif key == 'pin':
                event['ruleset_sha256'] = '0'*64
            else:
                event['body']['extra'] = 1
            before = deepcopy((self.projector.__dict__, self.own, self.balances, self.sources))
            with self.assertRaises(ValueError):
                self.projector.apply(forged, self.own, self.values, self.balances, self.sources)
            self.assertEqual((self.projector.__dict__, self.own, self.balances, self.sources), before)
        for mutation in ('version', 'unknown_id', 'bool', 'extra'):
            values = deepcopy(self.values)
            if mutation == 'version': values[-89]['version'] = True
            elif mutation == 'unknown_id': values[-89]['legacy_task_progress'] = {999999: 1}
            elif mutation == 'bool': values[-89]['legacy_task_progress'] = {next(iter(rules.TASKS)): True}
            else: values[-89]['extra'] = 1
            with self.assertRaises(ValueError):
                self.projector.current(values, NOW)

    def test_basic_json_cold_state_is_closed_and_detached(self):
        self.finish(40601, harm=1)
        raw = json.dumps(self.projector.__dict__, allow_nan=False, separators=(',', ':'))
        self.assertLess(len(raw.encode('ascii')), 128*1024)
        loaded = mode.Projector.__new__(mode.Projector)
        loaded.__dict__.update(json.loads(raw))
        before = deepcopy(loaded.__dict__)
        with patch.object(engine, 'uuid4', side_effect=AssertionError('cold identity generation')):
            loaded.validate_current()
            self.assertEqual(loaded.current(self.values, NOW), self.projector._state)
            public = loaded.render_into({})
        public[89401]['stage_list'].append(40602)
        self.assertEqual(loaded.__dict__, before)
        loaded._state['extra'] = 1
        with self.assertRaises(ValueError): loaded.validate_current()
