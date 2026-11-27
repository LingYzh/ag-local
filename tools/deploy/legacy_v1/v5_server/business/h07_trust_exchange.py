"""Bounded local implementation of the frozen 73010 trust-gift exchange.

The client rules are recoverable from frozen bytecode/config, but there is no
official successful server capture.  This module therefore implements only a
deterministic local compatibility contract and keeps every mutation in the
typed role-transaction ledger.
"""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json


PROVIDER_COMMAND = 73005
DEPENDENCY_PROVIDER_COMMANDS = (10503, 17009)
REPLAY_KEY = "trust_gift_exchange"
TRANSACTION_KINDS = frozenset({"trust_gift_exchange"})
NO_TASK_EFFECT = True
RESULT_ONLY_RESPONSE = True
NOTIFY_PROVIDER = False
RPC_SPECS = {
    73010: (
        "trust_gift_exchange", "p73_pb.cs_73010", "p73_pb.sc_73011",
        {"use_item_list", "reward_item_list"},
        {"use_item_list", "reward_item_list"},
    ),
}

UINT32_MAX = 0xFFFFFFFF
_INPUT_GIFT_IDS = frozenset((*range(50001, 50037), *range(50039, 50067)))
_OUTPUT_RATIOS = {30012: 4, 30013: 8, 30014: 16, 30015: 32}
_DAILY_OUTPUT_CAPS = {30012: 30, 30013: 20, 30014: 15, 30015: 10}
_PROVIDER_FIELDS = frozenset({"limit_list"})
_LIMIT_ROW_FIELDS = frozenset({"item_id", "use"})
_ITEM_FIELDS = frozenset({"id", "num"})
_MATERIAL_FIELDS = frozenset({"id", "num"})

_RAW_SOURCES = {
    "ArchiveAction.lua": {
        "asset_sha256": "f33a6bf774bdc1d21594253b7ae0a9975dfe9ba67a38dbd297f1895472a0c313",
        "trace_sha256": "b7084323663e23bab9deee9dba853636a7d4434346604810ee8e5b1082c112b3",
    },
    "ArchiveData.lua": {
        "asset_sha256": "64e5b99ab21f0eb609ae9836e6b95ad0912ae579ac54b07c6f9e246c217a8be7",
        "trace_sha256": "b4cce9d1f0b935db08e02c1ac2a17962ca1a9b8e176c2f5aca717133d3623d80",
    },
    "ArchiveTools.lua": {
        "asset_sha256": "739a8cca10520c5285804bb274fd274a97095f3e314de90a081d3c80f87854f2",
        "trace_sha256": "938a0d8befa2bdce0a48754ab93ff2e1fc14582212e736d53bcccffb9647b2",
    },
    "GameSetting.lua": {
        "asset_sha256": "42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81",
        "trace_sha256": "146677d9dfe3d4e5f1ad0b36bd864d32bea41971fe5b7d4bae4af27603dfef15",
    },
    "HeroTrustGiftDisplaceView.lua": {
        "asset_sha256": "6a5c155d4bf2704fc9a805fd3397632c0be77ed6cab98a7ff1b997e0ef8f207a",
        "trace_sha256": "b4076057417f95db7c8ad01bfbd15c2f0d32f214d46569cae90214a2fcfc5f50",
    },
    "ItemCfg.lua": {
        "asset_sha256": "dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09",
        "trace_sha256": "f032fe139b1a71262f502964673f594dbc7bf1195cfe4e1b87216b5aef8aa44d",
    },
    "ItemCfg2.lua": {
        "asset_sha256": "a3457eb6d2084db2d16c132ce895a917136b9e63ec23d1aaee1c0d4258f8bba6",
        "trace_sha256": "b7eb8f8430a7ee039d73289d915a8c55b5fbaffaf5c004c47639e386cc0fb241",
    },
    "ItemConst.lua": {
        "asset_sha256": "449c5aab363719bcca904d5495e74657825aad29ee1d8a77ffb7ed242cf05240",
        "trace_sha256": "d3c3940ddfb9d0cd3f894dca2f18b978d9f1161d955c97d3413fd3e4bfb2dcf8",
    },
    "ItemTools.lua": {
        "asset_sha256": "354d824f8c91338d3abdb0849db02de6701f0274a0bf3238361bb2609268ae8a",
        "trace_sha256": "7ccfb7a67cfa0cfe0017e9cab0c5eeefbeb804a1117fd50dde379303af4b934b",
    },
    "TimeMgr.lua": {
        "asset_sha256": "52394a096baaffe273e4ddb1364056eb0e16aad76f13dcb1a77297d6c8510d69",
        "trace_sha256": "2a1c0287727891ba06a1be4b862bf5fce896f3729f535d6f8849b56d3325a693",
    },
    "main.lua": {
        "asset_sha256": "b42596f1bd91d15f7b60554462cf6fc5a8d60e416e171fbb291c1176257d444b",
        "trace_sha256": "8d133a9649183089acd4c03453f72cba01b90af1fdb02670cf79bdf40dd73b3a",
    },
}

