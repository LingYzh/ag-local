"""Pure battle actions called only by the existing Rogue run-intent owner.

The TCP/UDP bridge authenticates the battle lease. This module consumes its
explicit identity/report and completes victory plus drops in one candidate.
No isolated victory fact is published between those two operations.
"""
from copy import deepcopy
from hashlib import sha256
import json

from . import h09_rogueteam as engine
from . import h09_rogueteam_preparation as preparation

ACTIONS = frozenset(('battle_enter', 'battle_result'))
_ENTER_FIELDS = {'battle_type', 'destination', 'battle_times', 'bid', 'attempt', 'team'}
_REPORT_FIELDS = {'record_data_ids', 'record_data_numbers', 'characters', 'resurrect_times'}


def _fail(code):
    raise ValueError('rogue-battle-action-' + code)


def validate_body(action, body):
    if type(action) is not str or action not in ACTIONS or type(body) is not dict:
        _fail('body-invalid')
    if action == 'battle_enter':
        if (set(body) != _ENTER_FIELDS
                or type(body['battle_type']) is not int or body['battle_type'] != 78
                or type(body['battle_times']) is not int or body['battle_times'] != 1
                or type(body['destination']) is not int or not 0 < body['destination'] <= 0xffffffff
                or type(body['bid']) is not int or not 0 < body['bid'] < 1 << 52
                or type(body['attempt']) is not int or not 0 < body['attempt'] < (1 << 64) - 1
                or type(body['team']) is not list or not 1 <= len(body['team']) <= 3):
            _fail('entry-invalid')
        seen = set()
        for row in body['team']:
            if (type(row) is not dict or set(row) != {'hero_id', 'temp_id'}
                    or type(row['hero_id']) is not int or not 0 < row['hero_id'] <= 0xffffffff
                    or type(row['temp_id']) is not int or not 0 <= row['temp_id'] <= 0xffffffff
                    or row['hero_id'] in seen):
                _fail('team-invalid')
            seen.add(row['hero_id'])
        return
    if (set(body) != {'identity', 'result', 'report'} or type(body['identity']) is not dict
            or type(body['result']) is not int or body['result'] not in (1, 2, 3)
            or type(body['report']) is not dict or set(body['report']) != _REPORT_FIELDS):
        _fail('result-invalid')
    report = body['report']
    ids, numbers = report['record_data_ids'], report['record_data_numbers']
    if (type(ids) is not list or type(numbers) is not list or len(ids) != len(numbers)
            or len(ids) > 4096
            or any(type(n) is not int or not 0 <= n <= 0xffffffff for n in ids + numbers)
            or len(ids) != len(set(ids))
            or type(report['resurrect_times']) is not int or not 0 <= report['resurrect_times'] <= 0xffffffff):
        _fail('report-invalid')
    chars = report['characters']
    if chars is not None:
        if type(chars) is not list or not 1 <= len(chars) <= 3:
            _fail('characters-invalid')
        for row in chars:
            if (type(row) is not dict or set(row) != {'hero_id', 'hp', 'max_hp'}
                    or type(row['hero_id']) is not int or not 0 < row['hero_id'] <= 0xffffffff
                    or type(row['hp']) is not int or type(row['max_hp']) is not int
                    or not 0 <= row['hp'] <= row['max_hp'] <= engine.MAX_VALUE or row['max_hp'] == 0):
                _fail('characters-invalid')


def apply(active, action, body, collection, cross_run_context, tape):
    validate_body(action, body)
    decisions = preparation.RunDecisions(tape)
    if action == 'battle_enter':
        candidate = deepcopy(active)
        # A cold read preserves the orphan lease. An explicit authenticated
        # entry replaces it without refunding/replaying any previous effects.
        # The outer session bridge invalidates the old UDP lease first.
        if candidate.get('battle_attempt') is not None:
            if (candidate.get('battle_victory') is not None
                    or body['bid'] == candidate['battle_attempt'].get('bid')):
                _fail('lease-replacement-invalid')
            candidate['battle_attempt'] = None
        candidate, identity = engine.prepare_battle(candidate, **body)
        return candidate, {'battle': identity}, []

    candidate, evidence, frames = engine.apply_battle_result(
        active, body['identity'], body['result'], body['report'])
    if body['result'] != 1:
        # Loss/quit persists only the reported HP/energy/max and the consumed
        # attempt. The same room can be attempted again with a fresh lease.
        snapshot = engine.initialization_notifications({'active': candidate})
        frames.extend(snapshot)
        return candidate, {'battle': evidence}, frames

    pending = candidate.get('pending')
    if pending is not None:
        if pending['kind'] != 'battle':
            _fail('victory-head-invalid')
        domain = engine.configured_event_battle_drop_domain(candidate)
        choices = (preparation.sample_candidates(candidate, domain['candidates'],
            domain['count'], tape, programs=True) if domain['required'] else None)
        candidate, effect, dropped = engine.resolve_configured_event_battle(candidate,
            choices=choices, collection=collection, cross_run_context=cross_run_context,
            finish_gain=decisions, mechanism_choices=decisions, finish_intent=decisions)
    else:
        node = engine._current_state_node(candidate)
        if node['node_type'] == 4:
            candidate = engine.finish_configured_final_boss(candidate, decisions.step_gain(),
                collection=collection, finish_intent=decisions)
            effect, dropped = {}, engine.final_boss_notifications(candidate, before=active)
        elif node['node_type'] == 11:
            candidate, effect, dropped = engine.settle_disaster_battle(candidate,
                decisions.step_gain(), collection=collection,
                mechanism_choices=decisions, finish_intent=decisions)
        else:
            drop = preparation.prepare_configured_drop(candidate, tape)
            victory = candidate
            candidate = engine.prepare_configured_battle_reward(
                candidate, drop['drop_intent'], drop['choices'], decisions.step_gain(),
                collection=collection, mechanism_choices=decisions,
                finish_intent=decisions, deferred_head_choices=decisions)
            effect = {}
            dropped = engine.configured_battle_reward_notifications(victory, candidate)
    if candidate.get('battle_victory') is not None or candidate.get('battle_attempt') is not None:
        _fail('victory-not-consumed')
    frames.extend(dropped)
    return candidate, dict(effect, battle=evidence), frames


RULES_DOCUMENT = {
    'version': 1, 'kind': 'rogueteam-battle-actions', 'actions': sorted(ACTIONS),
    'entry': 'type78/node destination/exact living team; native session bridge owns bid and ownership; explicit fresh bid may replace orphan attempt',
    'victory': 'report plus configured rewards/final room in one candidate, no published intermediate victory',
    'loss': 'reported HP,80 absolute energy including0,88 max survive; no score/drop/room completion',
    'random': 'one explicit Tape; actual post-report candidate domains and deferred completion source',
    'exhaustion': 'empty primary consumes actual first deferred domain lazily; empty total pool finishes without fabricated grants',
    'preparation': preparation.RULES_SHA256,
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
    separators=(',', ':'), ensure_ascii=True).encode('ascii')).hexdigest()
