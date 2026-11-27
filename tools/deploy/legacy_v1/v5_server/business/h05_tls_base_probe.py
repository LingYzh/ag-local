"""Serve one pinned SDK base response over a fixed loopback TLS probe."""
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
import tempfile


AUTHORITY = "prod-api-activity.ys4fun.com:443"
HOST = "prod-api-activity.ys4fun.com"
HEALTH_PATH = "/__ag_local_probe/status"
SDK_BASE_PATH_QUERY = "/skzy-activity/gateway/get?action=base&version=307"
CONNECT_HANDLER = f"CONNECT {AUTHORITY}"
HEALTH_HANDLER = f"GET {HEALTH_PATH}"
SDK_BASE_HANDLER = f"GET https://{HOST}{SDK_BASE_PATH_QUERY}"

ARTIFACT_ROLES = (
    "sdk_probe_config",
    "tls_certificate_pem",
    "tls_private_key_pem",
    "sdk_base_response",
)
DISABLED_PHASES = ["gateway", "authentication", "initialization", "hall"]
BASE_CONFIG_KEYS = (
    "FORUM_URL_HOME",
    "USE_SDK_HOT_FIX",
    "PC_FEEDBACK",
    "PC_SHOP",
    "FORUM_URL",
    "REFUND_URL",
)

MAX_CONFIG_BYTES = 4096
MAX_CERTIFICATE_BYTES = 128 * 1024
MAX_PRIVATE_KEY_BYTES = 64 * 1024
MAX_BASE_RESPONSE_BYTES = 16 * 1024
MAX_HEADER_BYTES = 4096
MAX_HEADER_COUNT = 32
MAX_CONCURRENT_CONNECTIONS = 4
REQUEST_TIMEOUT_SECONDS = 5.0
TLS_HANDSHAKE_TIMEOUT_SECONDS = 5.0
WRITE_TIMEOUT_SECONDS = 5.0
CLOSE_TIMEOUT_SECONDS = 1.0
MAX_CONTROL_LINE_BYTES = 4096

CONNECT_RESPONSE = (
    b"HTTP/1.1 200 Connection Established\r\n"
    b"Connection: keep-alive\r\n"
    b"\r\n"
)
REFUSAL_RESPONSE = (
    b"HTTP/1.1 400 Bad Request\r\n"
    b"Content-Length: 0\r\n"
    b"Connection: close\r\n"
    b"\r\n"
)
NOT_FOUND_RESPONSE = (
    b"HTTP/1.1 404 Not Found\r\n"
    b"Content-Length: 0\r\n"
    b"Connection: close\r\n"
    b"\r\n"
)
_CONNECT_LINE = f"{CONNECT_HANDLER} HTTP/1.1".encode("ascii")
_HEALTH_LINE = f"{HEALTH_HANDLER} HTTP/1.1".encode("ascii")
_SDK_BASE_HOST = HOST.encode("ascii")
_SDK_BASE_AUTHORITY = AUTHORITY.encode("ascii")
_TOKEN_BYTES = frozenset(
    b"!#$%&'*+-.^_`|~0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
)
_FORBIDDEN_HEADERS = {
    b"authorization",
    b"proxy-authorization",
    b"cookie",
    b"te",
    b"transfer-encoding",
    b"trailer",
}
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")


