"""Owned p49 battles using the existing SQL role transaction and battle lease.

The reviewed client applies artifacts and saved HP in BattleChessStageTemplate.
The opted-in HP field mapping is from frozen APC; missing reports preserve
known HP instead of manufacturing a full-health row.
"""
from copy import deepcopy

from v5_server.business import h09_warchess as chess
from v5_server.business import h09_warchess_adapter as adapter
from v5_server.business.h08_battle_session import BattleSessionError
from v5_server.network.battle_report import ModeReport

STAGES = frozenset(int(stage) for stage in chess.CFG['stages'])
_PLAYER_PROVIDERS = frozenset({13009, 46011, 12009, 50001, 73001})


def reserved(common):
    return (type(common) is dict and
            (common.get('type') == 15 or
             type(common.get('dest')) is int and common['dest'] in STAGES))


def _state(plan, settings, now):
    from v5_server.business.h07_gear_rpc import _seed_values
    values = dict(_seed_values(plan))
    _, _, initial, sources = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False)
    overlays = {}
    own, _, _, _ = plan._role_projection(
        now, settings, initial, sources, provider_overlays=overlays,
        provider_commands=_PLAYER_PROVIDERS)
    values.update(overlays)
    values[14009] = own
    return values, initial, sources


def _preview(plan, settings, now, kind, body):
    values, initial, sources = _state(plan, settings, now)
    current = adapter._current(plan, values)
    chapter = current._run['chapter'] if current._run is not None else None
    context = adapter._context_for_chapter(plan, values, chapter)
    values[-49] = context
    tx = chess.make_intent(current, kind, body, now, values[14009], values,
        receipts=context['receipts'], save_id=context['save_id'])
    candidate = deepcopy(settings)
    candidate['role_transactions'].append(tx)
    private = {chess.REPLAY_KEY: None}
    plan._role_projection(now, candidate, initial, sources,
        provider_commands=set(), private_projectors=private)
    dto = private[chess.REPLAY_KEY]
    if (type(dto) is not dict or set(dto) !=
            {'response', 'notifications', 'claims', 'rewards', 'changed'}
            or type(dto['response']) is not dict or type(dto['notifications']) is not list
            or dto['claims'] or dto['rewards'] or dto['changed'] is not True):
        raise ValueError('warchess-battle-private-response')
    from v5_server.business.h07_gear_rpc import _seed_values
    from v5_server.business.h07_task_rewards import task_progress_notifications
    notes = deepcopy(dto['notifications'])
    if any(command not in (49011, 49013) or message != f'p49_pb.sc_{command}'
           for command, message, _ in notes):
        raise ValueError('warchess-battle-notification')
    tasks = task_progress_notifications(_seed_values(plan), settings, candidate, now,
        checkpoint=plan._sqlite_runtime.task_checkpoint)
    if tasks is not None:
        notes.append(tasks)
    return tx, dto['response'], notes, values


def _business_error(error):
    from v5_server.business.h08_battle_player import BattlePlayerError
    return (isinstance(error, (BattleSessionError, BattlePlayerError))
            or adapter._rejected(str(getattr(error, 'code', error))))


