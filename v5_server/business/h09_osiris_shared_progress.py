"""Pure shared activity and task projection for the Osiris family."""

from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from typing import Any

from . import h09_osiris as engine
from . import h09_osiris_data as data


UINT32_MAX = 0xFFFFFFFF
PARENT_ACTIVITY_ID = int(data.CONTRACT["parent_activity"])
RESIDENT_TASK_IDS = frozenset(data.RESIDENT_TASK_IDS)
LIMITED_TASK_IDS = frozenset(data.LIMITED_TASK_IDS)
OSIRIS_TASK_IDS = RESIDENT_TASK_IDS | LIMITED_TASK_IDS
_TASK_FIELDS = frozenset(("id", "progress", "complete_flag", "expired_timestamp"))
_STAGE_CONDITION = 340001
_SCORE_CONDITION = 340002
_MECHANIC_CONDITIONS = frozenset(range(340004, 340010))
_META_CONDITION = 501


def _strict_int(value: Any, code: str) -> int:
    if type(value) is not int:
        raise ValueError(code)
    return value


def _uint32(value: Any, code: str) -> int:
    result = _strict_int(value, code)
    if result < 0 or result > UINT32_MAX:
        raise ValueError(code)
    return result


def _task_catalog() -> tuple[tuple[int, ...], tuple[int, ...]]:
    """Classify every native row by its own condition, not by task-family size."""
    base: list[int] = []
    meta: list[int] = []
    for task_id in sorted(OSIRIS_TASK_IDS):
        task = data.get_task(task_id)
        if task is None or type(task.get("id")) is not int or task["id"] != task_id:
            raise ValueError("osiris-shared-task-catalog-invalid")
        condition = task.get("condition")
        if type(condition) is not int:
            raise ValueError("osiris-shared-task-catalog-invalid")
        if condition == _META_CONDITION:
            meta.append(task_id)
        elif condition in (_STAGE_CONDITION, _SCORE_CONDITION) or condition in _MECHANIC_CONDITIONS:
            base.append(task_id)
        else:
            raise ValueError("osiris-shared-unsupported-task-condition")

    if (
        len(OSIRIS_TASK_IDS) != 29
        or len(LIMITED_TASK_IDS) != 25
        or len(RESIDENT_TASK_IDS) != 4
        or LIMITED_TASK_IDS & RESIDENT_TASK_IDS
        or len(base) != 23
        or len(meta) != 6
    ):
        raise ValueError("osiris-shared-task-catalog-invalid")

    for task_id in base:
        task = data.get_task(task_id)
        condition = task["condition"]
        params = task.get("additional_parameter")
        if type(params) is not list or any(type(value) is not int for value in params):
            raise ValueError("osiris-shared-task-parameter-config-invalid")
        if condition == _STAGE_CONDITION and len(params) != 1:
            raise ValueError("osiris-shared-task-parameter-config-invalid")
        if condition == _SCORE_CONDITION or condition in _MECHANIC_CONDITIONS:
            if len(params) != 2:
                raise ValueError("osiris-shared-task-parameter-config-invalid")
        if type(task.get("need")) is not int or task["need"] < 1:
            raise ValueError("osiris-shared-task-condition-config-invalid")

    base_ids = set(base)
    for task_id in meta:
        task = data.get_task(task_id)
        params = task.get("additional_parameter")
        if (
            type(params) is not list
            or not params
            or any(type(value) is not int for value in params)
            or len(params) != len(set(params))
            or any(value not in base_ids for value in params)
            or type(task.get("need")) is not int
            or task["need"] < 1
        ):
            raise ValueError("osiris-shared-invalid-meta-config")

    return tuple(base), tuple(meta)


_BASE_TASK_IDS, _META_TASK_IDS = _task_catalog()


