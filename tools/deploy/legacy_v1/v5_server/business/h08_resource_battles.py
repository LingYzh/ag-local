"""Atomic resource clears with persisted server seeds and frozen drop pools."""
from __future__ import annotations

from collections import Counter
from copy import copy
from v5_server.business.h07_gear_rpc import clone_provider_value as deepcopy
import random
import re
import secrets

from v5_server.business import h08_resource_battle_rules as rules

PROVIDER_COMMAND = 25009
EXTRA_PROVIDER_COMMANDS = (15009,)
TRANSACTION_KINDS = frozenset({'resource_battle', 'resource_sweep'})
TASK_TRANSACTION_KINDS = TRANSACTION_KINDS
NO_TASK_EFFECT = True
RESULT_ONLY_RESPONSE = True
NOTIFY_PROVIDER = True
RPC_SPECS = {}
RULES_SHA256 = rules.RULES_SHA256
_MAX = 0xFFFFFFFF
_SPEND_TASKS = (6007, 6009, 71003, 81005, 81007, 81008, 100012)
_CLEAR_TASKS = (6002, 6004)


def _fail(code):
    raise ValueError('resource-battle-' + code)


def _uint(value, *, maximum=_MAX, minimum=0):
    return type(value) is int and minimum <= value <= maximum


def _progress(provider):
    if type(provider) is not dict or type(provider.get('daily_battle_list')) is not list:
        _fail('progress-provider-invalid')
    result = {}
    for row in provider['daily_battle_list']:
        if (type(row) is not dict or not _uint(row.get('id'), minimum=1)
                or not _uint(row.get('clear_times')) or row['id'] in result):
            _fail('progress-row-invalid')
        result[row['id']] = row
    return result


def entry_allowed(values, stage_id, *, sweep=False):
    if type(values) is not dict or type(stage_id) is not int or stage_id not in rules.STAGES:
        return False
    try:
        from v5_server.business import h07_task_rewards
        progress = _progress(values.get(PROVIDER_COMMAND))
        exp = values.get(23009, {}).get('total_exp')
        if not _uint(exp):
            return False
        stage = rules.STAGES[stage_id]
        if stage['battle_type'] == 8:
            provider = values.get(42001)
            rotation = provider.get('enchantment_battle_list') if type(provider) is dict else None
            if (type(rotation) is not list
                    or any(not _uint(group, minimum=1, maximum=30) for group in rotation)
                    or len(set(rotation)) != len(rotation)
                    or stage['rotation_group'] not in rotation):
                return False
        if h07_task_rewards.level_for_total_exp(exp) < stage['level']:
            return False
        if any(progress.get(p, {}).get('clear_times', 0) < 1
               for p in stage['pre_need_unlock_id_list']):
            return False
        target = progress.get(stage_id, {'clear_times': 0})
        return target['clear_times'] < _MAX and (not sweep or target['clear_times'] >= 1)
    except (ValueError, TypeError, AttributeError):
        return False


def allowed_targets(values):
    # This is the seed-frozen ledger capability, not today's unlock view.
    # Account level/progress can legitimately unlock another stage later.
    try:
        _progress(values.get(PROVIDER_COMMAND) if type(values) is dict else None)
    except ValueError:
        return {kind: set() for kind in TRANSACTION_KINDS}
    return {kind: set(rules.STAGES) for kind in TRANSACTION_KINDS}


def make_transaction(stage_id, battle_id, now, *, hero_ids=(), battle_times=1,
                     sweep=False, elapsed_ms=0, dead_count=0):
    if type(hero_ids) not in (tuple, list) or type(sweep) is not bool:
        return None
    tx = {'kind': 'resource_sweep' if sweep else 'resource_battle', 'target_id': stage_id,
          'items': [], 'timestamp': now,
          'request': {'battle_id': battle_id, 'hero_ids': list(hero_ids),
                      'battle_times': battle_times, 'elapsed_ms': elapsed_ms,
                      'dead_count': dead_count, 'rng_seed': secrets.token_hex(16)}}
    try:
        validate_intent(tx)
    except ValueError:
        return None
    return tx


