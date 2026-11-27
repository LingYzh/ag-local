"""Kadas task rules verified against the fixed PC assignment tables."""
from hashlib import sha256
import json
from types import MappingProxyType

from v5_server.business import h09_kadas_race as race

from v5_server.business.h09_kadas_data import TASK_ROWS, TASK_SOURCE_SHA256

TASKS = MappingProxyType({row["id"]: row for row in TASK_ROWS})
TASK_IDS = frozenset(TASKS)
LIMITED_TASK_IDS = race.LIMITED_TASKS
SOURCE_SHA256 = TASK_SOURCE_SHA256
PARENT_ACTIVITY = race.PARENT_ACTIVITY

from v5_server.business.h08_item_grant_rules import ITEM_RULES
_sources = {}
for _row in TASKS.values():
    for _item, _amount in _row["reward"]:
        _item_type = ITEM_RULES[_item]["type"]
        if _item_type == 1:
            _sources[_item] = 15009
        elif _item_type in (6, 20):
            _sources[_item] = 17009
ITEM_SOURCES = MappingProxyType(_sources)
PROFILE_TASK_REWARDS = MappingProxyType({
    50202002: ((8020, 1),),
    50202003: ((2200115, 1),),
    50202004: ((2950, 1),),
    50202005: ((9022, 1),),
    50202112: ((7031, 1),),
})

RULES_DOCUMENT = {
    "format": 1,
    "source_sha256": SOURCE_SHA256,
    "source_rows": len(TASKS),
    "limited_ids": sorted(LIMITED_TASK_IDS),
    "tasks": [[ident, row["type"], row["condition"], row["need"], row["activity_id"],
                list(row["additional_parameter"]), [list(pair) for pair in row["reward"]]]
               for ident, row in sorted(TASKS.items())],
    "profile_task_rewards": [[ident, item, amount]
        for ident, rows in sorted(PROFILE_TASK_REWARDS.items()) for item, amount in rows],
    "item_sources": sorted(ITEM_SOURCES.items()),
    "legacy_statistics": "Use max of capped 423006/423004 task rows as a lower bound; never sum tier rows.",
    "limited": "IDs in kadas_contract.limited_tasks require active parent activity 4310001.",
    "missing_rows": "Never synthesize inherited task rows or infer that a missing reward was unclaimed.",
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
    separators=(",", ":"), ensure_ascii=True).encode("ascii")).hexdigest()


def limited_context(activities, now):
    if type(now) is not int or type(activities) is not dict or type(activities.get("activity_list")) is not list:
        return False
    for row in activities["activity_list"]:
        if type(row) is not dict or row.get("activity_id") != PARENT_ACTIVITY:
            continue
        state = row.get("state", 0)
        start = row.get("start_time", 0)
        stop = row.get("stop_time", 0)
        if (type(state) is int and state == 1 and type(start) is int and type(stop) is int
                and start <= now < stop):
            return True
    return False


def visible_rows(rows, activities, now):
    if limited_context(activities, now):
        return rows
    return [row for row in rows if type(row) is not dict or row.get("id") not in LIMITED_TASK_IDS]


def require_claimable(task_id, activities, now):
    if task_id in LIMITED_TASK_IDS and not limited_context(activities, now):
        raise ValueError("kadas-task-inactive")


def _progress_values(state):
    if type(state) is not dict:
        raise ValueError("kadas-task-state-invalid")
    mission_set = frozenset(state["mission_list"])
    unlocked_bodies, unlocked_options = race.unlocked(state["mission_list"])
    return mission_set, unlocked_bodies, unlocked_options


def transition_progress(transaction, proof, task_rows, now):
    from v5_server.business.h09_kadas_race import validate_transition_request
    from v5_server.business import h09_kadas_projector as projector
    accepted = validate_transition_request(transaction, proof, proof.get("after_projector") if type(proof) is dict else None)
    if accepted._effects.get("action") != "settle":
        return {}
    state = accepted._state
    mission_set, unlocked_bodies, unlocked_options = _progress_values(state)
    activities = proof.get("values", {}).get(11001, {"activity_list": []})
    limited_active = limited_context(activities, now)
    values = {}
    for ident, row in TASKS.items():
        if row["condition"] == 501 or (ident in LIMITED_TASK_IDS and not limited_active):
            continue
        params = row["additional_parameter"]
        condition = row["condition"]
        need = row["need"]
        value = None
        if condition == 423001 and need == 1 and len(params) == 1:
            value = int(params[0] in mission_set)
        elif condition == 423002 and params and set(params) <= {1, 2, 3}:
            value = sum(1 for item in unlocked_options if race.OPTIONS[item]["item_type"] in params)
            if 3 in params:
                value += len(unlocked_bodies)
        elif condition == 423003 and need == 1 and len(params) == 1 and params[0] > 0:
            value = int(state["max_score"] >= params[0])
        elif condition == 423004 and len(params) == 1:
            value = state["kills"].get(str(params[0]), 0)
        elif condition == 423006 and not params:
            value = state["points"]
        if value is not None:
            values[ident] = min(need, value)
    return values


def aggregate_progress(transaction, proof, task_rows, now):
    from v5_server.business.h09_kadas_race import validate_transition_request
    accepted = validate_transition_request(transaction, proof,
        proof.get("after_projector") if type(proof) is dict else None)
    if accepted._effects.get("action") != "settle":
        return {}
    activities = proof.get("values", {}).get(11001, {"activity_list": []})
    if not limited_context(activities, now):
        return {}
    result = {}
    completed_cache = {}
    for ident, row in TASKS.items():
        if row["condition"] != 501 or ident not in LIMITED_TASK_IDS:
            continue
        children = tuple(row["additional_parameter"])
        if children not in completed_cache:
            completed = 0
            for child in children:
                config = TASKS.get(child)
                current = task_rows.get(child)
                if config is None or type(current) is not dict:
                    continue
                if (current.get("progress", 0) >= config["need"]
                        or current.get("complete_flag", 0) == 1):
                    completed += 1
            completed_cache[children] = completed
        result[ident] = min(row["need"], completed_cache[children])
    return result
