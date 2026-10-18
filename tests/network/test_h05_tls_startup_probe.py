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

from v5_server.business import h05_tls_base_probe as base_probe
from v5_server.business import h05_tls_startup_probe as probe


INSTANCE = "h05-tls-startup-test-instance"
MANIFEST_SHA256 = "b" * 64
OPENSSL = Path(r"C:\Program Files\Git\usr\bin\openssl.exe")
BODY_SENTINEL = "synthetic-startup-body-sentinel"
HEADER_SENTINEL = "synthetic-auth-header-sentinel"
QUERY_SENTINEL = "A1b2C3d4E5f60718293aBcDeF0123456"


def _reserve_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as candidate:
        candidate.bind(("127.0.0.1", 0))
        return candidate.getsockname()[1]


def _request(request_line: str, headers: list[tuple[str, str]]) -> bytes:
    lines = [request_line]
    lines.extend(f"{name}: {value}" for name, value in headers)
    return ("\r\n".join(lines) + "\r\n\r\n").encode("ascii")


def _exchange_plain_socket(port: int, request: bytes) -> bytes:
    response = bytearray()
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as candidate:
        candidate.settimeout(2.0)
        candidate.connect(("127.0.0.1", port))
        candidate.sendall(request)
        while True:
            try:
                chunk = candidate.recv(4096)
            except (ConnectionResetError, ConnectionAbortedError):
                break
            if not chunk:
                break
            response.extend(chunk)
    return bytes(response)


def _synthetic_base_response() -> bytes:
    config = [
        {"key": name, "value": f"{BODY_SENTINEL}-{name.lower()}"}
        for name in reversed(base_probe.BASE_CONFIG_KEYS)
    ]
    value = {"errorCode": "0", "data": {"env": BODY_SENTINEL, "config": config}}
    return json.dumps(value, separators=(",", ":")).encode("utf-8")


def _synthetic_update_item(*, install_item: bool) -> dict:
    item = {
        "createDate": 1760000000,
        "modifyDate": 1760000001,
        "sortWeight": 1,
        "type": "install" if install_item else "noInstall",
        "version": "307" if install_item else "321",
        "versionName": "307" if install_item else "v5.3.1",
        "forceUpdate": True if install_item else False,
        "fileSize": 32,
        "disDate": 0,
        "downloadUrl": (
            "https://synthetic.invalid/install.bin"
            if install_item
            else "https://synthetic.invalid/no-install.bin"
        ),
        "platformType": "pc",
        "enableWhiteList": False,
        "enableFullPub": False,
        "enableGrayPub": False,
        "batchId": 1,
    }
    if not install_item:
        item["matchedAppVersion"] = "307"
        item["assethash"] = probe.ASSET_HASH
        item["extraData"] = json.dumps(
            {"assethash": probe.ASSET_HASH}, separators=(",", ":")
        )
    return item


def _synthetic_update_response() -> bytes:
    value = {
        "errorCode": "0",
        "data": [
            _synthetic_update_item(install_item=False),
            _synthetic_update_item(install_item=True),
        ],
    }
    return json.dumps(value, separators=(",", ":")).encode("utf-8")


class _QueuedInput:
    """Thread-safe text input for the probe's private control loop."""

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
                line, self._pending = (
                    self._pending[: newline + 1],
                    self._pending[newline + 1 :],
                )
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
        self._previous_debug = self._loop.get_debug()
        self._baseline_tasks = set(asyncio.all_tasks(self._loop))
        self._loop.set_debug(False)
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
                self._loop.set_debug(self._previous_debug)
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
            messages = [
                context.get("message", "unhandled loop exception")
                for context in self._loop_errors
            ]
            raise AssertionError(f"asyncio loop reported unhandled errors: {messages!r}")
        if self.stderr.getvalue():
            raise AssertionError(
                f"unexpected stderr during probe shutdown: {self.stderr.getvalue()!r}"
            )
        if self._loop is not None:
            pending = [
                task
                for task in asyncio.all_tasks(self._loop)
                if task not in self._baseline_tasks
                and task is not asyncio.current_task()
                and not task.done()
            ]
            if pending:
                names = [task.get_name() for task in pending]
                raise AssertionError(f"probe left pending asyncio tasks: {names!r}")

    async def assert_stopped(self, port: int, expected_exit: int):
        if self.task is None:
            raise AssertionError("probe task was not started")
        result = await asyncio.wait_for(self.task, timeout=3.0)
        if result != expected_exit:
            raise AssertionError(f"probe exit code {result}, expected {expected_exit}")
        await asyncio.sleep(0)
        address = ("127.0.0.1", port)
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as candidate:
                candidate.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                try:
                    candidate.bind(address)
                except OSError as error:
                    raise AssertionError(
                        "probe listener remained bound after stopped"
                    ) from error
        else:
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
        raise AssertionError(f"timed out waiting for {expected!r}")

    def send_control(self, command: str, instance: str) -> None:
        self.control_input.feed(
            json.dumps({"command": command, "instance": instance}, separators=(",", ":"))
            + "\n"
        )

    def send_eof(self) -> None:
        self.control_input.feed_eof()


