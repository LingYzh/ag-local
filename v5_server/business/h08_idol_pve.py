"""Bounded local-compatible stage 101 producer."""
from copy import deepcopy
import hashlib
import json
import secrets
from v5_server.business import h08_idol_score as score
from v5_server.business.h07_archive_texts import ARCHIVE_HERO_IDS, SOURCE_SHA256 as ARCHIVE_SOURCE_SHA256

PROVIDER_COMMAND = 58189
DEPENDENCY_PROVIDER_COMMANDS = (58169, 58001)
EXTRA_PROVIDER_COMMANDS = (58169, 58001)
REPLAY_KEY = (58189, 'idol_pve')
TRANSACTION_KINDS = frozenset(('idol_pve_prepare','idol_pve_finish','idol_pve_prepare_v2','idol_pve_finish_v2','idol_train','idol_daily_refresh','idol_camp_deploy'))
MUST_COMMIT_KINDS = TRANSACTION_KINDS
NO_TASK_EFFECT = True
REPLAY_TASK_STATE = True
NOTIFY_PROVIDER = False
NOTIFY_PROVIDER_KINDS = frozenset({'idol_pve_finish','idol_pve_finish_v2'})
RPC_SPECS = {
    58174: ('idol_camp_deploy','p58_pb.cs_58174','p58_pb.sc_58175',{'hero_pos_list'},{'hero_pos_list'}),
    58166: ('idol_train','p58_pb.cs_58166','p58_pb.sc_58167',{'hero_id','attribute_index'},set()),
    58186: ('idol_pve_prepare','p58_pb.cs_58186','p58_pb.sc_58187',{'stage_id'},set()),
    58164: ('idol_pve_finish','p58_pb.cs_58164','p58_pb.sc_58165',{'battle_type','acc_event'},set()),
}

# Fixed BackHomeHeroCfg sha256 dee22f9003e0495f18ee3289fe778c917e882d27b06be032826f642efca813a2.
IDOL_HERO_CONFIG = {1012: {'idol_active_skill_list': [[101201, 1400]],
        'idol_base_attribute': [[180, 900], [220, 1100], [180, 900], [200, 1000], [220, 1100]],
        'idol_passive_skill_list': [[101202, 1000]],
        'idol_style': [2, 5],
        'idol_weight': [16, 25, 16, 18, 25]},
 1013: {'idol_active_skill_list': [[101301, 1400]],
        'idol_base_attribute': [[180, 900], [220, 1100], [200, 1000], [180, 900], [220, 1100]],
        'idol_passive_skill_list': [[101302, 1000]],
        'idol_style': [2, 3],
        'idol_weight': [16, 25, 25, 16, 18]},
 1020: {'idol_active_skill_list': [[102001, 1400]],
        'idol_base_attribute': [[180, 900], [220, 1100], [240, 1200], [180, 900], [180, 900]],
        'idol_passive_skill_list': [[102002, 1000]],
        'idol_style': [3],
        'idol_weight': [17, 23, 26, 17, 17]},
 1021: {'idol_active_skill_list': [[102101, 1400]],
        'idol_base_attribute': [[220, 1100], [200, 1000], [220, 1100], [180, 900], [180, 900]],
        'idol_passive_skill_list': [[102102, 1000]],
        'idol_style': [1, 3],
        'idol_weight': [25, 18, 25, 16, 16]},
 1022: {'idol_active_skill_list': [[102201, 1400]],
        'idol_base_attribute': [[220, 1100], [180, 900], [200, 1000], [220, 1100], [180, 900]],
        'idol_passive_skill_list': [[102202, 1000]],
        'idol_style': [1, 4],
        'idol_weight': [25, 16, 18, 25, 16]},
 1034: {'idol_active_skill_list': [[103401, 1400]],
        'idol_base_attribute': [[220, 1100], [220, 1100], [200, 1000], [200, 1000], [160, 800]],
        'idol_passive_skill_list': [[103402, 1000]],
        'idol_style': [1, 2],
        'idol_weight': [25, 25, 17, 17, 16]},
 1039: {'idol_active_skill_list': [[103901, 1400]],
        'idol_base_attribute': [[200, 1000], [180, 900], [180, 900], [220, 1100], [220, 1100]],
        'idol_passive_skill_list': [[103902, 1000]],
        'idol_style': [5],
        'idol_weight': [17, 17, 17, 23, 26]},
 1043: {'idol_active_skill_list': [[104301, 1400]],
        'idol_base_attribute': [[180, 900], [240, 1200], [180, 900], [180, 900], [220, 1100]],
        'idol_passive_skill_list': [[104302, 1000]],
        'idol_style': [2],
        'idol_weight': [17, 26, 17, 17, 23]},
 1044: {'idol_active_skill_list': [[104401, 1400]],
        'idol_base_attribute': [[180, 900], [220, 1100], [240, 1200], [180, 900], [180, 900]],
        'idol_passive_skill_list': [[104402, 1000]],
        'idol_style': [3],
        'idol_weight': [17, 23, 26, 17, 17]},
 1045: {'idol_active_skill_list': [[104501, 1400]],
        'idol_base_attribute': [[180, 900], [240, 1200], [180, 900], [180, 900], [220, 1100]],
        'idol_passive_skill_list': [[104502, 1000]],
        'idol_style': [2],
        'idol_weight': [17, 26, 17, 17, 23]},
 1046: {'idol_active_skill_list': [[104601, 1400]],
        'idol_base_attribute': [[220, 1100], [180, 900], [180, 900], [240, 1200], [180, 900]],
        'idol_passive_skill_list': [[104602, 1000]],
        'idol_style': [4],
        'idol_weight': [23, 17, 17, 26, 17]},
 1047: {'idol_active_skill_list': [[104701, 1400]],
        'idol_base_attribute': [[180, 900], [220, 1100], [220, 1100], [180, 900], [200, 1000]],
        'idol_passive_skill_list': [[104702, 1000]],
        'idol_style': [2, 3],
        'idol_weight': [16, 25, 25, 16, 18]},
 1049: {'idol_active_skill_list': [[104901, 1400]],
        'idol_base_attribute': [[200, 1000], [200, 1000], [220, 1100], [220, 1100], [160, 800]],
        'idol_passive_skill_list': [[104902, 1000]],
        'idol_style': [3, 4],
        'idol_weight': [17, 17, 25, 25, 16]},
 1053: {'idol_active_skill_list': [[105301, 1400]],
        'idol_base_attribute': [[240, 1200], [180, 900], [220, 1100], [180, 900], [180, 900]],
        'idol_passive_skill_list': [[105302, 1000]],
        'idol_style': [1],
        'idol_weight': [26, 17, 23, 17, 17]},
 1054: {'idol_active_skill_list': [[105401, 1400]],
        'idol_base_attribute': [[200, 1000], [220, 1100], [160, 800], [220, 1100], [200, 1000]],
        'idol_passive_skill_list': [[105402, 1000]],
        'idol_style': [2, 4],
        'idol_weight': [17, 25, 16, 25, 17]},
 1066: {'idol_active_skill_list': [[106601, 1400]],
        'idol_base_attribute': [[200, 1000], [180, 900], [180, 900], [220, 1100], [220, 1100]],
        'idol_passive_skill_list': [[106602, 1000]],
        'idol_style': [4, 5],
        'idol_weight': [18, 16, 16, 25, 25]},
 1070: {'idol_active_skill_list': [[107001, 1400]],
        'idol_base_attribute': [[180, 900], [200, 1000], [240, 1200], [180, 900], [200, 1000]],
        'idol_passive_skill_list': [[107002, 1000]],
        'idol_style': [1, 3],
        'idol_weight': [25, 18, 25, 16, 16]},
 1073: {'idol_active_skill_list': [[107301, 1400]],
        'idol_base_attribute': [[180, 900], [240, 1200], [180, 900], [180, 900], [220, 1100]],
        'idol_passive_skill_list': [[107302, 1000]],
        'idol_style': [2],
        'idol_weight': [17, 26, 17, 17, 23]},
 1076: {'idol_active_skill_list': [[107601, 1400]],
        'idol_base_attribute': [[180, 900], [220, 1100], [180, 900], [200, 1000], [220, 1100]],
        'idol_passive_skill_list': [[107602, 1000]],
        'idol_style': [2, 5],
        'idol_weight': [16, 25, 16, 18, 25]},
 1077: {'idol_active_skill_list': [[107701, 1400]],
        'idol_base_attribute': [[160, 800], [200, 1000], [220, 1100], [200, 1000], [220, 1100]],
        'idol_passive_skill_list': [[107702, 1000]],
        'idol_style': [3, 5],
        'idol_weight': [16, 17, 25, 17, 25]},
 1083: {'idol_active_skill_list': [[108301, 1400]],
        'idol_base_attribute': [[220, 1100], [220, 1100], [200, 1000], [160, 800], [200, 1000]],
        'idol_passive_skill_list': [[108302, 1000]],
        'idol_style': [1, 2],
        'idol_weight': [25, 25, 17, 16, 17]},
 1084: {'idol_active_skill_list': [[108401, 1400]],
        'idol_base_attribute': [[240, 1200], [180, 900], [180, 900], [200, 1000], [200, 1000]],
        'idol_passive_skill_list': [[108402, 1000]],
        'idol_style': [1],
        'idol_weight': [26, 17, 23, 17, 17]},
 1085: {'idol_active_skill_list': [[108501, 1400]],
        'idol_base_attribute': [[220, 1100], [180, 900], [180, 900], [240, 1200], [180, 900]],
        'idol_passive_skill_list': [[108502, 1000]],
        'idol_style': [4],
        'idol_weight': [23, 17, 17, 26, 17]},
 1089: {'idol_active_skill_list': [[108901, 1400]],
        'idol_base_attribute': [[220, 1100], [180, 900], [180, 900], [240, 1200], [180, 900]],
        'idol_passive_skill_list': [[108902, 1000]],
        'idol_style': [4],
        'idol_weight': [23, 17, 17, 26, 17]},
 1095: {'idol_active_skill_list': [[109501, 1400]],
        'idol_base_attribute': [[220, 1100], [200, 1000], [180, 900], [220, 1100], [180, 900]],
        'idol_passive_skill_list': [[109502, 1000]],
        'idol_style': [4],
        'idol_weight': [23, 17, 17, 26, 17]},
 1133: {'idol_active_skill_list': [[113301, 1400]],
        'idol_base_attribute': [[200, 1000], [180, 900], [180, 900], [220, 1100], [220, 1100]],
        'idol_passive_skill_list': [[113302, 1000]],
        'idol_style': [4, 5],
        'idol_weight': [18, 16, 16, 25, 25]},
 1137: {'idol_active_skill_list': [[113701, 1400]],
        'idol_base_attribute': [[180, 900], [180, 900], [180, 900], [220, 1100], [240, 1200]],
        'idol_passive_skill_list': [[113702, 1000]],
        'idol_style': [4, 5],
        'idol_weight': [17, 17, 17, 23, 26]},
 1138: {'idol_active_skill_list': [[113801, 1400]],
        'idol_base_attribute': [[180, 900], [220, 1100], [240, 1200], [180, 900], [180, 900]],
        'idol_passive_skill_list': [[113802, 1000]],
        'idol_style': [3],
        'idol_weight': [17, 23, 26, 17, 17]},
 1148: {'idol_active_skill_list': [[114801, 1400]],
        'idol_base_attribute': [[180, 900], [220, 1100], [220, 1100], [200, 1000], [180, 900]],
        'idol_passive_skill_list': [[114802, 1000]],
        'idol_style': [1, 2],
        'idol_weight': [25, 25, 17, 16, 17]},
 1156: {'idol_active_skill_list': [[115601, 1400]],
        'idol_base_attribute': [[180, 900], [240, 1200], [180, 900], [180, 900], [220, 1100]],
        'idol_passive_skill_list': [[115602, 1000]],
        'idol_style': [2],
        'idol_weight': [17, 26, 17, 17, 23]},
 1194: {'idol_active_skill_list': [[119401, 1400]],
        'idol_base_attribute': [[200, 1000], [180, 900], [180, 900], [220, 1100], [220, 1100]],
        'idol_passive_skill_list': [[119402, 1000]],
        'idol_style': [4, 5],
        'idol_weight': [18, 16, 16, 25, 25]},
 1197: {'idol_active_skill_list': [[119701, 1400]],
        'idol_base_attribute': [[220, 1100], [180, 900], [180, 900], [240, 1200], [180, 900]],
        'idol_passive_skill_list': [[119702, 1000]],
        'idol_style': [4],
        'idol_weight': [23, 17, 17, 26, 17]},
 1211: {'idol_active_skill_list': [[121101, 1400]],
        'idol_base_attribute': [[160, 800], [200, 1000], [220, 1100], [200, 1000], [220, 1100]],
        'idol_passive_skill_list': [[121102, 1000]],
        'idol_style': [3, 5],
        'idol_weight': [16, 17, 25, 17, 25]}}

