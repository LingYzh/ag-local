"""Role projection and atomic receipts for Core Challenge results and claims."""
from copy import deepcopy
import re

from . import h09_core_challenge as engine
from . import h09_core_verification_conditions as conditions
from . import h09_core_verification_data as catalog
from . import h09_core_verification_grants as grants
from .h09_core_challenge_scope import _canonical_save_id
from .h09_core_normal_projector import digest

PROVIDER_COMMAND = 89013
REPLAY_KEY = (PROVIDER_COMMAND, 'core-challenge-v1')
PROVIDER_COMMANDS = engine.PUSH_COMMANDS
CONTEXT_KEY = -81
KIND = 'core_challenge_v1'
TRANSACTION_KINDS = frozenset({KIND})
RPC_SPECS = {}
NO_TASK_EFFECT = True
AWARD_SOURCES = {1: 15009, 2: 15009, 40603: 17009}
RULES_SHA256 = digest({
    'owner': list(REPLAY_KEY), 'catalog': catalog.DATA_SHA256,
    'conditions': conditions.RULES_SHA256, 'grants': grants.POLICY_SHA256,
    'version': 3, 'policy': 'scoped team settlement, APC timed scores with native modifiers and conditions',
    'season_tip': 'once per child activity absolute start, read on native positive acknowledgement',
})


def context(save_id):
    return {'version': 1, 'save_id': _canonical_save_id(save_id)}


def allowed_targets(values):
    return {KIND: {PROVIDER_COMMAND}}


def validate_intent(tx):
    require = engine.require
    require(type(tx) is dict and set(tx) == {'kind', 'target_id', 'timestamp', 'items', 'request'}
            and tx['kind'] == KIND and type(tx['target_id']) is int and tx['target_id'] == PROVIDER_COMMAND
            and engine.uint(tx['timestamp'], 1) and type(tx['items']) is list, 'intent')
    request = tx['request']
    require(type(request) is dict and set(request) == {'action', 'body', 'before', 'after', 'effects'}
            and request['action'] in engine.ACTIONS and type(request['body']) is dict
            and all(type(request[key]) is str and re.fullmatch('[0-9a-f]{64}', request[key])
                    for key in ('before', 'after', 'effects')), 'intent-request')
    items = tx['items']
    require(bool(items) == (request['action'] in ('claim', 'award'))
            and all(type(row) is dict and set(row) == {'id', 'num'} and type(row['id']) is int
                    and row['id'] in AWARD_SOURCES and engine.uint(row['num'], 1) for row in items), 'intent-items')
    ids = [row['id'] for row in items]
    require(ids == sorted(set(ids)) and (request['action'] != 'claim' or ids == [1]), 'intent-item-ids')


def battle_key(save_id, battle_id):
    return ['core-cl-result-v1', save_id, battle_id]


class Projector:
    def __init__(self, values):
        self._state = {}
        self._effects = {}

    def render_into(self, values):
        # Four separate push messages are assembled by the activity adapter.
        return values

    replay_into = render_into

    def _evaluate(self, action, body, now, own, values, balances, sources):
        marker = values.get(CONTEXT_KEY)
        engine.require(type(marker) is dict and type(marker.get('save_id')) is str
                       and marker == context(marker['save_id']), 'context')
        save_id = marker['save_id']
        after, effect = engine.apply(self._state, action, body, save_id=save_id,
                                     activity_provider=values.get(11001), now=now,
                                     existing_badges=engine.badge_times(values.get(89021)) if action == 'settle' else None)
        engine.verify_legacy(values, effect['window'])
        new_balances, new_sources = dict(balances), dict(sources)
        items = effect['items']
        if items:
            award = grants.grant_rewards(own, values, items, now)
            expected = {row['id']: row['num'] for row in items}
            engine.require(award.own == own and not award.provider_updates and not award.notifications
                           and award.wallet_rewards == expected
                           and award.wallet_sources == {ident: AWARD_SOURCES[ident] for ident in expected},
                           'wallet-route')
            for ident, amount in expected.items():
                source = award.wallet_sources[ident]
                count = balances.get(ident, 0) + amount
                limit = 0x7fffffff if source == 15009 else 0xffffffff
                engine.require(sources.get(ident, source) == source and engine.uint(count, 1, limit), 'wallet-limit')
                new_balances[ident], new_sources[ident] = count, source
        return after, effect, new_balances, new_sources

    def make_intent(self, action, body, now, own, values, balances, sources):
        after, effect, _, _ = self._evaluate(action, body, now, own, values, balances, sources)
        if action in ('reset', 'select_affixes', 'season_tip') and after == self._state:
            return None
        tx = {'kind': KIND, 'target_id': PROVIDER_COMMAND, 'timestamp': now, 'items': effect['items'],
              'request': {'action': action, 'body': deepcopy(body), 'before': digest(self._state),
                          'after': digest(after), 'effects': digest(effect)}}
        validate_intent(tx)
        return tx

    def apply(self, tx, own, values, balances, sources):
        validate_intent(tx)
        request = tx['request']
        after, effect, new_balances, new_sources = self._evaluate(
            request['action'], request['body'], tx['timestamp'], own, values, balances, sources)
        engine.require(tx['items'] == effect['items'] and request['before'] == digest(self._state)
                       and request['after'] == digest(after) and request['effects'] == digest(effect),
                       'transition-mismatch')
        self._state, self._effects = after, effect
        balances.update(new_balances)
        sources.update(new_sources)
        return deepcopy(effect['items'])


def receipt_specs(tx, proof, confirmed_items):
    engine.require(type(proof) is dict and proof.get('transaction') == tx
                   and type(proof.get('before_projector')) is Projector
                   and type(proof.get('after_projector')) is Projector, 'receipt-proof')
    before = deepcopy(proof['before_projector'])
    actual = proof['after_projector']
    values = proof['values']
    balances, sources = dict(values['cl_before_balances']), dict(values['cl_before_sources'])
    items = before.apply(tx, values['cl_own'], values, balances, sources)
    engine.require(vars(before) == vars(actual) and items == confirmed_items
                   and balances == values['cl_after_balances'] and sources == values['cl_after_sources'],
                   'receipt-transition')
    save_id = values[CONTEXT_KEY]['save_id']
    body = tx['request']['body']
    if tx['request']['action'] in ('result', 'settle'):
        receipts = [{'family': 'core_challenge_battle_result', 'key': battle_key(save_id, body['battle_id']),
                     'input': {'request': body, 'window': before._effects['window']}, 'result': {'items': []}}]
        for badge in before._effects.get('badges', []):
            receipts.append({'family': 'core_challenge_badge',
                             'key': ['core-cl-badge-v1', save_id, badge['illustrated_id']],
                             'input': {'window': before._effects['window'], 'battle_id': body['battle_id']},
                             'result': badge})
        return receipts
    return [{'family': ('core_challenge_clear_award' if award['condition_type'] == 11304
                        else 'core_challenge_condition_award'), 'key': award['receipt_identity'],
             'input': {'window': before._effects['window'], 'task_id': award['task_id']},
             'result': {'items': [{'id': ident, 'num': amount} for ident, amount in award['reward']]}}
            for award in before._effects['awards']]
