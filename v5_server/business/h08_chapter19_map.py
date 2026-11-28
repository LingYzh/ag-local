"""Bounded chapter 19 detector state from the fixed APC 5.0.3 tables."""
from copy import deepcopy
from hashlib import sha256
import json
from v5_server.business import h09_chapter_empty_team as empty_team
from v5_server.business import h08_chapter19_rules as rules

PROVIDER_COMMAND = 24029
TRANSACTION_KINDS = frozenset({'chapter19_scan', 'chapter19_collect', 'chapter19_event', 'chapter19_day', 'chapter19_clue'})
RPC_SPECS = {}
NO_TASK_EFFECT = True
DEPENDENCY_PROVIDER_COMMANDS = (24009,)
MAPS = {int(k): v for k, v in rules.CFG['maps'].items()}
LOCATIONS = {int(k): v for k, v in rules.CFG['locations'].items()}
ARCHIVES = {int(k): v for k, v in rules.CFG['archives'].items()}
SETTINGS = rules.CFG['settings']
LOCATION_MAP = {lid: mid for mid, row in MAPS.items() for lid in row['location_list']}
CLUE_LOCATION = {cid: lid for lid, row in LOCATIONS.items() for cid in row['clue']}
EVENT_LOCATION = {eid: lid for lid, row in LOCATIONS.items() for eid in row['event_list']}
DAYS = sorted({row['day'] for row in MAPS.values()})
EMPTY_TEAM_STAGES = frozenset(
    int(stage) for stage, row in rules.STAGE19_ROWS.items()
    if int(stage) in empty_team.STAGES and not row['story'] and not row['slots']
)
if EMPTY_TEAM_STAGES != frozenset({1031917}):
    raise RuntimeError('chapter19 empty-team stage set mismatch')
UNSUPPORTED_STAGE_IDS = frozenset({1031917} - EMPTY_TEAM_STAGES)
TRIAL_STAGES = {int(stage): tuple(tuple(slot) for slot in row['slots'])
                for stage, row in rules.STAGE19_ROWS.items()
                if row['slots'] and int(stage) not in UNSUPPORTED_STAGE_IDS | EMPTY_TEAM_STAGES}
OWNED_STAGES = frozenset(int(stage) for stage, row in rules.STAGE19_ROWS.items()
                         if not row['story'] and not row['slots']
                         and int(stage) not in UNSUPPORTED_STAGE_IDS | EMPTY_TEAM_STAGES)
RULES_SHA256 = sha256(json.dumps({'source': rules.RULES_SHA256,
    'policy': 'apc503-selected-clue-persisted-v1',
    'empty_team_rules': empty_team.RULES_DOCUMENT},
    sort_keys=True, separators=(',', ':')).encode('ascii')).hexdigest()


def _fail():
    raise ValueError('chapter19-map-invalid')


def validate_intent(tx):
    if (type(tx) is not dict or set(tx) != {'kind', 'target_id', 'items', 'timestamp', 'request'}
            or tx.get('kind') not in TRANSACTION_KINDS or tx.get('items') != []
            or type(tx.get('timestamp')) is not int or not 1 <= tx['timestamp'] <= 0xffffffff
            or type(tx.get('target_id')) is not int or type(tx.get('request')) is not dict):
        _fail()
    kind, target, request = tx['kind'], tx['target_id'], tx['request']
    if kind == 'chapter19_collect':
        if (target not in LOCATIONS or set(request) != {'clue_id'}
                or type(request['clue_id']) is not int or request['clue_id'] not in LOCATIONS[target]['clue']):
            _fail()
    elif request or target not in ({'chapter19_scan': MAPS, 'chapter19_event': EVENT_LOCATION,
                                    'chapter19_day': {day + 1 for day in DAYS}, 'chapter19_clue': CLUE_LOCATION}[kind]):
        _fail()


def allowed_targets(values):
    return {'chapter19_scan': set(MAPS), 'chapter19_collect': set(LOCATIONS),
            'chapter19_event': set(EVENT_LOCATION), 'chapter19_day': {day + 1 for day in DAYS},
            'chapter19_clue': set(CLUE_LOCATION)}


