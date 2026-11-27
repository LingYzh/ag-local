"""Validate original Hodur owners before permanent battle identity receipts."""
from copy import deepcopy
import json

from . import h09_hodur_projector as mode
from . import h09_hodur_tasks as tasks


def _same(left, right):
    return json.dumps(left, sort_keys=True, separators=(',', ':'), allow_nan=False) == \
        json.dumps(right, sort_keys=True, separators=(',', ':'), allow_nan=False)


def validate_transition(transaction, proof, event_result):
    mode.validate_intent(transaction)
    if (type(proof) is not dict or not _same(proof.get('transaction'), transaction)
            or type(proof.get('before_projector')) is not mode.Projector
            or type(proof.get('after_projector')) is not mode.Projector
            or type(proof.get('values')) is not dict):
        raise ValueError('hodur-proof-invalid')
    values = proof['values']
    for name in ('before_own', 'before_balances', 'before_sources',
                 'after_own', 'after_balances', 'after_sources'):
        if type(values.get('hodur_' + name)) is not dict:
            raise ValueError('hodur-economic-proof-missing')
    own = deepcopy(values['hodur_before_own'])
    expected, balances, sources = proof['before_projector'].preview(transaction, own,
        values, values['hodur_before_balances'], values['hodur_before_sources'])
    if (not _same(expected.__dict__, proof['after_projector'].__dict__)
            or not _same(own, values['hodur_after_own'])
            or not _same(balances, values['hodur_after_balances'])
            or not _same(sources, values['hodur_after_sources'])
            or type(event_result) is not list or event_result != []
            or expected._effects['items'] != []):
        raise ValueError('hodur-transition-proof-mismatch')
    return expected


def battle_key(save_id, phase, battle_id):
    if phase not in ('begin', 'result') or type(phase) is not str:
        raise ValueError('hodur-battle-phase-invalid')
    return ['hodur-battle-' + phase + '-v1', save_id, battle_id]


def receipt_specs(transaction, proof, event_result):
    from .h07_role_transactions import _hodur_task_rows
    from .h07_task_rewards import TaskProjector
    expected = validate_transition(transaction, proof, event_result)
    values = proof['values']
    before, actual = values.get('hodur_before_tasks'), values.get('hodur_after_tasks')
    if type(before) is not list or type(actual) is not list:
        raise ValueError('hodur-task-proof-missing')
    wanted = tasks.project_tasks(expected._state, before, transaction['timestamp'],
        fresh=values.get(0) == {'fresh_policy_version': 10},
        user_level=values.get(12009, {}).get('user_level', 1))
    role = values.get('hodur_final_role_task_owner')
    published = values.get('hodur_final_published_task_owner')
    if (not _same(wanted, actual) or type(role) is not TaskProjector
            or type(published) is not TaskProjector
            or not _same(_hodur_task_rows(role), _hodur_task_rows(published))):
        raise ValueError('hodur-task-proof-mismatch')
    action, state = transaction['request']['action'], expected._state
    if action in ('normal_begin', 'challenge_begin'):
        pending, phase = state['pending'], 'begin'
        ident = pending['battle_id']
        stage, token = pending['stage_id'], pending['token']
    elif action in ('normal_result', 'challenge_result'):
        resolution, phase = state['last_resolution'], 'result'
        ident = resolution['battle_id']
        stage, token = resolution['stage_id'], resolution['token']
    else:
        return []
    return [{'family': 'hodur_battle_' + phase,
        'key': battle_key(state['save_id'], phase, ident),
        'input': {'save_id': state['save_id'], 'battle_id': ident,
                  'stage_id': stage, 'token': token, 'action': action,
                  'revision': state['revision']},
        'result': {'items': []}}]
