"""Ordinary Core through the existing Role owner and bounded transaction writer."""
from copy import deepcopy

from . import h09_core_normal as engine
from . import h09_core_normal_projector as mode


RPC_HANDLERS = (75006, 75010, 75012)
_RPC_SCHEMAS = {
    75006: (75007, "p75_pb.sc_75007"),
    75010: (75011, "p75_pb.sc_75011"),
    75012: (75013, "p75_pb.sc_75013"),
}


def available(plan):
    return getattr(plan, "_sqlite_runtime", None) is not None


def context(plan):
    runtime = getattr(plan, "_sqlite_runtime", None)
    store = getattr(runtime, "store", None)
    save_id = getattr(store, "save_id", None)
    if type(save_id) is not str:
        raise ValueError("core-normal-adapter-save-unavailable")
    return {"version": 1, "save_id": save_id}


def current(plan, values):
    if not available(plan):
        raise ValueError("core-normal-adapter-sql-required")
    found = plan._sqlite_runtime.role_state.get("gear_projectors", {}).get(mode.REPLAY_KEY)
    if found is None:
        return mode.Projector(values)
    if type(found) is not mode.Projector:
        raise ValueError("core-normal-adapter-projector-invalid")
    return deepcopy(found)


def _provider_commands(*, player):
    commands = {75009, 12009, 15009, 17009, 32009}
    if player:
        commands.update((13009, 14009, 46011, 50001, 73001))
    return commands


def _task_level(plan, values):
    role = plan._sqlite_runtime.role_checkpoint._entry[3]
    task = role.get("task_projector")
    if task is not None and type(task.user_level) is int and type(values.get(12009)) is dict:
        values[12009] = dict(values[12009], user_level=task.user_level)


def observe(plan, settings, now, *, player=False):
    """Build a read-only view of the current Role state for one request."""
    from .h07_gear_rpc import preview_values_with_balances

    if not available(plan) or type(settings) is not dict or type(now) is not int:
        raise ValueError("core-normal-adapter-observation-invalid")
    values = plan._role_replay_values(settings, now)
    values[-79] = context(plan)
    _, _, initial, initial_sources = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False,
    )
    overlays = {}
    commands = _provider_commands(player=player)
    own, balances, sources, _rewards = plan._role_projection(
        now, settings, initial, initial_sources,
        provider_overlays=overlays, provider_commands=commands,
    )
    values.update(overlays)
    values = preview_values_with_balances(values, balances, sources)
    values[14009] = own
    _task_level(plan, values)
    # Core projectors read this marker from replay values; keep it explicit
    # even when role projection returned provider overlays.
    values[-79] = context(plan)

    role = plan._sqlite_runtime.role_checkpoint._entry[3]
    found = role.get("gear_projectors", {}).get(mode.REPLAY_KEY)
    projected = deepcopy(found) if found is not None else current(plan, values)
    if type(projected) is not mode.Projector:
        raise ValueError("core-normal-adapter-projector-invalid")
    state = projected.current(values, now)
    return {
        "settings": settings,
        "now": now,
        "projector": projected,
        "state": state,
        "values": values,
        "own": own,
        "balances": balances,
        "sources": sources,
        "initial": initial,
        "initial_sources": initial_sources,
        "provider_commands": commands,
    }


def engine_context(observed, now):
    """Return the same owned roster and level facts consumed by the projector."""
    return mode._facts(observed["own"], observed["values"], now)


def _candidate_view(plan, observed, candidate, now):
    from .h07_gear_rpc import preview_values_with_balances

    overlays = {}
    own, balances, sources, _rewards = plan._role_projection(
        now, candidate, observed["initial"], observed["initial_sources"],
        provider_overlays=overlays,
        provider_commands=observed["provider_commands"],
    )
    values = dict(observed["values"])
    values.update(overlays)
    values = preview_values_with_balances(values, balances, sources)
    values[14009] = own
    _task_level(plan, values)
    values[-79] = context(plan)
    role = plan._sqlite_runtime.role_checkpoint._entry[3]
    projected = role.get("gear_projectors", {}).get(mode.REPLAY_KEY)
    if type(projected) is not mode.Projector:
        raise ValueError("core-normal-adapter-candidate-projector-invalid")
    state = projected.current(values, now)
    return values, own, balances, sources, projected, state


