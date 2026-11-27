"""Modern newbie claims through the existing role writer and bounded receipts."""
from copy import deepcopy

from . import h09_newbie_v3 as engine
from . import h09_newbie_v3_data as data
from . import h09_newbie_v3_tasks as tasks

_RPC = {59012: ('claim_sign', set()), 59004: ('claim_level', {'level'}),
        59014: ('claim_progress', {'id'})}
_NOTES = {14007: 'p14_pb.sc_14007', 17023: 'p17_pb.sc_17023', 32009: 'p32_pb.sc_32009'}


def _receipt_results(family, ident):
    if family == 'newbie_v3_level':
        return [data.get_level_reward(ident)]
    if family == 'newbie_v3_point':
        return [data.get_progress_reward(ident)]
    raw = data.get_sign_reward(ident)
    result = [raw]
    if len(raw) == 1 and raw[0]['id'] in data.SIGN_HERO_ITEM_IDS:
        from .h07_hero_fragment_exchange import HERO_FRAGMENT_RULES
        result.append([{'id': HERO_FRAGMENT_RULES[raw[0]['id']][2], 'num': 18}])
    return result


def task_rows(owner):
    """Finite point lookups, never iteration of a lifetime task index."""
    if owner is None:
        return []
    return [deepcopy(owner.tasks[ident]) for ident in sorted(tasks.ALL_IDS) if ident in owner.tasks]


def available(plan):
    if getattr(plan, '_sqlite_runtime', None) is None:
        return False
    provider = next((row['values'] for row in plan._seed['records'] if row['command'] == 59011), None)
    return type(provider) is dict and type(provider.get('version_id')) is int and provider['version_id'] == 3


def context_for_owner(runtime, owner, *, activation_stage=0, receipts=True):
    from .h09_sqlite_store import receipts_for_ids
    if type(receipts) is not bool or type(activation_stage) is not int or activation_stage not in (0, 1030007):
        raise ValueError('newbie-v3-invalid-context-request')
    rows = task_rows(owner)
    level = getattr(owner, 'user_level', None)
    if type(level) is not int or level <= 0:
        level = next((row['values'].get('user_level') for row in runtime.plan._seed['records']
                      if row['command'] == 12009), None)
    if type(level) is not int or not 1 <= level <= 0xffffffff:
        raise ValueError('newbie-v3-user-level-unavailable')
    indexed = {}
    for family, prefix, ids in (
            ('newbie_v3_sign', 'newbie-v3-sign-v1', data.SIGN_SLOT_NUMBERS),
            ('newbie_v3_level', 'newbie-v3-level-v1', data.LEVEL_TIERS),
            ('newbie_v3_point', 'newbie-v3-point-v1', data.PROGRESS_TIER_IDS)):
        found = []
        if receipts:
            for ident, receipt in receipts_for_ids(runtime.store, prefix, ids).items():
                result = receipt.get('result')
                if (receipt.get('family') != family or type(result) is not dict
                        or set(result) != {'items'} or type(result['items']) is not list
                        or not result['items']):
                    raise ValueError('newbie-v3-permanent-receipt-invalid')
                for item in result['items']:
                    if (type(item) is not dict or set(item) != {'id', 'num'}
                            or type(item['id']) is not int or not 1 <= item['id'] <= 0xffffffff
                            or type(item['num']) is not int or not 1 <= item['num'] <= 0xffffffff):
                        raise ValueError('newbie-v3-permanent-receipt-invalid')
                if result['items'] not in _receipt_results(family, ident):
                    raise ValueError('newbie-v3-permanent-receipt-rewards-invalid')
                found.append(ident)
        indexed[family] = found
    return {'version': 1, 'save_id': runtime.store.save_id,
            'receipt_signs': indexed['newbie_v3_sign'], 'receipt_levels': indexed['newbie_v3_level'],
            'receipt_points': indexed['newbie_v3_point'],
            'main_claimed_ids': tasks.current_claimed_ids(rows, main_only=True),
            'curriculum_claimed_ids': tasks.current_claimed_ids(rows),
            'offer_claimed_ids': sorted(row['id'] for row in rows
                                       if row['id'] in data.OFFER_TASK_IDS and row['complete_flag'] == 1),
            'user_level': level, 'activation_stage': activation_stage}


