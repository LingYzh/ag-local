"""Pure configured-run actions for the sole Rogue intent/projector boundary.

No handler or writer is registered here.  Randomness is an explicit Tape and
the outer intent binds both the complete state and the current ownership/index
context.  Room reducers are added to this dispatcher, not another save engine.
"""
from copy import deepcopy
from hashlib import sha256
import json

from . import h09_rogueteam as engine
from . import h09_rogueteam_outside as outside
from . import h09_rogueteam_preparation as preparation
from . import h09_rogueteam_run_state as run_state
from . import h09_rogueteam_task_rules as tasks
from . import h09_rogueteam_task_data as task_data
from . import h09_rogueteam_run_facts as run_facts
from . import h09_rogueteam_tactic_bag as tactic_bag
from . import h09_rogueteam_tactics as tactic_rules
from . import h09_rogueteam_heroes as hero_rules
from . import h09_rogueteam_battle_actions as battle_actions
from . import h09_rogueteam_window_actions as window_actions
from . import h09_rogueteam_room_actions as room_actions

ACTIONS = frozenset(('start', 'settle', 'retire_legacy')) | battle_actions.ACTIONS | window_actions.ACTIONS | room_actions.ACTIONS
RANDOM_ACTIONS = frozenset(('start', 'battle_result', 'claim', 'reroll', 'floor')) | room_actions.ACTIONS
ACK_COMMANDS = {'start': 88101, 'settle': 88307, 'retire_legacy': 88307,
                'claim': 88201, 'reroll': 88203, 'floor': 88009, 'plot': 88219,
                'node': 88005, 'event': 88025, 'recruit': 88103,
                'shop_buy': 88223, 'shop_refresh': 88225, 'event_discard': 88025, 'discard': 88213}
CONTEXT_FIELDS = frozenset((
    'item70', 'item71', 'indexed_points', 'owned_hero_ids', 'indexed_runs',
    'task_rows', 'achievement_rows',
))
_START_FIELDS = frozenset(('template_id', 'difficult', 'hero_list', 'affix_pool_id_list'))


def _fail(code):
    raise ValueError('rogue-run-action-' + code)


def validate_body(action, body):
    if type(action) is not str or action not in ACTIONS or type(body) is not dict:
        _fail('body-invalid')
    if action in battle_actions.ACTIONS:
        battle_actions.validate_body(action, body)
        return
    if action in window_actions.ACTIONS:
        window_actions.validate_body(action, body)
        return
    if action in room_actions.ACTIONS:
        room_actions.validate_body(action, body)
        return
    if action in ('settle', 'retire_legacy'):
        if body:
            _fail('body-invalid')
        return
    if (set(body) != _START_FIELDS
            or type(body['template_id']) is not int or body['template_id'] != outside.TEMPLATE_ID
            or type(body['difficult']) is not int or not 1 <= body['difficult'] <= 4
            or type(body['hero_list']) is not list or not 1 <= len(body['hero_list']) <= 3
            or type(body['affix_pool_id_list']) is not list
            or len(body['affix_pool_id_list']) > 19
            or any(type(ident) is not int or not 0 < ident <= 0xffffffff
                   for ident in body['affix_pool_id_list'])
            or len(set(body['affix_pool_id_list'])) != len(body['affix_pool_id_list'])):
        _fail('body-invalid')
    for row in body['hero_list']:
        if (type(row) is not dict or set(row) - {'hero_id', 'temp_id', 'hp_ratio'}
                or not {'hero_id', 'hp_ratio'} <= set(row)
                or type(row['hero_id']) is not int or not 0 < row['hero_id'] <= 0xffffffff
                or type(row.get('temp_id', 0)) is not int or not 0 <= row.get('temp_id', 0) <= 0xffffffff
                or type(row['hp_ratio']) is not int or not 0 <= row['hp_ratio'] <= 10000):
            _fail('hero-invalid')


