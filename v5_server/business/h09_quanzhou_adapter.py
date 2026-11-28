"""Quanzhou login projection and native RPC adapter over the role SQLite CAS."""
from copy import deepcopy

from . import h09_quanzhou as engine
from . import h09_quanzhou_data as data
from . import h09_quanzhou_projector as mode

_FIELDS = {
    79602: ({'activity_id', 'stage_list'}, {'stage_list'}),
    28820: ({'quest_id_list'}, {'quest_id_list'}),
    28822: ({'quest_task_id'}, {'quest_task_id'}),
    28830: ({'quest_id'}, set()),
    28832: ({'param', 'value'}, set()),
    28834: ({'sys_id'}, set()),
}
_ACTIONS = {
    79602: engine.ACTION_POSITION,
    28820: engine.ACTION_CLAIM_MAIN,
    28822: engine.ACTION_COMPLETE,
    28830: engine.ACTION_TAKE_MAIN,
    28832: engine.ACTION_PARAMETER,
    28834: engine.ACTION_UNLOCK_FUNCTION,
}


def login_available(plan):
    from .h07_account_snapshot import FRESH_POLICY_V13, configured_fresh_policy
    if configured_fresh_policy(plan._seed) is FRESH_POLICY_V13:
        return True
    for row in plan._provider_records:
        cmd, values = row['command'], row['values']
        if cmd == 79601 and values.get('activity_id') == data.ACTIVITY_ID:
            return True
        if cmd == 11001 and any(activity['activity_id'] in (data.ACTIVITY_ID, data.CHILD_ACTIVITY_ID)
                                for activity in values.get('activity_list', ())):
            return True
        if cmd == 28801 and any(quest['id'] in data.MAINS for quest in values.get('quest_list', ())):
            return True
        if cmd == 28837 and any(ident in data.FUNCTIONS for ident in values.get('sys_id_list', ())):
            return True
        if cmd == 86035:
            sea = values.get('data', {})
            if (any(ident in data.SEA_STAGES for ident in sea.get('stage_id_list', ())) or
                    any(ident in data.SEA_SKILLS for ident in sea.get('affix', ()))):
                return True
    return False


def available(plan):
    return (getattr(plan, '_sqlite_runtime', None) is not None
            and getattr(plan, '_settings_store', None) is not None
            and getattr(plan, '_role_transactions_enabled', False)
            and login_available(plan))


def context(plan):
    runtime = getattr(plan, '_sqlite_runtime', None)
    if runtime is None:
        raise ValueError('quanzhou-sql-required')
    return {'version': 1, 'save_id': engine._save_id(runtime.store.save_id)}


def _seed_values(plan):
    from .h07_gear_rpc import _seed_values as get_values
    values = dict(get_values(plan))
    if available(plan):
        values[mode.REPLAY_KEY] = context(plan)
        if type(values.get(11001)) is dict:
            values[11001] = activity_overlay(values[11001])
    return values


def _current(plan, values):
    runtime = getattr(plan, '_sqlite_runtime', None)
    if runtime is None:
        raise ValueError('quanzhou-sql-required')
    found = runtime.role_state.get('gear_projectors', {}).get(mode.REPLAY_KEY)
    if found is None:
        return mode.Projector(values)
    if type(found) is not mode.Projector:
        raise ValueError('quanzhou-projector-invalid')
    return deepcopy(found)


def _apply_dto(projector, dto):
    if type(dto) is not dict or set(dto) != {'effects', 'changed', 'state'}:
        raise ValueError('quanzhou-private-response-invalid')
    projector._state = deepcopy(dto['state'])
    projector._effects = deepcopy(dto['effects'])
    projector._changed = dto['changed']
    projector.validate_current()
    return projector


