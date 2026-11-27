"""Pure Quanzhou quest, position, and voyage state transitions."""

from copy import deepcopy
from hashlib import sha256
import json
import math
from uuid import UUID

from . import h09_quanzhou_data as data

STATE_VERSION = 1
POLICY_VERSION = 1
UINT32_MAX = 0xFFFFFFFF
UINT64_MAX = 0xFFFFFFFFFFFFFFFF

ACTION_POSITION = 'save_position'
ACTION_PARAMETER = 'quest_parameter'
ACTION_COMPLETE = 'complete_tasks'
ACTION_CLAIM_MAIN = 'claim_mains'
ACTION_TAKE_MAIN = 'take_main'
ACTION_UNLOCK_FUNCTION = 'unlock_function'
ACTION_BATTLE_BEGIN = 'battle_begin'
ACTION_BATTLE_SETTLE = 'battle_settle'
ACTIONS = frozenset({ACTION_POSITION, ACTION_PARAMETER, ACTION_COMPLETE,
    ACTION_CLAIM_MAIN, ACTION_TAKE_MAIN, ACTION_UNLOCK_FUNCTION,
    ACTION_BATTLE_BEGIN, ACTION_BATTLE_SETTLE})

_STATE_FIELDS = frozenset({'version', 'save_id', 'revision', 'position', 'mains',
    'tasks', 'functions', 'sea_completed', 'sea_skills', 'latest'})
_EVENT_FIELDS = frozenset({'policy', 'ruleset_sha256', 'schema_sha256', 'save_id',
    'state_sha256', 'revision', 'timestamp', 'action', 'body'})
POSITION_FIELDS = ('position_x', 'position_y', 'position_z',
                   'rotation_x', 'rotation_y', 'rotation_z', 'rotation_w')


class QuanzhouError(ValueError):
    pass


def _fail(code):
    raise QuanzhouError('quanzhou-' + code)


def _uint(value, maximum=UINT32_MAX, *, positive=False):
    if type(value) is not int or (value <= 0 if positive else value < 0) or value > maximum:
        _fail('integer-invalid')
    return value


def _save_id(value):
    if type(value) is not str:
        _fail('save-id-invalid')
    try:
        parsed = UUID(value)
    except (ValueError, AttributeError):
        _fail('save-id-invalid')
    if parsed.version != 4 or str(parsed) != value:
        _fail('save-id-invalid')
    return value


def canonical_json(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'),
                      ensure_ascii=True, allow_nan=False).encode('ascii')


def state_sha256(state):
    return sha256(canonical_json(state)).hexdigest()


def _main_rows():
    return {ident: {'id': ident, 'status': 0, 'expired_timestamp': 0, 'task_list': []}
            for ident in data.MAINS}


def _task_rows():
    return {ident: {'id': ident, 'status': -100, 'progress': 0}
            for ident in data.TASKS}


def _id_list(values, allowed, label):
    if type(values) is not list or len(values) > len(allowed):
        _fail(label + '-invalid')
    seen = set()
    for value in values:
        ident = _uint(value, positive=True)
        if ident not in allowed or ident in seen:
            _fail(label + '-invalid')
        seen.add(ident)
    return sorted(seen)


def _valid_position(position):
    if position is None:
        return None
    if type(position) is not dict or set(position) != {'stage_id', 'map_status', *POSITION_FIELDS}:
        _fail('position-invalid')
    if position['stage_id'] != data.MAP_ID or position['map_status'] != 0:
        _fail('position-invalid')
    for field in POSITION_FIELDS:
        value = position[field]
        if type(value) not in (int, float) or not math.isfinite(value) or abs(value) > 10_000_000:
            _fail('position-invalid')
    return {key: position[key] for key in ('stage_id', 'map_status', *POSITION_FIELDS)}


