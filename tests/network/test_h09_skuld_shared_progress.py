"""Pure helper tests for Skuld shared activity and task progress projection."""

from __future__ import annotations

import copy
import hashlib
import json
import unittest

from v5_server.business import h09_skuld as engine
from v5_server.business import h09_skuld_data as data
from v5_server.business import h09_skuld_shared_progress as shared


SAVE_ID = "12345678-1234-4234-8234-123456789abc"
NOW = 1_800_000_000
STOP = NOW + 60
PARENT = data.CONTRACT["parent_activity"]
UINT32_MAX = 0xFFFFFFFF


def _provider(*, state: int = 1, start: int = NOW, stop: int = STOP) -> dict:
    return {
        "activity_list": [
            {
                "activity_id": PARENT,
                "state": state,
                "start_time": start,
                "stop_time": stop,
                "theme": 36,
            }
        ]
    }


def _state(*, origin: str = "fresh", missions: list[int] | None = None) -> dict:
    if origin == "fresh":
        return engine.init(SAVE_ID, NOW, fresh=True)
    if origin == "captured":
        provider = {
            "activity_id": engine.ACTIVITY_ID,
            "mission_list": [
                {"id": node_id, "times": 1} for node_id in (missions or [])
            ],
        }
        return engine.init(SAVE_ID, NOW, provider=provider)
    if origin == "missing_legacy":
        return engine.init(SAVE_ID, NOW)
    raise AssertionError(f"unknown fixture origin: {origin}")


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


def _task_nodes(task_ids: tuple[int, ...] | list[int]) -> list[int]:
    return [data.get_task(task_id)["additional_parameter"][0] for task_id in task_ids]


