from __future__ import annotations

import asyncio
import contextlib
import copy
import hashlib
import json
import queue
import socket
from io import StringIO
from types import MappingProxyType
import unittest
from unittest.mock import patch

from v5_server.business import h05_proxy_probe as probe


INSTANCE = "h05-probe-test-instance"
MANIFEST_SHA256 = "a" * 64


def _reserve_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as candidate:
        candidate.bind(("127.0.0.1", 0))
        return candidate.getsockname()[1]


def _config_bytes(**updates) -> bytes:
    value = {
        "format_version": 1,
        "tuple": {"app": 307, "resource": 321, "version": "5.3.1"},
        "mode": "connect-observation",
        "authority": probe.AUTHORITY,
    }
    value.update(updates)
    return json.dumps(value, separators=(",", ":")).encode("utf-8")


def _context(port: int, config_raw: bytes | None = None) -> dict:
    config_raw = config_raw if config_raw is not None else _config_bytes()
    return {
        "manifest": {
            "phase": "sdk",
            "required_roles": ["sdk_probe_config"],
            "artifacts": {
                "sdk_probe_config": {
                    "path": "synthetic-sdk-probe-config.json",
                    "sha256": hashlib.sha256(config_raw).hexdigest(),
                }
            },
            "listeners": [
                {"capability": "sdk", "address": "127.0.0.1", "port": port}
            ],
            "handlers": {
                "sdk": [probe.CONNECT_HANDLER, probe.HEALTH_HANDLER]
            },
        },
        "artifacts": {"sdk_probe_config": config_raw},
        "instance_id": INSTANCE,
        "manifest_sha256": MANIFEST_SHA256,
    }


def _request(request_line: str, headers: list[tuple[str, str]]) -> bytes:
    lines = [request_line]
    lines.extend(f"{name}: {value}" for name, value in headers)
    return ("\r\n".join(lines) + "\r\n\r\n").encode("ascii")


def _connect_request(*headers: tuple[str, str]) -> bytes:
    values = [("Host", probe.AUTHORITY), *headers]
    return _request(f"{probe.CONNECT_HANDLER} HTTP/1.1", values)


def _health_request(port: int, *headers: tuple[str, str]) -> bytes:
    values = [
        ("Host", f"127.0.0.1:{port}"),
        ("X-AGLocal-Instance", INSTANCE),
        *headers,
    ]
    return _request(f"{probe.HEALTH_HANDLER} HTTP/1.1", values)


async def _exchange(port: int, request: bytes) -> bytes:
    reader, writer = await asyncio.wait_for(
        asyncio.open_connection("127.0.0.1", port), timeout=2.0
    )
    writer.write(request)
    await asyncio.wait_for(writer.drain(), timeout=2.0)
    response = await asyncio.wait_for(reader.read(), timeout=2.0)
    writer.close()
    await asyncio.wait_for(writer.wait_closed(), timeout=2.0)
    return response


class _QueuedInput:
    """Thread-safe text input for the probe's private stdio control loop."""

    def __init__(self):
        self._items: queue.Queue[str | None] = queue.Queue()
        self._pending = ""

    def feed(self, value: str) -> None:
        self._items.put(value)

    def feed_eof(self) -> None:
        self._items.put(None)

    def readline(self, size: int = -1) -> str:
        while True:
            newline = self._pending.find("\n")
            if newline >= 0 and (size < 0 or newline + 1 <= size):
                line, self._pending = self._pending[:newline + 1], self._pending[newline + 1:]
                return line
            if size >= 0 and len(self._pending) >= size:
                line, self._pending = self._pending[:size], self._pending[size:]
                return line
            value = self._items.get()
            if value is None:
                line, self._pending = self._pending, ""
                return line
            self._pending += value


