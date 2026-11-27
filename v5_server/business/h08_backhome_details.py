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
_FRESH_DOCUMENT_KEYS = frozenset({'format_version', 'tuple', 'seed_sha256', 'session_config_sha256',
                                  'schema_sha256', 'policy_sha256', 'source_sha256', 'details'})
_CURRENT_TUPLE = {"version": "5.3.1", "app": 307, "resource": 321}
_HASH_RE = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)
_UINT32_MAX = 0xFFFFFFFF

# Frozen APC new-account compatibility policy, not a captured player save.
FRESH_BACKHOME_SOURCE_SHA256 = 'd722a54d142113fc2cdfb4d94b0b1d4ab18c9e56285c268a0ada9a07975b6809'
FRESH_FOOD_SOURCE_SHA256 = '4ffe7a15ba583c6c7b967057f44e67e8d63de9a619d5209ad00e9b4987b7db1c'
FRESH_SUIT_IDS = (3011001, 3010002, 3010001, 3103001, 3103002, 3103003, 3103004,
                  3003001, 3104001, 3104002, 3104003, 3104004, 3004002, 3004001,
                  3101001, 3101002, 3101003, 3101004, 3001002, 3001001, 3003002)
FRESH_ARCHIVE_HEROES = {
    1011:1211,1012:1012,1013:1013,1015:1015,1016:1016,1017:1017,1019:1119,1020:1020,
    1021:1021,1022:1022,1024:1024,1026:1026,1027:1127,1028:1028,1032:1132,1033:1133,
    1034:1034,1035:1035,1037:1137,1038:1138,1039:1139,1041:1041,1042:1042,1043:1043,
    1044:1044,1045:1045,1046:1046,1047:1047,1048:1248,1049:1049,1050:1150,1052:1052,
    1053:1053,1054:1054,1055:1055,1056:1156,1058:1158,1059:1059,1060:1060,1061:1061,
    1066:1166,1067:1067,1068:1068,1070:1170,1071:1071,1072:1072,1073:1073,1074:1074,
    1075:1075,1076:1076,1077:1077,1080:1080,1081:1081,1083:1083,1084:1284,1085:1085,
    1089:1089,1093:1093,1094:1194,1095:1095,1096:1096,1097:1197,1099:1199,
}


INITIAL_ENTRUST_IDS = (1, 20001, 30001, 20003)


def initial_entrust(pos: int) -> dict:
    return {'pos': pos, 'id': INITIAL_ENTRUST_IDS[pos - 1], 'hero_list': [], 'tags': [],
            'num_max': 3, 'refresh_times': 0, 'start_time': 0, 'duration': 1200}


def fresh_backhome(own: dict, now: int) -> tuple[dict, dict]:
    """Build the reviewed public-config/APC empty-account home and detail."""
    from v5_server.business.h07_archive_texts import ARCHIVE_HERO_IDS
    if type(now) is not int or not 1 <= now <= _UINT32_MAX or type(own) is not dict:
        _fail('backhome-fresh-invalid')
    rows = own.get('hero_info_list')
    if type(rows) is not list:
        _fail('backhome-fresh-invalid')
    owned = {row['hero_base_info']['id'] for row in rows if type(row) is dict
             and type(row.get('hero_base_info')) is dict and row.get('unlock') == 1
             and type(row['hero_base_info'].get('id')) is int}
    owned_archives = {archive for archive, forms in ARCHIVE_HERO_IDS.items() if owned.intersection(forms)}
    heroes = [{'archives_id': archive, 'hero_id': hero, 'fatigue': 140, 'feed_times': 0,
               'total_feed_times': 0, 'is_lock': int(archive not in owned_archives)}
              for archive, hero in sorted(FRESH_ARCHIVE_HEROES.items())]
    entrust = [initial_entrust(pos) for pos in range(1, len(INITIAL_ENTRUST_IDS) + 1)]
    canteen = {'id': 4, 'entrust': entrust, 'signature_dish': [], 'careers': [], 'accruing_earnings': 0}
    home = {'canteens': [deepcopy(canteen)], 'canteen_furnitures': [
        {'uid': ident, 'level': 1} for ident in (1,2,3,4,10,11,12,13,14,15,16,17)],
        'backhome_hero': heroes, 'last_fatigue_update_time': now, 'dorm': [], 'ingredients': [],
        'theatrical_list': [], 'hero_setting': [], 'daily_game_currency_num': 0, 'exhibition_id': 5,
        'furnitures': [], 'backhome_suit_id_list': list(FRESH_SUIT_IDS), 'share_is_open': True,
        'received_be_visited_gift_num': 0}
    rich = dict(canteen, business={'earnings': 0, 'last_earnings_update_time': now,
                                   'last_receive_earnings_time': now},
                attractive={'dynamic': 0, 'dynamic_update_time': now})
    detail = {'result': 0, 'canteens': [rich], 'ingredients': [],
              'food': [{'id': ident, 'proficiency': 0, 'num': 0} for ident in range(101,125)],
              'dorms': [], 'exhibition_id': 5, 'template': [], 'furnitures': []}
    return home, detail


