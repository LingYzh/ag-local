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

from v5_server.business import h05_tls_resources_probe as resources_probe
from v5_server.business import h05_tls_token_probe as probe
from v5_server.business import local_sdk_cache_seed as seed_module


INSTANCE = "synthetic-token-probe-test-instance"
MANIFEST_SHA256 = "e" * 64
OPENSSL = Path(r"C:\Program Files\Git\usr\bin\openssl.exe")
RESOURCE_INDEX = bytes(range(96))
OPAQUE_SENTINEL = "opaque-field-value-never-export-this"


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


def _status(response: bytes) -> bytes:
    return response.split(b"\r\n", 1)[0]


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
                    install_item=True,
                    download_url="https://synthetic.invalid/install.bin",
                ),
            ],
        },
        separators=(",", ":"),
    ).encode("utf-8")


def _context(
    port: int,
    certificate_artifacts: dict[str, bytes],
    *,
    seed_bytes: bytes | None = None,
    config_updates: dict | None = None,
    entry: str | None = None,
    roles: tuple[str, ...] | None = None,
    handlers: tuple[str, ...] | None = None,
    manifest_updates: dict | None = None,
) -> dict:
    if seed_bytes is None:
        local_seed = seed_module.make_seed(
            clock_ms=1_780_000_000_000,
            token_factory=lambda: "a" * 32,
            id_factory=lambda: 123456789012345678,
        )
        seed_bytes = seed_module.serialize_seed(local_seed)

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
        "resource_index_sha256": hashlib.sha256(RESOURCE_INDEX).hexdigest(),
        "local_sdk_cache_seed_sha256": hashlib.sha256(seed_bytes).hexdigest(),
    }
    if config_updates:
        config.update(config_updates)
    artifact_bytes["sdk_probe_config"] = json.dumps(
        config, separators=(",", ":")
    ).encode("utf-8")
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


class _RunningProbe:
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


async def _tls_exchange(port: int, request: bytes, *, host: str | None = None) -> bytes:
    host = probe._resources.OPEN_HOST if host is None else host
    authority = f"{host}:443"
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    try:
        writer.write(
            _request(
                f"CONNECT {authority} HTTP/1.1",
                [("Host", authority)],
            )
        )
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


