"""Pure tests for Osiris shared activity and task progress projection."""

from __future__ import annotations

import copy
import hashlib
import json
import unittest
from collections import Counter

from v5_server.business import h09_osiris as engine
from v5_server.business import h09_osiris_data as data
from v5_server.business import h09_osiris_shared_progress as shared


SAVE_ID = "12345678-1234-4234-8234-123456789abc"
NOW = 1_800_000_000
STOP = NOW + 60
PARENT = data.CONTRACT["parent_activity"]
UINT32_MAX = 0xFFFFFFFF


def _activity_provider(*, state: int = 1, start: int = NOW, stop: int = STOP) -> dict:
    return {
        "activity_list": [
            {
                "activity_id": PARENT,
                "state": state,
                "start_time": start,
                "stop_time": stop,
                "theme": 41,
            }
        ]
    }


def _state(
    *,
    origin: str = "fresh",
    stage_ids: tuple[int, ...] | list[int] = (),
    sandbox_points: dict[int, int] | None = None,
    mechanic_tasks: tuple[int, ...] | list[int] = (),
) -> dict:
    if origin == "fresh":
        state = engine.init(SAVE_ID, NOW, fresh=True)
    elif origin == "missing_legacy":
        state = engine.init(SAVE_ID, NOW)
    elif origin == "captured":
        selected = set(stage_ids)
        point_map = sandbox_points or {}
        pass_stages = []
        for stage_id in sorted(selected):
            stage = data.get_stage(stage_id)
            pass_stages.append(
                {
                    "stage_id": stage_id,
                    "pass_time": 10_000,
                    "point": point_map.get(stage_id, 0)
                    if stage["rank_activity"]
                    else 0,
                }
            )
        pass_chapters = [
            chapter_id
            for chapter_id in engine.LESSON_CHAPTER_IDS
            if all(stage_id in selected for stage_id in engine.CHAPTER_STAGE_MAP[chapter_id])
        ]
        normal_count = sum(stage_id in selected for stage_id in engine.NORMAL_STAGE_IDS)
        provider = {
            "pass_stages": pass_stages,
            "pass_chapters": pass_chapters,
        }
        point_provider = {
            "activity_id": engine.ACTIVITY_ID,
            "point": normal_count,
            "reward_list": [],
        }
        state = engine.init(
            SAVE_ID,
            NOW,
            provider=provider,
            point_provider=point_provider,
        )
    else:
        raise AssertionError(f"unknown fixture origin: {origin}")

    if mechanic_tasks:
        state["mechanic_tasks"] = sorted(mechanic_tasks)
    return engine.validate(state)


def _row(
    task_id: int,
    progress: int = 0,
    complete_flag: int = 0,
    expired_timestamp: int = 0,
) -> dict[str, int]:
    return {
        "id": task_id,
        "progress": progress,
        "complete_flag": complete_flag,
        "expired_timestamp": expired_timestamp,
    }


def _by_id(rows: list[dict[str, int]]) -> dict[int, dict[str, int]]:
    return {row["id"]: row for row in rows}


