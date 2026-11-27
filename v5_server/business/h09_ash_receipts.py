"""Verify Ash transitions and extract permanent first-clear receipts."""
from copy import deepcopy
import json

from . import h09_ash as engine
from . import h09_ash_data as data
from . import h09_ash_projector as mode


def _same(left, right):
    return json.dumps(left, sort_keys=True, separators=(',', ':'), allow_nan=False) == \
        json.dumps(right, sort_keys=True, separators=(',', ':'), allow_nan=False)


def validate_transition(transaction, proof, event_result):
    mode.validate_intent(transaction)
    if (type(proof) is not dict or not _same(proof.get('transaction'), transaction)
            or type(proof.get('before_projector')) is not mode.Projector
            or type(proof.get('after_projector')) is not mode.Projector
            or type(proof.get('values')) is not dict):
        raise ValueError('ash-proof-invalid')
    values = proof['values']
    for name in ('before_own', 'before_balances', 'before_sources',
                 'after_own', 'after_balances', 'after_sources'):
        if type(values.get('ash_' + name)) is not dict:
            raise ValueError('ash-economic-proof-missing')
    own = values['ash_before_own']
    expected, balances, sources = proof['before_projector'].preview(transaction, own,
        values, values['ash_before_balances'], values['ash_before_sources'])
    if (not _same(expected.__dict__, proof['after_projector'].__dict__)
            or not _same(own, values['ash_after_own'])
            or not _same(balances, values['ash_after_balances'])
            or not _same(sources, values['ash_after_sources'])
            or type(event_result) is not list or not _same(event_result, expected._effects['items'])):
        raise ValueError('ash-transition-proof-mismatch')
    return expected


def receipt_specs(transaction, proof, event_result):
    expected = validate_transition(transaction, proof, event_result)
    from . import h08_activity_point_rewards as points
    from . import h09_ash_shared_progress as shared
    from .h07_role_transactions import _ash_task_rows
    from .h07_task_rewards import TaskProjector
    values = proof['values']
    before = values.get('ash_before_tasks')
    actual = values.get('ash_after_tasks')
    if type(before) is not list or type(actual) is not list:
        raise ValueError('ash-task-proof-missing')
    activities = values.get(11001, {'activity_list': []})
    limited = shared.limited_context(activities, transaction['timestamp'])
    stop = next((row['stop_time'] for row in activities['activity_list']
                 if row['activity_id'] == data.CONTRACT['parent_activity']), 0) if limited else 0
    user = values.get(12009, {})
    wanted = shared.project_tasks(expected._state, expected._effects['film_after'], before,
        transaction['timestamp'], fresh=values.get(0) == {'fresh_policy_version': 10},
        limited=limited, limited_stop_time=stop, user_level=user.get('user_level', 1))
    role = values.get('ash_final_role_task_owner')
    published = values.get('ash_final_published_task_owner')
    if (not _same(wanted, actual) or type(role) is not TaskProjector
            or type(published) is not TaskProjector
            or not _same(_ash_task_rows(role), _ash_task_rows(published))):
        raise ValueError('ash-task-proof-mismatch')
    point_owner = points.Projector(values)
    point_owner.observe_ash_balance(expected._effects['film_after'],
                                    fresh=values.get(0) == {'fresh_policy_version': 10})
    if 'ash_after_point' not in values or not _same(point_owner._provider, values['ash_after_point']):
        raise ValueError('ash-point-owner-proof-mismatch')
    stages = expected._effects['first_receipts']
    if (type(stages) is not list or len(stages) > 1
            or any(type(ident) is not int or ident not in engine.NORMAL_STAGE_IDS for ident in stages)):
        raise ValueError('ash-first-receipts-invalid')
    if not stages:
        if event_result:
            raise ValueError('ash-unindexed-reward')
        return []
    state = expected._state
    recent = state['recent_report']
    ident = stages[0]
    rewards = [{'id': 79, 'num': data.CONTRACT['stages'][str(ident)]['film']}]
    if (transaction['request']['action'] != 'settle' or recent is None
            or recent['logical_stage_id'] != ident or recent['outcome'] != 1
            or recent['first_reward_status'] != 'granted' or not _same(rewards, event_result)):
        raise ValueError('ash-first-reward-proof-invalid')
    return [{'family': 'ash_first', 'key': ['ash-first-v1', state['save_id'], ident],
             'input': {'save_id': state['save_id'], 'logical_stage_id': ident,
                       'real_stage_id': recent['real_stage_id'], 'attempt': recent['attempt'],
                       'bid': recent['bid']}, 'result': {'items': deepcopy(rewards)}}]