def _notifications(raw):
    if type(raw) is not list:
        raise ValueError("core-normal-adapter-notifications-invalid")
    result = []
    for note in raw:
        if (type(note) not in (tuple, list) or len(note) != 3
                or type(note[0]) is not int or type(note[1]) is not str
                or type(note[2]) is not dict):
            raise ValueError("core-normal-adapter-notification-invalid")
        result.append((note[0], note[1], deepcopy(note[2])))
    return result


def _achievement_rows(plan, values):
    from . import h08_achievement

    role = plan._sqlite_runtime.role_checkpoint._entry[3]
    command = h08_achievement.PROVIDER_COMMAND
    owner = role['gear_projectors'].get(command)
    provider = owner._provider if owner is not None else values.get(command)
    return deepcopy(h08_achievement.core_normal_rows(provider))


def preview(plan, settings, now, action, body, *, observation=None):
    """Create one Role transaction, then derive every view from its candidate."""
    from .h07_role_transactions import inventory_notification
    from .h07_task_rewards import task_progress_notifications
    from .h08_achievement import progress_notification

    observed = observe(plan, settings, now) if observation is None else observation
    if observed["settings"] is not settings or observed["now"] != now:
        raise ValueError("core-normal-adapter-observation-stale")
    tx = observed["projector"].make_intent(
        action, body, now, observed["own"], observed["values"],
        observed["balances"], observed["sources"],
    )
    if tx is None:
        return None, None, []

    before_achievements = _achievement_rows(plan, observed['values']) if action == 'result' else None
    candidate = deepcopy(settings)
    candidate["role_transactions"].append(tx)
    values, own, balances, sources, projected, state = _candidate_view(
        plan, observed, candidate, now,
    )
    effects = deepcopy(projected._effects)
    if (type(effects) is not dict
            or not {"engine_effect", "notifications", "items", "claim_rewards"}.issubset(effects)
            or type(effects["engine_effect"]) is not dict
            or effects["engine_effect"].get("changed") is not True
            or type(effects["items"]) is not list
            or type(effects["claim_rewards"]) is not list):
        raise ValueError("core-normal-adapter-effects-invalid")

    engine_effect = effects["engine_effect"]
    rendered = {}
    projected.render_into(rendered)
    provider = engine.render(state)
    if (rendered.get(75009) != provider
            or engine_effect.get("push_75009") != provider):
        raise ValueError("core-normal-adapter-candidate-provider-mismatch")

    notes = []
    changed = {
        ident for ident in set(observed["balances"]) | set(balances)
        if observed["balances"].get(ident, 0) != balances.get(ident, 0)
    }
    if changed:
        notes.append(inventory_notification(changed, balances, sources, observed["values"]))
    notes.extend(_notifications(effects["notifications"]))
    progress = task_progress_notifications(
        observed["values"], settings, candidate, now,
        checkpoint=plan._sqlite_runtime.task_checkpoint,
    )
    if progress is not None:
        notes.append(progress)
    if before_achievements is not None and engine_effect.get('c495_difficulty') is not None:
        after_achievements = _achievement_rows(plan, values)
        if after_achievements is None:
            raise ValueError('core-normal-adapter-achievement-provider-missing')
        progress = progress_notification({'achievement_list': before_achievements},
                                         {'achievement_list': after_achievements})
        if progress is not None:
            notes.append(progress)

    notes.append((75009, "p75_pb.sc_75009", deepcopy(provider)))
    if action == "result":
        identity = engine_effect.get("battle_identity")
        score = engine_effect.get("score")
        if (type(identity) is not dict or type(identity.get("info_id")) is not int
                or type(score) is not int or score < 0):
            raise ValueError("core-normal-adapter-score-effect-invalid")
        previous = next((row["score"] for row in observed["state"]["scores"]
                         if row["info_id"] == identity["info_id"]), None)
        if previous is None:
            raise ValueError("core-normal-adapter-score-state-invalid")
        if score > previous:
            notes.append((75015, "p75_pb.sc_75015", {
                "id": identity["info_id"], "score": score,
            }))
    return tx, effects, notes


