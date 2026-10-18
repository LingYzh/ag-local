"""Bounded, inert inventory and LuaJIT constant cross-reference for H05.

This tool parses UnityFS/SerializedFile structure and stripped LuaJIT bytecode
as data. It does not load a game process, import/evaluate Lua, or inspect the
private packet capture. Output is intended for qa/h05 only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit


REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from v5_server.tools.static_protocol import extract as unity_extract  # noqa: E402
from v5_server.tools.static_protocol.bytecode import (  # noqa: E402
    BytecodeError,
    BytecodeDump,
    Instruction,
    KChild,
    KTable,
    Limits as BytecodeLimits,
    Prototype,
    _Budget,
    _Reader,
    _read_kgc,
    _read_knumber,
    OPCODE_NAMES,
)


TEXT_ASSET_CLASS_ID = 49
COMMAND_IDS = {10038, 10039, 10042, 10043, 10200}
FOCUSED_TRACE_PROTOTYPES = {
    "LoginAction.lua": {0, 1, 2, 3, 6, 7, 9, 10, 13, 14, 17, 18, 19, 20, 21, 22},
    "LoginView.lua": {2, 16, 20, 21, 24, 25, 26, 28, 29, 30, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 44, 45, 46, 47, 48, 51, 52, 53},
    "CheckVersion.lua": set(range(20)),
    "main.lua": set(range(87)),
    "NetManager.lua": set(range(51)),
    "PlayerAction.lua": {1, 13},
    "PlayerData.lua": {8},
    "SDKCallBack.lua": {0, 1, 6, 7, 8, 9, 10, 19, 20, 21, 24, 31},
    "SDKTools.lua": {0, 7, 12, 14, 15, 16, 17, 27},
    "StreamConnection.lua": {1, 2, 4, 5, 7, 8, 11, 12, 13, 14, 15, 16, 17, 18, 19, 21, 23, 26, 27, 28, 29, 33, 35, 36, 37, 38, 39, 40, 41, 44},
}
KEYWORDS = (
    "login",
    "sdk",
    "auth",
    "account",
    "token",
    "channel",
    "server",
    "net",
    "gate",
    "http",
    "socket",
    "connection",
    "datagram",
    "passport",
    "api",
    "yspc",
    "tap",
)
FIELD_NAMES = {
    "account",
    "app_id",
    "appid",
    "channel",
    "channel_id",
    "channelid",
    "client_vs",
    "code",
    "data",
    "device_id",
    "deviceid",
    "errno",
    "error",
    "error_code",
    "errorcode",
    "method",
    "platform",
    "result",
    "server_id",
    "serverid",
    "sign",
    "success",
    "timestamp",
    "token",
    "type",
    "uid",
    "uid_sign",
    "user_id",
    "userid",
    "version",
}
API_PATH_RE = re.compile(r"^/[A-Za-z0-9_./{}-]{1,192}$")
DOMAIN_RE = re.compile(r"^(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}(?::\d{1,5})?$")
SYMBOL_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,95}$")
BRANCH_NAMES = {
    "result",
    "success",
    "socketerror",
    "error_connect_server",
    "error_login_token_chk_fail",
    "account_ban",
    "server_maintain",
    "uid_sign",
    "gstoken",
    "user_id",
    "server_id",
    "channeltoken",
    "channelappid",
}
RESULT_CONSTANT_RE = re.compile(r"^(?:ACCOUNT_BAN|ERROR_[A-Z0-9_]+|KICK_BY_SERVER|LOGIN(?:_IN_OTHER_PLACE)?|SERVER_MAINTAIN|SUCCESS)$", re.I)
RAW_MARKERS = (
    b"isSuccess",
    b"IsSuccess",
    b"is_success",
    b"GateWayLogin",
    b"LoginForSDK",
    b"SDKLoginSuccess",
    b"SendMessageToSDKWithCallBack",
    b"uid_sign",
    b"GATEWAY_ADDR",
    b"GATEWAY_PORT",
    b"https://",
    b"HTTPS://",
    b"http://",
    b"HTTP://",
)
RAW_URL_RE = re.compile(rb"https?://[^\x00\s\"'<>]{1,256}", re.IGNORECASE)


def _candidate_name(name: str) -> bool:
    lowered = name.casefold()
    return lowered in {"main.lua", "checkversion.lua"} or any(word in lowered for word in KEYWORDS)


def _flatten_strings(value: object):
    if isinstance(value, bytes):
        try:
            yield value.decode("utf-8", "strict")
        except UnicodeDecodeError:
            return
    elif isinstance(value, KTable):
        for item in value.array:
            yield from _flatten_strings(item)
        for key, item in value.hash_entries:
            yield from _flatten_strings(key)
            yield from _flatten_strings(item)
    elif isinstance(value, (tuple, list)):
        for item in value:
            yield from _flatten_strings(item)


def _safe_literal(value: str) -> str | None:
    value = value.strip()
    if not value or len(value) > 512 or any(ord(char) < 0x20 for char in value):
        return None
    lowered = value.casefold()

    if lowered.startswith(("http://", "https://")):
        try:
            parts = urlsplit(value)
            if parts.hostname:
                host = parts.hostname.encode("idna").decode("ascii")
                if parts.port:
                    host = f"{host}:{parts.port}"
                path = parts.path[:256]
                return f"{parts.scheme.lower()}://{host}{path}"
        except (UnicodeError, ValueError):
            return "<url-redacted>"
        return "<url-redacted>"

    if lowered in {"get", "post", "put", "delete", "patch", "head", "options"}:
        return value.upper()
    if lowered in FIELD_NAMES:
        return value
    if API_PATH_RE.fullmatch(value) and any(word in lowered for word in KEYWORDS):
        return value.split("?", 1)[0].split("#", 1)[0]
    if DOMAIN_RE.fullmatch(value):
        return value
    if len(value) <= 128 and any(word in lowered for word in KEYWORDS):
        # Keep API/module identifiers, not opaque values or arbitrary payloads.
        if re.fullmatch(r"[A-Za-z0-9_./:{}-]+", value):
            return value
    return None


def _symbol_literal(value: str | None, opcode: str) -> str | None:
    if opcode not in {"GGET", "GSET", "TGETS", "TSETS", "KSTR"} or value is None:
        return None
    return value if SYMBOL_RE.fullmatch(value) else None


def _gc_string(proto, encoded_index: int) -> str | None:
    index = len(proto.gc_constants) - 1 - encoded_index
    if not 0 <= index < len(proto.gc_constants):
        return None
    value = proto.gc_constants[index]
    if not isinstance(value, bytes):
        return None
    try:
        return value.decode("utf-8", "strict")
    except UnicodeDecodeError:
        return None


def _instruction_string(proto, instruction) -> str | None:
    if instruction.opcode in {"KSTR", "GGET", "GSET"}:
        return _gc_string(proto, instruction.d)
    if instruction.opcode in {"TGETS", "TSETS"}:
        return _gc_string(proto, instruction.c)
    return None


def _result_table_constants(proto) -> list[dict[str, object]]:
    found: list[dict[str, object]] = []

    def visit(value: object, depth: int = 0) -> None:
        if depth > 8 or not isinstance(value, KTable):
            return
        for key, item in value.hash_entries:
            label = key.decode("utf-8", "strict") if isinstance(key, bytes) else key
            if isinstance(label, str) and RESULT_CONSTANT_RE.fullmatch(label):
                if isinstance(item, (int, float, bool)) and not isinstance(item, bool):
                    found.append({"name": label, "numeric_value": item})
            visit(item, depth + 1)
        for item in value.array:
            visit(item, depth + 1)

    for gc_index, constant in enumerate(proto.gc_constants):
        if isinstance(constant, KTable):
            before = len(found)
            visit(constant)
            for item in found[before:]:
                item["gc_constant_index"] = gc_index
    return found


def _numeric_literal(proto, instruction) -> int | float | None:
    if instruction.opcode == "KSHORT":
        return instruction.d - 0x10000 if instruction.d & 0x8000 else instruction.d
    if instruction.opcode == "KNUM" and instruction.d < len(proto.number_constants):
        value = proto.number_constants[instruction.d].value
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return value
    return None


def _focused_instruction_trace(
    proto_index: int,
    proto,
    child_prototype_links: dict[int, int],
) -> dict[str, object]:
    instructions: list[dict[str, object]] = []
    for instruction in proto.instructions:
        row: dict[str, object] = {
            "pc": instruction.pc,
            "byte_offset": instruction.byte_offset,
            "opcode": instruction.opcode,
            "a": instruction.a,
            "b": instruction.b,
            "c": instruction.c,
            "d": instruction.d,
        }
        value = _instruction_string(proto, instruction)
        safe = _safe_literal(value) if value is not None else None
        symbol = _symbol_literal(value, instruction.opcode)
        if safe is not None:
            row["literal"] = safe
        elif symbol is not None:
            row["literal"] = symbol
        number = _numeric_literal(proto, instruction)
        if isinstance(number, (int, float)):
            row["number"] = number
        if instruction.opcode == "FNEW":
            gc_index = len(proto.gc_constants) - 1 - instruction.d
            child_proto_index = child_prototype_links.get(gc_index)
            if child_proto_index is not None:
                row["child_constant_index"] = gc_index
                row["child_prototype_index"] = child_proto_index
        instructions.append(row)
    return {
        "prototype": proto_index,
        "parameter_count": proto.numparams,
        "register_count": proto.framesize,
        "instruction_count": len(proto.instructions),
        "instructions": instructions,
    }


def _resolve_child_prototype_links(dump: BytecodeDump) -> list[dict[int, int]] | None:
    """Resolve KChild constants from LuaJIT's serialized prototype stack order."""
    stack: list[int] = []
    links: list[dict[int, int]] = []
    for proto_index, proto in enumerate(dump.prototypes):
        proto_links: dict[int, int] = {}
        for gc_index, constant in enumerate(proto.gc_constants):
            if not isinstance(constant, KChild):
                continue
            if not stack:
                return None
            proto_links[gc_index] = stack.pop()
        links.append(proto_links)
        stack.append(proto_index)
    if len(stack) != 1:
        return None
    return links


