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
import time
from contextlib import redirect_stderr
from io import StringIO
from types import MappingProxyType
from urllib.parse import urlencode
import unittest
from unittest.mock import AsyncMock, patch
import uuid

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from v5_server.business import h05_tls_mix_login as login
from v5_server.business import h05_tls_resources_probe as resources_probe
from v5_server.business import h05_tls_token_login as token_login
from v5_server.business import local_mix_identity as mix_module
from v5_server.business import local_sdk_cache_seed as seed_module


INSTANCE = "synthetic-mix-login-test-instance"
MANIFEST_SHA256 = "f" * 64
OPENSSL = Path(r"C:\Program Files\Git\usr\bin\openssl.exe")
RESOURCE_INDEX = bytes(range(96))
APP_ID = "a" * 32
SIGNATURE = "d" * 32
SENTINEL = "synthetic-secret-value-never-export-this"
MIX_ID = 2_456_789_123


def _reserve_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as candidate:
        candidate.bind(("127.0.0.1", 0))
        return candidate.getsockname()[1]


def _request(request_line: str, headers: list[tuple[str, str]], body: bytes = b"") -> bytes:
    lines = [request_line]
    lines.extend(f"{name}: {value}" for name, value in headers)
    return ("\r\n".join(lines) + "\r\n\r\n").encode("ascii") + body


def _body(response: bytes) -> bytes:
    return response.split(b"\r\n\r\n", 1)[1] if b"\r\n\r\n" in response else b""


def _status(response: bytes) -> int:
    return int(response.split(b" ", 2)[1])


def _synthetic_certificate(host: str, directory: Path) -> tuple[bytes, bytes]:
    cert_path = directory / f"{host}.pem"
    key_path = directory / f"{host}-key.pem"
    result = subprocess.run(
        [
            str(OPENSSL), "req", "-x509", "-newkey", "rsa:2048", "-nodes",
            "-keyout", str(key_path), "-out", str(cert_path), "-days", "2",
            "-sha256", "-subj", f"/CN={host}", "-addext",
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
    values = [
        {"key": key, "value": f"synthetic-{key.lower()}"}
        for key in reversed(resources_probe._base.BASE_CONFIG_KEYS)
    ]
    return json.dumps(
        {"errorCode": "0", "data": {"env": "synthetic-env", "config": values}},
        separators=(",", ":"),
    ).encode("utf-8")


def _synthetic_update_item(*, install_item: bool, download_url: str) -> dict:
    item = {
        "createDate": 1760000000, "modifyDate": 1760000001, "sortWeight": 1,
        "type": "install" if install_item else "noInstall",
        "version": "307" if install_item else "321",
        "versionName": "307" if install_item else "v5.3.1",
        "forceUpdate": install_item, "fileSize": 32, "disDate": 0,
        "downloadUrl": download_url, "platformType": "pc",
        "enableWhiteList": False, "enableFullPub": False,
        "enableGrayPub": False, "batchId": 1,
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
                    install_item=True,
                    download_url="https://synthetic.invalid/install.bin",
                ),
            ],
        },
        separators=(",", ":"),
    ).encode("utf-8")


def _make_seed(*, created_ms: int | None = None, prefix: str = "c"):
    return seed_module.make_seed(
        clock_ms=time.time_ns() // 1_000_000 if created_ms is None else created_ms,
        token_factory=lambda: prefix * 32,
        id_factory=lambda: 123456789012345678,
        seed_id_factory=lambda: uuid.UUID("2aa7dc86-8cb6-4e04-a868-cda7cd018444"),
    )


def _make_identity(seed, *, created_ms: int | None = None, prefix: str = "e"):
    seed_hash = hashlib.sha256(seed_module.serialize_seed(seed)).hexdigest()
    return mix_module.make_identity(
        seed,
        seed_hash,
        clock_ms=time.time_ns() // 1_000_000 if created_ms is None else created_ms,
        token_factory=lambda: prefix * 32,
        id_factory=lambda: MIX_ID,
        identity_id_factory=lambda: uuid.UUID("8c25f5c1-4a44-4383-a0eb-f14a3cabfe03"),
    )


