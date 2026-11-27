"""Frozen rules for replaying cleared, zero-cost main-story cutscenes."""
from __future__ import annotations

from hashlib import sha256
import json
from v5_server.business import h09_chapter_empty_team as empty_team
from v5_server.business import h08_prologue_rules as prologue_rules
from v5_server.business.h08_chapter_eleven_rules import CHAPTER_ELEVEN_DATA


SOURCE_SHA256 = {
    "BattleChapterStageCfg.lua.bytes": "e8c15891bc027d64515e479409e8c3a99bef7c061f09d518c56ba9d05a42cecb",
    "ChapterCfg.lua.bytes": "858712a01355e8b64b3dd5e4f4f14f300104000ec65c505793753b53a6024743",
    "DropCfg.lua.bytes": "473c21357f3360dce8a88a5c871867cb0353071fd62001570bef185845846e14",
    "HeroStarUpTemplateCfg.lua.bytes": "71f0b1c79c1c40cdddac4baff952c76dd1675ab5750d6f58655cdbfdbc10ee94",
    "ItemCfg.lua.bytes": "dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09",
    "WeaponServantData.lua.bytes": "e358a889e70e9a3b5bde6c76a18a9b281a6adde6e18e42a8afd65872069a3214",
    "ServantAction.lua.bytes": "37c478c466af2e15eae47bb540fb36bc34cf5e74ffa50672754751fbeae0a895",
    "BattleInstance.lua.bytes": "a765b8a07c772c0ff13ae570c5be4f45869f47d69b66d7f18a1598b902d497d3",
    "BattleBaseStageTemplate.lua.bytes": "3caa64ce83892c9ed3f0779c4a042f2432bc75f04d3e97fa9831160dd5da38e8",
    "BattleChapterStageTemplate.lua.bytes": "0e9ea8009e3356b155bf9d3617087f110de91a8a46985cda4a031aaba44c64c5",
    "HeroTools.lua.bytes": "7116103716b455f65a77ce0a7a6d9b3157e5c07447425ba148d7d23829ec6d30",
    "HeroBreakCfg.lua.bytes": "cb74a4721e9fce4c1637e9e445b8ebaa6a252e0f90d64be597d2c4f74d882cb8",
    "GameLevelSetting.lua.bytes": "abb05af2e7541892f47d399b9a0ea383a044c3adb2ad52c54399d639ced0a4b6",
    "ChapterTools.lua.traces.json": "439135bd9cfb2a11e111ed258d173e2bac8b8ebb2db2f7ffbb7aa6fa328835c0",
    "StoryCfg.lua.bytes": "629ac69017af15601d4d80b407242a460e11069ea345a450c6a8ef5d280cacd5",
    "StoryTriggerCfg.lua.bytes": "368093b9aafeb9aa7c97bbbb3917ff1affaf5f3370a4c3a507c28eccbdd501a8",
    "qa/resume-20261118/chapter-seven-eight-evidence.json": "a217606aa812f5a1851a797809da642d060947342b12750ec0ea1f4750b9e417",
    "APC-5.0.5-v5_server/trial_system_data.json": "f24d2eedbc954e9a19f3c6b764ad86321b5e7e43b265e7d7ffc2755064754a80",
    "APC-5.0.5-v5_server/stage_info_cfg.json": "a258599c7f49059afc475de01423b71a10d8b64783dcd53e1807afc7e11ab4c7",
    "APC-5.0.5-v5_server/stage_first_clear_rewards.json": "84f61faf085c327e9a1f2b4c0490668c8cb9c6a3b1d71196870740c23feb8a80",
    "APC-5.0.5-v5_server/drop_cfg.json": "924916e15d935ac18f89e6c8fff3778768cdd147710a0b593af1a4444e945d09",
    "APC-5.0.5-v5_server/daily_stage_drop_cfg.json": "4f54f4f30b444f2e370822a02aac1117962733764fe73571536586a6519cd0db",
    "APC-5.0.5-v5_server/chapter_reward_cfg.json": "3dca4d58d586f7432db0cd9afd722ef504622e2c6ef0f73c6712c433b20fffb4",
    "APC-5.0.5-v5_server/stage_story_triggers.json": "b7f3b16205eff5a52bd9f539e820a44562bc7cf9249d07d569208cd332b1422a",
    "APC-5.0.5-v5_server/stage_story_media_graph.json": "9eae41698b595fa9921b8eccb047fa8203833473a5cb10772d42782f61c37dd4",
    "qa/resume-20261118/chapter-nine-ten-evidence.json": "abb364e0090eaa10916c6cc6a007fa949eac5fbe5984f098fbeec9d7d5a86b94",
    "qa/resume-20261118/chapter-nine-ten-trial-cards.json": "ec97b54a679291e6939166accd7efdc7a1221cfa78ee7785213117d42a63d75d",
    "qa/upstream-20261109/v5_server/hero_standard_system_cfg.json": "303faadb412d4ed534afb22588e20d96de860b44a91ee0ece0f93b23ec2029cb",
}

# Generated from the frozen app307/resource321 literal tables. A stage is
# included only when BattleChapterStageCfg.tag=2, its ChapterCfg.type=1,
# cost/hero_exp/user_exp are all 0, and three_star_need is exactly [[8]].
# The last condition keeps this projection within the one captured star shape.
STORY_STAGE_TO_CHAPTER = {
    1010107: 10101,
    1010112: 10101,
    1010503: 10105,
    1010510: 10105,
    1010512: 10105,
    1010513: 10105,
    1010601: 10106,
    1010607: 10106,
    1010811: 10108,
    1010911: 10109,
    1010912: 10109,
    1011001: 10110,
    1011018: 10110,
    1011019: 10110,
    1011101: 10111,
    1011115: 10111,
    1011119: 10111,
    1011201: 10112,
    1011205: 10112,
    1011207: 10112,
    1011211: 10112,
    1011219: 11112,
    1011226: 11112,
    1011234: 12112,
    1011238: 12112,
    1011241: 12112,
    1011242: 12112,
    1011243: 12112,
    1011301: 10113,
    1011302: 10113,
    1011315: 10113,
    1011316: 11113,
    1011318: 11113,
    1011320: 11113,
    1011322: 11113,
    1011325: 11113,
    1011401: 10114,
    1011404: 10114,
    1011407: 10114,
    1011409: 10114,
    1011416: 10114,
    1011507: 10115,
    1011511: 11115,
    1011522: 12115,
    1011528: 12115,
    1011529: 12115,
    1011601: 10116,
    1011618: 11116,
    1011624: 11116,
    1030101: 10301,
    1030102: 10301,
    1030103: 10301,
    1030104: 10301,
    1030105: 10301,
    1030106: 10301,
    1030107: 10301,
    1030201: 10302,
    1030202: 10302,
    1030204: 10302,
    1030205: 10302,
    1030301: 10303,
    1030302: 10303,
    1030306: 10303,
    1030403: 10304,
    1030406: 10304,
    1030407: 10304,
    1030502: 10305,
    1030508: 10305,
    1031702: 10117,
    1031707: 10117,
    1031716: 10117,
    1031727: 11117,
    1031732: 11117,
    1031801: 10118,
    1031804: 10118,
    1031817: 11118,
    1031825: 11118,
    1031830: 11118,
    1032005: 10120,
    1032006: 10120,
    1032011: 10120,
    1032015: 10120,
    1032017: 10120,
    1032019: 11120,
    1032021: 11120,
    1032026: 11120,
    1032027: 11120,
    1032032: 11120,
    1032103: 10121,
    1032104: 10121,
    1032105: 10121,
    1032106: 10121,
    1032108: 10121,
    1032109: 10121,
    1032114: 11121,
    1032117: 11121,
    1032122: 11121,
    1032124: 11121,
    1032127: 12121,
    1032128: 12121,
    1032131: 12121,
    1032135: 12121,
    1032136: 12121,
    1032137: 12121,
    1032139: 12121,
    1032140: 12121,
    1032202: 10122,
    1032203: 10122,
    1032215: 10122,
    1032216: 10122,
    1032221: 10122,
    1032222: 10122,
    1032223: 10122,
    1032225: 10122,
    1032226: 10122,
    1032227: 10122,
    1032228: 10122,
}

SUPPORTED_STAGE_IDS = frozenset(STORY_STAGE_TO_CHAPTER)

