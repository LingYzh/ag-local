"""Frozen combo-skill upgrade gates for the 5.3.1/307/321 client."""
from __future__ import annotations

from hashlib import sha256
import json
from types import MappingProxyType

from v5_server.business import h07_formations_rules


SOURCE_BUNDLE_SHA256 = "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019"
SCHEMA_SHA256 = "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0"
COLD_PROJECTION_SHA256 = "71e9d3bc21ad157f91f766b2a211588ea51e40891f5893ba842c893dea2f5301"
SOURCE_SHA256 = {
    "ComboSkillAction.lua": "6cb56664f36b5caf858dae8740b08334454b53aacec6665782d23f99f1e5fa56",
    "ComboSkillAction.lua.traces.json": "f676701ea3536618a43cece41baca2048dd12491988d497b3ab8d512586e26c",
    "ComboSkillData.lua": "9cc4d629076441ae9327dbb2bdb0543ffce8c27dd9a028e21b771b91a0fec246",
    "ComboSkillData.lua.traces.json": "fc9f30621dbf16505e0025362c6975d55a73a8f296109d787adb227a03d1cf2d",
    "ComboSkillCfg.lua": "eb46ac65477d8928e2b718b4ba9cb5907ddb6a97e300cbacb6ed2dc6c7330412",
    "ComboSkillCfg.lua.traces.json": "949e215fd1b0ebde80fca5a4878ab8c07ca8ff8834719152d9b90595db6de3f3",
    "ComboSkillLevelCfg.lua": "21fb9345a35c62d22947f4773d19a544865b9b9434b0ee1be689293b5bde7b1e",
    "ComboSkillLevelCfg.lua.traces.json": "af9ab4c18f010e441d363162a5f4321222439097c1360979977cb0b9707490a2",
    "ComboSkillTools.lua": "fcffa42099b946045cd96d8a666f82e412e01c84a2a0022d0385bc6d41cebf00",
    "ComboSkillTools.lua.traces.json": "1ff09b38f858e5cbf28a97a8bf2358308cd7671308f58995ee7b3357637308e3",
    "HeroTrammelsView.lua": "8e58e4d22b9ed5e84dcbfd7c15c7b03f2f1a6383e913dc050febff8543c0156c",
    "HeroTrammelsView.lua.traces.json": "8b042b2817dd20e22e0f9a3fa6a6f9ea1fd80b503dc10f7661636f0d1d3dbde2",
    "HeroTools.lua": "7116103716b455f65a77ce0a7a6d9b3157e5c07447425ba148d7d23829ec6d30",
    "HeroTools.lua.traces.json": "3bf311a7ce9d03239ae7e48a6c2fc12a66500b83622b91b35ab3c6eba6e5b18f",
    "HeroData.lua": "d18ac9a3f7856a31fb1cf9dfb3f0ace3ee5de7c3a030b4b2941b0e1dcee4a507",
    "HeroData.lua.traces.json": "d39a516817e6df6b8a6d2db305e9146bc17e0557ab60d2546ff4edc56e54aecc",
    "HeroCfg.lua": "a506de2244fc4b9b8f88dfad45ec5445c83a07df4e3b8b876f8b7d4c152e414f",
    "HeroCfg.lua.traces.json": "954a398bd8a76f72ebed7af6c01d1b6e537f78e5aab3784658a633995eebf163",
    "GameSetting.lua": "42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81",
    "GameSetting.lua.traces.json": "146677d9dfe3d4e5f1ad0b36bd864d32bea41971fe5b7d4bae4af27603dfef15",
    "HeroConst.lua": "70cd68df51db246fd67c95b02908d6faf7fabf290bdf3b11b18aa83938bee82b",
    "HeroConst.lua.traces.json": "021a9dc4934b7f72cc53d792b1dcfce4748503a482cc5f5b772b1a299d0bf647",
    "HeroStarUpTemplateCfg.lua": "71f0b1c79c1c40cdddac4baff952c76dd1675ab5750d6f58655cdbfdbc10ee94",
    "HeroStarUpTemplateCfg.lua.traces.json": "4750a6d310ef25d60ee783080ffea6e3a7361670345d091817e5cda256a05c7e",
    "HeroStarSkillCfg.lua": "47d33e2dac20b38fe5e46c014e8d343610404839944f7d803ec0b1f68ae0b6ce",
    "HeroStarSkillCfg.lua.traces.json": "915faba79cce5d5b08afe839a914c14260558172efcdf7628a4081d7400b152d",
}
FORMATION_RULES_SHA256 = h07_formations_rules.RULES_SHA256
COMBO_SKILL_ROLES = h07_formations_rules.COMBO_SKILL_ROLES
KNOWN_SKILL_IDS = frozenset(COMBO_SKILL_ROLES)
MAX_LEVEL = 3
COMBO_SKILL_RELATED_SKILL_SLOT = 5

