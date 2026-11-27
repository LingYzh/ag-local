from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from v5_server.business import h09_core_normal as core
from v5_server.business import h09_core_verification_data as catalog


SAVE_ID = "2c2d3a4b-5c6d-4e7f-8a9b-0c1d2e3f4a5b"
ANCHOR = core.PERIOD_ANCHOR
OWNED = [101, 202, 303]


class CoreNormalStateMachineTests(unittest.TestCase):
    def setUp(self):
        self.state = core.initial_state(SAVE_ID, ANCHOR)

    def context(self, now, *, save_id=SAVE_ID, level=80, owned=None):
        return {
            "version": 1,
            "save_id": save_id,
            "now": now,
            "user_level": level,
            "owned_hero_ids": list(OWNED if owned is None else owned),
        }

    def apply(self, state, action, body, *, now=None, level=80, owned=None, save_id=SAVE_ID):
        if now is None:
            now = state["last_now"] + 1
        return core.apply(
            state, action, body,
            self.context(now, save_id=save_id, level=level, owned=owned),
        )

    def clear(self, state, info_id, *, elapsed_ms=1000, battle_id=7001, outcome=1,
              hero_id=None, level=80):
        info = catalog.get_normal_info(info_id)
        if hero_id is None:
            hero_id = 101 if info["boss_type"] == 1 else 202
        state, begin_effect = self.apply(
            state, "begin",
            {"battle_id": battle_id, "info_id": info_id, "hero_ids": [hero_id]},
            level=level,
        )
        state, result_effect = self.apply(
            state, "result",
            {"battle_id": battle_id, "outcome": outcome, "elapsed_ms": elapsed_ms},
            level=level,
        )
        return state, begin_effect, result_effect

    def info_record(self, state, info_id):
        return next(row for row in state["records"] if row["info_id"] == info_id)

    def info_score(self, state, info_id):
        return next(row["score"] for row in state["scores"] if row["info_id"] == info_id)

    def test_period_formula_boundaries_and_uint32_deadline(self):
        self.assertEqual(core.period_start(ANCHOR - 1), ANCHOR - core.PERIOD_SECONDS)
        self.assertEqual(core.period_start(ANCHOR), ANCHOR)
        self.assertEqual(core.period_start(ANCHOR + core.PERIOD_SECONDS - 1), ANCHOR)
        self.assertEqual(core.period_start(ANCHOR + core.PERIOD_SECONDS),
                         ANCHOR + core.PERIOD_SECONDS)

        last_valid_start = ANCHOR + (
            (core.UINT32_MAX - ANCHOR - core.PERIOD_SECONDS) // core.PERIOD_SECONDS
        ) * core.PERIOD_SECONDS
        self.assertEqual(core.period_start(last_valid_start), last_valid_start)
        with self.assertRaisesRegex(ValueError, "deadline-overflow"):
            core.period_start(last_valid_start + core.PERIOD_SECONDS)
        for bad in (True, -1, 1.0, "1700082000", None):
            with self.subTest(now=bad), self.assertRaises(ValueError):
                core.period_start(bad)

    def test_empty_factory_is_finite_canonical_and_detached(self):
        self.assertEqual(core.RULES_SHA256, core.RULES_SHA256.lower())
        state = core.initial_state(SAVE_ID, ANCHOR)
        self.assertEqual(set(state), {
            "version", "save_id", "period_start", "last_now", "records", "scores",
            "locks", "period_claims", "permanent_claims", "pending", "last_resolution",
        })
        self.assertEqual(state["version"], 1)
        self.assertEqual(len(core.RULES_SHA256), 64)
        self.assertEqual(state["save_id"], SAVE_ID)
        self.assertEqual(state["period_start"], ANCHOR)
        self.assertEqual(len(state["records"]), 16)
        self.assertEqual(len(state["scores"]), 16)
        self.assertEqual(state["locks"], [
            {"boss_type": 1, "hero_ids": []},
            {"boss_type": 2, "hero_ids": []},
        ])
        clean = core.validate_state(state)
        self.assertIsNot(clean, state)
        clean["locks"][0]["hero_ids"].append(999)
        self.assertEqual(state["locks"][0]["hero_ids"], [])
        self.assertEqual(core.validate_state(json.loads(json.dumps(state))), state)

        before_1970 = core.initial_state(SAVE_ID, 0)
        self.assertEqual(before_1970["period_start"], -10_800)
        self.assertEqual(core.validate_state(before_1970), before_1970)

    def test_state_validation_rejects_unknown_fields_and_bad_nested_dtos(self):
        state = deepcopy(self.state)
        state["unexpected"] = 1
        with self.assertRaisesRegex(ValueError, "state-shape-invalid"):
            core.validate_state(state)

        state = deepcopy(self.state)
        state["records"][0]["cleared"] = 1
        with self.assertRaisesRegex(ValueError, "record-cleared-invalid"):
            core.validate_state(state)

        state = deepcopy(self.state)
        state["scores"][0]["score"] = True
        with self.assertRaisesRegex(ValueError, "score-value-invalid"):
            core.validate_state(state)

        state = deepcopy(self.state)
        state["locks"] = [
            {"boss_type": 2, "hero_ids": [203, 202]},
            {"boss_type": 1, "hero_ids": [102, 101]},
        ]
        clean = core.validate_state(state)
        self.assertEqual(clean["locks"], [
            {"boss_type": 1, "hero_ids": [101, 102]},
            {"boss_type": 2, "hero_ids": [202, 203]},
        ])

        state = deepcopy(self.state)
        state["period_claims"] = [1001, 1001]
        with self.assertRaisesRegex(ValueError, "claim-markers-duplicate"):
            core.validate_state(state)

    def test_save_uuid_and_context_are_exact(self):
        with self.assertRaisesRegex(ValueError, "save-id"):
            core.initial_state("not-a-uuid", ANCHOR)
        with self.assertRaisesRegex(ValueError, "noncanonical"):
            core.initial_state(SAVE_ID.upper(), ANCHOR)

        extra_context = self.context(ANCHOR + 1)
        extra_context["account_id"] = 5
        with self.assertRaisesRegex(ValueError, "context-shape-invalid"):
            core.apply(self.state, "rollover", {}, extra_context)

        with self.assertRaisesRegex(ValueError, "save-id-mismatch"):
            self.apply(self.state, "rollover", {}, save_id="71e85a20-09ca-4e01-aead-808ce9e0d301")

        bad_context = self.context(ANCHOR + 1)
        bad_context["owned_hero_ids"] = (101, 202)
        with self.assertRaisesRegex(ValueError, "owned-hero-ids-invalid"):
            core.apply(self.state, "rollover", {}, bad_context)

    def test_render_is_full_sc75009_provider(self):
        provider = core.render(self.state)
        self.assertEqual(set(provider), {
            "now_cycle", "next_cycle", "stage_info", "reward_list", "lock_list",
            "refresh_timestamp", "affix_list", "max_score_info",
        })
        self.assertEqual(provider["now_cycle"], 1)
        self.assertEqual(provider["next_cycle"], 2)
        self.assertEqual(provider["stage_info"], [])
        self.assertEqual(provider["reward_list"], [])
        self.assertEqual(provider["refresh_timestamp"], ANCHOR + core.PERIOD_SECONDS)
        self.assertEqual(provider["affix_list"], [])
        self.assertEqual(provider["lock_list"], [
            {"boss_type": 1, "hero_list": [], "score": 0},
            {"boss_type": 2, "hero_list": [], "score": 0},
        ])
        self.assertEqual(provider["max_score_info"], {"lock_list": provider["lock_list"]})
        for field in ("id", "sign", "min_time", "score"):
            self.assertNotIn(field, provider)

    def test_entry_checks_level_owned_unique_team_and_cross_boss_lock(self):
        for info_id in catalog.NORMAL_INFO_IDS:
            self.assertEqual(catalog.get_normal_info(info_id)["stage_type"], 0)

        with self.assertRaisesRegex(ValueError, "user-level-too-low"):
            self.apply(self.state, "begin", {
                "battle_id": 1, "info_id": 1103, "hero_ids": [101],
            }, level=79)
        with self.assertRaisesRegex(ValueError, "hero-not-owned"):
            self.apply(self.state, "begin", {
                "battle_id": 1, "info_id": 1101, "hero_ids": [999],
            })
        with self.assertRaisesRegex(ValueError, "hero-team-duplicate"):
            self.apply(self.state, "begin", {
                "battle_id": 1, "info_id": 1101, "hero_ids": [101, 101],
            })
        with self.assertRaisesRegex(ValueError, "hero-team-count-invalid"):
            self.apply(self.state, "begin", {
                "battle_id": 1, "info_id": 1101, "hero_ids": [101, 202, 303, 404],
            })
        with self.assertRaisesRegex(ValueError, "battle-id-invalid"):
            self.apply(self.state, "begin", {
                "battle_id": core.BATTLE_ID_LIMIT, "info_id": 1101, "hero_ids": [101],
            })

        state, _, result = self.clear(self.state, 1101, battle_id=1)
        self.assertTrue(result["changed"])
        self.assertEqual(state["locks"][0]["hero_ids"], [101])
        with self.assertRaisesRegex(ValueError, "hero-locked-by-opposite-boss"):
            self.apply(state, "begin", {
                "battle_id": 2, "info_id": 1201, "hero_ids": [101],
            })
        pending, effect = self.apply(state, "begin", {
            "battle_id": 2, "info_id": 1201, "hero_ids": [202],
        })
        self.assertTrue(effect["changed"])
        self.assertEqual(effect["battle_identity"]["battle_id"], 2)
        self.assertEqual(effect["battle_identity"]["info_id"], 1201)
        self.assertEqual(effect["battle_identity"]["period_start"], ANCHOR)
        restored = core.validate_state(deepcopy(pending))
        with self.assertRaisesRegex(ValueError, "pending-battle-id-reused"):
            self.apply(restored, "begin", {
                "battle_id": 2, "info_id": 1202, "hero_ids": [202],
            })
        replacement, replacement_effect = self.apply(restored, "begin", {
            "battle_id": 3, "info_id": 1202, "hero_ids": [202],
        })
        self.assertTrue(replacement_effect["changed"])
        self.assertEqual(replacement["pending"]["battle_id"], 3)
        with self.assertRaisesRegex(ValueError, "result-without-matching-pending"):
            self.apply(replacement, "result", {
                "battle_id": 2, "outcome": 1, "elapsed_ms": 1000,
            })
        settled, _ = self.apply(replacement, "result", {
            "battle_id": 3, "outcome": 1, "elapsed_ms": 1000,
        })
        self.assertIsNone(settled["pending"])
        with self.assertRaisesRegex(ValueError, "battle-id-reused"):
            self.apply(pending, "begin", {
                "battle_id": 1, "info_id": 1202, "hero_ids": [202],
            })

    def test_result_records_milliseconds_score_locks_and_cached_retry(self):
        state, begin_effect, result_effect = self.clear(
            self.state, 1108, elapsed_ms=1000, battle_id=17,
        )
        self.assertTrue(begin_effect["changed"])
        self.assertEqual(set(begin_effect), {
            "changed", "configured_rewards", "claim_identities", "battle_identity",
            "c495_difficulty", "score", "push_75009",
        })
        self.assertEqual(result_effect["score"], 12_980)
        self.assertEqual(result_effect["c495_difficulty"], 8)
        self.assertEqual(result_effect["battle_identity"]["battle_id"], 17)
        self.assertEqual(result_effect["battle_identity"]["stage_id"], 3090008)
        self.assertTrue(self.info_record(state, 1108)["cleared"])
        self.assertEqual(self.info_record(state, 1108)["min_time_ms"], 1000)
        self.assertEqual(self.info_score(state, 1108), 12_980)
        self.assertEqual(state["locks"][0]["hero_ids"], [101])
        self.assertIsNone(state["pending"])
        provider = result_effect["push_75009"]
        self.assertEqual(provider["stage_info"], [{
            "id": 1108, "sign": 1, "min_time": 1000, "score": 12_980,
        }])
        self.assertEqual(provider["lock_list"][0]["score"], 12_980)
        self.assertEqual(provider["max_score_info"]["lock_list"][0]["score"], 12_980)

        replay_state, replay_effect = self.apply(state, "result", {
            "battle_id": 17, "outcome": 1, "elapsed_ms": 1000,
        })
        self.assertEqual(replay_state, state)
        self.assertFalse(replay_effect["changed"])
        self.assertEqual(replay_effect["push_75009"], core.render(state))
        with self.assertRaisesRegex(ValueError, "result-replay-payload-mismatch"):
            self.apply(state, "result", {
                "battle_id": 17, "outcome": 1, "elapsed_ms": 1001,
            })

        faster, _, faster_effect = self.clear(
            state, 1108, elapsed_ms=0, battle_id=18,
        )
        self.assertEqual(faster_effect["score"], 13_000)
        self.assertEqual(self.info_record(faster, 1108)["min_time_ms"], 0)
        slower, _, slower_effect = self.clear(
            faster, 1108, elapsed_ms=2000, battle_id=19,
        )
        self.assertEqual(slower_effect["score"], 12_960)
        self.assertEqual(self.info_record(slower, 1108)["min_time_ms"], 0)
        self.assertEqual(self.info_score(slower, 1108), 13_000)

    def test_loss_has_no_clear_lock_or_score_and_result_revalidates_team(self):
        pending, _ = self.apply(self.state, "begin", {
            "battle_id": 21, "info_id": 1108, "hero_ids": [101],
        })
        with self.assertRaisesRegex(ValueError, "hero-not-owned"):
            self.apply(pending, "result", {
                "battle_id": 21, "outcome": 1, "elapsed_ms": 900,
            }, owned=[])
        self.assertIsNotNone(pending["pending"])
        with self.assertRaisesRegex(ValueError, "user-level-changed-before-result"):
            self.apply(pending, "result", {
                "battle_id": 21, "outcome": 1, "elapsed_ms": 900,
            }, level=79)

        lost, effect = self.apply(pending, "result", {
            "battle_id": 21, "outcome": 3, "elapsed_ms": 900,
        })
        self.assertEqual(effect["score"], 0)
        self.assertIsNone(effect["c495_difficulty"])
        self.assertFalse(self.info_record(lost, 1108)["cleared"])
        self.assertEqual(lost["locks"][0]["hero_ids"], [])
        self.assertEqual(self.info_score(lost, 1108), 0)
        replay, replay_effect = self.apply(lost, "result", {
            "battle_id": 21, "outcome": 3, "elapsed_ms": 900,
        })
        self.assertEqual(replay, lost)
        self.assertFalse(replay_effect["changed"])

    def test_claims_use_configured_conditions_aggregate_and_commit_atomically(self):
        with self.assertRaisesRegex(ValueError, "reward-condition-not-met"):
            self.apply(self.state, "claim", {"reward_ids": [11001]})
        with self.assertRaisesRegex(ValueError, "reward-condition-not-met"):
            self.apply(self.state, "claim", {"reward_ids": [1001]})

        state, _, _ = self.clear(self.state, 1102, battle_id=31)
        before = deepcopy(state)
        with self.assertRaisesRegex(ValueError, "reward-condition-not-met"):
            self.apply(state, "claim", {"reward_ids": [11002, 1002]})
        self.assertEqual(state, before)

        state, _, _ = self.clear(state, 1202, battle_id=32)
        state, effect = self.apply(state, "claim", {
            "reward_ids": [1002, 11001, 11002, 2011],
        })
        self.assertTrue(effect["changed"])
        self.assertEqual(state["period_claims"], [1002, 11001, 11002])
        self.assertEqual(state["permanent_claims"], [2011])
        self.assertEqual(effect["claim_identities"], [
            {"reward_id": 1002, "period_start": ANCHOR},
            {"reward_id": 2011, "period_start": None},
            {"reward_id": 11001, "period_start": ANCHOR},
            {"reward_id": 11002, "period_start": ANCHOR},
        ])
        self.assertEqual(effect["configured_rewards"], [
            {"id": 1, "num": 80},
            {"id": 2, "num": 4000},
            {"id": 40414, "num": 12},
        ])
        self.assertEqual(effect["push_75009"]["reward_list"], [1002, 2011, 11001, 11002])

        with self.assertRaisesRegex(ValueError, "reward-already-claimed"):
            self.apply(state, "claim", {"reward_ids": [2011]})
        with self.assertRaisesRegex(ValueError, "claim-request-duplicate"):
            self.apply(state, "claim", {"reward_ids": [11001, 11001]})
        with self.assertRaisesRegex(ValueError, "claim-request-invalid"):
            self.apply(state, "claim", {"reward_ids": []})
        with self.assertRaisesRegex(ValueError, "claim-reward-id-invalid"):
            self.apply(state, "claim", {"reward_ids": [True]})

    def test_claim_rejects_condition_or_empty_reward_tampering(self):
        state, _, _ = self.clear(self.state, 1101, battle_id=41)
        original = catalog.get_normal_reward

        def bad_condition(reward_id):
            row = original(reward_id)
            if reward_id == 11001:
                row["condition"] += 1
            return row

        with patch.object(catalog, "get_normal_reward", side_effect=bad_condition):
            with self.assertRaisesRegex(ValueError, "reward-condition-mismatch"):
                self.apply(state, "claim", {"reward_ids": [11001]})

        def empty_reward(reward_id):
            row = original(reward_id)
            if reward_id == 11001:
                row["reward"] = []
            return row

        with patch.object(catalog, "get_normal_reward", side_effect=empty_reward):
            with self.assertRaisesRegex(ValueError, "reward-list-unavailable"):
                self.apply(state, "claim", {"reward_ids": [11001]})

    def test_reset_zero_preserves_score_claims_and_clears_resolution(self):
        state, _, result = self.clear(self.state, 1108, elapsed_ms=1000, battle_id=51)
        state, claim_effect = self.apply(state, "claim", {
            "reward_ids": [11008, 2011],
        })
        self.assertEqual(state["period_claims"], [11008])
        self.assertEqual(state["permanent_claims"], [2011])
        scores = deepcopy(state["scores"])
        prior_resolution = deepcopy(state["last_resolution"])

        state, _ = self.apply(state, "begin", {
            "battle_id": 52, "info_id": 1201, "hero_ids": [202],
        })
        state, effect = self.apply(state, "reset", {"type": 0})
        self.assertTrue(effect["changed"])
        self.assertIsNone(state["pending"])
        self.assertEqual(state["records"], core.initial_state(SAVE_ID, ANCHOR)["records"])
        self.assertEqual(state["locks"], core.initial_state(SAVE_ID, ANCHOR)["locks"])
        self.assertEqual(state["scores"], scores)
        self.assertEqual(state["period_claims"], [11008])
        self.assertEqual(state["permanent_claims"], [2011])
        self.assertIsNone(state["last_resolution"])
        self.assertEqual(effect["push_75009"]["reward_list"], [2011, 11008])
        self.assertEqual(effect["push_75009"]["stage_info"], [])
        self.assertEqual(effect["push_75009"]["max_score_info"]["lock_list"][0]["score"], 12_980)

        self.assertNotEqual(state["last_resolution"], prior_resolution)
        with self.assertRaisesRegex(ValueError, "result-without-matching-pending"):
            self.apply(state, "result", {
                "battle_id": 51, "outcome": 1, "elapsed_ms": 1000,
            })
        for reward_id in (11008, 2011):
            with self.subTest(reward_id=reward_id), self.assertRaisesRegex(
                ValueError, "reward-already-claimed",
            ):
                self.apply(state, "claim", {"reward_ids": [reward_id]})

    def test_reset_one_invalidates_pending_but_keeps_records_and_scores(self):
        state, _, _ = self.clear(self.state, 1101, battle_id=61)
        state, _ = self.apply(state, "begin", {
            "battle_id": 62, "info_id": 1201, "hero_ids": [202],
        })
        records = deepcopy(state["records"])
        scores = deepcopy(state["scores"])
        state, effect = self.apply(state, "reset", {"type": 1})
        self.assertTrue(effect["changed"])
        self.assertIsNone(state["pending"])
        self.assertEqual(state["records"], records)
        self.assertEqual(state["scores"], scores)
        self.assertIsNone(state["last_resolution"])
        self.assertEqual(state["locks"], [
            {"boss_type": 1, "hero_ids": []},
            {"boss_type": 2, "hero_ids": []},
        ])
        with self.assertRaisesRegex(ValueError, "reset-type-invalid"):
            self.apply(state, "reset", {"type": True})

    def test_empty_affix_only_and_clock_cannot_move_backwards(self):
        same, effect = self.apply(self.state, "select_affix", {
            "boss_type": 1, "affix_list": [],
        })
        self.assertEqual(same, self.state)
        self.assertFalse(effect["changed"])
        with self.assertRaisesRegex(ValueError, "affix-list-must-be-empty"):
            self.apply(self.state, "select_affix", {
                "boss_type": 1, "affix_list": [999],
            })

        begun, _ = self.apply(self.state, "begin", {
            "battle_id": 71, "info_id": 1101, "hero_ids": [101],
        })
        with self.assertRaisesRegex(ValueError, "clock-moved-backwards"):
            self.apply(begun, "reset", {"type": 1}, now=begun["last_now"] - 1)

    def test_rollover_is_explicit_clears_period_state_and_keeps_permanent_claims(self):
        state, _, _ = self.clear(self.state, 1108, battle_id=81)
        state, _ = self.apply(state, "claim", {"reward_ids": [11008, 2011]})
        state, _ = self.apply(state, "begin", {
            "battle_id": 82, "info_id": 1201, "hero_ids": [202],
        })
        next_start = ANCHOR + core.PERIOD_SECONDS
        with self.assertRaisesRegex(ValueError, "rollover-required"):
            self.apply(state, "begin", {
                "battle_id": 83, "info_id": 2101, "hero_ids": [101],
            }, now=next_start)

        rolled, effect = self.apply(state, "rollover", {}, now=next_start)
        self.assertTrue(effect["changed"])
        self.assertEqual(rolled["period_start"], next_start)
        self.assertEqual(rolled["last_now"], next_start)
        self.assertEqual(rolled["period_claims"], [])
        self.assertEqual(rolled["permanent_claims"], [2011])
        self.assertIsNone(rolled["pending"])
        self.assertIsNone(rolled["last_resolution"])
        self.assertEqual(rolled["locks"], core.initial_state(SAVE_ID, next_start)["locks"])
        self.assertEqual(rolled["scores"], core.initial_state(SAVE_ID, next_start)["scores"])
        self.assertEqual(effect["push_75009"]["now_cycle"], 2)
        self.assertEqual(effect["push_75009"]["refresh_timestamp"], next_start + core.PERIOD_SECONDS)
        with self.assertRaisesRegex(ValueError, "result-without-matching-pending"):
            self.apply(rolled, "result", {
                "battle_id": 82, "outcome": 1, "elapsed_ms": 1000,
            })
        with self.assertRaisesRegex(ValueError, "reward-already-claimed"):
            self.apply(rolled, "claim", {"reward_ids": [2011]})

    def test_period_reward_identity_survives_sixteen_cycle_config_reuse(self):
        first, _, _ = self.clear(self.state, 1101, battle_id=91)
        first, first_claim = self.apply(first, "claim", {"reward_ids": [11001]})
        self.assertEqual(first_claim["claim_identities"], [
            {"reward_id": 11001, "period_start": ANCHOR},
        ])

        wrapped_start = ANCHOR + 16 * core.PERIOD_SECONDS
        wrapped, effect = self.apply(first, "rollover", {}, now=wrapped_start)
        self.assertEqual(effect["push_75009"]["now_cycle"], 1)
        self.assertEqual(wrapped["period_start"], wrapped_start)
        self.assertEqual(wrapped["period_claims"], [])

        wrapped, _, _ = self.clear(wrapped, 1101, battle_id=92)
        wrapped, next_claim = self.apply(wrapped, "claim", {"reward_ids": [11001]})
        self.assertEqual(next_claim["claim_identities"], [
            {"reward_id": 11001, "period_start": wrapped_start},
        ])


if __name__ == "__main__":
    unittest.main()
