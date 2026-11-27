"""Connection adapter for RogueCard's 13 existing APC RPCs."""
from __future__ import annotations

from copy import deepcopy
import secrets

from . import h09_rogue_card_projector as mode
from . import h09_rogue_card_rules as rules


_FIELDS = {
    89602: ({"thread_id"}, set(), set()),
    89604: ({"thread_id", "story_id", "story_id_index"}, set(), set()),
    89606: ({"thread_id"}, set(), set()),
    89608: ({"thread_id"}, set(), set()),
    89610: ({"thread_id"}, set(), set()),
    89612: ({"thread_id", "joker_result", "info"}, set(), set()),
    89616: ({"deck", "diff", "info"}, set(), set()),
    89618: ({"stage_id"}, set(), {"deck", "diff"}),
    89620: ({"battle_id", "battle_type", "save_data"}, set(), {"check_sum"}),
    89622: ({"battle_id", "battle_type"}, set(), set()),
    89624: ({"battle_id", "battle_type"}, set(), set()),
    89626: ({"battle_id", "battle_type", "save_rollback"}, set(), set()),
    89628: ({"battle_id", "battle_type"}, set(), set()),
}
_STATE_COMMANDS = frozenset({89602, 89604, 89608, 89610, 89612, 89616, 89618, 89624})


def available(plan):
    runtime = getattr(plan, "_sqlite_runtime", None)
    if (runtime is None or getattr(plan, "_settings_store", None) is None
            or not getattr(plan, "_role_transactions_enabled", False)):
        return False
    commands = {row["command"] for row in getattr(plan, "_provider_records", ())}
    from .h07_account_snapshot import FRESH_POLICY_V13, configured_fresh_policy
    fresh = configured_fresh_policy(plan._seed) == FRESH_POLICY_V13
    return (rules.PROVIDER_COMMAND in commands or fresh
            or mode.REPLAY_KEY in runtime.role_state.get("gear_projectors", {}))


def context(plan):
    runtime = getattr(plan, "_sqlite_runtime", None)
    if runtime is None:
        raise ValueError("rogue-card-sql-required")
    return {"version": 1, "save_id": rules.require_save_id(runtime.store.save_id)}


def _seed_values(plan):
    from v5_server.business.h07_gear_rpc import _seed_values as get_seed_values
    values = dict(get_seed_values(plan))
    values[rules.CONTEXT_KEY] = context(plan)
    return values


def _current(plan, values):
    runtime = getattr(plan, "_sqlite_runtime", None)
    if runtime is None:
        raise ValueError("rogue-card-sql-required")
    found = runtime.role_state.get("gear_projectors", {}).get(mode.REPLAY_KEY)
    if found is None:
        return mode.Projector(values)
    if type(found) is not mode.Projector:
        raise ValueError("rogue-card-projector-invalid")
    return deepcopy(found)


def observe(plan, settings, now):
    from v5_server.business.h07_gear_rpc import _seed_values as get_seed_values
    values = _seed_values(plan)
    values[rules.CONTEXT_KEY] = context(plan)
    _, _, initial, sources = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False,
    )
    private = {mode.REPLAY_KEY: None}
    overlays = {}
    own, balances, wallet_sources, _ = plan._role_projection(
        now, settings, initial, sources, provider_overlays=overlays,
        provider_commands={mode.PROVIDER_COMMAND}, private_projectors=private,
    )
    values.update(overlays)
    projected = _current(plan, values)
    dto = private[mode.REPLAY_KEY]
    if type(dto) is not dict or set(dto) != {"effects", "changed", "state"}:
        raise ValueError("rogue-card-private-response-invalid")
    projected._state = deepcopy(dto["state"])
    if projected._state is not None:
        projected._provider = deepcopy(projected._state["provider"])
    state = projected.current(values, now)
    return {"settings": settings, "now": now, "projector": projected, "state": state,
            "values": values, "own": own, "balances": balances,
            "sources": wallet_sources, "initial": initial, "initial_sources": sources,
            "private": dto}


def initialization_notifications(plan, settings, now):
    if not available(plan):
        return None
    values = _seed_values(plan)
    projector = _current(plan, values)
    state = projector.current(values, now)
    return [(mode.PROVIDER_COMMAND, "p89_pb.sc_89601", deepcopy(state["provider"]))]


def activity_overlay(provider, *, fresh=False):
    """Add the captured RogueCard activity tree to a V13 fresh activity list."""
    if type(provider) is not dict or type(provider.get("activity_list")) is not list:
        raise ValueError("rogue-card-activity-provider-invalid")
    if not fresh:
        return provider
    rows = provider["activity_list"]
    positions = {}
    for index, row in enumerate(rows):
        if type(row) is not dict:
            continue
        ident = row.get("activity_id")
        if ident not in rules.ROGUE_CARD_ACTIVITIES:
            continue
        if type(ident) is not int or ident in positions:
            raise ValueError("rogue-card-activity-duplicate")
        positions[ident] = index
    result = dict(provider, activity_list=list(rows))
    for ident, config in rules.ROGUE_CARD_ACTIVITIES.items():
        if ident in positions:
            continue
        entry = {
            "activity_id": ident,
            "template": config["template"],
            "theme": config["theme"],
            **rules.ROGUE_CARD_LOCAL_WINDOW,
        }
        if config["children"]:
            entry["sub_activity_id_list"] = list(config["children"])
        result["activity_list"].append(entry)
    return result


