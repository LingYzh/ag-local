from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business.h07_gear_rpc import copy_replay_value


class CustomValue:
    def __init__(self, data):
        self.data = data

    def __deepcopy__(self, memo):
        result = type(self)(deepcopy(self.data, memo))
        memo[id(self)] = result
        return result


class CustomDict(dict):
    def __deepcopy__(self, memo):
        result = {"custom": deepcopy(self["data"], memo)}
        memo[id(self)] = result
        return result


class ReplayValueCopyTests(unittest.TestCase):
    def test_json_values_equal_stdlib_and_nested_output_is_detached(self):
        source = {"rows": [{"id": 1, "values": [None, True, 3.5, "text"]}], "empty": []}
        result = copy_replay_value(source)
        self.assertEqual(result, deepcopy(source))
        result["rows"][0]["values"].append(7)
        self.assertEqual(source["rows"][0]["values"], [None, True, 3.5, "text"])

    def test_aliases_and_mixed_cycles_match_stdlib(self):
        child = []
        source = {"first": child, "second": child}
        child.append(source)
        for copier in (deepcopy, copy_replay_value):
            result = copier(source)
            self.assertIsNot(result, source)
            self.assertIs(result["first"], result["second"])
            self.assertIs(result["first"][0], result)

    def test_prepopulated_memo_including_scalars_and_root(self):
        child = [1]
        source = {"child": child, "text": "a memoized string"}
        replacement = [9]
        for copier in (deepcopy, copy_replay_value):
            result = copier(source, {id(child): replacement, id(source["text"]): None})
            self.assertIs(result["child"], replacement)
            self.assertEqual(result["text"], source["text"])
            self.assertIs(copier(source, {id(source): replacement}), replacement)
            self.assertIsNone(copier(child, {id(child): None}))

    def test_non_string_keys_subclasses_and_custom_fallback(self):
        shared = [5]
        custom = CustomValue(shared)
        source = {1: shared, (2, 3): custom, "subclass": CustomDict(data=shared),
                  "tuple": (shared, custom)}
        for copier in (deepcopy, copy_replay_value):
            result = copier(source)
            self.assertEqual(result[1], [5])
            self.assertEqual(result["subclass"], {"custom": [5]})
            self.assertIsNot(result[1], shared)
            self.assertIs(result[1], result[(2, 3)].data)
            self.assertIs(result[1], result["subclass"]["custom"])
            self.assertIs(result[1], result["tuple"][0])
            self.assertIs(result[(2, 3)], result["tuple"][1])
            nested = copier({"item": CustomDict(data=shared), "shared": shared})
            self.assertIs(nested["item"]["custom"], nested["shared"])

    def test_tuple_fallback_with_cycle_into_fast_list(self):
        child = []
        source = (child,)
        child.append(source)
        for copier in (deepcopy, copy_replay_value):
            result = copier(source)
            self.assertIsNot(result[0], child)
            self.assertIs(result[0][0], result)


if __name__ == "__main__":
    unittest.main()
