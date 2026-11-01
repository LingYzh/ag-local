from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = ROOT / "tests" / "network"
for _path in (ROOT, NETWORK_TESTS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from v5_server.business import h07_gear_rpc
from v5_server.business import h08_captured_selections as selections
from v5_server.business import h08_weekly_mode_rules as weekly_rules
from v5_server.business import h08_weekly_read_marks as marks
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec

from test_h07_role_collection_rpc import _SCHEMA_PATH


_MODE_ROOT = ROOT / "qa" / "h08-offline-completion-20261028" / "modes"
_ACTION_TRACE = _MODE_ROOT / "extracted-58xx" / "MythicAction.lua.traces.json"
_ACTION_BYTES = _MODE_ROOT / "extracted-58xx" / "MythicAction.lua.bytes"
_DATA_TRACE = _MODE_ROOT / "extracted-data" / "MythicData.lua.traces.json"
_DATA_BYTES = _MODE_ROOT / "extracted-data" / "MythicData.lua.bytes"


def _provider_values() -> dict:
    return {
        44019: {
            "difficulty": 1001,
            "open_difficulty_list": [1001, 1002, 1003],
            "is_new_difficulty": True,
            "opaque_metadata": {"primary": "preserve"},
        },
        44023: {
            "now_difficulty": 1,
            "difficulty_id_can_choose": [1, 2, 3],
            "is_new_difficulty": True,
            "receive_reward": [7],
            "clear_list": [2],
            "challenge_info": [
                {"team_id": 1, "clear_state": 0, "use_time": 88,
                 "opaque_team_note": "keep until weekly selection"},
            ],
            "opaque_metadata": {"secondary": "preserve"},
        },
        44021: {"stage_list": [
            {"difficulty_id": tier, "stage_id": list(rule["stage_groups"][0])}
            for tier, rule in weekly_rules.BLACK_ZONE_RULES.items()
        ]},
    }


def _uleb(data: bytes, offset: int) -> tuple[int, int]:
    value = 0
    shift = 0
    while True:
        byte = data[offset]
        offset += 1
        value |= (byte & 0x7F) << shift
        if byte < 0x80:
            return value, offset
        shift += 7


def _upvalue_descriptors(data: bytes) -> dict[int, tuple[int, ...]]:
    """Read inert LuaJIT prototype descriptors without interpreting code."""
    if data[:4] != b"\x1bLJ\x02":
        raise AssertionError("unexpected LuaJIT bytecode header")
    offset = 4
    flags, offset = _uleb(data, offset)
    if flags != 0x0A:
        raise AssertionError("unexpected LuaJIT dump flags")
    result = {}
    prototype = 0
    while offset < len(data):
        length, offset = _uleb(data, offset)
        if length == 0:
            break
        end = offset + length
        if end > len(data) or length < 4:
            raise AssertionError("malformed LuaJIT prototype length")
        _flags, _parameters, _registers, upvalue_count = data[offset:offset + 4]
        cursor = offset + 4
        _gc_count, cursor = _uleb(data, cursor)
        _number_count, cursor = _uleb(data, cursor)
        instruction_count, cursor = _uleb(data, cursor)
        cursor += instruction_count * 4
        descriptors = tuple(
            int.from_bytes(data[cursor + index * 2:cursor + index * 2 + 2], "little")
            for index in range(upvalue_count)
        )
        result[prototype] = descriptors
        offset = end
        prototype += 1
    return result


def _trace_by_prototype(path: Path) -> dict[int, dict]:
    return {row["prototype"]: row for row in json.loads(path.read_text(encoding="utf-8"))}


def _apply(module, transaction: dict, projectors: dict, seed: dict) -> None:
    values = h07_gear_rpc.replay_provider_values(seed, projectors)
    key = h07_gear_rpc.projector_key(module)
    projector = projectors.get(key)
    if projector is None:
        projector = module.Projector(values)
    projector.apply(transaction, {}, values, {}, {})
    projectors[key] = projector
    h07_gear_rpc.accept_provider_updates(module, projector, projectors)


def _replay(seed: dict, transactions: list[tuple[object, dict]]) -> tuple[dict, dict]:
    projectors = {}
    modules_by_kind = {
        "mythic_difficulty_read_mark": marks,
        "mythic_hot_level_read_mark": marks,
        "mythic_difficulty": selections,
        "weekly_black_zone_select": weekly_rules,
    }
    for transaction in transactions:
        _apply(modules_by_kind[transaction[1]["kind"]], transaction[1], projectors, seed)
    projected = h07_gear_rpc.replay_provider_values(deepcopy(seed), projectors)
    return {command: deepcopy(projected[command]) for command in (44019, 44023)}, projectors


class WeeklyReadMarksTests(unittest.TestCase):
    def test_initialized_false_flags_keep_their_ownership_capabilities(self):
        values = _provider_values()
        values[44019]["is_new_difficulty"] = False
        values[44023]["is_new_difficulty"] = False
        self.assertEqual(marks.allowed_targets(values), {
            "mythic_difficulty_read_mark": {44014},
            "mythic_hot_level_read_mark": {44032},
        })
        # A future complete weekly update can raise the flag without changing
        # the save's initialization-time capability set.
        values[44023]["is_new_difficulty"] = True
        transaction = marks.make_transaction(44032, {}, 1_793_200_000)
        projector = marks.Projector(values)
        projector.apply(transaction, {}, values, {}, {})
        self.assertFalse(projector.render_into(deepcopy(values))[44023]["is_new_difficulty"])

    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def test_frozen_rpc_shapes_and_result_only_replies(self):
        for command, request_message, response_message in (
            (44014, "p44_pb.cs_44014", "p44_pb.sc_44015"),
            (44032, "p44_pb.cs_44032", "p44_pb.sc_44033"),
        ):
            with self.subTest(command=command):
                encoded_request = self.codec.encode(request_message, {})
                self.assertEqual(self.codec.decode(request_message, encoded_request), {})
                encoded_response = self.codec.encode(response_message, {"result": 0})
                self.assertEqual(self.codec.decode(response_message, encoded_response),
                                 {"result": 0})
                self.assertTrue(marks.validate_response(command, {}, {"result": 0}))
                self.assertFalse(marks.validate_response(
                    command, {}, {"result": 0, "item_list": []},
                ))
                self.assertEqual(marks.make_transaction(command, {}, 1_800_000_000)["request"], {})
        self.assertEqual(marks.failure_response(44014, {}, 0), {"result": 2})
        self.assertIsNone(marks.make_transaction(44014, {"unexpected": 1}, 1_800_000_000))

    def test_frozen_action_and_data_closures_prove_both_mappings(self):
        source_hashes = marks.RULES_DOCUMENT["source"]
        self.assertEqual(sha256(_ACTION_BYTES.read_bytes()).hexdigest(),
                         source_hashes["MythicAction_sha256"])
        self.assertEqual(sha256(_DATA_BYTES.read_bytes()).hexdigest(),
                         source_hashes["MythicData_sha256"])
        action = _trace_by_prototype(_ACTION_TRACE)
        for prototype, setter, request_id, response_id in (
            (9, "SetIsNewDifficulty", 44014, 44015),
            (11, "SetIsNewHotLevel", 44032, 44033),
        ):
            instructions = {row["pc"]: row for row in action[prototype]["instructions"]}
            self.assertEqual(instructions[2]["literal"], setter)
            self.assertEqual((instructions[3]["opcode"], instructions[3]["d"]), ("KPRI", 1))
            self.assertEqual(instructions[9]["number"], request_id)
            self.assertEqual(instructions[10]["opcode"], "TNEW")
            self.assertEqual(instructions[11]["number"], response_id)
        for prototype in (8, 10):
            callback_literals = {
                row.get("literal") for row in action[prototype]["instructions"]
                if "literal" in row
            }
            self.assertEqual(callback_literals, {"isSuccess", "result"})

        data = _trace_by_prototype(_DATA_TRACE)
        primary = {row["pc"]: row for row in data[4]["instructions"]}
        secondary = {row["pc"]: row for row in data[3]["instructions"]}
        self.assertEqual(primary[15]["literal"], "is_new_difficulty")
        self.assertEqual(secondary[50]["literal"], "is_new_difficulty")
        descriptors = _upvalue_descriptors(_DATA_BYTES.read_bytes())
        self.assertEqual(descriptors[4][2], 32784)
        self.assertEqual((descriptors[28][0], descriptors[29][0]), (32784, 32784))
        self.assertEqual(descriptors[3][6], 32790)
        self.assertEqual((descriptors[51][0], descriptors[52][0]), (32790, 32790))

        methods = data[75]["instructions"]
        names_by_child = {
            row["child_prototype_index"]: methods[index + 1].get("literal")
            for index, row in enumerate(methods[:-1])
            if row.get("opcode") == "FNEW" and "child_prototype_index" in row
        }
        self.assertEqual(names_by_child[28], "SetIsNewDifficulty")
        self.assertEqual(names_by_child[29], "GetIsNewDifficulty")
        self.assertEqual(names_by_child[51], "GetIsNewHotLevel")
        self.assertEqual(names_by_child[52], "SetIsNewHotLevel")

    def test_interleaved_marks_clear_only_their_own_provider_flag(self):
        values = _provider_values()
        seed = deepcopy(values)
        projector = marks.Projector(values)
        own, balances, sources = {}, {}, {}

        first = marks.make_transaction(44014, {}, 1_800_000_000)
        self.assertEqual(projector.apply(first, own, values, balances, sources), [])
        after_first = h07_gear_rpc.replay_provider_values(
            deepcopy(seed), {marks.REPLAY_KEY: projector},
        )
        self.assertFalse(after_first[44019]["is_new_difficulty"])
        self.assertTrue(after_first[44023]["is_new_difficulty"])

        second = marks.make_transaction(44032, {}, 1_800_000_001)
        self.assertEqual(projector.apply(second, own, values, balances, sources), [])
        projectors = {marks.REPLAY_KEY: projector}
        h07_gear_rpc.accept_provider_updates(marks, projector, projectors)
        after_both = h07_gear_rpc.replay_provider_values(deepcopy(seed), projectors)
        self.assertFalse(after_both[44019]["is_new_difficulty"])
        self.assertFalse(after_both[44023]["is_new_difficulty"])
        for command in (44019, 44023):
            expected = deepcopy(seed[command])
            expected["is_new_difficulty"] = False
            self.assertEqual(after_both[command], expected)
        self.assertEqual(values, seed)
        self.assertEqual((own, balances, sources), ({}, {}, {}))
        self.assertEqual(projector._provider_updates[44023]["opaque_metadata"],
                         seed[44023]["opaque_metadata"])

    def test_warm_and_cold_replay_interleave_with_weekly_projector(self):
        seed = _provider_values()
        frozen_seed = deepcopy(seed)
        transactions = [
            (marks, marks.make_transaction(44014, {}, 1_800_000_000)),
            (marks, marks.make_transaction(44032, {}, 1_800_000_001)),
            (selections, selections.make_transaction(
                44016, {"difficulty": 1002}, 1_800_000_002,
            )),
            (weekly_rules, weekly_rules.make_black_zone_select_transaction(
                2, 1_800_000_003,
            )),
        ]
        self.assertTrue(all(transaction is not None for _module, transaction in transactions))

        warm_projectors = {}
        for module, transaction in transactions[:2]:
            _apply(module, transaction, warm_projectors, seed)
        for module, transaction in transactions[2:]:
            _apply(module, transaction, warm_projectors, seed)
        warm_values = h07_gear_rpc.replay_provider_values(
            deepcopy(seed), warm_projectors,
        )
        warm = {command: deepcopy(warm_values[command]) for command in (44019, 44023)}

        cold, cold_projectors = _replay(seed, transactions)
        self.assertEqual(warm, cold)
        self.assertEqual(cold[44019]["difficulty"], 1002)
        self.assertFalse(cold[44019]["is_new_difficulty"])
        self.assertEqual(cold[44023]["now_difficulty"], 2)
        self.assertFalse(cold[44023]["is_new_difficulty"])
        self.assertEqual(cold[44023]["challenge_info"], [])
        self.assertEqual(cold[44023]["receive_reward"], frozen_seed[44023]["receive_reward"])
        self.assertEqual(cold[44023]["clear_list"], frozen_seed[44023]["clear_list"])
        self.assertEqual(cold[44023]["opaque_metadata"],
                         frozen_seed[44023]["opaque_metadata"])
        self.assertEqual(cold[44019]["opaque_metadata"],
                         frozen_seed[44019]["opaque_metadata"])
        self.assertEqual(seed, frozen_seed)
        self.assertIn(marks.REPLAY_KEY, cold_projectors)
        self.assertIn(44023, cold_projectors)

    def test_already_false_is_a_successful_zero_write_noop(self):
        values = _provider_values()
        values[44019]["is_new_difficulty"] = False
        values[44023]["is_new_difficulty"] = False
        seed = deepcopy(values)
        projector = marks.Projector(values)
        for command, timestamp in ((44014, 1_800_000_000), (44032, 1_800_000_001)):
            transaction = marks.make_transaction(command, {}, timestamp)
            self.assertEqual(projector.apply(transaction, {}, values, {}, {}), [])
        self.assertEqual(projector._cleared_provider_commands, set())
        self.assertEqual(projector._provider_updates, {})
        self.assertEqual(h07_gear_rpc.replay_provider_values(
            deepcopy(seed), {marks.REPLAY_KEY: projector},
        ), seed)
        self.assertEqual(values, seed)


if __name__ == "__main__":
    unittest.main()
