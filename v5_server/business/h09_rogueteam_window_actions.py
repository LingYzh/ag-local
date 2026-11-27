"""Pure dispatcher for the four native RogueTeam window actions.

This module owns no request handler, state store, history, wallet, clock, or
random source.  Its caller supplies the verified active state, permanent
collection, cross-run context, and one intent-time Tape.  Existing reducers
remain the only owners of game-state transitions and action effects.
"""
from copy import deepcopy
from hashlib import sha256
import json

from . import h09_rogueteam as engine
from . import h09_rogueteam_controls as controls
from . import h09_rogueteam_preparation as preparation
from .h09_rogueteam_random import Tape

ACTIONS = frozenset(('claim', 'reroll', 'floor', 'plot'))
UINT32_MAX = 0xffffffff
_BODY_FIELDS = {
    'claim': frozenset(('event_id', 'param_arg')),
    'reroll': frozenset(('event_id',)),
    'floor': frozenset(('sign',)),
    'plot': frozenset(),
}

RULES_DOCUMENT = {
    'version': 1,
    'kind': 'rogueteam-window-actions',
    'actions': sorted(ACTIONS),
    'native_bodies': {
        'claim': '88200 exact event_id,param_arg uint32; actual candidate ID takes precedence over a legal 1-based offered index',
        'reroll': '88202 exact event_id=1; configured/source-aware full unowned program domain; preserve window count and tier floor',
        'floor': '88008 exact sign=1,2,3; ordinary floor advance, ending re-render, or bound story-map switch',
        'plot': '88218 exact empty body; configured ending_plot only; 88219 result=0 once',
    },
    'claim': 'pending kind binds event_id: treasure1,relic2,mechanism11; recruit3 deliberately deferred; stale and foreign heads rejected by engine pending validators',
    'configured_reward': 'prepare a relic intent once, obtain the true sequential followup domain from configured_followup_reward_domain, sample that exact domain, then call the configured claim reducer once',
    'legacy_reward': 'source-less treasure/relic heads use their real battle claim reducers without changing payload or inventing source fields',
    'decisions': 'one strict RunDecisions(Tape) is passed as mechanism_choices and finish_intent where reducers may finish a room; stored step_gain is never redrawn',
    'reroll': controls.RULES_SHA256,
    'preparation': preparation.RULES_SHA256,
    'purity': 'no SQL, clock, history, grant, wallet, internal RNG, second state engine, or input mutation',
    'effects': 'return reducer effect unchanged; non-economic floor/plot/re-render actions return None',
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
    separators=(',', ':'), ensure_ascii=True).encode('ascii')).hexdigest()


def _fail(code):
    raise ValueError('rogue-window-action-' + code)


def validate_body(action, body):
    """Validate the exact native request body without accepting bool-as-int."""
    if type(action) is not str or action not in ACTIONS or type(body) is not dict:
        _fail('body-invalid')
    if set(body) != _BODY_FIELDS[action]:
        _fail('body-fields-invalid')
    if action == 'plot':
        return
    fields = ('event_id', 'param_arg') if action == 'claim' else (
        ('event_id',) if action == 'reroll' else ('sign',))
    if any(type(body[field]) is not int or not 0 <= body[field] <= UINT32_MAX
           for field in fields):
        _fail('body-value-invalid')
    if action == 'floor' and body['sign'] not in (1, 2, 3):
        _fail('floor-sign-invalid')


def _ack_once(frames, command, payload):
    if type(frames) not in (list, tuple):
        _fail('frames-invalid')
    matches = [frame for frame in frames
               if type(frame) in (list, tuple) and len(frame) == 2
               and frame[0] == command]
    if len(matches) != 1 or matches[0][1] != payload:
        _fail('success-ack-invalid')
    return list(frames)


def _with_ack(frames, command, payload):
    if type(frames) not in (list, tuple) or any(
            type(frame) in (list, tuple) and len(frame) == 2 and frame[0] == command
            for frame in frames):
        _fail('success-ack-invalid')
    result = list(frames)
    result.append((command, deepcopy(payload)))
    return result


