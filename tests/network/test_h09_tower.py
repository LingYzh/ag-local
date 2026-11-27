"""Pure synthetic tests for the bounded Tower reducer; no game/save is used."""

from copy import deepcopy
import inspect
import unittest
from unittest.mock import patch

from v5_server.business import h09_tower as tower
from v5_server.business import h09_tower_data as data


SAVE_ID = "123e4567-e89b-42d3-a456-426614174000"
AREA_ONE = 4010101
AREA_TWO = 4010102
STAGE_ONE = 4010001
STAGE_TWO = 4010002
STAGE_THREE = 4010003
STAGE_AREA_TWO_FIRST = 4010011


def fresh(last_time=0, save_id=SAVE_ID):
    return tower.init("fresh", save_id=save_id, last_time=last_time)


def captured(info_list, save_id=SAVE_ID, last_time=0):
    return tower.init(
        "captured",
        {"info_list": info_list},
        save_id=save_id,
        last_time=last_time,
    )


def begin(state, stage_id=STAGE_ONE, battle_id=1, user_level=20, hero_ids=None, now=None):
    if hero_ids is None:
        hero_ids = [101]
    if now is None:
        now = state["last_time"] + 1
    return tower.apply(
        state,
        "begin",
        {
            "stage_id": stage_id,
            "battle_id": battle_id,
            "hero_ids": hero_ids,
            "user_level": user_level,
        },
        now,
    )


def settle(state, outcome=1, elapsed_ms=1000, dead_count=0, token=None, now=None):
    if token is None:
        token = state["pending"]["token"]
    if now is None:
        now = state["last_time"] + 1
    return tower.apply(
        state,
        "settle",
        {
            "token": token,
            "outcome": outcome,
            "elapsed_ms": elapsed_ms,
            "dead_count": dead_count,
        },
        now,
    )


