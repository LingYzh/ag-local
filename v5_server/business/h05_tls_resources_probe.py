"""Serve the pinned SDK responses and fixed resource index over a fixed loopback TLS probe."""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import ssl
import sys
from types import MappingProxyType

from v5_server.business import h05_tls_base_probe as _base


BASE_HOST = "prod-api-activity.ys4fun.com"
BASE_AUTHORITY = f"{BASE_HOST}:443"
OPEN_HOST = "open.ys4fun.com"
OPEN_AUTHORITY = f"{OPEN_HOST}:443"
HEALTH_PATH = "/__ag_local_probe/status"
BASE_PATH_QUERY = "/skzy-activity/gateway/get?action=base&version=307"
UPDATE_PATH = "/mix-sdk-api/pass/game/updateversion/getLatest"

CONNECT_BASE_HANDLER = f"CONNECT {BASE_AUTHORITY}"
CONNECT_UPDATE_HANDLER = f"CONNECT {OPEN_AUTHORITY}"
HEALTH_HANDLER = f"GET {HEALTH_PATH}"
BASE_HANDLER = f"GET https://{BASE_HOST}{BASE_PATH_QUERY}"
UPDATE_HANDLER = f"GET https://{OPEN_HOST}{UPDATE_PATH}"

ARTIFACT_ROLES = (
    "sdk_probe_config",
    "base_tls_certificate_pem",
    "base_tls_private_key_pem",
    "open_tls_certificate_pem",
    "open_tls_private_key_pem",
    "sdk_base_response",
    "sdk_update_response",
    "sdk_resource_index",
)
DISABLED_PHASES = ["gateway", "authentication", "initialization", "hall"]
MODE = "tls-resources"
ENTRY = "v5_server.business.h05_tls_resources_probe"

MAX_CONFIG_BYTES = 4096
MAX_CERTIFICATE_BYTES = 128 * 1024
MAX_PRIVATE_KEY_BYTES = 64 * 1024
MAX_BASE_RESPONSE_BYTES = 16 * 1024
MAX_UPDATE_RESPONSE_BYTES = 16 * 1024
MAX_RESOURCE_INDEX_BYTES = 16 * 1024 * 1024
MAX_HEADER_BYTES = _base.MAX_HEADER_BYTES
MAX_HEADER_COUNT = _base.MAX_HEADER_COUNT
# The current SDK starts five independent requests in a burst. Keep bounded
# headroom for the base connection and its TLS shutdown, without changing
# the earlier diagnostic stages or admitting unknown SDK operations.
MAX_CONCURRENT_CONNECTIONS = 8
REQUEST_TIMEOUT_SECONDS = _base.REQUEST_TIMEOUT_SECONDS
TLS_HANDSHAKE_TIMEOUT_SECONDS = _base.TLS_HANDSHAKE_TIMEOUT_SECONDS
WRITE_TIMEOUT_SECONDS = _base.WRITE_TIMEOUT_SECONDS
CLOSE_TIMEOUT_SECONDS = _base.CLOSE_TIMEOUT_SECONDS
MAX_CONTROL_LINE_BYTES = _base.MAX_CONTROL_LINE_BYTES

CONNECT_RESPONSE = _base.CONNECT_RESPONSE
REFUSAL_RESPONSE = _base.REFUSAL_RESPONSE
NOT_FOUND_RESPONSE = _base.NOT_FOUND_RESPONSE
_HEALTH_LINE = f"{HEALTH_HANDLER} HTTP/1.1".encode("ascii")
_CONNECT_TARGETS = {
    f"CONNECT {BASE_AUTHORITY} HTTP/1.1".encode("ascii"): ("base", BASE_AUTHORITY.encode("ascii")),
    f"CONNECT {OPEN_AUTHORITY} HTTP/1.1".encode("ascii"): ("update", OPEN_AUTHORITY.encode("ascii")),
}
_TLS_HOST_ROLES = {
    BASE_HOST.encode("ascii"): "base",
    BASE_AUTHORITY.encode("ascii"): "base",
    OPEN_HOST.encode("ascii"): "update",
    OPEN_AUTHORITY.encode("ascii"): "update",
}
_BASE_TARGET = BASE_PATH_QUERY.encode("ascii")
_UPDATE_PATH = UPDATE_PATH.encode("ascii")
_LOGIN_REQUEST_KINDS = {
    b"/sdk-api/pass/user/login": "account-login",
    b"/sdk-api/pass/user/loginByToken": "token-login",
    b"/mix-sdk-api/pass/user/login": "mix-login",
}
_OBSERVED_SDK_REQUEST_KINDS = {
    b"/sdk-api/pass/game/notice/getCurrent": "sdk-notice",
    b"/mix-sdk-api/pass/game/notice/getCurrent": "mix-notice",
    b"/mix-sdk-api/pass/game/channelext/getAgeTip": "age-tip",
    b"/sdk-api/pass/gamecfg/getInfo": "game-config",
    b"/mix-sdk-api/pass/game/activate/log/add": "activation-log",
    b"/mix-sdk-api/pass/game/client/log/add": "client-log",
    b"/mix-sdk-api/auth/game/data/upload": "game-data-upload",
}
_CAPTCHA_INIT_PATH = b"/sdk-api/pass/captcha/init"
MAX_CAPTCHA_BODY_BYTES = 8192
MAX_CAPTCHA_FORM_PAIRS = 64
_CAPTCHA_FIELD_NAMES = (
    "appId",
    "channelId",
    "timestamp",
    "nonce",
    "signature",
    "platformType",
    "providerType",
    "businessType",
    "type",
    "gameId",
    "version",
    "sdkVersion",
    "regionNo",
    "data",
    "params",
)
_CAPTCHA_FIELD_BYTES = frozenset(name.encode("ascii") for name in _CAPTCHA_FIELD_NAMES)
_QUERY_KEYS = frozenset(
    {"platformType", "appId", "channelId", "timestamp", "nonce", "signature"}
)
_DECIMAL_13 = re.compile(r"[0-9]{13}\Z")
_NONCE = re.compile(r"[A-Za-z0-9]{1,64}\Z")
_SIGNATURE = re.compile(r"[0-9A-Fa-f]{32}\Z")
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")
_HEX = frozenset(b"0123456789abcdefABCDEF")

