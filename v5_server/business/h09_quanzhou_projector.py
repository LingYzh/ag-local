"""SQLite role-transaction projector for Quanzhou's four native providers."""

from copy import deepcopy
from hashlib import sha256
import json

from . import h09_quanzhou as engine
from . import h09_quanzhou_data as data

KIND = 'quanzhou_v1'
RPC_SPECS = {}  # The Quanzhou adapter handles its native requests.
TRANSACTION_KINDS = frozenset({KIND})
PROVIDER_COMMAND = 79601
REPLAY_KEY = -92
PROVIDER_COMMANDS = (79601, 28801, 28837, 86035)
DEPENDENCY_PROVIDER_COMMANDS = (11001, 12009, 15009, 17009)
NO_TASK_EFFECT = True
RENDER_LAST = True
RULES_DOCUMENT = {
    'contract_sha256': data.CONTRACT_SHA256,
    'provider_commands': PROVIDER_COMMANDS,
    'replay_key': REPLAY_KEY,
    'transaction_kind': KIND,
    'dependencies': DEPENDENCY_PROVIDER_COMMANDS,
    'no_task_effect': NO_TASK_EFFECT,
    'render_last': RENDER_LAST,
    'economic_effects': 'permanent quest claims and sea first clears use SQLite receipts',
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(',', ':'), ensure_ascii=True,
).encode('ascii')).hexdigest()


def _fail(code):
    raise ValueError('quanzhou-' + code)


def allowed_targets(values):
    if type(values) is not dict:
        _fail('values-invalid')
    return {KIND: {data.ACTIVITY_ID}}


def _save_id(values):
    context = values.get(REPLAY_KEY)
    if (type(context) is not dict or set(context) != {'version', 'save_id'}
            or type(context.get('version')) is not int or context['version'] != 1):
        _fail('context-invalid')
    return context['save_id']


def provider_seed(values):
    return {command: deepcopy(values.get(command, default)) for command, default in (
        (79601, {'activity_id': data.ACTIVITY_ID, 'stage_list': []}),
        (28801, {'quest_list': []}),
        (28837, {'sys_id_list': []}),
        (86035, {'data': {'affix': [], 'stage_id_list': []}}),
    )}


def validate_intent(transaction):
    if (type(transaction) is not dict or set(transaction) != {
            'kind', 'target_id', 'items', 'timestamp', 'request'}
            or transaction.get('kind') != KIND
            or transaction.get('target_id') != data.ACTIVITY_ID
            or transaction.get('items') != []
            or type(transaction.get('request')) is not dict
            or set(transaction['request']) != {'intent'}):
        _fail('transaction-invalid')
    event = engine.validate_intent(transaction['request']['intent'])
    if event['timestamp'] != transaction['timestamp']:
        _fail('transaction-time-invalid')
    return event


