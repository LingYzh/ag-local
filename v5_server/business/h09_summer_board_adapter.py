from . import h09_summer_board_projector as mode
from .h07_gear_rpc import _seed_values
from .h07_task_rewards import task_progress_notifications
from copy import deepcopy


def current(plan):
    runtime = getattr(plan, "_sqlite_runtime", None)
    if runtime is None or not plan._role_transactions_enabled:
        return None
    owned = runtime.role_state["gear_projectors"].get(mode.REPLAY_KEY)
    if owned is not None:
        if type(owned) is not mode.Projector:
            raise ValueError("summer-board-owner-invalid")
        return owned
    seed = _seed_values(plan)
    if seed.get(85035, {}).get("chapter_id"):
        return None
    return mode.Projector(seed)


def handle_rpc(connection, frame):
    cmd = frame.command
    if cmd not in mode.FIELDS:
        return None
    repeated = {85016: {"params"}, 60054: {"point_reward_id_list"}}.get(cmd, set())
    body = connection._decode_owned_rpc(
        frame,
        f"p{cmd // 1000}_pb.cs_{cmd}",
        "summer-board-invalid-payload",
        set(mode.FIELDS[cmd]),
        repeated_fields=repeated,
    )
    if cmd == 60054 and not any(
        i in mode.points.TIERS for i in body.get("point_reward_id_list", [])
    ):
        return None
    plan = connection._plan
    actor = current(plan)

    def reply(value, setting=None, notes=()):
        return connection._encode_owned_rpc_reply(
            frame,
            cmd + 1,
            f"p{cmd // 1000}_pb.sc_{cmd + 1}",
            "summer-board-response",
            response_values=value,
            setting=setting,
            notifications=list(notes),
            response_position=len(notes),
        )

    if actor is None:
        return reply({"result": 2})
    now = plan._now()
    event = dict(
        sequence=actor._state["sequence"] + 1,
        user_id=plan._gm_user_id,
        command=cmd,
        body=body,
    )
    tx = dict(
        kind=mode.KIND, target_id=mode.ACTIVITY, items=[], timestamp=now, request=event
    )
    try:
        mode.validate_intent(tx)
        if cmd == 60054:
            from .h07_role_transactions import inventory_notification

            settings = plan._settings_store.snapshot()
            _, _, balances, sources = plan._daily_sign_snapshot(now, settings)
            balances, sources = dict(balances), dict(sources)
            granted = deepcopy(actor).apply(tx, {}, {}, balances, sources)
            note = inventory_notification(
                {r["id"] for r in granted}, balances, sources, _seed_values(plan)
            )
            return reply(
                dict(result=0, reward_list=granted),
                ("role_transaction", (tx, settings["revision"])),
                [note],
            )
        after, frames = actor.simulate(event)
    except ValueError:
        return reply({"result": 2})
    setting = None
    notes = [(c, f"p{c // 1000}_pb.sc_{c}", value) for c, value in frames[:-1]]
    if after != actor._state:
        settings = plan._settings_store.snapshot()
        setting = ("role_transaction", (tx, settings["revision"]))
        if (after["completed"], after["finished_tasks"]) != (
            actor._state["completed"],
            actor._state["finished_tasks"],
        ):
            candidate = deepcopy(settings)
            candidate["role_transactions"].append(tx)
            _, _, initial, owners = plan._daily_sign_snapshot(
                now, settings, include_role_transactions=False
            )
            private = {mode.REPLAY_KEY: None}
            plan._role_projection(
                now,
                candidate,
                initial,
                owners,
                private_projectors=private,
                provider_commands=set(),
            )
            if private[mode.REPLAY_KEY] != after:
                raise ValueError("summer-board-preview-diverged")
            changes = task_progress_notifications(
                _seed_values(plan),
                settings,
                candidate,
                now,
                checkpoint=plan._sqlite_runtime.task_checkpoint,
            )
            if changes:
                notes.append(changes)
    return reply(frames[-1][1], setting, notes)