def activity_overlay(provider):
    if type(provider) is not dict or type(provider.get('activity_list')) is not list:
        raise ValueError('quanzhou-activity-provider-invalid')
    result = deepcopy(provider)
    rows = result['activity_list']
    positions = {}
    for index, row in enumerate(rows):
        ident = row.get('activity_id') if type(row) is dict else None
        if type(ident) is not int or ident <= 0 or ident in positions:
            raise ValueError('quanzhou-activity-row-invalid')
        positions[ident] = index
    native = (
        (data.ACTIVITY_ID, data.CONTRACT['activity']),
        (data.CHILD_ACTIVITY_ID, data.CONTRACT['child_activity']),
    )
    for ident, cfg in native:
        row = {'activity_id': ident, 'start_time': 1577836800,
            'stop_time': 0xFFFFFFFF, 'state': 1,
            'theme': int(cfg['activity_theme']),
            'template': int(cfg['activity_template']),
            'sub_activity_id_list': [int(item) for item in cfg.get('sub_activity_list', [])]}
        position = positions.get(ident)
        if position is None:
            positions[ident] = len(rows)
            rows.append(row)
        else:
            rows[position] = row
    return result


def activity_open(values, now):
    provider = values.get(11001) if type(values) is dict else None
    if type(provider) is not dict or type(provider.get('activity_list')) is not list:
        return False
    by_id = {row['activity_id']: row for row in provider['activity_list']
             if type(row) is dict and type(row.get('activity_id')) is int}
    for ident in (data.ACTIVITY_ID, data.CHILD_ACTIVITY_ID):
        row = by_id.get(ident)
        if type(row) is not dict:
            return False
        start, stop, state = row.get('start_time'), row.get('stop_time'), row.get('state')
        if (type(start) is not int or type(stop) is not int or type(state) is not int
                or not start <= now < stop or state != 1):
            return False
    return True


def initialization_values(plan, settings, now):
    if not available(plan):
        return None
    values = _seed_values(plan)
    projector = _current(plan, values)
    state = projector.current(values, user_level=_user_level(values))
    rendered = engine.render(state, values)
    raw = {row['command']: row['values'] for row in plan._provider_records}
    if state['position'] is None and type(raw.get(79601)) is dict and 'stage_list' not in raw[79601]:
        rendered[79601] = {'activity_id': data.ACTIVITY_ID}
    if (not state['sea_completed'] and not state['sea_skills']
            and (type(raw.get(86035)) is not dict or 'data' not in raw[86035])):
        rendered[86035] = {'data': {}}
    return rendered


def _user_level(values):
    provider = values.get(12009)
    level = provider.get('user_level') if type(provider) is dict else None
    return level if type(level) is int and level >= 1 else 1


def _observation(plan, settings, now):
    values = _seed_values(plan)
    _, _, initial, sources = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False)
    private = {mode.REPLAY_KEY: None}
    own, balances, after_sources, _ = plan._role_projection(
        now, settings, initial, sources, private_projectors=private,
        provider_commands=set(mode.PROVIDER_COMMANDS))
    projector = _apply_dto(mode.Projector(values), private[mode.REPLAY_KEY])
    state = projector.current(values, user_level=_user_level(values))
    return {'settings': settings, 'now': now, 'values': values, 'projector': projector,
        'state': state, 'own': own, 'balances': balances, 'sources': after_sources,
        'initial': initial, 'initial_sources': sources}


def preview(plan, settings, now, action, body, *, observation=None):
    observed = _observation(plan, settings, now) if observation is None else observation
    if type(observed) is not dict or observed.get('settings') is not settings or observed.get('now') != now:
        raise ValueError('quanzhou-observation-invalid')
    transaction = mode.make_intent(observed['projector'], action, body, now, observed['values'])
    candidate = deepcopy(settings)
    candidate['role_transactions'].append(transaction)
    private = {mode.REPLAY_KEY: None}
    own, balances, sources, _ = plan._role_projection(
        now, candidate, observed['initial'], observed['initial_sources'],
        private_projectors=private, provider_commands=set())
    dto = private[mode.REPLAY_KEY]
    if (type(dto) is not dict or set(dto) != {'effects', 'changed', 'state'}
            or type(dto['effects']) is not dict or type(dto['changed']) is not bool):
        raise ValueError('quanzhou-private-response-invalid')
    notifications = []
    for row in dto['effects'].get('notifications', []):
        if (type(row) is not dict or set(row) != {'cmd', 'schema', 'body'}
                or row['cmd'] not in (28803, 86035) or type(row['body']) is not dict):
            raise ValueError('quanzhou-notification-invalid')
        expected_schema = 'p28_pb.sc_28803' if row['cmd'] == 28803 else 'p86_pb.sc_86035'
        if row['schema'] != expected_schema:
            raise ValueError('quanzhou-notification-invalid')
        notifications.append((row['cmd'], row['schema'], deepcopy(row['body'])))
    from .h07_role_transactions import inventory_notification
    changed = {item for item in set(observed['balances']) | set(balances)
               if observed['balances'].get(item, 0) != balances.get(item, 0)}
    if changed:
        notifications.append(inventory_notification(changed, balances, sources, observed['values']))
    return transaction, dto, notifications, rewards_from_dto(dto)


