"""Detached RogueTeam projection for the existing role transaction coordinator.

Consumes the pure h09_rogueteam_intents layer for outside and configured runs
without registering RPCs, reading clocks/RNG/history, or writing SQL/wallets.
Real currency/material/profile grants route through h08_item_grants on a
preview_values_with_balances projection, while outer adapters own permanent
(save_uuid, 1101, reward_id) receipts and CAS persistence.
"""
from copy import deepcopy
from hashlib import sha256
import json

from v5_server.business import h08_item_grant_rules as grant_rules
from v5_server.business import h08_item_grants as grants
from v5_server.business import h09_rogueteam_intents as intents
from v5_server.business import h09_rogueteam_outside as outside
from v5_server.business import h09_rogueteam_point_rules as point_rules
from v5_server.business import h09_rogueteam_progression as progression
from v5_server.business.h07_gear_rpc import preview_values_with_balances

PROVIDER_COMMAND = 88305
POINTS_PROVIDER_COMMAND = 88309
REPLAY_KEY = (88305, 'rogueteam-v1')
TRANSACTION_KINDS = frozenset({'rogueteam_v1'})
RPC_SPECS = {}
DEPENDENCY_PROVIDER_COMMANDS = (88309, 11001, 15009, 17009, 28001, 32009, 53001)
EXTRA_PROVIDER_COMMANDS = (32009,)
NO_TASK_EFFECT = True
RENDER_LAST = True

_ACTIVITY_COMMAND = 11001
_ACTIVITY_ID = point_rules.ACTIVITY_ID
_ZERO_FRESH_POLICY = {'fresh_policy_version': 10}
_DUMMY_SAVE_ID = '00000000-0000-4000-8000-000000000000'
_EVENT_FIELDS = frozenset((
    'policy', 'save_id', 'revision', 'state_sha256', 'context_sha256',
    'timestamp', 'action', 'body', 'random_tape',
))
_RUN_EVENT_FIELDS = _EVENT_FIELDS | {'after_sha256', 'effects_sha256'}
_ACTIVITY_ROW_FIELDS = frozenset((
    'activity_id', 'start_time', 'stop_time', 'state',
    'theme', 'template', 'sub_activity_id_list',
))
_ACTIVITY_REQUIRED_FIELDS = frozenset(('activity_id', 'start_time', 'stop_time', 'state'))
_WALLET_PROVIDERS = {
    15009: ('currency_list', 0x7fffffff, 17009, 'material_list'),
    17009: ('material_list', 0xffffffff, 15009, 'currency_list'),
}


def _canonical_sha256(document):
    payload = json.dumps(
        document,
        sort_keys=True,
        separators=(',', ':'),
        ensure_ascii=True,
        allow_nan=False,
    )
    return sha256(payload.encode('ascii')).hexdigest()


RULES_DOCUMENT = {
    'version': 1,
    'kind': 'rogueteam_v1',
    'provider_command': PROVIDER_COMMAND,
    'points_provider_command': POINTS_PROVIDER_COMMAND,
    'replay_key': list(REPLAY_KEY),
    'dependency_provider_commands': list(DEPENDENCY_PROVIDER_COMMANDS),
    'extra_provider_commands': list(EXTRA_PROVIDER_COMMANDS),
    'generic_observer_no_task_effect': NO_TASK_EFFECT,
    'shared_progress': 'typed accepted Rogue transitions explicitly update the real role/task/achievement owners; never use generic task-only reexecution',
    'render_last': RENDER_LAST,
    'intents_rules_sha256': intents.RULES_SHA256,
    'outside_rules_sha256': outside.RULES_SHA256,
    'progression_rules_sha256': progression.RULES_SHA256,
    'point_rules_sha256': point_rules.RULES_SHA256,
    'item_grant_rules_sha256': grant_rules.RULES_SHA256,
    'context_contract': {
        'server_only_key': -88,
        'exact_keys': ['version', 'save_id', 'indexed_points'],
        'version2_keys': ['version', 'save_id', 'indexed_points', 'indexed_runs'],
        'wallet_items': 'both 70 and 71 are 15009 currencies; never accept APC set_material(71)',
        'wallet_projection': 'values must match synchronized balances/sources via preview_values_with_balances',
    },
    'activity_contract': {
        'provider_command': _ACTIVITY_COMMAND,
        'applies_to': ['point_claim', 'start'],
        'ignored_by': ['technology', 'last_score', 'already-started run actions'],
        'rule': 'point_claim uses1101,start uses1100; exactly one row with uint32 scalars,state1,start<=timestamp,andstop0 or timestamp<stop; in-flight completion remains available',
    },
    'grant_and_render_contract': {
        'costs': 'only positive item71 on changed technology, deducted from 15009 balances/sources',
        'rewards': 'point_claim fixed plan or actual run settlement70/71 routed through h08_item_grants.grant_rewards with result.own == own',
        'extra_providers': 'only 32009 in _provider_updates for profile entitlements 2916/8015/9011/2200011; never 88305 or 88309',
        'render': 'when _state is None preserve incoming or raw 88305/88309; when _state is set render 88305 via outside.render_outside preserving legacy difficult and merging incoming view_collection, and 88309 via outside.render_points',
    },
    'ownership_and_receipts': {
        'role_ownership_unchanged': True,
        'permanent_receipt_identity': list(point_rules.PERMANENT_RECEIPT_IDENTITY),
        'cas_and_sql_responsibility': 'outer adapter/store owns CAS on changed==True, permanent receipt persistence, and SQL commit',
    },
}
RULES_SHA256 = _canonical_sha256(RULES_DOCUMENT)


