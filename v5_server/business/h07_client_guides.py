"""Persist bounded weak-guide completion markers for the current client."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from typing import Any


SOURCE_SHA256 = {
    "bundle": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
    "GuideWeakCfg.lua": "b2f5ed9a6124ba5c71519ddc85363354eda7bfe92193c87310a6062b0da5b579",
}
WEAK_GUIDE_IDS = frozenset({
    1005, 1201, 1202, 1301, 1302, 1401, 1402, 1501, 1502, 1701,
    1804, 1805, 1901, 2102, 2103, 2201, 2202, 2301, 3001, 3201,
    3301, 3401, 3601, 10201, 10301, 10401, 10501, 10601, 10701,
    10801, 10901,
})
TRANSACTION_KINDS = frozenset({"weak_guide_finish"})

_UINT32_MAX = 0xFFFFFFFF
_PROVIDER_FIELDS = frozenset({"mod_guide_list"})
_MAX_PROVIDER_GUIDES = 4096
_MAX_ROLE_TRANSACTIONS = 1024


def _rules_metadata() -> dict[str, Any]:
    return {
        "source_sha256": SOURCE_SHA256,
        "weak_guide_ids": sorted(WEAK_GUIDE_IDS),
        "structured_foreign_intents": ["hero_one_key", "weapon_one_key", "gear-request-intents"],
    }


RULES_SHA256 = sha256(json.dumps(
    _rules_metadata(), sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _fail(code: str) -> None:
    raise ValueError(f"weak-guide-{code}")


def _uint(value: Any, code: str, *, positive: bool = False) -> int:
    if (type(value) is not int or value < (1 if positive else 0)
            or value > _UINT32_MAX):
        _fail(code)
    return value


def _checked_history(values: Any, *, required: bool) -> list[int] | None:
    if type(values) is not dict:
        if required:
            _fail("provider-values")
        return None
    if 12111 not in values:
        if required:
            _fail("provider-unavailable")
        return None
    provider = values[12111]
    if type(provider) is not dict or set(provider) != _PROVIDER_FIELDS:
        _fail("provider-shape")
    rows = provider["mod_guide_list"]
    if type(rows) is not list or len(rows) > _MAX_PROVIDER_GUIDES:
        _fail("provider-list")
    seen: set[int] = set()
    for guide_id in rows:
        _uint(guide_id, "provider-id", positive=True)
        if guide_id in seen:
            _fail("provider-duplicate")
        seen.add(guide_id)
    return rows


def allowed_guide_targets(values: Any) -> dict[str, set[int]]:
    """Expose guide intents only when the 12111 source provider is present."""
    try:
        history = _checked_history(values, required=False)
    except ValueError:
        return {}
    if history is None:
        return {}
    return {"weak_guide_finish": set(WEAK_GUIDE_IDS)}


def validate_guide_transaction(transaction: Any) -> None:
    """Validate the complete ledger shape for one no-reward guide marker."""
    if (type(transaction) is not dict or set(transaction) != {
            "kind", "target_id", "items", "timestamp"}):
        _fail("transaction-shape")
    if transaction["kind"] != "weak_guide_finish":
        _fail("transaction-kind")
    target = _uint(transaction["target_id"], "target", positive=True)
    if target not in WEAK_GUIDE_IDS:
        _fail("target-unsupported")
    _uint(transaction["timestamp"], "timestamp", positive=True)
    if type(transaction["items"]) is not list or transaction["items"] != []:
        _fail("transaction-items")


def render_guide_overlay(values: Any, settings: Any,
                         now: int | None = None) -> None:
    """Replay weak-guide markers into provider 12111 without adding rewards."""
    if type(values) is not dict:
        _fail("projection-values")
    if now is not None:
        _uint(now, "projection-time", positive=True)
    if type(settings) is not dict:
        _fail("settings-shape")
    transactions = settings.get("role_transactions", [])
    if type(transactions) is not list:
        from v5_server.business.h09_history import HistoryView
        if not isinstance(transactions, HistoryView):
            _fail("transaction-ledger")
        backend = getattr(transactions._reader, "__self__", None)
        if backend is None or backend.heads.get("role") != transactions.head:
            _fail("transaction-ledger")
        if now is not None and len(transactions) and transactions[-1]["timestamp"] > now:
            _fail("transaction-order")
        index = backend.index_set("weak-guide-finished")
        rows = backend.query_facts("role", kind="weak_guide_finish", limit=len(WEAK_GUIDE_IDS) + 1)
        if len(rows) > len(WEAK_GUIDE_IDS):
            _fail("transaction-ledger")
        pending = [row for row in transactions.iter_pending()
                   if type(row) is dict and row.get("kind") == "weak_guide_finish"]
        guides = [row for _, row in rows] + pending
        if 12111 not in values and not guides:
            return None
        history = _checked_history(values, required=True)
        assert history is not None
        seen, projected = set(history), list(history)
        for offset, transaction in enumerate(guides):
            validate_guide_transaction(transaction)
            target = transaction["target_id"]
            if target in seen or (offset < len(rows) and target not in index) or (offset >= len(rows) and target in index):
                _fail("duplicate-transaction")
            seen.add(target)
            projected.append(target)
        values[12111]["mod_guide_list"] = projected
        return None
    if type(transactions) is not list or len(transactions) > _MAX_ROLE_TRANSACTIONS:
        _fail("transaction-ledger")

    guide_transactions = []
    prior_time = 0
    for transaction in transactions:
        if type(transaction) is not dict:
            _fail("transaction-shape")
        from v5_server.business.h07_gear_rpc import module_for_kind, validate_transaction
        if module_for_kind(transaction.get("kind")) is not None:
            validate_transaction(transaction)
        elif transaction.get('kind') == 'hero_proficiency':
            from v5_server.business.h07_role_transactions import validate_proficiency_transaction
            validate_proficiency_transaction(transaction)
        elif transaction.get('kind') == 'mainline_instance_reward':
            from v5_server.business.h08_item_grants import validate_mainline_instance_transaction
            validate_mainline_instance_transaction(transaction)
        elif transaction.get("kind") in ("hero_one_key", "weapon_one_key"):
            from v5_server.business.h07_character_growth import validate_intent_shape
            if not validate_intent_shape(transaction):
                _fail("transaction-shape")
        elif set(transaction) != {"kind", "target_id", "items", "timestamp"}:
            _fail("transaction-shape")
        timestamp = _uint(transaction["timestamp"], "timestamp", positive=True)
        if timestamp < prior_time or (now is not None and timestamp > now):
            _fail("transaction-order")
        prior_time = timestamp
        kind = transaction["kind"]
        if type(kind) is not str:
            _fail("transaction-kind")
        if kind in TRANSACTION_KINDS:
            validate_guide_transaction(transaction)
            guide_transactions.append(transaction)

    if 12111 not in values and not guide_transactions:
        return None
    history = _checked_history(values, required=True)
    assert history is not None
    seen = set(history)
    projected = list(history)
    for transaction in guide_transactions:
        target = transaction["target_id"]
        if target in seen:
            _fail("duplicate-transaction")
        seen.add(target)
        projected.append(target)
    values[12111]["mod_guide_list"] = projected


def handle_guide_rpc(connection: Any, frame: Any):
    """Record one configured weak-guide completion from command 12112."""
    from v5_server.business.h07_account_snapshot import InitializationError

    if (getattr(frame, "command", None) != 12112
            or not getattr(connection._plan, "_role_transactions_enabled", False)):
        return None

    plan = connection._plan
    request = connection._decode_owned_rpc(
        frame, "p12_pb.cs_12112", "weak-guide-payload-invalid", {"mod_guide_id"},
    )
    response_command = 12113
    response_message = "p12_pb.sc_12113"

    def reply_result(result: int, *, event: str):
        return connection._encode_owned_rpc_reply(
            frame, response_command, response_message, event,
            response_values={"result": result},
        )

    target = request["mod_guide_id"]
    if type(target) is not int or target not in WEAK_GUIDE_IDS:
        return reply_result(2, event="local_weak_guide_rejected")

    now = plan._now()
    settings = plan._settings_store.snapshot()
    seed_values = {
        record["command"]: record["values"]
        for record in plan._seed["records"]
    }
    if not allowed_guide_targets(seed_values):
        return reply_result(2, event="local_weak_guide_rejected")

    current_values = deepcopy(seed_values)
    try:
        render_guide_overlay(current_values, settings, now)
    except ValueError:
        return reply_result(2, event="local_weak_guide_rejected")
    current_ids = current_values[12111]["mod_guide_list"]
    if target in current_ids:
        return reply_result(0, event="local_weak_guide_repeat")

    transaction = {
        "kind": "weak_guide_finish",
        "target_id": target,
        "items": [],
        "timestamp": now,
    }
    candidate = deepcopy(settings)
    candidate["role_transactions"].append(transaction)
    try:
        _day, _days, initial_balances, initial_sources = plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        _own, before, before_sources, _before_rewards = plan._role_projection(
            now, settings, initial_balances, initial_sources,
        )
        _own, after, after_sources, row_rewards = plan._role_projection(
            now, candidate, initial_balances, initial_sources,
        )
        projected_values = deepcopy(seed_values)
        render_guide_overlay(projected_values, candidate, now)
        if (after != before or after_sources != before_sources
                or not row_rewards or row_rewards[-1] != []
                or target not in projected_values[12111]["mod_guide_list"]):
            _fail("projection-side-effect")
    except (ValueError, InitializationError):
        return reply_result(2, event="local_weak_guide_rejected")

    try:
        return connection._encode_owned_rpc_reply(
            frame, response_command, response_message,
            "local_weak_guide_recorded",
            response_values={"result": 0},
            setting=("role_transaction", (transaction, settings["revision"])),
        )
    except InitializationError as error:
        if error.code in {
                "settings-store-role-revision-conflict",
                "settings-store-role-ledger-limit",
                "settings-store-value-not-owned",
                "settings-store-role-transaction-invalid",
        }:
            return reply_result(2, event="local_weak_guide_rejected")
        raise


__all__ = [
    "RULES_SHA256",
    "SOURCE_SHA256",
    "TRANSACTION_KINDS",
    "WEAK_GUIDE_IDS",
    "allowed_guide_targets",
    "handle_guide_rpc",
    "render_guide_overlay",
    "validate_guide_transaction",
]
