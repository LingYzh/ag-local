"""Bounded APC-local floor draws for the unified intent-time random tape.

The caller owns the state/revision/rules binding and persistence of the tape.
This module never samples during replay and never opens a run or writes a save.
"""
from copy import deepcopy
from hashlib import sha256
import json

from . import h09_rogueteam as engine
from . import h09_rogueteam_events as events
from . import h09_rogueteam_pool301 as relics
from .h09_rogueteam_random import Tape
from .h09_rogueteam_rules import DATA_SHA256, FLOOR_LAYOUT, FLOOR_ROOMS, SERVICE_SOURCE_SHA256

ROOM_TYPES = (1, 2, 5, 7, 8, 6, 9)
ROOM_WEIGHTS = (30, 18, 13, 14, 12, 8, 5)
RULES_DOCUMENT = {
    'version': 1, 'kind': 'rogueteam-floor-preparation',
    'source_sha256': SERVICE_SOURCE_SHA256, 'floor_data_sha256': DATA_SHA256,
    'layout': FLOOR_LAYOUT, 'types': ROOM_TYPES, 'weights': ROOM_WEIGHTS,
    'source_methods': 'frozen APC generate_floor_map and _get_node_param; local map topology validated by engine.floor_intent',
    'fixed': 'col1 normal,col2 elite,col7 boss/final,col6 rest/shop exceptfloor3plot;floor2col4row3plot;other sampledplot becomeschoiceevent',
    'params': 'exact frozen per-floor room params;shop0;no unknown-room fallback or invented stage',
    'random': 'caller supplies Tape;integer weighted choices and ordered room domains persisted by outer intent;zero clock,ownership,SQL or history access',
    'scope': 'floor and bounded effect-choice preparation;run-time unseen event assignment and all action/economic proofs belong to unified facade',
    'effect_preparation': 'explicit Tape only; nested acquisition choices use the existing native pool domains; room-finish snapshot is after room counter increment and before moment10/11/13 effects; simulate11103 before gift and1310022 to bind exact sequential domains',
    'deferred_choices': 'strict RunDecisions(Tape) lazily binds single-action step_gain(10..15), sorted 4-mechanism Tape.sample(min3) returning [] without draws when exhausted, and prepare_finish_intent at the post-mark pre-effect snapshot; ignored with zero draws on non-finishing branches',
    'configured_drops': 'normal real battle program;elite real battle50/50 relic/program;boss program;normal exemption30/70 relic/program;elite exemption45/55;program quality uses frozen14..17 weights clamped to minimum tier',
    'candidate_policy': 'sample without replacement from the complete validated unowned domain;1310008 adds integer2 weight to native rarity>=3,1320005 adds3 to rarity<=1;explicit local replacement of APC random oversampling subset and owned fallback',
    'event_assignment': (
        'prepare_choice_event_assignment validates selectable or active-pending node_type=7 with explicit Tape; '
        'returns existing active/bound root or unseen initial param with zero draws, otherwise samples unseen 37-pool roots '
        'with full-37 fallback only when exhausted'
    ),
    'exhaustion_choices': (
        'RunDecisions.shop_restock verifies attrs[24]>0, shop payload, and exact sorted category unowned-unoffered '
        'eligible domain, returning {id:0} with zero draws when empty or drawing ID then discount(60..90); '
        'RunDecisions.reward_choices delegates to sample_candidates at the exact exhausted-primary first-deferred head boundary'
    ),
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
    ensure_ascii=True, separators=(',', ':')).encode('ascii')).hexdigest()


def prepare_floor(floor, tape):
    if type(floor) is not int or floor not in (1, 2, 3) or type(tape) is not Tape:
        raise ValueError('rogue-floor-preparation-invalid')
    choices = []
    for column, rows in enumerate(FLOOR_LAYOUT, 1):
        for row in rows:
            if column == 1:
                kind = 1
            elif column == 2:
                kind = 2
            elif column == 7:
                kind = 4 if floor == 3 else 3
            elif column == 6:
                kind = 8 if floor == 3 else tape.choice([6, 5])
            else:
                kind = tape.weighted_choice(ROOM_TYPES, ROOM_WEIGHTS)
            if floor == 2 and column == 4 and row == 3:
                kind = 8
            elif kind == 8 and not (floor == 3 and column == 6):
                kind = 7
            if kind == 5:
                param = 0
            else:
                room = {1: 1000 + floor, 2: 2000 + floor, 3: 3000 + floor,
                        4: 4003, 6: 6001, 7: 7000 + floor,
                        8: 8001 if floor == 3 else 8002, 9: 9000 + floor}[kind]
                param = tape.choice(FLOOR_ROOMS[str(room)]['params'])
            choices.append({'node_type': kind, 'param': param})
    return engine.floor_intent(floor, choices)


