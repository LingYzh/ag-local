"""Closed configured-run admission and detached cold rendering.

The existing reducers remain the single source of transition semantics. This
module checks their bounded current snapshot; it cannot prove a live battle
session owns a bid, and never writes a recovery mutation.
"""
from copy import deepcopy
from hashlib import sha256
import json

from . import h09_rogueteam as engine
from . import h09_rogueteam_event_data as events
from . import h09_rogueteam_pool301 as relics
from . import h09_rogueteam_tactic_bag as tactics
from . import h09_rogueteam_rules as engine_rules

BASE_FIELDS = frozenset((
    'save_id', 'run_id', 'phase', 'template_id', 'difficulty', 'floor', 'floor_state',
    'hidden', 'map_id', 'node_id', 'nodes', 'other_nodes', 'map_switch', 'next_attempt',
    'battle_attempt', 'battle_victory', 'pending', 'next_pending_revision',
    'tactic_camp', 'tactic_energy', 'single_cast_max', 'ending_id', 'final_battle',
    'started_at', 'unlocked_tech', 'mechanisms', 'next_mechanism', 'room_passed_count',
    'battle_passed_count', 'mech_total', 'heroes', 'treasures', 'other_items', 'effects', 'attrs',
))
OPTIONAL_FIELDS = frozenset(('run_config', 'exempted_nodes', 'effect_runtime', 'event_runtime'))
NODE_FIELDS = frozenset(('node_id', 'col', 'row', 'node_type', 'state', 'param', 'next_id_list'))
_EVIDENCE_FIELDS = frozenset(('policy', 'identity', 'result', 'records', 'victory'))


def _fail(code):
    raise ValueError('rogue-active-' + code)


def _uint(value, maximum=0xffffffff, *, positive=False):
    return type(value) is int and int(positive) <= value <= maximum