def trial_hero(standard_id, data=None):
    """Build a temporary battle-only hero from the pinned APC trial export."""
    data = rules.TRIAL_DATA if data is None else data
    template = data['standard'].get(str(standard_id))
    if type(template) is not dict:
        _fail()
    hero_id = template['hero_id']
    hero = data['heroes'][str(hero_id)]
    levels = data['levels']
    base = {'id': standard_id, 'level': template['hero_lv'], 'star': template['star_lv'],
            'exp': levels[str(template['hero_lv'])]['hero_exp'],
            'skill': [{'skill_id': sid, 'skill_level': 1 if sid in hero['avoid'] else template['skill_lv']}
                      for sid in hero['skills'] if sid],
            'weapon': {'exp': levels[str(template['weapon_level'])]['weapon_exp'],
                       'breakthrough': template['weapon_break'], 'servant_uid': 0},
            'servant': {'id': template['weapon_key'], 'stage': template['weapon_stage']},
            'using_astrolabe': list(template['astrolabe_id']), 'unlock_astrolabe': list(template['astrolabe_id']),
            'using_skin': template['skin_id'], 'battle_using_skin': template['skin_id'],
            'break_level': template['hero_break'], 'weapon_module_level': template['weapon_module_level'],
            'skill_intensify_attribute_list': [{'index': i, 'level': level}
                for i, level in enumerate(template['skill_element'], 1) if level]}
    equips = []
    for index, prefab in enumerate(template['equip_list']):
        if not prefab:
            continue
        star = data['equip_stars'][str(prefab)]
        slots = []
        pools = template['equip_pool_list']
        for slot, pool in enumerate(pools[index] if index < len(pools) else [], 1):
            effects = data['pools'][str(pool)]
            if effects:
                slots.append({'id': slot, 'effect_list': [{'id': row[0], 'level': row[1]} for row in effects]})
        equips.append({'equip_id': standard_id * 100 + index + 1, 'prefab_id': prefab,
                       'exp': data['equip_exp_by_level'][str(template['equip_lv'])][f'exp_sum_{star}'], 'hero_id': hero_id,
                       'is_lock': True, 'now_break_level': max(0, template['break_lv'] - 1),
                       'enchant_slot_list': slots, 'race': hero_id})
    return {'hero_base_info': base, 'hero_type': 2, 'equip_list': equips,
            'dorm_level': 0, 'main_damage_type': 0}


def validate_trial_team(stage_id, common, player_id, stages=None):
    slots = (TRIAL_STAGES if stages is None else stages).get(stage_id)
    if slots is None or type(common) is not dict:
        _fail()
    for name, expected in (('type', 1), ('activity_id', 0), ('battle_times', 1), ('battle_vs', 305)):
        if type(common.get(name)) is not int or common[name] != expected:
            _fail()
    refs = common.get('hero_list')
    if type(refs) is not list or len(refs) != len(slots):
        _fail()
    selected = []
    for ref, options in zip(refs, slots):
        if (type(ref) is not dict or set(ref) - {'hero_id', 'hero_type', 'owner_id'}
                or type(ref.get('hero_id')) is not int or ref['hero_id'] not in options
                or type(ref.get('hero_type')) is not int or ref['hero_type'] != 2
                or type(ref.get('owner_id', 0)) is not int or ref.get('owner_id', 0) not in (0, player_id)):
            _fail()
        selected.append(ref['hero_id'])
    return selected


def _clears(values):
    provider = values.get(24009)
    if type(provider) is not dict or type(provider.get('user_chapter_list')) is not list:
        _fail()
    rows = provider['user_chapter_list']
    if any(type(row) is not dict or type(row.get('id')) is not int
           or type(row.get('clear_times')) is not int or row['clear_times'] < 0 for row in rows):
        _fail()
    return {row['id'] for row in rows if row['clear_times'] > 0}


def _day_available(day, clears):
    index = DAYS.index(day)
    if not index:
        return True
    return all(stage in clears for row in MAPS.values() if row['day'] == DAYS[index - 1]
               for lid in row['location_list'] for stage in LOCATIONS[lid]['stage_list'])


