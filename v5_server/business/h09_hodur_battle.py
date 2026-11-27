"""Hodur type92 through the original owner/bid/peer battle lease and writer."""
from copy import deepcopy

from . import h09_hodur as engine
from . import h09_hodur_data as data
from . import h09_hodur_adapter as adapter
from .h08_battle_session import BattleSessionError
from ..network.battle_report import ModeReport

MODE = 'hodur'
STAGES = frozenset(int(ident) for ident in data.CONTRACT['stages'])
_PROJECTIONS = engine.get_native_projections()
_NORMAL = frozenset(int(ident) for ident, row in _PROJECTIONS['stages'].items() if row['chapter_id'] != 4)


def reserved(common):
    return type(common) is dict and (common.get('type') == 92
        or type(common.get('dest')) is int and common['dest'] in STAGES)


def _fail(code):
    raise BattleSessionError('hodur-battle-' + code)


def _selection(values, state, common, player_id):
    from . import h08_battle_player as original
    if type(common) is not dict:
        _fail('common-invalid')
    for field, expected in {'type': 92, 'activity_id': adapter.ACTIVITY_ID,
            'battle_times': 1, 'index': 0, 'battle_vs': 305}.items():
        if type(common.get(field, 0 if field == 'index' else None)) is not int or common.get(field, 0) != expected:
            _fail('common-invalid')
    stage = common.get('dest')
    if type(stage) is not int or stage not in STAGES:
        _fail('stage-invalid')
    refs, opts = common.get('hero_list'), common.get('opts', [])
    if type(refs) is not list or not 1 <= len(refs) <= 3 or type(opts) is not list:
        _fail('selection-invalid')
    heroes = original._owned_heroes(original._provider(values, 14009, 'heroes'))
    normal = stage in _NORMAL
    aliases, actual, normalized = {}, [], []
    for ref in refs:
        if (type(ref) is not dict or set(ref) - {'hero_id', 'hero_type', 'owner_id'}
                or type(ref.get('hero_id')) is not int or ref['hero_id'] <= 0
                or type(ref.get('hero_type')) is not int or ref['hero_type'] not in (1, 2)
                or type(ref.get('owner_id', 0)) is not int or ref.get('owner_id', 0) not in (0, player_id)):
            _fail('team-invalid')
        ident, kind = ref['hero_id'], ref['hero_type']
        if kind == 2:
            if ident != 236:
                _fail('trial-not-configured')
            standard = data.TRIAL_DATA['standard'][str(ident)]
            base = standard['hero_id']
            alias = {ident, base, standard.get('skin_id') or base}
        else:
            if normal or ident not in heroes or type(heroes[ident].get('unlock')) is not int or heroes[ident]['unlock'] != 1:
                _fail('hero-not-owned')
            base = ident
            row = heroes[ident]['hero_base_info']
            alias = {ident, *[row[key] for key in ('using_skin', 'battle_using_skin') if row.get(key)]}
        if base in actual or ident in aliases or any(alias & set(old) for old in aliases.values()):
            _fail('team-alias-collision')
        aliases[ident] = sorted(alias)
        actual.append(base)
        normalized.append({'hero_id': ident, 'hero_type': kind})
    affixes = []
    for opt in opts:
        if (normal or type(opt) is not dict or set(opt) != {'key', 'value'}
                or type(opt['key']) is not int or opt['key'] != 1 or len(opts) != 1
                or type(opt['value']) is not list):
            _fail('opts-invalid')
        affixes = deepcopy(opt['value'])
    team = [ref['hero_id'] for ref in normalized]
    if normal:
        planned = engine.normal_entry_plan(state, adapter.ACTIVITY_ID, stage)
        if set(team) != set(planned['default_team']) or any(ref['hero_type'] != 2 for ref in normalized):
            _fail('normal-team-invalid')
    else:
        engine.challenge_entry_plan(state, adapter.ACTIVITY_ID, stage, team, affixes)
    return normalized, actual, aliases, affixes, normal


def build_player(values, state, common, player_id, *, channel, server):
    from . import h08_battle_player as original
    from .h08_chapter19_map import trial_hero
    from .h07_formations_rules import COMBO_SKILL_ROLES
    from .h09_polyhedron_battle import _mimir
    if (not original._uint(player_id, 0xffffffffffffffff, minimum=1)
            or not original._uint(channel) or not original._uint(server)):
        _fail('player-identity-invalid')
    refs, bases, aliases, affixes, normal = _selection(values, state, common, player_id)
    combo, level = common.get('cooperate_unique_skill_id'), common.get('cooperate_unique_skill_level')
    if type(combo) is not int or type(level) is not int or combo < 0:
        _fail('combo-invalid')
    if combo == 0:
        if level not in (0, 1):
            _fail('combo-invalid')
    elif (combo not in COMBO_SKILL_ROLES or not set(COMBO_SKILL_ROLES[combo]) <= set(bases)
            or level != original._owned_combo_level(values, combo)):
        _fail('combo-invalid')
    _mimir(common, values)
    user_level = values.get(12009, {}).get('user_level')
    if type(user_level) is not int or not 1 <= user_level <= 100:
        _fail('user-level-invalid')
    heroes = original._owned_heroes(original._provider(values, 14009, 'heroes'))
    equip = servants = None
    if any(ref['hero_type'] == 1 for ref in refs):
        equip = original._equip_rows(original._provider(values, 13009, 'equipment'))
        servants = original._servants(original._provider(values, 46011, 'servants'))
        original._validate_servant_ownership(heroes, servants)
    selected = [trial_hero(ref['hero_id'], data.TRIAL_DATA) if ref['hero_type'] == 2 else
        original._battle_hero(ref['hero_id'], heroes[ref['hero_id']], equip, servants) for ref in refs]
    return {'player_info': {'player_id': player_id, 'player_battle_info': {
        'channel': channel, 'server': server, 'level': user_level, 'hero_list': selected}}}


