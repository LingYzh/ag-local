"""Owned resource manual/sweep RPC boundary; reward intent commits before success."""
from __future__ import annotations

from copy import deepcopy
import secrets

from v5_server.business import h08_resource_battles as domain
from v5_server.business import h08_equip_battles as equip_domain
from v5_server.business import h08_joint_rotation as joint_domain
from v5_server.business.h08_battle_session import BattleSessionError
from v5_server.network.battle_report import PrologueReport
from v5_server.network.codec import CodecError

# Exact frozen ChapterCfg.section_id_list membership; resource7 is chapter204.
SWEEP_CHAPTERS = {stage_id:stage['chapter_id'] for stage_id,stage in domain.rules.STAGES.items()}
SWEEP_CHAPTERS.update({stage_id: stage['chapter_id']
                       for stage_id, stage in equip_domain.rules.STAGES.items()})
MANUAL_BATCH_SUPPORTED = True


def _batch(*args, **kwargs):
    from v5_server.business.h08_seizure_battle import _batch as send
    return send(*args, **kwargs)


_REQUIRED_PROVIDERS = frozenset({14503, 15009, 25009, 13009, 46011, 50001, 42001, 43001, 13057, 73001})


def _domain(stage_id):
    if type(stage_id) is not int:
        raise BattleSessionError('resource-stage-invalid')
    if stage_id in equip_domain.rules.STAGES:
        return equip_domain
    stage = domain.rules.STAGES.get(stage_id)
    if stage is None:
        raise BattleSessionError('resource-stage-invalid')
    return joint_domain if stage['battle_type'] == 8 else domain


def _reserved_equipment_ids(plan, settings):
    """Never reuse a melted equipment UID, including after a cold restart."""
    from v5_server.business.h07_gear_rpc import _seed_values
    reserved = {row['equip_id'] for row in
                _seed_values(plan).get(13009, {}).get('equip_list', [])}
    for transaction in settings['role_transactions']:
        if transaction['kind'] in equip_domain.TRANSACTION_KINDS:
            reserved.update(transaction['request']['new_equip_ids'])
    return reserved


def _project_state(plan, settings, now):
    """Validate the full ledger; render only resource/team dependencies.

    Task state belongs to this projection call, so its validated before/after
    pair can also generate notifications without rewinding the replay again.
    """
    from v5_server.business.h07_gear_rpc import _seed_values, ReplayCheckpoint
    from v5_server.business.h07_task_rewards import project_task_state
    _day, _days, balances, sources = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False)
    overlays = {}
    own, balances, sources, _rewards = plan._role_projection(
        now, settings, balances, sources, provider_overlays=overlays,
        provider_commands=_REQUIRED_PROVIDERS)
    values = dict(_seed_values(plan))
    values.update(overlays)
    values[14009] = own
    if not hasattr(plan, '_task_replay_checkpoint'):
        plan._task_replay_checkpoint = ReplayCheckpoint()
    tasks = project_task_state(_seed_values(plan), settings, now,
                               checkpoint=plan._task_replay_checkpoint)
    if tasks.total_exp is not None and 23009 in values:
        values[23009] = dict(values[23009], total_exp=tasks.total_exp)
    if tasks.user_level is not None and 12009 in values:
        values[12009] = dict(values[12009], user_level=tasks.user_level)
    return values, balances, sources, tasks


def _state(*args):
    return _project_state(*args)[:3]


def _failure(connection, frame):
    command = {54030: 54031, 54032: 54033, 54038: 54039}[frame.command]
    return _batch(connection, frame, [(command, f'p54_pb.sc_{command}', {'result': 2})])