def context(plan):
    runtime = getattr(plan, '_sqlite_runtime', None)
    if runtime is None:
        raise ValueError('newbie-v3-sql-required')
    return context_for_owner(runtime, runtime.role_state.get('task_projector'))


def current(plan, values):
    from . import h09_newbie_v3_projector as mode
    found = plan._sqlite_runtime.role_state.get('gear_projectors', {}).get(mode.REPLAY_KEY)
    if found is None:
        return mode.Projector(values)
    if type(found) is not mode.Projector:
        raise ValueError('newbie-v3-projector-invalid')
    return deepcopy(found)


def activate_after_clear(transaction, own, values, balances, sources, projectors, owner):
    """Fold an accepted normal-prologue clear into the same original CAS.

    Call only after the original chapter reducer has accepted the transaction.
    The task shadow recomputes this reward-free activation independently from
    its matching accepted chapter preview; no future receipt index is needed.
    """
    if (transaction.get('kind') != 'chapter_mainline_clear'
            or transaction.get('target_id') != data.UNLOCK_STAGE_ID
            or values.get(-72) != {'version': 1, 'fresh': True}):
        return False
    from . import h09_newbie_v3_projector as mode
    old = projectors.get(mode.REPLAY_KEY)
    if old is not None:
        if type(old) is not mode.Projector:
            raise ValueError('newbie-v3-projector-invalid')
        old.validate_current()
        if old._state is not None and old._state['trigger_time']:
            return False
    identity = values.get(-74)
    if type(identity) is not dict or set(identity) != {'save_id'} or owner is None:
        raise ValueError('newbie-v3-clear-identity-missing')
    rows = task_rows(owner)
    context = {'version': 1, 'save_id': identity['save_id'],
        'receipt_signs': [], 'receipt_levels': [], 'receipt_points': [],
        'main_claimed_ids': tasks.current_claimed_ids(rows, main_only=True),
        'curriculum_claimed_ids': tasks.current_claimed_ids(rows),
        'offer_claimed_ids': sorted(row['id'] for row in rows
            if row['id'] in data.OFFER_TASK_IDS and row['complete_flag'] == 1),
        'user_level': owner.user_level, 'activation_stage': data.UNLOCK_STAGE_ID}
    projected_values = dict(values)
    projected_values[-73] = context
    projected = mode.Projector(values) if old is None else deepcopy(old)
    tx = mode.make_intent(projected, 'activate', {'stage_id': data.UNLOCK_STAGE_ID},
        transaction['timestamp'], own, projected_values, balances, sources)
    if projected.apply(tx, own, projected_values, balances, sources):
        raise ValueError('newbie-v3-activation-unexpected-reward')
    projectors[mode.REPLAY_KEY] = projected
    owner.adopt_modern_newbie(projected, own, transaction['timestamp'], context['user_level'])
    return True


def observe(plan, settings, now):
    from .h07_gear_rpc import preview_values_with_balances
    values = plan._role_replay_values(settings, now)
    values[-73] = context(plan)
    _, _, initial, initial_sources = plan._daily_sign_snapshot(now, settings, include_role_transactions=False)
    overlays = {}
    own, balances, sources, _ = plan._role_projection(
        now, settings, initial, initial_sources, provider_overlays=overlays,
        provider_commands={59011, 12009, 15009, 17009, 17007, 32009, 46011})
    values.update(overlays)
    values = preview_values_with_balances(values, balances, sources)
    values[14009] = own
    values[12009] = dict(values[12009], user_level=values[-73]['user_level'])
    projected = current(plan, values)
    return {'settings': settings, 'now': now, 'projector': projected,
            'state': projected.current(values, balances, sources, now),
            'values': values, 'own': own, 'balances': balances, 'sources': sources,
            'initial': initial, 'initial_sources': initial_sources}