def _fail(code):
    raise ValueError('rogueteam-' + code)


def _is_uint(value, *, positive=False, maximum=0xffffffff):
    return type(value) is int and int(positive) <= value <= maximum


def _is_hex64(value):
    return (type(value) is str and len(value) == 64
            and all(ch in '0123456789abcdef' for ch in value))


def _is_fresh(values):
    zero = values.get(0) if type(values) is dict else None
    return (type(zero) is dict and set(zero) == {'fresh_policy_version'}
            and type(zero['fresh_policy_version']) is int
            and zero['fresh_policy_version'] == 10)


def _context(values):
    if type(values) is not dict:
        _fail('context-invalid')
    ctx = values.get(-88)
    v1 = {'version', 'save_id', 'indexed_points'}
    v2 = v1 | {'indexed_runs'}
    if (type(ctx) is not dict or type(ctx.get('version')) is not int
            or (ctx['version'] == 1 and set(ctx) != v1)
            or (ctx['version'] == 2 and set(ctx) != v2)
            or ctx['version'] not in (1, 2)):
        _fail('context-invalid')
    intents._validate_save_id(ctx['save_id'])
    indexed = ctx['indexed_points']
    if (type(indexed) is not list or len(indexed) > len(point_rules.POINT_REWARDS)
            or any(type(ident) is not int or ident not in point_rules.POINT_REWARDS for ident in indexed)
            or len(set(indexed)) != len(indexed)):
        _fail('context-indexed-invalid')
    if ctx['version'] == 2:
        runs = ctx['indexed_runs']
        if (type(runs) is not list or len(runs) > 3
                or any(not _is_uint(run, maximum=intents.UINT64_MAX - 1, positive=True) for run in runs)
                or len(set(runs)) != len(runs)):
            _fail('context-indexed-runs-invalid')
    return ctx['save_id'], list(indexed)


def _run_context(values, own, balances, sources):
    """Derive intent context from the current sole owners, never client input."""
    from . import h09_rogueteam_run_actions as actions
    from . import h09_rogueteam_task_data as catalog
    _context(values)
    raw = values[-88]
    if raw['version'] != 2 or type(own) is not dict or type(own.get('hero_info_list')) is not list:
        _fail('run-context-unavailable')
    heroes = []
    for row in own['hero_info_list']:
        if (type(row) is not dict or type(row.get('hero_base_info')) is not dict
                or not _is_uint(row['hero_base_info'].get('id'), positive=True)
                or type(row.get('unlock')) is not int or row['unlock'] not in (0, 1)):
            _fail('run-owned-invalid')
        if row['unlock'] == 1:
            heroes.append(row['hero_base_info']['id'])
    rows = {}
    for command, field, allowed, fields in (
        (28001, 'assignment_list', catalog.TASK_IDS,
            ('id', 'progress', 'complete_flag', 'expired_timestamp')),
        (53001, 'achievement_list', catalog.ACHIEVEMENT_IDS,
            ('id', 'progress', 'complete_flag', 'achieve_time')),
    ):
        provider = values.get(command)
        if type(provider) is not dict or type(provider.get(field)) is not list:
            _fail('run-progress-provider-unavailable')
        selected = []
        for row in provider[field]:
            if type(row) is not dict or type(row.get('id')) is not int:
                _fail('run-progress-row-invalid')
            if row['id'] in allowed:
                if any(key not in row for key in fields):
                    _fail('run-progress-row-invalid')
                selected.append({key: deepcopy(row[key]) for key in fields})
        rows[command] = selected
    return actions.normalize_context({
        'item70': _wallet_value(values, balances, sources, 70),
        'item71': _wallet_value(values, balances, sources, 71),
        'indexed_points': raw['indexed_points'], 'indexed_runs': raw['indexed_runs'],
        'owned_hero_ids': heroes, 'task_rows': rows[28001], 'achievement_rows': rows[53001],
    })


