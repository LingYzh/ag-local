"""Serve the shared local initialization transport with verified H07 artifacts."""
from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import replace
import hashlib
import json
import math
import re
import sys
import time
from types import MappingProxyType

from v5_server.business import h05_tls_resources_probe as _resources
from v5_server.business import h08_sdk_images as _sdk_images
from v5_server.business import h06_local_login as _login
from v5_server.business import h06_local_voice_login as _voice
from v5_server.business import h07_daily_sign_rewards as _daily_sign
from v5_server.business.h06_session import SessionError
from v5_server.business.h07_initialization import load_initialization_plan as InitializationPlan
from v5_server.network.framing import (
    FrameDirection,
    FramingError,
    IncrementalFrameDecoder,
    encode_server_frame,
)
from v5_server.network.codec import CodecError, _read_varint, decode_body


MODE = "tls-local-initialization"
ENTRY = "v5_server.business.h07_local_initialization"
_SHOP_DIAGNOSTIC_MAX_ROWS = 19
_SHOP_DIAGNOSTIC_MAX_ROW_COUNT = _SHOP_DIAGNOSTIC_MAX_ROWS + 1
ARTIFACT_ROLES = _voice.ARTIFACT_ROLES + (
    "content_config",
    "seed",
    "login_plan",
    "settings_store_config",
    "navigation_catalog",
    "progression_catalog",
)
PUBLIC_QUERY_HANDLERS = (
    "GET https://open.ys4fun.com/sdk-api/pass/gamecfg/getInfo",
    "GET https://open.ys4fun.com/sdk-api/pass/game/notice/getCurrent",
    "GET https://open.ys4fun.com/mix-sdk-api/pass/game/channelext/getAgeTip",
    "GET https://open.ys4fun.com/mix-sdk-api/pass/game/notice/getCurrent",
    "POST https://open.ys4fun.com/sdk-api/pass/gamecfg/getInfo",
    "POST https://open.ys4fun.com/sdk-api/pass/game/notice/getCurrent",
    "GET https://open.ys4fun.com/mix-sdk-api/pass/game/agreementupdate/getLatest",
)
SDK_IMAGE_HANDLERS = _sdk_images.HANDLERS
HANDLERS = (*_voice.HANDLERS, *PUBLIC_QUERY_HANDLERS, *SDK_IMAGE_HANDLERS)
DISABLED_PHASES = ["hall"]
STAGE_CONTRACT = _login.StageContract(
    mode=MODE,
    entry=ENTRY,
    artifact_roles=ARTIFACT_ROLES,
    sdk_handlers=HANDLERS,
    session_mode=MODE,
    broker_mode="authentication",
    authentication_handlers=(
        10042, 10200, 10050, 32108, 12026, 14034, 32132, 19036, 27012,
        38014, 38016, 32054, 14042, 14102, 32044, 14046, 32016,
        30002, 30008, 30020, 30014, 30022, 14106, 14108,
        12002, 14104, 73020, 73016, 11010, 34024, 73012, 73014,
        14100, 52004, 52014, 71106, 71108, 71114, 28010, 28014, 28016,
        12046, 15016, 17012, 67012, 20012,
        30004, 14036, 46018, 14030, 14044, 34030, 34032, 34036,
        12112, 14014, 46016, 34034, 14120,
        13012, 13014, 13016, 13022, 13058, 46012, 46014, 46020, 46034,
        67002, 67004, 67006, 67008, 67010, 13028, 13030, 13032, 13034,
        13044, 13046, 13052, 13060, 50002, 50018, 14026, 14028, 14038, 14040, 50008, 50010, 50012, 13026, 13036, 13038, 13040, 63002, 63010, 43002, 43004, 35014, 54030, 54032, 54300, 54034, 17018, 24014, 13054,
        54038, 15024, 19030, 32042, 56002, 44016, 44024, 42004, 42002, 69002,
        32012, 32014, 32032, 32034, 32114, 32116, 32120,
        32038, 32056, 19034,
        91002, 91006, 91014, 91016,
        16012, 16018, 53004, 53006, 45202, 45104, 45102, 45112, 20014, 20016, 45204, 45106, 44028, 44030, 18034, 16016, 16020, 14012, 30006, 50014, 13018, 14032, 73010, 14118, 46032, 14116, 46030, 20020, 15012, 14112, 14114, 15022, 58218, 52022, 58126, 58200, 88312, 30018, 17028, 17030, 34116, 13024,
        34012, 34118, 71116, 44014, 44032, 15020,
        73022, 52016, 52018, 73018, 59004, 60054, 68156,
        14510,
        58002, 58058, 63000, 58054, 12024, 58010, 58180, 58216,
        58018, 58164, 58186, 58102, 12012, 58104, 58114, 58106, 58100, 58012, 58138,
        16010, 14016, 50006, 50016, 14512, 14514, 14516,
        58130, 58132, 58134, 58136, 58166, 44026,
        24030, 24032, 24034, 24036, 24038, 24062, 24064, 24066, 24068,
        14110, 14122, 34110, 34114, 11081, 61048, 61050,
        45108, 45110, 45004, 45006, 44010, 44012, 59002, 59006,
        49002, 49004, 49006, 49008, 49016, 49024,
        18010, 18012, 18014, 18016, 18018, 18020, 18022, 18024, 18026, 18028, 18030, 18032,
        66000, 66002, 66004, 66034, 66036, 66038,
        12120, 89402, 89404, 88030, 88100, 88306, 88300, 88316, 88008, 88200, 88202, 88218,
        88004, 88024, 88102, 88222, 88224, 24052, 24054, 59012, 59014, 89422, 89424, 89426,
        75006, 75010, 75012,
        89018, 89030, 89434, 89804,
        89016, 89022, 89028, 89034, 89432, 89436, 89802, 89806,
        89014, 89026, 89036, 89038, 89438, 88212, 23012, 12030, 89702, 89704, 89706, 89708, 89002, 89004, 89006, 89008, 84332, 84334,
            89102, 89104, 89108, 89116, 89118, 89120, 89122, 89126, 89128, 89130, 89138, 89142, 89144, 89146, 89148,
            85000, 85010, 85012, 85014, 85016, 85018, 85020, 85022, 85024, 85026, 85028, 85036, 85038, 58198, 32058, 32068, 32070, 32122, 32124, 32126, 32128, 32130, 79602, 28820, 28822, 28830, 28832, 28834, 32134, 13042,
            89602, 89604, 89606, 89608, 89610, 89612, 89616, 89618, 89620, 89622, 89624, 89626, 89628,
            32040, 32060, 32064, 32112, 32206, 32208,
            83003, 83005, 83007, 83009, 83011, 83013, 83018, 83022, 83024, 83040, 83126, 59016, 59018, 59020, 59022, 59024, 58040, 58142, 58144, 58146, 58174, 58024, 62012, 62016, 62020, 76152, 76154, 58154, 58192, 68152, 68186, 64078, 64084, 58116, 58108, 58120, 63006,
    ),
    phase="initialization",
    gateway_handlers=(10038, 10050),
)

