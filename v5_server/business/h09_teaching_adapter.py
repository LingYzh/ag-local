"""Teaching through the original shared progress owner and SQLite writer."""
from copy import deepcopy

from . import h08_hero_trial as mode
from . import h09_teaching_owner as owner
from . import h09_teaching_progress as progress


def available(plan):
    return getattr(plan, '_sqlite_runtime', None) is not None


def seed_overlays(values):
    """Expose proven fresh zero progress without changing factory artifacts."""
    if type(values) is not dict:
        raise ValueError('teaching-values-invalid')
    result = dict(values)
    if result.get(0) == {'fresh_policy_version': 10}:
        for command, provider in progress.fresh_providers().items():
            result.setdefault(command, provider)
    return result


def context(plan):
    if not available(plan):
        raise ValueError('teaching-sql-required')
    return {'version': 1, 'save_id': plan._sqlite_runtime.store.save_id}


def current(plan, values):
    projected = plan._sqlite_runtime.role_state.get('gear_projectors', {}).get(47003)
    if projected is None:
        projected = mode.Projector(values)
    elif type(projected) is not mode.Projector:
        raise ValueError('teaching-projector-invalid')
    projected = deepcopy(projected)
    owner.bootstrap(projected, values)
    return projected


def observe(plan, settings, now):
    from .h07_gear_rpc import preview_values_with_balances
    if not available(plan):
        raise ValueError('teaching-sql-required')
    values = seed_overlays(plan._role_replay_values(settings, now))
    _, _, initial, initial_sources = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False)
    overlays = {}
    own, balances, sources, _ = plan._role_projection(now, settings, initial,
        initial_sources, provider_overlays=overlays, provider_commands={12009, 47001, 47003})
    values.update(overlays)
    values = preview_values_with_balances(values, balances, sources)
    values[14009] = own
    role = plan._sqlite_runtime.role_checkpoint._entry[3]
    task = role.get('task_projector')
    if task is None or type(task.user_level) is not int:
        raise ValueError('teaching-user-level-unavailable')
    values[12009] = dict(values[12009], user_level=task.user_level)
    values[-77] = context(plan)
    found = role.get('gear_projectors', {}).get(47003)
    projected = current(plan, values) if found is None else deepcopy(found)
    owner.bootstrap(projected, values)
    return {'settings': settings, 'now': now, 'values': values, 'own': own,
        'balances': balances, 'sources': sources, 'projector': projected,
        'initial': initial, 'initial_sources': initial_sources}


def preview(plan, settings, now, stage_id, battle_id, *, observation=None):
    from .h07_role_transactions import inventory_notification
    from .h07_task_rewards import task_progress_notifications
    observed = observe(plan, settings, now) if observation is None else observation
    if observed['settings'] is not settings or observed['now'] != now:
        raise ValueError('teaching-observation-invalid')
    tx = owner.make_transaction(observed['projector'], stage_id, battle_id, now,
        observed['own'], observed['values'])
    candidate = deepcopy(settings)
    candidate['role_transactions'].append(tx)
    overlays = {}
    actual_own, balances, sources, _ = plan._role_projection(now, candidate,
        observed['initial'], observed['initial_sources'], provider_overlays=overlays,
        provider_commands={47001, 47003})
    projected = plan._sqlite_runtime.role_checkpoint._entry[3]['gear_projectors'][47003]
    if (actual_own != observed['own'] or owner._progress_sha256(
            owner._owner_pair(projected, observed['values'])) != tx['request']['after_sha256']):
        raise ValueError('teaching-projection-mismatch')
    changed = {ident for ident in (1, 2)
               if balances.get(ident, 0) != observed['balances'].get(ident, 0)}
    notes = [inventory_notification(changed, balances, sources, observed['values'])] if changed else []
    task_note = task_progress_notifications(observed['values'], settings, candidate, now,
        checkpoint=plan._sqlite_runtime.task_checkpoint)
    if task_note is not None:
        notes.append(task_note)
    command = 47001 if stage_id in progress.BASE_IDS else 47003
    provider = overlays.get(command)
    if type(provider) is not dict:
        raise ValueError('teaching-progress-provider-unavailable')
    notes.append((command, f'p47_pb.sc_{command}', deepcopy(provider)))
    return tx, notes


def initialization_notifications(plan, settings, now):
    if not available(plan):
        return None
    values = seed_overlays(plan._role_replay_values(settings,
        plan._sqlite_runtime.projection_time(now)))
    rendered = {}
    owner.render_into(current(plan, values), rendered)
    return [(command, f'p47_pb.sc_{command}', rendered[command])
            for command in (47001, 47003) if type(rendered.get(command)) is dict]