def validate_intent(tx):
    if (type(tx) is not dict or set(tx) != {'kind', 'target_id', 'items', 'timestamp', 'request'}
            or type(tx.get('kind')) is not str or tx['kind'] not in TRANSACTION_KINDS or type(tx.get('target_id')) is not int
            or tx['target_id'] not in rules.STAGES or tx.get('items') != []
            or not _uint(tx.get('timestamp'), minimum=1)):
        _fail('intent-invalid')
    req = tx['request']
    if (type(req) is not dict or set(req) != {'battle_id', 'hero_ids', 'battle_times', 'elapsed_ms', 'dead_count', 'rng_seed'}
            or not _uint(req['battle_id'], minimum=1, maximum=0xFFFFFFFFFFFFFFFF)
            or not _uint(req['battle_times'], minimum=1, maximum=rules.MAX_BATTLE_TIMES)
            or not _uint(req['elapsed_ms']) or not _uint(req['dead_count'])
            or type(req['hero_ids']) is not list or len(req['hero_ids']) > 3
            or any(not _uint(h, minimum=1) for h in req['hero_ids'])
            or len(set(req['hero_ids'])) != len(req['hero_ids'])
            or type(req['rng_seed']) is not str or re.fullmatch('[0-9a-f]{32}', req['rng_seed']) is None):
        _fail('request-invalid')


def account_experience_reward(tx):
    validate_intent(tx)
    return rules.STAGES[tx['target_id']]['user_exp'] * tx['request']['battle_times']


def task_progress(tx, refunds):
    validate_intent(tx)
    if type(refunds) is not dict:
        _fail('refunds-invalid')
    count = tx['request']['battle_times']
    result = {task: rules.STAGES[tx['target_id']]['cost'] * count for task in _SPEND_TASKS}
    result.update({task: count for task in _CLEAR_TASKS})
    return result


def _draw(stage, rng):
    gains = []
    for field in ('base_drop', 'random_drop'):
        pool = stage['pools'][field]
        for entry in pool if type(pool) is list else ():
            ident, amount = entry[:2]
            probability = entry[2] if len(entry) > 2 else 100
            if probability >= 100 or (probability > 0 and rng.randrange(100) < probability):
                gains.append({'id': ident, 'num': amount})
    weight = stage['pools']['weight_drop']
    if type(weight) is list and weight:
        total = sum(entry[2] for entry in weight)
        if total <= 0:
            _fail('weight-invalid')
        for _ in range(stage['weight_drop_count']):
            roll = rng.randrange(total)
            for ident, amount, chance in weight:
                roll -= chance
                if roll < 0:
                    gains.append({'id': ident, 'num': amount})
                    break
    return gains


def _hero_exp(own, hero_ids, amount, *, shared=False):
    from v5_server.business import h07_character_growth_rules as growth
    from v5_server.business.h07_character_growth import _level_for_exp
    result = dict(own) if shared else deepcopy(own)
    if type(result.get('hero_info_list')) is not list:
        _fail('hero-provider-invalid')
    if shared:
        result['hero_info_list'] = list(result['hero_info_list'])
    for ident in hero_ids:
        matches = [index for index, row in enumerate(result['hero_info_list']) if type(row) is dict
                   and type(row.get('hero_base_info')) is dict and row['hero_base_info'].get('id') == ident]
        if len(matches) != 1:
            _fail('hero-not-owned')
        index = matches[0]
        hero = result['hero_info_list'][index]
        if shared:
            hero = dict(hero)
            hero['hero_base_info'] = dict(hero['hero_base_info'])
            result['hero_info_list'][index] = hero
        base = hero['hero_base_info']
        cfg = growth.HERO_RULES.get(ident)
        break_rows = growth.HERO_BREAK_RULES.get(cfg['race']) if type(cfg) is dict else None
        current_break = base.get('break_level', 0)
        level_rule = break_rows.get(current_break) if type(break_rows) is dict and _uint(current_break) else None
        if (type(hero.get('unlock')) is not int or hero['unlock'] != 1 or type(level_rule) is not dict
                or not _uint(base.get('level'), minimum=1)
                or not _uint(base.get('exp'), maximum=growth.HERO_LEVEL_EXP_SUM[-1])):
            _fail('hero-state-invalid')
        maximum = level_rule['max_level']
        if _level_for_exp(base['exp'], maximum, growth.HERO_LEVEL_EXP_SUM, 'resource-hero-exp') != base['level']:
            _fail('hero-level-invalid')
        base['exp'] = min(base['exp'] + amount, growth.HERO_LEVEL_EXP_SUM[-1])
        base['level'] = _level_for_exp(base['exp'], maximum, growth.HERO_LEVEL_EXP_SUM, 'resource-hero-exp')
    return result