# Frozen config slice: BackHomeHeroCfg 1084, IdolPveNpcCfg 903901 and
# IdolTraineeSkillEffectCfg. Attribute/current ownership come from replay.
def _effect(effect_id, axis, percent, duration, trigger):
    return {'id':effect_id,'effect_type':1,'unique':[axis,percent],'object':1,
            'condition':0,'con_param':'','round':duration,'trigger_time':trigger,
            'probability':100,'valid_probability':100}

PLAYER_EFFECT = _effect(10840201,1,20,6,0)
NPC_EFFECTS = [_effect(9039010202,5,10,5,0),_effect(9039010201,4,10,5,3)]
NPC_ATTRS = [220,220,220,240,240]
NPC_WEIGHTS = [20,15,15,25,25]
PLAYER_WEIGHTS = [26,17,23,17,17]
# Literal fixed-client configuration; generated by qa/resume-20261110/idol_pve_config_extract.py.
PVE_SKILLS = {101201: [10120101, 10120102],
 101202: [10120201, 10120202, 10120203],
 101301: [10130101, 10130102, 10130103, 10130104],
 101302: [10130201, 10130202],
 102001: [10200101, 10200102, 10200103],
 102002: [10200201, 10200202, 10200203],
 102101: [10210101, 10210102],
 102102: [10210201, 10210202, 10210203],
 102201: [10220101, 10220102, 10220103, 10220104, 10220105],
 102202: [10220201, 10220202, 10220203, 10220204],
 103401: [10340101, 10340102],
 103402: [10340201, 10340202, 10340203, 10340204],
 103901: [10390101, 10390102],
 103902: [10390201, 10390202, 10390203],
 104301: [10430101, 10430102],
 104302: [10430201, 10430202, 10430203],
 104401: [10440101, 10440102],
 104402: [10440201, 10440202],
 104501: [10450101, 10450102, 10450103, 10450104],
 104502: [10450201, 10450202, 10450203],
 104601: [10460101, 10460102, 10460103, 10460104],
 104602: [10460201, 10460202],
 104701: [10470101, 10470102],
 104702: [10470201, 10470202, 10470203],
 104901: [10490101, 10490102, 10490103],
 104902: [10490201, 10490202],
 105301: [10530101, 10530102],
 105302: [10530201, 10530202, 10530203],
 105401: [10540101, 10540102],
 105402: [10540201, 10540202],
 106601: [10660101, 10660102],
 106602: [10660201, 10660202, 10660203],
 107001: [10700101, 10700102, 10700103],
 107002: [10700201, 10700202],
 107301: [10730101, 10730102, 10730103, 10730104],
 107302: [10730201, 10730202, 10730203, 10730204],
 107601: [10760101, 10760102, 10760103, 10760104],
 107602: [10760201, 10760202, 10760203, 10760204],
 107701: [10770101, 10770102, 10770103],
 107702: [10770201, 10770202, 10770203],
 108301: [10830101, 10830102],
 108302: [10830201, 10830202, 10830203],
 108401: [10840101, 10840102],
 108402: [10840201],
 108501: [10850101, 10850102, 10850103, 10850104],
 108502: [10850201, 10850202],
 108901: [10890101, 10890102, 10890103, 10890104],
 108902: [10890201, 10890202],
 109501: [10950101, 10950102, 10950103, 10950104],
 109502: [10950201, 10950202, 10950203],
 113301: [11330101, 11330102, 11330103, 11330104, 11330105],
 113302: [11330201, 11330202],
 113701: [11370101, 11370102, 11370103],
 113702: [11370201, 11370202],
 113801: [11380101, 11380102, 11380103],
 113802: [11380201, 11380202, 11380203, 11380204],
 114801: [11480101, 11480102, 11480103],
 114802: [11480201],
 115601: [11560101, 11560102, 11560103],
 115602: [11560201, 11560202, 11560203],
 119401: [11940101, 11940102, 11940103],
 119402: [11940201, 11940202, 11940203],
 119701: [11970101, 11970102],
 119702: [11970201, 11970202],
 121101: [12110101, 12110102, 12110103],
 121102: [12110201, 12110202],
 90390102: [9039010201, 9039010202],
 90840101: [9084010101, 9084010102],
 91480101: [9148010101, 9148010102, 9148010103],
 91480102: [9148010201]}

