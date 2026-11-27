from copy import deepcopy
import unittest

from v5_server.business import h08_dance_sequences as dance


def _sequence(pos, *, scene=1):
    return {
        "pos": pos,
        "base_sequence": {"scene_id": scene, "music_id": 7001,
                          "action_id_list": [1, 2]},
        "extra_row_metadata": {"keep": pos},
    }


def _values():
    return {
        58195: {
            "sequence_list": [_sequence(1), _sequence(3, scene=2)],
            "shared_sequence_list": [{"pos": 1, "uid": 88}],
            "unknown_metadata": {"preserve": [1, 2]},
        },
    }


def _transaction(pos=1):
    return {
        "kind": "dance_diy_sequence_delete", "target_id": pos, "items": [],
        "timestamp": 100, "request": {"pos": pos},
    }


class DanceSequenceDeleteContractTests(unittest.TestCase):
    def test_wire_and_ui_contract_use_positive_saved_position(self):
        self.assertEqual(dance.RPC_SPECS[58200], (
            "dance_diy_sequence_delete", "p58_pb.cs_58200", "p58_pb.sc_58201",
            {"pos"}, set(),
        ))
        self.assertEqual(dance.make_transaction(58200, {"pos": 1}, 100), _transaction(1))
        self.assertEqual(dance.make_transaction_from_seed(
            58200, {"pos": 3}, 100, _values(),
        ), _transaction(3))
        self.assertIsNone(dance.make_transaction(58200, {"pos": 0}, 100))
        self.assertIsNone(dance.make_transaction_from_seed(
            58200, {"pos": 2}, 100, _values(),
        ))
        self.assertEqual(dance.allowed_targets(_values()), {
            "dance_diy_sequence_delete": set(range(1, 11)),
            "dance_diy_sequence_save": set(range(1, 11)),
        })
        self.assertTrue(dance.RULES_DOCUMENT["source_sha256"]["IdolTraineeData"])
        self.assertTrue(dance.RESULT_ONLY_RESPONSE)
        self.assertFalse(dance.NOTIFY_PROVIDER)

    def test_delete_changes_only_private_sequence_list(self):
        values = _values()
        original = deepcopy(values)
        projector = dance.Projector(values)
        self.assertEqual(projector.apply(_transaction(1), {}, values, {}, {}), [])
        expected = deepcopy(original)
        expected[58195]["sequence_list"] = [_sequence(3, scene=2)]
        self.assertEqual(projector.render_into(deepcopy(values)), expected)

    def test_replay_uses_new_provider_map_and_leaves_borrowed_seed_provider_untouched(self):
        values = _values()
        projector = dance.Projector(values)
        projector.apply(_transaction(1), {}, values, {}, {})
        replay_values = deepcopy(values)
        original_provider = replay_values[58195]
        expected_provider = deepcopy(original_provider)
        expected_provider["sequence_list"] = [_sequence(3, scene=2)]
        result = projector.replay_into(replay_values)
        self.assertEqual(result[58195], expected_provider)
        self.assertEqual(original_provider, values[58195])
        self.assertIsNot(result[58195], original_provider)
        self.assertEqual(original_provider["sequence_list"], values[58195]["sequence_list"])

        cold = dance.Projector(values)
        cold.apply(_transaction(1), {}, values, {}, {})
        cold_result = cold.render_into(deepcopy(values))
        self.assertEqual(cold_result, result)

    def test_malformed_rows_and_unbounded_provider_are_rejected(self):
        malformed = _values()
        malformed[58195]["sequence_list"][0]["pos"] = 0
        self.assertIsNone(dance.make_transaction_from_seed(
            58200, {"pos": 1}, 100, malformed,
        ))
        too_many = {58195: {"sequence_list": [_sequence(i + 1) for i in range(4097)]}}
        self.assertIsNone(dance.make_transaction_from_seed(
            58200, {"pos": 1}, 100, too_many,
        ))

    def test_editor_replaces_only_native_fields_and_preserves_shared_rows(self):
        values = _values()
        values[58195]["sequence_list"][0]["base_sequence"]["legacy"] = 42
        original = deepcopy(values)
        actor = dance.Projector(values)
        for music, count in ((1001, 16), (1002, 9), (1003, 10), (1004, 8), (1005, 10)):
            sequence = dict(pos=1, base_sequence=dict(scene_id=105, music_id=music,
                                                      action_id_list=[5101] + [0] * (count - 1)))
            transaction = dance.make_transaction(58198, {"sequence": sequence}, 100)
            actor.apply(transaction, {}, values, {}, {})
            actual = actor.render_into(deepcopy(values))[58195]
            expected = deepcopy(original[58195])
            expected["sequence_list"][0]["base_sequence"].update(sequence["base_sequence"])
            self.assertEqual(actual, expected)
            self.assertTrue(dance.already_saved(actual, sequence))
            for wrong in ([1001] * (count + 1), [9999] * count, [True] * count):
                sequence["base_sequence"]["action_id_list"] = wrong
                self.assertIsNone(dance.make_transaction(58198, {"sequence": sequence}, 100))
        self.assertEqual(values, original)

    def test_schema18_deleted_slot_can_be_reused(self):
        values = _values()
        actor = dance.Projector(values)
        del actor._saved_sequences
        actor._delete_positions.add(3)
        self.assertEqual([r["pos"] for r in actor.render_into(deepcopy(values))[58195]["sequence_list"]], [1])
        base = dict(scene_id=101, music_id=1004, action_id_list=[0] * 8)
        row = {"pos": 3, "base_sequence": base}
        actor.apply(dance.make_transaction(58198, {"sequence": row}, 100), {}, values, {}, {})
        self.assertTrue(dance.already_saved(actor.render_into(deepcopy(values))[58195], row))


if __name__ == "__main__":
    unittest.main()