def _context(
    port: int,
    certificate_artifacts: dict[str, bytes],
    *,
    seed_bytes: bytes | None = None,
    identity_bytes: bytes | None = None,
    response_bytes: bytes | None = None,
    config_updates: dict | None = None,
    entry: str | None = None,
    roles: tuple[str, ...] | None = None,
    handlers: tuple[str, ...] | None = None,
    manifest_updates: dict | None = None,
) -> dict:
    if seed_bytes is None:
        seed_bytes = seed_module.serialize_seed(_make_seed())
    local_seed = seed_module.parse_seed(seed_bytes)
    if identity_bytes is None:
        identity_bytes = mix_module.serialize_identity(_make_identity(local_seed))
    if response_bytes is None:
        response_bytes = login.token_response_bytes(local_seed)
    base_response = _synthetic_base_response()
    update_response = _synthetic_update_response(port)
    artifact_bytes = {
        "sdk_probe_config": b"",
        "base_tls_certificate_pem": certificate_artifacts["base_tls_certificate_pem"],
        "base_tls_private_key_pem": certificate_artifacts["base_tls_private_key_pem"],
        "open_tls_certificate_pem": certificate_artifacts["open_tls_certificate_pem"],
        "open_tls_private_key_pem": certificate_artifacts["open_tls_private_key_pem"],
        "sdk_base_response": base_response,
        "sdk_update_response": update_response,
        "sdk_resource_index": RESOURCE_INDEX,
        "local_sdk_cache_seed": seed_bytes,
        "sdk_token_response": response_bytes,
        "local_mix_identity": identity_bytes,
    }
    config = {
        "format_version": 1,
        "tuple": {"app": 307, "resource": 321, "version": "5.3.1"},
        "mode": login.MODE,
        "base_certificate_der_sha256": hashlib.sha256(
            ssl.PEM_cert_to_DER_cert(artifact_bytes["base_tls_certificate_pem"].decode("ascii"))
        ).hexdigest(),
        "open_certificate_der_sha256": hashlib.sha256(
            ssl.PEM_cert_to_DER_cert(artifact_bytes["open_tls_certificate_pem"].decode("ascii"))
        ).hexdigest(),
        "base_response_sha256": hashlib.sha256(base_response).hexdigest(),
        "update_response_sha256": hashlib.sha256(update_response).hexdigest(),
        "resource_index_sha256": hashlib.sha256(RESOURCE_INDEX).hexdigest(),
        "local_sdk_cache_seed_sha256": hashlib.sha256(seed_bytes).hexdigest(),
        "sdk_token_response_sha256": hashlib.sha256(response_bytes).hexdigest(),
        "local_mix_identity_sha256": hashlib.sha256(identity_bytes).hexdigest(),
    }
    if config_updates:
        config.update(config_updates)
    artifact_bytes["sdk_probe_config"] = json.dumps(
        config, separators=(",", ":")
    ).encode("utf-8")
    declared_roles = roles or login.ARTIFACT_ROLES
    declared_handlers = handlers or login.HANDLERS
    manifest = {
        "phase": "sdk",
        "entry": login.ENTRY if entry is None else entry,
        "disabled_phases": list(login.DISABLED_PHASES),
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
        "cwd": str(REPOSITORY_ROOT.resolve()),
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

    def feed(self, value: str) -> None:
        self._items.put(value)

    def readline(self, _size: int = -1) -> str:
        item = self._items.get()
        return "" if item is None else item


class _RunningService:
    def __init__(self, context: dict, prepared):
        self.context = context
        self.prepared = prepared
        self.control_input = _QueuedInput()
        self.output = StringIO()
        self.task: asyncio.Task | None = None
        self._line_index = 0
        self._stdin_patch = None
        self._redirect = None

    async def __aenter__(self):
        self._stdin_patch = patch.object(resources_probe.sys, "stdin", self.control_input)
        self._stdin_patch.start()
        self._redirect = contextlib.redirect_stdout(self.output)
        self._redirect.__enter__()
        self.task = asyncio.create_task(resources_probe.serve(self.context, self.prepared))
        await self.next_event("ready")
        return self

    async def __aexit__(self, exc_type, exc, tb):
        try:
            if self.task is not None and not self.task.done():
                self.control_input.feed(
                    json.dumps(
                        {"command": "shutdown", "instance": INSTANCE}, separators=(",", ":")
                    )
                    + "\n"
                )
                await asyncio.wait_for(self.task, timeout=3.0)
        finally:
            if self._redirect is not None:
                self._redirect.__exit__(None, None, None)
            if self._stdin_patch is not None:
                self._stdin_patch.stop()

    async def next_event(self, expected: str) -> dict:
        deadline = asyncio.get_running_loop().time() + 3.0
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


async def _tls_exchange(
    port: int, request: bytes, *, host: str | None = None, connect_host: str | None = None
) -> bytes:
    host = resources_probe.OPEN_HOST if host is None else host
    connect_host = host if connect_host is None else connect_host
    authority = f"{connect_host}:443"
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    try:
        writer.write(_request(f"CONNECT {authority} HTTP/1.1", [("Host", authority)]))
        await writer.drain()
        connect_response = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=3.0)
        if not connect_response.startswith(b"HTTP/1.1 200 "):
            raise AssertionError("loopback TLS CONNECT was rejected")
        client_context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        client_context.check_hostname = False
        client_context.verify_mode = ssl.CERT_NONE
        client_context.set_alpn_protocols(["http/1.1"])
        await writer.start_tls(client_context, server_hostname=host, ssl_handshake_timeout=3.0)
        writer.write(request)
        await writer.drain()
        return await asyncio.wait_for(reader.read(), timeout=3.0)
    finally:
        writer.close()
        with contextlib.suppress(OSError, ssl.SSLError, ConnectionError):
            await writer.wait_closed()


async def _plain_exchange(port: int, request: bytes) -> bytes:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    try:
        writer.write(request)
        await writer.drain()
        return await asyncio.wait_for(reader.read(), timeout=3.0)
    finally:
        writer.close()
        with contextlib.suppress(OSError, ssl.SSLError, ConnectionError):
            await writer.wait_closed()


def _channel_json(seed, *, mutate=None) -> str:
    response = login.build_channel_response(seed)
    if mutate is not None:
        mutate(response)
    return json.dumps(response, ensure_ascii=True, separators=(",", ":"))


