"""Bind a SummerBoard encounter to the existing local battle session."""

from copy import deepcopy
from . import h09_summer_board_adapter as adapter
from . import h09_summer_board_projector as mode
from . import h09_summer_board_board as board, h09_summer_board_nested as nested
from .h08_battle_player import build_player, BattlePlayerError
from .h08_battle_session import BattleSessionError
from .h08_seizure_battle import _account_state, _batch, _failure
from ..network.battle_report import ModeReport

STAGES = frozenset(
    spec["stage"] for spec in board.CFG["nested"].values() if spec["type"]
)


def reserved(common):
    return isinstance(common, dict) and nested.reserved(
        common.get("type"), common.get("dest")
    )


def intent(plan, actor, command, body):
    return dict(
        kind=mode.KIND,
        items=[],
        target_id=mode.ACTIVITY,
        timestamp=plan._now(),
        request=dict(
            command=command,
            body=body,
            user_id=plan._gm_user_id,
            sequence=actor._state["sequence"] + 1,
        ),
    )


def enter(connection, frame, request, sessions):
    plan = connection._plan
    config = connection._base._broker._config
    lease = None
    try:
        actor = adapter.current(plan)
        active = actor._state["active"] if actor is not None else None
        common = request["common_info"]
        if (
            active is None
            or common.get("battle_times", 1) != 1
            or request.get("is_restarted_battle") != 0
        ):
            return _failure(connection, frame)
        chance = board.player(active["map"])["chance"]
        spec = board.CFG["nested"].get(str(chance["chance_id"]))
        if (
            not spec
            or not chance["is_unlock"]
            or (common.get("type"), common.get("dest")) != (spec["type"], spec["dest"])
        ):
            return _failure(connection, frame)
        settings = plan._settings_store.snapshot()
        values, _, _ = _account_state(plan, settings, plan._now())
        packet = build_player(
            values,
            common,
            config.user_id,
            channel=config.channel_id,
            server=config.server_id,
        )
        context = dict(
            run_id=active["run_id"],
            token=active["map"]["nested_token"],
            chance_id=chance["chance_id"],
        )
        lease = sessions.issue(
            connection,
            config.user_id,
            stage_id=spec["stage"],
            wire_dest=spec["dest"],
            mode="summer_board",
            selection_snapshot=context,
        )
        lease.hero_ids = tuple(r["hero_id"] for r in common["hero_list"])
        tx = intent(plan, actor, 54030, dict(context, battle_id=lease.battle_id))
        rows = [
            (54031, "p54_pb.sc_54031", {"result": 0}),
            (54003, "p54_pb.sc_54003", packet),
            (
                54007,
                "p54_pb.sc_54007",
                {
                    "battle_start": {
                        "result": 0,
                        "battle_id": lease.battle_id,
                        "battle_server_ip": "127.0.0.1",
                        "battle_server_port": str(plan._battle_udp_port),
                    }
                },
            ),
        ]
        return _batch(
            connection, frame, rows, transaction=tx, revision=settings["revision"]
        )
    except (BattleSessionError, BattlePlayerError):
        if lease is not None:
            sessions.cancel(lease)
        return _failure(connection, frame)
    except Exception:
        if lease is not None:
            sessions.cancel(lease)
        raise


def settle(connection, frame, lease, sessions):
    plan = connection._plan
    actor = adapter.current(plan)
    if (
        lease.owner is not connection
        or actor is None
        or lease.player_id != plan._gm_user_id
    ):
        return _failure(connection, frame)
    if lease.settled:
        return _batch(connection, frame, deepcopy(lease.response))
    report = lease.report
    if (
        type(report) is not ModeReport
        or report.battle_id != lease.battle_id
        or report.player_id != lease.player_id
    ):
        return _failure(connection, frame)
    settings = plan._settings_store.snapshot()
    body = dict(
        lease.selection_snapshot, battle_id=lease.battle_id, outcome=report.outcome
    )
    tx = intent(plan, actor, 54032, body)
    try:
        mode.validate_intent(tx)
        actor.simulate(tx["request"])
    except ValueError:
        return _failure(connection, frame)
    result = dict(
        battle_id=lease.battle_id,
        result=report.outcome,
        dest=lease.wire_dest,
        timestamp=plan._now(),
        clear_times=int(report.outcome == 1),
        target_times=1,
        use_seconds=report.elapsed_ms // 1000,
        star_list=[],
        hero_id_list=list(lease.hero_ids),
        all_drop_list=[],
    )
    rows = [(54033, "p54_pb.sc_54033", dict(result=0, battle_result=result))]
    frames = _batch(
        connection, frame, rows, transaction=tx, revision=settings["revision"]
    )
    sessions.mark_settled(lease, tuple(deepcopy(rows)))
    return frames
