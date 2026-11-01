from __future__ import annotations

import asyncio
import socket
import unittest
from types import SimpleNamespace

from v5_server.business.h08_battle_session import BattleSessions
from v5_server.network.battle_report import PrologueReport
from v5_server.network.battle_channel import KCP_PUSH
from v5_server.network.battle_endpoint import BattleEndpoint
from v5_server.network.battle_wire import (
    AppFrame,
    Packet,
    Segment,
    decode_app_frame,
    decode_packet,
    encode_app_frame,
    encode_packet,
)


_PLAYER_ID = 223344
_CLIENT_CONN = 0x1122_3344


def _varint(value: int) -> bytes:
    output = bytearray()
    while value >= 0x80:
        output.append((value & 0x7F) | 0x80)
        value >>= 7
    output.append(value)
    return bytes(output)


def _field_varint(number: int, value: int) -> bytes:
    return _varint(number << 3) + _varint(value)


def _field_bytes(number: int, value: bytes) -> bytes:
    return _varint((number << 3) | 2) + _varint(len(value)) + value


def _report_body(battle_id: int, *, outcome: int = 3,
                 elapsed_ms: int = 41_000, wave_index: int = 8) -> bytes:
    nested = (
        _field_varint(2, elapsed_ms)
        + _field_bytes(14, _varint(42))
        + _field_bytes(15, _varint(wave_index))
    )
    return (
        _field_varint(1, battle_id)
        + _field_varint(2, _PLAYER_ID)
        + _field_varint(3, outcome)
        + _field_bytes(4, nested)
    )


def _prologue_report_body(battle_id: int, *, outcome: int = 1) -> bytes:
    nested = (
        _field_varint(2, 37_500)
        + _field_bytes(14, _varint(27) + _varint(31))
        + _field_bytes(15, _varint(2) + _varint(7))
    )
    return (
        _field_varint(1, battle_id)
        + _field_varint(2, _PLAYER_ID)
        + _field_varint(3, outcome)
        + _field_bytes(4, nested)
    )


class _DatagramQueue(asyncio.DatagramProtocol):
    def __init__(self):
        self.queue: asyncio.Queue[tuple[bytes, tuple]] = asyncio.Queue()

    def datagram_received(self, data, address):
        self.queue.put_nowait((bytes(data), address))