# The bounded first-clear pools are pinned static rows, cross-checked against
# the supplied 2026-10-23 capture. No random or other chapter pool is enabled.
MAINLINE_STAGES = {
    1030003: {"prerequisites": (1030002,), "cost": 10, "user_exp": 20, "hero_exp": 20, "stars": 3, "seconds": 300, "rewards": ()},
    1030004: {"prerequisites": (1030003,), "cost": 10, "user_exp": 20, "hero_exp": 20, "stars": 3, "seconds": 300, "rewards": ()},
    1030005: {"prerequisites": (1030004,), "cost": 10, "user_exp": 20, "hero_exp": 20, "stars": 3, "seconds": 300, "rewards": ()},
    1030006: {"prerequisites": (1030005,), "cost": 10, "user_exp": 20, "hero_exp": 20, "stars": 3, "seconds": 300, "rewards": ()},
    1030007: {"prerequisites": (1030006,), "cost": 10, "user_exp": 20, "hero_exp": 20, "stars": 3, "seconds": 300, "rewards": ((1, 350), (2, 7000), (1148, 1), (1039, 1), (40102, 1), (40301, 10))},
    1030101: {"prerequisites": (), "cost": 0, "user_exp": 0, "hero_exp": 0, "stars": 1, "seconds": 0, "rewards": ((1, 50), (2, 1500), (40203, 1), (2340001, 1), (40102, 2), (40202, 2))},
    1030102: {"prerequisites": (1030101,), "cost": 0, "user_exp": 0, "hero_exp": 0, "stars": 1, "seconds": 0, "rewards": ((1, 50), (2, 1500), (40102, 2), (40202, 2), (5, 1))},
    1030103: {"prerequisites": (1030102,), "cost": 0, "user_exp": 0, "hero_exp": 0, "stars": 1, "seconds": 0, "rewards": ((1, 50), (2, 1500), (40102, 2), (40202, 2))},
    1030104: {"prerequisites": (1030103,), "cost": 0, "user_exp": 0, "hero_exp": 0, "stars": 1, "seconds": 0, "rewards": ((1, 50), (2, 1500), (40102, 2), (40202, 2))},
    1030105: {"prerequisites": (1030104,), "cost": 0, "user_exp": 0, "hero_exp": 0, "stars": 1, "seconds": 0, "rewards": ((1, 50), (2, 1500), (40102, 2), (40202, 2))},
    1030106: {"prerequisites": (1030105,), "cost": 0, "user_exp": 0, "hero_exp": 0, "stars": 1, "seconds": 0, "rewards": ((1, 50), (2, 1500), (40102, 2), (40202, 2), (40803, 1))},
    1030107: {"prerequisites": (1030106,), "cost": 0, "user_exp": 0, "hero_exp": 0, "stars": 1, "seconds": 0, "rewards": ((1, 50), (2, 1500), (40102, 2), (40202, 2))},
    1030108: {"prerequisites": (1030103,), "cost": 15, "user_exp": 40, "hero_exp": 40, "stars": 3, "seconds": 120, "rewards": ((1, 50), (2, 1500), (40102, 2), (40202, 2))},
    1030109: {"prerequisites": (1030108,), "cost": 15, "user_exp": 40, "hero_exp": 40, "stars": 3, "seconds": 120, "rewards": ((1, 50), (2, 1500), (40102, 2), (40202, 2))},
    1030201: {"prerequisites": (), "cost": 0, "user_exp": 0, "hero_exp": 0, "stars": 1, "seconds": 0, "rewards": ((1, 50),)},
    1030202: {"prerequisites": (1030201,), "cost": 0, "user_exp": 0, "hero_exp": 0, "stars": 1, "seconds": 0, "rewards": ((1, 50),)},
    1030203: {"prerequisites": (1030202,), "cost": 20, "user_exp": 60, "hero_exp": 60, "stars": 3, "seconds": 120,
              "star_conditions": ((8,), (1, 1), (4, 120)), "rewards": ((1, 50), (2, 2000), (40102, 3), (40202, 3), (35003, 1))},
    1030204: {"prerequisites": (1030203,), "cost": 0, "user_exp": 0, "hero_exp": 0, "stars": 1, "seconds": 0, "rewards": ((1, 50),)},
    1030205: {"prerequisites": (1030204,), "cost": 0, "user_exp": 0, "hero_exp": 0, "stars": 1, "seconds": 0, "rewards": ((1, 50),)},
    1030206: {"prerequisites": (1030205,), "cost": 20, "user_exp": 60, "hero_exp": 60, "stars": 3, "seconds": 120,
              "star_conditions": ((8,), (13,), (4, 120)), "resurrection_cost": 100,
              "rewards": ((1, 50), (2, 2000), (40102, 3), (40202, 3), (35003, 1))},
    1030301: {"prerequisites": (), "cost": 0, "user_exp": 0, "hero_exp": 0, "stars": 1, "seconds": 0, "rewards": ((1, 50),)},
    1030302: {"prerequisites": (1030301,), "cost": 0, "user_exp": 0, "hero_exp": 0, "stars": 1, "seconds": 0, "rewards": ((1, 50),)},
    1030303: {"prerequisites": (1030302,), "cost": 30, "user_exp": 80, "hero_exp": 80, "stars": 3, "seconds": 120,
              "star_conditions": ((8,), (1, 1), (4, 120)), "resurrection_cost": 100,
              "rewards": ((1, 50), (2, 3000), (40103, 1), (40202, 5), (35003, 1))},
    1030304: {"prerequisites": (1030303,), "cost": 30, "user_exp": 80, "hero_exp": 80, "stars": 3, "seconds": 150,
              "star_conditions": ((8,), (1, 1), (4, 150)), "resurrection_cost": 100,
              "rewards": ((1, 50), (2, 3000), (40103, 1), (40202, 5), (35003, 1))},
    1030305: {"prerequisites": (1030304,), "cost": 30, "user_exp": 80, "hero_exp": 80, "stars": 3, "seconds": 0,
              "star_conditions": ((8,), (1, 1), (2,)), "resurrection_cost": 100,
              "rewards": ((1, 50), (2, 3000), (40103, 1), (40202, 5), (35003, 1))},
    1030306: {"prerequisites": (1030305,), "cost": 0, "user_exp": 0, "hero_exp": 0, "stars": 1, "seconds": 0, "rewards": ((1, 50),)},
    1030401: {"prerequisites": (), "cost": 30, "user_exp": 30, "hero_exp": 60, "stars": 3, "seconds": 120,
              "star_conditions": ((8,), (1, 1), (4, 120)), "resurrection_cost": 100,
              "rewards": ((1, 50), (2, 3000), (40103, 1), (40202, 5), (35003, 1))},
    1030402: {"prerequisites": (1030401,), "cost": 30, "user_exp": 30, "hero_exp": 60, "stars": 3, "seconds": 120,
              "star_conditions": ((8,), (13,), (4, 120)), "resurrection_cost": 100,
              "rewards": ((1, 50), (2, 3000), (40103, 1), (40202, 5), (35003, 1))},
    1030403: {"prerequisites": (1030402,), "cost": 0, "user_exp": 0, "hero_exp": 0, "stars": 1, "seconds": 0, "rewards": ((1, 50),)},
    1030404: {"prerequisites": (1030403,), "cost": 30, "user_exp": 30, "hero_exp": 60, "stars": 3, "seconds": 0,
              "star_conditions": ((8,), (1, 1), (2,)), "resurrection_cost": 100,
              "rewards": ((1, 50), (2, 3000), (40103, 1), (40202, 5), (35003, 1))},
    1030405: {"prerequisites": (1030404,), "cost": 30, "user_exp": 30, "hero_exp": 60, "stars": 3, "seconds": 0,
              "star_conditions": ((8,), (1, 1), (4, 180)), "resurrection_cost": 100,
              "rewards": ((1, 50), (2, 3000), (40103, 1), (40202, 5), (35003, 1))},
    1030406: {"prerequisites": (1030405,), "cost": 0, "user_exp": 0, "hero_exp": 0, "stars": 1, "seconds": 0, "rewards": ((1, 50),)},
    1030407: {"prerequisites": (1030406,), "cost": 0, "user_exp": 0, "hero_exp": 0, "stars": 1, "seconds": 0, "rewards": ((1, 50),)},
    1030408: {"prerequisites": (1030407,), "cost": 30, "user_exp": 30, "hero_exp": 60, "stars": 3, "seconds": 0,
              "star_conditions": ((8,), (1, 1), (4, 120)), "resurrection_cost": 100,
              "rewards": ((1, 50), (2, 3000), (40103, 1), (40202, 5), (35003, 1))},
    1030409: {"prerequisites": (1030408,), "cost": 30, "user_exp": 30, "hero_exp": 60, "stars": 3, "seconds": 0,
              "star_conditions": ((8,), (1, 1), (4, 120)), "resurrection_cost": 100,
              "rewards": ((1, 50), (2, 3000), (40103, 1), (40202, 5), (35003, 1))},
    1030410: {"prerequisites": (1030409,), "cost": 30, "user_exp": 30, "hero_exp": 60, "stars": 3, "seconds": 0,
              "star_conditions": ((8,), (1, 1), (4, 120)), "resurrection_cost": 100,
              "rewards": ((1, 50), (2, 3000), (40103, 1), (40202, 5), (35003, 1))},
    1030411: {"prerequisites": (1030410,), "cost": 30, "user_exp": 30, "hero_exp": 60, "stars": 3, "seconds": 0,
              "star_conditions": ((8,), (1, 1), (2,)), "resurrection_cost": 100,
              "rewards": ((1, 50), (2, 3000), (40103, 1), (40202, 5), (35003, 1))},
    1030412: {"prerequisites": (1030411,), "cost": 30, "user_exp": 30, "hero_exp": 60, "stars": 3, "seconds": 0,
              "star_conditions": ((8,), (1, 1), (4, 180)), "resurrection_cost": 100,
              "rewards": ((1, 50), (2, 3000), (40103, 1), (40202, 5), (35003, 1))},
    1030501: {"prerequisites": (), "cost": 40, "user_exp": 40, "hero_exp": 80, "stars": 3, "seconds": 0,
              "star_conditions": ((8,), (1, 1), (2,)), "resurrection_cost": 100,
              "drop_lib_id": 1010500,
              "rewards": ((1, 50), (2, 4000), (40103, 1), (40202, 6), (35004, 1))},
    1030502: {"prerequisites": (1030501,), "cost": 0, "user_exp": 0, "hero_exp": 0, "stars": 1, "seconds": 0,
              "drop_lib_id": 1019999,
              "rewards": ((1, 50), (2, 2000), (40102, 3))},
    1030503: {"prerequisites": (1030502,), "cost": 40, "user_exp": 40, "hero_exp": 80, "stars": 3, "seconds": 0,
              "star_conditions": ((8,), (1, 1), (2,)), "resurrection_cost": 100,
              "drop_lib_id": 1010500,
              "rewards": ((1, 50), (2, 4000), (40103, 1), (40202, 6), (35004, 1))},
    1030504: {"prerequisites": (1030503,), "cost": 40, "user_exp": 40, "hero_exp": 80, "stars": 3, "seconds": 0,
              "star_conditions": ((8,), (14, 2), (14, 1)), "resurrection_cost": 100,
              "drop_lib_id": 1010500,
              "rewards": ((1, 50), (2, 4000), (40103, 1), (40202, 6), (35004, 1))},
    1030505: {"prerequisites": (1030504,), "cost": 40, "user_exp": 40, "hero_exp": 80, "stars": 3, "seconds": 0,
              "star_conditions": ((8,), (1, 1), (4, 150)), "resurrection_cost": 100,
              "drop_lib_id": 1010500,
              "rewards": ((1, 50), (2, 4000), (40103, 1), (40202, 6), (35004, 1))},
    1030506: {"prerequisites": (1030505,), "cost": 40, "user_exp": 40, "hero_exp": 80, "stars": 3, "seconds": 0,
              "star_conditions": ((8,), (1, 1), (4, 120)), "resurrection_cost": 100,
              "drop_lib_id": 1010500,
              "rewards": ((1, 50), (2, 4000), (40103, 1), (40202, 6), (35004, 1))},
    1030507: {"prerequisites": (1030506,), "cost": 40, "user_exp": 40, "hero_exp": 80, "stars": 3, "seconds": 0,
              "star_conditions": ((8,), (13,), (14, 1)), "resurrection_cost": 100,
              "drop_lib_id": 1010500,
              "rewards": ((1, 50), (2, 4000), (40103, 1), (40202, 6), (35004, 1))},
    1030508: {"prerequisites": (1030507,), "cost": 0, "user_exp": 0, "hero_exp": 0, "stars": 1, "seconds": 0,
              "drop_lib_id": 1019999,
              "rewards": ((1, 50), (2, 2000), (40102, 3))},
    1032301: {"prerequisites": (1032228,), "cost": 0, "user_exp": 0, "hero_exp": 0, "stars": 0, "seconds": 0, "rewards": ((1, 50), (2, 1000))},
    1031900: {"prerequisites": (1031830,), "cost": 0, "user_exp": 0, "hero_exp": 0, "stars": 0, "seconds": 0, "rewards": ()},
    1031928: {"prerequisites": (1031900,), "cost": 0, "user_exp": 0, "hero_exp": 0, "stars": 0, "seconds": 0, "rewards": ()},
    1031901: {"prerequisites": (1031928,), "cost": 10, "user_exp": 10, "hero_exp": 20, "stars": 0, "seconds": 0, "rewards": ()},
    1031929: {"prerequisites": (1031901,), "cost": 0, "user_exp": 0, "hero_exp": 0, "stars": 0, "seconds": 0, "rewards": ()},
    1031930: {"prerequisites": (1031929,), "cost": 0, "user_exp": 0, "hero_exp": 0, "stars": 0, "seconds": 0, "rewards": ()},
    1031902: {"prerequisites": (1031930,), "cost": 10, "user_exp": 10, "hero_exp": 20, "stars": 0, "seconds": 0, "rewards": ()},
    1031931: {"prerequisites": (1031902,), "cost": 0, "user_exp": 0, "hero_exp": 0, "stars": 0, "seconds": 0, "rewards": ()},
}

