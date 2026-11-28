"""Pinned PC PT Scroll configuration and task facts."""
from __future__ import annotations

from hashlib import sha256
import json
from datetime import datetime, timedelta, timezone

from .h09_pt_scroll_data import (
    PT_SCROLL_CATALOG, PT_SCROLL_CATALOG_SHA256,
    PT_SCROLL_DROPS, PT_SCROLL_DROPS_SHA256,
    PT_SCROLL_ASSIGNMENTS, PT_SCROLL_ASSIGNMENTS_SHA256,
    PT_SCROLL_TIMED_ITEMS, PT_SCROLL_TIMED_ITEMS_SHA256,
    PT_SCROLL_ACTIVITY_WINDOWS, PT_SCROLL_ACTIVITY_WINDOWS_SHA256, NAVIGATION,
)

CATALOG = {int(key): value for key, value in PT_SCROLL_CATALOG.items()}
DROP_CFG = PT_SCROLL_DROPS
ASSIGNMENTS = {int(key): value for key, value in PT_SCROLL_ASSIGNMENTS.items()}
TIMED_ITEM_RULES = {int(key): value for key, value in PT_SCROLL_TIMED_ITEMS.items()}
ACTIVITY_WINDOWS = {int(key): value for key, value in PT_SCROLL_ACTIVITY_WINDOWS.items()}
TIMED_ITEM_ACTIVITY = {item_id: row["time"][1][0]
                       for item_id, row in TIMED_ITEM_RULES.items()
                       if row.get("type") == 6
                       and type(row.get("time")) is list and len(row["time"]) == 2
                       and row["time"][0] == 1 and type(row["time"][1]) is list
                       and len(row["time"][1]) == 1}
# AssignmentCfg 200043 exclusively grants PT Scroll currency 54037, and each
# enclosing PC PT Scroll activity window lists 200043 as its child. ItemCfg
# marks 54037 as time-configured but the extracted type-6 child-window table
# does not include this type-1 currency. The candidate therefore uses the
# active child's 11001 stop_time as an explicit local expiry compatibility rule.
PT_ACTIVITY_WINDOW_ITEMS = {stage['cost'][0]: group['task_activity_id']
    for group in CATALOG.values() for stage in group['stages'].values() if stage['mode'] == 2}
TIMED_ITEM_ACTIVITY.update(PT_ACTIVITY_WINDOW_ITEMS)

# Latest fixed PC period with complete assignment rows and no plot gate.
LOCAL_ACTIVITY_ID = 3624301
LOCAL_TIME = timezone(timedelta(hours=8))

def local_window(now):
    date = datetime.fromtimestamp(now, LOCAL_TIME) - timedelta(hours=5)
    start = date.replace(day=1,hour=5,minute=0,second=0,microsecond=0)
    end = (start + timedelta(days=32)).replace(day=1)
    return int(start.timestamp()), int(end.timestamp())

def activity_overlay(provider, now):
    rows = provider.get('activity_list', [])
    if any(is_open({11001:{'activity_list':[r]}},r['activity_id'],now) for r in rows if r['activity_id'] in CATALOG):
        return provider
    start,end = local_window(now)
    ids = (LOCAL_ACTIVITY_ID,*ACTIVITY_WINDOWS[LOCAL_ACTIVITY_ID]['sub_activity_list'])
    current = {r['activity_id']: r for r in rows}
    if any(current.get(i,{}).get('start_time',0) > now for i in ids):
        return provider
    updated = []
    for i in ids:
        theme,template,children = NAVIGATION[i]
        updated.append(dict(current.get(i,{}),activity_id=i,state=1,start_time=start,stop_time=end,
                            theme=theme,template=template,sub_activity_id_list=list(children)))
    return dict(provider,activity_list=[r for r in rows if r['activity_id'] not in ids]+updated)


def _uint(value: object, *, positive: bool = False) -> bool:
    return type(value) is int and (value >= 1 if positive else value >= 0) and value <= 0xFFFFFFFF
STAGE_DESTS = {int(dest): (activity_id, row)
               for activity_id, activity in CATALOG.items()
               for dest, row in activity["stages"].items()}
