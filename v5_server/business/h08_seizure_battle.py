"""Owned seizure battles and cleared main-story replay RPCs."""
from __future__ import annotations

from copy import deepcopy

from v5_server.network.framing import server_window_end
from v5_server.business.h06_session import SessionEvent
from v5_server.business.h08_battle_session import BattleSessionError
from v5_server.business import h08_seizure_rewards as scores
from v5_server.network.codec import CodecError


RPC_HANDLERS = (54030, 54032, 54300, 54034, 54038)


def _projection(plan, settings, now):
    return _account_state(plan, settings, now)[0]


def _account_state(plan, settings, now, *, provider_commands=None):
    from v5_server.business.h07_gear_rpc import _seed_values
    _day, _days, balances, sources = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False,
    )
    overlays = {}
    own, balances, sources, _rewards = plan._role_projection(
        now, settings, balances, sources, provider_overlays=overlays,
        provider_commands=provider_commands,
    )
    values = dict(_seed_values(plan))
    values.update(overlays)
    values[14009] = own
    return values, balances, sources


def _hero_progress_notifications(before_values, after_values):
    rows = []
    assignments = after_values.get(14503)
    if assignments is not None and assignments != before_values.get(14503):
        rows.append((14503, 'p14_pb.sc_14503', deepcopy(assignments)))
    before_own = before_values.get(14009, {})
    after_own = after_values.get(14009, {})
    before_heroes = {
        row['hero_base_info']['id']: row for row in before_own.get('hero_info_list', [])
        if type(row) is dict and type(row.get('hero_base_info')) is dict
        and type(row['hero_base_info'].get('id')) is int
    }
    for hero in after_own.get('hero_info_list', []):
        if type(hero) is not dict or type(hero.get('hero_base_info')) is not dict:
            continue
        hero_id = hero['hero_base_info'].get('id')
        if type(hero_id) is int and hero != before_heroes.get(hero_id):
            rows.append((14007, 'p14_pb.sc_14007', {'hero': deepcopy(hero)}))
    return rows


def _prologue_state(plan, settings, now):
    from v5_server.business.h07_gear_rpc import _seed_values, ReplayCheckpoint
    from v5_server.business.h07_task_rewards import project_task_state
    values, balances, sources = _account_state(plan, settings, now)
    if not hasattr(plan, "_task_replay_checkpoint"):
        plan._task_replay_checkpoint = ReplayCheckpoint()
    tasks = project_task_state(_seed_values(plan), settings, now,
                               checkpoint=plan._task_replay_checkpoint)
    if tasks.total_exp is not None and 23009 in values:
        values[23009] = dict(values[23009], total_exp=tasks.total_exp)
    if tasks.user_level is not None and 12009 in values:
        values[12009] = dict(values[12009], user_level=tasks.user_level)
    return values, balances, sources


def _batch(connection, frame, rows, *, transaction=None, revision=None):
    """Battle replies share the request index, including the correlated pushes."""
    start = connection._next_server_index
    if start + len(rows) - 1 > server_window_end(connection._last_ack):
        connection._reject(frame.command, "server-index-exhausted")
    frames = tuple(connection._server_frame(
        command, connection._plan._codec.encode(message, values), start + offset,
        index=frame.index,
    ) for offset, (command, message, values) in enumerate(rows))
    # Encode everything, then commit exactly once, before emitting any success.
    if transaction is not None:
        if type(transaction) is list:
            connection._plan._save_setting("role_transactions", transaction, revision)
        else:
            connection._plan._save_setting("role_transaction", transaction, revision)
    connection._last_request_index = frame.index
    connection._last_ack = frame.server_index
    connection._highest_server_index = start + len(frames) - 1
    connection._next_server_index = start + len(frames)
    connection._events.append(SessionEvent("initialization", frame.command, "seizure_battle_replied"))
    return frames


def _failure(connection, frame):
    command = {54030: 54031, 54034: 54035}.get(frame.command, 54033)
    return _batch(connection, frame, [(command, f"p54_pb.sc_{command}", {"result": 2})])


def handle_battle_rpc(connection, frame):
    if frame.command not in RPC_HANDLERS:
        return None
    plan = connection._plan
    sessions = getattr(plan, "_battle_sessions", None)
    if frame.command == 54038:
        from v5_server.business.h08_resource_battle_rpc import sweep
        return sweep(connection, frame)
    if frame.command == 54300:
        connection._validate_auxiliary_push_header(frame)
        try:
            request = plan._codec.decode("p54_pb.cs_54300", frame.body)
            battle_id = int(request.get("battle_id", ""))
            session = sessions.owned(connection, battle_id) if sessions is not None else None
            if (session is None or request.get("uid") != str(session.player_id)
                    or request.get("scene_id") != str(session.stage_id)):
                raise BattleSessionError("battle-telemetry-identity")
        except (ValueError, CodecError):
            # Telemetry never awards or mutates battle state, including stale pushes.
            return connection._accept_auxiliary_push(frame, "battle_telemetry_discarded")
        return connection._accept_auxiliary_push(frame, "battle_telemetry_accepted")
    if frame.command == 54034:
        request = connection._decode_owned_rpc(frame, "p54_pb.cs_54034",
            "story-request-invalid", {"stage_id", "activity_id"}, optional_fields={"activity_id"})
        from . import h09_skuld_battle
        from . import h09_summer_pub_battle as pub
        if request['stage_id'] in pub.game.BATTLES:
            return pub.enter(connection, frame, request, sessions, story=True) if sessions is not None else _failure(connection, frame)
        if h09_skuld_battle.reserved_story(request):
            return (h09_skuld_battle.enter(connection, frame, request, sessions, story=True)
                    if sessions is not None else _failure(connection, frame))
        return _enter_story(connection, frame, request, sessions) if sessions is not None else _failure(connection, frame)
    fields = {"common_info", "is_restarted_battle"} if frame.command == 54030 else {"battle_id"}
    request = connection._decode_owned_rpc(frame, f"p54_pb.cs_{frame.command}",
                                          "battle-request-invalid", fields)
    if sessions is None:
        return _failure(connection, frame)
    if frame.command == 54030:
        return _enter(connection, frame, request, sessions)
    return _settle(connection, frame, request, sessions)


