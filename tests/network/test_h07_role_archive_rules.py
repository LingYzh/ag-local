from __future__ import annotations

import hashlib
import json
import copy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business.h07_role_archive_rules import (
    CURRENT_BUNDLE_SHA256,
    HERO_STORY_MIN_TRUST,
    HERO_STORY_REWARDS,
    RULES_SHA256,
    SOURCE_SHA256,
    SUPER_MIN_TRUST,
    _rules_payload,
    hero_story_eligible,
    super_story_eligible,
    sync_archive_unlocks,
    wallpaper_eligible,
)
from v5_server.business.h07_archive_texts import ARCHIVE_HERO_IDS
from v5_server.business.h07_role_stories import STORY_RULES, SUPER_STORY_PICTURES


def _own(*, trust_level: int = 1, character_level: int = 80,
         unlock: int = 1, video_count: int = 4,
         story_rows: list | None = None, super_rows: list | None = None,
         unlocked_skin: list | None = None) -> dict:
    normal_ids = sorted(story_id for story_id, rule in STORY_RULES.items()
                         if rule[0] == 1095)
    return {
        "hero_info_list": [{
            "hero_base_info": {"id": 1095, "level": character_level},
            "unlock": unlock,
            "trust": {"level": trust_level},
            "unlocked_skin": unlocked_skin or [],
        }],
        "archives": [{
            "archive_id": 1095,
            "video_list": normal_ids[:video_count],
            "hero_story_list": story_rows if story_rows is not None else [],
            "super_heart_link_list": super_rows if super_rows is not None else [],
        }],
    }


