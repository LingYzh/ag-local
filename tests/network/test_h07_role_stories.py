from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business.h07_role_stories import (
    ILLUSTRATION,
    PICTURE_RULES,
    RULES_SHA256,
    SOURCE_SHA256,
    STORY_RULES,
    SUPER_PICTURE_RULES,
    SUPER_STORY_PICTURES,
    supported_picture_ids,
    supported_story_ids,
    supported_super_picture_ids,
    supported_super_story_ids,
)

QA_PATH = ROOT / "qa" / "h07" / "role-story-rules-20261018-a.json"
BUNDLE_SHA256 = "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019"


def _canonical_rules_payload():
    return [
        [[story_id, archive_id, minimum_exp, list(picture_ids)]
         for story_id, (archive_id, minimum_exp, picture_ids) in sorted(STORY_RULES.items())],
        [[picture_id, story_id, [list(reward) for reward in rewards]]
         for picture_id, (story_id, rewards) in sorted(PICTURE_RULES.items())],
        [[story_id, archive_id, slot_index, list(picture_ids)]
         for story_id, (archive_id, slot_index, picture_ids)
         in sorted(SUPER_STORY_PICTURES.items())],
        [[picture_id, story_id, [list(reward) for reward in rewards]]
         for picture_id, (story_id, rewards) in sorted(SUPER_PICTURE_RULES.items())],
    ]


