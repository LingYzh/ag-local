"""Detached real-wallet/codec checks; these do not claim SQL or native acceptance."""
from copy import deepcopy
import json
from pathlib import Path
import random
import unittest
import uuid
from unittest.mock import patch

from v5_server.business import h09_polyhedron as engine
from v5_server.business import h09_polyhedron_projector as mode
from v5_server.business.h09_polyhedron_receipts import receipt_specs
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec

NOW = 1800000000


class PolyhedronProjectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(Path('v5_server/artifacts/app307-resource321-static/schema.json')
                          .read_bytes(), SCHEMA_SHA256)

    def setUp(self):
        self.save_id = str(uuid.uuid4())
        initial = engine.fresh_state(self.save_id, 4307301, [1084], NOW)
        self.own = {'hero_info_list': [
            {'unlock': 1, 'hero_base_info': {'id': 1084}},
            {'unlock': 1, 'hero_base_info': {'id': 1094}}]}
        self.values = {0: {'fresh_policy_version': 10},
            -18: {'version': 1, 'save_id': self.save_id},
            18001: engine.render(initial),
            15009: {'currency_list': []}, 17009: {'material_list': []}}
        self.balances = {ident: 0 for ident in (1, 28, 29, 44, 45, 46)}
        self.sources = dict.fromkeys(self.balances, 15009)
        self.projector = mode.Projector(self.values)
        self.rng = random.Random(427)

    def apply(self, action, body, now=NOW):
        tx = mode.make_intent(self.projector, action, body, now, self.own,
            self.values, self.balances, self.sources, rng=self.rng)
        before_own = deepcopy(self.own)
        expected, balances, sources = self.projector.preview(
            tx, self.own, self.values, self.balances, self.sources)
        with patch.object(random, 'SystemRandom', side_effect=AssertionError('replay RNG')):
            rewards = self.projector.apply(tx, self.own, self.values,
                                           self.balances, self.sources)
        self.assertEqual(self.projector.__dict__, expected.__dict__)
        self.assertEqual((self.balances, self.sources), (balances, sources))
        self.assertEqual(self.own, before_own)
        self.assertEqual(rewards, self.projector._effects['items'])
        for _, message, payload in self.projector._effects['notifications']:
            self.codec.decode(message, self.codec.encode(message, payload))
        state = self.projector._state
        self.assertEqual((state['exp45'], state['terminal_exp']),
                         (self.balances[45], self.balances[46]))
        return tx

    def start(self):
        return self.apply('start', {'hero_id_list': [1084],
                                   'beacon_id_list': [], 'difficulty': 1})

    def battle(self, bid):
        run = self.projector._state['run']
        args = {'run_id': run['run_id'], 'node': run['node'],
                'stage': run['stage']['stage_id'],
                'attempt': run['attempt'] + 1, 'bid': bid}
        self.apply('battle_enter', args)
        return {**args, 'outcome': 1, 'characters': None, 'kills': 0}

    def proved(self, action, body):
        before = deepcopy(self.projector)
        values = deepcopy(self.values)
        values.update(polyhedron_before_own=deepcopy(self.own),
            polyhedron_before_balances=dict(self.balances),
            polyhedron_before_sources=dict(self.sources))
        tx = self.apply(action, body)
        proof = {'transaction': deepcopy(tx), 'before_projector': before,
                 'after_projector': deepcopy(self.projector), 'values': values}
        return tx, proof, deepcopy(self.projector._effects['items'])

    def test_natural_route_wallets_replay_cold_and_weekly_dedupe(self):
        self.start()
        facts = []
        while self.projector._state['run']['state'] == 2:
            run = self.projector._state['run']
            kind = run['pending']['kind']
            if kind != 'battle' and run['latest'] is None:
                facts.append(self.apply('battle_enter', {'run_id': run['run_id'],
                    'node': run['node'], 'stage': run['stage']['stage_id'],
                    'attempt': run['attempt'] + 1, 'bid': 300 + len(facts)}))
            if kind == 'battle':
                facts.append(self.apply('battle_result', self.battle(300 + len(facts))))
            elif kind == 'reward':
                facts.append(self.apply('reward', {'index': 1}))
            elif kind == 'gate':
                facts.append(self.apply('gate', {'index': 2 if run['tier'] in (1001, 1002) else 1}))
            elif kind == 'recruit':
                facts.append(self.apply('recruit', {'hero_id': run['stage']['params'][2]}))
            elif kind == 'shop':
                action = 'shop_buy' if run['stage']['shop']['item_list'][0]['is_available'] else 'gate'
                facts.append(self.apply(action, {'index': 1}))
            else:
                self.fail(kind)
        self.assertGreater(len(facts), 40)
        self.assertEqual(self.projector._state['run']['tier'], 3010)
        self.assertEqual(self.projector._effects['receipts'], [['polyhedron_run', 1]])
        self.assertGreater(self.balances[45], 0)
        before = deepcopy((self.projector.__dict__, self.balances, self.sources))
        self.apply('abandon', {})
        self.assertFalse(self.projector._changed)
        self.assertEqual(self.projector._effects['items'], [])
        self.assertEqual((self.balances, self.sources), before[1:])
        # JSON simulates a detached basic-type DTO boundary; actual StateCodec
        # registration and SQLite confirmed reconstruction are separate checks.
        restored = mode.Projector(self.values)
        restored.__dict__.update(json.loads(json.dumps(self.projector.__dict__)))
        self.projector = restored
        self.apply('claim', {'type': 1, 'level': 0})
        claimed = deepcopy((self.projector.__dict__, self.balances, self.sources))
        with self.assertRaisesRegex(ValueError, 'claim-unavailable'):
            mode.make_intent(self.projector, 'claim', {'type': 1, 'level': 0}, NOW,
                self.own, self.values, self.balances, self.sources, rng=self.rng)
        self.assertEqual((self.projector.__dict__, self.balances, self.sources), claimed)
        old_period = self.projector._state['period_start']
        permanent = self.balances[46]
        self.apply('period', {}, old_period + 604800)
        self.assertEqual((self.balances[45], self.balances[46]), (0, permanent))
        self.assertEqual(self.projector._state['claims'], [])

    def test_adoption_unknown_claims_and_no_read_side_effect(self):
        self.values.pop(0)
        self.projector = mode.Projector(self.values)
        before = deepcopy(self.projector.__dict__)
        with patch.object(random, 'SystemRandom', side_effect=AssertionError('render RNG')):
            self.projector.render_into({})
            self.projector.current(self.values, self.balances, self.sources, NOW)
        self.assertEqual(self.projector.__dict__, before)
        self.start()
        self.assertFalse(self.projector._state['claims_known'])
        with self.assertRaisesRegex(ValueError, 'legacy-claims-unknown'):
            self.apply('claim', {'type': 1, 'level': 0})
        self.apply('abandon', {})
        # Frozen APC settles at least its current first tier on explicit new
        # abandonment. This local formula is not a battle/full-clear proof.
        self.assertEqual(self.projector._effects['items'], [
            {'id': 45, 'num': 60}, {'id': 46, 'num': 80}, {'id': 29, 'num': 780}])
        self.assertEqual(self.projector._effects['receipts'], [['polyhedron_run', 1]])
        self.assertEqual(self.projector._state['cleared_difficulties'], [])

    def test_missing_fresh_provider_uses_actual_owned_mode_heroes_only(self):
        self.values.pop(18001)
        self.own['hero_info_list'][1]['unlock'] = 0
        self.projector = mode.Projector(self.values)
        before = deepcopy(self.projector.__dict__)
        state = self.projector.current(self.values, self.balances, self.sources, NOW, own=self.own)
        self.assertEqual(state['activity_id'], mode.rules.DEFAULT_ACTIVITY_ID)
        self.assertEqual(set(state['heroes']), {'1084'})
        self.assertTrue(state['claims_known'])
        self.assertEqual(mode.allowed_targets(self.values), {'polyhedron_v1': {4407301}})
        self.assertEqual(self.projector.__dict__, before)
        self.start()
        self.assertEqual(set(self.projector._state['heroes']), {'1084'})
        legacy = deepcopy(self.values)
        legacy.pop(0)
        with self.assertRaisesRegex(ValueError, 'provider-unavailable'):
            mode.Projector(legacy)

    def test_signed_wallet_overflow_rejects_whole_candidate(self):
        self.start()
        self.balances[29] = 0x7fffffff
        before = deepcopy((self.projector.__dict__, self.own, self.balances, self.sources))
        with self.assertRaisesRegex(ValueError, 'wallet-overflow'):
            self.apply('abandon', {})
        self.assertEqual((self.projector.__dict__, self.own, self.balances, self.sources), before)

    def test_external_validated_wallet_sync_does_not_invent_mode_progress(self):
        self.start()
        state = deepcopy(self.projector._state)
        self.balances[45], self.balances[46] = 120, 80
        self.assertTrue(self.projector.reconcile_wallet(self.balances, self.sources))
        self.assertEqual(self.projector._state,
                         {**state, 'exp45': 120, 'terminal_exp': 80})
        self.assertFalse(self.projector.reconcile_wallet(self.balances, self.sources))
        self.assertEqual(self.projector._state['lifetime'], {})
        self.assertEqual(self.projector._state['cleared_difficulties'], [])

    def test_wallet_sources_shadows_and_account_evidence_are_atomic(self):
        self.start()
        self.balances[45] += 1
        before = deepcopy((self.projector.__dict__, self.own, self.balances, self.sources))
        with self.assertRaisesRegex(ValueError, 'wallet-shadow-mismatch'):
            self.apply('clear_redpoint', {})
        self.assertEqual((self.projector.__dict__, self.own, self.balances, self.sources), before)
        self.balances[45] -= 1
        self.balances[44] = 1
        tx = mode.make_intent(self.projector, 'unlock_hero', {'hero_id': 1094}, NOW,
            self.own, self.values, self.balances, self.sources, rng=self.rng)
        before = deepcopy((self.projector.__dict__, self.own, self.balances, self.sources))
        for forged in ('owned_heroes', 'mapping_items'):
            bad = deepcopy(tx)
            bad['request']['intent']['body'][forged] = [] if forged == 'owned_heroes' else 10
            with self.assertRaisesRegex(ValueError, 'hero-evidence-mismatch'):
                self.projector.apply(bad, self.own, self.values, self.balances, self.sources)
            self.assertEqual((self.projector.__dict__, self.own, self.balances, self.sources), before)
        self.projector.apply(tx, self.own, self.values, self.balances, self.sources)
        self.assertEqual(self.balances[44], 0)
        self.assertEqual(self.own, before[1])
        self.assertIn('1094', self.projector._state['heroes'])
        self.sources[46] = 17009
        with self.assertRaisesRegex(ValueError, 'wallet-source'):
            self.projector.current(self.values, self.balances, self.sources, NOW)

    def test_unknown_fields_and_event_clock_mismatch_are_rejected(self):
        tx = self.start()
        for change in ('timestamp', 'unknown'):
            bad = deepcopy(tx)
            if change == 'timestamp':
                bad['timestamp'] += 1
            else:
                bad['request']['intent']['extra'] = 0
            with self.assertRaisesRegex(ValueError, 'role-intent-invalid'):
                mode.validate_intent(bad)
        other = deepcopy(self.values)
        other[-18]['save_id'] = str(uuid.uuid4())
        with self.assertRaisesRegex(ValueError, 'save-mismatch'):
            self.projector.current(other, self.balances, self.sources, NOW)
        bad = deepcopy(self.projector)
        bad._state['unreviewed'] = 0
        with self.assertRaisesRegex(ValueError, 'state-invalid'):
            bad.validate_current()

    def test_typed_run_week_receipts_recompute_exact_transition(self):
        tx, proof, rewards = self.proved('start', {'hero_id_list': [1084],
            'beacon_id_list': [], 'difficulty': 1})
        self.assertEqual(receipt_specs(tx, proof, rewards), [])
        tx, proof, rewards = self.proved('abandon', {})
        specs = receipt_specs(tx, proof, rewards)
        self.assertEqual(specs[0]['key'], ['polyhedron_run', 1])
        self.assertEqual(specs[0]['result']['items'], rewards)
        for field in ('transaction', 'after_projector', 'result'):
            bad = deepcopy(proof)
            result = deepcopy(rewards)
            if field == 'transaction':
                bad['transaction']['request']['intent']['revision'] = True
            elif field == 'after_projector':
                bad['after_projector']._state['revision'] = True
            else:
                result[0]['num'] = True
            with self.assertRaisesRegex(ValueError, 'polyhedron-proof-'):
                receipt_specs(tx, bad, result)
        tx, proof, rewards = self.proved('abandon', {})
        self.assertEqual(receipt_specs(tx, proof, rewards), [])
        tx, proof, rewards = self.proved('claim', {'type': 2, 'level': 1})
        specs = receipt_specs(tx, proof, rewards)
        self.assertEqual(specs[0]['key'], ['polyhedron_week', self.projector._state['period_start'], 1])
        self.assertEqual(specs[0]['result'], {'items': [{'id': 28, 'num': 60}]})


if __name__ == '__main__':
    unittest.main()