def _enter(connection, frame, request, sessions):
    from . import h09_pt_scroll_battle
    if h09_pt_scroll_battle.reserved(request.get('common_info')):
        return h09_pt_scroll_battle.enter(connection, frame, request, sessions)
    from . import h09_sphero_battle
    if h09_sphero_battle.reserved(request.get('common_info')):
        return h09_sphero_battle.enter(connection, frame, request, sessions)
    from . import h09_quanzhou_battle
    if h09_quanzhou_battle.reserved(request.get('common_info')):
        return h09_quanzhou_battle.enter(connection, frame, request, sessions)
    from . import h09_core_normal_battle
    if h09_core_normal_battle.reserved(request.get('common_info')):
        return h09_core_normal_battle.enter(connection, frame, request, sessions)
    from . import h09_core_challenge_battle
    if h09_core_challenge_battle.reserved(request.get('common_info')):
        return h09_core_challenge_battle.enter(connection, frame, request, sessions)
    from . import h09_teaching_battle
    if h09_teaching_battle.reserved(request.get('common_info')):
        return h09_teaching_battle.enter(connection, frame, request, sessions)
    from . import h09_tower_battle
    if h09_tower_battle.reserved(request.get('common_info')):
        return h09_tower_battle.enter(connection, frame, request, sessions)
    from . import h09_hodur_battle
    if h09_hodur_battle.reserved(request.get('common_info')):
        return h09_hodur_battle.enter(connection, frame, request, sessions)
    from . import h09_osiris_battle
    if h09_osiris_battle.reserved(request.get('common_info')):
        return h09_osiris_battle.enter(connection, frame, request, sessions)
    from . import h09_skuld_battle
    from . import h09_summer_pub_battle as pub
    from . import h09_summer_board_battle as board_battle
    if board_battle.reserved(request.get('common_info')):
        return board_battle.enter(connection,frame,request,sessions)
    if pub.reserved(request.get('common_info')):
        return pub.enter(connection, frame, request, sessions)
    if h09_skuld_battle.reserved(request.get('common_info')):
        return h09_skuld_battle.enter(connection, frame, request, sessions)
    from . import h09_ash_battle
    if h09_ash_battle.reserved(request.get('common_info')):
        return h09_ash_battle.enter(connection, frame, request, sessions)
    from v5_server.business.h08_battle_player import build_player
    from v5_server.business import h07_formations as formations
    from v5_server.business.h07_account_snapshot import InitializationError
    from v5_server.business import h09_warchess_battle
    if h09_warchess_battle.reserved(request.get('common_info')):
        return h09_warchess_battle.enter(connection, frame, request, sessions)
    from v5_server.business import h09_polyhedron_battle
    if h09_polyhedron_battle.reserved(request.get('common_info')):
        return h09_polyhedron_battle.enter(connection, frame, request, sessions)
    from v5_server.business import h09_pinball_battle
    if h09_pinball_battle.reserved(request.get('common_info')):
        return h09_pinball_battle.enter(connection, frame, request, sessions)
    from v5_server.business import h09_rogueteam_battle
    if h09_rogueteam_battle.reserved(request.get('common_info')):
        return h09_rogueteam_battle.enter(connection, frame, request, sessions)
    session = None
    try:
        common = request["common_info"]
        if type(common) is dict and common.get("type") == 1:
            return _enter_prologue(connection, frame, request, sessions)
        if type(common) is dict and common.get("type") == 13:
            return _enter_hero_trial(connection, frame, request, sessions)
        if type(common) is dict and common.get("type") in (2, 8, 9):
            from v5_server.business.h08_resource_battle_rpc import enter
            return enter(connection, frame, request, sessions)
        if type(common) is dict and common.get("type") in (10, 11, 35, 100):
            from v5_server.business.h08_weekly_modes import enter
            return enter(connection, frame, request, sessions)
        if (request["is_restarted_battle"] != 0 or type(common) is not dict
                or common.get("type") != 53 or common.get("activity_id") != 0
                or common.get("battle_times", 1) != 1 or common.get("index", 0) != 0
                or common.get("battle_vs", 305) != 305 or common.get("opts", [])):
            raise BattleSessionError("battle-entry-out-of-scope")
        plan = connection._plan
        now = plan._now()
        settings = plan._settings_store.snapshot()
        values = _projection(plan, settings, now)
        provider = values.get(35011, {})
        if common.get("dest") != provider.get("stage_id"):
            raise BattleSessionError("battle-stage-unavailable")
        config = connection._base._broker._config
        player = build_player(values, common, config.user_id,
                              channel=config.channel_id, server=config.server_id)
        transaction = formations.make_battle_transaction(
            common["dest"], common, now, values[14009], values, config.user_id,
        )
        session = sessions.issue(connection, config.user_id, stage_id=common["dest"],
                                 selection_snapshot=scores._logical_score_day(now))
        session.hero_ids = tuple(row["hero_id"] for row in common["hero_list"])
        rows = [
            (54031, "p54_pb.sc_54031", {"result": 0}),
            (54003, "p54_pb.sc_54003", player),
            (54007, "p54_pb.sc_54007", {"battle_start": {
                "result": 0, "battle_id": session.battle_id,
                "battle_server_ip": "127.0.0.1", "battle_server_port": str(plan._battle_udp_port),
            }}),
        ]
        return _batch(
            connection, frame, rows, transaction=transaction,
            revision=settings["revision"] if transaction is not None else None,
        )
    except (ValueError, KeyError, TypeError, CodecError, InitializationError):
        if session is not None:
            sessions.cancel(session)
        return _failure(connection, frame)


