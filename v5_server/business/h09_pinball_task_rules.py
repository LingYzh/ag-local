"""Current resident pinball task whitelist, consumed by the shared task DTO."""
from hashlib import sha256
import json
from types import MappingProxyType

from v5_server.business import h09_pinball_rules as rules

# The fixed client contains four rows belonging to unrelated historical
# activities. Their shared condition numbers do not authorize opening them.
EXCLUDED_ACTIVITIES = frozenset({3820001, 3800407})
TASKS = MappingProxyType({ident: row for ident, row in rules.TASKS.items()
                         if row['activity_id'] not in EXCLUDED_ACTIVITIES})
TASK_IDS = frozenset(TASKS)
ACTIVITY_ROWS = (
    (3840801, 408, (3840901, 3800401)), (3840901, 409, ()),
    (3800401, 4, (3800410, 3800411, 3800412)),
    (3800410, 4, ()), (3800411, 4, ()), (3800412, 4, ()),
)
WIRE_STOP_TIME = 0xffffffff
ITEM_SOURCES = MappingProxyType({
    1: 15009, 2: 15009, 40102: 17009, 40103: 17009, 40104: 17009,
    40202: 17009, 40203: 17009, 40301: 17009, 40414: 17009,
    40504: 17009, 40603: 17009, 40701: 17009, 40803: 17009,
    41302: 17009, 41303: 17009, 41401: 17009,
})
RULES_DOCUMENT = {
    'version': 1, 'engine_rules_sha256': rules.RULES_SHA256,
    'tasks': [[ident, row['type'], row['activity_id'], row['condition'], row['need'],
               list(row['additional_parameter']), [list(item) for item in row['reward']]]
              for ident, row in sorted(TASKS.items())],
    'item_sources': sorted(ITEM_SOURCES.items()),
    'initialization': 'verified policy10 gets bounded zero rows; immutable policy10 seed unchanged',
    'inherited': 'only existing unclaimed unexpired rows; missing claim history is unknown, never synthesized',
    'progress': 'exact typed accepted play or boss transition; equip does not backfill old progress',
    'ownership': 'sole h07 TaskProjector; no second task map or wallet writer',
    'availability': {
        'source_sha256': '2e2045a693a367508353887ab0324ff52dd4137da27d64b945389450d543c9d2',
        'rows': [[ident, template, list(children)] for ident, template, children in ACTIVITY_ROWS],
        'wire_stop_time': WIRE_STOP_TIME,
        'policy': 'local resident mode subtree only, theme38; start1/state1 with uint32 maximum future wire deadline as frozen APC compatibility; Hella back callback compares deadline directly without zero sentinel; no whole historical theme activation',
    },
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
    separators=(',', ':')).encode('ascii')).hexdigest()


def transition_progress(transaction, proof):
    from v5_server.business.h09_pinball_receipts import validate_transition
    from v5_server.business import h09_pinball as engine
    accepted = validate_transition(transaction, proof, [])
    if accepted._effects['action'] == engine.ACTION_EQUIP:
        return {}
    state = accepted._state
    return {ident: rules.eval_task_progress(row,
        cleared_set=frozenset(state['cleared_stage_list']),
        challenge_score=state['challenge_score'], story_harm=state['story_harm'],
        challenge_points=state['challenge_points']) for ident, row in TASKS.items()}
