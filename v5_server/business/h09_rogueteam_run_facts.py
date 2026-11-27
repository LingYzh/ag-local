"""Transient acquisition facts for one accepted Rogue reducer operation.

The accumulator lives only in an isolated operation candidate, is removed
before state admission, and is never a second wallet or persistent ledger.
Permanent collection and cumulative statistics consume actual acquisition
rows, not a held-bag set difference or presentation-only 88205 animations.
"""
from copy import deepcopy
from hashlib import sha256
import json

from . import h09_rogueteam_outside as outside
from . import h09_rogueteam_task_data as catalog

GOLD_KEY = '_intent_gold_gain'
UINT32_MAX = 0xffffffff
MAX_FRAMES = 64
_PROGRAMS = frozenset(catalog.PROGRAM_IDS)
_ILLUSTRATED_ITEMS = frozenset().union(*(outside.COLLECTION_IDS[kind] for kind in (1, 3, 4)))


def _fail(code):
    raise ValueError('rogue-run-facts-' + code)


def record_gold_gain(state, amount):
    """Called only at actual positive gold mutations; legacy helpers are inert."""
    if type(state) is not dict or type(amount) is not int or not 0 <= amount <= UINT32_MAX:
        _fail('gold-invalid')
    if GOLD_KEY not in state:
        return
    current = state[GOLD_KEY]
    if type(current) is not int or not 0 <= current <= UINT32_MAX - amount:
        _fail('gold-overflow')
    state[GOLD_KEY] = current + amount


def begin(active):
    if type(active) is not dict or GOLD_KEY in active:
        _fail('candidate-invalid')
    candidate = deepcopy(active)
    candidate[GOLD_KEY] = 0
    return candidate


def strip(active):
    if type(active) is not dict or GOLD_KEY not in active:
        _fail('candidate-missing')
    candidate = deepcopy(active)
    amount = candidate.pop(GOLD_KEY)
    if type(amount) is not int or not 0 <= amount <= UINT32_MAX:
        _fail('gold-invalid')
    return candidate, amount


def acquisitions(frames):
    """Read true 88021 opt1 rows, retaining reacquisitions for cumulative tasks."""
    if type(frames) not in (list, tuple) or len(frames) > MAX_FRAMES:
        _fail('frames-invalid')
    programs, items = [], []
    for frame in frames:
        if (type(frame) not in (list, tuple) or len(frame) != 2
                or type(frame[0]) is not int or not 0 < frame[0] <= UINT32_MAX
                or type(frame[1]) is not dict):
            _fail('frame-invalid')
        if frame[0] != 88021:
            continue
        body = frame[1]
        # Repeated protobuf fields disappear from decoded bodies when empty.
        if (not set(body) <= {'item_list'} or type(body.get('item_list', [])) is not list
                or len(body.get('item_list', [])) > 256):
            _fail('items-invalid')
        for row in body.get('item_list', []):
            if (type(row) is not dict or 'opt' not in row
                    or not set(row) <= {'opt', 'treasure_list', 'other_list'}
                    or type(row['opt']) is not int or row['opt'] not in (1, 2, 3, 4)
                    or type(row.get('treasure_list', [])) is not list
                    or len(row.get('treasure_list', [])) > len(_PROGRAMS)
                    or type(row.get('other_list', [])) is not list
                    or len(row.get('other_list', [])) > len(outside.ITEM_IDS)):
                _fail('item-row-invalid')
            if row['opt'] != 1:
                continue
            for program in row.get('treasure_list', []):
                if (type(program) is not dict or set(program) != {'id', 'rare'}
                        or type(program['id']) is not int or program['id'] not in _PROGRAMS
                        or type(program['rare']) is not int or not 1 <= program['rare'] <= 4):
                    _fail('program-invalid')
                programs.append(program['id'])
                items.append(program['id'])
            for ident in row.get('other_list', []):
                if type(ident) is not int or ident not in _ILLUSTRATED_ITEMS | frozenset(catalog.TACTIC_IDS):
                    _fail('other-item-invalid')
                if ident in _ILLUSTRATED_ITEMS:
                    items.append(ident)
    if len(programs) > len(_PROGRAMS):
        _fail('programs-bound')
    return programs, list(dict.fromkeys(items))


def facts(before, after, frames, gold_gain, tactic_facts=()):
    """Return task facts and permanent acquisition facts from accepted output."""
    if (type(before) is not dict or type(after) is not dict
            or before.get('save_id') != after.get('save_id')
            or type(before.get('run_id')) is not int or type(after.get('run_id')) is not int
            or before['run_id'] != after['run_id'] or GOLD_KEY in after
            or type(gold_gain) is not int or not 0 <= gold_gain <= UINT32_MAX):
        _fail('owner-invalid')
    programs, items = acquisitions(frames)
    if type(tactic_facts) not in (list, tuple) or len(tactic_facts) > 1:
        _fail('tactic-invalid')
    camps = []
    for row in tactic_facts:
        if (type(row) is not dict or set(row) != {'camp', 'item_id'}
                or type(row['camp']) is not int or not 1 <= row['camp'] <= 6
                or type(row['item_id']) is not int or row['item_id'] not in catalog.TACTIC_IDS
                or catalog.get_tactic(row['item_id'])['camp'] != [row['camp']]
                or before.get('tactic_camp') != 0 or after.get('tactic_camp') != row['camp']
                or row['item_id'] not in after.get('other_items', ())):
            _fail('tactic-invalid')
        camps.append(row['camp'])
    old_events = (before.get('event_runtime') or {}).get('entered_events', [])
    new_events = (after.get('event_runtime') or {}).get('entered_events', [])
    entered = [ident for ident in new_events if ident not in old_events
               and ident in outside.ILLUSTRATED_EVENT_IDS]
    return {
        'gold_gain': gold_gain, 'program_ids': programs, 'tactic_camps': camps,
        'single_cast_max': after['single_cast_max'], 'victory_held': None,
    }, items, entered


RULES_DOCUMENT = {
    'version': 1, 'kind': 'rogueteam-operation-facts',
    'catalog_sha256': catalog.DATA_SHA256,
    'transient_gold_key': GOLD_KEY,
    'gold': 'actual positive mutations only, independent of later spending/wiping; exclude initial configured gold; strip before publishing',
    'programs': 'each actual88021 opt1 acquisition once, including nested gifts/reacquisitions; 88205 and rank changes do not acquire',
    'items': 'actual type1/3/4 illustrated acquisition IDs only; type5 tactic stays in local bag',
    'events': 'newly entered native49 roots only, not children or shown/gray/viewed slots',
    'tactics': 'the sole first-activation helper supplies at most one native camp/item pair',
    'single_cast': 'accepted after-state maximum; does not require a winning report',
    'victory': 'held-victory facts belong only to final actual ending settlement',
    'local_gold_difference': 'frozen APC adds held end-of-run gold at settlement; local cumulative acquisition follows actual gains, not remaining balance',
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
    separators=(',', ':')).encode('ascii')).hexdigest()
