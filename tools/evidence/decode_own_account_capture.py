"""Decode bounded business frames from one offline capture without side effects."""
from __future__ import annotations

import hashlib
import re
import stat
import struct
from pathlib import Path

from tools.evidence import analyze_official_startup as analyzer
from tools.evidence.current_schema_match import CurrentSchema, MAX_SCHEMA_BYTES
from v5_server.network.codec import Codec


_SHA256 = re.compile(r"\A[0-9a-f]{64}\Z")
_PROTECTED_COMMANDS = frozenset({10038, 10039, 10042, 10043, 10050, 10051, 38014})
_GAME_MARKERS_UP = frozenset({10042, 10200})
_GAME_MARKERS_DOWN = frozenset({10043, 10201})
_MAX_ROWS = 4096


class CaptureDecodeError(ValueError):
    """A fixed, value-free code for rejecting an input capture."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _fail(code: str) -> None:
    raise CaptureDecodeError(code) from None


def _hash_arg(value, code: str) -> str:
    if not isinstance(value, str) or not _SHA256.fullmatch(value.lower()):
        _fail(code)
    return value.lower()


def _checked_file(path, limit: int, unavailable_code: str, size_code: str):
    try:
        target = Path(path)
        if target.is_symlink():
            _fail(unavailable_code)
        before = target.stat()
        if not stat.S_ISREG(before.st_mode):
            _fail(unavailable_code)
        if before.st_size > limit:
            _fail(size_code)
        return target, before
    except CaptureDecodeError:
        raise
    except Exception:
        _fail(unavailable_code)


def _complete_stream(stream, parsed) -> bool:
    data = stream.get("data")
    frames = parsed.get("frames")
    return (
        stream.get("complete") is True
        and stream.get("origin_known") is True
        and stream.get("captured_span_contiguous") is True
        and stream.get("conflict_bytes") == 0
        and isinstance(data, bytes)
        and len(data) <= analyzer.FLOW_CAP
        and isinstance(stream.get("stream_sha256"), str)
        and _SHA256.fullmatch(stream["stream_sha256"]) is not None
        and stream["stream_sha256"] == hashlib.sha256(data).hexdigest()
        and parsed.get("error") is None
        and parsed.get("tail_bytes") == 0
        and parsed.get("parsed_bytes") == len(data)
        and isinstance(frames, list)
        and isinstance(parsed.get("boundary_sha256"), str)
        and _SHA256.fullmatch(parsed["boundary_sha256"]) is not None
        and parsed["boundary_sha256"] == analyzer.frame_boundary_hash(frames)
    )


def _has_game_markers(candidate) -> bool:
    up = {frame.get("command") for frame in candidate["up_frames"]}
    down = {frame.get("command") for frame in candidate["down_frames"]}
    return _GAME_MARKERS_UP <= up and _GAME_MARKERS_DOWN <= down


def _choose_unique_game(candidates):
    games = [candidate for candidate in candidates if _has_game_markers(candidate)]
    if not games:
        _fail("game-flow-missing")
    for candidate in games:
        if not _complete_stream(candidate["up"], candidate["parsed_up"]):
            _fail("game-flow-incomplete")
        if not _complete_stream(candidate["down"], candidate["parsed_down"]):
            _fail("game-flow-incomplete")
    signatures = {
        (
            candidate["up"]["stream_sha256"],
            candidate["down"]["stream_sha256"],
            candidate["parsed_up"]["boundary_sha256"],
            candidate["parsed_down"]["boundary_sha256"],
        )
        for candidate in games
    }
    if len(signatures) != 1:
        _fail("game-flow-ambiguous")
    return games[0], len(games)


def _decode_frames(candidate, matcher, codec):
    rows = []
    skipped_protected = 0
    streams = (
        ("client_to_server", candidate["up"], candidate["parsed_up"]["frames"], 13),
        ("server_to_client", candidate["down"], candidate["parsed_down"]["frames"], 11),
    )
    for direction, stream, frames, header_size in streams:
        data = stream["data"]
        inflated_used = 0
        for frame in frames:
            command = frame.get("command")
            if command in _PROTECTED_COMMANDS:
                skipped_protected += 1
                continue
            if type(command) is not int:
                _fail("frame-command-invalid")
            if len(rows) >= _MAX_ROWS:
                _fail("business-row-cap")
            offset, length = frame.get("offset"), frame.get("length")
            if (type(offset) is not int or type(length) is not int or offset < 0
                    or length < header_size or offset + length > len(data)):
                _fail("frame-boundary-invalid")
            wire = data[offset:offset + length]
            timestamp = frame.get("complete_timestamp_ns")
            if type(timestamp) is not int or timestamp < 0:
                _fail("frame-timestamp-missing")
            payload, reason = analyzer.schema_payload_for_body(
                wire[header_size:], frame["body_info"],
                max(0, analyzer.MAX_INFLATED_PER_FLOW - inflated_used),
            )
            if reason is not None or payload is None:
                _fail("frame-body-invalid")
            if frame["body_info"].get("inflate_ok") is True:
                inflated_used += frame["body_info"].get("expanded_len", 0)
                if inflated_used > analyzer.MAX_INFLATED_PER_FLOW:
                    _fail("frame-inflate-budget-exceeded")
            status, message = matcher.resolve(direction, command)
            if status != "mapped" or not isinstance(message, str):
                _fail("frame-schema-unmapped")
            value = codec.decode(message, payload)
            encoded = codec.encode(message, value)
            if codec.decode(message, encoded) != value:
                _fail("frame-codec-roundtrip-failed")
            row = {
                "direction": direction,
                "ordinal": frame["frame_index"],
                "command": command,
                "index": struct.unpack_from("<H" if direction == "client_to_server" else ">H",
                                             wire, 9 if direction == "client_to_server" else 7)[0],
                "message": message,
                "values": value,
                "timestamp_ns": timestamp,
                "wire_sha256": hashlib.sha256(wire).hexdigest(),
                "flow": "game-stream-0",
            }
            if direction == "client_to_server":
                row["ack"] = struct.unpack_from("<H", wire, 11)[0]
            else:
                row["server_index"] = struct.unpack_from(">H", wire, 9)[0]
            rows.append(row)
    return rows, skipped_protected


def decode_capture(capture_path, schema_path, *, capture_sha256, schema_sha256):
    """Return decoded business rows and redacted metadata for a verified capture.

    This function is intentionally pure with respect to output: it never writes
    files or prints values. Credential-bearing protocol commands are skipped.
    """
    capture_hash = _hash_arg(capture_sha256, "capture-hash-invalid")
    schema_hash = _hash_arg(schema_sha256, "schema-hash-invalid")
    capture_file, _ = _checked_file(
        capture_path, analyzer.MAX_CAPTURE_FILE_BYTES,
        "capture-unavailable", "capture-byte-cap",
    )
    try:
        actual_capture_hash = analyzer.sha256_file(capture_file)
    except Exception:
        _fail("capture-unavailable")
    if actual_capture_hash != capture_hash:
        _fail("capture-sha256-mismatch")
    schema_file, schema_stat = _checked_file(
        schema_path, MAX_SCHEMA_BYTES, "schema-unavailable", "schema-byte-cap"
    )
    try:
        with schema_file.open("rb") as source:
            schema_raw = source.read(MAX_SCHEMA_BYTES + 1)
        schema_after = schema_file.stat()
    except Exception:
        _fail("schema-unavailable")
    if (len(schema_raw) > MAX_SCHEMA_BYTES or len(schema_raw) != schema_stat.st_size
            or (schema_stat.st_size, schema_stat.st_mtime_ns)
            != (schema_after.st_size, schema_after.st_mtime_ns)):
        _fail("schema-changed-during-read")
    if hashlib.sha256(schema_raw).hexdigest() != schema_hash:
        _fail("schema-sha256-mismatch")

    try:
        matcher = CurrentSchema.load(schema_file, expected_sha256=schema_hash,
                                     max_bytes=MAX_SCHEMA_BYTES)
        codec = Codec(schema_raw, schema_hash)
        if matcher.sha256 != schema_hash:
            _fail("schema-sha256-mismatch")
        report = analyzer.run_capture_analysis(
            capture_file, actual_capture_hash, matcher,
            expected_input_sha256=capture_hash,
            expected_schema_sha256=schema_hash,
        )
        if report.get("passed") is not True or report.get("complete") is not True:
            _fail("capture-analysis-incomplete")

        scanner = analyzer.PcapNGScanner(capture_file)
        flows, _ = analyzer.scan_flows(scanner)
        ordered = analyzer.classify_flows(flows, schema_matcher=matcher)
        selected, _ = analyzer.select_reassembly_flows(ordered)
        analyzer.collect_selected_streams(capture_file, selected)
        candidates = []
        for flow in ordered:
            if flow.selection_kind != "protocol" or flow.initiator_dir not in (0, 1):
                continue
            up = analyzer.reassemble_direction(flow, flow.initiator_dir)
            down = analyzer.reassemble_direction(flow, 1 - flow.initiator_dir)
            parsed_up = analyzer.parse_up_frames(up["data"], "A", up["chunks"])
            parsed_down = analyzer.parse_down_frames(down["data"], down["chunks"])
            candidate = {"up": up, "down": down, "parsed_up": parsed_up,
                         "parsed_down": parsed_down,
                         "up_frames": parsed_up["frames"],
                         "down_frames": parsed_down["frames"]}
            if _has_game_markers(candidate):
                if len(candidates) >= 128:
                    _fail("game-flow-count-cap")
                candidates.append(candidate)
        game, game_count = _choose_unique_game(candidates)
        rows, skipped_protected = _decode_frames(game, matcher, codec)

        if analyzer.sha256_file(capture_file) != capture_hash:
            _fail("capture-changed-during-decode")
        if analyzer.sha256_file(schema_file) != schema_hash:
            _fail("schema-changed-during-decode")
        signature = {
            "client_to_server_stream_sha256": game["up"]["stream_sha256"],
            "server_to_client_stream_sha256": game["down"]["stream_sha256"],
            "client_to_server_boundary_sha256": game["parsed_up"]["boundary_sha256"],
            "server_to_client_boundary_sha256": game["parsed_down"]["boundary_sha256"],
        }
        return {
            "rows": rows,
            "metadata": {
                "format_version": 1,
                "capture_sha256": capture_hash,
                "schema_sha256": schema_hash,
                "analysis_passed": True,
                "analysis_complete": True,
                "game_flow_count": game_count,
                "equivalent_duplicate_flow_count": game_count - 1,
                "game_stream_hashes": signature,
                "decoded_business_frame_count": len(rows),
                "skipped_protected_frame_count": skipped_protected,
            },
        }
    except CaptureDecodeError:
        raise
    except Exception:
        _fail("capture-decode-failed")
