"""Derive permanent Quanzhou reward receipts from replayed state transitions."""
from .h09_polyhedron_receipts import _same
from . import h09_quanzhou as engine
from . import h09_quanzhou_projector as mode


def receipt_specs(transaction, proof, event_result):
    mode.validate_intent(transaction)
    if (type(proof) is not dict or not _same(proof.get('transaction'), transaction)
            or type(proof.get('before_projector')) is not mode.Projector
            or type(proof.get('after_projector')) is not mode.Projector
            or type(proof.get('values')) is not dict):
        raise ValueError('quanzhou-proof-invalid')
    values = proof['values']
    required = (
        'quanzhou_before_own', 'quanzhou_before_balances', 'quanzhou_before_sources',
        'quanzhou_after_own', 'quanzhou_after_balances', 'quanzhou_after_sources',
    )
    if any(type(values.get(name)) is not dict for name in required):
        raise ValueError('quanzhou-economic-proof-missing')
    before = proof['before_projector']
    before_state = before.current(values, user_level=mode._user_level(values))
    trial, own_after, balances_after, sources_after, rewards = before.preview(
        transaction, values['quanzhou_before_own'], values,
        values['quanzhou_before_balances'], values['quanzhou_before_sources'],
    )
    if (not _same(trial.__dict__, proof['after_projector'].__dict__)
            or not _same(own_after, values['quanzhou_after_own'])
            or not _same(balances_after, values['quanzhou_after_balances'])
            or not _same(sources_after, values['quanzhou_after_sources'])
            or not _same(rewards, event_result)):
        raise ValueError('quanzhou-transition-proof-mismatch')

    event = transaction['request']['intent']
    action, body = event['action'], event['body']
    after_state = trial.private_state_dto()
    specs = []
    if action == engine.ACTION_CLAIM_MAIN:
        main_ids = [main_id for main_id in body['main_ids']
                    if before_state['mains'][main_id]['status'] != 9
                    and after_state['mains'][main_id]['status'] == 9]
        if main_ids:
            specs.append({'family': 'quanzhou_main_claim',
                'key': ['quanzhou-main-v1', event['save_id'], main_ids],
                'input': {'save_id': event['save_id'], 'main_ids': main_ids,
                          'activity_id': transaction['target_id']},
                'result': {'items': rewards}})
    elif action == engine.ACTION_BATTLE_SETTLE:
        identity = body['identity']
        sea_id = identity['dest']
        if (body['outcome'] == 1 and identity['kind'] == 84
                and sea_id not in before_state['sea_completed']
                and sea_id in after_state['sea_completed']):
            items = [{'id': item, 'num': amount} for item, amount in engine._sea_rewards(sea_id)]
            specs.append({'family': 'quanzhou_sea_first',
                'key': ['quanzhou-sea-first-v1', event['save_id'], sea_id],
                'input': {'save_id': event['save_id'], 'sea_id': sea_id,
                          'stage_id': identity['stage'], 'battle_id': identity['bid']},
                'result': {'items': items}})
    return specs


__all__ = ['receipt_specs']
