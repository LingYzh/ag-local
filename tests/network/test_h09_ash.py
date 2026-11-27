"""Pure unit tests for v5_server.business.h09_ash."""

from __future__ import annotations

import ast
import copy
import hashlib
import inspect
import json
import random
import sqlite3
import time
import unittest
from contextlib import contextmanager
from unittest import mock

from v5_server.business import h09_ash, h09_ash_data

SAVE_ID = "12345678-1234-4234-8234-123456789abc"
ACTIVITY_ID = h09_ash.ACTIVITY_ID
HERO_REF_ID = h09_ash.HERO_REF_ID
UINT32_MAX = h09_ash.UINT32_MAX
UINT64_MAX = h09_ash.UINT64_MAX

NORMAL_SEQUENCE: tuple[int, ...] = (
    404101,
    404102,
    404103,
    404104,
    404201,
    404202,
    404203,
    404204,
    404301,
    404302,
    404303,
    404304,
)


def _real_stage_id(logical_id: int) -> int:
    cfg = h09_ash_data.get_stage(logical_id)
    assert cfg is not None
    return int(cfg["stage_id"])


def _request(
    logical_id: int,
    bid: int,
    *,
    opts: list[dict] | None = None,
    hero_ids: list[int] | None = None,
    activity_id: int = ACTIVITY_ID,
) -> dict:
    return {
        "real_stage_id": _real_stage_id(logical_id),
        "activity_id": activity_id,
        "opts": [] if opts is None else opts,
        "bid": bid,
        "hero_ids": [HERO_REF_ID] if hero_ids is None else hero_ids,
    }


def _report(
    *,
    outcome: int = 1,
    elapsed_ms: int = 1500,
    enemy_dead_num: int | None = 0,
) -> dict:
    return {
        "outcome": outcome,
        "elapsed_ms": elapsed_ms,
        "enemy_dead_num": enemy_dead_num,
    }


@contextmanager
def _forbid_impure_replay():
    def _boom(*_args, **_kwargs):
        raise AssertionError("impure runtime call forbidden inside h09_ash")

    with (
        mock.patch.object(time, "time", _boom),
        mock.patch.object(time, "monotonic", _boom),
        mock.patch.object(random, "random", _boom),
        mock.patch.object(random, "randint", _boom),
        mock.patch.object(sqlite3, "connect", _boom),
        mock.patch("builtins.open", _boom),
    ):
        yield


