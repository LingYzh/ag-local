"""Hodur through the original bounded Role writer; no independent storage."""
from copy import deepcopy

from . import h09_hodur as engine
from . import h09_hodur_data as data
from . import h09_hodur_projector as mode

ACTIVITY_ID = mode.TARGET_ID
_RPC = {89422: ('normal_reset', {'activity_id', 'chapter_id'}),
        89424: ('challenge_settle', {'activity_id'}),
        89426: ('normal_select', {'activity_id', 'chapter_id', 'option_id'})}


def available(plan):
    return getattr(plan, '_sqlite_runtime', None) is not None


def current(plan, values):
    found = plan._sqlite_runtime.role_state.get('gear_projectors', {}).get(mode.REPLAY_KEY)
    if found is None:
        return mode.Projector(values)
    if type(found) is not mode.Projector:
        raise ValueError('hodur-projector-invalid')
    found.validate_current()
    return deepcopy(found)


def context(plan, values, now, *, projector=None):
    if not available(plan) or type(now) is not int or not 1 <= now <= 0xffffffff:
        raise ValueError('hodur-context-invalid')
    projected = current(plan, values) if projector is None else projector
    projected.validate_current()
    state = projected.private_state_dto()
    initial_time = values.get(10503, {}).get('timestamp')
    if type(initial_time) is not int or not 1 <= initial_time <= 0xffffffff:
        initial_time = now
    if state is not None:
        origin = state['origin']
        initial_time = projected.last_effects()['context']['initial_time']
    else:
        origin = 'fresh' if projected._fresh else 'captured' if projected._provider is not None else 'missing_legacy'
    return {'version': 1, 'save_id': plan._sqlite_runtime.store.save_id,
            'initial_time': initial_time, 'origin': origin}


def activity_overlay(provider, now, *, owned=False):
    """Expose the resident archive; never open its historical shared parent."""
    if type(provider) is not dict or type(provider.get('activity_list')) is not list:
        raise ValueError('hodur-activity-provider-invalid')
    result, positions = (provider if owned else deepcopy(provider)), {}
    for index, row in enumerate(result['activity_list']):
        ident = row.get('activity_id') if type(row) is dict else None
        if type(ident) is not int or ident <= 0 or ident in positions:
            raise ValueError('hodur-activity-row-invalid')
        positions[ident] = index
    for ident, native in sorted(data.ACTIVITY_ROWS.items()):
        if ident == data.CONTRACT['parent_activity']:
            continue
        if ident in positions:
            row = deepcopy(result['activity_list'][positions[ident]])
        else:
            children = native['sub_activity_list']
            row = {'activity_id': ident, 'theme': native['activity_theme'],
                   'template': native['activity_template'], 'start_time': 1,
                   'stop_time': 0xffffffff, 'state': 0,
                   'sub_activity_id_list': [] if children == {} else deepcopy(children)}
        if ident == ACTIVITY_ID:
            row.update(state=1, start_time=1, stop_time=0xffffffff)
        if ident in positions:
            result['activity_list'][positions[ident]] = row
        else:
            result['activity_list'].append(row)
    return result


def observe(plan, settings, now, *, player=False):
    from .h07_gear_rpc import preview_values_with_balances
    if not available(plan):
        raise ValueError('hodur-sql-required')
    values = plan._role_replay_values(settings, now)
    _, _, initial, initial_sources = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False)
    commands = {89421, 11001, 12009}
    if player:
        commands.update((13009, 14009, 46011, 50001, 73001))
    overlays = {}
    own, balances, sources, _ = plan._role_projection(
        now, settings, initial, initial_sources,
        provider_overlays=overlays, provider_commands=commands)
    values.update(overlays)
    values = preview_values_with_balances(values, balances, sources)
    values[14009] = own
    runtime = plan._sqlite_runtime
    role = runtime.role_checkpoint._entry[3]
    found = role.get('gear_projectors', {}).get(mode.REPLAY_KEY)
    projected = deepcopy(found) if found is not None else current(plan, values)
    if type(projected) is not mode.Projector:
        raise ValueError('hodur-projector-invalid')
    values[-75] = context(plan, values, now, projector=projected)
    owner = role.get('task_projector')
    if player and owner is not None and owner.user_level is not None:
        values[12009] = dict(values[12009], user_level=owner.user_level)
    return {'settings': settings, 'now': now, 'projector': projected,
            'state': projected.current(values, balances, sources, now),
            'values': values, 'own': own, 'balances': balances, 'sources': sources,
            'initial': initial, 'initial_sources': initial_sources}