_CHAPTER_SIX_FALLBACK_REWARDS = ((1, 50), (2, 1000))
CHAPTER_SIX_MAINLINE_STAGES = {
    1010601: {"prerequisites": (), "cost": 0, "user_exp": 0, "hero_exp": 0,
              "stars": 1, "seconds": 0, "rewards": _CHAPTER_SIX_FALLBACK_REWARDS},
    1010602: {"prerequisites": (1010601,), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "stars": 3, "seconds": 120,
              "star_conditions": ((8,), (1, 1), (4, 120)),
              "resurrection_cost": 100, "rewards": _CHAPTER_SIX_FALLBACK_REWARDS},
    1010603: {"prerequisites": (1010602,), "cost": 40, "user_exp": 40, "hero_exp": 0,
              "stars": 3, "seconds": 120,
              "star_conditions": ((8,), (13,), (4, 120)),
              "resurrection_cost": 100, "drop_lib_id": 1010603,
              "rewards": ((1, 150), (2, 10000), (40103, 2), (40202, 12), (35004, 2), (40102, 3))},
    1010604: {"prerequisites": (1010603,), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "stars": 3, "seconds": 120, "star_conditions": ((8,), (1, 1), (4, 120)),
              "rewards": _CHAPTER_SIX_FALLBACK_REWARDS},
    1010605: {"prerequisites": (1010604,), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "stars": 3, "seconds": 120, "star_conditions": ((8,), (1, 1), (4, 120)),
              "rewards": _CHAPTER_SIX_FALLBACK_REWARDS},
    1010606: {"prerequisites": (1010605,), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "stars": 3, "seconds": 150, "star_conditions": ((8,), (1, 1), (4, 150)),
              "rewards": _CHAPTER_SIX_FALLBACK_REWARDS},
    1010607: {"prerequisites": (1010606,), "cost": 0, "user_exp": 0, "hero_exp": 0,
              "stars": 1, "seconds": 0, "drop_lib_id": 1010607,
              "rewards": ((1, 200), (2, 14000), (40103, 3), (40202, 18), (35004, 3), (40102, 3))},
    1010608: {"prerequisites": (1010607,), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "stars": 3, "seconds": 120, "star_conditions": ((8,), (1, 1), (4, 120)),
              "rewards": _CHAPTER_SIX_FALLBACK_REWARDS},
    1010609: {"prerequisites": (1010608,), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "stars": 3, "seconds": 120, "star_conditions": ((8,), (1, 1), (4, 120)),
              "rewards": _CHAPTER_SIX_FALLBACK_REWARDS},
    1010610: {"prerequisites": (1010609,), "cost": 40, "user_exp": 40, "hero_exp": 0,
              "stars": 3, "seconds": 0, "star_conditions": ((8,), (13,), (14, 2)),
              "resurrection_cost": 100, "rewards": _CHAPTER_SIX_FALLBACK_REWARDS},
    1010611: {"prerequisites": (1010610,), "cost": 40, "user_exp": 40, "hero_exp": 0,
              "stars": 3, "seconds": 0, "star_conditions": ((8,), (13,), (14, 2)),
              "resurrection_cost": 100, "rewards": _CHAPTER_SIX_FALLBACK_REWARDS},
    1010612: {"prerequisites": (1010611,), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "stars": 3, "seconds": 150, "star_conditions": ((8,), (1, 1), (4, 150)),
              "resurrection_cost": 100, "rewards": _CHAPTER_SIX_FALLBACK_REWARDS},
    1010613: {"prerequisites": (1010612,), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "stars": 3, "seconds": 150, "star_conditions": ((8,), (1, 1), (4, 150)),
              "resurrection_cost": 100, "drop_lib_id": 1010613,
              "rewards": ((1, 300), (2, 24000), (40103, 6), (40202, 36), (35004, 6))},
}
MAINLINE_STAGES.update(CHAPTER_SIX_MAINLINE_STAGES)

