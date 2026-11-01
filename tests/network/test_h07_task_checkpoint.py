from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business.h07_gear_rpc import ReplayCheckpoint
from v5_server.business import h07_equipment
from v5_server.business.h07_task_rewards import (
    project_task_state,
    render_task_overlay,
    task_progress_notifications,
)


_UTC8 = timezone(timedelta(hours=8))


def _row(task_id: int, progress: int = 0, complete_flag: int = 0):
    return {
        "id": task_id,
        "progress": progress,
        "complete_flag": complete_flag,
        "expired_timestamp": 0,
    }


def _values(anchor: int):
    return {
        10503: {"timestamp": anchor},
        23009: {"total_exp": 47072},
        28001: {"assignment_list": [
            _row(6002, progress=1),
            _row(6004, progress=5),
            _row(6005),
            _row(6006),
            _row(100008, progress=490),
            _row(100014, progress=321),
            _row(81006, progress=654),
            _row(120002, progress=2),
        ]},
        28019: {"pt_list": [
            {"activity_pt_id": 1, "active_point": 0, "get_id_list": []},
            {"activity_pt_id": 3, "active_point": 0, "get_id_list": []},
        ]},
    }


def _settings(transactions=(), *, revision=1, marker="stable"):
    return {
        "revision": revision,
        "role_transactions": deepcopy(list(transactions)),
        "cache_context_marker": marker,
    }


def _transaction(kind: str, target_id: int, timestamp: int):
    return {
        "kind": kind,
        "target_id": target_id,
        "items": [],
        "timestamp": timestamp,
    }


def _claim_sequence(anchor: int):
    return [
        _transaction("task_reward", 6002, anchor + 1),
        _transaction("task_activity_reward", 10020, anchor + 2),
        _transaction("task_reward", 6004, anchor + 3),
        _transaction("task_activity_reward", 10040, anchor + 4),
    ]


def _snapshot(projector):
    return {
        "tasks": deepcopy(projector.tasks),
        "point1": deepcopy(projector.point1),
        "point3": deepcopy(projector.point3),
        "total_exp": projector.total_exp,
        "user_level": projector.user_level,
        "anchor": projector.anchor,
        "current_epoch": projector.current_epoch,
        "current_week_epoch": projector.current_week_epoch,
        "growth_own": deepcopy(projector._growth_own),
        "gear_providers": {
            key: deepcopy(value._provider)
            for key, value in projector._gear_projectors.items()
        },
        "station_experience": projector._station_experience,
    }


class _CountingCheckpoint(ReplayCheckpoint):
    def __init__(self):
        super().__init__()
        self.restore_offsets = []

    def restore(self, context, ledger, now):
        restored = super().restore(context, ledger, now)
        self.restore_offsets.append(None if restored is None else restored[1])
        return restored