def _parse_dump_with_nested(asset_name: str, data: bytes, limits: BytecodeLimits):
    """Parse every prototype while retaining inert child-prototype markers.

    The repository protocol parser rejects nested prototypes because its
    protocol assets do not need them. Business Lua modules do contain nested
    functions. This local parser preserves the same byte, instruction, and
    constant budgets, but returns the already-parsed prototype list so H05 can
    locate constants in closures without interpreting or executing bytecode.
    """
    if len(data) > limits.max_asset_bytes:
        raise BytecodeError(f"{asset_name or '<asset>'}: asset exceeds {limits.max_asset_bytes}")
    reader = _Reader(data, asset=asset_name)
    if reader.take(4, "LuaJIT signature/version") != b"\x1bLJ\x02":
        raise reader.fail("expected LuaJIT bytecode version 2", 0)
    dump_flags = reader.uleb()
    if dump_flags != 0x0A:
        raise reader.fail(f"unsupported dump flags 0x{dump_flags:x}; expected stripped FR2 0x0a", 4)

    prototypes = []
    budget = _Budget()
    saw_end = False
    while reader.pos < reader.end:
        length_at = reader.pos
        proto_length = reader.uleb()
        if proto_length == 0:
            saw_end = True
            break
        if len(prototypes) >= limits.max_prototypes:
            raise reader.fail("prototype count exceeds the limit", length_at)
        proto_end = reader.pos + proto_length
        if proto_end > reader.end:
            raise reader.fail("prototype length exceeds the remaining asset", length_at)
        proto_reader = _Reader(data, reader.pos, proto_end, asset=asset_name)
        if proto_length < 4:
            raise proto_reader.fail("prototype is shorter than its fixed header", reader.pos)
        proto_flags, numparams, framesize, upvalue_count = proto_reader.take(4, "prototype header")
        if proto_flags & ~0x0F:
            raise proto_reader.fail(f"unsupported prototype flags 0x{proto_flags:x}", reader.pos - 4)
        if framesize > limits.max_registers:
            raise proto_reader.fail("prototype frame exceeds the register limit", reader.pos - 2)
        if numparams > framesize:
            raise proto_reader.fail("parameter count exceeds frame size", reader.pos - 3)

        gc_count = proto_reader.uleb()
        number_count = proto_reader.uleb()
        instruction_count = proto_reader.uleb()
        if gc_count > limits.max_constants_per_proto or number_count > limits.max_constants_per_proto:
            raise proto_reader.fail("constant count exceeds the per-prototype limit")
        budget.add(
            "constants", gc_count + number_count, limits.max_constants_per_asset,
            proto_reader, length_at, "constant count",
        )
        if instruction_count > limits.max_instructions_per_proto:
            raise proto_reader.fail("instruction count exceeds the per-prototype limit")
        budget.add(
            "instructions", instruction_count, limits.max_instructions_per_asset,
            proto_reader, length_at, "instruction count",
        )

        code_offset = proto_reader.pos
        code_bytes = proto_reader.take(instruction_count * 4, "bytecode instructions")
        instructions = []
        for pc in range(instruction_count):
            word = int.from_bytes(code_bytes[pc * 4 : pc * 4 + 4], "little")
            opcode_index = word & 0xFF
            if opcode_index >= len(OPCODE_NAMES):
                raise proto_reader.fail("unknown opcode number", code_offset + pc * 4)
            instructions.append(
                Instruction(
                    pc=pc,
                    byte_offset=code_offset + pc * 4,
                    opcode=OPCODE_NAMES[opcode_index],
                    a=(word >> 8) & 0xFF,
                    b=(word >> 24) & 0xFF,
                    c=(word >> 16) & 0xFF,
                    d=(word >> 16) & 0xFFFF,
                )
            )
        proto_reader.take(upvalue_count * 2, "upvalue descriptors")
        gc_constants = tuple(_read_kgc(proto_reader, limits, budget) for _ in range(gc_count))
        number_constants = tuple(_read_knumber(proto_reader) for _ in range(number_count))
        if proto_reader.pos != proto_end:
            raise proto_reader.fail("prototype size mismatch", proto_reader.pos)
        prototypes.append(
            Prototype(
                flags=proto_flags,
                numparams=numparams,
                framesize=framesize,
                upvalue_count=upvalue_count,
                code_offset=code_offset,
                instructions=tuple(instructions),
                gc_constants=gc_constants,
                number_constants=number_constants,
            )
        )
        reader.pos = proto_end

    if not saw_end:
        raise reader.fail("missing zero-length prototype terminator")
    if reader.pos != reader.end:
        raise reader.fail("trailing data after prototype terminator")
    if not prototypes:
        raise reader.fail("dump contains no prototypes")
    return BytecodeDump(dump_flags, tuple(prototypes))


