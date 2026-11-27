"""Detached finite Projector bridge for the Skuld activity (321201).

Connects pure reducer transitions in ``v5_server.business.h09_skuld`` to the
role transaction protocol without registering RPCs, reading clocks/RNG/history,
writing SQL, mutating ``own``/``60201``, or duplicating profile carriers.
Wallet/profile rewards route strictly through ``h08_item_grants.grant_rewards``
on a ``preview_values_with_balances`` projection with strictly single-transaction
``_provider_updates``, while outer root adapters own CAS persistence,
``BattleSessions``, permanent receipts, and shared task/activity observers.
"""

from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from typing import Any
from uuid import UUID

from v5_server.business import h08_item_grant_rules as grant_rules
from v5_server.business import h08_item_grants as grants
from v5_server.business import h09_skuld as engine
from v5_server.business import h09_skuld_data as data
from v5_server.business.h07_gear_rpc import preview_values_with_balances

PROVIDER_COMMAND = 24051
ARCHIVES_PROVIDER_COMMAND = 24043
PROFILE_PROVIDER_COMMAND = 32009
REPLAY_KEY = (24051, "skuld-v1")
TRANSACTION_KINDS = frozenset({"skuld_v1"})
RPC_SPECS: dict[int, Any] = {}
NO_TASK_EFFECT = True
RENDER_LAST = True
DEPENDENCY_PROVIDER_COMMANDS = (24043, 32009, 15009, 17009, 17007)
EXTRA_PROVIDER_COMMANDS = (32009,)

INT32_MAX = engine.INT32_MAX
UINT32_MAX = engine.UINT32_MAX
UINT64_MAX = engine.UINT64_MAX
MAX_STATE_BYTES = 64 * 1024

ACTION_BEGIN = "begin"
ACTION_SETTLE = "settle"
ACTION_PUZZLE = "puzzle"
ACTION_MARK = "mark"
ACTION_POINT_CLAIM = "point_claim"
ACTIONS = (
    ACTION_BEGIN,
    ACTION_SETTLE,
    ACTION_PUZZLE,
    ACTION_MARK,
    ACTION_POINT_CLAIM,
)
_ACTION_SET = frozenset(ACTIONS)

ACTIVITY_ID = engine.ACTIVITY_ID
POINT_ITEM_ID = engine.NEED_ITEM_ID
POINT_PROVIDER_COMMAND = 15009

_CONTEXT_KEY = -69
_FRESH_POLICY_VERSION = 10
_DUMMY_SAVE_ID = "00000000-0000-4000-8000-000000000000"
_CONTEXT_FIELDS = frozenset(("version", "save_id", "receipt_nodes", "receipt_points"))
_TX_FIELDS = frozenset(("kind", "target_id", "items", "timestamp", "request"))
_REQUEST_FIELDS = frozenset(
    (
        "action",
        "body",
        "context",
        "before_sha256",
        "after_sha256",
        "effect_sha256",
    )
)
_EFFECT_FIELDS = frozenset(
    (
        "action",
        "changed",
        "before_sha256",
        "after_sha256",
        "context_sha256",
        "rewards",
        "items",
        "first_receipts",
        "point_receipts",
        "new_archives",
        "response",
        "notifications",
        "point_after",
    )
)
_PROJECTOR_FIELDS = frozenset(
    (
        "_provider",
        "_archives_provider",
        "_fresh",
        "_state",
        "_provider_updates",
        "_effects",
        "_changed",
    )
)
_WALLET_PROVIDERS = {
    15009: ("currency_list", INT32_MAX, 17009, "material_list"),
    17009: ("material_list", UINT32_MAX, 15009, "currency_list"),
}
_SKULD_ARCHIVE_IDS = frozenset(int(ident) for ident in data.CONTRACT["archives"])


def _fail(code: str) -> None:
    raise ValueError("skuld-" + code)


def _canonical_sha256(document: Any) -> str:
    payload = json.dumps(
        document,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    )
    return sha256(payload.encode("ascii")).hexdigest()


