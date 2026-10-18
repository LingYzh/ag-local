from __future__ import annotations

import asyncio
import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, call, patch


ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = Path(__file__).resolve().parent
for path in (str(ROOT), str(NETWORK_TESTS)):
    if path not in sys.path:
        sys.path.insert(0, path)

import test_h06_local_login as login_support
import test_h06_local_voice_login as voice_support
from v5_server.business import h06_local_authentication as authentication
from v5_server.business import h06_local_login as login
from v5_server.business import h06_local_voice_login as voice
from v5_server.business.h06_session import SessionBroker, SessionConfig
from v5_server.network.codec import Codec
from v5_server.network.framing import (
    ClientFrame,
    decode_server_frame,
    encode_client_frame,
)


_AUTH_IDENTITY_FIELDS = (*login.LOCAL_IDENTITY_FIELDS, "register_timestamp", "uid_sign")
_AUTH_UID_SIGN = "0123456789abcdef" * 2
_AUTH_REGISTER_TIMESTAMP = 1_700_000_000


def _authentication_context(package: bytes, indexes: dict[str, bytes]):
    context, mix_identity = voice_support._voice_context(package, indexes)
    context = copy.deepcopy(context)
    session_config = json.loads(context["artifacts"]["local_session_config"])
    identity = login_support._identity(mix_identity, 18185)
    identity.update(
        register_timestamp=_AUTH_REGISTER_TIMESTAMP,
        uid_sign=_AUTH_UID_SIGN,
    )
    session_config["mode"] = authentication.MODE
    session_config["identity"] = identity
    _replace_session_config(context, session_config)

    manifest = context["manifest"]
    manifest["entry"] = authentication.ENTRY
    manifest["required_roles"] = list(authentication.ARTIFACT_ROLES)
    manifest["handlers"]["sdk"] = list(authentication.HANDLERS)
    manifest["handlers"]["authentication"] = [10042, 10200]
    return context, mix_identity


def _replace_session_config(context, value) -> None:
    raw = json.dumps(value, separators=(",", ":"), allow_nan=False).encode("ascii")
    context["artifacts"]["local_session_config"] = raw
    context["manifest"]["artifacts"]["local_session_config"]["sha256"] = (
        hashlib.sha256(raw).hexdigest()
    )


def _synthetic_voice_artifacts():
    package = voice_support._synthetic_package()
    indexes = {
        language: voice_support._synthetic_index(language)
        for language in ("ja", "zh")
    }
    return package, indexes


def _prepare_error(context, package, indexes, expected_code: str) -> None:
    mix_digest = hashlib.sha256(context["artifacts"]["local_mix_identity"]).hexdigest()
    with (
        voice_support._synthetic_pins(package, indexes),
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
            side_effect=AssertionError("Mix preparation must not run after admission rejects"),
        ) as prepare_mix,
    ):
        with unittest.TestCase().assertRaises(login.ProbeError) as caught:
            authentication.prepare(context)
    if caught.exception.code != expected_code:
        raise AssertionError(
            f"expected {expected_code!r}, got {caught.exception.code!r}"
        )
    prepare_mix.assert_not_called()


