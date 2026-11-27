"""Skuld commands use the existing role projection and sole SQLite CAS."""
from copy import deepcopy

from . import h09_skuld as engine
from . import h09_skuld_data as data


def available(plan):
    return getattr(plan, '_sqlite_runtime', None) is not None


def context(plan):
    from .h09_sqlite_store import receipts_for_ids
    runtime = getattr(plan, '_sqlite_runtime', None)
    if runtime is None:
        raise ValueError('skuld-sql-required')
    save_id = runtime.store.save_id
    nodes, points = [], []
    first = receipts_for_ids(runtime.store, 'skuld-first-v1', sorted(engine.KNOWN_NODE_IDS))
    for ident, receipt in first.items():
        rewards = [{'id': item, 'num': amount}
                   for item, amount in data.CONTRACT['nodes'][str(ident)]['rewards']]
        if receipt['family'] != 'skuld_first' or receipt['result'] != {'items': rewards}:
            raise ValueError('skuld-first-receipt-invalid')
        nodes.append(ident)
    earned = receipts_for_ids(runtime.store, 'skuld-point-v1', sorted(data.POINT_REWARDS))
    for ident, receipt in earned.items():
        row = data.POINT_REWARDS[ident]
        rewards = [{'id': item, 'num': amount} for item, amount in row['reward_item_list']]
        if receipt['family'] != 'skuld_point' or receipt['result'] != {'items': rewards}:
            raise ValueError('skuld-point-receipt-invalid')
        points.append(ident)
    return {'version': 1, 'save_id': save_id,
            'receipt_nodes': nodes, 'receipt_points': points}


def current(plan, values):
    from . import h09_skuld_projector as mode
    found = plan._sqlite_runtime.role_state.get('gear_projectors', {}).get(mode.REPLAY_KEY)
    if found is None:
        return mode.Projector(values)
    if type(found) is not mode.Projector:
        raise ValueError('skuld-projector-invalid')
    return deepcopy(found)


def activity_overlay(provider, now, *, owned=False):
    """Open resident Skuld only; preserve the real historical parent window."""
    from .h09_skuld_shared_progress import limited_context
    if type(provider) is not dict or type(provider.get('activity_list')) is not list:
        raise ValueError('skuld-activity-provider-invalid')
    limited = limited_context(provider, now)
    result = provider if owned else deepcopy(provider)
    positions = {}
    for index, row in enumerate(result['activity_list']):
        ident = row.get('activity_id') if type(row) is dict else None
        if type(ident) is not int or ident <= 0 or ident in positions:
            raise ValueError('skuld-activity-row-invalid')
        positions[ident] = index
    # The real root321001 also owns other families and must never be opened
    # here merely to make the permanent321201 child reachable.
    for ident in (engine.ACTIVITY_ID, *data.CONTRACT['limited_activities']):
        native = data.ACTIVITY_ROWS[ident]
        if ident in positions:
            row = deepcopy(result['activity_list'][positions[ident]])
            if ident != engine.ACTIVITY_ID and not limited:
                row['state'] = 0
        else:
            children = native['sub_activity_list']
            if children == {}:
                children = []
            if type(children) is not list:
                raise ValueError('skuld-activity-children-invalid')
            row = {'activity_id': ident, 'theme': native['activity_theme'],
                   'template': native['activity_template'], 'start_time': 1,
                   'stop_time': 0xffffffff, 'state': 0,
                   'sub_activity_id_list': deepcopy(children)}
        if ident == engine.ACTIVITY_ID:
            row.update(state=1, start_time=1, stop_time=0xffffffff)
        if ident in positions:
            result['activity_list'][positions[ident]] = row
        else:
            result['activity_list'].append(row)
    return result


