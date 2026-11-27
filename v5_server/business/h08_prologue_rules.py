"""Frozen, config-derived rules for supported new-prologue trial stages.

The trial templates below are generated from pinned client constants. The
1030001/2 templates are cross-checked against the 54003 wire sample; templates
for later stages are config-derived and identified as inferred. Compatibility
defaults absent from standard-hero tables are recorded separately and are not
attributed to HSS.
"""
from __future__ import annotations

from hashlib import sha256
import json
from v5_server.business import h09_chapter_empty_team as empty_team

EMPTY_TEAM_STAGES = empty_team.STAGES


SOURCE_SHA256 = {
    "qa/h08-battle-next-20261022/session-research/client-assets-story-20261022-a/BattleChapterStageCfg.lua.bytes": "e8c15891bc027d64515e479409e8c3a99bef7c061f09d518c56ba9d05a42cecb",
    "qa/h08-battle-next-20261022/session-research/client-assets-story-20261022-a/ChapterCfg.lua.bytes": "858712a01355e8b64b3dd5e4f4f14f300104000ec65c505793753b53a6024743",
    "qa/h07/prologue-player-current-assets-20261023/HeroStandardSystemCfg.lua.bytes": "a8dcc460692082d98097416b69eec46e18b87146cf546edd1bae10292870bdc6",
    "qa/h07/prologue-player-current-assets-20261023/HeroCfg.lua.bytes": "a506de2244fc4b9b8f88dfad45ec5445c83a07df4e3b8b876f8b7d4c152e414f",
    "qa/h07/formations-rules-20261022/ComboSkillCfg.lua.bytes": "eb46ac65477d8928e2b718b4ba9cb5907ddb6a97e300cbacb6ed2dc6c7330412",
    "qa/h07/current-chip-contract-20261022-a/ChipCfg.lua.bytes": "445e3d60b1cee20c85f4671388b5dae4e25c1e67032c365b2df996933d776223",
    "qa/h07/current-progression-star-20261018-a/HeroStarUpTemplateCfg.lua.bytes": "71f0b1c79c1c40cdddac4baff952c76dd1675ab5750d6f58655cdbfdbc10ee94",
    "qa/h07/current-progression-cfg-20261018-a/HeroStarSkillCfg.lua.bytes": "47d33e2dac20b38fe5e46c014e8d343610404839944f7d803ec0b1f68ae0b6ce",
    "qa/h07/current-exp-contract-20261021-a/GameLevelSetting.lua.bytes": "abb05af2e7541892f47d399b9a0ea383a044c3adb2ad52c54399d639ced0a4b6",
    "qa/h07/current-exp-contract-20261021-a/HeroTools.lua.bytes": "7116103716b455f65a77ce0a7a6d9b3157e5c07447425ba148d7d23829ec6d30",
    "qa/h07/prologue-player-template-assets-20261023/BattleTeamDataTemplate.lua.bytes": "0318657f6746d23fc183141fd6bd2e16f0ba5d7d2d311431724e1bcbeae5b552",
    "qa/h07/prologue-player-template-assets-20261023/CooperationHeroDataTemplate.lua.bytes": "d8d0a47374a32c66a1b6e99eababbd1c1317051275deeb704f8c1cce4c1ec5e4",
    "qa/h07/prologue-player-template-assets-20261023/TemplateHeroDataTemplate.lua.bytes": "918bf5ea967837855002e9506d8265de5c18bc58b6618b5eff895e0b7eee33a1",
    "v5_server/artifacts/app307-resource321-static/schema.json": "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0",
    "prologue_trial_wire_sample.decoded.json": "c7e1e8fe9813efa152696d013c36abcb22e47d44c5d36f3a7fc04816871d5557",
    "mainline_first_clear.decoded.json": "a351703df70e85706759a42ff8b8021d25d4452df1f5b5a9c48a5dbb0719e5ea",
    "qa/upstream-20261109/v5_server/trial_system_data.json": "28f72cbf97196bc9300addcc0943472dba4421dca5ef5dba1bb0749d35a7535e",
    "APC-5.0.5-v5_server/trial_system_data.json": "f24d2eedbc954e9a19f3c6b764ad86321b5e7e43b265e7d7ffc2755064754a80",
    "qa/resume-20261118/chapter-seven-eight-evidence.json": "a217606aa812f5a1851a797809da642d060947342b12750ec0ea1f4750b9e417",
    "qa/resume-20261118/chapter-nine-ten-evidence.json": "abb364e0090eaa10916c6cc6a007fa949eac5fbe5984f098fbeec9d7d5a86b94",
    "qa/resume-20261118/chapter-nine-ten-trial-cards.json": "ec97b54a679291e6939166accd7efdc7a1221cfa78ee7785213117d42a63d75d",
    "qa/upstream-20261109/v5_server/hero_standard_system_cfg.json": "303faadb412d4ed534afb22588e20d96de860b44a91ee0ece0f93b23ec2029cb",
    "APC-5.0.5-v5_server/stage_info_cfg.json": "a258599c7f49059afc475de01423b71a10d8b64783dcd53e1807afc7e11ab4c7",
    "APC-5.0.5-v5_server/stage_first_clear_rewards.json": "84f61faf085c327e9a1f2b4c0490668c8cb9c6a3b1d71196870740c23feb8a80",
    "APC-5.0.5-v5_server/drop_cfg.json": "924916e15d935ac18f89e6c8fff3778768cdd147710a0b593af1a4444e945d09",
    "APC-5.0.5-v5_server/daily_stage_drop_cfg.json": "4f54f4f30b444f2e370822a02aac1117962733764fe73571536586a6519cd0db",
    "APC-5.0.5-v5_server/chapter_reward_cfg.json": "3dca4d58d586f7432db0cd9afd722ef504622e2c6ef0f73c6712c433b20fffb4",
    "APC-5.0.5-v5_server/stage_story_triggers.json": "b7f3b16205eff5a52bd9f539e820a44562bc7cf9249d07d569208cd332b1422a",
    "APC-5.0.5-v5_server/stage_story_media_graph.json": "9eae41698b595fa9921b8eccb047fa8203833473a5cb10772d42782f61c37dd4",
}