# HeroCfg.skills[5] and star_up_skill_template for every hero used by the 85
# configured combo skills. The source hash above binds these compiled values.
HERO_COMBO_SKILL_INFO = MappingProxyType({
    1011: (1011209, 2), 1012: (1012209, 2), 1013: (1013209, 1),
    1015: (1015209, 2), 1016: (1016209, 1), 1017: (1017209, 2),
    1019: (1019209, 2), 1020: (1020209, 1), 1021: (1021209, 2),
    1022: (1022209, 2), 1024: (1024209, 2), 1026: (1026209, 3),
    1027: (1027209, 1), 1028: (1028209, 2), 1032: (1032209, 2),
    1033: (1033209, 4), 1034: (1034209, 2), 1035: (1035209, 1),
    1037: (1037209, 2), 1038: (1038209, 1), 1039: (1039209, 4),
    1041: (1041209, 2), 1042: (1042209, 2), 1043: (1043209, 6),
    1044: (1044209, 5), 1045: (1045209, 2), 1046: (1046209, 2),
    1047: (1047209, 2), 1048: (1048209, 2), 1049: (1049209, 2),
    1050: (1050209, 1), 1052: (1052209, 4), 1053: (1053209, 6),
    1054: (1054209, 5), 1055: (1055209, 2), 1056: (1056209, 1),
    1058: (1058209, 1), 1059: (1059209, 2), 1060: (1060209, 2),
    1061: (1061209, 2), 1066: (1066209, 1), 1067: (1067209, 2),
    1068: (1068209, 2), 1070: (1070209, 2), 1071: (1071209, 1),
    1072: (1072209, 4), 1073: (1073209, 1), 1074: (1074209, 2),
    1075: (1075209, 3), 1076: (1076209, 1), 1077: (1077209, 6),
    1080: (1080209, 1), 1081: (1081209, 2), 1083: (1083209, 2),
    1084: (1084209, 1), 1089: (1089209, 2), 1093: (1093236, 2),
    1094: (1094209, 2), 1095: (1095209, 1), 1096: (1096209, 3),
    1097: (1097209, 4), 1099: (1099209, 2), 1111: (1111209, 2),
    1119: (1119209, 2), 1127: (1127209, 4), 1132: (1132209, 2),
    1133: (1133209, 4), 1137: (1137209, 6), 1138: (1138209, 1),
    1139: (1139209, 1), 1148: (1148209, 2), 1150: (1150209, 2),
    1156: (1156209, 2), 1158: (1158209, 2), 1166: (1166209, 6),
    1170: (1170209, 6), 1184: (1184209, 3), 1194: (1194209, 6),
    1197: (1197209, 4), 1199: (1199209, 2), 1211: (1211209, 2),
    1248: (1248209, 2), 1284: (1284209, 2),
})

# (star stage, HeroCfg.skills slot, added levels), filtered to
# HeroConst.HERO_STAR_SKILL_TYPE.SKILL_UP / HeroStarSkillCfg.type == 2.
STAR_SKILL_UPS_BY_TEMPLATE = MappingProxyType({
    1: ((304, 1, 10), (401, 2, 10), (402, 3, 10), (501, 4, 10), (503, 5, 10)),
    2: ((304, 2, 10), (402, 1, 10), (404, 3, 10), (502, 4, 10), (503, 5, 10)),
    3: ((304, 1, 10), (402, 2, 10), (404, 3, 10), (502, 4, 10), (504, 5, 10)),
    4: ((304, 1, 10), (401, 2, 10), (402, 3, 10), (501, 4, 10), (504, 5, 10)),
    5: ((304, 1, 10), (401, 2, 10), (402, 3, 10), (501, 4, 10), (503, 5, 10)),
    6: ((304, 2, 10), (402, 1, 10), (404, 3, 10), (502, 4, 10), (503, 5, 10)),
})