def _same(left, right):
    return json.dumps(left, sort_keys=True, separators=(',', ':'), allow_nan=False) == \
        json.dumps(right, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _validate_nodes(state):
    layers = (state['nodes'], state['other_nodes'])
    seen = set()
    for layer in layers:
        if type(layer) is not list or len(layer) not in (0, 1, 14):
            _fail('map-invalid')
        for node in layer:
            if (type(node) is not dict or set(node) != NODE_FIELDS
                    or any(not _uint(node[key], positive=key in ('node_id', 'col', 'row'))
                           for key in NODE_FIELDS - {'next_id_list'})
                    or node['state'] not in (0, 1, 2, 3)
                    or node['node_type'] not in (1, 2, 3, 4, 5, 6, 7, 8, 9, 11)
                    or type(node['next_id_list']) is not list
                    or any(not _uint(ident, positive=True) for ident in node['next_id_list'])
                    or len(set(node['next_id_list'])) != len(node['next_id_list'])
                    or node['node_id'] in seen):
                _fail('node-invalid')
            seen.add(node['node_id'])
        if len(layer) == 1:
            if not engine._story_relay_node_valid(layer):
                _fail('relay-invalid')
        elif len(layer) == 14:
            # Modern configured snapshots use the exact floor catalog even
            # before their first choice assignment. The legacy pure core keeps
            # a broader floor1 reader; it is not this persisted V2 admission.
            restored = (engine._validate_and_restore_stage_overrides(state)
                        if layer is state['nodes'] else layer)
            if restored is None or not engine._story_main_map_valid(restored, state=state):
                _fail('floor-map-invalid')
            # Rebuild adjacency independently of mutable stage decorations.
            choices = []
            for column, rows in enumerate(engine.FLOOR_LAYOUT, 1):
                for _row in rows:
                    kind = (1 if column == 1 else 2 if column == 2 else
                            (4 if state['floor'] == 3 else 3) if column == 7 else
                            8 if state['floor'] == 3 and column == 6 else
                            8 if state['floor'] == 2 and column == 4 and _row == 3 else
                            6 if column == 6 else 1)
                    room = {1: 1000 + state['floor'], 2: 2000 + state['floor'],
                            3: 3000 + state['floor'], 4: 4003, 6: 6001,
                            8: 8001 if state['floor'] == 3 else 8002}[kind]
                    choices.append({'node_type': kind,
                                    'param': engine.FLOOR_ROOMS[str(room)]['params'][0]})
            expected = engine.floor_intent(state['floor'], choices)['nodes']
            for node, shape in zip(layer, expected):
                if any(node[key] != shape[key] for key in ('node_id', 'col', 'row', 'next_id_list')):
                    _fail('topology-invalid')
                kind, param = node['node_type'], node['param']
                override = (state.get('effect_runtime') or {}).get('silenced_nodes', {}).get(str(node['node_id']))
                pending = state['pending']
                if (layer is state['nodes'] and type(pending) is dict and pending.get('kind') == 'battle'
                        and node['node_id'] == state['node_id']):
                    param = pending['payload']['original_node_param']
                elif override is not None:
                    if (layer is not state['nodes'] or node['node_id'] != state['node_id']
                            or kind != override['original_node_type'] or param != override['effective_stage']):
                        _fail('stage-override-invalid')
                    param = override['original_stage']
                if kind in (1, 2, 3):
                    room = {1: 1000, 2: 2000, 3: 3000}[kind] + state['floor']
                    legal = engine.FLOOR_ROOMS[str(room)]['params']
                elif kind == 4:
                    legal = (engine._STORY_ENDING_STAGES.get(state['ending_id']),) if state['ending_id'] else engine.FLOOR_ROOMS['4003']['params']
                elif kind == 5:
                    legal = (0,)
                elif kind == 6:
                    legal = engine.FLOOR_ROOMS['6001']['params']
                elif kind == 7:
                    legal = events.CHOICE_EVENT_POOL
                elif kind == 8:
                    legal = (60020,) if state['floor'] == 2 else (60010,) if state['floor'] == 3 else ()
                elif kind == 9:
                    legal = engine.FLOOR_ROOMS[str(9000 + state['floor'])]['params']
                else:
                    legal = tuple(stage for node_type, stage in engine.BATTLE_STAGE_TYPES if node_type == 11)
                if param not in legal:
                    _fail('stage-invalid')
    if state['node_id'] and state['node_id'] not in {node['node_id'] for node in state['nodes']}:
        _fail('selected-node-invalid')


def _validate_evidence(state, evidence, *, final=False):
    if (type(evidence) is not dict or not _EVIDENCE_FIELDS <= set(evidence)
            or set(evidence) - _EVIDENCE_FIELDS - {'has_hp_report', 'resurrect_used'}
            or type(evidence['policy']) is not str or evidence['policy'] != engine.POLICY_VERSION
            or type(evidence['result']) is not int or evidence['result'] != 1
            or evidence['victory'] is not True or type(evidence['records']) is not dict
            or any(type(key) is not int or key not in (80, 88)
                   or not _uint(value, engine.MAX_VALUE) for key, value in evidence['records'].items())
            or ('has_hp_report' in evidence and evidence['has_hp_report'] is not True)
            or ('resurrect_used' in evidence and not _uint(evidence['resurrect_used'], positive=True))):
        _fail('victory-invalid')
    view = deepcopy(state)
    if type(evidence['identity']) is not dict or 'team' not in evidence['identity']:
        _fail('victory-team-missing')
    if final:
        view.update(phase='active', node_id=703)
        next(node for node in view['nodes'] if node['node_id'] == 703)['state'] = 0
    engine._validate_partial_battle_identity(view, evidence['identity'], completed=True)


def _validate(state):
    if (type(state) is not dict or not BASE_FIELDS <= set(state)
            or set(state) - BASE_FIELDS - OPTIONAL_FIELDS or 'run_config' not in state
            or not engine._save_id(state['save_id'])
            or type(state['phase']) is not str or state['phase'] not in ('active', 'ending_plot', 'ready_settle')
            or type(state['hidden']) is not bool
            or type(state['template_id']) is not int or state['template_id'] != 100001):
        _fail('shape-invalid')
    raw = json.dumps(state, ensure_ascii=True, allow_nan=False, separators=(',', ':')).encode('ascii')
    if len(raw) > 1024 * 1024:
        _fail('size-invalid')
    for name in ('run_id', 'next_attempt', 'next_pending_revision', 'next_mechanism'):
        if not _uint(state[name], (1 << 64) - 1, positive=True):
            _fail('counter-invalid')
    for name in ('map_id', 'started_at'):
        if not _uint(state[name], positive=True):
            _fail('counter-invalid')
    for name in ('node_id', 'room_passed_count', 'battle_passed_count', 'mech_total'):
        if not _uint(state[name]):
            _fail('counter-invalid')
    if (type(state['difficulty']) is not int or not 1 <= state['difficulty'] <= 4
            or type(state['floor']) is not int or not 1 <= state['floor'] <= 3
            or type(state['floor_state']) is not int or state['floor_state'] not in (0, 1)
            or not _uint(state['single_cast_max'], engine.MAX_VALUE)
            or (state['ending_id'] is not None and
                (type(state['ending_id']) is not int or state['ending_id'] not in (1, 2, 3, 6)))
            or type(state['attrs']) is not dict
            or any(type(key) is not int or not 1 <= key <= 32 or type(value) is not int
                   or not -engine.MAX_VALUE <= value <= 0xffffffff for key, value in state['attrs'].items())):
        _fail('scalar-invalid')
    if not engine._basic_state_valid(state):
        _fail('core-invalid')
    tactics.validate_bag(state)
    config = state['run_config']
    _nodes, expected = engine._configuration_snapshot(state['unlocked_tech'], state['difficulty'],
        config['maximum_difficulty'], config['attrs']['3'], config['optional_affix_ids'])
    if not _same(config, expected):
        _fail('configuration-invalid')
    _validate_nodes(state)
    pending = state['pending']
    if pending is not None:
        engine.validate_pending(state)
        if pending['revision'] != state['next_pending_revision'] - 1:
            _fail('pending-generation-invalid')
    if state['battle_attempt'] is not None:
        if state['battle_victory'] is not None or state['phase'] != 'active':
            _fail('attempt-phase-invalid')
        if type(state['battle_attempt']) is not dict or 'team' not in state['battle_attempt']:
            _fail('attempt-team-missing')
        engine._validate_partial_battle_identity(state, state['battle_attempt'], completed=False)
    if state['battle_victory'] is not None:
        if state['phase'] != 'active' or state['battle_attempt'] is not None:
            _fail('victory-phase-invalid')
        _validate_evidence(state, state['battle_victory'])
    if state['phase'] == 'active':
        if state['final_battle'] is not None:
            _fail('final-phase-invalid')
    else:
        if not engine._story_ending_state_valid(state):
            _fail('ending-invalid')
        _validate_evidence(state, state['final_battle'], final=True)
    runtime = state.get('event_runtime')
    if runtime is not None:
        for name, allowed in (('chosen_options', events.EVENT_OPTIONS), ('entered_events', events.EVENTS)):
            rows = runtime[name]
            if len(rows) > len(allowed) or len(set(rows)) != len(rows) or any(ident not in allowed for ident in rows):
                _fail('event-history-invalid')
        for key, deltas in runtime['relic_deltas'].items():
            if int(key) not in engine.ev.ALL_RELIC_IDS or any(not 1 <= int(attr) <= 32 for attr in deltas):
                _fail('event-delta-invalid')
    # Rendering validates each existing closed pending payload/queue using its
    # original reducer renderer. Neither lease nor fact is discarded in state.
    view = deepcopy(state)
    view['battle_attempt'] = None
    view['battle_victory'] = None
    engine.initialization_notifications({'active': view})


def validate_active(state):
    """Validate a configured snapshot without mutation; return None."""
    try:
        _validate(state)
    except (TypeError, KeyError, AttributeError, RecursionError, OverflowError) as exc:
        raise ValueError('rogue-active-malformed') from exc


def cold_render_metadata(metadata):
    """Return a detached renderer view; never consume a lost process lease."""
    if type(metadata) is not dict or 'active' not in metadata:
        _fail('metadata-invalid')
    candidate = deepcopy(metadata)
    if candidate['active'] is not None:
        validate_active(candidate['active'])
        if candidate['active']['battle_victory'] is not None:
            _fail('unpublished-victory-cannot-render')
        candidate['active']['battle_attempt'] = None
    return candidate


RULES_DOCUMENT = {
    'version': 1, 'kind': 'rogueteam-active-admission',
    'required': sorted(BASE_FIELDS | {'run_config'}), 'optional': sorted(OPTIONAL_FIELDS - {'run_config'}),
    'closed': 'current configured run only; native exact topology/catalog/scalars and core pending renderers',
    'engine_rules_sha256': engine_rules.RULES_SHA256,
    'floor_admission': 'modern V2 validates all three exact floor catalogs before and after assignment; only exact current-node bindings normalize runtime roots',
    'lease': 'exact save/run/floor/map/node/stage/latest attempt/pending generation/team; outer session proves bid owner',
    'cold': 'detached attempt removal only; preserve next_attempt/HP/pending/revision; no victory erasure',
    'tactic': 'native six type5 bag IDs match selected camp; zero camp has zero energy',
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
    separators=(',', ':')).encode('ascii')).hexdigest()
