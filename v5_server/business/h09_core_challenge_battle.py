"""Owned client battles and durable result receipts for Core Challenge."""
from copy import deepcopy

from . import h09_core_challenge as engine
from . import h09_core_challenge_projector as mode_projector
from . import h09_core_challenge_scope as scope
from .h08_battle_session import BattleSessionError
from .h09_core_normal import OUTCOME_LOSS, OUTCOME_WIN
from ..network.battle_report import ModeReport


MODE = "core_challenge"
_MODE_BY_BATTLE_TYPE = {
    battle_type: mode for mode, battle_type in scope.MODE_BATTLE_TYPES.items()
}
STAGES = frozenset(row[1] for row in scope.get_stage_identities())
_UINT32_MAX = 0xFFFFFFFF
_UINT64_MAX = 0xFFFFFFFFFFFFFFFF
_WINDOW_FIELDS = frozenset({
    "mode", "child_activity_id", "parent_activity_id", "absolute_start",
    "window_stop", "source_command",
})
_SELECTION_FIELDS = frozenset({
    "owner", "player_id", "save_id", "mode", "activity_id",
    "parent_activity_id", "stage_id", "team_index", "battle_id", "hero_ids",
    "active_affixes", "window", "settled",
})


def reserved(common):
    """Route all four closed challenge battle types and their destinations."""
    return type(common) is dict and (
        type(common.get("type")) is int
        and common["type"] in _MODE_BY_BATTLE_TYPE
        or type(common.get("dest")) is int and common["dest"] in STAGES
    )


def _fail(code):
    raise BattleSessionError("core-challenge-battle-" + code)


def _uint(value, maximum=_UINT32_MAX, *, minimum=0):
    return type(value) is int and minimum <= value <= maximum


def _same(left, right):
    if type(left) is not type(right):
        return False
    if type(left) is dict:
        return (set(left) == set(right)
                and all(_same(left[key], right[key]) for key in left))
    if type(left) in (list, tuple):
        return (len(left) == len(right)
                and all(_same(a, b) for a, b in zip(left, right)))
    return left == right


def _request_common(request):
    if (type(request) is not dict
            or type(request.get("is_restarted_battle")) is not int
            or request["is_restarted_battle"] != 0):
        _fail("restart-invalid")
    common = request.get("common_info")
    if type(common) is not dict:
        _fail("common-invalid")
    allowed = {
        "hero_list", "type", "dest", "activity_id", "battle_times", "index",
        "cooperate_unique_skill_id", "cooperate_unique_skill_level", "battle_vs",
        "mimir_info", "opts",
    }
    if set(common) - allowed:
        _fail("common-field-unsupported")
    battle_type = common.get("type")
    mode = _MODE_BY_BATTLE_TYPE.get(battle_type) if type(battle_type) is int else None
    stage_id = common.get("dest")
    activity_id = common.get("activity_id")
    if (mode is None or not _uint(stage_id, minimum=1)
            or not _uint(activity_id, minimum=1)):
        _fail("common-invalid")
    for field, expected in {
        "battle_times": 1,
        "index": 0,
        "battle_vs": 305,
    }.items():
        value = common.get(field, 0 if field == "index" else None)
        if type(value) is not int or value != expected:
            _fail("common-invalid")
    opts = common.get("opts")
    if type(opts) is not list or len(opts) != 2:
        _fail("opts-invalid")
    parsed_opts = []
    for row, expected_key in zip(opts, (1, 2)):
        if (type(row) is not dict or set(row) not in ({"key"}, {"key", "value"})
                or type(row.get("key")) is not int or row["key"] != expected_key):
            _fail("opts-invalid")
        values = row.get("value", [])
        if (type(values) is not list or len(values) > 64
                or any(not _uint(value) for value in values)):
            _fail("opts-invalid")
        parsed_opts.append(values)
    if len(parsed_opts[1]) != 1:
        _fail("opts-invalid")
    team_index = parsed_opts[1][0]
    try:
        team_count = engine.team_count(mode, stage_id)
    except (TypeError, ValueError) as error:
        raise BattleSessionError("core-challenge-battle-team-count-invalid") from error
    if (not _uint(team_count, minimum=1)
            or team_index >= team_count):
        _fail("team-index-invalid")

    identity = scope.get_stage_identity(mode, stage_id)
    if (identity is None or identity[2] != battle_type
            or identity[3] != activity_id):
        _fail("stage-activity-mismatch")
    return common, mode, activity_id, stage_id, team_index, identity