def _common(request, *, sweep=False):
    common = request.get('common_info')
    if type(common) is not dict:
        raise BattleSessionError('resource-common-invalid')
    selected = _domain(common.get('dest'))
    stage = selected.rules.STAGES.get(common.get('dest'))
    count = common.get('battle_times', 1)
    if (stage is None or type(common.get('type')) is not int
            or common['type'] != stage['battle_type']
            or common.get('index', 0) != 0 or common.get('activity_id', 0) != 0
            or common.get('battle_vs', 305) != 305 or common.get('opts', [])
            or type(count) is not int or not 1 <= count <= domain.rules.MAX_BATTLE_TIMES
            or (not sweep and request.get('is_restarted_battle') != 0)
            or (sweep and request.get('chapter_id') != SWEEP_CHAPTERS[common['dest']])):
        raise BattleSessionError('resource-entry-out-of-scope')
    return common, count


def _team(connection, values, common):
    from v5_server.business.h08_battle_player import build_player
    config = connection._base._broker._config
    player = build_player(values, common, config.user_id,
                          channel=config.channel_id, server=config.server_id)
    heroes = tuple(row['hero_id'] for row in common['hero_list'])
    # Validate cumulative EXP/break state before issuing a battle, without
    # creating a seed or drawing rewards that could be abandoned and rerolled.
    domain._hero_exp(values[14009], heroes, 0)
    return player, heroes


def enter(connection, frame, request, sessions):
    from v5_server.business.h07_account_snapshot import InitializationError
    session = None
    try:
        common, count = _common(request)
        selected = _domain(common['dest'])
        plan, now = connection._plan, connection._plan._now()
        values, balances, sources = _state(plan, plan._settings_store.snapshot(), now)
        if (not selected.entry_allowed(values, common['dest'])
                or sources.get(4) != 15009
                or balances.get(4, 0) < selected.rules.STAGES[common['dest']]['cost'] * count):
            raise BattleSessionError('resource-stage-unavailable')
        player, heroes = _team(connection, values, common)
        session = sessions.issue(connection, connection._base._broker._config.user_id,
                                 stage_id=common['dest'], mode='resource')
        session.hero_ids = heroes
        session.battle_times = count
        return _batch(connection, frame, [
            (54031, 'p54_pb.sc_54031', {'result': 0}),
            (54003, 'p54_pb.sc_54003', player),
            (54007, 'p54_pb.sc_54007', {'battle_start': {
                'result': 0, 'battle_id': session.battle_id,
                'battle_server_ip': '127.0.0.1', 'battle_server_port': str(plan._battle_udp_port),
            }}),
        ])
    except (ValueError, KeyError, TypeError, CodecError, InitializationError):
        if session is not None:
            sessions.cancel(session)
        return _failure(connection, frame)


def _notifications(stage_id, before_values, before, after_values, after, sources,
                   before_tasks, after_tasks):
    from v5_server.business.h07_role_transactions import inventory_notification
    progress = domain._progress(after_values[25009]).get(stage_id)
    if progress is None:
        raise BattleSessionError('resource-progress-missing')
    rows = [(25009, 'p25_pb.sc_25009', {'daily_battle_list': [deepcopy(progress)]})]
    old_equips = {row['equip_id'] for row in before_values.get(13009, {}).get('equip_list', [])}
    new_equips = [dict({key: deepcopy(row[key]) for key in
                       ('equip_id', 'prefab_id', 'enchant_slot_list', 'race') if key in row}, num=1) for row in
                  after_values.get(13009, {}).get('equip_list', [])
                  if row['equip_id'] not in old_equips]
    if new_equips:
        rows.append((17023, 'p17_pb.sc_17023', {'equip_list': new_equips}))
    for command, message in ((43001, 'p43_pb.sc_43001'), (42001, 'p42_pb.sc_42001')):
        if before_values.get(command) != after_values.get(command):
            rows.append((command, message, deepcopy(after_values[command])))
    if after_values[23009]['total_exp'] != before_values[23009]['total_exp']:
        rows.append((17023, 'p17_pb.sc_17023', {'normal_items': [
            {'id': 12, 'num': after_values[23009]['total_exp']},
        ]}))
    rows.append((17025, 'p17_pb.sc_17025', {'last_fatigue_recover_time':
        after_values[15009]['last_fatigue_recover_time']}))
    progress_rows = []
    old_tasks, new_tasks = before_tasks.tasks, after_tasks.tasks
    for task_id in sorted(old_tasks.keys() & new_tasks.keys()):
        old, new = old_tasks[task_id], new_tasks[task_id]
        if old['progress'] != new['progress'] and new['complete_flag'] == 0:
            progress_rows.append({key: new[key] for key in (
                'id', 'progress', 'complete_flag', 'expired_timestamp')})
    if progress_rows:
        rows.append((28007, 'p28_pb.sc_28007', {'progress_list': progress_rows}))
    changed = {ident for ident in set(before) | set(after) if before.get(ident, 0) != after.get(ident, 0)}
    if changed:
        rows.append(inventory_notification(changed, after, sources, after_values))
    previous = {hero['hero_base_info']['id']: hero for hero in before_values[14009]['hero_info_list']}
    for hero in after_values[14009]['hero_info_list']:
        if hero != previous.get(hero['hero_base_info']['id']):
            rows.append((14007, 'p14_pb.sc_14007', {'hero': hero}))
    return rows