_CHAPTER_SEVEN_EIGHT_FALLBACK_REWARDS = ((1, 50), (2, 1000))
CHAPTER_SEVEN_EIGHT_MAINLINE_STAGES = {
    1010701: {"prerequisites": (), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "stars": 3, "seconds": 120, "star_conditions": ((8,), (1, 1), (4, 120)),
              "rewards": _CHAPTER_SEVEN_EIGHT_FALLBACK_REWARDS},
    1010702: {"prerequisites": (1010701,), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "stars": 3, "seconds": 0, "star_conditions": ((8,), (1, 1), (2,)),
              "resurrection_cost": 100, "rewards": _CHAPTER_SEVEN_EIGHT_FALLBACK_REWARDS},
    1010703: {"prerequisites": (1010702,), "cost": 40, "user_exp": 40, "hero_exp": 0,
              "stars": 3, "seconds": 150, "star_conditions": ((8,), (14, 2), (4, 150)),
              "resurrection_cost": 100, "rewards": _CHAPTER_SEVEN_EIGHT_FALLBACK_REWARDS},
    1010704: {"prerequisites": (1010703,), "cost": 40, "user_exp": 40, "hero_exp": 0,
              "stars": 1, "seconds": 0, "star_conditions": ((8,),),
              "resurrection_cost": 100, "rewards": _CHAPTER_SEVEN_EIGHT_FALLBACK_REWARDS},
    1010705: {"prerequisites": (1010704,), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "stars": 3, "seconds": 0, "star_conditions": ((8,), (1, 1), (2,)),
              "resurrection_cost": 100, "rewards": _CHAPTER_SEVEN_EIGHT_FALLBACK_REWARDS},
    1010706: {"prerequisites": (1010705,), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "stars": 3, "seconds": 120, "star_conditions": ((8,), (1, 1), (4, 120)),
              "resurrection_cost": 100, "rewards": _CHAPTER_SEVEN_EIGHT_FALLBACK_REWARDS},
    1010707: {"prerequisites": (1010706,), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "stars": 3, "seconds": 120, "star_conditions": ((8,), (1, 1), (4, 120)),
              "resurrection_cost": 100, "rewards": _CHAPTER_SEVEN_EIGHT_FALLBACK_REWARDS},
    1010708: {"prerequisites": (1010707,), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "stars": 3, "seconds": 0, "star_conditions": ((8,), (1, 1), (2,)),
              "resurrection_cost": 100, "drop_lib_id": 1010708,
              "rewards": ((1, 400), (2, 32000), (40103, 8), (40202, 48), (35004, 8))},
    1010709: {"prerequisites": (1010708,), "cost": 40, "user_exp": 40, "hero_exp": 0,
              "stars": 3, "seconds": 120, "star_conditions": ((8,), (13,), (4, 120)),
              "drop_lib_id": 1010700,
              "rewards": ((1, 50), (2, 4000), (40103, 1), (40202, 6), (35004, 1))},
    1010710: {"prerequisites": (1010709,), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "stars": 3, "seconds": 150, "star_conditions": ((8,), (1, 1), (4, 150)),
              "drop_lib_id": 1010700,
              "rewards": ((1, 50), (2, 4000), (40103, 1), (40202, 6), (35004, 1))},
    1010801: {"prerequisites": (), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "stars": 3, "seconds": 0, "star_conditions": ((8,), (1, 1), (2,)),
              "resurrection_cost": 100, "rewards": _CHAPTER_SEVEN_EIGHT_FALLBACK_REWARDS},
    1010802: {"prerequisites": (1010801,), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "stars": 3, "seconds": 0, "star_conditions": ((8,), (1, 1), (2,)),
              "resurrection_cost": 100, "rewards": _CHAPTER_SEVEN_EIGHT_FALLBACK_REWARDS},
    1010803: {"prerequisites": (1010802,), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "stars": 3, "seconds": 150, "star_conditions": ((8,), (1, 1), (4, 150)),
              "resurrection_cost": 100, "rewards": _CHAPTER_SEVEN_EIGHT_FALLBACK_REWARDS},
    1010804: {"prerequisites": (1010803,), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "stars": 3, "seconds": 0, "star_conditions": ((8,), (1, 1), (2,)),
              "resurrection_cost": 100, "rewards": _CHAPTER_SEVEN_EIGHT_FALLBACK_REWARDS},
    1010805: {"prerequisites": (1010804,), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "stars": 3, "seconds": 0, "star_conditions": ((8,), (1, 1), (2,)),
              "resurrection_cost": 100, "rewards": _CHAPTER_SEVEN_EIGHT_FALLBACK_REWARDS},
    1010806: {"prerequisites": (1010805,), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "stars": 3, "seconds": 120, "star_conditions": ((8,), (1, 1), (4, 120)),
              "resurrection_cost": 100, "rewards": _CHAPTER_SEVEN_EIGHT_FALLBACK_REWARDS},
    1010807: {"prerequisites": (1010806,), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "stars": 3, "seconds": 150, "star_conditions": ((8,), (1, 1), (4, 150)),
              "resurrection_cost": 100, "drop_lib_id": 1010807,
              "rewards": ((1, 350), (2, 28000), (40103, 7), (40202, 42), (35004, 7))},
    1010808: {"prerequisites": (1010807,), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "stars": 3, "seconds": 0, "star_conditions": ((8,), (1, 1), (2,)),
              "drop_lib_id": 1010800,
              "rewards": ((1, 50), (2, 4000), (40103, 1), (40202, 6), (35004, 1))},
    1010809: {"prerequisites": (1010808,), "cost": 40, "user_exp": 40, "hero_exp": 0,
              "stars": 3, "seconds": 150, "star_conditions": ((8,), (13,), (4, 150)),
              "resurrection_cost": 100, "drop_lib_id": 1010800,
              "rewards": ((1, 50), (2, 4000), (40103, 1), (40202, 6), (35004, 1))},
    1010810: {"prerequisites": (1010809,), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "stars": 3, "seconds": 150, "star_conditions": ((8,), (1, 1), (4, 150)),
              "drop_lib_id": 1010800,
              "rewards": ((1, 50), (2, 4000), (40103, 1), (40202, 6), (35004, 1))},
    1010811: {"prerequisites": (1010810,), "cost": 0, "user_exp": 0, "hero_exp": 0,
              "stars": 1, "seconds": 0, "star_conditions": ((8,),),
              "drop_lib_id": 1019999, "rewards": ((1, 50), (2, 2000), (40102, 3))},
}
MAINLINE_STAGES.update(CHAPTER_SEVEN_EIGHT_MAINLINE_STAGES)

_CHAPTER_NINE_TEN_FALLBACK_REWARDS = ((1, 50), (2, 1000))
_CHAPTER_NINE_TEN_DROP_REWARDS = {
    1010906: ((1, 300), (2, 24000), (40103, 6), (40202, 36), (35004, 6)),
    1010912: ((1, 300), (2, 20000), (40103, 4), (40202, 24), (35004, 4), (40102, 6)),
    1011000: ((1, 50), (2, 4000), (40103, 1), (40202, 6), (35004, 1)),
    1019999: ((1, 50), (2, 2000), (40102, 3)),
}
CHAPTER_NINE_TEN_MAINLINE_STAGES = {}
for _stage_id, _row in prologue_rules.CHAPTER_NINE_TEN_BATTLE_RULES.items():
    _seconds = next((condition[1] for condition in _row["star_conditions"]
                     if condition[0] == 4), 0)
    _reward_rows = (_CHAPTER_NINE_TEN_DROP_REWARDS.get(_row["drop_lib_id"])
                    if _row["drop_lib_id"] else None)
    CHAPTER_NINE_TEN_MAINLINE_STAGES[_stage_id] = {
        "prerequisites": tuple(_row["pre"]),
        "cost": _row["cost"],
        "user_exp": _row["user_exp"],
        "hero_exp": _row["hero_exp"],
        "stars": len(_row["star_conditions"]),
        "seconds": _seconds,
        "star_conditions": tuple(tuple(condition) for condition in _row["star_conditions"]),
        "drop_lib_id": _row["drop_lib_id"],
        "rewards": _reward_rows or _CHAPTER_NINE_TEN_FALLBACK_REWARDS,
        **({"resurrection_cost": _row["resurrection_cost"]}
           if "resurrection_cost" in _row else {}),
    }
for _stage_id, _pre, _drop_lib_id in (
        (1010911, (1010910,), 0),
        (1010912, (1010911,), 1010912),
        (1011001, (), 1019999),
        (1011018, (1011017,), 1019999),
        (1011019, (1011018,), 1019999)):
    CHAPTER_NINE_TEN_MAINLINE_STAGES[_stage_id] = {
        "prerequisites": _pre, "cost": 0, "user_exp": 0, "hero_exp": 0,
        "stars": 1, "seconds": 0, "star_conditions": ((8,),),
        "drop_lib_id": _drop_lib_id,
        "rewards": (_CHAPTER_NINE_TEN_DROP_REWARDS[_drop_lib_id]
                    if _drop_lib_id else _CHAPTER_NINE_TEN_FALLBACK_REWARDS),
    }
del _stage_id, _row, _seconds, _reward_rows, _pre, _drop_lib_id
MAINLINE_STAGES.update(CHAPTER_NINE_TEN_MAINLINE_STAGES)

from v5_server.business.h08_chapter19_rules import STAGE19_ROWS
from v5_server.business.h08_chapter_v2_map_rules import STAGE_ROWS as V2_STAGE_ROWS

CHAPTER_ELEVEN_MAINLINE_STAGES = {}
for _stage_id, _row in prologue_rules.CHAPTER_ELEVEN_BATTLE_RULES.items():
    _seconds = next((condition[1] for condition in _row["star_conditions"] if condition[0] == 4), 0)
    CHAPTER_ELEVEN_MAINLINE_STAGES[_stage_id] = {
        "prerequisites": tuple(_row["pre"]), "cost": _row["cost"],
        "user_exp": _row["user_exp"], "hero_exp": _row["hero_exp"],
        "stars": len(_row["star_conditions"]), "seconds": _seconds,
        "star_conditions": tuple(tuple(c) for c in _row["star_conditions"]),
        "drop_lib_id": _row["drop_lib_id"],
        "rewards": CHAPTER_ELEVEN_DATA["drop_rewards"][_row["drop_lib_id"]],
        **({"resurrection_cost": _row["resurrection_cost"]} if "resurrection_cost" in _row else {}),
    }
for _stage_id in CHAPTER_ELEVEN_DATA["stage_ids"]:
    if _stage_id in CHAPTER_ELEVEN_MAINLINE_STAGES:
        continue
    _drop = 1019999 if _stage_id in (1011101, 1011115, 1011119) else 1011100
    CHAPTER_ELEVEN_MAINLINE_STAGES[_stage_id] = {
        "prerequisites": (() if _stage_id == 1011101 else (_stage_id - 1,)),
        "cost": 0, "user_exp": 0, "hero_exp": 0, "stars": 1, "seconds": 0,
        "star_conditions": ((8,),), "drop_lib_id": _drop,
        "rewards": CHAPTER_ELEVEN_DATA["drop_rewards"][_drop],
    }
