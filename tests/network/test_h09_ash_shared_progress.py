"""Pure helper tests for Ash shared activity and task projection."""

from __future__ import annotations

import ast
import copy
import hashlib
import inspect
import json
import random
import sqlite3
import time
import unittest
from unittest import mock

from v5_server.business import h09_ash as engine
from v5_server.business import h09_ash_data as data
from v5_server.business import h09_ash_shared_progress as shared


SAVE_ID = "12345678-1234-4234-8234-123456789abc"
NOW = 1_800_000_000
STOP = NOW + 60
PARENT = data.CONTRACT["parent_activity"]
UINT32_MAX = 0xFFFFFFFF
INT32_MAX = 0x7FFFFFFF


def _provider(*, state: int = 1, start: int = NOW, stop: int = STOP) -> dict:
    return {
        "activity_list": [
            {
                "activity_id": PARENT,
                "state": state,
                "start_time": start,
                "stop_time": stop,
                "theme": 36,
                "template": 1,
            }
        ]
    }


def _state(*, origin: str = "fresh", flower_point: int | None = None) -> dict:
    if origin == "fresh":
        state = engine.initial(SAVE_ID, NOW, fresh=True)
    elif origin == "captured":
        state = engine.initial(SAVE_ID, NOW, provider={"pass_stages": []})
    else:
        state = engine.initial(SAVE_ID, NOW)
    stages = {
        str(stage_id): {"point": 0}
        for stage_id in sorted(engine.NORMAL_STAGE_IDS)
    }
    if flower_point is not None:
        stages[str(engine.FLOWER_STAGE_ID)] = {"point": flower_point}
    state["stages"] = stages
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


