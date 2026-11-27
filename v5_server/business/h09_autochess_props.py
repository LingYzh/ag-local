"""Purchasable first-activity props during preparation."""
from copy import deepcopy
from random import Random

from . import h09_autochess_preparation as prep
from . import h09_autochess_shop as shop
from .h09_autochess_progress import AutoChessError
from .h09_autochess_shop_data import PIECES, PREPARATION_BUFFS, PROPS


def _choose(pool, rng):
    if not pool:
        raise AutoChessError('autochess-prop-no-eligible-target')
    return rng.choice(pool)


def _add_stats(p, attack, health):
    p['atk'] += attack
    p['hp'] += health


def _effect(run, ident, index, rng):
    cfg = PROPS[ident]
    board = run['board_chess']
    pieces = board + run['bench_chess']
    normal = [i for i in run['shop_items'] if i['shop_type'] == 0]
    target = next((p for p in board if p['index'] == index), None)
    if cfg['relevant_type'] in (6,15):
        if target is None or target['chess_id'] not in PIECES:
            raise AutoChessError('autochess-prop-requires-owned-piece')
    elif index != 0:
        raise AutoChessError('autochess-prop-unexpected-target')
    effects = run.setdefault('prop_effects', {})
    params = PREPARATION_BUFFS[cfg['buff_list'][0]]['param']
    if ident in (101,103,104,304,203,402):
        targets = pieces if ident in (203,402) else [target]
        if not targets:
            raise AutoChessError('autochess-prop-empty-team')
        for p in targets:
            _add_stats(p, params[0][1], params[1][1])
    elif ident == 102:
        occupied = {p['index'] for p in run['shop_items'] if p['shop_type'] == 2}
        slot = next((i for i in (1,2) if i not in occupied), None)
        if slot is None:
            raise AutoChessError('autochess-reward-slots-full')
        p = _choose(normal,rng)
        p.update(shop_type=2, index=slot, is_lock=0)
        _add_stats(p, *params[2])
    elif ident == 201:
        for key in ('restart_money_bonus','money_ceiling_bonus'):
            effects[key] = effects.get(key,0) + params[2]
    elif ident == 202:
        if not normal:
            raise AutoChessError('autochess-prop-empty-shop')
        for p in normal:
            _add_stats(p, *params[1])
    elif ident == 204:
        higher = min(4, run['shop_level'] + 1)
        chosen = _choose([i for i,p in PIECES.items() if p['star'] == higher], rng)
        rerolled = shop._restock(dict(run, shop_items=[]))
        normals = [p for p in rerolled['shop_items'] if p['shop_type'] == 0]
        bonus = run.get('chess_bonus',{}).get(str(chosen),(0,0))
        normals[0].update(id=chosen, atk=PIECES[chosen]['body'][0]+bonus[0], hp=PIECES[chosen]['body'][1]+bonus[1])
        run.update(last_uid=rerolled['last_uid'], shop_generation=rerolled['shop_generation'],
                   shop_items=[p for p in run['shop_items'] if p['shop_type'] != 0]+normals)
    elif ident == 205:
        effects['next_round_gold'] = effects.get('next_round_gold',0) + params[2]
    elif ident == 301:
        prior = effects.get('team_bonus',(0,0))
        effects['team_bonus'] = [prior[n]+v for n,v in enumerate(params[2])]
    elif ident == 302:
        if target['exp'] >= max(PIECES[target['chess_id']]['exp']):
            raise AutoChessError('autochess-prop-max-level')
        target['exp'] += params[0]
        target['star'] = prep._level(target)
    elif ident == 303:
        old = target['chess_id']
        new = _choose([i for i,p in PIECES.items() if p['star'] == PIECES[old]['star']+1],rng)
        bonuses = run.get('chess_bonus',{})
        for n,field in enumerate(('atk','hp')):
            target[field] += (PIECES[new]['body'][n] + bonuses.get(str(new),(0,0))[n]
                              - PIECES[old]['body'][n] - bonuses.get(str(old),(0,0))[n])
        target['chess_id'] = new
        target['star'] = prep._level(target)
    elif ident == 401:
        buffs = prep._buffs(target) + [PREPARATION_BUFFS[b['buff_id']] for b in run['buff_list']]
        if any((b['moment'],b['action_type']) == (1,7) for b in buffs):
            raise AutoChessError('autochess-duplicate-shield')
        run['last_uid'] += 1
        target.setdefault('buff_list',[]).append(dict(unique_id=run['last_uid'],buff_id=401,
            owner_type=0,source_type=1,source_uid=target['unique_id'],source_cfg_id=target['chess_id']))
    elif ident == 404:
        recipient = _choose([p for p in pieces if p is not target],rng)
        _add_stats(recipient,target['atk'],target['hp'])
        board.remove(target)
    elif ident == 405:
        p = _choose([p for p in run['shop_items'] if p['shop_type'] in (0,2)
                     and p['exp'] < max(PIECES[p['id']]['exp'])],rng)
        p['exp'] += params[0]
    else:
        raise AutoChessError('autochess-unknown-prop')


def buy_prop(run, uid, index):
    shop._prepare(run)
    offer = next((p for p in run['shop_items'] if p['shop_unique_id'] == uid and p['shop_type'] == 1),None)
    if not offer or offer['id'] not in PROPS:
        raise AutoChessError('autochess-shop-offer-absent')
    ident = offer['id']
    cfg = PROPS[ident]
    if run['stage_id'] < max(shop.PROP_START,cfg['unlock_stage']) or run['shop_level'] < cfg['star']:
        raise AutoChessError('autochess-prop-locked')
    free = run.get('free_prop',0)
    cost = 0 if free else cfg['shop_price']
    if run['gold'] < cost:
        raise AutoChessError('autochess-insufficient-gold')
    state = deepcopy(run)
    rng = Random(f"{state['shop_seed']}:{uid}:{state.get('preparation_sequence',0)}")
    extra = 0
    for owner in state['board_chess']:
        for b in prep._buffs(owner):
            if (b['moment'], b['action_type']) == (4,13):
                used = owner.get('prop_repeat_used',0)
                if not b['effective_time'] or used < b['effective_time']:
                    owner['prop_repeat_used'] = used+1
                    extra += b['param'][0]
    _effect(state,ident,index,rng)
    for _ in range(extra):
        trial = deepcopy(state)
        try:
            _effect(trial,ident,index,rng)
        except AutoChessError:
            continue
        state = trial
    prep._trigger(state,4)
    state['gold'] -= cost
    if free:
        state['free_prop'] -= 1
    state['prop_effects']['used_count'] = state['prop_effects'].get('used_count',0)+1
    state['shop_items'] = [i for i in state['shop_items'] if i['shop_unique_id'] != uid]
    return state