RULES_DOCUMENT = {
    "scope": "Bounded local compatibility derived from frozen client rules; official success capture unavailable.",
    "provider_command": PROVIDER_COMMAND,
    "rpc": {
        "request": "p73_pb.cs_73010",
        "response": "p73_pb.sc_73011",
        "response_fields": ["result"],
        "wallet_notification": "17023 absolute normal_items before 73011",
        "provider_notification": False,
        "task_effect": False,
    },
    "source_rules": {
        "item_type": 10,
        "input_sub_type": 1,
        "input_ids": sorted(_INPUT_GIFT_IDS),
        "output_items": sorted(_OUTPUT_RATIOS),
        "excluded_output_products_as_inputs": [30012, 30013, 30014, 30015],
        "input_rare": 4,
    },
    "ratios_by_output_id": dict(sorted(_OUTPUT_RATIOS.items())),
    "daily_caps_by_output_id": dict(sorted(_DAILY_OUTPUT_CAPS.items())),
    "quota": {
        "provider_field": "73005.limit_list[{item_id,use}]",
        "missing_list_or_rows_default_to_zero": True,
        "reset_zone": "UTC+08:00",
        "reset_local_time": "05:00",
        "clock_provider": 10503,
        "seed_clock_field": "timestamp",
    },
    "intent": {
        "kind": "trust_gift_exchange",
        "target_id": "derived output item ID",
        "items": "canonical sorted consumed eligible input rows [{id,num}]",
        "reward_is_not_persisted": True,
        "caller_reward_must_equal_derived_output": True,
    },
    "atomicity": {
        "input_inventory_source": 17009,
        "timed_input_or_output_rejected": True,
        "source_conflicts_rejected": True,
        "uint32_bounds_checked": True,
        "provider_overlay_initialized_without_transactions": True,
    },
    "sources": _RAW_SOURCES,
    "schema_sha256": "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0",
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _fail(reason: str) -> None:
    raise ValueError(f"trust-gift-exchange-{reason}")


def _uint(value: object, *, minimum: int = 0, maximum: int = UINT32_MAX) -> bool:
    return type(value) is int and minimum <= value <= maximum


def _cycle_day(timestamp: object) -> int:
    if not _uint(timestamp, minimum=1):
        _fail("clock-invalid")
    # UTC+8 05:00 is 21:00 UTC, equivalent to adding three hours before UTC day.
    return (timestamp + 3 * 60 * 60) // 86400


def _seed_timestamp(values: object) -> int:
    clock = values.get(10503) if type(values) is dict else None
    timestamp = clock.get("timestamp") if type(clock) is dict else None
    if not _uint(timestamp, minimum=1):
        _fail("clock-missing-or-invalid")
    return timestamp


def _read_limits(value: object) -> tuple[dict, dict[int, int]]:
    if type(value) is not dict or set(value) - _PROVIDER_FIELDS:
        _fail("provider-invalid")
    provider = deepcopy(value)
    rows = provider.get("limit_list", [])
    if type(rows) is not list or len(rows) > len(_OUTPUT_RATIOS):
        _fail("limit-list-invalid")
    usage = {}
    for row in rows:
        if (type(row) is not dict or set(row) != _LIMIT_ROW_FIELDS
                or not _uint(row.get("item_id"), minimum=1)
                or row["item_id"] not in _OUTPUT_RATIOS
                or not _uint(row.get("use"), maximum=_DAILY_OUTPUT_CAPS[row["item_id"]])
                or row["item_id"] in usage):
            _fail("limit-row-invalid")
        usage[row["item_id"]] = row["use"]
    return provider, usage


def _read_materials(values: object) -> tuple[dict, list, dict[int, dict]]:
    provider = values.get(17009) if type(values) is dict else None
    rows = provider.get("material_list") if type(provider) is dict else None
    if type(provider) is not dict or type(rows) is not list or len(rows) > 100000:
        _fail("material-provider-missing-or-invalid")
    by_id = {}
    for row in rows:
        if (type(row) is not dict
                or set(row) not in (_MATERIAL_FIELDS, _MATERIAL_FIELDS | {"time_valid"})
                or not _uint(row.get("id"), minimum=1)
                or not _uint(row.get("num"))
                or ("time_valid" in row and not _uint(row["time_valid"]))
                or row["id"] in by_id):
            _fail("material-row-invalid")
        by_id[row["id"]] = row
    return provider, rows, by_id


def allowed_targets(values: object) -> dict[str, set[int]]:
    try:
        if type(values) is not dict or PROVIDER_COMMAND not in values:
            return {}
        _read_limits(values[PROVIDER_COMMAND])
        _seed_timestamp(values)
        _read_materials(values)
    except (ValueError, OverflowError, OSError):
        return {}
    return {"trust_gift_exchange": set(_OUTPUT_RATIOS)}


def _normalize_inputs(rows: object, *, require_sorted: bool) -> list[dict[str, int]]:
    if type(rows) is not list or not 1 <= len(rows) <= len(_INPUT_GIFT_IDS):
        _fail("input-list-invalid")
    result = []
    seen = set()
    total = 0
    for row in rows:
        if (type(row) is not dict or set(row) != _ITEM_FIELDS
                or not _uint(row.get("id"), minimum=1)
                or row["id"] not in _INPUT_GIFT_IDS
                or not _uint(row.get("num"), minimum=1)
                or row["id"] in seen):
            _fail("input-row-invalid")
        seen.add(row["id"])
        total += row["num"]
        if total > UINT32_MAX:
            _fail("input-total-overflow")
        result.append({"id": row["id"], "num": row["num"]})
    if require_sorted and result != sorted(result, key=lambda row: row["id"]):
        _fail("input-list-not-canonical")
    return sorted(result, key=lambda row: row["id"])


def _derived_quantity(target_id: object, items: object) -> int:
    if not _uint(target_id, minimum=1) or target_id not in _OUTPUT_RATIOS:
        _fail("target-invalid")
    canonical = _normalize_inputs(items, require_sorted=True)
    total = sum(row["num"] for row in canonical)
    ratio = _OUTPUT_RATIOS[target_id]
    if total == 0 or total % ratio:
        _fail("input-total-not-divisible")
    amount = total // ratio
    if not _uint(amount, minimum=1):
        _fail("output-quantity-invalid")
    return amount


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict
            or set(transaction) != {"kind", "target_id", "items", "timestamp"}
            or type(transaction.get("kind")) is not str
            or transaction["kind"] not in TRANSACTION_KINDS
            or not _uint(transaction.get("target_id"), minimum=1)
            or not _uint(transaction.get("timestamp"), minimum=1)):
        _fail("intent-invalid")
    canonical = _normalize_inputs(transaction.get("items"), require_sorted=True)
    if canonical != transaction["items"]:
        _fail("intent-items-noncanonical")
    _derived_quantity(transaction["target_id"], canonical)


