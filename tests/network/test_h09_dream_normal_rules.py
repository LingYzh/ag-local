from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import inspect
import json
import unittest

from v5_server.business import h09_dream_normal_data as data
from v5_server.business import h09_dream_normal_rules as rules

UTC8 = timezone(timedelta(hours=8))


def _ts(year: int, month: int, day: int, hour: int = 5, minute: int = 0) -> int:
    return int(datetime(year, month, day, hour, minute, 0, tzinfo=UTC8).timestamp())


PERIOD_1 = _ts(2026, 11, 12, 5, 0)  # Thursday 05:00 UTC+8
DAILY_1 = PERIOD_1
DAILY_2 = _ts(2026, 11, 13, 5, 0)  # Friday 05:00 UTC+8
DAILY_7 = _ts(2026, 11, 18, 5, 0)  # Wednesday 05:00 UTC+8
PERIOD_2 = _ts(2026, 11, 19, 5, 0)  # Next Thursday 05:00 UTC+8
PERIOD_0 = _ts(2026, 11, 5, 5, 0)  # Previous Thursday 05:00 UTC+8

ROSTERS_A = {"3": [5001, 5002], "4": [5009, 5010, 5023]}
ROSTERS_B = {"3": [5005, 5006], "4": [5024, 5025, 5026]}
OWNED_ALL = {101, 102, 103, 104, 105, 106, 201, 202, 203, 301, 302, 303}


def _group_stages(gid: int) -> list[int]:
    return list(data.GROUPS[gid]["stages"])


def _expected_drops(area_id: int, star: int) -> list[dict[str, int]]:
    return [
        {"id": d[0], "num": d[1]}
        for entry in data.AREAS[area_id]["rewards"]
        if entry["star"] == star
        for d in entry["drops"]
    ]


