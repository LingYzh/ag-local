"""Native 84/85 Citong battle entries and settlement over SQL role intents."""
from copy import deepcopy

from . import h09_quanzhou as engine
from . import h09_quanzhou_data as data
from . import h09_quanzhou_adapter as adapter
from . import h09_quanzhou_trial_data as trial_data
from .h08_chapter19_map import trial_hero
from .h08_battle_session import BattleSessionError
from ..network.battle_report import ModeReport

_SAND_STAGES = frozenset(data.SAND_BATTLES)
_SEA_RESOURCES = frozenset(data.SEA_BY_RESOURCE_STAGE)


def reserved(common):
    if type(common) is not dict:
        return False
    kind, dest = common.get('type'), common.get('dest')
    return (kind in (84, 85)
            or dest in data.SEA_STAGES or dest in _SEA_RESOURCES or dest in _SAND_STAGES)


def _refs(common, player_id, kind, dest):
    rows = common.get('hero_list')
    if type(rows) is not list or not rows or len(rows) > 3:
        raise BattleSessionError('quanzhou-team-invalid')
    result = []
    for row in rows:
        if type(row) is not dict or set(row) - {'hero_id', 'hero_type', 'owner_id'}:
            raise BattleSessionError('quanzhou-team-invalid')
        ident, hero_type = row.get('hero_id'), row.get('hero_type')
        owner = row.get('owner_id', 0)
        if (type(ident) is not int or ident <= 0 or type(hero_type) is not int
                or hero_type not in (1, 2) or type(owner) is not int
                or owner not in (0, player_id)):
            raise BattleSessionError('quanzhou-team-invalid')
        result.append({'hero_id': ident, 'hero_type': hero_type})
    if kind == 85:
        cfg = data.SAND_BATTLES.get(dest)
        expected = ([{'hero_id': trial, 'hero_type': 2}
                     for hero, trial in cfg['hero_list'] if hero and trial]
                    if cfg is not None else None)
        if result != expected:
            raise BattleSessionError('quanzhou-trial-team-invalid')
    elif any(row['hero_type'] != 1 for row in result):
        raise BattleSessionError('quanzhou-owned-team-required')
    return result


def _identity(kind, dest, activity, stage, bid, hero_refs):
    return {'kind': kind, 'dest': dest, 'stage': stage, 'activity': activity,
            'bid': bid, 'hero_refs': deepcopy(hero_refs)}


def enter(connection, frame, request, sessions):
    from .h08_seizure_battle import _account_state, _batch, _failure
    from .h08_battle_player import build_player
    session = None
    try:
        plan = connection._plan
        if not adapter.available(plan):
            return _failure(connection, frame)
        common = request.get('common_info')
        config = connection._base._broker._config
        if (type(common) is not dict or type(common.get('type')) is not int
                or common['type'] not in (84, 85)
                or type(request.get('is_restarted_battle')) is not int
                or request['is_restarted_battle'] != 0
                or type(common.get('battle_times', 1)) is not int
                or common.get('battle_times', 1) != 1
                or common.get('opts', []) not in ([], None)):
            raise BattleSessionError('quanzhou-battle-entry-invalid')
        kind, dest = common['type'], common.get('dest')
        if type(dest) is not int:
            raise BattleSessionError('quanzhou-stage-invalid')
        activity = common.get('activity_id', 0)
        if type(activity) is not int:
            raise BattleSessionError('quanzhou-activity-invalid')
        if kind == 84:
            cfg = data.SEA_STAGES.get(dest)
            if cfg is None or activity not in (0, data.CHILD_ACTIVITY_ID):
                raise BattleSessionError('quanzhou-sea-entry-invalid')
            stage = int(cfg['stage_id'])
        else:
            cfg = data.SAND_BATTLES.get(dest)
            if cfg is None or activity != data.CHILD_ACTIVITY_ID:
                raise BattleSessionError('quanzhou-sand-entry-invalid')
            stage = dest
        settings = plan._settings_store.snapshot()
        now = plan._now()
        values, _, _ = _account_state(plan, settings, now)
        values = adapter._seed_values(plan) | values
        values[11001] = adapter.activity_overlay(values.get(11001, {'activity_list': []}))
        if not adapter.activity_open(values, now):
            raise BattleSessionError('quanzhou-activity-closed')
        refs = _refs(common, config.user_id, kind, dest)
        if kind == 84:
            player = build_player(values, common, config.user_id,
                channel=config.channel_id, server=config.server_id)
        else:
            # Type-85 battle entry uses the exact current-PC standard cards;
            # no persistent hero record is inserted into the user's save.
            trial_cards = [trial_hero(trial_id, trial_data.TRIAL_DATA)
                           for hero_id, trial_id in cfg['hero_list'] if hero_id and trial_id]
            player = {'player_info': {'player_id': config.user_id,
                'player_battle_info': {'channel': config.channel_id,
                    'server': config.server_id, 'level': values[12009]['user_level'],
                    'hero_list': trial_cards}}}
        session = sessions.issue(connection, config.user_id, stage_id=stage,
            wire_dest=dest, mode='quanzhou', selection_snapshot={
                'save_id': plan._sqlite_runtime.store.save_id, 'kind': kind,
                'dest': dest, 'activity': activity, 'hero_refs': deepcopy(refs)})
        session.hero_ids = tuple(row['hero_id'] for row in refs)
        identity = _identity(kind, dest, activity, stage, session.battle_id, refs)
        transaction, _dto, notes, _rewards = adapter.preview(
            plan, settings, now, engine.ACTION_BATTLE_BEGIN, identity)
        rows = [(54031, 'p54_pb.sc_54031', {'result': 0}),
                (54003, 'p54_pb.sc_54003', player),
                (54007, 'p54_pb.sc_54007', {'battle_start': {
                    'result': 0, 'battle_id': session.battle_id,
                    'battle_server_ip': '127.0.0.1',
                    'battle_server_port': str(plan._battle_udp_port)}})]
        rows = [*notes, *rows]
        return _batch(connection, frame, rows, transaction=transaction,
                      revision=settings['revision'])
    except (BattleSessionError, engine.QuanzhouError, ValueError, KeyError, TypeError):
        if session is not None:
            sessions.cancel(session)
        return _failure(connection, frame)


