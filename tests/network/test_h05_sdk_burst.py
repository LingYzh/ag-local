from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path
import socket
import ssl
import sys
import unittest


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = Path(__file__).resolve().parent
for search_path in (REPOSITORY_ROOT, NETWORK_TESTS):
    if str(search_path) not in sys.path:
        sys.path.insert(0, str(search_path))

import test_h05_request_rejection_diagnostics as diagnostic_fixture
from test_h05_tls_resources_probe import _RunningProbe, _context, _request, _reserve_loopback_port
from v5_server.business import h05_tls_base_probe as base_probe
from v5_server.business import h05_tls_resources_probe as probe
from v5_server.business import h05_tls_startup_probe as startup_probe


VERSION_QUERY = (
    "platformType=pc&appId=bd2fc85f8ecd35fd13deec46560bb36a&channelId=9&"
    "timestamp=1760000000123&nonce=SyntheticNonce987&"
    "signature=0123456789abcdef0123456789abcdef"
)
UNKNOWN_REQUEST = "GET /synthetic/unknown HTTP/1.1"
REJECTION_SENTINEL = "SDK_BURST_REQUEST_VALUE_SENTINEL"


def _valid_tls_context(port: int) -> dict:
    fixture = diagnostic_fixture.H05RequestRejectionDiagnosticsTests
    certificate_der = ssl.PEM_cert_to_DER_cert(fixture.certificate_pem.decode("ascii"))
    context = _context(
        port,
        artifacts_updates={
            "base_tls_certificate_pem": fixture.certificate_pem,
            "base_tls_private_key_pem": fixture.private_key_pem,
            "open_tls_certificate_pem": fixture.certificate_pem,
            "open_tls_private_key_pem": fixture.private_key_pem,
        },
        config_updates={
            "base_certificate_der_sha256": hashlib.sha256(certificate_der).hexdigest(),
            "open_certificate_der_sha256": hashlib.sha256(certificate_der).hexdigest(),
        },
    )
    context["manifest"]["cwd"] = str(fixture.fixture_dir.resolve())
    return context


def _client_tls_context() -> ssl.SSLContext:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    context.set_alpn_protocols(["http/1.1"])
    return context


async def _open_connect(port: int):
    reader, writer = await asyncio.wait_for(
        asyncio.open_connection("127.0.0.1", port), timeout=2.0
    )
    writer.write(
        _request(
            f"CONNECT {probe.OPEN_AUTHORITY} HTTP/1.1",
            [("Host", probe.OPEN_AUTHORITY)],
        )
    )
    await asyncio.wait_for(writer.drain(), timeout=2.0)
    response = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=2.0)
    return reader, writer, response


async def _wait_for_reason(running: _RunningProbe, reason: str, start_line: int) -> dict:
    deadline = asyncio.get_running_loop().time() + 3.0
    while asyncio.get_running_loop().time() < deadline:
        lines = running.output.getvalue().splitlines()
        for raw in lines[start_line:]:
            event = json.loads(raw)
            if event.get("reason") == reason:
                return event
        if running.task is not None and running.task.done():
            break
        await asyncio.sleep(0.005)
    raise AssertionError(f"timed out waiting for rejection reason {reason!r}")