def _object_marker_offsets(blocks, block_ranges, node, obj) -> dict[bytes, list[int]]:
    start = node.offset + obj.byte_start
    end = start + obj.byte_size
    hits: dict[bytes, list[int]] = {}
    for block, (block_start, block_end) in zip(blocks, block_ranges, strict=True):
        if block_start <= start and end <= block_end:
            local_start = start - block_start
            local_end = end - block_start
            for marker in RAW_MARKERS:
                first = block.find(marker, local_start, local_end)
                if first >= 0:
                    offsets = [first - local_start]
                    while len(offsets) < 32:
                        next_at = block.find(marker, first + len(marker), local_end)
                        if next_at < 0:
                            break
                        offsets.append(next_at - local_start)
                        first = next_at
                    hits[marker] = offsets
            return hits

    # A rare cross-block SerializedFile node uses the existing bounded copy
    # path; only this one TextAsset object's byte window is materialized.
    object_bytes = bytes(obj.byte_size)
    written = 0
    for block, (block_start, block_end) in zip(blocks, block_ranges, strict=True):
        overlap_start = max(start, block_start)
        overlap_end = min(end, block_end)
        if overlap_start >= overlap_end:
            continue
        take = overlap_end - overlap_start
        target = overlap_start - start
        source = overlap_start - block_start
        object_bytes = object_bytes[:target] + bytes(block[source : source + take]) + object_bytes[target + take :]
        written += take
    if written != obj.byte_size:
        return hits
    for marker in RAW_MARKERS:
        first = object_bytes.find(marker)
        if first >= 0:
            offsets = [first]
            while len(offsets) < 32:
                next_at = object_bytes.find(marker, first + len(marker))
                if next_at < 0:
                    break
                offsets.append(next_at)
                first = next_at
            hits[marker] = offsets
    return hits