ASSET_HASH = "assethash_307_321_a66c600ea8c72f003e03969fdd352250.bytes"
_ITEM0_FIELDS = frozenset(
    {
        "createDate",
        "modifyDate",
        "sortWeight",
        "type",
        "version",
        "versionName",
        "matchedAppVersion",
        "forceUpdate",
        "fileSize",
        "disDate",
        "downloadUrl",
        "extraData",
        "platformType",
        "enableWhiteList",
        "enableFullPub",
        "enableGrayPub",
        "assethash",
        "batchId",
    }
)
_ITEM1_FIELDS = _ITEM0_FIELDS - {"matchedAppVersion", "extraData", "assethash"}
_INTEGER_FIELDS = frozenset(
    {"createDate", "modifyDate", "sortWeight", "fileSize", "disDate", "batchId"}
)
_BOOLEAN_FIELDS = frozenset(
    {"forceUpdate", "enableWhiteList", "enableFullPub", "enableGrayPub"}
)

ProbeError = _base.ProbeError
_DuplicateJsonKey = _base._DuplicateJsonKey
_RequestRejected = _base._RequestRejected


@dataclass(frozen=True)
class _Prepared:
    row: Mapping[str, object]
    tls_contexts: Mapping[str, ssl.SSLContext]
    base_response: bytes
    update_response: bytes
    resource_index: bytes
    extension: object | None = None
    fixed_resources: Mapping[str, bytes] | None = None


@dataclass(frozen=True)
class _ContextBinding:
    row: Mapping[str, object]
    artifacts: Mapping[str, bytes]
    cwd: str


@dataclass(frozen=True)
class ExtensionResult:
    """A fixed HTTP reply and already-sanitized events from a prepared extension."""

    response: bytes
    request_kind: str
    events: tuple[tuple[str, Mapping[str, object]], ...] = ()
    status: int = 200


@dataclass(frozen=True, slots=True)
class AdditionalListener:
    """One bounded non-SDK protocol listener sharing the SDK control loop."""

    capability: str
    row: Mapping[str, object]
    handler: Callable[[asyncio.StreamReader, asyncio.StreamWriter], Awaitable[None]]
    max_connections: int = 4


def _extension_response_status_valid(response: bytes, status: int) -> bool:
    if (
        type(response) is not bytes
        or type(status) is not int
        or status not in (200, 400, 404)
    ):
        return False
    status_line, separator, _remainder = response.partition(b"\r\n")
    parts = status_line.split(b" ", 2)
    return (
        bool(separator)
        and len(parts) == 3
        and parts[0] == b"HTTP/1.1"
        and parts[1] == str(status).encode("ascii")
    )


def _startup_config(raw: bytes) -> dict:
    if type(raw) is not bytes or len(raw) > MAX_CONFIG_BYTES:
        raise ProbeError("h05-config-size")
    try:
        config = _base._decode_json(raw)
    except _DuplicateJsonKey:
        raise ProbeError("h05-config-duplicate-key") from None
    except (ValueError, UnicodeError, RecursionError):
        raise ProbeError("h05-config-invalid") from None
    if type(config) is not dict or set(config) != {
        "format_version",
        "tuple",
        "mode",
        "base_certificate_der_sha256",
        "open_certificate_der_sha256",
        "base_response_sha256",
        "update_response_sha256",
        "resource_index_sha256",
    }:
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
    for name in (
        "base_certificate_der_sha256",
        "open_certificate_der_sha256",
        "base_response_sha256",
        "update_response_sha256",
        "resource_index_sha256",
    ):
        if type(config[name]) is not str or _SHA256.fullmatch(config[name]) is None:
            raise ProbeError("h05-config-digest")
    return config


def _validate_update_item(item, *, install_item: bool) -> None:
    expected_fields = _ITEM1_FIELDS if install_item else _ITEM0_FIELDS
    if type(item) is not dict or set(item) != expected_fields:
        raise ProbeError("h05-update-response-item-fields")
    for name in _INTEGER_FIELDS:
        if type(item[name]) is not int:
            raise ProbeError("h05-update-response-item-types")
    for name in _BOOLEAN_FIELDS:
        if type(item[name]) is not bool:
            raise ProbeError("h05-update-response-item-types")
    for name in expected_fields - _INTEGER_FIELDS - _BOOLEAN_FIELDS:
        if type(item[name]) is not str or not item[name]:
            raise ProbeError("h05-update-response-item-types")

    if type(item["downloadUrl"]) is not str or not item["downloadUrl"]:
        raise ProbeError("h05-update-response-item-types")
    if item["platformType"] != "pc":
        raise ProbeError("h05-update-response-item-values")
    if install_item:
        if (
            item["type"] != "install"
            or item["version"] != "307"
            or item["versionName"] != "307"
            or item["forceUpdate"] is not True
        ):
            raise ProbeError("h05-update-response-item-values")
    else:
        if (
            item["type"] != "noInstall"
            or item["version"] != "321"
            or item["versionName"] != "v5.3.1"
            or item["matchedAppVersion"] != "307"
            or item["forceUpdate"] is not False
            or item["assethash"] != ASSET_HASH
        ):
            raise ProbeError("h05-update-response-item-values")
        try:
            extra_data = _base._decode_json(item["extraData"].encode("utf-8", errors="strict"))
        except _DuplicateJsonKey:
            raise ProbeError("h05-update-response-extra-data") from None
        except (ValueError, UnicodeError, RecursionError):
            raise ProbeError("h05-update-response-extra-data") from None
        if type(extra_data) is not dict or extra_data != {"assethash": ASSET_HASH}:
            raise ProbeError("h05-update-response-extra-data")


def _validate_update_response(raw: bytes, expected_sha256: str) -> bytes:
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_UPDATE_RESPONSE_BYTES:
        raise ProbeError("h05-update-response-size")
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ProbeError("h05-update-response-hash")
    try:
        value = _base._decode_json(raw)
    except _DuplicateJsonKey:
        raise ProbeError("h05-update-response-duplicate-key") from None
    except (ValueError, UnicodeError, RecursionError):
        raise ProbeError("h05-update-response-invalid") from None
    if type(value) is not dict or set(value) != {"errorCode", "data"}:
        raise ProbeError("h05-update-response-shape")
    if type(value["errorCode"]) is not str or value["errorCode"] != "0":
        raise ProbeError("h05-update-response-code")
    data = value["data"]
    if type(data) is not list or len(data) != 2:
        raise ProbeError("h05-update-response-data")
    _validate_update_item(data[0], install_item=False)
    _validate_update_item(data[1], install_item=True)
    return raw


