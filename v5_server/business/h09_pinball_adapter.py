"""Pinball candidate preparation; the connection owns frames and the sole CAS.

Ordinary reports contain no play nonce. Distinct accepted request indices are
distinct reports, as in the frozen APC implementation; a server sequence cannot
identify a retry after reconnect. Boss results use the battle-session bridge.
"""
from copy import deepcopy

from v5_server.business import h09_pinball as engine
from v5_server.business import h09_pinball_projector as mode
from v5_server.business import h09_pinball_rules as rules
from v5_server.business.h09_pinball_task_rules import ACTIVITY_ROWS, WIRE_STOP_TIME

_FIELDS = {89402: ({'stage_id', 'score', 'harm'}, set()),
           89404: ({'activity_id', 'skill_list'}, {'skill_list'})}


def available(plan):
    from v5_server.business.h07_account_snapshot import (
        FRESH_POLICY_V10, MODERN_FRESH_POLICIES, configured_fresh_policy,
    )
    return (getattr(plan, '_sqlite_runtime', None) is not None and
        (configured_fresh_policy(plan._seed) in (FRESH_POLICY_V10, *MODERN_FRESH_POLICIES)
         or any(row['command'] == mode.PROVIDER_COMMAND for row in plan._seed['records'])
         or mode.REPLAY_KEY in plan._sqlite_runtime.role_state.get('gear_projectors', {})))


def context(plan):
    runtime = getattr(plan, '_sqlite_runtime', None)
    if runtime is None:
        raise ValueError('pinball-sql-required')
    task = runtime.task_state.get('projector')
    rows = getattr(task, 'tasks', {})
    return {'version': 1, 'save_id': rules.require_save_id(runtime.store.save_id),
            'legacy_task_progress': {ident: deepcopy(rows[ident])
                for ident in rules.TASKS if ident in rows}}


def current(plan, values):
    context(plan)
    found = plan._sqlite_runtime.role_state.get('gear_projectors', {}).get(mode.REPLAY_KEY)
    if found is None:
        return mode.Projector(values)
    if type(found) is not mode.Projector:
        raise ValueError('pinball-projector-invalid')
    return deepcopy(found)


def activity_overlay(provider):
    if type(provider) is not dict or type(provider.get('activity_list')) is not list:
        raise ValueError('pinball-activity-provider-invalid')
    result = deepcopy(provider)
    positions = {}
    for index, row in enumerate(result['activity_list']):
        ident = row.get('activity_id') if type(row) is dict else None
        if type(ident) is not int or ident <= 0 or ident in positions:
            raise ValueError('pinball-activity-row-invalid')
        positions[ident] = index
    for ident, template, children in ACTIVITY_ROWS:
        row = {'activity_id': ident, 'theme': 38, 'template': template,
               'start_time': 1, 'state': 1, 'stop_time': WIRE_STOP_TIME,
               'sub_activity_id_list': list(children)}
        if ident in positions:
            result['activity_list'][positions[ident]] = row
        else:
            result['activity_list'].append(row)
    return result


def observe(plan, settings, now):
    from v5_server.business.h07_gear_rpc import _seed_values
    values = dict(_seed_values(plan))
    values[-89] = context(plan)
    _, _, initial, sources = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False)
    overlays, private = {}, {mode.REPLAY_KEY: None}
    own, before, before_sources, _ = plan._role_projection(
        now, settings, initial, sources, provider_overlays=overlays,
        provider_commands={89401, 28001, 12009, 50001, 73001}, private_projectors=private)
    values.update(overlays)
    projected = current(plan, values)
    dto = private[mode.REPLAY_KEY]
    if type(dto) is not dict or set(dto) != {'effects', 'changed', 'state'}:
        raise ValueError('pinball-private-response-invalid')
    # Use the candidate DTO when request maintenance has already run.
    projected._state = deepcopy(dto['state'])
    if projected._state is not None:
        projected._provider = engine.render(projected._state)
    state = projected.current(values, now)
    return {'settings': settings, 'now': now, 'projector': projected,
            'state': state, 'values': values, 'own': own, 'before': before,
            'before_sources': before_sources, 'initial': initial, 'sources': sources}


def initialization_notifications(plan, settings, now):
    if not available(plan):
        return None
    from v5_server.business.h07_gear_rpc import _seed_values
    projected = current(plan, _seed_values(plan))
    # An inherited opaque provider stays readable even when adoption is unsafe.
    provider = (deepcopy(projected._provider) if projected._provider is not None
                else engine.render(projected.current({-89: context(plan)}, now)))
    return [(89401, 'p89_pb.sc_89401', provider)]


def preview(plan, settings, now, action, body, *, observation=None):
    from v5_server.business.h07_gear_rpc import _seed_values
    from v5_server.business.h07_task_rewards import task_progress_notifications
    observed = observe(plan, settings, now) if observation is None else observation
    if (type(observed) is not dict or observed.get('settings') is not settings
            or observed.get('now') != now):
        raise ValueError('pinball-observation-invalid')
    tx = mode.make_intent(observed['projector'], action, body, now, observed['values'])
    candidate = deepcopy(settings)
    candidate['role_transactions'].append(tx)
    private = {mode.REPLAY_KEY: None}
    own, balances, sources, _ = plan._role_projection(
        now, candidate, observed['initial'], observed['sources'],
        private_projectors=private, provider_commands=set())
    dto = private[mode.REPLAY_KEY]
    if (type(dto) is not dict or set(dto) != {'effects', 'changed', 'state'}
            or type(dto['effects']) is not dict or type(dto['changed']) is not bool
            or own != observed['own'] or balances != observed['before']
            or sources != observed['before_sources'] or dto['effects'].get('items') != []):
        raise ValueError('pinball-private-response-invalid')
    notes = []
    for row in dto['effects']['notifications']:
        if (type(row) is not dict or set(row) != {'cmd', 'schema', 'body'}
                or row['cmd'] != 89401 or row['schema'] != 'p89_pb.sc_89401'
                or type(row['body']) is not dict):
            raise ValueError('pinball-notification-invalid')
        notes.append((89401, row['schema'], deepcopy(row['body'])))
    progress = task_progress_notifications(_seed_values(plan), settings, candidate,
        now, checkpoint=plan._sqlite_runtime.task_checkpoint)
    if progress is not None:
        notes.append(progress)
    return tx, dto, notes, observed['values']


def handle_rpc(connection, frame):
    spec = _FIELDS.get(frame.command)
    if spec is None:
        return None
    request = connection._decode_owned_rpc(frame, f'p89_pb.cs_{frame.command}',
        'pinball-payload-invalid', spec[0], repeated_fields=spec[1])

    def reply(result, *, tx=None, revision=None, notes=()):
        return connection._encode_owned_rpc_reply(frame, frame.command + 1,
            f'p89_pb.sc_{frame.command + 1}',
            'pinball-updated' if result == 0 else 'pinball-rejected',
            setting=('role_transaction', (tx, revision)) if tx is not None else None,
            notifications=list(notes), response_values={'result': result})

    plan = connection._plan
    if not available(plan) or not getattr(plan, '_role_transactions_enabled', False):
        return reply(2)
    try:
        settings = plan._settings_store.snapshot()
        tx, dto, notes, _ = preview(plan, settings, plan._now(),
            mode.WIRE_RPC_COMMANDS[frame.command], request)
        return reply(0, tx=tx if dto['changed'] else None,
                     revision=settings['revision'], notes=notes)
    except rules.PinballError:
        return reply(2)
