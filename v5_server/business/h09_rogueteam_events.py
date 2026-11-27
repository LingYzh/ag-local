"""Pure event, condition, effect, and pool302/303 engine for RogueTeam (p88).

All tables are sourced from frozen h09_rogueteam_event_data; all random choices
must be pre-fixed by the caller in ``event_intent`` before invoking any state
transition. Replay, cold initialization, and notification rendering execute
zero randomness.

Cross-run condition types 201/202/204 implement strict tri-state evaluation
(True / False / 'unknown') against caller-supplied trusted ``cross_run_context``.
Missing or unverified context returns 'unknown' and fails closed before state
mutation; explicit empty/zero context returns genuine False.
"""
from copy import deepcopy
from random import Random

from . import h09_rogueteam_event_data as ed
from . import h09_rogueteam_pool301 as p301
from . import h09_rogueteam_run_facts as run_facts
from .h09_rogueteam_rules import (
    FLOOR_LAYOUT,
    ITEMS,
    OPTION_MISSING_EFFECT_RELIC_BINDINGS,
    POOL303_ACQUISITION_CHAIN,
    UNSUPPORTED_MISSING_JUMP_OPTION_IDS,
)

MAX_VALUE = p301.MAX_VALUE
ALL_RELIC_IDS = p301.POOL301_ID_SET | ed.POOL302_ID_SET | ed.POOL303_ID_SET
DEFAULT_EVENT_BATTLE_STAGE = 4101101
MAX_ASSIGNED_NODES = 42
CHOICE_NODE_SLOTS_BY_FLOOR = {
    floor: frozenset(
        column * 100 + row
        for column, rows in enumerate(FLOOR_LAYOUT, 1)
        if column not in (1, 2, 6, 7)
        for row in rows
        if not (floor == 2 and column == 4 and row == 3)
    )
    for floor in (1, 2, 3)
}
_ATTR_NONNEG_DEFAULT = frozenset((1, 6, 7, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20))
_DEFAULT_EFFECT_TIME = p301.PERMANENT_LEFT_TIME
_STORY_ENDING_IDS = {600101: 1, 600102: 2, 600103: 3, 600104: 6}
_STORY_ENDING_ROOMS = {600101: 4001, 600102: 4002, 600103: 4003, 600104: 4004}
_STORY_ACTION6_RELICS = {6004211: 1330003, 6005211: 1330003, 6005311: 1330003}
_STORY_RELAY_RETURN_OPTIONS = {600421: 60042, 600521: 60052, 600531: 60053}
_STORY_MAIN_EVENTS = frozenset((60020, 60021, 60022, 60023, 60024))
_STORY_RELAY_EVENTS = frozenset((60030, 60040, 60041, 60042, 60050, 60051, 60052, 60053))
_STORY_ENDING_EVENTS = frozenset((60010, 60011, 60012, 60013, 60014))


def pool302_candidates(owned_other_items):
    """Return sorted unowned IDs eligible for pool302 negative relic draw."""
    owned = set(owned_other_items)
    return [iid for iid in ed.POOL302_IDS if iid not in owned]


def sample_pool302_relic(owned_other_items, *, rng=None):
    """Caller-side uniform sampling over unowned pool302 negative relics."""
    eligible = pool302_candidates(owned_other_items)
    if not eligible:
        return None
    picker = rng if rng is not None else Random()
    return picker.choice(eligible)


def action_15_pool_candidates(pool_id, owned_other_items):
    """Return sorted unowned relic IDs eligible for event action 15 pools."""
    owned = set(owned_other_items)
    if pool_id == 301:
        return p301.pool301_candidates(owned)
    if pool_id == 314:
        return pool302_candidates(owned)
    fixed = {315: (1310056,), 316: (1310025,), 317: (1310021,)}.get(pool_id)
    if fixed is None:
        raise ValueError(f'rogue-event-relic-pool-unsupported:{pool_id}')
    return [iid for iid in fixed if iid not in owned]


def relic_candidates_by_subtype(other_items, sub_types):
    """Return owned type=3 relic IDs matching ``sub_types`` in ownership order."""
    wanted = set(sub_types)
    out = []
    for iid in other_items:
        cfg = ITEMS.get(str(iid))
        if cfg and cfg['type'] == 3 and cfg['sub_type'] in wanted:
            out.append(iid)
    return out


def discardable_treasure_ids(treasures, min_rare, max_rare):
    """Return owned type=4 treasure IDs matching inclusive rarity bounds."""
    out = []
    for entry in treasures:
        cfg = ITEMS.get(str(entry['id']))
        if cfg and cfg['type'] == 4 and min_rare <= entry['rare'] <= max_rare:
            out.append(entry['id'])
    return out


def manual_discard_effect(option_id):
    """Only a discard-first option can pause before applying its effects."""
    option = ed.EVENT_OPTIONS.get(option_id)
    if option is None or not option['effect_ids']:
        return None
    ident = option['effect_ids'][0]
    effect = ed.EFFECTS.get(ident)
    if effect is not None and effect['action'] in (9, 10):
        return ident
    return None


def manual_discard_candidates(state, effect_id):
    effect = ed.EFFECTS[effect_id]
    params = effect['params']
    if effect['action'] == 9:
        low, high, count = params
        return discardable_treasure_ids(state['treasures'], low, high), count
    if effect['action'] == 10:
        return relic_candidates_by_subtype(state['other_items'], params), 1
    raise ValueError('rogue-event-discard-effect-invalid')