RULES_DOCUMENT: dict[str, Any] = {
    "format": 1,
    "kind": "skuld_v1",
    "target_id": ACTIVITY_ID,
    "provider_command": PROVIDER_COMMAND,
    "archives_provider_command": ARCHIVES_PROVIDER_COMMAND,
    "profile_provider_command": PROFILE_PROVIDER_COMMAND,
    "replay_key": list(REPLAY_KEY),
    "dependency_provider_commands": list(DEPENDENCY_PROVIDER_COMMANDS),
    "extra_provider_commands": list(EXTRA_PROVIDER_COMMANDS),
    "no_task_effect": NO_TASK_EFFECT,
    "render_last": RENDER_LAST,
    "data_sha256": data.DATA_SHA256,
    "engine_rules_sha256": engine.RULES_SHA256,
    "item_grant_rules_sha256": grant_rules.RULES_SHA256,
    "actions": list(ACTIONS),
    "allowed_targets_policy": {
        "returned": {"skuld_v1": [ACTIVITY_ID]},
        "eligibility_owned_by_root_adapter": True,
    },
    "fresh_policy": {
        "marker_key": 0,
        "marker_shape": {"fresh_policy_version": _FRESH_POLICY_VERSION},
        "none_provider_allowed_for_fresh": True,
        "missing_legacy_allowed_when_provider_absent_and_not_fresh": True,
    },
    "context_contract": {
        "server_only_key": _CONTEXT_KEY,
        "exact_keys": sorted(_CONTEXT_FIELDS),
        "version": 1,
        "receipt_nodes_policy": "strictly_ascending_known_36_logical_ids",
        "receipt_points_policy": "strictly_ascending_known_10_point_reward_ids",
        "wire_context_forbidden": True,
        "history_view_forbidden": True,
        "durable_replay_uses_frozen_event_context_receipts": True,
    },
    "wallet_contract": {
        "point_item_id": POINT_ITEM_ID,
        "point_wallet_provider": POINT_PROVIDER_COMMAND,
        "point_max_balance": INT32_MAX,
        "missing_item_treated_as_zero": True,
        "point_never_deducted": True,
        "grant_route": "h08_item_grants.grant_rewards_on_preview_values_with_balances",
        "currency_limit": INT32_MAX,
        "material_limit": UINT32_MAX,
        "no_seed_balance_reinjection": True,
        "no_permanent_hero_grant": True,
        "no_60201_or_task_mutation": True,
    },
    "profile_and_archives_contract": {
        "profile_command": PROFILE_PROVIDER_COMMAND,
        "provider_updates_single_tx_semantics": True,
        "only_real_grant_result_32009_writes_provider_updates": True,
        "prior_32009_owned_by_granted_provider_or_profile_owner": True,
        "render_never_touches_32009": True,
        "archives_command": ARCHIVES_PROVIDER_COMMAND,
        "archives_strip_9_skuld_ids_and_merge_derived": True,
        "empty_node_archive_always_derived": 42010101,
    },
    "effects_shape": {
        "exact_keys": sorted(_EFFECT_FIELDS),
        "allowed_notification_commands": [17023],
        "notification_entry_type": "tuple(cmd, schema, body)",
        "items_equals_rewards": True,
    },
    "max_state_bytes": MAX_STATE_BYTES,
}
RULES_SHA256: str = _canonical_sha256(RULES_DOCUMENT)


def _is_uint(value: Any, *, positive: bool = False, maximum: int = UINT32_MAX) -> bool:
    min_val = 1 if positive else 0
    return type(value) is int and min_val <= value <= maximum


def _is_hex64(value: Any) -> bool:
    return (
        type(value) is str
        and len(value) == 64
        and all(ch in "0123456789abcdef" for ch in value)
    )


def _require_uuid4(value: Any, code: str = "context-invalid") -> str:
    if type(value) is not str or value != value.lower():
        _fail(code)
    try:
        parsed = UUID(value)
    except ValueError:
        _fail(code)
    if parsed.version != 4 or str(parsed) != value:
        _fail(code)
    return value


def _check_basic_tree(
    value: Any, *, label: str, max_bytes: int = MAX_STATE_BYTES, allow_tuples: bool = False
) -> None:
    active: set[int] = set()
    seq_types = (list, tuple) if allow_tuples else (list,)

    def walk(node: Any, depth: int) -> None:
        if depth > 64:
            _fail(f"{label}-invalid")
        typ = type(node)
        if typ in (type(None), bool, int, str):
            return
        if typ not in (*seq_types, dict):
            _fail(f"{label}-invalid")
        ident = id(node)
        if ident in active:
            _fail(f"{label}-invalid")
        active.add(ident)
        try:
            if typ in seq_types:
                for item in node:
                    walk(item, depth + 1)
            else:
                for key, item in node.items():
                    if type(key) is not str:
                        _fail(f"{label}-invalid")
                    walk(item, depth + 1)
        finally:
            active.remove(ident)

    walk(value, 0)
    try:
        encoded = json.dumps(
            value, ensure_ascii=True, separators=(",", ":"), allow_nan=False
        ).encode("ascii")
    except (TypeError, ValueError, RecursionError):
        _fail(f"{label}-invalid")
    if len(encoded) > max_bytes:
        _fail(f"{label}-size")


def _is_fresh(values: Any) -> bool:
    zero = values.get(0) if type(values) is dict else None
    return (
        type(zero) is dict
        and set(zero) == {"fresh_policy_version"}
        and type(zero["fresh_policy_version"]) is int
        and zero["fresh_policy_version"] == _FRESH_POLICY_VERSION
    )


def _validate_sorted_strict_list(
    raw_list: Any, known_ids: frozenset[int], *, code: str
) -> list[int]:
    if type(raw_list) is not list or len(raw_list) > len(known_ids):
        _fail(code)
    prev: int | None = None
    out: list[int] = []
    for item in raw_list:
        if type(item) is not int or item not in known_ids:
            _fail(code)
        if prev is not None and item <= prev:
            _fail(code)
        prev = item
        out.append(item)
    return out


