"""Type52 scene leases and system heroes for the existing role CAS.

The fixed native template supplies leader-first living system heroes and applies
mode HP/affixes itself.  No account hero, mainline reward or synthetic HP is
created by this bridge.  Dispatch is enabled only with the full SQL integration.
"""
from copy import deepcopy

from v5_server.business import h09_polyhedron as engine
from v5_server.business import h09_polyhedron_adapter as adapter
from v5_server.business import h09_polyhedron_rules as rules
from v5_server.business.h08_battle_session import BattleSessionError
from v5_server.network.battle_report import ModeReport

STAGES = rules.STAGES


def reserved(common):
    return type(common) is dict and (common.get('type') == 52 or
        type(common.get('dest')) is int and common['dest'] in STAGES)


def _reject(code):
    raise BattleSessionError('polyhedron-battle-' + code)


def _mimir(common, values):
    rows = common.get('mimir_info', [])
    if type(rows) is not list or len(rows) > 1:
        _reject('mimir-invalid')
    if not rows:
        return
    row = rows[0]
    if type(row) is not dict or set(row) - {'mimir_id', 'hero_id', 'chip_list', 'hero_chip_list'}:
        _reject('mimir-invalid')
    kernel = row.get('mimir_id')
    if (type(kernel) is not int or not 0 <= kernel <= 0xffffffff
            or type(row.get('hero_id')) is not int or row['hero_id'] != 0
            or type(row.get('chip_list', [])) is not list
            or type(row.get('hero_chip_list', [])) is not list
            or row.get('hero_chip_list', [])):
        _reject('mimir-invalid')
    chips = row.get('chip_list', [])
    if (len(chips) > 2 or any(type(chip) is not int for chip in chips)
            or len(set(chips)) != len(chips) or kernel == 0 and chips):
        _reject('mimir-invalid')
    if kernel == 0:
        return
    from v5_server.business import h07_chips
    provider = values.get(50001)
    h07_chips._provider(provider)
    if (kernel not in provider['unlock_kernel_chip']
            or not set(chips) <= set(provider['unlock_secondary_chip'])):
        _reject('mimir-unowned')
    installed = h07_chips.mimir_loadout_for_kernel(values, kernel)
    if installed is not None and chips != installed:
        _reject('mimir-loadout-mismatch')


def build_player(values, state, common, player_id, *, channel, server):
    """Build exact current mode system templates, independent of account owns."""
    if type(player_id) is not int or not 0 < player_id < 1 << 64:
        _reject('player-invalid')
    for value in (channel, server):
        if type(value) is not int or not 0 <= value <= 0xffffffff:
            _reject('location-invalid')
    if type(state) is not dict or type(common) is not dict:
        _reject('context-invalid')
    run = state.get('run')
    if type(run) is not dict or run.get('state') != 2 or run.get('settled') is not False:
        _reject('run-inactive')
    for field, expected in (('type', 52), ('dest', run['stage']['stage_id']),
            ('activity_id', state['activity_id']), ('battle_times', 1), ('battle_vs', 305),
            ('cooperate_unique_skill_id', run['combo'])):
        if type(common.get(field)) is not int or common[field] != expected:
            _reject('entry-invalid')
    from v5_server.business.h08_battle_player import _owned_combo_level
    combo_level = _owned_combo_level(values, run['combo']) if run['combo'] else None
    if (type(common.get('cooperate_unique_skill_level')) is not int
            or (common['cooperate_unique_skill_level'] not in (0, 1) if combo_level is None
                else common['cooperate_unique_skill_level'] != combo_level)
            or type(common.get('index', 0)) is not int or common.get('index', 0) != 0
            or common.get('opts', [])):
        _reject('entry-invalid')
    heroes = engine.battle_heroes(run)
    refs = common.get('hero_list')
    if type(refs) is not list or len(refs) != len(heroes):
        _reject('team-invalid')
    for ref, hero in zip(refs, heroes):
        if (type(ref) is not dict or set(ref) - {'hero_id', 'hero_type', 'owner_id'}
                or type(ref.get('hero_id')) is not int
                or ref['hero_id'] != rules.HEROES[hero]['standard_id']
                or type(ref.get('hero_type')) is not int or ref['hero_type'] != 2
                or type(ref.get('owner_id', 0)) is not int or ref.get('owner_id', 0) not in (0, player_id)):
            _reject('team-invalid')
    _mimir(common, values)
    user = values.get(12009) if type(values) is dict else None
    level = user.get('user_level') if type(user) is dict else None
    if type(level) is not int or not 0 <= level <= 0xffffffff:
        _reject('user-level-invalid')
    return {'player_info': {'player_id': player_id, 'player_battle_info': {
        'channel': channel, 'server': server, 'level': level,
        'hero_list': [rules.trial_hero(hero) for hero in heroes]}}}