class DreamNormalRulesTest(unittest.TestCase):
    def test_rules_document_binding_canonical_sha256_and_module_purity(self) -> None:
        self.assertIs(type(rules.RULES_DOCUMENT), dict)
        self.assertEqual(
            rules.CONTRACT_DOCUMENT,
            "docs/refactor/dream-normal-rules-contract-20261114.md",
        )
        self.assertEqual(rules.RULES_DOCUMENT["data_sha256"], data.DATA_SHA256)
        self.assertEqual(
            set(rules.RULES_DOCUMENT.keys()),
            {
                "mode",
                "contract_document",
                "data_sha256",
                "state_schema",
                "calendar",
                "rosters_and_stage_identity",
                "team_ownership_and_locks",
                "star_evaluation_and_overwrite",
                "claims_and_reset",
                "generation",
            },
        )
        canonical_payload = json.dumps(
            rules.RULES_DOCUMENT,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        expected_sha = hashlib.sha256(canonical_payload).hexdigest()
        self.assertEqual(len(rules.RULES_SHA256), 64)
        self.assertEqual(rules.RULES_SHA256, expected_sha)

        source = inspect.getsource(rules)
        for forbidden in ("import random", "time.time", "datetime.now", "sqlite3", "open("):
            self.assertNotIn(forbidden, source)

    def test_initial_and_validate_detached_copies(self) -> None:
        rosters_snap = deepcopy(ROSTERS_A)
        rosters_arg = deepcopy(ROSTERS_A)
        state = rules.initial(PERIOD_1, DAILY_1, 3, rosters_arg)
        self.assertEqual(rosters_arg, rosters_snap)
        self.assertEqual(
            set(state.keys()),
            {
                "version",
                "period_id",
                "daily_id",
                "area_id",
                "rosters",
                "groups",
                "claimed",
                "use_times",
                "generation",
            },
        )
        self.assertEqual(state["version"], 1)
        self.assertEqual(state["period_id"], PERIOD_1)
        self.assertEqual(state["daily_id"], DAILY_1)
        self.assertEqual(state["area_id"], 3)
        self.assertEqual(state["claimed"], [])
        self.assertEqual(state["use_times"], 0)
        self.assertEqual(state["generation"], 0)
        self.assertEqual(set(state["groups"].keys()), {"5001", "5002", "5009", "5010", "5023"})

        rosters_arg["3"].append(5003)
        self.assertEqual(state["rosters"]["3"], [5001, 5002])

        detached = rules.validate(state)
        self.assertEqual(detached, state)
        detached["groups"]["5001"]["finish_stage"] = _group_stages(5001)[0]
        detached["claimed"].append(3)
        self.assertEqual(state["groups"]["5001"]["finish_stage"], 0)
        self.assertEqual(state["claimed"], [])

    def test_strict_validation_rejects_bad_types_bounds_and_tampering(self) -> None:
        base = rules.initial(PERIOD_1, DAILY_1, 3, ROSTERS_A)

        def assert_bad_state(mutator) -> None:
            bad = deepcopy(base)
            mutator(bad)
            with self.assertRaises(ValueError) as ctx:
                rules.validate(bad)
            self.assertTrue(str(ctx.exception).startswith("dream-normal-"))

        assert_bad_state(lambda s: s.update({"extra": 1}))
        assert_bad_state(lambda s: s.pop("generation"))
        assert_bad_state(lambda s: s.update({"version": 2}))
        assert_bad_state(lambda s: s.update({"version": True}))
        assert_bad_state(lambda s: s.update({"period_id": _ts(2026, 11, 13, 5, 0)}))
        assert_bad_state(lambda s: s.update({"period_id": _ts(2026, 11, 12, 4, 0)}))
        assert_bad_state(lambda s: s.update({"daily_id": PERIOD_1 + 1}))
        assert_bad_state(lambda s: s.update({"daily_id": PERIOD_2}))
        assert_bad_state(lambda s: s.update({"daily_id": PERIOD_0}))
        assert_bad_state(lambda s: s.update({"area_id": True}))
        assert_bad_state(lambda s: s.update({"area_id": 101}))
        assert_bad_state(lambda s: s.update({"use_times": True}))
        assert_bad_state(lambda s: s.update({"use_times": 0x1_0000_0000}))
        assert_bad_state(lambda s: s.update({"generation": -1}))
        assert_bad_state(lambda s: s.update({"generation": 0x1_0000_0000_0000_0000}))
        assert_bad_state(lambda s: s.update({"rosters": {3: [5001, 5002], 4: [5009, 5010, 5023]}}))
        assert_bad_state(lambda s: s["rosters"].update({"3": [5001, 5001]}))
        assert_bad_state(lambda s: s["rosters"].update({"3": [5009, 5010]}))
        assert_bad_state(lambda s: s["groups"].update({"5003": deepcopy(base["groups"]["5001"])}))
        assert_bad_state(lambda s: s["groups"]["5001"].update({"extra": 1}))
        assert_bad_state(lambda s: s["groups"]["5001"].update({"finish_stage": _group_stages(5002)[0]}))
        assert_bad_state(lambda s: s["groups"]["5001"].update({"last_heroes_cfg": [101, 101, 0]}))
        assert_bad_state(lambda s: s["groups"]["5001"].update({"last_heroes_cfg": [101, 0]}))
        assert_bad_state(lambda s: s["groups"]["5001"].update({"used_heroes": [0]}))
        assert_bad_state(lambda s: s["groups"]["5001"].update({"used_heroes": [101, 101]}))
        assert_bad_state(lambda s: s["groups"]["5001"].update({"used_heroes": list(range(1, 1026))}))
        assert_bad_state(
            lambda s: s["groups"]["5001"].update({
                "star_info": [{"star_id": 1, "now_progress": 1, "need_progress": 1, "is_achieve": 1}]
            })
        )
        assert_bad_state(
            lambda s: s["groups"]["5001"].update({
                "star_info": [{"stage_id": _group_stages(5001)[0], "star_list": [True, 1, 1]}]
            })
        )
        assert_bad_state(
            lambda s: s["groups"]["5001"].update({
                "star_info": [{"stage_id": _group_stages(5002)[0], "star_list": [1, 1, 1]}]
            })
        )
        assert_bad_state(
            lambda s: s["groups"]["5001"].update({
                "star_info": [
                    {"stage_id": _group_stages(5001)[0], "star_list": [1, 1, 1]},
                    {"stage_id": _group_stages(5001)[0], "star_list": [1, 1, 1]},
                ]
            })
        )
        assert_bad_state(lambda s: s.update({"claimed": [6, 3]}))
        assert_bad_state(lambda s: s.update({"claimed": [3, 3]}))
        assert_bad_state(lambda s: s.update({"claimed": [5]}))

        def _same_area_dup(s):
            s["groups"]["5001"]["used_heroes"] = [101]
            s["groups"]["5002"]["used_heroes"] = [101]

        assert_bad_state(_same_area_dup)

        large_ok = deepcopy(base)
        large_ok["groups"]["5001"]["used_heroes"] = list(range(1, 1025))
        self.assertEqual(len(rules.validate(large_ok)["groups"]["5001"]["used_heroes"]), 1024)

    def test_area_switch_preserves_progress_and_generation_only_bumps_on_real_change(self) -> None:
        s0 = rules.initial(PERIOD_1, DAILY_1, 3, ROSTERS_A)
        s0_snap = deepcopy(s0)

        s_same = rules.select(s0, 3)
        self.assertEqual(s0, s0_snap)
        self.assertEqual(s_same["generation"], 0)
        s_same["use_times"] = 99
        self.assertEqual(s0["use_times"], 0)

        st_5001 = _group_stages(5001)
        s1 = rules.team(s0, 5001, [101, 102, 0], OWNED_ALL)
        s2 = rules.begin(s1, st_5001[0], [101, 102], PERIOD_1, s1["generation"])
        s3 = rules.complete(s2, st_5001[0], [101, 102], PERIOD_1, s2["generation"], 1, 50000, 0)

        s4 = rules.select(s3, 4)
        self.assertEqual(s4["area_id"], 4)
        self.assertEqual(s4["generation"], 3)
        self.assertEqual(s4["groups"]["5001"]["finish_stage"], st_5001[0])

        # Hero 101 locked in Area 3 can still be played in Area 4
        st_5009 = _group_stages(5009)
        s5 = rules.begin(s4, st_5009[0], [101, 201], PERIOD_1, s4["generation"])
        s6 = rules.complete(s5, st_5009[0], [101, 201], PERIOD_1, s5["generation"], 1, 180001, 2)

        s7 = rules.select(s6, 3)
        self.assertEqual(s7["area_id"], 3)
        self.assertEqual(s7["generation"], 6)
        self.assertEqual(s7["groups"]["5001"]["finish_stage"], st_5001[0])
        self.assertEqual(s7["groups"]["5001"]["star_info"][0]["star_list"], [1, 1, 1])
        self.assertEqual(s7["groups"]["5009"]["finish_stage"], st_5009[0])
        self.assertEqual(s7["groups"]["5009"]["star_info"][0]["star_list"], [1, 0, 0])

    def test_provider_projects_only_current_area_and_shared_claims_use_times(self) -> None:
        s = rules.initial(PERIOD_1, DAILY_1, 3, ROSTERS_A)
        st_5001 = _group_stages(5001)
        b = rules.begin(s, st_5001[0], [101], PERIOD_1, s["generation"])
        s = rules.complete(b, st_5001[0], [101], PERIOD_1, b["generation"], 1, 1000, 0)
        s, _ = rules.claim(s, 3)

        prov3 = rules.provider(s)
        self.assertEqual(set(prov3.keys()), {"use_times", "boss_challenge_list", "receive_star_list", "area_id"})
        self.assertEqual(prov3["area_id"], 3)
        self.assertEqual([r["group_id"] for r in prov3["boss_challenge_list"]], [5001, 5002])
        self.assertEqual(prov3["receive_star_list"], [3])
        self.assertEqual(prov3["use_times"], 1)

        s4 = rules.select(s, 4)
        prov4 = rules.provider(s4)
        self.assertEqual(prov4["area_id"], 4)
        self.assertEqual([r["group_id"] for r in prov4["boss_challenge_list"]], [5009, 5010, 5023])
        self.assertEqual(prov4["receive_star_list"], [3])
        self.assertEqual(prov4["use_times"], 1)

        prov4["boss_challenge_list"][0]["finish_stage"] = 999
        self.assertEqual(s4["groups"]["5009"]["finish_stage"], 0)

    def test_evaluate_actual_star_boundaries_and_failure_zeroes(self) -> None:
        stage = _group_stages(5001)[0]
        bits, rows = rules.evaluate(stage, 1, 180000, 1)
        self.assertEqual(bits, [1, 1, 1])
        self.assertEqual(
            rows,
            [
                {"star_id": 1, "now_progress": 1, "need_progress": 1, "is_achieve": 1},
                {"star_id": 2, "now_progress": 1, "need_progress": 1, "is_achieve": 1},
                {"star_id": 3, "now_progress": 1, "need_progress": 1, "is_achieve": 1},
            ],
        )

        bits_slow, rows_slow = rules.evaluate(stage, 1, 180001, 1)
        self.assertEqual(bits_slow, [1, 1, 0])
        self.assertEqual(rows_slow[2], {"star_id": 3, "now_progress": 0, "need_progress": 1, "is_achieve": 0})

        bits_dead, rows_dead = rules.evaluate(stage, 1, 1000, 2)
        self.assertEqual(bits_dead, [1, 0, 1])
        self.assertEqual(rows_dead[1], {"star_id": 2, "now_progress": 0, "need_progress": 1, "is_achieve": 0})

        bits_one, _ = rules.evaluate(stage, 1, 180001, 2)
        self.assertEqual(bits_one, [1, 0, 0])

        bits_loss, rows_loss = rules.evaluate(stage, 3, 1000, 0)
        self.assertEqual(bits_loss, [0, 0, 0])
        self.assertEqual(
            rows_loss,
            [
                {"star_id": 1, "now_progress": 0, "need_progress": 1, "is_achieve": 0},
                {"star_id": 2, "now_progress": 0, "need_progress": 1, "is_achieve": 0},
                {"star_id": 3, "now_progress": 0, "need_progress": 1, "is_achieve": 0},
            ],
        )

        for bad_args in (
            (9999999, 1, 1000, 0),
            (stage, 2, 1000, 0),
            (stage, True, 1000, 0),
            (stage, 1, True, 0),
            (stage, 1, 1000, False),
            (stage, 1, -1, 0),
            (stage, 1, 1000, 0x1_0000_0000),
        ):
            with self.assertRaises(ValueError) as ctx:
                rules.evaluate(*bad_args)
            self.assertTrue(str(ctx.exception).startswith("dream-normal-"))

    def test_arbitrary_stage_order_first_direct_stage_five_and_replay_stage_one(self) -> None:
        s0 = rules.initial(PERIOD_1, DAILY_1, 3, ROSTERS_A)
        st = _group_stages(5001)

        # Enter and clear stage 5 directly on first battle (no server prerequisite gate)
        b5 = rules.begin(s0, st[4], [101, 102], PERIOD_1, s0["generation"])
        self.assertEqual(b5["generation"], 1)
        c5 = rules.complete(b5, st[4], [101, 102], PERIOD_1, b5["generation"], 1, 120000, 1)
        self.assertEqual(c5["generation"], 2)
        self.assertEqual(c5["use_times"], 1)
        self.assertEqual(c5["groups"]["5001"]["finish_stage"], st[4])
        self.assertEqual(c5["groups"]["5001"]["used_heroes"], [101, 102])
        self.assertEqual(
            c5["groups"]["5001"]["star_info"],
            [{"stage_id": st[4], "star_list": [1, 1, 1]}],
        )

        # Replay/enter stage 1 AFTER clearing stage 5; finish_stage tracks actual stage played
        b1 = rules.begin(c5, st[0], [101, 103], PERIOD_1, c5["generation"])
        c1 = rules.complete(b1, st[0], [101, 103], PERIOD_1, b1["generation"], 1, 180001, 0)
        self.assertEqual(c1["generation"], 4)
        self.assertEqual(c1["use_times"], 2)
        self.assertEqual(c1["groups"]["5001"]["finish_stage"], st[0])
        self.assertEqual(c1["groups"]["5001"]["used_heroes"], [101, 103])
        self.assertEqual(
            c1["groups"]["5001"]["star_info"],
            [
                {"stage_id": st[4], "star_list": [1, 1, 1]},
                {"stage_id": st[0], "star_list": [1, 1, 0]},
            ],
        )

    def test_replay_completed_stage_overwrites_lower_stars_without_lowering_others(self) -> None:
        s = rules.initial(PERIOD_1, DAILY_1, 3, ROSTERS_A)
        st = _group_stages(5001)

        # Clear stage 1 (3 stars: [1,1,1]) and stage 2 (2 stars: [1,1,0])
        b1 = rules.begin(s, st[0], [101, 102], PERIOD_1, s["generation"])
        s = rules.complete(b1, st[0], [101, 102], PERIOD_1, b1["generation"], 1, 10000, 0)
        b2 = rules.begin(s, st[1], [101, 102], PERIOD_1, s["generation"])
        s = rules.complete(b2, st[1], [101, 102], PERIOD_1, b2["generation"], 1, 180001, 1)
        self.assertEqual(
            s["groups"]["5001"]["star_info"],
            [
                {"stage_id": st[0], "star_list": [1, 1, 1]},
                {"stage_id": st[1], "star_list": [1, 1, 0]},
            ],
        )

        # Replay already-cleared stage 1 with slow time + 2 deaths -> overwrites stage 1 bits to [1,0,0]
        b1_re = rules.begin(s, st[0], [103], PERIOD_1, s["generation"])
        s = rules.complete(b1_re, st[0], [103], PERIOD_1, b1_re["generation"], 1, 180001, 2)
        self.assertEqual(s["use_times"], 3)
        self.assertEqual(s["groups"]["5001"]["finish_stage"], st[0])
        self.assertEqual(s["groups"]["5001"]["used_heroes"], [103])
        self.assertEqual(
            s["groups"]["5001"]["star_info"],
            [
                {"stage_id": st[0], "star_list": [1, 0, 0]},
                {"stage_id": st[1], "star_list": [1, 1, 0]},
            ],
        )
        # Total stars is now 1 + 2 = 3, so tier 3 claimable while tier 6 is NOT
        with self.assertRaises(ValueError) as ctx:
            rules.claim(s, 6)
        self.assertTrue(str(ctx.exception).startswith("dream-normal-"))

        # Failing a replay of stage 1 must NOT overwrite existing [1,0,0], lock [104], or bump use_times
        b1_fail = rules.begin(s, st[0], [104], PERIOD_1, s["generation"])
        s_after_fail = rules.complete(
            b1_fail, st[0], [104], PERIOD_1, b1_fail["generation"], 3, 5000, 0
        )
        self.assertEqual(s_after_fail["generation"], b1_fail["generation"] + 1)
        self.assertEqual(s_after_fail["use_times"], 3)
        self.assertEqual(s_after_fail["groups"]["5001"]["finish_stage"], st[0])
        self.assertEqual(s_after_fail["groups"]["5001"]["used_heroes"], [103])
        self.assertEqual(
            s_after_fail["groups"]["5001"]["star_info"],
            [
                {"stage_id": st[0], "star_list": [1, 0, 0]},
                {"stage_id": st[1], "star_list": [1, 1, 0]},
            ],
        )

    def test_complete_failure_and_non_cumulative_used_heroes_replacement(self) -> None:
        s0 = rules.initial(PERIOD_1, DAILY_1, 3, ROSTERS_A)
        st = _group_stages(5001)

        b1 = rules.begin(s0, st[0], [101, 102, 103], PERIOD_1, 0)
        c1 = rules.complete(b1, st[0], [101, 102, 103], PERIOD_1, b1["generation"], 3, 5000, 0)
        self.assertEqual(c1["generation"], 2)
        self.assertEqual(c1["use_times"], 0)
        self.assertEqual(c1["groups"]["5001"]["finish_stage"], 0)
        self.assertEqual(c1["groups"]["5001"]["used_heroes"], [])
        self.assertEqual(c1["groups"]["5001"]["star_info"], [])

        s_team_other = rules.team(c1, 5002, [101, 0, 0], OWNED_ALL)
        self.assertEqual(s_team_other["groups"]["5002"]["last_heroes_cfg"], [101, 0, 0])

        b2 = rules.begin(c1, st[0], [101, 102, 103], PERIOD_1, c1["generation"])
        c2 = rules.complete(b2, st[0], [101, 102, 103], PERIOD_1, b2["generation"], 1, 20000, 2)
        self.assertEqual(c2["used_heroes" if False else "groups"]["5001"]["used_heroes"], [101, 102, 103])

        with self.assertRaises(ValueError) as ctx:
            rules.begin(c2, _group_stages(5002)[0], [102], PERIOD_1, c2["generation"])
        self.assertTrue(str(ctx.exception).startswith("dream-normal-"))

        b3 = rules.begin(c2, st[1], [101, 201], PERIOD_1, c2["generation"])
        c3 = rules.complete(b3, st[1], [101, 201], PERIOD_1, b3["generation"], 1, 10000, 0)
        self.assertEqual(c3["groups"]["5001"]["used_heroes"], [101, 201])
        c4 = rules.team(c3, 5002, [102, 0, 0], OWNED_ALL)
        self.assertEqual(c4["groups"]["5002"]["last_heroes_cfg"], [102, 0, 0])

        with self.assertRaises(ValueError) as ctx2:
            rules.team(c3, 5002, [101, 0, 0], OWNED_ALL)
        self.assertTrue(str(ctx2.exception).startswith("dream-normal-"))

    def test_team_ownership_and_cross_group_lock_guards(self) -> None:
        s0 = rules.initial(PERIOD_1, DAILY_1, 3, ROSTERS_A)
        st_5001 = _group_stages(5001)
        b = rules.begin(s0, st_5001[0], [101], PERIOD_1, 0)
        s = rules.complete(b, st_5001[0], [101], PERIOD_1, b["generation"], 1, 1000, 0)

        for fn in (
            lambda: rules.team(s, 5009, [102, 0, 0], OWNED_ALL),  # other area group
            lambda: rules.team(s, 5003, [102, 0, 0], OWNED_ALL),  # non-roster group in area 3
            lambda: rules.team(s, 5001, [999, 0, 0], OWNED_ALL),  # unowned hero
            lambda: rules.team(s, 5001, [102, 102, 0], OWNED_ALL),  # duplicate non-zero
            lambda: rules.team(s, 5001, [102, 0, 0], {102: 1}),  # invalid owned container
            lambda: rules.team(s, 5002, [101, 0, 0], OWNED_ALL),  # locked in 5001
        ):
            with self.assertRaises(ValueError) as ctx:
                fn()
            self.assertTrue(str(ctx.exception).startswith("dream-normal-"))

        gen_before = s["generation"]
        s_ok = rules.team(s, 5001, [101, 102, 0], OWNED_ALL)
        self.assertEqual(s_ok["generation"], gen_before)
        self.assertEqual(s_ok["groups"]["5001"]["last_heroes_cfg"], [101, 102, 0])

    def test_begin_and_complete_generation_period_stage_and_lock_guards(self) -> None:
        s0 = rules.initial(PERIOD_1, DAILY_1, 3, ROSTERS_A)
        st_5001 = _group_stages(5001)
        st_5003 = _group_stages(5003)  # Area 3 group NOT in ROSTERS_A
        st_5009 = _group_stages(5009)  # Area 4 group

        for fn in (
            lambda: rules.begin(s0, st_5009[0], [101], PERIOD_1, 0),  # wrong area
            lambda: rules.begin(s0, st_5003[0], [101], PERIOD_1, 0),  # not in current roster
            lambda: rules.begin(s0, 9999999, [101], PERIOD_1, 0),  # unknown stage
            lambda: rules.begin(s0, st_5001[0], [], PERIOD_1, 0),  # 0 heroes
            lambda: rules.begin(s0, st_5001[0], [101, 102, 103, 104], PERIOD_1, 0),  # 4 heroes
            lambda: rules.begin(s0, st_5001[0], [101, 101], PERIOD_1, 0),  # dup hero
            lambda: rules.begin(s0, st_5001[0], {101}, PERIOD_1, 0),  # unordered set rejected
            lambda: rules.begin(s0, st_5001[0], [101], PERIOD_2, 0),  # wrong period
            lambda: rules.begin(s0, st_5001[0], [101], PERIOD_1, 1),  # wrong gen
            lambda: rules.begin(s0, st_5001[0], [101], PERIOD_1, True),  # bool gen
        ):
            with self.assertRaises(ValueError) as ctx:
                fn()
            self.assertTrue(str(ctx.exception).startswith("dream-normal-"))

        s1 = rules.begin(s0, st_5001[0], [101], PERIOD_1, 0)  # gen -> 1
        for bad_complete in (
            lambda: rules.complete(s1, st_5001[0], [101], PERIOD_1, 0, 1, 1000, 0),  # stale gen
            lambda: rules.complete(s1, st_5001[0], [101], PERIOD_2, 1, 1, 1000, 0),  # wrong period
            lambda: rules.complete(s1, st_5009[0], [101], PERIOD_1, 1, 1, 1000, 0),  # wrong area
            lambda: rules.complete(s1, st_5003[0], [101], PERIOD_1, 1, 1, 1000, 0),  # non-roster group
        ):
            with self.assertRaises(ValueError) as ctx:
                bad_complete()
            self.assertTrue(str(ctx.exception).startswith("dream-normal-"))

        s_switched = rules.select(s1, 4)  # gen -> 2
        s_back = rules.select(s_switched, 3)  # gen -> 3
        with self.assertRaises(ValueError) as ctx:
            rules.complete(s_back, st_5001[0], [101], PERIOD_1, 1, 1, 1000, 0)
        self.assertTrue(str(ctx.exception).startswith("dream-normal-"))

    def test_cross_area_claim_dedup_and_tier_validation(self) -> None:
        s = rules.initial(PERIOD_1, DAILY_1, 3, ROSTERS_A)
        st_5001 = _group_stages(5001)
        st_5009 = _group_stages(5009)

        b = rules.begin(s, st_5001[0], [101, 102], PERIOD_1, s["generation"])
        s = rules.complete(b, st_5001[0], [101, 102], PERIOD_1, b["generation"], 1, 1000, 0)

        for bad_star in (6, 35, 0, True, "3"):
            with self.assertRaises(ValueError) as ctx:
                rules.claim(s, bad_star)
            self.assertTrue(str(ctx.exception).startswith("dream-normal-"))

        s, drops = rules.claim(s, 3)
        self.assertEqual(drops, _expected_drops(3, 3))
        self.assertEqual(s["claimed"], [3])
        drops[0]["num"] = 999999

        s = rules.select(s, 4)
        for stage_id in st_5009[:2]:
            bx = rules.begin(s, stage_id, [101], PERIOD_1, s["generation"])
            s = rules.complete(bx, stage_id, [101], PERIOD_1, bx["generation"], 1, 1000, 0)

        with self.assertRaises(ValueError) as ctx:
            rules.claim(s, 3)  # already claimed in Area 3
        self.assertTrue(str(ctx.exception).startswith("dream-normal-"))

        with self.assertRaises(ValueError) as ctx:
            rules.claim(s, 20)  # Area-3-only tier invalid in Area 4
        self.assertTrue(str(ctx.exception).startswith("dream-normal-"))

        s, drops6 = rules.claim(s, 6)
        self.assertEqual(drops6, _expected_drops(4, 6))
        self.assertEqual(s["claimed"], [3, 6])

    def test_reset_constraints_and_stale_battle_invalidation(self) -> None:
        s = rules.initial(PERIOD_1, DAILY_1, 3, ROSTERS_A)
        st_5001 = _group_stages(5001)
        s = rules.team(s, 5001, [101, 102, 0], OWNED_ALL)
        b = rules.begin(s, st_5001[0], [101, 102], PERIOD_1, s["generation"])
        s = rules.complete(b, st_5001[0], [101, 102], PERIOD_1, b["generation"], 1, 1000, 0)

        # Wrong area group / non-roster group rejected
        for bad_gid in (5009, 5003, True):
            with self.assertRaises(ValueError) as ctx:
                rules.reset(s, bad_gid)
            self.assertTrue(str(ctx.exception).startswith("dream-normal-"))

        # In-flight begin before reset must fail to complete after reset
        b_stale = rules.begin(s, st_5001[1], [101], PERIOD_1, s["generation"])
        s_reset = rules.reset(b_stale, 5001)
        self.assertEqual(s_reset["generation"], b_stale["generation"] + 1)
        self.assertEqual(s_reset["use_times"], 1)  # not refunded
        self.assertEqual(s_reset["groups"]["5001"]["finish_stage"], 0)
        self.assertEqual(s_reset["groups"]["5001"]["used_heroes"], [])
        self.assertEqual(s_reset["groups"]["5001"]["star_info"], [])
        self.assertEqual(s_reset["groups"]["5001"]["last_heroes_cfg"], [101, 102, 0])

        with self.assertRaises(ValueError) as ctx:
            rules.complete(s_reset, st_5001[1], [101], PERIOD_1, b_stale["generation"], 1, 1000, 0)
        self.assertTrue(str(ctx.exception).startswith("dream-normal-"))

        # Once any claim exists in period (even in other area), reset is rejected
        b1 = rules.begin(s_reset, st_5001[0], [101], PERIOD_1, s_reset["generation"])
        s = rules.complete(b1, st_5001[0], [101], PERIOD_1, b1["generation"], 1, 1000, 0)
        s, _ = rules.claim(s, 3)
        with self.assertRaises(ValueError) as ctx:
            rules.reset(s, 5001)
        self.assertTrue(str(ctx.exception).startswith("dream-normal-"))

        s_area4 = rules.select(s, 4)
        with self.assertRaises(ValueError) as ctx:
            rules.reset(s_area4, 5009)
        self.assertTrue(str(ctx.exception).startswith("dream-normal-"))

    def test_advance_daily_weekly_and_clock_rollback(self) -> None:
        s0 = rules.initial(PERIOD_1, DAILY_1, 3, ROSTERS_A)
        st = _group_stages(5001)
        b = rules.begin(s0, st[0], [101], PERIOD_1, s0["generation"])
        s = rules.complete(b, st[0], [101], PERIOD_1, b["generation"], 1, 1000, 0)
        s, _ = rules.claim(s, 3)
        s_snap = deepcopy(s)

        s_day2 = rules.advance(s, PERIOD_1, DAILY_2)
        self.assertEqual(s, s_snap)
        self.assertEqual(s_day2["daily_id"], DAILY_2)
        self.assertEqual(s_day2["period_id"], PERIOD_1)
        self.assertEqual(s_day2["use_times"], 0)
        self.assertEqual(s_day2["claimed"], [3])
        self.assertEqual(s_day2["groups"]["5001"]["finish_stage"], st[0])
        self.assertEqual(s_day2["generation"], s["generation"])

        b2 = rules.begin(s_day2, st[1], [102], PERIOD_1, s_day2["generation"])
        s_day2_prog = rules.complete(b2, st[1], [102], PERIOD_1, b2["generation"], 1, 1000, 0)
        self.assertEqual(rules.advance(s_day2_prog, PERIOD_1, DAILY_2), s_day2_prog)
        self.assertEqual(rules.advance(s_day2_prog, PERIOD_1, DAILY_1), s_day2_prog)
        self.assertEqual(rules.advance(s_day2_prog, PERIOD_0, PERIOD_0), s_day2_prog)

        with self.assertRaises(ValueError) as ctx:
            rules.advance(s_day2_prog, PERIOD_2, PERIOD_2)
        self.assertTrue(str(ctx.exception).startswith("dream-normal-"))

        rosters_b_snap = deepcopy(ROSTERS_B)
        s_week2 = rules.advance(s_day2_prog, PERIOD_2, PERIOD_2, rosters_b_snap)
        self.assertEqual(rosters_b_snap, ROSTERS_B)
        self.assertEqual(s_week2["period_id"], PERIOD_2)
        self.assertEqual(s_week2["daily_id"], PERIOD_2)
        self.assertEqual(s_week2["area_id"], 3)
        self.assertEqual(s_week2["rosters"], ROSTERS_B)
        self.assertEqual(set(s_week2["groups"].keys()), {"5005", "5006", "5024", "5025", "5026"})
        self.assertEqual(s_week2["claimed"], [])
        self.assertEqual(s_week2["use_times"], 0)
        self.assertEqual(s_week2["generation"], s_day2_prog["generation"] + 1)

    def test_adopt_preserves_progress_without_synthesizing_stars_and_rejects_bad_providers(self) -> None:
        st_5003 = _group_stages(5003)
        st_5004 = _group_stages(5004)
        valid_provider = {
            "area_id": 3,
            "use_times": 4,
            "receive_star_list": [35, 3],
            "boss_challenge_list": [
                {
                    "group_id": 5003,
                    "finish_stage": st_5003[1],
                    "used_heroes": [101, 102],
                    "last_heroes_cfg": [101, 102, 0],
                    "star_info": [{"stage_id": st_5003[0], "star_list": [1, 0, 1]}],
                    "unlock_timestamp": 123456,
                },
                {
                    "group_id": 5004,
                    "finish_stage": st_5004[0],
                    "used_heroes": [201],
                    "last_heroes_cfg": [],
                    "star_info": [],
                    "unlock_timestamp": 0,
                },
            ],
        }
        prov_snap = deepcopy(valid_provider)
        adopted = rules.adopt(valid_provider, PERIOD_1, DAILY_7, ROSTERS_A)
        self.assertEqual(valid_provider, prov_snap)
        self.assertEqual(adopted["rosters"], {"3": [5003, 5004], "4": [5009, 5010, 5023]})
        self.assertEqual(adopted["claimed"], [3, 35])
        self.assertEqual(adopted["use_times"], 4)
        self.assertEqual(
            adopted["groups"]["5003"]["star_info"],
            [{"stage_id": st_5003[0], "star_list": [1, 0, 1]}],
        )
        self.assertEqual(adopted["groups"]["5004"]["star_info"], [])
        self.assertEqual(adopted["groups"]["5004"]["last_heroes_cfg"], [0, 0, 0])

        empty_provider = {
            "area_id": 4,
            "boss_challenge_list": [],
            "receive_star_list": [],
        }
        adopted_empty = rules.adopt(empty_provider, PERIOD_1, DAILY_1, ROSTERS_A)
        self.assertEqual(adopted_empty["rosters"], ROSTERS_A)
        self.assertEqual(adopted_empty["use_times"], 0)

        p1 = deepcopy(valid_provider)
        p1["boss_challenge_list"][0]["group_id"] = 9999
        p2 = deepcopy(valid_provider)
        p2["boss_challenge_list"][0]["group_id"] = 5009
        p2["boss_challenge_list"][0]["finish_stage"] = _group_stages(5009)[0]
        p2["boss_challenge_list"][0]["star_info"] = []
        p3 = deepcopy(valid_provider)
        p3["boss_challenge_list"][0]["star_info"] = [
            {"star_id": 1, "now_progress": 1, "need_progress": 1, "is_achieve": 1}
        ]
        p4 = deepcopy(valid_provider)
        p4["boss_challenge_list"] = [p4["boss_challenge_list"][0]]
        p5 = deepcopy(valid_provider)
        p5["boss_challenge_list"][1]["used_heroes"] = [101]
        p6 = deepcopy(valid_provider)
        p6["unexpected"] = 1
        p7 = deepcopy(valid_provider)
        p7["receive_star_list"] = [99]

        for bad in (p1, p2, p3, p4, p5, p6, p7):
            with self.assertRaises(ValueError) as ctx:
                rules.adopt(bad, PERIOD_1, DAILY_1, ROSTERS_A)
            self.assertTrue(str(ctx.exception).startswith("dream-normal-"))

    def test_all_functions_leave_inputs_untouched(self) -> None:
        s0 = rules.initial(PERIOD_1, DAILY_1, 3, ROSTERS_A)
        st = _group_stages(5001)
        owned_list = [101, 102, 103]
        cfg_list = [101, 102, 0]
        hero_list = [101, 102]

        s0_copy = deepcopy(s0)
        owned_copy = list(owned_list)
        cfg_copy = list(cfg_list)
        hero_copy = list(hero_list)

        _ = rules.provider(s0)
        self.assertEqual(s0, s0_copy)

        s1 = rules.team(s0, 5001, cfg_list, owned_list)
        self.assertEqual((s0, cfg_list, owned_list), (s0_copy, cfg_copy, owned_copy))

        s1_copy = deepcopy(s1)
        s2 = rules.begin(s1, st[0], hero_list, PERIOD_1, s1["generation"])
        self.assertEqual((s1, hero_list), (s1_copy, hero_copy))

        s2_copy = deepcopy(s2)
        s3 = rules.complete(s2, st[0], hero_list, PERIOD_1, s2["generation"], 1, 1000, 0)
        self.assertEqual((s2, hero_list), (s2_copy, hero_copy))

        s3_copy = deepcopy(s3)
        s4 = rules.select(s3, 4)
        self.assertEqual(s3, s3_copy)

        s4_copy = deepcopy(s4)
        s5, _ = rules.claim(s3, 3)
        self.assertEqual(s3, s3_copy)

        _ = rules.reset(s3, 5001)
        self.assertEqual(s3, s3_copy)
        self.assertEqual(s4, s4_copy)
        _ = s5


if __name__ == "__main__":
    unittest.main()