STAGE_IDS = {row["stage_id"]: (activity_id, int(dest), row)
             for activity_id, activity in CATALOG.items()
             for dest, row in activity["stages"].items()}
TASK_ACTIVITY_IDS = frozenset(row["task_activity_id"] for row in CATALOG.values())
TASK_ROWS = {task_id: row for task_id, row in ASSIGNMENTS.items()
             if row["activity_id"] in TASK_ACTIVITY_IDS}
TASKS_BY_ACTIVITY = {}
for task_id, row in TASK_ROWS.items():
    TASKS_BY_ACTIVITY.setdefault(row["activity_id"], {})[task_id] = row

CONFIG_SHA256 = PT_SCROLL_CATALOG_SHA256
DROP_SHA256 = PT_SCROLL_DROPS_SHA256
ASSIGNMENT_SHA256 = PT_SCROLL_ASSIGNMENTS_SHA256
LEGACY_RULES_DOCUMENT = {
    "upstream": "v5.0.6@3957bec5",
    "local_period": [LOCAL_ACTIVITY_ID, "calendar month at 05:00 UTC+8 when no captured period is open"],
    "config_sha256": CONFIG_SHA256,
    "drop_sha256": DROP_SHA256,
    "assignment_sha256": ASSIGNMENT_SHA256,
    "timed_item_config_sha256": PT_SCROLL_TIMED_ITEMS_SHA256,
    "pt_activity_window_items": PT_ACTIVITY_WINDOW_ITEMS,
    "activity_windows_sha256": PT_SCROLL_ACTIVITY_WINDOWS_SHA256,
    "activity_ids": sorted(CATALOG),
    "task_activity_ids": sorted(TASK_ACTIVITY_IDS),
    "task_rows": len(TASK_ROWS),
    "task_events": {
        "1": "actual login for the open PT Scroll activity; once per task period",
        "302": "amount of configured activity currency actually granted by PT battle drops",
        "350": "actual configured item spend in PT battle",
        "401": "one clear per matching configured hero in the accepted battle report",
        "410": "one clear for the matching configured native stage id",
    },
    "type": 61,
    "max_battle_times": 10,
    "ticket_clears_per_claim": 2,
    "equipment": "final-stage selected suit resolves to six-slot native prefab item IDs and shared item grant owner",
}
RULES_DOCUMENT = {
    **LEGACY_RULES_DOCUMENT,
    "task_events": {
        **LEGACY_RULES_DOCUMENT["task_events"],
        "401": "one successful clear of the exact configured mainline stage during the open PT activity window",
    },
}
# Existing projector snapshots use the historical fingerprint. Keep that
# replay key stable while exposing the corrected condition-401 meaning above.
RULES_SHA256 = sha256(json.dumps(
    LEGACY_RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def rotation(activity_id: int, now: int) -> dict:
    day = str((now - 316800 - 5 * 3600) // 86400 % 7 + 1)
    return CATALOG[activity_id]["rotation"][day]


def is_open(values: object, activity_id: int, now: int) -> bool:
    rows = values.get(11001, {}).get("activity_list") if type(values) is dict else None
    if type(rows) is not list:
        return False
    matches = [row for row in rows if type(row) is dict and row.get("activity_id") == activity_id]
    return (len(matches) == 1 and matches[0].get("state") == 1
            and matches[0].get("start_time", 0) <= now
            and (matches[0].get("stop_time", 0) == 0 or now < matches[0]["stop_time"]))


def task_events(transaction: object, _refunds: object = None) -> dict[int, int]:
    """Derive only supported task counters from an accepted native PT clear."""
    if type(transaction) is not dict or transaction.get("kind") not in (
            "pt_scroll_battle", "pt_scroll_login"):
        return {}
    request = transaction.get("request")
    activity_id = request.get("activity_id") if type(request) is dict else None
    if activity_id not in CATALOG:
        return {}
    assignment_id = CATALOG[activity_id]["task_activity_id"]
    if transaction["kind"] == "pt_scroll_login":
        return {task_id: 1 for task_id, task in TASKS_BY_ACTIVITY.get(assignment_id, {}).items()
                if task["condition"] == 1}
    stage = STAGE_IDS.get(transaction.get("target_id"))
    if stage is None or stage[0] != activity_id:
        return {}
    stage_row, times = stage[2], request.get("battle_times")
    if type(times) is not int or times < 1:
        return {}
    rewards = []
    reward_totals = {}
    if type(rewards) is list:
        for row in rewards:
            if type(row) is dict and type(row.get("id")) is int and type(row.get("num")) is int:
                reward_totals[row["id"]] = reward_totals.get(row["id"], 0) + row["num"]
    groups = request.get("drop_groups", [])
    for group in groups if type(groups) is list else []:
        if type(group) is list:
            for row in group:
                if type(row) is dict and type(row.get("id")) is int and type(row.get("num")) is int:
                    reward_totals[row["id"]] = reward_totals.get(row["id"], 0) + row["num"]
    result = {}
    for task_id, task in TASKS_BY_ACTIVITY.get(assignment_id, {}).items():
        condition, params = task["condition"], task.get("additional_parameter", [])
        if condition == 302 and type(params) is list and params:
            amount = reward_totals.get(params[0], 0)
        elif condition == 350 and type(params) is list and params and params[0] == stage_row["cost"][0]:
            amount = stage_row["cost"][1] * times
        # Condition 401 in this AssignmentCfg set names a mainline stage id,
        # not a PT battle hero. Its accepted event is projected from the
        # matching chapter_mainline_clear by h09_pt_scroll.Projector.
        elif condition == 410 and type(params) is list and params and params[0] == stage_row["stage_id"]:
            amount = times
        else:
            amount = 0
        if amount:
            result[task_id] = amount
    return result


def timed_material_rows(groups: object, activities: object, now: int,
                        parent_activity_id: int) -> list[dict]:
    """Bind configured temporary drop currencies to their real child window."""
    if type(groups) is not list or type(activities) is not list:
        return []
    totals = {}
    for group in groups:
        if type(group) is not list:
            continue
        for row in group:
            if type(row) is not dict or row.get("id") not in TIMED_ITEM_ACTIVITY:
                continue
            item_id, amount = row["id"], row.get("num")
            activity_id = TIMED_ITEM_ACTIVITY[item_id]
            parent = ACTIVITY_WINDOWS.get(parent_activity_id, {})
            if activity_id != parent_activity_id and activity_id not in parent.get("sub_activity_list", []) and (
                    activity_id != CATALOG[parent_activity_id]['task_activity_id'] or item_id not in PT_ACTIVITY_WINDOW_ITEMS):
                raise ValueError("pt-scroll-timed-item-not-in-activity")
            matches = [activity for activity in activities
                       if type(activity) is dict and activity.get("activity_id") == activity_id]
            if (len(matches) != 1 or matches[0].get("state") != 1
                    or not _uint(matches[0].get("start_time"))
                    or not _uint(matches[0].get("stop_time"), positive=True)
                    or matches[0]["start_time"] > now or matches[0]["stop_time"] <= now
                    or not _uint(amount, positive=True)):
                raise ValueError("pt-scroll-timed-item-window-invalid")
            key = item_id, activity_id, matches[0]["stop_time"]
            totals[key] = totals.get(key, 0) + amount
    return [{"id": item_id, "num": amount, "activity_id": activity_id,
             "time_valid": expires}
            for (item_id, activity_id, expires), amount in sorted(totals.items())]


__all__ = ["ASSIGNMENTS", "CATALOG", "DROP_CFG", "LEGACY_RULES_DOCUMENT", "RULES_DOCUMENT", "RULES_SHA256",
           "TIMED_ITEM_ACTIVITY", "TIMED_ITEM_RULES",
           "STAGE_DESTS", "STAGE_IDS", "TASK_ACTIVITY_IDS", "TASK_ROWS",
           "TASKS_BY_ACTIVITY", "task_events", "timed_material_rows", "rotation", "is_open"]