def settle(connection, frame, session, sessions):
    from .h08_seizure_battle import _batch, _failure
    plan = connection._plan
    if (session.owner is not connection or session.player_id != connection._base._broker._config.user_id
            or type(session.selection_snapshot) is not dict
            or session.selection_snapshot.get('save_id') != plan._sqlite_runtime.store.save_id):
        return _failure(connection, frame)
    if session.settled:
        cached = deepcopy(session.response[-1])
        if (type(cached) in (list, tuple) and len(cached) == 3
                and cached[0] == 54033 and type(cached[2]) is dict
                and type(cached[2].get('battle_result')) is dict):
            cached[2]['battle_result']['all_drop_list'] = []
        return _batch(connection, frame, [cached])
    report = session.report
    if (type(report) is not ModeReport or report.battle_id != session.battle_id
            or report.player_id != session.player_id):
        return _failure(connection, frame)
    settings, now = plan._settings_store.snapshot(), plan._now()
    projector = adapter._current(plan, adapter._seed_values(plan))
    state = projector.current(adapter._seed_values(plan), user_level=adapter._user_level(adapter._seed_values(plan)))
    current = state.get('latest')
    if (type(current) is not dict or current.get('bid') != session.battle_id
            or current.get('kind') != session.selection_snapshot['kind']
            or current.get('dest') != session.selection_snapshot['dest']
            or current.get('activity') != session.selection_snapshot['activity']):
        return _failure(connection, frame)
    identity = {key: deepcopy(current[key]) for key in (
        'kind', 'dest', 'stage', 'activity', 'bid', 'hero_refs')}
    body = {'identity': identity, 'outcome': report.outcome,
            'report': {'elapsed_ms': report.elapsed_ms}}
    try:
        transaction, _dto, notes, rewards = adapter.preview(
            plan, settings, now, engine.ACTION_BATTLE_SETTLE, body)
    except (engine.QuanzhouError, ValueError):
        return _failure(connection, frame)
    first_clear = (report.outcome == 1 and identity['kind'] == 84
                   and identity['dest'] not in state['sea_completed'])
    reward_rows = rewards if first_clear else []
    battle_result = {'battle_id': session.battle_id, 'result': report.outcome,
        'dest': session.wire_dest, 'timestamp': now,
        'clear_times': int(report.outcome == 1), 'target_times': 1,
        'use_seconds': report.elapsed_ms // 1000,
        'star_list': [], 'hero_id_list': list(session.hero_ids),
        'all_drop_list': ([{'battle_times': 1, 'gain_list': deepcopy(reward_rows),
                            'extra_list': []}] if reward_rows else [])}
    rows = [*notes, (54033, 'p54_pb.sc_54033', {
        'result': 0, 'battle_result': battle_result})]
    frames = _batch(connection, frame, rows, transaction=transaction,
                    revision=settings['revision'])
    sessions.mark_settled(session, tuple(deepcopy(rows)))
    return frames


__all__ = ['reserved', 'enter', 'settle']