def _wallet_value(values, balances, sources, ident):
    expected = grants.wallet_provider(ident)
    if expected not in _WALLET_PROVIDERS:
        _fail('wallet-source')
    if (type(values) is not dict or type(balances) is not dict
            or type(sources) is not dict or balances is sources):
        _fail('wallet-source')
    if (ident in balances) != (ident in sources):
        _fail('wallet-source')
    if ident in sources and sources[ident] != expected:
        _fail('wallet-source')

    field, limit, other_cmd, other_field = _WALLET_PROVIDERS[expected]
    value = balances.get(ident, 0)
    if not _is_uint(value, maximum=limit):
        _fail('wallet-balance-invalid')

    provider = values.get(expected)
    if type(provider) is not dict or type(provider.get(field)) is not list:
        _fail(f'provider-{expected}-unavailable')

    other_provider = values.get(other_cmd)
    if other_provider is not None:
        if type(other_provider) is not dict or type(other_provider.get(other_field)) is not list:
            _fail(f'provider-{other_cmd}-invalid')
        for row in other_provider[other_field]:
            if type(row) is not dict:
                _fail('wallet-row-invalid')
            if type(row.get('id')) is bool:
                _fail('wallet-row-invalid')
            if type(row.get('id')) is int and row['id'] == ident:
                _fail('wallet-source-conflict')

    matches = []
    for row in provider[field]:
        if type(row) is not dict:
            _fail('wallet-row-invalid')
        if type(row.get('id')) is bool:
            _fail('wallet-row-invalid')
        if type(row.get('id')) is int and row['id'] == ident:
            matches.append(row)
    if len(matches) > 1:
        _fail('wallet-item-duplicate')
    if matches:
        row = matches[0]
        if (set(row) not in ({'id', 'num'}, {'id', 'num', 'time_valid'})
                or not _is_uint(row.get('id'), positive=True)
                or not _is_uint(row.get('num'), maximum=limit)):
            _fail('wallet-row-invalid')
        if 'time_valid' in row and (type(row['time_valid']) is not int or row['time_valid'] != 0):
            _fail('wallet-expiring')
        if row['num'] != 0 and ident not in balances:
            _fail('wallet-balance-missing')
        if row['num'] != value:
            _fail('wallet-provider-mismatch')
    elif value != 0:
        _fail('wallet-provider-mismatch')

    return value


def _validate_activity_open(values, timestamp, *, activity_id=_ACTIVITY_ID):
    provider = values.get(_ACTIVITY_COMMAND) if type(values) is dict else None
    if type(provider) is not dict or type(provider.get('activity_list')) is not list:
        _fail('activity-unavailable')
    matches = []
    for row in provider['activity_list']:
        if type(row) is not dict:
            _fail('activity-row-invalid')
        if type(row.get('activity_id')) is int and row['activity_id'] == activity_id:
            matches.append(row)
    if len(matches) != 1:
        _fail('activity-inactive')
    row = matches[0]
    if (not _ACTIVITY_REQUIRED_FIELDS <= set(row)
            or set(row) - _ACTIVITY_ROW_FIELDS):
        _fail('activity-row-invalid')
    for key in _ACTIVITY_REQUIRED_FIELDS:
        if not _is_uint(row[key]):
            _fail('activity-row-invalid')
    for key in ('theme', 'template'):
        if key in row and not _is_uint(row[key]):
            _fail('activity-row-invalid')
    if 'sub_activity_id_list' in row:
        subs = row['sub_activity_id_list']
        if type(subs) is not list or any(not _is_uint(x) for x in subs):
            _fail('activity-row-invalid')
    if row['state'] != 1:
        _fail('activity-inactive')
    if timestamp < row['start_time']:
        _fail('activity-not-started')
    if row['stop_time'] != 0 and timestamp >= row['stop_time']:
        _fail('activity-ended')