def report_hp(report, aliases, *, required):
    """Match actual report aliases, clamp overkill, and bound uint32 wire HP."""
    if report.characters is None:
        if required:
            _fail('report-hp-missing')
        return None
    matched = {}
    for hero, hp, maximum in report.characters:
        refs = [ref for ref, names in aliases.items() if hero in names]
        if len(refs) != 1 or refs[0] in matched:
            _fail('report-hp-team-mismatch')
        hp = max(0, hp)
        if maximum > 0xffffffff:
            hp, maximum = (hp * 1000000 + maximum - 1) // maximum, 1000000
        matched[refs[0]] = {'hero_id': refs[0], 'hero_blood': hp, 'hero_max_blood': maximum}
    if set(matched) != set(aliases):
        _fail('report-hp-team-mismatch')
    return [matched[ref] for ref in aliases]


def enter(connection, frame, request, sessions):
    from .h08_seizure_battle import _batch, _failure
    from .h09_hodur_receipts import battle_key
    from .h09_sqlite_store import canonical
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
        refs, bases, aliases, affixes, normal = _selection(observed['values'], observed['state'], common, config.user_id)
        session = sessions.issue(connection, config.user_id, stage_id=common['dest'],
            mode=MODE, selection_snapshot={}, wire_dest=common['dest'])
        key = canonical(battle_key(observed['state']['save_id'], 'begin', session.battle_id)).decode('ascii')
        if plan._sqlite_runtime.store.receipt(key) is not None:
            _fail('battle-id-already-used')
        action = 'normal_begin' if normal else 'challenge_begin'
        body = {'activity_id': adapter.ACTIVITY_ID, 'stage_id': common['dest'],
                'battle_id': session.battle_id, 'team': [ref['hero_id'] for ref in refs]}
        if not normal:
            body['affixes'] = affixes
        tx, dto, notes = adapter.preview(plan, settings, now, action, body, observation=observed)
        identity = dto['state']['pending']
        if identity['battle_id'] != session.battle_id or identity['stage_id'] != session.stage_id:
            _fail('prepared-lease-invalid')
        session.hero_ids = tuple(body['team'])
        session.selection_snapshot = {'owner': connection, 'player_id': config.user_id,
            'save_id': observed['state']['save_id'], 'identity': deepcopy(identity),
            'aliases': deepcopy(aliases)}
        rows = [*notes, (54031, 'p54_pb.sc_54031', {'result': 0}),
            (54003, 'p54_pb.sc_54003', player),
            (54007, 'p54_pb.sc_54007', {'battle_start': {'result': 0,
                'battle_id': session.battle_id, 'battle_server_ip': '127.0.0.1',
                'battle_server_port': str(plan._battle_udp_port)}})]
        return _batch(connection, frame, rows, transaction=tx, revision=settings['revision'])
    except Exception as error:
        if session is not None:
            sessions.cancel(session)
        if (isinstance(error, (BattleSessionError, engine.HodurError)) or isinstance(error, ValueError)
                and str(error).startswith(('hodur-', 'mimir-', 'polyhedron-', 'battle-player-'))):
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
                or identity['battle_id'] != session.battle_id or identity['stage_id'] != session.stage_id
                or session.stage_id != session.wire_dest or tuple(identity['team']) != session.hero_ids
                or type(session.battle_times) is not int or session.battle_times != 1):
            _fail('lease-invalid')
        if session.settled:
            if observed['state'] != selected.get('settled_state') or type(session.response) is not tuple:
                _fail('cached-result-stale')
            return _batch(connection, frame, [deepcopy(session.response[-1])])
        report = session.report
        if (type(report) is not ModeReport or report.battle_id != session.battle_id
                or report.player_id != session.player_id):
            _fail('report-not-ready')
        challenge = identity['kind'] == 'challenge'
        body = {'token': identity['token'], 'result': int(report.outcome == 1)}
        hp = report_hp(report, selected['aliases'], required=challenge)
        if challenge or hp is not None and report.outcome == 1:
            body['hp'] = hp
        if challenge:
            body['battle_time'] = report.elapsed_ms
            if report.total_hitted_num is not None:
                body['total_hitted_num'] = report.total_hitted_num
        action = 'challenge_result' if challenge else 'normal_result'
        tx, dto, notes = adapter.preview(plan, settings, now, action, body, observation=observed)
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
        if not isinstance(error, (BattleSessionError, engine.HodurError)) and not str(error).startswith('hodur-'):
            raise
        return _failure(connection, frame)
