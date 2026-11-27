"""Complete pool301 (55 relics / 65 effects) and deterministic effect runtime helpers.

All randomness stays in caller intent construction; engine transitions and
replays never draw RNG. Native effect params and trigger moments are authoritative:
- 13100121 uses [1, 500] (+50% alive hero heal), despite item desc stating 10%.
- type=4/sub_type=1 upgrades cap at rare 3 per client GetItemRare.
- action 1052 and action 1004 preserve faithful item/effect metadata without
  fabricating server combat bonuses or masking non-pool effects like 13200062.
- action 1054 (1310010) increases attr 23 only from provable post-battle healing
  derived from verified normalized ModeReport characters rows.
"""
from copy import deepcopy
from random import Random

from . import h09_rogueteam_run_facts as run_facts
from .h09_rogueteam_rules import CLIENT_AFFIX_ITEMS, ITEMS, POOL301, SHOP

MAX_VALUE = 0x7fffffff
MAX_UINT32 = 0xffffffff
PERMANENT_LEFT_TIME = 9999

POOL301_IDS = tuple(int(item_id) for item_id in POOL301['ids'])
POOL301_ID_SET = frozenset(POOL301_IDS)
POOL301_EFFECTS = {int(eid): deepcopy(eff) for eid, eff in POOL301['effects'].items()}

_BY_ITEM = {}
for _eid, _eff in sorted(POOL301_EFFECTS.items()):
    _iid = _eid // 10
    _BY_ITEM.setdefault(_iid, []).append(_eff)
ITEM_EFFECTS = {iid: tuple(effs) for iid, effs in _BY_ITEM.items()}

if len(POOL301_IDS) != 55 or len(POOL301_EFFECTS) != 65 or set(ITEM_EFFECTS) != POOL301_ID_SET:
    raise RuntimeError('rogue pool301 data contract mismatch')

# Item IDs that have bounded/single-use lifecycles (remain in other_items as owned,
# while marked in effect_runtime['expired_items'] and removed from active effect_list).
EXPIRING_RELIC_IDS = frozenset((1310002, 1310046, 1310056))
_SILENCE_STAGE = 4101101
_PIGGY_STAGE = 4105101


def _is_int(value):
    return type(value) is int


def _positive_int(value, maximum=MAX_VALUE):
    return _is_int(value) and 0 < value <= maximum


def treasure_default_rarity(item_id):
    """Default rarity matching ChallengeRogueTeamTools / inventory display policy."""
    cfg = ITEMS.get(str(item_id))
    if not cfg or cfg['type'] != 4:
        raise ValueError('rogue-treasure-invalid')
    if item_id == 1420401:
        return 4
    rarity = {1: 1, 2: 2, 3: 4}.get(cfg['sub_type'])
    if rarity is None:
        raise ValueError('rogue-treasure-unsupported')
    return rarity


def compute_shop_price(item_id, rare, attrs, discount, *, has_discount_mechanism=False):
    """Client shop pricing: ceil(base * attr11 / 1000), then ceil(default * discount / 100).

    Minimum cost of 1 applies only on the approved 1200001 discount branch.
    """
    cfg = ITEMS.get(str(item_id))
    prices = SHOP['prices'].get(str(item_id))
    if not cfg or not prices or not isinstance(attrs, dict):
        raise ValueError('rogue-shop-state-invalid')
    levels = prices['prices'] or [prices['price']]
    rank = min(3, max(1, rare)) if cfg['type'] == 4 and cfg['sub_type'] == 1 else 1
    base = levels[rank - 1] if rank <= len(levels) else levels[0]
    attr11 = attrs.get(11, 1000)
    if not _is_int(base) or base < 0 or not _is_int(attr11) or attr11 < 0:
        raise ValueError('rogue-shop-state-invalid')
    if not _is_int(discount) or not 0 <= discount <= 100:
        raise ValueError('rogue-shop-state-invalid')
    default_price = (base * attr11 + 999) // 1000
    cost = (default_price * discount + 99) // 100
    if has_discount_mechanism:
        return max(1, cost)
    return cost


def pool301_candidates(owned_other_items):
    """Return sorted unowned IDs eligible for uniform draw from all 55 pool301 relics."""
    owned = set(owned_other_items)
    return [iid for iid in POOL301_IDS if iid not in owned]


