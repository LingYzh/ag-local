"""Pure shared activity and task projection for the Skuld family."""

from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from typing import Any

from . import h09_skuld as engine
from . import h09_skuld_data as data


UINT32_MAX = engine.UINT32_MAX
PARENT_ACTIVITY_ID = int(data.CONTRACT["parent_activity"])
RESIDENT_TASK_IDS = frozenset(data.RESIDENT_TASK_IDS)
LIMITED_TASK_IDS = frozenset(data.LIMITED_TASK_IDS)
SKULD_TASK_IDS = RESIDENT_TASK_IDS | LIMITED_TASK_IDS
_TASK_FIELDS = frozenset(("id", "progress", "complete_flag", "expired_timestamp"))
_NODE_CONDITION = 329001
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
    for task_id in sorted(SKULD_TASK_IDS):
        task = data.get_task(task_id)
        if task is None or task.get("id") != task_id:
            raise ValueError("skuld-shared-task-catalog-invalid")
        condition = task.get("condition")
        if type(condition) is not int:
            raise ValueError("skuld-shared-task-catalog-invalid")
        if condition == _NODE_CONDITION:
            base.append(task_id)
        elif condition == _META_CONDITION:
            meta.append(task_id)
        else:
            raise ValueError("skuld-shared-unsupported-task-condition")

    if (
        len(SKULD_TASK_IDS) != 25
        or len(LIMITED_TASK_IDS) != 25
        or RESIDENT_TASK_IDS
        or len(base) != 21
        or len(meta) != 4
    ):
        raise ValueError("skuld-shared-task-catalog-invalid")
    return tuple(base), tuple(meta)


_BASE_TASK_IDS, _META_TASK_IDS = _task_ids_by_condition()


