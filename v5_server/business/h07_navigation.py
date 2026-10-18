"""Serve a small hash-bound local H07 mail and favorite contract."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import math
import re

from v5_server.business.h07_initialization import InitializationError
from v5_server.network.codec import CodecError
from v5_server.network.framing import ClientFrame


MAX_CATALOG_BYTES = 256 * 1024
MAX_MAIL_COUNT = 100
MAX_COLLECT_MAIL_COUNT = 30
_UINT32_MAX = 0xFFFFFFFF
_UINT64_MAX = 0xFFFFFFFFFFFFFFFF
_HASH_RE = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)
_CURRENT_TUPLE = {"version": "5.3.1", "app": 307, "resource": 321}
_CATALOG_KEYS = frozenset(
    {
        "format_version",
        "tuple",
        "schema_sha256",
        "session_config_sha256",
        "seed_sha256",
        "capture_sha256",
        "decoded_sha256",
        "inbox",
        "details",
        "collect_details",
        "initial_collection",
    }
)
_HANDLERS = {
    30002: ("p30_pb.cs_30002", "mail-list-payload-invalid", frozenset()),
    30008: ("p30_pb.cs_30008", "mail-detail-payload-invalid", frozenset({"id"})),
    30020: ("p30_pb.cs_30020", "mail-collection-list-payload-invalid", frozenset()),
    30014: (
        "p30_pb.cs_30014",
        "mail-collection-toggle-payload-invalid",
        frozenset({"mail_id", "opt"}),
    ),
    30022: (
        "p30_pb.cs_30022",
        "mail-collection-detail-payload-invalid",
        frozenset({"mail_id"}),
    ),
    14106: ("p14_pb.cs_14106", "hero-favorite-payload-invalid", frozenset({"hero_id"})),
    14108: (
        "p14_pb.cs_14108",
        "hero-unfavorite-payload-invalid",
        frozenset({"hero_id"}),
    ),
}


class _DuplicateJSONKey(Exception):
    pass


class _InvalidJSONNumber(Exception):
    pass


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateJSONKey()
        result[key] = value
    return result


def _parse_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise _InvalidJSONNumber()
    return number


def _reject_constant(_value: str):
    raise _InvalidJSONNumber()


def _valid_hash(value: object) -> bool:
    return type(value) is str and _HASH_RE.fullmatch(value) is not None


def _fail(code: str) -> None:
    raise InitializationError(code)


def _roundtrip(codec, message: str, values: object) -> dict:
    if type(values) is not dict:
        _fail("navigation-catalog-message-invalid")
    try:
        encoded = codec.encode(message, values)
        decoded = codec.decode(message, encoded)
        if codec.encode(message, decoded) != encoded:
            _fail("navigation-catalog-protobuf-invalid")
    except CodecError:
        _fail("navigation-catalog-protobuf-invalid")
    return decoded


def _positive_uint64(value: object) -> bool:
    return type(value) is int and 1 <= value <= _UINT64_MAX


def _content_is_nonempty(detail: dict) -> bool:
    content = detail.get("content_list")
    if type(content) is not list or not content:
        return False
    for item in content:
        if type(item) is not dict:
            return False
        for key in ("text", "image", "event_arg"):
            value = item.get(key)
            if type(value) is str and value:
                return True
    return False


class NavigationCatalog:
    """Validate an immutable, privately generated catalog for observed mail."""

    def __init__(
        self,
        raw: bytes,
        *,
        expected_sha256: str,
        codec,
        seed_records: list,
        seed_sha256: str,
        session_config_sha256: str,
        schema_sha256: str,
    ) -> None:
        if type(raw) is not bytes or not raw or len(raw) > MAX_CATALOG_BYTES:
            _fail("navigation-catalog-size-invalid")
        if not _valid_hash(expected_sha256):
            _fail("navigation-catalog-hash-invalid")
        actual_sha256 = hashlib.sha256(raw).hexdigest()
        if actual_sha256 != expected_sha256:
            _fail("navigation-catalog-hash-invalid")
        if not all(
            _valid_hash(item)
            for item in (seed_sha256, session_config_sha256, schema_sha256)
        ):
            _fail("navigation-catalog-binding-invalid")
        try:
            value = json.loads(
                raw.decode("utf-8", errors="strict"),
                object_pairs_hook=_pairs,
                parse_float=_parse_float,
                parse_constant=_reject_constant,
            )
        except (
            UnicodeError,
            json.JSONDecodeError,
            _DuplicateJSONKey,
            _InvalidJSONNumber,
            RecursionError,
            ValueError,
            OverflowError,
        ):
            _fail("navigation-catalog-json-invalid")
        if type(value) is not dict or set(value) != _CATALOG_KEYS:
            _fail("navigation-catalog-shape-invalid")
        if type(value["format_version"]) is not int or value["format_version"] != 1:
            _fail("navigation-catalog-version-invalid")
        tuple_value = value["tuple"]
        if (
            type(tuple_value) is not dict
            or set(tuple_value) != set(_CURRENT_TUPLE)
            or any(
                type(tuple_value[key]) is not type(expected)
                for key, expected in _CURRENT_TUPLE.items()
            )
            or tuple_value != _CURRENT_TUPLE
        ):
            _fail("navigation-catalog-tuple-invalid")
        if (
            value["schema_sha256"] != schema_sha256
            or value["session_config_sha256"] != session_config_sha256
            or value["seed_sha256"] != seed_sha256
            or not _valid_hash(value["capture_sha256"])
            or not _valid_hash(value["decoded_sha256"])
        ):
            _fail("navigation-catalog-binding-invalid")

        inbox_value = value["inbox"]
        if type(inbox_value) is not dict or set(inbox_value) != {"mail_list", "total_num"}:
            _fail("navigation-catalog-inbox-invalid")
        inbox = _roundtrip(codec, "p30_pb.sc_30003", inbox_value)
        original_mail_list = inbox_value["mail_list"]
        total_num = inbox.get("total_num")
        if (
            type(original_mail_list) is not list
            or not 1 <= len(original_mail_list) <= MAX_MAIL_COUNT
            or type(total_num) is not int
            or total_num != len(original_mail_list)
        ):
            _fail("navigation-catalog-inbox-invalid")
        inbox_by_id = {}
        for item in inbox["mail_list"]:
            mail_id = item.get("id")
            if not _positive_uint64(mail_id) or mail_id in inbox_by_id:
                _fail("navigation-catalog-inbox-invalid")
            if (
                type(item.get("read_flag")) is not int
                or item["read_flag"] not in (1, 2)
                or type(item.get("star_state")) is not int
                or item["star_state"] != 0
                or type(item.get("attach_flag")) is not int
                or item["attach_flag"] != 2
            ):
                _fail("navigation-catalog-inbox-policy-invalid")
            inbox_by_id[mail_id] = item

        details = self._detail_map(codec, value["details"], inbox_by_id)
        collect_details = self._detail_map(codec, value["collect_details"], inbox_by_id)
        if not self._valid_empty_initial_collection(codec, value["initial_collection"]):
            _fail("navigation-catalog-initial-collection-invalid")
        self._validate_seed_summary(codec, seed_records, inbox)

        self._sha256 = actual_sha256
        self._capture_sha256 = value["capture_sha256"]
        self._decoded_sha256 = value["decoded_sha256"]
        self._inbox = deepcopy(inbox)
        self._mail_ids = frozenset(inbox_by_id)
        self._initial_mail_reads = frozenset(
            item["id"] for item in inbox["mail_list"] if item["read_flag"] == 2
        )
        self._details = details
        self._collect_details = collect_details

    @staticmethod
    def _detail_map(
        codec, raw_details: object, inbox_by_id: dict[int, dict]
    ) -> dict[int, dict]:
        if type(raw_details) is not list or len(raw_details) != len(inbox_by_id):
            _fail("navigation-catalog-details-invalid")
        result = {}
        for raw_detail in raw_details:
            detail = _roundtrip(codec, "p30_pb.mail_detail", raw_detail)
            mail_id = detail.get("id")
            sender = detail.get("sender")
            inbox_item = inbox_by_id.get(mail_id) if _positive_uint64(mail_id) else None
            template_id = detail.get("mail_template_id")
            if (
                not _positive_uint64(mail_id)
                or mail_id in result
                or inbox_item is None
                or type(template_id) is not int
                or type(inbox_item.get("mail_template_id")) is not int
                or template_id != inbox_item["mail_template_id"]
                or type(sender) is not str
                or type(detail.get("content_list")) is not list
            ):
                _fail("navigation-catalog-details-invalid")
            if template_id == 0 and (not sender or not _content_is_nonempty(detail)):
                _fail("navigation-catalog-details-invalid")
            result[mail_id] = deepcopy(detail)
        if set(result) != set(inbox_by_id):
            _fail("navigation-catalog-details-invalid")
        return result

    @staticmethod
    def _valid_empty_initial_collection(codec, raw_collection: object) -> bool:
        if type(raw_collection) is not dict or set(raw_collection) not in (
            {"collect_total_num"},
            {"collect_total_num", "collect_mail_list"},
        ):
            return False
        if type(raw_collection.get("collect_total_num")) is not int:
            return False
        if "collect_mail_list" in raw_collection and (
            type(raw_collection["collect_mail_list"]) is not list
            or raw_collection["collect_mail_list"] != []
        ):
            return False
        try:
            normalized = _roundtrip(codec, "p30_pb.sc_30021", raw_collection)
        except InitializationError:
            return False
        return (
            normalized.get("collect_total_num") is not None
            and type(normalized.get("collect_total_num")) is int
            and normalized["collect_total_num"] == 0
            and not normalized.get("collect_mail_list", [])
        )

    @staticmethod
    def _validate_seed_summary(codec, seed_records: list, inbox: dict) -> None:
        if type(seed_records) is not list:
            _fail("navigation-catalog-seed-summary-invalid")
        matches = [
            record
            for record in seed_records
            if type(record) is dict and record.get("command") == 30001
        ]
        if len(matches) != 1:
            _fail("navigation-catalog-seed-summary-invalid")
        record = matches[0]
        if record.get("message") not in (None, "p30_pb.sc_30001"):
            _fail("navigation-catalog-seed-summary-invalid")
        summary = _roundtrip(codec, "p30_pb.sc_30001", record.get("values"))
        unread = sum(1 for item in inbox["mail_list"] if item["read_flag"] == 1)
        if (
            summary.get("total_number") != inbox["total_num"]
            or summary.get("unread_number") != unread
        ):
            _fail("navigation-catalog-seed-summary-mismatch")

    @property
    def sha256(self) -> str:
        return self._sha256

    @property
    def allowed_mail_ids(self) -> set[int]:
        return set(self._mail_ids)

    @property
    def initial_mail_reads(self) -> set[int]:
        return set(self._initial_mail_reads)

    @property
    def capture_sha256(self) -> str:
        return self._capture_sha256

    @property
    def decoded_sha256(self) -> str:
        return self._decoded_sha256

    def _read_ids(self, settings: object) -> set[int]:
        if type(settings) is not dict:
            _fail("navigation-settings-invalid")
        saved = settings.get("mail_reads")
        if (
            type(saved) is not list
            or any(type(mail_id) is not int or mail_id not in self._mail_ids for mail_id in saved)
            or len(saved) != len(set(saved))
        ):
            _fail("navigation-settings-invalid")
        return set(saved) | set(self._initial_mail_reads)

    def render_summary(self, settings: dict) -> dict:
        read_ids = self._read_ids(settings)
        unread = sum(
            1
            for item in self._inbox["mail_list"]
            if item["id"] not in read_ids and item["read_flag"] == 1
        )
        return {"total_number": self._inbox["total_num"], "unread_number": unread}

    def render_inbox(self, settings: dict) -> dict:
        read_ids = self._read_ids(settings)
        mail_list = []
        for source in self._inbox["mail_list"]:
            item = deepcopy(source)
            item["read_flag"] = 2 if item["id"] in read_ids else 1
            mail_list.append(item)
        return {"mail_list": mail_list, "total_num": len(mail_list)}

    def render_collection(self, settings: dict) -> dict:
        if type(settings) is not dict:
            _fail("navigation-settings-invalid")
        source = settings.get("mail_collection")
        if type(source) is not dict:
            _fail("navigation-settings-invalid")
        collected = []
        inbox_by_id = {item["id"]: item for item in self._inbox["mail_list"]}
        for mail_key, state in source.items():
            if (
                type(mail_key) is not str
                or not mail_key.isascii()
                or not mail_key.isdecimal()
                or mail_key.startswith("0")
                or len(mail_key) > 20
                or str(int(mail_key)) != mail_key
                or int(mail_key) not in self._mail_ids
                or type(state) is not dict
                or set(state) != {"collected", "collect_date"}
                or type(state["collected"]) is not bool
                or type(state["collect_date"]) is not int
                or not 0 <= state["collect_date"] <= _UINT32_MAX
                or (state["collected"] and state["collect_date"] == 0)
                or (not state["collected"] and state["collect_date"] != 0)
            ):
                _fail("navigation-settings-invalid")
            if not state["collected"]:
                continue
            mail = inbox_by_id[int(mail_key)]
            record = {
                "id": mail["id"],
                "collect_date": state["collect_date"],
                "title": mail["title"],
                "mail_template_id": mail["mail_template_id"],
                "mail_timestamp": mail["date"],
            }
            for field in ("title_format", "i18n_info"):
                if field in mail:
                    record[field] = deepcopy(mail[field])
            collected.append(record)
        if len(collected) > MAX_COLLECT_MAIL_COUNT:
            _fail("navigation-collection-limit-exceeded")
        return {"collect_total_num": len(collected), "collect_mail_list": collected}

    def detail(self, mail_id: int, *, collected: bool = False) -> dict | None:
        source = self._collect_details if collected else self._details
        detail = source.get(mail_id)
        return None if detail is None else deepcopy(detail)


def _settings_snapshot(connection, frame: ClientFrame) -> tuple[object, dict]:
    plan = connection._plan
    catalog = getattr(plan, "_navigation_catalog", None)
    if catalog is None:
        connection._reject(frame.command, "navigation-catalog-unavailable")
    store = getattr(plan, "_settings_store", None)
    if store is None:
        connection._reject(frame.command, "navigation-settings-unavailable")
    try:
        settings = store.snapshot()
    except Exception:
        connection._reject(frame.command, "navigation-settings-unavailable")
    return catalog, settings


def _reject(connection, frame: ClientFrame, code: str) -> None:
    connection._reject(frame.command, code)


def _handle_mail_list(connection, frame: ClientFrame, catalog) -> tuple:
    values = catalog.render_inbox(_settings_snapshot(connection, frame)[1])
    return connection._encode_owned_rpc_reply(
        frame,
        30003,
        "p30_pb.sc_30003",
        "local_mail_list_served",
        response_values=values,
    )


def _handle_mail_detail(connection, frame: ClientFrame, catalog, request: dict) -> tuple:
    mail_id = request.get("id")
    if mail_id not in catalog.allowed_mail_ids:
        _reject(connection, frame, "local_mail_detail_not_owned")
    detail = catalog.detail(mail_id)
    if detail is None:
        _reject(connection, frame, "local_mail_detail_unavailable")
    return connection._encode_owned_rpc_reply(
        frame,
        30009,
        "p30_pb.sc_30009",
        "local_mail_detail_read",
        setting=("mail_read", (mail_id,)),
        response_values={"result": 0, "detail_info": detail},
    )


def _handle_collection_list(connection, frame: ClientFrame, catalog) -> tuple:
    values = catalog.render_collection(_settings_snapshot(connection, frame)[1])
    return connection._encode_owned_rpc_reply(
        frame,
        30021,
        "p30_pb.sc_30021",
        "local_collect_mail_list_served",
        response_values=values,
    )


def _handle_collection_toggle(
    connection, frame: ClientFrame, catalog, request: dict
) -> tuple:
    mail_id, opt = request.get("mail_id"), request.get("opt")
    if mail_id not in catalog.allowed_mail_ids:
        _reject(connection, frame, "local_mail_collection_not_owned")
    if type(opt) is not int or opt not in (0, 1):
        _reject(connection, frame, "local_mail_collection_option_unsupported")
    _catalog, settings = _settings_snapshot(connection, frame)
    current = settings["mail_collection"].get(
        str(mail_id), {"collected": False, "collect_date": 0}
    )
    if type(current) is not dict:
        _reject(connection, frame, "navigation-settings-invalid")
    collected = opt == 1
    collection = catalog.render_collection(settings)
    already_collected = current.get("collected") is True
    if (
        collected
        and not already_collected
        and collection["collect_total_num"] >= MAX_COLLECT_MAIL_COUNT
    ):
        _reject(connection, frame, "navigation-collection-limit-exceeded")
    if collected:
        collect_date = current.get("collect_date", 0) if already_collected else 0
        if collect_date == 0:
            collect_date = connection._plan._now()
        if type(collect_date) is not int or not 1 <= collect_date <= _UINT32_MAX:
            _reject(connection, frame, "mail_collection_clock_invalid")
        mailbox = next(
            (item for item in catalog.render_inbox(settings)["mail_list"] if item["id"] == mail_id),
            None,
        )
        if mailbox is None:
            _reject(connection, frame, "local_mail_collection_not_owned")
        response_values = {
            "result": 0,
            "collect_mail": {
                "id": mail_id,
                "collect_date": collect_date,
                "title": mailbox["title"],
                "mail_template_id": mailbox["mail_template_id"],
                "mail_timestamp": mailbox["date"],
                **{
                    field: deepcopy(mailbox[field])
                    for field in ("title_format", "i18n_info")
                    if field in mailbox
                },
            },
        }
        event_code = "local_mail_collected"
    else:
        collect_date = 0
        response_values = {"result": 0}
        event_code = "local_mail_uncollected"
    return connection._encode_owned_rpc_reply(
        frame,
        30015,
        "p30_pb.sc_30015",
        event_code,
        setting=("mail_collection", (mail_id, collected, collect_date)),
        response_values=response_values,
    )


def _handle_collection_detail(
    connection, frame: ClientFrame, catalog, request: dict
) -> tuple:
    mail_id = request.get("mail_id")
    if mail_id not in catalog.allowed_mail_ids:
        _reject(connection, frame, "local_mail_collection_not_owned")
    _catalog, settings = _settings_snapshot(connection, frame)
    record = settings["mail_collection"].get(str(mail_id))
    if type(record) is not dict or record.get("collected") is not True:
        _reject(connection, frame, "local_mail_collection_not_collected")
    detail = catalog.detail(mail_id, collected=True)
    if detail is None:
        _reject(connection, frame, "local_collect_mail_detail_unavailable")
    return connection._encode_owned_rpc_reply(
        frame,
        30023,
        "p30_pb.sc_30023",
        "local_collect_mail_detail_served",
        response_values={"result": 0, "detail_info": detail},
    )


def _handle_favorite(connection, frame: ClientFrame, command: int, request: dict) -> tuple:
    hero_id = request.get("hero_id")
    if type(hero_id) is not int or hero_id not in connection._owned_hero_ids():
        _reject(connection, frame, "local_hero_favorite_not_owned")
    enabled = command == 14106
    if enabled:
        response_command, response_message = 14107, "p14_pb.sc_14107"
        event_code = "owned_hero_favorited"
    else:
        response_command, response_message = 14109, "p14_pb.sc_14109"
        event_code = "owned_hero_unfavorited"
    return connection._encode_owned_rpc_reply(
        frame,
        response_command,
        response_message,
        event_code,
        setting=("favorite", (hero_id, enabled)),
    )


def handle_navigation_rpc(connection, frame: ClientFrame):
    """Handle one recognized bounded navigation RPC, otherwise return None."""
    if (
        not isinstance(frame, ClientFrame)
        or type(frame.command) is not int
        or frame.command not in _HANDLERS
    ):
        return None
    catalog, _settings = _settings_snapshot(connection, frame)
    message, code, fields = _HANDLERS[frame.command]
    request = connection._decode_owned_rpc(frame, message, code, set(fields))
    if frame.command == 30002:
        return _handle_mail_list(connection, frame, catalog)
    if frame.command == 30008:
        return _handle_mail_detail(connection, frame, catalog, request)
    if frame.command == 30020:
        return _handle_collection_list(connection, frame, catalog)
    if frame.command == 30014:
        return _handle_collection_toggle(connection, frame, catalog, request)
    if frame.command == 30022:
        return _handle_collection_detail(connection, frame, catalog, request)
    return _handle_favorite(connection, frame, frame.command, request)


__all__ = [
    "MAX_CATALOG_BYTES",
    "MAX_COLLECT_MAIL_COUNT",
    "MAX_MAIL_COUNT",
    "NavigationCatalog",
    "handle_navigation_rpc",
]
