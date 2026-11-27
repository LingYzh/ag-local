"""SummerPub's four team battles and three story entries share the original lease."""
from copy import deepcopy

from . import h09_summer_pub as game
from . import h09_summer_pub_adapter as adapter
from .h09_summer_pub_teams import CARDS, TEAMS
from .h08_battle_session import BattleSessionError
from .h08_battle_player import BattlePlayerError, build_player
from ..network.battle_report import ModeReport


def reserved(common):
    return isinstance(common, dict) and (common.get('type') == 87
        or common.get('dest') in game.BATTLES or common.get('dest') in game.REAL_LEVELS.values())


def player_packet(values, common, player_id, stage, channel, server):
    slots = dict(TEAMS[stage])
    bases = {template: base for base, template in slots.items()}
    refs = common.get('hero_list', [])
    if not 1 <= len(refs) <= len(slots) or common.get('opts'):
        raise game.SummerPubError('summer-pub-team-invalid')
    selected, actual = [], []
    for ref in refs:
        ident, kind = ref.get('hero_id'), ref.get('hero_type')
        base = ident if kind == 1 else bases.get(ident) if kind == 2 else None
        if base not in slots or base in actual or ref.get('owner_id', 0) not in (0, player_id):
            raise game.SummerPubError('summer-pub-team-invalid')
        actual.append(base)
        selected.append((kind, ident))
    from .h07_formations_rules import COMBO_SKILL_ROLES
    from .h08_battle_player import _owned_combo_level
    combo, level = common.get('cooperate_unique_skill_id', 0), common.get('cooperate_unique_skill_level', 1)
    if ((combo == 0 and level not in (0, 1)) or (combo != 0 and
            (combo not in COMBO_SKILL_ROLES or not set(COMBO_SKILL_ROLES[combo]) <= set(actual)
             or level != _owned_combo_level(values, combo)))):
        raise game.SummerPubError('summer-pub-combo-invalid')
    cards = {}
    owned = [ref for ref in refs if ref['hero_type'] == 1]
    if owned:
        own_common = dict(common, hero_list=owned, cooperate_unique_skill_id=0, cooperate_unique_skill_level=1,
                          mimir_info=[{'mimir_id': 0, 'hero_id': 0}])
        built = build_player(values, own_common, player_id, channel=channel, server=server)
        cards = {card['hero_base_info']['id']: card for card in built['player_info']['player_battle_info']['hero_list']}
    return {'player_info': {'player_id': player_id, 'player_battle_info': {
        'channel': channel, 'server': server, 'level': values[12009]['user_level'],
        'hero_list': [cards[ident] if kind == 1 else deepcopy(CARDS[ident]) for kind, ident in selected]}}}


def enter(connection, frame, request, sessions, *, story=False):
    from .h08_seizure_battle import _account_state, _batch, _failure
    session = None
    try:
        plan = connection._plan
        config = connection._base._broker._config
        provider = adapter.current(plan)
        if provider is None:
            raise game.SummerPubError('summer-pub-sql-required')
        if story:
            dest, activity = request['stage_id'], request.get('activity_id', 0)
        else:
            common = request['common_info']
            if (common.get('type') != 87 or common.get('battle_times', 1) != 1
                    or request['is_restarted_battle'] != 0):
                raise game.SummerPubError('summer-pub-battle-invalid')
            dest, activity = common['dest'], common.get('activity_id')
        level = game.battle_entry(provider, dest, activity, story=story)
        stage = game.LEVELS[level]['stages'][0]
        if not story:
            values, _, _ = _account_state(plan, plan._settings_store.snapshot(), plan._now())
            packet = player_packet(values, common, config.user_id, stage, config.channel_id, config.server_id)
        session = sessions.issue(connection, config.user_id, stage_id=stage, wire_dest=level,
            mode='summer_pub_story' if story else 'summer_pub',
            selection_snapshot={'save_id': plan._sqlite_runtime.store.save_id, 'activity_id': activity})
        if story:
            rows = [(54035, 'p54_pb.sc_54035', {'result': 0, 'battle_id': session.battle_id})]
        else:
            session.hero_ids = tuple(row['hero_id'] for row in common['hero_list'])
            rows = [(54031, 'p54_pb.sc_54031', {'result': 0}), (54003, 'p54_pb.sc_54003', packet),
                    (54007, 'p54_pb.sc_54007', {'battle_start': {'result': 0, 'battle_id': session.battle_id,
                        'battle_server_ip': '127.0.0.1', 'battle_server_port': str(plan._battle_udp_port)}})]
        return _batch(connection, frame, rows)
    except (game.SummerPubError, BattleSessionError, BattlePlayerError):
        if session is not None:
            sessions.cancel(session)
        return _failure(connection, frame)
    except Exception:
        if session is not None:
            sessions.cancel(session)
        raise


def settle(connection, frame, session, sessions):
    from .h08_seizure_battle import _batch, _failure
    plan = connection._plan
    story = session.mode == 'summer_pub_story'
    if (session.owner is not connection or session.player_id != connection._base._broker._config.user_id
            or session.selection_snapshot['save_id'] != plan._sqlite_runtime.store.save_id):
        return _failure(connection, frame)
    if session.settled:
        cached = deepcopy(session.response[-1])
        cached[2]['battle_result']['all_drop_list'] = []
        return _batch(connection, frame, [cached])
    if story:
        result, elapsed = 1, 0
    else:
        report = session.report
        if (type(report) is not ModeReport or report.battle_id != session.battle_id
                or report.player_id != session.player_id):
            return _failure(connection, frame)
        result, elapsed = report.outcome, report.elapsed_ms
    settings, now = plan._settings_store.snapshot(), plan._now()
    provider = adapter.current(plan)
    event = {'battle_id': session.battle_id, 'dest': session.wire_dest, 'story': story, 'result': result,
             'activity_id': session.selection_snapshot['activity_id']}
    try:
        expected = game.finish_battle(provider, session.wire_dest, event['activity_id'], result, story=story)
    except game.SummerPubError:
        return _failure(connection, frame)
    tx, notes = adapter.preview(plan, settings, now, event, expected)
    rewards = [{'id': item, 'num': amount} for item, amount in expected.rewards]
    if expected.provider is not provider:
        notes.append((89011, 'p89_pb.sc_89011', expected.provider))
    result_body = {'battle_id': session.battle_id, 'result': result, 'dest': session.wire_dest,
        'timestamp': now, 'clear_times': int(result == 1), 'target_times': 1, 'use_seconds': elapsed // 1000,
        'star_list': [], 'hero_id_list': list(session.hero_ids), 'all_drop_list': [
            {'battle_times': 1, 'gain_list': rewards, 'extra_list': []}] if rewards else []}
    rows = [*notes, (54033, 'p54_pb.sc_54033', {'result': 0, 'battle_result': result_body})]
    frames = _batch(connection, frame, rows, transaction=tx, revision=settings['revision'])
    sessions.mark_settled(session, tuple(deepcopy(rows)))
    return frames
