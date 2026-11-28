from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[2]
TEST_DIR = Path(__file__).resolve().parent
for _path in (str(ROOT), str(TEST_DIR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from test_h07_initialization import (  # noqa: E402
    REGISTER_TIMESTAMP,
    SESSION_SHA256,
    UID_SIGN,
    _content_v4,
    _make_plan,
    _plan_v4,
    _seed_v4,
)
from v5_server.business.h06_session import SCHEMA_SHA256, SessionBroker, SessionConfig, SessionError  # noqa: E402
from v5_server.business.h07_initialization import MAX_SERVER_INDEX, InitializationError  # noqa: E402
from v5_server.business import h07_local_initialization as local_initialization  # noqa: E402
from v5_server.network.framing import ClientFrame, encode_client_frame  # noqa: E402


SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"


class H07ReloginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema_raw = SCHEMA_PATH.read_bytes()
        if hashlib.sha256(cls.schema_raw).hexdigest() != SCHEMA_SHA256:
            raise RuntimeError("current H06 schema hash changed")

    def setUp(self):
        self.now = [1_800_000_000]
        self.token_counter = [0]
        self.config = SessionConfig(
            account="local-lab-account",
            gateway_password="local-gateway-secret",
            channel_id=17,
            app_id="local-app-531",
            platform_type=4,
            server_id=9,
            game_ip="127.0.0.1",
            game_port=18105,
            user_id=(1 << 63) + 17,
            register_timestamp=REGISTER_TIMESTAMP,
            uid_sign=UID_SIGN,
        )
        self.codec = _make_plan(
            self.schema_raw,
            clock=lambda: self.now[0],
            content=_content_v4(),
            seed=_seed_v4(SESSION_SHA256),
            plan=_plan_v4(),
        )._codec
        self.plan = _make_plan(
            self.schema_raw,
            clock=lambda: self.now[0],
            content=_content_v4(),
            seed=_seed_v4(SESSION_SHA256),
            plan=_plan_v4(),
        )
        self.broker = SessionBroker(
            self.codec,
            self.config,
            clock=lambda: self.now[0],
            token_factory=self._next_token,
        )

    def _next_token(self):
        self.token_counter[0] += 1
        return "synthetic-ticket-%d" % self.token_counter[0]

    def _send(self, connection, responses):
        if responses:
            connection.responses_sent(responses)
        return responses

    def gateway_frame(self, *, ack=0, token=None, marker=8, index=0):
        body = self.codec.encode(
            "p10_pb.cs_10038",
            {
                "channel_id": self.config.channel_id,
                "account": self.config.account,
                "timestamp": self.now[0],
                "token": self.config.gateway_password if token is None else token,
                "app_id": self.config.app_id,
                "platform_type": self.config.platform_type,
            },
        )
        return ClientFrame(10038, index, ack, body, marker)

    def game_frame(self, gstoken, *, ack=0, account=None):
        body = self.codec.encode(
            "p10_pb.cs_10042",
            {
                "channel_id": self.config.channel_id,
                "server_id": self.config.server_id,
                "account": self.config.account if account is None else account,
                "user_id": self.config.user_id,
                "timestamp": self.now[0],
                "gstoken": gstoken,
                "type": 0,
                "platform_type": self.config.platform_type,
                "client_vs": "307",
                "resource_vs": "321",
            },
        )
        return ClientFrame(10042, 0, ack, body, 8)

    def boundary_frame(self, ack=0):
        return ClientFrame(10200, 0, ack, b"", 8)

    def heartbeat_frame(self, ack=0):
        body = self.codec.encode("p10_pb.cs_10050", {"need_request": 1})
        return ClientFrame(10050, 0, ack, body, 8)

    def issue_ticket(self):
        gateway = self.plan.new_connection(self.broker, "gateway")
        responses = self._send(gateway, gateway.handle(self.gateway_frame()))
        values = self.codec.decode("p10_pb.sc_10039", responses[0].body)
        return gateway, values["gstoken"]

    def authenticate(self, gstoken, *, ack=0):
        game = self.plan.new_connection(self.broker, "game")
        responses = self._send(game, game.handle(self.game_frame(gstoken, ack=ack)))
        return game, responses

    def initialized_game(self, gstoken, *, ack=0):
        game, auth = self.authenticate(gstoken, ack=ack)
        self.assertEqual((auth[0].command, auth[0].server_index), (10043, ack))
        init = self._send(game, game.handle(self.boundary_frame(ack=ack)))
        self.assertEqual(init[0].server_index, ack + 1)
        return game, init

    def set_cursor(self, connection, target):
        while connection._highest_server_index < target:
            ack = connection._highest_server_index
            responses = self._send(connection, connection.handle(self.heartbeat_frame(ack)))
            self.assertEqual(responses[0].server_index, ack + 1)

    def test_new_connection_requires_zero_prefix_and_resume_ack_echoes_current_cursor(self):
        gateway, first_token = self.issue_ticket()
        for ack, expected in ((1, "resume-cursor-mismatch"), (-1, "unsupported-initialization-prefix"),
                              (MAX_SERVER_INDEX + 1, "unsupported-initialization-prefix")):
            with self.subTest(ack=ack):
                bad = self.plan.new_connection(self.broker, "game")
                with self.assertRaises(SessionError) as caught:
                    bad.handle(self.game_frame(first_token, ack=ack))
                self.assertEqual(caught.exception.code, expected)
        self.assertIn(first_token, self.broker._tickets)

        old_game, init = self.initialized_game(first_token)
        self.assertEqual([frame.server_index for frame in init], list(range(1, len(init) + 1)))
        self.set_cursor(old_game, 266)
        self.set_cursor(gateway, 13)
        state = self.plan._resume_state(self.broker)
        self.assertEqual(state.latest_server_index, 266)

        relogin_responses = gateway.handle(self.gateway_frame(ack=13))
        resume_token = self.codec.decode("p10_pb.sc_10039", relogin_responses[0].body)["gstoken"]
        staged = self.broker._tickets[resume_token]
        self.assertFalse(staged.resume_bound)
        self.assertEqual(staged.resume_server_index, 0)
        with self.assertRaises(InitializationError) as caught:
            self.plan.new_connection(self.broker, "game").handle(
                self.game_frame(resume_token, ack=266)
            )
        self.assertEqual(caught.exception.code, "gateway-relogin-transition-pending")
        self._send(gateway, relogin_responses)
        ticket = self.broker._tickets[resume_token]
        self.assertTrue(ticket.resume_bound)
        self.assertEqual(ticket.resume_server_index, 266)

        with self.assertRaises(SessionError) as caught:
            self.plan.new_connection(self.broker, "game").handle(
                self.game_frame(resume_token, ack=266, account="other-local-account")
            )
        self.assertEqual(caught.exception.code, "ticket-account-mismatch")
        for ack, expected in ((265, "resume-cursor-mismatch"), (-1, "unsupported-initialization-prefix"),
                              (MAX_SERVER_INDEX + 1, "unsupported-initialization-prefix")):
            with self.subTest(resume_ack=ack):
                with self.assertRaises(InitializationError) as caught:
                    self.plan.new_connection(self.broker, "game").handle(
                        self.game_frame(resume_token, ack=ack)
                    )
                self.assertEqual(caught.exception.code, expected)

        resumed, auth = self.authenticate(resume_token, ack=266)
        self.assertEqual((auth[0].command, auth[0].server_index), (10043, 266))
        with self.assertRaises(SessionError) as caught:
            self.plan.new_connection(self.broker, "game").handle(
                self.game_frame(resume_token, ack=266)
            )
        self.assertEqual(caught.exception.code, "ticket-unavailable")

        with self.assertRaises(InitializationError) as caught:
            old_game.handle(self.heartbeat_frame(ack=266))
        self.assertEqual(caught.exception.code, "stale-game-connection")
        old_game.close()
        self.assertIs(state.active_connection, resumed)

        init = self._send(resumed, resumed.handle(self.boundary_frame(ack=266)))
        self.assertEqual(init[0].server_index, 267)
        self.assertEqual(init[-1].server_index, 266 + len(self.plan._items))
        heartbeat_ack = init[-1].server_index
        beat = self._send(resumed, resumed.handle(self.heartbeat_frame(heartbeat_ack)))
        self.assertEqual(beat[0].server_index, heartbeat_ack + 1)
        self.assertEqual(state.latest_server_index, beat[0].server_index)

        # A subsequent gateway relogin supersedes only previously bound tickets.
        first_stale_responses = gateway.handle(self.gateway_frame(ack=gateway._highest_server_index))
        first_stale_token = self.codec.decode("p10_pb.sc_10039", first_stale_responses[0].body)["gstoken"]
        self._send(gateway, first_stale_responses)
        second_stale_responses = gateway.handle(self.gateway_frame(ack=gateway._highest_server_index))
        self._send(gateway, second_stale_responses)
        with self.assertRaises(SessionError) as caught:
            self.plan.new_connection(self.broker, "game").handle(
                self.game_frame(first_stale_token, ack=state.latest_server_index)
            )
        self.assertEqual(caught.exception.code, "ticket-resume-stale")

    def test_expired_ticket_and_initial_10200_ack_are_rejected(self):
        _gateway, expired_token = self.issue_ticket()
        self.now[0] += 60
        with self.assertRaises(SessionError) as caught:
            self.plan.new_connection(self.broker, "game").handle(
                self.game_frame(expired_token, ack=0)
            )
        self.assertEqual(caught.exception.code, "ticket-expired")

        self.now[0] -= 60
        _gateway, token = self.issue_ticket()
        game, _auth = self.authenticate(token)
        with self.assertRaises(InitializationError) as caught:
            game.handle(self.boundary_frame(ack=1))
        self.assertEqual(caught.exception.code, "invalid-resume-server-index")

    def test_relogin_and_initialization_cross_the_wire_cursor_boundary(self):
        gateway, _token = self.issue_ticket()
        state = self.plan._resume_state(self.broker)
        start = MAX_SERVER_INDEX - 2
        state.latest_server_index = start
        ticket = self._send(gateway, gateway.handle(self.gateway_frame()))[0]
        token = self.codec.decode("p10_pb.sc_10039", ticket.body)["gstoken"]
        game, _auth = self.authenticate(token, ack=start)
        batch = self._send(game, game.handle(self.boundary_frame(ack=start)))
        self.assertEqual([f.server_index for f in batch[:4]], [65534, 65535, 1, 2])
        self.assertEqual(state.latest_server_index, start + len(batch))
        game.close()
        ticket = self._send(gateway, gateway.handle(self.gateway_frame(ack=ticket.server_index)))[0]
        token = self.codec.decode("p10_pb.sc_10039", ticket.body)["gstoken"]
        resumed, _auth = self.authenticate(token, ack=batch[-1].server_index)
        self._send(resumed, resumed.handle(self.boundary_frame(ack=batch[-1].server_index)))
        self.assertEqual(resumed.state, "initialized")

    def test_new_gateway_after_closed_game_starts_at_zero_and_initialization_at_one(self):
        gateway_a, token_a = self.issue_ticket()
        game_a, auth_a = self.authenticate(token_a)
        self.assertEqual(auth_a[0].server_index, 0)
        init_a = self._send(game_a, game_a.handle(self.boundary_frame(ack=0)))
        self.assertEqual(init_a[0].server_index, 1)
        state = self.plan._resume_state(self.broker)
        self.assertEqual(state.latest_server_index, init_a[-1].server_index)
        game_a.close()
        gateway_a.close()
        self.assertIsNone(state.active_connection)

        _gateway_b, token_b = self.issue_ticket()
        self.assertEqual(state.latest_server_index, 0)
        ticket_b = self.broker._tickets[token_b]
        self.assertTrue(ticket_b.resume_bound)
        self.assertEqual(ticket_b.resume_server_index, 0)
        self.assertEqual(ticket_b.resume_generation, state.generation)
        game_b, auth_b = self.authenticate(token_b, ack=0)
        self.assertEqual(auth_b[0].server_index, 0)
        init_b = self._send(game_b, game_b.handle(self.boundary_frame(ack=0)))
        self.assertEqual(init_b[0].server_index, 1)

    def test_fresh_gateway_after_resumed_game_starts_cursor_at_zero(self):
        gateway_a, token_a = self.issue_ticket()
        game_a, _auth_a = self.authenticate(token_a)
        init_a = self._send(game_a, game_a.handle(self.boundary_frame(ack=0)))
        cursor_a = init_a[-1].server_index
        game_a.close()

        relogin = gateway_a.handle(self.gateway_frame(ack=0))
        stale_token = self.codec.decode("p10_pb.sc_10039", relogin[0].body)["gstoken"]
        self._send(gateway_a, relogin)
        relogin = gateway_a.handle(self.gateway_frame(ack=gateway_a._highest_server_index))
        token_b = self.codec.decode("p10_pb.sc_10039", relogin[0].body)["gstoken"]
        self._send(gateway_a, relogin)
        with self.assertRaises(SessionError) as caught:
            self.plan.new_connection(self.broker, "game").handle(
                self.game_frame(stale_token, ack=cursor_a)
            )
        self.assertEqual(caught.exception.code, "ticket-resume-stale")

        relogin = gateway_a.handle(self.gateway_frame(ack=gateway_a._highest_server_index))
        token_b_live = self.codec.decode("p10_pb.sc_10039", relogin[0].body)["gstoken"]
        self._send(gateway_a, relogin)
        with self.assertRaises(SessionError) as caught:
            self.plan.new_connection(self.broker, "game").handle(
                self.game_frame(token_b, ack=cursor_a)
            )
        self.assertEqual(caught.exception.code, "ticket-resume-stale")

        game_b, auth_b = self.authenticate(token_b_live, ack=cursor_a)
        self.assertEqual(auth_b[0].server_index, cursor_a)
        init_b = self._send(game_b, game_b.handle(self.boundary_frame(ack=cursor_a)))
        self.assertEqual(init_b[0].server_index, cursor_a + 1)
        state = self.plan._resume_state(self.broker)
        self.assertEqual(state.latest_server_index, init_b[-1].server_index)
        game_b.close()
        gateway_a.close()

        _gateway_c, token_c = self.issue_ticket()
        self.assertEqual(state.latest_server_index, 0)
        with self.assertRaises(SessionError) as caught:
            self.plan.new_connection(self.broker, "game").handle(
                self.game_frame(token_b, ack=0)
            )
        self.assertEqual(caught.exception.code, "ticket-resume-stale")
        game_c, auth_c = self.authenticate(token_c, ack=0)
        self.assertEqual(auth_c[0].server_index, 0)
        init_c = self._send(game_c, game_c.handle(self.boundary_frame(ack=0)))
        self.assertEqual(init_c[0].server_index, 1)

    def test_successful_fresh_gateway_supersedes_old_game_lease_exactly(self):
        _gateway_a, token_a = self.issue_ticket()
        old_game, _auth_a = self.authenticate(token_a)
        self._send(old_game, old_game.handle(self.boundary_frame(ack=0)))
        state = self.plan._resume_state(self.broker)
        self.assertIs(state.active_connection, old_game)

        _gateway_b, token_b = self.issue_ticket()
        self.assertIsNone(state.active_connection)
        with self.assertRaises(InitializationError) as caught:
            old_game.handle(self.heartbeat_frame(ack=old_game._highest_server_index))
        self.assertEqual(caught.exception.code, "stale-game-connection")

        new_game, auth_b = self.authenticate(token_b, ack=0)
        self.assertEqual(auth_b[0].server_index, 0)
        self._send(new_game, new_game.handle(self.boundary_frame(ack=0)))
        old_game.close()
        self.assertIs(state.active_connection, new_game)

    def test_failed_fresh_gateway_write_leaves_active_game_and_cursor_unchanged(self):
        for fail_at in ("write", "drain"):
            with self.subTest(fail_at=fail_at):
                self.setUp()
                _gateway_a, token = self.issue_ticket()
                game, _auth = self.authenticate(token)
                init = self._send(game, game.handle(self.boundary_frame(ack=0)))
                state = self.plan._resume_state(self.broker)
                before = (state.generation, state.latest_server_index, state.active_connection)
                gateway = self.plan.new_connection(self.broker, "gateway")
                request = encode_client_frame(self.gateway_frame())
                events = []

                class Reader:
                    def __init__(self):
                        self.steps = iter((request,))

                    async def read(self, _limit):
                        return next(self.steps)

                class Writer:
                    def write(self, _raw):
                        if fail_at == "write":
                            raise OSError("synthetic fresh-gateway write failure")

                    async def drain(self):
                        if fail_at == "drain":
                            raise OSError("synthetic fresh-gateway drain failure")

                class Plan:
                    def new_connection(self, _broker, _kind):
                        return gateway

                asyncio.run(
                    local_initialization._serve_tcp_connection(
                        Reader(),
                        Writer(),
                        broker=self.broker,
                        initialization_plan=Plan(),
                        kind="gateway",
                        capability="gateway",
                        connection_id=93,
                        event=lambda name, **values: events.append(
                            {"event": name, **values}
                        ),
                    )
                )

                self.assertEqual(
                    (state.generation, state.latest_server_index, state.active_connection),
                    before,
                )
                self.assertEqual(gateway.state, "closed")
                tickets = tuple(self.broker._tickets.values())
                self.assertEqual(len(tickets), 1)
                self.assertFalse(tickets[0].resume_bound)
                beat = self._send(
                    game,
                    game.handle(self.heartbeat_frame(ack=init[-1].server_index)),
                )
                self.assertEqual(beat[0].server_index, init[-1].server_index + 1)
                self.assertIs(state.active_connection, game)
                self.assertTrue(any(item.get("code") == "tcp-io-error" for item in events))

    def _make_initialized_game_for_transport(self):
        _gateway, token = self.issue_ticket()
        game, _init = self.initialized_game(token)
        return game

    def _serve_existing_game(self, game, reader_steps, *, write_error=None):
        events = []

        class Reader:
            def __init__(self, steps):
                self.steps = iter(steps)

            async def read(self, _limit):
                return next(self.steps)

        class Writer:
            def write(self, _raw):
                if write_error is not None:
                    raise write_error

            async def drain(self):
                return None

        class Plan:
            def new_connection(self, _broker, _kind):
                return game

        asyncio.run(
            local_initialization._serve_tcp_connection(
                Reader(reader_steps),
                Writer(),
                broker=self.broker,
                initialization_plan=Plan(),
                kind="game",
                capability="authentication",
                connection_id=91,
                event=lambda name, **values: events.append({"event": name, **values}),
            )
        )
        return events

    def test_transport_eof_frame_error_and_write_error_release_exact_game_lease(self):
        for transport_case in ("eof", "frame-error", "write-error"):
            with self.subTest(transport_case=transport_case):
                self.setUp()
                game = self._make_initialized_game_for_transport()
                state = self.plan._resume_state(self.broker)
                cursor_before = state.latest_server_index
                if transport_case == "eof":
                    steps = (b"",)
                    write_error = None
                elif transport_case == "frame-error":
                    steps = (b"\x00\x00\x00\x00",)
                    write_error = None
                else:
                    request = self.heartbeat_frame(ack=game._highest_server_index)
                    steps = (encode_client_frame(request),)
                    write_error = OSError("synthetic socket write failure")
                events = self._serve_existing_game(game, steps, write_error=write_error)
                self.assertIsNone(state.active_connection)
                self.assertEqual(game.state, "closed")
                if transport_case == "write-error":
                    self.assertEqual(state.latest_server_index, cursor_before)
                if transport_case == "frame-error":
                    self.assertTrue(any(item.get("code") == "tcp-frame-invalid" for item in events))
                if transport_case == "write-error":
                    self.assertTrue(any(item.get("code") == "tcp-io-error" for item in events))

    def test_partial_initialization_batch_commits_only_frames_that_drained(self):
        _gateway, token = self.issue_ticket()
        game, auth = self.authenticate(token)
        self.assertEqual(auth[0].server_index, 0)
        self.assertEqual(game.state, "authenticated")
        state = self.plan._resume_state(self.broker)
        self.assertEqual(state.latest_server_index, 0)
        self.assertGreater(len(self.plan._items), 1)
        request = encode_client_frame(self.boundary_frame(ack=0))
        events = []

        class Reader:
            def __init__(self):
                self.steps = iter((request,))

            async def read(self, _limit):
                return next(self.steps)

        class Writer:
            def __init__(self):
                self.writes = 0

            def write(self, _raw):
                self.writes += 1
                if self.writes == 2:
                    raise OSError("synthetic second-frame write failure")

            async def drain(self):
                return None

        class Plan:
            def new_connection(self, _broker, _kind):
                return game

        asyncio.run(
            local_initialization._serve_tcp_connection(
                Reader(),
                Writer(),
                broker=self.broker,
                initialization_plan=Plan(),
                kind="game",
                capability="authentication",
                connection_id=92,
                event=lambda name, **values: events.append(
                    {"event": name, **values}
                ),
            )
        )

        self.assertEqual(state.latest_server_index, 1)
        self.assertIsNone(state.active_connection)
        self.assertEqual(game.state, "closed")
        sent = [item for item in events if item["event"] == "phase_response_sent"]
        self.assertEqual([(item["index"], item["server_index"]) for item in sent], [(0, 1)])
        rejected = [item for item in events if item["event"] == "connection_rejected"]
        self.assertEqual(len(rejected), 1)
        self.assertEqual(rejected[0]["code"], "tcp-io-error")


if __name__ == "__main__":
    unittest.main(verbosity=2)
