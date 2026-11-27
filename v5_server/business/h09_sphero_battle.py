"""Fixed-client type-66 SP Hero stages on the shared battle/SQLite path."""
from copy import deepcopy

from . import h09_sphero_data as data
from . import h09_sphero_adapter as adapter
from .h08_battle_session import BattleSessionError
from ..network.battle_report import ModeReport

MODE = 'sphero'


def reserved(common):
    return type(common) is dict and (common.get('type') == 66 or common.get('dest') in data.STAGE_IDS)


def _validate_common(common, request, player_id):
    if type(common) is not dict:
        raise BattleSessionError('sphero-common-invalid')
    stage_id = common.get('dest')
    if type(stage_id) is not int or stage_id not in data.STAGE_IDS:
        raise BattleSessionError('sphero-stage-invalid')
    stage = data.STAGES[stage_id]
    expected = {'type': 66, 'activity_id': data.ACTIVITY_ID, 'dest': stage_id,
                'battle_times': 1, 'index': 0, 'battle_vs': 305,
                'cooperate_unique_skill_id': 0, 'cooperate_unique_skill_level': 1}
    for key, value in expected.items():
        if common.get(key, 0 if key == 'index' else None) != value:
            raise BattleSessionError('sphero-common-invalid')
    if request.get('is_restarted_battle') != 0 or common.get('opts', []) != []:
        raise BattleSessionError('sphero-entry-invalid')
    refs = common.get('hero_list')
    if type(refs) is not list or len(refs) != 1:
        raise BattleSessionError('sphero-team-invalid')
    ref = refs[0]
    if (type(ref) is not dict or set(ref) - {'hero_id', 'hero_type', 'owner_id'}
            or ref.get('hero_id') != stage['hero_list'][0][1] or ref.get('hero_type') != 2
            or ref.get('owner_id', 0) not in (0, player_id)):
        raise BattleSessionError('sphero-team-invalid')
    return stage_id


def enter(connection, frame, request, sessions):
    from .h08_seizure_battle import _batch, _failure
    session = None
    try:
        plan = connection._plan
        if not adapter.available(plan):
            raise BattleSessionError('sphero-sqlite-required')
        config = connection._base._broker._config
        common = request.get('common_info')
        stage_id = _validate_common(common, request, config.user_id)
        status = adapter.current(plan)
        if status is None or not adapter.entry_allowed(status, stage_id):
            raise BattleSessionError('sphero-state-unavailable')
        from .h08_chapter19_map import trial_hero
        trial_id = data.STAGES[stage_id]['hero_list'][0][1]
        player = {'player_info': {'player_id': config.user_id, 'player_battle_info': {
            'channel': config.channel_id, 'server': config.server_id,
            'level': 1, 'hero_list': [trial_hero(trial_id, data.TRIAL_DATA)]}}}
        session = sessions.issue(connection, config.user_id, stage_id=stage_id,
            mode=MODE, selection_snapshot={'save_id': plan._sqlite_runtime.store.save_id,
                'activity_id': data.ACTIVITY_ID, 'stage_id': stage_id})
        session.hero_ids = (trial_id,)
        rows = [(54031, 'p54_pb.sc_54031', {'result': 0}),
                (54003, 'p54_pb.sc_54003', player),
                (54007, 'p54_pb.sc_54007', {'battle_start': {'result': 0,
                    'battle_id': session.battle_id, 'battle_server_ip': '127.0.0.1',
                    'battle_server_port': str(plan._battle_udp_port)}})]
        return _batch(connection, frame, rows)
    except (BattleSessionError, ValueError, KeyError, TypeError):
        if session is not None:
            sessions.cancel(session)
        return _failure(connection, frame)


def settle(connection, frame, session, sessions):
    from .h08_seizure_battle import _batch, _failure
    plan = connection._plan
    selected = session.selection_snapshot if type(session.selection_snapshot) is dict else {}
    if (session.owner is not connection
            or session.player_id != connection._base._broker._config.user_id
            or session.mode != MODE or session.stage_id not in data.STAGE_IDS
            or selected.get('save_id') != plan._sqlite_runtime.store.save_id
            or selected.get('activity_id') != data.ACTIVITY_ID):
        return _failure(connection, frame)
    if session.settled:
        cached = deepcopy(session.response[-1])
        cached[2]['battle_result']['all_drop_list'] = []
        return _batch(connection, frame, [cached])
    report = session.report
    if (type(report) is not ModeReport or report.battle_id != session.battle_id
            or report.player_id != session.player_id):
        return _failure(connection, frame)
    settings, now = plan._settings_store.snapshot(), plan._now()
    event = {'battle_id': session.battle_id, 'stage_id': session.stage_id,
             'outcome': report.outcome, 'elapsed_ms': report.elapsed_ms,
             'logical_day': plan._logical_daily_sign_day(now).isoformat()}
    try:
        tx, dto, notes = adapter.preview(plan, settings, now, event)
    except ValueError:
        return _failure(connection, frame)
    reward_items = deepcopy(dto['effects']['items'])
    result_body = {'battle_id': session.battle_id, 'result': report.outcome,
        'dest': session.stage_id, 'timestamp': now,
        'clear_times': int(report.outcome == 1), 'target_times': 1,
        'use_seconds': report.elapsed_ms // 1000, 'star_list': [],
        'hero_id_list': list(session.hero_ids),
        'all_drop_list': ([{'battle_times': 1, 'gain_list': reward_items,
                            'extra_list': []}] if reward_items else [])}
    rows = [*notes, (54033, 'p54_pb.sc_54033', {'result': 0, 'battle_result': result_body})]
    frames = _batch(connection, frame, rows, transaction=tx, revision=settings['revision'])
    sessions.mark_settled(session, tuple(deepcopy(rows)))
    return frames
