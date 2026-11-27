"""Pure in-run RogueTeam tactic bag boundary tests."""
from copy import deepcopy
import unittest

from v5_server.business import h09_rogueteam as rogue
from v5_server.business import h09_rogueteam_tactic_bag as tactic_bag
from v5_server.business import h09_rogueteam_task_data as catalog
from v5_server.business import h09_rogueteam_tactics as tactics
from tests.network import test_h09_rogueteam_natural_run as natural


def _programs_for_camp(camp):
    return [ident for ident in catalog.PROGRAM_IDS
            if catalog.get_program(ident)["camp"] == [camp]]


def _treasures(program_ids, rare=1):
    return [{"id": ident, "rare": rare} for ident in program_ids]


def _active_state():
    metadata = {
        "_next_run": 1,
        "active": None,
        "unlocked_tech": [],
        "single_cast_max": 0,
    }
    floor = rogue.floor_intent(1, natural._build_floor_choices(1, overrides={}))
    result = rogue.start_default_run(
        metadata,
        natural._SAVE_ID,
        [{"hero_id": 1001, "temp_id": 0}],
        natural._OWNED_HEROES,
        floor,
        started_at=1700001000,
    )
    return result["active"]


class RogueTacticBagTests(unittest.TestCase):
    def test_core_basic_relic_validator_allows_only_six_real_type5_ids(self):
        tactic_ids = [catalog.get_tactic(ident)["id"] for ident in catalog.TACTIC_IDS]
        self.assertEqual(len(tactic_ids), 6)
        for ident in tactic_ids:
            with self.subTest(ident=ident):
                self.assertTrue(rogue._basic_relics_valid([ident]))
        for invalid in ([True], [1500999], [tactic_ids[0], tactic_ids[0]],
                        [tactic_ids[0], {"id": tactic_ids[0], "value": 1}]):
            with self.subTest(invalid=invalid):
                self.assertFalse(rogue._basic_relics_valid(invalid))

    def test_validate_bag_requires_no_type5_item_at_camp_zero(self):
        state = _active_state()
        self.assertTrue(tactic_bag.validate_bag(state))
        state["other_items"] = [catalog.get_tactic(catalog.TACTIC_IDS[0])["id"]]
        with self.assertRaises(ValueError):
            tactic_bag.validate_bag(state)
        state["other_items"] = []
        state["tactic_energy"] = 1
        with self.assertRaises(ValueError):
            tactic_bag.validate_bag(state)

    def test_validate_bag_requires_exact_matching_tactic_for_each_camp(self):
        for camp in range(1, 7):
            with self.subTest(camp=camp):
                state = _active_state()
                tactic_id = catalog.get_tactic(catalog.TACTIC_IDS[camp - 1])["id"]
                self.assertEqual(catalog.get_tactic(tactic_id)["camp"], [camp])
                state["tactic_camp"] = camp
                state["tactic_energy"] = tactics.UINT32_MAX
                state["other_items"] = [tactic_id]
                self.assertTrue(tactic_bag.validate_bag(state))

    def test_validate_bag_rejects_wrong_missing_duplicate_or_permanent_substitutes(self):
        state = _active_state()
        state["tactic_camp"] = 2
        state["other_items"] = []
        with self.assertRaises(ValueError):
            tactic_bag.validate_bag(state)

        state["other_items"] = [catalog.get_tactic(1500101)["id"]]
        with self.assertRaises(ValueError):
            tactic_bag.validate_bag(state)

        state["tactic_camp"] = 1
        relic_id = min(rogue.ev.ALL_RELIC_IDS)
        state["other_items"] = [relic_id]
        with self.assertRaises(ValueError):
            tactic_bag.validate_bag(state)

        state["other_items"] = [1500101, 1500101]
        with self.assertRaises(ValueError):
            tactic_bag.validate_bag(state)

    def test_validate_bag_rejects_bool_unknown_and_out_of_range_state(self):
        invalids = (
            {"tactic_camp": True, "tactic_energy": 0, "other_items": []},
            {"tactic_camp": 1, "tactic_energy": True, "other_items": [1500101]},
            {"tactic_camp": 7, "tactic_energy": 0, "other_items": []},
            {"tactic_camp": 0, "tactic_energy": 0x100000000, "other_items": []},
            {"tactic_camp": 0, "tactic_energy": 0, "other_items": [1500999]},
        )
        for state in invalids:
            with self.subTest(state=state), self.assertRaises(ValueError):
                tactic_bag.validate_bag(state)

    def test_first_threshold_activation_adds_real_tactic_and_native_frames(self):
        program_ids = _programs_for_camp(4)[:tactics.THRESHOLD]
        before = _active_state()
        after = deepcopy(before)
        after["treasures"] = _treasures(program_ids)
        before_copy, after_copy = deepcopy(before), deepcopy(after)

        candidate, facts, frames = tactic_bag.activate(before, after)

        self.assertEqual(before, before_copy)
        self.assertEqual(after, after_copy)
        self.assertIsNot(candidate, after)
        self.assertIsNot(candidate["other_items"], after["other_items"])
        self.assertEqual(candidate["tactic_camp"], 4)
        self.assertEqual(candidate["tactic_energy"], 0)
        self.assertEqual(candidate["other_items"], [1500401])
        self.assertEqual(facts, [{"camp": 4, "item_id": 1500401}])
        self.assertEqual(frames, [
            (88021, {"item_list": [{"opt": 1, "treasure_list": [], "other_list": [1500401]}]}),
            (88205, {"update_list": [{
                "operate": 1, "id": 1500401, "is_new": 1, "rare": 1,
                "source_rare": 0, "source_type": 3, "source_item_id": 0,
            }]}),
            (88211, {"id": 4, "value": 0}),
        ])
        self.assertTrue(rogue._basic_state_valid(candidate))
        self.assertTrue(tactic_bag.validate_bag(candidate))

    def test_same_action_multiple_programs_and_dual_camp_program_choose_lowest(self):
        camp_one = _programs_for_camp(1)[:5]
        camp_two = _programs_for_camp(2)[:5]
        dual = 1431201
        self.assertEqual(catalog.get_program(dual)["camp"], [1, 2])
        before = _active_state()
        after = deepcopy(before)
        after["treasures"] = _treasures(camp_one + camp_two + [dual])

        candidate, facts, frames = tactic_bag.activate(before, after)

        self.assertEqual(candidate["tactic_camp"], 1)
        self.assertEqual(candidate["other_items"], [1500101])
        self.assertEqual(facts, [{"camp": 1, "item_id": 1500101}])
        self.assertEqual([command for command, _ in frames], [88021, 88205, 88211])

    def test_old_qualified_bag_and_rare_upgrade_do_not_activate(self):
        program_ids = _programs_for_camp(4)[:tactics.THRESHOLD]
        before = _active_state()
        before["treasures"] = _treasures(program_ids)
        after = deepcopy(before)
        after["treasures"] = _treasures(program_ids, rare=2)

        candidate, facts, frames = tactic_bag.activate(before, after)

        self.assertEqual(candidate, after)
        self.assertEqual(facts, [])
        self.assertEqual(frames, [])

    def test_new_program_can_activate_from_old_qualified_bag(self):
        program_ids = _programs_for_camp(4)[:tactics.THRESHOLD + 1]
        before = _active_state()
        before["treasures"] = _treasures(program_ids[:tactics.THRESHOLD])
        after = deepcopy(before)
        after["treasures"].append({"id": program_ids[-1], "rare": 1})

        candidate, facts, frames = tactic_bag.activate(before, after)

        self.assertEqual(candidate["tactic_camp"], 4)
        self.assertEqual(facts, [{"camp": 4, "item_id": 1500401}])
        self.assertEqual(len(frames), 3)

    def test_locked_tactic_survives_program_removal_and_accepts_reported_energy(self):
        before = _active_state()
        before["treasures"] = _treasures(_programs_for_camp(3)[:tactics.THRESHOLD])
        before["other_items"] = [1500301]
        before["tactic_camp"] = 3
        before["tactic_energy"] = 17
        after = deepcopy(before)
        after["treasures"] = []
        after["tactic_energy"] = 0

        candidate, facts, frames = tactic_bag.activate(before, after)

        self.assertEqual(candidate, after)
        self.assertEqual(candidate["tactic_camp"], 3)
        self.assertEqual(candidate["other_items"], [1500301])
        self.assertEqual(facts, [])
        self.assertEqual(frames, [])

    def test_locked_camp_is_not_reselected_when_another_camp_qualifies(self):
        before = _active_state()
        before["other_items"] = [1500401]
        before["tactic_camp"] = 4
        before["tactic_energy"] = 8
        before["treasures"] = _treasures(_programs_for_camp(4)[:6])
        after = deepcopy(before)
        after["treasures"] = _treasures(_programs_for_camp(1)[:6])
        after["tactic_energy"] = 5

        candidate, facts, frames = tactic_bag.activate(before, after)

        self.assertEqual(candidate["tactic_camp"], 4)
        self.assertEqual(candidate["tactic_energy"], 5)
        self.assertEqual(facts, [])
        self.assertEqual(frames, [])

    def test_rejects_save_or_run_mismatch_and_external_camp_change(self):
        before = _active_state()
        after = deepcopy(before)
        after["run_id"] += 1
        with self.assertRaises(ValueError):
            tactic_bag.activate(before, after)

        after = deepcopy(before)
        after["save_id"] = "22222222-2222-4222-8222-222222222222"
        with self.assertRaises(ValueError):
            tactic_bag.activate(before, after)

        after = deepcopy(before)
        after["tactic_camp"] = 1
        after["other_items"] = [1500101]
        with self.assertRaises(ValueError):
            tactic_bag.activate(before, after)

    def test_rejects_invalid_or_overflowing_after_bag(self):
        before = _active_state()
        after = deepcopy(before)
        after["other_items"] = [1500999]
        with self.assertRaises(ValueError):
            tactic_bag.activate(before, after)

        after = deepcopy(before)
        after["tactic_energy"] = 0x100000000
        with self.assertRaises(ValueError):
            tactic_bag.activate(before, after)


if __name__ == "__main__":
    unittest.main()
