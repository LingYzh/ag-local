"""Local entry, menu, and settlement handlers for two bounded battle modes.

All provider mutations are typed local intents replayed by
``h08_weekly_mode_rules``. UDP outcome, owner, endpoint peer, and report nonce
remain owned by the shared battle session/endpoint path.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import replace

from v5_server.network.framing import server_window_end
from v5_server.business import h08_weekly_mode_rules as rules
from v5_server.business.h08_battle_session import BattleSessionError
from v5_server.network.battle_report import PrologueReport
from v5_server.network.codec import CodecError


RPC_COMMANDS = frozenset({44010, 44012, 44014, 44016, 44024, 44026, 44028, 44030, 45202, 45004, 45006, 45104, 45102, 45112, 45204, 45106, 45108, 45110})
_WEEKLY_MODES = frozenset({"black_zone", "dream_reconstruction", "dream_normal", "mythic_normal"})
_PROJECTION_COMMANDS = frozenset({44007, 44009, 44019, 44021, 44023, 45001, 45101, 45201})
_PLAYER_PROJECTION_COMMANDS = frozenset({12009, 13009, 46011, 50001, 73001})


def _soft_failure(connection, frame, response_command: int, response_message: str):
    return connection._encode_owned_rpc_reply(
        frame, response_command, response_message, "weekly_mode_business_rejected",
        response_values={"result": 2},
    )


def _state(plan, settings, now, *, include_player_context=False, include_oath=False):
    """Read providers through the replayed ledger without touching the seed."""
    from v5_server.business.h07_account_snapshot import role_wallet_inputs
    from v5_server.business.h07_gear_rpc import _seed_values

    balances, sources = role_wallet_inputs(plan, now, settings)
    overlays = {}
    commands = set(_PROJECTION_COMMANDS)
    if include_player_context:
        commands.update(_PLAYER_PROJECTION_COMMANDS)
    if include_oath:
        commands.add(14503)
    own, balances, sources, _rewards = plan._role_projection(
        now, settings, balances, sources,
        provider_overlays=overlays,
        provider_commands=commands,
    )
    values = dict(_seed_values(plan))
    values.update(overlays)
    values[14009] = own
    runtime = getattr(plan, '_sqlite_runtime', None)
    if runtime is not None and settings['role_transactions'].pending:
        runtime.role_checkpoint.mark_role_preview(settings, now)
    checkpoint = runtime.role_checkpoint._entry if runtime is not None else None
    task_owner = checkpoint[3].get('task_projector') if checkpoint else None
    if include_player_context and task_owner is not None and task_owner.user_level is not None and type(values.get(12009)) is dict:
        values[12009] = dict(values[12009], user_level=task_owner.user_level)
    if 45201 not in values:
        menu = {'mode':0, 'next_refresh_time':rules.period_bounds('dream', now)[1],
                'difficulty_list':list(rules.DIFFICULTY_LIST)}
        values[45201] = menu
        overlays[45201] = menu
    return values, overlays, balances, sources


def _active_battle(connection):
    sessions = getattr(connection._plan, "_battle_sessions", None)
    session = sessions.current() if sessions is not None else None
    return session if session is not None and not session.settled else None


def _attempt_generation(plan, family):
    runtime = getattr(plan, '_sqlite_runtime', None)
    if runtime is None:
        return None
    from v5_server.business.h07_gear_rpc import projector_key
    projector = runtime.role_state.get('gear_projectors', {}).get(projector_key(rules))
    generations = getattr(projector, '_attempt_generation', {})
    value = generations.get(family, 0) if type(generations) is dict else None
    if type(value) is not int or not 0 <= value <= 0xffffffffffffffff:
        raise BattleSessionError('weekly-attempt-generation-invalid')
    return value


def initialization_notifications(plan, now=None):
    """Restore the selected advance before the client can open its mode UI.

    45101 has no imported seed row, so it supplements the fixed seed batch.
    Sending mode2 without its advance state leaves the frozen view uninitialized.
    """
    store = getattr(plan, "_settings_store", None)
    if store is None:
        return []
    settings = store.snapshot()
    _values, overlays, _balances, _sources = _state(plan, settings, plan._now() if now is None else now)
    seeded = {row['command'] for row in plan._seed['records']}
    notes = [(cmd, f'p45_pb.sc_{cmd}', overlays[cmd]) for cmd in (45201, 45001)
             if cmd not in seeded and type(overlays.get(cmd)) is dict]
    current = overlays.get(45101)
    if current is not None:
        notes.append((45101, 'p45_pb.sc_45101', rules.validate_mode_provider(current)))
    return notes


def _decode_weekly_request(connection, frame):
    if frame.command in (45004, 45006):
        return connection._decode_owned_rpc(frame, f'p45_pb.cs_{frame.command}',
            'weekly-dream-normal-request-invalid', {'star'} if frame.command == 45004 else {'group_id'})
    if frame.command in (44010, 44012, 44014, 44016):
        fields = {44010:set(), 44012:{'star'}, 44014:set(), 44016:{'difficulty'}}[frame.command]
        return connection._decode_owned_rpc(frame, f'p44_pb.cs_{frame.command}',
                                            'weekly-normal-request-invalid', fields)
    if frame.command in (45108, 45110):
        target = 'id' if frame.command == 45108 else 'group_id'
        return connection._decode_owned_rpc(frame, f'p45_pb.cs_{frame.command}',
            'weekly-boss-team-invalid', {target, 'heroes_cfg'}, repeated_fields={'heroes_cfg'})
    if frame.command == 44026:
        return connection._decode_owned_rpc(frame, 'p44_pb.cs_44026', 'weekly-black-zone-reset-invalid', set())
    if frame.command in (44024, 44028, 44030):
        return connection._decode_owned_rpc(
            frame, f"p44_pb.cs_{frame.command}", "weekly-black-zone-request-invalid",
            {"difficulty_id"} if frame.command != 44030 else set(),
        )
    if frame.command == 45202:
        return connection._decode_owned_rpc(
            frame, "p45_pb.cs_45202", "weekly-mode-select-invalid", {"select"},
        )
    if frame.command == 45104:
        return connection._decode_owned_rpc(
            frame, "p45_pb.cs_45104", "weekly-boss-select-invalid",
            {"id", "affix_index_list", "time_index_list", "diffculty_index"},
            repeated_fields={"affix_index_list", "time_index_list"},
        )
    if frame.command == 45204:
        return connection._decode_owned_rpc(
            frame, "p45_pb.cs_45204", "weekly-mode-reset-invalid", set(),
        )
    if frame.command == 45106:
        return connection._decode_owned_rpc(
            frame, "p45_pb.cs_45106", "weekly-boss-reset-invalid", {"boss_id"},
        )
    if frame.command == 45102:
        return connection._decode_owned_rpc(
            frame, "p45_pb.cs_45102", "weekly-cycle-claim-invalid", {"point"},
        )
    if frame.command == 45112:
        return connection._decode_owned_rpc(
            frame, "p45_pb.cs_45112", "weekly-cycle-claim-invalid", set(),
        )
    return None


def _tier_ack_updates_menu(connection, previous, current):
    """44025 applies only the requested tier in the native success callback."""
    raw = getattr(connection, '_sent_black_zone_menu', None)
    if raw is None or previous.get('challenge_info') or current.get('challenge_info'):
        return False
    try:
        delivered = rules.validate_black_zone_provider(connection._plan._codec.decode('p44_pb.sc_44023', raw))
    except (ValueError, CodecError):
        return False
    before = rules.black_zone_notification_provider(previous)
    for view in (before, delivered):
        view['now_difficulty'] = current['now_difficulty']
    return delivered == current == before


def _mode_reply(connection, frame, *, transaction, revision, providers, result_command,
                result_message, event_code):
    notifications = []
    for command, message, value in providers:
        notifications.append((command, message, deepcopy(value)))
    return connection._encode_owned_rpc_reply(
        frame, result_command, result_message, event_code,
        notifications=notifications,
        setting=("role_transaction", (transaction, revision)),
        response_values={"result": 0},
    )


def handle_weekly_mode_rpc(connection, frame):
    """Handle captured selection/claim actions after root routes menu RPCs here."""
    if frame.command not in RPC_COMMANDS:
        return None
    request = _decode_weekly_request(connection, frame)
    response_command = {
        44010:44011, 44012:44013, 44014:44015, 44016:44017,
        44024: 44025, 44026: 44027, 44028: 44029, 44030: 44031,
        45202: 45203, 45104: 45105, 45102: 45103, 45112: 45113,
        45204: 45205, 45106: 45107,
        45108: 45109, 45110: 45111,
        45004: 45005, 45006: 45007,
    }[frame.command]
    response_message = f"p{response_command // 1000}_pb.sc_{response_command}"
    if _active_battle(connection) is not None:
        if frame.command in (45108, 45110):
            try:
                plan = connection._plan
                values, _, _, _ = _state(plan, plan._settings_store.snapshot(), plan._now())
                provider_command = 45101 if frame.command == 45108 else 45001
                current = values.get(provider_command)
                if type(current) is dict:
                    return connection._encode_owned_rpc_reply(frame, response_command, response_message,
                        'weekly_boss_team_rejected', notifications=[(provider_command,
                        f'p45_pb.sc_{provider_command}', current)], response_values={'result':2})
            except ValueError:
                pass
        return _soft_failure(connection, frame, response_command, response_message)
    if getattr(connection._plan, "_settings_store", None) is None:
        return _soft_failure(connection, frame, response_command, response_message)
    from v5_server.business.h07_account_snapshot import InitializationError
    from v5_server.business.h07_settings_store import SettingsStoreError

    plan = connection._plan
    try:
        now = plan._now()
        settings = plan._settings_store.snapshot()
        if frame.command in (45004, 45006):
            if getattr(plan, '_sqlite_runtime', None) is None:
                return _soft_failure(connection, frame, response_command, response_message)
            current, _, before_balances, before_sources = _state(plan, settings, now)
            checkpoint = plan._sqlite_runtime.role_checkpoint._entry
            projector = checkpoint[3]['gear_projectors'].get(rules.PROVIDER_COMMAND) if checkpoint else None
            normal = getattr(projector, '_dream_normal_state', None)
            action = 'claim' if frame.command == 45004 else 'reset'
            target = request['star' if action == 'claim' else 'group_id']
            transaction = rules.make_dream_normal_transaction(action, target, normal, now)
            candidate = deepcopy(settings); candidate['role_transactions'].append(transaction)
            after, overlays, after_balances, after_sources = _state(plan, candidate, now)
            notes = [(45001, 'p45_pb.sc_45001', after[45001])]
            response = {'result': 0}
            if action == 'claim':
                from v5_server.business.h07_role_transactions import inventory_notification
                from v5_server.business import h09_dream_normal_rules as dream_normal
                _, rewards = dream_normal.claim(normal, target)
                changed = sorted(item for item in set(before_balances) | set(after_balances)
                                 if before_balances.get(item, 0) != after_balances.get(item, 0))
                notes.append(inventory_notification(changed, after_balances, after_sources, current))
                response['item_list'] = rewards
                from v5_server.business.h09_newbie_v3_adapter import available
                if available(plan):
                    from v5_server.business.h07_task_rewards import task_progress_notifications
                    progress = task_progress_notifications(current, settings, candidate, now,
                        checkpoint=plan._sqlite_runtime.task_checkpoint)
                    if progress is not None:
                        notes.append(progress)
            return connection._encode_owned_rpc_reply(frame, response_command, response_message,
                'weekly_dream_normal_' + action, notifications=notes,
                setting=('role_transaction', (transaction, settings['revision'])), response_values=response)
        if frame.command in (44010, 44012, 44014, 44016):
            current, _overlays, before_balances, before_sources = _state(plan, settings, now)
            if frame.command == 44010:
                notes = [(cmd, f'p44_pb.sc_{cmd}',
                          rules.black_zone_notification_provider(current[cmd]) if cmd == 44023 else current[cmd])
                         for cmd in (44007,44009,44019,44021,44023)
                         if type(current.get(cmd)) is dict]
                return connection._encode_owned_rpc_reply(frame, 44011, 'p44_pb.sc_44011',
                    'weekly_normal_info', notifications=notes, response_values={'result':0})
            if frame.command == 44014:
                status = current.get(44019)
                if type(status) is dict and status.get('is_new_difficulty') is False:
                    return connection._encode_owned_rpc_reply(frame, 44015, 'p44_pb.sc_44015',
                        'weekly_normal_unchanged', response_values={'result':0})
                difficulty = status.get('difficulty') if type(status) is dict else None
                if type(difficulty) is int and difficulty not in rules.normal_rules.REWARDS:
                    # Older saves can be unselected (0) or use the legacy 1001
                    # family. Its read-mark owner only clears the notification.
                    return None
            if getattr(plan, '_sqlite_runtime', None) is None:
                return _soft_failure(connection, frame, response_command, response_message)
            if frame.command == 44016:
                status = current.get(44019)
                current_difficulty = status.get('difficulty') if type(status) is dict else None
                requested_difficulty = request['difficulty']
                runtime = plan._sqlite_runtime
                checkpoint = runtime.role_checkpoint._entry
                normal_projector = (checkpoint[3]['gear_projectors'].get(rules.PROVIDER_COMMAND)
                                    if checkpoint else None)
                normal_state = getattr(normal_projector, '_normal_state', None)
                legacy_request = (requested_difficulty not in rules.normal_rules.REWARDS
                                  or (type(current_difficulty) is not int
                                      or current_difficulty not in rules.normal_rules.REWARDS)
                                  and type(normal_state) is not dict)
                if legacy_request:
                    # Preserve the captured 44016 contract for r705's
                    # unselected/1001 state and any client-exposed tier outside
                    # the local 1..13 normal catalog. This projector changes
                    # only 44019; 44009 progress and the exact choice list stay
                    # owned by their existing providers.
                    from v5_server.business import h08_captured_selections
                    available = h08_captured_selections.allowed_targets(current).get(
                        'mythic_difficulty', set(),
                    )
                    if requested_difficulty not in available:
                        return _soft_failure(connection, frame, response_command, response_message)
                    transaction = h08_captured_selections.make_transaction(
                        frame.command, request, now,
                    )
                    if transaction is None:
                        return _soft_failure(connection, frame, response_command, response_message)
                    candidate = deepcopy(settings)
                    candidate['role_transactions'].append(transaction)
                    after, _overlays, _balances, _sources = _state(plan, candidate, now)
                    provider = after.get(44019)
                    if type(provider) is not dict:
                        return _soft_failure(connection, frame, response_command, response_message)
                    return _mode_reply(connection, frame, transaction=transaction,
                        revision=settings['revision'],
                        providers=[(44019, 'p44_pb.sc_44019', provider)],
                        result_command=response_command, result_message=response_message,
                        event_code='mythic_difficulty_updated')
            if frame.command == 44012:
                star = request['star']
                difficulty = current.get(44019, {}).get('difficulty')
                transaction = {'kind':'weekly_normal_claim', 'target_id':star, 'items':[], 'timestamp':now,
                               'request':{'difficulty':difficulty, 'period_id':rules.period_bounds('mythic',now)[0]}}
            else:
                transaction = {'kind':'weekly_normal_read' if frame.command == 44014 else 'weekly_normal_select',
                               'target_id':1 if frame.command == 44014 else request['difficulty'],
                               'items':[], 'timestamp':now, 'request':{}}
            rules.validate_intent(transaction)
            candidate = deepcopy(settings); candidate['role_transactions'].append(transaction)
            after, overlays, after_balances, after_sources = _state(plan, candidate, now)
            if frame.command == 44012:
                from v5_server.business.h07_role_transactions import inventory_notification
                rewards = rules.normal_rules.REWARDS[difficulty]
                changed = sorted(item for item in set(before_balances)|set(after_balances)
                                 if before_balances.get(item,0) != after_balances.get(item,0))
                note = inventory_notification(changed, after_balances, after_sources, current)
                return connection._encode_owned_rpc_reply(frame, 44013, 'p44_pb.sc_44013',
                    'weekly_normal_claimed', setting=('role_transaction',(transaction, settings['revision'])),
                    notifications=[note], response_values={'result':0,'item_list':rewards})
            if after.get(44019) == current.get(44019) and after.get(44009) == current.get(44009):
                return connection._encode_owned_rpc_reply(frame, response_command, response_message,
                    'weekly_normal_unchanged', response_values={'result':0})
            notes = [(cmd, f'p44_pb.sc_{cmd}', after[cmd]) for cmd in (44019,44009) if type(after.get(cmd)) is dict]
            return _mode_reply(connection, frame, transaction=transaction, revision=settings['revision'],
                providers=notes, result_command=response_command, result_message=response_message,
                event_code='weekly_normal_updated')
        if frame.command in (45108, 45110):
            mode = 2 if frame.command == 45108 else 1
            command = 45101 if mode == 2 else 45001
            before, _before_overlays, _balances, _sources = _state(plan, settings, now)
            current = before.get(command)
            def reject_team():
                notes = [(command, f'p45_pb.sc_{command}', current)] if type(current) is dict else []
                return connection._encode_owned_rpc_reply(frame, response_command, response_message,
                    'weekly_boss_team_rejected', notifications=notes, response_values={'result':2})
            target = request['id' if mode == 2 else 'group_id']
            transaction = rules.make_boss_team_transaction(mode, target, request['heroes_cfg'], now)
            if transaction is None:
                return reject_team()
            candidate = deepcopy(settings); candidate['role_transactions'].append(transaction)
            try:
                after, _overlays, _balances, _sources = _state(plan, candidate, now)
            except InitializationError as error:
                if str(error.code).startswith(('weekly-mode-', 'dream-normal-')):
                    return reject_team()
                raise
            if after.get(command) == current:
                return connection._encode_owned_rpc_reply(frame, response_command, response_message,
                    'weekly_boss_team_unchanged', response_values={'result':0})
            return _mode_reply(connection, frame, transaction=transaction, revision=settings['revision'],
                providers=[], result_command=response_command, result_message=response_message,
                event_code='weekly_boss_team_saved')
        if frame.command == 44026:
            transaction = rules.make_black_zone_reset_transaction(now)
            candidate = deepcopy(settings)
            candidate['role_transactions'].append(transaction)
            _values, overlays, _balances, _sources = _state(plan, candidate, now)
            rules.validate_black_zone_provider(overlays.get(44023))
            return _mode_reply(connection, frame, transaction=transaction,
                revision=settings['revision'], providers=[], result_command=44027,
                result_message='p44_pb.sc_44027', event_code='weekly_black_zone_reset')
        if frame.command in (44028, 44030, 45102, 45112):
            from v5_server.business.h07_role_transactions import inventory_notification

            before_values, _before_overlays, before, before_sources = _state(plan, settings, now)
            black = frame.command in (44028, 44030)
            family = 'mythic' if black else 'dream'
            period = (rules.period_bounds(family,now)[0]
                      if getattr(plan,'_sqlite_runtime',None) is not None else None)
            ids = rules.claim_ids(frame.command, request, before_values, cumulative_black_zone=period is not None)
            if not ids:
                return connection._encode_owned_rpc_reply(
                    frame, response_command, response_message, "weekly_reward_empty",
                    response_values={"result": 0, "item_list": []},
                )
            transaction = rules.make_claim_transaction(frame.command, request, before_values, now,period_id=period)
            if transaction is None:
                return _soft_failure(connection, frame, response_command, response_message)
            candidate = deepcopy(settings)
            candidate["role_transactions"].append(transaction)
            values, _overlays, after, after_sources = _state(plan, candidate, now)
            rewards = rules.claim_rewards(black, ids, advance_id=transaction['target_id'])
            changed = sorted(item_id for item_id in set(before) | set(after)
                             if before.get(item_id, 0) != after.get(item_id, 0))
            if not changed:
                return _soft_failure(connection, frame, response_command, response_message)
            inventory = inventory_notification(changed, after, after_sources, before_values)
            notices = []
            if black and period is not None:
                notices.append((44023, 'p44_pb.sc_44023', rules.black_zone_notification_provider(values[44023])))
            notices.append(inventory)
            return _battle_batch(connection, frame, [*notices, (
                response_command, response_message, {"result": 0, "item_list": rewards})],
                transaction=transaction, revision=settings['revision'],
                provider_push_commands={notice[0] for notice in notices}, event_code='weekly_reward_claimed',
                period=(family, period) if period is not None else None)

        if frame.command == 44024:
            transaction = rules.make_black_zone_select_transaction(request["difficulty_id"], now)
            if transaction is None:
                return _soft_failure(connection, frame, response_command, response_message)
            token = getattr(plan._settings_store, '_request_token', None)
            observed = token.get('black_zone_selection') if token else None
            stable_menu = None
            if (observed is not None and observed[0] == now and not token.get('weekly_period_due')
                    and not settings['role_transactions'].pending):
                # The locked request already rendered both providers. The writer
                # applies the same rule before committing and releasing the reply.
                provider, changed = rules.select_black_zone_tier(observed[1], request['difficulty_id'])
                stable_menu = observed[1][44023]
            else:
                current, _, _, _ = _state(plan, settings, now)
                candidate = deepcopy(settings)
                candidate["role_transactions"].append(transaction)
                _, overlays, _, _ = _state(plan, candidate, now)
                provider = overlays.get(44023)
                if type(provider) is not dict:
                    return _soft_failure(connection, frame, response_command, response_message)
                changed = rules.validate_black_zone_provider(current.get(44023)) != provider
            if not changed:
                return connection._encode_owned_rpc_reply(
                    frame, response_command, response_message, "weekly_black_zone_selection_unchanged",
                    response_values={"result": 0},
                )
            menu = rules.black_zone_notification_provider(provider)
            pushes = ([] if stable_menu is not None and _tier_ack_updates_menu(connection, stable_menu, menu)
                      else [(44023, "p44_pb.sc_44023", menu)])
            return _mode_reply(
                connection, frame, transaction=transaction, revision=settings["revision"],
                providers=pushes,
                result_command=response_command, result_message=response_message,
                event_code="weekly_black_zone_selected",
            )
        if frame.command == 45202:
            roster = None
            normal_rosters = None
            if request['select'] in (3, 4) and getattr(plan, '_sqlite_runtime', None) is None:
                return _soft_failure(connection, frame, response_command, response_message)
            if request['select'] in (3, 4) and getattr(plan, '_sqlite_runtime', None) is not None:
                _state(plan, settings, now)
                checkpoint = plan._sqlite_runtime.role_checkpoint._entry
                projector = checkpoint[3]['gear_projectors'].get(rules.PROVIDER_COMMAND) if checkpoint else None
                normal = getattr(projector, '_dream_normal_state', None)
                if type(normal) is dict and normal['period_id'] == rules.period_bounds('dream', now)[0]:
                    normal_rosters = normal['rosters']
            if request['select'] == 101 and getattr(plan, '_sqlite_runtime', None) is not None:
                from v5_server.business.h07_gear_rpc import projector_key
                token = getattr(plan._settings_store, '_request_token', None)
                if type(token) is dict:
                    roster = token.get('weekly_rosters', {}).get(rules.period_bounds('dream', now)[0])
                projector = plan._sqlite_runtime.role_state['gear_projectors'].get(projector_key(rules))
                current = getattr(projector, '_provider', None)
                if type(current) is not dict or current.get('advance_id') != 101:
                    current = getattr(projector, '_advance_states', {}).get(101)
                if (roster is None and type(current) is dict and getattr(projector, '_period_state', {}).get('dream') == rules.period_bounds('dream', now)[0]):
                    roster = [row['id'] for row in rules.validate_mode_provider(current)['boss_list']]
            transaction = rules.make_mode_select_transaction(request["select"], now, roster=roster,
                                                              normal_rosters=normal_rosters)
            if transaction is None:
                return _soft_failure(connection, frame, response_command, response_message)
            candidate = deepcopy(settings)
            candidate["role_transactions"].append(transaction)
            _values, overlays, _balances, _sources = _state(plan, candidate, now)
            provider_command = 45001 if request['select'] in (3, 4) else 45101
            provider = overlays.get(provider_command)
            mode_provider = overlays.get(45201)
            # Preserve the observed response ordering: mode, advance state, result.
            if type(provider) is not dict or type(mode_provider) is not dict:
                return _soft_failure(connection, frame, response_command, response_message)
            return _mode_reply(
                connection, frame, transaction=transaction,
                revision=settings["revision"],
                providers=[
                    (45201, "p45_pb.sc_45201", mode_provider),
                    (provider_command, f'p45_pb.sc_{provider_command}', provider),
                ],
                result_command=response_command, result_message=response_message,
                event_code="weekly_mode_selected",
            )

        if frame.command == 45204:
            transaction = rules.make_mode_reset_transaction(now)
            if transaction is None:
                return _soft_failure(connection, frame, response_command, response_message)
            candidate = deepcopy(settings)
            candidate["role_transactions"].append(transaction)
            _values, overlays, _balances, _sources = _state(plan, candidate, now)
            mode_provider = overlays.get(45201)
            if (type(mode_provider) is not dict or mode_provider.get("mode") != 0
                    or overlays.get(45101) is not None):
                return _soft_failure(connection, frame, response_command, response_message)
            return _mode_reply(
                connection, frame, transaction=transaction,
                revision=settings["revision"], providers=[],
                result_command=response_command, result_message=response_message,
                event_code="weekly_mode_reset",
            )

        if frame.command == 45106:
            transaction = rules.make_boss_reset_transaction(request["boss_id"], now)
            if transaction is None:
                return _soft_failure(connection, frame, response_command, response_message)
            candidate = deepcopy(settings)
            candidate["role_transactions"].append(transaction)
            _values, overlays, _balances, _sources = _state(plan, candidate, now)
            provider = overlays.get(45101)
            if type(provider) is not dict:
                return _soft_failure(connection, frame, response_command, response_message)
            rules.validate_mode_provider(provider)
            return _mode_reply(
                connection, frame, transaction=transaction,
                revision=settings["revision"], providers=[],
                result_command=response_command, result_message=response_message,
                event_code="weekly_boss_reset",
            )

        transaction = rules.make_boss_select_transaction(
            request["id"], request["affix_index_list"], request["time_index_list"],
            request["diffculty_index"], now,
        )
        if transaction is None:
            return _soft_failure(connection, frame, response_command, response_message)
        _current, current_overlays, _balances, _sources = _state(plan, settings, now)
        current_provider = current_overlays.get(45101)
        if (type(current_provider) is not dict
                or current_provider.get("advance_id") not in (101, rules.MODE_SELECT)):
            return _soft_failure(connection, frame, response_command, response_message)
        candidate = deepcopy(settings)
        candidate["role_transactions"].append(transaction)
        _values, overlays, _balances, _sources = _state(plan, candidate, now)
        if type(overlays.get(45101)) is not dict:
            return _soft_failure(connection, frame, response_command, response_message)
        return _mode_reply(
            connection, frame, transaction=transaction,
            revision=settings["revision"], providers=[],
            result_command=response_command, result_message=response_message,
            event_code="weekly_boss_selected",
        )
    except InitializationError as error:
        if (str(error.code).startswith(('weekly-mode-', 'dream-normal-'))
                or (frame.command == 44016
                    and str(error.code).startswith('captured-selection-mythic-'))
                or (frame.command in (44028, 44030, 45102, 45112) and error.code in (
                    'role-inventory-wire-overflow', 'settings-store-role-revision-conflict'))):
            return _soft_failure(connection, frame, response_command, response_message)
        raise
    except (SettingsStoreError, rules.WeeklyModeError, ValueError, KeyError, TypeError, CodecError):
        return _soft_failure(connection, frame, response_command, response_message)


def _validate_common(common, *, expected_type, expected_dest, expected_index,
                     allowed_activity_ids=(0,)):
    if (type(common) is not dict
            or type(common.get("type")) is not int or common["type"] != expected_type
            or type(common.get("dest")) is not int or common["dest"] != expected_dest
            or type(common.get("activity_id", 0)) is not int
            or common.get("activity_id", 0) not in allowed_activity_ids
            or type(common.get("battle_times", 1)) is not int or common.get("battle_times", 1) != 1
            or type(common.get("index", 0)) is not int or common.get("index", 0) != expected_index
            or type(common.get("battle_vs", 305)) is not int or common.get("battle_vs", 305) != 305
            or common.get("opts", []) != []):
        raise BattleSessionError("weekly-battle-entry-out-of-scope")


def _battle_batch(connection, frame, rows, *, transaction=None, revision=None,
                  provider_push_commands=frozenset(), period=None, event_code='weekly_mode_battle_replied'):
    from v5_server.business.h06_session import SessionEvent

    start = connection._next_server_index
    if rows and start + len(rows) - 1 > server_window_end(connection._last_ack):
        connection._reject(frame.command, "server-index-exhausted")
    frames = tuple(connection._server_frame(
        command, connection._plan._codec.encode(message, values), start + offset,
        index=0 if command in provider_push_commands else frame.index,
    ) for offset, (command, message, values) in enumerate(rows))
    if period is not None and rules.period_bounds(period[0],connection._plan._now())[0] != period[1]:
        raise BattleSessionError('weekly-battle-period-crossed')
    if transaction is not None:
        connection._plan._save_setting("role_transaction", transaction, revision)
    connection._last_request_index = frame.index
    connection._last_ack = frame.server_index
    if frames:
        connection._highest_server_index = start + len(frames) - 1
        connection._next_server_index = start + len(frames)
    connection._events.append(SessionEvent("initialization", frame.command, event_code))
    return frames


def enter(connection, frame, request, sessions):
    from v5_server.business.h07_account_snapshot import InitializationError
    from v5_server.business.h08_battle_player import build_player

    session = None
    try:
        if _active_battle(connection) is not None:
            raise BattleSessionError("weekly-battle-already-active")
        if request.get("is_restarted_battle") != 0 or type(request.get("is_restarted_battle")) is not int:
            raise BattleSessionError("weekly-battle-entry-restarted")
        common = request["common_info"]
        mode_type = common.get("type") if type(common) is dict else None
        plan = connection._plan
        now = plan._now()
        settings = plan._settings_store.snapshot()
        values, overlays, _balances, _sources = _state(plan, settings, now, include_player_context=True)
        config = connection._base._broker._config

        if mode_type == 10:
            from v5_server.business import h09_dream_normal_rules as dream_normal
            if getattr(plan, '_sqlite_runtime', None) is None or values.get(45201, {}).get('mode') != 1:
                raise BattleSessionError('weekly-dream-normal-unselected')
            checkpoint = plan._sqlite_runtime.role_checkpoint._entry
            projector = checkpoint[3]['gear_projectors'].get(rules.PROVIDER_COMMAND) if checkpoint else None
            normal = dream_normal.validate(getattr(projector, '_dream_normal_state', None))
            stage = common.get('dest')
            groups = [gid for gid in normal['rosters'][str(normal['area_id'])]
                      if type(stage) is int and stage in rules.dream_normal_data.GROUPS[gid]['stages']]
            if len(groups) != 1:
                raise BattleSessionError('weekly-dream-normal-stage-unavailable')
            _validate_common(common, expected_type=10, expected_dest=stage, expected_index=0)
            selection = rules.WeeklyBattleSelection('dream_normal', normal['area_id'], groups[0],
                stage, stage, normal['area_id'], (), (), generation=normal['generation'] + 1)
            mode = 'dream_normal'
        elif mode_type == 11:
            if getattr(plan, '_sqlite_runtime', None) is None:
                raise BattleSessionError('weekly-normal-sql-required')
            stage = common.get('dest')
            difficulty, partition_id, _main = rules.normal_rules.partition(stage)
            status = values.get(44019)
            checkpoint = plan._sqlite_runtime.role_checkpoint._entry
            projector = checkpoint[3]['gear_projectors'].get(rules.PROVIDER_COMMAND) if checkpoint else None
            normal = getattr(projector, '_normal_state', None)
            if (type(status) is not dict or status.get('difficulty') != difficulty
                    or type(normal) is not dict or normal['difficulty'] != difficulty):
                raise BattleSessionError('weekly-normal-difficulty-unavailable')
            rules.normal_providers(normal)
            _validate_common(common, expected_type=11, expected_dest=stage, expected_index=0)
            selection = rules.WeeklyBattleSelection('mythic_normal', difficulty, partition_id,
                stage, stage, difficulty, (), (), generation=normal['generation'] + 1)
            mode = 'mythic_normal'
        elif mode_type == 35:
            selection = rules.black_zone_battle_selection(values, common.get("dest"), common.get("index", 0))
            _validate_common(
                common, expected_type=35, expected_dest=selection.wire_dest,
                # Client MYTHIC_FINAL is 105, also observed in the successful
                # dual-team entry capture; zero retains the existing contract.
                expected_index=0, allowed_activity_ids=(0, 105),
            )
            mode = "black_zone"
        elif mode_type == 100:
            provider = overlays.get(45101)
            if type(provider) is not dict:
                raise BattleSessionError("weekly-dream-advance-unselected")
            boss_id = common.get("index")
            selection = rules.battle_selection(provider, boss_id)
            heroes = [row.get('hero_id') for row in common.get('hero_list', []) if type(row) is dict]
            for boss in provider['boss_list']:
                if boss['id'] != boss_id and set(heroes) & set(boss['used_heroes']):
                    raise BattleSessionError('weekly-dream-team-locked')
            _validate_common(
                common, expected_type=100, expected_dest=selection.stage_id,
                expected_index=selection.boss_id,
            )
            mode = "dream_reconstruction"
        else:
            raise BattleSessionError("weekly-battle-mode-unsupported")

        player = build_player(
            values, common, config.user_id,
            channel=config.channel_id, server=config.server_id,
        )
        period = None
        if getattr(plan,'_sqlite_runtime',None) is not None:
            family = 'mythic' if mode in ('black_zone', 'mythic_normal') else 'dream'
            period = (family,rules.period_bounds(family,now)[0])
            selection = replace(selection,period_id=period[1],
                                generation=selection.generation if mode in ('mythic_normal', 'dream_normal') else _attempt_generation(plan, family),
                                hero_ids=tuple(row['hero_id'] for row in common['hero_list']))
        session = sessions.issue(
            connection, config.user_id,
            stage_id=selection.stage_id, mode=mode,
            selection_snapshot=selection, wire_dest=selection.wire_dest,
        )
        session.hero_ids = tuple(row["hero_id"] for row in common["hero_list"])
        rows = [
            (54031, "p54_pb.sc_54031", {"result": 0}),
            (54003, "p54_pb.sc_54003", player),
            (54007, "p54_pb.sc_54007", {"battle_start": {
                "result": 0, "battle_id": session.battle_id,
                "battle_server_ip": "127.0.0.1",
                "battle_server_port": str(plan._battle_udp_port),
            }}),
        ]
        transaction = None
        if mode == 'mythic_normal':
            transaction = {'kind':'weekly_normal_begin', 'target_id':selection.stage_id,
                'items':[], 'timestamp':now, 'request':{'difficulty':selection.advance_id,
                'period_id':selection.period_id, 'generation':selection.generation - 1,
                'battle_id':session.battle_id, 'hero_ids':list(selection.hero_ids)}}
            rules.validate_intent(transaction)
        elif mode == 'dream_normal':
            transaction = rules.make_dream_normal_transaction('begin', selection.stage_id, normal, now,
                battle_id=session.battle_id, hero_ids=list(selection.hero_ids))
            candidate = deepcopy(settings); candidate['role_transactions'].append(transaction)
            _state(plan, candidate, now)
        return _battle_batch(connection, frame, rows, period=period, transaction=transaction,
                             revision=settings['revision'] if transaction is not None else None)
    except (ValueError, KeyError, TypeError, CodecError, InitializationError):
        if session is not None:
            sessions.cancel(session)
        command = {54030: 54031, 54032: 54033}[frame.command]
        message = f"p54_pb.sc_{command}"
        return connection._encode_owned_rpc_reply(
            frame, command, message, "weekly_battle_entry_rejected",
            response_values={"result": 2},
        )


def settle(connection, frame, session, sessions):
    from v5_server.business.h07_account_snapshot import InitializationError
    from v5_server.business.h07_settings_store import SettingsStoreError

    try:
        if session.settled:
            cached = [deepcopy(row) for row in session.response if row[0] not in (28001, 28007, 44019)]
            selected = session.selection_snapshot
            if session.mode == 'dream_normal':
                _state(connection._plan, connection._plan._settings_store.snapshot(), connection._plan._now())
                checkpoint = connection._plan._sqlite_runtime.role_checkpoint._entry
                projector = checkpoint[3]['gear_projectors'].get(rules.PROVIDER_COMMAND) if checkpoint else None
                current = getattr(projector, '_dream_normal_state', None)
                if type(current) is not dict or current['generation'] != selected.generation + 1:
                    cached = [row for row in cached if row[0] == 54033]
            if (isinstance(selected,rules.WeeklyBattleSelection) and selected.period_id is not None
                    and rules.period_bounds('mythic' if session.mode in ('black_zone','mythic_normal') else 'dream',
                                            connection._plan._now())[0] != selected.period_id):
                cached = [row for row in cached if row[0] == 54033]
            return _battle_batch(
                connection, frame, [row for row in cached if row[0] != 14503],
                provider_push_commands=(
                    frozenset({44023}) if session.mode == "black_zone"
                    and session.report.outcome == 1 else
                    frozenset({45101}) if session.mode == "dream_reconstruction"
                    and session.report.outcome == 1 else
                    frozenset({44009}) if session.mode == 'mythic_normal' else
                    frozenset({45001}) if session.mode == 'dream_normal' else frozenset()
                ),
            )
        if (session.mode not in _WEEKLY_MODES or type(session.report) is not PrologueReport
                or type(session.selection_snapshot) is not rules.WeeklyBattleSelection):
            raise BattleSessionError("weekly-battle-result-not-ready")
        selection = session.selection_snapshot
        period = None
        if selection.period_id is not None:
            family = 'mythic' if session.mode in ('black_zone','mythic_normal') else 'dream'
            period = (family,selection.period_id)
            if rules.period_bounds(family,connection._plan._now())[0] != selection.period_id:
                raise BattleSessionError('weekly-battle-period-stale')
            if session.mode in ('mythic_normal', 'dream_normal'):
                projector = connection._plan._sqlite_runtime.role_state['gear_projectors'].get(rules.PROVIDER_COMMAND)
                field = '_normal_state' if session.mode == 'mythic_normal' else '_dream_normal_state'
                generation = (getattr(projector, field, None) or {}).get('generation') if projector is not None else None
            else:
                generation = _attempt_generation(connection._plan, family)
            if (selection.generation is None
                    or selection.generation != generation
                    or selection.hero_ids != tuple(session.hero_ids)):
                raise BattleSessionError('weekly-battle-attempt-stale')
        elif getattr(connection._plan,'_sqlite_runtime',None) is not None:
            raise BattleSessionError('weekly-battle-period-missing')
        if selection.mode == "black_zone":
            current_settings = connection._plan._settings_store.snapshot()
            current_values, _overlays, _balances, _sources = _state(
                connection._plan, current_settings, connection._plan._now(),
            )
            expected = rules.black_zone_battle_selection(current_values, selection.wire_dest)
            if period is not None:
                expected = replace(expected,period_id=period[1], generation=selection.generation,
                                   hero_ids=selection.hero_ids)
            if expected != selection:
                raise BattleSessionError("weekly-black-zone-selection-stale")
            expected_stage, expected_wire_dest = expected.stage_id, expected.wire_dest
        elif selection.mode == 'dream_normal':
            from v5_server.business import h09_dream_normal_rules as dream_normal
            current_settings = connection._plan._settings_store.snapshot()
            _state(connection._plan, current_settings, connection._plan._now())
            checkpoint = connection._plan._sqlite_runtime.role_checkpoint._entry
            projector = checkpoint[3]['gear_projectors'].get(rules.PROVIDER_COMMAND) if checkpoint else None
            normal = dream_normal.validate(getattr(projector, '_dream_normal_state', None))
            if (normal['area_id'] != selection.advance_id or normal['generation'] != selection.generation
                    or selection.boss_id not in normal['rosters'][str(normal['area_id'])]
                    or selection.stage_id not in rules.dream_normal_data.GROUPS[selection.boss_id]['stages']):
                raise BattleSessionError('weekly-dream-normal-selection-stale')
            expected_stage = expected_wire_dest = selection.stage_id
        elif selection.mode == 'mythic_normal':
            difficulty, partition, _main = rules.normal_rules.partition(selection.stage_id)
            current = connection._plan._sqlite_runtime.role_state['gear_projectors'].get(rules.PROVIDER_COMMAND)
            normal = getattr(current, '_normal_state', None)
            if (type(normal) is not dict or normal['difficulty'] != difficulty
                    or selection.advance_id != difficulty or selection.boss_id != partition):
                raise BattleSessionError('weekly-normal-selection-stale')
            expected_stage = expected_wire_dest = selection.stage_id
        else:
            expected_stage = rules.ALL_BOSS_RULES.get(selection.boss_id, {}).get("stage_id")
            expected_wire_dest = expected_stage
        if (selection.mode != session.mode or expected_stage != session.stage_id
                or expected_wire_dest != session.wire_dest):
            raise BattleSessionError("weekly-battle-selection-session-mismatch")
        report = session.report
        if report.outcome not in (1, 3):
            raise BattleSessionError("weekly-battle-result-invalid")
        plan = connection._plan
        now = plan._now()
        result = {
            "battle_id": session.battle_id,
            "result": report.outcome,
            "dest": session.wire_dest if session.wire_dest is not None else session.stage_id,
            "timestamp": now,
            "clear_times": int(report.outcome == 1),
            "target_times": 1,
            "use_seconds": report.elapsed_ms // 1000 if report.outcome == 1 else 0,
            "star_list": [],
            "all_drop_list": [{"battle_times": 1, "gain_list": [], "extra_list": []}],
            "hero_id_list": list(session.hero_ids),
        }
        if session.mode == 'mythic_normal':
            _achieved, result['star_list'] = rules.normal_rules.evaluate(selection.stage_id, report)
        elif session.mode == 'dream_normal':
            _achieved, result['star_list'] = dream_normal.evaluate(selection.stage_id,
                report.outcome, report.elapsed_ms, report.dead_count)
        rows = []
        transaction = None
        revision = None
        provider_push_commands = frozenset()
        if (report.outcome == 1 and session.mode in _WEEKLY_MODES) or session.mode in ('mythic_normal', 'dream_normal'):
            settings = plan._settings_store.snapshot()
            if session.mode == "black_zone":
                use_seconds = report.elapsed_ms // 1000
                transaction = rules.make_black_zone_complete_transaction(
                    selection, report.outcome, use_seconds, now,
                )
            elif session.mode == 'dream_normal':
                transaction = rules.make_dream_normal_transaction('complete', selection.stage_id, normal, now,
                    battle_id=session.battle_id, hero_ids=list(selection.hero_ids), outcome=report.outcome,
                    elapsed_ms=report.elapsed_ms, dead_count=report.dead_count)
            elif session.mode == 'mythic_normal':
                transaction = {'kind':'weekly_normal_complete', 'target_id':selection.stage_id,
                    'items':[], 'timestamp':now, 'request':{'difficulty':selection.advance_id,
                    'period_id':selection.period_id, 'generation':selection.generation,
                    'battle_id':session.battle_id, 'outcome':report.outcome, 'elapsed_ms':report.elapsed_ms,
                    'stat_ids':list(report.stat_ids), 'stat_values':list(report.stat_values),
                    'hero_ids':list(selection.hero_ids)}}
                rules.validate_intent(transaction)
            else:
                transaction = rules.make_boss_complete_transaction(selection, report.outcome, now)
            if transaction is None:
                raise BattleSessionError("weekly-complete-intent-invalid")
            from .h08_oath_story_read_rules import SUPPORTED_HERO_IDS
            runtime = getattr(plan, '_sqlite_runtime', None)
            observe_team = (runtime is not None and report.outcome == 1
                            and bool(SUPPORTED_HERO_IDS.intersection(session.hero_ids)))
            if observe_team:
                transaction['request']['oath_hero_ids'] = list(session.hero_ids)
                rules.validate_intent(transaction)
            candidate = deepcopy(settings)
            candidate["role_transactions"].append(transaction)
            _values, overlays, _balances, _sources = _state(plan, candidate, now, include_oath=observe_team)
            if session.mode == "black_zone":
                provider = overlays.get(44023)
                if type(provider) is not dict:
                    raise BattleSessionError("weekly-black-zone-provider-unavailable")
                rows.append((44023, "p44_pb.sc_44023",
                             rules.black_zone_notification_provider(provider)))
                provider_push_commands = frozenset({44023})
            elif session.mode == 'dream_normal':
                provider = overlays.get(45001)
                if type(provider) is not dict:
                    raise BattleSessionError('weekly-dream-normal-provider-unavailable')
                rows.append((45001, 'p45_pb.sc_45001', provider))
                provider_push_commands = frozenset({45001})
            elif session.mode == 'mythic_normal':
                provider = overlays.get(44009)
                if type(provider) is not dict:
                    raise BattleSessionError('weekly-normal-provider-unavailable')
                rows.append((44009, 'p44_pb.sc_44009', provider))
                provider_push_commands = frozenset({44009})
                status = overlays.get(44019)
                if type(status) is dict and status['open_difficulty_list'] != normal['allowed']:
                    rows.append((44019, 'p44_pb.sc_44019', status))
                    provider_push_commands |= {44019}
            else:
                provider = overlays.get(45101)
                if type(provider) is not dict:
                    raise BattleSessionError("weekly-boss-provider-unavailable")
                rows.append((45101, "p45_pb.sc_45101", provider))
                provider_push_commands = frozenset({45101})
            if observe_team and 14503 in overlays:
                from .h07_gear_rpc import _seed_values
                saved = runtime.role_state['gear_projectors'].get(14503)
                previous = saved._provider if saved is not None else _seed_values(plan).get(14503)
                if overlays[14503] != previous:
                    rows.append((14503, 'p14_pb.sc_14503', overlays[14503]))
                    provider_push_commands |= {14503}
            from .h09_newbie_v3_adapter import available
            if available(plan):
                from .h07_gear_rpc import _seed_values
                from .h07_task_rewards import task_progress_notifications
                notice = task_progress_notifications(_seed_values(plan), settings, candidate, now,
                                                     checkpoint=plan._sqlite_runtime.task_checkpoint)
                if notice is not None:
                    rows.append(notice)
                    provider_push_commands |= {notice[0]}
            revision = settings["revision"]
        rows.append((54033, "p54_pb.sc_54033", {"result": 0, "battle_result": result}))
        frames = _battle_batch(
            connection, frame, rows, transaction=transaction, revision=revision,
            provider_push_commands=provider_push_commands,period=period,
        )
        sessions.mark_settled(session, tuple(deepcopy(rows)))
        return frames
    except (ValueError, KeyError, TypeError, CodecError, InitializationError,
            SettingsStoreError):
        return connection._encode_owned_rpc_reply(
            frame, 54033, "p54_pb.sc_54033", "weekly_battle_settlement_rejected",
            response_values={"result": 2},
        )


__all__ = ["RPC_COMMANDS", "enter", "handle_weekly_mode_rpc", "initialization_notifications", "settle"]