class H07RoleStoryRulesTests(unittest.TestCase):
    def test_static_scope_counts_helpers_and_digest(self):
        self.assertEqual(len(STORY_RULES), 156)
        self.assertEqual(len({rule[0] for rule in STORY_RULES.values()}), 39)
        self.assertEqual(len(PICTURE_RULES), 59)
        self.assertEqual(sum(bool(rule[2]) for rule in STORY_RULES.values()), 42)
        self.assertEqual(len(SUPER_STORY_PICTURES), 36)
        self.assertEqual(len(SUPER_PICTURE_RULES), 33)
        self.assertTrue(set(SUPER_STORY_PICTURES).isdisjoint(STORY_RULES))
        self.assertEqual(set(supported_story_ids()), set(STORY_RULES))
        self.assertEqual(set(supported_picture_ids()), set(PICTURE_RULES))
        self.assertEqual(set(supported_super_story_ids()), set(SUPER_STORY_PICTURES))
        self.assertEqual(set(supported_super_picture_ids()), set(SUPER_PICTURE_RULES))
        self.assertEqual(ILLUSTRATION, 6)
        canonical = json.dumps(_canonical_rules_payload(), separators=(",", ":"),
                               ensure_ascii=True).encode("ascii")
        self.assertEqual(hashlib.sha256(canonical).hexdigest(), RULES_SHA256)
        self.assertTrue(all(len(value) == 64 and value == value.lower()
                            and all(character in "0123456789abcdef" for character in value)
                            for value in SOURCE_SHA256.values()))

    def test_picture_rules_are_single_story_and_reciprocal(self):
        for picture_id, (story_id, rewards) in PICTURE_RULES.items():
            self.assertIn(story_id, STORY_RULES)
            self.assertIn(picture_id, STORY_RULES[story_id][2])
            self.assertEqual(rewards, ((1, 20),))
        for story_id, (_archive_id, minimum_exp, picture_ids) in STORY_RULES.items():
            self.assertIn(minimum_exp, (100, 300, 600, 1000))
            self.assertEqual(tuple(sorted(set(picture_ids))), picture_ids)
            for picture_id in picture_ids:
                self.assertEqual(PICTURE_RULES[picture_id][0], story_id)
        for story_id, (_archive_id, slot_index, picture_ids) in SUPER_STORY_PICTURES.items():
            self.assertIn(slot_index, (1, 2))
            self.assertEqual(tuple(sorted(set(picture_ids))), picture_ids)
            for picture_id in picture_ids:
                self.assertEqual(SUPER_PICTURE_RULES[picture_id][0], story_id)
        for picture_id, (story_id, rewards) in SUPER_PICTURE_RULES.items():
            self.assertIn(story_id, SUPER_STORY_PICTURES)
            self.assertIn(picture_id, SUPER_STORY_PICTURES[story_id][2])
            self.assertEqual(rewards, ((1, 20),))

    def test_numeric_qa_artifact_matches_module(self):
        value = json.loads(QA_PATH.read_bytes())
        self.assertEqual(value["bundle_sha256"], BUNDLE_SHA256)
        self.assertEqual(value["source_sha256"], SOURCE_SHA256)
        self.assertEqual(value["rules_sha256"], RULES_SHA256)
        self.assertEqual(value["illustration_type"], ILLUSTRATION)
        self.assertEqual(value["counts"], [63, 39, 24, 156, 59, 42, 36, 33])
        self.assertEqual(value["affection_conditions"],
                         [[3002, 2, 100], [3003, 3, 300],
                          [3004, 4, 600], [3005, 5, 1000]])
        self.assertEqual(value["story_rules"], _canonical_rules_payload()[0])
        self.assertEqual(value["picture_rules"], _canonical_rules_payload()[1])
        self.assertEqual(value["super_story_pictures"], _canonical_rules_payload()[2])
        self.assertEqual(value["super_picture_rules"], _canonical_rules_payload()[3])

    def test_pinned_source_asset_hashes_when_available(self):
        qa = ROOT / "qa" / "h07"
        assets_by_name = {}
        for path in qa.rglob("*.lua.bytes"):
            assets_by_name.setdefault(path.name, []).append(path)
        missing = [name for name in SOURCE_SHA256 if name + ".bytes" not in assets_by_name]
        if missing:
            self.skipTest("pinned client source assets are not present")
        for name, expected in SOURCE_SHA256.items():
            observed = set()
            for path in assets_by_name[name + ".bytes"]:
                manifest_path = path.parent / "manifest.json"
                if not manifest_path.is_file():
                    continue
                manifest = json.loads(manifest_path.read_bytes())
                if manifest.get("source_sha256") != BUNDLE_SHA256:
                    continue
                actual = hashlib.sha256(path.read_bytes()).hexdigest()
                if any(row.get("name") == name and row.get("sha256") == actual
                       for row in manifest.get("assets", [])):
                    observed.add(actual)
            self.assertEqual(observed, {expected}, name)

    def test_pinned_static_tables_when_available(self):
        qa = ROOT / "qa" / "h07"
        config_paths = {
            "HeroRecordCfg": qa / "current-archive-unlock-cfg-20261017-a" / "HeroRecordCfg.lua.bytes",
            "GameSetting": qa / "current-archive-unlock-cfg-20261017-a" / "GameSetting.lua.bytes",
            "ConditionCfg": qa / "current-archive-unlock-cfg-20261017-a" / "ConditionCfg.lua.bytes",
            "GameLevelSetting": qa / "current-progression-cfg-20261018-a" / "GameLevelSetting.lua.bytes",
            "CollectPictureCfg": qa / "current-progression-cfg-20261018-a" / "CollectPictureCfg.lua.bytes",
            "StoryCfg": qa / "current-archive-unlock-cfg-20261017-a" / "StoryCfg.lua.bytes",
        }
        if not all(path.is_file() for path in config_paths.values()):
            self.skipTest("pinned client config assets are not present")
        try:
            from tools.research.current_config_tables import read_constant_return, plain
        except ImportError as exc:
            self.skipTest("static config reader dependencies are not present: " + str(exc))
        tables = {
            name: plain(read_constant_return(name + ".lua", path.read_bytes()))
            for name, path in config_paths.items()
        }
        def rows(table):
            return [row for row in table.values()
                    if type(row) is dict and type(row.get("id")) is int]
        record_rows = rows(tables["HeroRecordCfg"])
        story_owner = {}
        super_story_ids = []
        for row in record_rows:
            for story_id in row.get("plot_id") or []:
                story_owner.setdefault(story_id, []).append(row["id"])
            super_story_ids.extend(row.get("super_plot_id") or [])
        self.assertEqual(len(record_rows), 63)
        self.assertEqual(sum(bool(row.get("plot_id")) for row in record_rows), 39)
        self.assertEqual(sum(not row.get("plot_id") for row in record_rows), 24)
        self.assertEqual(len(story_owner), 156)
        self.assertTrue(all(len(owners) == 1 for owners in story_owner.values()))
        self.assertEqual(len(super_story_ids), 36)
        self.assertEqual(len(set(super_story_ids)), 36)
        self.assertTrue(set(super_story_ids).isdisjoint(STORY_RULES))
        story_cfg_ids = {row["id"] for row in rows(tables["StoryCfg"])}
        self.assertTrue(set(story_owner).issubset(story_cfg_ids))
        conditions = tables["ConditionCfg"]
        levels = tables["GameLevelSetting"]
        condition_ids = tables["GameSetting"]["hero_plot_unlock_condition"]["value"]
        gate_exp = {}
        observed_gates = []
        for condition_id in condition_ids:
            condition = conditions[str(condition_id)]
            self.assertEqual(condition["type"], 1012)
            level = condition["params"][0]
            exp = sum(levels[str(index)]["hero_love_exp"] for index in range(1, level))
            gate_exp[level] = exp
            observed_gates.append([condition_id, level, exp])
        self.assertEqual(observed_gates, [[3002, 2, 100], [3003, 3, 300],
                                          [3004, 4, 600], [3005, 5, 1000]])
        expected_story = {}
        for row in record_rows:
            for level, story_id in enumerate(row.get("plot_id") or [], start=2):
                expected_story[story_id] = [row["id"], gate_exp[level], []]
        expected_picture = {}
        for row in rows(tables["CollectPictureCfg"]):
            refs = [story_id for story_id in row.get("additional_parameter") or []
                    if story_id in expected_story]
            if not refs:
                continue
            self.assertEqual(len(refs), 1)
            self.assertEqual(row["type"], 2)
            self.assertEqual(row["unlock_condition"], 800)
            self.assertEqual(row["reward"], [[1, 20]])
            expected_picture[row["id"]] = [refs[0], [list(reward) for reward in row["reward"]]]
            expected_story[refs[0]][2].append(row["id"])
        for row in expected_story.values():
            row[2].sort()
        expected_story = {key: [row[0], row[1], row[2]]
                          for key, row in sorted(expected_story.items())}
        expected_picture = {key: row for key, row in sorted(expected_picture.items())}
        actual_story = {key: [row[0], row[1], list(row[2])]
                        for key, row in sorted(STORY_RULES.items())}
        actual_picture = {key: [row[0], [list(reward) for reward in row[1]]]
                          for key, row in sorted(PICTURE_RULES.items())}
        self.assertEqual(expected_story, actual_story)
        self.assertEqual(expected_picture, actual_picture)
        self.assertEqual(len(expected_picture), 59)
        expected_super = {}
        for row in record_rows:
            for slot_index, story_id in enumerate(row.get("super_plot_id") or [], start=1):
                expected_super[story_id] = [row["id"], slot_index, []]
        super_ids = set(expected_super)
        expected_super_picture = {}
        for row in rows(tables["CollectPictureCfg"]):
            refs = [story_id for story_id in row.get("additional_parameter") or []
                    if story_id in super_ids]
            if not refs:
                continue
            self.assertEqual(len(refs), 1)
            self.assertFalse(any(story_id in story_owner
                                for story_id in row.get("additional_parameter") or []))
            self.assertEqual(row["type"], 2)
            self.assertEqual(row["unlock_condition"], 800)
            self.assertEqual(row["reward"], [[1, 20]])
            expected_super[refs[0]][2].append(row["id"])
            expected_super_picture[row["id"]] = [refs[0], [list(reward) for reward in row["reward"]]]
        for row in expected_super.values():
            row[2].sort()
        expected_super = {key: row for key, row in sorted(expected_super.items())}
        expected_super_picture = {key: row for key, row in sorted(expected_super_picture.items())}
        actual_super = {key: [row[0], row[1], list(row[2])]
                        for key, row in sorted(SUPER_STORY_PICTURES.items())}
        actual_super_picture = {key: [row[0], [list(reward) for reward in row[1]]]
                                for key, row in sorted(SUPER_PICTURE_RULES.items())}
        self.assertEqual(expected_super, actual_super)
        self.assertEqual(expected_super_picture, actual_super_picture)
        self.assertEqual(len(expected_super_picture), 33)
