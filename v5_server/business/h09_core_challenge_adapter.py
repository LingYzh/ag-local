"""The owned p89 challenge mutations and SQLite-backed state pushes."""
from copy import deepcopy

from . import h09_core_challenge as engine
from . import h09_core_challenge_projector as mode
from .h07_role_transactions import inventory_notification

CLAIM_MODES = {89018: 1, 89030: 2, 89434: 3, 89804: 4}
RESET_MODES = {89016: 1, 89022: 1, 89028: 2, 89034: 2, 89432: 3, 89436: 3, 89802: 4, 89806: 4}
RESET_ALL = frozenset({89016, 89028, 89432})
AFFIX_MODES = {89014: 1, 89026: 2}
SEASON_TIP_MODES = {89036: 1, 89038: 2, 89438: 3}
RPC_HANDLERS = CLAIM_MODES.keys() | RESET_MODES.keys() | AFFIX_MODES.keys() | SEASON_TIP_MODES.keys()


def available(plan):
    return getattr(plan, '_sqlite_runtime', None) is not None


def observe(plan, settings, now, *, player=False):
    engine.require(available(plan), 'sqlite-required')
    runtime = plan._sqlite_runtime
    values = plan._role_replay_values(settings, now)
    values[mode.CONTEXT_KEY] = mode.context(runtime.store.save_id)
    _, _, initial, initial_sources = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False,
    )
    overlays = {}
    own, balances, sources, _ = plan._role_projection(
        now, settings, initial, initial_sources, provider_overlays=overlays,
        provider_commands={12009, 13009, 14009, 46011, 50001, 73001} if player else set(),
    )
    values.update(overlays)
    values[14009] = own
    role = runtime.role_checkpoint._entry[3]
    task = role.get('task_projector')
    if player and task is not None and type(task.user_level) is int and type(values.get(12009)) is dict:
        values[12009] = dict(values[12009], user_level=task.user_level)
    projector = role.get('gear_projectors', {}).get(mode.REPLAY_KEY)
    if projector is None:
        projector = mode.Projector(values)
    engine.require(type(projector) is mode.Projector, 'projector-invalid')
    return {'settings': settings, 'now': now, 'save_id': runtime.store.save_id, 'values': values,
            'projector': projector, 'state': projector._state, 'own': own,
            'balances': balances, 'sources': sources}


def _notification(state, window):
    command = engine.PUSH_COMMANDS[window['mode']]
    return command, f'p89_pb.sc_{command}', engine.render(state, window)


def _badge_notification(state, values):
    return 89021, 'p89_pb.sc_89021', engine.render_badges(state, values.get(89021))


def preview(plan, settings, now, action, body, *, observation=None):
    observed = observe(plan, settings, now) if observation is None else observation
    engine.require(observed['settings'] is settings and observed['now'] == now, 'observation-stale')
    values, own = observed['values'], observed['own']
    balances, sources = dict(observed['balances']), dict(observed['sources'])
    projector = deepcopy(observed['projector'])
    tx = projector.make_intent(action, body, now, own, values, balances, sources)
    if tx is None:
        return None, {}, []
    items = projector.apply(tx, own, values, balances, sources)
    effect = projector._effects
    notes = [_notification(projector._state, effect['window'])]
    if action == 'settle' and effect['window']['mode'] == 4:
        notes.append((89811, 'p89_pb.sc_89811', {'score': effect['score']}))
    if effect.get('badges'):
        notes.append(_badge_notification(projector._state, values))
    if items:
        notes.append(inventory_notification({item['id'] for item in items}, balances, sources, values))
    return tx, effect, notes


def initialization_notifications(plan, settings, now):
    values = plan._role_replay_values(settings, now)
    windows = []
    for number in engine.PUSH_COMMANDS:
        found = engine.active_windows(number, values.get(11001), now)
        if len(found) != 1:
            continue
        try:
            engine.verify_legacy(values, found[0])
        except ValueError:
            continue
        windows.append(found[0])
    owner = plan._sqlite_runtime.role_state['gear_projectors'].get(mode.REPLAY_KEY)
    if not windows and (owner is None or not engine.has_badges(owner._state)):
        return []
    observed = observe(plan, settings, now)
    notes = [_notification(observed['state'], window) for window in windows
             if observed['state'].get(str(window['child_activity_id']), {}).get('start', 0)
             <= window['absolute_start']]
    if engine.has_badges(observed['state']):
        notes.append(_badge_notification(observed['state'], values))
    return notes


def handle_rpc(connection, frame):
    from .h08_seizure_battle import _batch

    command = frame.command
    if command not in RPC_HANDLERS:
        return None
    connection._ensure_current_game_lease(command)
    claim = command in CLAIM_MODES
    fields, repeated = {'activity_id'}, set()
    if claim:
        action, number = 'award', CLAIM_MODES[command]
        fields.add('assignment_id')
        repeated.add('assignment_id')
    elif command in AFFIX_MODES:
        action, number = 'select_affixes', AFFIX_MODES[command]
        fields.add('buff_list')
        repeated.add('buff_list')
    elif command in SEASON_TIP_MODES:
        action, number = 'season_tip', SEASON_TIP_MODES[command]
    else:
        action, number = 'reset', RESET_MODES[command]
        if command not in RESET_ALL:
            fields.add('stage_id')
            if command == 89802:
                fields.add('team_index')
    request = connection._decode_owned_rpc(
        frame, f'p89_pb.cs_{command}', 'core-challenge-request-invalid', fields, repeated_fields=repeated,
    )
    plan = connection._plan
    reply = command + 1
    message = f'p89_pb.sc_{reply}'
    failure = {'result': 2, 'reward_list': []} if claim else {'result': 2}
    if not available(plan):
        return _batch(connection, frame, [(reply, message, failure)])
    settings, now = plan._settings_store.snapshot(), plan._now()
    body = {'mode': number, **request}
    if action == 'reset':
        if command not in RESET_ALL and command != 89806 and not request['stage_id']:
            return _batch(connection, frame, [(reply, message, failure)])
        body.update(stage_id=request.get('stage_id', 0), team_index=request.get('team_index'))
    try:
        tx, effect, notes = preview(plan, settings, now, action, body)
    except ValueError as error:
        if not str(error).startswith(('core-challenge-', 'core-timed-grants-')):
            raise
        return _batch(connection, frame, [(reply, message, failure)])
    response = {'result': 0, 'reward_list': effect['items']} if claim else {'result': 0}
    frames = _batch(connection, frame, [(reply, message, response), *notes],
                    transaction=tx, revision=settings['revision'] if tx is not None else None)
    if action == 'reset':
        _invalidate_reset_battle(connection, body)
    elif action == 'select_affixes' and tx is not None:
        _invalidate_reset_battle(connection, dict(body, stage_id=0, team_index=None))
    return frames


def _invalidate_reset_battle(connection, body):
    sessions = getattr(connection._plan, '_battle_sessions', None)
    session = sessions.current() if sessions is not None else None
    if session is None or session.mode != 'core_challenge' or session.owner is not connection or session.settled:
        return
    selected = session.selection_snapshot
    stage, team = body['stage_id'], body['team_index']
    if (selected['mode'] == body['mode']
            and body['activity_id'] in (selected['activity_id'], selected['parent_activity_id'])
            and (not stage or selected['stage_id'] == stage)
            and (team is None or selected['team_index'] == team)):
        sessions.invalidate(session)