class H09AshPureReducerTests(unittest.TestCase):
    def test_rules_document_and_source_purity(self) -> None:
        self.assertEqual(
            h09_ash.RULES_DOCUMENT["data_sha256"], h09_ash_data.DATA_SHA256
        )
        expected_sha = hashlib.sha256(
            json.dumps(
                h09_ash.RULES_DOCUMENT,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=True,
            ).encode("utf-8")
        ).hexdigest()
        self.assertEqual(h09_ash.RULES_SHA256, expected_sha)
        self.assertEqual(
            h09_ash.RULES_DOCUMENT["stages"]["normal_first_film_total"], 100
        )

        source = inspect.getsource(h09_ash)
        tree = ast.parse(source)
        imported_modules: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported_modules.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported_modules.add(node.module.split(".")[0])

        forbidden_modules = {
            "time",
            "datetime",
            "random",
            "secrets",
            "sqlite3",
            "os",
            "pathlib",
            "io",
            "urllib",
            "socket",
        }
        self.assertTrue(imported_modules.isdisjoint(forbidden_modules))
        for forbidden_token in ("ash_contract.json", "open(", ".execute("):
            self.assertNotIn(forbidden_token, source)

    def test_natural_12_normal_then_flower_and_notices(self) -> None:
        with _forbid_impure_replay():
            now = 1_700_000_000
            film = 0
            bid = 1000
            receipt_stages: list[int] = []
            state = h09_ash.initial(SAVE_ID, now, fresh=True)

            self.assertEqual(state["origin"], "fresh")
            self.assertEqual(state["revision"], 0)
            self.assertEqual(state["next_attempt"], 1)
            self.assertEqual(h09_ash.render(state), {"pass_stages": []})
            self.assertEqual(h09_ash.render_notices(state), {"momotalk_list": []})

            # Cannot unlock stage 2 or flower at the beginning.
            with self.assertRaisesRegex(ValueError, "^ash-stage-locked$"):
                h09_ash.entry(state, _real_stage_id(404102), ACTIVITY_ID, [], film)
            with self.assertRaisesRegex(ValueError, "^ash-stage-locked$"):
                h09_ash.entry(state, _real_stage_id(404401), ACTIVITY_ID, [], film)

            # Loss on stage 1 clears pending and writes recent_report, does NOT clear or grant film.
            bid += 1
            now += 5
            req_loss = _request(404101, bid)
            state_loss_pending = h09_ash.begin(state, req_loss, now, film)
            loss_identity = copy.deepcopy(state_loss_pending["pending"])
            now += 5
            state, effects_loss = h09_ash.settle(
                state_loss_pending,
                loss_identity,
                _report(outcome=3, elapsed_ms=2200, enemy_dead_num=None),
                now,
                film,
                receipt_stages=tuple(receipt_stages),
            )
            self.assertEqual(effects_loss["rewards"], [])
            self.assertEqual(effects_loss["first_receipts"], [])
            self.assertEqual(effects_loss["notifications"], [])
            self.assertEqual(effects_loss["film_after"], 0)
            self.assertEqual(state["stages"], {})
            self.assertEqual(state["recent_report"]["outcome"], 3)
            self.assertEqual(state["recent_report"]["first_reward_status"], "none")
            with self.assertRaisesRegex(ValueError, "^ash-stage-locked$"):
                h09_ash.entry(state, _real_stage_id(404102), ACTIVITY_ID, [], film)

            notice1_confirmed = False
            notice2_confirmed = False
            expected_film_gains: list[int] = []

            for logical_id in NORMAL_SEQUENCE:
                cfg = h09_ash_data.get_stage(logical_id)
                assert cfg is not None
                bid += 1
                now += 10
                chosen_opts = (
                    [{"key": 1, "value": [404101]}]
                    if film >= 5
                    else [{"key": 1, "value": []}]
                )
                req = _request(logical_id, bid, opts=chosen_opts)
                self.assertEqual(
                    h09_ash.entry(
                        state, req["real_stage_id"], ACTIVITY_ID, chosen_opts, film
                    ),
                    logical_id,
                )
                state = h09_ash.begin(state, req, now, film)
                identity = copy.deepcopy(state["pending"])
                now += 10
                state, effects = h09_ash.settle(
                    state,
                    identity,
                    _report(outcome=1, elapsed_ms=3000, enemy_dead_num=12),
                    now,
                    film,
                    receipt_stages=tuple(sorted(receipt_stages)),
                )
                gain = int(cfg["film"])
                expected_film_gains.append(gain)
                self.assertEqual(effects["rewards"], [{"id": 79, "num": gain}])
                self.assertEqual(effects["first_receipts"], [logical_id])
                self.assertEqual(
                    effects["notifications"],
                    [
                        (
                            68183,
                            "p68_pb.sc_68183",
                            {"pass_stage": {"stage_id": logical_id, "point": 0}},
                        )
                    ],
                )
                self.assertEqual(effects["film_after"], film + gain)
                self.assertEqual(state["stages"][str(logical_id)], {"point": 0})
                self.assertEqual(
                    state["recent_report"]["first_reward_status"], "granted"
                )
                self.assertEqual(state["recent_report"]["point"], 0)
                self.assertEqual(state["recent_report"]["best_point"], 0)

                # Trusted wallet owner advances film by effects["film_after"].
                film = effects["film_after"]
                receipt_stages.append(logical_id)

                if not notice1_confirmed and film >= 30:
                    now += 1
                    state, n_fx = h09_ash.read_notice(state, 92910201, now, film)
                    self.assertEqual(n_fx["rewards"], [])
                    self.assertEqual(n_fx["film_after"], film)
                    self.assertEqual(state["notices"], [92910201])
                    notice1_confirmed = True

                if not notice2_confirmed and film >= 60:
                    now += 1
                    state, n_fx = h09_ash.read_notice(state, 92910301, now, film)
                    self.assertEqual(n_fx["rewards"], [])
                    self.assertEqual(n_fx["film_after"], film)
                    self.assertEqual(state["notices"], [92910201, 92910301])
                    notice2_confirmed = True

            self.assertEqual(sum(expected_film_gains), 100)
            self.assertEqual(film, 100)
            self.assertEqual(len(state["stages"]), 12)
            self.assertEqual(
                h09_ash.render(state),
                {
                    "pass_stages": [
                        {"stage_id": lid, "point": 0} for lid in sorted(NORMAL_SEQUENCE)
                    ]
                },
            )
            self.assertEqual(
                h09_ash.render_notices(state),
                {"momotalk_list": [92910201, 92910301]},
            )

            # Repeat clear on normal stage emits zero 68183 and zero film.
            bid += 1
            now += 10
            state = h09_ash.begin(
                state,
                _request(404101, bid, opts=[{"key": 1, "value": [404102]}]),
                now,
                film,
            )
            repeat_identity = copy.deepcopy(state["pending"])
            now += 10
            state, repeat_fx = h09_ash.settle(
                state,
                repeat_identity,
                _report(outcome=1, elapsed_ms=1000, enemy_dead_num=5),
                now,
                film,
                receipt_stages=tuple(sorted(receipt_stages)),
            )
            self.assertEqual(repeat_fx["rewards"], [])
            self.assertEqual(repeat_fx["first_receipts"], [])
            self.assertEqual(repeat_fx["notifications"], [])
            self.assertEqual(repeat_fx["film_after"], 100)
            self.assertEqual(state["recent_report"]["first_reward_status"], "indexed")

            # Repeat clear when receipt_stages=() on fresh run gives status 'none'.
            bid += 1
            now += 10
            state = h09_ash.begin(state, _request(404102, bid), now, film)
            repeat_no_rec_id = copy.deepcopy(state["pending"])
            now += 10
            state, repeat_no_rec_fx = h09_ash.settle(
                state,
                repeat_no_rec_id,
                _report(outcome=1, elapsed_ms=1000),
                now,
                film,
            )
            self.assertEqual(repeat_no_rec_fx["rewards"], [])
            self.assertEqual(repeat_no_rec_fx["notifications"], [])
            self.assertEqual(
                state["recent_report"]["first_reward_status"], "none"
            )

            # Flower stage: score 2000 (win), then 4000 (loss/quit), then 1500 (lower score), then None -> 0.
            flower_runs = [
                (1, 20, 2000, 2000),
                (3, 40, 4000, 4000),
                (1, 15, 1500, 4000),
                (3, None, 0, 4000),
            ]
            for outcome, kills, expected_cur, expected_best in flower_runs:
                bid += 1
                now += 10
                state = h09_ash.begin(
                    state,
                    _request(
                        404401, bid, opts=[{"key": 1, "value": [404102]}]
                    ),
                    now,
                    film,
                )
                f_id = copy.deepcopy(state["pending"])
                now += 10
                state, f_fx = h09_ash.settle(
                    state,
                    f_id,
                    _report(outcome=outcome, elapsed_ms=9999, enemy_dead_num=kills),
                    now,
                    film,
                    receipt_stages=tuple(sorted(receipt_stages)),
                )
                self.assertEqual(f_fx["rewards"], [])
                self.assertEqual(f_fx["first_receipts"], [])
                self.assertEqual(f_fx["film_after"], 100)
                self.assertEqual(
                    f_fx["notifications"],
                    [
                        (
                            68183,
                            "p68_pb.sc_68183",
                            {"pass_stage": {"stage_id": 404401, "point": expected_cur}},
                        )
                    ],
                )
                self.assertEqual(state["stages"]["404401"], {"point": expected_best})
                self.assertEqual(state["recent_report"]["point"], expected_cur)
                self.assertEqual(state["recent_report"]["best_point"], expected_best)
                self.assertEqual(state["recent_report"]["film_granted"], 0)
                self.assertEqual(state["recent_report"]["first_reward_status"], "none")

            rendered = h09_ash.render(state)
            self.assertEqual(len(rendered["pass_stages"]), 13)
            self.assertEqual(
                rendered["pass_stages"][-1], {"stage_id": 404401, "point": 4000}
            )

    def test_flower_requires_all_12_normal_even_if_last_normal_captured(self) -> None:
        # Captured save missing 404101 even though 404304 is present cannot enter flower.
        partial_provider = {
            "pass_stages": [{"stage_id": lid, "point": 8000} for lid in NORMAL_SEQUENCE[1:]]
        }
        state = h09_ash.initial(SAVE_ID, 100, provider=partial_provider)
        with self.assertRaisesRegex(
            ValueError, "^ash-flower-requires-all-normal-stages$"
        ):
            h09_ash.entry(state, _real_stage_id(404401), ACTIVITY_ID, [], 0)

    def test_flower_huge_kills_capped_at_uint32_max(self) -> None:
        all_normal = {
            "pass_stages": [{"stage_id": lid, "point": 0} for lid in NORMAL_SEQUENCE]
        }
        state = h09_ash.initial(SAVE_ID, 100, provider=all_normal)
        state = h09_ash.begin(state, _request(404401, 500), 101, 0)
        identity = copy.deepcopy(state["pending"])
        state, fx = h09_ash.settle(
            state,
            identity,
            _report(outcome=1, elapsed_ms=100, enemy_dead_num=100_000_000),
            102,
            0,
        )
        self.assertEqual(state["stages"]["404401"]["point"], UINT32_MAX)
        self.assertEqual(fx["notifications"][0][2]["pass_stage"]["point"], UINT32_MAX)

    def test_skill_gates_and_invalid_entry_inputs(self) -> None:
        state = h09_ash.initial(SAVE_ID, 100, fresh=True)
        real1 = _real_stage_id(404101)

        self.assertEqual(h09_ash.entry(state, real1, ACTIVITY_ID, [], 0), 404101)
        self.assertEqual(
            h09_ash.entry(state, real1, ACTIVITY_ID, [{"key": 1, "value": []}], 0),
            404101,
        )

        # Skill thresholds: 404101 >= 5, 404102 >= 60.
        with self.assertRaisesRegex(ValueError, "^ash-insufficient-film-for-skill$"):
            h09_ash.entry(
                state, real1, ACTIVITY_ID, [{"key": 1, "value": [404101]}], 4
            )
        self.assertEqual(
            h09_ash.entry(
                state, real1, ACTIVITY_ID, [{"key": 1, "value": [404101]}], 5
            ),
            404101,
        )
        with self.assertRaisesRegex(ValueError, "^ash-insufficient-film-for-skill$"):
            h09_ash.entry(
                state, real1, ACTIVITY_ID, [{"key": 1, "value": [404102]}], 59
            )
        self.assertEqual(
            h09_ash.entry(
                state, real1, ACTIVITY_ID, [{"key": 1, "value": [404102]}], 60
            ),
            404101,
        )

        bad_opts_cases = [
            None,
            {},
            [{"key": 2, "value": []}],
            [{"key": 1, "value": []}, {"key": 1, "value": []}],
            [{"key": 1, "value": [404101, 404102]}],
            [{"key": 1, "value": [999999]}],
            [{"key": 1, "value": [True]}],
            [{"key": True, "value": []}],
            [{"key": 1, "value": [], "extra": 1}],
        ]
        for bad_opts in bad_opts_cases:
            with self.subTest(bad_opts=bad_opts):
                with self.assertRaisesRegex(ValueError, "^ash-"):
                    h09_ash.entry(state, real1, ACTIVITY_ID, bad_opts, 100)  # type: ignore[arg-type]

        # Unknown real stage / logical stage passed as real stage / bad activity / hero_ids / bid.
        for bad_real in (404101, 9999999, True, "5280301"):
            with self.subTest(bad_real=bad_real):
                with self.assertRaisesRegex(ValueError, "^ash-"):
                    h09_ash.entry(state, bad_real, ACTIVITY_ID, [], 0)  # type: ignore[arg-type]

        with self.assertRaisesRegex(ValueError, "^ash-invalid-activity-id$"):
            h09_ash.entry(state, real1, 3639702, [], 0)

        for bad_req in (
            _request(404101, 1, hero_ids=[]),
            _request(404101, 1, hero_ids=[6142]),
            _request(404101, 1, hero_ids=[614201, 614201]),
            _request(404101, 1, hero_ids=[True]),
            _request(404101, 0),
            _request(404101, -5),
            _request(404101, 1 << 52),
            _request(404101, True),  # type: ignore[arg-type]
            {**_request(404101, 1), "extra": 1},
            {"real_stage_id": real1, "activity_id": ACTIVITY_ID, "opts": [], "bid": 1},
        ):
            with self.subTest(bad_req=bad_req):
                with self.assertRaisesRegex(ValueError, "^ash-"):
                    h09_ash.begin(state, bad_req, 100, 0)

    def test_pending_replacement_cold_purity_and_anti_replay(self) -> None:
        state0 = h09_ash.initial(SAVE_ID, 100, fresh=True)
        state1 = h09_ash.begin(state0, _request(404101, bid=7001), 101, 0)
        old_identity = copy.deepcopy(state1["pending"])
        assert old_identity is not None

        # Cold render / render_notices do NOT clear pending or advance counters.
        snap = copy.deepcopy(state1)
        self.assertEqual(h09_ash.render(state1), {"pass_stages": []})
        self.assertEqual(h09_ash.render_notices(state1), {"momotalk_list": []})
        self.assertEqual(state1, snap)

        # Cannot reuse current pending bid.
        with self.assertRaisesRegex(ValueError, "^ash-bid-reuses-pending$"):
            h09_ash.begin(state1, _request(404101, bid=7001), 102, 0)

        # Explicit new begin replaces old pending cleanly.
        state2 = h09_ash.begin(state1, _request(404101, bid=7002), 103, 0)
        self.assertEqual(state2["pending"]["attempt"], 2)
        self.assertEqual(state2["pending"]["bid"], 7002)
        self.assertEqual(state2["next_attempt"], 3)
        self.assertEqual(state2["revision"], 2)

        # Old identity cannot settle replaced pending.
        with self.assertRaisesRegex(ValueError, "^ash-identity-mismatch$"):
            h09_ash.settle(state2, old_identity, _report(outcome=1), 104, 0)

        # Bool spoof in identity / report rejected despite True == 1 in Python.
        new_identity = copy.deepcopy(state2["pending"])
        spoof_identity = {**new_identity, "attempt": True}
        with self.assertRaisesRegex(ValueError, "^ash-invalid-identity-attempt$"):
            h09_ash.settle(state2, spoof_identity, _report(outcome=1), 104, 0)
        with self.assertRaisesRegex(ValueError, "^ash-invalid-report-outcome$"):
            h09_ash.settle(
                state2,
                new_identity,
                {"outcome": True, "elapsed_ms": 100, "enemy_dead_num": None},
                104,
                0,
            )

        # Settle current pending succeeds.
        state3, fx = h09_ash.settle(
            state2, new_identity, _report(outcome=1), 104, 0
        )
        self.assertIsNone(state3["pending"])
        self.assertEqual(fx["film_after"], 5)

        # No shadow replay after settle (pending is None).
        with self.assertRaisesRegex(ValueError, "^ash-no-pending-battle$"):
            h09_ash.settle(state3, new_identity, _report(outcome=1), 105, 5)

        # Cannot reuse recent_report bid on next begin.
        with self.assertRaisesRegex(ValueError, "^ash-bid-reuses-recent-report$"):
            h09_ash.begin(state3, _request(404102, bid=7002), 106, 5)

    def test_receipt_before_record_captured_and_missing_legacy(self) -> None:
        # 1) Receipt exists even though stage record is absent -> no double mint, status='indexed'.
        fresh_state = h09_ash.initial(SAVE_ID, 100, fresh=True)
        pending_fresh = h09_ash.begin(fresh_state, _request(404101, 10), 101, 10)
        settled_idx, fx_idx = h09_ash.settle(
            pending_fresh,
            copy.deepcopy(pending_fresh["pending"]),
            _report(outcome=1),
            102,
            10,
            receipt_stages=(404101,),
        )
        self.assertEqual(fx_idx["rewards"], [])
        self.assertEqual(fx_idx["first_receipts"], [])
        self.assertEqual(fx_idx["film_after"], 10)
        self.assertEqual(len(fx_idx["notifications"]), 1)
        self.assertEqual(settled_idx["stages"]["404101"], {"point": 0})
        self.assertEqual(settled_idx["recent_report"]["first_reward_status"], "indexed")

        # Invalid receipt_stages rejected.
        for bad_receipts in (
            {404101},
            [404102, 404101],
            [404101, 404101],
            [999999],
            [True],
            list(range(14)),
        ):
            with self.subTest(bad_receipts=bad_receipts):
                with self.assertRaisesRegex(ValueError, "^ash-"):
                    h09_ash.settle(
                        pending_fresh,
                        copy.deepcopy(pending_fresh["pending"]),
                        _report(outcome=1),
                        102,
                        10,
                        receipt_stages=bad_receipts,  # type: ignore[arg-type]
                    )

        # 2) Captured provider preserves normal (point sanitized to 0), flower max, and notices.
        captured = h09_ash.initial(
            SAVE_ID,
            200,
            provider={
                "pass_stages": [
                    {"stage_id": 404101, "point": 8000},
                    {"stage_id": 404401, "point": 3200},
                ]
            },
            notices={"momotalk_list": [92910301, 92910201]},
        )
        self.assertEqual(captured["origin"], "captured")
        self.assertEqual(captured["stages"]["404101"], {"point": 0})
        self.assertEqual(captured["stages"]["404401"], {"point": 3200})
        self.assertEqual(captured["notices"], [92910201, 92910301])
        self.assertEqual(
            h09_ash.render(captured),
            {
                "pass_stages": [
                    {"stage_id": 404101, "point": 0},
                    {"stage_id": 404401, "point": 3200},
                ]
            },
        )
        self.assertEqual(
            h09_ash.render_notices(captured),
            {"momotalk_list": [92910201, 92910301]},
        )

        # Re-clearing inherited captured stage 404101 does NOT re-mint film.
        cap_p1 = h09_ash.begin(captured, _request(404101, 20), 201, 50)
        cap_s1, cap_fx1 = h09_ash.settle(
            cap_p1, copy.deepcopy(cap_p1["pending"]), _report(outcome=1), 202, 50
        )
        self.assertEqual(cap_fx1["rewards"], [])
        self.assertEqual(cap_fx1["first_receipts"], [])
        self.assertEqual(cap_fx1["notifications"], [])
        self.assertEqual(cap_s1["recent_report"]["first_reward_status"], "inherited")

        # Clearing uncaptured stage 404102 DOES mint film.
        cap_p2 = h09_ash.begin(cap_s1, _request(404102, 21), 203, 50)
        cap_s2, cap_fx2 = h09_ash.settle(
            cap_p2, copy.deepcopy(cap_p2["pending"]), _report(outcome=1), 204, 50
        )
        self.assertEqual(cap_fx2["rewards"], [{"id": 79, "num": 5}])
        self.assertEqual(cap_fx2["first_receipts"], [404102])
        self.assertEqual(cap_fx2["film_after"], 55)
        self.assertEqual(cap_s2["recent_report"]["first_reward_status"], "granted")

        # 3) missing_legacy records clear, emits 68183, mints nothing, marks 'unknown'.
        legacy = h09_ash.initial(SAVE_ID, 300, provider=None, fresh=False)
        self.assertEqual(legacy["origin"], "missing_legacy")
        leg_p = h09_ash.begin(legacy, _request(404101, 30), 301, 0)
        leg_s, leg_fx = h09_ash.settle(
            leg_p, copy.deepcopy(leg_p["pending"]), _report(outcome=1), 302, 0
        )
        self.assertEqual(leg_fx["rewards"], [])
        self.assertEqual(leg_fx["first_receipts"], [])
        self.assertEqual(leg_fx["film_after"], 0)
        self.assertEqual(len(leg_fx["notifications"]), 1)
        self.assertEqual(leg_s["stages"]["404101"], {"point": 0})
        self.assertEqual(leg_s["recent_report"]["first_reward_status"], "unknown")

    def test_initial_admission_strictness(self) -> None:
        # fresh=True allows empty provider / empty notices only.
        s1 = h09_ash.initial(
            SAVE_ID,
            0,
            provider={"pass_stages": []},
            fresh=True,
            notices={"momotalk_list": []},
        )
        self.assertEqual(s1["origin"], "fresh")
        s2 = h09_ash.initial(SAVE_ID, 0, provider={}, fresh=True, notices={})
        self.assertEqual(s2["origin"], "fresh")

        with self.assertRaisesRegex(ValueError, "^ash-fresh-requires-empty-provider$"):
            h09_ash.initial(
                SAVE_ID,
                0,
                provider={"pass_stages": [{"stage_id": 404101, "point": 0}]},
                fresh=True,
            )
        with self.assertRaisesRegex(ValueError, "^ash-fresh-requires-empty-notices$"):
            h09_ash.initial(
                SAVE_ID,
                0,
                fresh=True,
                notices={"momotalk_list": [92910201]},
            )

        # Reject bad UUID4 variants / cases.
        for bad_uuid in (
            SAVE_ID.upper(),
            "12345678123442348234123456789abc",
            "12345678-1234-1234-8234-123456789abc",  # v1
            "12345678-1234-4234-0234-123456789abc",  # non-RFC4122 variant
            123,
        ):
            with self.subTest(bad_uuid=bad_uuid):
                with self.assertRaisesRegex(ValueError, "^ash-invalid-save-id$"):
                    h09_ash.initial(bad_uuid, 0, fresh=True)  # type: ignore[arg-type]

        # Reject malformed provider / notices.
        for bad_provider in (
            {"pass_stages": [], "extra": 1},
            {"pass_stages": [{"stage_id": 404101, "point": 0, "extra": 1}]},
            {"pass_stages": [{"stage_id": 404101, "point": 0}, {"stage_id": 404101, "point": 0}]},
            {"pass_stages": [{"stage_id": 999999, "point": 0}]},
            {"pass_stages": [{"stage_id": True, "point": 0}]},
        ):
            with self.subTest(bad_provider=bad_provider):
                with self.assertRaisesRegex(ValueError, "^ash-"):
                    h09_ash.initial(SAVE_ID, 0, provider=bad_provider)

        for bad_notices in (
            {"momotalk_list": [], "extra": 1},
            {"momotalk_list": [92910201, 92910201]},
            {"momotalk_list": [99999999]},
            {"momotalk_list": [True]},
        ):
            with self.subTest(bad_notices=bad_notices):
                with self.assertRaisesRegex(ValueError, "^ash-"):
                    h09_ash.initial(SAVE_ID, 0, notices=bad_notices)

    def test_rollback_overflow_immutability_and_validate(self) -> None:
        base = h09_ash.initial(SAVE_ID, 500, fresh=True)
        base_req = _request(404101, 1)
        base_copy = copy.deepcopy(base)
        req_copy = copy.deepcopy(base_req)

        # Time rollback rejected without input mutation.
        with self.assertRaisesRegex(ValueError, "^ash-time-rollback$"):
            h09_ash.begin(base, base_req, 499, 0)
        self.assertEqual(base, base_copy)
        self.assertEqual(base_req, req_copy)

        pending_state = h09_ash.begin(base, base_req, 500, 0)
        pending_copy = copy.deepcopy(pending_state)
        id_copy = copy.deepcopy(pending_state["pending"])
        rep_copy = _report(outcome=1)

        with self.assertRaisesRegex(ValueError, "^ash-time-rollback$"):
            h09_ash.settle(pending_state, id_copy, rep_copy, 499, 0)
        self.assertEqual(pending_state, pending_copy)
        self.assertEqual(id_copy, pending_state["pending"])

        # film_after overflow rejected without input mutation.
        with self.assertRaisesRegex(ValueError, "^ash-film-overflow$"):
            h09_ash.settle(pending_state, id_copy, rep_copy, 501, UINT32_MAX)
        self.assertEqual(pending_state, pending_copy)

        # revision and next_attempt overflow checks.
        rev_max = copy.deepcopy(base)
        rev_max["revision"] = UINT64_MAX
        with self.assertRaisesRegex(ValueError, "^ash-revision-overflow$"):
            h09_ash.begin(rev_max, base_req, 501, 0)
        with self.assertRaisesRegex(ValueError, "^ash-revision-overflow$"):
            h09_ash.read_notice(rev_max, 92910201, 501, 30)

        att_max = copy.deepcopy(base)
        att_max["next_attempt"] = UINT64_MAX
        with self.assertRaisesRegex(ValueError, "^ash-next-attempt-overflow$"):
            h09_ash.begin(att_max, base_req, 501, 0)

        pend_rev_max = copy.deepcopy(pending_state)
        pend_rev_max["revision"] = UINT64_MAX
        with self.assertRaisesRegex(ValueError, "^ash-revision-overflow$"):
            h09_ash.settle(pend_rev_max, id_copy, rep_copy, 501, 0)

        # Detached copy invariant.
        detached = h09_ash.validate(pending_state)
        detached["stages"]["404101"] = {"point": 0}
        detached["pending"]["bid"] = 999
        self.assertEqual(pending_state, pending_copy)

        # Validate rejects corrupt / extra / unknown / normal-nonzero-point state.
        valid_recent_win = {
            "attempt": 1,
            "bid": 1,
            "logical_stage_id": 404101,
            "real_stage_id": _real_stage_id(404101),
            "outcome": 1,
            "point": 0,
            "best_point": 0,
            "film_granted": 5,
            "first_reward_status": "granted",
        }
        cleared_404101 = {**base, "revision": 2, "next_attempt": 2, "stages": {"404101": {"point": 0}}, "recent_report": valid_recent_win}
        self.assertEqual(h09_ash.validate(cleared_404101), cleared_404101)

        corrupt_cases = [
            {**base, "extra": 1},
            {k: v for k, v in base.items() if k != "origin"},
            {**base, "version": 2},
            {**base, "version": True},
            {**base, "last_time": UINT32_MAX + 1},
            {**base, "next_attempt": 0},
            {**base, "origin": "invalid"},
            {**base, "stages": {"404101": {"point": 8000}}},
            {**base, "stages": {"0404101": {"point": 0}}},
            {**base, "stages": {"999999": {"point": 0}}},
            {**base, "notices": [92910301, 92910201]},
            {**base, "notices": [92910201, 92910201]},
            {**base, "notices": [True]},
            # Pending with attempt >= next_attempt or bad hero/opts.
            {**base, "pending": {**pending_state["pending"], "attempt": 1}},
            {**pending_state, "pending": {**pending_state["pending"], "hero_ids": [6142]}},
            # Recent report invariants.
            {**cleared_404101, "stages": {}},
            {**cleared_404101, "recent_report": {**valid_recent_win, "attempt": 2}},
            {**cleared_404101, "pending": {**pending_state["pending"], "attempt": 2, "bid": 1}, "next_attempt": 3},
            {**cleared_404101, "recent_report": {**valid_recent_win, "first_reward_status": "inherited"}},
            {**cleared_404101, "recent_report": {**valid_recent_win, "first_reward_status": "unknown"}},
            {**cleared_404101, "recent_report": {**valid_recent_win, "film_granted": 10}},
            # Flower recent_report must match stages['404401']['point'].
            {
                **base,
                "next_attempt": 2,
                "stages": {"404401": {"point": 2000}},
                "recent_report": {
                    "attempt": 1,
                    "bid": 2,
                    "logical_stage_id": 404401,
                    "real_stage_id": _real_stage_id(404401),
                    "outcome": 1,
                    "point": 1500,
                    "best_point": 1500,
                    "film_granted": 0,
                    "first_reward_status": "none",
                },
            },
        ]
        for bad_state in corrupt_cases:
            with self.subTest(bad_state=bad_state):
                with self.assertRaisesRegex(ValueError, "^ash-"):
                    h09_ash.validate(bad_state)

        # render() always emits logical stage_ids sorted ascending regardless of dict order.
        unsorted_stages = h09_ash.validate(
            {
                **base,
                "stages": {
                    "404401": {"point": 1200},
                    "404102": {"point": 0},
                    "404101": {"point": 0},
                },
            }
        )
        self.assertEqual(
            h09_ash.render(unsorted_stages),
            {
                "pass_stages": [
                    {"stage_id": 404101, "point": 0},
                    {"stage_id": 404102, "point": 0},
                    {"stage_id": 404401, "point": 1200},
                ]
            },
        )

    def test_read_notice_threshold_and_readonly_repeat(self) -> None:
        state = h09_ash.initial(SAVE_ID, 1000, fresh=True)
        with self.assertRaisesRegex(
            ValueError, "^ash-insufficient-film-for-notice$"
        ):
            h09_ash.read_notice(state, 92910201, 1001, 29)
        with self.assertRaisesRegex(
            ValueError, "^ash-insufficient-film-for-notice$"
        ):
            h09_ash.read_notice(state, 92910301, 1001, 59)
        with self.assertRaisesRegex(ValueError, "^ash-unknown-notice-id$"):
            h09_ash.read_notice(state, 92910401, 1001, 100)
        with self.assertRaisesRegex(ValueError, "^ash-invalid-notice-id$"):
            h09_ash.read_notice(state, True, 1001, 100)  # type: ignore[arg-type]

        # Confirm second notice first to verify sorted ordering.
        state1, fx1 = h09_ash.read_notice(state, 92910301, 1010, 60)
        self.assertEqual(state1["notices"], [92910301])
        self.assertEqual(state1["revision"], 1)
        self.assertEqual(state1["last_time"], 1010)
        self.assertEqual(fx1["film_after"], 60)

        # Confirm first notice next -> notices remain sorted.
        state2, fx2 = h09_ash.read_notice(state1, 92910201, 1020, 60)
        self.assertEqual(state2["notices"], [92910201, 92910301])
        self.assertEqual(state2["revision"], 2)
        self.assertEqual(state2["last_time"], 1020)

        # Repeat read is strictly read-only: does NOT bump revision or last_time.
        state3, fx3 = h09_ash.read_notice(state2, 92910201, 2000, 60)
        self.assertEqual(state3, state2)
        self.assertIsNot(state3, state2)
        self.assertEqual(fx3, {"rewards": [], "first_receipts": [], "notifications": [], "film_after": 60})

        # Rollback and invalid scalar types rejected without mutation.
        state2_copy = copy.deepcopy(state2)
        with self.assertRaisesRegex(ValueError, "^ash-time-rollback$"):
            h09_ash.read_notice(state2, 92910201, 1019, 60)
        with self.assertRaisesRegex(ValueError, "^ash-invalid-now$"):
            h09_ash.read_notice(state2, 92910201, True, 60)  # type: ignore[arg-type]
        with self.assertRaisesRegex(ValueError, "^ash-invalid-film$"):
            h09_ash.read_notice(state2, 92910201, 1020, True)  # type: ignore[arg-type]
        self.assertEqual(state2, state2_copy)

        with self.assertRaisesRegex(ValueError, "^ash-invalid-fresh-flag$"):
            h09_ash.initial(SAVE_ID, 0, fresh=1)  # type: ignore[arg-type]
        with self.assertRaisesRegex(ValueError, "^ash-invalid-now$"):
            h09_ash.initial(SAVE_ID, True, fresh=True)  # type: ignore[arg-type]

        p_state = h09_ash.begin(h09_ash.initial(SAVE_ID, 100, fresh=True), _request(404101, 1), 100, 0)
        p_id = copy.deepcopy(p_state["pending"])
        for bad_report in (
            {"outcome": 2, "elapsed_ms": 100, "enemy_dead_num": None},
            {"outcome": 1, "elapsed_ms": -1, "enemy_dead_num": None},
            {"outcome": 1, "elapsed_ms": True, "enemy_dead_num": None},
            {"outcome": 1, "elapsed_ms": 100, "enemy_dead_num": True},
            {"outcome": 1, "elapsed_ms": 100, "enemy_dead_num": 0, "extra": 1},
            {"outcome": 1, "elapsed_ms": 100},
        ):
            with self.subTest(bad_report=bad_report):
                with self.assertRaisesRegex(ValueError, "^ash-"):
                    h09_ash.settle(p_state, p_id, bad_report, 101, 0)


if __name__ == "__main__":
    unittest.main()
