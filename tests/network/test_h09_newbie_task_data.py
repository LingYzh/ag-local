"""Pure static parity tests for the pinned newbie task catalog."""
import hashlib
import ast
import json
from pathlib import Path
import unittest

from tools.research.current_config_tables import plain, read_constant_return
from v5_server.business import h09_newbie_task_data as catalog


ROOT = Path(__file__).resolve().parents[2]
ASSIGNMENT_TABLES = (
    ("AssignmentCfg.lua", "qa/h07/rogue-rewards-config-20261114/AssignmentCfg.lua.bytes"),
    ("AssignmentCfg2.lua", "qa/h07/current-assets-20261017-e/AssignmentCfg2.lua.bytes"),
)
NOOB_VERSION_TABLE = "qa/h07/current-assets-20261017-m/NoobVersionCfg.lua.bytes"
EXPECTED_DATA_SHA256 = "cf08c468199674802c1b92aaad956d51ebf9166c2e07f961dbe8ffb91645056f"


def _table(asset_name, relative_path):
    raw = (ROOT / relative_path).read_bytes()
    return plain(read_constant_return(asset_name, raw))


class NewbieTaskCatalogTests(unittest.TestCase):
    def test_all_native_task_rows_and_fields_match_literal_tables(self):
        target_rows = {}
        seen_source_ids = {}
        target_sources = {}
        for asset_name, relative_path in ASSIGNMENT_TABLES:
            rows = _table(asset_name, relative_path)
            for row in rows.values():
                if type(row) is not dict or type(row.get("id")) is not int:
                    continue
                task_id = row["id"]
                self.assertNotIn(task_id, seen_source_ids, (task_id, seen_source_ids.get(task_id), asset_name))
                seen_source_ids[task_id] = asset_name
                if row.get("type") not in catalog.TASK_TYPES:
                    continue
                self.assertEqual(asset_name, "AssignmentCfg.lua", task_id)
                self.assertNotIn(task_id, target_rows)
                target_rows[task_id] = row
                target_sources[task_id] = asset_name

        expected_fields = {
            "id", "type", "phase", "pre_id", "unlock_condition", "condition",
            "additional_parameter", "need", "reward", "source",
        }
        self.assertEqual(len(target_rows), 759)
        self.assertEqual(set(target_rows), {row["id"] for row in catalog.TASKS})
        self.assertEqual(catalog.TASK_SOURCE_ASSET, "AssignmentCfg.lua")
        self.assertEqual(set(target_sources.values()), {"AssignmentCfg.lua"})
        for task_id, expected in target_rows.items():
            row = catalog.get_task(task_id, strict=True)
            self.assertEqual(row, expected)
            self.assertTrue(expected_fields.issubset(row))
            self.assertEqual(row["pre_id"], catalog.get_task_pre_id(task_id, strict=True))

        # Empty values and native table/list shapes stay as captured.
        source_shapes = {type(row["source"]) for row in target_rows.values()}
        additional_shapes = {type(row["additional_parameter"]) for row in target_rows.values()}
        self.assertEqual(source_shapes, {str, list})
        self.assertEqual(additional_shapes, {str, dict, list})
        self.assertEqual(sum(row["source"] == "" for row in target_rows.values()), 10)
        self.assertEqual(sum(row["additional_parameter"] == {} for row in target_rows.values()), 173)

    def test_explicit_type_phase_and_pre_id_maps(self):
        grouped = {}
        for row in catalog.TASKS:
            grouped.setdefault(row["type"], []).append(row)
        self.assertEqual(set(grouped), set(catalog.TASK_TYPES))
        self.assertEqual(set(catalog.TYPE_TASK_IDS), set(catalog.TASK_TYPES))
        self.assertEqual(set(catalog.TYPE_PHASE_IDS), set(catalog.TASK_TYPES))
        for task_type, rows in grouped.items():
            expected_ids = tuple(sorted(row["id"] for row in rows))
            expected_phases = tuple(sorted({row["phase"] for row in rows}))
            self.assertEqual(catalog.TYPE_TASK_IDS[task_type], expected_ids)
            self.assertEqual(catalog.TYPE_PHASE_IDS[task_type], expected_phases)
            self.assertEqual(catalog.get_tasks_for_type(task_type), [
                catalog.get_task(task_id, strict=True) for task_id in expected_ids
            ])
            for phase_id in expected_phases:
                phase_rows = catalog.get_tasks_for_type(task_type, phase_id=phase_id, strict=True)
                self.assertTrue(all(row["phase"] == phase_id for row in phase_rows))
                self.assertEqual(len(phase_rows), sum(row["phase"] == phase_id for row in rows))

        self.assertEqual(set(catalog.TASK_PRE_ID_BY_ID), {row["id"] for row in catalog.TASKS})
        self.assertEqual(catalog.TASK_PRE_ID_BY_ID, {row["id"]: row["pre_id"] for row in catalog.TASKS})
        self.assertEqual({row["pre_id"] for row in catalog.TASKS}, {0})

    def test_complete_native_version_rows_and_routing_arrays(self):
        raw = _table("NoobVersionCfg.lua", NOOB_VERSION_TABLE)
        expected_ids = raw["all"]
        expected_rows = [raw[str(version_id)] for version_id in expected_ids]
        self.assertEqual(catalog.NOOB_VERSION_ALL, tuple(expected_ids))
        self.assertEqual(list(catalog.NOOB_VERSIONS), expected_rows)
        for row in expected_rows:
            version_id = row["id"]
            self.assertEqual(catalog.get_version(version_id, strict=True), row)
            expected_task_types = list(dict.fromkeys([
                row["noob_task_type"], *row.get("noob_advance_task_type", [])
            ]))
            self.assertEqual(catalog.VERSION_TASK_TYPES[version_id], tuple(expected_task_types))
            self.assertEqual(catalog.get_version_task_types(version_id, strict=True), expected_task_types)
            expected_routes = [
                {
                    "task_type": task_type,
                    "open_level": row["noob_advance_task_open"][index],
                    "configured_phase": row["noob_advance_task_phase"][index],
                    "title_id": row["noob_advance_task_title"][index],
                }
                for index, task_type in enumerate(row.get("noob_advance_task_type", []))
            ]
            self.assertEqual(catalog.get_version_advance_routes(version_id, strict=True), expected_routes)

        self.assertEqual(catalog.VERSION_TASK_TYPES, {
            1: (4, 602),
            2: (601, 602),
            3: (603, 604, 605, 606),
        })
        self.assertEqual(catalog.VERSION_ADVANCE_ROUTES[1], ({
            "task_type": 602, "open_level": 60, "configured_phase": 1, "title_id": 353106,
        },))
        self.assertEqual(catalog.VERSION_ADVANCE_ROUTES[3], (
            {"task_type": 604, "open_level": 41, "configured_phase": 2, "title_id": 353106},
            {"task_type": 605, "open_level": 60, "configured_phase": 3, "title_id": 353107},
            {"task_type": 606, "open_level": 80, "configured_phase": 4, "title_id": 353108},
        ))
        # Native NoobVersionCfg phase routing is preserved separately from the
        # sparse AssignmentCfg.phase values; it is not a row-phase filter.
        self.assertNotIn(3, catalog.TYPE_PHASE_IDS[605])
        self.assertNotIn(3, catalog.TYPE_PHASE_IDS[606])

    def test_v1_task_groups_and_advanced_phase_one(self):
        self.assertEqual(len(catalog.get_tasks_for_type(4, strict=True)), 91)
        self.assertEqual(catalog.TYPE_PHASE_IDS[4], tuple(range(1, 11)))
        advanced = catalog.get_tasks_for_type(602, phase_id=1, strict=True)
        self.assertEqual(len(advanced), 25)
        self.assertEqual({row["condition"] for row in advanced}, {454})
        self.assertEqual(
            [row["id"] for row in advanced],
            list(range(161101, 161114)) + list(range(161201, 161213)),
        )

    def test_source_raw_trace_and_manifest_pins(self):
        self.assertEqual(len(catalog.SOURCE_PINS), 8)
        self.assertEqual({pin["asset_name"] for pin in catalog.SOURCE_PINS}, {
            "AssignmentCfg.lua", "AssignmentCfg2.lua", "NoobVersionCfg.lua",
            "ActivityNewbieTools.lua", "ActivityNewbieData.lua", "ActivityNewbieAction.lua",
            "ActivityNoobData.lua", "ActivityNoobAction.lua",
        })
        for pin in catalog.SOURCE_PINS:
            with self.subTest(asset=pin["asset_name"]):
                raw_path = ROOT / pin["raw_path"]
                trace_path = ROOT / pin["trace_path"]
                manifest_path = ROOT / pin["manifest_path"]
                raw_bytes = raw_path.read_bytes()
                trace_bytes = trace_path.read_bytes()
                manifest_bytes = manifest_path.read_bytes()
                manifest = json.loads(manifest_bytes.decode("utf-8-sig"))
                self.assertEqual(hashlib.sha256(raw_bytes).hexdigest(), pin["raw_sha256"])
                self.assertEqual(hashlib.sha256(trace_bytes).hexdigest(), pin["trace_sha256"])
                self.assertEqual(hashlib.sha256(manifest_bytes).hexdigest(), pin["manifest_sha256"])
                self.assertEqual(manifest["source_sha256"], pin["manifest_source_sha256"])
                self.assertEqual(manifest["lua_executed"], False)
                self.assertEqual(manifest["client_started"], False)
                if "network_used" in manifest:
                    self.assertEqual(manifest["network_used"], False)
                entry = next(row for row in manifest["assets"] if row["name"] == pin["asset_name"])
                self.assertEqual(entry["sha256"], pin["raw_sha256"])
                self.assertEqual(entry["trace_sha256"], pin["trace_sha256"])
                self.assertEqual(entry["bytes"], len(raw_bytes))
                self.assertEqual(entry["prototypes"], pin["manifest_asset"]["prototypes"])

    def test_canonical_directory_hash(self):
        document = catalog.get_catalog_document()
        encoded = json.dumps(
            document, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        ).encode("utf-8")
        actual = hashlib.sha256(encoded).hexdigest()
        self.assertEqual(actual, EXPECTED_DATA_SHA256)
        self.assertEqual(catalog.DATA_SHA256, actual)
        self.assertEqual(catalog.DATA_SHA, actual)

    def test_catalog_module_has_only_stdlib_static_imports(self):
        module_path = ROOT / "v5_server/business/h09_newbie_task_data.py"
        tree = ast.parse(module_path.read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".", 1)[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".", 1)[0])
        self.assertEqual(imported, {"copy", "hashlib", "json"})

        original_phase_map = catalog.TYPE_PHASE_IDS[4]
        try:
            catalog.TYPE_PHASE_IDS[4] = ()
            self.assertEqual(catalog.get_tasks_for_type(4, phase_id=1, strict=True)[0]["type"], 4)
        finally:
            catalog.TYPE_PHASE_IDS[4] = original_phase_map

    def test_strict_getters_and_detached_results(self):
        row = catalog.get_task(40100, strict=True)
        original_reward = catalog.get_task(40100, strict=True)["reward"]
        row["reward"][0][0] = -1
        row["additional_parameter"].append("detached")
        self.assertEqual(catalog.get_task(40100, strict=True)["reward"], original_reward)

        version = catalog.get_version(1, strict=True)
        original_sign = catalog.get_version(1, strict=True)["noob_sign"]
        version["noob_sign"].append(-1)
        self.assertEqual(catalog.get_version(1, strict=True)["noob_sign"], original_sign)

        rows = catalog.get_tasks_for_type(602, phase_id=1, strict=True)
        rows[0]["reward"].clear()
        self.assertTrue(catalog.get_tasks_for_type(602, phase_id=1, strict=True)[0]["reward"])

        routes = catalog.get_version_advance_routes(3, strict=True)
        routes[0]["task_type"] = -1
        self.assertEqual(catalog.get_version_advance_routes(3, strict=True)[0]["task_type"], 604)

        document = catalog.get_catalog_document()
        document["tasks"][0]["id"] = -1
        self.assertNotEqual(catalog.get_catalog_document()["tasks"][0]["id"], -1)

    def test_invalid_and_unknown_getter_inputs(self):
        self.assertIsNone(catalog.get_task("40100"))
        self.assertIsNone(catalog.get_task(True))
        self.assertIsNone(catalog.get_version(False))
        self.assertEqual(catalog.get_tasks_for_type("4"), [])
        self.assertEqual(catalog.get_tasks_for_type(4, phase_id=True), [])
        self.assertEqual(catalog.get_version_task_types("3"), [])
        self.assertEqual(catalog.get_version_advance_routes(99), [])
        self.assertIsNone(catalog.get_task_pre_id(999999))

        for getter, args in (
            (catalog.get_task, ("40100",)),
            (catalog.get_task, (True,)),
            (catalog.get_version, (False,)),
            (catalog.get_tasks_for_type, ("4",)),
            (catalog.get_tasks_for_type, (999,)),
            (catalog.get_version_task_types, ("3",)),
            (catalog.get_version_advance_routes, (99,)),
            (catalog.get_task_pre_id, (999999,)),
        ):
            with self.subTest(getter=getter.__name__, args=args):
                with self.assertRaises((TypeError, KeyError)):
                    getter(*args, strict=True)

        with self.assertRaises(TypeError):
            catalog.get_task(40100, strict=1)
        with self.assertRaises(TypeError):
            catalog.get_tasks_for_type(4, phase_id=True, strict=True)
        with self.assertRaises(TypeError):
            catalog.get_version(1, strict=None)


if __name__ == "__main__":
    unittest.main()
