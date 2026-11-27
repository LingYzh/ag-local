from __future__ import annotations

from copy import deepcopy
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h09_hodur as hodur


SAVE_ID = "12345678-1234-5678-1234-567812345678"
NOW = 1_794_800_000
PROJECTIONS = hodur.get_native_projections()
CHAPTERS = {int(key): row for key, row in PROJECTIONS["chapters"].items()}
EVENTS = {int(key): row for key, row in PROJECTIONS["events"].items()}
OPTIONS = {int(key): row for key, row in PROJECTIONS["options"].items()}
STAGES = {int(key): row for key, row in PROJECTIONS["stages"].items()}


class HodurEngineTests(unittest.TestCase):
    def setUp(self):
        self.state = hodur.init(SAVE_ID, NOW)
        self.tick = NOW
        self.battle_id = 100

    def apply(self, action, body, *, at=None, state=None):
        self.tick += 1
        return hodur.apply(state or self.state, action, body, self.tick if at is None else at)

    def clear_normal(self, state, stage_id):
        self.tick += 1
        plan = hodur.normal_entry_plan(state, hodur.ACTIVITY_ID, stage_id)
        self.battle_id += 1
        state, effect = hodur.apply(
            state, "normal_begin",
            {"activity_id": hodur.ACTIVITY_ID, "stage_id": stage_id, "battle_id": self.battle_id}, self.tick,
        )
        token = effect["pending_token"]
        self.tick += 1
        state, effect = hodur.apply(
            state, "normal_result",
            {"token": token, "result": 1, "hp": [{"hero_id": 236, "hero_blood": 900000, "hero_max_blood": 1000000}]}, self.tick,
        )
        self.assertIsNotNone(plan)
        return state, effect

    def select_event(self, state, chapter_id, event_id, option_id):
        self.tick += 1
        state, effect = hodur.apply(
            state, "normal_select",
            {"activity_id": hodur.ACTIVITY_ID, "chapter_id": chapter_id, "option_id": option_id}, self.tick,
        )
        self.assertEqual(effect["response"], {"result": 0, "round": len(state["normal"][str(chapter_id)]["options"])})
        return state

    def finish_all_normal(self, *, check_options=True):
        state = self.state
        last_effect = None
        for chapter_id in (1, 2, 3):
            for stage_id in CHAPTERS[chapter_id]["stages"]:
                event_id = STAGES[stage_id]["event_lock"]
                if event_id:
                    options = EVENTS[event_id]["options"]
                    if check_options:
                        for option_id in options:
                            branch = deepcopy(state)
                            branch = self.select_event(branch, chapter_id, event_id, option_id)
                            plan = hodur.normal_entry_plan(branch, hodur.ACTIVITY_ID, stage_id)
                            self.assertIn(int(OPTIONS[option_id]["buff_id"]), plan["buff_ids"])
                    state = self.select_event(state, chapter_id, event_id, options[0])
                state, last_effect = self.clear_normal(state, stage_id)
        self.state = state
        self._last_effect = last_effect
        return state

    def start_challenge(self, state, stage_id, team, affixes, battle_id):
        self.tick += 1
        return hodur.apply(
            state, "challenge_begin",
            {"activity_id": hodur.ACTIVITY_ID, "stage_id": stage_id, "battle_id": battle_id,
             "team": team, "affixes": affixes}, self.tick,
        )

    def finish_challenge(self, state, token, result, hp, *, battle_time=None, hits=None):
        body = {"token": token, "result": result, "hp": hp}
        if battle_time is not None:
            body["battle_time"] = battle_time
        if hits is not None:
            body["total_hitted_num"] = hits
        self.tick += 1
        return hodur.apply(state, "challenge_result", body, self.tick)

    def test_empty_state_and_native_render_shape_are_bounded_and_detached(self):
        state = self.state
        self.assertTrue(hodur.validate(state))
        self.assertEqual(state["origin"], "fresh")
        self.assertEqual(state["revision"], 0)
        self.assertEqual(len(state["normal"]), 3)
        snapshot = hodur.render(state)
        self.assertEqual([row["normal_stage_id"] for row in snapshot["normal_stage_info"]], [1, 2, 3])
        challenge = snapshot["challenge_stage_info"][0]
        self.assertEqual([row["boss_id"] for row in challenge["challenge_boss_list"]], CHAPTERS[4]["stages"])
        snapshot["normal_stage_info"][0]["normal_option_info"].append(999)
        self.assertEqual(hodur.render(state)["normal_stage_info"][0]["normal_option_info"], [])
        projections = hodur.get_native_projections()
        projections["chapters"]["4"]["stages"].clear()
        self.assertTrue(hodur.get_native_projections()["chapters"]["4"]["stages"])
        contract = hodur.get_contract()
        contract["limited_tasks"].clear()
        self.assertEqual(len(hodur.get_contract()["limited_tasks"]), 22)
        self.assertEqual(len(hodur.RULES_SHA256), 64)
        self.assertLessEqual(len(str(state).encode("utf-8")), hodur.MAX_STATE_BYTES)

    def test_all_normal_paths_event_choices_and_native_buffers(self):
        state = self.finish_all_normal()
        payload = hodur.render(state)
        self.assertEqual(len(payload["normal_stage_info"]), 3)
        self.assertEqual(sum(len(row["normal_boss_id_list"]) for row in payload["normal_stage_info"]), 8)
        self.assertEqual(len({event for row in state["normal"].values() for event in row["events_ever"]}), 7)
        self.assertEqual(
            [row["task_id"] for row in self._last_effect["task_lower_bounds"]],
            [60529, 60530, 60531, 60532],
        )
        for chapter_id in (1, 2, 3):
            expected_events = sum(bool(STAGES[stage_id]["event_lock"]) for stage_id in CHAPTERS[chapter_id]["stages"])
            self.assertEqual(len(state["normal"][str(chapter_id)]["options"]), expected_events)

    def test_reset_keeps_historical_keys_events_ever_and_task_lower_bound(self):
        state = self.state
        state, _ = self.clear_normal(state, 5310220)
        state = self.select_event(state, 1, 101, 1011)
        state, effect = self.clear_normal(state, 5310219)
        self.assertIn({"task_id": 60529, "progress": 1}, effect["task_lower_bounds"])
        self.assertEqual(state["normal"]["1"]["clears"]["5310219"], 1)
        self.tick += 1
        state, effect = hodur.apply(state, "normal_reset", {"activity_id": hodur.ACTIVITY_ID, "chapter_id": 1}, self.tick)
        self.assertEqual(effect["response"], {"result": 0})
        record = state["normal"]["1"]
        self.assertEqual(record["clears"], {"5310220": 0, "5310219": 0})
        self.assertEqual(record["options"], [])
        self.assertEqual(record["events_ever"], [101])
        self.assertIn({"task_id": 60529, "progress": 1}, effect["task_lower_bounds"])
        with self.assertRaisesRegex(hodur.HodurError, "previous-stage-incomplete"):
            hodur.normal_entry_plan(state, hodur.ACTIVITY_ID, 5310219)
        # Chapter-level access uses key presence, while same-run stage gates use result=1.
        self.tick += 1
        state, _ = hodur.apply(state, "normal_reset", {"activity_id": hodur.ACTIVITY_ID, "chapter_id": 2}, self.tick)
        state = self.select_event(state, 2, 201, 2012)
        self.assertEqual(hodur.normal_entry_plan(state, hodur.ACTIVITY_ID, 5310213)["stage_id"], 5310213)
        with self.assertRaisesRegex(hodur.HodurError, "previous-stage-incomplete"):
            hodur.normal_entry_plan(state, hodur.ACTIVITY_ID, 5310211)

    def test_reset_keys_still_unlock_later_chapters_and_challenge_by_history(self):
        state = self.finish_all_normal(check_options=False)
        for chapter_id in (1, 2, 3):
            self.tick += 1
            state, _ = hodur.apply(
                state, "normal_reset", {"activity_id": hodur.ACTIVITY_ID, "chapter_id": chapter_id}, self.tick,
            )
        self.assertTrue(all(result == 0 for row in state["normal"].values() for result in row["clears"].values()))
        state = self.select_event(state, 2, 201, 2011)
        self.assertEqual(hodur.normal_entry_plan(state, hodur.ACTIVITY_ID, 5310213)["stage_id"], 5310213)
        with self.assertRaisesRegex(hodur.HodurError, "previous-stage-incomplete"):
            hodur.normal_entry_plan(state, hodur.ACTIVITY_ID, 5310211)
        plan = hodur.challenge_entry_plan(state, hodur.ACTIVITY_ID, 5310203, [236], [])
        self.assertFalse(plan["active"])
        self.assertEqual(plan["stage_id"], 5310203)

    def test_normal_attempt_replacement_stale_result_and_reset_invalidation(self):
        state = self.state
        self.tick += 1
        state, first_effect = hodur.apply(
            state, "normal_begin", {"activity_id": hodur.ACTIVITY_ID, "stage_id": 5310220, "battle_id": 500}, self.tick,
        )
        first_token = first_effect["pending_token"]
        self.tick += 1
        state, second_effect = hodur.apply(
            state, "normal_begin", {"activity_id": hodur.ACTIVITY_ID, "stage_id": 5310220, "battle_id": 501}, self.tick,
        )
        with self.assertRaisesRegex(hodur.HodurError, "token-stale"):
            hodur.apply(state, "normal_result", {"token": first_token, "result": 1}, self.tick + 1)
        self.tick += 1
        state, _ = hodur.apply(state, "normal_reset", {"activity_id": hodur.ACTIVITY_ID, "chapter_id": 1}, self.tick)
        with self.assertRaisesRegex(hodur.HodurError, "token-stale"):
            hodur.apply(state, "normal_result", {"token": second_effect["pending_token"], "result": 1}, self.tick + 1)

    def test_failed_normal_result_adds_no_clear_and_success_pushes_89421(self):
        state = self.state
        self.tick += 1
        state, effect = hodur.apply(
            state, "normal_begin", {"activity_id": hodur.ACTIVITY_ID, "stage_id": 5310220, "battle_id": 600}, self.tick,
        )
        token = effect["pending_token"]
        before = deepcopy(state)
        self.tick += 1
        state, effect = hodur.apply(state, "normal_result", {"token": token, "result": 0}, self.tick)
        self.assertNotIn("5310220", state["normal"]["1"]["clears"])
        self.assertIsNone(effect["push_89421"])
        self.assertEqual(before["normal"]["1"]["clears"], {})
        self.tick += 1
        state, effect = hodur.apply(
            state, "normal_begin", {"activity_id": hodur.ACTIVITY_ID, "stage_id": 5310220, "battle_id": 601}, self.tick,
        )
        self.tick += 1
        state, effect = hodur.apply(state, "normal_result", {"token": effect["pending_token"], "result": 1}, self.tick)
        self.assertEqual(state["normal"]["1"]["clears"]["5310220"], 1)
        self.assertEqual(len(effect["push_89421"]["normal_stage_info"]), 3)

    def test_challenge_early_settle_preserves_partial_best_and_starts_new_generation(self):
        state = self.finish_all_normal(check_options=False)
        state, effect = self.start_challenge(state, 5310203, [236], [80478], 700)
        self.assertEqual(len(effect["push_89421"]["challenge_stage_info"][0]["challenge_boss_list"]), 4)
        token = effect["pending_token"]
        before_invalid_result = deepcopy(state)
        with self.assertRaisesRegex(hodur.HodurError, "zero-to-three-rows"):
            hodur.apply(state, "challenge_result", {"token": token, "result": 1, "hp": []}, self.tick + 1)
        self.assertEqual(state, before_invalid_result)
        state, effect = self.finish_challenge(
            state, token, 1, [{"hero_id": 236, "hero_blood": 700000, "hero_max_blood": 1000000}], battle_time=150000, hits=10,
        )
        partial = state["challenge"]["scores"]["5310203"]
        generation = state["challenge"]["generation"]
        self.tick += 1
        state, effect = hodur.apply(state, "challenge_settle", {"activity_id": hodur.ACTIVITY_ID}, self.tick)
        self.assertEqual(effect["response"], {"result": 0})
        self.assertIsNone(effect["push_89421"])
        self.assertEqual(state["challenge"]["best_score"], partial)
        self.assertEqual(state["challenge"]["scores"], {})
        state, effect = self.start_challenge(state, 5310203, [236], [80479], 701)
        self.assertGreater(state["challenge"]["generation"], generation)
        self.assertTrue(state["challenge"]["active"])
        pending_token = effect["pending_token"]
        self.tick += 1
        state, _ = hodur.apply(state, "challenge_settle", {"activity_id": hodur.ACTIVITY_ID}, self.tick)
        with self.assertRaisesRegex(hodur.HodurError, "token-stale"):
            hodur.apply(
                state, "challenge_result",
                {"token": pending_token, "result": 1,
                 "hp": [{"hero_id": 236, "hero_blood": 1000000, "hero_max_blood": 1000000}]}, self.tick + 1,
            )

    def test_four_boss_run_hp_carry_failure_retry_last_stage_replay_and_settle(self):
        state = self.finish_all_normal(check_options=False)
        state, effect = self.start_challenge(state, 5310203, [236, 9001, 9002], [80478, 80483], 800)
        self.assertEqual([row["hero_blood"] for row in state["challenge"]["heroes"]], [1000000] * 3)
        state, effect = self.finish_challenge(
            state, effect["pending_token"], 1,
            [{"hero_id": 236, "hero_blood": 900000, "hero_max_blood": 1000000},
             {"hero_id": 9001, "hero_blood": 0, "hero_max_blood": 1000000},
             {"hero_id": 9002, "hero_blood": 500000, "hero_max_blood": 1000000}],
            battle_time=120000, hits=3,
        )
        first_score = state["challenge"]["scores"]["5310203"]
        self.assertEqual(state["challenge"]["score_list"], [80000, 92500, 50000, 50000])
        self.assertEqual(first_score, 340625)
        self.assertEqual(state["challenge"]["stage_best"]["5310203"], first_score)
        self.assertEqual(len(state["challenge"]["score_list"]), 4)

        state, effect = self.start_challenge(state, 5310204, [236, 9002], [80478, 80483], 801)
        self.assertEqual(state["pending"]["before"][0]["hero_blood"], 900000)
        self.assertEqual(state["pending"]["before"][1]["hero_blood"], 500000)
        self.assertEqual(state["pending"]["before"][2]["hero_id"], 9001)
        state, effect = self.finish_challenge(
            state, effect["pending_token"], 0,
            [{"hero_id": 236, "hero_blood": 0, "hero_max_blood": 1000000},
             {"hero_id": 9002, "hero_blood": 400000, "hero_max_blood": 1000000}],
        )
        self.assertNotIn("5310204", state["challenge"]["scores"])
        self.assertEqual(next(row["hero_blood"] for row in state["challenge"]["heroes"] if row["hero_id"] == 9001), 0)

        state, effect = self.start_challenge(state, 5310204, [236, 9002], [80483, 80478], 802)
        self.assertTrue(state["pending"]["retry"])
        self.assertEqual(state["pending"]["before"][0]["hero_blood"], 900000)
        self.assertEqual(state["challenge"]["retry_stage"], 5310204)
        state, effect = self.finish_challenge(
            state, effect["pending_token"], 1,
            [{"hero_id": 236, "hero_blood": 0, "hero_max_blood": 1000000},
             {"hero_id": 9002, "hero_blood": 300000, "hero_max_blood": 1000000}],
            battle_time=360000, hits=50,
        )
        self.assertIn("5310204", state["challenge"]["scores"])

        state, effect = self.start_challenge(state, 5310205, [9002], [80478, 80483], 803)
        self.assertEqual(state["pending"]["before"][0]["hero_blood"], 300000)
        state, effect = self.finish_challenge(
            state, effect["pending_token"], 1,
            [{"hero_id": 9002, "hero_blood": 200000, "hero_max_blood": 1000000}], battle_time=180000, hits=8,
        )
        state, effect = self.start_challenge(state, 5310206, [9002], [80478, 80483], 804)
        state, effect = self.finish_challenge(
            state, effect["pending_token"], 1,
            [{"hero_id": 9002, "hero_blood": 100000, "hero_max_blood": 1000000}], battle_time=140000, hits=5,
        )
        self.assertEqual(state["challenge"]["best_affixes"], 2)
        old_boss4_best = state["challenge"]["stage_best"]["5310206"]
        state, effect = self.start_challenge(state, 5310206, [9002], [80478, 80483], 805)
        self.assertTrue(state["pending"]["retry"])
        self.assertEqual(state["challenge"]["scores"].keys(), {"5310203", "5310204", "5310205"})
        state, effect = self.finish_challenge(
            state, effect["pending_token"], 1,
            [{"hero_id": 9002, "hero_blood": 50000, "hero_max_blood": 1000000}], battle_time=300001, hits=30,
        )
        self.assertEqual(state["challenge"]["stage_best"]["5310206"], old_boss4_best)
        expected_total = sum(state["challenge"]["scores"].values())
        self.tick += 1
        state, effect = hodur.apply(state, "challenge_settle", {"activity_id": hodur.ACTIVITY_ID}, self.tick)
        self.assertEqual(state["challenge"]["best_score"], expected_total)
        self.assertFalse(state["challenge"]["active"])
        self.assertEqual(state["challenge"]["stage_best"]["5310206"], old_boss4_best)
        self.assertEqual(state["challenge"]["best_affixes"], 2)

    def test_captured_native_snapshot_preserves_facts_and_blocks_unsafe_resume(self):
        state = self.finish_all_normal(check_options=False)
        state, effect = self.start_challenge(state, 5310203, [236], [80478], 900)
        state, effect = self.finish_challenge(
            state, effect["pending_token"], 1,
            [{"hero_id": 236, "hero_blood": 800000, "hero_max_blood": 1000000}], battle_time=100000, hits=0,
        )
        state["challenge"]["best_score"] = 777777
        native = hodur.render(state)
        native_copy = deepcopy(native)
        captured = hodur.init("12345678-1234-5678-1234-567812345679", self.tick + 1, origin="captured", captured=native)
        self.assertEqual(native, native_copy)
        self.assertEqual(captured["normal"]["1"]["clears"]["5310220"], 1)
        self.assertEqual(captured["challenge"]["best_score"], 777777)
        self.assertEqual(captured["challenge"]["scores"]["5310203"], state["challenge"]["scores"]["5310203"])
        self.assertTrue(captured["challenge"]["active"])
        with self.assertRaisesRegex(hodur.HodurError, "private-attempt-context-unavailable"):
            hodur.challenge_entry_plan(captured, hodur.ACTIVITY_ID, 5310204, [236], [80478])
        captured, effect = hodur.apply(captured, "challenge_settle", {"activity_id": hodur.ACTIVITY_ID}, self.tick + 2)
        self.assertEqual(captured["challenge"]["best_score"], 777777)
        self.assertIsNone(effect["push_89421"])

    def test_normalized_capture_can_resume_and_roundtrips_private_run_fields(self):
        state = self.finish_all_normal(check_options=False)
        state, effect = self.start_challenge(state, 5310203, [236], [80478], 950)
        state, _ = self.finish_challenge(
            state, effect["pending_token"], 1,
            [{"hero_id": 236, "hero_blood": 800000, "hero_max_blood": 1000000}], battle_time=100000, hits=0,
        )
        captured = {"normal": deepcopy(state["normal"]), "challenge": deepcopy(state["challenge"])}
        restored = hodur.init("12345678-1234-5678-1234-567812345680", self.tick + 1, origin="captured", captured=captured)
        self.assertEqual(restored["challenge"]["scores"], state["challenge"]["scores"])
        self.assertEqual(restored["challenge"]["last_stage"], 5310203)
        plan = hodur.challenge_entry_plan(restored, hodur.ACTIVITY_ID, 5310204, [236], [80478])
        self.assertFalse(plan["retry"])
        self.assertEqual(plan["before"][0]["hero_blood"], 800000)
        captured["normal"]["1"]["clears"].clear()
        self.assertTrue(restored["normal"]["1"]["clears"])

    def test_strict_ids_tokens_rollback_overflow_and_input_immutability(self):
        state = self.state
        state_before = deepcopy(state)
        body = {"activity_id": hodur.ACTIVITY_ID, "stage_id": 5310220, "battle_id": 1000}
        body_before = deepcopy(body)
        with self.assertRaisesRegex(hodur.HodurError, "timestamp-rollback"):
            hodur.apply(state, "normal_begin", body, NOW - 1)
        self.assertEqual(state, state_before)
        self.assertEqual(body, body_before)
        with self.assertRaises(hodur.HodurError):
            hodur.apply(state, "normal_begin", {**body, "battle_id": True}, NOW + 1)
        with self.assertRaises(hodur.HodurError):
            hodur.normal_entry_plan(state, hodur.ACTIVITY_ID, True)
        with self.assertRaises(hodur.HodurError):
            hodur.init(SAVE_ID, True)

        self.tick += 1
        begun, effect = hodur.apply(state, "normal_begin", body, self.tick)
        self.assertEqual(state, state_before)
        self.assertEqual(body, body_before)
        team_identity = id(begun["pending"]["team"])
        hodur.validate(begun)
        self.assertEqual(id(begun["pending"]["team"]), team_identity)
        effect_copy = deepcopy(effect)
        begun["pending"]["token"] = "0" * 64
        self.assertEqual(effect, effect_copy)
        with self.assertRaisesRegex(hodur.HodurError, "pending-token-binding-invalid"):
            hodur.validate(begun)
        too_large_total = deepcopy(self.state)
        too_large_total["challenge"].update(active=True, heroes=[{"hero_id": 1, "hero_blood": 1, "hero_max_blood": 1}],
                                           scores={str(stage): 0xFFFFFFFF for stage in CHAPTERS[4]["stages"]},
                                           affixes=[], last_stage=5310206, last_result=1)
        with self.assertRaises(hodur.HodurError):
            hodur.validate(too_large_total)

    def test_missing_legacy_is_explicit_and_does_not_infer_history_or_rewards(self):
        state = hodur.init(SAVE_ID, NOW, origin="missing_legacy")
        self.assertEqual(state["origin"], "missing_legacy")
        with self.assertRaisesRegex(hodur.HodurError, "normal-previous-chapter-history-incomplete"):
            hodur.normal_entry_plan(state, hodur.ACTIVITY_ID, 5310213)
        self.assertEqual(state["challenge"]["best_score"], 0)
        self.assertEqual(state["challenge"]["best_affixes"], 0)
        self.assertEqual(hodur.get_resident_tasks(), hodur.get_resident_tasks())


if __name__ == "__main__":
    unittest.main()
