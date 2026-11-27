"""Pure Rogue battle boundary, not a registered RPC handler or a run engine.

Callers own frame preflight and one atomic commit of the returned candidate.
No normal battle rewards are produced here.  A successful battle returns a
fact for the future node-settlement engine; it never completes a node itself.
"""
from copy import deepcopy
import json
from uuid import UUID
from .h09_rogueteam_rules import BATTLE_STAGE_TYPES, CLIENT_AFFIX_ITEMS, EVENT_10010, EVENT_10040, FLOOR_LAYOUT, FLOOR_ROOMS, ITEMS, POLICY_VERSION, SHOP
from . import h09_rogueteam_event_data as ed
from . import h09_rogueteam_events as ev
from . import h09_rogueteam_heroes as hero_rules
from . import h09_rogueteam_progression as progression
from . import h09_rogueteam_run_facts as run_facts
from .h09_rogueteam_pool301 import (
    POOL301_ID_SET,
    POOL301_IDS,
    apply_battle_victory_effects,
    apply_recruit_bonus,
    apply_relic_acquisition,
    apply_room_enter_effects,
    apply_room_finish_effects,
    compute_shop_price,
    effect_list_delta,
    ensure_runtime,
    expire_owned_relic,
    has_active_relic,
    pool301_candidates,
    runtime_valid,
    sample_pool301_relic,
    sample_treasure_pool,
    sync_effects,
    treasure_default_rarity,
    trigger_piggy_stage,
)
from ..network.framing import ServerFrame, encode_server_frame

MAX_VALUE = 0x7fffffff
_IDENTITY_FIELDS = ('save_id', 'run_id', 'floor', 'hidden', 'map_id', 'node_id',
                    'stage', 'bid', 'attempt', 'tactic_camp', 'pending_revision')
_PENDING_KINDS = frozenset(('event', 'shop', 'recruit', 'reward', 'battle', 'mechanism', 'discard'))
_MECHANISM_IDS = frozenset((1200001, 1200002, 1200003, 1200004))
_STORY_ENDING_STAGES = {1: 4103301, 2: 4103302, 3: 4103303, 6: 4103304}
_STORY_ENDING_ROOMS = {1: 4001, 2: 4002, 3: 4003, 6: 4004}
ALL_PROGRAM_IDS = tuple(sorted(int(key) for key, cfg in ITEMS.items() if cfg.get('type') == 4))
ALL_PROGRAM_ID_SET = frozenset(ALL_PROGRAM_IDS)
APC_RELIC_IDS = tuple(sorted(POOL301_ID_SET | ed.POOL302_ID_SET))
APC_RELIC_ID_SET = frozenset(APC_RELIC_IDS)
_CONFIGURED_REWARD_SOURCES = frozenset(('primary', 'event_program', 'relic_1310017', 'boss_relic', 'tech_10399'))
_DEFERRED_SOURCE_SPECS = {
    'relic_1310017': ('relic', 1),
    'boss_relic': ('relic', 1),
    'tech_10399': ('program', 2),
}


def _wire_attr_list(attrs):
    return [{'attr_id': key, 'value': value & 0xFFFFFFFF} for key, value in sorted(attrs.items())]


def _node_is_exempted_on_current_map(state, node_id):
    if type(node_id) is not int:
        return False
    exempted = state.get('exempted_nodes')
    if not isinstance(exempted, list):
        return False
    return any(
        isinstance(rec, dict) and
        rec.get('save_id') == state.get('save_id') and
        rec.get('run_id') == state.get('run_id') and
        rec.get('floor') == state.get('floor') and
        rec.get('hidden') is state.get('hidden') and
        rec.get('map_id') == state.get('map_id') and
        rec.get('node_id') == node_id
        for rec in exempted
    )


def _render_wire_maps(state):
    """Render stable wire map identities while masking configured auto-exempt stages as param=0."""
    if not isinstance(state, dict) or type(state.get('hidden', False)) is not bool:
        raise ValueError('rogue-map-render-invalid')
    nodes = state.get('nodes')
    other_nodes = state.get('other_nodes', [])
    if not isinstance(nodes, list) or not isinstance(other_nodes, list):
        raise ValueError('rogue-map-render-invalid')
    wire_active = deepcopy(nodes)
    wire_other = deepcopy(other_nodes)
    if 'run_config' in state:
        attrs = state.get('attrs')
        rem_quota = attrs.get(28, 0) if isinstance(attrs, dict) and type(attrs.get(28, 0)) is int else 0
        active_exempt_ids = {
            rec['node_id']
            for rec in (state.get('exempted_nodes') or ())
            if (isinstance(rec, dict) and type(rec.get('node_id')) is int and
                rec.get('save_id') == state.get('save_id') and
                rec.get('run_id') == state.get('run_id') and
                rec.get('floor') == state.get('floor') and
                rec.get('hidden') is state.get('hidden') and
                rec.get('map_id') == state.get('map_id'))
        }
        for node in wire_active:
            if (isinstance(node, dict) and node.get('state') != 3 and
                    ((rem_quota > 0 and node.get('node_type') in (1, 2)) or
                     node.get('node_id') in active_exempt_ids)):
                node['param'] = 0
        if rem_quota > 0:
            for node in wire_other:
                if isinstance(node, dict) and node.get('state') != 3 and node.get('node_type') in (1, 2):
                    node['param'] = 0
    if state.get('hidden', False):
        return wire_other, wire_active
    return wire_active, wire_other


def _wire_main_map(state):
    return _render_wire_maps(state)[0]


def _wire_map_update(state):
    main, relay = _render_wire_maps(state)
    return {'map_info': main, 'second_map_info': relay}


def _story_relay_node_valid(nodes):
    if not isinstance(nodes, list) or len(nodes) != 1:
        return False
    node = nodes[0]
    if (not isinstance(node, dict) or
            set(node) != {'node_id', 'col', 'row', 'node_type', 'state', 'param', 'next_id_list'} or
            not _uint(node.get('node_id'), 2**32 - 1) or node['node_id'] < 900001 or
            any(type(node.get(key)) is not int for key in ('col', 'row', 'node_type', 'state', 'param')) or
            node['col'] != 1 or node['row'] != 3 or node['node_type'] != 8 or
            node['state'] not in (0, 1, 3) or node['param'] != 60030 or
            not isinstance(node.get('next_id_list'), list) or
            any(not _uint(target, 2**32 - 1) for target in node['next_id_list']) or
            node['next_id_list']):
        return False
    return True


def _battle_room_original_stage_valid(floor, node_type, stage):
    if (type(floor) is not int or floor not in (1, 2, 3) or
            type(node_type) is not int or node_type not in (1, 2, 3) or
            type(stage) is not int or (node_type, stage) not in BATTLE_STAGE_TYPES):
        return False
    room = FLOOR_ROOMS.get(str(node_type * 1000 + floor))
    return isinstance(room, dict) and stage in room.get('params', ())


def _silenced_override_node_valid(state, node, nid, rec):
    if (not isinstance(state, dict) or state.get('phase') != 'active' or
            state.get('hidden') is not False or type(state.get('floor')) is not int or
            state['floor'] not in (1, 2, 3) or state.get('pending') is not None or
            type(nid) is not int or nid <= 0 or nid != state.get('node_id') or
            _node_is_exempted_on_current_map(state, nid)):
        return False
    if (not isinstance(node, dict) or node.get('node_id') != nid or
            type(node.get('state')) is not int or node['state'] != 0 or
            not isinstance(rec, dict) or
            set(rec) != {'original_node_type', 'original_stage', 'effective_stage'} or
            any(type(rec[k]) is not int for k in ('original_node_type', 'original_stage', 'effective_stage'))):
        return False
    orig_type = rec['original_node_type']
    orig_stage = rec['original_stage']
    eff_stage = rec['effective_stage']
    if (node.get('node_type') != orig_type or node.get('param') != eff_stage or
            not _battle_room_original_stage_valid(state['floor'], orig_type, orig_stage)):
        return False
    rt = state.get('effect_runtime')
    if not isinstance(rt, dict):
        return False
    if eff_stage == 4101101:
        return (orig_type in (1, 2, 3) and has_active_relic(state, 1310046) and
                type(rt.get('silence_remaining')) is int and rt['silence_remaining'] in (1, 2))
    if eff_stage == 4105101:
        attrs = state.get('attrs')
        counters = rt.get('counters')
        expired = rt.get('expired_items')
        return (orig_type == 1 and 1310056 in state.get('other_items', ()) and
                not has_active_relic(state, 1310056) and
                isinstance(expired, list) and 1310056 in expired and
                isinstance(counters, dict) and counters.get('13100561') == {'moment_time': 1, 'calc_value': 1} and
                isinstance(attrs, dict) and type(attrs.get(32, 0)) is int and attrs.get(32, 0) == 0)
    return False


def _validate_and_restore_stage_overrides(state):
    """Verify current-node stage overrides and return a detached map copy with original params restored."""
    if not isinstance(state, dict):
        return None
    nodes = state.get('nodes')
    if not isinstance(nodes, list):
        return None
    restorations = {}
    rt = state.get('effect_runtime')
    silenced = rt.get('silenced_nodes') if isinstance(rt, dict) else None
    if silenced:
        if not isinstance(silenced, dict) or len(silenced) != 1:
            return None
        nid_str, rec = next(iter(silenced.items()))
        if type(nid_str) is not str or not nid_str.isdigit() or str(int(nid_str)) != nid_str:
            return None
        nid = int(nid_str)
        matches = [n for n in nodes if isinstance(n, dict) and n.get('node_id') == nid]
        if len(matches) != 1 or not _silenced_override_node_valid(state, matches[0], nid, rec):
            return None
        restorations[nid] = rec['original_stage']
    pending = state.get('pending')
    if isinstance(pending, dict) and pending.get('kind') == 'battle':
        payload = pending.get('payload')
        if (state.get('phase') != 'active' or state.get('hidden') is not False or
                type(state.get('floor')) is not int or state['floor'] not in (1, 2, 3) or
                not _event_battle_payload_valid(payload) or
                any(pending.get(k) != state.get(k) for k in ('run_id', 'floor', 'hidden', 'map_id', 'node_id')) or
                type(state.get('node_id')) is not int or state['node_id'] <= 0):
            return None
        matches = [n for n in nodes if isinstance(n, dict) and n.get('node_id') == state['node_id']]
        if len(matches) != 1:
            return None
        node = matches[0]
        if (type(node.get('state')) is not int or node['state'] != 1 or
                type(node.get('node_type')) is not int or node['node_type'] not in (6, 7, 8, 9) or
                type(node.get('param')) is not int or
                node['param'] != payload['stage'] or node['param'] != ev.DEFAULT_EVENT_BATTLE_STAGE):
            return None
        restorations[state['node_id']] = payload['original_node_param']
    if not restorations:
        return nodes
    return [
        dict(node, param=restorations[node['node_id']])
        if isinstance(node, dict) and node.get('node_id') in restorations else
        (dict(node) if isinstance(node, dict) else node)
        for node in nodes
    ]


def _consume_silenced_node_override(candidate, node_id):
    """Restore node['param'] from a temporary override record before removing the record."""
    rt = candidate.get('effect_runtime') if isinstance(candidate, dict) else None
    silenced = rt.get('silenced_nodes') if isinstance(rt, dict) else None
    if not isinstance(silenced, dict):
        return
    rec = silenced.pop(str(node_id), None)
    if not isinstance(rec, dict):
        return
    orig_stage = rec.get('original_stage')
    if type(orig_stage) is int:
        for node in candidate.get('nodes', ()):
            if isinstance(node, dict) and node.get('node_id') == node_id:
                node['param'] = orig_stage
                break


def _story_main_map_valid(nodes, *, state=None):
    if not isinstance(nodes, list) or len(nodes) != 14:
        return False
    if any(not isinstance(node, dict) or
           set(node) != {'node_id', 'col', 'row', 'node_type', 'state', 'param', 'next_id_list'} or
           not _uint(node.get('node_id'), 2**32 - 1) or
           any(type(node.get(key)) is not int for key in ('col', 'row', 'node_type', 'state', 'param')) or
           node['state'] not in (0, 1, 2, 3) or
           not isinstance(node.get('next_id_list'), list) or
           any(not _uint(target, 2**32 - 1) for target in node['next_id_list']) for node in nodes):
        return False
    if state is None:
        floor = 2
    else:
        if not isinstance(state, dict):
            return False
        floor = state.get('floor')
        if type(floor) is not int or floor not in (1, 2, 3) or not ev.event_runtime_valid(state):
            return False
    detached = [dict(node) for node in nodes]
    if floor == 3 and state is not None:
        boss = next((node for node in detached if node['node_id'] == 703), None)
        if boss is None or boss['node_type'] != 4:
            return False
        ending_id = state.get('ending_id')
        if ending_id is not None:
            if type(ending_id) is not int or ending_id not in _STORY_ENDING_STAGES:
                return False
            if boss['param'] != _STORY_ENDING_STAGES[ending_id]:
                return False
            boss['param'] = FLOOR_ROOMS['4003']['params'][0]
    ev_rt = state.get('event_runtime') if state is not None else None
    assigned = ev_rt.get('assigned_nodes') if isinstance(ev_rt, dict) and 'assigned_nodes' in ev_rt else None
    if assigned is not None:
        floor_choice_params = FLOOR_ROOMS[str(7000 + floor)]['params']
        by_id = {node['node_id']: node for node in detached}
        for key, bound_eid in assigned.items():
            parsed = ev.parse_assignment_node_key(key)
            if parsed is None:
                return False
            k_floor, k_hidden, k_nid = parsed
            if k_floor != floor:
                continue
            if k_hidden != 0:
                return False
            target_node = by_id.get(k_nid)
            if (target_node is None or target_node['node_type'] != 7 or
                    target_node['param'] != bound_eid):
                return False
            if bound_eid not in floor_choice_params:
                target_node['param'] = floor_choice_params[0]
    try:
        expected = floor_intent(floor, [dict(node_type=node['node_type'], param=node['param'])
                                        for node in detached])['nodes']
    except (KeyError, TypeError, ValueError):
        return False
    for actual, shape in zip(detached, expected):
        if any(actual.get(key) != value for key, value in shape.items() if key != 'state'):
            return False
    if floor == 2:
        source = next((node for node in detached if node['node_id'] == 403), None)
        return (source is not None and source['node_type'] == 8 and source['param'] == 60020 and
                source['state'] in (0, 1, 2, 3))
    if floor == 3:
        ending = next((node for node in detached if node['node_id'] == 603), None)
        return (ending is not None and ending['node_type'] == 8 and ending['param'] == 60010 and
                ending['state'] in (0, 1, 2, 3))
    return True


def _map_switch_valid(state, *, allow_finishing_node=False, restored_nodes=None):
    marker = state.get('map_switch')
    if marker is None:
        return True
    if (not isinstance(marker, dict) or set(marker) != {
            'sign', 'save_id', 'run_id', 'floor', 'map_id', 'hidden', 'source_node_id',
            'source_event_id', 'source_option_id'} or
            marker.get('sign') not in (2, 3) or type(marker.get('sign')) is not int or
            type(marker.get('hidden')) is not bool or
            not _uint(marker.get('source_node_id'), 2**32 - 1) or
            type(marker.get('source_event_id')) is not int or
            type(marker.get('source_option_id')) is not int or
            any(type(marker.get(key)) is not int for key in ('run_id', 'floor', 'map_id')) or
            any(marker.get(key) != state.get(key) for key in ('save_id', 'run_id', 'floor', 'map_id', 'hidden')) or
            marker.get('floor') != 2 or
            any(type(state.get(key)) is not int for key in ('run_id', 'map_id', 'node_id')) or
            type(state.get('hidden')) is not bool):
        return False
    if marker['sign'] == 2:
        main_nodes = restored_nodes if restored_nodes is not None else state.get('nodes')
        if (marker['hidden'] is not False or marker['source_node_id'] != 403 or
                marker['source_event_id'] != 60022 or marker['source_option_id'] != 600221 or
                not _story_main_map_valid(main_nodes, state=state) or state.get('other_nodes') != []):
            return False
        owner_nodes = state['nodes']
    else:
        if (marker['hidden'] is not True or marker['source_event_id'] not in (60042, 60052, 60053) or
                marker['source_option_id'] not in (600421, 600521, 600531) or
                not _story_relay_node_valid(state.get('nodes')) or
                not _story_main_map_valid(state.get('other_nodes'), state=state)):
            return False
        expected = {600421: 60042, 600521: 60052, 600531: 60053}
        if expected.get(marker['source_option_id']) != marker['source_event_id']:
            return False
        owner_nodes = state['nodes']
    source = next((node for node in owner_nodes
                   if isinstance(node, dict) and node.get('node_id') == marker['source_node_id']), None)
    if source is None or source.get('state') not in (1, 3):
        return False
    if state.get('node_id') == marker['source_node_id']:
        expected_states = (3,) if (allow_finishing_node and state.get('pending') is None) else (1,)
        if source.get('state') not in expected_states:
            return False
        pending = state.get('pending')
        if pending is not None and (
                not isinstance(pending, dict) or pending.get('kind') not in ('event', 'mechanism') or
                any(pending.get(key) != state.get(key) for key in
                    ('run_id', 'floor', 'hidden', 'map_id', 'node_id'))):
            return False
    elif state.get('node_id') == 0:
        if source.get('state') != 3 or state.get('pending') is not None:
            return False
    else:
        return False
    return True


def _story_maps_valid(state, *, allow_finishing_node=False):
    if not isinstance(state, dict):
        return False
    other = state.get('other_nodes', [])
    nodes = state.get('nodes')
    if (type(state.get('hidden')) is not bool or type(state.get('floor')) is not int or
            not isinstance(other, list) or not isinstance(nodes, list) or
            not 1 <= len(nodes) <= 1024 or len(other) > 1024):
        return False
    if any(not isinstance(node, dict) or not _uint(node.get('node_id'), 2**32 - 1)
           for layer in (nodes, other) for node in layer):
        return False
    restored_nodes = _validate_and_restore_stage_overrides(state)
    if restored_nodes is None:
        return False
    fl = state['floor']
    if not state.get('hidden', False):
        if other:
            if fl != 2 or not _story_relay_node_valid(other) or other[0].get('state') != 3:
                return False
            if not _story_main_map_valid(restored_nodes, state=state):
                return False
        else:
            if fl not in (1, 2, 3):
                return False
            ev_rt = state.get('event_runtime')
            has_assigned = isinstance(ev_rt, dict) and 'assigned_nodes' in ev_rt
            if fl in (2, 3) or has_assigned:
                if not _story_main_map_valid(restored_nodes, state=state):
                    return False
    else:
        if (fl != 2 or not _story_relay_node_valid(nodes) or
                not _story_main_map_valid(other, state=state)):
            return False
    ids = [node.get('node_id') for layer in (nodes, other) for node in layer if isinstance(node, dict)]
    if (len(ids) != sum(len(layer) for layer in (nodes, other)) or
            len(ids) != len(set(ids))):
        return False
    return _map_switch_valid(state, allow_finishing_node=allow_finishing_node, restored_nodes=restored_nodes)


def _story_ending_state_valid(state):
    ending_id = state.get('ending_id') if isinstance(state, dict) else None
    if type(ending_id) is not int:
        return False
    stage = _STORY_ENDING_STAGES.get(ending_id)
    battle = state.get('final_battle') if isinstance(state, dict) else None
    if (stage is None or state.get('phase') not in ('ending_plot', 'ready_settle') or
            any(type(state.get(key)) is not int for key in ('difficulty', 'floor', 'floor_state', 'node_id', 'run_id', 'map_id')) or
            not _run_configuration_state_valid(state) or state.get('floor') != 3 or state.get('floor_state') != 1 or
            state.get('hidden') is not False or state.get('node_id') != 0 or
            state.get('pending') is not None or state.get('map_switch') is not None or
            state.get('other_nodes', []) or not _save_id(state.get('save_id')) or
            not ev.event_runtime_valid(state) or
            not _story_main_map_valid(state.get('nodes'), state=state) or
            not isinstance(battle, dict) or battle.get('policy') != POLICY_VERSION or
            battle.get('victory') is not True or battle.get('result') != 1 or
            not isinstance(battle.get('identity'), dict)):
        return False
    identity = battle['identity']
    if (type(identity.get('stage')) is not int or type(identity.get('node_id')) is not int or
            type(identity.get('hidden')) is not bool or
            any(type(identity.get(key)) is not int for key in ('run_id', 'floor', 'map_id')) or
            identity.get('stage') != stage or identity.get('node_id') != 703 or
            any(identity.get(key) != state.get(key) for key in
                ('save_id', 'run_id', 'floor', 'hidden', 'map_id'))):
        return False
    bosses = [node for node in state.get('nodes', [])
              if isinstance(node, dict) and node.get('node_id') == 703 and node.get('node_type') == 4]
    return len(bosses) == 1 and bosses[0].get('param') == stage and bosses[0].get('state') == 3


