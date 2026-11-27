"""Validate the original teaching owner before permanent result/first receipts."""
from copy import deepcopy
import json

from . import h08_hero_trial as mode
from . import h09_teaching_owner as owner


def _same(left, right):
    return json.dumps(left, sort_keys=True, separators=(',', ':'), allow_nan=False) == \
        json.dumps(right, sort_keys=True, separators=(',', ':'), allow_nan=False)


def battle_key(save_id, battle_id):
    return ['teaching-battle-result-v1', save_id, battle_id]


def first_key(save_id, stage_id):
    return ['teaching-first-v1', save_id, stage_id]


def validate_transition(transaction, proof, event_result):
    from .h07_task_rewards import TaskProjector
    owner.validate_intent(transaction)
    if (type(proof) is not dict or not _same(proof.get('transaction'), transaction)
            or type(proof.get('before_projector')) is not mode.Projector
            or type(proof.get('after_projector')) is not mode.Projector
            or type(proof.get('values')) is not dict):
        raise ValueError('teaching-proof-invalid')
    values = proof['values']
    for field in ('before_own', 'before_balances', 'before_sources',
                  'after_own', 'after_balances', 'after_sources'):
        if type(values.get('teaching_' + field)) is not dict:
            raise ValueError('teaching-economic-proof-missing')
    before_task = values.get('teaching_before_task_owner')
    if (type(before_task) is not TaskProjector
            or transaction['request']['user_level'] != before_task.user_level):
        raise ValueError('teaching-user-level-owner-mismatch')
    expected = deepcopy(proof['before_projector'])
    actual_own = deepcopy(values['teaching_before_own'])
    balances, sources = dict(values['teaching_before_balances']), dict(values['teaching_before_sources'])
    items = owner.apply(expected, transaction, actual_own, values, balances, sources)
    if (not _same(owner._owner_pair(expected, values),
                  owner._owner_pair(proof['after_projector'], values))
            or not _same(actual_own, values['teaching_after_own'])
            or not _same(balances, values['teaching_after_balances'])
            or not _same(sources, values['teaching_after_sources'])
            or type(event_result) is not list or not _same(items, event_result)):
        raise ValueError('teaching-transition-proof-mismatch')
    return expected


def receipt_specs(transaction, proof, event_result):
    from .h07_role_transactions import _teaching_task_rows
    from .h07_task_rewards import TaskProjector
    from .h07_gear_rpc import clone_provider_value, ReplayCheckpoint
    validate_transition(transaction, proof, event_result)
    values = proof['values']
    before_task = values['teaching_before_task_owner']
    expected_task = clone_provider_value(before_task,
        ReplayCheckpoint._readonly_memo({'task_projector': before_task}))
    expected_task.observe_teaching_transition(transaction, proof)
    role = values.get('teaching_final_role_task_owner')
    published = values.get('teaching_final_published_task_owner')
    if (not _same(_teaching_task_rows(expected_task), values.get('teaching_after_tasks'))
            or type(role) is not TaskProjector or type(published) is not TaskProjector
            or not _same(_teaching_task_rows(role), _teaching_task_rows(published))):
        raise ValueError('teaching-task-owner-proof-mismatch')
    request, stage = transaction['request'], transaction['target_id']
    identity = {'save_id': request['save_id'], 'battle_id': request['battle_id'],
                'stage_id': stage, 'before_sha256': request['before_sha256'],
                'after_sha256': request['after_sha256']}
    specs = [{'family': 'teaching_battle_result',
        'key': battle_key(request['save_id'], request['battle_id']),
        'input': deepcopy(identity), 'result': {'items': []}}]
    if event_result:
        specs.append({'family': 'teaching_first', 'key': first_key(request['save_id'], stage),
            'input': deepcopy(identity), 'result': {'items': deepcopy(event_result)}})
    return specs
