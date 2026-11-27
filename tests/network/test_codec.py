import hashlib
from copy import copy
import json
from pathlib import Path
import struct
import unittest
import zlib
from types import MappingProxyType

from v5_server.network.codec import Codec, CodecError, Field, Limits, decode_body


def field(name, number, type_, label="optional", ref=None):
    return dict(name=name, number=number, type=type_, label=label, ref=ref)


def codec(messages, limits=Limits()):
    raw = json.dumps({"messages": messages}).encode()
    return Codec(raw, hashlib.sha256(raw).hexdigest(), limits)


def msg(name, *fields):
    return {"name": name, "fields": list(fields)}


class CodecTests(unittest.TestCase):
    def test_extension_and_base_codec_validate_their_own_field_names(self):
        base = codec([msg("test.root", field("n", 1, "uint32"))])
        self.assertEqual(base.encode("test.root", {"n": 1}), b"\x08\x01")
        extended = copy(base)
        extended.messages = MappingProxyType({
            "test.root": (*base.messages["test.root"], Field("extra", 2, "uint32", "optional", None)),
        })
        for _ in range(2):
            self.assertEqual(extended.encode("test.root", {"extra": 7}), b"\x10\x07")
            with self.assertRaisesRegex(CodecError, "unknown field"):
                base.encode("test.root", {"extra": 7})

    def setUp(self):
        self.codec = codec([
            msg("test.root", field("n", 1, "uint64", "required"),
                field("s", 2, "string"), field("child", 3, "message", ref="test.child"),
                field("children", 4, "message", "repeated", "test.child"),
                field("nums", 5, "uint32", "repeated")),
            msg("test.child", field("a", 1, "uint32", "required"),
                field("b", 2, "uint32", "required")), msg("test.empty")])

    def test_presence(self):
        self.assertEqual(self.codec.decode("test.root", b"\x08\x00\x12\x00"), {"n": 0, "s": ""})
        self.assertEqual(self.codec.encode("test.empty", {}), b"")
        for value in ({}, {"n": None}, {"n": True}, {"n": -1}, {"n": 1 << 64}, {"n": 0, "bogus": 0}):
            with self.subTest(value=value), self.assertRaises(CodecError):
                self.codec.encode("test.root", value)
        with self.assertRaises(CodecError):
            self.codec.decode("test.root", b"")

    def test_uint64_exact(self):
        value = {"n": (1 << 64) - 1}
        self.assertEqual(self.codec.decode("test.root", self.codec.encode("test.root", value)), value)

    def test_nested_merge(self):
        data = b"\x08\x00\x1a\x02\x08\x01\x1a\x02\x10\x02"
        self.assertEqual(self.codec.decode("test.root", data), {"n": 0, "child": {"a": 1, "b": 2}})
        with self.assertRaises(CodecError):
            self.codec.decode("test.root", data.replace(b"\x1a", b"\x22"))

    def test_repeated_messages(self):
        value = {"n": 0, "children": [{"a": 1, "b": 2}, {"a": 3, "b": 4}]}
        self.assertEqual(self.codec.decode("test.root", self.codec.encode("test.root", value)), value)

    def test_packed_mixed(self):
        self.assertEqual(self.codec.decode("test.root", b"\x08\x00\x2a\x02\x01\x02\x28\x03"),
                         {"n": 0, "nums": [1, 2, 3]})
        self.assertEqual(self.codec.decode("test.root", b"\x08\x00\x2a\x00"), {"n": 0, "nums": []})

    def test_malformed(self):
        for raw in (b"\x08", b"\x08" + b"\xff" * 10, b"\x08" + b"\x80" * 10,
                    b"\x08\x00\x12\x03a", b"\x08\x00\x12\x01\xff", b"\x00\x00",
                    b"\x08\x00\x30\x00", b"\x0a\x00", b"\x0b", b"\x0c"):
            with self.subTest(raw=raw), self.assertRaises(CodecError):
                self.codec.decode("test.root", raw)

    def test_scalar_boundaries(self):
        values = {"int32": [-(1 << 31), (1 << 31) - 1], "int64": [-(1 << 63), (1 << 63) - 1],
                  "uint32": [0, (1 << 32) - 1], "uint64": [0, (1 << 64) - 1],
                  "sint32": [-(1 << 31), (1 << 31) - 1], "sint64": [-(1 << 63), (1 << 63) - 1],
                  "fixed32": [0, (1 << 32) - 1], "fixed64": [0, (1 << 64) - 1],
                  "sfixed32": [-(1 << 31), (1 << 31) - 1], "sfixed64": [-(1 << 63), (1 << 63) - 1],
                  "float": [0.5], "double": [0.5], "bool": [False, True], "string": ["汉字", ""],
                  "bytes": [b"\xff\x00", b""]}
        for type_, samples in values.items():
            c = codec([msg("test.value", field("v", 1, type_))])
            for value in samples:
                with self.subTest(type=type_, value=value):
                    self.assertEqual(c.decode("test.value", c.encode("test.value", {"v": value})), {"v": value})

    def test_nonfinite_rejected(self):
        for type_, pack in (("float", "f"), ("double", "d")):
            c = codec([msg("test.value", field("v", 1, type_))])
            for value in (float("inf"), float("nan"), 10 ** 1000):
                with self.assertRaises(CodecError):
                    c.encode("test.value", {"v": value})
            with self.assertRaises(CodecError):
                c.decode("test.value", bytes([13 if pack == "f" else 9]) + struct.pack("<" + pack, float("inf")))

    def test_schema_rejections(self):
        bad = [msg("bare"), msg("test.a", field("a", 1, "message", ref="test.missing")),
               msg("test.a", field("a", 1, "uint32"), field("b", 1, "uint32")),
               msg("test.a", field("a", 19000, "uint32")), msg("test.a", field("a", 1, "enum"))]
        for m in bad:
            with self.assertRaises(CodecError):
                codec([m])
        with self.assertRaises(CodecError):
            Codec(b"{}", "0" * 64)
        raw = b'{"messages":[],"messages":[]}'
        with self.assertRaises(CodecError):
            Codec(raw, hashlib.sha256(raw).hexdigest())
        with self.assertRaises(CodecError):
            self.codec.encode("root", {"n": 0})

    def test_limits(self):
        c = codec([msg("test.r", field("v", 1, "uint32", "repeated"))], Limits(fields=2))
        for operation in (lambda: c.encode("test.r", {"v": [1, 2, 3]}),
                          lambda: c.decode("test.r", b"\x08\x01\x08\x02\x08\x03")):
            with self.assertRaises(CodecError):
                operation()
        c = codec([msg("test.r", field("v", 1, "bytes"))], Limits(bytes=4))
        with self.assertRaises(CodecError):
            c.encode("test.r", {"v": b"1234"})
        c = codec([msg("test.r", field("v", 1, "message", ref="test.r"))], Limits(depth=2))
        for operation in (lambda: c.encode("test.r", {"v": {"v": {"v": {}}}}),
                          lambda: c.decode("test.r", b"\x0a\x04\x0a\x02\x0a\x00")):
            with self.assertRaises(CodecError):
                operation()

    def test_current_ir_target_messages(self):
        path = Path(__file__).resolve().parents[2] / "v5_server/artifacts/app307-resource321-static/schema.json"
        c = Codec(path.read_bytes(), "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0")
        samples = {
            "cs_10038": dict(channel_id=0, account="local-test", timestamp=1, token="synthetic", app_id="synthetic"),
            "sc_10039": dict(result=0, server_id=1, ip="127.0.0.1", port=8105,
                             user_id=(1 << 63) + 17, gstoken="synthetic", timestamp=1),
            "cs_10042": dict(channel_id=0, server_id=1, account="local-test", user_id=1,
                             timestamp=1, gstoken="synthetic", type=1, client_vs="307", resource_vs="321"),
            "sc_10043": dict(result=0, register_timestamp=1, timestamp=1, verify_timestamp=1, uid_sign="synthetic"),
            "cs_10200": {}}
        for name, sample in samples.items():
            with self.subTest(message=name):
                self.assertEqual(c.decode("p10_pb." + name, c.encode("p10_pb." + name, sample)), sample)

    def test_compression_contract(self):
        raw = b"x\x9c-not-a-zlib-stream"
        self.assertEqual(decode_body(0, raw), raw)
        self.assertEqual(decode_body(1, zlib.compress(b"abc")), b"abc")
        for flag, data, limit in ((1, raw, 100), (1, zlib.compress(b"abc")[:-1], 100),
                                  (1, zlib.compress(b"abc") + b"x", 100),
                                  (1, zlib.compress(b"a" * 10000), 100), (2, b"", 100)):
            with self.subTest(flag=flag), self.assertRaises(CodecError):
                decode_body(flag, data, limit)
