"""Find requested command-number references in current Action LuaJIT assets.

The scanner only parses UnityFS/TextAsset structure and stripped LuaJIT
bytecode. It never evaluates Lua, starts a client, or reads packet captures.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.research import current_client_static as static
from v5_server.tools.static_protocol import extract as unity
from v5_server.tools.static_protocol.bytecode import BytecodeError, KTable, Limits as BytecodeLimits


CURRENT_SHA256 = "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019"
MAX_COMMANDS = 32
MAX_CANDIDATE_ASSETS = 256
MAX_MATCHED_ASSETS = 64
MAX_MATCHES = 4096
MAX_SCRIPT_BYTES = 16 * 1024 * 1024
MAX_TOTAL_SCRIPT_BYTES = 32 * 1024 * 1024
MAX_UNITY_LOCATION_BYTES = 512
_UINT32_MAX = 0xFFFFFFFF
_COMMAND_RE = re.compile(r"(?:0|[1-9][0-9]{0,9})\Z", re.ASCII)
_ASSET_NAME_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,126}\.lua\Z", re.ASCII | re.IGNORECASE)
_UNITY_LOCATION_RE = re.compile(r"[A-Za-z0-9_./\\:-]{1,512}\Z", re.ASCII)
_REPARSE_POINT = 0x400


class ScanError(ValueError):
    """Fixed, non-sensitive failure returned by the command scanner."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _parse_command(text: str) -> int:
    if _COMMAND_RE.fullmatch(text) is None:
        raise argparse.ArgumentTypeError("command must be an unsigned decimal uint32")
    value = int(text)
    if value > _UINT32_MAX:
        raise argparse.ArgumentTypeError("command exceeds uint32")
    return value


def _ascii_path(path: Path, label: str) -> Path:
    try:
        resolved = path.resolve()
        str(resolved).encode("ascii", errors="strict")
    except (OSError, UnicodeError, RuntimeError):
        raise ScanError(label + "-path-invalid") from None
    return resolved


def _has_reparse_attribute(path: Path) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return path.is_symlink() or bool(getattr(info, "st_file_attributes", 0) & _REPARSE_POINT)


def _validate_output_path(output: Path) -> Path:
    destination = _ascii_path(output, "output")
    root = (ROOT / "qa" / "h07").resolve()
    if destination == root or root not in destination.parents or destination.exists():
        raise ScanError("output-must-be-new-qa-h07-child")
    for path in (output, *output.parents):
        if _has_reparse_attribute(path):
            raise ScanError("output-reparse-path")
    return destination


def _is_candidate(name: str) -> bool:
    folded = name.casefold()
    return folded.endswith("action.lua") or folded in {
        "netmanager.lua",
        "streamconnection.lua",
        "main.lua",
    }


def _safe_unity_location(value: str) -> bool:
    if len(value.encode("utf-8", errors="strict")) > MAX_UNITY_LOCATION_BYTES:
        return False
    if _UNITY_LOCATION_RE.fullmatch(value) is None:
        return False
    return all(part not in {".", ".."} for part in re.split(r"[/\\]", value))


def _command_number(value: object, requested: set[int]) -> int | None:
    if type(value) is int:
        return value if value in requested else None
    if type(value) is float and value.is_integer():
        integer = int(value)
        return integer if integer in requested else None
    return None


def _table_numeric_values(value: object, depth: int = 0):
    if depth > 8:
        return
    if type(value) in (int, float):
        yield value
    elif isinstance(value, KTable):
        for item in value.array:
            yield from _table_numeric_values(item, depth + 1)
        for key, item in value.hash_entries:
            yield from _table_numeric_values(key, depth + 1)
            yield from _table_numeric_values(item, depth + 1)


