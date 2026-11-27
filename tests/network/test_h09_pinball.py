"""Unit and wire-codec tests for offline Hella Pinball pure engine."""
from __future__ import annotations

import ast
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h06_session
from v5_server.business import h09_pinball as pinball
from v5_server.business import h09_pinball_rules as rules
from v5_server.network.codec import Codec


SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"


def _all_normal_win_provider(*, challenge_score: int = 0) -> dict:
    cleared = list(rules.NORMAL_STAGES)
    skills = sorted(rules.STAGE_IMPLIED_SKILLS[sid] for sid in cleared)
    return {
        "hai_la_level": rules.MAX_LEVEL,
        "stage_list": cleared,
        "skills": skills,
        "select_active_skills": [40603, 40604],
        "challenge_score": challenge_score,
    }


def _play_to_boss_clear(now_start: int = 1_790_000_000) -> tuple[dict, int]:
    state = pinball.fresh_state(now=now_start, fresh=True)
    ts = now_start
    for stage_id in (40601, 40602, 40603, 40604):
        ts += 10
        intent = pinball.prepare_intent(
            state,
            pinball.ACTION_FINISH,
            {"stage_id": stage_id, "score": 0, "harm": 2500},
            ts,
        )
        state, _ = pinball.apply_intent(state, intent)
    ts += 10
    boss_intent = pinball.prepare_intent(
        state,
        pinball.ACTION_BOSS_FINISH,
        {"stage_id": 40605, "barrier_id": 5300105, "from_battle": True},
        ts,
    )
    state, _ = pinball.apply_intent(state, boss_intent)
    return state, ts


def _play_all_normal(now_start: int = 1_790_000_000) -> tuple[dict, int]:
    state, ts = _play_to_boss_clear(now_start)
    for stage_id in (40606, 40607, 40608, 40609, 40610, 40611, 40612):
        ts += 10
        intent = pinball.prepare_intent(
            state,
            pinball.ACTION_FINISH,
            {"stage_id": stage_id, "score": 0, "harm": 3000},
            ts,
        )
        state, _ = pinball.apply_intent(state, intent)
    return state, ts


