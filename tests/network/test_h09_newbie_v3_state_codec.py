from copy import deepcopy
from hashlib import sha256
import json
import unittest

from tests.network.checkpoint_contract_fixture import CURRENT_FINGERPRINT, CURRENT_VERSION
from v5_server.business import h09_newbie_v3_data as data
from v5_server.business import h09_newbie_v3_projector as newbie
from v5_server.business.h08_weekly_mode_rules import Projector as WeeklyProjector
from v5_server.business.h09_state_codec import (
    compatible_schema_context,
    decode_state,
    encode_state,
    schema_fingerprint,
)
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


_NOW = 1_793_000_000
_SAVE_ID = "3b241101-e2bb-4255-8caf-4136c566a962"
_UID_EXISTING = 7001
_UID_NEW = 9001
_NEWBIE_SYMBOL = "v5_server.business.h09_newbie_v3_projector.Projector"
_EXPECTED_CONTRACT = [
    {
        "_provider": ("NoneType", "dict"),
        "_fresh": ("bool",),
        "_state": ("NoneType", "dict"),
        "_provider_updates": ("dict",),
        "_effects": ("dict",),
        "_changed": ("bool",),
    },
    ("_provider", "_fresh", "_state", "_provider_updates", "_effects", "_changed"),
]


def _profile():
    return {
        "icon_list": [],
        "icon_frame_list": [],
        "all_sticker_list": [],
        "all_background_list": [],
        "poster_background_list": [],
        "tag_info_list": [],
        "information_background_list": [],
        "all_foreground_list": [],
        "chat_bubble_list": [],
    }


def _own():
    return {
        "hero_info_list": [],
        "piece_list": [],
        "proposal_list": [],
        "archives": [],
        "favorites": [],
    }


def _values():
    return {
        -72: {"version": 1, "fresh": True},
        -73: {
            "version": 1,
            "save_id": _SAVE_ID,
            "receipt_signs": [],
            "receipt_levels": [],
            "receipt_points": [],
            "main_claimed_ids": [],
            "curriculum_claimed_ids": [],
            "offer_claimed_ids": [],
            "user_level": 60,
            "activation_stage": data.UNLOCK_STAGE_ID,
        },
        10503: {"timestamp": _NOW},
        12009: {"hero_num": 57},
        13009: {"equip_list": []},
        15009: {"currency_list": [{"id": 5, "num": 3}]},
        17009: {"material_list": []},
        32009: _profile(),
        46011: {"servant_list": [{
            "uid": _UID_EXISTING,
            "id": 2540999,
            "stage": 1,
            "is_locked": 0,
        }]},
        58001: {"furnitures": []},
        59011: {
            "completed_time": 0,
            "trigger_time": 0,
            "max_phase": 1,
            "got_pt_id_list": [],
            "version_id": data.NEWBIE_VERSION,
            "newbie_sign": {"now_sign_times": 0, "last_sign_timestamp": 0},
            "newbie_level_reward": {"received_level_list": []},
            "newbie_recharge_reward": {"paid_marker": {"receipt": 4}},
        },
    }


def _wallet():
    return {5: 3}, {5: 15009}


def _active_claim_projector():
    values, own = _values(), _own()
    balances, sources = _wallet()
    projector = newbie.Projector(values)
    activate = newbie.make_intent(
        projector, newbie.ACTION_ACTIVATE,
        {"stage_id": data.UNLOCK_STAGE_ID}, _NOW,
        own, values, balances, sources,
    )
    projector.apply(activate, own, values, balances, sources)

    sign = newbie.make_intent(
        projector, newbie.ACTION_CLAIM_SIGN, {}, _NOW + 1,
        own, values, balances, sources,
    )
    self_items = projector.apply(sign, own, values, balances, sources)
    if self_items != [{"id": 1037, "num": 1}]:
        raise AssertionError("first sign grant did not return the configured hero")
    values.update(deepcopy(projector._provider_updates))

    level = newbie.make_intent(
        projector,
        newbie.ACTION_CLAIM_LEVEL,
        {"level": 60, "servant_uids": [_UID_NEW]},
        _NOW + 2,
        own,
        values,
        balances,
        sources,
    )
    level_items = projector.apply(level, own, values, balances, sources)
    if level_items != [{"id": 2540999, "num": 1}]:
        raise AssertionError("level 60 grant did not return the configured servant")
    projector.validate_current()
    return projector, own, values, balances, sources


def _packet(doc):
    return json.dumps(doc, sort_keys=True, separators=(",", ":")).encode("ascii")


