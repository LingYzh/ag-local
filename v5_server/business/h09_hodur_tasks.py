"""Four native resident tasks, owned and awarded by the original Task owner."""
from copy import deepcopy
from hashlib import sha256
import json

from . import h09_hodur as engine
from . import h09_hodur_data as data

TASKS = {row['id']: row for row in data.get_resident_tasks()}
TASK_IDS = frozenset(TASKS)
if TASK_IDS != frozenset((60529, 60530, 60531, 60532)):
    raise ValueError('hodur-task-catalog-drift')
for _row in TASKS.values():
    if (_row['condition'] != 400004 or _row['need'] != 1 or _row['type'] != 211
            or _row['activity_id'] != 0 or len(_row['additional_parameter']) != 1
            or _row['unlock_condition'] != [30, 100]):
        raise ValueError('hodur-task-rule-drift')

RULES_DOCUMENT = {
    'version': 1,
    'data_sha256': data.DATA_SHA256,
    'engine_rules_sha256': engine.RULES_SHA256,
    'task_ids': sorted(TASK_IDS),
    'native_rows': TASKS,
    'facts': 'validated_normal_historical_stage_key_presence; reset_result0_retains_history',
    'fresh': 'only_verified_new_account_may_create_zero_rows_with_native_inclusive_level30_to100',
    'inherited': 'only_existing_rows; missing_claim_history_stays_unknown',
    'progress': 'max_existing_progress_and_actual_lower_bound; preserve_claimed_expired_rows',
    'rewards': 'none_here; original_Task_claim_and_permanent_receipts_only',
    'limited_tasks': 'absent_native_rows_never_synthesized',
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
    separators=(',', ':'), ensure_ascii=True, allow_nan=False).encode('ascii')).hexdigest()
_FIELDS = frozenset(('id', 'progress', 'complete_flag', 'expired_timestamp'))


def lower_bounds(state):
    if state is None:
        return {}
    engine.validate(state)
    historical = {int(stage) for record in state['normal'].values()
                  for stage in record['clears']}
    return {ident: int(row['additional_parameter'][0] in historical)
            for ident, row in TASKS.items()}


def project_tasks(state, rows, now, *, fresh, user_level):
    if (type(rows) is not list or len(rows) > len(TASK_IDS) or type(fresh) is not bool
            or type(now) is not int or not 1 <= now <= 0xffffffff
            or type(user_level) is not int or not 1 <= user_level <= 100):
        raise ValueError('hodur-task-context-invalid')
    found = {}
    for row in rows:
        if (type(row) is not dict or set(row) != _FIELDS
                or any(type(row[key]) is not int for key in _FIELDS)
                or row['id'] not in TASK_IDS or row['id'] in found
                or not 0 <= row['progress'] <= 0xffffffff or row['complete_flag'] not in (0, 1)
                or not 0 <= row['expired_timestamp'] <= 0xffffffff):
            raise ValueError('hodur-task-row-invalid')
        found[row['id']] = deepcopy(row)
    bounds = lower_bounds(state)
    if state is not None and now < state['last_time']:
        raise ValueError('hodur-task-time-rollback')
    for ident in sorted(TASK_IDS):
        task = TASKS[ident]
        row = found.get(ident)
        if row is None:
            minimum, maximum = task['unlock_condition']
            if not fresh or not minimum <= user_level <= maximum:
                continue
            row = found[ident] = {'id': ident, 'progress': 0, 'complete_flag': 0,
                                  'expired_timestamp': 0}
        if row['complete_flag'] or row['expired_timestamp'] and now > row['expired_timestamp']:
            continue
        row['progress'] = max(row['progress'], bounds.get(ident, 0))
    return [found[ident] for ident in sorted(found)]


def claimable(ident):
    return type(ident) is int and ident in TASK_IDS
