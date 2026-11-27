import unittest
from copy import deepcopy

from v5_server.business import h09_core_challenge_scope as scope
from v5_server.business import h09_core_verification_conditions as conditions
from v5_server.business import h09_core_verification_data as catalog


SAVE_ID = "d5bb7620-2270-4e8f-b153-c7d0dd715801"


def activity_row(activity_id, *, start=100, stop=500, state=1, template=None):
    config = catalog.get_activity(activity_id)
    return {
        "activity_id": activity_id,
        "template": config["activity_template"] if template is None else template,
        "state": state,
        "start_time": start,
        "stop_time": stop,
    }


def provider_for_stage(mode, stage_id, *, parent=None, child=None):
    identity = scope.get_stage_identity(mode, stage_id)
    if identity is None:
        raise AssertionError("test stage is outside the static catalog")
    _, _, _, child_id, parent_id = identity
    parent_row = activity_row(
        parent_id, **({} if parent is None else parent)
    )
    child_row = activity_row(
        child_id, **({} if child is None else child)
    )
    return {"activity_list": [parent_row, child_row]}


def task_for_type(condition_type):
    for task_id in sorted(catalog.CHALLENGE_REWARD_IDS):
        reward = catalog.get_challenge_reward(task_id)
        condition = conditions.get_condition(reward["condition"])
        if (type(condition) is dict
                and condition.get("type") == condition_type):
            return task_id
    raise AssertionError("condition type has no task")


def task_with_condition_zero():
    for task_id in sorted(catalog.CHALLENGE_REWARD_IDS):
        if catalog.get_challenge_reward(task_id)["condition"] == 0:
            return task_id
    raise AssertionError("condition zero has no task")


