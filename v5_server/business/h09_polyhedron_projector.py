"""Detached polyhedron projection for the existing role transaction coordinator.

This module does not register RPCs or write storage.  The coordinator must supply
the save identity, verify typed reward proofs and preflight every frame before
committing the returned candidate with its permanent receipts.
"""
from copy import deepcopy
from hashlib import sha256
import json

from v5_server.business import h09_polyhedron as engine
from v5_server.business import h09_polyhedron_rules as rules

PROVIDER_COMMAND = 18001
REPLAY_KEY = (18001, 'polyhedron-v1')
TRANSACTION_KINDS = frozenset({'polyhedron_v1'})
RPC_SPECS = {}  # The dedicated adapter owns p18/p66 transport.
DEPENDENCY_PROVIDER_COMMANDS = (15009, 17009)
EXTRA_PROVIDER_COMMANDS = ()
RENDER_LAST = True
NO_TASK_EFFECT = True  # Mode task consumers require their own typed transition hook.

_ACTIONS = frozenset(engine.RPC_ACTIONS.values()) | {
    'period', 'battle_enter', 'battle_result', 'clear_legacy'}
_STATE_FIELDS = frozenset({
    'activity_id', 'already_challenge_times', 'beacons', 'claims', 'claims_known',
    'cleared_difficulties', 'end_info', 'exp45', 'heroes', 'is_new', 'last_time',
    'legacy_provider', 'lifetime', 'next_run', 'period_start', 'reset_times',
    'revision', 'run', 'samples', 'save_id', 'terminal_exp', 'terminal_ids',
    'version'})
_EVENT_FIELDS = frozenset({'policy', 'save_id', 'revision', 'state_sha256',
                           'timestamp', 'action', 'body', 'random_tape'})
RULES_DOCUMENT = {
    'format': 1,
    'engine': rules.RULES_SHA256,
    'kind': 'polyhedron_v1',
    'context': 'server-only -18 save UUID4; never accepted from wire',
    'adoption': 'preserve exact 18001, actual 45/46; only policy10 knows empty initial claims',
    'wallet': '45/46 equal mode shadows before and after; only period sets 45=0',
    'external_wallet': 'validated role/claim mutations reconcile actual45/46 in the same CAS; no inferred mode wins or claims',
    'cost': 'unlock actual owned mode hero costs one actual item44',
    'permanent_rewards': 'typed run identity or UTC+8 Monday05 period/level; same role CAS',
    'old_redpoint': 'old polyhedron_redpoint facts retain their original meaning',
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
    separators=(',', ':')).encode('ascii')).hexdigest()


def _fail(code):
    raise ValueError('polyhedron-' + code)


def _context(values):
    value = values.get(-18) if type(values) is dict else None
    if (type(value) is not dict or set(value) != {'version', 'save_id'}
            or type(value['version']) is not int or value['version'] != 1):
        _fail('context-invalid')
    return engine._save_id(value['save_id'])


def _wallet_value(balances, sources, ident):
    from v5_server.business.h08_item_grants import wallet_provider
    expected = wallet_provider(ident)
    if (expected not in (15009, 17009) or type(balances) is not dict
            or type(sources) is not dict or balances is sources
            or ident in sources and sources[ident] != expected
            or ident in balances and sources.get(ident) != expected):
        _fail('wallet-source')
    value = balances.get(ident, 0)
    rules.uint(value, limit=0x7fffffff if expected == 15009 else 0xffffffff)
    return value


def _check_shadows(state, balances, sources):
    if any(_wallet_value(balances, sources, ident) != state[field]
           for ident, field in ((45, 'exp45'), (46, 'terminal_exp'))):
        _fail('wallet-shadow-mismatch')


def validate_intent(tx):
    if (type(tx) is not dict or set(tx) !=
            {'kind', 'target_id', 'items', 'timestamp', 'request'}
            or type(tx.get('kind')) is not str or tx['kind'] not in TRANSACTION_KINDS
            or type(tx.get('items')) is not list or tx['items']
            or type(tx.get('request')) is not dict
            or set(tx['request']) != {'intent'}):
        _fail('role-intent-invalid')
    rules.uint(tx['target_id'], positive=True)
    rules.uint(tx['timestamp'], positive=True)
    event = tx['request']['intent']
    if (type(event) is not dict or set(event) != _EVENT_FIELDS
            or event['policy'] != engine.POLICY or type(event['action']) is not str
            or event['action'] not in _ACTIONS or type(event['body']) is not dict
            or type(event['random_tape']) is not list or len(event['random_tape']) > 4096
            or type(event['timestamp']) is not int or event['timestamp'] != tx['timestamp']
            or type(event['state_sha256']) is not str or len(event['state_sha256']) != 64
            or any(ch not in '0123456789abcdef' for ch in event['state_sha256'])):
        _fail('role-intent-invalid')
    engine._save_id(event['save_id'])
    rules.uint(event['revision'], limit=engine.UINT64_MAX)


