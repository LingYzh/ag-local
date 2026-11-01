import math
import marshal
import struct
import unittest
from unittest.mock import patch

from v5_server.business.h07_gear_rpc import clone_provider_value, copy_replay_value


class Custom:
    def __init__(self):
        self.calls = 0

    def __deepcopy__(self, memo):
        self.calls += 1
        return 'custom-copy'


class DictSubclass(dict):
    pass


class ListSubclass(list):
    pass


class ProviderCloneTests(unittest.TestCase):
    def test_large_graph_preserves_cycles_aliases_order_and_isolation(self):
        shared = [1, {'x': 2}]
        root = {'items': [shared] * 40, 'other': shared}
        shared.append(root)
        with patch('v5_server.business.h07_gear_rpc.marshal.dumps', wraps=marshal.dumps) as dumps:
            result = clone_provider_value(root)
        dumps.assert_called_once()
        self.assertEqual(list(result), ['items', 'other'])
        self.assertIs(result['items'][0], result['other'])
        self.assertIs(result['other'][2], result)
        self.assertIsNot(result['other'], shared)
        result['other'][1]['x'] = 3
        self.assertEqual(shared[1]['x'], 2)

    def test_scalars_preserve_type_value_and_float_bits(self):
        nan = struct.unpack('>d', bytes.fromhex('7ff8000000000042'))[0]
        values = [None, True, False, 2**200, -(2**300), -0.0,
                  float('inf'), float('-inf'), nan, complex(-0.0, 1.5), 'x', b'x'] * 4
        result = clone_provider_value(values)
        for source, copied in zip(values, result):
            self.assertIs(type(copied), type(source))
            if type(source) is float:
                self.assertEqual(struct.pack('>d', copied), struct.pack('>d', source))
            elif type(source) is complex:
                self.assertEqual(struct.pack('>dd', copied.real, copied.imag),
                                 struct.pack('>dd', source.real, source.imag))
            else:
                self.assertEqual(copied, source)
        self.assertTrue(math.isnan(result[8]))

    def test_custom_subclasses_tuples_and_code_fall_back(self):
        for special in (Custom(), DictSubclass(a=1), ListSubclass([1]), (1, 2), self.test_custom_subclasses_tuples_and_code_fall_back.__code__):
            root = [special] + [0] * 32
            with patch('v5_server.business.h07_gear_rpc.marshal.dumps', side_effect=AssertionError('marshal called')):
                result = clone_provider_value(root)
            if isinstance(special, Custom):
                self.assertEqual(special.calls, 1)
                self.assertEqual(result[0], 'custom-copy')
            else:
                self.assertIs(type(result[0]), type(special))

    def test_custom_key_and_nested_custom_fall_back(self):
        class StrSubclass(str):
            pass
        custom = Custom()
        for root in ({StrSubclass('key'): [0] * 32}, {'a': [custom] + [0] * 32}):
            with patch('v5_server.business.h07_gear_rpc.marshal.dumps', side_effect=AssertionError('marshal called')):
                clone_provider_value(root)
        self.assertEqual(custom.calls, 1)

    def test_small_values_and_explicit_memo_use_original_path(self):
        small = {'a': [1, 2]}
        root = [small] * 40
        replacement = object()
        with patch('v5_server.business.h07_gear_rpc.marshal.dumps', side_effect=AssertionError('marshal called')):
            self.assertEqual(clone_provider_value(small), copy_replay_value(small))
            result = clone_provider_value(root, {id(small): replacement})
        self.assertIs(result[0], replacement)
        self.assertIs(result[39], replacement)

    def test_nan_dictionary_keys_keep_original_lookup_identity(self):
        for key in (float('nan'), complex(float('nan'), 1.0)):
            source = {key: [0] * 40}
            with patch('v5_server.business.h07_gear_rpc.marshal.dumps',
                       side_effect=AssertionError('marshal called')):
                result = clone_provider_value(source)
            self.assertIs(next(iter(result)), key)
            self.assertEqual(result[key], source[key])
            self.assertIsNot(result[key], source[key])

    def test_marshal_representation_failure_falls_back(self):
        root = [0] * 40
        for failure in (ValueError('limit'), TypeError('unsupported keyword')):
            with patch('v5_server.business.h07_gear_rpc.marshal.dumps', side_effect=failure):
                self.assertEqual(clone_provider_value(root), root)


if __name__ == '__main__':
    unittest.main()
