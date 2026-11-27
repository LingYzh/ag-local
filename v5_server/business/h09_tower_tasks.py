"""Finite Tower lower bounds; no task creation, claims or lifetime replay."""
from copy import deepcopy
from hashlib import sha256
import json

from . import h09_tower as engine
from . import h09_tower_data as data
from . import h09_newbie_task_data as native

TASKS = {row['id']: row for row in native.TASKS if row['condition'] in (440, 442)}
TASK_IDS = frozenset(TASKS)
_SECTIONS = {area: tuple(data.get_area(area)['section_id_list']) for area in data.AREA_IDS}
_DUMMY_SAVE = '00000000-0000-4000-8000-000000000000'
RULES_DOCUMENT = {
    'version': 1, 'tower_data': data.DATA_SHA256, 'engine': engine.RULES_SHA256,
    'native_tasks': native.DATA_SHA256,
    '440': 'sum validated own-area cleared prefix lengths; existing larger counts preserved',
    '442': 'native area and stage membership; current area frontier reaches target index',
    'unknown': 'missing provider yields no facts; explicit stage0 proves no clear',
    'rewards': 'none; original Task owner only, claimed and expired rows unchanged',
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
    separators=(',', ':')).encode('ascii')).hexdigest()
_FIELDS = frozenset(('id', 'progress', 'complete_flag', 'expired_timestamp'))
for _row in TASKS.values():
    _param = _row['additional_parameter']
    if _row['condition'] == 440:
        if _param != [0]:
            raise ValueError('tower-task-count-parameter-drift')
    elif (type(_param) is not list or len(_param) != 2 or _param[0] not in _SECTIONS
            or _param[1] not in _SECTIONS[_param[0]]):
        raise ValueError('tower-task-frontier-parameter-drift')


def lower_bounds(provider):
    if provider is None:
        return {}
    state = engine.init('captured', provider, save_id=_DUMMY_SAVE, last_time=0)
    frontiers = state['frontiers']
    lengths = {int(area): 0 if stage == 0 else _SECTIONS[int(area)].index(stage) + 1
               for area, stage in frontiers.items()}
    total = sum(lengths.values())
    result = {}
    for ident, row in TASKS.items():
        if row['condition'] == 440:
            result[ident] = total
        else:
            area, stage = row['additional_parameter']
            result[ident] = int(lengths.get(area, 0) > _SECTIONS[area].index(stage))
    return result


def project_rows(provider, rows, now):
    if type(rows) is not list or len(rows) > len(TASK_IDS) or type(now) is not int or not 1 <= now <= 0xffffffff:
        raise ValueError('tower-task-context-invalid')
    bounds, result, seen = lower_bounds(provider), [], set()
    for row in rows:
        if (type(row) is not dict or set(row) != _FIELDS
                or any(type(row[k]) is not int for k in _FIELDS)
                or row['id'] not in TASK_IDS or row['id'] in seen
                or not 0 <= row['progress'] <= 0xffffffff or row['complete_flag'] not in (0, 1)
                or not 0 <= row['expired_timestamp'] <= 0xffffffff):
            raise ValueError('tower-task-row-invalid')
        seen.add(row['id'])
        item = deepcopy(row)
        if not item['complete_flag'] and (not item['expired_timestamp'] or now <= item['expired_timestamp']):
            item['progress'] = max(item['progress'], min(TASKS[item['id']]['need'], bounds.get(item['id'], 0)))
        result.append(item)
    return result
