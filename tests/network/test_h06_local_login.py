from __future__ import annotations

import asyncio
from contextlib import redirect_stdout
import hashlib
import json
from io import StringIO
from pathlib import Path
from types import MappingProxyType
import unittest
from unittest.mock import AsyncMock, Mock, patch

from v5_server.business import h05_tls_resources_probe as resources
from v5_server.business import h06_local_login as login
from v5_server.business import local_mix_identity as mix_module
from v5_server.business.h06_session import SCHEMA_SHA256


ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"


def _mix_identity() -> mix_module.LocalMixIdentity:
    mix_user_id = 2_345_678_901
    return mix_module.LocalMixIdentity(
        identity_id="123e4567-e89b-42d3-a456-426614174000",
        created_unix_ms=1_800_000_000_000,
        sdk_seed_id="123e4567-e89b-42d3-a456-426614174001",
        sdk_seed_sha256="a" * 64,
        mix_user_id=mix_user_id,
        mix_token="b" * 32 + "." + str(mix_user_id),
    )


def _identity(mix_identity: mix_module.LocalMixIdentity, game_port: int) -> dict[str, object]:
    return {
        "account": str(mix_identity.mix_user_id),
        "gateway_password": mix_identity.mix_token,
        "channel_id": 9,
        "app_id": login.APP_ID,
        "platform_type": login.PLATFORM_TYPE,
        "server_id": 7,
        "game_ip": "127.0.0.1",
        "game_port": game_port,
        "user_id": 9_876_543_210,
    }


def _local_config(mix_identity: mix_module.LocalMixIdentity, game_port: int) -> dict[str, object]:
    return {
        "format_version": 1,
        "tuple": {"app": 307, "resource": 321, "version": "5.3.1"},
        "mode": login.MODE,
        "local_mix_identity_sha256": "a" * 64,
        "identity": _identity(mix_identity, game_port),
    }


class _MixExtension:
    MODE = "tls-mix-login"

    def __init__(self, identity, digest):
        self.local_mix_identity = identity
        self.local_mix_identity_sha256 = digest
        self.local_sdk_cache_seed_sha256 = "c" * 64
        self.local_seed_id = "synthetic-local-seed"
        self.sdk_token_response_sha256 = "d" * 64
        self._delegated = 0

    def health_response(self, instance, digest):
        body = json.dumps(
            {
                "instance": instance,
                "manifest_sha256": digest,
                "mode": self.MODE,
                "sdk_passed": False,
                "business_passed": False,
                "business_acceptance": False,
                "hall_passed": False,
                "local_sdk_cache_seed_sha256": self.local_sdk_cache_seed_sha256,
                "local_seed_id": self.local_seed_id,
                "sdk_token_response_sha256": self.sdk_token_response_sha256,
                "local_mix_identity_sha256": self.local_mix_identity_sha256,
            },
            separators=(",", ":"),
        ).encode("ascii")
        return resources._json_response(body)

    def parse_plain_header(self, raw, instance):
        return None

    async def handle_request(self, reader, raw, role):
        self._delegated += 1
        return resources.ExtensionResult(resources._json_response(b"{}"), "base")


def _fake_prepared(context, identity, mix_digest):
    sdk_row = next(row for row in context["manifest"]["listeners"] if row["capability"] == "sdk")
    return resources._Prepared(
        row=MappingProxyType(dict(sdk_row)),
        tls_contexts=MappingProxyType({"base": object(), "update": object()}),
        base_response=b"{}",
        update_response=b"{}",
        resource_index=b"local-index",
        extension=_MixExtension(identity, mix_digest),
    )