class TowerEngineTests(unittest.TestCase):
    def assertTowerError(self, callback, code=None):
        with self.assertRaises(ValueError) as context:
            callback()
        self.assertTrue(str(context.exception).startswith("tower-"))
        if code is not None:
            self.assertIn(f"tower-{code}:", str(context.exception))

    def test_public_exports_and_versioned_api_signatures_match_contract(self):
        self.assertEqual(
            tuple(inspect.signature(tower.apply).parameters),
            ("state", "action", "body", "now"),
        )
        self.assertEqual(
            tuple(inspect.signature(tower.init).parameters),
            ("origin", "provider41001", "save_id", "last_time"),
        )
        self.assertNotIn("ACTION_KEYS", tower.__all__)
        for name in tower.__all__:
            with self.subTest(export=name):
                self.assertTrue(hasattr(tower, name))

    def test_all_200_native_floors_advance_in_area_order_with_exact_levels_and_drops(self):
        state = fresh()
        battle_id = 1
        seen = 0

        for area_id in sorted(tower.AREA_IDS):
            sections = data.get_area(area_id)["section_id_list"]
            self.assertEqual(len(sections), 10)
            for stage_id in sections:
                stage = data.get_stage(stage_id)
                required_level = stage["native"]["level"]
                if required_level > 1:
                    denied = tower.entry_plan(state, stage_id, required_level - 1)
                    self.assertFalse(denied["allowed"])
                    self.assertEqual(denied["reason"], "level-too-low")

                plan = tower.entry_plan(state, stage_id, required_level)
                self.assertTrue(plan["allowed"], (area_id, stage_id, plan))
                before = deepcopy(state)
                state, begin_effect = begin(
                    state,
                    stage_id=stage_id,
                    battle_id=battle_id,
                    user_level=required_level,
                    hero_ids=[101, 202, 303],
                )
                self.assertEqual(state["revision"], before["revision"] + 1)
                self.assertEqual(begin_effect["action"], "begin")
                self.assertTrue(begin_effect["changed"])
                self.assertEqual(begin_effect["rewards"], [])
                self.assertEqual(begin_effect["pending_token"], state["pending"]["token"])
                pending = state["pending"]
                self.assertEqual(pending["save_id"], SAVE_ID)
                self.assertEqual(pending["revision"], state["revision"])
                self.assertEqual(pending["begin_time"], state["last_time"])
                self.assertEqual(pending["battle_id"], battle_id)
                self.assertEqual(pending["stage_id"], stage_id)
                self.assertEqual(pending["area_id"], area_id)
                self.assertEqual(pending["hero_ids"], [101, 202, 303])
                self.assertEqual(pending["user_level"], required_level)

                state, effect = settle(state)
                self.assertEqual(effect["action"], "settle")
                self.assertTrue(effect["changed"])
                self.assertIsNone(effect["pending_token"])
                self.assertEqual(effect["rewards"], stage["rewards"])
                expected_provider = {
                    "info_list": [
                        {"area": int(area), "stage": frontier}
                        for area, frontier in sorted(
                            state["frontiers"].items(), key=lambda item: int(item[0])
                        )
                    ]
                }
                self.assertEqual(effect["provider41001"], expected_provider)
                self.assertEqual(
                    effect["clear_fact"],
                    {
                        "kind": "tower_stage_clear",
                        "area_id": area_id,
                        "stage_id": stage_id,
                        "battle_id": battle_id,
                    },
                )
                self.assertEqual(state["frontiers"][str(area_id)], stage_id)
                self.assertEqual(state["last_time"], before["last_time"] + 2)
                self.assertEqual(state["last_resolution"]["settled_time"], state["last_time"])
                self.assertIsNone(state["pending"])
                seen += 1
                battle_id += 1

        self.assertEqual(seen, 200)
        self.assertEqual(len(state["frontiers"]), 20)
        self.assertEqual({int(area) for area in state["frontiers"]}, set(tower.AREA_IDS))
        self.assertEqual(
            set(state["frontiers"].values()),
            {data.get_area(area_id)["section_id_list"][-1] for area_id in tower.AREA_IDS},
        )

    def test_native_prefix_completed_floor_and_area_frontiers_are_independent(self):
        state = fresh()
        denied = tower.entry_plan(state, STAGE_TWO, 20)
        self.assertFalse(denied["allowed"])
        self.assertEqual(denied["reason"], "frontier-gap")
        self.assertTrue(tower.entry_plan(state, STAGE_ONE, 20)["allowed"])
        self.assertTrue(tower.entry_plan(state, STAGE_AREA_TWO_FIRST, 20)["allowed"])

        state, _ = begin(state, stage_id=STAGE_ONE, battle_id=1)
        state, _ = settle(state)
        self.assertFalse(tower.entry_plan(state, STAGE_ONE, 20)["allowed"])
        self.assertEqual(tower.entry_plan(state, STAGE_ONE, 20)["reason"], "stage-already-cleared")
        self.assertFalse(tower.entry_plan(state, STAGE_THREE, 20)["allowed"])
        self.assertEqual(tower.entry_plan(state, STAGE_THREE, 20)["reason"], "frontier-gap")
        self.assertTrue(tower.entry_plan(state, STAGE_TWO, 20)["allowed"])
        self.assertTrue(tower.entry_plan(state, STAGE_AREA_TWO_FIRST, 20)["allowed"])
        self.assertEqual(state["frontiers"], {str(AREA_ONE): STAGE_ONE})

        self.assertTowerError(
            lambda: begin(state, stage_id=STAGE_THREE, battle_id=2), "entry-denied"
        )

    def test_captured_provider_is_full_dto_and_stage_zero_round_trips(self):
        info_list = [
            {"area": AREA_TWO, "stage": 0},
            {"area": AREA_ONE, "stage": STAGE_TWO},
            {"area": 4010103, "stage": 4010029},
        ]
        source = {"info_list": deepcopy(info_list)}
        source_snapshot = deepcopy(source)
        state = tower.init("captured", source, save_id=SAVE_ID)
        self.assertEqual(source, source_snapshot)
        expected_frontiers = {
            str(AREA_ONE): STAGE_TWO,
            str(AREA_TWO): 0,
            "4010103": 4010029,
        }
        canonical_provider = {
            "info_list": [
                {"area": AREA_ONE, "stage": STAGE_TWO},
                {"area": AREA_TWO, "stage": 0},
                {"area": 4010103, "stage": 4010029},
            ]
        }
        self.assertEqual(state["frontiers"], expected_frontiers)
        self.assertEqual(tower.render(state), canonical_provider)
        self.assertEqual(tower.get_frontiers(state), expected_frontiers)
        self.assertEqual(tower.entry_plan(state, STAGE_ONE, 20)["reason"], "stage-already-cleared")
        self.assertEqual(tower.entry_plan(state, STAGE_TWO, 20)["reason"], "stage-already-cleared")
        self.assertTrue(tower.entry_plan(state, STAGE_THREE, 20)["allowed"])
        self.assertTrue(tower.entry_plan(state, STAGE_AREA_TWO_FIRST, 20)["allowed"])
        before_replay = deepcopy(state)
        self.assertTowerError(
            lambda: begin(state, stage_id=STAGE_ONE, battle_id=1), "entry-denied"
        )
        self.assertEqual(state, before_replay)

        replay = tower.init("captured", tower.render(state), save_id=SAVE_ID)
        self.assertEqual(tower.render(replay), canonical_provider)
        cleared, _ = begin(state, stage_id=STAGE_THREE, battle_id=2)
        self.assertEqual(cleared["pending"]["frontier_before"], STAGE_TWO)
        cleared, effect = settle(cleared)
        self.assertEqual(
            effect["provider41001"],
            {
                "info_list": [
                    {"area": AREA_ONE, "stage": STAGE_THREE},
                    {"area": AREA_TWO, "stage": 0},
                    {"area": 4010103, "stage": 4010029},
                ]
            },
        )

        zero_row = captured([{"area": AREA_ONE, "stage": 0}])
        self.assertEqual(
            tower.render(zero_row), {"info_list": [{"area": AREA_ONE, "stage": 0}]}
        )
        self.assertTrue(tower.entry_plan(zero_row, STAGE_ONE, 20)["allowed"])
        self.assertFalse(tower.entry_plan(zero_row, STAGE_TWO, 20)["allowed"])

    def test_fresh_empty_and_missing_legacy_unknown_are_distinct(self):
        new_save = fresh()
        self.assertEqual(new_save["frontiers"], {})
        self.assertEqual(tower.render(new_save), {"info_list": []})
        self.assertTrue(tower.entry_plan(new_save, STAGE_ONE, 20)["allowed"])

        unknown = tower.init("missing_legacy", save_id=SAVE_ID)
        before = deepcopy(unknown)
        self.assertIsNone(unknown["frontiers"])
        self.assertIsNone(tower.render(unknown))
        self.assertIsNone(tower.get_frontiers(unknown))
        plan = tower.entry_plan(unknown, STAGE_ONE, 20)
        self.assertFalse(plan["allowed"])
        self.assertEqual(plan["reason"], "progress-unknown")
        self.assertTowerError(lambda: begin(unknown), "entry-denied")
        self.assertEqual(unknown, before)

        known_empty = captured([])
        self.assertEqual(tower.render(known_empty), {"info_list": []})
        self.assertTrue(tower.entry_plan(known_empty, STAGE_ONE, 20)["allowed"])

    def test_provider_rejects_unknown_mismatch_duplicates_and_malformed_shapes(self):
        invalid_providers = [
            {"info_list": [{"area": 9999999, "stage": 0}]},
            {"info_list": [{"area": AREA_ONE, "stage": STAGE_AREA_TWO_FIRST}]},
            {
                "info_list": [
                    {"area": AREA_ONE, "stage": STAGE_ONE},
                    {"area": AREA_ONE, "stage": STAGE_TWO},
                ]
            },
            {"info_list": [{"area": AREA_ONE, "stage": 0, "unknown": 1}]},
            {"info_list": [{"area": True, "stage": 0}]},
            {"info_list": [{"area": AREA_ONE, "stage": False}]},
            {"info_list": ["not-a-row"]},
            {"info_list": [], "extra": 1},
            [{"area": AREA_ONE, "stage": 0}],
        ]
        for provider in invalid_providers:
            with self.subTest(provider=provider):
                self.assertTowerError(
                    lambda p=provider: tower.init("captured", p, save_id=SAVE_ID), "invalid-init"
                )
        oversized_provider = {
            "info_list": [],
            "padding": "x" * tower.MAX_STATE_BYTES,
        }
        self.assertTowerError(
            lambda: tower.init("captured", oversized_provider, save_id=SAVE_ID),
            "invalid-init",
        )

        too_many = [
            {"area": area_id, "stage": 0} for area_id in sorted(tower.AREA_IDS)
        ] + [{"area": AREA_ONE, "stage": 0}]
        self.assertTowerError(
            lambda: captured(too_many), "invalid-init"
        )
        self.assertTowerError(
            lambda: tower.init(
                "fresh", {"info_list": []}, save_id=SAVE_ID
            ),
            "invalid-init",
        )
        self.assertTowerError(
            lambda: tower.init("captured", None, save_id=SAVE_ID), "invalid-init"
        )
        self.assertTowerError(
            lambda: tower.init(
                "missing_legacy", {"info_list": []}, save_id=SAVE_ID
            ),
            "invalid-init",
        )

    def test_begin_replaces_abandoned_attempt_and_rejects_stale_duplicate_or_last_battle(self):
        state0 = fresh()
        state1, effect1 = begin(state0, battle_id=10, hero_ids=[101, 202], user_level=20)
        token1 = effect1["pending_token"]
        self.assertEqual(state1["revision"], 1)
        self.assertEqual(tower.get_pending(state1)["token"], token1)
        self.assertTowerError(lambda: begin(state1, battle_id=10), "duplicate-battle")

        state2, effect2 = begin(state1, battle_id=11, hero_ids=[303], user_level=20)
        token2 = effect2["pending_token"]
        self.assertEqual(state2["revision"], 2)
        self.assertNotEqual(token1, token2)
        self.assertEqual(state2["pending"]["hero_ids"], [303])
        before_stale = deepcopy(state2)
        self.assertTowerError(lambda: settle(state2, token=token1), "stale-result")
        self.assertEqual(state2, before_stale)

        won, _ = settle(state2, outcome=1)
        self.assertEqual(won["revision"], 3)
        self.assertEqual(won["last_resolution"]["attempt"]["battle_id"], 11)
        self.assertTowerError(lambda: settle(won, outcome=1, token=token2), "duplicate-result")
        self.assertTowerError(
            lambda: begin(won, stage_id=STAGE_TWO, battle_id=11), "duplicate-battle"
        )

    def test_loss_has_no_clear_or_rewards_and_retry_can_win(self):
        state0 = fresh()
        pending, _ = begin(state0, battle_id=1)
        token = pending["pending"]["token"]
        lost, effect = settle(
            pending, outcome=tower.OUTCOME_LOSS, elapsed_ms=9000, dead_count=2
        )
        self.assertEqual(lost["frontiers"], {})
        self.assertIsNone(lost["pending"])
        self.assertEqual(lost["last_resolution"]["outcome"], tower.OUTCOME_LOSS)
        self.assertEqual(lost["last_resolution"]["elapsed_ms"], 9000)
        self.assertEqual(lost["last_resolution"]["dead_count"], 2)
        self.assertEqual(effect["rewards"], [])
        self.assertNotIn("provider41001", effect)
        self.assertNotIn("clear_fact", effect)
        self.assertTowerError(lambda: settle(lost, token=token), "duplicate-result")
        self.assertFalse(tower.entry_plan(lost, STAGE_TWO, 20)["allowed"])

        retry, _ = begin(lost, battle_id=2)
        won, effect = settle(retry, outcome=tower.OUTCOME_WIN)
        self.assertEqual(won["frontiers"], {str(AREA_ONE): STAGE_ONE})
        self.assertEqual(effect["rewards"], data.get_stage(STAGE_ONE)["rewards"])
        self.assertEqual(
            effect["provider41001"],
            {"info_list": [{"area": AREA_ONE, "stage": STAGE_ONE}]},
        )
        self.assertIn("clear_fact", effect)

    def test_engine_only_remembers_current_and_last_battle_ids(self):
        state, _ = begin(fresh(), stage_id=STAGE_ONE, battle_id=1)
        state, _ = settle(state, outcome=1)
        state, _ = begin(state, stage_id=STAGE_TWO, battle_id=2)
        state, _ = settle(state, outcome=3)
        state, _ = begin(state, stage_id=STAGE_TWO, battle_id=3)
        state, _ = settle(state, outcome=1)
        # Lifetime uniqueness belongs to the later SQLite battle index. The
        # finite reducer can only compare the current and immediately previous IDs.
        state, _ = begin(state, stage_id=STAGE_THREE, battle_id=1)
        self.assertEqual(state["pending"]["battle_id"], 1)

    def test_action_bodies_ids_and_outcomes_are_exact_and_bounded(self):
        state = fresh()
        invalid_begins = [
            {"stage_id": STAGE_ONE, "battle_id": 1, "hero_ids": [101], "user_level": 20, "extra": 1},
            {"stage_id": True, "battle_id": 1, "hero_ids": [101], "user_level": 20},
            {"stage_id": STAGE_ONE, "battle_id": True, "hero_ids": [101], "user_level": 20},
            {"stage_id": STAGE_ONE, "battle_id": 0, "hero_ids": [101], "user_level": 20},
            {"stage_id": STAGE_ONE, "battle_id": 1 << 64, "hero_ids": [101], "user_level": 20},
            {"stage_id": STAGE_ONE, "battle_id": 1, "hero_ids": [], "user_level": 20},
            {"stage_id": STAGE_ONE, "battle_id": 1, "hero_ids": [101, 101], "user_level": 20},
            {"stage_id": STAGE_ONE, "battle_id": 1, "hero_ids": [101, 202, 303, 404], "user_level": 20},
            {"stage_id": STAGE_ONE, "battle_id": 1, "hero_ids": [True], "user_level": 20},
            {"stage_id": STAGE_ONE, "battle_id": 1, "hero_ids": [0], "user_level": 20},
            {"stage_id": STAGE_ONE, "battle_id": 1, "hero_ids": [101], "user_level": True},
            {"stage_id": STAGE_ONE, "battle_id": 1, "hero_ids": [101], "user_level": 101},
            {"stage_id": 9999999, "battle_id": 1, "hero_ids": [101], "user_level": 20},
        ]
        for body in invalid_begins:
            with self.subTest(body=body):
                self.assertTowerError(lambda b=body: tower.apply(state, "begin", b, 1))
        for action, body in (("other", {}), (True, {}), ("begin", None)):
            self.assertTowerError(lambda a=action, b=body: tower.apply(state, a, b, 1))

        pending, _ = begin(state)
        token = pending["pending"]["token"]
        invalid_settles = [
            {"token": token, "outcome": True, "elapsed_ms": 0, "dead_count": 0},
            {"token": token, "outcome": 2, "elapsed_ms": 0, "dead_count": 0},
            {"token": token, "outcome": 1, "elapsed_ms": True, "dead_count": 0},
            {"token": token, "outcome": 1, "elapsed_ms": 1 << 32, "dead_count": 0},
            {"token": token, "outcome": 1, "elapsed_ms": 0, "dead_count": -1},
            {"token": token, "outcome": 1, "elapsed_ms": 0, "dead_count": 1 << 32},
            {"token": token, "outcome": 1, "elapsed_ms": 0, "dead_count": 0, "extra": 1},
        ]
        for body in invalid_settles:
            with self.subTest(body=body):
                self.assertTowerError(lambda b=body: tower.apply(pending, "settle", b, 2))

        max_battle, _ = begin(state, battle_id=tower.UINT64_MAX)
        self.assertEqual(max_battle["pending"]["battle_id"], tower.UINT64_MAX)

    def test_clock_is_positive_monotonic_and_bound_to_each_accepted_action(self):
        initial = fresh(last_time=5)
        for now, code in (
            (0, "invalid-time"),
            (True, "invalid-time"),
            (-1, "invalid-time"),
            (tower.UINT32_MAX + 1, "invalid-time"),
            (4, "clock-rollback"),
        ):
            body = {"stage_id": STAGE_ONE, "battle_id": 1, "hero_ids": [101], "user_level": 20}
            state_before = deepcopy(initial)
            body_before = deepcopy(body)
            self.assertTowerError(
                lambda n=now, b=body: tower.apply(initial, "begin", b, n), code
            )
            self.assertEqual(initial, state_before)
            self.assertEqual(body, body_before)

        pending, _ = begin(initial, battle_id=1, now=5)
        self.assertEqual(pending["last_time"], 5)
        self.assertEqual(pending["pending"]["begin_time"], 5)
        for now, code in (
            (0, "invalid-time"),
            (True, "invalid-time"),
            (tower.UINT32_MAX + 1, "invalid-time"),
            (4, "clock-rollback"),
        ):
            before = deepcopy(pending)
            body = {
                "token": pending["pending"]["token"],
                "outcome": 1,
                "elapsed_ms": 0,
                "dead_count": 0,
            }
            body_before = deepcopy(body)
            self.assertTowerError(
                lambda n=now, b=body: tower.apply(pending, "settle", b, n), code
            )
            self.assertEqual(pending, before)
            self.assertEqual(body, body_before)

        settled, _ = settle(pending, now=5)
        self.assertEqual(settled["last_time"], 5)
        self.assertEqual(settled["last_resolution"]["settled_time"], 5)
        max_time_state = fresh(last_time=tower.UINT32_MAX)
        max_pending, _ = begin(max_time_state, now=tower.UINT32_MAX)
        max_settled, _ = settle(max_pending, now=tower.UINT32_MAX)
        self.assertEqual(max_settled["last_time"], tower.UINT32_MAX)

        changed_time = deepcopy(pending)
        changed_time["last_time"] = 6
        changed_time["pending"]["begin_time"] = 6
        self.assertTowerError(lambda: tower.validate(changed_time), "invalid-state")

    def test_state_validation_rejects_unknown_fields_bad_shapes_and_oversize(self):
        state = fresh()
        invalid_states = []

        unknown = deepcopy(state)
        unknown["extra"] = 1
        invalid_states.append(unknown)
        bad_save_id = deepcopy(state)
        bad_save_id["save_id"] = "123e4567-e89b-12d3-a456-426614174000"
        invalid_states.append(bad_save_id)
        bool_revision = deepcopy(state)
        bool_revision["revision"] = True
        invalid_states.append(bool_revision)
        bad_origin = deepcopy(state)
        bad_origin["origin"] = "legacy"
        invalid_states.append(bad_origin)
        bad_unknown = deepcopy(state)
        bad_unknown["frontiers"] = None
        invalid_states.append(bad_unknown)
        bad_zero_origin = deepcopy(state)
        bad_zero_origin["frontiers"] = {str(AREA_ONE): 0}
        invalid_states.append(bad_zero_origin)
        bad_area_key = deepcopy(state)
        bad_area_key["frontiers"] = {"04010101": STAGE_ONE}
        invalid_states.append(bad_area_key)
        mismatch = deepcopy(state)
        mismatch["frontiers"] = {str(AREA_ONE): STAGE_AREA_TWO_FIRST}
        invalid_states.append(mismatch)
        bool_stage = deepcopy(state)
        bool_stage["frontiers"] = {str(AREA_ONE): False}
        invalid_states.append(bool_stage)
        for bad in invalid_states:
            with self.subTest(state=bad):
                self.assertTowerError(lambda s=bad: tower.validate(s), "invalid-state")

        oversized = deepcopy(state)
        oversized["padding"] = "x" * tower.MAX_STATE_BYTES
        self.assertTowerError(lambda: tower.validate(oversized), "invalid-state")
        for save_id in (None, True, "", "123e4567-e89b-12d3-a456-426614174000"):
            self.assertTowerError(
                lambda value=save_id: tower.init("fresh", save_id=value), "invalid-init"
            )
        for last_time in (True, -1, tower.UINT32_MAX + 1):
            self.assertTowerError(
                lambda value=last_time: tower.init("fresh", save_id=SAVE_ID, last_time=value),
                "invalid-init",
            )

        valid_pending, _ = begin(state)
        at_max_revision = deepcopy(valid_pending)
        at_max_revision["revision"] = tower.UINT64_MAX
        at_max_revision["pending"]["revision"] = tower.UINT64_MAX
        at_max_revision["pending"]["token"] = tower._make_token(at_max_revision["pending"])
        self.assertTowerError(lambda: tower.validate(at_max_revision), "invalid-state")

    def test_revision_overflow_reserves_settlement_and_rejects_without_mutation(self):
        state, _ = begin(fresh(), battle_id=1)
        state, _ = settle(state, outcome=1)
        edge = deepcopy(state)
        attempt = edge["last_resolution"]["attempt"]
        attempt["revision"] = tower.UINT64_MAX - 2
        attempt["token"] = tower._make_token(attempt)
        edge["last_resolution"]["settled_revision"] = tower.UINT64_MAX - 1
        edge["revision"] = tower.UINT64_MAX - 1
        edge = tower.validate(edge)
        before = deepcopy(edge)
        self.assertTowerError(
            lambda: begin(edge, stage_id=STAGE_TWO, battle_id=2), "invalid-begin"
        )
        self.assertEqual(edge, before)

        pending, _ = begin(fresh(), battle_id=3)
        pending["revision"] = tower.UINT64_MAX - 1
        pending["pending"]["revision"] = tower.UINT64_MAX - 1
        pending["pending"]["token"] = tower._make_token(pending["pending"])
        pending = tower.validate(pending)
        settled, _ = settle(pending, outcome=1)
        self.assertEqual(settled["revision"], tower.UINT64_MAX)
        self.assertTowerError(
            lambda: begin(settled, stage_id=STAGE_TWO, battle_id=4), "invalid-begin"
        )

    def test_oversized_effect_is_rejected_without_mutating_state(self):
        pending, _ = begin(fresh())
        before = deepcopy(pending)
        oversized_rewards = [{"id": 1, "num": "x" * tower.MAX_STATE_BYTES}]
        with patch.dict(tower.STAGE_ROWS[STAGE_ONE], {"rewards": oversized_rewards}):
            self.assertTowerError(lambda: settle(pending), "invalid-effect")
        self.assertEqual(pending, before)

    def test_detached_getters_effects_and_caller_inputs(self):
        source = fresh()
        source_snapshot = deepcopy(source)
        clean = tower.validate(source)
        clean["frontiers"][str(AREA_ONE)] = STAGE_ONE
        self.assertEqual(source, source_snapshot)
        self.assertEqual(tower.render(source), {"info_list": []})

        provider = {"info_list": [{"area": AREA_ONE, "stage": 0}]}
        provider_snapshot = deepcopy(provider)
        captured_state = tower.init("captured", provider, save_id=SAVE_ID)
        self.assertEqual(provider, provider_snapshot)
        provider["info_list"][0]["stage"] = STAGE_ONE
        self.assertEqual(
            tower.render(captured_state), {"info_list": [{"area": AREA_ONE, "stage": 0}]}
        )

        rendered = tower.render(captured_state)
        rendered["info_list"][0]["stage"] = STAGE_ONE
        frontiers = tower.get_frontiers(captured_state)
        frontiers[str(AREA_ONE)] = STAGE_ONE
        self.assertEqual(
            tower.render(captured_state), {"info_list": [{"area": AREA_ONE, "stage": 0}]}
        )
        self.assertEqual(tower.get_frontiers(captured_state), {str(AREA_ONE): 0})

        body = {"stage_id": STAGE_ONE, "battle_id": 8, "hero_ids": [101], "user_level": 20}
        body_snapshot = deepcopy(body)
        state, effect = tower.apply(source, "begin", body, 1)
        self.assertEqual(body, body_snapshot)
        self.assertEqual(source, source_snapshot)
        effect["pending_token"] = "changed"
        self.assertNotEqual(state["pending"]["token"], "changed")
        settlement, win_effect = settle(state, outcome=1)
        win_effect["rewards"][0]["num"] = -1
        win_effect["provider41001"]["info_list"][0]["stage"] = 0
        self.assertEqual(settlement["frontiers"], {str(AREA_ONE): STAGE_ONE})
        self.assertEqual(settlement["last_resolution"]["outcome"], 1)
        self.assertIsNone(tower.get_pending(settlement))
        resolution = tower.get_last_resolution(settlement)
        resolution["attempt"]["stage_id"] = STAGE_TWO
        self.assertEqual(tower.get_last_resolution(settlement)["attempt"]["stage_id"], STAGE_ONE)


if __name__ == "__main__":
    unittest.main()
