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


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from v5_server.business import h05_tls_resources_probe as resources_probe
from v5_server.business import h05_tls_token_login as login
from v5_server.business import local_sdk_cache_seed as seed_module


INSTANCE = "synthetic-token-login-test-instance"
MANIFEST_SHA256 = "f" * 64
OPENSSL = Path(r"C:\Program Files\Git\usr\bin\openssl.exe")
RESOURCE_INDEX = bytes(range(96))
APP_ID = "a" * 32
SENTINEL = "synthetic-secret-value-never-export-this"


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


def _make_seed(*, created_ms: int | None = None, prefix: str = "c"):
    return seed_module.make_seed(
        clock_ms=time.time_ns() // 1_000_000 if created_ms is None else created_ms,
        token_factory=lambda: prefix * 32,
        id_factory=lambda: 123456789012345678,
    )


def _context(
    port: int,
    certificate_artifacts: dict[str, bytes],
    *,
    seed_bytes: bytes | None = None,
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


def _token_form(seed, *, app_id: str = APP_ID, timestamp_ms: int | None = None,
                nonce: str = "Ab12Cd", signature: str = "d" * 32, token: str | None = None) -> bytes:
    timestamp_ms = time.time_ns() // 1_000_000 if timestamp_ms is None else timestamp_ms
    token = seed.sdk_token if token is None else token
    return (
        f"appId={app_id}&timestamp={timestamp_ms}&nonce={nonce}&signature={signature}&token={token}"
    ).encode("ascii")


def _policy_form(*, app_id: str = APP_ID, timestamp_ms: int | None = None,
                 nonce: str = "Ab12Cd", signature: str = "d" * 32) -> bytes:
    timestamp_ms = time.time_ns() // 1_000_000 if timestamp_ms is None else timestamp_ms
    return (
        f"appId={app_id}&timestamp={timestamp_ms}&nonce={nonce}&signature={signature}"
    ).encode("ascii")


class H05TLSTokenLoginTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        if not OPENSSL.is_file():
            raise unittest.SkipTest("Git for Windows OpenSSL is unavailable")
        cls._temporary = tempfile.TemporaryDirectory(prefix="token-login-test-")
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

    def test_prepare_binds_entry_roles_handlers_config_and_response_policy(self):
        seed = _make_seed()
        seed_bytes = seed_module.serialize_seed(seed)
        response = login.token_response_bytes(seed)
        cases = [
            ("entry", self.make_context(entry="v5_server.business.wrong"), "h05-entry-binding"),
            ("roles", self.make_context(roles=login.ARTIFACT_ROLES[:-1]), "h05-artifact-role-set"),
            (
                "missing-policy-handler",
                self.make_context(handlers=login.HANDLERS[:-1]),
                "h05-handler-binding",
            ),
            (
                "seed-hash",
                self.make_context(config_updates={"local_sdk_cache_seed_sha256": "0" * 64}),
                "h05-local-seed-hash",
            ),
            (
                "response-hash",
                self.make_context(config_updates={"sdk_token_response_sha256": "0" * 64}),
                "h05-token-response-hash",
            ),
            (
                "wrong-config-mode",
                self.make_context(config_updates={"mode": "tls-token-probe"}),
                "h05-config-mode",
            ),
        ]
        for label, context, expected_code in cases:
            with self.subTest(case=label):
                with (
                    patch.object(asyncio, "start_server", side_effect=AssertionError("listener started")) as listener,
                    self.assertRaises(login.ProbeError) as caught,
                ):
                    login.prepare(context)
                self.assertEqual(caught.exception.code, expected_code)
                listener.assert_not_called()

        wrong_policy = json.loads(response)
        wrong_policy["data"]["age"] = True
        wrong_policy_bytes = json.dumps(wrong_policy, separators=(",", ":")).encode("ascii")
        context = self.make_context(
            seed_bytes=seed_bytes,
            response_bytes=wrong_policy_bytes,
            config_updates={"sdk_token_response_sha256": hashlib.sha256(wrong_policy_bytes).hexdigest()},
        )
        with self.assertRaises(login.ProbeError) as caught:
            login.prepare(context)
        self.assertEqual(caught.exception.code, "h05-token-response-policy")

        nested_policy_cases = [
            (
                "changed-nested-value",
                lambda value: value["data"]["indulgeLimitCfgInfo"].__setitem__(
                    "realNameStatus", "off"
                ),
            ),
            (
                "bool-int-confusion",
                lambda value: value["data"]["indulgeLimitCfgInfo"].__setitem__(
                    "enableGameEvent", 1
                ),
            ),
            (
                "unknown-nested-field",
                lambda value: value["data"]["indulgeLimitCfgInfo"].__setitem__(
                    "unknown", "value"
                ),
            ),
            (
                "missing-nested-object",
                lambda value: value["data"].pop("indulgeLimitCfgInfo"),
            ),
        ]
        for label, mutate in nested_policy_cases:
            with self.subTest(nested_policy=label):
                nested_policy_response = json.loads(response)
                mutate(nested_policy_response)
                nested_policy_bytes = json.dumps(
                    nested_policy_response, separators=(",", ":")
                ).encode("ascii")
                nested_policy_hash = hashlib.sha256(nested_policy_bytes).hexdigest()
                nested_policy_context = self.make_context(
                    seed_bytes=seed_bytes,
                    response_bytes=nested_policy_bytes,
                    config_updates={"sdk_token_response_sha256": nested_policy_hash},
                )
                with (
                    patch.object(
                        login.asyncio,
                        "run",
                        side_effect=AssertionError("listener startup attempted"),
                    ) as run,
                    redirect_stderr(StringIO()),
                ):
                    self.assertEqual(login.run(nested_policy_context), 1)
                run.assert_not_called()

        duplicate_response = b'{"errorCode":"0","errorCode":"0","data":{}}'
        context = self.make_context(
            seed_bytes=seed_bytes,
            response_bytes=duplicate_response,
            config_updates={"sdk_token_response_sha256": hashlib.sha256(duplicate_response).hexdigest()},
        )
        with self.assertRaises(login.ProbeError) as caught:
            login.prepare(context)
        self.assertEqual(caught.exception.code, "h05-token-response-duplicate-key")

        context = self.make_context(seed_bytes=seed_bytes)
        altered_artifacts = dict(context["artifacts"])
        altered_artifacts["sdk_probe_config"] = b'{"format_version":1,"format_version":1}'
        context["artifacts"] = MappingProxyType(altered_artifacts)
        with self.assertRaises(login.ProbeError) as caught:
            login.prepare(context)
        self.assertEqual(caught.exception.code, "h05-config-duplicate-key")

    async def test_health_exposes_exact_ten_safe_fields(self):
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
                "instance",
                "manifest_sha256",
                "mode",
                "sdk_passed",
                "business_passed",
                "business_acceptance",
                "hall_passed",
                "local_sdk_cache_seed_sha256",
                "local_seed_id",
                "sdk_token_response_sha256",
            },
        )
        self.assertEqual(value["mode"], login.MODE)
        self.assertEqual(value["local_seed_id"], seed_module.parse_seed(context["artifacts"]["local_sdk_cache_seed"]).seed_id)
        self.assertFalse(value["sdk_passed"])
        self.assertFalse(value["business_passed"])
        self.assertFalse(value["business_acceptance"])
        self.assertFalse(value["hall_passed"])

    async def test_exact_form_request_returns_only_seed_bound_synthetic_profile(self):
        seed = _make_seed(prefix="c")
        context = self.make_context(seed_bytes=seed_module.serialize_seed(seed))
        prepared = login.prepare(context)
        request_body = _token_form(seed)
        request = _request(
            f"POST {login.TOKEN_LOGIN_PATH} HTTP/1.1",
            [
                ("Host", resources_probe.OPEN_HOST),
                ("Content-Type", "application/x-www-form-urlencoded"),
                ("Content-Length", str(len(request_body))),
            ],
            request_body,
        )
        async with _RunningService(context, prepared) as running:
            response = await _tls_exchange(prepared.row["port"], request)
            event = await running.next_event("sdk_token_request_shape")
            sent_event = await running.next_event("extension_response_sent")
        self.assertEqual(_status(response), 200)
        decoded = json.loads(_body(response))
        self.assertEqual(decoded, login.build_token_response(seed))
        self.assertEqual(set(decoded), {"errorCode", "data"})
        self.assertEqual(set(decoded["data"]), {
            "userId", "regionNo", "phone", "nickName", "birth", "gender", "token", "valid",
            "locked", "newMsgCount", "totalRecharge", "totalRechargeDis", "realNameValid",
            "realNameValidResult", "adult", "realNameUpdateLimit", "guest", "privList",
            "privPermList", "inviteLimit", "age", "registerFlag", "birthday", "securityValid",
            "loginType", "indulgeLimitCfgInfo",
        })
        self.assertEqual(len(decoded["data"]), 26)
        indulge_config = decoded["data"]["indulgeLimitCfgInfo"]
        self.assertIs(type(indulge_config), dict)
        self.assertEqual(
            set(indulge_config),
            {
                "realNameStatus",
                "realNameDefResult",
                "realNameTip",
                "indulgeTimeStatus",
                "indulgeRechargeStatus",
                "enableGameEvent",
            },
        )
        self.assertEqual(
            indulge_config,
            {
                "realNameStatus": "on",
                "realNameDefResult": "succ",
                "realNameTip": "AGLocalLab local test profile",
                "indulgeTimeStatus": "off",
                "indulgeRechargeStatus": "off",
                "enableGameEvent": True,
            },
        )
        self.assertIs(type(indulge_config["realNameStatus"]), str)
        self.assertIs(type(indulge_config["realNameDefResult"]), str)
        self.assertIs(type(indulge_config["realNameTip"]), str)
        self.assertIs(type(indulge_config["indulgeTimeStatus"]), str)
        self.assertIs(type(indulge_config["indulgeRechargeStatus"]), str)
        self.assertIs(type(indulge_config["enableGameEvent"]), bool)
        self.assertEqual(sent_event["request_kind"], "token-login")
        self.assertEqual(sent_event["http_status"], 200)
        self.assertTrue(event["request_contract_matched"])
        self.assertEqual(event["contract_rejection_reason"], "none")
        self.assertTrue(event["local_seed_token_matched"])
        self.assertFalse(event["signature_authenticated"])
        self.assertFalse(event["app_id_authenticated"])
        self.assertEqual(event["sdk_app_id_sha256"], hashlib.sha256(APP_ID.encode("ascii")).hexdigest())
        self.assertNotIn(seed.sdk_token, running.output.getvalue())
        self.assertNotIn(str(seed.sdk_user_id), running.output.getvalue())
        for rendered in (repr(prepared.extension), repr(prepared)):
            self.assertNotIn(seed.sdk_token, rendered)
            self.assertNotIn(str(seed.sdk_user_id), rendered)
            self.assertNotIn(seed.phone, rendered)

    async def test_policy_candidate_returns_only_bound_public_configuration(self):
        seed = _make_seed(prefix="8")
        context = self.make_context(seed_bytes=seed_module.serialize_seed(seed))
        prepared = login.prepare(context)
        request_body = _policy_form()
        request = _request(
            f"POST {login.POLICY_PATH} HTTP/1.1",
            [
                ("Host", resources_probe.OPEN_HOST),
                ("Content-Type", "application/x-www-form-urlencoded"),
                ("Content-Length", str(len(request_body))),
            ],
            request_body,
        )
        async with _RunningService(context, prepared) as running:
            response = await _tls_exchange(prepared.row["port"], request)
            event = await running.next_event("sdk_policy_request_shape")
            sent_event = await running.next_event("extension_response_sent")

        expected_policy = login.build_token_response(seed)["data"]["indulgeLimitCfgInfo"]
        decoded = json.loads(_body(response))
        self.assertEqual(_status(response), 200)
        self.assertEqual(decoded, {"errorCode": "0", "data": expected_policy})
        self.assertEqual(
            set(decoded["data"]),
            {
                "realNameStatus",
                "realNameDefResult",
                "realNameTip",
                "indulgeTimeStatus",
                "indulgeRechargeStatus",
                "enableGameEvent",
            },
        )
        metadata_keys = {
            "method",
            "body_format",
            "body_bytes",
            "query_fields",
            "body_fields",
            "unknown_field_count",
            "observation_state",
            "request_contract_matched",
            "contract_rejection_reason",
            "app_id_authenticated",
            "signature_authenticated",
            "public_configuration",
            "response_kind",
        }
        self.assertEqual(
            set(event), metadata_keys | {"event", "instance", "connection", "role"}
        )
        self.assertEqual(event["event"], "sdk_policy_request_shape")
        self.assertEqual(event["role"], "update")
        self.assertEqual(event["method"], "POST")
        self.assertEqual(event["body_format"], "form")
        self.assertEqual(event["body_bytes"], len(request_body))
        self.assertEqual(event["query_fields"], [])
        self.assertEqual(
            {field["name"] for field in event["body_fields"]},
            {"appId", "timestamp", "nonce", "signature"},
        )
        self.assertTrue(all(field["value_type"] == "string" for field in event["body_fields"]))
        self.assertEqual(event["unknown_field_count"], 0)
        self.assertEqual(event["observation_state"], "parsed")
        self.assertTrue(event["request_contract_matched"])
        self.assertEqual(event["contract_rejection_reason"], "none")
        self.assertFalse(event["app_id_authenticated"])
        self.assertFalse(event["signature_authenticated"])
        self.assertTrue(event["public_configuration"])
        self.assertEqual(event["response_kind"], "public-policy-configuration")
        self.assertEqual(sent_event["request_kind"], "policy-config")
        self.assertEqual(sent_event["http_status"], 200)
        response_body = _body(response)
        self.assertNotIn(b"userId", response_body)
        self.assertNotIn(seed.sdk_token.encode("ascii"), response_body)
        for secret in (APP_ID, "d" * 32, "Ab12Cd", seed.sdk_token, str(seed.sdk_user_id)):
            self.assertNotIn(secret, running.output.getvalue())

    async def test_policy_candidate_rejects_invalid_requests_and_keeps_metadata_private(self):
        seed = _make_seed(prefix="9")
        context = self.make_context(seed_bytes=seed_module.serialize_seed(seed))
        prepared = login.prepare(context)
        valid_body = _policy_form()
        duplicate_body = valid_body + b"&appId=" + APP_ID.encode("ascii")
        unknown_identity_body = (
            valid_body
            + b"&token="
            + SENTINEL.encode("ascii")
            + b"&userId="
            + SENTINEL.encode("ascii")
        )
        json_body = json.dumps(
            {
                "appId": APP_ID,
                "timestamp": str(time.time_ns() // 1_000_000),
                "nonce": "Ab12Cd",
                "signature": "d" * 32,
            },
            separators=(",", ":"),
        ).encode("ascii")
        cases = [
            (
                "get",
                _request(
                    f"GET {login.POLICY_PATH} HTTP/1.1",
                    [("Host", resources_probe.OPEN_HOST)],
                ),
            ),
            (
                "query",
                _request(
                    f"POST {login.POLICY_PATH}?appId={APP_ID} HTTP/1.1",
                    [
                        ("Host", resources_probe.OPEN_HOST),
                        ("Content-Type", "application/x-www-form-urlencoded"),
                        ("Content-Length", str(len(valid_body))),
                    ],
                    valid_body,
                ),
            ),
            (
                "json",
                _request(
                    f"POST {login.POLICY_PATH} HTTP/1.1",
                    [
                        ("Host", resources_probe.OPEN_HOST),
                        ("Content-Type", "application/json"),
                        ("Content-Length", str(len(json_body))),
                    ],
                    json_body,
                ),
            ),
            (
                "unknown-token-and-user-id",
                _request(
                    f"POST {login.POLICY_PATH} HTTP/1.1",
                    [
                        ("Host", resources_probe.OPEN_HOST),
                        ("Content-Type", "application/x-www-form-urlencoded"),
                        ("Content-Length", str(len(unknown_identity_body))),
                    ],
                    unknown_identity_body,
                ),
            ),
            (
                "duplicate-field",
                _request(
                    f"POST {login.POLICY_PATH} HTTP/1.1",
                    [
                        ("Host", resources_probe.OPEN_HOST),
                        ("Content-Type", "application/x-www-form-urlencoded"),
                        ("Content-Length", str(len(duplicate_body))),
                    ],
                    duplicate_body,
                ),
            ),
            (
                "wrong-host",
                _request(
                    f"POST {login.POLICY_PATH} HTTP/1.1",
                    [
                        ("Host", resources_probe.BASE_HOST),
                        ("Content-Type", "application/x-www-form-urlencoded"),
                        ("Content-Length", str(len(valid_body))),
                    ],
                    valid_body,
                ),
            ),
            (
                "bad-content-length",
                _request(
                    f"POST {login.POLICY_PATH} HTTP/1.1",
                    [
                        ("Host", resources_probe.OPEN_HOST),
                        ("Content-Type", "application/x-www-form-urlencoded"),
                        ("Content-Length", "invalid"),
                    ],
                ),
            ),
            (
                "oversized-content-length",
                _request(
                    f"POST {login.POLICY_PATH} HTTP/1.1",
                    [
                        ("Host", resources_probe.OPEN_HOST),
                        ("Content-Type", "application/x-www-form-urlencoded"),
                        ("Content-Length", str(login.MAX_BODY_BYTES + 1)),
                    ],
                ),
            ),
            (
                "bad-signature-format",
                _request(
                    f"POST {login.POLICY_PATH} HTTP/1.1",
                    [
                        ("Host", resources_probe.OPEN_HOST),
                        ("Content-Type", "application/x-www-form-urlencoded"),
                        (
                            "Content-Length",
                            str(len(_policy_form(signature="G" * 32))),
                        ),
                    ],
                    _policy_form(signature="G" * 32),
                ),
            ),
        ]
        async with _RunningService(context, prepared) as running:
            for label, request in cases:
                with self.subTest(case=label):
                    response = await _tls_exchange(prepared.row["port"], request)
                    event = await running.next_event("sdk_policy_request_shape")
                    sent_event = await running.next_event("extension_response_sent")
                    self.assertEqual(_status(response), 400)
                    self.assertFalse(event["request_contract_matched"])
                    self.assertFalse(event["app_id_authenticated"])
                    self.assertFalse(event["signature_authenticated"])
                    self.assertTrue(event["public_configuration"])
                    self.assertEqual(event["response_kind"], "refusal")
                    self.assertNotIn("local_seed_token_matched", event)
                    self.assertNotIn("sdk_app_id_sha256", event)
                    if label == "unknown-token-and-user-id":
                        self.assertEqual(event["unknown_field_count"], 2)
                    self.assertEqual(sent_event["request_kind"], "policy-config")
                    self.assertEqual(sent_event["http_status"], 400)
        for secret in (SENTINEL, APP_ID, "d" * 32, "Ab12Cd", seed.sdk_token, str(seed.sdk_user_id)):
            self.assertNotIn(secret, running.output.getvalue())

    async def test_policy_candidate_times_out_bounded_body_read(self):
        class _TimeoutReader:
            async def readexactly(self, _amount):
                await asyncio.sleep(0.1)

        context = self.make_context()
        prepared = login.prepare(context)
        request_body = _policy_form()
        request = _request(
            f"POST {login.POLICY_PATH} HTTP/1.1",
            [
                ("Host", resources_probe.OPEN_HOST),
                ("Content-Type", "application/x-www-form-urlencoded"),
                ("Content-Length", str(len(request_body))),
            ],
        )
        with patch.object(resources_probe, "REQUEST_TIMEOUT_SECONDS", 0.01):
            result = await prepared.extension._handle_policy_config(
                _TimeoutReader(), request, login.POLICY_PATH.encode("ascii")
            )
        self.assertEqual(result.status, 400)
        self.assertEqual(result.request_kind, "policy-config")
        event_name, event = result.events[0]
        self.assertEqual(event_name, "sdk_policy_request_shape")
        self.assertEqual(event["observation_state"], "timeout")
        self.assertEqual(event["contract_rejection_reason"], "timeout")
        self.assertFalse(event["request_contract_matched"])
        self.assertFalse(event["app_id_authenticated"])
        self.assertFalse(event["signature_authenticated"])
        self.assertTrue(event["public_configuration"])

    async def test_policy_candidate_rejects_stale_seed(self):
        now_ms = time.time_ns() // 1_000_000
        seed = _make_seed(created_ms=now_ms - login.MAX_SEED_AGE_MS - 1, prefix="a")
        context = self.make_context(seed_bytes=seed_module.serialize_seed(seed))
        prepared = login.prepare(context)
        request_body = _policy_form()
        request = _request(
            f"POST {login.POLICY_PATH} HTTP/1.1",
            [
                ("Host", resources_probe.OPEN_HOST),
                ("Content-Type", "application/x-www-form-urlencoded"),
                ("Content-Length", str(len(request_body))),
            ],
            request_body,
        )
        async with _RunningService(context, prepared) as running:
            response = await _tls_exchange(prepared.row["port"], request)
            event = await running.next_event("sdk_policy_request_shape")
        self.assertEqual(_status(response), 400)
        self.assertFalse(event["request_contract_matched"])
        self.assertEqual(event["contract_rejection_reason"], "seed-window")

    async def test_token_endpoint_rejects_shape_identity_clock_and_header_variants(self):
        seed = _make_seed(prefix="e")
        context = self.make_context(seed_bytes=seed_module.serialize_seed(seed))
        prepared = login.prepare(context)
        valid = _token_form(seed)
        duplicate_body = b"token=x&token=y"
        old_timestamp = time.time_ns() // 1_000_000 - 600_000
        valid_timestamp = valid.split(b"timestamp=", 1)[1].split(b"&", 1)[0]
        bad_timestamp_body = valid.replace(
            b"timestamp=" + valid_timestamp, b"timestamp=123"
        )
        cases = [
            (
                "foreign-token",
                _request(
                    f"POST {login.TOKEN_LOGIN_PATH} HTTP/1.1",
                    [("Host", resources_probe.OPEN_HOST), ("Content-Type", "application/x-www-form-urlencoded"), ("Content-Length", str(len(_token_form(seed, token="b" * 32 + ".123456789012345679"))))],
                    _token_form(seed, token="b" * 32 + ".123456789012345679"),
                ),
                "token-mismatch",
            ),
            (
                "wrong-app-id-format",
                _request(
                    f"POST {login.TOKEN_LOGIN_PATH} HTTP/1.1",
                    [("Host", resources_probe.OPEN_HOST), ("Content-Type", "application/x-www-form-urlencoded"), ("Content-Length", str(len(_token_form(seed, app_id="g" * 32))))],
                    _token_form(seed, app_id="g" * 32),
                ),
                "app-id-format",
            ),
            (
                "old-timestamp",
                _request(
                    f"POST {login.TOKEN_LOGIN_PATH} HTTP/1.1",
                    [("Host", resources_probe.OPEN_HOST), ("Content-Type", "application/x-www-form-urlencoded"), ("Content-Length", str(len(_token_form(seed, timestamp_ms=old_timestamp))))],
                    _token_form(seed, timestamp_ms=old_timestamp),
                ),
                "clock-window",
            ),
            (
                "bad-timestamp-format",
                _request(
                    f"POST {login.TOKEN_LOGIN_PATH} HTTP/1.1",
                    [("Host", resources_probe.OPEN_HOST), ("Content-Type", "application/x-www-form-urlencoded"), ("Content-Length", str(len(bad_timestamp_body)))],
                    bad_timestamp_body,
                ),
                "timestamp-format",
            ),
            (
                "bad-nonce",
                _request(
                    f"POST {login.TOKEN_LOGIN_PATH} HTTP/1.1",
                    [("Host", resources_probe.OPEN_HOST), ("Content-Type", "application/x-www-form-urlencoded"), ("Content-Length", str(len(_token_form(seed, nonce="bad!"))))],
                    _token_form(seed, nonce="bad!"),
                ),
                "nonce-format",
            ),
            (
                "uppercase-signature",
                _request(
                    f"POST {login.TOKEN_LOGIN_PATH} HTTP/1.1",
                    [("Host", resources_probe.OPEN_HOST), ("Content-Type", "application/x-www-form-urlencoded"), ("Content-Length", str(len(_token_form(seed, signature="D" * 32))))],
                    _token_form(seed, signature="D" * 32),
                ),
                "signature-format",
            ),
            (
                "duplicate-form-field",
                _request(
                    f"POST {login.TOKEN_LOGIN_PATH} HTTP/1.1",
                    [("Host", resources_probe.OPEN_HOST), ("Content-Type", "application/x-www-form-urlencoded"), ("Content-Length", str(len(duplicate_body)))],
                    duplicate_body,
                ),
                "parse",
            ),
            (
                "unknown-field",
                _request(
                    f"POST {login.TOKEN_LOGIN_PATH} HTTP/1.1",
                    [("Host", resources_probe.OPEN_HOST), ("Content-Type", "application/x-www-form-urlencoded"), ("Content-Length", str(len(valid + b"&other=1")))],
                    valid + b"&other=1",
                ),
                "fields",
            ),
            (
                "wrong-case-token",
                _request(
                    f"POST {login.TOKEN_LOGIN_PATH} HTTP/1.1",
                    [("Host", resources_probe.OPEN_HOST), ("Content-Type", "application/x-www-form-urlencoded"), ("Content-Length", str(len(valid.replace(b"token=", b"Token="))))],
                    valid.replace(b"token=", b"Token="),
                ),
                "fields",
            ),
            (
                "json-body",
                _request(
                    f"POST {login.TOKEN_LOGIN_PATH} HTTP/1.1",
                    [("Host", resources_probe.OPEN_HOST), ("Content-Type", "application/json"), ("Content-Length", "2")],
                    b"{}",
                ),
                "encoding",
            ),
            (
                "query-not-allowed",
                _request(
                    f"POST {login.TOKEN_LOGIN_PATH}?nonce=abcdef HTTP/1.1",
                    [("Host", resources_probe.OPEN_HOST), ("Content-Type", "application/x-www-form-urlencoded"), ("Content-Length", str(len(valid)))],
                    valid,
                ),
                "query",
            ),
            (
                "duplicate-content-length",
                _request(
                    f"POST {login.TOKEN_LOGIN_PATH} HTTP/1.1",
                    [("Host", resources_probe.OPEN_HOST), ("Content-Type", "application/x-www-form-urlencoded"), ("Content-Length", str(len(valid))), ("Content-Length", str(len(valid)))],
                    valid,
                ),
                "parse",
            ),
            (
                "wrong-host",
                _request(
                    f"POST {login.TOKEN_LOGIN_PATH} HTTP/1.1",
                    [("Host", resources_probe.BASE_HOST), ("Content-Type", "application/x-www-form-urlencoded"), ("Content-Length", str(len(valid)))],
                    valid,
                ),
                "parse",
            ),
            (
                "oversized-body",
                _request(
                    f"POST {login.TOKEN_LOGIN_PATH} HTTP/1.1",
                    [("Host", resources_probe.OPEN_HOST), ("Content-Type", "application/x-www-form-urlencoded"), ("Content-Length", str(login.MAX_BODY_BYTES + 1))],
                ),
                "parse",
            ),
            (
                "missing-content-length",
                _request(
                    f"POST {login.TOKEN_LOGIN_PATH} HTTP/1.1",
                    [("Host", resources_probe.OPEN_HOST), ("Content-Type", "application/x-www-form-urlencoded")],
                ),
                "parse",
            ),
        ]
        async with _RunningService(context, prepared) as running:
            for label, request, expected_reason in cases:
                with self.subTest(case=label):
                    response = await _tls_exchange(prepared.row["port"], request)
                    self.assertEqual(_status(response), 400)
                    event = await running.next_event("sdk_token_request_shape")
                    self.assertFalse(event["request_contract_matched"])
                    self.assertFalse(event["signature_authenticated"])
                    self.assertEqual(event["contract_rejection_reason"], expected_reason)
                    self.assertNotIn(SENTINEL, running.output.getvalue())

            get_response = await _tls_exchange(
                prepared.row["port"],
                _request(
                    f"GET {login.TOKEN_LOGIN_PATH}?token={seed.sdk_token} HTTP/1.1",
                    [("Host", resources_probe.OPEN_HOST)],
                ),
            )
            self.assertEqual(_status(get_response), 400)
            get_event = await running.next_event("sdk_token_request_shape")
            self.assertFalse(get_event["request_contract_matched"])
            self.assertEqual(get_event["contract_rejection_reason"], "method")
            self.assertTrue(get_event["local_seed_token_matched"])

    async def test_old_seed_cannot_receive_profile(self):
        now_ms = time.time_ns() // 1_000_000
        seed = _make_seed(created_ms=now_ms - login.MAX_SEED_AGE_MS - 1, prefix="f")
        context = self.make_context(seed_bytes=seed_module.serialize_seed(seed))
        prepared = login.prepare(context)
        request_body = _token_form(seed)
        request = _request(
            f"POST {login.TOKEN_LOGIN_PATH} HTTP/1.1",
            [("Host", resources_probe.OPEN_HOST), ("Content-Type", "application/x-www-form-urlencoded"), ("Content-Length", str(len(request_body)))],
            request_body,
        )
        async with _RunningService(context, prepared) as running:
            response = await _tls_exchange(prepared.row["port"], request)
            event = await running.next_event("sdk_token_request_shape")
        self.assertEqual(_status(response), 400)
        self.assertTrue(event["local_seed_token_matched"])
        self.assertFalse(event["request_contract_matched"])
        self.assertEqual(event["contract_rejection_reason"], "seed-window")

    async def test_mix_route_is_metadata_only_and_never_accepts(self):
        seed = _make_seed(prefix="1")
        context = self.make_context(seed_bytes=seed_module.serialize_seed(seed))
        prepared = login.prepare(context)
        get_request = _request(
            f"GET {login.MIX_LOGIN_PATH}?token={seed.sdk_token}&channelToken={SENTINEL}&opaque={SENTINEL} HTTP/1.1",
            [("Host", resources_probe.OPEN_HOST)],
        )
        post_body = json.dumps(
            {"token": seed.sdk_token, "channelUserId": 123, "private": SENTINEL},
            separators=(",", ":"),
        ).encode("utf-8")
        post_request = _request(
            f"POST {login.MIX_LOGIN_PATH} HTTP/1.1",
            [("Host", resources_probe.OPEN_HOST), ("Content-Type", "application/json"), ("Content-Length", str(len(post_body)))],
            post_body,
        )
        async with _RunningService(context, prepared) as running:
            get_response = await _tls_exchange(prepared.row["port"], get_request)
            get_event = await running.next_event("sdk_mix_request_shape")
            post_response = await _tls_exchange(prepared.row["port"], post_request)
            post_event = await running.next_event("sdk_mix_request_shape")
        self.assertEqual(_status(get_response), 400)
        self.assertEqual(_status(post_response), 400)
        self.assertEqual(get_event["observation_state"], "parsed")
        self.assertEqual(post_event["observation_state"], "parsed")
        self.assertEqual(get_event["unknown_field_count"], 1)
        self.assertEqual(post_event["unknown_field_count"], 1)
        self.assertTrue(get_event["local_seed_token_matched"])
        self.assertTrue(post_event["local_seed_token_matched"])
        self.assertNotIn(SENTINEL, running.output.getvalue())
        self.assertNotIn(seed.sdk_token, running.output.getvalue())

    async def test_mix_envelope_diagnostic_extracts_unknown_json_shape_without_values(self):
        seed = _make_seed(prefix="3")
        context = self.make_context(seed_bytes=seed_module.serialize_seed(seed))
        prepared = login.prepare(context)
        nested = json.dumps(
            {
                "userId": seed.sdk_user_id,
                "token": seed.sdk_token,
                "deviceInfo": {"platform": "pc"},
            },
            separators=(",", ":"),
        )
        body = urlencode(
            {
                "appId": "307",
                "channelId": "9",
                "nonce": "Ab12Cd",
                "signature": "d" * 32,
                "timestamp": str(time.time_ns() // 1_000_000),
                "channelLoginData": nested,
            }
        ).encode("ascii")
        request = _request(
            f"POST {login.MIX_LOGIN_PATH} HTTP/1.1",
            [
                ("Host", resources_probe.OPEN_HOST),
                ("Content-Type", "application/x-www-form-urlencoded"),
                ("Content-Length", str(len(body))),
            ],
            body,
        )
        foreign_body = urlencode(
            {
                "channelLoginData": json.dumps(
                    {"userId": seed.sdk_user_id + 1, "token": "foreign-token"},
                    separators=(",", ":"),
                )
            }
        ).encode("ascii")
        foreign_request = _request(
            f"POST {login.MIX_LOGIN_PATH} HTTP/1.1",
            [
                ("Host", resources_probe.OPEN_HOST),
                ("Content-Type", "application/x-www-form-urlencoded"),
                ("Content-Length", str(len(foreign_body))),
            ],
            foreign_body,
        )

        async with _RunningService(context, prepared) as running:
            response = await _tls_exchange(prepared.row["port"], request)
            request_event = await running.next_event("sdk_mix_request_shape")
            event = await running.next_event("sdk_mix_envelope_shape")
            foreign_response = await _tls_exchange(prepared.row["port"], foreign_request)
            foreign_event = await running.next_event("sdk_mix_envelope_shape")

        self.assertEqual(_status(response), 400)
        self.assertEqual(_status(foreign_response), 400)
        self.assertEqual(request_event["observation_state"], "parsed")
        self.assertEqual(event["classification"], "parsed")
        self.assertEqual(event["format"], "form")
        self.assertEqual(
            set(event) - {"connection", "role", "instance", "event"},
            {
                "classification",
                "format",
                "top_fields",
                "nested_fields",
                "top_fields_truncated",
                "nested_fields_truncated",
                "unsafe_name_withheld",
                "local_seed_token_seen",
                "local_sdk_user_id_seen",
            },
        )
        self.assertTrue(event["local_seed_token_seen"])
        self.assertTrue(event["local_sdk_user_id_seen"])
        top_field = next(
            field for field in event["top_fields"] if field["name"] == "channelLoginData"
        )
        self.assertEqual(top_field["value_type"], "string")
        self.assertEqual(top_field["nested_format"], "json-object")
        self.assertLessEqual(top_field["length"], login.MAX_STRING_LENGTH_METADATA)
        nested_fields = {
            field["name"]: field
            for field in event["nested_fields"]
            if field["parent_name"] == "channelLoginData"
        }
        self.assertEqual(set(nested_fields), {"userId", "token", "deviceInfo"})
        self.assertEqual(nested_fields["userId"]["value_type"], "integer")
        self.assertEqual(nested_fields["token"]["value_type"], "string")
        self.assertFalse(foreign_event["local_seed_token_seen"])
        self.assertFalse(foreign_event["local_sdk_user_id_seen"])
        self.assertNotIn(seed.sdk_token, json.dumps(event))
        self.assertNotIn(str(seed.sdk_user_id), json.dumps(event))
        self.assertNotIn(seed.sdk_token, running.output.getvalue())
        self.assertNotIn(str(seed.sdk_user_id), running.output.getvalue())

    async def test_mix_envelope_diagnostic_withholds_unsafe_names(self):
        seed = _make_seed(prefix="4")
        context = self.make_context(seed_bytes=seed_module.serialize_seed(seed))
        prepared = login.prepare(context)
        unsafe_name = "private_12345678"
        body = urlencode({unsafe_name: SENTINEL}).encode("ascii")
        request = _request(
            f"POST {login.MIX_LOGIN_PATH} HTTP/1.1",
            [
                ("Host", resources_probe.OPEN_HOST),
                ("Content-Type", "application/x-www-form-urlencoded"),
                ("Content-Length", str(len(body))),
            ],
            body,
        )
        async with _RunningService(context, prepared) as running:
            response = await _tls_exchange(prepared.row["port"], request)
            event = await running.next_event("sdk_mix_envelope_shape")

        self.assertEqual(_status(response), 400)
        self.assertEqual(event["classification"], "parsed")
        self.assertTrue(event["unsafe_name_withheld"])
        self.assertEqual(event["top_fields"][0]["name"], "withheld")
        self.assertTrue(event["top_fields"][0]["name_withheld"])
        self.assertNotIn(unsafe_name, json.dumps(event))
        self.assertNotIn(SENTINEL, json.dumps(event))
        self.assertNotIn(unsafe_name, running.output.getvalue())
        self.assertNotIn(SENTINEL, running.output.getvalue())

    async def test_mix_envelope_diagnostic_bounds_worst_case_serialized_event(self):
        seed = _make_seed(prefix="6")
        context = self.make_context(seed_bytes=seed_module.serialize_seed(seed))
        prepared = login.prepare(context)
        top_names = [f"f{index:02d}" + "x" * 45 for index in range(32)]
        nested_names = [f"n{index:02d}" + "x" * 45 for index in range(32)]
        body_value = {name: "v" for name in top_names}
        body_value[top_names[0]] = {name: "v" for name in nested_names}
        body = json.dumps(body_value, separators=(",", ":")).encode("ascii")
        self.assertLessEqual(len(body), login.MAX_BODY_BYTES)
        request = _request(
            f"POST {login.MIX_LOGIN_PATH} HTTP/1.1",
            [
                ("Host", resources_probe.OPEN_HOST),
                ("Content-Type", "application/json"),
                ("Content-Length", str(len(body))),
            ],
            body,
        )
        async with _RunningService(context, prepared) as running:
            response = await _tls_exchange(prepared.row["port"], request)
            event = await running.next_event("sdk_mix_envelope_shape")

        self.assertEqual(_status(response), 400)
        self.assertEqual(event["classification"], "parsed")
        self.assertLessEqual(len(event["top_fields"]), 32)
        self.assertLessEqual(len(event["nested_fields"]), 32)
        self.assertTrue(event["nested_fields_truncated"])
        payload = {
            key: value
            for key, value in event.items()
            if key not in {"connection", "role", "instance", "event"}
        }
        self.assertLessEqual(len(json.dumps(payload, ensure_ascii=True).encode("ascii")), 6000)
        transported = json.dumps(
            {"event": "sdk_mix_envelope_shape", "instance": INSTANCE,
             "connection": 1, "role": "update", **payload},
            separators=(",", ":"),
        ).encode("ascii")
        self.assertLessEqual(len(transported), 8192)

    async def test_mix_envelope_diagnostic_clears_fields_for_invalid_and_bounded_failures(self):
        seed = _make_seed(prefix="5")
        context = self.make_context(seed_bytes=seed_module.serialize_seed(seed))
        prepared = login.prepare(context)
        duplicate_form = b"duplicate=x&duplicate=y"
        duplicate_inner = urlencode(
            {"channelLoginData": '{"token":"one","token":"two"}'}
        ).encode("ascii")
        deep_value: object = "leaf"
        for _ in range(login._MIX_ENVELOPE_MAX_JSON_DEPTH):
            deep_value = {"nested": deep_value}
        deep_body = urlencode(
            {"channelLoginData": json.dumps(deep_value, separators=(",", ":"))}
        ).encode("ascii")
        oversized_request = _request(
            f"POST {login.MIX_LOGIN_PATH} HTTP/1.1",
            [
                ("Host", resources_probe.OPEN_HOST),
                ("Content-Type", "application/x-www-form-urlencoded"),
                ("Content-Length", str(login.MAX_BODY_BYTES + 1)),
            ],
        )

        def _form_request(body: bytes) -> bytes:
            return _request(
                f"POST {login.MIX_LOGIN_PATH} HTTP/1.1",
                [
                    ("Host", resources_probe.OPEN_HOST),
                    ("Content-Type", "application/x-www-form-urlencoded"),
                    ("Content-Length", str(len(body))),
                ],
                body,
            )

        cases = (
            (_form_request(duplicate_form), "invalid"),
            (_form_request(duplicate_inner), "invalid"),
            (_form_request(deep_body), "invalid"),
            (oversized_request, "oversized"),
        )
        async with _RunningService(context, prepared) as running:
            for request, expected_classification in cases:
                response = await _tls_exchange(prepared.row["port"], request)
                event = await running.next_event("sdk_mix_envelope_shape")
                self.assertEqual(_status(response), 400)
                self.assertEqual(event["classification"], expected_classification)
                self.assertEqual(event["top_fields"], [])
                self.assertEqual(event["nested_fields"], [])
                self.assertFalse(event["local_seed_token_seen"])
                self.assertFalse(event["local_sdk_user_id_seen"])

    async def test_mix_query_body_value_and_type_conflicts_are_invalid(self):
        seed = _make_seed(prefix="2")
        context = self.make_context(seed_bytes=seed_module.serialize_seed(seed))
        prepared = login.prepare(context)
        value_body = f"token={seed.sdk_token}&channelId=9".encode("ascii")
        value_request = _request(
            f"POST {login.MIX_LOGIN_PATH}?token={seed.sdk_token}&channelId=8 HTTP/1.1",
            [("Host", resources_probe.OPEN_HOST), ("Content-Type", "application/x-www-form-urlencoded"), ("Content-Length", str(len(value_body)))],
            value_body,
        )
        type_body = json.dumps(
            {"token": seed.sdk_token, "channelId": 9}, separators=(",", ":")
        ).encode("ascii")
        type_request = _request(
            f"POST {login.MIX_LOGIN_PATH}?token={seed.sdk_token}&channelId=9 HTTP/1.1",
            [("Host", resources_probe.OPEN_HOST), ("Content-Type", "application/json"), ("Content-Length", str(len(type_body)))],
            type_body,
        )
        async with _RunningService(context, prepared) as running:
            for request in (value_request, type_request):
                response = await _tls_exchange(prepared.row["port"], request)
                event = await running.next_event("sdk_mix_request_shape")
                self.assertEqual(_status(response), 400)
                self.assertEqual(event["observation_state"], "invalid")
                self.assertFalse(event["local_seed_token_matched"])
        self.assertNotIn(seed.sdk_token, running.output.getvalue())

    async def test_timeout_eof_and_cancellation_are_bounded(self):
        class _TimeoutReader:
            async def readexactly(self, _amount):
                await asyncio.sleep(0.1)

        class _EofReader:
            async def readexactly(self, amount):
                raise asyncio.IncompleteReadError(b"x", amount)

        with patch.object(resources_probe, "REQUEST_TIMEOUT_SECONDS", 0.01):
            _body_bytes, state = await login._token_probe._read_body(_TimeoutReader(), 3)
            self.assertEqual(state, "timeout")
        _body_bytes, state = await login._token_probe._read_body(_EofReader(), 3)
        self.assertEqual(state, "eof")
        task = asyncio.create_task(login._token_probe._read_body(_TimeoutReader(), 3))
        await asyncio.sleep(0)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task

    def test_run_contract_validates_before_serve_and_exports_runtime_identity(self):
        context = self.make_context()
        self.assertTrue(callable(login.runtime_identity))
        with patch.object(login._resources, "serve", new=AsyncMock(return_value=0)) as serve:
            with redirect_stderr(StringIO()):
                self.assertEqual(login.run({"manifest": {"entry": "wrong"}}), 1)
            serve.assert_not_called()

        with patch.object(login._resources, "serve", new=AsyncMock(return_value=7)) as serve:
            self.assertEqual(login.run(context), 7)
        serve.assert_awaited_once()
        self.assertIs(serve.await_args.args[0], context)
        self.assertEqual(serve.await_args.args[1].extension.MODE, login.MODE)


if __name__ == "__main__":
    unittest.main()
