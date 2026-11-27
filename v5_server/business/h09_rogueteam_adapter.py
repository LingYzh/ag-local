"""RogueTeam outside actions through the existing connection/CAS boundary.

Run actions are added to this same domain as their typed reducers are admitted.
The reward index is probed only at the sixty fixed point keys, never scanned.
"""
from copy import deepcopy
from hashlib import sha256

from v5_server.business import h09_rogueteam_activity_rules as activities
from v5_server.business import h09_rogueteam_intents as intents
from v5_server.business import h09_rogueteam_point_rules as points
from v5_server.business import h09_rogueteam_projector as mode

SCENE_RPC_SPECS = {
    88004: ('node', {'node_id'}),
    88008: ('floor', {'sign'}),
    88024: ('event', {'opt_id'}),
    88102: ('recruit', {'hero_list'}),
    88200: ('claim', {'event_id', 'param_arg'}),
    88202: ('reroll', {'event_id'}),
    88212: ('discard', {'item_id_list'}),
    88218: ('plot', set()),
    88222: ('shop_buy', {'index'}),
    88224: ('shop_refresh', set()),
}

def available(plan):
    from v5_server.business.h07_account_snapshot import (
        FRESH_POLICY_V10, MODERN_FRESH_POLICIES, configured_fresh_policy,
    )
    runtime = getattr(plan, '_sqlite_runtime', None)
    if runtime is None:
        return False
    commands = {row['command'] for row in plan._seed['records']}
    return (configured_fresh_policy(plan._seed) in (FRESH_POLICY_V10, *MODERN_FRESH_POLICIES)
            or {88305, 88309} <= commands
            or mode.REPLAY_KEY in runtime.role_state.get('gear_projectors', {}))


def context(plan):
    from v5_server.business.h09_sqlite_store import canonical
    runtime = getattr(plan, '_sqlite_runtime', None)
    if runtime is None:
        raise ValueError('rogueteam-sql-required')
    save_id = runtime.store.save_id
    intents._validate_save_id(save_id)
    from . import h09_rogueteam_run_state as run_state
    projected = runtime.role_state.get('gear_projectors', {}).get(mode.REPLAY_KEY)
    state = None
    if projected is not None:
        if type(projected) is not mode.Projector:
            raise ValueError('rogueteam-projector-invalid')
        projected.validate_current()
        state = projected._state
    next_run = state['metadata']['_next_run'] if state is not None else 1
    probes = {next_run}
    recent = state.get('recent_report') if state is not None else None
    if recent is not None:
        probes.add(recent['run_id'])
    active = state['metadata']['active'] if state is not None else None
    if active is not None:
        probes.add(active['run_id'])
    point_keys = {reward_id: canonical([save_id, points.ACTIVITY_ID, reward_id]).decode('ascii')
                  for reward_id in points.POINT_REWARDS}
    run_keys = {run_id: canonical(run_state.receipt_key(save_id, run_id)).decode('ascii')
                for run_id in sorted(probes)}
    receipts = runtime.store.receipts_by_key([*point_keys.values(), *run_keys.values()])
    claimed = []
    for reward_id, key in point_keys.items():
        receipt = receipts.get(key)
        if receipt is None:
            continue
        _, rewards = points.POINT_REWARDS[reward_id]
        expected = {'items': [{'id': ident, 'num': amount} for ident, amount in rewards]}
        if receipt['family'] != 'rogueteam_point' or receipt['result'] != expected:
            raise ValueError('rogueteam-point-receipt-invalid')
        claimed.append(reward_id)
    indexed_runs = []
    for run_id, key in run_keys.items():
        receipt = receipts.get(key)
        if receipt is None:
            continue
        # An indexed active/next run is inconsistent; never repay it merely
        # because its current DTO is old. The only repeatable report is recent.
        if recent is None or recent['run_id'] != run_id:
            raise ValueError('rogueteam-run-already-indexed')
        spec = run_state.receipt_spec(state)
        expected_input = sha256(canonical({
            'family': spec['family'], 'key': spec['key'],
            'input': spec['input'], 'result': spec['result'],
        })).hexdigest()
        if (receipt['family'] != spec['family']
                or receipt['input_sha256'] != expected_input
                or receipt['result'] != spec['result']):
            raise ValueError('rogueteam-run-receipt-invalid')
        indexed_runs.append(run_id)
    return {'version': 2, 'save_id': save_id, 'indexed_points': sorted(claimed),
            'indexed_runs': indexed_runs}


def current(plan, values):
    runtime = getattr(plan, '_sqlite_runtime', None)
    if runtime is None:
        raise ValueError('rogueteam-sql-required')
    found = runtime.role_state.get('gear_projectors', {}).get(mode.REPLAY_KEY)
    if found is None:
        return mode.Projector(values)
    if type(found) is not mode.Projector:
        raise ValueError('rogueteam-projector-invalid')
    return deepcopy(found)


