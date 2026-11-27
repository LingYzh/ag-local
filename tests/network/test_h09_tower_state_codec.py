"""Current-schema persistence guards for the finite Tower projector DTO."""
import json
import unittest

from tests.network.test_h09_tower_projector import (
    NOW,
    SAVE_ID,
    accept_updates,
    allocation_for,
    begin_body,
    empty_allocation,
    make,
    provider_before,
    settle_body,
    values_for,
)
from tests.network.test_h08_item_grants import _own
from tests.network.checkpoint_contract_fixture import CURRENT_FINGERPRINT, CURRENT_VERSION
from v5_server.business import h09_tower_projector as tower
from v5_server.business.h09_hodur_projector import Projector as HodurProjector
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
    CONTRACTS_V10,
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
)
from v5_server.network.codec import Codec


TOWER_SYMBOL = "v5_server.business.h09_tower_projector.Projector"
TOWER_FIELDS = {"_provider", "_fresh", "_state", "_effects", "_changed"}
FROZEN_V9_FINGERPRINT = "4a1b585d65e9f56da499f5265c5d7cf933ae6f00341cfdd7787acf9611823f73"
FROZEN_V10_FINGERPRINT = "f05707bc81b1fa5442af40bcd8bab8c9a454baef5edb2d4087c28259f2bdf571"


