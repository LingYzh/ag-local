"""Bounded version-two Rogue state; no storage or history traversal.

Version one remains the closed outside-only DTO owned by ``intents``.  An
explicit run mutation adopts its proved lower bounds into version two.  Reads
must never call adoption or retire an opaque legacy run.
"""
from copy import deepcopy
from hashlib import sha256
import json

from . import h09_rogueteam as engine
from . import h09_rogueteam_outside as outside
from . import h09_rogueteam_task_rules as tasks
from . import h09_rogueteam_active as active_rules

UINT32_MAX = 0xffffffff
UINT64_MAX = (1 << 64) - 1
MAX_VALUE = 0x7fffffff
STATE_FIELDS = frozenset((
    'version', 'save_id', 'revision', 'last_time', 'outside', 'metadata',
    'new_items', 'recent_report', 'stats',
))
METADATA_FIELDS = frozenset(('_next_run', 'single_cast_max', 'active'))
REPORT_FIELDS = frozenset((
    'run_id', 'report', 'point_delta', 'ending_id', 'victory_difficulty', 'items',
))
WIRE_REPORT_FIELDS = frozenset((
    'result', 'end_info_list', 'collection_list', 'unlock_collection', 'total_time',
))
SCORE_KEYS = (1, 2, 3, 4, 5, 6, 7, 8, 100, 101)
RUN_RECEIPT_NAMESPACE = 'rogueteam-run-v1'


def _fail(code):
    raise ValueError('rogue-run-state-' + code)


def _uint(value, maximum=UINT32_MAX, *, positive=False):
    return type(value) is int and int(positive) <= value <= maximum


def receipt_key(save_id, run_id):
    """The family is not part of SQLite's global key; namespace it explicitly."""
    if not engine._save_id(save_id) or not _uint(run_id, UINT64_MAX - 1, positive=True):
        _fail('receipt-identity-invalid')
    return [RUN_RECEIPT_NAMESPACE, save_id, outside.TEMPLATE_ID, run_id]