def _expected_sni_callback(host: str):
    def callback(_tls_socket, server_name, _initial_context):
        if server_name != host:
            return ssl.ALERT_DESCRIPTION_UNRECOGNIZED_NAME
        return None

    return callback


def _load_host_tls_context(
    certificate_pem: bytes,
    private_key_pem: bytes,
    cwd: str,
    host: str,
) -> ssl.SSLContext:
    # The base helper writes only into cwd, loads the chain, and removes the
    # temporary PEM files. Replace its local callback on this new context so
    # each startup hostname has its own exact SNI pin without changing globals.
    context = _base._load_tls_context(certificate_pem, private_key_pem, cwd)
    context.sni_callback = _expected_sni_callback(host)
    return context


def prepare_context_binding(
    context,
    *,
    entry: str,
    artifact_roles: tuple[str, ...],
    handlers: tuple[str, ...] | list[str],
) -> _ContextBinding:
    """Validate an actual SDK context against one exact entry and contract."""
    if type(context) is not dict:
        raise ProbeError("h05-context-invalid")
    manifest = context.get("manifest")
    artifacts = context.get("artifacts")
    if type(manifest) is not dict or not isinstance(artifacts, Mapping):
        raise ProbeError("h05-context-invalid")
    if manifest.get("phase") != "sdk":
        raise ProbeError("h05-phase-binding")
    if type(entry) is not str or manifest.get("entry") != entry:
        raise ProbeError("h05-entry-binding")
    disabled = manifest.get("disabled_phases")
    if type(disabled) is not list or disabled != DISABLED_PHASES:
        raise ProbeError("h05-disabled-phase-binding")
    required_roles = manifest.get("required_roles")
    if (
        type(required_roles) is not list
        or len(required_roles) != len(artifact_roles)
        or any(type(role) is not str for role in required_roles)
        or set(required_roles) != set(artifact_roles)
    ):
        raise ProbeError("h05-artifact-role-set")
    declared_artifacts = manifest.get("artifacts")
    if (
        type(declared_artifacts) is not dict
        or set(declared_artifacts) != set(artifact_roles)
        or set(artifacts) != set(artifact_roles)
    ):
        raise ProbeError("h05-artifact-role-set")

    listeners = manifest.get("listeners")
    if type(listeners) is not list or len(listeners) != 1:
        raise ProbeError("h05-listener-binding")
    row = listeners[0]
    if (
        type(row) is not dict
        or set(row) != {"capability", "address", "port"}
        or row["capability"] != "sdk"
        or row["address"] != "127.0.0.1"
        or type(row["port"]) is not int
        or not 1 <= row["port"] <= 65535
    ):
        raise ProbeError("h05-listener-binding")
    if type(handlers) not in (tuple, list) or manifest.get("handlers") != {"sdk": list(handlers)}:
        raise ProbeError("h05-handler-binding")
    cwd = manifest.get("cwd")
    if type(cwd) is not str or not Path(cwd).is_absolute():
        raise ProbeError("h05-cwd-binding")
    if context.get("hall_passed", False) is not False:
        raise ProbeError("h05-context-invalid")

    return _ContextBinding(MappingProxyType(dict(row)), artifacts, cwd)


def _sdk_listener_row(listeners, sdk_listener=None) -> Mapping[str, object]:
    if type(listeners) is not list:
        raise ProbeError("h05-listener-binding")
    if sdk_listener is None:
        if len(listeners) != 1:
            raise ProbeError("h05-listener-binding")
        row = listeners[0]
    else:
        if not isinstance(sdk_listener, Mapping):
            raise ProbeError("h05-listener-binding")
        sdk_rows = [
            item for item in listeners
            if type(item) is dict and item.get("capability") == "sdk"
        ]
        if len(sdk_rows) != 1 or dict(sdk_listener) != sdk_rows[0]:
            raise ProbeError("h05-listener-binding")
        row = sdk_rows[0]
    if (
        type(row) is not dict
        or set(row) != {"capability", "address", "port"}
        or row["capability"] != "sdk"
        or row["address"] != "127.0.0.1"
        or type(row["port"]) is not int
        or not 1 <= row["port"] <= 65535
    ):
        raise ProbeError("h05-listener-binding")
    return MappingProxyType(dict(row))


def prepare_resources(context, config, *, sdk_listener=None) -> _Prepared:
    """Validate and load the eight shared resources artifacts for an SDK stage."""
    if type(context) is not dict or type(config) is not dict:
        raise ProbeError("h05-context-invalid")
    manifest = context.get("manifest")
    artifacts = context.get("artifacts")
    if type(manifest) is not dict or not isinstance(artifacts, Mapping):
        raise ProbeError("h05-context-invalid")
    if not set(ARTIFACT_ROLES).issubset(artifacts):
        raise ProbeError("h05-artifact-role-set")
    row = _sdk_listener_row(manifest.get("listeners"), sdk_listener)
    cwd = manifest.get("cwd")
    if type(cwd) is not str or not Path(cwd).is_absolute():
        raise ProbeError("h05-cwd-binding")
    for name in (
        "base_certificate_der_sha256",
        "open_certificate_der_sha256",
        "base_response_sha256",
        "update_response_sha256",
        "resource_index_sha256",
    ):
        if type(config.get(name)) is not str or _SHA256.fullmatch(config[name]) is None:
            raise ProbeError("h05-config-digest")

    base_certificate_pem = artifacts["base_tls_certificate_pem"]
    base_private_key_pem = artifacts["base_tls_private_key_pem"]
    open_certificate_pem = artifacts["open_tls_certificate_pem"]
    open_private_key_pem = artifacts["open_tls_private_key_pem"]
    base_der = _base._certificate_der(base_certificate_pem)
    open_der = _base._certificate_der(open_certificate_pem)
    if hashlib.sha256(base_der).hexdigest() != config["base_certificate_der_sha256"]:
        raise ProbeError("h05-base-certificate-hash")
    if hashlib.sha256(open_der).hexdigest() != config["open_certificate_der_sha256"]:
        raise ProbeError("h05-open-certificate-hash")
    base_response = _base._validate_base_response(
        artifacts["sdk_base_response"], config["base_response_sha256"]
    )
    update_response = _validate_update_response(
        artifacts["sdk_update_response"], config["update_response_sha256"]
    )
    local_origin = f"http://127.0.0.1:{row['port']}/pc/resources/"
    if json.loads(update_response)['data'][0]['downloadUrl'] != local_origin:
        raise ProbeError("h05-resource-origin-binding")
    resource_index = artifacts["sdk_resource_index"]
    if (
        type(resource_index) is not bytes
        or not 1 <= len(resource_index) <= MAX_RESOURCE_INDEX_BYTES
    ):
        raise ProbeError("h05-resource-index-size")
    if hashlib.sha256(resource_index).hexdigest() != config["resource_index_sha256"]:
        raise ProbeError("h05-resource-index-hash")

    tls_contexts = {
        "base": _load_host_tls_context(
            base_certificate_pem, base_private_key_pem, cwd, BASE_HOST
        ),
        "update": _load_host_tls_context(
            open_certificate_pem, open_private_key_pem, cwd, OPEN_HOST
        ),
    }
    return _Prepared(
        row,
        MappingProxyType(tls_contexts),
        base_response,
        update_response,
        resource_index,
    )


