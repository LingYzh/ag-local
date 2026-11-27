"""Phase-one PC commands over one candidate run. Writes are published by the role transaction owner."""

from copy import deepcopy
from dataclasses import dataclass

from . import h09_autochess_battle as battle
from . import h09_autochess_enemy as enemy
from . import h09_autochess_positions as positions
from . import h09_autochess_preparation as preparation
from . import h09_autochess_progress as progress
from . import h09_autochess_props as props
from . import h09_autochess_round as rounds
from . import h09_autochess_shop as shop


@dataclass(frozen=True)
class Response:
    run: dict | None
    provider: dict
    frames: tuple
    first: int | None = None
    items: tuple = ()


def board_snapshot(run):
    board = []
    for piece in run["board_chess"] + run["bench_chess"]:
        cfg = shop.PIECES[piece["chess_id"]]
        base = cfg["level_buffs"][sum(piece["exp"] >= n for n in cfg["exp"])]
        buffs = [
            dict(
                buff_id=bid,
                owner_type=0,
                source_type=1,
                source_uid=piece["unique_id"],
                source_cfg_id=piece["chess_id"],
            )
            for bid in base
        ]
        attrs = [
            dict(key=i, value=piece[name])
            for i, name in enumerate(("atk", "hp", "exp"), 1)
        ]
        board.append(
            dict(
                unique_id=piece["unique_id"],
                chess_id=piece["chess_id"],
                index=piece["index"],
                chess_attr_list=attrs,
                buff_list=buffs + deepcopy(piece.get("buff_list", [])),
            )
        )
    for i, b in enumerate((b for p in board for b in p["buff_list"]), 1):
        b["unique_id"] = i
    wallet = run.get("prop_effects", {})
    attrs = {
        1: run["gold"],
        2: 10 + wallet.get("restart_money_bonus", 0),
        3: 10 + wallet.get("money_ceiling_bonus", 0),
        4: 0,
        6: 4,
        7: 2,
        8: 2,
        9: 1,
        10: 1,
        11: run["shop_level"],
        12: 3 if run["stage_id"] in shop.EXTRA_EXP_STAGES else 1,
        13: 0,
        14: 0,
        15: 0,
        16: run.get("free_refresh", 0),
        17: run.get("free_prop", 0),
        18: 0,
    }
    base = [
        dict(key=10, value=0, value2=run.get("pending_round", {}).get("battle_uid", 0)),
        dict(key=11, value=1),
        dict(key=1, value=run["hp"]),
        dict(key=4, value=run["round"]),
        dict(key=5, value=run["stage_id"]),
        dict(key=2, value=run["win_count"]),
        dict(key=6, value=0),
    ]
    return 89101, dict(
        game_type=0,
        auto_chessboard_info=dict(base_info_list=base, chess_list=board),
        shop_items=shop.wire_offers(run),
        buff_list=deepcopy(run["buff_list"]),
        attr_list=[dict(key=k, value=v) for k, v in attrs.items()],
        pve_restart_times=run.get("restart_times", 0),
    )


def state_frame(run):
    return 89125, dict(game_type=0, state=run["state"] if run else 0)


