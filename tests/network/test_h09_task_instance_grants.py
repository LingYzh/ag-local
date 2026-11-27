from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from v5_server.business import h07_role_transactions as role, h07_settings_store as settings
from v5_server.business import h08_item_grants as grants, h09_receipts as receipts
from v5_server.business.h07_gear_rpc import _GrantedProvider
from v5_server.business.h09_runtime_state import mutation_receipts
from v5_server.business.h09_sqlite_store import SQLiteStateStore, StoreError, canonical, import_validated_legacy
from v5_server.business.h09_sqlite_schema import SCHEMA_SQL
from v5_server.business.h09_state_codec import encode_state, decode_state, schema_fingerprint
from v5_server.network.codec import Codec

NOW = 1_800_000_000
BINDING = {'session_config_sha256': '1' * 64, 'seed_sha256': '2' * 64, 'content_config_sha256': '3' * 64}


def seed():
    return {0: {'fresh_policy_version': 10}, 10503: {'timestamp': NOW},
            14009: {'hero_info_list': [], 'piece_list': [], 'archives': [], 'favorites': [], 'proposal_list': []},
            13009: {'equip_list': []}, 46011: {'servant_list': []},
            24009: {'user_chapter_list': [{'id': i, 'clear_times': 1} for i in range(1030001, 1030007)]},
            28001: {'assignment_list': []}}


