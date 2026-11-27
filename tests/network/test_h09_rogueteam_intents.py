from contextlib import ExitStack, contextmanager
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import random
import sqlite3
import time
import unittest
from unittest.mock import patch

from v5_server.business import h08_item_grants as item_grants
from v5_server.business import h09_rogueteam_intents as intents
from v5_server.business import h09_rogueteam_outside as outside
from v5_server.business import h09_rogueteam_point_rules as point_rules
from v5_server.business import h09_rogueteam_progression as progression
from v5_server.business import h09_rogueteam_random as rogue_random

SAVE_ID = '11111111-1111-4abc-8def-111111111111'
OTHER_SAVE_ID = '22222222-2222-4abc-8def-222222222222'
NOW = 1_800_000_000
LEGACY_NINE = list(range(110101, 110110))
REMAINING_FIFTY_ONE = list(range(110110, 110161))


def _canonical_sha256(document):
    payload = json.dumps(
        document,
        sort_keys=True,
        separators=(',', ':'),
        ensure_ascii=True,
        allow_nan=False,
    )
    return sha256(payload.encode('ascii')).hexdigest()


def _context(*, item70=0, item71=0, indexed_points=None):
    return {
        'item70': item70,
        'item71': item71,
        'indexed_points': [] if indexed_points is None else list(indexed_points),
    }


@contextmanager
def _forbid_io_clock_wallet_and_rng():
    with ExitStack() as stack:
        stack.enter_context(patch.object(
            rogue_random, 'SystemRandom',
            side_effect=AssertionError('RNG forbidden in pure intent layer'),
        ))
        stack.enter_context(patch.object(
            random, 'SystemRandom',
            side_effect=AssertionError('SystemRandom forbidden'),
        ))
        stack.enter_context(patch.object(
            random, 'randrange',
            side_effect=AssertionError('random.randrange forbidden'),
        ))
        stack.enter_context(patch.object(
            sqlite3, 'connect',
            side_effect=AssertionError('SQL forbidden in pure intent layer'),
        ))
        stack.enter_context(patch.object(
            item_grants, 'grant_rewards',
            side_effect=AssertionError('wallet/profile grant forbidden in pure intent layer'),
        ))
        stack.enter_context(patch.object(
            time, 'time',
            side_effect=AssertionError('wall clock forbidden in pure intent layer'),
        ))
        stack.enter_context(patch.object(
            time, 'monotonic',
            side_effect=AssertionError('monotonic clock forbidden in pure intent layer'),
        ))
        stack.enter_context(patch(
            'builtins.open',
            side_effect=AssertionError('file open forbidden in pure intent layer'),
        ))
        stack.enter_context(patch.object(
            Path, 'open',
            side_effect=AssertionError('Path.open forbidden in pure intent layer'),
        ))
        yield