def execute(provider, run, command, request, *, user_id, sequence, now, uid_floor=0):
    ack = command + 1, {"result": 0}
    if command == 89138:
        active = run if run and run["state"] else None
        stage = active["stage_id"] if active else request["group_id"]
        return Response(
            run, provider, ((89139, enemy.preview(stage, request["round"], active)),)
        )
    if request.get("game_type") != 0:
        raise progress.AutoChessError("autochess-unsupported-mode")
    if command == 89116:
        stage = request["other_param"] or 101
        first, items = None, ()
        if run and run["state"] == 4:
            completed = rounds.finish(provider, run, now)
            provider, first, items = (
                completed.provider,
                completed.first,
                completed.items,
            )
        elif run and run["state"] == 5 and run["stage_id"] == stage:
            if not run.get("prepare_snapshot") or run.get("restart_times", 0) >= 999:
                raise progress.AutoChessError("autochess-restart-unavailable")
            restored = deepcopy(run["prepare_snapshot"])
            restored["last_uid"] = max(uid_floor, run["last_uid"], restored["last_uid"])
            restored.update(
                restart_times=run.get("restart_times", 0) + 1,
                gold=restored["gold"] + 10,
            )
            return Response(
                restored,
                provider,
                (state_frame(restored), board_snapshot(restored), ack),
            )
        elif run and run["state"] in (1, 2, 3):
            raise progress.AutoChessError("autochess-run-active")
        run = shop.open_shop(
            provider,
            stage,
            sequence,
            uid_floor=max(uid_floor, (run or {}).get("last_uid", 0)),
        )
        return Response(
            run, provider, (state_frame(run), board_snapshot(run), ack), first, items
        )
    if run is None:
        raise progress.AutoChessError("autochess-run-absent")
    if command == 89142:
        return Response(run, provider, tuple(battle.replay_frames(run, viewing=True)))
    if not run["state"]:
        raise progress.AutoChessError("autochess-run-ended")
    if command == 89102:
        if request["shop_type"] == 1:
            run = props.buy_prop(run, request["shop_unique_id"], request["to_index"])
        else:
            run = preparation.buy_piece(
                run,
                request["shop_type"],
                request["shop_unique_id"],
                request["to_index"],
            )
        frames = (ack, board_snapshot(run))
    elif command == 89104:
        run, changed = positions.change_team(run, request.get("chess_list", []))
        frames = ((89105, changed),)
    elif command == 89108:
        run = battle.launch(run, user_id=user_id, battle_uid=sequence)
        frames = tuple(battle.replay_frames(run, viewing=False))
    elif command == 89118:
        run = shop.refresh(run)
        frames = (board_snapshot(run), ack)
    elif command == 89120:
        uids = [
            i
            for group in request.get("info_list", [])
            for i in group.get("uid_list", [])
        ]
        run = shop.lock(run, request["type"], uids)
        frames = (ack,)
    elif command == 89122:
        run = preparation.sell_piece(run, request["uid"])
        frames = (
            (89111, dict(game_type=0, attr_list=[dict(key=1, value=run["gold"])])),
            ack,
            board_snapshot(run),
        )
    elif command == 89126:
        settled = rounds.finish(provider, run, now)
        won = run["state"] == 4
        run, provider = settled.run, settled.provider
        frames = (
            ((89201, provider), state_frame(run), ack)
            if won
            else (state_frame(run), ack, board_snapshot(run))
        )
        return Response(run, provider, frames, settled.first, settled.items)
    elif command == 89128:
        return Response(None, provider, (state_frame(None), ack))
    elif command == 89130:
        run = positions.merge(run, request["source_uid"], request["loss_uid"])
        frames = (ack, board_snapshot(run))
    elif command == 89144:
        run = preparation.prepare_end(run)
        frames = (ack, state_frame(run))
    elif command == 89146 and run["state"] in (2, 3, 4, 5):
        pieces = [
            dict(
                chess_id=p["chess_id"],
                index=p["index"],
                chess_kv=[
                    dict(key=i, value=p[name])
                    for i, name in enumerate(("atk", "hp", "exp"), 1)
                ],
                buffs=[
                    dict(buff_id=b["buff_id"], chess_kv=b.get("other_param", []))
                    for b in p.get("buff_list", [])
                ],
            )
            for p in sorted(run["board_chess"], key=lambda p: p["index"])
        ]
        frames = (
            (89147, dict(result=0, export_info=dict(chess_list=pieces, user_buff=[]))),
        )
    elif command == 89148:
        frames = (ack,)
    else:
        raise progress.AutoChessError("autochess-command-unavailable")
    return Response(run, provider, frames)