def prepare(context) -> _Prepared:
    """Validate the exact SDK startup stage and load its pinned TLS identities."""
    prepare_context_binding(
        context,
        entry=ENTRY,
        artifact_roles=ARTIFACT_ROLES,
        handlers=(
            CONNECT_BASE_HANDLER,
            CONNECT_UPDATE_HANDLER,
            HEALTH_HANDLER,
            BASE_HANDLER,
            UPDATE_HANDLER,
            RESOURCE_HANDLER,
        ),
    )
    if type(context) is not dict:
        raise ProbeError("h05-context-invalid")
    artifacts = context.get("artifacts")
    if not isinstance(artifacts, Mapping):
        raise ProbeError("h05-context-invalid")
    config = _startup_config(artifacts["sdk_probe_config"])
    return prepare_resources(context, config)


def _runtime_identity(context):
    return _base._runtime_identity(context)


def _validate_percent_escapes(raw: bytes) -> None:
    cursor = 0
    while cursor < len(raw):
        if raw[cursor] == 0x25:
            if (
                cursor + 2 >= len(raw)
                or raw[cursor + 1] not in _HEX
                or raw[cursor + 2] not in _HEX
            ):
                raise _RequestRejected()
            cursor += 3
        else:
            cursor += 1


def _percent_decode(raw: bytes) -> bytes:
    decoded = bytearray()
    cursor = 0
    while cursor < len(raw):
        byte = raw[cursor]
        if byte == 0x25:
            if (
                cursor + 2 >= len(raw)
                or raw[cursor + 1] not in _HEX
                or raw[cursor + 2] not in _HEX
            ):
                raise _RequestRejected()
            decoded.append(int(raw[cursor + 1 : cursor + 3], 16))
            cursor += 3
        else:
            decoded.append(byte)
            cursor += 1
    return bytes(decoded)


def _parse_update_query(raw_query: bytes) -> None:
    values = {}
    for pair in raw_query.split(b"&"):
        if pair.count(b"=") != 1:
            raise _RequestRejected()
        raw_key, raw_value = pair.split(b"=", 1)
        if not raw_key or not raw_value:
            raise _RequestRejected()
        try:
            key = _percent_decode(raw_key).decode("ascii", errors="strict")
            value = _percent_decode(raw_value).decode("ascii", errors="strict")
        except UnicodeError:
            raise _RequestRejected() from None
        if key not in _QUERY_KEYS or key in values:
            raise _RequestRejected()
        values[key] = value
    if set(values) != _QUERY_KEYS:
        raise _RequestRejected()
    if (
        values["platformType"] != "pc"
        or values["appId"] != "bd2fc85f8ecd35fd13deec46560bb36a"
        or values["channelId"] != "9"
        or _DECIMAL_13.fullmatch(values["timestamp"]) is None
        or _NONCE.fullmatch(values["nonce"]) is None
        or _SIGNATURE.fullmatch(values["signature"]) is None
    ):
        raise _RequestRejected()


def _parse_plain_header(raw: bytes, instance: str):
    request_line, headers = _base._header_parts(raw)
    if request_line == _HEALTH_LINE:
        if not headers.get(b"host"):
            raise _RequestRejected()
        if headers.get(b"x-aglocal-instance") != instance.encode("ascii"):
            raise _RequestRejected()
        return None
    target = _CONNECT_TARGETS.get(request_line)
    if target is None:
        raise _RequestRejected()
    role, expected_host = target
    if headers.get(b"host") != expected_host:
        raise _RequestRejected()
    return role


def _parse_tls_header(raw: bytes, connect_role: str) -> str:
    request_line, headers = _base._header_parts(raw)
    host = headers.get(b"host")
    host_role = _TLS_HOST_ROLES.get(host)
    if host_role is None:
        raise _RequestRejected(reason="tls-host")
    if host_role != connect_role:
        raise _RequestRejected(reason="tls-host")
    parts = request_line.split(b" ")
    if len(parts) != 3 or parts[2] != b"HTTP/1.1":
        raise _RequestRejected(reason="tls-request-line")
    method, target, _version = parts
    if b"#" in target:
        raise _RequestRejected(reason="tls-fragment")
    try:
        _validate_percent_escapes(target)
    except _RequestRejected:
        raise _RequestRejected(reason="tls-target-encoding") from None
    if b"://" in target:
        raise _RequestRejected(reason="tls-absolute-target")
    if method != b"GET":
        raise _RequestRejected(404, reason="tls-method")
    if connect_role == "base":
        if target != _BASE_TARGET:
            raise _RequestRejected(404, reason="tls-route")
        return "base"

    path, separator, query = target.partition(b"?")
    if path != _UPDATE_PATH:
        raise _RequestRejected(404, reason="tls-route")
    if not separator:
        raise _RequestRejected(reason="tls-query")
    try:
        _parse_update_query(query)
    except _RequestRejected:
        raise _RequestRejected(reason="tls-query") from None
    return "update"


def _sdk_request_kind(raw: bytes | None) -> str:
    """Classify only known paths; no header, query or unknown path is exported."""
    if raw is None:
        return "unavailable"
    parts = raw.split(b"\r\n", 1)[0].split(b" ")
    if len(parts) != 3:
        return "other"
    path = parts[1].partition(b"?")[0]
    login_kind = _LOGIN_REQUEST_KINDS.get(path)
    if login_kind is not None:
        return login_kind
    observed_kind = _OBSERVED_SDK_REQUEST_KINDS.get(path)
    if observed_kind is not None:
        return observed_kind
    if path == _CAPTCHA_INIT_PATH:
        return "captcha-init"
    if path == _UPDATE_PATH:
        return "version"
    if path == _BASE_TARGET.partition(b"?")[0]:
        return "base"
    return "other"