def _validate_observation(plan, observed):
    runtime = getattr(plan, "_sqlite_runtime", None)
    store = getattr(runtime, "store", None)
    if (type(observed) is not dict or type(observed.get("values")) is not dict
            or type(observed.get("own")) is not dict
            or type(observed.get("state")) is not dict
            or type(observed.get("save_id")) is not str
            or store is None or observed["save_id"] != getattr(store, "save_id", None)):
        _fail("observation-invalid")
    return observed


def _active_window(observed, mode, activity_id, now):
    values = observed.get("values") if type(observed) is dict else None
    if type(values) is not dict:
        _fail("activity-provider-invalid")
    try:
        return engine.active_window(
            mode, activity_id, values.get(scope.ACTIVITY_COMMAND), now,
        )
    except (TypeError, ValueError) as error:
        raise BattleSessionError("core-challenge-battle-activity-invalid") from error


def _player(observed, common, player_id, *, channel, server):
    from . import h08_battle_player as original
    from .h09_polyhedron_battle import _mimir

    if not _uint(player_id, _UINT64_MAX, minimum=1):
        _fail("player-identity-invalid")
    hero_ids = original._request_heroes(common, player_id)
    _mimir(common, observed["values"])
    player = original.build_player(
        observed["values"], common, player_id, channel=channel, server=server,
    )
    if not hero_ids or len(hero_ids) != len(set(hero_ids)):
        _fail("team-invalid")
    user = original._provider(observed["values"], 12009, "user")
    if not _uint(user.get("user_level"), minimum=1, maximum=100):
        _fail("user-level-invalid")
    return player, tuple(hero_ids)


def _result_body(session, selected, report):
    if report is None:
        _fail("result-not-ready")
    if (type(report) is not ModeReport
            or report.battle_id != session.battle_id
            or report.player_id != session.player_id):
        _fail("report-invalid")
    if report.outcome == OUTCOME_WIN:
        outcome = "clear"
    elif report.outcome == OUTCOME_LOSS:
        outcome = "fail"
    else:
        _fail("report-outcome-invalid")
    if (report.characters is not None
            and tuple(row[0] for row in report.characters) != tuple(selected["hero_ids"])):
        _fail("report-heroes-invalid")
    elapsed_ms = report.elapsed_ms
    return {
        "mode": selected["mode"],
        "activity_id": selected["activity_id"],
        "stage_id": selected["stage_id"],
        "team_index": selected["team_index"],
        "battle_id": selected["battle_id"],
        "outcome": outcome,
        "elapsed_ms": elapsed_ms,
        "hero_ids": list(selected["hero_ids"]),
        "active_affixes": list(selected["active_affixes"]),
    }


def _receipt_store(plan, save_id, battle_id):
    from .h09_sqlite_store import canonical

    runtime = getattr(plan, "_sqlite_runtime", None)
    store = getattr(runtime, "store", None)
    if store is None or not callable(getattr(store, "receipt", None)):
        _fail("receipt-store-unavailable")
    try:
        key = canonical(mode_projector.battle_key(save_id, battle_id)).decode("ascii")
    except (TypeError, ValueError) as error:
        raise BattleSessionError("core-challenge-battle-receipt-key-invalid") from error
    return store, key


def _check_unused_result_receipt(plan, save_id, battle_id):
    store, key = _receipt_store(plan, save_id, battle_id)
    if store.receipt(key) is not None:
        _fail("battle-id-already-used")