def _bytecode_matches(asset_name: str, script: bytes, requested: set[int]) -> list[dict[str, object]]:
    dump = static._parse_dump_with_nested(asset_name, script, BytecodeLimits())
    matches: list[dict[str, object]] = []
    for prototype_index, prototype in enumerate(dump.prototypes):
        for instruction in prototype.instructions:
            if instruction.opcode in {"KSHORT", "KNUM"}:
                value = static._numeric_literal(prototype, instruction)
                command = _command_number(value, requested)
                if command is not None:
                    matches.append(
                        {
                            "prototype": prototype_index,
                            "opcode": instruction.opcode,
                            "byte_offset": instruction.byte_offset,
                            "command": command,
                        }
                    )
            elif instruction.opcode == "TDUP":
                constant_index = len(prototype.gc_constants) - 1 - instruction.d
                if not 0 <= constant_index < len(prototype.gc_constants):
                    continue
                table = prototype.gc_constants[constant_index]
                if not isinstance(table, KTable):
                    continue
                table_commands = {
                    command
                    for value in _table_numeric_values(table)
                    if (command := _command_number(value, requested)) is not None
                }
                for command in sorted(table_commands):
                    matches.append(
                        {
                            "prototype": prototype_index,
                            "opcode": "TDUP",
                            "byte_offset": instruction.byte_offset,
                            "command": command,
                            "reference_kind": "table-literal",
                        }
                    )
    return matches