class TaskReplayCheckpointTests(unittest.TestCase):
    def test_each_appended_claim_suffix_matches_full_replay(self):
        anchor = int(datetime(2026, 10, 19, 6, 0, tzinfo=_UTC8).timestamp())
        values = _values(anchor)
        ledger = _claim_sequence(anchor)
        checkpoint = _CountingCheckpoint()
        now = anchor + 100

        for length in range(1, len(ledger) + 1):
            settings = _settings(ledger[:length], revision=length)
            replayed = project_task_state(
                values, settings, now, checkpoint=checkpoint,
            )
            uncached = project_task_state(values, settings, now)
            self.assertEqual(_snapshot(replayed), _snapshot(uncached))
            self.assertEqual(
                checkpoint.restore_offsets[-1], None if length == 1 else length - 1,
            )

    def test_progress_notifications_reuse_the_same_checkpoint_for_both_ledgers(self):
        anchor = int(datetime(2026, 10, 19, 6, 0, tzinfo=_UTC8).timestamp())
        values = _values(anchor)
        purchase = {
            "kind": "station_shop_purchase",
            "target_id": 99000017,
            "items": [{"id": 2, "num": 1}],
            "timestamp": anchor + 1,
        }
        before_settings = _settings((), revision=3)
        after_settings = _settings([purchase], revision=4)
        checkpoint = _CountingCheckpoint()

        cached = task_progress_notifications(
            values, before_settings, after_settings, anchor + 2,
            checkpoint=checkpoint,
        )
        uncached = task_progress_notifications(
            values, before_settings, after_settings, anchor + 2,
        )

        self.assertEqual(cached, uncached)
        self.assertEqual(checkpoint.restore_offsets, [None, 0])

    def test_rewind_and_same_revision_divergence_miss_without_failed_candidate_pollution(self):
        anchor = int(datetime(2026, 10, 19, 6, 0, tzinfo=_UTC8).timestamp())
        values = _values(anchor)
        valid_ledger = _claim_sequence(anchor)[:2]
        settings = _settings(valid_ledger, revision=12)
        checkpoint = _CountingCheckpoint()

        initial = project_task_state(values, settings, anchor + 10, checkpoint=checkpoint)
        saved_entry = checkpoint._entry
        self.assertIsNotNone(saved_entry)

        divergent = [valid_ledger[0], _transaction("task_activity_reward", 10040, anchor + 2)]
        with self.assertRaisesRegex(ValueError, "activity-point-required"):
            project_task_state(
                values, _settings(divergent, revision=12), anchor + 10,
                checkpoint=checkpoint,
            )
        self.assertIs(checkpoint._entry, saved_entry)
        self.assertIsNone(checkpoint.restore_offsets[-1])

        persisted = project_task_state(values, settings, anchor + 10, checkpoint=checkpoint)
        uncached = project_task_state(values, settings, anchor + 10)
        self.assertEqual(_snapshot(persisted), _snapshot(uncached))
        self.assertEqual(checkpoint.restore_offsets[-1], len(valid_ledger))
        self.assertEqual(_snapshot(initial), _snapshot(persisted))

        rewound_settings = _settings(valid_ledger[:1], revision=12)
        rewound = project_task_state(
            values, rewound_settings, anchor + 10, checkpoint=checkpoint,
        )
        rewound_uncached = project_task_state(values, rewound_settings, anchor + 10)
        self.assertEqual(_snapshot(rewound), _snapshot(rewound_uncached))
        self.assertIsNone(checkpoint.restore_offsets[-1])

    def test_values_and_nonledger_settings_invalidate_but_revision_does_not(self):
        anchor = int(datetime(2026, 10, 19, 6, 0, tzinfo=_UTC8).timestamp())
        values = _values(anchor)
        checkpoint = _CountingCheckpoint()

        project_task_state(
            values, _settings((), revision=5, marker="one"), anchor + 10,
            checkpoint=checkpoint,
        )
        project_task_state(
            values, _settings((), revision=99, marker="one"), anchor + 10,
            checkpoint=checkpoint,
        )
        self.assertEqual(checkpoint.restore_offsets, [None, 0])

        project_task_state(
            values, _settings((), revision=99, marker="two"), anchor + 10,
            checkpoint=checkpoint,
        )
        self.assertIsNone(checkpoint.restore_offsets[-1])

        changed_values = deepcopy(values)
        next(row for row in changed_values[28001]["assignment_list"]
             if row["id"] == 6002)["progress"] = 0
        invalid_claim = [_transaction("task_reward", 6002, anchor + 1)]
        with self.assertRaisesRegex(ValueError, "progress-required"):
            project_task_state(
                changed_values, _settings(invalid_claim, revision=99, marker="two"),
                anchor + 10, checkpoint=checkpoint,
            )
        self.assertIsNone(checkpoint.restore_offsets[-1])
        with self.assertRaisesRegex(ValueError, "progress-required"):
            project_task_state(
                changed_values, _settings(invalid_claim, revision=99, marker="two"),
                anchor + 10,
            )

    def test_mail_ui_settings_reuse_checkpoint_while_story_settings_still_miss(self):
        anchor = int(datetime(2026, 10, 19, 6, 0, tzinfo=_UTC8).timestamp())
        values = _values(anchor)
        ledger = _claim_sequence(anchor)
        settings = _settings(ledger, revision=5, marker="stable")
        settings.update({
            "mail_reads": [101],
            "mail_collection": {},
            "story_completions": [720001],
        })
        checkpoint = _CountingCheckpoint()
        initial = project_task_state(values, settings, anchor + 100, checkpoint=checkpoint)

        changed_mail = deepcopy(settings)
        changed_mail["mail_reads"].append(102)
        changed_mail["mail_collection"] = {
            "103": {"collected": True, "collect_date": anchor + 10},
        }
        cached = project_task_state(
            values, changed_mail, anchor + 100, checkpoint=checkpoint,
        )
        cold = project_task_state(values, changed_mail, anchor + 100)
        self.assertEqual(_snapshot(cached), _snapshot(cold))
        self.assertEqual(checkpoint.restore_offsets, [None, len(ledger)])
        self.assertEqual(_snapshot(initial), _snapshot(cached))

        changed_story = deepcopy(changed_mail)
        changed_story["story_completions"] = []
        cached = project_task_state(
            values, changed_story, anchor + 100, checkpoint=checkpoint,
        )
        cold = project_task_state(values, changed_story, anchor + 100)
        self.assertEqual(_snapshot(cached), _snapshot(cold))
        self.assertIsNone(checkpoint.restore_offsets[-1])

    def test_clock_boundaries_and_rollback_restore_the_pre_advance_checkpoint(self):
        anchor = int(datetime(2026, 10, 25, 4, 0, tzinfo=_UTC8).timestamp())
        day_boundary = int(datetime(2026, 10, 25, 5, 0, tzinfo=_UTC8).timestamp())
        week_boundary = int(datetime(2026, 10, 26, 5, 0, tzinfo=_UTC8).timestamp())
        values = _values(anchor)
        values[28001]["assignment_list"] = [
            _row(6005, progress=1),
            _row(6006, progress=1),
            _row(100008, progress=123),
            _row(100014, progress=321),
            _row(81006, progress=654),
            _row(120002, progress=2),
        ]
        values[28019]["pt_list"] = [
            {"activity_pt_id": 1, "active_point": 20, "get_id_list": [20]},
            {"activity_pt_id": 3, "active_point": 100, "get_id_list": [100]},
        ]
        settings = _settings(())
        checkpoint = _CountingCheckpoint()

        initial = project_task_state(values, settings, anchor + 30, checkpoint=checkpoint)
        daily = project_task_state(values, settings, day_boundary + 30, checkpoint=checkpoint)
        daily_uncached = project_task_state(values, settings, day_boundary + 30)
        self.assertEqual(_snapshot(daily), _snapshot(daily_uncached))
        self.assertEqual(daily.tasks[6005]["progress"], 0)
        self.assertEqual(daily.tasks[100008]["progress"], 123)
        self.assertEqual(daily.point1["active_point"], 0)
        self.assertEqual(daily.point3["active_point"], 100)

        weekly = project_task_state(values, settings, week_boundary + 30, checkpoint=checkpoint)
        weekly_uncached = project_task_state(values, settings, week_boundary + 30)
        self.assertEqual(_snapshot(weekly), _snapshot(weekly_uncached))
        self.assertEqual(weekly.tasks[100008]["progress"], 0)
        self.assertEqual(weekly.tasks[100014]["progress"], 0)
        self.assertEqual(weekly.tasks[81006]["progress"], 0)
        self.assertEqual(weekly.point3["active_point"], 0)

        rolled_back = project_task_state(
            values, settings, day_boundary + 30, checkpoint=checkpoint,
        )
        rolled_back_uncached = project_task_state(values, settings, day_boundary + 30)
        self.assertEqual(_snapshot(rolled_back), _snapshot(rolled_back_uncached))
        self.assertEqual(rolled_back.tasks[100008]["progress"], 123)
        self.assertEqual(rolled_back.point3["active_point"], 100)
        self.assertEqual(checkpoint.restore_offsets, [None, 0, 0, 0])
        self.assertEqual(initial.tasks[100008]["progress"], 123)

    def test_default_now_bypasses_cache_and_new_checkpoint_starts_empty(self):
        anchor = int(datetime(2026, 10, 19, 6, 0, tzinfo=_UTC8).timestamp())
        values = _values(anchor)
        settings = _settings(())
        checkpoint = _CountingCheckpoint()

        project_task_state(values, settings, checkpoint=checkpoint)
        self.assertEqual(checkpoint.restore_offsets, [])
        self.assertIsNone(checkpoint._entry)

        first = project_task_state(values, settings, anchor + 1, checkpoint=checkpoint)
        new_plan_checkpoint = _CountingCheckpoint()
        new_plan = project_task_state(
            values, settings, anchor + 1, checkpoint=new_plan_checkpoint,
        )
        self.assertEqual(_snapshot(first), _snapshot(new_plan))
        self.assertEqual(new_plan_checkpoint.restore_offsets, [None])

    def test_ledger_bound_is_checked_before_checkpoint_lookup(self):
        anchor = int(datetime(2026, 10, 19, 6, 0, tzinfo=_UTC8).timestamp())
        values = _values(anchor)
        checkpoint = _CountingCheckpoint()
        settings = {"role_transactions": [{}] * 1025}

        with self.assertRaisesRegex(ValueError, "transaction-ledger"):
            project_task_state(
                values, settings, anchor + 10, checkpoint=checkpoint,
            )
        self.assertEqual(checkpoint.restore_offsets, [])
        self.assertIsNone(checkpoint._entry)

    def test_appended_gear_replay_does_not_mutate_frozen_provider_rows(self):
        anchor = int(datetime(2026, 10, 19, 6, 0, tzinfo=_UTC8).timestamp())
        values = {
            10503: {"timestamp": anchor},
            14009: {"hero_info_list": []},
            28001: {"assignment_list": [
                _row(100014, progress=25000), _row(81006, progress=60000),
            ]},
            13009: {"is_init": 0, "equip_list": [{
                "equip_id": 1,
                "prefab_id": 999999,
                "exp": 0,
                "hero_id": 0,
                "is_lock": False,
                "now_break_level": 0,
                "enchant_slot_list": [],
            }]},
        }
        lock = h07_equipment.make_transaction(
            13016, {"equip_id": 1, "is_lock": True}, anchor + 1,
        )
        unlock = h07_equipment.make_transaction(
            13016, {"equip_id": 1, "is_lock": False}, anchor + 2,
        )
        checkpoint = _CountingCheckpoint()
        prefix = _settings([lock], revision=8)
        project_task_state(values, prefix, anchor + 3, checkpoint=checkpoint)
        frozen_prefix = checkpoint._entry
        frozen_provider = frozen_prefix[3]["projector"]._gear_projectors[13009]._provider
        self.assertTrue(frozen_provider["equip_list"][0]["is_lock"])

        appended = _settings([lock, unlock], revision=9)
        cached = project_task_state(values, appended, anchor + 3, checkpoint=checkpoint)
        uncached = project_task_state(values, appended, anchor + 3)
        self.assertEqual(_snapshot(cached), _snapshot(uncached))
        self.assertFalse(cached._gear_projectors[13009]._provider["equip_list"][0]["is_lock"])
        self.assertTrue(frozen_provider["equip_list"][0]["is_lock"])
        self.assertEqual(checkpoint.restore_offsets, [None, 1])

    def test_render_overlay_replays_seed_values_but_writes_to_outgoing_values(self):
        anchor = int(datetime(2026, 10, 19, 6, 0, tzinfo=_UTC8).timestamp())
        projection_values = _values(anchor)
        outgoing_values = _values(anchor)
        transaction = _transaction("task_reward", 6002, anchor + 1)
        settings = _settings([transaction], revision=3)
        checkpoint = _CountingCheckpoint()

        render_task_overlay(
            outgoing_values, settings, anchor + 2,
            projection_values=projection_values, checkpoint=checkpoint,
        )

        projected = project_task_state(projection_values, settings, anchor + 2)
        self.assertEqual(
            outgoing_values[28001]["assignment_list"][0], projected.tasks[6002],
        )
        self.assertEqual(
            projection_values[28001]["assignment_list"][0]["complete_flag"], 0,
        )
        self.assertEqual(checkpoint.restore_offsets, [None])

    def test_shared_gear_preview_uses_detached_own_provider(self):
        anchor = int(datetime(2026, 10, 19, 6, 0, tzinfo=_UTC8).timestamp())
        own_seed = {"hero_info_list": [{"hero_base_info": {"id": 1084}}]}
        values = {
            10503: {"timestamp": anchor},
            14009: own_seed,
            28001: {"assignment_list": []},
            13009: {"equip_list": []},
        }

        class FakeModule:
            PROVIDER_COMMAND = 13009

            class Projector:
                def __init__(self, providers):
                    self._provider = providers[13009]

                def preview(self, transaction, own, providers, *, shared=False):
                    self_was_shared.append(shared)
                    own["preview_marker"] = True
                    return self, own, {}, {}

                preview_for_tasks = preview

        self_was_shared = []
        transaction = {
            "kind": "fake_gear",
            "target_id": 1,
            "items": [],
            "timestamp": anchor + 1,
        }
        projector = __import__(
            "v5_server.business.h07_task_rewards", fromlist=["TaskProjector"],
        ).TaskProjector(values)
        with patch("v5_server.business.h07_gear_rpc.module_for_kind", return_value=FakeModule), \
             patch("v5_server.business.h07_gear_rpc.replay_provider_values", side_effect=lambda v, _p: v), \
             patch("v5_server.business.h07_gear_rpc.accept_provider_updates"):
            projector.observe_transaction(transaction)

        self.assertEqual(self_was_shared, [True])
        self.assertNotIn("preview_marker", own_seed)
        self.assertTrue(projector._growth_own["preview_marker"])


if __name__ == "__main__":
    unittest.main()