def _select_offered_id(candidates, param_arg):
    if (type(candidates) is not list or not candidates
            or any(type(item) is not int or not 0 < item <= UINT32_MAX for item in candidates)
            or len(candidates) != len(set(candidates))):
        _fail('candidate-window-invalid')
    if param_arg in candidates:
        return param_arg
    if 1 <= param_arg <= len(candidates):
        return candidates[param_arg - 1]
    _fail('candidate-not-offered')


def _claim_event_id(pending):
    kind = pending.get('kind')
    if kind == 'mechanism':
        return 11
    if kind == 'recruit':
        return 3
    if kind == 'reward':
        reward_type = pending.get('payload', {}).get('reward_type')
        return {'treasure': 1, 'relic': 2}.get(reward_type)
    return None


def _claim(active, body, collection, cross_run_context, tape):
    pending = engine.validate_pending(active)
    expected_event_id = _claim_event_id(pending)
    if expected_event_id is None or body['event_id'] != expected_event_id:
        _fail('event-id-head-mismatch')
    if pending['kind'] == 'recruit':
        _fail('recruit-deferred')

    choices = pending['payload'].get('candidates')
    item_id = _select_offered_id(choices, body['param_arg'])
    revision = pending['revision']
    if not engine._collection_valid(collection):
        _fail('collection-invalid')
    decisions = preparation.RunDecisions(tape)

    if pending['kind'] == 'mechanism':
        candidate, effect, frames = engine.claim_threshold_mechanism(
            active, revision, item_id, collection, finish_intent=decisions)
        return candidate, effect, _ack_once(frames, 88201, {'result': 0, 'window_opt': True})

    engine.authorize_pending_action(active, 'reward', revision, [item_id])
    payload = pending['payload']
    is_relic = payload['reward_type'] == 'relic'
    relic_intent = (preparation.prepare_relic_intent(active, item_id, tape)
                    if is_relic else None)

    if 'source' in payload:
        domain = engine.configured_followup_reward_domain(
            active, revision, item_id, collection, relic_intent=relic_intent)
        followup_choices = None
        if domain['required']:
            followup_choices = preparation.sample_candidates(
                active, domain['candidates'], domain['count'], tape,
                programs=domain['reward_type'] == 'program')
        candidate, effect, frames = engine.claim_configured_reward(
            active, revision, item_id, collection,
            relic_intent=relic_intent,
            followup_choices=followup_choices,
            mechanism_choices=decisions,
            finish_intent=decisions,
            cross_run_context=cross_run_context)
    elif is_relic:
        candidate, effect, frames = engine.claim_battle_relic(
            active, revision, item_id, collection,
            relic_intent=relic_intent,
            mechanism_choices=decisions,
            finish_intent=decisions)
    else:
        candidate, effect, frames = engine.claim_battle_treasure(
            active, revision, item_id, collection,
            mechanism_choices=decisions,
            finish_intent=decisions)
    return candidate, effect, _ack_once(frames, 88201, {
        'result': 0, 'window_opt': candidate.get('pending') is None,
    })


def _reroll_domain(active, pending):
    payload = pending['payload']
    if payload.get('reward_type') != 'treasure':
        _fail('reroll-reward-type-invalid')
    node = engine._current_state_node(active)
    if not isinstance(node, dict):
        _fail('reroll-node-invalid')
    source = payload.get('source')
    if source == 'primary':
        min_tier = {1: 1, 2: 2, 3: 3}.get(node.get('node_type'))
        if min_tier is None:
            _fail('reroll-source-node-invalid')
    elif source in ('event_program', 'tech_10399'):
        min_tier = 1
    elif 'source' not in payload:
        # The source-less legacy battle window is bounded by its actual room.
        # Event-room treasure windows have no elite/boss minimum tier.
        min_tier = {1: 1, 2: 2, 3: 3, 6: 1, 7: 1, 8: 1, 9: 1}.get(
            node.get('node_type'))
        if min_tier is None:
            _fail('reroll-legacy-node-invalid')
    else:
        _fail('reroll-source-invalid')
    unowned = engine.configured_program_candidates(active['treasures'])
    return [item for item in unowned
            if engine.ITEMS[str(item)]['sub_type'] >= min_tier]