class H05TLSStartupProbeTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        if not OPENSSL.is_file():
            raise unittest.SkipTest("Git for Windows OpenSSL is unavailable")
        cls._openssl_path = OPENSSL
        cls._temporary = tempfile.TemporaryDirectory(prefix="ag-local-h05-startup-test-")
        cls.fixture_dir = Path(cls._temporary.name)
        cls._generate_certificates()
        cls.base_certificate_pem = (cls.fixture_dir / "base.pem").read_bytes()
        cls.base_private_key_pem = (cls.fixture_dir / "base-key.pem").read_bytes()
        cls.open_certificate_pem = (cls.fixture_dir / "open.pem").read_bytes()
        cls.open_private_key_pem = (cls.fixture_dir / "open-key.pem").read_bytes()
        cls.base_response = _synthetic_base_response()
        cls.update_response = _synthetic_update_response()
        cls.resource_index = b"synthetic-sdk-resource-index\x00v1"
        cls._context_id = 0

    @classmethod
    def tearDownClass(cls):
        temporary = getattr(cls, "_temporary", None)
        if temporary is not None:
            temporary.cleanup()

    @classmethod
    def _generate_certificates(cls):
        def openssl(*arguments: str) -> None:
            result = subprocess.run(
                [str(cls._openssl_path), *arguments],
                cwd=cls.fixture_dir,
                capture_output=True,
                check=False,
                timeout=30,
            )
            if result.returncode != 0:
                raise RuntimeError("synthetic startup TLS fixture generation failed")

        root_config = cls.fixture_dir / "root.cnf"
        root_config.write_text(
            "[ req ]\n"
            "prompt = no\n"
            "distinguished_name = dn\n"
            "default_md = sha256\n"
            "\n"
            "[ dn ]\n"
            "CN = AGLocal Synthetic Test Root\n"
            "\n"
            "[ root_ca ]\n"
            "basicConstraints = critical,CA:TRUE\n"
            "keyUsage = critical,keyCertSign,cRLSign\n"
            "subjectKeyIdentifier = hash\n",
            encoding="ascii",
            newline="\n",
        )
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
            str(root_config),
            "-extensions",
            "root_ca",
        )
        for name, host in (("base", probe.BASE_HOST), ("open", probe.OPEN_HOST)):
            config_path = cls.fixture_dir / f"{name}.cnf"
            config_path.write_text(
                "[ req ]\n"
                "prompt = no\n"
                "distinguished_name = dn\n"
                "default_md = sha256\n"
                "req_extensions = server_req\n"
                "\n"
                "[ dn ]\n"
                f"CN = {host}\n"
                "\n"
                "[ server_req ]\n"
                "basicConstraints = critical,CA:FALSE\n"
                "keyUsage = critical,digitalSignature,keyEncipherment\n"
                "extendedKeyUsage = serverAuth\n"
                f"subjectAltName = DNS:{host}\n"
                "\n"
                "[ server_cert ]\n"
                "basicConstraints = critical,CA:FALSE\n"
                "keyUsage = critical,digitalSignature,keyEncipherment\n"
                "extendedKeyUsage = serverAuth\n"
                f"subjectAltName = DNS:{host}\n"
                "subjectKeyIdentifier = hash\n"
                "authorityKeyIdentifier = keyid,issuer\n",
                encoding="ascii",
                newline="\n",
            )
            openssl(
                "req",
                "-new",
                "-newkey",
                "rsa:2048",
                "-nodes",
                "-keyout",
                f"{name}-key.pem",
                "-out",
                f"{name}.csr",
                "-subj",
                f"/CN={host}",
                "-config",
                str(config_path),
            )
            openssl(
                "x509",
                "-req",
                "-in",
                f"{name}.csr",
                "-CA",
                "root.pem",
                "-CAkey",
                "root-key.pem",
                "-CAcreateserial",
                "-out",
                f"{name}.pem",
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
        update_response: bytes | None = None,
        resource_index: bytes | None = None,
        base_certificate_pem: bytes | None = None,
        base_private_key_pem: bytes | None = None,
        open_certificate_pem: bytes | None = None,
        open_private_key_pem: bytes | None = None,
        config_updates: dict | None = None,
        manifest_updates: dict | None = None,
    ) -> dict:
        base_response = cls.base_response if base_response is None else base_response
        update_response = cls.update_response if update_response is None else update_response
        resource_index = cls.resource_index if resource_index is None else resource_index
        base_certificate_pem = (
            cls.base_certificate_pem
            if base_certificate_pem is None
            else base_certificate_pem
        )
        base_private_key_pem = (
            cls.base_private_key_pem
            if base_private_key_pem is None
            else base_private_key_pem
        )
        open_certificate_pem = (
            cls.open_certificate_pem
            if open_certificate_pem is None
            else open_certificate_pem
        )
        open_private_key_pem = (
            cls.open_private_key_pem
            if open_private_key_pem is None
            else open_private_key_pem
        )
        config = {
            "format_version": 1,
            "tuple": {"app": 307, "resource": 321, "version": "5.3.1"},
            "mode": probe.MODE,
            "base_certificate_der_sha256": hashlib.sha256(
                ssl.PEM_cert_to_DER_cert(base_certificate_pem.decode("ascii"))
            ).hexdigest(),
            "open_certificate_der_sha256": hashlib.sha256(
                ssl.PEM_cert_to_DER_cert(open_certificate_pem.decode("ascii"))
            ).hexdigest(),
            "base_response_sha256": hashlib.sha256(base_response).hexdigest(),
            "update_response_sha256": hashlib.sha256(update_response).hexdigest(),
            "resource_index_sha256": hashlib.sha256(resource_index).hexdigest(),
        }
        if config_updates:
            config.update(config_updates)
        config_raw = json.dumps(config, separators=(",", ":")).encode("utf-8")
        artifact_bytes = {
            "sdk_probe_config": config_raw,
            "base_tls_certificate_pem": base_certificate_pem,
            "base_tls_private_key_pem": base_private_key_pem,
            "open_tls_certificate_pem": open_certificate_pem,
            "open_tls_private_key_pem": open_private_key_pem,
            "sdk_base_response": base_response,
            "sdk_update_response": update_response,
            "sdk_resource_index": resource_index,
        }
        context_dir = cls.fixture_dir / f"context-{cls._context_id}"
        cls._context_id += 1
        context_dir.mkdir()
        artifact_specs = {}
        for role, raw in artifact_bytes.items():
            path = context_dir / f"{role}.bin"
            path.write_bytes(raw)
            artifact_specs[role] = {
                "path": str(path.resolve()),
                "sha256": hashlib.sha256(raw).hexdigest(),
            }
        manifest = {
            "phase": "sdk",
            "entry": probe.ENTRY,
            "disabled_phases": list(probe.DISABLED_PHASES),
            "required_roles": list(probe.ARTIFACT_ROLES),
            "artifacts": artifact_specs,
            "listeners": [
                {"capability": "sdk", "address": "127.0.0.1", "port": port}
            ],
            "handlers": {
                "sdk": [
                    probe.CONNECT_BASE_HANDLER,
                    probe.CONNECT_UPDATE_HANDLER,
                    probe.HEALTH_HANDLER,
                    probe.BASE_HANDLER,
                    probe.UPDATE_HANDLER,
                ]
            },
            "cwd": str(context_dir.resolve()),
        }
        if manifest_updates:
            manifest.update(manifest_updates)
        return {
            "manifest": manifest,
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
            except Exception:
                pass

    @staticmethod
    async def _open_connect(port: int, role: str = "base"):
        host = probe.BASE_HOST if role == "base" else probe.OPEN_HOST
        authority = probe.BASE_AUTHORITY if role == "base" else probe.OPEN_AUTHORITY
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection("127.0.0.1", port), timeout=2.0
        )
        writer.write(
            _request(
                f"CONNECT {authority} HTTP/1.1",
                [("Host", authority)],
            )
        )
        await asyncio.wait_for(writer.drain(), timeout=2.0)
        response = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=2.0)
        return reader, writer, response, host

    async def _tls_exchange(
        self,
        port: int,
        request: bytes,
        *,
        role: str = "base",
        server_hostname: str | None = None,
    ) -> tuple[bytes, bytes]:
        reader, writer, connect_response, host = await self._open_connect(port, role)
        self.assertEqual(connect_response, probe.CONNECT_RESPONSE)
        try:
            await asyncio.wait_for(
                writer.start_tls(
                    self._client_context(),
                    server_hostname=server_hostname or host,
                ),
                timeout=3.0,
            )
            ssl_object = writer.transport.get_extra_info("ssl_object")
            certificate_der = ssl_object.getpeercert(binary_form=True)
            writer.write(request)
            await asyncio.wait_for(writer.drain(), timeout=2.0)
            response = await asyncio.wait_for(reader.read(), timeout=3.0)
            return response, certificate_der
        finally:
            writer.close()
            try:
                await asyncio.wait_for(writer.wait_closed(), timeout=2.0)
            except (asyncio.TimeoutError, OSError, ConnectionError, ssl.SSLError):
                pass

    def test_prepare_accepts_exact_sdk_stage_mapping_proxy_and_private_tls_contexts(self):
        context = self._context(_reserve_loopback_port())

        prepared = probe.prepare(context)

        self.assertEqual(
            prepared.row,
            {
                "capability": "sdk",
                "address": "127.0.0.1",
                "port": context["manifest"]["listeners"][0]["port"],
            },
        )
        self.assertEqual(set(prepared.tls_contexts), {"base", "update"})
        self.assertEqual(prepared.tls_contexts["base"].minimum_version, ssl.TLSVersion.TLSv1_2)
        self.assertEqual(prepared.tls_contexts["update"].minimum_version, ssl.TLSVersion.TLSv1_2)
        self.assertEqual(prepared.base_response, context["artifacts"]["sdk_base_response"])
        self.assertEqual(prepared.update_response, context["artifacts"]["sdk_update_response"])
        self.assertEqual(list(Path(context["manifest"]["cwd"]).glob("ag-local-tls-*")), [])
        with self.assertRaises(TypeError):
            context["artifacts"]["sdk_probe_config"] = b"changed"

    def test_prepare_rejects_stage_entry_roles_handlers_and_context_drift(self):
        cases = []
        cases.append(
            (
                "phase",
                self._context(_reserve_loopback_port(), manifest_updates={"phase": "gateway"}),
                "h05-phase-binding",
            )
        )
        cases.append(
            (
                "entry",
                self._context(
                    _reserve_loopback_port(),
                    manifest_updates={"entry": "v5_server.business.h05_tls_base_probe"},
                ),
                "h05-entry-binding",
            )
        )
        wrong_disabled = self._context(_reserve_loopback_port())
        wrong_disabled["manifest"]["disabled_phases"] = [
            "authentication",
            "gateway",
            "initialization",
            "hall",
        ]
        cases.append(("disabled", wrong_disabled, "h05-disabled-phase-binding"))
        wrong_roles = self._context(_reserve_loopback_port())
        wrong_roles["manifest"]["required_roles"][-1] = "sdk_unknown"
        cases.append(("roles", wrong_roles, "h05-artifact-role-set"))
        wrong_handlers = self._context(_reserve_loopback_port())
        wrong_handlers["manifest"]["handlers"]["sdk"].reverse()
        cases.append(("handler-order", wrong_handlers, "h05-handler-binding"))
        wrong_listener = self._context(_reserve_loopback_port())
        wrong_listener["manifest"]["listeners"].append(
            {"capability": "sdk", "address": "127.0.0.1", "port": _reserve_loopback_port()}
        )
        cases.append(("listener-count", wrong_listener, "h05-listener-binding"))
        wrong_hall = self._context(_reserve_loopback_port())
        wrong_hall["hall_passed"] = True
        cases.append(("hall-state", wrong_hall, "h05-context-invalid"))

        for name, context, code in cases:
            with self.subTest(binding=name):
                with self.assertRaises(probe.ProbeError) as caught:
                    probe.prepare(context)
                self.assertEqual(caught.exception.code, code)

    def test_prepare_rejects_certificate_response_index_and_config_mismatches(self):
        wrong_base_cert = self._context(
            _reserve_loopback_port(), config_updates={"base_certificate_der_sha256": "c" * 64}
        )
        wrong_open_cert = self._context(
            _reserve_loopback_port(), config_updates={"open_certificate_der_sha256": "c" * 64}
        )
        wrong_base_response = self._context(
            _reserve_loopback_port(),
            base_response=b'{"errorCode":"0"}',
            config_updates={"base_response_sha256": hashlib.sha256(self.base_response).hexdigest()},
        )
        wrong_update_hash = self._context(
            _reserve_loopback_port(),
            update_response=b'{"errorCode":"0","data":[]}',
            config_updates={"update_response_sha256": hashlib.sha256(self.update_response).hexdigest()},
        )
        wrong_index = self._context(
            _reserve_loopback_port(),
            resource_index=b"synthetic-different-index",
            config_updates={"resource_index_sha256": hashlib.sha256(b"wrong").hexdigest()},
        )
        wrong_mode = self._context(
            _reserve_loopback_port(), config_updates={"mode": "tls-base"}
        )
        wrong_version = self._context(
            _reserve_loopback_port(), config_updates={"format_version": True}
        )
        cases = [
            ("base-cert", wrong_base_cert, "h05-base-certificate-hash"),
            ("open-cert", wrong_open_cert, "h05-open-certificate-hash"),
            ("base-response", wrong_base_response, "h05-base-response-hash"),
            ("update-response", wrong_update_hash, "h05-update-response-hash"),
            ("resource-index", wrong_index, "h05-resource-index-hash"),
            ("mode", wrong_mode, "h05-config-mode"),
            ("version-bool", wrong_version, "h05-config-version"),
        ]
        for name, context, code in cases:
            with self.subTest(binding=name):
                with self.assertRaises(probe.ProbeError) as caught:
                    probe.prepare(context)
                self.assertEqual(caught.exception.code, code)

    def test_prepare_rejects_update_duplicate_nonfinite_and_static_field_drift(self):
        duplicate = b'{"errorCode":"0","errorCode":"0","data":[]}'
        nonfinite_value = {
            "errorCode": "0",
            "data": [
                _synthetic_update_item(install_item=False),
                _synthetic_update_item(install_item=True),
            ],
        }
        nonfinite_value["data"][0]["fileSize"] = float("nan")
        nonfinite = json.dumps(nonfinite_value, separators=(",", ":")).encode("utf-8")
        wrong_version_value = {
            "errorCode": "0",
            "data": [
                _synthetic_update_item(install_item=False),
                _synthetic_update_item(install_item=True),
            ],
        }
        wrong_version_value["data"][0]["version"] = 321
        wrong_version = json.dumps(wrong_version_value, separators=(",", ":")).encode("utf-8")
        wrong_extra_value = {
            "errorCode": "0",
            "data": [
                _synthetic_update_item(install_item=False),
                _synthetic_update_item(install_item=True),
            ],
        }
        wrong_extra_value["data"][0]["extraData"] = '{"assethash":"wrong"}'
        wrong_extra = json.dumps(wrong_extra_value, separators=(",", ":")).encode("utf-8")
        extra_field_value = {
            "errorCode": "0",
            "data": [
                _synthetic_update_item(install_item=False),
                _synthetic_update_item(install_item=True),
            ],
        }
        extra_field_value["data"][1]["assethash"] = "unexpected"
        extra_field = json.dumps(extra_field_value, separators=(",", ":")).encode("utf-8")
        cases = [
            ("duplicate-key", duplicate, "h05-update-response-duplicate-key"),
            ("nonfinite", nonfinite, "h05-update-response-invalid"),
            ("string-version-type", wrong_version, "h05-update-response-item-types"),
            ("extra-data-value", wrong_extra, "h05-update-response-extra-data"),
            ("item-field-set", extra_field, "h05-update-response-item-fields"),
        ]
        for name, response, code in cases:
            with self.subTest(response=name):
                context = self._context(_reserve_loopback_port(), update_response=response)
                with self.assertRaises(probe.ProbeError) as caught:
                    probe.prepare(context)
                self.assertEqual(caught.exception.code, code)

    async def test_two_pinned_tls_hosts_serve_exact_synthetic_bodies_and_log_roles_only(self):
        port = _reserve_loopback_port()
        context = self._context(port)
        prepared = probe.prepare(context)
        async with _RunningProbe(context, prepared) as running:
            self.assertEqual(running.ready["mode"], "tls-startup")
            self.assertEqual(running.ready["manifest_sha256"], MANIFEST_SHA256)
            self.assertFalse(running.ready["sdk_passed"])
            self.assertFalse(running.ready["business_passed"])
            self.assertFalse(running.ready["hall_passed"])

            base_response, base_der = await self._tls_exchange(
                port,
                _request(
                    f"GET {probe.BASE_PATH_QUERY} HTTP/1.1",
                    [("Host", probe.BASE_HOST)],
                ),
                role="base",
            )
            config = json.loads(context["artifacts"]["sdk_probe_config"])
            self.assertEqual(
                hashlib.sha256(base_der).hexdigest(),
                config["base_certificate_der_sha256"],
            )
            self.assertEqual(base_response.split(b"\r\n\r\n", 1)[1], self.base_response)
            self.assertEqual(base_response.split(b"\r\n", 1)[0], b"HTTP/1.1 200 OK")
            self.assertEqual((await running.next_event("base_response_sent"))["role"], "base")

            query = (
                "signature="
                + QUERY_SENTINEL
                + "&nonce=Nonce987&timestamp=1760000000123&channelId=9&appId="
                + "bd2fc85f8ecd35fd13deec46560bb36a&platformType=%70c"
            )
            update_response, open_der = await self._tls_exchange(
                port,
                _request(
                    f"GET {probe.UPDATE_PATH}?{query} HTTP/1.1",
                    [("Host", probe.OPEN_HOST)],
                ),
                role="update",
            )
            self.assertEqual(
                hashlib.sha256(open_der).hexdigest(),
                config["open_certificate_der_sha256"],
            )
            self.assertEqual(update_response.split(b"\r\n\r\n", 1)[1], self.update_response)
            self.assertEqual(update_response.split(b"\r\n", 1)[0], b"HTTP/1.1 200 OK")
            self.assertEqual((await running.next_event("update_response_sent"))["role"], "update")
            self.assertNotIn(probe.BASE_HOST, running.output.getvalue())
            self.assertNotIn(probe.OPEN_HOST, running.output.getvalue())
            self.assertNotIn(QUERY_SENTINEL, running.output.getvalue())
            self.assertNotIn(BODY_SENTINEL, running.output.getvalue())

    async def test_unknown_domain_open_other_path_and_authorization_headers_are_fixed_rejections(self):
        port = _reserve_loopback_port()
        context = self._context(port)
        async with _RunningProbe(context, probe.prepare(context)) as running:
            unknown = await self._exchange_plain(
                port,
                _request(
                    "CONNECT unapproved.example:443 HTTP/1.1",
                    [("Host", "unapproved.example:443")],
                ),
            )
            self.assertEqual(unknown, probe.REFUSAL_RESPONSE)

            not_found, _ = await self._tls_exchange(
                port,
                _request(
                    "GET /mix-sdk-api/pass/game/notice/getCurrent HTTP/1.1",
                    [("Host", probe.OPEN_HOST)],
                ),
                role="update",
            )
            self.assertEqual(not_found, probe.NOT_FOUND_RESPONSE)

            for header_name in ("Cookie", "Authorization", "Proxy-Authorization"):
                with self.subTest(header=header_name):
                    response, _ = await self._tls_exchange(
                        port,
                        _request(
                            f"GET {probe.BASE_PATH_QUERY} HTTP/1.1",
                            [("Host", probe.BASE_HOST), (header_name, HEADER_SENTINEL)],
                        ),
                    )
                    self.assertEqual(response, probe.REFUSAL_RESPONSE)

            self.assertEqual((await running.next_event("request_rejected"))["status"], 400)
            self.assertNotIn("unapproved.example", running.output.getvalue())
            self.assertNotIn(HEADER_SENTINEL, running.output.getvalue())

    async def test_update_query_rejects_duplicates_missing_unknown_malformed_fragment_and_absolute_uri(self):
        port = _reserve_loopback_port()
        context = self._context(port)
        valid = (
            "platformType=pc&appId=bd2fc85f8ecd35fd13deec46560bb36a&channelId=9&"
            "timestamp=1760000000123&nonce=Nonce987&signature="
            + QUERY_SENTINEL
        )
        invalid_targets = {
            "duplicate": f"{probe.UPDATE_PATH}?{valid}&timestamp=1760000000123",
            "missing": f"{probe.UPDATE_PATH}?platformType=pc&appId=bd2fc85f8ecd35fd13deec46560bb36a&channelId=9&timestamp=1760000000123&nonce=Nonce987",
            "unknown": f"{probe.UPDATE_PATH}?{valid}&extra=x",
            "bad-percent": f"{probe.UPDATE_PATH}?platformType=pc&appId=bd2fc85f8ecd35fd13deec46560bb36a&channelId=9&timestamp=1760000000123&nonce=%G0&signature={QUERY_SENTINEL}",
            "fragment": f"{probe.UPDATE_PATH}?{valid}#fragment",
            "absolute-uri": f"https://{probe.OPEN_HOST}{probe.UPDATE_PATH}?{valid}",
            "timestamp-format": f"{probe.UPDATE_PATH}?platformType=pc&appId=bd2fc85f8ecd35fd13deec46560bb36a&channelId=9&timestamp=123&nonce=Nonce987&signature={QUERY_SENTINEL}",
            "nonce-format": f"{probe.UPDATE_PATH}?platformType=pc&appId=bd2fc85f8ecd35fd13deec46560bb36a&channelId=9&timestamp=1760000000123&nonce=bad-nonce&signature={QUERY_SENTINEL}",
            "signature-format": f"{probe.UPDATE_PATH}?platformType=pc&appId=bd2fc85f8ecd35fd13deec46560bb36a&channelId=9&timestamp=1760000000123&nonce=Nonce987&signature=short",
        }
        async with _RunningProbe(context, probe.prepare(context)) as running:
            for name, target in invalid_targets.items():
                with self.subTest(target=name):
                    response, _ = await self._tls_exchange(
                        port,
                        _request(f"GET {target} HTTP/1.1", [("Host", probe.OPEN_HOST)]),
                        role="update",
                    )
                    self.assertEqual(response, probe.REFUSAL_RESPONSE)
            self.assertEqual((await running.next_event("request_rejected"))["status"], 400)
            self.assertNotIn(QUERY_SENTINEL, running.output.getvalue())

    async def test_nonzero_content_length_and_transfer_encoding_are_rejected_without_body_use(self):
        port = _reserve_loopback_port()
        context = self._context(port)
        async with _RunningProbe(context, probe.prepare(context)) as running:
            requests = [
                _request(
                    f"GET {probe.BASE_PATH_QUERY} HTTP/1.1",
                    [("Host", probe.BASE_HOST), ("Content-Length", "1")],
                )
                + HEADER_SENTINEL.encode("ascii"),
                _request(
                    f"GET {probe.BASE_PATH_QUERY} HTTP/1.1",
                    [("Host", probe.BASE_HOST), ("Transfer-Encoding", "chunked")],
                ),
                _request(
                    f"GET {probe.UPDATE_PATH}?platformType=pc HTTP/1.1",
                    [("Host", probe.OPEN_HOST), ("TE", "trailers")],
                ),
            ]
            for request in requests:
                response, _ = await self._tls_exchange(port, request)
                self.assertEqual(response, probe.REFUSAL_RESPONSE)
            self.assertEqual((await running.next_event("request_rejected"))["status"], 400)
            self.assertNotIn(HEADER_SENTINEL, running.output.getvalue())

    async def test_wrong_sni_is_rejected_by_connect_host_context(self):
        port = _reserve_loopback_port()
        context = self._context(port)
        async with _RunningProbe(context, probe.prepare(context)) as running:
            _reader, writer, connect_response, _ = await self._open_connect(port, "base")
            self.assertEqual(connect_response, probe.CONNECT_RESPONSE)
            try:
                with self.assertRaises((ssl.SSLError, ConnectionError, asyncio.TimeoutError)):
                    await asyncio.wait_for(
                        writer.start_tls(
                            self._client_context(), server_hostname=probe.OPEN_HOST
                        ),
                        timeout=3.0,
                    )
            finally:
                writer.close()
                try:
                    await asyncio.wait_for(writer.wait_closed(), timeout=2.0)
                except (asyncio.TimeoutError, OSError, ConnectionError, ssl.SSLError):
                    pass
            failed = await running.next_event("tls_failed")
            self.assertEqual(failed["role"], "base")
            self.assertEqual(failed["connection"], 1)
            self.assertNotIn(probe.OPEN_HOST, running.output.getvalue())

    async def test_private_health_and_status_report_startup_mode_with_false_acceptance_flags(self):
        port = _reserve_loopback_port()
        context = self._context(port)
        async with _RunningProbe(context, probe.prepare(context)) as running:
            health = await self._exchange_plain(
                port,
                _request(
                    f"GET {probe.HEALTH_PATH} HTTP/1.1",
                    [
                        ("Host", f"127.0.0.1:{port}"),
                        ("X-AGLocal-Instance", INSTANCE),
                    ],
                ),
            )
            body = json.loads(health.split(b"\r\n\r\n", 1)[1])
            self.assertEqual(body["mode"], "tls-startup")
            self.assertEqual(body["instance"], INSTANCE)
            self.assertEqual(body["manifest_sha256"], MANIFEST_SHA256)
            self.assertFalse(body["sdk_passed"])
            self.assertFalse(body["business_passed"])
            self.assertFalse(body["business_acceptance"])
            self.assertFalse(body["hall_passed"])

            running.send_control("status", INSTANCE)
            status = await running.next_event("status")
            self.assertEqual(status["mode"], "tls-startup")
            self.assertFalse(status["sdk_passed"])
            self.assertFalse(status["business_passed"])
            self.assertFalse(status["business_acceptance"])
            self.assertFalse(status["hall_passed"])
            running.send_control("shutdown", INSTANCE)
            await running.assert_stopped(port, 0)

    async def test_shutdown_during_tls_handshake_cancels_connection_before_releasing_port(self):
        port = _reserve_loopback_port()
        context = self._context(port)
        async with _RunningProbe(context, probe.prepare(context)) as running:
            _reader, writer, connect_response, _ = await self._open_connect(port, "update")
            self.assertEqual(connect_response, probe.CONNECT_RESPONSE)
            running.send_control("shutdown", INSTANCE)
            await running.assert_stopped(port, 0)
            writer.close()
            try:
                await asyncio.wait_for(writer.wait_closed(), timeout=2.0)
            except (asyncio.TimeoutError, OSError, ConnectionError, ssl.SSLError):
                pass

    async def test_peer_disconnect_and_request_header_timeout_are_cleaned(self):
        port = _reserve_loopback_port()
        context = self._context(port)
        async with _RunningProbe(context, probe.prepare(context)) as running:
            _reader, writer, connect_response, _ = await self._open_connect(port, "base")
            self.assertEqual(connect_response, probe.CONNECT_RESPONSE)
            writer.close()
            try:
                await asyncio.wait_for(writer.wait_closed(), timeout=2.0)
            except (asyncio.TimeoutError, OSError, ConnectionError, ssl.SSLError):
                pass
            self.assertEqual((await running.next_event("tls_failed"))["role"], "base")

            _reader, writer, connect_response, host = await self._open_connect(port, "update")
            self.assertEqual(connect_response, probe.CONNECT_RESPONSE)
            await asyncio.wait_for(
                writer.start_tls(self._client_context(), server_hostname=host), timeout=3.0
            )
            rejected = await running.next_event(
                "request_rejected", timeout=probe.REQUEST_TIMEOUT_SECONDS + 3.0
            )
            self.assertEqual(rejected["status"], 400)
            self.assertEqual(rejected["role"], "update")
            writer.close()
            try:
                await asyncio.wait_for(writer.wait_closed(), timeout=2.0)
            except (asyncio.TimeoutError, OSError, ConnectionError, ssl.SSLError):
                pass
            running.send_control("shutdown", INSTANCE)
            await running.assert_stopped(port, 0)

    async def test_tls_handshake_timeout_is_bounded_and_clean(self):
        port = _reserve_loopback_port()
        context = self._context(port)
        async with _RunningProbe(context, probe.prepare(context)) as running:
            _reader, writer, connect_response, _ = await self._open_connect(port, "update")
            self.assertEqual(connect_response, probe.CONNECT_RESPONSE)
            failed = await running.next_event(
                "tls_failed", timeout=probe.TLS_HANDSHAKE_TIMEOUT_SECONDS + 3.0
            )
            self.assertEqual(failed["role"], "update")
            writer.close()
            try:
                await asyncio.wait_for(writer.wait_closed(), timeout=2.0)
            except (asyncio.TimeoutError, OSError, ConnectionError, ssl.SSLError):
                pass
            running.send_control("shutdown", INSTANCE)
            await running.assert_stopped(port, 0)

    async def test_control_eof_stops_with_failure_exit_and_releases_port(self):
        port = _reserve_loopback_port()
        context = self._context(port)
        async with _RunningProbe(context, probe.prepare(context)) as running:
            running.send_eof()
            eof = await running.next_event("control_eof")
            self.assertEqual(eof["code"], "control-input-closed")
            await running.assert_stopped(port, 1)

    async def test_four_connection_limit_rejects_the_next_connect(self):
        port = _reserve_loopback_port()
        context = self._context(port)
        async with _RunningProbe(context, probe.prepare(context)) as running:
            held = []
            for _ in range(probe.MAX_CONCURRENT_CONNECTIONS):
                reader, writer, response, _ = await self._open_connect(port, "base")
                self.assertEqual(response, probe.CONNECT_RESPONSE)
                held.append((reader, writer))
            rejected = await asyncio.to_thread(
                _exchange_plain_socket, port, _connect_request_for_test()
            )
            self.assertEqual(rejected, probe.REFUSAL_RESPONSE)
            running.send_control("shutdown", INSTANCE)
            await asyncio.wait_for(running.task, timeout=3.0)
            for _reader, writer in held:
                writer.close()
                try:
                    await asyncio.wait_for(writer.wait_closed(), timeout=2.0)
                except Exception:
                    pass
            await running.assert_stopped(port, 0)


def _connect_request_for_test() -> bytes:
    return _request(
        f"CONNECT {probe.BASE_AUTHORITY} HTTP/1.1",
        [("Host", probe.BASE_AUTHORITY)],
    )


if __name__ == "__main__":
    unittest.main()