def _check_source(state, tape):
    if type(tape) is not Tape or not engine._basic_state_valid(state):
        raise ValueError('rogue-effect-preparation-invalid')


def prepare_relic_intent(state, item_id, tape):
    """Prepare acquisition choices; applying the relic remains the reducer's job."""
    _check_source(state, tape)
    if (type(item_id) is not int or item_id not in events.ALL_RELIC_IDS
            or item_id in state['other_items']):
        raise ValueError('rogue-effect-preparation-relic-invalid')
    if item_id not in relics.POOL301_ID_SET:
        return None
    simulated = deepcopy(state['treasures'])
    return events._build_nested_relic_intent(
        item_id, simulated, [row['id'] for row in simulated], tape)


def sample_candidates(state, candidates, count, tape, *, programs=False):
    """Draw a bounded exact domain without replacement and bind any native bias."""
    _check_source(state, tape)
    allowed = engine.ALL_PROGRAM_ID_SET if programs else engine.APC_RELIC_ID_SET
    if (type(programs) is not bool or type(candidates) not in (list, tuple)
            or any(type(item) is not int or item not in allowed for item in candidates)
            or len(candidates) != len(set(candidates))
            or type(count) is not int or not 0 <= count <= len(candidates)):
        raise ValueError('rogue-effect-preparation-domain-invalid')
    remaining = list(candidates)
    if not programs:
        return tape.sample(remaining, count)
    epic = relics.has_active_relic(state, 1310008)
    common = relics.has_active_relic(state, 1320005)
    result = []
    for _ in range(count):
        weights = [1 + (2 if epic and relics.treasure_default_rarity(item) >= 3 else 0)
                   + (3 if common and relics.treasure_default_rarity(item) <= 1 else 0)
                   for item in remaining]
        item = tape.weighted_choice(remaining, weights)
        remaining.remove(item)
        result.append(item)
    return result


def prepare_configured_drop(state, tape, *, exempt_node=None):
    """Prepare the primary branch, quality and window using the verified domain."""
    _check_source(state, tape)
    if exempt_node is None:
        node, _victory, _identity = engine._validate_configured_battle_reward_state(state)
        relic_chance = 50 if node['node_type'] == 2 else 0
        domain_builder = engine.configured_primary_drop_domain
        args = (state,)
    else:
        node = engine._validate_configured_exempt_entry(state, exempt_node)
        relic_chance = 30 if node['node_type'] == 1 else 45
        domain_builder = engine.configured_exemption_drop_domain
        args = (state, exempt_node)
    branch = ('relic' if relic_chance and
              tape.weighted_choice([0, 1], [relic_chance, 100 - relic_chance]) == 0
              else 'program')
    intent = {'branch': branch}
    if branch == 'program':
        minimum = {1: 1, 2: 2, 3: 3}[node['node_type']]
        intent['quality'] = max(minimum, tape.weighted_choice(
            [1, 2, 3, 4], engine.battle_treasure_weights(state)))
    domain = domain_builder(*args, **intent)
    choices = sample_candidates(state, domain['candidates'], domain['count'], tape,
                                programs=domain['reward_type'] == 'program')
    return {'drop_intent': intent, 'choices': choices}