def validate_intent(tx):
    """Strictly validate the role transaction and wrapped RogueTeam intent envelope."""
    if (type(tx) is not dict
            or set(tx) != {'kind', 'target_id', 'items', 'timestamp', 'request'}
            or type(tx.get('kind')) is not str or tx['kind'] not in TRANSACTION_KINDS
            or type(tx.get('target_id')) is not int or tx['target_id'] != intents.TEMPLATE_ID
            or type(tx.get('items')) is not list or tx['items'] != []
            or not _is_uint(tx.get('timestamp'), positive=True)
            or type(tx.get('request')) is not dict
            or set(tx['request']) != {'intent'}):
        _fail('role-intent-invalid')

    event = tx['request']['intent']
    expected_fields = (_RUN_EVENT_FIELDS if type(event) is dict
                       and type(event.get('action')) is str and event['action'] in intents.RUN_ACTIONS
                       else _EVENT_FIELDS)
    if (type(event) is not dict or set(event) != expected_fields
            or not intents.accepts_event_policy(event['policy'], event['action'])
            or type(event['action']) is not str or event['action'] not in intents.ACTIONS
            or type(event['body']) is not dict
            or type(event['random_tape']) is not list
            or (event['action'] not in intents.run_actions.RANDOM_ACTIONS and event['random_tape'] != [])
            or type(event['timestamp']) is not int or event['timestamp'] != tx['timestamp']
            or not _is_hex64(event['state_sha256'])
            or not _is_hex64(event['context_sha256'])):
        _fail('role-intent-invalid')
    if expected_fields == _RUN_EVENT_FIELDS and (
            not _is_hex64(event['after_sha256']) or not _is_hex64(event['effects_sha256'])):
        _fail('role-intent-invalid')
    intents._validate_save_id(event['save_id'])
    if not _is_uint(event['revision'], maximum=intents.UINT64_MAX):
        _fail('role-intent-invalid')
    intents._validate_body(event['action'], event['body'])
    if event['action'] in intents.run_actions.RANDOM_ACTIONS:
        from .h09_rogueteam_random import Tape
        Tape(tokens=event['random_tape'])
    if event['action'] == 'point_claim':
        point_rules._request_ids(event['body']['point_reward_id_list'])


validate_transaction = validate_intent


def allowed_targets(values):
    """Return adoptable/fresh template target ID without modifying or clearing legacy saves."""
    if type(values) is not dict:
        return {'rogueteam_v1': set()}
    raw_88305 = values.get(PROVIDER_COMMAND)
    raw_88309 = values.get(POINTS_PROVIDER_COMMAND)
    if raw_88305 is None and raw_88309 is None:
        return {'rogueteam_v1': {intents.TEMPLATE_ID} if _is_fresh(values) else set()}
    if type(raw_88305) is not dict or type(raw_88309) is not dict:
        return {'rogueteam_v1': set()}
    try:
        outside.adopt_outside(_DUMMY_SAVE_ID, raw_88305, raw_88309)
    except ValueError:
        return {'rogueteam_v1': set()}
    return {'rogueteam_v1': {intents.TEMPLATE_ID}}


