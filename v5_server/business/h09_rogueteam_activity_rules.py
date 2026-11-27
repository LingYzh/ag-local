"""Fixed RogueTeam activity tree and explicit offline window; no stored progress."""
from copy import deepcopy
from hashlib import sha256
import json

UINT32_MAX = 0xffffffff
# Native ActivityCfg rows joined by RogueTeamCfg[100001].activity_id=1100 and
# fetters_activity_id=1000. The children are collection/score pages, not trials.
ACTIVITIES = {
    1000: (402, ()),
    1100: (81, (1101, 1102, 1103)),
    1101: (82, ()),
    1102: (83, ()),
    1103: (84, (1104, 1105, 1106, 1113)),
    1104: (84, ()),
    1105: (84, ()),
    1106: (84, (1107, 1108, 1109, 1110, 1111, 1112)),
    1107: (84, ()), 1108: (84, ()), 1109: (84, ()),
    1110: (84, ()), 1111: (84, ()), 1112: (84, ()), 1113: (84, ()),
}
RULES_DOCUMENT = {
    'version': 1, 'kind': 'rogueteam-offline-activity-view',
    'source': {
        'bundle': 'd39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019',
        'ActivityCfg.lua': '2e2045a693a367508353887ab0324ff52dd4137da27d64b945389450d543c9d2',
        'RogueTeamCfg.lua': 'cdf62843402b0cbf159aac4c05479409f1e7befc6e3db3ee7f7924457046671d',
    },
    'activities': {str(ident): {'template': template, 'children': list(children)}
                   for ident, (template, children) in ACTIVITIES.items()},
    'local_window': {'start_time': 0, 'stop_time': UINT32_MAX, 'state': 1, 'theme': 0},
    'policy': 'explicit local offline window for only15 native rows; not an official operational schedule; replace neither immutable seed nor account claims/tasks/wallet',
    'purity': 'read overlay only; preserve all unrelated activity rows and metadata; no clock, RNG, storage or history access; duplicate/malformed source rows reject atomically',
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
    separators=(',', ':'), ensure_ascii=True).encode('ascii')).hexdigest()


def _fail():
    raise ValueError('rogue-activity-provider-invalid')


def _uint(value):
    return type(value) is int and 0 <= value <= UINT32_MAX


def activity_overlay(provider, *, owned=False):
    """Apply local windows, detaching the tree unless the caller owns it."""
    if type(provider) is not dict or type(provider.get('activity_list')) is not list:
        _fail()
    positions = {}
    for index, row in enumerate(provider['activity_list']):
        if (type(row) is not dict or not _uint(row.get('activity_id'))
                or row['activity_id'] == 0 or row['activity_id'] in positions):
            _fail()
        positions[row['activity_id']] = index
        if row['activity_id'] not in ACTIVITIES:
            continue
        if (set(row) - {'activity_id', 'start_time', 'stop_time', 'state', 'theme',
                        'template', 'sub_activity_id_list'}
                or any(not _uint(row.get(key)) for key in
                       ('start_time', 'stop_time', 'state', 'theme', 'template'))):
            _fail()
        children = row.get('sub_activity_id_list', [])
        if (type(children) is not list or any(not _uint(value) for value in children)
                or len(children) != len(set(children))):
            _fail()
    result = provider if owned else deepcopy(provider)
    rows = result['activity_list']
    for ident, (template, children) in sorted(ACTIVITIES.items()):
        wire = {'activity_id': ident, 'start_time': 0, 'stop_time': UINT32_MAX,
                'state': 1, 'theme': 0, 'template': template,
                'sub_activity_id_list': list(children)}
        if ident in positions:
            rows[positions[ident]].update(wire)
        else:
            rows.append(wire)
    return result
