"""Osiris type86 uses the original owner/bid/peer battle lease."""
from copy import deepcopy

from . import h09_osiris_data as data
from . import h09_osiris_adapter as adapter
from .h08_battle_session import BattleSessionError
from ..network.battle_report import ModeReport

MODE = 'osiris'
STAGES = frozenset(int(ident) for ident in data.CONTRACT['stages'])


def reserved(common):
    return type(common) is dict and (common.get('type') == 86
        or type(common.get('dest')) is int and common['dest'] in STAGES)


def _fail(code):
    raise BattleSessionError('osiris-battle-' + code)


def _refs(common, player_id):
    refs = common.get('hero_list')
    if type(refs) is not list or not 1 <= len(refs) <= 3:
        _fail('team-invalid')
    result = []
    for ref in refs:
        if (type(ref) is not dict or set(ref) - {'hero_id', 'hero_type', 'owner_id'}
                or type(ref.get('hero_id')) is not int or ref['hero_id'] <= 0
                or type(ref.get('hero_type')) is not int or ref['hero_type'] not in (1, 2)
                or type(ref.get('owner_id', 0)) is not int
                or ref.get('owner_id', 0) not in (0, player_id)):
            _fail('team-invalid')
        result.append({'hero_id': ref['hero_id'], 'hero_type': ref['hero_type']})
    return result


def build_player(values, state, common, player_id, *, channel, server):
    from . import h09_osiris as engine
    from . import h08_battle_player as original
    from .h08_chapter19_map import trial_hero
    from .h07_formations_rules import COMBO_SKILL_ROLES
    from .h09_polyhedron_battle import _mimir
    if (not original._uint(player_id, 0xffffffffffffffff, minimum=1)
            or not original._uint(channel) or not original._uint(server)):
        _fail('player-identity-invalid')
    if type(common) is not dict:
        _fail('common-invalid')
    for field, expected in {'type': 86, 'activity_id': adapter.ACTIVITY_ID,
            'battle_times': 1, 'index': 0, 'battle_vs': 305}.items():
        value = common.get(field, 0 if field == 'index' else None)
        if type(value) is not int or value != expected:
            _fail('common-invalid')
    if type(common.get('opts', [])) is not list or common.get('opts', []):
        _fail('opts-invalid')
    refs = _refs(common, player_id)
    own = original._provider(values, 14009, 'heroes')
    heroes = original._owned_heroes(own)
    owned = sorted(ident for ident, row in heroes.items()
                   if type(row.get('unlock')) is int and row['unlock'] == 1)
    engine.entry(state, common.get('dest'), common.get('activity_id'), refs,
                 owned_heroes=owned)
    standards = {row['charactor_id']: int(ident)
                 for ident, row in data.CONTRACT['heroes'].items()}
    base_ids = [ref['hero_id'] if ref['hero_type'] == 1 else standards[ref['hero_id']]
                for ref in refs]
    combo, combo_level = common.get('cooperate_unique_skill_id'), common.get('cooperate_unique_skill_level')
    if type(combo) is not int or type(combo_level) is not int or combo < 0:
        _fail('combo-invalid')
    if combo == 0:
        if combo_level not in (0, 1):
            _fail('combo-level-invalid')
    elif (combo not in COMBO_SKILL_ROLES
            or not set(COMBO_SKILL_ROLES[combo]) <= set(base_ids)
            or combo_level != original._owned_combo_level(values, combo)):
        _fail('combo-invalid')
    _mimir(common, values)
    user = values.get(12009)
    level = user.get('user_level') if type(user) is dict else None
    if type(level) is not int or not 1 <= level <= 100:
        _fail('user-level-invalid')
    equip_by_id = servants = None
    if any(ref['hero_type'] == 1 for ref in refs):
        equip_by_id = original._equip_rows(original._provider(values, 13009, 'equipment'))
        servants = original._servants(original._provider(values, 46011, 'servants'))
        original._validate_servant_ownership(heroes, servants)
    selected = [trial_hero(ref['hero_id'], data.TRIAL_DATA) if ref['hero_type'] == 2
                else original._battle_hero(ref['hero_id'], heroes[ref['hero_id']],
                                           equip_by_id, servants) for ref in refs]
    return {'player_info': {'player_id': player_id, 'player_battle_info': {
        'channel': channel, 'server': server, 'level': level, 'hero_list': selected}}}