def _successful(connection, frame, *, stage_id, battle_id, hero_ids, count, sweep,
                elapsed_ms=0, dead_count=0, before_context=None, player_info=None):
    plan = connection._plan
    if before_context is None:
        now = plan._now()
        settings = plan._settings_store.snapshot()
        before_values, before, _sources, before_tasks = _project_state(plan, settings, now)
    else:
        # A sweep precheck already captured this exact clock and revision.
        # The tuple is local to this handler invocation, never cached across
        # requests; the durable CAS still rejects an intervening store write.
        now, settings, before_values, before, _sources, before_tasks = before_context
    selected = _domain(stage_id)
    arguments = dict(hero_ids=hero_ids, battle_times=count, sweep=sweep,
                     elapsed_ms=elapsed_ms, dead_count=dead_count)
    if selected is equip_domain:
        history = settings['role_transactions']
        if type(history) is list:
            arguments.update(values=before_values,
                             reserved_equipment_ids=_reserved_equipment_ids(plan, settings))
        else:
            from v5_server.business.h09_history import HistoryView
            if not isinstance(history, HistoryView):
                raise BattleSessionError('resource-intent-invalid')
            backend = getattr(history._reader, '__self__', None)
            if backend is None or backend.heads.get('role') != history.head:
                raise BattleSessionError('resource-intent-invalid')
            highwater = backend.index_map('role-instance-highwater').get('equipment')
            if type(highwater) is not int or highwater < 0:
                raise BattleSessionError('resource-intent-invalid')
            arguments.update(values=before_values, reserved_equipment_highwater=highwater)
    make_transaction = (selected.make_battle_transaction if selected is joint_domain
                        else selected.make_transaction)
    transaction = make_transaction(stage_id, battle_id, now, **arguments)
    if transaction is None:
        raise BattleSessionError('resource-intent-invalid')
    from v5_server.business.h07_role_transactions import proficiency_transaction
    proficiency = proficiency_transaction(transaction)
    transactions = [transaction] + ([proficiency] if proficiency else [])
    # Recompute from the same persisted seed for the response. Actual inventory
    # and all task effects are validated together by the full account projector.
    trial, _own, _costs, _refunds = selected.Projector(before_values).preview(
        transaction, before_values[14009], before_values)
    candidate = deepcopy(settings)
    candidate['role_transactions'].extend(transactions)
    after_values, after, sources, after_tasks = _project_state(plan, candidate, now)
    rows = _notifications(stage_id, before_values, before, after_values, after, sources,
                          before_tasks, after_tasks)
    if not sweep and after_values.get(14503) is not None and after_values.get(14503) != before_values.get(14503):
        rows.append((14503, 'p14_pb.sc_14503', deepcopy(after_values[14503])))
    groups = trial.response['drop_groups']
    for group in groups:
        group['extra_list'] = []
    result = {'battle_id': 0 if sweep else battle_id, 'result': 1, 'dest': stage_id,
              'timestamp': now, 'clear_times': count, 'target_times': count,
              'use_seconds': elapsed_ms // 1000, 'star_list': [],
              'all_drop_list': groups, 'hero_id_list': list(hero_ids)}
    command = 54039 if sweep else 54033
    response = {'result': 0, 'battle_result': result}
    if sweep:
        # The sweep callback constructs BattleTeamPlayerTemplate from this
        # field before displaying any rewards. Manual settlement uses the
        # player already issued by 54003; 54039 has to include its own copy.
        if type(player_info) is not dict:
            raise BattleSessionError('resource-sweep-player-missing')
        response['player_info'] = player_info
    rows.append((command, f'p54_pb.sc_{command}', response))
    commit = transactions if len(transactions) > 1 else transaction
    frames = _batch(connection, frame, rows, transaction=commit, revision=settings['revision'])
    return frames, rows


