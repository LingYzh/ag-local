"""Pinned static formation relationships for the frozen 5.3.1/307/321 client."""
from __future__ import annotations
from hashlib import sha256
import json
from v5_server.business import h07_chips_rules as chip_rules

SOURCE_SHA256 = {'bundle_sha256': 'd39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019', 'combo_skill_cfg_sha256': 'eb46ac65477d8928e2b718b4ba9cb5907ddb6a97e300cbacb6ed2dc6c7330412', 'formation_proposal_tag_cfg_sha256': 'db69749604836046f103dbf8a64655dd488b31cd03ed40ab7f70d9690e8d81af', 'reserve_const_sha256': 'ba47db91276473a8883cd6b1ed192040f45810550d432416ea01c33510a51d50', 'game_setting_sha256': '42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81', 'reserve_proposal_template_sha256': '42ec30db7d213df401f3520b360b65f95f24b482df1f0c2742fafa4c24658bc0', 'battle_equip_seizure_stage_cfg_sha256': '4e11edace5dc94323da2886780b2623bde2a8c39a6cf4bd459e8940cfd5d58d0'}
# ComboSkillCfg has 86 root entries: 85 numeric combo IDs plus the `all` metadata array.
COMBO_SKILL_ROLES = {1: (1027, 1080), 2: (1084, 1011), 3: (1066, 1037), 4: (1099, 1093), 5: (1084, 1148, 1039), 6: (1199, 1050), 7: (1059, 1032), 8: (1035, 1026), 9: (1039, 1019), 10: (1011, 1111), 11: (1058, 1026), 12: (1038, 1139), 13: (1148, 1013), 14: (1093, 1050), 15: (1019, 1066), 16: (1019, 1111), 17: (1058, 1035), 18: (1199, 1184), 19: (1138, 1096), 20: (1094, 1048), 21: (1081, 1027), 22: (1080, 1127), 23: (1056, 1081), 24: (1119, 1184), 25: (1042, 1097), 26: (1067, 1068), 27: (1038, 1041), 28: (1033, 1066), 29: (1093, 1017), 30: (1016, 1058), 31: (1016, 1052), 32: (1024, 1035), 33: (1048, 1028), 34: (1028, 1111), 35: (1132, 1058), 36: (1071, 1068), 37: (1070, 1075), 38: (1075, 1076), 39: (1076, 1072), 40: (1072, 1074), 41: (1055, 1199), 42: (1055, 1049), 43: (1158, 1132), 44: (1074, 1060), 45: (1076, 1061), 46: (1199, 1150, 1093), 47: (1150, 1199), 48: (1119, 1015), 49: (1015, 1095), 50: (1119, 1028), 51: (1284, 1138), 52: (1081, 1055), 53: (1042, 1197), 54: (1033, 1094), 55: (1049, 1150), 56: (1022, 1042), 57: (1021, 1041), 58: (1020, 1156), 59: (1052, 1024), 60: (1095, 1111), 61: (1089, 1020), 62: (1248, 1028), 63: (1061, 1133), 64: (1059, 1067), 65: (1034, 1015), 66: (1012, 1060), 67: (1073, 1074), 68: (1248, 1150), 69: (1211, 1284), 70: (1045, 1046), 71: (1111, 1089), 72: (1022, 1047), 73: (1013, 1083), 74: (1043, 1055), 75: (1044, 1211), 76: (1111, 1211), 77: (1133, 1194), 78: (1137, 1248), 79: (1053, 1070), 80: (1061, 1075), 81: (1053, 1170), 82: (1054, 1170), 83: (1054, 1077), 84: (1166, 1211), 85: (1034, 1095)}
FORMATION_TAG_IDS = frozenset((1, 2, 3, 4, 5, 6, 7, 8, 9))
PROPOSAL_TEAM_TYPE = 9999
OWNED_HERO_TYPE = 1
# GameSetting.default_formation_num_max.value[1] bounds client temporary proposal IDs.
PROPOSAL_SLOT_LIMIT = 20
MAX_HERO_POS_COUNT = 3
NAME_LIMIT = 16
MIMIR_CHIP_LIMIT = 2
SEIZURE_STAGE_IDS = frozenset(range(3070101, 3070127))
SEIZURE_TEAM_TYPE = 11
SEIZURE_CONT_ID = 0
SEIZURE_TEAM_INDEX = 0
CURRENT_TEAM_TYPE = 103
CURRENT_CONT_ID = 2
CURRENT_TEAM_INDICES = frozenset((1, 2))
CURRENT_SAVE_SOURCES = {
    "reserve_action_trace": "b819e89d6f793ab332c8f13fab7a9639a4c222369e446aecbda172afc6cbc2a6",
    "reserve_container_trace": "43146bc8857af537eadff8b7f7050a473441cee791bc2df7a29108e88d993709",
    "reserve_team_trace": "e0d2752e26793c361002960e5c13f29e6dc56b5a6f58da52d008df80f630d1f6",
    "save_capture_decoded": "438e89da05dbf8889ebfd5141a5086ab975e1a114957f243504ddf51e313c176",
    "cold_capture_decoded": "9715768470e966e8eb429fd5ef62b0a4e4605670aa5caffc29691d0e1f26b7d0",
}
# This is a local compatibility snapshot taken only after a successful
# type-53 54030 entry. The observed client does not send 63000 in this flow.
BATTLE_ENTRY_SAVE_POLICY = "successful-type53-entry-local-team-snapshot"
CHIP_RULES_SHA256 = chip_rules.RULES_SHA256
_RULES = {"source": SOURCE_SHA256, "combo_skill_roles": COMBO_SKILL_ROLES,
          "formation_tag_ids": sorted(FORMATION_TAG_IDS),
          "proposal_team_type": PROPOSAL_TEAM_TYPE,
          "owned_hero_type": OWNED_HERO_TYPE,
          "proposal_slot_limit": PROPOSAL_SLOT_LIMIT,
          "max_hero_pos_count": MAX_HERO_POS_COUNT, "name_limit": NAME_LIMIT,
          "mimir_chip_limit": MIMIR_CHIP_LIMIT,
          "current_team_save": {
              "sources": CURRENT_SAVE_SOURCES,
              "provider_list": "teams_info_list",
              "team_type": CURRENT_TEAM_TYPE, "cont_id": CURRENT_CONT_ID,
              "team_indices": sorted(CURRENT_TEAM_INDICES),
              "policy": "update-two-existing-slots-only; owned-nonempty-teams; no-provider-push; owner-zero-equivalent",
          },
          "seizure_team_persistence": {
              "stage_ids": sorted(SEIZURE_STAGE_IDS),
              "provider_list": "teams_info_list",
              "team_type": SEIZURE_TEAM_TYPE,
              "cont_id": SEIZURE_CONT_ID,
              "team_index": SEIZURE_TEAM_INDEX,
              "save_policy": BATTLE_ENTRY_SAVE_POLICY,
          },
          "chip_rules_sha256": CHIP_RULES_SHA256}
MULTI_CHESS_TEAM_TYPE = 105
_RULES["multi_chess_save"] = {"type": MULTI_CHESS_TEAM_TYPE, "request": 63006,
                             "provider": "chess_teams_info_list", "cont_id": 0}
RULES_DOCUMENT = _RULES
RULES_SHA256 = sha256(json.dumps(_RULES, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")).hexdigest()
