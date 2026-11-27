import copy
import hashlib
import json
import unittest

from tests.network import test_h09_osiris_projector as osiris_fixtures
from tests.network.checkpoint_contract_fixture import CURRENT_FINGERPRINT, CURRENT_VERSION
from v5_server.business.h08_weekly_mode_rules import Projector as WeeklyProjector
from v5_server.business.h09_ash_projector import Projector as AshProjector
from v5_server.business.h09_osiris_projector import (
    ACTION_BEGIN,
    ACTION_POINT_CLAIM,
    ACTION_SETTLE,
    Projector as OsirisProjector,
    make_intent,
)
from v5_server.business.h09_skuld_projector import Projector as SkuldProjector
from v5_server.business.h09_state_codec import (
    compatible_schema_context,
    decode_state,
    encode_state,
    schema_fingerprint,
)
from v5_server.business.h09_state_schema import (
    V13_FINGERPRINT, V14_FINGERPRINT, V15_FINGERPRINT, V16_FINGERPRINT, V17_FINGERPRINT, V18_FINGERPRINT,
    CONTRACTS_V1,
    CONTRACTS_V2,
    CONTRACTS_V3,
    CONTRACTS_V4,
    CONTRACTS_V5,
    CONTRACTS_V6,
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


OSIRIS_CLASS = "v5_server.business.h09_osiris_projector.Projector"
SKULD_CLASS = "v5_server.business.h09_skuld_projector.Projector"
SCHEMA7_FINGERPRINT = "2abdd7be40743742bae5656b2378f3a88de29e6cd0512dee1e641fa3ddc7d268"
SCHEMA13_FINGERPRINT = "ed151035fd5364a3a5140bee0a18f36ebb09ea18c9fe1cf3188234b0a16fef53"
SCHEMA14_FINGERPRINT = "ff5b7c252e64c3be54c06f1d7600749da4b33d1fd75f83557f3df0f0c1306042"
SCHEMA15_FINGERPRINT = "3c910cabe7c9f4c460b734bef5be6386aa33a902293c830a0592bb2952a7002a"
SCHEMA16_FINGERPRINT = "9accfd2b8076a622df19560538a86cacc71243b59b6da3d60ac1ff9b0846083c"
SCHEMA17_FINGERPRINT = "3b98b9e8968b3305e49ca5891f1269c6e996eab008474f969ad9f98a689bbece"
SCHEMA18_FINGERPRINT = "ecfbee08bcb1ac9f6ee9b0e98e62bed3225c1e3873531a90461081bbdbbaa107"
SCHEMA19_FINGERPRINT = "e286e9e5439b0b7a125a285ab23f8cab9c95d72ce2b4a47a2581a7aae42b673b"


class OsirisStateCodecTests(unittest.TestCase):
    def setUp(self):
        # Use independent codec instances for the write and cold read.
        self.writer = Codec.__new__(Codec)
        self.reader = Codec.__new__(Codec)

    def encode(self, value):
        return encode_state(value, codec=self.writer, validate_root=False)

    def decode(self, raw):
        return decode_state(raw, codec=self.reader, validate_root=False)

    @staticmethod
    def _raw(document):
        return json.dumps(
            document, ensure_ascii=True, sort_keys=True, separators=(",", ":")
        ).encode("ascii")

    @staticmethod
    def _object_node(document, class_name):
        return next(
            node
            for node in document["nodes"]
            if node.get("type") == "object" and node.get("class") == class_name
        )

    @staticmethod
    def _fingerprint(version, contracts):
        payload = json.dumps(
            [version, contracts], sort_keys=True, separators=(",", ":")
        ).encode("ascii")
        return hashlib.sha256(payload).hexdigest()

    def _nonempty_action_projectors(self):
        own, values, balances, sources = osiris_fixtures._fresh_env(
            include_seed=True
        )
        projector = OsirisProjector(values)
        stage_id = osiris_fixtures._normal_stages_ordered()[0]
        trial_hero = osiris_fixtures._captain_trial_hero()
        begin_tx = make_intent(
            projector,
            ACTION_BEGIN,
            {
                "real_stage_id": stage_id,
                "activity_id": 323801,
                "bid": 501,
                "hero_refs": [{"hero_id": trial_hero, "hero_type": 2}],
            },
            osiris_fixtures.NOW,
            own,
            values,
            balances,
            sources,
        )
        projector.apply(begin_tx, own, values, balances, sources)
        begun = copy.deepcopy(projector)

        settle_tx = make_intent(
            projector,
            ACTION_SETTLE,
            {
                "identity": projector.private_state_dto()["pending"],
                "report": {
                    "outcome": 1,
                    "elapsed_ms": 1500,
                    "stat_ids": [93],
                    "stat_values": [5],
                },
            },
            osiris_fixtures.NOW + 1,
            own,
            values,
            balances,
            sources,
        )
        projector.apply(settle_tx, own, values, balances, sources)
        settled = copy.deepcopy(projector)

        normal_stages = osiris_fixtures._normal_stages_ordered()
        claim_own, claim_values, claim_balances, claim_sources = (
            osiris_fixtures._captured_env(
                pass_stages=[(sid, 0) for sid in normal_stages],
                include_68171=True,
                include_seed=True,
            )
        )
        claimant = OsirisProjector(claim_values)
        claim_tx = make_intent(
            claimant,
            ACTION_POINT_CLAIM,
            {"ids": [32380101]},
            osiris_fixtures.NOW,
            claim_own,
            claim_values,
            claim_balances,
            claim_sources,
        )
        claimant.apply(
            claim_tx,
            claim_own,
            claim_values,
            claim_balances,
            claim_sources,
        )
        claimed = copy.deepcopy(claimant)
        return begun, settled, claimed

    def _schema6_skuld_fixture(self):
        # Hand-authored with the frozen schema-6 header and DTO shape. It is
        # independent of the schema-7 writer and proves the old reader remains
        # available after Osiris is registered.
        return {
            "version": 6,
            "schema": V6_FINGERPRINT,
            "root": {"ref": 0},
            "nodes": [
                {
                    "type": "object",
                    "class": SKULD_CLASS,
                    "fields": {
                        "_provider": {"ref": 1},
                        "_archives_provider": None,
                        "_fresh": False,
                        "_state": None,
                        "_provider_updates": {"ref": 2},
                        "_effects": {"ref": 3},
                        "_changed": False,
                    },
                },
                {"type": "dict", "items": [["score", 17]]},
                {"type": "dict", "items": []},
                {"type": "dict", "items": []},
            ],
        }

    def test_current_osiris_nullable_and_real_action_states_roundtrip_aliases(self):
        self.assertEqual(SCHEMA_VERSION, CURRENT_VERSION)
        self.assertEqual(schema_fingerprint(), CURRENT_FINGERPRINT)

        nullable = OsirisProjector({0: {"fresh_policy_version": 10}})
        expected_fields = {
            "_provider",
            "_points_provider",
            "_fresh",
            "_state",
            "_provider_updates",
            "_effects",
            "_changed",
        }
        self.assertEqual(set(vars(nullable)), expected_fields)
        self.assertIsNone(nullable._provider)
        self.assertIsNone(nullable._points_provider)
        self.assertIsNone(nullable._state)

        begun, settled, claimed = self._nonempty_action_projectors()
        for projector, action in (
            (begun, ACTION_BEGIN),
            (settled, ACTION_SETTLE),
            (claimed, ACTION_POINT_CLAIM),
        ):
            with self.subTest(action=action):
                self.assertIs(type(projector), OsirisProjector)
                self.assertEqual(set(vars(projector)), expected_fields)
                self.assertTrue(projector._state)
                self.assertEqual(projector._effects["action"], action)
                self.assertTrue(projector._changed)
                self.assertIs(type(projector._provider), dict)
                self.assertIs(type(projector._points_provider), dict)

        raw = self.encode(
            [
                nullable,
                begun,
                begun,
                begun._provider,
                begun._provider,
                settled,
                settled,
                claimed,
                claimed._points_provider,
            ]
        )
        document = json.loads(raw)
        self.assertEqual(document["version"], CURRENT_VERSION)
        self.assertEqual(document["schema"], CURRENT_FINGERPRINT)
        restored = self.decode(raw)
        self.assertEqual(vars(restored[0]), vars(nullable))
        self.assertIsNone(restored[0]._provider)
        self.assertIsNone(restored[0]._points_provider)
        self.assertIsNone(restored[0]._state)
        self.assertIs(type(restored[1]), OsirisProjector)
        self.assertIs(restored[1], restored[2])
        self.assertIs(restored[1]._provider, restored[3])
        self.assertIs(restored[3], restored[4])
        self.assertEqual(vars(restored[1]), vars(begun))
        self.assertIs(restored[5], restored[6])
        self.assertEqual(vars(restored[5]), vars(settled))
        self.assertIs(type(restored[7]), OsirisProjector)
        self.assertEqual(vars(restored[7]), vars(claimed))
        self.assertIs(restored[7]._points_provider, restored[8])

        historical = copy.deepcopy(document)
        historical.update(version=7, schema=V7_FINGERPRINT)
        restored_v7 = self.decode(self._raw(historical))
        self.assertEqual(vars(restored_v7[1]), vars(begun))
        self.assertEqual(vars(restored_v7[5]), vars(settled))
        self.assertEqual(vars(restored_v7[7]), vars(claimed))

    def test_osiris_dto_rejects_extra_missing_and_mistyped_fields_on_write_and_read(self):
        projector = self._nonempty_action_projectors()[0]
        projector._unexpected = None
        with self.assertRaisesRegex(ValueError, "object-fields-invalid"):
            self.encode(projector)
        del projector._unexpected

        original = projector._state
        del projector._state
        with self.assertRaisesRegex(ValueError, "object-fields-invalid"):
            self.encode(projector)
        projector._state = original

        original_fresh = projector._fresh
        projector._fresh = 1
        with self.assertRaisesRegex(ValueError, "object-field-type-invalid"):
            self.encode(projector)
        projector._fresh = original_fresh

        valid = json.loads(self.encode(projector))
        mutations = []

        extra = copy.deepcopy(valid)
        self._object_node(extra, OSIRIS_CLASS)["fields"]["_unexpected"] = None
        mutations.append((extra, "object-fields-invalid"))

        missing = copy.deepcopy(valid)
        self._object_node(missing, OSIRIS_CLASS)["fields"].pop("_state")
        mutations.append((missing, "object-fields-invalid"))

        mistyped = copy.deepcopy(valid)
        self._object_node(mistyped, OSIRIS_CLASS)["fields"]["_fresh"] = None
        mutations.append((mistyped, "object-field-type-invalid"))

        for malformed, reason in mutations:
            with self.subTest(reason=reason):
                with self.assertRaisesRegex(ValueError, reason):
                    self.decode(self._raw(malformed))

    def test_exact_historical_schema_pairs_and_current_context_are_admitted(self):
        expected = {
            1: (V1_FINGERPRINT, "58a48b71d2c106c3c8fcfc96173455a04e5205a62f570e14ef4c67aef129810a"),
            2: (V2_FINGERPRINT, "f61147d5c980a538cc0e0af5c78e758033d41902613c7351a2e362e66fc402cf"),
            3: (V3_FINGERPRINT, "312c118cb74f4340a0056b49571dac9421a2882ee56cb59c5c85b2121abaf4f1"),
            4: (V4_FINGERPRINT, "be0b08ffd44cdfb5b68df415ff653ced19f3b1a297a9febb626583a335c9cb9d"),
            5: (V5_FINGERPRINT, "e3b1bbddfe86a506b880f04b253719bd286b03416ab7b89bbe89e7409175817c"),
            6: (V6_FINGERPRINT, "7ac51c8c8a9f520513e677f7de229ccde6be7c99d3a60967c5a74368eb1bccc5"),
            7: (V7_FINGERPRINT, SCHEMA7_FINGERPRINT),
            13: (V13_FINGERPRINT, SCHEMA13_FINGERPRINT),
            14: (V14_FINGERPRINT, SCHEMA14_FINGERPRINT),
            15: (V15_FINGERPRINT, SCHEMA15_FINGERPRINT),
            16: (V16_FINGERPRINT, SCHEMA16_FINGERPRINT),
            17: (V17_FINGERPRINT, SCHEMA17_FINGERPRINT),
            19: (V19_FINGERPRINT, SCHEMA19_FINGERPRINT),
            20: (V20_FINGERPRINT, "1e806c3b23ac22892d05a8db73d7e92db13cca205c11e573f82bfd96694d3668"),
            CURRENT_VERSION: (schema_fingerprint(), CURRENT_FINGERPRINT),
        }
        self.assertEqual(V7_FINGERPRINT, SCHEMA7_FINGERPRINT)
        self.assertEqual(self._fingerprint(7, CONTRACTS_V7), V7_FINGERPRINT)
        self.assertIn(OSIRIS_CLASS, CONTRACTS_V7)
        for version, (fingerprint, literal) in expected.items():
            with self.subTest(version=version):
                self.assertEqual(fingerprint, literal)
                self.assertTrue(compatible_schema_context(fingerprint))

        self.assertEqual(self._fingerprint(6, CONTRACTS_V6), V6_FINGERPRINT)
        self.assertEqual(V6_FINGERPRINT, "7ac51c8c8a9f520513e677f7de229ccde6be7c99d3a60967c5a74368eb1bccc5")
        self.assertNotIn(OSIRIS_CLASS, CONTRACTS_V6)
        self.assertIn(SKULD_CLASS, CONTRACTS_V6)
        self.assertEqual(
            CONTRACTS_V6[SKULD_CLASS],
            [
                {
                    "_provider": ("NoneType", "dict"),
                    "_archives_provider": ("NoneType", "dict"),
                    "_fresh": ("bool",),
                    "_state": ("NoneType", "dict"),
                    "_provider_updates": ("dict",),
                    "_effects": ("dict",),
                    "_changed": ("bool",),
                },
                (
                    "_provider",
                    "_archives_provider",
                    "_fresh",
                    "_state",
                    "_provider_updates",
                    "_effects",
                    "_changed",
                ),
            ],
        )
        self.assertNotIn(OSIRIS_CLASS, CONTRACTS_V1)
        self.assertNotIn(OSIRIS_CLASS, CONTRACTS_V2)
        self.assertNotIn(OSIRIS_CLASS, CONTRACTS_V3)
        self.assertNotIn(OSIRIS_CLASS, CONTRACTS_V4)
        self.assertNotIn(OSIRIS_CLASS, CONTRACTS_V5)

        for unknown in ("0" * 64, "a" * 64, True, None):
            with self.subTest(unknown=unknown):
                self.assertFalse(compatible_schema_context(unknown))

        valid = json.loads(self.encode(self._nonempty_action_projectors()[0]))
        for version, fingerprint in (
            (7, schema_fingerprint()),
            (6, SCHEMA7_FINGERPRINT),
            (7, V6_FINGERPRINT),
            (8, SCHEMA7_FINGERPRINT),
            (8, V6_FINGERPRINT),
            (12, V7_FINGERPRINT),
            (True, V1_FINGERPRINT),
        ):
            malformed = copy.deepcopy(valid)
            malformed.update(version=version, schema=fingerprint)
            with self.subTest(version=version, fingerprint=fingerprint):
                with self.assertRaisesRegex(ValueError, "header-invalid"):
                    self.decode(self._raw(malformed))

    def test_exact_schema6_skuld_fixture_restores_but_old_readers_reject_osiris_or_new_fields(self):
        self.assertEqual(V6_FINGERPRINT, "7ac51c8c8a9f520513e677f7de229ccde6be7c99d3a60967c5a74368eb1bccc5")
        old6 = self._schema6_skuld_fixture()
        restored = self.decode(self._raw(old6))
        self.assertIs(type(restored), SkuldProjector)
        self.assertEqual(
            vars(restored),
            {
                "_provider": {"score": 17},
                "_archives_provider": None,
                "_fresh": False,
                "_state": None,
                "_provider_updates": {},
                "_effects": {},
                "_changed": False,
            },
        )

        old6_extra = copy.deepcopy(old6)
        self._object_node(old6_extra, SKULD_CLASS)["fields"]["_osiris_state"] = None
        with self.assertRaisesRegex(ValueError, "object-fields-invalid"):
            self.decode(self._raw(old6_extra))

        osiris = json.loads(self.encode(self._nonempty_action_projectors()[0]))
        for version, fingerprint in ((5, V5_FINGERPRINT), (6, V6_FINGERPRINT)):
            malformed = copy.deepcopy(osiris)
            malformed.update(version=version, schema=fingerprint)
            with self.subTest(version=version):
                with self.assertRaisesRegex(ValueError, "node-invalid"):
                    self.decode(self._raw(malformed))


if __name__ == "__main__":
    unittest.main()
