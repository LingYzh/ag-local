"""Persist ordinary Core compatibility through the original Role writer."""
from copy import deepcopy
from hashlib import sha256
import re
from uuid import UUID

from . import h09_core_normal as engine
from . import h09_core_verification_grants as grants
from .h09_sqlite_store import canonical

PROVIDER_COMMAND = 75009
TARGET_ID = PROVIDER_COMMAND
REPLAY_KEY = (PROVIDER_COMMAND, 'core-normal-v1')
KIND = 'core_normal_v1'
TRANSACTION_KINDS = frozenset({KIND})
RPC_SPECS = {}
NO_TASK_EFFECT = True
RENDER_LAST = True
TRANSIENT_PROVIDER_UPDATES = True
EXTRA_PROVIDER_COMMANDS = (32009,)
CONTEXT_KEY = -79
ACTIONS = frozenset({'rollover', 'begin', 'result', 'reset', 'select_affix', 'claim'})
_HASH = re.compile('[0-9a-f]{64}')


def digest(value):
    return sha256(canonical(value)).hexdigest()


RULES_SHA256 = digest({
    'version': 1, 'owner': list(REPLAY_KEY), 'engine': engine.RULES_SHA256,
    'grant_policy': grants.POLICY_SHA256, 'context': CONTEXT_KEY,
    'import': 'fresh factory only; captured provider stays read-only',
    'identity': 'separate begin/result and absolute-period or permanent claims',
})


def _require(condition, reason):
    if not condition:
        raise ValueError('core-normal-projector-' + reason)


def _uint(value, lower=0):
    return type(value) is int and lower <= value <= 0xffffffff


def _save_id(values):
    marker = values.get(CONTEXT_KEY)
    _require(type(marker) is dict and set(marker) == {'version', 'save_id'}
             and type(marker['version']) is int and marker['version'] == 1
             and type(marker['save_id']) is str, 'context')
    save_id = marker['save_id']
    try:
        parsed = UUID(save_id)
    except ValueError as error:
        raise ValueError('core-normal-projector-identity') from error
    _require(parsed.version == 4 and str(parsed) == save_id, 'identity')
    return save_id


def _facts(own, values, now):
    from .h08_battle_player import _owned_heroes

    level = values.get(12009, {}).get('user_level')
    _require(type(level) is int and 1 <= level <= 100, 'level')
    roster = _owned_heroes(own)
    allowed = sorted(ident for ident, hero in roster.items()
                     if type(hero.get('unlock')) is int and hero['unlock'] == 1)
    return {'version': 1, 'save_id': _save_id(values), 'now': now,
            'user_level': level, 'owned_hero_ids': allowed}


def _is_fresh(values):
    return values.get(0) == {'fresh_policy_version': 10} and PROVIDER_COMMAND not in values


def allowed_targets(values):
    return {KIND: {TARGET_ID} if type(values) is dict and _is_fresh(values) else set()}


def validate_intent(tx):
    _require(type(tx) is dict and set(tx) == {'kind', 'target_id', 'items', 'timestamp', 'request'}
             and tx['kind'] == KIND and type(tx['target_id']) is int and tx['target_id'] == TARGET_ID
             and _uint(tx['timestamp'], 1) and type(tx['items']) is list, 'intent')
    request = tx['request']
    _require(type(request) is dict and set(request) == {'action', 'body', 'before', 'after', 'effects'}
             and type(request['action']) is str and request['action'] in ACTIONS
             and type(request['body']) is dict
             and all(type(request[name]) is str and _HASH.fullmatch(request[name])
                     for name in ('before', 'after', 'effects')), 'request')
    items = tx['items']
    _require(len(items) <= len(grants.CORE_REWARD_ITEM_IDS)
             and all(type(row) is dict and set(row) == {'id', 'num'}
                     and _uint(row['id'], 1) and row['id'] in grants.CORE_REWARD_ITEM_IDS
                     and _uint(row['num'], 1) for row in items), 'items')
    ids = [row['id'] for row in items]
    _require(ids == sorted(set(ids)) and (request['action'] == 'claim') == bool(items), 'award-shape')


