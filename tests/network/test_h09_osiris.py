"""Unit tests for the pure Osiris Tactical Study reducer (v5_server/business/h09_osiris.py)."""

from __future__ import annotations

import ast
import copy
import hashlib
import json
from pathlib import Path
import random
import sqlite3
import time
import unittest
from unittest import mock

from v5_server.business import h09_osiris
from v5_server.business import h09_osiris_data


REPO_ROOT = Path(__file__).resolve().parents[2]
OSIRIS_MODULE_PATH = REPO_ROOT / "v5_server" / "business" / "h09_osiris.py"

SAVE_ID = "12345678-1234-4123-8123-123456789abc"
ACTIVITY_ID = h09_osiris.ACTIVITY_ID
UINT32_MAX = h09_osiris.UINT32_MAX
UINT64_MAX = h09_osiris.UINT64_MAX
INT32_MAX = h09_osiris.INT32_MAX
MAX_BID = h09_osiris.MAX_BID

NORMAL_STAGE_ORDER = [
    sid
    for sid, _cfg in sorted(
        (
            (int(k), v)
            for k, v in h09_osiris_data.NATIVE_STAGES.items()
            if v["rank_activity"] == 0
        ),
        key=lambda item: item[1]["id"],
    )
]
SANDBOX_STAGE_ORDER = [
    sid
    for sid, _cfg in sorted(
        (
            (int(k), v)
            for k, v in h09_osiris_data.NATIVE_STAGES.items()
            if v["rank_activity"] == 1
        ),
        key=lambda item: item[1]["id"],
    )
]
DEFAULT_TRIAL_TEAM = [
    {"hero_id": 102003, "hero_type": 2},
    {"hero_id": 101108, "hero_type": 2},
    {"hero_id": 101304, "hero_type": 2},
]


class _ForbidImpureReplay:
    """Context manager blocking wall clock, RNG, SQLite, and file open during reducer calls."""

    def __enter__(self) -> "_ForbidImpureReplay":
        def _blocked(name: str):
            def _raiser(*args, **kwargs):
                raise AssertionError(
                    f"forbidden impure runtime call during reducer execution: {name}"
                )

            return _raiser

        self._patches = [
            mock.patch.object(time, "time", side_effect=_blocked("time.time")),
            mock.patch.object(time, "monotonic", side_effect=_blocked("time.monotonic")),
            mock.patch.object(random, "random", side_effect=_blocked("random.random")),
            mock.patch.object(random, "randint", side_effect=_blocked("random.randint")),
            mock.patch.object(sqlite3, "connect", side_effect=_blocked("sqlite3.connect")),
            mock.patch("builtins.open", side_effect=_blocked("builtins.open")),
        ]
        for patcher in self._patches:
            patcher.__enter__()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        for patcher in reversed(self._patches):
            patcher.__exit__(exc_type, exc, tb)


def _empty_report(outcome: int = 1, elapsed_ms: int = 50000) -> dict[str, object]:
    return {
        "outcome": outcome,
        "elapsed_ms": elapsed_ms,
        "stat_ids": [],
        "stat_values": [],
    }


def _complete_all_18_normal(
    save_id: str = SAVE_ID,
    start_now: int = 100,
) -> tuple[dict[str, object], int, int]:
    state = h09_osiris.init(save_id, start_now, fresh=True)
    now = start_now
    bid = 1
    for sid in NORMAL_STAGE_ORDER:
        now += 1
        state = h09_osiris.begin(
            state,
            {
                "real_stage_id": sid,
                "activity_id": ACTIVITY_ID,
                "bid": bid,
                "hero_refs": copy.deepcopy(DEFAULT_TRIAL_TEAM),
            },
            now,
        )
        now += 1
        state, _ = h09_osiris.settle(
            state, state["pending"], _empty_report(1, 25000), now
        )
        bid += 1
    return state, now, bid