def _validate_context_dict(ctx: Any, *, code: str = "context-invalid") -> dict[str, Any]:
    if (
        type(ctx) is not dict
        or set(ctx) != _CONTEXT_FIELDS
        or type(ctx["version"]) is not int
        or ctx["version"] != 1
    ):
        _fail(code)
    save_id = _require_uuid4(ctx["save_id"], code)
    nodes = _validate_sorted_strict_list(
        ctx["receipt_nodes"], engine.KNOWN_NODE_IDS, code=code
    )
    points = _validate_sorted_strict_list(
        ctx["receipt_points"], engine.KNOWN_POINT_REWARD_IDS, code=code
    )
    return {
        "version": 1,
        "save_id": save_id,
        "receipt_nodes": nodes,
        "receipt_points": points,
    }


def _context(values: Any) -> dict[str, Any]:
    ctx = values.get(_CONTEXT_KEY) if type(values) is dict else None
    return _validate_context_dict(ctx, code="context-invalid")


def _parse_archives_provider(
    raw: Any, *, label: str = "archives-provider-invalid"
) -> dict[str, list[int]] | None:
    if raw is None:
        return None
    if type(raw) is not dict or set(raw) != {"plot_list"}:
        _fail(label)
    raw_list = raw["plot_list"]
    if type(raw_list) is not list:
        _fail(label)
    seen: set[int] = set()
    clean: list[int] = []
    for aid in raw_list:
        if not _is_uint(aid, positive=True) or aid in seen:
            _fail(label)
        seen.add(aid)
        clean.append(aid)
    return {"plot_list": clean}


def _merge_archives_provider(
    incoming_24043: dict[str, list[int]] | None,
    fallback_24043: dict[str, list[int]] | None,
    derived_skuld_ids: list[int],
) -> dict[str, list[int]]:
    base = incoming_24043 if incoming_24043 is not None else fallback_24043
    others = (
        {aid for aid in base["plot_list"] if aid not in _SKULD_ARCHIVE_IDS}
        if base is not None
        else set()
    )
    return {"plot_list": sorted(others | set(derived_skuld_ids))}


def _wallet_value(
    values: Any, balances: Any, sources: Any, ident: int = POINT_ITEM_ID
) -> int:
    expected = grants.wallet_provider(ident)
    if expected not in _WALLET_PROVIDERS:
        _fail("wallet-source")
    if (
        type(values) is not dict
        or type(balances) is not dict
        or type(sources) is not dict
        or balances is sources
    ):
        _fail("wallet-source")
    if (ident in balances) != (ident in sources):
        _fail("wallet-source")
    if ident in sources and sources[ident] != expected:
        _fail("wallet-source")

    field, limit, other_cmd, other_field = _WALLET_PROVIDERS[expected]
    value = balances.get(ident, 0)
    if not _is_uint(value, maximum=limit):
        _fail("wallet-balance-invalid")

    provider = values.get(expected)
    if type(provider) is not dict or type(provider.get(field)) is not list:
        _fail(f"provider-{expected}-unavailable")

    other_provider = values.get(other_cmd)
    if other_provider is not None:
        if type(other_provider) is not dict or type(other_provider.get(other_field)) is not list:
            _fail(f"provider-{other_cmd}-invalid")
        for row in other_provider[other_field]:
            if type(row) is not dict or type(row.get("id")) is bool:
                _fail("wallet-row-invalid")
            if type(row.get("id")) is int and row["id"] == ident:
                _fail("wallet-source-conflict")

    matches: list[dict[str, Any]] = []
    for row in provider[field]:
        if type(row) is not dict or type(row.get("id")) is bool:
            _fail("wallet-row-invalid")
        if type(row.get("id")) is int and row["id"] == ident:
            matches.append(row)
    if len(matches) > 1:
        _fail("wallet-item-duplicate")
    if matches:
        row = matches[0]
        if (
            set(row) not in ({"id", "num"}, {"id", "num", "time_valid"})
            or not _is_uint(row.get("id"), positive=True)
            or not _is_uint(row.get("num"), maximum=limit)
        ):
            _fail("wallet-row-invalid")
        if "time_valid" in row and (
            type(row["time_valid"]) is not int or row["time_valid"] != 0
        ):
            _fail("wallet-expiring")
        if row["num"] != 0 and ident not in balances:
            _fail("wallet-balance-missing")
        if row["num"] != value:
            _fail("wallet-provider-mismatch")
    elif value != 0:
        _fail("wallet-provider-mismatch")

    return value


