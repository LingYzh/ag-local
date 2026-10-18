from __future__ import annotations

import asyncio
import contextlib
import errno
import hashlib
import json
from pathlib import Path
import queue
import socket
import ssl
import subprocess
import tempfile
from io import StringIO
from types import MappingProxyType
import unittest
from unittest.mock import patch

from v5_server.business import h05_tls_base_probe as probe


INSTANCE = "h05-tls-base-test-instance"
MANIFEST_SHA256 = "a" * 64
OPENSSL = Path(r"C:\Program Files\Git\usr\bin\openssl.exe")
SENTINEL = "synthetic-base-response-sentinel"
AUTH_SENTINEL = "synthetic-auth-header-sentinel"


def _reserve_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as candidate:
        candidate.bind(("127.0.0.1", 0))
        return candidate.getsockname()[1]


def _request(request_line: str, headers: list[tuple[str, str]]) -> bytes:
    lines = [request_line]
    lines.extend(f"{name}: {value}" for name, value in headers)
    return ("\r\n".join(lines) + "\r\n\r\n").encode("ascii")


def _connect_request() -> bytes:
    return _request(
        f"{probe.CONNECT_HANDLER} HTTP/1.1",
        [("Host", probe.AUTHORITY)],
    )


def _health_request(port: int, instance: str = INSTANCE) -> bytes:
    return _request(
        f"{probe.HEALTH_HANDLER} HTTP/1.1",
        [("Host", f"127.0.0.1:{port}"), ("X-AGLocal-Instance", instance)],
    )


def _synthetic_base_response() -> bytes:
    config = [
        {"key": name, "value": f"{SENTINEL}-{name.lower()}"}
        for name in reversed(probe.BASE_CONFIG_KEYS)
    ]
    value = {"errorCode": "0", "data": {"env": SENTINEL, "config": config}}
    return json.dumps(value, separators=(",", ":")).encode("utf-8")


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
                line, self._pending = self._pending[: newline + 1], self._pending[newline + 1 :]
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
    def __init__(self, context: dict, prepared: probe._Prepared):
        self.context = context
        self.prepared = prepared
        self.control_input = _QueuedInput()
        self.output = StringIO()
        self.stderr = StringIO()
        self.task: asyncio.Task | None = None
        self.ready: dict | None = None
        self._line_index = 0
        self._stdin_patch = None
        self._stdout_redirect = None
        self._stderr_redirect = None
        self._loop = None
        self._previous_exception_handler = None
        self._loop_errors = []
        self._baseline_tasks = set()

    async def __aenter__(self):
        self._loop = asyncio.get_running_loop()
        self._previous_exception_handler = self._loop.get_exception_handler()
        self._baseline_tasks = set(asyncio.all_tasks(self._loop))
        self._loop.set_exception_handler(self._capture_loop_exception)
        self._stdin_patch = patch.object(probe.sys, "stdin", self.control_input)
        self._stdin_patch.start()
        self._stdout_redirect = contextlib.redirect_stdout(self.output)
        self._stdout_redirect.__enter__()
        self._stderr_redirect = contextlib.redirect_stderr(self.stderr)
        self._stderr_redirect.__enter__()
        self.task = asyncio.create_task(probe.serve(self.context, self.prepared))
        try:
            self.ready = await self.next_event("ready")
        except BaseException:
            await self._restore()
            raise
        return self

    async def __aexit__(self, exc_type, exc, tb):
        await self._restore()
        if exc_type is None:
            self.assert_clean()

    async def _restore(self):
        try:
            if self.task is not None and not self.task.done():
                self.send_control("shutdown", INSTANCE)
                try:
                    await asyncio.wait_for(self.task, timeout=3.0)
                except (asyncio.TimeoutError, Exception):
                    self.task.cancel()
                    await asyncio.gather(self.task, return_exceptions=True)
            await asyncio.sleep(0)
        finally:
            if self._loop is not None:
                self._loop.set_exception_handler(self._previous_exception_handler)
            if self._stderr_redirect is not None:
                self._stderr_redirect.__exit__(None, None, None)
                self._stderr_redirect = None
            if self._stdout_redirect is not None:
                self._stdout_redirect.__exit__(None, None, None)
                self._stdout_redirect = None
            if self._stdin_patch is not None:
                self._stdin_patch.stop()
                self._stdin_patch = None

    def _capture_loop_exception(self, _loop, context):
        self._loop_errors.append(context)

    def assert_clean(self):
        if self._loop_errors:
            messages = [context.get("message", "unhandled loop exception") for context in self._loop_errors]
            raise AssertionError(f"asyncio loop reported unhandled errors: {messages!r}")
        if self.stderr.getvalue():
            raise AssertionError(f"unexpected stderr during probe shutdown: {self.stderr.getvalue()!r}")
        if self._loop is not None:
            pending = [
                task
                for task in asyncio.all_tasks(self._loop)
                if task not in self._baseline_tasks and task is not asyncio.current_task() and not task.done()
            ]
            if pending:
                names = [task.get_name() for task in pending]
                raise AssertionError(f"probe left pending asyncio tasks: {names!r}")

    async def assert_stopped(self, port: int, expected_exit: int):
        if self.task is None:
            raise AssertionError("probe task was not started")
        result = await asyncio.wait_for(self.task, timeout=2.0)
        if result != expected_exit:
            raise AssertionError(f"probe exit code {result}, expected {expected_exit}")
        await asyncio.sleep(0)
        address = ("127.0.0.1", port)
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            # On Windows this makes the synchronous bind an authoritative
            # check that the listener released its exact loopback endpoint.
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as candidate:
                candidate.setsockopt(
                    socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1
                )
                try:
                    candidate.bind(address)
                except OSError as error:
                    raise AssertionError(
                        "probe listener remained bound after stopped"
                    ) from error
        else:
            # Unix has no SO_EXCLUSIVEADDRUSE equivalent. A bounded loopback
            # connect avoids false bind failures from SO_REUSEADDR/TIME_WAIT.
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as candidate:
                candidate.settimeout(0.5)
                status = candidate.connect_ex(address)
            if status == 0:
                raise AssertionError("probe listener remained open after stopped")
            if status not in {errno.ECONNREFUSED, errno.ECONNRESET}:
                raise AssertionError(
                    f"probe listener shutdown was not verifiable (connect_ex={status})"
                )
        self.assert_clean()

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
        self.control_input.feed(
            json.dumps({"command": command, "instance": instance}, separators=(",", ":"))
            + "\n"
        )

    def send_eof(self) -> None:
        self.control_input.feed_eof()


