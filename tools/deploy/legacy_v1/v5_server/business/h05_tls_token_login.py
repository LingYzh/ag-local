"""Serve a synthetic local token-login profile for one validated SDK seed."""
from __future__ import annotations

import asyncio
import base64
import binascii
from dataclasses import dataclass, field, replace
import hashlib
import hmac
import json
import math
import re
import sys
import time
from types import MappingProxyType

from v5_server.business import h05_tls_resources_probe as _resources
from v5_server.business import h05_tls_token_probe as _token_probe
from v5_server.business import local_sdk_cache_seed as _seed


MODE = "tls-token-login"
ENTRY = "v5_server.business.h05_tls_token_login"
TOKEN_LOGIN_PATH = _token_probe.TOKEN_LOGIN_PATH
MIX_LOGIN_PATH = "/mix-sdk-api/pass/user/login"
POLICY_PATH = "/sdk-api/pass/syscfg/getIndulgeLimitCfgInfo"
TOKEN_LOGIN_HANDLER = (
    f"POST https://{_resources.OPEN_HOST}{TOKEN_LOGIN_PATH}"
)
MIX_LOGIN_GET_HANDLER = (
    f"OBSERVE GET https://{_resources.OPEN_HOST}{MIX_LOGIN_PATH}"
)
MIX_LOGIN_POST_HANDLER = (
    f"OBSERVE POST https://{_resources.OPEN_HOST}{MIX_LOGIN_PATH}"
)
# Observation 15 captured the standalone anti-addiction policy request as
# POST/form (118 bytes) with appId, timestamp, nonce, and signature fields.
POLICY_HANDLER = f"POST https://{_resources.OPEN_HOST}{POLICY_PATH}"

ARTIFACT_ROLES = _token_probe.ARTIFACT_ROLES + ("sdk_token_response",)
DISABLED_PHASES = list(_resources.DISABLED_PHASES)
HANDLERS = (
    *_token_probe.HANDLERS[:6],
    TOKEN_LOGIN_HANDLER,
    MIX_LOGIN_GET_HANDLER,
    MIX_LOGIN_POST_HANDLER,
    POLICY_HANDLER,
)

MAX_CONFIG_BYTES = _resources.MAX_CONFIG_BYTES
MAX_TOKEN_RESPONSE_BYTES = 16 * 1024
MAX_QUERY_BYTES = _token_probe.MAX_QUERY_BYTES
MAX_BODY_BYTES = _token_probe.MAX_BODY_BYTES
MAX_FORM_PAIRS = _token_probe.MAX_FORM_PAIRS
MAX_JSON_DEPTH = _token_probe.MAX_JSON_DEPTH
MAX_JSON_NODES = _token_probe.MAX_JSON_NODES
MAX_STRING_LENGTH_METADATA = _token_probe.MAX_STRING_LENGTH_METADATA
MAX_SEED_AGE_MS = 30 * 24 * 60 * 60 * 1000
MAX_CLOCK_SKEW_MS = 300_000

CONFIG_FIELDS = frozenset(
    {
        "format_version",
        "tuple",
        "mode",
        "base_certificate_der_sha256",
        "open_certificate_der_sha256",
        "base_response_sha256",
        "update_response_sha256",
        "resource_index_sha256",
        "local_sdk_cache_seed_sha256",
        "sdk_token_response_sha256",
    }
)
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")
_APP_ID = re.compile(r"[0-9a-f]{32}\Z")
_TIMESTAMP = re.compile(r"[0-9]{13}\Z")
_NONCE = re.compile(r"[A-Za-z0-9]{6}\Z")
_SIGNATURE = re.compile(r"[0-9a-f]{32}\Z")
_TOKEN_FIELDS = frozenset({"appId", "timestamp", "nonce", "signature", "token"})
_POLICY_FIELDS = frozenset({"appId", "timestamp", "nonce", "signature"})
_TOKEN_METADATA_NAMES = frozenset(_token_probe._KNOWN_FIELDS)
_MIX_METADATA_NAMES = frozenset(
    {
        "token",
        "channelToken",
        "channelUserId",
        "appId",
        "gameId",
        "channelId",
        "targetChannelId",
        "timestamp",
        "nonce",
        "signature",
        "uid",
        "id",
        "userId",
        "deviceId",
        "device_id",
        "loginType",
        "type",
        "platformType",
        "params",
        "extraInfo",
        "data",
        "userInfo",
    }
)
_MIX_ENVELOPE_MAX_FIELDS = 32
_MIX_ENVELOPE_MAX_JSON_DEPTH = 6
_MIX_ENVELOPE_MAX_JSON_NODES = 256
_MIX_ENVELOPE_MAX_EVENT_JSON_BYTES = 6000
_MIX_SAFE_FIELD_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,47}\Z")
_MIX_LONG_HEX_RUN = re.compile(r"[0-9a-fA-F]{16,}")
_MIX_LONG_DIGITS_RUN = re.compile(r"[0-9]{8,}")
_MIX_JSON_FORMATS = frozenset(
    {
        "json-object",
        "json-string-object",
        "percent-json-object",
        "base64-json-object",
    }
)
_MIX_DIAGNOSTIC_CLASSIFICATIONS = frozenset(
    {
        "parsed",
        "invalid",
        "conflict",
        "timeout",
        "eof",
        "oversized",
        "unsupported",
        "opaque",
        "none",
    }
)
_MIX_DIAGNOSTIC_FORMATS = _MIX_JSON_FORMATS | frozenset(
    {"form", "opaque", "none", "invalid"}
)

ProbeError = _resources.ProbeError
_DuplicateJsonKey = _resources._DuplicateJsonKey
_RequestRejected = _resources._RequestRejected


