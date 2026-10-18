from __future__ import annotations

import asyncio
import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch, Mock


ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = Path(__file__).resolve().parent
for path in (str(ROOT), str(NETWORK_TESTS)):
    if path not in sys.path:
        sys.path.insert(0, path)

import test_h06_local_login as login_support
import test_h06_local_voice_login as voice_support
from v5_server.business import h05_tls_resources_probe as resources
from v5_server.business import h06_local_login as login
from v5_server.business import h06_local_voice_login as voice
from v5_server.business import h07_local_initialization as initialization
from v5_server.business.h06_session import SCHEMA_SHA256, SessionEvent
from v5_server.network.framing import ClientFrame, ServerFrame, encode_client_frame
from tools.lab import run_sdk_initialization_login as initialization_controller


_REGISTER_TIMESTAMP = 1_700_000_000
_UID_SIGN = "0123456789abcdef" * 2


def _initialization_context():
    package = voice_support._synthetic_package()
    indexes = {
        language: voice_support._synthetic_index(language)
        for language in ("ja", "zh")
    }
    context, mix_identity = voice_support._voice_context(package, indexes)
    context = copy.deepcopy(context)

    session_config = json.loads(context["artifacts"]["local_session_config"])
    identity = login_support._identity(mix_identity, 18185)
    identity.update(
        register_timestamp=_REGISTER_TIMESTAMP,
        uid_sign=_UID_SIGN,
    )
    session_config["mode"] = initialization.MODE
    session_config["identity"] = identity
    session_raw = json.dumps(
        session_config, separators=(",", ":"), allow_nan=False
    ).encode("ascii")
    context["artifacts"]["local_session_config"] = session_raw

    manifest = context["manifest"]
    manifest["format_version"] = 2
    manifest["phase"] = "initialization"
    manifest["entry"] = initialization.ENTRY
    manifest["enabled_phases"] = [
        "sdk",
        "gateway",
        "authentication",
        "initialization",
    ]
    manifest["disabled_phases"] = list(initialization.DISABLED_PHASES)
    manifest["required_roles"] = list(initialization.ARTIFACT_ROLES)
    manifest["handlers"] = dict(manifest["handlers"])
    manifest["handlers"]["sdk"] = list(initialization.HANDLERS)
    manifest["handlers"]["gateway"] = [10038, 10050]
    manifest["handlers"]["authentication"] = [10042, 10200, 10050, 32108, 12026, 14034, 32132, 19036, 27012, 38014, 38016, 32054, 14042, 14102, 32044, 14046, 32016, 30002, 30008, 30020, 30014, 30022, 14106, 14108, 12002, 14104, 73020, 73016, 11010, 34024, 73012, 73014, 14100, 52004, 52014, 71106, 71108, 71114, 28010]
    manifest["artifacts"] = dict(manifest["artifacts"])
    manifest["artifacts"]["local_session_config"] = dict(
        manifest["artifacts"]["local_session_config"],
        sha256=hashlib.sha256(session_raw).hexdigest(),
    )

    extra_artifacts = {
        "content_config": b"synthetic-content-config",
        "seed": b"synthetic-initialization-seed",
        "login_plan": b"synthetic-login-plan",
        "settings_store_config": b"synthetic-settings-config",
        "navigation_catalog": b"synthetic-navigation-catalog",
        "progression_catalog": b"synthetic-progression-catalog",
    }
    for role, raw in extra_artifacts.items():
        context["artifacts"][role] = raw
        manifest["artifacts"][role] = {
            "path": f"synthetic-{role}.bytes",
            "sha256": hashlib.sha256(raw).hexdigest(),
        }
    return context, mix_identity, package, indexes