def _mix_form(
    seed,
    *,
    channel_json: str | None = None,
    app_id: str = APP_ID,
    channel_id: str = "9",
    timestamp_ms: int | None = None,
    nonce: str = "Ab12Cd",
    signature: str = SIGNATURE,
) -> bytes:
    timestamp_ms = time.time_ns() // 1_000_000 if timestamp_ms is None else timestamp_ms
    values = {
        "appId": app_id,
        "channelId": channel_id,
        "timestamp": str(timestamp_ms),
        "nonce": nonce,
        "signature": signature,
        "channelLoginRespInfo": _channel_json(seed) if channel_json is None else channel_json,
    }
    return urlencode(values).encode("ascii")


def _mix_request(
    body: bytes,
    *,
    target: str | None = None,
    content_type: str = "application/x-www-form-urlencoded",
    extra_headers: list[tuple[str, str]] | None = None,
) -> bytes:
    target = login.MIX_LOGIN_PATH if target is None else target
    headers = [
        ("Host", resources_probe.OPEN_HOST),
        ("Content-Type", content_type),
        ("Content-Length", str(len(body))),
    ]
    if extra_headers:
        headers.extend(extra_headers)
    return _request(f"POST {target} HTTP/1.1", headers, body)


class H05TLSMixLoginTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        if not OPENSSL.is_file():
            raise unittest.SkipTest("Git for Windows OpenSSL is unavailable")
        cls._temporary = tempfile.TemporaryDirectory(
            prefix="mix-login-test-", dir=str(REPOSITORY_ROOT)
        )
        cls.fixture_dir = Path(cls._temporary.name)
        certificates = {}
        for role, host in (("base", resources_probe.BASE_HOST), ("open", resources_probe.OPEN_HOST)):
            certificate, private_key = _synthetic_certificate(host, cls.fixture_dir)
            certificates[f"{role}_tls_certificate_pem"] = certificate
            certificates[f"{role}_tls_private_key_pem"] = private_key
        cls.certificate_artifacts = certificates

    @classmethod
    def tearDownClass(cls):
        temporary = getattr(cls, "_temporary", None)
        if temporary is not None:
            temporary.cleanup()

    def make_context(self, **kwargs):
        return _context(_reserve_loopback_port(), self.certificate_artifacts, **kwargs)

    def test_prepare_binds_new_entry_roles_handlers_and_identity(self):
        seed = _make_seed()
        identity_bytes = mix_module.serialize_identity(_make_identity(seed))
        context = self.make_context(
            seed_bytes=seed_module.serialize_seed(seed), identity_bytes=identity_bytes
        )
        self.assertEqual(login.MODE, "tls-mix-login")
        self.assertEqual(login.ENTRY, "v5_server.business.h05_tls_mix_login")
        self.assertEqual(len(login.ARTIFACT_ROLES), 11)
        self.assertEqual(len(login.CONFIG_FIELDS), 11)
        self.assertEqual(len(login.HANDLERS), 10)
        self.assertEqual(login.HANDLERS[7], token_login.MIX_LOGIN_GET_HANDLER)
        self.assertEqual(login.HANDLERS[8], login.MIX_LOGIN_POST_HANDLER)
        self.assertTrue(login.MIX_LOGIN_POST_HANDLER.startswith("POST "))
        self.assertEqual(set(context["artifacts"]), set(login.ARTIFACT_ROLES))
        self.assertEqual(context["manifest"]["entry"], login.ENTRY)
        self.assertEqual(context["manifest"]["handlers"]["sdk"], list(login.HANDLERS))
        self.assertEqual(
            context["manifest"]["disabled_phases"],
            ["gateway", "authentication", "initialization", "hall"],
        )
        prepared = login.prepare(context)
        self.assertIsInstance(prepared.extension, login._MixLoginExtension)
        self.assertEqual(
            prepared.extension.local_mix_identity_sha256,
            hashlib.sha256(identity_bytes).hexdigest(),
        )
        self.assertEqual(login.build_token_response, token_login.build_token_response)
        self.assertEqual(login.token_response_bytes, token_login.token_response_bytes)

        bad_contexts = [
            (self.make_context(entry=token_login.ENTRY), "h05-entry-binding"),
            (self.make_context(roles=token_login.ARTIFACT_ROLES), "h05-artifact-role-set"),
            (self.make_context(handlers=token_login.HANDLERS), "h05-handler-binding"),
            (
                self.make_context(config_updates={"mode": token_login.MODE}),
                "h05-config-mode",
            ),
            (
                self.make_context(config_updates={"local_mix_identity_sha256": "0" * 64}),
                "h05-local-mix-identity-hash",
            ),
        ]
        for bad_context, expected_code in bad_contexts:
            with self.subTest(code=expected_code):
                with self.assertRaises(login.ProbeError) as caught:
                    login.prepare(bad_context)
                self.assertEqual(caught.exception.code, expected_code)

        foreign_seed = _make_seed(prefix="f")
        foreign_identity = _make_identity(foreign_seed)
        foreign_context = self.make_context(
            identity_bytes=mix_module.serialize_identity(foreign_identity)
        )
        with self.assertRaises(login.ProbeError) as caught:
            login.prepare(foreign_context)
        self.assertEqual(caught.exception.code, "h05-local-mix-identity-invalid")

        stale_identity = _make_identity(
            seed,
            created_ms=time.time_ns() // 1_000_000 - login.MAX_MIX_IDENTITY_AGE_MS - 1,
        )
        stale_context = self.make_context(
            seed_bytes=seed_module.serialize_seed(seed),
            identity_bytes=mix_module.serialize_identity(stale_identity),
        )
        with self.assertRaises(login.ProbeError) as caught:
            login.prepare(stale_context)
        self.assertEqual(caught.exception.code, "h05-local-mix-identity-window")

    def test_opt_in_startup_lease_keeps_old_pins_ephemeral_and_finite(self):
        startup_ms = 1_850_000_000_000
        old_created_ms = startup_ms - login.MAX_SEED_AGE_MS - 1
        seed = _make_seed(created_ms=old_created_ms, prefix="7")
        identity = _make_identity(seed, created_ms=old_created_ms, prefix="8")
        seed_bytes = seed_module.serialize_seed(seed)
        identity_bytes = mix_module.serialize_identity(identity)
        context = self.make_context(seed_bytes=seed_bytes, identity_bytes=identity_bytes)
        binding = resources_probe.prepare_context_binding(
            context,
            entry=login.ENTRY,
            artifact_roles=login.ARTIFACT_ROLES,
            handlers=login.HANDLERS,
        )
        pinned_artifacts = dict(context["artifacts"])

        with patch.object(
            login.time, "time_ns", return_value=startup_ms * 1_000_000
        ):
            with self.assertRaises(login.ProbeError) as caught:
                login.prepare_from_binding(context, binding)
            self.assertEqual(caught.exception.code, "h05-local-mix-identity-window")

            prepared = login.prepare_from_binding(
                context, binding, renew_local_login=True
            )

        self.assertIsInstance(prepared.extension, login._MixLoginExtension)
        extension = prepared.extension
        expected_response = mix_module.build_mix_response(
            identity,
            seed,
            hashlib.sha256(seed_bytes).hexdigest(),
        )
        expected_response["data"].update(
            modifyDate=startup_ms,
            expireDate=startup_ms + login.MAX_MIX_IDENTITY_AGE_MS,
        )
        self.assertEqual(json.loads(extension.mix_response), expected_response)
        self.assertEqual(extension.token_response, pinned_artifacts["sdk_token_response"])
        self.assertEqual(dict(context["artifacts"]), pinned_artifacts)
        self.assertEqual(context["artifacts"]["local_sdk_cache_seed"], seed_bytes)
        self.assertEqual(context["artifacts"]["local_mix_identity"], identity_bytes)

    def test_opt_in_startup_lease_rejects_future_seed_and_identity_pins(self):
        startup_ms = 1_850_000_000_000
        future_ms = startup_ms + login.MAX_CLOCK_SKEW_MS + 1

        future_seed = _make_seed(created_ms=future_ms, prefix="5")
        future_seed_identity = _make_identity(
            future_seed, created_ms=startup_ms, prefix="6"
        )
        future_seed_context = self.make_context(
            seed_bytes=seed_module.serialize_seed(future_seed),
            identity_bytes=mix_module.serialize_identity(future_seed_identity),
        )
        future_seed_binding = resources_probe.prepare_context_binding(
            future_seed_context,
            entry=login.ENTRY,
            artifact_roles=login.ARTIFACT_ROLES,
            handlers=login.HANDLERS,
        )

        seed = _make_seed(created_ms=startup_ms, prefix="9")
        future_identity = _make_identity(seed, created_ms=future_ms, prefix="a")
        future_identity_context = self.make_context(
            seed_bytes=seed_module.serialize_seed(seed),
            identity_bytes=mix_module.serialize_identity(future_identity),
        )
        future_identity_binding = resources_probe.prepare_context_binding(
            future_identity_context,
            entry=login.ENTRY,
            artifact_roles=login.ARTIFACT_ROLES,
            handlers=login.HANDLERS,
        )

        boundary_ms = startup_ms + login.MAX_CLOCK_SKEW_MS
        boundary_seed = _make_seed(created_ms=boundary_ms, prefix="b")
        boundary_identity = _make_identity(
            boundary_seed, created_ms=boundary_ms, prefix="c"
        )
        boundary_context = self.make_context(
            seed_bytes=seed_module.serialize_seed(boundary_seed),
            identity_bytes=mix_module.serialize_identity(boundary_identity),
        )
        boundary_binding = resources_probe.prepare_context_binding(
            boundary_context,
            entry=login.ENTRY,
            artifact_roles=login.ARTIFACT_ROLES,
            handlers=login.HANDLERS,
        )

        with patch.object(
            login.time, "time_ns", return_value=startup_ms * 1_000_000
        ):
            for context, binding, code in (
                (future_seed_context, future_seed_binding, "h05-local-seed-window"),
                (
                    future_identity_context,
                    future_identity_binding,
                    "h05-local-mix-identity-window",
                ),
            ):
                with self.subTest(code=code):
                    with self.assertRaises(login.ProbeError) as caught:
                        login.prepare_from_binding(
                            context, binding, renew_local_login=True
                        )
                    self.assertEqual(caught.exception.code, code)

            boundary_prepared = login.prepare_from_binding(
                boundary_context, boundary_binding, renew_local_login=True
            )

        boundary_response = json.loads(boundary_prepared.extension.mix_response)["data"]
        self.assertEqual(boundary_response["createDate"], boundary_ms)
        self.assertEqual(boundary_response["modifyDate"], boundary_ms)
        self.assertEqual(
            boundary_response["expireDate"],
            startup_ms + login.MAX_MIX_IDENTITY_AGE_MS,
        )

    async def test_opt_in_startup_lease_preserves_pinned_mix_checks_until_expiry(self):
        startup_ms = 1_850_000_000_000
        old_created_ms = startup_ms - login.MAX_SEED_AGE_MS - 1
        seed = _make_seed(created_ms=old_created_ms, prefix="d")
        identity = _make_identity(seed, created_ms=old_created_ms, prefix="e")
        context = self.make_context(
            seed_bytes=seed_module.serialize_seed(seed),
            identity_bytes=mix_module.serialize_identity(identity),
        )
        binding = resources_probe.prepare_context_binding(
            context,
            entry=login.ENTRY,
            artifact_roles=login.ARTIFACT_ROLES,
            handlers=login.HANDLERS,
        )
        with patch.object(
            login.time, "time_ns", return_value=startup_ms * 1_000_000
        ):
            prepared = login.prepare_from_binding(
                context, binding, renew_local_login=True
            )

        extension = prepared.extension
        self.assertEqual(
            extension.token_response, context["artifacts"]["sdk_token_response"]
        )

        class _BodyReader:
            def __init__(self, body: bytes):
                self.body = body

            async def readexactly(self, amount: int) -> bytes:
                assert amount == len(self.body)
                return self.body

        async def post_mix(timestamp_ms: int, *, channel_json: str | None = None):
            request = _mix_request(
                _mix_form(seed, timestamp_ms=timestamp_ms, channel_json=channel_json)
            )
            header, separator, body = request.partition(b"\r\n\r\n")
            self.assertTrue(separator)
            return await extension._handle_mix_login(
                _BodyReader(body), header + b"\r\n\r\n"
            )

        with patch.object(
            login.time, "time_ns", return_value=startup_ms * 1_000_000
        ):
            accepted = await post_mix(startup_ms)
            accepted_event = accepted.events[0][1]
            self.assertEqual(accepted.status, 200)
            self.assertTrue(accepted_event["request_contract_matched"])
            self.assertTrue(accepted_event["local_seed_token_matched"])
            self.assertTrue(accepted_event["local_sdk_user_id_matched"])

            wrong_channel = await post_mix(
                startup_ms,
                channel_json=_channel_json(
                    seed,
                    mutate=lambda value: value["data"].__setitem__(
                        "token", "foreign-token"
                    ),
                ),
            )
            self.assertEqual(wrong_channel.status, 400)
            self.assertEqual(
                wrong_channel.events[0][1]["contract_rejection_reason"],
                "sdk-identity-mismatch",
            )

            for timestamp_ms in (
                startup_ms - login.MAX_CLOCK_SKEW_MS - 1,
                startup_ms + login.MAX_CLOCK_SKEW_MS + 1,
            ):
                with self.subTest(timestamp_ms=timestamp_ms):
                    stale_request = await post_mix(timestamp_ms)
                    self.assertEqual(stale_request.status, 400)
                    self.assertEqual(
                        stale_request.events[0][1]["contract_rejection_reason"],
                        "clock-window",
                    )

        expires_ms = startup_ms + login.MAX_MIX_IDENTITY_AGE_MS
        with patch.object(
            login.time, "time_ns", return_value=expires_ms * 1_000_000
        ):
            at_expiry = await post_mix(expires_ms)
        self.assertEqual(at_expiry.status, 200)

        with patch.object(
            login.time, "time_ns", return_value=(expires_ms + 1) * 1_000_000
        ):
            after_expiry = await post_mix(expires_ms + 1)
        self.assertEqual(after_expiry.status, 400)
        self.assertEqual(
            after_expiry.events[0][1]["contract_rejection_reason"],
            "identity-window",
        )

    async def test_health_exposes_exact_eleven_safe_fields(self):
        context = self.make_context()
        prepared = login.prepare(context)
        async with _RunningService(context, prepared):
            health = await _plain_exchange(
                prepared.row["port"],
                _request(
                    f"{resources_probe.HEALTH_HANDLER} HTTP/1.1",
                    [
                        ("Host", f"127.0.0.1:{prepared.row['port']}"),
                        ("X-AGLocal-Instance", INSTANCE),
                    ],
                ),
            )
        value = json.loads(_body(health))
        self.assertEqual(
            set(value),
            {
                "instance", "manifest_sha256", "mode", "sdk_passed", "business_passed",
                "business_acceptance", "hall_passed", "local_sdk_cache_seed_sha256",
                "local_seed_id", "sdk_token_response_sha256", "local_mix_identity_sha256",
            },
        )
        self.assertEqual(value["mode"], login.MODE)
        self.assertFalse(value["sdk_passed"])
        self.assertFalse(value["business_passed"])
        self.assertFalse(value["business_acceptance"])
        self.assertFalse(value["hall_passed"])
        seed = seed_module.parse_seed(context["artifacts"]["local_sdk_cache_seed"])
        self.assertEqual(value["local_seed_id"], seed.seed_id)
        self.assertEqual(
            value["local_mix_identity_sha256"],
            hashlib.sha256(context["artifacts"]["local_mix_identity"]).hexdigest(),
        )

    async def test_loopback_tls_serves_mix_and_preserves_token_policy_and_resources(self):
        seed = _make_seed(prefix="1")
        context = self.make_context(seed_bytes=seed_module.serialize_seed(seed))
        prepared = login.prepare(context)
        mix_body = _mix_form(seed)
        async with _RunningService(context, prepared) as running:
            base_response = await _tls_exchange(
                prepared.row["port"],
                _request(
                    f"GET {resources_probe.BASE_PATH_QUERY} HTTP/1.1",
                    [("Host", resources_probe.BASE_HOST)],
                ),
                host=resources_probe.BASE_HOST,
            )
            update_response = await _tls_exchange(
                prepared.row["port"],
                _request(
                    f"GET {resources_probe.UPDATE_PATH}?platformType=pc&appId=bd2fc85f8ecd35fd13deec46560bb36a&channelId=9&timestamp={time.time_ns() // 1_000_000}&nonce=Ab12Cd&signature={SIGNATURE} HTTP/1.1",
                    [("Host", resources_probe.OPEN_HOST)],
                ),
            )
            resource_response = await _plain_exchange(
                prepared.row["port"],
                _request(
                    f"GET {resources_probe.RESOURCE_PATH} HTTP/1.1",
                    [("Host", f"127.0.0.1:{prepared.row['port']}")],
                ),
            )
            token_body = (
                f"appId={APP_ID}&timestamp={time.time_ns() // 1_000_000}"
                f"&nonce=Ab12Cd&signature={SIGNATURE}&token={seed.sdk_token}"
            ).encode("ascii")
            token_response = await _tls_exchange(
                prepared.row["port"],
                _request(
                    f"POST {login.TOKEN_LOGIN_PATH} HTTP/1.1",
                    [
                        ("Host", resources_probe.OPEN_HOST),
                        ("Content-Type", "application/x-www-form-urlencoded"),
                        ("Content-Length", str(len(token_body))),
                    ],
                    token_body,
                ),
            )
            policy_body = (
                f"appId={APP_ID}&timestamp={time.time_ns() // 1_000_000}"
                f"&nonce=Ab12Cd&signature={SIGNATURE}"
            ).encode("ascii")
            policy_response = await _tls_exchange(
                prepared.row["port"],
                _request(
                    f"POST {login.POLICY_PATH} HTTP/1.1",
                    [
                        ("Host", resources_probe.OPEN_HOST),
                        ("Content-Type", "application/x-www-form-urlencoded"),
                        ("Content-Length", str(len(policy_body))),
                    ],
                    policy_body,
                ),
            )
            mix_response = await _tls_exchange(
                prepared.row["port"], _mix_request(mix_body)
            )
            event = await running.next_event("sdk_mix_login_request_shape")

        self.assertEqual(_status(base_response), 200)
        self.assertEqual(_body(base_response), context["artifacts"]["sdk_base_response"])
        self.assertEqual(_status(update_response), 200)
        self.assertEqual(_body(update_response), context["artifacts"]["sdk_update_response"])
        self.assertEqual(_status(resource_response), 200)
        self.assertEqual(_body(resource_response), RESOURCE_INDEX)
        self.assertEqual(_status(token_response), 200)
        self.assertEqual(_body(token_response), login.token_response_bytes(seed))
        self.assertEqual(_status(policy_response), 200)
        self.assertEqual(
            json.loads(_body(policy_response)),
            json.loads(token_login._policy_response_bytes(login.token_response_bytes(seed))),
        )
        self.assertEqual(_status(mix_response), 200)
        self.assertEqual(_body(mix_response), prepared.extension.mix_response)
        wire_mix_body = _body(mix_response)
        expected_mix_response = mix_module.build_mix_response(
            prepared.extension.local_mix_identity,
            seed,
            hashlib.sha256(context["artifacts"]["local_sdk_cache_seed"]).hexdigest(),
        )
        decoded_mix_response = json.loads(wire_mix_body)
        self.assertEqual(decoded_mix_response, expected_mix_response)
        wire_mix_id = decoded_mix_response["data"]["id"]
        self.assertIs(type(wire_mix_id), int)
        self.assertGreater(wire_mix_id, 2_147_483_647)
        self.assertLessEqual(wire_mix_id, 9_999_999_999)
        self.assertIn(b'"id":' + str(wire_mix_id).encode("ascii") + b",", wire_mix_body)
        self.assertNotIn(b'"id":"' + str(wire_mix_id).encode("ascii") + b'"', wire_mix_body)
        wire_mix_token = decoded_mix_response["data"]["token"]
        self.assertRegex(wire_mix_token, r"\A[0-9a-f]{32}\.[0-9]{10}\Z")
        self.assertEqual(wire_mix_token.rsplit(".", 1)[1], str(wire_mix_id))
        self.assertEqual(
            set(decoded_mix_response["data"]),
            {
                "id", "createDate", "modifyDate", "gameId", "channelId", "channelUserId",
                "token", "expireDate", "enableLogin", "enablePay", "enableNewRole",
                "totalRecharge", "registerFlag", "inviteLimit", "targetChannelId",
            },
        )
        self.assertEqual(
            set(event) - {"connection", "role", "instance", "event"},
            {
                "method", "body_format", "body_bytes", "observation_state",
                "request_contract_matched", "contract_rejection_reason",
                "local_seed_token_matched", "local_sdk_user_id_matched",
                "app_id_authenticated", "signature_authenticated", "response_kind",
            },
        )
        self.assertTrue(event["request_contract_matched"])
        self.assertEqual(event["contract_rejection_reason"], "none")
        self.assertEqual(event["response_kind"], "local-mix-profile")
        self.assertFalse(event["app_id_authenticated"])
        self.assertFalse(event["signature_authenticated"])
        self.assertTrue(event["local_seed_token_matched"])
        self.assertTrue(event["local_sdk_user_id_matched"])
        for private_value in (seed.sdk_token, str(seed.sdk_user_id), "e" * 32, str(MIX_ID)):
            self.assertNotIn(private_value, json.dumps(event))
            self.assertNotIn(private_value, running.output.getvalue())

    async def test_mix_extension_reports_the_mix_login_request_kind(self):
        seed = _make_seed(prefix="4")
        context = self.make_context(seed_bytes=seed_module.serialize_seed(seed))
        prepared = login.prepare(context)
        request = _mix_request(_mix_form(seed))
        header, separator, body = request.partition(b"\r\n\r\n")
        self.assertTrue(separator)

        class _BodyReader:
            async def readexactly(self, amount: int) -> bytes:
                assert amount == len(body)
                return body

        result = await prepared.extension._handle_mix_login(
            _BodyReader(), header + b"\r\n\r\n"
        )
        self.assertEqual(result.request_kind, "mix-login")
        self.assertEqual(result.status, 200)
        self.assertEqual(len(result.events), 1)
        self.assertEqual(result.events[0][0], "sdk_mix_login_request_shape")
        self.assertTrue(result.events[0][1]["request_contract_matched"])

    async def test_mix_rejects_malformed_contracts_without_private_metadata(self):
        seed = _make_seed(prefix="2")
        context = self.make_context(seed_bytes=seed_module.serialize_seed(seed))
        prepared = login.prepare(context)
        valid = _mix_form(seed)
        wrong_shape = _mix_form(
            seed,
            channel_json=json.dumps(
                {"errorCode": "0", "errorMsg": None, "data": {"userId": seed.sdk_user_id}},
                separators=(",", ":"),
            ),
        )
        wrong_user_type = _mix_form(
            seed,
            channel_json=_channel_json(
                seed, mutate=lambda value: value["data"].__setitem__("userId", True)
            ),
        )
        foreign_user = _mix_form(
            seed,
            channel_json=_channel_json(
                seed,
                mutate=lambda value: value["data"].__setitem__(
                    "userId", seed.sdk_user_id + 1
                ),
            ),
        )
        foreign_token = _mix_form(
            seed,
            channel_json=_channel_json(
                seed,
                mutate=lambda value: value["data"].__setitem__("token", "foreign-token"),
            ),
        )
        duplicate_inner = _mix_form(
            seed,
            channel_json='{"errorCode":"0","errorCode":"0","errorMsg":null,"data":{}}',
        )
        deep_value: object = "leaf"
        for _ in range(login._token._MIX_ENVELOPE_MAX_JSON_DEPTH):
            deep_value = {"nested": deep_value}
        too_deep_inner = _mix_form(
            seed,
            channel_json=json.dumps(
                {"errorCode": "0", "errorMsg": None, "data": deep_value},
                separators=(",", ":"),
            ),
        )
        extra_inner = _mix_form(
            seed,
            channel_json=_channel_json(
                seed,
                mutate=lambda value: value["data"].__setitem__("private", SENTINEL),
            ),
        )
        missing_field = b"appId=" + APP_ID.encode("ascii")
        extra_field = valid + b"&private=" + SENTINEL.encode("ascii")
        duplicate_form = valid + b"&appId=" + APP_ID.encode("ascii")
        stale_timestamp = _mix_form(
            seed,
            timestamp_ms=time.time_ns() // 1_000_000 - login.MAX_CLOCK_SKEW_MS - 1,
        )
        bad_app_id = _mix_form(seed, app_id="bad")
        bad_channel_id = _mix_form(seed, channel_id="8")
        bad_nonce = _mix_form(seed, nonce="short")
        bad_signature = _mix_form(seed, signature="A" * 32)
        bad_timestamp = _mix_form(seed, timestamp_ms=123)
        oversized_request = _request(
            f"POST {login.MIX_LOGIN_PATH} HTTP/1.1",
            [
                ("Host", resources_probe.OPEN_HOST),
                ("Content-Type", "application/x-www-form-urlencoded"),
                ("Content-Length", str(login.MAX_BODY_BYTES + 1)),
            ],
        )
        duplicate_length_request = _request(
            f"POST {login.MIX_LOGIN_PATH} HTTP/1.1",
            [
                ("Host", resources_probe.OPEN_HOST),
                ("Content-Type", "application/x-www-form-urlencoded"),
                ("Content-Length", str(len(valid))),
                ("Content-Length", str(len(valid))),
            ],
            valid,
        )
        cases = [
            ("get", _request(f"GET {login.MIX_LOGIN_PATH} HTTP/1.1", [("Host", resources_probe.OPEN_HOST)]), "method"),
            ("query", _mix_request(valid, target=f"{login.MIX_LOGIN_PATH}?x={SENTINEL}"), "query"),
            ("empty-query", _mix_request(valid, target=f"{login.MIX_LOGIN_PATH}?"), "query"),
            ("json", _mix_request(valid, content_type="application/json"), "encoding"),
            ("missing", _mix_request(missing_field), "fields"),
            ("extra", _mix_request(extra_field), "fields"),
            ("duplicate-form", _mix_request(duplicate_form), "parse"),
            ("bad-percent-escape", _mix_request(b"appId=%ZZ"), "parse"),
            ("duplicate-inner-key", _mix_request(duplicate_inner), "parse"),
            ("nested-json-depth", _mix_request(too_deep_inner), "parse"),
            ("wrong-wrapper-shape", _mix_request(wrong_shape), "channel-response"),
            ("wrong-user-type", _mix_request(wrong_user_type), "sdk-identity-mismatch"),
            ("foreign-user", _mix_request(foreign_user), "sdk-identity-mismatch"),
            ("foreign-token", _mix_request(foreign_token), "sdk-identity-mismatch"),
            ("extra-wrapper-field", _mix_request(extra_inner), "channel-response"),
            ("stale-timestamp", _mix_request(stale_timestamp), "clock-window"),
            ("bad-app-id", _mix_request(bad_app_id), "app-id-format"),
            ("bad-channel-id", _mix_request(bad_channel_id), "channel-id"),
            ("bad-timestamp", _mix_request(bad_timestamp), "timestamp-format"),
            ("bad-nonce", _mix_request(bad_nonce), "nonce-format"),
            ("bad-signature", _mix_request(bad_signature), "signature-format"),
            ("duplicate-content-length", duplicate_length_request, "parse"),
            ("oversized-body", oversized_request, "oversized"),
        ]
        async with _RunningService(context, prepared) as running:
            for label, request, expected_reason in cases:
                with self.subTest(case=label):
                    response = await _tls_exchange(prepared.row["port"], request)
                    event = await running.next_event("sdk_mix_login_request_shape")
                    self.assertEqual(_status(response), 400)
                    self.assertFalse(event["request_contract_matched"])
                    self.assertEqual(event["contract_rejection_reason"], expected_reason)
                    self.assertEqual(event["response_kind"], "refusal")
                    self.assertFalse(event["app_id_authenticated"])
                    self.assertFalse(event["signature_authenticated"])
                    self.assertEqual(
                        set(event) - {"connection", "role", "instance", "event"},
                        {
                            "method", "body_format", "body_bytes", "observation_state",
                            "request_contract_matched", "contract_rejection_reason",
                            "local_seed_token_matched", "local_sdk_user_id_matched",
                            "app_id_authenticated", "signature_authenticated", "response_kind",
                        },
                    )
                    self.assertNotIn(SENTINEL, json.dumps(event))
                    self.assertNotIn(seed.sdk_token, json.dumps(event))
                    self.assertNotIn(str(seed.sdk_user_id), json.dumps(event))
            self.assertNotIn(SENTINEL, running.output.getvalue())
            self.assertNotIn(seed.sdk_token, running.output.getvalue())
            self.assertNotIn(str(seed.sdk_user_id), running.output.getvalue())

    async def test_stale_sdk_seed_is_rejected_even_with_matching_callback(self):
        stale_seed = _make_seed(
            created_ms=time.time_ns() // 1_000_000 - login.MAX_SEED_AGE_MS - 1,
            prefix="3",
        )
        context = self.make_context(seed_bytes=seed_module.serialize_seed(stale_seed))
        prepared = login.prepare(context)
        async with _RunningService(context, prepared) as running:
            response = await _tls_exchange(
                prepared.row["port"], _mix_request(_mix_form(stale_seed))
            )
            event = await running.next_event("sdk_mix_login_request_shape")
        self.assertEqual(_status(response), 400)
        self.assertTrue(event["local_seed_token_matched"])
        self.assertTrue(event["local_sdk_user_id_matched"])
        self.assertEqual(event["contract_rejection_reason"], "seed-window")
        self.assertFalse(event["request_contract_matched"])
        self.assertNotIn(stale_seed.sdk_token, running.output.getvalue())

    def test_run_rejects_wrong_binding_before_listening(self):
        context = self.make_context(entry="v5_server.business.wrong")
        with patch.object(resources_probe, "serve", new=AsyncMock(return_value=0)) as serve:
            with redirect_stderr(StringIO()):
                self.assertEqual(login.run(context), 1)
            serve.assert_not_called()


if __name__ == "__main__":
    unittest.main()
