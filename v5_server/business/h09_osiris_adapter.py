"""Osiris progress and claims use the existing role projection and SQLite CAS."""
from copy import deepcopy

from . import h09_osiris_data as data
from . import h09_osiris_seed as seed

ACTIVITY_ID = data.CONTRACT['activity_id']


def available(plan):
    return getattr(plan, '_sqlite_runtime', None) is not None


def context(plan, activities, now):
    from .h09_sqlite_store import receipts_for_ids
    from .h09_osiris_shared_progress import limited_context
    runtime = getattr(plan, '_sqlite_runtime', None)
    if runtime is None:
        raise ValueError('osiris-sql-required')
    save_id, points = runtime.store.save_id, []
    found = receipts_for_ids(runtime.store, 'osiris-point-v1', sorted(data.POINT_REWARDS))
    for ident, receipt in found.items():
        row = data.POINT_REWARDS[ident]
        rewards = [{'id': item, 'num': amount} for item, amount in row['reward_item_list']]
        if receipt['family'] != 'osiris_point' or receipt['result'] != {'items': rewards}:
            raise ValueError('osiris-point-receipt-invalid')
        points.append(ident)
    return {'version': 1, 'save_id': save_id, 'receipt_points': points,
            'limited_active': limited_context(activities, now)}


def current(plan, values):
    from . import h09_osiris_projector as mode
    found = plan._sqlite_runtime.role_state.get('gear_projectors', {}).get(mode.REPLAY_KEY)
    if found is None:
        return mode.Projector(values)
    if type(found) is not mode.Projector:
        raise ValueError('osiris-projector-invalid')
    return deepcopy(found)


def activity_overlay(provider, now, *, owned=False):
    """Open the resident child without opening its historical shared parent."""
    from .h09_osiris_shared_progress import limited_context
    if type(provider) is not dict or type(provider.get('activity_list')) is not list:
        raise ValueError('osiris-activity-provider-invalid')
    limited = limited_context(provider, now)
    result, positions = (provider if owned else deepcopy(provider)), {}
    for index, row in enumerate(result['activity_list']):
        ident = row.get('activity_id') if type(row) is dict else None
        if type(ident) is not int or ident <= 0 or ident in positions:
            raise ValueError('osiris-activity-row-invalid')
        positions[ident] = index
    for ident in (ACTIVITY_ID, *data.CONTRACT['limited_activities']):
        native = data.ACTIVITY_ROWS[ident]
        if ident in positions:
            row = deepcopy(result['activity_list'][positions[ident]])
            if ident != ACTIVITY_ID and not limited:
                row['state'] = 0
        else:
            children = native['sub_activity_list']
            children = [] if children == {} else children
            if type(children) is not list:
                raise ValueError('osiris-activity-children-invalid')
            row = {'activity_id': ident, 'theme': native['activity_theme'],
                   'template': native['activity_template'], 'start_time': 1,
                   'stop_time': 0xffffffff, 'state': 0,
                   'sub_activity_id_list': deepcopy(children)}
        if ident == ACTIVITY_ID:
            row.update(state=1, start_time=1, stop_time=0xffffffff)
        if ident in positions:
            result['activity_list'][positions[ident]] = row
        else:
            result['activity_list'].append(row)
    return result


def observe(plan, settings, now, *, player=False):
    from . import h09_osiris_projector as mode
    from .h07_gear_rpc import preview_values_with_balances
    values = plan._role_replay_values(settings, now)
    values[-70] = context(plan, values.get(11001, {'activity_list': []}), now)
    values[seed.SEED_KEY] = seed.metadata(plan._seed['records'])
    _, _, initial, initial_sources = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False)
    overlays, private = {}, {mode.REPLAY_KEY: None}
    commands = {68171, 11001, 15009, 17009, 17007, 32009}
    if player:
        commands.update((12009, 13009, 14009, 46011, 50001, 73001))
    own, balances, sources, _ = plan._role_projection(
        now, settings, initial, initial_sources, provider_overlays=overlays,
        provider_commands=commands, private_projectors=private)
    values.update(overlays)
    values = preview_values_with_balances(values, balances, sources)
    projected, dto = current(plan, values), private[mode.REPLAY_KEY]
    if type(dto) is not dict or set(dto) != {'effects', 'changed', 'state'}:
        raise ValueError('osiris-private-response-invalid')
    projected._state = deepcopy(dto['state'])
    state = projected.current(values, balances, sources, now)
    if player:
        values[14009] = deepcopy(own)
        owner = plan._sqlite_runtime.role_state.get('task_projector')
        if owner is not None and owner.user_level is not None:
            values[12009] = dict(values[12009], user_level=owner.user_level)
    return {'settings': settings, 'now': now, 'projector': projected, 'state': state,
            'values': values, 'own': own, 'balances': balances, 'sources': sources,
            'initial': initial, 'initial_sources': initial_sources}


