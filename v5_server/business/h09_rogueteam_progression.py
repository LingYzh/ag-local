"""Bounded RogueTeam technology and difficulty math; no storage or RPC writer.

The caller supplies confirmed unlocked IDs, actual item71 and maximum difficulty.
Returned deductions and run settings belong to the shared role CAS, never a
second wallet or an inferred historical clear count.
"""
from copy import deepcopy
from hashlib import sha256
import json

from .h09_rogueteam_progression_data import DATA, DATA_SHA256, SOURCE_SHA256

NODE_IDS = frozenset(int(key) for key in DATA['skill_tree'])
OPTIONAL_AFFIX_IDS = frozenset(int(key) for key in DATA['optional_affixes'])
RESEARCH_ITEM_ID = 71
MAX_VALUE = 0x7fffffff
RULES_DOCUMENT = {
    'version': 1, 'kind': 'rogueteam-progression',
    'source_sha256': SOURCE_SHA256, 'data_sha256': DATA_SHA256,
    'service_source_sha256': '02aeee2a721b731d422c1e12b1429c70d51f4bda55d1365c4f94b4bd37511be1',
    'unlock': 'all exact pre_nodes, actual item71 once; already unlocked succeeds without a deduction',
    'difficulty': 'strict1..4 and verified maximum; no automatic correction or invented clears',
    'optional_affixes': 'difficulty4 only; fixed19 IDs once each; APC score multiplier min250(base+5*points)',
    'native_sources': DATA['native_sources'],
    'optional_affix_payload': 'fixed ActivityAffixPoolCfg supplies all19 real triples; wire88001.affix_list carries selected pool IDs and native BattleChallengeRogueTeamTemplate.GetStageAffix consumes these rows',
    'initial_attributes': 'fixed native additive action1001 parameters; room and battle moments are not fired at start',
    'initial_defaults': 'retain explicit APC start defaults attr4=0 and attr18=0; native attribute config defaults are2 and50 respectively, recorded separately as a local policy difference',
    'revive_policy': 'explicit APC local policy: initial attr4 is0 even with10999; its real attr5 limit+1 remains. No free reset key from raw109992 or the native default2',
    'battle_effects': 'all30 actual technology effect IDs emitted with source_type1 and node ID; no permanent hero or equipment grants',
    'runtime_effects': '11103 periodic upgrades,10399 extra drops,10699 exemption and extra shop slots require active-run consumers; this math helper alone does not claim those consumers',
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
    separators=(',', ':'), ensure_ascii=True).encode('ascii')).hexdigest()


def _fail(code):
    raise ValueError('rogue-progression-' + code)


def _uint(value, maximum=MAX_VALUE):
    return type(value) is int and 0 <= value <= maximum


def unlocked_nodes(values):
    """Validate a finite observed catalog subset, without inventing prerequisites."""
    if (type(values) not in (list, tuple, set, frozenset) or len(values) > len(NODE_IDS)
            or any(type(node) is not int or node not in NODE_IDS for node in values)
            or len(set(values)) != len(values)):
        _fail('nodes-invalid')
    return tuple(sorted(values))


def unlock_node(values, node_id, research_points):
    """Pure preview of one upgrade. Caller commits the returned cost once."""
    nodes = unlocked_nodes(values)
    if type(node_id) is not int or node_id not in NODE_IDS or not _uint(research_points):
        _fail('unlock-invalid')
    if node_id in nodes:
        return {'nodes': list(nodes), 'item_id': RESEARCH_ITEM_ID,
                'cost': 0, 'balance': research_points, 'changed': False}
    node = DATA['skill_tree'][str(node_id)]
    if not set(node['pre_nodes']) <= set(nodes):
        _fail('prerequisite')
    cost = node['cost']
    if not _uint(cost) or research_points < cost:
        _fail('insufficient-research')
    return {'nodes': sorted((*nodes, node_id)), 'item_id': RESEARCH_ITEM_ID,
            'cost': cost, 'balance': research_points - cost, 'changed': True}


def run_configuration(values, difficulty, maximum_difficulty, hero_count, optional_affix_ids=()):
    """Prepare only settings sourced from confirmed progression and fixed config."""
    nodes = unlocked_nodes(values)
    if (type(difficulty) is not int or difficulty not in (1, 2, 3, 4)
            or type(maximum_difficulty) is not int or maximum_difficulty not in (1, 2, 3, 4)
            or difficulty > maximum_difficulty or type(hero_count) is not int
            or not 1 <= hero_count <= 3):
        _fail('run-context')
    if (type(optional_affix_ids) not in (list, tuple)
            or len(optional_affix_ids) > len(OPTIONAL_AFFIX_IDS)
            or any(type(ident) is not int or ident not in OPTIONAL_AFFIX_IDS for ident in optional_affix_ids)
            or len(set(optional_affix_ids)) != len(optional_affix_ids)
            or difficulty != 4 and optional_affix_ids):
        _fail('optional-affixes')
    attrs = {1: 0, 3: hero_count, 4: 0, 5: 2, 6: 100, 7: 2, 8: 1,
             9: 3, 10: 3, 11: 1000, 12: 2, 13: 2, 14: 750, 15: 200,
             16: 50, 17: 10, 18: 0, 19: 1000, 20: 100, 23: 1000, 28: 0, 29: 0}
    effects = []
    for node_id in nodes:
        for eid in DATA['skill_tree'][str(node_id)]['effects']:
            effect = DATA['skill_effects'][str(eid)]
            if effect['action'] == 1001 and eid != 109992:
                operation, attr_id, rate, amount = effect['params']
                if operation != 1 or rate != 0 or attr_id not in attrs:
                    _fail('initial-effect')
                attrs[attr_id] += amount
                if not _uint(attrs[attr_id]):
                    _fail('attribute-overflow')
            effects.append({'effect_id': eid, 'source_type': 1, 'source_id': node_id,
                            'calc_value': 0, 'moment_time': 0, 'left_time': 999999,
                            'trigger_cd': 0})
    diff = DATA['difficulties'][difficulty - 1]
    points = sum(DATA['optional_affixes'][str(ident)]['point'] for ident in optional_affix_ids)
    score_rate = min(250, diff['score'] + points * 5) if difficulty == 4 else diff['score']
    return {'difficulty': difficulty, 'score_rate': score_rate, 'attrs': attrs,
            'effects': effects, 'enemy_params': deepcopy(diff['params']),
            'difficulty_affixes': deepcopy(diff['affix']),
            'optional_affix_ids': list(optional_affix_ids),
            'optional_affixes': [deepcopy(DATA['optional_affixes'][str(ident)]['affix'])
                                 for ident in optional_affix_ids]}