def sample_pool301_relic(owned_other_items, *, rng=None):
    """Caller-side uniform sampling over all unowned pool301 positive relics."""
    candidates = pool301_candidates(owned_other_items)
    if not candidates:
        return None
    picker = rng if rng is not None else Random()
    return picker.choice(candidates)


def pool_400_candidates(pool_id, low, high, owned_treasure_ids):
    """Return eligible unowned type=4 treasure IDs for action 1016 (pool 400 or 401..406)."""
    owned = set(owned_treasure_ids)
    out = []
    camp = pool_id - 400
    prefixes = (f'1410{camp}', f'1420{camp}') if 401 <= pool_id <= 406 else ()
    for iid in SHOP['treasures']:
        if iid in owned or str(iid) not in CLIENT_AFFIX_ITEMS:
            continue
        cfg = ITEMS.get(str(iid))
        if not cfg or cfg['type'] != 4:
            continue
        rare = treasure_default_rarity(iid)
        if not low <= rare <= high:
            continue
        if pool_id == 400 or (prefixes and str(iid).startswith(prefixes)):
            out.append(iid)
    return out


def sample_treasure_pool(pool_id, low, high, owned_treasure_ids, count, *, rng=None):
    """Caller-side uniform draw for action 1016 without replacement."""
    candidates = pool_400_candidates(pool_id, low, high, owned_treasure_ids)
    if not candidates or count <= 0:
        return []
    picker = rng if rng is not None else Random()
    return picker.sample(candidates, min(count, len(candidates)))


def upgradeable_treasure_ids(treasures):
    """Return owned type=4/sub_type=1 treasures below the native rare=3 cap."""
    out = []
    for entry in treasures:
        cfg = ITEMS.get(str(entry['id']))
        if cfg and cfg['type'] == 4 and cfg['sub_type'] == 1 and entry['rare'] < 3:
            out.append(entry['id'])
    return out


def default_runtime():
    """Return an empty deterministic runtime block for active pool301 effects."""
    return {
        'expired_items': [],
        'counters': {},
        'entered_nodes': {},
        'completed_nodes': [],
        'victory_receipts': [],
        'recruited_count': 0,
        'silence_remaining': 0,
        'silenced_nodes': {},
    }


def ensure_runtime(state):
    """Ensure state carries normalized effect_runtime without mutating caller input prematurely."""
    rt = state.get('effect_runtime')
    if rt is None:
        state['effect_runtime'] = default_runtime()
        return state['effect_runtime']
    return rt


def runtime_valid(state):
    """Validate optional effect_runtime & projected state['effects'] strictly."""
    if 'effects' not in state:
        return state.get('effect_runtime') is None
    effects = state.get('effects')
    if not isinstance(effects, list) or len(effects) > 512:
        return False
    seen_eids = set()
    for eff in effects:
        if not isinstance(eff, dict) or set(eff) != {
            'effect_id', 'source_type', 'source_id', 'calc_value', 'moment_time', 'left_time', 'trigger_cd'
        }:
            return False
        if any(not _is_int(eff[k]) or not 0 <= eff[k] <= MAX_UINT32 for k in eff):
            return False
        if eff['effect_id'] in seen_eids:
            return False
        seen_eids.add(eff['effect_id'])
    rt = state.get('effect_runtime')
    if rt is None:
        return True
    base_keys = set(default_runtime())
    if not isinstance(rt, dict) or set(rt) != base_keys:
        return False
    expired = rt['expired_items']
    if (not isinstance(expired, list) or any(not _is_int(i) or i not in POOL301_ID_SET for i in expired) or
            len(expired) != len(set(expired)) or any(i not in state['other_items'] for i in expired)):
        return False
    counters = rt['counters']
    if not isinstance(counters, dict):
        return False
    for k, row in counters.items():
        if (type(k) is not str or not k.isdigit() or int(k) not in POOL301_EFFECTS or
                not isinstance(row, dict) or set(row) != {'moment_time', 'calc_value'} or
                not _is_int(row['moment_time']) or not 0 <= row['moment_time'] <= MAX_UINT32 or
                not _is_int(row['calc_value']) or not 0 <= row['calc_value'] <= MAX_UINT32):
            return False
    if (not isinstance(rt['entered_nodes'], dict) or len(rt['entered_nodes']) > 1024 or
            any(type(k) is not str or not _is_int(v) or not 1 <= v <= 20 for k, v in rt['entered_nodes'].items())):
        return False
    if (not isinstance(rt['completed_nodes'], list) or len(rt['completed_nodes']) > 1024 or
            any(type(k) is not str for k in rt['completed_nodes']) or
            len(rt['completed_nodes']) != len(set(rt['completed_nodes']))):
        return False
    if (not isinstance(rt['victory_receipts'], list) or len(rt['victory_receipts']) > 1024 or
            any(type(k) is not str for k in rt['victory_receipts']) or
            len(rt['victory_receipts']) != len(set(rt['victory_receipts']))):
        return False
    if (not _is_int(rt['recruited_count']) or not 0 <= rt['recruited_count'] <= 128 or
            not _is_int(rt['silence_remaining']) or not 0 <= rt['silence_remaining'] <= 2):
        return False
    silenced = rt['silenced_nodes']
    if not isinstance(silenced, dict) or len(silenced) > 1:
        return False
    for nid, info in silenced.items():
        if (type(nid) is not str or not nid.isdigit() or str(int(nid)) != nid or
                not 1 <= int(nid) <= MAX_UINT32 or not isinstance(info, dict) or
                set(info) != {'original_node_type', 'original_stage', 'effective_stage'} or
                any(not _is_int(info[k]) or not 1 <= info[k] <= MAX_UINT32 for k in info)):
            return False
        eff = info['effective_stage']
        orig_type = info['original_node_type']
        if not ((eff == 4101101 and orig_type in (1, 2, 3)) or (eff == 4105101 and orig_type == 1)):
            return False
    return True