class _RunningProbe:
    def __init__(self, context: dict, row: dict):
        self.context = context
        self.row = row
        self.control_input = _QueuedInput()
        self.output = StringIO()
        self.task: asyncio.Task | None = None
        self.ready: dict | None = None
        self._line_index = 0
        self._stdin_patch = None
        self._stdout_redirect = None

    async def __aenter__(self):
        self._stdin_patch = patch.object(probe.sys, "stdin", self.control_input)
        self._stdin_patch.start()
        self._stdout_redirect = contextlib.redirect_stdout(self.output)
        self._stdout_redirect.__enter__()
        self.task = asyncio.create_task(probe.serve(self.context, self.row))
        try:
            self.ready = await self.next_event("ready")
        except BaseException:
            await self._restore()
            raise
        return self

    async def __aexit__(self, exc_type, exc, tb):
        await self._restore()

    async def _restore(self):
        try:
            if self.task is not None and not self.task.done():
                self.send_control("shutdown", INSTANCE)
                try:
                    await asyncio.wait_for(self.task, timeout=3.0)
                except (asyncio.TimeoutError, Exception):
                    self.task.cancel()
                    await asyncio.gather(self.task, return_exceptions=True)
        finally:
            if self._stdout_redirect is not None:
                self._stdout_redirect.__exit__(None, None, None)
                self._stdout_redirect = None
            if self._stdin_patch is not None:
                self._stdin_patch.stop()
                self._stdin_patch = None

    async def next_event(self, expected: str, timeout: float = 3.0) -> dict:
        deadline = asyncio.get_running_loop().time() + timeout
        while asyncio.get_running_loop().time() < deadline:
            lines = self.output.getvalue().splitlines()
            while self._line_index < len(lines):
                line = lines[self._line_index]
                self._line_index += 1
                value = json.loads(line)
                if value.get("event") == expected:
                    return value
            if self.task is not None and self.task.done():
                break
            await asyncio.sleep(0.005)
        raise AssertionError(
            f"timed out waiting for {expected!r}; captured {self.output.getvalue()!r}"
        )

    def send_control(self, command: str, instance: str) -> None:
        self.control_input.feed(json.dumps(
            {"command": command, "instance": instance}, separators=(",", ":")
        ) + "\n")

    def send_eof(self) -> None:
        self.control_input.feed_eof()


class H05ProxyProbePrepareTests(unittest.TestCase):
    def test_prepare_accepts_exact_sdk_phase_and_probe_contract(self):
        port = _reserve_loopback_port()
        context = _context(port)

        with patch.object(probe.asyncio, "start_server") as start_server:
            row = probe.prepare(context)

        self.assertEqual(
            row, {"capability": "sdk", "address": "127.0.0.1", "port": port}
        )
        start_server.assert_not_called()

    def test_prepare_accepts_bootstrap_read_only_artifacts(self):
        context = _context(_reserve_loopback_port())
        context["artifacts"] = MappingProxyType(context["artifacts"])
        self.assertEqual(probe.prepare(context), context["manifest"]["listeners"][0])

    def test_prepare_rejects_phase_artifact_listener_handler_and_config_drift(self):
        cases = []

        bad = _context(_reserve_loopback_port())
        bad["manifest"]["phase"] = "gateway"
        cases.append(("phase", bad, "h05-phase-binding"))

        bad = _context(_reserve_loopback_port())
        bad["manifest"]["required_roles"] = ["sdk_probe_config", "schema"]
        cases.append(("required-roles", bad, "h05-artifact-role-set"))

        bad = _context(_reserve_loopback_port())
        bad["artifacts"]["schema"] = b"unexpected"
        cases.append(("artifact-bytes", bad, "h05-artifact-role-set"))

        bad = _context(_reserve_loopback_port())
        bad["manifest"]["listeners"].append(
            {"capability": "gateway", "address": "127.0.0.1", "port": 19001}
        )
        cases.append(("extra-listener", bad, "h05-listener-binding"))

        bad = _context(_reserve_loopback_port())
        bad["manifest"]["listeners"][0]["address"] = "0.0.0.0"
        cases.append(("non-loopback", bad, "h05-listener-binding"))

        bad = _context(_reserve_loopback_port())
        bad["manifest"]["listeners"][0]["port"] = True
        cases.append(("boolean-port", bad, "h05-listener-binding"))

        bad = _context(_reserve_loopback_port())
        bad["manifest"]["handlers"]["sdk"].pop()
        cases.append(("health-handler-missing", bad, "h05-handler-binding"))

        bad = _context(_reserve_loopback_port(), _config_bytes(mode="gateway"))
        cases.append(("wrong-mode", bad, "h05-config-mode"))

        bad = _context(
            _reserve_loopback_port(),
            _config_bytes(tuple={"app": True, "resource": 321, "version": "5.3.1"}),
        )
        cases.append(("boolean-app-version", bad, "h05-config-tuple"))

        bad = _context(_reserve_loopback_port(), _config_bytes(authority="other.example:443"))
        cases.append(("authority", bad, "h05-config-authority"))

        duplicate = (
            b'{"format_version":1,"tuple":{"app":307,"resource":321,"version":"5.3.1"},'
            b'"mode":"connect-observation","authority":"prod-api-activity.ys4fun.com:443",'
            b'"authority":"other.example:443"}'
        )
        bad = _context(_reserve_loopback_port(), duplicate)
        cases.append(("duplicate-config-key", bad, "h05-config-duplicate-key"))

        with patch.object(probe.asyncio, "start_server") as start_server:
            for name, context, code in cases:
                with self.subTest(binding=name):
                    with self.assertRaises(probe.ProbeError) as caught:
                        probe.prepare(context)
                    self.assertEqual(caught.exception.code, code)
            start_server.assert_not_called()


