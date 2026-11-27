"""Pure shared-owner projection for the finite RogueTeam task snapshots.

The mode owns accepted facts; this module only derives bounded progress rows
for the existing H07 task and H08 achievement owners. It never claims rewards
or changes ownership flags.
"""
from copy import deepcopy
from hashlib import sha256
import json

from . import h09_rogueteam_task_data as catalog
from . import h09_rogueteam_task_rules as task_rules


UINT32_MAX = task_rules.UINT32_MAX
_TASK_FIELDS = frozenset(('id', 'progress', 'complete_flag', 'expired_timestamp'))
_ACHIEVEMENT_FIELDS = frozenset(('id', 'progress', 'complete_flag', 'achieve_time'))
_TASK_IDS = frozenset(catalog.TASK_IDS)
_ACHIEVEMENT_IDS = frozenset(catalog.ACHIEVEMENT_IDS)


RULES_DOCUMENT = {
    'version': 1,
    'kind': 'rogueteam-shared-progress-v1',
    'task_data_sha256': catalog.DATA_SHA256,
    'task_rules_sha256': task_rules.RULES_SHA256,
    'catalog_counts': {'tasks': len(_TASK_IDS), 'achievements': len(_ACHIEVEMENT_IDS)},
    'task_rows': {
        'input': 'at most 77 exact four-field rows whose IDs are unique members of the RogueTeam task catalog',
        'fresh': 'must be exact bool; True may add missing catalog rows at progress=0, complete_flag=0, expiry=0; False leaves missing rows unknown',
        'update': 'reuse evaluate_tasks; for existing unclaimed unexpired rows set max(old progress, min(native need, derived)); preserve claimed and expired rows byte-for-value',
        'ordering': 'return detached rows sorted by catalog ID; only existing rows are returned when fresh=False',
        'side_effects': 'no complete flag changes, claims, grants, or reward effects',
    },
    'achievement_rows': {
        'input': 'at most 23 exact four-field rows whose IDs are unique members of the RogueTeam achievement catalog',
        'update': 'reuse evaluate_achievements; only its 17 trusted IDs may advance; preserve every nonzero complete_flag row; use monotonic progress and stamp now only when a changed progress first reaches native need',
        'missing': 'create only a trusted row with derived progress > 0; new rows have complete_flag=0',
        'passive_300011': 'the six tactic-kill rows are never inferred, changed, or created',
        'ordering': 'return detached existing/new catalog rows sorted by ID; missing zero-progress rows remain absent',
        'side_effects': 'no complete flag changes, claims, grants, or reward effects',
    },
    'bounds': 'now is a positive exact uint32; row fields are exact uint32 values except task complete_flag is 0/1; booleans are never integers',
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(',', ':'), ensure_ascii=True,
).encode('ascii')).hexdigest()


def _fail(code):
    raise ValueError('rogueteam-shared-progress-' + code)


def _uint(value):
    return type(value) is int and 0 <= value <= UINT32_MAX


def _validate_now(now):
    if type(now) is not int or not 1 <= now <= UINT32_MAX:
        _fail('timestamp-invalid')


def _task_rows(rows):
    if type(rows) is not list or len(rows) > len(_TASK_IDS):
        _fail('task-rows-invalid')
    by_id = {}
    for row in rows:
        if type(row) is not dict or set(row) != _TASK_FIELDS:
            _fail('task-row-invalid')
        ident = row['id']
        if (not _uint(ident) or ident not in _TASK_IDS
                or not _uint(row['progress'])
                or type(row['complete_flag']) is not int
                or row['complete_flag'] not in (0, 1)
                or not _uint(row['expired_timestamp'])):
            _fail('task-row-invalid')
        if ident in by_id:
            _fail('task-row-duplicate')
        by_id[ident] = deepcopy(row)
    return by_id


def _achievement_rows(rows):
    if type(rows) is not list or len(rows) > len(_ACHIEVEMENT_IDS):
        _fail('achievement-rows-invalid')
    by_id = {}
    for row in rows:
        if type(row) is not dict or set(row) != _ACHIEVEMENT_FIELDS:
            _fail('achievement-row-invalid')
        ident = row['id']
        if (not _uint(ident) or ident not in _ACHIEVEMENT_IDS
                or not _uint(row['progress'])
                or not _uint(row['complete_flag'])
                or not _uint(row['achieve_time'])):
            _fail('achievement-row-invalid')
        if ident in by_id:
            _fail('achievement-row-duplicate')
        by_id[ident] = deepcopy(row)
    return by_id


def project_tasks(outside, stats, rows, now, *, fresh=False):
    """Return detached, sorted RogueTeam task rows projected from accepted facts."""
    _validate_now(now)
    if type(fresh) is not bool:
        _fail('fresh-policy-invalid')
    current = _task_rows(rows)
    derived = task_rules.evaluate_tasks(outside, stats, rows)
    projected = {}
    for ident in catalog.TASK_IDS:
        row = current.get(ident)
        if row is None:
            if not fresh:
                continue
            row = {
                'id': ident,
                'progress': 0,
                'complete_flag': 0,
                'expired_timestamp': 0,
            }
        if (row['complete_flag'] == 0
                and not (row['expired_timestamp'] != 0 and now > row['expired_timestamp'])):
            need = catalog.get_task(ident)['need']
            row['progress'] = max(row['progress'], min(need, derived[ident]))
        projected[ident] = row
    return [deepcopy(projected[ident]) for ident in sorted(projected)]


def project_achievements(outside, stats, rows, now):
    """Return detached, sorted RogueTeam achievements projected from trusted facts."""
    _validate_now(now)
    current = _achievement_rows(rows)
    derived = task_rules.evaluate_achievements(outside, stats)
    projected = deepcopy(current)
    for ident, value in derived.items():
        row = projected.get(ident)
        if row is None:
            if value == 0:
                continue
            row = {
                'id': ident,
                'progress': 0,
                'complete_flag': 0,
                'achieve_time': 0,
            }
            projected[ident] = row
        if row['complete_flag'] != 0:
            continue
        next_progress = max(row['progress'], value)
        if next_progress > row['progress']:
            row['progress'] = next_progress
            if (next_progress >= catalog.get_achievement(ident)['need']
                    and row['achieve_time'] == 0):
                row['achieve_time'] = now
    return [deepcopy(projected[ident]) for ident in sorted(projected)]


__all__ = ('RULES_DOCUMENT', 'RULES_SHA256', 'project_achievements', 'project_tasks')