# Rows are (condition ID, type, target); current level 0 is the initial
# unlock-state condition set and is not an upgrade request from level 1.
ALL_LEVEL_CONDITIONS = MappingProxyType({
    0: ((1, 1, 20), (2, 2, 15)),
    1: ((3, 3, 4), (4, 4, 5), (5, 1, 35)),
    2: ((6, 3, 4), (7, 4, 10), (8, 5, 50)),
})
UPGRADE_CONDITIONS_BY_CURRENT_LEVEL = MappingProxyType({
    1: ALL_LEVEL_CONDITIONS[1],
    2: ALL_LEVEL_CONDITIONS[2],
})
PROGRESS_IDS = frozenset(
    condition_id
    for rows in ALL_LEVEL_CONDITIONS.values()
    for condition_id, condition_type, _target in rows
    if condition_type != 1
)
COST_ITEMS = ()
PROGRESS_POLICY = "localcompat-preserve-every-captured-progress-row-and-count; never synthesize battle progress"

RULES_DOCUMENT = {
    "format": 1,
    "source_bundle_sha256": SOURCE_BUNDLE_SHA256,
    "schema_sha256": SCHEMA_SHA256,
    "cold_projection_sha256": COLD_PROJECTION_SHA256,
    "source_sha256": SOURCE_SHA256,
    "formation_rules_sha256": FORMATION_RULES_SHA256,
    "provider_command": 73001,
    "dependency_provider_commands": [14009],
    "transaction_kind": "combo_skill_upgrade",
    "request": "p73_pb.cs_73018 {cooperate_unique_skill_id}",
    "response": "p73_pb.sc_73019 {result:uint32}; 73003 skill update first on success",
    "combo_skill_roles": {str(key): list(value) for key, value in COMBO_SKILL_ROLES.items()},
    "max_level": MAX_LEVEL,
    "conditions_by_config_level": {
        str(level): [list(row) for row in rows]
        for level, rows in ALL_LEVEL_CONDITIONS.items()
    },
    "upgrade_conditions_by_current_level": {
        str(level): [list(row) for row in rows]
        for level, rows in UPGRADE_CONDITIONS_BY_CURRENT_LEVEL.items()
    },
    "hero_skill_qualification": {
        "owner_gate": "every configured cooperate_role_ids hero must exist in 14009.hero_info_list with unlock == 1",
        "related_skill_slot": COMBO_SKILL_RELATED_SKILL_SLOT,
        "game_setting": "hero_combo_skill_relate.value[1] == 5",
        "hero_cfg_mapping": {str(key): list(value) for key, value in HERO_COMBO_SKILL_INFO.items()},
        "base_skill_lookup": "HeroTools.GetSkillLv; an absent skill entry returns client default 0",
        "star_additions": {
            str(template): [list(row) for row in rows]
            for template, rows in STAR_SKILL_UPS_BY_TEMPLATE.items()
        },
        "total": "minimum HeroTools.GetTotalSkillLv over all cooperate roles; base + active star skill additions",
        "transition_additions": "excluded; ComboSkillTools caller uses GetTotalSkillLv, not transition skill totals",
        "trust_gate": False,
    },
    "progress": {
        "source": "73001.info.skill_list[].progress_list keyed by ComboSkillLevelCfg.id",
        "missing_skill_row_level": 1,
        "missing_progress": 0,
        "valid_ids": sorted(PROGRESS_IDS),
        "policy": PROGRESS_POLICY,
    },
    "costs": {
        "items": list(COST_ITEMS),
        "coins": 0,
        "evidence": "HeroTrammelsView.lua upgrade caller and ComboSkillCfg/ComboSkillLevelCfg contain no payment call or cost fields",
    },
    "state_update": "increment only the target skill row level by one; preserve its progress_list and every unrelated provider field/skill row",
    "notifications": {
        "provider_update": [73003, "p73_pb.sc_73003", {"skill": "deep copy of updated target row"}],
        "order": "73003 before 73019 result ACK",
        "full_73001_push": False,
        "hero_14007_push": False,
        "task_effect": False,
    },
    "atomicity": "unknown skill, malformed provider/progress, owner failure, unmet gate, max level, or numeric overflow leaves all state and wallet untouched",
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


__all__ = [
    "ALL_LEVEL_CONDITIONS", "COLD_PROJECTION_SHA256",
    "COMBO_SKILL_RELATED_SKILL_SLOT", "COMBO_SKILL_ROLES",
    "COST_ITEMS", "FORMATION_RULES_SHA256", "HERO_COMBO_SKILL_INFO",
    "KNOWN_SKILL_IDS", "MAX_LEVEL", "PROGRESS_IDS", "PROGRESS_POLICY",
    "RULES_DOCUMENT", "RULES_SHA256", "SCHEMA_SHA256", "SOURCE_BUNDLE_SHA256",
    "SOURCE_SHA256", "STAR_SKILL_UPS_BY_TEMPLATE",
    "UPGRADE_CONDITIONS_BY_CURRENT_LEVEL",
]