def has_active_relic(state, relic_id):
    rt = state.get('effect_runtime')
    expired = set(rt['expired_items']) if isinstance(rt, dict) else set()
    return relic_id in state.get('other_items', ()) and relic_id not in expired


_has_active_relic = has_active_relic


def _allow_gold_gain(state):
    attrs = state.get('attrs', {})
    return attrs.get(26, 0) == 0 and not _has_active_relic(state, 1310022)


def _add_attr(state, attr_id, delta, *, default=0):
    current = state['attrs'].get(attr_id, default)
    target = current + delta
    if target < 0 or target > MAX_UINT32:
        raise ValueError('rogue-effect-attr-overflow')
    if attr_id == 6 and target > current:
        run_facts.record_gold_gain(state, target - current)
    state['attrs'][attr_id] = target
    return delta


def _add_gold(state, amount):
    if amount <= 0 or not _allow_gold_gain(state):
        return 0
    return _add_attr(state, 6, amount, default=0)


def _node_key(state, node_id):
    return f"{state['floor']}:{int(bool(state['hidden']))}:{node_id}"


def _counter(rt, eid):
    return rt['counters'].setdefault(str(eid), {'moment_time': 0, 'calc_value': 0})


def project_effect_list(state):
    """Project all owned unexpired pool301 effects into sorted rogue_effect_info entries."""
    rt = state.get('effect_runtime') or {}
    expired = set(rt.get('expired_items', ()))
    counters = rt.get('counters', {})
    preserved = [
        deepcopy(entry) for entry in state.get('effects', ())
        if isinstance(entry, dict) and entry.get('source_id') not in POOL301_ID_SET
    ]
    seen_ids = {entry['effect_id'] for entry in preserved}
    for iid in sorted(i for i in state.get('other_items', ()) if i in POOL301_ID_SET and i not in expired):
        for eff in ITEM_EFFECTS[iid]:
            eid = eff['id']
            if eid in seen_ids:
                continue
            seen_ids.add(eid)
            row = counters.get(str(eid), {})
            preserved.append({
                'effect_id': eid,
                'source_type': 0,
                'source_id': iid,
                'calc_value': int(row.get('calc_value', 0)),
                'moment_time': int(row.get('moment_time', 0)),
                'left_time': PERMANENT_LEFT_TIME,
                'trigger_cd': 0,
            })
    preserved.sort(key=lambda item: item['effect_id'])
    return preserved


def sync_effects(state):
    state['effects'] = project_effect_list(state)


def effect_list_delta(before_effects, after_effects):
    """Return sc_88017 delta: changed/new entries plus expired entries with left_time=0."""
    old = {entry['effect_id']: entry for entry in before_effects}
    new = {entry['effect_id']: entry for entry in after_effects}
    delta = [deepcopy(entry) for eid, entry in sorted(new.items()) if old.get(eid) != entry]
    for eid, entry in sorted(old.items()):
        if eid not in new:
            expired_row = deepcopy(entry)
            expired_row['left_time'] = 0
            delta.append(expired_row)
    return delta