class Projector:
    def __init__(self, values):
        _save_id(values)
        self._state = None
        self._effects = {}
        self._changed = False
        self.validate_current()

    def current(self, values, *, user_level=1):
        if self._state is None:
            state = engine.adopt_state(_save_id(values), provider_seed(values))
        else:
            state = engine.validate_state(self._state)
        state = deepcopy(state)
        engine._advance(state, user_level)
        engine._update_skills(state)
        return engine.validate_state(state)

    def validate_current(self):
        if self._state is not None:
            self._state = engine.validate_state(self._state)
        if type(self._effects) is not dict or type(self._changed) is not bool:
            _fail('projector-invalid')
        if self._state is not None and type(self._effects) is not dict:
            _fail('effects-invalid')
        if len(engine.canonical_json(vars(self))) > 192 * 1024:
            _fail('state-too-large')

    def validate_intent(self, transaction):
        return validate_intent(transaction)

    def _apply(self, transaction, own, values, balances, sources):
        event = self.validate_intent(transaction)
        if (type(own) is not dict or type(values) is not dict or type(balances) is not dict
                or type(sources) is not dict or balances is sources):
            _fail('economic-context-invalid')
        before = self.current(values, user_level=_user_level(values))
        after, raw = engine.apply_intent(before, event, user_level=_user_level(values))
        next_own = deepcopy(own)
        next_balances, next_sources = dict(balances), dict(sources)
        reward_list = deepcopy(raw['reward_list'])
        if reward_list:
            from .h08_item_grants import grant_rewards, wallet_provider
            granted = grant_rewards(next_own, values, reward_list, event['timestamp'])
            if granted.provider_updates or granted.notifications:
                _fail('unexpected-reward-route')
            next_own = granted.own
            for item_id, amount in granted.wallet_rewards.items():
                source = wallet_provider(item_id)
                if source not in (15009, 17009) or (
                        item_id in next_sources and next_sources[item_id] != source):
                    _fail('wallet-source-invalid')
                maximum = 0x7FFFFFFF if source == 15009 else engine.UINT32_MAX
                current = next_balances.get(item_id, 0)
                if type(current) is not int or current < 0 or current > maximum - amount:
                    _fail('wallet-overflow')
                next_balances[item_id] = current + amount
                next_sources[item_id] = source
        effects = deepcopy(raw)
        effects['reward_list'] = reward_list
        trial = deepcopy(self)
        trial._state = after
        trial._effects = effects
        trial._changed = before != after
        trial.validate_current()
        return trial, next_own, next_balances, next_sources, reward_list

    def preview(self, transaction, own, values, balances, sources):
        return self._apply(transaction, own, values, balances, sources)

    def apply(self, transaction, own, values, balances, sources):
        trial, next_own, next_balances, next_sources, rewards = self._apply(
            transaction, own, values, balances, sources)
        own.clear(); own.update(next_own)
        balances.clear(); balances.update(next_balances)
        sources.clear(); sources.update(next_sources)
        self.__dict__.update(trial.__dict__)
        return deepcopy(rewards)

    def private_response_dto(self):
        self.validate_current()
        return {'effects': deepcopy(self._effects), 'changed': self._changed,
                'state': deepcopy(self._state)}

    def private_state_dto(self):
        self.validate_current()
        return deepcopy(self._state)

    def render_into(self, values, commands=None, *, source=None):
        if type(values) is not dict:
            _fail('render-values-invalid')
        selected = set(PROVIDER_COMMANDS if commands is None else commands)
        if selected.intersection(PROVIDER_COMMANDS):
            providers = values if source is None else {**source, **values}
            state = self.current(providers, user_level=_user_level(providers))
            rendered = engine.render(state, providers)
            for command in selected.intersection(PROVIDER_COMMANDS):
                values[command] = deepcopy(rendered[command])
        return values

    def replay_into(self, values):
        if type(values) is not dict:
            _fail('replay-values-invalid')
        if self._state is not None:
            rendered = engine.render(self.current(values, user_level=_user_level(values)), values)
            for command in PROVIDER_COMMANDS:
                values[command] = rendered[command]
        return values


def _user_level(values):
    provider = values.get(12009)
    level = provider.get('user_level') if type(provider) is dict else None
    return level if type(level) is int and level >= 1 else 1


def make_intent(projector, action, body, timestamp, values):
    level = _user_level(values)
    state = projector.current(values, user_level=level)
    event = engine.prepare_intent(state, action, body, timestamp)
    tx = {'kind': KIND, 'target_id': data.ACTIVITY_ID, 'items': [],
          'timestamp': timestamp, 'request': {'intent': event}}
    projector.validate_intent(tx)
    return tx


__all__ = ['KIND', 'TRANSACTION_KINDS', 'PROVIDER_COMMAND', 'REPLAY_KEY',
    'PROVIDER_COMMANDS', 'DEPENDENCY_PROVIDER_COMMANDS', 'NO_TASK_EFFECT',
    'RENDER_LAST', 'Projector', 'allowed_targets', 'provider_seed',
    'validate_intent', 'make_intent']