def validate_state(state):
    if type(state) is not dict or set(state) != _STATE_FIELDS:
        _fail('state-invalid')
    if type(state['version']) is not int or state['version'] != STATE_VERSION:
        _fail('state-version-invalid')
    _save_id(state['save_id'])
    _uint(state['revision'], UINT64_MAX)
    position = _valid_position(state['position'])
    if type(state['mains']) is not dict or set(state['mains']) != set(data.MAINS):
        _fail('state-mains-invalid')
    mains = {}
    for ident, row in state['mains'].items():
        if (type(ident) is not int or ident not in data.MAINS or type(row) is not dict
                or set(row) != {'id', 'status', 'expired_timestamp', 'task_list'}
                or type(row['id']) is not int or row['id'] != ident
                or type(row['status']) is not int or row['status'] not in (0, 1, 2, 3, 9)
                or type(row['expired_timestamp']) is not int or row['expired_timestamp'] != 0
                or type(row['task_list']) is not list):
            _fail('state-main-row-invalid')
        mains[ident] = {'id': ident, 'status': row['status'], 'expired_timestamp': 0, 'task_list': []}
    if type(state['tasks']) is not dict or set(state['tasks']) != set(data.TASKS):
        _fail('state-tasks-invalid')
    tasks = {}
    for ident, row in state['tasks'].items():
        if (type(ident) is not int or ident not in data.TASKS or type(row) is not dict
                or set(row) != {'id', 'status', 'progress'} or type(row['id']) is not int
                or row['id'] != ident or type(row['status']) is not int
                or row['status'] not in (-101, -100, 0, 1)
                or type(row['progress']) is not int or row['progress'] < 0):
            _fail('state-task-row-invalid')
        tasks[ident] = {'id': ident, 'status': row['status'],
                        'progress': min(row['progress'], data.TASKS[ident]['need'])}
    functions = _id_list(state['functions'], frozenset(data.FUNCTIONS), 'state-functions')
    completed = _id_list(state['sea_completed'], frozenset(data.SEA_STAGES), 'state-sea-stages')
    skills = _id_list(state['sea_skills'], frozenset(data.SEA_SKILLS), 'state-sea-skills')
    latest = state['latest']
    if latest is not None:
        if (type(latest) is not dict or set(latest) != {
                'kind', 'dest', 'stage', 'activity', 'bid', 'hero_refs'}
                or latest.get('kind') not in (84, 85)
                or type(latest.get('hero_refs')) is not list
                or len(latest['hero_refs']) > 3):
            _fail('state-battle-invalid')
        _uint(latest['dest'], positive=True)
        _uint(latest['stage'], positive=True)
        _uint(latest['activity'])
        _uint(latest['bid'], UINT64_MAX, positive=True)
        seen_heroes = set()
        for ref in latest['hero_refs']:
            if (type(ref) is not dict or set(ref) != {'hero_id', 'hero_type'}
                    or type(ref['hero_id']) is not int or ref['hero_id'] <= 0
                    or type(ref['hero_type']) is not int or ref['hero_type'] not in (1, 2)
                    or ref['hero_id'] in seen_heroes):
                _fail('state-battle-invalid')
            seen_heroes.add(ref['hero_id'])
    return {'version': STATE_VERSION, 'save_id': state['save_id'], 'revision': state['revision'],
        'position': position, 'mains': mains, 'tasks': tasks, 'functions': functions,
        'sea_completed': completed, 'sea_skills': skills, 'latest': deepcopy(latest)}


def fresh_state(save_id, *, fresh):
    if fresh is not True:
        _fail('fresh-required')
    return validate_state({'version': STATE_VERSION, 'save_id': _save_id(save_id), 'revision': 0,
        'position': None, 'mains': _main_rows(), 'tasks': _task_rows(), 'functions': [],
        'sea_completed': [], 'sea_skills': [], 'latest': None})


def _legacy_quests(provider, mains, tasks):
    if type(provider) is not dict:
        _fail('legacy-quest-provider-invalid')
    rows = provider.get('quest_list', [])
    if type(rows) is not list:
        _fail('legacy-quest-provider-invalid')
    for row in rows:
        if type(row) is not dict or type(row.get('id')) is not int or row['id'] not in mains:
            continue
        if row.get('status') in (0, 1, 2, 3, 9):
            mains[row['id']]['status'] = row['status']
        task_rows = row.get('task_list', [])
        if type(task_rows) is not list:
            _fail('legacy-quest-provider-invalid')
        for task in task_rows:
            ident = task.get('id') if type(task) is dict else None
            if type(ident) is not int or ident not in tasks:
                continue
            if (data.TASKS[ident]['main_task_id'] != row['id']
                    or task.get('status') not in (-101, -100, 0, 1)
                    or type(task.get('progress', 0)) is not int or task.get('progress', 0) < 0):
                _fail('legacy-task-row-invalid')
            tasks[ident].update(status=task['status'],
                                progress=min(task.get('progress', 0), data.TASKS[ident]['need']) )