# Each row matches BattleChapterStageCfg[stage_id] and ChapterCfg[10300].
# prerequisites comes from pre_need_unlock_id_list; standard_ids are the
# ordered type-2 hero references read from static stage configuration.
STAGES = {
    1030001: {
        "chapter_id": 10300,
        "prerequisites": (),
        "cost": 10,
        "user_exp": 20,
        "hero_exp": 20,
        "standard_ids": (318,),
        "star_conditions": ((8,), (1, 1), (4, 300)),
        "drop_lib_id": 0,
        "team_type": 1,
        "cont_id": 0,
    },
    1030002: {
        "chapter_id": 10300,
        "prerequisites": (1030001,),
        "cost": 10,
        "user_exp": 20,
        "hero_exp": 20,
        "standard_ids": (318, 251),
        "star_conditions": ((8,), (1, 1), (4, 300)),
        "drop_lib_id": 0,
        "team_type": 1,
        "cont_id": 0,
    },
    1030003: {
        "chapter_id": 10300,
        "prerequisites": (1030002,),
        "cost": 10,
        "user_exp": 20,
        "hero_exp": 20,
        "standard_ids": (251,),
        "star_conditions": ((8,), (1, 1), (4, 300)),
        "drop_lib_id": 0,
        "team_type": 1,
        "cont_id": 0,
    },
    1030004: {
        "chapter_id": 10300,
        "prerequisites": (1030003,),
        "cost": 10,
        "user_exp": 20,
        "hero_exp": 20,
        "standard_ids": (251, 252, 253),
        "star_conditions": ((8,), (1, 1), (4, 300)),
        "drop_lib_id": 0,
        "team_type": 1,
        "cont_id": 0,
    },
    1030005: {
        "chapter_id": 10300,
        "prerequisites": (1030004,),
        "cost": 10,
        "user_exp": 20,
        "hero_exp": 20,
        "standard_ids": (318,),
        "star_conditions": ((8,), (1, 1), (4, 300)),
        "drop_lib_id": 0,
        "team_type": 1,
        "cont_id": 0,
    },
    1030006: {
        "chapter_id": 10300,
        "prerequisites": (1030005,),
        "cost": 10,
        "user_exp": 20,
        "hero_exp": 20,
        "standard_ids": (251, 252, 253),
        "star_conditions": ((8,), (1, 1), (4, 300)),
        "drop_lib_id": 0,
        "team_type": 1,
        "cont_id": 0,
    },
    1030007: {
        "chapter_id": 10300, "prerequisites": (1030006,),
        "cost": 10, "user_exp": 20, "hero_exp": 20,
        "standard_ids": (318,),
        "star_conditions": ((8,), (1, 1), (4, 300)),
        "drop_lib_id": 1010006, "team_type": 1, "cont_id": 0,
    },
    1030108: {
        "chapter_id": 10301, "prerequisites": (1030103,),
        "cost": 15, "user_exp": 40, "hero_exp": 40,
        "standard_ids": (),
        "star_conditions": ((8,), (1, 1), (4, 120)),
        "drop_lib_id": 1010103, "team_type": 0, "cont_id": 0,
    },
    # APC 5.0.3 stage_info_cfg/new_player_cfg: the second owned-team branch.
    # BattleChapterStageCfg.lua.bytes e8c15891... confirms all three star rules.
    1030109: {
        "chapter_id": 10301, "prerequisites": (1030108,),
        "cost": 15, "user_exp": 40, "hero_exp": 40,
        "standard_ids": (),
        "star_conditions": ((8,), (1, 1), (4, 120)),
        "drop_lib_id": 1010103, "team_type": 0, "cont_id": 0,
    },
    1030203: {
        "chapter_id": 10302, "prerequisites": (1030202,),
        "cost": 20, "user_exp": 60, "hero_exp": 60,
        "standard_ids": (100101,),
        "star_conditions": ((8,), (1, 1), (4, 120)),
        "drop_lib_id": 1010200, "team_type": 1, "cont_id": 0,
    },
    1030206: {
        "chapter_id": 10302, "prerequisites": (1030205,),
        "cost": 20, "user_exp": 60, "hero_exp": 60,
        "standard_ids": (109, 116603),
        "star_conditions": ((8,), (13,), (4, 120)),
        "drop_lib_id": 1010200, "team_type": 1, "cont_id": 0,
    },
    1030303: {
        "chapter_id": 10303, "prerequisites": (1030302,),
        "cost": 30, "user_exp": 80, "hero_exp": 80,
        "standard_ids": (116603,),
        "star_conditions": ((8,), (1, 1), (4, 120)),
        "drop_lib_id": 1010300, "team_type": 1, "cont_id": 0,
    },
    1030304: {
        "chapter_id": 10303, "prerequisites": (1030303,),
        "cost": 30, "user_exp": 80, "hero_exp": 80,
        "standard_ids": (109,),
        "star_conditions": ((8,), (1, 1), (4, 150)),
        "drop_lib_id": 1010300, "team_type": 1, "cont_id": 0,
    },
    1030305: {
        "chapter_id": 10303, "prerequisites": (1030304,),
        "cost": 30, "user_exp": 80, "hero_exp": 80,
        "standard_ids": (109,),
        "star_conditions": ((8,), (1, 1), (2,)),
        "drop_lib_id": 1010300, "team_type": 1, "cont_id": 0,
    },
    1030401: {
        "chapter_id": 10304, "prerequisites": (),
        "cost": 30, "user_exp": 30, "hero_exp": 60,
        "standard_ids": (319, 320),
        "star_conditions": ((8,), (1, 1), (4, 120)),
        "drop_lib_id": 1010400, "team_type": 1, "cont_id": 0,
    },
    1030402: {
        "chapter_id": 10304, "prerequisites": (1030401,),
        "cost": 30, "user_exp": 30, "hero_exp": 60,
        "standard_ids": (101,),
        "star_conditions": ((8,), (13,), (4, 120)),
        "drop_lib_id": 1010400, "team_type": 1, "cont_id": 0,
    },
    1030404: {
        "chapter_id": 10304, "prerequisites": (1030403,),
        "cost": 30, "user_exp": 30, "hero_exp": 60,
        "standard_ids": (103, 104, 301),
        "star_conditions": ((8,), (1, 1), (2,)),
        "drop_lib_id": 1010400, "team_type": 1, "cont_id": 0,
    },
    1030405: {
        "chapter_id": 10304, "prerequisites": (1030404,),
        "cost": 30, "user_exp": 30, "hero_exp": 60,
        "standard_ids": (319, 320),
        "star_conditions": ((8,), (1, 1), (4, 180)),
        "drop_lib_id": 1010400, "team_type": 1, "cont_id": 0,
    },
    1030408: {
        "chapter_id": 10304, "prerequisites": (1030407,),
        "cost": 30, "user_exp": 30, "hero_exp": 60,
        "standard_ids": (103, 104, 301),
        "star_conditions": ((8,), (1, 1), (4, 120)),
        "drop_lib_id": 1010400, "team_type": 1, "cont_id": 0,
    },
    1030409: {
        "chapter_id": 10304, "prerequisites": (1030408,),
        "cost": 30, "user_exp": 30, "hero_exp": 60,
        "standard_ids": (103, 104, 301),
        "star_conditions": ((8,), (1, 1), (4, 120)),
        "drop_lib_id": 1010400, "team_type": 1, "cont_id": 0,
    },
    1030410: {
        "chapter_id": 10304, "prerequisites": (1030409,),
        "cost": 30, "user_exp": 30, "hero_exp": 60,
        "standard_ids": (319, 320),
        "star_conditions": ((8,), (1, 1), (4, 120)),
        "drop_lib_id": 1010400, "team_type": 1, "cont_id": 0,
    },
    1030411: {
        "chapter_id": 10304, "prerequisites": (1030410,),
        "cost": 30, "user_exp": 30, "hero_exp": 60,
        "standard_ids": (103, 104, 301),
        "star_conditions": ((8,), (1, 1), (2,)),
        "drop_lib_id": 1010400, "team_type": 1, "cont_id": 0,
    },
    1030412: {
        "chapter_id": 10304, "prerequisites": (1030411,),
        "cost": 30, "user_exp": 30, "hero_exp": 60,
        "standard_ids": (103, 104, 301),
        "star_conditions": ((8,), (1, 1), (4, 180)),
        "drop_lib_id": 1010400, "team_type": 1, "cont_id": 0,
    },
    1030501: {
        "chapter_id": 10305, "prerequisites": (),
        "cost": 40, "user_exp": 40, "hero_exp": 80,
        "standard_ids": (107,),
        "star_conditions": ((8,), (1, 1), (2,)),
        "drop_lib_id": 1010500, "team_type": 1, "cont_id": 0,
    },
    1030503: {
        "chapter_id": 10305, "prerequisites": (1030502,),
        "cost": 40, "user_exp": 40, "hero_exp": 80,
        "standard_ids": (305, 109, 104),
        "star_conditions": ((8,), (1, 1), (2,)),
        "drop_lib_id": 1010500, "team_type": 1, "cont_id": 0,
    },
    1030504: {
        "chapter_id": 10305, "prerequisites": (1030503,),
        "cost": 40, "user_exp": 40, "hero_exp": 80,
        "standard_ids": (116603,),
        "star_conditions": ((8,), (14, 2), (14, 1)),
        "drop_lib_id": 1010500, "team_type": 1, "cont_id": 0,
    },
    1030505: {
        "chapter_id": 10305, "prerequisites": (1030504,),
        "cost": 40, "user_exp": 40, "hero_exp": 80,
        "standard_ids": (305, 109, 104),
        "star_conditions": ((8,), (1, 1), (4, 150)),
        "drop_lib_id": 1010500, "team_type": 1, "cont_id": 0,
    },
    1030506: {
        "chapter_id": 10305, "prerequisites": (1030505,),
        "cost": 40, "user_exp": 40, "hero_exp": 80,
        "standard_ids": (305,),
        "star_conditions": ((8,), (1, 1), (4, 120)),
        "drop_lib_id": 1010500, "team_type": 1, "cont_id": 0,
    },
    1030507: {
        "chapter_id": 10305, "prerequisites": (1030506,),
        "cost": 40, "user_exp": 40, "hero_exp": 80,
        "standard_ids": (305, 109, 116603),
        "star_conditions": ((8,), (13,), (14, 1)),
        "drop_lib_id": 1010500, "team_type": 1, "cont_id": 0,
    },
    1031901: {"chapter_id": 10119, "prerequisites": (1031928,), "cost": 10,
              "user_exp": 10, "hero_exp": 20, "standard_ids": (179,),
              "star_conditions": (), "drop_lib_id": 0, "team_type": -1, "cont_id": 0},
    1031902: {"chapter_id": 10119, "prerequisites": (1031930,), "cost": 10,
              "user_exp": 10, "hero_exp": 20, "standard_ids": (179, 180),
              "star_conditions": (), "drop_lib_id": 0, "team_type": -1, "cont_id": 0},
}

# The fixed non-zero slots are standard-system row IDs. The [0, 1] slot is
# handled as a locally available optional owned-hero slot; its client meaning
# remains unverified.
CHAPTER_SIX_BATTLE_RULES = {
    1010602: {"pre": (1010601,), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "slots": ((1050, 111), (1093, 113), (0, 1)),
              "star_conditions": ((8,), (1, 1), (4, 120)), "drop_lib_id": 0},
    1010603: {"pre": (1010602,), "cost": 40, "user_exp": 40, "hero_exp": 0,
              "slots": ((1050, 111), (0, 1), (0, 1)),
              "star_conditions": ((8,), (13,), (4, 120)), "drop_lib_id": 1010603},
    1010604: {"pre": (1010603,), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "slots": (), "star_conditions": ((8,), (1, 1), (4, 120)), "drop_lib_id": 0},
    1010605: {"pre": (1010604,), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "slots": (), "star_conditions": ((8,), (1, 1), (4, 120)), "drop_lib_id": 0},
    1010606: {"pre": (1010605,), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "slots": (), "star_conditions": ((8,), (1, 1), (4, 150)), "drop_lib_id": 0},
    1010608: {"pre": (1010607,), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "slots": (), "star_conditions": ((8,), (1, 1), (4, 120)), "drop_lib_id": 0},
    1010609: {"pre": (1010608,), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "slots": (), "star_conditions": ((8,), (1, 1), (4, 120)), "drop_lib_id": 0},
    1010610: {"pre": (1010609,), "cost": 40, "user_exp": 40, "hero_exp": 0,
              "slots": ((1058, 112), (0, 1), (0, 1)),
              "star_conditions": ((8,), (13,), (14, 2)), "drop_lib_id": 0},
    1010611: {"pre": (1010610,), "cost": 40, "user_exp": 40, "hero_exp": 0,
              "slots": ((1093, 113), (0, 1), (0, 1)),
              "star_conditions": ((8,), (13,), (14, 2)), "drop_lib_id": 0},
    1010612: {"pre": (1010611,), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "slots": ((1093, 113), (0, 1), (0, 1)),
              "star_conditions": ((8,), (1, 1), (4, 150)), "drop_lib_id": 0},
    1010613: {"pre": (1010612,), "cost": 40, "user_exp": 40, "hero_exp": 80,
              "slots": ((1093, 113), (1099, 115), (0, 1)),
              "star_conditions": ((8,), (1, 1), (4, 150)), "drop_lib_id": 1010613},
}
CHAPTER_SIX_FIXED_STANDARD_IDS = {
    stage_id: tuple(template_id for hero_id, template_id in row["slots"] if hero_id)
    for stage_id, row in CHAPTER_SIX_BATTLE_RULES.items()
}
CHAPTER_SIX_OPEN_SLOTS = {
    stage_id: sum(hero_id == 0 and template_id == 1 for hero_id, template_id in row["slots"])
    for stage_id, row in CHAPTER_SIX_BATTLE_RULES.items()
}
CHAPTER_SIX_HYBRID_STAGES = frozenset(
    stage_id for stage_id in CHAPTER_SIX_BATTLE_RULES
    if CHAPTER_SIX_FIXED_STANDARD_IDS[stage_id] and CHAPTER_SIX_OPEN_SLOTS[stage_id]
)
CHAPTER_SIX_OWNED_STAGES = frozenset({1010604, 1010605, 1010606, 1010608, 1010609})

