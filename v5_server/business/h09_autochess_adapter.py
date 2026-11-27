"""Authenticated fixed-client PvE requests with shared role transaction publication."""

from copy import deepcopy

from . import h09_autochess_projector as mode
from . import h09_autochess_progress as game
from .h07_gear_rpc import _seed_values

FIELDS = {
    89102: ("game_type", "shop_type", "shop_unique_id", "to_index"),
    89104: ("game_type", "chess_list"),
    89108: ("game_type",),
    89116: ("game_type", "other_param"),
    89118: ("game_type",),
    89120: ("game_type", "type", "info_list"),
    89122: ("game_type", "uid"),
    89126: ("game_type",),
    89128: ("game_type",),
    89130: ("game_type", "source_uid", "loss_uid"),
    89138: ("group_id", "round"),
    89142: ("game_type",),
    89144: ("game_type",),
    89146: ("game_type",),
    89148: ("game_type", "opt"),
}
REPEATED = {89104: {"chess_list"}, 89120: {"info_list"}}


def current(plan):
    runtime = getattr(plan, "_sqlite_runtime", None)
    if runtime is None or not plan._role_transactions_enabled:
        return None
    current = runtime.role_state["gear_projectors"].get(mode.REPLAY_KEY)
    if current is None:
        seed = _seed_values(plan)
        imported = seed.get(89125, {})
        if imported.get("state", 0) or imported.get("game_type", 0):
            # A wire snapshot has no RNG cursor or pending replay proof.
            return None
        return mode.Projector(seed)
    if type(current) is not mode.Projector:
        raise ValueError("autochess-projector-invalid")
    return current


def _transaction(plan, settings, now, event, expected):
    from .h07_role_transactions import inventory_notification
    from .h07_task_rewards import task_progress_notifications

    tx = dict(
        kind=mode.KIND, items=[], target_id=mode.ACTIVITY, timestamp=now, request=event
    )
    candidate = deepcopy(settings)
    candidate["role_transactions"].append(tx)
    _, _, initial, owners = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False
    )
    private = {mode.REPLAY_KEY: None}
    _, balances, sources, _ = plan._role_projection(
        now,
        candidate,
        initial,
        owners,
        private_projectors=private,
        provider_commands=set(),
    )
    dto = private[mode.REPLAY_KEY]
    if (
        not isinstance(dto, dict)
        or dto.get("sequence") != event["sequence"]
        or dto.get("run") != expected.run
        or dto.get("provider") != expected.provider
        or dto.get("first") != expected.first
    ):
        raise ValueError("autochess-preview-diverged")
    seed = _seed_values(plan)
    notes = []
    if expected.items:
        notes.append(
            inventory_notification(
                {i for i, _ in expected.items}, balances, sources, seed
            )
        )
    if expected.first is not None:
        changes = task_progress_notifications(
            seed,
            settings,
            candidate,
            now,
            checkpoint=plan._sqlite_runtime.task_checkpoint,
        )
        if changes is not None:
            notes.append(changes)
    return ("role_transaction", (tx, settings["revision"])), notes


def handle_rpc(connection, frame):
    cmd = frame.command
    if cmd not in FIELDS:
        return None
    req = connection._decode_owned_rpc(
        frame,
        f"p89_pb.cs_{cmd}",
        "autochess-invalid-payload",
        set(FIELDS[cmd]),
        repeated_fields=REPEATED.get(cmd, set()),
    )
    plan = connection._plan
    owner = getattr(plan, "_gm_user_id", None)
    projector = current(plan)

    def reply(body, setting=None, notes=(), position=None):
        return connection._encode_owned_rpc_reply(
            frame,
            cmd + 1,
            f"p89_pb.sc_{cmd + 1}",
            "autochess-ok" if body["result"] == 0 else "autochess-rejected",
            response_values=body,
            setting=setting,
            notifications=list(notes),
            response_position=position,
        )

    if projector is None or type(owner) is not int or owner <= 0:
        return reply({"result": 2})
    now = plan._now()
    sequence = projector._sequence + 1
    try:
        expected = projector.simulate(
            cmd, req, sequence=sequence, user_id=owner, now=now
        )
    except game.AutoChessError:
        return reply({"result": 2})
    setting, notes = None, []
    if cmd in mode.MUTATIONS:
        settings = plan._settings_store.snapshot()
        event = dict(command=cmd, body=req, sequence=sequence, user_id=owner)
        setting, notes = _transaction(plan, settings, now, event, expected)
    ack = next(i for i, (c, _) in enumerate(expected.frames) if c == cmd + 1)
    for c, body in expected.frames:
        if c != cmd + 1:
            notes.append((c, f"p89_pb.sc_{c}", body))
    position = len(notes) - len(expected.frames) + 1 + ack
    return reply(expected.frames[ack][1], setting, notes, position)
def activity_overlay(provider):
    """The two permanent activity rows from the fixed PC save; timed tabs keep their own expiry."""
    rows = provider.get('activity_list', [])
    known = {row['activity_id'] for row in rows}
    required = (
        dict(activity_id=3740601, template=406, theme=37, state=1, start_time=0, stop_time=0,
             sub_activity_id_list=[3740701,3700401,3700413]),
        dict(activity_id=3740701, template=407, theme=37, state=1, start_time=0, stop_time=0),
    )
    return dict(provider,activity_list=list(rows)+[row for row in required if row['activity_id'] not in known])

