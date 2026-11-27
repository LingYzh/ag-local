from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import sqlite3
import struct
import tempfile
import unittest
import uuid
import zlib

from v5_server.business.h09_history import HistoryView
from v5_server.business.h09_sqlite_store import (
    SQLiteStateStore, StoreError, canonical, import_validated_legacy, fork_verified_save,
    encode_persisted_payload, decode_persisted_payload,
)

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = (ROOT / 'docs/refactor/validation/long-term-save-sqlite-schema-v1.sql').read_text('utf-8')
BINDING = {'session_config_sha256':'1'*64,'seed_sha256':'2'*64,'content_config_sha256':'3'*64}


def fixture(count=4,revision=7):
    return {'format_version':7,'binding':dict(BINDING),'revision':revision,
            'skins':{},'role_transactions':[{'kind':'fixture','target_id':1,'items':[],
                'timestamp':i+1} for i in range(count)],
            'daily_sign_claims':[],'seven_day_sign_claims':[],'monthly_card_claims':[]}


class SQLiteStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.path = self.root / 'save.sqlite3'
        self.state = fixture()
        self.original = canonical(self.state)
        import_validated_legacy(self.path,schema_sql=SCHEMA,state=self.state,
            original_json=self.original,save_id='fixture-save',binding=BINDING,
            domains={'wallet':self.domain({'balance':100})})
        self.store = SQLiteStateStore(self.path,binding=BINDING,save_id='fixture-save')

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    @staticmethod
    def domain(value):
        return {'version':1,'ruleset_id':'fixture-v1','context_sha256':'4'*64,
                'frontier':{'role':4},'payload':canonical(value)}

    def commit(self,*,revision=7,receipts=(),domains=None):
        return self.store.commit(expected_revision=revision,fields={'skins':{}},
            appended={'role':[{'kind':'fixture','target_id':2,'items':[],'timestamp':5}]},
            domains={'wallet':self.domain({'balance':101})} if domains is None else domains,
            receipts=receipts,effects={('role',1):{'balance_delta':1}})

    def test_index_overlay_is_detached_indexed_and_stale_after_commit(self):
        view = self.store.index_map('battles')
        view[1] = {'reward': 3}
        view[True] = {'reward': 4}
        copy = deepcopy(view)
        copy[1] = {'reward': 5}
        self.assertEqual(view[1], {'reward':3})
        self.store.commit(expected_revision=7,fields={'skins':{}},appended={},domains={},indexes=[view])
        with self.assertRaises(StoreError):
            len(view)
        current = self.store.index_map('battles')
        self.assertEqual(len(current),2)
        self.assertEqual(current.get_many([1,True,2]),[{'reward':3},{'reward':4},None])
        current[True] = {'reward': [7]}
        del current[1]
        batch = current.get_many([True, 1, True])
        self.assertEqual(batch, [{'reward': [7]}, None, {'reward': [7]}])
        batch[0]['reward'].clear()
        self.assertEqual(batch[2], {'reward': [7]})
        self.assertEqual(current[True], {'reward': [7]})
        self.assertEqual(self.store.metrics['history_rows_read'],0)
        self.store.close()
        self.store = SQLiteStateStore(self.path,binding=BINDING,save_id='fixture-save')
        self.assertEqual(self.store.index_map('battles')[1],{'reward':3})

    def test_typed_values_copy_and_set_update_survive_cold_reopen(self):
        view = self.store.index_map('typed')
        signature = ({1:('x',[True,2]), 'nested':{False:[1,2]}}, ('battle',3))
        view[1] = signature
        view[True] = ['distinct', (1,2)]
        clone = view.copy()
        clone[1] = ('changed',)
        self.assertEqual(view[1],signature)
        with self.assertRaises(TypeError):
            iter(view)
        granted = self.store.index_set('granted')
        granted.update([1,True,'1'])
        granted_copy = granted.copy()
        granted_copy.discard(1)
        self.assertIn(1,granted)
        keys = [1, True, '1', 4, 1]
        self.assertEqual(granted_copy.get_many(keys), [False, True, True, False, False])
        self.store.commit(expected_revision=7,fields={'skins':{}},appended={},domains={},indexes=[view,granted])
        with self.assertRaises(StoreError):
            granted.get_many(keys)
        current = self.store.index_set('granted')
        current.discard(True)
        current.add(4)
        queries = []
        self.store._conn.set_trace_callback(queries.append)
        try:
            self.assertEqual(current.get_many(keys), [True, False, True, True, True])
        finally:
            self.store._conn.set_trace_callback(None)
        self.assertEqual(sum('FROM index_entries' in query for query in queries), 1)
        self.store.close()
        self.store = SQLiteStateStore(self.path,binding=BINDING,save_id='fixture-save')
        loaded=self.store.index_map('typed')
        self.assertEqual(loaded[1],signature)
        self.assertIs(type(loaded[1]),tuple)
        self.assertIs(type(loaded[1][0][1]),tuple)
        self.assertEqual(loaded[True],['distinct',(1,2)])
        self.assertEqual(self.store.index_set('granted').get_many([1,True,'1']),[True,True,True])

    def test_invalid_index_encoding_is_rejected(self):
        view = self.store.index_map('typed')
        with self.assertRaises(StoreError):
            view['bad'] = {'x':object()}
        view['good'] = (1,2)
        self.store.commit(expected_revision=7,fields={'skins':{}},appended={},domains={},indexes=[view])
        self.store._conn.execute('UPDATE index_entries SET value_payload=?',(b'[1,2]',))
        with self.assertRaises(StoreError):
            self.store.index_map('typed')['good']
        with self.assertRaises(StoreError):
            self.store.index_map('typed').get_many(['absent', 'good'])

    def test_latest_facts_and_current_domain_requirement(self):
        rows = self.store.query_latest_facts('role',kinds=['fixture','missing'],limit=2)
        self.assertEqual([seq for seq,_ in rows],[4,3])
        self.assertEqual(self.store.metrics['history_rows_read'],2)
        self.store.commit(expected_revision=7,fields={'skins':{}},appended={},domains={})
        self.assertIsNotNone(self.store.load_domain('wallet'))
        with self.assertRaises(StoreError):
            self.store.load_domain('wallet',require_current=True)

    def test_index_page_merges_candidate_and_paginates_without_fact_reads(self):
        initial = self.store.index_map('pending')
        for n in range(150):
            initial[f'{n:020d}'] = {'id':n}
        self.store.commit(expected_revision=7,fields={'skins':{}},appended={},domains={},indexes=[initial])
        view = self.store.index_map('pending')
        del view[f'{0:020d}']
        del view[f'{126:020d}']
        view[f'{150:020d}'] = {'id':150}
        view[f'{151:020d}'] = {'id':151}
        view[f'{2:020d}'] = {'id':2000}
        first = view.page(limit=128)
        second = view.page(after_key=first[-1][0],limit=128)
        self.assertEqual([int(k) for k,_ in first+second],[n for n in range(152) if n not in (0,126)])
        self.assertEqual(dict(first)[f'{2:020d}'],{'id':2000})
        self.assertEqual(len(first),128)
        self.assertEqual(self.store.metrics['history_rows_read'],0)
        self.assertEqual(self.store.index_map('missing').page(limit=5),[])
        with self.assertRaises(StoreError):
            view.page(limit=129)
        self.store.commit(expected_revision=8,fields={'skins':{}},appended={},domains={},indexes=[view])
        with self.assertRaises(StoreError):
            view.page(limit=1)
        self.store.close()
        self.store = SQLiteStateStore(self.path,binding=BINDING,save_id='fixture-save')
        self.assertEqual(self.store.index_map('pending').page(limit=1),[(f'{1:020d}',{'id':1})])

    def test_index_page_rejects_large_candidate_overlay(self):
        view = self.store.index_map('pending')
        for n in range(129):
            view[f'{n:020d}'] = n
        with self.assertRaises(StoreError) as caught:
            view.page(limit=1)
        self.assertEqual(caught.exception.code,'sqlite-save-index-overlay-too-large')

    def test_reverse_index_page_uses_index_and_merges_overlay(self):
        initial = self.store.index_map('ordered')
        for n in range(160):
            initial[f'{n:010d}:{n:020d}'] = n
        self.store.commit(expected_revision=7,fields={'skins':{}},appended={},domains={},indexes=[initial])
        view = self.store.index_map('ordered')
        del view[f'{159:010d}:{159:020d}']
        del view[f'{35:010d}:{35:020d}']
        view[f'{161:010d}:{161:020d}'] = 161
        view[f'{40:010d}:{40:020d}'] = 4000
        first = view.page(limit=128,reverse=True)
        second = view.page(after_key=first[-1][0],limit=128,reverse=True)
        self.assertEqual([int(key[:10]) for key,_ in first+second],
                         [n for n in [161,*range(159,-1,-1)] if n not in (159,35)])
        self.assertEqual(dict(first+second)[f'{40:010d}:{40:020d}'],4000)
        self.assertEqual(self.store.metrics['history_rows_read'],0)
        plan = self.store._conn.execute('EXPLAIN QUERY PLAN SELECT item_key,value_payload FROM index_entries WHERE namespace=? AND item_key>=? AND item_key<? ORDER BY item_key DESC LIMIT ?',('ordered','["str",','["str"-',128)).fetchall()
        self.assertTrue(any('SEARCH' in row[3] and 'INDEX' in row[3] for row in plan))
        self.store.commit(expected_revision=8,fields={'skins':{}},appended={},domains={},indexes=[view])
        with self.assertRaises(StoreError):
            view.page(limit=1,reverse=True)

    def test_import_seal_state_is_readable_and_survives_reopen(self):
        self.assertFalse(self.store.is_import_sealed())
        self.store.install_import_domains({'new':self.domain({'n':1})})
        self.store.seal_import()
        self.assertTrue(self.store.is_import_sealed())
        self.store.close()
        self.store = SQLiteStateStore(self.path,binding=BINDING,save_id='fixture-save',readonly=True)
        self.assertTrue(self.store.is_import_sealed())

    def test_automatic_compaction_batches_records_without_advancing_revision(self):
        original = list(self.store.snapshot()['role_transactions'])
        generation = self.store._conn.execute('SELECT maintenance_generation FROM save_meta').fetchone()
        self.assertEqual(self.store.compact('role', max_records=4, hot_tail=1, wait_for_batch=True), 0)
        self.assertEqual(self.store._conn.execute('SELECT maintenance_generation FROM save_meta').fetchone(), generation)
        self.assertEqual(self.store.compact('role', max_records=4, hot_tail=0, wait_for_batch=True), 4)
        self.assertEqual(self.store.revision, 7)
        self.assertEqual(list(self.store.snapshot()['role_transactions']), original)
        self.store.full_verify()

    def test_large_hot_record_can_form_its_own_automatic_block(self):
        record = {'kind':'fixture', 'note':'x' * (256 * 1024)}
        self.store.commit(expected_revision=7, fields={'skins':{}}, appended={'role':[record]},
                          domains={}, effects={('role',1):{}})
        self.assertEqual(self.store.compact('role', hot_tail=0, wait_for_batch=True), 5)
        self.assertEqual(list(self.store.snapshot()['role_transactions'])[-1], record)

    def test_previous_domain_payloads_check_existing_rows_across_batches(self):
        names = [f'missing:{i}' for i in range(128)] + ['wallet']
        self.assertEqual(self.store.load_previous_payloads(names), {'wallet':canonical({'balance':100})})
        self.store._conn.execute("UPDATE domain_states SET payload=? WHERE domain='wallet'", (b'{}',))
        with self.assertRaisesRegex(StoreError, 'domain-invalid'):
            self.store.load_previous_payloads(names)

    def test_compaction_rollback_and_cold_read(self):
        def fail(_):
            raise RuntimeError('injected')
        with self.assertRaises(RuntimeError):
            self.store.compact('role',hot_tail=0,fault=fail)
        self.assertEqual(self.store._conn.execute('SELECT COUNT(*) FROM cold_blocks').fetchone()[0],0)
        self.assertEqual(self.store.compact('role',hot_tail=0),4)
        self.assertEqual(self.store.revision,7)
        self.assertEqual(list(self.store.snapshot()['role_transactions']),self.state['role_transactions'])
        self.assertTrue(self.store.full_verify())

    def test_idle_compaction_uses_hot_index_after_a_large_cold_prefix(self):
        state = fixture(10001)
        path = self.root / 'cold-prefix.sqlite3'
        import_validated_legacy(path,state=state,original_json=canonical(state),
            save_id='cold-prefix',binding=BINDING,domains={})
        with SQLiteStateStore(path,binding=BINDING,save_id='cold-prefix') as store:
            while store.compact('role',hot_tail=64):
                pass
            sql = ('SELECT stream_seq,hot_payload,payload_sha256,payload_raw_bytes '
                   'FROM journal_records WHERE stream=? AND stream_seq<=? '
                   'AND hot_payload IS NOT NULL ORDER BY stream_seq LIMIT ?')
            plan = store._conn.execute('EXPLAIN QUERY PLAN ' + sql,('role',9937,64)).fetchall()
            self.assertTrue(any('journal_hot' in str(row) for row in plan),plan)
            ticks = []
            def bounded_work():
                ticks.append(1)
                return int(len(ticks) > 30)
            store._conn.set_progress_handler(bounded_work,100)
            try:
                self.assertEqual(store.compact('role',hot_tail=64),0)
            finally:
                store._conn.set_progress_handler(None,0)
            self.assertLessEqual(len(ticks),30)
    def test_compaction_corrupt_block_is_rejected(self):
        self.store.compact('role',hot_tail=0)
        self.store._conn.execute("UPDATE cold_blocks SET payload=CAST(payload || x'00' AS BLOB)")
        with self.assertRaises(StoreError):
            self.store.snapshot()['role_transactions'][0]

    def test_compaction_rejects_trailing_compressed_data_even_with_matching_hash(self):
        self.store.compact('role',hot_tail=0)
        payload = self.store._conn.execute('SELECT payload FROM cold_blocks').fetchone()[0] + b'junk'
        self.store._conn.execute('UPDATE cold_blocks SET payload=?,packed_sha256=?',(payload,sha256(payload).hexdigest()))
        with self.assertRaises(StoreError):
            self.store.snapshot()['role_transactions'][0]

    def test_legacy_import_preserves_source_less_seed_receipt_and_index(self):
        path=self.root/'seed.sqlite3'
        receipt={'key':'seed-1','family':'login','input_sha256':'5'*64,
                 'source':None,'origin':'legacy_seed','result':{'claimed':True}}
        import_validated_legacy(path,state=self.state,original_json=self.original,save_id='seed',binding=BINDING,
            domains={},receipts=[receipt],indexes=[{'namespace':'granted','kind':'set','entries':[(99,True)]}])
        with SQLiteStateStore(path,binding=BINDING,save_id='seed') as store:
            self.assertEqual(store.receipt('seed-1')['result'],{'claimed':True})
            self.assertIn(99,store.index_set('granted'))
            self.assertEqual(len(store.index_set('granted')),1)

    def test_fact_query_and_effects_required(self):
        self.assertEqual([seq for seq,_ in self.store.query_facts('role',kind='fixture',after_seq=1,limit=2)],[2,3])
        with self.assertRaises(StoreError):
            self.store.commit(expected_revision=7,fields={},appended={'role':[{'kind':'fixture'}]},domains={})
        self.assertEqual(self.store.revision,7)

    def test_snapshot_and_deepcopy_do_not_read_history(self):
        value = self.store.snapshot()
        copied = deepcopy(value)
        self.assertEqual(self.store.metrics['history_rows_read'],0)
        self.assertIsInstance(value['role_transactions'],HistoryView)
        copied['role_transactions'].append({'kind':'new'})
        self.assertEqual(len(value['role_transactions']),4)
        self.assertEqual(len(copied['role_transactions']),5)
        self.assertEqual(self.store.metrics['history_rows_read'],0)

    def test_payload_envelope_is_bounded_and_raw_compatible(self):
        raw=canonical({'message':'abc'*10000})
        packed=encode_persisted_payload(raw)
        self.assertLess(len(packed),len(raw)//10)
        self.assertEqual(decode_persisted_payload(packed),raw)
        self.assertEqual(decode_persisted_payload(b'{"legacy":true}'),b'{"legacy":true}')
        magic=b'\x00AGZ1'
        bad = [b'\x00BAD', packed+b'trailing', packed[:12],
               magic+struct.pack('>I',0xFFFFFFFF)+b'x'*32+zlib.compress(b'x'),
               magic+struct.pack('>I',1)+b'x'*32+zlib.compress(b'x'),
               magic+struct.pack('>I',1)+sha256(b'x').digest()+zlib.compress(b'x'*100000)]
        for value in bad:
            with self.subTest(prefix=value[:8]):
                with self.assertRaises(StoreError):
                    decode_persisted_payload(value)

    def test_compressed_domains_effects_and_checkpoint_cold_reopen(self):
        from v5_server.business.h09_confirmed_effects import capture_initial
        self.store.install_initial_checkpoint(capture_initial(self.store),'6'*64)
        raw=canonical({'text':'repeat'*10000})
        effect={'text':'same'*10000}
        domain=self.domain({'text':'repeat'*10000})
        self.store.commit(expected_revision=7,fields={'skins':{}},
            appended={'role':[{'kind':'fixture','timestamp':9}]},domains={'wallet':domain},
            effects={('role',1):effect})
        packed,raw_hash=self.store._conn.execute("SELECT payload,payload_sha256 FROM domain_states WHERE domain='wallet'").fetchone()
        effect_bytes,effect_hash=self.store._conn.execute('SELECT effect_payload,effect_sha256 FROM journal_records WHERE effect_payload IS NOT NULL').fetchone()
        self.assertEqual(sha256(packed).hexdigest(),raw_hash)
        self.assertEqual(sha256(effect_bytes).hexdigest(),effect_hash)
        self.assertEqual(decode_persisted_payload(effect_bytes),canonical(effect))
        self.assertEqual(self.store.metrics['domain_bytes_written'],len(packed))
        self.assertEqual(self.store.metrics['effect_bytes_written'],len(effect_bytes))
        self.assertLess(len(packed),len(raw)//10)
        self.store.close()
        self.store=SQLiteStateStore(self.path,binding=BINDING,save_id='fixture-save')
        self.assertEqual(self.store.load_domain('wallet')['payload'],raw)

    def test_candidate_tail_reads_only_requested_committed_range(self):
        value = self.store.snapshot()['role_transactions']
        value.append({'kind':'candidate'})
        self.assertEqual(value[-1],{'kind':'candidate'})
        self.assertEqual(list(value.iter_pending()),[{'kind':'candidate'}])
        self.assertEqual(self.store.metrics['history_rows_read'],0)
        self.assertEqual(value[2:4],self.state['role_transactions'][2:4])
        self.assertEqual(self.store.metrics['history_rows_read'],2)

    def test_materialized_domain_and_current_header_survive_cold_reopen(self):
        self.commit()
        self.assertEqual(self.store.metrics['records_written'],1)
        self.assertEqual(self.store.metrics['history_rows_read'],0)
        self.store.close()
        self.store = SQLiteStateStore(self.path,binding=BINDING,save_id='fixture-save')
        state = self.store.snapshot()
        self.assertEqual(state['revision'],8)
        self.assertEqual(len(state['role_transactions']),5)
        self.assertEqual(self.store.load_domain('wallet')['payload'],canonical({'balance':101}))
        self.assertEqual(self.store.metrics['history_rows_read'],0)

    def test_revision_conflict_does_not_publish_candidate(self):
        with self.assertRaises(StoreError):
            self.commit(revision=6)
        self.assertEqual(self.store.snapshot()['revision'],7)
        self.assertEqual(self.store.load_domain('wallet')['payload'],canonical({'balance':100}))

    def test_receipt_unique_failure_rolls_back_facts_domains_and_revision(self):
        receipt={'key':'["fixture","one"]','family':'fixture','input_sha256':'5'*64,
                 'source':('role',1),'result':{'num':1}}
        self.commit(receipts=[receipt])
        with self.assertRaises(StoreError) as caught:
            self.commit(revision=8,receipts=[receipt],domains={'wallet':self.domain({'balance':999})})
        self.assertEqual(caught.exception.code,'sqlite-save-receipt-conflict')
        self.assertEqual(self.store.snapshot()['revision'],8)
        self.assertEqual(len(self.store.snapshot()['role_transactions']),5)
        self.assertEqual(self.store.load_domain('wallet')['payload'],canonical({'balance':101}))
        self.assertEqual(self.store.receipt(receipt['key'])['result'],{'num':1})

    def test_receipt_batch_is_bounded_keyed_and_detached(self):
        key = '["fixture","one"]'
        self.commit(receipts=[{'key':key, 'family':'fixture', 'input_sha256':'5'*64,
                               'source':('role',1), 'result':{'items':[1]}}])
        traced = []
        self.store._conn.set_trace_callback(traced.append)
        try:
            found = self.store.receipts_by_key([key, 'missing', key])
        finally:
            self.store._conn.set_trace_callback(None)
        queries = [sql for sql in traced if 'FROM claim_receipts' in sql]
        self.assertEqual(len(queries), 1)
        self.assertIn('WHERE receipt_key IN', queries[0])
        self.assertEqual(found, {key: self.store.receipt(key)})
        found[key]['result']['items'].clear()
        self.assertEqual(self.store.receipts_by_key([key])[key]['result'], {'items':[1]})
        self.assertEqual(self.store.receipts_by_key([]), {})
        for invalid in ([key] * 129, key, [''], [3]):
            with self.assertRaisesRegex(StoreError, 'receipt-key-invalid'):
                self.store.receipts_by_key(invalid)

    def test_readonly_reader_cannot_write(self):
        with SQLiteStateStore(self.path,binding=BINDING,save_id='fixture-save',readonly=True) as reader:
            self.assertEqual(reader.snapshot()['revision'],7)
            with self.assertRaises(StoreError):
                reader.commit(expected_revision=7,fields={},appended={},domains={})

    def test_second_writer_is_rejected(self):
        with self.assertRaises(StoreError):
            SQLiteStateStore(self.path,binding=BINDING,save_id='fixture-save')

    def test_request_index_reads_recheck_before_publish_and_reply(self):
        for attempt_commit in (True, False):
            with self.subTest(attempt_commit=attempt_commit):
                with self.assertRaisesRegex(StoreError, 'external-change'):
                    with self.store.request_index_reads():
                        view = self.store.index_set('rewards')
                        self.assertNotIn(2, view)
                        external = sqlite3.connect(self.path, isolation_level=None)
                        try:
                            external.execute('UPDATE save_meta SET maintenance_generation=maintenance_generation+1')
                        finally:
                            external.close()
                        if attempt_commit:
                            self.commit()
                self.store.close()
                self.store = SQLiteStateStore(self.path, binding=BINDING, save_id='fixture-save')
                self.assertEqual(self.store.revision, 7)

    def test_external_writer_invalidates_open_owner(self):
        external=sqlite3.connect(self.path,isolation_level=None)
        try:
            external.execute('UPDATE save_meta SET maintenance_generation=1')
        finally:
            external.close()
        with self.assertRaises(StoreError):
            self.store.snapshot()

    def test_wrong_identity_or_binding_is_rejected(self):
        with self.assertRaises(StoreError):
            SQLiteStateStore(self.path,binding=BINDING,save_id='other',readonly=True)
        changed=dict(BINDING,seed_sha256='6'*64)
        with self.assertRaises(StoreError):
            SQLiteStateStore(self.path,binding=changed,save_id='fixture-save',readonly=True)

    def test_backup_and_full_verification(self):
        self.commit()
        self.assertTrue(self.store.full_verify())
        target=self.root/'backup.sqlite3'
        self.store.backup(target)
        with SQLiteStateStore(target,binding=BINDING,save_id='fixture-save',readonly=True) as reader:
            self.assertTrue(reader.full_verify())
            self.assertEqual(reader.snapshot()['revision'],8)
            self.assertEqual(reader.load_domain('wallet')['payload'],canonical({'balance':101}))
        with self.assertRaises(StoreError):
            self.store.backup(target)

    def test_legacy_import_never_overwrites_existing_target(self):
        before=self.path.read_bytes()
        with self.assertRaises(FileExistsError):
            import_validated_legacy(self.path,schema_sql=SCHEMA,state=self.state,
                original_json=self.original,save_id='fixture-save',binding=BINDING,domains={})
        self.assertEqual(self.path.read_bytes(),before)

    def test_verified_fork_preserves_progress_and_source_bytes(self):
        from v5_server.business.h09_confirmed_effects import capture_initial, build_delta
        from v5_server.business.h09_state_codec import schema_fingerprint
        self.store.install_import_domains({'large':self.domain({'text':'initial'*10000})})
        self.store.install_initial_checkpoint(capture_initial(self.store),schema_fingerprint())
        view = self.store.index_map('test-index')
        view['key'] = ('value',3,'later'*10000)
        receipt={'key':'test','family':'test','input_sha256':'5'*64,
                 'source':('role',1),'result':{'claimed':True}}
        appended={'role':[{'kind':'fixture','timestamp':5}]}
        prepared={'fields':{'skins':{}},'domains':{},'appended':appended,'receipts':[receipt],'indexes':[view]}
        delta=build_delta({}, {'skins':{}}, prepared, self.store.heads)
        self.store.commit(expected_revision=7,fields=prepared['fields'],appended=appended,domains={},
            receipts=[receipt],effects={('role',1):{'format':'ag-local-effect-v1','delta':delta}},indexes=[view])
        checkpoint=self.store._conn.execute('SELECT payload FROM projection_checkpoints').fetchone()[0]
        effect=self.store._conn.execute('SELECT effect_payload FROM journal_records WHERE effect_payload IS NOT NULL').fetchone()[0]
        self.assertTrue(checkpoint.startswith(b'\x00AGZ1'))
        self.assertTrue(effect.startswith(b'\x00AGZ1'))
        self.store.compact('role',hot_tail=0)
        old_commit=self.store.commit_id
        self.store.close()
        before=sha256(self.path.read_bytes()).hexdigest()
        target=self.root/'fork.sqlite3'
        target_id=str(uuid.uuid4())
        manifest=fork_verified_save(self.path,target,binding=BINDING,source_save_id='fixture-save',
                                    target_save_id=target_id,baseline_sha256=sha256(self.original).hexdigest())
        self.assertEqual(sha256(self.path.read_bytes()).hexdigest(),before)
        self.assertEqual(manifest['revision'],'8')
        self.assertEqual(manifest['commit_id'],old_commit)
        with SQLiteStateStore(target,binding=BINDING,save_id=target_id,readonly=True) as fork:
            self.assertEqual(fork.revision,8)
            self.assertTrue(fork.is_import_sealed())
            self.assertEqual(fork.index_map('test-index')['key'],('value',3,'later'*10000))
            self.assertEqual(fork.receipt('test')['result'],{'claimed':True})
            self.assertEqual(len(list(fork.snapshot()['role_transactions'])),5)
            self.assertTrue(fork.full_verify())
        self.store = SQLiteStateStore(self.path,binding=BINDING,save_id='fixture-save')
        self.assertEqual(self.store.commit_id,old_commit)

    def test_fork_rejects_unsealed_active_mismatch_and_existing_target(self):
        target=self.root/'fork.sqlite3'
        args=dict(binding=BINDING,source_save_id='fixture-save',target_save_id=str(uuid.uuid4()),
                  baseline_sha256=sha256(self.original).hexdigest())
        with self.assertRaises(StoreError):
            fork_verified_save(self.path,target,**args)  # live owner
        self.store.close()
        with self.assertRaises(StoreError):
            fork_verified_save(self.path,target,**args)  # unsealed
        self.assertFalse(target.exists())
        self.store=SQLiteStateStore(self.path,binding=BINDING,save_id='fixture-save')

        self.store.seal_import()
        self.store.close()
        with self.assertRaises(StoreError):
            fork_verified_save(self.path,target,**args)  # missing initial checkpoint
        self.assertFalse(target.exists())
        with self.assertRaises(StoreError):
            fork_verified_save(self.path,target,**dict(args,baseline_sha256='0'*64))
        self.assertFalse(target.exists())
        target.write_bytes(b'untouched')
        with self.assertRaises(StoreError):
            fork_verified_save(self.path,target,**args)
        self.assertEqual(target.read_bytes(),b'untouched')
        self.store=SQLiteStateStore(self.path,binding=BINDING,save_id='fixture-save')

    def test_import_records_explicit_replay_semantic_digest(self):
        path=self.root/'replay.sqlite3'
        import_validated_legacy(path,state=self.state,original_json=self.original,save_id='replay',
            binding=BINDING,domains={},replay_sha256='a'*64)
        conn=sqlite3.connect(path)
        try:
            normalized,replay=conn.execute('SELECT normalized_sha256,replay_sha256 FROM legacy_imports').fetchone()
        finally:
            conn.close()
        self.assertEqual(replay,'a'*64)
        self.assertEqual(normalized,sha256(canonical(self.state)).hexdigest())

    def test_install_import_domains_is_atomic_idempotent_and_sealable(self):
        original = self.domain({'balance':100})
        self.store.install_import_domains({'wallet':original,'new':self.domain({'n':1})})
        self.store.install_import_domains({'wallet':original})
        with self.assertRaises(StoreError):
            self.store.install_import_domains({'another':original,'wallet':self.domain({'balance':2})})
        self.assertIsNone(self.store.load_domain('another'))
        self.assertEqual(self.store.revision,7)
        self.store.seal_import()
        with self.assertRaises(StoreError):
            self.store.install_import_domains({'another':original})

    def test_install_initial_checkpoint_is_guarded_and_idempotent(self):
        from v5_server.business.h09_confirmed_effects import capture_initial
        self.assertIsNone(self.store.initial_checkpoint_header())
        snapshot = capture_initial(self.store)
        self.store.install_initial_checkpoint(snapshot,'6'*64)
        header = self.store.initial_checkpoint_header()
        self.assertEqual(header['context_sha256'],'6'*64)
        self.assertEqual(header['frontier']['role'],4)
        self.assertEqual(self.store.metrics['history_rows_read'],0)
        with self.assertRaises(sqlite3.IntegrityError):
            self.store._conn.execute('UPDATE projection_checkpoints SET payload=payload')
        with self.assertRaises(sqlite3.IntegrityError):
            self.store._conn.execute('DELETE FROM projection_checkpoints')
        self.store.install_initial_checkpoint(deepcopy(snapshot),'6'*64)
        invalid = deepcopy(snapshot)
        invalid['heads']['role']['count'] += 1
        with self.assertRaises(StoreError):
            self.store.install_initial_checkpoint(invalid,'6'*64)
        with self.assertRaises(StoreError):
            self.store.install_initial_checkpoint(snapshot,'7'*64)
        self.assertEqual(self.store._conn.execute('SELECT COUNT(*) FROM projection_checkpoints').fetchone()[0],1)
        self.store.seal_import()
        with self.assertRaises(StoreError):
            self.store.install_initial_checkpoint(snapshot,'6'*64)

    def test_fork_rejects_opaque_checkpoint(self):
        self.store._conn.execute('INSERT INTO projection_checkpoints VALUES (?,?,?,?,?,?,?,?,?)',
            ('opaque',self.store.commit_id,1,'6'*64,b'{}',b'{}',b'{}',sha256(b'{}').hexdigest(),'versioned-state-and-tail-v1'))
        self.store.seal_import()
        self.store.close()
        target=self.root/'opaque.sqlite3'
        with self.assertRaises(StoreError):
            fork_verified_save(self.path,target,binding=BINDING,source_save_id='fixture-save',
                               target_save_id=str(uuid.uuid4()),baseline_sha256=sha256(self.original).hexdigest())
        self.assertFalse(target.exists())
        self.store=SQLiteStateStore(self.path,binding=BINDING,save_id='fixture-save')

    def test_history_metadata_has_no_1024_record_limit(self):
        self.store.close()
        path=self.root/'large.sqlite3'
        state=fixture(10001)
        import_validated_legacy(path,schema_sql=SCHEMA,state=state,
            original_json=canonical(state),save_id='large',binding=BINDING,domains={})
        with SQLiteStateStore(path,binding=BINDING,save_id='large') as store:
            snapshot=store.snapshot()
            self.assertEqual(len(snapshot['role_transactions']),10001)
            self.assertEqual(store.metrics['history_rows_read'],0)
            copied=deepcopy(snapshot)
            self.assertEqual(copied['role_transactions'].head.count,10001)
            self.assertEqual(store.metrics['history_rows_read'],0)

    def test_uint64_revision_does_not_round_through_sql_number(self):
        self.store.close()
        path=self.root/'uint64.sqlite3'
        state=fixture(0,0xFFFFFFFFFFFFFFFF)
        import_validated_legacy(path,schema_sql=SCHEMA,state=state,
            original_json=canonical(state),save_id='maximum',binding=BINDING,domains={})
        with SQLiteStateStore(path,binding=BINDING,save_id='maximum') as store:
            self.assertEqual(store.snapshot()['revision'],0xFFFFFFFFFFFFFFFF)
            with self.assertRaises(StoreError):
                store.commit(expected_revision=0xFFFFFFFFFFFFFFFF,fields={},appended={},domains={})


if __name__=='__main__':
    unittest.main()
