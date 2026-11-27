"""Bounded modern-course assignment and qualification over the task owner's rows.

This helper owns no counters. Its caller supplies only accepted stock lower
bounds and accepted-event increments; neither a wallet balance nor an RPC read
is a lifetime fact. It never marks a task claimed or allocates assets.
"""
from copy import deepcopy
from hashlib import sha256
import json
from types import MappingProxyType

from . import h09_newbie_task_data as catalog
from . import h09_newbie_v3 as claims
from . import h09_newbie_v3_data as data

UINT32_MAX = 0xffffffff
_MAIN = frozenset(data.MAIN_TASK_IDS)
_ADVANCED_IDS = frozenset(data.ADVANCED_TASK_IDS)
_OFFERS = frozenset(data.OFFER_TASK_IDS)
ALL_IDS = _MAIN | _ADVANCED_IDS | _OFFERS
_ROWS = {ident: catalog.get_task(ident, strict=True) for ident in sorted(ALL_IDS)}
TASK_RULES = MappingProxyType({ident: (
    row['type'], row['need'], tuple(tuple(pair) for pair in row['reward']), row['activity_id'])
    for ident, row in _ROWS.items()})
_ADVANCED = tuple((entry['task_type'], entry['open_level']) for entry in
                  catalog.get_version_advance_routes(3, strict=True))
_BY_TYPE = {kind: frozenset(ident for ident, row in _ROWS.items() if row['type'] == kind)
            for kind in (603, 604, 605, 606, 10)}
_ROW_KEYS = frozenset(('id', 'progress', 'complete_flag', 'expired_timestamp'))
RULES_DOCUMENT = {
    'version': 1,
    'data_sha256': data.DATA_SHA256,
    'task_catalog_sha256': catalog.DATA_SHA256,
    'claims_rules_sha256': claims.RULES_SHA256,
    'owner': 'existing_TaskProjector.tasks_only',
    'main': 'assign_all91_when_active; claim_only_unlocked_game_day_phase',
    'advanced': 'native41_60_80_and_all_previous_type_actually_claimed',
    'offers': 'frozen_APC_ascending_permanent_chain; no_daily_reset',
    'inherited': 'never_create_missing_rows_without_explicit_fresh_provenance',
    'progress': 'max_existing_stock_lower_bound_plus_accepted_increment_capped_at_need',
    'claimed': 'never_reset_or_recompute_claimed_rows',
    'native_unlock_condition': 'raw_[1,100]_retained_in_catalog; frozen_APC_assignment_gates_used',
    'predecessors': 'exact_native_pre_id_zero_for_all330; deny_future_nonzero_without_claim',
    'no_history_or_assets': True,
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
                                separators=(',', ':')).encode('ascii')).hexdigest()


def _uint(value, label, *, positive=False):
    if type(value) is not int or not int(positive) <= value <= UINT32_MAX:
        raise ValueError('newbie-tasks-invalid-' + label)
    return value


def _rows(rows):
    if type(rows) is not list or len(rows) > len(ALL_IDS):
        raise ValueError('newbie-tasks-invalid-rows')
    found = {}
    for row in rows:
        if (type(row) is not dict or set(row) != _ROW_KEYS
                or type(row['id']) is not int or row['id'] not in ALL_IDS
                or row['id'] in found or type(row['complete_flag']) is not int
                or row['complete_flag'] not in (0, 1)):
            raise ValueError('newbie-tasks-invalid-row')
        _uint(row['progress'], 'progress')
        _uint(row['expired_timestamp'], 'expiry')
        found[row['id']] = dict(row)
    return found


def _fact_map(value, label, *, positive=False):
    if value is None:
        return {}
    if type(value) is not dict or len(value) > len(ALL_IDS):
        raise ValueError('newbie-tasks-invalid-' + label)
    result = {}
    for ident, amount in value.items():
        if type(ident) is not int or ident not in ALL_IDS:
            raise ValueError('newbie-tasks-invalid-' + label)
        result[ident] = _uint(amount, label, positive=positive)
    return result


