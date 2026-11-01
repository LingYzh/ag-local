from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.network.battle_channel import (
    BattleChannel,
    BattleChannelError,
    KCP_ACK,
    KCP_PUSH,
    KCP_WASK,
    KCP_WINS,
    MAX_APP_MESSAGE_BYTES,
    MAX_DATAGRAM_MTU_BYTES,
    MAX_IN_FLIGHT_SEGMENTS,
    MAX_SEGMENT_PAYLOAD_BYTES,
)
from v5_server.network.battle_wire import (
    AppFrame,
    Packet,
    Segment,
    decode_app_frame,
    encode_packet,
    encode_app_frame,
)


CLIENT_CONN = 0x1111_2222
SERVER_CONN = 0x3333_4444


def _incoming(*segments: Segment, local_conn: int = CLIENT_CONN) -> Packet:
    return Packet(4, local_conn, tuple(segments), conv=SERVER_CONN)


def _client_push(sequence: int, body: bytes, *, frg: int = 0, ts: int = 10,
                 una: int = 0, wnd: int = MAX_IN_FLIGHT_SEGMENTS) -> Segment:
    return Segment(SERVER_CONN, KCP_PUSH, frg, wnd, ts, sequence, una, body)


def _client_ack(sequence: int, timestamp: int, *, una: int = 0,
                wnd: int = MAX_IN_FLIGHT_SEGMENTS) -> Segment:
    return Segment(SERVER_CONN, KCP_ACK, 0, wnd, timestamp, sequence, una)


def _flat_segments(packets: tuple[Packet, ...]) -> tuple[Segment, ...]:
    return tuple(segment for packet in packets for segment in packet.segments)


