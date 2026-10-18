"""Privately decode current capture frames and compare semantic re-encoding.

Output contains counts, framing metadata and allowlisted authentication result
codes only, never bodies, identities, timestamps or credentials.
This is offline verification, not a runtime login plan or acceptance test.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.evidence import analyze_official_startup as capture
from tools.evidence.current_schema_match import CurrentSchema
from tools.validation.provenance import provenance, sha256
from v5_server.network.codec import Codec, decode_body
from v5_server.network.framing import FrameDirection, IncrementalFrameDecoder


def check(input_path, input_sha256, schema_path, schema_sha256):
    executed_files = ("tools/evidence/check_current_codec.py", "tools/evidence/analyze_official_startup.py",
                      "tools/evidence/current_schema_match.py", "tools/validation/provenance.py",
                      "v5_server/network/codec.py", "v5_server/network/framing.py")
    source_hashes = {path: sha256(ROOT / path) for path in executed_files}
    if sha256(input_path) != input_sha256:
        raise ValueError("capture hash mismatch")
    codec = Codec(schema_path.read_bytes(), schema_sha256)
    schema = CurrentSchema.load(schema_path, expected_sha256=schema_sha256)
    flows, _ = capture.scan_flows(capture.PcapNGScanner(input_path))
    ordered = capture.classify_flows(flows, schema)
    selected, _ = capture.select_reassembly_flows(ordered)
    capture.collect_selected_streams(input_path, selected)
    seen, records = set(), []
    directions = {FrameDirection.CLIENT.value: 0, FrameDirection.SERVER.value: 0}
    for flow in ordered:
        if flow.selection_kind != "protocol":
            continue
        if flow.initiator_dir is None:
            raise ValueError("protocol orientation unverified")
        streams = [capture.reassemble_direction(flow, direction) for direction in (0, 1)]
        for stream in streams:
            if (not stream["origin_known"] or not stream["captured_span_contiguous"] or stream["conflict_bytes"]
                    or stream["cap_skipped"] or stream["truncated_packets"]):
                raise ValueError("protocol stream integrity unverified")
        pair = tuple(hashlib.sha256(streams[d]["data"]).digest()
                     for d in (flow.initiator_dir, 1 - flow.initiator_dir))
        if pair in seen:
            continue
        seen.add(pair)
        connection = len(seen)
        for direction in (flow.initiator_dir, 1 - flow.initiator_dir):
            frame_direction = FrameDirection.CLIENT if direction == flow.initiator_dir else FrameDirection.SERVER
            decoder = IncrementalFrameDecoder(frame_direction)
            data = streams[direction]["data"]
            frames = []
            for offset in range(0, len(data), 4096):
                frames.extend(decoder.feed(data[offset:offset + 4096]))
            decoder.finish()
            for frame in frames:
                status, name = schema.resolve(frame_direction.value.replace("-", "_"), frame.command)
                if status != "mapped" or name is None:
                    raise ValueError("frame message mapping unverified")
                body = frame.body if frame_direction == FrameDirection.CLIENT else decode_body(frame.compress, frame.body)
                decoded = codec.decode(name, body)
                if codec.decode(name, codec.encode(name, decoded)) != decoded:
                    raise ValueError("semantic re-encode differs")
                directions[frame_direction.value] += 1
                record = {"connection": connection, "direction": frame_direction.value, "command": frame.command,
                          "index": frame.index, "server_index": frame.server_index}
                if frame_direction == FrameDirection.CLIENT:
                    record["marker"] = frame.marker
                    if frame.command == 10038:
                        record["application_context"] = {key: decoded[key] for key in
                            ("channel_id", "app_id", "platform_type") if key in decoded}
                    elif frame.command == 10042:
                        record["application_context"] = {key: decoded[key] for key in
                            ("channel_id", "platform_type", "client_vs", "resource_vs", "type") if key in decoded}
                else:
                    record["compress"] = frame.compress
                    if frame.command in (10039, 10043):
                        record["result_code"] = decoded["result"]
                records.append(record)
    if (source_hashes != {path: sha256(ROOT / path) for path in executed_files}
            or sha256(input_path) != input_sha256):
        raise ValueError("input or executed sources changed during verification")
    return {"format_version": 1, "offline_only": True, "client_executed": False,
            "business_acceptance": False, "input_sha256": input_sha256, "schema_sha256": schema_sha256,
            "deduplicated_connections": len(seen), "frames": len(records), "directions": directions,
            "semantic_roundtrips": len(records), "header_observations": records, "provenance": provenance(),
            "executed_source_sha256": source_hashes, "executed_sources_unchanged": True,
            "privacy": "Header metadata, initial application/version context and 10039/10043 result codes only; no bodies, account identities, timestamps, endpoints or credentials.",
            "passed": bool(records)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--input-sha256", required=True)
    parser.add_argument("--schema", type=Path, required=True)
    parser.add_argument("--schema-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("output must be new")
    result = check(args.input, args.input_sha256, args.schema, args.schema_sha256)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")
    print(json.dumps({key: result[key] for key in ("frames", "directions", "semantic_roundtrips", "passed")}))