class RogueTeamIntentsTests(unittest.TestCase):
    def _fresh(self, save_id=SAVE_ID, now=NOW):
        with _forbid_io_clock_wallet_and_rng():
            return intents.fresh_state(save_id, now)

    def _adopt(self, save_id, outside88305, points88309, now=NOW):
        with _forbid_io_clock_wallet_and_rng():
            return intents.adopt_state(save_id, outside88305, points88309, now)

    def _prepare(self, state, action, body, now, context):
        with _forbid_io_clock_wallet_and_rng():
            return intents.prepare_intent(state, action, body, now, context)

    def _apply(self, state, event, context):
        with _forbid_io_clock_wallet_and_rng():
            return intents.apply_intent(state, event, context)

    def _validate(self, state):
        with _forbid_io_clock_wallet_and_rng():
            return intents.validate_state(state)

    def test_rules_document_binds_upstream_rules_and_policy_is_content_hash(self):
        file_sha = sha256(Path(intents.__file__).read_bytes()).hexdigest()
        self.assertEqual(intents.RULES_SHA256, _canonical_sha256(intents.RULES_DOCUMENT))
        self.assertNotEqual(intents.RULES_SHA256, file_sha)
        self.assertEqual(intents.RULES_DOCUMENT['outside_rules_sha256'], outside.RULES_SHA256)
        self.assertEqual(intents.RULES_DOCUMENT['progression_rules_sha256'], progression.RULES_SHA256)
        self.assertEqual(intents.RULES_DOCUMENT['point_rules_sha256'], point_rules.RULES_SHA256)

        state = self._fresh()
        ctx = _context(item71=10)
        event, _, _ = self._prepare(state, 'technology', {'template_id': 100001, 'tree_id': 10101}, NOW, ctx)
        self.assertEqual(event['policy'], intents.RULES_SHA256)
        self.assertNotEqual(event['policy'], file_sha)

    def test_previous_policy_replays_existing_actions_only(self):
        state = self._fresh()
        context = _context(item71=10)
        policy = '9e14921b53a0324ec647fb4e4b2bcb30f23d7c3b339c794c206fccc7dc61f00a'
        with patch.object(intents, 'RULES_SHA256', policy):
            event, expected, effects = self._prepare(
                state, 'technology', {'template_id': 100001, 'tree_id': 10101}, NOW, context)
        self.assertEqual(self._apply(state, event, context), (expected, effects))
        self.assertFalse(intents.accepts_event_policy(policy, 'event_discard'))
        self.assertFalse(intents.accepts_event_policy(policy, 'discard'))

    def test_fresh_and_adopt_exact_shapes_and_legacy_preservation(self):
        fresh = self._fresh()
        self.assertEqual(set(fresh), {
            'version', 'save_id', 'revision', 'last_time',
            'outside', 'metadata', 'new_items', 'recent_report',
        })
        self.assertEqual(fresh['version'], 1)
        self.assertEqual(fresh['save_id'], SAVE_ID)
        self.assertEqual(fresh['revision'], 0)
        self.assertEqual(fresh['last_time'], NOW)
        self.assertEqual(fresh['outside'], outside.fresh_outside(SAVE_ID))
        self.assertEqual(fresh['metadata'], {'_next_run': 1, 'single_cast_max': 0, 'active': None})
        self.assertEqual(fresh['new_items'], [])
        self.assertIsNone(fresh['recent_report'])

        outside88305 = {'template_id': 100001, 'difficult': 2, 'last_id': 7, 'tree_list': [10101]}
        points88309 = {'template_id': 100001, 'point': 315, 'reward_list': list(LEGACY_NINE)}
        snap88305, snap88309 = deepcopy(outside88305), deepcopy(points88309)
        adopted = self._adopt(SAVE_ID, outside88305, points88309, NOW)
        self.assertEqual((outside88305, points88309), (snap88305, snap88309))
        self.assertTrue(adopted['outside']['legacy_active'])
        self.assertEqual(adopted['outside']['points'], 315)
        self.assertEqual(adopted['outside']['point_claims'], LEGACY_NINE)
        self.assertEqual(adopted['outside']['unlocked_tech'], [10101])
        self.assertEqual(adopted['metadata'], {'_next_run': 1, 'single_cast_max': 0, 'active': None})

        # Unlocks in this package must preserve opaque legacy_active without clearing or mutating runs.
        ctx = _context(item71=50)
        event, after_tech, tech_effects = self._prepare(
            adopted, 'technology', {'template_id': 100001, 'tree_id': 10201}, NOW + 1, ctx,
        )
        self.assertTrue(after_tech['outside']['legacy_active'])
        self.assertEqual(after_tech['outside']['unlocked_tech'], [10101, 10201])
        self.assertEqual(after_tech['metadata'], {'_next_run': 1, 'single_cast_max': 0, 'active': None})
        self.assertIsNone(after_tech['recent_report'])
        self.assertEqual(tech_effects['provider_commands'], [88305])
        replayed_state, replayed_effects = self._apply(adopted, event, ctx)
        self.assertEqual((replayed_state, replayed_effects), (after_tech, tech_effects))

        # Invalid provider fields still reject strictly via outside.adopt_outside.
        bad88305 = {'template_id': 100001, 'difficult': 0, 'last_id': 0, 'unexpected': 1}
        bad88305_snap = deepcopy(bad88305)
        with self.assertRaises(ValueError):
            self._adopt(SAVE_ID, bad88305, points88309, NOW)
        self.assertEqual(bad88305, bad88305_snap)

    def test_technology_preview_once_and_duplicate_no_debit_or_revision_change(self):
        state = self._fresh()
        ctx = _context(item71=10)
        ctx_snap = deepcopy(ctx)
        body = {'template_id': 100001, 'tree_id': 10101}
        body_snap = deepcopy(body)

        event, unlocked, effects = self._prepare(state, 'technology', body, NOW + 5, ctx)
        self.assertEqual((ctx, body), (ctx_snap, body_snap))
        self.assertEqual(state['revision'], 0)
        self.assertEqual(state['outside']['unlocked_tech'], [])

        self.assertEqual(set(event), {
            'policy', 'save_id', 'revision', 'state_sha256', 'context_sha256',
            'timestamp', 'action', 'body', 'random_tape',
        })
        self.assertEqual(event['random_tape'], [])
        self.assertEqual(set(effects), {
            'action', 'changed', 'costs', 'rewards',
            'point_receipts', 'provider_commands', 'response',
        })
        self.assertTrue(effects['changed'])
        self.assertEqual(effects['action'], 'technology')
        self.assertEqual(effects['costs'], [{'id': 71, 'num': 3}])
        self.assertEqual(effects['rewards'], [])
        self.assertEqual(effects['point_receipts'], [])
        self.assertEqual(effects['provider_commands'], [88305])
        self.assertEqual(effects['response'], {'result': 0})

        self.assertEqual(unlocked['revision'], 1)
        self.assertEqual(unlocked['last_time'], NOW + 5)
        self.assertEqual(unlocked['outside']['unlocked_tech'], [10101])
        self.assertEqual(ctx['item71'], 10)

        # Cold JSON roundtrip apply matches prepare deterministically.
        cold_state = json.loads(json.dumps(state))
        cold_event = json.loads(json.dumps(event))
        cold_ctx = json.loads(json.dumps(ctx))
        applied, applied_effects = self._apply(cold_state, cold_event, cold_ctx)
        self.assertEqual((applied, applied_effects), (unlocked, effects))

        # Duplicate unlock succeeds idempotently: costs=[], changed=False, state/revision/last_time untouched.
        dup_event, dup_state, dup_effects = self._prepare(
            unlocked, 'technology', body, NOW + 100, ctx,
        )
        self.assertEqual(dup_effects, {
            'action': 'technology',
            'changed': False,
            'costs': [],
            'rewards': [],
            'point_receipts': [],
            'provider_commands': [88305],
            'response': {'result': 0},
        })
        self.assertEqual(dup_state, unlocked)
        self.assertEqual(dup_state['revision'], 1)
        self.assertEqual(dup_state['last_time'], NOW + 5)

        dup_applied, dup_applied_effects = self._apply(
            json.loads(json.dumps(unlocked)),
            json.loads(json.dumps(dup_event)),
            json.loads(json.dumps(ctx)),
        )
        self.assertEqual((dup_applied, dup_applied_effects), (dup_state, dup_effects))

    def test_technology_insufficient_missing_prereq_and_bad_body_reject(self):
        state = self._fresh()
        state_snap = deepcopy(state)

        for action_body, ctx, regex in (
            ({'template_id': 100001, 'tree_id': 10101}, _context(item71=2), 'insufficient-research'),
            ({'template_id': 100001, 'tree_id': 10399}, _context(item71=100), 'prerequisite'),
            ({'template_id': 100002, 'tree_id': 10101}, _context(item71=100), 'template'),
            ({'template_id': True, 'tree_id': 10101}, _context(item71=100), 'template'),
            ({'template_id': 100001, 'tree_id': 99999}, _context(item71=100), 'tree'),
            ({'template_id': 100001, 'tree_id': True}, _context(item71=100), 'tree'),
            ({'template_id': 100001, 'tree_id': 10101, 'extra': 1}, _context(item71=100), 'body'),
            ({'tree_id': 10101}, _context(item71=100), 'body'),
        ):
            body_snap = deepcopy(action_body)
            ctx_snap = deepcopy(ctx)
            with self.subTest(body=action_body, ctx=ctx):
                with self.assertRaisesRegex(ValueError, regex):
                    self._prepare(state, 'technology', action_body, NOW, ctx)
                self.assertEqual((state, action_body, ctx), (state_snap, body_snap, ctx_snap))

        # Unlocking all 28 nodes in topological sorted ID order succeeds once each.
        cur = state
        big_ctx = _context(item71=204)
        for idx, node_id in enumerate(sorted(progression.NODE_IDS), start=1):
            _, cur, eff = self._prepare(
                cur, 'technology', {'template_id': 100001, 'tree_id': node_id}, NOW + idx, big_ctx,
            )
            self.assertTrue(eff['changed'])
        self.assertEqual(cur['outside']['unlocked_tech'], sorted(progression.NODE_IDS))
        self.assertEqual(cur['revision'], 28)

    def test_point_claim_315_legacy_9_flags_and_real_batch_without_permanent_grants(self):
        outside88305 = {'template_id': 100001, 'difficult': 0, 'last_id': 0}
        points88309 = {'template_id': 100001, 'point': 315, 'reward_list': list(LEGACY_NINE)}
        adopted = self._adopt(SAVE_ID, outside88305, points88309, NOW)
        adopted_snap = deepcopy(adopted)

        # Even with high item70=2100, legacy 110101..110109 reject individually and in mixed batches.
        high_ctx = _context(item70=2100)
        for bad_ids in ([110101], [110109], [110109, 110110]):
            with self.assertRaisesRegex(ValueError, 'already-claimed'):
                self._prepare(adopted, 'point_claim', {'point_reward_id_list': bad_ids}, NOW + 1, high_ctx)
            self.assertEqual(adopted, adopted_snap)

        # Indexed permanent IDs also reject whole batch even if not in legacy flags.
        indexed_ctx = _context(item70=2100, indexed_points=[110110])
        with self.assertRaisesRegex(ValueError, 'already-claimed'):
            self._prepare(adopted, 'point_claim', {'point_reward_id_list': [110110, 110111]}, NOW + 1, indexed_ctx)
        self.assertEqual(adopted, adopted_snap)

        # Insufficient item70 rejects even when 88309.point is very high.
        high_points_state = self._adopt(
            SAVE_ID,
            outside88305,
            {'template_id': 100001, 'point': 999999, 'reward_list': list(LEGACY_NINE)},
            NOW,
        )
        low70_ctx = _context(item70=349)
        with self.assertRaisesRegex(ValueError, 'insufficient-point-item'):
            self._prepare(high_points_state, 'point_claim', {'point_reward_id_list': [110110]}, NOW + 1, low70_ctx)

        # Batch rejecting Ash / unknown / short ordinal / duplicate / bool leaves state untouched.
        for bad_req in (
            [110110, 32120101],
            [110110, 999999],
            [9],
            [1],
            [110110, 110110],
            [True],
            [],
            (110110,),
        ):
            with self.subTest(bad_req=bad_req):
                with self.assertRaises(ValueError):
                    self._prepare(adopted, 'point_claim', {'point_reward_id_list': bad_req}, NOW + 1, high_ctx)
                self.assertEqual(adopted, adopted_snap)

        # Claiming all remaining 51 tiers (including 91001..91003 materials and 2916/8015/9011/2200011 profile items):
        # item70 is NOT decremented, outside.points stays 315, real rewards projected without calling item_grants.
        claim_req = list(reversed(REMAINING_FIFTY_ONE))
        req_snap = deepcopy(claim_req)
        ctx_snap = deepcopy(high_ctx)
        event, claimed, effects = self._prepare(
            adopted, 'point_claim', {'point_reward_id_list': claim_req}, NOW + 10, high_ctx,
        )
        self.assertEqual((claim_req, high_ctx), (req_snap, ctx_snap))
        self.assertEqual(high_ctx['item70'], 2100)
        self.assertEqual(claimed['outside']['points'], 315)
        self.assertEqual(claimed['outside']['point_claims'], list(range(110101, 110161)))
        self.assertEqual(claimed['revision'], 1)
        self.assertEqual(claimed['last_time'], NOW + 10)
        self.assertEqual(claimed['new_items'], [])
        self.assertIsNone(claimed['recent_report'])

        expected_rewards = [
            {'id': 1, 'num': 2400},
            {'id': 2, 'num': 720000},
            {'id': 2916, 'num': 1},
            {'id': 8015, 'num': 1},
            {'id': 9011, 'num': 1},
            {'id': 40104, 'num': 90},
            {'id': 40603, 'num': 280},
            {'id': 91001, 'num': 1},
            {'id': 91002, 'num': 1},
            {'id': 91003, 'num': 1},
            {'id': 2200011, 'num': 1},
        ]
        self.assertEqual(effects, {
            'action': 'point_claim',
            'changed': True,
            'costs': [],
            'rewards': expected_rewards,
            'point_receipts': REMAINING_FIFTY_ONE,
            'provider_commands': [88309],
            'response': {'result': 0, 'reward_list': expected_rewards},
        })

        # Cold JSON replay produces identical candidate and effects.
        replayed, replayed_effects = self._apply(
            json.loads(json.dumps(adopted)),
            json.loads(json.dumps(event)),
            json.loads(json.dumps(high_ctx)),
        )
        self.assertEqual((replayed, replayed_effects), (claimed, effects))

        # When indexed_points carries a receipt not yet in legacy flags, union merges into
        # outside.point_claims while point_receipts and rewards stay scoped to the new batch.
        partial_base = self._adopt(
            SAVE_ID,
            outside88305,
            {'template_id': 100001, 'point': 315, 'reward_list': [110101]},
            NOW,
        )
        union_ctx = _context(item70=105, indexed_points=[110102])
        union_ev, union_state, union_eff = self._prepare(
            partial_base, 'point_claim', {'point_reward_id_list': [110103]}, NOW + 2, union_ctx,
        )
        self.assertEqual(union_state['outside']['point_claims'], [110101, 110102, 110103])
        self.assertEqual(union_eff['point_receipts'], [110103])
        self.assertEqual(union_eff['rewards'], [{'id': 1, 'num': 200}])
        self.assertEqual(self._apply(partial_base, union_ev, union_ctx), (union_state, union_eff))

    def test_tamper_replay_cross_save_context_timestamp_extra_and_tape_reject(self):
        state = self._fresh()
        ctx = _context(item70=200, item71=10, indexed_points=[110102, 110101])
        event, after, _ = self._prepare(
            state, 'point_claim', {'point_reward_id_list': [110103]}, NOW + 10, ctx,
        )
        state_snap, event_snap, ctx_snap = deepcopy(state), deepcopy(event), deepcopy(ctx)

        # Canonical context_sha256 sorts indexed_points, so reordered index list replays cleanly.
        reordered_ctx = _context(item70=200, item71=10, indexed_points=[110101, 110102])
        reordered_after, _ = self._apply(state, event, reordered_ctx)
        self.assertEqual(reordered_after, after)

        # Replay against post-state (stale revision & state_sha256) rejects.
        with self.assertRaises(ValueError):
            self._apply(after, event, ctx)

        # Cross-save state mismatch rejects.
        other_state = self._fresh(save_id=OTHER_SAVE_ID, now=NOW)
        with self.assertRaisesRegex(ValueError, 'save-mismatch'):
            self._apply(other_state, event, ctx)

        # Before-state content mismatch (same save & revision, altered outside.points) rejects.
        altered_before = deepcopy(state)
        altered_before['outside']['points'] = 999
        with self.assertRaisesRegex(ValueError, 'state-mismatch'):
            self._apply(altered_before, event, ctx)

        # Backward timestamp rejects on both prepare (even duplicate no-op!) and apply.
        tech_ev, tech_state, _ = self._prepare(state, 'technology', {'template_id': 100001, 'tree_id': 10101}, NOW + 20, ctx)
        with self.assertRaisesRegex(ValueError, 'timestamp-backward'):
            self._prepare(tech_state, 'technology', {'template_id': 100001, 'tree_id': 10101}, NOW + 19, ctx)
        dup_ev, _, _ = self._prepare(tech_state, 'technology', {'template_id': 100001, 'tree_id': 10101}, NOW + 25, ctx)
        dummy_digest = sha256(b'dummy').hexdigest()
        for base_state, base_ev in ((state, tech_ev), (tech_state, dup_ev)):
            extra_tape_ev = deepcopy(base_ev)
            extra_tape_ev['random_tape'] = [[dummy_digest, 2, 0]]
            with self.assertRaisesRegex(ValueError, 'unused-tokens'):
                self._apply(base_state, extra_tape_ev, ctx)
        backward_event = deepcopy(event)
        backward_event['timestamp'] = NOW - 1
        with self.assertRaisesRegex(ValueError, 'timestamp-backward'):
            self._apply(state, backward_event, ctx)

        # Context tampering (item70, item71, or indexed_points) rejects replay.
        for bad_ctx in (
            _context(item70=201, item71=10, indexed_points=[110101, 110102]),
            _context(item70=200, item71=11, indexed_points=[110101, 110102]),
            _context(item70=200, item71=10, indexed_points=[110101]),
            {'item70': 200, 'item71': 10, 'indexed_points': [110101, 110102], 'extra': 1},
        ):
            with self.assertRaises(ValueError):
                self._apply(state, event, bad_ctx)

        # Event tampering: policy, extra result/reward fields, random_tape tokens, unknown action.
        file_sha = sha256(Path(intents.__file__).read_bytes()).hexdigest()
        for mutator in (
            lambda ev: ev.__setitem__('policy', file_sha),
            lambda ev: ev.__setitem__('result', 0),
            lambda ev: ev.__setitem__('rewards', [{'id': 1, 'num': 999999}]),
            lambda ev: ev.__setitem__('random_tape', [[dummy_digest, 2, 0]]),
            lambda ev: ev.__setitem__('random_tape', [1]),
            lambda ev: ev.__setitem__('random_tape', None),
            lambda ev: ev.__setitem__('action', 'start'),
            lambda ev: ev.pop('context_sha256'),
        ):
            tampered = deepcopy(event)
            mutator(tampered)
            tampered_snap = deepcopy(tampered)
            with self.assertRaises(ValueError):
                self._apply(state, tampered, ctx)
            self.assertEqual((state, event, ctx, tampered), (state_snap, event_snap, ctx_snap, tampered_snap))

    def test_state_validator_rejects_unvalidated_runs_bad_scalars_and_save_mismatch(self):
        base = self._fresh()
        bad_states = [
            [],
            {**deepcopy(base), 'extra': 1},
            {k: v for k, v in base.items() if k != 'recent_report'},
            {**deepcopy(base), 'version': 2},
            {**deepcopy(base), 'version': True},
            {**deepcopy(base), 'save_id': SAVE_ID.upper()},
            {**deepcopy(base), 'save_id': '11111111-1111-1abc-8def-111111111111'},
            {**deepcopy(base), 'save_id': '1111111111114abc8def111111111111'},
            {**deepcopy(base), 'revision': -1},
            {**deepcopy(base), 'revision': True},
            {**deepcopy(base), 'revision': intents.UINT64_MAX + 1},
            {**deepcopy(base), 'last_time': 0},
            {**deepcopy(base), 'last_time': True},
            {**deepcopy(base), 'last_time': intents.UINT32_MAX + 1},
            {**deepcopy(base), 'outside': outside.fresh_outside(OTHER_SAVE_ID)},
            {**deepcopy(base), 'metadata': {'_next_run': 2, 'single_cast_max': 0, 'active': None}},
            {**deepcopy(base), 'metadata': {'_next_run': True, 'single_cast_max': 0, 'active': None}},
            {**deepcopy(base), 'metadata': {'_next_run': 1, 'single_cast_max': 1, 'active': None}},
            {**deepcopy(base), 'metadata': {'_next_run': 1, 'single_cast_max': False, 'active': None}},
            {**deepcopy(base), 'metadata': {'_next_run': 1, 'single_cast_max': 0, 'active': {'run_id': 1}}},
            {**deepcopy(base), 'metadata': {'_next_run': 1, 'single_cast_max': 0, 'active': None, 'x': 0}},
            {**deepcopy(base), 'new_items': [1310001]},
            {**deepcopy(base), 'recent_report': {'score': 10}},
        ]
        for idx, bad in enumerate(bad_states):
            with self.subTest(idx=idx):
                with self.assertRaises(ValueError):
                    self._validate(bad)

    def test_overflow_bool_directories_and_clone_isolation(self):
        # Revision overflow rejects changed actions, while idempotent no-op keeps max revision intact.
        max_rev_state = self._fresh()
        max_rev_state['revision'] = intents.UINT64_MAX
        max_rev_state['outside']['unlocked_tech'] = [10101]
        max_snap = deepcopy(max_rev_state)
        ctx = _context(item70=2100, item71=100)

        with self.assertRaisesRegex(ValueError, 'revision-overflow'):
            self._prepare(max_rev_state, 'technology', {'template_id': 100001, 'tree_id': 10201}, NOW + 1, ctx)
        with self.assertRaisesRegex(ValueError, 'revision-overflow'):
            self._prepare(max_rev_state, 'point_claim', {'point_reward_id_list': [110101]}, NOW + 1, ctx)
        self.assertEqual(max_rev_state, max_snap)

        _, dup_max, dup_eff = self._prepare(
            max_rev_state, 'technology', {'template_id': 100001, 'tree_id': 10101}, NOW + 1, ctx,
        )
        self.assertFalse(dup_eff['changed'])
        self.assertEqual(dup_max['revision'], intents.UINT64_MAX)

        # Timestamp and balance bounds + bool rejection.
        state = self._fresh()
        for bad_now in (0, -1, True, 1.5, intents.UINT32_MAX + 1):
            with self.assertRaises(ValueError):
                self._fresh(SAVE_ID, bad_now)
            with self.assertRaises(ValueError):
                self._prepare(state, 'technology', {'template_id': 100001, 'tree_id': 10101}, bad_now, ctx)

        for bad_ctx in (
            {'item70': True, 'item71': 0, 'indexed_points': []},
            {'item70': 0, 'item71': False, 'indexed_points': []},
            {'item70': -1, 'item71': 0, 'indexed_points': []},
            {'item70': 0x80000000, 'item71': 0, 'indexed_points': []},
            {'item70': 0, 'item71': 0x80000000, 'indexed_points': []},
            {'item70': 0, 'item71': 0, 'indexed_points': [True]},
            {'item70': 0, 'item71': 0, 'indexed_points': [9]},
            {'item70': 0, 'item71': 0, 'indexed_points': [110101, 110101]},
            {'item70': 0, 'item71': 0, 'indexed_points': list(range(110101, 110161)) + [110101]},
            {'item70': 0, 'item71': 0, 'indexed_points': (110101,)},
        ):
            with self.assertRaises(ValueError):
                self._prepare(state, 'technology', {'template_id': 100001, 'tree_id': 10101}, NOW, bad_ctx)

        # Clone isolation: mutating returned event, candidate, and effects does not leak or alias.
        req_body = {'point_reward_id_list': [110101]}
        claim_ctx = _context(item70=100, item71=10, indexed_points=[])
        ev, cand, eff = self._prepare(state, 'point_claim', req_body, NOW + 1, claim_ctx)
        ev_orig, cand_orig, eff_orig = deepcopy((ev, cand, eff))

        eff['rewards'][0]['num'] = 0
        self.assertEqual(eff['response']['reward_list'], eff_orig['rewards'])
        eff['response']['reward_list'][0]['num'] = 123
        eff['point_receipts'].append(110160)
        eff['provider_commands'].append(88305)
        cand['outside']['point_claims'].append(110160)
        ev['body']['point_reward_id_list'].append(110160)
        req_body['point_reward_id_list'].append(110159)

        self.assertEqual(state['outside']['point_claims'], [])
        replayed, replayed_eff = self._apply(state, ev_orig, claim_ctx)
        self.assertEqual((replayed, replayed_eff), (cand_orig, eff_orig))


if __name__ == '__main__':
    unittest.main()