def _settle(connection, frame, request, sessions):
    from v5_server.business.h07_account_snapshot import InitializationError
    try:
        owned = sessions.owned(connection, request['battle_id'])
    except BattleSessionError:
        return _failure(connection, frame)
    if owned.mode == 'quanzhou':
        from .h09_quanzhou_battle import settle
        return settle(connection, frame, owned, sessions)
    if owned.mode == 'pt_scroll':
        from .h09_pt_scroll_battle import settle
        return settle(connection, frame, owned, sessions)
    if owned.mode == 'core_normal':
        from .h09_core_normal_battle import settle
        return settle(connection, frame, owned, sessions)
    if owned.mode == 'core_challenge':
        from .h09_core_challenge_battle import settle
        return settle(connection, frame, owned, sessions)
    if owned.mode == 'teaching':
        from .h09_teaching_battle import settle
        return settle(connection, frame, owned, sessions)
    if owned.mode == 'warchess':
        from v5_server.business.h09_warchess_battle import settle
        return settle(connection, frame, owned, sessions)
    if owned.mode == 'polyhedron':
        from v5_server.business.h09_polyhedron_battle import settle
        return settle(connection, frame, owned, sessions)
    if owned.mode == 'pinball':
        from v5_server.business.h09_pinball_battle import settle
        return settle(connection, frame, owned, sessions)
    if owned.mode == 'rogueteam':
        from v5_server.business.h09_rogueteam_battle import settle
        return settle(connection, frame, owned, sessions)
    if owned.mode == 'ash_shoot':
        from .h09_ash_battle import settle
        return settle(connection, frame, owned, sessions)
    if owned.mode == 'hodur':
        from .h09_hodur_battle import settle
        return settle(connection, frame, owned, sessions)
    if owned.mode == 'tower':
        from .h09_tower_battle import settle
        return settle(connection, frame, owned, sessions)
    if owned.mode == 'osiris':
        from .h09_osiris_battle import settle
        return settle(connection, frame, owned, sessions)
    if owned.mode=='summer_board':
        from .h09_summer_board_battle import settle
        return settle(connection,frame,owned,sessions)
    if owned.mode in ('summer_pub', 'summer_pub_story'):
        from .h09_summer_pub_battle import settle
        return settle(connection, frame, owned, sessions)
    if owned.mode in ('skuld', 'skuld_story'):
        from .h09_skuld_battle import settle
        return settle(connection, frame, owned, sessions)
    if owned.mode == 'sphero':
        from .h09_sphero_battle import settle
        return settle(connection, frame, owned, sessions)
    try:
        session = sessions.owned(connection, request["battle_id"])
        if session.mode == "story":
            return _settle_story(connection, frame, session, sessions)
        if session.mode == "prologue":
            return _settle_prologue(connection, frame, session, sessions)
        if session.mode == "hero_trial":
            return _settle_hero_trial(connection, frame, session, sessions)
        if session.mode == "resource":
            from v5_server.business.h08_resource_battle_rpc import settle
            return settle(connection, frame, session, sessions)
        if session.mode in ("black_zone", "dream_reconstruction", "dream_normal", "mythic_normal"):
            from v5_server.business.h08_weekly_modes import settle
            return settle(connection, frame, session, sessions)
        if session.settled:
            return _batch(connection, frame, deepcopy(session.response))
        plan = connection._plan
        now = plan._now()
        if session.selection_snapshot != scores._logical_score_day(now):
            sessions.invalidate(session)
            raise BattleSessionError("battle-score-day-expired")
        if session.report is None:
            raise BattleSessionError("battle-result-not-ready")
        settings = plan._settings_store.snapshot()
        transaction = scores.make_score_transaction(session.report, now, stage_id=session.stage_id)
        if transaction is None:
            raise BattleSessionError("battle-score-invalid")
        candidate = deepcopy(settings)
        candidate["role_transactions"].append(transaction)
        after = _projection(plan, candidate, now)[35011]
        score = scores._score_for_wave(session.report.seizure_wave_index, scores._logical_score_day(now))
        if score is None:
            raise BattleSessionError("battle-score-overflow")
        result = 1 if session.report.outcome == 1 else 2
        rows = [
            (35013, "p35_pb.sc_35013", {
                "is_valid": True, "score": score,
                "today_max_score": after["today_max_score"], "sum_score": after["sum_score"],
            }),
            (54033, "p54_pb.sc_54033", {"result": 0, "battle_result": {
                "battle_id": session.battle_id, "result": result, "dest": session.stage_id,
                "timestamp": now, "clear_times": int(result == 1), "target_times": 1,
                "use_seconds": session.report.elapsed_ms // 1000,
                "star_list": [], "all_drop_list": [{"battle_times": 1, "gain_list": [], "extra_list": []}],
                "hero_id_list": list(session.hero_ids),
            }}),
        ]
        from .h09_newbie_v3_adapter import available
        if available(plan):
            from .h07_gear_rpc import _seed_values
            from .h07_task_rewards import task_progress_notifications
            progress = task_progress_notifications(_seed_values(plan), settings, candidate, now,
                                                   checkpoint=plan._sqlite_runtime.task_checkpoint)
            if progress is not None:
                rows.insert(len(rows) - 1, progress)
        frames = _batch(connection, frame, rows, transaction=transaction, revision=settings["revision"])
        sessions.mark_settled(session, tuple(deepcopy(rows)))
        return frames
    except (ValueError, KeyError, TypeError, CodecError, InitializationError):
        return _failure(connection, frame)


