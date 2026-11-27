"""Phase-one PvE preparation shop. Session seed and cursor survive reconnects."""
from random import Random

from .h09_autochess_progress import AutoChessError, start
from .h09_autochess_shop_data import EXTRA_EXP_STAGES, PIECES, PROP_START, PROPS, STAR_RATES


def open_shop(provider, stage_id, seed, *, uid_floor=0):
    if type(seed) is not int or not 0 < seed < 2**64:
        raise AutoChessError('autochess-shop-seed-invalid')
    run = start(provider, stage_id)
    run.update(gold=10, shop_level=1, shop_seed=seed, shop_generation=0,
               last_uid=uid_floor, shop_items=[], board_chess=[], bench_chess=[], buff_list=[])
    return _restock(run)


def _prepare(run):
    if run['state'] != 1 or run['game_type'] != 0:
        raise AutoChessError('autochess-shop-not-preparing')


def _restock(run):
    level = run['shop_level']
    rates = STAR_RATES[level]
    generation = run['shop_generation'] + 1
    rng = Random(f"{run['shop_seed']}:{generation}")
    held = {(row['shop_type'], row['index']): row for row in run['shop_items'] if row['is_lock']}
    offers = []
    uid = run['last_uid']
    exp = 3 if run['stage_id'] in EXTRA_EXP_STAGES else 1
    types = [0] * 4
    if run['stage_id'] >= PROP_START:
        types.extend([1, 1])
    positions = [0, 0]
    for kind in types:
        positions[kind] += 1
        index = positions[kind]
        if (kind, index) in held:
            offers.append(held[kind, index])
            continue
        if kind == 0:
            star = rng.choices([s for s, _ in rates], weights=[w for _, w in rates])[0]
            chosen = rng.choice([i for i, p in PIECES.items() if p['star'] == star])
            attack, hp = PIECES[chosen]['body']
            extra_attack, extra_hp = run.get('chess_bonus', {}).get(str(chosen), (0, 0))
            attack += extra_attack
            hp += extra_hp
        else:
            chosen = rng.choice([i for i,p in PROPS.items() if p['star'] <= level
                                 and p['unlock_stage'] <= run['stage_id']])
            attack, hp = 0, 0
        uid += 1
        offers.append(dict(shop_unique_id=uid, shop_type=kind, index=index, id=chosen,
                           is_lock=0, atk=attack, hp=hp, exp=exp if kind == 0 else 1))
    offers.extend(row for row in run['shop_items'] if row['shop_type'] == 2)
    return dict(run, shop_items=offers, shop_generation=generation, last_uid=uid)


def refresh(run):
    _prepare(run)
    if run.get('free_refresh', 0) > 0:
        return _restock(dict(run, free_refresh=run['free_refresh'] - 1))
    if run['gold'] < 1:
        raise AutoChessError('autochess-insufficient-gold')
    return _restock(dict(run, gold=run['gold'] - 1))


def lock(run, flag, uids):
    _prepare(run)
    if type(flag) is not int or flag not in (0, 1):
        raise AutoChessError('autochess-lock-invalid')
    selected = set(uids)
    if not selected <= {i['shop_unique_id'] for i in run['shop_items']}:
        raise AutoChessError('autochess-shop-offer-absent')
    return dict(run, shop_items=[dict(i, is_lock=flag) if i['shop_unique_id'] in selected else i
                                 for i in run['shop_items']])


def wire_offers(run):
    records = []
    for row in run['shop_items']:
        record = {k: row[k] for k in ('shop_type', 'shop_unique_id', 'index', 'id', 'is_lock')}
        record['chess_attr_list'] = [{'key': k, 'value': row[field]}
                                     for k, field in enumerate(('atk', 'hp', 'exp'), 1)]
        records.append(record)
    return records

