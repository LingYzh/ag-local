"""Persist profile edits and collectible sticker suit claims against provider 32009."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
import unicodedata

from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business import h09_profile_expiry as expiry
from v5_server.business import h09_profile_expiry_notices as expiry_notices
from v5_server.business import h09_birthday_rules as birthday_rules


PROVIDER_COMMAND = 32009
ACCOUNT_PROVIDER_COMMAND = 23009
TRANSACTION_KINDS = frozenset({
    "profile_sign", "profile_heroes", "profile_icon", "profile_frame",
    "profile_background", "profile_tags", "profile_bubble", "profile_special_view",
    "profile_lobby_settings", "profile_lobby_modules", "profile_random_display",
    "profile_sticker_layout", "profile_sticker_show", "sticker_suit_reward",
    "profile_nickname", "profile_birthday", expiry.TRANSACTION_KIND,
    expiry_notices.TRANSACTION_KIND,
})
RESULT_ONLY_RESPONSE = True
DYNAMIC_RESPONSE_COMMANDS = frozenset({23012, 32058})
NO_TASK_EFFECT = True
NOTIFY_PROVIDER = False
DEPENDENCY_PROVIDER_COMMANDS = (ACCOUNT_PROVIDER_COMMAND,)
EXTRA_PROVIDER_COMMANDS = (ACCOUNT_PROVIDER_COMMAND, 32011)
TRANSIENT_PROVIDER_UPDATES = True

UPSTREAM_PERIPHERAL_SHA256 = "801c40fde307b7c1fa4d2a52504417c36639068a2f1d5e0e48a824e1b6da0456"
PLAYER_ACTION_SHA256 = "33e0ca65184c89e41746fc9a1fd18d61fa9a753d1f5d9cdd8216e93a813f2834"
NICKNAME_UPSTREAM_RELEASE = "v5.0.5"
NICKNAME_UPSTREAM_COMMIT = "9702320e9e33bae80e06d411d55520b2bdec2584"
_UINT32_MAX = 0xFFFFFFFF
_TARGET_ID = 1
_STICKER_LAYOUT_COMMAND = 32038
_DEFAULT_STICKER_BACKGROUND = 4002
_MAX_STICKER_PAGES = 128
_MAX_STICKERS_PER_PAGE = 64
_STICKER_PAGE_FIELDS = {"page_id", "foreground", "sticker_display_info"}
_STICKER_RECORD_FIELDS = {
    "sticker_id", "location_x", "location_y", "scale", "layer", "rotate",
}
_NICKNAME_PROVIDER_UPDATE_KEY = "_local_nickname_provider_update"
_NICKNAME_MAX_LENGTH = 16
_NICKNAME_CARD_ID = 6
# StickerSuitCfg in the fixed PC build specifies one background, an optional
# foreground, and the stickers that must be owned, independent of page layout.
_SUITS = {
    30601: (4004, 0, (3038, 3039, 3040, 3041, 3042)),
    31001: (4006, 11001, (3044, 3045, 3046, 3047, 3048)),
    40001: (4007, 0, (3051, 3052, 3053, 3054, 3055)),
    40301: (4008, 0, (3057, 3058, 3059, 3060, 3061)),
    40801: (4009, 0, (3063, 3064, 3065, 3066)),
}
_SUIT_HISTORY = "admitted_suit_reaward_list"  # Spelling on the native wire.
_SUIT_REWARD = 25
_LOBBY_OPTION_LIMITS = {"pattern_id": 2, "pattern_scope": 2, "switch_frequency": 3, "entry_time": 3}
_LOBBY_MODULE_FIELDS = {"module_id", "module_location_x", "module_location_y", "module_size"}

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
    "profile_lobby_settings": "table_setting",
    "profile_lobby_modules": "table_setting_module",
}
_PROFILE_PROVIDER_FIELDS = (*_ASSET_VALUE_FIELDS.values(), _SUIT_HISTORY, "random_info")
_RANDOM_FIELDS = {
    32124: ("model", "random_model"),
    32126: ("show_hero_dressing_scene", "show_hero_dressing_scene"),
    32128: ("routine_hero_dressing_scene", "routine_hero_dressing_scene"),
    32130: ("random_list", "random_list"),
}
_RANDOM_DEFAULTS = {"random_model": 0, "show_hero_dressing_scene": 0,
                    "routine_hero_dressing_scene": 0, "random_list": []}
_RPC_KIND_FIELDS = {
    23012: ("profile_nickname", "nick", False),
    32012: ("profile_sign", "sign", False),
    32014: ("profile_heroes", "heroes", True),
    32032: ("profile_icon", "icon_id", False),
    32034: ("profile_frame", "iconframe_id", False),
    32114: ("profile_background", "id", False),
    32116: ("profile_tags", "tags", True),
    32120: ("profile_bubble", "chat_bubble", False),
    32056: ("profile_sticker_show", "page_id", False),
    32058: ("sticker_suit_reward", "reward_id_list", True),
    32068: ("profile_lobby_settings", "info", False),
    32070: ("profile_lobby_modules", "module", True),
}
_KIND_REQUEST_FIELDS = {
    kind: field for kind, field, _repeated in _RPC_KIND_FIELDS.values()
}
_KIND_REQUEST_FIELDS["profile_sticker_layout"] = "sticker_show_info"
RPC_SPECS = {
    23012: ("profile_nickname", "p23_pb.cs_23012", "p23_pb.sc_23013", {"nick"}, set()),
    32012: ("profile_sign", "p32_pb.cs_32012", "p32_pb.sc_32013", {"sign"}, set()),
    32014: ("profile_heroes", "p32_pb.cs_32014", "p32_pb.sc_32015", {"heroes"}, {"heroes"}),
    32032: ("profile_icon", "p32_pb.cs_32032", "p32_pb.sc_32033", {"icon_id"}, set()),
    32034: ("profile_frame", "p32_pb.cs_32034", "p32_pb.sc_32035", {"iconframe_id"}, set()),
    32114: ("profile_background", "p32_pb.cs_32114", "p32_pb.sc_32115", {"id"}, set()),
    32116: ("profile_tags", "p32_pb.cs_32116", "p32_pb.sc_32117", {"tags"}, {"tags"}),
    32120: ("profile_bubble", "p32_pb.cs_32120", "p32_pb.sc_32121", {"chat_bubble"}, set()),
    32056: ("profile_sticker_show", "p32_pb.cs_32056", "p32_pb.sc_32057", {"page_id"}, set()),
    32058: ("sticker_suit_reward", "p32_pb.cs_32058", "p32_pb.sc_32059", {"reward_id_list"}, {"reward_id_list"}),
    32068: ("profile_lobby_settings", "p32_pb.cs_32068", "p32_pb.sc_32069", {"info"}, set()),
    32070: ("profile_lobby_modules", "p32_pb.cs_32070", "p32_pb.sc_32071", {"module"}, {"module"}),
    12030: ("profile_birthday", "p12_pb.cs_12030", "p12_pb.sc_12031", {"month", "day"}, set()),
}

# HomeSceneViewCfg alternate views use ConditionCfg type 330000 (hero oath).
_SCENE_VIEWS = {6022: (602201, 602202, 1284), 6049: (604901, 604902, 1049),
                6057: (605701, 605702, 1095)}
RPC_SPECS[32134] = ("profile_special_view", "p32_pb.cs_32134", "p32_pb.sc_32135",
                    {"poster_background_id", "sub_poster_background"}, set())

RULES_DOCUMENT = {
    "special_views": {"scenes": _SCENE_VIEWS, "provider": 32011, "oath_provider": 14501,
                      "condition_type": 330000, "wire_directions": [0, 2]},
    "format": 1,
    "random_display": {"snapshot": 32122, "fields": _RANDOM_FIELDS, "types": ["skin", "scene"],
                       "mode": "10 * frequency + enabled", "merge": "by random_type",
                       "list_source": "owned hero skins and owned scenes"},
    "lobby_settings": {"option_limits": _LOBBY_OPTION_LIMITS, "module_ids": [1, 2, 3],
                       "module_scale": [3333, 10000], "empty_layout": "use client defaults"},
    "provider_command": PROVIDER_COMMAND,
    "sticker_suit_reward": {"pc_config": "929928895d3afb41f2395162e0436902e8e01d02ea7a090f955e4709f127dac9",
                           "required_assets": _SUITS, "item": [1, _SUIT_REWARD],
                           "history_field": _SUIT_HISTORY},
    "pinned_upstream_peripheral_sha256": UPSTREAM_PERIPHERAL_SHA256,
    "player_action_sha256": PLAYER_ACTION_SHA256,
    "schema_sha256": SCHEMA_SHA256,
    "birthday_setting": {
        "request_command": 12030,
        "response_command": 12031,
        "push_command": 12033,
        "transaction_kind": "profile_birthday",
        "request_fields": ["month", "day"],
        "rules_sha256": birthday_rules.RULES_SHA256,
        "persistence": "existing role_transactions; first/latest dates derive from accepted transaction timestamps",
        "unchanged_resend": "result 0 without appending another transaction",
        "login_projection": "p12_pb.sc_12033",
        "profile_query_projection": "p32_pb.sc_32019.birthday is a separate query field",
    },
    "rpc": {
        str(command): {
            "kind": kind,
            "request_field": field,
            "response_command": command + 1,
            "repeated": repeated,
        }
        for command, (kind, field, repeated) in _RPC_KIND_FIELDS.items()
    },
    "account_nickname": {
        "upstream_release": NICKNAME_UPSTREAM_RELEASE,
        "upstream_commit": NICKNAME_UPSTREAM_COMMIT,
        "provider_command": ACCOUNT_PROVIDER_COMMAND,
        "request_command": 23012,
        "response_command": 23013,
        "request_field": "nick",
        "response_fields": ["result", "cost_item_list", "is_changed_nick",
                             "system_change_nick_times"],
        "max_codepoints": _NICKNAME_MAX_LENGTH,
        "initial_is_changed_nick": 0,
        "initial_system_change_nick_times": 0,
        "first_two_changes_free": True,
        "later_cost": {"id": _NICKNAME_CARD_ID, "num": 1,
                        "source": "15009.currency_list"},
        "same_name_retry": "no additional cost or count change after opening-name state",
        "state_owner": "role transaction ledger; projected into existing 23009 fields",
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
    "effects": "profile selections update provider 32009; birthday settings persist in role_transactions and project into login sc_12033; no inventory, balance, source, asset, or remote-rank changes",
    "expiry_rules_sha256": expiry.RULES_SHA256,
    "expiry_notice_rules_sha256": expiry_notices.RULES_SHA256,
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


RPC_SPECS[32122] = ("profile_random_display", "p32_pb.cs_32122", "p32_pb.sc_32123",
                    {"random_info_list"}, {"random_info_list"})
for _cmd, (_field, _) in _RANDOM_FIELDS.items():
    RPC_SPECS[_cmd] = ("profile_random_display", f"p32_pb.cs_{_cmd}", f"p32_pb.sc_{_cmd + 1}",
                       {"type", _field}, {"random_list"} if _field == "random_list" else set())


def special_views(profile, oath, saved, now):
    """Derive native 32011 from owned scenes, current oaths, and saved choices."""
    prior = {row["poster_background_id"]: row for row in saved.get("sub_poster_background_list", [])}
    owned = {row["id"] for row in profile.get("poster_background_list", [])
             if row.get("obtain_time", 0) <= now and
             (row.get("lasted_time", 0) == 0 or row["lasted_time"] > now)}
    partners = {row["hero_id"] for row in oath.get("hero_oath", []) if row.get("oath") is True}
    rows = []
    for scene, (default, alternate, hero) in _SCENE_VIEWS.items():
        if scene not in owned:
            continue
        # The client indexes cameras by direction. Older projections stored the
        # HomeSceneViewCfg row ID here; retain the selected camera when reopening.
        choices = [0, 2] if hero in partners else [0]
        current = prior.get(scene, {}).get("current_sub_background", 0)
        current = {default: 0, alternate: 2}.get(current, current)
        rows.append({"poster_background_id": scene, "sub_background_list": choices,
                     "current_sub_background": current if current in choices else 0})
    rows.extend(deepcopy(row) for scene, row in prior.items() if scene not in _SCENE_VIEWS)
    return {"sub_poster_background_list": rows}


def _fail(code: str) -> None:
    raise ValueError(f"profile-{code}")


def _uint(value: object, *, positive: bool = False) -> bool:
    return (type(value) is int and (value >= 1 if positive else value >= 0)
            and value <= _UINT32_MAX)


def _validate_random_updates(rows):
    if type(rows) is not list or len(rows) > 2:
        _fail("random-display-rows")
    types = set()
    for row in rows:
        if type(row) is not dict or not _uint(row.get("random_type")):
            _fail("random-display-row")
        group = row["random_type"]
        if group not in (1, 2) or group in types:
            _fail("random-display-group")
        types.add(group)
        fields = row.keys() - {"random_type"}
        if not fields or not fields <= _RANDOM_DEFAULTS.keys():
            _fail("random-display-fields")
        for field in fields:
            value = row[field]
            if field == "random_list":
                if (type(value) is not list or any(not _uint(i, positive=True) for i in value)
                        or len(set(value)) != len(value)):
                    _fail("random-display-list")
            elif field == "random_model":
                if not _uint(value) or value not in (0, 1, 10, 11, 20, 21):
                    _fail("random-display-mode")
            elif not _uint(value) or value > 1:
                _fail("random-display-flag")


def _merge_random_display(provider, updates, values, now):
    rows = deepcopy(provider.get("random_info", []))
    for update in updates:
        group = update["random_type"]
        row = next((item for item in rows if item["random_type"] == group), None)
        if row is None:
            row = dict(_RANDOM_DEFAULTS, random_type=group)
            rows.append(row)
        # Re-saving a preference may echo old entries. Check newly selected
        # assets only, preserving imported lists when a timed asset expires.
        added = set(update.get("random_list", ())).difference(row.get("random_list", ()))
        if added and group == 1:
            skins = set()
            for hero in values.get(14009, {}).get("hero_info_list", ()):
                skins.add(hero["hero_base_info"]["id"])
                skins.update(s["skin_id"] for s in hero.get("unlocked_skin", ()))
            if not added <= skins:
                _fail("random-display-skin-not-owned")
        elif added:
            scenes = {s["id"] for s in provider.get("poster_background_list", ())
                      if not s["lasted_time"] or s["lasted_time"] > now}
            if not added <= scenes:
                _fail("random-display-scene-not-owned")
        row.update(deepcopy(update))
    return rows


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


def _validate_lobby_value(kind: str, value: object) -> None:
    if kind == "profile_lobby_settings":
        if (type(value) is not dict or value.keys() != _LOBBY_OPTION_LIMITS.keys()
                or any(not _uint(value[k]) or value[k] > maximum
                       for k, maximum in _LOBBY_OPTION_LIMITS.items())):
            _fail("lobby-option-invalid")
        return
    if type(value) is not list or len(value) not in (0, 3):
        _fail("lobby-module-snapshot-invalid")
    for row in value:
        if (type(row) is not dict or row.keys() != _LOBBY_MODULE_FIELDS
                or any(not _uint(v) for v in row.values())
                or not 3333 <= row["module_size"] <= 10000):
            _fail("lobby-module-record-invalid")
    if value and {row["module_id"] for row in value} != {1, 2, 3}:
        _fail("lobby-module-ids-invalid")


def _normalize_nickname(value: object) -> str:
    if type(value) is not str:
        _fail("nickname-invalid")
    normalized = value.strip()
    if not normalized or len(normalized) > _NICKNAME_MAX_LENGTH:
        _fail("nickname-limit-invalid")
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
    if kind == "profile_special_view":
        scene, direction = request["poster_background_id"], request["sub_poster_background"]
        if not _uint(scene, positive=True) or scene not in _SCENE_VIEWS:
            return None
        if not _uint(direction) or direction not in (0, 2):
            return None
        # Keep the durable intent in its original row-ID format across versions.
        center, side, _hero = _SCENE_VIEWS[scene]
        return kind, _TARGET_ID, {"poster_background_id": scene,
                                  "sub_poster_background": center if direction == 0 else side}
    if kind == "profile_random_display":
        if command == 32122:
            rows = request["random_info_list"]
            if type(rows) is not list or any(type(r) is not dict or not
                    {"random_type", "random_model", "show_hero_dressing_scene",
                     "routine_hero_dressing_scene"} <= r.keys() for r in rows):
                return None
            updates = [dict({"random_list": []}, **r) for r in rows]
        else:
            field, key = _RANDOM_FIELDS[command]
            updates = [{"random_type": request["type"], key: request[field]}]
        return kind, _TARGET_ID, {"updates": deepcopy(updates)}
    if kind == "profile_birthday":
        if not birthday_rules.valid_birthday(
                request.get("month"), request.get("day")):
            return None
        return kind, _TARGET_ID, {
            "month": request["month"], "day": request["day"],
        }
    field = next(iter(fields))
    try:
        if field == "reward_id_list":
            ids = request[field]
            if type(ids) is not list or any(not _uint(i) or i not in _SUITS for i in ids):
                return None
            value = list(dict.fromkeys(ids))
        elif kind in ("profile_lobby_settings", "profile_lobby_modules"):
            # make_transaction validates the complete snapshot before admission.
            value = deepcopy(request[field])
        elif field == "nick":
            value = _normalize_nickname(request[field])
        elif field == "sign":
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
    if type(transaction) is dict and transaction.get("kind") == expiry.TRANSACTION_KIND:
        expiry.validate_intent(transaction)
        return
    if type(transaction) is dict and transaction.get("kind") == expiry_notices.TRANSACTION_KIND:
        expiry_notices.validate_intent(transaction)
        return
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
    if kind == "profile_special_view":
        if type(request) is not dict or request.keys() != {"poster_background_id", "sub_poster_background"}:
            _fail("special-view-request")
        scene, view = request["poster_background_id"], request["sub_poster_background"]
        if (not _uint(scene, positive=True) or scene not in _SCENE_VIEWS
                or not _uint(view, positive=True) or view not in _SCENE_VIEWS[scene][:2]):
            _fail("special-view-id")
        return
    if kind == "profile_random_display":
        if type(request) is not dict or request.keys() != {"updates"}:
            _fail("random-display-request")
        _validate_random_updates(request["updates"])
        return
    if kind == "profile_birthday":
        if (type(request) is not dict or set(request) != {"month", "day"}
                or not birthday_rules.valid_birthday(
                    request.get("month"), request.get("day"),
                )):
            _fail("request-birthday-invalid")
        return
    request_field = _KIND_REQUEST_FIELDS[kind]
    if type(request) is not dict or set(request) != {request_field}:
        _fail("request-invalid")
    value = request[request_field]
    if kind == "sticker_suit_reward":
        if (type(value) is not list or len(value) > len(_SUITS)
                or any(not _uint(i) or i not in _SUITS for i in value)
                or len(value) != len(set(value))):
            _fail("suit-list-invalid")
    elif kind in ("profile_lobby_settings", "profile_lobby_modules"):
        _validate_lobby_value(kind, value)
    elif kind == "profile_sticker_layout":
        normalized = _normalize_sticker_layout(value)
        if normalized != value:
            _fail("request-sticker-layout-not-normalized")
    elif kind == "profile_sticker_show":
        if not _uint(value, positive=True):
            _fail("request-sticker-page-invalid")
    elif kind == "profile_nickname":
        if _normalize_nickname(value) != value:
            _fail("request-nickname-not-normalized")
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
        for kind in TRANSACTION_KINDS:
            if kind != "profile_nickname":
                targets[kind] = {_TARGET_ID}
        if type(values.get(ACCOUNT_PROVIDER_COMMAND)) is dict:
            targets["profile_nickname"] = {_TARGET_ID}
    return targets


def _nickname_card_source(values: object, sources: object) -> int:
    if type(values) is not dict or type(sources) is not dict:
        _fail("nickname-inventory-invalid")
    source = sources.get(_NICKNAME_CARD_ID)
    if source != 15009:
        _fail("nickname-card-source-unavailable")
    field = "currency_list"
    provider = values.get(source)
    rows = provider.get(field) if type(provider) is dict else None
    if type(rows) is not list or sum(
        1 for row in rows if type(row) is dict and row.get("id") == _NICKNAME_CARD_ID
    ) != 1:
        _fail("nickname-card-provider-row-unavailable")
    return source


def _nickname_state(provider: object) -> tuple[int, int]:
    if type(provider) is not dict or type(provider.get("nick")) is not str:
        _fail("nickname-provider-invalid")
    changed = provider.get("is_changed_nick", 0)
    remaining = provider.get("system_change_nick_times", 0)
    if not _uint(changed) or not _uint(remaining):
        _fail("nickname-state-invalid")
    return changed, remaining


def failure_response(command: int, request: dict, result: int) -> dict:
    if command == 23012:
        return {
            "result": result,
            "cost_item_list": [],
            "is_changed_nick": 0,
            "system_change_nick_times": 0,
        }
    return {"result": result}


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


def pending_suits(provider, ids):
    if type(provider) is not dict:
        _fail("provider-unavailable")
    history = provider.get(_SUIT_HISTORY, [])
    if type(history) is not list or any(not _uint(i, positive=True) for i in history):
        _fail("suit-history-invalid")
    claimed = set(history)
    return [sid for sid in ids if sid not in claimed]


def suit_rewards(ids):
    return [{"id": 1, "num": _SUIT_REWARD * len(ids)}] if ids else []


def include_fresh_sticker_background(provider: dict) -> None:
    """Include the built-in page on a detached generated-account provider."""
    field = "all_background_list"
    backgrounds = provider.get(field, [])
    if type(backgrounds) is list and _DEFAULT_STICKER_BACKGROUND not in backgrounds:
        provider[field] = [*backgrounds, _DEFAULT_STICKER_BACKGROUND]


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

    @property
    def _provider_updates(self) -> dict[int, dict]:
        pending = (self._provider.get(_NICKNAME_PROVIDER_UPDATE_KEY)
                   if type(self._provider) is dict else None)
        updates = {ACCOUNT_PROVIDER_COMMAND: deepcopy(pending)} if type(pending) is dict else {}
        if self._provider is not None and "_local_scene_view_update" in self._provider:
            updates[32011] = deepcopy(self._provider["_local_scene_view_update"])
        return updates

    def discard_provider_updates(self) -> None:
        if type(self._provider) is dict:
            self._provider.pop(_NICKNAME_PROVIDER_UPDATE_KEY, None)
            self._provider.pop("_local_scene_view_update", None)

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", object, dict, dict]:
        if type(transaction) is dict and transaction.get("kind") == expiry.TRANSACTION_KIND:
            return expiry.preview(self, transaction, own, values, shared=shared)
        if type(transaction) is dict and transaction.get("kind") == expiry_notices.TRANSACTION_KIND:
            return expiry_notices.preview(self, transaction, own, values, shared=shared)
        validate_intent(transaction)
        if type(values) is not dict:
            _fail("projection-values-invalid")
        kind = transaction["kind"]
        request = transaction["request"]
        if kind == "sticker_suit_reward":
            # Other role transactions can acquire decorations after login.
            # Use their projected lists and overlay only prior private edits.
            provider = self.render_into({PROVIDER_COMMAND: _profile_provider(values)})[PROVIDER_COMMAND]
            ids = request["reward_id_list"]
            if not ids or pending_suits(provider, ids) != ids:
                _fail("suit-already-claimed")
            backgrounds = _owned_decoration_ids(provider, "all_background_list")
            stickers = _owned_decoration_ids(provider, "all_sticker_list")
            for sid in ids:
                bg, fg, members = _SUITS[sid]
                if (bg not in backgrounds or not stickers.issuperset(members)
                        or (fg and fg not in _owned_decoration_ids(provider, "all_foreground_list"))):
                    _fail("suit-incomplete")
            trial = deepcopy(self)
            trial._provider = dict(provider)
            trial._provider[_SUIT_HISTORY] = [*provider.get(_SUIT_HISTORY, []), *ids]
            trial._response = {"result": 0, "reward_list": suit_rewards(ids)}
            return trial, own if shared else deepcopy(own), {}, {}
        if kind == "profile_birthday":
            trial = deepcopy(self)
            trial._response = {"result": 0}
            own_candidate = own if shared else deepcopy(own)
            return trial, own_candidate, {}, {}
        if kind == "profile_nickname":
            profile_provider = _profile_provider(
                {PROVIDER_COMMAND: self._provider} if self._provider is not None else values,
            )
            account_provider = values.get(ACCOUNT_PROVIDER_COMMAND)
            changed, remaining = _nickname_state(account_provider)
            nick = request["nick"]
            costs: dict[int, int] = {}
            if changed == 0 or nick != account_provider["nick"]:
                if changed < 2:
                    changed += 1
                elif remaining:
                    remaining -= 1
                else:
                    costs[_NICKNAME_CARD_ID] = 1
                updated_account = deepcopy(account_provider)
                updated_account.update({
                    "nick": nick,
                    "is_changed_nick": changed,
                    "system_change_nick_times": remaining,
                })
                trial = deepcopy(self)
                trial._provider = deepcopy(profile_provider)
                trial._provider[_NICKNAME_PROVIDER_UPDATE_KEY] = updated_account
            else:
                trial = deepcopy(self)
            trial._response = {
                "result": 0,
                "cost_item_list": ([{"id": _NICKNAME_CARD_ID, "num": 1}]
                                    if costs else []),
                "is_changed_nick": changed,
                "system_change_nick_times": remaining,
            }
            own_candidate = own if shared else deepcopy(own)
            return trial, own_candidate, costs, {}

        if kind == "profile_special_view":
            profile = self.render_into({PROVIDER_COMMAND: _profile_provider(values)})[PROVIDER_COMMAND]
            saved = special_views(profile, values.get(14501, {}), values.get(32011, {}),
                                  transaction["timestamp"])
            scene = request["poster_background_id"]
            view = 0 if request["sub_poster_background"] == _SCENE_VIEWS[scene][0] else 2
            row = next((row for row in saved["sub_poster_background_list"]
                        if row["poster_background_id"] == scene), None)
            if row is None or view not in row["sub_background_list"]:
                _fail("special-view-locked")
            row["current_sub_background"] = view
            trial = deepcopy(self)
            trial._provider = dict(profile, _local_scene_view_update=saved)
            trial._response = {"result": 0}
            return trial, own if shared else deepcopy(own), {}, {}

        if kind == "profile_random_display":
            trial = deepcopy(self)
            provider = trial.render_into({PROVIDER_COMMAND: _profile_provider(values)})[PROVIDER_COMMAND]
            if request["updates"]:
                provider["random_info"] = _merge_random_display(provider, request["updates"], values,
                                                               transaction["timestamp"])
            trial._provider = provider
            trial._response = {"result": 0}
            return trial, own if shared else deepcopy(own), {}, {}

        value_field = _ASSET_VALUE_FIELDS[kind]
        request_field = _KIND_REQUEST_FIELDS[kind]
        value = request[request_field]
        trial = deepcopy(self)
        provider = _profile_provider({PROVIDER_COMMAND: trial._provider}
                                     if trial._provider is not None else values)
        provider = deepcopy(provider)
        if (kind in ("profile_sticker_layout", "profile_sticker_show")
                and values.get(0) == {'fresh_policy_version': 10}):
            include_fresh_sticker_background(provider)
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
        if refunds or (costs and transaction.get("kind") != "profile_nickname"):
            _fail("unexpected-inventory-effect")
        if transaction["kind"] == "sticker_suit_reward":
            from .h08_configured_shop import _apply_wallet_delta
            rewards = trial._response["reward_list"]
            updated, routes = _apply_wallet_delta(balances, sources, {}, {1: rewards[0]["num"]}, {1: 15009}, values)
            if updated[1] > 0x7fffffff:
                _fail("suit-currency-beyond-login-int32")
            self._provider, self._response = trial._provider, trial._response
            balances.clear()
            balances.update(updated)
            sources.clear()
            sources.update(routes)
            return deepcopy(rewards)
        candidate_balances = deepcopy(balances)
        for item_id, amount in costs.items():
            if (item_id != _NICKNAME_CARD_ID or amount != 1
                    or _nickname_card_source(values, sources) != sources[item_id]):
                _fail("nickname-card-source-conflict")
            current = candidate_balances.get(item_id)
            if not _uint(current) or current < amount:
                _fail("nickname-card-insufficient")
            candidate_balances[item_id] = current - amount
        self._provider = trial._provider
        self._response = trial._response
        if costs:
            balances.clear()
            balances.update(candidate_balances)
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


def birthday_state(seed_value: object, transactions: object) -> dict:
    """Read yearless birthday and first/latest setting dates from role history."""
    return birthday_rules.birthday_setting_state(seed_value, transactions)


def birthday_state_from_store(seed_value: object, store: object) -> dict:
    """Read the birthday baseline and indexed first/latest setting facts."""
    if store is None:
        raise ValueError("birthday-index-unavailable")

    try:
        first_rows = store.query_facts(
            "role", kind="profile_birthday", limit=1,
        )
        latest_rows = store.query_latest_facts(
            "role", kinds=["profile_birthday"], limit=1,
        )
    except RuntimeError:
        raise ValueError("birthday-index-unavailable") from None

    def row_transaction(rows):
        if type(rows) is not list or len(rows) > 1:
            raise ValueError("birthday-index-invalid")
        if not rows:
            return None
        row = rows[0]
        if (type(row) is not tuple or len(row) != 2
                or type(row[0]) is not int or row[0] <= 0):
            raise ValueError("birthday-index-invalid")
        return row[1]

    return birthday_rules.birthday_setting_state_from_bounds(
        seed_value, row_transaction(first_rows), row_transaction(latest_rows),
    )


def birthday_state_for_settings(seed_value: object, settings: object,
                                runtime: object = None) -> dict:
    """Use SQLite indexes for persistent roles, with list-only legacy fallback."""
    if runtime is not None:
        return birthday_state_from_store(seed_value, getattr(runtime, "store", None))
    if type(settings) is not dict:
        raise ValueError("birthday-settings-invalid")
    transactions = settings.get("role_transactions", [])
    if type(transactions) not in (list, tuple):
        raise ValueError("birthday-index-unavailable")
    return birthday_state(seed_value, transactions)


def handle_birthday_rpc(connection, frame):
    """Persist birthday settings through the existing replayable role ledger."""
    if getattr(frame, "command", None) != 12030:
        return None
    plan = getattr(connection, "_plan", None)
    if (not getattr(plan, "_role_transactions_enabled", False)
            or getattr(plan, "_settings_store", None) is None):
        return None
    from v5_server.business.h07_account_snapshot import InitializationError
    from v5_server.business.h07_settings_store import SettingsStoreError
    from v5_server.network.codec import CodecError

    request = connection._decode_owned_rpc(
        frame, "p12_pb.cs_12030", "birthday-setting-payload-invalid",
        {"month", "day"},
    )
    try:
        transaction = make_transaction(frame.command, request, plan._now())
        if transaction is None:
            return connection._encode_owned_rpc_reply(
                frame, 12031, "p12_pb.sc_12031", "birthday_setting_rejected",
                response_values={"result": 2},
            )
        settings = plan._settings_store.snapshot()
        records = getattr(plan, "_provider_records", plan._seed["records"])
        seed_birthday = next((row["values"] for row in records
                              if row["command"] == 12033),
                             {"month": 0, "day": 0})
        seed_profile = next((row["values"] for row in records
                             if row["command"] == PROVIDER_COMMAND), None)
        if type(seed_profile) is not dict:
            raise ValueError("birthday-profile-provider-unavailable")
        current = birthday_state_for_settings(
            seed_birthday, settings, getattr(plan, "_sqlite_runtime", None),
        )
        if (current["month"], current["day"]) == (
                request["month"], request["day"]):
            reply = connection._encode_owned_rpc_reply(
                frame, 12031, "p12_pb.sc_12031", "birthday_setting_unchanged",
                response_values={"result": 0},
            )
        else:
            reply = connection._encode_owned_rpc_reply(
                frame, 12031, "p12_pb.sc_12031", "birthday_setting_updated",
                setting=("role_transaction", (transaction, settings["revision"])),
                response_values={"result": 0},
            )
            set_on = birthday_rules.local_date_from_timestamp(transaction["timestamp"])
            current = {**current, "month": request["month"], "day": request["day"],
                       "first_set_on": current["first_set_on"] or set_on, "latest_set_on": set_on}
        token = getattr(plan._settings_store, "_request_token", None)
        if token is not None:
            token["birthday_for_delivery"] = current
        return reply
    except InitializationError as error:
        if error.code not in (
                "settings-store-role-revision-conflict",
                "settings-store-role-ledger-limit"):
            return connection._encode_owned_rpc_reply(
                frame, 12031, "p12_pb.sc_12031", "birthday_setting_rejected",
                response_values={"result": 2},
            )
        return connection._encode_owned_rpc_reply(
            frame, 12031, "p12_pb.sc_12031", "birthday_setting_rejected",
            response_values={"result": 2},
        )
    except (CodecError, SettingsStoreError, ValueError, TypeError,
            KeyError, IndexError):
        return connection._encode_owned_rpc_reply(
            frame, 12031, "p12_pb.sc_12031", "birthday_setting_rejected",
            response_values={"result": 2},
        )


def handle_expiry_notice_rpc(connection, frame):
    """Confirm one category using the same entitlement time as the login notice."""
    command = frame.command
    request_message, response_message, _, _ = expiry_notices.RPC_SPECS[command]
    request = connection._decode_owned_rpc(
        frame, request_message, "profile-expiry-notice-payload-invalid",
        expiry_notices.REQUEST_FIELDS[command])
    plan = connection._plan
    now = plan._now()
    store = plan._settings_store
    settings = store.snapshot()
    overlays = {}
    _, _, balances, sources = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False)
    plan._role_projection(now, settings, balances, sources,
                          provider_overlays=overlays, provider_commands={PROVIDER_COMMAND})
    provider = overlays.get(PROVIDER_COMMAND)
    if provider is None:
        provider = _seed_provider(plan)
    transaction = expiry_notices.make_ack_transaction(command, request, provider or {}, now, store)
    setting = ("role_transaction", (transaction, settings["revision"])) if transaction else None
    return connection._encode_owned_rpc_reply(
        frame, command + 1, response_message, "profile_expiry_notice_confirmed",
        setting=setting, response_values={"result": 0})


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
    "RULES_DOCUMENT", "RULES_SHA256", "TRANSACTION_KINDS", "handle_expiry_notice_rpc",
    "handle_layout_rpc",
    "UPSTREAM_PERIPHERAL_SHA256", "Projector", "allowed_targets", "birthday_state",
    "birthday_state_for_settings", "birthday_state_from_store",
    "handle_birthday_rpc", "make_transaction",
    "validate_intent", "validate_transaction",
]