class TaskInstanceGrantsTests(unittest.TestCase):
    def test_batch_reserves_once_and_validates_exact_shapes(self):
        class Store:
            def __init__(self): self.calls = []
            def next_instance_ids(self, namespace, count):
                self.calls.append((namespace, count))
                return list(range(40, 40 + count))
        class Plan: pass
        plan = Plan(); plan._settings_store = Store()
        txs = grants.build_task_grant_transactions(plan, {}, [32901, 32902, 32903], NOW)
        self.assertEqual(plan._settings_store.calls, [('equip', 3)])
        self.assertEqual([t['request']['equipment_uids'] for t in txs], [[40], [41], [42]])
        for invalid in (dict(txs[0], items=[{'id': 2, 'num': 1}]),
                        dict(txs[0], request={'equipment_uids': [40, 40], 'servant_uids': []}),
                        dict(txs[0], target_id=6001), dict(txs[0], extra=1)):
            with self.assertRaises(ValueError): grants.validate_task_instance_transaction(invalid)
        targets = role.allowed_role_targets(seed()[14009])
        targets = settings._copy_allowed_role_targets(targets)
        self.assertEqual(settings._normalize_role_transaction(txs[0], allowed_role_targets=targets,
            allowed_role_item_ids=set(), invalid_code='bad'), txs[0])
        with self.assertRaises(settings.SettingsStoreError):
            settings._normalize_role_transaction({'kind': 'task_reward', 'target_id': 32901, 'items': [], 'timestamp': NOW},
                allowed_role_targets={**targets, 'task_reward': {32901}}, allowed_role_item_ids=set(), invalid_code='bad')

    def test_projection_receipt_sqlite_and_cold_typed_state(self):
        values = seed(); tx = {'kind': 'task_instance_reward', 'target_id': 32901, 'items': [],
            'timestamp': NOW, 'request': {'servant_uids': [], 'equipment_uids': [1]}}
        overlay = {}
        _, balances, _, rewards = role.project_role_transactions(values, {'role_transactions': [tx]}, NOW,
            {40101: 0, 40802: 0}, {40101: 17009, 40802: 17009}, provider_overlays=overlay)
        self.assertEqual(balances, {40101: 1, 40802: 3})
        self.assertEqual(overlay[13009]['equip_list'][0]['prefab_id'], 310002)
        self.assertEqual(values[13009]['equip_list'], [])
        report = receipts.extract_transaction_batch({'role': [tx]}, role_results={('role', 1): rewards[0]},
                                                     role_highwater={'servant': 0, 'equipment': 0})
        self.assertEqual(report['unsupported'], [])
        self.assertEqual(report['role_highwater'], {'servant': 0, 'equipment': 1})
        self.assertEqual(report['receipts'][0]['source'], ('role', 1))
        self.assertEqual(report['receipts'][0]['family'], 'task_reward_permanent')
        codec = Codec.__new__(Codec)
        encoded = encode_state({'gear': _GrantedProvider(13009, overlay[13009])}, codec=codec, validate_root=False)
        state = {'format_version': 7, 'binding': BINDING, 'revision': 7, 'skins': {}, 'role_transactions': [],
                 'daily_sign_claims': [], 'seven_day_sign_claims': [], 'monthly_card_claims': []}
        domain = {'version': 1, 'ruleset_id': 'test', 'context_sha256': schema_fingerprint(),
                  'frontier': {'role': 1}, 'payload': encoded}
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'test.sqlite3'
            import_validated_legacy(path, schema_sql=SCHEMA_SQL, state=state, original_json=canonical(state),
                                    save_id='fixture', binding=BINDING, domains={})
            store = SQLiteStateStore(path, binding=BINDING, save_id='fixture')
            store.commit(expected_revision=7, fields={'skins': {}}, appended={'role': [tx]},
                         domains={'role': domain}, receipts=mutation_receipts(report['receipts']),
                         effects={('role', 1): {'test': True}})
            store.close()
            store = SQLiteStateStore(path, binding=BINDING, save_id='fixture')
            try:
                restored = decode_state(store.load_domain('role')['payload'], codec=codec, validate_root=False)
                self.assertEqual(restored['gear']._provider, overlay[13009])
                self.assertEqual(store._conn.execute('SELECT count(*) FROM claim_receipts').fetchone()[0], 1)
                with self.assertRaises(StoreError):
                    store.commit(expected_revision=8, fields={'skins': {}}, appended={'role': [tx]},
                                 domains={'role': domain}, receipts=mutation_receipts(report['receipts']),
                                 effects={('role', 1): {'test': True}})
                self.assertEqual(store.revision, 8)
            finally: store.close()

    def test_batch_projection_is_atomic_and_duplicate_uid_is_rejected(self):
        values = seed()
        class Store:
            def next_instance_ids(self, namespace, count): return list(range(1, count + 1))
        class Plan: _settings_store = Store()
        txs = grants.build_task_grant_transactions(Plan(), {}, [32901, 32902, 32903], NOW)
        overlay = {}
        _, balances, _, rows = role.project_role_transactions(values, {'role_transactions': txs}, NOW,
            {40101: 0, 40802: 0}, {40101: 17009, 40802: 17009}, provider_overlays=overlay)
        self.assertEqual([r['equip_id'] for r in overlay[13009]['equip_list']], [1, 2, 3])
        self.assertEqual(balances, {40101: 3, 40802: 9})
        self.assertEqual(len(rows), 3)
        bad = deepcopy(txs); bad[-1]['request']['equipment_uids'] = [1]
        with self.assertRaises(ValueError):
            role.project_role_transactions(values, {'role_transactions': bad}, NOW,
                {40101: 0, 40802: 0}, {40101: 17009, 40802: 17009})
        self.assertEqual(values[13009]['equip_list'], [])
        with self.assertRaises(ValueError):
            role.project_role_transactions(values, {'role_transactions': [txs[0], txs[0]]}, NOW,
                {40101: 0, 40802: 0}, {40101: 17009, 40802: 17009})

    def test_servant_grant_and_permanent_highwater(self):
        self.assertEqual(grants.task_instance_rewards(33000), [{'id': 2310001, 'num': 1}])
        result = grants.grant_rewards(seed()[14009], seed(), grants.task_instance_rewards(33000), NOW,
                                      servant_uids=[6])
        self.assertEqual(result.provider_updates[46011]['servant_list'][0]['uid'], 6)
        tx = {'kind': 'task_instance_reward', 'target_id': 33000, 'items': [], 'timestamp': NOW,
              'request': {'servant_uids': [6], 'equipment_uids': []}}
        delta = receipts.extract_role_capability_delta(tx, highwater={'servant': 5, 'equipment': 20})
        self.assertEqual(delta['highwater'], {'servant': 6, 'equipment': 20})
        with self.assertRaises(settings.SettingsStoreError):
            receipts.extract_role_capability_delta(tx, highwater={'servant': 6, 'equipment': 20})


if __name__ == '__main__': unittest.main()