async def _assert_closed(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        result = await asyncio.wait_for(reader.read(), timeout=1.0)
        if result:
            raise AssertionError(f"connection returned unexpected shutdown data: {result!r}")
    except (ConnectionResetError, OSError, ssl.SSLError):
        pass
    writer.close()
    try:
        await asyncio.wait_for(writer.wait_closed(), timeout=1.0)
    except (asyncio.TimeoutError, OSError, ConnectionError, ssl.SSLError):
        pass


def _assert_listener_released(test: unittest.TestCase, port: int) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as candidate:
        try:
            candidate.bind(("127.0.0.1", port))
        except OSError as error:
            test.fail(f"probe listener still owns loopback port {port}: {error}")


class H05SDKBurstTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        diagnostic_fixture.H05RequestRejectionDiagnosticsTests.setUpClass()

    @classmethod
    def tearDownClass(cls):
        diagnostic_fixture.H05RequestRejectionDiagnosticsTests.tearDownClass()

    async def test_five_open_connects_serve_version_while_unknown_sdk_stays_rejected(self):
        self.assertEqual(base_probe.MAX_CONCURRENT_CONNECTIONS, 4)
        self.assertEqual(startup_probe.MAX_CONCURRENT_CONNECTIONS, 4)

        port = _reserve_loopback_port()
        context = _valid_tls_context(port)
        prepared = probe.prepare(context)
        client_context = _client_tls_context()
        clients = []
        running = None
        try:
            async with _RunningProbe(context, prepared) as running:
                for _ in range(4):
                    reader, writer, response = await _open_connect(port)
                    clients.append((reader, writer))
                    self.assertEqual(response, probe.CONNECT_RESPONSE)
                    await asyncio.wait_for(
                        writer.start_tls(client_context, server_hostname=probe.OPEN_HOST),
                        timeout=3.0,
                    )
                    await running.next_event("tls_established")

                version_reader, version_writer, response = await _open_connect(port)
                clients.append((version_reader, version_writer))
                self.assertEqual(response, probe.CONNECT_RESPONSE)
                self.assertEqual(probe.MAX_CONCURRENT_CONNECTIONS, 8)
                await asyncio.wait_for(
                    version_writer.start_tls(
                        client_context, server_hostname=probe.OPEN_HOST
                    ),
                    timeout=3.0,
                )
                await running.next_event("tls_established")
                version_writer.write(
                    _request(
                        f"GET {probe.UPDATE_PATH}?{VERSION_QUERY} HTTP/1.1",
                        [("Host", probe.OPEN_HOST)],
                    )
                )
                await asyncio.wait_for(version_writer.drain(), timeout=2.0)
                version_response = await asyncio.wait_for(version_reader.read(), timeout=3.0)
                self.assertTrue(version_response.startswith(b"HTTP/1.1 200 OK\r\n"))
                self.assertEqual(
                    version_response.split(b"\r\n\r\n", 1)[1],
                    context["artifacts"]["sdk_update_response"],
                )

                events = [json.loads(line) for line in running.output.getvalue().splitlines()]
                self.assertEqual(
                    sum(event.get("event") == "connect_received" for event in events), 5
                )
                self.assertEqual(
                    sum(event.get("event") == "tls_established" for event in events), 5
                )
                self.assertEqual(
                    sum(event.get("event") == "update_response_sent" for event in events), 1
                )

                unknown_response = await diagnostic_fixture._tls_exchange(
                    port,
                    _request(UNKNOWN_REQUEST, [("Host", probe.OPEN_HOST)]),
                    server_name=probe.OPEN_HOST,
                )
                self.assertEqual(unknown_response, probe.NOT_FOUND_RESPONSE)
                rejection = await running.next_event("request_rejected")
                self.assertEqual(rejection["reason"], "tls-route")
                self.assertEqual(rejection["request_kind"], "other")
                output = running.output.getvalue()
                self.assertNotIn(VERSION_QUERY, output)
                self.assertNotIn(UNKNOWN_REQUEST, output)
        finally:
            if running is not None:
                for reader, writer in clients:
                    await _assert_closed(reader, writer)
            _assert_listener_released(self, port)

    async def test_ninth_slow_connection_gets_fixed_logged_limit_and_shutdown_cleans_eight(self):
        self.assertEqual(base_probe.MAX_CONCURRENT_CONNECTIONS, 4)
        self.assertEqual(startup_probe.MAX_CONCURRENT_CONNECTIONS, 4)

        port = _reserve_loopback_port()
        context = _valid_tls_context(port)
        prepared = probe.prepare(context)
        client_context = _client_tls_context()
        clients = []
        running = None
        try:
            async with _RunningProbe(context, prepared) as running:
                for _ in range(8):
                    reader, writer, response = await _open_connect(port)
                    clients.append((reader, writer))
                    self.assertEqual(response, probe.CONNECT_RESPONSE)
                    await asyncio.wait_for(
                        writer.start_tls(client_context, server_hostname=probe.OPEN_HOST),
                        timeout=3.0,
                    )
                    await running.next_event("tls_established")

                self.assertEqual(probe.MAX_CONCURRENT_CONNECTIONS, 8)
                first_line = len(running.output.getvalue().splitlines())
                rejected_reader, rejected_writer = await asyncio.wait_for(
                    asyncio.open_connection("127.0.0.1", port), timeout=2.0
                )
                clients.append((rejected_reader, rejected_writer))
                rejected_writer.write(
                    _request(
                        f"CONNECT {probe.OPEN_AUTHORITY} HTTP/1.1",
                        [
                            ("Host", probe.OPEN_AUTHORITY),
                            ("X-Burst-Sentinel", REJECTION_SENTINEL),
                        ],
                    )
                )
                await asyncio.wait_for(rejected_writer.drain(), timeout=2.0)
                rejected_response = await asyncio.wait_for(
                    rejected_reader.readuntil(b"\r\n\r\n"), timeout=2.0
                )
                self.assertEqual(rejected_response, probe.REFUSAL_RESPONSE)

                limit_event = await _wait_for_reason(
                    running, "connection-limit", first_line
                )
                self.assertIn(
                    limit_event.get("event"), {"connection_rejected", "request_rejected"}
                )
                self.assertEqual(limit_event.get("status"), 400)
                self.assertEqual(limit_event.get("active_connections"), 8)
                self.assertEqual(limit_event.get("limit"), 8)
                self.assertEqual(limit_event.get("reason"), "connection-limit")
                output = running.output.getvalue()
                self.assertNotIn(REJECTION_SENTINEL, output)
                self.assertNotIn("X-Burst-Sentinel", output)
        finally:
            if running is not None:
                for reader, writer in clients:
                    await _assert_closed(reader, writer)
            _assert_listener_released(self, port)


if __name__ == "__main__":
    unittest.main()