def current_task_rows(plan, settings, now):
    """Read the actual shared checkpoint at 77 fixed task IDs, not its history."""
    from . import h07_task_rewards as task_rules
    from .h09_rogueteam_task_data import TASK_IDS
    runtime = getattr(plan, '_sqlite_runtime', None)
    checkpoint = getattr(plan, '_task_replay_checkpoint', None)
    if checkpoint is not None:
        values = plan._role_replay_values(settings, now)
        projected = task_rules.project_task_state(values, settings, now, checkpoint=checkpoint)
    else:
        projected = getattr(runtime, 'task_state', {}).get('projector')
        if projected is None:
            # Only a zero-history disposable/fresh fixture may lack the runtime
            # checkpoint. Never fall back to replaying a populated journal.
            ledger = settings.get('role_transactions')
            if type(ledger) is not list or ledger:
                raise ValueError('rogueteam-task-checkpoint-required')
            projected = task_rules.TaskProjector(plan._role_replay_values(settings, now))
    if type(projected) is not task_rules.TaskProjector:
        raise ValueError('rogueteam-task-owner-invalid')
    return [deepcopy(projected.tasks[ident]) for ident in TASK_IDS if ident in projected.tasks]


def observe(plan, settings, now, *, include_run_context=False, include_player_context=False):
    from v5_server.business.h07_gear_rpc import preview_values_with_balances
    values = plan._role_replay_values(settings, now)
    values[-88] = context(plan)
    values[11001] = activities.activity_overlay(values.get(11001, {'activity_list': []}))
    _, _, initial, initial_sources = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False)
    overlays, private = {}, {mode.REPLAY_KEY: None}
    commands = {88305, 88309, 32009, 11001, 15009, 17009, 28001, 53001}
    if include_player_context:
        commands.update((12009, 13009, 46011, 50001, 73001))
    own, balances, sources, _ = plan._role_projection(
        now, settings, initial, initial_sources, provider_overlays=overlays,
        provider_commands=commands,
        private_projectors=private)
    values.update(overlays)
    values = preview_values_with_balances(values, balances, sources)
    values[14009] = own
    if include_player_context:
        owner = plan._sqlite_runtime.role_state.get('task_projector')
        if owner is not None and owner.user_level is not None:
            values[12009] = dict(values[12009], user_level=owner.user_level)
    projected = current(plan, values)
    dto = private[mode.REPLAY_KEY]
    if type(dto) is not dict or set(dto) != {'effects', 'changed', 'state'}:
        raise ValueError('rogueteam-private-response-invalid')
    projected._state = deepcopy(dto['state'])
    state = projected.current(values, balances, sources, now, own=own)
    task_rows = None
    if include_run_context or state['version'] == 2:
        task_rows = current_task_rows(plan, settings, now)
        values[28001] = dict(values.get(28001, {}), assignment_list=task_rows)
    return {'settings': settings, 'now': now, 'projector': projected, 'state': state,
            'values': values, 'own': own, 'balances': balances, 'sources': sources,
            'initial': initial, 'initial_sources': initial_sources, 'task_rows': task_rows}


def initialization_notifications(plan, settings, now):
    if not available(plan):
        return None
    from v5_server.business.h07_gear_rpc import replay_provider_values
    values = plan._role_replay_values(settings, now)
    selected = {key: projector for key, projector in
                plan._sqlite_runtime.role_state.get('gear_projectors', {}).items()
                if key in (88305, mode.REPLAY_KEY)}
    values = replay_provider_values(values, selected)
    projected = current(plan, values)
    if projected._state is None and projected._provider is None and projected._points_provider is None:
        # Only the verified fresh policy reaches this case. No wallet projection,
        # history walk, adoption write, or permanent receipt lookup at login.
        projected._state = intents.fresh_state(plan._sqlite_runtime.store.save_id, now)
    rendered = projected.render_into(dict(values))
    notes = [(command, f'p88_pb.sc_{command}', rendered[command])
             for command in (88305, 88309)]
    if projected._state is not None and projected._state['version'] == 2:
        from .h09_rogueteam_active import cold_render_metadata
        from .h09_rogueteam import initialization_notifications as render_active
        metadata = cold_render_metadata(projected._state['metadata'])
        notes.extend((command, f'p88_pb.sc_{command}', payload)
                     for command, payload in render_active(metadata))
    return notes