MAINLINE_STAGES.update(CHAPTER_ELEVEN_MAINLINE_STAGES)
from v5_server.business import h08_ordinary_chapters as ordinary
MAINLINE_STAGES.update(ordinary.STAGE_RULES)
EMPTY_TEAM_STAGES = empty_team.STAGES
_CHAPTER19_SUPPORTED = {int(ident): row for ident, row in STAGE19_ROWS.items()
                        if int(ident) != 1031917 or int(ident) in EMPTY_TEAM_STAGES}
_V2_SUPPORTED = {int(ident): row for ident, row in V2_STAGE_ROWS.items()
                 if row['story'] or row['slots'] or row['team_type'] == [1, 0]
                 or int(ident) in EMPTY_TEAM_STAGES}
MAINLINE_STAGES.update({ident: {'prerequisites': tuple(dict.fromkeys([1031830] + row['pre'])), 'cost': row['cost'],
    'user_exp': row['user_exp'], 'hero_exp': row['hero_exp'], 'stars': 0, 'seconds': 0,
    'rewards': tuple(tuple(item) for item in row['rewards'])}
    for ident, row in _CHAPTER19_SUPPORTED.items()})
MAINLINE_STAGES.update({ident: {'prerequisites': tuple(dict.fromkeys(row['chapter_pre'] + row['pre'])),
    'cost': row['cost'], 'user_exp': row['user_exp'], 'hero_exp': row['hero_exp'],
    'stars': 0, 'seconds': 0, 'rewards': tuple(tuple(item) for item in row['rewards'])}
    for ident, row in _V2_SUPPORTED.items()})
MAINLINE_ITEM_SOURCES = {1: 15009, 2: 15009, 5: 15009, 40102: 17009, 40103: 17009, 40202: 17009, 40203: 17009, 35003: 17009, 35004: 17009, 40301: 17009, 40803: 17009}
MAINLINE_CAPTURE_SHA256 = "a351703df70e85706759a42ff8b8021d25d4452df1f5b5a9c48a5dbb0719e5ea"
MAX_TRANSCENDED_REWARD_HEROES = {1039: 600, 1148: 600}
MAINLINE_HERO_FRAGMENT_REWARDS = {1039: (11039, 18), 1148: (11148, 12)}
EARLY_MAINLINE_STAGE_IDS = frozenset({
    1030201, 1030202, 1030203, 1030204, 1030205, 1030206,
    1030301, 1030302, 1030303,
})
LEGACY_MAINLINE_REPLAY_FALLBACKS = (
    EARLY_MAINLINE_STAGE_IDS | frozenset(CHAPTER_SIX_MAINLINE_STAGES)
    | frozenset(CHAPTER_SEVEN_EIGHT_MAINLINE_STAGES)
    | frozenset(CHAPTER_NINE_TEN_MAINLINE_STAGES)
)

MAINLINE_CHAPTER_PREREQUISITES = {
    **{ident: ordinary.PREVIOUS[cid] for ident, cid in ordinary.CHAPTERS.items()},
    **{stage_id: (1030007,) for stage_id in (1030101, 1030102, 1030103, 1030104, 1030105, 1030106, 1030107, 1030108, 1030109)},
    **{stage_id: (1030107,) for stage_id in range(1030201, 1030207)},
    **{stage_id: (1030206,) for stage_id in range(1030301, 1030304)},
    1030304: (1030206,),
    1030305: (1030206,),
    1030401: (1030306,),
    1030402: (1030306,),
    **{stage_id: (1030306,) for stage_id in range(1030403, 1030413)},
    **{stage_id: (1030412,) for stage_id in range(1030501, 1030509)},
    **{stage_id: (1030508,) for stage_id in range(1010601, 1010614)},
    **{stage_id: (1010613,) for stage_id in range(1010701, 1010711)},
    **{stage_id: (1010710,) for stage_id in range(1010801, 1010812)},
    **{stage_id: (1010811,) for stage_id in range(1010901, 1010913)},
    **{stage_id: (1010912,) for stage_id in range(1011001, 1011020)},
    **{stage_id: (1011019,) for stage_id in range(1011101, 1011120)},
}
MAINLINE_STORY_IDS = {
    103010101: 1030101, 103010201: 1030102,
    103010301: 1030103, 103010401: 1030104,
    103010501: 1030105, 103010601: 1030106, 103010701: 1030107,
    103230101: 1032301,
    103190001: 1031900, 103192801: 1031928, 103192901: 1031929,
    103193001: 1031930, 103193101: 1031931,
}
MAINLINE_STORY_IDS.update({story: stage for stage, row in _CHAPTER19_SUPPORTED.items()
                           for story in row['pre_stories'] + row['post_stories']})
POST_STORY_IDS = {story: stage for stage, row in _CHAPTER19_SUPPORTED.items() for story in row['post_stories']}
MAINLINE_STORY_IDS.update({story: stage for stage, row in _V2_SUPPORTED.items()
                           for story in row['pre_stories'] + row['post_stories']})
POST_STORY_IDS.update({story: stage for stage, row in _V2_SUPPORTED.items() for story in row['post_stories']})
MAINLINE_STORY_IDS.update({story: stage for story, (stage, _) in ordinary.STORIES.items()})
POST_STORY_IDS.update({story: stage for story, (stage, post) in ordinary.STORIES.items() if post})
# Pre/post triggers read from the PC321 StoryCfg rows for the supported
# second through fourth chapters.
_EARLY_CUTSCENES = {
    1030201: (103020101,), 1030202: (103020201,), 1030203: (103020301,),
    1030204: (103020401,), 1030205: (103020501,), 1030206: (103020601, 103020602),
    1030301: (103030101,), 1030302: (103030201,), 1030303: (103030301, 103030302),
    1030304: (103030401,), 1030305: (103030501, 103030502), 1030306: (103030601,),
    1030401: (103040101, 103040102), 1030402: (103040201, 103040202),
    1030403: (103040301,), 1030404: (103040401, 103040402),
    1030405: (103040501, 103040502), 1030406: (103040601,),
    1030407: (103040701,), 1030408: (103040801, 103040802),
    1030409: (103040901, 103040902), 1030410: (103041001,),
    1030411: (103041101,), 1030412: (103041201, 103041202),
}
for _stage_id, (_pre_story, *_post_stories) in _EARLY_CUTSCENES.items():
    MAINLINE_STORY_IDS[_pre_story] = _stage_id
    for _story_id in _post_stories:
        MAINLINE_STORY_IDS[_story_id] = _stage_id
        POST_STORY_IDS[_story_id] = _stage_id
_CHAPTER_FIVE_CUTSCENES = {
    1030501: (103050101, 103050102),
    1030502: (103050202,),
    1030503: (103050301,),
    1030504: (103050401, 103050402),
    1030505: (103050501, 103050502),
    1030506: (103050601, 103050602),
    1030507: (103050701, 103050702),
    1030508: (103050801,),
}
for _stage_id, (_pre_story, *_post_stories) in _CHAPTER_FIVE_CUTSCENES.items():
    MAINLINE_STORY_IDS[_pre_story] = _stage_id
    for _story_id in _post_stories:
        MAINLINE_STORY_IDS[_story_id] = _stage_id
        POST_STORY_IDS[_story_id] = _stage_id
