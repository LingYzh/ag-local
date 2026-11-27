"""Temporary-SQLite actual-login integration; no deployed data is opened."""
from contextlib import ExitStack
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import tempfile, threading, unittest

from v5_server.business import h09_actual_login as actual, h08_accumulate_sign as accumulate
from v5_server.business.h09_receipts import extract_transaction_batch
from v5_server.business.h09_runtime_state import mutation_receipts
from v5_server.business.h07_gear_rpc import ReplayCheckpoint
from v5_server.business.h07_settings_store import SettingsStoreError
from v5_server.business.h09_confirmed_effects import _DomainDocumentCache, capture_initial,verify_reconstruction
from v5_server.business.h09_history import HistoryView
from v5_server.business.h09_runtime_state import SQLiteRuntimeState
from v5_server.business.h07_task_rewards import TaskProjector
from v5_server.business.h09_settings_store import SQLiteSettingsStore
from v5_server.business.h09_sqlite_schema import SCHEMA_SQL
from v5_server.business.h09_sqlite_store import SQLiteStateStore,StoreError,canonical,import_validated_legacy
from v5_server.business.h09_state_codec import schema_fingerprint

BINDING={'session_config_sha256':'1'*64,'seed_sha256':'2'*64,'content_config_sha256':'3'*64}
BASE=int(datetime(2026,11,9,21,tzinfo=timezone.utc).timestamp())


class LoginIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'save.sqlite3'
        self.seed_provider=None;self.seed_format=6
        self.create_database();self.open_adapter()
        self.patches=ExitStack();self.addCleanup(self.patches.close)
        self.patches.enter_context(patch.object(HistoryView,'__iter__',side_effect=AssertionError('history scan')))
        self.patches.enter_context(patch.object(ReplayCheckpoint,'_fingerprint',side_effect=AssertionError('prefix hash')))

    def create_database(self):
        state={'format_version':7,'binding':BINDING,'revision':7,'skins':{},'role_transactions':[],
               'daily_sign_claims':[],'seven_day_sign_claims':[],'monthly_card_claims':[]}
        meta={'version':1,'ruleset_id':'fixture','context_sha256':schema_fingerprint(),
              'frontier':{k:0 for k in ('role','daily','seven','monthly','settings','login')}}
        domains={name:{**meta,'payload':canonical(payload)} for name,payload in
                 (('runtime-state',{'manifest':1}),('claims',{}),('fields',{'skins':{}}),('metadata',{}))}
        import_validated_legacy(self.path,schema_sql=SCHEMA_SQL,state=state,original_json=canonical(state),
                                save_id='fixture',binding=BINDING,domains=domains)
        with SQLiteStateStore(self.path,binding=BINDING,save_id='fixture') as store:
            store.install_initial_checkpoint(capture_initial(store),schema_fingerprint());store.seal_import()

    def open_adapter(self):
        store=SQLiteSettingsStore.__new__(SQLiteSettingsStore)
        store._path=self.path;store._mutex=threading.RLock();store._closed=False;store._login_token=None
        store.maintenance_error=None;store.backend=SQLiteStateStore(self.path,binding=BINDING,save_id='fixture')
        records=[] if self.seed_provider is None else [{'command':17027,'values':self.seed_provider}]
        store.plan=SimpleNamespace(_seed={'format_version':self.seed_format,'records':records},
            _daily_sign_seed_day=date(2026,11,10),_claim_day_start=lambda day:BASE,_now=lambda:BASE)
        # Match the real plan's role-provider seed view; this fixture omits
        # passport, idol, and home providers, so their maintenance stays inert.
        store.plan._role_replay_values=lambda settings,now: {
            row['command']:row['values'] for row in store.plan._seed['records']}
        runtime=SQLiteRuntimeState.__new__(SQLiteRuntimeState)
        runtime.legacy_engraving_ids = set()
        runtime._engraving_index_ready = True
        runtime._engraving_index_checked = True
        runtime.plan=store.plan;runtime.store=store.backend;runtime.codec=SimpleNamespace(manifest_sha256=schema_fingerprint())
        runtime.role_state={'gear_projectors':{},'balances':{38:100},'sources':{38:15009}}
        # The fixture bypasses SQLiteRuntimeState.__init__/StateParts.decode,
        # so provide the same typed task root that projection_time reads on a
        # real runtime. Keep the real projector and an empty generated task set.
        runtime.task_state={'projector':TaskProjector({10503:{'timestamp':BASE},
            28001:{'assignment_list':[]}}),'balances':{},'sources':{}}
        runtime.fields={'skins':{}};runtime.domain_payloads={}
        runtime.domain_document_cache = _DomainDocumentCache()
        for name in ('runtime-state','claims','fields','metadata'):
            runtime.domain_payloads[name]=store.backend.load_domain(name)['payload']
        runtime._actual_login_candidate=None;runtime._candidate_indexes={};runtime.event_proofs={}
        # Only the unrelated materialized role projector is stubbed; domain
        # persistence, candidate tokens, effects and the SQL writer are real.
        def prepare_fields(settings):
            frontier={k:h.count for k,h in store.backend.heads.items()}
            domains={name:{'version':1,'ruleset_id':'fixture','context_sha256':schema_fingerprint(),
                           'frontier':frontier,'payload':runtime.domain_payloads[name]}
                     for name in ('runtime-state','claims','fields','metadata')}
            return {'fields':{'skins':{}},'domains':domains,'receipts':[],'indexes':[]}
        runtime._prepare_fields=prepare_fields
        runtime.prepare_login=lambda settings,now,prepared=None: prepared if prepared is not None else prepare_fields(settings)
        runtime.attach_period_facts=lambda prepared,appended,now:None
        def publish(prepared):
            runtime.domain_payloads.update({k:v['payload'] for k,v in prepared['domains'].items()})
        runtime.publish=publish;runtime.discard_candidates=lambda:None
        runtime._reload_actual_login();store.runtime=runtime;self.adapter=store

    def close_adapter(self):
        if not self.adapter._closed:self.adapter.close()

    def tearDown(self):self.close_adapter()

    def observe(self,now):
        with self.adapter.actual_login_transaction(now) as token:
            provider=self.adapter.runtime.actual_login_provider()
            token['request_token']['preflight']=True
            self.adapter.commit_actual_login(token)
            return provider,token['fact']

    def test_first_same_day_cold_gap_rollback_and_reconstruction(self):
        provider,fact=self.observe(BASE);self.assertEqual(provider['login_days'],1);self.assertEqual(fact['after'],1)
        rev=self.adapter.snapshot()['revision'];self.assertEqual(self.adapter.backend.heads['login'].count,1)
        self.close_adapter();self.open_adapter()
        provider,fact=self.observe(BASE+3600);self.assertIsNone(fact);self.assertEqual(provider['login_days'],1)
        self.assertEqual(self.adapter.snapshot()['revision'],rev)
        _,fact=self.observe(BASE-86400);self.assertIsNone(fact)
        provider,fact=self.observe(BASE+9*86400);self.assertEqual(provider['login_days'],2)
        self.assertEqual(fact['before'],1);self.assertEqual(self.adapter.backend.heads['login'].count,2)
        self.assertEqual(self.adapter.runtime.role_state['balances'],{38:100})
        self.assertEqual(self.adapter.backend.heads['role'].count,0);self.assertEqual(self.adapter.backend.heads['daily'].count,0)
        self.assertEqual(verify_reconstruction(self.adapter.backend)['commits'],2)
        backup=Path(self.temp.name)/'backup.sqlite3';self.adapter.backend.compact('login',max_records=64,hot_tail=0);self.adapter.backend.backup(backup)
        with SQLiteStateStore(backup,binding=BINDING,save_id='fixture') as clone:
            self.assertEqual(verify_reconstruction(clone)['commits'],2)

    def test_captured_same_day_records_zero_increment_and_version_independent_key(self):
        self.close_adapter();self.seed_format=5;self.seed_provider={'version':1,'open_sign':True,'login_days':39,'award_ids':[1]};self.open_adapter()
        provider,fact=self.observe(BASE);self.assertEqual(provider['login_days'],39)
        self.assertEqual((fact['before'],fact['after']),(39,39))
        key=canonical(actual.receipt_key(fact['logical_day'])).decode('ascii')
        self.assertIsNotNone(self.adapter.backend.receipt(key));self.assertNotIn('version',actual.receipt_key(fact['logical_day']))
        self.close_adapter();self.open_adapter();_,again=self.observe(BASE+3600);self.assertIsNone(again)

    def test_abort_and_receipt_failure_roll_back_candidate(self):
        revision=self.adapter.snapshot()['revision']
        with self.assertRaisesRegex(RuntimeError,'encoding'):
            with self.adapter.actual_login_transaction(BASE):
                self.assertEqual(self.adapter.runtime.actual_login_provider()['login_days'],1)
                raise RuntimeError('encoding failed')
        self.assertEqual(self.adapter.snapshot()['revision'],revision)
        self.assertEqual(self.adapter.runtime.actual_login_provider()['login_days'],0)
        self.adapter.backend._conn.execute("CREATE TEMP TRIGGER fail_login BEFORE INSERT ON main.claim_receipts WHEN NEW.family='actual_login' BEGIN SELECT RAISE(ABORT,'injected'); END")
        with self.assertRaises(SettingsStoreError):
            with self.adapter.actual_login_transaction(BASE) as token:
                token['request_token']['preflight']=True
                self.adapter.commit_actual_login(token)
        self.adapter.backend._conn.execute('DROP TRIGGER fail_login')
        self.assertEqual(self.adapter.snapshot()['revision'],revision);self.assertEqual(self.adapter.backend.heads['login'].count,0)
        self.assertIsNone(self.adapter.backend.load_domain('actual-login'))
        self.observe(BASE);self.assertEqual(self.adapter.backend.heads['login'].count,1)

    def test_candidate_is_visible_only_to_owning_thread(self):
        seen=[]
        with self.adapter.actual_login_transaction(BASE):
            self.assertEqual(self.adapter.runtime.actual_login_provider()['login_days'],1)
            worker=threading.Thread(target=lambda:seen.append(self.adapter.runtime.actual_login_provider()['login_days']))
            worker.start();worker.join()
        self.assertEqual(seen,[0])
        self.assertEqual(self.adapter.runtime.actual_login_provider()['login_days'],0)

    def test_existing_head_requires_bound_domain_and_receipt(self):
        self.observe(BASE)
        self.adapter.backend._conn.execute('DROP TRIGGER receipt_no_delete')
        self.adapter.backend._conn.execute("DELETE FROM claim_receipts WHERE family='actual_login'")
        with self.assertRaisesRegex(ValueError,'receipt-invalid'):
            self.adapter.runtime._reload_actual_login()
        # A missing DTO can never be silently reset once a login fact exists.
        self.adapter.backend._conn.execute("DELETE FROM domain_states WHERE domain='actual-login'")
        with self.assertRaisesRegex(ValueError,'domain-missing'):
            self.adapter.runtime._reload_actual_login()

    def test_receipt_provenance_uses_closed_source_and_validates_keys(self):
        self.observe(BASE)
        store=self.adapter.backend
        key=canonical(actual.receipt_key('2026-11-10')).decode('ascii')
        self.assertEqual(store.receipt_provenance(key),{'origin':'mutation','source':('login',1)})
        self.assertIsNone(store.receipt_provenance('missing'))
        for bad in (None,'',1,True):
            with self.assertRaises(StoreError):store.receipt_provenance(bad)
        store._conn.execute('INSERT INTO claim_receipts VALUES (?,?,?,?,?,?)',
            ('legacy-key','fixture','a'*64,None,'legacy_seed',canonical({})))
        self.assertEqual(store.receipt_provenance('legacy-key'),{'origin':'legacy_seed','source':None})

    def test_latest_receipt_must_have_mutation_origin_and_exact_login_source(self):
        self.observe(BASE);self.observe(BASE+86400)
        db=self.adapter.backend._conn
        db.execute('DROP TRIGGER receipt_immutable')
        key=canonical(actual.receipt_key('2026-11-11')).decode('ascii')
        previous=db.execute("SELECT global_seq FROM journal_records WHERE stream='login' AND stream_seq=1").fetchone()[0]
        db.execute("UPDATE claim_receipts SET origin='legacy_seed' WHERE receipt_key=?",(key,))
        with self.assertRaisesRegex(ValueError,'receipt-invalid'):
            self.adapter.runtime._reload_actual_login()
        db.execute("UPDATE claim_receipts SET origin='mutation',source_seq=? WHERE receipt_key=?",(previous,key))
        with self.assertRaisesRegex(ValueError,'receipt-invalid'):
            self.adapter.runtime._reload_actual_login()

    def test_39_to_40_changes_structural_targets_and_preserves_awards(self):
        self.close_adapter();self.seed_format=5;self.seed_provider={'version':2,'open_sign':True,'login_days':39,'award_ids':[]};self.open_adapter()
        with self.adapter.actual_login_transaction(BASE+86400) as token:
            provider=self.adapter.runtime.actual_login_provider();self.assertEqual(provider['login_days'],40)
            token['request_token']['preflight']=True
            self.adapter.commit_actual_login(token)
        self.adapter._allowed_role_targets={};targets=self.adapter._target_sets()
        self.assertEqual(targets['accumulate_sign_reward'],set(range(9,17)))
        projector=accumulate.Projector({17027:self.seed_provider})
        self.adapter.runtime.bind_projector(accumulate,projector)
        values={17027:provider,15009:{'currency_list':[{'id':38,'num':100}]},17009:{'material_list':[]}}
        transaction=accumulate.make_transaction_from_seed(17030,{'id_list':[9]},BASE+86400,values)
        self.assertIsNotNone(transaction)
        balances={38:100};sources={38:15009}
        rewards=projector.apply(transaction,{},values,balances,sources)
        self.assertEqual(projector._provider['award_ids'],[9]);self.assertEqual(balances[38],110)
        # A seed without 17027 is common for generated saves. The confirmed
        # receipt extractor must receive the runtime's authoritative provider.
        missing=extract_transaction_batch({'role':[transaction]},role_results={('role',1):rewards},seed_values={})
        self.assertTrue(missing['unsupported'])
        report=extract_transaction_batch({'role':[transaction]},role_results={('role',1):rewards},
                                         seed_values={17027:provider})
        self.assertEqual(report['unsupported'],[])
        store=self.adapter;before=store.snapshot();prepared=store.runtime._prepare_fields(before)
        prepared['receipts']=mutation_receipts(report['receipts'])
        prepared['domains']['synthetic-awards']={'version':1,'ruleset_id':'fixture',
            'context_sha256':schema_fingerprint(),'frontier':{},
            'payload':canonical({'provider':projector._provider,'balance':balances[38]})}
        appended={'role':[transaction]};store.runtime.confirm_effects(prepared,appended)
        store.backend.commit(expected_revision=before['revision'],fields=prepared['fields'],
            appended=appended,domains=prepared['domains'],receipts=prepared['receipts'],
            effects=prepared['effects'],indexes=[])
        self.assertEqual(verify_reconstruction(store.backend)['commits'],2)
        self.close_adapter();self.open_adapter()
        from v5_server.business.h09_sqlite_store import parse
        persisted=parse(self.adapter.backend.load_domain('synthetic-awards')['payload'])
        self.assertEqual(persisted['balance'],110)
        cold=accumulate.Projector({17027:persisted['provider']})
        self.adapter.runtime.role_state['gear_projectors'][17027]=cold
        self.assertEqual(self.adapter.runtime.actual_login_provider()['award_ids'],[9])
        with self.assertRaises(ValueError):cold.preview(transaction,{},values)


if __name__=='__main__':unittest.main()
