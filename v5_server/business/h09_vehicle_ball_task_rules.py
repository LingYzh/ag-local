"""VehicleBall task progress and limited-activity visibility rules."""
from hashlib import sha256
import json
from types import MappingProxyType

from v5_server.business import h09_vehicle_ball as engine
from v5_server.business import h09_vehicle_ball_rules as rules
from v5_server.business.h09_vehicle_ball_projector import RULES_SHA256 as PROJECTOR_RULES_SHA256

TASKS = rules.TASKS
TASK_IDS = rules.TASK_IDS
RESIDENT_TASK_IDS = rules.RESIDENT_TASK_IDS
LIMITED_TASK_IDS = rules.LIMITED_TASK_IDS
ITEM_SOURCES = rules.ITEM_SOURCES
PROFILE_TASK_REWARDS = rules.PROFILE_TASK_REWARDS
_PROFILE_ITEMS = frozenset(item for rewards in PROFILE_TASK_REWARDS.values()
                           for item, _amount in rewards)

RULES_DOCUMENT = {
    "format": 1,
    "kind": "vehicle_ball_task_progress_v1",
    "engine_rules_sha256": rules.RULES_SHA256,
    "projector_rules_sha256": PROJECTOR_RULES_SHA256,
    "resident_task_ids": sorted(RESIDENT_TASK_IDS),
    "limited_task_ids": sorted(LIMITED_TASK_IDS),
    "progress": "condition422001=cleared stage; 422002=unlocked rewardable buffs; 422003=merges; 422004=kills; condition501=count completed dependencies",
    "legacy": "422003 contributes a merge lower bound; 422004 is never treated as a kill baseline",
    "limited_window": "only parent activity 4210001 state1 with start_time<=now<stop_time",
    "task_profile_rewards": [[ident, [list(item) for item in rewards]]
                              for ident, rewards in sorted(PROFILE_TASK_REWARDS.items())],
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
    separators=(",", ":"), ensure_ascii=True).encode("ascii")).hexdigest()


def limited_active(activities, now) -> bool:
    if (type(activities) is not dict or type(activities.get("activity_list")) is not list
            or type(now) is not int or now < 0):
        return False
    parents = [row for row in activities["activity_list"]
               if type(row) is dict and row.get("activity_id") == rules.PARENT_ACTIVITY_ID]
    if len(parents) != 1:
        return False
    row = parents[0]
    start, stop = row.get("start_time"), row.get("stop_time")
    return (type(row.get("state")) is int and row["state"] == 1
            and type(start) is int and type(stop) is int and 0 <= start <= now < stop)


def claimable(task_id, activities, now) -> bool:
    return task_id not in LIMITED_TASK_IDS or limited_active(activities, now)


def visible_rows(rows, activities, now):
    if type(rows) is not list:
        raise ValueError("vehicle-ball-task-rows-invalid")
    if limited_active(activities, now):
        return rows
    return [row for row in rows if type(row) is not dict or row.get("id") not in LIMITED_TASK_IDS]


def transition_progress(transaction, proof):
    from v5_server.business.h09_vehicle_ball_receipts import validate_transition
    accepted = validate_transition(transaction, proof)
    action = accepted._effects["action"]
    if action not in (engine.ACTION_SETTLE, engine.ACTION_UNLOCK_BUFF):
        return {}
    state = accepted._state
    cleared = frozenset(state["stages"])
    rewardable_buffs = sum(row["key"] in rules.REWARDABLE_BUFF_IDS
                           for row in state["unlock_buffs"])
    result = {}
    for ident, row in TASKS.items():
        condition = row["condition"]
        params = row["additional_parameter"]
        if condition == rules.CONDITION_CLEAR_STAGE:
            result[ident] = int(type(params) is list and len(params) == 1 and params[0] in cleared)
        elif condition == rules.CONDITION_REWARDABLE_BUFFS:
            result[ident] = rewardable_buffs
        elif condition == rules.CONDITION_MERGES:
            result[ident] = state["merges"]
        elif condition == rules.CONDITION_KILLS:
            result[ident] = state["kills"]
    return result


__all__ = ["TASKS", "TASK_IDS", "RESIDENT_TASK_IDS", "LIMITED_TASK_IDS",
    "ITEM_SOURCES", "PROFILE_TASK_REWARDS", "RULES_DOCUMENT", "RULES_SHA256",
    "limited_active", "claimable", "visible_rows", "transition_progress"]