PVE_EFFECTS = {10120101: {'con_param': '',
            'condition': 0,
            'effect_type': 3,
            'id': 10120101,
            'object': 1,
            'probability': 100,
            'round': 3,
            'trigger_time': 1,
            'unique': [5],
            'valid_probability': 100},
 10120102: {'con_param': '',
            'condition': 0,
            'effect_type': 7,
            'id': 10120102,
            'object': 1,
            'probability': 100,
            'round': 3,
            'trigger_time': 1,
            'unique': [20],
            'valid_probability': 100},
 10120201: {'con_param': '',
            'condition': 0,
            'effect_type': 3,
            'id': 10120201,
            'object': 1,
            'probability': 100,
            'round': -1,
            'trigger_time': 1,
            'unique': [10],
            'valid_probability': 60},
 10120202: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 10120202,
            'object': 1,
            'probability': 100,
            'round': -1,
            'trigger_time': 1,
            'unique': [2, 60],
            'valid_probability': 60},
 10120203: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 10120203,
            'object': 1,
            'probability': 100,
            'round': -1,
            'trigger_time': 1,
            'unique': [5, 60],
            'valid_probability': 60},
 10130101: {'con_param': '',
            'condition': 0,
            'effect_type': 7,
            'id': 10130101,
            'object': 1,
            'probability': 100,
            'round': 2,
            'trigger_time': 0,
            'unique': [25],
            'valid_probability': 100},
 10130102: {'con_param': '',
            'condition': 0,
            'effect_type': 7,
            'id': 10130102,
            'object': 1,
            'probability': 50,
            'round': 2,
            'trigger_time': 0,
            'unique': [20],
            'valid_probability': 100},
 10130103: {'con_param': '',
            'condition': 0,
            'effect_type': 7,
            'id': 10130103,
            'object': 1,
            'probability': 25,
            'round': 2,
            'trigger_time': 0,
            'unique': [20],
            'valid_probability': 100},
 10130104: {'con_param': '',
            'condition': 0,
            'effect_type': 7,
            'id': 10130104,
            'object': 1,
            'probability': 10,
            'round': 3,
            'trigger_time': 0,
            'unique': [25],
            'valid_probability': 100},
 10130201: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10130201,
            'object': 1,
            'probability': 100,
            'round': 3,
            'trigger_time': 3,
            'unique': [2, 25],
            'valid_probability': 100},
 10130202: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10130202,
            'object': 1,
            'probability': 100,
            'round': 3,
            'trigger_time': 3,
            'unique': [5, 25],
            'valid_probability': 100},
 10200101: {'con_param': '',
            'condition': 0,
            'effect_type': 3,
            'id': 10200101,
            'object': 2,
            'probability': 100,
            'round': 2,
            'trigger_time': 1,
            'unique': [-10],
            'valid_probability': 100},
 10200102: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10200102,
            'object': 2,
            'probability': 60,
            'round': 3,
            'trigger_time': 0,
            'unique': [2, -15],
            'valid_probability': 100},
 10200103: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10200103,
            'object': 2,
            'probability': 60,
            'round': 3,
            'trigger_time': 0,
            'unique': [3, -30],
            'valid_probability': 100},
 10200201: {'con_param': '',
            'condition': 0,
            'effect_type': 4,
            'id': 10200201,
            'object': 2,
            'probability': 100,
            'round': 6,
            'trigger_time': 0,
            'unique': [-50],
            'valid_probability': 100},
 10200202: {'con_param': '',
            'condition': 0,
            'effect_type': 6,
            'id': 10200202,
            'object': 2,
            'probability': 75,
            'round': 6,
            'trigger_time': 0,
            'unique': [-10],
            'valid_probability': 100},
 10200203: {'con_param': '',
            'condition': 0,
            'effect_type': 7,
            'id': 10200203,
            'object': 2,
            'probability': 75,
            'round': 6,
            'trigger_time': 0,
            'unique': [-10],
            'valid_probability': 100},
 10210101: {'con_param': '',
            'condition': 0,
            'effect_type': 4,
            'id': 10210101,
            'object': 2,
            'probability': 100,
            'round': 3,
            'trigger_time': 0,
            'unique': [100],
            'valid_probability': 100},
 10210102: {'con_param': '',
            'condition': 0,
            'effect_type': 6,
            'id': 10210102,
            'object': 2,
            'probability': 100,
            'round': 2,
            'trigger_time': 0,
            'unique': [-20],
            'valid_probability': 100},
 10210201: {'con_param': '',
            'condition': 0,
            'effect_type': 7,
            'id': 10210201,
            'object': 1,
            'probability': 100,
            'round': 6,
            'trigger_time': 0,
            'unique': [10],
            'valid_probability': 100},
 10210202: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10210202,
            'object': 1,
            'probability': 100,
            'round': 6,
            'trigger_time': 0,
            'unique': [1, 10],
            'valid_probability': 100},
 10210203: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10210203,
            'object': 1,
            'probability': 100,
            'round': 6,
            'trigger_time': 0,
            'unique': [3, 10],
            'valid_probability': 100},
 10220101: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 10220101,
            'object': 1,
            'probability': 100,
            'round': 1,
            'trigger_time': 0,
            'unique': [2, -80],
            'valid_probability': 100},
 10220102: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 10220102,
            'object': 1,
            'probability': 100,
            'round': 1,
            'trigger_time': 0,
            'unique': [3, -40],
            'valid_probability': 100},
 10220103: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 10220103,
            'object': 1,
            'probability': 100,
            'round': 1,
            'trigger_time': 0,
            'unique': [5, -80],
            'valid_probability': 100},
 10220104: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 10220104,
            'object': 1,
            'probability': 100,
            'round': 1,
            'trigger_time': 0,
            'unique': [1, 150],
            'valid_probability': 100},
 10220105: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 10220105,
            'object': 1,
            'probability': 100,
            'round': 1,
            'trigger_time': 0,
            'unique': [4, 150],
            'valid_probability': 100},
 10220201: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10220201,
            'object': 1,
            'probability': 100,
            'round': 3,
            'trigger_time': 3,
            'unique': [1, 30],
            'valid_probability': 100},
 10220202: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10220202,
            'object': 1,
            'probability': 100,
            'round': 3,
            'trigger_time': 3,
            'unique': [4, 30],
            'valid_probability': 100},
 10220203: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 10220203,
            'object': 1,
            'probability': 100,
            'round': 1,
            'trigger_time': 5,
            'unique': [1, 60],
            'valid_probability': 100},
 10220204: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 10220204,
            'object': 1,
            'probability': 100,
            'round': 1,
            'trigger_time': 5,
            'unique': [4, 60],
            'valid_probability': 100},
 10340101: {'con_param': '',
            'condition': 0,
            'effect_type': 8,
            'id': 10340101,
            'object': 1,
            'probability': 100,
            'round': 1,
            'trigger_time': 0,
            'unique': [1, 30],
            'valid_probability': 100},
 10340102: {'con_param': '',
            'condition': 0,
            'effect_type': 8,
            'id': 10340102,
            'object': 1,
            'probability': 100,
            'round': 1,
            'trigger_time': 0,
            'unique': [2, 30],
            'valid_probability': 100},
 10340201: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 10340201,
            'object': 1,
            'probability': 100,
            'round': -1,
            'trigger_time': 0,
            'unique': [1, 10],
            'valid_probability': 100},
 10340202: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 10340202,
            'object': 1,
            'probability': 100,
            'round': -1,
            'trigger_time': 0,
            'unique': [2, 10],
            'valid_probability': 100},
 10340203: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10340203,
            'object': 1,
            'probability': 100,
            'round': -1,
            'trigger_time': 0,
            'unique': [1, 20],
            'valid_probability': 60},
 10340204: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10340204,
            'object': 1,
            'probability': 100,
            'round': -1,
            'trigger_time': 0,
            'unique': [2, 20],
            'valid_probability': 60},
 10390101: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 10390101,
            'object': 1,
            'probability': 100,
            'round': 3,
            'trigger_time': 0,
            'unique': [4, 50],
            'valid_probability': 100},
 10390102: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 10390102,
            'object': 1,
            'probability': 100,
            'round': 3,
            'trigger_time': 0,
            'unique': [5, 50],
            'valid_probability': 100},
 10390201: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10390201,
            'object': 1,
            'probability': 100,
            'round': 4,
            'trigger_time': 2,
            'unique': [4, 20],
            'valid_probability': 100},
 10390202: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10390202,
            'object': 1,
            'probability': 100,
            'round': 4,
            'trigger_time': 0,
            'unique': [5, 20],
            'valid_probability': 100},
 10390203: {'con_param': '',
            'condition': 0,
            'effect_type': 3,
            'id': 10390203,
            'object': 1,
            'probability': 100,
            'round': 4,
            'trigger_time': 1,
            'unique': [10],
            'valid_probability': 100},
 10430101: {'con_param': '',
            'condition': 0,
            'effect_type': 6,
            'id': 10430101,
            'object': 2,
            'probability': 100,
            'round': 3,
            'trigger_time': 0,
            'unique': [-10],
            'valid_probability': 100},
 10430102: {'con_param': '',
            'condition': 0,
            'effect_type': 7,
            'id': 10430102,
            'object': 2,
            'probability': 100,
            'round': 3,
            'trigger_time': 0,
            'unique': [-10],
            'valid_probability': 100},
 10430201: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10430201,
            'object': 1,
            'probability': 100,
            'round': 2,
            'trigger_time': 0,
            'unique': [2, 20],
            'valid_probability': 60},
 10430202: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10430202,
            'object': 1,
            'probability': 100,
            'round': 2,
            'trigger_time': 0,
            'unique': [5, 20],
            'valid_probability': 60},
 10430203: {'con_param': '',
            'condition': 0,
            'effect_type': 3,
            'id': 10430203,
            'object': 1,
            'probability': 100,
            'round': 2,
            'trigger_time': 1,
            'unique': [25],
            'valid_probability': 100},
 10440101: {'con_param': '',
            'condition': 0,
            'effect_type': 6,
            'id': 10440101,
            'object': 1,
            'probability': 100,
            'round': 2,
            'trigger_time': 0,
            'unique': [15],
            'valid_probability': 100},
 10440102: {'con_param': '',
            'condition': 0,
            'effect_type': 7,
            'id': 10440102,
            'object': 1,
            'probability': 100,
            'round': 2,
            'trigger_time': 0,
            'unique': [15],
            'valid_probability': 100},
 10440201: {'con_param': '',
            'condition': 0,
            'effect_type': 3,
            'id': 10440201,
            'object': 1,
            'probability': 100,
            'round': 3,
            'trigger_time': 1,
            'unique': [25],
            'valid_probability': 100},
 10440202: {'con_param': '',
            'condition': 0,
            'effect_type': 4,
            'id': 10440202,
            'object': 1,
            'probability': 100,
            'round': 1,
            'trigger_time': 0,
            'unique': [15],
            'valid_probability': 60},
 10450101: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10450101,
            'object': 1,
            'probability': 60,
            'round': 3,
            'trigger_time': 0,
            'unique': [2, 30],
            'valid_probability': 100},
 10450102: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10450102,
            'object': 1,
            'probability': 60,
            'round': 3,
            'trigger_time': 0,
            'unique': [5, 30],
            'valid_probability': 100},
 10450103: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 10450103,
            'object': 1,
            'probability': 60,
            'round': 3,
            'trigger_time': 0,
            'unique': [2, 30],
            'valid_probability': 100},
 10450104: {'con_param': '',
            'condition': 0,
            'effect_type': 3,
            'id': 10450104,
            'object': 1,
            'probability': 60,
            'round': 3,
            'trigger_time': 1,
            'unique': [10],
            'valid_probability': 100},
 10450201: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10450201,
            'object': 1,
            'probability': 100,
            'round': 4,
            'trigger_time': 0,
            'unique': [2, 20],
            'valid_probability': 100},
 10450202: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10450202,
            'object': 1,
            'probability': 100,
            'round': 4,
            'trigger_time': 0,
            'unique': [5, 20],
            'valid_probability': 100},
 10450203: {'con_param': '',
            'condition': 0,
            'effect_type': 3,
            'id': 10450203,
            'object': 1,
            'probability': 100,
            'round': 3,
            'trigger_time': 1,
            'unique': [10],
            'valid_probability': 100},
 10460101: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10460101,
            'object': 1,
            'probability': 60,
            'round': 3,
            'trigger_time': 0,
            'unique': [1, 30],
            'valid_probability': 100},
 10460102: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10460102,
            'object': 1,
            'probability': 60,
            'round': 3,
            'trigger_time': 0,
            'unique': [4, 30],
            'valid_probability': 100},
 10460103: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 10460103,
            'object': 1,
            'probability': 60,
            'round': 3,
            'trigger_time': 0,
            'unique': [4, 30],
            'valid_probability': 100},
 10460104: {'con_param': '',
            'condition': 0,
            'effect_type': 6,
            'id': 10460104,
            'object': 1,
            'probability': 60,
            'round': 3,
            'trigger_time': 0,
            'unique': [10],
            'valid_probability': 100},
 10460201: {'con_param': '',
            'condition': 0,
            'effect_type': 3,
            'id': 10460201,
            'object': 1,
            'probability': 100,
            'round': 3,
            'trigger_time': 1,
            'unique': [10],
            'valid_probability': 100},
 10460202: {'con_param': '',
            'condition': 0,
            'effect_type': 4,
            'id': 10460202,
            'object': 2,
            'probability': 100,
            'round': 2,
            'trigger_time': 0,
            'unique': [-10],
            'valid_probability': 100},
 10470101: {'con_param': '',
            'condition': 0,
            'effect_type': 7,
            'id': 10470101,
            'object': 2,
            'probability': 60,
            'round': 3,
            'trigger_time': 0,
            'unique': [-20],
            'valid_probability': 100},
 10470102: {'con_param': '',
            'condition': 0,
            'effect_type': 4,
            'id': 10470102,
            'object': 2,
            'probability': 60,
            'round': 3,
            'trigger_time': 0,
            'unique': [-20],
            'valid_probability': 100},
 10470201: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10470201,
            'object': 1,
            'probability': 100,
            'round': 3,
            'trigger_time': 0,
            'unique': [2, 20],
            'valid_probability': 40},
 10470202: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10470202,
            'object': 1,
            'probability': 100,
            'round': 3,
            'trigger_time': 0,
            'unique': [3, 20],
            'valid_probability': 40},
 10470203: {'con_param': '',
            'condition': 0,
            'effect_type': 6,
            'id': 10470203,
            'object': 2,
            'probability': 100,
            'round': 4,
            'trigger_time': 0,
            'unique': [-30],
            'valid_probability': 80},
 10490101: {'con_param': '',
            'condition': 0,
            'effect_type': 4,
            'id': 10490101,
            'object': 2,
            'probability': 100,
            'round': 1,
            'trigger_time': 0,
            'unique': [-100],
            'valid_probability': 100},
 10490102: {'con_param': '',
            'condition': 0,
            'effect_type': 7,
            'id': 10490102,
            'object': 2,
            'probability': 100,
            'round': 1,
            'trigger_time': 0,
            'unique': [-20],
            'valid_probability': 100},
 10490103: {'con_param': '',
            'condition': 0,
            'effect_type': 7,
            'id': 10490103,
            'object': 2,
            'probability': 20,
            'round': 1,
            'trigger_time': 0,
            'unique': [-80],
            'valid_probability': 100},
 10490201: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10490201,
            'object': 1,
            'probability': 100,
            'round': 6,
            'trigger_time': 0,
            'unique': [3, 20],
            'valid_probability': 100},
 10490202: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10490202,
            'object': 1,
            'probability': 100,
            'round': 6,
            'trigger_time': 0,
            'unique': [4, 20],
            'valid_probability': 100},
 10530101: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 10530101,
            'object': 1,
            'probability': 100,
            'round': 1,
            'trigger_time': 0,
            'unique': [1, 85],
            'valid_probability': 100},
 10530102: {'con_param': '',
            'condition': 0,
            'effect_type': 7,
            'id': 10530102,
            'object': 1,
            'probability': 100,
            'round': 1,
            'trigger_time': 0,
            'unique': [40],
            'valid_probability': 100},
 10530201: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10530201,
            'object': 1,
            'probability': 100,
            'round': 2,
            'trigger_time': 0,
            'unique': [1, 80],
            'valid_probability': 50},
 10530202: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10530202,
            'object': 1,
            'probability': 100,
            'round': 2,
            'trigger_time': 0,
            'unique': [3, 80],
            'valid_probability': 50},
 10530203: {'con_param': '',
            'condition': 0,
            'effect_type': 3,
            'id': 10530203,
            'object': 1,
            'probability': 100,
            'round': 6,
            'trigger_time': 2,
            'unique': [10],
            'valid_probability': 100},
 10540101: {'con_param': '',
            'condition': 0,
            'effect_type': 7,
            'id': 10540101,
            'object': 2,
            'probability': 22,
            'round': 2,
            'trigger_time': 2,
            'unique': [-22],
            'valid_probability': 100},
 10540102: {'con_param': '',
            'condition': 0,
            'effect_type': 7,
            'id': 10540102,
            'object': 1,
            'probability': 44,
            'round': 4,
            'trigger_time': 4,
            'unique': [44],
            'valid_probability': 100},
 10540201: {'con_param': '',
            'condition': 0,
            'effect_type': 3,
            'id': 10540201,
            'object': 1,
            'probability': 100,
            'round': -1,
            'trigger_time': 2,
            'unique': [22],
            'valid_probability': 100},
 10540202: {'con_param': '',
            'condition': 0,
            'effect_type': 6,
            'id': 10540202,
            'object': 1,
            'probability': 66,
            'round': 4,
            'trigger_time': 4,
            'unique': [44],
            'valid_probability': 100},
 10660101: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10660101,
            'object': 1,
            'probability': 100,
            'round': 3,
            'trigger_time': 0,
            'unique': [4, 25],
            'valid_probability': 100},
 10660102: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10660102,
            'object': 1,
            'probability': 100,
            'round': 3,
            'trigger_time': 0,
            'unique': [5, 25],
            'valid_probability': 100},
 10660201: {'con_param': '',
            'condition': 0,
            'effect_type': 6,
            'id': 10660201,
            'object': 1,
            'probability': 100,
            'round': 4,
            'trigger_time': 2,
            'unique': [10],
            'valid_probability': 100},
 10660202: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 10660202,
            'object': 1,
            'probability': 60,
            'round': 3,
            'trigger_time': 0,
            'unique': [4, 30],
            'valid_probability': 100},
 10660203: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 10660203,
            'object': 1,
            'probability': 60,
            'round': 3,
            'trigger_time': 3,
            'unique': [5, 30],
            'valid_probability': 100},
 10700101: {'con_param': '',
            'condition': 0,
            'effect_type': 3,
            'id': 10700101,
            'object': 1,
            'probability': 100,
            'round': 2,
            'trigger_time': 1,
            'unique': [10],
            'valid_probability': 100},
 10700102: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10700102,
            'object': 1,
            'probability': 100,
            'round': 1,
            'trigger_time': 0,
            'unique': [3, 50],
            'valid_probability': 100},
 10700103: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 10700103,
            'object': 1,
            'probability': 100,
            'round': 1,
            'trigger_time': 0,
            'unique': [3, 150],
            'valid_probability': 100},
 10700201: {'con_param': '',
            'condition': 0,
            'effect_type': 4,
            'id': 10700201,
            'object': 2,
            'probability': 30,
            'round': 6,
            'trigger_time': 0,
            'unique': [-100],
            'valid_probability': 100},
 10700202: {'con_param': '',
            'condition': 0,
            'effect_type': 7,
            'id': 10700202,
            'object': 2,
            'probability': 20,
            'round': 6,
            'trigger_time': 0,
            'unique': [-10],
            'valid_probability': 100},
 10730101: {'con_param': '',
            'condition': 0,
            'effect_type': 8,
            'id': 10730101,
            'object': 1,
            'probability': 100,
            'round': 1,
            'trigger_time': 0,
            'unique': [2, 15],
            'valid_probability': 100},
 10730102: {'con_param': '',
            'condition': 0,
            'effect_type': 8,
            'id': 10730102,
            'object': 1,
            'probability': 100,
            'round': 1,
            'trigger_time': 0,
            'unique': [5, 10],
            'valid_probability': 100},
 10730103: {'con_param': '',
            'condition': 0,
            'effect_type': 7,
            'id': 10730103,
            'object': 2,
            'probability': 50,
            'round': 1,
            'trigger_time': 0,
            'unique': [-30],
            'valid_probability': 100},
 10730104: {'con_param': '',
            'condition': 0,
            'effect_type': 6,
            'id': 10730104,
            'object': 2,
            'probability': 50,
            'round': 1,
            'trigger_time': 0,
            'unique': [-20],
            'valid_probability': 100},
 10730201: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10730201,
            'object': 1,
            'probability': 100,
            'round': -1,
            'trigger_time': 0,
            'unique': [2, 15],
            'valid_probability': 100},
 10730202: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10730202,
            'object': 1,
            'probability': 100,
            'round': -1,
            'trigger_time': 0,
            'unique': [5, 10],
            'valid_probability': 100},
 10730203: {'con_param': '',
            'condition': 3,
            'effect_type': 2,
            'id': 10730203,
            'object': 1,
            'probability': 100,
            'round': -1,
            'trigger_time': 0,
            'unique': [2, 15],
            'valid_probability': 100},
 10730204: {'con_param': '',
            'condition': 3,
            'effect_type': 2,
            'id': 10730204,
            'object': 1,
            'probability': 100,
            'round': -1,
            'trigger_time': 0,
            'unique': [5, 10],
            'valid_probability': 100},
 10760101: {'con_param': '',
            'condition': 0,
            'effect_type': 3,
            'id': 10760101,
            'object': 1,
            'probability': 100,
            'round': 3,
            'trigger_time': 1,
            'unique': [15],
            'valid_probability': 100},
 10760102: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10760102,
            'object': 2,
            'probability': 70,
            'round': 3,
            'trigger_time': 0,
            'unique': [2, -35],
            'valid_probability': 100},
 10760103: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10760103,
            'object': 2,
            'probability': 70,
            'round': 3,
            'trigger_time': 0,
            'unique': [4, -25],
            'valid_probability': 100},
 10760104: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10760104,
            'object': 2,
            'probability': 70,
            'round': 3,
            'trigger_time': 0,
            'unique': [5, -35],
            'valid_probability': 100},
 10760201: {'con_param': '',
            'condition': 0,
            'effect_type': 4,
            'id': 10760201,
            'object': 1,
            'probability': 100,
            'round': 6,
            'trigger_time': 0,
            'unique': [50],
            'valid_probability': 100},
 10760202: {'con_param': '',
            'condition': 0,
            'effect_type': 4,
            'id': 10760202,
            'object': 1,
            'probability': 75,
            'round': 6,
            'trigger_time': 0,
            'unique': [25],
            'valid_probability': 100},
 10760203: {'con_param': '',
            'condition': 0,
            'effect_type': 4,
            'id': 10760203,
            'object': 1,
            'probability': 50,
            'round': 6,
            'trigger_time': 0,
            'unique': [25],
            'valid_probability': 100},
 10760204: {'con_param': '',
            'condition': 0,
            'effect_type': 4,
            'id': 10760204,
            'object': 1,
            'probability': 25,
            'round': 6,
            'trigger_time': 0,
            'unique': [50],
            'valid_probability': 100},
 10770101: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 10770101,
            'object': 1,
            'probability': 100,
            'round': 2,
            'trigger_time': 0,
            'unique': [3, 20],
            'valid_probability': 100},
 10770102: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 10770102,
            'object': 1,
            'probability': 100,
            'round': 2,
            'trigger_time': 0,
            'unique': [5, 20],
            'valid_probability': 100},
 10770103: {'con_param': '',
            'condition': 0,
            'effect_type': 6,
            'id': 10770103,
            'object': 1,
            'probability': 100,
            'round': 4,
            'trigger_time': 0,
            'unique': [10],
            'valid_probability': 100},
 10770201: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10770201,
            'object': 1,
            'probability': 100,
            'round': 2,
            'trigger_time': 0,
            'unique': [3, 20],
            'valid_probability': 100},
 10770202: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10770202,
            'object': 1,
            'probability': 100,
            'round': 2,
            'trigger_time': 0,
            'unique': [5, 20],
            'valid_probability': 100},
 10770203: {'con_param': '',
            'condition': 0,
            'effect_type': 7,
            'id': 10770203,
            'object': 1,
            'probability': 100,
            'round': 4,
            'trigger_time': 0,
            'unique': [10],
            'valid_probability': 100},
 10830101: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 10830101,
            'object': 1,
            'probability': 60,
            'round': 4,
            'trigger_time': 0,
            'unique': [1, 80],
            'valid_probability': 100},
 10830102: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 10830102,
            'object': 1,
            'probability': 60,
            'round': 4,
            'trigger_time': 0,
            'unique': [2, 80],
            'valid_probability': 100},
 10830201: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10830201,
            'object': 1,
            'probability': 100,
            'round': 4,
            'trigger_time': 0,
            'unique': [1, 25],
            'valid_probability': 40},
 10830202: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10830202,
            'object': 1,
            'probability': 100,
            'round': 4,
            'trigger_time': 0,
            'unique': [2, 25],
            'valid_probability': 40},
 10830203: {'con_param': '',
            'condition': 0,
            'effect_type': 3,
            'id': 10830203,
            'object': 1,
            'probability': 100,
            'round': 2,
            'trigger_time': 1,
            'unique': [60],
            'valid_probability': 40},
 10840101: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10840101,
            'object': 1,
            'probability': 100,
            'round': 2,
            'trigger_time': 0,
            'unique': [1, 30],
            'valid_probability': 100},
 10840102: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 10840102,
            'object': 1,
            'probability': 100,
            'round': 3,
            'trigger_time': 0,
            'unique': [1, 50],
            'valid_probability': 100},
 10840201: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10840201,
            'object': 1,
            'probability': 100,
            'round': 6,
            'trigger_time': 0,
            'unique': [1, 20],
            'valid_probability': 100},
 10850101: {'con_param': '',
            'condition': 0,
            'effect_type': 3,
            'id': 10850101,
            'object': 1,
            'probability': 100,
            'round': 2,
            'trigger_time': 1,
            'unique': [5],
            'valid_probability': 100},
 10850102: {'con_param': '',
            'condition': 0,
            'effect_type': 6,
            'id': 10850102,
            'object': 1,
            'probability': 60,
            'round': 2,
            'trigger_time': 0,
            'unique': [10],
            'valid_probability': 100},
 10850103: {'con_param': '',
            'condition': 0,
            'effect_type': 7,
            'id': 10850103,
            'object': 1,
            'probability': 60,
            'round': 2,
            'trigger_time': 0,
            'unique': [20],
            'valid_probability': 100},
 10850104: {'con_param': '',
            'condition': 0,
            'effect_type': 8,
            'id': 10850104,
            'object': 1,
            'probability': 100,
            'round': 1,
            'trigger_time': 0,
            'unique': [4, 20],
            'valid_probability': 100},
 10850201: {'con_param': '',
            'condition': 0,
            'effect_type': 3,
            'id': 10850201,
            'object': 1,
            'probability': 100,
            'round': -1,
            'trigger_time': 0,
            'unique': [5],
            'valid_probability': 60},
 10850202: {'con_param': '',
            'condition': 0,
            'effect_type': 6,
            'id': 10850202,
            'object': 1,
            'probability': 100,
            'round': -1,
            'trigger_time': 0,
            'unique': [10],
            'valid_probability': 60},
 10890101: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 10890101,
            'object': 1,
            'probability': 100,
            'round': 3,
            'trigger_time': 0,
            'unique': [1, 20],
            'valid_probability': 100},
 10890102: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 10890102,
            'object': 1,
            'probability': 100,
            'round': 3,
            'trigger_time': 0,
            'unique': [4, 30],
            'valid_probability': 100},
 10890103: {'con_param': [1],
            'condition': 5,
            'effect_type': 8,
            'id': 10890103,
            'object': 1,
            'probability': 100,
            'round': 1,
            'trigger_time': 0,
            'unique': [1, 40],
            'valid_probability': 100},
 10890104: {'con_param': [4],
            'condition': 5,
            'effect_type': 8,
            'id': 10890104,
            'object': 1,
            'probability': 100,
            'round': 1,
            'trigger_time': 0,
            'unique': [4, 60],
            'valid_probability': 100},
 10890201: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10890201,
            'object': 1,
            'probability': 100,
            'round': 8,
            'trigger_time': 0,
            'unique': [1, 20],
            'valid_probability': 60},
 10890202: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 10890202,
            'object': 1,
            'probability': 100,
            'round': 8,
            'trigger_time': 0,
            'unique': [4, 30],
            'valid_probability': 65},
 10950101: {'con_param': '',
            'condition': 0,
            'effect_type': 6,
            'id': 10950101,
            'object': 1,
            'probability': 100,
            'round': 2,
            'trigger_time': 0,
            'unique': [10],
            'valid_probability': 100},
 10950102: {'con_param': '',
            'condition': 0,
            'effect_type': 6,
            'id': 10950102,
            'object': 1,
            'probability': 50,
            'round': 2,
            'trigger_time': 0,
            'unique': [10],
            'valid_probability': 100},
 10950103: {'con_param': '',
            'condition': 0,
            'effect_type': 6,
            'id': 10950103,
            'object': 1,
            'probability': 25,
            'round': 2,
            'trigger_time': 0,
            'unique': [10],
            'valid_probability': 100},
 10950104: {'con_param': '',
            'condition': 0,
            'effect_type': 6,
            'id': 10950104,
            'object': 1,
            'probability': 10,
            'round': 3,
            'trigger_time': 0,
            'unique': [20],
            'valid_probability': 100},
 10950201: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 10950201,
            'object': 1,
            'probability': 100,
            'round': 3,
            'trigger_time': 0,
            'unique': [1, 50],
            'valid_probability': 100},
 10950202: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 10950202,
            'object': 1,
            'probability': 100,
            'round': 3,
            'trigger_time': 3,
            'unique': [4, 50],
            'valid_probability': 100},
 10950203: {'con_param': '',
            'condition': 0,
            'effect_type': 3,
            'id': 10950203,
            'object': 1,
            'probability': 100,
            'round': 5,
            'trigger_time': 1,
            'unique': [10],
            'valid_probability': 100},
 11330101: {'con_param': '',
            'condition': 0,
            'effect_type': 3,
            'id': 11330101,
            'object': 1,
            'probability': 100,
            'round': 2,
            'trigger_time': 1,
            'unique': [10],
            'valid_probability': 100},
 11330102: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 11330102,
            'object': 1,
            'probability': 100,
            'round': 1,
            'trigger_time': 0,
            'unique': [4, 20],
            'valid_probability': 100},
 11330103: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 11330103,
            'object': 1,
            'probability': 100,
            'round': 1,
            'trigger_time': 0,
            'unique': [5, 20],
            'valid_probability': 100},
 11330104: {'con_param': [2],
            'condition': 4,
            'effect_type': 7,
            'id': 11330104,
            'object': 1,
            'probability': 100,
            'round': 1,
            'trigger_time': 0,
            'unique': [40],
            'valid_probability': 100},
 11330105: {'con_param': [3],
            'condition': 4,
            'effect_type': 6,
            'id': 11330105,
            'object': 1,
            'probability': 100,
            'round': 1,
            'trigger_time': 0,
            'unique': [60],
            'valid_probability': 100},
 11330201: {'con_param': [4],
            'condition': 5,
            'effect_type': 2,
            'id': 11330201,
            'object': 1,
            'probability': 100,
            'round': -1,
            'trigger_time': 0,
            'unique': [4, 25],
            'valid_probability': 100},
 11330202: {'con_param': [5],
            'condition': 5,
            'effect_type': 2,
            'id': 11330202,
            'object': 1,
            'probability': 100,
            'round': -1,
            'trigger_time': 0,
            'unique': [5, 25],
            'valid_probability': 100},
 11370101: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 11370101,
            'object': 1,
            'probability': 100,
            'round': 2,
            'trigger_time': 0,
            'unique': [4, 50],
            'valid_probability': 30},
 11370102: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 11370102,
            'object': 1,
            'probability': 100,
            'round': 2,
            'trigger_time': 0,
            'unique': [5, 50],
            'valid_probability': 30},
 11370103: {'con_param': '',
            'condition': 0,
            'effect_type': 7,
            'id': 11370103,
            'object': 1,
            'probability': 100,
            'round': 1,
            'trigger_time': 0,
            'unique': [100],
            'valid_probability': 30},
 11370201: {'con_param': '',
            'condition': 0,
            'effect_type': 6,
            'id': 11370201,
            'object': 1,
            'probability': 100,
            'round': 2,
            'trigger_time': 0,
            'unique': [50],
            'valid_probability': 40},
 11370202: {'con_param': '',
            'condition': 0,
            'effect_type': 3,
            'id': 11370202,
            'object': 1,
            'probability': 100,
            'round': -1,
            'trigger_time': 2,
            'unique': [20],
            'valid_probability': 100},
 11380101: {'con_param': '',
            'condition': 0,
            'effect_type': 3,
            'id': 11380101,
            'object': 1,
            'probability': 100,
            'round': 2,
            'trigger_time': 1,
            'unique': [5],
            'valid_probability': 100},
 11380102: {'con_param': '',
            'condition': 0,
            'effect_type': 6,
            'id': 11380102,
            'object': 1,
            'probability': 100,
            'round': 2,
            'trigger_time': 0,
            'unique': [10],
            'valid_probability': 100},
 11380103: {'con_param': '',
            'condition': 0,
            'effect_type': 7,
            'id': 11380103,
            'object': 1,
            'probability': 100,
            'round': 2,
            'trigger_time': 0,
            'unique': [15],
            'valid_probability': 100},
 11380201: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 11380201,
            'object': 1,
            'probability': 100,
            'round': -1,
            'trigger_time': 0,
            'unique': [2, 5],
            'valid_probability': 100},
 11380202: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 11380202,
            'object': 1,
            'probability': 100,
            'round': -1,
            'trigger_time': 0,
            'unique': [3, 10],
            'valid_probability': 100},
 11380203: {'con_param': '',
            'condition': 3,
            'effect_type': 2,
            'id': 11380203,
            'object': 1,
            'probability': 100,
            'round': -1,
            'trigger_time': 0,
            'unique': [2, 10],
            'valid_probability': 100},
 11380204: {'con_param': '',
            'condition': 3,
            'effect_type': 2,
            'id': 11380204,
            'object': 1,
            'probability': 100,
            'round': -1,
            'trigger_time': 0,
            'unique': [3, 15],
            'valid_probability': 100},
 11480101: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 11480101,
            'object': 1,
            'probability': 50,
            'round': 3,
            'trigger_time': 0,
            'unique': [2, 50],
            'valid_probability': 100},
 11480102: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 11480102,
            'object': 1,
            'probability': 50,
            'round': 3,
            'trigger_time': 0,
            'unique': [3, 50],
            'valid_probability': 100},
 11480103: {'con_param': '',
            'condition': 0,
            'effect_type': 3,
            'id': 11480103,
            'object': 2,
            'probability': 100,
            'round': 3,
            'trigger_time': 0,
            'unique': [-10],
            'valid_probability': 100},
 11480201: {'con_param': '',
            'condition': 0,
            'effect_type': 6,
            'id': 11480201,
            'object': 2,
            'probability': 50,
            'round': 6,
            'trigger_time': 0,
            'unique': [-20],
            'valid_probability': 100},
 11560101: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 11560101,
            'object': 1,
            'probability': 100,
            'round': 2,
            'trigger_time': 1,
            'unique': [2, 15],
            'valid_probability': 100},
 11560102: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 11560102,
            'object': 1,
            'probability': 100,
            'round': 2,
            'trigger_time': 0,
            'unique': [5, 10],
            'valid_probability': 100},
 11560103: {'con_param': '',
            'condition': 0,
            'effect_type': 6,
            'id': 11560103,
            'object': 1,
            'probability': 100,
            'round': 2,
            'trigger_time': 0,
            'unique': [10],
            'valid_probability': 100},
 11560201: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 11560201,
            'object': 1,
            'probability': 100,
            'round': 6,
            'trigger_time': 0,
            'unique': [2, 15],
            'valid_probability': 100},
 11560202: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 11560202,
            'object': 1,
            'probability': 100,
            'round': 6,
            'trigger_time': 0,
            'unique': [5, 10],
            'valid_probability': 100},
 11560203: {'con_param': '',
            'condition': 0,
            'effect_type': 7,
            'id': 11560203,
            'object': 1,
            'probability': 100,
            'round': 6,
            'trigger_time': 0,
            'unique': [10],
            'valid_probability': 100},
 11940101: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 11940101,
            'object': 1,
            'probability': 100,
            'round': 4,
            'trigger_time': 0,
            'unique': [4, 40],
            'valid_probability': 50},
 11940102: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 11940102,
            'object': 1,
            'probability': 100,
            'round': 4,
            'trigger_time': 0,
            'unique': [5, 40],
            'valid_probability': 50},
 11940103: {'con_param': '',
            'condition': 0,
            'effect_type': 6,
            'id': 11940103,
            'object': 1,
            'probability': 100,
            'round': 4,
            'trigger_time': 1,
            'unique': [10],
            'valid_probability': 100},
 11940201: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 11940201,
            'object': 1,
            'probability': 100,
            'round': 2,
            'trigger_time': 0,
            'unique': [1, 60],
            'valid_probability': 20},
 11940202: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 11940202,
            'object': 1,
            'probability': 100,
            'round': 2,
            'trigger_time': 0,
            'unique': [4, 60],
            'valid_probability': 20},
 11940203: {'con_param': '',
            'condition': 0,
            'effect_type': 3,
            'id': 11940203,
            'object': 1,
            'probability': 100,
            'round': 4,
            'trigger_time': 0,
            'unique': [20],
            'valid_probability': 40},
 11970101: {'con_param': '',
            'condition': 0,
            'effect_type': 3,
            'id': 11970101,
            'object': 1,
            'probability': 100,
            'round': 1,
            'trigger_time': 1,
            'unique': [-30],
            'valid_probability': 100},
 11970102: {'con_param': '',
            'condition': 0,
            'effect_type': 7,
            'id': 11970102,
            'object': 1,
            'probability': 100,
            'round': 2,
            'trigger_time': 0,
            'unique': [45],
            'valid_probability': 100},
 11970201: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 11970201,
            'object': 1,
            'probability': 100,
            'round': 6,
            'trigger_time': 0,
            'unique': [1, 20],
            'valid_probability': 100},
 11970202: {'con_param': '',
            'condition': 0,
            'effect_type': 2,
            'id': 11970202,
            'object': 1,
            'probability': 100,
            'round': 6,
            'trigger_time': 0,
            'unique': [4, 30],
            'valid_probability': 100},
 12110101: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 12110101,
            'object': 1,
            'probability': 60,
            'round': 2,
            'trigger_time': 0,
            'unique': [3, 10],
            'valid_probability': 100},
 12110102: {'con_param': '',
            'condition': 0,
            'effect_type': 1,
            'id': 12110102,
            'object': 1,
            'probability': 60,
            'round': 2,
            'trigger_time': 0,
            'unique': [5, 10],
            'valid_probability': 100},
 12110103: {'con_param': '',
            'condition': 0,
            'effect_type': 6,
            'id': 12110103,
            'object': 2,
            'probability': 60,
            'round': 2,
            'trigger_time': 0,
            'unique': [-20],
            'valid_probability': 100},
 12110201: {'con_param': '',
            'condition': 0,
            'effect_type': 6,
            'id': 12110201,
            'object': 1,
            'probability': 100,
            'round': -1,
            'trigger_time': 0,
            'unique': [10],
            'valid_probability': 60},
 12110202: {'con_param': '',
            'condition': 0,
            'effect_type': 7,
            'id': 12110202,
            'object': 1,
            'probability': 100,
            'round': -1,
            'trigger_time': 0,
            'unique': [10],
            'valid_probability': 60},
 9039010201: {'con_param': '',
              'condition': 0,
              'effect_type': 1,
              'id': 9039010201.0,
              'object': 1,
              'probability': 100,
              'round': 5,
              'trigger_time': 3,
              'unique': [4, 10],
              'valid_probability': 100},
 9039010202: {'con_param': '',
              'condition': 0,
              'effect_type': 1,
              'id': 9039010202.0,
              'object': 1,
              'probability': 100,
              'round': 5,
              'trigger_time': 0,
              'unique': [5, 10],
              'valid_probability': 100},
 9084010101: {'con_param': '',
              'condition': 0,
              'effect_type': 1,
              'id': 9084010101.0,
              'object': 1,
              'probability': 100,
              'round': 2,
              'trigger_time': 0,
              'unique': [1, 15],
              'valid_probability': 100},
 9084010102: {'con_param': '',
              'condition': 0,
              'effect_type': 2,
              'id': 9084010102.0,
              'object': 1,
              'probability': 100,
              'round': 3,
              'trigger_time': 0,
              'unique': [1, 25],
              'valid_probability': 100},
 9148010101: {'con_param': '',
              'condition': 0,
              'effect_type': 1,
              'id': 9148010101.0,
              'object': 1,
              'probability': 50,
              'round': 3,
              'trigger_time': 0,
              'unique': [2, 25],
              'valid_probability': 100},
 9148010102: {'con_param': '',
              'condition': 0,
              'effect_type': 1,
              'id': 9148010102.0,
              'object': 1,
              'probability': 50,
              'round': 3,
              'trigger_time': 0,
              'unique': [3, 25],
              'valid_probability': 100},
 9148010103: {'con_param': '',
              'condition': 0,
              'effect_type': 3,
              'id': 9148010103.0,
              'object': 2,
              'probability': 100,
              'round': 3,
              'trigger_time': 0,
              'unique': [-5],
              'valid_probability': 100},
 9148010201: {'con_param': '',
              'condition': 0,
              'effect_type': 6,
              'id': 9148010201.0,
              'object': 2,
              'probability': 50,
              'round': 6,
              'trigger_time': 0,
              'unique': [-10],
              'valid_probability': 100}}

