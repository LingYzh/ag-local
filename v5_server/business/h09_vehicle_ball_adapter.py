"""VehicleBall RPC, login overlay, and atomic role-ledger adapter."""
from copy import deepcopy

from v5_server.business import h09_vehicle_ball as engine
from v5_server.business import h09_vehicle_ball_projector as mode
from v5_server.business import h09_vehicle_ball_rules as rules
from v5_server.business import h09_vehicle_ball_task_rules as tasks

_FIELDS = {
    89702: ({"activity_id", "stage_id", "kv_list", "buffs", "is_pass"}, {"kv_list", "buffs"}),
    89704: ({"activity_id", "vehicle"}, set()),
    89706: ({"activity_id", "buff_id"}, set()),
    89708: ({"activity_id", "buff_id"}, set()),
}


def available(plan):
    return (getattr(plan, "_sqlite_runtime", None) is not None
            and getattr(plan, "_settings_store", None) is not None
            and getattr(plan, "_role_transactions_enabled", False))


def context(plan):
    runtime = getattr(plan, "_sqlite_runtime", None)
    if runtime is None:
        raise ValueError("vehicle-ball-sql-required")
    task = runtime.task_state.get("projector")
    rows = getattr(task, "tasks", {})
    return {"version": 1, "save_id": runtime.store.save_id,
            "legacy_task_progress": {ident: deepcopy(rows[ident])
                for ident in rules.TASK_IDS if ident in rows}}


def _values(plan):
    from v5_server.business.h07_gear_rpc import _seed_values
    values = dict(_seed_values(plan))
    values[-90] = context(plan)
    return values


def _current(plan, values):
    runtime = getattr(plan, "_sqlite_runtime", None)
    if runtime is None:
        raise ValueError("vehicle-ball-sql-required")
    found = runtime.role_state.get("gear_projectors", {}).get(mode.REPLAY_KEY)
    if found is None:
        return mode.Projector(values)
    if type(found) is not mode.Projector:
        raise ValueError("vehicle-ball-projector-invalid")
    return deepcopy(found)


def _apply_dto(projector, dto):
    if type(dto) is not dict or set(dto) != {"effects", "changed", "state"}:
        raise ValueError("vehicle-ball-private-response-invalid")
    projector._state = deepcopy(dto["state"])
    if projector._state is not None:
        projector._provider = engine.render(projector._state)
    projector._effects = deepcopy(dto["effects"])
    projector._changed = dto["changed"]
    projector.validate_current()
    return projector


def activity_overlay(provider, now):
    if type(provider) is not dict or type(provider.get("activity_list")) is not list:
        raise ValueError("vehicle-ball-activity-provider-invalid")
    rows = provider["activity_list"]
    positions = {}
    for index, row in enumerate(rows):
        ident = row.get("activity_id") if type(row) is dict else None
        if type(ident) is not int or ident <= 0 or ident in positions:
            raise ValueError("vehicle-ball-activity-row-invalid")
        positions[ident] = index
    if tasks.limited_active(provider, now):
        return provider
    updated = None
    for ident in rules.LIMITED_ACTIVITIES:
        position = positions.get(ident)
        if position is not None and rows[position].get("state") != 0:
            if updated is None:
                updated = list(rows)
            updated[position] = dict(rows[position], state=0)
    return provider if updated is None else dict(provider, activity_list=updated)


def initialization_notifications(plan, settings, now):
    if not available(plan):
        return None
    values = _values(plan)
    projector = _current(plan, values)
    # Validate and adopt legacy values for future requests, while preserving
    # the exact old wire shape on a cold login (the client seed may omit both
    # repeated arrays). Persisted transactions already have canonical state.
    adopted = projector.current(values, now)
    provider = (deepcopy(projector._provider) if projector._state is None
                and projector._provider is not None else
                {"using_vehicle": adopted["using_vehicle"]} if projector._state is None else
                engine.render(adopted))
    return [(mode.PROVIDER_COMMAND, "p89_pb.sc_89701", provider)]