def expire_owned_relic(state, relic_id):
    """Mark an owned relic expired (retaining ownership in other_items) and revoke transient buffs."""
    if not _has_active_relic(state, relic_id):
        return False
    rt = ensure_runtime(state)
    if relic_id not in rt['expired_items']:
        rt['expired_items'].append(relic_id)
        rt['expired_items'].sort()
    if relic_id == 1310056:
        cur = state['attrs'].get(32, 0)
        new_val = max(0, cur - 400)
        if new_val == 0 and 32 in state['attrs']:
            del state['attrs'][32]
        elif new_val > 0:
            state['attrs'][32] = new_val
    sync_effects(state)
    return True


def _apply_attr_mod(state, params):
    op, attr_id, is_rate, val = params
    attrs = state['attrs']
    current = attrs.get(attr_id, 0)
    if not _is_int(current):
        raise ValueError('rogue-effect-attr-invalid')
    delta = (current * val) // 1000 if is_rate else val
    target = current + delta if op == 1 else val
    if attr_id == 6 and target > current and not _allow_gold_gain(state):
        return 0
    if attr_id == 4:
        max_revive = attrs.get(5, 2)
        clamped = min(max_revive, max(0, target))
        attrs[4] = clamped
        return max(0, clamped - current)
    if attr_id == 10:
        # Treasure selection count must stay >= 1 while accounting faithfully.
        attrs[10] = max(1, target)
    else:
        if target < 0 or target > MAX_UINT32:
            raise ValueError('rogue-effect-attr-overflow')
        if attr_id == 6 and target > current:
            run_facts.record_gold_gain(state, target - current)
        attrs[attr_id] = target
    if attr_id == 5 and attrs.get(4, 0) > attrs[5]:
        attrs[4] = attrs[5]
    return target - current


def _apply_heal_percent(state, heal_permille):
    if heal_permille <= 0:
        return False
    delta_ratio = heal_permille * 10
    mutated = False
    for hero in state.get('heroes', ()):
        hp = hero.get('hp_ratio', 0)
        if hp > 0:
            new_hp = min(10000, hp + delta_ratio)
            if new_hp != hp:
                hero['hp_ratio'] = new_hp
                mutated = True
    return mutated


def _upgrade_tactical_treasures(state, count, source_iid, chosen_ids, *, source_type=1,
                                source_item_id=None):
    eligible = upgradeable_treasure_ids(state['treasures'])
    if not eligible or count <= 0:
        if chosen_ids is not None and chosen_ids != []:
            raise ValueError('rogue-effect-upgrade-intent-invalid')
        return [], []
    want = min(count, len(eligible))
    if chosen_ids is None:
        if len(eligible) > want:
            raise ValueError('rogue-effect-upgrade-intent-required')
        targets = eligible[:want]
    else:
        if (not isinstance(chosen_ids, list) or len(chosen_ids) != want or
                any(not _is_int(i) or i not in eligible for i in chosen_ids) or
                len(set(chosen_ids)) != len(chosen_ids)):
            raise ValueError('rogue-effect-upgrade-intent-invalid')
        targets = chosen_ids
    item_rows = []
    operate_rows = []
    by_id = {t['id']: t for t in state['treasures']}
    for tid in targets:
        row = by_id[tid]
        old_rare = row['rare']
        row['rare'] = min(3, old_rare + 1)
        item_rows.append({'opt': 3, 'treasure_list': [{'id': tid, 'rare': row['rare']}], 'other_list': []})
        operate_rows.append({
            'operate': 3, 'id': tid, 'is_new': 0, 'rare': row['rare'],
            'source_rare': old_rare, 'source_type': source_type,
            'source_item_id': source_iid if source_item_id is None else source_item_id,
        })
    return item_rows, operate_rows


