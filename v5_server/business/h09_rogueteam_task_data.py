"""Frozen, static RogueTeam task and achievement catalog.

This data describes native configuration only. It does not track progress,
unlock or claim rewards, or represent any account as complete.
"""
from copy import deepcopy
from hashlib import sha256
import json

# These two hashes record the runtime inspected during extraction, before the
# catalog's new producers were connected. They are historical evidence, not a
# requirement that the live task/achievement owners remain byte-for-byte frozen.
HISTORICAL_RUNTIME_SOURCES = frozenset({
    'v5_server/business/h07_task_rewards.py',
    'v5_server/business/h08_achievement.py',
})

SOURCE_SHA256 = json.loads(r"""{
  "docs/refactor/rogueteam-point-contract-20261114.md": "93d500a8efd2ad76ee7205eea0d6e800a0a2c95eb2f0eccecc9501a4bd8fb064",
  "qa/h07/current-assets-20261016-d/ItemCfg.lua.bytes": "dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09",
  "qa/h07/current-assets-20261016-d/ItemCfg.lua.traces.json": "f032fe139b1a71262f502964673f594dbc7bf1195cfe4e1b87216b5aef8aa44d",
  "qa/h07/current-assets-20261016-d/manifest.json": "8a19dcfaa27468dd1813b8ce7d61316b64549e6b6bdd096871007d16d432cddd",
  "qa/h07/polyhedron-task-config-20261113/AchievementCfg.lua.bytes": "954acff4c54c0a14bd69ce8a0c39eccfb572caf0daa4085ff12e5072617025fb",
  "qa/h07/polyhedron-task-config-20261113/AchievementCfg.lua.traces.json": "482ae63c9c637b64fb4fba17047fef7ed6b79e58640a8bdfbace3c0e8f825ee9",
  "qa/h07/polyhedron-task-config-20261113/manifest.json": "57bcef65e19585e69e5286eb1e409b974825cb533a5c99194b5c59166730bf61",
  "qa/h07/rogue-config-sweep-20261113/RogueTeamItemCfg.lua.bytes": "7d44db364a5239f6e78a20c530ca3f5e6c52bb2aa7e469ad6fc39788f3a87965",
  "qa/h07/rogue-config-sweep-20261113/RogueTeamItemCfg.lua.traces.json": "1b363375e893fc77db63cc7024c918cc66e5af5bd57dac30d5a8b72806993117",
  "qa/h07/rogue-config-sweep-20261113/manifest.json": "7f93b2f8932985fc73f3a1762451fce3fc8125e74ed6e48bbb57312555eb9c40",
  "qa/h07/rogue-progression-current-20261114/manifest.json": "87f3c8a5ed4a2facdb11fb2efa676efe95ee288228278f13ea9f68ff8e73f049",
  "qa/h07/rogue-rewards-config-20261114/ActivityPointRewardCfg.lua.bytes": "478189b1af1ba395d0de7306705a78f894cac934bfcb5bcec548cd2b6d9139cc",
  "qa/h07/rogue-rewards-config-20261114/ActivityPointRewardCfg.lua.traces.json": "b309de81031da7c2cf63e99766ecf4b588995e68756ace2393b21a09d9ac4fe8",
  "qa/h07/rogue-rewards-config-20261114/AssignmentCfg.lua.bytes": "732fa4fca90d5422097eac5f947f103dc4c892741d61d869c9dbc6307c097612",
  "qa/h07/rogue-rewards-config-20261114/AssignmentCfg.lua.traces.json": "0f0eb6c52cfcd0db6b3a53ca069a2181e364c8ec83cd9cdfb7d76e706a6a9416",
  "qa/h07/rogue-rewards-config-20261114/manifest.json": "9b58caad6b6132646f613f9dafba5e79175a32aaaf3a01388b1f537ad41f40b1",
  "qa/resume-20261113/generate-rogue-rewards-point-rules.py": "6bdb608c6d49fcf3166d17b5a9adfa68372da0e78cb3231d60cb0b244fbf85ff",
  "qa/resume-20261113/rogue-rewards-evidence.json": "d23ae3125e69dc3eb94351a7b1efccc230c33d8cfaa7943e0fd0edcc7cb75710",
  "qa/resume-20261113/rogue-rewards-evidence.md": "a8659a631dfdd88fe3da143178d5548483ea6291c6a99ea05a224530e6d7e6c4",
  "qa/resume-20261113/rogue-rewards-evidence.py": "0e2e66ac401b02d7a2683a3efd23d00e14744f4144b311eac64a3a7c552c2bb8",
  "qa/resume-20261113/rogue-rewards-point-contract.json": "4429dbe0411bd3ae430b34471a8c0a5d33532e1835462a400ad801775920ea6a",
  "qa/resume-20261113/rogue-wire-inventory.json": "c5ce1effcefb0291502954f2ca9ea5eb38d4d1b9d65218b8364e6cabaf117415",
  "qa/resume-20261113/rogue-wire-inventory.md": "4ef4c8872d1111ddb3ff6c201e0ce607f85c65627e72f934161137386bbcea2c",
  "qa/upstream-20261109/v5_server/account_db.py": "d722a54d142113fc2cdfb4d94b0b1d4ab18c9e56285c268a0ada9a07975b6809",
  "qa/upstream-20261109/v5_server/achievement_service.py": "8dac2dfe9c35c31ea4d4c49176adc69bf0a472e9f3ea7385162c18b9f058eed5",
  "qa/upstream-20261109/v5_server/activity_point_reward_cfg.json": "4ece54ce1cff39a713f8c141dbea1d00815b40c3276bf14c559f1b3d498e33bf",
  "qa/upstream-20261109/v5_server/generator.py": "fd461832cc7193259938ae7e791454934f41fbcf6f22b61ef6bb62289b2a5a39",
  "qa/upstream-20261109/v5_server/inventory_service.py": "2d56f94aece0ec949bc076d8f7765aaffc827d47fb7ae7bf46f32480bb0fc4b5",
  "qa/upstream-20261109/v5_server/minigame_point_service.py": "efb72433f381c5e11a3a053effff9f3cbd420422cd2fd2c28c8c7452ebad4490",
  "qa/upstream-20261109/v5_server/rogueteam_achievement.py": "4e6d083b48ad677a0211b3941f137340e7680f5f599732d777c29ff953ea9e07",
  "qa/upstream-20261109/v5_server/rogueteam_achievement_contract.json": "abcfa338d2efbcb663eecf4203986cb4262bb8e3dfc81cdfb4d48c864232eaa5",
  "qa/upstream-20261109/v5_server/rogueteam_battle_facts.py": "9e87388460a7adbbc88c7532720d64d55f0e35d061e1f6848932422366f6419b",
  "qa/upstream-20261109/v5_server/rogueteam_battle_facts_contract.json": "26d564eb1d0ecd9e8e3077150c59eca7e216c15bc9188883909d13d0d26c0f00",
  "qa/upstream-20261109/v5_server/rogueteam_cfg.json": "2d2a8c417356bef029e54c9b441360c6d7acd0f7847c3d8614cbe399ef004f5a",
  "qa/upstream-20261109/v5_server/rogueteam_flow.py": "19f81626587263868a94a96832b43548be85e3348897f05570132157e91ce979",
  "qa/upstream-20261109/v5_server/rogueteam_service.py": "02aeee2a721b731d422c1e12b1429c70d51f4bda55d1365c4f94b4bd37511be1",
  "qa/upstream-20261109/v5_server/rogueteam_tactics.py": "37e7de2f779f1e357d1d96f971ad6beb8dd578f9f76fe8f40b9e9e720e0cd16e",
  "qa/upstream-20261109/v5_server/rogueteam_tactics_contract.json": "ea2631134ec5bbee48deb099d2415b9ca7597262a3991291f75885888d3c0f5f",
  "tests/network/test_h09_rogueteam_point_rules.py": "3d41b4628670f751dfff39356ecc4d7d33878d892f380e170d549f3261d5d052",
  "tools/research/current_config_tables.py": "d1bf24a02a714c84337c5b43d05cae107ae65a0e440ea80f6f3f871bafa56320",
  "tools/research/extract_current_client_assets.py": "099dccda71fd0861378232d8f9f771233e56c9ff5d2e2c1efdc36d2e4319077d",
  "v5_server/business/h07_task_rewards.py": "1a6c021596518d096554000d7ab765e508df74c6e163f483926ba1ead4337fe4",
  "v5_server/business/h08_achievement.py": "fb08dd6affb25ea2d9547a9c52916b7ccaa3837668e75b099baa26751b92d045",
  "v5_server/business/h08_achievement_rules.py": "ca851076e38dc54a1f15c0865c5f779fd9e09c85317ce182f6768b8fb71f21df",
  "v5_server/business/h08_activity_point_reward_rules.py": "b05170b1e5ee418240265c5771c9edafead2d4068e3a8b41cb3ce1e0af9c7e29",
  "v5_server/business/h08_activity_point_rewards.py": "f82ade97fdc013aa8838d2c9ca0de4908920baf3b2cfba8741d865b567788f51",
  "v5_server/business/h08_item_grant_rules.py": "0141a224ae77123248e9a9b8c56c79bc2b59006db12d2f64936a9d9c997e73d3",
  "v5_server/business/h08_item_grants.py": "d5ae58a07aae8afacba1b8aa3a634fda0534a648851b5db2f4d03addbab21e31",
  "v5_server/business/h09_rogueteam_point_rules.py": "2e56cc2ba5637fd5ff68aeeb848208d6672ddcdd1db4665360a3b1aff3714667"
}""")
_DATA_JSON = r"""{
  "achievements": {
    "63001": {
      "condition": 300005,
      "desc": "在虚构推演：寻屿勘云记中，通关1次难度评级Ⅰ",
      "id": 63001,
      "need": 1,
      "parameter": [
        100001,
        1
      ],
      "reward": [
        [
          1,
          10
        ]
      ]
    },
    "63002": {
      "condition": 300005,
      "desc": "在虚构推演：寻屿勘云记中，通关1次难度评级Ⅱ",
      "id": 63002,
      "need": 1,
      "parameter": [
        100001,
        2
      ],
      "reward": [
        [
          1,
          10
        ]
      ]
    },
    "63003": {
      "condition": 300005,
      "desc": "在虚构推演：寻屿勘云记中，通关1次难度评级Ⅲ",
      "id": 63003,
      "need": 1,
      "parameter": [
        100001,
        3
      ],
      "reward": [
        [
          1,
          10
        ]
      ]
    },
    "63004": {
      "condition": 300005,
      "desc": "在虚构推演：寻屿勘云记中，通关1次难度评级Ⅳ",
      "id": 63004,
      "need": 1,
      "parameter": [
        100001,
        4
      ],
      "reward": [
        [
          1,
          10
        ]
      ]
    },
    "63006": {
      "condition": 300006,
      "desc": "在虚构推演：寻屿勘云记中，通关1次「紧急撤离」结局",
      "id": 63006,
      "need": 1,
      "parameter": [
        100001,
        1
      ],
      "reward": [
        [
          1,
          10
        ]
      ]
    },
    "63007": {
      "condition": 300006,
      "desc": "在虚构推演：寻屿勘云记中，通关1次「云端二重」结局",
      "id": 63007,
      "need": 1,
      "parameter": [
        100001,
        2
      ],
      "reward": [
        [
          1,
          10
        ]
      ]
    },
    "63008": {
      "condition": 300006,
      "desc": "在虚构推演：寻屿勘云记中，通关1次「暂时的平静」结局",
      "id": 63008,
      "need": 1,
      "parameter": [
        100001,
        3
      ],
      "reward": [
        [
          1,
          10
        ]
      ]
    },
    "63009": {
      "condition": 300013,
      "desc": "在虚构推演：寻屿勘云记中，通关时持有10个收集品",
      "id": 63009,
      "need": 1,
      "parameter": [
        100001,
        10
      ],
      "reward": [
        [
          1,
          10
        ]
      ]
    },
    "63010": {
      "condition": 300014,
      "desc": "在虚构推演：寻屿勘云记中，通关时持有20个外接程序",
      "id": 63010,
      "need": 1,
      "parameter": [
        100001,
        0,
        20
      ],
      "reward": [
        [
          1,
          10
        ]
      ]
    },
    "63011": {
      "condition": 300009,
      "desc": "在虚构推演中，累积获取「连锁过载」战术指令3次",
      "id": 63011,
      "need": 3,
      "parameter": [
        100001,
        1
      ],
      "reward": [
        [
          1,
          10
        ]
      ]
    },
    "63012": {
      "condition": 300009,
      "desc": "在虚构推演中，累积获取「动能镀层」战术指令3次",
      "id": 63012,
      "need": 3,
      "parameter": [
        100001,
        3
      ],
      "reward": [
        [
          1,
          10
        ]
      ]
    },
    "63013": {
      "condition": 300009,
      "desc": "在虚构推演中，累积获取「乱刃风暴」战术指令3次",
      "id": 63013,
      "need": 3,
      "parameter": [
        100001,
        4
      ],
      "reward": [
        [
          1,
          10
        ]
      ]
    },
    "63014": {
      "condition": 300009,
      "desc": "在虚构推演中，累积获取「湮灭时刻」战术指令3次",
      "id": 63014,
      "need": 3,
      "parameter": [
        100001,
        5
      ],
      "reward": [
        [
          1,
          10
        ]
      ]
    },
    "63015": {
      "condition": 300009,
      "desc": "在虚构推演中，累积获取「凌冰风暴」战术指令3次",
      "id": 63015,
      "need": 3,
      "parameter": [
        100001,
        6
      ],
      "reward": [
        [
          1,
          10
        ]
      ]
    },
    "63016": {
      "condition": 300012,
      "desc": "在虚构推演中，使用1次任意战术指令击杀5个敌人",
      "id": 63016,
      "need": 1,
      "parameter": [
        0,
        0,
        5
      ],
      "reward": [
        [
          1,
          10
        ]
      ]
    },
    "63017": {
      "condition": 300011,
      "desc": "在虚构推演中，累积通过「闪击」战术效果击杀500个敌人",
      "id": 63017,
      "need": 500,
      "parameter": [
        0,
        1
      ],
      "reward": [
        [
          1,
          10
        ]
      ]
    },
    "63018": {
      "condition": 300011,
      "desc": "在虚构推演中，累积通过「能盾」战术效果击杀500个敌人",
      "id": 63018,
      "need": 500,
      "parameter": [
        0,
        3
      ],
      "reward": [
        [
          1,
          10
        ]
      ]
    },
    "63019": {
      "condition": 300011,
      "desc": "在虚构推演中，累积通过「刃影」战术效果击杀500个敌人",
      "id": 63019,
      "need": 500,
      "parameter": [
        0,
        4
      ],
      "reward": [
        [
          1,
          10
        ]
      ]
    },
    "63020": {
      "condition": 300011,
      "desc": "在虚构推演中，累积通过「侵吞」战术效果击杀500个敌人",
      "id": 63020,
      "need": 500,
      "parameter": [
        0,
        5
      ],
      "reward": [
        [
          1,
          10
        ]
      ]
    },
    "63021": {
      "condition": 300011,
      "desc": "在虚构推演中，累积通过「冰结」战术效果击杀500个敌人",
      "id": 63021,
      "need": 500,
      "parameter": [
        0,
        6
      ],
      "reward": [
        [
          1,
          10
        ]
      ]
    },
    "63022": {
      "condition": 300006,
      "desc": "在虚构推演：寻屿勘云记中，通关1次「风波初定」结局",
      "id": 63022,
      "need": 1,
      "parameter": [
        100001,
        6
      ],
      "reward": [
        [
          1,
          10
        ]
      ]
    },
    "63023": {
      "condition": 300009,
      "desc": "在虚构推演中，累积获取「风载荷」战术指令3次",
      "id": 63023,
      "need": 3,
      "parameter": [
        100001,
        2
      ],
      "reward": [
        [
          1,
          10
        ]
      ]
    },
    "63024": {
      "condition": 300011,
      "desc": "在虚构推演中，累积通过「压制」战术效果击杀500个敌人",
      "id": 63024,
      "need": 500,
      "parameter": [
        0,
        2
      ],
      "reward": [
        [
          1,
          10
        ]
      ]
    }
  },
  "excluded_foreign_task_ids": [
    150294,
    150295,
    30604004,
    40412003
  ],
  "programs": {
    "1410101": {
      "camp": [
        1
      ],
      "id": 1410101,
      "sub_type": 1,
      "type": 4
    },
    "1410102": {
      "camp": [
        1
      ],
      "id": 1410102,
      "sub_type": 1,
      "type": 4
    },
    "1410103": {
      "camp": [
        1
      ],
      "id": 1410103,
      "sub_type": 1,
      "type": 4
    },
    "1410104": {
      "camp": [
        1
      ],
      "id": 1410104,
      "sub_type": 1,
      "type": 4
    },
    "1410105": {
      "camp": [
        1
      ],
      "id": 1410105,
      "sub_type": 1,
      "type": 4
    },
    "1410106": {
      "camp": [
        1
      ],
      "id": 1410106,
      "sub_type": 1,
      "type": 4
    },
    "1410107": {
      "camp": [
        1
      ],
      "id": 1410107,
      "sub_type": 1,
      "type": 4
    },
    "1410108": {
      "camp": [
        1
      ],
      "id": 1410108,
      "sub_type": 1,
      "type": 4
    },
    "1410109": {
      "camp": [
        1
      ],
      "id": 1410109,
      "sub_type": 1,
      "type": 4
    },
    "1410110": {
      "camp": [
        1
      ],
      "id": 1410110,
      "sub_type": 1,
      "type": 4
    },
    "1410111": {
      "camp": [
        1
      ],
      "id": 1410111,
      "sub_type": 1,
      "type": 4
    },
    "1410112": {
      "camp": [
        1
      ],
      "id": 1410112,
      "sub_type": 1,
      "type": 4
    },
    "1410201": {
      "camp": [
        2
      ],
      "id": 1410201,
      "sub_type": 1,
      "type": 4
    },
    "1410202": {
      "camp": [
        2
      ],
      "id": 1410202,
      "sub_type": 1,
      "type": 4
    },
    "1410203": {
      "camp": [
        2
      ],
      "id": 1410203,
      "sub_type": 1,
      "type": 4
    },
    "1410204": {
      "camp": [
        2
      ],
      "id": 1410204,
      "sub_type": 1,
      "type": 4
    },
    "1410205": {
      "camp": [
        2
      ],
      "id": 1410205,
      "sub_type": 1,
      "type": 4
    },
    "1410206": {
      "camp": [
        2
      ],
      "id": 1410206,
      "sub_type": 1,
      "type": 4
    },
    "1410207": {
      "camp": [
        2
      ],
      "id": 1410207,
      "sub_type": 1,
      "type": 4
    },
    "1410208": {
      "camp": [
        2
      ],
      "id": 1410208,
      "sub_type": 1,
      "type": 4
    },
    "1410209": {
      "camp": [
        2
      ],
      "id": 1410209,
      "sub_type": 1,
      "type": 4
    },
    "1410210": {
      "camp": [
        2
      ],
      "id": 1410210,
      "sub_type": 1,
      "type": 4
    },
    "1410211": {
      "camp": [
        2
      ],
      "id": 1410211,
      "sub_type": 1,
      "type": 4
    },
    "1410212": {
      "camp": [
        2
      ],
      "id": 1410212,
      "sub_type": 1,
      "type": 4
    },
    "1410301": {
      "camp": [
        3
      ],
      "id": 1410301,
      "sub_type": 1,
      "type": 4
    },
    "1410302": {
      "camp": [
        3
      ],
      "id": 1410302,
      "sub_type": 1,
      "type": 4
    },
    "1410303": {
      "camp": [
        3
      ],
      "id": 1410303,
      "sub_type": 1,
      "type": 4
    },
    "1410304": {
      "camp": [
        3
      ],
      "id": 1410304,
      "sub_type": 1,
      "type": 4
    },
    "1410305": {
      "camp": [
        3
      ],
      "id": 1410305,
      "sub_type": 1,
      "type": 4
    },
    "1410306": {
      "camp": [
        3
      ],
      "id": 1410306,
      "sub_type": 1,
      "type": 4
    },
    "1410307": {
      "camp": [
        3
      ],
      "id": 1410307,
      "sub_type": 1,
      "type": 4
    },
    "1410308": {
      "camp": [
        3
      ],
      "id": 1410308,
      "sub_type": 1,
      "type": 4
    },
    "1410309": {
      "camp": [
        3
      ],
      "id": 1410309,
      "sub_type": 1,
      "type": 4
    },
    "1410310": {
      "camp": [
        3
      ],
      "id": 1410310,
      "sub_type": 1,
      "type": 4
    },
    "1410311": {
      "camp": [
        3
      ],
      "id": 1410311,
      "sub_type": 1,
      "type": 4
    },
    "1410312": {
      "camp": [
        3
      ],
      "id": 1410312,
      "sub_type": 1,
      "type": 4
    },
    "1410401": {
      "camp": [
        4
      ],
      "id": 1410401,
      "sub_type": 1,
      "type": 4
    },
    "1410402": {
      "camp": [
        4
      ],
      "id": 1410402,
      "sub_type": 1,
      "type": 4
    },
    "1410403": {
      "camp": [
        4
      ],
      "id": 1410403,
      "sub_type": 1,
      "type": 4
    },
    "1410404": {
      "camp": [
        4
      ],
      "id": 1410404,
      "sub_type": 1,
      "type": 4
    },
    "1410405": {
      "camp": [
        4
      ],
      "id": 1410405,
      "sub_type": 1,
      "type": 4
    },
    "1410406": {
      "camp": [
        4
      ],
      "id": 1410406,
      "sub_type": 1,
      "type": 4
    },
    "1410407": {
      "camp": [
        4
      ],
      "id": 1410407,
      "sub_type": 1,
      "type": 4
    },
    "1410408": {
      "camp": [
        4
      ],
      "id": 1410408,
      "sub_type": 1,
      "type": 4
    },
    "1410409": {
      "camp": [
        4
      ],
      "id": 1410409,
      "sub_type": 1,
      "type": 4
    },
    "1410410": {
      "camp": [
        4
      ],
      "id": 1410410,
      "sub_type": 1,
      "type": 4
    },
    "1410411": {
      "camp": [
        4
      ],
      "id": 1410411,
      "sub_type": 1,
      "type": 4
    },
    "1410412": {
      "camp": [
        4
      ],
      "id": 1410412,
      "sub_type": 1,
      "type": 4
    },
    "1410501": {
      "camp": [
        5
      ],
      "id": 1410501,
      "sub_type": 1,
      "type": 4
    },
    "1410502": {
      "camp": [
        5
      ],
      "id": 1410502,
      "sub_type": 1,
      "type": 4
    },
    "1410503": {
      "camp": [
        5
      ],
      "id": 1410503,
      "sub_type": 1,
      "type": 4
    },
    "1410504": {
      "camp": [
        5
      ],
      "id": 1410504,
      "sub_type": 1,
      "type": 4
    },
    "1410505": {
      "camp": [
        5
      ],
      "id": 1410505,
      "sub_type": 1,
      "type": 4
    },
    "1410506": {
      "camp": [
        5
      ],
      "id": 1410506,
      "sub_type": 1,
      "type": 4
    },
    "1410507": {
      "camp": [
        5
      ],
      "id": 1410507,
      "sub_type": 1,
      "type": 4
    },
    "1410508": {
      "camp": [
        5
      ],
      "id": 1410508,
      "sub_type": 1,
      "type": 4
    },
    "1410509": {
      "camp": [
        5
      ],
      "id": 1410509,
      "sub_type": 1,
      "type": 4
    },
    "1410510": {
      "camp": [
        5
      ],
      "id": 1410510,
      "sub_type": 1,
      "type": 4
    },
    "1410511": {
      "camp": [
        5
      ],
      "id": 1410511,
      "sub_type": 1,
      "type": 4
    },
    "1410512": {
      "camp": [
        5
      ],
      "id": 1410512,
      "sub_type": 1,
      "type": 4
    },
    "1410601": {
      "camp": [
        6
      ],
      "id": 1410601,
      "sub_type": 1,
      "type": 4
    },
    "1410602": {
      "camp": [
        6
      ],
      "id": 1410602,
      "sub_type": 1,
      "type": 4
    },
    "1410603": {
      "camp": [
        6
      ],
      "id": 1410603,
      "sub_type": 1,
      "type": 4
    },
    "1410604": {
      "camp": [
        6
      ],
      "id": 1410604,
      "sub_type": 1,
      "type": 4
    },
    "1410605": {
      "camp": [
        6
      ],
      "id": 1410605,
      "sub_type": 1,
      "type": 4
    },
    "1410606": {
      "camp": [
        6
      ],
      "id": 1410606,
      "sub_type": 1,
      "type": 4
    },
    "1410607": {
      "camp": [
        6
      ],
      "id": 1410607,
      "sub_type": 1,
      "type": 4
    },
    "1410608": {
      "camp": [
        6
      ],
      "id": 1410608,
      "sub_type": 1,
      "type": 4
    },
    "1410609": {
      "camp": [
        6
      ],
      "id": 1410609,
      "sub_type": 1,
      "type": 4
    },
    "1410610": {
      "camp": [
        6
      ],
      "id": 1410610,
      "sub_type": 1,
      "type": 4
    },
    "1410611": {
      "camp": [
        6
      ],
      "id": 1410611,
      "sub_type": 1,
      "type": 4
    },
    "1410612": {
      "camp": [
        6
      ],
      "id": 1410612,
      "sub_type": 1,
      "type": 4
    },
    "1420101": {
      "camp": [
        1
      ],
      "id": 1420101,
      "sub_type": 2,
      "type": 4
    },
    "1420102": {
      "camp": [
        1
      ],
      "id": 1420102,
      "sub_type": 2,
      "type": 4
    },
    "1420103": {
      "camp": [
        1
      ],
      "id": 1420103,
      "sub_type": 2,
      "type": 4
    },
    "1420201": {
      "camp": [
        2
      ],
      "id": 1420201,
      "sub_type": 2,
      "type": 4
    },
    "1420202": {
      "camp": [
        2
      ],
      "id": 1420202,
      "sub_type": 2,
      "type": 4
    },
    "1420203": {
      "camp": [
        2
      ],
      "id": 1420203,
      "sub_type": 2,
      "type": 4
    },
    "1420301": {
      "camp": [
        3
      ],
      "id": 1420301,
      "sub_type": 2,
      "type": 4
    },
    "1420302": {
      "camp": [
        3
      ],
      "id": 1420302,
      "sub_type": 2,
      "type": 4
    },
    "1420303": {
      "camp": [
        3
      ],
      "id": 1420303,
      "sub_type": 2,
      "type": 4
    },
    "1420401": {
      "camp": [
        4
      ],
      "id": 1420401,
      "sub_type": 2,
      "type": 4
    },
    "1420402": {
      "camp": [
        4
      ],
      "id": 1420402,
      "sub_type": 2,
      "type": 4
    },
    "1420403": {
      "camp": [
        4
      ],
      "id": 1420403,
      "sub_type": 2,
      "type": 4
    },
    "1420501": {
      "camp": [
        5
      ],
      "id": 1420501,
      "sub_type": 2,
      "type": 4
    },
    "1420502": {
      "camp": [
        5
      ],
      "id": 1420502,
      "sub_type": 2,
      "type": 4
    },
    "1420503": {
      "camp": [
        5
      ],
      "id": 1420503,
      "sub_type": 2,
      "type": 4
    },
    "1420601": {
      "camp": [
        6
      ],
      "id": 1420601,
      "sub_type": 2,
      "type": 4
    },
    "1420602": {
      "camp": [
        6
      ],
      "id": 1420602,
      "sub_type": 2,
      "type": 4
    },
    "1420603": {
      "camp": [
        6
      ],
      "id": 1420603,
      "sub_type": 2,
      "type": 4
    },
    "1431201": {
      "camp": [
        1,
        2
      ],
      "id": 1431201,
      "sub_type": 3,
      "type": 4
    },
    "1431301": {
      "camp": [
        1,
        3
      ],
      "id": 1431301,
      "sub_type": 3,
      "type": 4
    },
    "1431401": {
      "camp": [
        1,
        4
      ],
      "id": 1431401,
      "sub_type": 3,
      "type": 4
    },
    "1431501": {
      "camp": [
        1,
        5
      ],
      "id": 1431501,
      "sub_type": 3,
      "type": 4
    },
    "1431601": {
      "camp": [
        1,
        6
      ],
      "id": 1431601,
      "sub_type": 3,
      "type": 4
    },
    "1432301": {
      "camp": [
        2,
        3
      ],
      "id": 1432301,
      "sub_type": 3,
      "type": 4
    },
    "1432401": {
      "camp": [
        2,
        4
      ],
      "id": 1432401,
      "sub_type": 3,
      "type": 4
    },
    "1432501": {
      "camp": [
        2,
        5
      ],
      "id": 1432501,
      "sub_type": 3,
      "type": 4
    },
    "1432601": {
      "camp": [
        2,
        6
      ],
      "id": 1432601,
      "sub_type": 3,
      "type": 4
    },
    "1433401": {
      "camp": [
        3,
        4
      ],
      "id": 1433401,
      "sub_type": 3,
      "type": 4
    },
    "1433501": {
      "camp": [
        3,
        5
      ],
      "id": 1433501,
      "sub_type": 3,
      "type": 4
    },
    "1433601": {
      "camp": [
        3,
        6
      ],
      "id": 1433601,
      "sub_type": 3,
      "type": 4
    },
    "1434501": {
      "camp": [
        4,
        5
      ],
      "id": 1434501,
      "sub_type": 3,
      "type": 4
    },
    "1434601": {
      "camp": [
        4,
        6
      ],
      "id": 1434601,
      "sub_type": 3,
      "type": 4
    },
    "1435601": {
      "camp": [
        5,
        6
      ],
      "id": 1435601,
      "sub_type": 3,
      "type": 4
    }
  },
  "tactics": {
    "1500101": {
      "camp": [
        1
      ],
      "effect_id_list": [
        15001011
      ],
      "id": 1500101,
      "item_temp": 1,
      "type": 5
    },
    "1500201": {
      "camp": [
        2
      ],
      "effect_id_list": [
        15002011
      ],
      "id": 1500201,
      "item_temp": 1,
      "type": 5
    },
    "1500301": {
      "camp": [
        3
      ],
      "effect_id_list": [
        15003011
      ],
      "id": 1500301,
      "item_temp": 1,
      "type": 5
    },
    "1500401": {
      "camp": [
        4
      ],
      "effect_id_list": [
        15004011
      ],
      "id": 1500401,
      "item_temp": 1,
      "type": 5
    },
    "1500501": {
      "camp": [
        5
      ],
      "effect_id_list": [
        15005011
      ],
      "id": 1500501,
      "item_temp": 1,
      "type": 5
    },
    "1500601": {
      "camp": [
        6
      ],
      "effect_id_list": [
        15006011
      ],
      "id": 1500601,
      "item_temp": 1,
      "type": 5
    }
  },
  "tasks": {
    "30602001": {
      "activity_id": 1102,
      "additional_parameter": [
        100001,
        1006,
        1
      ],
      "condition": 300001,
      "desc": "完成以下3个任务",
      "id": 30602001,
      "name": "勘察目标·Ⅰ",
      "need": 3,
      "phase": 1,
      "pre_id": 0,
      "reward": [
        [
          70,
          15
        ],
        [
          71,
          3
        ]
      ],
      "source": {},
      "system": "",
      "type": 1006,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602002": {
      "activity_id": 1102,
      "additional_parameter": [
        100001
      ],
      "condition": 300002,
      "desc": "累积获得300微光晶砾",
      "id": 30602002,
      "name": "累积获得300微光晶砾",
      "need": 300,
      "phase": 1,
      "pre_id": 0,
      "reward": [
        [
          70,
          15
        ],
        [
          71,
          3
        ]
      ],
      "source": {},
      "system": "",
      "type": 1006,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602003": {
      "activity_id": 1102,
      "additional_parameter": [
        100001,
        4
      ],
      "condition": 300004,
      "desc": "累积收集5个「刃影」外接程序",
      "id": 30602003,
      "name": "累积收集5个「刃影」外接程序",
      "need": 5,
      "phase": 1,
      "pre_id": 0,
      "reward": [
        [
          70,
          15
        ],
        [
          71,
          3
        ]
      ],
      "source": {},
      "system": "",
      "type": 1006,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602004": {
      "activity_id": 1102,
      "additional_parameter": [
        100001,
        0
      ],
      "condition": 300004,
      "desc": "累积收集10个任意战术外接程序",
      "id": 30602004,
      "name": "累积收集10个任意战术外接程序",
      "need": 10,
      "phase": 1,
      "pre_id": 0,
      "reward": [
        [
          70,
          15
        ],
        [
          71,
          3
        ]
      ],
      "source": {},
      "system": "",
      "type": 1006,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602005": {
      "activity_id": 1102,
      "additional_parameter": [
        100001,
        1006,
        2
      ],
      "condition": 300001,
      "desc": "完成以下3个任务",
      "id": 30602005,
      "name": "勘察目标·Ⅱ",
      "need": 3,
      "phase": 2,
      "pre_id": 0,
      "reward": [
        [
          70,
          30
        ],
        [
          71,
          6
        ]
      ],
      "source": {},
      "system": "",
      "type": 1006,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602006": {
      "activity_id": 1102,
      "additional_parameter": [
        100001
      ],
      "condition": 300008,
      "desc": "累积收集10个事件",
      "id": 30602006,
      "name": "累积收集10个事件",
      "need": 10,
      "phase": 2,
      "pre_id": 0,
      "reward": [
        [
          70,
          30
        ],
        [
          71,
          6
        ]
      ],
      "source": {},
      "system": "",
      "type": 1006,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602007": {
      "activity_id": 1102,
      "additional_parameter": [
        100001
      ],
      "condition": 300002,
      "desc": "累积获得800微光晶砾",
      "id": 30602007,
      "name": "累积获得800微光晶砾",
      "need": 800,
      "phase": 2,
      "pre_id": 0,
      "reward": [
        [
          70,
          30
        ],
        [
          71,
          6
        ]
      ],
      "source": {},
      "system": "",
      "type": 1006,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602008": {
      "activity_id": 1102,
      "additional_parameter": [
        100001,
        1
      ],
      "condition": 300006,
      "desc": "完成「紧急撤离」结局1次",
      "id": 30602008,
      "name": "完成「紧急撤离」结局1次",
      "need": 1,
      "phase": 2,
      "pre_id": 0,
      "reward": [
        [
          70,
          30
        ],
        [
          71,
          6
        ]
      ],
      "source": {},
      "system": "",
      "type": 1006,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602009": {
      "activity_id": 1102,
      "additional_parameter": [
        100001,
        1006,
        3
      ],
      "condition": 300001,
      "desc": "完成以下3个任务",
      "id": 30602009,
      "name": "勘察目标·Ⅲ",
      "need": 3,
      "phase": 3,
      "pre_id": 0,
      "reward": [
        [
          70,
          30
        ],
        [
          71,
          6
        ]
      ],
      "source": {},
      "system": "",
      "type": 1006,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602010": {
      "activity_id": 1102,
      "additional_parameter": [
        100001
      ],
      "condition": 300003,
      "desc": "累积收集12收集品",
      "id": 30602010,
      "name": "累积收集12个收集品",
      "need": 12,
      "phase": 3,
      "pre_id": 0,
      "reward": [
        [
          70,
          30
        ],
        [
          71,
          6
        ]
      ],
      "source": {},
      "system": "",
      "type": 1006,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602011": {
      "activity_id": 1102,
      "additional_parameter": [
        100001
      ],
      "condition": 300002,
      "desc": "累积获得2000微光晶砾",
      "id": 30602011,
      "name": "累积获得2000微光晶砾",
      "need": 2000,
      "phase": 3,
      "pre_id": 0,
      "reward": [
        [
          70,
          30
        ],
        [
          71,
          6
        ]
      ],
      "source": {},
      "system": "",
      "type": 1006,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602012": {
      "activity_id": 1102,
      "additional_parameter": [
        100001,
        0
      ],
      "condition": 300004,
      "desc": "累积收集30个任意战术外接程序",
      "id": 30602012,
      "name": "累积收集30个任意战术外接程序",
      "need": 30,
      "phase": 3,
      "pre_id": 0,
      "reward": [
        [
          70,
          30
        ],
        [
          71,
          6
        ]
      ],
      "source": {},
      "system": "",
      "type": 1006,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602013": {
      "activity_id": 1102,
      "additional_parameter": [
        100001,
        1006,
        4
      ],
      "condition": 300001,
      "desc": "完成以下3个任务",
      "id": 30602013,
      "name": "勘察目标·Ⅳ",
      "need": 3,
      "phase": 4,
      "pre_id": 0,
      "reward": [
        [
          70,
          30
        ],
        [
          71,
          6
        ]
      ],
      "source": {},
      "system": "",
      "type": 1006,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602014": {
      "activity_id": 1102,
      "additional_parameter": [
        100001
      ],
      "condition": 300002,
      "desc": "累积获得3000微光晶砾",
      "id": 30602014,
      "name": "累积获得3000微光晶砾",
      "need": 3000,
      "phase": 4,
      "pre_id": 0,
      "reward": [
        [
          70,
          30
        ],
        [
          71,
          6
        ]
      ],
      "source": {},
      "system": "",
      "type": 1006,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602015": {
      "activity_id": 1102,
      "additional_parameter": [
        100001,
        0
      ],
      "condition": 300009,
      "desc": "累积获取战术指令4次",
      "id": 30602015,
      "name": "累积获取战术指令4次",
      "need": 4,
      "phase": 4,
      "pre_id": 0,
      "reward": [
        [
          70,
          30
        ],
        [
          71,
          6
        ]
      ],
      "source": {},
      "system": "",
      "type": 1006,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602016": {
      "activity_id": 1102,
      "additional_parameter": [
        100001,
        2
      ],
      "condition": 300005,
      "desc": "通关1次难度评级Ⅱ",
      "id": 30602016,
      "name": "通关1次难度评级Ⅱ",
      "need": 1,
      "phase": 4,
      "pre_id": 0,
      "reward": [
        [
          70,
          30
        ],
        [
          71,
          6
        ]
      ],
      "source": {},
      "system": "",
      "type": 1006,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602017": {
      "activity_id": 1102,
      "additional_parameter": [
        100001,
        1006,
        5
      ],
      "condition": 300001,
      "desc": "完成以下3个任务",
      "id": 30602017,
      "name": "勘察目标·Ⅴ",
      "need": 3,
      "phase": 5,
      "pre_id": 0,
      "reward": [
        [
          70,
          30
        ],
        [
          71,
          6
        ]
      ],
      "source": {},
      "system": "",
      "type": 1006,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602018": {
      "activity_id": 1102,
      "additional_parameter": [
        100001
      ],
      "condition": 300002,
      "desc": "累积获得4000微光晶砾",
      "id": 30602018,
      "name": "累积获得4000微光晶砾",
      "need": 4000,
      "phase": 5,
      "pre_id": 0,
      "reward": [
        [
          70,
          30
        ],
        [
          71,
          6
        ]
      ],
      "source": {},
      "system": "",
      "type": 1006,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602019": {
      "activity_id": 1102,
      "additional_parameter": [
        100001,
        0
      ],
      "condition": 300009,
      "desc": "累积获取战术指令6次",
      "id": 30602019,
      "name": "累积获取战术指令6次",
      "need": 6,
      "phase": 5,
      "pre_id": 0,
      "reward": [
        [
          70,
          30
        ],
        [
          71,
          6
        ]
      ],
      "source": {},
      "system": "",
      "type": 1006,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602020": {
      "activity_id": 1102,
      "additional_parameter": [
        100001,
        3
      ],
      "condition": 300005,
      "desc": "通关1次难度评级III",
      "id": 30602020,
      "name": "通关1次难度评级III",
      "need": 1,
      "phase": 5,
      "pre_id": 0,
      "reward": [
        [
          70,
          30
        ],
        [
          71,
          6
        ]
      ],
      "source": {},
      "system": "",
      "type": 1006,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602101": {
      "activity_id": 1105,
      "additional_parameter": [
        100001
      ],
      "condition": 300003,
      "desc": "累积收集5个收集品",
      "id": 30602101,
      "name": "累积收集5个收集品",
      "need": 5,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602102": {
      "activity_id": 1105,
      "additional_parameter": [
        100001
      ],
      "condition": 300003,
      "desc": "累积收集10个收集品",
      "id": 30602102,
      "name": "累积收集10个收集品",
      "need": 10,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602103": {
      "activity_id": 1105,
      "additional_parameter": [
        100001
      ],
      "condition": 300003,
      "desc": "累积收集15个收集品",
      "id": 30602103,
      "name": "累积收集15个收集品",
      "need": 15,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602104": {
      "activity_id": 1105,
      "additional_parameter": [
        100001
      ],
      "condition": 300003,
      "desc": "累积收集20个收集品",
      "id": 30602104,
      "name": "累积收集20个收集品",
      "need": 20,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602105": {
      "activity_id": 1105,
      "additional_parameter": [
        100001
      ],
      "condition": 300003,
      "desc": "累积收集25个收集品",
      "id": 30602105,
      "name": "累积收集25个收集品",
      "need": 25,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602106": {
      "activity_id": 1105,
      "additional_parameter": [
        100001
      ],
      "condition": 300003,
      "desc": "累积收集30个收集品",
      "id": 30602106,
      "name": "累积收集30个收集品",
      "need": 30,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602107": {
      "activity_id": 1105,
      "additional_parameter": [
        100001
      ],
      "condition": 300003,
      "desc": "累积收集35个收集品",
      "id": 30602107,
      "name": "累积收集35个收集品",
      "need": 35,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602108": {
      "activity_id": 1105,
      "additional_parameter": [
        100001
      ],
      "condition": 300003,
      "desc": "累积收集40个收集品",
      "id": 30602108,
      "name": "累积收集40个收集品",
      "need": 40,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602109": {
      "activity_id": 1105,
      "additional_parameter": [
        100001
      ],
      "condition": 300003,
      "desc": "累积收集45个收集品",
      "id": 30602109,
      "name": "累积收集45个收集品",
      "need": 45,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602110": {
      "activity_id": 1105,
      "additional_parameter": [
        100001
      ],
      "condition": 300003,
      "desc": "累积收集50个收集品",
      "id": 30602110,
      "name": "累积收集50个收集品",
      "need": 50,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602111": {
      "activity_id": 1105,
      "additional_parameter": [
        100001
      ],
      "condition": 300003,
      "desc": "累积收集55个收集品",
      "id": 30602111,
      "name": "累积收集55个收集品",
      "need": 55,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602112": {
      "activity_id": 1105,
      "additional_parameter": [
        100001
      ],
      "condition": 300003,
      "desc": "累积收集60个收集品",
      "id": 30602112,
      "name": "累积收集60个收集品",
      "need": 60,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602113": {
      "activity_id": 1105,
      "additional_parameter": [
        100001
      ],
      "condition": 300003,
      "desc": "累积收集64个收集品",
      "id": 30602113,
      "name": "累积收集64个收集品",
      "need": 64,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602201": {
      "activity_id": 1104,
      "additional_parameter": [
        100001
      ],
      "condition": 300008,
      "desc": "累积收集5个事件",
      "id": 30602201,
      "name": "累积收集5个事件",
      "need": 5,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602202": {
      "activity_id": 1104,
      "additional_parameter": [
        100001
      ],
      "condition": 300008,
      "desc": "累积收集10个事件",
      "id": 30602202,
      "name": "累积收集10个事件",
      "need": 10,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602203": {
      "activity_id": 1104,
      "additional_parameter": [
        100001
      ],
      "condition": 300008,
      "desc": "累积收集15个事件",
      "id": 30602203,
      "name": "累积收集15个事件",
      "need": 15,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602204": {
      "activity_id": 1104,
      "additional_parameter": [
        100001
      ],
      "condition": 300008,
      "desc": "累积收集20个事件",
      "id": 30602204,
      "name": "累积收集20个事件",
      "need": 20,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602205": {
      "activity_id": 1104,
      "additional_parameter": [
        100001
      ],
      "condition": 300008,
      "desc": "累积收集25个事件",
      "id": 30602205,
      "name": "累积收集25个事件",
      "need": 25,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602206": {
      "activity_id": 1104,
      "additional_parameter": [
        100001
      ],
      "condition": 300008,
      "desc": "累积收集30个事件",
      "id": 30602206,
      "name": "累积收集30个事件",
      "need": 30,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602207": {
      "activity_id": 1104,
      "additional_parameter": [
        100001
      ],
      "condition": 300008,
      "desc": "累积收集35个事件",
      "id": 30602207,
      "name": "累积收集35个事件",
      "need": 35,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602208": {
      "activity_id": 1104,
      "additional_parameter": [
        100001
      ],
      "condition": 300008,
      "desc": "累积收集40个事件",
      "id": 30602208,
      "name": "累积收集40个事件",
      "need": 40,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602209": {
      "activity_id": 1104,
      "additional_parameter": [
        100001
      ],
      "condition": 300008,
      "desc": "累积收集45个事件",
      "id": 30602209,
      "name": "累积收集45个事件",
      "need": 45,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602210": {
      "activity_id": 1104,
      "additional_parameter": [
        100001
      ],
      "condition": 300008,
      "desc": "累积收集49个事件",
      "id": 30602210,
      "name": "累积收集49个事件",
      "need": 49,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602311": {
      "activity_id": 1107,
      "additional_parameter": [
        100001,
        1
      ],
      "condition": 300004,
      "desc": "累积收集4个「闪击」外接程序",
      "id": 30602311,
      "name": "累积收集4个「闪击」外接程序",
      "need": 4,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602312": {
      "activity_id": 1107,
      "additional_parameter": [
        100001,
        1
      ],
      "condition": 300004,
      "desc": "累积收集8个「闪击」外接程序",
      "id": 30602312,
      "name": "累积收集8个「闪击」外接程序",
      "need": 8,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602313": {
      "activity_id": 1107,
      "additional_parameter": [
        100001,
        1
      ],
      "condition": 300004,
      "desc": "累积收集12个「闪击」外接程序",
      "id": 30602313,
      "name": "累积收集12个「闪击」外接程序",
      "need": 12,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602314": {
      "activity_id": 1107,
      "additional_parameter": [
        100001,
        1
      ],
      "condition": 300004,
      "desc": "累积收集16个「闪击」外接程序",
      "id": 30602314,
      "name": "累积收集16个「闪击」外接程序",
      "need": 16,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602315": {
      "activity_id": 1107,
      "additional_parameter": [
        100001,
        1
      ],
      "condition": 300004,
      "desc": "累积收集20个「闪击」外接程序",
      "id": 30602315,
      "name": "累积收集20个「闪击」外接程序",
      "need": 20,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602321": {
      "activity_id": 1108,
      "additional_parameter": [
        100001,
        2
      ],
      "condition": 300004,
      "desc": "累积收集4个「压制」外接程序",
      "id": 30602321,
      "name": "累积收集4个「压制」外接程序",
      "need": 4,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602322": {
      "activity_id": 1108,
      "additional_parameter": [
        100001,
        2
      ],
      "condition": 300004,
      "desc": "累积收集8个「压制」外接程序",
      "id": 30602322,
      "name": "累积收集8个「压制」外接程序",
      "need": 8,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602323": {
      "activity_id": 1108,
      "additional_parameter": [
        100001,
        2
      ],
      "condition": 300004,
      "desc": "累积收集12个「压制」外接程序",
      "id": 30602323,
      "name": "累积收集12个「压制」外接程序",
      "need": 12,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602324": {
      "activity_id": 1108,
      "additional_parameter": [
        100001,
        2
      ],
      "condition": 300004,
      "desc": "累积收集16个「压制」外接程序",
      "id": 30602324,
      "name": "累积收集16个「压制」外接程序",
      "need": 16,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602325": {
      "activity_id": 1108,
      "additional_parameter": [
        100001,
        2
      ],
      "condition": 300004,
      "desc": "累积收集20个「压制」外接程序",
      "id": 30602325,
      "name": "累积收集20个「压制」外接程序",
      "need": 20,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602331": {
      "activity_id": 1109,
      "additional_parameter": [
        100001,
        3
      ],
      "condition": 300004,
      "desc": "累积收集4个「能盾」外接程序",
      "id": 30602331,
      "name": "累积收集4个「能盾」外接程序",
      "need": 4,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602332": {
      "activity_id": 1109,
      "additional_parameter": [
        100001,
        3
      ],
      "condition": 300004,
      "desc": "累积收集8个「能盾」外接程序",
      "id": 30602332,
      "name": "累积收集8个「能盾」外接程序",
      "need": 8,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602333": {
      "activity_id": 1109,
      "additional_parameter": [
        100001,
        3
      ],
      "condition": 300004,
      "desc": "累积收集12个「能盾」外接程序",
      "id": 30602333,
      "name": "累积收集12个「能盾」外接程序",
      "need": 12,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602334": {
      "activity_id": 1109,
      "additional_parameter": [
        100001,
        3
      ],
      "condition": 300004,
      "desc": "累积收集16个「能盾」外接程序",
      "id": 30602334,
      "name": "累积收集16个「能盾」外接程序",
      "need": 16,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602335": {
      "activity_id": 1109,
      "additional_parameter": [
        100001,
        3
      ],
      "condition": 300004,
      "desc": "累积收集20个「能盾」外接程序",
      "id": 30602335,
      "name": "累积收集20个「能盾」外接程序",
      "need": 20,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602341": {
      "activity_id": 1110,
      "additional_parameter": [
        100001,
        4
      ],
      "condition": 300004,
      "desc": "累积收集4个「刃影」外接程序",
      "id": 30602341,
      "name": "累积收集4个「刃影」外接程序",
      "need": 4,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602342": {
      "activity_id": 1110,
      "additional_parameter": [
        100001,
        4
      ],
      "condition": 300004,
      "desc": "累积收集8个「刃影」外接程序",
      "id": 30602342,
      "name": "累积收集8个「刃影」外接程序",
      "need": 8,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602343": {
      "activity_id": 1110,
      "additional_parameter": [
        100001,
        4
      ],
      "condition": 300004,
      "desc": "累积收集12个「刃影」外接程序",
      "id": 30602343,
      "name": "累积收集12个「刃影」外接程序",
      "need": 12,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602344": {
      "activity_id": 1110,
      "additional_parameter": [
        100001,
        4
      ],
      "condition": 300004,
      "desc": "累积收集16个「刃影」外接程序",
      "id": 30602344,
      "name": "累积收集16个「刃影」外接程序",
      "need": 16,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602345": {
      "activity_id": 1110,
      "additional_parameter": [
        100001,
        4
      ],
      "condition": 300004,
      "desc": "累积收集20个「刃影」外接程序",
      "id": 30602345,
      "name": "累积收集20个「刃影」外接程序",
      "need": 20,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602351": {
      "activity_id": 1111,
      "additional_parameter": [
        100001,
        5
      ],
      "condition": 300004,
      "desc": "累积收集4个「侵吞」外接程序",
      "id": 30602351,
      "name": "累积收集4个「侵吞」外接程序",
      "need": 4,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602352": {
      "activity_id": 1111,
      "additional_parameter": [
        100001,
        5
      ],
      "condition": 300004,
      "desc": "累积收集8个「侵吞」外接程序",
      "id": 30602352,
      "name": "累积收集8个「侵吞」外接程序",
      "need": 8,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602353": {
      "activity_id": 1111,
      "additional_parameter": [
        100001,
        5
      ],
      "condition": 300004,
      "desc": "累积收集12个「侵吞」外接程序",
      "id": 30602353,
      "name": "累积收集12个「侵吞」外接程序",
      "need": 12,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602354": {
      "activity_id": 1111,
      "additional_parameter": [
        100001,
        5
      ],
      "condition": 300004,
      "desc": "累积收集16个「侵吞」外接程序",
      "id": 30602354,
      "name": "累积收集16个「侵吞」外接程序",
      "need": 16,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602355": {
      "activity_id": 1111,
      "additional_parameter": [
        100001,
        5
      ],
      "condition": 300004,
      "desc": "累积收集20个「侵吞」外接程序",
      "id": 30602355,
      "name": "累积收集20个「侵吞」外接程序",
      "need": 20,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602361": {
      "activity_id": 1112,
      "additional_parameter": [
        100001,
        6
      ],
      "condition": 300004,
      "desc": "累积收集4个「冰结」外接程序",
      "id": 30602361,
      "name": "累积收集4个「冰结」外接程序",
      "need": 4,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602362": {
      "activity_id": 1112,
      "additional_parameter": [
        100001,
        6
      ],
      "condition": 300004,
      "desc": "累积收集8个「冰结」外接程序",
      "id": 30602362,
      "name": "累积收集8个「冰结」外接程序",
      "need": 8,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602363": {
      "activity_id": 1112,
      "additional_parameter": [
        100001,
        6
      ],
      "condition": 300004,
      "desc": "累积收集12个「冰结」外接程序",
      "id": 30602363,
      "name": "累积收集12个「冰结」外接程序",
      "need": 12,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602364": {
      "activity_id": 1112,
      "additional_parameter": [
        100001,
        6
      ],
      "condition": 300004,
      "desc": "累积收集16个「冰结」外接程序",
      "id": 30602364,
      "name": "累积收集16个「冰结」外接程序",
      "need": 16,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602365": {
      "activity_id": 1112,
      "additional_parameter": [
        100001,
        6
      ],
      "condition": 300004,
      "desc": "累积收集20个「冰结」外接程序",
      "id": 30602365,
      "name": "累积收集20个「冰结」外接程序",
      "need": 20,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          10
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602401": {
      "activity_id": 1113,
      "additional_parameter": [
        100001,
        1
      ],
      "condition": 300006,
      "desc": "通关「虚构推演：寻屿勘云记」中「紧急撤离」结局1次",
      "id": 30602401,
      "name": "通关「虚构推演：寻屿勘云记」中「紧急撤离」结局1次",
      "need": 1,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          60
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602402": {
      "activity_id": 1113,
      "additional_parameter": [
        100001,
        2
      ],
      "condition": 300006,
      "desc": "通关「虚构推演：寻屿勘云记」中「云端二重」结局1次",
      "id": 30602402,
      "name": "通关「虚构推演：寻屿勘云记」中「云端二重」结局1次",
      "need": 1,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          60
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602403": {
      "activity_id": 1113,
      "additional_parameter": [
        100001,
        3
      ],
      "condition": 300006,
      "desc": "通关「虚构推演：寻屿勘云记」中「暂时的平静」结局1次",
      "id": 30602403,
      "name": "通关「虚构推演：寻屿勘云记」中「暂时的平静」结局1次",
      "need": 1,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          60
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    },
    "30602404": {
      "activity_id": 1113,
      "additional_parameter": [
        100001,
        6
      ],
      "condition": 300006,
      "desc": "通关「虚构推演：寻屿勘云记」中「风波初定」结局1次",
      "id": 30602404,
      "name": "通关「虚构推演：寻屿勘云记」中「风波初定」结局1次",
      "need": 1,
      "phase": 0,
      "pre_id": 0,
      "reward": [
        [
          1,
          60
        ]
      ],
      "source": {},
      "system": "",
      "type": 1007,
      "unlock_condition": [
        1,
        100
      ]
    }
  }
}"""
DATA_SHA256 = "c78ad99c8386202861f5a2bfa728758da3d65abed7c35316727da6916f0b1112"

