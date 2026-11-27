"""Current-state chapter 23–25 map and isolated backtrack cursor."""
from copy import deepcopy
from hashlib import sha256
import json
from v5_server.business import h09_chapter_empty_team as empty_team
from v5_server.business import h08_chapter_v2_map_rules as rules

PROVIDER_COMMAND = 24061
TRANSACTION_KINDS = frozenset({'chapter_map_read', 'chapter_map_move', 'chapter_map_track', 'chapter_map_quit', 'chapter_map_advance'})
RPC_SPECS = {}
NO_TASK_EFFECT = True
DEPENDENCY_PROVIDER_COMMANDS = (24009,)
MAPS = {int(k): v for k, v in rules.CFG['maps'].items()}
LOCATIONS = {int(k): v for k, v in rules.CFG['locations'].items()}
EVENTS = {int(k): v for k, v in rules.CFG['events'].items()}
CONDITIONS = {int(k): v for k, v in rules.CFG['conditions'].items()}
EMPTY_TEAM_STAGES = frozenset(int(stage) for stage, row in rules.STAGE_ROWS.items()
    if int(stage) in empty_team.STAGES and not row['story'] and not row['slots']
    and row['team_type'] == list(empty_team.TEAM_TYPE))
if EMPTY_TEAM_STAGES != empty_team.STAGES.intersection(map(int, rules.STAGE_ROWS)):
    raise RuntimeError('chapter v2 empty-team stage set mismatch')
UNSUPPORTED_STAGE_IDS = frozenset(int(stage) for stage, row in rules.STAGE_ROWS.items()
    if not row['story'] and not row['slots'] and row['team_type'] != [1, 0]
    and int(stage) not in EMPTY_TEAM_STAGES)
TRIAL_STAGES = {int(stage): tuple(tuple(slot) for slot in row['slots']) for stage, row in rules.STAGE_ROWS.items()
                if row['slots'] and int(stage) not in UNSUPPORTED_STAGE_IDS}
OWNED_STAGES = frozenset(int(stage) for stage, row in rules.STAGE_ROWS.items()
                         if not row['story'] and not row['slots']
                         and int(stage) not in UNSUPPORTED_STAGE_IDS | EMPTY_TEAM_STAGES)
STAGE_EVENTS = {}
for _eid, _event in EVENTS.items():
    if _event['type'] in (1, 2):
        STAGE_EVENTS.setdefault(int(_event['params'][0]), []).append(_eid)
RULES_SHA256 = sha256(json.dumps({'source': rules.RULES_SHA256,
    'policy': 'apc503-battle-bound-backtrack-v1',
    'empty_team_rules': empty_team.RULES_DOCUMENT},
    sort_keys=True, separators=(',', ':')).encode('ascii')).hexdigest()


def _fail():
    raise ValueError('chapter-v2-map-invalid')


def _token(value):
    return type(value) is str and len(value) == 32 and all(c in '0123456789abcdef' for c in value)


def validate_intent(tx):
    if (type(tx) is not dict or set(tx) != {'kind', 'target_id', 'items', 'timestamp', 'request'}
            or tx.get('kind') not in TRANSACTION_KINDS or tx.get('items') != []
            or type(tx.get('timestamp')) is not int or not 1 <= tx['timestamp'] <= 0xffffffff
            or type(tx.get('target_id')) is not int or type(tx.get('request')) is not dict):
        _fail()
    kind, target, request = tx['kind'], tx['target_id'], tx['request']
    if target not in {'chapter_map_read': EVENTS, 'chapter_map_move': LOCATIONS,
                      'chapter_map_track': EVENTS, 'chapter_map_quit': MAPS,
                      'chapter_map_advance': STAGE_EVENTS}[kind]:
        _fail()
    if kind == 'chapter_map_track':
        if set(request) != {'token'} or not _token(request['token']):
            _fail()
    elif kind == 'chapter_map_advance':
        if (set(request) != {'token', 'battle_id'} or not _token(request['token'])
                or type(request['battle_id']) is not int or not 1 <= request['battle_id'] <= 0xffffffffffffffff):
            _fail()
    elif request:
        _fail()


def validate_advance_pair(battle, tx):
    validate_intent(tx)
    if (tx['kind'] != 'chapter_map_advance' or type(battle) is not dict
            or battle.get('kind') != 'chapter_mainline_clear' or battle.get('target_id') != tx['target_id']
            or battle.get('timestamp') != tx['timestamp'] or type(battle.get('request')) is not dict
            or battle['request'].get('outcome') != 1 or battle['request'].get('battle_id') != tx['request']['battle_id']):
        _fail()


def validate_advance_chain(before_previous, previous, tx):
    if type(previous) is dict and previous.get('kind') == 'hero_proficiency':
        from v5_server.business.h07_role_transactions import validate_proficiency_pair
        validate_proficiency_pair(before_previous, previous)
        validate_advance_pair(before_previous, tx)
    else:
        validate_advance_pair(previous, tx)


