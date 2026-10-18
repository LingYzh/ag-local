from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
from pathlib import Path
import queue
import socket
import ssl
import subprocess
import sys
import tempfile
from io import StringIO
from types import MappingProxyType
import unittest
from unittest.mock import patch


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from v5_server.business import h05_tls_base_probe as base_probe
from v5_server.business import h05_tls_captcha_bridge as probe
from v5_server.business import h05_tls_resources_probe as resources_probe


INSTANCE = "synthetic-captcha-bridge-test-instance"
MANIFEST_SHA256 = "f" * 64
OPENSSL = Path(r"C:\Program Files\Git\usr\bin\openssl.exe")
RESOURCE_INDEX = bytes(range(64))
PHONE_SENTINEL = "PHONE-SENTINEL-13800000000"
PASSWORD_SENTINEL = "PASSWORD-SENTINEL-9f4a2c"


def _reserve_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as candidate:
        candidate.bind(("127.0.0.1", 0))
        return candidate.getsockname()[1]


def _request(request_line: str, headers: list[tuple[str, str]], body: bytes = b"") -> bytes:
    lines = [request_line]
    lines.extend(f"{name}: {value}" for name, value in headers)
    return ("\r\n".join(lines) + "\r\n\r\n").encode("ascii") + body


def _response_body(raw: bytes) -> bytes:
    if b"\r\n\r\n" not in raw:
        return b""
    return raw.split(b"\r\n\r\n", 1)[1]


def _status(raw: bytes) -> bytes:
    return raw.split(b"\r\n", 1)[0]


def _synthetic_certificate(host: str, directory: Path) -> tuple[bytes, bytes]:
    cert_path = directory / f"{host}.pem"
    key_path = directory / f"{host}-key.pem"
    result = subprocess.run(
        [
            str(OPENSSL),
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-keyout",
            str(key_path),
            "-out",
            str(cert_path),
            "-days",
            "2",
            "-sha256",
            "-subj",
            f"/CN={host}",
            "-addext",
            f"subjectAltName=DNS:{host}",
        ],
        cwd=directory,
        capture_output=True,
        check=False,
        timeout=30,
    )
    if result.returncode != 0:
        raise RuntimeError("synthetic TLS certificate generation failed")
    return cert_path.read_bytes(), key_path.read_bytes()


def _synthetic_base_response() -> bytes:
    config = [
        {"key": key, "value": f"synthetic-{key.lower()}"}
        for key in reversed(base_probe.BASE_CONFIG_KEYS)
    ]
    return json.dumps(
        {"errorCode": "0", "data": {"env": "synthetic-env", "config": config}},
        separators=(",", ":"),
    ).encode("utf-8")


def _synthetic_update_item(*, install_item: bool, download_url: str) -> dict:
    item = {
        "createDate": 1760000000,
        "modifyDate": 1760000001,
        "sortWeight": 1,
        "type": "install" if install_item else "noInstall",
        "version": "307" if install_item else "321",
        "versionName": "307" if install_item else "v5.3.1",
        "forceUpdate": install_item,
        "fileSize": 32,
        "disDate": 0,
        "downloadUrl": download_url,
        "platformType": "pc",
        "enableWhiteList": False,
        "enableFullPub": False,
        "enableGrayPub": False,
        "batchId": 1,
    }
    if not install_item:
        item.update(
            {
                "matchedAppVersion": "307",
                "assethash": resources_probe.ASSET_HASH,
                "extraData": json.dumps(
                    {"assethash": resources_probe.ASSET_HASH}, separators=(",", ":")
                ),
            }
        )
    return item


def _synthetic_update_response(port: int) -> bytes:
    return json.dumps(
        {
            "errorCode": "0",
            "data": [
                _synthetic_update_item(
                    install_item=False,
                    download_url=f"http://127.0.0.1:{port}/pc/resources/",
                ),
                _synthetic_update_item(
                    install_item=True, download_url="https://synthetic.invalid/install.bin"
                ),
            ],
        },
        separators=(",", ":"),
    ).encode("utf-8")


def _synthetic_captcha_response() -> tuple[bytes, str, str]:
    captcha_id = "1234567890abcdef1234567890abcdef"
    challenge = "abcdef1234567890abcdef1234567890"
    value = {
        "errorCode": "0",
        "data": {
            "providerType": "geetest_v3",
            "success": True,
            "clientInitParam": {
                "success": True,
                "captchaId": captcha_id,
                "challenge": challenge,
                "geetestUserId": "0fedcba0987654320fedcba098765432",
                "newFailback": True,
                "offline": False,
            },
        },
    }
    return json.dumps(value, separators=(",", ":")).encode("utf-8"), captcha_id, challenge


