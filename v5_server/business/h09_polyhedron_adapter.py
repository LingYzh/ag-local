"""p18/p66 candidate preparation; the existing connection owns frame/CAS commit.

The shared role coordinator owns schema, typed receipts, period maintenance
and battle dispatch. Never write a save from this module.
"""
from copy import deepcopy

from v5_server.business import h09_polyhedron as engine
from v5_server.business import h09_polyhedron_projector as mode
from v5_server.business import h09_polyhedron_rules as rules

_FIELDS = {
    18010: ({'hero_id_list', 'beacon_id_list', 'difficulty'}, {'hero_id_list', 'beacon_id_list'}),
    18012: ({'index'}, set()), 18014: ({'index'}, set()),
    18016: (set(), set()), 18018: (set(), set()),
    18020: ({'hero_id'}, set()), 18022: ({'index'}, set()),
    18024: (set(), set()), 18026: (set(), set()),
    18028: ({'fight_id_list'}, {'fight_id_list'}), 18030: (set(), set()),
    18032: ({'upgrade_id_list'}, {'upgrade_id_list'}), 18034: (set(), set()),
    66000: ({'type', 'level'}, set()), 66002: (set(), set()),
    66004: ({'hero_id', 'astrolabe_id_list'}, {'astrolabe_id_list'}),
    66034: ({'beacon_id'}, set()), 66036: ({'hero_id'}, set()),
    66038: ({'cooperate_unique_skill_id'}, set()),
}

_REJECTIONS = frozenset({
    'integer-invalid', 'time-backward', 'legacy-run-unknown', 'legacy-run-active',
    'legacy-claims-unknown', 'period-maintenance-required', 'run-exists',
    'leader-invalid', 'beacon-invalid', 'beacon-slots', 'difficulty-invalid',
    'difficulty-locked', 'run-inactive', 'pending-kind',
    'battle-pending', 'battle-identity', 'attempt-invalid', 'battle-hp-invalid',
    'battle-hp-team', 'battle-outcome', 'gate-invalid',
    'reward-index', 'recruit-invalid', 'coins-insufficient', 'shop-index', 'shop-unavailable',
    'shop-refresh-limit', 'shop-heal-unavailable', 'team-invalid', 'reset-invalid',
    'terminal-invalid', 'terminal-reset-required', 'terminal-level',
    'terminal-points', 'terminal-unreachable', 'terminal-reset-unavailable',
    'astrolabe-invalid', 'beacon-already-unlocked', 'beacon-condition',
    'beacon-condition-unknown', 'hero-unavailable', 'combo-invalid',
    'claim-type', 'claim-unavailable', 'reroll-unavailable', 'request-shape',
    'artifact-invalid', 'terminal-interaction-invalid', 'hero-list-invalid',
})


def available(plan):
    from v5_server.business.h07_account_snapshot import FRESH_POLICY_V10, configured_fresh_policy
    seed = plan._seed
    runtime = getattr(plan, '_sqlite_runtime', None)
    return (runtime is not None and
        (configured_fresh_policy(seed) is FRESH_POLICY_V10
         or any(row['command'] == 18001 for row in seed['records'])
         or mode.REPLAY_KEY in runtime.role_state.get('gear_projectors', {})))


def activity_overlay(provider):
    if type(provider) is not dict or type(provider.get('activity_list')) is not list:
        raise ValueError('polyhedron-activity-provider-invalid')
    result = deepcopy(provider)
    rows = result['activity_list']
    seen = set()
    position = None
    for index, row in enumerate(rows):
        ident = row.get('activity_id') if type(row) is dict else None
        if type(ident) is not int or ident <= 0 or ident in seen:
            raise ValueError('polyhedron-activity-row-invalid')
        seen.add(ident)
        if ident == rules.DEFAULT_ACTIVITY_ID:
            position = index
    if position is None:
        rows.append(deepcopy(rules.ACTIVITY_ROW))
    else:
        rows[position].update(deepcopy(rules.ACTIVITY_ROW))
    return result


def initialization_notifications(plan, settings, now):
    if not available(plan):
        return None
    observed = observe(plan, settings, now)
    projector = observed['projector']
    if projector._state is None and type(projector._provider) is dict:
        return [[18001, 'p18_pb.sc_18001', deepcopy(projector._provider)]]
    return engine.initialization_notifications(observed['state'])


def rejected(error):
    code = str(getattr(error, 'code', error))
    return code.startswith('polyhedron-') and code[len('polyhedron-'):] in _REJECTIONS


def context(plan):
    runtime = getattr(plan, '_sqlite_runtime', None)
    if runtime is None:
        raise ValueError('polyhedron-sql-required')
    return {'version': 1, 'save_id': engine._save_id(runtime.store.save_id)}


def current(plan, values):
    context(plan)
    found = plan._sqlite_runtime.role_state.get('gear_projectors', {}).get(mode.REPLAY_KEY)
    if found is None:
        return mode.Projector(values)
    if type(found) is not mode.Projector:
        raise ValueError('polyhedron-projector-invalid')
    return deepcopy(found)


