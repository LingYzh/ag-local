"""Pure, detached maintenance for expired current profile icon selections.

This helper creates a validated H08 profile intent. It neither owns a route nor
persists expiry journals, and it never removes ownership rows.
"""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from typing import TYPE_CHECKING
from uuid import RFC_4122, UUID

if TYPE_CHECKING:
    from v5_server.business import h08_profile


PROVIDER_COMMAND = 32009
LIVE_UUID_KEY = -78
TRANSACTION_KIND = "profile_timed_expire_v1"
TARGET_ID = 1
_UINT32_MAX = 0xFFFFFFFF
_SELECTION_FIELDS = ("icon", "icon_frame")
_LIST_FIELDS = {"icon": "icon_list", "icon_frame": "icon_frame_list"}
_NATIVE_DEFAULTS = {"icon": 2110841, "icon_frame": 2001}

# These are embedded evidence pins. Runtime code does not read QA artifacts.
_NATIVE_EVIDENCE_PINS = {
    "source_bundle_sha256": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
    "GameSetting.lua.bytes_sha256": "42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81",
    "PlayerData.lua.bytes_sha256": "92a08572c3e413bc7ffa539489ceca92ea35a7a8c12503e2d66180510b6f9d4c",
    "PlayerAction.lua.bytes_sha256": "33e0ca65184c89e41746fc9a1fd18d61fa9a753d1f5d9cdd8216e93a813f2834",
    "HeadIconChangeView.lua.bytes_sha256": "94a7be7a77fcd6e0d99022a4f3949de78e5fade67d6578bf80197e5b2e09ab59",
}

RULES_DOCUMENT = {
    "format_version": 1,
    "transaction_kind": TRANSACTION_KIND,
    "target_id": TARGET_ID,
    "provider_command": PROVIDER_COMMAND,
    "native_defaults": {
        "icon": {"key": "profile_avatar_default.value[1]", "id": 2110841},
        "icon_frame": {"key": "profile_avatar_frame_default.value[1]", "id": 2001},
    },
    "native_evidence_pins": _NATIVE_EVIDENCE_PINS,
    "expiry": {
        "field": "lasted_time",
        "representation": "absolute_uint32_unix_seconds",
        "expired_when": "lasted_time > 0 and lasted_time <= now",
        "obtain_time_must_not_exceed_now": True,
        "ownership_rows_removed": False,
        "missing_list_or_current_ownership_row": "unknown_no_change",
        "permanent_when": "lasted_time == 0",
    },
    "local_fallback": {
        "icon": "permanently_owned_native_default_else_smallest_permanently_owned_icon; fail_if_none",
        "icon_frame": "permanently_owned_native_default_else_clear_to_zero",
        "portrait_fallback_is_local_maintenance": True,
        "native_portrait_fallback_claimed": False,
    },
    "change_fields": ["field", "from", "to", "expires"],
    "state_hash": {
        "included": ["icon", "icon_list", "icon_frame", "icon_frame_list"],
        "ownership_rows": "full row records after required uint32 fields validate",
        "row_order": "canonical_sort_by_id",
        "excluded": "all_other_profile_fields_own_balances_sources_and_history",
    },
    "live_save_context": {
        "values_key": LIVE_UUID_KEY,
        "shape": {"version": 1, "save_id": "canonical_lowercase_uuid4"},
    },
    "effects": "update_only_profile_32009_icon_and_icon_frame; preserve_all_ownership_rows",
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, ensure_ascii=True, separators=(",", ":"), sort_keys=True,
).encode("ascii")).hexdigest()


def _fail(code: str) -> None:
    raise ValueError(f"profile-expiry-{code}")


def _uint(value: object, *, positive: bool = False) -> bool:
    return (type(value) is int and (value > 0 if positive else value >= 0)
            and value <= _UINT32_MAX)


def _timestamp(value: object) -> int:
    if not _uint(value, positive=True):
        _fail("timestamp-invalid")
    return value


def _save_id(value: object) -> str:
    if type(value) is not str:
        _fail("save-id-invalid")
    try:
        parsed = UUID(value)
    except (AttributeError, TypeError, ValueError):
        _fail("save-id-invalid")
    if str(parsed) != value or parsed.version != 4 or parsed.variant != RFC_4122:
        _fail("save-id-invalid")
    return value


def _digest(value: object) -> str:
    try:
        encoded = json.dumps(
            value, ensure_ascii=True, separators=(",", ":"), sort_keys=True,
            allow_nan=False,
        ).encode("ascii")
    except (TypeError, ValueError, UnicodeEncodeError):
        _fail("hash-input-invalid")
    return sha256(encoded).hexdigest()


