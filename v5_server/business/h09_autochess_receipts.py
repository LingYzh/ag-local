"""Derive SQLite receipt keys from replayed SummerPub state and item grants."""
from copy import deepcopy

from .h09_polyhedron_receipts import _same
from . import h09_autochess_projector as mode


def receipt_specs(transaction, proof, event_result):
    mode.validate_intent(transaction)
    if (type(proof) is not dict or not _same(proof.get('transaction'), transaction)
            or type(proof.get('before_projector')) is not mode.Projector
            or type(proof.get('after_projector')) is not mode.Projector
            or type(proof.get('values')) is not dict):
        raise ValueError('autochess-proof-invalid')
    values = proof['values']
    for state in ('before_balances', 'before_sources', 'after_balances', 'after_sources'):
        if type(values.get('autochess_' + state)) is not dict:
            raise ValueError('autochess-wallet-proof-missing')
    balances = dict(values['autochess_before_balances'])
    sources = dict(values['autochess_before_sources'])
    trial = deepcopy(proof['before_projector'])
    rewards = trial.apply(transaction, {}, values, balances, sources)
    if (not _same(trial.__dict__, proof['after_projector'].__dict__) or not _same(rewards, event_result)
            or not _same(balances, values['autochess_after_balances'])
            or not _same(sources, values['autochess_after_sources'])):
        raise ValueError('autochess-proof-mismatch')
    event = transaction['request']
    activity = transaction['target_id']
    receipts = []
    if trial._first is not None:
        receipts.append({'family': 'autochess_first',
                         'key': ['autochess-first-v1', activity, trial._first],
                         'input': {'activity_id': activity, 'level': trial._first},
                         'result': {'items': rewards}})
    return receipts