PVE_NPCS = {903901: {'attribute': [220, 220, 220, 240, 240],
          'idol_active_skill_list': {},
          'idol_passive_skill_list': [90390102],
          'idol_weight': [20, 15, 15, 25, 25]},
 908401: {'attribute': [270, 230, 230, 230, 230],
          'idol_active_skill_list': [90840101],
          'idol_passive_skill_list': {},
          'idol_weight': [28, 18, 18, 18, 18]},
 914801: {'attribute': [250, 260, 260, 250, 250],
          'idol_active_skill_list': [91480101],
          'idol_passive_skill_list': [91480102],
          'idol_weight': [15, 25, 25, 20, 15]}}

PVE_STAGES = {101: {'bgm': 1002, 'npc_id': 903901, 'taskIDList': [10101, 10102, 10103]},
 102: {'bgm': 1004, 'npc_id': 908401, 'taskIDList': [10201, 10202, 10203]},
 103: {'bgm': 1003, 'npc_id': 914801, 'taskIDList': [10301, 10302, 10303]}}


RULES_DOCUMENT = {'version':1, 'scope':'stage101 hero1084; unsupported active skills reject',
                  'training_policy': 'fixed BackHomeHeroCfg usable forms, one request costs 20 fatigue, random integer 9..11 or 18..22 based on pre-cost 40 threshold, stored gain and old state; no random replay',
                  'training_day': '05:00 HKT, room count only BackHomeCfg type3; thresholds 0/3/4/5/6 ->6/7/8/9/10; daily camp chooses two distinct configured races and adds 20%, saved once',
                  'fresh_policy': 'only currently owned usable forms at configured base attributes, zero train count, empty positions, 101/102/103 zero clear; APC default PVP stage10013 with local refresh seven days after creation',
                  'training_hero_config': IDOL_HERO_CONFIG,
                  'score_rules_sha256':score.RULES_SHA256,
                  'source_sha256':{
                    'bundle':'d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019',
                    'schema':'917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0',
                    'stage':'7b671deab0ea55883a0835a8483b40afcfd67cf4f08b2c0fce409e55b6e3c460',
                    'music':'b72ee6cb80578529a0342bdef20f45b27daa8504924d1d23bc24a1631b658868',
                    'npc':'3297d1ae40f01a59b0c960af83877a9ba7acbb419e309bc594fe5e786df71244',
                    'hero':'dee22f9003e0495f18ee3289fe778c917e882d27b06be032826f642efca813a2',
                    'skill':'3545947e928ee8fac0aa110997aaab0998d5a142b86c2a65fca6fb899ba770bd',
                    'effect':'7ed2595306bae587ca072d734ebf949900a2cbf80326e5d30d663fdad44a6e4c',
                    'settings':'42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81',
                    'chapter':'3648194d1d0b0e91cfa7454410795b9afa0e229a73a2320de4393e667984ce02',
                    'assignment':'732fa4fca90d5422097eac5f947f103dc4c892741d61d869c9dbc6307c097612',
                    'result_ui':'825dda8bcebac02592c6a800040174521b319e747fb30b905fc234cb2c90e6aa',
                    'skill_ui':'b2517e137737b60b82eddd7ca9af3091b17cbca215804f7fb9038c9cee7d6031',
                    'train_ui':'32bc9a5856cd5003a8b43e3195f467485d3af8afc522525ccee8c756c35a1ae6',
                    'action':'3dc9afdde7e2bb920e3cd2ce93cff89fa1a160c359a12470cbe59954f9ddca72',
                    'battle_ui':'60741c8e3d5e1a5234f4ed9c4be627bcf828ff4434dc37f066982e0eb78e537f'},
                  'camp_positions': '58174 replaces personal 58169.hero_pos_list. Five slots from GameSetting.dorm_idol_room_max_place, distinct owned usable forms and archives; exclude active canteen jobs and dispatches.',
                  'stage':101,'npc':903901,'rounds':9,'coefficient':20,
                  'player_thresholds':[1000,1400],'player_weights':PLAYER_WEIGHTS,
                  'npc_weights':NPC_WEIGHTS,'npc_attributes':NPC_ATTRS,
                  'player_effect':PLAYER_EFFECT,'npc_effects':NPC_EFFECTS,
                  'selection':'sha256 counter weighted local policy',
                  'snapshot':'freeze validated server-owned 58169 attributes and one local seed per pending battle',
                  'identity':'58169 actor 1084 joins unique 58001 archives_id 1084; home form and actor are independently owned and unlocked',
                  'archive_forms_1084':list(ARCHIVE_HERO_IDS[1084]),
                  'archive_source_sha256':dict(ARCHIVE_SOURCE_SHA256),
                  'identity_capture_sha256':'6f212ced80c6470eeb544ec959af23275c801234aff94d2744953aa04246d4d4',
                  'skin':'current using_skin=0 only; default attacker skin 1084',
                  'settlement':'sum comparison local win 1 loss 2; ties reject',
                  'progress':'best score and clear on win; task progress for existing threshold rows, no rewards',
                  'task_thresholds':{'10101':3400,'10102':3700,'10103':4500},
                  'allowed_finish_event':{'give_flower_times':0,'light_fireworks_times':0,'reinforce_times':[0,1]},
                  'pve_v2_local_policy': 'stages 101-103, configured usable forms; unlocked active skill independent 30 percent per round; passive effect activation probability and per-window-round valid probability separately; type3 adjusts next round chance by percentage points; ties are internal tie and wire non-win 2; rolls and complete rounds are fixed in prepare fact',
                  'pve_v2_timing': 'passive effects activate at round1; active effects activate on a successful round; trigger_time offsets activation and round=-1 lasts to end; conditions 3/4 require current active and 4 also its occurrence number, condition 5 checks source style; every eligible effect makes an independent valid_probability draw',
                  'pve_v2_arithmetic': 'style drawn from configured integer weights; type1 applies floor(original axis*percent/100), type6 each original axis similarly, both clamp0; base=floor(sum(current axes)*20/100)+current style; type2 applies original style axis percent, type4 flat, type7 current style axis percent, type8 current selected axis percent; total clamps0; sum comparison records tie as non-win',
                  'pve_v2_skills':PVE_SKILLS,'pve_v2_effects':PVE_EFFECTS,'pve_v2_npcs':PVE_NPCS,'pve_v2_stages':PVE_STAGES}
