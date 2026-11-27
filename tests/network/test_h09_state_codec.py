import json
import subprocess
import sys
import unittest
from datetime import date

from v5_server.network.codec import Codec
from v5_server.business.h09_state_codec import encode_state, decode_state, StateCodec
from v5_server.business.h07_local_resources import ResourceProjector
from v5_server.business.h07_task_rewards import TaskProjector


class StateCodecTests(unittest.TestCase):
    def test_finished_walks_release_the_codec_and_decoded_projector(self):
        import gc
        from weakref import ref

        def round_trip():
            protocol = Codec.__new__(Codec)
            raw = encode_state(TaskProjector({}), codec=protocol, validate_root=False)
            restored = decode_state(raw, codec=protocol, validate_root=False)
            return ref(protocol), ref(restored)

        automatic = gc.isenabled()
        try:
            gc.disable()
            protocol, restored = round_trip()
            self.assertIsNone(protocol())
            self.assertIsNone(restored())
        finally:
            if automatic:
                gc.enable()

    def setUp(self):
        self.codec = Codec.__new__(Codec)

    def encode(self, value):
        return encode_state(value, codec=self.codec, validate_root=False)

    def decode(self, raw):
        return decode_state(raw, codec=self.codec, validate_root=False)

    def test_private_partition_bytes_match_reference_and_preserve_identity(self):
        from unittest.mock import patch
        from v5_server.business import h09_state_codec as module

        external = {'name': 'seed'}
        catalog = StateCodec(externals={'protocol_codec': self.codec, 'seed:0:7': external})
        shared = [0, -0.0, True]
        for value in ([], {}, {'fields': [1, None, 2.5, {'label': '角色'}]},
                      [shared, shared], [external], {1: ('a', 'b')}):
            with self.subTest(value=value):
                with patch.object(module, '_private_json_tree', return_value=False):
                    expected = catalog.encode(value, validate_root=False)
                self.assertEqual(catalog.encode(value, validate_root=False), expected)
        aliased = catalog.decode(catalog.encode([shared, shared], validate_root=False), validate_root=False)
        self.assertIs(aliased[0], aliased[1])
        borrowed = catalog.decode(catalog.encode([external], validate_root=False), validate_root=False)
        self.assertIs(borrowed[0], external)

    def test_closed_v1_dto_is_readable_without_new_optional_period_field(self):
        from v5_server.business.h08_weekly_mode_rules import Projector
        from v5_server.business.h09_state_schema import V1_FINGERPRINT
        old = Projector({})
        del old._period_state
        del old._attempt_generation
        del old._paid_points_101
        del old._advance_states
        del old._normal_state
        old.__dict__.pop('_dream_normal_state', None)
        doc = json.loads(self.encode(old))
        doc.update(version=1,schema=V1_FINGERPRINT)
        restored = self.decode(json.dumps(doc).encode())
        self.assertFalse(hasattr(restored,'_period_state'))
        self.assertEqual(restored._paid_points,set())
        # A v1 tag cannot admit a v2-only member or an unknown source schema.
        new_doc = json.loads(self.encode(Projector({})))
        new_doc.update(version=1,schema=V1_FINGERPRINT)
        with self.assertRaisesRegex(ValueError,'object-fields-invalid'):
            self.decode(json.dumps(new_doc).encode())
        doc['schema'] = '0'*64
        with self.assertRaisesRegex(ValueError,'header-invalid'):
            self.decode(json.dumps(doc).encode())

    def test_closed_v2_v3_weekly_projectors_roundtrip_without_dream_normal_field(self):
        from v5_server.business.h08_weekly_mode_rules import Projector
        from v5_server.business.h09_state_schema import (
            V2_FINGERPRINT, V3_FINGERPRINT,
        )

        self.assertEqual(V2_FINGERPRINT, 'f61147d5c980a538cc0e0af5c78e758033d41902613c7351a2e362e66fc402cf')
        self.assertEqual(V3_FINGERPRINT, '312c118cb74f4340a0056b49571dac9421a2882ee56cb59c5c85b2121abaf4f1')
        for version, fingerprint in ((2, V2_FINGERPRINT), (3, V3_FINGERPRINT)):
            with self.subTest(version=version):
                projector = Projector({})
                expected = dict(vars(projector))
                expected.pop('_dream_normal_state', None)
                doc = json.loads(self.encode(projector))
                weekly = next(node for node in doc['nodes']
                              if node.get('type') == 'object'
                              and node.get('class') == 'v5_server.business.h08_weekly_mode_rules.Projector')
                weekly['fields'].pop('_dream_normal_state', None)
                self.assertNotIn('_dream_normal_state', weekly['fields'])
                doc.update(version=version, schema=fingerprint)
                restored = self.decode(json.dumps(doc).encode())
                self.assertEqual(vars(restored), expected)
                self.assertFalse(hasattr(restored, '_dream_normal_state'))

    def test_current_schema_dream_normal_field_roundtrip_and_exact_reader_gates(self):
        from v5_server.business.h08_weekly_mode_rules import Projector
        from v5_server.business.h09_state_codec import compatible_schema_context
        from v5_server.business.h09_state_schema import (
            SCHEMA_VERSION, V1_FINGERPRINT, V2_FINGERPRINT, V3_FINGERPRINT,
            V4_FINGERPRINT, V5_FINGERPRINT, V6_FINGERPRINT, V7_FINGERPRINT,
            V8_FINGERPRINT, V9_FINGERPRINT, V10_FINGERPRINT, V11_FINGERPRINT, V12_FINGERPRINT,
            V13_FINGERPRINT, V16_FINGERPRINT, V19_FINGERPRINT, V20_FINGERPRINT,
            V26_FINGERPRINT, V27_FINGERPRINT,
        )

        from tests.network.checkpoint_contract_fixture import CURRENT_VERSION, CURRENT_FINGERPRINT
        self.assertEqual(SCHEMA_VERSION, CURRENT_VERSION)
        self.assertEqual(
            V4_FINGERPRINT,
            'be0b08ffd44cdfb5b68df415ff653ced19f3b1a297a9febb626583a335c9cb9d',
        )
        self.assertEqual(
            V5_FINGERPRINT,
            'e3b1bbddfe86a506b880f04b253719bd286b03416ab7b89bbe89e7409175817c',
        )
        self.assertEqual(
            V12_FINGERPRINT,
            '202982ddac9d317beb31cbb6e2784bab3c2707aee50d56bcbb99a9a8c469cfc1',
        )
        self.assertEqual(V13_FINGERPRINT,
                         'ed151035fd5364a3a5140bee0a18f36ebb09ea18c9fe1cf3188234b0a16fef53')
        self.assertEqual(V16_FINGERPRINT,
                         '9accfd2b8076a622df19560538a86cacc71243b59b6da3d60ac1ff9b0846083c')
        self.assertEqual(V19_FINGERPRINT,
                         'e286e9e5439b0b7a125a285ab23f8cab9c95d72ce2b4a47a2581a7aae42b673b')
        from v5_server.business.h09_state_schema import V23_FINGERPRINT, V24_FINGERPRINT, V25_FINGERPRINT
        self.assertEqual(V24_FINGERPRINT, '8e01ebd497983ca76ed614971eaa02d66a32e25e9fe07d75302db697fad22e67')
        self.assertEqual(V25_FINGERPRINT, '46174a7043c19297377e51e7d175c72a2863fe696ec659acccd4b235729ed092')
        self.assertEqual(V23_FINGERPRINT, '268c2f483f458a38d76997c588c8179aa215e4b51c20cd8d6827b82eaba957ff')
        self.assertEqual(V26_FINGERPRINT, 'a7c5d6006c8459af810b829c4a78c7afd490e01333448f3e94e90e65a2f0e80d')
        self.assertEqual(V27_FINGERPRINT, CURRENT_FINGERPRINT)
        self.assertEqual(SCHEMA_VERSION, CURRENT_VERSION)
        self.assertEqual(V20_FINGERPRINT,
                         '1e806c3b23ac22892d05a8db73d7e92db13cca205c11e573f82bfd96694d3668')
        self.assertEqual(self._current_schema_fingerprint(),
                         CURRENT_FINGERPRINT)
        self.assertEqual(
            V10_FINGERPRINT,
            'f05707bc81b1fa5442af40bcd8bab8c9a454baef5edb2d4087c28259f2bdf571',
        )
        self.assertEqual(V7_FINGERPRINT,
            '2abdd7be40743742bae5656b2378f3a88de29e6cd0512dee1e641fa3ddc7d268')
        self.assertEqual(V8_FINGERPRINT,
            '7f845e74a5d297f7b14d123f3281194fc0d5baa8374c20a64848315673769956')

        projector = Projector({})
        projector.__dict__.pop('_dream_normal_state', None)
        absent = self.decode(self.encode(projector))
        self.assertFalse(hasattr(absent, '_dream_normal_state'))

        projector._dream_normal_state = {
            'week': 20261109,
            'stages': {'area': 4, 'cleared': [1, 3, 5]},
        }
        v26_doc = json.loads(self.encode(projector))
        v26_doc.update(version=26, schema=V26_FINGERPRINT)
        restored_v26 = self.decode(json.dumps(v26_doc).encode())
        self.assertEqual(restored_v26._dream_normal_state, projector._dream_normal_state)

        restored = self.decode(self.encode(projector))
        self.assertEqual(restored._dream_normal_state, projector._dream_normal_state)

        projector._dream_normal_state = None
        restored = self.decode(self.encode(projector))
        self.assertIsNone(restored._dream_normal_state)

        self.assertTrue(all(compatible_schema_context(value) for value in (
            self._current_schema_fingerprint(), V26_FINGERPRINT, V19_FINGERPRINT,
            V16_FINGERPRINT, V13_FINGERPRINT, V12_FINGERPRINT, V11_FINGERPRINT,
            V10_FINGERPRINT, V9_FINGERPRINT,
            V8_FINGERPRINT, V7_FINGERPRINT, V6_FINGERPRINT, V5_FINGERPRINT, V4_FINGERPRINT, V3_FINGERPRINT,
            V2_FINGERPRINT, V1_FINGERPRINT,
        )))
        self.assertFalse(compatible_schema_context('0' * 64))

        # The schema 4 reader keeps its exact frozen contract, which contains
        # the Weekly field but predates the Ash projector DTO.
        projector._dream_normal_state = {'week': 20261109}
        doc = json.loads(self.encode(projector))
        doc.update(version=4, schema=V4_FINGERPRINT)
        restored = self.decode(json.dumps(doc).encode())
        self.assertEqual(restored._dream_normal_state, projector._dream_normal_state)

        # Historical v3 cannot admit the schema 4 optional member.
        doc.update(version=3, schema=V3_FINGERPRINT)
        with self.assertRaisesRegex(ValueError, 'object-fields-invalid'):
            self.decode(json.dumps(doc).encode())

        # Version and fingerprint are an exact pair; mismatches and unknown
        # versions are rejected before graph decoding.
        doc.update(version=3, schema='0' * 64)
        with self.assertRaisesRegex(ValueError, 'header-invalid'):
            self.decode(json.dumps(doc).encode())
        doc.update(version=3, schema=self._current_schema_fingerprint())
        with self.assertRaisesRegex(ValueError, 'header-invalid'):
            self.decode(json.dumps(doc).encode())
        for version, fingerprint in (
            (5, V3_FINGERPRINT),
            (5, V4_FINGERPRINT),
            (5, self._current_schema_fingerprint()),
            (6, V5_FINGERPRINT),
            (4, self._current_schema_fingerprint()),
            (6, self._current_schema_fingerprint()),
            (7, V6_FINGERPRINT),
            (7, self._current_schema_fingerprint()),
            (8, V7_FINGERPRINT),
            (8, self._current_schema_fingerprint()),
            (9, V8_FINGERPRINT),
            (9, self._current_schema_fingerprint()),
            (10, V9_FINGERPRINT),
            (10, self._current_schema_fingerprint()),
            (11, V10_FINGERPRINT),
            (11, self._current_schema_fingerprint()),
            (12, V11_FINGERPRINT),
            (12, self._current_schema_fingerprint()),
            (13, self._current_schema_fingerprint()),
            (14, V13_FINGERPRINT),
            (26, CURRENT_FINGERPRINT),
            (CURRENT_VERSION, V26_FINGERPRINT),
        ):
            with self.subTest(version=version, fingerprint=fingerprint):
                doc.update(version=version, schema=fingerprint)
                with self.assertRaisesRegex(ValueError, 'header-invalid'):
                    self.decode(json.dumps(doc).encode())

        # Exact field types apply on both writes and reads.
        projector._dream_normal_state = []
        with self.assertRaisesRegex(ValueError, 'field-type-invalid'):
            self.encode(projector)
        projector._dream_normal_state = None
        malformed = json.loads(self.encode(projector))
        weekly = next(node for node in malformed['nodes']
                      if node.get('type') == 'object'
                      and node.get('class') == 'v5_server.business.h08_weekly_mode_rules.Projector')
        malformed['nodes'].append({'type': 'list', 'items': []})
        weekly['fields']['_dream_normal_state'] = {'ref': len(malformed['nodes']) - 1}
        with self.assertRaisesRegex(ValueError, 'field-type-invalid'):
            self.decode(json.dumps(malformed).encode())

    def test_quanzhou_projector_has_a_v20_closed_contract(self):
        from uuid import uuid4
        from v5_server.business.h09_quanzhou_projector import Projector
        from v5_server.business.h09_state_schema import V19_FINGERPRINT

        projector = Projector({-92: {'version': 1, 'save_id': str(uuid4())}})
        raw = self.encode(projector)
        restored = self.decode(raw)
        self.assertIs(type(restored), Projector)
        self.assertEqual(vars(restored), vars(projector))

        historical = json.loads(raw)
        historical.update(version=19, schema=V19_FINGERPRINT)
        with self.assertRaisesRegex(ValueError, 'checkpoint-node-invalid'):
            self.decode(json.dumps(historical).encode())

    def test_ash_schema5_dto_current_roundtrip_and_closed_historical_reader(self):
        from v5_server.business.h09_ash_projector import Projector as AshProjector
        from v5_server.business.h08_weekly_mode_rules import Projector as WeeklyProjector
        from v5_server.business.h09_state_schema import V4_FINGERPRINT, V5_FINGERPRINT

        values = {
            0: {'fresh_policy_version': 10},
            68181: {'rows': [{'id': 7, 'value': 'ash'}]},
            12119: {'momotalk_list': [92910201, 70000001]},
        }
        projector = AshProjector(values)
        expected_fields = {
            '_provider', '_notices_provider', '_fresh', '_state',
            '_provider_updates', '_effects', '_changed',
        }
        self.assertEqual(set(vars(projector)), expected_fields)

        # Current schema writes and restores all seven Ash DTO fields, with
        # nullable members preserved and graph aliases retained.
        raw = self.encode([projector, projector])
        doc = json.loads(raw)
        from tests.network.checkpoint_contract_fixture import CURRENT_VERSION
        self.assertEqual(doc['version'], CURRENT_VERSION)
        self.assertEqual(doc['schema'], self._current_schema_fingerprint())
        restored = self.decode(raw)
        self.assertIs(restored[0], restored[1])
        self.assertIs(type(restored[0]), AshProjector)
        self.assertEqual(vars(restored[0]), vars(projector))
        self.assertIsNone(restored[0]._state)
        self.assertEqual(restored[0]._notices_provider, values[12119])

        nullable = AshProjector({})
        nullable_restored = self.decode(self.encode(nullable))
        self.assertEqual(vars(nullable_restored), vars(nullable))
        self.assertIsNone(nullable_restored._provider)
        self.assertIsNone(nullable_restored._notices_provider)
        self.assertIsNone(nullable_restored._state)

        # The frozen schema 5 reader still restores its Ash and Weekly DTOs.
        weekly = WeeklyProjector({})
        weekly._dream_normal_state = {'week': 20261109, 'stages': {'area': 4}}
        old_schema = json.loads(self.encode([projector, weekly]))
        old_schema.update(version=5, schema=V5_FINGERPRINT)
        restored_old = self.decode(json.dumps(old_schema).encode())
        self.assertIs(type(restored_old[0]), AshProjector)
        self.assertEqual(vars(restored_old[0]), vars(projector))
        self.assertIs(type(restored_old[1]), WeeklyProjector)
        self.assertEqual(vars(restored_old[1]), vars(weekly))

        # A valid schema 4 header cannot name or decode the new Ash DTO.
        old_header = json.loads(self.encode(projector))
        old_header.update(version=4, schema=V4_FINGERPRINT)
        with self.assertRaisesRegex(ValueError, 'node-invalid'):
            self.decode(json.dumps(old_header).encode())

        # The current schema remains closed on writes and reads.
        projector._unexpected = 1
        with self.assertRaisesRegex(ValueError, 'object-fields-invalid'):
            self.encode(projector)
        projector.__dict__.pop('_unexpected')
        malformed = json.loads(self.encode(projector))
        ash = next(node for node in malformed['nodes']
                   if node.get('type') == 'object'
                   and node.get('class') == 'v5_server.business.h09_ash_projector.Projector')
        ash['fields']['_unexpected'] = None
        with self.assertRaisesRegex(ValueError, 'object-fields-invalid'):
            self.decode(json.dumps(malformed).encode())
        ash['fields'].pop('_unexpected')
        ash['fields']['_fresh'] = None
        with self.assertRaisesRegex(ValueError, 'field-type-invalid'):
            self.decode(json.dumps(malformed).encode())

    def _current_schema_fingerprint(self):
        from v5_server.business.h09_state_codec import schema_fingerprint
        return schema_fingerprint()

    def test_unplayed_account_allows_absent_optional_projectors(self):
        state = {'own':{},'balances':{},'sources':{},'prior_time':0,'row_rewards':[],
                 'pictures':{},'task_projector':None,'resource_projector':None,
                 'shop_projector':None,'mail_projector':None,'passport_projector':None,
                 'guide_seen':None,'gear_projectors':{}}
        raw = encode_state(state,codec=self.codec)
        self.assertEqual(decode_state(raw,codec=self.codec),state)
        state['own'] = None
        with self.assertRaises(ValueError):
            encode_state(state,codec=self.codec)

    def test_generated_navigation_has_no_capture_or_backhome_source(self):
        from v5_server.business.h07_navigation import NavigationCatalog
        catalog = NavigationCatalog.__new__(NavigationCatalog)
        catalog._codec = self.codec
        catalog._sha256 = '1' * 64
        catalog._capture_sha256 = catalog._decoded_sha256 = catalog._backhome_details = None
        catalog._collect_details = catalog._details = catalog._inbox = {}
        catalog._initial_mail_reads = catalog._mail_ids = catalog._wire_perpetual_mail_ids = frozenset()
        restored = self.decode(self.encode(catalog))
        self.assertIsNone(restored._capture_sha256)
        self.assertIsNone(restored._decoded_sha256)
        self.assertIsNone(restored._backhome_details)

    def test_fresh_task_projector_optional_fields_roundtrip(self):
        projector = TaskProjector({})
        restored = self.decode(self.encode(projector))
        self.assertEqual(vars(restored), vars(projector))
        restored.advance(1793710601)
        self.assertIsNone(restored.anchor)

    def test_aliases_and_typed_containers(self):
        shared = {'date': date(2026, 11, 9), 2: (True, frozenset({3, 4}))}
        restored = self.decode(self.encode([shared, shared, {5, 6}]))
        self.assertIs(restored[0], restored[1])
        self.assertEqual(restored[0], shared)
        self.assertEqual(restored[2], {5, 6})

    def test_process_portability(self):
        raw = self.encode({'key': (date(2026, 11, 9), {1, 2})})
        script = ('import sys; from v5_server.network.codec import Codec; '
                  'from v5_server.business.h09_state_codec import decode_state; '
                  'v=decode_state(sys.stdin.buffer.read(),codec=Codec.__new__(Codec),validate_root=False); '
                  'assert v["key"][0].isoformat()=="2026-11-09" and v["key"][1]=={1,2}')
        subprocess.run([sys.executable, '-B', '-X', 'utf8', '-c', script], input=raw, check=True)

    def test_trusted_external_identity_does_not_replace_mutable_copy(self):
        seed = {'rows': [1, 2]}
        modified = {'rows': [1, 2, 3]}
        context = StateCodec(externals={'protocol_codec': self.codec, 'seed:0:7': seed})
        value = [seed, modified]
        raw = encode_state(value, codec=self.codec, externals=context._externals, validate_root=False)
        decoded = decode_state(raw, codec=self.codec, externals=context._externals, validate_root=False)
        self.assertIs(decoded[0], seed)
        self.assertIsNot(decoded[1], seed)
        self.assertEqual(decoded[1], modified)
        with self.assertRaises(ValueError):
            decode_state(raw, codec=self.codec, validate_root=False)

    def test_provider_seed_copy_preserves_identity_and_mutation_isolation(self):
        seed = {'rows': [{'id': 7, 'owned': True}]}
        equal = {'rows': [{'id': 7, 'owned': True}]}
        changed = {'rows': [{'id': 7, 'owned': 1}]}
        obj = TaskProjector.__new__(TaskProjector)
        for field in ('tasks', 'point1', 'point3', '_growth_own', '_growth_seed_own', '_gear_projectors'):
            setattr(obj, field, {})
        for field in ('anchor', 'total_exp', 'user_level', '_station_experience'):
            setattr(obj, field, 0)
        obj.current_epoch = obj.current_week_epoch = date(2026, 11, 9)
        obj._growth_values = {1: equal, 2: equal, 3: changed}
        externals = {'seed:0:7': seed}
        raw = encode_state(obj, codec=self.codec, externals=externals, validate_root=False)
        nodes = json.loads(raw)['nodes']
        self.assertEqual(sum(n['type'] == 'seed-copy' for n in nodes), 1)
        result = decode_state(raw, codec=self.codec, externals=externals, validate_root=False)
        self.assertIs(result._growth_values[1], result._growth_values[2])
        self.assertIsNot(result._growth_values[1], seed)
        result._growth_values[1]['rows'][0]['id'] = 8
        self.assertEqual(seed['rows'][0]['id'], 7)
        self.assertIs(type(result._growth_values[3]['rows'][0]['owned']), int)
        # A descendant shared outside the provider prevents compression.
        obj._growth_own = {'shared': equal['rows']}
        raw = encode_state(obj, codec=self.codec, externals=externals, validate_root=False)
        result = decode_state(raw, codec=self.codec, externals=externals, validate_root=False)
        self.assertIs(result._growth_own['shared'], result._growth_values[1]['rows'])

    def test_seed_cache_matches_uncached_alias_rules_and_new_registration(self):
        from unittest.mock import patch
        from v5_server.business import h09_state_codec as module
        seed = {'rows': [{'id': 7}]}
        obj = TaskProjector({})
        duplicate = {'rows': [{'id': 7}]}
        obj._growth_values = {1: duplicate}
        with patch.object(module, '_canonical_seed_tree', wraps=module._canonical_seed_tree) as check:
            context = StateCodec(externals={'protocol_codec': self.codec, 'seed:0:1': seed})
            self.assertEqual(check.call_count, 1)
            raw = context.encode(obj, validate_root=False)
            result = context.decode(raw, validate_root=False)
            self.assertIsNot(result._growth_values[1], seed)
            result._growth_values[1]['rows'][0]['id'] = 8
            self.assertEqual(seed['rows'][0]['id'], 7)
            context.register_external('seed:1:2', {'new': [3]})
            self.assertIn('seed:1:2', context._seed_cache)
        obj._growth_own = {'shared': seed['rows']}
        cached = context.encode(obj, validate_root=False)
        uncached = encode_state(obj, codec=self.codec, externals=context._externals, validate_root=False)
        self.assertEqual(cached, uncached)

    def test_provider_seed_key_shape_prefilter_keeps_encoded_bytes(self):
        from unittest.mock import patch
        from v5_server.business import h09_state_codec as module
        seed = {'seed_rows': [{'id': 7}]}
        candidate = {'provider_rows': [{'id': 7}]}
        obj = TaskProjector({})
        obj._growth_values = {1: candidate}
        context = StateCodec(externals={'protocol_codec': self.codec, 'seed:0:1': seed})
        with patch.object(module, '_canonical_seed_tree', wraps=module._canonical_seed_tree) as check:
            raw = context.encode(obj, validate_root=False)
            self.assertEqual(check.call_count, 0)
        self.assertFalse(any(node.get('type') == 'seed-copy' for node in json.loads(raw)['nodes']))
        self.assertEqual(
            raw,
            encode_state(obj, codec=self.codec, externals=context._externals, validate_root=False),
        )

    def test_seed_candidate_encoder_matches_full_alias_validation(self):
        from v5_server.business.h09_state_codec import _canonical_seed_candidate, _canonical_seed_tree
        value = {'rows': [{'id': 7, 'active': True}]}
        incoming = {id(value): 1, id(value['rows']): 1, id(value['rows'][0]): 1}
        self.assertEqual(
            _canonical_seed_candidate(value, incoming),
            _canonical_seed_tree(value, incoming)[0],
        )

        shared = []
        aliased = {'left': shared, 'right': shared}
        incoming = {id(aliased): 1, id(shared): 2}
        with self.assertRaisesRegex(ValueError, 'shared-seed-descendant'):
            _canonical_seed_candidate(aliased, incoming)
        with self.assertRaisesRegex(ValueError, 'shared-seed-descendant'):
            _canonical_seed_tree(aliased, incoming)

    def test_json_tree_compaction_preserves_types_and_aliases(self):
        shared = {'row': [1, True, 1.25, None, {'text': 'x'}]}
        raw = self.encode([shared, shared, {3: 'integer key'}])
        doc = json.loads(raw)
        self.assertTrue(any(node['type'] == 'json-tree' for node in doc['nodes']))
        restored = self.decode(raw)
        self.assertIs(restored[0], restored[1])
        self.assertIs(type(restored[0]['row'][0]), int)
        self.assertIs(type(restored[0]['row'][1]), bool)
        self.assertIs(type(restored[0]['row'][2]), float)
        self.assertEqual(restored[2], {3: 'integer key'})
        # A descendant alias must not be swallowed into an opaque tree.
        leaf = [1, 2]; value = [{'a': leaf}, {'b': leaf}]
        restored = self.decode(self.encode(value))
        self.assertIs(restored[0]['a'], restored[1]['b'])

    def test_json_tree_rejects_invalid_shapes_and_limits(self):
        from unittest.mock import patch
        import v5_server.business.h09_state_codec as module
        doc = json.loads(self.encode({'a': [1]}))
        self.assertEqual(doc['nodes'][0]['type'], 'json-tree')
        doc['nodes'][0]['value'] = 1
        with self.assertRaises(ValueError): self.decode(json.dumps(doc).encode())
        doc['nodes'][0]['value'] = {'x': [1, 2, 3]}
        with patch.object(module, 'MAX_NODES', 4):
            with self.assertRaises(ValueError): self.decode(json.dumps(doc).encode())
            with self.assertRaises(ValueError): self.encode({'x': [1, 2, 3]})
        doc['nodes'][0]['value'] = {'x': [[1]]}
        with patch.object(module, 'MAX_DEPTH', 2):
            with self.assertRaises(ValueError): self.decode(json.dumps(doc).encode())
            with self.assertRaises(ValueError): self.encode({'x': [[1]]})

    def test_persistent_index_fields_and_namespace_tags(self):
        from v5_server.business.h09_history import PersistentMapView, PersistentSetView
        from v5_server.business.h09_state_codec import _check_fields
        from v5_server.business.h09_state_schema import CONTRACTS
        from v5_server.business.h07_mail_attachments import MailProjector
        from v5_server.business.h07_navigation import NavigationCatalog
        class Store:
            def index_map(self, namespace): return PersistentMapView(self, namespace, 0, 'commit')
            def index_set(self, namespace): return PersistentSetView(self, namespace, 0, 'commit')
        store = Store()
        mail = MailProjector.__new__(MailProjector)
        mail._values = {}; mail._catalog = NavigationCatalog.__new__(NavigationCatalog)
        mail._claimed = store.index_set('mail.claimed'); mail._deleted = store.index_set('mail.deleted')
        _check_fields(mail, CONTRACTS['v5_server.business.h07_mail_attachments.MailProjector'])
        for view in (store.index_map('battle.settled'), mail._claimed):
            restored = decode_state(encode_state(view, codec=self.codec, store=store, validate_root=False), codec=self.codec, store=store, validate_root=False)
            self.assertIs(type(restored), type(view)); self.assertEqual(restored.namespace, view.namespace)

    def test_cycles_unknown_objects_and_nonfinite_rejected(self):
        value = []; value.append(value)
        for value in (value, object(), float('nan')):
            with self.assertRaises(ValueError): self.encode(value)

    def test_hostile_data_rejected(self):
        raw = self.encode([1])
        doc = json.loads(raw)
        cases = []
        altered = json.loads(raw); altered['root'] = {'ref': True}; cases.append(altered)
        altered = json.loads(raw); altered['root'] = {'ref': 100}; cases.append(altered)
        altered = json.loads(raw); altered['nodes'][0] = {'type': 'object', 'class': 'os.system', 'fields': {}}; cases.append(altered)
        altered = json.loads(raw); altered['nodes'][0]['items'] = [{'ref': 0}]; cases.append(altered)
        for value in cases:
            with self.assertRaises(ValueError): self.decode(json.dumps(value).encode())
        with self.assertRaises(ValueError): self.decode(b'{"version":1,"version":1}')

    def test_field_contract_and_boolean_vs_integer(self):
        obj = ResourceProjector.__new__(ResourceProjector)
        obj._records = {}; obj._anchor = 1; obj._last_timestamp = 2; obj._daily_key = 3; obj._weekly_key = 4
        doc = json.loads(self.encode(obj))
        doc['nodes'][0]['fields']['_anchor'] = True
        with self.assertRaises(ValueError): self.decode(json.dumps(doc).encode())
        doc['nodes'][0]['fields']['evil'] = 1
        with self.assertRaises(ValueError): self.decode(json.dumps(doc).encode())
        obj._unexpected = 1
        with self.assertRaises(ValueError): self.encode(obj)


if __name__ == '__main__': unittest.main()

