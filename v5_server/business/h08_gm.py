"""Bounded GM-authored local mail and native friend-chat messages.

All durable effects use the session's format-v7 role transaction ledger. This
module does not contact an AI service, alter the frozen seed, or add a writer.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
import unicodedata
import uuid

from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h08_mail_catalog import (
    CATALOG_SHA256, DISPLAY_ITEMS, ITEM_NAMES as _ITEM_NAMES,
)


PROVIDER_COMMAND = 19001
DEPENDENCY_PROVIDER_COMMANDS = (14009, 32009)
TRANSACTION_KINDS = frozenset({"gm_mail", "gm_message", "gm_chat_read"})
RPC_SPECS = {}
RESULT_ONLY_RESPONSE = True
NO_TASK_EFFECT = True
NOTIFY_PROVIDER = False

UPSTREAM_PERIPHERAL_SHA256 = "801c40fde307b7c1fa4d2a52504417c36639068a2f1d5e0e48a824e1b6da0456"
UPSTREAM_MAIL_SERVICE_SHA256 = "e48dd1330cbb9b57d60ca1981270f24f83d8463ddbef59306461e5d2d021303c"
CHAT_BUNDLE_SHA256 = "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019"
ROSTER_SHA256 = "664d7d0333417707bbe262588927e63e0b0c12461f177a76443e2ed35991bd18"
ITEM_CONFIG_SHA256 = "dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09"
PLAYER_ACTION_SHA256 = "33e0ca65184c89e41746fc9a1fd18d61fa9a753d1f5d9cdd8216e93a813f2834"

GM_MAIL_ID_BASE = 0xF0000000
GM_MESSAGE_ID_BASE = 0xE0000000
GM_ID_RESERVE_COUNT = 1_000_000
MAX_GM_AUTHORED_RECORDS = 100
MAX_CHAT_HISTORY_RECORDS = 1024
MAX_CHAT_TEXT_CHARS = 1000
MAX_CHAT_TEXT_BYTES = 4000
MAX_MAIL_TITLE_CHARS = 80
MAX_MAIL_SENDER_CHARS = 40
MAX_MAIL_ATTACHMENTS = 12
MAX_MAIL_ATTACHMENT_NUM = 1_000_000
MAX_INIT_CHAT_BATCH = 50
MAX_INIT_NOTIFICATIONS = 64
MAX_SERVER_BODY_BYTES = 65537 - 11
_UINT32_MAX = 0xFFFFFFFF
_UINT64_MAX = 0xFFFFFFFFFFFFFFFF
_UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\Z", re.ASCII)
_HASH_RE = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)


# The pinned roster is reduced to public display fields; prompt and greeting
# content are intentionally absent. It is filled with ASCII-escaped JSON below.
_ROSTER_JSON = r'''[{"char_id":90001001,"char_name":"\u6d77\u62c9","avatar_icon":2111941,"icon_frame":2001,"chat_bubble":9008,"info_background":4006,"level":80,"sign":"","ip_location":"\u6b27\u83ab\u83f2\u65af","hero_ids":[1094,1194]},{"char_id":90001002,"char_name":"\u8587\u513f\u4e39\u8482","avatar_icon":2110841,"icon_frame":2001,"chat_bubble":9001,"info_background":4004,"level":80,"sign":"","ip_location":"\u7b2c\u4e5d\u90e8\u95e8","hero_ids":[1084,1184,1284]},{"char_id":90001003,"char_name":"\u5927\u56fd\u4e3b","avatar_icon":2110661,"icon_frame":2001,"chat_bubble":9006,"info_background":4007,"level":80,"sign":"","ip_location":"\u7b39\u6ce2","hero_ids":[1066,1166]},{"char_id":90001004,"char_name":"\u5e9a\u8fb0","avatar_icon":2110761,"icon_frame":2001,"chat_bubble":9011,"info_background":4003,"level":80,"sign":"","ip_location":"\u865a\u6052","hero_ids":[1076]},{"char_id":90001005,"char_name":"\u9675\u5149","avatar_icon":2110751,"icon_frame":2001,"chat_bubble":9011,"info_background":4003,"level":80,"sign":"","ip_location":"\u865a\u6052","hero_ids":[1075]},{"char_id":90001006,"char_name":"\u5965\u897f\u91cc\u65af","avatar_icon":2110111,"icon_frame":2001,"chat_bubble":9009,"info_background":4008,"level":80,"sign":"","ip_location":"\u5c3c\u7f57","hero_ids":[1011,1111,1211]},{"char_id":90001007,"char_name":"\u6258\u5c14","avatar_icon":2110281,"icon_frame":2001,"chat_bubble":9010,"info_background":4004,"level":80,"sign":"","ip_location":"\u5723\u6811","hero_ids":[1028]},{"char_id":90001008,"char_name":"\u767d\u6cfd","avatar_icon":2110121,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u79d1\u5c14\u76d6","hero_ids":[1012]},{"char_id":90001009,"char_name":"\u963f\u4fee\u7f57","avatar_icon":2110131,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u540c\u670d","hero_ids":[1013]},{"char_id":90001010,"char_name":"\u585e\u8d6b\u9ea6\u7279","avatar_icon":2110151,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u79d1\u5c14\u76d6","hero_ids":[1015]},{"char_id":90001011,"char_name":"\u82ad\u4e1d\u7279","avatar_icon":2110171,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u79d1\u5c14\u76d6","hero_ids":[1017]},{"char_id":90001012,"char_name":"\u4f11","avatar_icon":2110191,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u6df1\u7a7a\u4e4b\u773c","hero_ids":[1019,1119]},{"char_id":90001013,"char_name":"\u68b5\u5929","avatar_icon":2110201,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u5f25\u697c\u884d","hero_ids":[1020]},{"char_id":90001014,"char_name":"\u963f\u5c14\u5fd2\u5f25\u65af","avatar_icon":2110211,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u706f\u5854\u9a91\u58eb\u56e2","hero_ids":[1021]},{"char_id":90001015,"char_name":"\u585e\u52d2\u6d85","avatar_icon":2110221,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u661f\u8679\u8bae\u4f1a","hero_ids":[1022]},{"char_id":90001016,"char_name":"\u5229\u7ef4\u5766","avatar_icon":2110271,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u6df1\u7a7a\u4e4b\u773c","hero_ids":[1027,1127]},{"char_id":90001017,"char_name":"\u6d77\u59c6\u8fbe\u5c14","avatar_icon":2110331,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u6df1\u7a7a\u4e4b\u773c","hero_ids":[1033,1133]},{"char_id":90001018,"char_name":"\u74e6\u5409\u7279","avatar_icon":2110341,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u79d1\u5c14\u76d6","hero_ids":[1034]},{"char_id":90001019,"char_name":"\u970d\u5fb7\u5c14","avatar_icon":2110371,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u6df1\u7a7a\u4e4b\u773c","hero_ids":[1037,1137]},{"char_id":90001020,"char_name":"\u8d6b\u62c9","avatar_icon":2110381,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u6b27\u83ab\u83f2\u65af","hero_ids":[1038,1138]},{"char_id":90001021,"char_name":"\u6ce2\u585e\u51ac","avatar_icon":2110391,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u6df1\u7a7a\u4e4b\u773c","hero_ids":[1039,1139]},{"char_id":90001022,"char_name":"\u96c5\u5178\u5a1c","avatar_icon":2110411,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u94c3\u5170\u9a91\u58eb\u56e2","hero_ids":[1041]},{"char_id":90001023,"char_name":"\u54c8\u8fea\u65af","avatar_icon":2110421,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u6b27\u83ab\u83f2\u65af","hero_ids":[1042]},{"char_id":90001024,"char_name":"\u4f0a\u91cc\u4f3d\u5c14","avatar_icon":2110431,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u963f\u5361\u5fb7\u516c\u4f1a","hero_ids":[1043]},{"char_id":90001025,"char_name":"\u8377\u9c81\u65af","avatar_icon":2110441,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u6df1\u7a7a\u4e4b\u773c","hero_ids":[1044]},{"char_id":90001026,"char_name":"\u585e\u5c14\u51ef\u7279","avatar_icon":2110471,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u6df1\u7a7a\u4e4b\u773c","hero_ids":[1047]},{"char_id":90001027,"char_name":"\u524d\u9b3c\u574a\u5929\u72d7","avatar_icon":2111481,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u6df1\u7a7a\u4e4b\u773c","hero_ids":[1148,1048,1248]},{"char_id":90001028,"char_name":"\u4f0a\u90aa\u90a3\u7f8e","avatar_icon":2110491,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u7b39\u6ce2","hero_ids":[1049]},{"char_id":90001029,"char_name":"\u4e30\u524d\u574a\u5929\u72d7","avatar_icon":2110501,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u6df1\u7a7a\u4e4b\u773c","hero_ids":[1050,1150]},{"char_id":90001030,"char_name":"\u7fb2\u548c","avatar_icon":2110531,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u6e38\u79bb\u8005","hero_ids":[1053]},{"char_id":90001031,"char_name":"\u65e0\u5e38","avatar_icon":2110541,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u51a5\u9014\u65c5\u56e2","hero_ids":[1054]},{"char_id":90001032,"char_name":"\u6697\u5fa1\u6d25\u7fbd","avatar_icon":2110551,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u540c\u670d","hero_ids":[1055]},{"char_id":90001033,"char_name":"\u4f3d\u68a8","avatar_icon":2110561,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u5f25\u697c\u884d","hero_ids":[1056,1156]},{"char_id":90001034,"char_name":"\u6267\u660e","avatar_icon":2110611,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u56db\u65b9\u9662","hero_ids":[1061]},{"char_id":90001035,"char_name":"\u91d1\u4e4c","avatar_icon":2110701,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u540c\u670d","hero_ids":[1070,1170]},{"char_id":90001036,"char_name":"\u7984\u826f","avatar_icon":2110721,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u5929\u7984\u8d38\u6613","hero_ids":[1072]},{"char_id":90001037,"char_name":"\u9e9f\u94b0","avatar_icon":2110731,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u56db\u65b9\u9662","hero_ids":[1073]},{"char_id":90001038,"char_name":"\u82f1\u62db","avatar_icon":2110741,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u5929\u7984\u8d38\u6613","hero_ids":[1074]},{"char_id":90001039,"char_name":"\u6b66\u7f57","avatar_icon":2110771,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u5927\u8352\u8fb9\u519b","hero_ids":[1077]},{"char_id":90001040,"char_name":"\u7ef4\u8fbe\u5c14","avatar_icon":2110801,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u6df1\u7a7a\u4e4b\u773c","hero_ids":[1080]},{"char_id":90001041,"char_name":"\u4e1d\u5361\u8482","avatar_icon":2110811,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u6df1\u7a7a\u4e4b\u773c","hero_ids":[1081]},{"char_id":90001042,"char_name":"\u57c3\u514b\u4ec0\u74e6","avatar_icon":2110831,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u6df1\u7a7a\u4e4b\u773c","hero_ids":[1083]},{"char_id":90001043,"char_name":"\u8bd7\u853b\u8482","avatar_icon":2110851,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u6df1\u7a7a\u4e4b\u773c","hero_ids":[1085]},{"char_id":90001044,"char_name":"\u5e15\u5c14\u74e6\u8482","avatar_icon":2110891,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u5f25\u697c\u884d","hero_ids":[1089]},{"char_id":90001045,"char_name":"\u56fd\u5e38\u7acb","avatar_icon":2110931,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u6df1\u7a7a\u4e4b\u773c","hero_ids":[1093]},{"char_id":90001046,"char_name":"\u6258\u7279","avatar_icon":2110951,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u79d1\u5c14\u76d6","hero_ids":[1095]},{"char_id":90001047,"char_name":"\u8d6b\u5c14\u58a8\u65af","avatar_icon":2110961,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u6b27\u83ab\u83f2\u65af","hero_ids":[1096]},{"char_id":90001048,"char_name":"\u4fc4\u5c3c\u91cc\u4f0a","avatar_icon":2110971,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u6b27\u83ab\u83f2\u65af","hero_ids":[1097,1197]},{"char_id":90001049,"char_name":"\u6708\u8bfb","avatar_icon":2110991,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u6df1\u7a7a\u4e4b\u773c","hero_ids":[1099,1199]},{"char_id":90001050,"char_name":"\u5b81\u5e0c\u8fbe","avatar_icon":2200007,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u827e\u56e0\u7d22\u83f2","hero_ids":[10066]},{"char_id":90001051,"char_name":"\u5965\u4e01","avatar_icon":2200102,"icon_frame":2001,"chat_bubble":9001,"info_background":4001,"level":80,"sign":"","ip_location":"\u6df1\u7a7a\u4e4b\u773c","hero_ids":[1029]}]'''
_ROSTER_ROWS = json.loads(_ROSTER_JSON)
_ROSTER_BY_ID = {row["char_id"]: row for row in _ROSTER_ROWS}

RULES_DOCUMENT = {
    "format": 1,
    "provider_command": PROVIDER_COMMAND,
    "transaction_kinds": sorted(TRANSACTION_KINDS),
    "upstream_peripheral_sha256": UPSTREAM_PERIPHERAL_SHA256,
    "upstream_mail_service_sha256": UPSTREAM_MAIL_SERVICE_SHA256,
    "player_action_sha256": PLAYER_ACTION_SHA256,
    "chat_bundle_sha256": CHAT_BUNDLE_SHA256,
    "roster_sha256": ROSTER_SHA256,
    "item_config_sha256": ITEM_CONFIG_SHA256,
    "mail_item_catalog": {str(item_id): name for item_id, name in sorted(_ITEM_NAMES.items())},
    "mail_catalog_sha256": CATALOG_SHA256,
    "schema_sha256": SCHEMA_SHA256,
    "id_ranges": {
        "gm_mail": [GM_MAIL_ID_BASE, GM_MAIL_ID_BASE + GM_ID_RESERVE_COUNT - 1],
        "gm_message": [GM_MESSAGE_ID_BASE, GM_MESSAGE_ID_BASE + GM_ID_RESERVE_COUNT - 1],
    },
    "commands": {
        "19001": "native full friend directory",
        "19029": "native brief friend directory",
        "19034": "player text send, type 1, local echo, no AI call",
        "19036": "channel 2 cache-save acknowledgement for known message IDs only",
        "19039": "native friend message push; chat_bubble required",
    },
    "limits": {
        "gm_authored_records": MAX_GM_AUTHORED_RECORDS,
        "body_chars": MAX_CHAT_TEXT_CHARS,
        "body_utf8_bytes": MAX_CHAT_TEXT_BYTES,
        "mail_title_chars": MAX_MAIL_TITLE_CHARS,
        "mail_sender_chars": MAX_MAIL_SENDER_CHARS,
        "attachments": MAX_MAIL_ATTACHMENTS,
        "attachment_quantity": MAX_MAIL_ATTACHMENT_NUM,
        "mail_expiry_days": [1, 365],
        "chat_history_records": MAX_CHAT_HISTORY_RECORDS,
        "chat_replay_batch": MAX_INIT_CHAT_BATCH,
        "initialization_notifications": MAX_INIT_NOTIFICATIONS,
        "server_frame_body_bytes": MAX_SERVER_BODY_BYTES,
        "settings_store_bytes": 256 * 1024,
        "mail_text_content_type": 2,
    },
    "player_echo_identity": (
        "nick from local provider 23009; icon, icon_frame, and chat_bubble from the current "
        "32009 role projection including persisted profile transactions; Player nickname "
        "fallback only when synthetic legacy seeds omit provider 23009"
    ),
    "initialization_storage_bound": (
        "Persisted records must first fit the strict 256 KiB settings store cap; the "
        "64-notification limit is an additional wire safeguard, while storage constrains "
        "the maximum replay payload earlier for this schema"
    ),
    "effects": "format-v7 typed ledger only; mail claims use the ordinary local mail projector; no AI, external writer, seed rewrite, or account funding on send",
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


class GmError(RuntimeError):
    """Fixed-code failure suitable for the local GM UI boundary."""

    def __init__(self, code: str):
        if type(code) is not str or re.fullmatch(r"gm-[a-z0-9-]{1,60}", code) is None:
            code = "gm-operation-invalid"
        self.code = code
        super().__init__(code)


def _fail(code: str) -> None:
    raise ValueError(f"gm-{code}")


def _uint(value: object, maximum: int = _UINT32_MAX, *, positive: bool = False) -> bool:
    return type(value) is int and (value >= 1 if positive else value >= 0) and value <= maximum


def _canonical_hash(value: object) -> str:
    try:
        raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                         allow_nan=False).encode("ascii")
    except (TypeError, ValueError, UnicodeError, OverflowError):
        _fail("payload-invalid")
    return sha256(raw).hexdigest()


def _normalized_text(value: object, max_chars: int, max_bytes: int, *, nonempty: bool = True) -> str:
    if type(value) is not str:
        _fail("text-invalid")
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    if any(unicodedata.category(char) == "Cc" and char not in "\t\n" for char in value):
        _fail("text-control-character")
    try:
        encoded = value.encode("utf-8", errors="strict")
    except UnicodeError:
        _fail("text-encoding-invalid")
    if len(value) > max_chars or len(encoded) > max_bytes or (nonempty and not value.strip()):
        _fail("text-limit-invalid")
    return value


def _normalize_operation_id(value: object) -> str:
    if type(value) is not str or _UUID_RE.fullmatch(value.lower()) is None:
        _fail("operation-invalid")
    return value.lower()


def _normalize_payload(payload: object) -> dict:
    if type(payload) is not dict or type(payload.get("kind")) is not str:
        _fail("payload-invalid")
    if payload["kind"] == "mail":
        if set(payload) != {"kind", "title", "sender", "body", "expiryDays", "attachments"}:
            _fail("payload-invalid")
        title = _normalized_text(payload["title"], MAX_MAIL_TITLE_CHARS, 800)
        sender = _normalized_text(payload["sender"], MAX_MAIL_SENDER_CHARS, 800)
        body = _normalized_text(payload["body"], MAX_CHAT_TEXT_CHARS, MAX_CHAT_TEXT_BYTES)
        days = payload["expiryDays"]
        attachments = payload["attachments"]
        if type(days) is not int or not 1 <= days <= 365:
            _fail("expiry-invalid")
        if type(attachments) is not list or len(attachments) > MAX_MAIL_ATTACHMENTS:
            _fail("attachments-invalid")
        from v5_server.business.h07_mail_attachments import _PROVIDER_BY_ITEM
        seen = set()
        normalized = []
        for row in attachments:
            if type(row) is not dict or set(row) != {"id", "num"}:
                _fail("attachments-invalid")
            item_id, number = row["id"], row["num"]
            if (not _uint(item_id, positive=True) or item_id not in _PROVIDER_BY_ITEM
                    or type(number) is not int or not 1 <= number <= MAX_MAIL_ATTACHMENT_NUM
                    or item_id in seen):
                _fail("item-unsupported")
            seen.add(item_id)
            normalized.append({"id": item_id, "num": number})
        return {"kind": "mail", "title": title, "sender": sender, "body": body,
                "expiryDays": days, "attachments": normalized}
    if payload["kind"] == "message":
        if set(payload) != {"kind", "characterId", "body"}:
            _fail("payload-invalid")
        character_id = payload["characterId"]
        if not _uint(character_id, positive=True) or character_id not in _ROSTER_BY_ID:
            _fail("character-unsupported")
        body = _normalized_text(payload["body"], MAX_CHAT_TEXT_CHARS, MAX_CHAT_TEXT_BYTES)
        return {"kind": "message", "characterId": character_id, "body": body}
    _fail("payload-invalid")


def _transaction_payload(transaction: dict) -> dict:
    if transaction["kind"] == "gm_mail":
        return {
            "kind": "mail", "title": transaction["title"], "sender": transaction["sender"],
            "body": transaction["body"], "expiryDays": transaction["expiry_days"],
            "attachments": deepcopy(transaction["attachments"]),
        }
    return {"kind": "message", "characterId": transaction["character_id"],
            "body": transaction["body"]}


def validate_intent(transaction: object) -> None:
    if type(transaction) is not dict or type(transaction.get("kind")) is not str:
        _fail("intent-invalid")
    kind = transaction["kind"]
    base = {"kind", "target_id", "items", "timestamp"}
    if kind == "gm_chat_read":
        if (set(transaction) != base or not _uint(transaction.get("target_id"), _UINT64_MAX, positive=True)
                or not _uint(transaction.get("timestamp"), positive=True)
                or type(transaction.get("items")) is not list or transaction["items"] != []
                or not GM_MESSAGE_ID_BASE <= transaction["target_id"] < GM_MESSAGE_ID_BASE + GM_ID_RESERVE_COUNT):
            _fail("chat-ack-invalid")
        return
    if kind == "gm_mail":
        fields = base | {"operation_id", "payload_sha256", "mail_id", "created_at", "expiry_days",
                         "deadline", "title", "sender", "body", "attachments"}
        if (set(transaction) != fields or transaction.get("target_id") != 1
                or type(transaction.get("target_id")) is not int
                or type(transaction.get("items")) is not list or transaction["items"] != []
                or not _uint(transaction.get("timestamp"), positive=True)
                or not _uint(transaction.get("mail_id"), positive=True)
                or not GM_MAIL_ID_BASE <= transaction["mail_id"] < GM_MAIL_ID_BASE + GM_ID_RESERVE_COUNT
                or not _uint(transaction.get("created_at"), positive=True)
                or transaction.get("created_at") > transaction.get("timestamp")
                or type(transaction.get("expiry_days")) is not int
                or not 1 <= transaction["expiry_days"] <= 365
                or not _uint(transaction.get("deadline"), positive=True)
                or transaction["deadline"] != transaction["created_at"] + transaction["expiry_days"] * 86400
                or transaction["deadline"] > _UINT32_MAX):
            _fail("mail-intent-invalid")
        operation_id = _normalize_operation_id(transaction.get("operation_id"))
        payload_hash = transaction.get("payload_sha256")
        if (operation_id != transaction["operation_id"] or type(payload_hash) is not str
                or _HASH_RE.fullmatch(payload_hash) is None):
            _fail("mail-idempotency-invalid")
        payload = _normalize_payload(_transaction_payload(transaction))
        if (_canonical_hash(payload) != transaction["payload_sha256"]
                or transaction["title"] != payload["title"]
                or transaction["sender"] != payload["sender"]
                or transaction["body"] != payload["body"]
                or transaction["attachments"] != payload["attachments"]):
            _fail("mail-payload-hash-mismatch")
        return
    if kind == "gm_message":
        fields = base | {"operation_id", "payload_sha256", "message_id", "character_id", "created_at", "body", "origin"}
        if (set(transaction) != fields or transaction.get("target_id") != 1
                or type(transaction.get("target_id")) is not int
                or type(transaction.get("items")) is not list or transaction["items"] != []
                or not _uint(transaction.get("timestamp"), positive=True)
                or not _uint(transaction.get("message_id"), _UINT64_MAX, positive=True)
                or not GM_MESSAGE_ID_BASE <= transaction["message_id"] < GM_MESSAGE_ID_BASE + GM_ID_RESERVE_COUNT
                or not _uint(transaction.get("character_id"), positive=True)
                or transaction["character_id"] not in _ROSTER_BY_ID
                or not _uint(transaction.get("created_at"), positive=True)
                or transaction.get("created_at") > transaction.get("timestamp")
                or transaction.get("origin") not in ("gm", "player")):
            _fail("message-intent-invalid")
        operation_id = _normalize_operation_id(transaction.get("operation_id"))
        payload_hash = transaction.get("payload_sha256")
        if (operation_id != transaction["operation_id"] or type(payload_hash) is not str
                or _HASH_RE.fullmatch(payload_hash) is None):
            _fail("message-idempotency-invalid")
        body = _normalized_text(transaction.get("body"), MAX_CHAT_TEXT_CHARS, MAX_CHAT_TEXT_BYTES)
        payload = {"kind": "message", "characterId": transaction["character_id"], "body": body}
        if body != transaction["body"] or _canonical_hash(payload) != transaction["payload_sha256"]:
            _fail("message-payload-hash-mismatch")
        return
    _fail("transaction-kind-invalid")


def validate_transaction(transaction: object) -> None:
    validate_intent(transaction)


def validate_ledger(transactions: object, *, base_mail_ids: set[int] | None = None) -> None:
    if type(transactions) is not list or len(transactions) > MAX_CHAT_HISTORY_RECORDS:
        _fail("ledger-invalid")
    base_mail_ids = set() if base_mail_ids is None else set(base_mail_ids)
    prior_timestamp = 0
    operation_ids = set()
    mail_ids = set()
    message_ids = set()
    acked = set()
    gm_authored = 0
    for transaction in transactions:
        if type(transaction) is not dict or transaction.get("kind") not in TRANSACTION_KINDS:
            continue
        validate_intent(transaction)
        timestamp = transaction["timestamp"]
        if timestamp < prior_timestamp:
            _fail("ledger-time-invalid")
        prior_timestamp = timestamp
        kind = transaction["kind"]
        if kind == "gm_mail":
            mail_id = transaction["mail_id"]
            if mail_id in mail_ids or mail_id in base_mail_ids:
                _fail("mail-id-conflict")
            mail_ids.add(mail_id)
            if transaction["operation_id"] in operation_ids:
                _fail("operation-duplicate")
            operation_ids.add(transaction["operation_id"])
            gm_authored += 1
        elif kind == "gm_message":
            message_id = transaction["message_id"]
            if message_id in message_ids or transaction["operation_id"] in operation_ids:
                _fail("message-id-conflict")
            message_ids.add(message_id)
            operation_ids.add(transaction["operation_id"])
            if transaction["origin"] == "gm":
                gm_authored += 1
        else:
            message_id = transaction["target_id"]
            if message_id not in message_ids or message_id in acked:
                _fail("chat-ack-target-invalid")
            acked.add(message_id)
        if gm_authored > MAX_GM_AUTHORED_RECORDS:
            _fail("ledger-limit")


def mail_ids_from_ledger(transactions: object) -> set[int]:
    if type(transactions) is not list:
        return set()
    return {row["mail_id"] for row in transactions
            if type(row) is dict and row.get("kind") == "gm_mail" and type(row.get("mail_id")) is int}


def allowed_targets(values: object) -> dict[str, set[int]]:
    return {"gm_mail": {1}, "gm_message": {1}, "gm_chat_read": set()}


class Projector:
    """Validate GM ledger rows without changing player providers or inventory."""

    def __init__(self, values: object = None):
        self._provider = None

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict]:
        validate_intent(transaction)
        if type(balances) is not dict or type(sources) is not dict or balances is sources:
            _fail("projection-inventory-invalid")
        return []

    def render_into(self, values: object) -> dict:
        if type(values) is not dict:
            _fail("render-values-invalid")
        return values


def _seed_values(plan) -> dict:
    seed = getattr(plan, "_seed", None)
    records = seed.get("records") if type(seed) is dict else None
    if type(records) is not list:
        raise GmError("gm-not-ready")
    values = {}
    for row in records:
        if type(row) is dict and type(row.get("command")) is int and type(row.get("values")) is dict:
            values[row["command"]] = row["values"]
    return values


def _plan_user_id(plan) -> int:
    value = getattr(plan, "_gm_user_id", None)
    if not _uint(value, _UINT64_MAX, positive=True):
        raise GmError("gm-not-ready")
    return value


def _owned_hero_ids(plan) -> set[int]:
    provider = _seed_values(plan).get(14009)
    rows = provider.get("hero_info_list") if type(provider) is dict else None
    if type(rows) is not list:
        raise GmError("gm-not-ready")
    result = set()
    for row in rows:
        base = row.get("hero_base_info") if type(row) is dict else None
        hero_id = base.get("id") if type(base) is dict else None
        if not _uint(hero_id, positive=True):
            raise GmError("gm-not-ready")
        result.add(hero_id)
    return result


def _eligible_characters(plan) -> list[dict]:
    owned = _owned_hero_ids(plan)
    result = []
    for row in _ROSTER_ROWS:
        hero_ids = row["hero_ids"]
        if any(hero_id in owned for hero_id in hero_ids):
            result.append(row)
    return result


def _settings_snapshot(plan) -> dict:
    store = getattr(plan, "_settings_store", None)
    if store is None or not getattr(plan, "_role_transactions_enabled", False):
        raise GmError("gm-not-ready")
    try:
        state = store.snapshot()
    except Exception:
        raise GmError("gm-not-ready") from None
    if type(state) is not dict:
        raise GmError("gm-not-ready")
    transactions = state.get("role_transactions")
    if type(transactions) is not list:
        from v5_server.business.h09_history import HistoryView
        if not isinstance(transactions, HistoryView) or _history_backend(transactions) is None:
            raise GmError("gm-not-ready")
    return state


def _history_backend(transactions):
    if type(transactions) is list:
        return None
    from v5_server.business.h09_history import HistoryView
    if not isinstance(transactions, HistoryView):
        raise GmError("gm-not-ready")
    backend = getattr(transactions._reader, "__self__", None)
    if backend is None or backend.heads.get("role") != transactions.head:
        raise GmError("gm-not-ready")
    return backend


def _history_title(transaction: dict) -> str:
    if transaction["kind"] == "gm_mail":
        return transaction["title"]
    return _ROSTER_BY_ID[transaction["character_id"]]["char_name"]


def view(plan) -> dict:
    _plan_user_id(plan)
    settings = _settings_snapshot(plan)
    transactions = settings["role_transactions"]
    backend = _history_backend(transactions)
    if backend is not None:
        rows = backend.index_map("gm-view-order").page(limit=20, reverse=True)
        for key, row in rows:
            if (type(row) is not dict or row.get("kind") not in ("gm_mail", "gm_message")
                    or key != gm_view_key(row)):
                raise GmError("gm-operation-invalid")
        transactions = [row for _, row in reversed(rows)] + list(transactions.iter_pending())
    records = []
    for transaction in transactions:
        if type(transaction) is not dict or transaction.get("kind") not in ("gm_mail", "gm_message"):
            continue
        row_id = transaction.get("mail_id") if transaction["kind"] == "gm_mail" else transaction.get("message_id")
        records.append({"id": row_id, "kind": "mail" if transaction["kind"] == "gm_mail" else "message",
                        "title": _history_title(transaction), "createdAt": transaction["created_at"],
                        "delivery": "saved"})
    records = sorted(records, key=lambda item: (item["createdAt"], item["id"]))[-20:]
    return {
        "revision": settings["revision"],
        "items": [dict(row) for row in DISPLAY_ITEMS],
        "characters": [{"id": row["char_id"], "name": row["char_name"]}
                       for row in _eligible_characters(plan)],
        "history": records,
    }


def _last_ledger_timestamp(transactions: list[dict]) -> int:
    return transactions[-1]["timestamp"] if transactions else 0


def _allocate_id(base: int, used: set[int]) -> int:
    for row_id in range(base, base + GM_ID_RESERVE_COUNT):
        if row_id not in used:
            return row_id
    raise GmError("gm-ledger-limit")


def initial_gm_indexes(transactions: list[dict], *, base_mail_ids: set[int]) -> list[dict]:
    """Build bounded-query indexes from an already validated legacy ledger offline."""
    validate_ledger(transactions, base_mail_ids=base_mail_ids)
    mail_ids, message_ids = set(base_mail_ids), set()
    mail_high, message_high, authored = GM_MAIL_ID_BASE - 1, GM_MESSAGE_ID_BASE - 1, 0
    pending, display = {}, {}
    for row in transactions:
        kind = row.get("kind")
        if kind == "gm_mail":
            display[gm_view_key(row)] = deepcopy(row)
            if row["mail_id"] != _allocate_id(GM_MAIL_ID_BASE, mail_ids):
                raise GmError("gm-index-id-sequence-invalid")
            mail_ids.add(row["mail_id"])
            mail_high = row["mail_id"]
            authored += 1
        elif kind == "gm_message":
            display[gm_view_key(row)] = deepcopy(row)
            if row["message_id"] != _allocate_id(GM_MESSAGE_ID_BASE, message_ids):
                raise GmError("gm-index-id-sequence-invalid")
            message_ids.add(row["message_id"])
            message_high = row["message_id"]
            pending[f'{row["message_id"]:020d}'] = deepcopy(row)
            authored += int(row["origin"] == "gm")
        elif kind == "gm_chat_read":
            pending.pop(f'{row["target_id"]:020d}', None)
    return [{"namespace": "gm-highwater", "kind": "map",
             "entries": [("mail", mail_high), ("message", message_high), ("authored", authored)]},
            {"namespace": "gm-pending-messages", "kind": "map", "entries": list(pending.items())},
            {"namespace": "gm-view-order", "kind": "map", "entries": list(display.items())}]


def gm_view_key(transaction: dict) -> str:
    kind = transaction.get("kind")
    row_id = transaction.get("mail_id") if kind == "gm_mail" else transaction.get("message_id")
    created = transaction.get("created_at")
    if (kind not in ("gm_mail", "gm_message") or not _uint(created, positive=True)
            or not _uint(row_id, _UINT64_MAX, positive=True)):
        raise GmError("gm-operation-invalid")
    return f"{created:010d}:{row_id:020d}"


def _indexed_next_id(backend, kind, base, reserved=()):
    highwater = backend.index_map("gm-highwater").get(kind)
    if type(highwater) is not int or not base - 1 <= highwater < base + GM_ID_RESERVE_COUNT:
        raise GmError("gm-operation-invalid")
    candidate = highwater + 1
    while candidate in reserved and candidate < base + GM_ID_RESERVE_COUNT:
        candidate += 1
    if candidate >= base + GM_ID_RESERVE_COUNT:
        raise GmError("gm-ledger-limit")
    namespace = "gm-mail-by-id" if kind == "mail" else "gm-message-by-id"
    if candidate in backend.index_map(namespace):
        raise GmError("gm-operation-invalid")
    return candidate


def _base_mail_ids(plan) -> set[int]:
    catalog = getattr(plan, "_navigation_catalog", None)
    if catalog is None:
        raise GmError("gm-not-ready")
    return set(catalog.allowed_mail_ids)


def _message_values(plan, transaction: dict) -> dict:
    character = _ROSTER_BY_ID[transaction["character_id"]]
    if transaction["origin"] == "gm":
        sender_id = character["char_id"]
        profile = {"nick": character["char_name"], "icon": character["avatar_icon"],
                   "icon_frame": character["icon_frame"]}
        chat_bubble = character["chat_bubble"]
        ip_location = character["ip_location"]
        receive_uid = _plan_user_id(plan)
    else:
        user_id = _plan_user_id(plan)
        values = _seed_values(plan)
        seed_profile = values.get(32009)
        if type(seed_profile) is not dict:
            raise GmError("gm-not-ready")
        player = values.get(23009)
        if player is None:
            nick = "Player"
        elif type(player) is dict and type(player.get("nick")) is str:
            nick = player["nick"]
        else:
            raise GmError("gm-not-ready")
        profile = seed_profile
        if getattr(plan, "_role_transactions_enabled", False):
            from v5_server.business.h07_account_snapshot import InitializationError
            from v5_server.business.h07_settings_store import SettingsStoreError
            try:
                now = plan._now()
                settings = plan._settings_store.snapshot()
                _day, _days, balances, sources = plan._daily_sign_snapshot(
                    now, settings, include_role_transactions=False,
                )
                overlays = {}
                plan._role_projection(
                    now, settings, balances, sources,
                    provider_overlays=overlays, provider_commands={32009},
                )
                profile = overlays.get(32009, seed_profile)
            except (InitializationError, SettingsStoreError, ValueError, AttributeError, TypeError):
                raise GmError("gm-profile-projection-invalid") from None
        if type(profile) is not dict:
            raise GmError("gm-not-ready")
        icon, icon_frame, chat_bubble = (
            profile.get("icon"), profile.get("icon_frame"), profile.get("chat_bubble"),
        )
        if not _uint(icon) or any(
                not _uint(value) for value in (icon_frame, chat_bubble)):
            raise GmError("gm-not-ready")
        sender_id = user_id
        profile = {"nick": nick, "icon": icon, "icon_frame": icon_frame}
        ip_location = ""
        receive_uid = character["char_id"]
    if any(not _uint(character[field]) for field in ("avatar_icon", "icon_frame", "chat_bubble")):
        raise GmError("gm-not-ready")
    return {
        "friend_msg_list": [{
            "chat_base_info": {
                "id": sender_id,
                "user_profile_base": profile,
                "type": 1,
                "content": transaction["body"],
                "timestamp": transaction["created_at"],
                "msg_id": transaction["message_id"],
                "ip_location": ip_location,
                "jump_link": "",
                "chat_bubble": chat_bubble,
            },
            "receive_uid": receive_uid,
        }],
    }


def _codec_roundtrip(plan, message: str, values: dict) -> tuple[dict, bytes]:
    codec = getattr(plan, "_codec", None)
    if codec is None:
        raise GmError("gm-not-ready")
    try:
        raw = codec.encode(message, values)
        decoded = codec.decode(message, raw)
        if codec.encode(message, decoded) != raw or len(raw) > MAX_SERVER_BODY_BYTES:
            raise ValueError("wire-shape")
    except Exception:
        raise GmError("gm-operation-invalid") from None
    return decoded, raw


def _codec_roundtrip_unbounded(plan, message: str, values: dict) -> tuple[dict, bytes]:
    """Roundtrip an initialization candidate before applying the frame limit."""
    codec = getattr(plan, "_codec", None)
    if codec is None:
        raise GmError("gm-not-ready")
    try:
        raw = codec.encode(message, values)
        decoded = codec.decode(message, raw)
        if codec.encode(message, decoded) != raw:
            raise ValueError("wire-shape")
    except Exception:
        raise GmError("gm-operation-invalid") from None
    return decoded, raw


def _validate_candidate_projection(plan, settings: dict, now: int) -> None:
    try:
        _day, _days, balances, sources = plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        plan._role_projection(now, settings, balances, sources)
    except Exception as error:
        from v5_server.business.h07_account_snapshot import InitializationError
        from v5_server.business.h07_settings_store import SettingsStoreError
        if isinstance(error, (InitializationError, SettingsStoreError, ValueError)):
            raise GmError("gm-operation-invalid") from None
        raise


def _existing_operation(transactions: list[dict], operation_id: str) -> dict | None:
    backend = _history_backend(transactions)
    if backend is not None:
        for row in transactions.iter_pending():
            if (type(row) is dict and row.get("kind") in ("gm_mail", "gm_message")
                    and row.get("operation_id") == operation_id):
                return row
        from v5_server.business.h09_receipts import canonical_key
        receipt = backend.receipt(canonical_key(["gm_operation", operation_id]))
        if receipt is None:
            return None
        result = receipt["result"]
        if type(result) is not dict or result.get("kind") not in ("gm_mail", "gm_message"):
            raise GmError("gm-operation-invalid")
        return {**result, "operation_id": operation_id}
    return next((row for row in transactions if type(row) is dict
                 and row.get("kind") in ("gm_mail", "gm_message")
                 and row.get("operation_id") == operation_id), None)


def _prepared_receipt(transaction: dict, operation_id: str, revision: int, *, duplicate: bool) -> dict:
    is_mail = transaction["kind"] == "gm_mail"
    return {"operationId": operation_id,
            "id": transaction["mail_id"] if is_mail else transaction["message_id"],
            "kind": "mail" if is_mail else "message", "revision": revision,
            "duplicate": duplicate, "delivery": "next-login"}


def prepare_send(plan, request: object) -> dict:
    _plan_user_id(plan)
    if type(request) is not dict or set(request) != {"expectedRevision", "operationId", "payload"}:
        raise GmError("gm-invalid-request")
    expected_revision = request["expectedRevision"]
    if not _uint(expected_revision, _UINT64_MAX):
        raise GmError("gm-invalid-request")
    operation_id = _normalize_operation_id(request["operationId"])
    try:
        if uuid.UUID(operation_id).version != 4:
            raise ValueError()
    except ValueError:
        raise GmError("gm-invalid-request") from None
    payload = _normalize_payload(request["payload"])
    payload_hash = _canonical_hash(payload)
    settings = _settings_snapshot(plan)
    transactions = settings["role_transactions"]
    backend = _history_backend(transactions)
    existing = _existing_operation(transactions, operation_id)
    if existing is not None:
        if existing["payload_sha256"] != payload_hash:
            raise GmError("gm-idempotency-conflict")
        receipt = _prepared_receipt(existing, operation_id, settings["revision"], duplicate=True)
        return {"receipt": receipt, "transaction": None,
                "expected_revision": settings["revision"], "notifications": []}
    if expected_revision != settings.get("revision"):
        raise GmError("gm-revision-conflict")
    authored = (backend.index_map("gm-highwater").get("authored") if backend is not None else
                sum(1 for row in transactions if type(row) is dict and (
                    row.get("kind") == "gm_mail" or
                    row.get("kind") == "gm_message" and row.get("origin") == "gm")))
    if type(authored) is not int or authored < 0:
        raise GmError("gm-operation-invalid")
    if authored >= MAX_GM_AUTHORED_RECORDS:
        raise GmError("gm-ledger-limit")
    now_fn = getattr(plan, "_now", None)
    try:
        now = now_fn() if callable(now_fn) else int(datetime.now(timezone.utc).timestamp())
    except Exception:
        raise GmError("gm-not-ready") from None
    if not _uint(now, positive=True):
        raise GmError("gm-not-ready")
    timestamp = max(now, _last_ledger_timestamp(transactions))
    if timestamp > _UINT32_MAX:
        raise GmError("gm-operation-invalid")
    candidate = deepcopy(settings)
    notifications = []
    if payload["kind"] == "mail":
        base_ids = _base_mail_ids(plan)
        if backend is None:
            used_ids = mail_ids_from_ledger(transactions) | base_ids
            mail_id = _allocate_id(GM_MAIL_ID_BASE, used_ids)
        else:
            mail_id = _indexed_next_id(backend, "mail", GM_MAIL_ID_BASE, base_ids)
        deadline = now + payload["expiryDays"] * 86400
        if deadline > _UINT32_MAX:
            raise GmError("gm-operation-invalid")
        transaction = {
            "kind": "gm_mail", "target_id": 1, "items": [], "timestamp": timestamp,
            "operation_id": operation_id, "payload_sha256": payload_hash,
            "mail_id": mail_id, "created_at": now, "expiry_days": payload["expiryDays"],
            "deadline": deadline, "title": payload["title"], "sender": payload["sender"],
            "body": payload["body"], "attachments": deepcopy(payload["attachments"]),
        }
        try:
            validate_intent(transaction)
            from v5_server.business.h07_settings_store import _extend_granted_role_targets
            _extend_granted_role_targets(
                {"mail_attachment_claim": set()}, transaction,
            )
        except (ValueError, Exception) as error:
            if isinstance(error, (ValueError, GmError)):
                raise GmError("gm-operation-invalid") from None
            raise
        candidate["role_transactions"].append(transaction)
        _validate_candidate_projection(plan, candidate, now)
        try:
            catalog = plan._navigation_catalog.with_gm(candidate)
            inbox = catalog.render_inbox(candidate, now=now)
            summary = catalog.render_summary(candidate, now=now)
        except Exception:
            raise GmError("gm-operation-invalid") from None
        _codec_roundtrip(plan, "p30_pb.sc_30003", inbox)
        summary, _raw = _codec_roundtrip(plan, "p30_pb.sc_30001", summary)
        notifications.append((30001, "p30_pb.sc_30001", summary))
    else:
        allowed = {row["char_id"] for row in _eligible_characters(plan)}
        if payload["characterId"] not in allowed:
            raise GmError("gm-character-unsupported")
        if backend is None:
            used_ids = {row["message_id"] for row in transactions
                        if type(row) is dict and row.get("kind") == "gm_message"}
            message_id = _allocate_id(GM_MESSAGE_ID_BASE, used_ids)
        else:
            message_id = _indexed_next_id(backend, "message", GM_MESSAGE_ID_BASE)
        transaction = {
            "kind": "gm_message", "target_id": 1, "items": [], "timestamp": timestamp,
            "operation_id": operation_id, "payload_sha256": payload_hash,
            "message_id": message_id, "character_id": payload["characterId"],
            "created_at": now, "body": payload["body"], "origin": "gm",
        }
        validate_intent(transaction)
        candidate["role_transactions"].append(transaction)
        _validate_candidate_projection(plan, candidate, now)
        message_values = _message_values(plan, transaction)
        message_values, _raw = _codec_roundtrip(plan, "p19_pb.sc_19039", message_values)
        notifications.append((19039, "p19_pb.sc_19039", message_values))
    try:
        if backend is None:
            validate_ledger(candidate["role_transactions"], base_mail_ids=_base_mail_ids(plan))
    except ValueError:
        raise GmError("gm-operation-invalid") from None
    receipt = _prepared_receipt(transaction, operation_id, settings["revision"] + 1, duplicate=False)
    return {"receipt": receipt, "transaction": transaction,
            "expected_revision": settings["revision"], "notifications": notifications}


def commit_send(plan, prepared: object) -> dict:
    _plan_user_id(plan)
    if (type(prepared) is not dict or set(prepared) != {"receipt", "transaction", "expected_revision", "notifications"}
            or type(prepared.get("receipt")) is not dict):
        raise GmError("gm-invalid-request")
    receipt = prepared["receipt"]
    if prepared["transaction"] is None:
        if (receipt.get("duplicate") is not True or prepared["notifications"] != []):
            raise GmError("gm-invalid-request")
        return deepcopy(receipt)
    transaction = prepared["transaction"]
    try:
        validate_intent(transaction)
    except ValueError:
        raise GmError("gm-invalid-request") from None
    if (receipt.get("duplicate") is not False
            or receipt.get("operationId") != transaction.get("operation_id")
            or receipt.get("id") != transaction.get("mail_id", transaction.get("message_id"))):
        raise GmError("gm-invalid-request")
    settings = _settings_snapshot(plan)
    existing = _existing_operation(settings["role_transactions"], receipt["operationId"])
    if existing is not None:
        if existing.get("payload_sha256") != transaction.get("payload_sha256"):
            raise GmError("gm-idempotency-conflict")
        return _prepared_receipt(existing, existing["operation_id"], settings["revision"], duplicate=True)
    if settings["revision"] != prepared["expected_revision"]:
        raise GmError("gm-revision-conflict")
    store = plan._settings_store
    try:
        committed = store.commit_role_transactions(
            [transaction], expected_revision=prepared["expected_revision"],
        )
    except Exception as error:
        from v5_server.business.h07_settings_store import SettingsStoreError
        if isinstance(error, SettingsStoreError):
            if "revision-conflict" in error.code:
                raise GmError("gm-revision-conflict") from None
            if "ledger-limit" in error.code:
                raise GmError("gm-ledger-limit") from None
            if "size" in error.code or "too-large" in error.code:
                raise GmError("gm-storage-limit") from None
            raise GmError("gm-operation-invalid") from None
        raise
    return _prepared_receipt(transaction, transaction["operation_id"], committed["revision"], duplicate=False)


def _record_for_message(plan, transaction: dict) -> dict:
    values = _message_values(plan, transaction)
    try:
        return plan._codec.decode("p19_pb.friend_chat_msg_net_rec",
                                  plan._codec.encode("p19_pb.friend_chat_msg_net_rec",
                                                     values["friend_msg_list"][0]))
    except Exception:
        raise GmError("gm-operation-invalid") from None


def _append_directory(plan, command: int, message: str, field: str, rows: list[dict], now: int) -> tuple[int, str, dict]:
    base = _seed_values(plan).get(command)
    value = deepcopy(base) if type(base) is dict else {}
    if field == "friend_list":
        if type(value.get("friend_list", [])) is not list:
            raise GmError("gm-not-ready")
        existing = {row.get("user_id") for row in value.get("friend_list", []) if type(row) is dict}
        value.setdefault("friend_list", [])
        for row in rows:
            if row["user_id"] not in existing:
                value["friend_list"].append(row)
                existing.add(row["user_id"])
        value.setdefault("black_list", [])
        value.setdefault("request_list", [])
    else:
        if type(value.get("brief_friend_list", [])) is not list:
            raise GmError("gm-not-ready")
        existing = {row.get("user_id") for row in value.get("brief_friend_list", []) if type(row) is dict}
        value.setdefault("brief_friend_list", [])
        for row in rows:
            brief = {"user_id": row["user_id"], "timestamp": now}
            if brief["user_id"] not in existing:
                value["brief_friend_list"].append(brief)
                existing.add(brief["user_id"])
        value.setdefault("black_list", [])
        value.setdefault("request_list", [])
    normalized, _raw = _codec_roundtrip(plan, message, value)
    return command, message, normalized


def initialization_notifications(plan) -> list[tuple[int, str, dict]]:
    """Return directories first, then bounded not-yet-acknowledged chat replay."""
    # Older isolated harnesses can construct role-enabled plans without the
    # runtime broker-owned identity field. The live service supplies it before
    # any socket exists; without it, no GM chat provider is projected.
    try:
        _plan_user_id(plan)
    except GmError:
        return []
    settings = _settings_snapshot(plan)
    transactions = settings["role_transactions"]
    now = plan._now()
    if not _uint(now, positive=True):
        raise GmError("gm-not-ready")
    characters = _eligible_characters(plan)
    notifications = []
    if characters:
        full_rows = []
        for character in characters:
            full_rows.append({
                "user_id": character["char_id"],
                "base_info": {"nick": character["char_name"], "icon": character["avatar_icon"],
                              "icon_frame": character["icon_frame"]},
                "online_state": 0,
                "sign": character["sign"],
                "timestamp": now,
                "ip_location": character["ip_location"],
                "level": character["level"],
                "chat_bubble": character["chat_bubble"],
                "info_background": character["info_background"],
            })
        notifications.append(_append_directory(plan, 19001, "p19_pb.sc_19001", "friend_list", full_rows, now))
        notifications.append(_append_directory(plan, 19029, "p19_pb.sc_19029", "brief_friend_list", full_rows, now))

    backend = _history_backend(transactions)
    if backend is None:
        acked = {row["target_id"] for row in transactions
                 if type(row) is dict and row.get("kind") == "gm_chat_read"}
        pending = [row for row in transactions
                   if type(row) is dict and row.get("kind") == "gm_message"
                   and row.get("message_id") not in acked]
    else:
        pending, cursor = [], None
        index = backend.index_map("gm-pending-messages")
        while True:
            page = index.page(after_key=cursor, limit=128)
            if not page:
                break
            for key, row in page:
                if (type(row) is not dict or row.get("kind") != "gm_message"
                        or not _uint(row.get("message_id"), _UINT64_MAX, positive=True)
                        or key != f'{row["message_id"]:020d}'):
                    raise GmError("gm-operation-invalid")
                pending.append(row)
            cursor = page[-1][0]
    pending.sort(key=lambda row: (row["timestamp"], row["message_id"]))
    batch = []
    for transaction in pending:
        row = _record_for_message(plan, transaction)
        trial = batch + [row]
        if len(trial) <= MAX_INIT_CHAT_BATCH:
            _normalized, raw = _codec_roundtrip_unbounded(
                plan, "p19_pb.sc_19039", {"friend_msg_list": trial},
            )
        else:
            raw = b""
        if len(trial) > MAX_INIT_CHAT_BATCH or len(raw) > MAX_SERVER_BODY_BYTES:
            if not batch:
                raise GmError("gm-operation-invalid")
            values, _raw = _codec_roundtrip(plan, "p19_pb.sc_19039", {"friend_msg_list": batch})
            notifications.append((19039, "p19_pb.sc_19039", values))
            batch = [row]
            _single, single_raw = _codec_roundtrip_unbounded(
                plan, "p19_pb.sc_19039", {"friend_msg_list": batch},
            )
            if len(single_raw) > MAX_SERVER_BODY_BYTES:
                raise GmError("gm-operation-invalid")
        else:
            batch = trial
    if batch:
        values, _raw = _codec_roundtrip(plan, "p19_pb.sc_19039", {"friend_msg_list": batch})
        notifications.append((19039, "p19_pb.sc_19039", values))
    if len(notifications) > MAX_INIT_NOTIFICATIONS:
        raise GmError("gm-ledger-limit")
    return notifications


def _business_reply(connection, frame, result: int, *, notification=None):
    server_index = connection._next_server_index
    count = 1 + (notification is not None)
    from v5_server.business.h07_account_snapshot import MAX_SERVER_INDEX
    if server_index + count - 1 > MAX_SERVER_INDEX:
        connection._reject(frame.command, "server-index-exhausted")
    try:
        response_body = connection._plan._codec.encode("p19_pb.sc_19035", {"result": result})
        push_body = None if notification is None else connection._plan._codec.encode(notification[1], notification[2])
    except Exception:
        connection._reject(frame.command, "gm-chat-response-invalid")
    response = connection._server_frame(19035, response_body, server_index, index=frame.index)
    frames = [response]
    if notification is not None:
        frames.append(connection._server_frame(notification[0], push_body, server_index + 1, index=0))
    connection._last_request_index = frame.index
    connection._last_ack = frame.server_index
    connection._highest_server_index = server_index + count - 1
    connection._next_server_index = server_index + count
    from v5_server.business.h06_session import SessionEvent
    connection._events.append(SessionEvent("initialization", frame.command,
                                           "gm_chat_message_saved" if result == 0 else "gm_chat_message_rejected"))
    return tuple(frames)


def _parse_owned_request(connection, frame, message: str, fields: set[str], repeated: set[str] = frozenset()):
    request = connection._decode_owned_rpc(
        frame, message, "gm-chat-payload-invalid", fields,
        repeated_fields=set(repeated),
    )
    return request


def _timestamp_for(settings: dict, now: object) -> int:
    if not _uint(now, positive=True):
        raise GmError("gm-not-ready")
    timestamp = max(now, _last_ledger_timestamp(settings["role_transactions"]))
    if timestamp > _UINT32_MAX:
        raise GmError("gm-operation-invalid")
    return timestamp


def handle_chat_rpc(connection, frame):
    if (not getattr(getattr(connection, "_plan", None), "_role_transactions_enabled", False)
            or getattr(frame, "command", None) not in (19034, 19036)):
        return None
    plan = connection._plan
    store = getattr(plan, "_settings_store", None)
    if store is None:
        return None
    if frame.command == 19034:
        request = _parse_owned_request(connection, frame, "p19_pb.cs_19034",
                                       {"receive_uid", "type", "content"})
        settings = _settings_snapshot(plan)
        character_id = request.get("receive_uid")
        body = request.get("content")
        try:
            owned_chars = {row["char_id"] for row in _eligible_characters(plan)}
            normalized_body = _normalized_text(body, MAX_CHAT_TEXT_CHARS, MAX_CHAT_TEXT_BYTES)
        except (ValueError, GmError):
            return _business_reply(connection, frame, 2)
        if (request.get("type") != 1 or not _uint(character_id, _UINT64_MAX, positive=True)
                or character_id not in owned_chars):
            return _business_reply(connection, frame, 2)
        now = plan._now()
        try:
            timestamp = _timestamp_for(settings, now)
            payload = {"kind": "message", "characterId": character_id, "body": normalized_body}
            history = settings["role_transactions"]
            backend = _history_backend(history)
            if backend is None:
                message_id = _allocate_id(GM_MESSAGE_ID_BASE,
                    {row["message_id"] for row in history
                     if type(row) is dict and row.get("kind") == "gm_message"})
            else:
                message_id = _indexed_next_id(backend, "message", GM_MESSAGE_ID_BASE)
            transaction = {
                "kind": "gm_message", "target_id": 1, "items": [], "timestamp": timestamp,
                "operation_id": str(uuid.uuid4()), "payload_sha256": _canonical_hash(payload),
                "message_id": message_id,
                "character_id": character_id, "created_at": now, "body": normalized_body,
                "origin": "player",
            }
            validate_intent(transaction)
            candidate = deepcopy(settings)
            candidate["role_transactions"].append(transaction)
            _validate_candidate_projection(plan, candidate, now)
            if backend is None:
                validate_ledger(candidate["role_transactions"], base_mail_ids=_base_mail_ids(plan))
            notification_values, _raw = _codec_roundtrip(
                plan, "p19_pb.sc_19039", _message_values(plan, transaction),
            )
            prepared_notification = (19039, "p19_pb.sc_19039", notification_values)
            # Both frames are encoded before the one CAS ledger commit.
            server_index = connection._next_server_index
            from v5_server.business.h07_account_snapshot import MAX_SERVER_INDEX
            if server_index + 1 > MAX_SERVER_INDEX:
                connection._reject(frame.command, "server-index-exhausted")
            response_body = plan._codec.encode("p19_pb.sc_19035", {"result": 0})
            push_body = plan._codec.encode(prepared_notification[1], prepared_notification[2])
        except (ValueError, GmError):
            return _business_reply(connection, frame, 2)
        try:
            committed = store.commit_role_transactions(
                [transaction], expected_revision=settings["revision"],
            )
        except Exception as error:
            from v5_server.business.h07_settings_store import SettingsStoreError
            if isinstance(error, SettingsStoreError):
                return _business_reply(connection, frame, 2)
            raise
        response = connection._server_frame(19035, response_body, server_index, index=frame.index)
        push = connection._server_frame(19039, push_body, server_index + 1, index=0)
        connection._last_request_index = frame.index
        connection._last_ack = frame.server_index
        connection._highest_server_index = server_index + 1
        connection._next_server_index = server_index + 2
        from v5_server.business.h06_session import SessionEvent
        connection._events.append(SessionEvent("initialization", frame.command, "gm_chat_message_saved"))
        return response, push

    connection._validate_auxiliary_push_header(frame)
    try:
        request = plan._codec.decode("p19_pb.cs_19036", frame.body)
    except Exception:
        connection._reject(frame.command, "gm-chat-ack-payload-invalid")
    if (type(request) is not dict or set(request) - {"channel", "msg_id_list"}
            or "channel" not in request or request.get("channel") != 2):
        connection._reject(frame.command, "gm-chat-ack-payload-invalid")
    message_ids = request.get("msg_id_list", [])
    if (type(message_ids) is not list or len(message_ids) > MAX_INIT_CHAT_BATCH
            or any(not _uint(value, _UINT64_MAX, positive=True) for value in message_ids)
            or len(message_ids) != len(set(message_ids))):
        connection._reject(frame.command, "gm-chat-ack-payload-invalid")
    settings = _settings_snapshot(plan)
    history = settings["role_transactions"]
    backend = _history_backend(history)
    if backend is None:
        messages = {row["message_id"] for row in history
                    if type(row) is dict and row.get("kind") == "gm_message"}
        acked = {row["target_id"] for row in history
                 if type(row) is dict and row.get("kind") == "gm_chat_read"}
        accepted = [message_id for message_id in message_ids
                    if message_id in messages and message_id not in acked]
    else:
        pending_index = backend.index_map("gm-pending-messages")
        accepted = [message_id for message_id in message_ids if f"{message_id:020d}" in pending_index]
    if accepted:
        now = plan._now()
        try:
            timestamp = _timestamp_for(settings, now)
            transactions = [{"kind": "gm_chat_read", "target_id": message_id,
                             "items": [], "timestamp": timestamp}
                            for message_id in accepted]
            candidate = deepcopy(settings)
            candidate["role_transactions"].extend(transactions)
            if backend is None:
                validate_ledger(candidate["role_transactions"], base_mail_ids=_base_mail_ids(plan))
            store.commit_role_transactions(transactions, expected_revision=settings["revision"])
            event = "gm_chat_cache_acknowledged"
        except Exception as error:
            from v5_server.business.h07_settings_store import SettingsStoreError
            if isinstance(error, (SettingsStoreError, ValueError, GmError)):
                event = "gm_chat_cache_ack_pending"
            else:
                raise
    else:
        event = "gm_chat_unknown_ack_ignored"
    return connection._accept_auxiliary_push(frame, event)


__all__ = [
    "CHAT_BUNDLE_SHA256", "DEPENDENCY_PROVIDER_COMMANDS", "GM_MAIL_ID_BASE", "GM_MESSAGE_ID_BASE",
    "GmError", "MAX_GM_AUTHORED_RECORDS", "NOTIFY_PROVIDER", "PROVIDER_COMMAND", "RPC_SPECS",
    "RULES_DOCUMENT", "RULES_SHA256", "TRANSACTION_KINDS", "Projector", "allowed_targets",
    "commit_send", "handle_chat_rpc", "initialization_notifications", "mail_ids_from_ledger",
    "prepare_send", "validate_intent", "validate_ledger", "validate_transaction", "view",
]