def preview(plan, settings, now, action, body):
    from v5_server.business.h07_role_transactions import inventory_notification
    observed = observe(plan, settings, now, include_run_context=action in intents.RUN_ACTIONS)
    if (action == 'settle' and observed['state']['metadata']['active'] is None
            and observed['state']['recent_report'] is None):
        action = 'retire_legacy'
    tx = mode.make_intent(observed['projector'], action, body, now, observed['own'],
                          observed['values'], observed['balances'], observed['sources'])
    candidate = deepcopy(settings)
    candidate['role_transactions'].append(tx)
    overlays, private = {}, {mode.REPLAY_KEY: None}
    own, balances, sources, _ = plan._role_projection(
        now, candidate, observed['initial'], observed['initial_sources'],
        provider_overlays=overlays,
        provider_commands={88305, 88309, 32009, 53001, 15009, 17009}, private_projectors=private)
    dto = private[mode.REPLAY_KEY]
    if (type(dto) is not dict or set(dto) != {'effects', 'changed', 'state'}
            or type(dto['changed']) is not bool or type(dto['effects']) is not dict
            or own != observed['own']):
        raise ValueError('rogueteam-private-response-invalid')
    effects = dto['effects']
    notes = []
    changed = {ident for ident in set(balances) | set(observed['balances'])
               if balances.get(ident, 0) != observed['balances'].get(ident, 0)}
    if changed:
        notes.append(inventory_notification(changed, balances, sources, observed['values']))
    for row in effects['notifications']:
        if (type(row) not in (list, tuple) or len(row) != 3
                or row[0] != 17023 or row[1] != 'p17_pb.sc_17023'
                or type(row[2]) is not dict
                or set(row[2]) != {'normal_items'}
                or type(row[2]['normal_items']) is not list):
            raise ValueError('rogueteam-profile-notification-invalid')
        # Wallet deltas above are absolute balances. Profile entitlements use
        # the grant helper's separate native 17023 normal-item acquisition path.
        notes.append((17023, row[1], deepcopy(row[2])))
    if dto['state'] is not None and dto['state']['version'] == 2:
        from .h08_achievement import progress_notification
        after_rows = current_task_rows(plan, candidate, now)
        before_rows = {row['id']: row for row in observed['task_rows'] or ()}
        changed_rows = [row for row in after_rows if row['id'] in before_rows
                        and row['complete_flag'] == 0
                        and row['progress'] != before_rows[row['id']]['progress']]
        if changed_rows:
            notes.append((28007, 'p28_pb.sc_28007', {'progress_list': changed_rows}))
        achievement_note = progress_notification(observed['values'].get(53001),
            overlays.get(53001, observed['values'].get(53001)))
        if achievement_note is not None:
            notes.append(achievement_note)
    provider_notes = []
    for command in effects['provider_commands']:
        if command not in (88305, 88309) or type(overlays.get(command)) is not dict:
            raise ValueError('rogueteam-provider-notification-invalid')
        provider_notes.append((command, f'p88_pb.sc_{command}', deepcopy(overlays[command])))
    if action in intents.RUN_ACTIONS:
        mode_frames = effects.get('mode_frames', [])
        mode_notes = []
        response_command = intents.run_actions.ACK_COMMANDS.get(action)
        ack_positions = []
        for command, payload in mode_frames:
            if command == response_command:
                if payload != effects['response']:
                    raise ValueError('rogueteam-mode-response-mismatch')
                ack_positions.append(len(mode_notes))
            else:
                mode_notes.append((command, f'p{command // 1000}_pb.sc_{command}', deepcopy(payload)))
        if action not in ('settle', 'retire_legacy'):
            if (response_command is not None and len(ack_positions) != 1
                    or response_command is None and ack_positions):
                raise ValueError('rogueteam-mode-response-invalid')
            if ack_positions:
                effects['response_position'] = ack_positions[0]  # transport-only detached DTO metadata
            notes = mode_notes + notes + provider_notes
        else:
            if ack_positions:
                raise ValueError('rogueteam-mode-response-invalid')
            effects['response_position'] = len(mode_notes) + len(notes)
            notes = mode_notes + notes + provider_notes
    else:
        notes = provider_notes + notes if action == 'technology' else notes + provider_notes
    return tx, dto, notes