_DATA = json.loads(_DATA_JSON)
_CANONICAL_DATA_JSON = json.dumps(_DATA, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
if sha256(_CANONICAL_DATA_JSON.encode("utf-8")).hexdigest() != DATA_SHA256:
    raise RuntimeError("RogueTeam task catalog data hash mismatch")

_SUMMARY = {
    "tasks": len(_DATA["tasks"]),
    "achievements": len(_DATA["achievements"]),
    "programs": len(_DATA["programs"]),
    "tactics": len(_DATA["tactics"]),
    "excluded_foreign_tasks": len(_DATA["excluded_foreign_task_ids"]),
}
assert _SUMMARY == json.loads('{"achievements":23,"excluded_foreign_tasks":4,"programs":105,"tactics":6,"tasks":77}')
assert len(SOURCE_SHA256) == 49
assert _DATA["excluded_foreign_task_ids"] == [150294, 150295, 30604004, 40412003]
assert tuple(sorted(map(int, _DATA["achievements"]))) == (63001, 63002, 63003, 63004, 63006, 63007, 63008, 63009, 63010, 63011, 63012, 63013, 63014, 63015, 63016, 63017, 63018, 63019, 63020, 63021, 63022, 63023, 63024)
assert tuple(sorted(map(int, _DATA["tactics"]))) == (1500101, 1500201, 1500301, 1500401, 1500501, 1500601)

TASK_IDS = tuple(sorted(map(int, _DATA["tasks"])))
ACHIEVEMENT_IDS = tuple(sorted(map(int, _DATA["achievements"])))
PROGRAM_IDS = tuple(sorted(map(int, _DATA["programs"])))
TACTIC_IDS = tuple(sorted(map(int, _DATA["tactics"])))
EXCLUDED_FOREIGN_TASK_IDS = frozenset(_DATA["excluded_foreign_task_ids"])


def _lookup(group, ident, label):
    if type(ident) is not int:
        raise TypeError(f"{label} ID must be an exact int")
    try:
        value = _DATA[group][str(ident)]
    except KeyError:
        raise KeyError(ident) from None
    return deepcopy(value)


def get_task(task_id):
    """Return a deep copy of one frozen native AssignmentCfg row."""
    return _lookup("tasks", task_id, "task")


def get_achievement(achievement_id):
    """Return a deep copy of the selected native achievement fields."""
    return _lookup("achievements", achievement_id, "achievement")


def get_program(program_id):
    """Return a deep copy of one ordinary program's native camp metadata."""
    return _lookup("programs", program_id, "program")


def get_tactic(tactic_id):
    """Return a deep copy of one bounded native tactic item row."""
    return _lookup("tactics", tactic_id, "tactic")
