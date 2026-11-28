from __future__ import annotations

from copy import deepcopy
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
NETWORK_TESTS = ROOT / "tests" / "network"
if str(NETWORK_TESTS) not in sys.path:
    sys.path.insert(0, str(NETWORK_TESTS))

from test_h07_character_growth import _hero as _growth_hero
from test_h07_character_growth import _own as _growth_own
from test_h07_character_growth import _values as _growth_values

from v5_server.business.h07_task_rewards import (
    ITEM_SOURCES,
    MILESTONE_RULES,
    PERMANENT_TASK_TYPES,
    WEEKLY_TASK_TYPES,
    RULES_SHA256,
    SOURCE_SHA256,
    TASK_RULES,
    DAILY_TASK_IDS,
    DAILY_ACTIVITY_BOXES,
    DAILY_ACTIVITY_BOX_TARGETS,
    WEEKLY_ACTIVITY_BOXES,
    WEEKLY_ACTIVITY_BOX_TARGETS,
    ACTIVITY_BOX_TARGETS,
    FATIGUE_UPGRADE_REWARD,
    USER_LEVEL_EXP,
    TaskProjector,
    level_for_total_exp,
    apply_task_claim,
    initial_task_state,
    project_task_state,
    projected_task_state,
    render_task_overlay,
    task_progress_notifications,
    validate_claim_period,
)

_UTC8 = timezone(timedelta(hours=8))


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
    return {item_id: ITEM_SOURCES[item_id] for item_id, _ in TASK_RULES[task_id][2]
            if item_id in ITEM_SOURCES}


def _point3(active_point: int = 0, claimed=()):
    return {"activity_pt_id": 3, "active_point": active_point,
            "get_id_list": list(claimed)}