class OsirisReducerTests(unittest.TestCase):
    def test_rules_document_binding_and_static_purity(self) -> None:
        self.assertEqual(h09_osiris.DATA_SHA, h09_osiris_data.DATA_SHA256)
        self.assertEqual(h09_osiris.DATA_SHA256, h09_osiris_data.DATA_SHA256)
        self.assertEqual(h09_osiris.CONTRACT_SHA256, h09_osiris_data.CONTRACT_SHA256)
        self.assertEqual(h09_osiris.NATIVE_STAGES_SHA256, h09_osiris_data.NATIVE_STAGES_SHA256)
        self.assertEqual(h09_osiris.NATIVE_CHAPTERS_SHA256, h09_osiris_data.NATIVE_CHAPTERS_SHA256)
        self.assertEqual(h09_osiris.NATIVE_HEROES_SHA256, h09_osiris_data.NATIVE_HEROES_SHA256)
        self.assertEqual(h09_osiris.TASKS_SHA256, h09_osiris_data.TASKS_SHA256)
        self.assertEqual(h09_osiris.ACTIVITY_ROWS_SHA256, h09_osiris_data.ACTIVITY_ROWS_SHA256)
        self.assertEqual(h09_osiris.POINT_REWARDS_SHA256, h09_osiris_data.POINT_REWARDS_SHA256)
        self.assertEqual(h09_osiris.TRIAL_DATA_SHA256, h09_osiris_data.TRIAL_DATA_SHA256)
        self.assertEqual(h09_osiris.SOURCE_PINS_SHA256, h09_osiris_data.SOURCE_PINS_SHA256)
        self.assertEqual(
            h09_osiris.FIXED_CLIENT_BUNDLE_SHA256,
            h09_osiris_data.FIXED_CLIENT_BUNDLE_SHA256,
        )

        self.assertEqual(len(h09_osiris.STATE_KEYS), 11)
        self.assertEqual(len(h09_osiris.IDENTITY_KEYS), 5)
        self.assertEqual(len(h09_osiris.REQUEST_KEYS), 4)
        self.assertEqual(len(h09_osiris.REPORT_KEYS), 4)

        expected_canonical = json.dumps(
            h09_osiris.RULES_DOCUMENT,
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        )
        expected_sha = hashlib.sha256(expected_canonical.encode("ascii")).hexdigest()
        self.assertEqual(h09_osiris.RULES_CANONICAL_JSON, expected_canonical)
        self.assertEqual(h09_osiris.RULES_SHA256, expected_sha)

        source = OSIRIS_MODULE_PATH.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(OSIRIS_MODULE_PATH))
        forbidden_modules = {
            "time",
            "datetime",
            "random",
            "secrets",
            "os",
            "pathlib",
            "sqlite3",
            "socket",
            "subprocess",
            "threading",
            "asyncio",
            "io",
        }
        forbidden_calls = {"print", "open", "eval", "exec", "input"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn(alias.name.split(".")[0], forbidden_modules)
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                self.assertNotIn(node.module.split(".")[0], forbidden_modules)
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                self.assertNotIn(node.func.id, forbidden_calls)

    def test_full_18_normal_chain_repeat_and_6_sandbox_unlock_with_scoring(self) -> None:
        self.assertEqual(len(NORMAL_STAGE_ORDER), 18)
        self.assertEqual(len(SANDBOX_STAGE_ORDER), 6)

        with _ForbidImpureReplay():
            state = h09_osiris.init(SAVE_ID, 100, fresh=True)
            self.assertEqual(set(state), h09_osiris.STATE_KEYS)
            self.assertEqual(state["origin"], "fresh")
            self.assertEqual(h09_osiris.render(state), {"pass_stages": [], "pass_chapters": []})
            self.assertEqual(
                h09_osiris.point_payload(state),
                {"activity_id": ACTIVITY_ID, "point": 0, "reward_list": []},
            )

            # Locked second normal stage & sandbox stage cannot be entered initially.
            with self.assertRaises(ValueError):
                h09_osiris.entry(state, 5260132, ACTIVITY_ID, DEFAULT_TRIAL_TEAM)
            with self.assertRaises(ValueError):
                h09_osiris.entry(state, 5260114, ACTIVITY_ID, DEFAULT_TRIAL_TEAM)

            now = 100
            bid = 10
            for idx, sid in enumerate(NORMAL_STAGE_ORDER, start=1):
                # Next stage (if any) must remain locked until sid is cleared.
                if idx < len(NORMAL_STAGE_ORDER):
                    with self.assertRaises(ValueError):
                        h09_osiris.entry(
                            state, NORMAL_STAGE_ORDER[idx], ACTIVITY_ID, DEFAULT_TRIAL_TEAM
                        )
                # Sandbox stages remain locked until all 18 normal stages finish.
                for sbx in SANDBOX_STAGE_ORDER:
                    with self.assertRaises(ValueError):
                        h09_osiris.entry(state, sbx, ACTIVITY_ID, DEFAULT_TRIAL_TEAM)

                self.assertEqual(
                    h09_osiris.entry(state, sid, ACTIVITY_ID, DEFAULT_TRIAL_TEAM), sid
                )
                now += 1
                state = h09_osiris.begin(
                    state,
                    {
                        "real_stage_id": sid,
                        "activity_id": ACTIVITY_ID,
                        "bid": bid,
                        "hero_refs": copy.deepcopy(DEFAULT_TRIAL_TEAM),
                    },
                    now,
                )
                self.assertEqual(set(state["pending"]), h09_osiris.IDENTITY_KEYS)
                now += 1
                elapsed = 40000 + idx
                state, fx = h09_osiris.settle(
                    state,
                    state["pending"],
                    _empty_report(outcome=1, elapsed_ms=elapsed),
                    now,
                )
                self.assertEqual(set(fx), h09_osiris.EFFECT_KEYS)
                self.assertEqual(fx["action"], "settle")
                self.assertTrue(fx["changed"])
                self.assertEqual(fx["rewards"], [])
                self.assertEqual(fx["point_receipts"], [])
                self.assertEqual(fx["mechanic_tasks_added"], [])
                self.assertIsNone(fx["response"])

                expected_rec = {"stage_id": sid, "pass_time": elapsed, "point": 0}
                notes = fx["notifications"]
                cmds = [n[0] for n in notes]
                self.assertNotIn(15009, cmds)
                self.assertNotIn(17009, cmds)
                self.assertNotIn(17023, cmds)
                if idx % 3 == 0:
                    chap_id = idx // 3
                    self.assertEqual(cmds, [68173, 68175, 68177, 60105, 60201])
                    self.assertEqual(notes[1], (68175, "p68_pb.sc_68175", {"pass_chapters": [chap_id]}))
                else:
                    self.assertEqual(cmds, [68173, 68177, 60105, 60201])
                self.assertEqual(notes[0], (68173, "p68_pb.sc_68173", {"pass_stages": [expected_rec]}))
                self.assertEqual(notes[-3], (68177, "p68_pb.sc_68177", {"pass_stage": expected_rec}))
                self.assertEqual(
                    notes[-2],
                    (60105, "p60_pb.sc_60105", {"score_info_list": [{"key": ACTIVITY_ID, "score": idx}]}),
                )
                self.assertEqual(
                    notes[-1],
                    (
                        60201,
                        "p60_pb.sc_60201",
                        {"activity_id": ACTIVITY_ID, "point": idx, "reward_list": []},
                    ),
                )
                bid += 1

            # Repeat win on normal stage updates pass_time, keeps point=0, emits only 68177.
            now += 1
            state = h09_osiris.begin(
                state,
                {
                    "real_stage_id": 5260131,
                    "activity_id": ACTIVITY_ID,
                    "bid": bid,
                    "hero_refs": copy.deepcopy(DEFAULT_TRIAL_TEAM),
                },
                now,
            )
            now += 1
            state, repeat_fx = h09_osiris.settle(
                state, state["pending"], _empty_report(1, 12345), now
            )
            bid += 1
            self.assertEqual(
                state["stages"]["5260131"],
                {"stage_id": 5260131, "pass_time": 12345, "point": 0},
            )
            self.assertEqual(
                repeat_fx["notifications"],
                [(68177, "p68_pb.sc_68177", {"pass_stage": {"stage_id": 5260131, "pass_time": 12345, "point": 0}})],
            )
            self.assertEqual(h09_osiris.point_payload(state)["point"], 18)
            self.assertEqual(h09_osiris.render(state)["pass_chapters"], [1, 2, 3, 4, 5, 6])

            # All 6 sandbox stages are now unlocked.
            for sbx in SANDBOX_STAGE_ORDER:
                self.assertEqual(h09_osiris.entry(state, sbx, ACTIVITY_ID, DEFAULT_TRIAL_TEAM), sbx)

            # Sandbox score with elapsed_ms=0 -> 800000 (no time bonus).
            sbx = 5260114
            now += 1
            state = h09_osiris.begin(
                state,
                {
                    "real_stage_id": sbx,
                    "activity_id": ACTIVITY_ID,
                    "bid": bid,
                    "hero_refs": copy.deepcopy(DEFAULT_TRIAL_TEAM),
                },
                now,
            )
            bid += 1
            now += 1
            state, sbx_fx0 = h09_osiris.settle(state, state["pending"], _empty_report(1, 0), now)
            self.assertEqual(state["stages"][str(sbx)], {"stage_id": sbx, "pass_time": 0, "point": 800000})
            self.assertEqual(
                [n[0] for n in sbx_fx0["notifications"]],
                [68173, 68177],
            )
            self.assertEqual(
                sbx_fx0["notifications"][1],
                (68177, "p68_pb.sc_68177", {"pass_stage": {"stage_id": sbx, "pass_time": 0, "point": 800000}}),
            )

            # Tie score at elapsed_ms=150000 (score=800000 == 800000) updates pass_time cleanly.
            now += 1
            state = h09_osiris.begin(
                state,
                {
                    "real_stage_id": sbx,
                    "activity_id": ACTIVITY_ID,
                    "bid": bid,
                    "hero_refs": copy.deepcopy(DEFAULT_TRIAL_TEAM),
                },
                now,
            )
            bid += 1
            now += 1
            state, sbx_fx_tie = h09_osiris.settle(
                state, state["pending"], _empty_report(1, 150000), now
            )
            self.assertEqual(
                state["stages"][str(sbx)],
                {"stage_id": sbx, "pass_time": 150000, "point": 800000},
            )
            self.assertEqual([n[0] for n in sbx_fx_tie["notifications"]], [68177])

            # Higher score (elapsed_ms=60000 -> 800000 + 60000*5 = 1100000) replaces best.
            now += 1
            state = h09_osiris.begin(
                state,
                {
                    "real_stage_id": sbx,
                    "activity_id": ACTIVITY_ID,
                    "bid": bid,
                    "hero_refs": copy.deepcopy(DEFAULT_TRIAL_TEAM),
                },
                now,
            )
            bid += 1
            now += 1
            state, sbx_fx_high = h09_osiris.settle(
                state, state["pending"], _empty_report(1, 60000), now
            )
            self.assertEqual(
                state["stages"][str(sbx)],
                {"stage_id": sbx, "pass_time": 60000, "point": 1100000},
            )
            self.assertEqual(sbx_fx_high["notifications"], [
                (68177, "p68_pb.sc_68177", {"pass_stage": {"stage_id": sbx, "pass_time": 60000, "point": 1100000}})
            ])

            # Lower score (elapsed_ms=100000 -> 900000) preserves best 1100000, 68177 carries current 900000.
            now += 1
            state = h09_osiris.begin(
                state,
                {
                    "real_stage_id": sbx,
                    "activity_id": ACTIVITY_ID,
                    "bid": bid,
                    "hero_refs": copy.deepcopy(DEFAULT_TRIAL_TEAM),
                },
                now,
            )
            bid += 1
            now += 1
            state, sbx_fx_low = h09_osiris.settle(
                state, state["pending"], _empty_report(1, 100000), now
            )
            self.assertEqual(
                state["stages"][str(sbx)],
                {"stage_id": sbx, "pass_time": 60000, "point": 1100000},
            )
            self.assertEqual(state["recent_report"]["score"], 900000)
            self.assertEqual(state["recent_report"]["best_score"], 1100000)
            self.assertEqual(
                sbx_fx_low["notifications"],
                [
                    (
                        68177,
                        "p68_pb.sc_68177",
                        {"pass_stage": {"stage_id": sbx, "pass_time": 100000, "point": 900000}},
                    )
                ],
            )

            # Sandbox missing earlier normal stage fails even if 5260163 exists in captured snapshot.
            gap_stages = {
                "pass_stages": [
                    {"stage_id": sid, "pass_time": 10, "point": 0}
                    for sid in NORMAL_STAGE_ORDER[1:]
                ],
                "pass_chapters": [2, 3, 4, 5, 6],
            }
            gap_pts = {"activity_id": ACTIVITY_ID, "point": 17, "reward_list": []}
            gap_state = h09_osiris.init(
                SAVE_ID, 500, provider=gap_stages, point_provider=gap_pts
            )
            with self.assertRaises(ValueError):
                h09_osiris.entry(gap_state, 5260114, ACTIVITY_ID, DEFAULT_TRIAL_TEAM)

    def test_sandbox_score_uint32_cap(self) -> None:
        state, now, bid = _complete_all_18_normal()
        state = h09_osiris.begin(
            state,
            {
                "real_stage_id": 5260124,
                "activity_id": ACTIVITY_ID,
                "bid": bid,
                "hero_refs": copy.deepcopy(DEFAULT_TRIAL_TEAM),
            },
            now + 1,
        )
        with mock.patch.object(h09_osiris, "_BASE_POINT", UINT32_MAX - 10):
            settled, _ = h09_osiris.settle(
                state, state["pending"], _empty_report(1, 1000), now + 2
            )
        self.assertEqual(settled["stages"]["5260124"]["point"], UINT32_MAX)

    def test_loss_or_quit_clears_pending_only(self) -> None:
        state, now, bid = _complete_all_18_normal()
        before_stages = copy.deepcopy(state["stages"])
        before_tasks = list(state["mechanic_tasks"])
        before_claims = list(state["claimed_points"])

        state = h09_osiris.begin(
            state,
            {
                "real_stage_id": 5260134,
                "activity_id": ACTIVITY_ID,
                "bid": bid,
                "hero_refs": copy.deepcopy(DEFAULT_TRIAL_TEAM),
            },
            now + 1,
        )
        lost, fx = h09_osiris.settle(
            state,
            state["pending"],
            {"outcome": 3, "elapsed_ms": 99999, "stat_ids": [95], "stat_values": [50]},
            now + 2,
            limited_active=True,
        )
        self.assertIsNone(lost["pending"])
        self.assertEqual(lost["stages"], before_stages)
        self.assertEqual(lost["mechanic_tasks"], before_tasks)
        self.assertEqual(lost["claimed_points"], before_claims)
        self.assertEqual(lost["recent_report"]["outcome"], 3)
        self.assertEqual(lost["recent_report"]["score"], 0)
        self.assertEqual(lost["recent_report"]["best_score"], 0)
        self.assertEqual(lost["recent_report"]["mechanic_tasks_added"], [])
        self.assertEqual(fx["notifications"], [])
        self.assertEqual(fx["rewards"], [])
        self.assertEqual(fx["point_receipts"], [])
        self.assertEqual(fx["mechanic_tasks_added"], [])

    def test_hero_roles_unlocks_owned_vs_trial_and_donor_rejections(self) -> None:
        state = h09_osiris.init(SAVE_ID, 100, fresh=True)
        # Valid solo initial leader (trial).
        self.assertEqual(
            h09_osiris.entry(
                state,
                5260131,
                ACTIVITY_ID,
                [{"hero_id": 121102, "hero_type": 2}],
            ),
            5260131,
        )
        # Permanent initial leader requires explicit owned_heroes.
        with self.assertRaises(ValueError):
            h09_osiris.entry(
                state,
                5260131,
                ACTIVITY_ID,
                [{"hero_id": 1211, "hero_type": 1}],
            )
        # Unrelated donor owned hero cannot stand in for 1211.
        with self.assertRaises(ValueError):
            h09_osiris.entry(
                state,
                5260131,
                ACTIVITY_ID,
                [{"hero_id": 1211, "hero_type": 1}],
                owned_heroes=[1085],
            )
        # Mixed lineup: owned base leader + trial support succeeds.
        self.assertEqual(
            h09_osiris.entry(
                state,
                5260131,
                ACTIVITY_ID,
                [
                    {"hero_id": 1211, "hero_type": 1},
                    {"hero_id": 101108, "hero_type": 2},
                ],
                owned_heroes=(1211,),
            ),
            5260131,
        )

        # All 4 initial leaders & all 7 initial supports are admissible immediately.
        for leader_cid in (102003, 103403, 104904, 121102):
            self.assertEqual(
                h09_osiris.entry(state, 5260131, ACTIVITY_ID, [{"hero_id": leader_cid, "hero_type": 2}]),
                5260131,
            )
        for sup_cid in (101108, 101304, 108106, 108408, 108904, 109503, 113908):
            self.assertEqual(
                h09_osiris.entry(
                    state,
                    5260131,
                    ACTIVITY_ID,
                    [{"hero_id": 102003, "hero_type": 2}, {"hero_id": sup_cid, "hero_type": 2}],
                ),
                5260131,
            )

        # Locked supports remain rejected (even if present in owned_heroes) until their unlock stage clears.
        unlock_checks = {
            5260121: (1075, 107507),
            5260122: (1133, 113303),
            5260111: (1111, 111108),
            5260141: (1042, 104210),
            5260151: (1138, 113807),
        }
        for base_id, char_id in unlock_checks.values():
            for bad_locked in (
                [{"hero_id": 102003, "hero_type": 2}, {"hero_id": char_id, "hero_type": 2}],
                [{"hero_id": 102003, "hero_type": 2}, {"hero_id": base_id, "hero_type": 1}],
            ):
                with self.assertRaises(ValueError):
                    h09_osiris.entry(
                        state,
                        5260131,
                        ACTIVITY_ID,
                        bad_locked,
                        owned_heroes=[base_id],
                    )

        # Advance through stage 5260151; verify each unlockable support unlocks at its exact stage.
        now = 100
        bid = 1
        for sid in NORMAL_STAGE_ORDER[:13]:
            now += 1
            state = h09_osiris.begin(
                state,
                {
                    "real_stage_id": sid,
                    "activity_id": ACTIVITY_ID,
                    "bid": bid,
                    "hero_refs": copy.deepcopy(DEFAULT_TRIAL_TEAM),
                },
                now,
            )
            now += 1
            state, _ = h09_osiris.settle(state, state["pending"], _empty_report(), now)
            bid += 1
            if sid in unlock_checks:
                base_id, char_id = unlock_checks[sid]
                next_sid = NORMAL_STAGE_ORDER[NORMAL_STAGE_ORDER.index(sid) + 1]
                self.assertEqual(
                    h09_osiris.entry(
                        state,
                        next_sid,
                        ACTIVITY_ID,
                        [{"hero_id": 102003, "hero_type": 2}, {"hero_id": char_id, "hero_type": 2}],
                        owned_heroes=(),
                    ),
                    next_sid,
                )
                with self.assertRaises(ValueError):
                    h09_osiris.entry(
                        state,
                        next_sid,
                        ACTIVITY_ID,
                        [{"hero_id": 102003, "hero_type": 2}, {"hero_id": base_id, "hero_type": 1}],
                        owned_heroes=(),
                    )
                self.assertEqual(
                    h09_osiris.entry(
                        state,
                        next_sid,
                        ACTIVITY_ID,
                        [{"hero_id": 102003, "hero_type": 2}, {"hero_id": base_id, "hero_type": 1}],
                        owned_heroes=[base_id],
                    ),
                    next_sid,
                )

        # Role mismatches, wrong size, crossed kind IDs, duplicates (including mixed type 1 & 2), bad owned_heroes.
        bad_lineups = [
            [],
            [
                {"hero_id": 102003, "hero_type": 2},
                {"hero_id": 101108, "hero_type": 2},
                {"hero_id": 101304, "hero_type": 2},
                {"hero_id": 108106, "hero_type": 2},
            ],
            [{"hero_id": 101108, "hero_type": 2}],  # support in leader slot
            [{"hero_id": 102003, "hero_type": 2}, {"hero_id": 103403, "hero_type": 2}],  # leader in support slot
            [{"hero_id": 102003, "hero_type": 1}],  # trial charactor_id passed as hero_type 1
            [{"hero_id": 1020, "hero_type": 2}],  # baseHero passed as hero_type 2
            [{"hero_id": 102003, "hero_type": 3}],  # unknown hero_type
            [{"hero_id": 999999, "hero_type": 2}],
            [{"hero_id": 102003, "hero_type": 2, "extra": 1}],
            [
                {"hero_id": 102003, "hero_type": 2},
                {"hero_id": 101108, "hero_type": 2},
                {"hero_id": 101108, "hero_type": 2},
            ],
            [
                {"hero_id": 102003, "hero_type": 2},
                {"hero_id": 1011, "hero_type": 1},
                {"hero_id": 101108, "hero_type": 2},
            ],
        ]
        for lineup in bad_lineups:
            with self.assertRaises(ValueError):
                h09_osiris.entry(
                    state,
                    5260122,
                    ACTIVITY_ID,
                    lineup,
                    owned_heroes=[1020, 1011, 102003],
                )
        for bad_owned in ({1020}, [1020, 1020], [True], [0], [-1], [UINT32_MAX + 1]):
            with self.assertRaises(ValueError):
                h09_osiris.entry(
                    state,
                    5260122,
                    ACTIVITY_ID,
                    [{"hero_id": 102003, "hero_type": 2}],
                    owned_heroes=bad_owned,  # type: ignore[arg-type]
                )

    def test_providers_captured_missing_legacy_foreign_activity_and_no_recompute(self) -> None:
        # Fresh accepts None or explicitly empty 68171 / 323801 60201; rejects inherited content.
        self.assertEqual(
            h09_osiris.init(
                SAVE_ID,
                10,
                provider={"pass_stages": [], "pass_chapters": []},
                point_provider={"activity_id": ACTIVITY_ID, "point": 0, "reward_list": []},
                fresh=True,
            )["origin"],
            "fresh",
        )
        for bad_fresh_p, bad_fresh_pt in (
            ({"pass_stages": [{"stage_id": 5260131, "pass_time": 10, "point": 0}], "pass_chapters": []}, None),
            (None, {"activity_id": ACTIVITY_ID, "point": 1, "reward_list": []}),
            (None, {"activity_id": ACTIVITY_ID, "point": 0, "reward_list": [32380101]}),
            ({}, None),
            (None, {}),
            (None, {"activity_id": 323641, "point": 0, "reward_list": []}),
        ):
            with self.assertRaises(ValueError):
                h09_osiris.init(
                    SAVE_ID, 10, provider=bad_fresh_p, point_provider=bad_fresh_pt, fresh=True
                )

        # Dual captured preserves historical sandbox score without local formula recomputation.
        cap_provider = {
            "pass_stages": [
                {"stage_id": sid, "pass_time": 12000, "point": 0}
                for sid in NORMAL_STAGE_ORDER
            ]
            + [{"stage_id": 5260114, "pass_time": 250000, "point": 1999999}],
            "pass_chapters": [1, 2],  # subset of derived [1..6] accepted
        }
        cap_point = {
            "activity_id": ACTIVITY_ID,
            "point": 18,
            "reward_list": [32380103, 32380101],
        }
        captured = h09_osiris.init(
            SAVE_ID, 50, provider=cap_provider, point_provider=cap_point, fresh=False
        )
        self.assertEqual(captured["origin"], "captured")
        self.assertEqual(captured["stages"]["5260114"]["point"], 1999999)
        self.assertEqual(captured["claimed_points"], [32380101, 32380103])
        self.assertEqual(h09_osiris.render(captured)["pass_chapters"], [1, 2, 3, 4, 5, 6])
        self.assertEqual(
            h09_osiris.point_payload(captured),
            {"activity_id": ACTIVITY_ID, "point": 18, "reward_list": [32380101, 32380103]},
        )

        # Lower sandbox settle preserves captured 1999999 while 68177 carries current result.
        cap_pending = h09_osiris.begin(
            captured,
            {
                "real_stage_id": 5260114,
                "activity_id": ACTIVITY_ID,
                "bid": 1,
                "hero_refs": copy.deepcopy(DEFAULT_TRIAL_TEAM),
            },
            51,
        )
        cap_after, cap_fx = h09_osiris.settle(
            cap_pending, cap_pending["pending"], _empty_report(1, 1000), 52
        )
        self.assertEqual(cap_after["stages"]["5260114"], {"stage_id": 5260114, "pass_time": 250000, "point": 1999999})
        self.assertEqual(
            cap_fx["notifications"],
            [
                (
                    68177,
                    "p68_pb.sc_68177",
                    {"pass_stage": {"stage_id": 5260114, "pass_time": 1000, "point": 1395000}},
                )
            ],
        )

        # Non-fresh missing either provider -> missing_legacy, retaining trusted half.
        leg_neither = h09_osiris.init(SAVE_ID, 50, fresh=False)
        self.assertEqual(leg_neither["origin"], "missing_legacy")
        self.assertEqual(leg_neither["stages"], {})
        self.assertEqual(leg_neither["claimed_points"], [])

        leg_only_68171 = h09_osiris.init(SAVE_ID, 50, provider=cap_provider, point_provider=None)
        self.assertEqual(leg_only_68171["origin"], "missing_legacy")
        self.assertEqual(len(leg_only_68171["stages"]), 19)
        self.assertEqual(leg_only_68171["claimed_points"], [])
        with self.assertRaises(ValueError):
            h09_osiris.claim_points(leg_only_68171, [32380102], 51)

        leg_only_60201 = h09_osiris.init(
            SAVE_ID,
            50,
            provider=None,
            point_provider={"activity_id": ACTIVITY_ID, "point": 5, "reward_list": [32380102, 32380101]},
        )
        self.assertEqual(leg_only_60201["origin"], "missing_legacy")
        self.assertEqual(leg_only_60201["stages"], {})
        self.assertEqual(leg_only_60201["claimed_points"], [32380101, 32380102])
        leg_prog = h09_osiris.begin(
            leg_only_60201,
            {
                "real_stage_id": 5260131,
                "activity_id": ACTIVITY_ID,
                "bid": 444,
                "hero_refs": copy.deepcopy(DEFAULT_TRIAL_TEAM),
            },
            51,
        )
        leg_prog, leg_fx = h09_osiris.settle(leg_prog, leg_prog["pending"], _empty_report(1, 5000), 52)
        self.assertEqual(leg_prog["origin"], "missing_legacy")
        self.assertEqual(
            h09_osiris.point_payload(leg_prog),
            {"activity_id": ACTIVITY_ID, "point": 1, "reward_list": [32380101, 32380102]},
        )
        self.assertEqual(
            leg_fx["notifications"][-1],
            (
                60201,
                "p60_pb.sc_60201",
                {"activity_id": ACTIVITY_ID, "point": 1, "reward_list": [32380101, 32380102]},
            ),
        )
        with self.assertRaises(ValueError):
            h09_osiris.claim_points(leg_prog, [32380103], 53)

        # Foreign-activity 60201 or mismatched/malformed providers strictly rejected.
        bad_point_providers = [
            {"activity_id": 323641, "point": 0, "reward_list": []},
            {"activity_id": 0, "point": 0, "reward_list": []},
            {"activity_id": True, "point": 0, "reward_list": []},
            {"activity_id": ACTIVITY_ID, "point": 0},
            {"activity_id": ACTIVITY_ID, "point": 0, "reward_list": [], "extra": 1},
            {"activity_id": ACTIVITY_ID, "point": 19, "reward_list": []},
            {"activity_id": ACTIVITY_ID, "point": -1, "reward_list": []},
            {"activity_id": ACTIVITY_ID, "point": True, "reward_list": []},
            {"activity_id": ACTIVITY_ID, "point": 0, "reward_list": [32380199]},
            {"activity_id": ACTIVITY_ID, "point": 0, "reward_list": [32380101, 32380101]},
        ]
        for bad_pt in bad_point_providers:
            with self.assertRaises(ValueError):
                h09_osiris.init(SAVE_ID, 50, point_provider=bad_pt)  # type: ignore[arg-type]

        # Count mismatch when both providers exist -> rejected.
        with self.assertRaises(ValueError):
            h09_osiris.init(
                SAVE_ID,
                50,
                provider={"pass_stages": [{"stage_id": 5260131, "pass_time": 10, "point": 0}], "pass_chapters": []},
                point_provider={"activity_id": ACTIVITY_ID, "point": 2, "reward_list": []},
            )

        bad_stage_providers = [
            {"pass_stages": [], "pass_chapters": [1]},  # fabricated chapter without stages
            {
                "pass_stages": [
                    {"stage_id": 5260131, "pass_time": 10, "point": 0},
                    {"stage_id": 5260132, "pass_time": 10, "point": 0},
                ],
                "pass_chapters": [1],
            },  # incomplete chapter
            {"pass_stages": [], "pass_chapters": [7]},  # sandbox chapter cannot be in pass_chapters
            {"pass_stages": [], "pass_chapters": [99]},
            {
                "pass_stages": [
                    {"stage_id": 5260131, "pass_time": 10, "point": 0},
                    {"stage_id": 5260132, "pass_time": 10, "point": 0},
                    {"stage_id": 5260133, "pass_time": 10, "point": 0},
                ],
                "pass_chapters": [1, 1],
            },
            {"pass_stages": [{"stage_id": 5260131, "pass_time": 10, "point": 1}], "pass_chapters": []},  # nonzero normal point
            {"pass_stages": [{"stage_id": 5260131, "pass_time": 10, "point": 0}] * 2, "pass_chapters": []},
            {"pass_stages": [{"stage_id": 9999999, "pass_time": 10, "point": 0}], "pass_chapters": []},
            {"pass_stages": [{"stage_id": 5260131, "pass_time": 10, "point": 0, "extra": 0}], "pass_chapters": []},
            {"pass_stages": []},
        ]
        for bad_sp in bad_stage_providers:
            with self.assertRaises(ValueError):
                h09_osiris.init(
                    SAVE_ID,
                    50,
                    provider=bad_sp,  # type: ignore[arg-type]
                    point_provider={"activity_id": ACTIVITY_ID, "point": 0, "reward_list": []},
                )

    def test_mechanic_tasks_and_report_stat_guards(self) -> None:
        state, now, bid = _complete_all_18_normal()

        # limited_active=False never triggers mechanic tasks even if counters exceed threshold.
        now += 1
        state = h09_osiris.begin(
            state,
            {
                "real_stage_id": 5260134,
                "activity_id": ACTIVITY_ID,
                "bid": bid,
                "hero_refs": copy.deepcopy(DEFAULT_TRIAL_TEAM),
            },
            now,
        )
        bid += 1
        now += 1
        state, fx_off = h09_osiris.settle(
            state,
            state["pending"],
            {"outcome": 1, "elapsed_ms": 50000, "stat_ids": [95], "stat_values": [10]},
            now,
            limited_active=False,
        )
        self.assertEqual(state["mechanic_tasks"], [])
        self.assertEqual(fx_off["mechanic_tasks_added"], [])

        # Wrong stage record or below threshold does not trigger.
        now += 1
        state = h09_osiris.begin(
            state,
            {
                "real_stage_id": 5260134,
                "activity_id": ACTIVITY_ID,
                "bid": bid,
                "hero_refs": copy.deepcopy(DEFAULT_TRIAL_TEAM),
            },
            now,
        )
        bid += 1
        now += 1
        state, _ = h09_osiris.settle(
            state,
            state["pending"],
            {"outcome": 1, "elapsed_ms": 50000, "stat_ids": [93, 95], "stat_values": [99, 9]},
            now,
            limited_active=True,
        )
        self.assertEqual(state["mechanic_tasks"], [])

        # Trigger all 6 mechanic tasks across the 6 sandbox stages in any order -> stored ascending.
        expected_triggers = [
            (5260164, 98, 2, 40103022),
            (5260114, 93, 5, 40103019),
            (5260134, 95, 10, 40103017),
            (5260124, 94, 5, 40103018),
            (5260144, 96, 3, 40103020),
            (5260154, 97, 12, 40103021),
        ]
        seen_tasks: set[int] = set()
        for sid, rec_id, val, tid in expected_triggers:
            now += 1
            state = h09_osiris.begin(
                state,
                {
                    "real_stage_id": sid,
                    "activity_id": ACTIVITY_ID,
                    "bid": bid,
                    "hero_refs": copy.deepcopy(DEFAULT_TRIAL_TEAM),
                },
                now,
            )
            bid += 1
            now += 1
            state, fx = h09_osiris.settle(
                state,
                state["pending"],
                {
                    "outcome": 1,
                    "elapsed_ms": 40000,
                    "stat_ids": [rec_id, 99, 100],
                    "stat_values": [val, 1, 2],
                },
                now,
                limited_active=True,
            )
            seen_tasks.add(tid)
            self.assertEqual(fx["mechanic_tasks_added"], [tid])
            self.assertEqual(state["mechanic_tasks"], sorted(seen_tasks))

        # Repeat win on already-completed mechanic task does not emit duplicate addition.
        now += 1
        state = h09_osiris.begin(
            state,
            {
                "real_stage_id": 5260164,
                "activity_id": ACTIVITY_ID,
                "bid": bid,
                "hero_refs": copy.deepcopy(DEFAULT_TRIAL_TEAM),
            },
            now,
        )
        bid += 1
        now += 1
        state, fx_repeat = h09_osiris.settle(
            state,
            state["pending"],
            {"outcome": 1, "elapsed_ms": 40000, "stat_ids": [98], "stat_values": [99]},
            now,
            limited_active=True,
        )
        self.assertEqual(fx_repeat["mechanic_tasks_added"], [])

        # Report & stat guard rejections (do not mutate pending state).
        now += 1
        armed = h09_osiris.begin(
            state,
            {
                "real_stage_id": 5260164,
                "activity_id": ACTIVITY_ID,
                "bid": bid,
                "hero_refs": copy.deepcopy(DEFAULT_TRIAL_TEAM),
            },
            now,
        )
        bad_reports = [
            {"outcome": 2, "elapsed_ms": 1, "stat_ids": [], "stat_values": []},
            {"outcome": True, "elapsed_ms": 1, "stat_ids": [], "stat_values": []},
            {"outcome": 1, "elapsed_ms": -1, "stat_ids": [], "stat_values": []},
            {"outcome": 1, "elapsed_ms": UINT32_MAX + 1, "stat_ids": [], "stat_values": []},
            {"outcome": 1, "elapsed_ms": True, "stat_ids": [], "stat_values": []},
            {"outcome": 1, "elapsed_ms": 1, "stat_ids": [92], "stat_values": [1]},
            {"outcome": 1, "elapsed_ms": 1, "stat_ids": [101], "stat_values": [1]},
            {"outcome": 1, "elapsed_ms": 1, "stat_ids": [93, 93], "stat_values": [1, 2]},
            {
                "outcome": 1,
                "elapsed_ms": 1,
                "stat_ids": [93, 94, 95, 96, 97, 98, 99, 100, 93],
                "stat_values": [1] * 9,
            },
            {"outcome": 1, "elapsed_ms": 1, "stat_ids": [93], "stat_values": [-1]},
            {"outcome": 1, "elapsed_ms": 1, "stat_ids": [93], "stat_values": [INT32_MAX + 1]},
            {"outcome": 1, "elapsed_ms": 1, "stat_ids": [93], "stat_values": [True]},
            {"outcome": 1, "elapsed_ms": 1, "stat_ids": [93, 94], "stat_values": [1]},
            {"outcome": 1, "elapsed_ms": 1, "stat_ids": [], "stat_values": [], "mechanic_tasks": [40103017]},
        ]
        for bad_rep in bad_reports:
            with self.assertRaises(ValueError):
                h09_osiris.settle(armed, armed["pending"], bad_rep, now + 1, limited_active=True)

    def test_claim_points_atomicity_receipt_index_no_deduction_and_merge(self) -> None:
        state, now, _ = _complete_all_18_normal()

        # Unsorted request batch -> sorted ascending point_receipts & 60107, merged rewards, non-deduction.
        state, fx1 = h09_osiris.claim_points(
            state, [32380103, 32380101], now + 1
        )
        self.assertEqual(state["claimed_points"], [32380101, 32380103])
        self.assertEqual(fx1["action"], "claim_points")
        self.assertTrue(fx1["changed"])
        self.assertEqual(fx1["point_receipts"], [32380101, 32380103])
        self.assertEqual(
            fx1["rewards"],
            [
                {"id": 1, "num": 40},
                {"id": 2, "num": 20000},
                {"id": 40103, "num": 10},
            ],
        )
        self.assertEqual(
            fx1["notifications"],
            [(60107, "p60_pb.sc_60107", {"reward_info_list": [32380101, 32380103]})],
        )
        self.assertEqual(
            fx1["response"],
            {"result": 0, "reward_list": copy.deepcopy(fx1["rewards"])},
        )
        # Points derived count is NEVER deducted after claiming.
        self.assertEqual(
            h09_osiris.point_payload(state),
            {"activity_id": ACTIVITY_ID, "point": 18, "reward_list": [32380101, 32380103]},
        )

        # Whole-batch atomicity against claimed_points and receipt_points.
        snapshot = copy.deepcopy(state)
        with self.assertRaises(ValueError):
            h09_osiris.claim_points(state, [32380102, 32380103], now + 2)
        with self.assertRaises(ValueError):
            h09_osiris.claim_points(
                state, [32380102, 32380104], now + 2, receipt_points=(32380104,)
            )
        self.assertEqual(state, snapshot)

        # Tier 18 includes special item 7020 x 1.
        state, fx_all = h09_osiris.claim_points(
            state,
            [32380102] + [32380100 + n for n in range(4, 19)],
            now + 2,
        )
        self.assertEqual(
            fx_all["rewards"],
            [
                {"id": 1, "num": 320},
                {"id": 2, "num": 150000},
                {"id": 7020, "num": 1},
                {"id": 40103, "num": 80},
            ],
        )

        # Captured inherited claimed_points cannot be re-claimed (no backfill).
        cap = h09_osiris.init(
            SAVE_ID,
            100,
            provider={
                "pass_stages": [{"stage_id": 5260131, "pass_time": 10, "point": 0}],
                "pass_chapters": [],
            },
            point_provider={
                "activity_id": ACTIVITY_ID,
                "point": 1,
                "reward_list": [32380101],
            },
        )
        with self.assertRaises(ValueError):
            h09_osiris.claim_points(cap, [32380101], 101)
        with self.assertRaises(ValueError):
            h09_osiris.claim_points(cap, [32380102], 101)

        # Bad claim inputs & u32 reward merge overflow.
        for bad_ids in ([], [True], [32380199], [32380102, 32380102], {32380102}):
            with self.assertRaises(ValueError):
                h09_osiris.claim_points(
                    state if bad_ids else cap, bad_ids, now + 5  # type: ignore[arg-type]
                )
        with self.assertRaises(ValueError):
            h09_osiris.claim_points(
                cap, [32380101], 101, receipt_points=(32380103, 32380102)
            )

        overflow_ready, overflow_now, _ = _complete_all_18_normal()
        patched_row = dict(h09_osiris._POINT_REWARDS[32380102])
        patched_row["clean_items"] = ((1, UINT32_MAX - 10),)
        with mock.patch.dict(h09_osiris._POINT_REWARDS, {32380102: patched_row}):
            with self.assertRaises(ValueError):
                h09_osiris.claim_points(
                    overflow_ready, [32380101, 32380102], overflow_now + 1
                )

    def test_identity_orphan_bid_overflow_corruption_monotonic_roundtrip_and_immutability(
        self,
    ) -> None:
        state = h09_osiris.init(SAVE_ID, 100, fresh=True)

        # Orphan pending can be replaced with a new bid; reusing pending or recent bid fails.
        req1 = {
            "real_stage_id": 5260131,
            "activity_id": ACTIVITY_ID,
            "bid": 11,
            "hero_refs": copy.deepcopy(DEFAULT_TRIAL_TEAM),
        }
        s1 = h09_osiris.begin(state, req1, 101)
        with self.assertRaises(ValueError):
            h09_osiris.begin(
                s1,
                {
                    "real_stage_id": 5260131,
                    "activity_id": ACTIVITY_ID,
                    "bid": 11,
                    "hero_refs": copy.deepcopy(DEFAULT_TRIAL_TEAM),
                },
                102,
            )

        s2 = h09_osiris.begin(
            s1,
            {
                "real_stage_id": 5260131,
                "activity_id": ACTIVITY_ID,
                "bid": 12,
                "hero_refs": copy.deepcopy(DEFAULT_TRIAL_TEAM),
            },
            102,
        )
        self.assertEqual(s2["pending"]["attempt"], 2)
        self.assertEqual(s2["next_attempt"], 3)

        # Stale attempt=1 identity cannot settle attempt=2 pending.
        with self.assertRaises(ValueError):
            h09_osiris.settle(s2, s1["pending"], _empty_report(), 103)

        s3, _ = h09_osiris.settle(s2, s2["pending"], _empty_report(), 103)
        with self.assertRaises(ValueError):
            h09_osiris.settle(s3, s2["pending"], _empty_report(), 104)
        with self.assertRaises(ValueError):
            h09_osiris.begin(
                s3,
                {
                    "real_stage_id": 5260131,
                    "activity_id": ACTIVITY_ID,
                    "bid": 12,  # collides with recent_report bid
                    "hero_refs": copy.deepcopy(DEFAULT_TRIAL_TEAM),
                },
                104,
            )

        # Max bid < 2**52 allowed, invalid bids rejected.
        s_max_bid = h09_osiris.begin(
            s3,
            {
                "real_stage_id": 5260131,
                "activity_id": ACTIVITY_ID,
                "bid": MAX_BID,
                "hero_refs": copy.deepcopy(DEFAULT_TRIAL_TEAM),
            },
            104,
        )
        self.assertEqual(s_max_bid["pending"]["bid"], MAX_BID)
        for bad_bid in (0, -1, MAX_BID + 1, True):
            with self.assertRaises(ValueError):
                h09_osiris.begin(
                    s3,
                    {
                        "real_stage_id": 5260131,
                        "activity_id": ACTIVITY_ID,
                        "bid": bad_bid,
                        "hero_refs": copy.deepcopy(DEFAULT_TRIAL_TEAM),
                    },
                    104,
                )

        # Wrong activity (including 0) rejected cleanly.
        for bad_act in (0, 323641, True):
            with self.assertRaises(ValueError):
                h09_osiris.entry(s3, 5260131, bad_act, DEFAULT_TRIAL_TEAM)
            with self.assertRaises(ValueError):
                h09_osiris.begin(
                    s3,
                    {
                        "real_stage_id": 5260131,
                        "activity_id": bad_act,
                        "bid": 500,
                        "hero_refs": copy.deepcopy(DEFAULT_TRIAL_TEAM),
                    },
                    104,
                )

        # Revision and next_attempt u64 overflow guards.
        rev_max = copy.deepcopy(s_max_bid)
        rev_max["revision"] = UINT64_MAX
        with self.assertRaises(ValueError):
            h09_osiris.begin(
                rev_max,
                {
                    "real_stage_id": 5260131,
                    "activity_id": ACTIVITY_ID,
                    "bid": 777,
                    "hero_refs": copy.deepcopy(DEFAULT_TRIAL_TEAM),
                },
                105,
            )
        with self.assertRaises(ValueError):
            h09_osiris.settle(rev_max, rev_max["pending"], _empty_report(), 105)
        with self.assertRaises(ValueError):
            h09_osiris.claim_points(rev_max, [32380101], 105)

        att_max = copy.deepcopy(s3)
        att_max["next_attempt"] = UINT64_MAX
        with self.assertRaises(ValueError):
            h09_osiris.begin(
                att_max,
                {
                    "real_stage_id": 5260131,
                    "activity_id": ACTIVITY_ID,
                    "bid": 778,
                    "hero_refs": copy.deepcopy(DEFAULT_TRIAL_TEAM),
                },
                105,
            )

        # Monotonic now & bool rejection.
        for bad_now in (102, True, UINT32_MAX + 1, -1):
            with self.assertRaises(ValueError):
                h09_osiris.begin(
                    s3,
                    {
                        "real_stage_id": 5260131,
                        "activity_id": ACTIVITY_ID,
                        "bid": 800,
                        "hero_refs": copy.deepcopy(DEFAULT_TRIAL_TEAM),
                    },
                    bad_now,
                )
            with self.assertRaises(ValueError):
                h09_osiris.claim_points(s3, [32380101], bad_now)

        # Corrupt state assertions.
        def _corrupt(mutator):
            bad = copy.deepcopy(s_max_bid)
            mutator(bad)
            with self.assertRaises(ValueError):
                h09_osiris.validate(bad)

        _corrupt(lambda d: d.__setitem__("version", 2))
        _corrupt(lambda d: d.__setitem__("version", True))
        _corrupt(lambda d: d.__setitem__("save_id", SAVE_ID.upper()))
        _corrupt(lambda d: d.__setitem__("origin", "bogus"))
        _corrupt(lambda d: d.__setitem__("last_time", True))
        _corrupt(lambda d: d.__setitem__("next_attempt", 0))
        _corrupt(lambda d: d["stages"]["5260131"].__setitem__("point", 1))
        _corrupt(lambda d: d["stages"].__setitem__("05260131", {"stage_id": 5260131, "pass_time": 1, "point": 0}))
        _corrupt(lambda d: d.__setitem__("claimed_points", [32380102, 32380101]))
        _corrupt(lambda d: d.__setitem__("mechanic_tasks", [40103017, 40103017]))
        _corrupt(lambda d: d["recent_report"]["identity"].__setitem__("attempt", d["pending"]["attempt"]))
        _corrupt(lambda d: d["recent_report"].__setitem__("score", 123))
        _corrupt(lambda d: d.__setitem__("extra", 1))

        fresh_rev0_bad = h09_osiris.init(SAVE_ID, 1, fresh=True)
        fresh_rev0_bad["claimed_points"] = [32380101]
        with self.assertRaises(ValueError):
            h09_osiris.validate(fresh_rev0_bad)

        # Cold JSON roundtrip + strict input immutability across all APIs.
        roundtripped = json.loads(json.dumps(s_max_bid))
        self.assertEqual(h09_osiris.validate(roundtripped), s_max_bid)

        prov_in = {
            "pass_stages": [{"stage_id": 5260131, "pass_time": 100, "point": 0}],
            "pass_chapters": [],
        }
        pt_in = {"activity_id": ACTIVITY_ID, "point": 1, "reward_list": [32380101]}
        prov_snap = copy.deepcopy(prov_in)
        pt_snap = copy.deepcopy(pt_in)
        cap_st = h09_osiris.init(SAVE_ID, 10, provider=prov_in, point_provider=pt_in)
        self.assertEqual(prov_in, prov_snap)
        self.assertEqual(pt_in, pt_snap)

        cap_snap = copy.deepcopy(cap_st)
        req_in = {
            "real_stage_id": 5260132,
            "activity_id": ACTIVITY_ID,
            "bid": 200,
            "hero_refs": copy.deepcopy(DEFAULT_TRIAL_TEAM),
        }
        req_snap = copy.deepcopy(req_in)
        owned_in = [1020]
        owned_snap = list(owned_in)
        h09_osiris.entry(cap_st, 5260132, ACTIVITY_ID, req_in["hero_refs"], owned_heroes=owned_in)
        cap_begun = h09_osiris.begin(cap_st, req_in, 11, owned_heroes=owned_in)
        self.assertEqual(cap_st, cap_snap)
        self.assertEqual(req_in, req_snap)
        self.assertEqual(owned_in, owned_snap)

        begun_snap = copy.deepcopy(cap_begun)
        ident_in = copy.deepcopy(cap_begun["pending"])
        ident_snap = copy.deepcopy(ident_in)
        rep_in = {"outcome": 1, "elapsed_ms": 5000, "stat_ids": [99], "stat_values": [1]}
        rep_snap = copy.deepcopy(rep_in)
        cap_won, _ = h09_osiris.settle(cap_begun, ident_in, rep_in, 12)
        self.assertEqual(cap_begun, begun_snap)
        self.assertEqual(ident_in, ident_snap)
        self.assertEqual(rep_in, rep_snap)

        won_snap = copy.deepcopy(cap_won)
        ids_in = [32380102]
        rcp_in = [32380101]
        _ = h09_osiris.claim_points(cap_won, ids_in, 13, receipt_points=rcp_in)
        self.assertEqual(cap_won, won_snap)
        self.assertEqual(ids_in, [32380102])
        self.assertEqual(rcp_in, [32380101])


if __name__ == "__main__":
    unittest.main()
