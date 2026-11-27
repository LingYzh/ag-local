from copy import deepcopy
from hashlib import sha256
import json
from unittest import TestCase

from tests.network.checkpoint_contract_fixture import CURRENT_FINGERPRINT, CURRENT_VERSION
from v5_server.business import h09_hodur_projector as mode
from v5_server.business import h09_newbie_v3_projector as newbie
from v5_server.business.h09_state_codec import encode_state, decode_state, schema_fingerprint
from v5_server.business.h09_state_schema import CONTRACTS, CONTRACTS_V8, V8_FINGERPRINT
from v5_server.network.codec import Codec


class HodurStateCodecTests(TestCase):
    def setUp(self):
        self.codec = Codec.__new__(Codec)

    def encode(self, value):
        return encode_state(value, codec=self.codec, validate_root=False)

    def decode(self, raw):
        return decode_state(raw, codec=self.codec, validate_root=False)

    def test_exact_v8_reader_restores_newbie_but_cannot_admit_hodur(self):
        self.assertEqual(sha256(json.dumps([8, CONTRACTS_V8], sort_keys=True,
            separators=(',', ':')).encode('ascii')).hexdigest(), V8_FINGERPRINT)
        symbol = 'v5_server.business.h09_hodur_projector.Projector'
        self.assertNotIn(symbol, CONTRACTS_V8)
        self.assertIn(symbol, CONTRACTS)
        old = newbie.Projector({})
        doc = json.loads(self.encode(old))
        doc.update(version=8, schema=V8_FINGERPRINT)
        self.assertEqual(vars(self.decode(json.dumps(doc).encode())), vars(old))
        doc = json.loads(self.encode(mode.Projector({})))
        doc.update(version=8, schema=V8_FINGERPRINT)
        with self.assertRaisesRegex(ValueError, 'node-invalid'):
            self.decode(json.dumps(doc).encode())

    def test_current_state_effect_roundtrip_and_closed_five_fields(self):
        now = 1794800000
        values = {0: {'fresh_policy_version': 10}, -75: {'version': 1,
            'save_id': '12345678-1234-4234-8234-123456789abc',
            'initial_time': now, 'origin': 'fresh'}}
        projector = mode.Projector(values)
        tx = mode.make_intent(projector, 'normal_reset',
            {'activity_id': mode.TARGET_ID, 'chapter_id': 1}, now, {}, values, {}, {})
        projector.apply(tx, {}, values, {}, {})
        restored = self.decode(self.encode(projector))
        self.assertIs(type(restored), mode.Projector)
        self.assertEqual(vars(restored), vars(projector))
        restored.validate_current()
        self.assertEqual(schema_fingerprint(),
            CURRENT_FINGERPRINT)
        projector._unknown = True
        with self.assertRaisesRegex(ValueError, 'object-fields-invalid'):
            self.encode(projector)
        del projector._unknown
        doc = json.loads(self.encode(projector))
        node = next(row for row in doc['nodes'] if row.get('class') ==
                    'v5_server.business.h09_hodur_projector.Projector')
        node['fields']['_changed'] = None
        with self.assertRaisesRegex(ValueError, 'field-type-invalid'):
            self.decode(json.dumps(doc).encode())

    def test_version_and_fingerprint_cannot_be_crossed(self):
        doc = json.loads(self.encode(mode.Projector({})))
        self.assertEqual(doc['version'], CURRENT_VERSION)
        for version, fingerprint in ((8, schema_fingerprint()), (9, V8_FINGERPRINT),
                                     (10, schema_fingerprint()), (doc['version'] + 1, schema_fingerprint())):
            bad = deepcopy(doc)
            bad.update(version=version, schema=fingerprint)
            with self.subTest(version=version), self.assertRaisesRegex(ValueError, 'header-invalid'):
                self.decode(json.dumps(bad).encode())