class H06LocalAuthenticationAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.package, self.indexes = _synthetic_voice_artifacts()

    def test_contract_reuses_voice_manifest_and_requires_native_10200_handler(self):
        context, _mix_identity = _authentication_context(self.package, self.indexes)
        mix_digest = hashlib.sha256(context["artifacts"]["local_mix_identity"]).hexdigest()
        with (
            voice_support._synthetic_pins(self.package, self.indexes),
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
                side_effect=lambda actual, _binding: login_support._fake_prepared(
                    actual, login_support._mix_identity(), mix_digest
                ),
            ),
        ):
            broker, local, prepared, rows = authentication.prepare(context)

        self.assertIsNotNone(broker)
        self.assertEqual(len(authentication.ARTIFACT_ROLES), 16)
        self.assertEqual(len(authentication.HANDLERS), 14)
        self.assertEqual(authentication.ARTIFACT_ROLES, voice.ARTIFACT_ROLES)
        self.assertEqual(authentication.HANDLERS, voice.HANDLERS)
        self.assertEqual(authentication.STAGE_CONTRACT.broker_mode, "authentication")
        self.assertEqual(authentication.STAGE_CONTRACT.authentication_handlers, (10042, 10200))
        self.assertEqual(authentication.STAGE_CONTRACT.session_mode, authentication.MODE)
        self.assertEqual(rows["authentication"]["port"], local.game_port)
        self.assertEqual(prepared.extension.MODE, authentication.MODE)
        self.assertEqual(local.register_timestamp, _AUTH_REGISTER_TIMESTAMP)
        self.assertEqual(local.uid_sign, _AUTH_UID_SIGN)

        health_response = prepared.extension.health_response(
            context["instance_id"], context["manifest_sha256"]
        )
        health = json.loads(health_response.split(b"\r\n\r\n", 1)[1])
        self.assertEqual(len(health), 16)
        self.assertEqual(health["mode"], authentication.MODE)
        self.assertFalse(health["sdk_passed"])
        self.assertFalse(health["business_passed"])
        self.assertFalse(health["business_acceptance"])
        self.assertFalse(health["hall_passed"])
        self.assertEqual(
            health["voice_package_list_sha256"],
            hashlib.sha256(self.package).hexdigest(),
        )

    def test_cross_stage_entry_and_old_stage_handler_contracts_stay_separate(self):
        auth_context, _mix_identity = _authentication_context(self.package, self.indexes)
        with self.assertRaises(login.ProbeError) as caught:
            login.prepare(auth_context)
        self.assertEqual(caught.exception.code, "h06-entry-binding")
        with self.assertRaises(login.ProbeError) as caught:
            voice.prepare(auth_context)
        self.assertEqual(caught.exception.code, "h06-entry-binding")

        voice_context, _mix_identity = voice_support._voice_context(
            self.package, self.indexes
        )
        with self.assertRaises(login.ProbeError) as caught:
            authentication.prepare(voice_context)
        self.assertEqual(caught.exception.code, "h06-entry-binding")

        old_context, _mix_identity = login_support._context()
        for handlers in ([10042, 10043], [10042, 10200]):
            with self.subTest(old_handlers=handlers):
                bad = copy.deepcopy(old_context)
                bad["manifest"]["handlers"]["authentication"] = handlers
                with self.assertRaises(login.ProbeError) as caught:
                    login.prepare(bad)
                self.assertEqual(caught.exception.code, "h06-handler-binding")

    def test_mismatched_contract_handler_tuple_rejects_before_artifact_use(self):
        context, _mix_identity = _authentication_context(self.package, self.indexes)
        bad_contract = login.StageContract(
            mode=authentication.MODE,
            entry=authentication.ENTRY,
            artifact_roles=authentication.ARTIFACT_ROLES,
            sdk_handlers=authentication.HANDLERS,
            session_mode=authentication.MODE,
            broker_mode="authentication",
            authentication_handlers=(10042,),
        )
        with self.assertRaises(login.ProbeError) as caught:
            login._validated_manifest_binding(context, bad_contract)
        self.assertEqual(caught.exception.code, "h06-stage-contract-invalid")

        bad_context = copy.deepcopy(context)
        bad_context["manifest"]["handlers"]["authentication"] = [10042]
        _prepare_error(bad_context, self.package, self.indexes, "h06-handler-binding")

    def test_authentication_identity_fields_are_required_exact_and_valid(self):
        context, _mix_identity = _authentication_context(self.package, self.indexes)
        source_config = json.loads(context["artifacts"]["local_session_config"])
        cases = []

        missing_timestamp = copy.deepcopy(source_config)
        missing_timestamp["identity"].pop("register_timestamp")
        cases.append(("missing timestamp", missing_timestamp, "h06-local-session-config-identity-fields"))

        missing_sign = copy.deepcopy(source_config)
        missing_sign["identity"].pop("uid_sign")
        cases.append(("missing sign", missing_sign, "h06-local-session-config-identity-fields"))

        extra = copy.deepcopy(source_config)
        extra["identity"]["placeholder"] = "local"
        cases.append(("extra field", extra, "h06-local-session-config-identity-fields"))

        zero_timestamp = copy.deepcopy(source_config)
        zero_timestamp["identity"]["register_timestamp"] = 0
        cases.append(("zero timestamp", zero_timestamp, "h06-local-session-config-authentication-identity"))

        bool_timestamp = copy.deepcopy(source_config)
        bool_timestamp["identity"]["register_timestamp"] = True
        cases.append(("boolean timestamp", bool_timestamp, "h06-local-session-config-identity-integer"))

        wide_timestamp = copy.deepcopy(source_config)
        wide_timestamp["identity"]["register_timestamp"] = 1 << 32
        cases.append(("wide timestamp", wide_timestamp, "h06-local-session-config-identity-integer"))

        uppercase_sign = copy.deepcopy(source_config)
        uppercase_sign["identity"]["uid_sign"] = "A" * 32
        cases.append(("uppercase sign", uppercase_sign, "h06-local-session-config-authentication-identity"))

        short_sign = copy.deepcopy(source_config)
        short_sign["identity"]["uid_sign"] = "a" * 31
        cases.append(("short sign", short_sign, "h06-local-session-config-authentication-identity"))

        for name, config, code in cases:
            with self.subTest(case=name):
                bad = copy.deepcopy(context)
                _replace_session_config(bad, config)
                _prepare_error(bad, self.package, self.indexes, code)

    def test_authentication_stage_rejects_nine_field_gateway_identity(self):
        context, mix_identity = _authentication_context(self.package, self.indexes)
        config = json.loads(context["artifacts"]["local_session_config"])
        config["identity"] = login_support._identity(mix_identity, 18185)
        _replace_session_config(context, config)
        _prepare_error(
            context,
            self.package,
            self.indexes,
            "h06-local-session-config-identity-fields",
        )

    def test_gateway_parser_rejects_authentication_fields_as_extras(self):
        context, _mix_identity = _authentication_context(self.package, self.indexes)
        with self.assertRaises(login.ProbeError) as caught:
            login._parse_local_session_config(
                context["artifacts"]["local_session_config"],
                expected_mode=authentication.MODE,
            )
        self.assertEqual(caught.exception.code, "h06-local-session-config-identity-fields")