class H05ProxyProbeRequestTests(unittest.TestCase):
    def test_parser_accepts_only_bound_connect_and_instance_health_requests(self):
        port = 19044
        connect = _connect_request(("User-Agent", "synthetic-sdk"))
        health = _health_request(port)
        self.assertEqual(
            probe._parse_request_header(connect, INSTANCE),
            "connect",
        )
        self.assertEqual(
            probe._parse_request_header(health, INSTANCE),
            "health",
        )
        wrong_instance = _request(
            f"{probe.HEALTH_HANDLER} HTTP/1.1",
            [("Host", f"127.0.0.1:{port}"), ("X-AGLocal-Instance", "another-instance")],
        )
        with self.assertRaises(probe._RequestRejected):
            probe._parse_request_header(wrong_instance, INSTANCE)

    def test_parser_rejects_invalid_targets_duplicate_sensitive_and_unbounded_headers(self):
        port = 19045
        cases = [
            ("wrong-method", _request("GET / HTTP/1.1", [("Host", probe.AUTHORITY)])),
            ("wrong-target", _request("CONNECT other.example:443 HTTP/1.1", [("Host", probe.AUTHORITY)])),
            ("wrong-host", _request(f"{probe.CONNECT_HANDLER} HTTP/1.1", [("Host", "other.example:443")])),
            ("duplicate-host", _request(
                f"{probe.CONNECT_HANDLER} HTTP/1.1",
                [("Host", probe.AUTHORITY), ("host", probe.AUTHORITY)],
            )),
            ("authorization", _connect_request(("Authorization", "synthetic-secret"))),
            ("proxy-authorization", _connect_request(("Proxy-Authorization", "synthetic-secret"))),
            ("cookie", _connect_request(("Cookie", "synthetic-cookie"))),
            ("te", _connect_request(("TE", "trailers"))),
            ("transfer-encoding", _connect_request(("Transfer-Encoding", "chunked"))),
            ("nonzero-content-length", _connect_request(("Content-Length", "1"))),
            ("malformed-content-length", _connect_request(("Content-Length", "0, 0"))),
            ("missing-health-host", _request(
                f"{probe.HEALTH_HANDLER} HTTP/1.1",
                [("X-AGLocal-Instance", INSTANCE)],
            )),
            ("missing-health-instance", _request(
                f"{probe.HEALTH_HANDLER} HTTP/1.1", [("Host", f"127.0.0.1:{port}")]
            )),
        ]
        too_many = [("Host", probe.AUTHORITY)] + [
            (f"X-Test-{index}", "x") for index in range(probe.MAX_HEADER_COUNT)
        ]
        cases.append(("too-many-headers", _request(f"{probe.CONNECT_HANDLER} HTTP/1.1", too_many)))
        cases.append((
            "too-large",
            b"CONNECT prod-api-activity.ys4fun.com:443 HTTP/1.1\r\nHost: "
            + b"a" * probe.MAX_HEADER_BYTES + b"\r\n\r\n",
        ))

        for name, raw in cases:
            with self.subTest(request=name):
                with self.assertRaises(probe._RequestRejected):
                    probe._parse_request_header(raw, INSTANCE)


