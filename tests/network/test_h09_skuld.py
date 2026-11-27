"""Unit tests for the pure Skuld current-state reducer (v5_server/business/h09_skuld.py)."""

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

from v5_server.business import h09_skuld
from v5_server.business import h09_skuld_data


REPO_ROOT = Path(__file__).resolve().parents[2]
SKULD_MODULE_PATH = REPO_ROOT / "v5_server" / "business" / "h09_skuld.py"

SAVE_ID = "12345678-1234-4123-8123-123456789abc"
UINT32_MAX = h09_skuld.UINT32_MAX
UINT64_MAX = h09_skuld.UINT64_MAX
INT32_MAX = h09_skuld.INT32_MAX
ACTIVITY_ID = h09_skuld.ACTIVITY_ID


class _ForbidImpureReplay:
    """Context manager blocking wall clock, RNG, SQLite, and file open during reducer calls."""

    def __enter__(self) -> "_ForbidImpureReplay":
        def _blocked(name: str):
            def _raiser(*args, **kwargs):
                raise AssertionError(f"forbidden impure runtime call during reducer execution: {name}")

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


class SkuldReducerTests(unittest.TestCase):
    def test_rules_document_binding_and_static_purity(self) -> None:
        self.assertEqual(h09_skuld.DATA_SHA, h09_skuld_data.DATA_SHA256)
        self.assertEqual(h09_skuld.DATA_SHA256, h09_skuld_data.DATA_SHA256)
        self.assertEqual(h09_skuld.RULES_DOCUMENT["data_sha256"], h09_skuld_data.DATA_SHA256)
        self.assertEqual(h09_skuld.RULES_DOCUMENT["contract_sha256"], h09_skuld_data.CONTRACT_SHA256)
        self.assertEqual(
            h09_skuld.RULES_DOCUMENT["point_rewards_sha256"],
            h09_skuld_data.POINT_REWARDS_SHA256,
        )
        self.assertEqual(
            h09_skuld.RULES_DOCUMENT["source_pins_sha256"],
            h09_skuld_data.SOURCE_PINS_SHA256,
        )

        expected_canonical = json.dumps(
            h09_skuld.RULES_DOCUMENT,
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        )
        expected_sha = hashlib.sha256(expected_canonical.encode("utf-8")).hexdigest()
        self.assertEqual(h09_skuld.RULES_CANONICAL_JSON, expected_canonical)
        self.assertEqual(h09_skuld.RULES_SHA256, expected_sha)

        source = SKULD_MODULE_PATH.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(SKULD_MODULE_PATH))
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
            "shutil",
        }
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    imported.add(node.module.split(".")[0])
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                self.assertNotIn(node.func.id, {"open", "eval", "exec", "print"})
        self.assertTrue(imported.isdisjoint(forbidden_modules), msg=f"forbidden imports: {imported & forbidden_modules}")

    def test_full_natural_36_node_route_and_all_point_claims(self) -> None:
        with _ForbidImpureReplay():
            state = h09_skuld.init(SAVE_ID, 1000, fresh=True)
            self.assertEqual(state["origin"], "fresh")
            self.assertEqual(h09_skuld.archive_ids(state), [42010101])
            self.assertEqual(
                h09_skuld.render(state, 0),
                {
                    "activity_id": ACTIVITY_ID,
                    "client_opt": [],
                    "mission_list": [],
                    "reward_list": [],
                    "point": 0,
                },
            )

            all_nodes = h09_skuld_data.CONTRACT["nodes"]
            self.assertEqual(len(all_nodes), 36)

            now = 1000
            bid = 5000
            total_point_76 = 0
            story_cleared = 0
            normal_cleared = 0
            puzzle_cleared = 0
            cleared_in_order: list[int] = []
            unlocked_archives_seen: set[int] = set(h09_skuld.archive_ids(state))

            remaining = {int(k): row for k, row in all_nodes.items()}
            while remaining:
                ready = sorted(
                    (
                        nid
                        for nid, row in remaining.items()
                        if all(str(pre_id) in state["missions"] for pre_id in row["pre_id"])
                    ),
                    key=lambda nid: (remaining[nid]["section"], nid),
                )
                self.assertTrue(ready, msg=f"stalled progression with remaining={sorted(remaining)}")
                node_id = ready[0]
                row = remaining.pop(node_id)
                now += 10

                expected_rewards = [
                    {"id": int(iid), "num": int(num)} for iid, num in row["rewards"]
                ]
                expected_item76 = sum(int(num) for iid, num in row["rewards"] if int(iid) == 76)

                if row["type"] == 1:
                    param = int(row["param"])
                    tag = int(h09_skuld_data.CONTRACT["battles"][str(param)]["tag"])
                    is_story = tag == 2
                    if is_story:
                        story_cleared += 1
                        dest = param
                        hero_ids: list[int] = []
                    else:
                        normal_cleared += 1
                        dest = node_id
                        hero_ids = [
                            int(pair[1])
                            for pair in h09_skuld_data.NATIVE_BATTLES[param]["hero_list"]
                            if int(pair[0]) != 0
                        ]

                    resolved = h09_skuld.entry(state, dest, ACTIVITY_ID, story=is_story)
                    self.assertEqual(resolved, node_id)

                    bid += 1
                    req = {
                        "dest": dest,
                        "activity_id": ACTIVITY_ID,
                        "story": is_story,
                        "bid": bid,
                        "hero_ids": list(hero_ids),
                    }
                    state_before_begin = copy.deepcopy(state)
                    state = h09_skuld.begin(state, req, now)
                    self.assertIsNotNone(state["pending"])
                    self.assertEqual(state["pending"]["node_id"], node_id)
                    self.assertEqual(state["pending"]["real_stage_id"], param)
                    self.assertEqual(state["pending"]["story"], is_story)
                    self.assertEqual(state["pending"]["hero_ids"], hero_ids)
                    self.assertEqual(state["revision"], state_before_begin["revision"] + 1)

                    now += 5
                    identity = copy.deepcopy(state["pending"])
                    state, effects = h09_skuld.settle(
                        state,
                        identity,
                        {"outcome": 1, "elapsed_ms": 1500 + node_id},
                        now,
                    )
                    self.assertEqual(effects["action"], "settle")
                    self.assertIs(effects["changed"], True)
                    self.assertEqual(effects["rewards"], expected_rewards)
                    self.assertEqual(effects["first_receipts"], [node_id])
                    self.assertEqual(effects["point_receipts"], [])
                    self.assertEqual(effects["response"], {})
                    self.assertIsNone(state["pending"])
                    self.assertEqual(state["recent_report"]["outcome"], 1)
                    self.assertEqual(state["recent_report"]["first_reward_status"], "granted")
                    self.assertEqual(state["recent_report"]["items"], expected_rewards)
                else:
                    puzzle_cleared += 1
                    state, effects = h09_skuld.complete_puzzle(state, node_id, now)
                    self.assertEqual(effects["action"], "complete_puzzle")
                    self.assertIs(effects["changed"], True)
                    self.assertEqual(effects["rewards"], expected_rewards)
                    self.assertEqual(effects["first_receipts"], [node_id])
                    self.assertEqual(effects["point_receipts"], [])
                    self.assertEqual(
                        effects["response"],
                        {"result": 0, "reward_list": expected_rewards},
                    )

                self.assertEqual(state["missions"][str(node_id)], 1)
                total_point_76 += expected_item76
                cleared_in_order.append(node_id)

                for aid in effects["new_archives"]:
                    self.assertNotIn(aid, unlocked_archives_seen)
                    unlocked_archives_seen.add(aid)

            self.assertEqual(story_cleared, 14)
            self.assertEqual(normal_cleared, 3)
            self.assertEqual(puzzle_cleared, 19)
            self.assertEqual(len(cleared_in_order), 36)
            self.assertEqual(total_point_76, 100)
            self.assertEqual(
                unlocked_archives_seen,
                {int(aid) for aid in h09_skuld_data.CONTRACT["archives"]},
            )
            self.assertEqual(
                h09_skuld.archive_ids(state),
                sorted(int(aid) for aid in h09_skuld_data.CONTRACT["archives"]),
            )
            self.assertEqual(state["next_attempt"], 18)

            # Replaying already cleared story, normal, and puzzle nodes increments times without minting.
            now += 10
            bid += 1
            story_node = sorted(h09_skuld.STORY_NODE_IDS)[0]
            story_param = h09_skuld_data.CONTRACT["nodes"][str(story_node)]["param"]
            state = h09_skuld.begin(
                state,
                {"dest": story_param, "activity_id": 0, "story": True, "bid": bid, "hero_ids": []},
                now,
            )
            state, story_replay_fx = h09_skuld.settle(
                state, copy.deepcopy(state["pending"]), {"outcome": 1, "elapsed_ms": 900}, now + 1
            )
            self.assertEqual(state["missions"][str(story_node)], 2)
            self.assertEqual(story_replay_fx["rewards"], [])
            self.assertEqual(story_replay_fx["first_receipts"], [])
            self.assertEqual(state["recent_report"]["first_reward_status"], "none")

            now += 10
            bid += 1
            state = h09_skuld.begin(
                state,
                {"dest": 1002, "activity_id": ACTIVITY_ID, "story": False, "bid": bid, "hero_ids": [220]},
                now,
            )
            state, combat_replay_fx = h09_skuld.settle(
                state, copy.deepcopy(state["pending"]), {"outcome": 1, "elapsed_ms": 2200}, now + 1
            )
            self.assertEqual(state["missions"]["1002"], 2)
            self.assertEqual(combat_replay_fx["rewards"], [])
            self.assertEqual(combat_replay_fx["first_receipts"], [])

            puzzle_node = sorted(h09_skuld.PUZZLE_NODE_IDS)[0]
            state, puzzle_replay_fx = h09_skuld.complete_puzzle(state, puzzle_node, now + 5)
            self.assertEqual(state["missions"][str(puzzle_node)], 2)
            self.assertEqual(puzzle_replay_fx["rewards"], [])
            self.assertEqual(puzzle_replay_fx["first_receipts"], [])
            self.assertEqual(puzzle_replay_fx["response"], {"result": 0, "reward_list": []})

            # Mark setting and point claims across the full 10..100 scale without deducting point.
            state, mark_fx = h09_skuld.set_mark(state, 10, now + 6)
            self.assertIs(mark_fx["changed"], True)
            self.assertEqual(mark_fx["response"], {"result": 0})

            state, pt_fx_1 = h09_skuld.claim_points(
                state, [32120102, 32120101], now + 7, total_point_76
            )
            self.assertEqual(pt_fx_1["action"], "claim_points")
            self.assertEqual(pt_fx_1["point_receipts"], [32120102, 32120101])
            self.assertEqual(state["claimed_points"], [32120101, 32120102])
            expected_batch1 = _aggregate_expected_point_rewards([32120101, 32120102])
            self.assertEqual(pt_fx_1["rewards"], expected_batch1)
            self.assertEqual(pt_fx_1["response"], {"result": 0, "reward_list": expected_batch1})

            remaining_pt_ids = list(range(32120103, 32120111))
            state, pt_fx_2 = h09_skuld.claim_points(
                state, remaining_pt_ids, now + 8, total_point_76
            )
            self.assertEqual(pt_fx_2["point_receipts"], remaining_pt_ids)
            self.assertEqual(
                state["claimed_points"], sorted(h09_skuld_data.POINT_REWARDS.keys())
            )
            expected_batch2 = _aggregate_expected_point_rewards(remaining_pt_ids)
            self.assertEqual(pt_fx_2["rewards"], expected_batch2)

            rendered = h09_skuld.render(state, total_point_76)
            self.assertEqual(rendered["activity_id"], ACTIVITY_ID)
            self.assertEqual(rendered["client_opt"], [10])
            self.assertEqual(len(rendered["mission_list"]), 36)
            self.assertEqual(rendered["reward_list"], sorted(h09_skuld_data.POINT_REWARDS.keys()))
            self.assertEqual(rendered["point"], 100)

    def test_prerequisites_cross_entry_and_hero_lineups(self) -> None:
        state = h09_skuld.init(SAVE_ID, 100, fresh=True)

        # Unmet prerequisites block battle entry and puzzle completion.
        with self.assertRaises(ValueError):
            h09_skuld.entry(state, 1002, ACTIVITY_ID, story=False)
        with self.assertRaises(ValueError):
            h09_skuld.complete_puzzle(state, 2001, 105)
        with self.assertRaises(ValueError):
            h09_skuld.begin(
                state,
                {"dest": 1002, "activity_id": ACTIVITY_ID, "story": False, "bid": 1, "hero_ids": [220]},
                105,
            )

        # Cross-entry & unreferenced battle IDs must be rejected even if prereqs exist after clearing 1001.
        s1001 = h09_skuld.begin(
            state,
            {"dest": 5240101, "activity_id": 0, "story": True, "bid": 1, "hero_ids": []},
            101,
        )
        s1001, _ = h09_skuld.settle(s1001, s1001["pending"], {"outcome": 1, "elapsed_ms": 500}, 102)

        with self.assertRaises(ValueError):
            h09_skuld.entry(s1001, 1001, ACTIVITY_ID, story=False)
        with self.assertRaises(ValueError):
            h09_skuld.entry(s1001, 5240101, ACTIVITY_ID, story=False)
        with self.assertRaises(ValueError):
            h09_skuld.entry(s1001, 1002, ACTIVITY_ID, story=True)
        with self.assertRaises(ValueError):
            h09_skuld.entry(s1001, 5240102, ACTIVITY_ID, story=True)
        for unref_id in sorted(h09_skuld_data.UNREFERENCED_NATIVE_BATTLE_IDS):
            with self.assertRaises(ValueError):
                h09_skuld.entry(s1001, unref_id, ACTIVITY_ID, story=True)
            with self.assertRaises(ValueError):
                h09_skuld.entry(s1001, unref_id, ACTIVITY_ID, story=False)

        # Invalid activity ID & bool-as-int in entry/begin.
        for bad_act in (1, 321202, -1, True):
            with self.assertRaises(ValueError):
                h09_skuld.entry(s1001, 1002, bad_act, story=False)

        # Puzzle passed to battle entry / battle passed to complete_puzzle.
        with self.assertRaises(ValueError):
            h09_skuld.entry(s1001, 2001, ACTIVITY_ID, story=False)
        with self.assertRaises(ValueError):
            h09_skuld.complete_puzzle(s1001, 1002, 103)

        # Strict hero lineup checks: story requires [], 1002 requires [220], 1026 requires [108501, 218].
        with self.assertRaises(ValueError):
            h09_skuld.begin(
                state,
                {"dest": 5240101, "activity_id": ACTIVITY_ID, "story": True, "bid": 2, "hero_ids": [220]},
                105,
            )
        for bad_heroes in ([], [218], [1085, 220], [220, 1], [True]):
            with self.assertRaises(ValueError):
                h09_skuld.begin(
                    s1001,
                    {"dest": 1002, "activity_id": ACTIVITY_ID, "story": False, "bid": 3, "hero_ids": bad_heroes},
                    105,
                )

        # Small captured fixture reaching node 1026 prereq (1025) to verify two-hero exact order [108501, 218].
        s1025 = h09_skuld.init(
            SAVE_ID,
            200,
            provider={"activity_id": ACTIVITY_ID, "mission_list": [{"id": 1025, "times": 1}]},
        )
        for bad_1026_heroes in ([218, 108501], [108501], [218], [1085, 1156]):
            with self.assertRaises(ValueError):
                h09_skuld.begin(
                    s1025,
                    {"dest": 1026, "activity_id": ACTIVITY_ID, "story": False, "bid": 9, "hero_ids": bad_1026_heroes},
                    201,
                )
        s1026_pending = h09_skuld.begin(
            s1025,
            {"dest": 1026, "activity_id": ACTIVITY_ID, "story": False, "bid": 10, "hero_ids": [108501, 218]},
            202,
        )
        self.assertEqual(s1026_pending["pending"]["hero_ids"], [108501, 218])
        self.assertEqual(s1026_pending["pending"]["real_stage_id"], 5240126)

    def test_battle_lease_orphan_replacement_loss_and_strict_identity(self) -> None:
        base = h09_skuld.init(SAVE_ID, 100, fresh=True)
        pending1 = h09_skuld.begin(
            base,
            {"dest": 5240101, "activity_id": ACTIVITY_ID, "story": True, "bid": 11, "hero_ids": []},
            101,
        )
        # Reusing active pending bid fails.
        with self.assertRaises(ValueError):
            h09_skuld.begin(
                pending1,
                {"dest": 5240101, "activity_id": ACTIVITY_ID, "story": True, "bid": 11, "hero_ids": []},
                102,
            )

        # New distinct bid replaces cold orphan pending cleanly.
        pending2 = h09_skuld.begin(
            pending1,
            {"dest": 5240101, "activity_id": ACTIVITY_ID, "story": True, "bid": 12, "hero_ids": []},
            103,
        )
        self.assertEqual(pending2["revision"], 2)
        self.assertEqual(pending2["next_attempt"], 3)
        self.assertEqual(pending2["pending"]["attempt"], 2)
        self.assertEqual(pending2["pending"]["bid"], 12)

        # Old orphan identity rejected by settle.
        with self.assertRaises(ValueError):
            h09_skuld.settle(pending2, pending1["pending"], {"outcome": 1, "elapsed_ms": 100}, 104)

        # Mutated identity field rejected by settle.
        for field, bad_val in (
            ("attempt", 1),
            ("node_id", 1002),
            ("real_stage_id", 5240102),
            ("activity_id", 0),
            ("story", False),
            ("bid", 999),
            ("hero_ids", [220]),
        ):
            tampered = copy.deepcopy(pending2["pending"])
            tampered[field] = bad_val
            with self.assertRaises(ValueError):
                h09_skuld.settle(pending2, tampered, {"outcome": 1, "elapsed_ms": 100}, 104)

        # Invalid outcome rejected.
        for bad_outcome in (0, 2, 4, True):
            with self.assertRaises(ValueError):
                h09_skuld.settle(
                    pending2, pending2["pending"], {"outcome": bad_outcome, "elapsed_ms": 100}, 104
                )

        # Outcome 3 (loss/quit) clears pending without clearing node, records recent_report.
        lost, lost_fx = h09_skuld.settle(
            pending2, pending2["pending"], {"outcome": 3, "elapsed_ms": 250}, 105
        )
        self.assertIsNone(lost["pending"])
        self.assertNotIn("1001", lost["missions"])
        self.assertEqual(lost["recent_report"]["outcome"], 3)
        self.assertEqual(lost["recent_report"]["first_reward_status"], "none")
        self.assertEqual(lost["recent_report"]["items"], [])
        self.assertEqual(lost_fx["rewards"], [])
        self.assertEqual(lost_fx["first_receipts"], [])
        self.assertEqual(lost_fx["new_archives"], [])

        # Duplicate settle after pending cleared fails.
        with self.assertRaises(ValueError):
            h09_skuld.settle(lost, pending2["pending"], {"outcome": 1, "elapsed_ms": 250}, 106)

        # Reusing recent_report bid fails; new bid wins and still mints first clear!
        with self.assertRaises(ValueError):
            h09_skuld.begin(
                lost,
                {"dest": 5240101, "activity_id": ACTIVITY_ID, "story": True, "bid": 12, "hero_ids": []},
                106,
            )
        retry = h09_skuld.begin(
            lost,
            {"dest": 5240101, "activity_id": ACTIVITY_ID, "story": True, "bid": 13, "hero_ids": []},
            106,
        )
        won, won_fx = h09_skuld.settle(retry, retry["pending"], {"outcome": 1, "elapsed_ms": 300}, 107)
        self.assertEqual(won["missions"], {"1001": 1})
        self.assertEqual(won_fx["first_receipts"], [1001])
        self.assertTrue(len(won_fx["rewards"]) > 0)

        # bid boundary values.
        for bad_bid in (0, -1, True, 1 << 52):
            with self.assertRaises(ValueError):
                h09_skuld.begin(
                    base,
                    {"dest": 5240101, "activity_id": ACTIVITY_ID, "story": True, "bid": bad_bid, "hero_ids": []},
                    108,
                )
        max_bid_state = h09_skuld.begin(
            base,
            {"dest": 5240101, "activity_id": ACTIVITY_ID, "story": True, "bid": (1 << 52) - 1, "hero_ids": []},
            108,
        )
        self.assertEqual(max_bid_state["pending"]["bid"], (1 << 52) - 1)

    def test_marks_noop_and_point_claim_edges(self) -> None:
        fresh = h09_skuld.init(SAVE_ID, 500, fresh=True)
        for bad_mark in (0, 11, -1, True, "1"):
            with self.assertRaises(ValueError):
                h09_skuld.set_mark(fresh, bad_mark, 501)

        s1, fx1 = h09_skuld.set_mark(fresh, 5, 510)
        self.assertIs(fx1["changed"], True)
        self.assertEqual(s1["marks"], [5])
        self.assertEqual(s1["revision"], 1)
        self.assertEqual(s1["last_time"], 510)

        # Duplicate mark at later timestamp is a strict no-op (revision and last_time unchanged).
        s2, fx2 = h09_skuld.set_mark(s1, 5, 999)
        self.assertIs(fx2["changed"], False)
        self.assertEqual(fx2["response"], {"result": 0})
        self.assertEqual(s2["revision"], 1)
        self.assertEqual(s2["last_time"], 510)
        self.assertEqual(s2, s1)

        # Clock rollback even on duplicate mark is rejected.
        with self.assertRaises(ValueError):
            h09_skuld.set_mark(s1, 5, 509)

        # Marks stay sorted regardless of insertion order.
        s3, _ = h09_skuld.set_mark(s2, 1, 520)
        self.assertEqual(s3["marks"], [1, 5])

        # Point claims validation & atomicity.
        for bad_point in (-1, INT32_MAX + 1, True):
            with self.assertRaises(ValueError):
                h09_skuld.render(s3, bad_point)
            with self.assertRaises(ValueError):
                h09_skuld.claim_points(s3, [32120101], 521, bad_point)
        self.assertEqual(h09_skuld.render(s3, INT32_MAX)["point"], INT32_MAX)

        with self.assertRaises(ValueError):
            h09_skuld.claim_points(s3, [], 521, 100)
        with self.assertRaises(ValueError):
            h09_skuld.claim_points(s3, [32120101, 32120101], 521, 100)
        with self.assertRaises(ValueError):
            h09_skuld.claim_points(s3, [363970101], 521, 100)
        with self.assertRaises(ValueError):
            h09_skuld.claim_points(s3, [True], 521, 100)
        with self.assertRaises(ValueError):
            h09_skuld.claim_points(s3, [32120101], 521, 9)

        # Receipt index collision on second element fails the entire batch atomically.
        with self.assertRaises(ValueError):
            h09_skuld.claim_points(s3, [32120101, 32120102], 521, 20, receipt_ids=(32120102,))
        self.assertEqual(s3["claimed_points"], [])

        s4, _ = h09_skuld.claim_points(s3, [32120101], 521, 10)
        self.assertEqual(s4["claimed_points"], [32120101])
        # Second claim proves wallet point was not deducted by first claim; already-claimed rejects batch.
        with self.assertRaises(ValueError):
            h09_skuld.claim_points(s4, [32120101, 32120102], 522, 20)
        s5, _ = h09_skuld.claim_points(s4, [32120102], 522, 20)
        self.assertEqual(s5["claimed_points"], [32120101, 32120102])

    def test_origins_captured_preservation_missing_legacy_and_receipt_snapshots(self) -> None:
        # Fresh accepts only None, {}, or empty zero-point 24051 provider.
        self.assertEqual(h09_skuld.init(SAVE_ID, 10, provider={}, fresh=True)["origin"], "fresh")
        empty_24051 = {
            "activity_id": ACTIVITY_ID,
            "client_opt": [],
            "mission_list": [],
            "reward_list": [],
            "point": 0,
        }
        self.assertEqual(h09_skuld.init(SAVE_ID, 10, provider=empty_24051, fresh=True)["origin"], "fresh")
        for non_empty in (
            {"activity_id": ACTIVITY_ID, "client_opt": [1]},
            {"activity_id": ACTIVITY_ID, "mission_list": [{"id": 1001, "times": 1}]},
            {"activity_id": ACTIVITY_ID, "reward_list": [32120101]},
            {"activity_id": ACTIVITY_ID, "point": 1},
            {"extra": 1},
        ):
            with self.assertRaises(ValueError):
                h09_skuld.init(SAVE_ID, 10, provider=non_empty, fresh=True)

        # Captured provider preserves exact times and gaps without fabricating prerequisites.
        captured = h09_skuld.init(
            SAVE_ID,
            100,
            provider={
                "activity_id": ACTIVITY_ID,
                "client_opt": [9, 2],
                "mission_list": [
                    {"id": 1001, "times": UINT32_MAX},
                    {"id": 1030, "times": 5},
                    {"id": 2001, "times": UINT32_MAX},
                ],
                "reward_list": [32120102, 32120101],
                "point": 50,
            },
        )
        self.assertEqual(captured["origin"], "captured")
        self.assertEqual(captured["marks"], [2, 9])
        self.assertEqual(captured["claimed_points"], [32120101, 32120102])
        self.assertEqual(
            captured["missions"],
            {"1001": UINT32_MAX, "1030": 5, "2001": UINT32_MAX},
        )

        # Uncaptured missing prereqs are not fabricated (1029/1025 remain missing).
        with self.assertRaises(ValueError):
            h09_skuld.entry(captured, 5240129, ACTIVITY_ID, story=True)
        with self.assertRaises(ValueError):
            h09_skuld.entry(captured, 1026, ACTIVITY_ID, story=False)

        # Replaying already-captured battle/puzzle saturates uint32 and mints nothing.
        cap_b = h09_skuld.begin(
            captured,
            {"dest": 5240101, "activity_id": ACTIVITY_ID, "story": True, "bid": 1, "hero_ids": []},
            101,
        )
        cap_settled, cap_fx = h09_skuld.settle(
            cap_b, cap_b["pending"], {"outcome": 1, "elapsed_ms": 100}, 102
        )
        self.assertEqual(cap_settled["missions"]["1001"], UINT32_MAX)
        self.assertEqual(cap_settled["recent_report"]["first_reward_status"], "inherited")
        self.assertEqual(cap_fx["rewards"], [])
        self.assertEqual(cap_fx["first_receipts"], [])

        cap_p, cap_pfx = h09_skuld.complete_puzzle(cap_settled, 2001, 103)
        self.assertEqual(cap_p["missions"]["2001"], UINT32_MAX)
        self.assertEqual(cap_pfx["rewards"], [])
        self.assertEqual(cap_pfx["first_receipts"], [])

        # Finite receipt_nodes snapshot blocks minting on uncleared node without giving fake receipts.
        cap_b2 = h09_skuld.begin(
            cap_p,
            {"dest": 1002, "activity_id": ACTIVITY_ID, "story": False, "bid": 2, "hero_ids": [220]},
            104,
        )
        cap_idx, cap_idx_fx = h09_skuld.settle(
            cap_b2, cap_b2["pending"], {"outcome": 1, "elapsed_ms": 100}, 105, receipt_nodes=(1002,)
        )
        self.assertEqual(cap_idx["missions"]["1002"], 1)
        self.assertEqual(cap_idx["recent_report"]["first_reward_status"], "indexed")
        self.assertEqual(cap_idx_fx["rewards"], [])
        self.assertEqual(cap_idx_fx["first_receipts"], [])

        # Puzzle 2002 unlocked via captured 2001, suppressed when receipt_nodes contains 2002.
        cap_p2, cap_p2_fx = h09_skuld.complete_puzzle(cap_idx, 2002, 106, receipt_nodes=(2002,))
        self.assertEqual(cap_p2["missions"]["2002"], 1)
        self.assertEqual(cap_p2_fx["rewards"], [])
        self.assertEqual(cap_p2_fx["first_receipts"], [])

        # missing_legacy records clears & marks, blocks all first-clear mints and claim_points.
        legacy = h09_skuld.init(SAVE_ID, 100, provider=None, fresh=False)
        self.assertEqual(legacy["origin"], "missing_legacy")
        leg_b = h09_skuld.begin(
            legacy,
            {"dest": 5240101, "activity_id": ACTIVITY_ID, "story": True, "bid": 1, "hero_ids": []},
            101,
        )
        leg_s, leg_fx = h09_skuld.settle(leg_b, leg_b["pending"], {"outcome": 1, "elapsed_ms": 100}, 102)
        self.assertEqual(leg_s["missions"], {"1001": 1})
        self.assertEqual(leg_s["recent_report"]["first_reward_status"], "unknown")
        self.assertEqual(leg_fx["rewards"], [])
        self.assertEqual(leg_fx["first_receipts"], [])

        leg_b2 = h09_skuld.begin(
            leg_s,
            {"dest": 1002, "activity_id": ACTIVITY_ID, "story": False, "bid": 2, "hero_ids": [220]},
            103,
        )
        leg_s2, leg_fx2 = h09_skuld.settle(leg_b2, leg_b2["pending"], {"outcome": 1, "elapsed_ms": 100}, 104)
        self.assertEqual(leg_s2["missions"], {"1001": 1, "1002": 1})
        self.assertEqual(leg_fx2["rewards"], [])
        self.assertEqual(leg_fx2["first_receipts"], [])

        leg_p, leg_pfx = h09_skuld.complete_puzzle(leg_s2, 1003, 105)
        self.assertEqual(leg_p["missions"]["1003"], 1)
        self.assertEqual(leg_pfx["rewards"], [])
        self.assertEqual(leg_pfx["first_receipts"], [])

        leg_m, leg_mfx = h09_skuld.set_mark(leg_p, 1, 106)
        self.assertIs(leg_mfx["changed"], True)
        self.assertEqual(leg_m["marks"], [1])

        with self.assertRaises(ValueError):
            h09_skuld.claim_points(leg_m, [32120101], 105, 100)

    def test_cold_roundtrip_clock_overflow_corruption_and_immutability(self) -> None:
        state = h09_skuld.init(SAVE_ID, 200, fresh=True)
        state = h09_skuld.begin(
            state,
            {"dest": 5240101, "activity_id": ACTIVITY_ID, "story": True, "bid": 1, "hero_ids": []},
            201,
        )
        # render and archive_ids never mutate state or disturb pending.
        snap = copy.deepcopy(state)
        rendered = h09_skuld.render(state, 0)
        archives = h09_skuld.archive_ids(state)
        self.assertEqual(state, snap)
        self.assertEqual(rendered["mission_list"], [])
        self.assertEqual(archives, [42010101])

        # JSON cold roundtrip preserves exact state.
        reloaded = h09_skuld.validate(json.loads(json.dumps(state)))
        self.assertEqual(reloaded, state)

        # Clock rollback & invalid now values rejected across all mutating transitions.
        for bad_now in (200, -1, UINT32_MAX + 1, False):
            with self.assertRaises(ValueError):
                h09_skuld.begin(
                    state,
                    {"dest": 5240101, "activity_id": ACTIVITY_ID, "story": True, "bid": 2, "hero_ids": []},
                    bad_now,
                )
            with self.assertRaises(ValueError):
                h09_skuld.settle(state, state["pending"], {"outcome": 1, "elapsed_ms": 1}, bad_now)
            with self.assertRaises(ValueError):
                h09_skuld.set_mark(state, 1, bad_now)

        settled, _ = h09_skuld.settle(state, state["pending"], {"outcome": 1, "elapsed_ms": 1}, 202)
        with self.assertRaises(ValueError):
            h09_skuld.complete_puzzle(settled, 2001, 201)
        with self.assertRaises(ValueError):
            h09_skuld.claim_points(settled, [32120101], 201, 100)

        # Immutability check: verify original dicts/lists untouched by transitions.
        req_input = {"dest": 5240101, "activity_id": ACTIVITY_ID, "story": True, "bid": 9, "hero_ids": []}
        req_copy = copy.deepcopy(req_input)
        settled_copy = copy.deepcopy(settled)
        after_begin = h09_skuld.begin(settled, req_input, 205)
        self.assertEqual(settled, settled_copy)
        self.assertEqual(req_input, req_copy)

        # Revision and next_attempt overflow checks.
        rev_max = copy.deepcopy(settled)
        rev_max["revision"] = UINT64_MAX
        with self.assertRaises(ValueError):
            h09_skuld.set_mark(rev_max, 1, 206)
        with self.assertRaises(ValueError):
            h09_skuld.complete_puzzle(rev_max, 2001, 206)
        with self.assertRaises(ValueError):
            h09_skuld.claim_points(rev_max, [32120101], 206, 100)

        att_max = copy.deepcopy(settled)
        att_max["next_attempt"] = UINT64_MAX
        with self.assertRaises(ValueError):
            h09_skuld.begin(
                att_max,
                {"dest": 5240101, "activity_id": ACTIVITY_ID, "story": True, "bid": 77, "hero_ids": []},
                206,
            )

        # Corrupt state & provider rejections.
        corrupt_cases = [
            lambda s: s.pop("origin"),
            lambda s: s.__setitem__("extra", 1),
            lambda s: s.__setitem__("version", 2),
            lambda s: s.__setitem__("version", True),
            lambda s: s.__setitem__("save_id", SAVE_ID.upper()),
            lambda s: s.__setitem__("save_id", "12345678-1234-1123-8123-123456789abc"),
            lambda s: s.__setitem__("next_attempt", 0),
            lambda s: s.__setitem__("revision", True),
            lambda s: s.__setitem__("last_time", UINT32_MAX + 1),
            lambda s: s.__setitem__("marks", [2, 1]),
            lambda s: s.__setitem__("marks", [1, 1]),
            lambda s: s.__setitem__("marks", [True]),
            lambda s: s.__setitem__("claimed_points", [32120102, 32120101]),
            lambda s: s.__setitem__("missions", {"01001": 1}),
            lambda s: s.__setitem__("missions", {"1001": 0}),
            lambda s: s.__setitem__("missions", {"1001": True}),
            lambda s: s.__setitem__("origin", "bogus"),
        ]
        for mutator in corrupt_cases:
            bad = copy.deepcopy(after_begin)
            mutator(bad)
            with self.assertRaises(ValueError):
                h09_skuld.validate(bad)

        bad_missing_claims = h09_skuld.init(SAVE_ID, 0)
        bad_missing_claims["claimed_points"] = [32120101]
        with self.assertRaises(ValueError):
            h09_skuld.validate(bad_missing_claims)

        # Corrupt recent_report invariants.
        bad_report_missing_node = copy.deepcopy(settled)
        bad_report_missing_node["missions"] = {}
        with self.assertRaises(ValueError):
            h09_skuld.validate(bad_report_missing_node)

        bad_report_bid_collision = copy.deepcopy(after_begin)
        bad_report_bid_collision["recent_report"]["identity"]["bid"] = after_begin["pending"]["bid"]
        with self.assertRaises(ValueError):
            h09_skuld.validate(bad_report_bid_collision)

        # Unsorted or duplicate receipt_nodes / receipt_ids rejected.
        with self.assertRaises(ValueError):
            h09_skuld.complete_puzzle(settled, 2001, 206, receipt_nodes=(2001, 1001))
        with self.assertRaises(ValueError):
            h09_skuld.complete_puzzle(settled, 2001, 206, receipt_nodes=(2001, 2001))
        with self.assertRaises(ValueError):
            h09_skuld.claim_points(settled, [32120101], 206, 100, receipt_ids=(32120102, 32120101))

        # Malformed non-fresh providers rejected.
        for bad_provider in (
            {},
            {"activity_id": 999999},
            {"activity_id": ACTIVITY_ID, "unknown_field": []},
            {"activity_id": ACTIVITY_ID, "client_opt": [1, 1]},
            {"activity_id": ACTIVITY_ID, "client_opt": [11]},
            {"activity_id": ACTIVITY_ID, "client_opt": [True]},
            {"activity_id": ACTIVITY_ID, "mission_list": [{"id": 1001, "times": 1}, {"id": 1001, "times": 2}]},
            {"activity_id": ACTIVITY_ID, "mission_list": [{"id": 1001, "times": 0}]},
            {"activity_id": ACTIVITY_ID, "mission_list": [{"id": 1001, "times": 1, "extra": 2}]},
            {"activity_id": ACTIVITY_ID, "reward_list": [32120101, 32120101]},
            {"activity_id": ACTIVITY_ID, "reward_list": [32120199]},
            {"activity_id": ACTIVITY_ID, "point": -1},
            {"activity_id": ACTIVITY_ID, "point": True},
        ):
            with self.assertRaises(ValueError):
                h09_skuld.init(SAVE_ID, 0, provider=bad_provider, fresh=False)


def _aggregate_expected_point_rewards(reward_ids: list[int]) -> list[dict[str, int]]:
    totals: dict[int, int] = {}
    for rid in reward_ids:
        for item_id, num in h09_skuld_data.POINT_REWARDS[rid]["reward_item_list"]:
            totals[int(item_id)] = totals.get(int(item_id), 0) + int(num)
    return [{"id": item_id, "num": totals[item_id]} for item_id in sorted(totals)]


if __name__ == "__main__":
    unittest.main()