class H07RoleArchiveRulesTests(unittest.TestCase):
    def test_static_thresholds_sources_and_numeric_digest(self):
        self.assertEqual(dict(SUPER_MIN_TRUST), {1: 2, 2: 5})
        self.assertEqual(HERO_STORY_MIN_TRUST, 5)
        self.assertEqual(dict(HERO_STORY_REWARDS), {
            1011: ((11011, 10),), 1019: ((11019, 10),),
            1022: ((11022, 10),), 1028: ((11028, 10),),
            1033: ((11033, 10),), 1039: ((11039, 10),),
            1041: ((11041, 10),), 1048: ((11048, 10),),
            1049: ((11049, 10),), 1050: ((11050, 10),),
            1066: ((11066, 10),), 1075: ((11075, 10),),
            1081: ((11081, 10),), 1084: ((11084, 10),),
            1093: ((11093, 10),), 1095: ((11095, 10),),
            1099: ((11099, 10),), 1111: ((11111, 10),),
            1119: ((11119, 10),), 1127: ((11127, 10),),
            1133: ((11133, 10),), 1139: ((11139, 10),),
            1148: ((11148, 10),), 1150: ((11150, 10),),
            1184: ((11184, 10),), 1199: ((11199, 10),),
            1284: ((11284, 10),),
        })
        self.assertEqual(CURRENT_BUNDLE_SHA256,
                         "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019")
        self.assertTrue(SOURCE_SHA256)
        self.assertTrue(all(len(value) == 64 and value == value.lower()
                            and all(char in "0123456789abcdef" for char in value)
                            for value in SOURCE_SHA256.values()))
        canonical = json.dumps(_rules_payload(), separators=(",", ":"),
                               ensure_ascii=True).encode("ascii")
        self.assertEqual(hashlib.sha256(canonical).hexdigest(), RULES_SHA256)
        self.assertIn(1095, ARCHIVE_HERO_IDS[1095])
        self.assertEqual(SUPER_STORY_PICTURES[210950105][:2], (1095, 1))
        self.assertEqual(SUPER_STORY_PICTURES[210950106][:2], (1095, 2))
        self.assertEqual(sum(row[0] == 1095 for row in STORY_RULES.values()), 4)

    def test_hero_story_gate_uses_trust_not_character_level(self):
        self.assertFalse(hero_story_eligible(
            _own(character_level=80, trust_level=4), 1095
        ))
        self.assertTrue(hero_story_eligible(
            _own(character_level=1, trust_level=5), 1095
        ))
        self.assertFalse(hero_story_eligible(
            _own(character_level=99, trust_level=0), 1095
        ))
        self.assertFalse(hero_story_eligible(
            _own(character_level=99, trust_level=99, unlock=0), 1095
        ))
        self.assertFalse(hero_story_eligible(
            _own(character_level=99, trust_level=99), 1195
        ))
        self.assertFalse(hero_story_eligible(
            _own(character_level=99, trust_level=True), 1095
        ))

    def test_super_story_gate_requires_trust_normal_plots_and_prior_super(self):
        self.assertFalse(super_story_eligible(
            _own(character_level=80, trust_level=1), 210950105
        ))
        self.assertTrue(super_story_eligible(
            _own(character_level=80, trust_level=2), 210950105
        ))
        self.assertFalse(super_story_eligible(
            _own(character_level=80, trust_level=5, video_count=3), 210950105
        ))
        unrelated_video_ids = [300000001, 300000002, 300000003, 300000004]
        self.assertFalse(super_story_eligible(
            _own(character_level=80, trust_level=5, video_count=0) | {
                "archives": [{"archive_id": 1095, "video_list": unrelated_video_ids,
                              "hero_story_list": [], "super_heart_link_list": []}]
            }, 210950105
        ))
        self.assertFalse(super_story_eligible(
            _own(character_level=80, trust_level=5), 210950106
        ))

        own = _own(character_level=80, trust_level=5,
                    super_rows=[{"index": 1, "is_viewed": True}])
        self.assertTrue(super_story_eligible(own, 210950106))
        own["archives"][0]["super_heart_link_list"][0]["is_viewed"] = False
        self.assertFalse(super_story_eligible(own, 210950106))
        self.assertFalse(super_story_eligible(
            _own(character_level=80, trust_level=5), 210950999
        ))

    def test_sync_adds_only_trust_qualified_rows_and_preserves_flags(self):
        own = _own(trust_level=2, character_level=80,
                   story_rows=[{"hero_id": 7001, "is_viewed": True, "opaque": 7}])
        sync_archive_unlocks(own)
        archive = own["archives"][0]
        self.assertEqual(archive["hero_story_list"],
                         [{"hero_id": 7001, "is_viewed": True, "opaque": 7}])
        self.assertEqual(archive["super_heart_link_list"],
                         [{"index": 1, "is_viewed": False}])

        own["hero_info_list"][0]["trust"]["level"] = 5
        archive["super_heart_link_list"][0] = {
            "index": 1, "is_viewed": True, "opaque": "keep"
        }
        sync_archive_unlocks(own)
        self.assertIn({"hero_id": 1095, "is_viewed": False}, archive["hero_story_list"])
        self.assertEqual(archive["super_heart_link_list"][0],
                         {"index": 1, "is_viewed": True, "opaque": "keep"})
        self.assertEqual(archive["super_heart_link_list"][1],
                         {"index": 2, "is_viewed": False})
        snapshot = copy.deepcopy(own)
        sync_archive_unlocks(own)
        self.assertEqual(own, snapshot)

        locked = _own(character_level=80, trust_level=99, unlock=0)
        sync_archive_unlocks(locked)
        self.assertEqual(locked["archives"][0]["hero_story_list"], [])
        self.assertEqual(locked["archives"][0]["super_heart_link_list"], [])

    def test_wallpaper_types_one_and_two_use_owned_state(self):
        self.assertTrue(wallpaper_eligible(_own(character_level=1), 1095, 1, 1095))
        self.assertFalse(wallpaper_eligible(
            _own(character_level=1, unlock=0), 1095, 1, 1095
        ))
        self.assertFalse(wallpaper_eligible(_own(character_level=1), 1011, 1, 1095))
        self.assertTrue(wallpaper_eligible(
            _own(unlocked_skin=[{"skin_id": 91095}]), 1095, 2, 91095
        ))
        self.assertFalse(wallpaper_eligible(_own(), 1095, 2, 91095))
        self.assertFalse(wallpaper_eligible(_own(), 1095, 3, 2109561))


if __name__ == "__main__":
    unittest.main()
