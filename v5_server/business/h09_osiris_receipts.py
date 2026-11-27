"""Verify Osiris economy and both task owners before permanent point receipts."""
from collections import Counter
from copy import deepcopy
import json

from . import h09_osiris as engine
from . import h09_osiris_data as data


def _same(left, right):
    return json.dumps(left, sort_keys=True, separators=(',', ':'), allow_nan=False) == \
        json.dumps(right, sort_keys=True, separators=(',', ':'), allow_nan=False)


def validate_transition(transaction, proof, event_result):
    from . import h09_osiris_projector as mode
    mode.validate_intent(transaction)
    if (type(proof) is not dict or not _same(proof.get('transaction'), transaction)
            or type(proof.get('before_projector')) is not mode.Projector
            or type(proof.get('after_projector')) is not mode.Projector
            or type(proof.get('values')) is not dict):
        raise ValueError('osiris-proof-invalid')
    values = proof['values']
    for name in ('before_own', 'before_balances', 'before_sources',
                 'after_own', 'after_balances', 'after_sources'):
        if type(values.get('osiris_' + name)) is not dict:
            raise ValueError('osiris-economic-proof-missing')
    own = values['osiris_before_own']
    expected, balances, sources = proof['before_projector'].preview(transaction, own,
        values, values['osiris_before_balances'], values['osiris_before_sources'])
    if (not _same(expected.__dict__, proof['after_projector'].__dict__)
            or not _same(own, values['osiris_after_own'])
            or not _same(balances, values['osiris_after_balances'])
            or not _same(sources, values['osiris_after_sources'])
            or type(event_result) is not list or not _same(event_result, expected._effects['items'])):
        raise ValueError('osiris-transition-proof-mismatch')
    return expected


def receipt_specs(transaction, proof, event_result):
    expected = validate_transition(transaction, proof, event_result)
    from . import h09_osiris_shared_progress as shared
    from .h07_role_transactions import _osiris_task_rows
    from .h07_task_rewards import TaskProjector
    values = proof['values']
    before, actual = values.get('osiris_before_tasks'), values.get('osiris_after_tasks')
    if type(before) is not list or type(actual) is not list:
        raise ValueError('osiris-task-proof-missing')
    activities = values.get(11001, {'activity_list': []})
    limited = shared.limited_context(activities, transaction['timestamp'])
    stop = next((row['stop_time'] for row in activities['activity_list']
                 if row['activity_id'] == data.CONTRACT['parent_activity']), 0) if limited else 0
    user = values.get(12009, {})
    wanted = shared.project_tasks(expected._state, before, transaction['timestamp'],
        fresh=values.get(0) == {'fresh_policy_version': 10}, limited=limited,
        limited_stop_time=stop, user_level=user.get('user_level', 1))
    role = values.get('osiris_final_role_task_owner')
    published = values.get('osiris_final_published_task_owner')
    if (not _same(wanted, actual) or type(role) is not TaskProjector
            or type(published) is not TaskProjector
            or not _same(_osiris_task_rows(role), _osiris_task_rows(published))):
        raise ValueError('osiris-task-proof-mismatch')
    wanted_profile = expected._provider_updates.get(32009, values.get(32009))
    if not _same(values.get('osiris_after_profile'), wanted_profile):
        raise ValueError('osiris-profile-owner-proof-mismatch')
    points, state = expected._effects['point_receipts'], expected._state
    if (type(points) is not list or len(points) > len(data.POINT_REWARDS)
            or any(type(ident) is not int or ident not in data.POINT_REWARDS for ident in points)
            or len(set(points)) != len(points) or points != sorted(points)):
        raise ValueError('osiris-receipts-invalid')
    action = transaction['request']['action']
    result, indexed_rewards = [], Counter()
    for ident in points:
        if action != 'point_claim' or ident not in state['claimed_points']:
            raise ValueError('osiris-point-reward-proof-invalid')
        rewards = [{'id': item, 'num': count}
                   for item, count in data.POINT_REWARDS[ident]['reward_item_list']]
        indexed_rewards.update({row['id']: row['num'] for row in rewards})
        result.append({'family': 'osiris_point', 'key': ['osiris-point-v1', state['save_id'], ident],
            'input': {'save_id': state['save_id'], 'reward_id': ident,
                      'point': engine.point_payload(state)['point'], 'revision': state['revision']},
            'result': {'items': deepcopy(rewards)}})
    actual_rewards = Counter()
    for row in event_result:
        actual_rewards[row['id']] += row['num']
    if indexed_rewards != actual_rewards:
        raise ValueError('osiris-unindexed-reward')
    return result
