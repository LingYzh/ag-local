"""Pure Core Challenge stage, activity-window, and 11304 claim scope.

This module consumes only the existing in-memory Core catalog and condition
catalog. It does not read files, store progress, award rewards, or interpret
score, affix, team, or badge conditions.
"""
from copy import deepcopy
from types import MappingProxyType
from uuid import UUID

from . import h09_core_verification_conditions as conditions
from . import h09_core_verification_data as catalog


ACTIVITY_COMMAND = 11001
MODE_BATTLE_TYPES = MappingProxyType({1: 88, 2: 90, 3: 91, 4: 93})
MODE_STAGE_COUNTS = MappingProxyType({1: 15, 2: 9, 3: 8, 4: 24})
_UINT32_MAX = 0xFFFFFFFF
_WINDOW_FIELDS = frozenset({
    "mode",
    "child_activity_id",
    "parent_activity_id",
    "absolute_start",
    "window_stop",
    "source_command",
})


def _strict_int(value, label, *, minimum=0, maximum=_UINT32_MAX):
    if type(value) is not int:
        raise TypeError(label + "-must-be-integer")
    if value < minimum or value > maximum:
        raise ValueError(label + "-out-of-range")
    return value


def _catalog_int(value, label, *, minimum=1):
    try:
        return _strict_int(value, label, minimum=minimum)
    except (TypeError, ValueError) as error:
        raise RuntimeError("core-challenge-catalog-" + label) from error


def _activity_children(row, activity_id):
    children = row.get("sub_activity_list")
    if type(children) is dict and not children:
        return ()
    if type(children) is not list:
        raise RuntimeError("core-challenge-catalog-activity-children-invalid")
    parsed = tuple(
        _catalog_int(child, "activity-child-id") for child in children
    )
    if len(parsed) != len(set(parsed)) or activity_id in parsed:
        raise RuntimeError("core-challenge-catalog-activity-children-duplicate")
    return parsed


def _build_activity_parents():
    parents_by_child = {}
    activities = {}
    for activity_id in sorted(catalog.ACTIVITY_IDS):
        activity_id = _catalog_int(activity_id, "activity-id")
        row = catalog.get_activity(activity_id)
        if type(row) is not dict or row.get("id") != activity_id:
            raise RuntimeError("core-challenge-catalog-activity-row-invalid")
        template = _catalog_int(row.get("activity_template"), "activity-template")
        children = _activity_children(row, activity_id)
        activities[activity_id] = {"template": template, "children": children}
        for child in children:
            parents_by_child.setdefault(child, []).append(activity_id)

    return activities, {
        child: tuple(sorted(set(parents)))
        for child, parents in parents_by_child.items()
    }