RULES_DOCUMENT: dict[str, Any] = {
    "schema_version": 1,
    "module": "v5_server.business.h09_osiris_shared_progress",
    "data_sha256": data.DATA_SHA,
    "engine_rules_sha256": engine.RULES_SHA256,
    "activity": {
        "parent_activity_id": PARENT_ACTIVITY_ID,
        "limited_task_ids": sorted(LIMITED_TASK_IDS),
        "resident_task_ids": sorted(RESIDENT_TASK_IDS),
        "window": "unique parent row, state == 1, start_time <= now < stop_time",
        "parent_missing": False,
        "duplicate_parent": "reject",
        "unrelated_activity_policy": (
            "Read each row's strict activity_id only to locate the parent; ignore "
            "unrelated rows' state and time fields."
        ),
        "limited_ownership": "task id membership, including cross-activity native rows",
        "resident_tasks_use_parent_gate": False,
        "visibility": "hide only the25 limited IDs when closed; preserve unrelated and4 resident rows",
        "claim_gate": "known resident=True, known limited=actual parent window, unknown=False",
    },
    "task_catalog": {
        "task_ids": sorted(OSIRIS_TASK_IDS),
        "base_ids": list(_BASE_TASK_IDS),
        "meta_ids": list(_META_TASK_IDS),
        "native_rows": {
            str(task_id): {
                "activity_id": data.get_task(task_id)["activity_id"],
                "condition": data.get_task(task_id)["condition"],
                "need": data.get_task(task_id)["need"],
                "additional_parameter": data.get_task(task_id)["additional_parameter"],
                "unlock_condition": data.get_task(task_id)["unlock_condition"],
            }
            for task_id in sorted(OSIRIS_TASK_IDS)
        },
    },
    "project_tasks": {
        "state": (
            "validated by h09_osiris.validate; derive only from canonical state.stages "
            "and state.mechanic_tasks"
        ),
        "state_stages": "canonical string stage id to {stage_id, pass_time, point} best record",
        "mechanic_tasks": (
            "native task ids recorded by Osiris mechanic evidence; condition 340004-340009 "
            "is true only when that task id is present"
        ),
        "fresh": (
            "strict bool; missing rows are created only when state.origin is fresh and "
            "the owner's native inclusive unlock_condition admits user_level"
        ),
        "captured_and_missing_legacy": "update existing rows only; missing rows remain unknown",
        "limited": (
            "strict bool supplied by the owner after limited_context; false leaves every "
            "limited row unchanged and creates no limited rows"
        ),
        "limited_stop_time": (
            "strict uint32; when limited is true it must exceed now and is used only as "
            "expiry on new limited rows"
        ),
        "resident_rows": (
            "60505-60508 ignore the parent gate; new rows have no expiry but still require "
            "their native unlock_condition"
        ),
        "user_level": "strict int in [1, 100]; native unlock_condition bounds are inclusive",
        "row_shape": {
            "exact_keys": sorted(_TASK_FIELDS),
            "id": "strict int, unique member of the 29 native Osiris task ids",
            "progress": "strict uint32",
            "complete_flag": "strict int in {0, 1}; 1 is already claimed/completed",
            "expired_timestamp": "strict uint32; zero means no expiry",
        },
        "updates": (
            "only complete_flag == 0 and expiry == 0 or expiry > now; progress = "
            "max(old progress, min(native need, derived)); preserve complete_flag and expiry"
        ),
        "derived_conditions": {
            "340001": "int(configured stage id exists in validated state.stages)",
            "340002": "int(configured stage's stored best point >= configured threshold)",
            "340004-340009": "int(task id exists in validated state.mechanic_tasks)",
            "501": (
                "count configured existing or projected base rows with progress >= native "
                "need or complete_flag == 1; missing rows do not count"
            ),
        },
        "ordering": "project all 23 native base tasks before six condition-501 meta tasks; return sorted by id",
        "side_effects": (
            "no SQL, IO, clock, RNG, history lookup, provider mutation, claim replay, "
            "reward, or wallet mutation; no task row is hidden or claimed here"
        ),
    },
}