_CHAPTER_SIX_CUTSCENES = {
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
for _stage_id, _phases in _CHAPTER_SIX_CUTSCENES.items():
    for _story_id in _phases["pre"]:
        MAINLINE_STORY_IDS[_story_id] = _stage_id
    for _story_id in _phases["post"]:
        MAINLINE_STORY_IDS[_story_id] = _stage_id
        POST_STORY_IDS[_story_id] = _stage_id
_CHAPTER_SEVEN_EIGHT_CUTSCENES = {
    1010701: {"pre": (101070101,), "post": ()},
    1010702: {"pre": (), "post": ()},
    1010703: {"pre": (101070301,), "post": ()},
    1010704: {"pre": (), "post": ()},
    1010705: {"pre": (), "post": (101070502,)},
    1010706: {"pre": (), "post": ()},
    1010707: {"pre": (101070701,), "post": ()},
    1010708: {"pre": (101070801,), "post": ()},
    1010709: {"pre": (101070901,), "post": ()},
    1010710: {"pre": (101071001,), "post": (101071002,)},
    1010801: {"pre": (101080101,), "post": ()},
    1010802: {"pre": (101080201,), "post": ()},
    1010803: {"pre": (), "post": ()},
    1010804: {"pre": (101080401,), "post": ()},
    1010805: {"pre": (), "post": ()},
    1010806: {"pre": (101080601,), "post": ()},
    1010807: {"pre": (101080701,), "post": (101080702,)},
    1010808: {"pre": (101080803,), "post": ()},
    1010809: {"pre": (101080901,), "post": ()},
    1010810: {"pre": (101081001,), "post": ()},
    1010811: {"pre": (101081101,), "post": ()},
}
for _stage_id, _phases in _CHAPTER_SEVEN_EIGHT_CUTSCENES.items():
    for _story_id in _phases["pre"]:
        MAINLINE_STORY_IDS[_story_id] = _stage_id
    for _story_id in _phases["post"]:
        MAINLINE_STORY_IDS[_story_id] = _stage_id
        POST_STORY_IDS[_story_id] = _stage_id
_CHAPTER_NINE_TEN_CUTSCENES = {
    1010901: {"pre": (101090101,), "post": ()},
    1010902: {"pre": (101090201,), "post": ()},
    1010903: {"pre": (101090301,), "post": ()},
    1010904: {"pre": (101090401,), "post": ()},
    1010905: {"pre": (101090501,), "post": (101090502,)},
    1010906: {"pre": (101090601,), "post": ()},
    1010907: {"pre": (), "post": ()},
    1010908: {"pre": (101090801,), "post": ()},
    1010909: {"pre": (101090901,), "post": ()},
    1010910: {"pre": (101091001,), "post": (101091002,)},
    1010911: {"pre": (101091101,), "post": ()},
    1010912: {"pre": (101091201,), "post": ()},
    1011001: {"pre": (101130101,), "post": ()},
    1011002: {"pre": (101130201,), "post": (101130202,)},
    1011003: {"pre": (101130301,), "post": ()},
    1011004: {"pre": (101130401,), "post": ()},
    1011005: {"pre": (101130501,), "post": ()},
    1011006: {"pre": (101130601,), "post": (101130602,)},
    1011007: {"pre": (101130701,), "post": (101130702,)},
    1011008: {"pre": (101130801,), "post": ()},
    1011009: {"pre": (101130901,), "post": ()},
    1011010: {"pre": (101131001,), "post": ()},
    1011011: {"pre": (101131101,), "post": ()},
    1011012: {"pre": (), "post": (101131202,)},
    1011013: {"pre": (101131301,), "post": ()},
    1011014: {"pre": (101131401,), "post": ()},
    1011015: {"pre": (101131501,), "post": ()},
    1011016: {"pre": (101131601,), "post": ()},
    1011017: {"pre": (101131701,), "post": (101131702,)},
    1011018: {"pre": (101131801,), "post": ()},
    1011019: {"pre": (101131901,), "post": ()},
}
for _stage_id, _phases in _CHAPTER_NINE_TEN_CUTSCENES.items():
    for _story_id in _phases["pre"]:
        MAINLINE_STORY_IDS[_story_id] = _stage_id
    for _story_id in _phases["post"]:
        MAINLINE_STORY_IDS[_story_id] = _stage_id
        POST_STORY_IDS[_story_id] = _stage_id
CHAPTER_NINE_TEN_STORY_TRIGGER_PARAMETERS = {101091002: (1,)}
CHAPTER_ELEVEN_CUTSCENES = CHAPTER_ELEVEN_DATA["story_cuts"]
for _stage_id, _phases in CHAPTER_ELEVEN_CUTSCENES.items():
    for _story_id in _phases["pre"]:
        MAINLINE_STORY_IDS[_story_id] = _stage_id
    for _story_id in _phases["post"]:
        MAINLINE_STORY_IDS[_story_id] = _stage_id
        POST_STORY_IDS[_story_id] = _stage_id
MAINLINE_STORY_IDS.update(CHAPTER_ELEVEN_DATA["story_ids"])
CHAPTER_ELEVEN_STORY_TRIGGER_PARAMETERS = CHAPTER_ELEVEN_DATA["story_trigger_parameters"]
del _stage_id, _phases, _story_id
RULES_DOCUMENT = {
    "format": 1,
    "source_sha256": SOURCE_SHA256,
    "criteria": {
        "chapter_type": 1,
        "stage_tag": 2,
        "cost": 0,
        "hero_exp": 0,
        "user_exp": 0,
        "three_star_need": [[8]],
        "only_replay_existing_clear": True,
        "clear_times_increment": 1,
        "preserve_star_list_and_unknown_fields": True,
        "items": [],
    },
    "stage_to_chapter": STORY_STAGE_TO_CHAPTER,
    "mainline_stages": MAINLINE_STAGES,
    "early_mainline_stage_ids": sorted(EARLY_MAINLINE_STAGE_IDS),
    "legacy_mainline_replay_fallbacks": sorted(LEGACY_MAINLINE_REPLAY_FALLBACKS),
    "mainline_item_sources": MAINLINE_ITEM_SOURCES,
    "mainline_capture_sha256": MAINLINE_CAPTURE_SHA256,
    "chapter_empty_team": empty_team.RULES_DOCUMENT,
    "first_chapter_local_reference": {
        "apc_commit": "f8e56eb27768301629401216d0a809ead22de594",
        "new_player_cfg_sha256": "5eebb334fc938ade43eec5a7615525c8538a44fc12585543a1ebc92b01849e6c",
        "stage_info_sha256": "a258599c7f49059afc475de01423b71a10d8b64783dcd53e1807afc7e11ab4c7",
        "story_graph_sha256": "9eae41698b595fa9921b8eccb047fa8203833473a5cb10772d42782f61c37dd4",
        "stage_drop_sha256": "4f54f4f30b444f2e370822a02aac1117962733764fe73571536586a6519cd0db",
        "drop_cfg_sha256": "924916e15d935ac18f89e6c8fff3778768cdd147710a0b593af1a4444e945d09",
        "stage_1030106_instance": {"id": 410029, "num": 1},
        "stage_1030109_time_star": "120 seconds, BattleChapterStageCfg.lua.bytes sha256 e8c15891bc027d64515e479409e8c3a99bef7c061f09d518c56ba9d05a42cecb",
    },
    "chapter_three_story_first_clear_reference": {
        "apc_commit": "9702320e9e33bae80e06d411d55520b2bdec2584",
        "chapter_id": 10303,
        "chapter_pre_chapter": [10302],
        "stage_id": 1030306,
        "stage_prerequisite": 1030305,
        "stage_tag": 2,
        "stars": [[8]],
        "cost": 0,
        "user_exp": 0,
        "hero_exp": 0,
        "stage_first_clear_rewards": [[1, 50]],
        "drop_lib_id": 1010300,
        "drop_policy": "apply the pinned stage first-clear row only; generic story stage_drop is unverified",
    },
    "chapter_three_battle_reference": {
        "apc_commit": "9702320e9e33bae80e06d411d55520b2bdec2584",
        "chapter_id": 10303,
        "chapter_pre_chapter": [10302],
        "stages": {
            1030304: {"pre": [1030303], "stars": [[8], [1, 1], [4, 150]],
                      "standard_ids": [109], "hero_ids": [1084]},
            1030305: {"pre": [1030304], "stars": [[8], [1, 1], [2]],
                      "standard_ids": [109], "hero_ids": [1084]},
        },
        "cost_user_exp_hero_exp": [30, 80, 80],
        "resurrection_fee": {"field": 9, "item_id": 2, "amount_each": 100},
        "stage_drop_policy": "1010300 base only on first clear; stage_first_clear [1,50] is not an extra grant",
        "rewards": [[1, 50], [2, 3000], [40103, 1], [40202, 5], [35003, 1]],
        "trial_source_sha256": "28f72cbf97196bc9300addcc0943472dba4421dca5ef5dba1bb0749d35a7535e",
    },
    "chapter_early_mainline_reference": {
        "apc_commit": "9702320e9e33bae80e06d411d55520b2bdec2584",
        "chapter_two_sources": {
            "stage_meta_sha256": "e0b00c291303b42190598e28510613d4208743aa9975d25255d8a455e206b7c2",
            "stage_info_sha256": "a258599c7f49059afc475de01423b71a10d8b64783dcd53e1807afc7e11ab4c7",
            "first_clear_sha256": "84f61faf085c327e9a1f2b4c0490668c8cb9c6a3b1d71196870740c23feb8a80",
            "daily_drop_sha256": "4f54f4f30b444f2e370822a02aac1117962733764fe73571536586a6519cd0db",
            "drop_cfg_sha256": "924916e15d935ac18f89e6c8fff3778768cdd147710a0b593af1a4444e945d09",
            "trial_system_data_sha256": "f24d2eedbc954e9a19f3c6b764ad86321b5e7e43b265e7d7ffc2755064754a80",
        },
        "stages": sorted(EARLY_MAINLINE_STAGE_IDS),
        "story_rewards": "pinned stage_first_clear [[1,50]] only; replay has no rewards",
        "battle_rewards": "pinned APC drop base only on first clear, matching existing 1030304/5 policy; stage_first_clear [[1,50]] is not additive",
        "legacy_replay": "only these exact stages may bypass missing predecessor rows, and only when their own current 24009 row is already cleared; no first-clear rewards or cost",
    },
    "chapter_four_battle_reference": {
        "apc_commit": "9702320e9e33bae80e06d411d55520b2bdec2584",
        "chapter_id": 10304,
        "chapter_pre_chapter": [10303],
        "chapter_terminal_prerequisite": 1030306,
        "stages": {
            1030401: {"pre": [], "stars": [[8], [1, 1], [4, 120]],
                      "standard_ids": [319, 320], "hero_ids": [1148, 1059]},
            1030402: {"pre": [1030401], "stars": [[8], [13], [4, 120]],
                      "standard_ids": [101], "hero_ids": [1037]},
        },
        "cost_user_exp_hero_exp": [30, 30, 60],
        "resurrection_fee": {"field": 9, "item_id": 2, "amount_each": 100},
        "stage_drop_policy": "1010400 base only on first clear; stage_first_clear [1,50] is not an extra grant",
        "rewards": [[1, 50], [2, 3000], [40103, 1], [40202, 5], [35003, 1]],
        "trial_source_sha256": "28f72cbf97196bc9300addcc0943472dba4421dca5ef5dba1bb0749d35a7535e",
    },
    "chapter_four_remaining_reference": {
        "contract_path": "qa/resume-20261118/chapter-four-remaining-contracts.json",
        "contract_sha256": "7fb47c6242c791721b87eb712daf17fb1db2f2000fdc3106e7f927c0a90d58f3",
        "scope": "configuration only; 4-3 to 4-12 first-clear not exercised",
        "apc_commit": "9702320e9e33bae80e06d411d55520b2bdec2584",
        "chapter_id": 10304,
        "chapter_pre_chapter": [10303],
        "stages": list(range(1030403, 1030413)),
        "trial_standard_to_hero": {103: 1084, 104: 1011, 301: 1019,
                                    319: 1148, 320: 1059},
        "story_first_clear_policy": "stage_first_clear [[1,50]] only; the generic 1019999 base drop is unverified",
        "battle_first_clear_policy": "1010400 base only; stage_first_clear [[1,50]] is not an extra grant",
        "trial_source_sha256": "28f72cbf97196bc9300addcc0943472dba4421dca5ef5dba1bb0749d35a7535e",
    },
    "chapter_five_mainline_reference": {
        "apc_commit": "9702320e9e33bae80e06d411d55520b2bdec2584",
        "chapter_id": 10305,
        "chapter_pre_chapter": [10304],
        "chapter_terminal_prerequisite": 1030412,
        "ordered_stages": list(range(1030501, 1030509)),
        "drop_libraries": {"battle": 1010500, "story": 1019999},
        "drop_base_rewards": {
            1010500: [[1, 50], [2, 4000], [40103, 1], [40202, 6], [35004, 1]],
            1019999: [[1, 50], [2, 2000], [40102, 3]],
        },
        "drop_sources_sha256": {
            "client_DropCfg.lua.bytes": "473c21357f3360dce8a88a5c871867cb0353071fd62001570bef185845846e14",
            "apc_drop_cfg.json": "9cfdef9a4bc1b9451ecdaf10beb51174d2e663380e55d4c6be359adc21e346f9",
            "apc_daily_stage_drop_cfg.json": "322aadc5830f2ce4734e1287b3d5435a3dfb17696ce65722890bb110a128118f",
            "apc_stage_first_clear_rewards.json": "2f0524a55104092f4e9936339843c8f90104aa1e2eb31a5f32172421efab3de0",
            "apc_middleware.py": "e56aa985e3e2a910d37a6766b3549292ba9ae3fd2528363aee6d6f32f533718e",
        },
        "stage_first_clear_policy": "bounded first clear uses configured drop library base; the duplicate [[1,50]] stage_first_clear row is not added; replay has no rewards",
        "story_settlement": "client tag 2 stages 1030502/1030508 use local 54034/54035 mainline story settlement and apply the configured 1019999 base only on first clear",
        "drop_cfg_client_sha256": "473c21357f3360dce8a88a5c871867cb0353071fd62001570bef185845846e14",
        "resurrection_fee": {"report_field": 9, "item_id": 2, "amount_each": 100,
                              "missing_field": "default to zero only for structurally complete UDP reports on Chapter 5 ordinary battle stages; no accepted UDP report still rejects settlement",
                              "malformed_field": "duplicate, wrong-wire, negative, and overflow counts reject the report"},
        "story_cutscenes": _CHAPTER_FIVE_CUTSCENES,
        "entry_tag_note": "client tags are DEFAULT/BOSS/STORY; no native 54030 request capture proves whether DEFAULT and BOSS share the same entry payload",
        "client_stage_config_sha256": SOURCE_SHA256["BattleChapterStageCfg.lua.bytes"],
        "client_story_config_sha256": SOURCE_SHA256["StoryCfg.lua.bytes"],
        "trial_system_data_sha256": "f24d2eedbc954e9a19f3c6b764ad86321b5e7e43b265e7d7ffc2755064754a80",
    },
    "chapter_six_mainline_reference": {
        "apc_commit": "9702320e9e33bae80e06d411d55520b2bdec2584",
        "catalog_path": "qa/resume-20261118/mainline-chapter-six-catalog-20261120.json",
        "catalog_sha256": "39aec3f9110c9fbe542e15e88b89010df4b08349f2baf9c75d93a2a6472ca072",
        "chapter_id": 10106,
        "chapter_pre_chapter": [10305],
        "chapter_terminal_prerequisite": 1030508,
        "ordered_stages": list(range(1010601, 1010614)),
        "story_stages": [1010601, 1010607],
        "drop_lib_first_clear_rewards": {
            1010603: [[1, 150], [2, 10000], [40103, 2], [40202, 12], [35004, 2], [40102, 3]],
            1010607: [[1, 200], [2, 14000], [40103, 3], [40202, 18], [35004, 3], [40102, 3]],
            1010613: [[1, 300], [2, 24000], [40103, 6], [40202, 36], [35004, 6]],
        },
        "fallback_first_clear_rewards": [[1, 50], [2, 1000]],
        "reward_inventory_sources": {
            1: MAINLINE_ITEM_SOURCES[1], 2: MAINLINE_ITEM_SOURCES[2],
            40102: MAINLINE_ITEM_SOURCES[40102], 40103: MAINLINE_ITEM_SOURCES[40103],
            40202: MAINLINE_ITEM_SOURCES[40202], 35004: MAINLINE_ITEM_SOURCES[35004],
        },
        "stage_first_clear_policy": "use the configured drop-lib base when drop_lib_id is nonzero; otherwise use stage_first_clear fallback; never add both; repeats have no rewards",
        "resurrection_fee": {"report_field": 9, "item_id": 2, "amount_each": 100,
                              "missing_field": "default to zero on structurally complete UDP reports for Chapter 6 ordinary battle stages with resurrection fees; absent or malformed UDP reports still reject settlement"},
        "client_stage_config_sha256": SOURCE_SHA256["BattleChapterStageCfg.lua.bytes"],
        "trial_system_data_sha256": "f24d2eedbc954e9a19f3c6b764ad86321b5e7e43b265e7d7ffc2755064754a80",
        "fixed_trial_rows": {111: 1050, 112: 1058, 113: 1093, 115: 1099},
        "local_team_policy": "non-zero fixed rows are required in order; [0,1] is an optional local owned slot validated by the existing owned-team path; unconfigured empty hero_list stages use owned-team validation",
        "story_triggers": _CHAPTER_SIX_CUTSCENES,
        "story_trigger_sources_sha256": {
            "pc_StoryCfg.lua.bytes": "629ac69017af15601d4d80b407242a460e11069ea345a450c6a8ef5d280cacd5",
            "pc_StoryTriggerCfg.lua.bytes": "368093b9aafeb9aa7c97bbbb3917ff1affaf5f3370a4c3a507c28eccbdd501a8",
            "apc_stage_story_triggers.json": "b7f3b16205eff5a52bd9f539e820a44562bc7cf9249d07d569208cd332b1422a",
            "apc_stage_story_media_graph.json": "9eae41698b595fa9921b8eccb047fa8203833473a5cb10772d42782f61c37dd4",
        },
        "cleared_stage_replay_compatibility": "a current cleared Chapter 6 row may be replayed without reconstructing predecessor rows; replay still grants no first-clear rewards or cost",
    },
    "chapter_seven_eight_mainline_reference": {
        "apc_commit": "9702320e9e33bae80e06d411d55520b2bdec2584",
        "evidence_path": "qa/resume-20261118/chapter-seven-eight-evidence.json",
        "evidence_sha256": SOURCE_SHA256["qa/resume-20261118/chapter-seven-eight-evidence.json"],
        "chapters": {
            10107: {"pre_chapter": [10106], "terminal_stage": 1010710, "chest_stars": [9, 15, 28]},
            10108: {"pre_chapter": [10107], "terminal_stage": 1010811, "chest_stars": [9, 18, 31]},
        },
        "ordered_stages": list(range(1010701, 1010711)) + list(range(1010801, 1010812)),
        "battle_stages": sorted(prologue_rules.CHAPTER_SEVEN_EIGHT_BATTLE_RULES),
        "story_stage": 1010811,
        "stage_rows": CHAPTER_SEVEN_EIGHT_MAINLINE_STAGES,
        "story_triggers": _CHAPTER_SEVEN_EIGHT_CUTSCENES,
        "trial_standard_to_hero": {112: 1058, 114: 1050, 115: 1099},
        "drop_libraries": {1010708: 1010708, 1010709: 1010700, 1010710: 1010700,
                            1010807: 1010807, 1010808: 1010800, 1010809: 1010800,
                            1010810: 1010800, 1010811: 1019999},
        "first_clear_policy": "use drop-library base rows when configured; otherwise the fixed stage_first_clear rows; never add the duplicated stage_first_clear [1,50] row; repeats grant no drops, stamina, or EXP",
        "resurrection_fee": {"report_field": 9, "item_id": 2, "amount_each": 100,
                              "fee_stages": sorted(stage_id for stage_id, row in CHAPTER_SEVEN_EIGHT_MAINLINE_STAGES.items() if "resurrection_cost" in row),
                              "star_count_stages": [1010709, 1010809],
                              "star_count_without_fee": "preserve and validate UDP resurrection count for star condition 13 even when resurrection_cost is absent"},
        "source_sha256": {
            "PC_ChapterCfg.lua.bytes": SOURCE_SHA256["ChapterCfg.lua.bytes"],
            "PC_BattleChapterStageCfg.lua.bytes": SOURCE_SHA256["BattleChapterStageCfg.lua.bytes"],
            "PC_StoryCfg.lua.bytes": SOURCE_SHA256["StoryCfg.lua.bytes"],
            "PC_StoryTriggerCfg.lua.bytes": SOURCE_SHA256["StoryTriggerCfg.lua.bytes"],
            "APC_trial_system_data.json": SOURCE_SHA256["APC-5.0.5-v5_server/trial_system_data.json"],
            "APC_stage_info_cfg.json": SOURCE_SHA256["APC-5.0.5-v5_server/stage_info_cfg.json"],
            "APC_stage_first_clear_rewards.json": SOURCE_SHA256["APC-5.0.5-v5_server/stage_first_clear_rewards.json"],
            "APC_drop_cfg.json": SOURCE_SHA256["APC-5.0.5-v5_server/drop_cfg.json"],
            "APC_daily_stage_drop_cfg.json": SOURCE_SHA256["APC-5.0.5-v5_server/daily_stage_drop_cfg.json"],
            "APC_chapter_reward_cfg.json": SOURCE_SHA256["APC-5.0.5-v5_server/chapter_reward_cfg.json"],
            "APC_stage_story_triggers.json": SOURCE_SHA256["APC-5.0.5-v5_server/stage_story_triggers.json"],
            "APC_stage_story_media_graph.json": SOURCE_SHA256["APC-5.0.5-v5_server/stage_story_media_graph.json"],
        },
        "cleared_stage_replay_compatibility": "an existing clear row may be replayed without reconstructing new predecessor rows; repeats preserve stars and grant no first-clear rewards, stamina, or EXP",
    },
    "chapter_nine_ten_mainline_reference": {
        "apc_commit": "9702320e9e33bae80e06d411d55520b2bdec2584",
        "evidence_path": "qa/resume-20261118/chapter-nine-ten-evidence.json",
        "evidence_sha256": SOURCE_SHA256["qa/resume-20261118/chapter-nine-ten-evidence.json"],
        "chapters": {
            10109: {"pre_chapter": [10108], "terminal_stage": 1010912, "chest_stars": [9, 18, 32]},
            10110: {"pre_chapter": [10109], "terminal_stage": 1011019, "chest_stars": [13, 26, 51]},
        },
        "ordered_stages": list(range(1010901, 1010913)) + list(range(1011001, 1011020)),
        "battle_stages": sorted(prologue_rules.CHAPTER_NINE_TEN_BATTLE_RULES),
        "story_stages": [1010911, 1010912, 1011001, 1011018, 1011019],
        "stage_rows": CHAPTER_NINE_TEN_MAINLINE_STAGES,
        "story_triggers": _CHAPTER_NINE_TEN_CUTSCENES,
        "story_trigger_parameters": CHAPTER_NINE_TEN_STORY_TRIGGER_PARAMETERS,
        "trial_standard_to_hero": {119: 1099, 120: 1050, 113: 1093, 121: 1199,
                                   108404: 1084, 103803: 1038, 104202: 1042,
                                   109702: 1097, 1000601: 10006},
        "stage_1011011": {"trial_npc": [10006, 1000601], "optional_owned_slots": 2,
                           "revive_config": [2, 0], "resurrection_fee": 0,
                           "star_condition_14": [14, 1]},
        "drop_libraries": {1010906: 1010906, 1010912: 1010912,
                           1011001: 1019999, **{stage_id: 1011000 for stage_id in range(1011002, 1011018)},
                           1011018: 1019999, 1011019: 1019999},
        "fallback_first_clear_rewards": [[1, 50], [2, 1000]],
        "first_clear_policy": "use configured drop-library base rows when nonzero; otherwise use fixed stage first-clear rows; never add both; repeats grant no drops, stamina, or EXP",
        "reward_inventory_sources": {
            1: MAINLINE_ITEM_SOURCES[1], 2: MAINLINE_ITEM_SOURCES[2],
            40102: MAINLINE_ITEM_SOURCES[40102], 40103: MAINLINE_ITEM_SOURCES[40103],
            40202: MAINLINE_ITEM_SOURCES[40202], 35004: MAINLINE_ITEM_SOURCES[35004],
        },
        "resurrection": {
            "report_field": 9, "item_id": 2, "fee_each": 100,
            "fee_stages": sorted(stage_id for stage_id, row in CHAPTER_NINE_TEN_MAINLINE_STAGES.items()
                                  if row.get("resurrection_cost", 0) > 0),
            "star_count_stages": sorted(stage_id for stage_id, row in CHAPTER_NINE_TEN_MAINLINE_STAGES.items()
                                         if any(condition[0] in (13, 14)
                                                for condition in row.get("star_conditions", ()))),
            "star_count_independent_of_fee": True,
            "missing_field": "zero on structurally complete Chapter 9/10 ordinary battle UDP reports; malformed or incomplete UDP still rejects settlement",
        },
        "source_sha256": {
            "PC_ChapterCfg.lua.bytes": SOURCE_SHA256["ChapterCfg.lua.bytes"],
            "PC_BattleChapterStageCfg.lua.bytes": SOURCE_SHA256["BattleChapterStageCfg.lua.bytes"],
            "PC_StoryCfg.lua.bytes": SOURCE_SHA256["StoryCfg.lua.bytes"],
            "PC_StoryTriggerCfg.lua.bytes": SOURCE_SHA256["StoryTriggerCfg.lua.bytes"],
            "APC_trial_system_data.json": SOURCE_SHA256["APC-5.0.5-v5_server/trial_system_data.json"],
            "APC_HeroStandardSystemCfg.json": SOURCE_SHA256["qa/upstream-20261109/v5_server/hero_standard_system_cfg.json"],
            "APC_stage_info_cfg.json": SOURCE_SHA256["APC-5.0.5-v5_server/stage_info_cfg.json"],
            "APC_stage_first_clear_rewards.json": SOURCE_SHA256["APC-5.0.5-v5_server/stage_first_clear_rewards.json"],
            "APC_drop_cfg.json": SOURCE_SHA256["APC-5.0.5-v5_server/drop_cfg.json"],
            "APC_daily_stage_drop_cfg.json": SOURCE_SHA256["APC-5.0.5-v5_server/daily_stage_drop_cfg.json"],
            "APC_chapter_reward_cfg.json": SOURCE_SHA256["APC-5.0.5-v5_server/chapter_reward_cfg.json"],
            "APC_stage_story_triggers.json": SOURCE_SHA256["APC-5.0.5-v5_server/stage_story_triggers.json"],
            "APC_stage_story_media_graph.json": SOURCE_SHA256["APC-5.0.5-v5_server/stage_story_media_graph.json"],
        },
        "cleared_stage_replay_compatibility": "an existing clear row may be replayed without reconstructing the new predecessor rows; repeats preserve stars and grant no first-clear rewards, stamina, or EXP",
    },
    "chapter19_first_day": {
        "source": "APC f8e56eb27768301629401216d0a809ead22de594, new_player_cfg and BattleChapterStageCfg hashes above",
        "required_user_level": 60, "prior_chapter_terminal": 1031830,
        "trial_source_sha256": "28f72cbf97196bc9300addcc0943472dba4421dca5ef5dba1bb0749d35a7535e",
        "trial_is_temporary": True,
    },
    "chapter_current_clear_prerequisites": MAINLINE_CHAPTER_PREREQUISITES,
    "chapter_cutscene_story_to_stage": MAINLINE_STORY_IDS,
    "chapter_post_story_to_stage": POST_STORY_IDS,
    "chapter_seven_eight_story_triggers": _CHAPTER_SEVEN_EIGHT_CUTSCENES,
    "chapter_nine_ten_story_triggers": _CHAPTER_NINE_TEN_CUTSCENES,
    "chapter_eleven_stage_rows": CHAPTER_ELEVEN_MAINLINE_STAGES,
    "chapter_eleven_story_triggers": CHAPTER_ELEVEN_CUTSCENES,
    "chapter_eleven_story_trigger_parameters": CHAPTER_ELEVEN_STORY_TRIGGER_PARAMETERS,
    "chapter_eleven_source_sha256": CHAPTER_ELEVEN_DATA["source_sha256"],
    "ordinary_chapter_source": ordinary.SOURCE_SHA256,
    "chapter_nine_ten_story_trigger_parameters": CHAPTER_NINE_TEN_STORY_TRIGGER_PARAMETERS,
    "chapter_cutscene_policy": "pre-story requires an active owned ticket for the exact stage; post-story requires a clear; 12002 records 12001 history only",
    "hero_reward_policy": {"max_transcended_owned_only": MAX_TRANSCENDED_REWARD_HEROES,
        "stage": 1030007, "first_clear_only": True,
        "fragment_rewards": MAINLINE_HERO_FRAGMENT_REWARDS,
        "effect": "derive earned fragments from the first-clear intent into 14009.piece_list; no automatic fragment exchange",
        "notification": "17023 absolute normal_items fragment ids before 54033; no extra 14019 or full hero push",
        "capture_proof": {"initial_14009_ordinal": 32, "initial_piece_counts": {1039: 0, 1148: 0},
                          "17023_ordinals": {1039: 363, 1148: 364}, "request_index": 10}},
    "servant_acquisition": {"id": 2340001, "stage": 1, "is_locked": 0,
        "uid": "server chooses max current provider UID + 1; validate against current provider on replay"},
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()
EXPECTED_RULES_SHA256 = "28642f8fa89a472f678555e744428456bc091d571a37971ee797af6f91e3217a"
if RULES_SHA256 != EXPECTED_RULES_SHA256:
    raise RuntimeError("story replay rules hash mismatch")