def _context() -> tuple[dict, mix_module.LocalMixIdentity]:
    identity = _mix_identity()
    mix_identity_bytes = b"synthetic-local-mix-identity"
    mix_digest = hashlib.sha256(mix_identity_bytes).hexdigest()
    artifacts = {
        role: ("synthetic-" + role).encode("ascii")
        for role in login.ARTIFACT_ROLES
    }
    artifacts["local_mix_identity"] = mix_identity_bytes
    artifacts["schema"] = SCHEMA_PATH.read_bytes()
    session_config = _local_config(identity, 18185)
    session_config["local_mix_identity_sha256"] = mix_digest
    artifacts["local_session_config"] = json.dumps(
        session_config, separators=(",", ":"), allow_nan=False
    ).encode("ascii")
    rows = [
        {"capability": "sdk", "address": "127.0.0.1", "port": 18183},
        {"capability": "gateway", "address": "127.0.0.1", "port": 18184},
        {"capability": "authentication", "address": "127.0.0.1", "port": 18185},
    ]
    declared = {
        role: {
            "path": "synthetic-" + role,
            "sha256": hashlib.sha256(raw).hexdigest(),
        }
        for role, raw in artifacts.items()
    }
    manifest = {
        "phase": "authentication",
        "entry": login.ENTRY,
        "disabled_phases": list(login.DISABLED_PHASES),
        "required_roles": list(login.ARTIFACT_ROLES),
        "artifacts": declared,
        "listeners": rows,
        "handlers": {
            "sdk": list(login.HANDLERS),
            "gateway": [10038],
            "authentication": [10042],
        },
        "cwd": str(ROOT.resolve()),
    }
    context = {
        "manifest": manifest,
        "artifacts": artifacts,
        "instance_id": "h06-local-login-test",
        "manifest_sha256": "e" * 64,
        "hall_passed": False,
    }
    return context, identity


def _request(target: str, *, method: str = "GET", host: str = resources.BASE_HOST, extra=()) -> bytes:
    headers = [("Host", host), *extra]
    return (
        f"{method} {target} HTTP/1.1\r\n".encode("ascii")
        + b"".join(f"{name}: {value}\r\n".encode("ascii") for name, value in headers)
        + b"\r\n"
    )


def _response_status(response: bytes) -> int:
    return int(response.split(b" ", 2)[1])


def _response_body(response: bytes) -> bytes:
    return response.split(b"\r\n\r\n", 1)[1]