class H06LocalAuthenticationTcpTests(unittest.IsolatedAsyncioTestCase):
    async def test_tcp_gateway_ticket_authentication_and_10200_boundary_has_no_10201(self):
        mix_identity = login_support._mix_identity()
        session_identity = login_support._identity(mix_identity, 18185)
        session_identity.update(
            register_timestamp=_AUTH_REGISTER_TIMESTAMP,
            uid_sign=_AUTH_UID_SIGN,
        )
        session = SessionConfig(**session_identity)
        codec = Codec(
            login_support.SCHEMA_PATH.read_bytes(), login_support.SCHEMA_SHA256
        )
        broker = SessionBroker(
            codec,
            session,
            clock=lambda: 1_700_000_100,
            token_factory=lambda: "synthetic-local-gstoken",
        )
        events: list[dict[str, object]] = []

        def event(name, **values):
            events.append({"event": name, **values})

        def tcp_handler(kind: str, capability: str):
            async def handle(reader, writer):
                try:
                    await login._serve_tcp_connection(
                        reader,
                        writer,
                        broker,
                        kind,
                        capability,
                        event,
                        broker_mode="authentication",
                    )
                finally:
                    writer.close()
                    try:
                        await writer.wait_closed()
                    except OSError:
                        pass

            return handle

        gateway_server = await asyncio.start_server(
            tcp_handler("gateway", "gateway"), "127.0.0.1", 0
        )
        auth_server = await asyncio.start_server(
            tcp_handler("game", "authentication"), "127.0.0.1", 0
        )
        gateway_writer = None
        auth_writer = None
        try:
            gateway_port = gateway_server.sockets[0].getsockname()[1]
            gateway_reader, gateway_writer = await asyncio.open_connection(
                "127.0.0.1", gateway_port
            )
            gateway_request = codec.encode(
                "p10_pb.cs_10038",
                {
                    "channel_id": session.channel_id,
                    "account": session.account,
                    "timestamp": 1_700_000_100,
                    "token": session.gateway_password,
                    "app_id": session.app_id,
                    "platform_type": session.platform_type,
                },
            )
            gateway_writer.write(
                encode_client_frame(ClientFrame(10038, 0, 0, gateway_request, 8))
            )
            await gateway_writer.drain()
            ticket_frame = await _read_server_frame(gateway_reader)
            self.assertEqual(ticket_frame.command, 10039)
            ticket = codec.decode("p10_pb.sc_10039", ticket_frame.body)
            self.assertEqual(ticket["gstoken"], "synthetic-local-gstoken")

            auth_port = auth_server.sockets[0].getsockname()[1]
            auth_reader, auth_writer = await asyncio.open_connection(
                "127.0.0.1", auth_port
            )
            auth_request = codec.encode(
                "p10_pb.cs_10042",
                {
                    "channel_id": session.channel_id,
                    "server_id": session.server_id,
                    "account": session.account,
                    "user_id": session.user_id,
                    "timestamp": ticket["timestamp"],
                    "gstoken": ticket["gstoken"],
                    "type": 0,
                    "platform_type": session.platform_type,
                    "client_vs": "307",
                    "resource_vs": "321",
                },
            )
            auth_writer.write(
                encode_client_frame(ClientFrame(10042, 0, 0, auth_request, 8))
            )
            await auth_writer.drain()
            auth_frame = await _read_server_frame(auth_reader)
            self.assertEqual(auth_frame.command, 10043)
            auth_reply = codec.decode("p10_pb.sc_10043", auth_frame.body)
            self.assertEqual(
                auth_reply,
                {
                    "result": 0,
                    "register_timestamp": _AUTH_REGISTER_TIMESTAMP,
                    "timestamp": 1_700_000_100,
                    "verify_timestamp": 316800,
                    "uid_sign": _AUTH_UID_SIGN,
                },
            )

            auth_writer.write(
                encode_client_frame(ClientFrame(10200, 0, 0, b"", 8))
            )
            await auth_writer.drain()
            auth_writer.write_eof()
            self.assertEqual(await asyncio.wait_for(auth_reader.read(), timeout=2), b"")

            self.assertEqual(
                [item["command"] for item in events if item["event"] == "phase_response_sent"],
                [10039, 10043],
            )
            self.assertNotIn(10201, [item.get("command") for item in events])
            self.assertEqual(
                [
                    (item["phase"], item["command"])
                    for item in events
                    if item["event"] == "phase_request"
                ],
                [("gateway", 10038), ("authentication", 10042), ("initialization_boundary", 10200)],
            )
        finally:
            for writer in (gateway_writer, auth_writer):
                if writer is not None:
                    writer.close()
                    try:
                        await writer.wait_closed()
                    except OSError:
                        pass
            gateway_server.close()
            auth_server.close()
            await gateway_server.wait_closed()
            await auth_server.wait_closed()

    def test_run_prepared_passes_explicit_broker_mode_to_each_tcp_listener(self):
        broker = Mock()
        prepared = object()
        rows = {
            "sdk": {"capability": "sdk", "address": "127.0.0.1", "port": 18183},
            "gateway": {"capability": "gateway", "address": "127.0.0.1", "port": 18184},
            "authentication": {
                "capability": "authentication",
                "address": "127.0.0.1",
                "port": 18185,
            },
        }

        class EmptyReader:
            async def read(self, _size):
                return b""

        class EmptyWriter:
            pass

        async def fake_serve(_context, _prepared, *, additional_listeners):
            for binding in additional_listeners:
                await binding.handler(EmptyReader(), EmptyWriter())
            return 0

        with (
            patch.object(
                login._resources,
                "_runtime_identity",
                return_value=("synthetic-instance", "a" * 64),
            ),
            patch.object(login._resources, "serve", side_effect=fake_serve),
        ):
            result = login.run_prepared(
                {},
                prepare_fn=lambda _context: (broker, None, prepared, rows),
                broker_mode="authentication",
            )

        self.assertEqual(result, 0)
        self.assertEqual(
            broker.new_connection.call_args_list,
            [call("gateway", "authentication"), call("game", "authentication")],
        )


async def _read_server_frame(reader):
    prefix = await asyncio.wait_for(reader.readexactly(2), timeout=2)
    length = int.from_bytes(prefix, "big")
    body = await asyncio.wait_for(reader.readexactly(length), timeout=2)
    return decode_server_frame(prefix + body)


if __name__ == "__main__":
    unittest.main(verbosity=2)
