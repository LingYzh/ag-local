from copy import deepcopy
from pathlib import Path
import json
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h08_story_replay as story
from v5_server.business import h08_story_rules as rules
from v5_server.business import h08_prologue_rules as prologue_rules


_CLEAR = 0xFFFF_FFFF
_FIRST_STAGE = 1010607
_SECOND_STAGE = 1010107


def _values(rows=None):
    return {
        24009: {
            "user_chapter_list": deepcopy(rows if rows is not None else [
                {"id": _FIRST_STAGE, "clear_times": 2, "star_list": [101],
                 "extension": {"keep": True}},
                {"id": _SECOND_STAGE, "clear_times": 1, "star_list": [101, 103]},
                {"id": 1030101, "clear_times": 1, "star_list": [101]},
                {"id": 1010503, "clear_times": 0, "star_list": []},
                {"id": 1010603, "clear_times": 1, "star_list": [101]},
                {"id": 2010101, "clear_times": 1, "star_list": [101]},
            ]),
            "provider_extension": {"preserve": ["opaque", 7]},
        },
        12009: {"unrelated": {"preserve": True}},
    }


def _transaction(stage_id=_FIRST_STAGE, battle_id=1, timestamp=100):
    transaction = story.make_transaction(stage_id, battle_id, timestamp)
    if transaction is None:
        raise AssertionError("valid story replay transaction was rejected")
    return transaction


