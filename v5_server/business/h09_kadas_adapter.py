"""Kadas protocol adapter; frames are committed by the shared role CAS."""
from copy import deepcopy

from v5_server.business import h09_kadas_projector as mode
from v5_server.business import h09_kadas_race as race
from v5_server.business import h09_kadas_task_rules as task_rules

_FIELDS = {
    84332: ({"activity_id", "stage_id", "result", "round", "score", "kill_num"}, set(),
            {"round", "score", "kill_num"}),
    84334: ({"activity_id", "tank_id", "weapon_list"}, {"weapon_list"}, set()),
}


def available(plan):
    from v5_server.business.h07_account_snapshot import (
        FRESH_POLICY_V10, MODERN_FRESH_POLICIES, configured_fresh_policy,
    )
    runtime = getattr(plan, "_sqlite_runtime", None)
    if runtime is None:
        return False
    return (configured_fresh_policy(plan._seed) in (FRESH_POLICY_V10, *MODERN_FRESH_POLICIES)
            or any(row["command"] == mode.PROVIDER_COMMAND for row in plan._seed["records"])
            or mode.REPLAY_KEY in runtime.role_state.get("gear_projectors", {}))


def context(plan):
    runtime = getattr(plan, "_sqlite_runtime", None)
    if runtime is None:
        raise ValueError("kadas-sql-required")
    task = runtime.task_state.get("projector")
    rows = getattr(task, "tasks", {})
    return mode.context_for_rows(runtime.store.save_id, rows)


def current(plan, values):
    context(plan)
    found = plan._sqlite_runtime.role_state.get("gear_projectors", {}).get(mode.REPLAY_KEY)
    if found is None:
        return mode.Projector(values)
    if type(found) is not mode.Projector:
        raise ValueError("kadas-projector-invalid")
    return deepcopy(found)


def _wire_provider(provider, state):
    result = deepcopy(provider) if type(provider) is dict else race.render(state)
    result.setdefault("activity_id", race.ACTIVITY)
    if type(result.get("tank_id")) is not int:
        result["tank_id"] = state["tank_id"]
    challenge = result.get("challenge_stage_info")
    if type(challenge) is not dict:
        challenge = {}
    else:
        challenge = deepcopy(challenge)
    challenge.setdefault("round", state["round"])
    challenge.setdefault("max_score", state["max_score"])
    result["challenge_stage_info"] = challenge
    # Repeated arrays intentionally remain omitted on inherited raw providers.
    return result


def activity_overlay(provider, now, *, fresh=False):
    if type(provider) is not dict or type(provider.get("activity_list")) is not list:
        raise ValueError("kadas-activity-provider-invalid")
    rows = provider["activity_list"]
    result = dict(provider, activity_list=list(rows))
    if fresh:
        known = {row["activity_id"] for row in rows}
        # The fixed PC seed opens both the activity and its permanent task tab.
        for ident, template, children in ((race.ACTIVITY, 436, [4343701, 4300401]),
                                          (4343701, 437, [])):
            if ident not in known:
                entry = dict(activity_id=ident, template=template, theme=43,
                             state=1, start_time=0, stop_time=0)
                if children:
                    entry["sub_activity_id_list"] = children
                result["activity_list"].append(entry)
    if task_rules.limited_context(result, now):
        return result
    for index, row in enumerate(result["activity_list"]):
        if type(row) is dict and row.get("activity_id") in race.LIMITED_ACTIVITIES and row["state"]:
            result["activity_list"][index] = dict(row, state=0)
    return result


def initialization_notifications(plan, settings, now):
    if not available(plan):
        return None
    from v5_server.business.h07_gear_rpc import _seed_values
    values = dict(_seed_values(plan))
    values[-91] = context(plan)
    projected = current(plan, values)
    state = projected.current(values, now)
    provider = _wire_provider(projected._provider, state)
    return [(mode.PROVIDER_COMMAND, "p84_pb.sc_84331", provider)]


