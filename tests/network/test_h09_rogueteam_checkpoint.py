import json
import unittest

from v5_server.business.h09_pinball_projector import Projector as PinballProjector
from v5_server.business.h09_rogueteam_projector import Projector as RogueTeamProjector
from v5_server.business.h09_state_codec import (
    compatible_schema_context,
    decode_state,
    encode_state,
    schema_fingerprint,
)
from v5_server.business.h09_state_schema import (
    CONTRACTS_V1,
    CONTRACTS_V2,
    SCHEMA_VERSION,
    V1_FINGERPRINT,
    V2_FINGERPRINT,
    V6_FINGERPRINT,
    V7_FINGERPRINT,
)
from v5_server.network.codec import Codec


class RogueTeamCheckpointTests(unittest.TestCase):
    def setUp(self):
        self.codec = Codec.__new__(Codec)

    @staticmethod
    def _raw(document):
        return json.dumps(document, sort_keys=True, separators=(',', ':')).encode('ascii')

    def _v2_pinball_graph(self):
        # This is an explicit, schema-2 graph fixture. It is deliberately not
        # produced by the schema-3 writer with its header changed afterward.
        return {
            'version': 2,
            'schema': V2_FINGERPRINT,
            'root': {'ref': 0},
            'nodes': [
                {
                    'type': 'object',
                    'class': 'v5_server.business.h09_pinball_projector.Projector',
                    'fields': {
                        '_provider': {'ref': 1},
                        '_fresh': False,
                        '_state': None,
                        '_provider_updates': {'ref': 2},
                        '_effects': {'ref': 3},
                        '_changed': False,
                    },
                },
                {'type': 'dict', 'items': [['score', 17], ['tags', {'ref': 4}]]},
                {'type': 'dict', 'items': []},
                {'type': 'dict', 'items': []},
                {'type': 'list', 'items': [1, 'legacy']},
            ],
        }

    @staticmethod
    def _rogue_graph(version, fingerprint):
        return {
            'version': version,
            'schema': fingerprint,
            'root': {'ref': 0},
            'nodes': [
                {
                    'type': 'object',
                    'class': 'v5_server.business.h09_rogueteam_projector.Projector',
                    'fields': {
                        '_provider': None,
                        '_points_provider': None,
                        '_fresh': True,
                        '_state': None,
                        '_provider_updates': {'ref': 1},
                        '_effects': {'ref': 2},
                        '_changed': False,
                    },
                },
                {'type': 'dict', 'items': []},
                {'type': 'dict', 'items': []},
            ],
        }

    def test_rogue_projector_all_seven_fields_roundtrip(self):
        projector = RogueTeamProjector.__new__(RogueTeamProjector)
        projector._provider = {'outside': {'level': 2}}
        projector._points_provider = {'points': [3]}
        projector._fresh = True
        projector._state = {'save_id': 'fixture', 'outside': {'levels': [1, 2]}}
        projector._provider_updates = {'32009': {'changed': True}}
        projector._effects = {'items': [{'id': 70, 'num': 1}]}
        projector._changed = False

        raw = encode_state(projector, codec=self.codec, validate_root=False)
        document = json.loads(raw)
        restored = decode_state(raw, codec=self.codec, validate_root=False)

        self.assertEqual(document['version'], SCHEMA_VERSION)
        self.assertEqual(document['schema'], schema_fingerprint())
        self.assertIs(type(restored), RogueTeamProjector)
        self.assertEqual(vars(restored), vars(projector))
        self.assertEqual(
            set(vars(restored)),
            {'_provider', '_points_provider', '_fresh', '_state', '_provider_updates', '_effects', '_changed'},
        )

        historical = dict(document, version=7, schema=V7_FINGERPRINT)
        restored_v7 = decode_state(self._raw(historical), codec=self.codec, validate_root=False)
        self.assertIs(type(restored_v7), RogueTeamProjector)
        self.assertEqual(vars(restored_v7), vars(projector))

    def test_explicit_v2_graph_reads_under_its_closed_contract(self):
        restored = decode_state(self._raw(self._v2_pinball_graph()), codec=self.codec, validate_root=False)

        self.assertIs(type(restored), PinballProjector)
        self.assertEqual(restored._provider, {'score': 17, 'tags': [1, 'legacy']})
        self.assertIs(restored._fresh, False)
        self.assertIsNone(restored._state)
        self.assertEqual(restored._provider_updates, {})
        self.assertEqual(restored._effects, {})
        self.assertIs(restored._changed, False)

    def test_historical_contract_fingerprints_are_fixed_and_admitted(self):
        self.assertEqual(V1_FINGERPRINT, '58a48b71d2c106c3c8fcfc96173455a04e5205a62f570e14ef4c67aef129810a')
        self.assertEqual(V2_FINGERPRINT, 'f61147d5c980a538cc0e0af5c78e758033d41902613c7351a2e362e66fc402cf')
        self.assertEqual(V6_FINGERPRINT, '7ac51c8c8a9f520513e677f7de229ccde6be7c99d3a60967c5a74368eb1bccc5')
        self.assertEqual(V7_FINGERPRINT, '2abdd7be40743742bae5656b2378f3a88de29e6cd0512dee1e641fa3ddc7d268')
        self.assertNotIn('v5_server.business.h09_rogueteam_projector.Projector', CONTRACTS_V1)
        self.assertNotIn('v5_server.business.h09_rogueteam_projector.Projector', CONTRACTS_V2)
        self.assertTrue(compatible_schema_context(schema_fingerprint()))
        self.assertTrue(compatible_schema_context(V2_FINGERPRINT))
        self.assertTrue(compatible_schema_context(V6_FINGERPRINT))
        self.assertTrue(compatible_schema_context(V1_FINGERPRINT))
        self.assertFalse(compatible_schema_context('0' * 64))
        self.assertFalse(compatible_schema_context(True))

    def test_old_headers_reject_rogue_class_and_new_fields(self):
        for version, fingerprint in ((1, V1_FINGERPRINT), (2, V2_FINGERPRINT)):
            with self.subTest(version=version):
                with self.assertRaisesRegex(ValueError, 'node-invalid'):
                    decode_state(self._raw(self._rogue_graph(version, fingerprint)),
                                 codec=self.codec, validate_root=False)

        legacy = self._v2_pinball_graph()
        legacy['nodes'][0]['fields']['_points_provider'] = None
        with self.assertRaisesRegex(ValueError, 'object-fields-invalid'):
            decode_state(self._raw(legacy), codec=self.codec, validate_root=False)

    def test_bad_header_types_hashes_and_field_types_fail_closed(self):
        valid = self._v2_pinball_graph()
        bad_hash = dict(valid, schema='0' * 64)
        with self.assertRaisesRegex(ValueError, 'header-invalid'):
            decode_state(self._raw(bad_hash), codec=self.codec, validate_root=False)

        bool_version = dict(valid, version=True, schema=V1_FINGERPRINT)
        with self.assertRaisesRegex(ValueError, 'header-invalid'):
            decode_state(self._raw(bool_version), codec=self.codec, validate_root=False)

        for cross_version in (
            dict(valid, version=7, schema=schema_fingerprint()),
            dict(valid, version=12, schema=V7_FINGERPRINT),
        ):
            with self.assertRaisesRegex(ValueError, 'header-invalid'):
                decode_state(self._raw(cross_version), codec=self.codec, validate_root=False)

        unknown_version = dict(valid, version=SCHEMA_VERSION + 1, schema=schema_fingerprint())
        with self.assertRaisesRegex(ValueError, 'header-invalid'):
            decode_state(self._raw(unknown_version), codec=self.codec, validate_root=False)

        bad_field_type = self._v2_pinball_graph()
        bad_field_type['nodes'][0]['fields']['_fresh'] = 1
        with self.assertRaisesRegex(ValueError, 'object-field-type-invalid'):
            decode_state(self._raw(bad_field_type), codec=self.codec, validate_root=False)


if __name__ == '__main__':
    unittest.main()