def preview(plan, settings, now, action, body, *, observation=None):
    from . import h09_newbie_v3_projector as mode
    from .h07_role_transactions import inventory_notification
    from .h07_task_rewards import task_progress_notifications
    observed = observe(plan, settings, now) if observation is None else observation
    if observed['settings'] is not settings or observed['now'] != now:
        raise ValueError('newbie-v3-observation-invalid')
    tx = mode.make_intent(observed['projector'], action, body, now, observed['own'],
                         observed['values'], observed['balances'], observed['sources'])
    candidate = deepcopy(settings)
    candidate['role_transactions'].append(tx)
    overlays, private = {}, {mode.REPLAY_KEY: None}
    own, balances, sources, _ = plan._role_projection(
        now, candidate, observed['initial'], observed['initial_sources'],
        provider_overlays=overlays, provider_commands={59011, 32009, 46011}, private_projectors=private)
    dto = private[mode.REPLAY_KEY]
    if (type(dto) is not dict or set(dto) != {'effects', 'changed', 'state'}
            or dto['changed'] is not True or type(dto['effects']) is not dict
            or dto['effects'].get('items') != tx['items']):
        raise ValueError('newbie-v3-private-response-invalid')
    changed = {ident for ident in set(balances) | set(observed['balances'])
               if balances.get(ident, 0) != observed['balances'].get(ident, 0)}
    notes = [inventory_notification(changed, balances, sources, observed['values'])] if changed else []
    for note in dto['effects']['notifications']:
        if (type(note) is not tuple or len(note) != 3 or note[0] not in _NOTES
                or note[1] != _NOTES[note[0]] or type(note[2]) is not dict):
            raise ValueError('newbie-v3-notification-invalid')
        notes.append(deepcopy(note))
    progress = task_progress_notifications(observed['values'], settings, candidate, now,
                                          checkpoint=plan._sqlite_runtime.task_checkpoint)
    if progress is not None:
        notes.append(progress)
    # Bind uses an immediate success callback that increments local counters.
    # The caller inserts its ACK before this final authoritative full push.
    provider = dict(observed['values'].get(59011, {}))
    provider.update(engine.render(dto['state'], now))
    notes.append((59011, 'p59_pb.sc_59011', provider))
    return tx, dto, notes


def initialization_provider(plan, values, now):
    """Current day-phase rendering is read-only, with no grant or time rewrite."""
    from . import h09_newbie_v3_projector as mode
    if not available(plan):
        return None
    projected = plan._sqlite_runtime.role_state.get('gear_projectors', {}).get(mode.REPLAY_KEY)
    if projected is None or projected._state is None:
        return deepcopy(values.get(59011))
    projected.validate_current()
    result = dict(values.get(59011, {}))
    view_now = max(now, projected._state['last_time'], plan._sqlite_runtime.projection_time(now))
    result.update(engine.render(projected._state, view_now))
    return result


def transition_notifications(before_values, after_values):
    """Emit only the accepted current provider, before the battle callback.

    A normal prologue activates inside the original clear CAS. The client must
    receive that accepted state immediately; re-reading the still-old runtime
    here would hide the entry until a later login.
    """
    before, after = before_values.get(59011), after_values.get(59011)
    if (type(after) is dict and type(after.get('version_id')) is int
            and after['version_id'] == 3 and before != after):
        return [(59011, 'p59_pb.sc_59011', deepcopy(after))]
    return []