RULES_SHA256 = hashlib.sha256(json.dumps(RULES_DOCUMENT,sort_keys=True,separators=(',',':')).encode()).hexdigest()
# Existing save generators pin the original seed tables, whose contents do not
# depend on later RPCs for editing an account's camp lineup.
FRESH_POLICY_SHA256 = hashlib.sha256(json.dumps(
    {key: value for key, value in RULES_DOCUMENT.items() if key != 'camp_positions'},
    sort_keys=True, separators=(',', ':'),
).encode()).hexdigest()


class _Rolls:
    """Record all local samples at prepare; replay consumes the recorded values."""
    def __init__(self, values=None):
        self.values = [] if values is None else deepcopy(values)
        self.record = values is None
        self.index = 0

    def take(self, bound):
        if type(bound) is not int or not 1 <= bound <= 10000:
            raise ValueError('idol-roll-bound')
        if self.record:
            value = secrets.randbelow(bound)
            self.values.append([bound, value])
        else:
            if self.index >= len(self.values):
                raise ValueError('idol-roll-short')
            pair = self.values[self.index]
            if (type(pair) is not list or len(pair) != 2 or pair[0] != bound
                    or type(pair[1]) is not int or not 0 <= pair[1] < bound):
                raise ValueError('idol-roll-invalid')
            value = pair[1]
        self.index += 1
        return value

    def finish(self):
        if self.index != len(self.values):
            raise ValueError('idol-roll-extra')