def _items_for_score(score):
    return [{'id': ident, 'num': amount}
            for ident, amount in ((70, score * 6 // 1000), (71, score // 1000))
            if amount > 0]


def validate_recent(recent, state):
    """Check the bounded report, including exact positive economic effects."""
    if recent is None:
        return
    if (type(recent) is not dict or set(recent) != REPORT_FIELDS
            or not _uint(recent['run_id'], UINT64_MAX - 1, positive=True)
            or recent['run_id'] >= state['metadata']['_next_run']
            or not _uint(recent['point_delta'])
            or type(recent['ending_id']) is not int
            or recent['ending_id'] not in (1, 2, 3, 4, 6)):
        _fail('recent-invalid')
    difficulty = recent['victory_difficulty']
    if recent['ending_id'] == 4:
        if difficulty is not None:
            _fail('recent-victory-invalid')
    elif type(difficulty) is not int or not 1 <= difficulty <= 4:
        _fail('recent-victory-invalid')
    report = recent['report']
    if (type(report) is not dict or set(report) != WIRE_REPORT_FIELDS
            or type(report['result']) is not int or report['result'] != 0
            or not _uint(report['total_time'], positive=True)
            or type(report['end_info_list']) is not list
            or len(report['end_info_list']) != len(SCORE_KEYS)):
        _fail('report-invalid')
    for row, key in zip(report['end_info_list'], SCORE_KEYS):
        if (type(row) is not dict or set(row) != {'key', 'value'}
                or type(row['key']) is not int or row['key'] != key
                or not _uint(row['value'])):
            _fail('report-score-invalid')
    score = report['end_info_list'][-1]['value']
    if score != recent['point_delta'] or state['outside']['points'] < score:
        _fail('report-points-invalid')
    expected_items = _items_for_score(score)
    if (type(recent['items']) is not list
            or any(type(row) is not dict or set(row) != {'id', 'num'}
                   or not _uint(row['id'], positive=True)
                   or not _uint(row['num'], MAX_VALUE, positive=True)
                   for row in recent['items'])
            or recent['items'] != expected_items):
        _fail('report-items-invalid')
    collection = {}
    rows = report['collection_list']
    if type(rows) is not list or len(rows) > 5:
        _fail('report-collection-invalid')
    for row in rows:
        if (type(row) is not dict or set(row) != {'type', 'item_list'}
                or type(row['type']) is not int or row['type'] not in (1, 2, 3, 4, 5)
                or row['type'] in collection or type(row['item_list']) is not list
                or len(row['item_list']) > len(outside.COLLECTION_IDS[row['type']])
                or any(type(ident) is not int or ident not in outside.COLLECTION_IDS[row['type']]
                       for ident in row['item_list'])
                or row['item_list'] != sorted(set(row['item_list']))
                or not set(row['item_list']) <= set(state['outside']['collections'].get(str(row['type']), ()))):
            _fail('report-collection-invalid')
        collection[row['type']] = row['item_list']
    if list(collection) != sorted(collection):
        _fail('report-collection-invalid')
    engine._validate_settlement_collection(collection, report['unlock_collection'])


def validate_state(state):
    """Validate only the current version-two DTO; never coerce legacy data."""
    if (type(state) is not dict or set(state) != STATE_FIELDS
            or type(state['version']) is not int or state['version'] != 2
            or not engine._save_id(state['save_id'])
            or not _uint(state['revision'], UINT64_MAX)
            or not _uint(state['last_time'], positive=True)):
        _fail('shape-invalid')
    outside.validate_outside(state['outside'])
    if state['outside']['save_id'] != state['save_id']:
        _fail('save-mismatch')
    metadata = state['metadata']
    if (type(metadata) is not dict or set(metadata) != METADATA_FIELDS
            or not _uint(metadata['_next_run'], UINT64_MAX, positive=True)
            or not _uint(metadata['single_cast_max'], MAX_VALUE)):
        _fail('metadata-invalid')
    tasks.validate_stats(state['stats'])
    if state['stats']['single_cast_max'] < metadata['single_cast_max']:
        _fail('stats-maximum-invalid')
    validate_recent(state['recent_report'], state)
    active = metadata['active']
    if active is not None:
        from .h09_rogueteam_active import validate_active
        validate_active(active)
        if (active['save_id'] != state['save_id']
                or active['run_id'] != metadata['_next_run'] - 1
                or state['outside']['legacy_active']
                or active['started_at'] > state['last_time']
                or state['stats']['single_cast_max'] < active['single_cast_max']):
            _fail('active-owner-invalid')
        if (state['recent_report'] is not None
                and state['recent_report']['run_id'] >= active['run_id']):
            _fail('active-report-overlap')
    new_items = state['new_items']
    known = {ident for kind in ('1', '3', '4')
             for ident in state['outside']['collections'].get(kind, ())}
    if (type(new_items) is not list or len(new_items) > len(outside.ITEM_IDS)
            or any(type(ident) is not int or ident not in known for ident in new_items)
            or len(set(new_items)) != len(new_items)):
        _fail('new-items-invalid')


def upgrade(state, task_rows, achievement_rows):
    """Adopt proved snapshot bounds on an explicit mutation; not a read hook."""
    if type(state) is dict and type(state.get('version')) is int and state['version'] == 2:
        validate_state(state)
        return deepcopy(state)
    from .h09_rogueteam_intents import validate_legacy_state as validate_v1
    validate_v1(state)
    adopted = deepcopy(state)
    adopted['version'] = 2
    adopted['stats'] = tasks.adopt_stats(adopted['outside'], task_rows, achievement_rows)
    adopted['metadata']['single_cast_max'] = adopted['stats']['single_cast_max']
    validate_state(adopted)
    return adopted


def settlement_record(run_id, report, effects, *, victory_difficulty=None):
    """Build the exact bounded report.  The caller still owns validation/CAS."""
    return {
        'run_id': run_id,
        'report': deepcopy(report),
        'point_delta': effects['point_delta'],
        'ending_id': effects['ending_id'],
        'victory_difficulty': victory_difficulty,
        'items': _items_for_score(effects['point_delta']),
    }


def receipt_spec(state):
    """An exact permanent report key from a validated committed candidate."""
    validate_state(state)
    recent = state['recent_report']
    if recent is None:
        _fail('recent-required')
    return {
        'family': 'rogueteam_run',
        'key': receipt_key(state['save_id'], recent['run_id']),
        'input': {
            'save_id': state['save_id'], 'template_id': outside.TEMPLATE_ID,
            'run_id': recent['run_id'], 'ending_id': recent['ending_id'],
            'victory_difficulty': recent['victory_difficulty'], 'point_delta': recent['point_delta'],
        },
        'result': {'items': deepcopy(recent['items']), 'report': deepcopy(recent['report'])},
    }


RULES_DOCUMENT = {
    'version': 2,
    'kind': 'rogueteam-bounded-run-state',
    'state_fields': sorted(STATE_FIELDS),
    'metadata_fields': sorted(METADATA_FIELDS),
    'recent_fields': sorted(REPORT_FIELDS),
    'outside_rules': outside.RULES_SHA256,
    'task_rules': tasks.RULES_SHA256,
    'active_rules': active_rules.RULES_SHA256,
    'v1': 'closed outside-only reader retained; upgrade only on explicit mutation',
    'bounds': 'one current configured run, one recent report, finite catalog stats/collections',
    'run_identity': 'active.run_id=metadata._next_run-1; recent older than any active run',
    'receipt_key': [RUN_RECEIPT_NAMESPACE, 'save_uuid', outside.TEMPLATE_ID, 'run_id'],
    'zero_rewards': 'omit exact zero 70/71 rows before the positive-only grant helper',
    'replay': 'no clock/RNG/I/O/history; previous receipts never compacted with recent report',
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
    separators=(',', ':'), ensure_ascii=True).encode('ascii')).hexdigest()