def _context(
    port: int,
    certificate_artifacts: dict[str, bytes],
    *,
    response: bytes | None = None,
    page: bytes | None = None,
    config_updates: dict | None = None,
    entry: str | None = None,
    roles: tuple[str, ...] | None = None,
    handlers: tuple[str, ...] | None = None,
    manifest_updates: dict | None = None,
) -> dict:
    base_response = _synthetic_base_response()
    update_response = _synthetic_update_response(port)
    resource_index = RESOURCE_INDEX
    captcha_response = response or _synthetic_captcha_response()[0]
    if page is None:
        page = (REPOSITORY_ROOT / "v5_server" / "business" / "assets" / "local-captcha.html").read_bytes()
    artifact_bytes = {
        "sdk_probe_config": b"",
        "base_tls_certificate_pem": certificate_artifacts["base_tls_certificate_pem"],
        "base_tls_private_key_pem": certificate_artifacts["base_tls_private_key_pem"],
        "open_tls_certificate_pem": certificate_artifacts["open_tls_certificate_pem"],
        "open_tls_private_key_pem": certificate_artifacts["open_tls_private_key_pem"],
        "sdk_base_response": base_response,
        "sdk_update_response": update_response,
        "sdk_resource_index": resource_index,
        "web_tls_certificate_pem": certificate_artifacts["web_tls_certificate_pem"],
        "web_tls_private_key_pem": certificate_artifacts["web_tls_private_key_pem"],
        "sdk_captcha_response": captcha_response,
        "sdk_captcha_page": page,
    }
    config = {
        "format_version": 1,
        "tuple": {"app": 307, "resource": 321, "version": "5.3.1"},
        "mode": probe.MODE,
        "base_certificate_der_sha256": hashlib.sha256(
            ssl.PEM_cert_to_DER_cert(artifact_bytes["base_tls_certificate_pem"].decode("ascii"))
        ).hexdigest(),
        "open_certificate_der_sha256": hashlib.sha256(
            ssl.PEM_cert_to_DER_cert(artifact_bytes["open_tls_certificate_pem"].decode("ascii"))
        ).hexdigest(),
        "base_response_sha256": hashlib.sha256(base_response).hexdigest(),
        "update_response_sha256": hashlib.sha256(update_response).hexdigest(),
        "resource_index_sha256": hashlib.sha256(resource_index).hexdigest(),
        "web_certificate_der_sha256": hashlib.sha256(
            ssl.PEM_cert_to_DER_cert(artifact_bytes["web_tls_certificate_pem"].decode("ascii"))
        ).hexdigest(),
        "captcha_response_sha256": hashlib.sha256(captcha_response).hexdigest(),
        "captcha_page_sha256": hashlib.sha256(page).hexdigest(),
    }
    if config_updates:
        config.update(config_updates)
    artifact_bytes["sdk_probe_config"] = json.dumps(config, separators=(",", ":")).encode("utf-8")
    declared_roles = roles or probe.ARTIFACT_ROLES
    declared_handlers = handlers or probe.HANDLERS
    manifest = {
        "phase": "sdk",
        "entry": probe.ENTRY if entry is None else entry,
        "disabled_phases": list(probe.DISABLED_PHASES),
        "required_roles": list(declared_roles),
        "artifacts": {
            name: {
                "path": f"synthetic-{name}.bin",
                "sha256": hashlib.sha256(raw).hexdigest(),
            }
            for name, raw in artifact_bytes.items()
        },
        "listeners": [{"capability": "sdk", "address": "127.0.0.1", "port": port}],
        "handlers": {"sdk": list(declared_handlers)},
        "cwd": str((REPOSITORY_ROOT / "qa" / "h05").resolve()),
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


class _QueuedInput:
    def __init__(self):
        self._items: queue.Queue[str | None] = queue.Queue()
        self._pending = ""

    def feed(self, value: str) -> None:
        self._items.put(value)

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
    def __init__(self, context: dict, prepared):
        self.context = context
        self.prepared = prepared
        self.control_input = _QueuedInput()
        self.output = StringIO()
        self.stderr = StringIO()
        self.task: asyncio.Task | None = None
        self._line_index = 0
        self._stdin_patch = None
        self._stdout_redirect = None
        self._stderr_redirect = None
        self._loop = None
        self._previous_exception_handler = None
        self._previous_debug = None
        self._baseline_tasks = set()
        self._loop_errors = []
        self._allowed_stderr = ""

    async def __aenter__(self):
        self._loop = asyncio.get_running_loop()
        self._previous_exception_handler = self._loop.get_exception_handler()
        self._previous_debug = self._loop.get_debug()
        self._baseline_tasks = set(asyncio.all_tasks(self._loop))
        self._loop.set_debug(False)
        self._loop.set_exception_handler(self._capture_loop_exception)
        self._stdin_patch = patch.object(resources_probe.sys, "stdin", self.control_input)
        self._stdin_patch.start()
        self._stdout_redirect = contextlib.redirect_stdout(self.output)
        self._stdout_redirect.__enter__()
        self._stderr_redirect = contextlib.redirect_stderr(self.stderr)
        self._stderr_redirect.__enter__()
        self.task = asyncio.create_task(resources_probe.serve(self.context, self.prepared))
        await self.next_event("ready")
        return self

    async def __aexit__(self, exc_type, exc, tb):
        try:
            if self.task is not None and not self.task.done():
                self.send_shutdown()
                await asyncio.wait_for(self.task, timeout=3.0)
            await asyncio.sleep(0)
        finally:
            if self._loop is not None:
                self._loop.set_exception_handler(self._previous_exception_handler)
                self._loop.set_debug(self._previous_debug)
            if self._stderr_redirect is not None:
                self._stderr_redirect.__exit__(None, None, None)
            if self._stdout_redirect is not None:
                self._stdout_redirect.__exit__(None, None, None)
            if self._stdin_patch is not None:
                self._stdin_patch.stop()
        if exc_type is None:
            self.assert_clean()

    def _capture_loop_exception(self, _loop, context):
        self._loop_errors.append(context)

    async def next_event(self, expected: str, timeout: float = 3.0) -> dict:
        deadline = asyncio.get_running_loop().time() + timeout
        while asyncio.get_running_loop().time() < deadline:
            lines = self.output.getvalue().splitlines()
            while self._line_index < len(lines):
                value = json.loads(lines[self._line_index])
                self._line_index += 1
                if value.get("event") == expected:
                    return value
            if self.task is not None and self.task.done():
                break
            await asyncio.sleep(0.005)
        raise AssertionError(f"timed out waiting for {expected!r}")

    def send_shutdown(self) -> None:
        self.control_input.feed(
            json.dumps({"command": "shutdown", "instance": INSTANCE}, separators=(",", ":"))
            + "\n"
        )

    def assert_clean(self) -> None:
        if self._loop_errors:
            messages = [item.get("message", "unhandled loop exception") for item in self._loop_errors]
            raise AssertionError(f"asyncio loop reported unhandled errors: {messages!r}")
        stderr = self.stderr.getvalue()
        if stderr != self._allowed_stderr:
            raise AssertionError(f"unexpected stderr during shutdown: {stderr!r}")
        if self._loop is not None:
            pending = [
                task
                for task in asyncio.all_tasks(self._loop)
                if task not in self._baseline_tasks
                and task is not asyncio.current_task()
                and not task.done()
            ]
            if pending:
                raise AssertionError(f"probe left pending tasks: {[task.get_name() for task in pending]!r}")


async def _open_tls(port: int, connect_host: str, sni_host: str):
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(
        _request(
            f"CONNECT {connect_host}:443 HTTP/1.1",
            [("Host", f"{connect_host}:443")],
        )
    )
    await writer.drain()
    connect_response = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=3.0)
    if not connect_response.startswith(b"HTTP/1.1 200 "):
        writer.close()
        await writer.wait_closed()
        raise AssertionError(f"CONNECT rejected for {connect_host}: {connect_response!r}")
    client_context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    client_context.check_hostname = False
    client_context.verify_mode = ssl.CERT_NONE
    client_context.set_alpn_protocols(["http/1.1"])
    await writer.start_tls(client_context, server_hostname=sni_host, ssl_handshake_timeout=3.0)
    return reader, writer


