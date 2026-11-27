"""Pure, pending-owned p88 controls. The outer role coordinator owns the CAS."""
from copy import deepcopy
from hashlib import sha256
import json

from . import h09_rogueteam as engine
from .h09_rogueteam_rules import ITEMS

RULES_DOCUMENT = {
    'version': 1, 'kind': 'rogueteam-controls',
    'source_sha256': '2d2a8c417356bef029e54c9b441360c6d7acd0f7847c3d8614cbe399ef004f5a',
    'service_source_sha256': '02aeee2a721b731d422c1e12b1429c70d51f4bda55d1365c4f94b4bd37511be1',
    'reroll': '88202 event_id1 only, current treasure pending head and actual attr7; one decrement and a new pending revision; existing queue retained',
    'choices': 'caller prepares once; exact current candidate count, actual unowned fixed type4 IDs; drawing an identical candidate set remains a paid valid draw',
    'ordering': '88015 new window then88013 attributes before outer88203 ACK',
    'effects': 'no wallet, collection, room completion, reward, history scan or RNG',
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
    ensure_ascii=True, separators=(',', ':')).encode('ascii')).hexdigest()


def reroll_treasure(state, revision, event_id, choices, collection=frozenset()):
    """Return a detached window and exact local reset-point deduction."""
    pending = engine.check_pending_action(state, 'reward', revision)
    payload = pending['payload']
    if (type(event_id) is not int or event_id != 1
            or state.get('phase') != 'active' or not engine._basic_state_valid(state)
            or state.get('battle_attempt') is not None or state.get('battle_victory') is not None
            or payload.get('reward_type') != 'treasure'
            or not engine._collection_valid(collection)):
        raise ValueError('rogue-reroll-unavailable')
    attrs = state.get('attrs')
    if type(attrs) is not dict or type(attrs.get(7)) is not int or attrs[7] <= 0:
        raise ValueError('rogue-reroll-insufficient')
    current = payload.get('candidates')
    owned = {row['id'] for row in state['treasures']}
    if (type(current) is not list or not current or type(choices) is not list
            or len(choices) != len(current)
            or any(type(ident) is not int or ident in owned
                   or ITEMS.get(str(ident), {}).get('type') != 4 for ident in choices)
            or len(set(choices)) != len(choices)):
        raise ValueError('rogue-reroll-choices')
    next_revision = state.get('next_pending_revision')
    if not engine._uint(next_revision, 2**64 - 2) or next_revision <= revision:
        raise ValueError('rogue-reroll-revision')
    candidate = deepcopy(state)
    candidate['attrs'][7] -= 1
    candidate['pending']['revision'] = next_revision
    candidate['next_pending_revision'] += 1
    candidate['pending']['payload']['candidates'] = list(choices)
    candidate['pending']['payload']['new_flags'] = [int(ident not in collection) for ident in choices]
    # Reuse strict current-window validation and wire rendering before return.
    snapshot = engine.initialization_notifications({'active': candidate})
    window = next(row for row in snapshot if row[0] == 88015)
    attributes = next(row for row in snapshot if row[0] == 88013)
    return candidate, {'reset_cost': 1, 'collection_adds': [],
                       'requires_outside_frame': False}, [window, attributes]
