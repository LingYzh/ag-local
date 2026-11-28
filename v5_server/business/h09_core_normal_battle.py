"""Native type-67 ordinary Core battles over the owner-bound BattleSession lease."""
from copy import deepcopy

from . import h09_core_normal as engine
from . import h09_core_normal_adapter as adapter
from . import h09_core_normal_receipts as receipts
from . import h09_core_verification_data as catalog
from .h08_battle_session import BattleSessionError
from ..network.battle_report import ModeReport


MODE = "core_normal"
BATTLE_TYPE = 67
_UINT32_MAX = 0xFFFFFFFF
_PENDING_FIELDS = frozenset({"battle_id", "info_id", "period_start", "hero_ids"})
_LIVE_SELECTION_FIELDS = frozenset({
    "owner", "player_id", "save_id", "period_start", "info_id", "hero_ids", "pending",
})


def reserved(common):
    """Route by battle type so ordinary Info IDs cannot shadow other modes."""
    return (type(common) is dict and type(common.get("type")) is int
            and common["type"] == BATTLE_TYPE)


def _fail(code):
    raise BattleSessionError("core-normal-battle-" + code)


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
    for field, expected in {
        "type": BATTLE_TYPE,
        "battle_times": 1,
        "index": 0,
        "battle_vs": 305,
    }.items():
        value = common.get(field, 0 if field == "index" else None)
        if type(value) is not int or value != expected:
            _fail("common-invalid")
    # The ordinary frozen APC route uses the Info destination. Activity IDs
    # identify CL instances, so treat the common activity field as metadata.
    if not _uint(common.get("activity_id")):
        _fail("common-invalid")
    opts = common.get("opts", [])
    if type(opts) is not list or opts:
        _fail("opts-invalid")
    return common


def _player(observed, common, player_id, *, channel, server):
    from . import h08_battle_player as original
    from .h09_polyhedron_battle import _mimir

    info_id = common.get("dest")
    if type(info_id) is not int or info_id not in catalog.NORMAL_INFO_IDS:
        _fail("info-invalid")
    info = catalog.get_normal_info(info_id)
    if (type(info) is not dict or info.get("id") != info_id
            or type(info.get("stage_id")) is not int
            or not _uint(info["stage_id"], minimum=1)):
        _fail("catalog-info-invalid")
    hero_ids = original._request_heroes(common, player_id)
    # Validate actual Mimir/chip selections, then use the existing owned hero,
    # equipment and servant builder for the native p54 player payload.
    _mimir(common, observed["values"])
    player = original.build_player(
        observed["values"], common, player_id,
        channel=channel, server=server,
    )
    user = original._provider(observed["values"], 12009, "user")
    user_level = user.get("user_level")
    if type(user_level) is not int or not 1 <= user_level <= 100:
        _fail("user-level-invalid")
    return player, info_id, info["stage_id"], user_level, tuple(hero_ids)


def _live_pending_matches(session, connection, state):
    selected = getattr(session, "selection_snapshot", None)
    pending = state.get("pending") if type(state) is dict else None
    identity = selected.get("pending") if type(selected) is dict else None
    info = (catalog.get_normal_info(identity["info_id"])
            if type(identity) is dict and type(identity.get("info_id")) is int else None)
    return (
        type(selected) is dict
        and set(selected) == _LIVE_SELECTION_FIELDS
        and type(identity) is dict and set(identity) == _PENDING_FIELDS
        and type(pending) is dict
        and selected.get("owner") is connection
        and selected.get("player_id") == session.player_id
        and selected.get("save_id") == state.get("save_id")
        and selected.get("period_start") == state.get("period_start")
        and selected.get("info_id") == identity.get("info_id")
        and selected.get("hero_ids") == identity.get("hero_ids")
        and _same(pending, identity)
        and type(info) is dict and info.get("stage_id") == session.stage_id
        and session.wire_dest == identity.get("info_id")
        and type(session.battle_times) is int and session.battle_times == 1
        and session.hero_ids == tuple(identity.get("hero_ids", ()))
        and session.mode == MODE and session.owner is connection
        and session.battle_id == identity.get("battle_id")
    )


def _clear_stale_core_lease(sessions, connection, state):
    session = sessions.current()
    if session is None or session.mode != MODE or session.settled:
        return
    if (session.owner is connection
            and not _live_pending_matches(session, connection, state)):
        # A reset, rollover or save-state replacement already removed this
        # lease's pending record. Discard only that stale Core session.
        sessions.invalidate(session)


def _invalidate_if_pending_was_revoked(sessions, connection, state):
    session = sessions.current()
    if (session is not None and session.mode == MODE
            and session.owner is connection and not session.settled
            and not _live_pending_matches(session, connection, state)):
        sessions.invalidate(session)
        return True
    return False


