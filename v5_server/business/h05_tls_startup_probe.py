"""Serve the pinned SDK startup responses over a fixed loopback TLS probe."""
from __future__ import annotations

import asyncio
from collections.abc import Mapping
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
MODE = "tls-startup"
ENTRY = "v5_server.business.h05_tls_startup_probe"

MAX_CONFIG_BYTES = 4096
MAX_CERTIFICATE_BYTES = 128 * 1024
MAX_PRIVATE_KEY_BYTES = 64 * 1024
MAX_BASE_RESPONSE_BYTES = 16 * 1024
MAX_UPDATE_RESPONSE_BYTES = 16 * 1024
MAX_RESOURCE_INDEX_BYTES = 16 * 1024 * 1024
MAX_HEADER_BYTES = _base.MAX_HEADER_BYTES
MAX_HEADER_COUNT = _base.MAX_HEADER_COUNT
MAX_CONCURRENT_CONNECTIONS = _base.MAX_CONCURRENT_CONNECTIONS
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
    row: dict
    tls_contexts: Mapping[str, ssl.SSLContext]
    base_response: bytes
    update_response: bytes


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


def prepare(context) -> _Prepared:
    """Validate the exact SDK startup stage and load its pinned TLS identities."""
    if type(context) is not dict:
        raise ProbeError("h05-context-invalid")
    manifest = context.get("manifest")
    artifacts = context.get("artifacts")
    if type(manifest) is not dict or not isinstance(artifacts, Mapping):
        raise ProbeError("h05-context-invalid")
    if manifest.get("phase") != "sdk":
        raise ProbeError("h05-phase-binding")
    if manifest.get("entry") != ENTRY:
        raise ProbeError("h05-entry-binding")
    disabled = manifest.get("disabled_phases")
    if type(disabled) is not list or disabled != DISABLED_PHASES:
        raise ProbeError("h05-disabled-phase-binding")
    required_roles = manifest.get("required_roles")
    if (
        type(required_roles) is not list
        or len(required_roles) != len(ARTIFACT_ROLES)
        or any(type(role) is not str for role in required_roles)
        or set(required_roles) != set(ARTIFACT_ROLES)
    ):
        raise ProbeError("h05-artifact-role-set")
    declared_artifacts = manifest.get("artifacts")
    if (
        type(declared_artifacts) is not dict
        or set(declared_artifacts) != set(ARTIFACT_ROLES)
        or set(artifacts) != set(ARTIFACT_ROLES)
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
    if manifest.get("handlers") != {
        "sdk": [
            CONNECT_BASE_HANDLER,
            CONNECT_UPDATE_HANDLER,
            HEALTH_HANDLER,
            BASE_HANDLER,
            UPDATE_HANDLER,
        ]
    }:
        raise ProbeError("h05-handler-binding")
    cwd = manifest.get("cwd")
    if type(cwd) is not str or not Path(cwd).is_absolute():
        raise ProbeError("h05-cwd-binding")
    if context.get("hall_passed", False) is not False:
        raise ProbeError("h05-context-invalid")

    config = _startup_config(artifacts["sdk_probe_config"])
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
    return _Prepared(dict(row), MappingProxyType(tls_contexts), base_response, update_response)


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
        raise _RequestRejected()
    if host_role != connect_role:
        raise _RequestRejected()
    parts = request_line.split(b" ")
    if len(parts) != 3 or parts[2] != b"HTTP/1.1":
        raise _RequestRejected()
    method, target, _version = parts
    if b"#" in target:
        raise _RequestRejected()
    _validate_percent_escapes(target)
    if b"://" in target:
        raise _RequestRejected()
    if method != b"GET":
        raise _RequestRejected(404)
    if connect_role == "base":
        if target != _BASE_TARGET:
            raise _RequestRejected(404)
        return "base"

    path, separator, query = target.partition(b"?")
    if path != _UPDATE_PATH:
        raise _RequestRejected(404)
    if not separator:
        raise _RequestRejected()
    _parse_update_query(query)
    return "update"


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


def _fixed_status_response(status: int) -> bytes:
    if status == 404:
        return NOT_FOUND_RESPONSE
    return REFUSAL_RESPONSE


async def serve(context, prepared: _Prepared) -> int:
    instance, digest = _runtime_identity(context)
    stop = asyncio.Event()
    request_tasks = set()
    connection_tasks = set()
    writers = {}
    servers = []
    next_connection = 0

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
        try:
            raw = await _base._read_header(reader)
            route = _parse_tls_header(raw, role)
        except _RequestRejected as error:
            event(
                "request_rejected",
                connection=connection_id,
                role=role,
                status=error.status,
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
                await _base._write_fixed(writer, REFUSAL_RESPONSE)
                return
            try:
                header = await _base._read_header(reader)
                role = _parse_plain_header(header, instance)
            except _RequestRejected:
                event("request_rejected", connection=connection_id, status=400)
                await _base._write_fixed(writer, REFUSAL_RESPONSE)
            else:
                if role is None:
                    await _base._write_fixed(writer, _health_response(instance, digest))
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
                    capabilities=["sdk"],
                    manifest_sha256=digest,
                    mode=MODE,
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
        except OSError:
            event("listener_failed", code="listener-unavailable")
        else:
            event(
                "ready",
                capabilities=["sdk"],
                manifest_sha256=digest,
                mode=MODE,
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
        mode=MODE,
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