def preview(plan, settings, now, action, body, *, observation=None):
    from . import h09_osiris_projector as mode
    from .h07_role_transactions import inventory_notification
    from .h07_task_rewards import task_progress_notifications
    observed = observe(plan, settings, now) if observation is None else observation
    if observed['settings'] is not settings or observed['now'] != now:
        raise ValueError('osiris-observation-invalid')
    tx = mode.make_intent(observed['projector'], action, body, now, observed['own'],
                         observed['values'], observed['balances'], observed['sources'])
    candidate = deepcopy(settings)
    candidate['role_transactions'].append(tx)
    overlays, private = {}, {mode.REPLAY_KEY: None}
    own, balances, sources, _ = plan._role_projection(
        now, candidate, observed['initial'], observed['initial_sources'],
        provider_overlays=overlays, provider_commands={68171, 32009},
        private_projectors=private)
    dto = private[mode.REPLAY_KEY]
    if (type(dto) is not dict or set(dto) != {'effects', 'changed', 'state'}
            or type(dto['effects']) is not dict or type(dto['changed']) is not bool
            or own != observed['own']):
        raise ValueError('osiris-private-response-invalid')
    changed = {ident for ident in set(balances) | set(observed['balances'])
               if balances.get(ident, 0) != observed['balances'].get(ident, 0)}
    notes = [inventory_notification(changed, balances, sources, observed['values'])] if changed else []
    schemas = {17023: 'p17_pb.sc_17023', 68173: 'p68_pb.sc_68173',
               68175: 'p68_pb.sc_68175', 68177: 'p68_pb.sc_68177',
               60105: 'p60_pb.sc_60105', 60107: 'p60_pb.sc_60107',
               60201: 'p60_pb.sc_60201'}
    for note in dto['effects']['notifications']:
        if (type(note) is not tuple or len(note) != 3 or note[0] not in schemas
                or note[1] != schemas[note[0]] or type(note[2]) is not dict):
            raise ValueError('osiris-notification-invalid')
        if note[0] == 60201 and note[2].get('activity_id') != ACTIVITY_ID:
            raise ValueError('osiris-point-notification-invalid')
        notes.append(deepcopy(note))
    progress = task_progress_notifications(observed['values'], settings, candidate, now,
                                          checkpoint=plan._sqlite_runtime.task_checkpoint)
    if progress is not None:
        notes.append(progress)
    return tx, dto, notes


def initialization_notifications(plan, settings, now):
    if not available(plan):
        return None
    from . import h09_osiris as engine
    from . import h09_osiris_projector as mode
    from .h07_gear_rpc import replay_provider_values, preview_values_with_balances
    values = plan._role_replay_values(settings, now)
    values[-70] = context(plan, values.get(11001, {'activity_list': []}), now)
    values[seed.SEED_KEY] = seed.metadata(plan._seed['records'])
    selected = {key: projector for key, projector in
                plan._sqlite_runtime.role_state.get('gear_projectors', {}).items()
                if key in (68171, mode.REPLAY_KEY)}
    values = replay_provider_values(values, selected)
    projected = current(plan, values)
    _, _, balances, sources = plan._daily_sign_snapshot(now, settings)
    values = preview_values_with_balances(values, balances, sources)
    state = projected.current(values, balances, sources, now)
    return [(68171, 'p68_pb.sc_68171', engine.render(state)),
            (60201, 'p60_pb.sc_60201', engine.point_payload(state))]


def handle_rpc(connection, frame):
    if frame.command != 60054:
        return None
    body = connection._decode_owned_rpc(frame, 'p60_pb.cs_60054',
        'osiris-request-invalid', {'point_reward_id_list'},
        repeated_fields={'point_reward_id_list'})
    ids = body.get('point_reward_id_list', [])
    if not any(type(ident) is int and ident in data.POINT_REWARDS for ident in ids):
        return None
    plan = connection._plan
    try:
        if not available(plan) or not getattr(plan, '_role_transactions_enabled', False):
            raise ValueError('osiris-sql-required')
        settings, now = plan._settings_store.snapshot(), plan._now()
        tx, dto, notes = preview(plan, settings, now, 'point_claim', {'ids': ids})
    except ValueError as error:
        if not str(error).startswith('osiris-'):
            raise
        return connection._encode_owned_rpc_reply(frame, 60055, 'p60_pb.sc_60055',
            'osiris-rejected', response_values={'result': 2})
    return connection._encode_owned_rpc_reply(frame, 60055, 'p60_pb.sc_60055',
        'osiris-updated', setting=('role_transaction', (tx, settings['revision'])),
        notifications=notes, response_values={'result': 0,
            'reward_list': deepcopy(dto['effects']['items'])})
