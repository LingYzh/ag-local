"""Pure H07 task claim rules extracted from the current client tables.

Rewards use the current task tables and the bound snapshot period. Projections
operate on private copies and RPC persistence uses the existing atomic ledger.
"""
from __future__ import annotations

import copy
import hashlib
import json
from typing import Any


SOURCE_SHA256 = {
    "bundle": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
    "AssignmentCfg.lua": "732fa4fca90d5422097eac5f947f103dc4c892741d61d869c9dbc6307c097612",
    "ItemCfg.lua": "dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09",
    "TaskAction.lua": "8f92fd78241a3c5a6cbfbcf4a9a59c4f9a5eb1deed5e8b074cde0ce8bff21e66",
    "TaskData2.lua": "cdb0d0e0c9695ec544eb0d3db8eeeb441b5c7d9ad4b87c90345db761169dafb6",
    "hall-navigation-capture": "8cbef2a58f20fe9044f52035165bb53fdb3183721937d6fa2bd9373f7e9bc169",
}

# AssignmentCfg rows with type=5, activity_id=0, and only ItemCfg namespaces
# validated for local application: type 1 via SC15009 and type 6 via SC17009.
# Tuple layout is (task_type, need, ((item_id, amount), ...), activity_id).
TASK_RULES: dict[int, tuple[int, int, tuple[tuple[int, int], ...], int]] = {
    100001: (5, 1, ((35, 20), (2, 500), (40103, 1)), 0),
    100003: (5, 2, ((35, 50), (2, 500), (40203, 1)), 0),
    100005: (5, 2, ((35, 30), (2, 500), (40103, 1)), 0),
    100006: (5, 4, ((35, 60), (2, 500), (40203, 1)), 0),
    100007: (5, 1, ((35, 30), (2, 500), (40203, 1)), 0),
    100008: (5, 500, ((35, 80), (2, 500), (40103, 1)), 0),
    100009: (5, 5, ((35, 200), (2, 500), (40103, 1)), 0),
    100012: (5, 1000, ((35, 150), (2, 500), (40803, 1)), 0),
    100013: (5, 20000, ((35, 40), (2, 500), (40803, 1)), 0),
    100014: (5, 50000, ((35, 40), (2, 500), (40202, 1)), 0),
    100015: (5, 5, ((35, 30), (2, 500), (40202, 1)), 0),
    100016: (5, 20000, ((35, 40), (2, 500), (40202, 1)), 0),
    100017: (5, 1, ((35, 30), (2, 500), (40202, 1)), 0),
    100018: (5, 100, ((40604, 1),), 0),
}

# Only the current type=11, condition=500, activity_id=0 weekly milestone.
MILESTONE_RULES: dict[int, tuple[int]] = {120002: (5,)}

# ItemCfg namespace to the existing initialization provider that carries it.
ITEM_SOURCES: dict[int, int] = {
    2: 15009,
    35: 15009,
    40103: 17009,
    40202: 17009,
    40203: 17009,
    40604: 17009,
    40803: 17009,
}

_UINT32_MAX = 0xFFFFFFFF
_TASK_FIELDS = frozenset({"id", "progress", "complete_flag", "expired_timestamp"})


def _rules_metadata() -> dict[str, Any]:
    return {
        "task_rules": [
            [task_id, task_type, need, [list(item) for item in reward], activity_id]
            for task_id, (task_type, need, reward, activity_id) in sorted(TASK_RULES.items())
        ],
        "milestone_rules": [[task_id, *rule] for task_id, rule in sorted(MILESTONE_RULES.items())],
        "item_sources": [[item_id, source] for item_id, source in sorted(ITEM_SOURCES.items())],
        "task_state_fields": sorted(_TASK_FIELDS),
        "milestone_increment": 1,
        "milestone_saturates_at_need": True,
        "claim_sets_complete_flag": 1,
        "supported_reward_item_types": [1, 6],
        "claim_within_bound_snapshot_week": True,
    }