class H05TLSTokenProbeTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        if not OPENSSL.is_file():
            raise unittest.SkipTest("Git for Windows OpenSSL is unavailable")
        cls._temporary = tempfile.TemporaryDirectory(prefix="token-probe-test-")
        cls.fixture_dir = Path(cls._temporary.name)
        certificates = {}
        for role, host in (
            ("base", resources_probe.BASE_HOST),
            ("open", resources_probe.OPEN_HOST),
        ):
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

    def test_prepare_binds_exact_entry_roles_handlers_config_and_seed(self):
        cases = [
            (
                "entry",
                self.make_context(entry="v5_server.business.wrong"),
                "h05-entry-binding",
            ),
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
                "seed-hash",
                self.make_context(config_updates={"local_sdk_cache_seed_sha256": "0" * 64}),
                "h05-local-seed-hash",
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

        foreign = seed_module.make_seed(
            clock_ms=1_780_000_000_001,
            token_factory=lambda: "b" * 32,
            id_factory=lambda: 123456789012345679,
        ).to_object()
        foreign["origin"] = "foreign-sdk-cache"
        foreign_bytes = json.dumps(foreign, separators=(",", ":")).encode("utf-8")
        context = self.make_context(seed_bytes=foreign_bytes)
        with self.assertRaises(probe.ProbeError) as caught:
            probe.prepare(context)
        self.assertEqual(caught.exception.code, "h05-local-seed-invalid")

        context = self.make_context()
        prepared = probe.prepare(context)
        self.assertEqual(set(prepared.tls_contexts), {"base", "update"})
        self.assertEqual(prepared.extension.MODE, probe.MODE)

    async def test_health_has_exact_nine_fields_and_never_reports_acceptance(self):
        context = self.make_context()
        prepared = probe.prepare(context)
        async with _RunningProbe(context, prepared):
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
                "instance",
                "manifest_sha256",
                "mode",
                "sdk_passed",
                "business_passed",
                "business_acceptance",
                "hall_passed",
                "local_sdk_cache_seed_sha256",
                "local_seed_id",
            },
        )
        self.assertEqual(value["mode"], probe.MODE)
        self.assertEqual(value["local_sdk_cache_seed_sha256"], hashlib.sha256(context["artifacts"]["local_sdk_cache_seed"]).hexdigest())
        self.assertEqual(len(value["local_seed_id"]), 36)
        self.assertFalse(value["sdk_passed"])
        self.assertFalse(value["business_passed"])
        self.assertFalse(value["business_acceptance"])
        self.assertFalse(value["hall_passed"])

    async def test_get_without_content_length_and_post_shapes_match_only_local_seed_token(self):
        seed_bytes = seed_module.serialize_seed(
            seed_module.make_seed(
                clock_ms=1_780_000_000_002,
                token_factory=lambda: "c" * 32,
                id_factory=lambda: 123456789012345680,
            )
        )
        seed = seed_module.parse_seed(seed_bytes)
        context = self.make_context(seed_bytes=seed_bytes)
        prepared = probe.prepare(context)
        async with _RunningProbe(context, prepared) as running:
            get_response = await _tls_exchange(
                prepared.row["port"],
                _request(
                    f"GET {probe.TOKEN_LOGIN_PATH}?Token={seed.sdk_token} HTTP/1.1",
                    [("Host", resources_probe.OPEN_HOST)],
                ),
            )
            self.assertEqual(get_response, resources_probe.REFUSAL_RESPONSE)
            get_event = await running.next_event("sdk_token_request_shape")
            self.assertEqual(get_event["method"], "GET")
            self.assertEqual(get_event["body_format"], "none")
            self.assertEqual(get_event["body_bytes"], 0)
            self.assertEqual(get_event["observation_state"], "parsed")
            self.assertTrue(get_event["local_seed_token_matched"])
            self.assertEqual(get_event["query_fields"][0]["name"], "token")
            self.assertEqual(get_event["query_fields"][0]["length"], 51)

            json_body = json.dumps(
                {"Token": seed.sdk_token, "userId": 123456789012345680, "opaque": OPAQUE_SENTINEL},
                separators=(",", ":"),
            ).encode("utf-8")
            post_response = await _tls_exchange(
                prepared.row["port"],
                _request(
                    f"POST {probe.TOKEN_LOGIN_PATH} HTTP/1.1",
                    [
                        ("Host", resources_probe.OPEN_HOST),
                        ("Content-Type", "application/json; charset=utf-8"),
                        ("Content-Length", str(len(json_body))),
                    ],
                    json_body,
                ),
            )
            self.assertEqual(post_response, resources_probe.REFUSAL_RESPONSE)
            post_event = await running.next_event("sdk_token_request_shape")
            self.assertEqual(post_event["method"], "POST")
            self.assertEqual(post_event["body_format"], "json")
            self.assertEqual(post_event["observation_state"], "parsed")
            self.assertTrue(post_event["local_seed_token_matched"])
            self.assertEqual(post_event["unknown_field_count"], 1)
            self.assertEqual(
                next(field for field in post_event["body_fields"] if field["name"] == "token"),
                {"name": "token", "value_type": "string", "length": 51},
            )

            form_body = f"token={seed.sdk_token}&loginType=token".encode("ascii")
            form_response = await _tls_exchange(
                prepared.row["port"],
                _request(
                    f"POST {probe.TOKEN_LOGIN_PATH} HTTP/1.1",
                    [
                        ("Host", resources_probe.OPEN_HOST),
                        ("Content-Type", "application/x-www-form-urlencoded"),
                        ("Content-Length", str(len(form_body))),
                    ],
                    form_body,
                ),
            )
            self.assertEqual(form_response, resources_probe.REFUSAL_RESPONSE)
            form_event = await running.next_event("sdk_token_request_shape")
            self.assertEqual(form_event["body_format"], "form")
            self.assertTrue(form_event["local_seed_token_matched"])

            self.assertNotIn(seed.sdk_token, running.output.getvalue())
            self.assertNotIn(OPAQUE_SENTINEL, running.output.getvalue())
            self.assertNotIn(seed.sdk_token.encode("ascii"), get_response)
            self.assertNotIn(seed.sdk_token.encode("ascii"), post_response)

    async def test_conflicting_tokens_malformed_and_bounded_requests_always_refuse(self):
        seed = seed_module.make_seed(
            clock_ms=1_780_000_000_003,
            token_factory=lambda: "d" * 32,
            id_factory=lambda: 123456789012345681,
        )
        context = self.make_context(seed_bytes=seed_module.serialize_seed(seed))
        prepared = probe.prepare(context)
        async with _RunningProbe(context, prepared) as running:
            cases = [
                (
                    "conflict",
                    _request(
                        f"POST {probe.TOKEN_LOGIN_PATH}?token={seed.sdk_token} HTTP/1.1",
                        [
                            ("Host", resources_probe.OPEN_HOST),
                            ("Content-Type", "application/json"),
                            ("Content-Length", "17"),
                        ],
                        b'{"token":"other"}',
                    ),
                    "invalid",
                    False,
                ),
                (
                    "duplicate-json",
                    _request(
                        f"POST {probe.TOKEN_LOGIN_PATH} HTTP/1.1",
                        [
                            ("Host", resources_probe.OPEN_HOST),
                            ("Content-Type", "application/json"),
                            ("Content-Length", "25"),
                        ],
                        b'{"token":"x","token":"y"}',
                    ),
                    "invalid",
                    False,
                ),
                (
                    "duplicate-form",
                    _request(
                        f"POST {probe.TOKEN_LOGIN_PATH} HTTP/1.1",
                        [
                            ("Host", resources_probe.OPEN_HOST),
                            ("Content-Type", "application/x-www-form-urlencoded"),
                            ("Content-Length", "24"),
                        ],
                        b"token=first&Token=second",
                    ),
                    "invalid",
                    False,
                ),
                (
                    "unsupported-media",
                    _request(
                        f"POST {probe.TOKEN_LOGIN_PATH} HTTP/1.1",
                        [
                            ("Host", resources_probe.OPEN_HOST),
                            ("Content-Type", "text/plain"),
                            ("Content-Length", "6"),
                        ],
                        b"opaque",
                    ),
                    "unsupported",
                    False,
                ),
                (
                    "oversized-body",
                    _request(
                        f"POST {probe.TOKEN_LOGIN_PATH} HTTP/1.1",
                        [
                            ("Host", resources_probe.OPEN_HOST),
                            ("Content-Type", "application/json"),
                            ("Content-Length", str(probe.MAX_BODY_BYTES + 1)),
                        ],
                    ),
                    "oversized",
                    False,
                ),
                (
                    "missing-post-length",
                    _request(
                        f"POST {probe.TOKEN_LOGIN_PATH} HTTP/1.1",
                        [("Host", resources_probe.OPEN_HOST), ("Content-Type", "application/json")],
                    ),
                    "invalid",
                    False,
                ),
                (
                    "duplicate-length",
                    _request(
                        f"POST {probe.TOKEN_LOGIN_PATH} HTTP/1.1",
                        [
                            ("Host", resources_probe.OPEN_HOST),
                            ("Content-Type", "application/json"),
                            ("Content-Length", "0"),
                            ("Content-Length", "0"),
                        ],
                    ),
                    "invalid",
                    False,
                ),
                (
                    "get-body",
                    _request(
                        f"GET {probe.TOKEN_LOGIN_PATH} HTTP/1.1",
                        [("Host", resources_probe.OPEN_HOST), ("Content-Length", "1")],
                    ),
                    "invalid",
                    False,
                ),
                (
                    "invalid-host",
                    _request(
                        f"GET {probe.TOKEN_LOGIN_PATH}?token=not-the-seed HTTP/1.1",
                        [("Host", "foreign.invalid")],
                    ),
                    "invalid",
                    False,
                ),
            ]
            for label, request, expected_state, expected_match in cases:
                with self.subTest(case=label):
                    response = await _tls_exchange(prepared.row["port"], request)
                    self.assertEqual(response, resources_probe.REFUSAL_RESPONSE)
                    event = await running.next_event("sdk_token_request_shape")
                    self.assertEqual(event["observation_state"], expected_state)
                    self.assertEqual(event["local_seed_token_matched"], expected_match)
                    self.assertNotIn(seed.sdk_token, json.dumps(event))


class H05TokenStartupTests(unittest.TestCase):
    def test_invalid_context_rejected_before_listener(self):
        for context in (None, {}, {"instance_id": "invalid"}):
            with self.subTest(context=context), patch.object(resources_probe, "serve") as listener:
                with contextlib.redirect_stderr(StringIO()) as errors:
                    self.assertEqual(probe.run(context), 1)
                listener.assert_not_called()
                self.assertEqual(json.loads(errors.getvalue())["event"], "phase_rejected")

    def test_runtime_rejection_does_not_enter_listener(self):
        with patch.object(probe, "prepare", return_value=object()), \
             patch.object(resources_probe, "_runtime_identity", side_effect=probe.ProbeError("h05-runtime-invalid")), \
             patch.object(resources_probe, "serve") as listener, \
             contextlib.redirect_stderr(StringIO()) as errors:
            self.assertEqual(probe.run({"instance_id": "invalid"}), 1)
            listener.assert_not_called()
            self.assertEqual(json.loads(errors.getvalue())["code"], "h05-runtime-invalid")


if __name__ == "__main__":
    unittest.main()
