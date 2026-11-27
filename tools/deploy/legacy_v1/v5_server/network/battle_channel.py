"""Bounded one-peer reliable transport over the observed battle KCP profile.

The caller owns peer authentication, address/session selection, sockets, and
lifecycle. This small channel provides ordered delivery, ACK/UNA handling, and
bounded timeout retransmission; it is not a full KCP congestion-control
implementation.

Window fields count KCP segments. This endpoint advertises the free portion of
its 128-segment receive buffer. It caps the peer-advertised send window at 128
and also limits the cumulative unacknowledged sequence span to 128. Outgoing
datagrams fit a 1200-byte MTU: five outer-header bytes, one 24-byte KCP header,
and at most 1171 application-frame bytes per PUSH.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .battle_wire import (
    AppFrame,
    BoundedReassembler,
    KCP_PUSH,
    MAX_REASSEMBLY_SEGMENTS,
    Packet,
    ProtocolError,
    Segment,
    decode_app_frame,
    encode_app_frame,
    encode_packet,
)


KCP_ACK = 82
KCP_WASK = 83
KCP_WINS = 84
UINT32_MAX = 0xFFFF_FFFF
UINT32_HALF = 0x8000_0000
UINT64_MAX = 0xFFFF_FFFF_FFFF_FFFF
MAX_IN_FLIGHT_SEGMENTS = MAX_REASSEMBLY_SEGMENTS
MAX_APP_MESSAGE_BYTES = 64 * 1024
MAX_DATAGRAM_MTU_BYTES = 1200
OUTER_PACKET_HEADER_BYTES = 5
KCP_SEGMENT_HEADER_BYTES = 24
MAX_SEGMENTS_PER_MTU_PACKET = (MAX_DATAGRAM_MTU_BYTES - OUTER_PACKET_HEADER_BYTES) // KCP_SEGMENT_HEADER_BYTES
MAX_SEGMENT_PAYLOAD_BYTES = (
    MAX_DATAGRAM_MTU_BYTES - OUTER_PACKET_HEADER_BYTES - KCP_SEGMENT_HEADER_BYTES
)
INITIAL_RETRY_MS = 250
MAX_RETRY_MS = 2000
MAX_SEND_ATTEMPTS = 10


class BattleChannelError(ValueError):
    """Invalid peer packet, clock, application frame, or channel operation."""


@dataclass
class _PendingSend:
    absolute_sn: int
    segment: Segment
    attempts: int
    next_deadline_ms: int
    issued_timestamps: set[int] = field(default_factory=set)


class BattleChannel:
    """Reliable ordered channel for one caller-authenticated peer pair.

    Outbound packets use ``local_conn=server_conn`` and ``conv=client_conn``.
    Incoming packets must use ``local_conn=client_conn`` and
    ``conv=server_conn``. PUSH receive and send sequence numbers both start at
    zero. Invalid input is rejected before any state from that input packet is
    committed.
    """

    def __init__(self, client_conn: int, server_conn: int, now_ms: int = 0):
        self.client_conn = self._uint(client_conn, "client_conn", UINT32_MAX)
        self._server_conn = self._uint(server_conn, "server_conn", UINT32_MAX)
        self._last_now_ms = self._clock_value(now_ms)
        self._reassembler = BoundedReassembler(0, conv=self.server_conn)
        self._send_next_abs = 0
        self._send_una_abs = 0
        self._pending: dict[int, _PendingSend] = {}
        self._peer_window = MAX_IN_FLIGHT_SEGMENTS
        self._failed = False
        self._closed = False

    @staticmethod
    def _uint(value: object, name: str, maximum: int) -> int:
        if type(value) is not int or not 0 <= value <= maximum:
            raise BattleChannelError(f"{name} must be an unsigned integer in range")
        return value

    @staticmethod
    def _clock_value(now_ms: object) -> int:
        if type(now_ms) is not int or not 0 <= now_ms <= UINT64_MAX:
            raise BattleChannelError("now_ms must be a uint64 monotonic integer")
        return now_ms

    def _advance_clock(self, now_ms: object) -> int:
        value = self._clock_value(now_ms)
        if value < self._last_now_ms:
            raise BattleChannelError("now_ms moved backwards")
        self._last_now_ms = value
        return value

    def _ensure_usable(self) -> None:
        if self._closed:
            raise BattleChannelError("channel is closed")
        if self._failed:
            raise BattleChannelError("channel has failed")

    @property
    def failed(self) -> bool:
        """Whether retry exhaustion made this channel unusable."""
        return self._failed

    @property
    def server_conn(self) -> int:
        """Outer connection value needed by the caller-owned peer mapping."""
        return self._server_conn

    @property
    def closed(self) -> bool:
        """Whether the caller explicitly closed this channel."""
        return self._closed

    @property
    def in_flight_segments(self) -> int:
        """Current number of sent segments awaiting an exact or cumulative ACK."""
        return len(self._pending)

    @property
    def next_send_sn(self) -> int:
        """Next 32-bit server PUSH sequence number."""
        return self._send_next_abs & UINT32_MAX

    @property
    def next_receive_sn(self) -> int:
        """Next in-order client PUSH sequence number expected by the reassembler."""
        return self._reassembler.next_sn

    def close(self) -> None:
        """Discard all buffers and make this channel terminal."""
        if self._closed:
            return
        self._pending.clear()
        self._reassembler.reset(self._reassembler.next_sn, conv=self.server_conn)
        self._closed = True

    def _receive_window(self, reassembler: BoundedReassembler | None = None) -> int:
        current = self._reassembler if reassembler is None else reassembler
        free_segments = max(0, MAX_IN_FLIGHT_SEGMENTS - current.buffered_segments)
        free_bytes = max(0, MAX_APP_MESSAGE_BYTES - current.buffered_bytes)
        free_by_bytes = (free_bytes + MAX_SEGMENT_PAYLOAD_BYTES - 1) // MAX_SEGMENT_PAYLOAD_BYTES
        return min(free_segments, free_by_bytes)

    def _outbound_packet(self, segment: Segment) -> Packet:
        return Packet(4, self.server_conn, (segment,), conv=self.client_conn)

    def _control_packets(self, segments: list[Segment]) -> tuple[Packet, ...]:
        packets = []
        for start in range(0, len(segments), MAX_SEGMENTS_PER_MTU_PACKET):
            chunk = tuple(segments[start:start + MAX_SEGMENTS_PER_MTU_PACKET])
            packets.append(Packet(4, self.server_conn, chunk, conv=self.client_conn))
        return tuple(packets)

    def _peer_packet_segments(self, packet: Packet) -> tuple[Segment, ...]:
        if not isinstance(packet, Packet):
            raise BattleChannelError("packet must be a Packet")
        if packet.packet_type != 4 or packet.local_conn != self.client_conn:
            raise BattleChannelError("packet does not belong to this client connection")
        if packet.conv != self.server_conn:
            raise BattleChannelError("packet conv does not belong to this server connection")
        try:
            encode_packet(packet)
        except ProtocolError as exc:
            raise BattleChannelError("invalid KCP packet") from exc
        if not packet.segments:
            raise BattleChannelError("KCP packet has no segments")
        for segment in packet.segments:
            if segment.conv != self.server_conn:
                raise BattleChannelError("packet conv does not belong to this server connection")
            if segment.cmd in (KCP_ACK, KCP_WASK, KCP_WINS) and segment.frg != 0:
                raise BattleChannelError("KCP control segment has a fragment count")
        return packet.segments

    def _find_pending(self, sequence: int) -> _PendingSend | None:
        for absolute_sn, pending in self._pending.items():
            if (absolute_sn & UINT32_MAX) == sequence:
                return pending
        return None

    def _apply_exact_ack(self, sequence: int, timestamp: int) -> bool:
        pending = self._find_pending(sequence)
        if pending is not None and timestamp in pending.issued_timestamps:
            self._pending.pop(pending.absolute_sn, None)
            return True
        return False

    def _apply_una(self, una: int) -> None:
        distance = (una - (self._send_una_abs & UINT32_MAX)) & UINT32_MAX
        if distance == 0 or distance >= UINT32_HALF:
            return
        sent_span = self._send_next_abs - self._send_una_abs
        if distance > sent_span:
            return
        new_una_abs = self._send_una_abs + distance
        for absolute_sn in tuple(self._pending):
            if absolute_sn < new_una_abs:
                self._pending.pop(absolute_sn, None)
        self._send_una_abs = new_una_abs

    def receive(self, packet: Packet, now_ms: int) -> tuple[tuple[Packet, ...], tuple[AppFrame, ...]]:
        """Process one peer packet and return ACK/control packets and new frames."""
        now = self._advance_clock(now_ms)
        self._ensure_usable()
        segments = self._peer_packet_segments(packet)
        candidate = self._reassembler._copy()
        peer_window = self._peer_window
        controls: list[Segment] = []
        completed_frames: list[AppFrame] = []
        acknowledgements: list[tuple[int, int, int, int]] = []
        now32 = now & UINT32_MAX

        try:
            for segment in segments:
                peer_window = min(segment.wnd, MAX_IN_FLIGHT_SEGMENTS)
                acknowledgements.append((segment.cmd, segment.sn, segment.ts, segment.una))
                if segment.cmd == KCP_PUSH:
                    completed = candidate.feed(segment)
                    if candidate.buffered_bytes > MAX_APP_MESSAGE_BYTES:
                        raise BattleChannelError("receive application buffer exceeds 64 KiB")
                    for message in completed:
                        if len(message) > MAX_APP_MESSAGE_BYTES:
                            raise BattleChannelError("received application message exceeds 64 KiB")
                        try:
                            completed_frames.append(decode_app_frame(message))
                        except ProtocolError as exc:
                            raise BattleChannelError("reassembled application frame is invalid") from exc
                    controls.append(Segment(
                        conv=self.client_conn,
                        cmd=KCP_ACK,
                        frg=0,
                        wnd=self._receive_window(candidate),
                        ts=segment.ts,
                        sn=segment.sn,
                        una=candidate.next_sn,
                    ))
                elif segment.cmd == KCP_WASK:
                    controls.append(Segment(
                        conv=self.client_conn,
                        cmd=KCP_WINS,
                        frg=0,
                        wnd=self._receive_window(candidate),
                        ts=now32,
                        sn=0,
                        una=candidate.next_sn,
                    ))
                elif segment.cmd in (KCP_ACK, KCP_WINS):
                    pass
                else:
                    raise BattleChannelError("unsupported KCP command")
        except ProtocolError as exc:
            raise BattleChannelError("invalid peer KCP sequence or fragment") from exc

        self._reassembler = candidate
        self._peer_window = peer_window
        for command, sequence, timestamp, una in acknowledgements:
            if command == KCP_ACK:
                if self._apply_exact_ack(sequence, timestamp):
                    self._apply_una(una)
            else:
                self._apply_una(una)

        responses = self._control_packets(controls)
        return responses, tuple(completed_frames)

    def _send_window_available(self, count: int) -> bool:
        peer_limit = min(MAX_IN_FLIGHT_SEGMENTS, self._peer_window)
        sent_span = self._send_next_abs - self._send_una_abs
        return (
            len(self._pending) + count <= MAX_IN_FLIGHT_SEGMENTS
            and len(self._pending) + count <= peer_limit
            and sent_span + count <= MAX_IN_FLIGHT_SEGMENTS
        )

    def send(self, frame: AppFrame, now_ms: int) -> tuple[Packet, ...]:
        """Queue one frame only when its complete fragment set fits the window."""
        now = self._advance_clock(now_ms)
        self._ensure_usable()
        try:
            message = encode_app_frame(frame)
        except ProtocolError as exc:
            raise BattleChannelError("invalid application frame") from exc
        if len(message) > MAX_APP_MESSAGE_BYTES:
            raise BattleChannelError("application message exceeds 64 KiB")
        chunk_count = (len(message) + MAX_SEGMENT_PAYLOAD_BYTES - 1) // MAX_SEGMENT_PAYLOAD_BYTES
        if chunk_count < 1 or chunk_count > MAX_IN_FLIGHT_SEGMENTS:
            raise BattleChannelError("application fragment count exceeds send window")
        if not self._send_window_available(chunk_count):
            raise BattleChannelError("send window is full")
        if now > UINT64_MAX - INITIAL_RETRY_MS:
            raise BattleChannelError("send retry deadline exceeds clock bounds")

        packets: list[Packet] = []
        now32 = now & UINT32_MAX
        for index in range(chunk_count):
            start = index * MAX_SEGMENT_PAYLOAD_BYTES
            payload = message[start:start + MAX_SEGMENT_PAYLOAD_BYTES]
            absolute_sn = self._send_next_abs
            sequence = absolute_sn & UINT32_MAX
            remaining_fragments = chunk_count - index - 1
            segment = Segment(
                conv=self.client_conn,
                cmd=KCP_PUSH,
                frg=remaining_fragments,
                wnd=self._receive_window(),
                ts=now32,
                sn=sequence,
                una=self._reassembler.next_sn,
                body=payload,
            )
            self._pending[absolute_sn] = _PendingSend(
                absolute_sn=absolute_sn,
                segment=segment,
                attempts=1,
                next_deadline_ms=now + INITIAL_RETRY_MS,
                issued_timestamps={now32},
            )
            packets.append(self._outbound_packet(segment))
            self._send_next_abs += 1
        return tuple(packets)

    def tick(self, now_ms: int) -> tuple[Packet, ...]:
        """Retransmit due segments with bounded exponential backoff."""
        now = self._advance_clock(now_ms)
        if self._closed or self._failed:
            return ()
        due = [pending for pending in self._pending.values()
               if now >= pending.next_deadline_ms]
        if not due:
            return ()
        if any(pending.attempts >= MAX_SEND_ATTEMPTS for pending in due):
            self._failed = True
            self._pending.clear()
            return ()

        retry_schedules = [
            (pending, min(INITIAL_RETRY_MS * (1 << pending.attempts), MAX_RETRY_MS))
            for pending in due
        ]
        if any(now > UINT64_MAX - interval for _pending, interval in retry_schedules):
            raise BattleChannelError("retry deadline exceeds clock bounds")

        packets: list[Packet] = []
        now32 = now & UINT32_MAX
        for pending, retry_interval in sorted(retry_schedules,
                                              key=lambda value: value[0].absolute_sn):
            pending.attempts += 1
            pending.segment = Segment(
                conv=pending.segment.conv,
                cmd=pending.segment.cmd,
                frg=pending.segment.frg,
                wnd=self._receive_window(),
                ts=now32,
                sn=pending.segment.sn,
                una=self._reassembler.next_sn,
                body=pending.segment.body,
            )
            pending.issued_timestamps.add(now32)
            pending.next_deadline_ms = now + retry_interval
            packets.append(self._outbound_packet(pending.segment))
        return tuple(packets)


__all__ = (
    "BattleChannel",
    "BattleChannelError",
    "INITIAL_RETRY_MS",
    "KCP_ACK",
    "KCP_WASK",
    "KCP_WINS",
    "MAX_APP_MESSAGE_BYTES",
    "MAX_DATAGRAM_MTU_BYTES",
    "MAX_IN_FLIGHT_SEGMENTS",
    "MAX_SEGMENTS_PER_MTU_PACKET",
    "MAX_RETRY_MS",
    "MAX_SEGMENT_PAYLOAD_BYTES",
    "MAX_SEND_ATTEMPTS",
)