def normalize_context(context):
    if type(context) is not dict or set(context) != CONTEXT_FIELDS:
        _fail('context-invalid')
    for ident in ('item70', 'item71'):
        if type(context[ident]) is not int or not 0 <= context[ident] <= 0x7fffffff:
            _fail('context-wallet-invalid')
    points = context['indexed_points']
    owned = context['owned_hero_ids']
    indexed = context['indexed_runs']
    for values, bound, validator in (
        (points, 60, lambda n: type(n) is int and n in outside.POINT_REWARD_IDS),
        (owned, 1024, lambda n: type(n) is int and 0 < n <= 0xffffffff),
        (indexed, 3, lambda n: type(n) is int and 0 < n < run_state.UINT64_MAX),
    ):
        if (type(values) is not list or len(values) > bound
                or any(not validator(value) for value in values)
                or len(set(values)) != len(values)):
            _fail('context-identity-invalid')
    # Shared owners supply only finite published rows. Their strict validators
    # reject duplicate/foreign fields; flags never manufacture statistical facts.
    for name, allowed in (('task_rows', task_data.TASK_IDS),
                          ('achievement_rows', task_data.ACHIEVEMENT_IDS)):
        rows = context[name]
        if (type(rows) is not list or len(rows) > len(allowed)
                or any(type(row) is not dict or type(row.get('id')) is not int
                       or row['id'] not in allowed for row in rows)):
            _fail('context-snapshot-invalid')
    if any(set(row) != {'id', 'progress', 'complete_flag', 'achieve_time'}
           for row in context['achievement_rows']):
        _fail('context-achievement-invalid')
    tasks._validate_task_rows(context['task_rows'])
    tasks._validate_achievement_rows(context['achievement_rows'])
    result = deepcopy(context)
    for name in ('indexed_points', 'owned_hero_ids', 'indexed_runs'):
        result[name] = sorted(result[name])
    result['task_rows'] = sorted(result['task_rows'], key=lambda row: row['id'])
    result['achievement_rows'] = sorted(result['achievement_rows'], key=lambda row: row['id'])
    return result


def _effects(action, state, context, *, changed=True, rewards=(), receipts=(),
             frames=(), response=None, providers=(88305,)):
    return {
        'action': action, 'changed': changed, 'costs': [],
        'rewards': deepcopy(list(rewards)), 'point_receipts': [],
        'provider_commands': list(providers),
        'response': deepcopy(response if response is not None else {'result': 0}),
        'mode_frames': deepcopy(list(frames)), 'run_receipts': deepcopy(list(receipts)),
        'task_targets': tasks.evaluate_tasks(state['outside'], state['stats'], context['task_rows'])
                        if changed else {},
        'achievement_targets': tasks.evaluate_achievements(state['outside'], state['stats'])
                               if changed else {},
    }


def _scene(candidate, context, action, body, tape, reducer):
    """Consume one pure reducer through the same run and shared-owner boundary."""
    before = candidate['metadata']['active']
    if before is None or candidate['outside']['legacy_active']:
        _fail('active-required')
    hero_rules.validate_roster(before['heroes'], set(context['owned_hero_ids']))
    collections = frozenset(ident for kind in (1, 3, 4)
        for ident in candidate['outside']['collections'].get(str(kind), ()))
    cross = {'save_id': candidate['save_id'],
             'difficulty_clears': {int(k): v for k, v in candidate['outside']['difficulty_clears'].items()},
             'ending_clears': {int(k): v for k, v in candidate['outside']['ending_clears'].items()},
             'unlocked_tech': list(candidate['outside']['unlocked_tech']),
             'owned_hero_ids': list(context['owned_hero_ids'])}
    after, detail, frames = reducer.apply(run_facts.begin(before), action, body,
                                         collections, cross, tape)
    after, gold = run_facts.strip(after)
    tactic_facts, tactic_frames = [], []
    if before['phase'] == 'active' and after['phase'] == 'active':
        after, tactic_facts, tactic_frames = tactic_bag.activate(before, after)
    if tactic_frames:
        # The first activation changes the bag after the reducer rendered its
        # snapshot. Publish the actual committed bag, then its native gain rows.
        current = dict(engine.initialization_notifications({'active': after}))
        frames = [(cmd, deepcopy(current[88001]) if cmd == 88001 else payload)
                  for cmd, payload in frames]
        frames.extend(tactic_frames)
    facts, acquired, entered = run_facts.facts(before, after, frames, gold, tactic_facts)
    candidate['outside'], new = outside.collect(candidate['outside'], acquired, entered)
    candidate['new_items'] = sorted(set(candidate['new_items']) | set(new))
    candidate['stats'] = tasks.reduce_facts(candidate['stats'], facts)
    candidate['metadata']['active'] = after
    candidate['metadata']['single_cast_max'] = max(
        candidate['metadata']['single_cast_max'], after['single_cast_max'])
    return detail, frames


