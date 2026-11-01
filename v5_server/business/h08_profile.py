"""Persist bounded local profile selections against provider 32009.

The client owns the immediate UI callback; this module records only profile
intent in the role ledger and projects it over the bound local provider during
initialization. It does not grant assets or alter inventory.
"""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
import unicodedata

from v5_server.business.h06_session import SCHEMA_SHA256


PROVIDER_COMMAND = 32009
TRANSACTION_KINDS = frozenset({
    "profile_sign", "profile_heroes", "profile_icon", "profile_frame",
    "profile_background", "profile_tags", "profile_bubble",
    "profile_sticker_layout", "profile_sticker_show",
})
RESULT_ONLY_RESPONSE = True
NO_TASK_EFFECT = True
NOTIFY_PROVIDER = False

UPSTREAM_PERIPHERAL_SHA256 = "801c40fde307b7c1fa4d2a52504417c36639068a2f1d5e0e48a824e1b6da0456"
PLAYER_ACTION_SHA256 = "33e0ca65184c89e41746fc9a1fd18d61fa9a753d1f5d9cdd8216e93a813f2834"
_UINT32_MAX = 0xFFFFFFFF
_TARGET_ID = 1
_STICKER_LAYOUT_COMMAND = 32038
_MAX_STICKER_PAGES = 128
_MAX_STICKERS_PER_PAGE = 64
_STICKER_PAGE_FIELDS = {"page_id", "foreground", "sticker_display_info"}
_STICKER_RECORD_FIELDS = {
    "sticker_id", "location_x", "location_y", "scale", "layer", "rotate",
}

_ASSET_LIST_FIELDS = {
    "profile_icon": "icon_list",
    "profile_frame": "icon_frame_list",
    "profile_background": "information_background_list",
    "profile_bubble": "chat_bubble_list",
    "profile_tags": "tag_info_list",
}
_ASSET_VALUE_FIELDS = {
    "profile_icon": "icon",
    "profile_frame": "icon_frame",
    "profile_background": "information_background_id",
    "profile_bubble": "chat_bubble",
    "profile_tags": "used_tag_list",
    "profile_heroes": "heroes",
    "profile_sign": "sign",
    "profile_sticker_layout": "sticker_show_info",
    "profile_sticker_show": "sticker_background",
}
_PROFILE_PROVIDER_FIELDS = tuple(_ASSET_VALUE_FIELDS.values())
_RPC_KIND_FIELDS = {
    32012: ("profile_sign", "sign", False),
    32014: ("profile_heroes", "heroes", True),
    32032: ("profile_icon", "icon_id", False),
    32034: ("profile_frame", "iconframe_id", False),
    32114: ("profile_background", "id", False),
    32116: ("profile_tags", "tags", True),
    32120: ("profile_bubble", "chat_bubble", False),
    32056: ("profile_sticker_show", "page_id", False),
}
_KIND_REQUEST_FIELDS = {
    kind: field for kind, field, _repeated in _RPC_KIND_FIELDS.values()
}
_KIND_REQUEST_FIELDS["profile_sticker_layout"] = "sticker_show_info"
RPC_SPECS = {
    32012: ("profile_sign", "p32_pb.cs_32012", "p32_pb.sc_32013", {"sign"}, set()),
    32014: ("profile_heroes", "p32_pb.cs_32014", "p32_pb.sc_32015", {"heroes"}, {"heroes"}),
    32032: ("profile_icon", "p32_pb.cs_32032", "p32_pb.sc_32033", {"icon_id"}, set()),
    32034: ("profile_frame", "p32_pb.cs_32034", "p32_pb.sc_32035", {"iconframe_id"}, set()),
    32114: ("profile_background", "p32_pb.cs_32114", "p32_pb.sc_32115", {"id"}, set()),
    32116: ("profile_tags", "p32_pb.cs_32116", "p32_pb.sc_32117", {"tags"}, {"tags"}),
    32120: ("profile_bubble", "p32_pb.cs_32120", "p32_pb.sc_32121", {"chat_bubble"}, set()),
    32056: ("profile_sticker_show", "p32_pb.cs_32056", "p32_pb.sc_32057", {"page_id"}, set()),
}