class Projector:
    def __init__(self, values):
        self._provider = deepcopy(values.get(PROVIDER_COMMAND))
        self._provider_updates = {}
        self._settled_battles = {}
        self._response = {'drop_groups': [], 'new_equips': [], 'star_list': []}

    @property
    def response(self):
        return deepcopy(self._response)

    def advance(self, now):
        if not _uint(now, minimum=1):
            _fail('clock-invalid')

    def preview(self, tx, own, values, *, shared=False):
        validate_intent(tx)
        if type(values) is not dict or type(own) is not dict:
            _fail('projection-invalid')
        current = dict(values)
        current[PROVIDER_COMMAND] = self._provider
        if not entry_allowed(current, tx['target_id'], sweep=tx['kind'] == 'resource_sweep'):
            _fail('stage-locked-or-invalid')
        request = tx['request']
        battle = request['battle_id']
        if battle in self._settled_battles:
            _fail('battle-duplicate')
        stage = rules.STAGES[tx['target_id']]
        count = request['battle_times']
        provider = deepcopy(self._provider)
        rows = _progress(provider)
        old = rows.get(tx['target_id'], {'id': tx['target_id'], 'clear_times': 0})
        if old['clear_times'] > _MAX - count:
            _fail('clear-times-overflow')
        if tx['target_id'] not in rows:
            provider['daily_battle_list'].append(old)
        old['clear_times'] += count
        fatigue = deepcopy(values.get(15009))
        if (type(fatigue) is not dict or not _uint(fatigue.get('last_fatigue_recover_time'))
                or tx['timestamp'] < fatigue['last_fatigue_recover_time']):
            _fail('fatigue-clock-invalid')
        fatigue['last_fatigue_recover_time'] = tx['timestamp']
        from v5_server.business.h08_story_replay import _level_up_fatigue_refund
        refund = _level_up_fatigue_refund(values, account_experience_reward(tx))
        candidate = _hero_exp(own, request['hero_ids'], stage['hero_exp'] * count, shared=shared)
        rng = random.Random(int(request['rng_seed'], 16))
        groups = [{'battle_times': i, 'gain_list': _draw(stage, rng)} for i in range(1, count + 1)]
        trial = copy(self) if shared else deepcopy(self)
        if shared:
            if type(self._settled_battles) is dict:
                trial._settled_battles = dict(self._settled_battles)
            else:
                from v5_server.business.h09_runtime_state import copy_index
                trial._settled_battles = copy_index(self._settled_battles)
        trial._provider = provider
        trial._provider_updates = {15009: fatigue}
        trial._settled_battles[battle] = deepcopy(tx)
        trial._response = {'drop_groups': list(reversed(groups)), 'new_equips': [], 'star_list': []}
        return trial, candidate, {4: stage['cost'] * count}, ({4: refund} if refund else {})

    def apply(self, tx, own, values, balances, sources):
        if type(balances) is not dict or type(sources) is not dict or balances is sources:
            _fail('inventory-invalid')
        trial, candidate, costs, refunds = self.preview(tx, own, values, shared=True)
        updated, routes = dict(balances), dict(sources)
        for ident, cost in costs.items():
            if routes.get(ident) != 15009 or not _uint(updated.get(ident)) or updated[ident] < cost:
                _fail('fatigue-insufficient')
            updated[ident] -= cost
        gains = Counter(refunds)
        rewards = []
        for group in reversed(trial._response['drop_groups']):
            for gain in group['gain_list']:
                gains[gain['id']] += gain['num']
                rewards.append(dict(gain))
        for ident, amount in gains.items():
            source = 15009 if ident in (2, 4) else 17009
            if ident in routes and routes[ident] != source:
                _fail('inventory-source-invalid')
            value = updated.get(ident, 0)
            if not _uint(value) or value > _MAX - amount:
                _fail('inventory-overflow')
            updated[ident] = value + amount
            routes[ident] = source
        self.__dict__.update(trial.__dict__)
        own.clear()
        own.update(candidate)
        balances.clear()
        balances.update(updated)
        sources.clear()
        sources.update(routes)
        return rewards + [{'id': ident, 'num': amount} for ident, amount in refunds.items()]

    def render_into(self, values):
        if type(values) is not dict:
            _fail('render-invalid')
        if self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values