def _render_point(values: dict[Any, Any], cached_point: int) -> int:
    if POINT_PROVIDER_COMMAND not in values:
        return cached_point
    provider = values[POINT_PROVIDER_COMMAND]
    if type(provider) is not dict or type(provider.get("currency_list")) is not list:
        _fail("render-invalid")
    other_provider = values.get(17009)
    if other_provider is not None:
        if type(other_provider) is not dict or type(other_provider.get("material_list")) is not list:
            _fail("render-invalid")
        for row in other_provider["material_list"]:
            if type(row) is not dict or type(row.get("id")) is bool:
                _fail("render-invalid")
            if type(row.get("id")) is int and row["id"] == POINT_ITEM_ID:
                _fail("wallet-source-conflict")

    matches: list[dict[str, Any]] = []
    for row in provider["currency_list"]:
        if type(row) is not dict or type(row.get("id")) is bool:
            _fail("render-invalid")
        if type(row.get("id")) is int and row["id"] == POINT_ITEM_ID:
            matches.append(row)
    if len(matches) > 1:
        _fail("wallet-item-duplicate")
    if not matches:
        return 0
    row = matches[0]
    if (
        set(row) not in ({"id", "num"}, {"id", "num", "time_valid"})
        or not _is_uint(row.get("id"), positive=True)
        or not _is_uint(row.get("num"), maximum=INT32_MAX)
    ):
        _fail("render-invalid")
    if "time_valid" in row and (type(row["time_valid"]) is not int or row["time_valid"] != 0):
        _fail("wallet-expiring")
    return row["num"]


def _validate_hero_id_list(raw_heroes: Any) -> None:
    if type(raw_heroes) is not list:
        _fail("role-intent-invalid")
    for hid in raw_heroes:
        if not _is_uint(hid, maximum=UINT32_MAX):
            _fail("role-intent-invalid")


def _validate_body_shape(action: str, body: Any) -> None:
    if type(body) is not dict or "context" in body:
        _fail("role-intent-invalid")
    if action == ACTION_BEGIN:
        if set(body) != engine.REQUEST_KEYS:
            _fail("role-intent-invalid")
        if (
            type(body["dest"]) is not int
            or type(body["activity_id"]) is not int
            or body["activity_id"] not in engine.VALID_ACTIVITY_IDS
            or type(body["story"]) is not bool
            or not _is_uint(body["bid"], positive=True, maximum=engine.BID_MAX_EXCLUSIVE - 1)
        ):
            _fail("role-intent-invalid")
        _validate_hero_id_list(body["hero_ids"])
    elif action == ACTION_SETTLE:
        if set(body) != {"identity", "report"}:
            _fail("role-intent-invalid")
        ident = body["identity"]
        if type(ident) is not dict or set(ident) != engine.IDENTITY_KEYS:
            _fail("role-intent-invalid")
        if (
            not _is_uint(ident["attempt"], positive=True, maximum=UINT64_MAX)
            or type(ident["node_id"]) is not int
            or ident["node_id"] not in engine.BATTLE_NODE_IDS
            or type(ident["real_stage_id"]) is not int
            or type(ident["activity_id"]) is not int
            or ident["activity_id"] not in engine.VALID_ACTIVITY_IDS
            or type(ident["story"]) is not bool
            or not _is_uint(ident["bid"], positive=True, maximum=engine.BID_MAX_EXCLUSIVE - 1)
        ):
            _fail("role-intent-invalid")
        _validate_hero_id_list(ident["hero_ids"])
        rep = body["report"]
        if type(rep) is not dict or set(rep) != engine.REPORT_KEYS:
            _fail("role-intent-invalid")
        if (
            type(rep["outcome"]) is not int
            or rep["outcome"] not in engine.VALID_OUTCOMES
            or not _is_uint(rep["elapsed_ms"], maximum=UINT32_MAX)
        ):
            _fail("role-intent-invalid")
    elif action == ACTION_PUZZLE:
        if (
            set(body) != {"node_id"}
            or type(body["node_id"]) is not int
            or body["node_id"] not in engine.PUZZLE_NODE_IDS
        ):
            _fail("role-intent-invalid")
    elif action == ACTION_MARK:
        if (
            set(body) != {"key"}
            or type(body["key"]) is not int
            or body["key"] not in engine.VALID_MARKS
        ):
            _fail("role-intent-invalid")
    elif action == ACTION_POINT_CLAIM:
        if set(body) != {"reward_ids"}:
            _fail("role-intent-invalid")
        reward_ids = body["reward_ids"]
        if type(reward_ids) is not list or not reward_ids:
            _fail("role-intent-invalid")
        seen: set[int] = set()
        for rid in reward_ids:
            if type(rid) is not int or rid not in engine.KNOWN_POINT_REWARD_IDS or rid in seen:
                _fail("role-intent-invalid")
            seen.add(rid)
    else:
        _fail("role-intent-invalid")


def _validate_notifications(
    raw_notifications: Any, *, label: str = "notification-invalid"
) -> list[tuple[int, str, dict[str, Any]]]:
    if type(raw_notifications) is not list:
        _fail(label)
    cleaned: list[tuple[int, str, dict[str, Any]]] = []
    for entry in raw_notifications:
        if type(entry) is not tuple or len(entry) != 3:
            _fail(label)
        cmd, schema, body = entry
        if (
            type(cmd) is not int
            or cmd != 17023
            or type(schema) is not str
            or schema != "p17_pb.sc_17023"
            or type(body) is not dict
        ):
            _fail(label)
        _check_basic_tree(body, label=label)
        cleaned.append((cmd, schema, deepcopy(body)))
    return cleaned