def settle(connection, frame, session, sessions):
    from v5_server.business.h07_account_snapshot import InitializationError
    try:
        if session.settled:
            return _batch(connection, frame, deepcopy(session.response))
        report = session.report
        if type(report) is not PrologueReport:
            raise BattleSessionError('resource-result-not-ready')
        if report.outcome == 1:
            frames, rows = _successful(connection, frame, stage_id=session.stage_id,
                battle_id=session.battle_id, hero_ids=session.hero_ids, count=session.battle_times, sweep=False,
                elapsed_ms=report.elapsed_ms, dead_count=report.dead_count)
        else:
            rows = [(54033, 'p54_pb.sc_54033', {'result': 0, 'battle_result': {
                'battle_id': session.battle_id, 'result': report.outcome, 'dest': session.stage_id,
                'timestamp': connection._plan._now(), 'clear_times': 0, 'target_times': session.battle_times,
                'use_seconds': report.elapsed_ms // 1000, 'star_list': [],
                'all_drop_list': [{'battle_times': 1, 'gain_list': [], 'extra_list': []}],
                'hero_id_list': list(session.hero_ids),
            }})]
            frames = _batch(connection, frame, rows)
        sessions.mark_settled(session, tuple(deepcopy(rows)))
        return frames
    except (ValueError, KeyError, TypeError, CodecError, InitializationError):
        return _failure(connection, frame)


def sweep(connection, frame):
    from v5_server.business.h07_account_snapshot import InitializationError
    request = connection._decode_owned_rpc(frame, 'p54_pb.cs_54038',
        'resource-sweep-request-invalid', {'common_info', 'chapter_id'})
    from . import h09_pt_scroll_battle
    if h09_pt_scroll_battle.reserved(request.get('common_info')):
        return h09_pt_scroll_battle.sweep(connection, frame, request)
    try:
        common, count = _common(request, sweep=True)
        selected = _domain(common['dest'])
        plan, now = connection._plan, connection._plan._now()
        settings = plan._settings_store.snapshot()
        values, balances, sources, tasks = _project_state(plan, settings, now)
        if (not selected.entry_allowed(values, common['dest'], sweep=True)
                or sources.get(4) != 15009
                or balances.get(4, 0) < selected.rules.STAGES[common['dest']]['cost'] * count):
            raise BattleSessionError('resource-sweep-unavailable')
        player, heroes = _team(connection, values, common)
        battle_id = secrets.randbelow((1 << 52) - 1) + 1
        frames, _rows = _successful(connection, frame, stage_id=common['dest'], battle_id=battle_id,
            hero_ids=heroes, count=count, sweep=True,
            before_context=(now, settings, values, balances, sources, tasks),
            player_info=player['player_info'])
        return frames
    except (ValueError, KeyError, TypeError, CodecError, InitializationError):
        return _failure(connection, frame)
