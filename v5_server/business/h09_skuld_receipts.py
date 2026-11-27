"""Verify Skuld economy/task transitions before extracting permanent keys."""
from collections import Counter
from copy import deepcopy
import json

from . import h09_skuld as engine
from . import h09_skuld_data as data


def _same(left, right):
    return json.dumps(left, sort_keys=True, separators=(',', ':'), allow_nan=False) == \
        json.dumps(right, sort_keys=True, separators=(',', ':'), allow_nan=False)


def validate_transition(transaction, proof, event_result):
    from . import h09_skuld_projector as mode
    mode.validate_intent(transaction)
    if (type(proof) is not dict or not _same(proof.get('transaction'), transaction)
            or type(proof.get('before_projector')) is not mode.Projector
            or type(proof.get('after_projector')) is not mode.Projector
            or type(proof.get('values')) is not dict):
        raise ValueError('skuld-proof-invalid')
    values = proof['values']
    for name in ('before_own', 'before_balances', 'before_sources',
                 'after_own', 'after_balances', 'after_sources'):
        if type(values.get('skuld_' + name)) is not dict:
            raise ValueError('skuld-economic-proof-missing')
    own = values['skuld_before_own']
    expected, balances, sources = proof['before_projector'].preview(transaction, own,
        values, values['skuld_before_balances'], values['skuld_before_sources'])
    if (not _same(expected.__dict__, proof['after_projector'].__dict__)
            or not _same(own, values['skuld_after_own'])
            or not _same(balances, values['skuld_after_balances'])
            or not _same(sources, values['skuld_after_sources'])
            or type(event_result) is not list or not _same(event_result, expected._effects['items'])):
        raise ValueError('skuld-transition-proof-mismatch')
    return expected


def receipt_specs(transaction, proof, event_result):
    expected = validate_transition(transaction, proof, event_result)
    from . import h09_skuld_shared_progress as shared
    from .h07_role_transactions import _skuld_task_rows
    from .h07_task_rewards import TaskProjector
    values = proof['values']
    before, actual = values.get('skuld_before_tasks'), values.get('skuld_after_tasks')
    if type(before) is not list or type(actual) is not list:
        raise ValueError('skuld-task-proof-missing')
    activities = values.get(11001, {'activity_list': []})
    limited = shared.limited_context(activities, transaction['timestamp'])
    stop = next((row['stop_time'] for row in activities['activity_list']
                 if row['activity_id'] == data.CONTRACT['parent_activity']), 0) if limited else 0
    user = values.get(12009, {})
    wanted = shared.project_tasks(expected._state, before, transaction['timestamp'],
        fresh=values.get(0) == {'fresh_policy_version': 10}, limited=limited,
        limited_stop_time=stop, user_level=user.get('user_level', 1))
    role = values.get('skuld_final_role_task_owner')
    published = values.get('skuld_final_published_task_owner')
    if (not _same(wanted, actual) or type(role) is not TaskProjector
            or type(published) is not TaskProjector
            or not _same(_skuld_task_rows(role), _skuld_task_rows(published))):
        raise ValueError('skuld-task-proof-mismatch')
    effects, state = expected._effects, expected._state
    wanted_profile = expected._provider_updates.get(32009, values.get(32009))
    if not _same(values.get('skuld_after_profile'), wanted_profile):
        raise ValueError('skuld-profile-owner-proof-mismatch')
    nodes, points = effects['first_receipts'], effects['point_receipts']
    if (type(nodes) is not list or len(nodes) > 1
            or any(type(ident) is not int or ident not in engine.KNOWN_NODE_IDS for ident in nodes)
            or type(points) is not list or len(points) > len(data.POINT_REWARDS)
            or len(set(points)) != len(points)
            or any(type(ident) is not int or ident not in data.POINT_REWARDS for ident in points)
            or nodes and points):
        raise ValueError('skuld-receipts-invalid')
    action = transaction['request']['action']
    result, indexed_rewards = [], Counter()
    for ident in nodes:
        if action not in ('puzzle', 'settle') or str(ident) not in state['missions']:
            raise ValueError('skuld-first-reward-proof-invalid')
        if action == 'settle':
            recent = state['recent_report']
            if (recent is None or recent['identity']['node_id'] != ident
                    or recent['outcome'] != 1 or recent['first_reward_status'] != 'granted'):
                raise ValueError('skuld-first-reward-proof-invalid')
        elif transaction['request']['body']['node_id'] != ident:
            raise ValueError('skuld-first-reward-proof-invalid')
        rewards = [{'id': item, 'num': count}
                   for item, count in data.CONTRACT['nodes'][str(ident)]['rewards']]
        indexed_rewards.update({row['id']: row['num'] for row in rewards})
        result.append({'family': 'skuld_first', 'key': ['skuld-first-v1', state['save_id'], ident],
            'input': {'save_id': state['save_id'], 'node_id': ident,
                      'revision': state['revision'], 'action': action},
            'result': {'items': deepcopy(rewards)}})
    for ident in points:
        if action != 'point_claim' or ident not in state['claimed_points']:
            raise ValueError('skuld-point-reward-proof-invalid')
        rewards = [{'id': item, 'num': count}
                   for item, count in data.POINT_REWARDS[ident]['reward_item_list']]
        indexed_rewards.update({row['id']: row['num'] for row in rewards})
        result.append({'family': 'skuld_point', 'key': ['skuld-point-v1', state['save_id'], ident],
            'input': {'save_id': state['save_id'], 'reward_id': ident,
                      'point': effects['point_after'], 'revision': state['revision']},
            'result': {'items': deepcopy(rewards)}})
    actual_rewards = Counter()
    for row in event_result:
        actual_rewards[row['id']] += row['num']
    if indexed_rewards != actual_rewards:
        raise ValueError('skuld-unindexed-reward')
    return result
