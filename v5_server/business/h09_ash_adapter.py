"""Ash actions use the original role projection and sole SQLite CAS."""
from copy import deepcopy

from . import h09_ash as engine
from . import h09_ash_data as data
from . import h09_ash_projector as mode


def available(plan):
    return getattr(plan, '_sqlite_runtime', None) is not None


def context(plan):
    from .h09_sqlite_store import receipts_for_ids
    runtime = getattr(plan, '_sqlite_runtime', None)
    if runtime is None:
        raise ValueError('ash-sql-required')
    save_id = runtime.store.save_id
    stages = []
    found = receipts_for_ids(runtime.store, 'ash-first-v1', sorted(engine.NORMAL_STAGE_IDS))
    for ident, receipt in found.items():
        expected = {'items': [{'id': 79, 'num': data.CONTRACT['stages'][str(ident)]['film']}]}
        if receipt['family'] != 'ash_first' or receipt['result'] != expected:
            raise ValueError('ash-first-receipt-invalid')
        stages.append(ident)
    return {'version': 1, 'save_id': save_id, 'receipt_stages': stages}


def current(plan, values):
    found = plan._sqlite_runtime.role_state.get('gear_projectors', {}).get(mode.REPLAY_KEY)
    if found is None:
        return mode.Projector(values)
    if type(found) is not mode.Projector:
        raise ValueError('ash-projector-invalid')
    return deepcopy(found)


def film_balance(values, balances, sources):
    return mode._wallet_value(values, balances, sources, 79)


def activity_overlay(provider, now):
    """Resident Ash is local; historical limited tasks keep their actual window."""
    from .h09_ash_shared_progress import limited_context
    if type(provider) is not dict or type(provider.get('activity_list')) is not list:
        raise ValueError('ash-activity-provider-invalid')
    limited = limited_context(provider, now)
    result = deepcopy(provider)
    positions = {}
    for index, row in enumerate(result['activity_list']):
        ident = row.get('activity_id') if type(row) is dict else None
        if type(ident) is not int or ident <= 0 or ident in positions:
            raise ValueError('ash-activity-row-invalid')
        positions[ident] = index
    # Fixed ActivityCfg SHA 2e2045a6...: root397, ranking398, task4.
    for ident, template, children in (
            (3639701, 397, (3639801, 3600401)), (3639801, 398, ()),
            (3600401, 4, (3600402, 3600403, 3600404)),
            (3600402, 4, ()), (3600403, 4, ()), (3600404, 4, ())):
        if ident == engine.ACTIVITY_ID:
            row = {'activity_id': ident, 'theme': 36, 'template': template,
                   'start_time': 1, 'stop_time': 0xffffffff, 'state': 1,
                   'sub_activity_id_list': list(children)}
        elif ident in positions:
            row = deepcopy(result['activity_list'][positions[ident]])
            if ident in data.CONTRACT['limited_activities'] and not limited:
                row['state'] = 0
        else:
            row = {'activity_id': ident, 'theme': 36, 'template': template,
                   'start_time': 1, 'stop_time': 0xffffffff, 'state': 0,
                   'sub_activity_id_list': list(children)}
        if ident in positions:
            result['activity_list'][positions[ident]] = row
        else:
            result['activity_list'].append(row)
    return result


def observe(plan, settings, now, *, player=False):
    from .h07_gear_rpc import preview_values_with_balances
    values = plan._role_replay_values(settings, now)
    values[-68] = context(plan)
    _, _, initial, initial_sources = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False)
    overlays, private = {}, {mode.REPLAY_KEY: None}
    commands = {68181, 12119, 60201, 15009, 11001}
    if player:
        commands.update((12009, 50001, 73001))
    own, balances, sources, _ = plan._role_projection(
        now, settings, initial, initial_sources, provider_overlays=overlays,
        provider_commands=commands, private_projectors=private)
    values.update(overlays)
    values = preview_values_with_balances(values, balances, sources)
    projected = current(plan, values)
    dto = private[mode.REPLAY_KEY]
    if type(dto) is not dict or set(dto) != {'effects', 'changed', 'state'}:
        raise ValueError('ash-private-response-invalid')
    projected._state = deepcopy(dto['state'])
    state = projected.current(values, balances, sources, now)
    if player:
        owner = plan._sqlite_runtime.role_state.get('task_projector')
        if owner is not None and owner.user_level is not None:
            values[12009] = dict(values[12009], user_level=owner.user_level)
    return {'settings': settings, 'now': now, 'projector': projected, 'state': state,
            'values': values, 'own': own, 'balances': balances, 'sources': sources,
            'initial': initial, 'initial_sources': initial_sources}


