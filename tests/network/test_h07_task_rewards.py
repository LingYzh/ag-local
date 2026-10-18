from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business.h07_task_rewards import (
    ITEM_SOURCES,
    MILESTONE_RULES,
    RULES_SHA256,
    SOURCE_SHA256,
    TASK_RULES,
    apply_task_claim,
    initial_task_state,
)


def _row(task_id: int, progress: int = 0, complete_flag: int = 0, expired_timestamp: int = 0):
    return {
        "id": task_id,
        "progress": progress,
        "complete_flag": complete_flag,
        "expired_timestamp": expired_timestamp,
    }


def _state(*rows):
    return {row["id"]: deepcopy(row) for row in rows}


def _sources_for(task_id: int) -> dict[int, int]:
    return {item_id: ITEM_SOURCES[item_id] for item_id, _ in TASK_RULES[task_id][2]}


class H07TaskRewardsTests(unittest.TestCase):
    def test_rule_coverage_is_bounded_to_current_standard_task_and_milestone_rows(self):
        self.assertEqual(
            tuple(sorted(TASK_RULES)),
            (100001, 100003, 100005, 100006, 100007, 100008, 100009,
             100012, 100013, 100014, 100015, 100016, 100017, 100018),
        )
        self.assertEqual(MILESTONE_RULES, {120002: (5,)})
        self.assertTrue(all(rule[0] == 5 and rule[3] == 0 for rule in TASK_RULES.values()))
        self.assertEqual(len(RULES_SHA256), 64)
        self.assertEqual(len(SOURCE_SHA256["AssignmentCfg.lua"]), 64)
        self.assertEqual(len(SOURCE_SHA256["hall-navigation-capture"]), 64)

    def test_initial_task_state_validates_exact_uint_rows_and_copies(self):
        source = [_row(100014, progress=50000), _row(120002, progress=1)]
        result = initial_task_state(source)
        result[100014]["progress"] = 0
        self.assertEqual(source[0]["progress"], 50000)
        self.assertEqual(set(result), {100014, 120002})

        for invalid in (
            [_row(100014), _row(100014)],
            [{**_row(100014), "extra": 1}],
            [_row(100014, progress=True)],
            [_row(100014, complete_flag=2)],
            [_row(100014, expired_timestamp=-1)],
            [_row(100014, progress=0x1_0000_0000)],
        ):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    initial_task_state(invalid)

    def test_success_claim_pays_configured_items_completes_task_and_increments_existing_milestone(self):
        task_id = 100014
        tasks = _state(_row(task_id, progress=50000), _row(120002, progress=0))
        balances = {item_id: 10 for item_id in _sources_for(task_id)}
        rewards, progress = apply_task_claim(
            {"id": task_id, "timestamp": 1_800_000_000},
            tasks,
            balances,
            _sources_for(task_id),
        )

        self.assertEqual(rewards, [{"id": item_id, "num": amount} for item_id, amount in TASK_RULES[task_id][2]])
        self.assertEqual(tasks[task_id]["complete_flag"], 1)
        self.assertEqual(tasks[task_id]["progress"], 50000)
        self.assertEqual(tasks[120002], _row(120002, progress=1))
        self.assertEqual(progress, [_row(120002, progress=1)])
        for item_id, amount in TASK_RULES[task_id][2]:
            self.assertEqual(balances[item_id], 10 + amount)

    def test_absent_milestone_is_not_created_and_completed_or_saturated_milestones_do_not_change(self):
        task_id = 100014
        for milestone in (None, _row(120002, progress=4, complete_flag=1),
                          _row(120002, progress=5), _row(120002, progress=6)):
            rows = [_row(task_id, progress=50000)]
            if milestone is not None:
                rows.append(milestone)
            tasks = _state(*rows)
            balances = {item_id: 0 for item_id in _sources_for(task_id)}
            _, changed = apply_task_claim(
                {"id": task_id, "timestamp": 1_800_000_000}, tasks, balances, _sources_for(task_id)
            )
            self.assertEqual(changed, [])
            if milestone is None:
                self.assertNotIn(120002, tasks)
            else:
                self.assertEqual(tasks[120002], milestone)

    def test_milestone_expiry_is_checked_at_transaction_timestamp(self):
        task_id = 100014
        tasks = _state(_row(task_id, progress=50000), _row(120002, progress=0, expired_timestamp=100))
        balances = {item_id: 0 for item_id in _sources_for(task_id)}
        _, changed = apply_task_claim(
            {"id": task_id, "timestamp": 101}, tasks, balances, _sources_for(task_id)
        )
        self.assertEqual(changed, [])

    def test_claim_accepts_expiry_boundary_and_rejects_expired_or_unready_rows(self):
        task_id = 100014
        sources = _sources_for(task_id)
        balances = {item_id: 0 for item_id in sources}
        accepted = _state(_row(task_id, progress=50000, expired_timestamp=100))
        apply_task_claim({"id": task_id, "timestamp": 100}, accepted, dict(balances), sources)

        for row, timestamp, error in (
            (_row(task_id, progress=50000, expired_timestamp=100), 101, "task-expired"),
            (_row(task_id, progress=49999), 100, "task-progress-required"),
            (_row(task_id, progress=50000, complete_flag=1), 100, "task-already-claimed"),
        ):
            with self.subTest(error=error):
                with self.assertRaisesRegex(ValueError, error):
                    apply_task_claim({"id": task_id, "timestamp": timestamp}, _state(row), dict(balances), sources)

    def test_unknown_task_bad_source_and_uint32_overflow_fail_without_mutation(self):
        task_id = 100014
        task = _row(task_id, progress=50000)
        good_sources = _sources_for(task_id)
        valid_balances = {item_id: 0 for item_id in good_sources}

        cases = [
            (999999, _state(task), dict(valid_balances), dict(good_sources), "task-unsupported"),
            (task_id, _state(task), dict(valid_balances), {**good_sources, 35: 17009}, "task-item-source"),
            (task_id, _state(task), {**valid_balances, 35: 0xFFFFFFFF}, dict(good_sources), "task-item-overflow"),
        ]
        for requested_id, tasks, balances, sources, error in cases:
            before_tasks = deepcopy(tasks)
            before_balances = deepcopy(balances)
            with self.subTest(error=error):
                with self.assertRaisesRegex(ValueError, error):
                    apply_task_claim(
                        {"id": requested_id, "timestamp": 1_800_000_000}, tasks, balances, sources
                    )
                self.assertEqual(tasks, before_tasks)
                self.assertEqual(balances, before_balances)


if __name__ == "__main__":
    unittest.main()