def _grant_treasures_from_pool(state, pool_id, low, high, count, source_iid, chosen_ids, collection):
    owned_ids = {t['id'] for t in state['treasures']}
    eligible = pool_400_candidates(pool_id, low, high, owned_ids)
    want = min(count, len(eligible))
    if want == 0:
        if chosen_ids is not None and chosen_ids != []:
            raise ValueError('rogue-effect-treasure-intent-invalid')
        return [], [], []
    if chosen_ids is None:
        if len(eligible) > want:
            raise ValueError('rogue-effect-treasure-intent-required')
        picks = eligible[:want]
    else:
        if (not isinstance(chosen_ids, list) or len(chosen_ids) != want or
                any(not _is_int(i) or i not in eligible for i in chosen_ids) or
                len(set(chosen_ids)) != len(chosen_ids)):
            raise ValueError('rogue-effect-treasure-intent-invalid')
        picks = chosen_ids
    adds = []
    item_rows = []
    operate_rows = []
    known = set(collection) | set(adds)
    for tid in picks:
        rare = treasure_default_rarity(tid)
        entry = {'id': tid, 'rare': rare}
        state['treasures'].append(entry)
        is_new = int(tid not in known)
        if is_new:
            adds.append(tid)
            known.add(tid)
        item_rows.append({'opt': 1, 'treasure_list': [deepcopy(entry)], 'other_list': []})
        operate_rows.append({
            'operate': 1, 'id': tid, 'is_new': is_new, 'rare': rare,
            'source_rare': 0, 'source_type': 1, 'source_item_id': source_iid,
        })
    return adds, item_rows, operate_rows


def apply_relic_acquisition(state, relic_id, collection, *, relic_intent=None):
    """Acquire an unowned pool301 relic cleanly and execute moment=1/2/42 setup once.

    Caller provides deterministic selections in relic_intent:
    - {'treasures': {str(eid): [tid, ...]}, 'upgrades': {str(eid): [tid, ...]}}
    No RNG runs here. Future room/victory effects never fire on acquisition.
    """
    if relic_id not in POOL301_ID_SET or relic_id in state['other_items']:
        raise ValueError('rogue-relic-invalid')
    if relic_intent is not None and (not isinstance(relic_intent, dict) or
            not set(relic_intent) <= {'treasures', 'upgrades'}):
        raise ValueError('rogue-relic-intent-invalid')
    rt = ensure_runtime(state)
    intent_tr = (relic_intent or {}).get('treasures', {})
    intent_up = (relic_intent or {}).get('upgrades', {})
    if not isinstance(intent_tr, dict) or not isinstance(intent_up, dict):
        raise ValueError('rogue-relic-intent-invalid')

    state['other_items'].append(relic_id)
    adds = []
    known = set(collection)
    if relic_id not in known:
        adds.append(relic_id)
        known.add(relic_id)

    item_rows = []
    operate_rows = []
    mutated_heroes = False

    for eff in ITEM_EFFECTS[relic_id]:
        eid = eff['id']
        moment, action, params = eff['moment'], eff['action'], eff['params']
        _counter(rt, eid)  # initialize at zero on acquire
        if moment == 42 and action == 1056:
            rt['silence_remaining'] = int(params[0]) if params else 2
            continue
        if moment not in (1, 2):
            continue
        if action == 1001:
            _apply_attr_mod(state, params)
        elif moment == 1 and action == 1002:
            if params[0] != 1:
                raise ValueError('rogue-effect-unsupported')
            mutated_heroes = _apply_heal_percent(state, params[1]) or mutated_heroes
        elif moment == 1 and action == 1012:
            amount, count = params
            if amount != 1:
                raise ValueError('rogue-effect-unsupported')
            chosen = intent_up.get(str(eid))
            i_rows, o_rows = _upgrade_tactical_treasures(state, count, relic_id, chosen)
            item_rows.extend(i_rows)
            operate_rows.extend(o_rows)
        elif moment == 1 and action == 1016:
            pool_id, low, high, count = params
            chosen = intent_tr.get(str(eid))
            t_adds, i_rows, o_rows = _grant_treasures_from_pool(
                state, pool_id, low, high, count, relic_id, chosen, known)
            for tid in t_adds:
                adds.append(tid)
                known.add(tid)
            item_rows.extend(i_rows)
            operate_rows.extend(o_rows)
        elif moment == 2 and action == 1055:
            # 1310041 applies per real in-run recruited teammate.
            c = _counter(rt, eid)
            unapplied = rt['recruited_count'] - c['moment_time']
            if unapplied > 0:
                bonus = _add_attr(state, 23, int(params[0]) * unapplied, default=1000)
                c['moment_time'] += unapplied
                c['calc_value'] += bonus
        # action 1004 and action 1052 intentionally register metadata into effect_list /
        # other_items for client combat consumption with zero fabricated server bonuses.

    sync_effects(state)
    return adds, item_rows, operate_rows, mutated_heroes


