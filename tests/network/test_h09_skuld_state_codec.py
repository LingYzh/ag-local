import copy
import json
import unittest

from tests.network.checkpoint_contract_fixture import CURRENT_FINGERPRINT, CURRENT_VERSION
from v5_server.business.h08_weekly_mode_rules import Projector as WeeklyProjector
from v5_server.business.h09_ash_projector import Projector as AshProjector
from v5_server.business.h09_skuld_projector import (
    ACTION_MARK,
    Projector as SkuldProjector,
    RULES_DOCUMENT,
    make_intent,
)
from v5_server.business.h09_state_codec import (
    compatible_schema_context,
    decode_state,
    encode_state,
    schema_fingerprint,
)
from v5_server.business.h09_state_schema import (
    V13_FINGERPRINT, V14_FINGERPRINT, V15_FINGERPRINT, V16_FINGERPRINT, V17_FINGERPRINT, V18_FINGERPRINT,
    CONTRACTS_V7,
    SCHEMA_VERSION, V19_FINGERPRINT, V20_FINGERPRINT,
    V1_FINGERPRINT,
    V2_FINGERPRINT,
    V3_FINGERPRINT,
    V4_FINGERPRINT,
    V5_FINGERPRINT,
    V6_FINGERPRINT,
    V7_FINGERPRINT,
)
from v5_server.network.codec import Codec

SCHEMA13_FINGERPRINT = "ed151035fd5364a3a5140bee0a18f36ebb09ea18c9fe1cf3188234b0a16fef53"
SCHEMA14_FINGERPRINT = "ff5b7c252e64c3be54c06f1d7600749da4b33d1fd75f83557f3df0f0c1306042"
SCHEMA15_FINGERPRINT = "3c910cabe7c9f4c460b734bef5be6386aa33a902293c830a0592bb2952a7002a"
SCHEMA16_FINGERPRINT = "9accfd2b8076a622df19560538a86cacc71243b59b6da3d60ac1ff9b0846083c"
SCHEMA17_FINGERPRINT = "3b98b9e8968b3305e49ca5891f1269c6e996eab008474f969ad9f98a689bbece"
SCHEMA18_FINGERPRINT = "ecfbee08bcb1ac9f6ee9b0e98e62bed3225c1e3873531a90461081bbdbbaa107"
SCHEMA19_FINGERPRINT = "e286e9e5439b0b7a125a285ab23f8cab9c95d72ce2b4a47a2581a7aae42b673b"