def preview(plan, settings, now, action, body, *, observation=None):
    from .h07_role_transactions import inventory_notification
    from .h07_task_rewards import task_progress_notifications
    observed = observe(plan, settings, now) if observation is None else observation
    if observed['settings'] is not settings or observed['now'] != now:
        raise ValueError('ash-observation-invalid')
    tx = mode.make_intent(observed['projector'], action, body, now, observed['own'],
                         observed['values'], observed['balances'], observed['sources'])
    candidate = deepcopy(settings)
    candidate['role_transactions'].append(tx)
    overlays, private = {}, {mode.REPLAY_KEY: None}
    own, balances, sources, _ = plan._role_projection(
        now, candidate, observed['initial'], observed['initial_sources'],
        provider_overlays=overlays, provider_commands={68181, 12119, 60201},
        private_projectors=private)
    dto = private[mode.REPLAY_KEY]
    if (type(dto) is not dict or set(dto) != {'effects', 'changed', 'state'}
            or type(dto['effects']) is not dict or type(dto['changed']) is not bool
            or own != observed['own']):
        raise ValueError('ash-private-response-invalid')
    changed = {ident for ident in set(balances) | set(observed['balances'])
               if balances.get(ident, 0) != observed['balances'].get(ident, 0)}
    if changed - {79}:
        raise ValueError('ash-unexpected-wallet-change')
    notes = [inventory_notification(changed, balances, sources, observed['values'])] if changed else []
    for note in dto['effects']['notifications']:
        if (type(note) is not dict or set(note) != {'cmd', 'schema', 'body'}
                or note['cmd'] != 68183 or note['schema'] != 'p68_pb.sc_68183'
                or type(note['body']) is not dict):
            raise ValueError('ash-notification-invalid')
        notes.append((note['cmd'], note['schema'], deepcopy(note['body'])))
    # Point and task deltas share the same accepted candidate and CAS.
    if overlays.get(60201) != observed['values'].get(60201) and 60201 in overlays:
        notes.append((60201, 'p60_pb.sc_60201', deepcopy(overlays[60201])))
    progress = task_progress_notifications(observed['values'], settings, candidate, now,
                                          checkpoint=plan._sqlite_runtime.task_checkpoint)
    if progress is not None:
        notes.append(progress)
    return tx, dto, notes


def initialization_notifications(plan, settings, now):
    if not available(plan):
        return None
    from .h07_gear_rpc import replay_provider_values
    values = plan._role_replay_values(settings, now)
    selected = {key: projector for key, projector in
                plan._sqlite_runtime.role_state.get('gear_projectors', {}).items()
                if key in (68181, 12119, 60201, mode.REPLAY_KEY)}
    values = replay_provider_values(values, selected)
    projected = current(plan, values)
    if projected._state is None:
        provider = deepcopy(projected._provider) if projected._provider is not None else {'pass_stages': []}
        notices = deepcopy(projected._notices_provider) if projected._notices_provider is not None else {'momotalk_list': []}
    else:
        rendered = projected.render_into(dict(values))
        provider, notices = rendered[68181], rendered[12119]
    notes = [(68181, 'p68_pb.sc_68181', provider), (12119, 'p12_pb.sc_12119', notices)]
    if type(values.get(60201)) is dict and values[60201].get('activity_id') == engine.ACTIVITY_ID:
        notes.append((60201, 'p60_pb.sc_60201', deepcopy(values[60201])))
    return notes


def handle_rpc(connection, frame):
    if frame.command != 12120:
        return None
    body = connection._decode_owned_rpc(frame, 'p12_pb.cs_12120', 'ash-notice-payload-invalid', {'momotalk'})
    plan = connection._plan
    try:
        if not available(plan) or not getattr(plan, '_role_transactions_enabled', False):
            raise ValueError('ash-sql-required')
        settings, now = plan._settings_store.snapshot(), plan._now()
        tx, dto, notes = preview(plan, settings, now, 'notice', {'notice_id': body['momotalk']})
    except ValueError as error:
        if not str(error).startswith('ash-'):
            raise
        return connection._encode_owned_rpc_reply(frame, 12121, 'p12_pb.sc_12121',
            'ash-notice-rejected', response_values={'result': 2})
    return connection._encode_owned_rpc_reply(frame, 12121, 'p12_pb.sc_12121',
        'ash-notice-read', setting=('role_transaction', (tx, settings['revision'])) if dto['changed'] else None,
        response_values={'result': 0}, notifications=notes)
