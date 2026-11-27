from __future__ import annotations

from copy import deepcopy
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h09_hodur as hodur
from v5_server.business import h09_hodur_projector as projector_module


SAVE_ID = "12345678-1234-4234-8234-123456789abc"
OTHER_SAVE_ID = "12345678-1234-4234-8234-123456789abd"
NOW = 1_794_800_000
PROVIDER_COMMAND = 89421
CONTEXT_KEY = -75
PROJECTIONS = hodur.get_native_projections()
CHAPTERS = {int(key): row for key, row in PROJECTIONS["chapters"].items()}
EVENTS = {int(key): row for key, row in PROJECTIONS["events"].items()}
STAGES = {int(key): row for key, row in PROJECTIONS["stages"].items()}


def make_values(*, origin: str = "fresh", initial_time: int = NOW, provider=None) -> dict:
    values = {
        CONTEXT_KEY: {
            "version": 1,
            "save_id": SAVE_ID,
            "initial_time": initial_time,
            "origin": origin,
        },
        17009: {"keep": ["sibling", 7]},
    }
    if origin == "fresh":
        values[0] = {"fresh_policy_version": 10}
    if provider is not None:
        values[PROVIDER_COMMAND] = deepcopy(provider)
    return values


class HodurProjectorTests(unittest.TestCase):
    def setUp(self):
        self.tick = NOW
        self.battle_id = 1000
        self.values = make_values()
        self.own = {"opaque": [3, 4]}
        self.balances = {1: 100, 2: 250}
        self.sources = {1: 11, 2: 22}
        self.projector = projector_module.Projector(self.values)

    def _next_time(self) -> int:
        self.tick += 1
        return self.tick

    def _run(self, projector, action, body, *, values=None, at=None):
        values = self.values if values is None else values
        at = self._next_time() if at is None else at
        inputs_before = deepcopy((self.own, values, self.balances, self.sources))
        tx = projector_module.make_intent(
            projector, action, body, at, self.own, values, self.balances, self.sources,
        )
        projector_before = deepcopy(projector.private_response_dto())
        trial, next_balances, next_sources = projector.preview(
            tx, self.own, values, self.balances, self.sources,
        )
        self.assertIsNot(trial, projector)
        self.assertIsNot(next_balances, self.balances)
        self.assertIsNot(next_sources, self.sources)
        self.assertEqual(next_balances, self.balances)
        self.assertEqual(next_sources, self.sources)
        self.assertEqual((self.own, values, self.balances, self.sources), inputs_before)
        self.assertEqual(projector.private_response_dto(), projector_before)
        self.assertEqual(projector.apply(tx, self.own, values, self.balances, self.sources), [])
        self.assertEqual((self.own, values, self.balances, self.sources), inputs_before)
        self.assertEqual(projector.private_response_dto(), trial.private_response_dto())
        return tx, trial

    def _normal_begin_result(self, stage_id: int):
        self.battle_id += 1
        _tx, begun = self._run(
            self.projector,
            "normal_begin",
            {"activity_id": hodur.ACTIVITY_ID, "stage_id": stage_id, "battle_id": self.battle_id},
        )
        token = begun.private_state_dto()["pending"]["token"]
        self._run(self.projector, "normal_result", {"token": token, "result": 1})

    def _complete_normal(self):
        for chapter_id in (1, 2, 3):
            for stage_id in CHAPTERS[chapter_id]["stages"]:
                event_id = STAGES[stage_id]["event_lock"]
                if event_id:
                    option_id = EVENTS[event_id]["options"][0]
                    self._run(
                        self.projector,
                        "normal_select",
                        {"activity_id": hodur.ACTIVITY_ID, "chapter_id": chapter_id, "option_id": option_id},
                    )
                self._normal_begin_result(stage_id)

    def _challenge_begin(self, stage_id, team, affixes):
        self.battle_id += 1
        return self._run(
            self.projector,
            "challenge_begin",
            {
                "activity_id": hodur.ACTIVITY_ID,
                "stage_id": stage_id,
                "battle_id": self.battle_id,
                "team": list(team),
                "affixes": list(affixes),
            },
        )

    def _challenge_result(self, token, result, rows, *, battle_time=None, hits=None):
        body = {"token": token, "result": result, "hp": deepcopy(rows)}
        if battle_time is not None:
            body["battle_time"] = battle_time
        if hits is not None:
            body["total_hitted_num"] = hits
        return self._run(self.projector, "challenge_result", body)

    def test_finite_metadata_and_preview_apply_do_not_touch_economics(self):
        self.assertEqual(projector_module.PROVIDER_COMMAND, 89421)
        self.assertEqual(projector_module.REPLAY_KEY, (89421, "hodur-v1"))
        self.assertEqual(projector_module.TRANSACTION_KINDS, {"hodur_v1"})
        self.assertEqual(projector_module.TARGET_ID, hodur.ACTIVITY_ID)
        self.assertEqual(
            projector_module.ACTIONS,
            (
                "normal_select", "normal_reset", "normal_begin", "normal_result",
                "challenge_begin", "challenge_result", "challenge_settle",
            ),
        )
        self.assertTrue(projector_module.NO_TASK_EFFECT)
        self.assertTrue(projector_module.RENDER_LAST)
        self.assertEqual(projector_module.RPC_SPECS, {})
        self.assertEqual(projector_module.DEPENDENCY_PROVIDER_COMMANDS, ())
        self.assertEqual(projector_module.EXTRA_PROVIDER_COMMANDS, ())
        self.assertEqual(set(vars(self.projector)), {"_provider", "_fresh", "_state", "_effects", "_changed"})
        self.assertIsNone(self.projector.private_state_dto())

        body = {"activity_id": hodur.ACTIVITY_ID, "stage_id": 5310220, "battle_id": 4001}
        tx, preview = self._run(self.projector, "normal_begin", body)
        projector_module.validate_intent(tx)
        self.assertEqual(tx["kind"], "hodur_v1")
        self.assertEqual(tx["target_id"], hodur.ACTIVITY_ID)
        self.assertEqual(tx["items"], [])
        self.assertEqual(set(tx), {"kind", "target_id", "items", "timestamp", "request"})
        self.assertEqual(
            set(tx["request"]),
            {"action", "body", "context", "before_sha256", "after_sha256", "effect_sha256"},
        )
        response = preview.private_response_dto()
        effects = response["effects"]
        self.assertEqual(set(response), {"effects", "changed", "state"})
        self.assertEqual(effects["items"], [])
        self.assertEqual(effects["action"], "normal_begin")
        self.assertEqual(effects["engine_effect"]["push_89421"], None)
        self.assertEqual(effects["engine_effect"]["pending_token"], response["state"]["pending"]["token"])
        self.assertEqual(self.balances, {1: 100, 2: 250})
        self.assertEqual(self.sources, {1: 11, 2: 22})
        self.assertEqual(self.own, {"opaque": [3, 4]})
        token = response["state"]["pending"]["token"]
        self._run(self.projector, "normal_result", {"token": token, "result": 0})
        self.assertNotIn("5310220", self.projector.private_state_dto()["normal"]["1"]["clears"])
        self.assertIsNone(self.projector.last_effects()["engine_effect"]["push_89421"])

    def test_all_normal_chapters_events_reset_and_historical_task_lower_bounds(self):
        self._complete_normal()
        state = self.projector.private_state_dto()
        self.assertTrue(all(len(state["normal"][str(chapter)]["clears"]) == len(CHAPTERS[chapter]["stages"])
                            for chapter in (1, 2, 3)))
        self.assertEqual(sum(len(row["events_ever"]) for row in state["normal"].values()), 7)
        self.assertEqual(
            [row["task_id"] for row in self.projector.last_effects()["engine_effect"]["task_lower_bounds"]],
            [60529, 60530, 60531, 60532],
        )

        for chapter_id in (1, 2, 3):
            self._run(
                self.projector,
                "normal_reset",
                {"activity_id": hodur.ACTIVITY_ID, "chapter_id": chapter_id},
            )
        reset = self.projector.private_state_dto()
        for record in reset["normal"].values():
            self.assertTrue(record["clears"])
            self.assertEqual(set(record["clears"].values()), {0})
            self.assertEqual(record["options"], [])
            self.assertTrue(record["events_ever"])
        self.assertEqual(
            [row["task_id"] for row in self.projector.last_effects()["engine_effect"]["task_lower_bounds"]],
            [60529, 60530, 60531, 60532],
        )

        _tx, begun = self._challenge_begin(5310203, [236], [80478])
        self.assertEqual(len(begun.private_state_dto()["challenge"]["scores"]), 0)
        self._run(self.projector, "challenge_settle", {"activity_id": hodur.ACTIVITY_ID})
        self.assertIsNone(self.projector.last_effects()["engine_effect"]["push_89421"])

    def test_challenge_four_boss_retry_hp_carry_best_replay_and_early_settle(self):
        self._complete_normal()
        _tx, begun = self._challenge_begin(5310203, [236, 9001, 9002], [80478, 80483])
        first_token = begun.private_state_dto()["pending"]["token"]
        self.assertIsNotNone(begun.last_effects()["engine_effect"]["push_89421"])
        _tx, first_result = self._challenge_result(
            first_token,
            1,
            [
                {"hero_id": 236, "hero_blood": 900000, "hero_max_blood": 1000000},
                {"hero_id": 9001, "hero_blood": 0, "hero_max_blood": 1000000},
                {"hero_id": 9002, "hero_blood": 500000, "hero_max_blood": 1000000},
            ],
            battle_time=120000,
            hits=3,
        )
        first_score = first_result.private_state_dto()["challenge"]["scores"]["5310203"]

        _tx, boss2 = self._challenge_begin(5310204, [236, 9002], [80483, 80478])
        self.assertTrue(boss2.private_state_dto()["pending"]["retry"] is False)
        self.assertEqual(boss2.private_state_dto()["pending"]["before"][2]["hero_id"], 9001)
        failed_token = boss2.private_state_dto()["pending"]["token"]
        _tx, failed = self._challenge_result(
            failed_token,
            0,
            [
                {"hero_id": 236, "hero_blood": 0, "hero_max_blood": 1000000},
                {"hero_id": 9002, "hero_blood": 400000, "hero_max_blood": 1000000},
            ],
        )
        failed_state = failed.private_state_dto()
        self.assertNotIn("5310204", failed_state["challenge"]["scores"])
        self.assertEqual(
            next(row["hero_blood"] for row in failed_state["challenge"]["heroes"] if row["hero_id"] == 9001),
            0,
        )

        _tx, retry = self._challenge_begin(5310204, [236, 9002], [80478, 80483])
        retry_state = retry.private_state_dto()
        self.assertTrue(retry_state["pending"]["retry"])
        self.assertEqual(retry_state["challenge"]["retry_stage"], 5310204)
        retry_token = retry_state["pending"]["token"]
        _tx, second_result = self._challenge_result(
            retry_token,
            1,
            [
                {"hero_id": 236, "hero_blood": 0, "hero_max_blood": 1000000},
                {"hero_id": 9002, "hero_blood": 300000, "hero_max_blood": 1000000},
            ],
            battle_time=360000,
            hits=50,
        )
        second_score = second_result.private_state_dto()["challenge"]["scores"]["5310204"]

        for stage_id, hp_after in ((5310205, 200000), (5310206, 100000)):
            _tx, stage = self._challenge_begin(stage_id, [9002], [80478, 80483])
            token = stage.private_state_dto()["pending"]["token"]
            self.assertEqual(stage.private_state_dto()["pending"]["before"][0]["hero_blood"],
                             300000 if stage_id == 5310205 else 200000)
            _tx, stage = self._challenge_result(
                token, 1,
                [{"hero_id": 9002, "hero_blood": hp_after, "hero_max_blood": 1000000}],
                battle_time=180000 if stage_id == 5310205 else 140000,
                hits=8 if stage_id == 5310205 else 5,
            )
        challenge = self.projector.private_state_dto()["challenge"]
        best_boss4 = challenge["stage_best"]["5310206"]
        self.assertEqual(len(challenge["scores"]), 4)
        self.assertEqual(challenge["best_affixes"], 2)

        _tx, replay = self._challenge_begin(5310206, [9002], [80478, 80483])
        replay_token = replay.private_state_dto()["pending"]["token"]
        self._challenge_result(
            replay_token, 1,
            [{"hero_id": 9002, "hero_blood": 50000, "hero_max_blood": 1000000}],
            battle_time=300001, hits=30,
        )
        after_replay = self.projector.private_state_dto()["challenge"]
        self.assertEqual(after_replay["stage_best"]["5310206"], best_boss4)
        self.assertEqual(after_replay["scores"]["5310203"], first_score)
        self.assertEqual(after_replay["scores"]["5310204"], second_score)
        total_before_settle = sum(after_replay["scores"].values())

        self._run(self.projector, "challenge_settle", {"activity_id": hodur.ACTIVITY_ID})
        settled = self.projector.private_state_dto()["challenge"]
        self.assertEqual(settled["best_score"], total_before_settle)
        self.assertFalse(settled["active"])
        self.assertEqual(settled["stage_best"]["5310206"], best_boss4)
        self.assertIsNone(self.projector.last_effects()["engine_effect"]["push_89421"])

        _tx, early = self._challenge_begin(5310203, [236], [80478])
        early_token = early.private_state_dto()["pending"]["token"]
        self._challenge_result(
            early_token, 1,
            [{"hero_id": 236, "hero_blood": 700000, "hero_max_blood": 1000000}],
            battle_time=150000, hits=10,
        )
        partial_best = self.projector.private_state_dto()["challenge"]["scores"]["5310203"]
        self._run(self.projector, "challenge_settle", {"activity_id": hodur.ACTIVITY_ID})
        settled_early = self.projector.private_state_dto()["challenge"]
        self.assertEqual(settled_early["best_score"], max(total_before_settle, partial_best))
        self.assertEqual(settled_early["scores"], {})

    def test_frozen_context_replay_uses_intent_time_and_only_live_save_identity(self):
        tx = projector_module.make_intent(
            self.projector,
            "normal_begin",
            {"activity_id": hodur.ACTIVITY_ID, "stage_id": 5310220, "battle_id": 5551},
            NOW + 1,
            self.own,
            self.values,
            self.balances,
            self.sources,
        )
        future_values = make_values(initial_time=NOW + 500)
        future_projector = projector_module.Projector(future_values)
        before_values = deepcopy(future_values)
        future_projector.apply(tx, self.own, future_values, self.balances, self.sources)
        self.assertEqual(future_values, before_values)
        self.assertEqual(future_projector.private_state_dto()["last_time"], NOW + 1)
        self.assertEqual(future_projector.private_state_dto()["last_time"], tx["timestamp"])
        self.assertEqual(future_projector.private_state_dto()["origin"], "fresh")
        self.assertEqual(future_projector.private_state_dto()["pending"]["battle_id"], 5551)

        wrong_save_values = make_values()
        wrong_save_values[CONTEXT_KEY]["save_id"] = OTHER_SAVE_ID
        wrong_save = projector_module.Projector(wrong_save_values)
        before = wrong_save.private_response_dto()
        with self.assertRaisesRegex(ValueError, "save-id-mismatch"):
            wrong_save.apply(tx, self.own, wrong_save_values, self.balances, self.sources)
        self.assertEqual(wrong_save.private_response_dto(), before)

    def test_hash_and_frozen_context_tampering_fail_without_mutation(self):
        body = {"activity_id": hodur.ACTIVITY_ID, "stage_id": 5310220, "battle_id": 5661}
        tx = projector_module.make_intent(
            self.projector, "normal_begin", body, NOW + 1, self.own,
            self.values, self.balances, self.sources,
        )
        variants = []
        bad = deepcopy(tx)
        bad["request"]["before_sha256"] = "0" * 64
        variants.append(bad)
        bad = deepcopy(tx)
        bad["request"]["after_sha256"] = "0" * 64
        variants.append(bad)
        bad = deepcopy(tx)
        bad["request"]["effect_sha256"] = "0" * 64
        variants.append(bad)
        bad = deepcopy(tx)
        bad["request"]["body"]["battle_id"] += 1
        variants.append(bad)
        bad = deepcopy(tx)
        bad["request"]["context"]["initial_time"] = NOW - 1
        variants.append(bad)

        for invalid in variants:
            projector = projector_module.Projector(make_values())
            before = projector.private_response_dto()
            with self.subTest(request=invalid["request"]):
                with self.assertRaises(ValueError):
                    projector.apply(invalid, self.own, self.values, self.balances, self.sources)
                self.assertEqual(projector.private_response_dto(), before)

    def test_captured_and_missing_legacy_rendering_are_read_only_and_source_bound(self):
        captured_state = hodur.init(SAVE_ID, NOW, origin="captured", captured={})
        captured_provider = hodur.render(captured_state)
        captured_values = make_values(origin="captured", provider=captured_provider)
        captured_values[0] = {"fresh_policy_version": 10}
        captured = projector_module.Projector(captured_values)
        self.assertFalse(captured._fresh)
        source_before = deepcopy(captured_values[PROVIDER_COMMAND])
        current = captured.current(captured_values, self.balances, self.sources, NOW + 50)
        self.assertEqual(current["origin"], "captured")
        self.assertIsNone(captured.private_state_dto())
        self.assertFalse(captured.changed())
        self.assertEqual(captured.last_effects(), {})
        output = {**deepcopy(captured_values), 17023: {"other": True}}
        output[PROVIDER_COMMAND] = {"wrong": "stale"}
        returned = captured.render_into(output)
        self.assertIs(returned, output)
        self.assertEqual(output[PROVIDER_COMMAND], source_before)
        self.assertEqual(output[17023], {"other": True})
        self.assertEqual(captured_values[PROVIDER_COMMAND], source_before)

        missing_values = make_values(origin="missing_legacy")
        missing = projector_module.Projector(missing_values)
        read_only = missing.current(missing_values, self.balances, self.sources, NOW + 1)
        self.assertEqual(read_only["origin"], "missing_legacy")
        self.assertIsNone(missing.private_state_dto())
        missing_view = missing.render_into(deepcopy(missing_values))
        self.assertNotIn(PROVIDER_COMMAND, missing_view)
        self.assertIn(17009, missing_view)
        self.assertIsNone(missing._provider)
        self.assertFalse(missing.changed())

        self._run(
            missing,
            "normal_begin",
            {"activity_id": hodur.ACTIVITY_ID, "stage_id": 5310220, "battle_id": 7331},
            values=missing_values,
        )
        self.assertEqual(missing.private_state_dto()["origin"], "missing_legacy")
        rendered = missing.render_into(missing_values)
        self.assertIn(PROVIDER_COMMAND, rendered)
        self.assertEqual(rendered[PROVIDER_COMMAND], hodur.render(missing.private_state_dto()))
        self.assertEqual(rendered[17009], {"keep": ["sibling", 7]})

    def test_strict_intent_body_context_hash_and_bound_rejection(self):
        body = {"activity_id": hodur.ACTIVITY_ID, "stage_id": 5310220, "battle_id": 9001}
        tx = projector_module.make_intent(
            self.projector, "normal_begin", body, NOW + 1, self.own,
            self.values, self.balances, self.sources,
        )
        projector_module.validate_intent(tx)

        variants = []
        bad = deepcopy(tx)
        bad["unknown"] = 1
        variants.append(bad)
        bad = deepcopy(tx)
        bad["target_id"] = True
        variants.append(bad)
        bad = deepcopy(tx)
        bad["items"] = [{"item_id": 1001}]
        variants.append(bad)
        bad = deepcopy(tx)
        bad["timestamp"] = True
        variants.append(bad)
        bad = deepcopy(tx)
        bad["request"]["body"]["extra"] = 1
        variants.append(bad)
        bad = deepcopy(tx)
        bad["request"]["body"]["battle_id"] = True
        variants.append(bad)
        bad = deepcopy(tx)
        bad["request"]["action"] = "normal_begin;other"
        variants.append(bad)
        bad = deepcopy(tx)
        bad["request"]["context"]["initial_time"] = NOW + 2
        variants.append(bad)
        bad = deepcopy(tx)
        bad["request"]["context"]["save_id"] = SAVE_ID.upper()
        variants.append(bad)
        bad = deepcopy(tx)
        bad["request"]["body"]["team"] = [236, 236]
        variants.append(bad)
        bad = deepcopy(tx)
        bad["request"]["body"]["battle_id"] = 1.5
        variants.append(bad)

        for invalid in variants:
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    projector_module.validate_intent(invalid)

        invalid_values = make_values()
        invalid_values[0] = {"fresh_policy_version": True}
        invalid_projector = projector_module.Projector(invalid_values)
        with self.assertRaises(ValueError):
            invalid_projector.current(invalid_values, self.balances, self.sources, NOW + 1)

        overlarge = make_values(origin="captured", provider={})
        overlarge[PROVIDER_COMMAND] = {"blob": "x" * (projector_module.MAX_STATE_BYTES + 1)}
        # The original capture object has the same finite 128 KiB boundary as
        # states, effects, and intents.
        with self.assertRaises(ValueError):
            projector_module.Projector(overlarge)


if __name__ == "__main__":
    unittest.main()
