"""Frozen VehicleBall engine, old-provider, and captured-wire contract tests."""
from copy import deepcopy
from pathlib import Path
from unittest import TestCase

from v5_server.business import h09_vehicle_ball as engine
from v5_server.business import h09_vehicle_ball_projector as mode
from v5_server.business import h09_vehicle_ball_rules as rules
from v5_server.business import h09_vehicle_ball_task_rules as tasks
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h08_item_grants import task_provider_rewards
from v5_server.network.codec import Codec

NOW = 1_800_000_000
SAVE = "11111111-1111-4111-8111-111111111111"


class VehicleBallTests(TestCase):
    @classmethod
    def setUpClass(cls):
        schema = Path("v5_server/artifacts/app307-resource321-static/schema.json").read_bytes()
        cls.codec = Codec(schema, SCHEMA_SHA256)

    def context(self, legacy=None):
        return {"version": 1, "save_id": SAVE,
                "legacy_task_progress": {} if legacy is None else legacy}

    def test_all_nine_captured_wire_examples_round_trip(self):
        self.assertEqual(len(rules.WIRE_EXAMPLES), 9)
        for name, hex_body in rules.WIRE_EXAMPLES.items():
            schema = "p89_pb." + name
            body = bytes.fromhex(hex_body)
            decoded = self.codec.decode(schema, body)
            self.assertEqual(self.codec.encode(schema, decoded), body, name)

    def test_cold_provider_omitted_arrays_and_claimed_buff_remain_legacy_readonly(self):
        provider = {"using_vehicle": 50111}
        values = {89701: deepcopy(provider), -90: self.context()}
        projector = mode.Projector(values)
        state = projector.current(values, NOW)
        self.assertEqual(state["stages"], [])
        self.assertEqual(state["unlock_buffs"], [])
        self.assertEqual(projector.render_into({})[89701], provider)
        self.assertIsNone(projector._state)

        old_provider = {"stages": [50101], "using_vehicle": 50112,
                        "unlock_buffs": [{"key": 1001, "value": 1},
                                         {"key": 1002, "value": 0}]}
        old_values = {89701: deepcopy(old_provider), -90: self.context()}
        old_projector = mode.Projector(old_values)
        old_state = old_projector.current(old_values, NOW)
        self.assertEqual(old_state["using_vehicle"], 50112)
        self.assertEqual(old_projector.render_into({})[89701], old_provider)

        event = engine.prepare_intent(old_state, engine.ACTION_UNLOCK_BUFF,
            {"activity_id": rules.ACTIVITY_ID, "buff_id": 1001}, NOW)
        repeated_unlock, _ = engine.apply_intent(old_state, event)
        self.assertEqual(next(row["value"] for row in repeated_unlock["unlock_buffs"]
                             if row["key"] == 1001), 1)

        claim = engine.prepare_intent(repeated_unlock, engine.ACTION_CLAIM_BUFF,
            {"activity_id": rules.ACTIVITY_ID, "buff_id": 1002}, NOW)
        claimed, effects = engine.apply_intent(repeated_unlock, claim)
        self.assertEqual(effects["reward_list"], [{"id": 1, "num": 10}])
        self.assertEqual(next(row["value"] for row in claimed["unlock_buffs"]
                             if row["key"] == 1002), 1)
        with self.assertRaises(engine.VehicleBallError):
            engine.apply_intent(claimed, claim)

    def test_later_identical_settlement_is_a_new_performance_but_stale_intent_is_not(self):
        state = engine.fresh_state(SAVE, NOW, fresh=True)
        request = {"activity_id": rules.ACTIVITY_ID, "stage_id": 50101,
                   "kv_list": [{"key": 1, "value": 4}, {"key": 2, "value": 3}],
                   "buffs": [1001], "is_pass": 1}
        first = engine.prepare_intent(state, engine.ACTION_SETTLE, request, NOW)
        after_first, _ = engine.apply_intent(state, first)
        with self.assertRaises(engine.VehicleBallError):
            engine.apply_intent(after_first, first)
        second = engine.prepare_intent(after_first, engine.ACTION_SETTLE, request, NOW)
        after_second, _ = engine.apply_intent(after_first, second)
        self.assertEqual(after_second["stages"], [50101])
        self.assertEqual(after_second["play_sequence"], 2)
        self.assertEqual(after_second["kills"], 8)
        self.assertEqual(after_second["merges"], 6)
        self.assertEqual(after_second["unlock_buffs"], [{"key": 1001, "value": 0}])

    def test_stage_prerequisites_and_task_profile_rewards_are_frozen(self):
        self.assertEqual(len(rules.STAGES), 4)
        self.assertEqual(len(rules.VEHICLES), 6)
        self.assertEqual(len(rules.BUFFS), 19)
        self.assertEqual(len(tasks.RESIDENT_TASK_IDS), 4)
        self.assertEqual(len(tasks.LIMITED_TASK_IDS), 24)
        state = engine.fresh_state(SAVE, NOW, fresh=True)
        with self.assertRaises(engine.VehicleBallError):
            engine.apply_intent(state, engine.prepare_intent(state, engine.ACTION_SETTLE,
                {"activity_id": rules.ACTIVITY_ID, "stage_id": 50102,
                 "kv_list": [], "buffs": [], "is_pass": 1}, NOW))
        self.assertEqual(task_provider_rewards(50102002), [{"id": 2945, "num": 1}])
        self.assertEqual(task_provider_rewards(50102004), [{"id": 2200114, "num": 1}])
        self.assertEqual([task_id for task_id in rules.PROFILE_TASK_REWARDS],
                         [50102002, 50102004])

    def test_limited_tasks_follow_parent_activity_window(self):
        active = {"activity_list": [{"activity_id": rules.PARENT_ACTIVITY_ID,
            "state": 1, "start_time": 100, "stop_time": 200}]}
        self.assertTrue(tasks.limited_active(active, 100))
        self.assertTrue(tasks.claimable(min(tasks.LIMITED_TASK_IDS), active, 199))
        self.assertFalse(tasks.limited_active(active, 200))
        self.assertFalse(tasks.claimable(min(tasks.LIMITED_TASK_IDS), active, 200))
        self.assertFalse(tasks.limited_active({"activity_list": []}, 150))
        inactive = {"activity_list": [{"activity_id": rules.PARENT_ACTIVITY_ID,
            "state": 0, "start_time": 100, "stop_time": 200}]}
        self.assertFalse(tasks.limited_active(inactive, 150))