def _body_request_header(
    raw: bytes,
    connect_role: str,
    *,
    expected_path: bytes,
    allowed_methods: tuple[bytes, ...],
    allow_query: bool,
    minimum_body_bytes: int = 0,
):
    """Parse one fixed SDK body target while reusing the base header checks."""
    if connect_role != "update" or type(raw) is not bytes or not raw.endswith(b"\r\n\r\n"):
        return None

    lines = raw[:-4].split(b"\r\n")
    content_length_lines = []
    for index, line in enumerate(lines[1:], start=1):
        name, separator, value = line.partition(b":")
        if separator and name.lower() == b"content-length":
            content_length_lines.append((index, name, value))
    if len(content_length_lines) != 1:
        return None

    line_index, header_name, raw_length = content_length_lines[0]
    raw_length = raw_length.strip(b" \t")
    if not raw_length or any(byte < 48 or byte > 57 for byte in raw_length):
        return None

    # Saturate at the first oversized value so no unbounded integer is created.
    body_bytes = 0
    for byte in raw_length:
        body_bytes = min(MAX_CAPTCHA_BODY_BYTES + 1, body_bytes * 10 + byte - 48)

    lines[line_index] = header_name + b": 0"
    sanitized = b"\r\n".join(lines) + b"\r\n\r\n"
    try:
        request_line, headers = _base._header_parts(sanitized)
    except _RequestRejected:
        return None

    parts = request_line.split(b" ")
    if len(parts) != 3 or parts[2] != b"HTTP/1.1":
        return None
    method, target, _version = parts
    if method not in allowed_methods:
        return None
    if headers.get(b"host") not in {
        OPEN_HOST.encode("ascii"),
        OPEN_AUTHORITY.encode("ascii"),
    }:
        return None
    if b"#" in target:
        return None
    try:
        _validate_percent_escapes(target)
    except _RequestRejected:
        return None
    path, separator, _query = target.partition(b"?")
    if path != expected_path or (separator and not allow_query):
        return None

    content_type = headers.get(b"content-type", b"")
    media_type = content_type.partition(b";")[0].strip(b" \t").lower()
    if media_type == b"application/json":
        body_format = "json"
    elif media_type == b"application/x-www-form-urlencoded":
        body_format = "form"
    else:
        body_format = "unsupported"
    if body_bytes < minimum_body_bytes:
        return None
    return method.decode("ascii"), body_bytes, body_format, headers


def _captcha_observation_header(raw: bytes, connect_role: str):
    """Validate the fixed captcha target after replacing its rejected length."""
    candidate = _body_request_header(
        raw,
        connect_role,
        expected_path=_CAPTCHA_INIT_PATH,
        allowed_methods=(b"GET", b"POST"),
        allow_query=True,
    )
    if candidate is None:
        return None
    method, body_bytes, body_format, _headers = candidate
    return method, body_bytes, body_format


def _captcha_json_type(value) -> str:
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


def _captcha_json_shape_values(body: bytes, allowed_names=_CAPTCHA_FIELD_NAMES):
    value = _base._decode_json(body)
    if type(value) is not dict:
        raise ValueError
    allowed = frozenset(allowed_names)
    fields_by_name = {}
    values = {}
    unknown_field_count = 0
    for name, field_value in value.items():
        if name not in allowed:
            unknown_field_count += 1
            continue
        fields_by_name[name] = _captcha_json_type(field_value)
        values[name] = field_value
    fields = [
        {"name": name, "value_type": fields_by_name[name]}
        for name in allowed_names
        if name in fields_by_name
    ]
    return fields, unknown_field_count, values


def _captcha_json_fields(body: bytes, allowed_names=_CAPTCHA_FIELD_NAMES):
    fields, unknown_field_count, _values = _captcha_json_shape_values(
        body, allowed_names
    )
    return fields, unknown_field_count


def _decode_form_component(raw: bytes) -> bytes:
    return _percent_decode(raw.replace(b"+", b" "))


def _captcha_form_shape_values(
    body: bytes,
    allowed_names=_CAPTCHA_FIELD_NAMES,
    *,
    require_equals: bool = False,
):
    if type(body) is not bytes:
        raise ValueError
    body.decode("utf-8", errors="strict")
    allowed_names = tuple(allowed_names)
    allowed = frozenset(name.encode("ascii") for name in allowed_names)
    if not body:
        return [], 0, {}
    pairs = body.split(b"&")
    if len(pairs) > MAX_CAPTCHA_FORM_PAIRS:
        raise ValueError

    seen = set()
    known_fields = set()
    values = {}
    unknown_field_count = 0
    for pair in pairs:
        if not pair:
            raise ValueError
        raw_name, separator, raw_value = pair.partition(b"=")
        if not raw_name or (require_equals and not separator):
            raise ValueError
        _validate_percent_escapes(raw_name)
        _validate_percent_escapes(raw_value)
        name = _decode_form_component(raw_name)
        decoded_value = _decode_form_component(raw_value)
        name.decode("utf-8", errors="strict")
        value = decoded_value.decode("utf-8", errors="strict")
        if name in seen:
            raise ValueError
        seen.add(name)
        if name in allowed:
            known_fields.add(name.decode("ascii"))
            values[name.decode("ascii")] = value
        else:
            unknown_field_count += 1

    fields = [
        {"name": name, "value_type": "string"}
        for name in allowed_names
        if name in known_fields
    ]
    return fields, unknown_field_count, values


def _captcha_form_fields(body: bytes, allowed_names=_CAPTCHA_FIELD_NAMES):
    fields, unknown_field_count, _values = _captcha_form_shape_values(
        body, allowed_names
    )
    return fields, unknown_field_count