def _weighted_style(weights, rolls):
    if type(weights) is not list or len(weights) != 5 or any(type(n) is not int or n < 0 for n in weights) or not sum(weights):
        raise ValueError('idol-weights')
    pick = rolls.take(sum(weights))
    for index, weight in enumerate(weights, 1):
        if pick < weight:
            return index
        pick -= weight
    raise ValueError('idol-weights')


def _simulate_v2(hero_id, attributes, stage_id, recorded=None):
    """Local policy v2; return the complete sampled result and its replay rolls."""
    if hero_id not in IDOL_HERO_CONFIG or stage_id not in PVE_STAGES:
        raise ValueError('idol-simulation-config')
    hero = IDOL_HERO_CONFIG[hero_id]
    if (type(attributes) is not list or len(attributes) != 5 or
            any(type(v) is not int or not pair[0] <= v <= pair[1]
                for v, pair in zip(attributes, hero['idol_base_attribute']))):
        raise ValueError('idol-simulation-attributes')
    stage = PVE_STAGES[stage_id]
    npc_id = stage['npc_id']
    npc = PVE_NPCS[npc_id]
    turns = {1002:9, 1004:8, 1003:10}[stage['bgm']]
    rolls = _Rolls(recorded)
    actors = [
        {'id':hero_id,'attrs':list(attributes),'weights':hero['idol_weight'],
         'active':[ident for ident, threshold in hero['idol_active_skill_list'] if sum(attributes)>=threshold],
         'passive':[ident for ident, threshold in hero['idol_passive_skill_list'] if sum(attributes)>=threshold]},
        {'id':npc_id,'attrs':npc['attribute'],'weights':npc['idol_weight'],
         'active':list(npc['idol_active_skill_list']),'passive':list(npc['idol_passive_skill_list'])}]
    windows = [[], []]
    active_counts = [0, 0]
    initial_buffs = [[], []]
    def install(side, skill, start, passive=False):
        for effect_id in PVE_SKILLS[skill]:
            effect = PVE_EFFECTS[effect_id]
            if rolls.take(100) >= max(0,min(100,effect['probability'])):
                continue
            begin = start + effect['trigger_time']
            end = turns if effect['round'] == -1 else begin + effect['round'] - 1
            recipient = side if effect['object'] == 1 else 1-side
            windows[recipient].append((begin,end,effect,side))
            if passive and begin == 1:
                initial_buffs[side].append(effect_id)
    for side in (0,1):
        for skill in actors[side]['passive']:
            install(side,skill,1,True)
    rows = []
    next_chance = [30,30]
    for turn in range(1, turns+1):
        styles = [_weighted_style(actor['weights'],rolls) for actor in actors]
        activated = [0,0]
        for side in (0,1):
            active = actors[side]['active']
            if active and rolls.take(100) < max(0,min(100,next_chance[side])):
                activated[side] = active[0]
                active_counts[side] += 1
                install(side,active[0],turn)
        next_chance = [30,30]
        scores = []
        for side in (0,1):
            base_attrs = actors[side]['attrs']
            current = list(base_attrs)
            applicable = []
            for begin,end,effect,owner in windows[side]:
                condition = effect['condition']
                param = effect['con_param']
                if not begin <= turn <= end:
                    continue
                if condition == 3 and not activated[owner]:
                    continue
                if condition == 4 and (not activated[owner] or active_counts[owner] != param[0]):
                    continue
                if condition == 5 and styles[owner] != param[0]:
                    continue
                if condition not in (0,3,4,5):
                    raise ValueError('idol-effect-condition')
                if rolls.take(100) >= max(0,min(100,effect['valid_probability'])):
                    continue
                applicable.append(effect)
            for effect in applicable:
                kind, unique = effect['effect_type'],effect['unique']
                if kind == 1:
                    axis,percent = unique
                    current[axis-1] = max(0,current[axis-1] + base_attrs[axis-1]*percent//100)
                elif kind == 6:
                    current = [max(0,v + base_attrs[i]*unique[0]//100) for i,v in enumerate(current)]
                elif kind == 3:
                    next_chance[side] += unique[0]
            pec = current[styles[side]-1]
            raw = sum(current)*20//100 + pec
            for effect in applicable:
                kind, unique = effect['effect_type'],effect['unique']
                if kind == 2 and styles[side] == unique[0]:
                    raw += base_attrs[styles[side]-1] * unique[1]//100
                elif kind == 4:
                    raw += unique[0]
                elif kind == 7:
                    raw += pec * unique[0]//100
                elif kind == 8:
                    raw += current[unique[0]-1] * unique[1]//100
                elif kind not in (1,2,3,4,6,7,8):
                    raise ValueError('idol-effect-type')
            raw = max(0,raw)
            baseline = sum(base_attrs)*20//100 + base_attrs[styles[side]-1]
            scores.append({'peculiarity_score':pec,'skill_score':raw-baseline,'sum_score':raw})
        rows.append({'round_index':turn,
            'attack_user_action':{'atk_style_id':styles[0],'skill_id':activated[0]},
            'defend_user_action':{'atk_style_id':styles[1],'skill_id':activated[1]},
            'attack_user_score':scores[0],'defend_user_score':scores[1]})
    rolls.finish()
    attacker = _settlement(rows,'attack_user_score')
    defender = _settlement(rows,'defend_user_score')
    response = {'result':0,'attacker_skin_id':hero_id,'defender_skin_id':npc_id,
        'prepare_info':{'attacker_active_buff_list':initial_buffs[0],
                        'defender_active_buff_list':initial_buffs[1]},'round_list':rows}
    return {'version':2,'hero_id':hero_id,'stage_id':stage_id,'attributes':list(attributes),
            'rolls':rolls.values,'response':response,'attacker':attacker,'defender':defender,
            'tie':attacker['sum_score']==defender['sum_score'],
            'win':attacker['sum_score']>defender['sum_score']}


def fresh_idol_providers(own, now):
    """Static usable owned forms and zero training/progress for a new account."""
    if type(own) is not dict or type(own.get('hero_info_list')) is not list or type(now) is not int or not 1 <= now <= 0xffffffff-604800:
        raise ValueError('idol-fresh-invalid')
    ids = sorted(row['hero_base_info']['id'] for row in own['hero_info_list']
                 if type(row) is dict and row.get('unlock') == 1 and type(row.get('hero_base_info')) is dict
                 and row['hero_base_info'].get('id') in IDOL_HERO_CONFIG)
    if len(ids) != len(set(ids)):
        raise ValueError('idol-fresh-duplicate')
    overview = {'attack_hero_id_list':ids[:1], 'defend_hero_id_list':ids[:1],
        'hero_list':[{'hero_id':ident,'attribute_list':[pair[0] for pair in IDOL_HERO_CONFIG[ident]['idol_base_attribute']]}
                     for ident in ids],
        'exercise_times_info':{'use_times':0,'camp_list':[]},
        'pvp_stage_info':{'stage_id':10013,'refresh_timestamp':now+604800},'hero_pos_list':[]}
    stages = {'chapter_list':[{'chapter_id':1,'stage_list':[
        {'stage_id':ident,'score':0,'is_clear':False} for ident in (101,102,103)]}]}
    return overview, stages


def allowed_targets(values):
    # Stage capability is a fixed config key; ownership is rechecked in replay.
    return {'idol_pve_prepare':{101}, 'idol_pve_finish':{101},
            'idol_pve_prepare_v2':set(PVE_STAGES), 'idol_pve_finish_v2':set(PVE_STAGES),
            'idol_train':set(IDOL_HERO_CONFIG),'idol_daily_refresh':{1},'idol_camp_deploy':{1}}


def _camp_positions(request):
    if type(request) is not dict or set(request) != {'hero_pos_list'}:
        raise ValueError('idol-camp-request')
    rows = request['hero_pos_list']
    if (type(rows) is not list or len(rows) > 5
            or any(type(row) is not dict or set(row) != {'hero_id', 'pos'}
                   or type(row['pos']) is not int or not 1 <= row['pos'] <= 5
                   or type(row['hero_id']) is not int or row['hero_id'] not in IDOL_HERO_CONFIG for row in rows)
            or len({row['pos'] for row in rows}) != len(rows)):
        raise ValueError('idol-camp-position')
    return sorted(rows, key=lambda row: row['pos'])


def _check_camp_roster(rows, own, home):
    if type(home) is not dict or type(own) is not dict:
        raise ValueError('idol-camp-provider')
    owned = {row['hero_base_info']['id'] for row in own.get('hero_info_list', []) if row.get('unlock') == 1}
    archives = {form: aid for aid, forms in ARCHIVE_HERO_IDS.items() for form in forms}
    residents = {row['archives_id'] for row in home.get('backhome_hero', [])}
    busy = set()
    for canteen in home.get('canteens', []):
        for job in canteen.get('careers', []):
            form = job['hero_id']
            busy.add(archives.get(form, form))
        for task in canteen.get('entrust', []):
            busy.update(archives.get(ident, ident) for ident in task.get('hero_list', []))
    selected = set()
    for row in rows:
        form = row['hero_id']
        aid = archives.get(form)
        if form not in owned or aid not in residents or aid in busy or aid in selected:
            raise ValueError('idol-camp-hero-ineligible')
        selected.add(aid)


def _training_gain_range(fatigue, camp_match):
    factor = 100 + (100 if fatigue >= 40 else 0) + 20 * camp_match
    return (10 * factor * 90 // 10000, 10 * factor * 110 // 10000 + 1)


def validate_intent(tx):
    if type(tx) is not dict or set(tx) != {'kind','target_id','items','timestamp','request'}:
        raise ValueError('idol-intent')
    if (tx['kind'] not in TRANSACTION_KINDS or type(tx['target_id']) is not int
            or (tx['target_id'] not in PVE_STAGES if tx['kind'] in ('idol_pve_prepare_v2','idol_pve_finish_v2') else
                tx['target_id'] not in IDOL_HERO_CONFIG if tx['kind'] == 'idol_train' else
                tx['target_id'] != (1 if tx['kind'] in ('idol_daily_refresh','idol_camp_deploy') else 101))
            or tx['items'] != [] or type(tx['timestamp']) is not int or not 1 <= tx['timestamp'] <= 0xffffffff):
        raise ValueError('idol-intent')
    req = tx['request']
    if type(req) is not dict:
        raise ValueError('idol-request')
    if tx['kind'] == 'idol_camp_deploy':
        if _camp_positions(req) != req['hero_pos_list']:
            raise ValueError('idol-camp-order')
    elif tx['kind'] == 'idol_daily_refresh':
        if (set(req) != {'day','camp_list','mode'} or type(req['day']) is not int or req['day'] < 0
                or req['mode'] not in ('adopt','refresh') or type(req['camp_list']) is not list
                or len(req['camp_list']) != 2 or len(set(req['camp_list'])) != 2
                or any(type(v) is not int or v not in (1,2,3,4,5,9) for v in req['camp_list'])):
            raise ValueError('idol-daily-intent')
    elif tx['kind'] == 'idol_train':
        if (set(req) != {'hero_id','attribute_index','prior_fatigue','prior_attribute','gain','version','camp_match','prior_use_times'}
                or any(type(req.get(k)) is not int for k in req)
                or req['hero_id'] != tx['target_id'] or req['attribute_index'] not in range(1,6)
                or not 20 <= req['prior_fatigue'] <= 0xffffffff or req['prior_attribute'] < 0
                or req['version'] != 1 or req['camp_match'] not in (0,1) or req['prior_use_times'] < 0
                or req['gain'] not in range(*_training_gain_range(req['prior_fatigue'],req['camp_match']))):
            raise ValueError('idol-train-intent')
    elif tx['kind'] == 'idol_pve_prepare_v2':
        if (set(req) != {'version','hero_id','stage_id','attributes','rolls','response','attacker','defender','tie','win'}
                or type(req.get('version')) is not int or req['version'] != 2
                or type(req.get('hero_id')) is not int or type(req.get('stage_id')) is not int
                or req['stage_id'] != tx['target_id'] or type(req.get('tie')) is not bool
                or type(req.get('win')) is not bool
                or type(req.get('rolls')) is not list or len(req['rolls']) > 3000):
            raise ValueError('idol-simulation-intent')
        if _simulate_v2(req['hero_id'],req['attributes'],req['stage_id'],req['rolls']) != req:
            raise ValueError('idol-simulation-result')
    elif tx['kind'] == 'idol_pve_prepare':
        seed = req.get('seed')
        attrs = req.get('attributes')
        if (set(req) != {'seed','attributes'} or type(seed) is not str or len(seed) != 64
                or any(c not in '0123456789abcdef' for c in seed)
                or type(attrs) is not list or len(attrs) != 5
                or any(type(v) is not int or not 0 <= v <= 1_000_000 for v in attrs)
                or sum(attrs) >= 1400):
            raise ValueError('idol-seed')
    else:
        event = req.get('acc_event')
        if (set(req) != {'battle_type','acc_event'} or type(req['battle_type']) is not int or req['battle_type'] != 3
                or type(event) is not dict or set(event) != {'give_flower_times','light_fireworks_times','reinforce_times'}
                or any(type(v) is not int for v in event.values()) or event['give_flower_times'] != 0
                or event['light_fireworks_times'] != 0 or event['reinforce_times'] not in (0,1)):
            raise ValueError('idol-finish-request')


def _training_state(values, own, hero_id, index):
    if hero_id not in IDOL_HERO_CONFIG or type(index) is not int or index not in range(1,6):
        raise ValueError('idol-train-config')
    owned = [row for row in own.get('hero_info_list', []) if type(row) is dict and row.get('unlock') == 1
             and type(row.get('hero_base_info')) is dict and row['hero_base_info'].get('id') == hero_id]
    if len(owned) != 1:
        raise ValueError('idol-train-not-owned')
    archive = next((aid for aid, forms in ARCHIVE_HERO_IDS.items() if hero_id in forms), None)
    home = values.get(58001)
    overview = values.get(58169)
    if archive is None or type(home) is not dict or type(overview) is not dict:
        raise ValueError('idol-train-provider')
    home_rows = [r for r in home.get('backhome_hero', []) if type(r) is dict and r.get('archives_id') == archive]
    if len(home_rows) != 1 or type(home_rows[0].get('fatigue')) is not int or home_rows[0]['fatigue'] < 20:
        raise ValueError('idol-train-fatigue')
    rows = overview.get('hero_list', [])
    if type(rows) is not list:
        raise ValueError('idol-train-heroes')
    matches = [row for row in rows if type(row) is dict and row.get('hero_id') == hero_id]
    if len(matches) > 1:
        raise ValueError('idol-train-duplicate')
    cfg = IDOL_HERO_CONFIG[hero_id]['idol_base_attribute']
    attrs = matches[0].get('attribute_list') if matches else [pair[0] for pair in cfg]
    if (type(attrs) is not list or len(attrs) != 5
            or any(type(val) is not int or not cfg[i][0] <= val <= cfg[i][1] for i,val in enumerate(attrs))
            or attrs[index-1] >= cfg[index-1][1]):
        raise ValueError('idol-train-attribute')
    exercise = overview.get('exercise_times_info')
    if (type(exercise) is not dict or type(exercise.get('use_times')) is not int
            or not 0 <= exercise['use_times'] < 0xffffffff or type(exercise.get('camp_list', [])) is not list):
        raise ValueError('idol-train-count')
    rooms = home.get('dorm', [])
    if type(rooms) is not list or any(type(row) is not dict or type(row.get('id')) is not int for row in rooms):
        raise ValueError('idol-train-rooms')
    room_ids = [row['id'] for row in rooms if 6 <= row['id'] <= 67]
    if len(room_ids) != len(set(room_ids)):
        raise ValueError('idol-train-rooms')
    limit = next(value for threshold,value in reversed(((0,6),(3,7),(4,8),(5,9),(6,10))) if len(room_ids) >= threshold)
    if exercise['use_times'] >= limit:
        raise ValueError('idol-train-daily-limit')
    camps = exercise.get('camp_list', [])
    if len(camps) != 2 or len(set(camps)) != 2 or any(type(c) is not int or c not in (1,2,3,4,5,9) for c in camps):
        raise ValueError('idol-train-camps')
    from v5_server.business.h07_servants_rules import HERO_RACE
    race = HERO_RACE.get(hero_id)
    if type(race) is not int:
        raise ValueError('idol-train-race')
    return archive, home_rows[0]['fatigue'], list(attrs), cfg[index-1][1], int(race in camps), exercise['use_times']


def daily_intent(projector, values, now):
    """Choose today's local camps once on actual authentication or training."""
    if not isinstance(projector, Projector) or type(now) is not int or not 1 <= now <= 0xffffffff:
        raise ValueError('idol-daily-clock')
    overview = values.get(58169) if type(values) is dict else None
    if type(overview) is not dict or type(overview.get('exercise_times_info')) is not dict:
        return None
    day = (now+3*3600)//86400
    state = getattr(projector, '_daily_state', {})
    previous = state.get('day') if type(state) is dict else None
    if previous is not None and (type(previous) is not int or previous < 0):
        raise ValueError('idol-daily-state')
    if previous is not None and day <= previous:
        return None
    existing = overview['exercise_times_info'].get('camp_list', [])
    if (previous is None and type(existing) is list and len(existing) == 2
            and len(set(existing)) == 2 and all(type(x) is int and x in (1,2,3,4,5,9) for x in existing)):
        camps = list(existing)
    else:
        choices = [1,2,3,4,5,9]
        camps = [choices.pop(secrets.randbelow(len(choices))) for _ in range(2)]
    return {'kind':'idol_daily_refresh','target_id':1,'items':[],'timestamp':now,
            'request':{'day':day,'camp_list':camps,'mode':'adopt' if previous is None else 'refresh'}}


def daily_notification(before, after):
    old = before.get('exercise_times_info') if type(before) is dict else None
    new = after.get('exercise_times_info') if type(after) is dict else None
    if type(old) is not dict or type(new) is not dict:
        raise ValueError('idol-daily-provider')
    return None if old == new else (58171,'p58_pb.sc_58171',{'exercise_times_info':deepcopy(new)})


def make_transaction_for_plan(command, request, now, plan, settings):
    if type(now) is not int or not 1 <= now <= 0xffffffff or type(request) is not dict:
        return None
    if command == 58174:
        try:
            rows = _camp_positions(request)
        except ValueError:
            return None
        return {'kind':'idol_camp_deploy','target_id':1,'items':[],'timestamp':now,
                'request':{'hero_pos_list':rows}}
    if command == 58166:
        if (set(request) != {'hero_id','attribute_index'} or type(request['hero_id']) is not int
                or type(request['attribute_index']) is not int):
            return None
        from v5_server.business.h07_account_snapshot import OwnAccountPlan
        _day, _days, balances, sources = plan._daily_sign_snapshot(now,settings,include_role_transactions=False)
        overlays = {}
        own, _balances, _sources, _rewards = plan._role_projection(now,settings,balances,sources,
            provider_overlays=overlays,provider_commands={58169,58001})
        values = OwnAccountPlan._role_replay_values(plan,settings,now); values.update(overlays)
        try:
            _archive, fatigue, attrs, _maximum, camp_match, use_times = _training_state(values, own, request['hero_id'], request['attribute_index'])
        except ValueError:
            return None
        low, stop = _training_gain_range(fatigue,camp_match)
        payload = {**request, 'prior_fatigue':fatigue, 'prior_attribute':attrs[request['attribute_index']-1],
                   'gain':low+secrets.randbelow(stop-low), 'version':1,
                   'camp_match':camp_match, 'prior_use_times':use_times}
        tx = {'kind':'idol_train','target_id':request['hero_id'],'items':[],'timestamp':now,'request':payload}
        validate_intent(tx)
        return tx
    if command in (58186,58164):
        if command == 58186 and (set(request) != {'stage_id'} or type(request.get('stage_id')) is not int
                                 or request['stage_id'] not in PVE_STAGES):
            return None
        pending = None
        history = settings['role_transactions']
        if type(history) is list:
            recent = reversed(history)
        else:
            from v5_server.business.h09_history import HistoryView
            if not isinstance(history, HistoryView):
                raise ValueError('idol-history-invalid')
            backend = getattr(history._reader, '__self__', None)
            if backend is None or backend.heads.get('role') != history.head:
                raise ValueError('idol-history-invalid')
            rows = backend.query_latest_facts('role', kinds=['idol_pve_finish', 'idol_pve_prepare',
                'idol_pve_finish_v2', 'idol_pve_prepare_v2'], limit=1)
            recent = iter(list(reversed(history.pending)) + [row for _, row in rows])
        for tx in recent:
            if tx.get('kind') in ('idol_pve_finish','idol_pve_finish_v2'):
                break
            if tx.get('kind') in ('idol_pve_prepare','idol_pve_prepare_v2'):
                pending = tx
                break
        if command == 58164:
            if pending is None:
                return None
            kind = 'idol_pve_finish_v2' if pending['kind'].endswith('_v2') else 'idol_pve_finish'
            payload, target = deepcopy(request), pending['target_id']
        elif pending is not None:
            if request['stage_id'] != pending['target_id']:
                return None
            kind, payload, target = pending['kind'], deepcopy(pending['request']), pending['target_id']
        else:
            from v5_server.business.h07_account_snapshot import OwnAccountPlan
            _day, _days, initial, sources = plan._daily_sign_snapshot(now,settings,include_role_transactions=False)
            overlays = {}
            own, _balances, _sources, _rewards = plan._role_projection(
                now,settings,initial,sources,provider_overlays=overlays,
                provider_commands={58169,58001})
            seed_values = OwnAccountPlan._role_replay_values(plan,settings,now)
            seed_values.update(overlays)
            hero_id, attrs = _eligible_v2(seed_values,own)
            target = request['stage_id']
            payload = _simulate_v2(hero_id,attrs,target)
            kind = 'idol_pve_prepare_v2'
    else:
        return None
    tx = {'kind':kind,'target_id':target,'items':[],'timestamp':now,'request':payload}
    try:
        validate_intent(tx)
    except ValueError:
        return None
    return tx


def _settlement(rows, key):
    records = [r[key] for r in rows]
    return {'sum_score':sum(r['sum_score'] for r in records),
            'peculiarity_score':sum(r['peculiarity_score'] for r in records),
            'skill_add_score':sum(max(0,r['skill_score']) for r in records),
            'skill_decrease_score':sum(max(0,-r['skill_score']) for r in records)}


def _eligible_attributes(values, own):
    data = values.get(58169)
    if type(data) is not dict or data.get('attack_hero_id_list') != [1084]:
        raise ValueError('idol-lineup')
    home = values.get(58001,{}).get('backhome_hero',[])
    matches = [x for x in home if type(x) is dict and type(x.get('archives_id')) is int and x['archives_id'] == 1084]
    if len(matches) != 1 or type(matches[0].get('hero_id')) is not int or matches[0]['hero_id'] not in ARCHIVE_HERO_IDS[1084]:
        raise ValueError('idol-backhome-ownership')
    owned = [x for x in own.get('hero_info_list',[]) if type(x) is dict and x.get('unlock') == 1 and x.get('hero_base_info',{}).get('id') == 1084]
    if len(owned) != 1:
        raise ValueError('idol-hero-ownership')
    base_owned = [x for x in own.get('hero_info_list',[]) if type(x) is dict and x.get('unlock') == 1 and x.get('hero_base_info',{}).get('id') == matches[0]['hero_id']]
    if len(base_owned) != 1:
        raise ValueError('idol-home-hero-ownership')
    # Captured 1084 skin_id is the default. Non-default skin mapping is unproven.
    if owned[0]['hero_base_info'].get('using_skin') != 0:
        raise ValueError('idol-skin-unsupported')
    heroes = [h for h in data.get('hero_list',[]) if type(h) is dict and h.get('hero_id') == 1084]
    if len(heroes) != 1:
        raise ValueError('idol-hero-data')
    attrs = heroes[0].get('attribute_list')
    if type(attrs) is not list or len(attrs) != 5 or any(type(v) is not int or not 0 <= v <= 1_000_000 for v in attrs):
        raise ValueError('idol-attributes')
    total = sum(attrs)
    if total >= 1400:
        raise ValueError('idol-active-unsupported')
    return list(attrs)


def _eligible_v2(values, own):
    data = values.get(58169)
    if type(data) is not dict or type(data.get('attack_hero_id_list')) is not list or len(data['attack_hero_id_list']) != 1:
        raise ValueError('idol-lineup')
    hero = data['attack_hero_id_list'][0]
    if type(hero) is not int or hero not in IDOL_HERO_CONFIG:
        raise ValueError('idol-lineup')
    owned = [r for r in own.get('hero_info_list',[]) if type(r) is dict and r.get('unlock') == 1
             and type(r.get('hero_base_info')) is dict and r['hero_base_info'].get('id') == hero]
    if len(owned) != 1 or owned[0]['hero_base_info'].get('using_skin') != 0:
        raise ValueError('idol-hero-ownership')
    archive = next((key for key,forms in ARCHIVE_HERO_IDS.items() if hero in forms),None)
    home = values.get(58001,{}).get('backhome_hero',[])
    matching = [r for r in home if type(r) is dict and r.get('archives_id') == archive]
    if len(matching) != 1 or matching[0].get('hero_id') not in ARCHIVE_HERO_IDS[archive]:
        raise ValueError('idol-backhome-ownership')
    if values.get(0) == {'fresh_policy_version':10}:
        if matching[0].get('is_lock') != 0:
            raise ValueError('idol-backhome-ownership')
    elif sum(1 for r in own.get('hero_info_list',[]) if type(r) is dict and r.get('unlock') == 1
             and type(r.get('hero_base_info')) is dict and r['hero_base_info'].get('id') == matching[0]['hero_id']) != 1:
        raise ValueError('idol-backhome-ownership')
    heroes = [r for r in data.get('hero_list',[]) if type(r) is dict and r.get('hero_id') == hero]
    if len(heroes) != 1:
        raise ValueError('idol-hero-data')
    attrs = heroes[0].get('attribute_list')
    if (type(attrs) is not list or len(attrs) != 5 or any(type(v) is not int or not b[0] <= v <= b[1]
            for v,b in zip(attrs,IDOL_HERO_CONFIG[hero]['idol_base_attribute']))):
        raise ValueError('idol-attributes')
    return hero,list(attrs)


def _begin(attrs, seed):
    total = sum(attrs)
    player_effects = [PLAYER_EFFECT] if total >= 1000 else []
    score.validate_effects(attrs,player_effects)
    score.validate_effects(NPC_ATTRS,NPC_EFFECTS)
    raw = bytes.fromhex(seed)
    player_styles = score.styles(raw,PLAYER_WEIGHTS,domain='attacker')
    npc_styles = score.styles(raw,NPC_WEIGHTS,domain='defender')
    rounds = []
    for index, (a,b) in enumerate(zip(player_styles,npc_styles),1):
        rounds.append({'round_index':index,
            'attack_user_action':{'atk_style_id':a,'skill_id':0},
            'defend_user_action':{'atk_style_id':b,'skill_id':0},
            'attack_user_score':score.score_round(attrs,player_effects,index,a),
            'defend_user_score':score.score_round(NPC_ATTRS,NPC_EFFECTS,index,b)})
    attacker = _settlement(rounds,'attack_user_score')
    defender = _settlement(rounds,'defend_user_score')
    if attacker['sum_score'] == defender['sum_score']:
        raise ValueError('idol-tie-unsupported')
    return {'seed':seed,'attacker':attacker,'defender':defender,'win':attacker['sum_score'] > defender['sum_score'],
            'response':{'result':0,'attacker_skin_id':1084,'defender_skin_id':903901,
              'prepare_info':{'attacker_active_buff_list':[x['id'] for x in player_effects],
                              'defender_active_buff_list':[x['id'] for x in NPC_EFFECTS]},'round_list':rounds}}


class Projector:
    PROVIDER_COMMAND = PROVIDER_COMMAND
    def __init__(self, values):
        self._provider = deepcopy(values.get(PROVIDER_COMMAND))
        self._pending = None
        self._response = None
        self._changed = False
        self._provider_updates = {}
        self._daily_state = {}

    def apply(self, tx, own, values, balances, sources):
        trial = deepcopy(self)
        rewards = trial._apply(tx, own, values, balances, sources)
        self.__dict__.update(trial.__dict__)
        return rewards

    def _apply(self, tx, own, values, balances, sources):
        validate_intent(tx)
        self._provider_updates = {}
        if tx['kind'] == 'idol_camp_deploy':
            overview = values.get(58169)
            if type(overview) is not dict:
                raise ValueError('idol-camp-overview')
            rows = tx['request']['hero_pos_list']
            _check_camp_roster(rows, own, values.get(58001))
            previous = sorted(overview.get('hero_pos_list', []), key=lambda row: row['pos'])
            self._changed = previous != rows
            self._provider_updates = {58169: dict(overview, hero_pos_list=deepcopy(rows))} if self._changed else {}
            self._response = {'result': 0}
        elif tx['kind'] == 'idol_daily_refresh':
            req=tx['request']; state=getattr(self,'_daily_state',{}); previous=state.get('day')
            if (req['day'] != (tx['timestamp']+3*3600)//86400
                    or (req['mode']=='adopt') != (previous is None)
                    or (previous is not None and req['day'] <= previous)):
                raise ValueError('idol-daily-stale')
            overview=deepcopy(values.get(58169))
            if type(overview) is not dict or type(overview.get('exercise_times_info')) is not dict:
                raise ValueError('idol-daily-provider')
            overview['exercise_times_info']['camp_list'] = list(req['camp_list'])
            if req['mode'] == 'refresh': overview['exercise_times_info']['use_times'] = 0
            self._provider_updates = {58169:overview}
            self._daily_state = {'day':req['day']}
            self._changed = True
        elif tx['kind'] == 'idol_train':
            req=tx['request']; hero=req['hero_id']; index=req['attribute_index']
            archive, fatigue, attrs, maximum, camp_match, use_times = _training_state(values,own,hero,index)
            if (fatigue != req['prior_fatigue'] or attrs[index-1] != req['prior_attribute']
                    or camp_match != req['camp_match'] or use_times != req['prior_use_times']):
                raise ValueError('idol-train-stale')
            home = deepcopy(values[58001]); overview = deepcopy(values[58169])
            next(r for r in home['backhome_hero'] if r['archives_id']==archive)['fatigue'] = fatigue-20
            rows = overview.setdefault('hero_list', [])
            matched = next((row for row in rows if row.get('hero_id') == hero), None)
            if matched is None:
                matched={'hero_id':hero,'attribute_list':attrs}; rows.append(matched)
            matched['attribute_list'][index-1] = min(maximum, attrs[index-1]+req['gain'])
            overview['exercise_times_info']['use_times'] += 1
            self._provider_updates = {58001:home,58169:overview}
            self._response = {'result':0,'fatigue':fatigue-20,
                              'attribute_value':matched['attribute_list'][index-1]}
            self._changed = True
        elif tx['kind'] == 'idol_pve_prepare_v2':
            if self._pending is None:
                self._pending = deepcopy(tx['request'])
                self._changed = True
            elif self._pending == tx['request']:
                self._changed = False
            else:
                raise ValueError('idol-pending-conflict')
            self._response = deepcopy(self._pending['response'])
        elif tx['kind'] == 'idol_pve_prepare':
            if self._pending is None:
                self._pending = _begin(tx['request']['attributes'], tx['request']['seed'])
                self._changed = True
            elif self._pending['seed'] == tx['request']['seed']:
                self._changed = False
            else:
                raise ValueError('idol-pending-conflict')
            self._response = deepcopy(self._pending['response'])
        else:
            if self._pending is None:
                raise ValueError('idol-no-pending')
            pending = self._pending
            if tx['kind'] == 'idol_pve_finish_v2':
                if pending.get('version') != 2 or pending['stage_id'] != tx['target_id']:
                    raise ValueError('idol-pending-conflict')
            elif pending.get('version') == 2:
                raise ValueError('idol-pending-conflict')
            self._response = {'result':0,'battle_result':1 if pending['win'] else 2,
                              'attacker_data':pending['attacker'],'defender_data':pending['defender']}
            # Checkpoint roots may be borrowed read-only; replace before edit.
            self._provider = deepcopy(self._provider)
            chapters = self._provider.get('chapter_list',[])
            matches = [stage for c in chapters if c.get('chapter_id') == 1 for stage in c.get('stage_list',[]) if stage.get('stage_id') == tx['target_id']]
            if len(matches) != 1 or type(matches[0].get('score')) is not int or type(matches[0].get('is_clear')) is not bool:
                raise ValueError('idol-progress')
            matches[0]['score'] = max(matches[0]['score'],pending['attacker']['sum_score'])
            matches[0]['is_clear'] = matches[0]['is_clear'] or pending['win']
            self._pending = None
            self._changed = True
        return []

    def replay_into(self, values):
        if self._provider is not None:
            values[PROVIDER_COMMAND] = self._provider
        return values

    def render_into(self, values):
        if self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values

    def private_response_dto(self):
        dto = {'private_state_changed':self._changed,'response':deepcopy(self._response)}
        if 58169 in getattr(self, '_provider_updates', {}):
            dto['training_times'] = deepcopy(self._provider_updates[58169]['exercise_times_info'])
        return dto

    def preview(self, transaction, own, values, *, shared=False):
        projected = deepcopy(self)
        projected.apply(transaction, own, values, {}, {})
        return projected, deepcopy(own), {}, {}


def task_progress_for_projector(transaction, projector):
    if transaction['kind'] not in ('idol_pve_finish','idol_pve_finish_v2'):
        return {}
    result = projector._response
    if type(result) is not dict or result.get('result') != 0:
        raise ValueError('idol-task-result')
    points = result['attacker_data']['sum_score']
    thresholds = {101:((10101,3400),(10102,3700),(10103,4500)),
                  102:((10201,4000),(10202,4600),(10203,6000)),
                  103:((10301,4800),(10302,5400),(10303,7000))}
    return {task_id:1 for task_id,threshold in thresholds[transaction.get('target_id',101)] if points >= threshold}


def response_for_transition(command, request, transaction, dto):
    if command == 58174:
        if type(dto) is not dict or dto.get('response') != {'result': 0}:
            raise ValueError('idol-camp-response')
        return {'result': 0}
    fields = {'private_state_changed','response','training_times'} if command == 58166 else {'private_state_changed','response'}
    if type(dto) is not dict or set(dto) != fields or type(dto['private_state_changed']) is not bool or type(dto['response']) is not dict:
        raise ValueError('idol-dto')
    return deepcopy(dto['response'])


def notifications_for_transition(command, transaction, dto):
    if command != 58166:
        return []
    response_for_transition(command, {}, transaction, dto)
    return [(58171,'p58_pb.sc_58171',{'exercise_times_info':deepcopy(dto['training_times'])})]


def validate_response(command, request, response):
    if command == 58174:
        return response == {'result':0}
    if command == 58166:
        return (type(response) is dict and set(response) == {'result','fatigue','attribute_value'}
                and response['result'] == 0 and all(type(response[k]) is int and response[k] >= 0 for k in ('fatigue','attribute_value')))
    if command == 58186:
        return type(response) is dict and set(response) == {'result','attacker_skin_id','defender_skin_id','prepare_info','round_list'} and response['result'] == 0 and len(response['round_list']) in (8,9,10)
    if command == 58164:
        return type(response) is dict and set(response) == {'result','battle_result','attacker_data','defender_data'} and response['result'] == 0 and response['battle_result'] in (1,2)
    return False


def failure_response(command, request, result):
    if command == 58174:
        return {'result':result}
    if command == 58166:
        return {'result':result,'fatigue':0,'attribute_value':0}
    if command == 58186:
        return {'result':result,'attacker_skin_id':0,'defender_skin_id':0,'prepare_info':{'attacker_active_buff_list':[],'defender_active_buff_list':[]},'round_list':[]}
    return {'result':result,'battle_result':0}
