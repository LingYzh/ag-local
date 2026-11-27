"""Native teaching NPC battles; original4031170 keeps its captured route."""
from copy import deepcopy

from . import h09_teaching_data as data
from . import h09_teaching_player as player
from . import h09_teaching_progress as progress
from .h08_battle_session import BattleSessionError
from ..network.battle_report import ModeReport

MODE = 'teaching'
STAGES = progress.MEMBER_IDS


def reserved(common):
    if type(common) is not dict or common.get('dest') == player.LEGACY_STAGE_ID:
        return False
    dest = common.get('dest')
    return common.get('type') in (12, 13) or (
        type(dest) is int and (dest in STAGES or dest == 6020304))


def _reject(code):
    raise BattleSessionError('teaching-battle-' + code)


def _business_error(error):
    return isinstance(error, (BattleSessionError, player.TeachingPlayerError)) or (
        type(error) is ValueError and str(error).startswith(('teaching-owner-',
            'teaching-progress-', 'teaching-')))


def _count(observed, stage_id):
    values = dict(observed['values'])
    from . import h09_teaching_owner as owner
    owner.render_into(observed['projector'], values)
    count = progress.clear_times(stage_id, values)
    if count is None:
        _reject('inherited-progress-unknown')
    return count


def enter(connection, frame, request, sessions):
    from . import h09_teaching_adapter as adapter
    from . import h09_teaching_receipts as receipts
    from .h09_sqlite_store import canonical
    from .h08_seizure_battle import _batch, _failure
    session = None
    try:
        if (type(request.get('is_restarted_battle')) is not int
                or request['is_restarted_battle'] != 0 or type(request.get('common_info')) is not dict):
            _reject('request-invalid')
        common = request['common_info']
        stage_id = common.get('dest')
        if type(stage_id) is not int or stage_id not in STAGES:
            _reject('stage-invalid')
        plan, now = connection._plan, connection._plan._now()
        settings = plan._settings_store.snapshot()
        observed = adapter.observe(plan, settings, now)
        level = observed['values'].get(12009, {}).get('user_level')
        if type(level) is not int or not 5 <= level <= 100:
            _reject('user-level-invalid')
        count = _count(observed, stage_id)
        config = connection._base._broker._config
        body = player.build_player(observed['values'], common, config.user_id,
            config.channel_id, config.server_id)
        session = sessions.issue(connection, config.user_id, stage_id=stage_id,
            mode=MODE, selection_snapshot={}, wire_dest=stage_id)
        refs = sorted(data.get_stage(stage_id)['npc_refs'], key=lambda row: row['slot'])
        npc_ids = tuple(row['standard_system_id'] for row in refs)
        base_ids = tuple(row['hero_id'] for row in refs)
        session.hero_ids, session.battle_times = npc_ids, 1
        save_id = observed['values'][-77]['save_id']
        key = canonical(receipts.battle_key(save_id, session.battle_id)).decode('ascii')
        if plan._sqlite_runtime.store.receipt(key) is not None:
            _reject('battle-id-already-used')
        session.selection_snapshot = {'owner': connection, 'save_id': save_id,
            'stage_id': stage_id, 'npc_ids': npc_ids, 'base_hero_ids': base_ids,
            'before_count': count}
        return _batch(connection, frame, [
            (54031, 'p54_pb.sc_54031', {'result': 0}),
            (54003, 'p54_pb.sc_54003', body),
            (54007, 'p54_pb.sc_54007', {'battle_start': {'result': 0,
                'battle_id': session.battle_id, 'battle_server_ip': '127.0.0.1',
                'battle_server_port': str(plan._battle_udp_port)}}),
        ])
    except Exception as error:
        if session is not None:
            sessions.cancel(session)
        if _business_error(error):
            return _failure(connection, frame)
        raise


def settle(connection, frame, session, sessions):
    from . import h09_teaching_adapter as adapter
    from .h08_seizure_battle import _batch, _failure
    try:
        plan, now = connection._plan, connection._plan._now()
        settings = plan._settings_store.snapshot()
        observed = adapter.observe(plan, settings, now)
        selected = session.selection_snapshot
        if (type(selected) is not dict or selected.get('owner') is not connection
                or session.owner is not connection or session.mode != MODE
                or selected.get('save_id') != observed['values'][-77]['save_id']
                or selected.get('stage_id') != session.stage_id
                or session.stage_id not in STAGES or session.wire_dest != session.stage_id
                or session.hero_ids != selected.get('npc_ids') or session.battle_times != 1):
            _reject('lease-invalid')
        count = _count(observed, session.stage_id)
        if session.settled:
            if (selected.get('after_count') != count or not session.response
                    or session.response[-1][0] != 54033):
                _reject('cached-result-stale')
            return _batch(connection, frame, [deepcopy(session.response[-1])])
        if count != selected.get('before_count'):
            _reject('pending-progress-stale')
        report = session.report
        config = connection._base._broker._config
        if (type(report) is not ModeReport or report.battle_id != session.battle_id
                or report.player_id != config.user_id or session.player_id != config.user_id
                or report.outcome not in (1, 3)):
            _reject('report-invalid')
        transaction, notes, items = None, [], []
        if report.outcome == 1:
            transaction, notes = adapter.preview(plan, settings, now,
                session.stage_id, session.battle_id, observation=observed)
            items = deepcopy(transaction['items'])
        result = {'battle_id': session.battle_id, 'result': report.outcome,
            'dest': session.stage_id, 'timestamp': now, 'clear_times': int(report.outcome == 1),
            'target_times': 1, 'use_seconds': report.elapsed_ms // 1000,
            'star_list': [], 'hero_id_list': list(selected['base_hero_ids']),
            'all_drop_list': [{'battle_times': 1, 'gain_list': items, 'extra_list': []}]}
        rows = [*notes, (54033, 'p54_pb.sc_54033', {'result': 0, 'battle_result': result})]
        frames = _batch(connection, frame, rows, transaction=transaction, revision=settings['revision'])
        selected['after_count'] = count + int(report.outcome == 1)
        sessions.mark_settled(session, tuple(deepcopy(rows)))
        return frames
    except Exception as error:
        if _business_error(error):
            return _failure(connection, frame)
        raise


__all__ = ['MODE', 'STAGES', 'reserved', 'enter', 'settle']
