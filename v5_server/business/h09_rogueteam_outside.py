"""Finite RogueTeam lifetime DTO; no SQL, wallet, clock or replay-history reader.

Item types and illustrated collection types are different namespaces. Viewed
IDs stay owned by the existing dorm-era rogue_collection projector and are
merged from its current88305 provider, never used as acquisition evidence.
"""
from copy import deepcopy
from hashlib import sha256
import json
from uuid import UUID

from .h09_rogueteam_event_data import EVENTS, EVENT_DATA_SHA256
from .h09_rogueteam_rules import ITEMS
from . import h09_rogueteam_progression as progression

TEMPLATE_ID = 100001
UINT32_MAX = 0xffffffff
VICTORY_ENDINGS = frozenset((1, 2, 3, 6))
POINT_REWARD_IDS = frozenset(range(110101, 110161))
MECHANISM_IDS = frozenset((1200001, 1200002, 1200003, 1200004))
# The pure item shard contains programs/relics; mechanisms have their own
# exact engine catalog and must still be legal illustrated wire item IDs.
ITEM_IDS = frozenset(int(key) for key in ITEMS) | MECHANISM_IDS
RELIC_IDS = frozenset(int(key) for key, row in ITEMS.items() if row['type'] == 3)
ILLUSTRATED_EVENT_IDS = frozenset(ident for ident, row in EVENTS.items() if row['event_group'] == 1)
COLLECTION_IDS = {
    1: frozenset(int(key) for key, row in ITEMS.items() if row['type'] == 4),
    2: frozenset(EVENTS),
    3: RELIC_IDS,
    4: MECHANISM_IDS,
    5: frozenset(range(1, 7)),
}
_STATE_FIELDS = frozenset(('version', 'save_id', 'collections', 'difficulty_clears',
    'ending_clears', 'unlocked_tech', 'points', 'point_claims', 'last_id', 'legacy_active'))
RULES_DOCUMENT = {
    'version': 1, 'kind': 'rogueteam-outside',
    'template_id': TEMPLATE_ID,
    'event_data_sha256': EVENT_DATA_SHA256,
    'progression_rules_sha256': progression.RULES_SHA256,
    'item_ids': sorted(ITEM_IDS),
    'collection_ids': {str(kind): sorted(values) for kind, values in COLLECTION_IDS.items()},
    'illustrated_event_ids': sorted(ILLUSTRATED_EVENT_IDS),
    'illustrated_event_sources': {
        'RogueTeamEventCfg.lua': '11299c11b0f8960448dacfd728b2ccd2019c599800b066341cf448caab70255b',
        'ChallengeRogueTeamIllustratedEventView.lua': '789ef79917baf0bf41103bafde1febb53438d80db589c236ace9dbd20588c1b2',
        'consumer': 'OnEnter proto3 pc21..24 reads get_id_list_by_event_group[1], exactly49; child event history is separate from lifetime illustration'},
    'point_reward_ids': sorted(POINT_REWARD_IDS),
    'service_source_sha256': '02aeee2a721b731d422c1e12b1429c70d51f4bda55d1365c4f94b4bd37511be1',
    'collection_types': 'illustrated1=14xxxx programs,2=actual entered events,3=13xxxx relics,4=12xxxx mechanisms,5=endings; never copy raw ItemCfg.type into collection_list.type',
    'history': 'difficulty and ending values are actual clear counts, not scores; only proven victory1/2/3/6 increments, abandoned/failed run only changes points',
    'view_owner': 'existing h08_rogue_collection; render preserves incoming view_collection without a second mutable set',
    'gray_slots': 'APC local UI compatibility exposes configured real relic IDs in unlock_collection; never used as actual acquisition or win evidence',
    'adoption': 'requires both exact88305 and88309; omitted repeated means empty, scalar/unknown/duplicate/mismatched catalog fields reject; no wallet-derived claim history',
    'bounds': 'all collections/history/technology/claim IDs bounded by fixed catalogs; uint32 counters fail atomically on overflow, no history scan',
    'event_acquisition': 'new illustration facts only49 native group1 events; preserve any known legacy child IDs without reinterpreting them as49-catalog completion; run event history still tracks child branches separately',
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
    separators=(',', ':'), ensure_ascii=True).encode('ascii')).hexdigest()


def _fail(code):
    raise ValueError('rogue-outside-' + code)


def _uint(value, *, positive=False):
    return type(value) is int and int(positive) <= value <= UINT32_MAX


