"""Serve a small hash-bound local H07 mail and favorite contract."""
from __future__ import annotations

from copy import deepcopy
from copy import copy as shallow_copy
from itertools import batched
import hashlib
import json
import math
import re
import threading
import weakref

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

    def __deepcopy__(self, memo):
        # Catalog instances are immutable once constructed. In particular,
        # Codec contains mappingproxy tables that cannot be copied; replay
        # checkpoints may safely retain the catalog identity as read-only.
        memo[id(self)] = self
        return self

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
        if type(value) is not dict:
            _fail("navigation-catalog-shape-invalid")
        version = value.get("format_version")
        if type(version) is not int or version not in (1, 2, 3, 4):
            _fail("navigation-catalog-version-invalid")
        expected_keys = (_CATALOG_KEYS - {"capture_sha256", "decoded_sha256"} |
                         {"initialization_policy_sha256", "preset_sha256"}) if version == 4 else _CATALOG_KEYS
        if version == 2 or version == 3 and "additional_mails" in value:
            expected_keys = expected_keys | {"additional_mails"}
        if version == 3:
            expected_keys = expected_keys | {"backhome_details"}
        if version == 4 and 'backhome_details' in value:
            expected_keys = expected_keys | {'backhome_details'}
            if type(value['backhome_details']) is not dict or value['backhome_details'].get('format_version') != 2:
                _fail('navigation-backhome-details-invalid')
        if set(value) != expected_keys:
            _fail("navigation-catalog-shape-invalid")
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
            or any(not _valid_hash(value[key]) for key in
                   (("initialization_policy_sha256", "preset_sha256") if version == 4
                    else ("capture_sha256", "decoded_sha256")))
        ):
            _fail("navigation-catalog-binding-invalid")

        inbox_value = value["inbox"]
        if type(inbox_value) is not dict or set(inbox_value) != {"mail_list", "total_num"}:
            _fail("navigation-catalog-inbox-invalid")
        inbox = _roundtrip(codec, "p30_pb.sc_30003", inbox_value)
        if version == 4:
            inbox.setdefault("mail_list", [])
        original_mail_list = inbox_value["mail_list"]
        total_num = inbox.get("total_num")
        if (
            type(original_mail_list) is not list
            or not (0 if version == 4 else 1) <= len(original_mail_list) <= MAX_MAIL_COUNT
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
        self._codec = codec
        self._capture_sha256 = value.get("capture_sha256")
        self._decoded_sha256 = value.get("decoded_sha256")
        self._inbox = deepcopy(inbox)
        self._mail_ids = frozenset(inbox_by_id)
        self._initial_mail_reads = frozenset(
            item["id"] for item in inbox["mail_list"] if item["read_flag"] == 2
        )
        self._details = details
        self._collect_details = collect_details
        self._wire_perpetual_mail_ids = set()
        if "additional_mails" in value:
            self._add_bound_mails(codec, value["additional_mails"])
        self._wire_perpetual_mail_ids = frozenset(self._wire_perpetual_mail_ids)
        self._backhome_details = None
        if version == 3 or version == 4 and 'backhome_details' in value:
            from v5_server.business.h08_backhome_details import BackhomeDetailsCatalog
            try:
                self._backhome_details = BackhomeDetailsCatalog(
                    value["backhome_details"], codec=codec, seed_records=seed_records,
                    seed_sha256=seed_sha256, session_config_sha256=session_config_sha256,
                    schema_sha256=schema_sha256,
                )
            except (ValueError, CodecError):
                _fail("navigation-backhome-details-invalid")

    @property
    def backhome_details(self):
        """Return the independently validated, read-only home detail catalog."""
        return self._backhome_details

    def _add_bound_mails(self, codec, additions):
        """Add explicitly bound mail samples after validating the base seed."""
        from v5_server.business.h07_mail_attachments import validate_mail_rewards
        if type(additions) is not list or not 1 <= len(additions) <= 16:
            _fail("navigation-additional-mails-invalid")
        if len(self._mail_ids) + len(additions) > MAX_MAIL_COUNT:
            _fail("navigation-additional-mails-invalid")
        for addition in additions:
            if type(addition) is not dict:
                _fail("navigation-additional-mail-source-invalid")
            if set(addition) == {"capture_sha256", "decoded_sha256", "summary", "detail"}:
                source_kind = "capture"
                if (not _valid_hash(addition["capture_sha256"])
                        or not _valid_hash(addition["decoded_sha256"])):
                    _fail("navigation-additional-mail-source-invalid")
            elif set(addition) == {"source", "fixture_sha256", "summary", "detail"}:
                source_kind = addition["source"]
                if addition["source"] != "local-test-fixture" or not _valid_hash(addition["fixture_sha256"]):
                    _fail("navigation-additional-mail-source-invalid")
                fixture = json.dumps({"summary": addition["summary"], "detail": addition["detail"]},
                                     sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
                if hashlib.sha256(fixture).hexdigest() != addition["fixture_sha256"]:
                    _fail("navigation-additional-mail-source-invalid")
            else:
                _fail("navigation-additional-mail-source-invalid")
            normalized = _roundtrip(codec, "p30_pb.sc_30003", {
                "mail_list": [addition["summary"]], "total_num": 1,
            })
            item = normalized["mail_list"][0]
            mail_id = item.get("id")
            if (not _positive_uint64(mail_id) or mail_id in self._mail_ids
                    or item.get("attach_flag") != 1 or item.get("read_flag") not in (1, 2)
                    or item.get("star_state") != 0
                    or type(item.get("date")) is not int or not 1 <= item["date"] <= _UINT32_MAX
                    or type(item.get("timeout_timestamp")) is not int
                    or not 0 <= item["timeout_timestamp"] <= _UINT32_MAX
                    or (item["timeout_timestamp"] != 0 and item["timeout_timestamp"] <= item["date"])):
                _fail("navigation-additional-mail-policy-invalid")
            detail = self._detail_map(codec, [addition["detail"]], {mail_id: item})[mail_id]
            try:
                summary_rewards = validate_mail_rewards(item.get("attachment_list"))
                detail_rewards = validate_mail_rewards(detail.get("attachment_list"))
            except ValueError:
                _fail("navigation-additional-mail-rewards-invalid")
            if summary_rewards != detail_rewards:
                _fail("navigation-additional-mail-rewards-mismatch")
            self._inbox["mail_list"].append(deepcopy(item))
            self._inbox["total_num"] += 1
            self._mail_ids = self._mail_ids | {mail_id}
            if item["read_flag"] == 2:
                self._initial_mail_reads = self._initial_mail_reads | {mail_id}
            self._details[mail_id] = deepcopy(detail)
            self._collect_details[mail_id] = deepcopy(detail)
            if source_kind == "local-test-fixture" and item["timeout_timestamp"] == 0:
                # The client expires every timestamp <= server time, including zero.
                # Keep zero as the immutable local storage/replay value; only project
                # explicit local perpetual fixtures to a fixed far-future wire value.
                self._wire_perpetual_mail_ids.add(mail_id)

    @staticmethod
    def _minimum_message(codec, message: str, depth: int = 0) -> dict:
        if depth > 32:
            _fail("gm-mail-schema-invalid")
        result = {}
        for field in codec.messages[message]:
            if field.label != "required":
                continue
            if field.ref is not None:
                result[field.name] = NavigationCatalog._minimum_message(codec, field.ref, depth + 1)
            elif field.type in ("string", "bytes"):
                result[field.name] = "" if field.type == "string" else b""
            elif field.type == "bool":
                result[field.name] = False
            elif field.type in ("float", "double"):
                result[field.name] = 0.0
            else:
                result[field.name] = 0
        return result

    def _append_gm_mail(self, transaction: dict) -> None:
        from v5_server.business.h08_gm import validate_intent
        try:
            validate_intent(transaction)
        except ValueError:
            _fail("gm-mail-ledger-invalid")
        from v5_server.business.h09_birthday_mail import (
            TEMPLATE_ID, is_official_birthday_transaction,
        )
        mail_template_id = (
            TEMPLATE_ID if is_official_birthday_transaction(transaction) else 0
        )
        mail_id = transaction["mail_id"]
        if mail_id in self._mail_ids or len(self._inbox["mail_list"]) >= MAX_MAIL_COUNT + 100:
            _fail("gm-mail-catalog-limit")
        attachments = [{"id": row["id"], "number": row["num"]}
                       for row in transaction["attachments"]]
        summary = self._minimum_message(self._codec, "p30_pb.mail_sigle")
        summary.update({
            "id": mail_id,
            "date": transaction["created_at"],
            "title": transaction["title"],
            "attach_flag": 1 if attachments else 2,
            "read_flag": 1,
            "attachment_list": deepcopy(attachments),
            "timeout_timestamp": transaction["deadline"],
            "star_state": 0,
            "mail_template_id": mail_template_id,
        })
        detail = {
            "id": mail_id,
            "content_list": [{"content_type": 2, "text": transaction["body"]}],
            "attachment_list": deepcopy(attachments),
            "sender": transaction["sender"],
            "mail_template_id": mail_template_id,
            "sender_format": [],
            "content_format": [],
            "i18n_info": [],
            "link_param": [],
        }
        try:
            encoded_summary = self._codec.encode("p30_pb.sc_30003", {
                "mail_list": [summary], "total_num": 1,
            })
            normalized_summary = self._codec.decode("p30_pb.sc_30003", encoded_summary)["mail_list"][0]
            encoded_detail = self._codec.encode("p30_pb.mail_detail", detail)
            normalized_detail = self._codec.decode("p30_pb.mail_detail", encoded_detail)
            if (self._codec.encode("p30_pb.sc_30003", {"mail_list": [normalized_summary], "total_num": 1})
                    != encoded_summary
                    or self._codec.encode("p30_pb.mail_detail", normalized_detail) != encoded_detail):
                _fail("gm-mail-schema-invalid")
            if attachments:
                from v5_server.business.h07_mail_attachments import validate_mail_rewards
                if validate_mail_rewards(normalized_summary.get("attachment_list")) != \
                        validate_mail_rewards(normalized_detail.get("attachment_list")):
                    _fail("gm-mail-rewards-invalid")
        except InitializationError:
            raise
        except Exception:
            _fail("gm-mail-schema-invalid")
        self._inbox["mail_list"].append(deepcopy(normalized_summary))
        self._inbox["total_num"] += 1
        self._mail_ids = frozenset(set(self._mail_ids) | {mail_id})
        self._details[mail_id] = deepcopy(normalized_detail)
        self._collect_details[mail_id] = deepcopy(normalized_detail)

    def with_gm(self, settings: dict):
        """Return a stable detached catalog clone with validated GM mail rows."""
        transactions = settings.get("role_transactions") if type(settings) is dict else None
        if type(transactions) is not list and transactions is not None:
            if type(transactions).__module__ != "v5_server.business.h09_history":
                _fail("gm-settings-invalid")
            from v5_server.business.h09_history import HistoryView
            if not isinstance(transactions, HistoryView):
                _fail("gm-settings-invalid")
            from v5_server.business.h09_runtime_state import lookup_runtime
            runtime = lookup_runtime(transactions)
            if runtime is None:
                _fail("gm-settings-invalid")
            return runtime.catalog_for(settings)
        if type(settings) is not dict or type(settings.get("role_transactions")) is not list:
            _fail("gm-settings-invalid")
        transactions = settings["role_transactions"]
        gm_rows = [row for row in transactions if type(row) is dict and row.get("kind") == "gm_mail"]
        if not gm_rows:
            return self
        from v5_server.business.h08_gm import validate_intent
        try:
            for row in gm_rows:
                validate_intent(row)
        except ValueError:
            _fail("gm-mail-ledger-invalid")
        keys = tuple((row["mail_id"], row["payload_sha256"], row["operation_id"],
                      row["created_at"], row["deadline"], row["timestamp"])
                     for row in gm_rows)
        with _GM_CATALOG_CACHE_LOCK:
            by_key = _GM_CATALOG_CACHE.setdefault(self, {})
            cached = by_key.get(keys)
            if cached is not None:
                return cached
            source = self
            prefix_len = 0
            for length in range(len(keys) - 1, 0, -1):
                prefix = by_key.get(keys[:length])
                if prefix is not None:
                    source = prefix
                    prefix_len = length
                    break
            result = shallow_copy(source)
            result._inbox = deepcopy(source._inbox)
            result._mail_ids = frozenset(source._mail_ids)
            result._initial_mail_reads = frozenset(source._initial_mail_reads)
            result._details = deepcopy(source._details)
            result._collect_details = deepcopy(source._collect_details)
            result._wire_perpetual_mail_ids = frozenset(source._wire_perpetual_mail_ids)
            for transaction in gm_rows[prefix_len:]:
                result._append_gm_mail(transaction)
            by_key[keys] = result
            return result

    def attachment_claim_rule(self, mail_id):
        """Return a private immutable rule; reward calculation stays server-side."""
        item = next((row for row in self._inbox["mail_list"] if row["id"] == mail_id), None)
        return None if item is None else deepcopy(item)

    def _claimed_attachment_ids(self, settings, *, candidates=None):
        indexed = self._indexed_mail_ids(settings, "mail-attachment-claimed", "mail_attachment_claim", candidates)
        if indexed is not None:
            return indexed
        return {row["target_id"] for row in settings.get("role_transactions", [])
                if row.get("kind") == "mail_attachment_claim"}

    def deleted_mail_ids(self, settings, *, candidates=None):
        indexed = self._indexed_mail_ids(settings, "mail-deleted", "mail_delete", candidates)
        if indexed is not None:
            return indexed
        return {row["target_id"] for row in settings.get("role_transactions", [])
                if type(row) is dict and row.get("kind") == "mail_delete"}

    @staticmethod
    def _indexed_mail_ids(settings, namespace, kind, candidates=None):
        transactions = settings.get("role_transactions", [])
        if type(transactions) is list:
            return None
        if type(transactions).__module__ != "v5_server.business.h09_history":
            return None
        from v5_server.business.h09_history import HistoryView
        if not isinstance(transactions, HistoryView):
            return None
        backend = getattr(transactions._reader, "__self__", None)
        if backend is None or backend.heads.get("role") != transactions.head:
            _fail("navigation-settings-invalid")
        pending = {row["target_id"] for row in transactions.iter_pending()
                   if type(row) is dict and row.get("kind") == kind}
        index = backend.index_set(namespace)
        if candidates is not None:
            for batch in batched(candidates, 128):
                present = index.get_many(batch)
                pending.update(key for key, exists in zip(batch, present, strict=True) if exists)
            return pending
        class Membership:
            def __contains__(self, value):
                return value in pending or value in index
        return Membership()

    def delete_source_eligible(self, mail_id):
        item = self.attachment_claim_rule(mail_id)
        detail = self.detail(mail_id)
        return (type(item) is dict and type(detail) is dict
                and item.get("attach_flag") in (0, 2)
                and item.get("mail_template_id") == 0
                and detail.get("mail_template_id") == 0
                and not item.get("attachment_list", [])
                and not detail.get("attachment_list", []))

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

    def _saved_read_ids(self, settings: object) -> set[int]:
        if type(settings) is not dict:
            _fail("navigation-settings-invalid")
        saved = settings.get("mail_reads")
        if (
            type(saved) is not list
            or any(type(mail_id) is not int or mail_id not in self._mail_ids for mail_id in saved)
            or len(saved) != len(set(saved))
        ):
            _fail("navigation-settings-invalid")
        return set(saved) | self._initial_mail_reads

    def _read_ids(self, settings: object) -> set[int]:
        read_ids = self._saved_read_ids(settings)
        claimed = self._claimed_attachment_ids(settings)
        if type(claimed) is set:
            return read_ids | claimed
        return read_ids | {mail_id for mail_id in self._mail_ids if mail_id in claimed}

    def effective_timeout_timestamp(self, mail_id: int) -> int | None:
        """Return the deadline sent to the client, including fixture-only overlay."""
        if type(mail_id) is not int or mail_id not in self._mail_ids:
            return None
        source = next((item for item in self._inbox["mail_list"] if item["id"] == mail_id), None)
        if source is None:
            return None
        if mail_id in self._wire_perpetual_mail_ids:
            return _UINT32_MAX
        return source["timeout_timestamp"]

    def is_mail_expired(self, mail_id: int, now: int) -> bool | None:
        """Return the client-visible expiry state; None means the ID is unknown."""
        if type(now) is not int or not 1 <= now <= _UINT32_MAX:
            _fail("navigation-clock-invalid")
        timeout_timestamp = self.effective_timeout_timestamp(mail_id)
        return None if timeout_timestamp is None else timeout_timestamp <= now

    def _visible_mail(self, settings, now):
        if now is not None and (type(now) is not int or not 1 <= now <= _UINT32_MAX):
            _fail("navigation-clock-invalid")
        deleted = self.deleted_mail_ids(settings, candidates=self._mail_ids)
        for source in self._inbox["mail_list"]:
            mail_id = source["id"]
            deadline = _UINT32_MAX if mail_id in self._wire_perpetual_mail_ids else source["timeout_timestamp"]
            if (now is not None and deadline <= now) or mail_id in deleted:
                continue
            yield source, deadline

    def render_summary(self, settings: dict, *, now: int | None = None) -> dict:
        read_ids = self._saved_read_ids(settings)
        claimed = self._claimed_attachment_ids(settings, candidates=self._mail_ids - read_ids)
        total = unread = 0
        for source, _ in self._visible_mail(settings, now):
            total += 1
            mail_id = source["id"]
            if mail_id not in read_ids and mail_id not in claimed:
                unread += 1
        return {"total_number": total, "unread_number": unread}

    def render_inbox(self, settings: dict, *, now: int | None = None) -> dict:
        read_ids = self._saved_read_ids(settings)
        claimed = self._claimed_attachment_ids(settings, candidates=self._mail_ids)
        mail_list = []
        for source, deadline in self._visible_mail(settings, now):
            item = deepcopy(source)
            is_claimed = item["id"] in claimed
            item["read_flag"] = 2 if is_claimed or item["id"] in read_ids else 1
            if is_claimed:
                item["attach_flag"] = 2
            item["timeout_timestamp"] = deadline
            mail_list.append(item)
        return {"mail_list": mail_list, "total_num": len(mail_list)}

    def render_collection(self, settings: dict) -> dict:
        if type(settings) is not dict:
            _fail("navigation-settings-invalid")
        source = settings.get("mail_collection")
        if type(source) is not dict:
            _fail("navigation-settings-invalid")
        collected = []
        deleted = self.deleted_mail_ids(settings)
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
            if not state["collected"] or int(mail_key) in deleted:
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


_GM_CATALOG_CACHE = weakref.WeakKeyDictionary()
_GM_CATALOG_CACHE_LOCK = threading.RLock()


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
    if getattr(plan, "_role_transactions_enabled", False):
        try:
            catalog = catalog.with_gm(settings)
        except Exception:
            connection._reject(frame.command, "navigation-settings-invalid")
    return catalog, settings


def _reject(connection, frame: ClientFrame, code: str) -> None:
    connection._reject(frame.command, code)


def _handle_mail_list(connection, frame: ClientFrame, catalog, settings, now=None) -> tuple:
    if now is None:
        plan = getattr(connection, "_plan", None)
        now = plan._now() if plan is not None else None
    values = catalog.render_inbox(settings, now=now)
    return connection._encode_owned_rpc_reply(
        frame,
        30003,
        "p30_pb.sc_30003",
        "local_mail_list_served",
        response_values=values,
    )


def _handle_mail_detail(connection, frame: ClientFrame, catalog, settings, request: dict, now=None) -> tuple:
    mail_id = request.get("id")
    if mail_id not in catalog.allowed_mail_ids or mail_id in catalog.deleted_mail_ids(settings):
        _reject(connection, frame, "local_mail_detail_not_owned")
    if now is None:
        plan = getattr(connection, "_plan", None)
        now = plan._now() if plan is not None else None
    if now is not None and catalog.is_mail_expired(mail_id, now) is True:
        return connection._encode_owned_rpc_reply(
            frame,
            30009,
            "p30_pb.sc_30009",
            "local_mail_detail_expired",
            response_values={"result": 2},
        )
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


def _handle_collection_list(connection, frame: ClientFrame, catalog, settings) -> tuple:
    values = catalog.render_collection(settings)
    return connection._encode_owned_rpc_reply(
        frame,
        30021,
        "p30_pb.sc_30021",
        "local_collect_mail_list_served",
        response_values=values,
    )


def _handle_collection_toggle(
    connection, frame: ClientFrame, catalog, settings, request: dict, now=None
) -> tuple:
    mail_id, opt = request.get("mail_id"), request.get("opt")
    if mail_id not in catalog.allowed_mail_ids or mail_id in catalog.deleted_mail_ids(settings):
        _reject(connection, frame, "local_mail_collection_not_owned")
    if type(opt) is not int or opt not in (0, 1):
        _reject(connection, frame, "local_mail_collection_option_unsupported")
    current = settings["mail_collection"].get(
        str(mail_id), {"collected": False, "collect_date": 0}
    )
    if type(current) is not dict:
        _reject(connection, frame, "navigation-settings-invalid")
    collected = opt == 1
    collection = catalog.render_collection(settings)
    already_collected = current.get("collected") is True
    if now is None and collected:
        plan = getattr(connection, "_plan", None)
        now = plan._now() if plan is not None else None
    if collected and now is not None and catalog.is_mail_expired(mail_id, now) is True:
        return connection._encode_owned_rpc_reply(
            frame,
            30015,
            "p30_pb.sc_30015",
            "local_mail_collection_expired",
            response_values={"result": 2},
        )
    if (
        collected
        and not already_collected
        and collection["collect_total_num"] >= MAX_COLLECT_MAIL_COUNT
    ):
        _reject(connection, frame, "navigation-collection-limit-exceeded")
    if collected:
        collect_date = current.get("collect_date", 0) if already_collected else 0
        if collect_date == 0:
            collect_date = now if now is not None else connection._plan._now()
        if type(collect_date) is not int or not 1 <= collect_date <= _UINT32_MAX:
            _reject(connection, frame, "mail_collection_clock_invalid")
        mailbox = next(
            (item for item in catalog.render_inbox(settings, now=now)["mail_list"] if item["id"] == mail_id),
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
    connection, frame: ClientFrame, catalog, settings, request: dict
) -> tuple:
    mail_id = request.get("mail_id")
    if mail_id not in catalog.allowed_mail_ids or mail_id in catalog.deleted_mail_ids(settings):
        _reject(connection, frame, "local_mail_collection_not_owned")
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
    catalog, settings = _settings_snapshot(connection, frame)
    message, code, fields = _HANDLERS[frame.command]
    request = connection._decode_owned_rpc(frame, message, code, set(fields))
    if frame.command == 30002:
        now = connection._plan._now()
        return _handle_mail_list(connection, frame, catalog, settings, now)
    if frame.command == 30008:
        now = connection._plan._now()
        return _handle_mail_detail(connection, frame, catalog, settings, request, now)
    if frame.command == 30020:
        return _handle_collection_list(connection, frame, catalog, settings)
    if frame.command == 30014:
        now = connection._plan._now()
        return _handle_collection_toggle(connection, frame, catalog, settings, request, now)
    if frame.command == 30022:
        return _handle_collection_detail(connection, frame, catalog, settings, request)
    return _handle_favorite(connection, frame, frame.command, request)


__all__ = [
    "MAX_CATALOG_BYTES",
    "MAX_COLLECT_MAIL_COUNT",
    "MAX_MAIL_COUNT",
    "NavigationCatalog",
    "handle_navigation_rpc",
]
