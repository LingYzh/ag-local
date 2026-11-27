"""Native teaching lower bounds; current progress only, never reward ownership."""
from copy import deepcopy
from hashlib import sha256
import json

from . import h09_newbie_task_data as native
from . import h09_teaching_progress as progress

TASKS = {row['id']: row for row in native.TASKS
         if row['condition'] == 406 and row['additional_parameter'] == [0]
         or row['condition'] == 405 and row['additional_parameter'] == [402]}
TASK_IDS = frozenset(TASKS)
RULES_DOCUMENT = {
    'version': 1, 'native_tasks': native.DATA_SHA256,
    'teaching_progress': progress.RULES_SHA256,
    '405_chapter402': 'sum current positive native base teaching clear_times; no sweep or orphan',
    '406': 'distinct exact native hero owners with positive own tutorial clear_times',
    'unknown': 'missing progress provider gives no lower bound; never synthesize a claim',
    'rows': 'only existing unclaimed unexpired rows; preserve larger prior progress',
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
    separators=(',', ':')).encode('ascii')).hexdigest()
_FIELDS = frozenset(('id', 'progress', 'complete_flag', 'expired_timestamp'))


def lower_bounds(values):
    if type(values) is not dict:
        raise ValueError('teaching-task-values-invalid')
    base = progress.validate_provider(47001, values.get(47001))
    base_count = None if base is None else sum(row['clear_times']
        for row in base['base_stage_list'] if row['id'] in progress.BASE_IDS)
    hero_count = progress.completed_hero_count(values.get(47003))
    bounds = {}
    for ident, row in TASKS.items():
        count = base_count if row['condition'] == 405 else hero_count
        if count is not None:
            bounds[ident] = min(row['need'], count)
    return bounds


def project_rows(values, rows, now):
    if (type(rows) is not list or len(rows) > len(TASK_IDS)
            or type(now) is not int or not 1 <= now <= 0xffffffff):
        raise ValueError('teaching-task-context-invalid')
    bounds, result, seen = lower_bounds(values), [], set()
    for row in rows:
        if (type(row) is not dict or set(row) != _FIELDS
                or any(type(row[field]) is not int for field in _FIELDS)
                or row['id'] not in TASK_IDS or row['id'] in seen
                or not 0 <= row['progress'] <= 0xffffffff or row['complete_flag'] not in (0, 1)
                or not 0 <= row['expired_timestamp'] <= 0xffffffff):
            raise ValueError('teaching-task-row-invalid')
        seen.add(row['id'])
        item = deepcopy(row)
        if not item['complete_flag'] and (not item['expired_timestamp'] or now <= item['expired_timestamp']):
            item['progress'] = max(item['progress'], bounds.get(item['id'], 0))
        result.append(item)
    return result