def _reroll(active, body, collection, tape):
    if body['event_id'] != 1:
        _fail('reroll-event-id-invalid')
    pending = engine.validate_pending(active)
    pending = engine.check_pending_action(active, 'reward', pending['revision'])
    if (active.get('phase') != 'active' or not engine._basic_state_valid(active)
            or active.get('battle_attempt') is not None
            or active.get('battle_victory') is not None
            or not engine._collection_valid(collection)):
        _fail('reroll-state-invalid')
    attrs = active.get('attrs')
    if type(attrs) is not dict or type(attrs.get(7)) is not int or attrs[7] <= 0:
        _fail('reroll-reset-points-empty')
    current = pending['payload'].get('candidates')
    if type(current) is not list or not current:
        _fail('reroll-window-invalid')
    domain = _reroll_domain(active, pending)
    choices = preparation.sample_candidates(
        active, domain, len(current), tape, programs=True)
    candidate, effect, frames = controls.reroll_treasure(
        active, pending['revision'], 1, choices, collection)
    return candidate, effect, _with_ack(frames, 88203, {'result': 0})


def _floor(active, body, tape):
    sign = body['sign']
    if sign in (2, 3):
        candidate, effect, frames = engine.switch_story_map(active, sign)
    elif active.get('phase') in ('ending_plot', 'ready_settle'):
        candidate, effect = deepcopy(active), None
        frames = engine.ending_next_notifications(active)
    elif (active.get('phase') == 'active' and active.get('floor_state') == 1
          and type(active.get('floor')) is int and active['floor'] in (1, 2)):
        nodes = active.get('nodes')
        other_nodes = active.get('other_nodes', [])
        if (active.get('hidden') is not False or active.get('node_id') != 0
                or active.get('pending') is not None
                or active.get('battle_attempt') is not None
                or active.get('battle_victory') is not None
                or active.get('map_switch') is not None
                or not engine._basic_state_valid(active)
                or type(nodes) is not list or not nodes
                or any(not isinstance(node, dict) or type(node.get('state')) is not int
                       or node['state'] not in (2, 3) for node in nodes)
                or not any(node.get('col') == 7 and node.get('node_type') == 3
                           and node['state'] == 3 for node in nodes)
                or (other_nodes and (not engine._story_relay_node_valid(other_nodes)
                                     or other_nodes[0].get('state') != 3))):
            _fail('floor-state-invalid')
        next_floor = preparation.prepare_floor(active['floor'] + 1, tape)
        candidate = engine.advance_floor(active, next_floor)
        effect = None
        frames = engine.next_floor_notifications(candidate)
    else:
        _fail('floor-state-invalid')
    return candidate, effect, _ack_once(frames, 88009, {'result': 0})


def _plot(active):
    candidate = engine.confirm_configured_ending_plot(active)
    return candidate, None, [(88219, {'result': 0})]


def apply(active, action, body, collection, cross_run_context, tape):
    """Apply one exact native window action through its existing pure reducer.

    ``candidate`` is detached from ``active``.  ``effect`` is the reducer's
    effect object, or ``None`` for floor navigation/plot confirmation.  The
    returned frames contain exactly one successful ACK for the accepted action.
    """
    validate_body(action, body)
    if type(active) is not dict:
        _fail('active-invalid')
    if type(tape) is not Tape:
        _fail('tape-invalid')
    if action == 'claim':
        return _claim(active, body, collection, cross_run_context, tape)
    if action == 'reroll':
        return _reroll(active, body, collection, tape)
    if action == 'floor':
        return _floor(active, body, tape)
    return _plot(active)
