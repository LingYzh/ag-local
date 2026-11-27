"""Ash type89 uses the existing owner/bid/peer battle lease and sole CAS."""
from copy import deepcopy

from . import h09_ash as engine
from . import h09_ash_adapter as adapter
from . import h09_ash_data as data
from .h08_battle_session import BattleSessionError
from ..network.battle_report import ModeReport

MODE = 'ash_shoot'
STAGES = data.REAL_STAGE_IDS


def reserved(common):
    return type(common) is dict and (common.get('type') == 89
        or type(common.get('dest')) is int and common['dest'] in STAGES)


def _fail(code):
    raise BattleSessionError('ash-battle-' + code)


def build_player(values, state, common, player_id, *, channel, server, film):
    from .h08_chapter19_map import trial_hero
    from .h09_polyhedron_battle import _mimir
    if type(common) is not dict:
        _fail('common-invalid')
    for field, expected in {'type': 89, 'activity_id': engine.ACTIVITY_ID,
            'battle_times': 1, 'index': 0, 'battle_vs': 305,
            'cooperate_unique_skill_id': 0}.items():
        value = common.get(field, 0 if field == 'index' else None)
        if type(value) is not int or value != expected:
            _fail('common-invalid')
    value = common.get('cooperate_unique_skill_level')
    if type(value) is not int or value not in (0, 1):
        _fail('common-invalid')
    refs = common.get('hero_list')
    if type(refs) is not list or len(refs) != 1:
        _fail('team-invalid')
    ref = refs[0]
    if (type(ref) is not dict or set(ref) - {'hero_id', 'hero_type', 'owner_id'}
            or type(ref.get('hero_id')) is not int or ref['hero_id'] != engine.HERO_REF_ID
            or type(ref.get('hero_type')) is not int or ref['hero_type'] != 2
            or type(ref.get('owner_id', 0)) is not int or ref.get('owner_id', 0) not in (0, player_id)):
        _fail('team-invalid')
    _mimir(common, values)
    engine.entry(state, common.get('dest'), common.get('activity_id'), common.get('opts', []), film)
    user = values.get(12009)
    level = user.get('user_level') if type(user) is dict else None
    if type(level) is not int or not 1 <= level <= 100:
        _fail('user-level-invalid')
    return {'player_info': {'player_id': player_id, 'player_battle_info': {
        'channel': channel, 'server': server, 'level': level,
        'hero_list': [trial_hero(engine.HERO_REF_ID, data.TRIAL_DATA)]}}}


def enter(connection, frame, request, sessions):
    from .h08_seizure_battle import _batch, _failure
    session = None
    try:
        plan = connection._plan
        if (type(request) is not dict or type(request.get('is_restarted_battle')) is not int
                or request['is_restarted_battle'] != 0 or not adapter.available(plan)):
            _fail('entry-invalid')
        settings, now = plan._settings_store.snapshot(), plan._now()
        observed = adapter.observe(plan, settings, now, player=True)
        common = request.get('common_info')
        config = connection._base._broker._config
        film = adapter.film_balance(observed['values'], observed['balances'], observed['sources'])
        player = build_player(observed['values'], observed['state'], common,
            config.user_id, channel=config.channel_id, server=config.server_id, film=film)
        session = sessions.issue(connection, config.user_id, stage_id=common['dest'],
            mode=MODE, selection_snapshot={}, wire_dest=common['dest'])
        body = {'real_stage_id': common['dest'], 'activity_id': common['activity_id'],
                'opts': deepcopy(common.get('opts', [])), 'bid': session.battle_id,
                'hero_ids': [engine.HERO_REF_ID]}
        tx, dto, notes = adapter.preview(plan, settings, now, 'begin', body, observation=observed)
        identity = dto['state']['pending']
        if identity['bid'] != session.battle_id or identity['real_stage_id'] != session.stage_id:
            _fail('prepared-lease-invalid')
        session.hero_ids = (engine.HERO_REF_ID,)
        session.selection_snapshot = {'owner': connection, 'player_id': config.user_id,
            'save_id': observed['state']['save_id'], 'identity': deepcopy(identity)}
        rows = [*notes, (54031, 'p54_pb.sc_54031', {'result': 0}),
            (54003, 'p54_pb.sc_54003', player),
            (54007, 'p54_pb.sc_54007', {'battle_start': {'result': 0,
                'battle_id': session.battle_id, 'battle_server_ip': '127.0.0.1',
                'battle_server_port': str(plan._battle_udp_port)}})]
        return _batch(connection, frame, rows, transaction=tx, revision=settings['revision'])
    except Exception as error:
        if session is not None:
            sessions.cancel(session)
        if (isinstance(error, BattleSessionError) or isinstance(error, ValueError)
                and str(error).startswith(('ash-', 'mimir-', 'polyhedron-'))):
            return _failure(connection, frame)
        raise


def settle(connection, frame, session, sessions):
    from .h08_seizure_battle import _batch, _failure
    try:
        plan = connection._plan
        settings, now = plan._settings_store.snapshot(), plan._now()
        observed = adapter.observe(plan, settings, now)
        selected = session.selection_snapshot
        identity = selected.get('identity') if type(selected) is dict else None
        config = connection._base._broker._config
        if (type(identity) is not dict or selected.get('owner') is not connection
                or selected.get('player_id') != config.user_id or session.owner is not connection
                or session.player_id != config.user_id or session.mode != MODE
                or selected.get('save_id') != observed['state']['save_id']
                or identity['bid'] != session.battle_id or identity['real_stage_id'] != session.stage_id
                or session.wire_dest != session.stage_id or session.hero_ids != (engine.HERO_REF_ID,)
                or type(session.battle_times) is not int or session.battle_times != 1):
            _fail('lease-invalid')
        if session.settled:
            if (observed['state'] != selected.get('settled_state')
                    or type(session.response) is not tuple or session.response[-1][0] != 54033):
                _fail('cached-result-stale')
            return _batch(connection, frame, [deepcopy(session.response[-1])])
        report = session.report
        if (type(report) is not ModeReport or report.battle_id != session.battle_id
                or report.player_id != session.player_id):
            _fail('report-not-ready')
        body = {'identity': deepcopy(identity), 'report': {'outcome': report.outcome,
            'elapsed_ms': report.elapsed_ms, 'enemy_dead_num': report.enemy_dead_num}}
        tx, dto, notes = adapter.preview(plan, settings, now, 'settle', body, observation=observed)
        result = {'battle_id': session.battle_id, 'result': report.outcome,
            'dest': session.wire_dest, 'timestamp': now, 'clear_times': int(report.outcome == 1),
            'target_times': 1, 'use_seconds': report.elapsed_ms // 1000, 'star_list': [],
            'all_drop_list': ([{'battle_times': 1, 'gain_list': deepcopy(dto['effects']['items']),
                               'extra_list': []}] if dto['effects']['items'] else []),
            'hero_id_list': list(session.hero_ids)}
        # Film was granted by the typed mode transition. Generic stage drops,
        # account EXP and stamina must not run a second time.
        rows = [*notes, (54033, 'p54_pb.sc_54033', {'result': 0, 'battle_result': result})]
        frames = _batch(connection, frame, rows, transaction=tx, revision=settings['revision'])
        selected['settled_state'] = deepcopy(dto['state'])
        sessions.mark_settled(session, tuple(deepcopy(rows)))
        return frames
    except ValueError as error:
        if not isinstance(error, BattleSessionError) and not str(error).startswith('ash-'):
            raise
        return _failure(connection, frame)
