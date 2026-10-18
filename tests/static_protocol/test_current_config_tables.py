"""The literal reader must preserve Lua indices and refuse executable chunks."""
import struct
import unittest

from tools.research.current_config_tables import plain, read_constant_return
from v5_server.tools.static_protocol.bytecode import OPCODE_NAMES


def uleb(value):
    data = bytearray()
    while value >= 128:
        data.append((value & 127) | 128)
        value >>= 7
    data.append(value)
    return bytes(data)


def instruction(op, a=0, b=0, c=0, d=None):
    operand = (c << 16) | (b << 24) if d is None else (d & 65535) << 16
    return OPCODE_NAMES.index(op) | (a << 8) | operand


def chunk(words):
    proto = bytes((0, 0, 4, 0)) + uleb(0) + uleb(0) + uleb(len(words))
    proto += b"".join(struct.pack("<I", word) for word in words)
    return b"\x1bLJ\x02\x0a" + uleb(len(proto)) + proto + b"\0"


class LiteralConfigTests(unittest.TestCase):
    def test_integer_indices_are_one_based_and_signed_constants_are_preserved(self):
        raw = chunk([instruction("TNEW"), instruction("KSHORT", a=1, d=1084),
                     instruction("TSETB", a=1, b=0, c=1), instruction("KSHORT", a=1, d=-1),
                     instruction("TSETB", a=1, b=0, c=2), instruction("RET1", a=0)])
        self.assertEqual(plain(read_constant_return("synthetic.lua", raw)), [1084, -1])

    def test_non_contiguous_integer_keys_do_not_become_a_list(self):
        raw = chunk([instruction("TNEW"), instruction("KSHORT", a=1, d=501),
                     instruction("TSETB", a=1, b=0, c=3), instruction("RET1")])
        self.assertEqual(plain(read_constant_return("synthetic.lua", raw)), {"3": 501})

    def test_global_access_and_calls_are_rejected_without_execution(self):
        for operation in (instruction("CALL"), instruction("JMP"), instruction("GGET")):
            with self.subTest(operation=operation), self.assertRaises(ValueError):
                read_constant_return("synthetic.lua", chunk([instruction("TNEW"), operation, instruction("RET1")]))

    def test_return_must_be_terminal_and_a_table(self):
        for words in ([instruction("TNEW"), instruction("RET1"), instruction("RET0")],
                      [instruction("KSHORT", d=1084), instruction("RET1")],
                      [instruction("TNEW")]):
            with self.subTest(words=words), self.assertRaises(ValueError):
                read_constant_return("synthetic.lua", chunk(words))
