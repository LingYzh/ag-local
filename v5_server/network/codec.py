"""Bounded, presence-preserving protobuf codec for an explicitly hashed static IR.

Unknown fields are rejected. Defaults are never materialized. Singular embedded
messages merge before required-field validation; repeated messages remain separate.
This module has no network, account, session or header-sequence behavior.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import struct
import zlib
from dataclasses import dataclass
from types import MappingProxyType


class CodecError(ValueError):
    pass


@dataclass(frozen=True)
class Limits:
    bytes: int = 1024 * 1024
    fields: int = 100_000
    depth: int = 32


@dataclass(frozen=True)
class Field:
    name: str
    number: int
    type: str
    label: str
    ref: str | None


WIRE = {"bool": 0, "int32": 0, "int64": 0, "uint32": 0, "uint64": 0,
        "sint32": 0, "sint64": 0, "fixed64": 1, "sfixed64": 1, "double": 1,
        "string": 2, "bytes": 2, "message": 2, "fixed32": 5, "sfixed32": 5, "float": 5}


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise CodecError("duplicate JSON key")
        result[key] = value
    return result


_ONE_BYTE_VARINTS = tuple(bytes([i]) for i in range(128))


def _varint(value: int) -> bytes:
    if 0 <= value < 128:
        return _ONE_BYTE_VARINTS[value]
    result = bytearray()
    while value > 127:
        result.append((value & 127) | 128)
        value >>= 7
    result.append(value)
    return bytes(result)


def _read_varint(data: bytes, offset: int):
    value = 0
    for index in range(10):
        if offset >= len(data):
            raise CodecError("truncated varint")
        byte = data[offset]
        offset += 1
        if index == 9 and byte > 1:
            raise CodecError("varint exceeds uint64")
        value |= (byte & 127) << (7 * index)
        if byte < 128:
            return value, offset
    raise CodecError("unterminated varint")


def _integer(value, bits, signed):
    if type(value) is not int:
        raise CodecError("integer value required")
    lower = -(1 << (bits - 1)) if signed else 0
    upper = (1 << (bits - (1 if signed else 0))) - 1
    if not lower <= value <= upper:
        raise CodecError("integer out of range")
    return value


class Codec:
    def __init__(self, ir: bytes, expected_sha256: str, limits: Limits = Limits()):
        if hashlib.sha256(ir).hexdigest() != expected_sha256:
            raise CodecError("schema hash mismatch")
        if len(ir) > 32 * 1024 * 1024:
            raise CodecError("schema too large")
        if any(type(n) is not int or n < 1 for n in (limits.bytes, limits.fields, limits.depth)):
            raise CodecError("invalid limits")
        try:
            source = json.loads(ir, object_pairs_hook=_pairs,
                                parse_constant=lambda _: (_ for _ in ()).throw(CodecError("invalid JSON number")))
            messages = {}
            for item in source["messages"]:
                name = item["name"]
                if (not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+", name)
                        or name in messages):
                    raise CodecError("invalid qualified message name")
                numbers, names, fields = set(), set(), []
                for raw in item["fields"]:
                    field = Field(*(raw[k] for k in ("name", "number", "type", "label", "ref")))
                    if (not isinstance(field.name, str) or not field.name or
                            type(field.number) is not int or not 1 <= field.number <= (1 << 29) - 1 or
                            19000 <= field.number <= 19999 or field.number in numbers or field.name in names or
                            field.type not in WIRE or field.label not in {"required", "optional", "repeated"} or
                            (field.type == "message") != isinstance(field.ref, str)):
                        raise CodecError("invalid field descriptor")
                    numbers.add(field.number)
                    names.add(field.name)
                    fields.append(field)
                messages[name] = tuple(sorted(fields, key=lambda f: f.number))
            if not messages or any(f.ref not in messages for fs in messages.values() for f in fs if f.ref):
                raise CodecError("unresolved message reference")
        except (KeyError, TypeError, ValueError, RecursionError) as error:
            raise CodecError("invalid schema") from error
        self.messages = MappingProxyType(messages)
        self._field_names = {}
        self.limits = limits
        self.schema_sha256 = expected_sha256

    def _fields(self, name):
        try:
            return self.messages[name]
        except KeyError:
            raise CodecError("unknown qualified message") from None

    def _budget(self, budget, depth):
        budget[0] += 1
        if budget[0] > self.limits.fields or depth > self.limits.depth:
            raise CodecError("field/depth budget exceeded")

    def _validate(self, name, values, depth=0):
        if depth > self.limits.depth or not isinstance(values, dict):
            raise CodecError("invalid message/depth")
        fields = self._fields(name)
        # Schema extensions replace field tuples on a shallow codec clone.
        # Cache by the tuple used for this message, including on those clones.
        entry = self._field_names.get(name)
        if entry is None or entry[0] is not fields:
            entry = (fields, frozenset(f.name for f in fields))
            self._field_names[name] = entry
        if not entry[1].issuperset(values):
            raise CodecError("unknown field")
        for f in fields:
            if f.name not in values:
                if f.label == "required":
                    raise CodecError("required field absent: " + f.name)
                continue
            v = values[f.name]
            if f.label == "repeated" and not isinstance(v, list):
                raise CodecError("repeated field requires list")
            if f.ref:
                for child in v if f.label == "repeated" else [v]:
                    self._validate(f.ref, child, depth + 1)

    def encode(self, name: str, values: dict) -> bytes:
        self._validate(name, values)
        return self._encode(name, values, [0], 0)

    def _encode(self, name, values, budget, depth):
        result = bytearray()
        for f in self._fields(name):
            if f.name not in values:
                continue
            for value in values[f.name] if f.label == "repeated" else [values[f.name]]:
                self._budget(budget, depth)
                raw = self._encode_scalar(f, value, budget, depth)
                result.extend(_varint((f.number << 3) | WIRE[f.type]))
                if WIRE[f.type] == 2:
                    result.extend(_varint(len(raw)))
                result.extend(raw)
                if len(result) > self.limits.bytes:
                    raise CodecError("message byte budget exceeded")
        return bytes(result)

    def _encode_scalar(self, f, value, budget, depth):
        t = f.type
        if t == "message":
            return self._encode(f.ref, value, budget, depth + 1)
        if t == "uint32":
            if type(value) is not int:
                raise CodecError("integer value required")
            if not 0 <= value <= 0xffffffff:
                raise CodecError("integer out of range")
            return _varint(value)
        if t == "string":
            if not isinstance(value, str):
                raise CodecError("string required")
            try:
                return value.encode("utf-8", errors="strict")
            except UnicodeError:
                raise CodecError("invalid UTF-8") from None
        if t == "bytes":
            if type(value) is not bytes:
                raise CodecError("bytes required")
            return value
        if t == "bool":
            if type(value) is not bool:
                raise CodecError("boolean required")
            return bytes([int(value)])
        if t in {"float", "double"}:
            try:
                finite = type(value) in (float, int) and math.isfinite(value)
            except OverflowError:
                finite = False
            if not finite:
                raise CodecError("finite numeric value required")
            try:
                return struct.pack("<f" if t == "float" else "<d", value)
            except (OverflowError, struct.error):
                raise CodecError("floating point out of range") from None
        bits = 64 if "64" in t else 32
        signed = t.startswith(("int", "sint", "sfixed"))
        value = _integer(value, bits, signed)
        if "fixed" in t:
            return value.to_bytes(bits // 8, "little", signed=signed)
        if t.startswith("sint"):
            value = (value << 1) ^ (value >> (bits - 1))
        return _varint(value & ((1 << 64) - 1))

    def decode(self, name: str, data: bytes) -> dict:
        if type(data) is not bytes or len(data) > self.limits.bytes:
            raise CodecError("message byte budget exceeded")
        result = self._decode(name, data, [0], 0)
        if name == 'p89_pb.cs_89806':
            # The client's Mode 4 ResetAll sends only activity_id.
            result.setdefault('stage_id', 0)
        self._validate(name, result)
        return result

    def _decode(self, name, data, budget, depth):
        if depth > self.limits.depth:
            raise CodecError("depth budget exceeded")
        by_number = {f.number: f for f in self._fields(name)}
        values, offset = {}, 0
        while offset < len(data):
            tag, offset = _read_varint(data, offset)
            f = by_number.get(tag >> 3)
            wire = tag & 7
            if f is None:
                raise CodecError("unknown field")
            self._budget(budget, depth)
            if wire == 2 and f.label == "repeated" and WIRE[f.type] in (0, 1, 5):
                raw, offset = self._payload(data, offset)
                values.setdefault(f.name, [])
                pos = 0
                while pos < len(raw):
                    self._budget(budget, depth)
                    value, pos = self._decode_scalar(f, raw, pos, budget, depth)
                    values.setdefault(f.name, []).append(value)
                continue
            if wire != WIRE[f.type]:
                raise CodecError("wire type mismatch")
            value, offset = self._decode_scalar(f, data, offset, budget, depth)
            if f.label == "repeated":
                values.setdefault(f.name, []).append(value)
            elif f.type == "message" and f.name in values:
                self._merge(f.ref, values[f.name], value)
            else:
                values[f.name] = value
        return values

    def _merge(self, name, target, other):
        fields = {f.name: f for f in self._fields(name)}
        for key, value in other.items():
            f = fields[key]
            if f.label == "repeated":
                target.setdefault(key, []).extend(value)
            elif f.ref and key in target:
                self._merge(f.ref, target[key], value)
            else:
                target[key] = value

    @staticmethod
    def _payload(data, offset):
        size, offset = _read_varint(data, offset)
        end = offset + size
        if end > len(data):
            raise CodecError("truncated length-delimited field")
        return data[offset:end], end

    def _decode_scalar(self, f, data, offset, budget, depth):
        t = f.type
        wire = WIRE[t]
        if wire == 2:
            raw, offset = self._payload(data, offset)
            if t == "message":
                return self._decode(f.ref, raw, budget, depth + 1), offset
            if t == "bytes":
                return raw, offset
            try:
                return raw.decode("utf-8", errors="strict"), offset
            except UnicodeError:
                raise CodecError("invalid UTF-8") from None
        if wire in (1, 5):
            size = 8 if wire == 1 else 4
            end = offset + size
            if end > len(data):
                raise CodecError("truncated fixed field")
            raw = data[offset:end]
            if t in {"float", "double"}:
                value = struct.unpack("<f" if size == 4 else "<d", raw)[0]
                if not math.isfinite(value):
                    raise CodecError("nonfinite float")
            else:
                value = int.from_bytes(raw, "little", signed=t.startswith("s"))
            return value, end
        value, offset = _read_varint(data, offset)
        bits = 64 if "64" in t else 32
        if t == "bool":
            return bool(value), offset
        if t.startswith("sint"):
            if value >= 1 << bits:
                raise CodecError("zigzag out of range")
            return (value >> 1) ^ -(value & 1), offset
        if t.startswith("uint"):
            return _integer(value, bits, False), offset
        value &= (1 << bits) - 1
        return value - (1 << bits) if value >= 1 << (bits - 1) else value, offset


def decode_body(flag: int, body: bytes, limit: int = 1024 * 1024) -> bytes:
    """Flag 1 is one complete zlib stream, with no unused or trailing input."""
    if type(flag) is not int or flag not in (0, 1) or type(body) is not bytes or limit < 1:
        raise CodecError("invalid compression contract")
    if len(body) > limit:
        raise CodecError("compressed input budget exceeded")
    if flag == 0:
        return body
    try:
        decoder = zlib.decompressobj()
        result = decoder.decompress(body, limit + 1)
        if len(result) > limit or decoder.unconsumed_tail or not decoder.eof or decoder.unused_data:
            raise CodecError("incomplete, trailing or oversized zlib stream")
        return result
    except zlib.error:
        raise CodecError("invalid zlib stream") from None