class CoreChallengeScopeTests(unittest.TestCase):
    def test_closed_stage_directory_has_exact_four_groups(self):
        identities = scope.get_stage_identities()
        self.assertEqual(len(identities), 56)
        self.assertEqual(len({row[1] for row in identities}), 56)
        self.assertEqual(
            {mode: len(scope.get_stage_identities(mode)) for mode in (1, 2, 3, 4)},
            {1: 15, 2: 9, 3: 8, 4: 24},
        )
        self.assertEqual(
            {mode: {row[2] for row in scope.get_stage_identities(mode)}
             for mode in (1, 2, 3, 4)},
            {1: {88}, 2: {90}, 3: {91}, 4: {93}},
        )
        self.assertEqual(
            scope.get_stage_identity(1, 3092001),
            (1, 3092001, 88, 3539501, 3539301),
        )
        self.assertEqual(
            scope.get_stage_identity(4, 3093111),
            (4, 3093111, 93, 4343501, 4343301),
        )
        self.assertIsNone(scope.get_stage_identity(1, 3092011))
        self.assertIsNone(scope.get_stage_identity(5, 3092001))

        for mode, stage_id, battle_type, child, parent in identities:
            with self.subTest(mode=mode, stage_id=stage_id):
                native = catalog.get_challenge_stage(mode, stage_id)
                self.assertEqual(native["native_battle"]["type"], battle_type)
                self.assertEqual(native["native_mode"]["activity_id"], child)
                self.assertEqual(catalog.get_activity(parent)["id"], parent)

    def test_11304_closes_one_reward_task_per_native_stage(self):
        tasks = []
        stages = set()
        for task_id in sorted(catalog.CHALLENGE_REWARD_IDS):
            reward = catalog.get_challenge_reward(task_id)
            condition = conditions.get_condition(reward["condition"])
            if type(condition) is not dict or condition.get("type") != 11304:
                continue
            self.assertEqual(len(condition["params"]), 1)
            stage_id = condition["params"][0]
            stage_identity = scope.get_stage_identity(
                next(mode for mode in (1, 2, 3, 4)
                     if stage_id in catalog.CHALLENGE_MODE_STAGE_IDS[mode]),
                stage_id,
            )
            self.assertEqual(reward["activity_id"], stage_identity[3])
            self.assertNotIn(stage_id, stages)
            stages.add(stage_id)
            tasks.append(task_id)
        self.assertEqual(len(tasks), 56)
        self.assertEqual(stages, {identity[1] for identity in scope.get_stage_identities()})

    def test_active_window_intersects_parent_and_child_and_keeps_open_stop(self):
        provider = provider_for_stage(
            1,
            3092001,
            parent={"start": 120, "stop": 0},
            child={"start": 100, "stop": 250},
        )
        window = scope.active_window(1, 3539501, provider, 120)
        self.assertEqual(window["mode"], 1)
        self.assertEqual(window["child_activity_id"], 3539501)
        self.assertEqual(window["parent_activity_id"], 3539301)
        self.assertEqual(window["absolute_start"], 120)
        self.assertEqual(window["window_stop"], 250)
        self.assertEqual(window["source_command"], 11001)

        open_provider = provider_for_stage(
            1,
            3092001,
            parent={"start": 0, "stop": 0},
            child={"start": 0, "stop": 0},
        )
        self.assertEqual(
            scope.active_window(1, 3539501, open_provider, 0)["window_stop"], 0
        )

    def test_activity_window_boundaries_are_half_open(self):
        provider = provider_for_stage(
            2,
            3092011,
            parent={"start": 120, "stop": 300},
            child={"start": 100, "stop": 250},
        )
        self.assertEqual(
            scope.active_window(2, 3640501, provider, 120)["absolute_start"], 120
        )
        self.assertEqual(
            scope.active_window(2, 3640501, provider, 249)["window_stop"], 250
        )
        with self.assertRaisesRegex(ValueError, "not-started"):
            scope.active_window(2, 3640501, provider, 119)
        with self.assertRaisesRegex(ValueError, "expired"):
            scope.active_window(2, 3640501, provider, 250)

    def test_reused_activity_identity_uses_absolute_intersection_start(self):
        first = provider_for_stage(
            1,
            3092001,
            parent={"start": 100},
            child={"start": 140},
        )
        second = provider_for_stage(
            1,
            3092001,
            parent={"start": 200},
            child={"start": 180},
        )
        first_window = scope.active_window(1, 3539501, first, 220)
        second_window = scope.active_window(1, 3539501, second, 220)
        first_claim = scope.clear_claim(
            first_window, 40301, [3092001], save_id=SAVE_ID
        )
        second_claim = scope.clear_claim(
            second_window, 40301, [3092001], save_id=SAVE_ID
        )
        self.assertEqual(first_claim["receipt_identity"][4], 140)
        self.assertEqual(second_claim["receipt_identity"][4], 200)
        self.assertNotEqual(
            first_claim["receipt_identity"], second_claim["receipt_identity"]
        )

    def test_only_mode4_reward_parent_normalizes_to_its_child(self):
        provider = provider_for_stage(4, 3092111)
        window = scope.active_window(4, 4343301, provider, 200, for_reward=True)
        self.assertEqual(window["child_activity_id"], 4343501)
        self.assertEqual(window["parent_activity_id"], 4343301)
        with self.assertRaisesRegex(ValueError, "activity-out-of-scope"):
            scope.active_window(4, 4343301, provider, 200)
        with self.assertRaisesRegex(ValueError, "activity-out-of-scope"):
            scope.active_window(1, 3539301, provider_for_stage(1, 3092001), 200)
        with self.assertRaisesRegex(ValueError, "activity-out-of-scope"):
            scope.active_window(4, 4343401, provider, 200)

    def test_active_window_rejects_missing_duplicate_unknown_and_bad_template_rows(self):
        provider = provider_for_stage(1, 3092001)
        with self.assertRaisesRegex(ValueError, "source-unavailable"):
            scope.active_window(1, 3539501, None, 200)
        with self.assertRaisesRegex(ValueError, "scope-missing"):
            scope.active_window(1, 3539501, {"activity_list": []}, 200)
        with self.assertRaisesRegex(ValueError, "row-duplicate"):
            scope.active_window(
                1,
                3539501,
                {"activity_list": provider["activity_list"] +
                 [deepcopy(provider["activity_list"][0])]},
                200,
            )
        bad_template = deepcopy(provider)
        bad_template["activity_list"][0]["template"] += 1
        with self.assertRaisesRegex(ValueError, "template-mismatch"):
            scope.active_window(1, 3539501, bad_template, 200)
        with self.assertRaisesRegex(ValueError, "activity-out-of-scope"):
            scope.active_window(1, 9999999, provider, 200)

    def test_active_window_rejects_inactive_and_invalid_state_rows(self):
        cases = (
            ({"state": 0}, 200, "closed"),
            ({"start": 250}, 200, "not-started"),
            ({"stop": 200}, 200, "expired"),
            ({"state": True}, 200, "must-be-integer"),
            ({"start": 1.5}, 200, "must-be-integer"),
        )
        for changes, now, reason in cases:
            with self.subTest(changes=changes):
                provider = provider_for_stage(1, 3092001, child=changes)
                with self.assertRaisesRegex((TypeError, ValueError), reason):
                    scope.active_window(1, 3539501, provider, now)

    def test_clear_claim_returns_exact_reward_and_stable_scoped_receipt(self):
        provider = provider_for_stage(
            1,
            3092001,
            parent={"start": 100},
            child={"start": 150},
        )
        window = scope.active_window(1, 3539501, provider, 200)
        result = scope.clear_claim(
            window, 40301, [3092001, 3092002], save_id=SAVE_ID
        )
        reward = catalog.get_challenge_reward(40301)
        self.assertEqual(result["reward"], reward["reward"])
        self.assertEqual(result["condition_type"], 11304)
        self.assertEqual(result["stage_id"], 3092001)
        self.assertEqual(
            result["receipt_identity"],
            ["core-cl-11304-award-v1", SAVE_ID, 1, 3539501, 150, 40301],
        )
        result["reward"][0][1] = -1
        self.assertEqual(catalog.get_challenge_reward(40301)["reward"], [[1, 100]])

    def test_clear_claim_rejects_unsettled_and_cross_scope_stages(self):
        window = scope.active_window(
            1, 3539501, provider_for_stage(1, 3092001), 200
        )
        with self.assertRaisesRegex(ValueError, "stage-not-settled"):
            scope.clear_claim(window, 40301, [3092002], save_id=SAVE_ID)
        with self.assertRaisesRegex(ValueError, "stage-out-of-scope"):
            scope.clear_claim(window, 40301, [3092001, 3092011], save_id=SAVE_ID)
        other_window = scope.active_window(
            1, 3739501, provider_for_stage(1, 3092021), 200
        )
        with self.assertRaisesRegex(ValueError, "task-out-of-scope"):
            scope.clear_claim(other_window, 40301, [3092001], save_id=SAVE_ID)

    def test_clear_claim_rejects_unsupported_zero_unknown_and_invalid_save(self):
        window = scope.active_window(
            1, 3539501, provider_for_stage(1, 3092001), 200
        )
        with self.assertRaisesRegex(ValueError, "condition-unsupported"):
            scope.clear_claim(
                window, task_for_type(11307), [3092001], save_id=SAVE_ID
            )
        with self.assertRaisesRegex(ValueError, "condition-undefined"):
            scope.clear_claim(
                window, task_with_condition_zero(), [3092001], save_id=SAVE_ID
            )
        with self.assertRaisesRegex(ValueError, "task-unknown"):
            scope.clear_claim(window, 9999999, [3092001], save_id=SAVE_ID)
        with self.assertRaisesRegex(ValueError, "save-id-invalid"):
            scope.clear_claim(window, 40301, [3092001], save_id="not-a-uuid")
        with self.assertRaisesRegex(ValueError, "save-id-required"):
            scope.clear_claim(window, 40301, [3092001])

    def test_clear_claim_requires_mode4_clear_fact_from_its_activity_scope(self):
        window = scope.active_window(
            4, 4343301, provider_for_stage(4, 3092111), 200, for_reward=True
        )
        result = scope.clear_claim(
            window, 50209, [3092111], save_id=SAVE_ID
        )
        self.assertEqual(result["stage_id"], 3092111)
        self.assertEqual(result["child_activity_id"], 4343501)
        self.assertEqual(result["receipt_identity"][2:5], [4, 4343501, 100])
        with self.assertRaisesRegex(ValueError, "stage-out-of-scope"):
            scope.clear_claim(window, 50209, [3092121], save_id=SAVE_ID)


if __name__ == "__main__":
    unittest.main()
