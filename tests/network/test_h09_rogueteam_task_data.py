"""Integrity checks for the frozen RogueTeam task catalog."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import unittest

from v5_server.business import h09_rogueteam_outside
from v5_server.business import h09_rogueteam_task_data as catalog


ROOT = Path(__file__).resolve().parents[2]
EVIDENCE_JSON = ROOT / "qa/resume-20261113/rogue-rewards-evidence.json"
HISTORICAL_CAPTURE_ONLY_SOURCES = frozenset({
    "v5_server/business/h08_activity_point_rewards.py",
    "v5_server/business/h08_item_grant_rules.py",
    "v5_server/business/h08_item_grants.py",
})
HISTORICAL_ACTIVITY_REWARDS_COPY = (
    ROOT / "qa/h08-collected-integration-20261031/before/sources"
    / "v5_server/business/h08_activity_point_rewards.py"
)
TWO_CAMP_PROGRAMS = {
    1431201: [1, 2],
    1431301: [1, 3],
    1431401: [1, 4],
    1431501: [1, 5],
    1431601: [1, 6],
    1432301: [2, 3],
    1432401: [2, 4],
    1432501: [2, 5],
    1432601: [2, 6],
    1433401: [3, 4],
    1433501: [3, 5],
    1433601: [3, 6],
    1434501: [4, 5],
    1434601: [4, 6],
    1435601: [5, 6],
}
EXPECTED_ACHIEVEMENT_IDS = set(range(63001, 63005)) | set(range(63006, 63025))
EXPECTED_TACTIC_IDS = {1500101, 1500201, 1500301, 1500401, 1500501, 1500601}
EXPECTED_EXCLUDED_FOREIGN_TASK_IDS = {150294, 150295, 30604004, 40412003}


class RogueTeamTaskCatalogTests(unittest.TestCase):
    def test_bounded_catalog_counts_and_id_sets(self):
        evidence = json.loads(EVIDENCE_JSON.read_text(encoding="utf-8"))
        expected_task_ids = {
            row["native_row"]["id"]
            for row in evidence["assignment"]["rows"]
            if row["native_row"].get("type") in (1006, 1007)
            and type(row["native_row"].get("additional_parameter")) is list
            and row["native_row"]["additional_parameter"]
            and row["native_row"]["additional_parameter"][0] == 100001
        }

        self.assertEqual(len(catalog.TASK_IDS), 77)
        self.assertEqual(set(catalog.TASK_IDS), expected_task_ids)
        self.assertEqual(len(catalog.ACHIEVEMENT_IDS), 23)
        self.assertEqual(set(catalog.ACHIEVEMENT_IDS), EXPECTED_ACHIEVEMENT_IDS)
        self.assertNotIn(63005, catalog.ACHIEVEMENT_IDS)
        self.assertEqual(len(catalog.PROGRAM_IDS), 105)
        self.assertEqual(set(catalog.PROGRAM_IDS), h09_rogueteam_outside.COLLECTION_IDS[1])
        self.assertEqual(len(catalog.TACTIC_IDS), 6)
        self.assertEqual(set(catalog.TACTIC_IDS), EXPECTED_TACTIC_IDS)
        self.assertEqual(catalog.EXCLUDED_FOREIGN_TASK_IDS, EXPECTED_EXCLUDED_FOREIGN_TASK_IDS)

        activity_counts = Counter(catalog.get_task(ident)["activity_id"] for ident in catalog.TASK_IDS)
        self.assertEqual(
            dict(sorted(activity_counts.items())),
            {1102: 20, 1104: 10, 1105: 13, 1107: 5, 1108: 5, 1109: 5,
             1110: 5, 1111: 5, 1112: 5, 1113: 4},
        )

    def test_full_data_digest_and_import_summary(self):
        payload = json.loads(catalog._DATA_JSON)
        canonical_json = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        data_bytes = canonical_json.encode("utf-8")
        self.assertEqual(hashlib.sha256(data_bytes).hexdigest(), catalog.DATA_SHA256)
        self.assertEqual(
            {key: len(payload[key]) for key in ("tasks", "achievements", "programs", "tactics")},
            {"tasks": 77, "achievements": 23, "programs": 105, "tactics": 6},
        )
        self.assertEqual(payload["excluded_foreign_task_ids"], [150294, 150295, 30604004, 40412003])
        self.assertEqual(len(catalog.SOURCE_SHA256), 49)

    def test_every_pinned_source_hash_matches(self):
        evidence = json.loads(EVIDENCE_JSON.read_text(encoding="utf-8"))
        self.assertEqual(len(evidence["source_hashes"]), 43)
        self.assertTrue(set(evidence["source_hashes"]).issubset(catalog.SOURCE_SHA256))
        self.assertEqual(catalog.HISTORICAL_RUNTIME_SOURCES, {
            'v5_server/business/h07_task_rewards.py', 'v5_server/business/h08_achievement.py'})
        historical_sources = catalog.HISTORICAL_RUNTIME_SOURCES | HISTORICAL_CAPTURE_ONLY_SOURCES
        for relative_path, expected in catalog.SOURCE_SHA256.items():
            with self.subTest(path=relative_path):
                if relative_path in historical_sources:
                    self.assertEqual(expected, evidence['source_hashes'][relative_path])
                    if relative_path == "v5_server/business/h08_activity_point_rewards.py":
                        self.assertEqual(
                            hashlib.sha256(HISTORICAL_ACTIVITY_REWARDS_COPY.read_bytes()).hexdigest(),
                            expected,
                        )
                    continue
                actual = hashlib.sha256((ROOT / relative_path).read_bytes()).hexdigest()
                self.assertEqual(actual, expected)

    def test_native_task_rows_keep_empty_table_shape(self):
        self.assertEqual(len(catalog.TASK_IDS), 77)
        for ident in catalog.TASK_IDS:
            row = catalog.get_task(ident)
            self.assertEqual(row["id"], ident)
            self.assertEqual(row["source"], {})
            self.assertIn(row["type"], (1006, 1007))
            self.assertEqual(row["additional_parameter"][0], 100001)

    def test_program_native_camps_include_two_camp_variants(self):
        self.assertEqual(catalog.get_program(1410401)["camp"], [4])
        two_camp_rows = {}
        subtype_counts = Counter()
        for ident in catalog.PROGRAM_IDS:
            row = catalog.get_program(ident)
            self.assertEqual(row["id"], ident)
            self.assertEqual(row["type"], 4)
            self.assertIsInstance(row["camp"], list)
            subtype_counts[row["sub_type"]] += 1
            if row["sub_type"] == 3:
                two_camp_rows[ident] = row["camp"]
        self.assertEqual(subtype_counts, {1: 72, 2: 18, 3: 15})
        self.assertEqual(two_camp_rows, TWO_CAMP_PROGRAMS)

    def test_tactic_rows_preserve_native_type_template_camps_and_effects(self):
        for camp in range(1, 7):
            ident = 1500000 + camp * 100 + 1
            row = catalog.get_tactic(ident)
            self.assertEqual(row["id"], ident)
            self.assertEqual(row["type"], 5)
            self.assertEqual(row["item_temp"], 1)
            self.assertEqual(row["camp"], [camp])
            self.assertEqual(row["effect_id_list"], [ident * 10 + 1])

    def test_lookups_return_independent_deep_copies(self):
        task = catalog.get_task(30602001)
        task["reward"][0][0] = -1
        self.assertNotEqual(catalog.get_task(30602001)["reward"][0][0], -1)

        achievement = catalog.get_achievement(63001)
        achievement["parameter"][0] = -1
        self.assertNotEqual(catalog.get_achievement(63001)["parameter"][0], -1)

        program = catalog.get_program(1410401)
        program["camp"][0] = -1
        self.assertEqual(catalog.get_program(1410401)["camp"], [4])

        tactic = catalog.get_tactic(1500101)
        tactic["effect_id_list"][0] = -1
        self.assertEqual(catalog.get_tactic(1500101)["effect_id_list"], [15001011])

    def test_lookups_reject_bool_unknown_and_foreign_task_ids(self):
        lookups = (
            (catalog.get_task, 30602001),
            (catalog.get_achievement, 63001),
            (catalog.get_program, 1410401),
            (catalog.get_tactic, 1500101),
        )
        for getter, known_id in lookups:
            for invalid in (True, str(known_id), float(known_id), None):
                with self.subTest(getter=getter.__name__, invalid=invalid):
                    with self.assertRaises(TypeError):
                        getter(invalid)
            with self.subTest(getter=getter.__name__, unknown=True):
                with self.assertRaises(KeyError):
                    getter(987654321)

        for ident in sorted(EXPECTED_EXCLUDED_FOREIGN_TASK_IDS):
            with self.subTest(excluded_foreign_id=ident):
                with self.assertRaises(KeyError):
                    catalog.get_task(ident)


if __name__ == "__main__":
    unittest.main()
