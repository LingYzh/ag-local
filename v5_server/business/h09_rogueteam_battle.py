"""Rogue type78 through the established owner-bound TCP/UDP battle session.

This bridge authenticates the transient lease; the existing role coordinator
commits entry/report as ordinary Rogue intents with the sole SQLite CAS.
"""
from copy import deepcopy

from . import h09_rogueteam as engine
from . import h09_rogueteam_adapter as adapter
from . import h09_rogueteam_player as player_rules
from . import h09_rogueteam_presentation as presentation
from . import h09_rogueteam_projector as mode
from .h08_battle_session import BattleSessionError
from ..network.battle_report import ModeReport

MODE = 'rogueteam'
STAGES = frozenset(stage for _, stage in engine.BATTLE_STAGE_TYPES) | frozenset(
    engine._STORY_ENDING_STAGES.values()) | {engine.ev.DEFAULT_EVENT_BATTLE_STAGE, 4101101, 4105101}


def reserved(common):
    return type(common) is dict and common.get('type') == 78


def _fail(code):
    raise BattleSessionError('rogueteam-battle-' + code)


def enter(connection, frame, request, sessions):
    from .h08_seizure_battle import _batch, _failure
    session = None
    try:
        plan = connection._plan
        if (type(request) is not dict or type(request.get('is_restarted_battle')) is not int
                or request['is_restarted_battle'] != 0 or not adapter.available(plan)):
            _fail('entry-invalid')
        settings, now = plan._settings_store.snapshot(), plan._now()
        observed = adapter.observe(plan, settings, now, include_run_context=True,
                                   include_player_context=True)
        state = observed['state']
        if state['version'] != 2 or state['metadata']['active'] is None:
            _fail('active-required')
        presentation.require_presented(connection, frame, state, 'battle_enter')
        active = state['metadata']['active']
        config = connection._base._broker._config
        common = request.get('common_info')
        player, team = player_rules.build_player(observed['values'], active, common,
            config.user_id, channel=config.channel_id, server=config.server_id)
        node = engine._context(active)
        session = sessions.issue(connection, config.user_id, stage_id=node['param'],
            mode=MODE, selection_snapshot={}, wire_dest=active['node_id'])
        body = {'battle_type': 78, 'destination': active['node_id'],
            'battle_times': 1, 'bid': session.battle_id, 'attempt': active['next_attempt'],
            'team': team}
        tx, dto, notes = adapter.preview(plan, settings, now, 'battle_enter', body)
        identity = dto['effects'].get('battle')
        if (type(identity) is not dict or identity.get('bid') != session.battle_id
                or identity.get('stage') != session.stage_id or identity.get('team') != team):
            _fail('prepared-lease-invalid')
        session.hero_ids = tuple(row['hero_id'] for row in team)
        session.selection_snapshot = {'owner': connection, 'player_id': config.user_id,
            'identity': deepcopy(identity)}
        rows = [*notes, (54031, 'p54_pb.sc_54031', {'result': 0}),
            (54003, 'p54_pb.sc_54003', player),
            (54007, 'p54_pb.sc_54007', {'battle_start': {'result': 0,
                'battle_id': session.battle_id, 'battle_server_ip': '127.0.0.1',
                'battle_server_port': str(plan._battle_udp_port)}})]
        return _batch(connection, frame, rows, transaction=tx, revision=settings['revision'])
    except Exception as error:
        if session is not None:
            sessions.cancel(session)
        if isinstance(error, ValueError):
            return _failure(connection, frame)
        raise


def _selection(connection, session, observed):
    selected = session.selection_snapshot
    config = connection._base._broker._config
    identity = selected.get('identity') if type(selected) is dict else None
    if (type(identity) is not dict or selected.get('owner') is not connection
            or selected.get('player_id') != config.user_id or session.owner is not connection
            or session.player_id != config.user_id or session.mode != MODE
            or type(session.battle_times) is not int or session.battle_times != 1
            or identity.get('save_id') != observed['state']['save_id']
            or identity.get('bid') != session.battle_id or identity.get('stage') != session.stage_id
            or identity.get('node_id') != session.wire_dest
            or type(identity.get('team')) is not list
            or tuple(row.get('hero_id') for row in identity['team']) != session.hero_ids):
        _fail('lease-invalid')
    return selected, identity


def settle(connection, frame, session, sessions):
    from .h08_seizure_battle import _batch, _failure
    try:
        plan = connection._plan
        if not adapter.available(plan):
            _fail('sql-required')
        settings, now = plan._settings_store.snapshot(), plan._now()
        observed = adapter.observe(plan, settings, now, include_run_context=True)
        selected, identity = _selection(connection, session, observed)
        if session.settled:
            if (observed['state'] != selected.get('settled_state')
                    or type(session.response) is not tuple or not session.response
                    or session.response[-1][0] != 54033):
                _fail('cached-result-stale')
            return _batch(connection, frame, [deepcopy(session.response[-1])])
        presentation.require_presented(connection, frame, observed['state'], 'battle_result')
        report = session.report
        if (type(report) is not ModeReport or report.battle_id != session.battle_id
                or report.player_id != session.player_id):
            _fail('report-not-ready')
        # Trial field10 may identify its exact standard template. Normalize
        # only a reference already present in this authenticated selected team.
        standards = {row['temp_id']: row['hero_id'] for row in identity['team'] if row['temp_id']}
        characters = None if report.characters is None else [
            {'hero_id': standards.get(hero, hero), 'hp': hp, 'max_hp': maximum}
            for hero, hp, maximum in report.characters]
        body = {'identity': deepcopy(identity), 'result': report.outcome,
            'report': {'record_data_ids': list(report.stat_ids),
                'record_data_numbers': list(report.stat_values), 'characters': characters,
                'resurrect_times': report.resurrect_times}}
        tx, dto, notes = adapter.preview(plan, settings, now, 'battle_result', body)
        if not dto['changed']:
            _fail('result-unchanged')
        result = {'battle_id': session.battle_id, 'result': report.outcome,
            'dest': session.wire_dest, 'timestamp': now, 'clear_times': int(report.outcome == 1),
            'target_times': 1, 'use_seconds': report.elapsed_ms // 1000, 'star_list': [],
            'all_drop_list': [{'battle_times': 1, 'gain_list': [], 'extra_list': []}],
            'hero_id_list': list(session.hero_ids)}
        rows = [*notes, (54033, 'p54_pb.sc_54033', {'result': 0, 'battle_result': result})]
        frames = _batch(connection, frame, rows, transaction=tx, revision=settings['revision'])
        selected['settled_state'] = deepcopy(dto['state'])
        sessions.mark_settled(session, tuple(deepcopy(rows)))
        return frames
    except ValueError:
        return _failure(connection, frame)


__all__ = ('MODE', 'STAGES', 'reserved', 'enter', 'settle')
