"""Transport-level request observations using real framing and protobuf bytes."""
from __future__ import annotations

import asyncio
import hashlib
import json
import math
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from v5_server.business import h05_tls_resources_probe as resources
from v5_server.business import h07_local_initialization as game
from v5_server.business import h07_station_shop as shop
from v5_server.business.h06_session import SCHEMA_SHA256, SessionError, SessionEvent
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame, ServerFrame, encode_client_frame
from v5_server.network.battle_endpoint import BattleEndpoint


_SHOP_SCHEMA_PATH = Path(__file__).resolve().parents[2] / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"


def _codec():
    schema = json.dumps({"messages": [{"name": "p14_pb.sc_14035", "fields": [
        {"name": "private", "number": 1, "type": "bytes", "label": "optional", "ref": None},
        {"name": "result", "number": 3, "type": "uint32", "label": "required", "ref": None},
    ]}]}).encode()
    return Codec(schema, hashlib.sha256(schema).hexdigest())


class RequestTelemetryTests(unittest.IsolatedAsyncioTestCase):
    async def _game(self, *, result=0, fail=None, drain_fail=None, log_fail=False, observations=None,
                    lock_wait=0, phase_codes=()):
        clock = [0.0]
        events, committed, writes = [], [], []
        if observations is not None:
            events = observations
        codec = _codec()
        request = ClientFrame(14034, 7, 0, b"account-token-private-body", 8)
        # A push carrying a nonzero result comes first, with a different request index.
        push = ServerFrame(14035, 0, 1, codec.encode("p14_pb.sc_14035", {"result": 99}), 0)
        reply = ServerFrame(14035, 7, 2, codec.encode("p14_pb.sc_14035",
                            {"private": b"response-token-secret", "result": result}), 0)

        class Handler:
            state = "initialized"

            def __init__(self):
                self.events = []

            def handle(self, frame):
                clock[0] += 0.002
                self.events.extend(SessionEvent("initialization", frame.command, code)
                                   for code in phase_codes)
                if fail:
                    raise fail
                return (push, reply)

            def response_sent(self, response, batch):
                clock[0] += 0.003
                committed.append(response)

        class Reader:
            chunks = iter((encode_client_frame(request), b""))

            async def read(self, limit):
                clock[0] += 500  # Idle client time is excluded from the measurement.
                return next(self.chunks)

        class Writer:
            def write(self, body):
                writes.append(body)

            async def drain(self):
                clock[0] += 0.005
                if drain_fail:
                    raise drain_fail

        def event(event_name, **values):
            if log_fail:
                raise RuntimeError("secret-output-failure")
            events.append({"event": event_name, **values})

        handler = Handler()
        plan = SimpleNamespace(_codec=codec, new_connection=lambda *_: handler)
        class QueueLock:
            async def __aenter__(self):
                clock[0] += lock_wait

            async def __aexit__(self, *args):
                pass

        with (patch.object(resources.time, "perf_counter", side_effect=lambda: clock[0]),
              patch.object(game.asyncio, "Lock", return_value=QueueLock())):
            await game._serve_tcp_connection(Reader(), Writer(), object(), plan,
                                            "game", "authentication", 1, event)
        return events, committed, writes

    def _completed(self, events):
        rows = [item for item in events if item["event"] == "request_completed"]
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertRegex(row["at"], r"T.*\+00:00$")
        self.assertTrue(math.isfinite(row["duration_ms"]))
        self.assertGreaterEqual(row["duration_ms"], 0)
        self.assertRegex(row["name"], r"^[A-Za-z][A-Za-z0-9._-]{0,79}$")
        if row["error"]:
            self.assertRegex(row["error"], r"^[a-z][a-z0-9-]{0,63}$")
        for private in ("account-token-private-body", "response-token-secret", "secret-exception"):
            self.assertNotIn(private, repr(events))
        return row

    async def test_game_success_matches_request_reply_and_includes_all_commits(self):
        events, committed, writes = await self._game()
        row = self._completed(events)
        self.assertEqual((row["transport"], row["command"], row["status"], row["result_code"]),
                         ("game", 14034, "ok", 0))
        self.assertAlmostEqual(row["duration_ms"], 18, places=5)
        self.assertEqual(len(committed), 2)
        self.assertEqual(len(writes), 2)

    async def test_game_duration_includes_operation_queue_wait(self):
        events, _, _ = await self._game(lock_wait=0.025)
        self.assertAlmostEqual(self._completed(events)["duration_ms"], 43, places=5)

    async def test_game_name_uses_last_safe_current_session_event_code(self):
        events, _, _ = await self._game(phase_codes=("request_accepted", "station_updated"))
        self.assertEqual(self._completed(events)["name"], "station_updated")
        events, _, _ = await self._game(fail=SessionError("secret-exception"),
                                       phase_codes=("station_request_rejected",))
        self.assertEqual(self._completed(events)["name"], "station_request_rejected")

    async def test_previous_request_name_is_not_reused_for_same_command(self):
        rows = []
        class Handler:
            state = "initialized"
            events = []
            calls = 0

            def handle(self, frame):
                self.calls += 1
                if self.calls == 1:
                    self.events.append(SessionEvent("initialization", frame.command, "station_updated"))
                return ()

        handler = Handler()
        plan = SimpleNamespace(new_connection=lambda *_: handler)
        body = b"".join(encode_client_frame(ClientFrame(14034, index, 0, b"private", 8))
                        for index in (7, 8))
        reader = SimpleNamespace(read=AsyncMock(side_effect=(body, b"")))
        await game._serve_tcp_connection(reader, object(), object(), plan, "game", "authentication", 1,
                                        lambda event_name, **kw: rows.append({"event": event_name, **kw}))
        self.assertEqual([row["name"] for row in rows if row["event"] == "request_completed"],
                         ["station_updated", "game-command"])

    def test_game_name_filters_wrong_command_and_unsafe_codes(self):
        handler = SimpleNamespace(events=[
            SessionEvent("initialization", 14034, "prior_request"),
            SessionEvent("initialization", 14035, "wrong_command"),
            SessionEvent("initialization", 14034, "private name with spaces"),
            SessionEvent("initialization", 14034, "x" * 81),
        ])
        self.assertEqual(game._request_name(handler, 14034, 1), "game-command")

    def test_shop_diagnostic_sanitizer_accepts_only_exact_safe_event_shape(self):
        event = shop.ShopDiagnosticEvent(
            "initialization", 20012, "station_shop_rejected",
            shop_id=True,
            buy_source=0x100000000,
            buy_rows=tuple((row, False, 0) for row in range(25)),
            row_count=999999999,
            reason="private-exception-text",
        )
        values = game._record_values(event, include_shop_diagnostic=True)
        self.assertEqual(values["shop_id"], None)
        self.assertEqual(values["buy_source"], None)
        self.assertEqual(values["row_count"], 20)
        self.assertEqual(values["reason"], "projection-rejected")
        self.assertEqual(len(values["buy_rows"]), 19)
        self.assertTrue(all(row["buy_num"] is None for row in values["buy_rows"]))
        self.assertNotIn("cost_items", values)
        self.assertNotIn("private-exception-text", repr(values))
        self.assertEqual(
            game._record_values(SessionEvent("initialization", 20012, "station_shop_rejected"),
                                include_shop_diagnostic=True),
            {"phase": "initialization", "command": 20012, "code": "station_shop_rejected"},
        )

    async def test_shop_phase_request_has_safe_diagnostics_and_completion_shape_stays_fixed(self):
        codec = Codec(_SHOP_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)
        request = ClientFrame(20012, 7, 0, codec.encode("p20_pb.cs_20012", {
            "shop_id": 98,
            "buy_source": 0,
            "buy_goods_list": [{
                "buy_id": 99000001,
                "buy_num": 1,
                "cost_items": [{"id": 54, "num": 300}],
                "buy_type": 0,
            }],
        }), 8)
        encoded_request = encode_client_frame(request)
        events, writes, committed = [], [], []

        class Handler:
            state = "initialized"

            def __init__(self, plan):
                self._plan = plan
                self._events = []
                self._next_server_index = 1
                self._last_request_index = 0
                self._last_ack = 0
                self._highest_server_index = 0

            @property
            def events(self):
                return self._events

            def _decode_owned_rpc(self, frame, message, code, fields):
                values = self._plan._codec.decode(message, frame.body)
                if set(values) != fields:
                    raise SessionError(code)
                return values

            def _reject(self, command, code):
                self._events.append(SessionEvent("initialization", command, code))
                raise SessionError(code)

            @staticmethod
            def _server_frame(command, body, server_index, *, index):
                return ServerFrame(command, index, server_index, body, 0)

            def handle(self, frame):
                return shop.handle_shop_rpc(self, frame)

            def response_sent(self, response, batch):
                committed.append(response)

        plan = SimpleNamespace(
            _codec=codec,
            _role_transactions_enabled=True,
            _settings_store=None,
            new_connection=lambda *_: Handler(plan),
        )

        class Reader:
            chunks = iter((encoded_request, b""))

            async def read(self, limit):
                return next(self.chunks)

        class Writer:
            def write(self, body):
                writes.append(body)

            async def drain(self):
                pass

        await game._serve_tcp_connection(
            Reader(), Writer(), object(), plan, "game", "authentication", 3,
            lambda event_name, **values: events.append({"event": event_name, **values}),
        )
        phase = [row for row in events if row["event"] == "phase_request"]
        self.assertEqual(len(phase), 1)
        self.assertEqual(
            {key: phase[0][key] for key in (
                "phase", "command", "code", "shop_id", "buy_source",
                "buy_rows", "row_count", "reason",
            )},
            {
                "phase": "initialization",
                "command": 20012,
                "code": "station_shop_rejected",
                "shop_id": 98,
                "buy_source": 0,
                "buy_rows": [{"buy_id": 99000001, "buy_num": 1, "buy_type": 0}],
                "row_count": 1,
                "reason": "unsupported-shop",
            },
        )
        completion = self._completed(events)
        self.assertEqual(
            set(completion),
            {"event", "at", "transport", "command", "name", "status",
             "duration_ms", "result_code", "error"},
        )
        self.assertEqual(
            (completion["transport"], completion["command"], completion["name"],
             completion["status"], completion["result_code"], completion["error"]),
            ("game", 20012, "station_shop_rejected", "rejected", 2, "game-result-rejected"),
        )
        self.assertEqual(len(committed), 1)
        self.assertEqual(writes, [game.encode_server_frame(committed[0])])
        self.assertEqual(codec.decode("p20_pb.sc_20013", committed[0].body), {"result": 2})
        self.assertNotIn("cost_items", repr(events))
        self.assertNotIn("token", repr(events))

        events.clear()
        writes.clear()
        committed.clear()
        Reader.chunks = iter((encoded_request, b""))
        with patch.object(game, "_safe_shop_diagnostic_uint32", side_effect=RuntimeError("private-log-error")):
            await game._serve_tcp_connection(
                Reader(), Writer(), object(), plan, "game", "authentication", 3,
                lambda event_name, **values: events.append({"event": event_name, **values}),
            )
        self.assertEqual(len(writes), 1)
        self.assertEqual(len(committed), 1)
        completion = self._completed(events)
        self.assertEqual((completion["result_code"], completion["status"]), (2, "rejected"))
        phase = next(row for row in events if row["event"] == "phase_request")
        self.assertEqual(set(phase) - {"event", "capability", "connection_id"},
                         {"phase", "command", "code"})
        self.assertNotIn("private-log-error", repr(events))

        events.clear()
        writes.clear()
        committed.clear()
        Reader.chunks = iter((encoded_request, b""))
        malformed = {
            "shop_id": 99,
            "buy_source": 0,
            "buy_goods_list": [{
                "buy_id": 99000001,
                "buy_type": 0,
                "cost_items": [{"id": 54, "num": 300}],
            }],
        }
        with patch.object(codec, "decode", return_value=malformed):
            await game._serve_tcp_connection(
                Reader(), Writer(), object(), plan, "game", "authentication", 3,
                lambda event_name, **values: events.append({"event": event_name, **values}),
            )
        phase = next(row for row in events if row["event"] == "phase_request")
        self.assertEqual((phase["reason"], phase["buy_rows"]),
                         ("invalid-rows", [{"buy_id": 99000001, "buy_num": None, "buy_type": 0}]))
        rejected = next(row for row in events if row["event"] == "connection_rejected")
        self.assertEqual(set(rejected),
                         {"event", "capability", "connection_id", "phase", "command", "code"})
        self.assertEqual((rejected["command"], rejected["code"]),
                         (20012, "station-shop-item-shape-invalid"))
        completion = self._completed(events)
        self.assertEqual((completion["name"], completion["status"], completion["error"],
                          completion["result_code"]),
                         ("station-shop-item-shape-invalid", "rejected", "game-session-rejected", None))
        self.assertEqual((writes, committed), ([], []))

    async def test_game_business_rejection_reads_nonfirst_scalar_without_decoding_pushes(self):
        with patch.object(Codec, "decode", side_effect=AssertionError("full decode forbidden")):
            events, committed, _ = await self._game(result=2)
        row = self._completed(events)
        self.assertEqual((row["status"], row["result_code"], row["error"]),
                         ("rejected", 2, "game-result-rejected"))
        self.assertEqual(len(committed), 2)

    async def test_game_session_rejection_is_fixed_and_redacted(self):
        events, _, _ = await self._game(fail=SessionError("secret-exception"))
        row = self._completed(events)
        self.assertEqual((row["status"], row["error"]), ("rejected", "game-session-rejected"))

    async def test_game_io_error_and_timeout_do_not_commit_response(self):
        for error, code in ((OSError("secret-exception"), "tcp-io-error"),
                            (asyncio.TimeoutError(), "tcp-write-timeout")):
            with self.subTest(code=code):
                events, committed, _ = await self._game(drain_fail=error)
                row = self._completed(events)
                self.assertEqual((row["status"], row["error"]), ("error", code))
                self.assertEqual(committed, [])

    async def test_game_logging_failure_preserves_send_and_commit(self):
        _, committed, writes = await self._game(log_fail=True)
        self.assertEqual((len(committed), len(writes)), (2, 2))

    async def test_game_unexpected_exception_still_emits_fixed_completion(self):
        events = []
        with self.assertRaises(RuntimeError):
            await self._game(fail=RuntimeError("secret-exception"), observations=events)
        row = self._completed(events)
        self.assertEqual((row["status"], row["error"]), ("error", "game-handler-failed"))

    def test_initialization_batch_without_direct_result_does_not_decode_pushes(self):
        codec = _codec()
        plan = SimpleNamespace(_codec=codec)
        request = ClientFrame(10200, 9, 0, b"", 8)
        push = ServerFrame(14035, 0, 2, codec.encode("p14_pb.sc_14035", {"result": 2}), 0)
        with patch.object(Codec, "decode", side_effect=AssertionError("push decode forbidden")):
            self.assertIsNone(game._request_result(plan, request, (push,)))

    async def test_game_invalid_transport_has_own_redacted_rejection(self):
        rows = []
        reader = SimpleNamespace(read=AsyncMock(return_value=b"\x00" * 13))
        handler = SimpleNamespace(state="open", events=())
        plan = SimpleNamespace(new_connection=lambda *_: handler)
        await game._serve_tcp_connection(reader, object(), object(), plan, "game", "authentication", 1,
                                        lambda event_name, **kw: rows.append({"event": event_name, **kw}))
        row = self._completed(rows)
        self.assertEqual((row["status"], row["command"], row["error"]),
                         ("rejected", None, "tcp-frame-invalid"))

    async def _http(self, response_status=200, fail=False, header_fail=False, admitted=True):
        events, callbacks = [], []
        clock = [0.0]
        raw = (b"GET /sdk-api/pass/gamecfg/getInfo?token=secret-query HTTP/1.1\r\n"
               b"Host: open.ys4fun.com\r\n\r\n")

        class Writer:
            transport = object()

            async def start_tls(self, *args, **kwargs):
                clock[0] += 400

        class Server:
            def close(self):
                pass

            async def wait_closed(self):
                pass

        async def start_server(callback, *args, **kwargs):
            callbacks.append(callback)
            return Server()

        async def read_header(reader):
            clock[0] += 600
            if header_fail and len(reader) == 1:
                raise resources._RequestRejected()
            return reader.pop(0)

        async def handle_request(reader, header, role):
            clock[0] += 0.004
            if fail:
                raise RuntimeError("secret-exception")
            response = (resources._json_response(b'{}') if response_status == 200
                        else resources._fixed_status_response(response_status))
            return resources.ExtensionResult(response,
                                             "game-config", (), status=response_status)

        async def write_fixed(writer, response):
            clock[0] += 0.006
            return True

        async def control_input(*args):
            try:
                await callbacks[0]([b"CONNECT open.ys4fun.com:443 HTTP/1.1\r\n\r\n", raw], Writer())
            except RuntimeError:
                if not fail:
                    raise
            return "shutdown\n"

        extension = SimpleNamespace(MODE="test", parse_plain_header=lambda *_: "update",
                                    handle_request=handle_request)
        prepared = SimpleNamespace(extension=extension, row={"port": 1}, tls_contexts={"update": None})
        with (patch.object(resources, "_runtime_identity", return_value=("test", "digest")),
              patch.object(resources, "_validate_additional_listeners", return_value=()),
              patch.object(resources, "_emit_event", side_effect=lambda instance, event_name, **kw:
                           events.append({"event": event_name, **kw})),
              patch.object(resources.asyncio, "start_server", side_effect=start_server),
              patch.object(resources.asyncio, "to_thread", side_effect=control_input),
              patch.object(resources._base, "_read_header", side_effect=read_header),
              patch.object(resources._base, "_write_fixed", side_effect=write_fixed),
              patch.object(resources._base, "_close_writer", new=AsyncMock()),
              patch.object(resources._base, "_control_command", return_value="shutdown"),
              patch.object(resources, "MAX_CONCURRENT_CONNECTIONS", 8 if admitted else 0),
              patch.object(resources.time, "perf_counter", side_effect=lambda: clock[0])):
            await resources.serve({}, prepared)
        return [item for item in events if item.get("name") != "connect"]

    async def test_http_success_and_rejections_are_redacted_and_exclude_input_tls_wait(self):
        for status in (200, 400, 404):
            with self.subTest(status=status):
                events = await self._http(status)
                row = self._completed(events)
                self.assertEqual((row["name"], row["result_code"], row["status"]),
                                 ("game-config", status, "ok" if status == 200 else "rejected"))
                self.assertAlmostEqual(row["duration_ms"], 10, places=5)
                self.assertNotIn("secret-query", repr(events))

    async def test_http_exception_uses_fixed_classification(self):
        row = self._completed(await self._http(fail=True))
        self.assertEqual((row["status"], row["error"]), ("error", "http-handler-failed"))
        self.assertIsNone(row["result_code"])

    async def test_http_header_rejection_preserves_response_and_completion(self):
        row = self._completed(await self._http(header_fail=True))
        self.assertEqual((row["name"], row["result_code"], row["status"]),
                         ("http-other", 400, "rejected"))

    async def test_http_admission_rejection_has_fixed_completion_without_reading_header(self):
        row = self._completed(await self._http(admitted=False))
        self.assertEqual((row["name"], row["result_code"], row["status"], row["error"]),
                         ("http-other", 400, "rejected", "http-rejected"))
        self.assertAlmostEqual(row["duration_ms"], 6, places=5)

    def test_unknown_http_paths_and_queries_are_not_exported(self):
        label = resources._http_request_name(b"GET /secret-account?token=secret HTTP/1.1\r\n\r\n")
        self.assertEqual(label, "other")

    def test_battle_malformed_protocol_and_log_failure_are_safe(self):
        events = []
        endpoint = BattleEndpoint(SimpleNamespace(current=lambda: object()),
                                  event=lambda event_name, **kw: events.append({"event": event_name, **kw}))
        endpoint.datagram_received(b"private-invalid-body", ("127.0.0.1", 22))
        row = self._completed(events)
        self.assertEqual((row["transport"], row["status"], row["error"]),
                         ("battle", "rejected", "battle-protocol-invalid"))
        self.assertNotIn("private-invalid-body", repr(events))
        endpoint.event = lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("secret"))
        endpoint.datagram_received(b"private-invalid-body", ("127.0.0.1", 22))

    def test_stdout_logging_failure_is_contained(self):
        with patch("builtins.print", side_effect=OSError("stdout closed")):
            resources._emit_event("instance", "request_completed")