def complete_claim_setting(plan, setting, notifications):
    """Append reward-free offline graduation to the actual last-claim CAS.

    Only bounded pending intents and the 330 catalog task lookups are read.
    Qualification comes from the accepted candidate Role task owner; readiness
    and the six excluded social flags are never converted into task claims.
    """
    if not available(plan) or setting is None or setting[0] not in ('role_transaction', 'role_transactions'):
        return setting, notifications, False
    payload, revision = setting[1]
    transactions = [payload] if setting[0] == 'role_transaction' else list(payload)
    relevant = [tx for tx in transactions if tx.get('kind') == 'newbie_v3' or
                (tx.get('kind') in ('task_reward', 'task_instance_reward', 'task_provider_reward')
                 and tx.get('target_id') in tasks.ALL_IDS)]
    if not relevant:
        return setting, notifications, False
    # Preserve the original bounded batch. An exceptional full batch can
    # finish on the next authenticated adoption without rejecting its claim.
    if len(transactions) >= 128:
        return setting, notifications, False
    from . import h09_newbie_v3_completion as completion
    from . import h09_newbie_v3_projector as mode
    runtime = plan._sqlite_runtime
    previous = runtime.role_state.get('gear_projectors', {}).get(mode.REPLAY_KEY)
    state = getattr(previous, '_state', None)
    if state is None:
        return setting, notifications, False
    # Until the final claim milestones are possible, avoid another preview.
    actions = {tx.get('request', {}).get('action') for tx in relevant
               if tx.get('kind') == 'newbie_v3'}
    for field, total, action in (('sign_times', data.SIGN_COUNT, 'claim_sign'),
            ('claimed_levels', len(data.LEVEL_TIERS), 'claim_level'),
            ('claimed_points', len(data.PROGRESS_TIER_IDS), 'claim_progress')):
        value = state[field]
        count = value if type(value) is int else len(value) if type(value) is list else -1
        if count != total and action not in actions:
            return setting, notifications, False
    now = max(tx['timestamp'] for tx in transactions)
    if not engine.is_active(state, now):
        return setting, notifications, False
    settings = plan._settings_store.snapshot()
    if revision != settings['revision']:
        raise ValueError('newbie-v3-completion-revision-mismatch')
    candidate = deepcopy(settings)
    candidate['role_transactions'].extend(deepcopy(transactions))
    _, _, initial, initial_sources = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False)
    overlays = {}
    own, balances, sources, _ = plan._role_projection(
        now, candidate, initial, initial_sources,
        provider_overlays=overlays, provider_commands={59011})
    role = runtime.role_checkpoint._entry[3]
    projected = role['gear_projectors'].get(mode.REPLAY_KEY)
    owner = role.get('task_projector')
    if type(projected) is not mode.Projector or owner is None:
        raise ValueError('newbie-v3-completion-owner-missing')
    rows = task_rows(owner)
    claimed = tasks.current_claimed_ids(rows)
    offers = sorted(row['id'] for row in rows
                    if row['id'] in data.OFFER_TASK_IDS and row['complete_flag'] == 1)
    if offers != list(data.OFFER_TASK_IDS):
        return setting, notifications, False
    after, effect = completion.graduate(projected._state, claimed, now)
    if not effect['changed']:
        return setting, notifications, False
    values = plan._role_replay_values(candidate, now)
    values.update(overlays)
    values[14009] = own
    values[-73] = context_for_owner(runtime, owner)
    transaction = mode.make_intent(projected, 'graduate', {}, now,
                                   own, values, balances, sources)
    final = deepcopy(projected)
    if final.apply(transaction, deepcopy(own), values, dict(balances), dict(sources)):
        raise ValueError('newbie-v3-completion-unexpected-reward')
    if final._state != after:
        raise ValueError('newbie-v3-completion-state-mismatch')
    provider = deepcopy(overlays.get(59011, {}))
    provider.update(engine.render(final._state, now))
    notes = [note for note in notifications if note[0] != 59011]
    notes.append((59011, 'p59_pb.sc_59011', provider))
    return ('role_transactions', ([*transactions, transaction], revision)), notes, True


def complete_authenticated_role(runtime, role, task, now):
    """Close an already qualified import during authenticated adoption only.

    The caller owns the authenticated login CAS and its confirmed effect.
    There is no economic grant or new receipt, and no future receipt lookup is
    needed to reconstruct this reward-free state change.
    """
    from . import h09_newbie_v3_completion as completion
    from . import h09_newbie_v3_projector as mode
    projected = role['gear_projectors'].get(mode.REPLAY_KEY)
    owner = role.get('task_projector')
    if type(projected) is not mode.Projector or projected._state is None or owner is None:
        return False
    if now < projected._state['last_time'] or not engine.is_active(projected._state, now):
        return False
    rows = task_rows(owner)
    if sorted(row['id'] for row in rows if row['id'] in data.OFFER_TASK_IDS
              and row['complete_flag'] == 1) != list(data.OFFER_TASK_IDS):
        return False
    _, effect = completion.graduate(projected._state, tasks.current_claimed_ids(rows), now)
    if not effect['changed']:
        return False
    values = {row['command']: row['values'] for row in runtime.plan._seed['records']}
    values[-72] = {'version': 1, 'fresh': projected._fresh}
    values[-73] = context_for_owner(runtime, owner, receipts=False)
    values[59011] = deepcopy(projected._provider)
    final = deepcopy(projected)
    tx = mode.make_intent(final, 'graduate', {}, now, role['own'], values,
                          role['balances'], role['sources'])
    if final.apply(tx, role['own'], values, role['balances'], role['sources']):
        raise ValueError('newbie-v3-completion-unexpected-reward')
    role['gear_projectors'][mode.REPLAY_KEY] = final
    for task_owner in (owner, task.get('projector')):
        if task_owner is not None:
            task_owner.adopt_modern_newbie(final, role['own'], now, owner.user_level)
    return True