def _check_selection(session, connection, player_id, observed, plan):
    selected = getattr(session, "selection_snapshot", None)
    if type(selected) is not dict or set(selected) != _SELECTION_FIELDS:
        _fail("selection-invalid")
    mode, activity_id, stage_id, team_index = (
        selected.get("mode"), selected.get("activity_id"), selected.get("stage_id"),
        selected.get("team_index"),
    )
    battle_id = selected.get("battle_id")
    hero_ids = selected.get("hero_ids")
    save_id = selected.get("save_id")
    identity = scope.get_stage_identity(mode, stage_id) if (
        type(mode) is int and type(stage_id) is int
    ) else None
    try:
        team_count = engine.team_count(mode, stage_id) if identity is not None else None
    except (TypeError, ValueError) as error:
        raise BattleSessionError("core-challenge-battle-team-count-invalid") from error
    if (selected.get("owner") is not connection
            or type(selected.get("player_id")) is not int
            or selected["player_id"] != player_id
            or type(save_id) is not str or save_id != observed["save_id"]
            or type(battle_id) is not int or not 1 <= battle_id < 1 << 52
            or type(activity_id) is not int or type(stage_id) is not int
            or identity is None or identity[0] != mode or identity[1] != stage_id
            or identity[2] != scope.MODE_BATTLE_TYPES.get(mode)
            or identity[3] != activity_id
            or identity[4] != selected.get("parent_activity_id")
            or not _uint(team_index)
            or not _uint(team_count, minimum=1)
            or team_index >= team_count
            or type(hero_ids) is not list or not hero_ids
            or any(not _uint(hero_id, minimum=1) for hero_id in hero_ids)
            or len(hero_ids) != len(set(hero_ids))
            or session.owner is not connection or session.player_id != player_id
            or session.mode != MODE or session.battle_id != battle_id
            or session.stage_id != stage_id or session.wire_dest != stage_id
            or session.battle_times != 1 or type(session.hero_ids) is not tuple
            or list(session.hero_ids) != hero_ids
            or session.settled is not (selected["settled"] is not None)):
        _fail("lease-invalid")

    window = selected.get("window")
    if type(window) is not dict or set(window) != _WINDOW_FIELDS:
        _fail("window-invalid")
    try:
        scope._validate_window(window)
    except (TypeError, ValueError) as error:
        raise BattleSessionError("core-challenge-battle-window-invalid") from error
    if (window.get("mode") != mode
            or window.get("child_activity_id") != activity_id
            or window.get("parent_activity_id") != identity[4]):
        _fail("window-identity-invalid")

    report = session.report
    if report is not None and (
            type(report) is not ModeReport
            or report.battle_id != battle_id or report.player_id != player_id
            or report.outcome not in (OUTCOME_WIN, OUTCOME_LOSS)
            or not 1 <= report.elapsed_ms <= 600_000):
        _fail("report-invalid")

    if session.settled:
        settled = selected.get("settled")
        if (type(settled) is not dict or set(settled) != {"body", "result_row"}
                or not _same(settled.get("body"), _result_body(session, selected, report))
                or type(session.response) is not tuple or not session.response
                or not _same(session.response[-1], settled.get("result_row"))):
            _fail("cached-result-stale")
        row = settled["result_row"]
        if (type(row) not in (tuple, list) or len(row) != 3
                or row[0] != 54033 or row[1] != "p54_pb.sc_54033"):
            _fail("cached-result-stale")
        store, key = _receipt_store(plan, save_id, battle_id)
        receipt = store.receipt(key)
        if (type(receipt) is not dict
                or receipt.get("family") != "core_challenge_battle_result"
                or receipt.get("result") != {"items": []}):
            _fail("cached-result-receipt-missing")
    elif selected.get("settled") is not None:
        _fail("cached-result-stale")
    return selected


def _battle_result(session, body, now):
    if not _uint(now, minimum=1):
        _fail("result-time-invalid")
    result = OUTCOME_WIN if body["outcome"] == "clear" else OUTCOME_LOSS
    return {
        "battle_id": session.battle_id,
        "result": result,
        "dest": session.stage_id,
        "timestamp": now,
        "clear_times": int(body["outcome"] == "clear"),
        "target_times": 1,
        "use_seconds": body["elapsed_ms"] // 1000,
        "star_list": [],
        "all_drop_list": [{
            "battle_times": 1,
            "gain_list": [],
            "extra_list": [],
        }],
        "hero_id_list": list(session.hero_ids),
    }


def _business_rejection(error):
    from .h08_battle_player import BattlePlayerError

    return (isinstance(error, (BattleSessionError, BattlePlayerError))
            or type(error) is ValueError and str(error).startswith((
                "core-challenge-", "core-timed-grants-",
            )))


