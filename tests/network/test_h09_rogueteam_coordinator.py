"""Synthetic finite providers through the real coordinator and typed receipts.

Balances here are test inputs, not an imported or native account's earnings.
"""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.network.test_h09_rogueteam_receipts import fixture, NOW
from v5_server.business import h07_role_transactions as role
from v5_server.business import h09_rogueteam_projector as mode
from v5_server.business import h09_receipts as receipts
from v5_server.business import h09_rogueteam_adapter as adapter
from v5_server.business.h09_runtime_state import mutation_receipts
from v5_server.business.h09_sqlite_store import (
    SQLiteStateStore, StoreError, canonical, import_validated_legacy)
from v5_server.business.h09_sqlite_schema import SCHEMA_SQL
from v5_server.business.h09_state_codec import encode_state, decode_state, schema_fingerprint
from v5_server.business.h09_confirmed_effects import (
    build_delta, capture_initial, verify_reconstruction)
from v5_server.network.codec import Codec


class RogueCoordinatorTests(unittest.TestCase):
    def _project(self, ids):
        projector, own, values, balances, sources = fixture()
        values[14009] = own
        values[24009] = {'user_chapter_list': []}
        tx = mode.make_intent(projector, 'point_claim',
            {'point_reward_id_list': ids}, NOW, own, values, balances, sources)
        proofs = {}

        def observe(position, transaction, before, after, proof_values):
            proofs[('role', position)] = {
                'transaction': deepcopy(transaction), 'before_projector': before,
                'after_projector': after, 'values': proof_values}

        overlays = {}
        result = role.project_role_transactions(values, {'role_transactions': [tx]}, NOW,
            balances, sources, provider_overlays=overlays, transition_observer=observe)
        return tx, values, proofs, overlays, result

    def test_secondary_profile_is_published_before_point_proof(self):
        tx, values, proofs, overlays, result = self._project([110140])
        self.assertEqual(result[0], values[14009])
        proof = proofs[('role', 1)]
        self.assertEqual(proof['values']['rogueteam_after_profile'], overlays[32009])
        self.assertNotEqual(proof['values']['rogueteam_after_profile'], values[32009])
        report = receipts.extract_transaction_batch({'role': [tx]},
            role_results={('role', 1): result[3][0]}, event_proofs=proofs)
        self.assertEqual(report['unsupported'], [])
        self.assertEqual(len(report['receipts']), 1)
        self.assertEqual(report['receipts'][0]['family'], 'rogueteam_point')

    def test_actual_sql_receipts_cold_state_and_confirmed_reconstruction(self):
        from tests.network.test_h09_rogueteam_receipts import SAVE
        tx, values, proofs, overlays, result = self._project(list(range(110101, 110161)))
        proof = proofs[('role', 1)]
        report = receipts.extract_transaction_batch({'role': [tx]},
            role_results={('role', 1): result[3][0]}, event_proofs=proofs)
        self.assertEqual(report['unsupported'], [])
        self.assertEqual(len(report['receipts']), 60)
        codec = Codec.__new__(Codec)
        before = {'mode': proof['before_projector'], 'own': values[14009],
                  'balances': proof['values']['rogueteam_before_balances'],
                  'sources': proof['values']['rogueteam_before_sources'], 'profile': values[32009]}
        after = {'mode': proof['after_projector'], 'own': result[0],
                 'balances': result[1], 'sources': result[2], 'profile': overlays[32009]}
        old_raw = encode_state(before, codec=codec, validate_root=False)
        new_raw = encode_state(after, codec=codec, validate_root=False)
        binding = {name: char * 64 for name, char in (
            ('session_config_sha256', '1'), ('seed_sha256', '2'), ('content_config_sha256', '3'))}
        state = {'format_version': 7, 'binding': binding, 'revision': 0,
                 'role_transactions': [], 'daily_sign_claims': [],
                 'seven_day_sign_claims': [], 'monthly_card_claims': []}
        domain = {'version': 1, 'ruleset_id': 'synthetic-rogueteam',
                  'context_sha256': schema_fingerprint(), 'frontier': {'role': 0}, 'payload': old_raw}
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'save.sqlite3'
            import_validated_legacy(path, schema_sql=SCHEMA_SQL, state=state,
                original_json=canonical(state), save_id=SAVE, binding=binding,
                domains={'synthetic-role': domain})
            store = SQLiteStateStore(path, binding=binding, save_id=SAVE)
            try:
                store.install_initial_checkpoint(capture_initial(store), schema_fingerprint())
                prepared = {'fields': {}, 'appended': {'role': [tx]}, 'indexes': [],
                    'receipts': mutation_receipts(report['receipts']),
                    'domains': {'synthetic-role': {**domain, 'frontier': {'role': 1}, 'payload': new_raw}}}
                delta = build_delta({'synthetic-role': old_raw}, {}, prepared, store.heads)
                effects = {('role', 1): {'format': 'ag-local-effect-v1', 'delta': delta}}
                store.commit(expected_revision=0, effects=effects, **prepared)
                self.assertEqual(verify_reconstruction(store)['commits'], 1)
                baseline = store.load_domain('synthetic-role')['payload']
                with self.assertRaisesRegex(StoreError, 'receipt-conflict'):
                    store.commit(expected_revision=1, effects=effects, **prepared)
                self.assertEqual(store.revision, 1)
                self.assertEqual(store.heads['role'].count, 1)
                self.assertEqual(store.load_domain('synthetic-role')['payload'], baseline)
            finally:
                store.close()
            store = SQLiteStateStore(path, binding=binding, save_id=SAVE)
            try:
                restored = decode_state(store.load_domain('synthetic-role')['payload'],
                    codec=codec, validate_root=False)
                self.assertEqual(restored['mode'].__dict__, after['mode'].__dict__)
                for field in ('own', 'balances', 'sources', 'profile'):
                    self.assertEqual(restored[field], after[field])
                plan = type('Plan', (), {'_sqlite_runtime': type('Runtime', (), {
                    'store': store, 'role_state': {'gear_projectors': {mode.REPLAY_KEY: restored['mode']}}
                })()})()
                self.assertEqual(adapter.context(plan)['indexed_points'], list(range(110101, 110161)))
                self.assertEqual(verify_reconstruction(store)['commits'], 1)
                # Omit DTO flags deliberately: the permanent key catalog alone
                # must still reject the same point tier after cold recovery.
                current, own, replay_values, balances, sources = fixture()
                replay_values[-88] = adapter.context(plan)
                with self.assertRaises(ValueError):
                    mode.make_intent(current, 'point_claim', {'point_reward_id_list': [110140]},
                        NOW, own, replay_values, balances, sources)
            finally:
                store.close()


if __name__ == '__main__':
    unittest.main()