def _provider_rows(provider: object, now: int) -> tuple[dict, dict, dict]:
    if type(provider) is not dict:
        _fail("provider-invalid")
    selected = {}
    rows_by_field = {}
    indexes = {}
    for field in _SELECTION_FIELDS:
        if field in provider:
            current = provider[field]
            if not _uint(current):
                _fail(f"{field.replace('_', '-')}-invalid")
            selected[field] = current
        else:
            selected[field] = None

        list_field = _LIST_FIELDS[field]
        if list_field not in provider:
            rows_by_field[list_field] = None
            indexes[field] = None
            continue
        rows = provider[list_field]
        if type(rows) is not list:
            _fail(f"{list_field.replace('_', '-')}-invalid")
        index = {}
        fingerprint_rows = []
        for row in rows:
            if type(row) is not dict:
                _fail(f"{list_field.replace('_', '-')}-row-invalid")
            item_id = row.get("id")
            obtain_time = row.get("obtain_time")
            lasted_time = row.get("lasted_time")
            if (not _uint(item_id, positive=True)
                    or not _uint(obtain_time)
                    or not _uint(lasted_time)
                    or obtain_time > now):
                _fail(f"{list_field.replace('_', '-')}-row-invalid")
            if item_id in index:
                _fail(f"{list_field.replace('_', '-')}-duplicate-id")
            index[item_id] = row
            fingerprint_rows.append(deepcopy(row))
        fingerprint_rows.sort(key=lambda entry: entry["id"])
        rows_by_field[list_field] = fingerprint_rows
        indexes[field] = index
    return selected, rows_by_field, indexes


def _state_document(provider: dict, selected: dict, rows_by_field: dict) -> dict:
    state = {}
    for field in _SELECTION_FIELDS:
        state[field] = {
            "present": field in provider,
            "value": selected[field] if field in provider else None,
        }
        list_field = _LIST_FIELDS[field]
        state[list_field] = {
            "present": list_field in provider,
            "rows": rows_by_field[list_field],
        }
    return state


def _state_hash(provider: dict, now: int) -> str:
    selected, rows_by_field, _indexes = _provider_rows(provider, now)
    return _digest(_state_document(provider, selected, rows_by_field))


def _fallback(field: str, index: dict) -> int:
    permanent = sorted(
        item_id for item_id, row in index.items() if row["lasted_time"] == 0
    )
    if field == "icon":
        default_id = _NATIVE_DEFAULTS["icon"]
        if default_id in permanent:
            return default_id
        if permanent:
            return permanent[0]
        _fail("no-permanent-icon-fallback")
    default_frame = _NATIVE_DEFAULTS["icon_frame"]
    return default_frame if default_frame in permanent else 0


def plan(provider: object, now: object) -> list[dict]:
    """Return detached, field-ordered corrections for provably expired choices."""
    now = _timestamp(now)
    if type(provider) is not dict:
        _fail("provider-invalid")
    selected, _rows, indexes = _provider_rows(provider, now)
    changes = []
    for field in _SELECTION_FIELDS:
        current_id = selected[field]
        index = indexes[field]
        if current_id is None or current_id == 0 or index is None:
            continue
        row = index.get(current_id)
        if row is None:
            continue
        expires = row["lasted_time"]
        if expires == 0 or expires > now:
            continue
        changes.append({
            "field": field,
            "from": current_id,
            "to": _fallback(field, index),
            "expires": expires,
        })
    return changes


def has_due_choice(provider: object, now: int) -> bool:
    """Screen the current selections without copying or hashing ownership rows."""
    if type(provider) is not dict:
        return False
    for field, list_field in _LIST_FIELDS.items():
        selected = provider.get(field)
        rows = provider.get(list_field)
        if not _uint(selected, positive=True) or type(rows) is not list:
            continue
        for row in rows:
            if (type(row) is dict and type(row.get("id")) is int and row["id"] == selected
                    and _uint(row.get("lasted_time"), positive=True)
                    and row["lasted_time"] <= now):
                return True
    return False


def _valid_hash(value: object) -> bool:
    return (type(value) is str and len(value) == 64
            and all(char in "0123456789abcdef" for char in value))


def validate_intent(tx: object) -> None:
    """Validate the closed intent shape; preview independently recomputes effects."""
    required = {"kind", "target_id", "items", "timestamp", "request"}
    if (type(tx) is not dict or set(tx) != required
            or tx.get("kind") != TRANSACTION_KIND
            or type(tx.get("kind")) is not str
            or type(tx.get("target_id")) is not int
            or tx.get("target_id") != TARGET_ID
            or type(tx.get("items")) is not list
            or tx.get("items") != []):
        _fail("intent-invalid")
    _timestamp(tx.get("timestamp"))
    request = tx.get("request")
    request_fields = {
        "save_id", "before_sha256", "after_sha256", "changes", "rules_sha256",
    }
    if type(request) is not dict or set(request) != request_fields:
        _fail("request-invalid")
    _save_id(request.get("save_id"))
    before = request.get("before_sha256")
    after = request.get("after_sha256")
    if not _valid_hash(before) or not _valid_hash(after) or before == after:
        _fail("state-hash-invalid")
    if request.get("rules_sha256") != RULES_SHA256:
        _fail("rules-hash-invalid")
    changes = request.get("changes")
    if type(changes) is not list or not changes or len(changes) > len(_SELECTION_FIELDS):
        _fail("changes-invalid")
    seen = set()
    order = []
    for change in changes:
        if type(change) is not dict or set(change) != {"field", "from", "to", "expires"}:
            _fail("change-invalid")
        field = change.get("field")
        if type(field) is not str or field not in _SELECTION_FIELDS or field in seen:
            _fail("change-field-invalid")
        seen.add(field)
        order.append(field)
        if (not _uint(change.get("from"), positive=True)
                or not _uint(change.get("to"), positive=(field == "icon"))
                or not _uint(change.get("expires"), positive=True)
                or change["expires"] > tx["timestamp"]
                or change["from"] == change["to"]):
            _fail("change-value-invalid")
    if order != sorted(order, key=_SELECTION_FIELDS.index):
        _fail("changes-order-invalid")


