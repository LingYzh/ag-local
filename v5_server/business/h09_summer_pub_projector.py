"""Apply fixed-client SummerPub events and their first-clear grants in role replay."""
from copy import deepcopy
from hashlib import sha256
import json

from . import h09_summer_pub as game
from .h09_summer_pub_data import APC_CONTRACT_SHA256, PC_BUNDLE_SHA256

PROVIDER_COMMAND = 89011
REPLAY_KEY = (PROVIDER_COMMAND, 'summer-pub-v1')
TRANSACTION_KINDS = frozenset({'summer_pub_v1'})
DEPENDENCY_PROVIDER_COMMANDS = (17009, 28001, 11001)
EXTRA_PROVIDER_COMMANDS = ()
RPC_SPECS = {}
NO_TASK_EFFECT = False
RENDER_LAST = True
RULES_DOCUMENT = {'version': 1, 'provider': PROVIDER_COMMAND, 'bundle': PC_BUNDLE_SHA256,
                  'upstream': APC_CONTRACT_SHA256, 'commands': sorted(game.REQUEST_FIELDS),
                  'first_clear': 'activity and level', 'battle': 'authenticated game ticket'}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
                                 separators=(',', ':')).encode('ascii')).hexdigest()


def allowed_targets(values):
    return {'summer_pub_v1': {game.ACTIVITY_ID}}


def validate_intent(tx):
    if (type(tx) is not dict or set(tx) != {'kind', 'target_id', 'items', 'timestamp', 'request'}
            or tx['kind'] not in TRANSACTION_KINDS or type(tx['target_id']) is not int
            or tx['target_id'] != game.ACTIVITY_ID or tx['items'] != []
            or type(tx['timestamp']) is not int or not 0 < tx['timestamp'] <= 0xffffffff):
        raise game.SummerPubError('summer-pub-intent-invalid')
    event = tx['request']
    if type(event) is not dict:
        raise game.SummerPubError('summer-pub-event-invalid')
    if set(event) == {'command', 'body'} and type(event['command']) is int:
        if event['command'] in game.REQUEST_FIELDS and type(event['body']) is dict:
            return
    if set(event) == {'battle_id', 'dest', 'activity_id', 'result', 'story'}:
        if (type(event['battle_id']) is int and 0 < event['battle_id'] < 2**64
                and type(event['story']) is bool):
            return
    raise game.SummerPubError('summer-pub-event-invalid')


validate_transaction = validate_intent


class Projector:
    PROVIDER_COMMAND = PROVIDER_COMMAND
    REPLAY_KEY = REPLAY_KEY
    RENDER_LAST = True

    def __init__(self, values):
        self._provider = deepcopy(values.get(PROVIDER_COMMAND, {'time_state': 1}))
        game.validate_provider(self._provider)
        self._first_clear = None

    def apply(self, transaction, own, values, balances, sources):
        from .h08_item_grants import wallet_provider

        validate_intent(transaction)
        event = transaction['request']
        if 'command' in event:
            transition = game.transition(self._provider, event['command'], event['body'])
        else:
            transition = game.finish_battle(self._provider, event['dest'], event['activity_id'],
                                            event['result'], story=event['story'])
        rewards = [{'id': item, 'num': amount} for item, amount in transition.rewards]
        changed = {}
        for row in rewards:
            item = row['id']
            provider = wallet_provider(item)
            balance = balances.get(item, 0)
            if (provider != 17009 or sources.get(item, provider) != provider
                    or type(balance) is not int or not 0 <= balance <= 0xffffffff):
                raise game.SummerPubError('summer-pub-reward-wallet-invalid')
            updated = changed.get(item, balance) + row['num']
            if updated > 0xffffffff:
                raise game.SummerPubError('summer-pub-reward-wallet-overflow')
            changed[item] = updated
        balances.update(changed)
        sources.update(dict.fromkeys(changed, 17009))
        self._provider = transition.provider
        self._first_clear = transition.first_clear
        return rewards

    def private_response_dto(self):
        return {'provider': deepcopy(self._provider), 'first_clear': self._first_clear}

    def render_into(self, values):
        values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values

    def replay_into(self, values):
        values[PROVIDER_COMMAND] = self._provider
        return values