async def _tls_exchange(port: int, connect_host: str, sni_host: str, request: bytes) -> bytes:
    reader, writer = await _open_tls(port, connect_host, sni_host)
    try:
        writer.write(request)
        await writer.drain()
        return await asyncio.wait_for(reader.read(), timeout=3.0)
    finally:
        writer.close()
        with contextlib.suppress(OSError, ssl.SSLError):
            await writer.wait_closed()


async def _plain_exchange(port: int, request: bytes) -> bytes:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    try:
        writer.write(request)
        await writer.drain()
        return await asyncio.wait_for(reader.read(), timeout=3.0)
    finally:
        writer.close()
        with contextlib.suppress(OSError, ssl.SSLError):
            await writer.wait_closed()


class H05TLSCaptchaBridgeTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        if not OPENSSL.is_file():
            raise unittest.SkipTest("Git for Windows OpenSSL is unavailable")
        temporary_root = REPOSITORY_ROOT / "qa" / "h05"
        temporary_root.mkdir(parents=True, exist_ok=True)
        cls._temporary = tempfile.TemporaryDirectory(
            prefix="captcha-bridge-test-", dir=temporary_root
        )
        cls.fixture_dir = Path(cls._temporary.name)
        certs = {}
        for role, host in (
            ("base", resources_probe.BASE_HOST),
            ("open", resources_probe.OPEN_HOST),
            ("web", probe.WEB_HOST),
        ):
            certificate, private_key = _synthetic_certificate(host, cls.fixture_dir)
            certs[f"{role}_tls_certificate_pem"] = certificate
            certs[f"{role}_tls_private_key_pem"] = private_key
        cls.certificate_artifacts = certs
        cls.page = (
            REPOSITORY_ROOT / "v5_server" / "business" / "assets" / "local-captcha.html"
        ).read_bytes()
        if hashlib.sha256(cls.page).hexdigest() != probe.PINNED_CAPTCHA_PAGE_SHA256:
            raise AssertionError("local captcha test page no longer matches the pinned fixture")

    @classmethod
    def tearDownClass(cls):
        temporary = getattr(cls, "_temporary", None)
        if temporary is not None:
            temporary.cleanup()

    def make_context(self, **kwargs):
        return _context(_reserve_loopback_port(), self.certificate_artifacts, **kwargs)

    def test_extension_response_status_is_declared_and_matches_http_line(self):
        result = resources_probe.ExtensionResult(b"HTTP/1.1 200 OK\r\n\r\n", "captcha-init")
        self.assertEqual(result.status, 200)
        self.assertTrue(resources_probe._extension_response_status_valid(result.response, result.status))
        self.assertTrue(
            resources_probe._extension_response_status_valid(
                b"HTTP/1.1 400 Bad Request\r\n\r\n", 400
            )
        )
        self.assertTrue(
            resources_probe._extension_response_status_valid(
                b"HTTP/1.1 404 Not Found\r\n\r\n", 404
            )
        )
        self.assertFalse(
            resources_probe._extension_response_status_valid(
                b"HTTP/1.1 200 OK\r\n\r\n", 400
            )
        )
        self.assertFalse(
            resources_probe._extension_response_status_valid(
                b"HTTP/1.1 302 Found\r\n\r\n", 302
            )
        )
        self.assertFalse(
            resources_probe._extension_response_status_valid(
                b"HTTP/1.1 400 Bad Request\r\n\r\n", True
            )
        )

    def test_binding_and_artifact_failures_reject_before_listener(self):
        invalid_response, _, _ = _synthetic_captcha_response()
        invalid_response_value = json.loads(invalid_response)
        invalid_response_value["errorCode"] = 0
        cases = [
            ("entry", self.make_context(entry="v5_server.business.wrong"), "h05-entry-binding"),
            (
                "roles",
                self.make_context(roles=probe.ARTIFACT_ROLES[:-1]),
                "h05-artifact-role-set",
            ),
            (
                "handlers",
                self.make_context(handlers=probe.HANDLERS[:-1]),
                "h05-handler-binding",
            ),
            (
                "web-certificate-hash",
                self.make_context(config_updates={"web_certificate_der_sha256": "0" * 64}),
                "h05-web-certificate-hash",
            ),
            (
                "captcha-response-hash",
                self.make_context(config_updates={"captcha_response_sha256": "0" * 64}),
                "h05-captcha-response-hash",
            ),
            (
                "captcha-response-shape",
                self.make_context(
                    response=json.dumps(invalid_response_value, separators=(",", ":")).encode("utf-8")
                ),
                "h05-captcha-response-code",
            ),
            (
                "captcha-page-pin",
                self.make_context(page=self.page + b" "),
                "h05-captcha-page-hash",
            ),
        ]
        for label, context, expected_code in cases:
            with self.subTest(case=label):
                with (
                    patch.object(asyncio, "start_server", side_effect=AssertionError("listener started")) as listener,
                    self.assertRaises(probe.ProbeError) as caught,
                ):
                    probe.prepare(context)
                self.assertEqual(caught.exception.code, expected_code)
                listener.assert_not_called()

    def test_original_resources_entry_keeps_its_config_and_health_schema(self):
        context = self.make_context()
        artifact_bytes = dict(context["artifacts"])
        bridge_config = json.loads(artifact_bytes["sdk_probe_config"])
        old_config_fields = {
            "format_version",
            "tuple",
            "mode",
            "base_certificate_der_sha256",
            "open_certificate_der_sha256",
            "base_response_sha256",
            "update_response_sha256",
            "resource_index_sha256",
        }
        old_config = {key: value for key, value in bridge_config.items() if key in old_config_fields}
        old_config["mode"] = resources_probe.MODE
        artifact_bytes["sdk_probe_config"] = json.dumps(old_config, separators=(",", ":")).encode("utf-8")
        artifact_bytes = {key: artifact_bytes[key] for key in resources_probe.ARTIFACT_ROLES}
        manifest = dict(context["manifest"])
        manifest["entry"] = resources_probe.ENTRY
        manifest["required_roles"] = list(resources_probe.ARTIFACT_ROLES)
        manifest["artifacts"] = {
            name: {
                "path": f"synthetic-{name}.bin",
                "sha256": hashlib.sha256(raw).hexdigest(),
            }
            for name, raw in artifact_bytes.items()
        }
        manifest["handlers"] = {
            "sdk": [
                resources_probe.CONNECT_BASE_HANDLER,
                resources_probe.CONNECT_UPDATE_HANDLER,
                resources_probe.HEALTH_HANDLER,
                resources_probe.BASE_HANDLER,
                resources_probe.UPDATE_HANDLER,
                resources_probe.RESOURCE_HANDLER,
            ]
        }
        legacy_context = {
            **context,
            "manifest": manifest,
            "artifacts": MappingProxyType(artifact_bytes),
        }
        prepared = resources_probe.prepare(legacy_context)
        self.assertIsNone(prepared.extension)
        self.assertEqual(set(prepared.tls_contexts), {"base", "update"})
        health = json.loads(_response_body(resources_probe._health_response(INSTANCE, MANIFEST_SHA256)))
        self.assertEqual(health["mode"], resources_probe.MODE)
        self.assertEqual(
            set(health),
            {
                "instance",
                "manifest_sha256",
                "mode",
                "sdk_passed",
                "business_passed",
                "business_acceptance",
                "hall_passed",
            },
        )

    async def test_captcha_init_page_account_rejection_and_health_over_three_tls_hosts(self):
        context = self.make_context()
        prepared = probe.prepare(context)
        port = prepared.row["port"]
        with self.subTest("prepared extension TLS map is immutable"):
            self.assertEqual(set(prepared.tls_contexts), {"base", "update", "web"})
            self.assertIsInstance(prepared.tls_contexts, MappingProxyType)
        async def run_flow():
            async with _RunningProbe(context, prepared) as running:
                health = await _plain_exchange(
                    port,
                    _request(
                        f"{probe.HEALTH_HANDLER} HTTP/1.1",
                        [("Host", f"127.0.0.1:{port}"), ("X-AGLocal-Instance", INSTANCE)],
                    ),
                )
                health_value = json.loads(_response_body(health))
                self.assertEqual(_status(health), b"HTTP/1.1 200 OK")
                self.assertEqual(health_value["mode"], probe.MODE)
                self.assertFalse(health_value["sdk_passed"])
                self.assertFalse(health_value["business_acceptance"])
                self.assertFalse(health_value["hall_passed"])
                self.assertEqual(
                    health_value["web_certificate_der_sha256"],
                    prepared.extension.web_certificate_der_sha256,
                )
                self.assertEqual(
                    health_value["web_certificate_thumbprint"],
                    prepared.extension.web_certificate_thumbprint,
                )
                self.assertEqual(
                    health_value["captcha_response_sha256"],
                    prepared.extension.captcha_response_sha256,
                )
                self.assertEqual(
                    health_value["captcha_page_sha256"],
                    prepared.extension.captcha_page_sha256,
                )

                base_request = _request(
                    f"GET {resources_probe.BASE_PATH_QUERY} HTTP/1.1",
                    [("Host", resources_probe.BASE_HOST)],
                )
                base_response = await _tls_exchange(
                    port, resources_probe.BASE_HOST, resources_probe.BASE_HOST, base_request
                )
                self.assertEqual(_status(base_response), b"HTTP/1.1 200 OK")
                self.assertIn(b"synthetic-env", _response_body(base_response))

                update_target = (
                    f"{resources_probe.UPDATE_PATH}?platformType=pc&appId={probe.APP_ID}"
                    "&channelId=9&timestamp=1700000000000&nonce=abc123&signature="
                    "0123456789abcdef0123456789abcdef"
                )
                update_response = await _tls_exchange(
                    port,
                    probe.OPEN_HOST,
                    probe.OPEN_HOST,
                    _request(f"GET {update_target} HTTP/1.1", [("Host", probe.OPEN_HOST)]),
                )
                self.assertEqual(_status(update_response), b"HTTP/1.1 200 OK")
                self.assertIn(b"v5.3.1", _response_body(update_response))

                captcha_body = (
                    f"appId={probe.APP_ID}&timestamp=1700000000000&nonce=abc123&"
                    "signature=0123456789abcdef0123456789abcdef"
                ).encode("ascii")
                captcha_response = await _tls_exchange(
                    port,
                    probe.OPEN_HOST,
                    probe.OPEN_HOST,
                    _request(
                        f"POST {probe.CAPTCHA_INIT_PATH} HTTP/1.1",
                        [
                            ("Host", probe.OPEN_HOST),
                            ("Content-Type", "application/x-www-form-urlencoded; charset=UTF-8"),
                            ("Content-Length", str(len(captcha_body))),
                        ],
                        captcha_body,
                    ),
                )
                self.assertEqual(_status(captcha_response), b"HTTP/1.1 200 OK")
                synthetic_response = json.loads(_response_body(captcha_response))
                self.assertEqual(synthetic_response["errorCode"], "0")
                self.assertEqual(synthetic_response["data"]["providerType"], "geetest_v3")
                self.assertTrue(synthetic_response["data"]["clientInitParam"]["success"])
                self.assertEqual(
                    synthetic_response["data"]["clientInitParam"]["captchaId"],
                    prepared.extension.captcha_id,
                )

                query = (
                    f"captchaId={prepared.extension.captcha_id}"
                    f"&challenge={prepared.extension.challenge}&success=true&lang=zh-cn"
                )
                page_response = await _tls_exchange(
                    port,
                    probe.WEB_HOST,
                    probe.WEB_HOST,
                    _request(
                        f"GET {probe.CAPTCHA_PAGE_PATH}?{query} HTTP/1.1",
                        [("Host", probe.WEB_HOST)],
                    ),
                )
                self.assertEqual(_status(page_response), b"HTTP/1.1 200 OK")
                self.assertIn(b"Content-Security-Policy: default-src 'none'", page_response)
                self.assertIn(b"Referrer-Policy: no-referrer", page_response)
                self.assertIn(b"Cache-Control: no-store", page_response)
                self.assertIn(self.page, _response_body(page_response))

                login_body = json.dumps(
                    {
                        "phone": PHONE_SENTINEL,
                        "password": PASSWORD_SENTINEL,
                        "appId": "synthetic-public-app-id",
                    },
                    separators=(",", ":"),
                ).encode("utf-8")
                login_response = await _tls_exchange(
                    port,
                    probe.OPEN_HOST,
                    probe.OPEN_HOST,
                    _request(
                        f"POST {probe.ACCOUNT_LOGIN_PATH} HTTP/1.1",
                        [
                            ("Host", probe.OPEN_HOST),
                            ("Content-Type", "application/json; charset=utf-8"),
                            ("Content-Length", str(len(login_body))),
                        ],
                        login_body,
                    ),
                )
                self.assertEqual(_status(login_response), b"HTTP/1.1 400 Bad Request")
                journal = running.output.getvalue()
                self.assertIn('"event":"sdk_account_login_observed"', journal)
                self.assertIn('"name":"phone","value_type":"string"', journal)
                self.assertIn('"name":"password","value_type":"string"', journal)
                self.assertNotIn(PHONE_SENTINEL, journal)
                self.assertNotIn(PASSWORD_SENTINEL, journal)
                self.assertNotIn(PHONE_SENTINEL.encode("ascii"), _response_body(login_response))
                self.assertNotIn(PASSWORD_SENTINEL.encode("ascii"), _response_body(login_response))
        await run_flow()

    async def test_captcha_init_accepts_bounded_opaque_form_fields_without_auth_claims(self):
        context = self.make_context()
        prepared = probe.prepare(context)
        port = prepared.row["port"]
        forms = [
            (
                b"appId=foreign-public-app-id&timestamp=1700000000&"
                b"nonce=%2B%2F8%3D&signature=opaque%2Fsignature%3Dvalue",
                {
                    "appId_matches_legacy": False,
                    "timestamp_matches_legacy": False,
                    "nonce_matches_legacy": False,
                    "signature_matches_legacy": False,
                },
            ),
            (
                b"appId=second-provider&timestamp=1700000000123&"
                b"nonce=YWJjKysv&signature=provider-signature-with-dashes",
                {
                    "appId_matches_legacy": False,
                    "timestamp_matches_legacy": True,
                    "nonce_matches_legacy": True,
                    "signature_matches_legacy": False,
                },
            ),
        ]

        async def run_checks():
            async with _RunningProbe(context, prepared) as running:
                for body, legacy_checks in forms:
                    response = await _tls_exchange(
                        port,
                        probe.OPEN_HOST,
                        probe.OPEN_HOST,
                        _request(
                            f"POST {probe.CAPTCHA_INIT_PATH} HTTP/1.1",
                            [
                                ("Host", probe.OPEN_HOST),
                                ("Content-Type", "application/x-www-form-urlencoded; charset=utf-8"),
                                ("Content-Length", str(len(body))),
                            ],
                            body,
                        ),
                    )
                    self.assertEqual(_status(response), b"HTTP/1.1 200 OK")
                    self.assertEqual(_response_body(response), prepared.extension.captcha_response)
                    shape = await running.next_event("sdk_captcha_request_shape")
                    self.assertEqual(shape["observation_state"], "parsed")
                    self.assertEqual(
                        [item["name"] for item in shape["field_metadata"]],
                        list(probe.CAPTCHA_FORM_FIELDS),
                    )
                    self.assertTrue(
                        all(0 <= item["length"] <= 129 for item in shape["field_metadata"])
                    )
                    self.assertTrue(
                        all(type(item["decimal"]) is bool for item in shape["field_metadata"])
                    )
                    self.assertTrue(
                        all(type(item["ascii_alnum"]) is bool for item in shape["field_metadata"])
                    )
                    self.assertEqual(shape["legacy_constraint_checks"], legacy_checks)
                    response_event = await running.next_event("extension_response_sent")
                    self.assertEqual(response_event["request_kind"], "captcha-init")
                    self.assertEqual(response_event["http_status"], 200)

                journal = running.output.getvalue()
                for raw_or_decoded_value in (
                    "foreign-public-app-id",
                    "1700000000",
                    "+/8=",
                    "opaque/signature=value",
                    "second-provider",
                    "provider-signature-with-dashes",
                ):
                    self.assertNotIn(raw_or_decoded_value, journal)
                self.assertNotIn('"sdk_passed":true', journal)
        await run_checks()

    async def test_captcha_init_rejects_empty_oversized_control_and_unknown_values(self):
        context = self.make_context()
        prepared = probe.prepare(context)
        port = prepared.row["port"]
        invalid_forms = [
            ("empty", b"appId=&timestamp=1700000000&nonce=abc&signature=opaque"),
            ("blank", b"appId=%20%20&timestamp=1700000000&nonce=abc&signature=opaque"),
            ("control", b"appId=provider&timestamp=1700000000&nonce=abc%0A&signature=opaque"),
            (
                "oversized-value",
                b"appId=provider&timestamp=1700000000&nonce=abc&signature=" + b"x" * 129,
            ),
            (
                "unknown",
                b"appId=provider&timestamp=1700000000&nonce=abc&signature=opaque&"
                b"private_field_sentinel=private-value-sentinel",
            ),
            (
                "duplicate",
                b"appId=provider&appId=second&timestamp=1700000000&nonce=abc&signature=opaque",
            ),
            ("missing", b"appId=provider&timestamp=1700000000&nonce=abc"),
            ("malformed-escape", b"appId=provider&timestamp=1700000000&nonce=%2&signature=opaque"),
        ]

        async def run_checks():
            async with _RunningProbe(context, prepared) as running:
                for case, body in invalid_forms:
                    with self.subTest(case=case):
                        response = await _tls_exchange(
                            port,
                            probe.OPEN_HOST,
                            probe.OPEN_HOST,
                            _request(
                                f"POST {probe.CAPTCHA_INIT_PATH} HTTP/1.1",
                                [
                                    ("Host", probe.OPEN_HOST),
                                    ("Content-Type", "application/x-www-form-urlencoded"),
                                    ("Content-Length", str(len(body))),
                                ],
                                body,
                            ),
                        )
                        self.assertEqual(_status(response), b"HTTP/1.1 400 Bad Request")
                        shape = await running.next_event("sdk_captcha_request_shape")
                        self.assertEqual(shape["observation_state"], "invalid")
                        response_event = await running.next_event("extension_response_sent")
                        self.assertEqual(response_event["request_kind"], "captcha-init")
                        self.assertEqual(response_event["http_status"], 400)

                journal = running.output.getvalue()
                self.assertNotIn("private_field_sentinel", journal)
                self.assertNotIn("private-value-sentinel", journal)
                self.assertNotIn("provider", journal)
        await run_checks()

    async def test_wrong_connect_host_sni_and_page_query_are_rejected(self):
        context = self.make_context()
        prepared = probe.prepare(context)
        port = prepared.row["port"]

        async def run_checks():
            async with _RunningProbe(context, prepared):
                wrong_connect = await _plain_exchange(
                    port,
                    _request(
                        f"CONNECT {probe.CONNECT_WEB_HANDLER.split(' ', 1)[1]} HTTP/1.1",
                        [("Host", "wrong.ys4fun.com:443")],
                    ),
                )
                self.assertEqual(_status(wrong_connect), b"HTTP/1.1 400 Bad Request")

                reader, writer = await asyncio.open_connection("127.0.0.1", port)
                writer.write(
                    _request(
                        f"CONNECT {probe.WEB_AUTHORITY} HTTP/1.1",
                        [("Host", probe.WEB_AUTHORITY)],
                    )
                )
                await writer.drain()
                self.assertTrue((await reader.readuntil(b"\r\n\r\n")).startswith(b"HTTP/1.1 200"))
                wrong_sni = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
                wrong_sni.check_hostname = False
                wrong_sni.verify_mode = ssl.CERT_NONE
                with self.assertRaises((ssl.SSLError, OSError, asyncio.TimeoutError)):
                    await writer.start_tls(wrong_sni, server_hostname=probe.OPEN_HOST, ssl_handshake_timeout=1.0)
                writer.close()
                with contextlib.suppress(OSError, ssl.SSLError):
                    await writer.wait_closed()

                wrong_query = await _tls_exchange(
                    port,
                    probe.WEB_HOST,
                    probe.WEB_HOST,
                    _request(
                        f"GET {probe.CAPTCHA_PAGE_PATH}?captchaId={prepared.extension.captcha_id}"
                        f"&captchaId={prepared.extension.captcha_id}&challenge={prepared.extension.challenge}"
                        "&success=true HTTP/1.1",
                        [("Host", probe.WEB_HOST)],
                    ),
                )
                self.assertEqual(_status(wrong_query), b"HTTP/1.1 400 Bad Request")

                unknown_query = await _tls_exchange(
                    port,
                    probe.WEB_HOST,
                    probe.WEB_HOST,
                    _request(
                        f"GET {probe.CAPTCHA_PAGE_PATH}?captchaId={prepared.extension.captcha_id}"
                        f"&challenge={prepared.extension.challenge}&success=true&external=blocked HTTP/1.1",
                        [("Host", probe.WEB_HOST)],
                    ),
                )
                self.assertEqual(_status(unknown_query), b"HTTP/1.1 400 Bad Request")

                wrong_host = await _tls_exchange(
                    port,
                    probe.WEB_HOST,
                    probe.WEB_HOST,
                    _request(
                        f"GET {probe.CAPTCHA_PAGE_PATH}?captchaId={prepared.extension.captcha_id}"
                        f"&challenge={prepared.extension.challenge}&success=true HTTP/1.1",
                        [("Host", probe.OPEN_HOST)],
                    ),
                )
                self.assertNotEqual(_status(wrong_host), b"HTTP/1.1 200 OK")
        await run_checks()

    async def test_account_login_content_types_and_headers_never_allow_success(self):
        context = self.make_context()
        prepared = probe.prepare(context)
        port = prepared.row["port"]
        body = json.dumps(
            {"phone": PHONE_SENTINEL, "password": PASSWORD_SENTINEL},
            separators=(",", ":"),
        ).encode("utf-8")

        async def send(headers: list[tuple[str, str]], body_bytes: bytes = body) -> bytes:
            return await _tls_exchange(
                port,
                probe.OPEN_HOST,
                probe.OPEN_HOST,
                _request(f"POST {probe.ACCOUNT_LOGIN_PATH} HTTP/1.1", headers, body_bytes),
            )

        async with _RunningProbe(context, prepared) as running:
            accepted_json_charset = await send(
                [
                    ("Host", probe.OPEN_HOST),
                    ("Content-Type", "application/json; charset=utf-8"),
                    ("Content-Length", str(len(body))),
                ]
            )
            self.assertEqual(_status(accepted_json_charset), b"HTTP/1.1 400 Bad Request")

            other_charset = await send(
                [
                    ("Host", probe.OPEN_HOST),
                    ("Content-Type", "application/json; charset=latin-1"),
                    ("Content-Length", str(len(body))),
                ]
            )
            self.assertEqual(_status(other_charset), b"HTTP/1.1 400 Bad Request")

            unsupported_type = await send(
                [
                    ("Host", probe.OPEN_HOST),
                    ("Content-Type", "text/plain"),
                    ("Content-Length", str(len(body))),
                ]
            )
            self.assertEqual(_status(unsupported_type), b"HTTP/1.1 400 Bad Request")

            authorization_after_length = await send(
                [
                    ("Host", probe.OPEN_HOST),
                    ("Content-Type", "application/json"),
                    ("Content-Length", str(len(body))),
                    ("Authorization", "FORBIDDEN-HEADER-SENTINEL"),
                ]
            )
            self.assertEqual(_status(authorization_after_length), b"HTTP/1.1 400 Bad Request")

            duplicate_length = await send(
                [
                    ("Host", probe.OPEN_HOST),
                    ("Content-Type", "application/json"),
                    ("Content-Length", str(len(body))),
                    ("Content-Length", str(len(body))),
                ]
            )
            self.assertEqual(_status(duplicate_length), b"HTTP/1.1 400 Bad Request")
            journal = running.output.getvalue()
            self.assertNotIn(PHONE_SENTINEL, journal)
            self.assertNotIn(PASSWORD_SENTINEL, journal)
            self.assertNotIn("FORBIDDEN-HEADER-SENTINEL", journal)

    async def test_body_timeout_and_truncation_are_refused_and_observed_without_values(self):
        context = self.make_context()
        prepared = probe.prepare(context)
        port = prepared.row["port"]

        async with _RunningProbe(context, prepared) as running:
            timeout_header = _request(
                f"POST {probe.ACCOUNT_LOGIN_PATH} HTTP/1.1",
                [
                    ("Host", probe.OPEN_HOST),
                    ("Content-Type", "application/json"),
                    ("Content-Length", "100"),
                ],
            )
            with patch.object(resources_probe, "REQUEST_TIMEOUT_SECONDS", 0.05):
                timeout_response = await _tls_exchange(
                    port, probe.OPEN_HOST, probe.OPEN_HOST, timeout_header
                )
            self.assertEqual(_status(timeout_response), b"HTTP/1.1 400 Bad Request")
            timeout_event = await running.next_event("sdk_account_login_observed")
            self.assertEqual(timeout_event["observation_state"], "timeout")

            reader, writer = await _open_tls(port, probe.OPEN_HOST, probe.OPEN_HOST)
            partial = json.dumps({"phone": PHONE_SENTINEL}, separators=(",", ":")).encode("utf-8")
            writer.write(
                _request(
                    f"POST {probe.ACCOUNT_LOGIN_PATH} HTTP/1.1",
                    [
                        ("Host", probe.OPEN_HOST),
                        ("Content-Type", "application/json"),
                        ("Content-Length", str(len(partial) + 25)),
                    ],
                    partial,
                )
            )
            await writer.drain()
            writer.close()
            with contextlib.suppress(OSError, ssl.SSLError):
                await writer.wait_closed()
            # Python's SSL StreamReaderProtocol emits this known warning for
            # a clean TLS EOF; the server still observes the truncated body.
            running._allowed_stderr = "returning true from eof_received() has no effect when using ssl\n"
            truncation_event = await running.next_event("sdk_account_login_observed")
            self.assertEqual(truncation_event["observation_state"], "eof")
            journal = running.output.getvalue()
            self.assertNotIn(PHONE_SENTINEL, journal)
            self.assertNotIn(PASSWORD_SENTINEL, journal)

    async def test_shutdown_cancels_a_tls_request_waiting_for_bounded_body(self):
        context = self.make_context()
        prepared = probe.prepare(context)
        port = prepared.row["port"]

        async def run_check():
            async with _RunningProbe(context, prepared) as running:
                reader, writer = await _open_tls(port, probe.OPEN_HOST, probe.OPEN_HOST)
                partial = b"appId=partial"
                writer.write(
                    _request(
                        f"POST {probe.CAPTCHA_INIT_PATH} HTTP/1.1",
                        [
                            ("Host", probe.OPEN_HOST),
                            ("Content-Type", "application/x-www-form-urlencoded"),
                            ("Content-Length", "100"),
                        ],
                        partial,
                    )
                )
                await writer.drain()
                await asyncio.sleep(0.05)
                running.send_shutdown()
                self.assertEqual(await asyncio.wait_for(running.task, timeout=2.0), 0)
                writer.close()
                with contextlib.suppress(OSError, ssl.SSLError):
                    await writer.wait_closed()
        await run_check()
