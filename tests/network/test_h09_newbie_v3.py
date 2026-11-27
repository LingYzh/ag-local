"""Tests for pure modern newbie (version 3 / 59011) claims reducer."""
from __future__ import annotations

import ast
import copy
import hashlib
import json
import pathlib
import unittest

from v5_server.business import h09_newbie_v3 as v3
from v5_server.business import h09_newbie_v3_data as v3_data

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
REDUCER_PATH = REPO_ROOT / "v5_server" / "business" / "h09_newbie_v3.py"

SAVE_ID = "12345678-1234-4abc-8def-1234567890ab"
# Exact UTC+8 05:00 boundary: (DAY0_0500 + 10800) % 86400 == 0.
# 2026-11-14 05:00:00 UTC+8 = 2026-11-13 21:00:00 UTC = 1794603600 (wait verify cleanly via formula)
_BASE_DAY = 20771
DAY1_START = _BASE_DAY * 86400 - v3_data.DAY_OFFSET_SECONDS

ALLOWED_IMPORTS = {
    "__future__",
    "copy",
    "hashlib",
    "json",
    "re",
    "typing",
    "uuid",
    "v5_server.business.h09_newbie_v3_data",
}


def _json_sha(obj: object) -> str:
    encoded = json.dumps(
        obj,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


class NewbieV3ReducerTests(unittest.TestCase):
    def test_ast_pure_no_io_or_external_runtime(self) -> None:
        source = REDUCER_PATH.read_text("utf-8")
        tree = ast.parse(source, filename=str(REDUCER_PATH))

        imported: set[str] = set()
        called_names: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name)
            elif isinstance(node, ast.ImportFrom):
                if node.module == "v5_server.business":
                    for alias in node.names:
                        imported.add(f"v5_server.business.{alias.name}")
                elif node.module:
                    imported.add(node.module)
            elif isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Name):
                    called_names.add(func.id)
                elif isinstance(func, ast.Attribute):
                    called_names.add(func.attr)

        self.assertTrue(
            imported <= ALLOWED_IMPORTS,
            f"unexpected imports: {sorted(imported - ALLOWED_IMPORTS)}",
        )
        forbidden = {
            "open",
            "read_bytes",
            "read_text",
            "Path",
            "eval",
            "exec",
            "__import__",
            "connect",
            "time",
            "sleep",
            "randint",
            "random",
            "uuid4",
        }
        self.assertTrue(
            called_names.isdisjoint(forbidden),
            f"forbidden runtime call names: {sorted(called_names & forbidden)}",
        )
        self.assertEqual(v3.RULES_DOCUMENT["data_sha256"], v3_data.DATA_SHA256)
        self.assertEqual(_json_sha(v3.RULES_DOCUMENT), v3.RULES_SHA256)

    def test_exact_schema_fields_and_utc8_0500_day_boundaries(self) -> None:
        self.assertEqual(
            v3.STATE_KEYS,
            frozenset(
                {
                    "version",
                    "save_id",
                    "revision",
                    "last_time",
                    "newbie_version",
                    "trigger_time",
                    "completed_time",
                    "phase_floor",
                    "sign_times",
                    "last_sign_time",
                    "claimed_levels",
                    "claimed_points",
                    "origin",
                }
            ),
        )
        self.assertEqual(
            v3.EFFECT_KEYS,
            frozenset(
                {
                    "action",
                    "changed",
                    "rewards",
                    "sign_receipts",
                    "level_receipts",
                    "point_receipts",
                    "response",
                }
            ),
        )

        # UTC+8 05:00 reset checks: DAY1_START + 10800 is exact multiple of 86400.
        self.assertEqual((DAY1_START + 10800) % 86400, 0)
        d1 = v3.day(DAY1_START)
        self.assertEqual(v3.day(DAY1_START - 1), d1 - 1)
        self.assertEqual(v3.day(DAY1_START + 86399), d1)
        self.assertEqual(v3.day(DAY1_START + 86400), d1 + 1)

    def test_init_origins_defaults_unknowns_and_provider_rejections(self) -> None:
        # Fresh with None provider at now=0
        fresh_state = v3.init(SAVE_ID, 0, fresh=True)
        self.assertEqual(fresh_state["origin"], "fresh")
        self.assertEqual(fresh_state["last_time"], 0)
        self.assertEqual(fresh_state["phase_floor"], 1)
        self.assertEqual(fresh_state["sign_times"], 0)
        self.assertEqual(fresh_state["claimed_levels"], [])
        self.assertEqual(fresh_state["claimed_points"], [])

        rendered0 = v3.render(fresh_state, 0)
        self.assertEqual(
            rendered0,
            {
                "completed_time": 0,
                "trigger_time": 0,
                "max_phase": 1,
                "got_pt_id_list": [],
                "version_id": 3,
                "newbie_sign": {"now_sign_times": 0, "last_sign_timestamp": 0},
                "newbie_level_reward": {"received_level_list": []},
            },
        )
        # Round-trip rendered empty dormant state (even with empty repeated omitted) back as fresh=True
        fresh_rt = v3.init(SAVE_ID, 0, provider=rendered0, fresh=True)
        self.assertEqual(fresh_rt, fresh_state)
        fresh_omitted_repeated = {
            "completed_time": 0,
            "max_phase": 1,
            "version_id": 3,
            "newbie_sign": {"now_sign_times": 0, "last_sign_timestamp": 0},
            "newbie_level_reward": {},
        }
        self.assertEqual(v3.init(SAVE_ID, 0, provider=fresh_omitted_repeated, fresh=True), fresh_state)

        # Fresh provider rejections (phase != 1, claims present, missing sign/level blocks, non-zero trigger/completed)
        for bad_fresh in (
            {"completed_time": 0, "max_phase": 0, "version_id": 3, "newbie_sign": {"now_sign_times": 0, "last_sign_timestamp": 0}, "newbie_level_reward": {}},
            {"completed_time": 0, "max_phase": 2, "version_id": 3, "newbie_sign": {"now_sign_times": 0, "last_sign_timestamp": 0}, "newbie_level_reward": {}},
            {"completed_time": 0, "max_phase": 1, "version_id": 3},
            {"completed_time": 0, "max_phase": 1, "version_id": 3, "newbie_sign": {"now_sign_times": 0, "last_sign_timestamp": 0}},
            {"completed_time": 100, "max_phase": 1, "version_id": 3, "newbie_sign": {"now_sign_times": 0, "last_sign_timestamp": 0}, "newbie_level_reward": {}},
            {"completed_time": 0, "trigger_time": 1, "max_phase": 1, "version_id": 3, "newbie_sign": {"now_sign_times": 0, "last_sign_timestamp": 0}, "newbie_level_reward": {}},
            {"completed_time": 0, "max_phase": 1, "version_id": 3, "newbie_sign": {"now_sign_times": 1, "last_sign_timestamp": 0}, "newbie_level_reward": {}},
            {"completed_time": 0, "max_phase": 1, "version_id": 3, "newbie_sign": {"now_sign_times": 0, "last_sign_timestamp": 0}, "newbie_level_reward": {"received_level_list": [20]}},
            {"completed_time": 0, "max_phase": 1, "version_id": 3, "newbie_sign": {"now_sign_times": 0, "last_sign_timestamp": 0}, "newbie_level_reward": {}, "got_pt_id_list": [1]},
        ):
            with self.assertRaises(ValueError):
                v3.init(SAVE_ID, 0, provider=bad_fresh, fresh=True)

        # missing_legacy
        missing = v3.init(SAVE_ID, 0, provider=None, fresh=False)
        self.assertEqual(missing["origin"], "missing_legacy")
        self.assertIsNone(missing["sign_times"])
        self.assertIsNone(missing["last_sign_time"])
        self.assertIsNone(missing["claimed_levels"])
        self.assertIsNone(missing["claimed_points"])
        self.assertEqual((missing["trigger_time"], missing["completed_time"], missing["phase_floor"]), (0, 0, 1))
        self.assertIsNone(v3.render(missing, 0))
        with self.assertRaises(ValueError):
            v3.activate(missing, 1030007, 100)
        with self.assertRaises(ValueError):
            v3.claim_sign(missing, 100)
        with self.assertRaises(ValueError):
            v3.claim_level(missing, 20, 60, 100)
        with self.assertRaises(ValueError):
            v3.claim_progress(missing, 1, list(v3_data.MAIN_TASK_IDS[:10]), 100)

        # captured owned projection: missing blocks remain None, empty repeated become [],
        # max_phase=0 -> floor 1, unknown fields (including newbie_recharge_reward) rejected.
        partial_captured = v3.init(
            SAVE_ID,
            DAY1_START,
            provider={
                "completed_time": DAY1_START + 10 * 86400,
                "trigger_time": DAY1_START,
                "max_phase": 0,
                "version_id": 3,
            },
            fresh=False,
        )
        self.assertEqual(partial_captured["origin"], "captured")
        self.assertEqual(partial_captured["phase_floor"], 1)
        self.assertIsNone(partial_captured["sign_times"])
        self.assertIsNone(partial_captured["last_sign_time"])
        self.assertIsNone(partial_captured["claimed_levels"])
        self.assertEqual(partial_captured["claimed_points"], [])

        rendered_partial = v3.render(partial_captured, DAY1_START)
        assert rendered_partial is not None
        self.assertNotIn("newbie_sign", rendered_partial)
        self.assertNotIn("newbie_level_reward", rendered_partial)
        self.assertNotIn("newbie_recharge_reward", rendered_partial)
        self.assertEqual(rendered_partial["got_pt_id_list"], [])
        self.assertEqual(rendered_partial["max_phase"], 1)

        with self.assertRaises(ValueError):
            v3.claim_sign(partial_captured, DAY1_START + 1)
        with self.assertRaises(ValueError):
            v3.claim_level(partial_captured, 20, 60, DAY1_START + 1)

        # Present newbie_level_reward={} means known empty list [], NOT None
        known_empty_level = v3.init(
            SAVE_ID,
            DAY1_START,
            provider={
                "completed_time": DAY1_START + 10 * 86400,
                "trigger_time": DAY1_START,
                "max_phase": 4,
                "version_id": 3,
                "newbie_level_reward": {},
            },
            fresh=False,
        )
        self.assertEqual(known_empty_level["claimed_levels"], [])
        self.assertEqual(known_empty_level["phase_floor"], 4)
        self.assertEqual(v3.render(known_empty_level, DAY1_START)["max_phase"], 4)
        st_lvl, eff_lvl = v3.claim_level(known_empty_level, 20, 20, DAY1_START + 1)
        self.assertTrue(eff_lvl["changed"])
        self.assertEqual(st_lvl["claimed_levels"], [20])

        # Reject newbie_recharge_reward, explicit None blocks, duplicate captured arrays, or non-v3 version
        for bad_cap in (
            {"completed_time": 100, "max_phase": 1, "version_id": 3, "newbie_recharge_reward": {}},
            {"completed_time": 100, "max_phase": 1, "version_id": 3, "newbie_sign": None},
            {"completed_time": 100, "max_phase": 1, "version_id": 3, "newbie_level_reward": None},
            {"completed_time": 100, "max_phase": 1, "version_id": 3, "got_pt_id_list": None},
            {"completed_time": 100, "max_phase": 1, "version_id": 3, "newbie_level_reward": {"received_level_list": [20, 20]}},
            {"completed_time": 100, "max_phase": 1, "version_id": 3, "got_pt_id_list": [1, 1]},
            {"completed_time": 100, "max_phase": 1, "version_id": 3, "extra": 1},
            {"completed_time": 100, "max_phase": 1, "version_id": 1},
            {"completed_time": 100, "max_phase": 8, "version_id": 3},
            {"completed_time": 100, "version_id": 3},
            {"completed_time": 100, "max_phase": 1, "version_id": 3, "newbie_sign": {"now_sign_times": 0, "last_sign_timestamp": 100}},
        ):
            with self.assertRaises(ValueError):
                v3.init(SAVE_ID, 0, provider=bad_cap, fresh=False)

    def test_captured_watermark_nonzero_sign_zero_ts_and_phase_floor(self) -> None:
        # Cold init with now=0 raises last_time watermark to positive last_sign_timestamp
        cap = v3.init(
            SAVE_ID,
            0,
            provider={
                "completed_time": DAY1_START + 30 * 86400,
                "trigger_time": DAY1_START,
                "max_phase": 5,
                "version_id": 3,
                "newbie_sign": {"now_sign_times": 2, "last_sign_timestamp": DAY1_START + 86400},
                "newbie_level_reward": {"received_level_list": [30, 20]},
                "got_pt_id_list": [2, 1],
            },
            fresh=False,
        )
        self.assertEqual(cap["last_time"], DAY1_START + 86400)
        self.assertEqual(cap["claimed_levels"], [20, 30])
        self.assertEqual(cap["claimed_points"], [1, 2])
        self.assertEqual(cap["phase_floor"], 5)
        self.assertEqual(v3.render(cap, DAY1_START + 86400)["max_phase"], 5)
        self.assertEqual(v3.render(cap, DAY1_START + 5 * 86400)["max_phase"], 6)
        self.assertEqual(v3.render(cap, DAY1_START + 20 * 86400)["max_phase"], 7)

        # Render or transition below watermark fails
        with self.assertRaises(ValueError):
            v3.render(cap, DAY1_START)
        with self.assertRaises(ValueError):
            v3.claim_sign(cap, DAY1_START)

        # Nonzero sign count with zero last_sign_timestamp: preserved, only sign claim denied
        zero_sign_ts = v3.init(
            SAVE_ID,
            DAY1_START + 200,
            provider={
                "completed_time": DAY1_START + 30 * 86400,
                "trigger_time": DAY1_START,
                "max_phase": 3,
                "version_id": 3,
                "newbie_sign": {"now_sign_times": 4, "last_sign_timestamp": 0},
                "newbie_level_reward": {},
            },
            fresh=False,
        )
        self.assertEqual(zero_sign_ts["sign_times"], 4)
        self.assertEqual(zero_sign_ts["last_sign_time"], 0)
        with self.assertRaises(ValueError):
            v3.claim_sign(zero_sign_ts, DAY1_START + 86400)
        _, lvl_fx = v3.claim_level(zero_sign_ts, 20, 20, DAY1_START + 300)
        self.assertTrue(lvl_fx["changed"])

    def test_activate_gate_and_idempotence_before_and_after_graduation(self) -> None:
        dormant = v3.init(SAVE_ID, 0, fresh=True)
        # Reject wrong stage, now=0, rollback, >= NOOB_END_TS, captured dormant
        with self.assertRaises(ValueError):
            v3.activate(dormant, 1030006, DAY1_START)
        with self.assertRaises(ValueError):
            v3.activate(dormant, 1030007, 0)
        with self.assertRaises(ValueError):
            v3.activate(dormant, 1030007, v3_data.NOOB_END_TS)
        dormant_cap = v3.init(
            SAVE_ID,
            0,
            provider={"completed_time": 0, "trigger_time": 0, "max_phase": 1, "version_id": 3},
            fresh=False,
        )
        with self.assertRaises(ValueError):
            v3.activate(dormant_cap, 1030007, DAY1_START)

        snapshot = copy.deepcopy(dormant)
        active, fx = v3.activate(dormant, 1030007, DAY1_START)
        self.assertEqual(dormant, snapshot)
        self.assertEqual(
            fx,
            {
                "action": "activate",
                "changed": True,
                "rewards": [],
                "sign_receipts": [],
                "level_receipts": [],
                "point_receipts": [],
                "response": None,
            },
        )
        self.assertEqual(active["trigger_time"], DAY1_START)
        self.assertEqual(active["completed_time"], v3_data.NOOB_END_TS)
        self.assertEqual(active["revision"], 1)
        self.assertEqual(active["last_time"], DAY1_START)

        # Already active: exact no-op (no change to last_time, revision, completed_time)
        noop_state, noop_fx = v3.activate(active, 1030007, DAY1_START + 500)
        self.assertEqual(noop_state, active)
        self.assertEqual(
            noop_fx,
            {
                "action": "activate",
                "changed": False,
                "rewards": [],
                "sign_receipts": [],
                "level_receipts": [],
                "point_receipts": [],
                "response": None,
            },
        )
        # Clock rollback still raises even on repeated activate
        with self.assertRaises(ValueError):
            v3.activate(active, 1030007, DAY1_START - 1)

    def test_14_sign_days_no_backfill_raw_heroes_slot14_and_receipt_dedupe(self) -> None:
        state = v3.init(SAVE_ID, 0, fresh=True)
        # Future trigger invariant on crafted captured state
        future_cap = v3.init(
            SAVE_ID,
            DAY1_START,
            provider={
                "completed_time": DAY1_START + 20 * 86400,
                "trigger_time": DAY1_START + 100,
                "max_phase": 1,
                "version_id": 3,
                "newbie_sign": {"now_sign_times": 0, "last_sign_timestamp": 0},
                "newbie_level_reward": {},
            },
            fresh=False,
        )
        self.assertFalse(v3.is_active(future_cap, DAY1_START))
        with self.assertRaises(ValueError):
            v3.claim_sign(future_cap, DAY1_START + 50)

        # Cannot sign while dormant
        with self.assertRaises(ValueError):
            v3.claim_sign(state, DAY1_START)

        state, _ = v3.activate(state, 1030007, DAY1_START + 10)
        # Skip day 2 completely -> day 3 still claims slot 2 (never backfills missed days!)
        day_offsets = [0, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 20]
        seen_rewards = []
        for idx, offset in enumerate(day_offsets, 1):
            ts = DAY1_START + offset * 86400 + 100
            before = copy.deepcopy(state)
            # Same UTC+8 05:00 game day retry must fail after signing
            state, fx = v3.claim_sign(state, ts)
            self.assertEqual(state["sign_times"], idx)
            self.assertEqual(fx["action"], "claim_sign")
            self.assertTrue(fx["changed"])
            self.assertEqual(fx["sign_receipts"], [idx])
            self.assertEqual(fx["level_receipts"], [])
            self.assertEqual(fx["point_receipts"], [])
            expected_raw = v3_data.get_sign_reward(idx)
            self.assertEqual(fx["rewards"], expected_raw)
            self.assertEqual(fx["response"], {"result": 0, "reward_list": expected_raw})
            self.assertIsNot(fx["rewards"][0], fx["response"]["reward_list"][0])
            seen_rewards.append(expected_raw[0])

            if offset == 0:
                # Same day before next 05:00 boundary (DAY1_START + 86399) must fail
                with self.assertRaises(ValueError):
                    v3.claim_sign(state, DAY1_START + 86399)
                # Also permanent receipt dedupe on prior state rejects duplicate slot
                with self.assertRaises(ValueError):
                    v3.claim_sign(before, ts, receipt_signs=(1,))
                self.assertEqual(before["sign_times"], 0)

        # Verify raw hero rewards and slot 14 (row 2015, day=15 -> [19, 10], NOT 2014 [1038, 1])
        self.assertEqual(seen_rewards[0], {"id": 1037, "num": 1})
        self.assertEqual(seen_rewards[4], {"id": 1011, "num": 1})
        self.assertEqual(seen_rewards[7], {"id": 1019, "num": 1})
        self.assertEqual(seen_rewards[9], {"id": 1027, "num": 1})
        self.assertEqual(seen_rewards[11], {"id": 1080, "num": 1})
        self.assertEqual(seen_rewards[13], {"id": 19, "num": 10})

        # 15th sign must fail
        with self.assertRaises(ValueError):
            v3.claim_sign(state, DAY1_START + 25 * 86400)

        # Receipt validation: unsorted/dup/out-of-range/bool rejected
        for bad_receipts in ([2, 1], [1, 1], [0], [15], [True]):
            with self.assertRaises(ValueError):
                v3.claim_sign(v3.activate(v3.init(SAVE_ID, 0, fresh=True), 1030007, DAY1_START)[0], DAY1_START + 10, receipt_signs=bad_receipts)

    def test_levels_progress_modern_window_vs_60d_and_strict_graduation(self) -> None:
        state = v3.init(SAVE_ID, 0, fresh=True)
        state, _ = v3.activate(state, 1030007, DAY1_START)

        # Complete all 14 sign claims over 14 distinct game days
        t = DAY1_START
        for slot in range(1, 15):
            state, _ = v3.claim_sign(state, t)
            t += 86400

        # Prove modern completed_time (2461420799) governs level eligibility past native 60 days
        past_60d = DAY1_START + 65 * 86400
        self.assertLess(past_60d, v3_data.NOOB_END_TS)

        # Insufficient user level fails without mutation
        snap = copy.deepcopy(state)
        with self.assertRaises(ValueError):
            v3.claim_level(state, 20, 19, past_60d)
        self.assertEqual(state, snap)

        # Claim levels out of sequence (60 first, raw servant 2540999), check duplicate & receipt rejection
        state, fx60 = v3.claim_level(state, 60, 60, past_60d)
        self.assertEqual(fx60["rewards"], [{"id": 2540999, "num": 1}])
        self.assertEqual(fx60["level_receipts"], [60])
        with self.assertRaises(ValueError):
            v3.claim_level(state, 60, 60, past_60d)
        with self.assertRaises(ValueError):
            v3.claim_level(state, 50, 60, past_60d, receipt_levels=[50])
        for lvl in (20, 30, 40, 50):
            state, _ = v3.claim_level(state, lvl, 60, past_60d)
        self.assertEqual(state["claimed_levels"], [20, 30, 40, 50, 60])

        # Captured expired past completed_time (even < 60d!) rejects claim_level
        short_expired = v3.init(
            SAVE_ID,
            DAY1_START,
            provider={
                "completed_time": DAY1_START + 1000,
                "trigger_time": DAY1_START,
                "max_phase": 1,
                "version_id": 3,
                "newbie_level_reward": {},
            },
            fresh=False,
        )
        with self.assertRaises(ValueError):
            v3.claim_level(short_expired, 20, 60, DAY1_START + 1000)

        # Progress claims: 91 claimed main IDs only (reject advanced/offer/unsorted/dup/bool)
        main_ids = list(v3_data.MAIN_TASK_IDS)
        adv_id = v3_data.ADVANCED_TASK_IDS[0]
        offer_id = v3_data.OFFER_TASK_IDS[0]
        with self.assertRaises(ValueError):
            v3.claim_progress(state, 1, main_ids[:9], past_60d)  # 9 < 10
        with self.assertRaises(ValueError):
            v3.claim_progress(state, 1, main_ids[:9] + [adv_id], past_60d)
        with self.assertRaises(ValueError):
            v3.claim_progress(state, 1, main_ids[:9] + [offer_id], past_60d)
        with self.assertRaises(ValueError):
            v3.claim_progress(state, 1, list(reversed(main_ids[:10])), past_60d)
        with self.assertRaises(ValueError):
            v3.claim_progress(state, 1, main_ids[:9] + [True], past_60d)

        # Claim tier 1..6 (leaving tier 7 unclaimed so graduate stays a no-op!)
        for tier_id in range(1, 7):
            req = v3_data.get_progress_tier(tier_id)["threshold"]
            state, fx_pt = v3.claim_progress(state, tier_id, main_ids[:req], past_60d)
            self.assertEqual(fx_pt["point_receipts"], [tier_id])
        with self.assertRaises(ValueError):
            v3.claim_progress(state, 1, main_ids, past_60d)
        with self.assertRaises(ValueError):
            v3.claim_progress(state, 7, main_ids, past_60d, receipt_points=(7,))

        all_curriculum = list(v3_data.CURRICULUM_TASK_IDS)
        self.assertEqual(len(all_curriculum), 315)

        # Missing tier 7 -> graduate is exact no-op (even with all 315 curriculum IDs)
        grad_noop, fx_noop = v3.graduate(state, all_curriculum, past_60d + 10)
        self.assertFalse(fx_noop["changed"])
        self.assertEqual(grad_noop, state)
        self.assertIsNone(fx_noop["response"])

        # Graduate rejects offer IDs / unsorted / now=0 even on no-op or missing_legacy
        with self.assertRaises(ValueError):
            v3.graduate(state, sorted([*all_curriculum, offer_id]), past_60d + 10)
        with self.assertRaises(ValueError):
            v3.graduate(state, all_curriculum, 0)
        with self.assertRaises(ValueError):
            v3.graduate(v3.init(SAVE_ID, 0, fresh=False), [offer_id], 100)

        # Claim final tier 7, verify 314/315 is still a no-op
        state, _ = v3.claim_progress(state, 7, main_ids[:90], past_60d)
        grad_314, fx_314 = v3.graduate(state, all_curriculum[:-1], past_60d + 10)
        self.assertFalse(fx_314["changed"])
        self.assertEqual(grad_314, state)

        # Complete graduation at grad_ts > trigger_time (no type-10 offers required)
        # First check captured ready state cannot graduate with now == trigger_time
        ready_at_trigger = v3.init(
            SAVE_ID,
            DAY1_START,
            provider={
                "completed_time": v3_data.NOOB_END_TS,
                "trigger_time": DAY1_START,
                "max_phase": 7,
                "version_id": 3,
                "newbie_sign": {"now_sign_times": 14, "last_sign_timestamp": 0},
                "newbie_level_reward": {"received_level_list": [20, 30, 40, 50, 60]},
                "got_pt_id_list": [1, 2, 3, 4, 5, 6, 7],
            },
            fresh=False,
        )
        with self.assertRaises(ValueError):
            v3.graduate(ready_at_trigger, all_curriculum, DAY1_START)
        self.assertEqual(
            v3.graduate(ready_at_trigger, all_curriculum, DAY1_START + 1)[0]["completed_time"],
            DAY1_START,
        )

        # Detached output isolation check: mutating rendered / state lists does not affect source
        rendered_cap = v3.render(ready_at_trigger, DAY1_START)
        assert rendered_cap is not None
        rendered_cap["got_pt_id_list"].append(99)
        rendered_cap["newbie_level_reward"]["received_level_list"].append(99)
        self.assertEqual(ready_at_trigger["claimed_points"], [1, 2, 3, 4, 5, 6, 7])
        self.assertEqual(ready_at_trigger["claimed_levels"], [20, 30, 40, 50, 60])

        # Unsorted or tuple state lists rejected by validate
        bad_order_state = copy.deepcopy(ready_at_trigger)
        bad_order_state["claimed_levels"] = [60, 20, 30, 40, 50]
        with self.assertRaises(ValueError):
            v3.validate(bad_order_state)
        bad_tuple_state = copy.deepcopy(ready_at_trigger)
        bad_tuple_state["claimed_points"] = (1, 2, 3, 4, 5, 6, 7)
        with self.assertRaises(ValueError):
            v3.validate(bad_tuple_state)

        grad_ts = past_60d + 100
        grad_state, fx_grad = v3.graduate(state, all_curriculum, grad_ts)
        self.assertTrue(fx_grad["changed"])
        self.assertEqual(
            fx_grad,
            {
                "action": "graduate",
                "changed": True,
                "rewards": [],
                "sign_receipts": [],
                "level_receipts": [],
                "point_receipts": [],
                "response": None,
            },
        )
        self.assertEqual(grad_state["completed_time"], grad_ts - 1)
        self.assertEqual(grad_state["last_time"], grad_ts)
        self.assertEqual(grad_state["revision"], state["revision"] + 1)
        # Never clears claim sets
        self.assertEqual(grad_state["sign_times"], 14)
        self.assertEqual(grad_state["claimed_levels"], [20, 30, 40, 50, 60])
        self.assertEqual(grad_state["claimed_points"], [1, 2, 3, 4, 5, 6, 7])
        self.assertFalse(v3.is_active(grad_state, grad_ts))

        # Already inactive -> exact no-op on subsequent graduate & activate (cannot reopen!)
        grad_again, fx_again = v3.graduate(grad_state, all_curriculum, grad_ts + 50)
        self.assertEqual(grad_again, grad_state)
        self.assertFalse(fx_again["changed"])

        reopen_state, fx_reopen = v3.activate(grad_state, 1030007, grad_ts + 50)
        self.assertEqual(reopen_state, grad_state)
        self.assertFalse(fx_reopen["changed"])
        self.assertEqual(reopen_state["completed_time"], grad_ts - 1)

        # Claims after graduation fail
        with self.assertRaises(ValueError):
            v3.claim_level(grad_state, 20, 60, grad_ts + 50)

    def test_strict_validation_overflow_cycles_size_64kib_and_deterministic_roundtrip(self) -> None:
        base = v3.init(SAVE_ID, 0, fresh=True)
        # Revision uint64 overflow rejected on changing transition
        near_max = copy.deepcopy(base)
        near_max["revision"] = v3.UINT64_MAX
        with self.assertRaises(ValueError):
            v3.activate(near_max, 1030007, DAY1_START)

        # Cyclic and oversized tree rejected
        cyclic: dict[str, object] = {}
        cyclic["self"] = cyclic
        with self.assertRaises(ValueError):
            v3.validate(cyclic)

        huge_provider = {
            "completed_time": 100,
            "max_phase": 1,
            "version_id": 3,
            "got_pt_id_list": [1] * 40000,
        }
        with self.assertRaises(ValueError):
            v3.init(SAVE_ID, 0, provider=huge_provider, fresh=False)

        # Invalid UUID4, bools, floats, invalid state invariants rejected
        for bad_uuid in (
            SAVE_ID.upper(),
            "12345678-1234-1abc-8def-1234567890ab",
            "not-a-uuid",
            123,
        ):
            with self.assertRaises(ValueError):
                v3.init(bad_uuid, 0, fresh=True)  # type: ignore[arg-type]

        bad_dormant = copy.deepcopy(base)
        bad_dormant["claimed_levels"] = [20]
        with self.assertRaises(ValueError):
            v3.validate(bad_dormant)

        bad_missing = v3.init(SAVE_ID, 0, fresh=False)
        bad_missing["claimed_points"] = []
        with self.assertRaises(ValueError):
            v3.validate(bad_missing)

        bad_fresh_ts = v3.activate(base, 1030007, DAY1_START)[0]
        bad_fresh_ts["sign_times"] = 1
        bad_fresh_ts["last_sign_time"] = 0
        with self.assertRaises(ValueError):
            v3.validate(bad_fresh_ts)

        # Bool & negative & uint32 overflow rejections on time / args
        for bad_now in (True, False, -1, v3.UINT32_MAX + 1, 1.5, "100"):
            with self.assertRaises(ValueError):
                v3.init(SAVE_ID, bad_now, fresh=True)  # type: ignore[arg-type]
            with self.assertRaises(ValueError):
                v3.render(base, bad_now)  # type: ignore[arg-type]

        # Deterministic cold JSON round-trip
        def run_sequence() -> tuple[dict[str, object], list[dict[str, object]]]:
            events = []
            st = v3.init(SAVE_ID, 0, fresh=True)
            st = json.loads(json.dumps(st))
            st, fx = v3.activate(st, 1030007, DAY1_START)
            events.append(fx)
            st = json.loads(json.dumps(st))
            t = DAY1_START
            for _ in range(14):
                st, fx = v3.claim_sign(st, t)
                events.append(fx)
                st = json.loads(json.dumps(st))
                t += 86400
            for lvl in (20, 30, 40, 50, 60):
                st, fx = v3.claim_level(st, lvl, 60, t)
                events.append(fx)
                st = json.loads(json.dumps(st))
            main_ids = list(v3_data.MAIN_TASK_IDS)
            for tier_id in range(1, 8):
                st, fx = v3.claim_progress(st, tier_id, main_ids, t)
                events.append(fx)
                st = json.loads(json.dumps(st))
            st, fx = v3.graduate(st, list(v3_data.CURRICULUM_TASK_IDS), t + 5)
            events.append(fx)
            return json.loads(json.dumps(st)), events

        s1, e1 = run_sequence()
        s2, e2 = run_sequence()
        self.assertEqual(s1, s2)
        self.assertEqual(e1, e2)
        self.assertEqual(_json_sha({"state": s1, "events": e1}), _json_sha({"state": s2, "events": e2}))


if __name__ == "__main__":
    unittest.main()
