"""Finite native teaching progress helpers for the existing progress owner.

No runtime route, reward writer, clock or history access lives here. Missing
inherited providers remain unknown; only a caller-proven fresh baseline is zero.
"""
from copy import deepcopy
from hashlib import sha256
import json

from . import h09_teaching_data as data

BASE = 47001
HERO = 47003
_UINT32_MAX = 0xffffffff
_MEMBERS = {ident: data.get_stage(ident) for ident in data.STAGE_IDS
            if data.get_stage(ident)['chapter_membership']['status'] == 'member'}
BASE_IDS = frozenset(ident for ident, row in _MEMBERS.items() if row['type'] == 12)
HERO_IDS = frozenset(ident for ident, row in _MEMBERS.items() if row['type'] == 13)
MEMBER_IDS = BASE_IDS | HERO_IDS
_HERO_STAGES = {}
for _ident in sorted(HERO_IDS):
    _HERO_STAGES.setdefault(_MEMBERS[_ident]['owner_id'], []).append(_ident)
RULES_DOCUMENT = {
    'version': 1, 'data_sha256': data.DATA_SHA256,
    'members': {'base': sorted(BASE_IDS), 'hero': sorted(HERO_IDS)},
    'unknown': 'missing inherited provider is unknown; trusted fresh zero only',
    'existing': 'retain unknown existing rows; missing member within valid provider is zero',
    'count': 'accepted wins increment uint32; distinct positive native hero owners for406',
    'drops': 'exact guaranteed native currency first drops only; repeat none',
    'owner': 'original h08_hero_trial; helper never writes or grants',
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
    separators=(',', ':')).encode('ascii')).hexdigest()


def _fail(code):
    raise ValueError('teaching-progress-' + code)


def _uint(value, *, positive=False):
    return type(value) is int and int(positive) <= value <= _UINT32_MAX


def stage_plan(stage_id):
    if not _uint(stage_id, positive=True) or stage_id not in _MEMBERS:
        _fail('stage-not-member')
    row = _MEMBERS[stage_id]
    drops = row['rewards']
    if (type(drops) is not list or not drops or any(type(r) is not list or len(r) != 3
            or not _uint(r[0], positive=True) or not _uint(r[1], positive=True)
            or type(r[2]) is not int or r[2] != 100 for r in drops)
            or any(r[0] not in (1, 2) for r in drops)):
        _fail('drop-contract-drift')
    return {'stage_id': stage_id, 'type': row['type'],
            'chapter_id': row['chapter_membership']['chapter_ids'][0],
            'owner_id': row['owner_id'],
            'rewards': [{'id': r[0], 'num': r[1]} for r in drops]}


def _stages(rows):
    if type(rows) is not list:
        _fail('stage-rows-invalid')
    seen = set()
    for row in rows:
        if (type(row) is not dict or set(row) != {'id', 'clear_times'}
                or not _uint(row['id'], positive=True) or row['id'] in seen
                or not _uint(row['clear_times'])):
            _fail('stage-row-invalid')
        seen.add(row['id'])
    return deepcopy(rows)


def validate_provider(command, provider):
    if type(command) is not int or command not in (BASE, HERO):
        _fail('provider-command-invalid')
    if provider is None:
        return None
    field = 'base_stage_list' if command == BASE else 'hero_teaching_list'
    if type(provider) is not dict or set(provider) - {field}:
        _fail('provider-fields-invalid')
    rows = provider.get(field, [])  # Empty repeated fields are absent on wire.
    if command == BASE:
        return {field: _stages(rows)}
    if type(rows) is not list:
        _fail('hero-rows-invalid')
    result, seen = [], set()
    for row in rows:
        if (type(row) is not dict or set(row) - {'hero_id', 'stage_list'}
                or not _uint(row.get('hero_id'), positive=True) or row['hero_id'] in seen):
            _fail('hero-row-invalid')
        seen.add(row['hero_id'])
        result.append({'hero_id': row['hero_id'], 'stage_list': _stages(row.get('stage_list', []))})
    return {field: result}


def fresh_providers():
    return {BASE: {'base_stage_list': [{'id': ident, 'clear_times': 0} for ident in sorted(BASE_IDS)]},
            HERO: {'hero_teaching_list': [{'hero_id': owner, 'stage_list': [
                {'id': ident, 'clear_times': 0} for ident in ids]}
                for owner, ids in sorted(_HERO_STAGES.items())]}}


def _current(plan, values, fresh):
    if type(values) is not dict or type(fresh) is not bool:
        _fail('context-invalid')
    command = BASE if plan['type'] == 12 else HERO
    provider = validate_provider(command, values.get(command))
    if provider is None:
        if not fresh:
            return command, None, None
        provider = fresh_providers()[command]
    if command == BASE:
        stages = provider['base_stage_list']
    else:
        owner = next((row for row in provider['hero_teaching_list']
                      if row['hero_id'] == plan['owner_id']), None)
        stages = [] if owner is None else owner['stage_list']
    count = next((row['clear_times'] for row in stages if row['id'] == plan['stage_id']), 0)
    return command, provider, count


def clear_times(stage_id, values, *, fresh=False):
    return _current(stage_plan(stage_id), values, fresh)[2]


def apply_win(stage_id, values, *, fresh=False):
    plan = stage_plan(stage_id)
    command, provider, count = _current(plan, values, fresh)
    if count is None:
        _fail('inherited-progress-unknown')
    if count == _UINT32_MAX:
        _fail('clear-count-overflow')
    if command == BASE:
        rows = provider['base_stage_list']
    else:
        owner = next((row for row in provider['hero_teaching_list']
                      if row['hero_id'] == plan['owner_id']), None)
        if owner is None:
            owner = {'hero_id': plan['owner_id'], 'stage_list': []}
            provider['hero_teaching_list'].append(owner)
        rows = owner['stage_list']
    row = next((r for r in rows if r['id'] == stage_id), None)
    if row is None:
        rows.append({'id': stage_id, 'clear_times': count + 1})
    else:
        row['clear_times'] = count + 1
    return {'command': command, 'provider': provider, 'clear_times': count + 1,
            'first': count == 0, 'rewards': deepcopy(plan['rewards']) if count == 0 else []}


def completed_hero_count(provider):
    provider = validate_provider(HERO, provider)
    if provider is None:
        return None
    return sum(any(row['id'] in _HERO_STAGES.get(owner['hero_id'], ())
                   and row['clear_times'] > 0 for row in owner['stage_list'])
               for owner in provider['hero_teaching_list'])


__all__ = ['BASE', 'HERO', 'BASE_IDS', 'HERO_IDS', 'MEMBER_IDS', 'RULES_DOCUMENT',
           'RULES_SHA256', 'stage_plan', 'validate_provider', 'fresh_providers',
           'clear_times', 'apply_win', 'completed_hero_count']