def _enter_hero_trial(connection, frame, request, sessions):
    from v5_server.business import h08_hero_trial as trial
    from v5_server.business.h08_battle_player import build_hero_trial_player
    from v5_server.business.h07_account_snapshot import InitializationError
    session = None
    try:
        common = request['common_info']
        if request['is_restarted_battle'] != 0:
            raise BattleSessionError('hero-trial-restart-unsupported')
        plan, now = connection._plan, connection._plan._now()
        settings = plan._settings_store.snapshot()
        if getattr(plan, '_sqlite_runtime', None) is not None:
            from . import h09_teaching_adapter as teaching_adapter
            from . import h09_teaching_battle as teaching_battle
            from . import h09_teaching_progress as teaching_progress
            observed = teaching_adapter.observe(plan, settings, now)
            clear_times = teaching_progress.clear_times(trial.STAGE, observed['values'])
            if type(clear_times) is not int:
                raise BattleSessionError('hero-trial-progress-unknown')
            if clear_times > 0:
                return teaching_battle.enter(connection, frame, request, sessions)
        values = _projection(plan, settings, now)
        trial.validate_entry_state(values)
        config = connection._base._broker._config
        player = build_hero_trial_player(values, common, config.user_id,
                                         channel=config.channel_id, server=config.server_id)
        session = sessions.issue(connection, config.user_id, stage_id=trial.STAGE, mode='hero_trial')
        session.hero_ids = (117001,)
        return _batch(connection, frame, [
            (54031, 'p54_pb.sc_54031', {'result': 0}),
            (54003, 'p54_pb.sc_54003', player),
            (54007, 'p54_pb.sc_54007', {'battle_start': {
                'result': 0, 'battle_id': session.battle_id,
                'battle_server_ip': '127.0.0.1', 'battle_server_port': str(plan._battle_udp_port)}}),
        ])
    except (ValueError, KeyError, TypeError, CodecError, InitializationError):
        if session is not None:
            sessions.cancel(session)
        return _failure(connection, frame)


