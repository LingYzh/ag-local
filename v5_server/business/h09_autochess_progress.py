"""Phase-one PvE progress from a server-generated round and its recorded replay."""
from copy import deepcopy
from dataclasses import dataclass

from .h09_autochess_progress_data import MEDALS, STAGES, TASKS


class AutoChessError(ValueError):
    pass


def _rows(provider, field):
    rows = provider.get(field, [])
    if type(rows) is not list or any(type(r) is not dict or type(r.get('id')) is not int
                                    or r['id'] <= 0 for r in rows):
        raise AutoChessError('autochess-invalid-' + field)
    by_id = {row['id']: row for row in rows}
    if len(by_id) != len(rows):
        raise AutoChessError('autochess-duplicate-' + field)
    return by_id


def cleared(provider):
    rows = _rows(provider, 'stage_list')
    if any(type(r.get('time')) is not int or r['time'] < 0 for r in rows.values()):
        raise AutoChessError('autochess-stage-time-invalid')
    return {k for k, row in rows.items() if k in STAGES and row['time'] > 0}


def start(provider, stage):
    if type(stage) is not int or stage not in STAGES:
        raise AutoChessError('autochess-stage-unavailable')
    cfg = STAGES[stage]
    if {cfg['prev_stage'], cfg['prev_area']} - {0} - cleared(provider):
        raise AutoChessError('autochess-stage-locked')
    return {'stage_id': stage, 'round': 1, 'hp': cfg['defeat_num'], 'win_count': 0,
            'state': 1, 'game_type': 0}


def expected_enemy(run):
    cfg = STAGES[run['stage_id']]
    if run['stage_id'] == 303 and run['win_count'] >= 4:
        return 130399
    regular = [i for i in cfg['enemies'] if i != 130399]
    return regular[min(run['round'], len(regular)) - 1]


def record_round(run, replay):
    """The combat engine owns this call. cs_89126 carries only game_type."""
    if run['game_type'] != 0 or run['state'] not in (1, 2):
        raise AutoChessError('autochess-round-already-pending')
    if (type(replay) is not dict or replay.get('game_type') != 0
            or type(replay.get('battle_uid')) is not int or not 0 < replay['battle_uid'] < 2**64
            or type(replay.get('result')) is not int or replay['result'] not in (0, 1, 2, 3)):
        raise AutoChessError('autochess-replay-invalid')
    outcome = replay['result']
    stage = run['stage_id']
    state = (4 if outcome == 1 and run['win_count'] + 1 == STAGES[stage]['win_num']
             else 5 if outcome == 2 and run['hp'] == 1 else 3)
    pending = {'stage_id': stage, 'round': run['round'], 'battle_uid': replay['battle_uid'],
               'enemy_team_id': expected_enemy(run), 'result': outcome, 'state': state}
    return dict(run, state=state, pending_round=pending, replay_info=deepcopy(replay))


@dataclass(frozen=True)
class Settlement:
    run: dict
    provider: dict
    first: int | None
    items: tuple


def settle(provider, run, now):
    pending = run.get('pending_round')
    if type(pending) is not dict or run['state'] not in (3, 4, 5):
        raise AutoChessError('autochess-round-not-pending')
    replay = run['replay_info']
    expected = record_round(dict(run, state=2), replay)
    if expected['pending_round'] != pending or expected['state'] != run['state']:
        raise AutoChessError('autochess-pending-round-mismatch')
    if type(now) is not int or not 0 < now <= 0xffffffff:
        raise AutoChessError('autochess-clear-time-invalid')
    updated = dict(run)
    del updated['pending_round'], updated['replay_info']
    updated['win_count'] += int(pending['result'] == 1)
    updated['hp'] -= int(pending['result'] == 2)
    updated['state'] = 0 if run['state'] in (4, 5) else 1
    if updated['state'] == 1:
        updated['round'] += 1
    stage = run['stage_id']
    if run['state'] != 4 or stage in cleared(provider):
        return Settlement(updated, provider, None, ())
    progress = deepcopy(provider)
    stages = _rows(progress, 'stage_list')
    stages[stage] = {'id': stage, 'time': now}
    progress['stage_list'] = sorted(stages.values(), key=lambda row: (-row['time'], row['id']))
    completed = cleared(progress)
    medals = _rows(progress, 'medal')
    for ident, gates in MEDALS.items():
        if ident not in medals and set(gates) <= completed:
            medals[ident] = {'id': ident, 'level': 1, 'unlock_time': now, 'upgrade_time': 0}
    if medals:
        progress['medal'] = sorted(medals.values(), key=lambda row: (-row['unlock_time'], row['id']))
    reward = STAGES[stage]['drop_item']
    return Settlement(updated, progress, stage, (tuple(reward),) if reward else ())


def task_updates(provider, tasks, *, now, claimed):
    done = cleared(provider)
    counts = {300: sum(STAGES[i]['drop_item'][1] for i in done if STAGES[i]['drop_item'][:1] == [80]),
              390001: sum(STAGES[i]['is_challenge'] == 1 for i in done),
              390008: sum(set(gates) <= done and any(not STAGES[i]['is_challenge'] for i in gates)
                          for gates in MEDALS.values())}
    changes = {}
    for ident in TASKS:
        if ident not in tasks:
            continue
        row, rule = tasks[ident], TASKS[ident]
        if (ident in claimed or row['complete_flag'] or
                0 < row.get('expired_timestamp', 0) <= now):
            continue
        new = min(rule['need'], counts[rule['condition']])
        if new > row['progress']:
            changes[ident] = new
    return changes

