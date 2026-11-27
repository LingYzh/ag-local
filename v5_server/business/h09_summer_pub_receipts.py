"""Derive SQLite receipt keys from replayed SummerPub state and item grants."""
from copy import deepcopy

from .h09_polyhedron_receipts import _same
from . import h09_summer_pub_projector as mode


def receipt_specs(transaction, proof, event_result):
    mode.validate_intent(transaction)
    if (type(proof) is not dict or not _same(proof.get('transaction'), transaction)
            or type(proof.get('before_projector')) is not mode.Projector
            or type(proof.get('after_projector')) is not mode.Projector
            or type(proof.get('values')) is not dict):
        raise ValueError('summer-pub-proof-invalid')
    values = proof['values']
    for state in ('before_balances', 'before_sources', 'after_balances', 'after_sources'):
        if type(values.get('summer_pub_' + state)) is not dict:
            raise ValueError('summer-pub-wallet-proof-missing')
    balances = dict(values['summer_pub_before_balances'])
    sources = dict(values['summer_pub_before_sources'])
    trial = deepcopy(proof['before_projector'])
    rewards = trial.apply(transaction, {}, values, balances, sources)
    if (not _same(trial.__dict__, proof['after_projector'].__dict__) or not _same(rewards, event_result)
            or not _same(balances, values['summer_pub_after_balances'])
            or not _same(sources, values['summer_pub_after_sources'])):
        raise ValueError('summer-pub-proof-mismatch')
    event = transaction['request']
    activity = transaction['target_id']
    receipts = []
    if 'battle_id' in event:
        receipts.append({'family': 'summer_pub_battle',
                         'key': ['summer-pub-battle-v1', activity, event['battle_id']],
                         'input': event, 'result': {'result': event['result'], 'dest': event['dest']}})
    if trial._first_clear is not None:
        receipts.append({'family': 'summer_pub_first',
                         'key': ['summer-pub-first-v1', activity, trial._first_clear],
                         'input': {'activity_id': activity, 'level': trial._first_clear},
                         'result': {'items': rewards}})
    return receipts