def make_transaction(provider: object, now: object, save_id: object) -> dict | None:
    """Build an exact, detached intent or return None when there is no due choice."""
    now = _timestamp(now)
    save_id = _save_id(save_id)
    changes = plan(provider, now)
    if not changes:
        return None
    before_sha256 = _state_hash(provider, now)
    after_provider = deepcopy(provider)
    for change in changes:
        after_provider[change["field"]] = change["to"]
    after_sha256 = _state_hash(after_provider, now)
    transaction = {
        "kind": TRANSACTION_KIND,
        "target_id": TARGET_ID,
        "items": [],
        "timestamp": now,
        "request": {
            "save_id": save_id,
            "before_sha256": before_sha256,
            "after_sha256": after_sha256,
            "changes": deepcopy(changes),
            "rules_sha256": RULES_SHA256,
        },
    }
    validate_intent(transaction)
    return transaction


def _live_save_id(values: object) -> str:
    if type(values) is not dict:
        _fail("values-invalid")
    context = values.get(LIVE_UUID_KEY)
    if (type(context) is not dict or set(context) != {"version", "save_id"}
            or type(context.get("version")) is not int
            or context.get("version") != 1):
        _fail("live-save-context-invalid")
    return _save_id(context.get("save_id"))


def _current_provider(projector: h08_profile.Projector, values: dict) -> dict:
    current = projector._provider
    if current is None:
        current = values.get(PROVIDER_COMMAND)
    if type(current) is not dict:
        _fail("provider-unavailable")
    return current


def _validate_current_intent(provider: dict, transaction: dict) -> list[dict]:
    now = transaction["timestamp"]
    request = transaction["request"]
    changes = plan(provider, now)
    if not changes:
        _fail("intent-stale-no-expired-choice")
    before = _state_hash(provider, now)
    after_provider = deepcopy(provider)
    for change in changes:
        after_provider[change["field"]] = change["to"]
    after = _state_hash(after_provider, now)
    if (request["changes"] != changes
            or request["before_sha256"] != before
            or request["after_sha256"] != after):
        _fail("intent-stale-state")
    return changes


def preview(projector: object, tx: object, own: object, values: object,
            *, shared: bool = False) -> tuple[h08_profile.Projector, object, dict, dict]:
    """Validate against current profile state and return a detached H08 projector."""
    from v5_server.business import h08_profile

    if type(projector) is not h08_profile.Projector:
        _fail("projector-invalid")
    if type(own) is not dict or type(shared) is not bool:
        _fail("projection-invalid")
    validate_intent(tx)
    save_id = _live_save_id(values)
    if tx["request"]["save_id"] != save_id:
        _fail("save-id-mismatch")
    provider = _current_provider(projector, values)
    changes = _validate_current_intent(provider, tx)

    trial = deepcopy(projector)
    trial._provider = deepcopy(provider)
    for change in changes:
        trial._provider[change["field"]] = change["to"]
    trial._response = {"result": 0}
    own_candidate = own if shared else deepcopy(own)
    return trial, own_candidate, {}, {}


def apply(projector: object, tx: object, own: object, values: object,
          balances: object, sources: object) -> list[dict]:
    """Atomically publish only the projected provider and result response."""
    from v5_server.business import h08_profile

    if type(projector) is not h08_profile.Projector:
        _fail("projector-invalid")
    if (type(balances) is not dict or type(sources) is not dict
            or balances is sources):
        _fail("inventory-invalid")
    trial, _own, costs, refunds = preview(
        projector, tx, own, values, shared=True,
    )
    if costs or refunds:
        _fail("unexpected-inventory-effect")
    projector._provider, projector._response = trial._provider, trial._response
    return []


__all__ = [
    "LIVE_UUID_KEY",
    "PROVIDER_COMMAND",
    "RULES_DOCUMENT",
    "RULES_SHA256",
    "TARGET_ID",
    "TRANSACTION_KIND",
    "apply",
    "has_due_choice",
    "make_transaction",
    "plan",
    "preview",
    "validate_intent",
]