def _eligible(clean, rows, user_level, now):
    _uint(user_level, 'user-level', positive=True)
    if not claims.is_active(clean, now):
        return set()
    claimed = {ident for ident, row in rows.items() if row['complete_flag'] == 1}
    phase = claims.phase_for_now(clean, now)
    result = {ident for ident in _MAIN if _ROWS[ident]['phase'] <= phase}
    previous = None
    for kind, level in _ADVANCED:
        if user_level < level or (previous is not None and not _BY_TYPE[previous] <= claimed):
            break
        result.update(_BY_TYPE[kind])
        previous = kind
    for ident in sorted(_OFFERS):
        result.add(ident)
        if ident not in claimed:
            break
    return {ident for ident in result if not _ROWS[ident]['pre_id']
            or _ROWS[ident]['pre_id'] in claimed}


def eligible_ids(state, rows, user_level, now):
    """Server qualification independent of what an initialization packet shows."""
    clean, found = claims.validate(state), _rows(rows)
    return frozenset(_eligible(clean, found, user_level, now))


def synchronize(state, rows, user_level, now, *, fresh=False,
                lower_bounds=None, increments=None):
    """Return detached rows; assignment itself does not prove ready or claimed.

    Fresh provenance is supplied by the exact generated policy, never inferred
    from an empty list. Cumulative increments apply only to currently assigned
    rows, so a later offer does not inherit spending before its assignment.
    Stock lower bounds may initialize newly assigned rows from real current
    ownership. The same event must be passed once by the accepted transition.
    """
    if type(fresh) is not bool:
        raise ValueError('newbie-tasks-invalid-fresh')
    clean, found = claims.validate(state), _rows(rows)
    if fresh and clean['origin'] != 'fresh':
        raise ValueError('newbie-tasks-fresh-provenance-mismatch')
    lower, added = _fact_map(lower_bounds, 'lower-bounds'), _fact_map(increments, 'increments', positive=True)
    eligible = _eligible(clean, found, user_level, now)
    if not eligible:
        return [found[ident] for ident in sorted(found)]
    existing = set(found)
    if fresh:
        assigned = set(_MAIN) | eligible
        for ident in assigned:
            found.setdefault(ident, {'id': ident, 'progress': 0, 'complete_flag': 0,
                                     'expired_timestamp': 0})
    for ident, row in found.items():
        if row['complete_flag'] or (row['expired_timestamp'] and now > row['expired_timestamp']):
            continue
        # Future main phases are assigned by frozen APC and may accumulate real
        # events. Locked advanced types and future offers are not yet assigned.
        old = row['progress']
        value = max(old, lower.get(ident, 0))
        if ident in existing:
            value += added.get(ident, 0)
        row['progress'] = max(old, min(TASK_RULES[ident][1], value))
    return [found[ident] for ident in sorted(found)]


def claimable_ids(state, rows, user_level, now):
    found = _rows(rows)
    eligible = eligible_ids(state, rows, user_level, now)
    return frozenset(ident for ident in eligible if ident in found
                     and found[ident]['complete_flag'] == 0
                     and found[ident]['progress'] >= TASK_RULES[ident][1]
                     and (not found[ident]['expired_timestamp']
                          or now <= found[ident]['expired_timestamp']))


def current_claimed_ids(rows, *, main_only=False):
    if type(main_only) is not bool:
        raise ValueError('newbie-tasks-invalid-main-only')
    selected = _MAIN if main_only else _MAIN | _ADVANCED_IDS
    return sorted(ident for ident, row in _rows(rows).items()
                  if ident in selected and row['complete_flag'] == 1)


def native_task(ident):
    """Detached native metadata; no runtime account data or progress."""
    if type(ident) is not int or ident not in ALL_IDS:
        raise ValueError('newbie-tasks-invalid-id')
    return deepcopy(_ROWS[ident])
