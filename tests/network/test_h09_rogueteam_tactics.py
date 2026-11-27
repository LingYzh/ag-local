"""Pure first-tactic activation planning against the frozen native catalog."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import random
from unittest.mock import patch
import unittest

from v5_server.business import h09_rogueteam_tactics as tactics
from v5_server.business import h09_rogueteam_task_data as catalog


ROOT = Path(__file__).resolve().parents[2]


def _treasure(program_id, rare=1):
    return {"id": program_id, "rare": rare}


def _single_camp_programs(camp):
    return [
        program_id for program_id in catalog.PROGRAM_IDS
        if catalog.get_program(program_id)["camp"] == [camp]
    ]


def _tactic_for_camp(camp):
    return next(
        catalog.get_tactic(tactic_id)
        for tactic_id in catalog.TACTIC_IDS
        if catalog.get_tactic(tactic_id)["camp"] == [camp]
    )


class RogueTacticActivationPlanTests(unittest.TestCase):
    def test_rules_fingerprint_binds_native_catalog_and_frozen_apc_source(self):
        canonical = json.dumps(
            tactics.RULES_DOCUMENT,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("ascii")
        source = ROOT / tactics.APC_SOURCE

        self.assertEqual(hashlib.sha256(canonical).hexdigest(), tactics.RULES_SHA256)
        self.assertEqual(
            tactics.RULES_SHA256,
            "13af18d87cc623ce8333d6e5c7016f2d857167da1070f9b9f4f0c1e51212446f",
        )
        self.assertEqual(tactics.RULES_DOCUMENT["native_catalog"]["data_sha256"], catalog.DATA_SHA256)
        self.assertEqual(tactics.RULES_DOCUMENT["native_catalog"]["program_count"], 105)
        self.assertEqual(tactics.RULES_DOCUMENT["native_catalog"]["tactic_count"], 6)
        self.assertEqual(
            hashlib.sha256(source.read_bytes()).hexdigest(),
            tactics.APC_SOURCE_SHA256,
        )
        self.assertEqual(tactics.RULES_DOCUMENT["frozen_apc"]["source_sha256"],
                         tactics.APC_SOURCE_SHA256)

    def test_native_program_1410401_counts_for_camp_four_and_returns_real_tactic(self):
        camp_four = _single_camp_programs(4)
        self.assertIn(1410401, camp_four)
        acquired = [1410401] + [program_id for program_id in camp_four if program_id != 1410401][:5]
        before = [_treasure(program_id) for program_id in acquired[:-1]]
        after = [_treasure(program_id) for program_id in acquired]

        result = tactics.activation_plan(before, after, 0, 0)

        self.assertEqual(result["camp"], 4)
        self.assertEqual(result["item_id"], 1500401)
        self.assertEqual(result["item"], catalog.get_tactic(1500401))
        self.assertTrue(result["activated"])
        self.assertEqual(result["energy"], 0)

    def test_a_native_two_camp_program_counts_once_in_each_real_camp(self):
        two_camp_id = 1431201
        self.assertEqual(catalog.get_program(two_camp_id)["camp"], [1, 2])
        camp_two = _single_camp_programs(2)
        acquired = camp_two[:5] + [two_camp_id]

        result = tactics.activation_plan([], [_treasure(value) for value in acquired], 0, 0)
        camp_one_result = tactics.activation_plan(
            [],
            [_treasure(value) for value in _single_camp_programs(1)[:5] + [two_camp_id]],
            0,
            0,
        )

        self.assertEqual(result["camp"], 2)
        self.assertEqual(result["item_id"], 1500201)
        self.assertTrue(result["activated"])
        self.assertEqual(camp_one_result["camp"], 1)
        self.assertEqual(camp_one_result["item_id"], 1500101)

    def test_each_of_six_native_camps_has_a_real_six_program_activation_set(self):
        for camp in range(1, 7):
            with self.subTest(camp=camp):
                program_ids = _single_camp_programs(camp)[:tactics.THRESHOLD]
                self.assertEqual(len(program_ids), tactics.THRESHOLD)

                result = tactics.activation_plan(
                    [], [_treasure(program_id) for program_id in program_ids], 0, 0
                )

                expected_item = _tactic_for_camp(camp)
                self.assertEqual(result["camp"], camp)
                self.assertEqual(result["item"], expected_item)
                self.assertEqual(result["item_id"], expected_item["id"])
                self.assertTrue(result["activated"])

    def test_lowest_qualified_native_camp_wins(self):
        ids = _single_camp_programs(4)[:6] + _single_camp_programs(5)[:6]

        result = tactics.activation_plan([], [_treasure(value) for value in ids], 0, 0)

        self.assertEqual(result["camp"], 4)
        self.assertEqual(result["item_id"], _tactic_for_camp(4)["id"])

    def test_old_qualified_bag_read_or_rare_upgrade_does_not_activate(self):
        ids = _single_camp_programs(4)[:6]
        before = [_treasure(program_id) for program_id in ids]
        read_result = tactics.activation_plan(before, deepcopy(before), 0, 0)
        upgraded = [_treasure(program_id, 2) for program_id in ids]
        upgrade_result = tactics.activation_plan(before, upgraded, 0, 0)

        self.assertEqual(read_result, {
            "camp": 0, "item": None, "item_id": 0, "energy": 0, "activated": False,
        })
        self.assertEqual(upgrade_result, read_result)

    def test_new_program_can_trigger_activation_from_a_qualified_old_bag(self):
        ids = _single_camp_programs(4)[:7]
        before = [_treasure(program_id) for program_id in ids[:6]]
        after = before + [_treasure(ids[6])]

        result = tactics.activation_plan(before, after, 0, 0)

        self.assertEqual(result["camp"], 4)
        self.assertEqual(result["item_id"], 1500401)
        self.assertTrue(result["activated"])

    def test_unqualified_new_program_returns_empty_plan(self):
        program_id = _single_camp_programs(6)[0]
        result = tactics.activation_plan([], [_treasure(program_id)], 0, 0)

        self.assertEqual(result, {
            "camp": 0, "item": None, "item_id": 0, "energy": 0, "activated": False,
        })

    def test_first_activation_is_locked_through_discards_and_preserves_energy(self):
        locked_camp = 3
        locked_energy = tactics.UINT32_MAX
        before = [_treasure(value) for value in _single_camp_programs(3)[:6]]
        after_discard = []
        after_other_camp_qualifies = [
            _treasure(value) for value in _single_camp_programs(1)[:6]
        ]

        for after in (after_discard, after_other_camp_qualifies):
            with self.subTest(after=after):
                result = tactics.activation_plan(before, after, locked_camp, locked_energy)

                self.assertEqual(result["camp"], locked_camp)
                self.assertEqual(result["item"], _tactic_for_camp(locked_camp))
                self.assertEqual(result["item_id"], _tactic_for_camp(locked_camp)["id"])
                self.assertEqual(result["energy"], locked_energy)
                self.assertFalse(result["activated"])

    def test_snapshot_inputs_and_returned_native_items_are_detached(self):
        before = [_treasure(value) for value in _single_camp_programs(4)[:5]]
        after = before + [_treasure(_single_camp_programs(4)[5])]
        before_copy, after_copy = deepcopy(before), deepcopy(after)

        first = tactics.activation_plan(before, after, 0, 0)
        first["item"]["effect_id_list"][0] = -1
        second = tactics.activation_plan(before, after, 0, 0)

        self.assertEqual(before, before_copy)
        self.assertEqual(after, after_copy)
        self.assertEqual(second["item"], catalog.get_tactic(1500401))
        self.assertIsNot(first["item"], second["item"])

    def test_activation_plan_uses_no_rng(self):
        program_ids = _single_camp_programs(2)[:6]
        with patch.object(random, "random", side_effect=AssertionError("RNG used")), \
                patch.object(random, "choice", side_effect=AssertionError("RNG used")), \
                patch.object(random, "randrange", side_effect=AssertionError("RNG used")):
            result = tactics.activation_plan([], [_treasure(value) for value in program_ids], 0, 0)

        self.assertEqual(result["camp"], 2)

    def test_rejects_malformed_snapshot_batches_atomically(self):
        known_id = catalog.PROGRAM_IDS[0]
        valid = [_treasure(known_id)]
        invalid_snapshots = (
            None,
            (),
            {"id": known_id, "rare": 1},
            [None],
            [(known_id, 1)],
            [{"id": known_id}],
            [{"id": known_id, "rare": 1, "extra": 0}],
            [{"id": True, "rare": 1}],
            [{"id": known_id, "rare": True}],
            [{"id": known_id, "rare": 0}],
            [{"id": known_id, "rare": 5}],
            [{"id": 987654321, "rare": 1}],
            [_treasure(known_id), _treasure(known_id, 2)],
        )
        for invalid in invalid_snapshots:
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    tactics.activation_plan(valid, invalid, 0, 0)
                with self.assertRaises(ValueError):
                    tactics.activation_plan(invalid, valid, 0, 0)

    def test_rejects_invalid_camp_energy_and_camp_zero_energy_pair(self):
        invalid_camps = (True, -1, 7, "0", 0.0, None)
        for camp in invalid_camps:
            with self.subTest(camp=camp):
                with self.assertRaises(ValueError):
                    tactics.activation_plan([], [], camp, 0)

        invalid_energies = (True, -1, 0x100000000, "0", 0.0, None)
        for energy in invalid_energies:
            with self.subTest(energy=energy):
                with self.assertRaises(ValueError):
                    tactics.activation_plan([], [], 0, energy)

        with self.assertRaises(ValueError):
            tactics.activation_plan([], [], 0, 1)
        with self.assertRaises(ValueError):
            tactics.activation_plan([], [], 1, -1)

    def test_validates_snapshots_even_when_a_tactic_is_already_locked(self):
        with self.assertRaises(ValueError):
            tactics.activation_plan([{"id": 999999999, "rare": 1}], [], 2, 7)


if __name__ == "__main__":
    unittest.main()
