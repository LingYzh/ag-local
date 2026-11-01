from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h08_captured_queries as captured
from v5_server.business.h06_session import (
    SCHEMA_SHA256,
    SessionBroker,
    SessionConfig,
    SessionEvent,
)
from v5_server.network.codec import Codec, CodecError
from v5_server.network.framing import ClientFrame, ServerFrame


_SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"


class _Rejected(ValueError):
    pass


class _Plan:
    def __init__(self, codec, *, nick="Local Profile", portrait=23145, icon_frame=6789):
        self._codec = codec
        self._seed = {
            "records": [
                {"command": 23009, "values": {"nick": nick}},
                {"command": 32009, "values": {"icon": portrait, "icon_frame": icon_frame}},
            ]
        }


class _Connection:
    def __init__(self, codec, *, owned_hero_ids=(1012,), user_id=0x123456789ABCDEF,
                 nick="Local Profile", portrait=23145, icon_frame=6789):
        self._plan = _Plan(
            codec, nick=nick, portrait=portrait, icon_frame=icon_frame
        )
        self._broker = SessionBroker(codec, SessionConfig(
            account="captured-query-test", gateway_password="test-password",
            channel_id=1, app_id="307", platform_type=0, server_id=1,
            game_ip="127.0.0.1", game_port=50315, user_id=user_id,
        ))
        self._base = self._broker.new_connection("game", "gateway")
        self._owned = set(owned_hero_ids)
        self._last_request_index = 0
        self._last_ack = 0
        self._highest_server_index = 2
        self._next_server_index = 3
        self._auxiliary_push_count = 0
        self._events = []
        self.setting_writes = []
        self.friend_model = {"unchanged": True}

    def _validate_postauth_header(self, frame, *, heartbeat):
        if heartbeat or frame.marker not in (7, 8):
            self._reject(frame.command, "invalid-postauthentication-header")
        if not 0 <= frame.server_index <= self._highest_server_index:
            self._reject(frame.command, "invalid-server-acknowledgement")

    def _reject(self, command, code):
        raise _Rejected(code)

    def _decode_owned_rpc(self, frame, message, code, fields, *, repeated_fields=None,
                          optional_fields=None):
        self._validate_postauth_header(frame, heartbeat=False)
        if not 1 <= frame.index <= 0xFFFF or frame.index <= self._last_request_index:
            self._reject(frame.command, "invalid-owned-rpc-request-index")
        try:
            values = self._plan._codec.decode(message, frame.body)
        except CodecError:
            self._reject(frame.command, code)
        repeated = set() if repeated_fields is None else set(repeated_fields)
        optional = repeated | (set() if optional_fields is None else set(optional_fields))
        if set(values) - fields or fields - set(values) - optional:
            self._reject(frame.command, code)
        for field in repeated:
            values.setdefault(field, [])
        return values

    def _encode_owned_rpc_reply(self, frame, response_command, response_message, event_code,
                                *, setting=None, response_values=None, notifications=None):
        body = self._plan._codec.encode(
            response_message, {"result": 0} if response_values is None else response_values
        )
        response = ServerFrame(response_command, frame.index, self._next_server_index, body, 0)
        if setting is not None:
            self.setting_writes.append(deepcopy(setting))
        self._last_request_index = frame.index
        self._last_ack = frame.server_index
        self._highest_server_index = self._next_server_index
        self._next_server_index += 1
        self._events.append(SessionEvent("initialization", frame.command, event_code))
        return (response,)

    def _owned_hero_ids(self):
        return set(self._owned)

    def _validate_auxiliary_push_header(self, frame):
        self._validate_postauth_header(frame, heartbeat=False)
        if frame.index != 0:
            self._reject(frame.command, "invalid-auxiliary-push-index")
        if self._auxiliary_push_count >= 128:
            self._reject(frame.command, "auxiliary-push-limit-exceeded")

    def _accept_auxiliary_push(self, frame, event_code):
        self._last_ack = frame.server_index
        self._auxiliary_push_count += 1
        self._events.append(SessionEvent("initialization", frame.command, event_code))
        return ()


