"""Extract selected current TextAssets as inert bytes for bounded local research."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from v5_server.tools.static_protocol import extract as unity
from tools.research import current_client_static as static

CURRENT_SHA256 = "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019"
NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,126}\.lua\Z")


def extract(bundle: Path, names: list[str], output: Path) -> dict:
    if not 1 <= len(names) <= 64 or len(set(names)) != len(names) or any(not NAME.fullmatch(n) for n in names):
        raise ValueError("invalid or duplicate selected asset names")
    destination = output.resolve()
    research_root = (ROOT / "qa" / "h07").resolve()
    if destination == research_root or research_root not in destination.parents or destination.exists():
        raise ValueError("output must be a new child of qa/h07")
    for path in (output, *output.parents):
        if path.is_symlink() or (path.exists() and getattr(path.lstat(), "st_file_attributes", 0) & 0x400):
            raise ValueError("reparse output path")
    limits = unity.ExtractionLimits()
    raw, digest = unity._read_regular_file(bundle, limits)
    if digest != CURRENT_SHA256:
        raise ValueError("current scripts hash mismatch")
    (view, _player, version, _fs, prefix, _flags, _hash, blocks, nodes,
     _compressed, _uncompressed, _meta, _charged) = unity._preflight_unityfs(raw, limits)
    bundle_view = view[prefix:]
    decompressed, ranges, offset = [], [], 0
    found = {}
    inventory = []
    try:
        for index, block in enumerate(blocks):
            compressed = bundle_view[block.compressed_offset:block.compressed_offset + block.compressed_size]
            data = unity._decompress_block(compressed, block.uncompressed_size, block.flags & 0x3F,
                                           limits, what=f"research block {index}")
            ranges.append((offset, offset + len(data)))
            offset += len(data)
            decompressed.append(data)
        aggregate = dict.fromkeys(("objects", "text_assets", "script_types", "external_files", "ref_types", "type_tree_nodes"), 0)
        for node in nodes:
            node_view = unity._slice_node(decompressed, ranges, node, limits)
            try:
                serialized = unity._preflight_serialized_file(node_view, entry_name=node.path, limits=limits, aggregate=aggregate)
                if serialized.unity_version != version:
                    raise ValueError("serialized version mismatch")
                for obj in serialized.objects:
                    if obj.class_id != 49:
                        continue
                    tree = serialized.types[obj.type_id].tree
                    name, _ = unity._parse_text_asset(node_view, obj, tree, entry_name=node.path, limits=limits, capture_script=False)
                    inventory.append(name)
                    if name not in names:
                        continue
                    if name in found:
                        raise ValueError(f"duplicate selected asset: {name}")
                    _, script = unity._parse_text_asset(node_view, obj, tree, entry_name=node.path, limits=limits, capture_script=True)
                    if script is None or len(script) > 16 * 1024 * 1024:
                        raise ValueError("selected asset size")
                    found[name] = (script, node.path, obj.path_id, obj.byte_start)
            finally:
                node_view.release()
    finally:
        bundle_view.release()
        view.release()
    destination.mkdir(parents=True, exist_ok=False)
    rows = []
    for name in names:
        if name not in found:
            rows.append({"name": name, "found": False})
            continue
        script, node, path_id, start = found[name]
        with (destination / (name + ".bytes")).open("xb") as stream:
            stream.write(script)
        row = {"name": name, "found": True, "sha256": hashlib.sha256(script).hexdigest(), "bytes": len(script),
               "entry_name": node, "path_id": path_id, "object_byte_start": start}
        if script.startswith(b"\x1bLJ\x02"):
            dump = static._parse_dump_with_nested(name, script, static.BytecodeLimits())
            links = static._resolve_child_prototype_links(dump)
            traces = [static._focused_instruction_trace(i, p, links[i] if links is not None else {})
                      for i, p in enumerate(dump.prototypes)]
            trace_raw = (json.dumps(traces, ensure_ascii=True, separators=(",", ":")) + "\n").encode("ascii")
            if len(trace_raw) > 64 * 1024 * 1024:
                raise ValueError("selected trace budget")
            with (destination / (name + ".traces.json")).open("xb") as stream:
                stream.write(trace_raw)
            row.update(prototypes=len(dump.prototypes), trace_sha256=hashlib.sha256(trace_raw).hexdigest())
        rows.append(row)
    report = {"format_version": 1, "source_sha256": digest, "tool_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "lua_executed": False, "client_started": False, "available_assets": sorted(inventory), "assets": rows}
    with (destination / "manifest.json").open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--asset", action="append", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = extract(args.bundle, args.asset, args.output)
    print(json.dumps({"assets": [{"name": row["name"], "found": row["found"], "bytes": row.get("bytes")} for row in report["assets"]], "lua_executed": False}))


if __name__ == "__main__":
    main()