def _settle_hero_trial(connection, frame, session, sessions):
    from v5_server.business import h08_hero_trial as trial
    from v5_server.business.h07_account_snapshot import InitializationError
    from v5_server.business.h07_gear_rpc import _seed_values
    from v5_server.business.h07_role_transactions import inventory_notification
    from v5_server.business.h07_task_rewards import task_progress_notifications
    from v5_server.network.battle_report import PrologueReport
    try:
        if session.settled:
            return _batch(connection, frame, deepcopy(session.response))
        report = session.report
        if type(report) is not PrologueReport or report.outcome not in (1, 3):
            raise BattleSessionError('hero-trial-result-unsupported')
        plan, now = connection._plan, connection._plan._now()
        if report.outcome == 3:
            # Retained damage-test index101 explicitly returns result3,
            # clear_times0 and no drops. Entry is free and no provider changes
            # accompany this result; preserve the complete save byte-for-byte.
            rows = [(54033, 'p54_pb.sc_54033', {'result': 0, 'battle_result': {
                'battle_id': session.battle_id, 'result': 3, 'dest': session.stage_id,
                'timestamp': now, 'clear_times': 0, 'target_times': 1,
                'use_seconds': report.elapsed_ms // 1000, 'hero_id_list': [trial.HERO], 'buff_id': 0}})]
            frames = _batch(connection, frame, rows)
            sessions.mark_settled(session, tuple(deepcopy(rows)))
            return frames
        settings = plan._settings_store.snapshot()
        before_values, before, _sources = _account_state(plan, settings, now)
        if not trial.can_enter(before_values):
            raise BattleSessionError('hero-trial-already-cleared')
        transaction = trial.make_transaction(session.battle_id, now)
        candidate = deepcopy(settings)
        candidate['role_transactions'].append(transaction)
        after_values, after, sources = _account_state(plan, candidate, now)
        progress = next(row for row in after_values[47003]['hero_teaching_list']
                        if row['hero_id'] == trial.HERO)
        rows = [(47003, 'p47_pb.sc_47003', {'hero_teaching_list': [deepcopy(progress)]})]
        tasks = task_progress_notifications(_seed_values(plan), settings, candidate, now,
                                           checkpoint=getattr(plan, '_task_replay_checkpoint', None))
        if tasks is not None:
            rows.append(tasks)
        changed = {i for i in set(before) | set(after) if before.get(i, 0) != after.get(i, 0)}
        if changed:
            rows.append(inventory_notification(changed, after, sources, after_values))
        rows.append((54033, 'p54_pb.sc_54033', {'result': 0, 'battle_result': {
            'battle_id': session.battle_id, 'result': 1, 'dest': session.stage_id,
            'timestamp': now, 'clear_times': 1, 'target_times': 1,
            'use_seconds': report.elapsed_ms // 1000, 'star_list': [],
            'all_drop_list': [{'battle_times': 1, 'gain_list': deepcopy(list(trial.REWARDS)),
                               'extra_list': []}], 'hero_id_list': [trial.HERO], 'buff_id': 0}}))
        frames = _batch(connection, frame, rows, transaction=transaction, revision=settings['revision'])
        sessions.mark_settled(session, tuple(deepcopy(rows)))
        return frames
    except (ValueError, KeyError, TypeError, CodecError, InitializationError, StopIteration):
        return _failure(connection, frame)


def _enter_prologue(connection, frame, request, sessions):
    from v5_server.business import h08_story_replay as chapters
    from v5_server.business.h08_battle_player import build_prologue_player
    from v5_server.business.h07_account_snapshot import InitializationError
    session = None
    try:
        common = request["common_info"]
        if (request["is_restarted_battle"] != 0
                or common.get("index", 0) != 0 or common.get("opts", [])):
            raise BattleSessionError("prologue-entry-out-of-scope")
        plan, now = connection._plan, connection._plan._now()
        settings = plan._settings_store.snapshot()
        values, balances, _sources = _prologue_state(plan, settings, now)
        config = connection._base._broker._config
        player = build_prologue_player(values, common, config.user_id,
            channel=config.channel_id, server=config.server_id)
        if not chapters.can_enter_battle(values, common["dest"]):
            raise BattleSessionError("prologue-stage-locked")
        from v5_server.business.h08_prologue_rules import (
            CHAPTER_MAINLINE_HYBRID_STAGES, CHAPTER_MAINLINE_OWNED_STAGES,
            STAGES, TRIAL_HEROES,
        )
        from v5_server.business import h08_chapter19_map, h08_chapter_v2_map
        owned_stages = ({1030108, 1030109} | h08_chapter19_map.OWNED_STAGES
                        | h08_chapter_v2_map.OWNED_STAGES | CHAPTER_MAINLINE_OWNED_STAGES)
        hybrid_stages = CHAPTER_MAINLINE_HYBRID_STAGES
        stage = STAGES[common["dest"]]
        hero_refs = common.get("hero_list", [])
        if type(hero_refs) is not list:
            raise BattleSessionError("prologue-team-invalid")
        if common["dest"] in hybrid_stages:
            owned_hero_ids = tuple(
                row["hero_id"] for row in hero_refs
                if row.get("hero_type") == 1
            )
        else:
            owned_hero_ids = tuple(row["hero_id"] for row in hero_refs)
        if common["dest"] in chapters.rules.MAINLINE_STAGES:
            preflight = chapters.make_mainline_transaction(values, common["dest"], 1, 1, 0, 0, now,
                hero_ids=owned_hero_ids if common["dest"] in (owned_stages | hybrid_stages) else (),
                resurrect_times=0, hit_count=0 if common["dest"] in chapters.HIT_COUNT_STAGES else None)
            if preflight is None:
                raise BattleSessionError("mainline-intent-invalid")
            _trial, _own, costs, _refunds = chapters.Projector(values).preview(preflight, values[14009], values)
            cost = costs.get(4, 0)
        else:
            cost = stage["cost"]
        if balances.get(4, 0) < cost:
            raise BattleSessionError("prologue-stamina-insufficient")
        session = sessions.issue(connection, config.user_id,
                                 stage_id=common["dest"], mode="prologue")
        if common['dest'] in h08_chapter_v2_map.STAGE_EVENTS:
            from v5_server.business.h08_chapter19_map import _candidate
            map_projector, _map_own, _map_values = _candidate(plan, settings, h08_chapter_v2_map, now)
            session.chapter_map_token = map_projector.battle_token(common['dest'])
        if common["dest"] in (
                owned_stages | set(h08_chapter19_map.TRIAL_STAGES)
                | set(h08_chapter_v2_map.TRIAL_STAGES)):
            session.hero_ids = owned_hero_ids
            session.owned_hero_ids = owned_hero_ids if common["dest"] in owned_stages else ()
        elif common["dest"] in chapters.prologue_rules.CHAPTER_MAINLINE_TRIAL_DATA_BY_STAGE:
            standards = chapters.prologue_rules.CHAPTER_MAINLINE_TRIAL_DATA_BY_STAGE[common["dest"]]["standard"]
            fixed_hero_ids = tuple(standards[str(template)]["hero_id"] for template in stage["standard_ids"])
            session.owned_hero_ids = owned_hero_ids if common["dest"] in hybrid_stages else ()
            session.hero_ids = fixed_hero_ids + session.owned_hero_ids
        else:
            session.hero_ids = tuple(
                                TRIAL_HEROES[standard_id]["hero_config_id"]
                                if standard_id in TRIAL_HEROES else
                                chapters.prologue_rules.CHAPTER_EARLY_TRIAL_DATA["standard"][str(standard_id)]["hero_id"]
                                for standard_id in stage["standard_ids"]
            )
            session.owned_hero_ids = ()
        return _batch(connection, frame, [
            (54031, "p54_pb.sc_54031", {"result": 0}),
            (54003, "p54_pb.sc_54003", player),
            (54007, "p54_pb.sc_54007", {"battle_start": {
                "result": 0, "battle_id": session.battle_id,
                "battle_server_ip": "127.0.0.1", "battle_server_port": str(plan._battle_udp_port),
            }}),
        ])
    except (ValueError, KeyError, TypeError, CodecError, InitializationError):
        if session is not None:
            sessions.cancel(session)
        return _failure(connection, frame)


def _settle_prologue(connection, frame, session, sessions):
    from v5_server.business import (
        h08_story_replay as chapters, h08_chapter19_map, h08_chapter_v2_map,
        h08_prologue_rules,
    )
    from v5_server.business.h07_account_snapshot import InitializationError
    from v5_server.business.h07_gear_rpc import _seed_values
    from v5_server.business.h07_role_transactions import inventory_notification
    from v5_server.business.h07_task_rewards import task_progress_notifications
    from v5_server.network.battle_report import PrologueReport, PrologueReportWithResurrection
    try:
        if session.settled:
            return _batch(connection, frame, deepcopy(session.response))
        report = session.report
        if type(report) not in (PrologueReport, PrologueReportWithResurrection):
            raise BattleSessionError("prologue-result-not-ready")
        plan, now = connection._plan, connection._plan._now()
        needs_resurrection_report = session.stage_id in chapters.RESURRECTION_REPORT_STAGES
        if needs_resurrection_report and type(report) is not PrologueReportWithResurrection:
            raise BattleSessionError("prologue-resurrection-unreported")
        resurrect_times = report.resurrect_times if needs_resurrection_report else 0
        result = {
            "battle_id": session.battle_id, "result": report.outcome, "dest": session.stage_id,
            "timestamp": now, "clear_times": int(report.outcome == 1), "target_times": 1,
            "use_seconds": report.elapsed_ms // 1000,
            "star_list": chapters.battle_stars(report.outcome, report.elapsed_ms, report.dead_count,
                stage_id=session.stage_id if session.stage_id in chapters.rules.MAINLINE_STAGES else None,
                resurrect_times=resurrect_times, fall_down_num=report.fall_down_num, hit_count=report.hit_count),
            "all_drop_list": [{"battle_times": 1, "gain_list": [], "extra_list": []}],
            "hero_id_list": list(session.hero_ids),
        }
        rows = []
        transaction, revision = None, None
        if report.outcome == 1:
            settings = plan._settings_store.snapshot()
            before_values, before, _sources = _prologue_state(plan, settings, now)
            if session.stage_id in chapters.rules.MAINLINE_STAGES:
                transaction = chapters.make_mainline_transaction(
                    before_values, session.stage_id, session.battle_id, report.outcome,
                    report.elapsed_ms, report.dead_count, now,
                    hero_ids=getattr(session, "owned_hero_ids", session.hero_ids) if session.stage_id in (
                        {1030108, 1030109} | h08_chapter19_map.OWNED_STAGES
                        | h08_chapter_v2_map.OWNED_STAGES
                        | h08_prologue_rules.CHAPTER_MAINLINE_OWNED_STAGES
                        | h08_prologue_rules.CHAPTER_MAINLINE_HYBRID_STAGES
                    ) else (),
                    resurrect_times=resurrect_times,
                    fall_down_num=report.fall_down_num,
                    hit_count=report.hit_count,
                )
            else:
                transaction = chapters.make_battle_transaction(
                    session.stage_id, session.battle_id, report.outcome,
                    report.elapsed_ms, report.dead_count, now,
                )
            if transaction is None:
                raise BattleSessionError("prologue-intent-invalid")
            from v5_server.business.h07_role_transactions import proficiency_transaction
            proficiency = proficiency_transaction(transaction)
            transactions = [transaction] + ([proficiency] if proficiency else [])
            map_token = getattr(session, 'chapter_map_token', '')
            if map_token and transaction['kind'] == 'chapter_mainline_clear':
                from v5_server.business.h08_chapter19_map import _candidate
                map_projector, _map_own, _map_values = _candidate(plan, settings, h08_chapter_v2_map, now)
                if map_projector.battle_token(session.stage_id) == map_token:
                    transactions.append({'kind': 'chapter_map_advance', 'target_id': session.stage_id,
                        'items': [], 'timestamp': now,
                        'request': {'token': map_token, 'battle_id': session.battle_id}})
            candidate = deepcopy(settings)
            candidate["role_transactions"].extend(transactions)
            after_values, after, sources = _prologue_state(plan, candidate, now)
            progress = chapters.battle_progress(after_values[24009], session.stage_id)
            if progress is None:
                raise BattleSessionError("prologue-progress-missing")
            opened = chapters.chapter19_open_rows(after_values[24009]['user_chapter_list'],
                after_values[12009]['user_level'], after_stage=session.stage_id)
            rows.append((24009, "p24_pb.sc_24009", {"user_chapter_list": [progress, *opened]}))
            if any(t['kind'] == 'chapter_map_advance' for t in transactions):
                rows.append((24061, 'p24_pb.sc_24061', deepcopy(after_values[24061])))
            total_exp = after_values[23009]["total_exp"]
            if total_exp != before_values[23009]["total_exp"]:
                rows.append((17023, "p17_pb.sc_17023", {"normal_items": [{"id": 12, "num": total_exp}]}))
            if transaction["kind"] == "chapter_battle" or after_values[15009]["last_fatigue_recover_time"] != before_values[15009]["last_fatigue_recover_time"]:
                rows.append((17025, "p17_pb.sc_17025", {"last_fatigue_recover_time":
                    after_values[15009]["last_fatigue_recover_time"]}))
            tasks = task_progress_notifications(_seed_values(plan), settings, candidate, now,
                                               checkpoint=plan._task_replay_checkpoint)
            if tasks is not None:
                rows.append(tasks)
            if after_values.get(14503) is not None and after_values.get(14503) != before_values.get(14503):
                rows.append((14503, 'p14_pb.sc_14503', deepcopy(after_values[14503])))
            changed = {item_id for item_id in set(before) | set(after)
                       if before.get(item_id, 0) != after.get(item_id, 0)}
            if changed:
                rows.append(inventory_notification(changed, after, sources, after_values))
            rows.extend(chapters.mainline_fragment_notifications(transaction, after_values[14009], before_values[14009]))
            previous_heroes = {hero["hero_base_info"]["id"]: hero
                               for hero in before_values[14009]["hero_info_list"]}
            for hero in after_values[14009]["hero_info_list"]:
                if hero != previous_heroes.get(hero["hero_base_info"]["id"]):
                    rows.append((14007, "p14_pb.sc_14007", {"hero": hero}))
            from v5_server.business.h07_role_transactions import archive_unlock_notifications
            rows.extend(archive_unlock_notifications(before_values[14009], after_values[14009]))
            if transaction["kind"] == "chapter_mainline_clear":
                result["all_drop_list"][0]["gain_list"] = chapters.mainline_rewards(transaction)
                from .h09_newbie_v3_adapter import transition_notifications
                rows.extend(transition_notifications(before_values, after_values))
            revision = settings["revision"]
        rows.append((54033, "p54_pb.sc_54033", {"result": 0, "battle_result": result}))
        commit = (transactions if len(transactions) > 1 else transaction) if transaction is not None else None
        frames = _batch(connection, frame, rows, transaction=commit, revision=revision)
        sessions.mark_settled(session, tuple(deepcopy(rows)))
        return frames
    except (ValueError, KeyError, TypeError, CodecError, InitializationError):
        return _failure(connection, frame)


def _enter_story(connection, frame, request, sessions):
    from v5_server.business import h08_story_replay as stories
    from v5_server.business.h07_account_snapshot import InitializationError
    session = None
    try:
        if request.get("activity_id", 0) != 0:
            raise BattleSessionError("story-activity-unavailable")
        plan = connection._plan
        values, _balances, _sources = _prologue_state(plan, plan._settings_store.snapshot(), plan._now())
        stage_id = request["stage_id"]
        from v5_server.business.h08_prologue_rules import STAGES as battle_stages
        if (stage_id in stories.rules.MAINLINE_STAGES and stage_id not in battle_stages
                and stories.rules.MAINLINE_STAGES[stage_id]["stars"] in (0, 1)):
            preflight = stories.make_mainline_transaction(values, stage_id, 1, 1, 0, 0, plan._now())
            if preflight is None:
                if not _can_replay_legacy_mainline_story(stories, values, stage_id):
                    raise BattleSessionError("story-stage-locked")
            else:
                stories.Projector(values).preview(preflight, values[14009], values)
        elif stage_id not in stories.allowed_targets(values)["chapter_story_replay"]:
            raise BattleSessionError("story-replay-unavailable")
        session = sessions.issue(connection, connection._base._broker._config.user_id,
                                 stage_id=stage_id, mode="story")
        from v5_server.business import h08_chapter_v2_map as chapter_map
        if stage_id in chapter_map.STAGE_EVENTS:
            from v5_server.business.h08_chapter19_map import _candidate
            map_projector, _own, _values = _candidate(plan, plan._settings_store.snapshot(), chapter_map, plan._now())
            session.chapter_map_token = map_projector.battle_token(stage_id)
        return _batch(connection, frame, [(54035, "p54_pb.sc_54035", {
            "result": 0, "battle_id": session.battle_id,
        })])
    except (ValueError, KeyError, TypeError, CodecError, InitializationError):
        if session is not None:
            sessions.cancel(session)
        return _failure(connection, frame)


def _can_replay_legacy_mainline_story(stories, values, stage_id):
    return (stage_id in stories.LEGACY_MAINLINE_STORY_REPLAY_FALLBACKS
            and stage_id in stories.allowed_targets(values)["chapter_story_replay"])


def _settle_story(connection, frame, session, sessions):
    from v5_server.business import h08_story_replay as stories
    from v5_server.business.h07_account_snapshot import InitializationError
    try:
        if session.settled:
            return _batch(connection, frame, deepcopy(session.response))
        plan = connection._plan
        now = plan._now()
        settings = plan._settings_store.snapshot()
        if session.stage_id in stories.rules.MAINLINE_STAGES:
            before_values, before_balances, _sources = _prologue_state(plan, settings, now)
            transaction = stories.make_mainline_transaction(before_values, session.stage_id,
                session.battle_id, 1, 0, 0, now)
            if (transaction is None
                    and _can_replay_legacy_mainline_story(stories, before_values, session.stage_id)):
                transaction = stories.make_transaction(session.stage_id, session.battle_id, now)
        else:
            transaction = stories.make_transaction(session.stage_id, session.battle_id, now)
        if transaction is None:
            raise BattleSessionError("story-intent-invalid")
        transactions = [transaction]
        from v5_server.business import h08_chapter_v2_map as chapter_map
        map_token = getattr(session, 'chapter_map_token', '')
        if map_token and transaction['kind'] == 'chapter_mainline_clear':
            from v5_server.business.h08_chapter19_map import _candidate
            map_projector, _map_own, _map_values = _candidate(plan, settings, chapter_map, now)
            if map_projector.battle_token(session.stage_id) == map_token:
                transactions.append({'kind': 'chapter_map_advance', 'target_id': session.stage_id,
                    'items': [], 'timestamp': now,
                    'request': {'token': map_token, 'battle_id': session.battle_id}})
        if (transaction['kind'] == 'chapter_mainline_clear' and session.stage_id == 1030106
                and transaction['request']['first_clear']):
            from v5_server.business.h07_gear_rpc import next_instance_ids
            transactions.append({'kind': 'mainline_instance_reward', 'target_id': 1030106,
                'items': [{'id': 410029, 'num': 1}], 'timestamp': now,
                'request': {'equipment_uids': next_instance_ids(plan, settings, 1, namespace='equip')}})
        pt_mainline_transactions = []
        if transaction['kind'] == 'chapter_mainline_clear':
            from . import h09_pt_scroll
            pt_mainline_transactions = h09_pt_scroll.make_mainline_transactions(transaction, before_values)
            transactions.extend(pt_mainline_transactions)
        candidate = deepcopy(settings)
        candidate["role_transactions"].extend(transactions)
        if transaction["kind"] == "chapter_mainline_clear":
            after_values, after_balances, sources = _prologue_state(plan, candidate, now)
            provider = after_values[24009]
        else:
            provider = _projection(plan, candidate, now)[24009]
        progress = next(row for row in provider["user_chapter_list"] if row["id"] == session.stage_id)
        opened = (stories.chapter19_open_rows(provider['user_chapter_list'],
                  after_values[12009]['user_level'], after_stage=session.stage_id)
                  if transaction['kind'] == 'chapter_mainline_clear' else [])
        rows = [
            (24009, "p24_pb.sc_24009", {"user_chapter_list": [deepcopy(progress), *opened]}),
            (54033, "p54_pb.sc_54033", {"result": 0, "battle_result": {
                "battle_id": session.battle_id, "result": 1, "dest": session.stage_id,
                "timestamp": now, "clear_times": 1, "target_times": 1, "use_seconds": 0,
                "star_list": ([{"star_id": 101, "now_progress": 1, "need_progress": 1, "is_achieve": 1}]
                              if stories.rules.MAINLINE_STAGES.get(session.stage_id, {}).get('stars', 1) else []),
                "all_drop_list": [{"battle_times": 1, "gain_list": [], "extra_list": []}],
                "hero_id_list": [],
            }}),
        ]
        if transaction["kind"] == "chapter_mainline_clear":
            from v5_server.business.h07_role_transactions import inventory_notification
            from .h09_newbie_v3_adapter import transition_notifications
            for notification in transition_notifications(before_values, after_values):
                rows.insert(-1, notification)
            if after_values.get(14503) is not None and after_values.get(14503) != before_values.get(14503):
                rows.insert(-1, (14503, 'p14_pb.sc_14503', deepcopy(after_values[14503])))
            rows[-1][2]["battle_result"]["all_drop_list"][0]["gain_list"] = stories.mainline_rewards(transaction)
            if len(transactions) > 1 and transactions[1]['kind'] == 'mainline_instance_reward':
                from v5_server.business.h07_task_rewards import _add_task_instances
                notification = _add_task_instances(None, before_values, after_values, before_values)
                if notification is None or len(notification[2].get('equip_list', [])) != 1:
                    raise BattleSessionError('mainline-instance-projection-invalid')
                rows[-1][2]['battle_result']['all_drop_list'][0]['gain_list'].extend(transactions[1]['items'])
                rows.insert(-1, notification)
            if any(t['kind'] == 'chapter_map_advance' for t in transactions):
                rows.insert(-1, (24061, 'p24_pb.sc_24061', deepcopy(after_values[24061])))
            if pt_mainline_transactions:
                from . import h09_pt_scroll
                activities = h09_pt_scroll.rules.activity_overlay(before_values.get(11001, {}), now)
                for pt_transaction in pt_mainline_transactions:
                    notices = h09_pt_scroll.state_notifications(
                        before_values.get(h09_pt_scroll.PROVIDER_COMMAND),
                        after_values.get(h09_pt_scroll.PROVIDER_COMMAND),
                        pt_transaction['request']['activity_id'], activities, now,
                    )
                    rows.extend(row for row in notices if row[0] == 28007)
            changed = {item_id for item_id in set(before_balances) | set(after_balances)
                       if before_balances.get(item_id, 0) != after_balances.get(item_id, 0)}
            if changed:
                rows.insert(-1, inventory_notification(changed, after_balances, sources, after_values))
            servant_uid = transaction["request"]["servant_uid"]
            if servant_uid:
                rows.insert(-1, (17023, "p17_pb.sc_17023", {"weapon_list": [{
                    "uid": servant_uid, "item": {"id": 2340001, "num": 1},
                }]}))
        frames = _batch(connection, frame, rows, transaction=transactions, revision=settings["revision"])
        sessions.mark_settled(session, tuple(deepcopy(rows)))
        return frames
    except (ValueError, KeyError, TypeError, CodecError, InitializationError):
        return _failure(connection, frame)