RULES_DOCUMENT = {
    "format": 1,
    "provider_command": PROVIDER_COMMAND,
    "pinned_upstream_peripheral_sha256": UPSTREAM_PERIPHERAL_SHA256,
    "player_action_sha256": PLAYER_ACTION_SHA256,
    "schema_sha256": SCHEMA_SHA256,
    "rpc": {
        str(command): {
            "kind": kind,
            "request_field": field,
            "response_command": command + 1,
            "repeated": repeated,
        }
        for command, (kind, field, repeated) in _RPC_KIND_FIELDS.items()
    },
    "target_id": _TARGET_ID,
    "asset_ownership": {
        field: {"id": "uint32", "obtain_time": "uint32", "lasted_time": "uint32",
                "expiration": "lasted_time > transaction.timestamp",
                "obtain_time_must_not_exceed_transaction_timestamp": True,
                "permanent_when_lasted_time_zero": True}
        for field in _ASSET_LIST_FIELDS.values()
    },
    "local_input_limits": {
        "heroes": "remove zero placeholders; ordered unique ids; at most 3 after normalization; empty clears",
        "tags": "remove zero placeholders; ordered unique ids; at most 3 after normalization; empty clears",
        "sign": "trim; UTF-8 at most 800 bytes and at most 200 characters; reject control characters",
        "icon_id": "positive owned id",
        "frame_background_bubble_zero": "zero clears selection",
        "heroes_source": "currently present hero_base_info.id values in provider 14009",
        "sticker_layout": "32038 is one-way; at most 128 pages and 64 stickers per page; all numeric fields are uint32; positive owned background/sticker ids; zero foreground means none",
        "sticker_show": "32056 requires a positive page_id present in provider all_background_list",
    },
    "layout_rpc": {
        "32038": {"kind": "profile_sticker_layout", "request_field": "sticker_show_info",
                  "response": "none", "event": "profile_sticker_layout_updated"},
    },
    "sticker_ownership": {
        "page_id": "all_background_list",
        "sticker_id": "all_sticker_list",
        "foreground": "all_foreground_list; zero means none",
        "default_asset_exceptions": "none",
    },
    "sticker_layout_merge": {
        "page_key": "page_id",
        "untouched_pages": "preserve",
        "duplicate_page_ids": "last submitted record wins",
        "cross_page_sticker_or_nonzero_foreground": "last submitted page wins; remove from other pages",
        "displaced_page_layers": "renumber from 1 only when a page is modified",
        "same_page_duplicate_sticker": "reject",
        "duplicate_layers": "allowed",
    },
    "effects": "update only profile fields in provider 32009; no own-account, inventory, balance, source, asset, or remote-rank changes",
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _fail(code: str) -> None:
    raise ValueError(f"profile-{code}")


def _uint(value: object, *, positive: bool = False) -> bool:
    return (type(value) is int and (value >= 1 if positive else value >= 0)
            and value <= _UINT32_MAX)


def _normalize_sign(value: object) -> str:
    if type(value) is not str:
        _fail("sign-invalid")
    if any(unicodedata.category(char) == "Cc" for char in value):
        _fail("sign-control-character")
    normalized = value.strip()
    try:
        encoded = normalized.encode("utf-8")
    except UnicodeEncodeError:
        _fail("sign-encoding-invalid")
    if len(normalized) > 200 or len(encoded) > 800:
        _fail("sign-limit-invalid")
    return normalized


def _normalize_ids(value: object, *, label: str) -> list[int]:
    if type(value) is not list:
        _fail(f"{label}-list-invalid")
    normalized = []
    for item in value:
        if not _uint(item):
            _fail(f"{label}-id-invalid")
        if item != 0:
            if item in normalized:
                _fail(f"{label}-duplicate-id")
            normalized.append(item)
    if len(normalized) > 3:
        _fail(f"{label}-limit-invalid")
    return normalized


def _normalize_sticker_layout(value: object) -> list[dict]:
    if type(value) is not list:
        _fail("sticker-layout-invalid")
    if len(value) > _MAX_STICKER_PAGES:
        _fail("sticker-page-limit-invalid")
    normalized = []
    for page in value:
        if type(page) is not dict:
            _fail("sticker-page-invalid")
        if set(page) not in (_STICKER_PAGE_FIELDS, _STICKER_PAGE_FIELDS - {"sticker_display_info"}):
            _fail("sticker-page-fields-invalid")
        page_id = page.get("page_id")
        foreground = page.get("foreground")
        stickers = page.get("sticker_display_info", [])
        if not _uint(page_id, positive=True):
            _fail("sticker-page-id-invalid")
        if not _uint(foreground):
            _fail("sticker-foreground-invalid")
        if type(stickers) is not list:
            _fail("sticker-list-invalid")
        if len(stickers) > _MAX_STICKERS_PER_PAGE:
            _fail("sticker-list-limit-invalid")
        seen_stickers = set()
        normalized_stickers = []
        for sticker in stickers:
            if type(sticker) is not dict or set(sticker) != _STICKER_RECORD_FIELDS:
                _fail("sticker-record-fields-invalid")
            sticker_id = sticker.get("sticker_id")
            if not _uint(sticker_id, positive=True):
                _fail("sticker-id-invalid")
            if sticker_id in seen_stickers:
                _fail("sticker-duplicate-id")
            seen_stickers.add(sticker_id)
            if any(not _uint(sticker.get(field)) for field in (
                "location_x", "location_y", "scale", "layer", "rotate",
            )):
                _fail("sticker-coordinate-invalid")
            normalized_stickers.append({
                field: sticker[field] for field in (
                    "sticker_id", "location_x", "location_y", "scale", "layer", "rotate",
                )
            })
        normalized.append({
            "page_id": page_id,
            "foreground": foreground,
            "sticker_display_info": normalized_stickers,
        })
    return normalized


def _normalized_request(command: object, request: object) -> tuple[str, int, dict] | None:
    if command == _STICKER_LAYOUT_COMMAND:
        if type(request) is not dict or set(request) not in (set(), {"sticker_show_info"}):
            return None
        try:
            layout = _normalize_sticker_layout(request.get("sticker_show_info", []))
        except ValueError:
            return None
        return "profile_sticker_layout", _TARGET_ID, {"sticker_show_info": layout}
    spec = RPC_SPECS.get(command) if type(command) is int else None
    if spec is None or type(request) is not dict:
        return None
    kind, _request_message, _response_message, fields, _repeated = spec
    if set(request) != fields:
        return None
    field = next(iter(fields))
    try:
        if field == "sign":
            value = _normalize_sign(request[field])
        elif field in ("heroes", "tags"):
            value = _normalize_ids(request[field], label=field)
        elif field == "page_id":
            value = request[field]
            if not _uint(value, positive=True):
                return None
        else:
            value = request[field]
            if not _uint(value, positive=(field == "icon_id")):
                return None
    except ValueError:
        return None
    return kind, _TARGET_ID, {field: value}


def make_transaction(command: object, request: object, now: object) -> dict | None:
    normalized = _normalized_request(command, request)
    if normalized is None or not _uint(now, positive=True):
        return None
    kind, target_id, normalized_request = normalized
    transaction = {
        "kind": kind,
        "target_id": target_id,
        "items": [],
        "timestamp": now,
        "request": normalized_request,
    }
    try:
        validate_intent(transaction)
    except ValueError:
        return None
    return transaction


def validate_intent(transaction: object) -> None:
    required = {"kind", "target_id", "items", "timestamp", "request"}
    if (type(transaction) is not dict or set(transaction) != required
            or type(transaction.get("kind")) is not str
            or transaction.get("kind") not in TRANSACTION_KINDS
            or transaction.get("target_id") != _TARGET_ID
            or type(transaction.get("target_id")) is not int
            or not _uint(transaction.get("timestamp"), positive=True)
            or type(transaction.get("items")) is not list
            or transaction["items"] != []):
        _fail("intent-invalid")
    kind = transaction["kind"]
    request = transaction["request"]
    request_field = _KIND_REQUEST_FIELDS[kind]
    if type(request) is not dict or set(request) != {request_field}:
        _fail("request-invalid")
    value = request[request_field]
    if kind == "profile_sticker_layout":
        normalized = _normalize_sticker_layout(value)
        if normalized != value:
            _fail("request-sticker-layout-not-normalized")
    elif kind == "profile_sticker_show":
        if not _uint(value, positive=True):
            _fail("request-sticker-page-invalid")
    elif kind == "profile_sign":
        if _normalize_sign(value) != value:
            _fail("request-sign-not-normalized")
    elif kind in ("profile_heroes", "profile_tags"):
        normalized = _normalize_ids(value, label="heroes" if kind == "profile_heroes" else "tags")
        if normalized != value:
            _fail("request-list-not-normalized")
    elif not _uint(value, positive=(kind == "profile_icon")):
        _fail("request-id-invalid")


def validate_transaction(transaction: object) -> None:
    validate_intent(transaction)


def allowed_targets(values: object) -> dict[str, set[int]]:
    targets = {kind: set() for kind in TRANSACTION_KINDS}
    if type(values) is dict and type(values.get(PROVIDER_COMMAND)) is dict:
        return {kind: {_TARGET_ID} for kind in TRANSACTION_KINDS}
    return targets


def _profile_provider(values: object) -> dict:
    if type(values) is not dict or type(values.get(PROVIDER_COMMAND)) is not dict:
        _fail("provider-unavailable")
    return values[PROVIDER_COMMAND]


def _asset_rows(provider: dict, field: str, timestamp: int) -> list[dict]:
    rows = provider.get(field)
    if type(rows) is not list:
        _fail(f"{field.replace('_', '-')}-unavailable")
    seen: set[int] = set()
    for row in rows:
        if (type(row) is not dict or not _uint(row.get("id"), positive=True)
                or not _uint(row.get("obtain_time"))
                or not _uint(row.get("lasted_time"))
                or row["obtain_time"] > timestamp):
            _fail(f"{field.replace('_', '-')}-invalid")
        if row["id"] in seen:
            _fail(f"{field.replace('_', '-')}-duplicate-id")
        seen.add(row["id"])
    return rows


def _owned_asset(provider: dict, field: str, item_id: int, timestamp: int) -> bool:
    rows = _asset_rows(provider, field, timestamp)
    row = next((item for item in rows if item["id"] == item_id), None)
    if row is None:
        return False
    lasted_time = row["lasted_time"]
    return lasted_time == 0 or lasted_time > timestamp


def _owned_hero_ids(values: dict) -> set[int]:
    provider = values.get(14009)
    if type(provider) is not dict or type(provider.get("hero_info_list")) is not list:
        _fail("hero-provider-unavailable")
    owned: set[int] = set()
    for row in provider["hero_info_list"]:
        hero_base = row.get("hero_base_info") if type(row) is dict else None
        if type(hero_base) is not dict or not _uint(hero_base.get("id"), positive=True):
            _fail("hero-provider-invalid")
        hero_id = hero_base["id"]
        if hero_id in owned:
            _fail("hero-provider-duplicate-id")
        owned.add(hero_id)
    return owned


def _owned_decoration_ids(provider: dict, field: str) -> set[int]:
    rows = provider.get(field)
    if type(rows) is not list:
        _fail(f"{field.replace('_', '-')}-unavailable")
    owned = set()
    for item_id in rows:
        if not _uint(item_id, positive=True):
            _fail(f"{field.replace('_', '-')}-invalid")
        if item_id in owned:
            _fail(f"{field.replace('_', '-')}-duplicate-id")
        owned.add(item_id)
    return owned


def _merge_sticker_layout(provider: dict, incoming: list[dict]) -> list[dict]:
    current_value = provider.get("sticker_show_info", [])
    current = _normalize_sticker_layout(current_value)
    if len(current) > _MAX_STICKER_PAGES:
        _fail("sticker-page-limit-invalid")
    incoming = _normalize_sticker_layout(incoming)
    if not incoming:
        return current

    backgrounds = _owned_decoration_ids(provider, "all_background_list")
    sticker_ids = {
        row["sticker_id"]
        for page in (*current, *incoming)
        for row in page["sticker_display_info"]
    }
    foreground_ids = {
        page["foreground"] for page in (*current, *incoming) if page["foreground"]
    }
    if any(page["page_id"] not in backgrounds for page in (*current, *incoming)):
        _fail("sticker-background-not-owned")
    if sticker_ids and not sticker_ids.issubset(
        _owned_decoration_ids(provider, "all_sticker_list")
    ):
        _fail("sticker-not-owned")
    if foreground_ids and not foreground_ids.issubset(
        _owned_decoration_ids(provider, "all_foreground_list")
    ):
        _fail("sticker-foreground-not-owned")

    # A page update replaces that page, while untouched pages retain their
    # existing order and content. Repeated page ids follow the upstream
    # upsert behavior: the final record for that page wins.
    page_map = {page["page_id"]: deepcopy(page) for page in current}
    incoming_by_page = {}
    for page in incoming:
        incoming_by_page[page["page_id"]] = deepcopy(page)
    page_map.update(incoming_by_page)
    if len(page_map) > _MAX_STICKER_PAGES:
        _fail("sticker-page-limit-invalid")

    # When a submitted page claims an asset, the last submitted page owns it.
    # Remove displaced stickers and foregrounds from all other pages, matching
    # the upstream global-uniqueness rule without changing layers otherwise.
    incoming_sticker_owner = {}
    incoming_foreground_owner = {}
    for page_id, page in incoming_by_page.items():
        if page["foreground"]:
            incoming_foreground_owner[page["foreground"]] = page_id
        for row in page["sticker_display_info"]:
            incoming_sticker_owner[row["sticker_id"]] = page_id

    for page_id, page in page_map.items():
        modified = False
        foreground = page["foreground"]
        if (foreground and foreground in incoming_foreground_owner
                and incoming_foreground_owner[foreground] != page_id):
            page["foreground"] = 0
            modified = True
        retained = []
        for row in page["sticker_display_info"]:
            owner = incoming_sticker_owner.get(row["sticker_id"])
            if owner is not None and owner != page_id:
                modified = True
                continue
            retained.append(deepcopy(row))
        if modified:
            for layer, row in enumerate(retained, start=1):
                row["layer"] = layer
            page["sticker_display_info"] = retained

    result = _normalize_sticker_layout(list(page_map.values()))
    if len(result) > _MAX_STICKER_PAGES:
        _fail("sticker-page-limit-invalid")
    for page in result:
        if len(page["sticker_display_info"]) > _MAX_STICKERS_PER_PAGE:
            _fail("sticker-list-limit-invalid")
    return result


class Projector:
    """Replay profile intents by replacing only local profile provider fields."""

    def __init__(self, values: object):
        values = values if type(values) is dict else {}
        provider = values.get(PROVIDER_COMMAND)
        self._provider = deepcopy(provider) if type(provider) is dict else None
        self._response = {"result": 0}

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", object, dict, dict]:
        validate_intent(transaction)
        if type(values) is not dict:
            _fail("projection-values-invalid")
        kind = transaction["kind"]
        request = transaction["request"]
        value_field = _ASSET_VALUE_FIELDS[kind]
        request_field = _KIND_REQUEST_FIELDS[kind]
        value = request[request_field]
        trial = deepcopy(self)
        provider = _profile_provider({PROVIDER_COMMAND: trial._provider}
                                     if trial._provider is not None else values)
        provider = deepcopy(provider)
        timestamp = transaction["timestamp"]

        if kind in _ASSET_LIST_FIELDS:
            asset_field = _ASSET_LIST_FIELDS[kind]
            if kind == "profile_tags":
                rows = _asset_rows(provider, asset_field, timestamp)
                owned_ids = {
                    row["id"] for row in rows
                    if row["lasted_time"] == 0 or row["lasted_time"] > timestamp
                }
                if any(item_id not in owned_ids for item_id in value):
                    _fail("tag-not-owned-or-expired")
            elif value != 0:
                if not _owned_asset(provider, asset_field, value, timestamp):
                    _fail(f"{asset_field.replace('_', '-')}-not-owned-or-expired")
            else:
                # A clear operation still requires a well-formed local source;
                # this prevents damaged snapshots from becoming writable.
                _asset_rows(provider, asset_field, timestamp)
        elif kind == "profile_heroes":
            if not set(value).issubset(_owned_hero_ids(values)):
                _fail("hero-not-owned")
        elif kind == "profile_sticker_layout":
            provider[value_field] = _merge_sticker_layout(provider, value)
        elif kind == "profile_sticker_show":
            backgrounds = _owned_decoration_ids(provider, "all_background_list")
            if value not in backgrounds:
                _fail("sticker-background-not-owned")

        if kind not in ("profile_sticker_layout",):
            provider[value_field] = deepcopy(value)
        trial._provider = provider
        trial._response = {"result": 0}
        own_candidate = own if shared else deepcopy(own)
        return trial, own_candidate, {}, {}

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict]:
        if (type(balances) is not dict or type(sources) is not dict
                or balances is sources):
            _fail("inventory-invalid")
        trial, _own, costs, refunds = self.preview(
            transaction, own, values, shared=True,
        )
        if costs or refunds:
            _fail("unexpected-inventory-effect")
        self._provider = trial._provider
        self._response = trial._response
        return []

    def render_into(self, values: object) -> dict:
        if type(values) is not dict:
            _fail("render-values-invalid")
        if self._provider is not None:
            current = values.get(PROVIDER_COMMAND)
            provider = (deepcopy(current) if type(current) is dict
                        else deepcopy(self._provider))
            for field in _PROFILE_PROVIDER_FIELDS:
                if field in self._provider:
                    provider[field] = deepcopy(self._provider[field])
            values[PROVIDER_COMMAND] = provider
        return values


