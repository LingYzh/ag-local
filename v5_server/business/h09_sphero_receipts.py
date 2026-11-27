"""SQLite receipt derivation for the verified one-stage Sphero slice."""
from copy import deepcopy
from hashlib import sha256
import json

from . import h09_sphero_projector as mode
from . import h09_sphero_data as data


def _same(left, right):
    return left == right


def receipt_specs(transaction, proof, event_result):
    mode.validate_transaction(transaction)
    if (type(proof) is not dict
            or type(proof.get('before_projector')) is not mode.Projector
            or type(proof.get('after_projector')) is not mode.Projector):
        raise ValueError('sphero-proof-invalid')
    before = proof['before_projector']
    after = proof['after_projector']
    request = transaction['request']
    values = proof.get('values')
    if (type(values) is not dict or any(type(values.get('sphero_' + name)) is not dict
            for name in ('before_balances', 'before_sources', 'after_balances', 'after_sources'))):
        raise ValueError('sphero-wallet-proof-missing')
    trial = deepcopy(before)
    own = deepcopy(values.get('sphero_before_own', {}))
    gear_values = {}
    if values.get('sphero_before_equipment') is not None:
        gear_values[13009] = deepcopy(values['sphero_before_equipment'])
    balances = dict(values['sphero_before_balances'])
    sources = dict(values['sphero_before_sources'])
    rewards = trial.apply(transaction, own, gear_values, balances, sources)
    trial_equipment = trial._provider_updates.get(13009, gear_values.get(13009))
    trial.discard_provider_updates()
    trial_state = dict(trial.__dict__)
    after_state = dict(after.__dict__)
    trial_state.pop('_provider_updates', None)
    after_state.pop('_provider_updates', None)
    if trial_state != after_state:
        raise ValueError('sphero-proof-projector-mismatch:' + ','.join(
            key for key in trial_state if trial_state[key] != after_state.get(key)))
    if (not _same(rewards, event_result)
            or not _same(balances, values['sphero_after_balances'])
            or not _same(sources, values['sphero_after_sources'])
            or not _same(own, values.get('sphero_after_own', {}))
            or not _same(trial_equipment, values.get('sphero_after_equipment'))):
        raise ValueError('sphero-proof-side-effect-mismatch')
    activity = transaction['target_id']
    request = transaction['request']
    if transaction['kind'] == mode.SCHEDULE_KIND:
        body = request['schedule_info_list']
        digest = sha256(json.dumps(
            body, sort_keys=True, separators=(',', ':')).encode('ascii')).hexdigest()
        return [{'family': 'sphero_schedule',
                 'key': ['sphero-schedule-v1', activity, request['logical_day'], digest],
                 'input': body, 'result': {'schedule_list': after._schedules}}]
    if transaction['kind'] == mode.CLAIM_KIND:
        return [{'family': 'sphero_schedule_claim',
                 'key': ['sphero-schedule-claim-v1', activity, request['logical_day']],
                 'input': {'activity_id': activity, 'day': request['logical_day']},
                 'result': {'items': rewards}}]
    if transaction['kind'] in {mode.ENTRUST_KIND, mode.LEISURE_KIND, mode.STORY_READ_KIND}:
        # These native RPCs have no battle ticket or mutation id. Their input
        # and post-state are already replayed by the role ledger; no synthetic
        # client receipt is inferred from the request body.
        return []
    result = {'result': request['outcome'], 'dest': request['stage_id'],
              'items': deepcopy(event_result)}
    specs = [{'family': 'sphero_battle',
              'key': ['sphero-battle-v1', activity, request['battle_id']],
              'input': request, 'result': result}]
    if (rewards and request['stage_id'] in data.STORY_IDS
            and request['stage_id'] not in before._story):
        specs.append({'family': 'sphero_first',
                      'key': ['sphero-first-v1', activity, request['stage_id']],
                      'input': {'activity_id': activity, 'stage_id': request['stage_id']},
                      'result': {'items': rewards}})
    return specs


