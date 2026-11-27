"""Pinned Hella standard235; full equipment, no permanent acquisition."""
from copy import deepcopy
from hashlib import sha256
import json

DATA = {'equip_exp_by_level': {'60': {'exp_sum_1': 36905,
                               'exp_sum_2': 12300,
                               'exp_sum_3': 14300,
                               'exp_sum_4': 16300,
                               'exp_sum_5': 27800,
                               'exp_sum_6': 41310,
                               'exp_sum_7': 41310,
                               'id': 60}},
 'equip_stars': {'514076': 5, '524045': 5, '534076': 5, '544045': 5, '554076': 5, '564045': 5},
 'heroes': {'1194': {'avoid': [1194305, 1194306],
                     'skills': [1194101, 1194201, 1194202, 1194203, 1194209, 1194305]}},
 'levels': {'60': {'hero_exp': 206610, 'weapon_exp': 99800},
            '80': {'hero_exp': 752610, 'weapon_exp': 199800}},
 'pools': {'10001': [[1, 1], [1, 1]],
           '10010': [[2, 1], [3, 1]],
           '10019': [[3, 1], [28, 1]],
           '10028': [[5, 1], [36, 1]],
           '10037': [[35, 1], [2, 1]],
           '10046': [[36, 1], [5, 1]]},
 'standard': {'235': {'astrolabe_id': [11940011, 11940012, 11940013],
                      'break_lv': 6,
                      'equip_list': [514076, 524045, 534076, 544045, 554076, 564045],
                      'equip_lv': 60,
                      'equip_pool_list': [[10001, 10001],
                                          [10010, 10010],
                                          [10019, 10019],
                                          [10028, 10028],
                                          [10037, 10037],
                                          [10046, 10046]],
                      'hero_break': 6,
                      'hero_id': 1194,
                      'hero_lv': 80,
                      'id': 235,
                      'skill_element': [0, 0, 0, 0, 0],
                      'skill_lv': 35,
                      'skin_id': 1194,
                      'star_lv': 500,
                      'weapon_break': 4,
                      'weapon_key': 2540015,
                      'weapon_level': 60,
                      'weapon_module_level': 0,
                      'weapon_stage': 1}}}
DATA_SHA256 = 'd5068e8fc9f40a43d39a6fd454eba18eb7cfb664449eb8e802b85876c751bd0e'
SOURCES = {'bundle': 'd39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019',
 'chapter_trial_rules': '444bccd5170cac7255d268e762496f5c5c863013a15e570e435cf2e99b71eb0d',
 'chapter_v2_trial_rules': 'e80e4f580608e852c4e11af0d3a5d0debad0d67df97dcfc1b20f8b9dd7ecb9f2',
 'equipment_rules': 'f9c7ff5b6b869833ea305c3212a83845f1cbe25b9a32a06952d80ff607b91d1d',
 'hero_lua': 'a506de2244fc4b9b8f88dfad45ec5445c83a07df4e3b8b876f8b7d4c152e414f',
 'standard_lua': 'a8dcc460692082d98097416b69eec46e18b87146cf546edd1bae10292870bdc6'}
STAGES = frozenset({5300105})
RULES_DOCUMENT = {"version":1,"data_sha256":DATA_SHA256,"sources":SOURCES,"policy":"existing APC chapter trial builder; standard skill_lv is authoritative, no additional invented star skill levels"}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT,sort_keys=True,separators=(",", ":")).encode("ascii")).hexdigest()
if sha256(json.dumps(DATA,sort_keys=True,separators=(",", ":"),ensure_ascii=True).encode("ascii")).hexdigest() != DATA_SHA256:
    raise RuntimeError("pinball-trial-data-mismatch")

def trial_hero():
    from v5_server.business.h08_chapter19_map import trial_hero as build
    return deepcopy(build(235,DATA))