class H08CapturedQueriesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _rpc(self, command, message, values, *, owned=(1012,), index=1, server_index=2):
        connection = _Connection(self.codec, owned_hero_ids=owned)
        body = self.codec.encode(message, values)
        frame = ClientFrame(command, index, server_index, body, 8)
        return connection, frame, captured.handle_captured_queries_rpc(connection, frame)

    def _rank_frame(self, rank_id=1, children_id_list=(0,), *, index=1, server_index=2):
        body = self.codec.encode("p69_pb.cs_69002", {
            "rank_id": rank_id,
            "children_id_list": list(children_id_list),
        })
        return ClientFrame(69002, index, server_index, body, 8)

    def test_expired_currency_query_only_acknowledges_client_prompt(self):
        connection, _frame, responses = self._rpc(
            15024, "p15_pb.cs_15024", {"nothing": 0}
        )
        self.assertEqual(len(responses), 1)
        response = responses[0]
        self.assertEqual(response.command, 15025)
        self.assertEqual(response.index, 1)
        self.assertEqual(self.codec.decode("p15_pb.sc_15025", response.body), {"result": 0})
        self.assertEqual(connection.setting_writes, [])

        # The captured decoder normalized omitted protobuf default 0 to {}.
        # Accept its actual empty wire body as the same no-op request.
        connection = _Connection(self.codec)
        frame = ClientFrame(15024, 1, 2, b"", 8)
        responses = captured.handle_captured_queries_rpc(connection, frame)
        self.assertEqual(self.codec.decode("p15_pb.sc_15025", responses[0].body), {"result": 0})

    def test_expired_currency_query_reports_unsupported_discriminator_without_disconnect(self):
        connection = _Connection(self.codec)
        frame = ClientFrame(
            15024, 1, 2, self.codec.encode("p15_pb.cs_15024", {"nothing": 1}), 8
        )
        responses = captured.handle_captured_queries_rpc(connection, frame)
        self.assertEqual(self.codec.decode("p15_pb.sc_15025", responses[0].body), {"result": 2})
        self.assertEqual(connection._last_request_index, 1)

    def test_friend_refresh_ack_does_not_mutate_local_friend_provider(self):
        connection, _frame, responses = self._rpc(
            19030, "p19_pb.cs_19030", {"type": 1}
        )
        self.assertEqual(responses[0].command, 19031)
        self.assertEqual(self.codec.decode("p19_pb.sc_19031", responses[0].body), {"result": 0})
        self.assertEqual(connection.friend_model, {"unchanged": True})
        self.assertEqual(connection.setting_writes, [])

    def test_friend_refresh_reports_uncaptured_type_without_disconnect(self):
        connection = _Connection(self.codec)
        frame = ClientFrame(
            19030, 1, 2, self.codec.encode("p19_pb.cs_19030", {"type": 2}), 8
        )
        responses = captured.handle_captured_queries_rpc(connection, frame)
        self.assertEqual(self.codec.decode("p19_pb.sc_19031", responses[0].body), {"result": 2})
        self.assertEqual(connection._last_request_index, 1)

    def test_recommend_equip_check_requires_currently_owned_hero(self):
        _connection, _frame, responses = self._rpc(
            32042, "p32_pb.cs_32042", {"role_id": 1012}
        )
        self.assertEqual(responses[0].command, 32043)
        self.assertEqual(self.codec.decode("p32_pb.sc_32043", responses[0].body), {"result": 0})

        connection = _Connection(self.codec, owned_hero_ids=(1012,))
        frame = ClientFrame(
            32042, 1, 2, self.codec.encode("p32_pb.cs_32042", {"role_id": 1013}), 8
        )
        responses = captured.handle_captured_queries_rpc(connection, frame)
        self.assertEqual(self.codec.decode("p32_pb.sc_32043", responses[0].body), {"result": 2})
        self.assertEqual(connection._last_request_index, 1)

    def test_red_point_push_consumes_only_captured_ids_without_reply(self):
        red_dot = min(captured.CAPTURED_RED_DOT_IDS)
        connection = _Connection(self.codec)
        frame = ClientFrame(
            56002, 0, 2, self.codec.encode("p56_pb.cs_56002", {"red_dot": red_dot}), 8
        )
        responses = captured.handle_captured_queries_rpc(connection, frame)
        self.assertEqual(responses, ())
        self.assertEqual(connection._auxiliary_push_count, 1)
        self.assertEqual(connection._last_ack, 2)
        self.assertEqual(connection._next_server_index, 3)
        self.assertEqual(connection.setting_writes, [])
        self.assertEqual(connection._events[-1].code, "captured_red_point_notification_consumed")

    def test_red_point_push_discards_unknown_id_and_rejects_unknown_fields(self):
        connection = _Connection(self.codec)
        unknown_id = max(captured.CAPTURED_RED_DOT_IDS) + 1
        frame = ClientFrame(
            56002, 0, 2, self.codec.encode("p56_pb.cs_56002", {"red_dot": unknown_id}), 8
        )
        self.assertEqual(captured.handle_captured_queries_rpc(connection, frame), ())
        self.assertEqual(connection._auxiliary_push_count, 1)
        self.assertEqual(connection._events[-1].code, "unsupported_red_point_notification_discarded")

        valid = self.codec.encode(
            "p56_pb.cs_56002", {"red_dot": min(captured.CAPTURED_RED_DOT_IDS)}
        )
        connection = _Connection(self.codec)
        frame = ClientFrame(56002, 0, 2, valid + b"\x10\x01", 8)
        with self.assertRaisesRegex(_Rejected, "red-point-push-payload-invalid"):
            captured.handle_captured_queries_rpc(connection, frame)
        self.assertEqual(connection._auxiliary_push_count, 0)

    def test_mythic_rank_query_returns_local_unranked_child_and_keeps_connection(self):
        local_user_id = 0x123456789ABCDEF
        connection = _Connection(
            self.codec, user_id=local_user_id, nick="Current Local Nick",
            portrait=45123, icon_frame=9876,
        )
        seed_before = deepcopy(connection._plan._seed)
        frame = self._rank_frame()
        responses = captured.handle_captured_queries_rpc(connection, frame)

        self.assertEqual(len(responses), 1)
        response = responses[0]
        self.assertEqual((response.command, response.index, response.server_index), (69003, 1, 3))
        decoded = self.codec.decode("p69_pb.sc_69003", response.body)
        self.assertEqual(decoded["result"], 0)
        self.assertEqual(len(decoded["children_rank_list"]), 1)
        child = decoded["children_rank_list"][0]
        self.assertEqual(child["children_id"], 0)
        self.assertEqual(child["total"], 0)
        rank = child["my_rank"]
        self.assertEqual(rank["user_id"], local_user_id)
        self.assertEqual(rank["nick"], "Current Local Nick")
        self.assertEqual((rank["portrait"], rank["frame"]), (45123, 9876))
        self.assertEqual(
            (rank["score"], rank["difficulty"], rank["rank"], rank["timestamp"]),
            (0, 0, 0, 0),
        )
        self.assertEqual(connection._last_request_index, 1)
        self.assertEqual(connection._last_ack, 2)
        self.assertEqual(connection.setting_writes, [])
        self.assertEqual(connection._plan._seed, seed_before)

        # A subsequent owned query is accepted with the next index/ack, so the
        # rank request does not close or poison the post-auth connection.
        followup = ClientFrame(
            15024, 2, 3, self.codec.encode("p15_pb.cs_15024", {"nothing": 0}), 8
        )
        followup_responses = captured.handle_captured_queries_rpc(connection, followup)
        self.assertEqual(followup_responses[0].command, 15025)
        self.assertEqual(
            self.codec.decode("p15_pb.sc_15025", followup_responses[0].body),
            {"result": 0},
        )
        self.assertEqual(connection._last_request_index, 2)
        self.assertEqual(connection.setting_writes, [])

    def test_mythic_rank_query_returns_result_two_for_uncaptured_valid_branches(self):
        cases = ((2, (0,)), (1, ()), (1, (0, 0)), (1, (1,)))
        for rank_id, children_id_list in cases:
            with self.subTest(rank_id=rank_id, children_id_list=children_id_list):
                connection = _Connection(self.codec)
                frame = self._rank_frame(rank_id, children_id_list)
                responses = captured.handle_captured_queries_rpc(connection, frame)
                self.assertEqual([response.command for response in responses], [69003])
                self.assertEqual(
                    self.codec.decode("p69_pb.sc_69003", responses[0].body),
                    {"result": 2},
                )
                self.assertEqual(connection._last_request_index, 1)
                self.assertEqual(connection._last_ack, 2)
                self.assertEqual(connection.setting_writes, [])

    def test_mythic_rank_query_strictly_rejects_unknown_or_missing_wire_fields(self):
        connection = _Connection(self.codec)
        valid = self.codec.encode("p69_pb.cs_69002", {
            "rank_id": 1, "children_id_list": [0],
        })
        unknown_field = ClientFrame(69002, 1, 2, valid + b"\x18\x01", 8)
        with self.assertRaisesRegex(_Rejected, "mythic-rank-query-payload-invalid"):
            captured.handle_captured_queries_rpc(connection, unknown_field)
        self.assertEqual(connection._last_request_index, 0)

        # rank_id is required even though children_id_list is repeated.
        missing_rank_id = ClientFrame(69002, 1, 2, b"\x10\x00", 8)
        with self.assertRaisesRegex(_Rejected, "mythic-rank-query-payload-invalid"):
            captured.handle_captured_queries_rpc(connection, missing_rank_id)
        self.assertEqual(connection._last_request_index, 0)

    def test_mythic_rank_query_enforces_owned_request_index_and_ack_guards(self):
        body = self.codec.encode("p69_pb.cs_69002", {
            "rank_id": 1, "children_id_list": [0],
        })
        invalid_index = _Connection(self.codec)
        with self.assertRaisesRegex(_Rejected, "invalid-owned-rpc-request-index"):
            captured.handle_captured_queries_rpc(
                invalid_index, ClientFrame(69002, 0, 2, body, 8)
            )
        self.assertEqual(invalid_index._last_request_index, 0)

        invalid_ack = _Connection(self.codec)
        with self.assertRaisesRegex(_Rejected, "invalid-server-acknowledgement"):
            captured.handle_captured_queries_rpc(
                invalid_ack, ClientFrame(69002, 1, 3, body, 8)
            )
        self.assertEqual(invalid_ack._last_request_index, 0)

        replay = _Connection(self.codec)
        first = ClientFrame(69002, 1, 2, body, 8)
        self.assertEqual(len(captured.handle_captured_queries_rpc(replay, first)), 1)
        with self.assertRaisesRegex(_Rejected, "invalid-owned-rpc-request-index"):
            captured.handle_captured_queries_rpc(
                replay, ClientFrame(69002, 1, 3, body, 8)
            )
        self.assertEqual(replay._last_request_index, 1)

    def test_idol_queries_are_readonly_and_unsupported_type_keeps_session(self):
        connection = _Connection(self.codec)
        before = deepcopy(connection._plan._seed)
        for index, command, values, expected in (
                (1, 58180, {"battle_type": 2}, {"result": 2}),
                (2, 58180, {"battle_type": 1}, {"result": 0}),
                (3, 58216, {}, {"result": 0})):
            frame = ClientFrame(command, index, connection._highest_server_index,
                                self.codec.encode(f"p58_pb.cs_{command}", values), 8)
            response, = captured.handle_captured_queries_rpc(connection, frame)
            self.assertEqual((response.command, response.index), (command + 1, index))
            self.assertEqual(self.codec.decode(f"p58_pb.sc_{command+1}", response.body), expected)
        self.assertEqual(connection._last_request_index, 3)
        self.assertEqual(connection.setting_writes, [])
        self.assertEqual(connection._plan._seed, before)

    def test_idol_queries_enforce_wire_index_and_ack(self):
        for command, body in ((58216, b"\x08\x01"), (58180, b""), (58180, b"\x80")):
            with self.subTest(command=command, body=body):
                connection = _Connection(self.codec)
                with self.assertRaises(_Rejected):
                    captured.handle_captured_queries_rpc(connection, ClientFrame(command, 1, 2, body, 8))
        for frame in (ClientFrame(58216, 0, 2, b"", 8), ClientFrame(58216, 1, 3, b"", 8)):
            with self.subTest(frame=frame):
                with self.assertRaises(_Rejected):
                    captured.handle_captured_queries_rpc(_Connection(self.codec), frame)

    def test_unimplemented_commands_are_not_claimed(self):
        connection = _Connection(self.codec)
        for command in (10700, 42004, 44016, 44024):
            with self.subTest(command=command):
                frame = ClientFrame(command, 1, 2, b"", 8)
                self.assertIsNone(captured.handle_captured_queries_rpc(connection, frame))


if __name__ == "__main__":
    unittest.main()
