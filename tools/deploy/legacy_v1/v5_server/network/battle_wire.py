"""Bounded, pure codecs for the observed battle UDP/KCP wire envelope.

This module parses transport framing only. It does not open sockets, decode
protobuf bodies, or assign meaning to application fields.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
import hashlib
import struct


MAX_DATAGRAM_BYTES = 65_507
MAX_SEGMENTS_PER_DATAGRAM = 128
MAX_APP_BODY_BYTES = 1024 * 1024
MAX_REASSEMBLY_SEGMENTS = 128
MAX_REASSEMBLY_BYTES = 1024 * 1024
KCP_COMMANDS = frozenset((81, 82, 83, 84))
KCP_PUSH = 81
_HANDSHAKE_TYPES = frozenset((1, 2, 3, 5))
_UINT32_MAX = 0xFFFF_FFFF
_UINT32_HALF = 0x8000_0000
_KCP_HEADER = struct.Struct("<IBBHIIII")
_OUTER_CONN = struct.Struct("<I")
_HANDSHAKE_FIELDS = struct.Struct("<II")


class ProtocolError(ValueError):
    """Malformed, unsupported, or over-limit battle wire data."""


def _uint(value: object, name: str, maximum: int) -> int:
    if type(value) is not int:
        raise ProtocolError(f"{name} must be an integer")
    if not 0 <= value <= maximum:
        raise ProtocolError(f"{name} is out of range")
    return value


def _bytes(value: object, name: str, maximum: int) -> bytes:
    try:
        view = memoryview(value)
    except (TypeError, ValueError) as exc:
        raise ProtocolError(f"{name} must be bytes-like") from exc
    try:
        if not view.c_contiguous:
            raise ProtocolError(f"{name} must be contiguous")
        if view.nbytes > maximum:
            raise ProtocolError(f"{name} exceeds the size limit")
        try:
            cast = view.cast("B")
        except (TypeError, ValueError) as exc:
            raise ProtocolError(f"{name} must be a byte buffer") from exc
        try:
            return cast.tobytes()
        finally:
            cast.release()
    finally:
        view.release()


@dataclass(frozen=True)
class Segment:
    """One complete 24-byte-header KCP segment."""

    conv: int
    cmd: int
    frg: int
    wnd: int
    ts: int
    sn: int
    una: int
    body: bytes = b""

    def __post_init__(self) -> None:
        object.__setattr__(self, "body", _bytes(self.body, "segment body", MAX_DATAGRAM_BYTES))


@dataclass(frozen=True)
class Packet:
    """One outer packet; type 4 carries segments, other supported types a conv."""

    packet_type: int
    local_conn: int
    segments: tuple[Segment, ...] = ()
    conv: int | None = None

    def __post_init__(self) -> None:
        try:
            segments = tuple(self.segments)
        except TypeError as exc:
            raise ProtocolError("segments must be a sequence") from exc
        object.__setattr__(self, "segments", segments)


@dataclass(frozen=True)
class AppFrame:
    """One reassembled application envelope with an opaque body."""

    flag: int
    opcode: int
    body: bytes = b""
    rpc_id: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "body", _bytes(self.body, "application body", MAX_APP_BODY_BYTES))


def _validated_segment(segment: object) -> tuple[int, int, int, int, int, int, int, bytes]:
    if not isinstance(segment, Segment):
        raise ProtocolError("packet segment must be a Segment")
    conv = _uint(segment.conv, "conv", _UINT32_MAX)
    cmd = _uint(segment.cmd, "cmd", 0xFF)
    frg = _uint(segment.frg, "frg", 0xFF)
    wnd = _uint(segment.wnd, "wnd", 0xFFFF)
    ts = _uint(segment.ts, "ts", _UINT32_MAX)
    sn = _uint(segment.sn, "sn", _UINT32_MAX)
    una = _uint(segment.una, "una", _UINT32_MAX)
    body = _bytes(segment.body, "segment body", MAX_DATAGRAM_BYTES)
    if cmd not in KCP_COMMANDS:
        raise ProtocolError("unsupported KCP command")
    if frg > 127:
        raise ProtocolError("fragment count exceeds 127")
    if cmd != KCP_PUSH and body:
        raise ProtocolError("control command cannot carry a payload")
    return conv, cmd, frg, wnd, ts, sn, una, body


def decode_packet(payload: object) -> Packet:
    """Decode one exact UDP payload using the current repeated-conv profile."""
    raw = _bytes(payload, "datagram", MAX_DATAGRAM_BYTES)
    if not raw:
        raise ProtocolError("empty datagram")
    packet_type = raw[0]
    if packet_type in _HANDSHAKE_TYPES:
        if len(raw) != 9:
            raise ProtocolError("handshake packet must be exactly 9 bytes")
        local_conn, conv = _HANDSHAKE_FIELDS.unpack_from(raw, 1)
        return Packet(packet_type, local_conn, (), conv)
    if packet_type != 4:
        raise ProtocolError("unsupported outer packet type")
    if len(raw) < 5 + _KCP_HEADER.size:
        raise ProtocolError("type 4 packet has no complete KCP segment")

    local_conn = _OUTER_CONN.unpack_from(raw, 1)[0]
    segments: list[Segment] = []
    pos = 5
    common_conv: int | None = None
    while pos < len(raw):
        remaining = len(raw) - pos
        if remaining < _KCP_HEADER.size:
            raise ProtocolError("truncated KCP header or unconsumed datagram tail")
        conv, cmd, frg, wnd, ts, sn, una, length = _KCP_HEADER.unpack_from(raw, pos)
        if length > remaining - _KCP_HEADER.size:
            raise ProtocolError("KCP body length exceeds datagram")
        if len(segments) >= MAX_SEGMENTS_PER_DATAGRAM:
            raise ProtocolError("too many KCP segments in datagram")
        end = pos + _KCP_HEADER.size + length
        segment = Segment(
            conv=conv,
            cmd=cmd,
            frg=frg,
            wnd=wnd,
            ts=ts,
            sn=sn,
            una=una,
            body=raw[pos + _KCP_HEADER.size:end],
        )
        _validated_segment(segment)
        if common_conv is None:
            common_conv = conv
        elif conv != common_conv:
            raise ProtocolError("KCP segments in one packet have different conv values")
        segments.append(segment)
        pos = end

    if not segments or pos != len(raw):
        raise ProtocolError("type 4 packet was not consumed exactly")
    return Packet(4, local_conn, tuple(segments), common_conv)


def encode_packet(packet: Packet) -> bytes:
    """Encode one bounded outer packet, validating every field and segment."""
    if not isinstance(packet, Packet):
        raise ProtocolError("packet must be a Packet")
    packet_type = _uint(packet.packet_type, "packet type", 0xFF)
    local_conn = _uint(packet.local_conn, "local_conn", _UINT32_MAX)
    if packet_type in _HANDSHAKE_TYPES:
        if packet.segments:
            raise ProtocolError("handshake packet cannot contain KCP segments")
        conv = _uint(packet.conv, "conv", _UINT32_MAX)
        return bytes((packet_type,)) + _HANDSHAKE_FIELDS.pack(local_conn, conv)
    if packet_type != 4:
        raise ProtocolError("unsupported outer packet type")
    if not packet.segments:
        raise ProtocolError("type 4 packet requires at least one KCP segment")
    if len(packet.segments) > MAX_SEGMENTS_PER_DATAGRAM:
        raise ProtocolError("too many KCP segments in datagram")

    common_conv = None
    output = bytearray((4,))
    output.extend(_OUTER_CONN.pack(local_conn))
    for segment in packet.segments:
        conv, cmd, frg, wnd, ts, sn, una, body = _validated_segment(segment)
        if common_conv is None:
            common_conv = conv
        elif conv != common_conv:
            raise ProtocolError("KCP segments in one packet have different conv values")
        if packet.conv is not None and _uint(packet.conv, "conv", _UINT32_MAX) != conv:
            raise ProtocolError("packet conv does not match its KCP segments")
        output.extend(_KCP_HEADER.pack(conv, cmd, frg, wnd, ts, sn, una, len(body)))
        output.extend(body)
        if len(output) > MAX_DATAGRAM_BYTES:
            raise ProtocolError("datagram exceeds 65507 bytes")
    return bytes(output)


def decode_app_frame(data: object) -> AppFrame:
    """Decode one complete application frame; the payload remains opaque."""
    raw = _bytes(data, "application frame", MAX_APP_BODY_BYTES + 7)
    if len(raw) < 3:
        raise ProtocolError("application frame header is truncated")
    flag = raw[0]
    if flag not in (0, 1, 2):
        raise ProtocolError("unsupported application flag")
    opcode = struct.unpack_from("<H", raw, 1)[0]
    if flag in (1, 2):
        if len(raw) < 7:
            raise ProtocolError("application RPC header is truncated")
        rpc_id = struct.unpack_from("<I", raw, 3)[0]
        body = raw[7:]
    else:
        rpc_id = None
        body = raw[3:]
    if len(body) > MAX_APP_BODY_BYTES:
        raise ProtocolError("application body exceeds 1 MiB")
    return AppFrame(flag, opcode, body, rpc_id)


def encode_app_frame(frame: AppFrame) -> bytes:
    """Encode one bounded application frame without interpreting its body."""
    if not isinstance(frame, AppFrame):
        raise ProtocolError("frame must be an AppFrame")
    flag = _uint(frame.flag, "application flag", 0xFF)
    if flag not in (0, 1, 2):
        raise ProtocolError("unsupported application flag")
    opcode = _uint(frame.opcode, "opcode", 0xFFFF)
    body = _bytes(frame.body, "application body", MAX_APP_BODY_BYTES)
    output = bytearray((flag,))
    output.extend(struct.pack("<H", opcode))
    if flag in (1, 2):
        rpc_id = _uint(frame.rpc_id, "rpc_id", _UINT32_MAX)
        output.extend(struct.pack("<I", rpc_id))
    elif frame.rpc_id is not None:
        raise ProtocolError("flag 0 cannot carry rpc_id")
    output.extend(body)
    return bytes(output)


def _segment_signature(segment: Segment) -> tuple[int, int, int, bytes]:
    return segment.conv, segment.cmd, segment.frg, segment.body


def _recent_signature(segment: Segment) -> tuple[int, int, int, int, bytes]:
    body = segment.body
    return (segment.conv, segment.cmd, segment.frg, len(body), hashlib.sha256(body).digest())


class BoundedReassembler:
    """Deterministically reassemble push fragments for one caller-owned session.

    Reordering is bounded by the 128-segment receive window. No wall clock is
    read: callers explicitly invoke :meth:`expire` or :meth:`reset` when they
    abandon a partial stream.
    """

    def __init__(self, start_sn: int, *, conv: int | None = None):
        self._start(start_sn, conv)

    def _start(self, start_sn: int, conv: int | None) -> None:
        self._next_sn = _uint(start_sn, "start_sn", _UINT32_MAX)
        self._conv = None if conv is None else _uint(conv, "conv", _UINT32_MAX)
        self._pending: dict[int, Segment] = {}
        self._recent: OrderedDict[int, tuple[int, int, int, int, bytes]] = OrderedDict()
        self._parts: list[bytes] = []
        self._message_bytes = 0
        self._message_start_sn: int | None = None
        self._next_fragment: int | None = None
        self._buffered_bytes = 0

    @property
    def next_sn(self) -> int:
        return self._next_sn

    @property
    def buffered_segments(self) -> int:
        return len(self._pending) + len(self._parts)

    @property
    def buffered_bytes(self) -> int:
        return self._buffered_bytes

    def reset(self, start_sn: int, *, conv: int | None = None) -> None:
        """Discard all buffered/replay state and start at an explicit sequence."""
        self._start(start_sn, conv)

    def expire(self) -> int:
        """Discard partial messages and gaps; return the dropped segment count.

        If a fragmented message was in progress, its first sequence number is
        selected so the caller may replay it. Otherwise the current gap is kept.
        """
        dropped = self.buffered_segments
        restart = self._message_start_sn
        if restart is None:
            restart = self._next_sn
        self._start(restart, self._conv)
        return dropped

    def _copy(self) -> "BoundedReassembler":
        candidate = object.__new__(BoundedReassembler)
        candidate._next_sn = self._next_sn
        candidate._conv = self._conv
        candidate._pending = dict(self._pending)
        candidate._recent = OrderedDict(self._recent)
        candidate._parts = list(self._parts)
        candidate._message_bytes = self._message_bytes
        candidate._message_start_sn = self._message_start_sn
        candidate._next_fragment = self._next_fragment
        candidate._buffered_bytes = self._buffered_bytes
        return candidate

    def feed(self, segment: Segment) -> tuple[bytes, ...]:
        """Accept one push segment and return newly completed opaque messages."""
        conv, cmd, frg, _wnd, _ts, sn, _una, body = _validated_segment(segment)
        if cmd != KCP_PUSH:
            raise ProtocolError("reassembler accepts push segments only")
        candidate = self._copy()
        completed = candidate._feed_inplace(segment, conv, frg, sn, body)
        self._next_sn = candidate._next_sn
        self._conv = candidate._conv
        self._pending = candidate._pending
        self._recent = candidate._recent
        self._parts = candidate._parts
        self._message_bytes = candidate._message_bytes
        self._message_start_sn = candidate._message_start_sn
        self._next_fragment = candidate._next_fragment
        self._buffered_bytes = candidate._buffered_bytes
        return tuple(completed)

    def _feed_inplace(self, segment: Segment, conv: int, frg: int,
                      sn: int, body: bytes) -> list[bytes]:
        if self._conv is None:
            self._conv = conv
        elif conv != self._conv:
            raise ProtocolError("segment conv changed within reassembler session")

        signature = _segment_signature(segment)
        recent_signature = _recent_signature(segment)
        recent = self._recent.get(sn)
        if recent is not None:
            if recent != recent_signature:
                raise ProtocolError("conflicting duplicate KCP sequence number")
            return []
        previous = self._pending.get(sn)
        if previous is not None:
            if _segment_signature(previous) != signature:
                raise ProtocolError("conflicting duplicate KCP sequence number")
            return []

        distance = (sn - self._next_sn) & _UINT32_MAX
        if distance >= _UINT32_HALF:
            raise ProtocolError("KCP sequence number is behind the receive window")
        if distance >= MAX_REASSEMBLY_SEGMENTS:
            raise ProtocolError("KCP sequence gap exceeds the receive window")
        if self._buffered_bytes > MAX_REASSEMBLY_BYTES - len(body):
            raise ProtocolError("reassembly buffer exceeds 1 MiB")
        if distance and self.buffered_segments >= MAX_REASSEMBLY_SEGMENTS:
            raise ProtocolError("reassembly buffer exceeds 128 segments")
        self._pending[sn] = segment
        self._buffered_bytes += len(body)

        completed: list[bytes] = []
        while self._next_sn in self._pending:
            current_sn = self._next_sn
            current = self._pending.pop(current_sn)
            current_conv, current_cmd, current_frg, _w, _t, _s, _u, current_body = (
                _validated_segment(current)
            )
            if current_conv != self._conv or current_cmd != KCP_PUSH:
                raise ProtocolError("buffered segment does not match reassembler session")
            if self._next_fragment is None:
                self._message_start_sn = current_sn
                if current_frg == 0:
                    completed.append(current_body)
                    self._buffered_bytes -= len(current_body)
                    self._message_start_sn = None
                else:
                    self._parts = [current_body]
                    self._message_bytes = len(current_body)
                    self._next_fragment = current_frg - 1
            else:
                if current_frg != self._next_fragment:
                    raise ProtocolError("KCP fragment count is not strictly decreasing")
                self._parts.append(current_body)
                self._message_bytes += len(current_body)
                if current_frg == 0:
                    completed.append(b"".join(self._parts))
                    self._buffered_bytes -= self._message_bytes
                    self._parts = []
                    self._message_bytes = 0
                    self._next_fragment = None
                    self._message_start_sn = None
                else:
                    self._next_fragment = current_frg - 1

            self._recent[current_sn] = _recent_signature(current)
            self._recent.move_to_end(current_sn)
            while len(self._recent) > MAX_REASSEMBLY_SEGMENTS:
                self._recent.popitem(last=False)
            self._next_sn = (current_sn + 1) & _UINT32_MAX

        if self.buffered_segments > MAX_REASSEMBLY_SEGMENTS:
            raise ProtocolError("reassembly buffer exceeds 128 segments")
        if self._buffered_bytes > MAX_REASSEMBLY_BYTES:
            raise ProtocolError("reassembly buffer exceeds 1 MiB")
        return completed


__all__ = [
    "MAX_DATAGRAM_BYTES",
    "MAX_SEGMENTS_PER_DATAGRAM",
    "MAX_APP_BODY_BYTES",
    "MAX_REASSEMBLY_SEGMENTS",
    "MAX_REASSEMBLY_BYTES",
    "KCP_COMMANDS",
    "KCP_PUSH",
    "ProtocolError",
    "Segment",
    "Packet",
    "AppFrame",
    "decode_packet",
    "encode_packet",
    "decode_app_frame",
    "encode_app_frame",
    "BoundedReassembler",
]