def build_token_response(seed: _seed.LocalSdkCacheSeed) -> dict[str, object]:
    """Build the explicitly synthetic 26-field profile response for a validated seed."""
    if type(seed) is not _seed.LocalSdkCacheSeed:
        raise TypeError("seed must be a validated local SDK cache seed")
    return {
        "errorCode": "0",
        "data": {
            "userId": seed.sdk_user_id,
            "regionNo": "1",
            "phone": seed.phone,
            "nickName": "AGLocalLab",
            "birth": 946684800000,
            "gender": "male",
            "token": seed.sdk_token,
            "valid": False,
            "locked": False,
            "newMsgCount": 0,
            "totalRecharge": 0,
            "totalRechargeDis": "0.00",
            "realNameValid": True,
            "realNameValidResult": "succ",
            "adult": True,
            "realNameUpdateLimit": 0,
            "guest": False,
            "privList": [],
            "privPermList": [],
            "inviteLimit": False,
            "age": 26,
            "registerFlag": False,
            "birthday": "20000101",
            "securityValid": False,
            "loginType": "token",
            "indulgeLimitCfgInfo": {
                "realNameStatus": "on",
                "realNameDefResult": "succ",
                "realNameTip": "AGLocalLab local test profile",
                "indulgeTimeStatus": "off",
                "indulgeRechargeStatus": "off",
                "enableGameEvent": True,
            },
        },
    }