def apply(state, action, body, now, context, tape):
    """Return a detached v2 state/effects. Revision/time belong to outer intent."""
    validate_body(action, body)
    context = normalize_context(context)
    if type(now) is not int or not 0 < now <= 0xffffffff or now < state['last_time']:
        _fail('timestamp-invalid')
    candidate = run_state.upgrade(state, context['task_rows'], context['achievement_rows'])
    metadata = candidate['metadata']
    if action in battle_actions.ACTIONS or action in window_actions.ACTIONS or action in room_actions.ACTIONS:
        reducer = (battle_actions if action in battle_actions.ACTIONS else
                   window_actions if action in window_actions.ACTIONS else room_actions)
        detail, frames = _scene(candidate, context, action, body, tape, reducer)
        ack = ACK_COMMANDS.get(action)
        replies = [payload for cmd, payload in frames if cmd == ack] if ack is not None else []
        if ack is not None and len(replies) != 1:
            _fail('response-invalid')
        changed = candidate != state
        effects = _effects(action, candidate, context, frames=frames,
            changed=changed, response=replies[0] if replies else None,
            providers=(88305,) if candidate['outside'] != state['outside'] else ())
        if action in battle_actions.ACTIONS:
            effects['battle'] = deepcopy(detail['battle'])
        if not changed:
            return deepcopy(state), effects
    elif action == 'start':
        if candidate['outside']['legacy_active']:
            _fail('legacy-run-requires-explicit-retirement')
        if metadata['_next_run'] in context['indexed_runs']:
            _fail('run-already-indexed')
        floor = preparation.prepare_floor(1, tape)
        helper_meta = dict(deepcopy(metadata), unlocked_tech=list(candidate['outside']['unlocked_tech']))
        roster = [dict(row, temp_id=row.get('temp_id', 0)) for row in body['hero_list']]
        opened = engine.start_configured_run(helper_meta, candidate['save_id'], roster,
            set(context['owned_hero_ids']), floor, started_at=now,
            difficulty=body['difficult'], maximum_difficulty=outside.maximum_difficulty(candidate['outside']),
            optional_affix_ids=body['affix_pool_id_list'], force_configured=True)
        opened.pop('unlocked_tech')
        candidate['metadata'] = opened
        candidate['new_items'] = []
        # The caller encodes every returned body/frame before CAS. Tutorial
        # state is not synthesized by this boundary.
        frames = engine.start_notifications(opened)
        effects = _effects(action, candidate, context, frames=frames)
    elif action == 'retire_legacy':
        if metadata['active'] is not None or candidate['recent_report'] is not None:
            _fail('legacy-retirement-invalid')
        changed = candidate['outside']['legacy_active']
        candidate['outside']['legacy_active'] = False
        response = {'result': 0, 'end_info_list': [], 'collection_list': [
            {'type': int(kind), 'item_list': list(items)}
            for kind, items in sorted(candidate['outside']['collections'].items(), key=lambda row: int(row[0]))
        ], 'unlock_collection': [], 'total_time': 0}
        if not changed:
            return deepcopy(state), _effects(action, candidate, context,
                changed=False, response=response, providers=())
        effects = _effects(action, candidate, context, response=response)
    else:
        active = metadata['active']
        if active is None:
            recent = candidate['recent_report']
            if recent is None or recent['run_id'] not in context['indexed_runs']:
                _fail('recent-report-not-indexed')
            # A duplicate is read-only, including v1 adoption/revision/time.
            if state['version'] != 2:
                _fail('recent-report-invalid')
            return deepcopy(state), _effects(action, candidate, context,
                changed=False, response=recent['report'], providers=())
        run_id = active['run_id']
        if run_id in context['indexed_runs']:
            _fail('run-already-indexed')
        collections = {int(kind): list(values) for kind, values in candidate['outside']['collections'].items()}
        maximum = active['run_config']['maximum_difficulty']
        if active['phase'] == 'active':
            after_meta, report, settlement = engine.prepare_partial_settlement(
                metadata, now, collections, candidate['new_items'], maximum)
            victory_difficulty = None
        else:
            after_meta, report, settlement = engine.prepare_configured_settlement(
                metadata, now, collections, candidate['new_items'], maximum)
            victory_difficulty = active['difficulty']
        candidate['metadata'] = after_meta
        candidate['outside'] = outside.record_settlement(candidate['outside'],
            settlement['point_delta'], victory_difficulty=victory_difficulty,
            ending_id=settlement['ending_id'] if victory_difficulty is not None else None)
        if victory_difficulty is not None:
            candidate['stats'] = tasks.reduce_facts(candidate['stats'], {
                'gold_gain': 0, 'program_ids': [], 'tactic_camps': [],
                'single_cast_max': active['single_cast_max'],
                'victory_held': {
                    'relics': sum(ident in outside.RELIC_IDS for ident in active['other_items']),
                    'programs': len(active['treasures']),
                },
            })
        recent = run_state.settlement_record(run_id, report, settlement,
                                             victory_difficulty=victory_difficulty)
        candidate['recent_report'] = recent
        effects = _effects(action, candidate, context, rewards=recent['items'],
            receipts=[recent], response=report, providers=(88305, 88309))
    # The outer intent advances these before final validation; the new run's
    # started_at must not appear later than its enclosing published timestamp.
    candidate['last_time'] = now
    run_state.validate_state(candidate)
    return candidate, effects