class AshSharedProgressTests(unittest.TestCase):
    def test_rules_document_hashes_engine_and_frozen_data(self) -> None:
        self.assertEqual(shared.RULES_DOCUMENT["data_sha256"], data.DATA_SHA256)
        self.assertEqual(
            shared.RULES_DOCUMENT["engine_rules_sha256"], engine.RULES_SHA256
        )
        canonical = json.dumps(
            shared.RULES_DOCUMENT,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("utf-8")
        self.assertEqual(shared.RULES_SHA256, hashlib.sha256(canonical).hexdigest())
        self.assertEqual(len(shared.RESIDENT_TASK_IDS), 4)
        self.assertEqual(len(shared.LIMITED_TASK_IDS), 24)

    def test_limited_context_uses_unique_parent_and_half_open_window(self) -> None:
        provider = _provider(start=100, stop=200)
        self.assertTrue(shared.limited_context(provider, 100))
        self.assertTrue(shared.limited_context(provider, 199))
        self.assertFalse(shared.limited_context(provider, 200))
        self.assertFalse(shared.limited_context(_provider(state=0), NOW))
        self.assertFalse(shared.limited_context({"activity_list": []}, NOW))

        unrelated = {
            "activity_id": 123456,
            "state": True,
            "start_time": "not parsed",
            "stop_time": -1,
        }
        mixed = {"activity_list": [unrelated, *_provider()["activity_list"]]}
        self.assertTrue(shared.limited_context(mixed, NOW))

    def test_limited_context_rejects_duplicate_parent_wrong_types_and_bad_times(self) -> None:
        duplicate = _provider()
        duplicate["activity_list"].append(copy.deepcopy(duplicate["activity_list"][0]))
        bad_id = _provider()
        bad_id["activity_list"][0]["activity_id"] = str(PARENT)
        bad_state = _provider()
        bad_state["activity_list"][0]["state"] = True
        bad_start = _provider()
        bad_start["activity_list"][0]["start_time"] = False
        bad_stop = _provider()
        bad_stop["activity_list"][0]["stop_time"] = UINT32_MAX + 1

        for provider in (duplicate, bad_id, bad_state, bad_start, bad_stop):
            with self.subTest(provider=provider), self.assertRaises(ValueError):
                shared.limited_context(provider, NOW)
        for invalid_now in (True, -1, UINT32_MAX + 1):
            with self.subTest(now=invalid_now), self.assertRaises(ValueError):
                shared.limited_context(_provider(), invalid_now)
        for provider in (None, {}, {"activity_list": ()}, {"activity_list": [None]}):
            with self.subTest(provider=provider), self.assertRaises(ValueError):
                shared.limited_context(provider, NOW)

    def test_visible_rows_filters_only_limited_ash_rows_and_detaches(self) -> None:
        rows = [
            {"id": 60517, "nested": {"x": [1]}},
            {"task_id": 40401001, "nested": {"x": [2]}},
            {"id": 900001, "nested": {"x": [3]}},
            {"id": "not-a-task-id", "nested": {"x": [4]}},
        ]
        before = copy.deepcopy(rows)
        closed = shared.visible_rows(rows, {"activity_list": []}, NOW)
        self.assertEqual([row.get("id", row.get("task_id")) for row in closed],
                         [60517, 900001, "not-a-task-id"])
        self.assertEqual(rows, before)
        closed[0]["nested"]["x"].append(99)
        self.assertEqual(rows, before)

        active = shared.visible_rows(rows, _provider(), NOW)
        self.assertEqual(active, before)
        active[1]["nested"]["x"].append(88)
        self.assertEqual(rows, before)

    def test_claimable_is_scoped_to_ash_task_ids_and_limited_window(self) -> None:
        self.assertTrue(shared.claimable(60517, {"activity_list": []}, NOW))
        self.assertTrue(shared.claimable(40401001, _provider(), NOW))
        self.assertFalse(shared.claimable(40401001, {"activity_list": []}, NOW))
        self.assertFalse(shared.claimable(900001, _provider(), NOW))
        for invalid in (True, "60517", 60517.0):
            with self.subTest(task_id=invalid), self.assertRaises(ValueError):
                shared.claimable(invalid, _provider(), NOW)

    def test_film_thresholds_derive_resident_progress_monotonically(self) -> None:
        state = _state()
        input_rows = [_row(task_id) for task_id in sorted(shared.RESIDENT_TASK_IDS)]
        expected = {
            15: [15, 15, 15, 15],
            30: [15, 30, 30, 30],
            45: [15, 30, 45, 45],
            60: [15, 30, 45, 60],
        }
        for balance, progress in expected.items():
            with self.subTest(film=balance):
                projected = shared.project_tasks(
                    state, balance, input_rows, NOW, user_level=30
                )
                self.assertEqual([row["progress"] for row in projected], progress)

    def test_native_stage_and_flower_conditions_use_actual_state(self) -> None:
        stage_tasks = [_row(task_id) for task_id in range(40401001, 40401007)]
        low_flower_tasks = [_row(40401017), _row(40401018)]

        full = shared.project_tasks(
            _state(flower_point=2000),
            0,
            [*stage_tasks, *low_flower_tasks],
            NOW,
            limited=True,
            limited_stop_time=STOP,
        )
        by_id = _by_id(full)
        self.assertTrue(all(by_id[task_id]["progress"] == 1
                            for task_id in range(40401001, 40401007)))
        self.assertEqual(by_id[40401017]["progress"], 1)
        self.assertEqual(by_id[40401018]["progress"], 0)

        high = shared.project_tasks(
            _state(flower_point=4000),
            0,
            low_flower_tasks,
            NOW,
            limited=True,
            limited_stop_time=STOP,
        )
        self.assertEqual([row["progress"] for row in high], [1, 1])

        no_clears = engine.initial(SAVE_ID, NOW, fresh=True)
        no_clear_rows = shared.project_tasks(
            no_clears,
            0,
            stage_tasks,
            NOW,
            limited=True,
            limited_stop_time=STOP,
        )
        self.assertTrue(all(row["progress"] == 0 for row in no_clear_rows))

    def test_same_batch_projects_all_18_base_rows_before_six_meta_rows(self) -> None:
        result = shared.project_tasks(
            _state(flower_point=4000),
            100,
            [],
            NOW,
            fresh=True,
            limited=True,
            user_level=30,
            limited_stop_time=STOP,
        )
        by_id = _by_id(result)
        self.assertEqual(len(result), 28)
        self.assertEqual(set(by_id), set(data.TASKS))
        self.assertTrue(all(by_id[task_id]["progress"] == data.get_task(task_id)["need"]
                            for task_id in range(40401001, 40401019)))
        self.assertEqual(
            [by_id[task_id]["progress"] for task_id in range(40401019, 40401025)],
            [3, 6, 9, 12, 15, 18],
        )
        self.assertTrue(all(by_id[task_id]["expired_timestamp"] == STOP
                            for task_id in sorted(shared.LIMITED_TASK_IDS)))
        self.assertTrue(all(by_id[task_id]["expired_timestamp"] == 0
                            for task_id in sorted(shared.RESIDENT_TASK_IDS)))

    def test_fresh_creation_uses_native_level_ranges_and_closed_limited_mode(self) -> None:
        state = _state()
        at_29 = shared.project_tasks(
            state, 0, [], NOW, fresh=True, limited=True, user_level=29,
            limited_stop_time=STOP,
        )
        self.assertEqual({row["id"] for row in at_29}, set(shared.LIMITED_TASK_IDS))

        at_30 = shared.project_tasks(
            state, 0, [], NOW, fresh=True, limited=True, user_level=30,
            limited_stop_time=STOP,
        )
        self.assertEqual({row["id"] for row in at_30}, set(data.TASKS))

        at_100 = shared.project_tasks(
            state, 0, [], NOW, fresh=True, limited=True, user_level=100,
            limited_stop_time=STOP,
        )
        self.assertEqual({row["id"] for row in at_100}, set(data.TASKS))

        closed_fresh = shared.project_tasks(
            state, 0, [], NOW, fresh=True, limited=False, user_level=30
        )
        self.assertEqual({row["id"] for row in closed_fresh},
                         set(shared.RESIDENT_TASK_IDS))
        old_limited = _row(40401001, progress=2, expired_timestamp=STOP)
        closed_existing = shared.project_tasks(
            state, 100, [old_limited], NOW, limited=False, user_level=30
        )
        self.assertEqual(closed_existing, [old_limited])

    def test_nonfresh_preserves_claimed_expired_and_missing_legacy_rows(self) -> None:
        state = _state(origin="captured")
        rows = [
            _row(60517, progress=4, complete_flag=1),
            _row(60518, progress=10),
            _row(60519, progress=0, expired_timestamp=NOW),
        ]
        before = copy.deepcopy(rows)
        projected = shared.project_tasks(state, 60, rows, NOW, user_level=100)
        self.assertEqual(projected, [
            _row(60517, progress=4, complete_flag=1),
            _row(60518, progress=30),
            _row(60519, progress=0, expired_timestamp=NOW),
        ])
        self.assertEqual(rows, before)
        self.assertEqual({row["id"] for row in projected}, {60517, 60518, 60519})

        missing_legacy = _state(origin="missing_legacy", flower_point=4000)
        only_meta = [_row(40401019)]
        missing_projection = shared.project_tasks(
            missing_legacy,
            100,
            only_meta,
            NOW,
            limited=True,
            limited_stop_time=STOP,
        )
        self.assertEqual(missing_projection, only_meta)

        complete_child = _row(40401001, complete_flag=1)
        sparse_meta = shared.project_tasks(
            _state(origin="captured", flower_point=4000),
            100,
            [complete_child, _row(40401019)],
            NOW,
            limited=True,
            limited_stop_time=STOP,
        )
        self.assertEqual(_by_id(sparse_meta)[40401019]["progress"], 1)

    def test_project_rows_are_sorted_detached_and_strictly_validated(self) -> None:
        state = _state()
        rows = [_row(60520, progress=2), _row(60517, progress=1)]
        state_before, rows_before = copy.deepcopy(state), copy.deepcopy(rows)
        projected = shared.project_tasks(state, 15, rows, NOW)
        self.assertEqual([row["id"] for row in projected], [60517, 60520])
        projected[0]["progress"] = 999
        self.assertEqual(state, state_before)
        self.assertEqual(rows, rows_before)

        invalid_rows = [
            [_row(True)],
            [_row(60517, progress=True)],
            [_row(60517, complete_flag=True)],
            [_row(60517, complete_flag=2)],
            [_row(60517, expired_timestamp=UINT32_MAX + 1)],
            [_row(900001)],
            [_row(60517), _row(60517)],
            [{**_row(60517), "extra": 1}],
        ]
        for value in invalid_rows:
            with self.subTest(rows=value), self.assertRaises(ValueError):
                shared.project_tasks(state, 15, value, NOW)

    def test_project_inputs_reject_boolean_and_overflow_values(self) -> None:
        state = _state()
        rows = []
        for film in (True, -1, INT32_MAX + 1):
            with self.subTest(film=film), self.assertRaises(ValueError):
                shared.project_tasks(state, film, rows, NOW)
        for kwargs in (
            {"fresh": 1},
            {"limited": 1},
            {"user_level": True},
            {"user_level": 0},
            {"user_level": 101},
            {"now": True},
            {"now": UINT32_MAX + 1},
        ):
            inputs = {"state": state, "film": 0, "rows": rows, "now": NOW}
            inputs.update(kwargs)
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                shared.project_tasks(**inputs)
        for stop in (0, NOW, True, UINT32_MAX + 1):
            with self.subTest(stop=stop), self.assertRaises(ValueError):
                shared.project_tasks(
                    state, 0, rows, NOW, limited=True, limited_stop_time=stop
                )

        with self.assertRaises(ValueError):
            shared.project_tasks(_state(origin="captured"), 0, [], NOW, fresh=True)

    def test_module_is_pure_and_uses_no_sql_rng_clock_or_file_io(self) -> None:
        source = inspect.getsource(shared)
        tree = ast.parse(source)
        imported_modules: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported_modules.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported_modules.add(node.module.split(".")[0])
        self.assertTrue(
            imported_modules.isdisjoint(
                {"sqlite3", "random", "time", "datetime", "os", "pathlib", "io", "socket", "urllib"}
            )
        )
        for forbidden in ("open(", ".execute(", "sqlite3", "random.", "time."):
            self.assertNotIn(forbidden, source)

        state = _state(flower_point=4000)
        with (
            mock.patch("builtins.open", side_effect=AssertionError("file IO")),
            mock.patch.object(sqlite3, "connect", side_effect=AssertionError("SQL")),
            mock.patch.object(random, "random", side_effect=AssertionError("RNG")),
            mock.patch.object(random, "randint", side_effect=AssertionError("RNG")),
            mock.patch.object(time, "time", side_effect=AssertionError("clock")),
        ):
            self.assertTrue(shared.limited_context(_provider(), NOW))
            self.assertTrue(shared.claimable(40401001, _provider(), NOW))
            self.assertEqual(
                len(shared.project_tasks(
                    state,
                    100,
                    [],
                    NOW,
                    fresh=True,
                    limited=True,
                    user_level=30,
                    limited_stop_time=STOP,
                )),
                28,
            )


if __name__ == "__main__":
    unittest.main()