def sync_all_effects(state):
    """Project pool301 effects while keeping valid unmasked pool302/303 rows."""
    p301.ensure_runtime(state)
    before = list(state.get('effects', []))
    p301.sync_effects(state)
    known = {e['effect_id']: e for e in before if e['effect_id'] not in p301.POOL301_EFFECTS}
    existing_ids = {e['effect_id'] for e in state['effects']}
    owned = set(state.get('other_items', []))
    for iid in state.get('other_items', []):
        if iid not in ed.POOL302_ID_SET and iid not in ed.POOL303_ID_SET:
            continue
        effect_map = ed.POOL302_EFFECTS if iid in ed.POOL302_ID_SET else ed.POOL303_EFFECTS
        for eid, eff in sorted(effect_map.items()):
            if eid // 10 != iid:
                continue
            if eff['action'] not in (1004, 1052):
                continue
            if eid in existing_ids:
                continue
            if eid in known:
                state['effects'].append(dict(known[eid]))
            else:
                state['effects'].append({
                    'effect_id': eid,
                    'source_type': 2,
                    'source_id': iid,
                    'calc_value': 0,
                    'moment_time': 0,
                    'left_time': _DEFAULT_EFFECT_TIME,
                    'trigger_cd': 0,
                })
            existing_ids.add(eid)
    state['effects'] = [
        e for e in state['effects']
        if e['effect_id'] in p301.POOL301_EFFECTS
        or e.get('source_id') in owned
        or (e['effect_id'] // 10) in owned
    ]
    return state['effects']


def _apply_signed_attr_mod(state, attr_id, op, is_rate, val, *, record_delta=None):
    """Apply signed attribute mod faithfully, respecting attr caps and floors."""
    attrs = state['attrs']
    cur = attrs.get(attr_id, 0)
    if op == 0:
        delta = val - cur
        new_val = val
    elif op == 1:
        delta = (cur * val) // 1000 if is_rate == 1 else val
        if attr_id == 6 and delta > 0 and not p301._allow_gold_gain(state):
            delta = 0
        new_val = cur + delta
    else:
        raise ValueError(f'rogue-attr-op-unsupported:{op}')

    if attr_id == 4:
        max_revive = attrs.get(5, 2)
        new_val = max(0, min(max_revive, new_val))
    elif attr_id == 23:
        new_val = max(1, new_val)
    elif attr_id == 2:
        # 1320001 uses signed delta [1, 2, 0, -3]; preserve exact signed value.
        if abs(new_val) > MAX_VALUE:
            raise ValueError('rogue-effect-attr-overflow')
    elif attr_id in _ATTR_NONNEG_DEFAULT:
        new_val = max(0, new_val)
    elif new_val < 0:
        raise ValueError('rogue-effect-attr-overflow')

    if new_val > MAX_VALUE:
        raise ValueError('rogue-effect-attr-overflow')
    actual_delta = new_val - cur
    if attr_id == 6 and actual_delta > 0:
        run_facts.record_gold_gain(state, actual_delta)
    attrs[attr_id] = new_val
    if attr_id == 1 and actual_delta > 0:
        state['mech_total'] = state.get('mech_total', 0) + actual_delta
    if record_delta is not None:
        record_delta[str(attr_id)] = record_delta.get(str(attr_id), 0) + actual_delta
    return actual_delta


def assignment_node_key(floor, hidden, node_id):
    """Return canonical ``floor:hidden:node_id`` key for a main-map choice room."""
    if (type(floor) is not int or floor not in (1, 2, 3) or type(hidden) is not bool or hidden is not False or
            type(node_id) is not int or node_id not in CHOICE_NODE_SLOTS_BY_FLOOR[floor]):
        raise ValueError('rogue-event-assignment-invalid')
    return f'{floor}:{int(hidden)}:{node_id}'


def parse_assignment_node_key(key):
    """Parse strict ``floor:hidden:node_id`` canonical key or return ``None``."""
    if type(key) is not str:
        return None
    parts = key.split(':')
    if len(parts) != 3 or any(not p or not p.isascii() or not p.isdigit() for p in parts):
        return None
    fl, hid, nid = int(parts[0]), int(parts[1]), int(parts[2])
    if (parts[0] != str(fl) or parts[1] != str(hid) or parts[2] != str(nid) or
            fl not in (1, 2, 3) or hid not in (0, 1) or not 1 <= nid <= 2**32 - 1):
        return None
    return fl, hid, nid


def ensure_event_runtime(state):
    """Lazily initialize clean event history & reversible delta tracker on ``state``."""
    ev_rt = state.get('event_runtime')
    if ev_rt is None:
        ev_rt = {
            'chosen_options': [],
            'entered_events': [],
            'relic_deltas': {},
        }
        state['event_runtime'] = ev_rt
    return ev_rt


def event_runtime_valid(state):
    """Validate optional ``state['event_runtime']`` payload."""
    ev_rt = state.get('event_runtime')
    if ev_rt is None:
        return True
    required = {'chosen_options', 'entered_events', 'relic_deltas'}
    if not isinstance(ev_rt, dict) or not required <= set(ev_rt) or set(ev_rt) - (required | {'assigned_nodes'}):
        return False
    chosen = ev_rt.get('chosen_options')
    entered = ev_rt.get('entered_events')
    deltas = ev_rt.get('relic_deltas')
    if not isinstance(chosen, list) or any(type(x) is not int or x <= 0 for x in chosen):
        return False
    if not isinstance(entered, list) or any(type(x) is not int or x <= 0 for x in entered):
        return False
    if not isinstance(deltas, dict):
        return False
    for k_rel, mapping in deltas.items():
        if not isinstance(k_rel, str) or not k_rel.isdigit() or not isinstance(mapping, dict):
            return False
        if any(not isinstance(ka, str) or not ka.isdigit() or type(v) is not int or abs(v) > MAX_VALUE
               for ka, v in mapping.items()):
            return False
    if 'assigned_nodes' in ev_rt:
        assigned = ev_rt['assigned_nodes']
        if type(assigned) is not dict or len(assigned) > MAX_ASSIGNED_NODES:
            return False
        cur_floor = state.get('floor')
        has_floor = type(cur_floor) is int and cur_floor in (1, 2, 3)
        for key, val in assigned.items():
            parsed = parse_assignment_node_key(key)
            if parsed is None:
                return False
            fl, hid, nid = parsed
            if hid != 0 or nid not in CHOICE_NODE_SLOTS_BY_FLOOR[fl]:
                return False
            if has_floor and fl > cur_floor:
                return False
            if type(val) is not int or val not in ed.CHOICE_EVENT_POOL:
                return False
    return True


def record_entered_event(state, event_id):
    """Record ``event_id`` in ``event_runtime['entered_events']`` for cond 103."""
    ev_rt = ensure_event_runtime(state)
    if event_id not in ev_rt['entered_events']:
        ev_rt['entered_events'].append(event_id)


def apply_negative_relic_acquisition(state, iid, collection=frozenset(), *, prior_owned=None):
    """Acquire a pool302 relic (1320001..1320006), applying moment=2 passives & affixes."""
    if iid not in ed.POOL302_ID_SET:
        raise ValueError(f'rogue-pool302-relic-invalid:{iid}')
    p301.ensure_runtime(state)
    ev_rt = ensure_event_runtime(state)
    op_log = []
    if prior_owned is None:
        prior_owned = set(state['other_items'])
    is_new = 0 if iid in set(collection) or iid in prior_owned else 1
    if iid in state['other_items']:
        return op_log
    state['other_items'].append(iid)
    op_log.append({
        'operate': 1, 'id': iid, 'is_new': is_new, 'rare': 1,
        'source_rare': 0, 'source_type': 3, 'source_item_id': 0,
    })
    deltas = ev_rt['relic_deltas'].setdefault(str(iid), {})
    for eid, eff in sorted(ed.POOL302_EFFECTS.items()):
        if eid // 10 != iid:
            continue
        if eff['action'] == 1001 and eff['moment'] == 2:
            op, attr_id, is_rate, val = eff['params']
            _apply_signed_attr_mod(state, attr_id, op, is_rate, val, record_delta=deltas)
        elif eff['action'] not in (1004, 1052):
            raise ValueError(f'rogue-pool302-action-unsupported:{eff["action"]}')
    sync_all_effects(state)
    return op_log


def _pool303_chain_target(iid):
    """Return the verified APC-local pool303 acquisition child, if configured."""
    chain = POOL303_ACQUISITION_CHAIN.get(iid)
    if chain is None:
        return None
    effect_id, child_id = chain
    effect = ed.POOL303_EFFECTS.get(effect_id)
    if (effect is None or effect_id // 10 != iid or effect['action'] != 1006 or
            effect.get('params') != [child_id]):
        raise ValueError(f'rogue-pool303-chain-invalid:{iid}')
    return child_id


def _apply_pool303_relic_acquisition(state, iid, collection, *, source_type=2):
    """Acquire a configured pool303 item and its verified local acquisition child."""
    if iid not in ed.POOL303_ID_SET:
        raise ValueError(f'rogue-pool303-relic-invalid:{iid}')
    if iid in state.get('other_items', []):
        return [], [], []

    known = set(collection)
    adds = []
    item_rows = []
    operate_rows = []

    def add_one(relic_id):
        if relic_id in state['other_items']:
            return
        state['other_items'].append(relic_id)
        is_new = relic_id not in known
        if is_new:
            adds.append(relic_id)
            known.add(relic_id)
        item_rows.append({'opt': 1, 'treasure_list': [], 'other_list': [relic_id]})
        operate_rows.append({
            'operate': 1, 'id': relic_id, 'is_new': int(is_new), 'rare': 1,
            'source_rare': 0, 'source_type': source_type, 'source_item_id': 0,
        })

    add_one(iid)
    child_id = _pool303_chain_target(iid)
    if child_id is not None:
        add_one(child_id)
    sync_all_effects(state)
    return adds, item_rows, operate_rows


def apply_any_relic_acquisition(state, iid, collection=frozenset(), *, relic_intent=None, prior_owned=None, source_type=2):
    """Acquire a pool301/302/303 relic and return (adds, item_rows, operate_rows, mutated_heroes)."""
    if iid in p301.POOL301_ID_SET:
        adds, item_rows, operate_rows, mutated_heroes = p301.apply_relic_acquisition(
            state, iid, collection, relic_intent=relic_intent,
        )
        sync_all_effects(state)
        rare = ITEMS[str(iid)]['sub_type'] or 1
        outer_item = {'opt': 1, 'treasure_list': [], 'other_list': [iid]}
        outer_op = {
            'operate': 1, 'id': iid, 'is_new': int(iid in adds),
            'rare': rare, 'source_rare': 0, 'source_type': source_type, 'source_item_id': 0,
        }
        return adds, [outer_item] + item_rows, [outer_op] + operate_rows, mutated_heroes
    if iid in ed.POOL302_ID_SET:
        op_log = apply_negative_relic_acquisition(state, iid, collection, prior_owned=prior_owned)
        adds = [iid] if any(row.get('is_new') == 1 for row in op_log) else []
        item_rows = [{'opt': 1, 'treasure_list': [], 'other_list': [iid]}] if op_log else []
        for row in op_log:
            row['source_type'] = source_type
        return adds, item_rows, op_log, False
    if iid in ed.POOL303_ID_SET:
        adds, item_rows, operate_rows = _apply_pool303_relic_acquisition(
            state, iid, collection, source_type=source_type,
        )
        return adds, item_rows, operate_rows, False
    raise ValueError(f'rogue-relic-acquire-unsupported:{iid}')


def remove_owned_relic(state, iid):
    """Remove an owned pool301/pool302 relic and reverse recorded reversible passive attr deltas."""
    if iid not in state.get('other_items', []):
        raise ValueError(f'rogue-relic-not-owned:{iid}')
    cfg = ITEMS.get(str(iid))
    if not cfg or cfg['type'] != 3:
        raise ValueError(f'rogue-relic-remove-invalid:{iid}')
    rt = p301.ensure_runtime(state)
    ev_rt = ensure_event_runtime(state)
    state['other_items'] = [x for x in state['other_items'] if x != iid]
    if iid in rt.get('expired_items', []):
        rt['expired_items'] = [x for x in rt['expired_items'] if x != iid]

    recorded = ev_rt['relic_deltas'].pop(str(iid), None)
    if recorded is not None:
        for k_attr, delta in recorded.items():
            attr_id = int(k_attr)
            if delta:
                _apply_signed_attr_mod(state, attr_id, 1, 0, -delta)
    elif iid in p301.POOL301_ID_SET:
        for eff in p301.ITEM_EFFECTS.get(iid, ()):
            if eff['action'] == 1001 and eff['moment'] == 2 and eff['params'][0] == 1 and eff['params'][2] == 0:
                _, attr_id, _, val = eff['params']
                _apply_signed_attr_mod(state, attr_id, 1, 0, -val)
    state['effects'] = [
        e for e in state.get('effects', [])
        if e.get('source_id') != iid and (e['effect_id'] // 10) != iid
    ]
    sync_all_effects(state)
    return {'operate': 2, 'id': iid, 'rare': 1, 'source_type': 3}


def _valid_int_map(mapping, min_key, max_key):
    if not isinstance(mapping, dict):
        return False
    return all(
        type(k) is int and min_key <= k <= max_key and type(v) is int and 0 <= v <= MAX_VALUE
        for k, v in mapping.items()
    )


def _eval_cross_run_condition(state, ctype, params, cross_run_context):
    """Evaluate 201/202/204/203 against verified cross_run_context or return 'unknown'."""
    if cross_run_context is None or not isinstance(cross_run_context, dict):
        return 'unknown'
    if cross_run_context.get('save_id') != state.get('save_id'):
        return 'unknown'
    if ctype == 201:
        diffs = cross_run_context.get('difficulty_clears')
        if not _valid_int_map(diffs, 1, 4):
            return 'unknown'
        return diffs.get(params[0], 0) >= params[1]
    if ctype == 202:
        ends = cross_run_context.get('ending_clears')
        if not _valid_int_map(ends, 1, 6):
            return 'unknown'
        return ends.get(params[0], 0) >= params[1]
    if ctype == 204:
        tech = cross_run_context.get('unlocked_tech')
        if tech is None or not isinstance(tech, (list, tuple, set, frozenset)):
            return 'unknown'
        if any(type(x) is not int or x <= 0 for x in tech):
            return 'unknown'
        return params[0] in set(tech)
    if ctype == 203:
        tut = cross_run_context.get('tutorial_completed')
        if type(tut) is not bool:
            return 'unknown'
        return tut
    raise ValueError(f'rogue-condition-unsupported:{ctype}')


def evaluate_condition(state, cond_id, *, cross_run_context=None):
    """Evaluate condition ``cond_id`` as True, False, or 'unknown'."""
    cond = ed.CONDITIONS.get(cond_id)
    if cond is None:
        raise ValueError(f'rogue-condition-missing:{cond_id}')
    ctype = cond['type']
    params = cond['params']
    if ctype in (201, 202, 203, 204):
        return _eval_cross_run_condition(state, ctype, params, cross_run_context)

    rt = state.get('effect_runtime') if isinstance(state.get('effect_runtime'), dict) else {}
    ev_rt = state.get('event_runtime') if isinstance(state.get('event_runtime'), dict) else {}
    attrs = state.get('attrs', {})
    treasures = state.get('treasures', [])
    other_items = state.get('other_items', [])
    owned_tr = {t['id'] for t in treasures}

    if ctype == 101:
        camp, need = params[0], params[1]
        if camp == 0:
            return len(treasures) >= need
        prefixes = (f'1410{camp}', f'1420{camp}')
        return sum(1 for t in treasures if str(t['id']).startswith(prefixes)) >= need
    if ctype == 102:
        return params[0] in set(ev_rt.get('chosen_options', []))
    if ctype == 103:
        return params[0] in set(ev_rt.get('entered_events', []))
    if ctype == 104:
        ntype, need = params[0], params[1]
        nodes = {n['node_id']: n for n in state.get('nodes', [])}
        done_ids = set(rt.get('completed_nodes', [])) | {
            n['node_id'] for n in state.get('nodes', []) if n.get('state') == 3
        }
        return sum(1 for nid in done_ids if nodes.get(nid, {}).get('node_type') == ntype) >= need
    if ctype == 105:
        camp = state.get('tactic_camp', 0)
        return camp > 0 and camp in params
    if ctype == 106:
        return attrs.get(params[0], 0) >= params[1]
    if ctype == 107:
        sub_type, need = params[0], params[1]
        wanted = (1, 2) if sub_type == 99 else (sub_type,)
        return len(relic_candidates_by_subtype(other_items, wanted)) >= need
    if ctype == 108:
        target = params[0]
        mechs = state.get('mechanisms', {})
        return target in other_items or str(target) in mechs
    if ctype in (109, 113):
        return any(iid in owned_tr for iid in params)
    if ctype == 110:
        cur_id, max_id = params[0], params[1]
        return attrs.get(cur_id, 0) < attrs.get(max_id, 0)
    if ctype == 111:
        return bool(p301.upgradeable_treasure_ids(treasures))
    if ctype == 112:
        rare, need = params[0], params[1]
        return sum(1 for t in treasures if t.get('rare') == rare) >= need
    if ctype == 114:
        cur = next((n for n in state.get('nodes', []) if n.get('node_id') == state.get('node_id')), None)
        return cur is not None and cur.get('col', 0) >= params[0]
    if ctype == 115:
        min_hp, hero_ids = params[0], set(params[1:])
        return any(h.get('hero_id') in hero_ids and h.get('hp_ratio', 0) > min_hp for h in state.get('heroes', []))
    if ctype == 205:
        if params[0] == 1:
            return max(state.get('mech_total', 0), attrs.get(1, 0)) >= params[1]
        return attrs.get(params[0], 0) >= params[1]
    raise ValueError(f'rogue-condition-unsupported:{ctype}')


def evaluate_option(state, opt_id, *, cross_run_context=None):
    """Evaluate all conditions on ``opt_id`` -> True, False, or 'unknown'."""
    opt = ed.EVENT_OPTIONS.get(opt_id)
    if opt is None:
        raise ValueError(f'rogue-event-option-missing:{opt_id}')
    all_true = True
    for cid in opt['condition_list']:
        res = evaluate_condition(state, cid, cross_run_context=cross_run_context)
        if res == 'unknown':
            return 'unknown'
        if res is False:
            all_true = False
    return all_true


def resolve_event_options(state, event_id, *, cross_run_context=None):
    """Return selectable/visible option list for ``event_id``, failing closed on unknown hidden gates."""
    ev = ed.EVENTS.get(event_id)
    if ev is None:
        raise ValueError(f'rogue-event-missing:{event_id}')
    visible = []
    for opt_id in ev['option_list']:
        opt = ed.EVENT_OPTIONS.get(opt_id)
        if opt is None:
            raise ValueError(f'rogue-event-option-missing:{opt_id}')
        if opt['hide_flag']:
            status = evaluate_option(state, opt_id, cross_run_context=cross_run_context)
            if status == 'unknown':
                raise ValueError('rogue-cross-run-context-unknown')
            if status is True and opt_id not in UNSUPPORTED_MISSING_JUMP_OPTION_IDS:
                visible.append(opt_id)
        elif opt_id not in UNSUPPORTED_MISSING_JUMP_OPTION_IDS:
            visible.append(opt_id)
    if event_id == 30015 and not visible and any(
            opt_id in UNSUPPORTED_MISSING_JUMP_OPTION_IDS for opt_id in ev['option_list']):
        raise ValueError('rogue-event-unsupported')
    return visible


def build_event_sc88023(event_id, options, *, trigger_type=None):
    """Construct verified p88_pb.sc_88023 push dictionary with preview items when configured."""
    opt_list = []
    for oid in options:
        entry = {'opt_id': oid}
        previews = ed.OPTION_ITEM_PREVIEWS.get(oid)
        if previews:
            entry['item_id_list'] = [dict(item) for item in previews]
        opt_list.append(entry)
    msg = {'event_id': event_id, 'opt_list': opt_list}
    if trigger_type is not None:
        msg['trigger_type'] = trigger_type
    return msg


def effective_jump_event_id(opt_id):
    """Return config jump_event_id if positive, else verified APC EVENT_OPTION_JUMPS target."""
    opt = ed.EVENT_OPTIONS[opt_id]
    if opt['jump_event_id']:
        return opt['jump_event_id']
    return ed.EVENT_OPTION_JUMPS.get(opt_id, 0)


def _story_option_context(state, opt_id):
    """Return the owner kind for one explicitly supported story event option."""
    if not isinstance(state, dict) or type(state.get('hidden')) is not bool:
        raise ValueError('rogue-story-option-unsupported')
    pending = state.get('pending')
    if (not isinstance(pending, dict) or pending.get('kind') != 'event' or
            not isinstance(pending.get('payload'), dict) or
            opt_id not in pending['payload'].get('options', [])):
        raise ValueError('rogue-story-option-unsupported')
    event_id = pending['payload'].get('event_id')
    node = next((n for n in state.get('nodes', [])
                 if isinstance(n, dict) and n.get('node_id') == state.get('node_id')), None)
    if node is None or node.get('state') != 1 or node.get('node_type') != 8:
        raise ValueError('rogue-story-option-unsupported')
    if (state.get('floor') == 2 and state.get('hidden') is False and
            node.get('node_id') == 403 and node.get('param') == 60020 and
            event_id in _STORY_MAIN_EVENTS):
        return 'main'
    if (state.get('floor') == 2 and state.get('hidden') is True and
            node.get('param') == 60030 and node.get('node_id', 0) >= 900001 and
            event_id in _STORY_RELAY_EVENTS):
        return 'relay'
    if (state.get('floor') == 3 and state.get('hidden') is False and
            node.get('node_id') == 603 and node.get('param') == 60010 and
            event_id in _STORY_ENDING_EVENTS):
        return 'ending'
    raise ValueError('rogue-story-option-unsupported')


def validate_option_semantics(opt_id, *, story_mode=False, state=None):
    """Build the shared, validated option view from frozen data and APC local rules."""
    if type(story_mode) is not bool:
        raise ValueError('rogue-event-story-mode-invalid')
    raw_opt = ed.EVENT_OPTIONS.get(opt_id)
    if raw_opt is None:
        raise ValueError(f'rogue-event-option-missing:{opt_id}')

    jump_id = effective_jump_event_id(opt_id)
    if jump_id != 0 and jump_id not in ed.EVENTS:
        raise ValueError(f'rogue-event-jump-missing:{jump_id}')

    binding = OPTION_MISSING_EFFECT_RELIC_BINDINGS.get(opt_id)
    if binding is not None:
        missing_eid, relic_id = binding
        if ed.OPTION_ITEM_PREVIEWS.get(opt_id) != [{'id': relic_id, 'rare': 1}]:
            raise ValueError(f'rogue-event-binding-preview-invalid:{opt_id}')

    story_context = _story_option_context(state, opt_id) if story_mode else None
    effect_ids = []
    steps = []
    binding_used = False
    for eid in raw_opt['effect_ids']:
        eff = ed.EFFECTS.get(eid)
        if eff is None:
            if binding is None or eid != binding[0] or binding_used:
                raise ValueError(f'rogue-event-effect-missing:{eid}')
            steps.append(('relic', binding[1]))
            binding_used = True
            continue
        action = eff['action']
        params = eff['params']
        if action == 6:
            target = params[0] if len(params) == 1 else None
            if (not story_mode or story_context != 'relay' or
                    _STORY_ACTION6_RELICS.get(eid) != target or target not in ed.POOL303_ID_SET):
                raise ValueError(f'rogue-event-action-unsupported:{action}')
            steps.append(('relic', target))
            continue
        if action == 19:
            if (not story_mode or story_context != 'main' or opt_id != 600221 or
                    eid != 6002211 or params != [1] or jump_id != 60030):
                raise ValueError(f'rogue-event-action-unsupported:{action}')
        elif action == 20:
            if (not story_mode or story_context != 'relay' or
                    _STORY_RELAY_RETURN_OPTIONS.get(opt_id) != pending_event_id(state) or
                    eid != opt_id * 10 + 2 or params != [] or jump_id != 0):
                raise ValueError(f'rogue-event-action-unsupported:{action}')
        elif action == 21:
            if story_mode:
                if story_context != 'ending' or _STORY_ENDING_IDS.get(opt_id) != (params[0] if len(params) == 1 else None):
                    raise ValueError('rogue-ending-unsupported')
            elif len(params) != 1 or params[0] != 1:
                ending_id = params[0] if params else 'unknown'
                raise ValueError(f'rogue-ending-unsupported:{ending_id}')
        elif action == 22:
            if story_mode:
                if story_context != 'ending' or _STORY_ENDING_ROOMS.get(opt_id) != (params[0] if len(params) == 1 else None):
                    raise ValueError('rogue-ending-room-unsupported')
            elif len(params) != 1 or params[0] != 4001:
                room_id = params[0] if params else 'unknown'
                raise ValueError(f'rogue-ending-room-unsupported:{room_id}')
        effect_ids.append(eid)
        steps.append(('effect', eid))

    if binding is not None and not binding_used:
        raise ValueError(f'rogue-event-binding-effect-mismatch:{opt_id}')

    opt = dict(raw_opt)
    opt['effect_ids'] = tuple(effect_ids)
    opt['effective_steps'] = tuple(steps)
    opt['local_relic_bindings'] = (binding[1],) if binding is not None else ()
    return opt, jump_id


def pending_event_id(state):
    pending = state.get('pending') if isinstance(state, dict) else None
    payload = pending.get('payload') if isinstance(pending, dict) else None
    return payload.get('event_id') if isinstance(payload, dict) else None


def _validate_pick_list(picks, eligible, want, *, unique=True, err='rogue-event-intent-invalid'):
    if not isinstance(picks, list) or len(picks) != want:
        raise ValueError(err)
    if any(type(x) is not int for x in picks):
        raise ValueError(err)
    if unique and len(set(picks)) != len(picks):
        raise ValueError(err)
    elig_set = set(eligible)
    if any(x not in elig_set for x in picks):
        raise ValueError(err)
    return picks


def build_event_intent(state, opt_id, *, rng=None, follow_event_id=None, recruit_candidates=None,
                       chosen_heroes=None, story_mode=False, selected_discard=None):
    """Caller-side helper constructing a deterministic ``event_intent`` once using ``rng``.

    Handles pools, discards, upgrades, nested pool301 relic intents (1012/1016),
    and rest sub-event routing so downstream engine reducers perform zero RNG.
    """
    opt, _jump_id = validate_option_semantics(opt_id, story_mode=story_mode, state=state)
    discard_effect = manual_discard_effect(opt_id) if selected_discard is not None else None
    if selected_discard is not None and discard_effect is None:
        raise ValueError('rogue-event-discard-option-invalid')
    picker = rng if rng is not None else Random()
    owned_tr = [t['id'] for t in state.get('treasures', [])]
    owned_rel = list(state.get('other_items', []))
    sim_treasures = deepcopy(state.get('treasures', []))

    treasures_map = {}
    relics_map = {}
    discards_map = {}
    upgrades_map = {}
    nested_relic_intent = {}

    for step_kind, step_value in opt['effective_steps']:
        if step_kind == 'relic':
            if step_value in owned_rel:
                continue
            if step_value in p301.POOL301_ID_SET:
                owned_rel.append(step_value)
                sub = _build_nested_relic_intent(step_value, sim_treasures, owned_tr, picker)
                if sub:
                    for k, v in sub.get('treasures', {}).items():
                        nested_relic_intent.setdefault('treasures', {})[k] = v
                    for k, v in sub.get('upgrades', {}).items():
                        nested_relic_intent.setdefault('upgrades', {})[k] = v
            elif step_value in ed.POOL303_ID_SET:
                owned_rel.append(step_value)
                child_id = _pool303_chain_target(step_value)
                if child_id is not None and child_id not in owned_rel:
                    owned_rel.append(child_id)
            else:
                raise ValueError(f'rogue-relic-acquire-unsupported:{step_value}')
            continue

        eid = step_value
        eff = ed.EFFECTS[eid]
        act, params = eff['action'], eff['params']
        if act in (14, 16):
            pool_id, low, high, count = params
            eligible = p301.pool_400_candidates(pool_id, low, high, owned_tr)
            want = min(count, len(eligible))
            picks = picker.sample(eligible, want) if len(eligible) > want else list(eligible)
            treasures_map[str(eid)] = picks
            owned_tr.extend(picks)
            for p in picks:
                sim_treasures.append({'id': p, 'rare': p301.treasure_default_rarity(p)})
        elif act == 8:
            pool_id, val = params
            if val > 0:
                if pool_id == 301:
                    eligible = p301.pool301_candidates(owned_rel)
                elif pool_id == 302:
                    eligible = pool302_candidates(owned_rel)
                else:
                    raise ValueError(f'rogue-event-relic-pool-unsupported:{pool_id}')
                want = min(val, len(eligible))
                picks = picker.sample(eligible, want) if len(eligible) > want else list(eligible)
                relics_map[str(eid)] = picks
                owned_rel.extend(picks)
                for picked in picks:
                    if picked in p301.POOL301_ID_SET:
                        sub = _build_nested_relic_intent(picked, sim_treasures, owned_tr, picker)
                        if sub:
                            for k, v in sub.get('treasures', {}).items():
                                nested_relic_intent.setdefault('treasures', {})[k] = v
                            for k, v in sub.get('upgrades', {}).items():
                                nested_relic_intent.setdefault('upgrades', {})[k] = v
            elif val == -1 and pool_id == 302:
                eligible = relic_candidates_by_subtype(owned_rel, (2,))
                if not eligible:
                    raise ValueError('rogue-event-discard-empty')
                pick = picker.choice(eligible)
                discards_map[str(eid)] = [pick]
                owned_rel.remove(pick)
        elif act == 15:
            pool_id, count = params
            eligible = action_15_pool_candidates(pool_id, owned_rel)
            want = min(count, len(eligible))
            picks = picker.sample(eligible, want) if len(eligible) > want else list(eligible)
            relics_map[str(eid)] = picks
            owned_rel.extend(picks)
            for picked in picks:
                if picked in p301.POOL301_ID_SET:
                    sub = _build_nested_relic_intent(picked, sim_treasures, owned_tr, picker)
                    if sub:
                        for k, v in sub.get('treasures', {}).items():
                            nested_relic_intent.setdefault('treasures', {})[k] = v
                        for k, v in sub.get('upgrades', {}).items():
                            nested_relic_intent.setdefault('upgrades', {})[k] = v
        elif act == 9:
            min_r, max_r, count = params
            eligible = discardable_treasure_ids(sim_treasures, min_r, max_r)
            want = min(count, len(eligible))
            if eid == discard_effect:
                picks = _validate_pick_list(selected_discard, eligible, count)
            else:
                picks = picker.sample(eligible, want) if len(eligible) > want else list(eligible)
            discards_map[str(eid)] = picks
            pick_set = set(picks)
            sim_treasures = [t for t in sim_treasures if t['id'] not in pick_set]
            owned_tr = [t['id'] for t in sim_treasures]
        elif act == 10:
            eligible = relic_candidates_by_subtype(owned_rel, params)
            if not eligible:
                raise ValueError('rogue-event-discard-empty')
            pick = (_validate_pick_list(selected_discard, eligible, 1)[0]
                    if eid == discard_effect else picker.choice(eligible))
            discards_map[str(eid)] = [pick]
            owned_rel.remove(pick)
        elif act == 12:
            _, count = params
            eligible = p301.upgradeable_treasure_ids(sim_treasures)
            want = min(count, len(eligible))
            picks = picker.sample(eligible, want) if len(eligible) > want else list(eligible)
            upgrades_map[str(eid)] = picks
            pick_set = set(picks)
            for t in sim_treasures:
                if t['id'] in pick_set and t['rare'] < 3:
                    t['rare'] += 1

    intent = {}
    if treasures_map:
        intent['treasures'] = treasures_map
    if relics_map:
        intent['relics'] = relics_map
    if discards_map:
        intent['discards'] = discards_map
    if upgrades_map:
        intent['upgrades'] = upgrades_map
    if nested_relic_intent:
        intent['relic_intent'] = nested_relic_intent
    if follow_event_id is not None:
        intent['follow_event_id'] = follow_event_id
    if recruit_candidates is not None:
        intent['recruit_candidates'] = list(recruit_candidates)
    if chosen_heroes is not None:
        intent['chosen_heroes'] = list(chosen_heroes)
    return intent or None


def _build_nested_relic_intent(iid, sim_treasures, owned_tr, picker):
    tr_map, up_map = {}, {}
    up_elig = p301.upgradeable_treasure_ids(sim_treasures)
    for eff in p301.ITEM_EFFECTS[iid]:
        eid, moment, action, params = eff['id'], eff['moment'], eff['action'], eff['params']
        if moment == 1 and action == 1016:
            pool_id, low, high, count = params
            eligible = p301.pool_400_candidates(pool_id, low, high, owned_tr)
            want = min(count, len(eligible))
            picks = picker.sample(eligible, want) if len(eligible) > want else list(eligible)
            tr_map[str(eid)] = picks
            owned_tr.extend(picks)
            for p in picks:
                sim_treasures.append({'id': p, 'rare': p301.treasure_default_rarity(p)})
            up_elig = p301.upgradeable_treasure_ids(sim_treasures)
        elif moment == 1 and action == 1012:
            _, count = params
            want = min(count, len(up_elig))
            picks = picker.sample(up_elig, want) if len(up_elig) > want else list(up_elig)
            up_map[str(eid)] = picks
            for p in picks:
                up_elig.remove(p)
                for t in sim_treasures:
                    if t['id'] == p and t['rare'] < 3:
                        t['rare'] += 1
    out = {}
    if tr_map:
        out['treasures'] = tr_map
    if up_map:
        out['upgrades'] = up_map
    return out or None


def _resolve_deterministic_picks(intent_map, eff_id, eligible, count):
    key = str(eff_id)
    if intent_map is not None and key in intent_map:
        return _validate_pick_list(intent_map[key], eligible, count)
    if len(eligible) == count:
        return list(eligible)
    raise ValueError(f'rogue-event-intent-required:{eff_id}')


def _apply_damage_percent(state, dmg_permille):
    if type(dmg_permille) is not int or dmg_permille <= 0:
        raise ValueError('rogue-event-hp-damage-invalid')
    delta = dmg_permille * 10
    for hero in state.get('heroes', []):
        hp = hero.get('hp_ratio', 0)
        if hp > 0:
            hero['hp_ratio'] = max(1, hp - delta)


def execute_option_effects(state, opt_id, *, event_intent=None, collection=frozenset(), source_type=2,
                           story_mode=False):
    """Execute verified config effects for ``opt_id`` deterministically onto ``state``."""
    opt, jump_id = validate_option_semantics(opt_id, story_mode=story_mode, state=state)
    intent = event_intent if isinstance(event_intent, dict) else {}
    if event_intent is not None and not isinstance(event_intent, dict):
        raise ValueError('rogue-event-intent-invalid')

    ev_rt = ensure_event_runtime(state)
    if opt_id not in ev_rt['chosen_options']:
        ev_rt['chosen_options'].append(opt_id)

    adds = []
    known = set(collection)
    item_rows = []
    operate_rows = []
    mutated_heroes = False
    map_switch_sign = None
    worldline_id = None
    treasures_intent = intent.get('treasures')
    relics_intent = intent.get('relics')
    discards_intent = intent.get('discards')
    upgrades_intent = intent.get('upgrades')
    relic_intent = intent.get('relic_intent')
    prior_owned = set(state.get('other_items', []))

    for step_kind, step_value in opt['effective_steps']:
        if step_kind == 'relic':
            if step_value in state.get('other_items', []):
                continue
            r_adds, i_rows, o_rows, r_mut = apply_any_relic_acquisition(
                state, step_value, known,
                relic_intent=relic_intent, prior_owned=prior_owned, source_type=source_type,
            )
            for rid in r_adds:
                adds.append(rid)
                known.add(rid)
            item_rows.extend(i_rows)
            operate_rows.extend(o_rows)
            mutated_heroes = r_mut or mutated_heroes
            continue

        eid = step_value
        eff = ed.EFFECTS[eid]
        act, params = eff['action'], eff['params']
        if act == 1:
            op, attr_id, is_rate, val = params
            _apply_signed_attr_mod(state, attr_id, op, is_rate, val)
        elif act == 2:
            op, val = params
            if op == 1 and val > 0:
                mutated_heroes = p301._apply_heal_percent(state, val) or mutated_heroes
            elif op == 0 and val < 0:
                before_hp = [h.get('hp_ratio', 0) for h in state.get('heroes', [])]
                _apply_damage_percent(state, -val)
                after_hp = [h.get('hp_ratio', 0) for h in state.get('heroes', [])]
                if after_hp != before_hp:
                    mutated_heroes = True
            else:
                raise ValueError(f'rogue-event-hp-op-unsupported:{op}:{val}')
        elif act in (14, 16):
            pool_id, low, high, count = params
            owned_tr = [t['id'] for t in state.get('treasures', [])]
            eligible = p301.pool_400_candidates(pool_id, low, high, owned_tr)
            want = min(count, len(eligible))
            picks = _resolve_deterministic_picks(treasures_intent, eid, eligible, want)
            t_adds, i_rows, o_rows = p301._grant_treasures_from_pool(
                state, pool_id, low, high, want, eid, picks, known,
            )
            for row in o_rows:
                row['source_type'] = source_type
            for tid in t_adds:
                adds.append(tid)
                known.add(tid)
            item_rows.extend(i_rows)
            operate_rows.extend(o_rows)
        elif act == 8:
            pool_id, val = params
            if val > 0:
                if pool_id == 301:
                    eligible = p301.pool301_candidates(state.get('other_items', []))
                elif pool_id == 302:
                    eligible = pool302_candidates(state.get('other_items', []))
                else:
                    raise ValueError(f'rogue-event-relic-pool-unsupported:{pool_id}')
                want = min(val, len(eligible))
                picks = _resolve_deterministic_picks(relics_intent, eid, eligible, want)
                for picked in picks:
                    r_adds, i_rows, o_rows, r_mut = apply_any_relic_acquisition(
                        state, picked, known,
                        relic_intent=relic_intent, prior_owned=prior_owned, source_type=source_type,
                    )
                    for rid in r_adds:
                        adds.append(rid)
                        known.add(rid)
                    item_rows.extend(i_rows)
                    operate_rows.extend(o_rows)
                    mutated_heroes = r_mut or mutated_heroes
            elif val == -1 and pool_id == 302:
                eligible = relic_candidates_by_subtype(state.get('other_items', []), (2,))
                if not eligible:
                    raise ValueError('rogue-event-discard-empty')
                picks = _resolve_deterministic_picks(discards_intent, eid, eligible, 1)
                op_row = remove_owned_relic(state, picks[0])
                op_row['source_type'] = source_type
                item_rows.append({'opt': 2, 'treasure_list': [], 'other_list': [picks[0]]})
                operate_rows.append(op_row)
            else:
                raise ValueError(f'rogue-event-action8-unsupported:{params}')
        elif act == 15:
            pool_id, count = params
            eligible = action_15_pool_candidates(pool_id, state.get('other_items', []))
            want = min(count, len(eligible))
            picks = _resolve_deterministic_picks(relics_intent, eid, eligible, want)
            for picked in picks:
                r_adds, i_rows, o_rows, r_mut = apply_any_relic_acquisition(
                    state, picked, known,
                    relic_intent=relic_intent, prior_owned=prior_owned, source_type=source_type,
                )
                for rid in r_adds:
                    adds.append(rid)
                    known.add(rid)
                item_rows.extend(i_rows)
                operate_rows.extend(o_rows)
                mutated_heroes = r_mut or mutated_heroes
        elif act == 9:
            min_r, max_r, count = params
            eligible = discardable_treasure_ids(state.get('treasures', []), min_r, max_r)
            want = min(count, len(eligible))
            picks = _resolve_deterministic_picks(discards_intent, eid, eligible, want)
            pick_set = set(picks)
            old_map = {t['id']: t['rare'] for t in state['treasures']}
            state['treasures'] = [t for t in state['treasures'] if t['id'] not in pick_set]
            for tid in picks:
                item_rows.append({'opt': 2, 'treasure_list': [{'id': tid, 'rare': old_map[tid]}], 'other_list': []})
                operate_rows.append({
                    'operate': 2, 'id': tid, 'rare': old_map[tid], 'source_type': source_type,
                })
        elif act == 10:
            eligible = relic_candidates_by_subtype(state.get('other_items', []), params)
            if not eligible:
                raise ValueError('rogue-event-discard-empty')
            picks = _resolve_deterministic_picks(discards_intent, eid, eligible, 1)
            op_row = remove_owned_relic(state, picks[0])
            op_row['source_type'] = source_type
            item_rows.append({'opt': 2, 'treasure_list': [], 'other_list': [picks[0]]})
            operate_rows.append(op_row)
        elif act == 12:
            _, count = params
            eligible = p301.upgradeable_treasure_ids(state.get('treasures', []))
            want = min(count, len(eligible))
            picks = _resolve_deterministic_picks(upgrades_intent, eid, eligible, want)
            i_rows, o_rows = p301._upgrade_tactical_treasures(
                state, want, eid, picks, source_type=source_type,
            )
            item_rows.extend(i_rows)
            operate_rows.extend(o_rows)
        elif act == 17:
            for hero in state.get('heroes', []):
                if hero.get('hp_ratio', 0) != 10000:
                    hero['hp_ratio'] = 10000
                    mutated_heroes = True
        elif act == 19:
            if state.get('map_switch') is not None or not story_mode:
                raise ValueError('rogue-story-map-switch-invalid')
            state['map_switch'] = dict(
                sign=2, save_id=state['save_id'], run_id=state['run_id'], floor=state['floor'],
                map_id=state['map_id'], hidden=state['hidden'], source_node_id=state['node_id'],
                source_event_id=pending_event_id(state), source_option_id=opt_id,
            )
            map_switch_sign = 2
        elif act == 20:
            if state.get('map_switch') is not None or not story_mode:
                raise ValueError('rogue-story-map-switch-invalid')
            state['map_switch'] = dict(
                sign=3, save_id=state['save_id'], run_id=state['run_id'], floor=state['floor'],
                map_id=state['map_id'], hidden=state['hidden'], source_node_id=state['node_id'],
                source_event_id=pending_event_id(state), source_option_id=opt_id,
            )
            map_switch_sign = 3
        elif act == 21:
            ending_id = params[0]
            if (ending_id not in (1, 2, 3, 6) if story_mode else ending_id != 1):
                raise ValueError(f'rogue-ending-unsupported:{ending_id}')
            if state.get('ending_id') is not None:
                raise ValueError('rogue-ending-event-invalid')
            state['ending_id'] = ending_id
        elif act == 22:
            room_id = params[0]
            stage = ed.ENDING_ROOMS.get(room_id)
            expected_ending = _STORY_ENDING_ROOMS.get(opt_id, 4001)
            if (stage is None or room_id != expected_ending or
                    (not story_mode and room_id != 4001)):
                raise ValueError(f'rogue-ending-room-unsupported:{room_id}')
            bosses = [n for n in state.get('nodes', []) if n.get('node_id') == 703 and n.get('node_type') == 4]
            if len(bosses) != 1 or bosses[0].get('state') not in (0, 2):
                raise ValueError('rogue-ending-event-invalid')
            bosses[0]['param'] = stage
            worldline_id = room_id
        else:
            raise ValueError(f'rogue-event-action-unsupported:{act}')

    result = {
        'jump_event_id': jump_id,
        'adds': adds,
        'item_rows': item_rows,
        'operate_rows': operate_rows,
        'mutated_heroes': mutated_heroes,
    }
    if map_switch_sign is not None:
        result['map_switch_sign'] = map_switch_sign
    if worldline_id is not None:
        result['worldline_id'] = worldline_id
    return result
