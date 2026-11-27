"""Pure start/settle intents for the bounded RogueTeam run state.

All starts, snapshots, and reports here are isolated reducer fixtures.  They
exercise the current pure interfaces only; no RPC, SQL writer, or game client
is registered or exercised by this module.
"""
from contextlib import ExitStack, contextmanager
from copy import deepcopy
import random
import sqlite3
import time
import unittest
from unittest.mock import patch

from v5_server.business import h08_item_grants as item_grants
from v5_server.business import h09_rogueteam as engine
from v5_server.business import h09_rogueteam_intents as intents
from v5_server.business import h09_rogueteam_random as rogue_random
from v5_server.business import h09_rogueteam_run_state as run_state
from v5_server.business import h09_rogueteam_task_rules as task_rules
from v5_server.business import h09_rogueteam_trial_rules as trials


SAVE_ID = '11111111-1111-4abc-8def-111111111111'
NOW = 1_800_000_000
TRIALS = tuple(sorted(trials.TRIAL_STANDARD_TO_HERO.items()))


def _context(*, owned_hero_ids=(1001,), indexed_runs=(), task_rows=(), achievement_rows=(),
             item70=0, item71=0, indexed_points=()):
    return {
        'item70': item70,
        'item71': item71,
        'indexed_points': list(indexed_points),
        'owned_hero_ids': list(owned_hero_ids),
        'indexed_runs': list(indexed_runs),
        'task_rows': deepcopy(list(task_rows)),
        'achievement_rows': deepcopy(list(achievement_rows)),
    }


def _body(hero_id=None, temp_id=0, *, hp_ratio=4700):
    if hero_id is None:
        hero_id = trials.TRIAL_STANDARD_TO_HERO[TRIALS[0][0]]
        temp_id = TRIALS[0][0]
    return {
        'template_id': 100001,
        'difficult': 1,
        'hero_list': [{'hero_id': hero_id, 'temp_id': temp_id, 'hp_ratio': hp_ratio}],
        'affix_pool_id_list': [],
    }


@contextmanager
def _forbid_impure_replay():
    with ExitStack() as stack:
        stack.enter_context(patch.object(
            rogue_random, 'SystemRandom',
            side_effect=AssertionError('RNG forbidden during intent replay'),
        ))
        stack.enter_context(patch.object(
            random, 'SystemRandom',
            side_effect=AssertionError('SystemRandom forbidden during intent replay'),
        ))
        stack.enter_context(patch.object(
            random, 'randrange',
            side_effect=AssertionError('random.randrange forbidden during intent replay'),
        ))
        stack.enter_context(patch.object(
            sqlite3, 'connect',
            side_effect=AssertionError('SQL forbidden during intent replay'),
        ))
        stack.enter_context(patch.object(
            item_grants, 'grant_rewards',
            side_effect=AssertionError('wallet grant forbidden during intent replay'),
        ))
        stack.enter_context(patch.object(
            time, 'time',
            side_effect=AssertionError('wall clock forbidden during intent replay'),
        ))
        stack.enter_context(patch.object(
            time, 'monotonic',
            side_effect=AssertionError('monotonic clock forbidden during intent replay'),
        ))
        yield


def _prepare_start(state, context, *, body=None, now=NOW + 1, seed=20261114):
    return intents.prepare_intent(
        state,
        'start',
        _body() if body is None else body,
        now,
        context,
        rng=random.Random(seed),
    )