CHAPTER_SEVEN_EIGHT_BATTLE_RULES = {
    1010701: {"chapter_id": 10107, "pre": (), "cost": 40, "user_exp": 40, "hero_exp": 80, "slots": (), "star_conditions": ((8,), (1, 1), (4, 120)), "drop_lib_id": 0},
    1010702: {"chapter_id": 10107, "pre": (1010701,), "cost": 40, "user_exp": 40, "hero_exp": 80, "slots": ((1099, 115), (0, 1), (0, 1)), "star_conditions": ((8,), (1, 1), (2,)), "drop_lib_id": 0, "resurrection_cost": 100},
    1010703: {"chapter_id": 10107, "pre": (1010702,), "cost": 40, "user_exp": 40, "hero_exp": 0, "slots": ((1050, 114), (0, 1), (0, 1)), "star_conditions": ((8,), (14, 2), (4, 150)), "drop_lib_id": 0, "resurrection_cost": 100},
    1010704: {"chapter_id": 10107, "pre": (1010703,), "cost": 40, "user_exp": 40, "hero_exp": 0, "slots": ((1099, 115), (0, 1), (0, 1)), "star_conditions": ((8,),), "drop_lib_id": 0, "resurrection_cost": 100},
    1010705: {"chapter_id": 10107, "pre": (1010704,), "cost": 40, "user_exp": 40, "hero_exp": 80, "slots": ((1099, 115), (0, 1), (0, 1)), "star_conditions": ((8,), (1, 1), (2,)), "drop_lib_id": 0, "resurrection_cost": 100},
    1010706: {"chapter_id": 10107, "pre": (1010705,), "cost": 40, "user_exp": 40, "hero_exp": 80, "slots": ((1058, 112), (0, 1), (0, 1)), "star_conditions": ((8,), (1, 1), (4, 120)), "drop_lib_id": 0, "resurrection_cost": 100},
    1010707: {"chapter_id": 10107, "pre": (1010706,), "cost": 40, "user_exp": 40, "hero_exp": 80, "slots": ((1058, 112), (0, 1), (0, 1)), "star_conditions": ((8,), (1, 1), (4, 120)), "drop_lib_id": 0, "resurrection_cost": 100},
    1010708: {"chapter_id": 10107, "pre": (1010707,), "cost": 40, "user_exp": 40, "hero_exp": 80, "slots": ((1058, 112), (0, 1), (0, 1)), "star_conditions": ((8,), (1, 1), (2,)), "drop_lib_id": 1010708, "resurrection_cost": 100},
    1010709: {"chapter_id": 10107, "pre": (1010708,), "cost": 40, "user_exp": 40, "hero_exp": 0, "slots": (), "star_conditions": ((8,), (13,), (4, 120)), "drop_lib_id": 1010700},
    1010710: {"chapter_id": 10107, "pre": (1010709,), "cost": 40, "user_exp": 40, "hero_exp": 80, "slots": (), "star_conditions": ((8,), (1, 1), (4, 150)), "drop_lib_id": 1010700},
    1010801: {"chapter_id": 10108, "pre": (), "cost": 40, "user_exp": 40, "hero_exp": 80, "slots": ((1050, 114), (1099, 115), (0, 1)), "star_conditions": ((8,), (1, 1), (2,)), "drop_lib_id": 0, "resurrection_cost": 100},
    1010802: {"chapter_id": 10108, "pre": (1010801,), "cost": 40, "user_exp": 40, "hero_exp": 80, "slots": ((1050, 114), (1099, 115), (0, 1)), "star_conditions": ((8,), (1, 1), (2,)), "drop_lib_id": 0, "resurrection_cost": 100},
    1010803: {"chapter_id": 10108, "pre": (1010802,), "cost": 40, "user_exp": 40, "hero_exp": 80, "slots": ((1050, 114), (1099, 115), (0, 1)), "star_conditions": ((8,), (1, 1), (4, 150)), "drop_lib_id": 0, "resurrection_cost": 100},
    1010804: {"chapter_id": 10108, "pre": (1010803,), "cost": 40, "user_exp": 40, "hero_exp": 80, "slots": ((1099, 115), (1050, 114), (0, 1)), "star_conditions": ((8,), (1, 1), (2,)), "drop_lib_id": 0, "resurrection_cost": 100},
    1010805: {"chapter_id": 10108, "pre": (1010804,), "cost": 40, "user_exp": 40, "hero_exp": 80, "slots": ((1099, 115), (1050, 114), (0, 1)), "star_conditions": ((8,), (1, 1), (2,)), "drop_lib_id": 0, "resurrection_cost": 100},
    1010806: {"chapter_id": 10108, "pre": (1010805,), "cost": 40, "user_exp": 40, "hero_exp": 80, "slots": ((1099, 115), (1050, 114), (0, 1)), "star_conditions": ((8,), (1, 1), (4, 120)), "drop_lib_id": 0, "resurrection_cost": 100},
    1010807: {"chapter_id": 10108, "pre": (1010806,), "cost": 40, "user_exp": 40, "hero_exp": 80, "slots": ((1099, 115), (1050, 114), (0, 1)), "star_conditions": ((8,), (1, 1), (4, 150)), "drop_lib_id": 1010807, "resurrection_cost": 100},
    1010808: {"chapter_id": 10108, "pre": (1010807,), "cost": 40, "user_exp": 40, "hero_exp": 80, "slots": (), "star_conditions": ((8,), (1, 1), (2,)), "drop_lib_id": 1010800},
    1010809: {"chapter_id": 10108, "pre": (1010808,), "cost": 40, "user_exp": 40, "hero_exp": 0, "slots": (), "star_conditions": ((8,), (13,), (4, 150)), "drop_lib_id": 1010800, "resurrection_cost": 100},
    1010810: {"chapter_id": 10108, "pre": (1010809,), "cost": 40, "user_exp": 40, "hero_exp": 80, "slots": (), "star_conditions": ((8,), (1, 1), (4, 150)), "drop_lib_id": 1010800},
}
CHAPTER_SEVEN_EIGHT_FIXED_STANDARD_IDS = {
    stage_id: tuple(template_id for hero_id, template_id in row["slots"] if hero_id)
    for stage_id, row in CHAPTER_SEVEN_EIGHT_BATTLE_RULES.items()
}
CHAPTER_SEVEN_EIGHT_OPEN_SLOTS = {
    stage_id: sum(hero_id == 0 and template_id == 1 for hero_id, template_id in row["slots"])
    for stage_id, row in CHAPTER_SEVEN_EIGHT_BATTLE_RULES.items()
}
CHAPTER_SEVEN_EIGHT_HYBRID_STAGES = frozenset(
    stage_id for stage_id in CHAPTER_SEVEN_EIGHT_BATTLE_RULES
    if CHAPTER_SEVEN_EIGHT_FIXED_STANDARD_IDS[stage_id] and CHAPTER_SEVEN_EIGHT_OPEN_SLOTS[stage_id]
)
CHAPTER_SEVEN_EIGHT_OWNED_STAGES = frozenset({1010701, 1010709, 1010710, 1010808, 1010809, 1010810})

CHAPTER_NINE_TEN_BATTLE_RULES = {
    1010901: {"chapter_id": 10109, "pre": (), "cost": 40, "user_exp": 40, "hero_exp": 80, "slots": (), "team_type": (1, 0), "chip_list": (), "star_conditions": ((8,), (1, 1), (4, 120)), "drop_lib_id": 0},
    1010902: {"chapter_id": 10109, "pre": (1010901,), "cost": 40, "user_exp": 40, "hero_exp": 80, "slots": (), "team_type": (1, 0), "chip_list": (), "star_conditions": ((8,), (1, 1), (4, 120)), "drop_lib_id": 0},
    1010903: {"chapter_id": 10109, "pre": (1010902,), "cost": 40, "user_exp": 40, "hero_exp": 80, "slots": (), "team_type": (1, 0), "chip_list": (), "star_conditions": ((8,), (1, 1), (4, 150)), "drop_lib_id": 0},
    1010904: {"chapter_id": 10109, "pre": (1010903,), "cost": 40, "user_exp": 40, "hero_exp": 80, "slots": (), "team_type": (1, 0), "chip_list": (), "star_conditions": ((8,), (1, 1), (4, 120)), "drop_lib_id": 0},
    1010905: {"chapter_id": 10109, "pre": (1010904,), "cost": 40, "user_exp": 40, "hero_exp": 80, "slots": (), "team_type": (1, 0), "chip_list": (), "star_conditions": ((8,), (1, 1), (4, 120)), "drop_lib_id": 0},
    1010906: {"chapter_id": 10109, "pre": (1010905,), "cost": 40, "user_exp": 40, "hero_exp": 80, "slots": (), "team_type": (1, 0), "chip_list": (), "star_conditions": ((8,), (1, 1), (4, 120)), "drop_lib_id": 1010906},
    1010907: {"chapter_id": 10109, "pre": (1010906,), "cost": 40, "user_exp": 40, "hero_exp": 80, "slots": (), "team_type": (1, 0), "chip_list": (), "star_conditions": ((8,), (1, 1), (4, 150)), "drop_lib_id": 0},
    1010908: {"chapter_id": 10109, "pre": (1010907,), "cost": 40, "user_exp": 40, "hero_exp": 0, "slots": ((1099, 119), (1050, 120), (1093, 113)), "team_type": (1, -1), "chip_list": (6, 104, 105), "star_conditions": ((8,), (14, 1), (4, 150)), "drop_lib_id": 0, "resurrection_cost": 100},
    1010909: {"chapter_id": 10109, "pre": (1010908,), "cost": 40, "user_exp": 40, "hero_exp": 80, "slots": ((1050, 120), (1099, 119), (1093, 113)), "team_type": (1, -1), "chip_list": (6, 104, 105), "star_conditions": ((8,), (1, 1), (4, 150)), "drop_lib_id": 0, "resurrection_cost": 100},
    1010910: {"chapter_id": 10109, "pre": (1010909,), "cost": 40, "user_exp": 40, "hero_exp": 0, "slots": ((1199, 121), (1050, 120), (0, 1)), "team_type": (1, -1), "chip_list": (6, 104, 105), "star_conditions": ((8,), (14, 1), (4, 150)), "drop_lib_id": 0, "resurrection_cost": 100},
    1011002: {"chapter_id": 10110, "pre": (1011001,), "cost": 40, "user_exp": 40, "hero_exp": 0, "slots": ((1084, 108404), (1038, 103803), (0, 1)), "team_type": (1, -1), "chip_list": (0,), "star_conditions": ((8,), (14, 1), (4, 120)), "drop_lib_id": 1011000, "resurrection_cost": 100},
    1011003: {"chapter_id": 10110, "pre": (1011002,), "cost": 40, "user_exp": 40, "hero_exp": 0, "slots": ((1038, 103803), (1084, 108404), (0, 1)), "team_type": (1, -1), "chip_list": (0,), "star_conditions": ((8,), (14, 1), (4, 120)), "drop_lib_id": 1011000, "resurrection_cost": 100},
    1011004: {"chapter_id": 10110, "pre": (1011003,), "cost": 40, "user_exp": 40, "hero_exp": 0, "slots": ((1042, 104202), (1097, 109702), (1038, 103803)), "team_type": (1, -1), "chip_list": (0,), "star_conditions": ((8,), (14, 1), (4, 120)), "drop_lib_id": 1011000, "resurrection_cost": 100},
    1011005: {"chapter_id": 10110, "pre": (1011004,), "cost": 40, "user_exp": 40, "hero_exp": 0, "slots": ((1042, 104202), (1097, 109702), (1038, 103803)), "team_type": (1, -1), "chip_list": (0,), "star_conditions": ((8,), (14, 1), (4, 120)), "drop_lib_id": 1011000, "resurrection_cost": 100},
    1011006: {"chapter_id": 10110, "pre": (1011005,), "cost": 40, "user_exp": 40, "hero_exp": 0, "slots": ((1097, 109702), (1042, 104202), (1038, 103803)), "team_type": (1, -1), "chip_list": (0,), "star_conditions": ((8,), (13,), (14, 1)), "drop_lib_id": 1011000, "resurrection_cost": 100},
    1011007: {"chapter_id": 10110, "pre": (1011006,), "cost": 40, "user_exp": 40, "hero_exp": 0, "slots": ((1084, 108404), (1097, 109702), (1038, 103803)), "team_type": (1, -1), "chip_list": (0,), "star_conditions": ((8,), (13,), (14, 1)), "drop_lib_id": 1011000, "resurrection_cost": 100},
    1011008: {"chapter_id": 10110, "pre": (1011007,), "cost": 40, "user_exp": 40, "hero_exp": 0, "slots": ((1042, 104202), (1084, 108404), (0, 1)), "team_type": (1, -1), "chip_list": (0,), "star_conditions": ((8,), (14, 1), (4, 120)), "drop_lib_id": 1011000, "resurrection_cost": 100},
    1011009: {"chapter_id": 10110, "pre": (1011008,), "cost": 40, "user_exp": 40, "hero_exp": 0, "slots": ((1042, 104202), (1084, 108404), (0, 1)), "team_type": (1, -1), "chip_list": (0,), "star_conditions": ((8,), (14, 1), (4, 120)), "drop_lib_id": 1011000, "resurrection_cost": 100},
    1011010: {"chapter_id": 10110, "pre": (1011009,), "cost": 40, "user_exp": 40, "hero_exp": 0, "slots": ((1042, 104202), (1084, 108404), (0, 1)), "team_type": (1, -1), "chip_list": (0,), "star_conditions": ((8,), (14, 1), (4, 150)), "drop_lib_id": 1011000, "resurrection_cost": 100},
    1011011: {"chapter_id": 10110, "pre": (1011010,), "cost": 40, "user_exp": 40, "hero_exp": 0, "slots": ((10006, 1000601), (0, 1), (0, 1)), "team_type": (1, -1), "chip_list": (0,), "star_conditions": ((8,), (14, 1), (4, 80)), "drop_lib_id": 1011000, "resurrection_cost": 0},
    1011012: {"chapter_id": 10110, "pre": (1011011,), "cost": 40, "user_exp": 40, "hero_exp": 80, "slots": (), "team_type": (1, 0), "chip_list": (), "star_conditions": ((8,), (1, 1), (4, 150)), "drop_lib_id": 1011000},
    1011013: {"chapter_id": 10110, "pre": (1011012,), "cost": 40, "user_exp": 40, "hero_exp": 80, "slots": (), "team_type": (1, 0), "chip_list": (), "star_conditions": ((8,), (1, 1), (4, 120)), "drop_lib_id": 1011000},
    1011014: {"chapter_id": 10110, "pre": (1011013,), "cost": 40, "user_exp": 40, "hero_exp": 80, "slots": (), "team_type": (1, 0), "chip_list": (), "star_conditions": ((8,), (1, 1), (4, 120)), "drop_lib_id": 1011000},
    1011015: {"chapter_id": 10110, "pre": (1011014,), "cost": 40, "user_exp": 40, "hero_exp": 80, "slots": (), "team_type": (1, 0), "chip_list": (), "star_conditions": ((8,), (1, 1), (4, 150)), "drop_lib_id": 1011000},
    1011016: {"chapter_id": 10110, "pre": (1011015,), "cost": 40, "user_exp": 40, "hero_exp": 80, "slots": (), "team_type": (1, 0), "chip_list": (), "star_conditions": ((8,), (1, 1), (4, 120)), "drop_lib_id": 1011000},
    1011017: {"chapter_id": 10110, "pre": (1011016,), "cost": 40, "user_exp": 40, "hero_exp": 80, "slots": (), "team_type": (1, 0), "chip_list": (), "star_conditions": ((8,), (1, 1), (4, 150)), "drop_lib_id": 1011000},
}
CHAPTER_NINE_TEN_FIXED_STANDARD_IDS = {
    stage_id: tuple(template_id for hero_id, template_id in row["slots"] if hero_id)
    for stage_id, row in CHAPTER_NINE_TEN_BATTLE_RULES.items()
}
CHAPTER_NINE_TEN_OPEN_SLOTS = {
    stage_id: sum(hero_id == 0 and template_id == 1 for hero_id, template_id in row["slots"])
    for stage_id, row in CHAPTER_NINE_TEN_BATTLE_RULES.items()
}
CHAPTER_NINE_TEN_HYBRID_STAGES = frozenset(
    stage_id for stage_id in CHAPTER_NINE_TEN_BATTLE_RULES
    if CHAPTER_NINE_TEN_FIXED_STANDARD_IDS[stage_id] and CHAPTER_NINE_TEN_OPEN_SLOTS[stage_id]
)
CHAPTER_NINE_TEN_OWNED_STAGES = frozenset(
    stage_id for stage_id in CHAPTER_NINE_TEN_BATTLE_RULES
    if not CHAPTER_NINE_TEN_FIXED_STANDARD_IDS[stage_id]
)

