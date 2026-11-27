"""Cross-boundary checks from captured Tower facts into the original Task owner."""
from copy import deepcopy
import unittest

from tests.network.test_h08_item_grants import _own
from tests.network.test_h09_newbie_v3_state_codec import (
    _own as _newbie_own,
    _values as _newbie_values,
    _wallet as _newbie_wallet,
)
from tests.network.test_h09_tower_projector import (
    NOW,
    SAVE_ID,
    accept_updates,
    allocation_for,
    begin_body,
    empty_allocation,
    make,
    provider_before,
    settle_body,
    values_for,
)
from v5_server.business import h09_newbie_v3 as newbie
from v5_server.business import h09_newbie_v3_data as newbie_data
from v5_server.business import h09_newbie_v3_facts as facts
from v5_server.business import h09_newbie_v3_projector as newbie_mode
from v5_server.business import h09_newbie_v3_tasks as modern_tasks
from v5_server.business import h09_tower_data as tower_data
from v5_server.business import h09_tower_projector as tower
from v5_server.business import h09_tower_tasks as tower_tasks
from v5_server.business.h07_task_rewards import TaskProjector


def _stock_id(condition, parameter, *, need=None):
    for ident, rule, found_condition, found_parameter in facts._STOCK_ROWS:
        if found_condition == condition and found_parameter == parameter:
            if need is None or rule[1] == need:
                return ident
    raise AssertionError((condition, parameter, need))


def _tower_provider(frontiers):
    return {"info_list": [
        {"area": area, "stage": stage}
        for area, stage in sorted(frontiers.items())
    ]}


def _modern_task_row(ident, *, progress=0, complete=0, expires=0):
    return {
        "id": ident,
        "progress": progress,
        "complete_flag": complete,
        "expired_timestamp": expires,
    }