def _business_error(error):
    from v5_server.business.h08_battle_player import BattlePlayerError
    return isinstance(error, (BattleSessionError, BattlePlayerError)) or adapter.rejected(error)


def enter(connection, frame, request, sessions):
    from v5_server.business.h08_seizure_battle import _batch, _failure
    session = None
    try:
        plan = connection._plan
        common = request['common_info']
        if (type(request.get('is_restarted_battle')) is not int
                or request['is_restarted_battle'] != 0):
            _reject('restart-unsupported')
        settings, now = plan._settings_store.snapshot(), plan._now()
        observed = adapter.observe(plan, settings, now)
        state, values = observed['state'], observed['values']
        config = connection._base._broker._config
        player = build_player(values, state, common, config.user_id,
                              channel=config.channel_id, server=config.server_id)
        run = state['run']
        session = sessions.issue(connection, config.user_id, stage_id=common['dest'],
                                 mode='polyhedron', selection_snapshot={})
        session.hero_ids = tuple(engine.battle_heroes(run))
        args = {'run_id': run['run_id'], 'node': run['node'], 'stage': common['dest'],
                'attempt': run['attempt'] + 1, 'bid': session.battle_id}
        tx, dto, notes, _ = adapter.preview(plan, settings, now, 'battle_enter', args,
                                           observation=observed)
        identity = dto['effects'].get('battle')
        if type(identity) is not dict or identity.get('heroes') != list(session.hero_ids):
            raise ValueError('polyhedron-battle-identity-invalid')
        session.selection_snapshot = {'identity': {key: deepcopy(value)
            for key, value in identity.items() if key not in ('type', 'templates')}}
        rows = [*notes, (54031, 'p54_pb.sc_54031', {'result': 0}),
            (54003, 'p54_pb.sc_54003', player),
            (54007, 'p54_pb.sc_54007', {'battle_start': {
                'result': 0, 'battle_id': session.battle_id,
                'battle_server_ip': '127.0.0.1', 'battle_server_port': str(plan._battle_udp_port)}})]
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
        selected = session.selection_snapshot
        identity = selected.get('identity') if type(selected) is dict else None
        if (type(identity) is not dict or identity.get('save_id') != adapter.context(plan)['save_id']
                or identity.get('bid') != session.battle_id or identity.get('stage') != session.stage_id
                or identity.get('heroes') != list(session.hero_ids)):
            _reject('selection-invalid')
        current = adapter.current(plan, _seed_values(plan))
        if session.settled:
            if current.private_state_dto() != selected.get('settled_state'):
                _reject('receipt-stale')
            return _batch(connection, frame, [deepcopy(session.response[-1])])
        report = session.report
        if type(report) is not ModeReport:
            _reject('report-not-ready')
        characters = None if report.characters is None else [
            {'hero_id': hero, 'health': health, 'max_health': maximum}
            for hero, health, maximum in report.characters]
        args = {key: identity[key] for key in ('run_id', 'node', 'stage', 'attempt', 'bid')}
        args.update(outcome=report.outcome, characters=characters,
                    kills=report.enemy_dead_num if report.enemy_dead_num is not None else 0)
        settings, now = plan._settings_store.snapshot(), plan._now()
        tx, dto, notes, _ = adapter.preview(plan, settings, now, 'battle_result', args)
        if dto['changed'] is not True:
            raise ValueError('polyhedron-battle-result-unchanged')
        result = {'battle_id': session.battle_id, 'result': report.outcome,
            'dest': session.stage_id, 'timestamp': now, 'clear_times': int(report.outcome == 1),
            'target_times': 1, 'use_seconds': report.elapsed_ms // 1000, 'star_list': [],
            'all_drop_list': [{'battle_times': 1, 'gain_list': [], 'extra_list': []}],
            'hero_id_list': list(session.hero_ids)}
        rows = [*notes, (54033, 'p54_pb.sc_54033', {'result': 0, 'battle_result': result})]
        frames = _batch(connection, frame, rows, transaction=tx, revision=settings['revision'])
        selected['settled_state'] = adapter.current(plan, _seed_values(plan)).private_state_dto()
        sessions.mark_settled(session, tuple(deepcopy(rows)))
        return frames
    except Exception as error:
        if _business_error(error):
            return _failure(connection, frame)
        raise