RULES_DOCUMENT = {
    'version': 1, 'kind': 'rogueteam-run-actions', 'actions': sorted(ACTIONS),
    'run_state': run_state.RULES_SHA256,
    'preparation': preparation.RULES_SHA256,
    'battle_actions': battle_actions.RULES_SHA256,
    'window_actions': window_actions.RULES_SHA256,
    'room_actions': room_actions.RULES_SHA256,
    'facts': run_facts.RULES_SHA256,
    'tactic_activation': tactic_rules.RULES_SHA256,
    'scene': 'same single intent/CAS; actual positive gains and88021 acquisitions; first native tactic activation; no held-bag or preview-as-fact inference',
    'ownership': 'current actual permanent hero IDs or four exact trial references',
    'start': 'force_configured=True; fresh run max0; monotonic run ID; no opaque legacy reset',
    'retire_legacy': 'explicit opaque-run retirement only; preserve all old collection/points/claim facts; no score/reward/clear/report/run receipt',
    'settlement': 'full real ending only via ready_settle; otherwise explicit partial; no pending grants',
    'duplicates': 'exact current/recent bounded index; no economics/progress/revision/time mutation',
    'economics': 'actual70/71 from frozen score; zero rows filtered; outer sole CAS/typed receipt',
    'tasks': 'shared owner consumes derived targets; this module never sets claim flags',
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
    separators=(',', ':'), ensure_ascii=True).encode('ascii')).hexdigest()