def preview(plan, settings, now, action, body, *, observation=None):
    from .h07_task_rewards import task_progress_notifications
    observed = observe(plan, settings, now) if observation is None else observation
    if observed['settings'] is not settings or observed['now'] != now:
        raise ValueError('hodur-observation-invalid')
    transaction = mode.make_intent(observed['projector'], action, body, now,
        observed['own'], observed['values'], observed['balances'], observed['sources'])
    candidate = deepcopy(settings)
    candidate['role_transactions'].append(transaction)
    own, balances, sources, rewards = plan._role_projection(
        now, candidate, observed['initial'], observed['initial_sources'])
    projected = plan._sqlite_runtime.role_checkpoint._entry[3]['gear_projectors'][mode.REPLAY_KEY]
    projected.validate_current()
    if (own != observed['own'] or balances != observed['balances'] or sources != observed['sources']):
        raise ValueError('hodur-unexpected-economic-change')
    dto = projected.private_response_dto()
    if not dto['changed'] or dto['effects']['items']:
        raise ValueError('hodur-private-response-invalid')
    notes = []
    progress = task_progress_notifications(observed['values'], settings, candidate, now,
                                          checkpoint=plan._sqlite_runtime.task_checkpoint)
    if progress is not None:
        notes.append(progress)
    push = dto['effects']['engine_effect']['push_89421']
    if push is not None:
        notes.append((89421, 'p89_pb.sc_89421', deepcopy(push)))
    return transaction, dto, notes


def initialization_notifications(plan, settings, now):
    if not available(plan):
        return None
    runtime = plan._sqlite_runtime
    now = runtime.projection_time(now)
    values = plan._role_replay_values(settings, now)
    projected = current(plan, values)
    values[-75] = context(plan, values, now, projector=projected)
    state = projected.current(values, runtime.role_state['balances'], runtime.role_state['sources'], now)
    # A missing legacy provider yields a detached new-current-run view only;
    # no historical task, claim, deadline or mode state is materialized here.
    return [(89421, 'p89_pb.sc_89421', engine.render(state))]


def handle_rpc(connection, frame):
    if frame.command not in _RPC or not available(connection._plan):
        return None
    action, fields = _RPC[frame.command]
    request = connection._decode_owned_rpc(frame, f'p89_pb.cs_{frame.command}',
                                          'hodur-request-invalid', fields)
    plan = connection._plan
    try:
        settings, now = plan._settings_store.snapshot(), plan._now()
        transaction, dto, notes = preview(plan, settings, now, action, request)
        response = dto['effects']['engine_effect']['response']
        if type(response) is not dict:
            raise ValueError('hodur-response-invalid')
    except ValueError:
        rejected = {'result': 2}
        if frame.command == 89426:
            rejected['round'] = 0  # Required wire field; rejected requests never advance a round.
        return connection._encode_owned_rpc_reply(frame, frame.command + 1,
            f'p89_pb.sc_{frame.command + 1}', 'hodur-rejected', response_values=rejected)
    return connection._encode_owned_rpc_reply(frame, frame.command + 1,
        f'p89_pb.sc_{frame.command + 1}', 'hodur-updated', response_values=response,
        setting=('role_transaction', (transaction, settings['revision'])), notifications=notes)