def accepted_alpha_difficulty(tx, projector):
    """Expose the proved Alpha fact from the current settlement transition."""
    validate_intent(tx)
    request = tx['request']
    if request['action'] != 'result':
        return None
    _require(type(projector) is Projector and type(projector._state) is dict
             and type(projector._effects) is dict, 'result-owner')
    state = engine.validate_state(projector._state)
    effects = projector._effects
    effect = effects.get('engine_effect')
    _require(request['after'] == digest(state) and request['effects'] == digest(effects)
             and type(effect) is dict and effect.get('changed') is True, 'result-evidence')
    result = state['last_resolution']
    body = request['body']
    _require(type(result) is dict and all(result[field] == body.get(field)
             for field in ('battle_id', 'outcome', 'elapsed_ms'))
             and effect.get('c495_difficulty') == result['c495_difficulty'], 'result-fact')
    return result['c495_difficulty']


class Projector:
    PROVIDER_COMMAND = PROVIDER_COMMAND
    RENDER_LAST = RENDER_LAST

    def __init__(self, values):
        self._fresh = _is_fresh(values)
        self._provider = deepcopy(values.get(PROVIDER_COMMAND))
        self._state = None
        self._effects = {}

    def current(self, values, now):
        save_id = _save_id(values)
        if self._state is None:
            _require(self._fresh and self._provider is None, 'unmigrated-save')
            return engine.initial_state(save_id, now)
        state = engine.validate_state(self._state)
        _require(state['save_id'] == save_id, 'save-mismatch')
        return state

    def render_into(self, values):
        if self._state is not None:
            values[PROVIDER_COMMAND] = engine.render(self._state)
        elif self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values

    replay_into = render_into

    def discard_provider_updates(self):
        self.__dict__.pop('_provider_updates', None)

    def _evaluate(self, action, body, now, own, values, balances, sources):
        state = self.current(values, now)
        context = _facts(own, values, now)
        after, effect = engine.apply(state, action, body, context)
        items = sorted(effect['configured_rewards'], key=lambda row: row['id'])
        after_balances, after_sources = dict(balances), dict(sources)
        updates, notes = {}, []
        if items:
            award = grants.grant_rewards(own, values, items, now)
            _require(award.own == own and not set(award.provider_updates) - set(EXTRA_PROVIDER_COMMANDS),
                     'reward-owner')
            updates, notes = award.provider_updates, award.notifications
            for ident, amount in award.wallet_rewards.items():
                source = award.wallet_sources[ident]
                _require(source in (15009, 17009)
                         and (ident not in after_sources or after_sources[ident] == source), 'wallet-route')
                count = after_balances.get(ident, 0) + amount
                _require(0 <= count <= (0x7fffffff if source == 15009 else 0xffffffff), 'wallet-limit')
                after_balances[ident], after_sources[ident] = count, source
        effects = {'engine_effect': effect, 'notifications': [list(note) for note in notes],
                   'items': items, 'claim_rewards': deepcopy(items),
                   'updates': {str(cmd): digest(provider) for cmd, provider in updates.items()}}
        return state, after, effects, after_balances, after_sources, updates

    def make_intent(self, action, body, now, own, values, balances, sources):
        before, after, effects, _balances, _sources, _updates = self._evaluate(
            action, body, now, own, values, balances, sources)
        if not effects['engine_effect']['changed']:
            return None
        tx = {'kind': KIND, 'target_id': TARGET_ID, 'items': effects['items'], 'timestamp': now,
              'request': {'action': action, 'body': deepcopy(body), 'before': digest(before),
                          'after': digest(after), 'effects': digest(effects)}}
        validate_intent(tx)
        return tx

    def apply(self, tx, own, values, balances, sources):
        validate_intent(tx)
        request = tx['request']
        before, after, effects, new_balances, new_sources, updates = self._evaluate(
            request['action'], request['body'], tx['timestamp'], own, values, balances, sources)
        _require(effects['engine_effect']['changed'] and tx['items'] == effects['items']
                 and request['before'] == digest(before) and request['after'] == digest(after)
                 and request['effects'] == digest(effects), 'transition-mismatch')
        self._state, self._effects = after, effects
        if updates:
            self._provider_updates = updates
        balances.update(new_balances)
        sources.update(new_sources)
        return deepcopy(effects['items'])