class H07LocalInitializationAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.context, self.mix_identity, self.package, self.indexes = (
            _initialization_context()
        )

    def _pins(self):
        return voice_support._synthetic_pins(self.package, self.indexes)

    def _mix_digest(self):
        return hashlib.sha256(
            self.context["artifacts"]["local_mix_identity"]
        ).hexdigest()

    def test_reward_asset_modules_are_bound_without_expanding_stage_roles(self):
        initialization_controller._validate_module_contract()
        self.assertEqual(len(initialization.ARTIFACT_ROLES), 22)
        self.assertEqual(len(initialization_controller.MODULE_PATHS), 32)
        self.assertEqual(
            initialization_controller.MODULE_PATHS[
                "v5_server.business.h07_archive_texts"
            ],
            "v5_server/business/h07_archive_texts.py",
        )
        self.assertEqual(
            initialization_controller.MODULE_PATHS[
                "v5_server.business.h07_daily_sign_rewards"
            ],
            "v5_server/business/h07_daily_sign_rewards.py",
        )
        self.assertEqual(
            initialization_controller.MODULE_PATHS["v5_server.business.h07_trust_gifts"],
            "v5_server/business/h07_trust_gifts.py",
        )
        self.assertEqual(
            initialization_controller.MODULE_PATHS["v5_server.business.h07_role_transactions"],
            "v5_server/business/h07_role_transactions.py",
        )
        self.assertEqual(
            [
                initialization_controller.MODULE_PATHS[name]
                for name in (
                    "v5_server.business.h07_favor_gifts",
                    "v5_server.business.h07_role_stories",
                    "v5_server.business.h07_role_collections",
                    "v5_server.business.h07_role_archive_rules",
                )
            ],
            [
                "v5_server/business/h07_favor_gifts.py",
                "v5_server/business/h07_role_stories.py",
                "v5_server/business/h07_role_collections.py",
                "v5_server/business/h07_role_archive_rules.py",
            ],
        )
        self.assertEqual(
            initialization_controller.MODULE_PATHS["v5_server.business.h07_task_rewards"],
            "v5_server/business/h07_task_rewards.py",
        )
        self.assertEqual(
            initialization_controller._daily_sign.SIGN_CFG_ASSET_SHA256,
            "1e4ad411d26298dc3fc7820093caae7634e42a2eecfa552df47d93cc11140225",
        )
        self.assertEqual(
            initialization_controller.MODULE_PATHS[
                "v5_server.business.h07_continuous_rewards"
            ],
            "v5_server/business/h07_continuous_rewards.py",
        )
        self.assertEqual(
            initialization_controller._continuous_rewards.SEVEN_DAY_ACTIVITY_ASSET_SHA256,
            "1a19292437045a29390548201bd811f3ad8a0444ea09cd9fe61fbb4b4df0b313",
        )
        self.assertEqual(
            initialization_controller._continuous_rewards.OFFICIAL_REWARD_CAPTURE_SHA256,
            "b7c9aef770d30634352d2fd40ef7f139377b90fdbeca36c48da1ce6cee8ef3da",
        )

    def test_prepare_preserves_legacy_settings_plan_compatibility(self):
        fake_plan = Mock()
        fake_plan._continuous_rewards_enabled = False
        mix_digest = self._mix_digest()
        with (
            self._pins(),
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
                    actual, self.mix_identity, mix_digest
                ),
            ),
            patch.object(
                initialization,
                "InitializationPlan",
                return_value=fake_plan,
            ),
        ):
            result = initialization.prepare(self.context)
        self.assertIs(result[4], fake_plan)
        fake_plan.configure_settings.assert_called_once_with(
            self.context["artifacts"]["settings_store_config"]
        )
        fake_plan.close.assert_not_called()

    def test_v2_contract_prepares_resources_health_and_plan_from_bound_artifacts(self):
        fake_plan = Mock()
        fake_plan._continuous_rewards_enabled = True
        mix_digest = self._mix_digest()
        with (
            self._pins(),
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
                    actual, self.mix_identity, mix_digest
                ),
            ),
            patch.object(
                initialization,
                "InitializationPlan",
                return_value=fake_plan,
            ) as plan_factory,
        ):
            broker, local, prepared, rows, plan = initialization.prepare(self.context)

        self.assertIsNotNone(broker)
        self.assertIs(plan, fake_plan)
        self.assertEqual(len(initialization.ARTIFACT_ROLES), 22)
        fake_plan.configure_progression.assert_called_once_with(
            self.context["artifacts"]["progression_catalog"],
            hashlib.sha256(self.context["artifacts"]["progression_catalog"]).hexdigest(),
        )
        fake_plan.configure_navigation.assert_called_once_with(
            self.context["artifacts"]["navigation_catalog"],
            hashlib.sha256(self.context["artifacts"]["navigation_catalog"]).hexdigest(),
        )
        fake_plan.configure_settings.assert_called_once_with(self.context["artifacts"]["settings_store_config"])
        self.assertEqual(
            [entry[0] for entry in fake_plan.method_calls[:3]],
            ["configure_progression", "configure_navigation", "configure_settings"],
        )
        self.assertEqual(len(initialization.HANDLERS), 21)
        self.assertEqual(initialization.STAGE_CONTRACT.phase, "initialization")
        self.assertEqual(initialization.STAGE_CONTRACT.broker_mode, "authentication")
        self.assertEqual(
            initialization.STAGE_CONTRACT.gateway_handlers,
            (10038, 10050),
        )
        self.assertEqual(
            initialization.STAGE_CONTRACT.authentication_handlers,
            (10042, 10200, 10050, 32108, 12026, 14034, 32132, 19036, 27012, 38014, 38016, 32054, 14042, 14102, 32044, 14046, 32016, 30002, 30008, 30020, 30014, 30022, 14106, 14108, 12002, 14104, 73020, 73016, 11010, 34024, 73012, 73014, 14100, 52004, 52014, 71106, 71108, 71114, 28010),
        )
        self.assertEqual(local.register_timestamp, _REGISTER_TIMESTAMP)
        self.assertEqual(local.uid_sign, _UID_SIGN)
        self.assertEqual(rows["authentication"]["port"], local.game_port)
        self.assertEqual(prepared.extension.MODE, initialization.MODE)
        plan_factory.assert_called_once_with(
            schema_raw=self.context["artifacts"]["schema"],
            content_raw=self.context["artifacts"]["content_config"],
            seed_raw=self.context["artifacts"]["seed"],
            plan_raw=self.context["artifacts"]["login_plan"],
            session_config_sha256=hashlib.sha256(
                self.context["artifacts"]["local_session_config"]
            ).hexdigest(),
        )

        self.assertEqual(
            set(prepared.fixed_resources),
            {
                resources.RESOURCE_PATH,
                voice.VOICE_PACKAGE_PATH,
                voice.VOICE_HASH_JA_PATH,
                voice.VOICE_HASH_ZH_PATH,
            },
        )
        self.assertEqual(
            prepared.fixed_resources[voice.VOICE_PACKAGE_PATH], self.package
        )
        self.assertEqual(
            prepared.fixed_resources[voice.VOICE_HASH_JA_PATH],
            self.indexes["ja"],
        )
        self.assertEqual(
            prepared.fixed_resources[voice.VOICE_HASH_ZH_PATH],
            self.indexes["zh"],
        )

        response = prepared.extension.health_response(
            self.context["instance_id"], self.context["manifest_sha256"]
        )
        health = json.loads(response.split(b"\r\n\r\n", 1)[1])
        self.assertEqual(len(health), 22)
        self.assertEqual(health["mode"], initialization.MODE)
        self.assertFalse(health["hall_passed"])
        self.assertEqual(health["schema_sha256"], SCHEMA_SHA256)
        self.assertEqual(
            health["voice_package_list_sha256"], hashlib.sha256(self.package).hexdigest()
        )
        self.assertEqual(
            health["voice_hash_ja_sha256"],
            hashlib.sha256(self.indexes["ja"]).hexdigest(),
        )
        self.assertEqual(
            health["voice_hash_zh_sha256"],
            hashlib.sha256(self.indexes["zh"]).hexdigest(),
        )
        for role, name in (
            ("content_config", "content_config_sha256"),
            ("seed", "seed_sha256"),
            ("login_plan", "login_plan_sha256"),
            ("settings_store_config", "settings_store_config_sha256"),
            ("navigation_catalog", "navigation_catalog_sha256"),
            ("progression_catalog", "progression_catalog_sha256"),
        ):
            self.assertEqual(
                health[name],
                hashlib.sha256(self.context["artifacts"][role]).hexdigest(),
            )
        session_config = json.loads(
            self.context["artifacts"]["local_session_config"]
        )
        self.assertEqual(session_config["mode"], initialization.MODE)
        self.assertEqual(
            set(session_config["identity"]),
            set((*login.LOCAL_IDENTITY_FIELDS, "register_timestamp", "uid_sign")),
        )

    def test_v2_phase_enabled_phases_disabled_phases_and_handlers_are_exact(self):
        cases = []
        bad = copy.deepcopy(self.context)
        bad["manifest"]["format_version"] = 1
        cases.append(("format", bad, "h06-phase-format-binding"))

        bad = copy.deepcopy(self.context)
        bad["manifest"]["enabled_phases"] = [
            "sdk",
            "gateway",
            "initialization",
            "authentication",
        ]
        cases.append(("enabled", bad, "h06-enabled-phase-binding"))

        bad = copy.deepcopy(self.context)
        bad["manifest"]["disabled_phases"] = list(login.DISABLED_PHASES)
        cases.append(("disabled", bad, "h06-disabled-phase-binding"))

        bad = copy.deepcopy(self.context)
        bad["manifest"]["handlers"] = dict(bad["manifest"]["handlers"])
        bad["manifest"]["handlers"]["gateway"] = [10038]
        cases.append(("gateway-handler", bad, "h06-handler-binding"))

        bad = copy.deepcopy(self.context)
        bad["manifest"]["handlers"] = dict(bad["manifest"]["handlers"])
        bad["manifest"]["handlers"]["authentication"] = [10042, 10200]
        cases.append(("authentication-handler", bad, "h06-handler-binding"))

        bad = copy.deepcopy(self.context)
        bad["manifest"]["handlers"]["authentication"] = [10042, 10200, 10050]
        cases.append(("missing-background-handler", bad, "h06-handler-binding"))

        bad = copy.deepcopy(self.context)
        bad["manifest"]["handlers"]["authentication"] = [10042, 10200, 10050, 32108]
        cases.append(("missing-bgm-handler", bad, "h06-handler-binding"))

        for command in (14034, 32132, 19036, 27012, 38014, 38016, 32054, 14042, 14102, 32044, 14046, 32016, 30002, 30008, 30020, 30014, 30022, 14106, 14108, 12002, 14104, 73020, 73016, 11010, 34024, 73012, 73014, 14100, 52004, 52014, 71106, 71108, 71114, 28010):
            bad = copy.deepcopy(self.context)
            handlers = bad["manifest"]["handlers"]["authentication"]
            handlers.remove(command)
            cases.append(("missing-batch-%d" % command, bad, "h06-handler-binding"))

        bad = copy.deepcopy(self.context)
        bad["manifest"]["handlers"]["authentication"].append(99999)
        cases.append(("unimplemented-handler", bad, "h06-handler-binding"))

        for name, context, expected in cases:
            with self.subTest(case=name), self.assertRaises(login.ProbeError) as caught:
                login._validated_manifest_binding(
                    context, initialization.STAGE_CONTRACT
                )
            self.assertEqual(caught.exception.code, expected)

    def test_previous_h06_contract_cannot_admit_initialization_roles(self):
        legacy_shaped = copy.deepcopy(self.context)
        manifest = legacy_shaped["manifest"]
        manifest["phase"] = "authentication"
        manifest["entry"] = login.ENTRY
        manifest["disabled_phases"] = list(login.DISABLED_PHASES)
        manifest.pop("format_version")
        manifest.pop("enabled_phases")

        with self.assertRaises(login.ProbeError) as caught:
            login._validated_manifest_binding(legacy_shaped, login.DEFAULT_CONTRACT)
        self.assertEqual(caught.exception.code, "h06-artifact-role-set")
        self.assertEqual(login.DEFAULT_CONTRACT.artifact_roles, login.ARTIFACT_ROLES)
        self.assertTrue(
            set(initialization.ARTIFACT_ROLES) > set(login.DEFAULT_CONTRACT.artifact_roles)
        )

    def test_progression_catalog_role_is_mandatory_and_hash_bound(self):
        cases = []

        bad = copy.deepcopy(self.context)
        bad["artifacts"].pop("progression_catalog")
        cases.append(("missing-data", bad, "h06-artifact-role-set"))

        bad = copy.deepcopy(self.context)
        bad["manifest"]["required_roles"].remove("progression_catalog")
        cases.append(("missing-role", bad, "h06-artifact-role-set"))

        bad = copy.deepcopy(self.context)
        bad["manifest"]["artifacts"].pop("progression_catalog")
        cases.append(("missing-declaration", bad, "h06-artifact-role-set"))

        bad = copy.deepcopy(self.context)
        bad["artifacts"]["progression_catalog"] += b"tamper"
        cases.append(("tampered-data", bad, "h06-artifact-link-invalid"))

        bad = copy.deepcopy(self.context)
        bad["manifest"]["artifacts"]["progression_catalog"]["sha256"] = "0" * 64
        cases.append(("wrong-hash", bad, "h06-artifact-link-invalid"))

        for name, context, expected in cases:
            with self.subTest(case=name), self.assertRaises(login.ProbeError) as caught:
                login._validated_manifest_binding(
                    context, initialization.STAGE_CONTRACT
                )
            self.assertEqual(caught.exception.code, expected)