_PUBLIC_QUERY_PATHS = {
    b"/sdk-api/pass/gamecfg/getInfo": "game-config",
    b"/sdk-api/pass/game/notice/getCurrent": "sdk-notice",
    b"/mix-sdk-api/pass/game/channelext/getAgeTip": "age-tip",
    b"/mix-sdk-api/pass/game/notice/getCurrent": "mix-notice",
    b"/mix-sdk-api/pass/game/agreementupdate/getLatest": "agreement-update",
}
_PUBLIC_BODY_QUERY_PATHS = frozenset(
    {
        b"/sdk-api/pass/gamecfg/getInfo",
        b"/sdk-api/pass/game/notice/getCurrent",
    }
)
# Body parsing here is a bounded local compatibility contract; it does not
# establish which HTTP method the original SDK used for these public lookups.
_PUBLIC_QUERY_MAX_BYTES = 2048
_PUBLIC_QUERY_FIELD_MAX_BYTES = 256
_PUBLIC_BODY_MAX_BYTES = 16 * 1024
_PUBLIC_BODY_MAX_FIELDS = 32
_PUBLIC_BODY_MAX_KEY_BYTES = 64
_PUBLIC_BODY_MAX_VALUE_BYTES = 2048
_PUBLIC_BODY_HEADERS = frozenset(
    {
        b"content-encoding",
        b"content-language",
        b"content-location",
        b"content-md5",
        b"content-disposition",
        b"digest",
        b"expect",
        b"te",
        b"transfer-encoding",
        b"trailer",
    }
)
_PUBLIC_FIELD_VALUE = re.compile(rb"[!-~]{1,256}\Z")
# Public response JSON and config URLs were extracted and schema-validated from
# official Player.log SHA256 6ed37684441ce2441c381ecbe1a40ba86d8146dd6a87e68d0020dfe43b877f60,
# lines 923, 959, 3678, and 3778. This evidence does not establish official identity.
_PUBLIC_CONFIG_RESPONSE = (
    b'{"errorCode":"0","data":{"privacyUrl":"https://ys4fun-prod-pub.ys4fun.com/privacy/bd2fc85f8ecd35fd13deec46560bb36a.html",'
    b'"infoCollectionListUrl":"https://ys4fun-prod-pub.ys4fun.com/privacy/bd2fc85f8ecd35fd13deec46560bb36a-collection-info.html",'
    b'"thirdSdkPrivacyUrl":"https://ys4fun-prod-pub.ys4fun.com/privacy/bd2fc85f8ecd35fd13deec46560bb36a-include-sdk.html",'
    b'"userAgreementUrl":"https://ys4fun-prod-pub.ys4fun.com/terms/agreement.html",'
    b'"childrenPrivacyUrl":"https://ys4fun-prod-pub.ys4fun.com/terms/privacy-children.html",'
    b'"helpUrl":"https://www.soboten.com/ticketclient/index.html?sysNum=db74490714b447a28942cec32e0d286c&deployId=d320ed48319944b8b928803b1d49cde6",'
    b'"regist":{"pc":false}}}'
)
_PUBLIC_NOTICE_RESPONSE = b'{"errorCode":"0"}'
_PUBLIC_AGE_TIP_RESPONSE = b'{"errorCode":"0","data":""}'
# Static public announcement body from public-agreement-response.json
# (SHA256 370e3c2e5086f42da70d22b75e8c9f337854349a7e6682a0050a759a589e6ec0).
_PUBLIC_AGREEMENT_UPDATE_RESPONSE = (
    b'{"errorCode":"0","data":{"id":3,"createDate":1712783341000,"modifyDate":17127852'
    b'52000,"gameId":3,"title":"\\u66f4\\u65b0\\u516c\\u544a","content":"<div class=\\"rich'
    b'-text-paragraph\\" data-eleid=\\"2\\"><span class=\\"text-only\\" data-eleid=\\"3\\">\\u'
    b'3010\\u66f4\\u65b0\\u65f6\\u95f4\\u3011<span class=\\"text-only text-with-abbreviation'
    b' text-with-abbreviation-bottomline windows-bottomline\\">2024</span>\\u5e7404\\u670'
    b'811\\u65e5</span></div>\\n<div class=\\"rich-text-paragraph\\" data-eleid=\\"4\\"><spa'
    b'n class=\\"text-only\\" data-eleid=\\"5\\">\\u5c0a\\u656c\\u7684\\u7528\\u6237</span></di'
    b'v>\\n<div class=\\"rich-text-paragraph\\" data-eleid=\\"6\\"><span class=\\"text-only\\'
    b'" data-eleid=\\"7\\">&nbsp; &nbsp; &nbsp; &nbsp;\\u6211\\u4eec\\u66f4\\u65b0\\u4e86<a h'
    b'ref=\\"https://ys4fun-prod-pub.ys4fun.com/privacy/9ee5f4552b6a9d2b0c59f8ccffa714c'
    b'f.html\\">\\u300a\\u52c7\\u4ed5\\u7f51\\u7edc\\u7528\\u6237\\u9690\\u79c1\\u653f\\u7b56\\u300'
    b'b</a><a href=\\"https://ys4fun-prod-pub.ys4fun.com/privacy/9ee5f4552b6a9d2b0c59f8'
    b'ccffa714cf-include-sdk.html\\">\\u300a\\u7b2c\\u4e09\\u65b9SDK\\u53ca\\u7c7b\\u4f3c\\u5e9'
    b'4\\u7528\\u7a0b\\u5e8f\\u8bf4\\u660e\\u300b</a>\\u7684\\u90e8\\u5206\\u5185\\u5bb9\\u3002 \\u'
    b'60a8\\u70b9\\u51fb\\u3010\\u540c\\u610f\\u3011\\u6216\\u8005\\u6ce8\\u518c\\u3001\\u5f00\\u59'
    b'cb\\u4f7f\\u7528\\u6216\\u7ee7\\u7eed\\u4f7f\\u7528\\u6211\\u4eec\\u6240\\u63d0\\u4f9b\\u7684'
    b'\\u4ea7\\u54c1\\u548c\\u670d\\u52a1\\uff0c\\u5373\\u89c6\\u4e3a\\u60a8\\u540c\\u610f\\u5e76\\u'
    b'613f\\u610f\\u9075\\u5b88\\u4ee5\\u4e0a\\u6240\\u6709\\u534f\\u8bae\\u5185\\u5bb9\\u3002</sp'
    b'an></div>\\n<div class=\\"rich-text-paragraph\\" data-eleid=\\"8\\"><span class=\\"tex'
    b't-only\\" data-eleid=\\"9\\">&nbsp; &nbsp; &nbsp; &nbsp;\\u53e6\\u5916\\u57fa\\u4e8e\\u5'
    b'bf9\\u6211\\u4eec\\u672c\\u8eab\\u3001\\u7528\\u6237\\u53ca\\u5e02\\u573a\\u72b6\\u51b5\\u4e0'
    b'd\\u65ad\\u53d8\\u5316\\u7684\\u8003\\u8651\\uff0c\\u6211\\u4eec\\u4fdd\\u7559\\u968f\\u65f6\\'
    b'u4fee\\u6539\\u3001\\u65b0\\u589e\\u3001\\u5220\\u9664\\u672c\\u534f\\u8bae\\u6761\\u6b3e\\u7'
    b'684\\u6743\\u5229\\u3002\\u4fee\\u6539\\u3001\\u65b0\\u589e\\u3001\\u5220\\u9664\\u672c\\u534'
    b'f\\u8bae\\u6761\\u6b3e\\u65f6\\uff0c\\u6211\\u4eec\\u5c06\\u4ee5<span class=\\"text-only t'
    b'ext-with-abbreviation text-with-abbreviation-bottomline windows-bottomline\\">APP'
    b'</span>\\u5185\\u5f39\\u7a97\\u6216\\u5176\\u4ed6\\u9002\\u5f53\\u7684\\u65b9\\u5f0f\\u5bf9\\'
    b'u60a8\\u8fdb\\u884c\\u901a\\u77e5\\u3002</span></div>","startDate":1712786400000,"sta'
    b'tus":"on","sortWeight":0}}'
)
_PUBLIC_QUERY_RESPONSES = {
    "game-config": _PUBLIC_CONFIG_RESPONSE,
    "sdk-notice": _PUBLIC_NOTICE_RESPONSE,
    "age-tip": _PUBLIC_AGE_TIP_RESPONSE,
    "mix-notice": _PUBLIC_NOTICE_RESPONSE,
    "agreement-update": _PUBLIC_AGREEMENT_UPDATE_RESPONSE,
}
_OPEN_HOSTS = frozenset(
    {
        _resources.OPEN_HOST.encode("ascii"),
        _resources.OPEN_AUTHORITY.encode("ascii"),
    }
)