def apply_room_enter_effects(state, node_id, node_type):
    """Fire moment=20/21/22 once per unique entered node_id on this floor/layer."""
    if state.get('effect_runtime') is None and not (set(state.get('other_items', ())) & POOL301_ID_SET):
        return 0, False
    rt = ensure_runtime(state)
    key = _node_key(state, node_id)
    if key in rt['entered_nodes']:
        return 0, False
    rt['entered_nodes'][key] = int(node_type)
    gold_delta = 0
    mutated_heroes = False

    if _has_active_relic(state, 1310002):
        c = _counter(rt, 13100021)
        c['moment_time'] += 1
        gained = _add_gold(state, 15)
        c['calc_value'] += gained
        gold_delta += gained

    if node_type == 5 and _has_active_relic(state, 1310003):
        c = _counter(rt, 13100031)
        c['moment_time'] += 1
        gained = _add_gold(state, 60)
        c['calc_value'] += gained
        gold_delta += gained

    if node_type == 6 and _has_active_relic(state, 1310012):
        # 13100121 uses fixed native params [1, 500] = +50% alive HP recovery.
        c = _counter(rt, 13100121)
        c['moment_time'] += 1
        eff = POOL301_EFFECTS[13100121]
        mutated_heroes = _apply_heal_percent(state, eff['params'][1]) or mutated_heroes

    sync_effects(state)
    return gold_delta, mutated_heroes


def apply_room_finish_effects(state, node_id, node_type, *, prior_owned, collection, finish_intent=None):
    """Fire moment=10 (13100222), moment=11 (13100161), moment=13 (13100452) on node completion.

    ``prior_owned`` excludes relics newly acquired on this very completion step so they
    cannot count the node that granted them.
    """
    if finish_intent is not None and (not isinstance(finish_intent, dict) or
            not set(finish_intent) <= {'pool301_gift', 'relic_intent', 'upgrade_target'}):
        raise ValueError('rogue-room-finish-intent-invalid')
    periodic_upgrade = 11103 in state.get('unlocked_tech', ())
    if (state.get('effect_runtime') is None and not periodic_upgrade and
            not (set(prior_owned) & POOL301_ID_SET)):
        return [], [], [], False
    rt = ensure_runtime(state)
    key = _node_key(state, node_id)
    if key in rt['completed_nodes']:
        return [], [], [], False
    rt['completed_nodes'].append(key)

    adds = []
    item_rows = []
    operate_rows = []
    mutated_heroes = False
    expired = set(rt['expired_items'])
    prior_active = set(prior_owned) - expired

    # 11103 is checked before the independent 1310022 every-third-room effect.
    # When both run on one room, the technology gets first claim on a rare=1 row.
    if periodic_upgrade and state.get('room_passed_count', 0) % 5 == 0:
        target = next((row['id'] for row in state.get('treasures', ())
                       if row.get('rare') == 1 and
                       (ITEMS.get(str(row.get('id')), {}).get('type') == 4) and
                       (ITEMS.get(str(row.get('id')), {}).get('sub_type') == 1)), None)
        if target is not None:
            i_rows, o_rows = _upgrade_tactical_treasures(
                state, 1, 0, [target], source_type=0, source_item_id=0)
            item_rows.extend(i_rows)
            operate_rows.extend(o_rows)

    # moment=13: 13100452 wipes gold upon completing disaster node (node_type=11)
    if node_type == 11 and 1310045 in prior_active:
        wiped = state['attrs'].get(6, 0)
        state['attrs'][6] = 0
        c = _counter(rt, 13100452)
        c['moment_time'] += 1
        c['calc_value'] += wiped

    # moment=11, gap=3: 13100161 every 3 completed choice rooms (node_type=7) -> 1008 [301, 1]
    if node_type == 7 and 1310016 in prior_active:
        c = _counter(rt, 13100161)
        c['moment_time'] += 1
        if c['moment_time'] % POOL301_EFFECTS[13100161]['gap'] == 0:
            eligible = pool301_candidates(state['other_items'])
            gift = (finish_intent or {}).get('pool301_gift')
            if not eligible:
                if gift is not None:
                    raise ValueError('rogue-effect-pool301-empty')
            else:
                if gift not in eligible:
                    raise ValueError('rogue-effect-pool301-intent-invalid')
                g_adds, g_items, g_ops, g_hero = apply_relic_acquisition(
                    state, gift, set(collection) | set(adds),
                    relic_intent=(finish_intent or {}).get('relic_intent'))
                adds.extend(g_adds)
                item_rows.append({'opt': 1, 'treasure_list': [], 'other_list': [gift]})
                operate_rows.append({
                    'operate': 1, 'id': gift, 'is_new': int(gift in g_adds), 'rare': 1,
                    'source_rare': 0, 'source_type': 1, 'source_item_id': 1310016,
                })
                item_rows.extend(g_items)
                operate_rows.extend(g_ops)
                mutated_heroes = mutated_heroes or g_hero
                c['calc_value'] += 1

    # moment=10, gap=3: 13100222 every 3 completed rooms -> upgrade 1 type4/sub1 treasure (cap 3)
    if 1310022 in prior_active:
        c = _counter(rt, 13100222)
        c['moment_time'] += 1
        if c['moment_time'] % POOL301_EFFECTS[13100222]['gap'] == 0:
            up_target = (finish_intent or {}).get('upgrade_target')
            chosen = [up_target] if up_target is not None else None
            u_items, u_ops = _upgrade_tactical_treasures(state, 1, 1310022, chosen)
            item_rows.extend(u_items)
            operate_rows.extend(u_ops)
            if u_ops:
                c['calc_value'] += 1

    sync_effects(state)
    return adds, item_rows, operate_rows, mutated_heroes