def initialization_notifications(plan, settings, now):
    """Render the existing snapshot on login, without importing captured state."""
    if not available(plan):
        return None
    store = getattr(plan, "_settings_store", None)
    if store is None:
        return None
    now = plan._sqlite_runtime.projection_time(now)
    pending = getattr(settings.get("role_transactions"), "pending", ())
    has_core_candidate = any(
        type(tx) is dict and tx.get("kind") == mode.KIND for tx in pending
    )
    if has_core_candidate:
        observed = observe(plan, settings, now)
        projected, state = observed["projector"], observed["state"]
        values = observed["values"]
    else:
        values = plan._role_replay_values(settings, now)
        values[-79] = context(plan)
        projected = current(plan, values)
        state = None
    # Unknown or captured 75009 state is left untouched. Only a proven fresh
    # save may receive the read-only empty snapshot before the first mutation.
    if projected._state is None and (projected._provider is not None or not projected._fresh):
        return []
    if state is None:
        try:
            state = projected.current(values, now)
        except ValueError:
            if projected._state is None:
                return []
            raise
    return [(75009, "p75_pb.sc_75009", engine.render(state))]


def _failure(connection, frame):
    from .h08_seizure_battle import _batch

    response, message = _RPC_SCHEMAS[frame.command]
    values = {"result": 2}
    if frame.command == 75006:
        values["reward_list"] = []
    return _batch(connection, frame, [(response, message, values)])


def _business_rejection(error):
    return (type(error) is ValueError
            and str(error).startswith(("core-normal-", "core-timed-grants-")))


def _claim_items(effects):
    items = effects.get("claim_rewards") if type(effects) is dict else None
    if type(items) is not list or not items:
        raise ValueError("core-normal-adapter-claim-items-invalid")
    result = []
    for item in items:
        if (type(item) is not dict or set(item) != {"id", "num"}
                or type(item["id"]) is not int or item["id"] <= 0
                or type(item["num"]) is not int or item["num"] <= 0):
            raise ValueError("core-normal-adapter-claim-item-invalid")
        result.append(deepcopy(item))
    return result


def _invalidate_battle(connection):
    sessions = getattr(connection._plan, "_battle_sessions", None)
    if sessions is None:
        return
    session = sessions.current()
    if (session is not None and session.mode == "core_normal"
            and session.owner is connection):
        sessions.invalidate(session)


def handle_rpc(connection, frame):
    if frame.command not in RPC_HANDLERS:
        return None
    from .h08_seizure_battle import _batch

    connection._ensure_current_game_lease(frame.command)
    message = f"p75_pb.cs_{frame.command}"
    if frame.command == 75006:
        request = connection._decode_owned_rpc(
            frame, message, "core-normal-request-invalid", {"reward_list"},
            repeated_fields={"reward_list"},
        )
        action, body = "claim", {"reward_ids": request["reward_list"]}
    elif frame.command == 75010:
        request = connection._decode_owned_rpc(
            frame, message, "core-normal-request-invalid", {"type"},
        )
        action, body = "reset", {"type": request["type"]}
    else:
        request = connection._decode_owned_rpc(
            frame, message, "core-normal-request-invalid", {"affix_info"},
        )
        info = request["affix_info"]
        if (type(info) is not dict or set(info) - {"id", "affix_list"}
                or "id" not in info):
            return _failure(connection, frame)
        affix_list = info.get("affix_list", [])
        action, body = "select_affix", {
            "boss_type": info["id"], "affix_list": affix_list,
        }

    plan = connection._plan
    if not available(plan):
        return _failure(connection, frame)
    settings, now = plan._settings_store.snapshot(), plan._now()
    try:
        observed = observe(plan, settings, now)
        tx, effects, notes = preview(
            plan, settings, now, action, body, observation=observed,
        )
        if tx is None and action not in ("reset", "select_affix"):
            raise ValueError("core-normal-adapter-unexpected-noop")
        if frame.command == 75006:
            response_values = {
                "result": 0,
                "reward_list": _claim_items(effects),
            }
        else:
            response_values = {"result": 0}
    except Exception as error:
        if not _business_rejection(error):
            raise
        return _failure(connection, frame)

    response, reply_message = _RPC_SCHEMAS[frame.command]
    rows = [(response, reply_message, response_values), *notes]
    frames = _batch(
        connection, frame, rows, transaction=tx,
        revision=settings["revision"] if tx is not None else None,
    )
    if frame.command == 75010 and tx is not None:
        _invalidate_battle(connection)
    return frames


__all__ = (
    "RPC_HANDLERS", "available", "context", "current", "engine_context",
    "handle_rpc", "initialization_notifications", "observe", "preview",
)