def enter(connection, frame, request, sessions):
    from .h08_seizure_battle import _batch, _failure
    from . import h09_core_challenge_adapter as adapter

    session = None
    try:
        plan = connection._plan
        common, mode, activity_id, stage_id, team_index, identity = _request_common(request)
        if not adapter.available(plan):
            _fail("sqlite-required")
        settings, now = plan._settings_store.snapshot(), plan._now()
        observed = _validate_observation(
            plan, adapter.observe(plan, settings, now, player=True),
        )
        window = _active_window(observed, mode, activity_id, now)
        engine.verify_legacy(observed["values"], window)
        active_affixes = sorted(common['opts'][0].get('value', []))
        engine.verify_battle_affixes(observed['state'], window, active_affixes)
        config = connection._base._broker._config
        player, hero_ids = _player(
            observed, common, config.user_id,
            channel=config.channel_id, server=config.server_id,
        )
        engine.verify_team(
            observed["state"], window, stage_id, team_index, list(hero_ids),
        )
        session = sessions.issue(
            connection, config.user_id, stage_id=stage_id, mode=MODE,
            selection_snapshot={}, wire_dest=stage_id,
        )
        session.hero_ids = hero_ids
        session.battle_times = 1
        _check_unused_result_receipt(plan, observed["save_id"], session.battle_id)
        session.selection_snapshot = {
            "owner": connection,
            "player_id": config.user_id,
            "save_id": observed["save_id"],
            "mode": mode,
            "activity_id": activity_id,
            "parent_activity_id": identity[4],
            "stage_id": stage_id,
            "team_index": team_index,
            "battle_id": session.battle_id,
            "hero_ids": list(hero_ids),
            "active_affixes": active_affixes,
            "window": deepcopy(window),
            "settled": None,
        }
        rows = [
            (54031, "p54_pb.sc_54031", {"result": 0}),
            (54003, "p54_pb.sc_54003", player),
            (54007, "p54_pb.sc_54007", {"battle_start": {
                "result": 0,
                "battle_id": session.battle_id,
                "battle_server_ip": "127.0.0.1",
                "battle_server_port": str(plan._battle_udp_port),
            }}),
        ]
        return _batch(connection, frame, rows)
    except Exception as error:
        if session is not None:
            sessions.cancel(session)
        if _business_rejection(error):
            return _failure(connection, frame)
        raise


def settle(connection, frame, session, sessions):
    from .h08_seizure_battle import _batch, _failure
    from . import h09_core_challenge_adapter as adapter

    try:
        plan = connection._plan
        if not adapter.available(plan):
            _fail("sqlite-required")
        settings, now = plan._settings_store.snapshot(), plan._now()
        observed = _validate_observation(plan, adapter.observe(plan, settings, now))
        config = connection._base._broker._config
        selected = _check_selection(
            session, connection, config.user_id, observed, plan,
        )
        if session.settled:
            return _batch(connection, frame, [deepcopy(session.response[-1])])
        if session.report is None:
            _fail("result-not-ready")

        current_window = _active_window(
            observed, selected["mode"], selected["activity_id"], now,
        )
        entry_window = selected["window"]
        if (current_window["absolute_start"] != entry_window["absolute_start"]
                or current_window["mode"] != entry_window["mode"]
                or current_window["child_activity_id"] != entry_window["child_activity_id"]
                or current_window["parent_activity_id"] != entry_window["parent_activity_id"]):
            _fail("activity-window-changed")

        body = _result_body(session, selected, session.report)
        _check_unused_result_receipt(plan, observed["save_id"], session.battle_id)
        tx, effects, notes = adapter.preview(
            plan, settings, now, "settle", body, observation=observed,
        )
        request = tx.get("request") if type(tx) is dict else None
        if (type(tx) is not dict or tx.get("kind") != mode_projector.KIND
                or tx.get("target_id") != mode_projector.PROVIDER_COMMAND
                or tx.get("timestamp") != now
                or type(request) is not dict or request.get("action") != "settle"
                or not _same(request.get("body"), body)
                or type(effects) is not dict
                or not _same(effects.get("window"), current_window)
                or type(notes) is not list
                or effects.get("awards") != [] or effects.get("items") != []):
            _fail("result-preview-invalid")
        mode_projector.validate_intent(tx)
        result = _battle_result(session, body, now)
        result_row = (54033, "p54_pb.sc_54033", {"result": 0, "battle_result": result})
        rows = [*notes, result_row]
        from .h07_role_transactions import proficiency_transaction
        proficiency = proficiency_transaction(tx)
        transactions = [tx] + ([proficiency] if proficiency else [])
        if proficiency is not None:
            from .h08_seizure_battle import _account_state, _hero_progress_notifications
            before_values, _balances, _sources = _account_state(
                plan, settings, now, provider_commands={14503},
            )
            candidate = deepcopy(settings)
            candidate["role_transactions"].extend(transactions)
            after_values, _balances, _sources = _account_state(
                plan, candidate, now, provider_commands={14503},
            )
            rows[-1:-1] = _hero_progress_notifications(before_values, after_values)
        frames = _batch(
            connection, frame, rows,
            transaction=transactions if len(transactions) > 1 else tx,
            revision=settings["revision"],
        )
        selected["settled"] = {
            "body": deepcopy(body), "result_row": deepcopy(result_row),
        }
        sessions.mark_settled(session, tuple(deepcopy(rows)))
        return frames
    except Exception as error:
        if _business_rejection(error):
            return _failure(connection, frame)
        raise


__all__ = ("MODE", "STAGES", "enter", "reserved", "settle")