def observe(plan, settings, now):
    from v5_server.business.h07_gear_rpc import _seed_values
    values = dict(_seed_values(plan))
    values[-18] = context(plan)
    _, _, initial, sources = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False)
    overlays = {}
    before_private = {mode.REPLAY_KEY: None}
    own, before, before_sources, _ = plan._role_projection(
        now, settings, initial, sources, provider_overlays=overlays,
        provider_commands={18001, 15009, 17009, 28001, 12009, 50001, 73001},
        private_projectors=before_private)
    values.update(overlays)
    projected = current(plan, values)
    before_dto = before_private[mode.REPLAY_KEY]
    if type(before_dto) is not dict or set(before_dto) != {'effects', 'changed', 'state'}:
        raise ValueError('polyhedron-private-response-invalid')
    # Request maintenance may already have staged this week's period fact.
    # Build against that candidate, never the older confirmed checkpoint.
    projected._state = deepcopy(before_dto['state'])
    if projected._state is not None:
        projected._provider = engine.render(projected._state)
    state = projected.current(values, before, before_sources, now, own=own)
    return {'settings': settings, 'now': now, 'projector': projected, 'state': state,
            'values': values, 'own': own, 'before': before, 'before_sources': before_sources,
            'initial': initial, 'sources': sources}


def preview(plan, settings, now, action, body, *, rng=None, observation=None):
    from v5_server.business.h07_gear_rpc import _seed_values
    observed = observe(plan, settings, now) if observation is None else observation
    if (type(observed) is not dict or observed.get('settings') is not settings
            or observed.get('now') != now):
        raise ValueError('polyhedron-observation-invalid')
    projected, state = observed['projector'], observed['state']
    values, own = observed['values'], observed['own']
    before, before_sources = observed['before'], observed['before_sources']
    initial, sources = observed['initial'], observed['sources']
    if action == 'reset' and type(state['legacy_provider']) is dict:
        action = 'clear_legacy'
    tx = mode.make_intent(projected, action, body, now, own, values,
        before, before_sources, rng=rng)
    candidate = deepcopy(settings)
    candidate['role_transactions'].append(tx)
    private = {mode.REPLAY_KEY: None}
    after_own, after, after_sources, _ = plan._role_projection(
        now, candidate, initial, sources, private_projectors=private, provider_commands=set())
    dto = private[mode.REPLAY_KEY]
    if (type(dto) is not dict or set(dto) != {'effects', 'changed', 'state'}
            or type(dto['effects']) is not dict or type(dto['changed']) is not bool
            or not {'items', 'receipts', 'notifications'} <= set(dto['effects'])
            or any(type(dto['effects'][key]) is not list for key in ('items', 'receipts', 'notifications'))):
        raise ValueError('polyhedron-private-response-invalid')
    if own != after_own:
        raise ValueError('polyhedron-unexpected-account-change')
    from v5_server.business.h07_role_transactions import inventory_notification
    from v5_server.business.h07_task_rewards import task_progress_notifications
    changed = [ident for ident in set(before) | set(after)
               if before.get(ident, 0) != after.get(ident, 0)]
    notes = [inventory_notification(changed, after, after_sources, values)] if changed else []
    for command, message, payload in dto['effects']['notifications']:
        if command not in (18001, 18005) or message != f'p18_pb.sc_{command}' or type(payload) is not dict:
            raise ValueError('polyhedron-notification-invalid')
        notes.append((command, message, deepcopy(payload)))
    progress = task_progress_notifications(_seed_values(plan), settings, candidate, now,
        checkpoint=plan._sqlite_runtime.task_checkpoint)
    if progress is not None:
        notes.append(progress)
    return tx, dto, notes, values


def handle_rpc(connection, frame):
    spec = _FIELDS.get(frame.command)
    if spec is None:
        return None
    namespace = frame.command // 1000
    request = connection._decode_owned_rpc(frame, f'p{namespace}_pb.cs_{frame.command}',
        'polyhedron-payload-invalid', spec[0], repeated_fields=spec[1],
        optional_fields={'level'} if frame.command == 66000 else set())
    if frame.command == 66000:
        request.setdefault('level', 0)

    def reply(result, *, tx=None, revision=None, notes=(), response=None):
        return connection._encode_owned_rpc_reply(frame, frame.command + 1,
            f'p{namespace}_pb.sc_{frame.command + 1}',
            'polyhedron-updated' if result == 0 else 'polyhedron-rejected',
            setting=('role_transaction', (tx, revision)) if tx is not None else None,
            notifications=list(notes), response_values=response if response is not None else {'result': result})

    plan = connection._plan
    if getattr(plan, '_sqlite_runtime', None) is None or not getattr(plan, '_role_transactions_enabled', False):
        return reply(2)
    try:
        settings = plan._settings_store.snapshot()
        tx, dto, notes, _ = preview(plan, settings, plan._now(),
            engine.RPC_ACTIONS[frame.command], request)
        _, _, response = engine.response_for(frame.command, dto['effects'])
        return reply(0, tx=tx if dto['changed'] else None,
            revision=settings['revision'], notes=notes, response=response)
    except (ValueError, RuntimeError) as error:
        if rejected(error):
            return reply(2)
        raise
