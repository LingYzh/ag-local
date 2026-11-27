"""Exact finite RogueTeam transition proof; the existing role CAS stores keys.

This verifier consumes typed before/after projections and economic snapshots.
It never infers payment from progress, iterates history, or opens a database.
"""
from copy import deepcopy
import json

from . import h09_rogueteam_projector as mode
from . import h09_rogueteam_point_rules as point_rules


def _fail(code):
    raise ValueError('rogue-proof-' + code)


def _same(left, right):
    try:
        return json.dumps(left, sort_keys=True, separators=(',', ':'), allow_nan=False) == \
            json.dumps(right, sort_keys=True, separators=(',', ':'), allow_nan=False)
    except (TypeError, ValueError, RecursionError):
        _fail('shape-invalid')


def validate_transition(transaction, proof, event_result):
    """Recompute the sole accepted mutation, including actual wallet/profile."""
    mode.validate_intent(transaction)
    if (type(proof) is not dict or not _same(proof.get('transaction'), transaction)
            or type(proof.get('before_projector')) is not mode.Projector
            or type(proof.get('after_projector')) is not mode.Projector
            or type(proof.get('values')) is not dict):
        _fail('typed-transition-invalid')
    values = proof['values']
    names = ('before_own', 'before_balances', 'before_sources',
             'after_own', 'after_balances', 'after_sources')
    if any(type(values.get('rogueteam_' + name)) is not dict for name in names):
        _fail('economic-context-missing')
    if ('rogueteam_after_profile' not in values
            or type(values['rogueteam_after_profile']) not in (dict, type(None))):
        _fail('published-profile-missing')
    own = values['rogueteam_before_own']
    balances = values['rogueteam_before_balances']
    sources = values['rogueteam_before_sources']
    expected, next_balances, next_sources = proof['before_projector'].preview(
        transaction, own, values, balances, sources)
    if (not _same(expected.__dict__, proof['after_projector'].__dict__)
            or not _same(own, values['rogueteam_after_own'])
            or not _same(next_balances, values['rogueteam_after_balances'])
            or not _same(next_sources, values['rogueteam_after_sources'])
            or type(event_result) is not list
            or not _same(expected._effects.get('items'), event_result)):
        _fail('transition-mismatch')
    expected_profile = expected._provider_updates.get(32009, values.get(32009))
    if not _same(expected_profile, values['rogueteam_after_profile']):
        _fail('published-profile-mismatch')
    if expected._state is not None and expected._state['version'] == 2:
        from . import h09_rogueteam_shared_progress as shared
        from .h07_task_rewards import TaskProjector
        from .h07_role_transactions import _rogue_task_rows
        for name in ('before_tasks', 'after_tasks', 'before_achievements', 'after_achievements'):
            if type(values.get('rogueteam_' + name)) is not list:
                _fail('published-progress-missing')
        before_tasks = values['rogueteam_before_tasks']
        before_achievements = values['rogueteam_before_achievements']
        state = expected._state
        if expected._changed:
            wanted_tasks = shared.project_tasks(state['outside'], state['stats'], before_tasks,
                transaction['timestamp'], fresh=mode._is_fresh(values))
            wanted_achievements = shared.project_achievements(state['outside'], state['stats'],
                before_achievements, transaction['timestamp'])
        else:
            wanted_tasks = before_tasks
            wanted_achievements = before_achievements
        if (not _same(wanted_tasks, values['rogueteam_after_tasks'])
                or not _same(wanted_achievements, values['rogueteam_after_achievements'])):
            _fail('published-progress-mismatch')
        role_owner = values.get('rogueteam_final_role_task_owner')
        published_owner = values.get('rogueteam_final_published_task_owner')
        if (type(role_owner) is not TaskProjector or type(published_owner) is not TaskProjector
                or not _same(_rogue_task_rows(role_owner), _rogue_task_rows(published_owner))):
            _fail('published-task-owner-mismatch')
    return expected


def receipt_specs(transaction, proof, event_result):
    """Return permanent point-claim keys only after the complete typed proof."""
    expected = validate_transition(transaction, proof, event_result)
    effects = expected._effects
    action = transaction['request']['intent']['action']
    receipts = effects.get('point_receipts')
    if type(receipts) is not list:
        _fail('point-claims-invalid')
    if action in ('technology', 'last_score'):
        if receipts or event_result or effects.get('rewards'):
            _fail('technology-reward-invalid')
        return []
    if action in mode.intents.RUN_ACTIONS:
        from . import h09_rogueteam_run_state as run_state
        runs = effects.get('run_receipts')
        if receipts or type(runs) is not list:
            _fail('run-receipts-invalid')
        if action != 'settle' or not effects['changed']:
            if runs or event_result or effects.get('rewards'):
                _fail('run-unexpected-reward')
            return []
        if (len(runs) != 1 or expected._state is None
                or not _same(runs[0], expected._state['recent_report'])
                or not _same(event_result, runs[0]['items'])
                or expected._state['metadata']['active'] is not None):
            _fail('run-receipts-invalid')
        return [run_state.receipt_spec(expected._state)]
    if action != 'point_claim':
        _fail('action-unimplemented')
    if (not 1 <= len(receipts) <= len(point_rules.POINT_REWARDS)
            or any(type(ident) is not int or ident not in point_rules.POINT_REWARDS for ident in receipts)
            or len(set(receipts)) != len(receipts)
            or sorted(transaction['request']['intent']['body']['point_reward_id_list']) != sorted(receipts)
            or expected._state is None):
        _fail('point-claims-invalid')
    state = expected._state
    save_id = state['save_id']
    before_balance = proof['values']['rogueteam_before_balances'].get(70, 0)
    specs = []
    for reward_id in receipts:
        threshold, rewards = point_rules.POINT_REWARDS[reward_id]
        if reward_id not in state['outside']['point_claims'] or before_balance < threshold:
            _fail('point-identity-invalid')
        specs.append({
            'family': 'rogueteam_point',
            'key': [save_id, point_rules.ACTIVITY_ID, reward_id],
            'input': {'save_id': save_id, 'activity_id': point_rules.ACTIVITY_ID,
                      'reward_id': reward_id, 'required_item_id': 70, 'need': threshold,
                      'actual_item70_before': before_balance},
            'result': {'items': [{'id': ident, 'num': amount} for ident, amount in rewards]},
        })
    return deepcopy(specs)