class Projector:
    PROVIDER_COMMAND = PROVIDER_COMMAND
    RENDER_LAST = RENDER_LAST

    def __init__(self, values):
        if type(values) is not dict:
            _fail('provider-unavailable')
        fresh = _is_fresh(values)
        raw_88305 = values.get(PROVIDER_COMMAND)
        raw_88309 = values.get(POINTS_PROVIDER_COMMAND)
        if raw_88305 is not None and type(raw_88305) is not dict:
            _fail('provider-invalid')
        if raw_88309 is not None and type(raw_88309) is not dict:
            _fail('provider-invalid')
        if raw_88305 is None and raw_88309 is None and not fresh:
            _fail('provider-unavailable')
        self._provider = deepcopy(raw_88305) if raw_88305 is not None else None
        self._points_provider = deepcopy(raw_88309) if raw_88309 is not None else None
        self._fresh = fresh
        self._state = None
        self._provider_updates = {}
        self._effects = {}
        self._changed = False

    def validate_current(self):
        state = self._state
        if state is None:
            return
        intents.validate_state(state)
        try:
            raw = json.dumps(
                state,
                ensure_ascii=True,
                separators=(',', ':'),
                allow_nan=False,
            ).encode('ascii')
        except (TypeError, ValueError, RecursionError):
            _fail('state-invalid')
        if len(raw) > 1024 * 1024:
            _fail('state-size')

    def current(self, values, balances, sources, now, own=None):
        self.validate_current()
        if not _is_uint(now, positive=True):
            _fail('timestamp-invalid')
        if own is not None and type(own) is not dict:
            _fail('owned-invalid')
        save_id, _indexed_points = _context(values)
        _wallet_value(values, balances, sources, 70)
        _wallet_value(values, balances, sources, 71)
        if self._state is None:
            if self._provider is None and self._points_provider is None:
                if not self._fresh:
                    _fail('provider-unavailable')
                state = intents.fresh_state(save_id, now)
            else:
                state = intents.adopt_state(
                    save_id, self._provider, self._points_provider, now,
                )
        else:
            state = deepcopy(self._state)
            if state['save_id'] != save_id:
                _fail('save-mismatch')
        return state

    def _apply(self, tx, own, values, balances, sources):
        validate_intent(tx)
        if type(own) is not dict:
            _fail('owned-invalid')
        before = self.current(values, balances, sources, tx['timestamp'], own=own)
        save_id, indexed_points = _context(values)
        if before['save_id'] != save_id:
            _fail('save-mismatch')
        item70 = _wallet_value(values, balances, sources, 70)
        item71 = _wallet_value(values, balances, sources, 71)
        event = tx['request']['intent']
        if event['action'] == 'point_claim':
            _validate_activity_open(values, tx['timestamp'])
        elif event['action'] == 'start':
            _validate_activity_open(values, tx['timestamp'], activity_id=1100)

        intents_ctx = {
            'item70': item70,
            'item71': item71,
            'indexed_points': indexed_points,
        }
        if event['action'] in intents.RUN_ACTIONS:
            intents_ctx = _run_context(values, own, balances, sources)
        after, effects = intents.apply_intent(before, event, intents_ctx)

        next_balances = dict(balances)
        next_sources = dict(sources)
        costs = effects['costs']
        rewards = effects['rewards']

        if costs:
            if (event['action'] != 'technology' or not effects['changed']
                    or len(costs) != 1 or type(costs[0]) is not dict
                    or set(costs[0]) != {'id', 'num'}
                    or costs[0]['id'] != progression.RESEARCH_ITEM_ID
                    or not _is_uint(costs[0]['num'], positive=True, maximum=0x7fffffff)):
                _fail('wallet-cost-invalid')
            cost_num = costs[0]['num']
            current_71 = _wallet_value(values, next_balances, next_sources, 71)
            if current_71 < cost_num:
                _fail('coins-insufficient')
            next_balances[71] = current_71 - cost_num
            next_sources[71] = 15009
        elif rewards and event['action'] not in ('point_claim', 'settle'):
            _fail('wallet-reward-invalid')

        updates = {}
        notes = []
        if rewards:
            if event['action'] not in ('point_claim', 'settle') or not effects['changed']:
                _fail('wallet-reward-invalid')
            for row in rewards:
                if (type(row) is not dict or set(row) != {'id', 'num'}
                        or not _is_uint(row['id'], positive=True)
                        or not _is_uint(row['num'], positive=True)):
                    _fail('wallet-reward-invalid')
                provider_id = grants.wallet_provider(row['id'])
                if provider_id is not None:
                    current_amount = _wallet_value(values, next_balances, next_sources, row['id'])
                    limit = 0x7fffffff if provider_id == 15009 else 0xffffffff
                    if current_amount > limit - row['num']:
                        _fail('wallet-overflow')

            projected = preview_values_with_balances(values, next_balances, next_sources)
            result = grants.grant_rewards(own, projected, rewards, tx['timestamp'])
            if result.own != own:
                _fail('unexpected-account-hero-grant')
            if any(cmd != 32009 for cmd in result.provider_updates):
                _fail('unexpected-provider-update')
            updates = deepcopy(result.provider_updates)
            notes = deepcopy(result.notifications)
            for ident, amount in result.wallet_rewards.items():
                source = grants.wallet_provider(ident)
                if source not in _WALLET_PROVIDERS or result.wallet_sources.get(ident) != source:
                    _fail('wallet-source')
                current_amount = _wallet_value(values, next_balances, next_sources, ident)
                limit = 0x7fffffff if source == 15009 else 0xffffffff
                if type(amount) is not int or amount <= 0 or current_amount > limit - amount:
                    _fail('wallet-overflow')
                next_balances[ident] = current_amount + amount
                next_sources[ident] = source

        trial = deepcopy(self)
        trial._state = after
        trial._provider_updates = updates
        trial._effects = {
            **deepcopy(effects),
            'items': deepcopy(rewards),
            'notifications': notes,
        }
        trial._changed = bool(effects['changed'])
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
        return {
            'effects': deepcopy(self._effects),
            'changed': self._changed,
            'state': deepcopy(self._state),
        }

    def private_state_dto(self):
        return deepcopy(self._state)

    def _merge(self, values, *, detached):
        if type(values) is not dict:
            _fail('render-invalid')
        if self._state is None:
            for command, raw in ((PROVIDER_COMMAND, self._provider),
                                 (POINTS_PROVIDER_COMMAND, self._points_provider)):
                if values.get(command) is None and raw is not None:
                    values[command] = deepcopy(raw) if detached else raw
            return values

        incoming_88305 = values.get(PROVIDER_COMMAND)
        if incoming_88305 is not None and type(incoming_88305) is not dict:
            _fail('render-invalid')
        view_owner = incoming_88305 if incoming_88305 is not None else self._provider
        if self._state['outside']['legacy_active']:
            if type(self._provider) is not dict:
                _fail('legacy-provider-missing')
            difficulty = self._provider.get('difficult')
        else:
            active = self._state['metadata']['active']
            difficulty = active['difficulty'] if active is not None else 0
        rendered_88305 = outside.render_outside(
            self._state['outside'],
            view_owner,
            current_difficulty=difficulty,
        )
        rendered_88309 = outside.render_points(self._state['outside'])
        values[PROVIDER_COMMAND] = deepcopy(rendered_88305) if detached else rendered_88305
        values[POINTS_PROVIDER_COMMAND] = deepcopy(rendered_88309) if detached else rendered_88309
        return values

    def render_into(self, values):
        return self._merge(values, detached=True)

    def replay_into(self, values):
        return self._merge(values, detached=False)