class SkuldSharedProgressTests(unittest.TestCase):
    def test_catalog_and_canonical_rules_binding(self) -> None:
        self.assertEqual(shared.SKULD_TASK_IDS, frozenset(data.TASKS))
        self.assertEqual(shared.LIMITED_TASK_IDS, frozenset(data.CONTRACT["limited_tasks"]))
        self.assertEqual(len(shared.LIMITED_TASK_IDS), 25)
        self.assertEqual(shared.RESIDENT_TASK_IDS, frozenset())
        self.assertEqual(len(shared._BASE_TASK_IDS), 21)
        self.assertEqual(len(shared._META_TASK_IDS), 4)
        self.assertEqual(shared.PARENT_ACTIVITY_ID, 321001)
        self.assertEqual(shared.RULES_DOCUMENT["data_sha256"], data.DATA_SHA)
        self.assertEqual(shared.RULES_DOCUMENT["engine_rules_sha256"], engine.RULES_SHA256)
        canonical = json.dumps(
            shared.RULES_DOCUMENT,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("utf-8")
        self.assertEqual(shared.RULES_SHA256, hashlib.sha256(canonical).hexdigest())

        # This task belongs to the limited ID set despite its distinct native activity_id.
        task = data.get_task(40005003)
        self.assertEqual(task["activity_id"], 320048)
        self.assertNotIn(task["activity_id"], data.CONTRACT["limited_activities"])
        self.assertIn(40005003, shared.LIMITED_TASK_IDS)

    def test_limited_context_parent_boundaries_and_unrelated_fields(self) -> None:
        self.assertTrue(shared.limited_context(_provider(), NOW))
        self.assertTrue(shared.limited_context(_provider(start=NOW + 1), NOW + 1))
        self.assertFalse(shared.limited_context(_provider(start=NOW + 1), NOW))
        self.assertFalse(shared.limited_context(_provider(stop=NOW), NOW))
        self.assertFalse(shared.limited_context(_provider(state=0), NOW))
        self.assertFalse(shared.limited_context({"activity_list": []}, NOW))

        unrelated = {
            "activity_list": [
                _provider()["activity_list"][0],
                {"activity_id": 320048, "state": "ignored", "start_time": True},
            ]
        }
        self.assertTrue(shared.limited_context(unrelated, NOW))

        duplicate = _provider()
        duplicate["activity_list"].append(copy.deepcopy(duplicate["activity_list"][0]))
        with self.assertRaises(ValueError):
            shared.limited_context(duplicate, NOW)

    def test_activity_provider_validation_is_strict_but_scoped(self) -> None:
        for bad_now in (True, -1, UINT32_MAX + 1, "1800000000"):
            with self.subTest(bad_now=bad_now), self.assertRaises(ValueError):
                shared.limited_context(_provider(), bad_now)
        for bad_provider in (None, [], {}, {"activity_list": ()}, {"activity_list": [None]}):
            with self.subTest(bad_provider=bad_provider), self.assertRaises(ValueError):
                shared.limited_context(bad_provider, NOW)
        for bad_row in (
            {"activity_id": True},
            {"activity_id": 320048, "state": True},
        ):
            with self.subTest(bad_row=bad_row):
                provider = {"activity_list": [bad_row]}
                # Unrelated rows need a strict ID but their state/time values are ignored.
                if bad_row["activity_id"] == 320048:
                    self.assertFalse(shared.limited_context(provider, NOW))
                else:
                    with self.assertRaises(ValueError):
                        shared.limited_context(provider, NOW)

        for field, bad_value in (
            ("state", True),
            ("start_time", True),
            ("stop_time", True),
            ("start_time", UINT32_MAX + 1),
            ("stop_time", -1),
        ):
            provider = _provider()
            provider["activity_list"][0][field] = bad_value
            with self.subTest(field=field, bad_value=bad_value), self.assertRaises(ValueError):
                shared.limited_context(provider, NOW)

    def test_visible_rows_filters_task_ids_and_returns_detached_rows(self) -> None:
        foreign = {"id": 90000001, "nested": {"value": 2}}
        limited_rows = [
            {"id": task_id, "activity_id": data.get_task(task_id)["activity_id"]}
            for task_id in sorted(shared.LIMITED_TASK_IDS)
        ]
        rows = [foreign, *limited_rows]
        before = copy.deepcopy(rows)

        closed = shared.visible_rows(rows, {"activity_list": []}, NOW)
        self.assertEqual(closed, [foreign])
        self.assertIsNot(closed[0], foreign)
        closed[0]["nested"]["value"] = 99
        self.assertEqual(rows, before)

        active = shared.visible_rows(rows, _provider(), NOW)
        self.assertEqual(active, rows)
        self.assertIsNot(active[1], rows[1])

        # 40005003 is filtered by its task ID although its native activity is 320048.
        only_05003 = [{"id": 40005003, "activity_id": 320048}]
        self.assertEqual(shared.visible_rows(only_05003, {"activity_list": []}, NOW), [])
        self.assertEqual(shared.visible_rows(only_05003, _provider(), NOW), only_05003)

    def test_claimable_uses_parent_window_for_all_25_limited_tasks(self) -> None:
        self.assertTrue(all(shared.claimable(task_id, _provider(), NOW) for task_id in shared.LIMITED_TASK_IDS))
        self.assertTrue(
            all(
                not shared.claimable(task_id, {"activity_list": []}, NOW)
                for task_id in shared.LIMITED_TASK_IDS
            )
        )
        self.assertFalse(shared.claimable(123456789, _provider(), NOW))
        with self.assertRaises(ValueError):
            shared.claimable(True, _provider(), NOW)

    def test_projects_all_21_base_and_4_meta_tasks_from_captured_missions(self) -> None:
        # Pure projection fixture built from known 24051-provider mission rows; this is
        # not represented as a newly captured native RPC in this test.
        node_ids = sorted(set(_task_nodes(shared._BASE_TASK_IDS)))
        state = _state(origin="captured", missions=node_ids)
        self.assertEqual(state["origin"], "captured")
        rows = [_row(task_id) for task_id in sorted(shared.SKULD_TASK_IDS)]
        state_before = copy.deepcopy(state)
        rows_before = copy.deepcopy(rows)

        projected = shared.project_tasks(
            state, rows, NOW, limited=True, limited_stop_time=STOP
        )
        self.assertEqual([row["id"] for row in projected], sorted(shared.SKULD_TASK_IDS))
        by_id = {row["id"]: row for row in projected}
        for task_id in shared._BASE_TASK_IDS:
            self.assertEqual(by_id[task_id]["progress"], 1)
        for task_id in shared._META_TASK_IDS:
            task = data.get_task(task_id)
            self.assertEqual(by_id[task_id]["progress"], task["need"])
        self.assertEqual(by_id[40005003]["progress"], 1)
        self.assertTrue(all(row["expired_timestamp"] == 0 for row in projected))
        self.assertEqual(state, state_before)
        self.assertEqual(rows, rows_before)

    def test_meta_counts_ready_and_claimed_base_rows_but_not_missing_rows(self) -> None:
        meta_id = shared._META_TASK_IDS[0]
        target_ids = data.get_task(meta_id)["additional_parameter"][:5]
        # Four available base rows count: three reach native need from missions, and
        # one counts through complete_flag. The fifth configured row is absent.
        mission_nodes = _task_nodes(target_ids[:3])
        state = _state(origin="captured", missions=mission_nodes)
        rows = [_row(task_id) for task_id in target_ids[:3]]
        rows.append(_row(target_ids[3], progress=0, complete_flag=1))
        rows.append(_row(meta_id))

        result = shared.project_tasks(state, rows, NOW, limited=True, limited_stop_time=STOP)
        by_id = {row["id"]: row for row in result}
        self.assertEqual([by_id[task_id]["progress"] for task_id in target_ids[:3]], [1, 1, 1])
        self.assertEqual(by_id[target_ids[3]]["progress"], 0)
        self.assertEqual(by_id[meta_id]["progress"], 4)
        self.assertEqual(by_id[target_ids[3]]["complete_flag"], 1)

    def test_fresh_creation_requires_fresh_origin_and_active_owner_gate(self) -> None:
        fresh_state = _state(origin="fresh")
        created = shared.project_tasks(
            fresh_state,
            [],
            NOW,
            fresh=True,
            limited=True,
            user_level=1,
            limited_stop_time=STOP,
        )
        self.assertEqual([row["id"] for row in created], sorted(shared.SKULD_TASK_IDS))
        self.assertTrue(all(row["progress"] == 0 for row in created))
        self.assertTrue(all(row["expired_timestamp"] == STOP for row in created))

        at_upper_bound = shared.project_tasks(
            fresh_state,
            [],
            NOW,
            fresh=True,
            limited=True,
            user_level=100,
            limited_stop_time=STOP,
        )
        self.assertEqual(len(at_upper_bound), 25)

        # With no active limited context, the helper neither creates rows nor opens it.
        self.assertEqual(
            shared.project_tasks(fresh_state, [], NOW, fresh=True, limited=False), []
        )

        captured = _state(origin="captured")
        missing_legacy = _state(origin="missing_legacy")
        self.assertEqual(shared.project_tasks(captured, [], NOW), [])
        self.assertEqual(shared.project_tasks(missing_legacy, [], NOW), [])
        for non_fresh in (captured, missing_legacy):
            with self.subTest(origin=non_fresh["origin"]), self.assertRaises(ValueError):
                shared.project_tasks(
                    non_fresh,
                    [],
                    NOW,
                    fresh=True,
                    limited=True,
                    limited_stop_time=STOP,
                )

    def test_inactive_and_expired_rows_are_preserved_without_advancing(self) -> None:
        base_ids = shared._BASE_TASK_IDS[:3]
        state = _state(origin="captured", missions=_task_nodes(list(base_ids)))
        rows = [
            _row(base_ids[0], expired_timestamp=NOW),
            _row(base_ids[1], complete_flag=1, expired_timestamp=STOP),
            _row(base_ids[2], progress=5, expired_timestamp=STOP),
        ]
        rows_before = copy.deepcopy(rows)

        inactive = shared.project_tasks(state, rows, NOW, limited=False)
        self.assertEqual(inactive, rows)
        self.assertEqual(rows, rows_before)

        active = shared.project_tasks(
            state, rows, NOW, limited=True, limited_stop_time=STOP
        )
        by_id = {row["id"]: row for row in active}
        self.assertEqual(by_id[base_ids[0]]["progress"], 0)
        self.assertEqual(by_id[base_ids[1]]["progress"], 0)
        self.assertEqual(by_id[base_ids[1]]["complete_flag"], 1)
        self.assertEqual(by_id[base_ids[2]]["progress"], 5)
        self.assertEqual(by_id[base_ids[0]]["expired_timestamp"], NOW)
        self.assertEqual(by_id[base_ids[1]]["expired_timestamp"], STOP)
        self.assertEqual(by_id[base_ids[2]]["expired_timestamp"], STOP)

    def test_limited_stop_and_user_level_validation(self) -> None:
        state = _state(origin="fresh")
        for bad_stop in (True, -1, UINT32_MAX + 1, NOW):
            with self.subTest(bad_stop=bad_stop), self.assertRaises(ValueError):
                shared.project_tasks(
                    state,
                    [],
                    NOW,
                    fresh=True,
                    limited=True,
                    limited_stop_time=bad_stop,
                )
        for bad_level in (True, 0, 101, "1"):
            with self.subTest(bad_level=bad_level), self.assertRaises(ValueError):
                shared.project_tasks(state, [], NOW, user_level=bad_level)
        with self.assertRaises(ValueError):
            shared.project_tasks(state, [], NOW, fresh=1)
        with self.assertRaises(ValueError):
            shared.project_tasks(state, [], NOW, limited=1)

    def test_task_row_contract_rejects_non_strict_unknown_and_duplicate_values(self) -> None:
        state = _state(origin="captured")
        valid_id = shared._BASE_TASK_IDS[0]
        invalid_rows = (
            None,
            {},
            [{**_row(valid_id), "extra": 1}],
            [{"id": valid_id, "progress": 0, "complete_flag": 0}],
            [_row(987654321)],
            [_row(True)],
            [_row(valid_id, progress=True)],
            [_row(valid_id, complete_flag=True)],
            [_row(valid_id, complete_flag=2)],
            [_row(valid_id, expired_timestamp=True)],
            [_row(valid_id, expired_timestamp=UINT32_MAX + 1)],
            [_row(valid_id), _row(valid_id)],
        )
        for rows in invalid_rows:
            with self.subTest(rows=rows), self.assertRaises((ValueError, TypeError)):
                shared.project_tasks(state, rows, NOW)

    def test_activity_and_visible_input_validation_and_immutability(self) -> None:
        provider = _provider()
        provider_before = copy.deepcopy(provider)
        rows = [{"task_id": 40005003, "nested": [1, 2]}, {"id": 90000000}]
        rows_before = copy.deepcopy(rows)

        shared.limited_context(provider, NOW)
        visible = shared.visible_rows(rows, provider, NOW)
        shared.claimable(40005003, provider, NOW)
        self.assertEqual(provider, provider_before)
        self.assertEqual(rows, rows_before)
        self.assertEqual(visible, rows)

        with self.assertRaises(ValueError):
            shared.visible_rows({}, provider, NOW)
        with self.assertRaises(ValueError):
            shared.claimable(40005003, {"activity_list": [
                {"activity_id": PARENT, "state": 1, "start_time": True, "stop_time": STOP}
            ]}, NOW)


if __name__ == "__main__":
    unittest.main()