class H06LocalLoginPrepareTests(unittest.TestCase):
    def test_prepare_binds_real_authentication_manifest_and_nine_field_identity(self):
        context, identity = _context()
        mix_digest = hashlib.sha256(context["artifacts"]["local_mix_identity"]).hexdigest()
        with (
            patch.object(
                login._mix_login,
                "_startup_config",
                return_value={
                    "mode": login._mix_login.MODE,
                    "local_mix_identity_sha256": mix_digest,
                },
            ),
            patch.object(
                login._mix_login,
                "prepare_from_binding",
                side_effect=lambda actual, binding: _fake_prepared(actual, identity, mix_digest),
            ) as prepare_mix,
        ):
            broker, local, prepared, rows = login.prepare(context)

        self.assertEqual(prepare_mix.call_args.args[0], context)
        self.assertIs(prepare_mix.call_args.args[1].artifacts, context["artifacts"])
        session_config = json.loads(context["artifacts"]["local_session_config"])
        self.assertEqual(set(session_config["identity"]), set(login.LOCAL_IDENTITY_FIELDS))
        self.assertIsNone(local.register_timestamp)
        self.assertIsNone(local.uid_sign)
        self.assertEqual(set(rows), {"sdk", "gateway", "authentication"})
        self.assertEqual(prepared.row["port"], 18183)
        self.assertEqual(prepared.extension.MODE, login.MODE)
        self.assertEqual(prepared.extension.schema_sha256, SCHEMA_SHA256)
        self.assertIsNotNone(broker)

        health_response = prepared.extension.health_response(
            context["instance_id"], context["manifest_sha256"]
        )
        health = json.loads(_response_body(health_response))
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
                "local_sdk_cache_seed_sha256",
                "local_seed_id",
                "sdk_token_response_sha256",
                "local_mix_identity_sha256",
                "local_session_config_sha256",
                "schema_sha256",
            },
        )
        self.assertEqual(health["mode"], login.MODE)
        self.assertEqual(
            health["local_session_config_sha256"],
            hashlib.sha256(context["artifacts"]["local_session_config"]).hexdigest(),
        )

    def test_prepare_rejects_phase_entry_roles_handler_schema_and_artifact_links_pre_mix(self):
        cases = []

        context, _ = _context()
        bad = dict(context)
        bad["manifest"] = dict(context["manifest"], phase="gateway")
        cases.append(("phase", bad, "h06-phase-binding"))

        context, _ = _context()
        bad = dict(context)
        bad["manifest"] = dict(context["manifest"], entry="v5_server.business.h05_tls_mix_login")
        cases.append(("entry", bad, "h06-entry-binding"))

        context, _ = _context()
        bad = dict(context)
        bad_manifest = dict(context["manifest"])
        bad_manifest["handlers"] = dict(bad_manifest["handlers"], authentication=[10042, 10043])
        bad["manifest"] = bad_manifest
        cases.append(("handler", bad, "h06-handler-binding"))

        context, _ = _context()
        bad = dict(context)
        bad_manifest = dict(context["manifest"])
        bad_specs = dict(bad_manifest["artifacts"])
        bad_specs["schema"] = dict(bad_specs["schema"], sha256="0" * 64)
        bad_manifest["artifacts"] = bad_specs
        bad["manifest"] = bad_manifest
        cases.append(("schema", bad, "h06-artifact-link-invalid"))

        with patch.object(login._mix_login, "prepare_from_binding", side_effect=AssertionError("Mix preparation reached")):
            for name, bad_context, expected in cases:
                with self.subTest(case=name), self.assertRaises(login.ProbeError) as caught:
                    login.prepare(bad_context)
                self.assertEqual(caught.exception.code, expected)

    def test_local_session_config_rejects_duplicate_nonfinite_wrong_types_and_future_fields(self):
        context, identity = _context()
        value = _local_config(identity, 18185)
        value["local_mix_identity_sha256"] = "a" * 64

        duplicate = b'{"format_version":1,"format_version":1}'
        with self.assertRaises(login.ProbeError) as caught:
            login._parse_local_session_config(duplicate)
        self.assertEqual(caught.exception.code, "h06-local-session-config-duplicate-key")

        with self.assertRaises(login.ProbeError) as caught:
            login._parse_local_session_config(b'{"format_version":NaN}')
        self.assertEqual(caught.exception.code, "h06-local-session-config-invalid")

        future = json.loads(json.dumps(value))
        future["identity"]["uid_sign"] = "future-placeholder"
        with self.assertRaises(login.ProbeError) as caught:
            login._parse_local_session_config(json.dumps(future).encode("ascii"))
        self.assertEqual(caught.exception.code, "h06-local-session-config-identity-fields")

        wrong_integer = json.loads(json.dumps(value))
        wrong_integer["identity"]["channel_id"] = True
        with self.assertRaises(login.ProbeError) as caught:
            login._parse_local_session_config(json.dumps(wrong_integer).encode("ascii"))
        self.assertEqual(caught.exception.code, "h06-local-session-config-identity-integer")

        wrong_platform = json.loads(json.dumps(value))
        wrong_platform["identity"]["platform_type"] = 4
        with self.assertRaises(login.ProbeError) as caught:
            login._parse_local_session_config(json.dumps(wrong_platform).encode("ascii"))
        self.assertEqual(caught.exception.code, "h06-local-session-config-platform")


