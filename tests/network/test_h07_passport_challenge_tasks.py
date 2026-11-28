from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
NETWORK_TESTS = ROOT / "tests" / "network"
if str(NETWORK_TESTS) not in sys.path:
    sys.path.insert(0, str(NETWORK_TESTS))

from test_h07_task_reward_rpc import _NOW, _passport_weekly_values, _row
from v5_server.business import h07_passport, h07_task_rewards as tasks
from v5_server.business.h09_receipts import _period_for_task


class PassportChallengeTaskTests(unittest.TestCase):
    def _values(self, progress=(60000, 0), complete=(0, 0)):
        values = _passport_weekly_values(assignment_rows=[
            _row(91001, progress[0], flag=complete[0]),
            _row(91002, progress[1], flag=complete[1]),
        ])
        return values

    def test_rules_and_progress_events_use_configured_conditions_and_preserve_login_progress(self):
        self.assertEqual(tasks.PASSPORT_SEASON_TASK_IDS, frozenset({91001, 91002}))
        self.assertEqual(tasks.TASK_RULES[91001], (9, 500000, ((14, 5000),), 0))
        self.assertEqual(tasks.TASK_RULES[91002], (9, 20, ((14, 5000),), 0))

        owner = tasks.TaskProjector(self._values())
        self.assertEqual(owner.tasks[91001]["progress"], 60000)
        self.assertEqual(owner.tasks[91002]["progress"], 0)
        gold_change = owner._observe_cost_progress(_NOW, 500, hero_growth=False)
        self.assertEqual(owner.tasks[91001]["progress"], 60500)
        self.assertEqual([row["id"] for row in gold_change], [91001])

        self.assertEqual(owner._observe_passport_challenge_progress(
            {"kind": "equip_enchant_confirm"}, _NOW), [])
        self.assertEqual(owner.tasks[91002]["progress"], 0)
        self.assertEqual(owner._observe_passport_challenge_progress(
            {"kind": "equip_enchant_roll"}, _NOW), [_row(91002, 1)])
        self.assertEqual(owner._observe_passport_challenge_progress(
            {"kind": "equip_directional"}, _NOW), [_row(91002, 2)])

    def test_local_season_reset_rearms_only_explicit_challenges(self):
        owner = tasks.TaskProjector(self._values(progress=(60000, 20), complete=(0, 1)))
        before = deepcopy(owner.tasks)
        reset = owner._reset_passport_season_tasks()
        self.assertEqual([row["id"] for row in reset], [91001, 91002])
        self.assertEqual(owner.tasks[91001], _row(91001, 0))
        self.assertEqual(owner.tasks[91002], _row(91002, 0))
        self.assertEqual(before[91001]["progress"], 60000)
        self.assertEqual(before[91002]["complete_flag"], 1)

        missing = tasks.TaskProjector({28001: {"assignment_list": []}})
        self.assertEqual(missing._reset_passport_season_tasks(),
                         [_row(91001, 0), _row(91002, 0)])

    def test_fresh_policy_backfills_new_rows_without_overwriting_existing_saved_progress(self):
        values = self._values(progress=(60000, 0))
        values[0] = {"fresh_policy_version": 10}
        values[24009] = {"user_chapter_list": []}
        values[28001]["assignment_list"] = [_row(91001, 60000)]
        owner = tasks.TaskProjector(values)
        self.assertEqual(owner.tasks[91001], _row(91001, 60000))
        self.assertEqual(owner.tasks[91002], _row(91002, 0))

    def test_type9_claims_grant_configured_xp_and_passport_observes_it(self):
        values = self._values(progress=(500000, 20))
        values[15009]["currency_list"] = [
            {"id": 2, "num": 10}, {"id": 14, "num": 0},
        ]
        tasks_by_id = tasks.initial_task_state(values[28001]["assignment_list"])
        balances = {14: 0}
        sources = {14: tasks.ITEM_SOURCES[14]}
        rewards, changed = tasks.apply_task_claim(
            {"id": 91002, "timestamp": _NOW}, tasks_by_id, balances, sources,
            values=values,
        )
        self.assertEqual(rewards, [{"id": 14, "num": 5000}])
        self.assertEqual(changed, [])
        self.assertEqual(tasks_by_id[91002]["complete_flag"], 1)
        self.assertEqual(balances[14], 5000)

        passport = h07_passport.PassportProjector(values)
        passport.observe_rewards(
            {"kind": "task_reward", "target_id": 91002, "items": [], "timestamp": _NOW},
            rewards,
        )
        self.assertEqual(passport.xp_balance, 5000)
        self.assertEqual(_period_for_task(_NOW, 91002),
                         ("passport-season", tasks._weekly_epoch(_NOW).isoformat()))

    def test_native_combined_batch_accepts_mixed_7_8_9_rows_and_only_known_type9_ids(self):
        rows = [
            _row(71001, 1),
            _row(81001, 2),
            _row(91001, 500000),
            _row(91002, 20),
        ]
        values = _passport_weekly_values(assignment_rows=rows)
        owner = tasks.TaskProjector(values)
        listed = [71001, 81001, 91001, 91002]
        self.assertEqual(tasks._batch_task_candidates(
            owner, {"type": tasks.PASSPORT_MULTIPLE_TASK_TYPE, "id_list": listed}, _NOW,
        ), listed)

        other_type9 = next(ident for ident, rule in tasks.TASK_RULES.items()
                           if rule[0] == 9 and ident not in tasks.PASSPORT_SEASON_TASK_IDS)
        unrelated = tasks.TaskProjector(_passport_weekly_values(
            assignment_rows=[_row(other_type9, tasks.TASK_RULES[other_type9][1])],
        ))
        with self.assertRaises(ValueError):
            tasks._batch_task_candidates(
                unrelated, {"type": tasks.PASSPORT_SEASON_TASK_TYPE,
                            "id_list": [other_type9]}, _NOW,
            )


if __name__ == "__main__":
    unittest.main()