def make_intent(projector, action, body, now, own, values, balances, sources, *, rng=None):
    """Prepare one RogueTeam intent transaction after verifying full economy/profile preview."""
    if (type(projector) is not Projector or type(action) is not str
            or action not in intents.ACTIONS or type(body) is not dict):
        _fail('role-intent-invalid')
    state = projector.current(values, balances, sources, now, own=own)
    _save_id, indexed_points = _context(values)
    intents_ctx = {
        'item70': _wallet_value(values, balances, sources, 70),
        'item71': _wallet_value(values, balances, sources, 71),
        'indexed_points': indexed_points,
    }
    if action in intents.RUN_ACTIONS:
        intents_ctx = _run_context(values, own, balances, sources)
    event, _, _ = intents.prepare_intent(state, action, deepcopy(body), now, intents_ctx, rng=rng)
    tx = {
        'kind': 'rogueteam_v1',
        'target_id': intents.TEMPLATE_ID,
        'items': [],
        'timestamp': now,
        'request': {'intent': event},
    }
    validate_intent(tx)
    projector.preview(tx, own, values, balances, sources)
    return tx


__all__ = [
    'DEPENDENCY_PROVIDER_COMMANDS',
    'EXTRA_PROVIDER_COMMANDS',
    'NO_TASK_EFFECT',
    'POINTS_PROVIDER_COMMAND',
    'PROVIDER_COMMAND',
    'RENDER_LAST',
    'REPLAY_KEY',
    'RPC_SPECS',
    'RULES_DOCUMENT',
    'RULES_SHA256',
    'TRANSACTION_KINDS',
    'Projector',
    'allowed_targets',
    'make_intent',
    'validate_intent',
    'validate_transaction',
]