def adopt_state(save_id, providers):
    if type(providers) is not dict:
        _fail('providers-invalid')
    mains, tasks = _main_rows(), _task_rows()
    _legacy_quests(providers.get(28801, {'quest_list': []}), mains, tasks)
    position_provider = providers.get(79601, {'activity_id': data.ACTIVITY_ID, 'stage_list': []})
    if type(position_provider) is not dict or position_provider.get('activity_id') != data.ACTIVITY_ID:
        _fail('legacy-position-provider-invalid')
    positions = position_provider.get('stage_list', [])
    if type(positions) is not list or len(positions) > 1:
        _fail('legacy-position-provider-invalid')
    position = _valid_position(positions[0]) if positions else None
    function_provider = providers.get(28837, {'sys_id_list': []})
    if type(function_provider) is not dict:
        _fail('legacy-function-provider-invalid')
    all_functions = function_provider.get('sys_id_list', [])
    if type(all_functions) is not list:
        _fail('legacy-functions-invalid')
    functions = _id_list([ident for ident in all_functions if _uint(ident, positive=True) in data.FUNCTIONS],
                         data.FUNCTIONS, 'legacy-functions')
    sea_provider = providers.get(86035, {'data': {'affix': [], 'stage_id_list': []}})
    if type(sea_provider) is not dict or type(sea_provider.get('data')) is not dict:
        _fail('legacy-sea-provider-invalid')
    sea = sea_provider['data']
    completed = _id_list(sea.get('stage_id_list', []), frozenset(data.SEA_STAGES), 'legacy-sea-stages')
    skills = _id_list(sea.get('affix', []), frozenset(data.SEA_SKILLS), 'legacy-sea-skills')
    state = {'version': STATE_VERSION, 'save_id': _save_id(save_id), 'revision': 0,
        'position': position, 'mains': mains, 'tasks': tasks, 'functions': functions,
        'sea_completed': completed, 'sea_skills': skills, 'latest': None}
    return validate_state(state)


def _merge_owned(original, projected, owned, key):
    """Retain native order and rows owned by other activities in shared providers."""
    pending = {key(row): row for row in projected}
    result = []
    for row in original:
        ident = key(row)
        if ident not in owned:
            result.append(deepcopy(row))
        elif ident in pending:
            result.append(pending.pop(ident))
    return result + list(pending.values())


def render(state, providers=None):
    checked = validate_state(state)
    mains, tasks = checked['mains'], checked['tasks']
    quest_rows = []
    for mid, main in sorted(mains.items()):
        if main['status'] == 0:
            continue
        task_list = [deepcopy(tasks[tid]) for tid, cfg in sorted(data.TASKS.items())
                     if cfg['main_task_id'] == mid and tasks[tid]['status'] >= 0]
        quest_rows.append({'id': mid, 'status': main['status'],
                           'expired_timestamp': 0, 'task_list': task_list})
    functions = list(checked['functions'])
    if providers is not None:
        original = providers.get(28801, {}).get('quest_list', [])
        by_id = {row['id']: row for row in original}
        for quest in quest_rows:
            prior = by_id.get(quest['id'], {})
            quest['task_list'] = _merge_owned(prior.get('task_list', ()), quest['task_list'],
                                               data.TASKS, lambda task: task['id'])
        quest_rows = _merge_owned(original, quest_rows, data.MAINS, lambda quest: quest['id'])
        functions = _merge_owned(providers.get(28837, {}).get('sys_id_list', ()), functions,
                                 data.FUNCTIONS, lambda ident: ident)
    return {
        79601: {'activity_id': data.ACTIVITY_ID,
                'stage_list': [deepcopy(checked['position'])] if checked['position'] else []},
        28801: {'quest_list': quest_rows},
        28837: {'sys_id_list': functions},
        86035: {'data': {'affix': list(checked['sea_skills']),
                         'stage_id_list': list(checked['sea_completed'])}},
    }