class BattleEndpointLoopbackTests(unittest.IsolatedAsyncioTestCase):
    async def test_prologue_session_selects_prologue_parser_and_event(self):
        owner = object()
        sessions = BattleSessions(
            lambda candidate: candidate is owner,
            id_factory=lambda: 8_765_432,
        )
        session = sessions.issue(
            owner, _PLAYER_ID, stage_id=1_030_001, mode="prologue",
        )
        events = []
        endpoint = BattleEndpoint(
            sessions, event=lambda *args, **kwargs: events.append((args, kwargs)),
        )
        peer_key = (("127.0.0.1", 12001), _CLIENT_CONN)
        peer = SimpleNamespace(ready=False)

        ready_body = _field_varint(1, _PLAYER_ID) + _field_varint(2, session.battle_id)
        ready = endpoint._application(peer_key, peer, AppFrame(1, 130, ready_body, 74))
        self.assertEqual(ready, (AppFrame(0, 125),))
        self.assertTrue(peer.ready)
        self.assertEqual(session.peer, peer_key)

        result = endpoint._application(
            peer_key, peer,
            AppFrame(1, 132, _prologue_report_body(session.battle_id), 75),
        )
        self.assertEqual(result, (
            AppFrame(2, 134, b"", 75),
            AppFrame(0, 135, bytes((8, 1))),
        ))
        self.assertIsInstance(session.report, PrologueReport)
        self.assertEqual(session.report.stat_ids, (27, 31))
        self.assertEqual(session.report.stat_values, (2, 7))
        self.assertEqual(events, [(('battle_result_received',), {
            "code": "prologue-report-accepted", "outcome": 1,
        })])

    async def test_loopback_handshake_ping_ready_report_close_and_rebind(self):
        owner = object()
        sessions = BattleSessions(
            lambda candidate: candidate is owner,
            id_factory=lambda: 9_876_543,
        )
        session = sessions.issue(owner, _PLAYER_ID)
        events = []
        endpoint = BattleEndpoint(
            sessions, event=lambda *args, **kwargs: events.append((args, kwargs)),
        )
        loop = asyncio.get_running_loop()
        server_transport = None
        endpoint_protocol = None
        client_transport = None
        server_addr = None
        try:
            server_transport, endpoint_protocol = await loop.create_datagram_endpoint(
                lambda: endpoint, local_addr=("127.0.0.1", 0),
            )
            server_addr = server_transport.get_extra_info("sockname")
            client_protocol = _DatagramQueue()
            client_transport, _ = await loop.create_datagram_endpoint(
                lambda: client_protocol, local_addr=("127.0.0.1", 0),
            )
            client_addr = client_transport.get_extra_info("sockname")

            # A second socket cannot claim the active endpoint's address.
            busy_probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                exclusive = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
                if exclusive is not None:
                    busy_probe.setsockopt(socket.SOL_SOCKET, exclusive, 1)
                with self.assertRaises(OSError):
                    busy_probe.bind(server_addr)
            finally:
                busy_probe.close()

            client_transport.sendto(
                encode_packet(Packet(1, _CLIENT_CONN, conv=0)), server_addr,
            )
            raw, source = await asyncio.wait_for(client_protocol.queue.get(), 1)
            syn_ack = decode_packet(raw)
            self.assertEqual(source, server_addr)
            self.assertEqual((syn_ack.packet_type, syn_ack.conv), (2, _CLIENT_CONN))
            server_conn = syn_ack.local_conn
            self.assertNotEqual(server_conn, 0)

            client_sn = 0
            server_next_sn = 0
            client_ts = 1

            async def exchange(frame: AppFrame, expected_push_count: int) -> tuple[AppFrame, ...]:
                nonlocal client_sn, server_next_sn, client_ts
                segment = Segment(
                    conv=server_conn,
                    cmd=KCP_PUSH,
                    frg=0,
                    wnd=56,
                    ts=client_ts,
                    sn=client_sn,
                    una=server_next_sn,
                    body=encode_app_frame(frame),
                )
                packet = Packet(4, _CLIENT_CONN, (segment,), conv=server_conn)
                client_transport.sendto(encode_packet(packet), server_addr)
                client_sn += 1
                client_ts += 1
                delivered = []
                while len(delivered) < expected_push_count:
                    response_raw, response_source = await asyncio.wait_for(
                        client_protocol.queue.get(), 1,
                    )
                    self.assertEqual(response_source, server_addr)
                    response_packet = decode_packet(response_raw)
                    if response_packet.packet_type != 4:
                        continue
                    for response_segment in response_packet.segments:
                        if response_segment.cmd != KCP_PUSH:
                            continue
                        self.assertEqual(response_segment.frg, 0)
                        self.assertEqual(response_segment.sn, server_next_sn)
                        server_next_sn += 1
                        delivered.append(decode_app_frame(response_segment.body))
                return tuple(delivered)

            ping = await exchange(AppFrame(1, 100, b"ping1234", 73), 1)
            self.assertEqual(len(ping), 1)
            self.assertEqual((ping[0].flag, ping[0].opcode, ping[0].rpc_id),
                             (2, 101, 73))
            self.assertEqual(ping[0].body[:8], b"ping1234")
            self.assertEqual(len(ping[0].body), 16)

            ready_body = _field_varint(1, _PLAYER_ID) + _field_varint(2, session.battle_id)
            ready = await exchange(AppFrame(1, 130, ready_body, 74), 1)
            self.assertEqual(ready, (AppFrame(0, 125),))
            self.assertEqual(session.peer, (client_addr, _CLIENT_CONN))
            self.assertIsNotNone(session.ready_at)

            result = await exchange(AppFrame(
                1, 132, _report_body(session.battle_id), 75,
            ), 2)
            self.assertEqual(result, (
                AppFrame(2, 134, b"", 75),
                AppFrame(0, 135, bytes((8, 3))),
            ))
            self.assertEqual(session.report.battle_id, session.battle_id)
            self.assertEqual(session.report.player_id, _PLAYER_ID)
            self.assertEqual(session.report.outcome, 3)
            self.assertEqual(session.report.elapsed_ms, 41_000)
            self.assertEqual(session.report.seizure_wave_index, 8)
            self.assertEqual([item for item in events if item[0] != ("request_completed",)], [(("battle_result_received",), {
                "code": "seizure-report-accepted", "outcome": 3,
            })])
            completed = [item[1] for item in events if item[0] == ("request_completed",)]
            self.assertEqual([item["command"] for item in completed], [130, 132])
            self.assertTrue(all(item["status"] == "ok" and item["transport"] == "battle"
                                and item["duration_ms"] >= 0 for item in completed))

            endpoint_protocol.close()
            await endpoint_protocol.wait_closed()
            self.assertEqual(endpoint_protocol.peers, {})

            # Binding after close proves the UDP endpoint released its socket.
            released_probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                exclusive = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
                if exclusive is not None:
                    released_probe.setsockopt(socket.SOL_SOCKET, exclusive, 1)
                released_probe.bind(server_addr)
                self.assertEqual(released_probe.getsockname()[1], server_addr[1])
            finally:
                released_probe.close()
        finally:
            if endpoint_protocol is not None and endpoint_protocol.transport is not None:
                endpoint_protocol.close()
                await endpoint_protocol.wait_closed()
            if client_transport is not None:
                client_transport.close()