def _ids(values, allowed):
    if (type(values) is not list or len(values) > len(allowed)
            or any(type(value) is not int or value not in allowed for value in values)
            or len(set(values)) != len(values)):
        _fail('ids-invalid')
    return sorted(values)


def _history(rows, allowed):
    if type(rows) is not list or len(rows) > len(allowed):
        _fail('history-invalid')
    result = {}
    for row in rows:
        if (type(row) is not dict or set(row) != {'key', 'value'}
                or type(row['key']) is not int or row['key'] not in allowed
                or not _uint(row['value']) or str(row['key']) in result):
            _fail('history-invalid')
        result[str(row['key'])] = row['value']
    return result


def fresh_outside(save_id):
    try:
        parsed = UUID(save_id)
    except (TypeError, ValueError, AttributeError):
        _fail('save-id')
    if parsed.version != 4 or str(parsed) != save_id:
        _fail('save-id')
    return {'version': 1, 'save_id': save_id, 'collections': {},
            'difficulty_clears': {}, 'ending_clears': {}, 'unlocked_tech': [],
            'points': 0, 'point_claims': [], 'last_id': 0, 'legacy_active': False}


def adopt_outside(save_id, outside, points):
    state = fresh_outside(save_id)
    required = {'template_id', 'difficult', 'last_id'}
    repeated = {'collection_list', 'his_difficult', 'his_avg', 'unlock_collection',
                'view_collection', 'tree_list'}
    if (type(outside) is not dict or not required <= set(outside)
            or set(outside) - required - repeated or outside['template_id'] != TEMPLATE_ID
            or type(outside['template_id']) is not int
            or type(outside['difficult']) is not int or not 0 <= outside['difficult'] <= 4
            or not _uint(outside['last_id']) or type(points) is not dict
            or set(points) - {'template_id', 'point', 'reward_list'}
            or points.get('template_id') != TEMPLATE_ID or type(points.get('template_id')) is not int
            or not _uint(points.get('point'))):
        _fail('provider-invalid')
    _ids(outside.get('unlock_collection', []), ITEM_IDS)
    _ids(outside.get('view_collection', []), ITEM_IDS)
    rows = outside.get('collection_list', [])
    if type(rows) is not list or len(rows) > len(COLLECTION_IDS):
        _fail('collections-invalid')
    for row in rows:
        if (type(row) is not dict or set(row) - {'type', 'item_list'}
                or type(row.get('type')) is not int or row['type'] not in COLLECTION_IDS
                or str(row['type']) in state['collections']):
            _fail('collections-invalid')
        state['collections'][str(row['type'])] = _ids(row.get('item_list', []), COLLECTION_IDS[row['type']])
    state['difficulty_clears'] = _history(outside.get('his_difficult', []), frozenset(range(1, 5)))
    state['ending_clears'] = _history(outside.get('his_avg', []), frozenset(range(1, 7)))
    if type(outside.get('tree_list', [])) is not list:
        _fail('provider-invalid')
    state['unlocked_tech'] = list(progression.unlocked_nodes(outside.get('tree_list', [])))
    state['points'] = points['point']
    state['point_claims'] = _ids(points.get('reward_list', []), POINT_REWARD_IDS)
    state['last_id'] = outside['last_id']
    state['legacy_active'] = outside['difficult'] != 0
    return state


def validate_outside(state):
    if (type(state) is not dict or set(state) != _STATE_FIELDS
            or type(state['version']) is not int or state['version'] != 1
            or type(state['legacy_active']) is not bool
            or type(state['collections']) is not dict
            or type(state['difficulty_clears']) is not dict
            or type(state['ending_clears']) is not dict
            or not _uint(state['points']) or not _uint(state['last_id'])):
        _fail('state-invalid')
    for field, allowed in (('collections', COLLECTION_IDS),
                           ('difficulty_clears', range(1, 5)), ('ending_clears', range(1, 7))):
        if any(type(key) is not str or key not in {str(ident) for ident in allowed} for key in state[field]):
            _fail('state-invalid')
    for key, values in state['collections'].items():
        _ids(values, COLLECTION_IDS[int(key)])
    if any(not _uint(value) for field in ('difficulty_clears', 'ending_clears')
           for value in state[field].values()):
        _fail('state-invalid')
    _ids(state['point_claims'], POINT_REWARD_IDS)
    if type(state['unlocked_tech']) is not list:
        _fail('state-invalid')
    progression.unlocked_nodes(state['unlocked_tech'])
    wire = _render_outside(state)
    rebuilt = adopt_outside(state['save_id'], wire, _render_points(state))
    rebuilt['legacy_active'] = state['legacy_active']
    if rebuilt != state:
        _fail('state-invalid')