def enter(connection, frame, request, sessions):
    from v5_server.business.h08_battle_player import build_player
    from v5_server.business.h08_seizure_battle import _batch, _failure
    session = None
    try:
        plan = connection._plan
        runtime = adapter._runtime(plan)
        common = request['common_info']
        if (type(request.get('is_restarted_battle')) is not int
                or request['is_restarted_battle'] != 0 or type(common) is not dict
                or common.get('type') != 15 or common.get('dest') not in STAGES
                or type(common.get('battle_vs', 305)) is not int
                or common.get('battle_vs', 305) != 305 or common.get('opts', [])):
            raise BattleSessionError('warchess-battle-entry-out-of-scope')
        settings = plan._settings_store.snapshot()
        now = plan._now()
        values, _, _ = _state(plan, settings, now)
        current = adapter._current(plan, values)
        run = current._run
        if run is None:
            raise BattleSessionError('warchess-battle-no-run')
        config = connection._base._broker._config
        player = build_player(values, common, config.user_id,
                              channel=config.channel_id, server=config.server_id)
        session = sessions.issue(connection, config.user_id, stage_id=common['dest'],
                                 mode='warchess', selection_snapshot={})
        session.hero_ids = tuple(row['hero_id'] for row in common['hero_list'])
        body = {'save_id': runtime.store.save_id, 'run': run['id'],
            'chapter': run['chapter'], 'type': common['type'], 'stage_id': common['dest'],
            'index': common.get('index', 0), 'battle_times': common.get('battle_times', 1),
            'activity_id': common['activity_id'], 'hero_ids': list(session.hero_ids),
            'bid': session.battle_id}
        tx, identity, notes, _ = _preview(plan, settings, now, 'warchess_battle_enter', body)
        session.selection_snapshot = {'identity': deepcopy(identity)}
        rows = [*notes, (54031, 'p54_pb.sc_54031', {'result': 0}),
            (54003, 'p54_pb.sc_54003', player),
            (54007, 'p54_pb.sc_54007', {'battle_start': {
                'result': 0, 'battle_id': session.battle_id,
                'battle_server_ip': '127.0.0.1',
                'battle_server_port': str(plan._battle_udp_port)}})]
        return _batch(connection, frame, rows, transaction=tx, revision=settings['revision'])
    except Exception as error:
        if session is not None:
            sessions.cancel(session)
        if _business_error(error):
            return _failure(connection, frame)
        raise


def settle(connection, frame, session, sessions):
    from v5_server.business.h07_gear_rpc import _seed_values
    from v5_server.business.h08_seizure_battle import _batch, _failure
    try:
        plan = connection._plan
        adapter._runtime(plan)
        current = adapter._current(plan, _seed_values(plan))
        selected = session.selection_snapshot
        if type(selected) is not dict or type(selected.get('identity')) is not dict:
            raise BattleSessionError('warchess-battle-selection-invalid')
        identity = selected['identity']
        if (identity.get('save_id') != plan._sqlite_runtime.store.save_id
                or identity.get('bid') != session.battle_id
                or identity.get('stage_id') != session.stage_id
                or identity.get('hero_ids') != list(session.hero_ids)):
            raise BattleSessionError('warchess-battle-selection-invalid')
        if session.settled:
            if current.private_state_dto() != selected.get('settled_state'):
                raise BattleSessionError('warchess-battle-receipt-stale')
            # Economic/provider notifications cannot be replayed after an ACK.
            return _batch(connection, frame, [deepcopy(session.response[-1])])
        if type(session.report) is not ModeReport:
            raise BattleSessionError('warchess-battle-report-not-ready')
        settings = plan._settings_store.snapshot()
        now = plan._now()
        characters = (None if session.report.characters is None else
            [{'hero_id': hero, 'hero_blood': hp, 'hero_max_blood': maximum}
             for hero, hp, maximum in session.report.characters])
        tx, response, notes, _ = _preview(plan, settings, now, 'warchess_battle_result',
            {'identity': deepcopy(identity), 'result': session.report.outcome, 'characters': characters})
        if response != {'result': 0}:
            raise ValueError('warchess-battle-result-response')
        result = {'battle_id': session.battle_id, 'result': session.report.outcome,
            'dest': session.stage_id, 'timestamp': now,
            'clear_times': int(session.report.outcome == 1), 'target_times': 1,
            'use_seconds': session.report.elapsed_ms // 1000, 'star_list': [],
            'all_drop_list': [{'battle_times': 1, 'gain_list': [], 'extra_list': []}],
            'hero_id_list': list(session.hero_ids)}
        rows = [*notes, (54033, 'p54_pb.sc_54033', {'result': 0, 'battle_result': result})]
        frames = _batch(connection, frame, rows, transaction=tx, revision=settings['revision'])
        selected['settled_state'] = adapter._current(plan, _seed_values(plan)).private_state_dto()
        sessions.mark_settled(session, tuple(deepcopy(rows)))
        return frames
    except Exception as error:
        if _business_error(error):
            return _failure(connection, frame)
        raise