def allowed_targets(values):
    return {'chapter_map_read': set(EVENTS), 'chapter_map_move': set(LOCATIONS),
            'chapter_map_track': set(EVENTS), 'chapter_map_quit': set(MAPS),
            'chapter_map_advance': set(STAGE_EVENTS)}


def _clears(values):
    provider = values.get(24009)
    if type(provider) is not dict or type(provider.get('user_chapter_list')) is not list:
        _fail()
    rows = provider['user_chapter_list']
    if any(type(row) is not dict or type(row.get('id')) is not int
           or type(row.get('clear_times')) is not int or row['clear_times'] < 0 for row in rows):
        _fail()
    return {row['id'] for row in rows if row['clear_times'] > 0}


def _event_map(eid):
    return LOCATIONS[EVENTS[eid]['location']]['map']


def _event_chapter(eid):
    return MAPS[_event_map(eid)]['chapter_client_id']


def _track_chapter(track):
    return MAPS[track['map_id']]['chapter_client_id']


def _completed(clears, reads):
    result = set(reads)
    for stage in clears:
        result.update(STAGE_EVENTS.get(stage, ()))
    return result


def _temporary(completed, track):
    chapter = _track_chapter(track)
    cutoff = EVENTS[track['start_event']]['time_stamp']
    return {eid for eid in completed if _event_chapter(eid) == chapter and EVENTS[eid]['time_stamp'] < cutoff}


def _conditions(ids, completed, permanent, clears):
    for ident in ids:
        row = CONDITIONS.get(int(ident))
        if row is None:
            return False
        kind, params = row['type'], row['params']
        if kind == 12606:
            ok = all(eid in permanent for eid in params)
        elif kind == 12602:
            ok = all(eid in completed for eid in params)
        elif kind == 12604:
            ok = any(eid in completed for eid in params)
        elif kind == 12603:
            # APC 5.0.3 chapter 10123 requires the last 10122 stage.
            ok = params == [10123] and 1032228 in clears
        else:
            ok = False
        if not ok:
            return False
    return True


def _initial(provider):
    if provider is None:
        return {'location': 0, 'reads': [], 'backtrack': None}
    if (type(provider) is not dict or type(provider.get('event_list', [])) is not list
            or type(provider.get('backtrack_list', [])) is not list or provider.get('backtrack_list')):
        _fail()  # No capture proves a stable identity for a pre-existing replay cursor.
    location = provider.get('now_location', 0)
    if type(location) is not int or (location and location not in LOCATIONS):
        _fail()
    events = provider.get('event_list', [])
    if any(type(eid) is not int or eid not in EVENTS for eid in events):
        _fail()
    return {'location': location, 'reads': sorted({eid for eid in events if EVENTS[eid]['type'] == 3}),
            'backtrack': None}


def _validate_state(state):
    if (type(state) is not dict or set(state) != {'location', 'reads', 'backtrack'}
            or type(state['location']) is not int or (state['location'] and state['location'] not in LOCATIONS)
            or type(state['reads']) is not list or len(state['reads']) != len(set(state['reads']))
            or any(type(eid) is not int or eid not in EVENTS or EVENTS[eid]['type'] != 3 for eid in state['reads'])):
        _fail()
    track = state['backtrack']
    if track is None:
        return
    if (type(track) is not dict or set(track) != {'map_id', 'start_event', 'now_location', 'token'}
            or type(track['map_id']) is not int or track['map_id'] not in MAPS
            or type(track['start_event']) is not int or track['start_event'] not in EVENTS
            or EVENTS[track['start_event']]['type'] not in (1, 2)
            or type(track['now_location']) is not int or track['now_location'] not in LOCATIONS
            or not _token(track['token']) or _event_map(track['start_event']) != track['map_id']
            or MAPS[LOCATIONS[track['now_location']]['map']]['chapter_client_id'] != _track_chapter(track)):
        _fail()


