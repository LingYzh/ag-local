from __future__ import annotations

import dataclasses
import hashlib
from pathlib import Path
import unittest

from v5_server.business import SessionBroker, SessionConfig, SessionError
from v5_server.business.h06_session import SCHEMA_SHA256, SERVER_TIME_VERIFY_ANCHOR
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame, ServerFrame


SCHEMA_PATH = (
    Path(__file__).resolve().parents[2]
    / "v5_server"
    / "artifacts"
    / "app307-resource321-static"
    / "schema.json"
)


class H06SessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        schema = SCHEMA_PATH.read_bytes()
        if hashlib.sha256(schema).hexdigest() != SCHEMA_SHA256:
            raise RuntimeError("current H06 schema hash changed")
        cls.codec = Codec(schema, SCHEMA_SHA256)

    def setUp(self):
        self.now = [1_700_000_000]
        self.token_counter = [0]
        self.config = self.make_config()
        self.broker = self.make_broker()

    @staticmethod
    def make_config(**overrides):
        values = {
            "account": "local-lab-account",
            "gateway_password": "local-gateway-secret",
            "channel_id": 17,
            "app_id": "local-app-531",
            "platform_type": 4,
            "server_id": 9,
            "game_ip": "127.0.0.1",
            "game_port": 18105,
            "user_id": (1 << 63) + 17,
            "register_timestamp": 1_699_000_000,
            "uid_sign": "local-opaque-signature",
        }
        values.update(overrides)
        return SessionConfig(**values)

    def make_broker(self, *, config=None, ttl=60):
        def next_token():
            self.token_counter[0] += 1
            return "local-ticket-%d" % self.token_counter[0]

        return SessionBroker(
            self.codec,
            self.config if config is None else config,
            clock=lambda: self.now[0],
            token_factory=next_token,
            ticket_ttl_seconds=ttl,
        )

    def gateway_frame(self, **overrides):
        values = {
            "channel_id": self.config.channel_id,
            "account": self.config.account,
            "timestamp": self.now[0],
            "token": self.config.gateway_password,
            "app_id": self.config.app_id,
            "platform_type": self.config.platform_type,
        }
        values.update(overrides)
        body = self.codec.encode("p10_pb.cs_10038", values)
        return ClientFrame(command=10038, index=0, server_index=0, body=body, marker=8)

    def game_frame(self, gstoken, *, ack=0, **overrides):
        values = {
            "channel_id": self.config.channel_id,
            "server_id": self.config.server_id,
            "account": self.config.account,
            "user_id": self.config.user_id,
            "timestamp": self.now[0],
            "gstoken": gstoken,
            "type": 0,
            "platform_type": self.config.platform_type,
            "client_vs": "307",
            "resource_vs": "321",
        }
        values.update(overrides)
        body = self.codec.encode("p10_pb.cs_10042", values)
        return ClientFrame(command=10042, index=0, server_index=ack, body=body, marker=8)

    @staticmethod
    def boundary_frame(*, ack=0):
        return ClientFrame(command=10200, index=0, server_index=ack, body=b"", marker=8)

    def issue_ticket(self, *, mode="gateway"):
        connection = self.broker.new_connection("gateway", mode)
        response = connection.handle(self.gateway_frame())
        self.assertIsInstance(response, ServerFrame)
        values = self.codec.decode("p10_pb.sc_10039", response.body)
        return response, values

    def authenticate(self, gstoken, *, mode="authentication"):
        return self.broker.new_connection("game", mode).handle(self.game_frame(gstoken))

    def test_gateway_issues_explicit_local_ticket_and_safe_event_metadata(self):
        response, values = self.issue_ticket()

        self.assertEqual(
            (response.command, response.index, response.server_index, response.compress),
            (10039, 0, 0, 0),
        )
        self.assertEqual(
            values,
            {
                "result": 0,
                "server_id": self.config.server_id,
                "ip": "127.0.0.1",
                "port": self.config.game_port,
                "user_id": self.config.user_id,
                "gstoken": "local-ticket-1",
                "timestamp": self.now[0],
            },
        )
        event = self.broker.new_connection("gateway", "gateway")
        self.assertEqual(event.events, ())
        used = self.broker.new_connection("gateway", "gateway")
        used.handle(self.gateway_frame())
        metadata = dataclasses.asdict(used.events[0])
        self.assertEqual(set(metadata), {"phase", "command", "code"})
        self.assertEqual(metadata, {"phase": "gateway", "command": 10038, "code": "gateway_ticket_issued"})
        self.assertNotIn(self.config.account, repr(used.events))
        self.assertNotIn(self.config.gateway_password, repr(used.events))
        self.assertNotIn("local-ticket-", repr(used.events))

    def test_authentication_consumes_ticket_and_10200_is_decode_only_boundary(self):
        gateway, ticket = self.issue_ticket(mode="authentication")
        connection = self.broker.new_connection("game", "authentication")
        response = connection.handle(self.game_frame(ticket["gstoken"]))

        self.assertEqual(
            (response.command, response.index, response.server_index, response.compress),
            (10043, 0, 0, 0),
        )
        reply = self.codec.decode("p10_pb.sc_10043", response.body)
        self.assertEqual(
            reply,
            {
                "result": 0,
                "register_timestamp": self.config.register_timestamp,
                "timestamp": self.now[0],
                "verify_timestamp": SERVER_TIME_VERIFY_ANCHOR,
                "uid_sign": self.config.uid_sign,
            },
        )
        self.assertIsNone(connection.handle(self.boundary_frame()))
        self.assertEqual(connection.events[-1].command, 10200)
        self.assertEqual(connection.events[-1].code, "boundary_10200")
        self.assertEqual(connection.state, "complete")
        with self.assertRaisesRegex(SessionError, "connection-closed"):
            connection.handle(self.boundary_frame())

    def test_gateway_mode_observes_game_auth_without_reply_or_ticket_consumption(self):
        _, ticket = self.issue_ticket()

        invalid_account = self.broker.new_connection("game", "gateway")
        with self.assertRaises(SessionError) as caught:
            invalid_account.handle(
                self.game_frame(ticket["gstoken"], account="other-local-account")
            )
        self.assertEqual(caught.exception.code, "ticket-account-mismatch")

        invalid_version = self.broker.new_connection("game", "gateway")
        with self.assertRaises(SessionError) as caught:
            invalid_version.handle(self.game_frame(ticket["gstoken"], client_vs="309"))
        self.assertEqual(caught.exception.code, "auth-client-version-mismatch")

        invalid_header = self.broker.new_connection("game", "gateway")
        frame = dataclasses.replace(self.game_frame(ticket["gstoken"]), marker=7)
        with self.assertRaises(SessionError) as caught:
            invalid_header.handle(frame)
        self.assertEqual(caught.exception.code, "unsupported-client-prefix")

        observer = self.broker.new_connection("game", "gateway")

        self.assertIsNone(observer.handle(self.game_frame(ticket["gstoken"])))
        self.assertEqual(observer.events[-1].code, "observed_10042")
        self.assertEqual(observer.events[-1].phase, "game_observation")
        self.assertEqual(observer.state, "complete")

        response = self.authenticate(ticket["gstoken"])
        self.assertEqual(response.command, 10043)

    def test_native_hotfix_308_is_observed_then_authenticated_once(self):
        _, ticket = self.issue_ticket()

        observer = self.broker.new_connection("game", "gateway")
        self.assertIsNone(
            observer.handle(self.game_frame(ticket["gstoken"], client_vs="308"))
        )
        self.assertEqual(observer.events[-1].code, "observed_10042")
        self.assertEqual(observer.events[-1].phase, "game_observation")

        response = self.broker.new_connection("game", "authentication").handle(
            self.game_frame(ticket["gstoken"], client_vs="308")
        )
        self.assertEqual(response.command, 10043)

        replay = self.broker.new_connection("game", "authentication")
        with self.assertRaises(SessionError) as caught:
            replay.handle(self.game_frame(ticket["gstoken"], client_vs="308"))
        self.assertEqual(caught.exception.code, "ticket-unavailable")

    def test_gateway_stage_needs_no_future_authentication_identity_fields(self):
        config = self.make_config(register_timestamp=None, uid_sign=None)
        broker = self.make_broker(config=config)
        gateway = broker.new_connection("gateway", "gateway")
        self.assertEqual(gateway.handle(self.gateway_frame()).command, 10039)
        with self.assertRaises(SessionError) as caught:
            broker.new_connection("game", "authentication")
        self.assertEqual(caught.exception.code, "authentication-identity-fields-required")

    def test_failed_ticket_binding_or_version_validation_does_not_consume_ticket(self):
        cases = (
            ("account", {"account": "other-local-account"}, "ticket-account-mismatch"),
            ("channel", {"channel_id": self.config.channel_id + 1}, "ticket-channel-mismatch"),
            ("server", {"server_id": self.config.server_id + 1}, "ticket-server-mismatch"),
            ("user", {"user_id": self.config.user_id - 1}, "ticket-user-mismatch"),
            ("timestamp", {"timestamp": self.now[0] + 1}, "ticket-timestamp-mismatch"),
            ("unknown-ticket", {"gstoken": "not-issued-locally"}, "ticket-unavailable"),
            ("type", {"type": 1}, "unsupported-auth-type"),
            ("client-version", {"client_vs": "309"}, "auth-client-version-mismatch"),
            ("resource-version", {"resource_vs": "322"}, "auth-resource-version-mismatch"),
            ("platform", {"platform_type": self.config.platform_type + 1}, "ticket-platform-mismatch"),
            ("optional-app", {"app_id": "foreign-app"}, "ticket-app-mismatch"),
        )
        for client_version in ("307", "308"):
            for label, changes, code in cases:
                with self.subTest(client_version=client_version, case=label):
                    _, ticket = self.issue_ticket()
                    bad = self.broker.new_connection("game", "authentication")
                    overrides = dict(changes)
                    presented_token = overrides.pop("gstoken", ticket["gstoken"])
                    request_versions = {"client_vs": client_version}
                    request_versions.update(overrides)
                    with self.assertRaises(SessionError) as caught:
                        bad.handle(
                            self.game_frame(
                                presented_token,
                                **request_versions,
                            )
                        )
                    self.assertEqual(caught.exception.code, code)
                    good_response = self.broker.new_connection(
                        "game", "authentication"
                    ).handle(
                        self.game_frame(
                            ticket["gstoken"], client_vs=client_version
                        )
                    )
                    self.assertEqual(good_response.command, 10043)

    def test_ticket_expires_at_sixty_seconds(self):
        _, ticket = self.issue_ticket()
        self.now[0] += 60

        connection = self.broker.new_connection("game", "authentication")
        with self.assertRaises(SessionError) as caught:
            connection.handle(self.game_frame(ticket["gstoken"]))
        self.assertEqual(caught.exception.code, "ticket-expired")

    def test_ticket_ttl_cannot_exceed_sixty_seconds(self):
        with self.assertRaisesRegex(SessionError, "ticket-ttl-must-be-between-1-and-60-seconds"):
            self.make_broker(ttl=61)

    def test_replayed_ticket_is_rejected_after_single_consumption(self):
        _, ticket = self.issue_ticket()
        self.assertEqual(self.authenticate(ticket["gstoken"]).command, 10043)

        replay = self.broker.new_connection("game", "authentication")
        with self.assertRaises(SessionError) as caught:
            replay.handle(self.game_frame(ticket["gstoken"]))
        self.assertEqual(caught.exception.code, "ticket-unavailable")

    def test_uint64_user_id_above_signed_boundary_is_preserved(self):
        _, ticket = self.issue_ticket()
        self.assertGreater(ticket["user_id"], (1 << 63) - 1)
        response = self.authenticate(ticket["gstoken"])
        self.assertEqual(response.command, 10043)

    def test_gateway_rejects_wrong_local_identity_and_channel_or_app(self):
        cases = (
            ("account", {"account": "official-or-foreign-account"}, "gateway-account-mismatch"),
            ("credential", {"token": "wrong"}, "gateway-credential-mismatch"),
            ("channel", {"channel_id": self.config.channel_id + 1}, "gateway-channel-mismatch"),
            ("app", {"app_id": "foreign-app"}, "gateway-app-mismatch"),
        )
        for label, changes, code in cases:
            with self.subTest(case=label):
                connection = self.broker.new_connection("gateway", "authentication")
                with self.assertRaises(SessionError) as caught:
                    connection.handle(self.gateway_frame(**changes))
                self.assertEqual(caught.exception.code, code)
                self.assertEqual(connection.events[-1].code, code)

    def test_non_loopback_game_endpoint_is_rejected(self):
        with self.assertRaisesRegex(SessionError, "game-endpoint-must-be-loopback"):
            self.make_config(game_ip="192.0.2.1")

    def test_initial_header_prefix_is_exact_and_no_echo_is_inferred(self):
        variants = (
            ("marker", {"marker": 7}),
            ("index", {"index": 1}),
            ("server-index", {"server_index": 1}),
        )
        for label, changes in variants:
            with self.subTest(header=label):
                connection = self.broker.new_connection("gateway", "gateway")
                good = self.gateway_frame()
                frame = ClientFrame(
                    command=good.command,
                    index=changes.get("index", good.index),
                    server_index=changes.get("server_index", good.server_index),
                    body=good.body,
                    marker=changes.get("marker", good.marker),
                )
                with self.assertRaisesRegex(SessionError, "unsupported-client-prefix"):
                    connection.handle(frame)

    def test_connection_kind_and_order_are_strict(self):
        game = self.broker.new_connection("game", "authentication")
        with self.assertRaisesRegex(SessionError, "unexpected-game-frame"):
            game.handle(self.boundary_frame())

        gateway = self.broker.new_connection("gateway", "gateway")
        self.assertEqual(gateway.handle(self.gateway_frame()).command, 10039)
        with self.assertRaisesRegex(SessionError, "connection-closed"):
            gateway.handle(self.gateway_frame())

        _, ticket = self.issue_ticket()
        auth = self.broker.new_connection("game", "authentication")
        self.assertEqual(auth.handle(self.game_frame(ticket["gstoken"])).command, 10043)
        with self.assertRaisesRegex(SessionError, "unexpected-game-frame-after-auth"):
            auth.handle(self.game_frame(ticket["gstoken"]))
        self.assertEqual(auth.events[-1].phase, "initialization_boundary")
        self.assertEqual(auth.events[-1].command, 10042)

    def test_optional_versions_must_be_present_without_defaulting(self):
        for client_version in ("307", "308"):
            for missing in ("client_vs", "resource_vs"):
                with self.subTest(client_version=client_version, missing=missing):
                    _, ticket = self.issue_ticket()
                    good = {
                        "channel_id": self.config.channel_id,
                        "server_id": self.config.server_id,
                        "account": self.config.account,
                        "user_id": self.config.user_id,
                        "timestamp": ticket["timestamp"],
                        "gstoken": ticket["gstoken"],
                        "type": 0,
                        "client_vs": client_version,
                        "resource_vs": "321",
                    }
                    values = dict(good)
                    values.pop(missing)
                    body = self.codec.encode("p10_pb.cs_10042", values)
                    frame = ClientFrame(10042, 0, 0, body, 8)
                    connection = self.broker.new_connection("game", "authentication")
                    with self.assertRaises(SessionError) as caught:
                        connection.handle(frame)
                    self.assertEqual(
                        caught.exception.code,
                        "auth-%s-version-mismatch" % missing.replace("_vs", ""),
                    )
                    self.assertEqual(
                        self.broker.new_connection("game", "authentication").handle(
                            self.game_frame(
                                ticket["gstoken"], client_vs=client_version
                            )
                        ).command,
                        10043,
                    )

    def test_bound_resume_ticket_matches_cursor_echo_and_10200_ack(self):
        _, first = self.issue_ticket()
        _, resume = self.issue_ticket()
        generation = self.broker._bind_ticket_resume_server_index(resume["gstoken"], 266)
        self.assertEqual(generation, self.broker.resume_generation)

        with self.assertRaises(SessionError) as caught:
            self.broker.new_connection("game", "authentication").handle(
                self.game_frame(resume["gstoken"], ack=265)
            )
        self.assertEqual(caught.exception.code, "ticket-resume-server-index-mismatch")

        connection = self.broker.new_connection("game", "authentication")
        response = connection.handle(self.game_frame(resume["gstoken"], ack=266))
        self.assertEqual((response.command, response.server_index), (10043, 266))
        with self.assertRaises(SessionError) as caught:
            connection.handle(self.boundary_frame(ack=265))
        self.assertEqual(caught.exception.code, "invalid-resume-server-index")

        # A failed boundary does not restore the one-shot ticket; it was consumed
        # only after the exact bound cursor was accepted.
        with self.assertRaises(SessionError) as caught:
            self.authenticate(resume["gstoken"], mode="authentication")
        self.assertEqual(caught.exception.code, "ticket-unavailable")

        # H06's legacy unbound ticket semantics remain independent of the
        # H07-only resume generation.
        unbound = self.broker.new_connection("game", "authentication")
        self.assertEqual(unbound.handle(self.game_frame(first["gstoken"])).server_index, 0)

    def test_resume_binding_rejects_invalid_or_expired_ticket_without_generation_change(self):
        _, ticket = self.issue_ticket()
        generation = self.broker.resume_generation
        for value in (-1, 0x10000, True):
            with self.subTest(server_index=value):
                with self.assertRaises(SessionError) as caught:
                    self.broker._bind_ticket_resume_server_index(ticket["gstoken"], value)
                self.assertEqual(caught.exception.code, "invalid-ticket-resume-server-index")
        self.assertEqual(self.broker.resume_generation, generation)

        self.now[0] += 60
        with self.assertRaises(SessionError) as caught:
            self.broker._bind_ticket_resume_server_index(ticket["gstoken"], 12)
        self.assertEqual(caught.exception.code, "ticket-expired")
        self.assertEqual(self.broker.resume_generation, generation)


if __name__ == "__main__":
    unittest.main(verbosity=2)