def _location_available(lid, clears, *, click=False):
    row = LOCATIONS[lid]
    if not _day_available(MAPS[LOCATION_MAP[lid]]['day'], clears):
        return False
    if row['unlock_stage_id'] and row['unlock_stage_id'] not in clears:
        return False
    if row['show_by_stage_id'] not in clears and row['hide_by_stage_id'] in clears:
        return False
    return not (click and row['can_not_click_until_unlock_fog']
                and SETTINGS['chapter19_fog_dissipation'] not in clears)


def _initial():
    return {'scans': [], 'clues': {}, 'events': [], 'days': []}


def _validate_state(state):
    if (type(state) is not dict or set(state) != {'scans', 'clues', 'events', 'days'}
            or any(type(state[k]) is not list for k in ('scans', 'events', 'days'))
            or type(state['clues']) is not dict):
        _fail()
    if (any(type(lid) is not int or lid not in LOCATIONS or not LOCATIONS[lid]['need_scan'] for lid in state['scans'])
            or any(type(eid) is not int or eid not in EVENT_LOCATION for eid in state['events'])
            or any(type(day) is not int or day not in DAYS for day in state['days'])
            or any(type(lid) is not str or not lid.isdecimal() or str(int(lid)) != lid
                   or int(lid) not in LOCATIONS or type(cid) is not int or cid not in LOCATIONS[int(lid)]['clue']
                   for lid, cid in state['clues'].items())
            or any(len(state[k]) != len(set(state[k])) for k in ('scans', 'events', 'days'))):
        _fail()


def _read_provider(provider):
    state = _initial()
    if provider is None:
        return state
    if (type(provider) is not dict or type(provider.get('map_info', [])) is not list
            or type(provider.get('detector_info', [])) is not list):
        _fail()
    for row in provider.get('map_info', []):
        if type(row) is not dict or row.get('map_id') not in MAPS:
            _fail()
        mid = row['map_id']
        for lid in row.get('scan_location_list', []):
            if lid not in MAPS[mid]['location_list'] or not LOCATIONS[lid]['need_scan']:
                _fail()
            state['scans'].append(lid)
        for entry in row.get('clue_location_list', []):
            if type(entry) is not dict:
                _fail()
            lid, cid = entry.get('location_id'), entry.get('clue_id')
            if lid not in MAPS[mid]['location_list'] or cid not in LOCATIONS[lid]['clue']:
                _fail()
            state['clues'][str(lid)] = cid
        for eid in row.get('event_list', []):
            if eid not in EVENT_LOCATION or LOCATION_MAP[EVENT_LOCATION[eid]] != mid:
                _fail()
            state['events'].append(eid)
    for row in provider.get('detector_info', []):
        if (type(row) is not dict or row.get('chapter_id') != 10119 or row.get('day') not in DAYS
                or row.get('status') not in (0, 1)):
            _fail()
        if row['status'] == 1:
            state['days'].append(row['day'])
    for field in ('scans', 'events', 'days'):
        if len(state[field]) != len(set(state[field])):
            _fail()
        state[field].sort()
    return state