RULES_SHA256 = hashlib.sha256(
    json.dumps(_rules_metadata(), sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
).hexdigest()


def _fail(code: str) -> None:
    raise ValueError(f"task-{code}")


def _uint(value: Any, code: str, *, positive: bool = False) -> int:
    if type(value) is not int or value < (1 if positive else 0) or value > _UINT32_MAX:
        _fail(code)
    return value


def _task_row(value: Any) -> dict[str, int]:
    if type(value) is not dict or set(value) != _TASK_FIELDS:
        _fail("row-shape")
    row = {
        "id": _uint(value["id"], "row-id", positive=True),
        "progress": _uint(value["progress"], "row-progress"),
        "complete_flag": _uint(value["complete_flag"], "row-complete-flag"),
        "expired_timestamp": _uint(value["expired_timestamp"], "row-expiry"),
    }
    if row["complete_flag"] not in (0, 1):
        _fail("row-complete-flag")
    return row


def initial_task_state(values: Any) -> dict[int, dict[str, int]]:
    """Validate and copy assignment_info rows into an id-keyed state map."""
    if type(values) is not list:
        _fail("initial-list")
    state: dict[int, dict[str, int]] = {}
    for value in values:
        row = _task_row(value)
        task_id = row["id"]
        if task_id in state:
            _fail("duplicate-row")
        state[task_id] = copy.deepcopy(row)
    return state


def _check_task_map(tasks: Any) -> None:
    if type(tasks) is not dict:
        _fail("task-state")
    for task_id, value in tasks.items():
        key = _uint(task_id, "task-key", positive=True)
        row = _task_row(value)
        if key != row["id"]:
            _fail("task-key-mismatch")


def _check_sources(balances: Any, sources: Any, rewards: tuple[tuple[int, int], ...]) -> dict[int, int]:
    if type(balances) is not dict or type(sources) is not dict:
        _fail("item-state")
    planned: dict[int, int] = {}
    for item_id, amount in rewards:
        item_id = _uint(item_id, "reward-id", positive=True)
        amount = _uint(amount, "reward-amount", positive=True)
        expected_source = ITEM_SOURCES.get(item_id)
        if expected_source is None or sources.get(item_id) != expected_source:
            _fail("item-source")
        balance = balances.get(item_id, 0)
        balance = _uint(balance, "item-balance")
        total = balance + amount
        if total > _UINT32_MAX:
            _fail("item-overflow")
        if item_id in planned:
            _fail("duplicate-reward-item")
        planned[item_id] = total
    return planned


def apply_task_claim(
    transaction: Any,
    tasks: dict[int, dict[str, int]],
    balances: dict[int, int],
    sources: dict[int, int],
) -> tuple[list[dict[str, int]], list[dict[str, int]]]:
    """Project one bounded task claim onto caller-owned transaction copies.

    `transaction` must contain the configured task `id` and its historical
    `timestamp`. On success this mutates only `tasks` and `balances`; callers
    must pass private transaction copies and commit those mutations atomically
    with a durable one-time claim ledger. Check an existing ledger record before
    calling this function so a later restart cannot re-evaluate an old claim
    against the current time.

    The returned reward list matches the item `id`/`num` shape. The progress
    list contains only existing, eligible milestone rows updated by this claim.
    """
    if type(transaction) is not dict:
        _fail("transaction")
    task_id = _uint(transaction.get("id"), "transaction-id", positive=True)
    timestamp = _uint(transaction.get("timestamp"), "transaction-timestamp", positive=True)
    if task_id not in TASK_RULES:
        _fail("unsupported")
    _check_task_map(tasks)
    if task_id not in tasks:
        _fail("task-missing")
    row = tasks[task_id]
    rule_type, need, configured_rewards, activity_id = TASK_RULES[task_id]
    if rule_type != 5 or activity_id != 0:
        _fail("unsupported")
    if row["complete_flag"] != 0:
        _fail("already-claimed")
    if row["progress"] < need:
        _fail("progress-required")
    if row["expired_timestamp"] != 0 and timestamp > row["expired_timestamp"]:
        _fail("expired")

    # Validate every reward and milestone before mutating either caller object.
    new_balances = _check_sources(balances, sources, configured_rewards)
    changed_progress: list[dict[str, int]] = []
    new_milestone_rows: dict[int, dict[str, int]] = {}
    for milestone_id, (milestone_need,) in MILESTONE_RULES.items():
        if milestone_id not in tasks:
            continue
        milestone = _task_row(tasks[milestone_id])
        if milestone["complete_flag"] != 0:
            continue
        if milestone["expired_timestamp"] != 0 and timestamp > milestone["expired_timestamp"]:
            continue
        if milestone["progress"] >= milestone_need:
            continue
        updated = copy.deepcopy(milestone)
        updated["progress"] += 1
        new_milestone_rows[milestone_id] = updated
        changed_progress.append(copy.deepcopy(updated))

    completed_task = copy.deepcopy(row)
    completed_task["complete_flag"] = 1
    rewards = [{"id": item_id, "num": amount} for item_id, amount in configured_rewards]

    balances.update(new_balances)
    tasks[task_id] = completed_task
    tasks.update(new_milestone_rows)
    return rewards, changed_progress


def validate_claim_period(values, timestamp):
    """An unchanged weekly snapshot cannot earn rewards in another week."""
    clock = values.get(10503, {})
    start, end = clock.get("timestamp"), clock.get("next_weekly_refresh_time")
    if (type(start) is not int or type(end) is not int or not 0 < start < end or
            not start <= timestamp < end):
        _fail("snapshot-week-unavailable")


def projected_task_state(values, settings):
    """Fold claim flags from the immutable provider, never an existing overlay."""
    tasks = initial_task_state(values.get(28001, {}).get("assignment_list", []))
    balances = {item: 0 for item in ITEM_SOURCES}
    for transaction in settings.get("role_transactions", []):
        if transaction["kind"] != "task_reward":
            continue
        if transaction["items"] != []:
            _fail("transaction-items")
        validate_claim_period(values, transaction["timestamp"])
        apply_task_claim({"id": transaction["target_id"], "timestamp": transaction["timestamp"]},
                         tasks, balances, ITEM_SOURCES)
    return tasks


def render_task_overlay(values, settings):
    tasks = projected_task_state(values, settings)
    if 28001 in values:
        rows = values[28001]["assignment_list"]
        rows[:] = [tasks[row["id"]] for row in rows]


def handle_task_rpc(connection, frame):
    from v5_server.business.h07_account_snapshot import InitializationError
    from v5_server.business.h07_role_transactions import inventory_notification
    if frame.command != 28010 or not getattr(connection._plan, "_role_transactions_enabled", False):
        return None
    plan = connection._plan
    request = connection._decode_owned_rpc(frame, "p28_pb.cs_28010", "task-payload-invalid", {"id"})
    settings, now = plan._settings_store.snapshot(), plan._now()
    seed_values = {row["command"]: row["values"] for row in plan._seed["records"]}
    try:
        before_tasks = projected_task_state(seed_values, settings)
    except ValueError as error:
        connection._reject(frame.command, str(error))
    target = request["id"]
    if target not in TASK_RULES or target not in before_tasks:
        connection._reject(frame.command, "task-not-supported")
    duplicate = before_tasks[target]["complete_flag"] == 1
    transaction = {"kind": "task_reward", "target_id": target, "items": [], "timestamp": now}
    notifications, rewards = [], []
    if not duplicate:
        candidate = copy.deepcopy(settings)
        candidate["role_transactions"].append(transaction)
        try:
            _day, _days, initial, sources = plan._daily_sign_snapshot(now, settings, include_role_transactions=False)
            _own, before, _sources, _rewards = plan._role_projection(now, settings, initial, sources)
            _own, after, final_sources, row_rewards = plan._role_projection(now, candidate, initial, sources)
            after_tasks = projected_task_state(seed_values, candidate)
        except (ValueError, InitializationError) as error:
            connection._reject(frame.command, str(error))
        progress = [after_tasks[task_id] for task_id in sorted(MILESTONE_RULES)
                    if task_id in after_tasks and after_tasks[task_id] != before_tasks[task_id]]
        if progress:
            notifications.append((28007, "p28_pb.sc_28007", {"progress_list": progress}))
        changed = {item for item in after if after[item] != before.get(item, 0)}
        if changed:
            notifications.append(inventory_notification(changed, after, final_sources, seed_values))
        rewards = row_rewards[-1]
    return connection._encode_owned_rpc_reply(
        frame, 28011, "p28_pb.sc_28011", "local_weekly_task_claimed",
        response_values={"result": 0, "reward_list": rewards}, notifications=notifications,
        setting=None if duplicate else ("role_transaction", (transaction, settings["revision"])),
    )


__all__ = [
    "ITEM_SOURCES",
    "MILESTONE_RULES",
    "RULES_SHA256",
    "SOURCE_SHA256",
    "TASK_RULES",
    "apply_task_claim",
    "initial_task_state",
    "validate_claim_period", "projected_task_state", "render_task_overlay", "handle_task_rpc",
]
