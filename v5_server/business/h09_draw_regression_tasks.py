"""Window-scoped draw milestones displayed by RegressionCardTaskContent."""
from copy import deepcopy
from hashlib import sha256
import json


TASKS = {
    60101: {"condition": 700, "additional_parameter": (0,), "need": 10,
            "reward": ((19, 6),)},
    60102: {"condition": 700, "additional_parameter": (0,), "need": 30,
            "reward": ((40415, 50),)},
    60103: {"condition": 700, "additional_parameter": (0,), "need": 50,
            "reward": ((19, 4),)},
    60104: {"condition": 700, "additional_parameter": (0,), "need": 70,
            "reward": ((30074, 1),)},
}
TASK_IDS = frozenset(TASKS)
RULES_DOCUMENT = {
    "tasks": [[ident, row["condition"], list(row["additional_parameter"]),
               row["need"], [list(reward) for reward in row["reward"]]]
              for ident, row in sorted(TASKS.items())],
    "event": "accepted draw_execute request.rows count within the active personal return window",
    "initial_progress": "one bounded indexed role-journal query over [window_start,window_end); same-window rows are preserved",
    "claim": "one reward per row per return window; task_reward_return_window receipt key includes task_id and window_end; progress remains cumulative after claim",
    "legacy": "first admission preserves a captured complete_flag; expired windows reset claim flag",
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()

_UINT32_MAX = 0xFFFFFFFF


def _uint(value):
    return type(value) is int and 0 <= value <= _UINT32_MAX


def needs_admit(row, now, window_end):
    """Return whether a missing, legacy, or expired row needs this window."""
    if not _uint(now) or not _uint(window_end) or not now < window_end:
        raise ValueError("draw-regression-window-invalid")
    if row is None:
        return True
    expiry = row.get("expired_timestamp")
    if not _uint(expiry):
        raise ValueError("draw-regression-row-invalid")
    return expiry == 0 or (expiry <= now and expiry < window_end)


def admitted_row(task_id, existing, progress, preserve_source, now, window_end):
    """Validate an admission and return the task row for its new window."""
    if (task_id not in TASK_IDS or not _uint(progress)
            or type(preserve_source) is not bool
            or preserve_source and (existing is None or existing["expired_timestamp"] != 0)):
        raise ValueError("draw-regression-admit-invalid")
    if not needs_admit(existing, now, window_end):
        raise ValueError("draw-regression-admit-not-needed")
    return {
        "id": task_id,
        "progress": progress,
        "complete_flag": existing["complete_flag"] if preserve_source else 0,
        "expired_timestamp": window_end,
    }


def observe_draw(tasks, transaction):
    """Add accepted draw rows to each admitted task's active-window total."""
    from . import h08_draw_queries

    h08_draw_queries.validate_intent(transaction)
    if transaction["kind"] != "draw_execute":
        return []
    from . import h08_return_rewards_rules as return_rules

    timestamp = transaction["timestamp"]
    amount = len(transaction["request"]["rows"])
    duration = return_rules.TRIGGER_TIME_DAYS[2] * 86400
    changed = []
    for task_id in sorted(TASK_IDS):
        row = tasks.get(task_id)
        if (row is None or row["expired_timestamp"] == 0
                or not row["expired_timestamp"] - duration <= timestamp < row["expired_timestamp"]):
            continue
        progress = min(_UINT32_MAX, row["progress"] + amount)
        if progress == row["progress"]:
            continue
        updated = dict(row, progress=progress)
        tasks[task_id] = updated
        changed.append(deepcopy(updated))
    return changed


def claimable(row, now, window_end):
    from . import h08_return_rewards_rules as return_rules

    duration = return_rules.TRIGGER_TIME_DAYS[2] * 86400
    return (type(row) is dict and _uint(now) and _uint(window_end)
            and row.get("expired_timestamp") == window_end
            and window_end - duration <= now < window_end)


def visible_rows(tasks, earlier_batches, last_batch, now):
    """Merge only this window's four native regression rows without duplicates."""
    visible = {}
    for task_id in sorted(TASK_IDS):
        row = tasks.get(task_id)
        if row is None:
            continue
        if now is not None and not claimable(row, now, row["expired_timestamp"]):
            continue
        visible[task_id] = row
    batches = (*earlier_batches, last_batch)
    for batch in batches:
        batch[:] = [row for row in batch if row.get("id") not in TASK_IDS]
    if batches:
        batches[0][:0] = [deepcopy(visible[task_id]) for task_id in sorted(visible)]
    return last_batch
