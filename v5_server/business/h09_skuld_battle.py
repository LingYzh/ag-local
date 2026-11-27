"""Skuld story and type602 battles share the original owner/bid lease."""
from copy import deepcopy

from . import h09_skuld as engine
from . import h09_skuld_adapter as adapter
from . import h09_skuld_data as data
from .h08_battle_session import BattleSessionError
from ..network.battle_report import ModeReport

MODE = 'skuld'
STORY_MODE = 'skuld_story'


def reserved(common):
    return type(common) is dict and (common.get('type') == 602
        or type(common.get('dest')) is int and common['dest'] in data.NATIVE_BATTLE_IDS)


def reserved_story(request):
    return type(request) is dict and type(request.get('stage_id')) is int \
        and request['stage_id'] in data.NATIVE_BATTLE_IDS


def _fail(code):
    raise BattleSessionError('skuld-battle-' + code)


def build_player(values, state, common, player_id, *, channel, server):
    from .h08_chapter19_map import trial_hero
    from .h09_polyhedron_battle import _mimir
    if type(common) is not dict:
        _fail('common-invalid')
    for field, expected in {'type': 602, 'battle_times': 1, 'index': 0,
            'battle_vs': 305, 'cooperate_unique_skill_id': 0}.items():
        value = common.get(field, 0 if field == 'index' else None)
        if type(value) is not int or value != expected:
            _fail('common-invalid')
    level = common.get('cooperate_unique_skill_level')
    if type(level) is not int or level not in (0, 1) or common.get('opts', []):
        _fail('common-invalid')
    node = engine.entry(state, common.get('dest'), common.get('activity_id'))
    expected = [pair[1] for pair in data.NATIVE_BATTLES[
        data.CONTRACT['nodes'][str(node)]['param']]['hero_list'] if pair[0] != 0]
    refs = common.get('hero_list')
    if type(refs) is not list or len(refs) != len(expected):
        _fail('team-invalid')
    for ref, ident in zip(refs, expected):
        if (type(ref) is not dict or set(ref) - {'hero_id', 'hero_type', 'owner_id'}
                or type(ref.get('hero_id')) is not int or ref['hero_id'] != ident
                or type(ref.get('hero_type')) is not int or ref['hero_type'] != 2
                or type(ref.get('owner_id', 0)) is not int
                or ref.get('owner_id', 0) not in (0, player_id)):
            _fail('team-invalid')
    _mimir(common, values)
    user = values.get(12009)
    level = user.get('user_level') if type(user) is dict else None
    if type(level) is not int or not 1 <= level <= 100:
        _fail('user-level-invalid')
    return {'player_info': {'player_id': player_id, 'player_battle_info': {
        'channel': channel, 'server': server, 'level': level,
        'hero_list': [trial_hero(ident, data.TRIAL_DATA) for ident in expected]}}}


def enter(connection, frame, request, sessions, *, story=False):
    from .h08_seizure_battle import _batch, _failure
    session = None
    try:
        plan = connection._plan
        if type(request) is not dict or not adapter.available(plan):
            _fail('entry-invalid')
        if not story and (type(request.get('is_restarted_battle')) is not int
                          or request['is_restarted_battle'] != 0):
            _fail('entry-invalid')
        settings, now = plan._settings_store.snapshot(), plan._now()
        observed = adapter.observe(plan, settings, now, player=not story)
        config = connection._base._broker._config
        if story:
            dest, activity = request['stage_id'], request.get('activity_id', 0)
            node = engine.entry(observed['state'], dest, activity, story=True)
            hero_ids, player = [], None
        else:
            common = request.get('common_info')
            player = build_player(observed['values'], observed['state'], common,
                config.user_id, channel=config.channel_id, server=config.server_id)
            dest, activity = common['dest'], common['activity_id']
            node = engine.entry(observed['state'], dest, activity)
            hero_ids = [row['hero_id'] for row in common['hero_list']]
        real = data.CONTRACT['nodes'][str(node)]['param']
        session = sessions.issue(connection, config.user_id, stage_id=real,
            mode=STORY_MODE if story else MODE, selection_snapshot={}, wire_dest=node)
        body = {'dest': dest, 'activity_id': activity, 'story': story,
                'bid': session.battle_id, 'hero_ids': hero_ids}
        tx, dto, notes = adapter.preview(plan, settings, now, 'begin', body, observation=observed)
        identity = dto['state']['pending']
        if (identity['bid'] != session.battle_id or identity['real_stage_id'] != real
                or identity['node_id'] != session.wire_dest or identity['story'] != story):
            _fail('prepared-lease-invalid')
        session.hero_ids = tuple(hero_ids)
        session.selection_snapshot = {'owner': connection, 'player_id': config.user_id,
            'save_id': observed['state']['save_id'], 'identity': deepcopy(identity)}
        if story:
            rows = [*notes, (54035, 'p54_pb.sc_54035',
                             {'result': 0, 'battle_id': session.battle_id})]
        else:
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
                and str(error).startswith(('skuld-', 'mimir-', 'polyhedron-'))):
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
                or session.player_id != config.user_id or session.mode not in (MODE, STORY_MODE)
                or selected.get('save_id') != observed['state']['save_id']
                or identity['bid'] != session.battle_id or identity['real_stage_id'] != session.stage_id
                or identity['node_id'] != session.wire_dest
                or identity['story'] != (session.mode == STORY_MODE)
                or tuple(identity['hero_ids']) != session.hero_ids
                or type(session.battle_times) is not int or session.battle_times != 1):
            _fail('lease-invalid')
        if session.settled:
            if (observed['state'] != selected.get('settled_state')
                    or type(session.response) is not tuple or session.response[-1][0] != 54033):
                _fail('cached-result-stale')
            cached = deepcopy(session.response[-1])
            cached[2]['battle_result']['all_drop_list'] = []
            return _batch(connection, frame, [cached])
        if session.mode == STORY_MODE:
            # Fixed APC local compatibility: the authenticated story callback
            # completes this exact lease; it is not a combat victory report.
            outcome, elapsed = 1, 0
        else:
            report = session.report
            if (type(report) is not ModeReport or report.battle_id != session.battle_id
                    or report.player_id != session.player_id):
                _fail('report-not-ready')
            outcome, elapsed = report.outcome, report.elapsed_ms
        body = {'identity': deepcopy(identity),
                'report': {'outcome': outcome, 'elapsed_ms': elapsed}}
        tx, dto, notes = adapter.preview(plan, settings, now, 'settle', body, observation=observed)
        result = {'battle_id': session.battle_id, 'result': outcome,
            'dest': session.wire_dest, 'timestamp': now, 'clear_times': int(outcome == 1),
            'target_times': 1, 'use_seconds': elapsed // 1000, 'star_list': [],
            'all_drop_list': ([{'battle_times': 1, 'gain_list': deepcopy(dto['effects']['items']),
                               'extra_list': []}] if dto['effects']['items'] else []),
            'hero_id_list': list(session.hero_ids)}
        rows = [*notes, (54033, 'p54_pb.sc_54033', {'result': 0, 'battle_result': result})]
        frames = _batch(connection, frame, rows, transaction=tx, revision=settings['revision'])
        selected['settled_state'] = deepcopy(dto['state'])
        sessions.mark_settled(session, tuple(deepcopy(rows)))
        return frames
    except ValueError as error:
        if not isinstance(error, BattleSessionError) and not str(error).startswith('skuld-'):
            raise
        return _failure(connection, frame)