class RogueConfiguredRunActionTests(unittest.TestCase):
    def test_ordinary_and_all_four_exact_trial_references_start_without_grants(self):
        cases = [(1001, 0, [1001])] + [
            (hero_id, standard_id, [1001])
            for standard_id, hero_id in TRIALS
        ]
        for index, (hero_id, temp_id, owned) in enumerate(cases):
            with self.subTest(hero_id=hero_id, temp_id=temp_id):
                state = intents.fresh_state(SAVE_ID, NOW)
                context = _context(owned_hero_ids=owned)
                body = _body(hero_id, temp_id, hp_ratio=4700)
                before_state, before_context, before_body = (
                    deepcopy(state), deepcopy(context), deepcopy(body))

                event, started, effects = _prepare_start(
                    state, context, body=body, seed=20261114 + index)

                self.assertEqual((state, context, body),
                                 (before_state, before_context, before_body))
                self.assertEqual(state['version'], 1)
                self.assertEqual(started['version'], 2)
                self.assertEqual(started['metadata']['_next_run'], 2)
                self.assertEqual(started['metadata']['active']['run_id'], 1)
                self.assertIn('run_config', started['metadata']['active'])
                self.assertEqual(started['metadata']['active']['single_cast_max'], 0)
                self.assertEqual(started['metadata']['single_cast_max'], 0)
                self.assertEqual(started['metadata']['active']['heroes'], [
                    {'hero_id': hero_id, 'temp_id': temp_id, 'hp_ratio': 10000}])
                self.assertEqual(started['outside'], state['outside'])
                self.assertEqual(started['new_items'], [])
                self.assertIsNone(started['recent_report'])
                self.assertEqual(event['action'], 'start')
                self.assertEqual(event['body'], body)
                self.assertEqual(set(event), {
                    'policy', 'save_id', 'revision', 'state_sha256', 'context_sha256',
                    'timestamp', 'action', 'body', 'random_tape',
                    'after_sha256', 'effects_sha256',
                })
                self.assertGreater(len(event['random_tape']), 0)
                self.assertLessEqual(len(event['random_tape']), rogue_random.MAX_DRAWS)
                self.assertEqual(set(effects), {
                    'action', 'changed', 'costs', 'rewards', 'point_receipts',
                    'provider_commands', 'response', 'mode_frames', 'run_receipts',
                    'task_targets', 'achievement_targets',
                })
                self.assertTrue(effects['changed'])
                self.assertEqual(effects['costs'], [])
                self.assertEqual(effects['rewards'], [])
                self.assertEqual(effects['run_receipts'], [])
                self.assertEqual(effects['mode_frames'], engine.start_notifications(started['metadata']))
                self.assertEqual(event['after_sha256'], intents._canonical_sha256(started))
                self.assertEqual(event['effects_sha256'], intents._canonical_sha256(effects))

                with _forbid_impure_replay():
                    replayed, replayed_effects = intents.apply_intent(
                        deepcopy(state), deepcopy(event), deepcopy(context))
                self.assertEqual((replayed, replayed_effects), (started, effects))

    def test_v1_stats_are_adopted_only_when_explicit_start_mutates_to_v2(self):
        old = intents.fresh_state(SAVE_ID, NOW)
        task_rows = [{
            'id': task_rules._GOLD_TASK_IDS[0],
            'progress': 125,
            'complete_flag': 0,
            'expired_timestamp': 0,
        }]
        single_cast = task_rules._ACHIEVEMENTS[63016]
        achievement_rows = [{
            'id': 63016,
            'progress': single_cast['need'],
            'complete_flag': 0,
            'achieve_time': 0,
        }]
        context = _context(task_rows=task_rows, achievement_rows=achievement_rows)
        before = deepcopy(old)
        expected_stats = task_rules.adopt_stats(old['outside'], task_rows, achievement_rows)

        _event, started, _effects = _prepare_start(old, context)

        self.assertEqual(old, before)
        self.assertEqual(old['version'], 1)
        self.assertEqual(started['version'], 2)
        self.assertEqual(started['stats'], expected_stats)
        self.assertEqual(started['stats']['gold_acquired'], 125)
        self.assertEqual(started['metadata']['single_cast_max'], expected_stats['single_cast_max'])
        self.assertGreater(started['metadata']['single_cast_max'], 0)
        self.assertEqual(started['metadata']['active']['single_cast_max'], 0)
        self.assertIsNone(started['recent_report'])

    def test_exact_seven_field_context_body_and_ownership_guards_are_atomic(self):
        state = intents.fresh_state(SAVE_ID, NOW)
        body = _body(1001, 0)
        base_context = _context()
        state_before, body_before, context_before = (
            deepcopy(state), deepcopy(body), deepcopy(base_context))

        malformed_contexts = (
            dict(base_context, unexpected=1),
            {key: value for key, value in base_context.items() if key != 'indexed_runs'},
            dict(base_context, item70=True),
            dict(base_context, owned_hero_ids=[True]),
            dict(base_context, indexed_runs=[1, 1]),
            dict(base_context, indexed_points=(110101,)),
            dict(base_context, task_rows=[{'id': 1}]),
            dict(base_context, achievement_rows=[{'id': 63016, 'progress': 0,
                                                  'complete_flag': 0, 'achieve_time': 0,
                                                  'unknown': 1}]),
        )
        for malformed in malformed_contexts:
            with self.subTest(context=malformed), self.assertRaises(ValueError):
                _prepare_start(state, malformed, body=body)
            self.assertEqual((state, body), (state_before, body_before))

        for bad_body in (
            dict(body, extra=1),
            {key: value for key, value in body.items() if key != 'affix_pool_id_list'},
            _body(1049, 3061055),
            _body(999999, 0),
        ):
            body_snapshot = deepcopy(bad_body)
            with self.subTest(body=bad_body), self.assertRaises(ValueError):
                _prepare_start(state, base_context, body=bad_body)
            self.assertEqual((state, bad_body), (state_before, body_snapshot))

        unowned_context = _context(owned_hero_ids=[])
        unowned_snapshot = deepcopy(unowned_context)
        with self.assertRaises(ValueError):
            _prepare_start(state, unowned_context, body=body)
        self.assertEqual((state, unowned_context), (state_before, unowned_snapshot))

    def test_tampered_policy_before_context_domain_and_token_shapes_fail_without_mutation(self):
        state = intents.fresh_state(SAVE_ID, NOW)
        context = _context()
        event, _started, _effects = _prepare_start(state, context)
        snapshots = deepcopy((state, context, event))

        mutations = (
            ('policy', lambda ev, _ctx, _st: ev.__setitem__('policy', '0' * 64)),
            ('after-state digest', lambda ev, _ctx, _st: ev.__setitem__('after_sha256', '0' * 64)),
            ('effects digest', lambda ev, _ctx, _st: ev.__setitem__('effects_sha256', '0' * 64)),
            ('context digest', lambda _ev, ctx, _st: ctx['owned_hero_ids'].__setitem__(0, 1002)),
            ('domain digest', lambda ev, _ctx, _st: ev['random_tape'][0].__setitem__(0, '0' * 64)),
            ('missing token', lambda ev, _ctx, _st: ev['random_tape'].pop()),
            ('extra token', lambda ev, _ctx, _st: ev['random_tape'].append(
                deepcopy(ev['random_tape'][0]))),
            ('invalid token slot', lambda ev, _ctx, _st: ev['random_tape'][0].__setitem__(
                2, ev['random_tape'][0][1])),
            ('unknown body', lambda ev, _ctx, _st: ev['body'].__setitem__('unknown', 1)),
        )
        for label, mutate in mutations:
            bad_event, bad_context, bad_state = deepcopy(event), deepcopy(context), deepcopy(state)
            mutate(bad_event, bad_context, bad_state)
            local_before = deepcopy((bad_state, bad_context, bad_event))
            with self.subTest(label=label), self.assertRaises(ValueError):
                intents.apply_intent(bad_state, bad_event, bad_context)
            self.assertEqual((bad_state, bad_context, bad_event), local_before)

        changed_before = deepcopy(state)
        changed_before['outside']['points'] = 1
        changed_before_snapshot = deepcopy(changed_before)
        with self.assertRaisesRegex(ValueError, 'state-mismatch'):
            intents.apply_intent(changed_before, deepcopy(event), deepcopy(context))
        self.assertEqual(changed_before, changed_before_snapshot)
        self.assertEqual((state, context, event), snapshots)

    def test_valid_in_bounds_random_token_edit_is_rejected_as_event_tampering(self):
        """A prepared Tape's selected slot must be bound, not merely its domain."""
        state = intents.fresh_state(SAVE_ID, NOW)
        context = _context()
        event, _started, _effects = _prepare_start(state, context)
        altered = deepcopy(event)
        digest, limit, slot = altered['random_tape'][0]
        self.assertGreater(limit, 1)
        altered['random_tape'][0] = [digest, limit, (slot + 1) % limit]
        state_before, altered_before, context_before = (
            deepcopy(state), deepcopy(altered), deepcopy(context))

        with self.assertRaises(ValueError):
            intents.apply_intent(state, altered, context)

        self.assertEqual((state, altered, context),
                         (state_before, altered_before, context_before))

    def test_zero_room_settlement_indexed_repeat_and_monotonic_run_receipts(self):
        state = intents.fresh_state(SAVE_ID, NOW)
        context = _context()
        _start_event, first, start_effects = _prepare_start(state, context)
        self.assertEqual(first['metadata']['active']['run_id'], 1)
        self.assertTrue(start_effects['changed'])

        _settle_event, first_settled, first_effects = intents.prepare_intent(
            first, 'settle', {}, NOW + 2, context)
        first_recent = first_settled['recent_report']
        self.assertIsNone(first_settled['metadata']['active'])
        self.assertEqual(first_recent['run_id'], 1)
        self.assertEqual(first_recent['ending_id'], 4)
        self.assertIsNone(first_recent['victory_difficulty'])
        self.assertEqual(first_recent['point_delta'], 0)
        self.assertEqual(first_recent['items'], [])
        self.assertEqual(first_recent['report']['end_info_list'][-2:], [
            {'key': 100, 'value': 0}, {'key': 101, 'value': 0}])
        self.assertEqual(first_effects['rewards'], [])
        self.assertEqual(first_effects['run_receipts'], [first_recent])
        self.assertTrue(first_effects['changed'])
        self.assertEqual(first_settled['revision'], first['revision'] + 1)
        run_state.validate_state(first_settled)

        with self.assertRaisesRegex(ValueError, 'recent-report-not-indexed'):
            intents.prepare_intent(first_settled, 'settle', {}, NOW + 3, context)

        indexed_first = _context(indexed_runs=[1])
        indexed_first_snapshot = deepcopy(indexed_first)
        _duplicate_event, duplicate, duplicate_effects = intents.prepare_intent(
            first_settled, 'settle', {}, NOW + 3, indexed_first)
        self.assertEqual(duplicate, first_settled)
        self.assertEqual(indexed_first, indexed_first_snapshot)
        self.assertFalse(duplicate_effects['changed'])
        self.assertEqual(duplicate['revision'], first_settled['revision'])
        self.assertEqual(duplicate['last_time'], first_settled['last_time'])
        self.assertEqual(duplicate_effects['costs'], [])
        self.assertEqual(duplicate_effects['rewards'], [])
        self.assertEqual(duplicate_effects['run_receipts'], [])
        self.assertEqual(duplicate_effects['task_targets'], {})
        self.assertEqual(duplicate_effects['achievement_targets'], {})
        self.assertEqual(indexed_first['item70'], context['item70'])
        self.assertEqual(indexed_first['item71'], context['item71'])

        _second_start_event, second, _second_start_effects = _prepare_start(
            first_settled, indexed_first, body=_body(*TRIALS[1][::-1]),
            now=NOW + 4, seed=20261115)
        self.assertEqual(second['metadata']['_next_run'], 3)
        self.assertEqual(second['metadata']['active']['run_id'], 2)
        self.assertEqual(second['recent_report'], first_recent)
        run_state.validate_state(second)

        indexed_both = _context(indexed_runs=[1, 2])
        with self.assertRaisesRegex(ValueError, 'run-already-indexed'):
            intents.prepare_intent(second, 'settle', {}, NOW + 5, indexed_both)

        _second_settle_event, second_settled, second_effects = intents.prepare_intent(
            second, 'settle', {}, NOW + 5, indexed_first)
        self.assertEqual(second_settled['recent_report']['run_id'], 2)
        self.assertEqual(second_settled['recent_report']['items'], [])
        self.assertEqual(second_effects['run_receipts'][0]['run_id'], 2)
        self.assertNotEqual(run_state.receipt_key(SAVE_ID, 1),
                            run_state.receipt_key(SAVE_ID, 2))
        run_state.validate_state(second_settled)


if __name__ == '__main__':
    unittest.main()