class TowerNewbieFactTests(unittest.TestCase):
    def test_modern_stock_bridges_unknown_empty_zero_and_exact_area_stage_prefixes(self):
        self.assertEqual(len(facts._STOCK_ROWS), 164)
        self.assertEqual(len({row[2] for row in facts._STOCK_ROWS}), 17)
        self.assertEqual(len(tower_tasks.TASKS), 58)
        self.assertEqual(sum(row[2] in (440, 442) for row in facts._STOCK_ROWS), 27)

        count_one = _stock_id(440, (0,), need=1)
        count_three = _stock_id(440, (0,), need=3)
        area_one_stage_ten = _stock_id(442, (4010101, 4010010))
        area_three_stage_ten = _stock_id(442, (4010103, 4010030))

        unknown = facts.stock_lower_bounds({}, None)
        self.assertNotIn(count_one, unknown)
        self.assertNotIn(area_one_stage_ten, unknown)

        empty = facts.stock_lower_bounds({41001: {"info_list": []}}, None)
        self.assertEqual(empty[count_one], 0)
        self.assertEqual(empty[count_three], 0)
        self.assertEqual(empty[area_one_stage_ten], 0)

        zero_provider = _tower_provider({area: 0 for area in sorted(tower_data.AREA_IDS)})
        zero = facts.stock_lower_bounds({41001: zero_provider}, None)
        self.assertEqual(zero[count_one], 0)
        self.assertEqual(zero[area_one_stage_ten], 0)

        first_two_areas = {
            4010101: 4010010,
            4010102: 4010020,
        }
        first_two = facts.stock_lower_bounds({41001: _tower_provider(first_two_areas)}, None)
        self.assertEqual(first_two[count_one], 1)
        self.assertEqual(first_two[count_three], 3)
        self.assertEqual(first_two[area_one_stage_ten], 1)
        self.assertEqual(first_two[area_three_stage_ten], 0)

        three_area_prefix = {**first_two_areas, 4010103: 4010030}
        third = facts.stock_lower_bounds({41001: _tower_provider(three_area_prefix)}, None)
        self.assertEqual(third[count_three], 3)
        self.assertEqual(third[area_three_stage_ten], 1)

        for bad in (
            _tower_provider({4010101: True}),
            _tower_provider({4010101: 4010011}),
        ):
            with self.subTest(provider=bad), self.assertRaises(ValueError):
                facts.stock_lower_bounds({41001: bad}, None)

    def _task_owner_values(self, *, completed_time, rows):
        stage_id = 4010030
        values = values_for(
            "captured", provider=provider_before(stage_id), save_id=SAVE_ID,
        )
        values[-74] = {"save_id": SAVE_ID}
        values[59011] = {
            "completed_time": completed_time,
            "trigger_time": NOW - 1,
            "max_phase": 5,
            "got_pt_id_list": [],
            "version_id": 3,
            "newbie_sign": {"now_sign_times": 0, "last_sign_timestamp": 0},
            "newbie_level_reward": {"received_level_list": []},
        }
        values[10503] = {"timestamp": NOW}
        values[23009] = {"total_exp": 1_000_000}
        values[28001] = {"assignment_list": deepcopy(rows)}
        return values

    def test_real_task_owner_observes_only_active_matching_modern_tower_rows(self):
        claimed = _modern_task_row(160169, complete=1)
        expired = _modern_task_row(160170, expires=NOW - 1)
        matching_area_one = _modern_task_row(160171)
        matching_area_three = _modern_task_row(160196)
        rows = [claimed, expired, matching_area_one, matching_area_three]
        values = self._task_owner_values(completed_time=newbie.data.NOOB_END_TS, rows=rows)
        owner = TaskProjector(values)
        active_state = owner.modern_newbie_state(NOW)
        self.assertTrue(newbie.is_active(active_state, NOW))
        self.assertIn(160171, modern_tasks.eligible_ids(
            active_state, list(owner.tasks.values()), owner.user_level, NOW,
        ))

        stage_id = 4010030
        tower_values, own = values, _own()
        balances, sources = {}, {}
        projector = tower.Projector(tower_values)
        begin_tx = make(
            projector, "begin", begin_body(stage_id, 4010030, user_level=owner.user_level),
            empty_allocation(), NOW + 1, own, tower_values, balances, sources,
        )
        projector.apply(begin_tx, own, tower_values, balances, sources)
        accept_updates(projector, tower_values, {})

        timestamp = NOW + 2
        settle_tx = make(
            projector, "settle", settle_body(projector, tower_values, balances, sources, timestamp),
            allocation_for(stage_id, equipment_start=9000), timestamp,
            own, tower_values, balances, sources,
        )
        before = deepcopy(projector)
        expected, next_own, next_balances, next_sources = tower.evaluate_transition(
            before, settle_tx, own, tower_values, balances, sources,
        )
        secondary_updates = deepcopy(getattr(expected, "_provider_updates", {}))
        accepted_after = deepcopy(expected)
        accepted_after.discard_provider_updates()
        proof_values = deepcopy(tower_values)
        proof_values.update({
            "tower_before_own": deepcopy(own),
            "tower_before_balances": dict(balances),
            "tower_before_sources": dict(sources),
            "tower_after_own": next_own,
            "tower_after_balances": next_balances,
            "tower_after_sources": next_sources,
            "tower_after_providers": secondary_updates,
            "tower_before_task_owner": owner,
        })
        proof = {
            "transaction": deepcopy(settle_tx),
            "before_projector": before,
            "after_projector": accepted_after,
            "values": proof_values,
        }
        task_input_before = deepcopy(owner.tasks)
        changes = owner.observe_tower_transition(settle_tx, proof)

        self.assertEqual(set(owner.tasks), {160169, 160170, 160171, 160196})
        self.assertEqual(set(row["id"] for row in changes), {160171, 160196})
        self.assertEqual(owner.tasks[160169], task_input_before[160169])
        self.assertEqual(owner.tasks[160170], task_input_before[160170])
        self.assertEqual(owner.tasks[160171]["progress"], 1)
        self.assertEqual(owner.tasks[160196]["progress"], 1)
        self.assertTrue(all(set(row) == {"id", "progress", "complete_flag", "expired_timestamp"}
                            for row in changes))

        inactive_values = self._task_owner_values(completed_time=NOW, rows=rows)
        inactive_owner = TaskProjector(inactive_values)
        inactive_before = deepcopy(inactive_owner.tasks)
        after_provider = tower_values[41001]
        self.assertEqual(
            inactive_owner.ensure_modern_newbie(NOW + 2, values={41001: after_provider}),
            [],
        )
        self.assertEqual(inactive_owner.tasks, inactive_before)

    def _late_modern_activation_fixture(self):
        rows = [_modern_task_row(160169), _modern_task_row(160171)]
        owner_values = self._task_owner_values(completed_time=NOW, rows=rows)
        owner_values.pop(41001)
        owner = TaskProjector(owner_values)

        # Captured Tower progress is already in the Task owner's current mode;
        # the seed deliberately has no 41001 provider to fall back to.
        tower_values = values_for(
            "captured",
            provider=_tower_provider({
                4010101: 4010010,
                4010102: 4010020,
                4010103: 4010030,
            }),
            save_id=SAVE_ID,
        )
        owner._gear_projectors[tower.REPLAY_KEY] = tower.Projector(tower_values)

        accepted_values = _newbie_values()
        actual_own = _newbie_own()
        balances, sources = _newbie_wallet()
        accepted = newbie_mode.Projector(accepted_values)
        activation_time = NOW - 5 * 24 * 60 * 60
        activation = newbie_mode.make_intent(
            accepted,
            newbie_mode.ACTION_ACTIVATE,
            {"stage_id": newbie_data.UNLOCK_STAGE_ID},
            activation_time,
            actual_own,
            accepted_values,
            balances,
            sources,
        )
        accepted.apply(activation, actual_own, accepted_values, balances, sources)
        self.assertTrue(accepted._fresh)
        self.assertTrue(newbie.is_active(accepted._state, NOW))
        return owner, accepted, actual_own

    def test_first_modern_adoption_seeds_existing_tower_stock_from_task_owner(self):
        owner, accepted, actual_own = self._late_modern_activation_fixture()
        self.assertNotIn(41001, owner._growth_values)
        changes = owner.adopt_modern_newbie(accepted, actual_own, NOW, owner.user_level)

        # A first modern adoption must carry already-owned Tower facts into
        # assigned stock rows even though the seed has no Tower provider.
        self.assertEqual(owner.tasks[160169]["progress"], 1)
        self.assertEqual(owner.tasks[160171]["progress"], 1)
        self.assertTrue(set(owner.tasks).issubset(modern_tasks.ALL_IDS))
        self.assertTrue(all(set(row) == {"id", "progress", "complete_flag", "expired_timestamp"}
                            for row in changes))

    def test_modern_ensure_falls_back_to_the_task_owned_tower_mode(self):
        rows = [_modern_task_row(160169), _modern_task_row(160171)]
        owner_values = self._task_owner_values(
            completed_time=newbie.data.NOOB_END_TS,
            rows=rows,
        )
        owner_values.pop(41001)
        owner = TaskProjector(owner_values)
        tower_values = values_for(
            "captured",
            provider=_tower_provider({
                4010101: 4010010,
                4010102: 4010020,
                4010103: 4010030,
            }),
            save_id=SAVE_ID,
        )
        owner._gear_projectors[tower.REPLAY_KEY] = tower.Projector(tower_values)
        owner._growth_values[59011].update(trigger_time=NOW - 5 * 24 * 60 * 60, max_phase=5)
        self.assertTrue(newbie.is_active(owner.modern_newbie_state(NOW), NOW))
        self.assertNotIn(41001, owner._growth_values)

        changes = owner.ensure_modern_newbie(NOW)
        self.assertEqual({row["id"] for row in changes}, {160169, 160171})
        self.assertEqual(owner.tasks[160169]["progress"], 1)
        self.assertEqual(owner.tasks[160171]["progress"], 1)


if __name__ == "__main__":
    unittest.main()