def fresh_backhome_document(detail: dict, *, seed_sha256: str, session_config_sha256: str,
                            schema_sha256: str, policy_sha256: str) -> dict:
    return {'format_version': 2, 'tuple': dict(_CURRENT_TUPLE), 'seed_sha256': seed_sha256,
            'session_config_sha256': session_config_sha256, 'schema_sha256': schema_sha256,
            'policy_sha256': policy_sha256,
            'source_sha256': {'account_db': FRESH_BACKHOME_SOURCE_SHA256, 'canteen_food': FRESH_FOOD_SOURCE_SHA256},
            'details': deepcopy(detail)}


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
        "_layout_furniture_ids", "_sha256", "_capture_sha256", "_decoded_sha256", "_fresh",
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
        if type(document) is not dict or set(document) not in (_DOCUMENT_KEYS, _FRESH_DOCUMENT_KEYS):
            _fail("backhome-details-document-shape-invalid")
        fresh = document.get('format_version') == 2 and set(document) == _FRESH_DOCUMENT_KEYS
        if type(document.get("format_version")) is not int or (not fresh and document["format_version"] != 1):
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
                or (not fresh and (not _valid_hash(document.get("capture_sha256"))
                                   or not _valid_hash(document.get("decoded_sha256"))))):
            _fail("backhome-details-document-binding-invalid")
        if type(seed_records) is not list:
            _fail("backhome-details-seed-invalid")

        details = _roundtrip(codec, "p58_pb.sc_58003", document["details"])
        if details.get("result") != 0:
            _fail("backhome-details-success-base-required")
        canteens = _id_map(_repeated(details, "canteens"), "id")
        dorms = _id_map(_repeated(details, "dorms"), "id", require_nonempty=not fresh)

        home_records = [record for record in seed_records
                        if type(record) is dict and record.get("command") == 58001]
        if len(home_records) != 1 or home_records[0].get("message") != "p58_pb.sc_58001":
            _fail("backhome-details-seed-home-not-unique")
        seed_home = _roundtrip(codec, "p58_pb.sc_58001", home_records[0].get("values"))
        seed_canteens = _id_map(_repeated(seed_home, "canteens"), "id")
        seed_dorms = _id_map(_repeated(seed_home, "dorm"), "id", require_nonempty=not fresh)
        if (set(canteens) != set(seed_canteens)
                or set(dorms) != set(seed_dorms)):
            _fail("backhome-details-seed-room-set-mismatch")

        if fresh:
            from v5_server.business.h07_account_snapshot import configured_fresh_policy
            own_rows = [record.get('values') for record in seed_records if type(record) is dict and record.get('command') == 14009]
            if (configured_fresh_policy({
                    'initialization_policy_sha256': document.get('policy_sha256')
                }) is None
                    or document.get('source_sha256') != {'account_db': FRESH_BACKHOME_SOURCE_SHA256,
                                                          'canteen_food': FRESH_FOOD_SOURCE_SHA256}
                    or len(own_rows) != 1):
                _fail('backhome-details-fresh-policy-invalid')
            expected_home, expected_details = fresh_backhome(own_rows[0], seed_home['last_fatigue_update_time'])
            if (_roundtrip(codec, 'p58_pb.sc_58001', expected_home) != seed_home
                    or _roundtrip(codec, 'p58_pb.sc_58003', expected_details) != details):
                _fail('backhome-details-fresh-baseline-invalid')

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
        self._capture_sha256 = document.get("capture_sha256")
        self._decoded_sha256 = document.get("decoded_sha256")
        self._fresh = fresh

    @property
    def sha256(self) -> str:
        return self._sha256

    @property
    def capture_sha256(self) -> str:
        return self._capture_sha256

    @property
    def decoded_sha256(self) -> str:
        return self._decoded_sha256

    def render(self, current_home: dict, *, accepted_details: dict | None = None) -> dict:
        """Render rich read-only details with current shared local 58001 state."""
        current = _roundtrip(self._codec, "p58_pb.sc_58001", current_home)
        current_canteens = _id_map(_repeated(current, "canteens"), "id")
        current_dorms = _id_map(_repeated(current, "dorm"), "id", require_nonempty=not getattr(self, '_fresh', False))
        if set(current_canteens) != self._canteen_ids:
            _fail("backhome-details-current-canteen-join-invalid")
        additions = set(current_dorms) - self._dorm_ids
        if not self._dorm_ids <= set(current_dorms):
            _fail("backhome-details-current-dorm-join-invalid")
        accepted_rooms = {}
        if additions:
            if type(accepted_details) is not dict:
                _fail('backhome-details-added-room-unproven')
            accepted_rooms = _id_map(_repeated(accepted_details, 'dorms'), 'id')
            if set(accepted_rooms) != set(current_dorms):
                _fail('backhome-details-added-room-unproven')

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
        for row in result.get("dorms", []):
            _copy_common_fields(row, current_dorms[row["id"]], dorm_fields)
        if additions:
            result.setdefault('dorms', [])
            for room_id in sorted(additions):
                accepted = accepted_rooms[room_id]
                row = deepcopy(accepted)
                _copy_common_fields(row, current_dorms[room_id], dorm_fields)
                result['dorms'].append(row)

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
    if getattr(plan, '_sqlite_runtime', None) is not None:
        seed = next((record['values'] for record in records
                     if type(record) is dict and record.get('command') == 58001), None)
        if type(seed) is not dict:
            return None
        settings = plan._settings_store.snapshot()
        _, _, balances, sources = plan._daily_sign_snapshot(now, settings, include_role_transactions=False)
        overlays = {}
        plan._role_projection(now, settings, balances, sources, provider_overlays=overlays,
                              provider_commands={58001})
        return deepcopy(overlays.get(58001, seed))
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
        overlay, business_managed = _current_layout_overlay(connection._plan, now)
        response_values = catalog.render(current_home, accepted_details=overlay)
        if overlay is not None:
            # Template RPCs own the 58003.template field through the shared
            # projector. Preserve it on the rich-details query response too.
            if "template" in overlay:
                response_values["template"] = deepcopy(overlay["template"])
            layouts = _id_map(_repeated(overlay, "dorms"), "id", require_nonempty=not getattr(catalog, '_fresh', False))
            if set(layouts) != {row['id'] for row in response_values['dorms']}:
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
