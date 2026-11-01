from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tests/network'))
import test_h07_role_checkpoint as fixture
import test_h07_task_checkpoint as task_fixture
from v5_server.business import h07_role_transactions as role
from v5_server.business import h07_task_rewards as task
from v5_server.business.h07_gear_rpc import ReplayCheckpoint


class TaskObservationCacheTests(unittest.TestCase):
    def setUp(self):
        self.values, _, self.balances, self.sources, self.timestamp = fixture._combined_fixture()
        self.ledger = fixture._combined_ledger(self.timestamp)
        self.settings = {'role_transactions': deepcopy(self.ledger), 'revision': 1}
        self.now = self.timestamp + 200
        self.checkpoint = ReplayCheckpoint()
        self.limit = patch.object(task, '_TASK_OBSERVATION_MIN_LEDGER', 1)
        self.limit.start()
        self.addCleanup(self.limit.stop)

    def project(self, settings=None, balances=None, checkpoint=True, sources=None):
        return fixture._project(self.values, settings or self.settings, self.now,
                                self.balances if balances is None else balances,
                                self.sources if sources is None else sources,
                                self.checkpoint if checkpoint else None)

    def test_wallet_change_hits_but_claims_and_role_validation_are_live(self):
        original = task.TaskProjector.observe_transaction
        seen = []
        def observe(projector, transaction):
            seen.append(transaction['kind'])
            return original(projector, transaction)
        with patch.object(task.TaskProjector, 'observe_transaction', observe):
            first = self.project()
            self.assertTrue(seen)
            seen.clear()
            wallet = dict(self.balances)
            wallet[50048] += 7
            changed = deepcopy(self.settings)
            changed['daily_sign_claims'] = [1]
            changed['seven_day_sign_claims'] = [2]
            changed['monthly_card_claims'] = [3]
            cached = self.project(changed, wallet)
            self.assertFalse(seen)
            cold = self.project(changed, wallet, checkpoint=False)
            self.assertEqual(cached, cold)
            self.assertNotEqual(first[0][1], cached[0][1])
            self.assertTrue(seen)
        failed = dict(wallet)
        failed[50048] = 0
        saved = list(self.checkpoint._task_observation_cache._entries)
        with self.assertRaises(ValueError):
            self.project(changed, failed)
        self.assertEqual(saved, self.checkpoint._task_observation_cache._entries)
        overflow = dict(wallet)
        overflow[1] = 0x7fffffff
        with self.assertRaises(ValueError):
            self.project(changed, overflow)
        conflict = dict(self.sources)
        conflict[1] = 17009
        with self.assertRaises(ValueError):
            self.project(changed, wallet, sources=conflict)
        duplicate = deepcopy(changed)
        duplicate['role_transactions'].append(deepcopy(duplicate['role_transactions'][-1]))
        with self.assertRaises(ValueError):
            self.project(duplicate, wallet)
        self.assertEqual(saved, self.checkpoint._task_observation_cache._entries)

    def test_cached_snapshot_is_isolated_from_outputs(self):
        result, overlays = self.project()
        result[0]['hero_info_list'][0]['trust']['exp'] = 99999
        result[1][50048] = 0
        overlays[13009]['equip_list'].clear()
        wallet = dict(self.balances)
        wallet[50048] += 7
        self.assertEqual(self.project(balances=wallet), self.project(balances=wallet, checkpoint=False))

    def test_mutated_then_restored_input_cannot_contaminate_frozen_private_state(self):
        self.project()
        hero = self.values[14009]['hero_info_list'][0]
        previous = hero['trust']['exp']
        hero['trust']['exp'] = previous + 500
        hero['trust']['exp'] = previous
        wallet = dict(self.balances)
        wallet[50048] += 1
        with patch.object(task.TaskProjector, 'observe_transaction', side_effect=AssertionError('unexpected replay')):
            self.project(balances=wallet)
        settings = deepcopy(self.settings)
        settings['role_transactions'].append(
            fixture._gear_transaction(13016, {'equip_id': 7001, 'is_lock': True}, self.timestamp + 7))
        self.assertEqual(self.project(settings, wallet), self.project(settings, wallet, checkpoint=False))

    def test_bad_final_public_snapshot_evicts_and_replays_cold(self):
        self.project()
        cache = self.checkpoint._task_observation_cache
        entry = cache._entries[0]
        final_rows, final_fields = entry[2]
        bad_rows = dict(final_rows)
        bad_rows[-1] = (('id', -1),)
        cache._entries[0] = (entry[0], entry[1], (bad_rows, final_fields), entry[3], entry[4])
        wallet = dict(self.balances)
        wallet[50048] += 1
        original = task.TaskProjector.observe_transaction
        calls = []
        def observe(projector, transaction):
            calls.append(transaction['kind'])
            return original(projector, transaction)
        with patch.object(task.TaskProjector, 'observe_transaction', observe):
            result = self.project(balances=wallet)
        self.assertTrue(calls)
        self.assertEqual(cache._mismatches, 1)
        self.assertEqual(cache._entries, [])
        self.assertEqual(result, self.project(balances=wallet, checkpoint=False))

    def test_day_week_reset_and_no_task_effect(self):
        from v5_server.business import h08_polyhedron_redpoint
        self.values[18001] = {'activity_id': 1, 'is_new': 1}
        self.values[28001]['assignment_list'].extend([
            task_fixture._row(6005, progress=1), task_fixture._row(100008, progress=5),
        ])
        lock = fixture._gear_transaction(13016, {'equip_id': 7001, 'is_lock': True}, self.timestamp + 1)
        noop = h08_polyhedron_redpoint.make_transaction_from_seed(18034, {}, self.timestamp + 86400, self.values)
        unlock = fixture._gear_transaction(13016, {'equip_id': 7001, 'is_lock': False}, self.timestamp + 8 * 86400)
        self.settings['role_transactions'] = [lock, noop, unlock]
        self.now = self.timestamp + 8 * 86400 + 1
        epochs = []
        original = task.TaskProjector.observe_transaction
        def observe(projector, transaction):
            before = (projector.current_epoch, projector.current_week_epoch)
            result = original(projector, transaction)
            epochs.append((transaction['kind'], before, (projector.current_epoch, projector.current_week_epoch)))
            return result
        with patch.object(task.TaskProjector, 'observe_transaction', observe):
            self.project()
        self.assertEqual(epochs[1][0], 'polyhedron_redpoint')
        self.assertEqual(epochs[1][1], epochs[1][2])
        self.assertNotEqual(epochs[2][1], epochs[2][2])
        wallet = dict(self.balances)
        wallet[50048] += 1
        self.assertEqual(self.project(balances=wallet), self.project(balances=wallet, checkpoint=False))

    def test_suffix_growth_and_gear_after_hit_matches_cold(self):
        self.project()
        wallet = dict(self.balances)
        wallet[50048] += 1
        self.project(balances=wallet)
        settings = deepcopy(self.settings)
        settings['role_transactions'].extend([
            {'kind': 'weapon_exp', 'target_id': fixture.role_fixtures._HERO_ID,
             'items': [{'id': 40201, 'num': 1}, {'id': 40202, 'num': 1},
                       {'id': 40203, 'num': 5}], 'timestamp': self.timestamp + 7},
            fixture._gear_transaction(13016, {'equip_id': 7001, 'is_lock': True}, self.timestamp + 8),
        ])
        self.assertEqual(self.project(settings, wallet), self.project(settings, wallet, checkpoint=False))

    def test_failed_and_future_candidates_do_not_publish_and_entries_are_bounded(self):
        self.project()
        cache = self.checkpoint._task_observation_cache
        for number in range(1, 5):
            settings = deepcopy(self.settings)
            for transaction in settings['role_transactions']:
                transaction['timestamp'] += number
            self.project(settings)
        self.assertEqual(len(cache._entries), 4)
        saved = list(cache._entries)
        future = deepcopy(self.settings)
        future['role_transactions'][-1]['timestamp'] = self.now + 1
        with self.assertRaises(ValueError):
            self.project(future)
        self.assertEqual(saved, cache._entries)
        invalid = deepcopy(self.settings)
        invalid['role_transactions'][0]['items'][0]['num'] = True
        with self.assertRaises(ValueError):
            self.project(invalid)
        self.assertEqual(saved, cache._entries)
        self.now = self.timestamp - 1
        with self.assertRaises(ValueError):
            self.project()
        self.assertEqual(saved, cache._entries)

    def test_typed_key_seed_rules_and_unsupported_values(self):
        key = task._task_observation_key(self.values, self.ledger, role.RULES_SHA256)
        changed = deepcopy(self.ledger)
        changed[0]['items'][0]['num'] = True
        self.assertNotEqual(key, task._task_observation_key(self.values, changed, role.RULES_SHA256))
        changed_values = deepcopy(self.values)
        changed_values[14009]['hero_info_list'][0]['trust']['exp'] += 1
        self.assertNotEqual(key, task._task_observation_key(changed_values, self.ledger, role.RULES_SHA256))
        self.assertNotEqual(key, task._task_observation_key(self.values, self.ledger, 'other rules'))
        with patch.object(task, 'RULES_SHA256', 'other task rules'):
            self.assertNotEqual(key, task._task_observation_key(self.values, self.ledger, role.RULES_SHA256))
        with self.assertRaises(TypeError):
            task._task_observation_key({'x': (1, 2)}, [], role.RULES_SHA256)

    def test_task_context_ignores_only_named_claims(self):
        values = task_fixture._values(self.timestamp)
        checkpoint = task_fixture._CountingCheckpoint()
        settings = task_fixture._settings((), marker='stable')
        task.project_task_state(values, settings, self.now, checkpoint=checkpoint)
        changed = deepcopy(settings)
        changed.update(daily_sign_claims=[1], seven_day_sign_claims=[2], monthly_card_claims=[3])
        hit = task.project_task_state(values, changed, self.now, checkpoint=checkpoint)
        cold = task.project_task_state(values, changed, self.now)
        self.assertEqual(task_fixture._snapshot(hit), task_fixture._snapshot(cold))
        self.assertEqual(checkpoint.restore_offsets, [None, 0])
        changed['cache_context_marker'] = 'different'
        task.project_task_state(values, changed, self.now, checkpoint=checkpoint)
        self.assertIsNone(checkpoint.restore_offsets[-1])

    @staticmethod
    def _frozen_snapshot(projector):
        result = task_fixture._snapshot(projector)
        result['growth_values'] = deepcopy(projector._growth_values)
        result['growth_seed_own'] = deepcopy(projector._growth_seed_own)
        return result

    def test_frozen_endpoint_shared_and_unchanged_by_full_hit_wallet_and_suffix(self):
        self.project()
        frozen = self.checkpoint._entry[3]['task_projector']
        self.assertIs(frozen, self.checkpoint._task_observation_cache._entries[0][4])
        original = self._frozen_snapshot(frozen)
        self.project()
        self.assertEqual(self._frozen_snapshot(frozen), original)
        wallet = dict(self.balances)
        wallet[50048] += 1
        self.project(balances=wallet)
        self.assertEqual(self._frozen_snapshot(frozen), original)
        settings = deepcopy(self.settings)
        settings['role_transactions'].extend([
            {'kind': 'weapon_exp', 'target_id': fixture.role_fixtures._HERO_ID,
             'items': [{'id': 40201, 'num': 1}, {'id': 40202, 'num': 1},
                       {'id': 40203, 'num': 5}], 'timestamp': self.timestamp + 7},
            fixture._gear_transaction(13016, {'equip_id': 7001, 'is_lock': True}, self.timestamp + 8),
        ])
        self.assertEqual(self.project(settings, wallet), self.project(settings, wallet, checkpoint=False))
        self.assertEqual(self._frozen_snapshot(frozen), original)

    def test_overridden_remember_falls_back_to_independent_snapshot(self):
        class CustomCheckpoint(ReplayCheckpoint):
            def remember(self, context, ledger, state):
                return super().remember(context, ledger, state)
        checkpoint = CustomCheckpoint()
        fixture._project(self.values, self.settings, self.now, self.balances, self.sources, checkpoint)
        cached = checkpoint._task_observation_cache._entries[0][4]
        frozen = checkpoint._entry[3]['task_projector']
        self.assertIsNot(cached, frozen)
        self.assertEqual(self._frozen_snapshot(cached), self._frozen_snapshot(frozen))

    def test_failed_role_checkpoint_publication_cannot_publish_observation(self):
        class FailedCheckpoint(ReplayCheckpoint):
            def remember(self, context, ledger, state):
                raise RuntimeError('checkpoint-failure')
        checkpoint = FailedCheckpoint()
        with self.assertRaisesRegex(RuntimeError, 'checkpoint-failure'):
            fixture._project(self.values, self.settings, self.now, self.balances, self.sources, checkpoint)
        self.assertEqual(checkpoint._task_observation_cache._entries, [])


if __name__ == '__main__':
    unittest.main()
