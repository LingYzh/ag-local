"""Bounded local persistence for dorm layouts and 58003 dorm templates.

58010 can change only placement coordinates and quarter-turn rotations; the
template RPCs can change only the provider's template list. Room ownership,
furniture multiplicities, suit metadata and unrelated dorm fields are carried
forward from their existing providers.
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json


PROVIDER_COMMAND = 58003
DEPENDENCY_PROVIDER_COMMANDS = (58001,)
EXTRA_PROVIDER_COMMANDS = ()
REPLAY_KEY = (58003, "dorm_layout")
TRANSACTION_KINDS = frozenset({"dorm_layout_save", "dorm_template_mutation"})
NO_TASK_EFFECT = True
RESULT_ONLY_RESPONSE = True
NOTIFY_PROVIDER = False
RENDER_LAST = True

_COMMAND = 58010
_REQUEST_MESSAGE = "p58_pb.cs_58010"
_RESPONSE_MESSAGE = "p58_pb.sc_58011"
_UINT32_MAX = 0xFFFFFFFF
_INT32_MIN = -(1 << 31)
_INT32_MAX = (1 << 31) - 1
_GROUP_TYPES = frozenset({1, 2, 3, 4, 5})
_ROTATIONS = frozenset({0, 90000, 180000, 270000})
_LAYOUT_FIELDS = frozenset({"temp_id", "furniture_pos_list"})
_GROUP_FIELDS = frozenset({"type", "default_suit_id", "furniture_pos"})
_PLACEMENT_FIELDS = frozenset({"furniture_id", "x", "y", "rotation"})
_REQUEST_FIELDS = frozenset({"architecture_id", "furniture_layout"})
_REQUEST_OPTIONAL_FIELDS = frozenset({"picture_link"})
_TEMPLATE_SAVE, _TEMPLATE_RENAME, _TEMPLATE_DELETE = 58040, 58142, 58144
_TEMPLATE_TYPE = frozenset({2, 3})
_TEMPLATE_IDS = 40
_TEMPLATE_POSITIONS = 20
_TEMPLATE_RECORD_FIELDS = frozenset({"id", "type", "name", "furniture_pos_list", "pos"})

RPC_SPECS = {
    _COMMAND: (
        "dorm_layout_save", _REQUEST_MESSAGE, _RESPONSE_MESSAGE,
        set(_REQUEST_FIELDS | _REQUEST_OPTIONAL_FIELDS), set(),
    ),
    _TEMPLATE_SAVE: (
        "dorm_template_mutation", "p58_pb.cs_58040", "p58_pb.sc_58041",
        {"id", "type", "name", "architecture_id", "furniture_pos_list", "pos", "host_info"},
        {"furniture_pos_list"},
    ),
    _TEMPLATE_RENAME: (
        "dorm_template_mutation", "p58_pb.cs_58142", "p58_pb.sc_58143",
        {"id", "name"}, set(),
    ),
    _TEMPLATE_DELETE: (
        "dorm_template_mutation", "p58_pb.cs_58144", "p58_pb.sc_58145",
        {"id"}, set(),
    ),
}

RULES_DOCUMENT = {
    "format": 1,
    "scope": (
        "58010 saves one complete existing owned room layout. Preserve each "
        "room/type furniture_id multiset, default_suit_id and temp_id; allow "
        "only x/y signed int32 and rotation 0/90000/180000/270000 to change. "
        "No inventory, furniture count, cross-room transfer, suit, special "
        "metadata, picture link or task mutation."
    ),
    "normalization": (
        "Ignore group and placement order. Omitted and explicit empty "
        "type 1-5 groups with default_suit_id 0 are equivalent."
    ),
    "room_eligibility": (
        "architecture_id must join a room id in both current 58001.dorm "
        "and enriched 58003.dorms; the complete current placement multiset "
        "must be backed by 58001.furnitures[].num."
    ),
    "picture_link": (
        "Optional request field may be absent or empty. The plan factory also "
        "accepts a URL backed by the current save's verified local image store, "
        "after a real signed SDK upload. Normalize away the transient URL; "
        "never accept a remote object or persist remote URLs."
    ),
    "effects": {
        "provider": "58003.dorms[architecture_id].layout or 58003.template only",
        "own_account": "unchanged",
        "inventory": "58001.furnitures unchanged",
        "tasks": "unchanged",
        "timers": "none",
        "notifications": "none",
        "response": "58011/58041/58143/58145 {result:uint32} only",
    },
    "wire": {
        "cs_58010": [
            "architecture_id:uint32 required",
            "furniture_layout:layout_net_rec required",
            "picture_link:string optional",
        ],
        "layout_net_rec": ["temp_id:uint32", "furniture_pos_list repeated"],
        "furniture_pos_list_net_rec": [
            "type:uint32", "furniture_pos repeated", "default_suit_id:uint32",
        ],
        "furniture_pos_net_rec": [
            "furniture_id:uint32", "x:int32", "y:int32", "rotation:int32",
        ],
        "sc_58011": ["result:uint32 required"],
    },
    "template_rules": {
        "commands": {"58040": "save", "58142": "rename", "58144": "delete"},
        "source": "58003.template; room ownership and room data joined through 58001.dorm and 58003.dorms",
        "explicit_layout": "architecture_id=0 uses supplied furniture_pos_list",
        "room_copy": "nonzero architecture_id copies that current owned room layout",
        "types": [2, 3], "id_range": [1, 40], "position_range": [1, 20],
        "rename": "fixed PC GameDisplayCfg.dorm_mould_name_max=16; the client validates names before the callback",
        "host": "host_info accepted without sharing another account's data",
    },
    "source_sha256": {
        "bundle": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
        "schema": "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0",
        "DormAction_lua": "3b0fc610dcb033ac01a77a1f5359fa3b54bba36335d686d18e9e511eb0cb3f51",
        "navigation_catalog": "d214b69b7b9b93ee2663f6f8a1ef2f6fe85a5de0644354a09f5abdeb3a8af01b",
    },
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _fail(code: str) -> None:
    raise ValueError(f"dorm-layout-{code}")


def _uint(value: object, *, positive: bool = False) -> bool:
    return (type(value) is int and (value >= 1 if positive else value >= 0)
            and value <= _UINT32_MAX)


def _int32(value: object) -> bool:
    return type(value) is int and _INT32_MIN <= value <= _INT32_MAX


def _repeated(record: object, field: str, error: str) -> list:
    if type(record) is not dict:
        _fail(error)
    value = record.get(field, [])
    if type(value) is not list:
        _fail(error)
    return value


def _canonical_layout(layout: object) -> dict:
    if (type(layout) is not dict or not _LAYOUT_FIELDS.issuperset(layout)
            or "temp_id" not in layout):
        _fail("layout-shape-invalid")
    temp_id = layout.get("temp_id")
    if not _uint(temp_id):
        _fail("layout-temp-id-invalid")

    groups: dict[int, dict] = {}
    for group in _repeated(layout, "furniture_pos_list", "layout-groups-invalid"):
        if (type(group) is not dict
                or not {"type", "default_suit_id"}.issubset(group)
                or not _GROUP_FIELDS.issuperset(group)):
            _fail("layout-group-shape-invalid")
        group_type = group.get("type")
        suit_id = group.get("default_suit_id")
        if (type(group_type) is not int or group_type not in _GROUP_TYPES
                or not _uint(suit_id)
                or group_type in groups):
            _fail("layout-group-value-invalid")

        placements = []
        for placement in _repeated(group, "furniture_pos", "layout-placements-invalid"):
            if type(placement) is not dict or set(placement) != _PLACEMENT_FIELDS:
                _fail("layout-placement-shape-invalid")
            furniture_id = placement.get("furniture_id")
            x, y, rotation = placement.get("x"), placement.get("y"), placement.get("rotation")
            if not _uint(furniture_id, positive=True):
                _fail("layout-furniture-id-invalid")
            if not _int32(x) or not _int32(y):
                _fail("layout-coordinate-invalid")
            if type(rotation) is not int or rotation not in _ROTATIONS:
                _fail("layout-rotation-invalid")
            placements.append({
                "furniture_id": furniture_id,
                "x": x,
                "y": y,
                "rotation": rotation,
            })
        placements.sort(key=lambda row: (
            row["furniture_id"], row["x"], row["y"], row["rotation"],
        ))
        # Repeated empty groups are protobuf-equivalent to omission when their
        # suit id is the observed default value zero.
        if placements or suit_id != 0:
            groups[group_type] = {
                "type": group_type,
                "default_suit_id": suit_id,
                "furniture_pos": placements,
            }
        else:
            groups[group_type] = {
                "type": group_type,
                "default_suit_id": suit_id,
                "furniture_pos": [],
            }

    return {
        "temp_id": temp_id,
        "furniture_pos_list": [
            groups[group_type] for group_type in sorted(groups)
            if groups[group_type]["furniture_pos"]
            or groups[group_type]["default_suit_id"] != 0
        ],
    }


def _group_map(layout: dict) -> dict[int, dict]:
    return {
        group["type"]: group
        for group in layout["furniture_pos_list"]
    }


def _layout_counts(layout: dict) -> dict[int, Counter]:
    return {
        group["type"]: Counter(
            placement["furniture_id"] for placement in group["furniture_pos"]
        )
        for group in layout["furniture_pos_list"]
    }


def _validate_layout_change(candidate: object, current: object) -> dict:
    normalized = _canonical_layout(candidate)
    baseline = _canonical_layout(current)
    if normalized["temp_id"] != baseline["temp_id"]:
        _fail("layout-temp-id-change")

    candidate_groups, current_groups = _group_map(normalized), _group_map(baseline)
    candidate_counts, current_counts = (
        _layout_counts(normalized), _layout_counts(baseline),
    )
    for group_type in _GROUP_TYPES:
        candidate_group = candidate_groups.get(group_type)
        current_group = current_groups.get(group_type)
        candidate_suit = (candidate_group or {}).get("default_suit_id", 0)
        current_suit = (current_group or {}).get("default_suit_id", 0)
        if candidate_suit != current_suit:
            _fail("layout-default-suit-change")
        if (candidate_counts.get(group_type, Counter())
                != current_counts.get(group_type, Counter())):
            _fail("layout-furniture-multiset-change")
    return normalized


def _id_map(rows: object, field: str, error: str) -> dict[int, dict]:
    if type(rows) is not list:
        _fail(error)
    result = {}
    for row in rows:
        if type(row) is not dict:
            _fail(error)
        row_id = row.get(field)
        if not _uint(row_id, positive=True) or row_id in result:
            _fail(error)
        result[row_id] = row
    return result


def _room_maps(values: object, *, allow_empty=False) -> tuple[dict[int, dict], dict[int, dict]]:
    if type(values) is not dict:
        _fail("providers-invalid")
    home = values.get(58001)
    details = values.get(PROVIDER_COMMAND)
    if type(home) is not dict or type(details) is not dict:
        _fail("providers-unavailable")

    home_rooms = _id_map(_repeated(home, "dorm", "home-rooms-invalid"),
                         "id", "home-rooms-invalid")
    rich_rooms = _id_map(_repeated(details, "dorms", "rich-rooms-invalid"),
                         "id", "rich-rooms-invalid")
    if (not home_rooms and not allow_empty) or set(home_rooms) != set(rich_rooms):
        _fail("room-join-invalid")

    inventory_rows = _repeated(home, "furnitures", "inventory-invalid")
    inventory = {}
    for row in inventory_rows:
        if (type(row) is not dict
                or not _uint(row.get("furniture_id"), positive=True)
                or not _uint(row.get("num"))
                or row["furniture_id"] in inventory):
            _fail("inventory-invalid")
        inventory[row["furniture_id"]] = row["num"]

    used = Counter()
    for room_id, room in rich_rooms.items():
        layout = _canonical_layout(room.get("layout"))
        for group in layout["furniture_pos_list"]:
            used.update(
                placement["furniture_id"] for placement in group["furniture_pos"]
            )
    if any(count > inventory.get(furniture_id, 0)
           for furniture_id, count in used.items()):
        _fail("layout-exceeds-inventory")
    return home_rooms, rich_rooms


def _request_values(request: object) -> tuple[int, dict] | None:
    if type(request) is not dict:
        return None
    fields = set(request)
    if (not _REQUEST_FIELDS.issubset(fields)
            or not fields.issubset(_REQUEST_FIELDS | _REQUEST_OPTIONAL_FIELDS)):
        return None
    if "picture_link" in request:
        link = request["picture_link"]
        if type(link) is not str or link != "":
            return None
    architecture_id = request.get("architecture_id")
    if not _uint(architecture_id, positive=True):
        return None
    try:
        layout = _canonical_layout(request.get("furniture_layout"))
    except ValueError:
        return None
    return architecture_id, layout


def _template_records(rows: object) -> list[dict]:
    if type(rows) is not list:
        _fail("template-provider-invalid")
    if len(rows) > _TEMPLATE_IDS:
        _fail("template-count-invalid")
    rows = [dict(row) if type(row) is dict else row for row in rows]
    ids, slots = set(), set()
    for row in rows:
        if (type(row) is not dict or not (set(row) == _TEMPLATE_RECORD_FIELDS
                                          or set(row) == _TEMPLATE_RECORD_FIELDS - {"furniture_pos_list"})
                or not _uint(row.get("id"), positive=True)
                or row["id"] > _TEMPLATE_IDS
                or type(row.get("type")) is not int or row["type"] not in _TEMPLATE_TYPE
                or type(row.get("name")) is not str or not _uint(row.get("pos"), positive=True)
                or row["pos"] > _TEMPLATE_POSITIONS
                or ("furniture_pos_list" in row and type(row["furniture_pos_list"]) is not list)):
            _fail("template-record-invalid")
        row.setdefault("furniture_pos_list", [])
        slot = (row["type"], row["pos"])
        if row["id"] in ids or slot in slots:
            _fail("template-duplicate-invalid")
        ids.add(row["id"])
        slots.add(slot)
        _canonical_layout({"temp_id": 0, "furniture_pos_list": row["furniture_pos_list"]})
    return rows


def _template_payload(command, request):
    """Normalize the one operation kept in the journal, including its room or supplied layout."""
    if type(request) is not dict or not _uint(request.get("id"), positive=True) or request["id"] > _TEMPLATE_IDS:
        _fail("template-id-invalid")
    payload = dict(request)
    if command == _TEMPLATE_SAVE:
        payload.pop("host_info", None)
        payload.setdefault("furniture_pos_list", [])
        if (set(payload) != {"id", "type", "pos", "name", "architecture_id", "furniture_pos_list"}
                or type(payload["type"]) is not int or payload["type"] not in _TEMPLATE_TYPE
                or not _uint(payload["pos"], positive=True) or payload["pos"] > _TEMPLATE_POSITIONS
                or not _uint(payload["architecture_id"])):
            _fail("template-save-invalid")
        groups = _canonical_layout({"temp_id": 0, "furniture_pos_list": payload["furniture_pos_list"]})
        payload["furniture_pos_list"] = groups["furniture_pos_list"] if payload["architecture_id"] == 0 else []
    elif command == _TEMPLATE_RENAME:
        if set(payload) != {"id", "name"}:
            _fail("template-rename-invalid")
    elif command != _TEMPLATE_DELETE or set(payload) != {"id"}:
        _fail("template-delete-invalid")
    if command != _TEMPLATE_DELETE and (type(payload["name"]) is not str or not payload["name"]):
        _fail("template-name-invalid")
    return payload


def _updated_templates(command, request, values):
    records = _template_records(_repeated(values[PROVIDER_COMMAND], "template", "templates-invalid"))
    ident = request["id"]
    position = next((i for i, row in enumerate(records) if row["id"] == ident), None)
    if command != _TEMPLATE_SAVE:
        if position is None:
            _fail("template-not-found")
        if command == _TEMPLATE_DELETE:
            records.pop(position)
        else:
            records[position] = dict(records[position], name=request["name"])
        return records

    slot = (request["type"], request["pos"])
    if position is not None and (records[position]["type"], records[position]["pos"]) != slot:
        _fail("template-slot-changed")
    if any(row["id"] != ident and (row["type"], row["pos"]) == slot for row in records):
        _fail("template-slot-occupied")
    room_id = request["architecture_id"]
    if room_id:
        _home, rooms = _room_maps(values)
        if room_id not in rooms:
            _fail("room-not-owned")
        groups = _canonical_layout(rooms[room_id]["layout"])["furniture_pos_list"]
    else:
        groups = request["furniture_pos_list"]
        inventory = {row["furniture_id"]: row["num"] for row in values[58001].get("furnitures", [])}
        needed = Counter(row["furniture_id"] for group in groups for row in group["furniture_pos"])
        if any(count > inventory.get(item, 0) for item, count in needed.items()):
            _fail("template-exceeds-inventory")
    row = {"id": ident, "type": slot[0], "pos": slot[1], "name": request["name"],
           "furniture_pos_list": deepcopy(groups)}
    if position is None:
        records.append(row)
    else:
        records[position] = row
    return records


def make_transaction(command: object, request: object, now: object) -> dict | None:
    if command in (_TEMPLATE_SAVE, _TEMPLATE_RENAME, _TEMPLATE_DELETE) and _uint(now, positive=True):
        try:
            payload = _template_payload(command, request)
        except ValueError:
            return None
        return {"kind": "dorm_template_mutation", "target_id": payload["id"], "items": [],
                "timestamp": now, "request": {"command": command, "payload": payload}}
    if type(command) is not int or command != _COMMAND or not _uint(now, positive=True):
        return None
    parsed = _request_values(request)
    if parsed is None:
        return None
    architecture_id, layout = parsed
    return {
        "kind": "dorm_layout_save",
        "target_id": architecture_id,
        "items": [],
        "timestamp": now,
        "request": {
            "architecture_id": architecture_id,
            "furniture_layout": layout,
        },
    }


def make_transaction_from_seed(command: object, request: object, now: object,
                               values: object) -> dict | None:
    transaction = make_transaction(command, request, now)
    if transaction is None:
        return None
    try:
        Projector(values).preview(transaction, None, values)
    except ValueError:
        return None
    return transaction


def make_transaction_for_plan(command, request, now, plan, settings):
    """Accept the SDK callback only after its actual local object is present."""
    if type(request) is not dict:
        return None
    if command in (_TEMPLATE_SAVE, _TEMPLATE_RENAME, _TEMPLATE_DELETE):
        # Historical events already accepted by the previous service remain replayable.
        if command == _TEMPLATE_RENAME and isinstance(request.get("name"), str) and len(request["name"]) > 16:
            return None
        return make_transaction(command, request, now)
    local_request = request
    link = request.get("picture_link", "")
    if link:
        store = getattr(plan, "_sdk_images", None)
        if store is None or not store.validate_picture_link(link):
            return None
        local_request = dict(request, picture_link="")
    transaction = make_transaction(command, local_request, now)
    if transaction is None:
        return None
    from v5_server.business.h07_gear_rpc import _seed_values
    _day, _days, balances, sources = plan._daily_sign_snapshot(now, settings, include_role_transactions=False)
    overlays = {}
    own, _balances, _sources, _rewards = plan._role_projection(
        now, settings, balances, sources, provider_overlays=overlays, provider_commands={58001,58003})
    values = dict(_seed_values(plan)); values.update(overlays); values[14009] = own
    try:
        Projector(values).preview(transaction, own, values)
    except ValueError:
        return None
    return transaction


def validate_intent(transaction: object) -> None:
    required = {"kind", "target_id", "items", "timestamp", "request"}
    if (type(transaction) is not dict or set(transaction) != required
            or transaction.get("kind") not in TRANSACTION_KINDS
            or not _uint(transaction.get("target_id"), positive=True)
            or type(transaction.get("items")) is not list
            or transaction["items"] != []
            or not _uint(transaction.get("timestamp"), positive=True)):
        _fail("intent-invalid")
    request = transaction.get("request")
    if transaction["kind"] == "dorm_template_mutation":
        if type(request) is not dict or set(request) != {"command", "payload"}:
            _fail("intent-invalid")
        payload = _template_payload(request["command"], request["payload"])
        if payload != request["payload"] or transaction["target_id"] != payload["id"]:
            _fail("intent-invalid")
        return
    if type(request) is not dict or set(request) != _REQUEST_FIELDS:
        _fail("intent-invalid")
    architecture_id = request.get("architecture_id")
    if (not _uint(architecture_id, positive=True)
            or architecture_id != transaction["target_id"]):
        _fail("intent-invalid")
    try:
        _canonical_layout(request.get("furniture_layout"))
    except ValueError:
        _fail("intent-invalid")


validate_transaction = validate_intent


def allowed_targets(values: object) -> dict[str, set[int]]:
    result: set[int] = set()
    valid_rooms = False
    try:
        home_rooms, _rich_rooms = _room_maps(values)
        result = set(home_rooms)
        valid_rooms = True
    except ValueError:
        pass
    if valid_rooms or (type(values) is dict and values.get(0) == {'fresh_policy_version': 10}
                       and type(values.get(58003)) is dict):
        # This is a capability envelope, not proof of room ownership. Preview
        # still requires the actual current 58001/58003 room join.
        from v5_server.business.h08_dorm_preferences import OPEN_ROOM_IDS
        result.update(OPEN_ROOM_IDS)
    return {"dorm_layout_save": result,
            "dorm_template_mutation": set(range(1, _TEMPLATE_IDS + 1))}


class Projector:
    """Replay complete layouts as field-scoped 58003 room overlays."""

    PROVIDER_COMMAND = PROVIDER_COMMAND
    RENDER_LAST = RENDER_LAST

    def __init__(self, values: object):
        _room_maps(values, allow_empty=True)
        provider = values.get(PROVIDER_COMMAND)
        self._provider = deepcopy(provider)
        self._layouts_by_room: dict[int, dict] = {}

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", object, dict, dict]:
        validate_intent(transaction)
        if transaction["kind"] == "dorm_template_mutation":
            request = transaction["request"]
            records = _updated_templates(request["command"], request["payload"], values)
            trial = deepcopy(self)
            trial._provider["template"] = deepcopy(records)
            return trial, own if shared else deepcopy(own), {}, {}
        home_rooms, rich_rooms = _room_maps(values)
        architecture_id = transaction["target_id"]
        if architecture_id not in home_rooms or architecture_id not in rich_rooms:
            _fail("room-not-owned")
        normalized = _validate_layout_change(
            transaction["request"]["furniture_layout"],
            rich_rooms[architecture_id].get("layout"),
        )
        trial = deepcopy(self)
        trial._layouts_by_room[architecture_id] = normalized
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
        self._layouts_by_room = trial._layouts_by_room
        self._provider = trial._provider
        return []

    def _merge(self, values: object, *, detached: bool) -> dict:
        if type(values) is not dict:
            _fail("render-values-invalid")
        provider = (values[PROVIDER_COMMAND]
                    if PROVIDER_COMMAND in values else self._provider)
        if type(provider) is not dict:
            _fail("render-provider-invalid")
        template_changed = (PROVIDER_COMMAND not in values
                            or provider.get("template", []) != self._provider.get("template", []))
        if not self._layouts_by_room and not template_changed:
            return values
        rooms = _id_map(
            _repeated(provider, "dorms", "render-rooms-invalid"),
            "id", "render-rooms-invalid",
        )
        if not self._layouts_by_room.keys() <= rooms.keys():
            _fail("render-room-disappeared")

        if detached:
            candidate = deepcopy(provider)
            candidate_rooms = _id_map(
                _repeated(candidate, "dorms", "render-rooms-invalid"),
                "id", "render-rooms-invalid",
            )
            for room_id, layout in self._layouts_by_room.items():
                candidate_rooms[room_id]["layout"] = deepcopy(layout)
            if template_changed:
                candidate["template"] = deepcopy(self._provider.get("template", []))
        else:
            candidate = dict(provider)
            candidate_rows = list(_repeated(provider, "dorms", "render-rooms-invalid"))
            for index, room in enumerate(candidate_rows):
                room_id = room.get("id") if type(room) is dict else None
                layout = self._layouts_by_room.get(room_id)
                if layout is not None:
                    updated = dict(room)
                    updated["layout"] = deepcopy(layout)
                    candidate_rows[index] = updated
            candidate["dorms"] = candidate_rows
            if template_changed:
                candidate["template"] = deepcopy(self._provider.get("template", []))
        values[PROVIDER_COMMAND] = candidate
        return values

    def render_into(self, values: object) -> dict:
        return self._merge(values, detached=True)

    def replay_into(self, values: object) -> dict:
        return self._merge(values, detached=False)


__all__ = [
    "DEPENDENCY_PROVIDER_COMMANDS", "EXTRA_PROVIDER_COMMANDS", "NO_TASK_EFFECT",
    "NOTIFY_PROVIDER", "PROVIDER_COMMAND", "RENDER_LAST", "REPLAY_KEY",
    "RESULT_ONLY_RESPONSE", "RPC_SPECS", "RULES_DOCUMENT", "RULES_SHA256",
    "TRANSACTION_KINDS", "Projector", "allowed_targets", "make_transaction",
    "make_transaction_from_seed", "validate_intent", "validate_transaction",
]