validate_transaction = validate_intent


def allowed_targets(values):
    provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
    activity = provider.get('activity_id') if type(provider) is dict else None
    if provider is None and type(values) is dict and values.get(0) == {'fresh_policy_version': 10}:
        activity = rules.DEFAULT_ACTIVITY_ID
    return {'polyhedron_v1': {activity} if type(activity) is int and
            0 < activity <= 0xffffffff else set()}


class Projector:
    PROVIDER_COMMAND = PROVIDER_COMMAND
    RENDER_LAST = RENDER_LAST

    def __init__(self, values):
        if type(values) is not dict:
            _fail('provider-unavailable')
        self._fresh = values.get(0) == {'fresh_policy_version': 10}
        provider = values.get(PROVIDER_COMMAND)
        if type(provider) is not dict and not (provider is None and self._fresh):
            _fail('provider-unavailable')
        self._provider = deepcopy(provider)
        self._state = None
        self._provider_updates = {}
        self._effects = {}
        self._changed = False

    def validate_current(self):
        state = self._state
        if state is None:
            return
        if (type(state) is not dict or set(state) != _STATE_FIELDS
                or type(state['version']) is not int or state['version'] != 1
                or type(state['claims_known']) is not bool):
            _fail('state-invalid')
        engine._save_id(state['save_id'])
        for key in ('revision', 'next_run'):
            rules.uint(state[key], positive=key == 'next_run', limit=engine.UINT64_MAX)
        for key in ('activity_id', 'last_time', 'period_start', 'exp45', 'terminal_exp',
                    'reset_times', 'already_challenge_times', 'is_new'):
            rules.uint(state[key], positive=key in ('activity_id', 'last_time'))
        if (type(state['claims']) is not list or len(state['claims']) > 20
                or any(type(x) is not int or not 1 <= x <= 20 for x in state['claims'])
                or len(set(state['claims'])) != len(state['claims'])
                or type(state['heroes']) is not dict or len(state['heroes']) > len(rules.HEROES)
                or type(state['lifetime']) is not dict or len(state['lifetime']) > 16):
            _fail('state-invalid')
        # The general state codec also enforces graph/depth bounds.  This mode
        # keeps only one finite run and finite catalog selections in its part.
        try:
            raw = json.dumps(state, ensure_ascii=True, separators=(',', ':'),
                             allow_nan=False).encode('ascii')
        except (TypeError, ValueError, RecursionError):
            _fail('state-invalid')
        if len(raw) > 1024 * 1024:
            _fail('state-size')

    def current(self, values, balances, sources, now, *, own=None):
        self.validate_current()
        save_id = _context(values)
        if self._state is None:
            if self._provider is None:
                if not self._fresh or type(own) is not dict or type(own.get('hero_info_list')) is not list:
                    _fail('fresh-ownership-context')
                heroes = [row['hero_base_info']['id'] for row in own['hero_info_list']
                    if type(row) is dict and row.get('unlock') == 1
                    and type(row.get('hero_base_info')) is dict
                    and type(row['hero_base_info'].get('id')) is int]
                state = engine.fresh_state(save_id, rules.DEFAULT_ACTIVITY_ID, heroes, now)
                state['exp45'] = _wallet_value(balances, sources, 45)
                state['terminal_exp'] = _wallet_value(balances, sources, 46)
            else:
                state = engine.from_legacy(save_id, self._provider,
                    {ident: _wallet_value(balances, sources, ident) for ident in (45, 46)}, now)
            # Policy10 has an explicit zero-claim seed; inherited captures do
            # not establish that unlisted claims have never been paid.
            state['claims_known'] = self._fresh
        else:
            state = deepcopy(self._state)
            if state['save_id'] != save_id:
                _fail('save-mismatch')
        _check_shadows(state, balances, sources)
        return state

    def _apply(self, tx, own, values, balances, sources):
        validate_intent(tx)
        if type(own) is not dict:
            _fail('owned-invalid')
        before = self.current(values, balances, sources, tx['timestamp'], own=own)
        if tx['target_id'] != before['activity_id']:
            _fail('activity-mismatch')
        event = tx['request']['intent']
        if event['action'] == 'unlock_hero':
            body = event['body']
            # Both fields are derived again from the authoritative projection;
            # a recorded intent cannot turn wire-supplied ownership into truth.
            owned = sorted(row['hero_base_info']['id'] for row in own.get('hero_info_list', [])
                if type(row) is dict and row.get('unlock') == 1
                and type(row.get('hero_base_info')) is dict
                and type(row['hero_base_info'].get('id')) is int)
            if (body.get('owned_heroes') != owned
                    or body.get('mapping_items') != _wallet_value(balances, sources, 44)):
                _fail('hero-evidence-mismatch')
        after, effects = engine.apply_intent(before, event)
        next_balances, next_sources = dict(balances), dict(sources)
        sets = effects.get('set_items', [])
        if sets:
            if event['action'] != 'period' or sets != [{'id': 45, 'num': 0}]:
                _fail('wallet-reset-invalid')
            next_balances[45], next_sources[45] = 0, 15009
        costs = effects.get('costs', [])
        if costs:
            if event['action'] != 'unlock_hero' or costs != [{'id': 44, 'num': 1}]:
                _fail('wallet-cost-invalid')
            amount = _wallet_value(next_balances, next_sources, 44)
            if amount < 1:
                _fail('coins-insufficient')
            next_balances[44], next_sources[44] = amount - 1, 15009
        from v5_server.business import h08_item_grants as grants
        from v5_server.business.h07_gear_rpc import preview_values_with_balances
        notes = deepcopy(effects['notifications'])
        updates = {}
        if effects['items']:
            projected = preview_values_with_balances(values, next_balances, next_sources)
            result = grants.grant_rewards(own, projected, effects['items'], tx['timestamp'])
            if result.own != own:
                _fail('unexpected-account-hero-grant')
            updates = result.provider_updates
            notes.extend(deepcopy(result.notifications))
            for ident, amount in result.wallet_rewards.items():
                current = _wallet_value(next_balances, next_sources, ident)
                source = grants.wallet_provider(ident)
                maximum = 0x7fffffff if source == 15009 else 0xffffffff
                if type(amount) is not int or amount < 0 or current > maximum - amount:
                    _fail('wallet-overflow')
                next_balances[ident], next_sources[ident] = current + amount, source
        _check_shadows(after, next_balances, next_sources)
        trial = deepcopy(self)
        trial._state = after
        trial._provider = engine.render(after)
        trial._provider_updates = updates
        trial._effects = {**deepcopy(effects), 'notifications': notes}
        trial._changed = before != after
        trial.validate_current()
        return trial, next_balances, next_sources

    def preview(self, tx, own, values, balances, sources):
        return self._apply(tx, own, values, balances, sources)

    def apply(self, tx, own, values, balances, sources):
        trial, next_balances, next_sources = self._apply(tx, own, values, balances, sources)
        self.__dict__.update(trial.__dict__)
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        return deepcopy(self._effects['items'])

    def private_response_dto(self):
        return {'effects': deepcopy(self._effects), 'changed': self._changed,
                'state': deepcopy(self._state)}

    def private_state_dto(self):
        return deepcopy(self._state)

    def reconcile_wallet(self, balances, sources):
        """Called only inside an accepted shared mutation, never by rendering."""
        if self._state is None:
            return False
        current = {field: _wallet_value(balances, sources, ident)
                   for ident, field in ((45, 'exp45'), (46, 'terminal_exp'))}
        if all(self._state[field] == amount for field, amount in current.items()):
            return False
        self._state = {**self._state, **current}
        self._provider = engine.render(self._state)
        return True

    def render_into(self, values):
        if self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values

    def replay_into(self, values):
        if self._provider is not None:
            values[PROVIDER_COMMAND] = self._provider
        return values


def make_intent(projector, action, body, now, own, values, balances, sources, *, rng=None):
    if type(projector) is not Projector or action not in _ACTIONS or type(body) is not dict:
        _fail('role-intent-invalid')
    state = projector.current(values, balances, sources, now, own=own)
    request = deepcopy(body)
    if action == 'unlock_hero':
        if set(request) != {'hero_id'}:
            _fail('request-shape')
        request['owned_heroes'] = sorted(row['hero_base_info']['id']
            for row in own.get('hero_info_list', []) if type(row) is dict
            and row.get('unlock') == 1 and type(row.get('hero_base_info')) is dict
            and type(row['hero_base_info'].get('id')) is int)
        request['mapping_items'] = _wallet_value(balances, sources, 44)
    event, _, _ = engine.prepare_intent(state, action, request, now, rng=rng)
    tx = {'kind': 'polyhedron_v1', 'target_id': state['activity_id'],
          'items': [], 'timestamp': now, 'request': {'intent': event}}
    validate_intent(tx)
    # Validate costs, sources, signed wire limits and typed account evidence
    # before the caller publishes this newly sampled intent.
    projector.preview(tx, own, values, balances, sources)
    return tx