def _build_stage_identities(activities, parent_by_child):
    if set(catalog.CHALLENGE_MODE_STAGE_IDS) != set(MODE_BATTLE_TYPES):
        raise RuntimeError("core-challenge-catalog-mode-set-invalid")

    identities = []
    by_key = {}
    by_stage = {}
    by_mode_child = {}
    children_by_mode_parent = {}

    for mode in sorted(MODE_BATTLE_TYPES):
        stage_ids = catalog.CHALLENGE_MODE_STAGE_IDS[mode]
        if len(stage_ids) != MODE_STAGE_COUNTS[mode]:
            raise RuntimeError("core-challenge-catalog-stage-count-invalid")

        for stage_id in sorted(stage_ids):
            stage_id = _catalog_int(stage_id, "stage-id")
            row = catalog.get_challenge_stage(mode, stage_id)
            native_mode = row.get("native_mode") if type(row) is dict else None
            native_battle = row.get("native_battle") if type(row) is dict else None
            if type(native_mode) is not dict or type(native_battle) is not dict:
                raise RuntimeError("core-challenge-catalog-stage-row-invalid")

            child = _catalog_int(native_mode.get("activity_id"), "stage-activity-id")
            battle_type = _catalog_int(native_battle.get("type"), "battle-type")
            child_config = activities.get(child)
            parents = parent_by_child.get(child, ())
            parent = parents[0] if len(parents) == 1 else None
            parent_config = activities.get(parent)
            if (native_mode.get("stage_id") != stage_id
                    or native_battle.get("id") != stage_id
                    or battle_type != MODE_BATTLE_TYPES[mode]
                    or child_config is None or parent is None or parent_config is None
                    or child not in parent_config["children"]):
                raise RuntimeError("core-challenge-catalog-stage-identity-invalid")

            identity = (mode, stage_id, battle_type, child, parent)
            if stage_id in by_stage or (mode, stage_id) in by_key:
                raise RuntimeError("core-challenge-catalog-stage-duplicate")
            identities.append(identity)
            by_key[(mode, stage_id)] = identity
            by_stage[stage_id] = identity
            by_mode_child.setdefault((mode, child), []).append(stage_id)
            children_by_mode_parent.setdefault((mode, parent), set()).add(child)

    expected_count = sum(MODE_STAGE_COUNTS.values())
    if len(identities) != expected_count:
        raise RuntimeError("core-challenge-catalog-total-stage-count-invalid")

    return (
        tuple(identities),
        by_key,
        by_stage,
        {key: tuple(value) for key, value in by_mode_child.items()},
        {key: frozenset(value) for key, value in children_by_mode_parent.items()},
    )


def _validate_reward_pairs(rewards, label):
    if type(rewards) is not list or not rewards:
        raise RuntimeError("core-challenge-catalog-" + label + "-reward-invalid")
    for pair in rewards:
        if type(pair) is not list or len(pair) != 2:
            raise RuntimeError("core-challenge-catalog-" + label + "-reward-pair-invalid")
        _catalog_int(pair[0], label + "-reward-item")
        _catalog_int(pair[1], label + "-reward-count")


def _build_11304_tasks(by_stage):
    tasks = {}
    stages = set()
    for task_id in sorted(catalog.CHALLENGE_REWARD_IDS):
        task_id = _catalog_int(task_id, "task-id")
        reward_row = catalog.get_challenge_reward(task_id)
        if (type(reward_row) is not dict or reward_row.get("task_id") != task_id
                or type(reward_row.get("condition")) is not int):
            raise RuntimeError("core-challenge-catalog-task-row-invalid")
        condition = conditions.get_condition(reward_row["condition"])
        if type(condition) is not dict or condition.get("type") != 11304:
            continue

        params = condition.get("params")
        if type(params) is not list or len(params) != 1:
            raise RuntimeError("core-challenge-catalog-11304-params-invalid")
        stage_id = _catalog_int(params[0], "11304-stage-id")
        identity = by_stage.get(stage_id)
        if identity is None:
            raise RuntimeError("core-challenge-catalog-11304-stage-unmapped")
        mode, _, battle_type, child, parent = identity
        if reward_row.get("activity_id") != child:
            raise RuntimeError("core-challenge-catalog-11304-activity-mismatch")

        closure = conditions.get_condition_closure(reward_row["condition"])
        references = closure.get("stage_references") if type(closure) is dict else None
        if (type(references) is not list or len(references) != 1
                or references[0].get("mode") != mode
                or references[0].get("stage_id") != stage_id
                or references[0].get("battle_type") != battle_type
                or references[0].get("activity_id") != child):
            raise RuntimeError("core-challenge-catalog-11304-closure-mismatch")

        if stage_id in stages:
            raise RuntimeError("core-challenge-catalog-11304-stage-duplicate")
        _validate_reward_pairs(reward_row.get("reward"), "11304")
        stages.add(stage_id)
        tasks[task_id] = {
            "task_id": task_id,
            "condition_id": reward_row["condition"],
            "condition_type": 11304,
            "mode": mode,
            "stage_id": stage_id,
            "battle_type": battle_type,
            "child_activity_id": child,
            "parent_activity_id": parent,
            "reward": deepcopy(reward_row["reward"]),
        }

    if (len(tasks) != sum(MODE_STAGE_COUNTS.values())
            or stages != set(by_stage)):
        raise RuntimeError("core-challenge-catalog-11304-closure-incomplete")
    return tasks