class H07TaskRewardsTests(unittest.TestCase):
    def test_resident_batch_includes_osiris_and_keeps_claimed_unready_expired_out(self):
        from v5_server.business import h07_task_rewards as tasks
        current = [ident for ident in sorted(tasks.OSIRIS_TASK_IDS)
                   if tasks.TASK_RULES[ident][0] == 211]
        self.assertEqual(len(current), 4)
        now = 1794603600
        ready, claimed, unready, expired = current
        rows = [_row(ready, TASK_RULES[ready][1]),
                _row(claimed, TASK_RULES[claimed][1], 1), _row(unready),
                _row(expired, TASK_RULES[expired][1], expired_timestamp=now - 1)]
        owner = TaskProjector({28001: {'assignment_list': rows}})
        before = deepcopy(owner.tasks)
        self.assertEqual(tasks._batch_task_candidates(owner, {'type': 211, 'id_list': []}, now), [ready])
        self.assertEqual(tasks._batch_task_candidates(owner, {'type': 211, 'id_list': [ready]}, now), [ready])
        self.assertEqual(tasks._batch_task_candidates(owner, {'type': 0, 'id_list': [ready]}, now), [ready])
        self.assertEqual(owner.tasks, before)
        with self.assertRaises(ValueError):
            tasks._batch_task_candidates(owner, {'type': 211, 'id_list': [6001]}, now)

    def test_rule_coverage_preserves_weeklies_and_adds_only_static_permanent_subset(self):
        weekly_ids = (100001, 100003, 100005, 100006, 100007, 100008, 100009,
                      100012, 100013, 100014, 100015, 100016, 100017, 100018)
        self.assertEqual(
            tuple(task_id for task_id, rule in sorted(TASK_RULES.items()) if rule[0] == 5),
            weekly_ids,
        )
        self.assertEqual(WEEKLY_TASK_TYPES, frozenset({5, 8, 902}))
        self.assertEqual(
            tuple(task_id for task_id, rule in sorted(TASK_RULES.items()) if rule[0] == 8),
            tuple(range(81001, 81010)),
        )
        draw_return_ids = {60101, 60102, 60103, 60104}
        self.assertEqual(PERMANENT_TASK_TYPES, frozenset({3, 4, 10, 207, 603, 604, 605, 606, 801}))
        self.assertEqual(Counter(rule[0] for rule in TASK_RULES.values()),
                         {3: 614, 4: 81, 5: 14, 6: 14, 7: 3, 8: 9,
                          801: 12, 902: 10, 903: 9, 1006: 20, 1007: 57, 3002: 330, 1004: 15, 1005: 1, 203: 1,
                          9: 9, 10: 15, 402: 20, 603: 91, 604: 67, 605: 76, 606: 81,
                          207: 4, 211: 28})
        from v5_server.business.h07_task_rewards import (
            AUTOCHESS_TASKS, BOARD_TASKS,
            FRESH_INITIALIZATION_TASK_RULES, SUMMER_TASK_IDS, KADAS_TASK_IDS, PINBALL_TASK_IDS, VEHICLE_BALL_TASK_IDS, ROGUE_TASK_IDS, ROGUE_CARD_TASK_IDS, SPHERO_TASK_IDS,
            ASH_TASK_IDS, SKULD_TASK_IDS, OSIRIS_TASK_IDS, HODUR_TASK_IDS, MODERN_NEWBIE_TASK_IDS,
        )
        self.assertEqual(Counter(rule[0] for rule in FRESH_INITIALIZATION_TASK_RULES.values()),
                         {3: 614, 4: 81, 5: 14, 6: 14, 7: 3, 8: 9,
                          801: 12, 903: 9, 3002: 13})
        idol_weekly_ids = set(range(10003, 10013))
        self.assertEqual({i for i, row in TASK_RULES.items() if row[0] == 902}, idol_weekly_ids)
        self.assertEqual(set(TASK_RULES) - set(FRESH_INITIALIZATION_TASK_RULES),
                         {91001, 91002} | SUMMER_TASK_IDS | KADAS_TASK_IDS | PINBALL_TASK_IDS | VEHICLE_BALL_TASK_IDS | ROGUE_TASK_IDS | ROGUE_CARD_TASK_IDS | SPHERO_TASK_IDS | ASH_TASK_IDS |
                         SKULD_TASK_IDS | OSIRIS_TASK_IDS | HODUR_TASK_IDS | MODERN_NEWBIE_TASK_IDS | set(AUTOCHESS_TASKS) | set(BOARD_TASKS) | idol_weekly_ids | draw_return_ids)
        self.assertEqual(len(AUTOCHESS_TASKS), 21)
        self.assertEqual(len(BOARD_TASKS), 56)
        self.assertEqual(HODUR_TASK_IDS, frozenset((60529, 60530, 60531, 60532)))
        self.assertEqual(len(PINBALL_TASK_IDS), 35)
        self.assertEqual(len(ROGUE_TASK_IDS), 77)
        self.assertEqual(MILESTONE_RULES, {120002: (5,)})
        self.assertNotIn(35, ITEM_SOURCES)
        self.assertEqual(DAILY_ACTIVITY_BOX_TARGETS, frozenset({10020, 10040, 10060, 10080, 10100}))
        self.assertEqual(WEEKLY_ACTIVITY_BOX_TARGETS,
                         frozenset({30100, 30200, 30300, 30400, 30500}))
        self.assertEqual(ACTIVITY_BOX_TARGETS,
                         DAILY_ACTIVITY_BOX_TARGETS | WEEKLY_ACTIVITY_BOX_TARGETS)
        from v5_server.business.h07_task_rewards import MUSIC_TASK_IDS
        from v5_server.business.h09_rogue_card_task_rules import TASKS as card_tasks
        from v5_server.business.h09_sphero_data import TASKS as sphero_tasks
        self.assertTrue(all((rule[0] in {3, 4, 5, 6, 7, 8, 801, 903} and rule[3] == 0)
                            or (ident in {91001, 91002} and rule[0] == 9 and rule[3] == 0)
                            or (ident in draw_return_ids and rule[0] == 207 and rule[3] == 0)
                        or (ident in idol_weekly_ids and rule[0] == 902 and rule[3] == 0)
                            or (ident in sphero_tasks and (rule[0], rule[3]) ==
                                (sphero_tasks[ident]["type"], sphero_tasks[ident]["activity_id"]))
                            or (ident in card_tasks and (rule[0], rule[3]) ==
                                (card_tasks[ident]["type"], card_tasks[ident]["activity_id"]))
                            or (ident in MUSIC_TASK_IDS and rule[0] == 3002 and rule[3] != 0)
                            or (ident in BOARD_TASKS and rule[0] == BOARD_TASKS[ident]["type"] and rule[3] == BOARD_TASKS[ident]["activity_id"])
                            or (ident in AUTOCHESS_TASKS and rule[0] == 3002 and rule[3] == AUTOCHESS_TASKS[ident]['activity_id'])
                            or (ident in PINBALL_TASK_IDS and rule[0] in {211, 3002})
                            or (ident in SUMMER_TASK_IDS | KADAS_TASK_IDS and rule[0] in {9, 211, 402, 3002})
                            or (ident in VEHICLE_BALL_TASK_IDS and rule[0] in {9, 402, 3002} and rule[3] != 0)
                            or (ident in ROGUE_TASK_IDS and rule[0] in {1006, 1007})
                            or (ident in ASH_TASK_IDS and rule[0] in {211, 3002})
                            or (ident in SKULD_TASK_IDS and rule[0] in {9, 3002})
                            or (ident in OSIRIS_TASK_IDS and rule[0] in {9, 211, 402, 3002})
                            or (ident in HODUR_TASK_IDS and rule[0] == 211 and rule[3] == 0)
                            or (ident in MODERN_NEWBIE_TASK_IDS and rule[0] in {10, 603, 604, 605, 606})
                            for ident, rule in TASK_RULES.items()))
        self.assertEqual(len(RULES_SHA256), 64)
        self.assertEqual(len(SOURCE_SHA256["AssignmentCfg.lua"]), 64)
        self.assertEqual(len(SOURCE_SHA256["hall-navigation-capture"]), 64)

    def test_permanent_claim_uses_configured_rewards_and_never_advances_type11_milestone(self):
        task_id = 202501
        self.assertEqual(TASK_RULES[task_id],
                         (801, 1, ((1, 150), (40103, 20), (2, 30000)), 0))
        tasks = _state(_row(task_id, progress=1), _row(120002, progress=1))
        balances = {item_id: 10 for item_id in _sources_for(task_id)}

        rewards, progress = apply_task_claim(
            {"id": task_id, "timestamp": 1_800_000_000},
            tasks,
            balances,
            _sources_for(task_id),
        )

        self.assertEqual(rewards, [
            {"id": item_id, "num": amount} for item_id, amount in TASK_RULES[task_id][2]
        ])
        self.assertEqual(tasks[task_id], _row(task_id, progress=1, complete_flag=1))
        self.assertEqual(tasks[120002], _row(120002, progress=1))
        self.assertEqual(progress, [])
        for item_id, amount in TASK_RULES[task_id][2]:
            self.assertEqual(balances[item_id], 10 + amount)

    def test_permanent_tasks_skip_week_window_but_still_honor_row_expiry(self):
        values = {10503: {"timestamp": 100, "next_weekly_refresh_time": 200}}
        validate_claim_period(values, 300, task_id=202501)
        validate_claim_period(values, 300, task_id=100014)
        validate_claim_period(values, 300)
        with self.assertRaisesRegex(ValueError, "task-snapshot-week-unavailable"):
            validate_claim_period(values, 99, task_id=100014)

        row = _row(202501, progress=1, expired_timestamp=300)
        apply_task_claim({"id": 202501, "timestamp": 300}, _state(row),
                         {item: 0 for item in _sources_for(202501)}, _sources_for(202501))
        with self.assertRaisesRegex(ValueError, "task-expired"):
            apply_task_claim({"id": 202501, "timestamp": 301}, _state(row),
                             {item: 0 for item in _sources_for(202501)}, _sources_for(202501))

    def test_default_projection_time_never_precedes_last_replayed_task_claim(self):
        anchor = 1_800_000_000
        values = {
            10503: {"timestamp": anchor, "next_weekly_refresh_time": anchor + 10},
            28001: {"assignment_list": [_row(202501, progress=1)]},
        }
        settings = {"role_transactions": [{
            "kind": "task_reward", "target_id": 202501,
            "items": [], "timestamp": anchor + 86400,
        }]}

        tasks = projected_task_state(values, settings)

        self.assertEqual(tasks[202501], _row(202501, progress=1, complete_flag=1))

    def test_daily_configuration_and_level_prefix_are_pinned(self):
        self.assertEqual(len(DAILY_TASK_IDS), 14)
        self.assertEqual(TASK_RULES[6001], (6, 1, ((12, 10), (20002, 1)), 0))
        self.assertEqual(TASK_RULES[6009], (6, 300, ((22, 10), (12, 20), (30011, 10)), 0))
        self.assertEqual(DAILY_ACTIVITY_BOXES[60], ((1, 5), (2, 1000), (40603, 1)))
        self.assertEqual(WEEKLY_ACTIVITY_BOXES[400],
                         ((1, 200), (30013, 12), (40701, 2)))
        self.assertEqual(ITEM_SOURCES[30013], 17009)
        self.assertEqual(level_for_total_exp(47072), 80)
        self.assertEqual(level_for_total_exp(49537), 81)
        self.assertEqual(FATIGUE_UPGRADE_REWARD[39], 180)
        self.assertEqual(FATIGUE_UPGRADE_REWARD[49], 240)

    def test_overlay_is_noop_without_task_provider_and_daily_claim_needs_anchor(self):
        values = {}
        render_task_overlay(values, {"role_transactions": []}, 1_800_000_000)
        self.assertEqual(values, {})
        initialized_without_tasks = {
            10503: {"timestamp": 0},
            23009: {"total_exp": 0},
        }
        render_task_overlay(
            initialized_without_tasks, {"role_transactions": []}, 1_800_000_000,
        )
        self.assertEqual(initialized_without_tasks, {
            10503: {"timestamp": 0}, 23009: {"total_exp": 0},
        })

        projector = TaskProjector({
            28001: {"assignment_list": [_row(6001, progress=1)]},
        })
        with self.assertRaisesRegex(ValueError, "daily-anchor"):
            projector.claim_task(
                {"id": 6001, "timestamp": 1_800_000_000},
                {item_id: 0 for item_id in ITEM_SOURCES}, dict(ITEM_SOURCES),
            )

    def test_daily_level_40_and_50_crossings_use_pinned_fatigue_rows(self):
        anchor = 1_800_000_000
        sources = dict(ITEM_SOURCES)
        for old_level, new_level, fatigue in ((39, 40, 180), (49, 50, 240)):
            threshold = sum(USER_LEVEL_EXP[:new_level - 1])
            total_exp = threshold - 10
            self.assertEqual(level_for_total_exp(total_exp), old_level)
            values = {
                10503: {"timestamp": anchor},
                28001: {"assignment_list": [_row(6001, progress=1)]},
                23009: {"total_exp": total_exp},
            }
            projector = TaskProjector(values)
            balances = {item_id: 0 for item_id in ITEM_SOURCES}
            projector.claim_task(
                {"id": 6001, "timestamp": anchor + 1}, balances, dict(sources),
            )
            self.assertEqual(projector.total_exp, threshold)
            self.assertEqual(projector.user_level, new_level)
            self.assertEqual(balances[4], fatigue)

    def test_daily_projector_resets_only_daily_and_derives_only_login(self):
        anchor = 1_800_000_000
        next_epoch = anchor + 86400
        values = {
            10503: {"timestamp": anchor},
            28001: {"assignment_list": [
                _row(6001, progress=1, complete_flag=1),
                _row(6002, progress=1, complete_flag=1),
                _row(100014, progress=50000, complete_flag=1),
                _row(202501, progress=1, complete_flag=1),
            ]},
            23009: {"total_exp": 47072},
            28019: {"pt_list": [{"activity_pt_id": 1, "active_point": 20,
                                  "get_id_list": [20]},
                                 {"activity_pt_id": 3, "active_point": 200,
                                  "get_id_list": [100]}]},
        }
        projector = TaskProjector(values)
        projector.advance(next_epoch)
        self.assertEqual(projector.tasks[6001], _row(6001, progress=1))
        self.assertEqual(projector.tasks[6002], _row(6002))
        self.assertEqual(projector.tasks[100014], _row(100014, progress=50000, complete_flag=1))
        self.assertEqual(projector.tasks[202501], _row(202501, progress=1, complete_flag=1))
        self.assertEqual(projector.point1, {"activity_pt_id": 1, "active_point": 0,
                                           "get_id_list": []})
        self.assertEqual(projector.point3, {"activity_pt_id": 3, "active_point": 200,
                                           "get_id_list": [100]})

    def test_paid_purchase_advances_only_daily_purchase_condition_and_replays_once(self):
        anchor = int(datetime(2026, 10, 19, 4, 0, tzinfo=_UTC8).timestamp())
        values = {
            10503: {"timestamp": anchor},
            28001: {"assignment_list": [
                _row(6006), _row(6007), _row(6009), _row(100012),
            ]},
        }
        non_purchase = [
            {"kind": "stamina_dessert", "target_id": 11, "items": [], "timestamp": anchor + 1},
            {"kind": "stamina_dessert", "target_id": 18, "items": [], "timestamp": anchor + 2},
            {"kind": "stamina_item", "target_id": 20001, "items": [], "timestamp": anchor + 3},
            {"kind": "station_weekly_open", "target_id": 1, "items": [], "timestamp": anchor + 4},
        ]
        for transaction in non_purchase:
            projector = TaskProjector(values)
            self.assertEqual(projector.observe_transaction(transaction), [])
            self.assertEqual(projector.tasks[6006]["progress"], 0)
        paid = {"kind": "stamina_purchase", "target_id": 1, "items": [],
                "timestamp": anchor + 5}
        transactions = non_purchase + [paid]
        settings = {"role_transactions": transactions}
        first = project_task_state(values, settings, anchor + 6)
        second = project_task_state(values, settings, anchor + 6)
        self.assertEqual(first.tasks[6006], _row(6006, progress=1))
        self.assertEqual(first.tasks[6007], _row(6007))
        self.assertEqual(first.tasks[6009], _row(6009))
        self.assertEqual(first.tasks[100012], _row(100012))
        self.assertEqual(first.tasks, second.tasks)

        notification = task_progress_notifications(
            values, {"role_transactions": non_purchase}, settings, anchor + 6,
        )
        self.assertEqual(notification, (
            28007, "p28_pb.sc_28007",
            {"progress_list": [{"id": 6006, "progress": 1, "complete_flag": 0,
                                "expired_timestamp": 0}]},
        ))
        self.assertIsNone(task_progress_notifications(values, settings, settings, anchor + 6))

    def test_station_shop_progress_matches_three_orders_and_resets_on_daily_boundary(self):
        anchor = int(datetime(2026, 10, 19, 6, 0, tzinfo=_UTC8).timestamp())
        values = {10503: {"timestamp": anchor},
                  28001: {"assignment_list": [_row(6005), _row(6006), _row(6007)]}}
        transactions = [
            {"kind": "station_shop_purchase", "target_id": sku,
             "items": [{"id": item, "num": 1}], "timestamp": anchor + offset}
            for offset, (sku, item) in enumerate(
                ((99000017, 2), (99000005, 40103), (99000016, 54)), 1)
        ]
        projected = project_task_state(values, {"role_transactions": transactions}, anchor + 5)
        self.assertEqual(projected.tasks[6005], _row(6005, progress=3))
        self.assertEqual(projected.tasks[6006], _row(6006))
        self.assertEqual(projected.tasks[6007], _row(6007))
        notification = task_progress_notifications(
            values, {"role_transactions": transactions[:2]},
            {"role_transactions": transactions}, anchor + 5)
        self.assertEqual(notification, (28007, "p28_pb.sc_28007",
                                        {"progress_list": [_row(6005, progress=3)]}))
        replay = project_task_state(values, {"role_transactions": transactions}, anchor + 5)
        self.assertEqual(replay.tasks, projected.tasks)
        reset = project_task_state(values, {"role_transactions": transactions}, anchor + 86400)
        self.assertEqual(reset.tasks[6005], _row(6005))

    def test_station_shop_does_not_advance_missing_claimed_or_expired_tasks(self):
        anchor = 1_800_000_000
        transaction = {"kind": "station_shop_purchase", "target_id": 99000017,
                       "items": [{"id": 2, "num": 1}], "timestamp": anchor + 1}
        for rows in ([], [_row(6005, progress=2, complete_flag=1)],
                     [_row(6005, expired_timestamp=anchor)]):
            with self.subTest(rows=rows):
                projector = TaskProjector({10503: {"timestamp": anchor},
                                           28001: {"assignment_list": rows}})
                before = deepcopy(projector.tasks)
                self.assertEqual(projector.observe_transaction(transaction), [])
                self.assertEqual(projector.tasks, before)

    def test_unrelated_pre_anchor_transactions_do_not_enter_task_period_replay(self):
        anchor = 1_800_000_000
        values = {
            10503: {"timestamp": anchor},
            28001: {"assignment_list": [_row(6006)]},
        }
        unrelated = {
            "kind": "trust_gift", "target_id": 1095, "items": [],
            "timestamp": anchor - 100,
        }
        refill = {
            "kind": "stamina_dessert", "target_id": 11, "items": [],
            "timestamp": anchor - 50,
        }

        self.assertEqual(TaskProjector(values).observe_transaction(unrelated), [])
        self.assertEqual(TaskProjector(values).observe_transaction(refill), [])
        projected = project_task_state(
            values, {"role_transactions": [unrelated, refill]}, anchor,
        )
        self.assertEqual(projected.tasks[6006], _row(6006))
        self.assertEqual(projected.point1, None)

        pre_anchor_purchase = {
            "kind": "stamina_purchase", "target_id": 1, "items": [],
            "timestamp": anchor - 1,
        }
        with self.assertRaisesRegex(ValueError, "task-daily-before-anchor"):
            project_task_state(
                values, {"role_transactions": [pre_anchor_purchase]}, anchor,
            )

    def test_daily_task_item22_award_accumulates_weekly_condition_by_actual_amount(self):
        anchor = int(datetime(2026, 10, 19, 6, 0, tzinfo=_UTC8).timestamp())
        values = {
            10503: {"timestamp": anchor},
            28001: {"assignment_list": [
                _row(6002, progress=1), _row(6004, progress=5),
                _row(100008, progress=400), _row(120002),
            ]},
            23009: {"total_exp": 47072},
            28019: {"pt_list": [
                {"activity_pt_id": 1, "active_point": 0},
                {"activity_pt_id": 3, "active_point": 0},
            ]},
        }
        balances = {item_id: 0 for item_id in ITEM_SOURCES}
        sources = dict(ITEM_SOURCES)
        projector = TaskProjector(values)
        projector.claim_task({"id": 6002, "timestamp": anchor + 1}, balances, sources)
        self.assertEqual(projector.tasks[100008], _row(100008, progress=420))
        self.assertEqual(projector.point1["active_point"], 20)
        self.assertEqual(projector.point3["active_point"], 0)
        self.assertNotIn(22, balances)
        self.assertNotIn(35, balances)

        projector.claim_task({"id": 6004, "timestamp": anchor + 2}, balances, sources)
        self.assertEqual(projector.tasks[100008], _row(100008, progress=450))
        self.assertEqual(projector.point1["active_point"], 50)
        self.assertEqual(projector.tasks[120002], _row(120002))

    def test_weekly_epoch_resets_existing_type5_and8_and_point3_but_not_type11_milestone(self):
        anchor = int(datetime(2026, 10, 19, 4, 0, tzinfo=_UTC8).timestamp())
        boundary = int(datetime(2026, 10, 19, 5, 0, tzinfo=_UTC8).timestamp())
        values = {
            10503: {"timestamp": anchor, "next_weekly_refresh_time": boundary},
            28001: {"assignment_list": [
                _row(6001, progress=1, complete_flag=1),
                _row(6002, progress=1),
                _row(6006),
                _row(100008, progress=490),
                _row(100014, progress=50000),
                _row(81006, progress=60000),
                _row(120002, progress=0),
            ]},
            23009: {"total_exp": 47072},
            28019: {"pt_list": [
                {"activity_pt_id": 1, "active_point": 20, "get_id_list": [20]},
                {"activity_pt_id": 3, "active_point": 100, "get_id_list": [100]},
            ]},
        }
        transactions = [
            {"kind": "task_reward", "target_id": 6002, "items": [],
             "timestamp": boundary - 60},
            {"kind": "task_reward", "target_id": 100014, "items": [],
             "timestamp": boundary - 30},
            {"kind": "stamina_purchase", "target_id": 1, "items": [],
             "timestamp": boundary + 1},
        ]
        projector = project_task_state(values, {"role_transactions": transactions}, boundary + 2)
        self.assertEqual(projector.tasks[6001], _row(6001, progress=1))
        self.assertEqual(projector.tasks[6002], _row(6002))
        self.assertEqual(projector.tasks[100008], _row(100008))
        self.assertEqual(projector.tasks[100014], _row(100014))
        self.assertEqual(projector.tasks[81006], _row(81006))
        self.assertEqual(projector.tasks[120002], _row(120002, progress=1))
        self.assertEqual(projector.tasks[6006], _row(6006, progress=1))
        self.assertEqual(projector.point1, {"activity_pt_id": 1, "active_point": 0,
                                           "get_id_list": []})
        self.assertEqual(projector.point3, {"activity_pt_id": 3, "active_point": 0,
                                           "get_id_list": []})

    def test_type8_rows_survive_daily_refresh_and_reset_only_at_monday_0500(self):
        anchor = int(datetime(2026, 10, 16, 6, 0, tzinfo=_UTC8).timestamp())
        daily_refresh = int(datetime(2026, 10, 17, 5, 0, tzinfo=_UTC8).timestamp())
        weekly_refresh = int(datetime(2026, 10, 19, 5, 0, tzinfo=_UTC8).timestamp())
        values = {
            10503: {"timestamp": anchor},
            28001: {"assignment_list": [
                _row(6002, progress=1), _row(100014, progress=300),
                _row(81006, progress=60000), _row(120002, progress=1),
            ]},
            28019: {"pt_list": [
                {"activity_pt_id": 1, "active_point": 20},
                {"activity_pt_id": 3, "active_point": 200},
            ]},
        }
        projector = TaskProjector(values)
        projector.advance(daily_refresh)
        self.assertEqual(projector.tasks[6002], _row(6002))
        self.assertEqual(projector.tasks[100014], _row(100014, progress=300))
        self.assertEqual(projector.tasks[81006], _row(81006, progress=60000))
        self.assertEqual(projector.point3["active_point"], 200)

        projector.advance(weekly_refresh - 1)
        self.assertEqual(projector.tasks[81006], _row(81006, progress=60000))
        projector.advance(weekly_refresh)
        self.assertEqual(projector.tasks[100014], _row(100014))
        self.assertEqual(projector.tasks[81006], _row(81006))
        self.assertEqual(projector.tasks[120002], _row(120002, progress=1))
        self.assertEqual(projector.point3["active_point"], 0)

    def test_gold_spend_advances_existing_weekly_gold_rows_from_actual_preview_cost(self):
        anchor = int(datetime(2026, 10, 16, 6, 0, tzinfo=_UTC8).timestamp())
        monday = int(datetime(2026, 10, 19, 6, 0, tzinfo=_UTC8).timestamp())
        values = _growth_values(user_level=20)
        values.update({
            10503: {"timestamp": anchor},
            14009: _growth_own(_growth_hero()),
            28001: {"assignment_list": [
                _row(100014, progress=25000), _row(81005, progress=250),
                _row(81006, progress=60000),
            ]},
        })
        projector = TaskProjector(values)

        changed = projector.observe_transaction({
            "kind": "hero_break", "target_id": 1012, "items": [],
            "timestamp": monday,
        })

        self.assertEqual(projector.tasks[100014], _row(100014, progress=500))
        self.assertEqual(projector.tasks[81006], _row(81006, progress=500))
        self.assertEqual(projector.tasks[81005], _row(81005))
        self.assertEqual(changed, [
            _row(81006, progress=500), _row(100014, progress=500),
        ])

    def test_type8_apply_helper_requires_current_passport_context(self):
        task_id = 81006
        tasks = _state(_row(task_id, progress=50000))
        balances = {14: 100}
        sources = {14: 15009}
        before = (deepcopy(tasks), deepcopy(balances), deepcopy(sources))

        with self.assertRaisesRegex(ValueError, "task-passport-season-unsupported"):
            apply_task_claim(
                {"id": task_id, "timestamp": 1_800_000_000},
                tasks, balances, sources,
            )

        self.assertEqual((tasks, balances, sources), before)

    def test_weekly_activity_reward_requires_point3_and_overflow_is_atomic(self):
        task_id = 100014
        row = _row(task_id, progress=50000)
        tasks = _state(row)
        balances = {item_id: 0 for item_id in _sources_for(task_id)}
        sources = _sources_for(task_id)
        before = (deepcopy(tasks), deepcopy(balances), deepcopy(sources))
        with self.assertRaisesRegex(ValueError, "task-activity-point-provider"):
            apply_task_claim({"id": task_id, "timestamp": 1_800_000_000},
                             tasks, balances, sources)
        self.assertEqual((tasks, balances, sources), before)

        point3 = _point3(0xFFFFFFFF - 39)
        before = (deepcopy(tasks), deepcopy(balances), deepcopy(sources), deepcopy(point3))
        with self.assertRaisesRegex(ValueError, "task-activity-point-overflow"):
            apply_task_claim({"id": task_id, "timestamp": 1_800_000_000},
                             tasks, balances, sources, point3=point3)
        self.assertEqual((tasks, balances, sources, point3), before)

    def test_weekly_claim_period_survives_bound_week_but_not_before_anchor(self):
        values = {10503: {"timestamp": 100, "next_weekly_refresh_time": 200}}
        validate_claim_period(values, 300, task_id=100014)
        validate_claim_period(values, 300)
        with self.assertRaisesRegex(ValueError, "task-snapshot-week-unavailable"):
            validate_claim_period(values, 99, task_id=100014)

    def test_activity_point_rows_allow_omitted_empty_repeated_claimed_list(self):
        point_rows = [
            {"activity_pt_id": 1, "active_point": 0},
            {"activity_pt_id": 3, "active_point": 200},
        ]
        values = {
            10503: {"timestamp": 1_800_000_000},
            28001: {"assignment_list": [_row(6002, progress=1)]},
            23009: {"total_exp": 47072},
            28019: {"pt_list": point_rows},
        }
        projector = TaskProjector(values)
        self.assertEqual(projector.point1, {
            "activity_pt_id": 1, "active_point": 0, "get_id_list": [],
        })
        balances = {item_id: 0 for item_id in ITEM_SOURCES}
        projector.claim_task(
            {"id": 6002, "timestamp": 1_800_000_001}, balances, dict(ITEM_SOURCES),
        )
        self.assertEqual(projector.point1["active_point"], 20)
        self.assertEqual(projector.point1["get_id_list"], [])
        self.assertEqual(point_rows, [
            {"activity_pt_id": 1, "active_point": 0},
            {"activity_pt_id": 3, "active_point": 200},
        ])

        malformed = deepcopy(values)
        malformed[28019]["pt_list"][0]["extra"] = 1
        with self.assertRaisesRegex(ValueError, "activity-point-row"):
            TaskProjector(malformed)

    def test_unknown_equipment_reward_is_rejected_even_if_a_rule_is_injected(self):
        self.assertIn(32901, TASK_RULES)  # Its public equipment is now explicitly supported.
        unknown = 0x7fffffff
        task = _row(32901, progress=1)
        with patch.dict(TASK_RULES, {32901: (3, 1, ((unknown, 1),), 0)}):
            with self.assertRaises(ValueError):
                apply_task_claim({"id": 32901, "timestamp": 100}, _state(task),
                                 {unknown: 0}, {unknown: 17009})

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

    def test_weekly_claim_projects_item35_to_point3_and_increments_existing_type11_milestone(self):
        task_id = 100014
        tasks = _state(_row(task_id, progress=50000), _row(120002, progress=0))
        balances = {item_id: 10 for item_id in _sources_for(task_id)}
        point3 = _point3(40)
        rewards, progress = apply_task_claim(
            {"id": task_id, "timestamp": 1_800_000_000},
            tasks,
            balances,
            _sources_for(task_id),
            point3=point3,
        )

        self.assertEqual(rewards, [{"id": item_id, "num": amount} for item_id, amount in TASK_RULES[task_id][2]])
        self.assertEqual(tasks[task_id]["complete_flag"], 1)
        self.assertEqual(tasks[task_id]["progress"], 50000)
        self.assertEqual(tasks[120002], _row(120002, progress=1))
        self.assertEqual(progress, [_row(120002, progress=1)])
        self.assertEqual(point3["active_point"], 80)
        for item_id, amount in TASK_RULES[task_id][2]:
            if item_id == 35:
                self.assertNotIn(item_id, balances)
                continue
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
            point3 = _point3()
            _, changed = apply_task_claim(
                {"id": task_id, "timestamp": 1_800_000_000}, tasks, balances,
                _sources_for(task_id), point3=point3,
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
            {"id": task_id, "timestamp": 101}, tasks, balances, _sources_for(task_id),
            point3=_point3(),
        )
        self.assertEqual(changed, [])

    def test_claim_accepts_expiry_boundary_and_rejects_expired_or_unready_rows(self):
        task_id = 100014
        sources = _sources_for(task_id)
        balances = {item_id: 0 for item_id in sources}
        accepted = _state(_row(task_id, progress=50000, expired_timestamp=100))
        apply_task_claim({"id": task_id, "timestamp": 100}, accepted,
                         dict(balances), sources, point3=_point3())

        for row, timestamp, error in (
            (_row(task_id, progress=50000, expired_timestamp=100), 101, "task-expired"),
            (_row(task_id, progress=49999), 100, "task-progress-required"),
            (_row(task_id, progress=50000, complete_flag=1), 100, "task-already-claimed"),
        ):
            with self.subTest(error=error):
                with self.assertRaisesRegex(ValueError, error):
                    apply_task_claim({"id": task_id, "timestamp": timestamp}, _state(row),
                                     dict(balances), sources, point3=_point3())

    def test_unknown_task_bad_source_and_uint32_overflow_fail_without_mutation(self):
        task_id = 100014
        task = _row(task_id, progress=50000)
        good_sources = _sources_for(task_id)
        valid_balances = {item_id: 0 for item_id in good_sources}

        cases = [
            (999999, _state(task), dict(valid_balances), dict(good_sources), "task-unsupported"),
            (task_id, _state(task), dict(valid_balances), {**good_sources, 2: 17009}, "task-item-source"),
            (task_id, _state(task), {**valid_balances, 2: 0xFFFFFFFF},
             dict(good_sources), "task-item-overflow"),
        ]
        for requested_id, tasks, balances, sources, error in cases:
            before_tasks = deepcopy(tasks)
            before_balances = deepcopy(balances)
            with self.subTest(error=error):
                with self.assertRaisesRegex(ValueError, error):
                    apply_task_claim(
                        {"id": requested_id, "timestamp": 1_800_000_000}, tasks, balances,
                        sources, point3=_point3(),
                    )
                self.assertEqual(tasks, before_tasks)
                self.assertEqual(balances, before_balances)


if __name__ == "__main__":
    unittest.main()
