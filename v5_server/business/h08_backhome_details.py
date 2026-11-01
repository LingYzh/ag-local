"""Render hash-bound back-home details with current local field overlays."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import re
from typing import Any

from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import CodecError
from v5_server.network.framing import ClientFrame


_DOCUMENT_KEYS = frozenset({
    "format_version", "tuple", "seed_sha256", "session_config_sha256",
    "schema_sha256", "capture_sha256", "decoded_sha256", "details",
})
_CURRENT_TUPLE = {"version": "5.3.1", "app": 307, "resource": 321}
_HASH_RE = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)
_UINT32_MAX = 0xFFFFFFFF


def _fail(code: str) -> None:
    raise ValueError(code)


def _valid_hash(value: object) -> bool:
    return type(value) is str and _HASH_RE.fullmatch(value) is not None


def _roundtrip(codec: Any, message: str, values: object) -> dict:
    if type(values) is not dict:
        _fail("backhome-details-message-invalid")
    try:
        encoded = codec.encode(message, values)
        decoded = codec.decode(message, encoded)
        if codec.encode(message, decoded) != encoded:
            _fail("backhome-details-protobuf-invalid")
    except CodecError:
        _fail("backhome-details-protobuf-invalid")
    return decoded


def _repeated(record: dict, field: str) -> list:
    value = record.get(field, [])
    if type(value) is not list:
        _fail("backhome-details-repeated-field-invalid")
    return value


def _positive_id(value: object) -> bool:
    return type(value) is int and 1 <= value <= _UINT32_MAX


def _id_map(rows: object, id_field: str, *, require_nonempty: bool = True) -> dict[int, dict]:
    if type(rows) is not list or (require_nonempty and not rows):
        _fail("backhome-details-row-list-invalid")
    result = {}
    for row in rows:
        if type(row) is not dict:
            _fail("backhome-details-row-invalid")
        row_id = row.get(id_field)
        if not _positive_id(row_id) or row_id in result:
            _fail("backhome-details-row-id-invalid")
        result[row_id] = row
    return result


def _layout_furniture_ids(details: dict) -> frozenset[int]:
    result = set()
    for dorm in _repeated(details, "dorms"):
        layout = dorm.get("layout")
        if type(layout) is not dict:
            _fail("backhome-details-layout-invalid")
        for group in _repeated(layout, "furniture_pos_list"):
            if type(group) is not dict:
                _fail("backhome-details-layout-invalid")
            for placement in _repeated(group, "furniture_pos"):
                if type(placement) is not dict:
                    _fail("backhome-details-layout-invalid")
                furniture_id = placement.get("furniture_id")
                if not _positive_id(furniture_id):
                    _fail("backhome-details-layout-furniture-invalid")
                result.add(furniture_id)
    return frozenset(result)


def _common_field_descriptors(codec: Any, detail_message: str,
                              current_message: str) -> dict[str, object]:
    try:
        detail_fields = {field.name: field for field in codec.messages[detail_message]}
        current_fields = {field.name: field for field in codec.messages[current_message]}
    except (AttributeError, KeyError, TypeError):
        _fail("backhome-details-schema-invalid")
    common = {}
    for name in detail_fields.keys() & current_fields.keys():
        left, right = detail_fields[name], current_fields[name]
        if (left.type, left.label, left.ref) != (right.type, right.label, right.ref):
            _fail("backhome-details-shared-field-schema-invalid")
        common[name] = left
    return common


def _copy_common_fields(target: dict, current: dict, descriptors: dict[str, object]) -> None:
    for name, field in descriptors.items():
        if name in current:
            target[name] = deepcopy(current[name])
        elif field.label == "repeated":
            # Protobuf omits an empty repeated field; current state still wins.
            target[name] = []
        elif field.label == "optional":
            target.pop(name, None)
        else:
            _fail("backhome-details-current-required-field-missing")


def _document_sha256(document: dict) -> str:
    """Hash the immutable catalog value using the outer catalog JSON profile."""
    try:
        raw = json.dumps(document, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, UnicodeError):
        _fail("backhome-details-document-hash-invalid")
    return hashlib.sha256(raw).hexdigest()


class BackhomeDetailsCatalog:
    """Immutable success detail base, rendered over the current local 58001."""

    __slots__ = (
        "_codec", "_details", "_canteen_ids", "_dorm_ids",
        "_layout_furniture_ids", "_sha256", "_capture_sha256", "_decoded_sha256",
    )

    def __deepcopy__(self, memo):
        memo[id(self)] = self
        return self

    def __init__(
        self,
        document: dict,
        *,
        codec: Any,
        seed_records: list,
        seed_sha256: str,
        session_config_sha256: str,
        schema_sha256: str,
    ) -> None:
        if type(document) is not dict or set(document) != _DOCUMENT_KEYS:
            _fail("backhome-details-document-shape-invalid")
        if type(document.get("format_version")) is not int or document["format_version"] != 1:
            _fail("backhome-details-format-invalid")
        tuple_value = document.get("tuple")
        if (type(tuple_value) is not dict or set(tuple_value) != set(_CURRENT_TUPLE)
                or tuple_value != _CURRENT_TUPLE
                or any(type(tuple_value[key]) is not type(value)
                       for key, value in _CURRENT_TUPLE.items())):
            _fail("backhome-details-tuple-invalid")
        if (not _valid_hash(seed_sha256) or not _valid_hash(session_config_sha256)
                or not _valid_hash(schema_sha256) or schema_sha256 != SCHEMA_SHA256
                or getattr(codec, "schema_sha256", None) != schema_sha256):
            _fail("backhome-details-runtime-binding-invalid")
        if (document.get("seed_sha256") != seed_sha256
                or document.get("session_config_sha256") != session_config_sha256
                or document.get("schema_sha256") != schema_sha256
                or not _valid_hash(document.get("capture_sha256"))
                or not _valid_hash(document.get("decoded_sha256"))):
            _fail("backhome-details-document-binding-invalid")
        if type(seed_records) is not list:
            _fail("backhome-details-seed-invalid")

        details = _roundtrip(codec, "p58_pb.sc_58003", document["details"])
        if details.get("result") != 0:
            _fail("backhome-details-success-base-required")
        canteens = _id_map(_repeated(details, "canteens"), "id")
        dorms = _id_map(_repeated(details, "dorms"), "id")

        home_records = [record for record in seed_records
                        if type(record) is dict and record.get("command") == 58001]
        if len(home_records) != 1 or home_records[0].get("message") != "p58_pb.sc_58001":
            _fail("backhome-details-seed-home-not-unique")
        seed_home = _roundtrip(codec, "p58_pb.sc_58001", home_records[0].get("values"))
        seed_canteens = _id_map(_repeated(seed_home, "canteens"), "id")
        seed_dorms = _id_map(_repeated(seed_home, "dorm"), "id")
        if (set(canteens) != set(seed_canteens)
                or set(dorms) != set(seed_dorms)):
            _fail("backhome-details-seed-room-set-mismatch")

        seed_furnitures = _repeated(seed_home, "furnitures")
        seed_furniture_ids = set()
        for row in seed_furnitures:
            if (type(row) is not dict or not _positive_id(row.get("furniture_id"))
                    or row["furniture_id"] in seed_furniture_ids):
                _fail("backhome-details-seed-furniture-invalid")
            seed_furniture_ids.add(row["furniture_id"])
        layout_furniture_ids = _layout_furniture_ids(details)
        if not layout_furniture_ids.issubset(seed_furniture_ids):
            _fail("backhome-details-layout-furniture-not-in-seed")

        self._codec = codec
        self._details = deepcopy(details)
        self._canteen_ids = frozenset(canteens)
        self._dorm_ids = frozenset(dorms)
        self._layout_furniture_ids = layout_furniture_ids
        self._sha256 = _document_sha256(document)
        self._capture_sha256 = document["capture_sha256"]
        self._decoded_sha256 = document["decoded_sha256"]

    @property
    def sha256(self) -> str:
        return self._sha256

    @property
    def capture_sha256(self) -> str:
        return self._capture_sha256

    @property
    def decoded_sha256(self) -> str:
        return self._decoded_sha256

    def render(self, current_home: dict) -> dict:
        """Render rich read-only details with current shared local 58001 state."""
        current = _roundtrip(self._codec, "p58_pb.sc_58001", current_home)
        current_canteens = _id_map(_repeated(current, "canteens"), "id")
        current_dorms = _id_map(_repeated(current, "dorm"), "id")
        if set(current_canteens) != self._canteen_ids:
            _fail("backhome-details-current-canteen-join-invalid")
        if set(current_dorms) != self._dorm_ids:
            _fail("backhome-details-current-dorm-join-invalid")

        current_furnitures = _repeated(current, "furnitures")
        current_furniture_ids = set()
        for row in current_furnitures:
            if (type(row) is not dict or not _positive_id(row.get("furniture_id"))
                    or row["furniture_id"] in current_furniture_ids):
                _fail("backhome-details-current-furniture-invalid")
            current_furniture_ids.add(row["furniture_id"])
        if not self._layout_furniture_ids.issubset(current_furniture_ids):
            _fail("backhome-details-layout-furniture-not-in-current-inventory")

        result = deepcopy(self._details)
        canteen_fields = _common_field_descriptors(
            self._codec, "p58_pb.canteen_net_rec", "p58_pb.canteen_concise_net_rec",
        )
        for row in result["canteens"]:
            _copy_common_fields(row, current_canteens[row["id"]], canteen_fields)
        dorm_fields = _common_field_descriptors(
            self._codec, "p58_pb.dorm_net_rec", "p58_pb.dorm_concise_net_rec",
        )
        for row in result["dorms"]:
            _copy_common_fields(row, current_dorms[row["id"]], dorm_fields)

        result["ingredients"] = deepcopy(_repeated(current, "ingredients"))
        result["furnitures"] = deepcopy(current_furnitures)
        if "exhibition_id" in current:
            result["exhibition_id"] = current["exhibition_id"]
        else:
            result.pop("exhibition_id", None)
        return _roundtrip(self._codec, "p58_pb.sc_58003", result)

    render_details = render


def _business_failure(connection: Any, frame: ClientFrame, response_command: int,
                      response_message: str, event_code: str,
                      response_values: dict) -> tuple:
    return connection._encode_owned_rpc_reply(
        frame, response_command, response_message, event_code,
        response_values=response_values,
    )


def _catalog_from_connection(connection: Any):
    navigation = getattr(connection._plan, "_navigation_catalog", None)
    catalog = getattr(navigation, "backhome_details", None)
    return catalog if isinstance(catalog, BackhomeDetailsCatalog) else None


def enrich_replay_values(plan: Any, values: dict) -> dict:
    """Add the owned rich-layout provider to internal replay, never login pushes.

    58001 contains room ownership but no furniture placements. The reviewed
    catalog is the immutable initial layout; typed ledger intents own changes.
    This leaves the original seed, its record count and wire sequence intact.
    """
    catalog = getattr(getattr(plan, "_navigation_catalog", None), "backhome_details", None)
    if not isinstance(catalog, BackhomeDetailsCatalog):
        return values
    current = values.get(58001)
    if type(current) is not dict:
        _fail("backhome-details-current-provider-unavailable")
    result = dict(values)
    # Replay inputs already borrow immutable seed providers. Borrow this one
    # likewise: projecting only a profile change must not encode/decode every
    # piece of furniture. The layout projector detaches candidates, while the
    # actual query still renders shared fields from the current 58001.
    result[58003] = catalog._details
    return result


def _current_layout_overlay(plan: Any, now: int | None = None) -> tuple[dict | None, bool]:
    if not getattr(plan, "_role_transactions_enabled", False):
        return None, False
    now = plan._now() if now is None else now
    settings = plan._settings_store.snapshot()
    _day, _days, balances, sources = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False,
    )
    overlays = {}
    from v5_server.business.h08_canteen_business import REPLAY_KEY
    private = {REPLAY_KEY: None}
    plan._role_projection(now, settings, balances, sources,
                          provider_overlays=overlays, provider_commands={58003},
                          private_projectors=private)
    return overlays.get(58003), private[REPLAY_KEY].get("managed", False)


def _handle_visit_query(connection: Any, frame: ClientFrame) -> tuple:
    connection._decode_owned_rpc(
        frame, "p58_pb.cs_58058", "backhome-visit-query-payload-invalid", set(),
    )
    if _catalog_from_connection(connection) is None:
        return _business_failure(
            connection, frame, 58059, "p58_pb.sc_58059",
            "backhome_visit_catalog_unavailable",
            {"result": 2, "is_have_gift": False},
        )
    return connection._encode_owned_rpc_reply(
        frame, 58059, "p58_pb.sc_58059", "backhome_visit_local_empty",
        response_values={"result": 0, "is_have_gift": False},
    )


def _current_home_provider(connection: Any, now: int | None = None) -> dict | None:
    plan = connection._plan
    seed = getattr(plan, "_seed", None)
    records = seed.get("records") if type(seed) is dict else None
    if type(records) is not list:
        return None
    now = plan._now() if now is None else now
    providers = plan._provider_values(now)
    if type(providers) is not tuple:
        return None
    try:
        paired = list(zip(records, providers, strict=True))
    except ValueError:
        return None
    matches = [value for record, value in paired
               if type(record) is dict and record.get("command") == 58001]
    if len(matches) != 1 or type(matches[0]) is not dict:
        return None
    return matches[0]


def _handle_home_query(connection: Any, frame: ClientFrame) -> tuple:
    request = connection._decode_owned_rpc(
        frame, "p58_pb.cs_58002", "backhome-details-query-payload-invalid", {"nothing"},
    )
    if request["nothing"] != 1:
        return _business_failure(
            connection, frame, 58003, "p58_pb.sc_58003",
            "backhome_details_request_not_supported", {"result": 2},
        )
    catalog = _catalog_from_connection(connection)
    if catalog is None:
        return _business_failure(
            connection, frame, 58003, "p58_pb.sc_58003",
            "backhome_details_catalog_unavailable", {"result": 2},
        )
    now = connection._plan._now()
    current_home = _current_home_provider(connection, now)
    if current_home is None:
        return _business_failure(
            connection, frame, 58003, "p58_pb.sc_58003",
            "backhome_details_current_provider_unavailable", {"result": 2},
        )
    try:
        response_values = catalog.render(current_home)
        overlay, business_managed = _current_layout_overlay(connection._plan, now)
        if overlay is not None:
            layouts = _id_map(_repeated(overlay, "dorms"), "id")
            if set(layouts) != catalog._dorm_ids:
                _fail("backhome-details-layout-overlay-room-set-invalid")
            for room in response_values["dorms"]:
                room["layout"] = deepcopy(layouts[room["id"]]["layout"])
            if business_managed:
                rooms = _id_map(_repeated(overlay, "canteens"), "id")
                for room in response_values["canteens"]:
                    room["business"] = deepcopy(rooms[room["id"]]["business"])
                response_values["food"] = deepcopy(overlay["food"])
    except ValueError:
        return _business_failure(
            connection, frame, 58003, "p58_pb.sc_58003",
            "backhome_details_current_projection_invalid", {"result": 2},
        )
    return connection._encode_owned_rpc_reply(
        frame, 58003, "p58_pb.sc_58003", "backhome_details_served",
        response_values=response_values,
    )


def _handle_room_like_query(connection: Any, frame: ClientFrame) -> tuple:
    request = connection._decode_owned_rpc(
        frame, "p58_pb.cs_58054", "backhome-room-like-query-payload-invalid", {"architecture_id"},
    )
    response = {"result": 2, "liked_num": 0, "be_visited_num": 0}
    catalog = _catalog_from_connection(connection)
    if catalog is not None:
        current = _current_home_provider(connection)
        try:
            if type(current) is not dict:
                _fail("backhome-room-current-unavailable")
            dorms = _id_map(_repeated(current, "dorm"), "id")
            room_id = request["architecture_id"]
            if room_id not in catalog._dorm_ids or room_id not in dorms:
                _fail("backhome-room-unavailable")
            count = dorms[room_id].get("liked_num")
            if type(count) is not int or not 0 <= count <= _UINT32_MAX:
                _fail("backhome-room-liked-count-invalid")
            # No remote-visit history exists locally; do not persist or invent one.
            response = {"result": 0, "liked_num": count, "be_visited_num": 0}
        except ValueError:
            pass
    return connection._encode_owned_rpc_reply(
        frame, 58055, "p58_pb.sc_58055", "backhome_room_like_queried",
        response_values=response,
    )


def handle_backhome_query_rpc(connection: Any, frame: ClientFrame) -> tuple | None:
    """Serve read-only local back-home queries, otherwise return None."""
    if (not isinstance(frame, ClientFrame) or type(frame.command) is not int
            or frame.command not in (58002, 58054, 58058)):
        return None
    if frame.command == 58054:
        return _handle_room_like_query(connection, frame)
    if frame.command == 58058:
        return _handle_visit_query(connection, frame)
    return _handle_home_query(connection, frame)


__all__ = ["BackhomeDetailsCatalog", "handle_backhome_query_rpc"]