RULES_SHA256 = sha256(
    json.dumps(
        RULES_DOCUMENT,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
).hexdigest()


def limited_context(activities: Any, now: Any) -> bool:
    """Return whether the unique 331001 parent is active at ``now``."""
    timestamp = _uint32(now, "osiris-shared-invalid-now")
    if type(activities) is not dict or type(activities.get("activity_list")) is not list:
        raise ValueError("osiris-shared-invalid-activity-provider")

    parent: dict[str, Any] | None = None
    for row in activities["activity_list"]:
        if type(row) is not dict:
            raise ValueError("osiris-shared-invalid-activity-row")
        activity_id = _strict_int(
            row.get("activity_id"), "osiris-shared-invalid-activity-id"
        )
        if activity_id != PARENT_ACTIVITY_ID:
            continue
        if parent is not None:
            raise ValueError("osiris-shared-duplicate-parent-activity")
        parent = row

    if parent is None:
        return False

    state = _strict_int(parent.get("state"), "osiris-shared-invalid-parent-state")
    start_time = _uint32(
        parent.get("start_time"), "osiris-shared-invalid-parent-start-time"
    )
    stop_time = _uint32(
        parent.get("stop_time"), "osiris-shared-invalid-parent-stop-time"
    )
    return state == 1 and start_time <= timestamp < stop_time


def visible_rows(rows: Any, activities: Any, now: Any) -> list[Any]:
    if type(rows) is not list:
        raise ValueError('osiris-shared-invalid-visible-rows')
    if limited_context(activities, now):
        return deepcopy(rows)
    result = []
    for row in rows:
        ident = row.get('id', row.get('task_id')) if type(row) is dict else None
        if type(ident) is not int or ident not in LIMITED_TASK_IDS:
            result.append(deepcopy(row))
    return result


def claimable(task_id: Any, activities: Any, now: Any) -> bool:
    ident = _strict_int(task_id, 'osiris-shared-invalid-claim-task-id')
    if ident in RESIDENT_TASK_IDS:
        return True
    if ident in LIMITED_TASK_IDS:
        return limited_context(activities, now)
    return False


def _validate_rows(rows: Any) -> dict[int, dict[str, int]]:
    if type(rows) is not list or len(rows) > len(OSIRIS_TASK_IDS):
        raise ValueError("osiris-shared-invalid-task-rows")
    by_id: dict[int, dict[str, int]] = {}
    for row in rows:
        if type(row) is not dict or any(type(key) is not str for key in row):
            raise ValueError("osiris-shared-invalid-task-row")
        if frozenset(row) != _TASK_FIELDS:
            raise ValueError("osiris-shared-invalid-task-row-shape")
        ident = _strict_int(row["id"], "osiris-shared-invalid-task-id")
        if ident not in OSIRIS_TASK_IDS:
            raise ValueError("osiris-shared-unknown-task-id")
        progress = _uint32(row["progress"], "osiris-shared-invalid-task-progress")
        complete_flag = _strict_int(
            row["complete_flag"], "osiris-shared-invalid-task-complete-flag"
        )
        if complete_flag not in (0, 1):
            raise ValueError("osiris-shared-invalid-task-complete-flag")
        expired_timestamp = _uint32(
            row["expired_timestamp"], "osiris-shared-invalid-task-expiry"
        )
        if ident in by_id:
            raise ValueError("osiris-shared-duplicate-task-id")
        by_id[ident] = {
            "id": ident,
            "progress": progress,
            "complete_flag": complete_flag,
            "expired_timestamp": expired_timestamp,
        }
    return by_id


def _native_task(task_id: int) -> dict[str, Any]:
    row = data.get_task(task_id)
    if row is None or type(row.get("id")) is not int or row["id"] != task_id:
        raise ValueError("osiris-shared-task-catalog-invalid")
    return row


def _task_condition(task: dict[str, Any]) -> tuple[int, int, list[int]]:
    condition = task.get("condition")
    need = task.get("need")
    params = task.get("additional_parameter")
    if type(condition) is not int or type(need) is not int or need < 1:
        raise ValueError("osiris-shared-task-condition-config-invalid")
    if type(params) is not list or any(type(value) is not int for value in params):
        raise ValueError("osiris-shared-task-parameter-config-invalid")
    return condition, need, params


def _unlocked(task: dict[str, Any], user_level: int) -> bool:
    bounds = task.get("unlock_condition")
    if (
        type(bounds) is not list
        or len(bounds) != 2
        or any(type(value) is not int for value in bounds)
        or not 1 <= bounds[0] <= bounds[1] <= 100
    ):
        raise ValueError("osiris-shared-task-unlock-config-invalid")
    return bounds[0] <= user_level <= bounds[1]


def _new_row(task_id: int, expiry: int) -> dict[str, int]:
    return {
        "id": task_id,
        "progress": 0,
        "complete_flag": 0,
        "expired_timestamp": expiry,
    }


def _derive_base(task_id: int, task: dict[str, Any], state: dict[str, Any]) -> int:
    condition, _need, params = _task_condition(task)
    if condition == _STAGE_CONDITION:
        if len(params) != 1:
            raise ValueError("osiris-shared-invalid-stage-task-config")
        return int(str(params[0]) in state["stages"])
    if condition == _SCORE_CONDITION:
        if len(params) != 2:
            raise ValueError("osiris-shared-invalid-score-task-config")
        record = state["stages"].get(str(params[0]))
        return int(record is not None and record["point"] >= params[1])
    if condition in _MECHANIC_CONDITIONS:
        if len(params) != 2:
            raise ValueError("osiris-shared-invalid-mechanic-task-config")
        return int(task_id in state["mechanic_tasks"])
    raise ValueError("osiris-shared-unsupported-base-condition")


def _derive_meta(
    task: dict[str, Any], candidate_rows: dict[int, dict[str, int]]
) -> int:
    condition, _need, params = _task_condition(task)
    if condition != _META_CONDITION or not params:
        raise ValueError("osiris-shared-invalid-meta-config")
    count = 0
    for task_id in params:
        if task_id not in _BASE_TASK_IDS:
            raise ValueError("osiris-shared-invalid-meta-target")
        row = candidate_rows.get(task_id)
        if row is None:
            continue
        base_need = _task_condition(_native_task(task_id))[1]
        if row["progress"] >= base_need or row["complete_flag"] == 1:
            count += 1
    return count


def _can_advance(row: dict[str, int], now: int) -> bool:
    return row["complete_flag"] == 0 and (
        row["expired_timestamp"] == 0 or row["expired_timestamp"] > now
    )


def project_tasks(
    state: Any,
    rows: Any,
    now: Any,
    *,
    fresh: Any = False,
    limited: Any = False,
    limited_stop_time: Any = 0,
    user_level: Any = 1,
) -> list[dict[str, int]]:
    """Project monotonic task progress from the validated Osiris study state."""
    clean_state = engine.validate(state)
    timestamp = _uint32(now, "osiris-shared-invalid-now")
    if type(fresh) is not bool:
        raise ValueError("osiris-shared-invalid-fresh-flag")
    if type(limited) is not bool:
        raise ValueError("osiris-shared-invalid-limited-flag")
    level = _strict_int(user_level, "osiris-shared-invalid-user-level")
    if not 1 <= level <= 100:
        raise ValueError("osiris-shared-invalid-user-level")
    stop = _uint32(limited_stop_time, "osiris-shared-invalid-limited-stop-time")
    if limited and stop <= timestamp:
        raise ValueError("osiris-shared-invalid-limited-stop-time")
    if fresh and clean_state["origin"] != "fresh":
        raise ValueError("osiris-shared-fresh-origin-mismatch")

    current = _validate_rows(rows)
    candidates: dict[int, dict[str, int]] = {}

    # Project every non-meta task before condition 501 reads its candidate rows.
    for task_id in _BASE_TASK_IDS:
        task = _native_task(task_id)
        row = current.get(task_id)
        if row is None:
            may_create = fresh and (
                task_id in RESIDENT_TASK_IDS or limited
            ) and _unlocked(task, level)
            if not may_create:
                continue
            expiry = stop if task_id in LIMITED_TASK_IDS else 0
            row = _new_row(task_id, expiry)
        candidates[task_id] = row

    for task_id in _BASE_TASK_IDS:
        row = candidates.get(task_id)
        if (
            row is None
            or (task_id in LIMITED_TASK_IDS and not limited)
            or not _can_advance(row, timestamp)
        ):
            continue
        task = _native_task(task_id)
        _condition, need, _params = _task_condition(task)
        derived = _derive_base(task_id, task, clean_state)
        row["progress"] = max(row["progress"], min(need, derived))

    for task_id in _META_TASK_IDS:
        task = _native_task(task_id)
        row = current.get(task_id)
        if row is None:
            if not fresh or not limited or not _unlocked(task, level):
                continue
            row = _new_row(task_id, stop)
        candidates[task_id] = row

    if limited:
        for task_id in _META_TASK_IDS:
            row = candidates.get(task_id)
            if row is None or not _can_advance(row, timestamp):
                continue
            task = _native_task(task_id)
            _condition, need, _params = _task_condition(task)
            derived = _derive_meta(task, candidates)
            row["progress"] = max(row["progress"], min(need, derived))

    return [dict(candidates[task_id]) for task_id in sorted(candidates)]


__all__ = (
    "LIMITED_TASK_IDS",
    "OSIRIS_TASK_IDS",
    "RESIDENT_TASK_IDS",
    "RULES_DOCUMENT",
    "RULES_SHA256",
    "claimable",
    "limited_context",
    "project_tasks",
    "visible_rows",
)