class ProbeError(ValueError):
    """A fixed, non-sensitive phase rejection code."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class _DuplicateJsonKey(ValueError):
    pass


REJECTION_REASONS = frozenset({
    "request-shape", "header-timeout", "header-io", "header-eof", "header-size",
    "header-framing", "header-count", "request-line-characters", "header-folding",
    "header-syntax", "header-duplicate", "header-content-length",
    "header-forbidden-authorization", "header-forbidden-proxy-authorization",
    "header-forbidden-cookie", "header-forbidden-te", "header-forbidden-transfer-encoding",
    "header-forbidden-trailer", "tls-host", "tls-request-line", "tls-fragment",
    "tls-target-encoding", "tls-absolute-target", "tls-method", "tls-route", "tls-query",
})


class _RequestRejected(Exception):
    def __init__(self, status: int = 400, *, reason: str = "request-shape"):
        self.status = status
        # Only fixed codes may enter diagnostics; never include request values.
        self.reason = reason if type(reason) is str and reason in REJECTION_REASONS else "request-shape"
        super().__init__(status)


@dataclass(frozen=True)
class _Prepared:
    row: dict
    tls_context: ssl.SSLContext
    base_response: bytes


def _unique_json_pairs(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise _DuplicateJsonKey()
        value[key] = item
    return value


def _reject_json_constant(_value):
    raise ValueError()


def _decode_json(raw: bytes):
    return json.loads(
        raw.decode("utf-8", errors="strict"),
        object_pairs_hook=_unique_json_pairs,
        parse_constant=_reject_json_constant,
    )


def _config(raw: bytes) -> dict:
    if type(raw) is not bytes or len(raw) > MAX_CONFIG_BYTES:
        raise ProbeError("h05-config-size")
    try:
        config = _decode_json(raw)
    except _DuplicateJsonKey:
        raise ProbeError("h05-config-duplicate-key") from None
    except (ValueError, UnicodeError, RecursionError):
        raise ProbeError("h05-config-invalid") from None
    if type(config) is not dict or set(config) != {
        "format_version",
        "tuple",
        "mode",
        "authority",
        "certificate_der_sha256",
        "base_response_sha256",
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
    if type(config["mode"]) is not str or config["mode"] != "tls-base":
        raise ProbeError("h05-config-mode")
    if type(config["authority"]) is not str or config["authority"] != AUTHORITY:
        raise ProbeError("h05-config-authority")
    for name in ("certificate_der_sha256", "base_response_sha256"):
        if type(config[name]) is not str or _SHA256.fullmatch(config[name]) is None:
            raise ProbeError("h05-config-digest")
    return config


def _validate_base_response(raw: bytes, expected_sha256: str) -> bytes:
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_BASE_RESPONSE_BYTES:
        raise ProbeError("h05-base-response-size")
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ProbeError("h05-base-response-hash")
    try:
        value = _decode_json(raw)
    except _DuplicateJsonKey:
        raise ProbeError("h05-base-response-duplicate-key") from None
    except (ValueError, UnicodeError, RecursionError):
        raise ProbeError("h05-base-response-invalid") from None
    if type(value) is not dict or set(value) != {"errorCode", "data"}:
        raise ProbeError("h05-base-response-shape")
    if type(value["errorCode"]) is not str or value["errorCode"] != "0":
        raise ProbeError("h05-base-response-code")
    data = value["data"]
    if type(data) is not dict or set(data) != {"env", "config"}:
        raise ProbeError("h05-base-response-data")
    if type(data["env"]) is not str:
        raise ProbeError("h05-base-response-env")
    config = data["config"]
    if type(config) is not list or len(config) != len(BASE_CONFIG_KEYS):
        raise ProbeError("h05-base-response-config")
    seen_keys = set()
    for item in config:
        if (
            type(item) is not dict
            or set(item) != {"key", "value"}
            or type(item["key"]) is not str
            or type(item["value"]) is not str
            or item["key"] not in BASE_CONFIG_KEYS
            or item["key"] in seen_keys
        ):
            raise ProbeError("h05-base-response-config")
        seen_keys.add(item["key"])
    if seen_keys != set(BASE_CONFIG_KEYS):
        raise ProbeError("h05-base-response-config")
    return raw


def _servername_callback(_tls_socket, server_name, _initial_context):
    if server_name != HOST:
        return ssl.ALERT_DESCRIPTION_UNRECOGNIZED_NAME
    return None


def _certificate_der(certificate_pem: bytes) -> bytes:
    if type(certificate_pem) is not bytes or not 1 <= len(certificate_pem) <= MAX_CERTIFICATE_BYTES:
        raise ProbeError("h05-tls-artifact-size")
    try:
        certificate_text = certificate_pem.decode("ascii", errors="strict")
        certificate_der = ssl.PEM_cert_to_DER_cert(certificate_text)
    except (ValueError, UnicodeError, ssl.SSLError):
        raise ProbeError("h05-tls-certificate-invalid") from None
    return certificate_der


def _load_tls_context(
    certificate_pem: bytes,
    private_key_pem: bytes,
    cwd: str,
) -> ssl.SSLContext:
    if type(private_key_pem) is not bytes or not 1 <= len(private_key_pem) <= MAX_PRIVATE_KEY_BYTES:
        raise ProbeError("h05-tls-artifact-size")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.set_alpn_protocols(["http/1.1"])
    context.sni_callback = _servername_callback

    # phase_runtime binds cwd to the reviewed private trial directory. The caller
    # must provide its private ACL; this probe does not alter Windows ACLs.
    try:
        with tempfile.TemporaryDirectory(prefix="ag-local-tls-", dir=cwd) as temp_dir:
            certificate_path = Path(temp_dir) / "certificate.pem"
            private_key_path = Path(temp_dir) / "private-key.pem"
            certificate_path.write_bytes(certificate_pem)
            private_key_path.write_bytes(private_key_pem)
            context.load_cert_chain(str(certificate_path), str(private_key_path))
    except (OSError, ssl.SSLError, ValueError):
        raise ProbeError("h05-tls-identity-invalid") from None
    return context


def prepare(context) -> _Prepared:
    """Validate the pinned SDK phase and load the exact captured TLS artifacts."""
    if type(context) is not dict:
        raise ProbeError("h05-context-invalid")
    manifest = context.get("manifest")
    artifacts = context.get("artifacts")
    if type(manifest) is not dict or not isinstance(artifacts, Mapping):
        raise ProbeError("h05-context-invalid")
    if manifest.get("phase") != "sdk":
        raise ProbeError("h05-phase-binding")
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
        "sdk": [CONNECT_HANDLER, HEALTH_HANDLER, SDK_BASE_HANDLER]
    }:
        raise ProbeError("h05-handler-binding")
    cwd = manifest.get("cwd")
    if type(cwd) is not str or not Path(cwd).is_absolute():
        raise ProbeError("h05-cwd-binding")

    config = _config(artifacts["sdk_probe_config"])
    certificate_pem = artifacts["tls_certificate_pem"]
    private_key_pem = artifacts["tls_private_key_pem"]
    certificate_der = _certificate_der(certificate_pem)
    if hashlib.sha256(certificate_der).hexdigest() != config["certificate_der_sha256"]:
        raise ProbeError("h05-certificate-hash")
    base_response = _validate_base_response(
        artifacts["sdk_base_response"], config["base_response_sha256"]
    )
    server_context = _load_tls_context(certificate_pem, private_key_pem, cwd)
    return _Prepared(dict(row), server_context, base_response)


def _runtime_identity(context):
    instance = context.get("instance_id")
    digest = context.get("manifest_sha256")
    if not _valid_instance(instance) or type(digest) is not str or _SHA256.fullmatch(digest) is None:
        raise ProbeError("h05-context-invalid")
    return instance, digest


def _valid_instance(value) -> bool:
    return (
        type(value) is str
        and 1 <= len(value) <= 128
        and all(0x21 <= ord(char) <= 0x7E for char in value)
    )


async def _read_header(reader: asyncio.StreamReader) -> bytes:
    deadline = asyncio.get_running_loop().time() + REQUEST_TIMEOUT_SECONDS
    header = bytearray()
    for _ in range(MAX_HEADER_BYTES):
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining <= 0:
            raise _RequestRejected(reason="header-timeout")
        try:
            chunk = await asyncio.wait_for(reader.read(1), timeout=remaining)
        except asyncio.TimeoutError:
            raise _RequestRejected(reason="header-timeout") from None
        except (OSError, ConnectionError):
            raise _RequestRejected(reason="header-io") from None
        if not chunk:
            raise _RequestRejected(reason="header-eof")
        header.extend(chunk)
        if header.endswith(b"\r\n\r\n"):
            return bytes(header)
    raise _RequestRejected(reason="header-size")


def _header_parts(raw: bytes) -> tuple[bytes, dict[bytes, bytes]]:
    if type(raw) is not bytes or len(raw) > MAX_HEADER_BYTES or not raw.endswith(b"\r\n\r\n"):
        raise _RequestRejected(reason="header-framing")
    lines = raw[:-4].split(b"\r\n")
    if not lines or len(lines) - 1 > MAX_HEADER_COUNT:
        raise _RequestRejected(reason="header-count")
    request_line = lines[0]
    if any(byte < 32 or byte > 126 for byte in request_line):
        raise _RequestRejected(reason="request-line-characters")

    headers: dict[bytes, bytes] = {}
    for line in lines[1:]:
        if not line or line[:1] in (b" ", b"\t"):
            raise _RequestRejected(reason="header-folding")
        name, separator, value = line.partition(b":")
        if (
            not separator
            or not name
            or any(byte not in _TOKEN_BYTES for byte in name)
            or any(byte != 9 and not 32 <= byte <= 126 for byte in value)
        ):
            raise _RequestRejected(reason="header-syntax")
        name = name.lower()
        if name in headers:
            raise _RequestRejected(reason="header-duplicate")
        if name in _FORBIDDEN_HEADERS:
            raise _RequestRejected(reason="header-forbidden-" + name.decode("ascii"))
        value = value.strip(b" \t")
        if name == b"content-length":
            if not value or any(byte < 48 or byte > 57 for byte in value):
                raise _RequestRejected(reason="header-content-length")
            if value.lstrip(b"0"):
                raise _RequestRejected(reason="header-content-length")
        headers[name] = value
    return request_line, headers


def _parse_plain_header(raw: bytes, instance: str) -> str:
    request_line, headers = _header_parts(raw)
    if request_line == _CONNECT_LINE:
        route = "connect"
    elif request_line == _HEALTH_LINE:
        route = "health"
    else:
        raise _RequestRejected()
    host = headers.get(b"host")
    if not host:
        raise _RequestRejected()
    if route == "connect" and host != AUTHORITY.encode("ascii"):
        raise _RequestRejected()
    if route == "health" and headers.get(b"x-aglocal-instance") != instance.encode("ascii"):
        raise _RequestRejected()
    return route


def _parse_tls_header(raw: bytes) -> None:
    request_line, headers = _header_parts(raw)
    parts = request_line.split(b" ")
    if len(parts) != 3 or parts[2] != b"HTTP/1.1":
        raise _RequestRejected()
    method, target, _version = parts
    host = headers.get(b"host")
    if host not in {_SDK_BASE_HOST, _SDK_BASE_AUTHORITY}:
        raise _RequestRejected()
    if method != b"GET" or target != SDK_BASE_PATH_QUERY.encode("ascii"):
        raise _RequestRejected(404)


def _health_response(instance: str, digest: str) -> bytes:
    body = json.dumps(
        {
            "instance": instance,
            "manifest_sha256": digest,
            "mode": "tls-base",
            "sdk_passed": False,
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


def _base_response(response: bytes) -> bytes:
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


async def _close_writer(
    writer: asyncio.StreamWriter,
    raw_transport=None,
    *,
    wait_for_closed: bool = True,
) -> None:
    if writer.transport is None:
        if raw_transport is None:
            raise RuntimeError("connection transport unavailable during cleanup")
        # StreamWriter.start_tls() can store a None result before its protocol
        # reports an aborted upgrade. Rebind only this writer to its captured
        # pre-upgrade transport so close() and __del__ remain safe.
        writer._transport = raw_transport
    transport = writer.transport
    writer.close()
    if not wait_for_closed:
        transport.abort()
        return
    try:
        await asyncio.wait_for(writer.wait_closed(), timeout=CLOSE_TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        transport.abort()
    except asyncio.CancelledError:
        transport.abort()
        raise
    except (OSError, ConnectionError, ssl.SSLError):
        transport.abort()


async def _write_fixed(writer: asyncio.StreamWriter, response: bytes) -> bool:
    try:
        writer.write(response)
        await asyncio.wait_for(writer.drain(), timeout=WRITE_TIMEOUT_SECONDS)
    except (asyncio.TimeoutError, OSError, ConnectionError, ssl.SSLError):
        return False
    return True


def _control_command(line: str, instance: str):
    if type(line) is not str or len(line) > MAX_CONTROL_LINE_BYTES or not line.endswith("\n"):
        raise ValueError()
    try:
        request = json.loads(line, object_pairs_hook=_unique_json_pairs)
    except (ValueError, TypeError, RecursionError):
        raise ValueError() from None
    if (
        type(request) is not dict
        or set(request) != {"command", "instance"}
        or type(request["command"]) is not str
        or type(request["instance"]) is not str
        or request["instance"] != instance
        or request["command"] not in {"status", "shutdown"}
    ):
        raise ValueError()
    return request["command"]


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

    async def handle_tls(reader, writer, connection_id: int, raw_transport) -> None:
        try:
            await writer.start_tls(
                prepared.tls_context,
                ssl_handshake_timeout=TLS_HANDSHAKE_TIMEOUT_SECONDS,
            )
        except AttributeError:
            if writer.transport is not None or raw_transport is None:
                raise
            event("tls_failed", connection=connection_id)
            return
        except (asyncio.TimeoutError, OSError, ConnectionError, RuntimeError, ValueError):
            event("tls_failed", connection=connection_id)
            return
        event("tls_established", connection=connection_id)
        try:
            raw = await _read_header(reader)
            _parse_tls_header(raw)
        except _RequestRejected as error:
            event("request_rejected", connection=connection_id, status=error.status)
            await _write_fixed(writer, _fixed_status_response(error.status))
            return
        if await _write_fixed(writer, _base_response(prepared.base_response)):
            event("sdk_base_response_sent", connection=connection_id)
        else:
            event("tls_failed", connection=connection_id)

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
        try:
            if not admitted:
                await _write_fixed(writer, REFUSAL_RESPONSE)
                return
            try:
                header = await _read_header(reader)
                route = _parse_plain_header(header, instance)
            except _RequestRejected:
                event("request_rejected", connection=connection_id, status=400)
                await _write_fixed(writer, REFUSAL_RESPONSE)
            else:
                if route == "health":
                    await _write_fixed(writer, _health_response(instance, digest))
                else:
                    event("connect_received", connection=connection_id)
                    if await _write_fixed(writer, CONNECT_RESPONSE):
                        await handle_tls(reader, writer, connection_id, raw_transport)
        except (OSError, ConnectionError, ssl.SSLError):
            event("request_rejected", connection=connection_id, status=400)
        finally:
            defer_cleanup = stop.is_set() or (
                task is not None and task.cancelling()
            )
            try:
                if not defer_cleanup:
                    await _close_writer(writer, raw_transport)
                    writers.pop(writer, None)
            finally:
                if task is not None:
                    request_tasks.discard(task)
                    connection_tasks.discard(task)

    async def control() -> bool:
        while not stop.is_set():
            try:
                line = await asyncio.to_thread(sys.stdin.readline, MAX_CONTROL_LINE_BYTES + 1)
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
                command = _control_command(line, instance)
            except ValueError:
                event("control_rejected", code="control-input-invalid")
                continue
            if command == "status":
                event(
                    "status",
                    capabilities=["sdk"],
                    manifest_sha256=digest,
                    mode="tls-base",
                    sdk_passed=False,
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
                mode="tls-base",
                sdk_passed=False,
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
            await _close_writer(writer, raw_transport, wait_for_closed=False)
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
        mode="tls-base",
        sdk_passed=False,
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
    if not _valid_instance(instance):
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