def _condition_met(state, condition_id, user_level):
    cfg = data.CONDITIONS.get(condition_id)
    if cfg is None:
        _fail('condition-missing')
    params = cfg['params']
    if cfg['type'] == 100:
        return all(state['mains'].get(ident, {}).get('status') == 9 for ident in params)
    if cfg['type'] == 101:
        return all(state['tasks'].get(ident, {}).get('status') == 1 for ident in params)
    if cfg['type'] == 1014:
        return type(user_level) is int and user_level >= params[0]
    if cfg['type'] == 4001:
        return True
    return False


def _conjunction(values, op):
    values = list(values)
    return not values or (all(values) if op == 2 else any(values))


def _advance(state, user_level):
    for mid, cfg in data.MAINS.items():
        main = state['mains'][mid]
        if main['status'] not in (0, 1):
            continue
        unlock = cfg.get('unlock_param') or []
        if type(unlock) is str:
            unlock = []
        if _conjunction((_condition_met(state, ident, user_level) for ident in unlock),
                        cfg['unlock_operation']):
            main['status'] = 2 if cfg['receive_npc'] else 3
    for tid, cfg in data.TASKS.items():
        task = state['tasks'][tid]
        main = state['mains'][cfg['main_task_id']]
        if task['status'] != -100 or main['status'] != 3:
            continue
        if _conjunction((state['tasks'].get(ident, {}).get('status') == 1
                         for ident in cfg['pre_task_id']), cfg['pre_operation']):
            task['status'] = 0


def _update_skills(state):
    finished = {ident for ident, row in state['tasks'].items() if row['status'] == 1}
    state['sea_skills'] = sorted(ident for ident, row in data.SEA_SKILLS.items()
                                 if row['task_id'] in finished)


def _body(action, body):
    if type(action) is not str or action not in ACTIONS or type(body) is not dict:
        _fail('action-invalid')
    expected = {
        ACTION_POSITION: {'position'}, ACTION_PARAMETER: {'param', 'value'},
        ACTION_COMPLETE: {'task_ids'}, ACTION_CLAIM_MAIN: {'main_ids'},
        ACTION_TAKE_MAIN: {'main_id'}, ACTION_UNLOCK_FUNCTION: {'sys_id'},
        ACTION_BATTLE_BEGIN: {'kind', 'dest', 'activity', 'stage', 'bid', 'hero_refs'},
        ACTION_BATTLE_SETTLE: {'identity', 'outcome', 'report'},
    }[action]
    if set(body) != expected:
        _fail('action-body-invalid')
    result = deepcopy(body)
    if action == ACTION_POSITION:
        if body.get('position') is None:
            _fail('position-invalid')
        result['position'] = _valid_position(body.get('position'))
    elif action == ACTION_PARAMETER:
        if type(body.get('param')) is not int or type(body.get('value')) is not int:
            _fail('parameter-invalid')
        if not 0 <= body['value'] <= UINT32_MAX:
            _fail('parameter-invalid')
    elif action == ACTION_COMPLETE:
        ids = body.get('task_ids')
        if type(ids) is not list or not 0 < len(ids) <= len(data.TASKS):
            _fail('task-ids-invalid')
        if any(type(ident) is not int or ident not in data.TASKS for ident in ids) or len(set(ids)) != len(ids):
            _fail('task-ids-invalid')
        result['task_ids'] = list(ids)
    elif action == ACTION_CLAIM_MAIN:
        ids = body.get('main_ids')
        if type(ids) is not list or not 0 < len(ids) <= len(data.MAINS):
            _fail('main-ids-invalid')
        if any(type(ident) is not int or ident not in data.MAINS for ident in ids) or len(set(ids)) != len(ids):
            _fail('main-ids-invalid')
        result['main_ids'] = list(ids)
    elif action == ACTION_TAKE_MAIN:
        if type(body.get('main_id')) is not int or body['main_id'] not in data.MAINS:
            _fail('main-id-invalid')
    elif action == ACTION_UNLOCK_FUNCTION:
        sid = body.get('sys_id')
        if type(sid) is not int or sid not in data.FUNCTIONS:
            _fail('function-id-invalid')
    elif action == ACTION_BATTLE_BEGIN:
        for field in ('kind', 'dest', 'activity', 'stage', 'bid', 'hero_refs'):
            if field not in body:
                _fail('battle-entry-invalid')
        if (type(body['kind']) is not int or body['kind'] not in (84, 85)
                or type(body['hero_refs']) is not list or len(body['hero_refs']) > 3):
            _fail('battle-entry-invalid')
        seen = set()
        for ref in body['hero_refs']:
            if (type(ref) is not dict or set(ref) != {'hero_id', 'hero_type'}
                    or type(ref['hero_id']) is not int or ref['hero_id'] <= 0
                    or type(ref['hero_type']) is not int or ref['hero_type'] not in (1, 2)
                    or ref['hero_id'] in seen):
                _fail('battle-entry-invalid')
            seen.add(ref['hero_id'])
        _uint(body['dest'], positive=True); _uint(body['activity']); _uint(body['stage'], positive=True)
        _uint(body['bid'], UINT64_MAX, positive=True)
    else:
        identity = body.get('identity')
        if (type(identity) is not dict or set(identity) != {
                'kind', 'dest', 'stage', 'activity', 'bid', 'hero_refs'}
                or type(body.get('outcome')) is not int):
            _fail('battle-settlement-invalid')
        _uint(identity.get('kind'), positive=True)
        if identity['kind'] not in (84, 85):
            _fail('battle-settlement-invalid')
        _uint(identity.get('dest'), positive=True); _uint(identity.get('stage'), positive=True)
        _uint(identity.get('activity')); _uint(identity.get('bid'), UINT64_MAX, positive=True)
        if type(identity.get('hero_refs')) is not list:
            _fail('battle-settlement-invalid')
        if body['outcome'] not in (1, 2, 3):
            _fail('battle-settlement-invalid')
        report = body.get('report')
        if (type(report) is not dict or set(report) != {'elapsed_ms'}
                or type(report.get('elapsed_ms')) is not int or report['elapsed_ms'] < 0):
            _fail('battle-report-invalid')
    return result


