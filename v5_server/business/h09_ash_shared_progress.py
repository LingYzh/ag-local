"""Pure shared activity and task projection for the Ash shooting family."""

from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from typing import Any

from . import h09_ash as engine
from . import h09_ash_data as data


UINT32_MAX = engine.UINT32_MAX
INT32_MAX = 0x7FFFFFFF
PARENT_ACTIVITY_ID = int(data.CONTRACT["parent_activity"])
RESIDENT_TASK_IDS = frozenset(data.RESIDENT_TASK_IDS)
LIMITED_TASK_IDS = frozenset(data.LIMITED_TASK_IDS)
ASH_TASK_IDS = RESIDENT_TASK_IDS | LIMITED_TASK_IDS
_TASK_FIELDS = frozenset(("id", "progress", "complete_flag", "expired_timestamp"))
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


def _task_ids_by_condition() -> tuple[tuple[int, ...], tuple[int, ...]]:
    base: list[int] = []
    meta: list[int] = []
    for task_id in sorted(ASH_TASK_IDS):
        task = data.get_task(task_id)
        if task is None:
            raise ValueError("ash-shared-task-catalog-invalid")
        (meta if task["condition"] == _META_CONDITION else base).append(task_id)
    return tuple(base), tuple(meta)


_BASE_TASK_IDS, _META_TASK_IDS = _task_ids_by_condition()


