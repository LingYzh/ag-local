"""Frozen relation-story reward rows extracted from the current client bundle.

Rows are keyed by HeroRelationCfg.id and carry the exact main/related hero pair,
the unique HeroRelationNetCfg intimate index, story ID, and condition ID. The
client's global condition checker treats missing ConditionCfg[0] as true.
"""
from __future__ import annotations

from hashlib import sha256
import json
from types import MappingProxyType
from typing import NamedTuple


SOURCE_SHA256 = {
    "bundle": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
    "schema": "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0",
    "ArchiveAction.lua": "f33a6bf774bdc1d21594253b7ae0a9975dfe9ba67a38dbd297f1895472a0c313",
    "ArchiveAction.lua.traces.json": "b7084323663e23bab9deee9dba853636a7d4434346604810ee8e5b1082c112b3",
    "ArchiveData.lua": "64e5b99ab21f0eb609ae9836e6b95ad0912ae579ac54b07c6f9e246c217a8be7",
    "ArchiveData.lua.traces.json": "b4cce9d1f0b935db08e02c1ac2a17962ca1a9b8e176c2f5aca717133d3623d80",
    "HeroRelationCfg.lua": "596eaad5c49757dbe37ad46d47c7629dbed742564c238b0ab698bbac9d5414f5",
    "HeroRelationCfg.lua.traces.json": "c0e43033ff4423b8e218db50dab767ec19a538fd114d814a924be7595715f427",
    "HeroRelationNetCfg.lua": "c126481950152d566e2d8a6968804d66a330790085329f4652e5bcf9e95e2611",
    "HeroRelationNetCfg.lua.traces.json": "30711fc696a5a5aaefa31c2d6776637d4b45334f569b53db55b2c16721e5e113",
    "ConditionCfg.lua": "22ab87299cd856bfc7a0fb8e2b447883668ca51a25ba1815f72deb8f103ed580",
    "ConditionCfg.lua.traces.json": "09f9c201e3fae0a84359763243c8c8b5b6b8690eed86e61fa0b2430aea6e7bb5",
    "P08Support.lua": "b5c1c80a3408c48b134fd225d9e9c6d3447de26d2145050be7390043658bf65f",
    "P08Support.lua.traces.json": "4b3d785c1bef1e1dd3fd9b81ab24aa6ea96363972ff6b69a503e055fe7004127",
}

REWARD_ITEM_ID = 1
REWARD_AMOUNT = 30


class RelationStoryRule(NamedTuple):
    main_hero_id: int
    related_hero_id: int
    relation_index: int
    story_id: int
    condition_id: int