def _public_target(raw: bytes) -> bytes | None:
    if type(raw) is not bytes:
        return None
    request_line = raw.split(b"\r\n", 1)[0]
    parts = request_line.split(b" ")
    if len(parts) != 3:
        return None
    return parts[1].partition(b"?")[0]


def _public_query_values(raw_query: bytes, expected: frozenset[str]) -> dict[str, bytes]:
    if len(raw_query) > _PUBLIC_QUERY_MAX_BYTES:
        raise _resources._RequestRejected()
    if not raw_query:
        return {}
    _resources._validate_percent_escapes(raw_query)
    values: dict[str, bytes] = {}
    for pair in raw_query.split(b"&"):
        if pair.count(b"=") != 1:
            raise _resources._RequestRejected()
        raw_key, raw_value = pair.split(b"=", 1)
        if not raw_key or not raw_value:
            raise _resources._RequestRejected()
        try:
            key = _resources._percent_decode(raw_key).decode("ascii", errors="strict")
            value = _resources._percent_decode(raw_value)
        except UnicodeError:
            raise _resources._RequestRejected() from None
        if (
            key not in expected
            or key in values
            or len(value) > _PUBLIC_QUERY_FIELD_MAX_BYTES
            or _PUBLIC_FIELD_VALUE.fullmatch(value) is None
            or b"&" in value
            or b"=" in value
        ):
            raise _resources._RequestRejected()
        values[key] = value
    return values


def _validate_public_query(path: bytes, separator: bytes, query: bytes) -> None:
    if len(query) > _PUBLIC_QUERY_MAX_BYTES:
        raise _resources._RequestRejected()
    if path == b"/sdk-api/pass/gamecfg/getInfo":
        values = _public_query_values(query, frozenset({"sysNum", "deployId"}))
        if values and set(values) != {"sysNum", "deployId"}:
            raise _resources._RequestRejected()
        return
    if path == b"/sdk-api/pass/game/notice/getCurrent":
        if separator and query:
            raise _resources._RequestRejected()
        return
    if path == b"/mix-sdk-api/pass/game/notice/getCurrent":
        expected = frozenset(
            {"appId", "timestamp", "nonce", "channelId", "signature", "platformType"}
        )
    elif path in {
        b"/mix-sdk-api/pass/game/channelext/getAgeTip",
        b"/mix-sdk-api/pass/game/agreementupdate/getLatest",
    }:
        expected = frozenset({"appId", "timestamp", "nonce", "channelId", "signature"})
    else:
        raise _resources._RequestRejected()
    values = _public_query_values(query, expected)
    if set(values) != expected or values.get("channelId") != b"9":
        raise _resources._RequestRejected()


def _public_body_length(raw: bytes) -> int:
    lines = raw[:-4].split(b"\r\n")
    lengths = []
    for line in lines[1:]:
        name, separator, value = line.partition(b":")
        if separator and name.lower() == b"content-length":
            lengths.append(value.strip(b" \t"))
    if len(lengths) != 1 or not lengths[0] or any(
        byte < 48 or byte > 57 for byte in lengths[0]
    ):
        raise _resources._RequestRejected()
    body_bytes = 0
    for byte in lengths[0]:
        body_bytes = min(
            _PUBLIC_BODY_MAX_BYTES + 1,
            body_bytes * 10 + byte - 48,
        )
    return body_bytes