class BattleChannelTests(unittest.TestCase):
    def test_outbound_frame_uses_required_connections_sequence_and_reliable_fragments(self):
        channel = BattleChannel(CLIENT_CONN, SERVER_CONN, now_ms=0)
        frame = AppFrame(0, 9100, b"x" * 2500)

        packets = channel.send(frame, now_ms=100)
        segments = _flat_segments(packets)

        self.assertEqual(channel.server_conn, SERVER_CONN)
        self.assertEqual(len(packets), 3)
        self.assertEqual([packet.local_conn for packet in packets], [SERVER_CONN] * 3)
        self.assertEqual([packet.conv for packet in packets], [CLIENT_CONN] * 3)
        self.assertEqual([segment.conv for segment in segments], [CLIENT_CONN] * 3)
        self.assertEqual([segment.sn for segment in segments], [0, 1, 2])
        self.assertEqual([segment.frg for segment in segments], [2, 1, 0])
        self.assertTrue(all(len(segment.body) <= MAX_SEGMENT_PAYLOAD_BYTES for segment in segments))
        self.assertTrue(all(len(encode_packet(packet)) <= MAX_DATAGRAM_MTU_BYTES for packet in packets))
        self.assertTrue(all(segment.una == 0 for segment in segments))
        self.assertEqual(decode_app_frame(b"".join(segment.body for segment in segments)), frame)
        self.assertEqual(channel.next_send_sn, 3)
        self.assertEqual(channel.in_flight_segments, 3)

    def test_out_of_order_pushes_are_acked_and_delivered_in_sequence(self):
        channel = BattleChannel(CLIENT_CONN, SERVER_CONN)
        first = AppFrame(0, 1001, b"first")
        second = AppFrame(0, 1002, b"second")

        ack_later, delivered_later = channel.receive(
            _incoming(_client_push(1, encode_app_frame(second), ts=202)), 10,
        )
        ack_first, delivered = channel.receive(
            _incoming(_client_push(0, encode_app_frame(first), ts=101)), 11,
        )

        self.assertEqual(delivered_later, ())
        self.assertEqual(delivered, (first, second))
        self.assertEqual(channel.next_receive_sn, 2)
        ack_segment = _flat_segments(ack_later)[0]
        self.assertEqual((ack_segment.cmd, ack_segment.sn, ack_segment.ts, ack_segment.una),
                         (KCP_ACK, 1, 202, 0))
        ack_segment = _flat_segments(ack_first)[0]
        self.assertEqual((ack_segment.cmd, ack_segment.sn, ack_segment.ts, ack_segment.una),
                         (KCP_ACK, 0, 101, 2))

    def test_duplicate_push_is_acked_again_but_delivered_once(self):
        channel = BattleChannel(CLIENT_CONN, SERVER_CONN)
        frame = AppFrame(0, 2001, b"once")
        packet = _incoming(_client_push(0, encode_app_frame(frame), ts=777))

        first_ack, first_delivery = channel.receive(packet, 1)
        duplicate_ack, duplicate_delivery = channel.receive(packet, 2)

        self.assertEqual(first_delivery, (frame,))
        self.assertEqual(duplicate_delivery, ())
        for response in (first_ack, duplicate_ack):
            ack = _flat_segments(response)[0]
            self.assertEqual((ack.cmd, ack.sn, ack.ts), (KCP_ACK, 0, 777))

    def test_fragmented_inbound_frame_reassembles_after_reordering(self):
        channel = BattleChannel(CLIENT_CONN, SERVER_CONN)
        frame = AppFrame(0, 3001, b"z" * 2300)
        encoded = encode_app_frame(frame)
        first, final = encoded[:1200], encoded[1200:]

        ack_final, no_frame = channel.receive(
            _incoming(_client_push(1, final, frg=0, ts=22)), 5,
        )
        ack_first, frames = channel.receive(
            _incoming(_client_push(0, first, frg=1, ts=21)), 6,
        )

        self.assertEqual(no_frame, ())
        self.assertEqual(frames, (frame,))
        self.assertEqual(channel.next_receive_sn, 2)
        self.assertEqual(_flat_segments(ack_final)[0].una, 0)
        self.assertEqual(_flat_segments(ack_first)[0].una, 2)

    def test_retransmission_backoff_and_ack_timestamp_validation(self):
        channel = BattleChannel(CLIENT_CONN, SERVER_CONN)
        original = _flat_segments(channel.send(AppFrame(0, 4001), 100))[0]

        channel.receive(_incoming(_client_ack(0, original.ts + 1)), 200)
        self.assertEqual(channel.in_flight_segments, 1)
        self.assertEqual(channel.tick(349), ())
        retry_packet = channel.tick(350)
        retry = _flat_segments(retry_packet)[0]
        self.assertEqual((retry.sn, retry.body, retry.frg), (original.sn, original.body, original.frg))
        self.assertEqual(retry.ts, 350)
        self.assertEqual(channel.in_flight_segments, 1)

        # The timestamp from any actually issued transmission remains valid.
        channel.receive(_incoming(_client_ack(original.sn, original.ts)), 351)
        self.assertEqual(channel.in_flight_segments, 0)
        self.assertEqual(channel.tick(2000), ())

    def test_future_una_does_not_ack_unsent_segments(self):
        channel = BattleChannel(CLIENT_CONN, SERVER_CONN)
        sent = (
            _flat_segments(channel.send(AppFrame(0, 5001), 0))
            + _flat_segments(channel.send(AppFrame(0, 5002), 0))
        )
        self.assertEqual(len(sent), 2)

        channel.receive(_incoming(_client_ack(sent[0].sn, sent[0].ts, una=3)), 1)
        self.assertEqual(channel.in_flight_segments, 1)
        retry = _flat_segments(channel.tick(250))
        self.assertEqual(len(retry), 1)
        self.assertEqual(retry[0].sn, sent[1].sn)

        channel.receive(_incoming(_client_ack(sent[1].sn, sent[1].ts, una=2)), 251)
        self.assertEqual(channel.in_flight_segments, 0)
        self.assertEqual(channel.tick(1000), ())

    def test_stale_ack_cannot_advance_una_after_its_segment_was_retired(self):
        channel = BattleChannel(CLIENT_CONN, SERVER_CONN)
        sent = (
            _flat_segments(channel.send(AppFrame(0, 5101), 0))
            + _flat_segments(channel.send(AppFrame(0, 5102), 0))
        )
        first_ack = _incoming(_client_ack(sent[0].sn, sent[0].ts, una=0))
        channel.receive(first_ack, 1)
        self.assertEqual(channel.in_flight_segments, 1)

        # A duplicate ACK for the retired SN is stale, including its UNA.
        channel.receive(_incoming(_client_ack(sent[0].sn, sent[0].ts, una=2)), 2)
        self.assertEqual(channel.in_flight_segments, 1)
        retry = _flat_segments(channel.tick(250))
        self.assertEqual(len(retry), 1)
        self.assertEqual(retry[0].sn, sent[1].sn)

    def test_send_window_and_peer_receive_window_are_bounded(self):
        channel = BattleChannel(CLIENT_CONN, SERVER_CONN)
        for opcode in range(MAX_IN_FLIGHT_SEGMENTS):
            channel.send(AppFrame(0, opcode), 0)
        self.assertEqual(channel.in_flight_segments, MAX_IN_FLIGHT_SEGMENTS)
        self.assertEqual(channel.next_send_sn, MAX_IN_FLIGHT_SEGMENTS)
        with self.assertRaises(BattleChannelError):
            channel.send(AppFrame(0, 9999), 0)

        wins = Segment(SERVER_CONN, KCP_WINS, 0, 1, 0, 0, MAX_IN_FLIGHT_SEGMENTS)
        channel.receive(_incoming(wins), 1)
        self.assertEqual(channel.in_flight_segments, 0)
        channel.send(AppFrame(0, 6001), 2)
        with self.assertRaises(BattleChannelError):
            channel.send(AppFrame(0, 6002), 2)
        channel.receive(_incoming(_client_ack(MAX_IN_FLIGHT_SEGMENTS, 2,
                                               una=MAX_IN_FLIGHT_SEGMENTS + 1)), 3)
        channel.send(AppFrame(0, 6002), 4)

    def test_wask_produces_bounded_wins_and_advertises_available_window(self):
        channel = BattleChannel(CLIENT_CONN, SERVER_CONN)
        response, delivered = channel.receive(
            _incoming(Segment(SERVER_CONN, KCP_WASK, 0, 32, 0, 0, 0)), 42,
        )

        self.assertEqual(delivered, ())
        self.assertEqual(len(response), 1)
        wins = _flat_segments(response)[0]
        self.assertEqual((response[0].local_conn, wins.conv, wins.cmd),
                         (SERVER_CONN, CLIENT_CONN, KCP_WINS))
        self.assertEqual((wins.wnd, wins.sn, wins.una), (56, 0, 0))
        self.assertEqual(wins.ts, 42)

    def test_wrong_connection_conv_and_malformed_control_are_rejected_atomically(self):
        channel = BattleChannel(CLIENT_CONN, SERVER_CONN)
        frame = AppFrame(0, 7001)
        valid_body = encode_app_frame(frame)
        invalid_packets = (
            _incoming(_client_push(0, valid_body), local_conn=SERVER_CONN),
            Packet(4, CLIENT_CONN, (Segment(SERVER_CONN + 1, KCP_PUSH, 0, 1, 1, 0, 0,
                                             valid_body),), conv=SERVER_CONN + 1),
            Packet(4, CLIENT_CONN,
                   (Segment(SERVER_CONN, KCP_PUSH, 0, 1, 1, 0, 0, valid_body),)),
            _incoming(Segment(SERVER_CONN, KCP_WASK, 1, 1, 1, 0, 0)),
        )
        for packet in invalid_packets:
            with self.subTest(packet=packet.local_conn):
                with self.assertRaises(BattleChannelError):
                    channel.receive(packet, 1)
                self.assertEqual(channel.next_receive_sn, 0)

    def test_malformed_later_message_rolls_back_all_pushes_in_one_packet(self):
        channel = BattleChannel(CLIENT_CONN, SERVER_CONN)
        valid = _client_push(0, encode_app_frame(AppFrame(0, 7101)))
        invalid = _client_push(1, b"\x00")
        packet = _incoming(valid, invalid)

        with self.assertRaises(BattleChannelError):
            channel.receive(packet, 1)
        self.assertEqual(channel.next_receive_sn, 0)

    def test_many_ack_controls_are_split_to_fit_the_1200_byte_mtu(self):
        channel = BattleChannel(CLIENT_CONN, SERVER_CONN)
        frames = tuple(AppFrame(0, 7200 + index) for index in range(50))
        segments = tuple(_client_push(index, encode_app_frame(frame), ts=100 + index)
                         for index, frame in enumerate(frames))

        responses, delivered = channel.receive(_incoming(*segments), 1)

        self.assertEqual(delivered, frames)
        self.assertEqual(sum(len(packet.segments) for packet in responses), 50)
        self.assertEqual(len(responses), 2)
        self.assertTrue(all(len(encode_packet(packet)) <= MAX_DATAGRAM_MTU_BYTES
                            for packet in responses))

    def test_receive_application_size_and_send_message_limits_are_enforced(self):
        channel = BattleChannel(CLIENT_CONN, SERVER_CONN)
        with self.assertRaises(BattleChannelError):
            channel.send(AppFrame(0, 8001, b"x" * MAX_APP_MESSAGE_BYTES), 0)

        too_large = b"x" * (MAX_APP_MESSAGE_BYTES + 1)
        first, final = too_large[:60000], too_large[60000:]
        _, partial = channel.receive(
            _incoming(_client_push(0, first, frg=1)), 1,
        )
        self.assertEqual(partial, ())
        with self.assertRaises(BattleChannelError):
            channel.receive(_incoming(_client_push(1, final, frg=0)), 2)
        self.assertEqual(channel.next_receive_sn, 1)

    def test_timeout_exhaustion_marks_channel_failed_after_ten_total_attempts(self):
        channel = BattleChannel(CLIENT_CONN, SERVER_CONN)
        initial = _flat_segments(channel.send(AppFrame(0, 9001), 0))[0]
        current_time = 250
        attempts = 1
        for retry_attempt in range(2, 11):
            packets = channel.tick(current_time)
            self.assertEqual(len(packets), 1)
            segment = _flat_segments(packets)[0]
            self.assertEqual(segment.sn, initial.sn)
            self.assertEqual(segment.ts, current_time)
            attempts += 1
            current_time += min(250 * (1 << (retry_attempt - 1)), 2000)
        self.assertEqual(attempts, 10)
        self.assertEqual(channel.tick(current_time), ())
        self.assertTrue(channel.failed)
        self.assertEqual(channel.in_flight_segments, 0)
        with self.assertRaises(BattleChannelError):
            channel.send(AppFrame(0, 9002), current_time)

    def test_monotonic_clock_and_explicit_close_are_terminal_and_bounded(self):
        channel = BattleChannel(CLIENT_CONN, SERVER_CONN, now_ms=10)
        channel.send(AppFrame(0, 10001), 11)
        with self.assertRaises(BattleChannelError):
            channel.tick(10)
        with self.assertRaises(BattleChannelError):
            channel.tick(True)

        channel.close()
        channel.close()
        self.assertTrue(channel.closed)
        self.assertFalse(channel.failed)
        self.assertEqual(channel.in_flight_segments, 0)
        self.assertEqual(channel.tick(11), ())
        with self.assertRaises(BattleChannelError):
            channel.send(AppFrame(0, 10002), 11)
        with self.assertRaises(BattleChannelError):
            channel.receive(_incoming(_client_push(0, encode_app_frame(AppFrame(0, 1)))), 11)

    def test_clock_deadline_overflow_is_rejected_without_partial_send(self):
        near_limit = (1 << 64) - 1 - 249
        channel = BattleChannel(CLIENT_CONN, SERVER_CONN, now_ms=near_limit)
        with self.assertRaises(BattleChannelError):
            channel.send(AppFrame(0, 11001), near_limit)
        self.assertEqual(channel.next_send_sn, 0)
        self.assertEqual(channel.in_flight_segments, 0)

        channel = BattleChannel(CLIENT_CONN, SERVER_CONN)
        channel.send(AppFrame(0, 11002), 0)
        with self.assertRaises(BattleChannelError):
            channel.tick((1 << 64) - 1)
        self.assertFalse(channel.failed)
        self.assertEqual(channel.in_flight_segments, 1)


if __name__ == "__main__":
    unittest.main()