(
    _ACTIVITIES,
    _PARENT_BY_CHILD,
) = _build_activity_parents()
(
    _STAGE_IDENTITIES,
    _STAGE_BY_KEY,
    _STAGE_BY_ID,
    _STAGES_BY_MODE_CHILD,
    _CHILDREN_BY_MODE_PARENT,
) = _build_stage_identities(_ACTIVITIES, _PARENT_BY_CHILD)
_11304_TASKS = _build_11304_tasks(_STAGE_BY_ID)


def get_stage_identity(mode, stage_id):
    """Return the exact (mode, stage_id, battle_type, child, parent) tuple."""
    mode = _strict_int(mode, "core-challenge-mode", minimum=1)
    stage_id = _strict_int(stage_id, "core-challenge-stage-id", minimum=1)
    return _STAGE_BY_KEY.get((mode, stage_id))


def get_stage_identities(mode=None):
    """Return the detached closed directory, optionally for one mode."""
    if mode is None:
        return tuple(_STAGE_IDENTITIES)
    mode = _strict_int(mode, "core-challenge-mode", minimum=1)
    if mode not in MODE_BATTLE_TYPES:
        raise ValueError("core-challenge-unknown-mode")
    return tuple(identity for identity in _STAGE_IDENTITIES if identity[0] == mode)


def get_clear_task_ids(mode, child):
    return tuple(sorted(task_id for task_id, row in _11304_TASKS.items()
                        if (row['mode'], row['child_activity_id']) == (mode, child)))


def _resolve_child_activity(mode, activity_id, *, for_reward):
    if mode not in MODE_BATTLE_TYPES:
        raise ValueError("core-challenge-unknown-mode")
    child_ids = {
        identity[3] for identity in _STAGE_IDENTITIES if identity[0] == mode
    }
    if activity_id in child_ids:
        return activity_id
    if mode == 4 and for_reward:
        children = _CHILDREN_BY_MODE_PARENT.get((mode, activity_id), frozenset())
        if len(children) == 1:
            return next(iter(children))
    raise ValueError("core-challenge-activity-out-of-scope")


def _activity_window_row(activity_id, row, now):
    activity = catalog.get_activity(activity_id)
    if type(activity) is not dict or activity.get("id") != activity_id:
        raise ValueError("core-challenge-activity-config-unavailable")
    expected_template = _strict_int(
        activity.get("activity_template"), "core-challenge-config-template",
        minimum=1,
    )
    template = _strict_int(row.get("template"), "core-challenge-template", minimum=1)
    if template != expected_template:
        raise ValueError("core-challenge-activity-template-mismatch")

    state = _strict_int(row.get("state"), "core-challenge-activity-state")
    start = _strict_int(row.get("start_time"), "core-challenge-activity-start")
    stop = _strict_int(row.get("stop_time"), "core-challenge-activity-stop")
    if state != 1:
        raise ValueError("core-challenge-activity-closed")
    if start > now:
        raise ValueError("core-challenge-activity-not-started")
    if stop != 0 and now >= stop:
        raise ValueError("core-challenge-activity-expired")
    if stop != 0 and start >= stop:
        raise ValueError("core-challenge-activity-window-empty")
    return start, stop


