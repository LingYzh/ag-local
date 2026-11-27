"""Bounded loopback battle endpoint, owned by the enclosing service lifecycle."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from dataclasses import dataclass
import secrets
import struct
import time

from v5_server.network.battle_wire import Packet, AppFrame, ProtocolError, decode_packet, encode_packet
from v5_server.network.battle_report import (
    BattleReportError, PrologueReport, PrologueReportWithResurrection,
    parse_battle_report, parse_prologue_report, parse_mode_report,
    _read_key, _read_varint, _skip_value,
)
from v5_server.network.battle_channel import BattleChannel
from v5_server.business.h08_battle_session import BattleSessionError


MAX_PEERS = 4
MAX_READY_BYTES = 65536


def ready_identity(raw: bytes) -> tuple[int, int]:
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_READY_BYTES:
        raise BattleReportError("battle-ready-size")
    values = {}
    offset = 0
    while offset < len(raw):
        field, wire, offset = _read_key(raw, offset)
        if field in (1, 2):
            if field in values or wire != 0:
                raise BattleReportError("battle-ready-field")
            values[field], offset = _read_varint(raw, offset)
        else:
            offset = _skip_value(raw, offset, field, wire)
    if set(values) != {1, 2} or not values[1] or not values[2]:
        raise BattleReportError("battle-ready-identity")
    return values[1], values[2]


@dataclass
class _Peer:
    channel: BattleChannel
    address: tuple
    created: float
    last_seen: float
    ready: bool = False


class BattleEndpoint(asyncio.DatagramProtocol):
    def __init__(self, sessions, *, event=lambda *args, **kwargs: None):
        self.sessions = sessions
        self.event = event
        self.transport = None
        self.peers = {}
        self._ticker = None
        self._closed = None
        self._origin = time.monotonic()

    def _now(self):
        return int((time.monotonic() - self._origin) * 1000)

    def connection_made(self, transport):
        self.transport = transport
        self._closed = asyncio.get_running_loop().create_future()
        self._ticker = asyncio.get_running_loop().call_later(0.05, self._tick)

    def _send(self, packets, address):
        if self.transport is not None:
            for packet in packets:
                self.transport.sendto(encode_packet(packet), address)

    def _completed(self, started, command, status, error=None):
        try:
            self.event("request_completed", at=datetime.now(timezone.utc).isoformat(),
                       transport="battle", command=command,
                       name={130: "battle-ready", 132: "battle-result"}.get(command, "battle-other"),
                       status=status, duration_ms=max(0.0, (time.perf_counter() - started) * 1000),
                       result_code=None, error=error)
        except Exception:
            pass

    def _safe_event(self, name, **values):
        try:
            self.event(name, **values)
        except Exception:
            pass

    def datagram_received(self, data, address):
        if address[0] != "127.0.0.1" or self.sessions.current() is None:
            return
        started = time.perf_counter()
        application_started = False
        try:
            packet = decode_packet(data)
            key = (address, packet.local_conn)
            peer = self.peers.get(key)
            now = self._now()
            if packet.packet_type == 1:
                if packet.conv != 0 or packet.local_conn == 0:
                    return
                if peer is None:
                    if len(self.peers) >= MAX_PEERS:
                        return
                    server_conn = secrets.randbelow(0xFFFFFFFE) + 1
                    peer = _Peer(BattleChannel(packet.local_conn, server_conn, now_ms=now),
                                 address, time.monotonic(), time.monotonic())
                    self.peers[key] = peer
                self._send((Packet(2, peer.channel.server_conn, conv=packet.local_conn),), address)
                return
            if peer is None or packet.packet_type != 4:
                return
            replies, frames = peer.channel.receive(packet, now)
            peer.last_seen = time.monotonic()
            self._send(replies, address)
            for frame in frames:
                # ACKs, ping/pong and high-rate frame synchronization are not requests.
                observed = frame.opcode not in (100, 123)
                application_started = observed
                app_started = time.perf_counter()
                status, error = "error", "battle-handler-failed"
                try:
                    outbound = self._application(key, peer, frame)
                    for response in outbound:
                        self._send(peer.channel.send(response, now), address)
                    status, error = "ok", None
                except (ProtocolError, BattleReportError, BattleSessionError, ValueError, struct.error):
                    status, error = "rejected", "battle-protocol-invalid"
                    # Invalid ping/frame traffic is a rejection, not a successful sample.
                    observed = True
                    application_started = True
                    raise
                finally:
                    if observed:
                        self._completed(app_started, frame.opcode, status, error)
        except (ProtocolError, BattleReportError, BattleSessionError, ValueError, struct.error):
            # Fixed metadata only; no battle IDs, statistics, payloads or addresses.
            self._safe_event("battle_datagram_rejected", code="battle-protocol-invalid")
            if not application_started:
                self._completed(started, None, "rejected", "battle-protocol-invalid")
        except Exception:
            if not application_started:
                self._completed(started, None, "error", "battle-handler-failed")

    def _application(self, key, peer, frame):
        if frame.flag == 1 and frame.opcode == 100 and len(frame.body) == 8:
            return (AppFrame(2, 101, frame.body + struct.pack("<Q", int(time.time() * 1000)), frame.rpc_id),)
        if frame.flag == 1 and frame.opcode == 130:
            player_id, battle_id = ready_identity(frame.body)
            first = self.sessions.ready(key, player_id, battle_id)
            peer.ready = True
            return (AppFrame(0, 125),) if first else ()
        if frame.flag == 0 and frame.opcode == 123 and peer.ready and len(frame.body) <= 65536:
            return ()
        if frame.flag == 1 and frame.opcode == 132 and peer.ready:
            session = self.sessions.current()
            if session is None or session.peer != key:
                raise BattleSessionError("battle-result-mismatch")
            if session.mode == "seizure":
                report = parse_battle_report(frame.body)
                event_code = "seizure-report-accepted"
            elif session.mode in ('warchess', 'polyhedron', 'pinball', 'rogueteam', 'ash_shoot', 'skuld', 'summer_pub', 'summer_board', 'quanzhou', 'osiris', 'hodur', 'tower', 'teaching', 'core_normal', 'core_challenge', 'sphero', 'pt_scroll'):
                report = parse_mode_report(frame.body)
                event_code = session.mode + '-report-accepted'
            elif session.mode in ("prologue", "resource", "black_zone", "dream_reconstruction", "dream_normal", "mythic_normal", "hero_trial"):
                preserve_resurrection = False
                default_missing_resurrection = False
                if session.mode == "prologue":
                    from v5_server.business import h08_story_replay
                    preserve_resurrection = session.stage_id in h08_story_replay.RESURRECTION_REPORT_STAGES
                    default_missing_resurrection = (
                        session.stage_id in h08_story_replay.MISSING_RESURRECTION_ZERO_STAGES
                    )
                report = parse_prologue_report(
                    frame.body, preserve_resurrection=preserve_resurrection,
                    preserve_falls=session.mode == "prologue" and session.stage_id == 1011118,
                    preserve_hits=session.mode == "prologue" and session.stage_id in h08_story_replay.HIT_COUNT_STAGES,
                )
                if default_missing_resurrection and type(report) is PrologueReport:
                    # Supported mainline ordinary-battle paths treat an
                    # omitted field 9 on an otherwise valid report as zero.
                    # Keep normalization at this exact UDP boundary.
                    report = PrologueReportWithResurrection(
                        report.battle_id, report.player_id, report.outcome,
                        report.elapsed_ms, report.stat_ids, report.stat_values,
                        report.dead_count, 0, fall_down_num=report.fall_down_num, hit_count=report.hit_count,
                    )
                event_code = f"{session.mode}-report-accepted"
            else:
                raise BattleSessionError("battle-opcode-unavailable")
            self.sessions.accept_report(key, report)
            self._safe_event("battle_result_received", code=event_code, outcome=report.outcome)
            return (AppFrame(2, 134, b"", frame.rpc_id), AppFrame(0, 135, bytes((8, report.outcome))))
        raise BattleSessionError("battle-opcode-unavailable")

    def _tick(self):
        self._ticker = None
        if self.transport is None:
            return
        current = self.sessions.current()
        now = time.monotonic()
        for key, peer in tuple(self.peers.items()):
            if (current is None or (peer.ready and current.peer != key)
                    or now - peer.last_seen > (180 if peer.ready else 15)):
                self.peers.pop(key, None)
                continue
            try:
                self._send(peer.channel.tick(self._now()), peer.address)
                if peer.channel.failed:
                    self.peers.pop(key, None)
            except (ValueError, ProtocolError):
                self.peers.pop(key, None)
        self._ticker = asyncio.get_running_loop().call_later(0.05, self._tick)

    def close(self):
        if self._ticker is not None:
            self._ticker.cancel()
            self._ticker = None
        if self.transport is not None:
            self.transport.close()
            self.transport = None
        self.peers.clear()

    def connection_lost(self, exc):
        self.close()
        if self._closed is not None and not self._closed.done():
            self._closed.set_result(None)

    async def wait_closed(self):
        if self._closed is not None:
            await asyncio.wait_for(asyncio.shield(self._closed), 5)