def rewards_from_dto(dto):
    rows = dto['effects'].get('reward_list')
    if type(rows) is not list:
        raise ValueError('quanzhou-reward-list-invalid')
    return deepcopy(rows)


def _silent_commit(connection, frame, transaction, revision):
    connection._plan._save_setting('role_transaction', transaction, revision)
    if frame.index == 0:
        return connection._accept_auxiliary_push(frame, 'quanzhou_function_unlocked_without_reply')
    connection._last_request_index = frame.index
    connection._last_ack = frame.server_index
    connection._events.append(__import__('v5_server.business.h06_session',
        fromlist=['SessionEvent']).SessionEvent('initialization', frame.command,
                                                'quanzhou_function_unlocked_without_reply'))
    return ()


def handle_rpc(connection, frame):
    spec = _FIELDS.get(frame.command)
    if spec is None:
        return None
    fields, repeated = spec
    native_unlock = frame.command == 28834 and frame.index == 0
    request = connection._decode_owned_rpc(frame, f'p{frame.command // 1000}_pb.cs_{frame.command}',
        'quanzhou-payload-invalid', fields, repeated_fields=repeated, allow_push=frame.command == 28834)
    plan = connection._plan

    def reply(result, *, transaction=None, revision=None, notes=(), reward_list=None):
        if native_unlock:
            return connection._accept_auxiliary_push(frame, 'quanzhou_function_unlock_skipped')
        command = frame.command + 1
        response = {'result': result}
        if frame.command in (28820, 28822):
            response['reward_list'] = [] if reward_list is None else reward_list
        return connection._encode_owned_rpc_reply(frame, command,
            f'p{command // 1000}_pb.sc_{command}',
            'quanzhou-updated' if result == 0 else 'quanzhou-rejected',
            setting=('role_transaction', (transaction, revision)) if transaction is not None else None,
            notifications=list(notes), response_values=response)

    if not available(plan):
        return reply(2)
    try:
        settings = plan._settings_store.snapshot()
        now = plan._now()
        values = _seed_values(plan)
        if not activity_open(values, now):
            return reply(2)
        action = _ACTIONS[frame.command]
        if frame.command == 79602:
            stages = request['stage_list']
            if len(stages) != 1:
                return reply(2)
            body = {'position': stages[0]}
        elif frame.command == 28820:
            body = {'main_ids': request['quest_id_list']}
        elif frame.command == 28822:
            body = {'task_ids': request['quest_task_id']}
        elif frame.command == 28830:
            body = {'main_id': request['quest_id']}
        elif frame.command == 28832:
            body = {'param': request['param'], 'value': request['value']}
        else:
            body = {'sys_id': request['sys_id']}
        observed = None
        if native_unlock:
            observed = _observation(plan, settings, now)
            if request['sys_id'] in observed['state']['functions']:
                return connection._accept_auxiliary_push(frame, 'quanzhou_function_already_unlocked')
        transaction, _dto, notes, rewards = preview(
            plan, settings, now, action, body, observation=observed)
        if frame.command == 28834:
            return _silent_commit(connection, frame, transaction, settings['revision'])
        response_rewards = rewards if frame.command in (28820, 28822) else None
        return reply(0, transaction=transaction, revision=settings['revision'],
            notes=notes, reward_list=response_rewards)
    except engine.QuanzhouError:
        if frame.command == 28834 and frame.index != 0:
            return ()
        return reply(2)
    except ValueError as error:
        if str(error).startswith('quanzhou-'):
            if frame.command == 28834 and frame.index != 0:
                return ()
            return reply(2)
        raise


__all__ = ['available', 'context', 'activity_overlay', 'activity_open',
    'initialization_values', 'preview', 'handle_rpc']
