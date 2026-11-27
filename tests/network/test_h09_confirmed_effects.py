import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from hashlib import sha256
from unittest.mock import patch

import v5_server.business.h09_confirmed_effects as confirmed_effects
from v5_server.business.h09_confirmed_effects import (
    ANCHOR, REFERENCE, _apply_patch, _diff, apply_delta, build_delta, capture_initial, verify_reconstruction,
)
from v5_server.business.h09_sqlite_store import SQLiteStateStore, canonical, import_validated_legacy
from v5_server.business.h09_state_codec import schema_fingerprint

ROOT=Path(__file__).resolve().parents[2]
from v5_server.business.h09_sqlite_schema import SCHEMA_SQL as SCHEMA
BINDING={'session_config_sha256':'1'*64,'seed_sha256':'2'*64,'content_config_sha256':'3'*64}


class ConfirmedEffectsTests(unittest.TestCase):
    def test_canonical_decoder_preserves_exact_wire_bytes_and_rejections(self):
        raw = canonical({'items': [False, -0.0, {'name': '\u523b\u5370'}]})
        with patch.object(confirmed_effects, 'parse', side_effect=AssertionError('redundant parse')):
            self.assertEqual(canonical(confirmed_effects._json(raw)), raw)
        for raw, reason in (
            (b'{"a":1,"a":1}', 'sqlite-save-duplicate-key'),
            (b'[{"a":1,"\\u0061":2}]', 'sqlite-save-duplicate-key'),
            (b'1e9999', 'sqlite-save-value-invalid'),
            (b'NaN', 'sqlite-save-value-invalid'),
            (b'\xff', 'sqlite-save-value-invalid'),
            (b'{"b":1,"a":1}', 'confirmed-effect-invalid'),
            (b'-0', 'confirmed-effect-invalid'),
            (b'[]\n', 'confirmed-effect-invalid'),
        ):
            with self.subTest(raw=raw), self.assertRaisesRegex(
                    (ValueError, RuntimeError), '^' + reason + '$'):
                confirmed_effects._json(raw)

    def test_patch_keeps_json_scalar_types_and_signed_zero(self):
        before = [True, 1, '1', None, 0.0, 1.0]
        after = [1, 1, '1', None, -0.0, 1]
        ops = _diff(before, after)
        self.assertEqual([op['path'] for op in ops], [[0], [4], [5]])
        self.assertEqual(canonical(_apply_patch(before, ops)), canonical(after))

    def test_nested_patch_paths_are_independent_and_keep_operation_order(self):
        before = {'a': {'items': [1, 2], 'removed': 4}, 'b': [True, 0.0]}
        after = {'a': {'added': 5, 'items': [1, 2, 3]}, 'b': [1, -0.0]}
        ops = _diff(before, after)
        self.assertEqual(ops, [
            {'op': 'remove', 'path': ['a', 'removed']},
            {'op': 'set', 'path': ['a', 'added'], 'value': 5},
            {'op': 'splice', 'path': ['a', 'items'], 'start': 2, 'delete': 0, 'items': [3]},
            {'op': 'set', 'path': ['b', 0], 'value': 1},
            {'op': 'set', 'path': ['b', 1], 'value': -0.0},
        ])
        self.assertEqual(_diff(before, after, canonical_sorted_keys=True), ops)
        self.assertEqual(canonical(_apply_patch(before, ops)), canonical(after))

    def test_non_string_dict_keys_use_general_diff_path(self):
        before = {1: 'old', 3: 'removed'}
        after = {1: 'new', 2: 'added'}
        self.assertEqual(_diff(before, after), [
            {'op': 'remove', 'path': [3]},
            {'op': 'set', 'path': [2], 'value': 'added'},
            {'op': 'set', 'path': [1], 'value': 'new'},
        ])

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'save.sqlite3'
        state={'format_version':7,'binding':BINDING,'revision':7,'skins':{},
               'role_transactions':[{'kind':'seed','target_id':1,'items':[],'timestamp':1}],
               'daily_sign_claims':[],'seven_day_sign_claims':[],'monthly_card_claims':[]}
        domain={'version':1,'ruleset_id':'rules','context_sha256':schema_fingerprint(),'frontier':{'role':1},
                'payload':canonical({'items':[{'value':1},True]})}
        import_validated_legacy(self.path,schema_sql=SCHEMA,state=state,original_json=canonical(state),
                                save_id='fixture',binding=BINDING,domains={'role':domain})
        self.store=SQLiteStateStore(self.path,binding=BINDING,save_id='fixture')
        self.addCleanup(self.store.close)
        self.store._conn.execute('INSERT INTO claim_receipts VALUES (?,?,?,?,?,?)',
            ('seed-claim','test','b'*64,None,'legacy_seed',canonical({'already':True})))
        initial=capture_initial(self.store); raw=canonical(initial)
        self.assertIsNone(initial['receipts'][0]['source'])
        self.store._conn.execute('INSERT INTO projection_checkpoints VALUES (?,?,?,?,?,?,?,?,?)',
            ('initial',self.store.commit_id,1,schema_fingerprint(),canonical({k:v['count'] for k,v in initial['heads'].items()}),
             canonical({'format':'ag-local-initial-state-v1','context_sha256':schema_fingerprint()}),raw,sha256(raw).hexdigest(),'versioned-state-and-tail-v1'))
        self.initial=initial

    def execute(self, *, number, extra=False):
        store=self.store; current=capture_initial(store)
        role=store.load_domain('role'); next_payload={'items':[{'value':number},True]}
        domains={'role':{**role,'payload':canonical(next_payload)}}
        fields={**current['fields'],'favorite':number}
        view=store.index_map('typed'); view[number]=(number,True)
        if number==3: del view[2]
        records=[{'kind':'change','target_id':number,'items':[],'timestamp':number+2}]
        if extra: records.append({'kind':'change','target_id':number+10,'items':[],'timestamp':number+2})
        appended={'role':records}
        receipts=[{'key':'claim-'+str(number),'family':'test','input_sha256':'a'*64,
                   'source':['role',1],'result':{'n':number}}]
        prepared={'domains':domains,'fields':fields,'indexes':[view],'receipts':receipts,'appended':appended}
        delta=build_delta({'role':role['payload']},current['fields'],prepared,store.heads)
        seq=store.heads['role'].count+1
        effects={('role',1):{'format':ANCHOR,'delta':delta}}
        if extra:effects[('role',2)]={'format':REFERENCE,'anchor':['role',seq]}
        store.commit(expected_revision=store.revision,fields=fields,appended=appended,
                     domains=domains,indexes=[view],receipts=receipts,effects=effects)
        return delta

    def test_reconstruct_two_commits_with_index_and_receipts(self):
        first=self.execute(number=2)
        second=self.execute(number=3,extra=True)
        pure=apply_delta(apply_delta(self.initial,first),second)
        audit=verify_reconstruction(self.store)
        self.assertEqual(pure,audit['snapshot'])
        self.assertEqual(audit['commits'],2)
        self.assertEqual(len(pure['receipts']),3)
        self.assertEqual(self.store.index_map('typed')[3],(3,True))
        self.assertNotIn(2,self.store.index_map('typed'))
        self.assertEqual(canonical(pure),canonical(capture_initial(self.store)))

    def test_tamper_delta_or_missing_anchor_fails(self):
        first=self.execute(number=2)
        altered=deepcopy(first);altered['fields']['new']='0'*64
        with self.assertRaises(ValueError):apply_delta(self.initial,altered)
        altered=deepcopy(first);altered['base_heads']['role']['count']+=1
        with self.assertRaises(ValueError):apply_delta(self.initial,altered)
        self.store._conn.execute('DROP TRIGGER journal_header_immutable')
        missing=canonical({'format':REFERENCE,'anchor':['role',2]})
        self.store._conn.execute('UPDATE journal_records SET effect_payload=?,effect_sha256=? WHERE commit_id=?',
                                 (missing,sha256(missing).hexdigest(),self.store.commit_id))
        with self.assertRaises(ValueError):verify_reconstruction(self.store)

    def test_invalid_reference_and_receipt_source_are_rejected(self):
        first=self.execute(number=2,extra=True)
        altered=deepcopy(first);altered['receipts'][0]['source']=['role',99]
        with self.assertRaises(ValueError):apply_delta(self.initial,altered)
        self.store._conn.execute('DROP TRIGGER journal_header_immutable')
        wrong=canonical({'format':REFERENCE,'anchor':['role',999]})
        self.store._conn.execute('UPDATE journal_records SET effect_payload=?,effect_sha256=? WHERE commit_id=? AND stream_seq=?',
                                 (wrong,sha256(wrong).hexdigest(),self.store.commit_id,3))
        with self.assertRaises(ValueError):verify_reconstruction(self.store)

    def test_list_growth_uses_bounded_tail_patch_and_exact_scalar_types(self):
        from v5_server.business.h09_confirmed_effects import _diff, _apply_patch
        old={'long':list(range(1000)), 'value':0.0}
        new={'long':list(range(1000))+[1000], 'value':-0.0}
        ops=_diff(old,new)
        self.assertLess(len(canonical(ops)),200)
        self.assertEqual(canonical(_apply_patch(old,ops)),canonical(new))

    def test_noncanonical_payload_rejected(self):
        d=self.store.load_domain('role')
        prepared={'domains':{'role':{**d,'payload':b'{ "bad": 1 }'}},'fields':self.initial['fields'],
                  'indexes':[],'receipts':[],'appended':{}}
        with self.assertRaises(ValueError):build_delta({'role':d['payload']},self.initial['fields'],prepared,self.store.heads)

    def test_cached_domain_document_reuses_only_the_exact_validated_bytes(self):
        domain=self.store.load_domain('role')
        previous={'role':domain['payload']}
        fields=self.initial['fields']
        cache=confirmed_effects._DomainDocumentCache()
        first_next=confirmed_effects._DomainDocumentCache()

        def prepared(payload):
            return {'domains':{'role':{**domain,'payload':payload}},'fields':fields,
                    'indexes':[],'receipts':[],'appended':{}}

        first_raw=canonical({'items':[{'value':2},True]})
        first=build_delta(previous,fields,prepared(first_raw),self.store.heads,
                          previous_domain_cache=cache,next_domain_cache=first_next)
        uncached_second=build_delta({'role':first_raw},fields,
                                    prepared(canonical({'items':[{'value':3},False]})),self.store.heads)
        second_next=confirmed_effects._DomainDocumentCache()
        with patch.object(confirmed_effects,'_json',wraps=confirmed_effects._json) as parse:
            cached_second=build_delta({'role':first_raw},fields,
                prepared(canonical({'items':[{'value':3},False]})),self.store.heads,
                previous_domain_cache=first_next,next_domain_cache=second_next)
        self.assertEqual(cached_second,uncached_second)
        self.assertEqual(parse.call_count,1)  # The new bytes are validated; old bytes reuse the cached parse.
        self.assertIs(first_next._entries['role'][0],first_raw)

        copied_raw=bytes(bytearray(first_raw))
        self.assertEqual(copied_raw,first_raw)
        self.assertIsNot(copied_raw,first_raw)
        with patch.object(confirmed_effects,'_json',wraps=confirmed_effects._json) as parse:
            build_delta({'role':copied_raw},fields,
                prepared(canonical({'items':[{'value':4},False]})),self.store.heads,
                previous_domain_cache=first_next)
        self.assertEqual(parse.call_count,2)
        with self.assertRaises(ValueError):
            build_delta({'role':copied_raw},fields,
                prepared(canonical({'items':[{'value':4},False]})),self.store.heads,
                previous_domain_cache={'role':(copied_raw,{'items':[]})})


if __name__=='__main__': unittest.main()