def make_transaction(command: int, request: object, now: int) -> dict | None:
    if (type(command) is not int or command != 73010 or type(request) is not dict
            or set(request) != {"use_item_list", "reward_item_list"}
            or not _uint(now, minimum=1)):
        return None
    try:
        items = _normalize_inputs(request["use_item_list"], require_sorted=False)
        output = request["reward_item_list"]
        if type(output) is not list or len(output) != 1 or type(output[0]) is not dict:
            return None
        reward = output[0]
        if (set(reward) != _ITEM_FIELDS or not _uint(reward.get("id"), minimum=1)
                or reward["id"] not in _OUTPUT_RATIOS
                or not _uint(reward.get("num"), minimum=1)):
            return None
        target_id = reward["id"]
        if reward["num"] != _derived_quantity(target_id, items):
            return None
        transaction = {
            "kind": "trust_gift_exchange",
            "target_id": target_id,
            "items": items,
            "timestamp": now,
        }
        validate_intent(transaction)
        return transaction
    except (ValueError, OverflowError):
        return None


def _provider_material_row(by_id: dict[int, dict], item_id: int) -> dict:
    row = by_id.get(item_id)
    if (type(row) is not dict or ("time_valid" in row and row["time_valid"] != 0)):
        _fail("material-not-permanent")
    return row