def prepare_finish_intent(state, node_id, node_type, prior_owned, collection, tape):
    """Prepare finish choices at the actual completion boundary, without applying it.

    ``state`` already has its new room_passed_count, as in _finish_room_basic,
    but moment10/11/13 counters have not fired. The caller must supply that exact
    snapshot; this plan does not authenticate room completion or grant anything.
    """
    if type(tape) is not Tape or not engine._basic_state_valid(state, allow_finishing_node=True):
        raise ValueError('rogue-effect-preparation-invalid')
    if (type(node_id) is not int or node_id <= 0 or type(node_type) is not int
            or not 1 <= node_type <= 11 or type(prior_owned) not in (set, frozenset)
            or not engine._basic_relics_valid(list(prior_owned))
            or not engine._collection_valid(collection)
            or type(state.get('room_passed_count')) is not int
            or not 1 <= state['room_passed_count'] <= 0xffffffff):
        raise ValueError('rogue-effect-preparation-finish-invalid')
    matches = [node for node in state['nodes'] if node['node_id'] == node_id]
    if (state.get('phase') != 'active' or state.get('pending') is not None
            or state.get('battle_attempt') is not None or state.get('battle_victory') is not None
            or state['node_id'] != node_id or len(matches) != 1
            or matches[0]['node_type'] != node_type or matches[0]['state'] != 3):
        raise ValueError('rogue-effect-preparation-finish-invalid')
    simulated = deepcopy(state)
    runtime = relics.ensure_runtime(simulated)
    if relics._node_key(simulated, node_id) in runtime['completed_nodes']:
        return None
    active = prior_owned - set(runtime['expired_items'])
    if 11103 in simulated.get('unlocked_tech', ()) and simulated['room_passed_count'] % 5 == 0:
        target = next((row for row in simulated['treasures']
                       if row['rare'] == 1 and
                       engine.ITEMS[str(row['id'])]['sub_type'] == 1), None)
        if target is not None:
            target['rare'] = 2
    intent = {}
    if node_type == 7 and 1310016 in active:
        counter = runtime['counters'].get('13100161', {}).get('moment_time', 0)
        if (counter + 1) % relics.POOL301_EFFECTS[13100161]['gap'] == 0:
            available = relics.pool301_candidates(simulated['other_items'])
            if available:
                gift = tape.choice(available)
                nested = prepare_relic_intent(simulated, gift, tape)
                intent['pool301_gift'] = gift
                if nested is not None:
                    intent['relic_intent'] = nested
                relics.apply_relic_acquisition(simulated, gift, collection, relic_intent=nested)
    if 1310022 in active:
        counter = runtime['counters'].get('13100222', {}).get('moment_time', 0)
        if (counter + 1) % relics.POOL301_EFFECTS[13100222]['gap'] == 0:
            available = relics.upgradeable_treasure_ids(simulated['treasures'])
            if available:
                intent['upgrade_target'] = tape.choice(available)
    return intent or None


def prepare_choice_event_assignment(state, target, tape):
    """Prepare the entry root for a choice room (``node_type=7``) using ``tape``."""
    if type(tape) is not Tape:
        raise ValueError('rogue-event-assignment-invalid')
    domain = engine._choice_assignment_domain(state, target)
    if domain['mode'] in ('active_pending', 'already_bound', 'bind_current'):
        return domain['candidates'][0]
    return tape.choice(list(domain['candidates']))


class RunDecisions:
    """Deferred single-action choice source backed solely by a caller Tape."""

    def __init__(self, tape):
        if type(tape) is not Tape:
            raise ValueError('rogue-effect-preparation-invalid')
        self._tape = tape
        self._step_gain = None

    def step_gain(self):
        if self._step_gain is None:
            self._step_gain = self._tape.randint(10, 15)
        return self._step_gain

    def mechanism_choices(self, state):
        _check_source(state, self._tape)
        unowned = sorted(
            item for item in engine._MECHANISM_IDS if item not in state['other_items'])
        if not unowned:
            return []
        return self._tape.sample(unowned, min(3, len(unowned)))

    def finish_intent(self, state, node_id, node_type, prior_owned, collection):
        return prepare_finish_intent(
            state, node_id, node_type, prior_owned, collection, self._tape)

    def shop_restock(self, state, index, eligible):
        _check_source(state, self._tape)
        pending = state.get('pending') if isinstance(state, dict) else None
        val24 = state.get('attrs', {}).get(24, 0)
        if (type(index) is not int or type(val24) is not int or val24 <= 0 or
                not isinstance(pending, dict) or pending.get('kind') != 'shop' or
                pending.get('queue')):
            raise ValueError('rogue-effect-preparation-domain-invalid')
        payload = pending.get('payload')
        if not engine._shop_payload_valid(payload, allow_restock=True, state=state):
            raise ValueError('rogue-effect-preparation-domain-invalid')
        offers = payload['offers']
        if not 1 <= index <= len(offers) or offers[index - 1]['id'] <= 0 or offers[index - 1]['sold'] is not False:
            raise ValueError('rogue-effect-preparation-domain-invalid')
        treasure_slots, _ = engine._shop_slot_counts(state)
        pool = engine.SHOP['treasures'] if index <= treasure_slots else engine.SHOP['relics']
        owned = {t['id'] for t in state['treasures']} | set(state['other_items'])
        offered = {row['id'] for row in offers if row['id'] > 0}
        expected = sorted(pid for pid in pool if pid not in owned and pid not in offered)
        if (not isinstance(eligible, list) or any(type(pid) is not int for pid in eligible) or
                eligible != expected):
            raise ValueError('rogue-effect-preparation-domain-invalid')
        if not expected:
            return {'id': 0}
        rid = self._tape.choice(expected)
        discount = self._tape.choice([60, 70, 80, 90])
        return {'id': rid, 'discount': discount}

    def reward_choices(self, state, candidates, count, *, programs=False):
        return sample_candidates(state, candidates, count, self._tape, programs=programs)