def _validate_effects(effects: Any, state: dict[str, Any]) -> None:
    if type(effects) is not dict or set(effects) != _EFFECT_FIELDS:
        _fail("state-invalid")
    if (
        type(effects["action"]) is not str
        or effects["action"] not in _ACTION_SET
        or type(effects["changed"]) is not bool
        or not _is_hex64(effects["before_sha256"])
        or not _is_hex64(effects["after_sha256"])
        or not _is_hex64(effects["context_sha256"])
        or effects["after_sha256"] != _canonical_sha256(state)
        or effects["items"] != effects["rewards"]
        or not _is_uint(effects["point_after"], maximum=INT32_MAX)
    ):
        _fail("state-invalid")
    if (
        type(effects["rewards"]) is not list
        or type(effects["first_receipts"]) is not list
        or type(effects["point_receipts"]) is not list
        or type(effects["new_archives"]) is not list
        or type(effects["response"]) is not dict
    ):
        _fail("state-invalid")
    _validate_notifications(effects["notifications"], label="state")


def allowed_targets(values: Any = None) -> dict[str, set[int]]:
    """Return unconditional finite Skuld target capability; root restricts eligibility."""
    return {"skuld_v1": {ACTIVITY_ID}}


def validate_intent(tx: Any) -> None:
    """Strictly validate the role transaction envelope and Skuld intent tree."""
    if (
        type(tx) is not dict
        or set(tx) != _TX_FIELDS
        or type(tx.get("kind")) is not str
        or tx["kind"] not in TRANSACTION_KINDS
        or type(tx.get("target_id")) is not int
        or tx["target_id"] != ACTIVITY_ID
        or type(tx.get("items")) is not list
        or tx["items"] != []
        or not _is_uint(tx.get("timestamp"), positive=True, maximum=UINT32_MAX)
    ):
        _fail("role-intent-invalid")
    req = tx["request"]
    if type(req) is not dict or set(req) != _REQUEST_FIELDS:
        _fail("role-intent-invalid")
    action = req["action"]
    if type(action) is not str or action not in _ACTION_SET:
        _fail("role-intent-invalid")
    if (
        not _is_hex64(req["before_sha256"])
        or not _is_hex64(req["after_sha256"])
        or not _is_hex64(req["effect_sha256"])
    ):
        _fail("role-intent-invalid")
    _validate_context_dict(req["context"], code="role-intent-invalid")
    _validate_body_shape(action, req["body"])
    _check_basic_tree(tx, label="role-intent")


validate_transaction = validate_intent