def token_response_bytes(seed: _seed.LocalSdkCacheSeed) -> bytes:
    """Return the canonical compact ASCII encoding of the synthetic response."""
    return json.dumps(
        build_token_response(seed),
        ensure_ascii=True,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("ascii")


def _policy_response_bytes(token_response: bytes) -> bytes:
    """Derive the public policy reply from the already validated profile."""
    profile = _resources._base._decode_json(token_response)
    policy = profile["data"]["indulgeLimitCfgInfo"]
    return json.dumps(
        {"errorCode": "0", "data": policy},
        ensure_ascii=True,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("ascii")


def _startup_config(raw: bytes) -> dict[str, object]:
    if type(raw) is not bytes or len(raw) > MAX_CONFIG_BYTES:
        raise ProbeError("h05-config-size")
    try:
        config = _resources._base._decode_json(raw)
    except _DuplicateJsonKey:
        raise ProbeError("h05-config-duplicate-key") from None
    except (ValueError, UnicodeError, RecursionError):
        raise ProbeError("h05-config-invalid") from None
    if type(config) is not dict or set(config) != CONFIG_FIELDS:
        raise ProbeError("h05-config-fields")
    if type(config["format_version"]) is not int or config["format_version"] != 1:
        raise ProbeError("h05-config-version")
    version_tuple = config["tuple"]
    if (
        type(version_tuple) is not dict
        or set(version_tuple) != {"app", "resource", "version"}
        or type(version_tuple["app"]) is not int
        or type(version_tuple["resource"]) is not int
        or type(version_tuple["version"]) is not str
        or version_tuple != {"app": 307, "resource": 321, "version": "5.3.1"}
    ):
        raise ProbeError("h05-config-tuple")
    if type(config["mode"]) is not str or config["mode"] != MODE:
        raise ProbeError("h05-config-mode")
    for name in CONFIG_FIELDS - {"format_version", "tuple", "mode"}:
        if type(config[name]) is not str or _SHA256.fullmatch(config[name]) is None:
            raise ProbeError("h05-config-digest")
    return config


def _strict_equal(actual: object, expected: object) -> bool:
    if type(actual) is not type(expected):
        return False
    if type(actual) is dict:
        return (
            actual.keys() == expected.keys()
            and all(_strict_equal(actual[key], expected[key]) for key in actual)
        )
    if type(actual) is list:
        return len(actual) == len(expected) and all(
            _strict_equal(left, right) for left, right in zip(actual, expected)
        )
    return actual == expected


def _validate_token_response(raw: bytes, expected_sha256: str, seed) -> bytes:
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_TOKEN_RESPONSE_BYTES:
        raise ProbeError("h05-token-response-size")
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ProbeError("h05-token-response-hash")
    try:
        value = _resources._base._decode_json(raw)
    except _DuplicateJsonKey:
        raise ProbeError("h05-token-response-duplicate-key") from None
    except (ValueError, UnicodeError, RecursionError):
        raise ProbeError("h05-token-response-invalid") from None
    if not _strict_equal(value, build_token_response(seed)):
        raise ProbeError("h05-token-response-policy")
    return raw


@dataclass(frozen=True, slots=True)
class _RequestHeader:
    method: str
    query: bytes
    body_bytes: int
    body_format: str
    invalid_state: str | None = None


@dataclass(frozen=True, slots=True)
class _TokenLoginExtension:
    base_response: bytes
    update_response: bytes
    token_response: bytes = field(repr=False)
    policy_response: bytes = field(repr=False)
    local_seed_id: str
    local_sdk_cache_seed_sha256: str
    sdk_token_response_sha256: str
    local_seed_token: str = field(repr=False)
    local_seed_created_unix_ms: int = field(repr=False)

    MODE = MODE

    def parse_plain_header(self, raw: bytes, instance: str):
        return _resources._parse_plain_header(raw, instance)

    def health_response(self, instance: str, digest: str) -> bytes:
        body = json.dumps(
            {
                "instance": instance,
                "manifest_sha256": digest,
                "mode": self.MODE,
                "sdk_passed": False,
                "business_passed": False,
                "business_acceptance": False,
                "hall_passed": False,
                "local_sdk_cache_seed_sha256": self.local_sdk_cache_seed_sha256,
                "local_seed_id": self.local_seed_id,
                "sdk_token_response_sha256": self.sdk_token_response_sha256,
            },
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("ascii")
        return _resources._json_response(body)

    async def handle_request(self, reader, raw: bytes, role: str) -> _resources.ExtensionResult:
        target = _token_probe._request_target(raw)
        if role == "update" and target is not None:
            path = target.partition(b"?")[0]
            if path == TOKEN_LOGIN_PATH.encode("ascii"):
                return await self._handle_token_login(reader, raw)
            if path == MIX_LOGIN_PATH.encode("ascii"):
                return await self._handle_mix_login(reader, raw)
            if path == POLICY_PATH.encode("ascii"):
                return await self._handle_policy_config(reader, raw, target)

        route = _resources._parse_tls_header(raw, role)
        response = (
            _resources._json_response(self.base_response)
            if route == "base"
            else _resources._json_response(self.update_response)
        )
        return _resources.ExtensionResult(response, route, status=200)

    async def _handle_token_login(self, reader, raw: bytes) -> _resources.ExtensionResult:
        header = _token_probe._token_request_header(raw, "update")
        query_fields: list[dict[str, object]] = []
        body_fields: list[dict[str, object]] = []
        unknown_field_count = 0
        query_values: dict[str, object] = {}
        body_values: dict[str, object] = {}
        target = _token_probe._request_target(raw)
        no_query = target == TOKEN_LOGIN_PATH.encode("ascii")
        state = header.invalid_state or "invalid"
        contract_rejection_reason = "parse"
        body = b""
        if header.invalid_state is None:
            if header.body_bytes:
                body, read_state = await _token_probe._read_body(reader, header.body_bytes)
                if read_state != "read":
                    state = read_state
            else:
                read_state = "read"
            if read_state == "read":
                try:
                    if header.query:
                        query_fields, query_unknown, query_values = _parse_form_object(
                            header.query, _TOKEN_METADATA_NAMES
                        )
                        unknown_field_count += query_unknown
                    if header.body_format == "form":
                        body_fields, body_unknown, body_values = _parse_form_object(
                            body, _TOKEN_METADATA_NAMES
                        )
                        unknown_field_count += body_unknown
                        state = "parsed"
                    elif header.body_format == "json":
                        body_fields, body_unknown, body_values = _parse_json_object(
                            body, _TOKEN_METADATA_NAMES
                        )
                        unknown_field_count += body_unknown
                        state = "parsed"
                    elif header.method == "GET" and header.body_format == "none":
                        state = "parsed"
                    else:
                        state = "unsupported"
                    if state == "parsed":
                        contract_rejection_reason = _token_contract_rejection_reason(
                            method=header.method,
                            body_format=header.body_format,
                            no_query=no_query,
                            unknown_field_count=unknown_field_count,
                            query_values=query_values,
                            body_values=body_values,
                            seed_token=self.local_seed_token,
                            seed_created_unix_ms=self.local_seed_created_unix_ms,
                            now_ms=time.time_ns() // 1_000_000,
                        )
                    else:
                        contract_rejection_reason = "encoding"
                except (
                    _DuplicateJsonKey,
                    _RequestRejected,
                    ValueError,
                    UnicodeError,
                    RecursionError,
                    OverflowError,
                    TypeError,
                ):
                    state = "invalid"
                    query_fields = []
                    body_fields = []
                    query_values = {}
                    body_values = {}
                    unknown_field_count = 0
                    contract_rejection_reason = "parse"

        token_values = []
        if "token" in query_values:
            token_values.append(query_values["token"])
        if "token" in body_values:
            token_values.append(body_values["token"])
        local_seed_token_matched = _matches_seed_token(
            token_values, self.local_seed_token
        )

        request_contract_matched = (
            state == "parsed" and contract_rejection_reason == "none"
        )
        app_id = body_values.get("appId")
        app_id_hash = (
            hashlib.sha256(app_id.encode("ascii")).hexdigest()
            if type(app_id) is str and _APP_ID.fullmatch(app_id)
            else None
        )
        event = MappingProxyType(
            {
                "method": header.method,
                "body_format": header.body_format,
                "body_bytes": min(MAX_BODY_BYTES + 1, header.body_bytes),
                "query_fields": query_fields,
                "body_fields": body_fields,
                "unknown_field_count": unknown_field_count,
                "observation_state": state,
                "local_seed_token_matched": bool(local_seed_token_matched),
                "request_contract_matched": bool(request_contract_matched),
                "contract_rejection_reason": contract_rejection_reason,
                "app_id_authenticated": False,
                "signature_authenticated": False,
                "response_kind": "local-token-profile" if request_contract_matched else "refusal",
                **({"sdk_app_id_sha256": app_id_hash} if app_id_hash is not None else {}),
            }
        )
        if request_contract_matched:
            return _resources.ExtensionResult(
                _resources._json_response(self.token_response),
                "token-login",
                (("sdk_token_request_shape", event),),
                status=200,
            )
        return _resources.ExtensionResult(
            _resources.REFUSAL_RESPONSE,
            "token-login",
            (("sdk_token_request_shape", event),),
            status=400,
        )

    async def _handle_policy_config(
        self, reader, raw: bytes, target: bytes
    ) -> _resources.ExtensionResult:
        header = _token_probe._token_request_header(
            _rewrite_policy_target(raw, target), "update"
        )
        query_fields: list[dict[str, object]] = []
        body_fields: list[dict[str, object]] = []
        unknown_field_count = 0
        query_values: dict[str, object] = {}
        body_values: dict[str, object] = {}
        state = header.invalid_state or "invalid"
        contract_rejection_reason = "parse"
        body = b""
        if header.invalid_state is None:
            if header.body_bytes:
                body, read_state = await _token_probe._read_body(
                    reader, header.body_bytes
                )
                if read_state != "read":
                    state = read_state
                    contract_rejection_reason = read_state
            else:
                read_state = "read"
            if read_state == "read":
                try:
                    if header.query:
                        query_fields, query_unknown, query_values = _parse_form_object(
                            header.query, _POLICY_FIELDS
                        )
                        unknown_field_count += query_unknown
                    if header.body_format == "form":
                        body_fields, body_unknown, body_values = _parse_form_object(
                            body, _POLICY_FIELDS
                        )
                        unknown_field_count += body_unknown
                        state = "parsed"
                    elif header.body_format == "json":
                        body_fields, body_unknown, body_values = _parse_json_object(
                            body, _POLICY_FIELDS
                        )
                        unknown_field_count += body_unknown
                        state = "parsed"
                    elif header.method == "GET" and header.body_format == "none":
                        state = "parsed"
                    else:
                        state = "unsupported"
                    if state == "parsed":
                        contract_rejection_reason = _policy_candidate_rejection_reason(
                            method=header.method,
                            body_format=header.body_format,
                            no_query=target == POLICY_PATH.encode("ascii"),
                            unknown_field_count=unknown_field_count,
                            query_values=query_values,
                            body_values=body_values,
                            seed_created_unix_ms=self.local_seed_created_unix_ms,
                            now_ms=time.time_ns() // 1_000_000,
                        )
                    else:
                        contract_rejection_reason = "encoding"
                except (
                    _DuplicateJsonKey,
                    _RequestRejected,
                    ValueError,
                    UnicodeError,
                    RecursionError,
                    OverflowError,
                    TypeError,
                ):
                    state = "invalid"
                    query_fields = []
                    body_fields = []
                    query_values = {}
                    body_values = {}
                    unknown_field_count = 0
                    contract_rejection_reason = "parse"

        request_contract_matched = (
            state == "parsed" and contract_rejection_reason == "none"
        )
        event = MappingProxyType(
            {
                "method": header.method,
                "body_format": header.body_format,
                "body_bytes": min(MAX_BODY_BYTES + 1, header.body_bytes),
                "query_fields": query_fields,
                "body_fields": body_fields,
                "unknown_field_count": unknown_field_count,
                "observation_state": state,
                "request_contract_matched": bool(request_contract_matched),
                "contract_rejection_reason": contract_rejection_reason,
                "app_id_authenticated": False,
                "signature_authenticated": False,
                "public_configuration": True,
                "response_kind": (
                    "public-policy-configuration"
                    if request_contract_matched
                    else "refusal"
                ),
            }
        )
        if request_contract_matched:
            return _resources.ExtensionResult(
                _resources._json_response(self.policy_response),
                "policy-config",
                (("sdk_policy_request_shape", event),),
                status=200,
            )
        return _resources.ExtensionResult(
            _resources.REFUSAL_RESPONSE,
            "policy-config",
            (("sdk_policy_request_shape", event),),
            status=400,
        )

    async def _handle_mix_login(self, reader, raw: bytes) -> _resources.ExtensionResult:
        header = _mix_request_header(raw, "update")
        query_fields: list[dict[str, object]] = []
        body_fields: list[dict[str, object]] = []
        unknown_field_count = 0
        query_values: dict[str, object] = {}
        body_values: dict[str, object] = {}
        state = header.invalid_state or "invalid"
        diagnostic_read_state = header.invalid_state or "invalid"
        body = b""
        if header.invalid_state is None:
            if header.body_bytes:
                body, read_state = await _token_probe._read_body(reader, header.body_bytes)
                diagnostic_read_state = read_state
                if read_state != "read":
                    state = read_state
            else:
                read_state = "read"
                diagnostic_read_state = "read"
            if read_state == "read":
                try:
                    if header.query:
                        query_fields, query_unknown, query_values = _parse_form_object(
                            header.query, _MIX_METADATA_NAMES
                        )
                        unknown_field_count += query_unknown
                    if header.body_format == "form":
                        body_fields, body_unknown, body_values = _parse_form_object(
                            body, _MIX_METADATA_NAMES
                        )
                        unknown_field_count += body_unknown
                        state = "parsed"
                    elif header.body_format == "json":
                        body_fields, body_unknown, body_values = _parse_json_object(
                            body, _MIX_METADATA_NAMES
                        )
                        unknown_field_count += body_unknown
                        state = "parsed"
                    elif header.method == "GET" and header.body_format == "none":
                        state = "parsed"
                    else:
                        state = "unsupported"
                except (
                    _DuplicateJsonKey,
                    _RequestRejected,
                    ValueError,
                    UnicodeError,
                    RecursionError,
                    OverflowError,
                    TypeError,
                ):
                    state = "invalid"
                    query_fields = []
                    body_fields = []
                    query_values = {}
                    body_values = {}
                    unknown_field_count = 0

        mix_conflict = any(
            name in body_values and not _strict_equal(value, body_values[name])
            for name, value in query_values.items()
        )
        if mix_conflict and state == "parsed":
            state = "invalid"
        token_values = []
        if "token" in query_values:
            token_values.append(query_values["token"])
        if "token" in body_values:
            token_values.append(body_values["token"])
        event = MappingProxyType(
            {
                "method": header.method,
                "body_format": header.body_format,
                "body_bytes": min(MAX_BODY_BYTES + 1, header.body_bytes),
                "query_fields": query_fields,
                "body_fields": body_fields,
                "unknown_field_count": unknown_field_count,
                "observation_state": state,
                "local_seed_token_matched": bool(
                    not mix_conflict
                    and state == "parsed"
                    and _matches_seed_token(token_values, self.local_seed_token)
                ),
            }
        )
        envelope_event = _mix_envelope_shape_event(
            header=header,
            body=body,
            read_state=diagnostic_read_state,
            seed_token=self.local_seed_token,
            force_conflict=mix_conflict,
        )
        return _resources.ExtensionResult(
            _resources.REFUSAL_RESPONSE,
            "mix-login",
            (
                ("sdk_mix_request_shape", event),
                ("sdk_mix_envelope_shape", envelope_event),
            ),
            status=400,
        )


def _matches_seed_token(values: list[object], seed_token: str) -> bool:
    if not values or any(type(value) is not str or not value.isascii() for value in values):
        return False
    return all(hmac.compare_digest(value, seed_token) for value in values)


def _rewrite_policy_target(raw: bytes, target: bytes) -> bytes:
    """Adapt this exact local route for the bounded token-header parser."""
    policy_path = POLICY_PATH.encode("ascii")
    request_line, separator, remainder = raw.partition(b"\r\n")
    parts = request_line.split(b" ")
    if not separator or len(parts) != 3 or parts[1] != target:
        return raw
    parts[1] = TOKEN_LOGIN_PATH.encode("ascii") + target[len(policy_path) :]
    return b" ".join(parts) + separator + remainder


def _policy_candidate_rejection_reason(
    *,
    method: str,
    body_format: str,
    no_query: bool,
    unknown_field_count: int,
    query_values: dict[str, object],
    body_values: dict[str, object],
    seed_created_unix_ms: int,
    now_ms: int,
) -> str:
    """Check the observed four-field POST/form shape without authenticating it."""
    if method != "POST":
        return "method"
    if body_format != "form":
        return "encoding"
    if not no_query or query_values:
        return "query"
    if unknown_field_count != 0 or set(body_values) != _POLICY_FIELDS:
        return "fields"
    if any(
        type(body_values[name]) is not str or not body_values[name]
        for name in _POLICY_FIELDS
    ):
        return "fields"
    app_id = body_values["appId"]
    timestamp = body_values["timestamp"]
    nonce = body_values["nonce"]
    signature = body_values["signature"]
    if not _APP_ID.fullmatch(app_id):
        return "app-id-format"
    if not _TIMESTAMP.fullmatch(timestamp):
        return "timestamp-format"
    if abs(int(timestamp) - now_ms) > MAX_CLOCK_SKEW_MS:
        return "clock-window"
    if not _NONCE.fullmatch(nonce):
        return "nonce-format"
    if not _SIGNATURE.fullmatch(signature):
        return "signature-format"
    if (
        seed_created_unix_ms > now_ms + MAX_CLOCK_SKEW_MS
        or now_ms - seed_created_unix_ms > MAX_SEED_AGE_MS
    ):
        return "seed-window"
    # These values are checked for syntax only; this public config route does
    # not authenticate the app ID or signature.
    return "none"


def _token_contract_rejection_reason(
    *,
    method: str,
    body_format: str,
    no_query: bool,
    unknown_field_count: int,
    query_values: dict[str, object],
    body_values: dict[str, object],
    seed_token: str,
    seed_created_unix_ms: int,
    now_ms: int,
) -> str:
    if method != "POST":
        return "method"
    if body_format != "form":
        return "encoding"
    if not no_query or query_values:
        return "query"
    if unknown_field_count != 0 or set(body_values) != _TOKEN_FIELDS:
        return "fields"
    if any(type(body_values[name]) is not str or not body_values[name] for name in _TOKEN_FIELDS):
        return "fields"
    app_id = body_values["appId"]
    timestamp = body_values["timestamp"]
    nonce = body_values["nonce"]
    signature = body_values["signature"]
    token = body_values["token"]
    if not _APP_ID.fullmatch(app_id):
        return "app-id-format"
    if not _TIMESTAMP.fullmatch(timestamp):
        return "timestamp-format"
    if abs(int(timestamp) - now_ms) > MAX_CLOCK_SKEW_MS:
        return "clock-window"
    if not _NONCE.fullmatch(nonce):
        return "nonce-format"
    if not _SIGNATURE.fullmatch(signature):
        return "signature-format"
    if not token.isascii() or not hmac.compare_digest(token, seed_token):
        return "token-mismatch"
    if (
        seed_created_unix_ms > now_ms + MAX_CLOCK_SKEW_MS
        or now_ms - seed_created_unix_ms > MAX_SEED_AGE_MS
    ):
        return "seed-window"
    # The signature is intentionally shape-checked only; this isolated fixture
    # does not implement or claim SDK signature authentication.
    return "none"


def _json_type(value: object) -> str:
    if value is None:
        return "null"
    if type(value) is bool:
        return "boolean"
    if type(value) is int:
        return "integer"
    if type(value) is float:
        return "number"
    if type(value) is str:
        return "string"
    if type(value) is dict:
        return "object"
    if type(value) is list:
        return "array"
    raise ValueError


def _metadata(name: str, value: object) -> dict[str, object]:
    value_type = _json_type(value)
    item: dict[str, object] = {"name": name, "value_type": value_type}
    if type(value) is str:
        item["length"] = min(MAX_STRING_LENGTH_METADATA, len(value))
    return item


def _parse_form_object(
    raw: bytes, whitelist: frozenset[str]
) -> tuple[list[dict[str, object]], int, dict[str, object]]:
    if type(raw) is not bytes or len(raw) > MAX_BODY_BYTES:
        raise ValueError
    raw.decode("utf-8", errors="strict")
    if not raw:
        return [], 0, {}
    pairs = raw.split(b"&")
    if len(pairs) > MAX_FORM_PAIRS:
        raise ValueError
    found: dict[str, str] = {}
    seen: set[str] = set()
    unknown = 0
    for pair in pairs:
        if not pair:
            raise ValueError
        raw_name, separator, raw_value = pair.partition(b"=")
        if not raw_name or not separator:
            raise ValueError
        _resources._validate_percent_escapes(raw_name)
        _resources._validate_percent_escapes(raw_value)
        name = _token_probe._decode_component(raw_name)
        value = _token_probe._decode_component(raw_value)
        if name in seen:
            raise ValueError
        seen.add(name)
        if name not in whitelist:
            unknown += 1
            continue
        found[name] = value
    fields = [_metadata(name, found[name]) for name in sorted(whitelist) if name in found]
    return fields, unknown, found


def _parse_json_object(
    raw: bytes, whitelist: frozenset[str]
) -> tuple[list[dict[str, object]], int, dict[str, object]]:
    if type(raw) is not bytes or len(raw) > MAX_BODY_BYTES:
        raise ValueError
    value = _resources._base._decode_json(raw)
    if type(value) is not dict or len(value) > MAX_FORM_PAIRS:
        raise ValueError
    _token_probe._validate_json_complexity(value)
    found: dict[str, object] = {}
    unknown = 0
    for name, field_value in value.items():
        if type(name) is not str:
            raise ValueError
        if name not in whitelist:
            unknown += 1
            continue
        found[name] = field_value
    fields = [_metadata(name, found[name]) for name in sorted(whitelist) if name in found]
    return fields, unknown, found


def _validate_mix_json_complexity(value: object) -> None:
    stack = [(value, 1)]
    node_count = 0
    while stack:
        node, depth = stack.pop()
        node_count += 1
        if node_count > _MIX_ENVELOPE_MAX_JSON_NODES or depth > _MIX_ENVELOPE_MAX_JSON_DEPTH:
            raise ValueError
        if type(node) is dict:
            for name, child in node.items():
                if type(name) is not str:
                    raise ValueError
                stack.append((child, depth + 1))
        elif type(node) is list:
            stack.extend((child, depth + 1) for child in node)
        else:
            if type(node) is float and not math.isfinite(node):
                raise ValueError
            _json_type(node)


def _decode_mix_json(raw: bytes) -> object:
    if type(raw) is not bytes or len(raw) > MAX_BODY_BYTES:
        raise ValueError
    value = _resources._base._decode_json(raw)
    _validate_mix_json_complexity(value)
    return value


def _parse_mix_json_object(raw: bytes) -> dict[str, object] | None:
    stripped = raw.lstrip(b" \t\r\n")
    if not stripped.startswith(b"{"):
        return None
    value = _decode_mix_json(raw)
    if type(value) is not dict:
        return None
    return value


def _decode_mix_wrapper_string(value: str) -> tuple[dict[str, object] | None, str]:
    """Decode one bounded JSON, percent, or strict base64 object wrapper."""
    raw = value.encode("utf-8", errors="strict")
    if len(raw) > MAX_BODY_BYTES:
        return None, "opaque"
    stripped = raw.lstrip(b" \t\r\n")

    if stripped.startswith(b"{"):
        parsed = _parse_mix_json_object(raw)
        if parsed is not None:
            return parsed, "json-object"
    elif stripped.startswith(b'"'):
        parsed_string = _decode_mix_json(raw)
        if type(parsed_string) is str:
            inner = parsed_string.encode("utf-8", errors="strict")
            inner_object = _parse_mix_json_object(inner)
            if inner_object is not None:
                return inner_object, "json-string-object"

    if b"%" in raw:
        try:
            _resources._validate_percent_escapes(raw)
            percent_decoded = _resources._percent_decode(raw)
        except (_RequestRejected, ValueError):
            percent_decoded = b""
        if percent_decoded.lstrip(b" \t\r\n").startswith(b"{"):
            parsed = _parse_mix_json_object(percent_decoded)
            if parsed is not None:
                return parsed, "percent-json-object"

    try:
        encoded = raw.decode("ascii", errors="strict")
        decoded = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError, UnicodeError):
        decoded = b""
    else:
        if base64.b64encode(decoded) == raw and decoded.lstrip(b" \t\r\n").startswith(b"{"):
            parsed = _parse_mix_json_object(decoded)
            if parsed is not None:
                return parsed, "base64-json-object"
    return None, "opaque"


def _mix_field_name(name: str, seed_token: str) -> tuple[str, bool]:
    if type(name) is not str or _MIX_SAFE_FIELD_NAME.fullmatch(name) is None:
        return "withheld", True
    folded = name.casefold()
    seed_uid_suffix = seed_token.rpartition(".")[2].casefold()
    sensitive_fragments = (
        "seedtoken",
        "seeduidsuffix",
        "seededphone",
        seed_token.casefold(),
        seed_uid_suffix,
        _seed.PHONE.casefold(),
        _seed.PASSWORD.casefold(),
    )
    if (
        _MIX_LONG_HEX_RUN.search(name) is not None
        or _MIX_LONG_DIGITS_RUN.search(name) is not None
        or any(fragment and fragment in folded for fragment in sensitive_fragments)
    ):
        return "withheld", True
    return name, False


def _mix_field_metadata(
    *,
    name: str,
    value: object,
    source: str,
    seed_token: str,
    parent_name: str | None = None,
    nested_format: str | None = None,
) -> tuple[dict[str, object], bool]:
    safe_name, name_withheld = _mix_field_name(name, seed_token)
    metadata: dict[str, object] = {
        "source": source,
        "name": safe_name,
        "name_withheld": name_withheld,
        "value_type": _json_type(value),
    }
    if type(value) is str:
        metadata["length"] = min(MAX_STRING_LENGTH_METADATA, len(value))
    if nested_format is not None:
        metadata["nested_format"] = nested_format
    if parent_name is not None:
        safe_parent_name, parent_name_withheld = _mix_field_name(parent_name, seed_token)
        metadata["parent_name"] = safe_parent_name
        metadata["parent_name_withheld"] = parent_name_withheld
    return metadata, name_withheld or (parent_name is not None and parent_name_withheld)


def _mix_value_flags(
    values: list[object], seed_token: str
) -> tuple[bool, bool]:
    seed_uid_text = seed_token.rpartition(".")[2]
    try:
        seed_uid = int(seed_uid_text)
    except ValueError:
        return False, False
    token_seen = False
    sdk_user_id_seen = False
    stack = list(values)
    while stack:
        value = stack.pop()
        if type(value) is dict:
            stack.extend(value.values())
        elif type(value) is list:
            stack.extend(value)
        elif type(value) is str:
            if value.isascii() and hmac.compare_digest(value, seed_token):
                token_seen = True
            if value == seed_uid_text:
                sdk_user_id_seen = True
        elif type(value) is int and value == seed_uid:
            sdk_user_id_seen = True
    return token_seen, sdk_user_id_seen


def _mix_envelope_shape_event(
    *,
    header: _RequestHeader,
    body: bytes,
    read_state: str,
    seed_token: str,
    force_conflict: bool = False,
) -> MappingProxyType:
    """Return bounded field shape only; no request values enter the journal."""
    empty_fields: list[dict[str, object]] = []

    def event(
        classification: str,
        format_label: str,
        *,
        top_fields: list[dict[str, object]] | None = None,
        nested_fields: list[dict[str, object]] | None = None,
        top_fields_truncated: bool = False,
        nested_fields_truncated: bool = False,
        unsafe_name_withheld: bool = False,
        token_seen: bool = False,
        sdk_user_id_seen: bool = False,
    ) -> MappingProxyType:
        if classification not in _MIX_DIAGNOSTIC_CLASSIFICATIONS:
            classification = "invalid"
        if format_label not in _MIX_DIAGNOSTIC_FORMATS:
            format_label = "invalid"
        payload: dict[str, object] = {
            "classification": classification,
            "format": format_label,
            "top_fields": empty_fields if top_fields is None else top_fields,
            "nested_fields": empty_fields if nested_fields is None else nested_fields,
            "top_fields_truncated": bool(top_fields_truncated),
            "nested_fields_truncated": bool(nested_fields_truncated),
            "unsafe_name_withheld": bool(unsafe_name_withheld),
            "local_seed_token_seen": bool(token_seen),
            "local_sdk_user_id_seen": bool(sdk_user_id_seen),
        }
        while len(json.dumps(payload, ensure_ascii=True).encode("ascii")) > (
            _MIX_ENVELOPE_MAX_EVENT_JSON_BYTES
        ):
            nested_rows = payload["nested_fields"]
            top_rows = payload["top_fields"]
            if type(nested_rows) is list and nested_rows:
                nested_rows.pop()
                payload["nested_fields_truncated"] = True
            elif type(top_rows) is list and top_rows:
                top_rows.pop()
                payload["top_fields_truncated"] = True
            else:
                break
        return MappingProxyType(payload)

    if header.invalid_state is not None:
        classification = (
            "oversized" if header.invalid_state == "oversized" else "invalid"
        )
        return event(classification, "invalid")
    if read_state != "read":
        classification = read_state if read_state in {"timeout", "eof"} else "invalid"
        return event(classification, "invalid")
    if force_conflict:
        format_label = (
            "form"
            if header.body_format == "form" or header.query
            else "json-object"
            if header.body_format == "json"
            else "none"
        )
        return event("conflict", format_label)
    if header.body_format == "unsupported":
        return event("unsupported", "opaque")
    if header.body_format not in {"form", "json", "none"}:
        return event("invalid", "invalid")

    query_records: list[tuple[str, object]] = []
    body_records: list[tuple[str, object]] = []
    observed_values: list[object] = []
    format_label = "none"
    classification = "parsed"
    try:
        if header.query:
            query_records = _decode_mix_form(header.query, MAX_QUERY_BYTES)
            observed_values.extend(value for _name, value in query_records)
            format_label = "form"

        if header.body_format == "form":
            body_records = _decode_mix_form(body, MAX_BODY_BYTES)
            observed_values.extend(value for _name, value in body_records)
            format_label = "form"
        elif header.body_format == "json":
            root = _decode_mix_json(body)
            if type(root) is dict:
                body_records = list(root.items())
                observed_values.extend(root.values())
                format_label = "json-object"
            elif type(root) is str:
                observed_values.append(root)
                wrapped, wrapped_format = _decode_mix_wrapper_string(root)
                if wrapped is None:
                    format_label = "opaque"
                    classification = "opaque"
                else:
                    body_records = list(wrapped.items())
                    observed_values.extend(wrapped.values())
                    format_label = (
                        "json-string-object"
                        if wrapped_format == "json-object"
                        else wrapped_format
                    )
            else:
                observed_values.append(root)
                format_label = "opaque"
                classification = "opaque"
        elif header.body_format == "none":
            if header.method != "GET":
                return event("unsupported", "opaque")
            if header.query:
                format_label = "form"
        else:
            return event("unsupported", "opaque")

        query_by_name = dict(query_records)
        body_by_name = dict(body_records)
        if any(
            name in body_by_name and not _strict_equal(value, body_by_name[name])
            for name, value in query_by_name.items()
        ):
            return event("conflict", format_label)

        records = [
            *(('query', name, value) for name, value in query_records),
            *(('body', name, value) for name, value in body_records),
        ]
        top_fields: list[dict[str, object]] = []
        nested_fields: list[dict[str, object]] = []
        top_truncated = False
        nested_truncated = False
        unsafe_name_withheld = False
        nested_values: list[object] = []
        for source, name, value in records:
            nested_object: dict[str, object] | None = None
            nested_format: str | None = None
            if type(value) is dict:
                nested_object = value
                nested_format = "json-object"
            elif type(value) is str:
                nested_object, nested_format = _decode_mix_wrapper_string(value)
            if len(top_fields) < _MIX_ENVELOPE_MAX_FIELDS:
                metadata, withheld = _mix_field_metadata(
                    name=name,
                    value=value,
                    source=source,
                    seed_token=seed_token,
                    nested_format=nested_format,
                )
                top_fields.append(metadata)
                unsafe_name_withheld = unsafe_name_withheld or withheld
            else:
                top_truncated = True
                safe_name, withheld = _mix_field_name(name, seed_token)
                unsafe_name_withheld = unsafe_name_withheld or withheld
            if nested_object is None:
                continue
            nested_values.extend(nested_object.values())
            for nested_name, nested_value in nested_object.items():
                if len(nested_fields) < _MIX_ENVELOPE_MAX_FIELDS:
                    metadata, withheld = _mix_field_metadata(
                        name=nested_name,
                        value=nested_value,
                        source=source,
                        seed_token=seed_token,
                        parent_name=name,
                    )
                    nested_fields.append(metadata)
                    unsafe_name_withheld = unsafe_name_withheld or withheld
                else:
                    nested_truncated = True
                    _safe_nested_name, withheld = _mix_field_name(
                        nested_name, seed_token
                    )
                    _safe_parent_name, parent_withheld = _mix_field_name(
                        name, seed_token
                    )
                    unsafe_name_withheld = (
                        unsafe_name_withheld or withheld or parent_withheld
                    )

        # Search both exposed and nested parsed scalars without retaining them
        # in the event or deriving a digest from any request value.
        token_seen, sdk_user_id_seen = _mix_value_flags(
            [*observed_values, *nested_values], seed_token
        )
        return event(
            classification,
            format_label,
            top_fields=top_fields,
            nested_fields=nested_fields,
            top_fields_truncated=top_truncated,
            nested_fields_truncated=nested_truncated,
            unsafe_name_withheld=unsafe_name_withheld,
            token_seen=token_seen,
            sdk_user_id_seen=sdk_user_id_seen,
        )
    except (
        _DuplicateJsonKey,
        _RequestRejected,
        ValueError,
        UnicodeError,
        RecursionError,
        OverflowError,
        TypeError,
    ):
        return event("invalid", "invalid")


def _decode_mix_form(raw: bytes, maximum_bytes: int) -> list[tuple[str, str]]:
    if type(raw) is not bytes or len(raw) > maximum_bytes:
        raise ValueError
    raw.decode("utf-8", errors="strict")
    if not raw:
        return []
    pairs = raw.split(b"&")
    if len(pairs) > _MIX_ENVELOPE_MAX_FIELDS:
        raise ValueError
    found: list[tuple[str, str]] = []
    seen: set[str] = set()
    for pair in pairs:
        if not pair:
            raise ValueError
        raw_name, separator, raw_value = pair.partition(b"=")
        if not raw_name or not separator:
            raise ValueError
        _resources._validate_percent_escapes(raw_name)
        _resources._validate_percent_escapes(raw_value)
        name = _token_probe._decode_component(raw_name)
        value = _token_probe._decode_component(raw_value)
        if name in seen:
            raise ValueError
        seen.add(name)
        found.append((name, value))
    return found


def _request_method(raw: bytes) -> str:
    if type(raw) is not bytes:
        return "other"
    parts = raw.split(b"\r\n", 1)[0].split(b" ")
    if parts and parts[0] in (b"GET", b"POST"):
        return parts[0].decode("ascii")
    return "other"


def _mix_request_header(raw: bytes, role: str) -> _RequestHeader:
    method = _request_method(raw)

    def invalid(state: str = "invalid", body_bytes: int = 0, body_format: str = "none", query: bytes = b""):
        return _RequestHeader(method, query, min(MAX_BODY_BYTES + 1, body_bytes), body_format, state)

    if role != "update" or type(raw) is not bytes or not raw.endswith(b"\r\n\r\n"):
        return invalid()
    lines = raw[:-4].split(b"\r\n")
    if not lines:
        return invalid()
    request_parts = lines[0].split(b" ")
    if len(request_parts) != 3 or request_parts[2] != b"HTTP/1.1":
        return invalid()
    method_bytes, target, _version = request_parts
    if method_bytes not in (b"GET", b"POST") or b"#" in target or b"://" in target:
        return invalid()
    try:
        _resources._validate_percent_escapes(target)
    except _RequestRejected:
        return invalid()
    path, separator, query = target.partition(b"?")
    if path != MIX_LOGIN_PATH.encode("ascii"):
        return invalid(query=query)
    content_length_rows = []
    for index, line in enumerate(lines[1:], start=1):
        name, sep, _value = line.partition(b":")
        if sep and name.lower() == b"content-length":
            content_length_rows.append((index, name, _value))
    if len(content_length_rows) > 1:
        return invalid(query=query)
    body_bytes = 0
    sanitized_lines = list(lines)
    if content_length_rows:
        index, name, raw_length = content_length_rows[0]
        raw_length = raw_length.strip(b" \t")
        if not raw_length or any(byte < 48 or byte > 57 for byte in raw_length):
            return invalid(query=query)
        for byte in raw_length:
            body_bytes = min(MAX_BODY_BYTES + 1, body_bytes * 10 + byte - 48)
        sanitized_lines[index] = name + b": 0"
    elif method_bytes == b"POST":
        return invalid(query=query)
    if body_bytes > MAX_BODY_BYTES:
        return invalid("oversized", body_bytes, query=query)
    if method_bytes == b"GET" and body_bytes != 0:
        return invalid(query=query)
    sanitized = b"\r\n".join(sanitized_lines) + b"\r\n\r\n"
    try:
        request_line, headers = _resources._base._header_parts(sanitized)
    except _RequestRejected:
        return invalid(body_bytes=body_bytes, query=query)
    parsed_parts = request_line.split(b" ")
    if (
        len(parsed_parts) != 3
        or parsed_parts[0] not in (b"GET", b"POST")
        or parsed_parts[2] != b"HTTP/1.1"
        or headers.get(b"host") not in _token_probe._OPEN_HOST_BYTES
    ):
        return invalid(body_bytes=body_bytes, query=query)
    if separator and len(query) > MAX_QUERY_BYTES:
        return invalid("oversized", body_bytes, query=query)
    content_type = headers.get(b"content-type", b"")
    if method_bytes == b"GET" and body_bytes == 0:
        body_format = "none" if b"content-type" not in headers else "unsupported"
    else:
        body_format = _token_probe._media_type(content_type)
    return _RequestHeader(
        method_bytes.decode("ascii"), query if separator else b"", body_bytes, body_format
    )


def prepare(context) -> _resources._Prepared:
    """Bind and validate every token-login artifact before the listener starts."""
    binding = _resources.prepare_context_binding(
        context,
        entry=ENTRY,
        artifact_roles=ARTIFACT_ROLES,
        handlers=HANDLERS,
    )
    artifacts = binding.artifacts
    config = _startup_config(artifacts["sdk_probe_config"])
    seed_bytes = artifacts["local_sdk_cache_seed"]
    if type(seed_bytes) is not bytes or len(seed_bytes) > _seed.MAX_SEED_BYTES:
        raise ProbeError("h05-local-seed-size")
    seed_hash = hashlib.sha256(seed_bytes).hexdigest()
    if seed_hash != config["local_sdk_cache_seed_sha256"]:
        raise ProbeError("h05-local-seed-hash")
    try:
        seed = _seed.parse_seed(seed_bytes)
    except (ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
        raise ProbeError("h05-local-seed-invalid") from None

    response_raw = artifacts["sdk_token_response"]
    token_response = _validate_token_response(
        response_raw, config["sdk_token_response_sha256"], seed
    )
    policy_response = _policy_response_bytes(token_response)
    prepared = _resources.prepare_resources(context, config)
    extension = _TokenLoginExtension(
        base_response=prepared.base_response,
        update_response=prepared.update_response,
        token_response=token_response,
        policy_response=policy_response,
        local_seed_id=seed.seed_id,
        local_sdk_cache_seed_sha256=seed_hash,
        sdk_token_response_sha256=config["sdk_token_response_sha256"],
        local_seed_token=seed.sdk_token,
        local_seed_created_unix_ms=seed.created_unix_ms,
    )
    return replace(prepared, extension=extension)


def runtime_identity(context):
    """Expose the same manifest-bound identity check used by the resources service."""
    return _resources._runtime_identity(context)


def run(context) -> int:
    """Validate bound inputs before entering the shared loopback TLS listener."""
    try:
        prepared = prepare(context)
        runtime_identity(context)
    except ProbeError as error:
        code = error.code
    except (KeyError, TypeError, ValueError, OSError):
        code = "h05-context-invalid"
    else:
        return asyncio.run(_resources.serve(context, prepared))
    instance = context.get("instance_id") if type(context) is dict else None
    if not _resources._base._valid_instance(instance):
        instance = "unavailable"
    print(
        json.dumps(
            {"event": "phase_rejected", "instance": instance, "phase": "sdk", "code": code},
            separators=(",", ":"),
        ),
        file=sys.stderr,
        flush=True,
    )
    return 1