def active_window(mode, activity_id, activity_provider, now, *, for_reward=False):
    """Resolve an active parent/child intersection from provider 11001.

    Battle entry uses the exact stage child ID. Mode 4 rewards can also use
    their matching parent ID by passing for_reward=True.
    The returned window is scope metadata; add the save ID before passing it to
    clear_claim. Mode 4 multi-team clears must already be confirmed by the
    caller before their stage ID is included in settled_stage_ids.
    """
    mode = _strict_int(mode, "core-challenge-mode", minimum=1)
    activity_id = _strict_int(
        activity_id, "core-challenge-activity-id", minimum=1,
    )
    now = _strict_int(now, "core-challenge-now")
    if type(for_reward) is not bool:
        raise TypeError("core-challenge-reward-scope-must-be-bool")
    child = _resolve_child_activity(mode, activity_id, for_reward=for_reward)
    parents = {
        identity[4]
        for identity in _STAGE_IDENTITIES
        if identity[0] == mode and identity[3] == child
    }
    if len(parents) != 1:
        raise ValueError("core-challenge-activity-parent-ambiguous")
    parent = next(iter(parents))

    if (type(activity_provider) is not dict
            or type(activity_provider.get("activity_list")) is not list):
        raise ValueError("core-challenge-activity-source-unavailable")

    rows_by_id = {}
    for row in activity_provider["activity_list"]:
        if type(row) is not dict:
            raise ValueError("core-challenge-activity-row-invalid")
        ident = _strict_int(
            row.get("activity_id"), "core-challenge-activity-row-id", minimum=1,
        )
        if ident in rows_by_id:
            raise ValueError("core-challenge-activity-row-duplicate")
        rows_by_id[ident] = row

    parent_row = rows_by_id.get(parent)
    child_row = rows_by_id.get(child)
    if parent_row is None or child_row is None:
        raise ValueError("core-challenge-activity-scope-missing")

    parent_start, parent_stop = _activity_window_row(parent, parent_row, now)
    child_start, child_stop = _activity_window_row(child, child_row, now)
    absolute_start = max(parent_start, child_start)
    finite_stops = [stop for stop in (parent_stop, child_stop) if stop != 0]
    window_stop = min(finite_stops) if finite_stops else 0
    if (absolute_start > now
            or window_stop != 0 and now >= window_stop
            or window_stop != 0 and absolute_start >= window_stop):
        raise ValueError("core-challenge-activity-intersection-closed")

    return {
        "mode": mode,
        "child_activity_id": child,
        "parent_activity_id": parent,
        "absolute_start": absolute_start,
        "window_stop": window_stop,
        "source_command": ACTIVITY_COMMAND,
    }


def _validate_window(window):
    if type(window) is not dict:
        raise TypeError("core-challenge-window-must-be-dict")
    fields = set(window)
    if fields not in (_WINDOW_FIELDS, _WINDOW_FIELDS | {"save_id"}):
        raise ValueError("core-challenge-window-shape-invalid")
    mode = _strict_int(window.get("mode"), "core-challenge-window-mode", minimum=1)
    child = _strict_int(
        window.get("child_activity_id"), "core-challenge-window-child", minimum=1,
    )
    parent = _strict_int(
        window.get("parent_activity_id"), "core-challenge-window-parent", minimum=1,
    )
    absolute_start = _strict_int(
        window.get("absolute_start"), "core-challenge-window-start",
    )
    window_stop = _strict_int(
        window.get("window_stop"), "core-challenge-window-stop",
    )
    source_command = _strict_int(
        window.get("source_command"), "core-challenge-window-source", minimum=1,
    )
    if mode not in MODE_BATTLE_TYPES or source_command != ACTIVITY_COMMAND:
        raise ValueError("core-challenge-window-source-invalid")
    if (window_stop != 0 and absolute_start >= window_stop
            or (mode, parent) not in _CHILDREN_BY_MODE_PARENT
            or child not in _CHILDREN_BY_MODE_PARENT[(mode, parent)]):
        raise ValueError("core-challenge-window-scope-invalid")
    return mode, child, parent, absolute_start, window_stop