class OsirisSharedProgressTests(unittest.TestCase):
    def test_catalog_and_canonical_rules_binding(self) -> None:
        self.assertEqual(shared.OSIRIS_TASK_IDS, frozenset(data.TASKS))
        self.assertEqual(shared.LIMITED_TASK_IDS, frozenset(data.CONTRACT["limited_tasks"]))
        self.assertEqual(shared.RESIDENT_TASK_IDS, frozenset((60505, 60506, 60507, 60508)))
        self.assertEqual(len(shared.OSIRIS_TASK_IDS), 29)
        self.assertEqual(len(shared.LIMITED_TASK_IDS), 25)
        self.assertEqual(len(shared.RESIDENT_TASK_IDS), 4)
        self.assertEqual(len(shared._BASE_TASK_IDS), 23)
        self.assertEqual(len(shared._META_TASK_IDS), 6)
        self.assertEqual(shared.PARENT_ACTIVITY_ID, 331001)
        self.assertEqual(shared.RULES_DOCUMENT["data_sha256"], data.DATA_SHA)
        self.assertEqual(
            shared.RULES_DOCUMENT["engine_rules_sha256"], engine.RULES_SHA256
        )

        conditions = Counter(
            data.get_task(task_id)["condition"] for task_id in shared.OSIRIS_TASK_IDS
        )
        self.assertEqual(
            conditions,
            Counter(
                {
                    340001: 11,
                    340002: 6,
                    340004: 1,
                    340005: 1,
                    340006: 1,
                    340007: 1,
                    340008: 1,
                    340009: 1,
                    501: 6,
                }
            ),
        )
        # These limited tasks belong to this family by ID despite their native activity IDs.
        self.assertEqual(data.get_task(150395)["activity_id"], 332001)
        self.assertEqual(data.get_task(150396)["activity_id"], 332001)
        self.assertEqual(data.get_task(40108001)["activity_id"], 330049)
        self.assertTrue({150395, 150396, 40108001} <= shared.LIMITED_TASK_IDS)

        canonical = json.dumps(
            shared.RULES_DOCUMENT,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("ascii")
        self.assertEqual(shared.RULES_SHA256, hashlib.sha256(canonical).hexdigest())

    def test_limited_context_parent_window_and_unrelated_rows(self) -> None:
        self.assertTrue(shared.limited_context(_activity_provider(), NOW))
        self.assertFalse(shared.limited_context(_activity_provider(start=NOW + 1), NOW))
        self.assertTrue(
            shared.limited_context(_activity_provider(start=NOW + 1), NOW + 1)
        )
        self.assertTrue(shared.limited_context(_activity_provider(stop=NOW + 1), NOW))
        self.assertFalse(shared.limited_context(_activity_provider(stop=NOW), NOW))
        self.assertFalse(shared.limited_context(_activity_provider(state=0), NOW))
        self.assertFalse(shared.limited_context({"activity_list": []}, NOW))

        unrelated = {
            "activity_list": [
                _activity_provider()["activity_list"][0],
                {"activity_id": 330049, "state": "ignored", "start_time": True},
            ]
        }
        self.assertTrue(shared.limited_context(unrelated, NOW))

        duplicate = _activity_provider()
        duplicate["activity_list"].append(
            copy.deepcopy(duplicate["activity_list"][0])
        )
        with self.assertRaises(ValueError):
            shared.limited_context(duplicate, NOW)

    def test_limited_context_strict_types_and_parent_boundary_validation(self) -> None:
        for bad_now in (True, -1, UINT32_MAX + 1, "1800000000"):
            with self.subTest(bad_now=bad_now), self.assertRaises(ValueError):
                shared.limited_context(_activity_provider(), bad_now)

        for bad_provider in (
            None,
            [],
            {},
            {"activity_list": ()},
            {"activity_list": [None]},
            {"activity_list": [{"activity_id": True}]},
        ):
            with self.subTest(bad_provider=bad_provider), self.assertRaises(ValueError):
                shared.limited_context(bad_provider, NOW)

        for field, bad_value in (
            ("state", True),
            ("start_time", True),
            ("stop_time", True),
            ("start_time", UINT32_MAX + 1),
            ("stop_time", -1),
        ):
            provider = _activity_provider()
            provider["activity_list"][0][field] = bad_value
            with self.subTest(field=field, bad_value=bad_value), self.assertRaises(ValueError):
                shared.limited_context(provider, NOW)

    def test_projects_stage_score_and_mechanic_conditions_from_distinct_facts(self) -> None:
        state = _state(
            origin="captured",
            stage_ids=(5260133, 5260134, 5260124),
            sandbox_points={5260134: 899999, 5260124: 900000},
            mechanic_tasks=(40103017,),
        )
        task_ids = (40103005, 40103006, 40103011, 40103012, 40103017, 40103018)
        rows = [_row(task_id) for task_id in task_ids]
        projected = _by_id(
            shared.project_tasks(
                state, rows, NOW, limited=True, limited_stop_time=STOP
            )
        )

        self.assertEqual(projected[40103005]["progress"], 1)
        self.assertEqual(projected[40103006]["progress"], 0)
        self.assertEqual(projected[40103011]["progress"], 0)
        self.assertEqual(projected[40103012]["progress"], 1)
        self.assertEqual(projected[40103017]["progress"], 1)
        self.assertEqual(projected[40103018]["progress"], 0)

    def test_meta_runs_after_base_projection_and_uses_native_target_sets(self) -> None:
        stage_ids = tuple(sorted(data.NATIVE_STAGES))
        sandbox_points = {
            stage_id: 900000
            for stage_id in stage_ids
            if data.get_stage(stage_id)["rank_activity"] == 1
        }
        state = _state(
            origin="captured",
            stage_ids=stage_ids,
            sandbox_points=sandbox_points,
        )
        rows = [_row(task_id) for task_id in sorted(shared.OSIRIS_TASK_IDS)]
        result = shared.project_tasks(
            state, rows, NOW, limited=True, limited_stop_time=STOP
        )
        by_id = _by_id(result)

        for task_id in (40103005, 40103006, 40103007, 40103008, 40103009, 40103010):
            self.assertEqual(by_id[task_id]["progress"], 1)
        for task_id in range(40103011, 40103017):
            self.assertEqual(by_id[task_id]["progress"], 1)
        for task_id in range(40103017, 40103023):
            self.assertEqual(by_id[task_id]["progress"], 0)

        # All six meta rows count only their native configured subset, whose twelve
        # stage/score rows are ready in this state; no mechanic task is inferred.
        self.assertEqual(
            [by_id[task_id]["progress"] for task_id in (40103001, 40103002, 40103003, 40103004)],
            [4, 8, 12, 12],
        )
        self.assertEqual(by_id[150395]["progress"], 6)
        self.assertEqual(by_id[150396]["progress"], 12)

        with_mechanics = _state(
            origin="captured",
            stage_ids=stage_ids,
            sandbox_points=sandbox_points,
            mechanic_tasks=tuple(range(40103017, 40103023)),
        )
        projected_all = _by_id(
            shared.project_tasks(
                with_mechanics, rows, NOW, limited=True, limited_stop_time=STOP
            )
        )
        self.assertTrue(
            all(projected_all[task_id]["progress"] == 1 for task_id in range(40103017, 40103023))
        )
        self.assertEqual(projected_all[40103004]["progress"], 18)
        self.assertEqual(projected_all[150396]["progress"], 18)

    def test_meta_counts_claimed_rows_and_does_not_count_missing_candidates(self) -> None:
        meta_id = 40103001
        targets = data.get_task(meta_id)["additional_parameter"]
        self.assertEqual(len(targets), 18)
        rows = [
            _row(targets[0], progress=1),
            _row(targets[1], progress=1),
            _row(targets[2], progress=0, complete_flag=1),
            _row(meta_id),
        ]
        state = _state(origin="captured")
        result = _by_id(
            shared.project_tasks(
                state, rows, NOW, limited=True, limited_stop_time=STOP
            )
        )
        self.assertEqual(result[meta_id]["progress"], 3)
        self.assertEqual(result[targets[2]]["complete_flag"], 1)
        self.assertNotIn(targets[3], result)

    def test_over_need_legacy_progress_is_monotonic_and_derived_meta_saturates(self) -> None:
        stage_ids = tuple(sorted(data.NATIVE_STAGES))
        sandbox_points = {
            stage_id: 900000
            for stage_id in stage_ids
            if data.get_stage(stage_id)["rank_activity"] == 1
        }
        mechanic_ids = tuple(range(40103017, 40103023))
        state = _state(
            origin="captured",
            stage_ids=stage_ids,
            sandbox_points=sandbox_points,
            mechanic_tasks=mechanic_ids,
        )
        meta_id = 40103001
        targets = data.get_task(meta_id)["additional_parameter"]
        rows = [
            _row(task_id, progress=7 if task_id == 40103005 else 1)
            for task_id in targets
        ]
        rows.append(_row(meta_id, progress=2))

        projected = _by_id(
            shared.project_tasks(
                state, rows, NOW, limited=True, limited_stop_time=STOP
            )
        )
        self.assertEqual(projected[40103005]["progress"], 7)
        self.assertEqual(projected[meta_id]["progress"], 4)

    def test_fresh_creation_obeys_origin_gate_parent_gate_and_level_30_residents(self) -> None:
        fresh_state = _state(origin="fresh")
        at_level_29 = shared.project_tasks(
            fresh_state,
            [],
            NOW,
            fresh=True,
            limited=False,
            user_level=29,
        )
        self.assertEqual(at_level_29, [])

        resident_rows = shared.project_tasks(
            fresh_state,
            [],
            NOW,
            fresh=True,
            limited=False,
            user_level=30,
        )
        self.assertEqual(
            [row["id"] for row in resident_rows], sorted(shared.RESIDENT_TASK_IDS)
        )
        self.assertTrue(all(row["expired_timestamp"] == 0 for row in resident_rows))

        active_level_1 = shared.project_tasks(
            fresh_state,
            [],
            NOW,
            fresh=True,
            limited=True,
            limited_stop_time=STOP,
            user_level=1,
        )
        self.assertEqual([row["id"] for row in active_level_1], sorted(shared.LIMITED_TASK_IDS))
        self.assertTrue(all(row["expired_timestamp"] == STOP for row in active_level_1))
        self.assertTrue(shared.RESIDENT_TASK_IDS.isdisjoint(row["id"] for row in active_level_1))

        active_level_30 = shared.project_tasks(
            fresh_state,
            [],
            NOW,
            fresh=True,
            limited=True,
            limited_stop_time=STOP,
            user_level=30,
        )
        self.assertEqual(
            [row["id"] for row in active_level_30], sorted(shared.OSIRIS_TASK_IDS)
        )
        self.assertEqual(
            {row["id"]: row["expired_timestamp"] for row in active_level_30},
            {
                **{task_id: STOP for task_id in shared.LIMITED_TASK_IDS},
                **{task_id: 0 for task_id in shared.RESIDENT_TASK_IDS},
            },
        )

        for origin in ("captured", "missing_legacy"):
            state = _state(origin=origin)
            self.assertEqual(
                shared.project_tasks(
                    state,
                    [],
                    NOW,
                    fresh=False,
                    limited=True,
                    limited_stop_time=STOP,
                ),
                [],
            )
            with self.subTest(origin=origin), self.assertRaises(ValueError):
                shared.project_tasks(
                    state,
                    [],
                    NOW,
                    fresh=True,
                    limited=True,
                    limited_stop_time=STOP,
                )

    def test_resident_tasks_advance_without_parent_gate(self) -> None:
        state = _state(origin="captured", stage_ids=(5260133,))
        row = _row(60505, expired_timestamp=0)
        projected = shared.project_tasks(state, [row], NOW, limited=False)
        self.assertEqual(projected, [_row(60505, progress=1)])

    def test_inactive_cross_activity_rows_are_returned_unchanged(self) -> None:
        state = _state(origin="captured", stage_ids=(5260133,))
        rows = [
            _row(40103005, expired_timestamp=STOP),
            _row(150395, progress=2, expired_timestamp=STOP),
            _row(150396, complete_flag=1, expired_timestamp=STOP),
            _row(40108001, expired_timestamp=STOP),
        ]
        before = copy.deepcopy(rows)
        projected = shared.project_tasks(state, rows, NOW, limited=False)
        self.assertEqual(projected, sorted(before, key=lambda row: row["id"]))
        self.assertEqual(rows, before)
        self.assertEqual([row["id"] for row in projected], sorted(row["id"] for row in rows))

        # The helper returns rows for an outer router; it does not hide them itself.
        self.assertEqual(len(projected), 4)

    def test_completed_expired_and_active_rows_keep_flags_and_expiry(self) -> None:
        state = _state(origin="captured", stage_ids=(5260133, 5260123, 5260113))
        rows = [
            _row(40103005, expired_timestamp=NOW),
            _row(40103006, complete_flag=1, expired_timestamp=STOP),
            _row(40103007, progress=0, expired_timestamp=STOP),
        ]
        projected = _by_id(
            shared.project_tasks(
                state, rows, NOW, limited=True, limited_stop_time=STOP
            )
        )
        self.assertEqual(projected[40103005], _row(40103005, expired_timestamp=NOW))
        self.assertEqual(
            projected[40103006], _row(40103006, complete_flag=1, expired_timestamp=STOP)
        )
        self.assertEqual(projected[40103007], _row(40103007, progress=1, expired_timestamp=STOP))

    def test_projection_is_detached_and_does_not_mutate_state_or_rows(self) -> None:
        state = _state(origin="captured", stage_ids=(5260133,))
        rows = [_row(40103005)]
        state_before = copy.deepcopy(state)
        rows_before = copy.deepcopy(rows)
        result = shared.project_tasks(
            state, rows, NOW, limited=True, limited_stop_time=STOP
        )
        self.assertEqual(state, state_before)
        self.assertEqual(rows, rows_before)
        self.assertIsNot(result[0], rows[0])
        result[0]["progress"] = 99
        self.assertEqual(rows, rows_before)

    def test_task_row_contract_rejects_malformed_and_duplicate_rows(self) -> None:
        state = _state(origin="captured")
        task_id = 40103005
        invalid_rows = (
            None,
            {},
            [{**_row(task_id), "unexpected": 1}],
            [{"id": task_id, "progress": 0, "complete_flag": 0}],
            [_row(987654321)],
            [_row(True)],
            [_row(task_id, progress=True)],
            [_row(task_id, progress=-1)],
            [_row(task_id, progress=UINT32_MAX + 1)],
            [_row(task_id, complete_flag=True)],
            [_row(task_id, complete_flag=2)],
            [_row(task_id, expired_timestamp=True)],
            [_row(task_id, expired_timestamp=UINT32_MAX + 1)],
            [_row(task_id), _row(task_id)],
        )
        for rows in invalid_rows:
            with self.subTest(rows=rows), self.assertRaises((ValueError, TypeError)):
                shared.project_tasks(state, rows, NOW)

    def test_project_arguments_and_state_validation_are_strict(self) -> None:
        state = _state(origin="fresh")
        for bad_value in (0, 1, "true"):
            with self.subTest(fresh=bad_value), self.assertRaises(ValueError):
                shared.project_tasks(state, [], NOW, fresh=bad_value)
            with self.subTest(limited=bad_value), self.assertRaises(ValueError):
                shared.project_tasks(state, [], NOW, limited=bad_value)
        for bad_level in (True, 0, 101, "30"):
            with self.subTest(user_level=bad_level), self.assertRaises(ValueError):
                shared.project_tasks(state, [], NOW, user_level=bad_level)
        for bad_now in (True, -1, UINT32_MAX + 1):
            with self.subTest(now=bad_now), self.assertRaises(ValueError):
                shared.project_tasks(state, [], bad_now)
        for bad_stop in (True, -1, UINT32_MAX + 1, NOW):
            with self.subTest(stop=bad_stop), self.assertRaises(ValueError):
                shared.project_tasks(
                    state,
                    [],
                    NOW,
                    fresh=True,
                    limited=True,
                    limited_stop_time=bad_stop,
                    user_level=30,
                )
        with self.assertRaises(ValueError):
            shared.project_tasks(None, [], NOW)


if __name__ == "__main__":
    unittest.main()