def _preview(projector: "Projector", transaction: object, own: object,
             values: object) -> tuple["Projector", dict, dict[int, int], dict[int, int]]:
    validate_intent(transaction)
    if type(own) is not dict or type(values) is not dict:
        _fail("projection-invalid")
    trial = deepcopy(projector)
    trial.advance(transaction["timestamp"])
    _provider, _rows, material_by_id = _read_materials(values)
    amount = _derived_quantity(transaction["target_id"], transaction["items"])
    current_use = trial._uses.get(transaction["target_id"], 0)
    cap = _DAILY_OUTPUT_CAPS[transaction["target_id"]]
    if amount > cap - current_use:
        _fail("daily-output-cap-exceeded")
    costs = {}
    for row in transaction["items"]:
        material = _provider_material_row(material_by_id, row["id"])
        if material["num"] < row["num"]:
            _fail("input-insufficient")
        costs[row["id"]] = row["num"]
    output_row = material_by_id.get(transaction["target_id"])
    if output_row is not None and "time_valid" in output_row and output_row["time_valid"] != 0:
        _fail("output-not-permanent")
    rewards = {transaction["target_id"]: amount}
    return trial, deepcopy(own), costs, rewards


class Projector:
    """Replay-local quota state for 73005 and atomic item-wallet settlement."""

    PROVIDER_COMMAND = PROVIDER_COMMAND

    def __init__(self, values: object):
        if type(values) is not dict or PROVIDER_COMMAND not in values:
            _fail("provider-missing")
        self._provider, self._uses = _read_limits(values[PROVIDER_COMMAND])
        self._seed_timestamp = _seed_timestamp(values)
        self._cycle_day = _cycle_day(self._seed_timestamp)
        self._last_advance = 0

    def _render_provider(self) -> dict:
        result = deepcopy(self._provider)
        rows = [
            {"item_id": item_id, "use": use}
            for item_id, use in sorted(self._uses.items()) if use
        ]
        if rows or "limit_list" in result:
            result["limit_list"] = rows
        return result

    def advance(self, timestamp: int) -> None:
        if not _uint(timestamp, minimum=1):
            _fail("clock-invalid")
        if timestamp < self._seed_timestamp or (self._last_advance and timestamp < self._last_advance):
            _fail("clock-stale")
        day = _cycle_day(timestamp)
        if day > self._cycle_day:
            self._uses = {}
            self._cycle_day = day
        self._last_advance = timestamp

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", dict, dict[int, int], dict[int, int]]:
        trial, candidate, costs, rewards = _preview(self, transaction, own, values)
        return trial, candidate, costs, rewards

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict[str, int]]:
        if (type(own) is not dict or type(values) is not dict
                or type(balances) is not dict or type(sources) is not dict
                or balances is sources or set(balances) != set(sources)):
            _fail("wallet-invalid")
        trial, _candidate, costs, rewards = _preview(self, transaction, own, values)
        _provider, _rows, material_by_id = _read_materials(values)
        next_balances, next_sources = dict(balances), dict(sources)
        allowed_sources = (15009, 17009, 58001)
        for item_id, current in next_balances.items():
            if (not _uint(item_id, minimum=1) or not _uint(current)
                    or type(next_sources[item_id]) is not int
                    or next_sources[item_id] not in allowed_sources):
                _fail("wallet-invalid")
        # Check the authoritative provider and namespace before applying costs.
        # Rewards can target the same ID in a future frozen table, so the
        # comparison must use the pre-transaction wallet value.
        touched = set(costs) | set(rewards)
        for item_id in touched:
            has_balance, has_source = item_id in next_balances, item_id in next_sources
            if has_balance != has_source:
                _fail("wallet-item-source-missing")
            if has_balance and next_sources[item_id] != 17009:
                _fail("wallet-item-source-conflict")
            provider_row = material_by_id.get(item_id)
            if provider_row is not None:
                _provider_material_row(material_by_id, item_id)
                if has_balance and next_balances[item_id] != provider_row["num"]:
                    _fail("wallet-item-provider-conflict")
                if not has_balance and provider_row["num"] != 0:
                    _fail("wallet-item-source-missing")
            elif has_balance and next_balances[item_id] != 0:
                _fail("wallet-item-provider-missing")
        for item_id, amount in sorted(costs.items()):
            if item_id not in next_balances or item_id not in next_sources:
                _fail("wallet-input-missing")
            if next_sources[item_id] != 17009:
                _fail("wallet-input-source-conflict")
            _provider_material_row(material_by_id, item_id)
            if next_balances[item_id] < amount:
                _fail("wallet-input-insufficient")
            next_balances[item_id] -= amount
        for item_id, amount in sorted(rewards.items()):
            has_balance, has_source = item_id in next_balances, item_id in next_sources
            if has_balance != has_source:
                _fail("wallet-output-source-missing")
            if has_source and next_sources[item_id] != 17009:
                _fail("wallet-output-source-conflict")
            provider_row = material_by_id.get(item_id)
            if provider_row is not None:
                _provider_material_row(material_by_id, item_id)
            current = next_balances.get(item_id, 0)
            if not _uint(current) or amount > UINT32_MAX - current:
                _fail("wallet-output-overflow")
            next_balances[item_id] = current + amount
            next_sources[item_id] = 17009
        trial._uses[transaction["target_id"]] = (
            trial._uses.get(transaction["target_id"], 0)
            + rewards[transaction["target_id"]]
        )
        trial._provider = trial._render_provider()
        reward_rows = [
            {"id": item_id, "num": amount} for item_id, amount in sorted(rewards.items())
        ]
        # Publish only after every source, stock, quota and overflow check passed.
        self._provider = trial._provider
        self._uses = trial._uses
        self._cycle_day = trial._cycle_day
        self._last_advance = trial._last_advance
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        return reward_rows

    def render_into(self, values: dict) -> dict:
        if type(values) is not dict:
            _fail("render-invalid")
        values[PROVIDER_COMMAND] = self._render_provider()
        return values

    def replay_into(self, values: dict) -> dict:
        if type(values) is not dict:
            _fail("render-invalid")
        values[PROVIDER_COMMAND] = self._render_provider()
        return values


__all__ = [
    "DAILY_OUTPUT_CAPS", "DEPENDENCY_PROVIDER_COMMANDS", "INPUT_GIFT_IDS",
    "NO_TASK_EFFECT", "NOTIFY_PROVIDER",
    "OUTPUT_RATIOS", "PROVIDER_COMMAND", "REPLAY_KEY", "RESULT_ONLY_RESPONSE",
    "RULES_DOCUMENT", "RULES_SHA256", "RPC_SPECS", "TRANSACTION_KINDS",
    "Projector", "allowed_targets", "make_transaction", "validate_intent",
]

# Public immutable views are convenient for evidence tests and diagnostics.
INPUT_GIFT_IDS = _INPUT_GIFT_IDS
OUTPUT_RATIOS = dict(_OUTPUT_RATIOS)
DAILY_OUTPUT_CAPS = dict(_DAILY_OUTPUT_CAPS)