class H09PinballTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.codec = Codec(SCHEMA_PATH.read_bytes(), h06_session.SCHEMA_SHA256)

    def _roundtrip_packet(self, schema_name: str, payload: dict) -> dict:
        encoded = self.codec.encode(schema_name, payload)
        decoded = self.codec.decode(schema_name, encoded)
        # Proto3/proto2 wire encoding omits empty repeated fields on decode
        expected = {k: v for k, v in payload.items() if v != []}
        self.assertEqual(decoded, expected)
        self.assertEqual(self.codec.encode(schema_name, decoded), encoded)
        return payload

    def test_static_ruleset_completeness_and_no_runtime_qa_reads(self):
        self.assertEqual(rules.SCHEMA_SHA256, h06_session.SCHEMA_SHA256)
        self.assertEqual(len(rules.STAGES), 13)
        self.assertEqual(rules.NORMAL_STAGES, tuple(range(40601, 40613)))
        self.assertEqual(rules.BOSS_STAGES, (40605,))
        self.assertEqual(rules.CHALLENGE_STAGES, (40650,))
        self.assertEqual(len(rules.SKILLS), 28)
        self.assertEqual(rules.ACTIVE_SKILL_IDS, (40603, 40604, 40605, 40606))
        self.assertEqual(rules.PASSIVE_SKILL_IDS, tuple(range(40607, 40616)))
        self.assertEqual(rules.BATTLES[5300105]["type"], 603)
        self.assertEqual(len(rules.TASKS), 39)
        self.assertEqual(
            {row["condition"] for row in rules.TASKS.values()},
            {392001, 392002, 392003, 392004},
        )
        self.assertEqual(len(rules.RULES_SHA256), 64)

        for rel in ("v5_server/business/h09_pinball_rules.py", "v5_server/business/h09_pinball.py"):
            source = (ROOT / rel).read_text(encoding="utf-8")
            tree = ast.parse(source)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertFalse(alias.name.startswith("qa"))
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertFalse(node.module.startswith("qa"))
                elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                    self.assertNotIn(node.func.id, ("open", "exec", "eval"))

    def test_full_13_stage_progression_and_307_321_codec_roundtrip(self):
        state = pinball.fresh_state(now=1_790_000_000, fresh=True)
        self._roundtrip_packet("p89_pb.sc_89401", pinball.render(state))
        self.assertEqual(
            pinball.render(state),
            {
                "hai_la_level": 1,
                "stage_list": [],
                "skills": [],
                "select_active_skills": [],
                "challenge_score": 0,
            },
        )

        # Normal stages 40601..40604
        ts = 1_790_000_000
        existing_tasks: dict[int, dict] = {}
        for index, stage_id in enumerate((40601, 40602, 40603, 40604), start=1):
            ts += 5
            cs_body = {"stage_id": stage_id, "score": 9999, "harm": 2500}
            decoded_req = self._roundtrip_packet("p89_pb.cs_89402", cs_body)
            intent = pinball.prepare_intent(state, pinball.ACTION_FINISH, decoded_req, ts)
            state, effects = pinball.apply_intent(state, intent, existing_tasks=existing_tasks)
            existing_tasks = effects["projected_tasks"]
            self.assertEqual(state["hai_la_level"], index + 1)
            self.assertEqual(state["challenge_score"], 0)
            self.assertEqual(state["challenge_points"], 0)
            self.assertEqual(state["story_harm"], index * 2500)
            self._roundtrip_packet("p89_pb.sc_89403", effects["ack"]["body"])
            self._roundtrip_packet("p89_pb.sc_89401", effects["provider_89401"])
            self._roundtrip_packet("p28_pb.sc_28007", effects["task_notification_28007"])

        # Before 40605 boss battle settles, 89402 cannot touch 40605 and 40606 is blocked
        self.assertEqual(pinball.battle_entry_stage(state, 5300105), (40605, dict(rules.BATTLES[5300105])))
        boss_intent = pinball.prepare_intent(
            state,
            pinball.ACTION_BOSS_FINISH,
            {"stage_id": 40605, "barrier_id": 5300105, "from_battle": True, "score": 500, "harm": 700},
            ts + 5,
        )
        state, boss_fx = pinball.apply_intent(state, boss_intent, existing_tasks=existing_tasks)
        existing_tasks = boss_fx["projected_tasks"]
        self.assertIsNone(boss_fx["ack"])
        self.assertEqual(boss_fx["stage_cleared"], 40605)
        self.assertEqual(boss_fx["unlocked_skill"], 40604)
        self.assertEqual(state["hai_la_level"], 6)
        self.assertEqual(state["story_harm"], 10000)
        self.assertEqual(state["challenge_points"], 0)
        self._roundtrip_packet("p89_pb.sc_89401", boss_fx["provider_89401"])
        self._roundtrip_packet("p28_pb.sc_28007", boss_fx["task_notification_28007"])

        # Clear remaining 40606..40612
        ts += 10
        for stage_id in (40606, 40607, 40608, 40609, 40610, 40611, 40612):
            ts += 5
            intent = pinball.prepare_intent(
                state,
                pinball.ACTION_FINISH,
                {"stage_id": stage_id, "score": 0, "harm": 5000},
                ts,
            )
            state, effects = pinball.apply_intent(state, intent, existing_tasks=existing_tasks)
            existing_tasks = effects["projected_tasks"]

        self.assertEqual(state["hai_la_level"], 13)
        self.assertEqual(state["cleared_stage_list"], list(rules.NORMAL_STAGES))
        self.assertEqual(state["story_harm"], 45000)

        # Equip active skills in non-sorted order -> sc_89405 ACK + sc_89401 order preserved
        ts += 5
        equip_req = self._roundtrip_packet(
            "p89_pb.cs_89404", {"activity_id": 3840801, "skill_list": [40605, 40603]}
        )
        equip_intent = pinball.prepare_intent(state, pinball.ACTION_EQUIP, equip_req, ts)
        state, equip_fx = pinball.apply_intent(state, equip_intent, existing_tasks=existing_tasks)
        self.assertEqual(state["select_active_skills"], [40605, 40603])
        self._roundtrip_packet("p89_pb.sc_89405", equip_fx["ack"]["body"])
        self._roundtrip_packet("p89_pb.sc_89401", equip_fx["provider_89401"])

        # Challenge 40650: best vs cumulative challenge_points, zero story_harm bump, never added to cleared_stage_list
        for score_val, expected_best, expected_total in (
            (45000, 45000, 45000),
            (60000, 60000, 105000),
            (30000, 60000, 135000),
        ):
            ts += 5
            c_intent = pinball.prepare_intent(
                state,
                pinball.ACTION_FINISH,
                {"stage_id": 40650, "score": score_val, "harm": 99999},
                ts,
            )
            state, c_fx = pinball.apply_intent(state, c_intent, existing_tasks=existing_tasks)
            existing_tasks = c_fx["projected_tasks"]
            self.assertEqual(state["challenge_score"], expected_best)
            self.assertEqual(state["challenge_points"], expected_total)
            self.assertEqual(state["story_harm"], 45000)
            self.assertNotIn(40650, state["cleared_stage_list"])
            self._roundtrip_packet("p89_pb.sc_89403", c_fx["ack"]["body"])
            if c_fx["provider_changed"]:
                self._roundtrip_packet("p89_pb.sc_89401", c_fx["provider_89401"])
            if c_fx["task_notification_28007"]:
                self._roundtrip_packet("p28_pb.sc_28007", c_fx["task_notification_28007"])

        self.assertEqual(existing_tasks[40605017]["progress"], 50000)
        self.assertEqual(existing_tasks[40605018]["progress"], 100000)
        self.assertEqual(existing_tasks[40605019]["progress"], 1)

    def test_prereqs_boss_constraints_and_zero_mutation_on_rejection(self):
        state = pinball.fresh_state(now=100, fresh=True)
        before = deepcopy(state)

        for action, body, code in (
            (pinball.ACTION_FINISH, {"stage_id": 40602, "score": 0, "harm": 1}, "pre_stage_not_cleared"),
            (pinball.ACTION_FINISH, {"stage_id": 40605, "score": 0, "harm": 1}, "boss_requires_battle"),
            (pinball.ACTION_FINISH, {"stage_id": 40650, "score": 100, "harm": 0}, "challenge_requires_all_normal"),
            (pinball.ACTION_FINISH, {"stage_id": 99999, "score": 0, "harm": 0}, "unknown_stage"),
            (
                pinball.ACTION_BOSS_FINISH,
                {"stage_id": 40601, "barrier_id": 5300101, "from_battle": True},
                "invalid_boss_battle",
            ),
            (
                pinball.ACTION_BOSS_FINISH,
                {"stage_id": 40605, "barrier_id": 5300105, "from_battle": False},
                "boss_requires_battle",
            ),
        ):
            with self.subTest(action=action, body=body):
                with self.assertRaises(pinball.PinballError) as ctx:
                    pinball.prepare_intent(state, action, body, 105)
                self.assertEqual(ctx.exception.code, code)
                self.assertEqual(state, before)

        with self.assertRaises(pinball.PinballError) as ctx:
            pinball.battle_entry_stage(state, 5300105)
        self.assertEqual(ctx.exception.code, "pre_stage_not_cleared")

        # Reach 40604 cleared -> battle entry 5300105 allowed, but 89402 still forbidden and win=False rejected
        ts = 200
        s4 = pinball.fresh_state(now=ts, fresh=True)
        for sid in (40601, 40602, 40603, 40604):
            ts += 1
            s4, _ = pinball.apply_intent(
                s4,
                pinball.prepare_intent(s4, pinball.ACTION_FINISH, {"stage_id": sid, "score": 0, "harm": 100}, ts),
            )
        before_s4 = deepcopy(s4)
        for bad_action, bad_body, code in (
            (pinball.ACTION_FINISH, {"stage_id": 40605, "score": 0, "harm": 100}, "boss_requires_battle"),
            (pinball.ACTION_FINISH, {"stage_id": 40606, "score": 0, "harm": 100}, "pre_stage_not_cleared"),
            (
                pinball.ACTION_BOSS_FINISH,
                {"stage_id": 40605, "barrier_id": 5300104, "from_battle": True},
                "invalid_boss_battle",
            ),
            (
                pinball.ACTION_BOSS_FINISH,
                {"stage_id": 40605, "barrier_id": 5300105, "from_battle": True, "win": False},
                "boss_battle_not_won",
            ),
        ):
            with self.subTest(bad_action=bad_action, bad_body=bad_body):
                with self.assertRaises(pinball.PinballError) as ctx:
                    pinball.prepare_intent(s4, bad_action, bad_body, ts + 1)
                self.assertEqual(ctx.exception.code, code)
                self.assertEqual(s4, before_s4)

        # Even at 40601..40611 cleared, 40650 must still reject until 40612 clears
        s11 = s4
        for sid in (40605,):
            ts += 1
            s11, _ = pinball.apply_intent(
                s11,
                pinball.prepare_intent(
                    s11,
                    pinball.ACTION_BOSS_FINISH,
                    {"stage_id": sid, "barrier_id": 5300105, "from_battle": True},
                    ts,
                ),
            )
        for sid in (40606, 40607, 40608, 40609, 40610, 40611):
            ts += 1
            s11, _ = pinball.apply_intent(
                s11,
                pinball.prepare_intent(s11, pinball.ACTION_FINISH, {"stage_id": sid, "score": 0, "harm": 100}, ts),
            )
        before_s11 = deepcopy(s11)
        with self.assertRaises(pinball.PinballError) as ctx:
            pinball.prepare_intent(
                s11, pinball.ACTION_FINISH, {"stage_id": 40650, "score": 5000, "harm": 0}, ts + 1
            )
        self.assertEqual(ctx.exception.code, "challenge_requires_all_normal")
        self.assertEqual(s11, before_s11)

    def test_active_skill_equip_validation_and_order_preservation(self):
        state, ts = _play_all_normal()
        before = deepcopy(state)

        for bad_body, code in (
            ({"activity_id": 3840802, "skill_list": [40603]}, "wrong_activity"),
            ({"activity_id": 3840801, "skill_list": [40607]}, "skill_not_active"),
            ({"activity_id": 3840801, "skill_list": [40614]}, "skill_not_active"),
            ({"activity_id": 3840801, "skill_list": [40601]}, "skill_not_active"),
            ({"activity_id": 3840801, "skill_list": [40616]}, "skill_not_active"),
            ({"activity_id": 3840801, "skill_list": [40625]}, "skill_not_active"),
            ({"activity_id": 3840801, "skill_list": [40603, 40604, 40605]}, "too_many_active_skills"),
            ({"activity_id": 3840801, "skill_list": [40603, 40603]}, "duplicate_active_skill"),
            ({"activity_id": 3840801, "skill_list": [99999]}, "unknown_skill"),
        ):
            with self.subTest(bad_body=bad_body):
                with self.assertRaises(pinball.PinballError) as ctx:
                    pinball.prepare_intent(state, pinball.ACTION_EQUIP, bad_body, ts + 1)
                self.assertEqual(ctx.exception.code, code)
                self.assertEqual(state, before)

        # Locked active skill on earlier progress rejected
        s1 = pinball.fresh_state(now=100, fresh=True)
        with self.assertRaises(pinball.PinballError) as ctx:
            pinball.prepare_intent(s1, pinball.ACTION_EQUIP, {"activity_id": 3840801, "skill_list": [40603]}, 101)
        self.assertEqual(ctx.exception.code, "skill_not_unlocked")

        # Valid order [40606, 40604] preserved, then empty [] unequips all
        ts += 1
        state, fx1 = pinball.apply_intent(
            state,
            pinball.prepare_intent(
                state, pinball.ACTION_EQUIP, {"activity_id": 3840801, "skill_list": [40606, 40604]}, ts
            ),
        )
        self.assertEqual(state["select_active_skills"], [40606, 40604])
        self.assertTrue(fx1["provider_changed"])

        ts += 1
        state, fx2 = pinball.apply_intent(
            state,
            pinball.prepare_intent(state, pinball.ACTION_EQUIP, {"activity_id": 3840801, "skill_list": []}, ts),
        )
        self.assertEqual(state["select_active_skills"], [])
        self.assertTrue(fx2["provider_changed"])

    def test_strict_types_uint32_uint64_overflow_and_unknown_fields(self):
        state, ts = _play_all_normal()
        before = deepcopy(state)

        for action, bad_body in (
            (pinball.ACTION_FINISH, {"stage_id": 40601, "score": True, "harm": 1}),
            (pinball.ACTION_FINISH, {"stage_id": 40601, "score": 0, "harm": False}),
            (pinball.ACTION_FINISH, {"stage_id": True, "score": 0, "harm": 1}),
            (pinball.ACTION_FINISH, {"stage_id": 40601, "score": -1, "harm": 0}),
            (pinball.ACTION_FINISH, {"stage_id": 40601, "score": 0, "harm": rules.UINT32_MAX + 1}),
            (pinball.ACTION_FINISH, {"stage_id": 40601, "score": rules.UINT32_MAX + 1, "harm": 0}),
            (pinball.ACTION_FINISH, {"stage_id": 40601, "score": 0, "harm": 0, "nonce": "evil"}),
            (pinball.ACTION_EQUIP, {"activity_id": 3840801, "skill_list": [True]}),
            (pinball.ACTION_EQUIP, {"activity_id": 3840801, "skill_list": [], "extra": 1}),
        ):
            with self.subTest(bad_body=bad_body):
                with self.assertRaises(pinball.PinballError):
                    pinball.prepare_intent(state, action, bad_body, ts + 1)
                self.assertEqual(state, before)

        with self.assertRaises(pinball.PinballError):
            pinball.fresh_state(now=True, fresh=True)

        # uint64 boundary and atomic overflow rejection for story_harm and challenge_points
        provider = _all_normal_win_provider(challenge_score=100)
        near_max = rules.UINT64_MAX - 10
        adopted = pinball.adopt_state(
            str(uuid4()),
            provider,
            now=500,
            trusted_baseline={"story_harm": near_max, "challenge_points": near_max},
        )
        # Exact hit on UINT64_MAX succeeds
        adopted, _ = pinball.apply_intent(
            adopted,
            pinball.prepare_intent(adopted, pinball.ACTION_FINISH, {"stage_id": 40601, "score": 0, "harm": 10}, 501),
        )
        self.assertEqual(adopted["story_harm"], rules.UINT64_MAX)
        before_ov = deepcopy(adopted)
        with self.assertRaises(pinball.PinballError) as ctx:
            pinball.prepare_intent(adopted, pinball.ACTION_FINISH, {"stage_id": 40601, "score": 0, "harm": 1}, 502)
        self.assertEqual(ctx.exception.code, "uint64_overflow")
        self.assertEqual(adopted, before_ov)

        # Overflow on challenge_points must reject the whole tx BEFORE raising challenge_score
        with self.assertRaises(pinball.PinballError) as ctx:
            pinball.prepare_intent(
                adopted, pinball.ACTION_FINISH, {"stage_id": 40650, "score": 11, "harm": 0}, 502
            )
        self.assertEqual(ctx.exception.code, "uint64_overflow")
        self.assertEqual(adopted["challenge_score"], 100)
        self.assertEqual(adopted["challenge_points"], near_max)
        self.assertEqual(adopted, before_ov)

    def test_identity_binding_repeated_identical_plays_replay_and_stale_rejection(self):
        s0 = pinball.fresh_state(now=1000, fresh=True)

        # Repeated identical report payloads produce distinct bound intents & accumulate each play
        intent1 = pinball.prepare_intent(
            s0, pinball.ACTION_FINISH, {"stage_id": 40601, "score": 0, "harm": 8000}, 1001
        )
        s1, fx1 = pinball.apply_intent(s0, intent1)

        # Replay of the exact same intent against the same before-state s0 is deterministic
        s1_replay, fx1_replay = pinball.apply_intent(s0, intent1)
        self.assertEqual(s1_replay, s1)
        self.assertEqual(fx1_replay, fx1)

        # Second identical-payload play bound to s1 advances revision, performance_sequence, and sum
        intent2 = pinball.prepare_intent(
            s1, pinball.ACTION_FINISH, {"stage_id": 40601, "score": 0, "harm": 8000}, 1002
        )
        self.assertEqual(intent1["performance_sequence"], 1)
        self.assertEqual(intent2["performance_sequence"], 2)
        self.assertNotEqual(intent1["state_sha256"], intent2["state_sha256"])
        s2, _ = pinball.apply_intent(s1, intent2)
        self.assertEqual(s2["story_harm"], 16000)
        self.assertEqual(s2["revision"], 2)
        self.assertEqual(s2["performance_sequence"], 2)

        # Replaying intent1 onto s1 fails as stale
        before_s1 = deepcopy(s1)
        with self.assertRaises(pinball.PinballError) as ctx:
            pinball.apply_intent(s1, intent1)
        self.assertEqual(ctx.exception.code, "stale_intent")
        self.assertEqual(s1, before_s1)

        # Tampering identity bindings fails cleanly with zero mutation
        for field, val in (
            ("save_id", str(uuid4())),
            ("state_sha256", "0" * 64),
            ("revision", 99),
            ("performance_sequence", 99),
            ("ruleset_sha256", "f" * 64),
            ("schema_sha256", "e" * 64),
            ("timestamp", 999),
        ):
            tampered = deepcopy(intent2)
            tampered[field] = val
            with self.subTest(field=field):
                with self.assertRaises(pinball.PinballError):
                    pinball.apply_intent(s1, tampered)
                self.assertEqual(s1, before_s1)

        # Verify finite state (never grows per-play report history list)
        s_loop, ts = _play_all_normal(2000)
        for _ in range(25):
            ts += 1
            s_loop, _ = pinball.apply_intent(
                s_loop,
                pinball.prepare_intent(
                    s_loop, pinball.ACTION_FINISH, {"stage_id": 40650, "score": 7000, "harm": 0}, ts
                ),
            )
        self.assertEqual(tuple(s_loop.keys()), pinball.STATE_KEYS)
        self.assertEqual(s_loop["challenge_points"], 25 * 7000)

    def test_fresh_flag_and_legacy_adoption_without_stat_fabrication(self):
        for kwargs in ({}, {"fresh": False}, {"fresh": 1}, {"fresh": "true"}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(pinball.PinballError) as ctx:
                    pinball.fresh_state(**kwargs)
                self.assertEqual(ctx.exception.code, "fresh_required")

        # Strict legacy 89401 rejection cases
        for bad_provider in (
            {**_all_normal_win_provider(), "extra": 1},
            {**_all_normal_win_provider(), "hai_la_level": True},
            {**_all_normal_win_provider(), "stage_list": [*rules.NORMAL_STAGES, 40650]},
            {"hai_la_level": 2, "stage_list": [40602], "skills": [40607], "select_active_skills": [], "challenge_score": 0},
            {"hai_la_level": 1, "stage_list": [], "skills": [40603], "select_active_skills": [], "challenge_score": 0},
            {"hai_la_level": 3, "stage_list": [40601], "skills": [40603], "select_active_skills": [], "challenge_score": 0},
            {"hai_la_level": 2, "stage_list": [40601], "skills": [40603], "select_active_skills": [40607], "challenge_score": 0},
            {"hai_la_level": 2, "stage_list": [40601], "skills": [40603], "select_active_skills": [], "challenge_score": 1000},
        ):
            with self.subTest(bad_provider=bad_provider):
                with self.assertRaises(pinball.PinballError):
                    pinball.adopt_state(str(uuid4()), bad_provider, now=100)

        # Legacy adoption without trusted_baseline preserves real best/clears and keeps unknown stats=0
        provider = _all_normal_win_provider(challenge_score=72000)
        adopted = pinball.adopt_state(str(uuid4()), provider, now=500)
        self.assertFalse(adopted["statistics_known"])
        self.assertEqual(adopted["challenge_score"], 72000)
        self.assertEqual(adopted["cleared_stage_list"], list(rules.NORMAL_STAGES))
        self.assertEqual(adopted["story_harm"], 0)
        self.assertEqual(adopted["challenge_points"], 0)

        # Legacy task lower bounds: takes MAX per condition (NEVER sums tiers!), ignores 392003
        bounded = pinball.adopt_state(
            str(uuid4()),
            provider,
            now=500,
            legacy_task_progress={
                40605013: {"id": 40605013, "progress": 9000, "complete_flag": 1},
                40605014: {"id": 40605014, "progress": 25000, "complete_flag": 0},
                40605017: 40000,
                40605019: 1,
                100014: 50000,
            },
        )
        self.assertFalse(bounded["statistics_known"])
        self.assertEqual(bounded["story_harm"], 25000)
        self.assertEqual(bounded["challenge_points"], 40000)
        self.assertEqual(
            bounded["legacy_lower_bounds"], {"story_harm": 25000, "challenge_points": 40000}
        )
        # Continuing local plays advances cleanly from the lower bound
        bounded, _ = pinball.apply_intent(
            bounded,
            pinball.prepare_intent(bounded, pinball.ACTION_FINISH, {"stage_id": 40601, "score": 0, "harm": 5000}, 505),
        )
        self.assertEqual(bounded["story_harm"], 30000)
        self.assertFalse(bounded["statistics_known"])

        # Explicit trusted_baseline sets statistics_known=True, rejects baseline below task lower bound
        trusted = pinball.adopt_state(
            str(uuid4()),
            provider,
            now=500,
            trusted_baseline={"story_harm": 88000, "challenge_points": 120000},
            legacy_task_progress={40605014: 30000, 40605018: 100000},
        )
        self.assertTrue(trusted["statistics_known"])
        self.assertEqual(trusted["story_harm"], 88000)
        self.assertEqual(trusted["challenge_points"], 120000)

        with self.assertRaises(pinball.PinballError) as ctx:
            pinball.adopt_state(
                str(uuid4()),
                provider,
                now=500,
                trusted_baseline={"story_harm": 10000, "challenge_points": 120000},
                legacy_task_progress={40605014: 25000},
            )
        self.assertEqual(ctx.exception.code, "baseline_below_lower_bound")

    def test_task_projection_claims_expiry_non_regression_and_cold_json_roundtrip(self):
        state, ts = _play_all_normal(1_790_000_000)
        intent = pinball.prepare_intent(
            state, pinball.ACTION_FINISH, {"stage_id": 40650, "score": 59999, "harm": 0}, ts + 5
        )
        cold_state = json.loads(json.dumps(state))
        cold_intent = json.loads(json.dumps(intent))
        self.assertEqual(pinball.state_sha256(cold_state), pinball.state_sha256(state))

        state, fx1 = pinball.apply_intent(cold_state, cold_intent)
        self.assertEqual(fx1["projected_tasks"][40605019]["progress"], 0)
        self.assertEqual(fx1["projected_tasks"][40605017]["progress"], 50000)

        # Claimed (complete_flag=1), expired, and higher existing progress must not regress or re-emit
        existing = {
            40605013: {"id": 40605013, "progress": 9000, "complete_flag": 1, "expired_timestamp": 0},
            40605014: {"id": 40605014, "progress": 30000, "complete_flag": 0, "expired_timestamp": 0},
            40605015: {"id": 40605015, "progress": 1000, "complete_flag": 0, "expired_timestamp": ts + 4},
        }
        intent2 = pinball.prepare_intent(
            state, pinball.ACTION_FINISH, {"stage_id": 40650, "score": 60000, "harm": 0}, ts + 10
        )
        state, fx2 = pinball.apply_intent(state, intent2, existing_tasks=existing)
        self.assertEqual(fx2["projected_tasks"][40605013]["complete_flag"], 1)
        self.assertEqual(fx2["projected_tasks"][40605014]["progress"], 30000)
        self.assertEqual(fx2["projected_tasks"][40605015]["progress"], 1000)
        self.assertEqual(fx2["projected_tasks"][40605019]["progress"], 1)
        changed_ids = [row["id"] for row in fx2["task_progress_rows"]]
        self.assertNotIn(40605013, changed_ids)
        self.assertNotIn(40605014, changed_ids)
        self.assertNotIn(40605015, changed_ids)
        self.assertIn(40605019, changed_ids)
        self._roundtrip_packet("p28_pb.sc_28007", fx2["task_notification_28007"])

        # All 32 stage-clear (392001) tasks across AssignmentCfg and AssignmentCfg2 project to 1
        clear_task_ids = [tid for tid, row in rules.TASKS.items() if row["condition"] == 392001]
        self.assertEqual(len(clear_task_ids), 32)
        for tid in clear_task_ids:
            self.assertEqual(fx2["projected_tasks"][tid]["progress"], 1)

        # Replaying already-cleared normal stage emits ack=89403 and skips redundant 89401 push
        replay_intent = pinball.prepare_intent(
            state, pinball.ACTION_FINISH, {"stage_id": 40601, "score": 0, "harm": 0}, ts + 15
        )
        state_after_zero, fx_zero = pinball.apply_intent(
            state, replay_intent, existing_tasks=fx2["projected_tasks"]
        )
        self.assertFalse(fx_zero["provider_changed"])
        self.assertEqual(fx_zero["ack"]["cmd"], 89403)
        self.assertEqual(fx_zero["notifications"], [])
        self.assertEqual(state_after_zero["performance_sequence"], state["performance_sequence"] + 1)


if __name__ == "__main__":
    unittest.main()
