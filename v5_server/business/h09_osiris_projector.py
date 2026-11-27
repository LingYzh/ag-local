"""Detached finite Osiris projector, transaction intent, and grant bridge."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from typing import Any

from . import h07_gear_rpc
from . import h08_item_grant_rules as grant_rules
from . import h08_item_grants as grants
from . import h09_osiris as engine
from . import h09_osiris_data as data
from . import h09_osiris_seed as seed

PROVIDER_COMMAND = 68171
PROFILE_PROVIDER_COMMAND = 32009
REPLAY_KEY = (PROVIDER_COMMAND, "osiris-v1")
TRANSACTION_KINDS = frozenset({"osiris_v1"})
ACTIVITY_ID = engine.ACTIVITY_ID
RPC_SPECS: dict[int, Any] = {}
NO_TASK_EFFECT = True
RENDER_LAST = True
DEPENDENCY_PROVIDER_COMMANDS = (32009, 15009, 17009, 17007)
EXTRA_PROVIDER_COMMANDS = (32009,)

INT32_MAX = engine.INT32_MAX
UINT32_MAX = engine.UINT32_MAX
UINT64_MAX = engine.UINT64_MAX
MAX_STATE_BYTES = 64 * 1024

ACTION_BEGIN = "begin"
ACTION_SETTLE = "settle"
ACTION_POINT_CLAIM = "point_claim"
ACTIONS = (ACTION_BEGIN, ACTION_SETTLE, ACTION_POINT_CLAIM)

_CONTEXT_KEY = -70
_FRESH_POLICY_VERSION = 10
_DUMMY_SAVE_ID = "00000000-0000-4000-8000-000000000000"
_MAX_TREE_DEPTH = 64

_CONTEXT_FIELDS = frozenset(("version", "save_id", "receipt_points", "limited_active"))
_TX_FIELDS = frozenset(("kind", "target_id", "items", "timestamp", "request"))
_REQUEST_FIELDS = frozenset(
    ("action", "body", "context", "before_sha256", "after_sha256", "effect_sha256")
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
        "point_receipts",
        "mechanic_tasks_added",
        "response",
        "notifications",
    )
)
_PROJECTOR_FIELDS = frozenset(
    (
        "_provider",
        "_points_provider",
        "_fresh",
        "_state",
        "_provider_updates",
        "_effects",
        "_changed",
    )
)
_ALLOWED_NOTIFICATION_SCHEMAS = {
    17023: "p17_pb.sc_17023",
    68173: "p68_pb.sc_68173",
    68175: "p68_pb.sc_68175",
    68177: "p68_pb.sc_68177",
    60105: "p60_pb.sc_60105",
    60107: "p60_pb.sc_60107",
    60201: "p60_pb.sc_60201",
}

DATA_SHA256 = data.DATA_SHA256
ENGINE_RULES_SHA256 = engine.RULES_SHA256
GRANT_RULES_SHA256 = grant_rules.RULES_SHA256
SEED_RULES_SHA256 = seed.RULES_SHA256

RULES_DOCUMENT = {
    "version": 1,
    "activity_id": ACTIVITY_ID,
    "provider_command": PROVIDER_COMMAND,
    "profile_provider_command": PROFILE_PROVIDER_COMMAND,
    "replay_key": list(REPLAY_KEY),
    "transaction_kinds": sorted(TRANSACTION_KINDS),
    "dependency_provider_commands": list(DEPENDENCY_PROVIDER_COMMANDS),
    "extra_provider_commands": list(EXTRA_PROVIDER_COMMANDS),
    "actions": list(ACTIONS),
    "context_key": _CONTEXT_KEY,
    "context_fields": sorted(_CONTEXT_FIELDS),
    "fresh_policy_version": _FRESH_POLICY_VERSION,
    "tx_fields": sorted(_TX_FIELDS),
    "request_fields": sorted(_REQUEST_FIELDS),
    "effect_fields": sorted(_EFFECT_FIELDS),
    "projector_fields": sorted(_PROJECTOR_FIELDS),
    "allowed_notification_schemas": {
        str(cmd): schema
        for cmd, schema in sorted(_ALLOWED_NOTIFICATION_SCHEMAS.items())
    },
    "currency_limit": INT32_MAX,
    "material_limit": UINT32_MAX,
    "max_state_bytes": MAX_STATE_BYTES,
    "no_task_effect": NO_TASK_EFFECT,
    "render_last": RENDER_LAST,
    "data_sha256": DATA_SHA256,
    "engine_rules_sha256": ENGINE_RULES_SHA256,
    "grant_rules_sha256": GRANT_RULES_SHA256,
    "seed_rules_sha256": SEED_RULES_SHA256,
    "seed_key": seed.SEED_KEY,
    "wallet_isolated_point": True,
    "render_never_touches_profile_or_generic_point": True,
    "role_protocol_positive_timestamp": True,
    "active_state_requires_nonempty_changed_effects_and_after_sha256": True,
    "known_mechanic_task_ids": sorted(engine.MECHANIC_TASK_IDS),
    "cold_dto_cross_checks": {
        "effects_after_sha256_equals_state_sha256": True,
        "point_receipts_subset_claimed_points": True,
        "mechanic_tasks_added_known_and_subset_mechanic_tasks": True,
        "begin_forbids_rewards_items_point_receipts_mechanic_tasks": True,
        "settle_forbids_rewards_items_point_receipts": True,
        "point_claim_forbids_mechanic_tasks_and_requires_nonempty_exact_tier_rewards": True,
        "provider_updates_only_on_changed_point_claim": True,
    },
}
RULES_SHA256 = hashlib.sha256(
    json.dumps(
        RULES_DOCUMENT,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("ascii")
).hexdigest()


def _is_int(value: Any) -> bool:
    return type(value) is int


def _uint(value: Any, *, positive: bool = False, maximum: int = UINT32_MAX) -> bool:
    minimum = 1 if positive else 0
    return type(value) is int and minimum <= value <= maximum


def _is_sha256_hex(value: Any) -> bool:
    if type(value) is not str or len(value) != 64:
        return False
    return all(ch in "0123456789abcdef" for ch in value)


def _is_uuid4_str(value: Any) -> bool:
    if type(value) is not str or len(value) != 36:
        return False
    parts = value.split("-")
    if [len(part) for part in parts] != [8, 4, 4, 4, 12]:
        return False
    hex_chars = "".join(parts)
    if not all(ch in "0123456789abcdef" for ch in hex_chars):
        return False
    return parts[2][0] == "4" and parts[3][0] in {"8", "9", "a", "b"}


def _check_basic_tree(
    value: Any, label: str, *, allow_unicode: bool = False, depth: int = 0
) -> None:
    if depth > _MAX_TREE_DEPTH:
        raise ValueError(f"osiris-tree-too-deep:{label}")
    if value is None or type(value) is bool or type(value) is int:
        return
    if type(value) is str:
        if not allow_unicode and not value.isascii():
            raise ValueError(f"osiris-non-ascii:{label}")
        return
    if type(value) is list:
        for item in value:
            _check_basic_tree(item, label, allow_unicode=allow_unicode, depth=depth + 1)
        return
    if type(value) is dict:
        for key, item in value.items():
            if type(key) is not str:
                raise ValueError(f"osiris-dict-key-invalid:{label}")
            if not allow_unicode and not key.isascii():
                raise ValueError(f"osiris-non-ascii:{label}")
            _check_basic_tree(item, label, allow_unicode=allow_unicode, depth=depth + 1)
        return
    raise ValueError(f"osiris-unsupported-type:{label}:{type(value).__name__}")


def _canonical_json(value: Any, *, allow_unicode: bool = False) -> str:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=not allow_unicode,
        allow_nan=False,
    )


def _canonical_sha256(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("ascii")).hexdigest()


def _bounded_size(value: Any, label: str, *, allow_unicode: bool = False) -> None:
    _check_basic_tree(value, label, allow_unicode=allow_unicode)
    encoded = _canonical_json(value, allow_unicode=allow_unicode).encode("utf-8")
    if len(encoded) > MAX_STATE_BYTES:
        raise ValueError(f"osiris-state-size-exceeded:{label}:{len(encoded)}")


def _read_fresh_flag(values: dict[Any, Any]) -> bool:
    if 0 not in values:
        return False
    marker = values[0]
    if type(marker) is not dict:
        raise ValueError("osiris-fresh-marker-invalid")
    return marker == {"fresh_policy_version": _FRESH_POLICY_VERSION}


def _validate_context_dict(ctx: Any) -> dict[str, Any]:
    if type(ctx) is not dict or set(ctx) != _CONTEXT_FIELDS:
        raise ValueError("osiris-context-invalid")
    if ctx["version"] != 1 or type(ctx["version"]) is not int:
        raise ValueError("osiris-context-version-invalid")
    if not _is_uuid4_str(ctx["save_id"]):
        raise ValueError("osiris-context-save-id-invalid")
    if type(ctx["limited_active"]) is not bool:
        raise ValueError("osiris-context-limited-active-invalid")
    receipts = ctx["receipt_points"]
    if type(receipts) is not list:
        raise ValueError("osiris-context-receipt-points-invalid")
    prev = 0
    for rid in receipts:
        if not _is_int(rid) or rid not in engine.KNOWN_POINT_REWARD_IDS or rid <= prev:
            raise ValueError("osiris-context-receipt-points-invalid")
        prev = rid
    return deepcopy(ctx)


def _context(values: dict[Any, Any]) -> dict[str, Any]:
    if type(values) is not dict or _CONTEXT_KEY not in values:
        raise ValueError("osiris-context-missing")
    return _validate_context_dict(values[_CONTEXT_KEY])


def _extract_owned_heroes(own: Any) -> tuple[int, ...]:
    if type(own) is not dict:
        raise ValueError("osiris-own-invalid")
    if "hero_info_list" not in own:
        return ()
    rows = own["hero_info_list"]
    if type(rows) is not list:
        raise ValueError("osiris-hero-list-invalid")
    seen: set[int] = set()
    owned: list[int] = []
    for row in rows:
        if type(row) is not dict or type(row.get("hero_base_info")) is not dict:
            raise ValueError("osiris-hero-row-invalid")
        hero_id = row["hero_base_info"].get("id")
        if not _uint(hero_id, positive=True) or hero_id in seen:
            raise ValueError("osiris-hero-id-invalid")
        seen.add(hero_id)
        if "unlock" in row:
            unlock = row["unlock"]
            if not _is_int(unlock) or unlock not in (0, 1):
                raise ValueError("osiris-hero-unlock-invalid")
            if unlock == 1:
                owned.append(hero_id)
    return tuple(sorted(owned))


def _validate_reward_items(items: Any, label: str) -> list[dict[str, int]]:
    if type(items) is not list:
        raise ValueError(f"osiris-items-invalid:{label}")
    seen: set[int] = set()
    cleaned: list[dict[str, int]] = []
    for row in items:
        if type(row) is not dict or set(row) != {"id", "num"}:
            raise ValueError(f"osiris-item-row-invalid:{label}")
        item_id = row["id"]
        num = row["num"]
        if (
            not _uint(item_id, positive=True)
            or not _uint(num, positive=True)
            or item_id in seen
        ):
            raise ValueError(f"osiris-item-values-invalid:{label}")
        seen.add(item_id)
        cleaned.append({"id": item_id, "num": num})
    return cleaned


def _validate_hero_refs_shape(refs: Any, label: str) -> None:
    if type(refs) is not list or not (1 <= len(refs) <= 3):
        raise ValueError(f"osiris-hero-refs-invalid:{label}")
    for row in refs:
        if type(row) is not dict or set(row) != {"hero_id", "hero_type"}:
            raise ValueError(f"osiris-hero-ref-invalid:{label}")
        if not _uint(row["hero_id"], positive=True) or row["hero_type"] not in (1, 2):
            raise ValueError(f"osiris-hero-ref-values-invalid:{label}")


def _validate_body_shape(action: Any, body: Any) -> None:
    if type(action) is not str or action not in ACTIONS:
        raise ValueError("osiris-action-invalid")
    if type(body) is not dict:
        raise ValueError("osiris-body-invalid")
    if action == ACTION_BEGIN:
        if set(body) != engine.REQUEST_KEYS:
            raise ValueError("osiris-begin-body-keys-invalid")
        if not _uint(body["real_stage_id"], positive=True) or not _uint(
            body["activity_id"], positive=True
        ):
            raise ValueError("osiris-begin-ids-invalid")
        if not _uint(body["bid"], positive=True, maximum=engine.MAX_BID):
            raise ValueError("osiris-begin-bid-invalid")
        _validate_hero_refs_shape(body["hero_refs"], "begin.hero_refs")
        return
    if action == ACTION_SETTLE:
        if set(body) != {"identity", "report"}:
            raise ValueError("osiris-settle-body-keys-invalid")
        identity = body["identity"]
        report = body["report"]
        if type(identity) is not dict or set(identity) != engine.IDENTITY_KEYS:
            raise ValueError("osiris-settle-identity-invalid")
        if not _uint(identity["attempt"], positive=True, maximum=UINT64_MAX):
            raise ValueError("osiris-settle-attempt-invalid")
        if not _uint(identity["real_stage_id"], positive=True) or not _uint(
            identity["activity_id"], positive=True
        ):
            raise ValueError("osiris-settle-ids-invalid")
        if not _uint(identity["bid"], positive=True, maximum=engine.MAX_BID):
            raise ValueError("osiris-settle-bid-invalid")
        _validate_hero_refs_shape(identity["hero_refs"], "settle.identity.hero_refs")
        if type(report) is not dict or set(report) != engine.REPORT_KEYS:
            raise ValueError("osiris-settle-report-invalid")
        if not _is_int(report["outcome"]) or report["outcome"] not in engine.VALID_OUTCOMES:
            raise ValueError("osiris-settle-outcome-invalid")
        if not _uint(report["elapsed_ms"], maximum=UINT32_MAX):
            raise ValueError("osiris-settle-elapsed-invalid")
        stat_ids = report["stat_ids"]
        stat_values = report["stat_values"]
        if (
            type(stat_ids) is not list
            or type(stat_values) is not list
            or len(stat_ids) != len(stat_values)
            or len(stat_ids) > 8
        ):
            raise ValueError("osiris-settle-stats-invalid")
        return
    if set(body) != {"ids"}:
        raise ValueError("osiris-point-claim-body-keys-invalid")
    ids = body["ids"]
    if type(ids) is not list or not ids:
        raise ValueError("osiris-point-claim-ids-invalid")
    seen_ids: set[int] = set()
    for rid in ids:
        if not _is_int(rid) or rid not in engine.KNOWN_POINT_REWARD_IDS or rid in seen_ids:
            raise ValueError("osiris-point-claim-id-invalid")
        seen_ids.add(rid)


def _validate_notifications(notes: Any) -> None:
    if type(notes) is not list:
        raise ValueError("osiris-notifications-invalid")
    for entry in notes:
        if type(entry) is not tuple or len(entry) != 3:
            raise ValueError("osiris-notification-entry-invalid")
        cmd, schema, payload = entry
        if not _is_int(cmd) or cmd not in _ALLOWED_NOTIFICATION_SCHEMAS:
            raise ValueError("osiris-notification-cmd-forbidden")
        if type(schema) is not str or schema != _ALLOWED_NOTIFICATION_SCHEMAS[cmd]:
            raise ValueError("osiris-notification-schema-invalid")
        if type(payload) is not dict:
            raise ValueError("osiris-notification-body-invalid")
        if cmd == 60201:
            if payload.get("activity_id") != ACTIVITY_ID:
                raise ValueError("osiris-notification-60201-activity-mismatch")
            seed.validate_provider(payload)
        _check_basic_tree(payload, f"note:{cmd}")


def _expected_point_claim_rewards(point_receipts: list[int]) -> list[dict[str, int]]:
    totals: dict[int, int] = {}
    for rid in point_receipts:
        row = data.POINT_REWARDS.get(rid)
        if type(row) is not dict:
            raise ValueError(f"osiris-effects-point-reward-unknown:{rid}")
        for item_id, count in row["reward_item_list"]:
            totals[item_id] = totals.get(item_id, 0) + count
    return [{"id": item_id, "num": totals[item_id]} for item_id in sorted(totals)]


def _validate_effects(
    effects: Any, *, state: dict[str, Any] | None = None
) -> None:
    if type(effects) is not dict or set(effects) != _EFFECT_FIELDS:
        raise ValueError("osiris-effects-invalid")
    action = effects["action"]
    if action not in ACTIONS:
        raise ValueError("osiris-effects-action-invalid")
    if effects["changed"] is not True:
        raise ValueError("osiris-effects-changed-invalid")
    for key in ("before_sha256", "after_sha256", "context_sha256"):
        if not _is_sha256_hex(effects[key]):
            raise ValueError(f"osiris-effects-sha-invalid:{key}")
    rewards = _validate_reward_items(effects["rewards"], "effects.rewards")
    items = _validate_reward_items(effects["items"], "effects.items")
    if items != rewards:
        raise ValueError("osiris-effects-items-mismatch")
    if type(effects["point_receipts"]) is not list:
        raise ValueError("osiris-effects-point-receipts-invalid")
    prev_receipt = 0
    for rid in effects["point_receipts"]:
        if not _is_int(rid) or rid not in engine.KNOWN_POINT_REWARD_IDS or rid <= prev_receipt:
            raise ValueError("osiris-effects-point-receipts-invalid")
        prev_receipt = rid
    if type(effects["mechanic_tasks_added"]) is not list:
        raise ValueError("osiris-effects-mechanic-tasks-invalid")
    prev_task = 0
    for task_id in effects["mechanic_tasks_added"]:
        if not _is_int(task_id) or task_id not in engine.MECHANIC_TASK_IDS or task_id <= prev_task:
            raise ValueError("osiris-effects-mechanic-tasks-invalid")
        prev_task = task_id

    if action == ACTION_BEGIN:
        if rewards or items or effects["point_receipts"] or effects["mechanic_tasks_added"]:
            raise ValueError("osiris-begin-effects-unexpected-fields")
        if effects["response"] is not None or effects["notifications"]:
            raise ValueError("osiris-begin-effects-unexpected-response")
    elif action == ACTION_SETTLE:
        if rewards or items or effects["point_receipts"]:
            raise ValueError("osiris-settle-effects-unexpected-rewards")
        if effects["response"] is not None:
            raise ValueError("osiris-settle-effects-unexpected-response")
        if any(cmd in (60107, 17023) for cmd, _schema, _payload in effects["notifications"]):
            raise ValueError("osiris-settle-effects-unexpected-notifications")
    else:
        if effects["mechanic_tasks_added"]:
            raise ValueError("osiris-point-claim-effects-unexpected-mechanic-tasks")
        if not effects["point_receipts"]:
            raise ValueError("osiris-point-claim-effects-empty-receipts")
        expected_rewards = _expected_point_claim_rewards(effects["point_receipts"])
        if rewards != expected_rewards or items != expected_rewards:
            raise ValueError("osiris-point-claim-effects-rewards-mismatch")
        if effects["response"] != {"result": 0, "reward_list": expected_rewards}:
            raise ValueError("osiris-point-claim-effects-response-mismatch")

    response = effects["response"]
    if response is not None and type(response) is not dict:
        raise ValueError("osiris-effects-response-invalid")
    if response is not None:
        _check_basic_tree(response, "effects.response")
    _validate_notifications(effects["notifications"])
    encoded = _canonical_json(effects).encode("utf-8")
    if len(encoded) > MAX_STATE_BYTES:
        raise ValueError(f"osiris-state-size-exceeded:effects:{len(encoded)}")

    if state is not None:
        if effects["after_sha256"] != _canonical_sha256(state):
            raise ValueError("osiris-effects-after-sha256-mismatch")
        if not set(effects["point_receipts"]).issubset(state["claimed_points"]):
            raise ValueError("osiris-effects-point-receipts-not-in-state")
        if not set(effects["mechanic_tasks_added"]).issubset(state["mechanic_tasks"]):
            raise ValueError("osiris-effects-mechanic-tasks-not-in-state")


def _validate_wallet_maps(
    values: dict[Any, Any], balances: Any, sources: Any
) -> None:
    if type(values) is not dict:
        raise ValueError("osiris-values-invalid")
    if type(balances) is not dict or type(sources) is not dict:
        raise ValueError("osiris-wallet-invalid")
    for item_id, amount in balances.items():
        if not _uint(item_id, positive=True) or not _uint(amount, maximum=UINT32_MAX):
            raise ValueError("osiris-wallet-balance-invalid")
        expected_provider = grants.wallet_provider(item_id)
        if expected_provider is not None and item_id in sources:
            if sources[item_id] != expected_provider:
                raise ValueError("osiris-wallet-source-conflict")
    for item_id, cmd in sources.items():
        if not _uint(item_id, positive=True) or not _uint(cmd, positive=True):
            raise ValueError("osiris-wallet-source-invalid")
        expected_provider = grants.wallet_provider(item_id)
        if expected_provider is not None and cmd != expected_provider:
            raise ValueError("osiris-wallet-source-conflict")


def _provider_item_balance(
    projected: dict[Any, Any], provider_cmd: int, item_id: int
) -> int:
    field = "currency_list" if provider_cmd == 15009 else "material_list"
    provider = projected.get(provider_cmd)
    if type(provider) is not dict or type(provider.get(field)) is not list:
        raise ValueError(f"osiris-wallet-provider-unavailable:{provider_cmd}")
    found = None
    for row in provider[field]:
        if type(row) is not dict:
            raise ValueError(f"osiris-wallet-row-invalid:{provider_cmd}")
        if row.get("id") == item_id:
            num = row.get("num")
            if not _uint(num, maximum=UINT32_MAX):
                raise ValueError(f"osiris-wallet-row-num-invalid:{provider_cmd}")
            if found is not None:
                raise ValueError(f"osiris-wallet-duplicate-item:{provider_cmd}:{item_id}")
            found = num
    return 0 if found is None else found


def _apply_rewards(
    own: dict[str, Any],
    values: dict[Any, Any],
    next_balances: dict[int, int],
    next_sources: dict[int, int],
    rewards: list[dict[str, int]],
    timestamp: int,
) -> tuple[dict[int, dict[str, Any]], list[tuple[int, str, dict[str, Any]]]]:
    projected = h07_gear_rpc.preview_values_with_balances(
        values, next_balances, next_sources
    )
    projected_totals: dict[int, int] = {}
    for item in rewards:
        item_id = item["id"]
        delta = item["num"]
        provider_cmd = grants.wallet_provider(item_id)
        if provider_cmd in (15009, 17009):
            if item_id in next_balances and item_id not in next_sources:
                raise ValueError("osiris-wallet-source-missing")
            if item_id in next_sources and next_sources[item_id] != provider_cmd:
                raise ValueError("osiris-wallet-source-conflict")
            current_total = _provider_item_balance(projected, provider_cmd, item_id)
            limit = INT32_MAX if provider_cmd == 15009 else UINT32_MAX
            if current_total + delta > limit or next_balances.get(item_id, 0) + delta > limit:
                label = "currency" if provider_cmd == 15009 else "material"
                raise ValueError(f"osiris-{label}-balance-overflow:{item_id}")
            projected_totals[item_id] = current_total

    own_before = deepcopy(own)
    grant_result = grants.grant_rewards(own, projected, rewards, timestamp)
    if grant_result.own != own_before or own != own_before:
        raise ValueError("osiris-grant-mutated-own")
    if not set(grant_result.provider_updates).issubset({PROFILE_PROVIDER_COMMAND}):
        raise ValueError("osiris-grant-unexpected-provider-update")

    updates = deepcopy(grant_result.provider_updates)
    if PROFILE_PROVIDER_COMMAND in updates:
        _bounded_size(
            updates[PROFILE_PROVIDER_COMMAND], "profile-update", allow_unicode=True
        )

    for item_id, delta in grant_result.wallet_rewards.items():
        expected_source = grant_result.wallet_sources[item_id]
        if item_id in next_sources and next_sources[item_id] != expected_source:
            raise ValueError("osiris-wallet-source-conflict")
        base_amount = projected_totals.get(item_id, next_balances.get(item_id, 0))
        limit = INT32_MAX if expected_source == 15009 else UINT32_MAX
        if base_amount + delta > limit:
            raise ValueError(f"osiris-wallet-balance-overflow:{item_id}")
        next_balances[item_id] = base_amount + delta
        next_sources[item_id] = expected_source

    notes = deepcopy(grant_result.notifications)
    for note in notes:
        if type(note) is not tuple or len(note) != 3 or note[:2] != (17023, "p17_pb.sc_17023"):
            raise ValueError("osiris-grant-notification-invalid")
    return updates, notes


def _evaluate_transition(
    state_before: dict[str, Any],
    action: str,
    body: dict[str, Any],
    event_context: dict[str, Any],
    timestamp: int,
    own: dict[str, Any],
    values: dict[Any, Any],
    balances: dict[int, int],
    sources: dict[int, int],
) -> tuple[
    dict[str, Any],
    dict[str, Any],
    dict[int, int],
    dict[int, int],
    dict[int, dict[str, Any]],
    dict[str, Any],
    dict[str, Any],
]:
    before = engine.validate(state_before)
    if event_context["save_id"] != before["save_id"]:
        raise ValueError("osiris-context-save-mismatch")
    _validate_body_shape(action, body)

    next_balances = deepcopy(balances)
    next_sources = deepcopy(sources)
    provider_updates: dict[int, dict[str, Any]] = {}

    if action == ACTION_BEGIN:
        owned_heroes = _extract_owned_heroes(own)
        after = engine.begin(
            before, deepcopy(body), timestamp, owned_heroes=owned_heroes
        )
        raw_eff = {
            "changed": before != after,
            "rewards": [],
            "point_receipts": [],
            "mechanic_tasks_added": [],
            "response": None,
            "notifications": [],
        }
    elif action == ACTION_SETTLE:
        after, raw_eff = engine.settle(
            before,
            deepcopy(body["identity"]),
            deepcopy(body["report"]),
            timestamp,
            limited_active=event_context["limited_active"],
        )
    else:
        after, raw_eff = engine.claim_points(
            before,
            deepcopy(body["ids"]),
            timestamp,
            receipt_points=tuple(event_context["receipt_points"]),
        )

    after = engine.validate(after)
    _bounded_size(after, "state")

    rewards = deepcopy(raw_eff["rewards"])
    items = [{"id": row["id"], "num": row["num"]} for row in rewards]
    notifications = deepcopy(raw_eff["notifications"])
    if rewards:
        provider_updates, grant_notes = _apply_rewards(
            own, values, next_balances, next_sources, rewards, timestamp
        )
        notifications.extend(grant_notes)
    _validate_notifications(notifications)

    effects = {
        "action": action,
        "changed": bool(raw_eff["changed"]),
        "before_sha256": _canonical_sha256(before),
        "after_sha256": _canonical_sha256(after),
        "context_sha256": _canonical_sha256(event_context),
        "rewards": deepcopy(rewards),
        "items": items,
        "point_receipts": deepcopy(raw_eff["point_receipts"]),
        "mechanic_tasks_added": deepcopy(raw_eff["mechanic_tasks_added"]),
        "response": deepcopy(raw_eff["response"]),
        "notifications": notifications,
    }
    _validate_effects(effects, state=after)

    next_provider = engine.render(after)
    _bounded_size(next_provider, "rendered-provider")
    next_points_provider = engine.point_payload(after)
    seed.validate_provider(next_points_provider)
    _bounded_size(next_points_provider, "rendered-points-provider")

    return (
        after,
        effects,
        next_balances,
        next_sources,
        provider_updates,
        next_provider,
        next_points_provider,
    )


def allowed_targets(values: dict[Any, Any] | None = None) -> dict[str, set[int]]:
    """Return the fixed single activity target permitted for Osiris intents."""
    if values is not None and type(values) is not dict:
        raise ValueError("osiris-values-invalid")
    return {"osiris_v1": {ACTIVITY_ID}}


def validate_intent(tx: Any) -> None:
    """Strictly validate an Osiris role transaction envelope."""
    if type(tx) is not dict or set(tx) != _TX_FIELDS:
        raise ValueError("osiris-tx-invalid")
    if tx["kind"] not in TRANSACTION_KINDS:
        raise ValueError("osiris-tx-kind-invalid")
    if not _is_int(tx["target_id"]) or tx["target_id"] != ACTIVITY_ID:
        raise ValueError("osiris-tx-target-invalid")
    items = _validate_reward_items(tx["items"], "tx.items")
    if not _uint(tx["timestamp"], positive=True, maximum=UINT32_MAX):
        raise ValueError("osiris-tx-timestamp-invalid")
    req = tx["request"]
    if type(req) is not dict or set(req) != _REQUEST_FIELDS:
        raise ValueError("osiris-tx-request-invalid")
    _validate_body_shape(req["action"], req["body"])
    if req["action"] in (ACTION_BEGIN, ACTION_SETTLE) and items:
        raise ValueError("osiris-tx-unexpected-items")
    if req["action"] == ACTION_POINT_CLAIM and not items:
        raise ValueError("osiris-tx-empty-items")
    _validate_context_dict(req["context"])
    for key in ("before_sha256", "after_sha256", "effect_sha256"):
        if not _is_sha256_hex(req[key]):
            raise ValueError(f"osiris-tx-sha-invalid:{key}")
    _bounded_size(tx, "tx")


validate_transaction = validate_intent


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
    """Construct a signed canonical intent frozen against current context (-70)."""
    if type(projector) is not Projector:
        raise ValueError("osiris-projector-invalid")
    if not _uint(now, positive=True, maximum=UINT32_MAX):
        raise ValueError("osiris-now-invalid")
    if type(own) is not dict:
        raise ValueError("osiris-own-invalid")
    _validate_body_shape(action, body)
    _validate_wallet_maps(values, balances, sources)
    live_ctx = _context(values)
    frozen_ctx = deepcopy(live_ctx)
    before = projector.current(values, balances, sources, now)
    (
        _after,
        effects,
        _next_balances,
        _next_sources,
        _provider_updates,
        _next_provider,
        _next_points_provider,
    ) = _evaluate_transition(
        before,
        action,
        deepcopy(body),
        frozen_ctx,
        now,
        deepcopy(own),
        deepcopy(values),
        deepcopy(balances),
        deepcopy(sources),
    )
    tx = {
        "kind": "osiris_v1",
        "target_id": ACTIVITY_ID,
        "items": deepcopy(effects["items"]),
        "timestamp": now,
        "request": {
            "action": action,
            "body": deepcopy(body),
            "context": frozen_ctx,
            "before_sha256": effects["before_sha256"],
            "after_sha256": effects["after_sha256"],
            "effect_sha256": _canonical_sha256(effects),
        },
    }
    validate_intent(tx)
    return tx


class Projector:
    """Finite detached projector managing Osiris (68171) and profile grant updates."""

    PROVIDER_COMMAND = PROVIDER_COMMAND
    REPLAY_KEY = REPLAY_KEY
    RENDER_LAST = RENDER_LAST

    def __init__(self, values: dict[Any, Any]) -> None:
        if type(values) is not dict:
            raise ValueError("osiris-values-invalid")
        fresh = _read_fresh_flag(values)
        raw_68171 = seed.normalize_stage_provider(values.get(PROVIDER_COMMAND))
        if raw_68171 is not None:
            if type(raw_68171) is not dict:
                raise ValueError("osiris-provider-invalid")
            _bounded_size(raw_68171, "provider")
        raw_60201 = None if seed.SEED_KEY not in values else seed.read_metadata(values)
        if raw_60201 is not None:
            seed.validate_provider(raw_60201)
            _bounded_size(raw_60201, "points-provider")

        self._provider = None if raw_68171 is None else deepcopy(raw_68171)
        self._points_provider = None if raw_60201 is None else deepcopy(raw_60201)
        self._fresh = fresh
        self._state: dict[str, Any] | None = None
        self._provider_updates: dict[int, dict[str, Any]] = {}
        self._effects: dict[str, Any] = {}
        self._changed = False
        self.validate_current()

    def validate_current(self) -> None:
        if set(vars(self)) != _PROJECTOR_FIELDS:
            raise ValueError("osiris-projector-attrs-invalid")
        if type(self._fresh) is not bool or type(self._changed) is not bool:
            raise ValueError("osiris-projector-flags-invalid")
        if self._provider is not None:
            if type(self._provider) is not dict:
                raise ValueError("osiris-provider-invalid")
            _bounded_size(self._provider, "provider")
        if self._points_provider is not None:
            seed.validate_provider(self._points_provider)
            _bounded_size(self._points_provider, "points-provider")
        if type(self._provider_updates) is not dict:
            raise ValueError("osiris-provider-updates-invalid")
        if not set(self._provider_updates).issubset({PROFILE_PROVIDER_COMMAND}):
            raise ValueError("osiris-provider-updates-keys-invalid")
        if PROFILE_PROVIDER_COMMAND in self._provider_updates:
            upd = self._provider_updates[PROFILE_PROVIDER_COMMAND]
            if type(upd) is not dict:
                raise ValueError("osiris-profile-update-invalid")
            _bounded_size(upd, "profile-update", allow_unicode=True)
        if type(self._effects) is not dict:
            raise ValueError("osiris-effects-invalid")

        if self._state is None:
            if self._changed or self._effects or self._provider_updates:
                raise ValueError("osiris-cold-projector-dirty")
            engine.init(
                _DUMMY_SAVE_ID,
                0,
                provider=self._provider,
                point_provider=self._points_provider,
                fresh=self._fresh,
            )
            return

        canonical = engine.validate(self._state)
        _bounded_size(canonical, "state")
        if self._provider != engine.render(canonical):
            raise ValueError("osiris-provider-state-mismatch")
        if self._points_provider != engine.point_payload(canonical):
            raise ValueError("osiris-points-provider-state-mismatch")
        if not self._effects:
            raise ValueError("osiris-missing-effects")
        if self._changed is not True:
            raise ValueError("osiris-changed-must-be-true")
        _validate_effects(self._effects, state=canonical)
        if self._provider_updates and (
            self._effects["action"] != ACTION_POINT_CLAIM
            or not self._changed
            or not any(
                grants.wallet_provider(row["id"]) is None
                for row in self._effects["rewards"]
            )
        ):
            raise ValueError("osiris-unexpected-provider-updates")

    def current(
        self,
        values: dict[Any, Any],
        balances: dict[int, int],
        sources: dict[int, int],
        now: int,
    ) -> dict[str, Any]:
        self.validate_current()
        if not _uint(now, positive=True, maximum=UINT32_MAX):
            raise ValueError("osiris-now-invalid")
        _validate_wallet_maps(values, balances, sources)
        ctx = _context(values)
        if self._state is None:
            state = engine.init(
                ctx["save_id"],
                now,
                provider=self._provider,
                point_provider=self._points_provider,
                fresh=self._fresh,
            )
            return deepcopy(state)
        canonical = engine.validate(self._state)
        if canonical["save_id"] != ctx["save_id"]:
            raise ValueError("osiris-save-mismatch")
        return deepcopy(canonical)

    def _run_transaction(
        self,
        tx: dict[str, Any],
        own: dict[str, Any],
        values: dict[Any, Any],
        balances: dict[int, int],
        sources: dict[int, int],
    ) -> tuple[Projector, dict[int, int], dict[int, int]]:
        self.validate_current()
        validate_intent(tx)
        if type(own) is not dict:
            raise ValueError("osiris-own-invalid")
        if balances is sources:
            raise ValueError("osiris-wallet-shared-dicts")
        _validate_wallet_maps(values, balances, sources)
        live_ctx = _context(values)
        req = tx["request"]
        event_context = req["context"]

        if self._state is not None:
            before = engine.validate(self._state)
            if before["save_id"] != live_ctx["save_id"]:
                raise ValueError("osiris-save-mismatch")
        else:
            before = engine.init(
                live_ctx["save_id"],
                tx["timestamp"],
                provider=self._provider,
                point_provider=self._points_provider,
                fresh=self._fresh,
            )

        if _canonical_sha256(before) != req["before_sha256"]:
            raise ValueError("osiris-before-sha256-mismatch")

        (
            after,
            effects,
            next_balances,
            next_sources,
            provider_updates,
            next_provider,
            next_points_provider,
        ) = _evaluate_transition(
            before,
            req["action"],
            deepcopy(req["body"]),
            deepcopy(event_context),
            tx["timestamp"],
            deepcopy(own),
            deepcopy(values),
            deepcopy(balances),
            deepcopy(sources),
        )
        if effects["after_sha256"] != req["after_sha256"]:
            raise ValueError("osiris-after-sha256-mismatch")
        if _canonical_sha256(effects) != req["effect_sha256"]:
            raise ValueError("osiris-effect-sha256-mismatch")
        if effects["items"] != tx["items"]:
            raise ValueError("osiris-items-mismatch")

        trial = deepcopy(self)
        trial._provider = next_provider
        trial._points_provider = next_points_provider
        trial._state = after
        trial._provider_updates = provider_updates
        trial._effects = effects
        trial._changed = bool(effects["changed"])
        trial.validate_current()
        return trial, next_balances, next_sources

    def preview(
        self,
        tx: dict[str, Any],
        own: dict[str, Any],
        values: dict[Any, Any],
        balances: dict[int, int],
        sources: dict[int, int],
    ) -> tuple[Projector, dict[int, int], dict[int, int]]:
        return self._run_transaction(tx, own, values, balances, sources)

    def apply(
        self,
        tx: dict[str, Any],
        own: dict[str, Any],
        values: dict[Any, Any],
        balances: dict[int, int],
        sources: dict[int, int],
    ) -> list[dict[str, int]]:
        trial, next_balances, next_sources = self._run_transaction(
            tx, own, values, balances, sources
        )
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        self._provider = trial._provider
        self._points_provider = trial._points_provider
        self._fresh = trial._fresh
        self._state = trial._state
        self._provider_updates = trial._provider_updates
        self._effects = trial._effects
        self._changed = trial._changed
        return deepcopy(self._effects["items"])

    def private_state_dto(self) -> dict[str, Any] | None:
        self.validate_current()
        return None if self._state is None else deepcopy(self._state)

    def private_response_dto(self) -> dict[str, Any]:
        self.validate_current()
        dto = {
            "effects": deepcopy(self._effects),
            "changed": self._changed,
            "state": self.private_state_dto(),
        }
        encoded = _canonical_json(dto).encode("utf-8")
        if len(encoded) > MAX_STATE_BYTES:
            raise ValueError(
                f"osiris-state-size-exceeded:private-response-dto:{len(encoded)}"
            )
        return dto

    def last_effects(self) -> dict[str, Any]:
        self.validate_current()
        return deepcopy(self._effects)

    def changed(self) -> bool:
        self.validate_current()
        return bool(self._changed)

    def _merge(self, values: dict[Any, Any]) -> dict[Any, Any]:
        if type(values) is not dict:
            raise ValueError("osiris-values-invalid")
        self.validate_current()
        result = deepcopy(values)
        if self._state is not None:
            rendered = engine.render(self._state)
        else:
            cold_state = engine.init(
                _DUMMY_SAVE_ID,
                0,
                provider=self._provider,
                point_provider=self._points_provider,
                fresh=self._fresh,
            )
            rendered = engine.render(cold_state)
        _bounded_size(rendered, "rendered-provider")
        result[PROVIDER_COMMAND] = rendered
        return result

    def render_into(self, values: dict[Any, Any]) -> dict[Any, Any]:
        return self._merge(values)

    def replay_into(self, values: dict[Any, Any]) -> dict[Any, Any]:
        return self._merge(values)


__all__ = [
    "ACTION_BEGIN",
    "ACTION_POINT_CLAIM",
    "ACTION_SETTLE",
    "ACTIONS",
    "ACTIVITY_ID",
    "DATA_SHA256",
    "DEPENDENCY_PROVIDER_COMMANDS",
    "ENGINE_RULES_SHA256",
    "EXTRA_PROVIDER_COMMANDS",
    "GRANT_RULES_SHA256",
    "INT32_MAX",
    "MAX_STATE_BYTES",
    "NO_TASK_EFFECT",
    "PROFILE_PROVIDER_COMMAND",
    "PROVIDER_COMMAND",
    "Projector",
    "RENDER_LAST",
    "REPLAY_KEY",
    "RPC_SPECS",
    "RULES_DOCUMENT",
    "RULES_SHA256",
    "SEED_RULES_SHA256",
    "TRANSACTION_KINDS",
    "UINT32_MAX",
    "UINT64_MAX",
    "allowed_targets",
    "make_intent",
    "validate_intent",
    "validate_transaction",
]