RULES_DOCUMENT: dict[str, Any] = {
    "schema_version": 1,
    "module": "v5_server.business.h09_skuld_shared_progress",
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
            "Read only row shape and strict activity_id to identify the parent; "
            "ignore unrelated state and time fields."
        ),
        "all_skuld_tasks_are_limited": True,
    },
    "task_catalog": {
        "task_ids": sorted(SKULD_TASK_IDS),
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
            for task_id in sorted(SKULD_TASK_IDS)
        },
    },
    "project_tasks": {
        "state": "validated and detached by h09_skuld.validate; derive only from state.missions",
        "state_missions": "string logical node ID mapped to positive uint32 clear times",
        "origins": ["fresh", "captured", "missing_legacy"],
        "fresh": (
            "strict bool; may create rows only when state origin is fresh, limited is true, "
            "and the inclusive native unlock_condition contains user_level"
        ),
        "captured_and_missing_legacy": "update existing rows only; missing rows remain unknown",
        "limited": (
            "strict bool supplied by the owner after limited_context; false leaves every "
            "existing limited row unchanged and creates no rows"
        ),
        "limited_stop_time": (
            "strict uint32; when limited is true it must be greater than now and is used "
            "only as expiry on new limited rows"
        ),
        "user_level": "strict int in [1, 100]; new rows use each native unlock_condition inclusively",
        "row_shape": {
            "exact_keys": sorted(_TASK_FIELDS),
            "id": "strict int, unique member of the 25 native Skuld task IDs",
            "progress": "strict int",
            "complete_flag": "strict int in {0, 1}",
            "expired_timestamp": "strict uint32; zero means no expiry",
        },
        "updates": (
            "only complete_flag == 0 and expiry == 0 or expiry > now; progress = "
            "max(old, min(native need, derived)); preserve complete_flag and expiry"
        ),
        "derived_conditions": {
            "329001": "each task's single configured logical node; int(node_id exists in state.missions)",
            "501": (
                "count configured base rows whose candidate progress >= native need or whose "
                "complete_flag == 1; missing rows do not count; claims are not required"
            ),
        },
        "ordering": "project 21 base tasks before 4 meta tasks; return existing/new rows sorted by task ID",
        "side_effects": (
            "no SQL, IO, clock, RNG, history lookup, provider mutation, claim replay, reward, "
            "or wallet mutation"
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
    """Return whether Skuld's unique parent activity is active at ``now``."""
    timestamp = _uint32(now, "skuld-shared-invalid-now")
    if type(activities) is not dict or type(activities.get("activity_list")) is not list:
        raise ValueError("skuld-shared-invalid-activity-provider")

    found: dict[str, Any] | None = None
    for row in activities["activity_list"]:
        if type(row) is not dict:
            raise ValueError("skuld-shared-invalid-activity-row")
        activity_id = _strict_int(
            row.get("activity_id"), "skuld-shared-invalid-activity-id"
        )
        if activity_id != PARENT_ACTIVITY_ID:
            continue
        if found is not None:
            raise ValueError("skuld-shared-duplicate-parent-activity")
        found = row

    if found is None:
        return False

    state = _strict_int(found.get("state"), "skuld-shared-invalid-parent-state")
    start_time = _uint32(
        found.get("start_time"), "skuld-shared-invalid-parent-start-time"
    )
    stop_time = _uint32(
        found.get("stop_time"), "skuld-shared-invalid-parent-stop-time"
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
    """Return detached task rows, hiding only Skuld's limited task IDs when closed."""
    if type(rows) is not list:
        raise ValueError("skuld-shared-invalid-visible-rows")
    active = limited_context(activities, now)
    if active:
        return deepcopy(rows)
    return [deepcopy(row) for row in rows if not _is_limited_task_row(row)]


def claimable(task_id: Any, activities: Any, now: Any) -> bool:
    """Check Skuld task ownership and the parent activity window for limited claims."""
    ident = _strict_int(task_id, "skuld-shared-invalid-claim-task-id")
    if ident in RESIDENT_TASK_IDS:
        return True
    if ident in LIMITED_TASK_IDS:
        return limited_context(activities, now)
    return False


def _validate_rows(rows: Any) -> dict[int, dict[str, int]]:
    if type(rows) is not list or len(rows) > len(SKULD_TASK_IDS):
        raise ValueError("skuld-shared-invalid-task-rows")
    by_id: dict[int, dict[str, int]] = {}
    for row in rows:
        if type(row) is not dict or any(type(key) is not str for key in row):
            raise ValueError("skuld-shared-invalid-task-row")
        if frozenset(row) != _TASK_FIELDS:
            raise ValueError("skuld-shared-invalid-task-row-shape")
        ident = _strict_int(row["id"], "skuld-shared-invalid-task-id")
        if ident not in SKULD_TASK_IDS:
            raise ValueError("skuld-shared-unknown-task-id")
        progress = _strict_int(row["progress"], "skuld-shared-invalid-task-progress")
        complete_flag = _strict_int(
            row["complete_flag"], "skuld-shared-invalid-task-complete-flag"
        )
        if complete_flag not in (0, 1):
            raise ValueError("skuld-shared-invalid-task-complete-flag")
        expired_timestamp = _uint32(
            row["expired_timestamp"], "skuld-shared-invalid-task-expiry"
        )
        if ident in by_id:
            raise ValueError("skuld-shared-duplicate-task-id")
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
        raise ValueError("skuld-shared-task-catalog-invalid")
    return row


def _unlocked(task: dict[str, Any], user_level: int) -> bool:
    bounds = task.get("unlock_condition")
    if (
        type(bounds) is not list
        or len(bounds) != 2
        or any(type(value) is not int for value in bounds)
        or not 1 <= bounds[0] <= bounds[1] <= 100
    ):
        raise ValueError("skuld-shared-task-unlock-config-invalid")
    return bounds[0] <= user_level <= bounds[1]


def _new_row(task_id: int, limited_stop_time: int) -> dict[str, int]:
    return {
        "id": task_id,
        "progress": 0,
        "complete_flag": 0,
        "expired_timestamp": limited_stop_time,
    }


def _task_condition(task: dict[str, Any]) -> tuple[int, int, list[int]]:
    condition = task.get("condition")
    need = task.get("need")
    params = task.get("additional_parameter")
    if type(condition) is not int or type(need) is not int or need < 1:
        raise ValueError("skuld-shared-task-condition-config-invalid")
    if type(params) is not list or any(type(value) is not int for value in params):
        raise ValueError("skuld-shared-task-parameter-config-invalid")
    return condition, need, params


def _derive_base(task: dict[str, Any], state: dict[str, Any]) -> int:
    condition, _need, params = _task_condition(task)
    if condition != _NODE_CONDITION or len(params) != 1:
        raise ValueError("skuld-shared-unsupported-base-condition")
    node_id = params[0]
    if node_id not in engine.KNOWN_NODE_IDS:
        raise ValueError("skuld-shared-unknown-task-node")
    return int(str(node_id) in state["missions"])


def _derive_meta(
    task: dict[str, Any], candidate_rows: dict[int, dict[str, int]]
) -> int:
    condition, need, params = _task_condition(task)
    if condition != _META_CONDITION or not params:
        raise ValueError("skuld-shared-invalid-meta-config")

    count = 0
    seen: set[int] = set()
    for task_id in params:
        if task_id not in _BASE_TASK_IDS or task_id in seen:
            raise ValueError("skuld-shared-invalid-meta-target")
        seen.add(task_id)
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
    user_level: Any = 1,
    limited_stop_time: Any = 0,
) -> list[dict[str, int]]:
    """Project monotonic Skuld task progress from the validated current mission map."""
    clean_state = engine.validate(state)
    timestamp = _uint32(now, "skuld-shared-invalid-now")
    if type(fresh) is not bool:
        raise ValueError("skuld-shared-invalid-fresh-flag")
    if type(limited) is not bool:
        raise ValueError("skuld-shared-invalid-limited-flag")
    level = _strict_int(user_level, "skuld-shared-invalid-user-level")
    if not 1 <= level <= 100:
        raise ValueError("skuld-shared-invalid-user-level")
    stop = _uint32(limited_stop_time, "skuld-shared-invalid-limited-stop-time")
    if limited and stop <= timestamp:
        raise ValueError("skuld-shared-invalid-limited-stop-time")
    if fresh and clean_state["origin"] != "fresh":
        raise ValueError("skuld-shared-fresh-origin-mismatch")

    current = _validate_rows(rows)
    candidates: dict[int, dict[str, int]] = {}

    for task_id in _BASE_TASK_IDS:
        task = _native_task(task_id)
        row = current.get(task_id)
        if row is None:
            if not fresh or not limited or not _unlocked(task, level):
                continue
            row = _new_row(task_id, stop)
        candidates[task_id] = row

    if limited:
        for task_id in _BASE_TASK_IDS:
            row = candidates.get(task_id)
            if row is None or not _can_advance(row, timestamp):
                continue
            task = _native_task(task_id)
            _task_condition(task)
            derived = _derive_base(task, clean_state)
            row["progress"] = max(row["progress"], min(task["need"], derived))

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
            _task_condition(task)
            derived = _derive_meta(task, candidates)
            row["progress"] = max(row["progress"], min(task["need"], derived))

    return [dict(candidates[task_id]) for task_id in sorted(candidates)]


__all__ = (
    "LIMITED_TASK_IDS",
    "RESIDENT_TASK_IDS",
    "RULES_DOCUMENT",
    "RULES_SHA256",
    "SKULD_TASK_IDS",
    "claimable",
    "limited_context",
    "project_tasks",
    "visible_rows",
)
