"""Closed, detached projector for modern newbie claims (59011 / version 3).

The projector freezes save-owned qualification facts into each role intent,
then replays only the finite claims state and original asset grant paths. It
does not register itself with a runtime or own task, payment, wallet, or SQL
state.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import re
from typing import Any

from v5_server.business import h07_hero_fragment_exchange as hero_fragments
from v5_server.business import h08_hero_choice_rules
from v5_server.business import h08_item_grant_rules
from v5_server.business import h08_item_grants
from v5_server.business import h09_newbie_v3 as engine
from v5_server.business import h09_newbie_v3_completion as completion
from v5_server.business import h09_newbie_v3_data as data
from v5_server.business import h09_newbie_v3_grants as grant_bridge


PROVIDER_COMMAND = 59011
REPLAY_KEY = (PROVIDER_COMMAND, "newbie-v3")
TRANSACTION_KINDS = frozenset({"newbie_v3"})
TARGET_ID = data.NEWBIE_VERSION
RPC_SPECS: dict[int, Any] = {}
NO_TASK_EFFECT = True
RENDER_LAST = True
DEPENDENCY_PROVIDER_COMMANDS = (15009, 17009, 17007, 32009, 46011)
EXTRA_PROVIDER_COMMANDS = (32009, 46011)

UINT32_MAX = 0xFFFFFFFF
UINT64_MAX = 0xFFFFFFFFFFFFFFFF
INT32_MAX = 0x7FFFFFFF
MAX_STATE_BYTES = 64 * 1024
# Asset/provider records keep the existing 1 MiB account-record bound from
# h07_account_snapshot.MAX_RECORD_CODEC_BYTES. Pure state/effect/intent remain
# independently capped at 64 KiB.
MAX_ASSET_BYTES = 1024 * 1024
_FRESH_META_KEY = -72
_CONTEXT_KEY = -73
_DUMMY_SAVE_ID = "00000000-0000-4000-8000-000000000000"
_MAX_TREE_DEPTH = 64
_PAID_FIELD = "newbie_recharge_reward"

ACTION_ACTIVATE = "activate"
ACTION_CLAIM_SIGN = "claim_sign"
ACTION_CLAIM_LEVEL = "claim_level"
ACTION_CLAIM_PROGRESS = "claim_progress"
ACTION_GRADUATE = "graduate"
ACTIONS = (
    ACTION_ACTIVATE,
    ACTION_CLAIM_SIGN,
    ACTION_CLAIM_LEVEL,
    ACTION_CLAIM_PROGRESS,
    ACTION_GRADUATE,
)

_CONTEXT_FIELDS = frozenset(
    {
        "version",
        "save_id",
        "receipt_signs",
        "receipt_levels",
        "receipt_points",
        "main_claimed_ids",
        "curriculum_claimed_ids",
        "offer_claimed_ids",
        "user_level",
        "activation_stage",
    }
)
_TX_FIELDS = frozenset({"kind", "target_id", "items", "timestamp", "request"})
_REQUEST_FIELDS = frozenset(
    {"action", "body", "context", "before_sha256", "after_sha256", "effect_sha256"}
)
_EFFECT_FIELDS = frozenset(
    {
        "action",
        "changed",
        "before_sha256",
        "after_sha256",
        "context_sha256",
        "rewards",
        "items",
        "sign_receipts",
        "level_receipts",
        "point_receipts",
        "response",
        "notifications",
    }
)
_PROJECTOR_FIELDS = frozenset(
    {"_provider", "_fresh", "_state", "_provider_updates", "_effects", "_changed"}
)
_ALLOWED_NOTIFICATIONS = {
    14007: "p14_pb.sc_14007",
    17023: "p17_pb.sc_17023",
}
_UUID4_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
)

DATA_SHA256 = data.DATA_SHA256
ENGINE_RULES_SHA256 = engine.RULES_SHA256
HERO_RULES_SHA256 = hero_fragments.RULES_SHA256
HERO_CHOICE_RULES_SHA256 = h08_hero_choice_rules.RULES_SHA256
GRANT_RULES_SHA256 = h08_item_grant_rules.RULES_SHA256

RULES_DOCUMENT = {
    "version": 1,
    "provider_command": PROVIDER_COMMAND,
    "replay_key": list(REPLAY_KEY),
    "transaction_kinds": sorted(TRANSACTION_KINDS),
    "target_id": TARGET_ID,
    "actions": list(ACTIONS),
    "projector_fields": sorted(_PROJECTOR_FIELDS),
    "context_key": _CONTEXT_KEY,
    "fresh_meta_key": _FRESH_META_KEY,
    "context_fields": sorted(_CONTEXT_FIELDS),
    "request_fields": sorted(_REQUEST_FIELDS),
    "effect_fields": sorted(_EFFECT_FIELDS),
    "dependencies": list(DEPENDENCY_PROVIDER_COMMANDS),
    "extra_provider_commands": list(EXTRA_PROVIDER_COMMANDS),
    "notification_schemas": {
        str(cmd): schema for cmd, schema in sorted(_ALLOWED_NOTIFICATIONS.items())
    },
    "currency_limit": INT32_MAX,
    "material_limit": UINT32_MAX,
    "max_state_bytes": MAX_STATE_BYTES,
    "max_asset_bytes": MAX_ASSET_BYTES,
    "asset_bytes_source": "h07_account_snapshot.MAX_RECORD_CODEC_BYTES",
    "no_task_effect": NO_TASK_EFFECT,
    "render_last": RENDER_LAST,
    "renderer_protocol": "shared_in_place_provider_map_without_asset_regrant",
    "paid_field": _PAID_FIELD,
    "data_sha256": DATA_SHA256,
    "engine_rules_sha256": ENGINE_RULES_SHA256,
    "hero_rules_sha256": HERO_RULES_SHA256,
    "hero_choice_rules_sha256": HERO_CHOICE_RULES_SHA256,
    "grant_rules_sha256": GRANT_RULES_SHA256,
    "completion_rules_sha256": completion.RULES_SHA256,
    "graduate_offer_gate": "all_15_actual_claims_before_offline_309_curriculum_check",
    "intent_context": "frozen_all_qualifications_save_identity_only_live_replay_check",
    "provider_updates": [32009, 46011],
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


def _fail(code: str) -> None:
    raise ValueError("newbie-v3-projector-" + code)


def _uint(value: Any, *, positive: bool = False, maximum: int = UINT32_MAX) -> bool:
    return type(value) is int and (value > 0 if positive else value >= 0) and value <= maximum


def _sha256_hex(value: Any) -> bool:
    return (
        type(value) is str
        and len(value) == 64
        and all(char in "0123456789abcdef" for char in value)
    )


def _uuid4(value: Any) -> bool:
    if type(value) is not str or not _UUID4_RE.fullmatch(value):
        return False
    return value == value.lower()


def _check_tree(value: Any, label: str, *, max_bytes: int = MAX_STATE_BYTES) -> None:
    active: set[int] = set()

    def walk(node: Any, depth: int) -> None:
        if depth > _MAX_TREE_DEPTH:
            _fail(f"{label}-depth-exceeded")
        kind = type(node)
        if kind in (type(None), bool, int, str):
            return
        if kind not in (list, tuple, dict):
            _fail(f"{label}-type-invalid")
        ident = id(node)
        if ident in active:
            _fail(f"{label}-cycle")
        active.add(ident)
        try:
            if kind in (list, tuple):
                for item in node:
                    walk(item, depth + 1)
            else:
                for key, item in node.items():
                    if type(key) is not str:
                        _fail(f"{label}-key-invalid")
                    walk(item, depth + 1)
        finally:
            active.remove(ident)

    walk(value, 0)
    payload = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("ascii")
    if len(payload) > max_bytes:
        _fail(f"{label}-size-exceeded")


def _canonical_json(value: Any) -> str:
    _check_tree(value, "canonical")
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    )


def _sha256(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("ascii")).hexdigest()


def _metadata_fresh(values: dict[Any, Any]) -> bool:
    if _FRESH_META_KEY not in values:
        return False
    metadata = values[_FRESH_META_KEY]
    if (type(metadata) is not dict or set(metadata) != {"version", "fresh"}
            or type(metadata.get("version")) is not int or metadata["version"] != 1
            or type(metadata.get("fresh")) is not bool):
        _fail("fresh-metadata-invalid")
    _check_tree(metadata, "fresh-metadata")
    return metadata["fresh"]


def _strict_id_list(value: Any, allowed: frozenset[int], label: str) -> list[int]:
    if type(value) is not list or len(value) > len(allowed):
        _fail(label + "-invalid")
    result: list[int] = []
    previous = 0
    for ident in value:
        if type(ident) is not int or ident not in allowed or ident <= previous:
            _fail(label + "-invalid")
        result.append(ident)
        previous = ident
    return result


def _validate_context(value: Any) -> dict[str, Any]:
    if type(value) is not dict or set(value) != _CONTEXT_FIELDS:
        _fail("context-invalid")
    if type(value["version"]) is not int or value["version"] != 1:
        _fail("context-version-invalid")
    if not _uuid4(value["save_id"]):
        _fail("context-save-id-invalid")
    if not _uint(value["user_level"], positive=True):
        _fail("context-user-level-invalid")
    if (type(value["activation_stage"]) is not int
            or value["activation_stage"] not in (0, data.UNLOCK_STAGE_ID)):
        _fail("context-activation-stage-invalid")

    receipts_signs = _strict_id_list(
        value["receipt_signs"], frozenset(data.SIGN_SLOT_NUMBERS), "context-receipt-signs",
    )
    receipts_levels = _strict_id_list(
        value["receipt_levels"], data.LEVEL_TIER_SET, "context-receipt-levels",
    )
    receipts_points = _strict_id_list(
        value["receipt_points"], data.PROGRESS_TIER_ID_SET, "context-receipt-points",
    )
    main_ids = _strict_id_list(
        value["main_claimed_ids"], data.MAIN_TASK_ID_SET, "context-main-claimed-ids",
    )
    curriculum_ids = _strict_id_list(
        value["curriculum_claimed_ids"], data.CURRICULUM_TASK_ID_SET,
        "context-curriculum-claimed-ids",
    )
    offer_ids = _strict_id_list(
        value["offer_claimed_ids"], data.OFFER_TASK_ID_SET, "context-offer-claimed-ids",
    )
    curriculum_main = [ident for ident in curriculum_ids if ident in data.MAIN_TASK_ID_SET]
    if main_ids != curriculum_main:
        _fail("context-main-curriculum-mismatch")

    clean = {
        "version": 1,
        "save_id": value["save_id"],
        "receipt_signs": receipts_signs,
        "receipt_levels": receipts_levels,
        "receipt_points": receipts_points,
        "main_claimed_ids": main_ids,
        "curriculum_claimed_ids": curriculum_ids,
        "offer_claimed_ids": offer_ids,
        "user_level": value["user_level"],
        "activation_stage": value["activation_stage"],
    }
    _check_tree(clean, "context")
    return clean


def _live_context(values: Any) -> dict[str, Any]:
    if type(values) is not dict or _CONTEXT_KEY not in values:
        _fail("context-missing")
    return _validate_context(values[_CONTEXT_KEY])


def _owned_provider(full: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in full.items() if key != _PAID_FIELD}


def _validate_full_provider(value: Any) -> dict[str, Any]:
    allowed = set(engine.PROVIDER_KEYS) | {_PAID_FIELD}
    if (type(value) is not dict or set(value) - allowed
            or type(value.get("version_id")) is not int
            or value.get("version_id") != data.NEWBIE_VERSION):
        _fail("provider-invalid")
    if _PAID_FIELD in value and type(value[_PAID_FIELD]) is not dict:
        _fail("provider-paid-field-invalid")
    _check_tree(value, "provider", max_bytes=MAX_ASSET_BYTES)
    owned = _owned_provider(value)
    # The original claims API is the authority for required, optional, and
    # unknown captured owned blocks. Paid recharge data is never passed in.
    engine.init(_DUMMY_SAVE_ID, 0, provider=owned, fresh=False)
    return owned


def _read_provider(values: dict[Any, Any], fresh: bool) -> dict[str, Any] | None:
    raw = values.get(PROVIDER_COMMAND)
    if raw is None:
        return None
    if type(raw) is not dict:
        _fail("provider-invalid")
    version = raw.get("version_id")
    if type(version) is not int:
        _fail("provider-version-invalid")
    if version in (1, 2):
        if fresh:
            _fail("fresh-metadata-old-provider-conflict")
        # Leave old modern providers alone. They remain in the caller's values
        # and are not converted or emitted by this projector.
        return None
    if version != data.NEWBIE_VERSION:
        _fail("provider-version-unsupported")
    _validate_full_provider(raw)
    return deepcopy(raw)


def _full_provider_for_render(base: dict[str, Any] | None,
                              owned_fields: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    if base is not None:
        _validate_full_provider(base)
        if _PAID_FIELD in base:
            result[_PAID_FIELD] = deepcopy(base[_PAID_FIELD])
    result.update(deepcopy(owned_fields))
    _validate_full_provider(result)
    return result


def _provider_source(values: dict[Any, Any], fallback: dict[str, Any] | None,
                     *, state_exists: bool) -> dict[str, Any] | None:
    raw = values.get(PROVIDER_COMMAND)
    if raw is None:
        return fallback
    if type(raw) is not dict:
        _fail("provider-invalid")
    version = raw.get("version_id")
    if type(version) is not int or version != data.NEWBIE_VERSION:
        if state_exists:
            _fail("live-provider-version-mismatch")
        return fallback
    _validate_full_provider(raw)
    return raw


def _validate_reward_rows(value: Any, label: str, *, allow_empty: bool = False) -> list[dict[str, int]]:
    if (type(value) is not list or len(value) > 256
            or (not allow_empty and not value)):
        _fail(label + "-invalid")
    result: list[dict[str, int]] = []
    seen: set[int] = set()
    for row in value:
        if (type(row) is not dict or set(row) != {"id", "num"}
                or not _uint(row.get("id"), positive=True)
                or not _uint(row.get("num"), positive=True)
                or row["id"] in seen):
            _fail(label + "-row-invalid")
        seen.add(row["id"])
        result.append({"id": row["id"], "num": row["num"]})
    return result


def _validate_notifications(value: Any) -> list[tuple[int, str, dict[str, Any]]]:
    if type(value) is not list or len(value) > 256:
        _fail("notifications-invalid")
    notes: list[tuple[int, str, dict[str, Any]]] = []
    for note in value:
        if type(note) not in (tuple, list) or len(note) != 3:
            _fail("notification-entry-invalid")
        command, schema, payload = note
        if (type(command) is not int or command not in _ALLOWED_NOTIFICATIONS
                or type(schema) is not str or schema != _ALLOWED_NOTIFICATIONS[command]
                or type(payload) is not dict):
            _fail("notification-schema-invalid")
        if command == 14007:
            if set(payload) != {"hero"} or type(payload["hero"]) is not dict:
                _fail("notification-hero-invalid")
            hero = payload["hero"]
            base = hero.get("hero_base_info")
            if (type(base) is not dict or type(base.get("id")) is not int
                    or base["id"] not in data.SIGN_HERO_ITEM_IDS
                    or type(hero.get("unlock")) is not int or hero["unlock"] != 1):
                _fail("notification-hero-invalid")
        else:
            if set(payload) == {"normal_items"}:
                items = payload["normal_items"]
                if type(items) is not list or len(items) != 1:
                    _fail("notification-items-invalid")
                item = items[0]
                if (type(item) is not dict or set(item) not in
                        ({"id", "num"}, {"id", "num", "time_valid"})
                        or not _uint(item.get("id"), positive=True)
                        or not _uint(item.get("num"), positive=True)
                        or ("time_valid" in item
                            and (type(item["time_valid"]) is not int or item["time_valid"] != 0))):
                    _fail("notification-items-invalid")
            elif set(payload) == {"weapon_list"}:
                weapons = payload["weapon_list"]
                if type(weapons) is not list or len(weapons) != 1:
                    _fail("notification-weapons-invalid")
                row = weapons[0]
                if (type(row) is not dict or set(row) != {"uid", "item"}
                        or not _uint(row.get("uid"), positive=True, maximum=UINT64_MAX)
                        or type(row.get("item")) is not dict
                        or set(row["item"]) != {"id", "num"}
                        or not _uint(row["item"].get("id"), positive=True)
                        or not _uint(row["item"].get("num"), positive=True)):
                    _fail("notification-weapons-invalid")
            else:
                _fail("notification-payload-invalid")
        _check_tree(payload, "notification")
        notes.append((command, schema, deepcopy(payload)))
    return notes


def _validate_claim_body(action: Any, body: Any, context: dict[str, Any] | None = None) -> None:
    if type(action) is not str or action not in ACTIONS or type(body) is not dict:
        _fail("body-invalid")
    if action == ACTION_ACTIVATE:
        if (set(body) != {"stage_id"} or type(body.get("stage_id")) is not int
                or body["stage_id"] != data.UNLOCK_STAGE_ID):
            _fail("activate-body-invalid")
        if context is not None and context["activation_stage"] != data.UNLOCK_STAGE_ID:
            _fail("activate-fact-missing")
        return
    if action == ACTION_CLAIM_SIGN:
        if body:
            _fail("claim-sign-body-invalid")
        return
    if action == ACTION_CLAIM_LEVEL:
        if (set(body) != {"level", "servant_uids"}
                or type(body.get("level")) is not int
                or body["level"] not in data.LEVEL_TIER_SET
                or type(body.get("servant_uids")) is not list):
            _fail("claim-level-body-invalid")
        expected_count = h08_item_grants.servant_reward_count(
            data.get_level_reward(body["level"]),
        )
        uids = body["servant_uids"]
        if (len(uids) != expected_count
                or any(not _uint(uid, positive=True, maximum=UINT64_MAX) for uid in uids)
                or len(set(uids)) != len(uids)):
            _fail("claim-level-servant-uids-invalid")
        return
    if action == ACTION_CLAIM_PROGRESS:
        if (set(body) != {"id"} or type(body.get("id")) is not int
                or body["id"] not in data.PROGRESS_TIER_ID_SET):
            _fail("claim-progress-body-invalid")
        return
    if body:
        _fail("graduate-body-invalid")
    if context is not None and context["offer_claimed_ids"] != list(data.OFFER_TASK_IDS):
        _fail("graduate-offers-incomplete")


def _validate_items_for_action(action: str, body: dict[str, Any],
                               items: list[dict[str, int]]) -> None:
    if action == ACTION_ACTIVATE or action == ACTION_GRADUATE:
        if items:
            _fail("intent-unexpected-items")
        return
    if not items:
        _fail("intent-empty-items")
    if action == ACTION_CLAIM_LEVEL:
        expected = data.get_level_reward(body["level"])
        if items != expected:
            _fail("intent-level-items-mismatch")
        return
    if action == ACTION_CLAIM_PROGRESS:
        expected = data.get_progress_reward(body["id"])
        if items != expected:
            _fail("intent-progress-items-mismatch")
        return

    # Sign hero ownership is decided by the original grant path. The frozen
    # intent can carry either the configured hero or its exact duplicate output.
    possible = []
    for row in data.SIGN_SLOTS:
        raw = data.get_sign_reward(row["slot"])
        possible.append(raw)
        hero_id = raw[0]["id"]
        if hero_id in data.SIGN_HERO_ITEM_IDS:
            rule = hero_fragments.HERO_FRAGMENT_RULES.get(hero_id)
            if type(rule) is tuple and len(rule) >= 3 and type(rule[2]) is int:
                possible.append([{"id": rule[2], "num": 18}])
    if not any(items == row for row in possible):
        _fail("intent-sign-items-invalid")


def _validate_intent(tx: Any) -> None:
    if type(tx) is not dict or set(tx) != _TX_FIELDS:
        _fail("intent-invalid")
    if (type(tx["kind"]) is not str or tx["kind"] not in TRANSACTION_KINDS
            or type(tx["target_id"]) is not int or tx["target_id"] != TARGET_ID
            or not _uint(tx["timestamp"], positive=True)):
        _fail("intent-envelope-invalid")
    items = _validate_reward_rows(tx["items"], "intent-items", allow_empty=True)
    request = tx["request"]
    if type(request) is not dict or set(request) != _REQUEST_FIELDS:
        _fail("intent-request-invalid")
    context = _validate_context(request["context"])
    _validate_claim_body(request["action"], request["body"], context)
    _validate_items_for_action(request["action"], request["body"], items)
    for key in ("before_sha256", "after_sha256", "effect_sha256"):
        if not _sha256_hex(request[key]):
            _fail("intent-sha-invalid-" + key)
    _check_tree(tx, "intent")


validate_intent = _validate_intent
validate_transaction = validate_intent


def allowed_targets(values: dict[Any, Any] | None = None) -> dict[str, set[int]]:
    if values is not None and type(values) is not dict:
        _fail("values-invalid")
    return {"newbie_v3": {TARGET_ID}}


def _validate_wallet_maps(values: Any, balances: Any, sources: Any) -> None:
    if type(values) is not dict or type(balances) is not dict or type(sources) is not dict:
        _fail("wallet-maps-invalid")
    for item_id, amount in balances.items():
        if not _uint(item_id, positive=True) or not _uint(amount):
            _fail("wallet-balance-invalid")
        expected = h08_item_grants.wallet_provider(item_id)
        if expected is not None and item_id in sources and sources[item_id] != expected:
            _fail("wallet-source-conflict")
    for item_id, source in sources.items():
        if not _uint(item_id, positive=True) or not _uint(source, positive=True):
            _fail("wallet-source-invalid")
        expected = h08_item_grants.wallet_provider(item_id)
        if expected is not None and source != expected:
            _fail("wallet-source-conflict")


def _project_grant_values(values: dict[Any, Any], balances: dict[int, int],
                          sources: dict[int, int]) -> dict[Any, Any]:
    """Shallow-project only original currency/material providers for grant validation."""
    projected = dict(values)
    for command, field in ((15009, "currency_list"), (17009, "material_list")):
        provider = values.get(command)
        if type(provider) is not dict or type(provider.get(field)) is not list:
            continue
        rows = provider[field]
        wallet_ids = {
            item_id for item_id in balances if sources.get(item_id) == command
        }
        if not wallet_ids:
            continue
        relevant = {row.get("id") for row in rows if type(row) is dict}
        additions = {
            item_id for item_id in wallet_ids if item_id not in relevant
        }
        if not additions and not relevant.intersection(wallet_ids):
            continue
        _check_tree(provider, f"wallet-provider-{command}", max_bytes=MAX_ASSET_BYTES)
        provider_copy = deepcopy(provider)
        for row in provider_copy[field]:
            if type(row) is dict and row.get("id") in wallet_ids:
                row["num"] = balances[row["id"]]
        for item_id in sorted(additions):
            provider_copy[field].append({"id": item_id, "num": balances[item_id]})
        projected[command] = provider_copy
    return projected


def _provider_wallet_balance(values: dict[Any, Any], command: int, item_id: int) -> int:
    field = "currency_list" if command == 15009 else "material_list"
    provider = values.get(command)
    if type(provider) is not dict or type(provider.get(field)) is not list:
        _fail(f"wallet-provider-{command}-unavailable")
    found: int | None = None
    for row in provider[field]:
        if type(row) is not dict:
            _fail("wallet-row-invalid")
        if row.get("id") == item_id:
            if (set(row) not in ({"id", "num"}, {"id", "num", "time_valid"})
                    or not _uint(row.get("id"), positive=True)
                    or not _uint(row.get("num"))
                    or ("time_valid" in row
                        and (type(row["time_valid"]) is not int or row["time_valid"] != 0))
                    or found is not None):
                _fail("wallet-row-invalid")
            found = row["num"]
    return 0 if found is None else found


def _apply_wallet_deltas(wallet_rewards: Any, values: dict[Any, Any],
                         balances: dict[int, int], sources: dict[int, int],
                         next_balances: dict[int, int],
                         next_sources: dict[int, int]) -> None:
    if type(wallet_rewards) is not dict:
        _fail("grant-wallet-invalid")
    for item_id, delta in wallet_rewards.items():
        if not _uint(item_id, positive=True) or not _uint(delta, positive=True):
            _fail("grant-wallet-row-invalid")
        source = h08_item_grants.wallet_provider(item_id)
        if source not in (15009, 17009):
            _fail("grant-wallet-source-unsupported")
        if item_id in balances and item_id not in sources:
            _fail("wallet-source-missing")
        if item_id in sources and sources[item_id] != source:
            _fail("wallet-source-conflict")
        base = _provider_wallet_balance(values, source, item_id)
        limit = INT32_MAX if source == 15009 else UINT32_MAX
        if base > limit - delta:
            _fail("wallet-balance-overflow")
        next_balances[item_id] = base + delta
        next_sources[item_id] = source


def _validate_grant_result(value: Any, action: str,
                           rewards: list[dict[str, int]]) -> dict[str, Any]:
    required = {"own", "provider_updates", "wallet_rewards", "notifications", "reward_list"}
    if type(value) is not dict or set(value) != required or type(value["own"]) is not dict:
        _fail("grant-result-invalid")
    _check_tree(value["own"], "grant-own", max_bytes=MAX_ASSET_BYTES)
    items = _validate_reward_rows(value["reward_list"], "grant-reward-list")
    if not items:
        _fail("grant-item-count-invalid")
    updates = value["provider_updates"]
    if type(updates) is not dict or not set(updates).issubset(set(EXTRA_PROVIDER_COMMANDS)):
        _fail("grant-provider-updates-invalid")
    for command, provider in updates.items():
        if type(command) is not int or type(provider) is not dict:
            _fail("grant-provider-update-invalid")
        _check_tree(provider, "grant-provider-update", max_bytes=MAX_ASSET_BYTES)
    notes = _validate_notifications(value["notifications"])
    if type(value["wallet_rewards"]) is not dict:
        _fail("grant-wallet-invalid")
    if action == ACTION_CLAIM_LEVEL and rewards == data.get_level_reward(60):
        if 46011 not in updates:
            _fail("grant-servant-update-missing")
    return {
        "own": value["own"],
        "provider_updates": deepcopy(updates),
        "wallet_rewards": deepcopy(value["wallet_rewards"]),
        "notifications": notes,
        "reward_list": items,
    }


def _no_change_effect(action: str) -> dict[str, Any]:
    return {
        "action": action,
        "changed": False,
        "rewards": [],
        "sign_receipts": [],
        "level_receipts": [],
        "point_receipts": [],
        "response": None,
    }


def _evaluate_transition(
    before: dict[str, Any],
    action: str,
    body: dict[str, Any],
    context: dict[str, Any],
    timestamp: int,
    own: dict[str, Any],
    values: dict[Any, Any],
    balances: dict[int, int],
    sources: dict[int, int],
    provider_base: dict[str, Any] | None,
) -> tuple[
    dict[str, Any],
    dict[str, Any],
    dict[int, int],
    dict[int, int],
    dict[int, dict[str, Any]],
    dict[str, Any],
    dict[str, Any],
]:
    clean_before = engine.validate(before)
    clean_context = _validate_context(context)
    if clean_context["save_id"] != clean_before["save_id"]:
        _fail("context-save-mismatch")
    _validate_claim_body(action, body, clean_context)
    next_balances = deepcopy(balances)
    next_sources = deepcopy(sources)
    candidate_own = deepcopy(own)
    provider_updates: dict[int, dict[str, Any]] = {}

    if action == ACTION_ACTIVATE:
        after, pure_effect = engine.activate(
            clean_before, body["stage_id"], timestamp,
        )
    elif action == ACTION_CLAIM_SIGN:
        after, pure_effect = engine.claim_sign(
            clean_before, timestamp,
            receipt_signs=clean_context["receipt_signs"],
        )
    elif action == ACTION_CLAIM_LEVEL:
        after, pure_effect = engine.claim_level(
            clean_before,
            body["level"],
            clean_context["user_level"],
            timestamp,
            receipt_levels=clean_context["receipt_levels"],
        )
    elif action == ACTION_CLAIM_PROGRESS:
        after, pure_effect = engine.claim_progress(
            clean_before,
            body["id"],
            clean_context["main_claimed_ids"],
            timestamp,
            receipt_points=clean_context["receipt_points"],
        )
    elif clean_context["offer_claimed_ids"] != list(data.OFFER_TASK_IDS):
        # The separate offer chain remains required by the local completion
        # policy. This no-op cannot be persisted.
        after, pure_effect = deepcopy(clean_before), _no_change_effect(action)
    else:
        after, pure_effect = completion.graduate(
            clean_before, clean_context["curriculum_claimed_ids"], timestamp,
        )

    after = engine.validate(after)
    _check_tree(after, "state")
    if type(pure_effect) is not dict or set(pure_effect) != engine.EFFECT_KEYS:
        _fail("pure-effect-invalid")
    if type(pure_effect["changed"]) is not bool or pure_effect["action"] != action:
        _fail("pure-effect-action-invalid")
    rewards = _validate_reward_rows(pure_effect["rewards"], "pure-rewards", allow_empty=True)
    actual_items: list[dict[str, int]] = []
    notifications: list[tuple[int, str, dict[str, Any]]] = []
    response = deepcopy(pure_effect["response"])

    if rewards:
        projected_values = _project_grant_values(values, next_balances, next_sources)
        own_before = deepcopy(candidate_own)
        routed = grant_bridge.grant_claim(
            candidate_own,
            projected_values,
            rewards,
            timestamp,
            servant_uids=(body["servant_uids"]
                          if action == ACTION_CLAIM_LEVEL else ()),
        )
        if candidate_own != own_before:
            _fail("grant-mutated-own")
        grant = _validate_grant_result(routed, action, rewards)
        candidate_own = grant["own"]
        actual_items = grant["reward_list"]
        provider_updates = grant["provider_updates"]
        notifications = grant["notifications"]
        _apply_wallet_deltas(
            grant["wallet_rewards"], projected_values, balances, sources,
            next_balances, next_sources,
        )
        if type(response) is not dict or set(response) != {"result", "reward_list"}:
            _fail("claim-response-invalid")
        response["reward_list"] = deepcopy(actual_items)
    else:
        if action in (ACTION_CLAIM_SIGN, ACTION_CLAIM_LEVEL, ACTION_CLAIM_PROGRESS):
            _fail("claim-rewards-empty")
        if response is not None:
            _fail("nonclaim-response-invalid")

    effects = {
        "action": action,
        "changed": pure_effect["changed"],
        "before_sha256": _sha256(clean_before),
        "after_sha256": _sha256(after),
        "context_sha256": _sha256(clean_context),
        "rewards": deepcopy(rewards),
        "items": deepcopy(actual_items),
        "sign_receipts": deepcopy(pure_effect["sign_receipts"]),
        "level_receipts": deepcopy(pure_effect["level_receipts"]),
        "point_receipts": deepcopy(pure_effect["point_receipts"]),
        "response": deepcopy(response),
        "notifications": deepcopy(notifications),
    }
    _validate_effects(effects, state=after)
    owned_render = engine.render(after, after["last_time"])
    if after["origin"] == "missing_legacy" or owned_render is None:
        _fail("post-transition-state-unrenderable")
    next_provider = _full_provider_for_render(provider_base, owned_render)
    _check_tree(next_provider, "provider", max_bytes=MAX_ASSET_BYTES)
    return (
        after,
        effects,
        next_balances,
        next_sources,
        provider_updates,
        next_provider,
        candidate_own,
    )


def _validate_effects(effects: Any, *, state: dict[str, Any] | None = None) -> None:
    if type(effects) is not dict or set(effects) != _EFFECT_FIELDS:
        _fail("effects-invalid")
    action = effects["action"]
    if type(action) is not str or action not in ACTIONS:
        _fail("effects-action-invalid")
    if type(effects["changed"]) is not bool:
        _fail("effects-changed-invalid")
    for key in ("before_sha256", "after_sha256", "context_sha256"):
        if not _sha256_hex(effects[key]):
            _fail("effects-sha-invalid")
    rewards = _validate_reward_rows(effects["rewards"], "effects-rewards", allow_empty=True)
    items = _validate_reward_rows(effects["items"], "effects-items", allow_empty=True)

    receipts = {}
    allowed = {
        "sign_receipts": frozenset(data.SIGN_SLOT_NUMBERS),
        "level_receipts": data.LEVEL_TIER_SET,
        "point_receipts": data.PROGRESS_TIER_ID_SET,
    }
    for name, domain in allowed.items():
        raw = effects[name]
        if type(raw) is not list or len(raw) > len(domain):
            _fail("effects-receipts-invalid")
        previous = 0
        cleaned = []
        for ident in raw:
            if type(ident) is not int or ident not in domain or ident <= previous:
                _fail("effects-receipts-invalid")
            cleaned.append(ident)
            previous = ident
        receipts[name] = cleaned

    notes = _validate_notifications(effects["notifications"])
    response = effects["response"]
    if response is not None:
        if type(response) is not dict or set(response) != {"result", "reward_list"}:
            _fail("effects-response-invalid")
        if type(response["result"]) is not int or response["result"] != 0:
            _fail("effects-response-invalid")
        response_items = _validate_reward_rows(response["reward_list"], "effects-response-items")
        if response_items != items:
            _fail("effects-response-items-mismatch")

    if action == ACTION_ACTIVATE or action == ACTION_GRADUATE:
        if (rewards or items or any(receipts.values()) or response is not None or notes):
            _fail("effects-nonclaim-fields-invalid")
        if effects["changed"] is not True:
            _fail("effects-noop-invalid")
    elif action == ACTION_CLAIM_SIGN:
        signs = receipts["sign_receipts"]
        if (len(signs) != 1 or receipts["level_receipts"] or receipts["point_receipts"]
                or not rewards or not items or response is None):
            _fail("effects-sign-ordinal-invalid")
        sign = signs[0]
        expected = data.get_sign_reward(sign)
        if rewards != expected:
            _fail("effects-sign-reward-invalid")
        hero_id = expected[0]["id"]
        permitted_items = [expected]
        if hero_id in data.SIGN_HERO_ITEM_IDS:
            fragment = hero_fragments.HERO_FRAGMENT_RULES.get(hero_id)
            if type(fragment) is not tuple or len(fragment) < 3 or type(fragment[2]) is not int:
                _fail("effects-sign-fragment-rule-invalid")
            permitted_items.append([{"id": fragment[2], "num": 18}])
        if not any(items == permitted for permitted in permitted_items):
            _fail("effects-sign-items-invalid")
        hero_notes = [note for note in notes if note[0] == 14007]
        if items == expected and hero_id in data.SIGN_HERO_ITEM_IDS:
            if len(hero_notes) != 1:
                _fail("effects-sign-hero-notification-missing")
        elif hero_notes:
            _fail("effects-sign-hero-notification-invalid")
    elif action == ACTION_CLAIM_LEVEL:
        levels = receipts["level_receipts"]
        if (len(levels) != 1 or receipts["sign_receipts"] or receipts["point_receipts"]
                or not items or response is None):
            _fail("effects-level-ordinal-invalid")
        expected = data.get_level_reward(levels[0])
        if rewards != expected or items != expected:
            _fail("effects-level-reward-invalid")
    else:
        points = receipts["point_receipts"]
        if (len(points) != 1 or receipts["sign_receipts"] or receipts["level_receipts"]
                or not items or response is None):
            _fail("effects-point-ordinal-invalid")
        expected = data.get_progress_reward(points[0])
        if rewards != expected or items != expected:
            _fail("effects-point-reward-invalid")

    if effects["changed"] is not True:
        _fail("effects-changed-invalid")
    if state is not None:
        clean = engine.validate(state)
        if effects["after_sha256"] != _sha256(clean):
            _fail("effects-after-state-mismatch")
        if action == ACTION_ACTIVATE:
            if (clean["origin"] != "fresh" or clean["trigger_time"] <= 0
                    or clean["completed_time"] != data.NOOB_END_TS):
                _fail("effects-activation-state-invalid")
        elif action == ACTION_CLAIM_SIGN:
            if clean["sign_times"] != receipts["sign_receipts"][0]:
                _fail("effects-sign-state-invalid")
        elif action == ACTION_CLAIM_LEVEL:
            if (clean["claimed_levels"] is None
                    or receipts["level_receipts"][0] not in clean["claimed_levels"]):
                _fail("effects-level-state-invalid")
        elif action == ACTION_CLAIM_PROGRESS:
            if receipts["point_receipts"][0] not in clean["claimed_points"]:
                _fail("effects-point-state-invalid")
        else:
            if (clean["trigger_time"] <= 0 or clean["completed_time"] + 1 != clean["last_time"]
                    or clean["sign_times"] != data.SIGN_COUNT
                    or clean["claimed_levels"] is None
                    or len(clean["claimed_levels"]) != len(data.LEVEL_TIERS)
                    or clean["claimed_points"] is None
                    or len(clean["claimed_points"]) != len(data.PROGRESS_TIER_IDS)):
                _fail("effects-graduate-state-invalid")

    _check_tree(effects, "effects")


def _validate_provider_updates(updates: Any, effects: dict[str, Any], timestamp: int) -> None:
    if type(updates) is not dict or not set(updates).issubset(set(EXTRA_PROVIDER_COMMANDS)):
        _fail("provider-updates-invalid")
    if not updates:
        if effects["action"] == ACTION_CLAIM_LEVEL and effects["rewards"] == data.get_level_reward(60):
            _fail("servant-provider-update-missing")
        return
    for command, provider in updates.items():
        if type(command) is not int or type(provider) is not dict:
            _fail("provider-update-invalid")
        _check_tree(provider, "provider-update", max_bytes=MAX_ASSET_BYTES)
        if command == 32009:
            if (effects["action"] != ACTION_CLAIM_SIGN
                    or effects["items"] != effects["rewards"]
                    or effects["rewards"][0]["id"] not in data.SIGN_HERO_ITEM_IDS):
                _fail("profile-update-action-invalid")
            icon_id = h08_hero_choice_rules.DEFAULT_PORTRAITS[effects["rewards"][0]["id"]]
            icons = provider.get("icon_list")
            if type(icons) is not list or not any(
                type(row) is dict and row.get("id") == icon_id
                and type(row.get("lasted_time")) is int and row["lasted_time"] == 0
                and type(row.get("obtain_time")) is int
                and row["obtain_time"] == timestamp for row in icons
            ):
                _fail("profile-update-portrait-invalid")
        elif command == 46011:
            if (effects["action"] != ACTION_CLAIM_LEVEL
                    or effects["rewards"] != data.get_level_reward(60)
                    or effects["items"] != data.get_level_reward(60)):
                _fail("servant-update-action-invalid")
            rows = provider.get("servant_list")
            if type(rows) is not list:
                _fail("servant-update-list-invalid")
            uid_rows: dict[int, dict[str, Any]] = {}
            for row in rows:
                if (type(row) is not dict or not _uint(row.get("uid"), positive=True, maximum=UINT64_MAX)
                        or ("id" in row and not _uint(row["id"], positive=True))
                        or row["uid"] in uid_rows):
                    _fail("servant-update-row-invalid")
                uid_rows[row["uid"]] = row
            weapon_notes = [note for note in effects["notifications"]
                            if note[0] == 17023 and "weapon_list" in note[2]]
            if len(weapon_notes) != 1:
                _fail("servant-update-notification-missing")
            weapon = weapon_notes[0][2]["weapon_list"][0]
            instance = uid_rows.get(weapon["uid"])
            if (instance is None or set(instance) != {"uid", "id", "stage", "is_locked"}
                    or instance.get("id") != data.LEVEL_SERVANT_ITEM_IDS[0]
                    or type(instance.get("stage")) is not int or instance["stage"] != 1
                    or type(instance.get("is_locked")) is not int
                    or instance["is_locked"] != 0):
                _fail("servant-update-instance-mismatch")

    for note in effects["notifications"]:
        if note[0] == 14007 and 32009 in updates:
            break
    else:
        if 32009 in updates:
            _fail("profile-update-without-hero-notification")


def _current_provider_for_state(projector: Projector, values: dict[Any, Any]) -> dict[str, Any] | None:
    return _provider_source(values, projector._provider, state_exists=projector._state is not None)


class Projector:
    """Finite detached claims projector for one modern newbie provider."""

    PROVIDER_COMMAND = PROVIDER_COMMAND
    REPLAY_KEY = REPLAY_KEY
    RENDER_LAST = RENDER_LAST

    def __init__(self, values: dict[Any, Any]) -> None:
        if type(values) is not dict:
            _fail("values-invalid")
        fresh = _metadata_fresh(values)
        provider = _read_provider(values, fresh)
        self._provider = provider
        self._fresh = fresh
        self._state: dict[str, Any] | None = None
        self._provider_updates: dict[int, dict[str, Any]] = {}
        self._effects: dict[str, Any] = {}
        self._changed = False
        self.validate_current()

    def validate_current(self) -> None:
        if set(vars(self)) != _PROJECTOR_FIELDS:
            _fail("projector-attrs-invalid")
        if type(self._fresh) is not bool or type(self._changed) is not bool:
            _fail("projector-flags-invalid")
        if self._provider is not None:
            self._validate_provider_snapshot(self._provider)
        if type(self._provider_updates) is not dict:
            _fail("projector-provider-updates-invalid")
        if type(self._effects) is not dict:
            _fail("projector-effects-invalid")

        if self._state is None:
            if self._changed or self._effects or self._provider_updates:
                _fail("cold-projector-dirty")
            if self._provider is not None:
                engine.init(
                    _DUMMY_SAVE_ID, 0,
                    provider=_owned_provider(self._provider), fresh=self._fresh,
                )
            else:
                engine.init(_DUMMY_SAVE_ID, 0, provider=None, fresh=self._fresh)
            return

        clean = engine.validate(self._state)
        _check_tree(clean, "state")
        if self._provider is None:
            _fail("state-provider-missing")
        owned = _owned_provider(self._provider)
        canonical_provider = engine.render(clean, clean["last_time"])
        if canonical_provider is None or _canonical_json(owned) != _canonical_json(canonical_provider):
            _fail("provider-state-mismatch")
        if self._changed is not True:
            _fail("state-changed-invalid")
        _validate_effects(self._effects, state=clean)
        _validate_provider_updates(self._provider_updates, self._effects, clean["last_time"])

    @staticmethod
    def _validate_provider_snapshot(provider: Any) -> None:
        _validate_full_provider(provider)
        _check_tree(provider, "provider", max_bytes=MAX_ASSET_BYTES)

    def current(
        self,
        values: dict[Any, Any],
        balances: dict[int, int],
        sources: dict[int, int],
        now: int,
    ) -> dict[str, Any]:
        self.validate_current()
        if not _uint(now):
            _fail("now-invalid")
        _validate_wallet_maps(values, balances, sources)
        context = _live_context(values)
        if self._state is None:
            initial = engine.init(
                context["save_id"], now,
                provider=None if self._provider is None else _owned_provider(self._provider),
                fresh=self._fresh,
            )
            return deepcopy(initial)
        clean = engine.validate(self._state)
        if clean["save_id"] != context["save_id"]:
            _fail("save-mismatch")
        return deepcopy(clean)

    def _before_state(self, tx: dict[str, Any], live_context: dict[str, Any]) -> dict[str, Any]:
        if self._state is not None:
            before = engine.validate(self._state)
            if before["save_id"] != live_context["save_id"]:
                _fail("save-mismatch")
            return before
        return engine.init(
            live_context["save_id"], tx["timestamp"],
            provider=None if self._provider is None else _owned_provider(self._provider),
            fresh=self._fresh,
        )

    def _run_transaction(
        self,
        tx: dict[str, Any],
        own: dict[str, Any],
        values: dict[Any, Any],
        balances: dict[int, int],
        sources: dict[int, int],
    ) -> tuple[Projector, dict[int, int], dict[int, int], dict[str, Any]]:
        self.validate_current()
        validate_intent(tx)
        if type(own) is not dict:
            _fail("own-invalid")
        _check_tree(own, "own", max_bytes=MAX_ASSET_BYTES)
        if (balances is sources or own is values or own is balances or own is sources
                or values is balances or values is sources):
            _fail("aliased-input-maps")
        _validate_wallet_maps(values, balances, sources)
        live_context = _live_context(values)
        request = tx["request"]
        frozen_context = request["context"]
        before = self._before_state(tx, live_context)
        if _sha256(before) != request["before_sha256"]:
            _fail("before-sha256-mismatch")

        provider_base = _current_provider_for_state(self, values)
        (
            after,
            effects,
            next_balances,
            next_sources,
            provider_updates,
            next_provider,
            candidate_own,
        ) = _evaluate_transition(
            before,
            request["action"],
            deepcopy(request["body"]),
            deepcopy(frozen_context),
            tx["timestamp"],
            own,
            values,
            balances,
            sources,
            provider_base,
        )
        if effects["changed"] is not True:
            _fail("intent-noop")
        if effects["after_sha256"] != request["after_sha256"]:
            _fail("after-sha256-mismatch")
        if _sha256(effects) != request["effect_sha256"]:
            _fail("effect-sha256-mismatch")
        if effects["items"] != tx["items"]:
            _fail("items-mismatch")

        trial = deepcopy(self)
        trial._provider = next_provider
        trial._state = after
        trial._provider_updates = provider_updates
        trial._effects = effects
        trial._changed = True
        trial.validate_current()
        return trial, next_balances, next_sources, candidate_own

    def preview(
        self,
        tx: dict[str, Any],
        own: dict[str, Any],
        values: dict[Any, Any],
        balances: dict[int, int],
        sources: dict[int, int],
    ) -> tuple[Projector, dict[int, int], dict[int, int]]:
        trial, next_balances, next_sources, _candidate_own = self._run_transaction(
            tx, own, values, balances, sources,
        )
        return trial, next_balances, next_sources

    def apply(
        self,
        tx: dict[str, Any],
        own: dict[str, Any],
        values: dict[Any, Any],
        balances: dict[int, int],
        sources: dict[int, int],
    ) -> list[dict[str, int]]:
        trial, next_balances, next_sources, candidate_own = self._run_transaction(
            tx, own, values, balances, sources,
        )
        own.clear()
        own.update(candidate_own)
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        self._provider = trial._provider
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
        _check_tree(dto, "private-response-dto")
        return dto

    def _merge(self, values: dict[Any, Any]) -> dict[Any, Any]:
        if type(values) is not dict:
            _fail("values-invalid")
        self.validate_current()
        # The shared replay renderer deliberately consumes the in-place map;
        # returning a detached replacement would leave its provider dormant.
        result = values
        if self._state is None:
            return result
        owned = engine.render(self._state, self._state["last_time"])
        if owned is None:
            return result
        base = _provider_source(values, self._provider, state_exists=True)
        result[PROVIDER_COMMAND] = _full_provider_for_render(base, owned)
        return result

    def render_into(self, values: dict[Any, Any]) -> dict[Any, Any]:
        return self._merge(values)

    def replay_into(self, values: dict[Any, Any]) -> dict[Any, Any]:
        return self._merge(values)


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
    if type(projector) is not Projector:
        _fail("projector-invalid")
    if not _uint(now, positive=True):
        _fail("now-invalid")
    if type(own) is not dict:
        _fail("own-invalid")
    _check_tree(own, "own", max_bytes=MAX_ASSET_BYTES)
    if (own is values or own is balances or own is sources or values is balances
            or values is sources or balances is sources):
        _fail("aliased-input-maps")
    _validate_wallet_maps(values, balances, sources)
    live_context = _live_context(values)
    _validate_claim_body(action, body, live_context)
    frozen_context = deepcopy(live_context)
    before = projector.current(values, balances, sources, now)
    provider_base = _current_provider_for_state(projector, values)
    (
        _after,
        effects,
        _next_balances,
        _next_sources,
        _provider_updates,
        _next_provider,
        _candidate_own,
    ) = _evaluate_transition(
        before,
        action,
        deepcopy(body),
        frozen_context,
        now,
        own,
        values,
        balances,
        sources,
        provider_base,
    )
    if effects["changed"] is not True:
        _fail("make-intent-noop")
    tx = {
        "kind": "newbie_v3",
        "target_id": TARGET_ID,
        "items": deepcopy(effects["items"]),
        "timestamp": now,
        "request": {
            "action": action,
            "body": deepcopy(body),
            "context": frozen_context,
            "before_sha256": effects["before_sha256"],
            "after_sha256": effects["after_sha256"],
            "effect_sha256": _sha256(effects),
        },
    }
    validate_intent(tx)
    return tx


__all__ = [
    "ACTIONS",
    "DATA_SHA256",
    "DEPENDENCY_PROVIDER_COMMANDS",
    "ENGINE_RULES_SHA256",
    "EXTRA_PROVIDER_COMMANDS",
    "GRANT_RULES_SHA256",
    "HERO_RULES_SHA256",
    "HERO_CHOICE_RULES_SHA256",
    "MAX_STATE_BYTES",
    "NO_TASK_EFFECT",
    "PROVIDER_COMMAND",
    "Projector",
    "RENDER_LAST",
    "REPLAY_KEY",
    "RPC_SPECS",
    "RULES_DOCUMENT",
    "RULES_SHA256",
    "TARGET_ID",
    "TRANSACTION_KINDS",
    "allowed_targets",
    "make_intent",
    "validate_intent",
    "validate_transaction",
]