def _script_marker_hits(script: bytes) -> tuple[dict[str, list[int]], list[str]]:
    markers: dict[str, list[int]] = {}
    for marker in RAW_MARKERS:
        offsets: list[int] = []
        start = 0
        while len(offsets) < 32:
            found = script.find(marker, start)
            if found < 0:
                break
            offsets.append(found)
            start = found + len(marker)
        if offsets:
            markers[marker.decode("ascii")] = offsets
    urls = []
    for match in RAW_URL_RE.finditer(script):
        try:
            safe = _safe_literal(match.group().decode("ascii", "strict"))
        except UnicodeDecodeError:
            continue
        if safe is not None:
            urls.append(safe)
    return markers, sorted(set(urls))


def _analyze_bytecode(asset_name: str, script: bytes) -> dict[str, object]:
    dump = _parse_dump_with_nested(asset_name, script, BytecodeLimits())
    child_links = _resolve_child_prototype_links(dump)
    result: dict[str, object] = {
        "prototype_count": len(dump.prototypes),
        "prototype_instruction_counts": [len(proto.instructions) for proto in dump.prototypes],
        "literal_references": [],
        "command_literal_contexts": [],
        "branch_field_contexts": [],
        "identifier_references": [],
        "result_table_constants": [],
        "parse_mode": "stripped-LuaJIT-bytecode-structure-only",
    }
    if child_links is not None:
        result["child_prototype_links"] = [
            {
                "parent_prototype": parent_index,
                "child_links": [
                    {"gc_constant_index": gc_index, "child_prototype": child_index}
                    for gc_index, child_index in sorted(proto_links.items())
                ],
            }
            for parent_index, proto_links in enumerate(child_links)
            if proto_links
        ]
    literals: list[dict[str, object]] = []
    command_contexts: list[dict[str, object]] = []
    branch_contexts: list[dict[str, object]] = []
    identifier_references: list[dict[str, object]] = []
    result_constants: list[dict[str, object]] = []

    for proto_index, proto in enumerate(dump.prototypes):
        for item in _result_table_constants(proto):
            result_constants.append({"prototype": proto_index, **item})
        constants: set[str] = set()
        for value in proto.gc_constants:
            for item in _flatten_strings(value):
                safe = _safe_literal(item)
                if safe is not None:
                    constants.add(safe)

        for position, instruction in enumerate(proto.instructions):
            value = _instruction_string(proto, instruction)
            safe = _safe_literal(value) if value is not None else None
            symbol = _symbol_literal(value, instruction.opcode)
            if symbol is not None:
                identifier_references.append(
                    {
                        "prototype": proto_index,
                        "pc": instruction.pc,
                        "byte_offset": instruction.byte_offset,
                        "opcode": instruction.opcode,
                        "register": instruction.a,
                        "symbol": symbol,
                    }
                )
            if safe is not None or symbol is not None:
                literals.append(
                    {
                        "prototype": proto_index,
                        "pc": instruction.pc,
                        "byte_offset": instruction.byte_offset,
                        "opcode": instruction.opcode,
                        "register": instruction.a,
                        "literal": safe if safe is not None else symbol,
                    }
                )

            if value is not None and value.casefold() in BRANCH_NAMES:
                start = max(0, position - 6)
                stop = min(len(proto.instructions), position + 7)
                context = []
                for nearby in proto.instructions[start:stop]:
                    nearby_string = _instruction_string(proto, nearby)
                    nearby_safe = _safe_literal(nearby_string) if nearby_string is not None else None
                    nearby_symbol = _symbol_literal(nearby_string, nearby.opcode)
                    nearby_number = _numeric_literal(proto, nearby)
                    row: dict[str, object] = {
                        "pc": nearby.pc,
                        "byte_offset": nearby.byte_offset,
                        "opcode": nearby.opcode,
                        "a": nearby.a,
                        "b": nearby.b,
                        "c": nearby.c,
                        "d": nearby.d,
                    }
                    if nearby_safe is not None:
                        row["literal"] = nearby_safe
                    elif nearby_symbol is not None:
                        row["literal"] = nearby_symbol
                    if isinstance(nearby_number, (int, float)):
                        row["number"] = nearby_number
                    context.append(row)
                branch_contexts.append(
                    {
                        "prototype": proto_index,
                        "pc": instruction.pc,
                        "byte_offset": instruction.byte_offset,
                        "field_or_symbol": value,
                        "context": context,
                    }
                )

            number = _numeric_literal(proto, instruction)
            if isinstance(number, (int, float)) and number in COMMAND_IDS:
                start = max(0, position - 8)
                stop = min(len(proto.instructions), position + 9)
                context = []
                for nearby in proto.instructions[start:stop]:
                    nearby_string = _instruction_string(proto, nearby)
                    nearby_safe = _safe_literal(nearby_string) if nearby_string is not None else None
                    nearby_symbol = _symbol_literal(nearby_string, nearby.opcode)
                    nearby_number = _numeric_literal(proto, nearby)
                    row: dict[str, object] = {
                        "pc": nearby.pc,
                        "byte_offset": nearby.byte_offset,
                        "opcode": nearby.opcode,
                        "a": nearby.a,
                        "b": nearby.b,
                        "c": nearby.c,
                        "d": nearby.d,
                    }
                    if nearby_safe is not None:
                        row["literal"] = nearby_safe
                    elif nearby_symbol is not None:
                        row["literal"] = nearby_symbol
                    if isinstance(nearby_number, (int, float)):
                        row["number"] = nearby_number
                    context.append(row)
                command_contexts.append(
                    {
                        "prototype": proto_index,
                        "pc": instruction.pc,
                        "byte_offset": instruction.byte_offset,
                        "command_id": int(number),
                        "context": context,
                    }
                )

        # Include table-literal field names and API constants only after filtering.
        if constants:
            result.setdefault("filtered_constant_literals", []).append(
                {"prototype": proto_index, "values": sorted(constants)}
            )

    result["literal_references"] = literals
    result["command_literal_contexts"] = command_contexts
    result["branch_field_contexts"] = branch_contexts
    result["identifier_references"] = identifier_references
    result["result_table_constants"] = result_constants
    trace_prototypes = FOCUSED_TRACE_PROTOTYPES.get(asset_name)
    if trace_prototypes:
        result["focused_instruction_traces"] = [
            _focused_instruction_trace(
                proto_index,
                proto,
                child_links[proto_index] if child_links is not None else {},
            )
            for proto_index, proto in enumerate(dump.prototypes)
            if proto_index in trace_prototypes
        ]
    return result


