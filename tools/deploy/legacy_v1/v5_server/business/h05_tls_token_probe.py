"""Observe one SDK token-login request shape and refuse it locally."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field, replace
import hashlib
import json
import re
import sys
from types import MappingProxyType

from v5_server.business import h05_tls_resources_probe as _resources
from v5_server.business import local_sdk_cache_seed as _seed


MODE = "tls-token-probe"
ENTRY = "v5_server.business.h05_tls_token_probe"
TOKEN_LOGIN_PATH = "/sdk-api/pass/user/loginByToken"
TOKEN_LOGIN_BYTES = TOKEN_LOGIN_PATH.encode("ascii")
TOKEN_LOGIN_GET_HANDLER = f"OBSERVE GET https://{_resources.OPEN_HOST}{TOKEN_LOGIN_PATH}"
TOKEN_LOGIN_POST_HANDLER = f"OBSERVE POST https://{_resources.OPEN_HOST}{TOKEN_LOGIN_PATH}"

ARTIFACT_ROLES = _resources.ARTIFACT_ROLES + ("local_sdk_cache_seed",)
DISABLED_PHASES = list(_resources.DISABLED_PHASES)
HANDLERS = (
    _resources.CONNECT_BASE_HANDLER,
    _resources.CONNECT_UPDATE_HANDLER,
    _resources.HEALTH_HANDLER,
    _resources.BASE_HANDLER,
    _resources.UPDATE_HANDLER,
    _resources.RESOURCE_HANDLER,
    TOKEN_LOGIN_GET_HANDLER,
    TOKEN_LOGIN_POST_HANDLER,
)

MAX_CONFIG_BYTES = _resources.MAX_CONFIG_BYTES
MAX_QUERY_BYTES = 2048
MAX_BODY_BYTES = 8192
MAX_FORM_PAIRS = 64
MAX_JSON_DEPTH = 4
MAX_JSON_NODES = 64
MAX_STRING_LENGTH_METADATA = 129

_CONFIG_FIELDS = frozenset(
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
    }
)
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")
_OPEN_HOST_BYTES = frozenset(
    {
        _resources.OPEN_HOST.encode("ascii"),
        _resources.OPEN_AUTHORITY.encode("ascii"),
    }
)
_KNOWN_FIELDS = (
    "appId",
    "timestamp",
    "nonce",
    "signature",
    "token",
    "userId",
    "uid",
    "account",
    "regionNo",
    "phone",
    "phoneNumber",
    "areaCode",
    "loginType",
    "type",
    "deviceId",
    "device_id",
    "sdkVersion",
    "channelId",
)
_KNOWN_FIELD_SET = frozenset(_KNOWN_FIELDS)

ProbeError = _resources.ProbeError
_DuplicateJsonKey = _resources._DuplicateJsonKey
_RequestRejected = _resources._RequestRejected


def _startup_config(raw: bytes) -> dict:
    if type(raw) is not bytes or len(raw) > MAX_CONFIG_BYTES:
        raise ProbeError("h05-config-size")
    try:
        config = _resources._base._decode_json(raw)
    except _DuplicateJsonKey:
        raise ProbeError("h05-config-duplicate-key") from None
    except (ValueError, UnicodeError, RecursionError):
        raise ProbeError("h05-config-invalid") from None
    if type(config) is not dict or set(config) != _CONFIG_FIELDS:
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
    for name in _CONFIG_FIELDS - {"format_version", "tuple", "mode"}:
        if type(config[name]) is not str or _SHA256.fullmatch(config[name]) is None:
            raise ProbeError("h05-config-digest")
    return config


@dataclass(frozen=True, slots=True)
class _TokenHeader:
    method: str
    query: bytes
    body_bytes: int
    body_format: str
    invalid_state: str | None = None


@dataclass(frozen=True, slots=True)
class _TokenProbeExtension:
    base_response: bytes
    update_response: bytes
    local_seed_id: str
    local_sdk_cache_seed_sha256: str
    local_seed_token: str = field(repr=False)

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
            },
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("ascii")
        return _resources._json_response(body)

    async def handle_request(self, reader, raw: bytes, role: str) -> _resources.ExtensionResult:
        target = _request_target(raw)
        if role == "update" and target is not None:
            path = target.partition(b"?")[0]
            if path == TOKEN_LOGIN_BYTES:
                return await self._handle_token_login(reader, raw)

        route = _resources._parse_tls_header(raw, role)
        response = (
            _resources._json_response(self.base_response)
            if route == "base"
            else _resources._json_response(self.update_response)
        )
        return _resources.ExtensionResult(response, route, status=200)

    async def _handle_token_login(self, reader, raw: bytes) -> _resources.ExtensionResult:
        header = _token_request_header(raw, "update")
        query_fields = []
        body_fields = []
        unknown_field_count = 0
        token_values: list[object] = []
        state = header.invalid_state or "invalid"
        matched = False

        if header.invalid_state is None:
            body = b""
            read_state = "read"
            if header.body_bytes:
                body, read_state = await _read_body(reader, header.body_bytes)
            if read_state != "read":
                state = read_state
            else:
                try:
                    query_fields, query_unknown, query_tokens = _parse_encoded_fields(
                        header.query
                    )
                    unknown_field_count += query_unknown
                    token_values.extend(query_tokens)
                    if len(header.query) > MAX_QUERY_BYTES:
                        state = "oversized"
                    elif header.body_format == "unsupported":
                        state = "unsupported"
                    elif header.body_format == "json":
                        body_fields, body_unknown, body_tokens = _parse_json_fields(body)
                        unknown_field_count += body_unknown
                        token_values.extend(body_tokens)
                        state = "parsed"
                    elif header.body_format == "form":
                        body_fields, body_unknown, body_tokens = _parse_encoded_fields(body)
                        unknown_field_count += body_unknown
                        token_values.extend(body_tokens)
                        state = "parsed"
                    else:
                        state = "parsed"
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
                    token_values = []

        if state == "parsed":
            if token_values and any(
                type(value) is not str or value != token_values[0]
                for value in token_values[1:]
            ):
                state = "invalid"
            elif token_values and type(token_values[0]) is not str:
                state = "invalid"
            elif token_values:
                matched = token_values[0] == self.local_seed_token

        event = MappingProxyType(
            {
                "method": header.method,
                "body_format": header.body_format,
                "body_bytes": min(MAX_BODY_BYTES + 1, header.body_bytes),
                "query_fields": query_fields,
                "body_fields": body_fields,
                "unknown_field_count": unknown_field_count,
                "observation_state": state,
                "local_seed_token_matched": bool(matched and state == "parsed"),
            }
        )
        return _resources.ExtensionResult(
            _resources.REFUSAL_RESPONSE,
            "token-login",
            (("sdk_token_request_shape", event),),
            status=400,
        )


def prepare(context) -> _resources._Prepared:
    """Validate the exact token-probe artifacts before any listener starts."""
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

    prepared = _resources.prepare_resources(context, config)
    extension = _TokenProbeExtension(
        base_response=prepared.base_response,
        update_response=prepared.update_response,
        local_seed_id=seed.seed_id,
        local_sdk_cache_seed_sha256=seed_hash,
        local_seed_token=seed.sdk_token,
    )
    return replace(prepared, extension=extension)


def run(context) -> int:
    """Validate bound inputs and runtime before entering the owned listener."""
    try:
        prepared = prepare(context)
        _resources._runtime_identity(context)
    except ProbeError as error:
        code = error.code
    except (KeyError, TypeError, ValueError, OSError):
        code = "h05-context-invalid"
    else:
        return asyncio.run(_resources.serve(context, prepared))
    instance = context.get("instance_id") if type(context) is dict else None
    if not _resources._base._valid_instance(instance):
        instance = "unavailable"
    print(json.dumps({"event": "phase_rejected", "instance": instance,
                      "phase": "sdk", "code": code}, separators=(",", ":")),
          file=sys.stderr, flush=True)
    return 1


def _request_target(raw: bytes) -> bytes | None:
    if type(raw) is not bytes:
        return None
    request_line = raw.split(b"\r\n", 1)[0]
    parts = request_line.split(b" ")
    if len(parts) != 3:
        return None
    return parts[1]


def _token_request_header(raw: bytes, role: str) -> _TokenHeader:
    method = "other"
    if type(raw) is bytes:
        first_line = raw.split(b"\r\n", 1)[0]
        first_parts = first_line.split(b" ")
        if first_parts and first_parts[0] in (b"GET", b"POST"):
            method = first_parts[0].decode("ascii")

    def invalid(state: str = "invalid", body_bytes: int = 0, body_format: str = "none", query: bytes = b""):
        return _TokenHeader(method, query, min(MAX_BODY_BYTES + 1, body_bytes), body_format, state)

    if role != "update" or type(raw) is not bytes or not raw.endswith(b"\r\n\r\n"):
        return invalid()

    lines = raw[:-4].split(b"\r\n")
    if not lines:
        return invalid()
    request_parts = lines[0].split(b" ")
    if len(request_parts) != 3 or request_parts[2] != b"HTTP/1.1":
        return invalid()
    method_bytes, target, _version = request_parts
    if method_bytes not in (b"GET", b"POST"):
        return invalid()
    if b"#" in target or b"://" in target:
        return invalid()
    try:
        _resources._validate_percent_escapes(target)
    except _RequestRejected:
        return invalid()
    path, separator, query = target.partition(b"?")
    if path != TOKEN_LOGIN_BYTES:
        return invalid()

    content_length_rows = []
    for index, line in enumerate(lines[1:], start=1):
        name, sep, value = line.partition(b":")
        if sep and name.lower() == b"content-length":
            content_length_rows.append((index, name, value))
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
        or headers.get(b"host") not in _OPEN_HOST_BYTES
    ):
        return invalid(body_bytes=body_bytes, query=query)
    if separator and len(query) > MAX_QUERY_BYTES:
        # The body is still read by the caller when the declared size is safe.
        state = "oversized"
    else:
        state = None

    media_type = _media_type(headers.get(b"content-type", b""))
    if method_bytes == b"GET" and body_bytes == 0 and b"content-type" not in headers:
        body_format = "none"
    else:
        body_format = media_type
    return _TokenHeader(
        method_bytes.decode("ascii"),
        query if separator else b"",
        body_bytes,
        body_format,
        state,
    )


def _media_type(raw: bytes) -> str:
    if type(raw) is not bytes:
        return "unsupported"
    pieces = [piece.strip(b" \t").lower() for piece in raw.split(b";")]
    if pieces and pieces[0] == b"application/json":
        if len(pieces) == 1 or pieces == [pieces[0], b"charset=utf-8"]:
            return "json"
    if pieces and pieces[0] == b"application/x-www-form-urlencoded":
        if len(pieces) == 1 or pieces == [pieces[0], b"charset=utf-8"]:
            return "form"
    return "unsupported"


async def _read_body(reader, body_bytes: int) -> tuple[bytes, str]:
    try:
        body = await asyncio.wait_for(
            reader.readexactly(body_bytes), timeout=_resources.REQUEST_TIMEOUT_SECONDS
        )
    except asyncio.TimeoutError:
        return b"", "timeout"
    except asyncio.IncompleteReadError:
        return b"", "eof"
    except (OSError, ConnectionError, RuntimeError):
        return b"", "eof"
    return body, "read"


def _canonical_name(name: str) -> str | None:
    if name.casefold() == "token":
        return "token"
    return name if name in _KNOWN_FIELD_SET else None


def _field_metadata(name: str, value: object) -> dict[str, object]:
    value_type = _json_type(value)
    metadata: dict[str, object] = {"name": name, "value_type": value_type}
    if type(value) is str:
        metadata["length"] = min(MAX_STRING_LENGTH_METADATA, len(value))
    return metadata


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


def _validate_json_complexity(value: object) -> None:
    stack = [(value, 1)]
    node_count = 0
    while stack:
        node, depth = stack.pop()
        node_count += 1
        if node_count > MAX_JSON_NODES or depth > MAX_JSON_DEPTH:
            raise ValueError
        if type(node) is dict:
            for key, child in node.items():
                if type(key) is not str:
                    raise ValueError
                stack.append((child, depth + 1))
        elif type(node) is list:
            stack.extend((child, depth + 1) for child in node)
        else:
            _json_type(node)


def _parse_json_fields(body: bytes) -> tuple[list[dict[str, object]], int, list[object]]:
    value = _resources._base._decode_json(body)
    if type(value) is not dict or len(value) > MAX_FORM_PAIRS:
        raise ValueError
    _validate_json_complexity(value)
    found: dict[str, object] = {}
    unknown = 0
    token_values: list[object] = []
    for raw_name, field_value in value.items():
        canonical = _canonical_name(raw_name)
        if canonical is None:
            unknown += 1
            continue
        # JSON duplicate keys are rejected by _decode_json. Also reject case
        # variants that canonicalize to the same token name.
        if canonical in found:
            raise ValueError
        found[canonical] = field_value
        if canonical == "token":
            token_values.append(field_value)
    fields = [_field_metadata(name, found[name]) for name in _KNOWN_FIELDS if name in found]
    return fields, unknown, token_values


def _decode_component(raw: bytes) -> str:
    return _resources._percent_decode(raw.replace(b"+", b" ")).decode("utf-8", errors="strict")


def _parse_encoded_fields(raw: bytes) -> tuple[list[dict[str, object]], int, list[object]]:
    if type(raw) is not bytes:
        raise ValueError
    raw.decode("utf-8", errors="strict")
    if not raw:
        return [], 0, []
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
        name = _decode_component(raw_name)
        value = _decode_component(raw_value)
        canonical = _canonical_name(name)
        seen_name = canonical if canonical is not None else name
        if seen_name in seen:
            raise ValueError
        seen.add(seen_name)
        if canonical is None:
            unknown += 1
            continue
        found[canonical] = value

    fields = [
        {"name": name, "value_type": "string", "length": min(MAX_STRING_LENGTH_METADATA, len(found[name]))}
        for name in _KNOWN_FIELDS
        if name in found
    ]
    token_values = [found["token"]] if "token" in found else []
    return fields, unknown, token_values