def user_action_reply(connection, frame, hero_id, code):
    """Optional task observation for a proven native recommendation/voice click."""
    from . import h09_newbie_v3_events as events
    if not available(connection._plan) or frame.command not in events.USER_ACTION_COMMANDS:
        return None
    plan, now = connection._plan, connection._plan._now()
    owner = plan._sqlite_runtime.role_state.get('task_projector')
    state = None if owner is None else owner.modern_newbie_state(now)
    if state is None or not engine.is_active(state, now) or now < state['last_time']:
        return None
    tx = {'kind': events.USER_ACTION_KIND, 'target_id': 3, 'items': [],
          'timestamp': now, 'request': {'command': frame.command, 'hero_id': hero_id}}
    increments = events.user_action_increments(tx, plan._sqlite_runtime.role_state['own'])
    if not any(ident in owner.tasks and owner.tasks[ident]['complete_flag'] == 0
               and owner.tasks[ident]['progress'] < tasks.TASK_RULES[ident][1]
               for ident in increments):
        return None
    settings = plan._settings_store.snapshot()
    candidate = deepcopy(settings)
    candidate['role_transactions'].append(tx)
    _, _, initial, sources = plan._daily_sign_snapshot(now, settings, include_role_transactions=False)
    plan._role_projection(now, candidate, initial, sources)
    from .h07_gear_rpc import _seed_values
    from .h07_task_rewards import task_progress_notifications
    notification = task_progress_notifications(_seed_values(plan), settings, candidate,
        now, checkpoint=plan._sqlite_runtime.task_checkpoint)
    if notification is None:
        raise ValueError('newbie-user-action-progress-missing')
    return connection._encode_owned_rpc_reply(frame, frame.command + 1,
        f'p32_pb.sc_{frame.command + 1}', code, response_values={'result': 0},
        setting=('role_transaction', (tx, settings['revision'])), notifications=[notification])


def handle_rpc(connection, frame):
    if frame.command not in _RPC or not available(connection._plan):
        return None
    action, fields = _RPC[frame.command]
    request = connection._decode_owned_rpc(frame, f'p59_pb.cs_{frame.command}',
                                           'newbie-v3-request-invalid', fields)
    from .h07_initialization import InitializationError
    from .h07_gear_rpc import next_instance_ids
    plan = connection._plan
    now = None
    try:
        now, settings = plan._now(), plan._settings_store.snapshot()
        body = dict(request)
        if action == 'claim_level':
            body['servant_uids'] = next_instance_ids(plan, settings, 1, 'servant') if request['level'] == 60 else []
        tx, dto, notes = preview(plan, settings, now, action, body)
    except (ValueError, InitializationError) as error:
        reason = str(error.code) if isinstance(error, InitializationError) else str(error)
        if isinstance(error, InitializationError) and not reason.startswith('newbie-'):
            raise
        notes = []
        if now is not None:
            # A lost success ACK can leave the client's local ordinal stale.
            # Reject the duplicate and resync current rights without a write.
            try:
                provider = initialization_provider(plan, plan._role_replay_values(
                    plan._settings_store.snapshot(), now), now)
                if provider is not None:
                    notes.append((59011, 'p59_pb.sc_59011', provider))
            except ValueError:
                pass
        return connection._encode_owned_rpc_reply(frame, frame.command + 1,
            f'p59_pb.sc_{frame.command + 1}', 'newbie-v3-rejected',
            response_values={'result': 2, 'reward_list': []},
            notifications=notes, response_position=0)
    return connection._encode_owned_rpc_reply(frame, frame.command + 1,
        f'p59_pb.sc_{frame.command + 1}', 'newbie-v3-claimed',
        setting=('role_transaction', (tx, settings['revision'])), notifications=notes,
        response_position=len(notes) - 1,
        response_values={'result': 0, 'reward_list': deepcopy(dto['effects']['items'])})