def _public_body_method(raw: bytes) -> str:
    if type(raw) is bytes:
        parts = raw.split(b"\r\n", 1)[0].split(b" ")
        if parts and parts[0] in (b"GET", b"POST"):
            return parts[0].decode("ascii")
    return "other"


def _public_json_body_field_count(body: bytes) -> int:
    value = _resources._base._decode_json(body)
    if type(value) is not dict or len(value) > _PUBLIC_BODY_MAX_FIELDS:
        raise ValueError
    for key, item in value.items():
        key_bytes = key.encode("utf-8", errors="strict")
        if not key_bytes or len(key_bytes) > _PUBLIC_BODY_MAX_KEY_BYTES:
            raise ValueError
        if type(item) is str:
            if len(item.encode("utf-8", errors="strict")) > _PUBLIC_BODY_MAX_VALUE_BYTES:
                raise ValueError
        elif type(item) is float:
            if not math.isfinite(item) or len(repr(item)) > _PUBLIC_BODY_MAX_VALUE_BYTES:
                raise ValueError
        elif type(item) is int:
            if len(str(item)) > _PUBLIC_BODY_MAX_VALUE_BYTES:
                raise ValueError
        elif item is None or type(item) is bool:
            continue
        else:
            raise ValueError
    return len(value)


def _public_form_body_field_count(body: bytes) -> int:
    body.decode("utf-8", errors="strict")
    if not body:
        raise ValueError
    pairs = body.split(b"&")
    if len(pairs) > _PUBLIC_BODY_MAX_FIELDS:
        raise ValueError
    seen = set()
    for pair in pairs:
        raw_key, separator, raw_value = pair.partition(b"=")
        if not separator or not raw_key:
            raise ValueError
        key = _resources._percent_decode(raw_key.replace(b"+", b" ")).decode(
            "utf-8", errors="strict"
        )
        value = _resources._percent_decode(raw_value.replace(b"+", b" ")).decode(
            "utf-8", errors="strict"
        )
        key_bytes = key.encode("utf-8", errors="strict")
        value_bytes = value.encode("utf-8", errors="strict")
        if (
            not key_bytes
            or len(key_bytes) > _PUBLIC_BODY_MAX_KEY_BYTES
            or len(value_bytes) > _PUBLIC_BODY_MAX_VALUE_BYTES
            or key in seen
        ):
            raise ValueError
        seen.add(key)
    return len(seen)


def _public_body_field_count(body: bytes, body_format: str) -> int:
    if body_format == "json":
        return _public_json_body_field_count(body)
    if body_format == "form":
        return _public_form_body_field_count(body)
    raise ValueError


def _public_body_result(
    request_kind: str,
    status: int,
    method: str,
    body_format: str,
    body_bytes: int,
    field_count: int,
):
    event_values = MappingProxyType(
        {
            "method": method if method in {"GET", "POST"} else "other",
            "body_format": body_format
            if body_format in {"none", "json", "form", "unsupported"}
            else "unsupported",
            "body_bytes": min(_PUBLIC_BODY_MAX_BYTES + 1, max(0, body_bytes)),
            "field_count": min(_PUBLIC_BODY_MAX_FIELDS, max(0, field_count)),
        }
    )
    response = (
        _resources._json_response(_PUBLIC_QUERY_RESPONSES[request_kind])
        if status == 200
        else _resources.REFUSAL_RESPONSE
    )
    return _resources.ExtensionResult(
        response,
        request_kind,
        (("sdk_public_query_request_shape", event_values),),
        status=status,
    )