def _render_outside(state, incoming=None, *, current_difficulty=0):
    if not _uint(current_difficulty) or current_difficulty > 4:
        _fail('difficulty-invalid')
    incoming = {} if incoming is None else incoming
    if type(incoming) is not dict:
        _fail('incoming-invalid')
    unlocked = set(_ids(incoming.get('unlock_collection', []), ITEM_IDS)) | set(RELIC_IDS)
    for key in ('1', '3', '4'):
        unlocked.update(state['collections'].get(key, []))
    return {'template_id': TEMPLATE_ID, 'difficult': current_difficulty,
            'collection_list': [{'type': int(key), 'item_list': list(values)}
                                for key, values in sorted(state['collections'].items())],
            'his_difficult': [{'key': int(key), 'value': value}
                              for key, value in sorted(state['difficulty_clears'].items())],
            'his_avg': [{'key': int(key), 'value': value}
                        for key, value in sorted(state['ending_clears'].items())],
            'unlock_collection': sorted(unlocked),
            'view_collection': _ids(incoming.get('view_collection', []), ITEM_IDS),
            'tree_list': list(state['unlocked_tech']), 'last_id': state['last_id']}


def _render_points(state):
    return {'template_id': TEMPLATE_ID, 'point': state['points'],
            'reward_list': list(state['point_claims'])}


def render_outside(state, incoming, *, current_difficulty=0):
    """Require the current view-owner provider (explicit None for a new save)."""
    validate_outside(state)
    return _render_outside(state, incoming, current_difficulty=current_difficulty)


def render_points(state):
    validate_outside(state)
    return _render_points(state)


def maximum_difficulty(state):
    validate_outside(state)
    cleared = [int(key) for key, count in state['difficulty_clears'].items() if count > 0]
    return min(4, max(cleared, default=0) + 1)


def collect(state, item_ids=(), event_ids=()):
    """Consume typed acquisition/entered-event facts from an accepted reducer."""
    validate_outside(state)
    if (type(item_ids) not in (list, tuple) or type(event_ids) not in (list, tuple)
            or len(item_ids) > len(ITEM_IDS) or len(event_ids) > len(EVENTS)):
        _fail('facts-invalid')
    candidate = deepcopy(state)
    new_items = []
    for ident in item_ids:
        kinds = [kind for kind in (1, 3, 4) if type(ident) is int and ident in COLLECTION_IDS[kind]]
        if len(kinds) != 1:
            _fail('item-fact-invalid')
        rows = candidate['collections'].setdefault(str(kinds[0]), [])
        if ident not in rows:
            rows.append(ident)
            rows.sort()
            new_items.append(ident)
    for ident in event_ids:
        if type(ident) is not int or ident not in ILLUSTRATED_EVENT_IDS:
            _fail('event-fact-invalid')
        rows = candidate['collections'].setdefault('2', [])
        if ident not in rows:
            rows.append(ident)
            rows.sort()
    validate_outside(candidate)
    return candidate, new_items


def record_settlement(state, score, *, victory_difficulty=None, ending_id=None):
    """Apply proven lifetime effects once; the outer permanent run key dedupes."""
    validate_outside(state)
    if not _uint(score) or state['points'] > UINT32_MAX - score:
        _fail('point-overflow')
    if (victory_difficulty is None) != (ending_id is None):
        _fail('victory-invalid')
    candidate = deepcopy(state)
    if victory_difficulty is not None:
        if (type(victory_difficulty) is not int or not 1 <= victory_difficulty <= 4
                or type(ending_id) is not int or ending_id not in VICTORY_ENDINGS):
            _fail('victory-invalid')
        for field, ident in (('difficulty_clears', victory_difficulty), ('ending_clears', ending_id)):
            previous = candidate[field].get(str(ident), 0)
            if previous == UINT32_MAX:
                _fail('history-overflow')
            candidate[field][str(ident)] = previous + 1
        endings = candidate['collections'].setdefault('5', [])
        if ending_id not in endings:
            endings.append(ending_id)
            endings.sort()
    candidate['points'] += score
    candidate['legacy_active'] = False
    validate_outside(candidate)
    return candidate