def _canonical_save_id(value):
    if type(value) is not str:
        raise TypeError("core-challenge-save-id-must-be-string")
    try:
        parsed = UUID(value)
    except ValueError as error:
        raise ValueError("core-challenge-save-id-invalid") from error
    if parsed.version != 4 or str(parsed) != value:
        raise ValueError("core-challenge-save-id-invalid")
    return value


def _clean_settled_stages(settled_stage_ids, mode, child, parent):
    if type(settled_stage_ids) not in (list, tuple, set, frozenset):
        raise TypeError("core-challenge-settled-stages-invalid")
    values = []
    for stage_id in settled_stage_ids:
        stage_id = _strict_int(
            stage_id, "core-challenge-settled-stage-id", minimum=1,
        )
        identity = _STAGE_BY_ID.get(stage_id)
        if identity is None:
            raise ValueError("core-challenge-settled-stage-unknown")
        if identity[0] != mode or identity[3] != child or identity[4] != parent:
            raise ValueError("core-challenge-settled-stage-out-of-scope")
        values.append(stage_id)
    if len(values) != len(set(values)):
        raise ValueError("core-challenge-settled-stage-duplicate")
    return frozenset(values)


def clear_claim(window, task_id, settled_stage_ids, *, save_id=None):
    """Resolve one 11304 award from confirmed clears in the same event scope.

    The caller supplies stage IDs only after settlement has durably confirmed
    them. For Mode 4, that confirmation must represent the real all-team clear;
    this pure qualifier does not infer or simulate team completion. Keep the
    returned receipt identity across stage resets.

    A save ID may be supplied as a keyword or attached to the window returned
    by active_window. The identity is scoped by save, mode, child activity,
    absolute intersected window start, and task ID.
    """
    mode, child, parent, absolute_start, _window_stop = _validate_window(window)
    window_save_id = window.get("save_id")
    if save_id is None:
        save_id = window_save_id
    elif window_save_id is not None and save_id != window_save_id:
        raise ValueError("core-challenge-save-id-conflict")
    if save_id is None:
        raise ValueError("core-challenge-save-id-required")
    save_id = _canonical_save_id(save_id)
    task_id = _strict_int(task_id, "core-challenge-task-id", minimum=1)

    reward_row = catalog.get_challenge_reward(task_id)
    if type(reward_row) is not dict or reward_row.get("task_id") != task_id:
        raise ValueError("core-challenge-task-unknown")
    condition_id = reward_row.get("condition")
    if type(condition_id) is not int:
        raise ValueError("core-challenge-task-condition-invalid")
    condition = conditions.get_condition(condition_id)
    if type(condition) is not dict:
        raise ValueError("core-challenge-task-condition-undefined")
    if condition.get("type") != 11304:
        raise ValueError("core-challenge-task-condition-unsupported")

    task = _11304_TASKS.get(task_id)
    if task is None:
        raise ValueError("core-challenge-task-11304-unmapped")
    if (task["mode"] != mode or task["child_activity_id"] != child
            or task["parent_activity_id"] != parent
            or reward_row.get("activity_id") != child):
        raise ValueError("core-challenge-task-out-of-scope")

    settled = _clean_settled_stages(settled_stage_ids, mode, child, parent)
    if task["stage_id"] not in settled:
        raise ValueError("core-challenge-task-stage-not-settled")

    return {
        "task_id": task_id,
        "condition_id": condition_id,
        "condition_type": 11304,
        "mode": mode,
        "stage_id": task["stage_id"],
        "child_activity_id": child,
        "reward": deepcopy(task["reward"]),
        "receipt_identity": [
            "core-cl-11304-award-v1",
            save_id,
            mode,
            child,
            absolute_start,
            task_id,
        ],
    }


__all__ = (
    "ACTIVITY_COMMAND",
    "MODE_BATTLE_TYPES",
    "MODE_STAGE_COUNTS",
    "active_window",
    "clear_claim",
    "get_stage_identities",
    "get_stage_identity",
)