class SkuldStateCodecTests(unittest.TestCase):
    def setUp(self):
        self.codec = Codec.__new__(Codec)

    def encode(self, value):
        return encode_state(value, codec=self.codec, validate_root=False)

    def decode(self, raw):
        return decode_state(raw, codec=self.codec, validate_root=False)

    @staticmethod
    def _raw(document):
        return json.dumps(
            document, ensure_ascii=True, sort_keys=True, separators=(",", ":")
        ).encode("ascii")

    @staticmethod
    def _skuld_node(document):
        return next(
            node
            for node in document["nodes"]
            if node.get("type") == "object"
            and node.get("class") == "v5_server.business.h09_skuld_projector.Projector"
        )

    @staticmethod
    def _fresh_values():
        context_key = RULES_DOCUMENT["context_contract"]["server_only_key"]
        return {
            0: {"fresh_policy_version": 10},
            context_key: {
                "version": 1,
                "save_id": "12345678-1234-4123-8123-123456789abc",
                "receipt_nodes": [],
                "receipt_points": [],
            },
            15009: {"currency_list": []},
            17009: {"material_list": []},
        }

    def _filled_mark_projector(self):
        values = self._fresh_values()
        balances = {}
        sources = {}
        own = {}
        projector = SkuldProjector(values)
        intent = make_intent(
            projector, ACTION_MARK, {"key": 5}, 101, own, values, balances, sources
        )
        self.assertEqual(intent["request"]["action"], ACTION_MARK)
        projector.apply(intent, own, values, balances, sources)
        self.assertEqual(projector._state["marks"], [5])
        self.assertEqual(projector._effects["action"], ACTION_MARK)
        self.assertIs(projector._effects["changed"], True)
        self.assertIs(projector._changed, True)
        return projector

    def test_current_schema12_nullable_and_filled_mark_intent_roundtrip_aliases(self):
        self.assertEqual(SCHEMA_VERSION, CURRENT_VERSION)
        self.assertEqual(schema_fingerprint(), CURRENT_FINGERPRINT)

        nullable = SkuldProjector({0: {"fresh_policy_version": 10}})
        filled = self._filled_mark_projector()
        expected_fields = {
            "_provider",
            "_archives_provider",
            "_fresh",
            "_state",
            "_provider_updates",
            "_effects",
            "_changed",
        }
        self.assertEqual(set(vars(nullable)), expected_fields)
        self.assertEqual(set(vars(filled)), expected_fields)
        self.assertIsNone(nullable._provider)
        self.assertIsNone(nullable._archives_provider)
        self.assertIsNone(nullable._state)
        self.assertEqual(nullable._provider_updates, {})
        self.assertEqual(nullable._effects, {})

        raw = self.encode([nullable, filled, filled, filled._provider, filled._provider])
        document = json.loads(raw)
        self.assertEqual(document["version"], CURRENT_VERSION)
        self.assertEqual(document["schema"], CURRENT_FINGERPRINT)
        restored = self.decode(raw)
        self.assertIs(type(restored[0]), SkuldProjector)
        self.assertEqual(vars(restored[0]), vars(nullable))
        self.assertIsNone(restored[0]._provider)
        self.assertIsNone(restored[0]._archives_provider)
        self.assertIsNone(restored[0]._state)
        self.assertIs(restored[1], restored[2])
        self.assertIs(restored[1]._provider, restored[3])
        self.assertIs(restored[3], restored[4])
        self.assertEqual(vars(restored[1]), vars(filled))
        self.assertEqual(restored[1]._state["marks"], [5])
        self.assertEqual(restored[1]._effects["action"], ACTION_MARK)

        historical = copy.deepcopy(document)
        historical.update(version=7, schema=V7_FINGERPRINT)
        restored_v7 = self.decode(self._raw(historical))
        self.assertEqual(vars(restored_v7[0]), vars(nullable))
        self.assertEqual(vars(restored_v7[1]), vars(filled))
        self.assertIs(restored_v7[1], restored_v7[2])

    def test_skuld_dto_rejects_extra_missing_and_mistyped_fields_on_write_and_read(self):
        projector = self._filled_mark_projector()
        projector._unexpected = None
        with self.assertRaisesRegex(ValueError, "object-fields-invalid"):
            self.encode(projector)
        del projector._unexpected

        original_state = projector._state
        del projector._state
        with self.assertRaisesRegex(ValueError, "object-fields-invalid"):
            self.encode(projector)
        projector._state = original_state

        original_fresh = projector._fresh
        projector._fresh = 1
        with self.assertRaisesRegex(ValueError, "object-field-type-invalid"):
            self.encode(projector)
        projector._fresh = original_fresh

        valid = json.loads(self.encode(projector))
        mutations = []

        extra = copy.deepcopy(valid)
        self._skuld_node(extra)["fields"]["_unexpected"] = None
        mutations.append((extra, "object-fields-invalid"))

        missing = copy.deepcopy(valid)
        self._skuld_node(missing)["fields"].pop("_state")
        mutations.append((missing, "object-fields-invalid"))

        mistyped = copy.deepcopy(valid)
        self._skuld_node(mistyped)["fields"]["_fresh"] = None
        mutations.append((mistyped, "object-field-type-invalid"))

        for malformed, reason in mutations:
            with self.subTest(reason=reason):
                with self.assertRaisesRegex(ValueError, reason):
                    self.decode(self._raw(malformed))

    def test_v5_reader_rejects_skuld_but_still_reads_ash_and_weekly(self):
        skuld = self._filled_mark_projector()
        skuld_doc = json.loads(self.encode(skuld))
        skuld_doc.update(version=5, schema=V5_FINGERPRINT)
        with self.assertRaisesRegex(ValueError, "node-invalid"):
            self.decode(self._raw(skuld_doc))

        ash = AshProjector({})
        weekly = WeeklyProjector({})
        weekly._dream_normal_state = {"week": 20261109, "stages": {"area": 4}}
        old_graph = json.loads(self.encode([ash, weekly]))
        old_graph.update(version=5, schema=V5_FINGERPRINT)
        restored = self.decode(self._raw(old_graph))
        self.assertIs(type(restored[0]), AshProjector)
        self.assertEqual(vars(restored[0]), vars(ash))
        self.assertIs(type(restored[1]), WeeklyProjector)
        self.assertEqual(vars(restored[1]), vars(weekly))

    def test_only_exact_historical_and_current_pairs_and_known_context_hashes_are_admitted(self):
        current = schema_fingerprint()
        expected = {
            1: (V1_FINGERPRINT, "58a48b71d2c106c3c8fcfc96173455a04e5205a62f570e14ef4c67aef129810a"),
            2: (V2_FINGERPRINT, "f61147d5c980a538cc0e0af5c78e758033d41902613c7351a2e362e66fc402cf"),
            3: (V3_FINGERPRINT, "312c118cb74f4340a0056b49571dac9421a2882ee56cb59c5c85b2121abaf4f1"),
            4: (V4_FINGERPRINT, "be0b08ffd44cdfb5b68df415ff653ced19f3b1a297a9febb626583a335c9cb9d"),
            5: (V5_FINGERPRINT, "e3b1bbddfe86a506b880f04b253719bd286b03416ab7b89bbe89e7409175817c"),
            6: (V6_FINGERPRINT, "7ac51c8c8a9f520513e677f7de229ccde6be7c99d3a60967c5a74368eb1bccc5"),
            7: (V7_FINGERPRINT, "2abdd7be40743742bae5656b2378f3a88de29e6cd0512dee1e641fa3ddc7d268"),
            13: (V13_FINGERPRINT, SCHEMA13_FINGERPRINT),
            14: (V14_FINGERPRINT, SCHEMA14_FINGERPRINT),
            15: (V15_FINGERPRINT, SCHEMA15_FINGERPRINT),
            16: (V16_FINGERPRINT, SCHEMA16_FINGERPRINT),
            17: (V17_FINGERPRINT, SCHEMA17_FINGERPRINT),
            18: (V18_FINGERPRINT, SCHEMA18_FINGERPRINT),
            19: (V19_FINGERPRINT, SCHEMA19_FINGERPRINT),
            20: (V20_FINGERPRINT, "1e806c3b23ac22892d05a8db73d7e92db13cca205c11e573f82bfd96694d3668"),
            CURRENT_VERSION: (schema_fingerprint(), CURRENT_FINGERPRINT),
        }
        for version, (fingerprint, literal) in expected.items():
            with self.subTest(version=version):
                self.assertEqual(fingerprint, literal)
                self.assertTrue(compatible_schema_context(fingerprint))

        for unknown in ("0" * 64, "a" * 64, True, None):
            with self.subTest(unknown=unknown):
                self.assertFalse(compatible_schema_context(unknown))

        valid = json.loads(self.encode(self._filled_mark_projector()))
        invalid_headers = (
            (5, current),
            (6, V5_FINGERPRINT),
            (6, V4_FINGERPRINT),
            (5, V3_FINGERPRINT),
            (6, current),
            (7, V6_FINGERPRINT),
            (8, current),
            (7, current),
            (12, V7_FINGERPRINT),
            (True, V1_FINGERPRINT),
        )
        for version, fingerprint in invalid_headers:
            malformed = copy.deepcopy(valid)
            malformed.update(version=version, schema=fingerprint)
            with self.subTest(version=version, fingerprint=fingerprint):
                with self.assertRaisesRegex(ValueError, "header-invalid"):
                    self.decode(self._raw(malformed))


if __name__ == "__main__":
    unittest.main()