class H07LocalInitializationTransportTests(unittest.TestCase):
    def _serve_with_io(self, reader_steps, *, write_error=None, drain_error=None):
        events = []

        class Handler:
            state = "initialized"
            events = ()

            def handle(self, frame):
                if write_error is not None or drain_error is not None:
                    return (
                        ServerFrame(
                            command=frame.command + 1,
                            index=0,
                            server_index=0,
                            body=b"response",
                            compress=0,
                        ),
                    )
                return ()

        handler = Handler()

        class Plan:
            def new_connection(self, broker, kind):
                return handler

        class Reader:
            def __init__(self, steps):
                self.steps = iter(steps)

            async def read(self, limit):
                step = next(self.steps)
                if isinstance(step, BaseException):
                    raise step
                return step

        class Writer:
            def write(self, raw):
                if write_error is not None:
                    raise write_error

            async def drain(self):
                if drain_error is not None:
                    raise drain_error

        asyncio.run(
            initialization._serve_tcp_connection(
                Reader(reader_steps),
                Writer(),
                broker=object(),
                initialization_plan=Plan(),
                kind="gateway",
                capability="gateway",
                connection_id=23,
                event=lambda name, **values: events.append(
                    {"event": name, **values}
                ),
            )
        )
        return events

    def _assert_transport_rejection(self, events, code, operation, buffered_bytes):
        rejected = [event for event in events if event["event"] == "connection_rejected"]
        self.assertEqual(len(rejected), 1)
        self.assertEqual(
            {
                key: rejected[0][key]
                for key in (
                    "code",
                    "transport_operation",
                    "state",
                    "buffered_bytes",
                )
            },
            {
                "code": code,
                "transport_operation": operation,
                "state": "initialized",
                "buffered_bytes": buffered_bytes,
            },
        )

    def test_observed_frame_is_redacted_and_all_responses_encode_before_writes(self):
        operations = []
        log_events = []
        request = ClientFrame(
            command=10050,
            marker=8,
            index=5,
            server_index=7,
            body=b"private-session-material",
        )
        responses = (
            ServerFrame(command=10039, index=2, server_index=3, body=b"one", compress=0),
            ServerFrame(command=10043, index=4, server_index=5, body=b"two", compress=0),
        )

        class Handler:
            def __init__(self):
                self._events = []
                self.state = "open"

            @property
            def events(self):
                return tuple(self._events)

            def handle(self, frame):
                operations.append(("handle", frame.command))
                self._events.append(
                    SessionEvent("initialization", frame.command, "request-observed")
                )
                return responses

        handler = Handler()

        class Plan:
            def new_connection(self, broker, kind):
                self.broker = broker
                self.kind = kind
                return handler

        class Reader:
            def __init__(self):
                self.chunks = iter((encode_client_frame(request), b""))

            async def read(self, limit):
                self.asserted_limit = limit
                return next(self.chunks)

        class Writer:
            def write(self, raw):
                operations.append(("write", raw))

            async def drain(self):
                operations.append(("drain", None))

        def event(name, **values):
            operations.append(("event", name))
            log_events.append({"event": name, **values})

        def encode(response):
            operations.append(("encode", response.command))
            return f"encoded-{response.command}".encode("ascii")

        plan = Plan()
        writer = Writer()
        with patch.object(initialization, "encode_server_frame", side_effect=encode):
            asyncio.run(
                initialization._serve_tcp_connection(
                    Reader(),
                    writer,
                    broker=object(),
                    initialization_plan=plan,
                    kind="game",
                    capability="authentication",
                    connection_id=17,
                    event=event,
                )
            )

        observed = next(item for item in log_events if item["event"] == "frame_observed")
        self.assertEqual(
            {key: observed[key] for key in (
                "connection_id",
                "kind",
                "command",
                "marker",
                "index",
                "server_index",
                "body_bytes",
            )},
            {
                "connection_id": 17,
                "kind": "game",
                "command": 10050,
                "marker": 8,
                "index": 5,
                "server_index": 7,
                "body_bytes": len(request.body),
            },
        )
        self.assertNotIn(request.body.decode("ascii"), repr(log_events))
        self.assertLess(
            operations.index(("event", "frame_observed")),
            operations.index(("handle", 10050)),
        )
        first_write = operations.index(("write", b"encoded-10039"))
        self.assertLess(operations.index(("encode", 10039)), first_write)
        self.assertLess(operations.index(("encode", 10043)), first_write)
        self.assertLess(first_write, operations.index(("write", b"encoded-10043")))
        sent = [item for item in log_events if item["event"] == "phase_response_sent"]
        self.assertEqual(
            [
                (item["command"], item["index"], item["server_index"])
                for item in sent
            ],
            [(10039, 2, 3), (10043, 4, 5)],
        )

    def test_read_timeout_with_partial_frame_is_distinguished_and_redacted(self):
        packet = encode_client_frame(
            ClientFrame(command=10050, marker=8, index=0, server_index=0, body=b"")
        )
        events = self._serve_with_io((packet[:2], asyncio.TimeoutError()))
        self._assert_transport_rejection(events, "tcp-read-timeout", "read", 2)
        self.assertNotIn("exception", repr(events).lower())

    def test_malformed_frame_is_distinguished_from_read_timeout(self):
        packet = bytearray(
            encode_client_frame(
                ClientFrame(command=10050, marker=8, index=0, server_index=0, body=b"")
            )
        )
        packet[4] = 9
        events = self._serve_with_io((bytes(packet),))
        self._assert_transport_rejection(events, "tcp-frame-invalid", "decode", 0)

    def test_partial_frame_at_eof_is_distinguished_from_malformed_frame(self):
        events = self._serve_with_io((b"\x01\x00", b""))
        self._assert_transport_rejection(events, "tcp-eof-incomplete", "finish", 2)

    def test_write_drain_timeout_is_distinguished(self):
        packet = encode_client_frame(
            ClientFrame(command=10050, marker=8, index=0, server_index=0, body=b"")
        )
        events = self._serve_with_io((packet,), drain_error=asyncio.TimeoutError())
        self._assert_transport_rejection(events, "tcp-write-timeout", "drain", 0)

    def test_io_errors_report_the_fixed_operation_without_exception_details(self):
        events = self._serve_with_io((OSError("private detail"),))
        self._assert_transport_rejection(events, "tcp-io-error", "read", 0)
        self.assertNotIn("private detail", repr(events))

        packet = encode_client_frame(
            ClientFrame(command=10050, marker=8, index=0, server_index=0, body=b"")
        )
        events = self._serve_with_io((packet,), write_error=OSError("private detail"))
        self._assert_transport_rejection(events, "tcp-io-error", "write", 0)
        self.assertNotIn("private detail", repr(events))

    def test_clean_eof_has_no_rejection_event(self):
        events = self._serve_with_io((b"",))
        self.assertFalse(any(event["event"] == "connection_rejected" for event in events))

if __name__ == "__main__":
    unittest.main()
