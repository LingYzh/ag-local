"""Independent contract tests for the frozen native Warchess HexCfg table."""
from __future__ import annotations

import hashlib
import json
import unittest

from v5_server.business import h09_warchess_data_rules as embedded
from v5_server.business import h09_warchess_hex_rules as hex_rules
from v5_server.business import h09_warchess_rules as map_rules
from v5_server.business import h09_warchess as chess


HEX_FIELDS = {
    "explode",
    "name",
    "stonecaninteract",
    "interact",
    "id",
    "unchanged_hex",
    "stonecanmove",
    "move",
}


def resolve_embedded(type_id: int, status: int):
    table = embedded.DATA["hexes"]
    item = table.get(str(type_id * 10 + status)) if status else None
    return item or table.get(str(type_id))


class WarchessHexRulesTests(unittest.TestCase):
    def test_canonical_data_and_rules_hashes(self):
        rows = {key: dict(row) for key, row in hex_rules.DATA.items()}
        data_sha = hashlib.sha256(
            json.dumps(rows, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
        ).hexdigest()
        rules_sha = hashlib.sha256(
            json.dumps(hex_rules.RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
        ).hexdigest()

        self.assertEqual(len(rows), 141)
        self.assertEqual(data_sha, hex_rules.DATA_SHA256)
        self.assertEqual(data_sha, hex_rules.EXPECTED_DATA_SHA256)
        self.assertEqual(rules_sha, hex_rules.RULES_SHA256)
        self.assertEqual(rules_sha, hex_rules.EXPECTED_RULES_SHA256)
        self.assertEqual(hex_rules.SOURCE_BUNDLE_SHA256, "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019")
        self.assertEqual(hex_rules.SOURCE_ASSET, "WarchessHexCfg.lua")
        self.assertEqual(hex_rules.SOURCE_ASSET_SHA256, "2193a916f890046ab4c90ea61b2b85fb2ae20f6512bdd5f34304e0177a9fe1e6")
        for key, row in rows.items():
            self.assertEqual(set(row), HEX_FIELDS, key)
            self.assertEqual(row["id"], int(key), key)

    def test_native_20305_repair_and_78_other_shared_rows(self):
        native_ids = set(hex_rules.DATA)
        embedded_rows = embedded.DATA["hexes"]
        embedded_ids = set(embedded_rows)
        shared = native_ids & embedded_ids
        native_only = native_ids - embedded_ids

        self.assertEqual(len(native_ids), 141)
        self.assertEqual(len(embedded_ids), 79)
        self.assertEqual(len(shared), 79)
        self.assertEqual(len(native_only), 62)
        for key in shared - {"20305"}:
            self.assertEqual(dict(hex_rules.DATA[key]), embedded_rows[key], key)

        self.assertEqual(dict(hex_rules.DATA["20305"]), {
            "explode": 0,
            "name": "视骸化暗礁1--正常状态",
            "stonecaninteract": 0,
            "interact": 1,
            "id": 20305,
            "unchanged_hex": 0,
            "stonecanmove": 0,
            "move": 0,
        })
        self.assertNotEqual(dict(hex_rules.DATA["20305"]), embedded_rows["20305"])
        for key in native_only:
            row = dict(hex_rules.DATA[key])
            self.assertEqual(set(row), HEX_FIELDS, key)
            self.assertEqual(row["id"], int(key), key)

    def test_every_static_map_tile_type_has_native_hex_data(self):
        missing_from_embedded = set()
        references = set()
        for map_data in map_rules.MAPS.values():
            for tile in map_data["tiles"].values():
                type_id, status = tile["typeID"], tile["status"]
                references.add((type_id, status))
                if resolve_embedded(type_id, status) is None:
                    missing_from_embedded.add(type_id)

        self.assertEqual(len(map_rules.MAPS), 40)
        self.assertEqual(len(missing_from_embedded), 34)
        for type_id, status in references:
            row = hex_rules.lookup_hex(type_id, status)
            self.assertIn(row["id"], (type_id, type_id * 10 + status))
            self.assertEqual(set(row), HEX_FIELDS)

    def test_status_variant_precedes_base_and_unknown_status_falls_back(self):
        base = dict(hex_rules.DATA["20305"])
        variant = dict(hex_rules.DATA["203051"])

        self.assertEqual(hex_rules.lookup_hex(20305, 1), variant)
        self.assertNotEqual(variant, base)
        self.assertEqual(hex_rules.lookup_hex(20305, 2), base)
        self.assertEqual(hex_rules.lookup_hex(20305, 0), base)

    def test_runtime_lookup_changes_no_seed_or_permanent_reward_identity(self):
        self.assertEqual(chess.SEED_RULES_SHA256,
                         'c957aae203246085559c1afaebccc62e6767a51c106adf77d550cdde65a79e87')
        self.assertNotEqual(chess.RULES_SHA256, chess.SEED_RULES_SHA256)
        self.assertEqual(chess.RULES_DOCUMENT['native_hex_rules_sha256'], hex_rules.RULES_SHA256)
        projector = chess.Projector({0: {'fresh_policy_version': 10}})
        before = projector.private_state_dto()
        self.assertEqual(projector._hex({'typeID': 20305, 'status': 0})['id'], 20305)
        self.assertEqual(projector._hex({'typeID': 20501, 'status': 0})['interact'], 2)
        self.assertEqual(projector.private_state_dto(), before)
        # Native data exists without removing unsupported global/interaction gates.
        with self.assertRaisesRegex(ValueError, 'warchess-tile-config'):
            projector._hex({'typeID': True, 'status': 0})
        self.assertEqual(chess.CFG['hexes'], embedded.DATA['hexes'])

    def test_input_validation_unknown_rejection_and_copy_isolation(self):
        for bad_type_id, status in ((True, 0), (20305, False), ("20305", 0), (20305, 1.0), (-1, 0), (20305, -1), (0x100000000, 0), (20305, 0x100000000)):
            with self.subTest(type_id=bad_type_id, status=status):
                with self.assertRaises(ValueError):
                    hex_rules.lookup_hex(bad_type_id, status)
        with self.assertRaisesRegex(ValueError, "tile-config"):
            hex_rules.lookup_hex(0xFFFFFFFF, 0)

        first = hex_rules.lookup_hex(20305, 0)
        first["id"] = 7
        first["name"] = "caller mutation"
        second = hex_rules.lookup_hex(20305, 0)
        self.assertEqual(second["id"], 20305)
        self.assertEqual(second["name"], "视骸化暗礁1--正常状态")
        with self.assertRaises(TypeError):
            hex_rules.DATA["20305"]["id"] = 7


if __name__ == "__main__":
    unittest.main()