class H06LocalLoginRouteTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.identity = _mix_identity()
        mix_digest = "a" * 64
        self.mix_extension = _MixExtension(self.identity, mix_digest)
        local_session = login.SessionConfig(**_identity(self.identity, 18185))
        self.server_response = login.build_server_response(local_session, 18184)
        self.extension = login._LocalLoginExtension(
            self.mix_extension,
            local_session_config_sha256="b" * 64,
            schema_sha256=SCHEMA_SHA256,
            server_response=self.server_response,
            mix_user_id=self.identity.mix_user_id,
        )

    async def test_exact_server_query_returns_one_local_region(self):
        target = (
            f"{login.SERVER_PATH}?action=server&version=307&mixId={self.identity.mix_user_id}"
        )
        result = await self.extension.handle_request(None, _request(target), "base")
        self.assertEqual(result.status, 200)
        self.assertEqual(json.loads(_response_body(result.response)), json.loads(self.server_response))
        self.assertEqual(result.request_kind, "server-list")
        event = dict(result.events[0][1])
        self.assertEqual(event, {"request_contract_matched": True, "response_kind": "local-server-list"})
        self.assertNotIn(str(self.identity.mix_user_id), repr(event))
        self.assertNotIn(self.identity.mix_token, repr(event))

    async def test_invalid_route_variants_are_bounded_and_base_route_delegates(self):
        mix_id = str(self.identity.mix_user_id)
        cases = [
            (f"{login.SERVER_PATH}?action=server&action=server&version=307&mixId={mix_id}", 400),
            (f"{login.SERVER_PATH}?action=server&version=307&mixId={mix_id}&extra=x", 400),
            (f"{login.SERVER_PATH}?action=server&version=307&mixId=%Q0", 400),
            (f"{login.SERVER_PATH}?action=base&version=307&mixId={mix_id}", 404),
            (f"{login.SERVER_PATH}?action=server&version=309&mixId={mix_id}", 404),
            (f"{login.SERVER_PATH}?action=server&version=307&mixId=1234567890", 400),
        ]
        for target, expected in cases:
            with self.subTest(target=target):
                result = await self.extension.handle_request(None, _request(target), "base")
                self.assertEqual(_response_status(result.response), expected)

        wrong_method = await self.extension.handle_request(
            None,
            _request(
                f"{login.SERVER_PATH}?action=server&version=307&mixId={mix_id}",
                method="POST",
            ),
            "base",
        )
        self.assertEqual(wrong_method.status, 400)

        wrong_host = await self.extension.handle_request(
            None,
            _request(
                f"{login.SERVER_PATH}?action=server&version=307&mixId={mix_id}",
                host="open.ys4fun.com",
            ),
            "base",
        )
        self.assertEqual(wrong_host.status, 400)

        for name, value in (
            ("Content-Type", "application/json"),
            ("Expect", "100-continue"),
        ):
            with self.subTest(body_header=name):
                result = await self.extension.handle_request(
                    None,
                    _request(
                        f"{login.SERVER_PATH}?action=server&version=307&mixId={mix_id}",
                        extra=((name, value),),
                    ),
                    "base",
                )
                self.assertEqual(result.status, 400)

        for name, value in (("Content-Length", "1"), ("Transfer-Encoding", "chunked")):
            with self.subTest(forbidden_header=name):
                with self.assertRaises(resources._RequestRejected):
                    await self.extension.handle_request(
                        None,
                        _request(
                            f"{login.SERVER_PATH}?action=server&version=307&mixId={mix_id}",
                            extra=((name, value),),
                        ),
                        "base",
                    )

        empty_body = await self.extension.handle_request(
            None,
            _request(
                f"{login.SERVER_PATH}?action=server&version=307&mixId={mix_id}",
                extra=(("Content-Length", "0"),),
            ),
            "base",
        )
        self.assertEqual(empty_body.status, 200)

        base = await self.extension.handle_request(
            None, _request(resources.BASE_PATH_QUERY), "base"
        )
        self.assertEqual(base.request_kind, "base")
        self.assertEqual(self.mix_extension._delegated, 1)

    async def test_native_hotfix_gateway_alias_keeps_local_identity_and_strict_headers(self):
        target = resources.BASE_PATH_QUERY.replace("version=307", "version=308")
        delegate = AsyncMock(return_value=resources.ExtensionResult(resources._json_response(b"{}"), "base"))
        self.mix_extension.handle_request = delegate
        result = await self.extension.handle_request(None, _request(target), "base")
        self.assertEqual(result.status, 200)
        self.assertEqual(delegate.call_args.args[1], _request(resources.BASE_PATH_QUERY))
        self.assertEqual(dict(result.events[-1][1]), {"requested_app": 308, "local_app": 307, "local_resource": 321})
        for variant in (_request(target, method="POST"), _request(target, host="open.ys4fun.com"),
                        _request(target, extra=(("Content-Length", "1"),))):
            with self.subTest(variant=variant), self.assertRaises(resources._RequestRejected):
                await self.extension.handle_request(None, variant, "base")
        delegate.assert_awaited_once()
        good = f"{login.SERVER_PATH}?action=server&version=308&mixId={self.identity.mix_user_id}"
        result = await self.extension.handle_request(None, _request(good), "base")
        self.assertEqual(result.status, 200)
        self.assertEqual(json.loads(_response_body(result.response)), json.loads(self.server_response))
        bad = good.replace(str(self.identity.mix_user_id), "1234567890")
        result = await self.extension.handle_request(None, _request(bad), "base")
        self.assertEqual(result.status, 400)
        for target in (resources.BASE_PATH_QUERY.replace("version=307", "version=309"),
                       resources.BASE_PATH_QUERY.replace("version=307", "version=308") + "&extra=x"):
            result = await self.extension.handle_request(None, _request(target), "base")
            self.assertNotEqual(result.status, 200)