class H05TLSBaseProbeTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        if not OPENSSL.is_file():
            raise unittest.SkipTest("Git for Windows OpenSSL is unavailable")
        cls._openssl_path = OPENSSL
        cls._temporary = tempfile.TemporaryDirectory(prefix="ag-local-h05-tls-test-")
        cls.fixture_dir = Path(cls._temporary.name)
        cls._generate_certificates()
        cls.certificate_pem = (cls.fixture_dir / "server.pem").read_bytes()
        cls.private_key_pem = (cls.fixture_dir / "server-key.pem").read_bytes()
        cls.mismatched_private_key_pem = (cls.fixture_dir / "root-key.pem").read_bytes()
        cls.base_response = _synthetic_base_response()

    @classmethod
    def tearDownClass(cls):
        temporary = getattr(cls, "_temporary", None)
        if temporary is not None:
            temporary.cleanup()

    @classmethod
    def _generate_certificates(cls):
        config = """[ req ]
prompt = no
distinguished_name = dn
default_md = sha256
req_extensions = server_req

[ dn ]
CN = prod-api-activity.ys4fun.com

[ root_ca ]
basicConstraints = critical,CA:TRUE
keyUsage = critical,keyCertSign,cRLSign
subjectKeyIdentifier = hash

[ server_req ]
basicConstraints = critical,CA:FALSE
keyUsage = critical,digitalSignature,keyEncipherment
extendedKeyUsage = serverAuth
subjectAltName = DNS:prod-api-activity.ys4fun.com

[ server_cert ]
basicConstraints = critical,CA:FALSE
keyUsage = critical,digitalSignature,keyEncipherment
extendedKeyUsage = serverAuth
subjectAltName = DNS:prod-api-activity.ys4fun.com
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid,issuer
"""
        config_path = cls.fixture_dir / "openssl.cnf"
        config_path.write_text(config, encoding="ascii", newline="\n")

        def openssl(*arguments: str) -> None:
            result = subprocess.run(
                [str(cls._openssl_path), *arguments],
                cwd=cls.fixture_dir,
                capture_output=True,
                check=False,
                timeout=30,
            )
            if result.returncode != 0:
                raise RuntimeError("synthetic TLS fixture generation failed")

        openssl(
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-keyout",
            "root-key.pem",
            "-out",
            "root.pem",
            "-days",
            "2",
            "-sha256",
            "-subj",
            "/CN=AGLocal Synthetic Test Root",
            "-config",
            str(config_path),
            "-extensions",
            "root_ca",
        )
        openssl(
            "req",
            "-new",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-keyout",
            "server-key.pem",
            "-out",
            "server.csr",
            "-subj",
            f"/CN={probe.HOST}",
            "-config",
            str(config_path),
        )
        openssl(
            "x509",
            "-req",
            "-in",
            "server.csr",
            "-CA",
            "root.pem",
            "-CAkey",
            "root-key.pem",
            "-CAcreateserial",
            "-out",
            "server.pem",
            "-days",
            "2",
            "-sha256",
            "-extfile",
            str(config_path),
            "-extensions",
            "server_cert",
        )

    @classmethod
    def _context(
        cls,
        port: int,
        *,
        base_response: bytes | None = None,
        certificate_pem: bytes | None = None,
        private_key_pem: bytes | None = None,
        config_updates: dict | None = None,
    ) -> dict:
        base_response = cls.base_response if base_response is None else base_response
        certificate_pem = cls.certificate_pem if certificate_pem is None else certificate_pem
        private_key_pem = cls.private_key_pem if private_key_pem is None else private_key_pem
        config = {
            "format_version": 1,
            "tuple": {"app": 307, "resource": 321, "version": "5.3.1"},
            "mode": "tls-base",
            "authority": probe.AUTHORITY,
            "certificate_der_sha256": hashlib.sha256(
                ssl.PEM_cert_to_DER_cert(certificate_pem.decode("ascii"))
            ).hexdigest(),
            "base_response_sha256": hashlib.sha256(base_response).hexdigest(),
        }
        if config_updates:
            config.update(config_updates)
        config_raw = json.dumps(config, separators=(",", ":")).encode("utf-8")
        artifact_bytes = {
            "sdk_probe_config": config_raw,
            "tls_certificate_pem": certificate_pem,
            "tls_private_key_pem": private_key_pem,
            "sdk_base_response": base_response,
        }
        context_dir = cls.fixture_dir / f"context-{getattr(cls, '_context_id', 0)}"
        cls._context_id = getattr(cls, "_context_id", 0) + 1
        context_dir.mkdir()
        artifact_specs = {}
        for role, raw in artifact_bytes.items():
            path = context_dir / f"{role}.bin"
            path.write_bytes(raw)
            artifact_specs[role] = {
                "path": str(path.resolve()),
                "sha256": hashlib.sha256(raw).hexdigest(),
            }
        return {
            "manifest": {
                "phase": "sdk",
                "disabled_phases": list(probe.DISABLED_PHASES),
                "required_roles": list(probe.ARTIFACT_ROLES),
                "artifacts": artifact_specs,
                "listeners": [
                    {"capability": "sdk", "address": "127.0.0.1", "port": port}
                ],
                "handlers": {
                    "sdk": [
                        probe.CONNECT_HANDLER,
                        probe.HEALTH_HANDLER,
                        probe.SDK_BASE_HANDLER,
                    ]
                },
                "cwd": str(context_dir.resolve()),
            },
            "artifacts": MappingProxyType(artifact_bytes),
            "instance_id": INSTANCE,
            "manifest_sha256": MANIFEST_SHA256,
            "hall_passed": False,
        }

    @classmethod
    def _client_context(cls) -> ssl.SSLContext:
        context = ssl.create_default_context(cafile=str(cls.fixture_dir / "root.pem"))
        context.set_alpn_protocols(["http/1.1"])
        return context

    @staticmethod
    async def _exchange_plain(port: int, request: bytes) -> bytes:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection("127.0.0.1", port), timeout=2.0
        )
        try:
            writer.write(request)
            await asyncio.wait_for(writer.drain(), timeout=2.0)
            return await asyncio.wait_for(reader.read(), timeout=2.0)
        finally:
            writer.close()
            try:
                await asyncio.wait_for(writer.wait_closed(), timeout=2.0)
            except (asyncio.TimeoutError, OSError, ConnectionError, ssl.SSLError):
                pass

    @staticmethod
    async def _open_connect(port: int):
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection("127.0.0.1", port), timeout=2.0
        )
        writer.write(_connect_request())
        await asyncio.wait_for(writer.drain(), timeout=2.0)
        response = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=2.0)
        return reader, writer, response

    async def _tls_exchange(
        self,
        port: int,
        request: bytes,
        *,
        client_context: ssl.SSLContext | None = None,
        server_hostname: str = probe.HOST,
    ) -> bytes:
        reader, writer, connect_response = await self._open_connect(port)
        self.assertEqual(connect_response, probe.CONNECT_RESPONSE)
        try:
            context = client_context or self._client_context()
            await asyncio.wait_for(
                writer.start_tls(context, server_hostname=server_hostname), timeout=2.0
            )
            writer.write(request)
            await asyncio.wait_for(writer.drain(), timeout=2.0)
            return await asyncio.wait_for(reader.read(), timeout=3.0)
        finally:
            writer.close()
            try:
                await asyncio.wait_for(writer.wait_closed(), timeout=2.0)
            except (asyncio.TimeoutError, OSError, ConnectionError, ssl.SSLError):
                pass

    def test_prepare_accepts_exact_sdk_phase_and_read_only_artifacts(self):
        port = _reserve_loopback_port()
        context = self._context(port)

        prepared = probe.prepare(context)

        self.assertEqual(
            prepared.row,
            {"capability": "sdk", "address": "127.0.0.1", "port": port},
        )
        self.assertEqual(prepared.tls_context.minimum_version, ssl.TLSVersion.TLSv1_2)
        with self.assertRaises(TypeError):
            context["artifacts"]["sdk_probe_config"] = b"changed"

    def test_prepare_rejects_certificate_response_key_and_stage_drift(self):
        cases = []

        bad_certificate_hash = self._context(
            _reserve_loopback_port(), config_updates={"certificate_der_sha256": "b" * 64}
        )
        cases.append(("certificate-hash", bad_certificate_hash, "h05-certificate-hash"))

        bad_response_hash = self._context(
            _reserve_loopback_port(),
            base_response=b'{"errorCode":"0"}',
            config_updates={
                "base_response_sha256": hashlib.sha256(self.base_response).hexdigest()
            },
        )
        cases.append(("response-hash", bad_response_hash, "h05-base-response-hash"))

        bad_key = self._context(
            _reserve_loopback_port(), private_key_pem=self.mismatched_private_key_pem
        )
        cases.append(("private-key", bad_key, "h05-tls-identity-invalid"))

        wrong_phase = self._context(_reserve_loopback_port())
        wrong_phase["manifest"]["phase"] = "gateway"
        cases.append(("phase", wrong_phase, "h05-phase-binding"))

        wrong_roles = self._context(_reserve_loopback_port())
        wrong_roles["manifest"]["required_roles"].append("schema")
        cases.append(("artifact-roles", wrong_roles, "h05-artifact-role-set"))

        for name, context, code in cases:
            with self.subTest(binding=name):
                with self.assertRaises(probe.ProbeError) as caught:
                    probe.prepare(context)
                self.assertEqual(caught.exception.code, code)

    def test_prepare_rejects_response_schema_and_duplicate_keys(self):
        dict_config = {
            name: "x" for name in probe.BASE_CONFIG_KEYS
        }
        duplicate_config = [
            {"key": name, "value": "x"} for name in probe.BASE_CONFIG_KEYS
        ]
        duplicate_config[-1]["key"] = duplicate_config[0]["key"]
        unknown_config = [
            {"key": name, "value": "x"} for name in probe.BASE_CONFIG_KEYS
        ]
        unknown_config[-1]["key"] = "UNKNOWN_KEY"
        wrong_item_config = [
            {"key": name, "value": "x"} for name in probe.BASE_CONFIG_KEYS
        ]
        wrong_item_config[0]["value"] = 1
        short_config = [
            {"key": name, "value": "x"} for name in probe.BASE_CONFIG_KEYS[:-1]
        ]
        duplicate = (
            b'{"errorCode":"0","errorCode":"0","data":{"env":"synthetic",'
            b'"config":{}}}'
        )
        malformed_config_cases = [
            ("dict-config", dict_config),
            ("duplicate-config-key", duplicate_config),
            ("unknown-config-key", unknown_config),
            ("wrong-item-value-type", wrong_item_config),
            ("wrong-config-count", short_config),
        ]
        cases = []
        for name, config in malformed_config_cases:
            raw = json.dumps(
                {"errorCode": "0", "data": {"env": "synthetic", "config": config}},
                separators=(",", ":"),
            ).encode("utf-8")
            cases.append(
                (
                    name,
                    self._context(_reserve_loopback_port(), base_response=raw),
                    "h05-base-response-config",
                )
            )
        cases.append(
            (
                "duplicate-response-json-key",
                self._context(_reserve_loopback_port(), base_response=duplicate),
                "h05-base-response-duplicate-key",
            )
        )
        for name, context, code in cases:
            with self.subTest(response=name):
                with self.assertRaises(probe.ProbeError) as caught:
                    probe.prepare(context)
                self.assertEqual(caught.exception.code, code)

    async def test_tls_chain_sni_hostname_alpn_and_fixture_body(self):
        port = _reserve_loopback_port()
        context = self._context(port)
        prepared = probe.prepare(context)
        request = _request(
            f"GET {probe.SDK_BASE_PATH_QUERY} HTTP/1.1",
            [("Host", probe.AUTHORITY), ("Connection", "keep-alive")],
        )

        async with _RunningProbe(context, prepared) as server:
            reader, writer, connect_response = await self._open_connect(port)
            self.assertEqual(connect_response, probe.CONNECT_RESPONSE)
            try:
                await asyncio.wait_for(
                    writer.start_tls(self._client_context(), server_hostname=probe.HOST),
                    timeout=2.0,
                )
                tls_socket = writer.get_extra_info("ssl_object")
                self.assertIsNotNone(tls_socket)
                self.assertEqual(tls_socket.selected_alpn_protocol(), "http/1.1")
                writer.write(request)
                await asyncio.wait_for(writer.drain(), timeout=2.0)
                response = await asyncio.wait_for(reader.read(), timeout=3.0)
            finally:
                writer.close()
                try:
                    await asyncio.wait_for(writer.wait_closed(), timeout=2.0)
                except (asyncio.TimeoutError, OSError, ConnectionError, ssl.SSLError):
                    pass

            status, body = response.split(b"\r\n\r\n", 1)
            self.assertTrue(status.startswith(b"HTTP/1.1 200 OK\r\n"))
            self.assertIn(b"Content-Type: application/json\r\n", status)
            self.assertIn(
                b"Content-Length: " + str(len(self.base_response)).encode("ascii"), status
            )
            self.assertEqual(body, self.base_response)
            await server.next_event("tls_established")
            await server.next_event("sdk_base_response_sent")

            no_port_request = _request(
                f"GET {probe.SDK_BASE_PATH_QUERY} HTTP/1.1", [("Host", probe.HOST)]
            )
            no_port_response = await self._tls_exchange(port, no_port_request)
            self.assertEqual(no_port_response.split(b"\r\n\r\n", 1)[1], self.base_response)
            self.assertNotIn(SENTINEL, server.output.getvalue())

    async def test_wrong_sni_is_rejected_and_wrong_host_path_or_auth_get_fixed_refusals(self):
        port = _reserve_loopback_port()
        context = self._context(port)
        prepared = probe.prepare(context)
        insecure_client = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        insecure_client.check_hostname = False
        insecure_client.verify_mode = ssl.CERT_NONE

        async with _RunningProbe(context, prepared) as server:
            for name, server_hostname in (("wrong-sni", "wrong.example"), ("missing-sni", None)):
                with self.subTest(sni=name):
                    reader, writer, connect_response = await self._open_connect(port)
                    self.assertEqual(connect_response, probe.CONNECT_RESPONSE)
                    try:
                        with self.assertRaises((ssl.SSLError, OSError, asyncio.TimeoutError)):
                            await asyncio.wait_for(
                                writer.start_tls(
                                    insecure_client, server_hostname=server_hostname
                                ),
                                timeout=2.0,
                            )
                    finally:
                        writer.close()
                        try:
                            await asyncio.wait_for(writer.wait_closed(), timeout=2.0)
                        except (asyncio.TimeoutError, OSError, ConnectionError, ssl.SSLError):
                            pass
                    await server.next_event("tls_failed")

            cases = [
                (
                    "wrong-host",
                    _request(
                        f"GET {probe.SDK_BASE_PATH_QUERY} HTTP/1.1",
                        [("Host", "wrong.example")],
                    ),
                    400,
                ),
                (
                    "wrong-path",
                    _request("GET /other HTTP/1.1", [("Host", probe.HOST)]),
                    404,
                ),
                (
                    "absolute-target",
                    _request(
                        f"GET https://{probe.HOST}{probe.SDK_BASE_PATH_QUERY} HTTP/1.1",
                        [("Host", probe.HOST)],
                    ),
                    404,
                ),
                (
                    "authorization",
                    _request(
                        f"GET {probe.SDK_BASE_PATH_QUERY} HTTP/1.1",
                        [("Host", probe.HOST), ("Authorization", AUTH_SENTINEL)],
                    ),
                    400,
                ),
                (
                    "cookie",
                    _request(
                        f"GET {probe.SDK_BASE_PATH_QUERY} HTTP/1.1",
                        [("Host", probe.HOST), ("Cookie", AUTH_SENTINEL)],
                    ),
                    400,
                ),
                (
                    "nonzero-content-length",
                    _request(
                        f"GET {probe.SDK_BASE_PATH_QUERY} HTTP/1.1",
                        [("Host", probe.HOST), ("Content-Length", "1")],
                    ),
                    400,
                ),
                (
                    "transfer-encoding",
                    _request(
                        f"GET {probe.SDK_BASE_PATH_QUERY} HTTP/1.1",
                        [("Host", probe.HOST), ("Transfer-Encoding", "chunked")],
                    ),
                    400,
                ),
                (
                    "duplicate-content-length",
                    _request(
                        f"GET {probe.SDK_BASE_PATH_QUERY} HTTP/1.1",
                        [
                            ("Host", probe.HOST),
                            ("Content-Length", "0"),
                            ("content-length", "0"),
                        ],
                    ),
                    400,
                ),
            ]
            for name, request, expected_status in cases:
                with self.subTest(request=name):
                    response = await self._tls_exchange(port, request)
                    self.assertTrue(
                        response.startswith(f"HTTP/1.1 {expected_status} ".encode("ascii"))
                    )
                    self.assertIn(b"Content-Length: 0\r\n", response)
                    self.assertTrue(response.endswith(b"\r\n\r\n"))

            await server.next_event("request_rejected")
            captured = server.output.getvalue()
            self.assertNotIn(AUTH_SENTINEL, captured)
            self.assertNotIn(SENTINEL, captured)

    async def test_health_requires_private_identity_and_reports_unaccepted_tls_base_mode(self):
        port = _reserve_loopback_port()
        context = self._context(port)
        prepared = probe.prepare(context)

        async with _RunningProbe(context, prepared) as server:
            wrong = await self._exchange_plain(port, _health_request(port, "other-instance"))
            self.assertEqual(wrong, probe.REFUSAL_RESPONSE)

            response = await self._exchange_plain(port, _health_request(port))
            head, body = response.split(b"\r\n\r\n", 1)
            self.assertTrue(head.startswith(b"HTTP/1.1 200 OK\r\n"))
            self.assertEqual(
                json.loads(body),
                {
                    "instance": INSTANCE,
                    "manifest_sha256": MANIFEST_SHA256,
                    "mode": "tls-base",
                    "sdk_passed": False,
                    "hall_passed": False,
                },
            )

            server.send_control("status", "other-instance")
            rejected = await server.next_event("control_rejected")
            self.assertEqual(rejected["code"], "control-input-invalid")
            server.send_control("status", INSTANCE)
            status = await server.next_event("status")
            self.assertIs(status["sdk_passed"], False)
            self.assertIs(status["business_acceptance"], False)

            pending_reader, pending_writer, connect_response = await self._open_connect(port)
            self.assertEqual(connect_response, probe.CONNECT_RESPONSE)
            server.send_control("shutdown", INSTANCE)
            stopped = await server.next_event("stopped")
            self.assertEqual(stopped["mode"], "tls-base")
            self.assertIs(stopped["sdk_passed"], False)
            self.assertEqual(await asyncio.wait_for(server.task, timeout=2.0), 0)
            await asyncio.wait_for(pending_reader.read(), timeout=1.0)
            pending_writer.close()
            try:
                await asyncio.wait_for(pending_writer.wait_closed(), timeout=2.0)
            except (asyncio.TimeoutError, OSError, ConnectionError, ssl.SSLError):
                pass
            await server.assert_stopped(port, expected_exit=0)

    async def test_shutdown_during_tls_handshake_cancels_owned_connection_first(self):
        port = _reserve_loopback_port()
        context = self._context(port)
        prepared = probe.prepare(context)

        with patch.object(probe, "TLS_HANDSHAKE_TIMEOUT_SECONDS", 10.0):
            async with _RunningProbe(context, prepared) as server:
                reader, writer, connect_response = await self._open_connect(port)
                self.assertEqual(connect_response, probe.CONNECT_RESPONSE)
                await server.next_event("connect_received")
                await asyncio.sleep(0.05)

                server.send_control("shutdown", INSTANCE)
                stopped = await server.next_event("stopped")
                self.assertEqual(stopped["mode"], "tls-base")
                await asyncio.wait_for(reader.read(), timeout=1.0)
                writer.close()
                try:
                    await asyncio.wait_for(writer.wait_closed(), timeout=1.0)
                except (asyncio.TimeoutError, OSError, ConnectionError, ssl.SSLError):
                    pass
                await server.assert_stopped(port, expected_exit=0)

    async def test_peer_disconnect_immediately_after_connect_is_cleaned(self):
        port = _reserve_loopback_port()
        context = self._context(port)
        prepared = probe.prepare(context)

        async with _RunningProbe(context, prepared) as server:
            reader, writer, connect_response = await self._open_connect(port)
            self.assertEqual(connect_response, probe.CONNECT_RESPONSE)
            await server.next_event("connect_received")
            writer.close()
            try:
                await asyncio.wait_for(writer.wait_closed(), timeout=1.0)
            except (asyncio.TimeoutError, OSError, ConnectionError, ssl.SSLError):
                pass
            await server.next_event("tls_failed", timeout=2.0)

            server.send_control("shutdown", INSTANCE)
            await server.next_event("stopped")
            await asyncio.wait_for(reader.read(), timeout=1.0)
            await server.assert_stopped(port, expected_exit=0)

    async def test_handshake_timeout_closes_incomplete_tls_client(self):
        port = _reserve_loopback_port()
        context = self._context(port)
        prepared = probe.prepare(context)

        with patch.object(probe, "TLS_HANDSHAKE_TIMEOUT_SECONDS", 0.1):
            async with _RunningProbe(context, prepared) as server:
                reader, writer, connect_response = await self._open_connect(port)
                self.assertEqual(connect_response, probe.CONNECT_RESPONSE)
                await asyncio.wait_for(reader.read(), timeout=1.0)
                await server.next_event("tls_failed")
                writer.close()
                try:
                    await asyncio.wait_for(writer.wait_closed(), timeout=2.0)
                except (asyncio.TimeoutError, OSError, ConnectionError, ssl.SSLError):
                    pass

    async def test_concurrent_connection_limit_rejects_extra_connect(self):
        port = _reserve_loopback_port()
        context = self._context(port)
        prepared = probe.prepare(context)

        with patch.object(probe, "MAX_CONCURRENT_CONNECTIONS", 1):
            async with _RunningProbe(context, prepared) as server:
                first_reader, first_writer, first_response = await self._open_connect(port)
                self.assertEqual(first_response, probe.CONNECT_RESPONSE)
                second_reader, second_writer, second_response = await self._open_connect(port)
                self.assertEqual(second_response, probe.REFUSAL_RESPONSE)
                first_writer.close()
                second_writer.close()
                for writer in (first_writer, second_writer):
                    try:
                        await asyncio.wait_for(writer.wait_closed(), timeout=2.0)
                    except (asyncio.TimeoutError, OSError, ConnectionError, ssl.SSLError):
                        pass
                await first_reader.read()
                await second_reader.read()
                server.send_control("shutdown", INSTANCE)
                await server.next_event("stopped")
                await server.assert_stopped(port, expected_exit=0)

    async def test_control_eof_stops_listener_with_failure_exit_code(self):
        port = _reserve_loopback_port()
        context = self._context(port)
        prepared = probe.prepare(context)

        async with _RunningProbe(context, prepared) as server:
            reader, writer, connect_response = await self._open_connect(port)
            self.assertEqual(connect_response, probe.CONNECT_RESPONSE)
            await server.next_event("connect_received")
            server.send_eof()
            eof = await server.next_event("control_eof")
            self.assertEqual(eof["code"], "control-input-closed")
            await server.next_event("stopped")
            await asyncio.wait_for(reader.read(), timeout=1.0)
            writer.close()
            try:
                await asyncio.wait_for(writer.wait_closed(), timeout=1.0)
            except (asyncio.TimeoutError, OSError, ConnectionError, ssl.SSLError):
                pass
            await server.assert_stopped(port, expected_exit=1)


if __name__ == "__main__":
    unittest.main()
