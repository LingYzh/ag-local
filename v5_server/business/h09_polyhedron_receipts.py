"""Typed polyhedron proof verification, consumed by the sole receipt extractor.

No database writes occur here.  Every spec comes from deterministically
recomputing the exact accepted role transition and its actual economic result.
"""
from copy import deepcopy
import json

from v5_server.business import h09_polyhedron_projector as mode


def _fail(code):
    raise ValueError('polyhedron-proof-' + code)


def _same(left, right):
    try:
        return json.dumps(left, sort_keys=True, separators=(',', ':'), allow_nan=False) == \
            json.dumps(right, sort_keys=True, separators=(',', ':'), allow_nan=False)
    except (TypeError, ValueError, RecursionError):
        _fail('shape-invalid')


def receipt_specs(transaction, proof, event_result):
    """Return finite {family,key,input,result} specs for one exact role fact."""
    mode.validate_intent(transaction)
    if (type(proof) is not dict or not _same(proof.get('transaction'), transaction)
            or type(proof.get('before_projector')) is not mode.Projector
            or type(proof.get('after_projector')) is not mode.Projector
            or type(proof.get('values')) is not dict):
        _fail('typed-transition-invalid')
    values = proof['values']
    if any(type(values.get(key)) is not dict for key in
           ('polyhedron_before_own', 'polyhedron_before_balances', 'polyhedron_before_sources')):
        _fail('economic-context-missing')
    before, after = proof['before_projector'], proof['after_projector']
    own = values['polyhedron_before_own']
    balances, sources = values['polyhedron_before_balances'], values['polyhedron_before_sources']
    expected, _, _ = before.preview(transaction, own, values, balances, sources)
    if not _same(expected.__dict__, after.__dict__):
        _fail('transition-mismatch')
    effects = expected._effects
    if not _same(effects['items'], event_result):
        _fail('economic-result-mismatch')
    state = expected._state
    action = transaction['request']['intent']['action']
    claims = effects['receipts']
    if type(claims) is not list:
        _fail('claims-invalid')
    specs = []
    for claim in claims:
        if type(claim) is not list or not claim:
            _fail('claim-invalid')
        family = claim[0]
        if family == 'polyhedron_run':
            run = state['run']
            if (len(claim) != 2 or type(claim[1]) is not int or type(run) is not dict
                    or claim[1] != run['run_id'] or run['state'] != 3
                    or run['settled'] is not True or action not in ('battle_result', 'reward', 'abandon')
                    or len(claims) != 1 or type(state['end_info']) is not dict):
                _fail('run-identity-invalid')
            specs.append({'family': family, 'key': deepcopy(claim),
                'input': {'save_id': state['save_id'], 'activity_id': state['activity_id'],
                          'run_id': run['run_id'], 'action': action},
                'result': {'items': deepcopy(event_result), 'end_info': deepcopy(state['end_info'])}})
        elif family == 'polyhedron_week':
            if (len(claim) != 3 or type(claim[1]) is not int or claim[1] != state['period_start']
                    or type(claim[2]) is not int or not 1 <= claim[2] <= 20
                    or claim[2] not in state['claims'] or state['claims_known'] is not True
                    or action != 'claim'):
                _fail('week-identity-invalid')
            items = [{'id': ident, 'num': amount}
                     for ident, amount in mode.rules.POLICY_REWARDS[claim[2]]]
            specs.append({'family': family, 'key': deepcopy(claim),
                'input': {'save_id': state['save_id'], 'period_start': claim[1], 'level': claim[2]},
                'result': {'items': items}})
        else:
            _fail('claim-family-invalid')
    if len({tuple(spec['key']) for spec in specs}) != len(specs):
        _fail('duplicate-key')
    if effects['items'] and not specs:
        _fail('reward-without-claim')
    return specs
