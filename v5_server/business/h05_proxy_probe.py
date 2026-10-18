"""Observe the SDK proxy route without tunneling or contacting an upstream.

The only listener is loopback. A valid SDK CONNECT is recorded as a fixed
route event and receives 502; the private status path identifies this process
to the experiment launcher and returns no SDK success data.
"""
from __future__ import annotations

import asyncio
from collections.abc import Mapping
import json
import re
import sys


AUTHORITY = "prod-api-activity.ys4fun.com:443"
HEALTH_PATH = "/__ag_local_probe/status"
HEALTH_HANDLER = f"GET {HEALTH_PATH}"
CONNECT_HANDLER = f"CONNECT {AUTHORITY}"

MAX_CONFIG_BYTES = 4096
MAX_HEADER_BYTES = 4096
MAX_HEADER_COUNT = 32
MAX_CONCURRENT_CONNECTIONS = 4
REQUEST_TIMEOUT_SECONDS = 5.0
WRITE_TIMEOUT_SECONDS = 5.0
CLOSE_TIMEOUT_SECONDS = 1.0
MAX_CONTROL_LINE_BYTES = 4096

CONNECT_RESPONSE = (
    b"HTTP/1.1 502 Bad Gateway\r\n"
    b"Content-Length: 0\r\n"
    b"Connection: close\r\n"
    b"\r\n"
)
REFUSAL_RESPONSE = (
    b"HTTP/1.1 400 Bad Request\r\n"
    b"Content-Length: 0\r\n"
    b"Connection: close\r\n"
    b"\r\n"
)
_CONNECT_LINE = f"{CONNECT_HANDLER} HTTP/1.1".encode("ascii")
_HEALTH_LINE = f"{HEALTH_HANDLER} HTTP/1.1".encode("ascii")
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


class _RequestRejected(Exception):
    pass


