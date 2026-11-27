"""Finite ownership checks for ordinary Core c495 progress."""
from pathlib import Path
import sys
from unittest import TestCase
from unittest.mock import patch

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from v5_server.business import h07_task_rewards as tasks  # noqa: E402
from v5_server.business import h08_achievement as achievements  # noqa: E402
from v5_server.business import h08_achievement_rules as achievement_rules  # noqa: E402
from v5_server.business import h09_core_normal_projector as core_mode  # noqa: E402
from v5_server.business import h09_newbie_v3_tasks as newbie_tasks  # noqa: E402


_NOW = 1_800_000_000
_TASK_DIFFICULTIES = {
    172206: 1, 172207: 2, 172289: 3, 172290: 4,
    172291: 5, 172292: 6, 172293: 7, 172294: 8,
}


def _task_row(task_id, *, progress=0, complete_flag=0, expired_timestamp=0):
    return {
        "id": task_id,
        "progress": progress,
        "complete_flag": complete_flag,
        "expired_timestamp": expired_timestamp,
    }


def _achievement_row(achievement_id, *, progress=0, complete_flag=0, achieve_time=0):
    return {
        "id": achievement_id,
        "progress": progress,
        "complete_flag": complete_flag,
        "achieve_time": achieve_time,
    }


def _proof(timestamp=_NOW):
    transaction = {
        "kind": core_mode.KIND,
        "target_id": core_mode.TARGET_ID,
        "items": [],
        "timestamp": timestamp,
        "request": {
            "action": "result",
            "body": {},
            "before": "0" * 64,
            "after": "0" * 64,
            "effects": "0" * 64,
        },
    }
    return transaction, {
        "transaction": dict(transaction),
        "after_projector": core_mode.Projector({}),
        "values": {},
    }


class CoreC495OwnerTests(TestCase):
    def test_native_task_and_achievement_thresholds_are_closed(self):
        self.assertEqual(tuple(_TASK_DIFFICULTIES), tasks.CORE_NORMAL_C495_TASK_IDS)
        for task_id, difficulty in _TASK_DIFFICULTIES.items():
            row = newbie_tasks.native_task(task_id)
            self.assertEqual(495, row["condition"])
            self.assertEqual(1, row["need"])
            self.assertEqual([difficulty], row["additional_parameter"])
            self.assertEqual(605 if difficulty <= 2 else 606, row["type"])

        self.assertEqual(tuple(range(61001, 61009)),
                         achievements.CORE_NORMAL_C495_ACHIEVEMENT_IDS)
        for difficulty, achievement_id in enumerate(
                achievements.CORE_NORMAL_C495_ACHIEVEMENT_IDS, start=1):
            rule = achievement_rules.ACHIEVEMENT_RULES[achievement_id]
            self.assertEqual(495, rule["condition"])
            self.assertEqual(1, rule["need"])
            self.assertEqual([difficulty], rule["parameter"])

    def test_task_progress_is_existing_only_monotonic_and_never_claims(self):
        initial = [
            _task_row(172206),
            _task_row(172207, complete_flag=1),
            _task_row(172289, expired_timestamp=_NOW - 1),
            _task_row(172290),
            _task_row(172291),
            _task_row(172292),
            _task_row(172293),
            _task_row(172294),
        ]
        owner = tasks.TaskProjector({28001: {"assignment_list": initial}})
        transaction, proof = _proof()
        with patch.object(core_mode, "accepted_alpha_difficulty", return_value=4):
            changed = owner.observe_core_normal_transition(transaction, proof)

        self.assertEqual([172206, 172290], [row["id"] for row in changed])
        self.assertEqual(4, owner.core_normal_fact())
        self.assertEqual(1, owner.tasks[172206]["progress"])
        self.assertEqual(1, owner.tasks[172290]["progress"])
        self.assertEqual(1, owner.tasks[172207]["complete_flag"])
        self.assertEqual(0, owner.tasks[172289]["progress"])
        self.assertEqual([0, 0, 0, 0], [owner.tasks[ident]["progress"]
                                       for ident in (172291, 172292, 172293, 172294)])

        lower_transaction, lower_proof = _proof(_NOW + 1)
        with patch.object(core_mode, "accepted_alpha_difficulty", return_value=2):
            self.assertEqual([], owner.observe_core_normal_transition(
                lower_transaction, lower_proof,
            ))
        self.assertEqual(4, owner.core_normal_fact())
        self.assertEqual(0, owner.tasks[172291]["progress"])

    def test_non_alpha_result_does_not_apply_saved_fact_to_late_row(self):
        owner = tasks.TaskProjector({28001: {"assignment_list": []}})
        transaction, proof = _proof()
        with patch.object(core_mode, "accepted_alpha_difficulty", return_value=3):
            self.assertEqual([], owner.observe_core_normal_transition(transaction, proof))
        self.assertEqual(3, owner.core_normal_fact())
        self.assertNotIn(172289, owner.tasks)

        owner.tasks[172289] = _task_row(172289)
        beta_or_loss_transaction, beta_or_loss_proof = _proof(_NOW + 1)
        with patch.object(core_mode, "accepted_alpha_difficulty", return_value=None):
            self.assertEqual([], owner.observe_core_normal_transition(
                beta_or_loss_transaction, beta_or_loss_proof,
            ))
        self.assertEqual(0, owner.tasks[172289]["progress"])
        self.assertEqual(3, owner.core_normal_fact())

        self.assertEqual([172289], [row["id"] for row in
                                    owner._project_core_normal_tasks(_NOW + 2)])
        self.assertEqual(1, owner.tasks[172289]["progress"])

    def test_achievement_observer_advances_only_existing_unclaimed_rows(self):
        configured_ids = achievements.CORE_NORMAL_C495_ACHIEVEMENT_IDS
        provider = {"achievement_list": [
            _achievement_row(ident, complete_flag=1 if ident == 61001 else 0)
            for ident in configured_ids if ident != 61004
        ], "story_line": []}
        rows = achievements.core_normal_rows(provider)
        self.assertEqual(len(configured_ids) - 1, len(rows))
        self.assertIs(provider["achievement_list"][0], rows[0])
        self.assertIsNone(achievements.core_normal_rows(None))

        owner = achievements.Projector({53001: provider})
        transaction, proof = _proof()
        with patch.object(core_mode, "accepted_alpha_difficulty", return_value=3):
            self.assertTrue(owner.observe_core_normal_transition(transaction, proof))

        by_id = {row["id"]: row for row in owner._provider["achievement_list"]}
        self.assertEqual(1, by_id[61001]["complete_flag"])
        self.assertEqual(0, by_id[61001]["progress"])
        self.assertEqual(1, by_id[61002]["progress"])
        self.assertEqual(1, by_id[61003]["progress"])
        self.assertEqual(0, by_id[61005]["progress"])
        self.assertNotIn(61004, by_id)
        self.assertEqual(0, by_id[61002]["complete_flag"])
        self.assertEqual(_NOW, by_id[61002]["achieve_time"])

        lower_transaction, lower_proof = _proof(_NOW + 1)
        with patch.object(core_mode, "accepted_alpha_difficulty", return_value=1):
            self.assertFalse(owner.observe_core_normal_transition(
                lower_transaction, lower_proof,
            ))
        self.assertEqual(1, owner._provider["achievement_list"][1]["progress"])


if __name__ == "__main__":
    import unittest

    unittest.main()