def enter(connection, frame, request, sessions):
    from . import h09_osiris as engine
    from .h08_seizure_battle import _batch, _failure
    session = None
    try:
        plan = connection._plan
        if (type(request) is not dict or type(request.get('is_restarted_battle')) is not int
                or request['is_restarted_battle'] != 0 or not adapter.available(plan)):
            _fail('entry-invalid')
        settings, now = plan._settings_store.snapshot(), plan._now()
        observed = adapter.observe(plan, settings, now, player=True)
        common, config = request.get('common_info'), connection._base._broker._config
        player = build_player(observed['values'], observed['state'], common,
            config.user_id, channel=config.channel_id, server=config.server_id)
        refs = _refs(common, config.user_id)
        session = sessions.issue(connection, config.user_id, stage_id=common['dest'],
            mode=MODE, selection_snapshot={}, wire_dest=common['dest'])
        body = {'real_stage_id': common['dest'], 'activity_id': common['activity_id'],
                'bid': session.battle_id, 'hero_refs': refs}
        tx, dto, notes = adapter.preview(plan, settings, now, 'begin', body, observation=observed)
        identity = dto['state']['pending']
        if identity['bid'] != session.battle_id or identity['real_stage_id'] != session.stage_id:
            _fail('prepared-lease-invalid')
        session.hero_ids = tuple(ref['hero_id'] for ref in refs)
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
                and str(error).startswith(('osiris-', 'mimir-', 'polyhedron-', 'battle-player-'))):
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
                or identity['real_stage_id'] != session.wire_dest
                or type(session.battle_times) is not int or session.battle_times != 1):
            _fail('lease-invalid')
        expected_heroes = tuple(ref['hero_id'] for ref in identity['hero_refs'])
        if expected_heroes != session.hero_ids:
            _fail('lease-heroes-invalid')
        if session.settled:
            if (observed['state'] != selected.get('settled_state')
                    or type(session.response) is not tuple or session.response[-1][0] != 54033):
                _fail('cached-result-stale')
            return _batch(connection, frame, [deepcopy(session.response[-1])])
        report = session.report
        if (type(report) is not ModeReport or report.battle_id != session.battle_id
                or report.player_id != session.player_id):
            _fail('report-not-ready')
        if len(report.stat_ids) != len(report.stat_values):
            _fail('report-stats-invalid')
        stats = [(ident, value) for ident, value in zip(report.stat_ids, report.stat_values)
                 if 93 <= ident <= 100]
        body = {'identity': deepcopy(identity), 'report': {'outcome': report.outcome,
            'elapsed_ms': report.elapsed_ms, 'stat_ids': [x[0] for x in stats],
            'stat_values': [x[1] for x in stats]}}
        tx, dto, notes = adapter.preview(plan, settings, now, 'settle', body, observation=observed)
        result = {'battle_id': session.battle_id, 'result': report.outcome,
            'dest': session.wire_dest, 'timestamp': now, 'clear_times': int(report.outcome == 1),
            'target_times': 1, 'use_seconds': report.elapsed_ms // 1000, 'star_list': [],
            'all_drop_list': [], 'hero_id_list': list(session.hero_ids)}
        rows = [*notes, (54033, 'p54_pb.sc_54033', {'result': 0, 'battle_result': result})]
        frames = _batch(connection, frame, rows, transaction=tx, revision=settings['revision'])
        selected['settled_state'] = deepcopy(dto['state'])
        sessions.mark_settled(session, tuple(deepcopy(rows)))
        return frames
    except ValueError as error:
        if not isinstance(error, BattleSessionError) and not str(error).startswith('osiris-'):
            raise
        return _failure(connection, frame)