def _seed_provider(plan: object) -> dict | None:
    seed = getattr(plan, "_seed", None)
    records = seed.get("records") if type(seed) is dict else None
    if type(records) is not list:
        return None
    for record in records:
        if (type(record) is dict and record.get("command") == PROVIDER_COMMAND
                and type(record.get("values")) is dict):
            return record["values"]
    return None


def handle_layout_rpc(connection, frame):
    """Handle one-way 32038 layout updates without synthesizing a reply."""
    if getattr(frame, "command", None) != _STICKER_LAYOUT_COMMAND:
        return None
    plan = getattr(connection, "_plan", None)
    if not getattr(plan, "_role_transactions_enabled", False):
        return None

    from v5_server.business.h07_account_snapshot import (
        MAX_SERVER_INDEX, InitializationError, SessionEvent,
    )
    from v5_server.network.codec import CodecError
    from v5_server.business.h07_settings_store import SettingsStoreError, _serialize

    connection._validate_postauth_header(frame, heartbeat=False)
    if (not 1 <= frame.index <= MAX_SERVER_INDEX
            or frame.index <= connection._last_request_index):
        connection._reject(frame.command, "invalid-owned-rpc-request-index")

    event_code = "profile_sticker_layout_rejected"
    try:
        request = plan._codec.decode("p32_pb.cs_32038", frame.body)
        if type(request) is not dict or set(request) not in (set(), {"sticker_show_info"}):
            raise ValueError("profile-sticker-layout-request-invalid")
        request.setdefault("sticker_show_info", [])
        transaction = make_transaction(
            _STICKER_LAYOUT_COMMAND, request, plan._now(),
        )
        if transaction is None:
            raise ValueError("profile-sticker-layout-request-invalid")
        # The captured client sends no pages when there is nothing to save.
        # Like the pinned upstream handler, this is a successful no-op.
        if transaction["request"]["sticker_show_info"]:
            store = getattr(plan, "_settings_store", None)
            if store is None:
                raise ValueError("profile-settings-store-unavailable")
            settings = store.snapshot()
            now = transaction["timestamp"]
            _day, _days, balances, sources = plan._daily_sign_snapshot(
                now, settings, include_role_transactions=False,
            )
            before_overlays = {}
            plan._role_projection(
                now, settings, balances, sources,
                provider_overlays=before_overlays,
                provider_commands={PROVIDER_COMMAND},
            )
            candidate = deepcopy(settings)
            candidate["role_transactions"].append(transaction)
            after_overlays = {}
            plan._role_projection(
                now, candidate, balances, sources,
                provider_overlays=after_overlays,
                provider_commands={PROVIDER_COMMAND},
            )
            seed_provider = _seed_provider(plan)
            before_provider = before_overlays.get(PROVIDER_COMMAND, seed_provider)
            after_provider = after_overlays.get(PROVIDER_COMMAND, seed_provider)
            if type(before_provider) is not dict or type(after_provider) is not dict:
                raise ValueError("profile-provider-unavailable")
            layout = after_provider.get("sticker_show_info", [])
            plan._codec.encode(
                "p32_pb.cs_32038", {"sticker_show_info": layout},
            )
            _serialize(candidate)
            if after_provider != before_provider:
                plan._save_setting(
                    "role_transaction", transaction, settings["revision"],
                )
        event_code = "profile_sticker_layout_updated"
    except (CodecError, InitializationError, SettingsStoreError, ValueError,
            TypeError, KeyError, IndexError):
        # A syntactically valid transport frame with an invalid or unowned
        # layout is an ignored one-way update. Consume its request index so the
        # client can continue using this session; the CAS path writes nothing.
        event_code = "profile_sticker_layout_rejected"

    connection._last_request_index = frame.index
    connection._last_ack = frame.server_index
    connection._events.append(
        SessionEvent("initialization", frame.command, event_code),
    )
    return ()


__all__ = [
    "NOTIFY_PROVIDER", "PLAYER_ACTION_SHA256", "PROVIDER_COMMAND", "RPC_SPECS",
    "RULES_DOCUMENT", "RULES_SHA256", "TRANSACTION_KINDS", "handle_layout_rpc",
    "UPSTREAM_PERIPHERAL_SHA256", "Projector", "allowed_targets", "make_transaction",
    "validate_intent", "validate_transaction",
]