def _unique_json_pairs(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise _DuplicateJsonKey()
        value[key] = item
    return value


def _config(raw: bytes) -> None:
    if type(raw) is not bytes or len(raw) > MAX_CONFIG_BYTES:
        raise ProbeError("h05-config-size")
    try:
        config = json.loads(raw.decode("utf-8", errors="strict"),
                            object_pairs_hook=_unique_json_pairs)
    except _DuplicateJsonKey:
        raise ProbeError("h05-config-duplicate-key") from None
    except (ValueError, UnicodeError, RecursionError):
        raise ProbeError("h05-config-invalid") from None
    if type(config) is not dict or set(config) != {
            "format_version", "tuple", "mode", "authority"}:
        raise ProbeError("h05-config-fields")
    if type(config["format_version"]) is not int or config["format_version"] != 1:
        raise ProbeError("h05-config-version")
    version_tuple = config["tuple"]
    if (type(version_tuple) is not dict
            or set(version_tuple) != {"app", "resource", "version"}
            or type(version_tuple["app"]) is not int
            or type(version_tuple["resource"]) is not int
            or type(version_tuple["version"]) is not str
            or version_tuple != {"app": 307, "resource": 321, "version": "5.3.1"}):
        raise ProbeError("h05-config-tuple")
    if type(config["mode"]) is not str or config["mode"] != "connect-observation":
        raise ProbeError("h05-config-mode")
    if type(config["authority"]) is not str or config["authority"] != AUTHORITY:
        raise ProbeError("h05-config-authority")


def prepare(context):
    """Validate the pinned SDK phase and its sole config before binding."""
    if type(context) is not dict:
        raise ProbeError("h05-context-invalid")
    manifest = context.get("manifest")
    artifacts = context.get("artifacts")
    if type(manifest) is not dict or not isinstance(artifacts, Mapping):
        raise ProbeError("h05-context-invalid")
    if manifest.get("phase") != "sdk":
        raise ProbeError("h05-phase-binding")
    if manifest.get("required_roles") != ["sdk_probe_config"]:
        raise ProbeError("h05-artifact-role-set")
    declared_artifacts = manifest.get("artifacts")
    if (type(declared_artifacts) is not dict
            or set(declared_artifacts) != {"sdk_probe_config"}
            or set(artifacts) != {"sdk_probe_config"}):
        raise ProbeError("h05-artifact-role-set")

    listeners = manifest.get("listeners")
    if type(listeners) is not list or len(listeners) != 1:
        raise ProbeError("h05-listener-binding")
    row = listeners[0]
    if (type(row) is not dict or set(row) != {"capability", "address", "port"}
            or row["capability"] != "sdk" or row["address"] != "127.0.0.1"
            or type(row["port"]) is not int or not 1 <= row["port"] <= 65535):
        raise ProbeError("h05-listener-binding")
    if manifest.get("handlers") != {"sdk": [CONNECT_HANDLER, HEALTH_HANDLER]}:
        raise ProbeError("h05-handler-binding")
    _config(artifacts["sdk_probe_config"])
    return dict(row)


def _runtime_identity(context):
    instance = context.get("instance_id")
    digest = context.get("manifest_sha256")
    if (not _valid_instance(instance)
            or type(digest) is not str or _SHA256.fullmatch(digest) is None):
        raise ProbeError("h05-context-invalid")
    return instance, digest


def _valid_instance(value) -> bool:
    return (type(value) is str and 1 <= len(value) <= 128
            and all(0x21 <= ord(char) <= 0x7e for char in value))


async def _read_header(reader: asyncio.StreamReader) -> bytes:
    deadline = asyncio.get_running_loop().time() + REQUEST_TIMEOUT_SECONDS
    header = bytearray()
    for _ in range(MAX_HEADER_BYTES):
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining <= 0:
            raise _RequestRejected()
        try:
            chunk = await asyncio.wait_for(reader.read(1), timeout=remaining)
        except (asyncio.TimeoutError, OSError, ConnectionError):
            raise _RequestRejected() from None
        if not chunk:
            raise _RequestRejected()
        header.extend(chunk)
        if header.endswith(b"\r\n\r\n"):
            return bytes(header)
    raise _RequestRejected()


def _parse_request_header(raw: bytes, instance: str) -> str:
    if type(raw) is not bytes or len(raw) > MAX_HEADER_BYTES or not raw.endswith(b"\r\n\r\n"):
        raise _RequestRejected()
    lines = raw[:-4].split(b"\r\n")
    if not lines or len(lines) - 1 > MAX_HEADER_COUNT:
        raise _RequestRejected()
    if lines[0] == _CONNECT_LINE:
        route = "connect"
        expected_host = AUTHORITY.encode("ascii")
    elif lines[0] == _HEALTH_LINE:
        route = "health"
        expected_host = None
    else:
        raise _RequestRejected()

    seen = set()
    host_value = None
    instance_value = None
    for line in lines[1:]:
        if not line or line[:1] in (b" ", b"\t"):
            raise _RequestRejected()
        name, separator, value = line.partition(b":")
        if (not separator or not name or any(byte not in _TOKEN_BYTES for byte in name)
                or any(byte != 9 and not 32 <= byte <= 126 for byte in value)):
            raise _RequestRejected()
        name = name.lower()
        if name in seen or name in _FORBIDDEN_HEADERS:
            raise _RequestRejected()
        seen.add(name)
        value = value.strip(b" \t")
        if name == b"host":
            host_value = value
        elif name == b"content-length":
            if not value or any(byte < 48 or byte > 57 for byte in value):
                raise _RequestRejected()
            if value.lstrip(b"0"):
                raise _RequestRejected()
        elif name == b"x-aglocal-instance":
            instance_value = value

    if not host_value or (route == "connect" and host_value != expected_host):
        raise _RequestRejected()
    if route == "health" and instance_value != instance.encode("ascii"):
        raise _RequestRejected()
    return route


def _health_response(instance: str, digest: str) -> bytes:
    body = json.dumps(
        {
            "instance": instance,
            "manifest_sha256": digest,
            "mode": "connect-observation",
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
        b"Content-Length: " + str(len(body)).encode("ascii") + b"\r\n"
        b"Connection: close\r\n"
        b"\r\n"
    )
    return head + body


async def _close_writer(writer: asyncio.StreamWriter) -> None:
    writer.close()
    try:
        await asyncio.wait_for(writer.wait_closed(), timeout=CLOSE_TIMEOUT_SECONDS)
    except (asyncio.TimeoutError, OSError, ConnectionError):
        pass


async def _write_fixed(writer: asyncio.StreamWriter, response: bytes) -> None:
    try:
        writer.write(response)
        await asyncio.wait_for(writer.drain(), timeout=WRITE_TIMEOUT_SECONDS)
    except (asyncio.TimeoutError, OSError, ConnectionError):
        pass


def _control_command(line: str, instance: str):
    if (type(line) is not str or len(line) > MAX_CONTROL_LINE_BYTES
            or not line.endswith("\n")):
        raise ValueError()
    try:
        request = json.loads(line, object_pairs_hook=_unique_json_pairs)
    except (ValueError, TypeError, RecursionError):
        raise ValueError() from None
    if (type(request) is not dict or set(request) != {"command", "instance"}
            or type(request["command"]) is not str
            or type(request["instance"]) is not str
            or request["instance"] != instance
            or request["command"] not in {"status", "shutdown"}):
        raise ValueError()
    return request["command"]


async def serve(context, row):
    instance, digest = _runtime_identity(context)
    stop = asyncio.Event()
    request_tasks = set()
    connection_tasks = set()
    writers = set()
    servers = []
    next_connection = 0

    def event(name, **values):
        print(json.dumps({"event": name, "instance": instance, **values},
                         separators=(",", ":")), flush=True)

    async def connection(reader, writer):
        nonlocal next_connection
        task = asyncio.current_task()
        if task is not None:
            connection_tasks.add(task)
        writers.add(writer)
        if stop.is_set() or len(request_tasks) >= MAX_CONCURRENT_CONNECTIONS:
            try:
                await _write_fixed(writer, REFUSAL_RESPONSE)
            finally:
                try:
                    await _close_writer(writer)
                finally:
                    writers.discard(writer)
                    if task is not None:
                        connection_tasks.discard(task)
            return
        if task is not None:
            request_tasks.add(task)
        next_connection += 1
        connection_id = next_connection
        try:
            header = await _read_header(reader)
            route = _parse_request_header(header, instance)
            if route == "connect":
                event("proxy_route_observed", connection=connection_id, authority=AUTHORITY)
                await _write_fixed(writer, CONNECT_RESPONSE)
            else:
                await _write_fixed(writer, _health_response(instance, digest))
        except _RequestRejected:
            event("proxy_request_rejected", connection=connection_id, code="http-probe-request-invalid")
            await _write_fixed(writer, REFUSAL_RESPONSE)
        finally:
            try:
                await _close_writer(writer)
            finally:
                writers.discard(writer)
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
                return False
            try:
                command = _control_command(line, instance)
            except ValueError:
                event("control_rejected", code="control-input-invalid")
                continue
            if command == "status":
                event("status", capabilities=["sdk"], manifest_sha256=digest,
                      mode="connect-observation", business_acceptance=False, hall_passed=False)
            elif command == "shutdown":
                stop.set()
                return True
        return False

    exit_code = 1
    try:
        try:
            servers.append(await asyncio.start_server(
                connection, "127.0.0.1", row["port"], limit=MAX_HEADER_BYTES, backlog=4
            ))
        except OSError:
            event("listener_failed", code="listener-unavailable")
        else:
            event("ready", capabilities=["sdk"], manifest_sha256=digest,
                  mode="connect-observation", business_acceptance=False, hall_passed=False)
            if await control():
                exit_code = 0
    finally:
        stop.set()
        for server in servers:
            server.close()
        for server in servers:
            await server.wait_closed()
        for writer in tuple(writers):
            writer.close()
        if connection_tasks:
            _, pending = await asyncio.wait(tuple(connection_tasks), timeout=5.0)
            for task in pending:
                task.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
    event("stopped", mode="connect-observation", business_acceptance=False, hall_passed=False)
    return exit_code


def run(context):
    try:
        row = prepare(context)
        _runtime_identity(context)
    except ProbeError as error:
        code = error.code
    except (KeyError, TypeError, ValueError):
        code = "h05-context-invalid"
    else:
        return asyncio.run(serve(context, row))
    instance = context.get("instance_id") if type(context) is dict else None
    if not _valid_instance(instance):
        instance = "unavailable"
    manifest = context.get("manifest") if type(context) is dict else None
    phase = manifest.get("phase") if type(manifest) is dict else None
    if type(phase) is not str or phase not in {"sdk", "gateway", "authentication"}:
        phase = "unknown"
    print(json.dumps({"event": "phase_rejected", "instance": instance,
                      "phase": phase, "code": code}, separators=(",", ":")),
          file=sys.stderr, flush=True)
    return 1
