"""Resolve the fixed PC 89104 preparation move and return the whole visible board."""
from .h09_autochess_progress import AutoChessError
from .h09_autochess_shop_data import PIECES


def change_team(run, moves):
    if run['state'] != 1 or run['game_type'] != 0:
        raise AutoChessError('autochess-not-preparing')
    pieces = run['board_chess'] + run['bench_chess']
    positions = {p['unique_id']: p['index'] for p in pieces}
    cells = [p['index'] for p in run['board_chess']]
    if (len(positions) != len(pieces) or len(set(cells)) != len(cells)
            or any(type(cell) is not int or not 1 <= cell <= 5 for cell in cells)
            or any(p['index'] != 0 for p in run['bench_chess'])):
        raise AutoChessError('autochess-invalid-saved-board')
    move_to = {m['key']: m['value'] for m in moves}
    if (len(move_to) != len(moves) or not move_to.keys() <= positions.keys()
            or any(type(v) is not int or not 1 <= v <= 5 for v in move_to.values())
            or len(set(move_to.values())) != len(move_to)):
        raise AutoChessError('autochess-invalid-board-change')
    # A drag may name only the moving piece. Follow the chain of incoming
    # moves to resolve the vacated cell, including a bench origin at zero.
    vacated = {destination: positions[uid] for uid, destination in move_to.items()}
    board, bench = [], []
    for p in pieces:
        uid = p['unique_id']
        position = move_to.get(uid, positions[uid])
        if uid not in move_to:
            while position in vacated:
                position = vacated[position]
        piece = dict(p, index=position)
        (board if position else bench).append(piece)
    board.sort(key=lambda p: p['index'])
    bench.sort(key=lambda p: p['unique_id'])
    return (dict(run, board_chess=board, bench_chess=bench),
            {'result': 0, 'chess_list': [{'key': p['unique_id'], 'value': p['index']} for p in board]})


def merge(run, source_uid, loss_uid):
    if run['state'] != 1 or run['game_type'] != 0:
        raise AutoChessError('autochess-not-preparing')
    by_uid = {p['unique_id']: p for p in run['board_chess'] + run['bench_chess']}
    if source_uid == loss_uid or source_uid not in by_uid or loss_uid not in by_uid:
        raise AutoChessError('autochess-invalid-merge-id')
    source, loss = by_uid[source_uid], by_uid[loss_uid]
    if source['chess_id'] != loss['chess_id'] or source['chess_id'] not in PIECES:
        raise AutoChessError('autochess-merge-incompatible')
    thresholds = PIECES[source['chess_id']]['exp']
    if not thresholds or source['exp'] >= max(thresholds):
        raise AutoChessError('autochess-already-max-level')
    exp = source['exp'] + loss['exp']
    upgraded = dict(source, exp=exp, star=1+sum(exp >= n for n in thresholds),
                    atk=source['atk'] + loss['atk'], hp=source['hp'] + loss['hp'])
    updated = dict(run)
    for name in ('board_chess', 'bench_chess'):
        updated[name] = [upgraded if p['unique_id'] == source_uid else p
                         for p in run[name] if p['unique_id'] != loss_uid]
    return updated
