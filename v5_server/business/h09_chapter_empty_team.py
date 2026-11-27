"""Fixed chapter scenes whose uncached native team intentionally has no hero.

ReserveTools uses team_type[2] as the reserve container; -1 is uncached.
The exact stages below also set need_default_team=0 and supply no standard
hero. Do not substitute owned heroes or manufacture a trial template.
"""
from hashlib import sha256
import json

STAGES = frozenset({1032001, 1032009, 1032010, 1032022, 1031917, 1032350, 1032351, 1032357, 1032361,
                    1032376, 1032382, 1032450, 1032560})
TEAM_TYPE = (1, -1)
NEED_DEFAULT_TEAM = 0
ACCEPTED_COMBO_LEVELS = (0, 1)
ENTRY_RULES = {
    'type': 1,
    'activity_id': 0,
    'battle_times': 1,
    'index': 0,
    'battle_vs': 305,
    'hero_list': (),
    'cooperate_unique_skill_id': 0,
    'cooperate_unique_skill_level': 0,
    'mimir_info': ({'mimir_id': 0, 'hero_id': 0},),
    'opts': (),
}
RULES_DOCUMENT = {
    'policy': 'fixed-client-uncached-empty-team-v1',
    'stage_ids': sorted(STAGES),
    'team_type': TEAM_TYPE, 'need_default_team': NEED_DEFAULT_TEAM,
    'accepted_cooperate_unique_skill_levels': ACCEPTED_COMBO_LEVELS,
    'source': 'app307-resource321',
    'stage_cfg_sha256': 'e8c15891bc027d64515e479409e8c3a99bef7c061f09d518c56ba9d05a42cecb',
    'evidence': 'ReserveTools.GetContID/GetReserveParams; ReserveParams.Ctor; '
                'ReserveBaseTemplate.GetHeroList/GetLockHero; BattleChapterStageTemplate.GetHeroTeam',
    'entry_rules': ENTRY_RULES,
    'entry': 'only empty hero references, combo0, Mimir0 and no opts; no permanent hero or trial created',
    'settlement': 'existing exact-stage manual battle lease and first-clear transaction; no hero growth',
    'native_acceptance': 'static caller and codec proof; native scene launch and manual victory still required',
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def validate_entry(common):
    if (type(common) is not dict or type(common.get('dest')) is not int
            or common['dest'] not in STAGES):
        raise ValueError('chapter-empty-team-stage')
    for field, expected in (('type', 1), ('activity_id', 0), ('battle_times', 1),
                            ('index', 0), ('battle_vs', 305),
                            ('cooperate_unique_skill_id', 0)):
        value = common.get(field) if field in {'type', 'activity_id', 'cooperate_unique_skill_id'} else common.get(field, expected)
        if type(value) is not int or value != expected:
            raise ValueError('chapter-empty-team-entry')
    if (common.get('hero_list', []) != [] or common.get('opts', []) != []
            or type(common.get('cooperate_unique_skill_level', 0)) is not int
            or common.get('cooperate_unique_skill_level', 0) not in ACCEPTED_COMBO_LEVELS):
        raise ValueError('chapter-empty-team-loadout')
    mimir = common.get('mimir_info', [])
    if (type(mimir) is not list or len(mimir) > 1 or any(
            type(row) is not dict or set(row) - {'mimir_id', 'hero_id', 'chip_list', 'hero_chip_list'}
            or type(row.get('mimir_id', 0)) is not int or row.get('mimir_id', 0) != 0
            or type(row.get('hero_id', 0)) is not int or row.get('hero_id', 0) != 0
            or row.get('chip_list', []) != [] or row.get('hero_chip_list', []) != [] for row in mimir)):
        raise ValueError('chapter-empty-team-mimir')
