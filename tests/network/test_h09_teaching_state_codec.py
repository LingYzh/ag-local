import json
from hashlib import sha256
from unittest import TestCase

from tests.network.checkpoint_contract_fixture import CURRENT_FINGERPRINT, CURRENT_VERSION
from v5_server.business import h08_hero_trial as teaching
from v5_server.business.h09_state_codec import decode_state, encode_state
from v5_server.business.h09_state_schema import (
    CONTRACTS,
    CONTRACTS_V1,
    CONTRACTS_V2,
    CONTRACTS_V3,
    CONTRACTS_V4,
    CONTRACTS_V5,
    CONTRACTS_V6,
    CONTRACTS_V7,
    CONTRACTS_V8,
    CONTRACTS_V9,
    CONTRACTS_V10,
    CONTRACTS_V11,
    SCHEMA_VERSION,
    V1_FINGERPRINT,
    V2_FINGERPRINT,
    V3_FINGERPRINT,
    V4_FINGERPRINT,
    V5_FINGERPRINT,
    V6_FINGERPRINT,
    V7_FINGERPRINT,
    V8_FINGERPRINT,
    V9_FINGERPRINT,
    V10_FINGERPRINT,
    V11_FINGERPRINT,
)
from v5_server.network.codec import Codec


TEACHING_SYMBOL = "v5_server.business.h08_hero_trial.Projector"
V10_FROZEN_FINGERPRINT = "f05707bc81b1fa5442af40bcd8bab8c9a454baef5edb2d4087c28259f2bdf571"


class TeachingStateCodecTests(TestCase):
    def setUp(self):
        self.codec = Codec.__new__(Codec)

    def encode(self, value):
        return encode_state(value, codec=self.codec, validate_root=False)

    def decode(self, raw):
        return decode_state(raw, codec=self.codec, validate_root=False)

    def owner_node(self, doc):
        return next(node for node in doc["nodes"]
                    if node.get("type") == "object" and node.get("class") == TEACHING_SYMBOL)

    def test_schema11_adds_only_optional_typed_base_provider(self):
        self.assertEqual(SCHEMA_VERSION, CURRENT_VERSION)
        self.assertEqual(V10_FINGERPRINT, V10_FROZEN_FINGERPRINT)
        self.assertEqual(CURRENT_FINGERPRINT,
                         sha256(json.dumps([SCHEMA_VERSION, CONTRACTS], sort_keys=True,
                             separators=(",", ":")).encode("ascii")).hexdigest())

        v10_fields, v10_required = CONTRACTS_V10[TEACHING_SYMBOL]
        self.assertEqual(v10_fields, {"_provider": ("NoneType", "dict")})
        self.assertEqual(v10_required, ("_provider",))
        current_fields, current_required = CONTRACTS[TEACHING_SYMBOL]
        self.assertEqual(current_fields, {
            "_provider": ("NoneType", "dict"),
            "_base_provider": ("NoneType", "dict"),
        })
        self.assertEqual(current_required, ("_provider",))
        self.assertEqual(CONTRACTS_V11[TEACHING_SYMBOL], CONTRACTS[TEACHING_SYMBOL])

        for base_provider in (None, {"base_stage_list": []}):
            with self.subTest(base_provider=base_provider):
                projector = teaching.Projector({})
                projector._base_provider = base_provider
                raw = self.encode(projector)
                doc = json.loads(raw)
                self.assertEqual(doc["version"], CURRENT_VERSION)
                self.assertEqual(doc["schema"], CURRENT_FINGERPRINT)
                restored = self.decode(raw)
                self.assertEqual(vars(restored), vars(projector))
                doc.update(version=11, schema=V11_FINGERPRINT)
                historical = self.decode(json.dumps(doc).encode("ascii"))
                self.assertEqual(vars(historical), vars(projector))

        projector = teaching.Projector({})
        projector._base_provider = []
        with self.assertRaisesRegex(ValueError, "field-type-invalid"):
            self.encode(projector)

        projector = teaching.Projector({})
        doc = json.loads(self.encode(projector))
        self.owner_node(doc)["fields"].pop("_provider")
        with self.assertRaisesRegex(ValueError, "object-fields-invalid"):
            self.decode(json.dumps(doc).encode("ascii"))

    def test_schema10_and_earlier_readers_keep_the_frozen_owner_shape(self):
        self.assertEqual(
            sha256(json.dumps([10, CONTRACTS_V10], sort_keys=True,
                separators=(",", ":")).encode("ascii")).hexdigest(),
            V10_FROZEN_FINGERPRINT,
        )
        history = (
            (1, CONTRACTS_V1, V1_FINGERPRINT),
            (2, CONTRACTS_V2, V2_FINGERPRINT),
            (3, CONTRACTS_V3, V3_FINGERPRINT),
            (4, CONTRACTS_V4, V4_FINGERPRINT),
            (5, CONTRACTS_V5, V5_FINGERPRINT),
            (6, CONTRACTS_V6, V6_FINGERPRINT),
            (7, CONTRACTS_V7, V7_FINGERPRINT),
            (8, CONTRACTS_V8, V8_FINGERPRINT),
            (9, CONTRACTS_V9, V9_FINGERPRINT),
            (10, CONTRACTS_V10, V10_FINGERPRINT),
        )
        old_owner = teaching.Projector({})
        old_doc = json.loads(self.encode(old_owner))
        owner_node = self.owner_node(old_doc)
        self.assertEqual(set(owner_node["fields"]), {"_provider"})

        current = teaching.Projector({})
        current._base_provider = None
        injected_doc = json.loads(self.encode(current))
        self.assertIsNone(self.owner_node(injected_doc)["fields"]["_base_provider"])

        for version, contracts, fingerprint in history:
            with self.subTest(version=version):
                entry = contracts.get(TEACHING_SYMBOL)
                old_version_doc = json.loads(json.dumps(old_doc))
                old_version_doc.update(version=version, schema=fingerprint)
                if entry is None:
                    with self.assertRaisesRegex(ValueError, "node-invalid"):
                        self.decode(json.dumps(old_version_doc).encode("ascii"))
                else:
                    fields, required = entry
                    self.assertNotIn("_base_provider", fields)
                    self.assertIn("_provider", required)
                    restored = self.decode(json.dumps(old_version_doc).encode("ascii"))
                    self.assertIs(type(restored), teaching.Projector)
                    self.assertFalse(hasattr(restored, "_base_provider"))

                version_doc = json.loads(json.dumps(injected_doc))
                version_doc.update(version=version, schema=fingerprint)
                error = "node-invalid" if entry is None else "object-fields-invalid"
                with self.assertRaisesRegex(ValueError, error):
                    self.decode(json.dumps(version_doc).encode("ascii"))

        current_owner_without_base = teaching.Projector({})
        current_doc = json.loads(self.encode(current_owner_without_base))
        restored_current = self.decode(json.dumps(current_doc).encode("ascii"))
        self.assertIs(type(restored_current), teaching.Projector)
        self.assertFalse(hasattr(restored_current, "_base_provider"))


if __name__ == "__main__":
    import unittest

    unittest.main()