class Projector:
    PROVIDER_COMMAND = PROVIDER_COMMAND

    def __init__(self, values):
        self._provider = deepcopy(values.get(PROVIDER_COMMAND)) if type(values) is dict else None
        self._state = _read_provider(self._provider)

    def private_response_dto(self):
        return {'provider': deepcopy(self._provider), 'state': deepcopy(self._state)}

    def preview(self, tx, own, values, *, shared=False):
        validate_intent(tx)
        if type(values) is not dict or type(own) is not dict:
            _fail()
        trial = deepcopy(self)
        state = deepcopy(getattr(trial, '_state', None) or _initial())
        _validate_state(state)
        clears = _clears(values)
        kind, target, request = tx['kind'], tx['target_id'], tx['request']
        if kind == 'chapter19_scan':
            row = MAPS[target]
            if SETTINGS['chapter19_scan_unlock'] not in clears or not _day_available(row['day'], clears):
                _fail()
            found = [lid for lid in row['location_list'] if LOCATIONS[lid]['need_scan']
                     and _location_available(lid, clears) and str(lid) not in state['clues']]
            state['scans'] = sorted(set(state['scans']).union(found))
        elif kind == 'chapter19_collect':
            row = LOCATIONS[target]
            if (row['type'] != 2 or not row['need_scan'] or target not in state['scans']
                    or not _location_available(target, clears, click=True)):
                _fail()
            prior = state['clues'].get(str(target))
            if prior is not None and prior != request['clue_id']:
                _fail()
            state['clues'][str(target)] = request['clue_id']
        elif kind == 'chapter19_clue':
            lid = CLUE_LOCATION[target]
            if LOCATIONS[lid]['need_scan'] or not _location_available(lid, clears, click=True):
                _fail()
            state['clues'][str(lid)] = target
        elif kind == 'chapter19_event':
            lid = EVENT_LOCATION[target]
            gate = ARCHIVES[target]['unlock_by_stage_id']
            if (gate and gate not in clears) or not _location_available(lid, clears, click=True):
                _fail()
            state['events'] = sorted(set(state['events']) | {target})
        else:
            day = target - 1
            gate = (SETTINGS['chapter19_activate'] if day == DAYS[0] else
                    SETTINGS['chapter19_exit'] if day == DAYS[SETTINGS['chapter19_timeline'] - 1] else 0)
            if not _day_available(day, clears) or (gate and gate not in clears):
                _fail()
            state['days'] = sorted(set(state['days']) | {day})
        trial._state = state
        trial._provider = trial.payload()
        return trial, own if shared else deepcopy(own), {}, {}

    def payload(self):
        state = self._state
        _validate_state(state)
        provider = self._provider or {}
        saved_clues = {row['map_id']: row.get('clue_list', []) for row in provider.get('map_info', [])}
        rows = []
        for mid, row in sorted(MAPS.items()):
            ids = set(row['location_list'])
            rows.append({'map_id': mid, 'scan_location_list': sorted(ids.intersection(state['scans'])),
                'clue_location_list': [{'location_id': int(lid), 'clue_id': cid}
                    for lid, cid in sorted(state['clues'].items(), key=lambda p: int(p[0])) if int(lid) in ids],
                'event_list': sorted(eid for eid in state['events'] if EVENT_LOCATION[eid] in ids),
                'clue_list': list(saved_clues.get(mid, []))})
        # Imported saves may carry both status records for the same day.
        detectors = deepcopy(provider.get('detector_info', []))
        recorded = {row['day'] for row in detectors if row['status'] == 1}
        detectors.extend({'chapter_id': 10119, 'day': day, 'status': 1}
                         for day in state['days'] if day not in recorded)
        return {'map_info': rows, 'detector_info': detectors}

    def apply(self, tx, own, values, balances, sources):
        trial, _own, _cost, _refund = self.preview(tx, own, values, shared=True)
        self._state, self._provider = trial._state, trial._provider
        return []

    def render_into(self, values):
        if self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values


def from_private_dto(values, dto):
    if type(dto) is not dict or set(dto) != {'provider', 'state'}:
        _fail()
    result = Projector(values)
    result._provider, result._state = deepcopy(dto['provider']), deepcopy(dto['state'])
    return result


def _candidate(plan, settings, module, now):
    from v5_server.business.h07_gear_rpc import _seed_values, projector_key
    values = _seed_values(plan)
    _day, _days, balances, sources = plan._daily_sign_snapshot(now, settings, include_role_transactions=False)
    overlays, private = {}, {projector_key(module): None}
    own, _balances, _sources, _rewards = plan._role_projection(
        now, settings, balances, sources, provider_overlays=overlays,
        provider_commands={24009, module.PROVIDER_COMMAND}, private_projectors=private)
    values.update(overlays)
    values[14009] = own
    dto = private[projector_key(module)]
    projector = module.Projector(values) if dto is None else module.from_private_dto(values, dto)
    return projector, own, values


