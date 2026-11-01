from __future__ import annotations

import hashlib
import struct
import unittest

from v5_server.network.battle_wire import (
    MAX_APP_BODY_BYTES,
    MAX_DATAGRAM_BYTES,
    MAX_REASSEMBLY_BYTES,
    MAX_SEGMENTS_PER_DATAGRAM,
    AppFrame,
    BoundedReassembler,
    Packet,
    ProtocolError,
    Segment,
    decode_app_frame,
    decode_packet,
    encode_app_frame,
    encode_packet,
)


def _wire_segment(*, conv=7, cmd=81, frg=0, wnd=32, ts=3, sn=4, una=0,
                  body=b""):
    return struct.pack("<IBBHIIII", conv, cmd, frg, wnd, ts, sn, una, len(body)) + body


def _wire_packet(*segments, local_conn=19):
    return b"\x04" + struct.pack("<I", local_conn) + b"".join(segments)


class BattleWireTests(unittest.TestCase):
    def test_repeated_conv_is_present_in_every_segment_header(self):
        first = Segment(0x12345678, 81, 1, 256, 11, 0xFFFFFFFF, 5, b"left")
        second = Segment(0x12345678, 81, 0, 256, 12, 0, 5, b"right")
        packet = Packet(4, 0xAABBCCDD, (first, second))

        encoded = encode_packet(packet)
        self.assertEqual(len(encoded), 5 + 2 * 24 + len(b"leftright"))
        self.assertEqual(struct.unpack_from("<I", encoded, 5)[0], first.conv)
        self.assertEqual(struct.unpack_from("<I", encoded, 5 + 24 + len(first.body))[0], second.conv)
        self.assertEqual(decode_packet(encoded), Packet(4, packet.local_conn, (first, second), first.conv))
        self.assertEqual(encoded, _wire_packet(
            _wire_segment(conv=first.conv, frg=1, wnd=256, sn=0xFFFFFFFF, ts=11, una=5, body=b"left"),
            _wire_segment(conv=second.conv, frg=0, wnd=256, sn=0, ts=12, una=5, body=b"right"),
            local_conn=packet.local_conn,
        ))

    def test_fixed_handshake_packet_roundtrips_and_rejects_tails(self):
        for packet_type in (1, 2, 3, 5):
            with self.subTest(packet_type=packet_type):
                packet = Packet(packet_type, 0xFFFFFFFF, conv=0x80000000)
                encoded = encode_packet(packet)
                self.assertEqual(len(encoded), 9)
                self.assertEqual(decode_packet(encoded), packet)
                with self.assertRaises(ProtocolError):
                    decode_packet(encoded + b"\x00")
                with self.assertRaises(ProtocolError):
                    decode_packet(encoded[:-1])

    def test_packet_decoder_rejects_truncation_tail_bad_length_and_conv_mismatch(self):
        valid = _wire_packet(_wire_segment(body=b"ok"))
        malformed = (
            b"",
            b"\x06" + b"\x00" * 8,
            b"\x04" + struct.pack("<I", 1) + b"\x00" * 23,
            valid + b"\xAA",
            b"\x04" + struct.pack("<I", 1) + struct.pack("<IBBHIIII", 7, 81, 0, 0, 0, 0, 0, 2) + b"x",
            _wire_packet(
                _wire_segment(conv=7, sn=0, body=b"a"),
                _wire_segment(conv=8, sn=1, body=b"b"),
            ),
            _wire_packet(_wire_segment(cmd=82, body=b"payload")),
            _wire_packet(_wire_segment(frg=128)),
            b"\x04" + struct.pack("<I", 1) + struct.pack("<IBBHIIII", 7, 81, 0, 0, 0, 0, 0, 0xFFFFFFFF),
        )
        for raw in malformed:
            with self.subTest(length=len(raw)):
                with self.assertRaises(ProtocolError):
                    decode_packet(raw)

    def test_packet_encoder_enforces_counts_sizes_and_uint_types(self):
        too_many = tuple(Segment(7, 81, 0, 1, 0, index, 0) for index in range(MAX_SEGMENTS_PER_DATAGRAM + 1))
        cases = (
            Packet(4, 1, too_many),
            Packet(4, True, (Segment(7, 81, 0, 1, 0, 0, 0),)),
            Packet(4, 1, (Segment(7, 81, 0, 1, 0, False, 0),)),
            Packet(1, 1, conv=True),
            Packet(9, 1, conv=1),
            Packet(4, 1, (Segment(7, 82, 0, 1, 0, 0, 0, b"x"),)),
        )
        for packet in cases:
            with self.subTest(packet=packet.packet_type):
                with self.assertRaises(ProtocolError):
                    encode_packet(packet)

        oversized_body = b"x" * (MAX_DATAGRAM_BYTES - 5 - 24 + 1)
        with self.assertRaises(ProtocolError):
            encode_packet(Packet(4, 1, (Segment(7, 81, 0, 1, 0, 0, 0, oversized_body),)))
        with self.assertRaises(ProtocolError):
            decode_packet(b"\x00" * (MAX_DATAGRAM_BYTES + 1))

    def test_application_frame_roundtrips_flags_and_opaque_bodies(self):
        frames = (
            AppFrame(0, 125, b"body"),
            AppFrame(1, 132, b"report", 0xFFFFFFFF),
            AppFrame(2, 135, b"ack", 17),
        )
        for frame in frames:
            with self.subTest(flag=frame.flag):
                self.assertEqual(decode_app_frame(encode_app_frame(frame)), frame)

        malformed = (b"", b"\x00\x01", b"\x01\x01\x00", b"\x03\x00\x00")
        for raw in malformed:
            with self.subTest(raw=raw):
                with self.assertRaises(ProtocolError):
                    decode_app_frame(raw)
        with self.assertRaises(ProtocolError):
            decode_app_frame(b"\x00\x01\x00" + b"x" * (MAX_APP_BODY_BYTES + 1))
        for frame in (
            AppFrame(True, 1),
            AppFrame(0, 0x10000),
            AppFrame(0, 1, rpc_id=1),
            AppFrame(1, 1, rpc_id=True),
        ):
            with self.subTest(frame=frame.flag):
                with self.assertRaises(ProtocolError):
                    encode_app_frame(frame)
        with self.assertRaises(ProtocolError):
            AppFrame(1, 1, b"x" * (MAX_APP_BODY_BYTES + 1), 1)

    def test_reassembly_handles_wraparound_duplicates_and_conflicts(self):
        reassembler = BoundedReassembler(0xFFFFFFFF, conv=9)
        first = Segment(9, 81, 1, 32, 1, 0xFFFFFFFF, 0, b"A")
        final = Segment(9, 81, 0, 32, 2, 0, 0, b"B")
        self.assertEqual(reassembler.feed(first), ())
        self.assertEqual(reassembler.feed(first), ())
        self.assertEqual(reassembler.feed(final), (b"AB",))
        self.assertEqual(reassembler.feed(first), ())
        with self.assertRaises(ProtocolError):
            reassembler.feed(Segment(9, 81, 1, 32, 1, 0xFFFFFFFF, 0, b"X"))
        self.assertEqual(reassembler.next_sn, 1)
        self.assertEqual(reassembler.buffered_segments, 0)

    def test_reassembly_buffers_gaps_and_drains_in_sequence(self):
        reassembler = BoundedReassembler(10, conv=3)
        later = Segment(3, 81, 0, 32, 2, 11, 0, b"B")
        self.assertEqual(reassembler.feed(later), ())
        self.assertEqual(reassembler.buffered_segments, 1)
        self.assertEqual(reassembler.feed(Segment(3, 81, 0, 32, 1, 10, 0, b"A")), (b"A", b"B"))
        self.assertEqual(reassembler.feed(later), ())
        self.assertEqual(reassembler.next_sn, 12)

    def test_reassembly_gap_fragment_order_and_expire_are_atomic(self):
        reassembler = BoundedReassembler(20, conv=5)
        pending = Segment(5, 81, 0, 32, 1, 21, 0, b"tail")
        self.assertEqual(reassembler.feed(pending), ())
        with self.assertRaises(ProtocolError):
            reassembler.feed(Segment(5, 81, 2, 32, 0, 20, 0, b"head"))
        self.assertEqual(reassembler.next_sn, 20)
        self.assertEqual(reassembler.buffered_segments, 1)
        self.assertEqual(reassembler.buffered_bytes, 4)

        self.assertEqual(reassembler.expire(), 1)
        self.assertEqual(reassembler.next_sn, 20)
        self.assertEqual(reassembler.buffered_segments, 0)
        self.assertEqual(reassembler.feed(Segment(5, 81, 0, 32, 3, 20, 0, b"new")), (b"new",))

    def test_reassembly_rejects_conflicting_pending_duplicates_gaps_and_oversize(self):
        reassembler = BoundedReassembler(100, conv=1)
        pending = Segment(1, 81, 0, 1, 0, 101, 0, b"same")
        self.assertEqual(reassembler.feed(pending), ())
        self.assertEqual(reassembler.feed(pending), ())
        with self.assertRaises(ProtocolError):
            reassembler.feed(Segment(1, 81, 0, 1, 0, 101, 0, b"other"))
        with self.assertRaises(ProtocolError):
            reassembler.feed(Segment(1, 81, 0, 1, 0, 100 + MAX_SEGMENTS_PER_DATAGRAM, 0, b"far"))

        large = BoundedReassembler(0, conv=2)
        chunk = b"z" * 65_507
        for sn in range(1, 17):
            large.feed(Segment(2, 81, 0, 1, 0, sn, 0, chunk))
        self.assertLessEqual(large.buffered_bytes, MAX_REASSEMBLY_BYTES)
        with self.assertRaises(ProtocolError):
            large.feed(Segment(2, 81, 0, 1, 0, 17, 0, b"z" * 500))
        self.assertEqual(large.buffered_segments, 16)

    def test_completed_large_message_clears_buffer_and_recent_keeps_only_digests(self):
        reassembler = BoundedReassembler(700, conv=12)
        chunk_size = 65_000
        result = ()
        for index in range(16):
            body = bytes((index,)) * chunk_size
            segment = Segment(12, 81, 15 - index, 32, index, 700 + index, 0, body)
            result = reassembler.feed(segment)
            if index < 15:
                self.assertEqual(result, ())

        expected = b"".join(bytes((index,)) * chunk_size for index in range(16))
        self.assertEqual(result, (expected,))
        self.assertEqual(reassembler.buffered_segments, 0)
        self.assertEqual(reassembler.buffered_bytes, 0)
        self.assertEqual(len(reassembler._recent), 16)
        for index in range(16):
            body = bytes((index,)) * chunk_size
            signature = reassembler._recent[700 + index]
            self.assertEqual(
                signature,
                (12, 81, 15 - index, chunk_size, hashlib.sha256(body).digest()),
            )
            self.assertNotIn(body, signature)
            self.assertTrue(all(not isinstance(value, bytes) or len(value) <= 32
                                for value in signature))


if __name__ == "__main__":
    unittest.main()