async def _captcha_request_shape(reader, raw: bytes, connect_role: str):
    candidate = _captcha_observation_header(raw, connect_role)
    if candidate is None:
        return None
    method, body_bytes, body_format = candidate
    event_values = {
        "role": "update",
        "request_kind": "captcha-init",
        "method": method,
        "body_format": body_format,
        "observation_state": "invalid",
        "fields": [],
        "unknown_field_count": 0,
    }
    if body_bytes > MAX_CAPTCHA_BODY_BYTES:
        event_values["observation_state"] = "oversized"
        return event_values
    event_values["body_bytes"] = body_bytes
    if body_format == "unsupported":
        event_values["observation_state"] = "unsupported"
        return event_values

    body = b""
    if body_bytes:
        try:
            body = await asyncio.wait_for(
                reader.readexactly(body_bytes), timeout=REQUEST_TIMEOUT_SECONDS
            )
        except asyncio.TimeoutError:
            event_values["observation_state"] = "timeout"
            return event_values
        except asyncio.IncompleteReadError:
            event_values["observation_state"] = "eof"
            return event_values
        except (OSError, ConnectionError, ssl.SSLError, RuntimeError):
            event_values["observation_state"] = "eof"
            return event_values

    try:
        if body_format == "json":
            fields, unknown_field_count = _captcha_json_fields(body)
        else:
            fields, unknown_field_count = _captcha_form_fields(body)
    except (
        _RequestRejected,
        _DuplicateJsonKey,
        ValueError,
        UnicodeError,
        RecursionError,
        OverflowError,
    ):
        event_values["observation_state"] = "invalid"
        return event_values

    event_values["observation_state"] = "parsed"
    event_values["fields"] = fields
    event_values["unknown_field_count"] = unknown_field_count
    return event_values