def apply_battle_victory_effects(state, receipt_key, *, has_hp_report, healed_ratios, real_battle=True):
    """Fire moment=4 (13100152) on any victory and 13100101/1310046 only on real battles."""
    if type(real_battle) is not bool:
        raise ValueError('rogue-effect-victory-mode-invalid')
    rt = ensure_runtime(state)
    if receipt_key in rt['victory_receipts']:
        return 0
    rt['victory_receipts'].append(receipt_key)
    bonus_gold = 0

    if _has_active_relic(state, 1310015):
        c = _counter(rt, 13100152)
        c['moment_time'] += 1
        added = _apply_attr_mod(state, POOL301_EFFECTS[13100152]['params'])
        c['calc_value'] += added

    if real_battle and _has_active_relic(state, 1310010):
        c = _counter(rt, 13100101)
        if has_hp_report and healed_ratios:
            team_size = max(1, len(state['heroes']))
            rate = POOL301_EFFECTS[13100101]['params'][0]
            max_hp_bonus = (sum(healed_ratios) * rate) // (team_size * 10000)
            if max_hp_bonus > 0:
                _add_attr(state, 23, max_hp_bonus, default=1000)
                c['moment_time'] += 1
                c['calc_value'] += max_hp_bonus

    if real_battle and _has_active_relic(state, 1310046) and rt['silence_remaining'] > 0:
        c1 = _counter(rt, 13100461)
        c1['moment_time'] += 1
        rt['silence_remaining'] -= 1
        if rt['silence_remaining'] == 0:
            c2 = _counter(rt, 13100462)
            c2['moment_time'] += 1
            amount = POOL301_EFFECTS[13100462]['params'][3]
            gained = _add_gold(state, amount)
            c2['calc_value'] += gained
            bonus_gold += gained
            expire_owned_relic(state, 1310046)

    sync_effects(state)
    return bonus_gold


def trigger_piggy_stage(state):
    """Consume 1310056 once on swapping a normal battle stage to 4105101."""
    if not _has_active_relic(state, 1310056):
        return False
    rt = ensure_runtime(state)
    c = _counter(rt, 13100561)
    c['moment_time'] += 1
    c['calc_value'] += 1
    expire_owned_relic(state, 1310056)
    return True


def apply_recruit_bonus(state, newly_added_count):
    """Track real in-run recruited heroes and apply 1310041 (+120 attr 23 per recruit)."""
    if newly_added_count <= 0:
        return 0
    rt = ensure_runtime(state)
    rt['recruited_count'] += newly_added_count
    bonus = 0
    if _has_active_relic(state, 1310041):
        c = _counter(rt, 13100411)
        rate = POOL301_EFFECTS[13100411]['params'][0]
        bonus = _add_attr(state, 23, rate * newly_added_count, default=1000)
        c['moment_time'] += newly_added_count
        c['calc_value'] += bonus
    sync_effects(state)
    return bonus