def _receipt_key(plan, save_id, phase, battle_id):
    from .h09_sqlite_store import canonical

    store = getattr(getattr(plan, "_sqlite_runtime", None), "store", None)
    if store is None or not callable(getattr(store, "receipt", None)):
        _fail("receipt-store-unavailable")
    return store, canonical(receipts.battle_key(save_id, phase, battle_id)).decode("ascii")


def _check_unused_battle_id(plan, save_id, battle_id, *, phases=("begin", "result")):
    for phase in phases:
        store, key = _receipt_key(plan, save_id, phase, battle_id)
        if store.receipt(key) is not None:
            _fail("battle-id-already-used")


def _validate_lease(session, connection, player_id, state, save_id):
    try:
        current = engine.validate_state(state)
    except (TypeError, ValueError):
        _fail("state-invalid")
    selected = getattr(session, "selection_snapshot", None)
    if (type(selected) is not dict
            or set(selected) != _LIVE_SELECTION_FIELDS
            or selected.get("owner") is not connection
            or type(selected.get("player_id")) is not int
            or selected["player_id"] != player_id
            or type(selected.get("save_id")) is not str
            or selected["save_id"] != current["save_id"]
            or selected["save_id"] != save_id
            or type(selected.get("period_start")) is not int
            or selected["period_start"] != current["period_start"]
            or type(selected.get("info_id")) is not int
            or type(selected.get("hero_ids")) is not list):
        _fail("selection-invalid")

    identity = selected.get("pending")
    if (type(identity) is not dict or set(identity) != _PENDING_FIELDS
            or type(identity.get("battle_id")) is not int
            or identity["battle_id"] != session.battle_id
            or type(identity.get("info_id")) is not int
            or identity["info_id"] != selected["info_id"]
            or type(identity.get("period_start")) is not int
            or identity["period_start"] != selected["period_start"]
            or type(identity.get("hero_ids")) is not list
            or identity["hero_ids"] != selected["hero_ids"]):
        _fail("identity-invalid")
    info = catalog.get_normal_info(identity["info_id"])
    if (type(info) is not dict or info.get("stage_id") != session.stage_id
            or session.wire_dest != identity["info_id"]
            or session.mode != MODE
            or session.owner is not connection
            or session.player_id != player_id
            or type(session.battle_times) is not int or session.battle_times != 1
            or type(session.hero_ids) is not tuple
            or list(session.hero_ids) != identity["hero_ids"]):
        _fail("session-identity-invalid")

    if session.settled:
        resolution = current["last_resolution"]
        cached = session.response[-1] if type(session.response) is tuple and session.response else None
        cached_values = cached[2] if type(cached) in (tuple, list) and len(cached) == 3 else None
        cached_result = cached_values.get("battle_result") if type(cached_values) is dict else None
        if (current["pending"] is not None
                or type(resolution) is not dict
                or any(resolution.get(field) != identity[field] for field in _PENDING_FIELDS)
                or type(session.report) is not ModeReport
                or resolution.get("outcome") != session.report.outcome
                or resolution.get("elapsed_ms") != session.report.elapsed_ms
                or type(cached) not in (tuple, list) or len(cached) != 3
                or cached[0] != 54033 or cached[1] != "p54_pb.sc_54033"
                or type(cached_result) is not dict
                or cached_values.get("result") != 0
                or cached_result.get("battle_id") != identity["battle_id"]
                or cached_result.get("dest") != identity["info_id"]
                or cached_result.get("result") != session.report.outcome
                or cached_result.get("hero_id_list") != identity["hero_ids"]):
            _fail("cached-result-stale")
    elif (set(selected) != _LIVE_SELECTION_FIELDS
          or not _same(current["pending"], identity)):
        _fail("pending-lease-stale")
    return identity


def _report_body(report, session, identity):
    if (type(report) is not ModeReport
            or report.battle_id != session.battle_id
            or report.player_id != session.player_id
            or report.outcome not in (engine.OUTCOME_WIN, engine.OUTCOME_LOSS)):
        _fail("report-invalid")
    return {
        "battle_id": identity["battle_id"],
        "outcome": report.outcome,
        "elapsed_ms": report.elapsed_ms,
    }


def _battle_result(session, report, now):
    if not _uint(now, minimum=1):
        _fail("result-time-invalid")
    return {
        "battle_id": session.battle_id,
        "result": report.outcome,
        "dest": session.wire_dest,
        "timestamp": now,
        "clear_times": int(report.outcome == engine.OUTCOME_WIN),
        "target_times": 1,
        "use_seconds": report.elapsed_ms // 1000,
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
                "core-normal-", "core-timed-grants-",
            )))