class H05ProxyProbeIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_connect_is_observed_health_is_instance_bound_and_shutdown_is_owned(self):
        port = _reserve_loopback_port()
        context = _context(port)
        row = probe.prepare(context)

        async with _RunningProbe(context, row) as server:
            self.assertEqual(server.ready["instance"], INSTANCE)
            self.assertEqual(server.ready["manifest_sha256"], MANIFEST_SHA256)
            self.assertIs(server.ready["business_acceptance"], False)
            self.assertIs(server.ready["hall_passed"], False)

            diagnostic = "synthetic-header-must-not-be-recorded"
            connect = _connect_request(("User-Agent", "synthetic-sdk"), ("X-Diagnostic", diagnostic))
            tls_like_bytes = b"\x16\x03\x01synthetic-no-tls-session"
            response = await _exchange(port, connect + tls_like_bytes)
            self.assertEqual(response, probe.CONNECT_RESPONSE)
            observed = await server.next_event("proxy_route_observed")
            self.assertEqual(observed, {
                "event": "proxy_route_observed",
                "instance": INSTANCE,
                "connection": 1,
                "authority": probe.AUTHORITY,
            })

            missing_instance = _request(
                f"{probe.HEALTH_HANDLER} HTTP/1.1",
                [("Host", f"127.0.0.1:{port}")],
            )
            wrong_instance = _health_request(port)
            wrong_instance = wrong_instance.replace(INSTANCE.encode("ascii"), b"other-instance")
            self.assertEqual(await _exchange(port, missing_instance), probe.REFUSAL_RESPONSE)
            self.assertEqual(await _exchange(port, wrong_instance), probe.REFUSAL_RESPONSE)

            health_response = await _exchange(port, _health_request(port))
            status_line, response_body = health_response.split(b"\r\n\r\n", 1)
            self.assertEqual(status_line, b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nCache-Control: no-store\r\nContent-Length: " + str(len(response_body)).encode("ascii") + b"\r\nConnection: close")
            self.assertEqual(json.loads(response_body), {
                "instance": INSTANCE,
                "manifest_sha256": MANIFEST_SHA256,
                "mode": "connect-observation",
                "sdk_passed": False,
                "hall_passed": False,
            })

            server.send_control("shutdown", "another-instance")
            rejected_control = await server.next_event("control_rejected")
            self.assertEqual(rejected_control["code"], "control-input-invalid")
            server.send_control("status", INSTANCE)
            status = await server.next_event("status")
            self.assertEqual(status["manifest_sha256"], MANIFEST_SHA256)
            self.assertIs(status["business_acceptance"], False)
            self.assertIs(status["hall_passed"], False)

            server.send_control("shutdown", INSTANCE)
            stopped = await server.next_event("stopped")
            self.assertEqual(stopped["instance"], INSTANCE)
            self.assertIs(stopped["business_acceptance"], False)
            self.assertIs(stopped["hall_passed"], False)
            self.assertEqual(await asyncio.wait_for(server.task, timeout=2.0), 0)

            with self.assertRaises(OSError):
                await asyncio.wait_for(asyncio.open_connection("127.0.0.1", port), timeout=1.0)
            captured = server.output.getvalue()
            self.assertNotIn(diagnostic, captured)
            self.assertNotIn("other-instance", captured)
            self.assertNotIn(tls_like_bytes.decode("latin-1"), captured)

    async def test_four_incomplete_requests_are_bounded_and_timeout_with_generic_refusal(self):
        port = _reserve_loopback_port()
        context = _context(port)
        row = probe.prepare(context)
        partial_request = (
            f"{probe.CONNECT_HANDLER} HTTP/1.1\r\nHost: ".encode("ascii")
        )

        with patch.object(probe, "REQUEST_TIMEOUT_SECONDS", 0.8):
            async with _RunningProbe(context, row) as server:
                pending = []
                for _ in range(probe.MAX_CONCURRENT_CONNECTIONS):
                    reader, writer = await asyncio.wait_for(
                        asyncio.open_connection("127.0.0.1", port), timeout=2.0
                    )
                    writer.write(partial_request)
                    await asyncio.wait_for(writer.drain(), timeout=2.0)
                    pending.append((reader, writer))
                await asyncio.sleep(0.03)

                started = asyncio.get_running_loop().time()
                fifth_reader, fifth_writer = await asyncio.wait_for(
                    asyncio.open_connection("127.0.0.1", port), timeout=2.0
                )
                fifth_response = await asyncio.wait_for(fifth_reader.read(), timeout=0.4)
                elapsed = asyncio.get_running_loop().time() - started
                self.assertEqual(fifth_response, probe.REFUSAL_RESPONSE)
                self.assertLess(elapsed, 0.4)
                fifth_writer.close()
                await fifth_writer.wait_closed()

                timed_out = await asyncio.gather(*(
                    asyncio.wait_for(reader.read(), timeout=1.5)
                    for reader, _ in pending
                ))
                self.assertEqual(timed_out, [probe.REFUSAL_RESPONSE] * probe.MAX_CONCURRENT_CONNECTIONS)
                for _, writer in pending:
                    writer.close()
                    await writer.wait_closed()

                server.send_control("shutdown", INSTANCE)
                await server.next_event("stopped")
                self.assertEqual(await asyncio.wait_for(server.task, timeout=2.0), 0)

    async def test_control_eof_stops_listener_with_failure_exit_code(self):
        port = _reserve_loopback_port()
        context = _context(port)
        row = probe.prepare(context)

        async with _RunningProbe(context, row) as server:
            server.send_eof()
            eof = await server.next_event("control_eof")
            self.assertEqual(eof["code"], "control-input-closed")
            await server.next_event("stopped")
            self.assertEqual(await asyncio.wait_for(server.task, timeout=2.0), 1)


if __name__ == "__main__":
    unittest.main()