def scan(bundle_path: Path, commands: list[int], output: Path) -> dict[str, object]:
    if not commands or len(commands) > MAX_COMMANDS or len(set(commands)) != len(commands):
        raise ScanError("command-list-invalid-or-duplicate")
    if any(type(command) is not int or not 0 <= command <= _UINT32_MAX for command in commands):
        raise ScanError("command-outside-uint32")
    destination = _validate_output_path(output)
    bundle = _ascii_path(bundle_path, "bundle")
    limits = unity.ExtractionLimits()
    raw, source_sha256 = unity._read_regular_file(bundle, limits)
    if source_sha256 != CURRENT_SHA256:
        raise ScanError("current-scripts-hash-mismatch")

    (
        view,
        _player_version,
        unity_version,
        unityfs_version,
        prefix_size,
        _archive_flags,
        _content_hash,
        blocks,
        nodes,
        _compressed_bytes,
        _uncompressed_bytes,
        _metadata_offset,
        charged_block_io_bytes,
    ) = unity._preflight_unityfs(raw, limits)
    bundle_view = view[prefix_size:]
    decompressed: list[bytes | bytearray] = []
    block_ranges: list[tuple[int, int]] = []
    candidates: list[dict[str, object]] = []
    failures: list[dict[str, object]] = []
    skips: list[dict[str, object]] = []
    total_script_bytes = 0
    try:
        logical_offset = 0
        for index, block in enumerate(blocks):
            if len(blocks) > 1 and block.uncompressed_size > 64 * 1024 * 1024:
                raise ScanError("per-block-uncompressed-limit")
            compressed = bundle_view[
                block.compressed_offset : block.compressed_offset + block.compressed_size
            ]
            data = unity._decompress_block(
                compressed,
                block.uncompressed_size,
                block.flags & 0x3F,
                limits,
                what=f"research block {index}",
            )
            block_ranges.append((logical_offset, logical_offset + len(data)))
            logical_offset += len(data)
            decompressed.append(data)

        aggregate = dict.fromkeys(
            ("objects", "text_assets", "script_types", "external_files", "ref_types", "type_tree_nodes"),
            0,
        )
        for node in nodes:
            node_view = unity._slice_node(decompressed, block_ranges, node, limits)
            try:
                serialized = unity._preflight_serialized_file(
                    node_view,
                    entry_name=node.path,
                    limits=limits,
                    aggregate=aggregate,
                )
                if serialized.unity_version != unity_version:
                    raise ScanError("serialized-unity-version-mismatch")
                for obj in serialized.objects:
                    if obj.class_id != 49:
                        continue
                    tree = serialized.types[obj.type_id].tree
                    name, _ = unity._parse_text_asset(
                        node_view,
                        obj,
                        tree,
                        entry_name=node.path,
                        limits=limits,
                        capture_script=False,
                    )
                    if not _is_candidate(name):
                        continue
                    if len(candidates) >= MAX_CANDIDATE_ASSETS:
                        failures.append({"code": "candidate-asset-limit", "limit": MAX_CANDIDATE_ASSETS})
                        break
                    try:
                        name.encode("ascii", errors="strict")
                        safe_name = _ASSET_NAME_RE.fullmatch(name) is not None
                        safe_location = _safe_unity_location(node.path)
                    except UnicodeError:
                        safe_name = False
                        safe_location = False
                    if not safe_name:
                        failures.append({"code": "asset-name-invalid-or-non-ascii"})
                        continue
                    if not safe_location:
                        failures.append({"asset_name": name, "code": "unity-location-invalid-or-non-ascii"})
                        continue
                    name_again, script = unity._parse_text_asset(
                        node_view,
                        obj,
                        tree,
                        entry_name=node.path,
                        limits=limits,
                        capture_script=True,
                    )
                    if name_again != name or script is None:
                        failures.append({"asset_name": name, "code": "candidate-text-asset-changed"})
                        continue
                    if len(script) > MAX_SCRIPT_BYTES:
                        failures.append({"asset_name": name, "code": "script-byte-limit"})
                        continue
                    if total_script_bytes + len(script) > MAX_TOTAL_SCRIPT_BYTES:
                        failures.append({"asset_name": name, "code": "total-script-byte-limit"})
                        break
                    total_script_bytes += len(script)
                    candidates.append(
                        {
                            "name": name,
                            "entry_name": node.path,
                            "path_id": obj.path_id,
                            "object_byte_start": obj.byte_start,
                            "object_byte_size": obj.byte_size,
                            "bundle_uncompressed_byte_start": node.offset + obj.byte_start,
                            "script": script,
                            "sha256": hashlib.sha256(script).hexdigest(),
                        }
                    )
            finally:
                node_view.release()
    finally:
        bundle_view.release()
        view.release()

    by_name: dict[str, list[dict[str, object]]] = {}
    for candidate in candidates:
        by_name.setdefault(str(candidate["name"]).casefold(), []).append(candidate)
    unique_candidates: list[dict[str, object]] = []
    for group in by_name.values():
        if len(group) != 1:
            names = sorted({str(item["name"]) for item in group}, key=str.casefold)
            locations = [
                {
                    "entry_name": item["entry_name"],
                    "path_id": item["path_id"],
                    "object_byte_start": item["object_byte_start"],
                }
                for item in group
            ]
            failures.append({"asset_name": names[0], "code": "duplicate-asset-name", "locations": locations})
            skips.append({"asset_name": names[0], "reason": "duplicate-asset-name"})
            continue
        unique_candidates.extend(group)

    requested = set(commands)
    matches: list[dict[str, object]] = []
    matched_assets: set[str] = set()
    for candidate in sorted(unique_candidates, key=lambda item: str(item["name"]).casefold()):
        name = str(candidate["name"])
        script = candidate["script"]
        if not script.startswith(b"\x1bLJ\x02"):
            skips.append({"asset_name": name, "reason": "not-luajit-v2"})
            continue
        try:
            local_matches = _bytecode_matches(name, script, requested)
        except BytecodeError as error:
            failures.append({"asset_name": name, "code": "bytecode-parse-failed", "error_type": type(error).__name__})
            continue
        if not local_matches:
            continue
        if len(matches) + len(local_matches) > MAX_MATCHES:
            failures.append({"asset_name": name, "code": "match-count-limit", "limit": MAX_MATCHES})
            skips.append({"asset_name": name, "reason": "match-count-limit"})
            break
        if name not in matched_assets and len(matched_assets) >= MAX_MATCHED_ASSETS:
            failures.append({"asset_name": name, "code": "matched-asset-limit", "limit": MAX_MATCHED_ASSETS})
            skips.append({"asset_name": name, "reason": "matched-asset-limit"})
            break
        matched_assets.add(name)
        location = {
            "entry_name": candidate["entry_name"],
            "path_id": candidate["path_id"],
            "object_byte_start": candidate["object_byte_start"],
            "object_byte_size": candidate["object_byte_size"],
            "bundle_uncompressed_byte_start": candidate["bundle_uncompressed_byte_start"],
        }
        for match in local_matches:
            matches.append(
                {
                    "asset_name": name,
                    "asset_sha256": candidate["sha256"],
                    "unity_location": location,
                    **match,
                }
            )

    matches.sort(
        key=lambda row: (
            str(row["asset_name"]).casefold(),
            int(row["prototype"]),
            int(row["byte_offset"]),
            int(row["command"]),
        )
    )
    command_summary = [
        {
            "command": command,
            "match_count": sum(row["command"] == command for row in matches),
            "asset_names": sorted(
                {str(row["asset_name"]) for row in matches if row["command"] == command},
                key=str.casefold,
            ),
        }
        for command in commands
    ]
    report: dict[str, object] = {
        "format_version": 1,
        "source_sha256": source_sha256,
        "tool_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "source_bytes": len(raw),
        "unity_version": unity_version,
        "unityfs_version": unityfs_version,
        "charged_block_io_bytes": charged_block_io_bytes,
        "commands_requested": commands,
        "scope": {
            "candidate_rule": "TextAsset name ends in Action.lua or is NetManager.lua, StreamConnection.lua, or main.lua (case-insensitive)",
            "candidate_asset_count": len(candidates),
            "unique_candidate_asset_count": len(unique_candidates),
            "scanned_luajit_asset_count": len(unique_candidates) - sum(
                row.get("reason") == "not-luajit-v2" for row in skips
            ),
            "matched_asset_count": len(matched_assets),
            "match_count": len(matches),
            "max_candidate_assets": MAX_CANDIDATE_ASSETS,
            "max_matched_assets": MAX_MATCHED_ASSETS,
            "max_matches": MAX_MATCHES,
            "max_script_bytes_per_asset": MAX_SCRIPT_BYTES,
            "max_total_script_bytes": MAX_TOTAL_SCRIPT_BYTES,
            "total_candidate_script_bytes": total_script_bytes,
        },
        "lua_executed": False,
        "network_used": False,
        "client_started": False,
        "matches_complete": not failures and not skips,
        "commands": command_summary,
        "matches": matches,
        "failures": failures,
        "skips": skips,
    }
    destination.mkdir(parents=True, exist_ok=False)
    with (destination / "manifest.json").open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, ensure_ascii=True, indent=2, sort_keys=True)
        stream.write("\n")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True, help="pinned current client's UnityFS scripts bundle")
    parser.add_argument("--command", type=_parse_command, action="append", required=True, help="uint32 command id (repeatable)")
    parser.add_argument("--output", type=Path, required=True, help="new output child under qa/h07")
    args = parser.parse_args()
    if len(args.command) > MAX_COMMANDS:
        parser.error(f"at most {MAX_COMMANDS} commands are allowed")
    if len(set(args.command)) != len(args.command):
        parser.error("duplicate commands are not allowed")
    try:
        report = scan(args.bundle, args.command, args.output)
    except ScanError as error:
        print(json.dumps({"event": "scan_failed", "code": error.code}, separators=(",", ":")))
        return 1
    except (OSError, ValueError) as error:
        print(json.dumps({"event": "scan_failed", "error_type": type(error).__name__}, separators=(",", ":")))
        return 1
    print(
        json.dumps(
            {
                "event": "scan_complete",
                "source_sha256": report["source_sha256"],
                "tool_sha256": report["tool_sha256"],
                "candidate_asset_count": report["scope"]["candidate_asset_count"],
                "matched_asset_count": report["scope"]["matched_asset_count"],
                "match_count": report["scope"]["match_count"],
                "matches_complete": report["matches_complete"],
                "output": str((args.output / "manifest.json").resolve()),
                "lua_executed": False,
                "network_used": False,
                "client_started": False,
            },
            separators=(",", ":"),
        ),
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