def _observation(plan, settings, now):
    values = _values(plan)
    _, _, initial, sources = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False)
    overlays, private = {}, {mode.REPLAY_KEY: None}
    own, before, before_sources, _ = plan._role_projection(
        now, settings, initial, sources, provider_overlays=overlays,
        provider_commands={mode.PROVIDER_COMMAND, 11001, 28001}, private_projectors=private)
    dto = private[mode.REPLAY_KEY]
    projector = _apply_dto(mode.Projector(values), dto)
    state = projector.current(values, now)
    return {"settings": settings, "now": now, "values": values, "projector": projector,
            "state": state, "own": own, "before": before, "before_sources": before_sources,
            "initial": initial, "sources": sources}


def preview(plan, settings, now, action, body, *, observation=None):
    from v5_server.business.h07_gear_rpc import _seed_values
    from v5_server.business.h07_task_rewards import task_progress_notifications
    observed = _observation(plan, settings, now) if observation is None else observation
    if (type(observed) is not dict or observed.get("settings") is not settings
            or observed.get("now") != now):
        raise ValueError("vehicle-ball-observation-invalid")
    transaction = mode.make_intent(observed["projector"], action, body, now, observed["values"])
    candidate = deepcopy(settings)
    candidate["role_transactions"].append(transaction)
    private = {mode.REPLAY_KEY: None}
    own, balances, sources, _ = plan._role_projection(
        now, candidate, observed["initial"], observed["sources"],
        private_projectors=private, provider_commands=set())
    dto = private[mode.REPLAY_KEY]
    if (type(dto) is not dict or set(dto) != {"effects", "changed", "state"}
            or type(dto["effects"]) is not dict or type(dto["changed"]) is not bool):
        raise ValueError("vehicle-ball-private-response-invalid")
    notifications = []
    for row in dto["effects"].get("notifications", []):
        if (type(row) is not dict or set(row) != {"cmd", "schema", "body"}
                or row["cmd"] != mode.PROVIDER_COMMAND or row["schema"] != "p89_pb.sc_89701"
                or type(row["body"]) is not dict):
            raise ValueError("vehicle-ball-notification-invalid")
        notifications.append((row["cmd"], row["schema"], deepcopy(row["body"])))
    seed = _seed_values(plan)
    progress = task_progress_notifications(seed, settings, candidate, now,
        checkpoint=plan._sqlite_runtime.task_checkpoint)
    changed = {item for item in set(observed["before"]) | set(balances)
               if observed["before"].get(item, 0) != balances.get(item, 0)}
    if changed:
        from v5_server.business.h07_role_transactions import inventory_notification
        notifications.append(inventory_notification(changed, balances, sources, seed))
    if progress is not None:
        notifications.append(progress)
    return transaction, dto, notifications, observed["values"]


def handle_rpc(connection, frame):
    spec = _FIELDS.get(frame.command)
    if spec is None:
        return None
    request = connection._decode_owned_rpc(frame, f"p89_pb.cs_{frame.command}",
        "vehicle-ball-payload-invalid", spec[0], repeated_fields=spec[1])

    def reply(result, *, transaction=None, revision=None, notes=(), reward_list=None):
        response_command = frame.command + 1
        response_message = f"p89_pb.sc_{response_command}"
        if frame.command == 89706:
            response_values = {"result": result, "reward_list": [] if reward_list is None else reward_list}
        else:
            response_values = {"result": result}
        return connection._encode_owned_rpc_reply(frame, response_command, response_message,
            "vehicle-ball-updated" if result == 0 else "vehicle-ball-rejected",
            setting=("role_transaction", (transaction, revision)) if transaction is not None else None,
            notifications=list(notes), response_values=response_values)

    plan = connection._plan
    if not available(plan):
        return reply(2)
    action = mode.WIRE_RPC_COMMANDS[frame.command]
    try:
        settings = plan._settings_store.snapshot()
        now = plan._now()
        transaction, dto, notes, _values = preview(plan, settings, now, action, request)
        effect = dto["effects"]
        if action == engine.ACTION_CLAIM_BUFF:
            reward_list = deepcopy(effect["reward_list"])
        else:
            reward_list = None
        return reply(0, transaction=transaction, revision=settings["revision"],
                     notes=notes, reward_list=reward_list)
    except engine.VehicleBallError:
        return reply(2)
    except ValueError as error:
        if str(error).startswith("vehicle-ball-"):
            return reply(2)
        raise


__all__ = ["available", "context", "activity_overlay", "initialization_notifications",
    "preview", "handle_rpc"]