# Shared stage/team registry for ordinary mainline chapters 6 through 10.
# Chapter-specific source rows remain separate so their evidence and historic
# data fingerprints stay directly auditable.
from v5_server.business.h08_chapter_eleven_rules import CHAPTER_ELEVEN_DATA
from v5_server.business import h08_ordinary_chapters as ordinary
CHAPTER_ELEVEN_BATTLE_RULES = CHAPTER_ELEVEN_DATA["battle_rules"]
CHAPTER_ELEVEN_FIXED_STANDARD_IDS = {
    stage_id: tuple(template_id for hero_id, template_id in row["slots"] if hero_id)
    for stage_id, row in CHAPTER_ELEVEN_BATTLE_RULES.items()
}
CHAPTER_ELEVEN_OPEN_SLOTS = {
    stage_id: sum(hero_id == 0 and template_id == 1 for hero_id, template_id in row["slots"])
    for stage_id, row in CHAPTER_ELEVEN_BATTLE_RULES.items()
}
CHAPTER_ELEVEN_HYBRID_STAGES = frozenset(
    stage_id for stage_id in CHAPTER_ELEVEN_BATTLE_RULES
    if CHAPTER_ELEVEN_FIXED_STANDARD_IDS[stage_id] and CHAPTER_ELEVEN_OPEN_SLOTS[stage_id]
)
CHAPTER_ELEVEN_OWNED_STAGES = frozenset(
    stage_id for stage_id in CHAPTER_ELEVEN_BATTLE_RULES
    if not CHAPTER_ELEVEN_FIXED_STANDARD_IDS[stage_id]
)

CHAPTER_MAINLINE_BATTLE_RULES = {
    **CHAPTER_SIX_BATTLE_RULES,
    **CHAPTER_SEVEN_EIGHT_BATTLE_RULES,
    **CHAPTER_NINE_TEN_BATTLE_RULES,
    **CHAPTER_ELEVEN_BATTLE_RULES,
    **ordinary.BATTLES,
}
CHAPTER_MAINLINE_FIXED_STANDARD_IDS = {
    **CHAPTER_SIX_FIXED_STANDARD_IDS,
    **CHAPTER_SEVEN_EIGHT_FIXED_STANDARD_IDS,
    **CHAPTER_NINE_TEN_FIXED_STANDARD_IDS,
    **CHAPTER_ELEVEN_FIXED_STANDARD_IDS,
    **{ident: tuple(template for hero, template in row["slots"] if hero)
       for ident, row in ordinary.BATTLES.items()},
}
CHAPTER_MAINLINE_OPEN_SLOTS = {
    **CHAPTER_SIX_OPEN_SLOTS,
    **CHAPTER_SEVEN_EIGHT_OPEN_SLOTS,
    **CHAPTER_NINE_TEN_OPEN_SLOTS,
    **CHAPTER_ELEVEN_OPEN_SLOTS,
    **{ident: row["slots"].count((0, 1)) for ident, row in ordinary.BATTLES.items()},
}
CHAPTER_MAINLINE_HYBRID_STAGES = frozenset(
    stage_id for stage_id, row in CHAPTER_MAINLINE_BATTLE_RULES.items()
    if CHAPTER_MAINLINE_FIXED_STANDARD_IDS[stage_id] and CHAPTER_MAINLINE_OPEN_SLOTS[stage_id]
)
CHAPTER_MAINLINE_OWNED_STAGES = frozenset(
    stage_id for stage_id, row in CHAPTER_MAINLINE_BATTLE_RULES.items()
    if not CHAPTER_MAINLINE_FIXED_STANDARD_IDS[stage_id] and stage_id not in EMPTY_TEAM_STAGES
)
from v5_server.business.h08_chapter19_rules import STAGE19_ROWS as _CHAPTER19_ROWS
for _id, _rule in _CHAPTER19_ROWS.items():
    if _rule['story'] or (int(_id) == 1031917 and int(_id) not in EMPTY_TEAM_STAGES):
        continue
    _stage_id = int(_id)
    STAGES[_stage_id] = {'chapter_id': 10119, 'prerequisites': tuple(_rule['pre']),
        'cost': _rule['cost'], 'user_exp': _rule['user_exp'], 'hero_exp': _rule['hero_exp'],
        'standard_ids': tuple(slot[0] for slot in _rule['slots']), 'star_conditions': (),
        'drop_lib_id': 0,
        'team_type': -1 if _rule['slots'] or _stage_id in EMPTY_TEAM_STAGES else 0,
        'cont_id': 0}
del _id, _rule, _stage_id, _CHAPTER19_ROWS
from v5_server.business.h08_chapter_v2_map_rules import STAGE_ROWS as _V2_ROWS, CHAPTER_IDS as _V2_CHAPTERS
for _id, _rule in _V2_ROWS.items():
    if (_rule['story'] or (not _rule['slots'] and _rule['team_type'] != [1, 0]
                           and int(_id) not in EMPTY_TEAM_STAGES)):
        continue
    _stage_id = int(_id)
    STAGES[_stage_id] = {'chapter_id': _V2_CHAPTERS[_stage_id], 'prerequisites': tuple(_rule['pre']),
        'cost': _rule['cost'], 'user_exp': _rule['user_exp'], 'hero_exp': _rule['hero_exp'],
        'standard_ids': tuple(slot[0] for slot in _rule['slots']), 'star_conditions': (),
        'drop_lib_id': 0,
        'team_type': -1 if _rule['slots'] or _stage_id in EMPTY_TEAM_STAGES else 0,
        'cont_id': 0}
del _id, _rule, _stage_id, _V2_ROWS, _V2_CHAPTERS