# Format: (HeroRelationCfg.id, main hero, related hero, intimate index,
#          story id, story condition id).
_STORY_ROWS = (
    (2, 1199, 1050, 5, 711990101, 0),
    (4, 1199, 1026, 1, 711990102, 0),
    (5, 1199, 1055, 1, 711990103, 0),
    (101101, 1011, 1084, 5, 710110101, 0),
    (101102, 1011, 1111, 4, 710110102, 0),
    (101104, 1011, 1048, 3, 710110103, 0),
    (101905, 1019, 1066, 4, 710190102, 0),
    (101906, 1019, 1039, 5, 710190101, 0),
    (102201, 1022, 1038, 1, 710220103, 0),
    (102204, 1022, 1042, 4, 710220102, 0),
    (102205, 1022, 1021, 5, 710220101, 0),
    (102801, 1028, 1119, 1, 710280101, 0),
    (102803, 1028, 1080, 3, 710280102, 0),
    (102804, 1028, 1066, 4, 710280103, 0),
    (103304, 1033, 1019, 4, 710330102, 0),
    (103305, 1033, 1066, 5, 710330101, 0),
    (103902, 1039, 1084, 2, 710390102, 0),
    (103903, 1039, 1148, 3, 710390101, 0),
    (103905, 1039, 1019, 5, 710390103, 0),
    (104101, 1041, 1038, 5, 710410101, 0),
    (104103, 1041, 1042, 3, 710410102, 0),
    (104104, 1041, 1097, 1, 710410103, 0),
    (104801, 1048, 1094, 1, 710480103, 0),
    (104805, 1048, 1028, 5, 710480102, 0),
    (104806, 1048, 1059, 4, 710480101, 0),
    (104901, 1049, 1150, 1, 710490103, 0),
    (104903, 1049, 1093, 3, 710490102, 0),
    (104905, 1049, 1015, 5, 710490101, 0),
    (105001, 1050, 1099, 1, 710500102, 0),
    (105005, 1050, 1093, 5, 710500101, 0),
    (106601, 1066, 1037, 1, 710660101, 0),
    (106603, 1066, 1096, 3, 710660104, 0),
    (106604, 1066, 1019, 4, 710660103, 0),
    (107503, 1075, 1074, 3, 710750103, 0),
    (107504, 1075, 1061, 4, 710750102, 0),
    (107505, 1075, 1076, 5, 710750101, 0),
    (108103, 1081, 1019, 3, 710810101, 0),
    (108104, 1081, 1039, 4, 710810102, 0),
    (108105, 1081, 1027, 5, 710810103, 0),
    (108403, 1084, 1039, 3, 710840101, 0),
    (109301, 1093, 1199, 1, 710930103, 0),
    (109303, 1093, 1055, 3, 710930101, 0),
    (109305, 1093, 1150, 5, 710930102, 0),
    (109502, 1095, 1020, 2, 710950103, 0),
    (109503, 1095, 1012, 3, 710950102, 0),
    (109505, 1095, 1015, 5, 710950101, 0),
    (109901, 1099, 1093, 4, 710990101, 0),
    (109903, 1099, 1184, 2, 710990102, 0),
    (109906, 1099, 1019, 3, 710990103, 0),
    (111103, 1111, 1019, 2, 711110101, 0),
    (111105, 1111, 1028, 1, 711110102, 0),
    (111902, 1119, 1184, 2, 711190103, 0),
    (111903, 1119, 1015, 2, 711190101, 0),
    (111904, 1119, 1028, 3, 711190102, 0),
    (113301, 1133, 1061, 1, 711330103, 0),
    (113302, 1133, 1028, 2, 711330101, 0),
    (113303, 1133, 1248, 3, 711330102, 0),
    (113901, 1139, 1038, 1, 711390101, 0),
    (113904, 1139, 1027, 4, 711390102, 0),
    (114802, 1148, 1013, 1, 711480104, 0),
    (114803, 1148, 1084, 3, 711480101, 0),
    (114804, 1148, 1019, 2, 711480103, 0),
    (114807, 1148, 1039, 3, 711480102, 0),
    (115002, 1150, 1284, 2, 711500103, 0),
    (115003, 1150, 1055, 3, 711500101, 0),
    (115004, 1150, 1049, 4, 711500102, 0),
    (118401, 1184, 1027, 1, 710840103, 0),
    (118402, 1184, 1248, 2, 710840102, 0),
    (121701, 1127, 1081, 1, 710270105, 0),
    (121702, 1127, 1056, 2, 710270104, 0),
    (121705, 1127, 1080, 5, 710270101, 0),
    (128404, 1284, 1047, 4, 710840104, 0),
    (128405, 1284, 1211, 5, 710840105, 0),
)

STORY_RULES = MappingProxyType({
    reward_id: RelationStoryRule(main_id, related_id, index, story_id, condition_id)
    for reward_id, main_id, related_id, index, story_id, condition_id in _STORY_ROWS
})
SUPPORTED_REWARD_IDS = frozenset(STORY_RULES)

RULES_DOCUMENT = {
    "source_sha256": SOURCE_SHA256,
    "provider_command": 73007,
    "dependency_provider_commands": [14009, 15009],
    "request_command": 73022,
    "response_command": 73023,
    "provider_field": "73007.got_reward_id_list",
    "claim_key": "HeroRelationCfg.id",
    "story_rows": {str(key): list(value) for key, value in STORY_RULES.items()},
    "reward": {"item_id": REWARD_ITEM_ID, "amount": REWARD_AMOUNT,
               "source_provider": 15009},
    "qualification": {
        "main_hero": "14009.hero_info_list[].hero_base_info.id exact match and unlock == 1",
        "relation_index": "unique HeroRelationNetCfg.intimate index for main/related pair; index != 0",
        "trust": "14009 hero trust.level >= relation index",
        "condition_zero": {
            "condition_cfg_key_zero_present": False,
            "p08support_prototype": 24,
            "instructions": [
                [0, "GGET", "ConditionCfg"], [1, "TGETV"],
                [2, "ISNEP"], [3, "JMP"], [4, "KPRI", 2],
                [5, "KSHORT", 0], [6, "KSHORT", 0], [7, "RET"],
                [8, "KPRI", 1],
            ],
            "lj_kpri_mapping": {0: "nil", 1: "false", 2: "true"},
            "missing_row_path": "nil at PC2 skips PC3 JMP; PC4 KPRI c=2 returns true",
            "present_row_path": "PC8 KPRI c=1 initializes false before condition evaluation",
        },
        "receipt": "73007.got_reward_id_list is the only relation story read/claim receipt",
        "related_hero_ownership": "not required",
    },
    "atomicity": "one-time append and one currency grant; unsupported, duplicate, ineligible, or overflow returns result=2 with no mutation",
    "notifications": "one absolute 17023 wallet update followed by 73023 ACK; no 73007 push, hero push, or task effects",
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()