class StoryReplayTests(unittest.TestCase):
    def test_chapter17_and_v2_accept_the_next_stage_without_a_progress_row(self):
        for target, prior, required in ((1031717, (), 1031716), (1032302, (1032228,), 1032301)):
            with self.subTest(stage=target):
                rows = [{"id": stage, "clear_times": 1, "star_list": []} for stage in prior]
                values = {12009: {"user_level": 80}, 24009: {"user_chapter_list": rows}}
                self.assertFalse(story.can_enter_battle(values, target))
                rows.append({"id": required, "clear_times": 1, "star_list": []})
                self.assertTrue(story.can_enter_battle(values, target))
                self.assertNotIn(target, [row["id"] for row in rows])

    def test_chapter_eleven_story_and_battle_routes_use_native_stage_ids(self):
        from v5_server.business.h08_chapter_eleven_rules import CHAPTER_ELEVEN_DATA
        from v5_server.business.h08_prologue_rules import (
            CHAPTER_ELEVEN_BATTLE_RULES, CHAPTER_ELEVEN_FIXED_STANDARD_IDS,
        )

        stages = rules.CHAPTER_ELEVEN_MAINLINE_STAGES
        self.assertEqual(set(stages), set(range(1011101, 1011120)))
        self.assertEqual(set(stages) - set(CHAPTER_ELEVEN_BATTLE_RULES),
                         {1011101, 1011115, 1011119})
        self.assertEqual(stages[1011102]["prerequisites"], (1011101,))
        self.assertEqual(stages[1011119]["prerequisites"], (1011118,))
        self.assertEqual(len(CHAPTER_ELEVEN_DATA["story_ids"]), 27)
        trial_templates = {i for row in CHAPTER_ELEVEN_FIXED_STANDARD_IDS.values() for i in row}
        self.assertEqual(sum(map(len, CHAPTER_ELEVEN_FIXED_STANDARD_IDS.values())), 24)
        self.assertEqual(trial_templates, {129, 130, 131, 103804, 104102, 109703, 118406})
        self.assertEqual(set(map(int, CHAPTER_ELEVEN_DATA["trial_data"]["standard"])), trial_templates)
        for scene, stage in CHAPTER_ELEVEN_DATA["story_ids"].items():
            self.assertEqual(rules.MAINLINE_STORY_IDS[scene], stage)

    def test_frozen_rules_hash_and_complete_qualified_stage_set(self):
        self.assertEqual(len(rules.SUPPORTED_STAGE_IDS), 117)
        self.assertEqual(len(rules.SOURCE_SHA256), 28)
        self.assertTrue(all(len(digest) == 64 for digest in rules.SOURCE_SHA256.values()))
        self.assertEqual(rules.SUPPORTED_STAGE_IDS, frozenset(rules.STORY_STAGE_TO_CHAPTER))
        self.assertEqual(rules.STORY_STAGE_TO_CHAPTER[_FIRST_STAGE], 10106)
        self.assertNotIn(1010603, rules.SUPPORTED_STAGE_IDS)  # stage tag is not 2
        self.assertNotIn(2010101, rules.SUPPORTED_STAGE_IDS)  # non-mainline chapter type
        self.assertEqual(rules.RULES_SHA256, rules.EXPECTED_RULES_SHA256)
        self.assertEqual(len(story.RULES_SHA256), 64)
        self.assertNotEqual(story.RULES_SHA256, rules.RULES_SHA256)
        self.assertEqual(story.PROVIDER_COMMAND, 24009)
        self.assertTrue(story.RESULT_ONLY_RESPONSE)
        self.assertTrue(story.NO_TASK_EFFECT)
        self.assertEqual(story.TASK_TRANSACTION_KINDS, frozenset({"chapter_battle", "chapter_mainline_clear"}))
        self.assertEqual(story.TRANSACTION_KINDS,
                         frozenset({"chapter_story_replay", "chapter_battle", "chapter_mainline_clear"}))
        self.assertEqual(story.RPC_SPECS, {})
        self.assertEqual(story.LEGACY_MAINLINE_STORY_REPLAY_FALLBACKS,
                         frozenset({1030306, 1010601, 1010607, 1010811,
                                    1010911, 1010912, 1011001, 1011018, 1011019}))
        self.assertEqual(story.RULES_DOCUMENT["mainline_policy"]["legacy_replay_fallback_stages"],
                         [1010601, 1010607, 1010811, 1010911, 1010912,
                          1011001, 1011018, 1011019, 1030306])

    def test_prologue_stage_seven_fragment_rewards_are_frozen_separately_from_hero_rewards(self):
        self.assertEqual(rules.EXPECTED_RULES_SHA256,
                         "28642f8fa89a472f678555e744428456bc091d571a37971ee797af6f91e3217a")
        self.assertEqual(rules.RULES_SHA256, rules.EXPECTED_RULES_SHA256)
        self.assertEqual(rules.MAINLINE_HERO_FRAGMENT_REWARDS, {
            1039: (11039, 18),
            1148: (11148, 12),
        })
        self.assertEqual(
            rules.RULES_DOCUMENT["mainline_capture_sha256"],
            "a351703df70e85706759a42ff8b8021d25d4452df1f5b5a9c48a5dbb0719e5ea",
        )
        self.assertEqual(rules.RULES_DOCUMENT["hero_reward_policy"]["capture_proof"], {
            "initial_14009_ordinal": 32,
            "initial_piece_counts": {1039: 0, 1148: 0},
            "17023_ordinals": {1039: 363, 1148: 364},
            "request_index": 10,
        })

    def test_allowed_targets_are_provider_bound_cleared_and_multi_stage(self):
        values = _values()
        self.assertEqual(story.allowed_targets(values), {
            "chapter_story_replay": {_FIRST_STAGE, _SECOND_STAGE, 1030101},
            "chapter_battle": {1030001, 1030002, 1030003, 1030004, 1030005, 1030006},
            "chapter_mainline_clear": set(rules.MAINLINE_STAGES),
        })
        self.assertEqual(story.find_progress(values[24009], _FIRST_STAGE),
                         values[24009]["user_chapter_list"][0])
        self.assertIsNone(story.find_progress(values[24009], 1010603))
        self.assertEqual(story.allowed_targets({}), {
            "chapter_story_replay": set(), "chapter_battle": set(), "chapter_mainline_clear": set(),
        })

    def test_chapter_three_fixed_team_rules_are_pinned_and_bounded(self):
        self.assertEqual(rules.MAINLINE_STAGES[1030304], {
            "prerequisites": (1030303,), "cost": 30, "user_exp": 80, "hero_exp": 80,
            "stars": 3, "seconds": 150,
            "star_conditions": ((8,), (1, 1), (4, 150)), "resurrection_cost": 100,
            "rewards": ((1, 50), (2, 3000), (40103, 1), (40202, 5), (35003, 1)),
        })
        self.assertEqual(rules.MAINLINE_STAGES[1030305], {
            "prerequisites": (1030304,), "cost": 30, "user_exp": 80, "hero_exp": 80,
            "stars": 3, "seconds": 0,
            "star_conditions": ((8,), (1, 1), (2,)), "resurrection_cost": 100,
            "rewards": ((1, 50), (2, 3000), (40103, 1), (40202, 5), (35003, 1)),
        })
        self.assertEqual(rules.MAINLINE_CHAPTER_PREREQUISITES[1030304], (1030206,))
        self.assertEqual(rules.MAINLINE_CHAPTER_PREREQUISITES[1030305], (1030206,))
        self.assertEqual(prologue_rules.STAGES[1030304]["standard_ids"], (109,))
        self.assertEqual(prologue_rules.STAGES[1030305]["standard_ids"], (109,))
        self.assertEqual(prologue_rules.CHAPTER_THREE_TRIAL_DATA["standard"]["109"]["hero_id"], 1084)

    def test_chapter_four_remaining_rules_and_trial_roles_are_pinned(self):
        story_stages = {1030403, 1030406, 1030407}
        battle_stages = {
            1030404: ((103, 104, 301), ((8,), (1, 1), (2,))),
            1030405: ((319, 320), ((8,), (1, 1), (4, 180))),
            1030408: ((103, 104, 301), ((8,), (1, 1), (4, 120))),
            1030409: ((103, 104, 301), ((8,), (1, 1), (4, 120))),
            1030410: ((319, 320), ((8,), (1, 1), (4, 120))),
            1030411: ((103, 104, 301), ((8,), (1, 1), (2,))),
            1030412: ((103, 104, 301), ((8,), (1, 1), (4, 180))),
        }
        for stage_id in range(1030403, 1030413):
            self.assertEqual(rules.MAINLINE_CHAPTER_PREREQUISITES[stage_id], (1030306,))
        self.assertEqual(
            {stage_id for stage_id in range(1030403, 1030413)
             if stage_id in rules.SUPPORTED_STAGE_IDS},
            story_stages,
        )
        for stage_id in story_stages:
            row = rules.MAINLINE_STAGES[stage_id]
            self.assertEqual(row["stars"], 1)
            self.assertEqual(row["prerequisites"], (stage_id - 1,))
            self.assertEqual(row["rewards"], ((1, 50),))
        for stage_id, (standard_ids, conditions) in battle_stages.items():
            row = rules.MAINLINE_STAGES[stage_id]
            self.assertEqual(row["prerequisites"], (stage_id - 1,))
            self.assertEqual(row["star_conditions"], conditions)
            self.assertEqual(row["resurrection_cost"], 100)
            self.assertEqual(row["rewards"], ((1, 50), (2, 3000), (40103, 1), (40202, 5), (35003, 1)))
            self.assertEqual(prologue_rules.STAGES[stage_id]["standard_ids"], standard_ids)
        self.assertEqual(
            {ident: prologue_rules.TRIAL_HEROES[ident]["hero_config_id"]
             for ident in (103, 104, 301)},
            {103: 1084, 104: 1011, 301: 1019},
        )
        trial = prologue_rules.CHAPTER_FOUR_TRIAL_DATA["standard"]
        self.assertEqual({ident: trial[str(ident)]["hero_id"] for ident in (103, 104, 301)},
                         {103: 1084, 104: 1011, 301: 1019})
        self.assertEqual(
            rules.RULES_DOCUMENT["chapter_four_remaining_reference"]["contract_sha256"],
            "7fb47c6242c791721b87eb712daf17fb1db2f2000fdc3106e7f927c0a90d58f3",
        )

    def test_chapter_six_rules_rewards_and_template_slots_are_pinned(self):
        stage_ids = tuple(range(1010601, 1010614))
        battle_stages = {
            1010602: ((8,), (1, 1), (4, 120)),
            1010603: ((8,), (13,), (4, 120)),
            1010604: ((8,), (1, 1), (4, 120)),
            1010605: ((8,), (1, 1), (4, 120)),
            1010606: ((8,), (1, 1), (4, 150)),
            1010608: ((8,), (1, 1), (4, 120)),
            1010609: ((8,), (1, 1), (4, 120)),
            1010610: ((8,), (13,), (14, 2)),
            1010611: ((8,), (13,), (14, 2)),
            1010612: ((8,), (1, 1), (4, 150)),
            1010613: ((8,), (1, 1), (4, 150)),
        }
        story_stages = {1010601, 1010607}
        self.assertEqual(set(stage_ids), set(rules.MAINLINE_STAGES) & set(stage_ids))
        self.assertEqual(rules.STORY_STAGE_TO_CHAPTER[1010601], 10106)
        self.assertEqual(rules.STORY_STAGE_TO_CHAPTER[1010607], 10106)
        self.assertEqual(
            {stage: rules.MAINLINE_CHAPTER_PREREQUISITES[stage] for stage in stage_ids},
            {stage: (1030508,) for stage in stage_ids},
        )
        self.assertTrue(set(stage_ids) <= rules.LEGACY_MAINLINE_REPLAY_FALLBACKS)
        for stage_id in story_stages:
            row = rules.MAINLINE_STAGES[stage_id]
            self.assertEqual((row["cost"], row["user_exp"], row["hero_exp"], row["stars"]),
                             (0, 0, 0, 1))
        for stage_id, conditions in battle_stages.items():
            row = rules.MAINLINE_STAGES[stage_id]
            self.assertEqual(row["star_conditions"], conditions)
            self.assertEqual((row["cost"], row["user_exp"], row["stars"]), (40, 40, 3))
            self.assertEqual(prologue_rules.STAGES[stage_id]["star_conditions"], conditions)
        self.assertEqual(
            {stage: prologue_rules.STAGES[stage]["standard_ids"]
             for stage in (1010602, 1010603, 1010610, 1010611, 1010612, 1010613)},
            {1010602: (111, 113), 1010603: (111,), 1010610: (112,),
             1010611: (113,), 1010612: (113,), 1010613: (113, 115)},
        )
        self.assertEqual(
            {standard: prologue_rules.CHAPTER_SIX_TRIAL_DATA["standard"][str(standard)]["hero_id"]
             for standard in (111, 112, 113, 115)},
            {111: 1050, 112: 1058, 113: 1093, 115: 1099},
        )
        self.assertEqual(prologue_rules.CHAPTER_SIX_HYBRID_STAGES,
                         frozenset({1010602, 1010603, 1010610, 1010611, 1010612, 1010613}))
        self.assertEqual(prologue_rules.CHAPTER_SIX_OWNED_STAGES,
                         frozenset({1010604, 1010605, 1010606, 1010608, 1010609}))
        chapter_six_resurrection_stages = frozenset({
            1010602, 1010603, 1010610, 1010611, 1010612, 1010613,
        })
        self.assertEqual(story.CHAPTER_SIX_RESURRECTION_STAGES,
                         chapter_six_resurrection_stages)
        self.assertEqual(story.MISSING_RESURRECTION_ZERO_STAGES,
                         story.CHAPTER_FIVE_RESURRECTION_STAGES
                         | chapter_six_resurrection_stages
                         | story.CHAPTER_SEVEN_EIGHT_RESURRECTION_REPORT_STAGES
                         | story.CHAPTER_NINE_TEN_RESURRECTION_REPORT_STAGES
                         | story.CHAPTER_ELEVEN_RESURRECTION_REPORT_STAGES
                         | (story.RESURRECTION_REPORT_STAGES & rules.ordinary.BATTLES.keys()))
        self.assertEqual(
            rules.RULES_DOCUMENT["chapter_six_mainline_reference"]["catalog_sha256"],
            "39aec3f9110c9fbe542e15e88b89010df4b08349f2baf9c75d93a2a6472ca072",
        )
        self.assertIn("default to zero on structurally complete UDP reports",
                      rules.RULES_DOCUMENT["chapter_six_mainline_reference"]
                      ["resurrection_fee"]["missing_field"])
        chapter_six_scenes = {
            1010601: {"pre": (101060101,), "post": ()},
            1010602: {"pre": (101060201,), "post": ()},
            1010603: {"pre": (101060301,), "post": ()},
            1010604: {"pre": (101060401,), "post": ()},
            1010605: {"pre": (101060501,), "post": ()},
            1010606: {"pre": (101060601,), "post": ()},
            1010607: {"pre": (101060701,), "post": ()},
            1010608: {"pre": (101060801,), "post": ()},
            1010609: {"pre": (101060901,), "post": ()},
            1010610: {"pre": (101061001,), "post": ()},
            1010611: {"pre": (101061101,), "post": ()},
            1010612: {"pre": (101061201,), "post": (101061202,)},
            1010613: {"pre": (101061301,), "post": (101061302,)},
        }
        six_reference = rules.RULES_DOCUMENT["chapter_six_mainline_reference"]
        self.assertEqual(six_reference["story_triggers"], chapter_six_scenes)
        self.assertEqual(sum(len(row["pre"]) + len(row["post"])
                             for row in chapter_six_scenes.values()), 15)
        media_graph = json.loads((ROOT / "qa" / "upstream-20261109" / "v5_server"
                                  / "stage_story_media_graph.json").read_text(encoding="utf-8"))
        self.assertEqual(
            chapter_six_scenes,
            {stage_id: {
                "pre": tuple(media_graph[str(stage_id)]["pre_stories"]),
                "post": tuple(media_graph[str(stage_id)]["post_stories"]),
            } for stage_id in stage_ids if str(stage_id) in media_graph},
        )
        self.assertEqual(
            {story_id: stage_id for stage_id, row in chapter_six_scenes.items()
             for story_id in row["pre"] + row["post"]},
            {story_id: stage_id for story_id, stage_id in rules.MAINLINE_STORY_IDS.items()
             if 101060101 <= story_id <= 101061302},
        )
        self.assertEqual(
            {story_id: stage_id for story_id, stage_id in rules.POST_STORY_IDS.items()
             if 101060101 <= story_id <= 101061302},
            {101061202: 1010612, 101061302: 1010613},
        )
        self.assertEqual(six_reference["story_trigger_sources_sha256"], {
            "pc_StoryCfg.lua.bytes": "629ac69017af15601d4d80b407242a460e11069ea345a450c6a8ef5d280cacd5",
            "pc_StoryTriggerCfg.lua.bytes": "368093b9aafeb9aa7c97bbbb3917ff1affaf5f3370a4c3a507c28eccbdd501a8",
            "apc_stage_story_triggers.json": "b7f3b16205eff5a52bd9f539e820a44562bc7cf9249d07d569208cd332b1422a",
            "apc_stage_story_media_graph.json": "9eae41698b595fa9921b8eccb047fa8203833473a5cb10772d42782f61c37dd4",
        })
        resurrection_policy = story.RULES_DOCUMENT["mainline_policy"]["resurrection_policy"]
        self.assertTrue(all(
            "Chapter 6 ordinary battle UDP report" in resurrection_policy[stage_id]
            ["missing_report_field"]
            for stage_id in chapter_six_resurrection_stages
        ))
        self.assertEqual(rules.RULES_DOCUMENT["chapter_six_mainline_reference"]["reward_inventory_sources"], {
            1: 15009, 2: 15009, 40102: 17009, 40103: 17009, 40202: 17009, 35004: 17009,
        })
        self.assertEqual(
            story.battle_stars(1, 120_000, 1, stage_id=1010602, resurrect_times=1),
            [{"star_id": 101, "now_progress": 1, "need_progress": 1, "is_achieve": 1},
             {"star_id": 102, "now_progress": 1, "need_progress": 1, "is_achieve": 1},
             {"star_id": 103, "now_progress": 1, "need_progress": 1, "is_achieve": 1}],
        )
        self.assertEqual([row["is_achieve"] for row in story.battle_stars(
            1, 120_000, 0, stage_id=1010603, resurrect_times=1)], [1, 0, 1])
        self.assertEqual([row["is_achieve"] for row in story.battle_stars(
            1, 120_000, 0, stage_id=1010610, resurrect_times=3)], [1, 0, 0])
        self.assertEqual([row["is_achieve"] for row in story.battle_stars(
            3, 120_000, 0, stage_id=1010610, resurrect_times=0)], [0, 0, 0])
        self.assertEqual(
            {1010602, 1010603, 1010610, 1010611, 1010612, 1010613}
            & story.RESURRECTION_STAGES,
            {1010602, 1010603, 1010610, 1010611, 1010612, 1010613},
        )

    def test_chapter_seven_eight_rules_rewards_slots_and_story_phases_match_pins(self):
        evidence_path = ROOT / "qa" / "resume-20261118" / "chapter-seven-eight-evidence.json"
        evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
        self.assertEqual(
            prologue_rules.SOURCE_SHA256["qa/resume-20261118/chapter-seven-eight-evidence.json"],
            __import__("hashlib").sha256(evidence_path.read_bytes()).hexdigest(),
        )
        self.assertEqual(set(prologue_rules.CHAPTER_SEVEN_EIGHT_BATTLE_RULES),
                         set(range(1010701, 1010711)) | set(range(1010801, 1010811)))
        expected_all_stages = set(range(1010701, 1010711)) | set(range(1010801, 1010812))
        self.assertEqual(set(rules.CHAPTER_SEVEN_EIGHT_MAINLINE_STAGES), expected_all_stages)
        self.assertTrue(expected_all_stages <= rules.LEGACY_MAINLINE_REPLAY_FALLBACKS)
        self.assertEqual(
            {stage_id: rules.MAINLINE_CHAPTER_PREREQUISITES[stage_id]
             for stage_id in range(1010701, 1010711)},
            {stage_id: (1010613,) for stage_id in range(1010701, 1010711)},
        )
        self.assertEqual(
            {stage_id: rules.MAINLINE_CHAPTER_PREREQUISITES[stage_id]
             for stage_id in range(1010801, 1010812)},
            {stage_id: (1010710,) for stage_id in range(1010801, 1010812)},
        )

        expected_scenes = {}
        for chapter in evidence["chapters"]:
            self.assertEqual(chapter["chapter"], 10107 if chapter is evidence["chapters"][0] else 10108)
            for row in chapter["stages"]:
                stage_id = row["stage"]
                expected_scenes[stage_id] = {
                    "pre": tuple(row["stories"]["pre"]),
                    "post": tuple(row["stories"]["post"]),
                }
                self.assertEqual(
                    rules.MAINLINE_STAGES[stage_id]["rewards"],
                    tuple((reward[0], reward[1]) for reward in row["first_clear_fixed_rows"]),
                )
                self.assertEqual(
                    rules.MAINLINE_STAGES[stage_id]["stars"], len(row["star_tests"]),
                )
                if row["revive"]:
                    self.assertEqual(rules.MAINLINE_STAGES[stage_id]["resurrection_cost"],
                                     row["revive"][1])
                else:
                    self.assertNotIn("resurrection_cost", rules.MAINLINE_STAGES[stage_id])
                if row["tag"] != 2:
                    fixed_ids = tuple(slot[1] for slot in row["team_slots"] if slot[0])
                    self.assertEqual(prologue_rules.STAGES[stage_id]["standard_ids"], fixed_ids)
                    self.assertEqual(prologue_rules.STAGES[stage_id]["star_conditions"],
                                     tuple(tuple(test) for test in row["star_tests"]))

        chapter_ref = rules.RULES_DOCUMENT["chapter_seven_eight_mainline_reference"]
        self.assertEqual(chapter_ref["story_triggers"], expected_scenes)
        self.assertEqual(chapter_ref["chapters"][10107]["chest_stars"], [9, 15, 28])
        self.assertEqual(chapter_ref["chapters"][10108]["chest_stars"], [9, 18, 31])
        trigger_path = ROOT / "qa" / "upstream-20261109" / "v5_server" / "stage_story_triggers.json"
        graph_path = ROOT / "qa" / "upstream-20261109" / "v5_server" / "stage_story_media_graph.json"
        triggers = json.loads(trigger_path.read_text(encoding="utf-8"))
        graph = json.loads(graph_path.read_text(encoding="utf-8"))
        for stage_id, phase in expected_scenes.items():
            self.assertEqual(triggers.get(str(stage_id), []), list(phase["pre"] + phase["post"]))
            if phase["pre"] or phase["post"]:
                self.assertEqual(tuple(graph[str(stage_id)]["pre_stories"]), phase["pre"])
                self.assertEqual(tuple(graph[str(stage_id)]["post_stories"]), phase["post"])
        self.assertEqual(sum(len(row["pre"]) + len(row["post"])
                             for row in expected_scenes.values()), 18)
        self.assertEqual(
            {story_id: stage_id for stage_id, row in expected_scenes.items()
             for story_id in row["pre"] + row["post"]},
            {story_id: stage_id for story_id, stage_id in rules.MAINLINE_STORY_IDS.items()
             if 101070101 <= story_id <= 101081101},
        )
        self.assertEqual(
            {story_id: stage_id for story_id, stage_id in rules.POST_STORY_IDS.items()
             if 101070101 <= story_id <= 101081101},
            {101070502: 1010705, 101071002: 1010710, 101080702: 1010807},
        )
        self.assertIn(1010811, story.LEGACY_MAINLINE_STORY_REPLAY_FALLBACKS)

    def test_chapter_nine_ten_rows_follow_evidence_triggers_rewards_and_replay_rules(self):
        evidence_path = ROOT / "qa" / "resume-20261118" / "chapter-nine-ten-evidence.json"
        evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
        self.assertEqual(
            prologue_rules.SOURCE_SHA256["qa/resume-20261118/chapter-nine-ten-evidence.json"],
            __import__("hashlib").sha256(evidence_path.read_bytes()).hexdigest(),
        )
        expected_ids = set(range(1010901, 1010913)) | set(range(1011001, 1011020))
        self.assertEqual(set(rules.CHAPTER_NINE_TEN_MAINLINE_STAGES), expected_ids)
        self.assertTrue(expected_ids <= rules.LEGACY_MAINLINE_REPLAY_FALLBACKS)
        expected_scenes = {}
        expected_fee_stages = set()
        expected_report_stages = set()
        for chapter_row in evidence["chapters"]:
            chapter_id = chapter_row["chapter"]
            prior_terminal = 1010811 if chapter_id == 10109 else 1010912
            first_stage = 1010901 if chapter_id == 10109 else 1011001
            self.assertEqual(
                rules.MAINLINE_CHAPTER_PREREQUISITES[first_stage], (prior_terminal,),
            )
            for source in chapter_row["stages"]:
                stage_id = source["stage"]
                stage_rule = rules.MAINLINE_STAGES[stage_id]
                self.assertEqual(stage_rule["cost"], source["economy"]["cost"])
                self.assertEqual(stage_rule["user_exp"], source["economy"]["user_exp"])
                self.assertEqual(stage_rule["hero_exp"], source["economy"]["hero_exp"])
                self.assertEqual(stage_rule["prerequisites"], tuple(source["pre"]))
                self.assertEqual(stage_rule["stars"], len(source["star_tests"]))
                self.assertEqual(stage_rule["drop_lib_id"], source["drop_library"])
                self.assertEqual(
                    stage_rule["rewards"],
                    tuple((row[0], row[1]) for row in source["first_clear_fixed_rows"]),
                )
                if source["revive"]:
                    self.assertEqual(stage_rule.get("resurrection_cost", 0), source["revive"][1])
                    if source["revive"][1] > 0:
                        expected_fee_stages.add(stage_id)
                else:
                    self.assertNotIn("resurrection_cost", stage_rule)
                if (source["revive"] or any(test[0] in (13, 14)
                                             for test in source["star_tests"])):
                    expected_report_stages.add(stage_id)
                if source["tag"] != 2:
                    expected_fixed = tuple(slot[1] for slot in source["team_slots"] if slot[0])
                    self.assertEqual(prologue_rules.STAGES[stage_id]["standard_ids"], expected_fixed)
                    self.assertEqual(
                        prologue_rules.CHAPTER_NINE_TEN_OPEN_SLOTS[stage_id],
                        sum(hero_id == 0 and template_id == 1
                            for hero_id, template_id in source["team_slots"]),
                    )
                    self.assertEqual(
                        prologue_rules.STAGES[stage_id]["star_conditions"],
                        tuple(tuple(test) for test in source["star_tests"]),
                    )
                expected_scenes[stage_id] = {
                    "pre": tuple(source["stories"]["pre"]),
                    "post": tuple(source["stories"]["post"]),
                }
        chapter_ref = rules.RULES_DOCUMENT["chapter_nine_ten_mainline_reference"]
        self.assertEqual(
            prologue_rules.RULES_DOCUMENT["chapter_nine_ten_entry_evidence"][
                "hybrid_owned_validation"],
            "fixed trial combo/Mimir/chips are checked against the configured entry; optional owned heroes still use the standard ownership, equipment, and owned-loadout checks with neutral formation fields so the fixed trial loadout is not treated as the account's saved formation",
        )
        self.assertEqual(chapter_ref["story_triggers"], expected_scenes)
        self.assertEqual(chapter_ref["chapters"][10109]["chest_stars"], [9, 18, 32])
        self.assertEqual(chapter_ref["chapters"][10110]["chest_stars"], [13, 26, 51])
        expected_story_map = {
            story_id: stage_id for stage_id, phase in expected_scenes.items()
            for story_id in phase["pre"] + phase["post"]
        }
        self.assertEqual(
            {story_id: stage_id for story_id, stage_id in rules.MAINLINE_STORY_IDS.items()
             if stage_id in expected_ids},
            expected_story_map,
        )
        self.assertEqual(
            rules.CHAPTER_NINE_TEN_STORY_TRIGGER_PARAMETERS[101091002], (1,),
        )
        self.assertEqual(chapter_ref["story_trigger_parameters"][101091002], (1,))
        self.assertEqual(story.RESURRECTION_STAGES & set(range(1010901, 1011020)), expected_fee_stages)
        self.assertEqual(story.RESURRECTION_REPORT_STAGES & set(range(1010901, 1011020)), expected_report_stages)
        self.assertNotIn(1011011, story.RESURRECTION_STAGES)
        self.assertIn(1011011, story.RESURRECTION_REPORT_STAGES)
        self.assertIn(1011011, story.MISSING_RESURRECTION_ZERO_STAGES)
        self.assertEqual(
            [row["is_achieve"] for row in story.battle_stars(
                1, 80_000, 0, stage_id=1011011, resurrect_times=1,
            )],
            [1, 1, 1],
        )
        self.assertEqual(
            [row["is_achieve"] for row in story.battle_stars(
                1, 80_000, 0, stage_id=1011011, resurrect_times=2,
            )],
            [1, 0, 1],
        )

    def test_resurrection_count_stars_do_not_depend_on_fee_configuration(self):
        for stage_id in (1010709, 1010809):
            with self.subTest(stage_id=stage_id):
                if stage_id == 1010709:
                    self.assertNotIn("resurrection_cost", rules.MAINLINE_STAGES[stage_id])
                    self.assertNotIn(stage_id, story.RESURRECTION_STAGES)
                else:
                    self.assertEqual(rules.MAINLINE_STAGES[stage_id]["resurrection_cost"], 100)
                    self.assertIn(stage_id, story.RESURRECTION_STAGES)
                self.assertIn(stage_id, story.RESURRECTION_REPORT_STAGES)
                self.assertEqual([row["is_achieve"] for row in story.battle_stars(
                    1, 120_000, 0, stage_id=stage_id, resurrect_times=0)], [1, 1, 1])
                self.assertEqual([row["is_achieve"] for row in story.battle_stars(
                    1, 120_000, 0, stage_id=stage_id, resurrect_times=1)], [1, 0, 1])
                clear_rows = ([{"id": 1010613, "clear_times": 1, "star_list": [1, 1, 1]},
                               {"id": 1010708, "clear_times": 1, "star_list": [1, 1, 1]}]
                              if stage_id == 1010709 else
                              [{"id": 1010710, "clear_times": 1, "star_list": [1, 1, 1]},
                               {"id": 1010808, "clear_times": 1, "star_list": [1, 1, 1]}])
                values = _values(clear_rows)
                self.assertIsNone(story.make_mainline_transaction(
                    values, stage_id, 7, 1, 120_000, 0, 100, resurrect_times=None,
                ))
                tx = story.make_mainline_transaction(
                    values, stage_id, 7, 1, 120_000, 0, 100,
                    hero_ids=(1095,), resurrect_times=1,
                )
                self.assertEqual(tx["request"]["resurrect_times"], 1)

    def test_replay_increments_only_clear_times_and_preserves_stars_and_extensions(self):
        values = _values()
        own = {"untouched": [1, 2]}
        balances, sources = {2: 90}, {2: 15009}
        original = (deepcopy(values), deepcopy(own), deepcopy(balances), deepcopy(sources))
        first = _transaction(_FIRST_STAGE, battle_id=55, timestamp=100)
        second = _transaction(_SECOND_STAGE, battle_id=56, timestamp=101)
        tx_snapshot = deepcopy(first)

        projector = story.Projector(values)
        self.assertEqual(projector.apply(first, own, values, balances, sources), [])
        self.assertEqual(projector.apply(second, own, values, balances, sources), [])
        rendered = projector.render_into({})
        progress = {row["id"]: row for row in rendered[24009]["user_chapter_list"]}
        self.assertEqual(progress[_FIRST_STAGE]["clear_times"], 3)
        self.assertEqual(progress[_FIRST_STAGE]["star_list"], [101])
        self.assertEqual(progress[_FIRST_STAGE]["extension"], {"keep": True})
        self.assertEqual(progress[_SECOND_STAGE]["clear_times"], 2)
        self.assertEqual(progress[_SECOND_STAGE]["star_list"], [101, 103])
        self.assertEqual(progress[1030101]["clear_times"], 1)
        self.assertEqual(rendered[24009]["provider_extension"], {"preserve": ["opaque", 7]})
        self.assertEqual(values, original[0])
        self.assertEqual(own, original[1])
        self.assertEqual(balances, original[2])
        self.assertEqual(sources, original[3])
        self.assertEqual(first, tx_snapshot)

        rendered[24009]["user_chapter_list"][0]["star_list"].clear()
        self.assertEqual(projector.render_into({})[24009]["user_chapter_list"][0]["star_list"], [101])

    def test_preview_is_detached_and_returns_no_cost_or_refund(self):
        values = _values()
        own = {"preserve": [3]}
        projector = story.Projector(values)
        transaction = _transaction(_FIRST_STAGE, battle_id=57, timestamp=102)
        trial, own_candidate, costs, refunds = projector.preview(transaction, own, values)

        self.assertEqual(costs, {})
        self.assertEqual(refunds, {})
        self.assertEqual(own_candidate, own)
        self.assertIsNot(own_candidate, own)
        self.assertEqual(
            trial.render_into({})[24009]["user_chapter_list"][0]["clear_times"], 3,
        )
        self.assertEqual(projector.render_into({})[24009]["user_chapter_list"][0]["clear_times"], 2)
        self.assertEqual(values, _values())

    def test_shared_preview_matches_public_and_preserves_projector(self):
        values = _values()
        own = {"preserve": [3]}
        projector = story.Projector(values)
        projector._settled_battles[42] = ("previous", 1, 100)
        before = deepcopy((projector.__dict__, own, values))
        transaction = _transaction(_FIRST_STAGE, battle_id=57, timestamp=102)
        public = projector.preview(transaction, own, values)
        shared = projector.preview(transaction, own, values, shared=True)
        self.assertEqual(public[0].__dict__, shared[0].__dict__)
        self.assertEqual(public[1:], shared[1:])
        self.assertEqual((projector.__dict__, own, values), before)
        public[1]["preserve"].append(4)
        public[0]._provider["provider_extension"]["preserve"].append(9)
        self.assertEqual((projector.__dict__, own, values), before)
        with self.assertRaisesRegex(ValueError, "battle-duplicate"):
            shared[0].preview(transaction, own, values, shared=True)
        self.assertEqual((projector.__dict__, own, values), before)

    def test_uncompleted_activity_and_non_story_targets_are_rejected(self):
        values = _values()
        for stage_id in (1010603, 2010101, 3070120):
            with self.subTest(stage_id=stage_id):
                self.assertNotIn(stage_id, story.allowed_targets(values)["chapter_story_replay"])
                transaction = story.make_transaction(stage_id, 60, 100)
                self.assertIsNone(transaction)

        self.assertNotIn(1010503, story.allowed_targets(values)["chapter_story_replay"])
        tx = _transaction(1010503, battle_id=61, timestamp=100)
        projector = story.Projector(values)
        with self.assertRaisesRegex(ValueError, "stage-not-cleared"):
            projector.apply(tx, {}, values, {}, {})
        self.assertEqual(values, _values())
        self.assertEqual(projector.render_into({}), {24009: values[24009]})

    def test_duplicate_progress_row_and_clear_overflow_fail_closed(self):
        duplicated = _values([
            {"id": _FIRST_STAGE, "clear_times": 1, "star_list": [101]},
            {"id": _FIRST_STAGE, "clear_times": 1, "star_list": [101]},
        ])
        self.assertNotIn(_FIRST_STAGE, story.allowed_targets(duplicated)["chapter_story_replay"])
        with self.assertRaisesRegex(ValueError, "progress-not-unique"):
            story.Projector(duplicated).apply(_transaction(), {}, duplicated, {}, {})

        overflowing = _values([
            {"id": _FIRST_STAGE, "clear_times": _CLEAR, "star_list": [101]},
        ])
        self.assertNotIn(_FIRST_STAGE, story.allowed_targets(overflowing)["chapter_story_replay"])
        projector = story.Projector(overflowing)
        with self.assertRaisesRegex(ValueError, "clear-times-overflow"):
            projector.apply(_transaction(), {}, overflowing, {}, {})
        self.assertEqual(overflowing[24009]["user_chapter_list"][0]["clear_times"], _CLEAR)
        self.assertEqual(projector.render_into({}), {24009: overflowing[24009]})

    def test_battle_id_duplicate_and_conflict_are_rejected_without_mutation(self):
        values = _values()
        projector = story.Projector(values)
        first = _transaction(_FIRST_STAGE, battle_id=70, timestamp=100)
        projector.apply(first, {}, values, {}, {})
        before = projector.render_into({})
        with self.assertRaisesRegex(ValueError, "battle-duplicate"):
            projector.apply(first, {}, values, {}, {})
        self.assertEqual(projector.render_into({}), before)

        conflict = _transaction(_SECOND_STAGE, battle_id=70, timestamp=100)
        with self.assertRaisesRegex(ValueError, "battle-conflict"):
            projector.apply(conflict, {}, values, {}, {})
        self.assertEqual(projector.render_into({}), before)

    def test_invalid_uints_and_intent_fields_are_rejected(self):
        for stage_id, battle_id, timestamp in (
            (True, 1, 100), (_FIRST_STAGE, True, 100),
            (_FIRST_STAGE, 0, 100), (_FIRST_STAGE, 1, 0),
            (_FIRST_STAGE, 0x1_0000_0000_0000_0000, 100),
        ):
            with self.subTest(stage_id=stage_id, battle_id=battle_id, timestamp=timestamp):
                self.assertIsNone(story.make_transaction(stage_id, battle_id, timestamp))
        malformed = _transaction()
        malformed["items"] = [{"id": 2, "num": 1}]
        with self.assertRaisesRegex(ValueError, "intent-invalid"):
            story.validate_intent(malformed)