RULES_DOCUMENT: dict[str, Any] = {
    "schema_version": 1,
    "module": "v5_server.business.h09_ash_shared_progress",
    "data_sha256": data.DATA_SHA256,
    "engine_rules_sha256": engine.RULES_SHA256,
    "activity": {
        "parent_activity_id": PARENT_ACTIVITY_ID,
        "limited_activity_ids": sorted(data.CONTRACT["limited_activities"]),
        "window": "unique parent row, state == 1, start_time <= now < stop_time",
        "parent_missing": False,
        "duplicate_parent": "reject",
        "unrelated_activity_policy": "preserve; do not apply Ash state rules",
    },
    "task_catalog": {
        "resident_ids": sorted(RESIDENT_TASK_IDS),
        "limited_ids": sorted(LIMITED_TASK_IDS),
        "base_ids": list(_BASE_TASK_IDS),
        "meta_ids": list(_META_TASK_IDS),
        "native_unlock_conditions": {
            str(task_id): data.get_task(task_id)["unlock_condition"]
            for task_id in sorted(ASH_TASK_IDS)
        },
    },
    "project_tasks": {
        "state": "validated by h09_ash.validate; derive only from current stages and trusted item-79 film balance",
        "film_balance": "strict int in [0, 2147483647]; no consumption or wallet write",
        "user_level": "strict int in [1, 100]; fresh rows use each native unlock_condition inclusively",
        "fresh": "strict bool; may create rows only when state origin is fresh",
        "captured_and_missing_legacy": "non-fresh calls update existing rows only; missing rows remain unknown",
        "limited": "strict bool supplied by the owner after limited_context; false leaves existing limited rows unchanged",
        "limited_stop_time": "strict uint32; when limited is true it must be greater than now and becomes expiry only on new limited rows",
        "row_shape": {
            "exact_keys": sorted(_TASK_FIELDS),
            "id": "strict int, unique member of the 28 native Ash task IDs",
            "progress": "strict int",
            "complete_flag": "strict int in {0, 1}",
            "expired_timestamp": "uint32; zero means no expiry",
        },
        "updates": "only complete_flag == 0 and unexpired rows; progress = max(old, min(native need, derived)); preserve flags and expiry",
        "derived_conditions": {
            "300": "actual item-79 film balance for native params [79]",
            "380001": "actual presence of the configured logical stage in validated state",
            "380002": "configured flower-stage record exists and its actual max point reaches the configured threshold",
            "501": "count configured base rows whose current or same-call candidate progress reaches native need, or whose complete_flag is 1; missing rows do not count",
        },
        "ordering": "project base tasks before meta tasks; return only existing or eligible new Ash rows sorted by task ID",
        "side_effects": "no SQL, IO, clock, RNG, claim replay, flag/expiry changes, rewards, or wallet mutation",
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
    """Return whether the unique Ash parent activity is active at ``now``.

    ``activities`` is the provider value for command 11001. Only the Ash parent
    row controls this decision; unrelated activity timing and state are left
    alone.
    """
    timestamp = _uint32(now, "ash-shared-invalid-now")
    if type(activities) is not dict or type(activities.get("activity_list")) is not list:
        raise ValueError("ash-shared-invalid-activity-provider")

    found: dict[str, Any] | None = None
    for row in activities["activity_list"]:
        if type(row) is not dict:
            raise ValueError("ash-shared-invalid-activity-row")
        activity_id = _strict_int(
            row.get("activity_id"), "ash-shared-invalid-activity-id"
        )
        if activity_id != PARENT_ACTIVITY_ID:
            continue
        if found is not None:
            raise ValueError("ash-shared-duplicate-parent-activity")
        found = row

    if found is None:
        return False

    state = _strict_int(found.get("state"), "ash-shared-invalid-parent-state")
    start_time = _uint32(
        found.get("start_time"), "ash-shared-invalid-parent-start-time"
    )
    stop_time = _uint32(
        found.get("stop_time"), "ash-shared-invalid-parent-stop-time"
    )
    return state == 1 and start_time <= timestamp < stop_time


def _row_task_id(row: Any) -> Any:
    if type(row) is dict:
        if "task_id" in row:
            return row["task_id"]
        return row.get("id")
    return None


def _is_limited_task_row(row: Any) -> bool:
    ident = _row_task_id(row)
    return type(ident) is int and ident in LIMITED_TASK_IDS


def visible_rows(rows: Any, activities: Any, now: Any) -> list[Any]:
    """Return detached task rows, hiding only Ash's limited rows when closed."""
    if type(rows) is not list:
        raise ValueError("ash-shared-invalid-visible-rows")
    active = limited_context(activities, now)
    if active:
        return deepcopy(rows)
    return [
        deepcopy(row)
        for row in rows
        if not _is_limited_task_row(row)
    ]


def claimable(task_id: Any, activities: Any, now: Any) -> bool:
    """Check Ash task ownership and the active window for limited task claims."""
    ident = _strict_int(task_id, "ash-shared-invalid-claim-task-id")
    if ident in RESIDENT_TASK_IDS:
        return True
    if ident in LIMITED_TASK_IDS:
        return limited_context(activities, now)
    return False


def _validate_rows(rows: Any) -> dict[int, dict[str, int]]:
    if type(rows) is not list or len(rows) > len(ASH_TASK_IDS):
        raise ValueError("ash-shared-invalid-task-rows")
    by_id: dict[int, dict[str, int]] = {}
    for row in rows:
        if type(row) is not dict or any(type(key) is not str for key in row):
            raise ValueError("ash-shared-invalid-task-row")
        if frozenset(row) != _TASK_FIELDS:
            raise ValueError("ash-shared-invalid-task-row-shape")
        ident = _strict_int(row["id"], "ash-shared-invalid-task-id")
        if ident not in ASH_TASK_IDS:
            raise ValueError("ash-shared-unknown-task-id")
        progress = _strict_int(row["progress"], "ash-shared-invalid-task-progress")
        complete_flag = _strict_int(
            row["complete_flag"], "ash-shared-invalid-task-complete-flag"
        )
        if complete_flag not in (0, 1):
            raise ValueError("ash-shared-invalid-task-complete-flag")
        expired_timestamp = _uint32(
            row["expired_timestamp"], "ash-shared-invalid-task-expiry"
        )
        if ident in by_id:
            raise ValueError("ash-shared-duplicate-task-id")
        by_id[ident] = {
            "id": ident,
            "progress": progress,
            "complete_flag": complete_flag,
            "expired_timestamp": expired_timestamp,
        }
    return by_id


def _native_task(task_id: int) -> dict[str, Any]:
    row = data.get_task(task_id)
    if row is None or row.get("id") != task_id:
        raise ValueError("ash-shared-task-catalog-invalid")
    return row


def _unlocked(task: dict[str, Any], user_level: int) -> bool:
    bounds = task.get("unlock_condition")
    if (
        type(bounds) is not list
        or len(bounds) != 2
        or any(type(value) is not int for value in bounds)
        or bounds[0] > bounds[1]
    ):
        raise ValueError("ash-shared-task-unlock-config-invalid")
    return bounds[0] <= user_level <= bounds[1]


def _new_row(task_id: int, limited_stop_time: int) -> dict[str, int]:
    return {
        "id": task_id,
        "progress": 0,
        "complete_flag": 0,
        "expired_timestamp": limited_stop_time if task_id in LIMITED_TASK_IDS else 0,
    }


def _derive_base(task: dict[str, Any], state: dict[str, Any], film: int) -> int:
    condition = task.get("condition")
    need = task.get("need")
    params = task.get("additional_parameter")
    if type(condition) is not int or type(need) is not int or need < 1:
        raise ValueError("ash-shared-task-condition-config-invalid")
    if type(params) is not list or any(type(value) is not int for value in params):
        raise ValueError("ash-shared-task-parameter-config-invalid")

    if condition == 300 and params == [engine.FILM_ITEM_ID]:
        return film
    if condition == 380001 and len(params) == 1:
        return int(str(params[0]) in state["stages"])
    if condition == 380002 and len(params) == 2:
        stage_id, threshold = params
        record = state["stages"].get(str(stage_id))
        return int(record is not None and record["point"] >= threshold)
    raise ValueError("ash-shared-unsupported-base-condition")


def _derive_meta(
    task: dict[str, Any], candidate_rows: dict[int, dict[str, int]]
) -> int:
    params = task.get("additional_parameter")
    need = task.get("need")
    if (
        type(params) is not list
        or any(type(value) is not int for value in params)
        or type(need) is not int
        or need < 1
        or not params
    ):
        raise ValueError("ash-shared-invalid-meta-config")

    count = 0
    for task_id in params:
        if task_id not in _BASE_TASK_IDS:
            raise ValueError("ash-shared-invalid-meta-target")
        row = candidate_rows.get(task_id)
        if row is None:
            continue
        base_task = _native_task(task_id)
        base_need = base_task.get("need")
        if type(base_need) is not int or base_need < 1:
            raise ValueError("ash-shared-task-condition-config-invalid")
        if row["progress"] >= base_need or row["complete_flag"] == 1:
            count += 1
    return count


def _can_advance(row: dict[str, int], now: int) -> bool:
    return row["complete_flag"] == 0 and (
        row["expired_timestamp"] == 0 or row["expired_timestamp"] > now
    )


def project_tasks(
    state: Any,
    film: Any,
    rows: Any,
    now: Any,
    *,
    fresh: Any = False,
    limited: Any = False,
    user_level: Any = 1,
    limited_stop_time: Any = 0,
) -> list[dict[str, int]]:
    """Project monotonic Ash task progress from validated run state and film.

    Fresh rows are created only for an engine state whose origin is ``fresh``.
    Limited activity status is supplied by the owning adapter; its concrete
    stop time is mandatory for fresh limited rows and is never inferred here.
    """
    clean_state = engine.validate(state)
    timestamp = _uint32(now, "ash-shared-invalid-now")
    balance = _strict_int(film, "ash-shared-invalid-film-balance")
    if balance < 0 or balance > INT32_MAX:
        raise ValueError("ash-shared-invalid-film-balance")
    if type(fresh) is not bool:
        raise ValueError("ash-shared-invalid-fresh-flag")
    if type(limited) is not bool:
        raise ValueError("ash-shared-invalid-limited-flag")
    level = _strict_int(user_level, "ash-shared-invalid-user-level")
    if not 1 <= level <= 100:
        raise ValueError("ash-shared-invalid-user-level")
    stop = _uint32(limited_stop_time, "ash-shared-invalid-limited-stop-time")
    if limited and stop <= timestamp:
        raise ValueError("ash-shared-invalid-limited-stop-time")
    if fresh and clean_state["origin"] != "fresh":
        raise ValueError("ash-shared-fresh-origin-mismatch")

    current = _validate_rows(rows)
    candidates: dict[int, dict[str, int]] = {}
    may_create = fresh

    for task_id in _BASE_TASK_IDS:
        task = _native_task(task_id)
        row = current.get(task_id)
        if row is None:
            if not may_create or (task_id in LIMITED_TASK_IDS and not limited):
                continue
            if not _unlocked(task, level):
                continue
            row = _new_row(task_id, stop)
        candidates[task_id] = row

    for task_id in _BASE_TASK_IDS:
        row = candidates.get(task_id)
        if row is None or (task_id in LIMITED_TASK_IDS and not limited):
            continue
        if not _can_advance(row, timestamp):
            continue
        task = _native_task(task_id)
        derived = _derive_base(task, clean_state, balance)
        row["progress"] = max(row["progress"], min(task["need"], derived))

    for task_id in _META_TASK_IDS:
        task = _native_task(task_id)
        row = current.get(task_id)
        if row is None:
            if not may_create or not limited:
                continue
            if not _unlocked(task, level):
                continue
            row = _new_row(task_id, stop)
        candidates[task_id] = row

    if limited:
        for task_id in _META_TASK_IDS:
            row = candidates.get(task_id)
            if row is None or not _can_advance(row, timestamp):
                continue
            task = _native_task(task_id)
            derived = _derive_meta(task, candidates)
            row["progress"] = max(row["progress"], min(task["need"], derived))

    return [
        dict(candidates[task_id])
        for task_id in sorted(candidates)
    ]


__all__ = (
    "LIMITED_TASK_IDS",
    "RESIDENT_TASK_IDS",
    "RULES_DOCUMENT",
    "RULES_SHA256",
    "claimable",
    "limited_context",
    "project_tasks",
    "visible_rows",
)