class _PublicSdkQueriesExtension:
    """Serve bounded local public-query compatibility routes over H06."""

    def __init__(self, extension) -> None:
        self._extension = extension

    def __getattr__(self, name):
        return getattr(self._extension, name)

    async def _handle_body_query(
        self, reader, raw: bytes, role: str, path: bytes, request_kind: str
    ):
        method = _public_body_method(raw)
        body_format = "none" if method == "GET" else "unsupported"
        body_bytes = 0

        def reject():
            return _public_body_result(
                request_kind, 400, method, body_format, body_bytes, 0
            )

        candidate = _resources._body_request_header(
            raw,
            role,
            expected_path=path,
            allowed_methods=(b"GET", b"POST"),
            allow_query=True,
            minimum_body_bytes=0,
        )
        if candidate is None:
            try:
                request_line, headers = _resources._base._header_parts(raw)
            except _resources._RequestRejected:
                return reject()
            parts = request_line.split(b" ")
            if (
                len(parts) != 3
                or parts[0] != b"GET"
                or parts[2] != b"HTTP/1.1"
                or role != "update"
                or headers.get(b"host") not in _OPEN_HOSTS
                or b"#" in parts[1]
                or any(name in headers for name in _PUBLIC_BODY_HEADERS)
                or b"content-length" in headers
            ):
                return reject()
            target_path, separator, query = parts[1].partition(b"?")
            if target_path != path:
                return reject()
            try:
                _validate_public_query(target_path, separator, query)
            except _resources._RequestRejected:
                return reject()
            return _public_body_result(
                request_kind, 200, "GET", "none", 0, 0
            )

        method, _bounded_helper_bytes, body_format, headers = candidate
        try:
            body_bytes = _public_body_length(raw)
        except _resources._RequestRejected:
            return reject()
        if body_bytes > _PUBLIC_BODY_MAX_BYTES:
            body_format = body_format if body_format in {"json", "form"} else "unsupported"
            return reject()
        if any(name in headers for name in _PUBLIC_BODY_HEADERS):
            return reject()
        request_line = raw.split(b"\r\n", 1)[0]
        parts = request_line.split(b" ")
        if (
            len(parts) != 3
            or parts[0] != method.encode("ascii")
            or parts[2] != b"HTTP/1.1"
        ):
            return reject()
        target_path, separator, query = parts[1].partition(b"?")
        if target_path != path:
            return reject()
        try:
            _validate_public_query(target_path, separator, query)
        except _resources._RequestRejected:
            return reject()
        if body_bytes == 0:
            if method != "GET":
                return reject()
            return _public_body_result(
                request_kind, 200, method, "none", 0, 0
            )
        if body_format not in {"json", "form"}:
            body_format = "unsupported"
            return reject()
        if reader is None or not hasattr(reader, "readexactly"):
            return reject()
        try:
            body = await asyncio.wait_for(
                reader.readexactly(body_bytes),
                timeout=_resources.REQUEST_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            return reject()
        except (asyncio.IncompleteReadError, OSError, ConnectionError, RuntimeError):
            return reject()
        if type(body) is not bytes or len(body) != body_bytes:
            return reject()
        try:
            field_count = _public_body_field_count(body, body_format)
        except (
            _resources._DuplicateJsonKey,
            _resources._RequestRejected,
            ValueError,
            UnicodeError,
            RecursionError,
            OverflowError,
        ):
            return reject()
        return _public_body_result(
            request_kind, 200, method, body_format, body_bytes, field_count
        )

    async def handle_request(self, reader, raw: bytes, role: str):
        target = _public_target(raw)
        path = target if target is not None else b""
        request_kind = _PUBLIC_QUERY_PATHS.get(path)
        if request_kind is None:
            return await self._extension.handle_request(reader, raw, role)
        if path in _PUBLIC_BODY_QUERY_PATHS:
            return await self._handle_body_query(
                reader, raw, role, path, request_kind
            )

        try:
            request_line, headers = _resources._base._header_parts(raw)
        except _resources._RequestRejected:
            return _resources.ExtensionResult(
                _resources.REFUSAL_RESPONSE, request_kind, status=400
            )
        parts = request_line.split(b" ")
        if (
            len(parts) != 3
            or parts[0] != b"GET"
            or parts[2] != b"HTTP/1.1"
            or role != "update"
            or headers.get(b"host") not in _OPEN_HOSTS
            or b"#" in parts[1]
            or any(name in headers for name in _PUBLIC_BODY_HEADERS)
        ):
            return _resources.ExtensionResult(
                _resources.REFUSAL_RESPONSE, request_kind, status=400
            )

        target = parts[1]
        path, separator, query = target.partition(b"?")
        if path not in _PUBLIC_QUERY_PATHS:
            return _resources.ExtensionResult(
                _resources.REFUSAL_RESPONSE, request_kind, status=400
            )
        try:
            _validate_public_query(path, separator, query)
        except _resources._RequestRejected:
            return _resources.ExtensionResult(
                _resources.REFUSAL_RESPONSE, request_kind, status=400
            )
        response = _resources._json_response(_PUBLIC_QUERY_RESPONSES[request_kind])
        return _resources.ExtensionResult(response, request_kind, status=200)


def _sqlite_login_lease_enabled(context):
    if type(context) is not dict or type(context.get('manifest')) is not dict:
        return False
    artifacts = context.get('artifacts')
    if context['manifest'].get('format_version') != 3 or not isinstance(artifacts, Mapping):
        return False
    raw = artifacts.get('settings_store_config')
    if type(raw) is not bytes:
        return False
    try:
        config = _resources._base._decode_json(raw)
    except (ValueError, TypeError, RecursionError):
        return False
    return (type(config) is dict and config.get('format_version') == 8
            and config.get('storage_kind') == 'sqlite-events-v1')


def prepare(context):
    """Validate the real initialization contract and construct its trusted plan."""
    initialization_plan = None

    def stage_resources(actual_context, artifacts):
        nonlocal initialization_plan
        fixed_resources, voice_health = _voice._stage_resources(
            actual_context, artifacts
        )
        try:
            initialization_plan = InitializationPlan(
                schema_raw=artifacts["schema"],
                content_raw=artifacts["content_config"],
                seed_raw=artifacts["seed"],
                plan_raw=artifacts["login_plan"],
                session_config_sha256=hashlib.sha256(
                    artifacts["local_session_config"]
                ).hexdigest(),
            )
        except SessionError as error:
            raise _login.ProbeError(error.code) from None
        health_fields = {
            **dict(voice_health),
            "content_config_sha256": hashlib.sha256(
                artifacts["content_config"]
            ).hexdigest(),
            "seed_sha256": hashlib.sha256(artifacts["seed"]).hexdigest(),
            "login_plan_sha256": hashlib.sha256(
                artifacts["login_plan"]
            ).hexdigest(),
            "settings_store_config_sha256": hashlib.sha256(
                artifacts["settings_store_config"]
            ).hexdigest(),
            "navigation_catalog_sha256": hashlib.sha256(
                artifacts["navigation_catalog"]
            ).hexdigest(),
            "progression_catalog_sha256": hashlib.sha256(
                artifacts["progression_catalog"]
            ).hexdigest(),
        }
        return fixed_resources, MappingProxyType(health_fields)

    try:
        broker, local, prepared, rows = _login.prepare_common(
            context,
            contract=STAGE_CONTRACT,
            stage_resources=stage_resources,
            renew_local_login=_sqlite_login_lease_enabled(context),
        )
        if (
            initialization_plan is None
            or not hasattr(initialization_plan, "configure_progression")
            or not hasattr(initialization_plan, "configure_navigation")
            or not hasattr(initialization_plan, "configure_settings")
        ):
            raise _login.ProbeError("h07-settings-plan-required")
        initialization_plan.configure_progression(
            context["artifacts"]["progression_catalog"],
            hashlib.sha256(context["artifacts"]["progression_catalog"]).hexdigest(),
        )
        initialization_plan.configure_navigation(
            context["artifacts"]["navigation_catalog"],
            hashlib.sha256(context["artifacts"]["navigation_catalog"]).hexdigest(),
        )
        initialization_plan.configure_settings(context["artifacts"]["settings_store_config"])
        runtime = getattr(initialization_plan, "_sqlite_runtime", None)
        if runtime is not None:
            runtime.warm_legacy_checkpoint()
        if "battle_udp" in rows:
            from v5_server.business.h08_battle_session import BattleSessions
            def owner_valid(owner):
                state = initialization_plan._resume_state(broker)
                return (owner.state == "initialized" and state.active_connection is owner
                        and state.active_generation == owner._resume_generation
                        and state.generation == owner._resume_generation)
            initialization_plan._battle_sessions = BattleSessions(owner_valid)
            initialization_plan._battle_udp_port = rows["battle_udp"]["port"]
    except Exception:
        if initialization_plan is not None and hasattr(initialization_plan, "close"):
            initialization_plan.close()
        raise
    if initialization_plan is None:
        raise _login.ProbeError("h07-initialization-plan-required")
    fixed_resources = prepared.fixed_resources
    if not isinstance(fixed_resources, MappingProxyType):
        raise _login.ProbeError("h07-resource-map-required")
    try:
        from pathlib import Path
        settings_path = Path(_resources._base._decode_json(
            context["artifacts"]["settings_store_config"])["path"])
        asset_resolver = _resources._IndexedAssetResolver(
            prepared.resource_index,
            voice_indexes={
                _voice.VOICE_HASH_JA_PATH: fixed_resources[_voice.VOICE_HASH_JA_PATH],
                _voice.VOICE_HASH_ZH_PATH: fixed_resources[_voice.VOICE_HASH_ZH_PATH],
            },
            cache_root=settings_path.with_name(settings_path.name + ".resources-v1"),
        )
    except (_resources._AssetIndexError, KeyError, TypeError):
        initialization_plan.close()
        raise _login.ProbeError("h07-resource-index-invalid") from None
    try:
        image_store = _sdk_images.LocalImageStore(
            settings_path.with_name(settings_path.name + ".sdk-images-v1"))
        initialization_plan._sdk_images = image_store
        extension = _sdk_images.SdkImageExtension(
            _PublicSdkQueriesExtension(prepared.extension), image_store,
            broker._config.app_id, broker._config.channel_id,
        )
    except (KeyError, TypeError, ValueError, OSError):
        initialization_plan.close()
        raise _login.ProbeError("h08-sdk-images-invalid") from None
    prepared = replace(
        prepared,
        extension=extension,
        asset_resolver=asset_resolver,
    )
    return broker, local, prepared, rows, initialization_plan


def _is_shop_diagnostic_event(record):
    try:
        from v5_server.business.h07_station_shop import ShopDiagnosticEvent
    except Exception:
        return False
    return type(record) is ShopDiagnosticEvent


def _safe_shop_diagnostic_uint32(value):
    return value if type(value) is int and 0 <= value <= 0xFFFFFFFF else None


def _record_values(record, *, include_shop_diagnostic=False):
    values = {
        "phase": record.phase,
        "command": record.command,
        "code": record.code,
    }
    if not include_shop_diagnostic:
        return values
    try:
        from v5_server.business.h07_station_shop import _SAFE_SHOP_DIAGNOSTIC_REASONS
        if not _is_shop_diagnostic_event(record):
            return values
        rows = []
        if type(record.buy_rows) is tuple:
            for row in record.buy_rows[:_SHOP_DIAGNOSTIC_MAX_ROWS]:
                if type(row) is tuple and len(row) == 3:
                    rows.append({
                        "buy_id": _safe_shop_diagnostic_uint32(row[0]),
                        "buy_num": _safe_shop_diagnostic_uint32(row[1]),
                        "buy_type": _safe_shop_diagnostic_uint32(row[2]),
                    })
        reason = (
            record.reason if type(record.reason) is str
            and record.reason in _SAFE_SHOP_DIAGNOSTIC_REASONS
            else "projection-rejected"
        )
        row_count = record.row_count
        if type(row_count) is not int or row_count < 0:
            row_count = None
        elif row_count > _SHOP_DIAGNOSTIC_MAX_ROW_COUNT:
            row_count = _SHOP_DIAGNOSTIC_MAX_ROW_COUNT
        values.update({
            "shop_id": _safe_shop_diagnostic_uint32(record.shop_id),
            "buy_source": _safe_shop_diagnostic_uint32(record.buy_source),
            "buy_rows": rows,
            "row_count": row_count,
            "reason": reason,
        })
    except Exception:
        # Observability must not change request handling or response delivery.
        pass
    return values


def _transport_phase(kind: str, state: object) -> str:
    if kind == "gateway":
        return "gateway"
    if state in {"authenticated", "initialization", "initialized"}:
        return "initialization"
    return "authentication"


def _transport_state(state: object) -> str:
    if isinstance(state, str) and state in {
        "open",
        "gateway_issued",
        "authenticated",
        "initialization",
        "initialized",
        "failed",
        "closed",
    }:
        return state
    return "other"


def _request_result(plan, frame, responses):
    """Read only a matched reply's result scalar, never initialization pushes."""
    try:
        codec = plan._codec
        for response in responses:
            if response.command != frame.command + 1:
                continue
            if response.index != frame.index and not (
                frame.command in (10038, 10042, 10050) and response.index == 0
            ):
                continue
            name = f"p{response.command // 1000}_pb.sc_{response.command}"
            field = next((item for item in codec.messages.get(name, ())
                          if item.name == "result" and item.type in
                          {"int32", "uint32", "int64", "uint64", "sint32", "sint64"}), None)
            if field is None:
                continue
            body = decode_body(response.compress, response.body)
            offset = 0
            while offset < len(body):
                tag, offset = _read_varint(body, offset)
                number, wire = tag >> 3, tag & 7
                if number == field.number and wire == 0:
                    value, _ = codec._decode_scalar(field, body, offset, [0], 0)
                    return value if type(value) is int and value >= 0 else None
                if wire == 0:
                    _, offset = _read_varint(body, offset)
                elif wire == 1:
                    offset += 8
                elif wire == 2:
                    size, offset = _read_varint(body, offset)
                    offset += size
                elif wire == 5:
                    offset += 4
                else:
                    return None
    except Exception:
        # Telemetry never rejects a valid business response.
        pass
    return None


def _events_since(handler, cursor):
    if hasattr(handler, "events_since"):
        return handler.events_since(cursor)
    return handler.events[cursor:]


def _request_name(handler, command, previous_event_count):
    """SessionEvent codes are code-defined metadata, never request payloads."""
    try:
        if previous_event_count is None:
            return "game-command"
        for record in reversed(_events_since(handler, previous_event_count)):
            if (record.command == command and type(record.code) is str
                    and re.fullmatch(r"[A-Za-z][A-Za-z0-9._-]{0,79}", record.code)):
                return record.code
    except Exception:
        pass
    return "game-command"


async def _serve_tcp_connection(
    reader,
    writer,
    broker,
    initialization_plan,
    kind: str,
    capability: str,
    connection_id: int,
    event,
    gm_control=None,
) -> None:
    emit = event

    def event(event_name, **values):
        try:
            emit(event_name, **values)
        except Exception:
            pass

    handler = initialization_plan.new_connection(broker, kind)
    if gm_control is not None:
        user_id = broker._config.user_id
        if getattr(initialization_plan, "_gm_user_id", user_id) != user_id:
            raise SessionError("gm-session-identity-mismatch")
        initialization_plan._gm_user_id = user_id
    operation_lock = gm_control.lock if gm_control is not None else asyncio.Lock()
    if gm_control is not None:
        gm_control.connections[handler] = writer
    decoder = IncrementalFrameDecoder(FrameDirection.CLIENT)
    last_command = None
    operation = "read"

    def reject(
        code: str, transport_operation: str, buffered_bytes: int | None = None
    ) -> None:
        event(
            "connection_rejected",
            capability=capability,
            connection_id=connection_id,
            phase=_transport_phase(kind, handler.state),
            command=last_command,
            code=code,
            transport_operation=transport_operation,
            state=_transport_state(getattr(handler, "state", None)),
            buffered_bytes=(
                decoder.buffered_bytes if buffered_bytes is None else buffered_bytes
            ),
        )
        if code in {"tcp-frame-invalid", "tcp-eof-incomplete"}:
            _resources._request_completed(
                event, time.perf_counter(), "game", None, "game-frame",
                "rejected", None, code,
            )

    try:
        while True:
            operation = "read"
            allow_idle = decoder.buffered_bytes == 0 and (
                kind == "game" and handler.state in {"authenticated", "initialized"}
                or kind == "gateway" and handler.state == "gateway_issued"
            )
            if allow_idle:
                # Established client sessions can remain healthy at a frame
                # boundary without sending a heartbeat within an assumed TTL.
                # A partial frame takes the bounded path on the next iteration.
                chunk = await reader.read(4096)
            else:
                try:
                    chunk = await asyncio.wait_for(reader.read(4096), timeout=30)
                except asyncio.TimeoutError:
                    reject("tcp-read-timeout", "read")
                    return
            if not chunk:
                operation = "finish"
                pending_bytes = decoder.buffered_bytes
                try:
                    decoder.finish()
                except FramingError:
                    reject("tcp-eof-incomplete", "finish", pending_bytes)
                return
            operation = "decode"
            try:
                frames = decoder.feed(chunk)
            except FramingError:
                reject("tcp-frame-invalid", "decode")
                return
            for frame in frames:
                last_command = frame.command
                event(
                    "frame_observed",
                    capability=capability,
                    connection_id=connection_id,
                    kind=kind,
                    command=frame.command,
                    marker=frame.marker,
                    index=frame.index,
                    server_index=frame.server_index,
                    body_bytes=len(frame.body),
                )
                started = time.perf_counter()
                async with operation_lock:
                    status, result_code, error = "error", None, "game-handler-failed"
                    previous_event_count = None
                    try:
                        previous_event_count = (handler.event_cursor if hasattr(handler, "event_cursor")
                                                else len(handler.events))
                        responses = handler.handle(frame)
                        result_code = _request_result(initialization_plan, frame, responses)
                        for record in _events_since(handler, previous_event_count):
                            event(
                                "phase_request",
                                capability=capability,
                                connection_id=connection_id,
                                **_record_values(record, include_shop_diagnostic=True),
                            )
                        encoded_responses = tuple(
                            encode_server_frame(response) for response in responses
                        )
                        for response, encoded in zip(responses, encoded_responses, strict=True):
                            operation = "write"
                            writer.write(encoded)
                            operation = "drain"
                            try:
                                await asyncio.wait_for(writer.drain(), timeout=5)
                            except asyncio.TimeoutError:
                                error = "tcp-write-timeout"
                                reject("tcp-write-timeout", "drain")
                                return
                            commit_sent = getattr(handler, "response_sent", None)
                            if callable(commit_sent):
                                commit_sent(response, responses)
                            event(
                                "phase_response_sent",
                                capability=capability,
                                connection_id=connection_id,
                                command=response.command,
                                index=response.index,
                                server_index=response.server_index,
                            )
                        status = "ok" if result_code in (None, 0) else "rejected"
                        error = None if status == "ok" else "game-result-rejected"
                    except SessionError:
                        status, error = "rejected", "game-session-rejected"
                        for record in _events_since(handler, previous_event_count or 0):
                            if _is_shop_diagnostic_event(record):
                                event(
                                    "phase_request",
                                    capability=capability,
                                    connection_id=connection_id,
                                    **_record_values(record, include_shop_diagnostic=True),
                                )
                        raise
                    except OSError:
                        error = "tcp-io-error"
                        raise
                    except asyncio.CancelledError:
                        error = "request-cancelled"
                        raise
                    finally:
                        _resources._request_completed(
                            event, started, "game", frame.command,
                            _request_name(handler, frame.command, previous_event_count),
                            status, result_code, error,
                        )
    except SessionError:
        if handler.events:
            values = _record_values(handler.events[-1])
        else:
            values = {
                "phase": _transport_phase(kind, handler.state),
                "command": last_command,
                "code": "session-rejected",
            }
        event(
            "connection_rejected",
            capability=capability,
            connection_id=connection_id,
            **values,
        )
    except OSError:
        reject("tcp-io-error", operation)
    finally:
        if gm_control is not None:
            gm_control.connections.pop(handler, None)
        close_handler = getattr(handler, "close", None)
        if callable(close_handler):
            try:
                close_handler()
            except Exception:
                # Cleanup must not replace the transport's original result.
                pass


class _OwnedGmControl:
    """Use the service's existing store owner and serialized game transport."""

    def __init__(self, plan, event):
        self.plan = plan
        self.event = event
        self.lock = asyncio.Lock()
        self.connections = {}

    async def _execute_order(self, request, orders):
        if request == {"action": "order", "operation": "catalog"}:
            return {"ok": True, "value": orders.catalog(self.plan)}
        if (request.get("operation") != "purchase"
                or set(request) not in ({"action", "operation", "orderId", "productId"},
                                        {"action", "operation", "orderId", "productId", "expectedRevision"})):
            raise orders.LocalOrderError("order-invalid-request")
        order_request = {key: request[key] for key in ("orderId", "productId", "expectedRevision")
                         if key in request}
        prepared = orders.prepare_purchase(self.plan, order_request)
        pushes = prepared["notifications"]
        # Validate every local delivery frame before the durable
        # order/inventory/coupon transaction is committed.
        for command, message, values in pushes:
            try:
                body = self.plan._codec.encode(message, values)
                from v5_server.network.framing import ServerFrame
                encode_server_frame(ServerFrame(command=command, index=0, server_index=1,
                                                body=body, compress=0))
            except (CodecError, FramingError):
                raise orders.LocalOrderError("order-projection-invalid") from None
        live = None
        frames = ()
        for connection, writer in tuple(self.connections.items()):
            if connection.kind != "game" or connection.state != "initialized" or writer.is_closing():
                continue
            if not pushes:
                break
            try:
                candidate = connection.prepare_notifications(pushes)
            except SessionError:
                continue
            frames = candidate
            live = connection, writer
            break
        receipt = orders.commit_purchase(self.plan, prepared)
        receipt = dict(receipt, delivery="next-login")
        if live is not None and frames and not receipt["duplicate"]:
            connection, writer = live
            try:
                connection.publish_notifications(frames)
                for response in frames:
                    writer.write(encode_server_frame(response))
                    await asyncio.wait_for(writer.drain(), timeout=5)
                    connection.response_sent(response, frames)
                receipt["delivery"] = "online"
            except (OSError, asyncio.TimeoutError, SessionError):
                # The durable order remains fulfilled; a broken socket can
                # only defer its visible refresh.
                self.connections.pop(connection, None)
                connection.close()
                writer.close()
        self.event("local_order_committed", product_id=receipt["productId"],
                   duplicate=receipt["duplicate"], delivery=receipt["delivery"])
        return {"ok": True, "value": receipt}

    async def execute(self, request):
        from v5_server.business import h08_gm as gm
        async with self.lock:
            try:
                if type(request) is not dict:
                    raise gm.GmError("gm-request-invalid")
                if request == {"action": "view"}:
                    return {"ok": True, "value": gm.view(self.plan)}
                if request.get("action") == "order":
                    from v5_server.business import h09_local_orders as orders
                    try:
                        return await self._execute_order(request, orders)
                    except orders.LocalOrderError as error:
                        return {"ok": False, "error": {"code": error.code}}
                if set(request) != {"action", "expectedRevision", "operationId", "payload"} or request["action"] != "send":
                    raise gm.GmError("gm-request-invalid")
                prepared = gm.prepare_send(self.plan, {key: value for key, value in request.items() if key != "action"})
                pushes = prepared["notifications"]
                # All bodies and frames are encodable before any mutation is committed.
                for command, message, values in pushes:
                    try:
                        body = self.plan._codec.encode(message, values)
                        from v5_server.network.framing import ServerFrame
                        encode_server_frame(ServerFrame(command=command, index=0, server_index=1, body=body, compress=0))
                    except (CodecError, FramingError):
                        raise gm.GmError("gm-notification-invalid") from None
                live = None
                frames = ()
                for connection, writer in tuple(self.connections.items()):
                    if connection.kind != "game" or connection.state != "initialized" or writer.is_closing():
                        continue
                    if not pushes:
                        break
                    try:
                        candidate = connection.prepare_notifications(pushes)
                    except SessionError:
                        continue
                    frames = candidate
                    live = connection, writer
                    break
                receipt = gm.commit_send(self.plan, prepared)
                receipt = dict(receipt, delivery="next-login")
                if live is not None and frames and not receipt["duplicate"]:
                    connection, writer = live
                    try:
                        connection.publish_notifications(frames)
                        for response in frames:
                            writer.write(encode_server_frame(response))
                            await asyncio.wait_for(writer.drain(), timeout=5)
                            connection.response_sent(response, frames)
                        receipt["delivery"] = "online"
                    except (OSError, asyncio.TimeoutError, SessionError):
                        # Durable data remains queued; a broken socket cannot undo it.
                        self.connections.pop(connection, None)
                        connection.close()
                        writer.close()
                self.event("gm_committed", kind=receipt["kind"], duplicate=receipt["duplicate"], delivery=receipt["delivery"])
                return {"ok": True, "value": receipt}
            except gm.GmError as error:
                return {"ok": False, "error": {"code": error.code}}


def run(context):
    """Run H07 over the shared SDK listener and two bounded TCP listeners."""
    initialization_plan = None
    try:
        broker, _local, prepared, rows, initialization_plan = prepare(context)
        initialization_plan._gm_user_id = broker._config.user_id
        instance, _digest = _resources._runtime_identity(context)
    except _login.ProbeError as error:
        code = error.code
    except SessionError as error:
        code = error.code
    except (KeyError, TypeError, ValueError, OSError):
        code = "h07-context-invalid"
    else:
        def event(event_name, **values):
            _resources._emit_event(instance, event_name, **values)

        next_connection = 0
        gm_control = _OwnedGmControl(initialization_plan, event)

        def tcp_handler(kind, capability):
            async def handle(reader, writer):
                nonlocal next_connection
                next_connection += 1
                connection_id = next_connection
                await _serve_tcp_connection(
                    reader,
                    writer,
                    broker,
                    initialization_plan,
                    kind,
                    capability,
                    connection_id,
                    event,
                    gm_control,
                )

            return handle

        listeners = (
            _resources.AdditionalListener(
                "gateway",
                rows["gateway"],
                tcp_handler("gateway", "gateway"),
            ),
            _resources.AdditionalListener(
                "authentication",
                rows["authentication"],
                tcp_handler("game", "authentication"),
            ),
        )
        datagram_listener = None
        if "battle_udp" in rows:
            from v5_server.network.battle_endpoint import BattleEndpoint
            datagram_listener = _resources.DatagramListener(
                rows["battle_udp"], lambda: BattleEndpoint(initialization_plan._battle_sessions, event=event),
            )
        try:
            return asyncio.run(
                _resources.serve(
                    context,
                    prepared,
                    additional_listeners=listeners,
                    datagram_listener=datagram_listener,
                    owned_control_handler=gm_control.execute,
                )
            )
        finally:
            if hasattr(initialization_plan, "_battle_sessions"):
                initialization_plan._battle_sessions.close()
            initialization_plan.close()

    if initialization_plan is not None:
        initialization_plan.close()
    instance = context.get("instance_id") if type(context) is dict else None
    if not _resources._base._valid_instance(instance):
        instance = "unavailable"
    manifest = context.get("manifest") if type(context) is dict else None
    phase = manifest.get("phase") if type(manifest) is dict else None
    if type(phase) is not str or phase not in {
        "sdk",
        "gateway",
        "authentication",
        "initialization",
    }:
        phase = "unknown"
    print(
        json.dumps(
            {
                "event": "phase_rejected",
                "instance": instance,
                "phase": phase,
                "code": code,
            },
            separators=(",", ":"),
        ),
        file=sys.stderr,
        flush=True,
    )
    return 1