def observe(plan, settings, now, *, player=False):
    from . import h09_skuld_projector as mode
    from .h07_gear_rpc import preview_values_with_balances
    values = plan._role_replay_values(settings, now)
    values[-69] = context(plan)
    _, _, initial, initial_sources = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False)
    overlays, private = {}, {mode.REPLAY_KEY: None}
    commands = {24051, 24043, 11001, 15009, 17009, 17007, 32009}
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
        raise ValueError('skuld-private-response-invalid')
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
    from . import h09_skuld_projector as mode
    from .h07_role_transactions import inventory_notification
    from .h07_task_rewards import task_progress_notifications
    observed = observe(plan, settings, now) if observation is None else observation
    if observed['settings'] is not settings or observed['now'] != now:
        raise ValueError('skuld-observation-invalid')
    tx = mode.make_intent(observed['projector'], action, body, now, observed['own'],
                         observed['values'], observed['balances'], observed['sources'])
    candidate = deepcopy(settings)
    candidate['role_transactions'].append(tx)
    overlays, private = {}, {mode.REPLAY_KEY: None}
    own, balances, sources, _ = plan._role_projection(
        now, candidate, observed['initial'], observed['initial_sources'],
        provider_overlays=overlays, provider_commands={24051, 24043, 32009},
        private_projectors=private)
    dto = private[mode.REPLAY_KEY]
    if (type(dto) is not dict or set(dto) != {'effects', 'changed', 'state'}
            or type(dto['effects']) is not dict or type(dto['changed']) is not bool
            or own != observed['own']):
        raise ValueError('skuld-private-response-invalid')
    changed = {ident for ident in set(balances) | set(observed['balances'])
               if balances.get(ident, 0) != observed['balances'].get(ident, 0)}
    notes = [inventory_notification(changed, balances, sources, observed['values'])] if changed else []
    for note in dto['effects']['notifications']:
        if (type(note) is not tuple or len(note) != 3 or note[:2] != (17023, 'p17_pb.sc_17023')
                or type(note[2]) is not dict):
            raise ValueError('skuld-grant-notification-invalid')
        notes.append(deepcopy(note))
    if dto['effects']['new_archives']:
        notes.append((24045, 'p24_pb.sc_24045',
                      {'plot_list': deepcopy(dto['effects']['new_archives'])}))
    if dto['effects']['point_receipts']:
        notes.append((60107, 'p60_pb.sc_60107',
                      {'reward_info_list': deepcopy(dto['effects']['point_receipts'])}))
    progress = task_progress_notifications(observed['values'], settings, candidate, now,
                                          checkpoint=plan._sqlite_runtime.task_checkpoint)
    if progress is not None:
        notes.append(progress)
    return tx, dto, notes


def initialization_notifications(plan, settings, now):
    if not available(plan):
        return None
    from . import h09_skuld_projector as mode
    from .h07_gear_rpc import replay_provider_values, preview_values_with_balances
    values = plan._role_replay_values(settings, now)
    selected = {key: projector for key, projector in
                plan._sqlite_runtime.role_state.get('gear_projectors', {}).items()
                if key in (24051, 24043, mode.REPLAY_KEY)}
    values = replay_provider_values(values, selected)
    projected = current(plan, values)
    values[-69] = context(plan)
    _, _, balances, sources = plan._daily_sign_snapshot(now, settings)
    values = preview_values_with_balances(values, balances, sources)
    state = projected.current(values, balances, sources, now)
    provider = engine.render(state, mode._wallet_value(values, balances, sources, 76))
    incoming = values.get(24043, {'plot_list': []})
    if (type(incoming) is not dict or set(incoming) != {'plot_list'}
            or type(incoming['plot_list']) is not list
            or any(type(ident) is not int or ident <= 0 for ident in incoming['plot_list'])):
        raise ValueError('skuld-archive-provider-invalid')
    others = set(incoming['plot_list']) - {int(ident) for ident in data.CONTRACT['archives']}
    archives = {'plot_list': sorted(others | set(engine.archive_ids(state)))}
    return [(24051, 'p24_pb.sc_24051', provider), (24043, 'p24_pb.sc_24043', archives)]


def handle_rpc(connection, frame):
    if frame.command not in (24052, 24054, 60054):
        return None
    package = frame.command // 1000
    field = {24052: 'key', 24054: 'id', 60054: 'point_reward_id_list'}[frame.command]
    fields = {field} if frame.command == 60054 else {field, 'activity_id'}
    body = connection._decode_owned_rpc(frame, f'p{package}_pb.cs_{frame.command}',
        'skuld-request-invalid', fields,
        repeated_fields={field} if frame.command == 60054 else set())
    if frame.command == 60054 and not any(type(ident) is int and ident in data.POINT_REWARDS
                                        for ident in body.get(field, [])):
        return None

    def reply(result, *, tx=None, revision=None, notes=(), response=None):
        return connection._encode_owned_rpc_reply(frame, frame.command + 1,
            f'p{package}_pb.sc_{frame.command + 1}',
            'skuld-updated' if result == 0 else 'skuld-rejected',
            setting=('role_transaction', (tx, revision)) if tx is not None else None,
            notifications=list(notes), response_values={'result': result} if response is None else response)

    plan = connection._plan
    if not available(plan):
        return reply(2)
    try:
        if frame.command != 60054 and (type(body.get('activity_id')) is not int
                                      or body['activity_id'] != engine.ACTIVITY_ID):
            raise ValueError('skuld-activity-mismatch')
        settings, now = plan._settings_store.snapshot(), plan._now()
        action = {24052: 'mark', 24054: 'puzzle', 60054: 'point_claim'}[frame.command]
        request = {'key': body['key']} if action == 'mark' else (
            {'node_id': body['id']} if action == 'puzzle' else {'reward_ids': body[field]})
        tx, dto, notes = preview(plan, settings, now, action, request)
    except ValueError:
        return reply(2)
    return reply(0, tx=tx if dto['changed'] else None, revision=settings['revision'],
                 notes=notes, response=dto['effects']['response'])