def handle_rpc(connection, frame):
    if frame.command == 88030:
        return handle_playing_state(connection, frame)
    if frame.command not in (88100, 88306, 88300, 88316, 60054) and frame.command not in SCENE_RPC_SPECS:
        return None
    if frame.command in SCENE_RPC_SPECS:
        action, fields = SCENE_RPC_SPECS[frame.command]
        repeated = {'recruit': {'hero_list'}, 'discard': {'item_id_list'}}
        request = connection._decode_owned_rpc(frame, f'p88_pb.cs_{frame.command}',
            f'rogueteam-{action}-payload-invalid', fields,
            repeated_fields=repeated.get(action, set()))
        if action == 'event':
            from .h09_rogueteam_events import manual_discard_effect
            if manual_discard_effect(request['opt_id']) is not None:
                action = 'event_discard'
    elif frame.command == 88100:
        request = connection._decode_owned_rpc(frame, 'p88_pb.cs_88100',
            'rogueteam-start-payload-invalid',
            {'template_id', 'difficult', 'hero_list', 'affix_pool_id_list'},
            repeated_fields={'hero_list', 'affix_pool_id_list'})
        action = 'start'
    elif frame.command == 88306:
        request = connection._decode_owned_rpc(frame, 'p88_pb.cs_88306',
            'rogueteam-settle-payload-invalid', set())
        action = 'settle'
    elif frame.command == 88316:
        request = connection._decode_owned_rpc(frame, 'p88_pb.cs_88316',
            'rogueteam-score-selection-payload-invalid', {'main_id', 'id'})
        action = 'last_score'
    elif frame.command == 88300:
        request = connection._decode_owned_rpc(frame, 'p88_pb.cs_88300',
            'rogueteam-tech-payload-invalid', {'template_id', 'tree_id'})
        action = 'technology'
    else:
        request = connection._decode_owned_rpc(frame, 'p60_pb.cs_60054',
            'rogueteam-point-payload-invalid', {'point_reward_id_list'},
            repeated_fields={'point_reward_id_list'})
        ids = request.get('point_reward_id_list', [])
        if not any(type(ident) is int and ident in points.POINT_REWARDS for ident in ids):
            return None  # The existing Ash batch keeps its own exact rule boundary.
        action = 'point_claim'
    package = frame.command // 1000

    def reply(result, *, tx=None, revision=None, notes=(), response=None, position=None):
        body = ({'result': result, 'total_time': 0} if frame.command == 88306
                else {'result': result}) if response is None else response
        return connection._encode_owned_rpc_reply(frame, frame.command + 1,
            f'p{package}_pb.sc_{frame.command + 1}',
            'rogueteam-outside-updated' if result == 0 else 'rogueteam-outside-rejected',
            setting=('role_transaction', (tx, revision)) if tx is not None else None,
            notifications=list(notes), response_values=body,
            response_position=0 if frame.command in (88100, 88300) else position)

    plan = connection._plan
    if not available(plan):
        return reply(2)
    try:
        settings = plan._settings_store.snapshot()
        from .h09_rogueteam_presentation import require_presented
        runtime = plan._sqlite_runtime
        committed = runtime.role_state.get('gear_projectors', {}).get(mode.REPLAY_KEY)
        require_presented(connection, frame,
            committed._state if type(committed) is mode.Projector else None, action)
        tx, dto, notes = preview(plan, settings, plan._now(), action, request)
    except ValueError:
        return reply(2)
    return reply(0, tx=tx if dto['changed'] else None,
                 revision=settings['revision'], notes=notes, response=dto['effects']['response'],
                 position=dto['effects'].get('response_position'))


def handle_playing_state(connection, frame):
    """Read-only88030; replay an owned current view without consuming a lease."""
    request = connection._decode_owned_rpc(frame, 'p88_pb.cs_88030',
        'rogueteam-playing-payload-invalid', {'type'})
    notes = []
    result = 2
    plan = connection._plan
    if (type(request['type']) is int and 0 <= request['type'] <= 0xffffffff and available(plan)):
        try:
            settings = plan._settings_store.snapshot()
            values = plan._role_replay_values(settings, plan._now())
            projected = current(plan, values)
            projected.validate_current()
            state = projected._state
            if state is None and projected._provider is not None:
                state = intents.adopt_state(plan._sqlite_runtime.store.save_id,
                    projected._provider, projected._points_provider, plan._now())
            if state is not None and state['outside']['legacy_active']:
                raise ValueError('rogueteam-legacy-active-unsupported')
            if state is not None and state['metadata']['active'] is not None:
                from .h09_rogueteam_active import cold_render_metadata
                from .h09_rogueteam import initialization_notifications as render_active
                packets = render_active(cold_render_metadata(state['metadata']))
                ordered = [row for row in packets if row[0] == 88211]
                ordered.extend(row for row in packets if row[0] != 88211)
                notes = [(command, f'p88_pb.sc_{command}', payload) for command, payload in ordered]
            else:
                notes = [(88211, 'p88_pb.sc_88211', {'id': 0, 'value': 0})]
            result = 0
        except ValueError:
            notes = []
    return connection._encode_owned_rpc_reply(frame, 88031, 'p88_pb.sc_88031',
        'rogueteam-playing-observed' if result == 0 else 'rogueteam-playing-rejected',
        response_values={'result': result}, notifications=notes)