def _battle_values(rows=None, *, total_exp=1000, fatigue_time=100):
    return {
        24009: {
            "user_chapter_list": deepcopy(rows if rows is not None else []),
            "provider_extension": {"keep": True},
        },
        15009: {
            "last_fatigue_recover_time": fatigue_time,
            "currency_list": [{"id": 4, "num": 100}],
            "provider_extension": ["retain"],
        },
        23009: {"total_exp": total_exp, "extension": "retain"},
        14009: {"untouched": True},
    }


def _battle_transaction(stage_id=1030001, battle_id=1, timestamp=101,
                        *, outcome=1, elapsed_ms=45_000, dead_count=0):
    transaction = story.make_battle_transaction(
        stage_id, battle_id, outcome, elapsed_ms, dead_count, timestamp,
    )
    if transaction is None:
        raise AssertionError("valid prologue battle transaction was rejected")
    return transaction


class PrologueBattleProjectionTests(unittest.TestCase):
    def test_shared_battle_preview_matches_public_and_rejects_without_mutation(self):
        values = _battle_values()
        own = {"keep": [1]}
        projector = story.Projector(values)
        tx = _battle_transaction()
        before = deepcopy((projector.__dict__, own, values))
        public = projector.preview(tx, own, values)
        shared = projector.preview(tx, own, values, shared=True)
        self.assertEqual(public[0].__dict__, shared[0].__dict__)
        self.assertEqual(public[1:], shared[1:])
        self.assertEqual((projector.__dict__, own, values), before)
        public[0]._fatigue_provider["provider_extension"].append("changed")
        public[1]["keep"].append(2)
        self.assertEqual((projector.__dict__, own, values), before)
        with self.assertRaisesRegex(ValueError, "fatigue-insufficient"):
            projector.apply(tx, own, values, {4: 0}, {4: 15009})
        self.assertEqual((projector.__dict__, own, values), before)

    def test_acl_is_static_but_dynamic_entry_checks_prerequisites_and_missing_rows(self):
        values = _battle_values()
        from v5_server.business.h08_chapter19_map import TRIAL_STAGES, OWNED_STAGES
        from v5_server.business.h08_chapter_v2_map import TRIAL_STAGES as V2_TRIAL_STAGES, OWNED_STAGES as V2_OWNED_STAGES
        self.assertEqual(set(prologue_rules.STAGES), {
            1030001, 1030002, 1030003, 1030004, 1030005, 1030006, 1030007, 1030108, 1030109,
            1030203, 1030206, 1030303, 1030304, 1030305,
            1030401, 1030402, 1030404, 1030405, 1030408, 1030409, 1030410, 1030411, 1030412,
            1030501, 1030503, 1030504, 1030505, 1030506, 1030507,
        } | set(TRIAL_STAGES) | OWNED_STAGES | set(V2_TRIAL_STAGES) | V2_OWNED_STAGES
            | prologue_rules.EMPTY_TEAM_STAGES
            | set(prologue_rules.CHAPTER_SIX_OWNED_STAGES)
            | set(prologue_rules.CHAPTER_SIX_HYBRID_STAGES)
            | set(prologue_rules.CHAPTER_SEVEN_EIGHT_OWNED_STAGES)
            | set(prologue_rules.CHAPTER_SEVEN_EIGHT_HYBRID_STAGES)
            | set(prologue_rules.CHAPTER_NINE_TEN_BATTLE_RULES)
            | set(prologue_rules.CHAPTER_ELEVEN_BATTLE_RULES)
            | set(rules.ordinary.BATTLES))
        self.assertEqual(story.allowed_targets(values)["chapter_battle"], {
            1030001, 1030002, 1030003, 1030004, 1030005, 1030006,
        })
        self.assertTrue(story.can_enter_battle(values, 1030001))
        self.assertFalse(story.can_enter_battle(values, 1030002))
        self.assertEqual(story.battle_progress(values[24009], 1030001), {
            "id": 1030001, "clear_times": 0, "star_list": [0, 0, 0],
        })
        self.assertEqual(story.battle_progress(values[24009], 1030002), {
            "id": 1030002, "clear_times": 0, "star_list": [0, 0, 0],
        })

        projector = story.Projector(values)
        own = {"keep": [1]}
        balances, sources = {4: 100}, {4: 15009}
        self.assertEqual(projector.apply(_battle_transaction(), own, values,
                                         balances, sources), [])
        self.assertEqual(balances, {4: 90})
        self.assertEqual(sources, {4: 15009})
        self.assertEqual(own, {"keep": [1]})

        projected = projector.render_into({})
        progress = projected[24009]["user_chapter_list"]
        self.assertEqual(progress, [{
            "id": 1030001, "clear_times": 1, "star_list": [1, 1, 1],
        }])
        self.assertEqual(projected[24009]["provider_extension"], {"keep": True})
        self.assertEqual(projected[15009]["last_fatigue_recover_time"], 101)
        self.assertEqual(projected[15009]["provider_extension"], ["retain"])
        self.assertTrue(story.can_enter_battle(projected, 1030002))

        second = _battle_transaction(1030002, battle_id=2, timestamp=102)
        self.assertEqual(projector.apply(second, own, values, balances, sources), [])
        after = projector.render_into({})
        rows = {row["id"]: row for row in after[24009]["user_chapter_list"]}
        self.assertEqual(rows[1030001]["clear_times"], 1)
        self.assertEqual(rows[1030002]["clear_times"], 1)
        self.assertEqual(rows[1030002]["star_list"], [1, 1, 1])
        self.assertEqual(balances, {4: 80})
        self.assertEqual(values[24009]["user_chapter_list"], [])

    def test_chapter_three_story_reads_only_a_validated_existing_unimplemented_prerequisite(self):
        self.assertEqual(rules.MAINLINE_STAGES[1030306], {
            "prerequisites": (1030305,), "cost": 0, "user_exp": 0,
            "hero_exp": 0, "stars": 1, "seconds": 0, "rewards": ((1, 50),),
        })
        values = _battle_values()
        self.assertIn(1030306, story.allowed_targets(values)["chapter_mainline_clear"])
        self.assertIn(1030305, story.allowed_targets(values)["chapter_mainline_clear"])
        self.assertEqual(story.battle_progress(values[24009], 1030305), {
            "id": 1030305, "clear_times": 0, "star_list": [0, 0, 0],
        })
        self.assertFalse(story.can_enter_battle(values, 1030305))
        self.assertFalse(story.can_enter_battle(values, 1030306))

        values[24009]["user_chapter_list"] = [
            {"id": 1030206, "clear_times": 1, "star_list": [1, 1, 1]},
            {"id": 1030303, "clear_times": 1, "star_list": [1, 1, 1]},
            {"id": 1030304, "clear_times": 1, "star_list": [1, 1, 1]},
            {"id": 1030305, "clear_times": 0, "star_list": [0, 0, 0]},
        ]
        self.assertTrue(story.can_enter_battle(values, 1030305))
        values[24009]["user_chapter_list"][-1]["clear_times"] = 0
        self.assertFalse(story.can_enter_battle(values, 1030306))
        values[24009]["user_chapter_list"][0]["clear_times"] = 1
        values[24009]["user_chapter_list"][-1]["clear_times"] = 1
        before = deepcopy(values)
        self.assertTrue(story.can_enter_battle(values, 1030306))
        self.assertEqual(values, before)

        malformed_rows = (
            [
                {"id": 1030305, "clear_times": 1, "star_list": [1, 1, 1]},
                {"id": 1030305, "clear_times": 1, "star_list": [1, 1, 1]},
            ],
            [{"id": 1030305, "clear_times": 1, "star_list": [1, 1, 2]}],
            [{"id": 1030305, "clear_times": 1, "star_list": [1, 1]}],
            [{"id": 1030305, "clear_times": True, "star_list": [1, 1, 1]}],
        )
        for rows in malformed_rows:
            with self.subTest(rows=rows):
                self.assertFalse(story.can_enter_battle(_battle_values(rows), 1030306))

    def test_existing_flags_are_monotonic_and_repeated_success_is_allowed(self):
        values = _battle_values([{
            "id": 1030001, "clear_times": 1, "star_list": [0, 1, 0],
            "stage_extension": {"keep": 7},
        }])
        self.assertTrue(story.can_enter_battle(values, 1030001))
        self.assertTrue(story.can_enter_battle(values, 1030002))

        projector = story.Projector(values)
        balances, sources = {4: 100}, {4: 15009}
        projector.apply(_battle_transaction(battle_id=3), {}, values, balances, sources)
        row = projector.render_into({})[24009]["user_chapter_list"][0]
        self.assertEqual(row["clear_times"], 2)
        self.assertEqual(row["star_list"], [1, 1, 1])
        self.assertEqual(row["stage_extension"], {"keep": 7})

    def test_invalid_or_locked_targets_and_duplicate_rows_fail_closed(self):
        values = _battle_values()
        self.assertFalse(story.can_enter_battle({}, 1030001))
        self.assertFalse(story.can_enter_battle(values, 9999999))
        duplicate = _battle_values([
            {"id": 1030001, "clear_times": 0, "star_list": [0, 0, 0]},
            {"id": 1030001, "clear_times": 0, "star_list": [0, 0, 0]},
        ])
        self.assertEqual(story.allowed_targets(duplicate)["chapter_battle"], {
            1030001, 1030002, 1030003, 1030004, 1030005, 1030006,
        })
        self.assertFalse(story.can_enter_battle(duplicate, 1030001))
        with self.assertRaisesRegex(ValueError, "stage-locked-or-invalid"):
            story.Projector(duplicate).apply(
                _battle_transaction(), {}, duplicate, {4: 100}, {4: 15009},
            )
        self.assertIsNone(story.make_battle_transaction(
            1030001, 1, 3, 1000, 0, 101,
        ))

    def test_battle_stars_match_observed_success_quit_and_thresholds(self):
        success = story.battle_stars(1, 45_999, 1)
        self.assertEqual(success, [
            {"star_id": 101, "now_progress": 1, "need_progress": 1, "is_achieve": 1},
            {"star_id": 102, "now_progress": 1, "need_progress": 1, "is_achieve": 1},
            {"star_id": 103, "now_progress": 45, "need_progress": 300, "is_achieve": 1},
        ])
        quit_result = story.battle_stars(3, 301_000, 2)
        self.assertEqual([row["is_achieve"] for row in quit_result], [0, 0, 0])
        failed_but_fast = story.battle_stars(3, 1_000, 0)
        self.assertEqual(failed_but_fast[0]["is_achieve"], 0)
        self.assertEqual(failed_but_fast[1]["is_achieve"], 1)
        self.assertEqual(failed_but_fast[2]["is_achieve"], 1)
        with self.assertRaisesRegex(ValueError, "battle-report-invalid"):
            story.battle_stars(True, 1000, 0)

    def test_cost_refund_and_provider_changes_are_atomic(self):
        values = _battle_values(total_exp=0)
        transaction = _battle_transaction()
        self.assertEqual(story.account_experience_reward(transaction), 20)
        self.assertEqual(story.task_progress(transaction, {}), {
            task_id: 10 for task_id in (6007, 6009, 71003, 81005, 81007, 81008, 100012)
        })
        self.assertEqual(story.account_experience_reward(_transaction()), 0)
        projector = story.Projector(values)
        trial, _own, costs, refunds = projector.preview(transaction, {}, values)
        self.assertEqual(costs, {4: 10})
        self.assertEqual(refunds, {4: 30})
        self.assertNotEqual(trial.render_into({})[24009], values[24009])
        self.assertEqual(projector.render_into({})[24009], values[24009])

        balances, sources = {4: 50}, {4: 15009}
        reward_rows = projector.apply(transaction, {}, values, balances, sources)
        self.assertEqual(reward_rows, [{"id": 4, "num": 30}])
        self.assertEqual(balances, {4: 70})
        self.assertEqual(projector.render_into({})[15009]["last_fatigue_recover_time"], 101)

        for initial_balance, message in ((9, "fatigue-insufficient"),
                                         (_CLEAR, "fatigue-overflow")):
            with self.subTest(initial_balance=initial_balance):
                failing = story.Projector(values)
                wallet, source_map = {4: initial_balance}, {4: 15009}
                snapshot = (deepcopy(wallet), deepcopy(source_map), failing.render_into({}))
                with self.assertRaisesRegex(ValueError, message):
                    failing.apply(transaction, {}, values, wallet, source_map)
                self.assertEqual((wallet, source_map, failing.render_into({})), snapshot)

    def test_duplicate_battle_id_and_invalid_inventory_source_are_rejected(self):
        values = _battle_values()
        projector = story.Projector(values)
        transaction = _battle_transaction()
        projector.apply(transaction, {}, values, {4: 100}, {4: 15009})
        before = projector.render_into({})
        with self.assertRaisesRegex(ValueError, "battle-duplicate"):
            projector.apply(transaction, {}, values, {4: 100}, {4: 15009})
        self.assertEqual(projector.render_into({}), before)

        invalid = story.Projector(values)
        wallet, sources = {4: 100}, {4: 17009}
        with self.assertRaisesRegex(ValueError, "fatigue-source-invalid"):
            invalid.apply(transaction, {}, values, wallet, sources)
        self.assertEqual(wallet, {4: 100})
        self.assertEqual(sources, {4: 17009})
        self.assertEqual(invalid.render_into({})[24009], values[24009])


if __name__ == "__main__":
    unittest.main()