def _notifications(dto, command):
    if command not in _STATE_COMMANDS or not dto["changed"]:
        return []
    state = dto.get("state")
    if type(state) is not dict or type(state.get("provider")) is not dict:
        raise ValueError("rogue-card-state-notification-invalid")
    return [(mode.PROVIDER_COMMAND, "p89_pb.sc_89601", deepcopy(state["provider"]))]


def preview(plan, settings, now, action, body, *, observation=None, command=None):
    from v5_server.business.h07_gear_rpc import _seed_values as get_seed_values
    from v5_server.business.h07_task_rewards import task_progress_notifications
    observed = observe(plan, settings, now) if observation is None else observation
    if type(observed) is not dict or observed.get("settings") is not settings or observed.get("now") != now:
        raise ValueError("rogue-card-observation-invalid")
    clean_body = deepcopy(body)
    if action == "enter":
        # The battle lease is server-created and becomes part of the durable intent.
        clean_body["battle_id"] = secrets.randbits(63) or 1
    tx = mode.make_intent(observed["projector"], action, clean_body, now, observed["values"])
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
            or sources != observed["sources"] or dto["effects"].get("items") not in (None, [])):
        raise ValueError("rogue-card-private-response-invalid")
    notes = _notifications(dto, command)
    task_note = task_progress_notifications(
        get_seed_values(plan), settings, candidate, now,
        checkpoint=plan._sqlite_runtime.task_checkpoint,
    )
    if task_note is not None:
        notes.append(task_note)
    return tx, dto, notes


def _request_action(command, request):
    if command == 89602:
        return "begin", {"thread_id": request["thread_id"]}
    if command == 89604:
        return "story", {key: request[key] for key in ("thread_id", "story_id", "story_id_index")}
    if command == 89606:
        return "like", {"thread_id": request["thread_id"]}
    if command == 89608:
        return "reback", {"thread_id": request["thread_id"]}
    if command == 89610:
        return "view", {"thread_id": request["thread_id"]}
    if command == 89612:
        return "complete_story", {"thread_id": request["thread_id"],
                                  "joker_result": request["joker_result"],
                                  "info": request["info"]}
    if command == 89616:
        return "complete_challenge", {"deck": request["deck"], "diff": request["diff"],
                                      "info": request["info"]}
    if command == 89618:
        return "enter", {key: request[key] for key in ("stage_id", "deck", "diff") if key in request}
    if command == 89620:
        return "save", {key: request[key] for key in ("battle_id", "battle_type", "save_data", "check_sum")
                         if key in request}
    if command == 89622:
        return "continue", {"battle_id": request["battle_id"], "battle_type": request["battle_type"]}
    if command == 89624:
        return "interrupt", {"battle_id": request["battle_id"], "battle_type": request["battle_type"]}
    if command == 89626:
        return "rollback", {key: request[key] for key in ("battle_id", "battle_type", "save_rollback")}
    if command == 89628:
        return "read", {"battle_id": request["battle_id"], "battle_type": request["battle_type"]}
    return None, None


def handle_rpc(connection, frame):
    spec = _FIELDS.get(frame.command)
    if spec is None:
        return None
    fields, repeated, optional = spec
    request = connection._decode_owned_rpc(
        frame, f"p89_pb.cs_{frame.command}", "rogue-card-payload-invalid",
        fields | optional, repeated_fields=repeated, optional_fields=optional,
    )

    def reply(result, *, response_values=None, tx=None, revision=None, notes=()):
        return connection._encode_owned_rpc_reply(
            frame, frame.command + 1, f"p89_pb.sc_{frame.command + 1}",
            "rogue-card-updated" if result == 0 else "rogue-card-rejected",
            setting=("role_transaction", (tx, revision)) if tx is not None else None,
            notifications=list(notes), response_values={"result": result, **(response_values or {})},
        )

    plan = connection._plan
    if (not available(plan) or not getattr(plan, "_role_transactions_enabled", False)
            or not getattr(plan, "_sqlite_runtime", None)):
        return reply(2)
    try:
        settings = plan._settings_store.snapshot()
        now = plan._now()
        observation = observe(plan, settings, now)
        action, body = _request_action(frame.command, request)
        tx, dto, notes = preview(plan, settings, now, action, body,
                                 observation=observation, command=frame.command)
        response = dto["effects"].get("response")
        if type(response) is not dict:
            raise ValueError("rogue-card-response-invalid")
        values = {key: deepcopy(value) for key, value in response.items() if key != "result"}
    except rules.RogueCardError:
        return reply(2)
    except (KeyError, TypeError, ValueError):
        return reply(2)
    # Keep response encoding and persistence outside the input-validation catch.
    # In particular, a durable commit failure must remain a failed request so the
    # transport can retry it; it must not be converted into a business result 2.
    return reply(0, response_values=values, tx=tx if dto["changed"] else None,
                 revision=settings["revision"], notes=notes)


__all__ = ["available", "context", "observe", "preview", "activity_overlay",
           "initialization_notifications", "handle_rpc"]
