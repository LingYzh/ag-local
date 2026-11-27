"""Finite original-writer projector for the native Tower provider."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import uuid
from typing import Any

from v5_server.business import h07_gear_rpc
from v5_server.business import h08_item_grant_rules
from v5_server.business import h08_item_grants
from v5_server.business import h09_tower as engine
from v5_server.business import h09_tower_data as data
from v5_server.business import h09_tower_grants as grant_bridge


PROVIDER_COMMAND = 41001
PROVIDER_COMMAND41001 = PROVIDER_COMMAND
TARGET_ID = 401
REPLAY_KEY = (PROVIDER_COMMAND, "tower-v1")
TRANSACTION_KINDS = frozenset({"tower_v1"})
RPC_SPECS: dict[int, Any] = {}
NO_TASK_EFFECT = True
RENDER_LAST = True
TRANSIENT_PROVIDER_UPDATES = True
DEPENDENCY_PROVIDER_COMMANDS = (12009, 13009, 32009, 46011)
EXTRA_PROVIDER_COMMANDS = (13009, 32009, 46011)

UINT32_MAX = 0xFFFFFFFF
UINT64_MAX = 0xFFFFFFFFFFFFFFFF
INT32_MAX = 0x7FFFFFFF
MAX_STATE_BYTES = 128 * 1024
MAX_ASSET_BYTES = 1024 * 1024

_CONTEXT_KEY = -76
_FRESH_KEY = 0
_FRESH_POLICY_VERSION = 10
_DUMMY_SAVE_ID = "00000000-0000-4000-8000-000000000000"
_MAX_TREE_DEPTH = 64

_CONTEXT_FIELDS = frozenset({"version", "save_id", "initial_time", "origin", "user_level"})
_TX_FIELDS = frozenset({"kind", "target_id", "items", "timestamp", "request"})
_REQUEST_FIELDS = frozenset({
    "action", "body", "context", "allocation", "before_sha256", "after_sha256", "effect_sha256",
})
_ALLOCATION_FIELDS = frozenset({"equipment_uids", "servant_uids"})
_EFFECT_FIELDS = frozenset({
    "action", "changed", "before_sha256", "after_sha256", "context_sha256", "context",
    "engine_effect", "configured_rewards", "items", "allocation", "notifications",
    "provider_updates_sha256",
})
_PROJECTOR_FIELDS = frozenset({"_provider", "_fresh", "_state", "_effects", "_changed"})
_TRANSIENT_FIELDS = frozenset({"_provider_updates"})
_ACTIONS = frozenset({"begin", "settle"})
_PROVIDER_UPDATE_IDS = frozenset(EXTRA_PROVIDER_COMMANDS)
_REWARD_1139 = 1139
_DUPLICATE_FRAGMENT = 11139
_DUPLICATE_FRAGMENT_NUM = 30
_HERO_STAGE = 4010060
_TOWER_EQUIPMENT_PREFABS = frozenset(
    reward["id"]
    for stage_id in engine.STAGE_IDS
    for reward in data.get_stage(stage_id)["rewards"]
    if h08_item_grant_rules.ITEM_RULES.get(reward["id"], {}).get("type") == 7
)
_ALLOWED_NOTIFICATIONS = {
    14007: "p14_pb.sc_14007",
    17023: "p17_pb.sc_17023",
}
_WALLET_PROVIDERS = frozenset({15009, 17009})
_SOURCE_PROVIDERS = frozenset({15009, 17009, 58001})

RULES_DOCUMENT = {
    "version": 1,
    "provider_command": PROVIDER_COMMAND,
    "target_id": TARGET_ID,
    "replay_key": list(REPLAY_KEY),
    "transaction_kinds": sorted(TRANSACTION_KINDS),
    "context_key": _CONTEXT_KEY,
    "fresh_key": _FRESH_KEY,
    "fresh_policy_version": _FRESH_POLICY_VERSION,
    "context_fields": sorted(_CONTEXT_FIELDS),
    "request_fields": sorted(_REQUEST_FIELDS),
    "effect_fields": sorted(_EFFECT_FIELDS),
    "persistent_fields": sorted(_PROJECTOR_FIELDS),
    "transient_fields": sorted(_TRANSIENT_FIELDS),
    "dependency_provider_commands": list(DEPENDENCY_PROVIDER_COMMANDS),
    "extra_provider_commands": list(EXTRA_PROVIDER_COMMANDS),
    "notification_schemas": {str(key): value for key, value in sorted(_ALLOWED_NOTIFICATIONS.items())},
    "max_state_bytes": MAX_STATE_BYTES,
    "max_asset_bytes": MAX_ASSET_BYTES,
    "no_task_effect": NO_TASK_EFFECT,
    "render_last": RENDER_LAST,
    "transient_provider_updates": TRANSIENT_PROVIDER_UPDATES,
    "tower_data_sha256": data.DATA_SHA256,
    "grant_rules_sha256": grant_bridge.RULES_SHA256,
    "item_grant_rules_sha256": h08_item_grant_rules.RULES_SHA256,
    "engine_state_version": engine.STATE_VERSION,
    "engine_rules_sha256": engine.RULES_SHA256,
    "hero_stage": _HERO_STAGE,
    "duplicate_conversion": {"id": _DUPLICATE_FRAGMENT, "num": _DUPLICATE_FRAGMENT_NUM},
    "wallet_sources": sorted(_WALLET_PROVIDERS),
    "no_task_claim_or_effect": True,
}
RULES_SHA256 = hashlib.sha256(
    json.dumps(RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    .encode("ascii")
).hexdigest()


def _fail(code: str, detail: str = "") -> None:
    suffix = f":{detail}" if detail else ""
    raise ValueError("tower-projector-" + code + suffix)


def _uint(value: Any, *, positive: bool = False, maximum: int = UINT32_MAX) -> bool:
    minimum = 1 if positive else 0
    return type(value) is int and minimum <= value <= maximum


def _uuid4(value: Any) -> bool:
    if type(value) is not str:
        return False
    try:
        parsed = uuid.UUID(value)
    except (ValueError, AttributeError):
        return False
    return parsed.version == 4 and str(parsed) == value


def _sha256_hex(value: Any) -> bool:
    return type(value) is str and len(value) == 64 and all(ch in "0123456789abcdef" for ch in value)


def _walk_tree(value: Any, label: str, *, depth: int = 0, active: set[int] | None = None) -> None:
    if depth > _MAX_TREE_DEPTH:
        _fail("tree-too-deep", label)
    kind = type(value)
    if kind in (type(None), bool, int, str):
        return
    if kind not in (list, tuple, dict):
        _fail("tree-type-invalid", label)
    if active is None:
        active = set()
    identity = id(value)
    if identity in active:
        _fail("tree-cycle", label)
    active.add(identity)
    try:
        if kind in (list, tuple):
            for item in value:
                _walk_tree(item, label, depth=depth + 1, active=active)
        else:
            for key, item in value.items():
                if type(key) is not str:
                    _fail("tree-key-invalid", label)
                _walk_tree(item, label, depth=depth + 1, active=active)
    finally:
        active.remove(identity)


def _canonical_json(value: Any, label: str) -> str:
    _walk_tree(value, label)
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    except (TypeError, ValueError, OverflowError, RecursionError) as exc:
        _fail("json-invalid", f"{label}:{exc}")


def _sha256(value: Any, label: str = "hash") -> str:
    return hashlib.sha256(_canonical_json(value, label).encode("ascii")).hexdigest()


def _bounded(value: Any, label: str, *, limit: int = MAX_STATE_BYTES) -> None:
    encoded = _canonical_json(value, label).encode("ascii")
    if len(encoded) > limit:
        _fail("size-exceeded", label)


def _exact_keys(value: Any, expected: frozenset[str], label: str) -> dict[str, Any]:
    if type(value) is not dict or set(value) != expected:
        _fail("keys-invalid", label)
    return value


def _context(value: Any) -> dict[str, Any]:
    context = _exact_keys(value, _CONTEXT_FIELDS, "context")
    if type(context["version"]) is not int or context["version"] != 1:
        _fail("context-version-invalid")
    if not _uuid4(context["save_id"]):
        _fail("context-save-id-invalid")
    if not _uint(context["initial_time"], maximum=UINT32_MAX):
        _fail("context-initial-time-invalid")
    if type(context["origin"]) is not str or context["origin"] not in {"fresh", "captured", "missing_legacy"}:
        _fail("context-origin-invalid")
    if type(context["user_level"]) is not int or not 1 <= context["user_level"] <= 100:
        _fail("context-user-level-invalid")
    clean = deepcopy(context)
    _bounded(clean, "context")
    return clean


def _live_context(values: Any) -> dict[str, Any]:
    if type(values) is not dict or _CONTEXT_KEY not in values:
        _fail("context-missing")
    return _context(values[_CONTEXT_KEY])


def _trusted_fresh(values: dict[Any, Any]) -> bool:
    if _FRESH_KEY not in values:
        return False
    marker = values[_FRESH_KEY]
    if type(marker) is not dict or marker != {"fresh_policy_version": _FRESH_POLICY_VERSION}:
        _fail("fresh-marker-invalid")
    return True


def _validate_provider(provider: Any, label: str, *, limit: int = MAX_STATE_BYTES) -> dict[str, Any]:
    if type(provider) is not dict:
        _fail("provider-invalid", label)
    _bounded(provider, label, limit=limit)
    try:
        engine.init("captured", provider, save_id=_DUMMY_SAVE_ID, last_time=0)
    except (TypeError, ValueError) as exc:
        _fail("provider-capture-invalid", f"{label}:{exc}")
    return deepcopy(provider)


def _read_provider(values: dict[Any, Any]) -> dict[str, Any] | None:
    if PROVIDER_COMMAND not in values:
        return None
    return _validate_provider(values[PROVIDER_COMMAND], "provider")


def _origin_compatible(projector: Projector, context: dict[str, Any]) -> None:
    origin = context["origin"]
    if origin == "fresh" and (not projector._fresh or projector._provider is not None):
        _fail("origin-not-trusted-fresh")
    if origin == "captured" and (projector._provider is None or projector._fresh):
        _fail("origin-capture-source-mismatch")
    if origin == "missing_legacy" and (projector._provider is not None or projector._fresh):
        _fail("origin-missing-legacy-source-mismatch")


def _engine_init(context: dict[str, Any], provider: dict[str, Any] | None) -> dict[str, Any]:
    try:
        if provider is None:
            return engine.init(
                context["origin"], save_id=context["save_id"], last_time=context["initial_time"]
            )
        return engine.init(
            context["origin"], provider, save_id=context["save_id"], last_time=context["initial_time"]
        )
    except (TypeError, ValueError) as exc:
        _fail("engine-init-invalid", str(exc))


def _normal_state(projector: Projector, context: dict[str, Any]) -> dict[str, Any]:
    _origin_compatible(projector, context)
    return _engine_init(context, projector._provider)


def _allocation(raw: Any) -> dict[str, list[int]]:
    value = _exact_keys(raw, _ALLOCATION_FIELDS, "allocation")
    equipment = value["equipment_uids"]
    servants = value["servant_uids"]
    if type(equipment) is not list or type(servants) is not list:
        _fail("allocation-lists-invalid")
    if (any(not _uint(uid, positive=True) for uid in equipment)
            or len(set(equipment)) != len(equipment)):
        _fail("equipment-uids-invalid")
    if (any(not _uint(uid, positive=True, maximum=UINT64_MAX) for uid in servants)
            or len(set(servants)) != len(servants)):
        _fail("servant-uids-invalid")
    return {"equipment_uids": list(equipment), "servant_uids": list(servants)}


def _body(action: Any, body: Any, context: dict[str, Any]) -> dict[str, Any]:
    if type(action) is not str or action not in _ACTIONS:
        _fail("action-invalid")
    expected = engine.BEGIN_BODY_KEYS if action == "begin" else engine.SETTLE_BODY_KEYS
    raw = _exact_keys(body, expected, "body")
    clean = deepcopy(raw)
    if action == "begin":
        stage_id = clean["stage_id"]
        battle_id = clean["battle_id"]
        heroes = clean["hero_ids"]
        level = clean["user_level"]
        if not _uint(stage_id, positive=True) or stage_id not in engine.STAGE_IDS:
            _fail("begin-stage-invalid")
        if not _uint(battle_id, positive=True, maximum=UINT64_MAX):
            _fail("begin-battle-invalid")
        if (type(heroes) is not list or not 1 <= len(heroes) <= engine.MAX_TEAM_HEROES
                or any(not _uint(hero_id, positive=True, maximum=UINT64_MAX) for hero_id in heroes)
                or len(set(heroes)) != len(heroes)):
            _fail("begin-heroes-invalid")
        if type(level) is not int or not 1 <= level <= 100:
            _fail("begin-level-invalid")
        if level != context["user_level"]:
            _fail("begin-level-context-mismatch")
    else:
        token = clean["token"]
        if not _sha256_hex(token):
            _fail("settle-token-invalid")
        if type(clean["outcome"]) is not int or clean["outcome"] not in (engine.OUTCOME_WIN, engine.OUTCOME_LOSS):
            _fail("settle-outcome-invalid")
        if not _uint(clean["elapsed_ms"]) or not _uint(clean["dead_count"]):
            _fail("settle-metrics-invalid")
    _bounded({"action": action, "body": clean}, "body")
    return clean


def _reward_rows(raw: Any, label: str, *, allow_empty: bool = True) -> list[dict[str, int]]:
    if type(raw) is not list or len(raw) > 256 or (not allow_empty and not raw):
        _fail("reward-list-invalid", label)
    rows: list[dict[str, int]] = []
    for index, row in enumerate(raw):
        if type(row) is not dict or set(row) != {"id", "num"}:
            _fail("reward-row-invalid", f"{label}[{index}]")
        if not _uint(row["id"], positive=True) or not _uint(row["num"], positive=True):
            _fail("reward-row-values-invalid", f"{label}[{index}]")
        rows.append({"id": row["id"], "num": row["num"]})
    return rows


def _wallet_maps(values: Any, balances: Any, sources: Any) -> None:
    if any(type(value) is not dict for value in (values, balances, sources)):
        _fail("wallet-maps-invalid")
    for item_id, amount in balances.items():
        if not _uint(item_id, positive=True) or not _uint(amount):
            _fail("wallet-balance-invalid")
        expected_source = h08_item_grants.wallet_provider(item_id)
        if expected_source == 15009 and amount > INT32_MAX:
            _fail("wallet-currency-wire-overflow")
        if item_id in sources and expected_source is not None and sources[item_id] != expected_source:
            _fail("wallet-source-conflict")
    for item_id, source in sources.items():
        if not _uint(item_id, positive=True) or not _uint(source, positive=True):
            _fail("wallet-source-invalid")
        expected_source = h08_item_grants.wallet_provider(item_id)
        if expected_source is not None and source != expected_source:
            _fail("wallet-source-conflict")
        if source in _SOURCE_PROVIDERS and expected_source != source:
            _fail("wallet-source-conflict")


def _adapter_inputs(own: Any, values: Any, balances: Any, sources: Any) -> None:
    if any(type(value) is not dict for value in (own, values, balances, sources)):
        _fail("adapter-inputs-invalid")
    if len({id(own), id(values), id(balances), id(sources)}) != 4:
        _fail("adapter-inputs-aliased")
    _wallet_maps(values, balances, sources)


def _expected_actual_items(stage_id: int, configured: list[dict[str, int]], own: dict[str, Any]) -> list[dict[str, int]]:
    result = deepcopy(configured)
    if not any(row["id"] == _REWARD_1139 for row in result):
        return result
    if stage_id != _HERO_STAGE:
        _fail("hero-reward-stage-drift")
    hero_rows = own.get("hero_info_list")
    if type(hero_rows) is not list:
        _fail("hero-list-invalid")
    matches = [row for row in hero_rows
               if type(row) is dict and type(row.get("hero_base_info")) is dict
               and row["hero_base_info"].get("id") == _REWARD_1139]
    if len(matches) > 1:
        _fail("hero-duplicate-state-invalid")
    owned = False
    if matches:
        unlock = matches[0].get("unlock")
        if type(unlock) is not int or unlock not in (0, 1):
            _fail("hero-unlock-state-invalid")
        owned = unlock == 1
    if owned:
        result = [
            {"id": _DUPLICATE_FRAGMENT, "num": _DUPLICATE_FRAGMENT_NUM}
            if row["id"] == _REWARD_1139 else row
            for row in result
        ]
    return result


def _notification_rows(raw: Any) -> list[Any]:
    if type(raw) is not list or len(raw) > 16:
        _fail("notifications-invalid")
    notes = deepcopy(raw)
    for index, note in enumerate(notes):
        if type(note) not in (tuple, list) or len(note) != 3:
            _fail("notification-entry-invalid", str(index))
        command, route, payload = note
        if type(command) is not int or command not in _ALLOWED_NOTIFICATIONS:
            _fail("notification-command-invalid", str(index))
        if type(route) is not str or route != _ALLOWED_NOTIFICATIONS[command] or type(payload) is not dict:
            _fail("notification-route-invalid", str(index))
        if command == 14007:
            if set(payload) != {"hero"} or type(payload["hero"]) is not dict:
                _fail("notification-hero-invalid")
            base = payload["hero"].get("hero_base_info")
            if (type(base) is not dict or base.get("id") != _REWARD_1139
                    or type(payload["hero"].get("unlock")) is not int
                    or payload["hero"]["unlock"] != 1):
                _fail("notification-hero-invalid")
        else:
            allowed_payload_keys = {"normal_items", "equip_list", "weapon_list"}
            if not set(payload).issubset(allowed_payload_keys) or not payload:
                _fail("notification-items-invalid")
            if "normal_items" in payload:
                rows = payload["normal_items"]
                if type(rows) is not list:
                    _fail("notification-items-invalid")
                for row in rows:
                    if (type(row) is not dict or set(row) not in
                            ({"id", "num"}, {"id", "num", "time_valid"})
                            or not _uint(row.get("id"), positive=True)
                            or not _uint(row.get("num"), positive=True)
                            or ("time_valid" in row and
                                (type(row["time_valid"]) is not int or row["time_valid"] != 0))):
                        _fail("notification-items-invalid")
            if "equip_list" in payload:
                rows = payload["equip_list"]
                if type(rows) is not list:
                    _fail("notification-equipment-invalid")
                for row in rows:
                    if (type(row) is not dict or set(row) !=
                            {"equip_id", "prefab_id", "num", "enchant_slot_list", "race"}
                            or not _uint(row["equip_id"], positive=True)
                            or row["prefab_id"] not in _TOWER_EQUIPMENT_PREFABS
                            or row["num"] != 1 or type(row["num"]) is not int
                            or not _uint(row["race"]) or type(row["enchant_slot_list"]) is not list
                            or any(type(slot) is not dict or set(slot) != {"id"}
                                   or not _uint(slot["id"], positive=True)
                                   for slot in row["enchant_slot_list"])):
                        _fail("notification-equipment-invalid")
            if "weapon_list" in payload:
                rows = payload["weapon_list"]
                if type(rows) is not list:
                    _fail("notification-servant-invalid")
                for row in rows:
                    item = row.get("item") if type(row) is dict else None
                    if (type(row) is not dict or set(row) != {"uid", "item"}
                            or not _uint(row["uid"], positive=True, maximum=UINT64_MAX)
                            or type(item) is not dict or set(item) != {"id", "num"}
                            or item["id"] != 2510999 or item["num"] != 1):
                        _fail("notification-servant-invalid")
        _walk_tree(note, "notification")
    return notes


def _provider_updates(raw: Any, *, expected_hashes: dict[str, str] | None = None) -> dict[int, dict[str, Any]]:
    if type(raw) is not dict:
        _fail("provider-updates-invalid")
    updates: dict[int, dict[str, Any]] = {}
    for command, provider in raw.items():
        if type(command) is not int or command not in _PROVIDER_UPDATE_IDS:
            _fail("provider-update-command-invalid")
        if type(provider) is not dict:
            _fail("provider-update-invalid")
        _bounded(provider, f"provider-update-{command}", limit=MAX_ASSET_BYTES)
        updates[command] = deepcopy(provider)
    hashes = _provider_updates_hash(updates)
    if expected_hashes is not None and hashes != expected_hashes:
        _fail("provider-update-hash-mismatch")
    return updates


def _provider_updates_hash(updates: dict[int, dict[str, Any]]) -> dict[str, str]:
    return {
        str(command): _sha256(provider, f"provider-update-{command}")
        for command, provider in sorted(updates.items())
    }


def _allocation_for_action(action: str, body: dict[str, Any], allocation: dict[str, list[int]],
                           attempt_stage: int | None = None) -> None:
    if action == "begin" or body["outcome"] == engine.OUTCOME_LOSS:
        if allocation["equipment_uids"] or allocation["servant_uids"]:
            _fail("unexpected-allocation")
        return
    if attempt_stage is None or attempt_stage not in engine.STAGE_IDS:
        _fail("allocation-stage-invalid")
    counts = grant_bridge.instance_counts(attempt_stage)
    if (len(allocation["equipment_uids"]) != counts["equipment"]
            or len(allocation["servant_uids"]) != counts["servant"]):
        _fail("allocation-count-mismatch")


def _apply_wallet_rewards(
    grant_result: dict[str, Any],
    projected_values: dict[Any, Any],
    balances: dict[int, int],
    sources: dict[int, int],
    next_balances: dict[int, int],
    next_sources: dict[int, int],
) -> None:
    deltas = grant_result["wallet_rewards"]
    grant_sources = grant_result["wallet_sources"]
    if type(deltas) is not dict or type(grant_sources) is not dict or set(deltas) != set(grant_sources):
        _fail("grant-wallet-shape-invalid")
    for item_id, delta in sorted(deltas.items()):
        source = grant_sources[item_id]
        expected_source = h08_item_grants.wallet_provider(item_id)
        if (not _uint(item_id, positive=True) or not _uint(delta, positive=True)
                or source not in _WALLET_PROVIDERS or source != expected_source):
            _fail("grant-wallet-route-invalid")
        if item_id in balances and item_id not in sources:
            _fail("wallet-source-missing")
        if item_id in sources and sources[item_id] != source:
            _fail("wallet-source-conflict")
        try:
            _rows, base, _give_num = h08_item_grants._wallet_rows(projected_values, source, item_id)
        except (TypeError, ValueError) as exc:
            _fail("wallet-provider-invalid", str(exc))
        limit = INT32_MAX if source == 15009 else UINT32_MAX
        if not _uint(base) or base > limit or delta > limit - base:
            _fail("wallet-balance-overflow")
        next_balances[item_id] = base + delta
        next_sources[item_id] = source


def _validate_grant_result(
    result: Any,
    *,
    stage_id: int,
    own_before: dict[str, Any],
) -> dict[str, Any]:
    required = {
        "own", "provider_updates", "wallet_rewards", "wallet_sources", "notifications",
        "configured_rewards", "reward_list",
    }
    if type(result) is not dict or set(result) != required or type(result["own"]) is not dict:
        _fail("grant-result-invalid")
    if result["configured_rewards"] != data.get_stage(stage_id)["rewards"]:
        _fail("grant-configured-rewards-mismatch")
    configured = _reward_rows(result["configured_rewards"], "configured_rewards", allow_empty=False)
    actual = _reward_rows(result["reward_list"], "reward_list", allow_empty=False)
    if actual != _expected_actual_items(stage_id, configured, own_before):
        _fail("grant-actual-items-invalid")
    updates = result["provider_updates"]
    if type(updates) is not dict:
        _fail("grant-provider-updates-invalid")
    counts = grant_bridge.instance_counts(stage_id)
    expected_update_ids: set[int] = set()
    if counts["equipment"]:
        expected_update_ids.add(13009)
    if counts["servant"]:
        expected_update_ids.add(46011)
    hero_owned = False
    if any(row["id"] == _REWARD_1139 for row in configured):
        expected_items = _expected_actual_items(stage_id, configured, own_before)
        hero_owned = any(row["id"] == _DUPLICATE_FRAGMENT for row in expected_items)
        if not hero_owned:
            expected_update_ids.add(32009)
    if set(updates) != expected_update_ids:
        _fail("grant-provider-update-set-invalid")
    clean_updates = _provider_updates(updates)
    notifications = _notification_rows(result["notifications"])
    if type(result["own"]) is not dict:
        _fail("grant-own-invalid")
    expected_deltas: dict[int, int] = {}
    expected_sources: dict[int, int] = {}
    for row in actual:
        source = h08_item_grants.wallet_provider(row["id"])
        if source is None:
            continue
        if source not in _WALLET_PROVIDERS:
            _fail("grant-wallet-source-unsupported")
        expected_deltas[row["id"]] = expected_deltas.get(row["id"], 0) + row["num"]
        expected_sources[row["id"]] = source
    if (result["wallet_rewards"] != expected_deltas
            or result["wallet_sources"] != expected_sources):
        _fail("grant-wallet-content-invalid")

    has_hero = any(row["id"] == _REWARD_1139 for row in configured)
    hero_notifications = [note for note in notifications if note[0] == 14007]
    if bool(hero_notifications) != bool(has_hero and not hero_owned):
        _fail("grant-hero-notification-mismatch")
    if has_hero and not hero_owned:
        if not any(note[0] == 17023 and "normal_items" in note[2]
                   and any(item["id"] == _REWARD_1139 for item in note[2]["normal_items"])
                   for note in notifications):
            _fail("grant-first-hero-item-notification-missing")
        if not any(note[0] == 17023 and "normal_items" in note[2]
                   and any(item["id"] == 2111391 for item in note[2]["normal_items"])
                   for note in notifications):
            _fail("grant-first-hero-portrait-notification-missing")
    if any(note[0] == 17023 and "equip_list" in note[2] for note in notifications) != bool(counts["equipment"]):
        _fail("grant-equipment-notification-mismatch")
    if any(note[0] == 17023 and "weapon_list" in note[2] for note in notifications) != bool(counts["servant"]):
        _fail("grant-servant-notification-mismatch")

    return {
        "own": deepcopy(result["own"]),
        "provider_updates": clean_updates,
        "wallet_rewards": deepcopy(result["wallet_rewards"]),
        "wallet_sources": deepcopy(result["wallet_sources"]),
        "notifications": notifications,
        "configured_rewards": configured,
        "reward_list": actual,
    }


def _effect_provider_update_ids(effects: dict[str, Any]) -> set[int]:
    return {int(command) for command in effects["provider_updates_sha256"]}


def _validate_effects(effects: Any, *, state: dict[str, Any] | None = None) -> None:
    value = _exact_keys(effects, _EFFECT_FIELDS, "effects")
    if value["action"] not in _ACTIONS or type(value["action"]) is not str:
        _fail("effects-action-invalid")
    if value["changed"] is not True:
        _fail("effects-changed-invalid")
    for field in ("before_sha256", "after_sha256", "context_sha256"):
        if not _sha256_hex(value[field]):
            _fail("effects-hash-invalid", field)
    context = _context(value["context"])
    if _sha256(context, "effects-context") != value["context_sha256"]:
        _fail("effects-context-hash-mismatch")
    configured = _reward_rows(value["configured_rewards"], "configured_rewards")
    items = _reward_rows(value["items"], "items")
    allocation = _allocation(value["allocation"])
    notifications = _notification_rows(value["notifications"])
    update_hashes = value["provider_updates_sha256"]
    if type(update_hashes) is not dict or any(
        type(command) is not str or not command.isdigit() or str(int(command)) != command
        or int(command) not in _PROVIDER_UPDATE_IDS or not _sha256_hex(digest)
        for command, digest in update_hashes.items()
    ):
        _fail("effects-provider-update-hashes-invalid")
    engine_effect = value["engine_effect"]
    if type(engine_effect) is not dict:
        _fail("effects-engine-effect-invalid")
    if state is None:
        _fail("effects-state-required")
    try:
        clean_state = engine.validate(state)
    except (TypeError, ValueError) as exc:
        _fail("effects-state-invalid", str(exc))
    if _sha256(clean_state, "effects-state") != value["after_sha256"]:
        _fail("effects-after-state-mismatch")
    if (context["save_id"] != clean_state["save_id"]
            or context["origin"] != clean_state["origin"]
            or context["initial_time"] > clean_state["last_time"]):
        _fail("effects-context-state-mismatch")

    action = value["action"]
    if action == "begin":
        if clean_state["pending"] is None:
            _fail("effects-begin-pending-missing")
        attempt = clean_state["pending"]
        if context["user_level"] != attempt["user_level"]:
            _fail("effects-begin-level-mismatch")
        expected_keys = {"action", "changed", "rewards", "pending_token"}
        if (set(engine_effect) != expected_keys or engine_effect.get("action") != "begin"
                or engine_effect.get("changed") is not True or engine_effect.get("rewards") != []
                or engine_effect.get("pending_token") != attempt["token"]):
            _fail("effects-begin-engine-mismatch")
        if configured or items or notifications or update_hashes:
            _fail("effects-begin-has-grants")
        _allocation_for_action("begin", {"outcome": 0}, allocation)
    else:
        resolution = clean_state["last_resolution"]
        if clean_state["pending"] is not None or resolution is None:
            _fail("effects-settle-resolution-missing")
        attempt = resolution["attempt"]
        outcome = resolution["outcome"]
        if engine_effect.get("action") != "settle" or engine_effect.get("changed") is not True:
            _fail("effects-settle-engine-mismatch")
        if engine_effect.get("pending_token") is not None:
            _fail("effects-settle-token-mismatch")
        if outcome == engine.OUTCOME_LOSS:
            if (set(engine_effect) != {"action", "changed", "rewards", "pending_token"}
                    or engine_effect.get("rewards") != []):
                _fail("effects-loss-engine-mismatch")
            if configured or items or notifications or update_hashes:
                _fail("effects-loss-has-grants")
            _allocation_for_action("settle", {"outcome": outcome}, allocation)
        else:
            expected_engine_keys = {
                "action", "changed", "rewards", "pending_token", "clear_fact", "provider41001",
            }
            expected_configured = data.get_stage(attempt["stage_id"])["rewards"]
            expected_clear_fact = {
                "kind": "tower_stage_clear",
                "area_id": attempt["area_id"],
                "stage_id": attempt["stage_id"],
                "battle_id": attempt["battle_id"],
            }
            if (set(engine_effect) != expected_engine_keys
                    or engine_effect.get("rewards") != expected_configured
                    or configured != expected_configured
                    or engine_effect.get("provider41001") != engine.render(clean_state)
                    or engine_effect.get("clear_fact") != expected_clear_fact):
                _fail("effects-win-engine-mismatch")
            if _expected_actual_items(attempt["stage_id"], configured, {"hero_info_list": []}) != items:
                # The original 1139 may have been converted to fragments. No
                # other configured reward may differ from the frozen catalog.
                if not _actual_rows_are_allowed_duplicate(configured, items):
                    _fail("effects-win-items-mismatch")
            _allocation_for_action("settle", {"outcome": outcome}, allocation, attempt["stage_id"])
            counts = grant_bridge.instance_counts(attempt["stage_id"])
            expected_updates = set()
            if counts["equipment"]:
                expected_updates.add(13009)
            if counts["servant"]:
                expected_updates.add(46011)
            if any(row["id"] == _REWARD_1139 for row in configured):
                if any(row["id"] == _DUPLICATE_FRAGMENT for row in items):
                    pass
                else:
                    expected_updates.add(32009)
            if _effect_provider_update_ids(value) != expected_updates:
                _fail("effects-provider-update-set-mismatch")
            if any(row["id"] == _REWARD_1139 for row in items):
                if not any(note[0] == 14007 for note in notifications):
                    _fail("effects-first-hero-notification-missing")
            elif any(row["id"] == _DUPLICATE_FRAGMENT for row in items):
                if any(note[0] == 14007 for note in notifications):
                    _fail("effects-duplicate-hero-notification-invalid")
    _bounded(value, "effects")


def _actual_rows_are_allowed_duplicate(configured: list[dict[str, int]], items: list[dict[str, int]]) -> bool:
    if not any(row["id"] == _REWARD_1139 for row in configured):
        return items == configured
    expected = [
        {"id": _DUPLICATE_FRAGMENT, "num": _DUPLICATE_FRAGMENT_NUM}
        if row["id"] == _REWARD_1139 else row
        for row in configured
    ]
    return items == expected


def _validate_intent(tx: Any) -> None:
    if type(tx) is not dict or set(tx) != _TX_FIELDS:
        _fail("intent-invalid")
    if (type(tx["kind"]) is not str or tx["kind"] not in TRANSACTION_KINDS
            or type(tx["target_id"]) is not int or tx["target_id"] != TARGET_ID
            or not _uint(tx["timestamp"], positive=True)):
        _fail("intent-envelope-invalid")
    items = _reward_rows(tx["items"], "intent-items")
    request = _exact_keys(tx["request"], _REQUEST_FIELDS, "request")
    context = _context(request["context"])
    action = request["action"]
    body = _body(action, request["body"], context)
    allocation = _allocation(request["allocation"])
    if tx["timestamp"] < context["initial_time"]:
        _fail("intent-before-initial-time")
    if action == "begin" or body.get("outcome") == engine.OUTCOME_LOSS:
        if items:
            _fail("intent-items-unexpected")
        _allocation_for_action(action, body, allocation)
    elif not items:
        _fail("intent-items-empty")
    for field in ("before_sha256", "after_sha256", "effect_sha256"):
        if not _sha256_hex(request[field]):
            _fail("intent-hash-invalid", field)
    _bounded(tx, "intent")


def validate_intent(tx: Any) -> None:
    """Validate the closed Tower transaction and its hash/allocation envelope."""
    _validate_intent(tx)


def allowed_targets(values: dict[Any, Any] | None = None) -> dict[str, set[int]]:
    if values is not None and type(values) is not dict:
        _fail("values-invalid")
    return {"tower_v1": {TARGET_ID}}


def _hashes_for_transition(
    action: str,
    context: dict[str, Any],
    before: dict[str, Any],
    after: dict[str, Any],
    engine_effect: dict[str, Any],
    configured_rewards: list[dict[str, int]],
    items: list[dict[str, int]],
    allocation: dict[str, list[int]],
    notifications: list[Any],
    provider_updates: dict[int, dict[str, Any]],
) -> dict[str, Any]:
    effects = {
        "action": action,
        "changed": True,
        "before_sha256": _sha256(before, "before-state"),
        "after_sha256": _sha256(after, "after-state"),
        "context_sha256": _sha256(context, "context"),
        "context": deepcopy(context),
        "engine_effect": deepcopy(engine_effect),
        "configured_rewards": deepcopy(configured_rewards),
        "items": deepcopy(items),
        "allocation": deepcopy(allocation),
        "notifications": deepcopy(notifications),
        "provider_updates_sha256": _provider_updates_hash(provider_updates),
    }
    _validate_effects(effects, state=after)
    return effects


def _run_engine_and_grants(
    before: dict[str, Any],
    action: str,
    body: dict[str, Any],
    context: dict[str, Any],
    allocation: dict[str, list[int]],
    timestamp: int,
    own: dict[str, Any],
    values: dict[Any, Any],
    balances: dict[int, int],
    sources: dict[int, int],
) -> tuple[
    dict[str, Any], dict[str, Any], dict[str, Any], dict[int, int], dict[int, int],
    dict[int, dict[str, Any]],
]:
    clean_before = engine.validate(before)
    clean_context = _context(context)
    clean_body = _body(action, body, clean_context)
    clean_allocation = _allocation(allocation)
    if clean_before["save_id"] != clean_context["save_id"]:
        _fail("context-save-id-state-mismatch")
    if clean_before["origin"] != clean_context["origin"]:
        _fail("context-origin-state-mismatch")
    if timestamp < clean_context["initial_time"]:
        _fail("intent-before-initial-time")

    attempt_stage = None
    if action == "settle" and clean_body["outcome"] == engine.OUTCOME_WIN:
        pending = clean_before["pending"]
        if pending is None:
            _fail("win-without-pending")
        attempt_stage = pending["stage_id"]
    _allocation_for_action(action, clean_body, clean_allocation, attempt_stage)

    try:
        after, engine_effect = engine.apply(clean_before, action, deepcopy(clean_body), timestamp)
    except (TypeError, ValueError) as exc:
        _fail("engine-transition-rejected", str(exc))
    after = engine.validate(after)
    own_snapshot = deepcopy(own)
    next_own = deepcopy(own)
    next_balances = deepcopy(balances)
    next_sources = deepcopy(sources)
    provider_updates: dict[int, dict[str, Any]] = {}
    configured_rewards: list[dict[str, int]] = []
    items: list[dict[str, int]] = []
    notifications: list[Any] = []

    if action == "settle" and clean_body["outcome"] == engine.OUTCOME_WIN:
        stage_id = attempt_stage
        try:
            projected_values = h07_gear_rpc.preview_values_with_balances(values, balances, sources)
            grant_result = grant_bridge.grant_stage(
                own,
                projected_values,
                stage_id,
                timestamp,
                equipment_uids=clean_allocation["equipment_uids"],
                servant_uids=clean_allocation["servant_uids"],
            )
        except (TypeError, ValueError, KeyError) as exc:
            _fail("grant-rejected", str(exc))
        if own != own_snapshot:
            _fail("grant-mutated-own")
        grant = _validate_grant_result(grant_result, stage_id=stage_id, own_before=own)
        next_own = grant["own"]
        provider_updates = grant["provider_updates"]
        configured_rewards = grant["configured_rewards"]
        items = grant["reward_list"]
        notifications = grant["notifications"]
        if configured_rewards != engine_effect["rewards"]:
            _fail("engine-grant-configured-mismatch")
        _apply_wallet_rewards(
            grant,
            projected_values,
            balances,
            sources,
            next_balances,
            next_sources,
        )

    effects = _hashes_for_transition(
        action,
        clean_context,
        clean_before,
        after,
        engine_effect,
        configured_rewards,
        items,
        clean_allocation,
        notifications,
        provider_updates,
    )
    return after, effects, next_own, next_balances, next_sources, provider_updates


def _before_state(projector: Projector, tx: dict[str, Any], live_context: dict[str, Any]) -> dict[str, Any]:
    frozen = _context(tx["request"]["context"])
    if live_context["save_id"] != frozen["save_id"]:
        _fail("live-save-id-mismatch")
    if projector._state is not None:
        try:
            current = engine.validate(projector._state)
        except (TypeError, ValueError) as exc:
            _fail("current-state-invalid", str(exc))
        if current["save_id"] != live_context["save_id"]:
            _fail("state-live-save-id-mismatch")
        if current["origin"] != frozen["origin"]:
            _fail("state-frozen-origin-mismatch")
        return current
    _origin_compatible(projector, frozen)
    if frozen["initial_time"] > tx["timestamp"]:
        _fail("intent-before-initial-time")
    return _normal_state(projector, frozen)


def evaluate_transition(
    projector: Projector,
    tx: dict[str, Any],
    own: dict[str, Any],
    values: dict[Any, Any],
    balances: dict[int, int],
    sources: dict[int, int],
) -> tuple[Projector, dict[str, Any], dict[int, int], dict[int, int]]:
    """Recompute an intent and return detached projector and caller candidates."""
    if type(projector) is not Projector:
        _fail("projector-invalid")
    projector.validate_current()
    _validate_intent(tx)
    _adapter_inputs(own, values, balances, sources)
    live_context = _live_context(values)
    request = tx["request"]
    frozen_context = _context(request["context"])
    before = _before_state(projector, tx, live_context)
    if _sha256(before, "before-state") != request["before_sha256"]:
        _fail("before-hash-mismatch")

    after, effects, next_own, next_balances, next_sources, provider_updates = _run_engine_and_grants(
        before,
        request["action"],
        deepcopy(request["body"]),
        frozen_context,
        deepcopy(request["allocation"]),
        tx["timestamp"],
        own,
        values,
        balances,
        sources,
    )
    if effects["after_sha256"] != request["after_sha256"]:
        _fail("after-hash-mismatch")
    if _sha256(effects, "effects") != request["effect_sha256"]:
        _fail("effect-hash-mismatch")
    if effects["items"] != tx["items"]:
        _fail("intent-items-mismatch")

    candidate = deepcopy(projector)
    candidate._state = after
    candidate._provider = engine.render(after)
    candidate._fresh = after["origin"] == "fresh"
    candidate._effects = effects
    candidate._changed = True
    if provider_updates:
        candidate._provider_updates = provider_updates
    elif hasattr(candidate, "_provider_updates"):
        delattr(candidate, "_provider_updates")
    candidate.validate_current()
    return candidate, next_own, next_balances, next_sources


class Projector:
    """Bounded Tower projector with a separately discardable writer carrier."""

    PROVIDER_COMMAND = PROVIDER_COMMAND
    REPLAY_KEY = REPLAY_KEY
    RENDER_LAST = RENDER_LAST
    TRANSIENT_PROVIDER_UPDATES = TRANSIENT_PROVIDER_UPDATES

    def __init__(self, values: dict[Any, Any]) -> None:
        if type(values) is not dict:
            _fail("values-invalid")
        self._provider = _read_provider(values)
        trusted_fresh = _trusted_fresh(values)
        self._fresh = trusted_fresh and self._provider is None
        self._state: dict[str, Any] | None = None
        self._effects: dict[str, Any] = {}
        self._changed = False
        self.validate_current()

    def validate_current(self) -> None:
        fields = set(vars(self))
        if fields not in (_PROJECTOR_FIELDS, _PROJECTOR_FIELDS | _TRANSIENT_FIELDS):
            _fail("projector-fields-invalid")
        if type(self._fresh) is not bool or type(self._changed) is not bool:
            _fail("projector-flags-invalid")
        if self._provider is not None:
            _validate_provider(self._provider, "current-provider")

        if self._state is None:
            if self._changed or self._effects:
                _fail("cold-projector-dirty")
            if self._provider is not None and self._fresh:
                _fail("cold-provider-origin-mismatch")
        else:
            try:
                clean_state = engine.validate(self._state)
            except (TypeError, ValueError) as exc:
                _fail("state-invalid", str(exc))
            if clean_state["origin"] == "missing_legacy":
                _fail("missing-legacy-state-materialized")
            if self._fresh != (clean_state["origin"] == "fresh"):
                _fail("state-origin-fresh-mismatch")
            rendered = engine.render(clean_state)
            if rendered is None or self._provider != rendered:
                _fail("state-provider-mismatch")
            if self._changed is not True:
                _fail("materialized-projector-not-changed")
            _validate_effects(self._effects, state=clean_state)

        if hasattr(self, "_provider_updates"):
            if self._state is None or not self._effects:
                _fail("transient-without-accepted-transition")
            hashes = self._effects["provider_updates_sha256"]
            updates = _provider_updates(self._provider_updates, expected_hashes=hashes)
            self._provider_updates = updates

    def _initial_state(self, context: dict[str, Any]) -> dict[str, Any]:
        return _normal_state(self, _context(context))

    def current(
        self,
        values: dict[Any, Any],
        balances: dict[int, int],
        sources: dict[int, int],
        now: int,
    ) -> dict[str, Any]:
        """Return a detached state view without materializing or advancing state."""
        self.validate_current()
        if not _uint(now, positive=True):
            _fail("now-invalid")
        if type(values) is not dict or type(balances) is not dict or type(sources) is not dict:
            _fail("current-inputs-invalid")
        if len({id(values), id(balances), id(sources)}) != 3:
            _fail("current-inputs-aliased")
        _wallet_maps(values, balances, sources)
        context = _live_context(values)
        if self._state is None:
            if context["initial_time"] > now:
                _fail("current-before-initial-time")
            return deepcopy(self._initial_state(context))
        current = engine.validate(self._state)
        if current["save_id"] != context["save_id"]:
            _fail("live-save-id-mismatch")
        return deepcopy(current)

    def _before_state(self, tx: dict[str, Any], live_context: dict[str, Any]) -> dict[str, Any]:
        return _before_state(self, tx, live_context)

    def preview(
        self,
        tx: dict[str, Any],
        own: dict[str, Any],
        values: dict[Any, Any],
        balances: dict[int, int],
        sources: dict[int, int],
    ) -> tuple[Projector, dict[int, int], dict[int, int]]:
        next_projector, _next_own, next_balances, next_sources = evaluate_transition(
            self, tx, own, values, balances, sources
        )
        return next_projector, next_balances, next_sources

    def apply(
        self,
        tx: dict[str, Any],
        own: dict[str, Any],
        values: dict[Any, Any],
        balances: dict[int, int],
        sources: dict[int, int],
    ) -> list[dict[str, int]]:
        next_projector, next_own, next_balances, next_sources = evaluate_transition(
            self, tx, own, values, balances, sources
        )
        own_before, balances_before, sources_before = deepcopy(own), deepcopy(balances), deepcopy(sources)
        try:
            own.clear()
            own.update(next_own)
            balances.clear()
            balances.update(next_balances)
            sources.clear()
            sources.update(next_sources)
        except Exception:
            own.clear()
            own.update(own_before)
            balances.clear()
            balances.update(balances_before)
            sources.clear()
            sources.update(sources_before)
            raise
        self._provider = deepcopy(next_projector._provider)
        self._fresh = next_projector._fresh
        self._state = deepcopy(next_projector._state)
        self._effects = deepcopy(next_projector._effects)
        self._changed = next_projector._changed
        if hasattr(next_projector, "_provider_updates"):
            self._provider_updates = deepcopy(next_projector._provider_updates)
        elif hasattr(self, "_provider_updates"):
            delattr(self, "_provider_updates")
        self.validate_current()
        return deepcopy(self._effects["items"])

    def discard_provider_updates(self) -> None:
        """Drop the full secondary-provider carrier after original owners publish it."""
        self.validate_current()
        self.__dict__.pop("_provider_updates", None)
        self.validate_current()

    def private_state_dto(self) -> dict[str, Any]:
        self.validate_current()
        dto = {
            "_provider": deepcopy(self._provider),
            "_fresh": self._fresh,
            "_state": deepcopy(self._state),
            "_effects": deepcopy(self._effects),
            "_changed": self._changed,
        }
        _bounded(dto, "private-state-dto")
        return dto

    def private_response_dto(self) -> dict[str, Any]:
        self.validate_current()
        dto = {
            "effects": deepcopy(self._effects),
            "changed": self._changed,
            "state": self.private_state_dto(),
        }
        _bounded(dto, "private-response-dto")
        return dto

    def last_effects(self) -> dict[str, Any]:
        self.validate_current()
        return deepcopy(self._effects)

    def changed(self) -> bool:
        self.validate_current()
        return self._changed

    def _merge(self, values: dict[Any, Any]) -> dict[Any, Any]:
        if type(values) is not dict:
            _fail("render-values-invalid")
        self.validate_current()
        if self._state is None:
            if self._provider is not None:
                values[PROVIDER_COMMAND] = deepcopy(self._provider)
            elif self._fresh:
                empty_state = engine.init("fresh", save_id=_DUMMY_SAVE_ID, last_time=0)
                values[PROVIDER_COMMAND] = engine.render(empty_state)
            else:
                values.pop(PROVIDER_COMMAND, None)
            return values
        provider = engine.render(self._state)
        if provider is None:
            values.pop(PROVIDER_COMMAND, None)
        else:
            values[PROVIDER_COMMAND] = provider
        return values

    def render_into(self, values: dict[Any, Any]) -> dict[Any, Any]:
        return self._merge(values)

    def replay_into(self, values: dict[Any, Any]) -> dict[Any, Any]:
        return self._merge(values)


def make_intent(
    projector: Projector,
    action: str,
    body: dict[str, Any],
    allocation: dict[str, list[int]],
    now: int,
    own: dict[str, Any],
    values: dict[Any, Any],
    balances: dict[int, int],
    sources: dict[int, int],
) -> dict[str, Any]:
    """Build a hash-bound Tower intent from the live frozen-context source."""
    if type(projector) is not Projector:
        _fail("projector-invalid")
    projector.validate_current()
    if not _uint(now, positive=True):
        _fail("now-invalid")
    _adapter_inputs(own, values, balances, sources)
    context = _live_context(values)
    if context["initial_time"] > now:
        _fail("intent-before-initial-time")
    clean_body = _body(action, body, context)
    clean_allocation = _allocation(allocation)
    if projector._state is None:
        _origin_compatible(projector, context)
        before = _normal_state(projector, context)
    else:
        before = engine.validate(projector._state)
        if before["save_id"] != context["save_id"]:
            _fail("live-save-id-mismatch")
        if before["origin"] != context["origin"]:
            _fail("state-context-origin-mismatch")
    after, effects, _next_own, _next_balances, _next_sources, _provider_update_rows = _run_engine_and_grants(
        before,
        action,
        clean_body,
        context,
        clean_allocation,
        now,
        own,
        values,
        balances,
        sources,
    )
    tx = {
        "kind": "tower_v1",
        "target_id": TARGET_ID,
        "items": deepcopy(effects["items"]),
        "timestamp": now,
        "request": {
            "action": action,
            "body": deepcopy(clean_body),
            "context": deepcopy(context),
            "allocation": deepcopy(clean_allocation),
            "before_sha256": effects["before_sha256"],
            "after_sha256": effects["after_sha256"],
            "effect_sha256": _sha256(effects, "effects"),
        },
    }
    _validate_intent(tx)
    return deepcopy(tx)


def discard_provider_updates(projector: Projector) -> None:
    """Module-level compatibility hook for the original secondary owners."""
    if type(projector) is not Projector:
        _fail("projector-invalid")
    projector.discard_provider_updates()


__all__ = [
    "DEPENDENCY_PROVIDER_COMMANDS",
    "EXTRA_PROVIDER_COMMANDS",
    "MAX_ASSET_BYTES",
    "MAX_STATE_BYTES",
    "NO_TASK_EFFECT",
    "PROVIDER_COMMAND",
    "PROVIDER_COMMAND41001",
    "Projector",
    "RENDER_LAST",
    "REPLAY_KEY",
    "RPC_SPECS",
    "RULES_DOCUMENT",
    "RULES_SHA256",
    "TARGET_ID",
    "TRANSACTION_KINDS",
    "TRANSIENT_PROVIDER_UPDATES",
    "allowed_targets",
    "discard_provider_updates",
    "evaluate_transition",
    "make_intent",
    "validate_intent",
]
