from __future__ import annotations

import hashlib
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research.current_config_tables import plain, read_constant_return
from v5_server.business.h07_task_rewards import (
    PASSPORT_WEEKLY_TASK_IDS,
    PASSPORT_SEASON_TASK_IDS,
    PERMANENT_TASK_TYPES,
    SOURCE_SHA256,
    TASK_RULES,
    WEEKLY_TASK_TYPES,
)


_ASSIGNMENT_CFG = (
    ROOT / "qa" / "h07" / "current-passport-contract-20261021-a"
    / "AssignmentCfg.lua.bytes"
)
_ASSIGNMENT_CFG_SHA256 = "732fa4fca90d5422097eac5f947f103dc4c892741d61d869c9dbc6307c097612"
_EXPECTED = {
    81001: (405, 2, [301], 1000),
    81002: (424, 1, [0], 1000),
    81003: (453, 2, {}, 1000),
    81004: (402, 20, [0], 1500),
    81005: (350, 500, [4], 900),
    81006: (350, 50000, [2], 800),
    81007: (350, 1000, [4], 1200),
    81008: (350, 1500, [4], 1800),
    81009: (1012, 15000, [15000], 800),
}
_SEASON_CHALLENGES = {
    91001: (350, 500000, [2], 5000),
    91002: (204, 20, {}, 5000),
}


class PassportWeeklyTaskConfigTests(unittest.TestCase):
    def test_weekly_task_rules_match_independent_expected_whitelist(self):
        self.assertEqual(PASSPORT_WEEKLY_TASK_IDS, frozenset(_EXPECTED))
        self.assertEqual(WEEKLY_TASK_TYPES, frozenset({5, 8, 902}))
        self.assertEqual(PERMANENT_TASK_TYPES, frozenset({3, 4, 10, 207, 603, 604, 605, 606, 801}))
        for task_id, (_condition, need, _additional, xp) in _EXPECTED.items():
            with self.subTest(task_id=task_id):
                self.assertEqual(TASK_RULES[task_id], (8, need, ((14, xp),), 0))

    def test_weekly_rules_match_pinned_inert_config_when_present(self):
        if not _ASSIGNMENT_CFG.is_file():
            self.skipTest("optional pinned QA source is absent")
        raw = _ASSIGNMENT_CFG.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        self.assertEqual(digest, _ASSIGNMENT_CFG_SHA256)
        self.assertEqual(SOURCE_SHA256["AssignmentCfg.lua"], digest)

        assignments = plain(read_constant_return("AssignmentCfg.lua", raw))
        activity_zero_type8 = {
            int(key) for key, row in assignments.items()
            if key.isdigit() and row.get("type") == 8 and row.get("activity_id") == 0
        }
        self.assertEqual(activity_zero_type8, set(_EXPECTED))
        for task_id, (condition, need, additional, xp) in _EXPECTED.items():
            with self.subTest(task_id=task_id):
                row = assignments[str(task_id)]
                self.assertEqual(
                    (row["id"], row["type"], row["condition"], row["need"],
                     row["activity_id"], row["additional_parameter"], row["reward"]),
                    (task_id, 8, condition, need, 0, additional, [[14, xp]]),
                )
                self.assertEqual(TASK_RULES[task_id], (8, need, ((14, xp),), 0))

        activity_tasks = (40202005, 40202006)
        for task_id in activity_tasks:
            self.assertEqual(assignments[str(task_id)]["activity_id"], 340042)
            self.assertNotIn(task_id, TASK_RULES)

        type9_ids = {
            int(key) for key, row in assignments.items()
            if key.isdigit() and row.get("type") == 9 and row.get("activity_id") == 0
        }
        self.assertTrue(type9_ids)
        self.assertEqual(PASSPORT_SEASON_TASK_IDS, frozenset(_SEASON_CHALLENGES))
        self.assertEqual(type9_ids & TASK_RULES.keys(), set(_SEASON_CHALLENGES))
        for task_id, (condition, need, additional, xp) in _SEASON_CHALLENGES.items():
            with self.subTest(task_id=task_id):
                row = assignments[str(task_id)]
                self.assertEqual(
                    (row["id"], row["type"], row["condition"], row["need"],
                     row["activity_id"], row["additional_parameter"], row["reward"]),
                    (task_id, 9, condition, need, 0, additional, [[14, xp]]),
                )
                self.assertEqual(TASK_RULES[task_id], (9, need, ((14, xp),), 0))


if __name__ == "__main__":
    unittest.main()