for _stage_id, _row in CHAPTER_MAINLINE_BATTLE_RULES.items():
    STAGES[_stage_id] = {
        "chapter_id": _row.get("chapter_id", _stage_id // 100),
        "prerequisites": _row["pre"],
        "cost": _row["cost"],
        "user_exp": _row["user_exp"],
        "hero_exp": _row["hero_exp"],
        "standard_ids": CHAPTER_MAINLINE_FIXED_STANDARD_IDS[_stage_id],
        "star_conditions": _row["star_conditions"],
        "drop_lib_id": _row["drop_lib_id"],
        "team_type": 1 if CHAPTER_MAINLINE_FIXED_STANDARD_IDS[_stage_id] else 0,
        "cont_id": 0,
        "open_slots": CHAPTER_MAINLINE_OPEN_SLOTS[_stage_id],
    }
del _stage_id, _row

# Extracted HeroStandardSystemCfg/HeroCfg fields plus values derived from the
# pinned level and star-skill tables. Star additions are indexed by skill slot:
# each slot receives +10 at star 600 for these templates. The final skill is
# in HeroCfg.avoid and therefore remains level 1. This reproduces the observed
# 1030001/2 rows and derives later-stage rows without copying account heroes
# or captured message bodies.
TRIAL_HEROES = {
    # Stage-entry resolver uses this index to bind the fixed client standard
    # id to the owner hero; the detailed 5.0.5 trial row lives below.
    109: {"hero_config_id": 1084},
    107: {"hero_config_id": 1037},
    305: {"hero_config_id": 1019},
    318: {
        "hero_config_id": 6147,
        "hero_level": 80,
        "star": 600,
        "hero_exp": 752610,
        "skin_id": 6147,
        "break_level": 0,
        "weapon_module_level": 0,
        "weapon_level": 1,
        "weapon_exp": 0,
        "weapon_breakthrough": 0,
        "weapon_key": 0,
        "weapon_stage": 1,
        "skill_base_level": 1,
        "skill_ids": (0, 0, 0, 0, 0, 6147305),
        "skill_avoid": (6147305, 6147306),
        "star_up_skill_template": 2,
        "star_slot_additions": (10, 10, 10, 10, 10),
        "skill_element": (0, 0, 0, 0, 0),
    },
    251: {
        "hero_config_id": 1084,
        "hero_level": 1,
        "star": 600,
        "hero_exp": 0,
        "skin_id": 1084,
        "break_level": 0,
        "weapon_module_level": 0,
        "weapon_level": 1,
        "weapon_exp": 0,
        "weapon_breakthrough": 0,
        "weapon_key": 0,
        "weapon_stage": 1,
        "skill_base_level": 1,
        "skill_ids": (1084101, 1084201, 1084202, 1084203, 1084209, 1084305),
        "skill_avoid": (1084305, 1084306),
        "star_up_skill_template": 1,
        "star_slot_additions": (10, 10, 10, 10, 10),
        "skill_element": (0, 0, 0, 0, 0),
    },
    252: {
        "hero_config_id": 1148,
        "hero_level": 1,
        "star": 600,
        "hero_exp": 0,
        "skin_id": 1148,
        "break_level": 0,
        "weapon_module_level": 0,
        "weapon_level": 1,
        "weapon_exp": 0,
        "weapon_breakthrough": 0,
        "weapon_key": 0,
        "weapon_stage": 1,
        "skill_base_level": 1,
        "skill_ids": (1148101, 1148201, 1148202, 1148203, 1148209, 1148305),
        "skill_avoid": (1148305, 1148306),
        "star_up_skill_template": 2,
        "star_slot_additions": (10, 10, 10, 10, 10),
        "skill_element": (0, 0, 0, 0, 0),
    },
    253: {
        "hero_config_id": 1039,
        "hero_level": 1,
        "star": 600,
        "hero_exp": 0,
        "skin_id": 1039,
        "break_level": 0,
        "weapon_module_level": 0,
        "weapon_level": 1,
        "weapon_exp": 0,
        "weapon_breakthrough": 0,
        "weapon_key": 0,
        "weapon_stage": 1,
        "skill_base_level": 1,
        "skill_ids": (1039101, 1039201, 1039202, 1039203, 1039209, 1039305),
        "skill_avoid": (1039305, 1039306),
        "star_up_skill_template": 4,
        "star_slot_additions": (10, 10, 10, 10, 10),
        "skill_element": (0, 0, 0, 0, 0),
    },
    101: {"hero_config_id": 1037},
    103: {"hero_config_id": 1084},
    104: {"hero_config_id": 1011},
    301: {"hero_config_id": 1019},
    319: {"hero_config_id": 1148},
    320: {"hero_config_id": 1059},
}


# APC 5.0.5 trial rows from the pinned static export. The 4-2, 4-4, 4-5 and
# later chapter-four fixed teams use the full equipment-bearing payload builder.
CHAPTER_FOUR_TRIAL_DATA = {
    "standard": {
        "103": {"hero_id": 1084, "skin_id": 1084, "hero_lv": 15, "star_lv": 600,
                "break_lv": 1, "skill_lv": 1, "weapon_level": 15,
                "weapon_break": 0, "weapon_stage": 1, "weapon_key": 0,
                "weapon_module_level": 0, "equip_lv": 10, "hero_break": 0,
                "astrolabe_id": [], "equip_list": [514001, 524001, 534001, 544001, 554001, 564001],
                "equip_pool_list": [], "skill_element": [0, 0, 0, 0, 0]},
        "104": {"hero_id": 1011, "skin_id": 1011, "hero_lv": 15, "star_lv": 600,
                "break_lv": 1, "skill_lv": 1, "weapon_level": 15,
                "weapon_break": 0, "weapon_stage": 1, "weapon_key": 0,
                "weapon_module_level": 0, "equip_lv": 10, "hero_break": 0,
                "astrolabe_id": [], "equip_list": [512001, 522001, 532001, 542001, 552001, 562001],
                "equip_pool_list": [], "skill_element": [0, 0, 0, 0, 0]},
        "301": {"hero_id": 1019, "skin_id": 1019, "hero_lv": 15, "star_lv": 600,
                "break_lv": 1, "skill_lv": 1, "weapon_level": 15,
                "weapon_break": 1, "weapon_stage": 1, "weapon_key": 0,
                "weapon_module_level": 0, "equip_lv": 10, "hero_break": 0,
                "astrolabe_id": [], "equip_list": [512001, 522001, 532001, 542001, 552001, 562001],
                "equip_pool_list": [], "skill_element": [0, 0, 0, 0, 0]},
        "101": {"hero_id": 1037, "skin_id": 1037, "hero_lv": 10, "star_lv": 600,
                "break_lv": 1, "skill_lv": 1, "weapon_level": 10,
                "weapon_break": 0, "weapon_stage": 1, "weapon_key": 0,
                "weapon_module_level": 0, "equip_lv": 1, "hero_break": 0,
                "astrolabe_id": [], "equip_list": [514001, 524001, 534001, 544001, 554001, 564001],
                "equip_pool_list": [], "skill_element": [0, 0, 0, 0, 0]},
        "319": {"hero_id": 1148, "skin_id": 1148, "hero_lv": 25, "star_lv": 600,
                "break_lv": 1, "skill_lv": 10, "weapon_level": 25,
                "weapon_break": 1, "weapon_stage": 1, "weapon_key": 2530005,
                "weapon_module_level": 0, "equip_lv": 10, "hero_break": 1,
                "astrolabe_id": [], "equip_list": [310059, 320037, 330059, 340037, 350059, 360037],
                "equip_pool_list": [], "skill_element": [0, 0, 0, 0, 0]},
        "320": {"hero_id": 1059, "skin_id": 1059, "hero_lv": 25, "star_lv": 600,
                "break_lv": 1, "skill_lv": 10, "weapon_level": 25,
                "weapon_break": 1, "weapon_stage": 1, "weapon_key": 2510003,
                "weapon_module_level": 0, "equip_lv": 10, "hero_break": 1,
                "astrolabe_id": [], "equip_list": [310010, 320038, 330010, 340038, 350010, 360038],
                "equip_pool_list": [], "skill_element": [0, 0, 0, 0, 0]},
    },
    "heroes": {
        "1084": {"skills": [1084101, 1084201, 1084202, 1084203, 1084209, 1084305],
                 "avoid": [1084305, 1084306]},
        "1011": {"skills": [1011101, 1011201, 1011202, 1011203, 1011209, 1011305],
                 "avoid": [1011305, 1011306]},
        "1019": {"skills": [1019101, 1019201, 1019202, 1019203, 1019209, 1019305],
                 "avoid": [1019305, 1019306]},
        "1037": {"skills": [1037101, 1037201, 1037202, 1037203, 1037209, 1037305],
                 "avoid": [1037305, 1037306]},
        "1148": {"skills": [1148101, 1148201, 1148202, 1148203, 1148209, 1148305],
                 "avoid": [1148305, 1148306]},
        "1059": {"skills": [1059101, 1059201, 1059202, 1059203, 1059209, 1059305],
                 "avoid": [1059305, 1059306]},
    },
    "levels": {"10": {"hero_exp": 1110, "weapon_exp": 1800},
               "15": {"hero_exp": 4110, "weapon_exp": 3300},
               "25": {"hero_exp": 17610, "weapon_exp": 7300}},
    "equip_stars": {
        "514001": 5, "524001": 5, "534001": 5, "544001": 5, "554001": 5, "564001": 5,
        "512001": 5, "522001": 5, "532001": 5, "542001": 5, "552001": 5, "562001": 5,
        "310059": 3, "320037": 3, "330059": 3, "340037": 3, "350059": 3, "360037": 3,
        "310010": 3, "320038": 3, "330010": 3, "340038": 3, "350010": 3, "360038": 3,
    },
    "equip_exp_by_level": {"1": {"exp_sum_5": 0}, "10": {"exp_sum_3": 900, "exp_sum_5": 1800}},
    "pools": {},
}

# APC 5.0.5 standard 109, verified against the fixed client HSS and trial export.
CHAPTER_THREE_TRIAL_DATA = {
    "standard": {
        "109": {"hero_id": 1084, "skin_id": 1084, "hero_lv": 30, "star_lv": 600,
                "break_lv": 2, "skill_lv": 10, "weapon_level": 30,
                "weapon_break": 1, "weapon_stage": 1, "weapon_key": 0,
                "weapon_module_level": 0, "equip_lv": 20, "hero_break": 1,
                "astrolabe_id": [], "equip_list": [514001, 524001, 534001, 544001, 554001, 564001],
                "equip_pool_list": [], "skill_element": [0, 0, 0, 0, 0]},
    },
    "heroes": {
        "1084": {"skills": [1084101, 1084201, 1084202, 1084203, 1084209, 1084305],
                 "avoid": [1084305, 1084306]},
    },
    "levels": {"30": {"hero_exp": 28110, "weapon_exp": 9800}},
    "equip_stars": {"514001": 5, "524001": 5, "534001": 5,
                    "544001": 5, "554001": 5, "564001": 5},
    "equip_exp_by_level": {"20": {"exp_sum_5": 4300}},
    "pools": {},
}

# APC 5.0.5 templates used by the ordinary mainline battles 2-3, 2-6 and 3-3.
# The stage rows select standard IDs 100101, 109 and 116603 respectively.
CHAPTER_EARLY_TRIAL_DATA = {
    "standard": {
        "100101": {"hero_id": 1001, "skin_id": 1001, "hero_lv": 80, "star_lv": 600,
                    "break_lv": 4, "skill_lv": 25, "weapon_level": 60,
                    "weapon_break": 4, "weapon_stage": 5, "weapon_key": 0,
                    "weapon_module_level": 0, "equip_lv": 40, "hero_break": 0,
                    "astrolabe_id": [], "equip_list": [514001, 524001, 534001, 544001, 554001, 564001],
                    "equip_pool_list": [[30001, 30002], [30003, 30004], [30005, 30006],
                                        [30007, 30008], [30009, 30010], [30011, 30012]],
                    "skill_element": [0, 0, 0, 0, 0]},
        "109": {"hero_id": 1084, "skin_id": 1084, "hero_lv": 30, "star_lv": 600,
                "break_lv": 2, "skill_lv": 10, "weapon_level": 30,
                "weapon_break": 1, "weapon_stage": 1, "weapon_key": 0,
                "weapon_module_level": 0, "equip_lv": 20, "hero_break": 1,
                "astrolabe_id": [], "equip_list": [514001, 524001, 534001, 544001, 554001, 564001],
                "equip_pool_list": [], "skill_element": [0, 0, 0, 0, 0]},
        "116603": {"hero_id": 1166, "skin_id": 1166, "hero_lv": 30, "star_lv": 600,
                   "break_lv": 2, "skill_lv": 10, "weapon_level": 30,
                   "weapon_break": 1, "weapon_stage": 1, "weapon_key": 0,
                   "weapon_module_level": 0, "equip_lv": 20, "hero_break": 1,
                   "astrolabe_id": [], "equip_list": [514001, 524001, 534001, 544001, 554001, 564001],
                   "equip_pool_list": [], "skill_element": [0, 0, 0, 0, 0]},
    },
    "heroes": {
        "1001": {"skills": [1001101, 1001201, 1001202, 1001203, 1001209, 1001305],
                 "avoid": [1001305, 1001306]},
        "1084": {"skills": [1084101, 1084201, 1084202, 1084203, 1084209, 1084305],
                 "avoid": [1084305, 1084306]},
        "1166": {"skills": [1166101, 1166201, 1166202, 1166203, 1166209, 1166305],
                 "avoid": [1166305, 1166306]},
    },
    "levels": {
        "30": {"hero_exp": 28110, "weapon_exp": 9800},
        "60": {"hero_exp": 206610, "weapon_exp": 99800},
        "80": {"hero_exp": 752610, "weapon_exp": 199800},
    },
    "equip_stars": {str(prefab): 5 for prefab in
                     (514001, 524001, 534001, 544001, 554001, 564001)},
    "equip_exp_by_level": {
        "20": {"exp_sum_5": 4300},
        "40": {"exp_sum_5": 10800},
    },
    "pools": {
        "30001": [[12, 1]], "30002": [[13, 1]], "30003": [[14, 1]], "30004": [[15, 1]],
        "30005": [[16, 1]], "30006": [[17, 1]], "30007": [[18, 1]], "30008": [[19, 1]],
        "30009": [[20, 1]], "30010": [[21, 1]], "30011": [[22, 1]], "30012": [[34, 1]],
    },
}

# APC 5.0.5 templates for the Chapter 5 standard IDs that are not already
# covered by the Chapter 2-4 trial tables. Stage-to-standard selection comes
# from BattleChapterStageCfg and stage_trial_cfgs in the pinned static export.
CHAPTER_FIVE_TRIAL_DATA = {
    "standard": {
        "107": {"hero_id": 1037, "skin_id": 1037, "hero_lv": 25, "star_lv": 600,
                "break_lv": 1, "skill_lv": 7, "weapon_level": 25,
                "weapon_break": 1, "weapon_stage": 1, "weapon_key": 0,
                "weapon_module_level": 0, "equip_lv": 10, "hero_break": 1,
                "astrolabe_id": [], "equip_list": [514001, 524001, 534001, 544001, 554001, 564001],
                "equip_pool_list": [], "skill_element": [0, 0, 0, 0, 0]},
        "305": {"hero_id": 1019, "skin_id": 1019, "hero_lv": 30, "star_lv": 600,
                "break_lv": 2, "skill_lv": 10, "weapon_level": 30,
                "weapon_break": 1, "weapon_stage": 1, "weapon_key": 0,
                "weapon_module_level": 0, "equip_lv": 20, "hero_break": 1,
                "astrolabe_id": [], "equip_list": [512001, 522001, 532001, 542001, 552001, 562001],
                "equip_pool_list": [], "skill_element": [0, 0, 0, 0, 0]},
    },
    "heroes": {
        "1037": {"skills": [1037101, 1037201, 1037202, 1037203, 1037209, 1037305],
                 "avoid": [1037305, 1037306]},
        "1019": {"skills": [1019101, 1019201, 1019202, 1019203, 1019209, 1019305],
                 "avoid": [1019305, 1019306]},
    },
    "levels": {
        "25": {"hero_exp": 17610, "weapon_exp": 7300},
        "30": {"hero_exp": 28110, "weapon_exp": 9800},
    },
    "equip_stars": {str(prefab): 5 for prefab in (
        514001, 524001, 534001, 544001, 554001, 564001,
        512001, 522001, 532001, 542001, 552001, 562001,
    )},
    "equip_exp_by_level": {
        "10": {"exp_sum_5": 1800},
        "20": {"exp_sum_5": 4300},
    },
    "pools": {},
}

# APC 5.0.5 trial-system rows for Chapter 6 fixed templates 111, 112, 113,
# and 115. Hero/weapon experience and equipment experience are derived from
# the pinned level and equipment tables.
CHAPTER_SIX_TRIAL_DATA = {
    "standard": {
        "111": {"hero_id": 1050, "skin_id": 1050, "hero_lv": 35, "star_lv": 600,
                "break_lv": 2, "skill_lv": 10, "weapon_level": 35,
                "weapon_break": 2, "weapon_stage": 1, "weapon_key": 0,
                "weapon_module_level": 0, "equip_lv": 20, "hero_break": 2,
                "astrolabe_id": [], "equip_list": [513001, 523001, 533001, 543001, 553001, 563001],
                "equip_pool_list": [], "skill_element": [0, 0, 0, 0, 0]},
        "112": {"hero_id": 1058, "skin_id": 1058, "hero_lv": 40, "star_lv": 600,
                "break_lv": 2, "skill_lv": 10, "weapon_level": 40,
                "weapon_break": 2, "weapon_stage": 1, "weapon_key": 0,
                "weapon_module_level": 0, "equip_lv": 20, "hero_break": 2,
                "astrolabe_id": [], "equip_list": [513001, 523001, 533001, 543001, 553001, 563001],
                "equip_pool_list": [], "skill_element": [0, 0, 0, 0, 0]},
        "113": {"hero_id": 1093, "skin_id": 1093, "hero_lv": 40, "star_lv": 600,
                "break_lv": 2, "skill_lv": 10, "weapon_level": 40,
                "weapon_break": 2, "weapon_stage": 1, "weapon_key": 0,
                "weapon_module_level": 0, "equip_lv": 20, "hero_break": 2,
                "astrolabe_id": [], "equip_list": [513001, 523001, 533001, 543001, 553001, 563001],
                "equip_pool_list": [], "skill_element": [0, 0, 0, 0, 0]},
        "115": {"hero_id": 1099, "skin_id": 1099, "hero_lv": 40, "star_lv": 600,
                "break_lv": 2, "skill_lv": 10, "weapon_level": 40,
                "weapon_break": 2, "weapon_stage": 1, "weapon_key": 0,
                "weapon_module_level": 0, "equip_lv": 20, "hero_break": 2,
                "astrolabe_id": [], "equip_list": [511001, 521001, 531001, 541001, 551001, 561001],
                "equip_pool_list": [], "skill_element": [0, 0, 0, 0, 0]},
    },
    "heroes": {
        "1050": {"skills": [1050101, 1050201, 1050202, 1050203, 1050209, 1050305],
                 "avoid": [1050305, 1050306]},
        "1058": {"skills": [1058101, 1058201, 1058202, 1058203, 1058209, 1058305],
                 "avoid": [1058305, 1058306]},
        "1093": {"skills": [1093101, 1093231, 1093232, 1093233, 1093236, 1093305],
                 "avoid": [1093305, 1093306]},
        "1099": {"skills": [1099101, 1099201, 1099202, 1099203, 1099209, 1099305],
                 "avoid": [1099305, 1099306]},
    },
    "levels": {
        "35": {"hero_exp": 46110, "weapon_exp": 14800},
        "40": {"hero_exp": 66610, "weapon_exp": 19800},
    },
    "equip_stars": {str(prefab): 5 for prefab in (
        513001, 523001, 533001, 543001, 553001, 563001,
        511001, 521001, 531001, 541001, 551001, 561001,
    )},
    "equip_exp_by_level": {"20": {"exp_sum_5": 4300}},
    "pools": {},
}

# APC 5.0.5 template 114 is Aether Gazer (hero 1050) at level 40. Templates
# 112 and 115 retain the same pinned rows already used by Chapter 6.
CHAPTER_SEVEN_EIGHT_TRIAL_DATA = {
    **CHAPTER_SIX_TRIAL_DATA,
    "standard": {
        **CHAPTER_SIX_TRIAL_DATA["standard"],
        "114": {"hero_id": 1050, "skin_id": 1050, "hero_lv": 40, "star_lv": 600,
                "break_lv": 2, "skill_lv": 10, "weapon_level": 40,
                "weapon_break": 2, "weapon_stage": 1, "weapon_key": 0,
                "weapon_module_level": 0, "equip_lv": 20, "hero_break": 2,
                "astrolabe_id": [], "equip_list": [513001, 523001, 533001, 543001, 553001, 563001],
                "equip_pool_list": [], "skill_element": [0, 0, 0, 0, 0]},
    },
}

CHAPTER_NINE_TEN_TRIAL_DATA = json.loads(r'''{"equip_exp_by_level":{"1":{"exp_sum_1":0,"exp_sum_2":0,"exp_sum_3":0,"exp_sum_4":0,"exp_sum_5":0,"exp_sum_6":0,"exp_sum_7":0,"id":1},"20":{"exp_sum_1":1805,"exp_sum_2":1450,"exp_sum_3":2400,"exp_sum_4":3350,"exp_sum_5":4300,"exp_sum_6":3610,"exp_sum_7":3610,"id":20},"30":{"exp_sum_1":3855,"exp_sum_2":2950,"exp_sum_3":4400,"exp_sum_4":5850,"exp_sum_5":7300,"exp_sum_6":6960,"exp_sum_7":6960,"id":30}},"equip_stars":{"510010":5,"511013":5,"511015":5,"513001":5,"514008":5,"520027":5,"521028":5,"521034":5,"523001":5,"524029":5,"530010":5,"531013":5,"531015":5,"533001":5,"534008":5,"540027":5,"541028":5,"541034":5,"543001":5,"544029":5,"550010":5,"551013":5,"551015":5,"553001":5,"554008":5,"560027":5,"561028":5,"561034":5,"563001":5,"564029":5},"heroes":{"10006":{"avoid":[10006305,10006306],"skills":[10006101,10006201,10006202,10006203,10006209,10006305]},"1038":{"avoid":[1038305,1038306],"skills":[1038101,1038201,1038202,1038203,1038209,1038305]},"1042":{"avoid":[1042305,1042306],"skills":[1042101,1042201,1042202,1042203,1042209,1042305]},"1050":{"avoid":[1050305,1050306],"skills":[1050101,1050201,1050202,1050203,1050209,1050305]},"1084":{"avoid":[1084305,1084306],"skills":[1084101,1084201,1084202,1084203,1084209,1084305]},"1093":{"avoid":[1093305,1093306],"skills":[1093101,1093231,1093232,1093233,1093236,1093305]},"1097":{"avoid":[1097305,1097306],"skills":[1097101,1097201,1097202,1097203,1097209,1097305]},"1099":{"avoid":[1099305,1099306],"skills":[1099101,1099201,1099202,1099203,1099209,1099305]},"1199":{"avoid":[1199305,1199306],"skills":[1199101,1199201,1199202,1199203,1199209,1199305]}},"levels":{"1":{"hero_exp":0,"weapon_exp":0},"40":{"hero_exp":62110,"weapon_exp":19800},"50":{"hero_exp":116110,"weapon_exp":49800}},"pools":{},"standard":{"1000601":{"astrolabe_id":[],"astrolabe_suit_id":0,"break_lv":1,"equip_exclusive_id_list":[],"equip_exclusive_lv_list":[],"equip_list":[],"equip_lv":1,"equip_pool_list":[],"hero_break":0,"hero_id":10006,"hero_lv":1,"id":1000601,"skill_element":[0,0,0,0,0],"skill_lv":1,"skin_id":10006,"star_lv":600,"weapon_break":0,"weapon_key":0,"weapon_level":1,"weapon_module_level":0,"weapon_stage":1},"103803":{"astrolabe_id":[10380011,10380012,10380013],"astrolabe_suit_id":1038001,"break_lv":3,"equip_exclusive_id_list":[],"equip_exclusive_lv_list":[],"equip_list":[511015,521028,531015,541028,551015,561028],"equip_lv":30,"equip_pool_list":[],"hero_break":4,"hero_id":1038,"hero_lv":50,"id":103803,"skill_element":[0,0,0,0,0],"skill_lv":25,"skin_id":1038,"star_lv":500,"weapon_break":3,"weapon_key":2510001,"weapon_level":50,"weapon_module_level":0,"weapon_stage":1},"104202":{"astrolabe_id":[10420021,10420022,10420023],"astrolabe_suit_id":1042002,"break_lv":3,"equip_exclusive_id_list":[],"equip_exclusive_lv_list":[],"equip_list":[511013,521034,531013,541034,551013,561034],"equip_lv":30,"equip_pool_list":[],"hero_break":4,"hero_id":1042,"hero_lv":50,"id":104202,"skill_element":[0,0,0,0,0],"skill_lv":25,"skin_id":1042,"star_lv":300,"weapon_break":3,"weapon_key":2510005,"weapon_level":50,"weapon_module_level":0,"weapon_stage":1},"108404":{"astrolabe_id":[10840011,10840012,10840013],"astrolabe_suit_id":1084001,"break_lv":3,"equip_exclusive_id_list":[],"equip_exclusive_lv_list":[],"equip_list":[514008,524029,534008,544029,554008,564029],"equip_lv":30,"equip_pool_list":[],"hero_break":4,"hero_id":1084,"hero_lv":50,"id":108404,"skill_element":[0,0,0,0,0],"skill_lv":25,"skin_id":1084,"star_lv":500,"weapon_break":3,"weapon_key":2540002,"weapon_level":50,"weapon_module_level":0,"weapon_stage":1},"109702":{"astrolabe_id":[10970011,10970012,10970013],"astrolabe_suit_id":1097001,"break_lv":3,"equip_exclusive_id_list":[],"equip_exclusive_lv_list":[],"equip_list":[510010,520027,530010,540027,550010,560027],"equip_lv":30,"equip_pool_list":[],"hero_break":4,"hero_id":1097,"hero_lv":50,"id":109702,"skill_element":[0,0,0,0,0],"skill_lv":25,"skin_id":1097,"star_lv":500,"weapon_break":3,"weapon_key":2510007,"weapon_level":50,"weapon_module_level":0,"weapon_stage":1},"113":{"astrolabe_id":[],"astrolabe_suit_id":0,"break_lv":2,"equip_exclusive_id_list":[],"equip_exclusive_lv_list":[],"equip_list":[513001,523001,533001,543001,553001,563001],"equip_lv":20,"equip_pool_list":[],"hero_break":2,"hero_id":1093,"hero_lv":40,"id":113,"skill_element":[0,0,0,0,0],"skill_lv":10,"skin_id":1093,"star_lv":600,"weapon_break":2,"weapon_key":0,"weapon_level":40,"weapon_module_level":0,"weapon_stage":1},"119":{"astrolabe_id":[],"astrolabe_suit_id":0,"break_lv":3,"equip_exclusive_id_list":[],"equip_exclusive_lv_list":[],"equip_list":[513001,523001,533001,543001,553001,563001],"equip_lv":30,"equip_pool_list":[],"hero_break":3,"hero_id":1099,"hero_lv":50,"id":119,"skill_element":[0,0,0,0,0],"skill_lv":10,"skin_id":1099,"star_lv":600,"weapon_break":3,"weapon_key":0,"weapon_level":50,"weapon_module_level":0,"weapon_stage":1},"120":{"astrolabe_id":[],"astrolabe_suit_id":0,"break_lv":3,"equip_exclusive_id_list":[],"equip_exclusive_lv_list":[],"equip_list":[513001,523001,533001,543001,553001,563001],"equip_lv":30,"equip_pool_list":[],"hero_break":3,"hero_id":1050,"hero_lv":50,"id":120,"skill_element":[0,0,0,0,0],"skill_lv":10,"skin_id":1050,"star_lv":600,"weapon_break":3,"weapon_key":0,"weapon_level":50,"weapon_module_level":0,"weapon_stage":1},"121":{"astrolabe_id":[],"astrolabe_suit_id":0,"break_lv":3,"equip_exclusive_id_list":[],"equip_exclusive_lv_list":[],"equip_list":[513001,523001,533001,543001,553001,563001],"equip_lv":30,"equip_pool_list":[],"hero_break":3,"hero_id":1199,"hero_lv":50,"id":121,"skill_element":[0,0,0,0,0],"skill_lv":14,"skin_id":1199,"star_lv":600,"weapon_break":3,"weapon_key":0,"weapon_level":50,"weapon_module_level":0,"weapon_stage":1}}}''')

CHAPTER_ELEVEN_TRIAL_DATA = CHAPTER_ELEVEN_DATA["trial_data"]
CHAPTER_MAINLINE_TRIAL_DATA_BY_STAGE = {
    **dict.fromkeys(ordinary.BATTLES, ordinary.TRIALS),
    **{stage_id: CHAPTER_SIX_TRIAL_DATA for stage_id in CHAPTER_SIX_BATTLE_RULES},
    **{stage_id: CHAPTER_SEVEN_EIGHT_TRIAL_DATA for stage_id in CHAPTER_SEVEN_EIGHT_BATTLE_RULES},
    **{stage_id: CHAPTER_NINE_TEN_TRIAL_DATA for stage_id in CHAPTER_NINE_TEN_BATTLE_RULES},
    **{stage_id: CHAPTER_ELEVEN_TRIAL_DATA for stage_id in CHAPTER_ELEVEN_BATTLE_RULES},
}


_DEFAULT_ENTRY_RULES = {
    "type": 1,
    "activity_id": 0,
    "battle_times": 1,
    "battle_vs": 305,
    "cooperate_unique_skill_id": 0,
    "cooperate_unique_skill_level": 1,
    "mimir_info": ({"mimir_id": 0, "hero_id": 0},),
    "hero_type": 2,
    "hero_owner_id": "0_or_local_player_id",
}
_FIXED_CHIP_ENTRY_RULES = {
    "cooperate_unique_skill_id": 5,
    "cooperate_unique_skill_level": None,
    "cooperate_unique_skill_level_provider": 73001,
    "cooperate_unique_skill_max_level": 3,
    "mimir_info": ({
        "mimir_id": 6,
        "chip_list": (104, 105),
        "hero_id": 0,
        "hero_chip_list": (),
    },),
}
_CHAPTER_NINE_TEN_FIXED_CHIP_STAGES = frozenset({1010908, 1010909, 1010910})
ENTRY_RULES = {}
for stage_id in STAGES:
    entry = {
        **_DEFAULT_ENTRY_RULES,
        "mimir_info": tuple(dict(row) for row in _DEFAULT_ENTRY_RULES["mimir_info"]),
    }
    if stage_id in (1030004, 1030006) or stage_id in _CHAPTER_NINE_TEN_FIXED_CHIP_STAGES:
        entry.update(_FIXED_CHIP_ENTRY_RULES)
        entry["mimir_info"] = tuple(
            {
                key: list(value) if key in ("chip_list", "hero_chip_list") else value
                for key, value in row.items()
            }
            for row in _FIXED_CHIP_ENTRY_RULES["mimir_info"]
        )
    if stage_id in ordinary.BATTLES:
        layout = ordinary.BATTLES[stage_id]
        if layout["chip_list"] == (6, 104, 105):
            entry["mimir_info"] = ({"mimir_id": 6, "chip_list": [104, 105],
                                    "hero_id": 0, "hero_chip_list": []},)
        if layout["combo_skill_id"]:
            entry.update(cooperate_unique_skill_id=layout["combo_skill_id"],
                         cooperate_unique_skill_level=None,
                         cooperate_unique_skill_level_provider=73001, cooperate_unique_skill_max_level=3)
    ENTRY_RULES[stage_id] = entry
for stage_id in EMPTY_TEAM_STAGES:
    ENTRY_RULES[stage_id] = {
        **empty_team.ENTRY_RULES,
        'mimir_info': tuple(dict(row) for row in empty_team.ENTRY_RULES['mimir_info']),
    }
ENTRY_RULES[1030108]["hero_type"] = 1
ENTRY_RULES[1030109]["hero_type"] = 1


SAMPLE_COMPATIBILITY = {
    "sample_sha256": SOURCE_SHA256["prologue_trial_wire_sample.decoded.json"],
    "scope": {"stage_ids": (1030001, 1030002), "standard_ids": (318, 251)},
    "values": {
        "battle_using_skin": 0,
        "no_weapon_key_servant": {"id": 0, "stage": 0},
        "dorm_level": 0,
        "main_damage_type": 0,
    },
    "policy": "Observed fixed wire defaults for this scope; not derived from HSS/HeroCfg.",
    "extension": {
        "stage_ids": (1030003, 1030005),
        "official_sample": False,
        "reused_values": (
            "battle_using_skin",
            "no_weapon_key_servant",
            "dorm_level",
            "main_damage_type",
        ),
        "basis": (
            "Both stages use the existing sampled type-2 templates 251/318; "
            "static stage config keeps the same default team type, no fixed "
            "manager/chips, and combo skill 0. Wire compatibility values are "
            "carried forward from the 1030001/2 sample and were not captured "
            "for 1030003/5."
        ),
    },
    "fixed_chip_extension": {
        "stage_ids": (1030004, 1030006),
        "official_sample": False,
        "reused_values": (
            "battle_using_skin",
            "no_weapon_key_servant",
            "dorm_level",
            "main_damage_type",
        ),
        "basis": (
            "Static stage config selects trial templates 251/252/253, fixed manager 6 with chips 104/105, "
            "and combo skill 5. HSS/HeroCfg plus pinned level/star-skill config derive the trial rows; "
            "the combo level is read from the 73001 provider with client-equivalent default 1. "
            "The shared wire compatibility values remain inferred from the 1030001/2 sample."
        ),
    },
}


RULES_DOCUMENT = {
    "format": 3,
    "source_sha256": SOURCE_SHA256,
    "chapter_empty_team": empty_team.RULES_DOCUMENT,
    "chapter": {"id": 10300, "type": 1, "activity_id": 0},
    "stage_rules": STAGES,
    "entry_rules": ENTRY_RULES,
    "trial_heroes": TRIAL_HEROES,
    "chapter_four_trial_data": CHAPTER_FOUR_TRIAL_DATA,
    "chapter_three_trial_data": CHAPTER_THREE_TRIAL_DATA,
    "chapter_early_trial_data": CHAPTER_EARLY_TRIAL_DATA,
    "chapter_five_trial_data": CHAPTER_FIVE_TRIAL_DATA,
    "chapter_six_trial_data": CHAPTER_SIX_TRIAL_DATA,
    "chapter_six_battle_rules": CHAPTER_SIX_BATTLE_RULES,
    "chapter_six_fixed_standard_ids": CHAPTER_SIX_FIXED_STANDARD_IDS,
    "chapter_six_open_slots": CHAPTER_SIX_OPEN_SLOTS,
    "chapter_six_hybrid_stages": sorted(CHAPTER_SIX_HYBRID_STAGES),
    "chapter_six_owned_stages": sorted(CHAPTER_SIX_OWNED_STAGES),
    "chapter_seven_eight_trial_data": CHAPTER_SEVEN_EIGHT_TRIAL_DATA,
    "chapter_seven_eight_battle_rules": CHAPTER_SEVEN_EIGHT_BATTLE_RULES,
    "chapter_seven_eight_fixed_standard_ids": CHAPTER_SEVEN_EIGHT_FIXED_STANDARD_IDS,
    "chapter_seven_eight_open_slots": CHAPTER_SEVEN_EIGHT_OPEN_SLOTS,
    "chapter_seven_eight_hybrid_stages": sorted(CHAPTER_SEVEN_EIGHT_HYBRID_STAGES),
    "chapter_seven_eight_owned_stages": sorted(CHAPTER_SEVEN_EIGHT_OWNED_STAGES),
    "chapter_nine_ten_trial_data": CHAPTER_NINE_TEN_TRIAL_DATA,
    "chapter_eleven_trial_data": CHAPTER_ELEVEN_TRIAL_DATA,
    "chapter_nine_ten_battle_rules": CHAPTER_NINE_TEN_BATTLE_RULES,
    "chapter_nine_ten_fixed_standard_ids": CHAPTER_NINE_TEN_FIXED_STANDARD_IDS,
    "chapter_nine_ten_open_slots": CHAPTER_NINE_TEN_OPEN_SLOTS,
    "chapter_nine_ten_hybrid_stages": sorted(CHAPTER_NINE_TEN_HYBRID_STAGES),
    "chapter_nine_ten_owned_stages": sorted(CHAPTER_NINE_TEN_OWNED_STAGES),
    "chapter_eleven_battle_rules": CHAPTER_ELEVEN_BATTLE_RULES,
    "chapter_eleven_fixed_standard_ids": CHAPTER_ELEVEN_FIXED_STANDARD_IDS,
    "chapter_eleven_open_slots": CHAPTER_ELEVEN_OPEN_SLOTS,
    "chapter_eleven_hybrid_stages": sorted(CHAPTER_ELEVEN_HYBRID_STAGES),
    "chapter_eleven_owned_stages": sorted(CHAPTER_ELEVEN_OWNED_STAGES),
    "chapter_mainline_battle_rules": CHAPTER_MAINLINE_BATTLE_RULES,
    "ordinary_chapter_source": ordinary.SOURCE_SHA256,
    "chapter_mainline_fixed_standard_ids": CHAPTER_MAINLINE_FIXED_STANDARD_IDS,
    "chapter_mainline_open_slots": CHAPTER_MAINLINE_OPEN_SLOTS,
    "chapter_mainline_hybrid_stages": sorted(CHAPTER_MAINLINE_HYBRID_STAGES),
    "chapter_mainline_owned_stages": sorted(CHAPTER_MAINLINE_OWNED_STAGES),
    "chapter_mainline_trial_data_sources": {
        **{stage_id: "chapter_six_trial_data" for stage_id in CHAPTER_SIX_BATTLE_RULES},
        **{stage_id: "chapter_seven_eight_trial_data" for stage_id in CHAPTER_SEVEN_EIGHT_BATTLE_RULES},
        **{stage_id: "chapter_nine_ten_trial_data" for stage_id in CHAPTER_NINE_TEN_BATTLE_RULES},
        **{stage_id: "chapter_eleven_trial_data" for stage_id in CHAPTER_ELEVEN_BATTLE_RULES},
    },
    "chapter_five_entry_evidence": {
        "stage_tag_classes": {"0": "DEFAULT", "1": "BOSS", "2": "STORY"},
        "54030_payload_variation": "unverified for DEFAULT versus BOSS; existing default entry rules are a compatibility inference",
        "trial_standard_ids": (107, 305),
        "trial_system_data_sha256": SOURCE_SHA256["APC-5.0.5-v5_server/trial_system_data.json"],
    },
    "chapter_six_entry_evidence": {
        "apc_commit": "9702320e9e33bae80e06d411d55520b2bdec2584",
        "catalog_path": "qa/resume-20261118/mainline-chapter-six-catalog-20261120.json",
        "catalog_sha256": "39aec3f9110c9fbe542e15e88b89010df4b08349f2baf9c75d93a2a6472ca072",
        "chapter_id": 10106,
        "fixed_standard_to_hero": {111: 1050, 112: 1058, 113: 1093, 115: 1099},
        "trial_system_data_sha256": SOURCE_SHA256["APC-5.0.5-v5_server/trial_system_data.json"],
        "hero_standard_system_cfg_sha256": SOURCE_SHA256[
            "qa/h07/prologue-player-current-assets-20261023/HeroStandardSystemCfg.lua.bytes"],
        "hero_cfg_sha256": SOURCE_SHA256[
            "qa/h07/prologue-player-current-assets-20261023/HeroCfg.lua.bytes"],
        "client_team_policy": "fixed non-zero standard rows are required in order; [0,1] is an optional local owned-hero slot checked by build_player; empty hero_list stages use owned-team validation",
    },
    "chapter_seven_eight_entry_evidence": {
        "apc_commit": "9702320e9e33bae80e06d411d55520b2bdec2584",
        "evidence_path": "qa/resume-20261118/chapter-seven-eight-evidence.json",
        "evidence_sha256": SOURCE_SHA256["qa/resume-20261118/chapter-seven-eight-evidence.json"],
        "trial_system_data_sha256": SOURCE_SHA256["APC-5.0.5-v5_server/trial_system_data.json"],
        "fixed_standard_to_hero": {112: 1058, 114: 1050, 115: 1099},
        "client_team_policy": "fixed non-zero standard rows are required in order; [0,1] is an optional local owned-hero slot validated through existing ownership checks; empty hero_list stages use owned-team validation",
        "empty_team_compatibility": "all locally supported empty standard-id rows are accepted through existing owned-team validation",
    },
    "chapter_nine_ten_entry_evidence": {
        "apc_commit": "9702320e9e33bae80e06d411d55520b2bdec2584",
        "evidence_path": "qa/resume-20261118/chapter-nine-ten-evidence.json",
        "evidence_sha256": SOURCE_SHA256["qa/resume-20261118/chapter-nine-ten-evidence.json"],
        "trial_cards_path": "qa/resume-20261118/chapter-nine-ten-trial-cards.json",
        "trial_cards_sha256": SOURCE_SHA256["qa/resume-20261118/chapter-nine-ten-trial-cards.json"],
        "trial_system_data_sha256": SOURCE_SHA256["APC-5.0.5-v5_server/trial_system_data.json"],
        "hero_standard_system_cfg_sha256": SOURCE_SHA256["qa/upstream-20261109/v5_server/hero_standard_system_cfg.json"],
        "chapters": {10109: {"pre_chapter": [10108], "terminal_stage": 1010912},
                     10110: {"pre_chapter": [10109], "terminal_stage": 1011019}},
        "fixed_standard_to_hero": {119: 1099, 120: 1050, 113: 1093, 121: 1199,
                                   108404: 1084, 103803: 1038, 104202: 1042,
                                   109702: 1097, 1000601: 10006},
        "client_team_policy": "non-zero fixed rows are required in order; [0,1] is an optional locally validated owned-hero slot; empty hero_list stages use owned-team validation",
        "hybrid_owned_validation": "fixed trial combo/Mimir/chips are checked against the configured entry; optional owned heroes still use the standard ownership, equipment, and owned-loadout checks with neutral formation fields so the fixed trial loadout is not treated as the account's saved formation",
        "stage_1011011": {"npc_hero_id": 10006, "fixed_standard_id": 1000601,
                           "optional_owned_slots": 2, "revive_config": [2, 0],
                           "resurrection_fee_each": 0, "star_condition_14_limit": 1,
                           "duplicate_npc_hero_policy": "reject an owned 10006 alongside the fixed NPC before issuing a battle ticket"},
        "story_101091002_trigger_parameters": [1],
        "story_trigger_parameter_policy": "record the configured parameter; existing 12002/12003 schemas carry story_id without a parameter field, so no server-side parameter validation is inferred",
    },
    "chapter_early_trial_source": {
        "apc_commit": "9702320e9e33bae80e06d411d55520b2bdec2584",
        "trial_system_data_sha256": SOURCE_SHA256["APC-5.0.5-v5_server/trial_system_data.json"],
        "standard_ids": (100101, 109, 116603),
        "equip_exp_policy": "pinned current EquipExpCfg threshold table; five-star equipment levels 20 and 40",
    },
    "derivation": {
        "hero_exp": "LevelToExp: sum GameLevelSetting.hero_level_exp1 for levels below hero_level",
        "weapon_exp": "GameLevelSetting.weapon_lv_exp_sum at configured weapon_level",
        "skills": "HeroCfg.skills in slot order; base HSS.skill_lv plus eligible type-2 HeroStarSkillCfg.params by slot; HeroCfg.avoid skills forced to level 1",
        "skill_intensify_attribute_list": "HSS.skill_element mapped to one-based index and level",
        "cooperate_unique_skill_level": "For fixed combo ids, read the matching id/level from 73001.info.skill_list; a missing row defaults to 1 as in ComboSkillData.GetCurComboSkillLevel, with the ComboSkillCfg maximum enforced",
        "configuration_claim": "Static derivation for 1030001/2 cross-checked against 54003 samples; later-stage trial rows are inferred from pinned config; no claim that the official server implementation calls the client Lua helper",
    },
    "sample_compatibility": SAMPLE_COMPATIBILITY,
    "effects": {
        "trial_stages_no_owned_hero_write": tuple(range(1030001, 1030008)),
        "trial_stages_no_equip_or_trust_payload": tuple(range(1030001, 1030008)),
        "no_drop_stages": tuple(range(1030001, 1030007)),
        "owned_team_stage": 1030108,
        "first_clear_rewards": "h08_story_rules.MAINLINE_STAGES; separately validated inventory routes",
    },
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()
EXPECTED_RULES_SHA256 = "97f27d9a8d416cff205f1528fefaab9146ee0dc6238e8d557dbbca04f0f519b6"
if RULES_SHA256 != EXPECTED_RULES_SHA256:
    raise RuntimeError("prologue trial rules hash mismatch")


__all__ = [
    "CHAPTER_EARLY_TRIAL_DATA",
    "CHAPTER_FIVE_TRIAL_DATA",
    "CHAPTER_FOUR_TRIAL_DATA",
    "CHAPTER_SIX_BATTLE_RULES",
    "CHAPTER_SIX_FIXED_STANDARD_IDS",
    "CHAPTER_SIX_HYBRID_STAGES",
    "CHAPTER_SIX_OPEN_SLOTS",
    "CHAPTER_SIX_OWNED_STAGES",
    "CHAPTER_SIX_TRIAL_DATA",
    "CHAPTER_SEVEN_EIGHT_TRIAL_DATA",
    "CHAPTER_SEVEN_EIGHT_BATTLE_RULES",
    "CHAPTER_SEVEN_EIGHT_FIXED_STANDARD_IDS",
    "CHAPTER_SEVEN_EIGHT_HYBRID_STAGES",
    "CHAPTER_SEVEN_EIGHT_OPEN_SLOTS",
    "CHAPTER_SEVEN_EIGHT_OWNED_STAGES",
    "CHAPTER_NINE_TEN_TRIAL_DATA",
    "CHAPTER_NINE_TEN_BATTLE_RULES",
    "CHAPTER_ELEVEN_BATTLE_RULES",
    "CHAPTER_ELEVEN_TRIAL_DATA",
    "CHAPTER_NINE_TEN_FIXED_STANDARD_IDS",
    "CHAPTER_NINE_TEN_HYBRID_STAGES",
    "CHAPTER_NINE_TEN_OPEN_SLOTS",
    "CHAPTER_NINE_TEN_OWNED_STAGES",
    "CHAPTER_MAINLINE_BATTLE_RULES",
    "CHAPTER_MAINLINE_FIXED_STANDARD_IDS",
    "CHAPTER_MAINLINE_HYBRID_STAGES",
    "CHAPTER_MAINLINE_OPEN_SLOTS",
    "CHAPTER_MAINLINE_OWNED_STAGES",
    "CHAPTER_MAINLINE_TRIAL_DATA_BY_STAGE",
    "CHAPTER_THREE_TRIAL_DATA",
    "ENTRY_RULES",
    "EMPTY_TEAM_STAGES",
    "EXPECTED_RULES_SHA256",
    "RULES_DOCUMENT",
    "RULES_SHA256",
    "SAMPLE_COMPATIBILITY",
    "SOURCE_SHA256",
    "STAGES",
    "TRIAL_HEROES",
]
