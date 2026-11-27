"""Synthetic permanent-reward domain: receipt extraction and durable atomicity.

The isolated fixture supplies already validated effect rows; it does not claim
that a live account was eligible for these illustration rewards.
"""
from pathlib import Path
import tempfile
import unittest
from hashlib import sha256

from v5_server.business.h09_receipts import extract_transaction_batch
from v5_server.business.h09_runtime_state import mutation_receipts
from v5_server.business.h09_confirmed_effects import build_delta, capture_initial, verify_reconstruction
from v5_server.business.h09_sqlite_store import SQLiteStateStore, StoreError, canonical, import_validated_legacy
from v5_server.business.h09_sqlite_schema import SCHEMA_SQL
from v5_server.business.h09_state_codec import schema_fingerprint

BINDING={'session_config_sha256':'1'*64,'seed_sha256':'2'*64,'content_config_sha256':'3'*64}


class SyntheticPermanentReceiptTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        state={'format_version':7,'binding':BINDING,'revision':7,'skins':{},'role_transactions':[],
               'daily_sign_claims':[],'seven_day_sign_claims':[],'monthly_card_claims':[]}
        path=Path(self.temp.name)/'synthetic.sqlite3'
        self.domain={'version':1,'ruleset_id':'test','context_sha256':schema_fingerprint(),
                     'frontier':{'role':0},'payload':canonical({'balance':100,'claimed':[]})}
        import_validated_legacy(path,schema_sql=SCHEMA_SQL,state=state,original_json=canonical(state),
                                save_id='synthetic',binding=BINDING,domains={'test-role':self.domain})
        self.store=SQLiteStateStore(path,binding=BINDING,save_id='synthetic');self.addCleanup(self.store.close)
        snapshot=capture_initial(self.store);self.store.install_initial_checkpoint(snapshot,schema_fingerprint())

    def test_two_permanent_receipts_are_recorded_and_duplicates_roll_back(self):
        store=self.store
        records=[{'kind':'picture_reward','target_id':n,'items':[],'timestamp':100} for n in (101,102)]
        appended={'role':records}
        report=extract_transaction_batch(appended,role_results={('role',1):[{'id':1,'num':5}],('role',2):[{'id':1,'num':5}]})
        self.assertEqual(report['unsupported'],[])
        self.assertEqual([r['origin'] for r in report['receipts']],['mutation','mutation'])
        receipts=mutation_receipts(report['receipts'])
        fields={'skins':{}}
        domain={**self.domain,'frontier':{'role':2},'payload':canonical({'balance':110,'claimed':[101,102]})}
        prepared={'domains':{'test-role':domain},'fields':fields,'indexes':[],'receipts':receipts,'appended':appended}
        delta=build_delta({'test-role':self.domain['payload']},fields,prepared,store.heads)
        effects={('role',1):{'format':'ag-local-effect-v1','delta':delta},
                 ('role',2):{'format':'ag-local-effect-ref-v1','anchor':['role',1]}}
        store.commit(expected_revision=7,fields=fields,appended=appended,domains=prepared['domains'],receipts=receipts,effects=effects)
        self.assertEqual(store.revision,8)
        self.assertEqual(store._conn.execute("SELECT count(*) FROM claim_receipts WHERE origin='mutation' AND family='picture_reward'").fetchone()[0],2)
        self.assertEqual(verify_reconstruction(store)['commits'],1)
        before=(store.revision,store.heads['role'].count,store.load_domain('test-role')['payload'])
        with self.assertRaises(StoreError):
            store.commit(expected_revision=8,fields=fields,appended=appended,domains=prepared['domains'],
                         receipts=receipts,effects={('role',1):{},('role',2):{}})
        self.assertEqual((store.revision,store.heads['role'].count,store.load_domain('test-role')['payload']),before)
        self.assertEqual(store._conn.execute("SELECT count(*) FROM claim_receipts").fetchone()[0],2)

    def test_writer_boundary_rejects_legacy_provenance_and_unknown_fields(self):
        row={'key':'key','family':'test','input_sha256':'1'*64,'source':('role',1),'result':{},'origin':'mutation'}
        for invalid in ({**row,'origin':'legacy_seed'},{**row,'origin':'legacy_state'},
                        {**row,'unknown':True},None):
            with self.subTest(origin=None if invalid is None else invalid['origin']):
                with self.assertRaises(ValueError):
                    mutation_receipts([invalid])
        self.assertEqual(set(mutation_receipts([row])[0]),{'key','family','input_sha256','source','result'})
        self.assertEqual(row['origin'],'mutation')


if __name__=='__main__':unittest.main()
