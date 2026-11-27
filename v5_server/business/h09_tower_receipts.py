"""Original Tower economics and both Task owners before permanent receipts."""
from copy import deepcopy
import json

from . import h09_tower_projector as mode


def _same(left, right):
    return json.dumps(left, sort_keys=True, separators=(',', ':'), allow_nan=False) == \
        json.dumps(right, sort_keys=True, separators=(',', ':'), allow_nan=False)


def battle_key(save_id, phase, battle_id):
    if type(phase) is not str or phase not in ('begin', 'result'):
        raise ValueError('tower-battle-phase-invalid')
    return ['tower-battle-' + phase + '-v1', save_id, battle_id]


def first_key(save_id, stage_id):
    return ['tower-first-v1', save_id, stage_id]


def validate_transition(transaction, proof, event_result):
    mode.validate_intent(transaction)
    if (type(proof) is not dict or not _same(proof.get('transaction'), transaction)
            or type(proof.get('before_projector')) is not mode.Projector
            or type(proof.get('after_projector')) is not mode.Projector
            or type(proof.get('values')) is not dict):
        raise ValueError('tower-proof-invalid')
    values = proof['values']
    for name in ('before_own', 'before_balances', 'before_sources',
                 'after_own', 'after_balances', 'after_sources'):
        if type(values.get('tower_' + name)) is not dict:
            raise ValueError('tower-economic-proof-missing')
    expected, own, balances, sources = mode.evaluate_transition(proof['before_projector'],
        transaction, values['tower_before_own'], values, values['tower_before_balances'],
        values['tower_before_sources'])
    if (not _same(expected.private_state_dto(), proof['after_projector'].private_state_dto())
            or not _same(own, values['tower_after_own'])
            or not _same(balances, values['tower_after_balances'])
            or not _same(sources, values['tower_after_sources'])
            or type(event_result) is not list or not _same(event_result, expected._effects['items'])):
        raise ValueError('tower-transition-proof-mismatch')
    # The finite mode retains hashes, while the real secondary owners retain
    # accepted values. Compare the transient recomputation to those owners.
    updates = getattr(expected, '_provider_updates', {})
    actual = values.get('tower_after_providers')
    if type(actual) is not dict or not _same(updates, actual):
        raise ValueError('tower-secondary-owner-proof-mismatch')
    before_task = values.get('tower_before_task_owner')
    from .h07_task_rewards import TaskProjector
    if type(before_task) is not TaskProjector:
        raise ValueError('tower-task-before-owner-missing')
    if (transaction['request']['action'] == 'begin'
            and transaction['request']['body']['user_level'] != before_task.user_level):
        raise ValueError('tower-entry-level-owner-mismatch')
    return expected


def receipt_specs(transaction, proof, event_result):
    from .h07_role_transactions import _tower_task_rows
    from .h07_task_rewards import TaskProjector
    from .h07_gear_rpc import clone_provider_value, ReplayCheckpoint
    expected = validate_transition(transaction, proof, event_result)
    values = proof['values']
    before_task = values['tower_before_task_owner']
    wanted = clone_provider_value(before_task,
        ReplayCheckpoint._readonly_memo({'task_projector': before_task}))
    wanted.observe_tower_transition(transaction, proof)
    actual = values.get('tower_after_tasks')
    role, published = values.get('tower_final_role_task_owner'), values.get('tower_final_published_task_owner')
    if (type(actual) is not list or not _same(_tower_task_rows(wanted), actual)
            or type(role) is not TaskProjector or type(published) is not TaskProjector
            or not _same(_tower_task_rows(role), _tower_task_rows(published))):
        raise ValueError('tower-task-owner-proof-mismatch')
    state, action = expected._state, transaction['request']['action']
    attempt = state['pending'] if action == 'begin' else state['last_resolution']['attempt']
    phase = 'begin' if action == 'begin' else 'result'
    input_value = {'save_id': state['save_id'], 'battle_id': attempt['battle_id'],
                   'stage_id': attempt['stage_id'], 'token': attempt['token'],
                   'revision': state['revision']}
    result = [{'family': 'tower_battle_' + phase,
        'key': battle_key(state['save_id'], phase, attempt['battle_id']),
        'input': deepcopy(input_value), 'result': {'items': []}}]
    if action == 'settle' and state['last_resolution']['outcome'] == 1:
        result.append({'family': 'tower_first',
            'key': first_key(state['save_id'], attempt['stage_id']),
            'input': dict(input_value, configured_rewards=deepcopy(expected._effects['configured_rewards'])),
            'result': {'items': deepcopy(event_result),
                       **deepcopy(transaction['request']['allocation'])}})
    elif event_result:
        raise ValueError('tower-nonwin-unexpected-award')
    return result