def extract_inventory(bundle_path: Path, expected_sha256: str) -> dict[str, object]:
    limits = unity_extract.ExtractionLimits()
    raw, bundle_sha256 = unity_extract._read_regular_file(bundle_path, limits)
    if bundle_sha256 != expected_sha256:
        raise ValueError("source bundle SHA-256 did not match the expected fingerprint")

    (
        raw_view,
        player_version,
        unity_version,
        unityfs_version,
        prefix_size,
        archive_flags,
        _content_hash,
        blocks,
        nodes,
        _compressed_bytes,
        _total_uncompressed_bytes,
        _metadata_offset,
        total_block_io_bytes,
    ) = unity_extract._preflight_unityfs(raw, limits)

    bundle_view = raw_view[prefix_size:]
    decompressed_blocks: list[bytes | bytearray] = []
    block_ranges: list[tuple[int, int]] = []
    try:
        logical_offset = 0
        for index, block in enumerate(blocks):
            if len(blocks) > 1 and block.uncompressed_size > 64 * 1024 * 1024:
                raise ValueError("multi-block input exceeded the existing parser's per-block bound")
            compressed_view = bundle_view[
                block.compressed_offset : block.compressed_offset + block.compressed_size
            ]
            data_block = unity_extract._decompress_block(
                compressed_view,
                block.uncompressed_size,
                block.flags & 0x3F,
                limits,
                what=f"UnityFS data block {index}",
            )
            start = logical_offset
            logical_offset += len(data_block)
            decompressed_blocks.append(data_block)
            block_ranges.append((start, logical_offset))
        data_uncompressed_bytes = sum(block.uncompressed_size for block in blocks)
        if logical_offset != data_uncompressed_bytes:
            raise ValueError("decompressed data size did not match the UnityFS block table")

        aggregate = {
            "objects": 0,
            "text_assets": 0,
            "script_types": 0,
            "external_files": 0,
            "ref_types": 0,
            "type_tree_nodes": 0,
        }
        assets: list[dict[str, object]] = []
        total_text_assets = 0
        serialized_reports: list[dict[str, object]] = []
        for node in nodes:
            node_view = unity_extract._slice_node(decompressed_blocks, block_ranges, node, limits)
            try:
                serialized = unity_extract._preflight_serialized_file(
                    node_view,
                    entry_name=node.path,
                    limits=limits,
                    aggregate=aggregate,
                )
                if serialized.unity_version != unity_version:
                    raise ValueError("SerializedFile Unity version differed from UnityFS header")
                total_text_assets += serialized.text_asset_count
                serialized_reports.append(
                    {
                        "entry_name": node.path,
                        "unity_version": serialized.unity_version,
                        "format_version": serialized.format_version,
                        "object_count": serialized.object_count,
                        "text_asset_count": serialized.text_asset_count,
                    }
                )

                for obj in serialized.objects:
                    if obj.class_id != TEXT_ASSET_CLASS_ID:
                        continue
                    type_info = serialized.types[obj.type_id]
                    if type_info.tree is None:
                        raise ValueError("TextAsset object had no validated type tree")
                    asset_name, _ = unity_extract._parse_text_asset(
                        node_view,
                        obj,
                        type_info.tree,
                        entry_name=node.path,
                        limits=limits,
                        capture_script=False,
                    )
                    candidate = _candidate_name(asset_name)
                    object_markers = _object_marker_offsets(
                        decompressed_blocks,
                        block_ranges,
                        node,
                        obj,
                    )
                    if not candidate and not object_markers:
                        continue
                    name_again, script = unity_extract._parse_text_asset(
                        node_view,
                        obj,
                        type_info.tree,
                        entry_name=node.path,
                        limits=limits,
                        capture_script=True,
                    )
                    if name_again != asset_name or script is None:
                        raise ValueError("candidate TextAsset changed between bounded parsing passes")
                    marker_hits, url_literals = _script_marker_hits(script)
                    if not candidate and not marker_hits and not url_literals:
                        continue
                    item: dict[str, object] = {
                        "name": asset_name,
                        "entry_name": node.path,
                        "path_id": obj.path_id,
                        "object_byte_start": obj.byte_start,
                        "object_byte_size": obj.byte_size,
                        "bundle_uncompressed_byte_start": node.offset + obj.byte_start,
                        "script_bytes": len(script),
                        "script_sha256": hashlib.sha256(script).hexdigest(),
                        "is_luajit_v2": script.startswith(b"\x1bLJ\x02"),
                        "search_marker_offsets": marker_hits,
                        "sanitized_url_literals": url_literals,
                    }
                    if item["is_luajit_v2"]:
                        try:
                            item["bytecode"] = _analyze_bytecode(asset_name, script)
                        except BytecodeError as exc:
                            item["bytecode_error"] = str(exc)[:240]
                    assets.append(item)
            finally:
                node_view.release()

        return {
            "format": "h05-current-client-static-v1",
            "source": {
                "path": str(bundle_path),
                "bytes": len(raw),
                "sha256": bundle_sha256,
                "expected_sha256_verified": True,
            },
            "bundle": {
                "player_version": player_version,
                "unity_version": unity_version,
                "unityfs_version": unityfs_version,
                "archive_flags": archive_flags,
                "node_count": len(nodes),
                "serialized_files": serialized_reports,
                "text_asset_count": total_text_assets,
                "candidate_asset_count": len(assets),
                "data_block_uncompressed_bytes": data_uncompressed_bytes,
                "charged_block_io_bytes": total_block_io_bytes,
            },
            "scope": {
                "lua_execution": False,
                "client_launch": False,
                "packet_capture_read": False,
                "string_sanitization": "Only URL scheme/host/path without query or fragment, HTTP method verbs, selected field names, relevant module/API identifiers, and endpoint-like domains/paths are retained.",
            },
            "assets": sorted(assets, key=lambda row: str(row["name"]).casefold()),
        }
    finally:
        bundle_view.release()
        raw_view.release()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True, help="current client's scripts bundle")
    parser.add_argument("--expected-sha256", required=True, help="expected SHA-256 of --bundle")
    parser.add_argument("--output", type=Path, required=True, help="new report path under ignored qa/h05")
    args = parser.parse_args()

    output_root = (REPO / "qa" / "h05").resolve()
    output_path = args.output.resolve()
    if output_path != output_root and output_root not in output_path.parents:
        parser.error("output must be inside the ignored qa/h05 directory")
    if output_path.exists():
        parser.error("output already exists; choose a new path")

    report = extract_inventory(args.bundle, args.expected_sha256)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with output_path.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, indent=2, sort_keys=True)
            stream.write("\n")
    except FileExistsError:
        parser.error("output already exists; choose a new path")
    print(f"wrote {output_path}")
    print(f"source sha256 {report['source']['sha256']}")
    print(f"text assets {report['bundle']['text_asset_count']}; candidate assets {report['bundle']['candidate_asset_count']}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