class NewbieV3StateCodecTests(unittest.TestCase):
    def setUp(self):
        self.codec = Codec.__new__(Codec)

    def encode(self, value):
        return encode_state(value, codec=self.codec, validate_root=False)

    def decode(self, raw):
        return decode_state(raw, codec=self.codec, validate_root=False)

    def test_schema8_contract_is_exact_and_v1_to_v7_readers_remain_frozen(self):
        self.assertEqual(SCHEMA_VERSION, CURRENT_VERSION)
        self.assertEqual(CONTRACTS[_NEWBIE_SYMBOL], _EXPECTED_CONTRACT)
        self.assertEqual(CONTRACTS_V8[_NEWBIE_SYMBOL], _EXPECTED_CONTRACT)
        self.assertEqual(CONTRACTS_V9[_NEWBIE_SYMBOL], _EXPECTED_CONTRACT)
        self.assertEqual(V8_FINGERPRINT,
                         '7f845e74a5d297f7b14d123f3281194fc0d5baa8374c20a64848315673769956')
        self.assertEqual(sha256(json.dumps([8, CONTRACTS_V8], sort_keys=True,
            separators=(',', ':')).encode('ascii')).hexdigest(), V8_FINGERPRINT)
        self.assertEqual(V9_FINGERPRINT,
                         '4a1b585d65e9f56da499f5265c5d7cf933ae6f00341cfdd7787acf9611823f73')
        self.assertEqual(sha256(json.dumps([9, CONTRACTS_V9], sort_keys=True,
            separators=(',', ':')).encode('ascii')).hexdigest(), V9_FINGERPRINT)
        self.assertNotIn(_NEWBIE_SYMBOL, CONTRACTS_V7)
        self.assertEqual(
            sha256(json.dumps([7, CONTRACTS_V7], sort_keys=True,
                               separators=(",", ":")).encode("ascii")).hexdigest(),
            "2abdd7be40743742bae5656b2378f3a88de29e6cd0512dee1e641fa3ddc7d268",
        )
        self.assertEqual(V7_FINGERPRINT,
                         "2abdd7be40743742bae5656b2378f3a88de29e6cd0512dee1e641fa3ddc7d268")
        self.assertEqual(V1_FINGERPRINT, "58a48b71d2c106c3c8fcfc96173455a04e5205a62f570e14ef4c67aef129810a")
        self.assertEqual(V2_FINGERPRINT, "f61147d5c980a538cc0e0af5c78e758033d41902613c7351a2e362e66fc402cf")
        self.assertEqual(V3_FINGERPRINT, "312c118cb74f4340a0056b49571dac9421a2882ee56cb59c5c85b2121abaf4f1")
        self.assertEqual(V4_FINGERPRINT, "be0b08ffd44cdfb5b68df415ff653ced19f3b1a297a9febb626583a335c9cb9d")
        self.assertEqual(V5_FINGERPRINT, "e3b1bbddfe86a506b880f04b253719bd286b03416ab7b89bbe89e7409175817c")
        self.assertEqual(V6_FINGERPRINT, "7ac51c8c8a9f520513e677f7de229ccde6be7c99d3a60967c5a74368eb1bccc5")
        # The snapshots stay independent copies of their predecessor schemas.
        for version, contracts in (
            (1, CONTRACTS_V1), (2, CONTRACTS_V2), (3, CONTRACTS_V3),
            (4, CONTRACTS_V4), (5, CONTRACTS_V5), (6, CONTRACTS_V6),
        ):
            with self.subTest(version=version):
                self.assertNotIn(_NEWBIE_SYMBOL, contracts)
        self.assertIn(_NEWBIE_SYMBOL, CONTRACTS)

    def test_current_projector_roundtrip_keeps_state_effect_paid_servant_and_own_owners(self):
        projector, own, values, balances, sources = _active_claim_projector()
        projector.validate_current()
        raw = self.encode({
            "projector": projector,
            "own": own,
            "values": values,
            "balances": balances,
            "sources": sources,
        })
        header = json.loads(raw)
        self.assertEqual(header["version"], CURRENT_VERSION)
        self.assertEqual(header["schema"], schema_fingerprint())
        self.assertEqual(SCHEMA_VERSION, header["version"])
        self.assertEqual(
            schema_fingerprint(),
            CURRENT_FINGERPRINT,
        )

        restored = self.decode(raw)
        restored_projector = restored["projector"]
        restored_projector.validate_current()
        self.assertIs(type(restored_projector), newbie.Projector)
        self.assertEqual(restored_projector._state, projector._state)
        self.assertEqual(restored_projector._effects, projector._effects)
        self.assertEqual(
            restored_projector._provider["newbie_recharge_reward"],
            {"paid_marker": {"receipt": 4}},
        )
        servant_rows = restored_projector._provider_updates[46011]["servant_list"]
        self.assertEqual(servant_rows[-1], {
            "uid": _UID_NEW, "id": 2540999, "stage": 1, "is_locked": 0,
        })
        self.assertIs(type(next(iter(restored_projector._provider_updates))), int)
        self.assertEqual(
            next(row for row in restored["own"]["hero_info_list"]
                 if row["hero_base_info"]["id"] == 1037)["unlock"],
            1,
        )
        self.assertNotIn("servant_list", restored["own"])
        self.assertEqual(restored["values"][46011]["servant_list"], [
            {"uid": _UID_EXISTING, "id": 2540999, "stage": 1, "is_locked": 0},
        ])
        self.assertEqual(
            restored["values"][59011]["newbie_recharge_reward"],
            {"paid_marker": {"receipt": 4}},
        )
        self.assertTrue(all(type(key) is int for key in restored["values"]))
        self.assertEqual(restored["balances"], balances)
        self.assertEqual(restored["sources"], sources)

        historical = deepcopy(header)
        historical.update(version=9, schema=V9_FINGERPRINT)
        restored_v9 = self.decode(_packet(historical))
        self.assertIs(type(restored_v9["projector"]), newbie.Projector)
        self.assertEqual(vars(restored_v9["projector"]), vars(projector))

    def test_exact_schema7_packet_reads_and_schema7_rejects_new_class_and_extra_fields(self):
        legacy = WeeklyProjector({})
        raw = self.encode(legacy)
        doc = json.loads(raw)
        doc.update(version=7, schema=V7_FINGERPRINT)
        restored = self.decode(_packet(doc))
        self.assertIs(type(restored), WeeklyProjector)
        self.assertEqual(vars(restored), vars(legacy))

        newbie_doc = json.loads(self.encode(newbie.Projector({})))
        newbie_doc.update(version=7, schema=V7_FINGERPRINT)
        with self.assertRaisesRegex(ValueError, "checkpoint-node-invalid"):
            self.decode(_packet(newbie_doc))

        extra_doc = json.loads(raw)
        weekly_node = next(node for node in extra_doc["nodes"]
                           if node.get("type") == "object"
                           and node.get("class") == "v5_server.business.h08_weekly_mode_rules.Projector")
        weekly_node["fields"]["_not_in_v7"] = 1
        extra_doc.update(version=7, schema=V7_FINGERPRINT)
        with self.assertRaisesRegex(ValueError, "checkpoint-object-fields-invalid"):
            self.decode(_packet(extra_doc))

    def test_header_version_and_fingerprint_pairs_are_closed(self):
        raw = self.encode(WeeklyProjector({}))
        doc = json.loads(raw)
        current = schema_fingerprint()
        for version, fingerprint in (
            (7, current),
            (8, V7_FINGERPRINT),
            (8, "0" * 64),
            (8, current),
            (9, V8_FINGERPRINT),
            (10, current),
            (11, current),
            (12, V11_FINGERPRINT),
            (12, V9_FINGERPRINT),
            (6, V7_FINGERPRINT),
            (7, "0" * 64),
        ):
            with self.subTest(version=version, fingerprint=fingerprint):
                bad = deepcopy(doc)
                bad.update(version=version, schema=fingerprint)
                with self.assertRaisesRegex(ValueError, "checkpoint-header-invalid"):
                    self.decode(_packet(bad))

        self.assertTrue(all(compatible_schema_context(value) for value in (
            current, V11_FINGERPRINT, V10_FINGERPRINT, V9_FINGERPRINT,
            V8_FINGERPRINT, V7_FINGERPRINT, V6_FINGERPRINT, V5_FINGERPRINT,
            V4_FINGERPRINT, V3_FINGERPRINT, V2_FINGERPRINT, V1_FINGERPRINT,
        )))
        self.assertFalse(compatible_schema_context("0" * 64))

    def test_cold_projector_graph_alias_is_preserved_and_cycle_is_rejected(self):
        cold = newbie.Projector({})
        cold.validate_current()
        restored = self.decode(self.encode({"first": cold, "second": cold, 11: "typed"}))
        self.assertIs(restored["first"], restored["second"])
        self.assertEqual(restored[11], "typed")
        self.assertIs(type(next(key for key in restored if type(key) is int)), int)
        restored["first"].validate_current()

        cyclic = {"projector": cold}
        cyclic["self"] = cyclic
        with self.assertRaisesRegex(ValueError, "checkpoint-cycle"):
            self.encode(cyclic)

    def test_nested_typed_owner_keys_and_receipt_ordinals_need_projector_validation(self):
        projector, _own_value, _values_value, _balances, _sources = _active_claim_projector()

        typed_owner = deepcopy(projector)
        typed_owner._provider_updates = {
            "46011": deepcopy(typed_owner._provider_updates[46011]),
        }
        decoded_typed = self.decode(self.encode(typed_owner))
        self.assertEqual(next(iter(decoded_typed._provider_updates)), "46011")
        with self.assertRaises(ValueError):
            decoded_typed.validate_current()

        bad_ordinal = deepcopy(projector)
        bad_ordinal._effects["level_receipts"] = [30]
        decoded_ordinal = self.decode(self.encode(bad_ordinal))
        self.assertEqual(decoded_ordinal._effects["level_receipts"], [30])
        with self.assertRaises(ValueError):
            decoded_ordinal.validate_current()


if __name__ == "__main__":
    unittest.main()
