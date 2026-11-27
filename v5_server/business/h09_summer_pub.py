"""Fixed-client SummerPub progression over the existing sc_89011 provider."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass

from .h09_summer_pub_data import ACTIVITY_ID, BALLS, BATTLES, COOKS, LEVELS

REAL_LEVELS = {row['stages'][0]: level for level, row in LEVELS.items() if row['type'] == 1}
ILLUSTRATIONS = frozenset(i for ball in BALLS.values() for i in ball['illustrations'])
REQUEST_FIELDS = {89002: {'activity_id', 'stage_id', 'sub_stage_id', 'result', 'illustrated'},
                  89004: {'activity_id', 'ill_id'}, 89006: {'activity_id', 'stage_id', 'stage'},
                  89008: {'activity_id'}}


class SummerPubError(ValueError):
    pass


@dataclass(frozen=True)
class Transition:
    provider: dict
    first_clear: int | None = None

    @property
    def rewards(self):
        return () if self.first_clear is None else tuple(tuple(r) for r in LEVELS[self.first_clear]['rewards'])


def _integer(value, allowed):
    if type(value) is not int or value not in allowed:
        raise SummerPubError('summer-pub-id-or-state-invalid')
    return value


def _set_state(rows, key, ident, field, value):
    for row in rows:
        if row[key] == ident:
            row[field] = value
            return
    rows.append({key: ident, field: value})
    rows.sort(key=lambda row: row[key])


def _rows(provider, name, key, allowed, field):
    rows = provider.get(name, [])
    if type(rows) is not list or len(rows) > len(allowed):
        raise SummerPubError('summer-pub-rows-invalid')
    seen = set()
    for row in rows:
        if type(row) is not dict:
            raise SummerPubError('summer-pub-field-invalid')
        ident = _integer(row.get(key), allowed)
        _integer(row.get(field), (1, 2))
        if ident in seen:
            raise SummerPubError('summer-pub-duplicate-row')
        seen.add(ident)
    return rows


def validate_provider(provider):
    if type(provider) is not dict:
        raise SummerPubError('summer-pub-provider-invalid')
    _integer(provider.get('time_state'), (1, 2))
    for name, allowed in (('stage_list', BALLS), ('battle_stage_list', REAL_LEVELS.values())):
        values = provider.get(name, [])
        if type(values) is not list or len(values) > len(allowed):
            raise SummerPubError('summer-pub-stage-list-invalid')
        if len({_integer(i, allowed) for i in values}) != len(values):
            raise SummerPubError('summer-pub-duplicate-stage')
    _rows(provider, 'cook_stage_list', 'stage_id', COOKS, 'state')
    _rows(provider, 'illustrated', 'illustrated_id', ILLUSTRATIONS, 'view_state')


def passed(provider, level):
    row = LEVELS[level]
    stage = row['stages'][0]
    if row['type'] == 1:
        return level in provider.get('battle_stage_list', ())
    if row['type'] == 2:
        return stage in provider.get('stage_list', ())
    return any(r['stage_id'] == stage and r['state'] == 2 for r in provider.get('cook_stage_list', ()))


def _unlocked(provider, level):
    prior = LEVELS[level]['prev_id']
    return not prior or passed(provider, prior)


def battle_entry(provider, dest, activity, *, story):
    validate_provider(provider)
    if type(dest) is not int:
        raise SummerPubError('summer-pub-destination-invalid')
    level = REAL_LEVELS.get(dest, dest)
    _integer(level, REAL_LEVELS.values())
    _integer(activity, (0, ACTIVITY_ID) if story else (ACTIVITY_ID,))
    stage = LEVELS[level]['stages'][0]
    if (BATTLES[stage]['tag'] == 2) != story or not _unlocked(provider, level):
        raise SummerPubError('summer-pub-battle-unavailable')
    return level


def finish_battle(provider, dest, activity, result, *, story):
    level = battle_entry(provider, dest, activity, story=story)
    _integer(result, (1, 2, 3))
    if result != 1 or passed(provider, level):
        return Transition(provider)
    updated = deepcopy(provider)
    updated['battle_stage_list'] = sorted([*updated.get('battle_stage_list', ()), level])
    return Transition(updated, level)


def transition(provider, command, request):
    validate_provider(provider)
    if (command not in REQUEST_FIELDS or type(request) is not dict
            or set(request) - REQUEST_FIELDS[command]):
        raise SummerPubError('summer-pub-request-invalid')
    _integer(request.get('activity_id'), (ACTIVITY_ID,))
    if command == 89008:
        return Transition(dict(provider, time_state=3 - provider['time_state']))
    if command == 89004:
        ident = _integer(request.get('ill_id'), ILLUSTRATIONS)
        entry = next((r for r in provider.get('illustrated', ()) if r['illustrated_id'] == ident), None)
        if entry is None:
            raise SummerPubError('summer-pub-illustration-locked')
        if entry['view_state'] == 2:
            return Transition(provider)
        updated = deepcopy(provider)
        _set_state(updated['illustrated'], 'illustrated_id', ident, 'view_state', 2)
        return Transition(updated)
    if command == 89006:
        dish = _integer(request.get('stage_id'), COOKS)
        state = _integer(request.get('stage'), (1, 2))
        for level in COOKS[dish]['unlocked_by_level']:
            own_level = LEVELS[level]['type'] == 0 and dish in LEVELS[level]['stages']
            if not (_unlocked(provider, level) if own_level else passed(provider, level)):
                raise SummerPubError('summer-pub-cook-locked')
        old = next((r['state'] for r in provider.get('cook_stage_list', ()) if r['stage_id'] == dish), 0)
        if state < old:
            raise SummerPubError('summer-pub-cook-backwards')
        if state == old:
            return Transition(provider)
        updated = deepcopy(provider)
        _set_state(updated.setdefault('cook_stage_list', []), 'stage_id', dish, 'state', state)
        return Transition(updated)
    level = _integer(request.get('stage_id'), LEVELS)
    cfg = LEVELS[level]
    if cfg['type'] != 2 or not _unlocked(provider, level):
        raise SummerPubError('summer-pub-pinball-locked')
    stage = _integer(request.get('sub_stage_id'), cfg['stages'])
    result = _integer(request.get('result'), (1, 2))
    if stage != cfg['stages'][0] and not passed(provider, level):
        raise SummerPubError('summer-pub-pinball-hard-locked')
    illustrated = request.get('illustrated', [])
    allowed = BALLS[stage]['illustrations']
    if type(illustrated) is not list or any(type(i) is not int or i not in allowed for i in illustrated):
        raise SummerPubError('summer-pub-illustration-invalid')
    if result != 1:
        return Transition(provider)
    first = level if stage == cfg['stages'][0] and not passed(provider, level) else None
    known = {r['illustrated_id'] for r in provider.get('illustrated', ())}
    additions = sorted(set(illustrated) - known)
    if stage in provider.get('stage_list', ()) and not additions:
        return Transition(provider)
    updated = deepcopy(provider)
    updated['stage_list'] = sorted({*updated.get('stage_list', ()), stage})
    if additions:
        rows = updated.setdefault('illustrated', [])
        for ident in additions:
            _set_state(rows, 'illustrated_id', ident, 'view_state', 1)
    return Transition(updated, first)