def enter(connection, frame, request, sessions):
    from .h08_seizure_battle import _batch, _failure

    session = None
    try:
        plan = connection._plan
        common = _request_common(request)
        if not adapter.available(plan):
            _fail("sql-required")
        settings, now = plan._settings_store.snapshot(), plan._now()
        observed = adapter.observe(plan, settings, now, player=True)
        config = connection._base._broker._config
        player, info_id, stage_id, _user_level, hero_ids = _player(
            observed, common, config.user_id,
            channel=config.channel_id, server=config.server_id,
        )
        _clear_stale_core_lease(sessions, connection, observed["state"])
        session = sessions.issue(
            connection, config.user_id, stage_id=stage_id, mode=MODE,
            selection_snapshot={}, wire_dest=info_id,
        )
        session.hero_ids = hero_ids
        session.battle_times = 1
        _check_unused_battle_id(plan, observed["state"]["save_id"], session.battle_id)

        body = {
            "battle_id": session.battle_id,
            "info_id": info_id,
            "hero_ids": list(hero_ids),
        }
        after, expected_effect = engine.apply(
            observed["state"], "begin", body, adapter.engine_context(observed, now),
        )
        tx, effects, notes = adapter.preview(
            plan, settings, now, "begin", body, observation=observed,
        )
        if (type(tx) is not dict or type(effects) is not dict
                or effects.get("engine_effect") != expected_effect
                or type(after.get("pending")) is not dict
                or after["pending"]["battle_id"] != session.battle_id
                or after["pending"]["info_id"] != info_id
                or after["pending"]["hero_ids"] != list(hero_ids)):
            _fail("begin-preview-invalid")
        session.selection_snapshot = {
            "owner": connection,
            "player_id": config.user_id,
            "save_id": after["save_id"],
            "period_start": after["period_start"],
            "info_id": info_id,
            "hero_ids": list(hero_ids),
            "pending": deepcopy(after["pending"]),
        }
        rows = [
            *notes,
            (54031, "p54_pb.sc_54031", {"result": 0}),
            (54003, "p54_pb.sc_54003", player),
            (54007, "p54_pb.sc_54007", {"battle_start": {
                "result": 0,
                "battle_id": session.battle_id,
                "battle_server_ip": "127.0.0.1",
                "battle_server_port": str(plan._battle_udp_port),
            }}),
        ]
        return _batch(
            connection, frame, rows, transaction=tx, revision=settings["revision"],
        )
    except Exception as error:
        if session is not None:
            sessions.cancel(session)
        if _business_rejection(error):
            return _failure(connection, frame)
        raise


def settle(connection, frame, session, sessions):
    from .h08_seizure_battle import _batch, _failure

    try:
        plan = connection._plan
        settings, now = plan._settings_store.snapshot(), plan._now()
        observed = adapter.observe(plan, settings, now)
        if _invalidate_if_pending_was_revoked(
                sessions, connection, observed["state"]):
            _fail("pending-lease-revoked")
        config = connection._base._broker._config
        identity = _validate_lease(
            session, connection, config.user_id, observed["state"],
            plan._sqlite_runtime.store.save_id,
        )
        if session.settled:
            return _batch(connection, frame, [deepcopy(session.response[-1])])
        if session.report is None:
            _fail("result-not-ready")
        body = _report_body(session.report, session, identity)
        _check_unused_battle_id(
            plan, observed["state"]["save_id"], session.battle_id, phases=("result",),
        )
        after, expected_effect = engine.apply(
            observed["state"], "result", body,
            adapter.engine_context(observed, now),
        )
        tx, effects, notes = adapter.preview(
            plan, settings, now, "result", body, observation=observed,
        )
        resolution = after["last_resolution"]
        if (type(tx) is not dict or type(effects) is not dict
                or effects.get("engine_effect") != expected_effect
                or after["pending"] is not None or type(resolution) is not dict
                or any(resolution.get(field) != identity[field] for field in _PENDING_FIELDS)
                or resolution.get("outcome") != body["outcome"]
                or resolution.get("elapsed_ms") != body["elapsed_ms"]):
            _fail("result-preview-invalid")
        result = _battle_result(session, session.report, now)
        from .h07_role_transactions import proficiency_transaction
        proficiency = proficiency_transaction(tx, hero_ids=list(identity['hero_ids']))
        transactions = [tx] + ([proficiency] if proficiency else [])
        rows = list(notes)
        if proficiency is not None:
            from .h08_seizure_battle import _account_state, _hero_progress_notifications
            before_values, _balances, _sources = _account_state(
                plan, settings, now, provider_commands={14503},
            )
            candidate = deepcopy(settings)
            candidate['role_transactions'].extend(transactions)
            after_values, _balances, _sources = _account_state(
                plan, candidate, now, provider_commands={14503},
            )
            rows.extend(_hero_progress_notifications(before_values, after_values))
        rows.append((54033, "p54_pb.sc_54033", {"result": 0, "battle_result": result}))
        frames = _batch(
            connection, frame, rows,
            transaction=transactions if len(transactions) > 1 else tx,
            revision=settings["revision"],
        )
        sessions.mark_settled(session, tuple(deepcopy(rows)))
        return frames
    except Exception as error:
        if _business_rejection(error):
            return _failure(connection, frame)
        raise


__all__ = ("BATTLE_TYPE", "MODE", "enter", "reserved", "settle")
