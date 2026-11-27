"""Tower through the existing bounded Role writer and instance allocator."""
from copy import deepcopy

from . import h09_tower as engine
from . import h09_tower_projector as mode
from . import h09_tower_grants as grants


def available(plan):
    return getattr(plan, '_sqlite_runtime', None) is not None


def current(plan, values):
    found = plan._sqlite_runtime.role_state.get('gear_projectors', {}).get(mode.REPLAY_KEY)
    if found is None:
        return mode.Projector(values)
    if type(found) is not mode.Projector:
        raise ValueError('tower-projector-invalid')
    found.validate_current()
    return deepcopy(found)


def context(plan, values, now, *, projector=None):
    if not available(plan) or type(now) is not int or not 1 <= now <= 0xffffffff:
        raise ValueError('tower-context-invalid')
    projected = current(plan, values) if projector is None else projector
    private = projected.private_state_dto()
    state = private['_state']
    initial = values.get(10503, {}).get('timestamp')
    initial = initial if type(initial) is int and 1 <= initial <= 0xffffffff else 0
    if state is not None:
        origin = state['origin']
        initial = projected.last_effects()['context']['initial_time']
    else:
        origin = 'captured' if private['_provider'] is not None else 'fresh' if private['_fresh'] else 'missing_legacy'
    user = values.get(12009, {}).get('user_level')
    if type(user) is not int or not 1 <= user <= 100:
        raise ValueError('tower-context-user-level-invalid')
    return {'version': 1, 'save_id': plan._sqlite_runtime.store.save_id,
            'initial_time': initial, 'origin': origin, 'user_level': user}


def observe(plan, settings, now, *, player=False):
    from .h07_gear_rpc import preview_values_with_balances
    if not available(plan):
        raise ValueError('tower-sql-required')
    values = plan._role_replay_values(settings, now)
    _, _, initial, initial_sources = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False)
    commands = {41001, 12009, 13009, 32009, 46011}
    if player:
        commands.update((14009, 50001, 73001))
    overlays = {}
    own, balances, sources, _ = plan._role_projection(now, settings, initial,
        initial_sources, provider_overlays=overlays, provider_commands=commands)
    values.update(overlays)
    values = preview_values_with_balances(values, balances, sources)
    values[14009] = own
    role = plan._sqlite_runtime.role_checkpoint._entry[3]
    owner = role.get('task_projector')
    if owner is not None and owner.user_level is not None:
        values[12009] = dict(values[12009], user_level=owner.user_level)
    found = role.get('gear_projectors', {}).get(mode.REPLAY_KEY)
    projected = deepcopy(found) if found is not None else current(plan, values)
    if type(projected) is not mode.Projector:
        raise ValueError('tower-projector-invalid')
    values[-76] = context(plan, values, now, projector=projected)
    state = projected.current(values, balances, sources, now)
    return {'settings': settings, 'now': now, 'projector': projected,
            'state': state, 'values': values, 'own': own, 'balances': balances,
            'sources': sources, 'initial': initial, 'initial_sources': initial_sources}


def preview(plan, settings, now, action, body, *, observation=None):
    from .h07_gear_rpc import next_instance_ids
    from .h07_role_transactions import inventory_notification
    from .h07_task_rewards import task_progress_notifications
    observed = observe(plan, settings, now) if observation is None else observation
    if observed['settings'] is not settings or observed['now'] != now:
        raise ValueError('tower-observation-invalid')
    # Validate the finite transition before planning any transient allocation.
    after, effect = engine.apply(observed['state'], action, body, now)
    allocation = {'equipment_uids': [], 'servant_uids': []}
    if effect['rewards']:
        stage = observed['state']['pending']['stage_id']
        counts = grants.instance_counts(stage)
        for namespace in ('equipment', 'servant'):
            if counts[namespace]:
                allocation[namespace + '_uids'] = next_instance_ids(
                    plan, settings, counts[namespace], 'equip' if namespace == 'equipment' else namespace)
    tx = mode.make_intent(observed['projector'], action, body, allocation, now,
        observed['own'], observed['values'], observed['balances'], observed['sources'])
    candidate = deepcopy(settings)
    candidate['role_transactions'].append(tx)
    own, balances, sources, _ = plan._role_projection(
        now, candidate, observed['initial'], observed['initial_sources'])
    projected = plan._sqlite_runtime.role_checkpoint._entry[3]['gear_projectors'][mode.REPLAY_KEY]
    projected.validate_current()
    dto = projected.private_response_dto()
    if not dto['changed'] or dto['state']['_state'] != after:
        raise ValueError('tower-private-response-invalid')
    if '_provider_updates' in vars(projected):
        raise ValueError('tower-unpublished-secondary-owner')
    changed = {ident for ident in set(balances) | set(observed['balances'])
               if balances.get(ident, 0) != observed['balances'].get(ident, 0)}
    notes = [inventory_notification(changed, balances, sources, observed['values'])] if changed else []
    schemas = {14007: 'p14_pb.sc_14007', 17023: 'p17_pb.sc_17023'}
    for note in dto['effects']['notifications']:
        if (type(note) not in (tuple, list) or len(note) != 3 or note[0] not in schemas
                or note[1] != schemas[note[0]] or type(note[2]) is not dict):
            raise ValueError('tower-notification-invalid')
        notes.append((note[0], note[1], deepcopy(note[2])))
    progress = task_progress_notifications(observed['values'], settings, candidate, now,
        checkpoint=plan._sqlite_runtime.task_checkpoint)
    if progress is not None:
        notes.append(progress)
    provider = dto['effects']['engine_effect'].get('provider41001')
    if provider is not None:
        notes.append((41001, 'p41_pb.sc_41001', deepcopy(provider)))
    return tx, dto, notes


def initialization_notifications(plan, settings, now):
    if not available(plan):
        return None
    now = plan._sqlite_runtime.projection_time(now)
    values = plan._role_replay_values(settings, now)
    projected = current(plan, values)
    rendered = {}
    projected.render_into(rendered)
    provider = rendered.get(41001)
    return [] if provider is None else [(41001, 'p41_pb.sc_41001', provider)]
