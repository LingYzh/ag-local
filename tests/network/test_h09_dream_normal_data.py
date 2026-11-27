"""Provenance, shape, and defensive-copy checks for ordinary Dream data."""
import hashlib
import json
from pathlib import Path
from unittest import TestCase

from v5_server.business import h09_dream_normal_data as catalog


ROOT = Path(__file__).resolve().parents[2]
_EXPECTED_SOURCE_PINS = {
    "boss_challenge_data_complete": {
        "path": "qa/upstream-20261109/v5_server/boss_challenge_data_complete.json",
        "sha256": "046a0e1de628c2f09dcf8658b2ad19512f543a763ccbd4296422b26f32fd33ec",
    },
    "trial_system_data": {
        "path": "qa/upstream-20261109/v5_server/trial_system_data.json",
        "sha256": "28f72cbf97196bc9300addcc0943472dba4421dca5ef5dba1bb0749d35a7535e",
    },
}
_EXPECTED_DATA_SHA256 = "b68b9125e454425f4731837421177360a6b4b0c1748e8d4563efc5ba684926db"
_AREA_FIELDS = (
    "range_id", "name", "level_amount", "boss_nums", "level_range",
    "boss_groups", "rewards", "monster_value",
)
_GROUP_FIELDS = ("group_id", "boss_id", "boss_name", "stages")


class DreamNormalDataTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        boss_path = ROOT / _EXPECTED_SOURCE_PINS["boss_challenge_data_complete"]["path"]
        trial_path = ROOT / _EXPECTED_SOURCE_PINS["trial_system_data"]["path"]
        cls.boss_bytes = boss_path.read_bytes()
        cls.trial_bytes = trial_path.read_bytes()
        cls.boss = json.loads(cls.boss_bytes.decode("utf-8"))
        cls.trial = json.loads(cls.trial_bytes.decode("utf-8"))

        cls.expected_areas = {
            int(area_id): {
                field: cls.boss["normal_areas"][area_id][field]
                for field in _AREA_FIELDS
            }
            for area_id in ("3", "4")
        }
        group_ids = [
            group_id
            for area in cls.expected_areas.values()
            for group_id in area["boss_groups"]
        ]
        cls.expected_groups = {
            group_id: {
                field: cls.boss["stage_groups"][str(group_id)][field]
                for field in _GROUP_FIELDS
            }
            for group_id in group_ids
        }
        stage_ids = sorted(
            stage_id
            for group in cls.expected_groups.values()
            for stage_id in group["stages"]
        )
        cls.expected_stars = {
            stage_id: cls.trial["stage_three_stars"][str(stage_id)]
            for stage_id in stage_ids
        }

    def test_source_pins_and_canonical_data_hash(self):
        self.assertEqual(catalog.SOURCE_PINS, _EXPECTED_SOURCE_PINS)
        for pin in _EXPECTED_SOURCE_PINS.values():
            source_bytes = (ROOT / pin["path"]).read_bytes()
            self.assertEqual(hashlib.sha256(source_bytes).hexdigest(), pin["sha256"])

        document = {
            "areas": self.expected_areas,
            "groups": self.expected_groups,
            "stars": self.expected_stars,
        }
        canonical = json.dumps(
            document, sort_keys=True, separators=(",", ":"), ensure_ascii=True
        ).encode("ascii")
        digest = hashlib.sha256(canonical).hexdigest()
        self.assertEqual(digest, _EXPECTED_DATA_SHA256)
        self.assertEqual(catalog.DATA_SHA256, _EXPECTED_DATA_SHA256)
        self.assertEqual(catalog.AREAS, self.expected_areas)
        self.assertEqual(catalog.GROUPS, self.expected_groups)
        self.assertEqual(catalog.STARS, self.expected_stars)

    def test_area_group_stage_and_reward_namespace(self):
        self.assertEqual(catalog.AREA_IDS, (3, 4))
        self.assertEqual(set(catalog.AREAS), {3, 4})
        self.assertEqual(len(catalog.GROUPS), 12)
        self.assertEqual(len(catalog.STAGE_IDS), 60)
        self.assertEqual(len(catalog.STARS), 60)

        declared_group_ids = []
        all_stages = []
        for area_id in catalog.AREA_IDS:
            area = catalog.AREAS[area_id]
            self.assertEqual(area["range_id"], area_id)
            self.assertEqual(len(area["rewards"]), 12)
            declared_group_ids.extend(area["boss_groups"])
            for group_id in area["boss_groups"]:
                group = catalog.GROUPS[group_id]
                self.assertEqual(group["group_id"], group_id)
                self.assertEqual(set(group), set(_GROUP_FIELDS))
                self.assertEqual(len(group["stages"]), 5)
                all_stages.extend(group["stages"])

        self.assertEqual(len(declared_group_ids), 12)
        self.assertEqual(len(set(declared_group_ids)), 12)
        self.assertEqual(set(declared_group_ids), set(catalog.GROUPS))
        self.assertEqual(len(all_stages), 60)
        self.assertEqual(len(set(all_stages)), 60)
        self.assertEqual(set(all_stages), catalog.STAGE_IDS)
        self.assertEqual(set(catalog.STARS), catalog.STAGE_IDS)
        self.assertTrue(all(value == [[8], [1, 1], [4, 180]] for value in catalog.STARS.values()))

    def test_getters_reject_non_positive_non_integer_and_bool_ids(self):
        invalid_ids = (0, -1, True, False, 3.0, "3", None)
        lookups = (
            (catalog.get_area, invalid_ids + (5,)),
            (catalog.get_group, invalid_ids + (5007,)),
            (catalog.get_stars, invalid_ids + (3010701,)),
        )
        for lookup, values in lookups:
            for value in values:
                with self.subTest(lookup=lookup.__name__, value=value):
                    with self.assertRaises(ValueError):
                        lookup(value)

    def test_getters_return_deep_copies(self):
        area = catalog.get_area(3)
        area["boss_groups"].append(9999)
        area["rewards"][0]["drops"][0][1] = -1

        group = catalog.get_group(5001)
        group["stages"][0] = -1

        stars = catalog.get_stars(3010101)
        stars[0][0] = -1

        self.assertEqual(catalog.AREAS[3], self.expected_areas[3])
        self.assertEqual(catalog.GROUPS[5001], self.expected_groups[5001])
        self.assertEqual(catalog.STARS[3010101], self.expected_stars[3010101])
        self.assertEqual(catalog.get_area(3), self.expected_areas[3])
        self.assertEqual(catalog.get_group(5001), self.expected_groups[5001])
        self.assertEqual(catalog.get_stars(3010101), self.expected_stars[3010101])