def prepare_intent(state, action, body, timestamp):
    checked = validate_state(state)
    ts = _uint(timestamp, UINT64_MAX, positive=True)
    event = {'policy': POLICY_VERSION, 'ruleset_sha256': data.RULES_SHA256,
        'schema_sha256': __import__('v5_server.business.h06_session', fromlist=['SCHEMA_SHA256']).SCHEMA_SHA256,
        'save_id': checked['save_id'], 'state_sha256': state_sha256(checked),
        'revision': checked['revision'], 'timestamp': ts,
        'action': action, 'body': _body(action, body)}
    validate_intent(event)
    return event


def validate_intent(event):
    if type(event) is not dict or set(event) != _EVENT_FIELDS:
        _fail('intent-invalid')
    if event['policy'] != POLICY_VERSION or event['ruleset_sha256'] != data.RULES_SHA256:
        _fail('intent-rules-invalid')
    from .h06_session import SCHEMA_SHA256
    if event['schema_sha256'] != SCHEMA_SHA256:
        _fail('intent-schema-invalid')
    _save_id(event['save_id'])
    if type(event['state_sha256']) is not str or len(event['state_sha256']) != 64:
        _fail('intent-state-hash-invalid')
    _uint(event['revision'], UINT64_MAX)
    _uint(event['timestamp'], UINT64_MAX, positive=True)
    _body(event['action'], event['body'])
    return deepcopy(event)


def _main_rewards(main_id):
    return [(int(item), int(amount)) for item, amount in data.MAINS[main_id]['reward']]


def _sea_rewards(sea_id):
    reward_id = int(data.SEA_STAGES[sea_id]['reward'])
    if reward_id == 0:
        return []
    drop = data.DROPS.get(reward_id)
    if drop is None or drop.get('weight_drop') or drop.get('random_drop'):
        _fail('sea-drop-unsupported')
    rewards = []
    for item, amount, chance in drop['base_drop']:
        if chance != 100 or amount <= 0:
            _fail('sea-drop-invalid')
        rewards.append((int(item), int(amount)))
    return rewards


def _battle_tasks(state, stage):
    for tid, cfg in data.TASKS.items():
        if cfg['condition'] not in (330001, 330002) or stage not in cfg['additional_parameter']:
            continue
        task = state['tasks'][tid]
        if task['status'] == 0 and state['mains'][cfg['main_task_id']]['status'] == 3:
            task['progress'] = min(cfg['need'], task['progress'] + 1)