class Projector:
    PROVIDER_COMMAND = PROVIDER_COMMAND

    def __init__(self, values):
        self._provider = deepcopy(values.get(PROVIDER_COMMAND)) if type(values) is dict else None
        self._state = _initial(self._provider)

    def private_response_dto(self):
        return {'provider': deepcopy(self._provider), 'state': deepcopy(self._state)}

    def payload(self, values):
        state = self._state
        _validate_state(state)
        completed = _completed(_clears(values), state['reads'])
        track = state['backtrack']
        tracks = []
        location = state['location']
        if track:
            location = track['now_location']
            temporary = _temporary(completed, track)
            tracks.append({'map_id': track['map_id'], 'start_event': track['start_event'],
                           'backtrack_event_list': sorted(temporary)})
        return {'now_location': location, 'event_list': sorted(completed), 'backtrack_list': tracks}

    def preview(self, tx, own, values, *, shared=False):
        validate_intent(tx)
        if type(values) is not dict or type(own) is not dict:
            _fail()
        trial = deepcopy(self)
        state = deepcopy(trial._state)
        _validate_state(state)
        clears = _clears(values)
        completed = _completed(clears, state['reads'])
        track = state['backtrack']
        target, kind = tx['target_id'], tx['kind']
        if kind == 'chapter_map_read':
            event = EVENTS[target]
            if event['type'] != 3:
                _fail()
            temporary = _temporary(completed, track) if track else completed
            if not _conditions(event['display_condition'] + event['unlock_condition'], temporary, completed, clears):
                _fail()
            state['reads'] = sorted(set(state['reads']) | {target})
        elif kind == 'chapter_map_move':
            location = LOCATIONS[target]
            map_row = MAPS[location['map']]
            same = bool(track and map_row['chapter_client_id'] == _track_chapter(track))
            temporary = _temporary(completed, track) if same else completed
            if not _conditions(map_row['unlock_condition'] + location['first_unlock_condition'], temporary, completed, clears):
                _fail()
            if same:
                track['now_location'] = target
            else:
                state['location'], state['backtrack'] = target, None
        elif kind == 'chapter_map_track':
            event = EVENTS[target]
            if event['type'] not in (1, 2) or target not in completed:
                _fail()
            mid = _event_map(target)
            gate = MAPS[mid]['timeline_unlock_condition']
            if gate and not _conditions([gate], completed, completed, clears):
                _fail()
            if not track or track['start_event'] != target:
                state['backtrack'] = {'map_id': mid, 'start_event': target,
                                      'now_location': event['location'], 'token': tx['request']['token']}
        elif kind == 'chapter_map_quit':
            if track and MAPS[target]['chapter_client_id'] != _track_chapter(track):
                _fail()
            state['backtrack'] = None
        else:
            trial._state = state
            if not trial.advance_after_battle(target, tx['request']['token'], values):
                _fail()
            return trial, own if shared else deepcopy(own), {}, {}
        trial._state = state
        trial._provider = trial.payload(values)
        return trial, own if shared else deepcopy(own), {}, {}

    def apply(self, tx, own, values, balances, sources):
        trial, _own, _cost, _refund = self.preview(tx, own, values, shared=True)
        self._state, self._provider = trial._state, trial._provider
        return []

    def render_into(self, values):
        if self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values

    def battle_token(self, stage_id):
        track = self._state['backtrack']
        events = STAGE_EVENTS.get(stage_id, ())
        return track['token'] if track and events and _event_chapter(events[0]) == _track_chapter(track) else ''

    def advance_after_battle(self, stage_id, token, values):
        """Advance only after the same validated, committed battle's clear."""
        track = self._state['backtrack']
        events = STAGE_EVENTS.get(stage_id, ())
        if not track or not token or token != track['token'] or not events:
            return False
        eid = events[0]
        event = EVENTS[eid]
        chapter = _track_chapter(track)
        completed = _completed(_clears(values), self._state['reads'])
        if (_event_chapter(eid) != chapter or eid not in completed
                or event['time_stamp'] < EVENTS[track['start_event']]['time_stamp']):
            return False
        later = [(row['time_stamp'], key) for key, row in EVENTS.items()
                 if row['type'] in (1, 2) and _event_chapter(key) == chapter
                 and row['time_stamp'] > event['time_stamp']]
        if later:
            next_event = min(later)[1]
            track['map_id'], track['start_event'] = _event_map(next_event), next_event
        else:
            self._state['backtrack'] = None
        self._provider = self.payload(values)
        return True


def from_private_dto(values, dto):
    if type(dto) is not dict or set(dto) != {'provider', 'state'}:
        _fail()
    result = Projector({})
    result._provider, result._state = deepcopy(dto['provider']), deepcopy(dto['state'])
    return result


def handle_rpc(connection, frame):
    commands = {24062: ('chapter_map_read', 'event_id'), 24064: ('chapter_map_move', 'new_location'),
                24066: ('chapter_map_track', 'event_id'), 24068: ('chapter_map_quit', 'map_id')}
    if frame.command not in commands:
        return None
    import sys
    from secrets import token_hex
    from v5_server.business.h08_chapter19_map import _candidate
    kind, field = commands[frame.command]
    request = connection._decode_owned_rpc(frame, f'p24_pb.cs_{frame.command}',
                                            'chapter-map-payload-invalid', {field})
    try:
        now = connection._plan._now()
        settings = connection._plan._settings_store.snapshot()
        current, own, values = _candidate(connection._plan, settings, sys.modules[__name__], now)
        target = request[field]
        params = {'token': token_hex(16)} if kind == 'chapter_map_track' else {}
        tx = {'kind': kind, 'target_id': target, 'items': [], 'timestamp': now, 'request': params}
        trial, _own, _cost, _refund = current.preview(tx, own, values)
        setting = ('role_transaction', (tx, settings['revision'])) if trial._state != current._state else None
        return connection._encode_owned_rpc_reply(frame, frame.command + 1,
            f'p24_pb.sc_{frame.command + 1}', 'chapter_map_updated', setting=setting,
            response_values={'result': 0}, notifications=[(24061, 'p24_pb.sc_24061', trial.payload(values))])
    except (ValueError, KeyError, TypeError):
        return connection._encode_owned_rpc_reply(frame, frame.command + 1,
            f'p24_pb.sc_{frame.command + 1}', 'chapter_map_rejected', response_values={'result': 2})