def _health_response(instance: str, digest: str) -> bytes:
    body = json.dumps(
        {
            "instance": instance,
            "manifest_sha256": digest,
            "mode": MODE,
            "sdk_passed": False,
            "business_passed": False,
            "business_acceptance": False,
            "hall_passed": False,
        },
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("ascii")
    head = (
        b"HTTP/1.1 200 OK\r\n"
        b"Content-Type: application/json\r\n"
        b"Cache-Control: no-store\r\n"
        b"Content-Length: "
        + str(len(body)).encode("ascii")
        + b"\r\nConnection: close\r\n\r\n"
    )
    return head + body


def _json_response(response: bytes) -> bytes:
    head = (
        b"HTTP/1.1 200 OK\r\n"
        b"Content-Type: application/json\r\n"
        b"Cache-Control: no-store\r\n"
        b"Content-Length: "
        + str(len(response)).encode("ascii")
        + b"\r\nConnection: close\r\n\r\n"
    )
    return head + response


RESOURCE_PATH = "/pc/resources/assethash_307_321_a66c600ea8c72f003e03969fdd352250.bytes"
RESOURCE_HANDLER = f"GET {RESOURCE_PATH}"
RESOURCE_CHUNK_BYTES = 64 * 1024
RESOURCE_WRITE_TIMEOUT_SECONDS = 15.0
_RANGE = re.compile(rb"bytes=([0-9]{1,10})?-([0-9]{1,10})?\Z")


def _resource_reply(
    raw: bytes,
    port: int,
    index: bytes,
    fixed_resources: Mapping[str, bytes] | None = None,
):
    request_line, headers = _base._header_parts(raw)
    parts = request_line.split(b" ")
    authority = f"127.0.0.1:{port}".encode("ascii")
    if len(parts) != 3 or parts[0] != b"GET" or parts[2] != b"HTTP/1.1" or headers.get(b"host") != authority:
        raise _RequestRejected()
    target = parts[1]
    origin = b"http://" + authority
    if target.startswith(origin + b"/"):
        target = target[len(origin):]
    elif not target.startswith(b"/"):
        raise _RequestRejected()
    if any(marker in target for marker in (b"?", b"#", b"%", b"..", b"\\")):
        raise _RequestRejected()
    try:
        target_path = target.decode("ascii", errors="strict")
    except UnicodeError:
        raise _RequestRejected() from None
    if fixed_resources is None:
        resource = index if target_path == RESOURCE_PATH else None
    elif isinstance(fixed_resources, Mapping):
        resource = fixed_resources.get(target_path)
    else:
        raise _RequestRejected()
    if type(resource) is not bytes:
        return NOT_FOUND_RESPONSE, memoryview(b""), 404, 0, -1
    size = len(resource)
    start, end, status = 0, size - 1, 200
    requested = headers.get(b"range")
    if requested is not None:
        match = _RANGE.fullmatch(requested)
        if match is None or not any(match.groups()):
            raise _RequestRejected()
        first, last = match.groups()
        if first is None:
            suffix = int(last)
            if suffix == 0:
                raise _RequestRejected()
            start = max(0, size - suffix)
        else:
            start = int(first)
            end = min(size - 1, int(last)) if last is not None else size - 1
        if start >= size or end < start:
            head = (b"HTTP/1.1 416 Range Not Satisfiable\r\nContent-Length: 0\r\nContent-Range: bytes */"
                    + str(size).encode() + b"\r\nConnection: close\r\n\r\n")
            return head, memoryview(b""), 416, start, end
        status = 206
    body = memoryview(resource)[start:end+1]
    head = (b"HTTP/1.1 " + (b"206 Partial Content" if status == 206 else b"200 OK")
            + b"\r\nContent-Type: application/octet-stream\r\nCache-Control: no-store\r\nAccept-Ranges: bytes\r\nContent-Length: "
            + str(len(body)).encode() + b"\r\n")
    if status == 206:
        head += b"Content-Range: bytes " + str(start).encode() + b"-" + str(end).encode() + b"/" + str(size).encode() + b"\r\n"
    return head + b"Connection: close\r\n\r\n", body, status, start, end


async def _write_resource(writer, head, body):
    try:
        async with asyncio.timeout(RESOURCE_WRITE_TIMEOUT_SECONDS):
            writer.write(head)
            await writer.drain()
            for offset in range(0, len(body), RESOURCE_CHUNK_BYTES):
                writer.write(body[offset:offset+RESOURCE_CHUNK_BYTES])
                await writer.drain()
        return True
    except (OSError, ConnectionError, asyncio.TimeoutError, RuntimeError):
        return False


def _fixed_status_response(status: int) -> bytes:
    if status == 404:
        return NOT_FOUND_RESPONSE
    return REFUSAL_RESPONSE


def _validate_additional_listeners(
    context, prepared: _Prepared, bindings
) -> tuple[AdditionalListener, ...]:
    if type(bindings) is not tuple:
        raise ProbeError("h05-additional-listener-binding")
    manifest = context.get("manifest") if type(context) is dict else None
    declared = manifest.get("listeners") if type(manifest) is dict else None
    if type(declared) is not list or not declared:
        raise ProbeError("h05-additional-listener-binding")
    declared_rows = {}
    declared_ports = set()
    for row in declared:
        if (
            type(row) is not dict
            or set(row) != {"capability", "address", "port"}
            or type(row.get("capability")) is not str
            or not row["capability"]
            or row["capability"] in declared_rows
            or row["address"] != "127.0.0.1"
            or type(row["port"]) is not int
            or not 1 <= row["port"] <= 65535
            or row["port"] in declared_ports
        ):
            raise ProbeError("h05-additional-listener-binding")
        declared_rows[row["capability"]] = row
        declared_ports.add(row["port"])
    sdk_row = declared_rows.get("sdk")
    if sdk_row is None or dict(prepared.row) != sdk_row:
        raise ProbeError("h05-additional-listener-binding")
    if not bindings:
        if set(declared_rows) != {"sdk"}:
            raise ProbeError("h05-additional-listener-binding")
        return ()
    names = {"sdk"}
    ports = {prepared.row.get("port")}
    result = []
    for binding in bindings:
        if type(binding) is not AdditionalListener:
            raise ProbeError("h05-additional-listener-binding")
        if (
            type(binding.capability) is not str
            or not binding.capability
            or binding.capability == "sdk"
            or binding.capability in names
            or not isinstance(binding.row, Mapping)
            or type(binding.max_connections) is not int
            or not 1 <= binding.max_connections <= MAX_CONCURRENT_CONNECTIONS
            or not callable(binding.handler)
        ):
            raise ProbeError("h05-additional-listener-binding")
        row = dict(binding.row)
        if (
            set(row) != {"capability", "address", "port"}
            or row["capability"] != binding.capability
            or row["address"] != "127.0.0.1"
            or type(row["port"]) is not int
            or not 1 <= row["port"] <= 65535
            or row["port"] in ports
            or not any(type(item) is dict and item == row for item in declared)
        ):
            raise ProbeError("h05-additional-listener-binding")
        names.add(binding.capability)
        ports.add(row["port"])
        result.append(
            AdditionalListener(
                capability=binding.capability,
                row=MappingProxyType(row),
                handler=binding.handler,
                max_connections=binding.max_connections,
            )
        )
    if names != set(declared_rows) or any(
        dict(binding.row) != declared_rows[binding.capability]
        for binding in result
    ):
        raise ProbeError("h05-additional-listener-binding")
    return tuple(result)


async def serve(
    context,
    prepared: _Prepared,
    *,
    additional_listeners: tuple[AdditionalListener, ...] = (),
) -> int:
    instance, digest = _runtime_identity(context)
    additional_listeners = _validate_additional_listeners(
        context, prepared, additional_listeners
    )
    extension = prepared.extension
    stage_mode = extension.MODE if extension is not None else MODE
    stop = asyncio.Event()
    request_tasks = set()
    connection_tasks = set()
    writers = {}
    servers = []
    additional_active = {item.capability: 0 for item in additional_listeners}
    next_connection = 0
    capabilities = sorted(
        ["sdk", *(item.capability for item in additional_listeners)]
    )

    def event(name, **values):
        print(
            json.dumps(
                {"event": name, "instance": instance, **values},
                separators=(",", ":"),
            ),
            flush=True,
        )

    async def handle_tls(reader, writer, connection_id: int, raw_transport, role: str) -> None:
        try:
            await writer.start_tls(
                prepared.tls_contexts[role],
                ssl_handshake_timeout=TLS_HANDSHAKE_TIMEOUT_SECONDS,
            )
        except AttributeError:
            if writer.transport is not None or raw_transport is None:
                raise
            event("tls_failed", connection=connection_id, role=role)
            return
        except (asyncio.TimeoutError, OSError, ConnectionError, RuntimeError, ValueError):
            event("tls_failed", connection=connection_id, role=role)
            return
        event("tls_established", connection=connection_id, role=role)
        raw = None
        try:
            raw = await _base._read_header(reader)
            if extension is not None:
                result = await extension.handle_request(reader, raw, role)
                if (
                    type(result) is not ExtensionResult
                    or type(result.response) is not bytes
                    or type(result.request_kind) is not str
                    or type(result.events) is not tuple
                ):
                    raise _RequestRejected(reason="extension-result")
                if not _extension_response_status_valid(result.response, result.status):
                    raise _RequestRejected(reason="extension-result")
                for name, values in result.events:
                    if (
                        type(name) is not str
                        or not isinstance(values, Mapping)
                        or {"connection", "role", "instance", "event"}.intersection(values)
                    ):
                        raise _RequestRejected(reason="extension-event")
                    event(name, connection=connection_id, role=role, **dict(values))
                if await _base._write_fixed(writer, result.response):
                    event(
                        "extension_response_sent",
                        connection=connection_id,
                        role=role,
                        request_kind=result.request_kind,
                        http_status=result.status,
                    )
                else:
                    event("tls_failed", connection=connection_id, role=role)
                return
            route = _parse_tls_header(raw, role)
        except _RequestRejected as error:
            if extension is None and error.reason == "header-content-length":
                shape = await _captcha_request_shape(reader, raw, role)
                if shape is not None:
                    event("sdk_captcha_request_shape", connection=connection_id, **shape)
            event(
                "request_rejected",
                connection=connection_id,
                role=role,
                status=error.status,
                reason=error.reason,
                request_kind=_sdk_request_kind(raw),
            )
            await _base._write_fixed(writer, _fixed_status_response(error.status))
            return
        response = prepared.base_response if route == "base" else prepared.update_response
        if await _base._write_fixed(writer, _json_response(response)):
            event(
                "base_response_sent" if route == "base" else "update_response_sent",
                connection=connection_id,
                role=role,
            )
        else:
            event("tls_failed", connection=connection_id, role=role)

    async def connection(reader, writer):
        nonlocal next_connection
        task = asyncio.current_task()
        raw_transport = writer.transport
        if task is not None:
            connection_tasks.add(task)
        writers[writer] = raw_transport
        admitted = not stop.is_set() and len(request_tasks) < MAX_CONCURRENT_CONNECTIONS
        if admitted and task is not None:
            request_tasks.add(task)
        next_connection += 1
        connection_id = next_connection
        role = None
        try:
            if not admitted:
                event(
                    "request_rejected",
                    connection=connection_id,
                    status=400,
                    reason="service-stopping" if stop.is_set() else "connection-limit",
                    active_connections=len(request_tasks),
                    limit=MAX_CONCURRENT_CONNECTIONS,
                    request_kind="unavailable",
                )
                await _base._write_fixed(writer, REFUSAL_RESPONSE)
                return
            try:
                header = await _base._read_header(reader)
                request_line = header.split(b"\r\n", 1)[0]
                if b" /pc/resources/" in request_line or b" http://" in request_line:
                    head, body, status, start, end = _resource_reply(
                        header,
                        prepared.row["port"],
                        prepared.resource_index,
                        prepared.fixed_resources,
                    )
                    sent = await _write_resource(writer, head, body)
                    event("resource_index_response_sent" if sent and status in (200, 206) else "resource_request_rejected",
                          connection=connection_id, status=status, start=start, end=end, bytes=len(body) if sent else 0)
                    return
                role = (
                    extension.parse_plain_header(header, instance)
                    if extension is not None
                    else _parse_plain_header(header, instance)
                )
            except _RequestRejected:
                event("request_rejected", connection=connection_id, status=400)
                await _base._write_fixed(writer, REFUSAL_RESPONSE)
            else:
                if role is None:
                    health = (
                        extension.health_response(instance, digest)
                        if extension is not None
                        else _health_response(instance, digest)
                    )
                    await _base._write_fixed(writer, health)
                else:
                    event("connect_received", connection=connection_id, role=role)
                    if await _base._write_fixed(writer, CONNECT_RESPONSE):
                        await handle_tls(reader, writer, connection_id, raw_transport, role)
                    else:
                        event("tls_failed", connection=connection_id, role=role)
        except (OSError, ConnectionError, ssl.SSLError):
            values = {"connection": connection_id, "status": 400}
            if role is not None:
                values["role"] = role
            event("request_rejected", **values)
        finally:
            defer_cleanup = stop.is_set() or (task is not None and task.cancelling())
            try:
                if not defer_cleanup:
                    await _base._close_writer(writer, raw_transport)
                    writers.pop(writer, None)
            finally:
                if task is not None:
                    request_tasks.discard(task)
                    connection_tasks.discard(task)

    async def additional_connection(reader, writer, binding: AdditionalListener):
        task = asyncio.current_task()
        raw_transport = writer.transport
        if task is not None:
            connection_tasks.add(task)
        writers[writer] = raw_transport
        admitted = (
            not stop.is_set()
            and additional_active[binding.capability] < binding.max_connections
        )
        if admitted:
            additional_active[binding.capability] += 1
        try:
            if admitted:
                await binding.handler(reader, writer)
            else:
                event(
                    "listener_connection_rejected",
                    capability=binding.capability,
                    reason="service-stopping" if stop.is_set() else "connection-limit",
                )
        except asyncio.CancelledError:
            raise
        except Exception:
            event(
                "listener_handler_failed",
                capability=binding.capability,
                code="handler-failed",
            )
        finally:
            if admitted:
                additional_active[binding.capability] -= 1
            defer_cleanup = stop.is_set() or (task is not None and task.cancelling())
            try:
                if not defer_cleanup:
                    await _base._close_writer(writer, raw_transport)
                    writers.pop(writer, None)
            finally:
                if task is not None:
                    connection_tasks.discard(task)

    async def control() -> bool:
        while not stop.is_set():
            try:
                line = await asyncio.to_thread(
                    sys.stdin.readline, MAX_CONTROL_LINE_BYTES + 1
                )
            except (OSError, UnicodeError):
                event("control_failed", code="control-input-unavailable")
                return False
            if not line:
                event("control_eof", code="control-input-closed")
                return False
            if len(line) > MAX_CONTROL_LINE_BYTES or not line.endswith("\n"):
                event("control_rejected", code="control-input-invalid")
                continue
            try:
                command = _base._control_command(line, instance)
            except ValueError:
                event("control_rejected", code="control-input-invalid")
                continue
            if command == "status":
                event(
                    "status",
                    capabilities=capabilities,
                    manifest_sha256=digest,
                    mode=stage_mode,
                    sdk_passed=False,
                    business_passed=False,
                    business_acceptance=False,
                    hall_passed=False,
                )
            elif command == "shutdown":
                stop.set()
                return True
        return False

    exit_code = 1
    try:
        failed_capability = "sdk"
        try:
            servers.append(
                await asyncio.start_server(
                    connection,
                    "127.0.0.1",
                    prepared.row["port"],
                    limit=MAX_HEADER_BYTES,
                    backlog=MAX_CONCURRENT_CONNECTIONS,
                )
            )
            for binding in additional_listeners:
                failed_capability = binding.capability

                async def accept_additional(
                    reader, writer, selected=binding
                ):
                    return await additional_connection(reader, writer, selected)

                servers.append(
                    await asyncio.start_server(
                        accept_additional,
                        binding.row["address"],
                        binding.row["port"],
                        limit=MAX_HEADER_BYTES,
                        backlog=binding.max_connections,
                    )
                )
        except OSError:
            event(
                "listener_failed",
                capability=failed_capability,
                code="listener-unavailable",
            )
        else:
            event(
                "ready",
                capabilities=capabilities,
                manifest_sha256=digest,
                mode=stage_mode,
                sdk_passed=False,
                business_passed=False,
                business_acceptance=False,
                hall_passed=False,
            )
            if await control():
                exit_code = 0
    finally:
        stop.set()
        for server in servers:
            server.close()
        await asyncio.sleep(0)
        while connection_tasks:
            pending = tuple(connection_tasks)
            for task in pending:
                task.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
        for writer, raw_transport in tuple(writers.items()):
            await _base._close_writer(writer, raw_transport, wait_for_closed=False)
            writers.pop(writer, None)
        for server in servers:
            try:
                await asyncio.wait_for(
                    server.wait_closed(), timeout=CLOSE_TIMEOUT_SECONDS
                )
            except asyncio.TimeoutError:
                exit_code = 1
    event(
        "stopped",
        mode=stage_mode,
        sdk_passed=False,
        business_passed=False,
        business_acceptance=False,
        hall_passed=False,
    )
    return exit_code


def run(context):
    try:
        prepared = prepare(context)
        _runtime_identity(context)
    except ProbeError as error:
        code = error.code
    except (KeyError, TypeError, ValueError, OSError):
        code = "h05-context-invalid"
    else:
        return asyncio.run(serve(context, prepared))
    instance = context.get("instance_id") if type(context) is dict else None
    if not _base._valid_instance(instance):
        instance = "unavailable"
    manifest = context.get("manifest") if type(context) is dict else None
    phase = manifest.get("phase") if type(manifest) is dict else None
    if type(phase) is not str or phase not in {"sdk", "gateway", "authentication"}:
        phase = "unknown"
    print(
        json.dumps(
            {"event": "phase_rejected", "instance": instance, "phase": phase, "code": code},
            separators=(",", ":"),
        ),
        file=sys.stderr,
        flush=True,
    )
    return 1