def apply_intent(state, event, *, user_level=1):
    before = validate_state(state)
    checked = validate_intent(event)
    if (checked['save_id'] != before['save_id'] or checked['revision'] != before['revision']
            or checked['state_sha256'] != state_sha256(before)):
        _fail('stale-intent')
    after = deepcopy(before)
    body, action = checked['body'], checked['action']
    rewards = []
    completed_before = set(before['sea_completed'])
    old_mains = deepcopy(before['mains'])
    old_tasks = deepcopy(before['tasks'])
    old_functions = list(before['functions'])
    old_position = deepcopy(before['position'])
    old_sea = list(before['sea_completed'])
    if action == ACTION_POSITION:
        after['position'] = deepcopy(body['position'])
    elif action == ACTION_PARAMETER:
        param, value = body['param'], body['value']
        if param == 0:
            if value != 1:
                _fail('parameter-refresh-invalid')
        else:
            cfg = data.TASKS.get(param)
            if cfg is None or cfg['condition'] != 60:
                _fail('parameter-not-client-owned')
            task = after['tasks'][param]
            if task['status'] != 0 and not (task['status'] == 1 and value <= task['progress']):
                _fail('task-inactive')
            task['progress'] = min(cfg['need'], max(task['progress'], value))
    elif action == ACTION_COMPLETE:
        for tid in body['task_ids']:
            cfg, task = data.TASKS[tid], after['tasks'][tid]
            main = after['mains'][cfg['main_task_id']]
            if not (task['status'] == 1 or (task['status'] == 0 and main['status'] == 3
                    and task['progress'] >= cfg['need'])):
                _fail('task-incomplete')
        for tid in body['task_ids']:
            after['tasks'][tid]['status'] = 1
    elif action == ACTION_CLAIM_MAIN:
        for mid in body['main_ids']:
            cfg, main = data.MAINS[mid], after['mains'][mid]
            end_task = after['tasks'][cfg['end_task_id']]
            if not (main['status'] == 9 or (main['status'] == 3 and end_task['status'] == 1)):
                _fail('main-incomplete')
        for mid in body['main_ids']:
            main = after['mains'][mid]
            if main['status'] == 9:
                continue
            main['status'] = 9
            rewards.extend(_main_rewards(mid))
            for tid, cfg in data.TASKS.items():
                if cfg['main_task_id'] == mid and after['tasks'][tid]['status'] != 1:
                    after['tasks'][tid]['status'] = -101
    elif action == ACTION_TAKE_MAIN:
        main = after['mains'][body['main_id']]
        if main['status'] not in (2, 3, 9):
            _fail('main-not-receivable')
        if main['status'] != 9:
            main['status'] = 3
    elif action == ACTION_UNLOCK_FUNCTION:
        sid = body['sys_id']
        cfg = data.FUNCTIONS[sid]
        if not _condition_met(after, int(cfg['condition_id']), user_level):
            _fail('function-locked')
        if sid not in after['functions']:
            after['functions'].append(sid)
            after['functions'].sort()
    elif action == ACTION_BATTLE_BEGIN:
        kind, dest = body['kind'], body['dest']
        if after['latest'] is not None and after['latest'].get('bid') == body['bid']:
            _fail('battle-id-reused')
        if kind == 84:
            sea_id = dest
            stage = data.SEA_STAGES.get(sea_id)
            if stage is None or stage['stage_id'] != body['stage'] or body['activity'] not in (0, data.CHILD_ACTIVITY_ID):
                _fail('sea-entry-mismatch')
            if stage['type'] == 2:
                if after['tasks'].get(11109001, {}).get('status') != 1:
                    _fail('sea-challenge-locked')
                if stage['pre_stage'] and stage['pre_stage'] not in after['sea_completed']:
                    _fail('sea-stage-locked')
            else:
                related = [tid for tid, cfg in data.SEA_TASKS.items()
                           if cfg['additional_parameter'] == [stage['stage_id']]]
                if not related or not any(after['tasks'][tid]['status'] in (0, 1) for tid in related):
                    _fail('sea-story-locked')
        else:
            stage = data.SAND_BATTLES.get(dest)
            if stage is None or dest != body['stage'] or body['activity'] != data.CHILD_ACTIVITY_ID:
                _fail('sand-entry-mismatch')
            related = [tid for tid, cfg in data.SAND_TASKS.items()
                       if cfg['additional_parameter'] == [dest]]
            if not related or not any(after['tasks'][tid]['status'] in (0, 1) for tid in related):
                _fail('sand-stage-locked')
            expected = [{'hero_id': trial, 'hero_type': 2}
                        for hero, trial in stage['hero_list'] if hero and trial]
            if body['hero_refs'] != expected:
                _fail('sand-trial-team-invalid')
        after['latest'] = {'kind': kind, 'dest': dest, 'stage': body['stage'],
            'activity': body['activity'], 'bid': body['bid'],
            'hero_refs': deepcopy(body['hero_refs'])}
    else:
        identity = body['identity']
        if after['latest'] is None or identity != after['latest']:
            _fail('battle-identity-stale')
        if identity['bid'] <= 0 or identity['stage'] <= 0:
            _fail('battle-identity-invalid')
        if body['outcome'] == 1:
            if identity['kind'] == 84:
                sea_id = identity['dest']
                if sea_id not in after['sea_completed']:
                    rewards.extend(_sea_rewards(sea_id))
                    after['sea_completed'].append(sea_id)
                    after['sea_completed'].sort()
                _battle_tasks(after, identity['stage'])
            else:
                _battle_tasks(after, identity['stage'])
        after['latest'] = None
    _advance(after, user_level)
    _update_skills(after)
    if after['revision'] == UINT64_MAX:
        _fail('sequence-overflow')
    after['revision'] += 1
    after = validate_state(after)
    before_providers, next_providers = render(before), render(after)
    quest_changes = []
    old_payload, new_payload = before_providers[28801]['quest_list'], next_providers[28801]['quest_list']
    old_by_id = {row['id']: row for row in old_payload}
    quest_changes = [row for row in new_payload if old_by_id.get(row['id']) != row]
    notifications = []
    if quest_changes:
        notifications.append({'cmd': 28803, 'schema': 'p28_pb.sc_28803',
                              'body': {'quest_list': quest_changes}})
    skill_changed = before_providers[86035]['data']['affix'] != next_providers[86035]['data']['affix']
    sea_changed = before_providers[86035]['data']['stage_id_list'] != next_providers[86035]['data']['stage_id_list']
    publish_sea = ((action == ACTION_BATTLE_SETTLE and sea_changed)
                   or (action in (ACTION_COMPLETE, ACTION_CLAIM_MAIN) and skill_changed))
    if publish_sea:
        notifications.append({'cmd': 86035, 'schema': 'p86_pb.sc_86035',
                              'body': deepcopy(next_providers[86035])})
    effects = {'action': action, 'before_sha256': state_sha256(before),
        'after_sha256': state_sha256(after), 'provider_79601': next_providers[79601],
        'provider_28801': next_providers[28801], 'provider_28837': next_providers[28837],
        'provider_86035': next_providers[86035], 'notifications': notifications,
        'reward_list': [{'id': ident, 'num': amount} for ident, amount in rewards],
        'first_clear': (action == ACTION_BATTLE_SETTLE and body['outcome'] == 1
                        and body['identity']['kind'] == 84
                        and body['identity']['dest'] not in completed_before),
        'main_claimed': [mid for mid in body.get('main_ids', [])
                         if old_mains[mid]['status'] != 9] if action == ACTION_CLAIM_MAIN else []}
    return after, effects


def validate_body(action, body):
    return _body(action, body)


__all__ = ['QuanzhouError', 'STATE_VERSION', 'POLICY_VERSION', 'ACTION_POSITION',
    'ACTION_PARAMETER', 'ACTION_COMPLETE', 'ACTION_CLAIM_MAIN', 'ACTION_TAKE_MAIN',
    'ACTION_UNLOCK_FUNCTION', 'ACTION_BATTLE_BEGIN', 'ACTION_BATTLE_SETTLE', 'ACTIONS',
    'fresh_state', 'adopt_state', 'validate_state', 'render', 'state_sha256',
    'validate_body', 'prepare_intent', 'validate_intent', 'apply_intent']