class _FakeServer:
    def __init__(self):
        self.close = Mock()
        self.wait_closed = AsyncMock()


class H06AdditionalListenerTests(unittest.IsolatedAsyncioTestCase):
    async def test_partial_bind_failure_closes_bound_sockets_and_never_reports_ready(self):
        rows = [
            {"capability": "sdk", "address": "127.0.0.1", "port": 19183},
            {"capability": "gateway", "address": "127.0.0.1", "port": 19184},
            {"capability": "authentication", "address": "127.0.0.1", "port": 19185},
        ]
        context = {
            "manifest": {"listeners": rows, "phase": "authentication"},
            "instance_id": "partial-bind-test",
            "manifest_sha256": "f" * 64,
        }
        prepared = resources._Prepared(
            row=MappingProxyType(dict(rows[0])),
            tls_contexts=MappingProxyType({}),
            base_response=b"{}",
            update_response=b"{}",
            resource_index=b"x",
        )
        async def no_op(_reader, _writer):
            return None

        additional = (
            resources.AdditionalListener("gateway", rows[1], no_op),
            resources.AdditionalListener("authentication", rows[2], no_op),
        )
        output = StringIO()
        servers = [_FakeServer(), _FakeServer()]
        attempts = 0

        async def bind(*_args, **_kwargs):
            nonlocal attempts
            attempts += 1
            if attempts == 3:
                raise OSError("occupied")
            return servers[attempts - 1]

        with (
            patch.object(resources.asyncio, "start_server", new=AsyncMock(side_effect=bind)) as start_server,
            redirect_stdout(output),
        ):
            result = await resources.serve(
                context, prepared, additional_listeners=additional
            )

        self.assertEqual(result, 1)
        self.assertEqual(start_server.await_count, 3)
        for server in servers:
            server.close.assert_called_once()
            server.wait_closed.assert_awaited_once()
        events = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertFalse(any(item["event"] == "ready" for item in events))
        failed = next(item for item in events if item["event"] == "listener_failed")
        self.assertEqual(failed["capability"], "authentication")

    async def test_declared_additional_listener_omission_rejects_before_any_bind(self):
        rows = [
            {"capability": "sdk", "address": "127.0.0.1", "port": 19283},
            {"capability": "gateway", "address": "127.0.0.1", "port": 19284},
            {"capability": "authentication", "address": "127.0.0.1", "port": 19285},
        ]
        context = {
            "manifest": {"listeners": rows, "phase": "authentication"},
            "instance_id": "incomplete-listeners-test",
            "manifest_sha256": "f" * 64,
        }
        prepared = resources._Prepared(
            row=MappingProxyType(dict(rows[0])),
            tls_contexts=MappingProxyType({}),
            base_response=b"{}",
            update_response=b"{}",
            resource_index=b"x",
        )
        async def no_op(_reader, _writer):
            return None

        with patch.object(resources.asyncio, "start_server") as start_server:
            with self.assertRaises(resources.ProbeError) as caught:
                await resources.serve(
                    context,
                    prepared,
                    additional_listeners=(
                        resources.AdditionalListener("gateway", rows[1], no_op),
                    ),
                )
        self.assertEqual(caught.exception.code, "h05-additional-listener-binding")
        start_server.assert_not_called()

