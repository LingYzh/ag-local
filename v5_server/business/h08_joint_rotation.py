"""Local-compatible Joint Operation rotation and settlement intents."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
import random
import re
import secrets

from v5_server.business import h08_resource_battle_rules as rules

PROVIDER_COMMAND = 42001
EXTRA_PROVIDER_COMMANDS = (25009, 15009)
DEPENDENCY_PROVIDER_COMMANDS = (25009, 15009, 13009, 46011, 50001)
TRANSACTION_KINDS = frozenset({'joint_refresh', 'joint_battle', 'joint_sweep'})
# Refresh has no task reward, but task replay must still observe its provider
# change so later joint battle intents validate against the rotated groups.
TASK_TRANSACTION_KINDS = frozenset({'joint_battle', 'joint_sweep'})
REPLAY_TASK_STATE = True
NO_TASK_EFFECT = True
RESULT_ONLY_RESPONSE = False
# sc42005 updates the refresh counter locally; a 42001 echo before that reply
# would apply the counter change twice on the client.
NOTIFY_PROVIDER = False
RPC_SPECS = {
    42004: ('joint_refresh', 'p42_pb.cs_42004', 'p42_pb.sc_42005',
            {'refresh_type'}, set()),
}

FREE_REFRESH_LIMIT = 2
PAID_REFRESH_LIMIT = 10
PAID_REFRESH_COSTS = (10, 20, 30, 40, 50, 60, 70, 80, 90, 100)
# Static GameSetting.lua item id for diamonds.
PAID_CURRENCY_ID = 1
PAID_CURRENCY_SOURCE = 15009
_PROVIDER_FIELDS = frozenset({
    'free_refreshed_times', 'all_buy_refreshed_times', 'enchantment_battle_list',
})
_BATTLE_FIELDS = frozenset({
    'battle_id', 'hero_ids', 'battle_times', 'elapsed_ms', 'dead_count', 'rng_seed',
})
_MAX = 0xFFFFFFFF

VALID_GROUPS = frozenset(
    stage['rotation_group'] for stage in rules.STAGES.values()
    if stage['battle_type'] == 8
)
STAGE_IDS = frozenset(
    stage_id for stage_id, stage in rules.STAGES.items() if stage['battle_type'] == 8
)
STAGE_GROUPS = {
    group: tuple(sorted(stage_id for stage_id, stage in rules.STAGES.items()
                        if stage['battle_type'] == 8 and stage['rotation_group'] == group))
    for group in VALID_GROUPS
}
RULES_SHA256 = sha256(json.dumps({
    'resource_rules': rules.RULES_SHA256,
    'valid_groups': sorted(VALID_GROUPS),
    'provider_fields': sorted(_PROVIDER_FIELDS),
    'free_refresh_limit': FREE_REFRESH_LIMIT,
    'paid_refresh_limit': PAID_REFRESH_LIMIT,
    'paid_refresh_costs': list(PAID_REFRESH_COSTS),
    'paid_currency_id': PAID_CURRENCY_ID,
    'paid_currency_source': PAID_CURRENCY_SOURCE,
    'daily_reset_offset_seconds': 3 * 60 * 60,
    'candidate_policy': 'uniform-without-replacement-excluding-visible-v1',
    'rotation_seed': 'rng-seed-sha256-rotation-v1',
}, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode('ascii')).hexdigest()


def _fail(code):
    raise ValueError('joint-rotation-' + code)


def _uint(value, *, maximum=_MAX, minimum=0):
    return type(value) is int and minimum <= value <= maximum


def _provider(value):
    if type(value) is not dict or set(value) != _PROVIDER_FIELDS:
        _fail('provider-invalid')
    groups = value.get('enchantment_battle_list')
    if (not _uint(value.get('free_refreshed_times'))
            or not _uint(value.get('all_buy_refreshed_times'))
            or type(groups) is not list or len(groups) != 3
            or any(not _uint(group, minimum=1, maximum=30) or group not in VALID_GROUPS
                   for group in groups)
            or len(set(groups)) != 3):
        _fail('provider-state-invalid')
    return value


def _visible_provider(values, provider=None):
    if type(values) is not dict:
        _fail('projection-invalid')
    result = dict(values)
    result[PROVIDER_COMMAND] = _provider(deepcopy(
        values.get(PROVIDER_COMMAND) if provider is None else provider,
    ))
    return result


def entry_allowed(values, stage_id, *, sweep=False):
    if type(values) is not dict or type(stage_id) is not int:
        return False
    stage = rules.STAGES.get(stage_id)
    if stage is None or stage['battle_type'] != 8:
        return False
    try:
        from v5_server.business import h08_resource_battles
        normalized = _visible_provider(values)
        return h08_resource_battles.entry_allowed(normalized, stage_id, sweep=sweep)
    except (ValueError, TypeError, AttributeError):
        return False


def allowed_targets(values):
    # Ledger capabilities are frozen from static stage targets; intent validation
    # below restricts joint battle/sweep to type-8 stages.
    return {
        'joint_refresh': {1, 2},
        'joint_battle': set(STAGE_IDS),
        'joint_sweep': set(STAGE_IDS),
    }


def _seed(rng_seed):
    if type(rng_seed) is not str or re.fullmatch('[0-9a-f]{32}', rng_seed) is None:
        _fail('rng-seed-invalid')
    return int(rng_seed, 16)


def make_transaction(command, request, now):
    if (command != 42004 or type(request) is not dict
            or set(request) != {'refresh_type'}
            or type(request.get('refresh_type')) is not int
            or request['refresh_type'] not in (1, 2)
            or not _uint(now, minimum=1)):
        return None
    tx = {
        'kind': 'joint_refresh', 'target_id': request['refresh_type'], 'items': [],
        'timestamp': now, 'request': {'rng_seed': secrets.token_hex(16)},
    }
    try:
        validate_intent(tx)
    except ValueError:
        return None
    return tx


def make_battle_transaction(stage_id, battle_id, now, *, hero_ids=(), battle_times=1,
                            sweep=False, elapsed_ms=0, dead_count=0):
    if type(hero_ids) not in (tuple, list) or type(sweep) is not bool:
        return None
    tx = {
        'kind': 'joint_sweep' if sweep else 'joint_battle',
        'target_id': stage_id,
        'items': [],
        'timestamp': now,
        'request': {
            'battle_id': battle_id, 'hero_ids': list(hero_ids),
            'battle_times': battle_times, 'elapsed_ms': elapsed_ms,
            'dead_count': dead_count, 'rng_seed': secrets.token_hex(16),
        },
    }
    try:
        validate_intent(tx)
    except ValueError:
        return None
    return tx


def validate_intent(tx):
    if (type(tx) is not dict
            or set(tx) != {'kind', 'target_id', 'items', 'timestamp', 'request'}
            or type(tx.get('kind')) is not str
            or tx['kind'] not in TRANSACTION_KINDS
            or type(tx.get('target_id')) is not int
            or tx.get('items') != []
            or not _uint(tx.get('timestamp'), minimum=1)
            or type(tx.get('request')) is not dict):
        _fail('intent-invalid')
    request = tx['request']
    if tx['kind'] == 'joint_refresh':
        if (tx['target_id'] not in (1, 2) or set(request) != {'rng_seed'}):
            _fail('refresh-request-invalid')
        _seed(request['rng_seed'])
        return
    stage = rules.STAGES.get(tx['target_id'])
    if (tx['kind'] not in TASK_TRANSACTION_KINDS or stage is None
            or stage['battle_type'] != 8 or stage['rotation_group'] not in VALID_GROUPS
            or set(request) != _BATTLE_FIELDS
            or not _uint(request.get('battle_id'), minimum=1, maximum=0xFFFFFFFFFFFFFFFF)
            or not _uint(request.get('battle_times'), minimum=1, maximum=rules.MAX_BATTLE_TIMES)
            or not _uint(request.get('elapsed_ms'))
            or not _uint(request.get('dead_count'))
            or type(request.get('hero_ids')) is not list or len(request['hero_ids']) > 3
            or any(not _uint(hero, minimum=1) for hero in request['hero_ids'])
            or len(set(request['hero_ids'])) != len(request['hero_ids'])):
        _fail('battle-request-invalid')
    _seed(request['rng_seed'])


def _resource_transaction(tx):
    validate_intent(tx)
    if tx['kind'] not in TASK_TRANSACTION_KINDS:
        _fail('refresh-has-no-resource-transaction')
    return {
        'kind': 'resource_sweep' if tx['kind'] == 'joint_sweep' else 'resource_battle',
        'target_id': tx['target_id'], 'items': [], 'timestamp': tx['timestamp'],
        'request': deepcopy(tx['request']),
    }


def account_experience_reward(tx):
    if type(tx) is dict and tx.get('kind') == 'joint_refresh':
        validate_intent(tx)
        return 0
    from v5_server.business import h08_resource_battles
    return h08_resource_battles.account_experience_reward(_resource_transaction(tx))


def task_progress(tx, refunds):
    if type(tx) is dict and tx.get('kind') == 'joint_refresh':
        validate_intent(tx)
        if type(refunds) is not dict:
            _fail('refunds-invalid')
        return {}
    from v5_server.business import h08_resource_battles
    return h08_resource_battles.task_progress(_resource_transaction(tx), refunds)


def validate_response(command, request, response):
    return (command == 42004 and type(request) is dict
            and type(response) is dict
            and set(response) == {'result', 'enchantment_battle_list'}
            and response.get('result') == 0
            and _valid_response_groups(response.get('enchantment_battle_list')))


def _valid_response_groups(groups):
    return (type(groups) is list and len(groups) == 3
            and all(_uint(group, minimum=1, maximum=30) and group in VALID_GROUPS
                    for group in groups)
            and len(set(groups)) == 3)


def _cycle_day(timestamp):
    # The local daily boundary is 05:00 at UTC+8, or 21:00 UTC.
    return (timestamp + 3 * 60 * 60) // 86400


def _copy_resource_projector(tx, own, values, provider, *, shared):
    from v5_server.business import h08_resource_battles
    resource_tx = _resource_transaction(tx)
    current = _visible_provider(values, provider)
    projector = h08_resource_battles.Projector(current)
    trial, candidate, costs, refunds = projector.preview(
        resource_tx, own, current, shared=shared,
    )
    return resource_tx, projector, trial, candidate, costs, refunds


def _rotation_rng(request):
    raw = (request['rng_seed'] + 'rotation-v1').encode('ascii')
    return random.Random(int.from_bytes(sha256(raw).digest(), 'big'))


class Projector:
    """Replay-local 42001 state and resource settlement adapter."""

    def __init__(self, values):
        if type(values) is not dict:
            _fail('provider-invalid')
        source_provider = deepcopy(values.get(PROVIDER_COMMAND))
        try:
            self._provider = _provider(source_provider)
            self._provider_valid = True
        except ValueError:
            # Legacy snapshots and fixtures may have a partial 42001 shape.
            # Keep it readable on projection-only paths; every new intent is
            # still rejected until a valid provider is available.
            self._provider = source_provider
            self._provider_valid = False
        self._provider_updates = {}
        self._settled_battles = {}
        groups = (self._provider.get('enchantment_battle_list')
                  if self._provider_valid else [])
        self._response = {'result': 0, 'enchantment_battle_list': deepcopy(groups)}
        self._cycle_day = None
        self._last_advance = 0

    @property
    def response(self):
        return deepcopy(self._response)

    def advance(self, now):
        if not _uint(now, minimum=1):
            _fail('clock-invalid')
        if not self._provider_valid:
            return
        if self._last_advance and now < self._last_advance:
            return
        cycle = _cycle_day(now)
        if self._cycle_day is None or cycle > self._cycle_day:
            # Replace rather than mutate so read-time projection cannot alter a
            # replay checkpoint that shares this projector's frozen provider.
            self._provider = deepcopy(self._provider)
            self._provider['free_refreshed_times'] = FREE_REFRESH_LIMIT
            self._provider['all_buy_refreshed_times'] = 0
            self._cycle_day = cycle
        self._last_advance = now

    def _preview_refresh(self, tx, own):
        trial = deepcopy(self)
        trial.advance(tx['timestamp'])
        refresh_type = tx['target_id']
        current = trial._provider
        if refresh_type == 1:
            if current['free_refreshed_times'] < 1:
                _fail('free-refresh-exhausted')
            current['free_refreshed_times'] -= 1
            costs = {}
        else:
            paid = current['all_buy_refreshed_times']
            if paid >= PAID_REFRESH_LIMIT:
                _fail('paid-refresh-exhausted')
            current['all_buy_refreshed_times'] += 1
            costs = {PAID_CURRENCY_ID: PAID_REFRESH_COSTS[paid]}
        groups = current['enchantment_battle_list']
        available = sorted(VALID_GROUPS - set(groups))
        if len(available) < 2:
            _fail('candidate-pool-empty')
        rng = random.Random(_seed(tx['request']['rng_seed']))
        slots = sorted(rng.sample(range(3), 2))
        replacements = rng.sample(available, 2)
        for slot, group in zip(slots, replacements, strict=True):
            groups[slot] = group
        if not _valid_response_groups(groups):
            _fail('candidate-list-invalid')
        trial._response = {'result': 0, 'enchantment_battle_list': deepcopy(groups)}
        trial._provider_updates = {}
        return trial, deepcopy(own), costs, {}

    def _preview_battle(self, tx, own, values, *, shared):
        trial = deepcopy(self)
        trial.advance(tx['timestamp'])
        current_provider = trial._provider
        if not entry_allowed(_visible_provider(values, current_provider), tx['target_id'],
                             sweep=tx['kind'] == 'joint_sweep'):
            _fail('stage-locked-or-invalid')
        request = tx['request']
        battle = request['battle_id']
        if battle in trial._settled_battles:
            _fail('battle-duplicate')
        (_resource_tx, _resource_projector, resource_trial, candidate, costs,
         refunds) = _copy_resource_projector(
             tx, own, values, current_provider, shared=shared,
         )
        groups = current_provider['enchantment_battle_list']
        consumed = rules.STAGES[tx['target_id']]['rotation_group']
        slot = groups.index(consumed)
        available = sorted(VALID_GROUPS - set(groups))
        if not available:
            _fail('candidate-pool-empty')
        groups[slot] = _rotation_rng(request).choice(available)
        if not _valid_response_groups(groups):
            _fail('candidate-list-invalid')
        trial._provider = current_provider
        trial._provider_updates = {
            25009: deepcopy(resource_trial._provider),
            **deepcopy(resource_trial._provider_updates),
        }
        trial._settled_battles[battle] = deepcopy(tx)
        trial._response = deepcopy(resource_trial.response)
        return trial, candidate, costs, refunds

    def preview(self, tx, own, values, *, shared=False):
        validate_intent(tx)
        if type(own) is not dict or type(values) is not dict:
            _fail('projection-invalid')
        if not self._provider_valid:
            _fail('provider-invalid')
        if tx['kind'] == 'joint_refresh':
            return self._preview_refresh(tx, own)
        return self._preview_battle(tx, own, values, shared=shared)

    def apply(self, tx, own, values, balances, sources):
        if (type(balances) is not dict or type(sources) is not dict
                or balances is sources):
            _fail('inventory-invalid')
        trial, candidate, costs, refunds = self.preview(tx, own, values, shared=True)
        if tx['kind'] in {'joint_battle', 'joint_sweep'}:
            current = _visible_provider(values, self._provider)
            resource_tx = _resource_transaction(tx)
            from v5_server.business import h08_resource_battles
            resource_projector = h08_resource_battles.Projector(current)
            rewards = resource_projector.apply(resource_tx, own, current, balances, sources)
            self.__dict__.update(trial.__dict__)
            return rewards

        updated, routes = dict(balances), dict(sources)
        for ident, cost in costs.items():
            if (routes.get(ident) != PAID_CURRENCY_SOURCE or not _uint(updated.get(ident))
                    or updated[ident] < cost):
                _fail('currency-insufficient')
            updated[ident] -= cost
        self.__dict__.update(trial.__dict__)
        own.clear()
        own.update(candidate)
        balances.clear()
        balances.update(updated)
        sources.clear()
        sources.update(routes)
        return []

    def render_into(self, values):
        if type(values) is not dict:
            _fail('render-invalid')
        if self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values