class TowerStateCodecTests(unittest.TestCase):
    def setUp(self):
        self.codec = Codec.__new__(Codec)

    def encode(self, value):
        return encode_state(value, codec=self.codec, validate_root=False)

    def decode(self, raw):
        return decode_state(raw, codec=self.codec, validate_root=False)

    def _tower_values(self, stage_id=4010010):
        values = values_for(
            "captured",
            provider=provider_before(stage_id),
            save_id=SAVE_ID,
        )
        return values

    def _object_node(self, doc, symbol=TOWER_SYMBOL):
        return next(
            node for node in doc["nodes"]
            if node.get("type") == "object" and node.get("class") == symbol
        )

    def test_current_schema_roundtrip_keeps_only_the_five_field_cold_tower_dto(self):
        values = self._tower_values()
        marker = "complete-equipment-owner-must-not-enter-tower-dto"
        values[13009]["tower_test_owner_marker"] = marker
        projector = tower.Projector(values)

        self.assertEqual(set(vars(projector)), TOWER_FIELDS)
        self.assertEqual(set(projector.private_state_dto()), TOWER_FIELDS)
        raw = self.encode(projector)
        doc = json.loads(raw)
        self.assertEqual(doc["version"], CURRENT_VERSION)
        self.assertEqual(doc["schema"], CURRENT_FINGERPRINT)
        self.assertNotIn(marker.encode("ascii"), raw)

        restored = self.decode(raw)
        self.assertIs(type(restored), tower.Projector)
        self.assertEqual(set(vars(restored)), TOWER_FIELDS)
        self.assertEqual(vars(restored), vars(projector))
        self.assertNotIn("own", vars(restored))
        self.assertNotIn("equip_list", json.dumps(restored.private_state_dto()))

    def test_unpublished_carrier_even_empty_is_rejected_then_discarded(self):
        values = self._tower_values()
        own, balances, sources = _own(), {}, {}
        projector = tower.Projector(values)
        begin_tx = make(
            projector, "begin", begin_body(4010010, 1), empty_allocation(), NOW + 1,
            own, values, balances, sources,
        )
        projector.apply(begin_tx, own, values, balances, sources)
        accept_updates(projector, values, {})
        state_before_discard = projector.private_state_dto()
        projector._provider_updates = {}
        with self.assertRaisesRegex(ValueError, "checkpoint-unpublished-secondary-provider"):
            self.encode(projector)

        projector.discard_provider_updates()
        self.assertNotIn("_provider_updates", vars(projector))
        self.assertEqual(projector.private_state_dto(), state_before_discard)
        self.assertEqual(set(vars(self.decode(self.encode(projector)))), TOWER_FIELDS)

    def test_real_secondary_equipment_carrier_must_be_published_before_cold_encode(self):
        stage_id = 4010010
        values = self._tower_values(stage_id)
        own, balances, sources = _own(), {}, {}
        projector = tower.Projector(values)
        begin_tx = make(
            projector, "begin", begin_body(stage_id, 101), empty_allocation(), NOW + 1,
            own, values, balances, sources,
        )
        projector.apply(begin_tx, own, values, balances, sources)
        accept_updates(projector, values, {})

        timestamp = NOW + 2
        win_tx = make(
            projector, "settle", settle_body(projector, values, balances, sources, timestamp),
            allocation_for(stage_id, equipment_start=7002), timestamp,
            own, values, balances, sources,
        )
        projector.apply(win_tx, own, values, balances, sources)
        self.assertEqual(set(projector._provider_updates), {13009})
        with self.assertRaisesRegex(ValueError, "checkpoint-unpublished-secondary-provider"):
            self.encode(projector)

        owners = {}
        published = accept_updates(projector, values, owners)
        self.assertEqual(set(published), {13009})
        self.assertIn(13009, owners)
        self.assertTrue(any(row["equip_id"] == 7002 for row in owners[13009]._provider["equip_list"]))
        self.assertNotIn("_provider_updates", vars(projector))
        self.assertEqual(set(vars(self.decode(self.encode(projector)))), TOWER_FIELDS)

    def test_field_types_unknown_members_and_header_crosses_fail_closed(self):
        projector = tower.Projector(self._tower_values())

        wrong_type = tower.Projector(self._tower_values())
        wrong_type._changed = 1
        with self.assertRaisesRegex(ValueError, "checkpoint-object-field-type-invalid"):
            self.encode(wrong_type)
        doc = json.loads(self.encode(projector))
        self._object_node(doc)["fields"]["_changed"] = 1
        with self.assertRaisesRegex(ValueError, "checkpoint-object-field-type-invalid"):
            self.decode(json.dumps(doc).encode("ascii"))

        unknown = tower.Projector(self._tower_values())
        unknown._unexpected = True
        with self.assertRaisesRegex(ValueError, "checkpoint-object-fields-invalid"):
            self.encode(unknown)
        doc = json.loads(self.encode(projector))
        self._object_node(doc)["fields"]["_unexpected"] = True
        with self.assertRaisesRegex(ValueError, "checkpoint-object-fields-invalid"):
            self.decode(json.dumps(doc).encode("ascii"))

        current = json.loads(self.encode(projector))
        current.update(version=9, schema=CURRENT_FINGERPRINT)
        with self.assertRaisesRegex(ValueError, "checkpoint-header-invalid"):
            self.decode(json.dumps(current).encode("ascii"))
        current.update(version=10, schema=FROZEN_V9_FINGERPRINT)
        with self.assertRaisesRegex(ValueError, "checkpoint-header-invalid"):
            self.decode(json.dumps(current).encode("ascii"))

    def test_historical_v1_to_v9_contracts_stay_closed_while_v10_reads_hodur_and_tower(self):
        self.assertEqual(SCHEMA_VERSION, CURRENT_VERSION)
        self.assertEqual(schema_fingerprint(), CURRENT_FINGERPRINT)
        self.assertEqual(V9_FINGERPRINT, FROZEN_V9_FINGERPRINT)
        self.assertEqual(V10_FINGERPRINT, FROZEN_V10_FINGERPRINT)
        history = (
            (CONTRACTS_V1, V1_FINGERPRINT),
            (CONTRACTS_V2, V2_FINGERPRINT),
            (CONTRACTS_V3, V3_FINGERPRINT),
            (CONTRACTS_V4, V4_FINGERPRINT),
            (CONTRACTS_V5, V5_FINGERPRINT),
            (CONTRACTS_V6, V6_FINGERPRINT),
            (CONTRACTS_V7, V7_FINGERPRINT),
            (CONTRACTS_V8, V8_FINGERPRINT),
            (CONTRACTS_V9, V9_FINGERPRINT),
        )
        for contracts, fingerprint in history:
            with self.subTest(fingerprint=fingerprint):
                self.assertTrue(compatible_schema_context(fingerprint))
                self.assertNotIn(TOWER_SYMBOL, contracts)
        self.assertEqual(set(CONTRACTS_V10[TOWER_SYMBOL][0]), TOWER_FIELDS)
        self.assertEqual(set(CONTRACTS[TOWER_SYMBOL][0]), TOWER_FIELDS)

        hodur = HodurProjector({})
        hodur_doc = json.loads(self.encode(hodur))
        hodur_doc.update(version=10, schema=V10_FINGERPRINT)
        restored_hodur = self.decode(json.dumps(hodur_doc).encode("ascii"))
        self.assertIs(type(restored_hodur), HodurProjector)
        self.assertEqual(vars(restored_hodur), vars(hodur))

        tower_doc = json.loads(self.encode(tower.Projector(self._tower_values())))
        tower_doc.update(version=10, schema=V10_FINGERPRINT)
        restored_tower = self.decode(json.dumps(tower_doc).encode("ascii"))
        self.assertIs(type(restored_tower), tower.Projector)
        self.assertEqual(set(vars(restored_tower)), TOWER_FIELDS)


if __name__ == "__main__":
    unittest.main()