def initialization_notifications(plan, settings, now):
    """Synthesize missing map providers only for an account that reached them."""
    import sys
    from v5_server.business import h08_chapter_v2_map as chapter_v2
    present = {row[0] for row in plan._items}
    notifications = []
    for module in (sys.modules[__name__], chapter_v2):
        if module.PROVIDER_COMMAND in present:
            continue
        projector, _own, values = _candidate(plan, settings, module, now)
        clears = _clears(values)
        if module is chapter_v2:
            reached = bool(clears.intersection(chapter_v2.STAGE_EVENTS) or 1032228 in clears)
            active = projector._provider is not None or projector._state != chapter_v2._initial(None)
            payload = projector.payload(values)
        else:
            reached = any(stage in clears for row in LOCATIONS.values() for stage in row['stage_list'])
            active = projector._provider is not None or projector._state != _initial()
            payload = projector.payload()
        if active or reached:
            command = module.PROVIDER_COMMAND
            notifications.append((command, f'p24_pb.sc_{command}', payload))
    return notifications


def handle_rpc(connection, frame):
    commands = {24030: ('chapter19_scan', 'map_id'), 24032: ('chapter19_collect', 'location_id'),
                24034: ('chapter19_event', 'event_id'), 24036: ('chapter19_day', 'detector_info'),
                24038: ('chapter19_clue', 'clue_id')}
    if frame.command not in commands:
        return None
    import sys
    from secrets import choice
    from v5_server.network.codec import CodecError
    kind, field = commands[frame.command]
    oneway = frame.command in (24034, 24036, 24038)
    # The PC client sends GetClueLocation as a Push and listens for 24033.
    if oneway or (frame.command == 24032 and frame.index == 0):
        connection._validate_auxiliary_push_header(frame)
        try:
            request = connection._plan._codec.decode(f'p24_pb.cs_{frame.command}', frame.body)
        except CodecError:
            connection._reject(frame.command, 'chapter19-payload-invalid')
        if type(request) is not dict or set(request) != {field}:
            connection._reject(frame.command, 'chapter19-payload-invalid')
    else:
        request = connection._decode_owned_rpc(frame, f'p24_pb.cs_{frame.command}',
                                                'chapter19-payload-invalid', {field})
    try:
        now = connection._plan._now()
        settings = connection._plan._settings_store.snapshot()
        current, own, values = _candidate(connection._plan, settings, sys.modules[__name__], now)
        target = request[field]
        if kind == 'chapter19_day':
            if (type(target) is not dict or set(target) != {'chapter_id', 'day', 'status'}
                    or target['chapter_id'] != 10119 or target['status'] != 1):
                _fail()
            target = target['day'] + 1
        params = {}
        if kind == 'chapter19_collect':
            if target not in LOCATIONS or not LOCATIONS[target]['clue']:
                _fail()
            params['clue_id'] = current._state['clues'].get(str(target)) or choice(LOCATIONS[target]['clue'])
        tx = {'kind': kind, 'target_id': target, 'items': [], 'timestamp': now, 'request': params}
        trial, _own, _cost, _refund = current.preview(tx, own, values)
        changed = trial._state != current._state
        setting = ('role_transaction', (tx, settings['revision'])) if changed else None
        if oneway:
            if changed:
                connection._plan._save_setting('role_transaction', tx, settings['revision'])
            return connection._accept_auxiliary_push(frame, 'chapter19_map_updated')
        if kind == 'chapter19_scan':
            clears = _clears(values)
            found = [lid for lid in MAPS[target]['location_list'] if LOCATIONS[lid]['need_scan']
                     and _location_available(lid, clears) and str(lid) not in current._state['clues']]
            response = {'result': 0, 'location_id_list': found}
        else:
            response = {'result': 0, 'map_id': LOCATION_MAP[target],
                        'clue_location': {'location_id': target, 'clue_id': params['clue_id']}}
        return connection._encode_owned_rpc_reply(frame, frame.command + 1,
            f'p24_pb.sc_{frame.command + 1}', 'chapter19_map_updated', setting=setting,
            response_values=response)
    except (ValueError, KeyError, TypeError):
        if oneway:
            connection._reject(frame.command, 'chapter19-operation-invalid')
        return connection._encode_owned_rpc_reply(frame, frame.command + 1,
            f'p24_pb.sc_{frame.command + 1}', 'chapter19_map_rejected', response_values={'result': 2})
