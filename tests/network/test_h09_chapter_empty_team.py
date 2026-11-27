"""Exact fixed-client empty-team stages; the SQL case uses synthetic progress."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from v5_server.business import h08_chapter19_map as chapter19_map
from v5_server.business import h08_chapter_v2_map as chapter_v2_map
from v5_server.business import h08_prologue_rules as prologue_rules
from v5_server.business import h08_story_replay as story_replay
from v5_server.business import h08_story_rules as story_rules
from v5_server.business import h09_chapter_empty_team as empty_team
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h08_battle_player import (
    BattlePlayerError,
    build_prologue_player,
)
from v5_server.network.battle_report import PrologueReport
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame


EMPTY_STAGE_IDS = frozenset({
    1031917,
    1032350,
    1032351,
    1032357,
    1032361,
    1032376,
    1032382,
    1032450,
    1032560,
})
ORDINARY_EMPTY_STAGES = frozenset({1032001, 1032009, 1032010, 1032022})
UNSUPPORTED_STAGE_ID = 1132309


def _common(stage_id):
    return {
        "type": 1,
        "dest": stage_id,
        "activity_id": 0,
        "battle_times": 1,
        "index": 0,
        "battle_vs": 305,
        "hero_list": [],
        "cooperate_unique_skill_id": 0,
        "cooperate_unique_skill_level": 0,
        "mimir_info": [{"mimir_id": 0, "hero_id": 0}],
        "opts": [],
    }


def _wire_request(codec, common):
    return codec.decode("p54_pb.cs_54030", codec.encode(
        "p54_pb.cs_54030",
        {"common_info": common, "is_restarted_battle": 0},
    ))


class ChapterEmptyTeamTests(TestCase):
    def setUp(self):
        self.codec = Codec(
            Path("v5_server/artifacts/app307-resource321-static/schema.json").read_bytes(),
            SCHEMA_SHA256,
        )

    def test_exact_stage_set_and_config_derived_mainline_rules(self):
        self.assertEqual(empty_team.STAGES, EMPTY_STAGE_IDS | ORDINARY_EMPTY_STAGES)
        self.assertEqual(chapter19_map.EMPTY_TEAM_STAGES, {1031917})
        self.assertEqual(chapter_v2_map.EMPTY_TEAM_STAGES,
                         EMPTY_STAGE_IDS - {1031917})
        self.assertEqual(prologue_rules.EMPTY_TEAM_STAGES, EMPTY_STAGE_IDS | ORDINARY_EMPTY_STAGES)
        self.assertEqual(prologue_rules.RULES_SHA256,
                         "97f27d9a8d416cff205f1528fefaab9146ee0dc6238e8d557dbbca04f0f519b6")
        self.assertEqual(prologue_rules.TRIAL_HEROES[109]["hero_config_id"], 1084)
        self.assertEqual(prologue_rules.CHAPTER_THREE_TRIAL_DATA["standard"]["109"]["hero_id"], 1084)
        self.assertEqual(story_rules.RULES_SHA256,
                         "28642f8fa89a472f678555e744428456bc091d571a37971ee797af6f91e3217a")
        self.assertEqual(empty_team.RULES_SHA256,
                         "5e072e9f4725f2d53b66a531d1d0be08d9caefdf3e4ae1c3e3b3f2cd5bee2b48")
        self.assertEqual(chapter19_map.RULES_SHA256,
                         "08a4ce50ae1863771f4bedc805fc77e941e3709785d125f3c9a1c9e1c486284c")
        self.assertEqual(chapter_v2_map.RULES_SHA256,
                         "e7b30ba34d51de985cada0411a0085cf42bb3a1b1de1111b36ad30b3732a02a8")
        self.assertEqual(empty_team.TEAM_TYPE, (1, -1))
        self.assertEqual(empty_team.NEED_DEFAULT_TEAM, 0)
        self.assertEqual(empty_team.ACCEPTED_COMBO_LEVELS, (0, 1))
        self.assertEqual(
            prologue_rules.SOURCE_SHA256[
                "v5_server/artifacts/app307-resource321-static/schema.json"
            ],
            "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0",
        )

        for stage_id in EMPTY_STAGE_IDS:
            with self.subTest(stage_id=stage_id):
                self.assertIn(stage_id, prologue_rules.STAGES)
                self.assertIn(stage_id, story_rules.MAINLINE_STAGES)
                self.assertNotIn(stage_id, chapter19_map.OWNED_STAGES)
                self.assertNotIn(stage_id, chapter_v2_map.OWNED_STAGES)
                self.assertNotIn(stage_id, chapter19_map.TRIAL_STAGES)
                self.assertNotIn(stage_id, chapter_v2_map.TRIAL_STAGES)

                if stage_id == 1031917:
                    source = chapter19_map.rules.STAGE19_ROWS[str(stage_id)]
                    prerequisites = tuple(dict.fromkeys((1031830,) + tuple(source["pre"])))
                    self.assertEqual(story_rules.MAINLINE_STAGES[stage_id]["prerequisites"],
                                     prerequisites)
                    self.assertEqual(story_rules.MAINLINE_STORY_IDS[103191701], stage_id)
                else:
                    source = chapter_v2_map.rules.STAGE_ROWS[str(stage_id)]
                    prerequisites = tuple(dict.fromkeys(
                        tuple(source["chapter_pre"]) + tuple(source["pre"])
                    ))
                    self.assertEqual(story_rules.MAINLINE_STAGES[stage_id]["prerequisites"],
                                     prerequisites)
                    for story_id in source["pre_stories"]:
                        self.assertEqual(story_rules.MAINLINE_STORY_IDS[story_id], stage_id)
                    for story_id in source["post_stories"]:
                        self.assertEqual(story_rules.MAINLINE_STORY_IDS[story_id], stage_id)
                        self.assertEqual(story_rules.POST_STORY_IDS[story_id], stage_id)

                stage = story_rules.MAINLINE_STAGES[stage_id]
                self.assertEqual(stage["cost"], source["cost"])
                self.assertEqual(stage["user_exp"], source["user_exp"])
                self.assertEqual(stage["hero_exp"], source["hero_exp"])
                self.assertEqual(stage["rewards"], tuple(tuple(row) for row in source["rewards"]))

        self.assertNotIn(UNSUPPORTED_STAGE_ID, empty_team.STAGES)
        self.assertNotIn(UNSUPPORTED_STAGE_ID, prologue_rules.STAGES)
        self.assertNotIn(UNSUPPORTED_STAGE_ID, story_rules.MAINLINE_STAGES)
        self.assertIn(UNSUPPORTED_STAGE_ID, chapter_v2_map.UNSUPPORTED_STAGE_IDS)

        prerequisite_ids = {
            prerequisite
            for stage_id in EMPTY_STAGE_IDS
            for prerequisite in story_rules.MAINLINE_STAGES[stage_id]["prerequisites"]
        }
        values = {
            12009: {"user_level": 60},
            24009: {"user_chapter_list": [
                {"id": stage_id, "clear_times": 1, "star_list": [1, 0, 0]}
                for stage_id in sorted(prerequisite_ids)
            ]},
        }
        for stage_id in EMPTY_STAGE_IDS:
            self.assertTrue(story_replay.can_enter_battle(values, stage_id))
        self.assertFalse(story_replay.can_enter_battle(values, UNSUPPORTED_STAGE_ID))

    def test_empty_teams_encode_and_reject_nonempty_loadouts(self):
        values = {
            12009: {"user_level": 60},
            14009: {"hero_info_list": [{
                "unlock": 1,
                "hero_base_info": {"id": 1084, "level": 80},
            }]},
        }
        before = deepcopy(values)

        invalid_loadouts = (
            ("hero_list", lambda common: common.update(
                hero_list=[{"hero_id": 1084, "hero_type": 1}],
            ), "chapter-empty-team-loadout"),
            ("combo_id", lambda common: common.update(
                cooperate_unique_skill_id=45,
            ), "chapter-empty-team-entry"),
            ("combo_level", lambda common: common.update(
                cooperate_unique_skill_level=2,
            ), "chapter-empty-team-loadout"),
            ("mimir", lambda common: common.update(
                mimir_info=[{"mimir_id": 1001, "hero_id": 0}],
            ), "chapter-empty-team-mimir"),
            ("opts", lambda common: common.update(
                opts=[{"key": 1, "value": [1]}],
            ), "chapter-empty-team-loadout"),
        )

        for stage_id in sorted(EMPTY_STAGE_IDS):
            with self.subTest(stage_id=stage_id):
                request = _wire_request(self.codec, _common(stage_id))
                empty_team.validate_entry(request["common_info"])
                result = build_prologue_player(
                    values, request["common_info"], 123,
                    channel=9, server=1,
                )
                battle = result["player_info"]["player_battle_info"]
                self.assertEqual(battle["hero_list"], [])
                encoded = self.codec.encode("p54_pb.sc_54003", result)
                decoded = self.codec.decode("p54_pb.sc_54003", encoded)
                self.assertEqual(
                    decoded["player_info"]["player_battle_info"].get("hero_list", []),
                    [],
                )

                default_level = _common(stage_id)
                default_level["cooperate_unique_skill_level"] = 1
                default_level_request = _wire_request(self.codec, default_level)
                empty_team.validate_entry(default_level_request["common_info"])
                default_level_player = build_prologue_player(
                    values, default_level_request["common_info"], 123,
                    channel=9, server=1,
                )
                self.codec.encode("p54_pb.sc_54003", default_level_player)

                for name, mutate, reason in invalid_loadouts:
                    with self.subTest(invalid=name):
                        common = _common(stage_id)
                        mutate(common)
                        wire_common = _wire_request(self.codec, common)["common_info"]
                        with self.assertRaisesRegex(ValueError, reason):
                            empty_team.validate_entry(wire_common)
                        with self.assertRaisesRegex(BattlePlayerError, reason):
                            build_prologue_player(
                                values, wire_common, 123, channel=9, server=1,
                            )

        unknown = _wire_request(self.codec, _common(UNSUPPORTED_STAGE_ID))["common_info"]
        with self.assertRaisesRegex(ValueError, "chapter-empty-team-stage"):
            empty_team.validate_entry(unknown)
        with self.assertRaisesRegex(BattlePlayerError, "stage-unsupported"):
            build_prologue_player(values, unknown, 123, channel=9, server=1)
        self.assertEqual(values, before)

    def test_real_sql_stage19_manual_lease_first_reward_repeat_and_cold_reopen(self):
        """Uses synthetic cleared predecessors and level 60; it is not natural progress."""
        from v5_server.business import h07_account_snapshot as account
        from v5_server.business.h07_task_rewards import USER_LEVEL_EXP
        from v5_server.business.h08_battle_session import BattleSessions
        from v5_server.business.h09_confirmed_effects import verify_reconstruction

        source = Path("qa/resume-20261110/policy10_sql_qa.py").read_text(
            encoding="utf-8",
        ).split("cases = []")[0]
        source = source.replace("OUT.mkdir()", "pass").replace(
            "h09_state_parts.StateParts._check_aliases = debug_check", "pass",
        ).replace("auth.NOW = NOW", "pass")
        namespace = {"__name__": "empty_chapter_fixture"}
        exec(compile(source, "empty_chapter_fixture", "exec"), namespace)

        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        namespace["OUT"] = Path(temporary.name)
        original_factory = account._build_fresh_save

        def synthetic_stage19_fixture(*args, **kwargs):
            built = original_factory(*args, **kwargs)
            values = {
                row["command"]: row["values"]
                for row in built["seed"]["records"]
            }
            rows = values[24009]["user_chapter_list"]
            rows[:] = [row for row in rows if row["id"] not in (1031830, 1031973)]
            rows.extend({"id": stage_id, "clear_times": 1, "star_list": [1, 0, 0]}
                        for stage_id in (1031830, 1031973))
            values[12009]["user_level"] = 60
            values[23009]["total_exp"] = sum(USER_LEVEL_EXP[:59])
            digest = account.fresh_digest(built["seed"])
            built["navigation"]["seed_sha256"] = digest
            built["navigation"]["backhome_details"]["seed_sha256"] = digest
            built["progression"]["seed_sha256"] = digest
            return built

        previous_now = namespace["auth"].NOW
        self.addCleanup(setattr, namespace["auth"], "NOW", previous_now)
        namespace["auth"].NOW = namespace["NOW"]
        plan = None
        game = None
        with patch.object(account, "_build_fresh_save", side_effect=synthetic_stage19_fixture):
            path, _, inputs, config = namespace["prepare"](True)
            plan, session = namespace["auth"].make_plan(inputs, config, path / "save.sqlite3")
            try:
                def open_game():
                    opened, _ = namespace["auth"].authenticate(plan, session)
                    frames = opened.handle(ClientFrame(10200, 0, 0, b"", 8))
                    opened.responses_sent(frames)
                    return opened

                game = open_game()
                request_index = 0
                plan._battle_sessions = BattleSessions(lambda owner: owner is game)
                plan._battle_udp_port = 32100

                def call(command, payload):
                    nonlocal request_index
                    request_index += 1
                    package = 12 if command == 12002 else 54
                    body = plan._codec.encode(f"p{package}_pb.cs_{command}", payload)
                    with namespace["auth"].forbid_scan()[0], namespace["auth"].forbid_scan()[1]:
                        frames = game.handle(ClientFrame(
                            command, request_index, game._highest_server_index, body, 8,
                        ))
                    game.responses_sent(frames)
                    return frames

                before_heroes = deepcopy(plan._sqlite_runtime.role_state["own"])
                for repeat in (False, True):
                    frames = call(54030, {
                        "common_info": _common(1031917),
                        "is_restarted_battle": 0,
                    })
                    self.assertEqual(
                        plan._codec.decode("p54_pb.sc_54031", frames[0].body)["result"],
                        0,
                    )
                    player_frame = next(frame for frame in frames if frame.command == 54003)
                    player = plan._codec.decode("p54_pb.sc_54003", player_frame.body)
                    self.assertEqual(
                        player["player_info"]["player_battle_info"].get("hero_list", []),
                        [],
                    )
                    battle = plan._battle_sessions.current()
                    self.assertEqual(battle.hero_ids, ())
                    peer = ("synthetic-stage19", 1)
                    plan._battle_sessions.ready(peer, session.user_id, battle.battle_id)
                    plan._battle_sessions.accept_report(peer, PrologueReport(
                        battle.battle_id, session.user_id, 1, 120000, (24,), (0,), 0,
                    ))
                    frames = call(54032, {"battle_id": battle.battle_id})
                    reply = plan._codec.decode("p54_pb.sc_54033", frames[-1].body)
                    self.assertEqual(reply["result"], 0)
                    gains = reply["battle_result"].get("all_drop_list", [{}])[0].get(
                        "gain_list", [],
                    )
                    self.assertEqual(
                        gains,
                        [] if repeat else [{"id": 1, "num": 50}, {"id": 2, "num": 1000}],
                    )
                    self.assertEqual(plan._sqlite_runtime.role_state["own"], before_heroes)

                self.assertGreater(
                    verify_reconstruction(plan._settings_store.backend)["commits"], 1,
                )
                summary = namespace["auth"].summary(plan)
                game.close()
                game = None
                plan.close()
                plan = None
                with namespace["auth"].forbid_scan()[0], namespace["auth"].forbid_scan()[1]:
                    plan, session = namespace["auth"].make_plan(
                        inputs, config, path / "save.sqlite3",
                    )
                game = open_game()
                self.assertEqual(namespace["auth"].summary(plan), summary)
                self.assertEqual(plan._sqlite_runtime.role_state["own"], before_heroes)
            finally:
                if game is not None:
                    game.close()
                if plan is not None:
                    plan.close()


if __name__ == "__main__":
    from unittest import main

    main()
