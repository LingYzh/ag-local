"""Permanent identities for ordinary Core settlement and award transactions."""
from collections import Counter
from copy import deepcopy

from . import h09_core_normal_projector as mode
from . import h09_core_verification_data as catalog


def battle_key(save_id, phase, battle_id):
    if phase not in ('begin', 'result'):
        raise ValueError('core-normal-receipt-phase')
    return ['core-normal-battle-' + phase + '-v1', save_id, battle_id]


def reward_key(save_id, reward_id, period_start=None):
    if period_start is None:
        return ['core-normal-permanent-award-v1', save_id, reward_id]
    return ['core-normal-period-award-v1', save_id, period_start, reward_id]


def _verify_result_progress(tx, expected, values):
    from . import h08_achievement as achievement
    from .h07_gear_rpc import ReplayCheckpoint, clone_provider_value
    from .h07_role_transactions import core_normal_task_projection

    before_task = values['core_before_task_owner']
    task = clone_provider_value(before_task, ReplayCheckpoint._readonly_memo({'task_projector': before_task}))
    progress_proof = {'transaction': tx, 'after_projector': expected, 'values': values}
    task.observe_core_normal_transition(tx, progress_proof)
    if core_normal_task_projection(task) != values['core_after_tasks']:
        raise ValueError('core-normal-receipt-task-progress')
    if mode.accepted_alpha_difficulty(tx, expected) is not None:
        before = values['core_before_achievements']
        owner = achievement.Projector({53001: {'achievement_list': before}} if before is not None else {})
        owner.observe_core_normal_transition(tx, progress_proof)
        if achievement.core_normal_rows(owner._provider) != values['core_after_achievements']:
            raise ValueError('core-normal-receipt-achievement-progress')


def receipt_specs(tx, proof, confirmed_items):
    if (type(proof) is not dict or proof.get('transaction') != tx
            or type(proof.get('before_projector')) is not mode.Projector
            or type(proof.get('after_projector')) is not mode.Projector
            or type(proof.get('values')) is not dict):
        raise ValueError('core-normal-receipt-proof')
    values = proof['values']
    before_own = deepcopy(values['core_before_own'])
    balances = dict(values['core_before_balances'])
    sources = dict(values['core_before_sources'])
    expected = deepcopy(proof['before_projector'])
    items = expected.apply(tx, before_own, values, balances, sources)
    expected.discard_provider_updates()
    actual = proof['after_projector']
    updates = {str(command): mode.digest(provider)
               for command, provider in values['core_after_providers'].items()}
    if (mode.digest(vars(expected)) != mode.digest(vars(actual)) or items != confirmed_items
            or balances != values['core_after_balances'] or sources != values['core_after_sources']
            or before_own != values['core_after_own'] or updates != expected._effects['updates']):
        raise ValueError('core-normal-receipt-transition')

    save_id = expected._state['save_id']
    phase = tx['request']['action']
    effect = expected._effects['engine_effect']
    if phase == 'result':
        _verify_result_progress(tx, expected, values)
    if phase in ('begin', 'result'):
        battle = effect['battle_identity']
        return [{'family': 'core_normal_battle_' + phase,
                 'key': battle_key(save_id, phase, battle['battle_id']),
                 'input': {**battle, 'request': tx['request']['body']},
                 'result': {'items': []}}]
    if phase != 'claim':
        return []

    specs, total = [], Counter()
    for identity in effect['claim_identities']:
        reward_id, period = identity['reward_id'], identity['period_start']
        configured = catalog.get_normal_reward(reward_id)
        rows = [{'id': ident, 'num': amount} for ident, amount in configured['reward']]
        for row in rows:
            total[row['id']] += row['num']
        family = 'core_normal_permanent_award' if period is None else 'core_normal_period_award'
        specs.append({'family': family, 'key': reward_key(save_id, reward_id, period),
                      'input': {'save_id': save_id, **identity},
                      'result': {'items': rows}})
    if not specs or sorted(total.items()) != [(row['id'], row['num']) for row in items]:
        raise ValueError('core-normal-receipt-awards')
    return specs
