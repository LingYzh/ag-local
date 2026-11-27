"""Phase-one board trades and their native preparation skills."""
from copy import deepcopy
from random import Random

from .h09_autochess_progress import AutoChessError
from .h09_autochess_shop_data import PIECES, PREPARATION_BUFFS


def _level(piece):
    return 1 + sum(piece['exp'] >= n for n in PIECES[piece['chess_id']]['exp'])


def _buffs(piece):
    rows = PIECES[piece['chess_id']]['level_buffs']
    ids = list(rows[_level(piece)-1]) + [v['buff_id'] for v in piece.get('buff_list', [])]
    return [PREPARATION_BUFFS[i] for i in dict.fromkeys(ids) if i in PREPARATION_BUFFS]


def _targets(board, owner, selector, rng):
    others = [p for p in board if p['unique_id'] != owner['unique_id']]
    if selector == 111:
        return [p for p in board if p['unique_id'] == owner['unique_id']]
    if selector == 112:
        return board
    if selector in (114, 117):
        candidates = board if selector == 114 else others
        return [rng.choice(candidates)] if candidates else []
    if selector == 120:
        return [p for p in others if abs(p['index']-owner['index']) == 1]
    if selector == 124:
        return board[:1]
    if selector == 151:
        return [p for p in board if any((b['moment'], b['action_type']) == (1,7) for b in _buffs(p))]
    raise AutoChessError('autochess-unknown-preparation-target')


def _apply(run, board, owner, buff, rng):
    effect, params = buff['action_type'], buff['param']
    if effect == 5:
        for piece in _targets(board, owner, params[0], rng):
            piece['atk'] += params[2][0]
            piece['hp'] += params[2][1]
    elif effect == 6:
        mode, key, amount = params
        field = {1:'gold', 16:'free_refresh', 17:'free_prop'}[key]
        run[field] = amount + (run.get(field, 0) if mode == 1 else 0)
    elif effect == 4 and params[0] == 2:
        for ident in params[1]:
            _apply(run, board, owner, PREPARATION_BUFFS[ident], rng)
    else:
        raise AutoChessError('autochess-unknown-preparation-skill')


def _trigger(run, moment, actor=None):
    board = sorted(run['board_chess'], key=lambda p: p['index'])
    owners = board + ([actor] if moment == 5 and actor is not None else [])
    active = [(p,b) for p in owners for b in _buffs(p) if b['moment'] == moment]
    repeat = 1 + sum(b['param'][0] for _,b in active if moment == 10 and b['action_type'] == 14)
    run['preparation_sequence'] = run.get('preparation_sequence', 0) + 1
    rng = Random(f"{run['shop_seed']}:{run['preparation_sequence']}:{moment}")
    for p,buff in active:
        if buff['action_type'] in (13,14):
            continue
        if buff['enum'] == 111 and p is not actor or buff['enum'] == 113 and p is actor:
            continue
        for _ in range(repeat):
            _apply(run, board, p, buff, rng)


def buy_piece(run, shop_type, offer_id, index):
    if run['state'] != 1 or run['game_type'] != 0 or shop_type not in (0,2) or not 1 <= index <= 5:
        raise AutoChessError('autochess-invalid-piece-purchase')
    state = deepcopy(run)
    offer = next((r for r in state['shop_items'] if r['shop_unique_id'] == offer_id
                  and r['shop_type'] == shop_type), None)
    if offer is None or offer['id'] not in PIECES:
        raise AutoChessError('autochess-shop-offer-absent')
    cfg = PIECES[offer['id']]
    price = 0 if shop_type == 2 else cfg['shop_price']
    if state['gold'] < price:
        raise AutoChessError('autochess-insufficient-gold')
    piece = next((p for p in state['board_chess'] if p['index'] == index), None)
    if piece is None:
        state['last_uid'] += 1
        piece = dict(unique_id=state['last_uid'], chess_id=offer['id'], index=index, exp=0, atk=0, hp=0)
        state['board_chess'].append(piece)
    elif piece['chess_id'] != offer['id'] or piece['exp'] >= max(cfg['exp']):
        raise AutoChessError('autochess-incompatible-purchase-target')
    for field in ('exp','atk','hp'):
        piece[field] += offer[field]
    piece['star'] = _level(piece)
    state['shop_items'].remove(offer)
    state['gold'] -= price
    _trigger(state, 3, piece)
    return state


def sell_piece(run, uid):
    if run['state'] != 1 or run['game_type'] != 0:
        raise AutoChessError('autochess-not-preparing')
    state = deepcopy(run)
    for name in ('board_chess','bench_chess'):
        for i,piece in enumerate(state[name]):
            if piece['unique_id'] == uid:
                state[name].pop(i)
                state['gold'] += PIECES[piece['chess_id']]['sell_price'][_level(piece)-1]
                _trigger(state, 5, piece)
                return state
    raise AutoChessError('autochess-sold-piece-absent')


def prepare_end(run):
    if run['state'] != 1 or run['game_type'] != 0 or run['bench_chess']:
        raise AutoChessError('autochess-board-not-ready')
    prepared = deepcopy({k:v for k,v in run.items() if k not in ('prepare_snapshot','pending_round','replay_info')})
    prepared['prepare_snapshot'] = deepcopy({k: v for k, v in prepared.items() if k != 'last_replay'})
    prepared['state'] = 2
    _trigger(prepared, 10)
    return prepared


def start_round(run):
    if run['state'] != 1 or run['game_type'] != 0:
        raise AutoChessError('autochess-round-not-ready')
    state = deepcopy(run)
    for p in state['board_chess'] + state['bench_chess']:
        p.pop('prop_repeat_used', None)
    _trigger(state, 9)
    return state