def observe(plan, settings, now):
    from v5_server.business.h07_gear_rpc import _seed_values
    values = dict(_seed_values(plan))
    values[-91] = context(plan)
    _, _, initial, sources = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False,
    )
    private = {mode.REPLAY_KEY: None}
    own, balances, before_sources, _ = plan._role_projection(
        now, settings, initial, sources, provider_overlays={},
        provider_commands={mode.PROVIDER_COMMAND}, private_projectors=private,
    )
    dto = private[mode.REPLAY_KEY]
    if type(dto) is not dict or set(dto) != {"effects", "changed", "state"}:
        raise ValueError("kadas-private-response-invalid")
    projected = current(plan, values)
    projected._state = deepcopy(dto["state"])
    if projected._state is not None:
        projected._provider = race.render(projected._state)
    state = projected.current(values, now)
    return {"settings": settings, "now": now, "projector": projected,
            "state": state, "values": values, "own": own,
            "balances": balances, "sources": before_sources,
            "initial": initial, "initial_sources": sources}


def _intent_body(action, request):
    if action == "settle":
        return {
            "activity_id": request["activity_id"],
            "stage_id": request["stage_id"],
            "result": request["result"],
            "round": request.get("round", 0),
            "score": request.get("score", 0),
            "kill_num": request.get("kill_num", 0),
        }
    return {"activity_id": request["activity_id"], "tank_id": request["tank_id"],
            "weapon_list": request.get("weapon_list", [])}


def preview(plan, settings, now, action, request, *, observation=None):
    from v5_server.business.h07_gear_rpc import _seed_values
    from v5_server.business.h07_task_rewards import task_progress_notifications
    observed = observe(plan, settings, now) if observation is None else observation
    if type(observed) is not dict or observed.get("settings") is not settings or observed.get("now") != now:
        raise ValueError("kadas-observation-invalid")
    tx = mode.make_intent(observed["projector"], action, _intent_body(action, request), now, observed["values"])
    candidate = deepcopy(settings)
    candidate["role_transactions"].append(tx)
    private = {mode.REPLAY_KEY: None}
    own, balances, sources, _ = plan._role_projection(
        now, candidate, observed["initial"], observed["initial_sources"],
        private_projectors=private, provider_commands=set(),
    )
    dto = private[mode.REPLAY_KEY]
    if (type(dto) is not dict or set(dto) != {"effects", "changed", "state"}
            or type(dto["effects"]) is not dict or type(dto["changed"]) is not bool
            or own != observed["own"] or balances != observed["balances"]
            or sources != observed["sources"]):
        raise ValueError("kadas-private-response-invalid")
    notes = []
    progress = task_progress_notifications(_seed_values(plan), settings, candidate,
        now, checkpoint=plan._sqlite_runtime.task_checkpoint)
    if progress is not None:
        notes.append(progress)
    if dto["effects"].get("provider_notification"):
        provider = dto["effects"].get("provider")
        if type(provider) is not dict:
            raise ValueError("kadas-provider-invalid")
        notes.append((mode.PROVIDER_COMMAND, "p84_pb.sc_84331", deepcopy(provider)))
    response_position = len(notes) - 1 if dto["effects"].get("provider_notification") else len(notes)
    return tx, dto, notes, response_position


def handle_rpc(connection, frame):
    spec = _FIELDS.get(frame.command)
    if spec is None:
        return None
    fields, repeated, optional = spec
    request = connection._decode_owned_rpc(frame, f"p84_pb.cs_{frame.command}",
        "kadas-payload-invalid", fields, repeated_fields=repeated, optional_fields=optional)

    def reply(result, *, tx=None, revision=None, notes=(), response_position=None):
        return connection._encode_owned_rpc_reply(frame, frame.command + 1,
            f"p84_pb.sc_{frame.command + 1}",
            "kadas-updated" if result == 0 else "kadas-rejected",
            setting=("role_transaction", (tx, revision)) if tx is not None else None,
            notifications=list(notes), response_values={"result": result},
            response_position=response_position)

    plan = connection._plan
    if not available(plan) or not getattr(plan, "_role_transactions_enabled", False):
        return reply(2)
    action = mode.WIRE_RPC_COMMANDS[frame.command]
    try:
        settings = plan._settings_store.snapshot()
        tx, dto, notes, response_position = preview(plan, settings, plan._now(), action, request)
        return reply(0, tx=tx if dto["changed"] else None,
                     revision=settings["revision"], notes=notes,
                     response_position=response_position)
    except (race.KadasError, ValueError):
        return reply(2)