def _run_engine_action(
    before: dict[str, Any],
    action: str,
    body: dict[str, Any],
    timestamp: int,
    point_before: int,
    *,
    context: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    receipt_nodes = tuple(context["receipt_nodes"])
    receipt_points = tuple(context["receipt_points"])
    if action == ACTION_BEGIN:
        after = engine.begin(before, body, timestamp)
        raw_eff = {
            "action": ACTION_BEGIN,
            "changed": before != after,
            "rewards": [],
            "first_receipts": [],
            "point_receipts": [],
            "new_archives": [],
            "response": {},
        }
        return after, raw_eff
    if action == ACTION_SETTLE:
        return engine.settle(
            before,
            body["identity"],
            body["report"],
            timestamp,
            receipt_nodes=receipt_nodes,
        )
    if action == ACTION_PUZZLE:
        return engine.complete_puzzle(
            before,
            body["node_id"],
            timestamp,
            receipt_nodes=receipt_nodes,
        )
    if action == ACTION_MARK:
        return engine.set_mark(before, body["key"], timestamp)
    if action == ACTION_POINT_CLAIM:
        return engine.claim_points(
            before,
            body["reward_ids"],
            timestamp,
            point_before,
            receipt_ids=receipt_points,
        )
    _fail("role-intent-invalid")


def _apply_rewards(
    own: dict[str, Any],
    values: dict[Any, Any],
    next_balances: dict[int, int],
    next_sources: dict[int, int],
    rewards: list[dict[str, int]],
    timestamp: int,
) -> tuple[dict[int, dict[str, Any]], list[tuple[int, str, dict[str, Any]]]]:
    for row in rewards:
        if (
            type(row) is not dict
            or set(row) != {"id", "num"}
            or not _is_uint(row["id"], positive=True, maximum=UINT32_MAX)
            or not _is_uint(row["num"], positive=True, maximum=UINT32_MAX)
        ):
            _fail("wallet-reward-invalid")
        rule = grant_rules.ITEM_RULES.get(row["id"])
        if type(rule) is not dict:
            _fail("wallet-reward-invalid")
        provider_id = grants.wallet_provider(row["id"])
        if provider_id is not None:
            if provider_id not in _WALLET_PROVIDERS:
                _fail("wallet-source")
            current_amount = _wallet_value(values, next_balances, next_sources, row["id"])
            limit = INT32_MAX if provider_id == 15009 else UINT32_MAX
            if current_amount > limit - row["num"]:
                _fail("wallet-overflow")
        elif rule.get("type") not in grants._PROFILE_ROUTES:
            _fail("wallet-reward-invalid")

    projected = preview_values_with_balances(values, next_balances, next_sources)
    result = grants.grant_rewards(own, projected, rewards, timestamp)
    if result.own != own:
        _fail("unexpected-account-hero-grant")
    if any(cmd != PROFILE_PROVIDER_COMMAND for cmd in result.provider_updates):
        _fail("unexpected-provider-update")
    updates = deepcopy(result.provider_updates)
    notes = _validate_notifications(result.notifications)

    for ident, amount in sorted(result.wallet_rewards.items()):
        source = grants.wallet_provider(ident)
        if source not in _WALLET_PROVIDERS or result.wallet_sources.get(ident) != source:
            _fail("wallet-source")
        current_amount = _wallet_value(projected, next_balances, next_sources, ident)
        limit = INT32_MAX if source == 15009 else UINT32_MAX
        if type(amount) is not int or amount <= 0 or current_amount > limit - amount:
            _fail("wallet-overflow")
        next_balances[ident] = current_amount + amount
        next_sources[ident] = source

    return updates, notes


def _evaluate_transition(
    before: dict[str, Any],
    action: str,
    body: dict[str, Any],
    timestamp: int,
    own: dict[str, Any],
    values: dict[Any, Any],
    balances: dict[int, int],
    sources: dict[int, int],
    *,
    context: dict[str, Any],
) -> tuple[
    dict[str, Any],
    dict[str, Any],
    str,
    str,
    str,
    dict[int, int],
    dict[int, int],
    dict[int, dict[str, Any]],
    int,
]:
    before_sha256 = _canonical_sha256(before)
    context_sha256 = _canonical_sha256(context)
    point_before = _wallet_value(values, balances, sources, POINT_ITEM_ID)

    after, raw_eff = _run_engine_action(
        before, action, body, timestamp, point_before, context=context
    )
    changed = before != after
    if raw_eff["changed"] is not changed:
        _fail("state-invalid")

    rewards = deepcopy(raw_eff["rewards"])
    next_balances = dict(balances)
    next_sources = dict(sources)
    updates: dict[int, dict[str, Any]] = {}
    notes: list[tuple[int, str, dict[str, Any]]] = []

    if rewards:
        if action not in (ACTION_SETTLE, ACTION_PUZZLE, ACTION_POINT_CLAIM) or not changed:
            _fail("wallet-reward-invalid")
        updates, notes = _apply_rewards(
            own, values, next_balances, next_sources, rewards, timestamp
        )
        if action == ACTION_POINT_CLAIM and POINT_ITEM_ID in next_balances:
            # Point claims must never spend or mint item 76.
            if next_balances[POINT_ITEM_ID] != point_before:
                _fail("wallet-reward-invalid")

    point_after = next_balances.get(POINT_ITEM_ID, 0)
    if not _is_uint(point_after, maximum=INT32_MAX):
        _fail("wallet-overflow")

    after_sha256 = _canonical_sha256(after)
    effects = {
        "action": action,
        "changed": changed,
        "before_sha256": before_sha256,
        "after_sha256": after_sha256,
        "context_sha256": context_sha256,
        "rewards": rewards,
        "items": deepcopy(rewards),
        "first_receipts": deepcopy(raw_eff["first_receipts"]),
        "point_receipts": deepcopy(raw_eff["point_receipts"]),
        "new_archives": deepcopy(raw_eff["new_archives"]),
        "response": deepcopy(raw_eff["response"]),
        "notifications": notes,
        "point_after": point_after,
    }
    effect_sha256 = _canonical_sha256(effects)
    return (
        after,
        effects,
        before_sha256,
        after_sha256,
        effect_sha256,
        next_balances,
        next_sources,
        updates,
        point_after,
    )


class Projector:
    """Finite detached Skuld projector for the existing role transaction engine."""

    PROVIDER_COMMAND = PROVIDER_COMMAND
    REPLAY_KEY = REPLAY_KEY
    RENDER_LAST = RENDER_LAST

    def __init__(self, values: Any) -> None:
        if type(values) is not dict:
            _fail("provider-unavailable")
        fresh = _is_fresh(values)
        raw_24051 = values.get(PROVIDER_COMMAND)
        if raw_24051 is not None and type(raw_24051) is not dict:
            _fail("provider-invalid")
        if raw_24051 is not None:
            engine.init(_DUMMY_SAVE_ID, 0, provider=raw_24051, fresh=fresh)
            if "point" in raw_24051 and not _is_uint(raw_24051["point"], maximum=INT32_MAX):
                _fail("provider-invalid")
        raw_24043 = _parse_archives_provider(values.get(ARCHIVES_PROVIDER_COMMAND))

        self._provider: dict[str, Any] | None = (
            deepcopy(raw_24051) if raw_24051 is not None else None
        )
        self._archives_provider: dict[str, list[int]] | None = raw_24043
        self._fresh: bool = fresh
        self._state: dict[str, Any] | None = None
        self._provider_updates: dict[int, dict[str, Any]] = {}
        self._effects: dict[str, Any] = {}
        self._changed: bool = False
        self.validate_current()

    def validate_current(self) -> None:
        actual = vars(self)
        if set(actual) != _PROJECTOR_FIELDS:
            _fail("state-invalid")
        if type(self._fresh) is not bool or type(self._changed) is not bool:
            _fail("state-invalid")
        if type(self._provider_updates) is not dict:
            _fail("state-invalid")

        if self._provider is not None:
            if type(self._provider) is not dict:
                _fail("state-invalid")
            _check_basic_tree(self._provider, label="state")
        if self._archives_provider is not None:
            _parse_archives_provider(self._archives_provider, label="state")
            _check_basic_tree(self._archives_provider, label="state")

        if self._state is None:
            if (
                self._provider_updates != {}
                or self._effects != {}
                or self._changed is not False
            ):
                _fail("state-invalid")
            if self._provider is not None:
                engine.init(_DUMMY_SAVE_ID, 0, provider=self._provider, fresh=self._fresh)
                if "point" in self._provider and not _is_uint(
                    self._provider["point"], maximum=INT32_MAX
                ):
                    _fail("state-invalid")
            return

        _check_basic_tree(self._state, label="state")
        _check_basic_tree(self._effects, label="state", allow_tuples=True)
        canonical = engine.validate(self._state)
        if canonical != self._state:
            _fail("state-invalid")
        if type(self._provider) is not dict or not _is_uint(
            self._provider.get("point"), maximum=INT32_MAX
        ):
            _fail("state-invalid")
        if self._provider != engine.render(canonical, self._provider["point"]):
            _fail("state-invalid")
        _validate_effects(self._effects, canonical)

        if self._provider_updates:
            if set(self._provider_updates) != {PROFILE_PROVIDER_COMMAND}:
                _fail("state-invalid")
            if self._effects["action"] != ACTION_POINT_CLAIM or not self._changed:
                _fail("state-invalid")
            updated_32009 = self._provider_updates[PROFILE_PROVIDER_COMMAND]
            if type(updated_32009) is not dict:
                _fail("state-invalid")
            _check_basic_tree(updated_32009, label="state")

    def current(
        self,
        values: Any,
        balances: Any,
        sources: Any,
        now: Any,
    ) -> dict[str, Any]:
        self.validate_current()
        if not _is_uint(now, positive=True, maximum=UINT32_MAX):
            _fail("timestamp-invalid")
        ctx = _context(values)
        _wallet_value(values, balances, sources, POINT_ITEM_ID)

        if self._state is None:
            return engine.init(
                ctx["save_id"],
                now,
                provider=self._provider,
                fresh=self._fresh,
            )
        if self._state["save_id"] != ctx["save_id"]:
            _fail("save-mismatch")
        return deepcopy(self._state)

    def _apply(
        self,
        tx: Any,
        own: Any,
        values: Any,
        balances: Any,
        sources: Any,
    ) -> tuple[Projector, dict[int, int], dict[int, int]]:
        validate_intent(tx)
        if type(own) is not dict:
            _fail("owned-invalid")
        if (
            type(values) is not dict
            or type(balances) is not dict
            or type(sources) is not dict
            or balances is sources
        ):
            _fail("wallet-source")

        ts = tx["timestamp"]
        before = self.current(values, balances, sources, ts)
        req = tx["request"]
        event_context = _validate_context_dict(req["context"], code="context-invalid")
        if event_context["save_id"] != before["save_id"]:
            _fail("save-mismatch")
        if req["before_sha256"] != _canonical_sha256(before):
            _fail("stale-state")

        (
            after,
            effects,
            _before_sha,
            actual_after_sha,
            actual_effect_sha,
            next_balances,
            next_sources,
            updates,
            point_after,
        ) = _evaluate_transition(
            before,
            req["action"],
            req["body"],
            ts,
            own,
            values,
            balances,
            sources,
            context=event_context,
        )
        if (
            actual_after_sha != req["after_sha256"]
            or actual_effect_sha != req["effect_sha256"]
        ):
            _fail("intent-tamper")

        trial = deepcopy(self)
        trial._state = after
        trial._provider = engine.render(after, point_after)
        trial._provider_updates = updates
        trial._effects = effects
        trial._changed = bool(effects["changed"])
        trial.validate_current()
        return trial, next_balances, next_sources

    def preview(
        self,
        tx: Any,
        own: Any,
        values: Any,
        balances: Any,
        sources: Any,
    ) -> tuple[Projector, dict[int, int], dict[int, int]]:
        return self._apply(tx, own, values, balances, sources)

    def apply(
        self,
        tx: Any,
        own: Any,
        values: Any,
        balances: Any,
        sources: Any,
    ) -> list[dict[str, int]]:
        trial, next_balances, next_sources = self._apply(
            tx, own, values, balances, sources
        )
        self.__dict__.update(trial.__dict__)
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        return deepcopy(self._effects["items"])

    def private_response_dto(self) -> dict[str, Any]:
        self.validate_current()
        return {
            "effects": deepcopy(self._effects),
            "changed": self._changed,
            "state": deepcopy(self._state),
        }

    def private_state_dto(self) -> dict[str, Any] | None:
        self.validate_current()
        return deepcopy(self._state)

    def _merge(self, values: Any, *, detached: bool) -> dict[Any, Any]:
        self.validate_current()
        if type(values) is not dict:
            _fail("render-invalid")

        incoming_24043 = _parse_archives_provider(
            values.get(ARCHIVES_PROVIDER_COMMAND), label="render-invalid"
        )
        if self._state is None:
            if values.get(PROVIDER_COMMAND) is None and self._provider is not None:
                values[PROVIDER_COMMAND] = (
                    deepcopy(self._provider) if detached else self._provider
                )
            if (
                self._provider is not None
                or self._archives_provider is not None
                or incoming_24043 is not None
            ):
                cold_state = engine.init(
                    _DUMMY_SAVE_ID, 0, provider=self._provider, fresh=self._fresh
                )
                merged_24043 = _merge_archives_provider(
                    incoming_24043,
                    self._archives_provider,
                    engine.archive_ids(cold_state),
                )
                values[ARCHIVES_PROVIDER_COMMAND] = (
                    deepcopy(merged_24043) if detached else merged_24043
                )
            return values

        cached_point = self._provider["point"]
        render_point = _render_point(values, cached_point)
        rendered_24051 = engine.render(self._state, render_point)
        merged_24043 = _merge_archives_provider(
            incoming_24043,
            self._archives_provider,
            engine.archive_ids(self._state),
        )
        values[PROVIDER_COMMAND] = (
            deepcopy(rendered_24051) if detached else rendered_24051
        )
        values[ARCHIVES_PROVIDER_COMMAND] = (
            deepcopy(merged_24043) if detached else merged_24043
        )
        return values

    def render_into(self, values: Any) -> dict[Any, Any]:
        return self._merge(values, detached=True)

    def replay_into(self, values: Any) -> dict[Any, Any]:
        return self._merge(values, detached=False)


def make_intent(
    projector: Projector,
    action: str,
    body: dict[str, Any],
    now: int,
    own: dict[str, Any],
    values: dict[Any, Any],
    balances: dict[int, int],
    sources: dict[int, int],
) -> dict[str, Any]:
    """Construct, digest, and preview-verify a durable skuld_v1 role transaction."""
    if type(projector) is not Projector or type(action) is not str or action not in _ACTION_SET:
        _fail("role-intent-invalid")
    if not _is_uint(now, positive=True, maximum=UINT32_MAX):
        _fail("timestamp-invalid")
    _validate_body_shape(action, body)
    if type(own) is not dict:
        _fail("owned-invalid")

    ctx = _context(values)
    before = projector.current(values, balances, sources, now)
    if before["save_id"] != ctx["save_id"]:
        _fail("save-mismatch")

    event_context = deepcopy(ctx)
    _after, _effects, before_sha256, after_sha256, effect_sha256, *_rest = (
        _evaluate_transition(
            before,
            action,
            body,
            now,
            own,
            values,
            balances,
            sources,
            context=event_context,
        )
    )
    tx: dict[str, Any] = {
        "kind": "skuld_v1",
        "target_id": ACTIVITY_ID,
        "items": [],
        "timestamp": now,
        "request": {
            "action": action,
            "body": deepcopy(body),
            "context": event_context,
            "before_sha256": before_sha256,
            "after_sha256": after_sha256,
            "effect_sha256": effect_sha256,
        },
    }
    validate_intent(tx)
    projector.preview(tx, own, values, balances, sources)
    return tx


__all__ = [
    "ACTIONS",
    "ACTION_BEGIN",
    "ACTION_MARK",
    "ACTION_POINT_CLAIM",
    "ACTION_PUZZLE",
    "ACTION_SETTLE",
    "ACTIVITY_ID",
    "ARCHIVES_PROVIDER_COMMAND",
    "DEPENDENCY_PROVIDER_COMMANDS",
    "EXTRA_PROVIDER_COMMANDS",
    "INT32_MAX",
    "MAX_STATE_BYTES",
    "NO_TASK_EFFECT",
    "POINT_ITEM_ID",
    "POINT_PROVIDER_COMMAND",
    "PROFILE_PROVIDER_COMMAND",
    "PROVIDER_COMMAND",
    "Projector",
    "RENDER_LAST",
    "REPLAY_KEY",
    "RPC_SPECS",
    "RULES_DOCUMENT",
    "RULES_SHA256",
    "TRANSACTION_KINDS",
    "UINT32_MAX",
    "UINT64_MAX",
    "allowed_targets",
    "make_intent",
    "validate_intent",
    "validate_transaction",
]