def preflight_frames(codec, packets, first_server_index):
    """Encode all bodies and full frames before the caller attempts one CAS.

    Returns bytes without reserving sequence numbers or mutating a store. The
    caller must publish neither candidate nor frames on encoding/CAS failure.
    """
    if (not isinstance(packets, list) or len(packets) > 256 or type(first_server_index) is not int or
            first_server_index < 0 or first_server_index + len(packets) > 65536):
        raise ValueError('rogue-frame-preflight-invalid')
    frames = []
    for offset, item in enumerate(packets):
        if (not isinstance(item, tuple) or len(item) != 2 or
                type(item[0]) is not int or not 1000 <= item[0] <= 99999 or not isinstance(item[1], dict)):
            raise ValueError('rogue-frame-preflight-invalid')
        command, body = item
        encoded = codec.encode('p%s_pb.sc_%s' % (command // 1000, command), body)
        frames.append(encode_server_frame(ServerFrame(command, 0, first_server_index + offset, encoded, 0)))
    return frames


def _positive(value):
    return type(value) is int and 0 < value <= MAX_VALUE


def _uint(value, maximum):
    return type(value) is int and 0 < value <= maximum


def _save_id(value):
    if type(value) is not str:
        return False
    try:
        parsed = UUID(value)
    except (ValueError, AttributeError):
        return False
    return parsed.version == 4 and str(parsed) == value


def _client_affix_treasures_valid(treasures):
    if not isinstance(treasures, list) or len(treasures) > len(CLIENT_AFFIX_ITEMS):
        return False
    seen = set()
    for item in treasures:
        if (not isinstance(item, dict) or set(item) != {'id', 'rare'} or
                type(item['id']) is not int or str(item['id']) not in CLIENT_AFFIX_ITEMS or
                type(item['rare']) is not int or not 1 <= item['rare'] <= 4 or item['id'] in seen):
            return False
        seen.add(item['id'])
    return True


def _basic_relics_valid(items):
    from .h09_rogueteam_task_data import TACTIC_IDS
    return (isinstance(items, list) and all(type(item) is int and
            (item in ev.ALL_RELIC_IDS or item in _MECHANISM_IDS or item in TACTIC_IDS) for item in items)
            and len(items) == len(set(items)))


def _collection_valid(collection):
    return (isinstance(collection, (set, frozenset)) and len(collection) <= len(ITEMS) + len(_MECHANISM_IDS) and
            all(type(item) is int and (str(item) in ITEMS or item in _MECHANISM_IDS) for item in collection))


def _is_run_decisions(value):
    from .h09_rogueteam_preparation import RunDecisions
    return type(value) is RunDecisions


def _is_explicit_arg(value):
    return value is not None and not _is_run_decisions(value)


_UNSUPPORTED_CONFIGURED_TECH = frozenset()


def _configuration_snapshot(unlocked_tech, difficulty, maximum_difficulty, hero_count, optional_affix_ids=()):
    nodes = progression.unlocked_nodes(unlocked_tech)
    if set(nodes) & _UNSUPPORTED_CONFIGURED_TECH:
        raise ValueError('rogue-start-tech-consumer-unsupported')
    selected = set(nodes)
    skill_tree = progression.DATA['skill_tree']
    if any(not set(skill_tree[str(node)]['pre_nodes']) <= selected for node in nodes):
        raise ValueError('rogue-start-tech-prerequisite-invalid')
    configuration = progression.run_configuration(
        nodes, difficulty, maximum_difficulty, hero_count, optional_affix_ids)
    snapshot = {'maximum_difficulty': maximum_difficulty,
                'unlocked_tech': list(nodes), **configuration}
    # The persisted config is JSON-cold stable; active attrs remain integer keyed.
    snapshot['attrs'] = {str(key): value for key, value in configuration['attrs'].items()}
    return nodes, snapshot


def _configured_roster_state_valid(state, initial_hero_count):
    """Bind the current roster tail to real recruitment events without changing the frozen start count."""
    heroes = state.get('heroes')
    runtime = state.get('effect_runtime')
    if runtime is None:
        recruited_count = 0
    elif isinstance(runtime, dict):
        recruited_count = runtime.get('recruited_count')
    else:
        return False
    if (type(initial_hero_count) is not int or not 1 <= initial_hero_count <= 3 or
            type(recruited_count) is not int or not 0 <= recruited_count <= 128 or
            not isinstance(heroes, list) or len(heroes) != initial_hero_count + recruited_count):
        return False
    seen = set()
    for index, hero in enumerate(heroes):
        if (not isinstance(hero, dict) or set(hero) != {'hero_id', 'temp_id', 'hp_ratio'} or
                not _uint(hero.get('hero_id'), 2**32 - 1) or hero['hero_id'] == 0 or
                type(hero.get('temp_id')) is not int or not 0 <= hero['temp_id'] <= 2**32 - 1 or
                type(hero.get('hp_ratio')) is not int or not 0 <= hero['hp_ratio'] <= 10000 or
                hero['hero_id'] in seen):
            return False
        if index < initial_hero_count:
            if hero['temp_id'] and hero_rules.TRIAL_STANDARD_TO_HERO.get(hero['temp_id']) != hero['hero_id']:
                return False
        elif hero['temp_id'] != 0:
            return False
        seen.add(hero['hero_id'])
    return True


def _restore_configured_technology_effects(source, candidate):
    """Keep the run's frozen tech projection when event relic sync filters owned-item effects."""
    config = source.get('run_config') if isinstance(source, dict) else None
    if not isinstance(config, dict):
        return
    tech_effects = config.get('effects')
    if not isinstance(tech_effects, list):
        raise ValueError('rogue-run-config-effects-invalid')
    by_id = {row['effect_id']: row for row in candidate.get('effects', [])}
    for row in tech_effects:
        by_id[row['effect_id']] = deepcopy(row)
    candidate['effects'] = [by_id[key] for key in sorted(by_id)]


def _run_configuration_state_valid(state):
    if not isinstance(state, dict):
        return False
    unlocked = state.get('unlocked_tech')
    if not isinstance(unlocked, list):
        return False
    if 'run_config' not in state:
        return state.get('difficulty', 1) == 1 and unlocked == []
    saved = state.get('run_config')
    if not isinstance(saved, dict):
        return False
    frozen_attrs = saved.get('attrs')
    initial_hero_count = frozen_attrs.get('3') if isinstance(frozen_attrs, dict) else None
    if type(initial_hero_count) is not int or not 1 <= initial_hero_count <= 3:
        return False
    maximum = saved.get('maximum_difficulty')
    optional_affixes = saved.get('optional_affix_ids')
    try:
        nodes, expected = _configuration_snapshot(
            unlocked, state.get('difficulty'), maximum, initial_hero_count, optional_affixes)
    except (TypeError, ValueError):
        return False
    if (saved != expected or unlocked != list(nodes) or state.get('difficulty') != expected['difficulty'] or
            not _configured_roster_state_valid(state, initial_hero_count)):
        return False
    effects = state.get('effects')
    if not isinstance(effects, list) or any(not isinstance(row, dict) for row in effects):
        return False
    expected_effects = {row['effect_id']: row for row in expected['effects']}
    actual_tech_effects = [row for row in effects if row.get('source_type') == 1]
    if (len(actual_tech_effects) != len(expected_effects) or
            {row.get('effect_id'): row for row in actual_tech_effects} != expected_effects):
        return False
    return True


def _exempted_nodes_valid(state):
    """Validate 10699 exemption receipts, quota conservation, and stage integrity."""
    rc = state.get('run_config')
    if 'attrs' not in state:
        return 'run_config' not in state and 'exempted_nodes' not in state
    attrs = state.get('attrs')
    if not isinstance(attrs, dict):
        return False
    rem_quota = attrs.get(28, 0)
    if type(rem_quota) is not int or rem_quota < 0:
        return False
    frozen_28 = 0
    if isinstance(rc, dict):
        rc_attrs = rc.get('attrs')
        if isinstance(rc_attrs, dict):
            val = rc_attrs.get('28', 0)
            if type(val) is not int or val < 0:
                return False
            frozen_28 = val
    if 'run_config' not in state or frozen_28 == 0:
        return 'exempted_nodes' not in state and rem_quota == 0
    if frozen_28 > 2:
        return False
    exempted = state.get('exempted_nodes')
    if not isinstance(exempted, list) or len(exempted) > frozen_28 or rem_quota > frozen_28:
        return False
    if len(exempted) + rem_quota != frozen_28:
        return False
    nodes = state.get('nodes')
    if not isinstance(nodes, list):
        return False
    cur_floor = state.get('floor')
    cur_hidden = state.get('hidden')
    cur_map_id = state.get('map_id')
    cur_save_id = state.get('save_id')
    cur_run_id = state.get('run_id')
    seen_keys = set()
    for idx, rec in enumerate(exempted):
        if (not isinstance(rec, dict) or
                set(rec) != {'save_id', 'run_id', 'floor', 'hidden', 'map_id', 'node_id', 'original_stage', 'before_quota'}):
            return False
        if (type(rec['save_id']) is not str or rec['save_id'] != cur_save_id or
                type(rec['run_id']) is not int or rec['run_id'] != cur_run_id or
                type(rec['floor']) is not int or not 1 <= rec['floor'] <= 3 or
                (type(cur_floor) is int and rec['floor'] > cur_floor) or
                type(rec['hidden']) is not bool or
                type(rec['map_id']) is not int or not _uint(rec['map_id'], 2**32 - 1) or rec['map_id'] == 0 or
                (type(cur_map_id) is int and rec['map_id'] > cur_map_id) or
                type(rec['node_id']) is not int or not _uint(rec['node_id'], 2**32 - 1) or rec['node_id'] == 0 or
                type(rec['original_stage']) is not int or not _uint(rec['original_stage'], 2**32 - 1) or rec['original_stage'] == 0 or
                type(rec['before_quota']) is not int or rec['before_quota'] != frozen_28 - idx):
            return False
        key = (rec['floor'], rec['hidden'], rec['map_id'], rec['node_id'])
        if key in seen_keys:
            return False
        seen_keys.add(key)
        same_map = (rec['floor'] == cur_floor and rec['hidden'] is cur_hidden and rec['map_id'] == cur_map_id)
        if same_map:
            matches = [n for n in nodes if isinstance(n, dict) and n.get('node_id') == rec['node_id']]
            if len(matches) != 1:
                return False
            node = matches[0]
            if (type(node.get('node_type')) is not int or node['node_type'] not in (1, 2) or
                    type(node.get('param')) is not int or node['param'] != rec['original_stage'] or
                    (node['node_type'], node['param']) not in BATTLE_STAGE_TYPES or
                    type(node.get('state')) is not int or node['state'] not in (1, 3)):
                return False
            if node['state'] == 1 and state.get('node_id') != rec['node_id']:
                return False
        elif type(cur_map_id) is int and rec['map_id'] >= cur_map_id:
            return False
    return True


def _basic_state_valid(state, *, allow_finishing_node=False):
    if (not isinstance(state, dict) or not _run_configuration_state_valid(state) or
            not _client_affix_treasures_valid(state.get('treasures')) or not _basic_relics_valid(state.get('other_items'))):
        return False
    mechanisms = state.get('mechanisms')
    next_id = state.get('next_mechanism')
    if not isinstance(mechanisms, dict) or not _uint(next_id, 2**64 - 1) or not set(mechanisms) <= {str(i) for i in _MECHANISM_IDS}:
        return False
    if set(mechanisms) != {str(i) for i in state['other_items'] if i in _MECHANISM_IDS}:
        return False
    expected = {'1200001': {'25': 1}, '1200002': {'27': 1},
                '1200003': {'15': 20, '16': 20, '17': 20}, '1200004': {}}
    acquisitions = set()
    for ident, row in mechanisms.items():
        if (not isinstance(row, dict) or set(row) != {'acquisition', 'remaining', 'contribution', 'missing'} or
                not _uint(row['acquisition'], 2**64 - 1) or row['acquisition'] >= next_id or
                row['acquisition'] in acquisitions or type(row['remaining']) is not int or
                row['remaining'] not in ((1, 2) if ident == '1200003' else (1,)) or
                type(row['contribution']) is not dict or row['contribution'] != expected[ident] or
                any(type(amount) is not int for amount in row['contribution'].values()) or
                not isinstance(row['missing'], list) or any(type(key) is not str for key in row['missing']) or
                len(row['missing']) != len(set(row['missing'])) or
                any(key not in expected[ident] for key in row['missing'])):
            return False
        acquisitions.add(row['acquisition'])
    if not _story_maps_valid(state, allow_finishing_node=allow_finishing_node):
        return False
    if not runtime_valid(state) or not ev.event_runtime_valid(state):
        return False
    if not _exempted_nodes_valid(state):
        return False
    return True


def _treasure_rarity(item_id):
    try:
        return treasure_default_rarity(item_id)
    except ValueError as exc:
        if str(exc) == 'rogue-treasure-unsupported':
            raise ValueError('rogue-battle-reward-unsupported') from exc
        raise ValueError('rogue-battle-reward-choices-invalid') from exc


def _relic_payload_valid(payload):
    if (not isinstance(payload, dict) or set(payload) != {'candidates', 'new_flags', 'reward_type', 'step_gain', 'drop_type'} or
            payload['reward_type'] != 'relic' or payload['drop_type'] != 1 or type(payload['drop_type']) is not int or
            not isinstance(payload['candidates'], list) or not 1 <= len(payload['candidates']) <= 3 or
            any(type(item) is not int or item not in POOL301_ID_SET for item in payload['candidates']) or
            len(set(payload['candidates'])) != len(payload['candidates']) or
            not isinstance(payload['new_flags'], list) or len(payload['new_flags']) != len(payload['candidates']) or
            any(type(flag) is not int or flag not in (0, 1) for flag in payload['new_flags']) or
            type(payload['step_gain']) is not int or not 10 <= payload['step_gain'] <= 15):
        return False
    return True


def _is_final_battle_node(node):
    if not isinstance(node, dict):
        return True
    param = node.get('param')
    return node.get('node_type') == 4 or (type(param) is int and 4103301 <= param <= 4103304)


def _current_state_node(state):
    nodes = state.get('nodes') if isinstance(state, dict) else None
    node_id = state.get('node_id') if isinstance(state, dict) else None
    if not isinstance(nodes, list) or type(node_id) is not int:
        return None
    matches = [n for n in nodes if isinstance(n, dict) and n.get('node_id') == node_id]
    return matches[0] if len(matches) == 1 else None


def configured_relic_candidates(owned_other_items):
    """Return sorted unowned relic IDs across the 61 APC general relics (pool301 + pool302, excl 133xxxx)."""
    if not isinstance(owned_other_items, (list, set, frozenset, tuple)):
        raise ValueError('rogue-relic-pool-invalid')
    owned = set()
    for item in owned_other_items:
        if not _uint(item, 2**32 - 1):
            raise ValueError('rogue-relic-pool-invalid')
        owned.add(item)
    return [iid for iid in APC_RELIC_IDS if iid not in owned]


def configured_program_candidates(owned_treasures):
    """Return sorted unowned IDs across all 105 real type=4 programs."""
    if not isinstance(owned_treasures, (list, set, frozenset, tuple)):
        raise ValueError('rogue-program-pool-invalid')
    owned = set()
    for row in owned_treasures:
        if _uint(row, 2**32 - 1):
            owned.add(row)
        elif (isinstance(row, dict) and set(row) <= {'id', 'rare'} and 'id' in row and
              _uint(row['id'], 2**32 - 1) and
              ('rare' not in row or (type(row['rare']) is int and 1 <= row['rare'] <= 4))):
            owned.add(row['id'])
        else:
            raise ValueError('rogue-program-pool-invalid')
    return [iid for iid in ALL_PROGRAM_IDS if iid not in owned]


def _deferred_reward_entry_valid(entry, state, pending):
    if (not isinstance(state, dict) or 'run_config' not in state or
            not isinstance(entry, dict) or set(entry) != {'kind', 'payload'} or
            entry['kind'] != 'deferred_reward' or not isinstance(pending, dict)):
        return False
    d = entry['payload']
    if (not isinstance(d, dict) or
            set(d) != {'reward_type', 'drop_type', 'source', 'save_id', 'run_id',
                       'floor', 'hidden', 'map_id', 'node_id', 'source_revision', 'step_gain'}):
        return False
    source = d['source']
    reward_type = d['reward_type']
    drop_type = d['drop_type']
    if type(source) is not str or type(reward_type) is not str or type(drop_type) is not int:
        return False
    spec = _DEFERRED_SOURCE_SPECS.get(source)
    if spec is None or (reward_type, drop_type) != spec:
        return False
    pending_rev = pending.get('revision')
    if (type(d['save_id']) is not str or not _save_id(d['save_id']) or d['save_id'] != state.get('save_id') or
            type(d['run_id']) is not int or type(state.get('run_id')) is not int or d['run_id'] != state['run_id'] or
            type(d['floor']) is not int or type(state.get('floor')) is not int or d['floor'] != state['floor'] or
            type(d['hidden']) is not bool or state.get('hidden') is not d['hidden'] or
            type(d['map_id']) is not int or type(state.get('map_id')) is not int or d['map_id'] != state['map_id'] or
            type(d['node_id']) is not int or type(state.get('node_id')) is not int or d['node_id'] != state['node_id'] or
            type(pending_rev) is not int or
            type(d['source_revision']) is not int or not 1 <= d['source_revision'] <= pending_rev):
        return False
    node = _current_state_node(state)
    if node is None or _is_final_battle_node(node):
        return False
    if source == 'tech_10399':
        attrs = state.get('attrs')
        b_cnt = state.get('battle_passed_count')
        if not isinstance(attrs, dict) or attrs.get(29) != 1 or type(attrs.get(29)) is not int:
            return False
        if type(b_cnt) is not int or not 1 <= b_cnt <= 2:
            return False
    elif source == 'boss_relic' and node.get('node_type') != 3:
        return False
    elif source == 'relic_1310017' and (
            node.get('node_type') != 2 or not has_active_relic(state, 1310017) or
            _node_is_exempted_on_current_map(state, node.get('node_id'))):
        return False
    sg = d['step_gain']
    pending_queue = pending.get('queue')
    if not isinstance(pending_queue, (list, tuple)):
        return False
    has_event_tail = any(isinstance(e, dict) and e.get('kind') == 'event' for e in pending_queue)
    if sg is None:
        return has_event_tail
    return type(sg) is int and 10 <= sg <= 15


def _configured_queue_valid(queue, state, pending):
    if not isinstance(queue, list) or len(queue) > 4:
        return False
    seen_event = False
    seen_sources = set()
    deferred_count = 0
    for entry in queue:
        if not isinstance(entry, dict) or set(entry) != {'kind', 'payload'}:
            return False
        kind = entry['kind']
        if type(kind) is not str:
            return False
        if kind == 'deferred_reward':
            if seen_event or deferred_count >= 2 or not _deferred_reward_entry_valid(entry, state, pending):
                return False
            src = entry['payload']['source']
            if src in seen_sources:
                return False
            seen_sources.add(src)
            deferred_count += 1
        elif kind == 'event':
            seen_event = True
            if not _event_queue_entry_valid(entry):
                return False
        else:
            return False
    return True


def _configured_reward_head_valid(payload, state, queue):
    if (not isinstance(state, dict) or 'run_config' not in state or not isinstance(payload, dict) or
            not isinstance(queue, list) or
            set(payload) != {'candidates', 'new_flags', 'reward_type', 'step_gain', 'drop_type', 'source'}):
        return False
    source = payload['source']
    reward_type = payload['reward_type']
    drop_type = payload['drop_type']
    if type(source) is not str or type(reward_type) is not str or type(drop_type) is not int:
        return False
    if source not in _CONFIGURED_REWARD_SOURCES:
        return False
    if drop_type != (2 if source == 'tech_10399' else 1):
        return False
    node = _current_state_node(state)
    if node is None or _is_final_battle_node(node):
        return False
    attrs = state.get('attrs')
    if not isinstance(attrs, dict) or type(attrs.get(10, 3)) is not int:
        return False
    node_type = node.get('node_type')
    if source == 'primary' and (type(node_type) is not int or node_type not in (1, 2, 3)):
        return False
    if source == 'event_program' and (type(node_type) is not int or node_type not in (6, 7, 8, 9) or reward_type != 'treasure'):
        return False
    if source == 'relic_1310017' and (
            node_type != 2 or not has_active_relic(state, 1310017) or reward_type != 'relic' or
            _node_is_exempted_on_current_map(state, node.get('node_id'))):
        return False
    if source == 'boss_relic' and (node_type != 3 or reward_type != 'relic'):
        return False
    if source == 'tech_10399':
        b_cnt = state.get('battle_passed_count')
        if (attrs.get(29) != 1 or type(attrs.get(29)) is not int or
                type(b_cnt) is not int or not 1 <= b_cnt <= 2 or reward_type != 'treasure'):
            return False
    has_event_tail = any(isinstance(e, dict) and e.get('kind') == 'event' for e in queue)
    sg = payload['step_gain']
    if sg is None:
        if not has_event_tail:
            return False
    elif type(sg) is not int or not 10 <= sg <= 15:
        return False
    candidates = payload['candidates']
    flags = payload['new_flags']
    if not isinstance(candidates, list) or not isinstance(flags, list) or len(flags) != len(candidates):
        return False
    if any(type(flag) is not int or flag not in (0, 1) for flag in flags):
        return False
    if any(type(item) is not int for item in candidates) or len(set(candidates)) != len(candidates):
        return False
    if reward_type == 'treasure':
        if source not in ('primary', 'event_program', 'tech_10399'):
            return False
        drop_cnt = max(1, attrs.get(10, 3))
        if not 1 <= len(candidates) <= drop_cnt:
            return False
        treasures = state.get('treasures')
        if not isinstance(treasures, list) or any(not isinstance(row, dict) or type(row.get('id')) is not int for row in treasures):
            return False
        owned = {row['id'] for row in treasures}
        if any(item not in ALL_PROGRAM_ID_SET or item in owned for item in candidates):
            return False
        if source == 'primary':
            min_tier = {1: 1, 2: 2, 3: 3}[node_type]
            if any(ITEMS[str(item)]['sub_type'] < min_tier for item in candidates):
                return False
    elif reward_type == 'relic':
        if source not in ('primary', 'relic_1310017', 'boss_relic'):
            return False
        if source == 'primary' and not (
                node_type == 2 or (node_type == 1 and _node_is_exempted_on_current_map(state, state.get('node_id')))):
            return False
        if not 1 <= len(candidates) <= 3:
            return False
        other_items = state.get('other_items')
        if not isinstance(other_items, list) or any(type(item) is not int for item in other_items):
            return False
        owned_other = set(other_items)
        if any(item not in APC_RELIC_ID_SET or item in owned_other for item in candidates):
            return False
    else:
        return False
    if any(isinstance(e, dict) and e.get('kind') == 'deferred_reward' and
           isinstance(e.get('payload'), dict) and e['payload'].get('source') == source for e in queue):
        return False
    return True


def _snapshot_frame_by_cmd(snapshot, cmd):
    for row in snapshot:
        if row[0] == cmd:
            return row
    raise ValueError(f'rogue-snapshot-missing-cmd:{cmd}')


def _shop_slot_counts(state=None):
    raw = state.get('unlocked_tech') if isinstance(state, dict) else None
    if not isinstance(raw, list) or any(type(node) is not int for node in raw):
        raw = []
    unlocked = set(raw)
    return 2 + (2 if 10503 in unlocked else 0), 2 + (2 if 10803 in unlocked else 0)


def _validate_shop_choices(state, choices, *, structure_error):
    """Validate fixed-slot shop choices with category exhaustion zero padding."""
    treasure_slots, relic_slots = _shop_slot_counts(state)
    offer_count = treasure_slots + relic_slots
    if (not isinstance(choices, list) or len(choices) != offer_count or
            any(type(item) is not int for item in choices)):
        raise ValueError(structure_error)
    slices = (
        (choices[:treasure_slots], SHOP['treasures'], treasure_slots),
        (choices[treasure_slots:], SHOP['relics'], relic_slots),
    )
    for cat_choices, pool, _slots in slices:
        pool_set = set(pool)
        if any(item != 0 and item not in pool_set for item in cat_choices):
            raise ValueError(structure_error)
        non_zero = [item for item in cat_choices if item != 0]
        if len(set(non_zero)) != len(non_zero):
            raise ValueError(structure_error)
    owned = {item['id'] for item in state['treasures']} | set(state['other_items'])
    for cat_choices, pool, slots in slices:
        non_zero = [item for item in cat_choices if item != 0]
        if any(item in owned for item in non_zero):
            raise ValueError('rogue-shop-choices-invalid')
        unowned_count = sum(1 for pid in pool if pid not in owned)
        if len(non_zero) != min(slots, unowned_count):
            raise ValueError('rogue-shop-choices-invalid')


def _build_shop_offers(choices, treasure_slots, collection, *, discounts=None):
    offers = []
    for index, item in enumerate(choices, 1):
        if item == 0:
            offers.append({'index': index, 'id': 0, 'sold': True, 'rare': 0,
                           'discount': 100, 'is_new': 0})
        else:
            rarity = _treasure_rarity(item) if index <= treasure_slots else (ITEMS[str(item)]['sub_type'] or 1)
            offers.append({'index': index, 'id': item, 'sold': False, 'rare': rarity,
                           'discount': discounts[index - 1] if discounts is not None else 100,
                           'is_new': int(item not in collection)})
    return offers


def _shop_payload_valid(payload, *, allow_restock=False, state=None):
    treasure_slots, relic_slots = _shop_slot_counts(state)
    offer_count = treasure_slots + relic_slots
    allowed_keys = {'offers', 'step_gain', 'refresh_allowed', 'refresh_cost', 'balance', 'discount_acquisition'}
    if not isinstance(payload, dict) or not allowed_keys <= set(payload) or not set(payload) <= allowed_keys | {'refresh_times'}:
        return False
    if (not isinstance(payload['offers'], list) or len(payload['offers']) != offer_count or
            type(payload['step_gain']) is not int or not 10 <= payload['step_gain'] <= 15 or
            type(payload['refresh_allowed']) is not bool or type(payload['refresh_cost']) is not int or
            type(payload['balance']) is not int or not 0 <= payload['balance'] <= 2**32 - 1 or
            type(payload['discount_acquisition']) is not int or not 0 <= payload['discount_acquisition'] <= 2**64 - 1):
        return False
    if payload['refresh_allowed']:
        times = payload.get('refresh_times')
        if type(times) is not int or not 0 <= times <= 30 or payload['refresh_cost'] != 20 * (2 ** times):
            return False
    elif 'refresh_times' in payload or payload['refresh_cost'] != 0:
        return False
    seen = set()
    has_zero_treasure = False
    has_zero_relic = False
    treasure_seen = set()
    relic_seen = set()
    for index, offer in enumerate(payload['offers'], 1):
        if (not isinstance(offer, dict) or set(offer) != {'index', 'id', 'sold', 'rare', 'discount', 'is_new'} or
                type(offer['index']) is not int or offer['index'] != index or type(offer['id']) is not int or
                type(offer['sold']) is not bool or type(offer['rare']) is not int or
                type(offer['discount']) is not int or type(offer['is_new']) is not int or offer['is_new'] not in (0, 1)):
            return False
        treasure_offer = index <= treasure_slots
        if offer['id'] == 0:
            if not offer['sold'] or offer['rare'] != 0 or offer['discount'] != 100 or offer['is_new'] != 0:
                return False
            if treasure_offer:
                has_zero_treasure = True
            else:
                has_zero_relic = True
            continue
        if (offer['id'] in seen or offer['id'] not in (SHOP['treasures'] if treasure_offer else SHOP['relics']) or
                not 1 <= offer['rare'] <= 4):
            return False
        if payload['discount_acquisition']:
            valid_discount = 50 <= offer['discount'] <= 90
        elif allow_restock:
            valid_discount = offer['discount'] in (100, 60, 70, 80, 90)
        else:
            valid_discount = offer['discount'] == 100
        if not valid_discount:
            return False
        expected_rare = _treasure_rarity(offer['id']) if treasure_offer else (ITEMS[str(offer['id'])]['sub_type'] or 1)
        if offer['rare'] != expected_rare or (offer['sold'] and offer['is_new'] != 0):
            return False
        seen.add(offer['id'])
        if treasure_offer:
            treasure_seen.add(offer['id'])
        else:
            relic_seen.add(offer['id'])
    if has_zero_treasure or has_zero_relic:
        if (not isinstance(state, dict) or not isinstance(state.get('treasures'), list) or
                not isinstance(state.get('other_items'), list) or
                any(not isinstance(item, dict) or type(item.get('id')) is not int for item in state['treasures']) or
                any(type(item) is not int for item in state['other_items'])):
            return False
        owned = {item['id'] for item in state['treasures']} | set(state['other_items'])
        if has_zero_treasure and any(pid not in owned and pid not in treasure_seen for pid in SHOP['treasures']):
            return False
        if has_zero_relic and any(pid not in owned and pid not in relic_seen for pid in SHOP['relics']):
            return False
    return True


def _event_payload_valid(payload):
    if not isinstance(payload, dict) or set(payload) != {'event_id', 'options'}:
        return False
    event_id = payload['event_id']
    options = payload['options']
    event_cfg = ed.EVENTS.get(event_id) if type(event_id) is int else None
    if not event_cfg or not isinstance(options, list):
        return False
    allowed = event_cfg['option_list']
    return all(type(opt) is int and opt in allowed for opt in options) and len(set(options)) == len(options)


def discard_window(state, pending):
    payload = pending['payload']
    node = _current_state_node(state)
    if (pending['kind'] != 'discard' or set(payload) != {'event', 'option_id'}
            or not _event_payload_valid(payload['event'])
            or type(payload['option_id']) is not int
            or payload['option_id'] not in payload['event']['options']
            or node is None or node['node_type'] not in (7, 9) or node['state'] != 1
            or not _extra_event_queue_valid(pending['queue'])):
        raise ValueError('rogue-discard-window-invalid')
    effect_id = ev.manual_discard_effect(payload['option_id'])
    if effect_id is None:
        raise ValueError('rogue-discard-window-effect-invalid')
    choices, count = ev.manual_discard_candidates(state, effect_id)
    if len(choices) < count:
        raise ValueError('rogue-discard-window-empty')
    return effect_id, choices, count


def discard_window_provider(state, pending):
    effect_id, _, count = discard_window(state, pending)
    return {'event_type': 9, 'drop_type': 0, 'param_list': [
        {'index': 1, 'param': effect_id, 'buy_times': count}]}


def _event_battle_payload_valid(payload):
    if (not isinstance(payload, dict) or
            set(payload) != {'event_id', 'opt_id', 'stage', 'original_node_param',
                             'resume_event_id', 'reward_mode', 'step_gain'}):
        return False
    event_id = payload['event_id']
    opt_id = payload['opt_id']
    orig = payload['original_node_param']
    res = payload['resume_event_id']
    sg = payload['step_gain']
    event_cfg = ed.EVENTS.get(event_id) if type(event_id) is int else None
    if not event_cfg or type(opt_id) is not int or opt_id not in ed.EVENT_BATTLE_OPTIONS:
        return False
    if opt_id not in event_cfg['option_list'] or payload['stage'] != ev.DEFAULT_EVENT_BATTLE_STAGE:
        return False
    if type(orig) is not int or orig not in ed.EVENTS:
        return False
    if type(res) is not int or (res != 0 and res not in ed.EVENTS):
        return False
    if payload['reward_mode'] not in (None, 'program'):
        return False
    return sg is None or (type(sg) is int and 10 <= sg <= 15)


def _event_queue_entry_valid(entry):
    if not isinstance(entry, dict) or set(entry) != {'kind', 'payload'} or entry['kind'] != 'event':
        return False
    payload = entry['payload']
    if not isinstance(payload, dict):
        return False
    if set(payload) == {'event_id', 'options', 'source_acquisition'}:
        event_id = payload['event_id']
        if (type(event_id) is not int or
                (event_id not in ed.CHOICE_EVENT_POOL and event_id not in (10010, 10040)) or
                not _uint(payload['source_acquisition'], 2**64 - 1)):
            return False
        return _event_payload_valid({'event_id': event_id, 'options': payload['options']})
    return _event_payload_valid(payload)


def _extra_event_queue_valid(queue):
    if not isinstance(queue, list) or len(queue) > 4:
        return False
    return all(_event_queue_entry_valid(entry) for entry in queue)


def reserve_run_id(metadata):
    """Reserve the next identity on a detached candidate, never by clock or history."""
    if not isinstance(metadata, dict) or 'active' not in metadata or metadata['active'] is not None:
        raise ValueError('rogue-run-already-active')
    run_id = metadata.get('_next_run')
    if not _uint(run_id, 2**64 - 1) or run_id == 2**64 - 1:
        raise ValueError('rogue-run-counter-invalid')
    candidate = deepcopy(metadata)
    candidate['_next_run'] = run_id + 1
    return candidate, run_id


def _construct_run(metadata, save_id, roster, floor, started_at, configuration, *, run_config=None):
    active_attrs = {int(key): value for key, value in configuration['attrs'].items()}
    candidate, run_id = reserve_run_id(metadata)
    candidate['active'] = dict(save_id=save_id, run_id=run_id, phase='active',
        template_id=100001, difficulty=configuration['difficulty'], floor=1, floor_state=0, hidden=False,
        map_id=1, node_id=0, nodes=floor['nodes'], other_nodes=[], map_switch=None,
        next_attempt=1, battle_attempt=None, battle_victory=None,
        pending=None, next_pending_revision=1, tactic_camp=0, tactic_energy=0,
        single_cast_max=0 if run_config is not None else metadata['single_cast_max'],
        ending_id=None, final_battle=None, started_at=started_at,
        unlocked_tech=[] if run_config is None else list(run_config['unlocked_tech']),
        mechanisms={}, next_mechanism=1,
        room_passed_count=0, battle_passed_count=0, mech_total=0,
        heroes=deepcopy(roster), treasures=[], other_items=[], effects=deepcopy(configuration['effects']),
        attrs=active_attrs)
    if run_config is not None:
        candidate['active']['run_config'] = deepcopy(run_config)
        if run_config['attrs'].get('28', 0) > 0:
            candidate['active']['exempted_nodes'] = []
    return candidate


def start_default_run(metadata, save_id, heroes, owned_heroes, chosen_floor, *, started_at):
    """Create the original difficulty-1 run for owned heroes without technology."""
    if (not isinstance(metadata, dict) or not _save_id(save_id) or not isinstance(heroes, list) or
            not 1 <= len(heroes) <= 3 or not _uint(started_at, 2**32 - 1)):
        raise ValueError('rogue-start-invalid')
    if (not isinstance(owned_heroes, (set, frozenset)) or
            any(not _uint(hero, 2**32 - 1) for hero in owned_heroes) or
            metadata.get('unlocked_tech') != []):
        raise ValueError('rogue-start-context-unsupported')
    maximum = metadata.get('single_cast_max')
    if type(maximum) is not int or not 0 <= maximum <= MAX_VALUE:
        raise ValueError('rogue-start-context-unsupported')
    seen = set()
    roster_input = []
    for hero in heroes:
        if (not isinstance(hero, dict) or set(hero) != {'hero_id', 'temp_id'} or
                not _uint(hero['hero_id'], 2**32 - 1) or hero['hero_id'] not in owned_heroes or
                type(hero['temp_id']) is not int or hero['temp_id'] != 0 or hero['hero_id'] in seen):
            raise ValueError('rogue-start-hero-invalid')
        seen.add(hero['hero_id'])
        roster_input.append(dict(hero_id=hero['hero_id'], temp_id=0, hp_ratio=10000))
    roster = hero_rules.initial_roster(roster_input, owned_heroes)
    floor = validate_floor_intent(chosen_floor)
    if floor['floor'] != 1:
        raise ValueError('rogue-start-floor-invalid')
    _, configuration = _configuration_snapshot([], 1, 1, len(roster))
    return _construct_run(metadata, save_id, roster, floor, started_at,
                          {**configuration, 'maximum_difficulty': 1})


def start_configured_run(metadata, save_id, hero_list, owned_hero_ids, chosen_floor, *,
                         started_at, difficulty, maximum_difficulty, optional_affix_ids=(),
                         force_configured=False):
    """Create a run from verified current roster, fixed technology, and difficulty inputs."""
    if type(force_configured) is not bool:
        raise ValueError('rogue-start-config-invalid')
    if (not isinstance(metadata, dict) or not _save_id(save_id) or
            not _uint(started_at, 2**32 - 1)):
        raise ValueError('rogue-start-invalid')
    maximum = metadata.get('single_cast_max')
    if type(maximum) is not int or not 0 <= maximum <= MAX_VALUE:
        raise ValueError('rogue-start-context-unsupported')
    try:
        roster = hero_rules.initial_roster(hero_list, owned_hero_ids)
        nodes, run_config = _configuration_snapshot(
            metadata.get('unlocked_tech'), difficulty, maximum_difficulty,
            len(roster), optional_affix_ids)
    except ValueError as exc:
        if str(exc) in ('rogue-start-tech-consumer-unsupported', 'rogue-start-tech-prerequisite-invalid'):
            raise
        raise ValueError('rogue-start-config-invalid') from exc
    except TypeError as exc:
        raise ValueError('rogue-start-config-invalid') from exc
    floor = validate_floor_intent(chosen_floor)
    if floor['floor'] != 1:
        raise ValueError('rogue-start-floor-invalid')
    # The default no-tech difficulty-1 configuration is byte-for-byte the legacy
    # state shape unless force_configured=True freezes an explicit configured run.
    persist_config = bool(force_configured or nodes or difficulty != 1 or maximum_difficulty != 1 or optional_affix_ids)
    return _construct_run(metadata, save_id, roster, floor, started_at,
                          run_config, run_config=run_config if persist_config else None)


def floor_intent(floor, choices):
    """Build a deterministic map intent from already selected node outcomes.

    The caller is responsible for drawing choices exactly once, before this
    function, and persisting the returned complete result. No sampling occurs
    in this function or in replay. This supports the normal three-floor layout.
    """
    if type(floor) is not int or floor not in (1, 2, 3) or not isinstance(choices, list) or len(choices) != 14:
        raise ValueError('rogue-floor-intent-invalid')
    nodes = []
    for column, rows in enumerate(FLOOR_LAYOUT, 1):
        for row in rows:
            choice = choices[len(nodes)]
            if (not isinstance(choice, dict) or set(choice) != {'node_type', 'param'} or
                    type(choice['node_type']) is not int or type(choice['param']) is not int):
                raise ValueError('rogue-floor-choice-invalid')
            kind, param = choice['node_type'], choice['param']
            allowed = ({1} if column == 1 else {2} if column == 2 else
                       {4 if floor == 3 else 3} if column == 7 else
                       ({8} if floor == 3 else {5, 6}) if column == 6 else
                       {8} if floor == 2 and column == 4 and row == 3 else {1, 2, 5, 6, 7, 9})
            if kind not in allowed:
                raise ValueError('rogue-floor-choice-invalid')
            room = ({1: 1000 + floor, 2: 2000 + floor, 3: 3000 + floor,
                     4: 4003, 6: 6001, 7: 7000 + floor,
                     8: 8001 if floor == 3 else 8002, 9: 9000 + floor}.get(kind))
            if (kind == 5 and param != 0) or (kind != 5 and
                    (str(room) not in FLOOR_ROOMS or param not in FLOOR_ROOMS[str(room)]['params'])):
                raise ValueError('rogue-floor-param-invalid')
            nodes.append(dict(node_id=column * 100 + row, col=column, row=row,
                              node_type=kind, state=0 if column == 1 else 2,
                              param=param, next_id_list=[]))
    lookup = {(node['col'], node['row']): node for node in nodes}
    for column in range(1, len(FLOOR_LAYOUT)):
        next_rows = FLOOR_LAYOUT[column]
        for row in FLOOR_LAYOUT[column - 1]:
            targets = [r for r in next_rows if abs(row - r) <= 1]
            if not targets:
                targets = [min(next_rows, key=lambda r: abs(r - row))]
            lookup[(column, row)]['next_id_list'].extend((column + 1) * 100 + r for r in targets)
        for row in next_rows:
            target = (column + 1) * 100 + row
            if not any(target in lookup[(column, previous)]['next_id_list'] for previous in FLOOR_LAYOUT[column - 1]):
                previous = min(FLOOR_LAYOUT[column - 1], key=lambda r: abs(r - row))
                lookup[(column, previous)]['next_id_list'].append(target)
    return {'policy': POLICY_VERSION, 'floor': floor, 'nodes': nodes}


def validate_floor_intent(intent):
    if (not isinstance(intent, dict) or set(intent) != {'policy', 'floor', 'nodes'} or
            intent['policy'] != POLICY_VERSION or not isinstance(intent['nodes'], list) or len(intent['nodes']) != 14):
        raise ValueError('rogue-floor-intent-invalid')
    fields = {'node_id', 'col', 'row', 'node_type', 'state', 'param', 'next_id_list'}
    if any(not isinstance(node, dict) or set(node) != fields or
           any(type(node[key]) is not int for key in fields - {'next_id_list'}) or
           not isinstance(node['next_id_list'], list) or
           any(type(target) is not int for target in node['next_id_list']) for node in intent['nodes']):
        raise ValueError('rogue-floor-intent-invalid')
    choices = [{'node_type': node['node_type'], 'param': node['param']} for node in intent['nodes']]
    if floor_intent(intent['floor'], choices) != intent:
        raise ValueError('rogue-floor-intent-invalid')
    return deepcopy(intent)


def check_node_selection(state, target):
    """Validate adjacency only; the typed room handler must create its effects."""
    if (not isinstance(state, dict) or state.get('phase') != 'active' or
            type(state.get('node_id')) is not int or state['node_id'] != 0 or state.get('pending') is not None or
            state.get('battle_attempt') is not None or state.get('battle_victory') is not None or
            state.get('map_switch') is not None or not _uint(target, 2**32 - 1)):
        raise ValueError('rogue-node-selection-invalid')
    nodes = state.get('nodes')
    if not isinstance(nodes, list) or not 1 <= len(nodes) <= 1024:
        raise ValueError('rogue-node-selection-invalid')
    ids = [n.get('node_id') for n in nodes if isinstance(n, dict)]
    if (len(ids) != len(nodes) or any(not _uint(i, 2**32 - 1) for i in ids) or
            len(set(ids)) != len(ids)):
        raise ValueError('rogue-node-selection-invalid')
    selected = next((n for n in nodes if n['node_id'] == target), None)
    if selected is None or type(selected.get('state')) is not int or selected['state'] != 0:
        raise ValueError('rogue-node-selection-invalid')
    finished = [n for n in nodes if type(n.get('state')) is int and n['state'] == 3]
    if finished:
        if any(type(n.get('col')) is not int for n in finished):
            raise ValueError('rogue-node-selection-invalid')
        max_col = max(n['col'] for n in finished)
        last = [n for n in finished if n['col'] == max_col]
        if len(last) != 1 or not isinstance(last[0].get('next_id_list'), list) or target not in last[0]['next_id_list']:
            raise ValueError('rogue-node-not-adjacent')
    elif type(selected.get('col')) is not int or selected['col'] != 1:
        raise ValueError('rogue-node-not-adjacent')
    return deepcopy(selected)


def select_battle_node(state, target, *, piggy_trigger=None):
    """Enter only a configured battle room; other types need their own rule."""
    selected = check_node_selection(state, target)
    if (not _basic_state_valid(state) or
            type(selected.get('node_type')) is not int or type(selected.get('param')) is not int or
            (selected['node_type'], selected['param']) not in BATTLE_STAGE_TYPES):
        raise ValueError('rogue-node-not-supported-battle')
    if ('run_config' in state and state['attrs'].get(28, 0) > 0 and
            selected['node_type'] in (1, 2)):
        raise ValueError('rogue-node-exempt-required')
    rt_before = state.get('effect_runtime') or {}
    silence_left = rt_before.get('silence_remaining', 0) if isinstance(rt_before, dict) else 0
    piggy_active = has_active_relic(state, 1310056) and selected['node_type'] == 1 and silence_left == 0
    if piggy_active and type(piggy_trigger) is not bool:
        raise ValueError('rogue-piggy-intent-invalid')
    if not piggy_active and piggy_trigger is not None:
        raise ValueError('rogue-piggy-intent-invalid')
    candidate = deepcopy(state)
    candidate['node_id'] = target
    for node in candidate['nodes']:
        if node['node_id'] != target and node.get('col') == selected.get('col') and node.get('state') == 0:
            node['state'] = 2
    target_node = next(n for n in candidate['nodes'] if n['node_id'] == target)
    apply_room_enter_effects(candidate, target, selected['node_type'])
    if piggy_active and piggy_trigger:
        orig_stage = target_node['param']
        target_node['param'] = 4105101
        trigger_piggy_stage(candidate)
        rt = ensure_runtime(candidate)
        rt['silenced_nodes'][str(target)] = {
            'original_node_type': 1,
            'original_stage': orig_stage,
            'effective_stage': 4105101,
        }
    if silence_left > 0 and has_active_relic(candidate, 1310046) and selected['node_type'] in (1, 2, 3):
        rt = ensure_runtime(candidate)
        rt['silenced_nodes'][str(target)] = {
            'original_node_type': selected['node_type'],
            'original_stage': target_node['param'],
            'effective_stage': 4101101,
        }
        target_node['param'] = 4101101
    return candidate


def advance_floor(state, next_floor_intent):
    """Move from a completed ordinary floor using a fully selected next graph."""
    if (not isinstance(state, dict) or state.get('phase') != 'active' or
            type(state.get('floor')) is not int or state['floor'] not in (1, 2) or
            state.get('floor_state') != 1 or state.get('hidden') is not False or
            state.get('node_id') != 0 or state.get('pending') is not None or
            state.get('battle_attempt') is not None or state.get('battle_victory') is not None or
            state.get('map_switch') is not None or
            not _basic_state_valid(state)):
        raise ValueError('rogue-next-floor-unsupported')
    nodes = state.get('nodes')
    if (not isinstance(nodes, list) or not nodes or
            any(not isinstance(node, dict) or type(node.get('state')) is not int or node['state'] not in (2, 3) for node in nodes) or
            not any(node.get('col') == 7 and node.get('node_type') == 3 and node['state'] == 3 for node in nodes)):
        raise ValueError('rogue-next-floor-invalid')
    other_nodes = state.get('other_nodes', [])
    if other_nodes and (not _story_relay_node_valid(other_nodes) or other_nodes[0].get('state') != 3):
        raise ValueError('rogue-next-floor-invalid')
    result = validate_floor_intent(next_floor_intent)
    if result['floor'] != state['floor'] + 1:
        raise ValueError('rogue-next-floor-invalid')
    candidate = deepcopy(state)
    candidate['floor'] += 1
    candidate['map_id'] += 1
    candidate['floor_state'] = 0
    candidate['nodes'] = result['nodes']
    candidate['other_nodes'] = []
    candidate['map_switch'] = None
    candidate['hidden'] = False
    return candidate


def next_floor_notifications(candidate):
    if (not isinstance(candidate, dict) or candidate.get('phase') != 'active' or
            candidate.get('floor') not in (2, 3) or candidate.get('floor_state') != 0 or
            candidate.get('node_id') != 0 or candidate.get('pending') is not None):
        raise ValueError('rogue-next-floor-invalid')
    return [initialization_notifications({'active': candidate})[0], (88009, {'result': 0})]


def open_event_10010(state, target, *, extra_event=None):
    return _open_basic_event(state, target, 10010, extra_event)


def open_event_10040(state, target, *, extra_event=None):
    return _open_basic_event(state, target, 10040, extra_event)


def _open_basic_event(state, target, event_id, extra_event):
    """Open one of the fixed source events; unknown events fail closed."""
    selected = check_node_selection(state, target)
    revision = state.get('next_pending_revision')
    if (not _basic_state_valid(state) or
            selected.get('node_type') != 7 or selected.get('param') != event_id or event_id not in (10010, 10040) or
            not _uint(revision, 2**64 - 2)):
        raise ValueError('rogue-event-unsupported')
    bonus = state['mechanisms'].get('1200002')
    if bonus is not None:
        if type(extra_event) is not int or extra_event not in (10010, 10040) or extra_event not in FLOOR_ROOMS[str(7000 + state['floor'])]['params']:
            raise ValueError('rogue-event-extra-unsupported')
    elif extra_event is not None:
        raise ValueError('rogue-event-extra-unsupported')
    candidate = deepcopy(state)
    extra_queue = []
    if bonus is not None:
        extra_queue = [{'kind': 'event', 'payload': {'event_id': extra_event,
            'options': list((EVENT_10010 if extra_event == 10010 else EVENT_10040)['events'][str(extra_event)]['option_list']),
            'source_acquisition': bonus['acquisition']}}]
        _expire_mechanism(candidate, 1200002)
    candidate['node_id'] = target
    next(n for n in candidate['nodes'] if n['node_id'] == target)['state'] = 1
    for node in candidate['nodes']:
        if node['node_id'] != target and node.get('col') == selected.get('col') and node.get('state') == 0:
            node['state'] = 2
    apply_room_enter_effects(candidate, target, 7)
    candidate['next_pending_revision'] += 1
    candidate['pending'] = dict(run_id=state['run_id'], floor=state['floor'], hidden=state['hidden'],
        map_id=state['map_id'], node_id=target, kind='event', revision=revision,
        payload={'event_id': event_id, 'options': list((EVENT_10010 if event_id == 10010 else EVENT_10040)['events'][str(event_id)]['option_list'])}, queue=extra_queue)
    validate_pending(candidate)
    return candidate


def open_default_ending_event(state, target):
    selected = check_node_selection(state, target)
    revision = state.get('next_pending_revision')
    if (state.get('floor') != 3 or state.get('difficulty') != 1 or selected.get('node_id') != 603 or selected.get('node_type') != 8 or
            selected.get('param') != 60010 or state.get('ending_id') is not None or
            type(state.get('mech_total')) is not int or not 0 <= state['mech_total'] < 300 or
            not _basic_state_valid(state) or '1200002' in state['mechanisms'] or not _uint(revision, 2**64 - 2)):
        raise ValueError('rogue-ending-event-unsupported')
    candidate = deepcopy(state)
    candidate['node_id'] = target
    next(n for n in candidate['nodes'] if n['node_id'] == target)['state'] = 1
    candidate['next_pending_revision'] += 1
    candidate['pending'] = dict(run_id=state['run_id'], floor=state['floor'], hidden=state['hidden'],
        map_id=state['map_id'], node_id=target, kind='event', revision=revision,
        payload={'event_id': 60010, 'options': [600101]}, queue=[])
    validate_pending(candidate)
    return candidate


def choose_default_ending(state, revision, option, *, finish_gain=None, mechanism_choices=None, collection=None):
    pending = authorize_pending_action(state, 'event_option', revision, option)
    payload = pending['payload']
    nodes = state.get('nodes')
    selected = [n for n in nodes if isinstance(n, dict) and n.get('node_id') == 603] if isinstance(nodes, list) else []
    if (state.get('difficulty') != 1 or state.get('floor') != 3 or state.get('node_id') != 603 or pending['queue'] or len(selected) != 1 or
            selected[0].get('node_type') != 8 or selected[0].get('param') != 60010 or selected[0].get('state') != 1):
        raise ValueError('rogue-ending-event-unsupported')
    if payload == {'event_id': 60011, 'options': []}:
        if option != 0 or state.get('ending_id') != 1:
            raise ValueError('rogue-ending-event-unsupported')
        candidate = deepcopy(state)
        candidate['pending'] = None
        return _finish_or_queue_threshold(candidate, finish_gain, mechanism_choices, collection)
    if payload != {'event_id': 60010, 'options': [600101]} or option != 600101 or state.get('ending_id') is not None:
        raise ValueError('rogue-ending-event-unsupported')
    revision_next = state.get('next_pending_revision')
    bosses = [n for n in state.get('nodes', []) if n.get('node_id') == 703 and n.get('node_type') == 4]
    if not _uint(revision_next, 2**64 - 2) or len(bosses) != 1:
        raise ValueError('rogue-ending-event-invalid')
    candidate = deepcopy(state)
    next(n for n in candidate['nodes'] if n['node_id'] == 703)['param'] = 4103301
    candidate['ending_id'] = 1
    candidate['pending']['revision'] = revision_next
    candidate['pending']['payload'] = {'event_id': 60011, 'options': []}
    candidate['next_pending_revision'] += 1
    return candidate


def _finish_extra_frames(before, candidate, finish_delta):
    """Build optional delta frames for room-finish item/effect/hero mutations."""
    frames = []
    if finish_delta['item_rows']:
        frames.append((88021, {'item_list': finish_delta['item_rows']}))
        frames.append((88205, {'update_list': finish_delta['operate_rows']}))
    eff_delta = effect_list_delta(before.get('effects', []), candidate.get('effects', []))
    if eff_delta:
        frames.append((88017, {'effect_list': eff_delta}))
    return frames


def event_notifications(candidate, *, opening, before=None, delta=None):
    """Build the supported event's ordered frames after candidate validation."""
    if type(opening) is not bool or not isinstance(candidate, dict):
        raise ValueError('rogue-event-invalid')
    snapshot = initialization_notifications({'active': candidate})
    pending = candidate.get('pending')
    if pending is not None and pending.get('kind') not in ('event', 'mechanism', 'battle', 'recruit', 'reward'):
        raise ValueError('rogue-event-invalid')
    if opening and pending is None:
        raise ValueError('rogue-event-invalid')
    frames = [(88005 if opening else 88025, {'result': 0})]
    if opening and pending is not None and any(
            isinstance(e.get('payload'), dict) and 'source_acquisition' in e['payload']
            for e in pending.get('queue', [])):
        frames.extend([(88021, {'item_list': [{'opt': 2, 'treasure_list': [], 'other_list': [1200002]}]}),
                       (88205, {'update_list': [{'operate': 2, 'id': 1200002, 'source_type': 1}]})])
    if not opening:
        frames.append(snapshot[1])
        if delta is not None:
            if delta.get('item_rows'):
                frames.append((88021, {'item_list': delta['item_rows']}))
                frames.append((88205, {'update_list': delta['operate_rows']}))
        elif before is not None:
            item_rows = []
            operate_rows = []
            old_tr = {row['id']: row['rare'] for row in before.get('treasures', [])}
            new_tr = {row['id']: row['rare'] for row in candidate.get('treasures', [])}
            for row in candidate.get('treasures', []):
                tid, rare = row['id'], row['rare']
                if tid not in old_tr:
                    item_rows.append({'opt': 1, 'treasure_list': [deepcopy(row)], 'other_list': []})
                    operate_rows.append({'operate': 1, 'id': tid, 'is_new': 1, 'rare': rare,
                                         'source_rare': 0, 'source_type': 1, 'source_item_id': 1310016})
                elif rare > old_tr[tid]:
                    item_rows.append({'opt': 3, 'treasure_list': [deepcopy(row)], 'other_list': []})
                    operate_rows.append({'operate': 3, 'id': tid, 'is_new': 0, 'rare': rare,
                                         'source_rare': old_tr[tid], 'source_type': 1, 'source_item_id': 1310022})
            for tid, old_rare in old_tr.items():
                if tid not in new_tr:
                    item_rows.append({'opt': 2, 'treasure_list': [{'id': tid, 'rare': old_rare}], 'other_list': []})
                    operate_rows.append({'operate': 2, 'id': tid, 'rare': old_rare, 'source_type': 2})
            old_rel = set(before.get('other_items', []))
            new_rel = set(candidate.get('other_items', []))
            for rel in [r for r in candidate.get('other_items', []) if r not in old_rel]:
                item_rows.append({'opt': 1, 'treasure_list': [], 'other_list': [rel]})
                operate_rows.append({'operate': 1, 'id': rel, 'is_new': 1, 'rare': 1,
                                     'source_rare': 0, 'source_type': 1, 'source_item_id': 1310016})
            for rel in [r for r in before.get('other_items', []) if r not in new_rel]:
                item_rows.append({'opt': 2, 'treasure_list': [], 'other_list': [rel]})
                operate_rows.append({'operate': 2, 'id': rel, 'rare': 1, 'source_type': 3})
            if item_rows:
                frames.append((88021, {'item_list': item_rows}))
                frames.append((88205, {'update_list': operate_rows}))
        if before is not None:
            eff_delta = effect_list_delta(before.get('effects', []), candidate.get('effects', []))
            if eff_delta:
                frames.append((88017, {'effect_list': eff_delta}))
            if candidate.get('heroes') != before.get('heroes'):
                frames.append(snapshot[2])
        if delta is not None and delta.get('worldline_id') in _STORY_ENDING_ROOMS.values():
            frames.append((88215, {'id': delta['worldline_id']}))
    elif before is not None:
        eff_delta = effect_list_delta(before.get('effects', []), candidate.get('effects', []))
        if eff_delta:
            frames.append((88017, {'effect_list': eff_delta}))
        if candidate.get('heroes') != before.get('heroes'):
            frames.append(snapshot[2])
    frames.extend([(88003, _wire_map_update(candidate)), snapshot[0]])
    if candidate['floor_state'] == 1:
        frames.append((88221, {'sign': 1}))
    if pending is not None and pending['kind'] in ('event', 'mechanism', 'recruit', 'reward'):
        frames.append(snapshot[-1])
    else:
        frames.append((88023, {'event_id': 0, 'opt_list': [], 'trigger_type': 0}))
    return frames


def open_basic_shop(state, target, choices, step_gain, collection, *, discounts=None):
    """Persist a selected four-offer basic shop without sampling on replay."""
    selected = check_node_selection(state, target)
    revision = state.get('next_pending_revision')
    treasure_slots, relic_slots = _shop_slot_counts(state)
    offer_count = treasure_slots + relic_slots
    if (selected.get('node_type') != 5 or not _basic_state_valid(state) or
            not _uint(revision, 2**64 - 2) or not isinstance(choices, list) or len(choices) != offer_count or
            any(type(item) is not int for item in choices) or
            not _collection_valid(collection) or
            type(step_gain) is not int or not 10 <= step_gain <= 15):
        raise ValueError('rogue-shop-unsupported')
    slices = (
        (choices[:treasure_slots], set(SHOP['treasures'])),
        (choices[treasure_slots:], set(SHOP['relics'])),
    )
    for cat_choices, pool_set in slices:
        if any(item != 0 and item not in pool_set for item in cat_choices):
            raise ValueError('rogue-shop-unsupported')
        non_zero = [item for item in cat_choices if item != 0]
        if len(set(non_zero)) != len(non_zero):
            raise ValueError('rogue-shop-unsupported')
    discount_mechanism = state['mechanisms'].get('1200001')
    if discount_mechanism is not None:
        if (not isinstance(discounts, list) or len(discounts) != offer_count or
                any(type(value) is not int or
                    (value != 100 if item == 0 else not 50 <= value <= 90)
                    for item, value in zip(choices, discounts))):
            raise ValueError('rogue-shop-discount-invalid')
    elif discounts is not None:
        raise ValueError('rogue-shop-discount-invalid')
    _validate_shop_choices(state, choices, structure_error='rogue-shop-unsupported')
    offers = _build_shop_offers(choices, treasure_slots, collection, discounts=discounts)
    candidate = deepcopy(state)
    discount_acquisition = discount_mechanism['acquisition'] if discount_mechanism is not None else 0
    if discount_mechanism is not None:
        _expire_mechanism(candidate, 1200001)
    candidate['node_id'] = target
    next(n for n in candidate['nodes'] if n['node_id'] == target)['state'] = 1
    for node in candidate['nodes']:
        if node['node_id'] != target and node.get('col') == selected.get('col') and node.get('state') == 0:
            node['state'] = 2
    apply_room_enter_effects(candidate, target, 5)
    refresh_allowed = candidate['attrs'].get(30, 0) > 0
    payload = {'offers': offers, 'step_gain': step_gain, 'refresh_allowed': refresh_allowed,
               'refresh_cost': 20 if refresh_allowed else 0,
               'balance': candidate['attrs'][6], 'discount_acquisition': discount_acquisition}
    if refresh_allowed:
        payload['refresh_times'] = 0
    candidate['next_pending_revision'] += 1
    candidate['pending'] = dict(run_id=state['run_id'], floor=state['floor'], hidden=state['hidden'],
        map_id=state['map_id'], node_id=target, kind='shop', revision=revision,
        payload=payload, queue=[])
    validate_pending(candidate)
    return candidate


def leave_basic_shop(state, revision, index, *, mechanism_choices=None, collection=None, finish_intent=None):
    pending = authorize_pending_action(state, 'shop_leave', revision, index)
    if (pending['queue'] or not _shop_payload_valid(pending['payload'], allow_restock=state['attrs'].get(24, 0) > 0, state=state) or
            not isinstance(state.get('attrs'), dict) or type(state['attrs'].get(6)) is not int or
            state['attrs'][6] != pending['payload']['balance']):
        raise ValueError('rogue-shop-unsupported')
    candidate = deepcopy(state)
    candidate['pending'] = None
    candidate = _finish_or_queue_threshold(
        candidate, pending['payload']['step_gain'], mechanism_choices, collection, finish_intent=finish_intent)
    return candidate


def shop_open_notifications(candidate, *, before=None):
    if not isinstance(candidate, dict) or not isinstance(candidate.get('pending'), dict) or candidate['pending'].get('kind') != 'shop':
        raise ValueError('rogue-shop-state-invalid')
    snapshot = initialization_notifications({'active': candidate})
    frames = [(88005, {'result': 0}), (88003, _wire_map_update(candidate))]
    if candidate['pending']['payload']['discount_acquisition']:
        frames.extend([(88021, {'item_list': [{'opt': 2, 'treasure_list': [], 'other_list': [1200001]}]}),
                       (88205, {'update_list': [{'operate': 2, 'id': 1200001, 'source_type': 1}]})])
    if before is not None:
        eff_delta = effect_list_delta(before.get('effects', []), candidate.get('effects', []))
        if eff_delta:
            frames.append((88017, {'effect_list': eff_delta}))
    frames.extend([snapshot[-1], snapshot[1]])
    return frames


def shop_leave_notifications(candidate, *, before=None):
    if not isinstance(candidate, dict) or (candidate.get('pending') is not None and candidate['pending'].get('kind') != 'mechanism'):
        raise ValueError('rogue-shop-state-invalid')
    if candidate.get('pending') is None and candidate.get('node_id') != 0:
        raise ValueError('rogue-shop-state-invalid')
    snapshot = initialization_notifications({'active': candidate})
    frames = [(88223, {'result': 0}), snapshot[1]]
    if before is not None:
        eff_delta = effect_list_delta(before.get('effects', []), candidate.get('effects', []))
        if eff_delta:
            frames.append((88017, {'effect_list': eff_delta}))
    frames.extend([(88003, _wire_map_update(candidate)), snapshot[0]])
    if candidate['pending'] is not None:
        frames.append(snapshot[-1])
    elif candidate['floor_state'] == 1:
        frames.append((88221, {'sign': 1}))
    return frames


def buy_basic_shop_item(state, revision, index, collection, *, restock=None, relic_intent=None):
    """Buy a confirmed client-affix treasure or pool301 shop relic."""
    pending = authorize_pending_action(state, 'shop_buy', revision, index)
    payload = pending['payload']
    attrs = state.get('attrs')
    allow_restock = isinstance(attrs, dict) and attrs.get(24, 0) > 0
    if (pending['queue'] or not _shop_payload_valid(payload, allow_restock=allow_restock, state=state) or
            not _collection_valid(collection)):
        raise ValueError('rogue-shop-unsupported')
    offer = payload['offers'][index - 1]
    item_id = offer['id']
    cfg = ITEMS[str(item_id)]
    if ((cfg['type'] == 4 and str(item_id) not in CLIENT_AFFIX_ITEMS) or
            (cfg['type'] == 3 and (item_id not in POOL301_ID_SET or item_id in state['other_items'] or
                                   str(item_id) not in SHOP['prices'])) or
            cfg['type'] not in (3, 4)):
        raise ValueError('rogue-shop-item-unsupported')
    if (not _basic_state_valid(state) or
            any(t['id'] == item_id for t in state['treasures']) or item_id in state['other_items']):
        raise ValueError('rogue-shop-item-invalid')
    revision_next = state.get('next_pending_revision')
    if (not isinstance(attrs, dict) or type(attrs.get(6)) is not int or attrs[6] != payload['balance'] or
            type(attrs.get(11)) is not int or attrs[11] < 0 or not _uint(revision_next, 2**64 - 2)):
        raise ValueError('rogue-shop-state-invalid')
    base = compute_shop_price(
        item_id, offer['rare'], attrs, offer['discount'],
        has_discount_mechanism=bool(payload['discount_acquisition']))
    if attrs[6] < base:
        raise ValueError('rogue-shop-balance-insufficient')
    candidate = deepcopy(state)
    candidate['attrs'][6] -= base
    was_1310002 = has_active_relic(candidate, 1310002)
    was_1310004 = candidate['attrs'].get(24, 0) > 0
    if was_1310002 and base > 0:
        expire_owned_relic(candidate, 1310002)
    extra_items = []
    extra_ops = []
    mutated_heroes = False
    if cfg['type'] == 4:
        if relic_intent is not None:
            raise ValueError('rogue-relic-intent-invalid')
        candidate['treasures'].append({'id': item_id, 'rare': offer['rare']})
        item_row = {'opt': 1, 'treasure_list': [{'id': item_id, 'rare': offer['rare']}], 'other_list': []}
        adds = [item_id] if item_id not in collection else []
    else:
        adds, extra_items, extra_ops, mutated_heroes = apply_relic_acquisition(
            candidate, item_id, collection, relic_intent=relic_intent)
        item_row = {'opt': 1, 'treasure_list': [], 'other_list': [item_id]}
    entry = candidate['pending']['payload']['offers'][index - 1]
    if was_1310004:
        owned_now = {t['id'] for t in candidate['treasures']} | set(candidate['other_items'])
        other_offered = {row['id'] for row in candidate['pending']['payload']['offers']
                         if row['index'] != index and row['id'] > 0}
        treasure_slots, _ = _shop_slot_counts(candidate)
        pool = SHOP['treasures'] if index <= treasure_slots else SHOP['relics']
        eligible = sorted(pid for pid in pool if pid not in owned_now and pid not in other_offered and pid != item_id)
        if _is_run_decisions(restock):
            restock = restock.shop_restock(candidate, index, eligible)
        if eligible:
            if (not isinstance(restock, dict) or set(restock) != {'id', 'discount'} or
                    type(restock['id']) is not int or restock['id'] not in eligible or
                    type(restock['discount']) is not int or restock['discount'] not in (60, 70, 80, 90)):
                raise ValueError('rogue-shop-restock-invalid')
            rid = restock['id']
            entry['id'] = rid
            entry['sold'] = False
            entry['rare'] = _treasure_rarity(rid) if index <= treasure_slots else (ITEMS[str(rid)]['sub_type'] or 1)
            entry['discount'] = restock['discount']
            entry['is_new'] = int(rid not in (set(collection) | set(adds)))
        else:
            if restock is not None and restock != {'id': 0}:
                raise ValueError('rogue-shop-restock-invalid')
            entry['id'] = 0
            entry['sold'] = True
            entry['rare'] = 0
            entry['discount'] = 100
            entry['is_new'] = 0
    else:
        if _is_explicit_arg(restock):
            raise ValueError('rogue-shop-restock-invalid')
        entry['sold'], entry['is_new'] = True, 0
    refresh_now = candidate['attrs'].get(30, 0) > 0
    if refresh_now and not candidate['pending']['payload']['refresh_allowed']:
        candidate['pending']['payload']['refresh_allowed'] = True
        candidate['pending']['payload']['refresh_times'] = 0
        candidate['pending']['payload']['refresh_cost'] = 20
    candidate['pending']['payload']['balance'] = candidate['attrs'][6]
    candidate['pending']['revision'] = revision_next
    candidate['next_pending_revision'] += 1
    snapshot = initialization_notifications({'active': candidate})
    main_op = {'operate': 1, 'id': item_id, 'is_new': int(item_id not in collection),
               'rare': offer['rare'], 'source_rare': 0, 'source_type': 2, 'source_item_id': 0}
    frames = [(88223, {'result': 0}), snapshot[1], (88021, {'item_list': [item_row] + extra_items}),
              (88205, {'update_list': [main_op] + extra_ops})]
    if mutated_heroes:
        frames.append(snapshot[2])
    eff_delta = effect_list_delta(state.get('effects', []), candidate.get('effects', []))
    if eff_delta:
        frames.append((88017, {'effect_list': eff_delta}))
    frames.extend([snapshot[-1], snapshot[0]])
    effect = {'collection_add': item_id if item_id not in collection else None, 'requires_outside_frame': True}
    if [i for i in adds if i != item_id]:
        effect['collection_adds'] = adds
    return candidate, effect, frames


def refresh_basic_shop(state, revision, choices, collection):
    """Consume 1310054 shop refresh (20 * 2**times) with caller-fixed unowned choices."""
    pending = authorize_pending_action(state, 'shop_refresh', revision, None)
    payload = pending['payload']
    attrs = state.get('attrs')
    allow_restock = isinstance(attrs, dict) and attrs.get(24, 0) > 0
    if (pending['queue'] or not _shop_payload_valid(payload, allow_restock=allow_restock, state=state) or
            not _basic_state_valid(state) or not _collection_valid(collection)):
        raise ValueError('rogue-shop-refresh-unsupported')
    if attrs.get(30, 0) <= 0 or not payload.get('refresh_allowed'):
        raise ValueError('rogue-shop-refresh-unsupported')
    times = payload.get('refresh_times', 0)
    cost = payload['refresh_cost']
    revision_next = state.get('next_pending_revision')
    if (type(attrs.get(6)) is not int or attrs[6] != payload['balance'] or attrs[6] < cost or
            not _uint(revision_next, 2**64 - 2)):
        raise ValueError('rogue-shop-balance-insufficient')
    treasure_slots, _relic_slots = _shop_slot_counts(state)
    _validate_shop_choices(state, choices, structure_error='rogue-shop-choices-invalid')
    candidate = deepcopy(state)
    candidate['attrs'][6] -= cost
    if cost > 0 and has_active_relic(candidate, 1310002):
        expire_owned_relic(candidate, 1310002)
    offers = _build_shop_offers(choices, treasure_slots, collection)
    new_times = times + 1
    candidate['pending']['payload']['offers'] = offers
    candidate['pending']['payload']['refresh_times'] = new_times
    candidate['pending']['payload']['refresh_cost'] = 20 * (2 ** new_times)
    candidate['pending']['payload']['balance'] = candidate['attrs'][6]
    candidate['pending']['payload']['discount_acquisition'] = 0
    candidate['pending']['revision'] = revision_next
    candidate['next_pending_revision'] += 1
    snapshot = initialization_notifications({'active': candidate})
    frames = [(88225, {'result': 0}), snapshot[1]]
    eff_delta = effect_list_delta(state.get('effects', []), candidate.get('effects', []))
    if eff_delta:
        frames.append((88017, {'effect_list': eff_delta}))
    frames.extend([snapshot[-1], snapshot[0]])
    return candidate, {'refresh_cost': cost}, frames


def choose_event_10010(state, revision, option, *, finish_gain=None, mechanism_choices=None, collection=None,
                       finish_intent=None):
    """Apply fixed deterministic branches 100101/100103 and terminal close.

    The random reward branch 100102 is rejected until its full queue and item
    effects can be validated. Threshold and item effects also fail closed.
    """
    pending = authorize_pending_action(state, 'event_option', revision, option)
    node = next((n for n in state['nodes'] if n.get('node_id') == state['node_id']), None)
    if (not node or node.get('node_type') != 7 or node.get('param') not in (10010, 10040) or
            node.get('state') != 1 or not _basic_state_valid(state)):
        raise ValueError('rogue-event-unsupported')
    payload = pending['payload']
    event_id = payload.get('event_id')
    if event_id in (10011, 10013):
        if option != 0 or payload.get('options') != []:
            raise ValueError('rogue-event-unsupported')
        return _event_finish_or_promote(state, pending, finish_gain, mechanism_choices, collection,
                                        finish_intent=finish_intent)
    if event_id != 10010 or payload.get('options') != EVENT_10010['events']['10010']['option_list'] or option not in (100101, 100103):
        raise ValueError('rogue-event-unsupported')
    new_revision = state.get('next_pending_revision')
    attrs = state.get('attrs')
    effect_id = EVENT_10010['event_options'][str(option)]['effect_ids'][0]
    effect = EVENT_10010['effects'][str(effect_id)]
    if effect['action'] != 1 or effect['params'][0] != 1 or len(effect['params']) != 4:
        raise ValueError('rogue-event-unsupported')
    attr, delta = effect['params'][1], effect['params'][3]
    next_event = {100101: 10011, 100103: 10013}[option]
    if (not _uint(new_revision, 2**64 - 2) or not isinstance(attrs, dict) or
            type(attrs.get(attr)) is not int or not 0 <= attrs[attr] <= 2**32 - 1 - delta):
        raise ValueError('rogue-event-invalid')
    if attr == 1 and (type(attrs.get(20)) is not int or attrs[20] <= 0 or attrs[1] + delta >= attrs[20]):
        raise ValueError('rogue-event-threshold-unsupported')
    candidate = deepcopy(state)
    candidate['attrs'][attr] += delta
    if attr == 1:
        if type(candidate.get('mech_total')) is not int or candidate['mech_total'] < 0:
            raise ValueError('rogue-event-invalid')
        candidate['mech_total'] += delta
    candidate['pending']['revision'] = new_revision
    candidate['pending']['payload'] = {'event_id': next_event, 'options': []}
    candidate['next_pending_revision'] += 1
    return candidate


def _event_finish_or_promote(state, pending, finish_gain, mechanism_choices, collection, *, finish_intent=None):
    candidate = deepcopy(state)
    if pending['queue']:
        if (not _extra_event_queue_valid(pending['queue']) or _is_explicit_arg(finish_gain) or
                _is_explicit_arg(mechanism_choices) or _is_explicit_arg(finish_intent) or
                not _uint(state.get('next_pending_revision'), 2**64 - 2)):
            raise ValueError('rogue-event-extra-unsupported')
        following = pending['queue'][0]['payload']
        candidate['pending']['payload'] = {'event_id': following['event_id'], 'options': list(following['options'])}
        candidate['pending']['queue'] = []
        candidate['pending']['revision'] = candidate['next_pending_revision']
        candidate['next_pending_revision'] += 1
        return candidate
    candidate['pending'] = None
    return _finish_or_queue_threshold(candidate, finish_gain, mechanism_choices, collection, finish_intent=finish_intent)


def choose_event_10040(state, revision, option, *, finish_gain=None, mechanism_choices=None, collection=None,
                       finish_intent=None):
    """Implement deterministic 100402 -> 100421; random branch fails closed."""
    pending = authorize_pending_action(state, 'event_option', revision, option)
    node = next((n for n in state['nodes'] if n.get('node_id') == state['node_id']), None)
    if (not node or node.get('node_type') != 7 or node.get('param') not in (10010, 10040) or
            node.get('state') != 1 or not _basic_state_valid(state)):
        raise ValueError('rogue-event-unsupported')
    payload = pending['payload']
    if payload == {'event_id': 10043, 'options': []}:
        if option != 0:
            raise ValueError('rogue-event-unsupported')
        return _event_finish_or_promote(state, pending, finish_gain, mechanism_choices, collection,
                                        finish_intent=finish_intent)
    mapping = {100402: (10040, 10042), 100421: (10042, 10043)}
    if option not in mapping:
        raise ValueError('rogue-event-unsupported')
    source_event, next_event = mapping[option]
    if payload != {'event_id': source_event, 'options': EVENT_10040['events'][str(source_event)]['option_list']}:
        raise ValueError('rogue-event-unsupported')
    effect_id = EVENT_10040['event_options'][str(option)]['effect_ids'][0]
    effect = EVENT_10040['effects'][str(effect_id)]
    if effect['action'] != 1 or effect['params'][:3] != [1, 6, 0] or len(effect['params']) != 4:
        raise ValueError('rogue-event-unsupported')
    amount = effect['params'][3]
    attrs = state.get('attrs')
    if (not _uint(state.get('next_pending_revision'), 2**64 - 2) or not isinstance(attrs, dict) or
            type(attrs.get(26, 0)) is not int or attrs.get(26, 0) < 0 or type(attrs.get(6)) is not int):
        raise ValueError('rogue-event-invalid')
    added = 0 if (attrs.get(26, 0) != 0 or has_active_relic(state, 1310022)) else amount
    if not 0 <= attrs[6] <= 2**32 - 1 - added:
        raise ValueError('rogue-event-invalid')
    candidate = deepcopy(state)
    candidate['attrs'][6] += added
    run_facts.record_gold_gain(candidate, added)
    candidate['pending']['payload'] = {'event_id': next_event, 'options': list(EVENT_10040['events'][str(next_event)]['option_list'])}
    candidate['pending']['revision'] = candidate['next_pending_revision']
    candidate['next_pending_revision'] += 1
    return candidate


def _effective_step_gain(state, gain):
    if type(gain) is not int or not 10 <= gain <= 15:
        raise ValueError('rogue-room-finish-unsupported')
    attrs = state.get('attrs') if isinstance(state, dict) else None
    boost = attrs.get(22, 0) if isinstance(attrs, dict) else None
    if type(boost) is not int or not 0 <= boost <= MAX_VALUE:
        raise ValueError('rogue-room-finish-unsupported')
    return (gain * (1000 + boost)) // 1000


def finish_room_basic(state, gain):
    return _finish_room_basic(state, gain, resolve_threshold=False)


def apply_room_finish(state, gain, *, finish_intent=None, collection=frozenset(), prior_owned=None):
    """Finish a resolved room with deterministic finish_intent and full deltas."""
    if not _collection_valid(collection):
        raise ValueError('rogue-room-finish-invalid')
    delta = {}
    candidate = _finish_room_basic(
        state, gain, resolve_threshold=False, prior_owned=prior_owned,
        collection=collection, finish_intent=finish_intent, out_delta=delta)
    snapshot = initialization_notifications({'active': candidate})
    frames = [(88003, _wire_map_update(candidate)),
              snapshot[0], snapshot[1]]
    frames.extend(_finish_extra_frames(state, candidate, delta))
    if delta['mutated_heroes']:
        frames.append(snapshot[2])
    if candidate['floor_state'] == 1:
        frames.append((88221, {'sign': 1}))
    effect = {'collection_adds': delta['adds'], 'requires_outside_frame': bool(delta['adds'])}
    return candidate, effect, frames


def _finish_room_basic(state, gain, *, resolve_threshold, prior_owned=None, collection=None,
                       finish_intent=None, out_delta=None):
    """Finish a resolved room using an already selected step gain and fire moment=10/11/13 effects."""
    if (not isinstance(state, dict) or state.get('phase') != 'active' or
            state.get('pending') is not None or state.get('battle_attempt') is not None or state.get('battle_victory') is not None or
            not _basic_state_valid(state) or
            type(gain) is not int or not 10 <= gain <= 15):
        raise ValueError('rogue-room-finish-unsupported')
    if collection is not None and not _collection_valid(collection):
        raise ValueError('rogue-room-finish-invalid')
    nodes = state.get('nodes')
    if not isinstance(nodes, list) or len(nodes) > 1024:
        raise ValueError('rogue-room-finish-invalid')
    matches = [node for node in nodes if isinstance(node, dict) and node.get('node_id') == state.get('node_id')]
    if len(matches) != 1 or type(matches[0].get('state')) is not int or matches[0]['state'] != 1:
        raise ValueError('rogue-room-finish-invalid')
    node = matches[0]
    if type(node.get('node_type')) is not int or not isinstance(node.get('next_id_list'), list):
        raise ValueError('rogue-room-finish-invalid')
    attrs = state.get('attrs')
    effective = _effective_step_gain(state, gain)
    if (not isinstance(attrs, dict) or type(attrs.get(1)) is not int or type(attrs.get(20)) is not int or
            attrs[1] < 0 or attrs[20] <= 0 or
            (attrs[1] + effective >= attrs[20]) != resolve_threshold or attrs[1] + effective >= 2 * attrs[20] or
            type(state.get('mech_total')) is not int or state['mech_total'] < 0 or
            any(type(state.get(key)) is not int or state[key] < 0 for key in ('room_passed_count', 'battle_passed_count'))):
        raise ValueError('rogue-room-finish-unsupported')
    candidate = deepcopy(state)
    selected = next(n for n in candidate['nodes'] if n['node_id'] == state['node_id'])
    selected['state'] = 3
    for neighbor in candidate['nodes']:
        if neighbor['node_id'] in selected['next_id_list'] and neighbor.get('state') == 2:
            neighbor['state'] = 0
    candidate['room_passed_count'] += 1
    if 'run_config' not in candidate and selected['node_type'] in (1, 2, 3, 4, 11):
        candidate['battle_passed_count'] += 1
    candidate['attrs'][1] += effective - (attrs[20] if resolve_threshold else 0)
    candidate['mech_total'] += effective
    if effective > gain and has_active_relic(candidate, 1310020):
        rt = ensure_runtime(candidate)
        c = rt['counters'].setdefault('13100201', {'moment_time': 0, 'calc_value': 0})
        c['moment_time'] += 1
        c['calc_value'] += effective - gain
        sync_effects(candidate)
    _consume_silenced_node_override(candidate, selected['node_id'])
    resolved_prior = set(candidate['other_items']) if prior_owned is None else prior_owned
    resolved_collection = frozenset() if collection is None else collection
    if _is_run_decisions(finish_intent):
        finish_intent = finish_intent.finish_intent(
            candidate, selected['node_id'], selected['node_type'],
            resolved_prior, resolved_collection)
    adds, item_rows, operate_rows, mutated_heroes = apply_room_finish_effects(
        candidate, selected['node_id'], selected['node_type'],
        prior_owned=resolved_prior,
        collection=resolved_collection,
        finish_intent=finish_intent)
    _restore_configured_technology_effects(state, candidate)
    candidate['node_id'] = 0
    if (candidate.get('hidden') is False and any(n.get('state') == 3 for n in candidate['nodes']) and
            not any(n.get('state') in (0, 1) for n in candidate['nodes'])):
        candidate['floor_state'] = 1
    if out_delta is not None:
        out_delta.update(adds=adds, item_rows=item_rows, operate_rows=operate_rows, mutated_heroes=mutated_heroes)
    return candidate


def prepare_threshold_mechanism(state, gain, choices, collection):
    """Persist a threshold head; no room count or gain is applied yet."""
    attrs = state.get('attrs') if isinstance(state, dict) else None
    revision = state.get('next_pending_revision') if isinstance(state, dict) else None
    nodes = state.get('nodes') if isinstance(state, dict) else None
    owned = state.get('other_items') if isinstance(state, dict) else None
    unowned = [item for item in sorted(_MECHANISM_IDS) if isinstance(owned, list) and item not in owned]
    candidate_count = min(3, len(unowned))
    selected = [n for n in nodes if isinstance(n, dict) and n.get('node_id') == state.get('node_id')] if isinstance(nodes, list) else []
    if (not _basic_state_valid(state) or state.get('pending') is not None or state.get('battle_attempt') is not None or
            state.get('battle_victory') is not None or len(selected) != 1 or selected[0].get('state') != 1 or
            not isinstance(attrs, dict) or type(attrs.get(1)) is not int or type(attrs.get(20)) is not int or
            attrs[20] <= 0 or type(gain) is not int or not 10 <= gain <= 15 or not _uint(revision, 2**64 - 2) or
            candidate_count == 0 or not isinstance(choices, list) or len(choices) != candidate_count or
            any(type(i) is not int or i not in unowned for i in choices) or
            len(set(choices)) != candidate_count or not _collection_valid(collection)):
        raise ValueError('rogue-mechanism-window-invalid')
    effective = _effective_step_gain(state, gain)
    if not attrs[20] <= attrs[1] + effective < 2 * attrs[20]:
        raise ValueError('rogue-mechanism-window-invalid')
    candidate = deepcopy(state)
    candidate['next_pending_revision'] += 1
    candidate['pending'] = dict(run_id=state['run_id'], floor=state['floor'], hidden=state['hidden'],
        map_id=state['map_id'], node_id=state['node_id'], kind='mechanism', revision=revision,
        payload={'candidates': list(choices), 'new_flags': [int(i not in collection) for i in choices],
                 'step_gain': gain}, queue=[])
    validate_pending(candidate)
    return candidate


def _finish_or_queue_threshold(state, gain, mechanism_choices, collection, *, prior_owned=None,
                               finish_intent=None, out_delta=None):
    attrs = state.get('attrs') if isinstance(state, dict) else None
    boost = attrs.get(22, 0) if isinstance(attrs, dict) else None
    if (not isinstance(attrs, dict) or type(attrs.get(1)) is not int or type(attrs.get(20)) is not int or
            attrs[1] < 0 or attrs[20] <= 0 or type(boost) is not int or not 0 <= boost <= MAX_VALUE or
            (collection is not None and not _collection_valid(collection))):
        raise ValueError('rogue-room-finish-invalid')
    if _is_run_decisions(gain):
        if _is_explicit_arg(mechanism_choices) and not isinstance(mechanism_choices, list):
            raise ValueError('rogue-mechanism-window-invalid')
        if (_is_explicit_arg(finish_intent) and (not isinstance(finish_intent, dict) or
                not set(finish_intent) <= {'pool301_gift', 'relic_intent', 'upgrade_target'})):
            raise ValueError('rogue-room-finish-intent-invalid')
        if prior_owned is not None and (type(prior_owned) not in (set, frozenset) or
                not _basic_relics_valid(list(prior_owned))):
            raise ValueError('rogue-room-finish-invalid')
        nodes = state.get('nodes')
        matches = ([n for n in nodes if isinstance(n, dict) and n.get('node_id') == state.get('node_id')]
                   if isinstance(nodes, list) else [])
        if (state.get('phase') != 'active' or state.get('pending') is not None or
                state.get('battle_attempt') is not None or state.get('battle_victory') is not None or
                not _basic_state_valid(state) or len(matches) != 1 or matches[0].get('state') != 1):
            raise ValueError('rogue-room-finish-unsupported')
        gain = gain.step_gain()
    elif type(gain) is not int:
        raise ValueError('rogue-room-finish-invalid')
    effective = _effective_step_gain(state, gain)
    if attrs[1] + effective >= attrs[20]:
        owned = state.get('other_items')
        unowned = [item for item in _MECHANISM_IDS if not isinstance(owned, list) or item not in owned]
        if not unowned:
            if _is_run_decisions(mechanism_choices):
                mechanism_choices = mechanism_choices.mechanism_choices(state)
            elif mechanism_choices is not None and not (type(mechanism_choices) is list and not mechanism_choices):
                raise ValueError('rogue-mechanism-window-invalid')
            return _finish_room_basic(
                state, gain, resolve_threshold=True, prior_owned=prior_owned,
                collection=collection, finish_intent=finish_intent, out_delta=out_delta)
        if _is_run_decisions(finish_intent):
            finish_intent = None
        elif finish_intent is not None:
            raise ValueError('rogue-room-finish-intent-invalid')
        if _is_run_decisions(mechanism_choices):
            if collection is None or not _collection_valid(collection):
                raise ValueError('rogue-mechanism-window-invalid')
            nodes = state.get('nodes')
            selected = ([n for n in nodes if isinstance(n, dict) and n.get('node_id') == state.get('node_id')]
                        if isinstance(nodes, list) else [])
            if (not _basic_state_valid(state) or state.get('pending') is not None or
                    state.get('battle_attempt') is not None or state.get('battle_victory') is not None or
                    not _uint(state.get('next_pending_revision'), 2**64 - 2) or
                    attrs[1] + effective >= 2 * attrs[20] or
                    len(selected) != 1 or selected[0].get('state') != 1):
                raise ValueError('rogue-mechanism-window-invalid')
            mechanism_choices = mechanism_choices.mechanism_choices(state)
        if out_delta is not None:
            out_delta.update(adds=[], item_rows=[], operate_rows=[], mutated_heroes=False)
        return prepare_threshold_mechanism(state, gain, mechanism_choices, collection)
    if _is_run_decisions(mechanism_choices):
        mechanism_choices = None
    elif mechanism_choices is not None:
        raise ValueError('rogue-mechanism-window-invalid')
    return _finish_room_basic(state, gain, resolve_threshold=False, prior_owned=prior_owned,
                              collection=collection, finish_intent=finish_intent, out_delta=out_delta)


def claim_threshold_mechanism(state, revision, item_id, collection, *, finish_intent=None):
    """Apply one explicitly documented local mechanism acquisition."""
    pending = authorize_pending_action(state, 'mechanism', revision, [item_id])
    payload = pending['payload']
    if (pending['queue'] or set(payload) != {'candidates', 'new_flags', 'step_gain'} or
            item_id not in _MECHANISM_IDS or item_id in state.get('other_items', []) or not _basic_state_valid(state) or
            not _collection_valid(collection) or not _uint(state.get('next_mechanism'), 2**64 - 2) or
            not isinstance(state.get('attrs'), dict)):
        raise ValueError('rogue-mechanism-unsupported')
    contributions = {1200001: {'25': 1}, 1200002: {'27': 1},
                     1200003: {'15': 20, '16': 20, '17': 20}, 1200004: {}}[item_id]
    if any(type(state['attrs'].get(int(key), 0)) is not int or not 0 <= state['attrs'].get(int(key), 0) <= 2**32 - 1 - amount
           for key, amount in contributions.items()):
        raise ValueError('rogue-mechanism-state-invalid')
    candidate = deepcopy(state)
    candidate['pending'] = None
    finish_delta = {}
    candidate = _finish_room_basic(
        candidate, payload['step_gain'], resolve_threshold=True,
        collection=collection, finish_intent=finish_intent, out_delta=finish_delta)
    candidate['other_items'].append(item_id)
    missing = [key for key in contributions if int(key) not in candidate['attrs']]
    candidate['mechanisms'][str(item_id)] = {'acquisition': candidate['next_mechanism'],
        'remaining': 2 if item_id == 1200003 else 1, 'contribution': dict(contributions), 'missing': missing}
    candidate['next_mechanism'] += 1
    for key, amount in contributions.items():
        ident = int(key)
        candidate['attrs'][ident] = candidate['attrs'].get(ident, 0) + amount
    snapshot = initialization_notifications({'active': candidate})
    item_rows = [{'opt': 1, 'treasure_list': [], 'other_list': [item_id]}] + finish_delta['item_rows']
    operate_rows = [{'operate': 1, 'id': item_id, 'is_new': int(item_id not in collection), 'rare': 1,
                     'source_rare': 0, 'source_type': 1, 'source_item_id': 0}] + finish_delta['operate_rows']
    frames = [(88201, {'result': 0, 'window_opt': True}),
              (88021, {'item_list': item_rows}),
              (88205, {'update_list': operate_rows}),
              snapshot[1], snapshot[0], (88003, _wire_map_update(candidate))]
    eff_delta = effect_list_delta(state.get('effects', []), candidate.get('effects', []))
    if eff_delta:
        frames.append((88017, {'effect_list': eff_delta}))
    if finish_delta['mutated_heroes']:
        frames.append(snapshot[2])
    if candidate['floor_state'] == 1:
        frames.append((88221, {'sign': 1}))
    effect = {'collection_add': item_id if item_id not in collection else None, 'requires_outside_frame': True}
    extra_adds = [i for i in finish_delta['adds'] if i != item_id]
    if extra_adds:
        effect['collection_adds'] = extra_adds
    return candidate, effect, frames


def _consume_victory_mechanism(candidate):
    """Consume only after the caller has fixed this victory's reward choices."""
    active = candidate['mechanisms'].get('1200003')
    if active is None:
        return
    active['remaining'] -= 1
    if active['remaining']:
        return
    _expire_mechanism(candidate, 1200003)


def _expire_mechanism(candidate, ident):
    active = candidate['mechanisms'].get(str(ident))
    if not isinstance(active, dict):
        raise ValueError('rogue-mechanism-state-invalid')
    for field, amount in active['contribution'].items():
        key = int(field)
        if type(candidate['attrs'].get(key)) is not int or candidate['attrs'][key] < amount:
            raise ValueError('rogue-mechanism-state-invalid')
        candidate['attrs'][key] -= amount
        if field in active['missing'] and candidate['attrs'][key] == 0:
            del candidate['attrs'][key]
    candidate['other_items'].remove(ident)
    del candidate['mechanisms'][str(ident)]


def battle_treasure_weights(state):
    """Return current fixed draw weights; sampling belongs to new intent construction."""
    if not _basic_state_valid(state) or not isinstance(state.get('attrs'), dict):
        raise ValueError('rogue-mechanism-state-invalid')
    weights = [state['attrs'].get(key) for key in (14, 15, 16, 17)]
    if any(type(value) is not int or value <= 0 or value > 2**32 - 1 for value in weights):
        raise ValueError('rogue-mechanism-state-invalid')
    return weights


def initialization_notifications(metadata):
    """Render a complete currently supported active snapshot, or fail closed.

    Legacy/ambiguous active states and unimplemented pending views cannot be
    borrowed from a captured packet. Empty repeated lists remain valid bodies.
    """
    if not isinstance(metadata, dict) or 'active' not in metadata:
        raise ValueError('rogue-login-state-ambiguous')
    state = metadata['active']
    if state is None:
        return []
    required = {'save_id', 'run_id', 'phase', 'template_id', 'floor', 'floor_state',
                'hidden', 'node_id', 'nodes', 'pending', 'tactic_camp', 'tactic_energy',
                'heroes', 'attrs', 'treasures', 'other_items', 'effects', 'map_id',
                'next_attempt', 'battle_attempt', 'battle_victory', 'next_pending_revision',
                'unlocked_tech', 'mechanisms', 'next_mechanism', 'started_at', 'final_battle'}
    if not isinstance(state, dict) or not required <= set(state):
        raise ValueError('rogue-login-state-unsupported')
    if not _basic_state_valid(state):
        raise ValueError('rogue-login-state-unsupported')
    if (state['phase'] not in ('active', 'ending_plot', 'ready_settle') or state['template_id'] != 100001 or state.get('battle_attempt') is not None or state.get('battle_victory') is not None or
            type(state['hidden']) is not bool or not isinstance(state['nodes'], list) or
            not isinstance(state['attrs'], dict) or not isinstance(state['heroes'], list) or
            not isinstance(state['treasures'], list) or not isinstance(state['other_items'], list) or
            not isinstance(state['effects'], list)):
        raise ValueError('rogue-login-state-unsupported')
    body = dict(floor_num=state['floor'], floor_state=state['floor_state'], select_node_id=state['node_id'],
                map_info=_wire_main_map(state), treasure_list=deepcopy(state['treasures']),
                other_item_list=deepcopy(state['other_items']), effect_list=deepcopy(state['effects']),
                other_info={'event_type': 0, 'param_list': [], 'drop_type': 0},
                shop_info={'event_type': 0, 'param_list': [], 'drop_type': 0},
                template_id=100001, plot_id=0)
    if 'run_config' in state:
        body['affix_list'] = list(state['run_config']['optional_affix_ids'])
    packets = [(88001, body),
                    (88013, {'attr_list': _wire_attr_list(state['attrs'])}),
                    (88019, {'hero_list': deepcopy(state['heroes'])}),
                    (88211, {'id': state['tactic_camp'], 'value': state['tactic_energy']})]
    if state.get('other_nodes'):
        packets.insert(1, (88003, _wire_map_update(state)))
    if state['phase'] in ('ending_plot', 'ready_settle'):
        if not _story_ending_state_valid(state):
            raise ValueError('rogue-login-state-unsupported')
        packets.append((88217, {'id': state['ending_id'], 'state': int(state['phase'] == 'ready_settle')}))
    if state['pending'] is not None:
        pending = validate_pending(state)
        event = pending['payload']
        drop_cnt = max(1, state['attrs'].get(10, 3))
        if (pending['kind'] == 'reward' and isinstance(event, dict) and 'source' in event and
                _configured_queue_valid(pending['queue'], state, pending) and
                _configured_reward_head_valid(event, state, pending['queue'])):
            if event['reward_type'] == 'treasure':
                params = [{'index': index, 'param': item, 'buy_times': 0,
                           'rare': _treasure_rarity(item),
                           'is_new': event['new_flags'][index - 1]}
                          for index, item in enumerate(event['candidates'], 1)]
                body['other_info'] = {'event_type': 1, 'param_list': params, 'drop_type': event['drop_type']}
            else:
                params = [{'index': index, 'param': item, 'buy_times': 0,
                           'rare': ITEMS[str(item)]['sub_type'] or 1,
                           'is_new': event['new_flags'][index - 1]}
                          for index, item in enumerate(event['candidates'], 1)]
                body['other_info'] = {'event_type': 2, 'param_list': params, 'drop_type': event['drop_type']}
            packets.append((88015, {'other_info': deepcopy(body['other_info'])}))
        elif (pending['kind'] == 'reward' and len(pending['queue']) <= 1 and
                all((entry['kind'] == 'reward' and _relic_payload_valid(entry['payload'])) or
                    (entry['kind'] == 'event' and _event_queue_entry_valid(entry))
                    for entry in pending['queue']) and
                set(event) == {'candidates', 'new_flags', 'reward_type', 'step_gain', 'drop_type'} and
                event['reward_type'] == 'treasure' and isinstance(event['candidates'], list) and
                type(event['drop_type']) is int and
                event['drop_type'] == (2 if any(e['kind'] == 'reward' for e in pending['queue']) else 1) and
                len(event['candidates']) == drop_cnt and
                all(type(item) is int and ITEMS.get(str(item), {}).get('type') == 4 for item in event['candidates']) and
                len(set(event['candidates'])) == drop_cnt and
                isinstance(event['new_flags'], list) and len(event['new_flags']) == drop_cnt and
                all(type(flag) is int and flag in (0, 1) for flag in event['new_flags']) and
                type(event['step_gain']) is int and 10 <= event['step_gain'] <= 15):
            params = [{'index': index, 'param': item, 'buy_times': 0,
                       'rare': _treasure_rarity(item),
                       'is_new': event['new_flags'][index - 1]}
                      for index, item in enumerate(event['candidates'], 1)]
            body['other_info'] = {'event_type': 1, 'param_list': params, 'drop_type': event['drop_type']}
            packets.append((88015, {'other_info': deepcopy(body['other_info'])}))
        elif pending['kind'] == 'reward' and not pending['queue'] and _relic_payload_valid(event):
            params = [{'index': index, 'param': item, 'buy_times': 0,
                       'rare': ITEMS[str(item)]['sub_type'] or 1,
                       'is_new': event['new_flags'][index - 1]}
                      for index, item in enumerate(event['candidates'], 1)]
            body['other_info'] = {'event_type': 2, 'param_list': params, 'drop_type': 1}
            packets.append((88015, {'other_info': deepcopy(body['other_info'])}))
        elif (pending['kind'] == 'shop' and not pending['queue'] and
              _shop_payload_valid(event, allow_restock=state['attrs'].get(24, 0) > 0, state=state)):
            params = [{'index': row['index'], 'param': row['id'],
                       'buy_times': int(not row['sold']),
                       'rare': row['rare'], 'discount': row['discount'], 'is_new': row['is_new']}
                      for row in event['offers'] if row['id'] > 0]
            shop_info = {'event_type': 7, 'param_list': params, 'drop_type': 0}
            if event['refresh_allowed']:
                shop_info['shop_refresh_times'] = event['refresh_times']
            body['shop_info'] = shop_info
            packets.append((88027, {'shop_info': deepcopy(body['shop_info'])}))
        elif (pending['kind'] == 'recruit' and
              (not pending['queue'] or _extra_event_queue_valid(pending['queue'])) and
              set(event) == {'candidates', 'new_flags', 'max_pick', 'step_gain'} and
              isinstance(event['candidates'], list) and 1 <= len(event['candidates']) <= 1024 and
              all(_uint(item, 2**32 - 1) for item in event['candidates']) and
              len(set(event['candidates'])) == len(event['candidates']) and
              isinstance(event['new_flags'], list) and len(event['new_flags']) == len(event['candidates']) and
              all(type(flag) is int and flag in (0, 1) for flag in event['new_flags']) and
              type(event['max_pick']) is int and 1 <= event['max_pick'] <= 3 and
              type(event['step_gain']) is int and 10 <= event['step_gain'] <= 15):
            params = [{'index': index, 'param': item, 'buy_times': 0, 'rare': 1,
                       'is_new': event['new_flags'][index - 1]}
                      for index, item in enumerate(event['candidates'], 1)]
            body['other_info'] = {'event_type': 3, 'param_list': params, 'drop_type': 1}
            packets.append((88015, {'other_info': deepcopy(body['other_info'])}))
        elif pending['kind'] == 'mechanism':
            available = [item for item in sorted(_MECHANISM_IDS) if item not in state['other_items']]
            candidate_count = min(3, len(available))
            if (not pending['queue'] and candidate_count > 0 and
                    set(event) == {'candidates', 'new_flags', 'step_gain'} and
                    isinstance(event['candidates'], list) and len(event['candidates']) == candidate_count and
                    all(type(item) is int and item in available for item in event['candidates']) and
                    len(set(event['candidates'])) == candidate_count and isinstance(event['new_flags'], list) and
                    len(event['new_flags']) == candidate_count and
                    all(type(flag) is int and flag in (0, 1) for flag in event['new_flags']) and
                    type(event['step_gain']) is int and 10 <= event['step_gain'] <= 15):
                params = [{'index': index, 'param': item, 'buy_times': 0, 'rare': 1,
                           'is_new': event['new_flags'][index - 1]}
                          for index, item in enumerate(event['candidates'], 1)]
                body['other_info'] = {'event_type': 11, 'param_list': params, 'drop_type': 2}
                packets.append((88015, {'other_info': deepcopy(body['other_info'])}))
            else:
                raise ValueError('rogue-login-state-unsupported')
        elif pending['kind'] == 'discard':
            body['other_info'] = discard_window_provider(state, pending)
            packets.append((88015, {'other_info': deepcopy(body['other_info'])}))
        elif pending['kind'] == 'event' and _extra_event_queue_valid(pending['queue']) and _event_payload_valid(event):
            packets.append((88023, ev.build_event_sc88023(event['event_id'], event['options'])))
        elif pending['kind'] == 'battle' and _extra_event_queue_valid(pending['queue']) and _event_battle_payload_valid(event):
            pass
        else:
            raise ValueError('rogue-login-state-unsupported')
    return packets


def start_notifications(metadata, *, tutorial_skip=False):
    """Build the supported start response; skip is an explicit local policy."""
    if type(tutorial_skip) is not bool:
        raise ValueError('rogue-start-invalid')
    state = metadata.get('active') if isinstance(metadata, dict) else None
    if not isinstance(state, dict) or state.get('floor') != 1 or state.get('node_id') != 0 or state.get('pending') is not None:
        raise ValueError('rogue-start-invalid')
    snapshot = initialization_notifications(metadata)
    frames = [(88101, {'result': 0}), snapshot[0], snapshot[1], snapshot[2]]
    if tutorial_skip:
        frames.append((88029, {'template_id': 100001, 'finish_guide': 1}))
    frames.extend([(88023, {'event_id': 0, 'opt_list': [], 'trigger_type': 0}),
                   (88015, {'other_info': {'event_type': 0, 'param_list': [], 'drop_type': 0}}),
                   (88027, {'shop_info': {'event_type': 0, 'param_list': [], 'drop_type': 0}})])
    return frames


def validate_pending(state):
    """Validate a bounded, fully owned pending head without consuming it."""
    pending = state.get('pending') if isinstance(state, dict) else None
    if not isinstance(pending, dict) or set(pending) != {
            'run_id', 'floor', 'hidden', 'map_id', 'node_id', 'kind',
            'revision', 'payload', 'queue'}:
        raise ValueError('rogue-pending-invalid')
    if (not _uint(pending['run_id'], 2**64 - 1) or not _uint(pending['floor'], 2**32 - 1) or
            type(pending['hidden']) is not bool or not _uint(pending['map_id'], 2**32 - 1) or
            not _uint(pending['node_id'], 2**32 - 1) or not _uint(pending['revision'], 2**64 - 1) or
            type(pending['kind']) is not str or pending['kind'] not in _PENDING_KINDS or
            not isinstance(pending['payload'], dict) or
            not isinstance(pending['queue'], list) or len(pending['queue']) > 128):
        raise ValueError('rogue-pending-invalid')
    for key in ('run_id', 'floor', 'hidden', 'map_id', 'node_id'):
        if key not in state or type(state[key]) is not type(pending[key]) or state[key] != pending[key]:
            raise ValueError('rogue-pending-owner-mismatch')
    for entry in pending['queue']:
        if (not isinstance(entry, dict) or set(entry) != {'kind', 'payload'} or
                type(entry['kind']) is not str or not isinstance(entry['payload'], dict)):
            raise ValueError('rogue-pending-queue-invalid')
        if entry['kind'] == 'deferred_reward':
            if pending['kind'] != 'reward' or not _deferred_reward_entry_valid(entry, state, pending):
                raise ValueError('rogue-pending-queue-invalid')
        elif entry['kind'] not in _PENDING_KINDS:
            raise ValueError('rogue-pending-queue-invalid')
    if any(isinstance(e, dict) and e.get('kind') == 'deferred_reward' for e in pending['queue']):
        if pending['kind'] != 'reward' or not _configured_queue_valid(pending['queue'], state, pending):
            raise ValueError('rogue-pending-queue-invalid')
    try:
        encoded = json.dumps(pending, ensure_ascii=True, allow_nan=False, separators=(',', ':')).encode('ascii')
    except (TypeError, ValueError, RecursionError) as exc:
        raise ValueError('rogue-pending-payload-invalid') from exc
    if len(encoded) > 65536:
        raise ValueError('rogue-pending-payload-too-large')
    return deepcopy(pending)


def check_pending_action(state, kind, revision):
    """Require the expected persisted head; this does not authorize its payload.

    Each command's typed rule must separately validate its arguments, cost and
    outcome. Revisions bind server facts, not an absent client request nonce.
    """
    pending = validate_pending(state)
    if kind != pending['kind'] or type(revision) is not int or revision != pending['revision']:
        raise ValueError('rogue-pending-head-mismatch')
    return pending


def authorize_pending_action(state, action, revision, value, *, allow_empty_recruit=False):
    """Guard a command against the current head; never apply costs or rewards.

    Payloads passed here must themselves have been constructed and validated by
    the corresponding fixed event/shop/recruit rule. The function only narrows
    authorization and must not be used as the effect or queue consumer.
    """
    kind_by_action = {'event_option': 'event', 'shop_buy': 'shop', 'shop_leave': 'shop',
                      'shop_refresh': 'shop', 'recruit': 'recruit', 'reward': 'reward', 'mechanism': 'mechanism'}
    if (type(action) is not str or action not in kind_by_action or
            type(allow_empty_recruit) is not bool or
            (allow_empty_recruit and action != 'recruit')):
        raise ValueError('rogue-pending-action-invalid')
    pending = check_pending_action(state, kind_by_action[action], revision)
    payload = pending['payload']
    if action == 'event_option':
        options = payload.get('options')
        if not isinstance(options, list) or any(not _positive(i) for i in options) or len(set(options)) != len(options):
            raise ValueError('rogue-pending-payload-invalid')
        if (type(value) is not int or (value == 0 and options) or
                (value == 0 and any(entry['kind'] != 'event' for entry in pending['queue'])) or
                (value != 0 and value not in options)):
            raise ValueError('rogue-pending-action-invalid')
    elif action == 'shop_leave':
        if type(value) is not int or value != 0:
            raise ValueError('rogue-pending-action-invalid')
    elif action == 'shop_buy':
        offers = payload.get('offers')
        if (not isinstance(offers, list) or type(value) is not int or value <= 0 or
                not any(isinstance(offer, dict) and type(offer.get('index')) is int and
                        offer['index'] == value and offer.get('sold') is False for offer in offers)):
            raise ValueError('rogue-pending-action-invalid')
    elif action == 'shop_refresh':
        if (value is not None or payload.get('refresh_allowed') is not True or
                not _uint(payload.get('refresh_cost'), 2**32 - 1) or
                type(payload.get('balance')) is not int or payload['balance'] < payload['refresh_cost']):
            raise ValueError('rogue-pending-action-invalid')
    elif action in ('recruit', 'reward', 'mechanism'):
        if action == 'reward' and isinstance(payload, dict) and 'source' in payload:
            if not _configured_reward_head_valid(payload, state, pending['queue']):
                raise ValueError('rogue-pending-payload-invalid')
        allowed = payload.get('candidates')
        if (not isinstance(allowed, list) or any(not _positive(i) for i in allowed) or
                len(set(allowed)) != len(allowed) or not isinstance(value, list) or
                (not value and not (action == 'recruit' and allow_empty_recruit)) or
                any(not _positive(i) for i in value) or len(set(value)) != len(value) or
                any(i not in allowed for i in value) or (action in ('reward', 'mechanism') and len(value) != 1) or
                (action == 'recruit' and len(value) > 3)):
            raise ValueError('rogue-pending-action-invalid')
    return pending


def _context(state):
    if not isinstance(state, dict) or state.get('phase') != 'active':
        raise ValueError('rogue-battle-inactive')
    if (not _save_id(state.get('save_id')) or not _uint(state.get('run_id'), 2**64 - 1) or
            any(not _uint(state.get(key), 2**32 - 1) for key in ('floor', 'map_id', 'node_id'))):
        raise ValueError('rogue-battle-context-invalid')
    if type(state.get('hidden')) is not bool:
        raise ValueError('rogue-battle-context-invalid')
    camp = state.get('tactic_camp')
    if type(camp) is not int or not 0 <= camp <= 6:
        raise ValueError('rogue-battle-context-invalid')
    nodes = state.get('nodes')
    if not isinstance(nodes, list) or len(nodes) > 1024:
        raise ValueError('rogue-battle-nodes-invalid')
    matches = [n for n in nodes if isinstance(n, dict) and n.get('node_id') == state['node_id']]
    if len(matches) != 1:
        raise ValueError('rogue-battle-node-invalid')
    node = matches[0]
    if type(node.get('node_type')) is not int or type(node.get('state')) is not int or type(node.get('param')) is not int:
        raise ValueError('rogue-battle-node-invalid')
    rt = state.get('effect_runtime') if isinstance(state.get('effect_runtime'), dict) else {}
    sil_raw = rt.get('silenced_nodes')
    if sil_raw is not None and not isinstance(sil_raw, dict):
        raise ValueError('rogue-battle-node-invalid')
    sil_map = sil_raw or {}
    pending = state.get('pending')
    if (isinstance(pending, dict) and pending.get('kind') == 'battle' and
            not sil_map and _event_battle_payload_valid(pending.get('payload')) and
            node['state'] == 1 and node['node_type'] in (6, 7, 8, 9) and
            node['param'] == pending['payload']['stage'] == ev.DEFAULT_EVENT_BATTLE_STAGE):
        return node
    if node['state'] != 0:
        raise ValueError('rogue-battle-node-invalid')
    if sil_map:
        if len(sil_map) != 1 or str(node['node_id']) not in sil_map:
            raise ValueError('rogue-battle-node-invalid')
        if not _silenced_override_node_valid(state, node, node['node_id'], sil_map[str(node['node_id'])]):
            raise ValueError('rogue-battle-node-invalid')
    elif (node['node_type'], node['param']) not in BATTLE_STAGE_TYPES:
        raise ValueError('rogue-battle-node-invalid')
    return node


def _selected_battle_team(state, team):
    """Bind an explicit 1..3-member selection to its existing run roster."""
    from .h09_rogueteam_trial_rules import TRIAL_STANDARD_TO_HERO
    roster = state.get('heroes')
    if (type(roster) is not list or type(team) is not list or not 1 <= len(team) <= 3):
        raise ValueError('rogue-battle-team-invalid')
    rows = {}
    for row in roster:
        if (type(row) is not dict or set(row) != {'hero_id', 'temp_id', 'hp_ratio'}
                or not _uint(row['hero_id'], 2**32 - 1) or row['hero_id'] == 0
                or type(row['temp_id']) is not int or not 0 <= row['temp_id'] <= 2**32 - 1
                or type(row['hp_ratio']) is not int or not 0 <= row['hp_ratio'] <= 10000
                or row['hero_id'] in rows
                or row['temp_id'] and TRIAL_STANDARD_TO_HERO.get(row['temp_id']) != row['hero_id']):
            raise ValueError('rogue-battle-team-invalid')
        rows[row['hero_id']] = row
    seen = set()
    for ref in team:
        if (type(ref) is not dict or set(ref) != {'hero_id', 'temp_id'}
                or not _uint(ref['hero_id'], 2**32 - 1)
                or type(ref['temp_id']) is not int or not 0 <= ref['temp_id'] <= 2**32 - 1
                or ref['hero_id'] in seen or ref['hero_id'] not in rows
                or ref['temp_id'] != rows[ref['hero_id']]['temp_id']
                or rows[ref['hero_id']]['hp_ratio'] == 0):
            raise ValueError('rogue-battle-team-invalid')
        seen.add(ref['hero_id'])
    return seen


def prepare_battle(state, *, battle_type, destination, battle_times, bid, attempt, team=None):
    """Return detached candidate and attempt identity; do not draw randomness.

    ``attempt`` and ``bid`` are supplied by the validated outer battle session.
    Explicit ``team`` binds selected roster identities, never the whole bench.
    The outer bridge separately verifies their actual ownership/trial refs.
    Type 0 is intentionally unavailable until a caller-specific proof is wired.
    """
    node = _context(state)
    if not _basic_state_valid(state):
        raise ValueError('rogue-battle-active-effects-unsupported')
    if ('run_config' in state and state['attrs'].get(28, 0) > 0 and
            node['node_type'] in (1, 2)):
        raise ValueError('rogue-node-exempt-required')
    if battle_type != 78 or type(battle_type) is not int or battle_times != 1 or type(battle_times) is not int:
        raise ValueError('rogue-battle-request-invalid')
    if (type(destination) is not int or destination != state['node_id'] or
            not _uint(bid, 2**52 - 1) or not _uint(attempt, 2**64 - 1)):
        raise ValueError('rogue-battle-request-invalid')
    if not _uint(state.get('next_attempt'), 2**64 - 1) or attempt != state['next_attempt'] or attempt == 2**64 - 1:
        raise ValueError('rogue-battle-attempt-invalid')
    if state.get('battle_attempt') is not None or state.get('battle_victory') is not None:
        raise ValueError('rogue-battle-attempt-pending')
    pending_revision = 0
    if state.get('pending') is not None:
        pending = validate_pending(state)
        if pending['kind'] != 'battle':
            raise ValueError('rogue-battle-pending-mismatch')
        pending_revision = pending['revision']
    identity = {key: state[key] for key in ('save_id', 'run_id', 'floor', 'hidden', 'map_id', 'node_id', 'tactic_camp')}
    identity.update(stage=node['param'], bid=bid, attempt=attempt,
                    pending_revision=pending_revision, policy=POLICY_VERSION)
    if team is not None:
        _selected_battle_team(state, team)
        identity['team'] = deepcopy(team)
    candidate = deepcopy(state)
    candidate['next_attempt'] = attempt + 1
    candidate['battle_attempt'] = deepcopy(identity)
    return candidate, identity


def report_records(report):
    """Validate parallel record arrays, preserving an explicit zero energy."""
    if not isinstance(report, dict):
        raise ValueError('rogue-battle-report-invalid')
    ids, values = report.get('record_data_ids', []), report.get('record_data_numbers', [])
    if not isinstance(ids, list) or not isinstance(values, list) or len(ids) != len(values) or len(ids) > 4096:
        raise ValueError('rogue-battle-report-invalid')
    selected = {}
    for key, value in zip(ids, values):
        if type(key) is not int:
            raise ValueError('rogue-battle-report-invalid')
        if key in (80, 88):
            if key in selected or type(value) is not int or not 0 <= value <= MAX_VALUE:
                raise ValueError('rogue-battle-report-invalid')
            selected[key] = value
    return selected


def _apply_report_characters(state, candidate, report, *, selected_team=None):
    """Apply exact team HP report from ModeReport.characters; return True iff present."""
    if report is None or 'characters' not in report or report['characters'] is None:
        return False
    chars = report['characters']
    heroes = state.get('heroes')
    expected_ids = (_selected_battle_team(state, selected_team) if selected_team is not None
                    else {h['hero_id'] for h in heroes}) if isinstance(heroes, list) else set()
    if not isinstance(chars, list) or not isinstance(heroes, list) or not heroes or len(chars) != len(expected_ids):
        raise ValueError('rogue-battle-report-invalid')
    by_id = {}
    for row in chars:
        if (not isinstance(row, dict) or set(row) != {'hero_id', 'hp', 'max_hp'} or
                not _uint(row['hero_id'], 2**32 - 1) or row['hero_id'] not in expected_ids or
                row['hero_id'] in by_id or not _uint(row['max_hp'], MAX_VALUE) or
                type(row['hp']) is not int or not 0 <= row['hp'] <= row['max_hp']):
            raise ValueError('rogue-battle-report-invalid')
        ratio = 0 if row['hp'] == 0 else max(1, min(10000, (row['hp'] * 10000) // row['max_hp']))
        by_id[row['hero_id']] = ratio
    if set(by_id) != expected_ids:
        raise ValueError('rogue-battle-report-invalid')
    for hero in candidate['heroes']:
        if hero['hero_id'] in by_id:
            hero['hp_ratio'] = by_id[hero['hero_id']]
    return True


def _apply_permille_heal_living(candidate, *, error_code):
    """Apply positive attrs[18] permille heal to living heroes without inventing combat damage."""
    heal_permille = candidate['attrs'].get(18, 0)
    if type(heal_permille) is not int:
        raise ValueError(error_code)
    if heal_permille < 0:
        if 'run_config' in candidate or has_active_relic(candidate, 1320004):
            return [], False
        raise ValueError(error_code)
    if heal_permille == 0:
        return [], False
    delta_cap = heal_permille * 10
    healed_ratios = []
    mutated = False
    for hero in candidate['heroes']:
        hp = hero.get('hp_ratio', 0)
        if 0 < hp < 10000:
            gain = min(10000 - hp, delta_cap)
            hero['hp_ratio'] = hp + gain
            healed_ratios.append(gain)
            mutated = True
    return healed_ratios, mutated


def _apply_post_battle_heal(candidate, victory):
    """Heal alive heroes only when provable post-battle HP report exists."""
    if not victory.get('has_hp_report'):
        return [], False
    return _apply_permille_heal_living(candidate, error_code='rogue-battle-reward-invalid')


def _battle_gold_amount(state, node_type):
    attrs = state['attrs']
    expected_19 = 1300 if has_active_relic(state, 1310001) else 1000
    expected_31 = 500 if has_active_relic(state, 1310045) else 0
    expected_26 = 1 if has_active_relic(state, 1310022) else 0
    expected_32 = 400 if has_active_relic(state, 1310056) else 0
    if (type(attrs.get(19)) is not int or attrs[19] != expected_19 or
            type(attrs.get(31, 0)) is not int or attrs.get(31, 0) != expected_31 or
            type(attrs.get(26, 0)) is not int or attrs.get(26, 0) != expected_26 or
            type(attrs.get(32, 0)) is not int or attrs.get(32, 0) != expected_32):
        raise ValueError('rogue-battle-reward-invalid')
    if expected_26 != 0:
        return 0
    base = {1: 40, 2: 80, 3: 150, 11: 40}[node_type]
    return (base * expected_19 * (1000 + expected_31)) // 1000000


def apply_battle_result(state, identity, result, report):
    """Return candidate, evidence and required tactic/team notifications.

    Victory is a fact only: the separate node engine must validate it and
    construct its complete pending rewards before any state is committed.
    A missing HP report preserves hero HPs and does not infer damage or healing.
    """
    node = _context(state)
    base_fields = set(_IDENTITY_FIELDS) | {'policy'}
    if not isinstance(identity, dict) or set(identity) not in (base_fields, base_fields | {'team'}):
        raise ValueError('rogue-battle-identity-invalid')
    if (type(identity['hidden']) is not bool or not _save_id(identity['save_id']) or
            not _uint(identity['run_id'], 2**64 - 1) or not _uint(identity['attempt'], 2**64 - 1) or
            not _uint(identity['bid'], 2**52 - 1) or type(identity['pending_revision']) is not int or
            not 0 <= identity['pending_revision'] <= 2**64 - 1 or
            any(not _uint(identity[key], 2**32 - 1) for key in ('floor', 'map_id', 'node_id', 'stage')) or
            type(identity['tactic_camp']) is not int or not 0 <= identity['tactic_camp'] <= 6):
        raise ValueError('rogue-battle-identity-invalid')
    if identity != state.get('battle_attempt') or identity.get('policy') != POLICY_VERSION:
        raise ValueError('rogue-battle-attempt-mismatch')
    if 'team' in identity:
        _selected_battle_team(state, identity['team'])
    current = {key: state[key] for key in ('save_id', 'run_id', 'floor', 'hidden', 'map_id', 'node_id', 'tactic_camp')}
    current['stage'] = node['param']
    if state.get('pending') is None:
        current['pending_revision'] = 0
    else:
        pending = validate_pending(state)
        if pending['kind'] != 'battle':
            raise ValueError('rogue-battle-pending-mismatch')
        current['pending_revision'] = pending['revision']
    if any(identity.get(key) != value for key, value in current.items()):
        raise ValueError('rogue-battle-context-changed')
    if type(result) is not int or result not in (1, 2, 3):
        raise ValueError('rogue-battle-result-invalid')
    resurrect = 0 if report is None else report.get('resurrect_times', 0) if isinstance(report, dict) else None
    if type(resurrect) is not int or resurrect < 0:
        raise ValueError('rogue-battle-resurrection-unsupported')
    if resurrect > 0:
        attrs = state.get('attrs')
        if not isinstance(attrs, dict) or type(attrs.get(4)) is not int or attrs[4] < resurrect:
            raise ValueError('rogue-battle-resurrection-unsupported')
    if 'run_config' in state and (type(state.get('battle_passed_count')) is not int or state['battle_passed_count'] < 0):
        raise ValueError('rogue-battle-context-invalid')
    selected = report_records({} if report is None else report)
    candidate = deepcopy(state)
    candidate['battle_attempt'] = None
    notifications = []
    if resurrect > 0:
        candidate['attrs'][4] -= resurrect
        notifications.append((88013, {'attr_list': _wire_attr_list(candidate['attrs'])}))
    has_hp_report = _apply_report_characters(state, candidate, report, selected_team=identity.get('team'))
    if has_hp_report and candidate['heroes'] != state['heroes']:
        notifications.append((88019, {'hero_list': deepcopy(candidate['heroes'])}))
    camp = state['tactic_camp']
    if camp:
        if 80 in selected:
            previous = state.get('tactic_energy')
            if type(previous) is not int or not 0 <= previous <= MAX_VALUE:
                raise ValueError('rogue-battle-energy-invalid')
            candidate['tactic_energy'] = selected[80]
            if previous != selected[80]:
                notifications.append((88211, {'id': camp, 'value': selected[80]}))
        if 88 in selected:
            previous = state.get('single_cast_max', 0)
            if type(previous) is not int or not 0 <= previous <= MAX_VALUE:
                raise ValueError('rogue-battle-maximum-invalid')
            candidate['single_cast_max'] = max(previous, selected[88])
    evidence = {'policy': POLICY_VERSION, 'identity': deepcopy(identity), 'result': result,
                'records': selected, 'victory': result == 1}
    if has_hp_report:
        evidence['has_hp_report'] = True
    if resurrect > 0:
        evidence['resurrect_used'] = resurrect
    if result == 1:
        if 'run_config' in candidate:
            if candidate['battle_passed_count'] >= 2**32 - 1:
                raise ValueError('rogue-battle-reward-invalid')
            candidate['battle_passed_count'] += 1
        candidate['battle_victory'] = deepcopy(evidence)
    return candidate, evidence, notifications


def prepare_battle_treasure_reward(state, choices, step_gain, collection, *, relic_choices=None):
    """Bind normal/elite/boss choices to the verified unconsumed victory.

    This is a detached candidate, not a reward grant. The caller persists its
    selected choices and gain in the same intent after all frames preflight.
    """
    victory = state.get('battle_victory') if isinstance(state, dict) else None
    node = _context(state)
    attrs = state.get('attrs') if isinstance(state, dict) else None
    drop_cnt = max(1, attrs.get(10, 3)) if isinstance(attrs, dict) and type(attrs.get(10, 3)) is int else 0
    if (not isinstance(victory, dict) or victory.get('victory') is not True or victory.get('result') != 1 or
            victory.get('policy') != POLICY_VERSION or node['node_type'] not in (1, 2, 3) or
            state.get('pending') is not None or state.get('battle_attempt') is not None or
            not _basic_state_valid(state) or drop_cnt < 1 or
            not isinstance(choices, list) or len(choices) != drop_cnt or
            any(not _uint(item, 2**32 - 1) for item in choices) or len(set(choices)) != drop_cnt or
            not _collection_valid(collection) or
            type(step_gain) is not int or not 10 <= step_gain <= 15):
        raise ValueError('rogue-battle-reward-unsupported')
    wants_relic = node['node_type'] == 3 or (node['node_type'] == 2 and has_active_relic(state, 1310017))
    queue = []
    if wants_relic:
        unowned_count = len(pool301_candidates(state['other_items']))
        expected_rcnt = min(3, unowned_count)
        if expected_rcnt == 0:
            if relic_choices is not None and relic_choices != []:
                raise ValueError('rogue-battle-reward-choices-invalid')
        else:
            if (not isinstance(relic_choices, list) or len(relic_choices) != expected_rcnt or
                    any(type(item) is not int or item not in POOL301_ID_SET or
                        item in state['other_items'] for item in relic_choices) or
                    len(set(relic_choices)) != expected_rcnt):
                raise ValueError('rogue-battle-reward-choices-invalid')
            queue = [{'kind': 'reward', 'payload': {
                'candidates': list(relic_choices),
                'new_flags': [int(item not in collection) for item in relic_choices],
                'reward_type': 'relic', 'step_gain': step_gain, 'drop_type': 1}}]
    elif relic_choices is not None:
        raise ValueError('rogue-battle-reward-choices-invalid')
    identity = victory.get('identity')
    if not isinstance(identity, dict) or any(identity.get(k) != state.get(k) for k in
            ('save_id', 'run_id', 'floor', 'hidden', 'map_id', 'node_id', 'tactic_camp')) or identity.get('stage') != node['param']:
        raise ValueError('rogue-battle-reward-identity-invalid')
    cfgs = [ITEMS.get(str(item)) for item in choices]
    owned = {item['id'] for item in state['treasures']}
    if (any(not isinstance(cfg, dict) or cfg['type'] != 4 for cfg in cfgs) or
            len({cfg['sub_type'] for cfg in cfgs}) != 1 or any(item in owned for item in choices) or
            (node['node_type'] == 2 and cfgs[0]['sub_type'] < 2) or
            (node['node_type'] == 3 and cfgs[0]['sub_type'] < 3)):
        raise ValueError('rogue-battle-reward-choices-invalid')
    revision = state.get('next_pending_revision')
    if not isinstance(attrs, dict) or type(attrs.get(6)) is not int or not _uint(revision, 2**64 - 2):
        raise ValueError('rogue-battle-reward-invalid')
    gold = _battle_gold_amount(state, node['node_type'])
    if not 0 <= attrs[6] <= 2**32 - 1 - gold:
        raise ValueError('rogue-battle-reward-invalid')
    candidate = deepcopy(state)
    candidate['attrs'][6] += gold
    run_facts.record_gold_gain(candidate, gold)
    _consume_victory_mechanism(candidate)
    _consume_silenced_node_override(candidate, node['node_id'])
    if node['node_type'] == 2 and queue and has_active_relic(candidate, 1310017):
        rt = ensure_runtime(candidate)
        c = rt['counters'].setdefault('13100171', {'moment_time': 0, 'calc_value': 0})
        c['moment_time'] += 1
        c['calc_value'] += 1
    healed_ratios, _ = _apply_post_battle_heal(candidate, victory)
    receipt_key = f"v:{identity['run_id']}:{identity['attempt']}"
    if (candidate.get('effect_runtime') is not None or
            any(has_active_relic(candidate, rid) for rid in (1310015, 1310010, 1310046, 1310017))):
        apply_battle_victory_effects(
            candidate, receipt_key,
            has_hp_report=bool(victory.get('has_hp_report')),
            healed_ratios=healed_ratios)
    selected = next(n for n in candidate['nodes'] if n['node_id'] == state['node_id'])
    selected['state'] = 1
    for other in candidate['nodes']:
        if other['node_id'] != selected['node_id'] and other.get('col') == selected.get('col') and other.get('state') == 0:
            other['state'] = 2
    candidate['battle_victory'] = None
    candidate['next_pending_revision'] += 1
    candidate['pending'] = dict(run_id=state['run_id'], floor=state['floor'], hidden=state['hidden'],
        map_id=state['map_id'], node_id=state['node_id'], kind='reward', revision=revision,
        payload={'candidates': list(choices), 'new_flags': [int(item not in collection) for item in choices],
                 'reward_type': 'treasure', 'step_gain': step_gain, 'drop_type': 2 if queue else 1}, queue=queue)
    validate_pending(candidate)
    return candidate


def battle_reward_notifications(before, candidate):
    """Build the known battle-result frames from a validated reward candidate."""
    if (not isinstance(before, dict) or not isinstance(candidate, dict) or
            not isinstance(before.get('battle_victory'), dict) or candidate.get('battle_victory') is not None):
        raise ValueError('rogue-battle-reward-invalid')
    pending = validate_pending(candidate)
    if pending['kind'] != 'reward' or pending['payload'].get('reward_type') != 'treasure':
        raise ValueError('rogue-battle-reward-invalid')
    if any(candidate.get(key) != before.get(key) for key in ('save_id', 'run_id', 'floor', 'hidden', 'map_id', 'node_id')):
        raise ValueError('rogue-battle-reward-identity-invalid')
    gold = candidate['attrs'][6] - before['attrs'][6]
    if type(gold) is not int or gold < 0:
        raise ValueError('rogue-battle-reward-invalid')
    snapshot = initialization_notifications({'active': candidate})
    frames = [(88033, {'treasure_num': 1, 'relic_num': len(pending['queue']), 'coin_num': gold})]
    if 1200003 in before.get('other_items', []) and 1200003 not in candidate.get('other_items', []):
        frames.extend([(88021, {'item_list': [{'opt': 2, 'treasure_list': [], 'other_list': [1200003]}]}),
                       (88205, {'update_list': [{'operate': 2, 'id': 1200003, 'source_type': 1}]})])
    frames.extend([snapshot[0], snapshot[1], snapshot[2]])
    eff_delta = effect_list_delta(before.get('effects', []), candidate.get('effects', []))
    if eff_delta:
        frames.append((88017, {'effect_list': eff_delta}))
    frames.append(snapshot[-1])
    return frames


def _validate_configured_battle_reward_state(state):
    victory = state.get('battle_victory') if isinstance(state, dict) else None
    node = _context(state)
    if (not isinstance(state, dict) or 'run_config' not in state or
            not isinstance(victory, dict) or victory.get('victory') is not True or
            victory.get('result') != 1 or victory.get('policy') != POLICY_VERSION or
            _is_final_battle_node(node) or node['node_type'] not in (1, 2, 3) or
            state.get('pending') is not None or state.get('battle_attempt') is not None or
            not _basic_state_valid(state)):
        raise ValueError('rogue-battle-reward-unsupported')
    identity = victory.get('identity')
    if (not isinstance(identity, dict) or
            any(identity.get(k) != state.get(k) for k in
                ('save_id', 'run_id', 'floor', 'hidden', 'map_id', 'node_id', 'tactic_camp')) or
            identity.get('stage') != node['param']):
        raise ValueError('rogue-battle-reward-identity-invalid')
    return node, victory, identity


def _configured_program_or_relic_domain(state, *, branch, quality, min_tier, allowed_branches):
    attrs = state.get('attrs')
    drop_cnt = max(1, attrs.get(10, 3)) if isinstance(attrs, dict) and type(attrs.get(10, 3)) is int else 0
    if drop_cnt < 1:
        raise ValueError('rogue-battle-reward-unsupported')
    if type(branch) is not str or branch not in allowed_branches:
        raise ValueError('rogue-battle-drop-branch-invalid')
    if branch == 'relic':
        if quality is not None and (type(quality) is not int or not 1 <= quality <= 4):
            raise ValueError('rogue-battle-drop-branch-invalid')
        pool = configured_relic_candidates(state['other_items'])
        return {
            'reward_type': 'relic',
            'drop_type': 1,
            'source': 'primary',
            'candidates': pool,
            'count': min(3, len(pool)),
        }
    if type(quality) is not int or not min_tier <= quality <= 4:
        raise ValueError('rogue-battle-drop-branch-invalid')
    target_sub = min(3, quality)
    unowned = configured_program_candidates(state['treasures'])
    min_pool = [iid for iid in unowned if ITEMS[str(iid)]['sub_type'] >= min_tier]
    exact = [iid for iid in min_pool if ITEMS[str(iid)]['sub_type'] == target_sub]
    pool = exact if len(exact) >= drop_cnt else min_pool
    return {
        'reward_type': 'program',
        'drop_type': 1,
        'source': 'primary',
        'candidates': pool,
        'count': min(drop_cnt, len(pool)),
    }


def configured_primary_drop_domain(state, *, branch, quality=None):
    """Return the exact eligible candidate pool and draw count for a configured battle win."""
    node, _, _ = _validate_configured_battle_reward_state(state)
    node_type = node['node_type']
    allowed = {1: ('program',), 2: ('program', 'relic'), 3: ('program',)}[node_type]
    min_tier = {1: 1, 2: 2, 3: 3}[node_type]
    return _configured_program_or_relic_domain(
        state, branch=branch, quality=quality, min_tier=min_tier, allowed_branches=allowed)


def _validate_configured_exempt_entry(state, target):
    if not isinstance(state, dict) or 'run_config' not in state or not _basic_state_valid(state):
        raise ValueError('rogue-exempt-unsupported')
    selected = check_node_selection(state, target)
    attrs = state.get('attrs')
    unlocked = state.get('unlocked_tech', ())
    if (10699 not in unlocked or not isinstance(attrs, dict) or
            type(attrs.get(28, 0)) is not int or type(attrs.get(6)) is not int or
            type(attrs.get(10, 3)) is not int or max(1, attrs.get(10, 3)) < 1 or
            type(state.get('battle_passed_count')) is not int or
            not 0 <= state['battle_passed_count'] <= 2**32 - 2):
        raise ValueError('rogue-exempt-unsupported')
    if attrs.get(28, 0) <= 0:
        raise ValueError('rogue-exempt-quota-exhausted')
    if (type(selected.get('node_type')) is not int or selected['node_type'] not in (1, 2) or
            type(selected.get('param')) is not int or
            (selected['node_type'], selected['param']) not in BATTLE_STAGE_TYPES or
            _is_final_battle_node(selected)):
        raise ValueError('rogue-node-not-exempt-eligible')
    if (type(state.get('save_id')) is not str or not _save_id(state['save_id']) or
            not _uint(state.get('run_id'), 2**64 - 1) or state.get('floor') not in (1, 2, 3) or
            type(state.get('hidden')) is not bool or not _uint(state.get('map_id'), 2**32 - 1)):
        raise ValueError('rogue-exempt-invalid')
    return selected


def configured_exemption_drop_domain(state, target, *, branch, quality=None):
    """Return the exact eligible candidate pool and draw count for a configured 10699 exemption."""
    selected = _validate_configured_exempt_entry(state, target)
    min_tier = 1 if selected['node_type'] == 1 else 2
    return _configured_program_or_relic_domain(
        state, branch=branch, quality=quality, min_tier=min_tier, allowed_branches=('program', 'relic'))


def configured_event_battle_drop_domain(state):
    """Return the eligible head drop domain after an accepted configured event-battle victory."""
    if not isinstance(state, dict) or 'run_config' not in state:
        raise ValueError('rogue-event-battle-unsupported')
    node = _context(state)
    pending_in = validate_pending(state) if state.get('pending') is not None else None
    victory = state.get('battle_victory')
    if (pending_in is None or pending_in['kind'] != 'battle' or
            not _event_battle_payload_valid(pending_in['payload']) or
            not isinstance(victory, dict) or victory.get('victory') is not True or
            victory.get('result') != 1 or victory.get('policy') != POLICY_VERSION or
            state.get('battle_attempt') is not None or not _basic_state_valid(state)):
        raise ValueError('rogue-event-battle-unsupported')
    identity = victory.get('identity')
    if (not isinstance(identity, dict) or
            any(identity.get(k) != state.get(k) for k in
                ('save_id', 'run_id', 'floor', 'hidden', 'map_id', 'node_id', 'tactic_camp')) or
            identity.get('stage') != node['param'] or
            identity.get('pending_revision') != pending_in['revision']):
        raise ValueError('rogue-event-battle-identity-invalid')
    attrs = state.get('attrs')
    if not isinstance(attrs, dict) or type(attrs.get(10, 3)) is not int:
        raise ValueError('rogue-event-battle-unsupported')
    unowned = configured_program_candidates(state['treasures'])
    drop_cnt = max(1, attrs.get(10, 3))
    want = min(drop_cnt, len(unowned))
    wants_10399 = (type(attrs.get(29)) is int and attrs.get(29) == 1 and
                   type(state.get('battle_passed_count')) is int and state['battle_passed_count'] <= 2)
    if pending_in['payload']['reward_mode'] == 'program':
        if want == 0:
            return {'required': False, 'reward_type': None, 'drop_type': None, 'source': None,
                    'candidates': [], 'count': 0}
        return {'required': True, 'reward_type': 'program', 'drop_type': 1, 'source': 'event_program',
                'candidates': unowned, 'count': want}
    if wants_10399 and want > 0:
        return {'required': True, 'reward_type': 'program', 'drop_type': 2, 'source': 'tech_10399',
                'candidates': unowned, 'count': want}
    return {'required': False, 'reward_type': None, 'drop_type': None, 'source': None,
            'candidates': [], 'count': 0}


def _apply_configured_victory_passives(state, node, victory, identity, *, grant_gold=False, count_1310017=False):
    gold = 0
    if grant_gold:
        attrs = state.get('attrs')
        if not isinstance(attrs, dict) or type(attrs.get(6)) is not int:
            raise ValueError('rogue-battle-reward-invalid')
        gold = _battle_gold_amount(state, node['node_type'])
        if not 0 <= attrs[6] <= 2**32 - 1 - gold:
            raise ValueError('rogue-battle-reward-invalid')
    candidate = deepcopy(state)
    if grant_gold:
        candidate['attrs'][6] += gold
        run_facts.record_gold_gain(candidate, gold)
    _consume_victory_mechanism(candidate)
    _consume_silenced_node_override(candidate, node['node_id'])
    if count_1310017:
        rt = ensure_runtime(candidate)
        c = rt['counters'].setdefault('13100171', {'moment_time': 0, 'calc_value': 0})
        c['moment_time'] += 1
        c['calc_value'] += 1
    healed_ratios, _ = _apply_post_battle_heal(candidate, victory)
    receipt_key = f"v:{identity['run_id']}:{identity['attempt']}"
    if (candidate.get('effect_runtime') is not None or
            any(has_active_relic(candidate, rid) for rid in (1310015, 1310010, 1310046, 1310017))):
        apply_battle_victory_effects(
            candidate, receipt_key,
            has_hp_report=bool(victory.get('has_hp_report')),
            healed_ratios=healed_ratios)
    _restore_configured_technology_effects(state, candidate)
    candidate['battle_victory'] = None
    return candidate, gold


def _make_deferred_reward_entry(state, reward_type, drop_type, source, source_revision, step_gain):
    return {
        'kind': 'deferred_reward',
        'payload': {
            'reward_type': reward_type,
            'drop_type': drop_type,
            'source': source,
            'save_id': state['save_id'],
            'run_id': state['run_id'],
            'floor': state['floor'],
            'hidden': state['hidden'],
            'map_id': state['map_id'],
            'node_id': state['node_id'],
            'source_revision': source_revision,
            'step_gain': step_gain,
        },
    }


def _validate_choice_list(choices, pool, count):
    pool_set = set(pool)
    if (not isinstance(choices, list) or len(choices) != count or
            any(type(item) is not int or item not in pool_set for item in choices) or
            len(set(choices)) != count):
        raise ValueError('rogue-battle-reward-choices-invalid')


def _configured_reward_window_counts(candidate):
    pending = candidate.get('pending')
    if not isinstance(pending, dict) or pending.get('kind') != 'reward':
        return 0, 0
    payload = pending['payload']
    windows = [payload] + [
        e['payload'] for e in pending.get('queue', ())
        if isinstance(e, dict) and e.get('kind') == 'deferred_reward' and isinstance(e.get('payload'), dict)
    ]
    treasure_num = sum(1 for row in windows if row.get('reward_type') in ('treasure', 'program'))
    relic_num = sum(1 for row in windows if row.get('reward_type') == 'relic')
    return treasure_num, relic_num


def configured_battle_reward_notifications(before, candidate):
    """Build battle-result frames for configured multi-window rewards (accurate 88033/88015)."""
    if (not isinstance(before, dict) or 'run_config' not in before or
            not isinstance(candidate, dict) or 'run_config' not in candidate or
            not isinstance(before.get('battle_victory'), dict) or candidate.get('battle_victory') is not None):
        raise ValueError('rogue-battle-reward-invalid')
    id_keys = ('save_id', 'run_id', 'floor', 'hidden', 'map_id') + (('node_id',) if candidate.get('pending') is not None else ())
    if any(candidate.get(key) != before.get(key) for key in id_keys):
        raise ValueError('rogue-battle-reward-identity-invalid')
    b_attrs = before.get('attrs')
    c_attrs = candidate.get('attrs')
    if (not isinstance(b_attrs, dict) or not isinstance(c_attrs, dict) or
            type(b_attrs.get(6)) is not int or type(c_attrs.get(6)) is not int):
        raise ValueError('rogue-battle-reward-invalid')
    gold = c_attrs[6] - b_attrs[6]
    if gold < 0:
        raise ValueError('rogue-battle-reward-invalid')
    snapshot = initialization_notifications({'active': candidate})
    if candidate.get('pending') is not None:
        pending = validate_pending(candidate)
        if pending['kind'] == 'reward':
            if not _configured_reward_head_valid(pending['payload'], candidate, pending['queue']):
                raise ValueError('rogue-battle-reward-invalid')
            treasure_num, relic_num = _configured_reward_window_counts(candidate)
        elif pending['kind'] == 'mechanism':
            treasure_num, relic_num = 0, 0
        else:
            raise ValueError('rogue-battle-reward-invalid')
    else:
        treasure_num, relic_num = 0, 0
    frames = [(88033, {'treasure_num': treasure_num, 'relic_num': relic_num, 'coin_num': gold})]
    if 1200003 in before.get('other_items', []) and 1200003 not in candidate.get('other_items', []):
        frames.extend([(88021, {'item_list': [{'opt': 2, 'treasure_list': [], 'other_list': [1200003]}]}),
                       (88205, {'update_list': [{'operate': 2, 'id': 1200003, 'source_type': 1}]})])
    frames.extend([
        _snapshot_frame_by_cmd(snapshot, 88001),
        _snapshot_frame_by_cmd(snapshot, 88013),
        _snapshot_frame_by_cmd(snapshot, 88019),
    ])
    eff_delta = effect_list_delta(before.get('effects', []), candidate.get('effects', []))
    if eff_delta:
        frames.append((88017, {'effect_list': eff_delta}))
    if candidate.get('pending') is not None:
        frames.append(snapshot[-1])
    else:
        frames.append((88003, _wire_map_update(candidate)))
        if candidate.get('floor_state') == 1:
            frames.append((88221, {'sign': 1}))
    return frames


def _bind_configured_primary_or_deferred(candidate, state, domain, choices, deferred, revision, step_gain,
                                           collection, *, mechanism_choices, finish_intent,
                                           deferred_head_choices, finish_delta):
    """Attach primary reward head, promote first non-empty deferred head, or finish immediately."""
    if domain['count'] > 0:
        if _is_explicit_arg(deferred_head_choices):
            raise ValueError('rogue-battle-reward-choices-invalid')
        if _is_explicit_arg(mechanism_choices) or _is_explicit_arg(finish_intent):
            raise ValueError('rogue-mechanism-window-invalid')
        candidate['next_pending_revision'] += 1
        candidate['pending'] = dict(
            run_id=candidate['run_id'], floor=candidate['floor'], hidden=candidate['hidden'],
            map_id=candidate['map_id'], node_id=candidate['node_id'], kind='reward', revision=revision,
            payload={
                'candidates': list(choices),
                'new_flags': [int(item not in collection) for item in choices],
                'reward_type': 'treasure' if domain['reward_type'] == 'program' else 'relic',
                'step_gain': step_gain,
                'drop_type': 1,
                'source': 'primary',
            },
            queue=deferred,
        )
        validate_pending(candidate)
        return candidate

    # Primary domain exhausted cleanly (zero unowned eligible items): promote deferred head if any, else finish room.
    if deferred:
        first = deferred[0]['payload']
        is_program = first['reward_type'] == 'program'
        if is_program:
            f_pool = configured_program_candidates(candidate['treasures'])
            f_want = min(max(1, candidate['attrs'].get(10, 3)), len(f_pool))
        else:
            f_pool = configured_relic_candidates(candidate['other_items'])
            f_want = min(3, len(f_pool))
        if _is_explicit_arg(mechanism_choices) or _is_explicit_arg(finish_intent):
            raise ValueError('rogue-mechanism-window-invalid')
        if _is_run_decisions(deferred_head_choices):
            deferred_head_choices = deferred_head_choices.reward_choices(
                candidate, f_pool, f_want, programs=is_program)
        _validate_choice_list(deferred_head_choices, f_pool, f_want)
        candidate['next_pending_revision'] += 1
        candidate['pending'] = dict(
            run_id=candidate['run_id'], floor=candidate['floor'], hidden=candidate['hidden'],
            map_id=candidate['map_id'], node_id=candidate['node_id'], kind='reward', revision=revision,
            payload={
                'candidates': list(deferred_head_choices),
                'new_flags': [int(item not in collection) for item in deferred_head_choices],
                'reward_type': 'treasure' if first['reward_type'] == 'program' else 'relic',
                'step_gain': step_gain,
                'drop_type': first['drop_type'],
                'source': first['source'],
            },
            queue=deferred[1:],
        )
        validate_pending(candidate)
        return candidate

    if _is_explicit_arg(deferred_head_choices):
        raise ValueError('rogue-battle-reward-choices-invalid')
    return _finish_or_queue_threshold(
        candidate, step_gain, mechanism_choices, collection,
        prior_owned=set(state['other_items']), finish_intent=finish_intent, out_delta=finish_delta)


def prepare_configured_battle_reward(state, drop_intent, choices, step_gain, collection=frozenset(), *,
                                     mechanism_choices=None, finish_intent=None, deferred_head_choices=None):
    """Bind primary battle choices & sequential deferred descriptors for configured runs (no internal RNG)."""
    node, victory, identity = _validate_configured_battle_reward_state(state)
    if (not _collection_valid(collection) or type(step_gain) is not int or not 10 <= step_gain <= 15):
        raise ValueError('rogue-battle-reward-unsupported')
    if (not isinstance(drop_intent, dict) or not {'branch'} <= set(drop_intent) or
            not set(drop_intent) <= {'branch', 'quality'}):
        raise ValueError('rogue-battle-drop-branch-invalid')
    domain = configured_primary_drop_domain(
        state, branch=drop_intent.get('branch'), quality=drop_intent.get('quality'))
    _validate_choice_list(choices, domain['candidates'], domain['count'])
    revision = state.get('next_pending_revision')
    if not _uint(revision, 2**64 - 2):
        raise ValueError('rogue-battle-reward-invalid')

    wants_1310017 = node['node_type'] == 2 and has_active_relic(state, 1310017)
    wants_boss_relic = node['node_type'] == 3
    wants_10399 = (type(state['attrs'].get(29)) is int and state['attrs'].get(29) == 1 and
                   type(state.get('battle_passed_count')) is int and state['battle_passed_count'] <= 2)
    unowned_relics_now = configured_relic_candidates(state['other_items'])
    unowned_progs_now = configured_program_candidates(state['treasures'])

    # Reserve at most 1 pick from primary when predicting whether deferred pool has >= 1 item left.
    relic_pick_used = 1 if (domain['count'] > 0 and domain['reward_type'] == 'relic') else 0
    prog_pick_used = 1 if (domain['count'] > 0 and domain['reward_type'] == 'program') else 0
    count_1310017 = wants_1310017 and len(unowned_relics_now) - relic_pick_used > 0

    candidate, _ = _apply_configured_victory_passives(
        state, node, victory, identity, grant_gold=True, count_1310017=count_1310017)
    selected = next(n for n in candidate['nodes'] if n['node_id'] == state['node_id'])
    selected['state'] = 1
    for other in candidate['nodes']:
        if other['node_id'] != selected['node_id'] and other.get('col') == selected.get('col') and other.get('state') == 0:
            other['state'] = 2

    deferred = []
    if count_1310017:
        deferred.append(_make_deferred_reward_entry(candidate, 'relic', 1, 'relic_1310017', revision, step_gain))
    elif wants_boss_relic and len(unowned_relics_now) > 0:
        deferred.append(_make_deferred_reward_entry(candidate, 'relic', 1, 'boss_relic', revision, step_gain))
    if wants_10399 and len(unowned_progs_now) - prog_pick_used > 0:
        deferred.append(_make_deferred_reward_entry(candidate, 'program', 2, 'tech_10399', revision, step_gain))

    return _bind_configured_primary_or_deferred(
        candidate, state, domain, choices, deferred, revision, step_gain, collection,
        mechanism_choices=mechanism_choices, finish_intent=finish_intent,
        deferred_head_choices=deferred_head_choices, finish_delta=None)


def enter_configured_exempt_room(state, target, drop_intent, choices, step_gain, collection=frozenset(), *,
                                 mechanism_choices=None, finish_intent=None, deferred_head_choices=None):
    """Consume one 10699 exemption on a normal/elite node without creating a fake battle attempt/report."""
    selected = _validate_configured_exempt_entry(state, target)
    if (not _collection_valid(collection) or type(step_gain) is not int or not 10 <= step_gain <= 15):
        raise ValueError('rogue-exempt-reward-unsupported')
    if (not isinstance(drop_intent, dict) or not {'branch'} <= set(drop_intent) or
            not set(drop_intent) <= {'branch', 'quality'}):
        raise ValueError('rogue-battle-drop-branch-invalid')
    domain = configured_exemption_drop_domain(
        state, target, branch=drop_intent.get('branch'), quality=drop_intent.get('quality'))
    _validate_choice_list(choices, domain['candidates'], domain['count'])
    revision = state.get('next_pending_revision')
    if not _uint(revision, 2**64 - 2):
        raise ValueError('rogue-exempt-invalid')
    gold = _battle_gold_amount(state, selected['node_type'])

    candidate = deepcopy(state)
    before_quota = candidate['attrs'][28]
    candidate['attrs'][28] = before_quota - 1
    exemption_receipt = {
        'save_id': candidate['save_id'],
        'run_id': candidate['run_id'],
        'floor': candidate['floor'],
        'hidden': candidate['hidden'],
        'map_id': candidate['map_id'],
        'node_id': target,
        'original_stage': selected['param'],
        'before_quota': before_quota,
    }
    candidate['exempted_nodes'].append(exemption_receipt)
    candidate['node_id'] = target
    target_node = next(n for n in candidate['nodes'] if n['node_id'] == target)
    target_node['state'] = 1
    for other in candidate['nodes']:
        if other['node_id'] != target and other.get('col') == selected.get('col') and other.get('state') == 0:
            other['state'] = 2
    candidate['battle_passed_count'] += 1

    apply_room_enter_effects(candidate, target, selected['node_type'])
    if not 0 <= candidate['attrs'][6] <= 2**32 - 1 - gold:
        raise ValueError('rogue-exempt-reward-invalid')
    candidate['attrs'][6] += gold
    run_facts.record_gold_gain(candidate, gold)
    healed_ratios, _ = _apply_permille_heal_living(candidate, error_code='rogue-exempt-reward-invalid')
    _consume_victory_mechanism(candidate)

    receipt_key = f"e:{candidate['save_id']}:{candidate['run_id']}:{candidate['map_id']}:{target}"
    if (candidate.get('effect_runtime') is not None or
            any(has_active_relic(candidate, rid) for rid in (1310015, 1310010, 1310046, 1310017))):
        apply_battle_victory_effects(
            candidate, receipt_key, has_hp_report=False, healed_ratios=[], real_battle=False)
    _restore_configured_technology_effects(state, candidate)

    wants_10399 = (type(candidate['attrs'].get(29)) is int and candidate['attrs'].get(29) == 1 and
                   type(candidate.get('battle_passed_count')) is int and candidate['battle_passed_count'] <= 2)
    unowned_progs_now = configured_program_candidates(candidate['treasures'])
    prog_pick_used = 1 if (domain['count'] > 0 and domain['reward_type'] == 'program') else 0
    deferred = []
    if wants_10399 and len(unowned_progs_now) - prog_pick_used > 0:
        deferred.append(_make_deferred_reward_entry(candidate, 'program', 2, 'tech_10399', revision, step_gain))

    finish_delta = {'adds': [], 'item_rows': [], 'operate_rows': [], 'mutated_heroes': False}
    candidate = _bind_configured_primary_or_deferred(
        candidate, state, domain, choices, deferred, revision, step_gain, collection,
        mechanism_choices=mechanism_choices, finish_intent=finish_intent,
        deferred_head_choices=deferred_head_choices, finish_delta=finish_delta)

    snapshot = initialization_notifications({'active': candidate})
    if candidate.get('pending') is not None and candidate['pending']['kind'] == 'reward':
        treasure_num, relic_num = _configured_reward_window_counts(candidate)
    else:
        treasure_num, relic_num = 0, 0
    item_rows = []
    operate_rows = []
    if 1200003 in state.get('other_items', []) and 1200003 not in candidate.get('other_items', []):
        item_rows.append({'opt': 2, 'treasure_list': [], 'other_list': [1200003]})
        operate_rows.append({'operate': 2, 'id': 1200003, 'source_type': 1})
    if finish_delta['item_rows']:
        item_rows.extend(finish_delta['item_rows'])
        operate_rows.extend(finish_delta['operate_rows'])

    frames = [
        (88005, {'result': 0}),
        (88033, {'treasure_num': treasure_num, 'relic_num': relic_num, 'coin_num': gold}),
        (88003, _wire_map_update(candidate)),
    ]
    if item_rows:
        frames.extend([
            (88021, {'item_list': item_rows}),
            (88205, {'update_list': operate_rows}),
        ])
    frames.extend([
        _snapshot_frame_by_cmd(snapshot, 88001),
        _snapshot_frame_by_cmd(snapshot, 88013),
        _snapshot_frame_by_cmd(snapshot, 88019),
    ])
    eff_delta = effect_list_delta(state.get('effects', []), candidate.get('effects', []))
    if eff_delta:
        frames.append((88017, {'effect_list': eff_delta}))
    if candidate.get('pending') is not None:
        frames.append(snapshot[-1])
    elif candidate.get('floor_state') == 1:
        frames.append((88221, {'sign': 1}))

    effect = {
        'exemption': deepcopy(exemption_receipt),
        'after_quota': candidate['attrs'][28],
        'battle_passed_count': candidate['battle_passed_count'],
        'gold_delta': candidate['attrs'][6] - state['attrs'][6],
        'battle_gold': gold,
        'healed_ratios': healed_ratios,
        'receipt_key': receipt_key,
        'room_finished': candidate['pending'] is None,
        'collection_adds': finish_delta['adds'],
        'requires_outside_frame': bool(finish_delta['adds']),
    }
    return candidate, effect, frames


def resolve_configured_event_battle(state, *, choices=None, collection=frozenset(), mechanism_choices=None,
                                    finish_gain=None, finish_intent=None, cross_run_context=None):
    """Resolve an accepted configured event-battle victory, honoring 10399 deferred drops and queue order."""
    domain = configured_event_battle_drop_domain(state)
    if not _collection_valid(collection):
        raise ValueError('rogue-event-battle-unsupported')
    revision_next = state.get('next_pending_revision')
    if not _uint(revision_next, 2**64 - 2):
        raise ValueError('rogue-event-battle-invalid')
    node = _context(state)
    pending_in = validate_pending(state)
    victory = state['battle_victory']
    identity = victory['identity']
    b_payload = pending_in['payload']

    candidate, _ = _apply_configured_victory_passives(state, node, victory, identity, grant_gold=False)
    target_node = next(n for n in candidate['nodes'] if n['node_id'] == state['node_id'])
    target_node['param'] = b_payload['original_node_param']

    finish_delta = {'adds': [], 'item_rows': [], 'operate_rows': [], 'mutated_heroes': False}
    outer_queue = deepcopy(pending_in['queue'])
    has_trailing_event = b_payload['reward_mode'] is None and b_payload['resume_event_id'] > 0 or bool(outer_queue)
    wants_10399 = (type(candidate['attrs'].get(29)) is int and candidate['attrs'].get(29) == 1 and
                   type(candidate.get('battle_passed_count')) is int and candidate['battle_passed_count'] <= 2)

    treasure_num = 0
    if domain['required']:
        if _is_explicit_arg(mechanism_choices) or _is_explicit_arg(finish_intent):
            raise ValueError('rogue-battle-reward-unsupported')
        if has_trailing_event:
            if _is_run_decisions(finish_gain):
                resolved_gain = None
            elif finish_gain is not None and (type(finish_gain) is not int or not 10 <= finish_gain <= 15):
                raise ValueError('rogue-battle-reward-unsupported')
            else:
                resolved_gain = finish_gain
            _validate_choice_list(choices, domain['candidates'], domain['count'])
        else:
            if not _is_run_decisions(finish_gain) and (type(finish_gain) is not int or not 10 <= finish_gain <= 15):
                raise ValueError('rogue-battle-reward-unsupported')
            _validate_choice_list(choices, domain['candidates'], domain['count'])
            resolved_gain = finish_gain.step_gain() if _is_run_decisions(finish_gain) else finish_gain
        queue = []
        if domain['source'] == 'event_program' and wants_10399 and len(domain['candidates']) > 1:
            queue.append(_make_deferred_reward_entry(
                candidate, 'program', 2, 'tech_10399', revision_next, resolved_gain))
            treasure_num = 2
        else:
            treasure_num = 1
        if b_payload['reward_mode'] is None and b_payload['resume_event_id'] > 0:
            res_eid = b_payload['resume_event_id']
            res_opts = ev.resolve_event_options(candidate, res_eid, cross_run_context=cross_run_context)
            queue.append({'kind': 'event', 'payload': {'event_id': res_eid, 'options': res_opts}})
        queue.extend(outer_queue)
        candidate['pending'] = dict(
            run_id=state['run_id'], floor=state['floor'], hidden=state['hidden'],
            map_id=state['map_id'], node_id=state['node_id'], kind='reward', revision=revision_next,
            payload={
                'candidates': list(choices),
                'new_flags': [int(item not in collection) for item in choices],
                'reward_type': 'treasure',
                'step_gain': resolved_gain,
                'drop_type': domain['drop_type'],
                'source': domain['source'],
            },
            queue=queue,
        )
        candidate['next_pending_revision'] += 1
        validate_pending(candidate)
    else:
        if choices is not None:
            raise ValueError('rogue-battle-reward-choices-invalid')
        if b_payload['resume_event_id'] > 0:
            if _is_explicit_arg(finish_gain) or _is_explicit_arg(mechanism_choices) or _is_explicit_arg(finish_intent):
                raise ValueError('rogue-event-battle-unsupported')
            res_eid = b_payload['resume_event_id']
            res_opts = ev.resolve_event_options(candidate, res_eid, cross_run_context=cross_run_context)
            candidate['pending'] = dict(
                run_id=state['run_id'], floor=state['floor'], hidden=state['hidden'],
                map_id=state['map_id'], node_id=state['node_id'], kind='event', revision=revision_next,
                payload={'event_id': res_eid, 'options': res_opts}, queue=outer_queue,
            )
            candidate['next_pending_revision'] += 1
            ev.record_entered_event(candidate, res_eid)
            validate_pending(candidate)
        elif outer_queue:
            if _is_explicit_arg(finish_gain) or _is_explicit_arg(mechanism_choices) or _is_explicit_arg(finish_intent):
                raise ValueError('rogue-event-extra-unsupported')
            next_eid = outer_queue[0]['payload']['event_id']
            next_opts = ev.resolve_event_options(candidate, next_eid, cross_run_context=cross_run_context)
            candidate['pending'] = dict(
                run_id=state['run_id'], floor=state['floor'], hidden=state['hidden'],
                map_id=state['map_id'], node_id=state['node_id'], kind='event', revision=revision_next,
                payload={'event_id': next_eid, 'options': next_opts}, queue=outer_queue[1:],
            )
            candidate['next_pending_revision'] += 1
            ev.record_entered_event(candidate, next_eid)
            validate_pending(candidate)
        else:
            candidate['pending'] = None
            candidate = _finish_or_queue_threshold(
                candidate, finish_gain, mechanism_choices, collection,
                finish_intent=finish_intent, out_delta=finish_delta)

    snapshot = initialization_notifications({'active': candidate})
    frames = []
    if treasure_num > 0:
        frames.append((88033, {'treasure_num': treasure_num, 'relic_num': 0, 'coin_num': 0}))
    frames.extend([
        (88003, _wire_map_update(candidate)),
        _snapshot_frame_by_cmd(snapshot, 88013),
        _snapshot_frame_by_cmd(snapshot, 88001),
    ])
    frames.extend(_finish_extra_frames(state, candidate, finish_delta))
    if candidate.get('heroes') != state.get('heroes'):
        frames.append(_snapshot_frame_by_cmd(snapshot, 88019))
    if candidate['pending'] is not None:
        frames.append(snapshot[-1])
    else:
        if candidate['floor_state'] == 1:
            frames.append((88221, {'sign': 1}))
        frames.append((88023, {'event_id': 0, 'opt_list': [], 'trigger_type': 0}))
    effect = {'collection_adds': finish_delta['adds'], 'requires_outside_frame': bool(finish_delta['adds'])}
    return candidate, effect, frames


def _next_nonempty_deferred_reward(candidate):
    queue = candidate['pending']['queue']
    for idx, entry in enumerate(queue):
        if entry['kind'] != 'deferred_reward':
            break
        d = entry['payload']
        if d['reward_type'] == 'program':
            pool = configured_program_candidates(candidate['treasures'])
            want = min(max(1, candidate['attrs'].get(10, 3)), len(pool))
        else:
            pool = configured_relic_candidates(candidate['other_items'])
            want = min(3, len(pool))
        if want > 0:
            return idx, d, pool, want
    return None


def _configured_reward_claim_prefix(state, revision, item_id, collection, *, relic_intent=None):
    if not isinstance(state, dict) or 'run_config' not in state or not _basic_state_valid(state):
        raise ValueError('rogue-battle-reward-unsupported')
    if not _collection_valid(collection):
        raise ValueError('rogue-battle-reward-unsupported')
    pending = authorize_pending_action(state, 'reward', revision, [item_id])
    payload = pending['payload']
    if (not _configured_queue_valid(pending['queue'], state, pending) or
            not _configured_reward_head_valid(payload, state, pending['queue'])):
        raise ValueError('rogue-battle-reward-unsupported')

    candidate = deepcopy(state)
    adds = []
    item_rows = []
    operate_rows = []
    mutated_heroes = False

    if payload['reward_type'] == 'treasure':
        if relic_intent is not None:
            raise ValueError('rogue-battle-reward-unsupported')
        rarity = _treasure_rarity(item_id)
        candidate['treasures'].append({'id': item_id, 'rare': rarity})
        is_new = int(item_id not in collection)
        if is_new:
            adds.append(item_id)
        item_rows.append({'opt': 1, 'treasure_list': [{'id': item_id, 'rare': rarity}], 'other_list': []})
        operate_rows.append({
            'operate': 1, 'id': item_id, 'is_new': is_new, 'rare': rarity,
            'source_rare': 0, 'source_type': 1, 'source_item_id': 0,
        })
    else:
        prior_owned = set(state['other_items'])
        adds, item_rows, operate_rows, mutated_heroes = ev.apply_any_relic_acquisition(
            candidate, item_id, collection,
            relic_intent=relic_intent, prior_owned=prior_owned, source_type=1)
        _restore_configured_technology_effects(state, candidate)

    next_deferred = _next_nonempty_deferred_reward(candidate)
    return candidate, payload, adds, item_rows, operate_rows, mutated_heroes, next_deferred


def configured_followup_reward_domain(state, revision, item_id, collection=frozenset(), *, relic_intent=None):
    """Purely compute the next sequential drop domain & count AFTER claiming the current head."""
    _, _, _, _, _, _, next_deferred = _configured_reward_claim_prefix(
        state, revision, item_id, collection, relic_intent=relic_intent)
    if next_deferred is None:
        return {
            'required': False,
            'reward_type': None,
            'drop_type': None,
            'source': None,
            'candidates': [],
            'count': 0,
        }
    _, d, pool, want = next_deferred
    return {
        'required': True,
        'reward_type': d['reward_type'],
        'drop_type': d['drop_type'],
        'source': d['source'],
        'candidates': list(pool),
        'count': want,
    }


def claim_configured_reward(state, revision, item_id, collection=frozenset(), *, relic_intent=None,
                            followup_choices=None, mechanism_choices=None, finish_intent=None,
                            cross_run_context=None):
    """Claim the active configured reward head, recompute followup domain, and promote next head or finish."""
    candidate, payload, adds, item_rows, operate_rows, mutated_heroes, next_deferred = (
        _configured_reward_claim_prefix(state, revision, item_id, collection, relic_intent=relic_intent)
    )
    known_after = set(collection) | set(adds)
    finish_delta = {'adds': [], 'item_rows': [], 'operate_rows': [], 'mutated_heroes': False}

    if next_deferred is not None:
        if _is_explicit_arg(mechanism_choices) or _is_explicit_arg(finish_intent):
            raise ValueError('rogue-mechanism-window-invalid')
        idx, d, pool, want = next_deferred
        _validate_choice_list(followup_choices, pool, want)
        next_revision = candidate.get('next_pending_revision')
        if not _uint(next_revision, 2**64 - 2):
            raise ValueError('rogue-battle-reward-invalid')
        remaining_queue = deepcopy(candidate['pending']['queue'][idx + 1:])
        candidate['pending']['revision'] = next_revision
        candidate['pending']['payload'] = {
            'candidates': list(followup_choices),
            'new_flags': [int(item not in known_after) for item in followup_choices],
            'reward_type': 'treasure' if d['reward_type'] == 'program' else 'relic',
            'step_gain': d['step_gain'],
            'drop_type': d['drop_type'],
            'source': d['source'],
        }
        candidate['pending']['queue'] = remaining_queue
        candidate['next_pending_revision'] += 1
        validate_pending(candidate)
    else:
        if followup_choices is not None:
            raise ValueError('rogue-battle-reward-choices-invalid')
        trailing = [deepcopy(e) for e in candidate['pending']['queue'] if e['kind'] != 'deferred_reward']
        if trailing:
            if _is_explicit_arg(mechanism_choices) or _is_explicit_arg(finish_intent):
                raise ValueError('rogue-mechanism-window-invalid')
            follow = trailing[0]
            if follow['kind'] != 'event' or not _event_queue_entry_valid(follow):
                raise ValueError('rogue-battle-reward-unsupported')
            next_revision = candidate.get('next_pending_revision')
            if not _uint(next_revision, 2**64 - 2):
                raise ValueError('rogue-battle-reward-invalid')
            f_payload = follow['payload']
            f_eid = f_payload['event_id']
            f_opts = (list(f_payload['options']) if 'source_acquisition' in f_payload
                      else ev.resolve_event_options(candidate, f_eid, cross_run_context=cross_run_context))
            candidate['pending']['kind'] = 'event'
            candidate['pending']['revision'] = next_revision
            candidate['pending']['payload'] = {'event_id': f_eid, 'options': f_opts}
            candidate['pending']['queue'] = trailing[1:]
            candidate['next_pending_revision'] += 1
            ev.record_entered_event(candidate, f_eid)
            validate_pending(candidate)
        else:
            candidate['pending'] = None
            candidate = _finish_or_queue_threshold(
                candidate, payload['step_gain'], mechanism_choices, collection,
                prior_owned=set(state['other_items']), finish_intent=finish_intent, out_delta=finish_delta)

    for extra in finish_delta['adds']:
        if extra not in adds:
            adds.append(extra)
    item_rows = item_rows + finish_delta['item_rows']
    operate_rows = operate_rows + finish_delta['operate_rows']
    snapshot = initialization_notifications({'active': candidate})
    frames = [
        (88201, {'result': 0, 'window_opt': candidate['pending'] is None}),
        (88021, {'item_list': item_rows}),
        (88205, {'update_list': operate_rows}),
        _snapshot_frame_by_cmd(snapshot, 88013),
        _snapshot_frame_by_cmd(snapshot, 88001),
    ]
    eff_delta = effect_list_delta(state.get('effects', []), candidate.get('effects', []))
    if eff_delta:
        frames.append((88017, {'effect_list': eff_delta}))
    if mutated_heroes or finish_delta['mutated_heroes']:
        frames.append(_snapshot_frame_by_cmd(snapshot, 88019))
    frames.append((88003, _wire_map_update(candidate)))
    if candidate['pending'] is not None:
        frames.append(snapshot[-1])
    elif candidate['floor_state'] == 1:
        frames.append((88221, {'sign': 1}))
    effect = {'collection_add': item_id if item_id not in collection else None, 'requires_outside_frame': True}
    if [i for i in adds if i != item_id]:
        effect['collection_adds'] = adds
    return candidate, effect, frames


def _finish_final_boss(state, step_gain, *, finish_intent=None, collection=frozenset(),
                       allowed_endings, allow_configured=False):
    """Bind one selected final-stage victory; this room gives no battle drops."""
    node = _context(state)
    victory = state.get('battle_victory')
    ending_id = state.get('ending_id')
    stage = _STORY_ENDING_STAGES.get(ending_id)
    if (ending_id not in allowed_endings or stage is None or
            not _run_configuration_state_valid(state) or
            (not allow_configured and state.get('difficulty') != 1) or
            state.get('floor') != 3 or state.get('hidden') is not False or node.get('node_id') != 703 or
            node.get('node_type') != 4 or node.get('param') != stage or state.get('pending') is not None or
            not isinstance(victory, dict) or victory.get('victory') is not True or victory.get('result') != 1 or
            victory.get('policy') != POLICY_VERSION or not isinstance(victory.get('identity'), dict) or
            victory['identity'].get('stage') != stage or not _collection_valid(collection)):
        raise ValueError('rogue-final-boss-invalid')
    if any(victory['identity'].get(key) != state.get(key) for key in
           ('save_id', 'run_id', 'floor', 'hidden', 'map_id', 'node_id', 'tactic_camp')):
        raise ValueError('rogue-final-boss-invalid')
    candidate = deepcopy(state)
    candidate['final_battle'] = deepcopy(victory)
    candidate['battle_victory'] = None
    _consume_victory_mechanism(candidate)
    healed_ratios, _ = _apply_post_battle_heal(candidate, victory)
    receipt_key = f"v:{victory['identity']['run_id']}:{victory['identity']['attempt']}"
    if (candidate.get('effect_runtime') is not None or
            any(has_active_relic(candidate, rid) for rid in (1310015, 1310010, 1310046))):
        apply_battle_victory_effects(
            candidate, receipt_key,
            has_hp_report=bool(victory.get('has_hp_report')),
            healed_ratios=healed_ratios)
    next(n for n in candidate['nodes'] if n['node_id'] == 703)['state'] = 1
    crossed = candidate['attrs'][1] + _effective_step_gain(candidate, step_gain) >= candidate['attrs'][20]
    candidate = _finish_room_basic(
        candidate, step_gain, resolve_threshold=crossed,
        collection=collection, finish_intent=finish_intent)
    if candidate['floor_state'] != 1:
        raise ValueError('rogue-final-boss-floor-invalid')
    candidate['phase'] = 'ending_plot'
    return candidate


def finish_default_final_boss(state, step_gain, *, finish_intent=None, collection=frozenset()):
    """Bind only the selected Ending 1 boss; it gives no battle drops."""
    return _finish_final_boss(
        state, step_gain, finish_intent=finish_intent, collection=collection, allowed_endings=(1,))


def finish_story_final_boss(state, step_gain, *, finish_intent=None, collection=frozenset()):
    """Bind the current real boss victory for story endings 1, 2, 3, or 6."""
    return _finish_final_boss(
        state, step_gain, finish_intent=finish_intent, collection=collection,
        allowed_endings=(1, 2, 3, 6))


def finish_configured_final_boss(state, step_gain, *, finish_intent=None, collection=frozenset()):
    """Finish the selected configured-run ending only on its current real victory."""
    if not isinstance(state, dict) or 'run_config' not in state or not _run_configuration_state_valid(state):
        raise ValueError('rogue-final-boss-invalid')
    return _finish_final_boss(
        state, step_gain, finish_intent=finish_intent, collection=collection,
        allowed_endings=(1, 2, 3, 6), allow_configured=True)


def confirm_default_ending_plot(state):
    if (not isinstance(state, dict) or state.get('phase') != 'ending_plot' or
            state.get('difficulty') != 1 or state.get('ending_id') != 1 or
            state.get('floor_state') != 1 or state.get('pending') is not None):
        raise ValueError('rogue-ending-plot-invalid')
    candidate = deepcopy(state)
    candidate['phase'] = 'ready_settle'
    return candidate


def confirm_story_ending_plot(state):
    if not _story_ending_state_valid(state) or state.get('phase') != 'ending_plot':
        raise ValueError('rogue-ending-plot-invalid')
    candidate = deepcopy(state)
    candidate['phase'] = 'ready_settle'
    return candidate


def confirm_configured_ending_plot(state):
    """Confirm an ending plot in a run with a validated frozen configuration."""
    if (not isinstance(state, dict) or 'run_config' not in state or
            not _story_ending_state_valid(state) or state.get('phase') != 'ending_plot'):
        raise ValueError('rogue-ending-plot-invalid')
    candidate = deepcopy(state)
    candidate['phase'] = 'ready_settle'
    return candidate


def final_boss_notifications(candidate, *, before=None):
    if not isinstance(candidate, dict) or candidate.get('phase') != 'ending_plot':
        raise ValueError('rogue-final-boss-invalid')
    snapshot = initialization_notifications({'active': candidate})
    frames = [(88033, {'treasure_num': 0, 'relic_num': 0, 'coin_num': 0}),
              snapshot[0], snapshot[1], snapshot[2]]
    if before is not None:
        eff_delta = effect_list_delta(before.get('effects', []), candidate.get('effects', []))
        if eff_delta:
            frames.append((88017, {'effect_list': eff_delta}))
    frames.append((88221, {'sign': 1}))
    return frames


def ending_next_notifications(candidate):
    if not isinstance(candidate, dict) or candidate.get('phase') not in ('ending_plot', 'ready_settle'):
        raise ValueError('rogue-ending-plot-invalid')
    snapshot = initialization_notifications({'active': candidate})
    return [snapshot[0], (88009, {'result': 0}), snapshot[-1]]


def _validate_settlement_collection(collection, new_collection):
    if (not isinstance(collection, dict) or len(collection) > 5 or
            any(type(k) is not int or k not in (1, 2, 3, 4, 5) or not isinstance(v, list) or len(v) > 512 or
                any(not _uint(item, 2**32 - 1) for item in v) or len(set(v)) != len(v)
                for k, v in collection.items()) or
            not isinstance(new_collection, list) or len(new_collection) > len(ITEMS) + len(_MECHANISM_IDS) or
            any(type(item) is not int or (str(item) not in ITEMS and item not in _MECHANISM_IDS) for item in new_collection) or
            len(set(new_collection)) != len(new_collection)):
        raise ValueError('rogue-settlement-collection-invalid')
    known = {item for values in collection.values() for item in values}
    if any(item not in known for item in new_collection):
        raise ValueError('rogue-settlement-collection-invalid')


def _compute_settlement_scores(state, *, partial=False):
    nodes = state['nodes']
    clean = [node for node in nodes if node['state'] == 3]
    normal = sum(n['node_type'] == 1 for n in clean)
    elite = sum(n['node_type'] == 2 for n in clean)
    boss = sum(n['node_type'] in (3, 4) for n in clean)
    treasure_count = len(state['treasures'])
    relic_count = sum(str(item).startswith('13') for item in state['other_items'])
    mechanism_count = sum(str(item).startswith('12') for item in state['other_items'])
    if partial and state['room_passed_count'] == 0 and not clean:
        # Local guard: an immediate floor-1 abandonment before clearing any room awards zero points/rewards.
        base_score = 0
        final_score = 0
    else:
        base_score = (state['floor'] * 1000 + 100 * len(clean) + 100 * treasure_count +
                      200 * relic_count + 100 * mechanism_count +
                      100 * normal + 150 * elite + 1000 * boss)
        configured = 'run_config' in state
        final_score = base_score * state['run_config']['score_rate'] // 100 if configured else base_score
    if base_score > 2**32 - 1 or final_score > 2**32 - 1:
        raise ValueError('rogue-settlement-invalid')
    floor_key = max(0, state['floor'] - 1) if partial else state['floor']
    pairs = [(1, floor_key), (2, len(clean)), (3, treasure_count), (4, relic_count), (5, mechanism_count),
             (6, normal), (7, elite), (8, boss), (100, base_score), (101, final_score)]
    return base_score, final_score, pairs


def _build_settlement_report_and_metadata(metadata, state, now, after_collection, new_collection,
                                          pairs, final_score, *, next_maximum, ending_id):
    report = {'result': 0, 'end_info_list': [{'key': key, 'value': value} for key, value in pairs],
              'collection_list': [{'type': kind, 'item_list': sorted(values)}
                                  for kind, values in sorted(after_collection.items())],
              'unlock_collection': sorted(new_collection), 'total_time': max(1, now - state['started_at'])}
    effect = {'receipt_identity': {'save_id': state['save_id'], 'run_id': state['run_id']},
              'wallet_rewards': [{'id': 70, 'num': final_score * 6 // 1000}, {'id': 71, 'num': final_score // 1000}],
              'point_delta': final_score, 'max_difficulty': next_maximum,
              'ending_id': ending_id, 'requires_permanent_report_index': True}
    candidate = deepcopy(metadata)
    candidate['single_cast_max'] = max(candidate.get('single_cast_max', 0), state.get('single_cast_max', 0))
    candidate['active'] = None
    return candidate, report, effect


def _prepare_ending_settlement(metadata, now, collection, new_collection, max_difficulty, *,
                               allowed_endings, strict_difficulty1, allow_configured=False):
    """Build the report and external effects for an explicitly allowed ending.

    Collection inputs and difficulty must come from verified current providers
    and exact per-run acquisition facts. The caller must atomically store this
    report under the returned save/run identity with both wallet gains and all
    outside/task/achievement effects. No receipt or wallet is written here.
    """
    if not isinstance(metadata, dict) or not isinstance(metadata.get('active'), dict):
        raise ValueError('rogue-settlement-invalid')
    state = metadata['active']
    ending_id = state.get('ending_id')
    stage = _STORY_ENDING_STAGES.get(ending_id)
    battle = state.get('final_battle')
    configured = 'run_config' in state
    if (ending_id not in allowed_endings or stage is None or state.get('phase') != 'ready_settle' or
            not _run_configuration_state_valid(state) or (configured and not allow_configured) or
            (not configured and state.get('difficulty') != 1) or
            state.get('hidden') is not False or state.get('floor') != 3 or
            state.get('floor_state') != 1 or state.get('pending') is not None or state.get('map_switch') is not None or
            state.get('other_nodes', []) or (strict_difficulty1 and max_difficulty != 1) or
            (configured and max_difficulty != state['run_config']['maximum_difficulty']) or
            not isinstance(battle, dict) or battle.get('policy') != POLICY_VERSION or
            battle.get('victory') is not True or battle.get('result') != 1 or
            not isinstance(battle.get('identity'), dict) or battle['identity'].get('stage') != stage or
            not _uint(battle['identity'].get('bid'), 2**52 - 1) or not _uint(battle['identity'].get('attempt'), 2**64 - 1) or
            any(battle['identity'].get(k) != state.get(k) for k in ('save_id', 'run_id', 'floor', 'hidden', 'map_id')) or
            battle['identity'].get('node_id') != 703 or not _save_id(state.get('save_id')) or
            not _uint(state.get('run_id'), 2**64 - 1) or not _uint(state.get('started_at'), 2**32 - 1) or
            not _uint(metadata.get('_next_run'), 2**64 - 1) or metadata['_next_run'] <= state['run_id'] or
            type(metadata.get('single_cast_max')) is not int or not 0 <= metadata['single_cast_max'] <= MAX_VALUE or
            type(state.get('single_cast_max')) is not int or not 0 <= state['single_cast_max'] <= MAX_VALUE or
            not _uint(now, 2**32 - 1) or now < state['started_at'] or type(max_difficulty) is not int or
            max_difficulty not in (1, 2, 3, 4)):
        raise ValueError('rogue-settlement-invalid')
    _validate_settlement_collection(collection, new_collection)
    nodes = state.get('nodes')
    if (not isinstance(nodes, list) or not nodes or len(nodes) > 1024 or
            any(not isinstance(n, dict) or type(n.get('state')) is not int or n['state'] not in (2, 3) or
                type(n.get('node_type')) is not int for n in nodes) or
            sum(n.get('node_id') == 703 and n['node_type'] == 4 and n.get('param') == stage and n['state'] == 3
                for n in nodes) != 1):
        raise ValueError('rogue-settlement-invalid')
    if not _basic_state_valid(state):
        raise ValueError('rogue-settlement-unsupported')
    _, final_score, pairs = _compute_settlement_scores(state, partial=False)
    after_collection = deepcopy(collection)
    ending_list = after_collection.setdefault(5, [])
    if ending_id not in ending_list:
        ending_list.append(ending_id)
    next_maximum = (min(4, max(max_difficulty, state['difficulty'] + 1)) if configured
                    else (2 if max_difficulty == 1 else max_difficulty))
    return _build_settlement_report_and_metadata(
        metadata, state, now, after_collection, new_collection,
        pairs, final_score, next_maximum=next_maximum, ending_id=ending_id)


def _validate_partial_battle_identity(state, identity, *, completed):
    fields = set(_IDENTITY_FIELDS) | {'policy'}
    if (type(identity) is not dict or set(identity) not in (fields, fields | {'team'}) or
            type(identity['policy']) is not str or identity['policy'] != POLICY_VERSION or
            not _save_id(identity['save_id']) or type(identity['hidden']) is not bool or
            not _uint(identity['run_id'], 2**64 - 1) or
            not _uint(identity['attempt'], 2**64 - 2) or
            not _uint(identity['bid'], 2**52 - 1) or
            any(not _uint(identity[key], 2**32 - 1)
                for key in ('floor', 'map_id', 'node_id', 'stage')) or
            type(identity['tactic_camp']) is not int or not 0 <= identity['tactic_camp'] <= 6 or
            type(identity['pending_revision']) is not int or
            not 0 <= identity['pending_revision'] <= 2**64 - 1 or
            not _uint(state.get('next_attempt'), 2**64 - 1) or
            identity['attempt'] + 1 != state['next_attempt']):
        raise ValueError('rogue-settlement-invalid')
    node = _context(state)
    if (any(identity[key] != state[key] for key in
            ('save_id', 'run_id', 'floor', 'hidden', 'map_id', 'node_id', 'tactic_camp')) or
            identity['stage'] != node['param']):
        raise ValueError('rogue-settlement-invalid')
    pending = state.get('pending')
    revision = 0
    if pending is not None:
        pending = validate_pending(state)
        if pending['kind'] != 'battle':
            raise ValueError('rogue-settlement-invalid')
        revision = pending['revision']
    if identity['pending_revision'] != revision:
        raise ValueError('rogue-settlement-invalid')
    if 'team' in identity:
        if not completed:
            _selected_battle_team(state, identity['team'])
        else:
            # The accepted report can reduce a participant's HP to zero. Check
            # its roster identity without treating post-battle HP as entry HP.
            team = identity['team']
            roster = {row['hero_id']: row['temp_id'] for row in state['heroes']}
            if (type(team) is not list or not 1 <= len(team) <= 3 or
                    any(type(row) is not dict or set(row) != {'hero_id', 'temp_id'} or
                        not _uint(row['hero_id'], 2**32 - 1) or
                        type(row['temp_id']) is not int or not 0 <= row['temp_id'] <= 2**32 - 1 or
                        row['hero_id'] not in roster or roster[row['hero_id']] != row['temp_id']
                        for row in team) or
                    len({row['hero_id'] for row in team}) != len(team)):
                raise ValueError('rogue-settlement-invalid')


def prepare_partial_settlement(metadata, now, collection, new_collection, max_difficulty):
    """Prepare abandonment/failure settlement for an active configured non-completed run."""
    if not isinstance(metadata, dict) or not isinstance(metadata.get('active'), dict):
        raise ValueError('rogue-settlement-invalid')
    state = metadata['active']
    if ('run_config' not in state or state.get('phase') != 'active' or
            state.get('final_battle') is not None or
            not _run_configuration_state_valid(state) or
            type(state.get('hidden')) is not bool or
            type(state.get('floor')) is not int or state['floor'] not in (1, 2, 3) or
            type(state.get('floor_state')) is not int or state['floor_state'] not in (0, 1) or
            type(state.get('room_passed_count')) is not int or not 0 <= state['room_passed_count'] <= 2**32 - 1 or
            type(state.get('battle_passed_count')) is not int or not 0 <= state['battle_passed_count'] <= 2**32 - 1 or
            not _save_id(state.get('save_id')) or not _uint(state.get('run_id'), 2**64 - 1) or
            not _uint(state.get('map_id'), 2**32 - 1) or
            type(state.get('node_id')) is not int or not 0 <= state['node_id'] <= 2**32 - 1 or
            not _uint(state.get('started_at'), 2**32 - 1) or
            not _uint(metadata.get('_next_run'), 2**64 - 1) or metadata['_next_run'] <= state['run_id'] or
            type(metadata.get('single_cast_max')) is not int or not 0 <= metadata['single_cast_max'] <= MAX_VALUE or
            type(state.get('single_cast_max')) is not int or not 0 <= state['single_cast_max'] <= MAX_VALUE or
            not _uint(now, 2**32 - 1) or now < state['started_at'] or
            type(max_difficulty) is not int or max_difficulty not in (1, 2, 3, 4) or
            max_difficulty != state['run_config']['maximum_difficulty']):
        raise ValueError('rogue-settlement-invalid')
    _validate_settlement_collection(collection, new_collection)
    nodes = state.get('nodes')
    if (not isinstance(nodes, list) or not 1 <= len(nodes) <= 1024 or
            any(not isinstance(n, dict) or type(n.get('state')) is not int or n['state'] not in (0, 1, 2, 3) or
                type(n.get('node_type')) is not int for n in nodes) or
            any(n['node_type'] == 4 and n['state'] == 3 for n in nodes)):
        raise ValueError('rogue-settlement-invalid')
    other_nodes = state.get('other_nodes', [])
    if not isinstance(other_nodes, list) or any(
            isinstance(n, dict) and n.get('node_type') == 4 and n.get('state') == 3 for n in other_nodes):
        raise ValueError('rogue-settlement-invalid')
    if not _basic_state_valid(state):
        raise ValueError('rogue-settlement-unsupported')
    attempt = state.get('battle_attempt')
    victory = state.get('battle_victory')
    if attempt is not None and victory is not None:
        raise ValueError('rogue-settlement-invalid')
    if attempt is not None:
        _validate_partial_battle_identity(state, attempt, completed=False)
    if victory is not None:
        cur_node = _current_state_node(state)
        v_identity = victory.get('identity') if isinstance(victory, dict) else None
        if (not isinstance(victory, dict) or victory.get('policy') != POLICY_VERSION or
                victory.get('victory') is not True or type(victory.get('result')) is not int or victory['result'] != 1 or
                not isinstance(v_identity, dict) or
                v_identity.get('save_id') != state['save_id'] or v_identity.get('run_id') != state['run_id'] or
                cur_node is None or _is_final_battle_node(cur_node) or
                v_identity.get('stage') in _STORY_ENDING_STAGES.values()):
            raise ValueError('rogue-settlement-invalid')
        _validate_partial_battle_identity(state, v_identity, completed=True)
    if state.get('pending') is not None:
        try:
            validate_pending(state)
        except ValueError as exc:
            raise ValueError('rogue-settlement-invalid') from exc
    _, final_score, pairs = _compute_settlement_scores(state, partial=True)
    after_collection = deepcopy(collection)
    return _build_settlement_report_and_metadata(
        metadata, state, now, after_collection, new_collection,
        pairs, final_score, next_maximum=max_difficulty, ending_id=4)


def prepare_default_settlement(metadata, now, collection, new_collection, max_difficulty):
    """Prepare the original Ending 1 settlement using its unchanged wrapper."""
    return _prepare_ending_settlement(
        metadata, now, collection, new_collection, max_difficulty,
        allowed_endings=(1,), strict_difficulty1=False)


def prepare_story_settlement(metadata, now, collection, new_collection, max_difficulty):
    """Prepare a difficulty-1 settlement for supported story endings only."""
    return _prepare_ending_settlement(
        metadata, now, collection, new_collection, max_difficulty,
        allowed_endings=(1, 2, 3, 6), strict_difficulty1=True)


def prepare_configured_story_settlement(metadata, now, collection, new_collection, max_difficulty):
    """Prepare a victory settlement using the selected run's frozen difficulty score rate."""
    state = metadata.get('active') if isinstance(metadata, dict) else None
    if not isinstance(state, dict) or 'run_config' not in state:
        raise ValueError('rogue-settlement-invalid')
    return _prepare_ending_settlement(
        metadata, now, collection, new_collection, max_difficulty,
        allowed_endings=(1, 2, 3, 6), strict_difficulty1=False, allow_configured=True)


def prepare_configured_settlement(metadata, now, collection, new_collection, max_difficulty):
    """Alias for the explicit configured story settlement boundary."""
    return prepare_configured_story_settlement(
        metadata, now, collection, new_collection, max_difficulty)


def claim_battle_treasure(state, revision, item_id, collection, *, mechanism_choices=None, finish_intent=None):
    """Consume the exact battle reward and return its collection effect.

    ``collection`` is the verified current permanent set supplied by the caller;
    its returned addition and these frames must share the candidate's CAS.
    """
    pending = authorize_pending_action(state, 'reward', revision, [item_id])
    payload = pending['payload']
    if (set(payload) != {'candidates', 'new_flags', 'reward_type', 'step_gain', 'drop_type'} or payload['reward_type'] != 'treasure' or
            len(pending['queue']) > 1 or not _collection_valid(collection)):
        raise ValueError('rogue-battle-reward-unsupported')
    item = ITEMS.get(str(item_id))
    if not item or item['type'] != 4:
        raise ValueError('rogue-battle-reward-choices-invalid')
    candidate = deepcopy(state)
    rarity = _treasure_rarity(item_id)
    candidate['treasures'].append({'id': item_id, 'rare': rarity})
    finish_delta = {'adds': [], 'item_rows': [], 'operate_rows': [], 'mutated_heroes': False}
    if pending['queue']:
        follow = pending['queue'][0]
        next_revision = state.get('next_pending_revision')
        if not _uint(next_revision, 2**64 - 2):
            raise ValueError('rogue-battle-reward-invalid')
        if follow['kind'] == 'reward' and _relic_payload_valid(follow['payload']):
            if _is_explicit_arg(mechanism_choices) or _is_explicit_arg(finish_intent):
                raise ValueError('rogue-mechanism-window-invalid')
            candidate['pending']['revision'] = next_revision
            candidate['pending']['payload'] = deepcopy(follow['payload'])
            candidate['pending']['queue'] = []
            candidate['next_pending_revision'] += 1
            validate_pending(candidate)
        elif follow['kind'] == 'event' and _event_queue_entry_valid(follow):
            if _is_explicit_arg(mechanism_choices) or _is_explicit_arg(finish_intent):
                raise ValueError('rogue-mechanism-window-invalid')
            f_payload = follow['payload']
            candidate['pending']['kind'] = 'event'
            candidate['pending']['revision'] = next_revision
            candidate['pending']['payload'] = {'event_id': f_payload['event_id'], 'options': list(f_payload['options'])}
            candidate['pending']['queue'] = deepcopy(pending['queue'][1:])
            candidate['next_pending_revision'] += 1
            ev.record_entered_event(candidate, f_payload['event_id'])
            validate_pending(candidate)
        else:
            raise ValueError('rogue-battle-reward-unsupported')
    else:
        candidate['pending'] = None
        candidate = _finish_or_queue_threshold(
            candidate, payload['step_gain'], mechanism_choices, collection,
            finish_intent=finish_intent, out_delta=finish_delta)
    adds = [item_id] if item_id not in collection else []
    for extra in finish_delta['adds']:
        if extra not in adds:
            adds.append(extra)
    effect = {'collection_add': item_id if item_id not in collection else None, 'requires_outside_frame': True}
    if [i for i in adds if i != item_id]:
        effect['collection_adds'] = adds
    item_rows = [{'opt': 1, 'treasure_list': [{'id': item_id, 'rare': rarity}], 'other_list': []}] + finish_delta['item_rows']
    operate_rows = [{'operate': 1, 'id': item_id, 'is_new': int(item_id not in collection),
                     'rare': rarity, 'source_rare': 0, 'source_type': 1, 'source_item_id': 0}] + finish_delta['operate_rows']
    frames = [(88201, {'result': 0, 'window_opt': candidate['pending'] is None}),
              (88021, {'item_list': item_rows}),
              (88205, {'update_list': operate_rows})]
    snapshot = initialization_notifications({'active': candidate})
    frames.extend([snapshot[1], snapshot[0]])
    eff_delta = effect_list_delta(state.get('effects', []), candidate.get('effects', []))
    if eff_delta:
        frames.append((88017, {'effect_list': eff_delta}))
    if finish_delta['mutated_heroes']:
        frames.append(snapshot[2])
    frames.append((88003, _wire_map_update(candidate)))
    if candidate['pending'] is not None:
        frames.append(snapshot[-1])
    elif candidate['floor_state'] == 1:
        frames.append((88221, {'sign': 1}))
    return candidate, effect, frames


def claim_basic_battle_relic(state, revision, item_id, collection, *, mechanism_choices=None):
    """Apply the source-defined 1310001 gold-rate relic after the final head."""
    pending = authorize_pending_action(state, 'reward', revision, [item_id])
    if (pending['queue'] or not _relic_payload_valid(pending['payload']) or item_id != 1310001 or
            not _basic_state_valid(state) or 1310001 in state['other_items'] or not _collection_valid(collection) or
            type(state.get('attrs')) is not dict or type(state['attrs'].get(19)) is not int or state['attrs'][19] != 1000):
        raise ValueError('rogue-battle-relic-unsupported')
    candidate = deepcopy(state)
    prior_owned = set(state['other_items'])
    candidate['pending'] = None
    candidate['other_items'].append(item_id)
    candidate['attrs'][19] += 300
    sync_effects(candidate)
    candidate = _finish_or_queue_threshold(
        candidate, pending['payload']['step_gain'], mechanism_choices, collection, prior_owned=prior_owned)
    effect = {'collection_add': item_id if item_id not in collection else None, 'requires_outside_frame': True}
    frames = [(88201, {'result': 0, 'window_opt': candidate['pending'] is None}),
              (88021, {'item_list': [{'opt': 1, 'treasure_list': [], 'other_list': [item_id]}]}),
              (88205, {'update_list': [{'operate': 1, 'id': item_id, 'is_new': int(item_id not in collection),
                                         'rare': 1, 'source_rare': 0, 'source_type': 1, 'source_item_id': 0}]})]
    snapshot = initialization_notifications({'active': candidate})
    frames.extend([snapshot[1], snapshot[0], (88003, _wire_map_update(candidate))])
    if candidate['pending'] is not None:
        frames.append(snapshot[-1])
    elif candidate['floor_state'] == 1:
        frames.append((88221, {'sign': 1}))
    return candidate, effect, frames


def claim_battle_relic(state, revision, item_id, collection, *, relic_intent=None,
                       mechanism_choices=None, finish_intent=None):
    """Acquire any pool301 relic from the final relic reward head with deterministic intents."""
    pending = authorize_pending_action(state, 'reward', revision, [item_id])
    if (pending['queue'] or not _relic_payload_valid(pending['payload']) or item_id not in POOL301_ID_SET or
            not _basic_state_valid(state) or item_id in state['other_items'] or not _collection_valid(collection)):
        raise ValueError('rogue-battle-relic-unsupported')
    candidate = deepcopy(state)
    prior_owned = set(state['other_items'])
    candidate['pending'] = None
    adds, extra_items, extra_ops, mutated_heroes = apply_relic_acquisition(
        candidate, item_id, collection, relic_intent=relic_intent)
    finish_delta = {'adds': [], 'item_rows': [], 'operate_rows': [], 'mutated_heroes': False}
    candidate = _finish_or_queue_threshold(
        candidate, pending['payload']['step_gain'], mechanism_choices, collection,
        prior_owned=prior_owned, finish_intent=finish_intent, out_delta=finish_delta)
    for extra in finish_delta['adds']:
        if extra not in adds:
            adds.append(extra)
    rare = ITEMS[str(item_id)]['sub_type'] or 1
    item_rows = [{'opt': 1, 'treasure_list': [], 'other_list': [item_id]}] + extra_items + finish_delta['item_rows']
    operate_rows = [{'operate': 1, 'id': item_id, 'is_new': int(item_id in adds),
                     'rare': rare, 'source_rare': 0, 'source_type': 1, 'source_item_id': 0}] + extra_ops + finish_delta['operate_rows']
    snapshot = initialization_notifications({'active': candidate})
    frames = [(88201, {'result': 0, 'window_opt': candidate['pending'] is None}),
              (88021, {'item_list': item_rows}),
              (88205, {'update_list': operate_rows}),
              snapshot[1], snapshot[0]]
    eff_delta = effect_list_delta(state.get('effects', []), candidate.get('effects', []))
    if eff_delta:
        frames.append((88017, {'effect_list': eff_delta}))
    if mutated_heroes or finish_delta['mutated_heroes']:
        frames.append(snapshot[2])
    frames.append((88003, _wire_map_update(candidate)))
    if candidate['pending'] is not None:
        frames.append(snapshot[-1])
    elif candidate['floor_state'] == 1:
        frames.append((88221, {'sign': 1}))
    effect = {'collection_add': item_id if item_id not in collection else None, 'requires_outside_frame': True}
    if [i for i in adds if i != item_id]:
        effect['collection_adds'] = adds
    return candidate, effect, frames


def settle_disaster_battle(state, step_gain, *, finish_intent=None, mechanism_choices=None, collection=frozenset()):
    """Settle victory of node_type=11 (disaster battle), triggering 13100452 gold wipe on completion."""
    victory = state.get('battle_victory') if isinstance(state, dict) else None
    node = _context(state)
    if (not isinstance(victory, dict) or victory.get('victory') is not True or victory.get('result') != 1 or
            victory.get('policy') != POLICY_VERSION or node['node_type'] != 11 or
            state.get('pending') is not None or state.get('battle_attempt') is not None or
            not _basic_state_valid(state) or not _collection_valid(collection) or
            type(step_gain) is not int or not 10 <= step_gain <= 15):
        raise ValueError('rogue-battle-reward-unsupported')
    identity = victory.get('identity')
    if not isinstance(identity, dict) or any(identity.get(k) != state.get(k) for k in
            ('save_id', 'run_id', 'floor', 'hidden', 'map_id', 'node_id', 'tactic_camp')) or identity.get('stage') != node['param']:
        raise ValueError('rogue-battle-reward-identity-invalid')
    candidate = deepcopy(state)
    gold = _battle_gold_amount(state, 11)
    if not 0 <= state['attrs'][6] <= 2**32 - 1 - gold:
        raise ValueError('rogue-battle-reward-invalid')
    candidate['attrs'][6] += gold
    run_facts.record_gold_gain(candidate, gold)
    _consume_victory_mechanism(candidate)
    healed_ratios, mutated_heal = _apply_post_battle_heal(candidate, victory)
    receipt_key = f"v:{identity['run_id']}:{identity['attempt']}"
    if (candidate.get('effect_runtime') is not None or
            any(has_active_relic(candidate, rid) for rid in (1310015, 1310010, 1310046))):
        apply_battle_victory_effects(
            candidate, receipt_key,
            has_hp_report=bool(victory.get('has_hp_report')),
            healed_ratios=healed_ratios)
    next(n for n in candidate['nodes'] if n['node_id'] == state['node_id'])['state'] = 1
    candidate['battle_victory'] = None
    finish_delta = {'adds': [], 'item_rows': [], 'operate_rows': [], 'mutated_heroes': False}
    candidate = _finish_or_queue_threshold(
        candidate, step_gain, mechanism_choices, collection,
        finish_intent=finish_intent, out_delta=finish_delta)
    snapshot = initialization_notifications({'active': candidate})
    frames = [(88033, {'treasure_num': 0, 'relic_num': 0, 'coin_num': gold}), snapshot[0], snapshot[1]]
    frames.extend(_finish_extra_frames(state, candidate, finish_delta))
    if mutated_heal or finish_delta['mutated_heroes']:
        frames.append(snapshot[2])
    frames.append((88003, _wire_map_update(candidate)))
    if candidate['pending'] is not None:
        frames.append(snapshot[-1])
    elif candidate['floor_state'] == 1:
        frames.append((88221, {'sign': 1}))
    effect = {'coin_num': gold, 'wiped_gold': gold if has_active_relic(state, 1310045) else 0,
              'collection_adds': finish_delta['adds'], 'requires_outside_frame': bool(finish_delta['adds'])}
    return candidate, effect, frames


def open_surprise_room(state, target, *, chosen_relic=None, relic_intent=None,
                       collection=frozenset(), empty_pool_policy='empty_queue'):
    """Open node_type=9 surprise room; trigger 1200004 (1008 [301, 1]) ONLY here, consuming once."""
    selected = check_node_selection(state, target)
    if (not _basic_state_valid(state) or selected.get('node_type') != 9 or
            not _collection_valid(collection) or empty_pool_policy not in ('empty_queue', 'fail')):
        raise ValueError('rogue-surprise-unsupported')
    candidate = deepcopy(state)
    candidate['node_id'] = target
    next(n for n in candidate['nodes'] if n['node_id'] == target)['state'] = 1
    for node in candidate['nodes']:
        if node['node_id'] != target and node.get('col') == selected.get('col') and node.get('state') == 0:
            node['state'] = 2
    apply_room_enter_effects(candidate, target, 9)
    mech_1200004 = candidate['mechanisms'].get('1200004')
    item_rows = []
    operate_rows = []
    adds = []
    mutated_heroes = False
    effect = {'consumed_1200004': False, 'action_1008': None, 'rewarded_relic': None,
              'empty_pool': False, 'empty_pool_policy': empty_pool_policy,
              'collection_adds': [], 'requires_outside_frame': False}
    if mech_1200004 is None:
        if chosen_relic is not None or relic_intent is not None:
            raise ValueError('rogue-surprise-intent-invalid')
    else:
        _expire_mechanism(candidate, 1200004)
        item_rows.append({'opt': 2, 'treasure_list': [], 'other_list': [1200004]})
        operate_rows.append({'operate': 2, 'id': 1200004, 'source_type': 1})
        effect['consumed_1200004'] = True
        effect['action_1008'] = [301, 1]
        eligible = pool301_candidates(candidate['other_items'])
        if not eligible:
            if chosen_relic is not None or empty_pool_policy == 'fail':
                raise ValueError('rogue-mechanism-1200004-pool-empty')
            effect['empty_pool'] = True
        else:
            if type(chosen_relic) is not int or chosen_relic not in eligible:
                raise ValueError('rogue-mechanism-1200004-relic-invalid')
            adds, extra_items, extra_ops, mutated_heroes = apply_relic_acquisition(
                candidate, chosen_relic, collection, relic_intent=relic_intent)
            rare = ITEMS[str(chosen_relic)]['sub_type'] or 1
            item_rows.append({'opt': 1, 'treasure_list': [], 'other_list': [chosen_relic]})
            operate_rows.append({'operate': 1, 'id': chosen_relic, 'is_new': int(chosen_relic in adds),
                                 'rare': rare, 'source_rare': 0, 'source_type': 1, 'source_item_id': 1200004})
            item_rows.extend(extra_items)
            operate_rows.extend(extra_ops)
            effect['rewarded_relic'] = chosen_relic
            effect['collection_adds'] = list(adds)
            effect['requires_outside_frame'] = bool(adds)
    snapshot = initialization_notifications({'active': candidate})
    frames = [(88005, {'result': 0}), (88003, _wire_map_update(candidate)),
              snapshot[0], snapshot[1]]
    if item_rows:
        frames.append((88021, {'item_list': item_rows}))
        frames.append((88205, {'update_list': operate_rows}))
    eff_delta = effect_list_delta(state.get('effects', []), candidate.get('effects', []))
    if eff_delta:
        frames.append((88017, {'effect_list': eff_delta}))
    if mutated_heroes:
        frames.append(snapshot[2])
    return candidate, effect, frames


def finish_surprise_room(state, step_gain, *, mechanism_choices=None, collection=frozenset(),
                         finish_intent=None, prior_owned=None):
    """Finish an opened node_type=9 surprise room cleanly with deterministic deltas."""
    node = next((n for n in state.get('nodes', []) if isinstance(n, dict) and n.get('node_id') == state.get('node_id')), None)
    if not node or node.get('node_type') != 9 or node.get('state') != 1:
        raise ValueError('rogue-surprise-finish-invalid')
    finish_delta = {'adds': [], 'item_rows': [], 'operate_rows': [], 'mutated_heroes': False}
    candidate = _finish_or_queue_threshold(
        state, step_gain, mechanism_choices, collection,
        prior_owned=prior_owned, finish_intent=finish_intent, out_delta=finish_delta)
    snapshot = initialization_notifications({'active': candidate})
    frames = [(88003, _wire_map_update(candidate)),
              snapshot[0], snapshot[1]]
    frames.extend(_finish_extra_frames(state, candidate, finish_delta))
    if finish_delta['mutated_heroes']:
        frames.append(snapshot[2])
    if candidate['pending'] is not None:
        frames.append(snapshot[-1])
    elif candidate['floor_state'] == 1:
        frames.append((88221, {'sign': 1}))
    effect = {'collection_adds': finish_delta['adds'], 'requires_outside_frame': bool(finish_delta['adds'])}
    return candidate, effect, frames


def open_rest_room(state, target, recruit_candidates, step_gain, collection=frozenset()):
    """Enter node_type=6 rest room: trigger 1310012 (+50% heal) / 1310002 and expose 1..attr8 recruit slots."""
    selected = check_node_selection(state, target)
    revision = state.get('next_pending_revision')
    if (not _basic_state_valid(state) or selected.get('node_type') != 6 or not _uint(revision, 2**64 - 2) or
            not _collection_valid(collection) or type(step_gain) is not int or not 10 <= step_gain <= 15 or
            not isinstance(recruit_candidates, list) or not 1 <= len(recruit_candidates) <= 1024 or
            any(not _uint(h, 2**32 - 1) for h in recruit_candidates) or
            len(set(recruit_candidates)) != len(recruit_candidates)):
        raise ValueError('rogue-rest-unsupported')
    squad_ids = {h['hero_id'] for h in state['heroes']}
    if any(h in squad_ids for h in recruit_candidates):
        raise ValueError('rogue-rest-candidates-invalid')
    max_pick = min(len(recruit_candidates), max(1, min(3, state['attrs'].get(8, 1))))
    candidate = deepcopy(state)
    candidate['node_id'] = target
    next(n for n in candidate['nodes'] if n['node_id'] == target)['state'] = 1
    for node in candidate['nodes']:
        if node['node_id'] != target and node.get('col') == selected.get('col') and node.get('state') == 0:
            node['state'] = 2
    _, mutated_heroes = apply_room_enter_effects(candidate, target, 6)
    candidate['next_pending_revision'] += 1
    candidate['pending'] = dict(
        run_id=state['run_id'], floor=state['floor'], hidden=state['hidden'],
        map_id=state['map_id'], node_id=target, kind='recruit', revision=revision,
        payload={'candidates': list(recruit_candidates),
                 'new_flags': [0] * len(recruit_candidates),
                 'max_pick': max_pick, 'step_gain': step_gain},
        queue=[])
    validate_pending(candidate)
    snapshot = initialization_notifications({'active': candidate})
    frames = [(88005, {'result': 0}), (88003, _wire_map_update(candidate)),
              snapshot[0], snapshot[1]]
    if mutated_heroes:
        frames.append(snapshot[2])
    eff_delta = effect_list_delta(state.get('effects', []), candidate.get('effects', []))
    if eff_delta:
        frames.append((88017, {'effect_list': eff_delta}))
    frames.append(snapshot[-1])
    return candidate, {'healed': mutated_heroes, 'max_pick': max_pick}, frames


def recruit_rest_heroes(state, revision, chosen_heroes, *, mechanism_choices=None,
                        collection=frozenset(), finish_intent=None, cross_run_context=None,
                        allow_empty=False):
    """Recruit up to max_pick teammates (or empty when allow_empty=True) at a rest room and trigger 1310041 (1055)."""
    pending = authorize_pending_action(
        state, 'recruit', revision, chosen_heroes, allow_empty_recruit=allow_empty)
    payload = pending['payload']
    node = next((n for n in state['nodes'] if n.get('node_id') == state['node_id']), None)
    if ((pending['queue'] and not _extra_event_queue_valid(pending['queue'])) or
            not node or node.get('node_type') != 6 or node.get('state') != 1 or
            not _basic_state_valid(state) or not _collection_valid(collection) or
            set(payload) != {'candidates', 'new_flags', 'max_pick', 'step_gain'} or
            len(chosen_heroes) > payload['max_pick']):
        raise ValueError('rogue-recruit-unsupported')
    squad_ids = {h['hero_id'] for h in state['heroes']}
    if any(h in squad_ids for h in chosen_heroes):
        raise ValueError('rogue-recruit-duplicate')
    candidate = deepcopy(state)
    for hid in chosen_heroes:
        candidate['heroes'].append({'hero_id': hid, 'temp_id': 0, 'hp_ratio': 10000})
    finish_delta = {'adds': [], 'item_rows': [], 'operate_rows': [], 'mutated_heroes': False}
    bonus_max_hp = apply_recruit_bonus(candidate, len(chosen_heroes))
    if pending['queue']:
        if _is_explicit_arg(mechanism_choices) or _is_explicit_arg(finish_intent):
            raise ValueError('rogue-mechanism-window-invalid')
        next_revision = candidate.get('next_pending_revision')
        if not _uint(next_revision, 2**64 - 2):
            raise ValueError('rogue-recruit-unsupported')
        follow = pending['queue'][0]
        f_eid = follow['payload']['event_id']
        options = ev.resolve_event_options(candidate, f_eid, cross_run_context=cross_run_context)
        candidate['pending'] = dict(
            run_id=state['run_id'], floor=state['floor'], hidden=state['hidden'],
            map_id=state['map_id'], node_id=state['node_id'], kind='event',
            revision=next_revision, payload={'event_id': f_eid, 'options': options},
            queue=deepcopy(pending['queue'][1:]))
        candidate['next_pending_revision'] += 1
        ev.record_entered_event(candidate, f_eid)
        validate_pending(candidate)
    else:
        candidate['pending'] = None
        candidate = _finish_or_queue_threshold(
            candidate, payload['step_gain'], mechanism_choices, collection,
            finish_intent=finish_intent, out_delta=finish_delta)
    snapshot = initialization_notifications({'active': candidate})
    frames = [(88201, {'result': 0, 'window_opt': candidate['pending'] is None}),
              snapshot[2], snapshot[1], snapshot[0]]
    frames.extend(_finish_extra_frames(state, candidate, finish_delta))
    frames.append((88003, _wire_map_update(candidate)))
    if candidate['pending'] is not None:
        frames.append(snapshot[-1])
    elif candidate['floor_state'] == 1:
        frames.append((88221, {'sign': 1}))
    effect = {'recruited': list(chosen_heroes), 'max_hp_bonus': bonus_max_hp,
              'collection_adds': finish_delta['adds'], 'requires_outside_frame': bool(finish_delta['adds'])}
    return candidate, effect, frames



def _finish_or_advance_event_head(state, candidate, exec_delta, *, finish_gain, mechanism_choices,
                                  collection, finish_intent, cross_run_context):
    pending = candidate['pending']
    if pending['queue']:
        if _is_explicit_arg(finish_gain) or _is_explicit_arg(mechanism_choices) or _is_explicit_arg(finish_intent):
            raise ValueError('rogue-event-extra-unsupported')
        following = pending['queue'][0]['payload']
        next_eid = following['event_id']
        options = ev.resolve_event_options(candidate, next_eid, cross_run_context=cross_run_context)
        candidate['pending']['payload'] = {'event_id': next_eid, 'options': options}
        candidate['pending']['queue'] = deepcopy(pending['queue'][1:])
        candidate['pending']['revision'] = candidate['next_pending_revision']
        candidate['next_pending_revision'] += 1
        ev.record_entered_event(candidate, next_eid)
        validate_pending(candidate)
        adds = list(exec_delta['adds'])
        effect = {'collection_adds': adds, 'requires_outside_frame': bool(adds)}
        if 'map_switch_sign' in exec_delta:
            effect['map_switch_sign'] = exec_delta['map_switch_sign']
        if 'worldline_id' in exec_delta:
            effect['worldline_id'] = exec_delta['worldline_id']
        frames = event_notifications(candidate, opening=False, before=state, delta=exec_delta)
        return candidate, effect, frames

    finish_delta = {'adds': [], 'item_rows': [], 'operate_rows': [], 'mutated_heroes': False}
    candidate['pending'] = None
    candidate = _finish_or_queue_threshold(
        candidate, finish_gain, mechanism_choices, collection,
        finish_intent=finish_intent, out_delta=finish_delta,
    )
    adds = list(exec_delta['adds'])
    for extra in finish_delta['adds']:
        if extra not in adds:
            adds.append(extra)
    merged_delta = {
        'item_rows': list(exec_delta['item_rows']) + finish_delta['item_rows'],
        'operate_rows': list(exec_delta['operate_rows']) + finish_delta['operate_rows'],
    }
    for key in ('map_switch_sign', 'worldline_id'):
        if key in exec_delta:
            merged_delta[key] = exec_delta[key]
    effect = {'collection_adds': adds, 'requires_outside_frame': bool(adds)}
    if 'map_switch_sign' in exec_delta:
        effect['map_switch_sign'] = exec_delta['map_switch_sign']
    if 'worldline_id' in exec_delta:
        effect['worldline_id'] = exec_delta['worldline_id']
    frames = event_notifications(candidate, opening=False, before=state, delta=merged_delta)
    return candidate, effect, frames


def _advance_event_option(state, revision, opt_id, *, expected_node_types, event_intent=None,
                          cross_run_context=None, finish_gain=None, mechanism_choices=None,
                          collection=frozenset(), finish_intent=None,
                          recruit_candidates=None, recruit_step_gain=None,
                          follow_event_id=None, rest_mode=False, ending_mode=False,
                          story_mode=False):
    pending = authorize_pending_action(state, 'event_option', revision, opt_id)
    node = next((n for n in state.get('nodes', []) if n.get('node_id') == state.get('node_id')), None)
    if (not node or node.get('node_type') not in expected_node_types or node.get('state') != 1 or
            not _basic_state_valid(state) or not _collection_valid(collection) or
            not _uint(state.get('next_pending_revision'), 2**64 - 2) or
            not _extra_event_queue_valid(pending['queue']) or
            not _event_payload_valid(pending['payload'])):
        raise ValueError('rogue-event-unsupported')

    empty_delta = {'adds': [], 'item_rows': [], 'operate_rows': [], 'mutated_heroes': False}
    if opt_id == 0:
        if any(x is not None for x in (event_intent, recruit_candidates, recruit_step_gain, follow_event_id)):
            raise ValueError('rogue-event-intent-invalid')
        candidate = deepcopy(state)
        return _finish_or_advance_event_head(
            state, candidate, empty_delta,
            finish_gain=finish_gain, mechanism_choices=mechanism_choices,
            collection=collection, finish_intent=finish_intent,
            cross_run_context=cross_run_context,
        )

    status = ev.evaluate_option(state, opt_id, cross_run_context=cross_run_context)
    if status == 'unknown':
        raise ValueError('rogue-cross-run-context-unknown')
    if status is not True:
        raise ValueError('rogue-event-option-locked')
    ev.validate_option_semantics(opt_id, story_mode=story_mode, state=state)

    candidate = deepcopy(state)
    exec_delta = ev.execute_option_effects(
        candidate, opt_id, event_intent=event_intent, collection=collection, source_type=2,
        story_mode=story_mode,
    )
    _restore_configured_technology_effects(state, candidate)

    if rest_mode and opt_id == 500101:
        if (_is_explicit_arg(finish_gain) or _is_explicit_arg(mechanism_choices) or _is_explicit_arg(finish_intent) or
                not isinstance(recruit_candidates, list) or not 1 <= len(recruit_candidates) <= 1024 or
                any(not _uint(h, 2**32 - 1) for h in recruit_candidates) or
                len(set(recruit_candidates)) != len(recruit_candidates) or
                type(recruit_step_gain) is not int or not 10 <= recruit_step_gain <= 15 or
                follow_event_id not in (None, 50011, 50013)):
            raise ValueError('rogue-rest-unsupported')
        squad_ids = {h['hero_id'] for h in candidate['heroes']}
        if any(h in squad_ids for h in recruit_candidates):
            raise ValueError('rogue-rest-candidates-invalid')
        follow_ev = 50011 if follow_event_id is None else follow_event_id
        follow_opts = ev.resolve_event_options(candidate, follow_ev, cross_run_context=cross_run_context)
        max_pick = min(len(recruit_candidates), max(1, min(3, candidate['attrs'].get(8, 1))))
        new_queue = [{'kind': 'event', 'payload': {'event_id': follow_ev, 'options': follow_opts}}] + deepcopy(pending['queue'])
        candidate['pending'] = dict(
            run_id=state['run_id'], floor=state['floor'], hidden=state['hidden'],
            map_id=state['map_id'], node_id=state['node_id'], kind='recruit',
            revision=candidate['next_pending_revision'],
            payload={'candidates': list(recruit_candidates), 'new_flags': [0] * len(recruit_candidates),
                     'max_pick': max_pick, 'step_gain': recruit_step_gain},
            queue=new_queue,
        )
        candidate['next_pending_revision'] += 1
        validate_pending(candidate)
        adds = list(exec_delta['adds'])
        effect = {'collection_adds': adds, 'requires_outside_frame': bool(adds)}
        frames = event_notifications(candidate, opening=False, before=state, delta=exec_delta)
        return candidate, effect, frames

    if rest_mode and opt_id == 500102:
        if follow_event_id not in (None, 50011, 50013):
            raise ValueError('rogue-rest-unsupported')
        jump_id = 50011 if follow_event_id is None else follow_event_id
    elif rest_mode and opt_id in (500111, 500112, 500113, 500131, 500132, 500133):
        jump_id = 50012
    elif ending_mode:
        jump_id = exec_delta['jump_event_id']
        if jump_id == 0 and opt_id == 600101:
            jump_id = 60011
    else:
        jump_id = exec_delta['jump_event_id']
    if story_mode and exec_delta.get('map_switch_sign') is not None:
        jump_id = 0

    if not rest_mode and opt_id in ed.EVENT_BATTLE_OPTIONS:
        if _is_explicit_arg(finish_gain) or _is_explicit_arg(mechanism_choices) or _is_explicit_arg(finish_intent):
            raise ValueError('rogue-event-intent-invalid')
        battle_cfg = ed.EVENT_BATTLE_OPTIONS[opt_id]
        stage = battle_cfg['stage']
        target_node = next(n for n in candidate['nodes'] if n['node_id'] == candidate['node_id'])
        orig_param = target_node['param']
        target_node['param'] = stage
        candidate['pending'] = dict(
            run_id=state['run_id'], floor=state['floor'], hidden=state['hidden'],
            map_id=state['map_id'], node_id=state['node_id'], kind='battle',
            revision=candidate['next_pending_revision'],
            payload={
                'event_id': pending['payload']['event_id'],
                'opt_id': opt_id,
                'stage': stage,
                'original_node_param': orig_param,
                'resume_event_id': jump_id,
                'reward_mode': 'program' if battle_cfg.get('force_relic') else None,
                'step_gain': None,
            },
            queue=deepcopy(pending['queue']),
        )
        candidate['next_pending_revision'] += 1
        validate_pending(candidate)
        adds = list(exec_delta['adds'])
        effect = {'collection_adds': adds, 'requires_outside_frame': bool(adds), 'battle_stage': stage}
        frames = event_notifications(candidate, opening=False, before=state, delta=exec_delta)
        return candidate, effect, frames

    if jump_id > 0:
        if _is_explicit_arg(finish_gain) or _is_explicit_arg(mechanism_choices) or _is_explicit_arg(finish_intent):
            raise ValueError('rogue-event-extra-unsupported')
        next_opts = ev.resolve_event_options(candidate, jump_id, cross_run_context=cross_run_context)
        candidate['pending']['payload'] = {'event_id': jump_id, 'options': next_opts}
        candidate['pending']['revision'] = candidate['next_pending_revision']
        candidate['next_pending_revision'] += 1
        ev.record_entered_event(candidate, jump_id)
        validate_pending(candidate)
        adds = list(exec_delta['adds'])
        effect = {'collection_adds': adds, 'requires_outside_frame': bool(adds)}
        if 'worldline_id' in exec_delta:
            effect['worldline_id'] = exec_delta['worldline_id']
        if 'map_switch_sign' in exec_delta:
            effect['map_switch_sign'] = exec_delta['map_switch_sign']
        frames = event_notifications(candidate, opening=False, before=state, delta=exec_delta)
        return candidate, effect, frames

    return _finish_or_advance_event_head(
        state, candidate, exec_delta,
        finish_gain=finish_gain, mechanism_choices=mechanism_choices,
        collection=collection, finish_intent=finish_intent,
        cross_run_context=cross_run_context,
    )


def _choice_assignment_domain(state, target):
    """Validate selectable or active choice room and derive its allowed root domain."""
    if not isinstance(state, dict) or not _uint(target, 2**32 - 1) or target == 0:
        raise ValueError('rogue-event-assignment-invalid')
    if (not _basic_state_valid(state) or state.get('phase') != 'active' or
            state.get('hidden') is not False or type(state.get('floor')) is not int or
            state['floor'] not in (1, 2, 3) or state.get('map_switch') is not None or
            state.get('battle_attempt') is not None or state.get('battle_victory') is not None):
        raise ValueError('rogue-event-assignment-invalid')
    restored_nodes = _validate_and_restore_stage_overrides(state)
    if restored_nodes is None or not _story_main_map_valid(restored_nodes, state=state):
        raise ValueError('rogue-event-assignment-invalid')
    floor = state['floor']
    key = ev.assignment_node_key(floor, False, target)
    ev_rt = state.get('event_runtime')
    assigned = ev_rt.get('assigned_nodes') if isinstance(ev_rt, dict) and 'assigned_nodes' in ev_rt else None
    entered_set = set(ev_rt.get('entered_events', ())) if isinstance(ev_rt, dict) else set()
    matches = [n for n in state['nodes'] if isinstance(n, dict) and n.get('node_id') == target]
    if len(matches) != 1 or matches[0].get('node_type') != 7:
        raise ValueError('rogue-event-assignment-invalid')
    node = matches[0]
    if state.get('node_id') == target and state.get('pending') is not None:
        pending = validate_pending(state)
        if (node.get('state') != 1 or pending['kind'] not in ('event', 'battle', 'reward') or
                pending['node_id'] != target):
            raise ValueError('rogue-event-assignment-invalid')
        if isinstance(assigned, dict) and key in assigned:
            existing = assigned[key]
        elif pending['kind'] == 'battle':
            existing = pending['payload']['original_node_param']
        else:
            existing = node['param']
        if type(existing) is not int or existing not in ed.CHOICE_EVENT_POOL:
            raise ValueError('rogue-event-assignment-invalid')
        return {'mode': 'active_pending', 'candidates': (existing,), 'key': key}
    selected = check_node_selection(state, target)
    if isinstance(assigned, dict) and key in assigned:
        bound = assigned[key]
        if selected.get('param') != bound or bound not in ed.CHOICE_EVENT_POOL:
            raise ValueError('rogue-event-assignment-invalid')
        return {'mode': 'already_bound', 'candidates': (bound,), 'key': key}
    if isinstance(assigned, dict) and len(assigned) >= ev.MAX_ASSIGNED_NODES:
        raise ValueError('rogue-event-assignment-limit')
    cur = selected.get('param')
    if type(cur) is not int or cur not in ed.CHOICE_EVENT_POOL:
        raise ValueError('rogue-event-assignment-invalid')
    if cur not in entered_set:
        return {'mode': 'bind_current', 'candidates': (cur,), 'key': key}
    unseen = tuple(eid for eid in ed.CHOICE_EVENT_POOL if eid not in entered_set)
    if unseen:
        return {'mode': 'bind_unseen', 'candidates': unseen, 'key': key}
    return {'mode': 'bind_exhausted', 'candidates': ed.CHOICE_EVENT_POOL, 'key': key}


def assign_choice_event(state, target, event_id):
    """Assign and bind a verified choice-event root onto a selectable ``node_type=7`` node."""
    domain = _choice_assignment_domain(state, target)
    if domain['mode'] == 'active_pending':
        raise ValueError('rogue-event-assignment-invalid')
    if type(event_id) is not int or event_id not in ed.CHOICE_EVENT_POOL:
        raise ValueError('rogue-event-assignment-invalid')
    if domain['mode'] == 'already_bound':
        if event_id != domain['candidates'][0]:
            raise ValueError('rogue-event-assignment-reassigned')
        return deepcopy(state)
    if event_id not in domain['candidates']:
        raise ValueError('rogue-event-assignment-invalid')
    candidate = deepcopy(state)
    ev_rt = ev.ensure_event_runtime(candidate)
    assigned = ev_rt.get('assigned_nodes')
    if assigned is None:
        assigned = {}
        ev_rt['assigned_nodes'] = assigned
    assigned[domain['key']] = event_id
    next(n for n in candidate['nodes'] if n['node_id'] == target)['param'] = event_id
    if not _basic_state_valid(candidate):
        raise ValueError('rogue-event-assignment-invalid')
    return candidate


def open_choice_event(state, target, *, extra_event=None, cross_run_context=None):
    """Open any of the 37 reachable choice events (node_type=7), consuming 1200002 onto full 37-pool."""
    selected = check_node_selection(state, target)
    revision = state.get('next_pending_revision')
    event_id = selected.get('param')
    if (not _basic_state_valid(state) or selected.get('node_type') != 7 or
            event_id not in ed.CHOICE_EVENT_POOL or not _uint(revision, 2**64 - 2)):
        raise ValueError('rogue-event-unsupported')
    bonus = state['mechanisms'].get('1200002')
    if bonus is not None:
        if type(extra_event) is not int or extra_event not in ed.CHOICE_EVENT_POOL:
            raise ValueError('rogue-event-extra-unsupported')
    elif extra_event is not None:
        raise ValueError('rogue-event-extra-unsupported')

    candidate = deepcopy(state)
    extra_queue = []
    if bonus is not None:
        extra_opts = ev.resolve_event_options(candidate, extra_event, cross_run_context=cross_run_context)
        extra_queue = [{'kind': 'event', 'payload': {
            'event_id': extra_event, 'options': extra_opts, 'source_acquisition': bonus['acquisition']}}]
        _expire_mechanism(candidate, 1200002)
    candidate['node_id'] = target
    next(n for n in candidate['nodes'] if n['node_id'] == target)['state'] = 1
    for node in candidate['nodes']:
        if node['node_id'] != target and node.get('col') == selected.get('col') and node.get('state') == 0:
            node['state'] = 2
    apply_room_enter_effects(candidate, target, 7)
    ev.record_entered_event(candidate, event_id)
    options = ev.resolve_event_options(candidate, event_id, cross_run_context=cross_run_context)
    candidate['next_pending_revision'] += 1
    candidate['pending'] = dict(
        run_id=state['run_id'], floor=state['floor'], hidden=state['hidden'],
        map_id=state['map_id'], node_id=target, kind='event', revision=revision,
        payload={'event_id': event_id, 'options': options}, queue=extra_queue,
    )
    validate_pending(candidate)
    frames = event_notifications(candidate, opening=True, before=state)
    return candidate, {'event_id': event_id, 'extra_event': extra_event}, frames


def choose_choice_event(state, revision, opt_id, *, event_intent=None, cross_run_context=None,
                        finish_gain=None, mechanism_choices=None, collection=frozenset(), finish_intent=None):
    """Advance/resolve any reachable choice event branch or promote queued 1200002 heads."""
    node = next((n for n in state.get('nodes', []) if n.get('node_id') == state.get('node_id')), None)
    if not node or node.get('param') not in ed.CHOICE_EVENT_POOL:
        raise ValueError('rogue-event-unsupported')
    return _advance_event_option(
        state, revision, opt_id,
        expected_node_types=(7,),
        event_intent=event_intent, cross_run_context=cross_run_context,
        finish_gain=finish_gain, mechanism_choices=mechanism_choices,
        collection=collection, finish_intent=finish_intent,
    )


def resolve_event_battle(state, *, choices=None, collection=frozenset(), mechanism_choices=None,
                         finish_gain=None, finish_intent=None, cross_run_context=None):
    """Consume a verified event-battle victory, restore node param, and route reward/resume/queue/finish."""
    node = _context(state)
    pending_in = validate_pending(state) if isinstance(state, dict) and state.get('pending') is not None else None
    victory = state.get('battle_victory') if isinstance(state, dict) else None
    if (pending_in is None or pending_in['kind'] != 'battle' or
            not _event_battle_payload_valid(pending_in['payload']) or
            not isinstance(victory, dict) or victory.get('victory') is not True or
            victory.get('result') != 1 or victory.get('policy') != POLICY_VERSION or
            state.get('battle_attempt') is not None or not _basic_state_valid(state) or
            not _collection_valid(collection)):
        raise ValueError('rogue-event-battle-unsupported')
    identity = victory.get('identity')
    if (not isinstance(identity, dict) or
            any(identity.get(k) != state.get(k) for k in
                ('save_id', 'run_id', 'floor', 'hidden', 'map_id', 'node_id', 'tactic_camp')) or
            identity.get('stage') != node['param'] or
            identity.get('pending_revision') != pending_in['revision']):
        raise ValueError('rogue-event-battle-identity-invalid')
    revision_next = state.get('next_pending_revision')
    if not _uint(revision_next, 2**64 - 2):
        raise ValueError('rogue-event-battle-invalid')

    b_payload = pending_in['payload']
    candidate = deepcopy(state)
    _consume_victory_mechanism(candidate)
    _consume_silenced_node_override(candidate, node['node_id'])
    healed_ratios, _ = _apply_post_battle_heal(candidate, victory)
    receipt_key = f"v:{identity['run_id']}:{identity['attempt']}"
    if (candidate.get('effect_runtime') is not None or
            any(has_active_relic(candidate, rid) for rid in (1310015, 1310010, 1310046, 1310017))):
        apply_battle_victory_effects(
            candidate, receipt_key,
            has_hp_report=bool(victory.get('has_hp_report')),
            healed_ratios=healed_ratios,
        )
    target_node = next(n for n in candidate['nodes'] if n['node_id'] == state['node_id'])
    target_node['param'] = b_payload['original_node_param']
    candidate['battle_victory'] = None

    finish_delta = {'adds': [], 'item_rows': [], 'operate_rows': [], 'mutated_heroes': False}
    outer_queue = deepcopy(pending_in['queue'])
    if b_payload['reward_mode'] == 'program':
        if _is_explicit_arg(mechanism_choices) or _is_explicit_arg(finish_intent):
            raise ValueError('rogue-battle-reward-unsupported')
        if not _is_run_decisions(finish_gain) and (type(finish_gain) is not int or not 10 <= finish_gain <= 15):
            raise ValueError('rogue-battle-reward-unsupported')
        drop_cnt = max(1, candidate['attrs'].get(10, 3))
        if (not isinstance(choices, list) or len(choices) != drop_cnt or
                any(not _uint(item, 2**32 - 1) for item in choices) or len(set(choices)) != drop_cnt):
            raise ValueError('rogue-battle-reward-choices-invalid')
        owned = {item['id'] for item in candidate['treasures']}
        cfgs = [ITEMS.get(str(item)) for item in choices]
        if any(not isinstance(cfg, dict) or cfg['type'] != 4 or item in owned for cfg, item in zip(cfgs, choices)):
            raise ValueError('rogue-battle-reward-choices-invalid')
        resolved_gain = finish_gain.step_gain() if _is_run_decisions(finish_gain) else finish_gain
        candidate['pending'] = dict(
            run_id=state['run_id'], floor=state['floor'], hidden=state['hidden'],
            map_id=state['map_id'], node_id=state['node_id'], kind='reward',
            revision=revision_next,
            payload={'candidates': list(choices), 'new_flags': [int(item not in collection) for item in choices],
                     'reward_type': 'treasure', 'step_gain': resolved_gain, 'drop_type': 1},
            queue=outer_queue,
        )
        candidate['next_pending_revision'] += 1
        validate_pending(candidate)
    elif b_payload['resume_event_id'] > 0:
        if choices is not None or _is_explicit_arg(finish_gain) or _is_explicit_arg(mechanism_choices) or _is_explicit_arg(finish_intent):
            raise ValueError('rogue-event-battle-unsupported')
        res_eid = b_payload['resume_event_id']
        res_opts = ev.resolve_event_options(candidate, res_eid, cross_run_context=cross_run_context)
        candidate['pending'] = dict(
            run_id=state['run_id'], floor=state['floor'], hidden=state['hidden'],
            map_id=state['map_id'], node_id=state['node_id'], kind='event',
            revision=revision_next,
            payload={'event_id': res_eid, 'options': res_opts},
            queue=outer_queue,
        )
        candidate['next_pending_revision'] += 1
        ev.record_entered_event(candidate, res_eid)
        validate_pending(candidate)
    elif outer_queue:
        if choices is not None or _is_explicit_arg(finish_gain) or _is_explicit_arg(mechanism_choices) or _is_explicit_arg(finish_intent):
            raise ValueError('rogue-event-extra-unsupported')
        next_eid = outer_queue[0]['payload']['event_id']
        next_opts = ev.resolve_event_options(candidate, next_eid, cross_run_context=cross_run_context)
        candidate['pending'] = dict(
            run_id=state['run_id'], floor=state['floor'], hidden=state['hidden'],
            map_id=state['map_id'], node_id=state['node_id'], kind='event',
            revision=revision_next,
            payload={'event_id': next_eid, 'options': next_opts},
            queue=outer_queue[1:],
        )
        candidate['next_pending_revision'] += 1
        ev.record_entered_event(candidate, next_eid)
        validate_pending(candidate)
    else:
        if choices is not None:
            raise ValueError('rogue-event-battle-unsupported')
        candidate['pending'] = None
        candidate = _finish_or_queue_threshold(
            candidate, finish_gain, mechanism_choices, collection,
            finish_intent=finish_intent, out_delta=finish_delta,
        )

    snapshot = initialization_notifications({'active': candidate})
    frames = [(88003, _wire_map_update(candidate)),
              snapshot[1], snapshot[0]]
    frames.extend(_finish_extra_frames(state, candidate, finish_delta))
    if candidate.get('heroes') != state.get('heroes'):
        frames.append(snapshot[2])
    if candidate['pending'] is not None:
        frames.append(snapshot[-1])
    else:
        if candidate['floor_state'] == 1:
            frames.append((88221, {'sign': 1}))
        frames.append((88023, {'event_id': 0, 'opt_list': [], 'trigger_type': 0}))
    effect = {'collection_adds': finish_delta['adds'], 'requires_outside_frame': bool(finish_delta['adds'])}
    return candidate, effect, frames


def open_surprise_event(state, target, *, chosen_relic=None, relic_intent=None,
                        collection=frozenset(), empty_pool_policy='empty_queue', cross_run_context=None):
    """Open surprise room 40010/40020 (node_type=9), triggering 1200004 and event dialog 88023."""
    selected = check_node_selection(state, target)
    revision = state.get('next_pending_revision')
    event_id = selected.get('param')
    floor_surprise = FLOOR_ROOMS.get(f"900{state.get('floor')}", {}).get('params', ())
    if (not _basic_state_valid(state) or selected.get('node_type') != 9 or
            event_id not in floor_surprise or event_id not in ed.EVENTS or
            not _collection_valid(collection) or empty_pool_policy not in ('empty_queue', 'fail') or
            not _uint(revision, 2**64 - 2)):
        raise ValueError('rogue-surprise-unsupported')
    candidate = deepcopy(state)
    candidate['node_id'] = target
    next(n for n in candidate['nodes'] if n['node_id'] == target)['state'] = 1
    for node in candidate['nodes']:
        if node['node_id'] != target and node.get('col') == selected.get('col') and node.get('state') == 0:
            node['state'] = 2
    apply_room_enter_effects(candidate, target, 9)
    mech_1200004 = candidate['mechanisms'].get('1200004')
    item_rows = []
    operate_rows = []
    adds = []
    mutated_heroes = False
    effect = {'consumed_1200004': False, 'action_1008': None, 'rewarded_relic': None,
              'empty_pool': False, 'empty_pool_policy': empty_pool_policy,
              'collection_adds': [], 'requires_outside_frame': False, 'event_id': event_id}
    if mech_1200004 is None:
        if chosen_relic is not None or relic_intent is not None:
            raise ValueError('rogue-surprise-intent-invalid')
    else:
        _expire_mechanism(candidate, 1200004)
        item_rows.append({'opt': 2, 'treasure_list': [], 'other_list': [1200004]})
        operate_rows.append({'operate': 2, 'id': 1200004, 'source_type': 1})
        effect['consumed_1200004'] = True
        effect['action_1008'] = [301, 1]
        eligible = pool301_candidates(candidate['other_items'])
        if not eligible:
            if chosen_relic is not None or empty_pool_policy == 'fail':
                raise ValueError('rogue-mechanism-1200004-pool-empty')
            effect['empty_pool'] = True
        else:
            if type(chosen_relic) is not int or chosen_relic not in eligible:
                raise ValueError('rogue-mechanism-1200004-relic-invalid')
            adds, extra_items, extra_ops, mutated_heroes = apply_relic_acquisition(
                candidate, chosen_relic, collection, relic_intent=relic_intent,
            )
            rare = ITEMS[str(chosen_relic)]['sub_type'] or 1
            item_rows.append({'opt': 1, 'treasure_list': [], 'other_list': [chosen_relic]})
            operate_rows.append({'operate': 1, 'id': chosen_relic, 'is_new': int(chosen_relic in adds),
                                 'rare': rare, 'source_rare': 0, 'source_type': 1, 'source_item_id': 1200004})
            item_rows.extend(extra_items)
            operate_rows.extend(extra_ops)
            effect['rewarded_relic'] = chosen_relic
            effect['collection_adds'] = list(adds)
            effect['requires_outside_frame'] = bool(adds)
    ev.record_entered_event(candidate, event_id)
    options = ev.resolve_event_options(candidate, event_id, cross_run_context=cross_run_context)
    candidate['next_pending_revision'] += 1
    candidate['pending'] = dict(
        run_id=state['run_id'], floor=state['floor'], hidden=state['hidden'],
        map_id=state['map_id'], node_id=target, kind='event', revision=revision,
        payload={'event_id': event_id, 'options': options}, queue=[],
    )
    validate_pending(candidate)
    snapshot = initialization_notifications({'active': candidate})
    frames = [(88005, {'result': 0}), (88003, _wire_map_update(candidate)),
              snapshot[0], snapshot[1]]
    if item_rows:
        frames.append((88021, {'item_list': item_rows}))
        frames.append((88205, {'update_list': operate_rows}))
    eff_delta = effect_list_delta(state.get('effects', []), candidate.get('effects', []))
    if eff_delta:
        frames.append((88017, {'effect_list': eff_delta}))
    if mutated_heroes:
        frames.append(snapshot[2])
    frames.append(snapshot[-1])
    return candidate, effect, frames


def choose_surprise_event(state, revision, opt_id, *, event_intent=None, cross_run_context=None,
                          finish_gain=None, mechanism_choices=None, collection=frozenset(), finish_intent=None):
    """Choose option on opened floor surprise room event or confirm exit."""
    node = next((n for n in state.get('nodes', []) if n.get('node_id') == state.get('node_id')), None)
    floor_surprise = FLOOR_ROOMS.get(f"900{state.get('floor')}", {}).get('params', ())
    if not node or node.get('param') not in floor_surprise or node.get('param') not in ed.EVENTS:
        raise ValueError('rogue-surprise-unsupported')
    return _advance_event_option(
        state, revision, opt_id,
        expected_node_types=(9,),
        event_intent=event_intent, cross_run_context=cross_run_context,
        finish_gain=finish_gain, mechanism_choices=mechanism_choices,
        collection=collection, finish_intent=finish_intent,
    )


def open_rest_event(state, target, *, cross_run_context=None):
    """Enter rest room (node_type=6, event 50010..50013) as interactive safe-house event."""
    selected = check_node_selection(state, target)
    revision = state.get('next_pending_revision')
    event_id = selected.get('param')
    if (not _basic_state_valid(state) or selected.get('node_type') != 6 or
            event_id not in (50010, 50011, 50012, 50013) or not _uint(revision, 2**64 - 2)):
        raise ValueError('rogue-rest-unsupported')
    candidate = deepcopy(state)
    candidate['node_id'] = target
    next(n for n in candidate['nodes'] if n['node_id'] == target)['state'] = 1
    for node in candidate['nodes']:
        if node['node_id'] != target and node.get('col') == selected.get('col') and node.get('state') == 0:
            node['state'] = 2
    apply_room_enter_effects(candidate, target, 6)
    ev.record_entered_event(candidate, event_id)
    options = ev.resolve_event_options(candidate, event_id, cross_run_context=cross_run_context)
    candidate['next_pending_revision'] += 1
    candidate['pending'] = dict(
        run_id=state['run_id'], floor=state['floor'], hidden=state['hidden'],
        map_id=state['map_id'], node_id=target, kind='event', revision=revision,
        payload={'event_id': event_id, 'options': options}, queue=[],
    )
    validate_pending(candidate)
    frames = event_notifications(candidate, opening=True, before=state)
    return candidate, {'event_id': event_id}, frames


def choose_rest_event(state, revision, opt_id, *, event_intent=None, recruit_candidates=None,
                      recruit_step_gain=None, follow_event_id=None, cross_run_context=None,
                      finish_gain=None, mechanism_choices=None, collection=frozenset(), finish_intent=None):
    """Advance rest room 50010 -> recruit (500101) / sub-event 50011/50013 -> 50012 -> finish."""
    node = next((n for n in state.get('nodes', []) if n.get('node_id') == state.get('node_id')), None)
    if not node or node.get('param') not in (50010, 50011, 50012, 50013):
        raise ValueError('rogue-rest-unsupported')
    return _advance_event_option(
        state, revision, opt_id,
        expected_node_types=(6,),
        event_intent=event_intent, cross_run_context=cross_run_context,
        finish_gain=finish_gain, mechanism_choices=mechanism_choices,
        collection=collection, finish_intent=finish_intent,
        recruit_candidates=recruit_candidates, recruit_step_gain=recruit_step_gain,
        follow_event_id=follow_event_id, rest_mode=True,
    )


def open_ending_event(state, target, *, cross_run_context=None):
    """Open floor-3 ending plot event 60010 with exact local/cross-run gating."""
    selected = check_node_selection(state, target)
    revision = state.get('next_pending_revision')
    if (state.get('floor') != 3 or selected.get('node_id') != 603 or selected.get('node_type') != 8 or
            selected.get('param') != 60010 or state.get('ending_id') is not None or
            not _basic_state_valid(state) or not _uint(revision, 2**64 - 2)):
        raise ValueError('rogue-ending-event-unsupported')
    candidate = deepcopy(state)
    candidate['node_id'] = target
    next(n for n in candidate['nodes'] if n['node_id'] == target)['state'] = 1
    for node in candidate['nodes']:
        if node['node_id'] != target and node.get('col') == selected.get('col') and node.get('state') == 0:
            node['state'] = 2
    apply_room_enter_effects(candidate, target, 8)
    ev.record_entered_event(candidate, 60010)
    options = ev.resolve_event_options(candidate, 60010, cross_run_context=cross_run_context)
    candidate['next_pending_revision'] += 1
    candidate['pending'] = dict(
        run_id=state['run_id'], floor=state['floor'], hidden=state['hidden'],
        map_id=state['map_id'], node_id=target, kind='event', revision=revision,
        payload={'event_id': 60010, 'options': options}, queue=[],
    )
    validate_pending(candidate)
    frames = event_notifications(candidate, opening=True, before=state)
    return candidate, {'event_id': 60010, 'options': options}, frames


def choose_ending_event(state, revision, opt_id, *, cross_run_context=None, finish_gain=None,
                        mechanism_choices=None, collection=frozenset(), finish_intent=None):
    """Execute verified default Ending 1 option 600101 -> 60011 -> finish; fail closed on non-default endings."""
    node = next((n for n in state.get('nodes', []) if n.get('node_id') == state.get('node_id')), None)
    if (state.get('floor') != 3 or not node or node.get('node_id') != 603 or
            node.get('node_type') != 8 or node.get('param') != 60010):
        raise ValueError('rogue-ending-event-unsupported')
    return _advance_event_option(
        state, revision, opt_id,
        expected_node_types=(8,),
        cross_run_context=cross_run_context,
        finish_gain=finish_gain, mechanism_choices=mechanism_choices,
        collection=collection, finish_intent=finish_intent,
        ending_mode=True,
    )


def _story_event_owner(state):
    pending = state.get('pending') if isinstance(state, dict) else None
    payload = pending.get('payload') if isinstance(pending, dict) else None
    node = next((n for n in state.get('nodes', [])
                 if isinstance(n, dict) and n.get('node_id') == state.get('node_id')),
                None) if isinstance(state, dict) else None
    event_id = payload.get('event_id') if isinstance(payload, dict) else None
    if (not isinstance(pending, dict) or pending.get('kind') != 'event' or node is None or
            node.get('node_type') != 8 or node.get('state') != 1):
        return None
    if (state.get('floor') == 2 and state.get('hidden') is False and
            node.get('node_id') == 403 and node.get('param') == 60020 and
            event_id in (60020, 60021, 60022, 60023, 60024)):
        return 'main'
    if (state.get('floor') == 2 and state.get('hidden') is True and
            node.get('node_id', 0) >= 900001 and node.get('param') == 60030 and
            event_id in (60030, 60040, 60041, 60042, 60050, 60051, 60052, 60053)):
        return 'relay'
    if (state.get('floor') == 3 and state.get('hidden') is False and
            node.get('node_id') == 603 and node.get('param') == 60010 and
            event_id in (60010, 60011, 60012, 60013, 60014)):
        return 'ending'
    return None


def open_story_event(state, target, *, cross_run_context=None):
    """Open only the floor-2 60020/60030 story room or floor-3 60010 ending."""
    selected = check_node_selection(state, target)
    revision = state.get('next_pending_revision') if isinstance(state, dict) else None
    if not _basic_state_valid(state) or not _uint(revision, 2**64 - 2):
        raise ValueError('rogue-story-event-unsupported')
    if (state.get('floor') == 2 and state.get('hidden') is False and
            state.get('other_nodes', []) == [] and target == 403 and
            selected.get('node_type') == 8 and selected.get('param') == 60020 and
            _story_main_map_valid(state.get('nodes'), state=state)):
        event_id = 60020
    elif (state.get('floor') == 2 and state.get('hidden') is True and
          _story_relay_node_valid(state.get('nodes')) and
          _story_main_map_valid(state.get('other_nodes'), state=state) and
          target == state.get('nodes', [{}])[0].get('node_id') and
          selected.get('node_type') == 8 and selected.get('param') == 60030):
        event_id = 60030
    elif (state.get('floor') == 3 and state.get('hidden') is False and
          state.get('other_nodes', []) == [] and target == 603 and
          selected.get('node_type') == 8 and selected.get('param') == 60010 and
          state.get('ending_id') is None):
        event_id = 60010
    else:
        raise ValueError('rogue-story-event-unsupported')
    candidate = deepcopy(state)
    candidate['node_id'] = target
    next(node for node in candidate['nodes'] if node['node_id'] == target)['state'] = 1
    for node in candidate['nodes']:
        if node['node_id'] != target and node.get('col') == selected.get('col') and node.get('state') == 0:
            node['state'] = 2
    apply_room_enter_effects(candidate, target, 8)
    ev.record_entered_event(candidate, event_id)
    options = ev.resolve_event_options(candidate, event_id, cross_run_context=cross_run_context)
    candidate['next_pending_revision'] += 1
    candidate['pending'] = dict(
        run_id=state['run_id'], floor=state['floor'], hidden=state['hidden'],
        map_id=state['map_id'], node_id=target, kind='event', revision=revision,
        payload={'event_id': event_id, 'options': options}, queue=[],
    )
    validate_pending(candidate)
    return candidate, {'event_id': event_id, 'options': options}, event_notifications(
        candidate, opening=True, before=state)


def choose_story_event(state, revision, opt_id, *, event_intent=None, cross_run_context=None,
                       finish_gain=None, mechanism_choices=None, collection=frozenset(), finish_intent=None):
    """Resolve one owned story event head; server-only effects stay opt-in."""
    if not _basic_state_valid(state) or _story_event_owner(state) is None:
        raise ValueError('rogue-story-event-unsupported')
    return _advance_event_option(
        state, revision, opt_id, expected_node_types=(8,),
        event_intent=event_intent, cross_run_context=cross_run_context,
        finish_gain=finish_gain, mechanism_choices=mechanism_choices,
        collection=collection, finish_intent=finish_intent, story_mode=True)


def switch_story_map(state, sign):
    """Consume a bound 88008 sign 2/3 only after its exact source room is done."""
    if (not isinstance(state, dict) or type(sign) is not int or sign not in (2, 3) or
            not _basic_state_valid(state) or state.get('map_switch') is None or
            state.get('map_switch', {}).get('sign') != sign or state.get('floor') != 2 or
            state.get('node_id') != 0 or state.get('pending') is not None or
            state.get('battle_attempt') is not None or state.get('battle_victory') is not None or
            state.get('floor_state') != 0 or not _uint(state.get('map_id'), 2**32 - 2)):
        raise ValueError('rogue-story-map-switch-invalid')
    marker = state['map_switch']
    candidate = deepcopy(state)
    if sign == 2:
        source = next((node for node in state['nodes'] if node.get('node_id') == 403), None)
        all_ids = [node['node_id'] for layer in (state['nodes'], state.get('other_nodes', [])) for node in layer]
        relay_id = max([900000] + all_ids) + 1
        if (state.get('hidden') is not False or state.get('other_nodes') != [] or
                source is None or source.get('state') != 3 or source.get('param') != 60020 or
                relay_id > 2**32 - 1):
            raise ValueError('rogue-story-map-switch-invalid')
        candidate['other_nodes'] = deepcopy(state['nodes'])
        candidate['nodes'] = [dict(node_id=relay_id, col=1, row=3, node_type=8,
                                    state=0, param=60030, next_id_list=[])]
        candidate['hidden'] = True
    else:
        relay = state.get('nodes')
        main = state.get('other_nodes')
        if (state.get('hidden') is not True or not _story_relay_node_valid(relay) or
                relay[0].get('state') != 3 or not _story_main_map_valid(main, state=state) or
                next(node for node in main if node['node_id'] == 403).get('state') != 3):
            raise ValueError('rogue-story-map-switch-invalid')
        candidate['nodes'] = deepcopy(main)
        candidate['other_nodes'] = deepcopy(relay)
        candidate['hidden'] = False
    candidate['map_id'] += 1
    candidate['node_id'] = 0
    candidate['map_switch'] = None
    snapshot = initialization_notifications({'active': candidate})
    frames = [snapshot[0], (88009, {'result': 0}), *snapshot[1:]]
    return candidate, {'map_switch_sign': sign, 'source_node_id': marker['source_node_id']}, frames
