"""Build the battle and replay frames for a prepared, authenticated PvE session."""

from copy import deepcopy

from .h09_autochess_combat import Combat
from .h09_autochess_combat_data import OPPONENTS
from .h09_autochess_enemy import enemy_records
from .h09_autochess_progress import AutoChessError, STAGES, expected_enemy, record_round
from .h09_autochess_shop_data import PIECES


def player_records(run):
    board = sorted(run["board_chess"], key=lambda piece: piece["index"])
    cells = {piece["index"] for piece in board}
    uids = {piece["unique_id"] for piece in board}
    if (
        run["bench_chess"]
        or not cells <= set(range(1, 6))
        or len(cells) != len(board)
        or len(uids) != len(board)
    ):
        raise AutoChessError("autochess-board-not-ready")
    attack_bonus, hp_bonus = run.get("prop_effects", {}).get("team_bonus", (0, 0))
    records = []
    for piece in board:
        cid, uid, exp = piece["chess_id"], piece["unique_id"], piece["exp"]
        cfg = PIECES[cid]
        level = sum(exp >= threshold for threshold in cfg["exp"])
        buffs = [
            dict(
                buff_id=bid,
                owner_type=0,
                source_type=1,
                source_uid=uid,
                source_cfg_id=cid,
            )
            for bid in cfg["level_buffs"][level]
        ]
        attrs = (piece["atk"] + attack_bonus, piece["hp"] + hp_bonus, exp)
        records.append(
            dict(
                unique_id=uid,
                chess_id=cid,
                index=piece["index"],
                chess_attr_list=[dict(key=k, value=v) for k, v in enumerate(attrs, 1)],
                buff_list=buffs + deepcopy(piece.get("buff_list", [])),
            )
        )
    return records


def _board(records, hp, wins, run):
    return dict(
        chess_list=records,
        base_info_list=[
            dict(key=1, value=hp),
            dict(key=2, value=wins),
            dict(key=4, value=run["round"]),
            dict(key=5, value=run["stage_id"]),
        ],
    )


def replay_frames(run, *, viewing):
    replay = run.get("last_replay")
    if not replay:
        raise AutoChessError("autochess-replay-absent")
    info = replay["info"]
    first = 89143 if viewing else 89109
    frames = [(first, dict(result=0, replay_info=info))]
    if not viewing:
        frames.append((89125, dict(game_type=0, state=run["state"])))
    frames.append(
        (
            89113,
            dict(
                game_type=0,
                battle_uid=info["battle_uid"],
                battle_info=dict(group_id=1, action_list=replay["actions"]),
            ),
        )
    )
    return frames


def launch(run, *, user_id, battle_uid):
    """The caller supplies the authenticated role and a monotonic save transaction ID."""
    if run["state"] != 2 or run["game_type"] != 0:
        raise AutoChessError("autochess-round-not-prepared")
    if (
        type(user_id) is not int
        or not 0 < user_id < 2**64
        or type(battle_uid) is not int
        or not 0 < battle_uid < 2**64
    ):
        raise AutoChessError("autochess-invalid-battle-identity")
    previous = run.get("last_replay")
    if previous and battle_uid <= previous["info"]["battle_uid"]:
        raise AutoChessError("autochess-stale-battle-identity")
    state = deepcopy(run)
    players = player_records(state)
    enemies = enemy_records(expected_enemy(state))
    # Imported long-running sessions can already own a transient enemy's default UID.
    reserved = {piece["unique_id"] for piece in players}
    for enemy in enemies:
        uid = enemy["unique_id"]
        if uid in reserved:
            uid = max(reserved | {e["unique_id"] for e in enemies}) + 1
            enemy["unique_id"] = uid
            for i, buff in enumerate(enemy["buff_list"], 1):
                buff.update(source_uid=uid, unique_id=uid * 100 + i)
        reserved.add(uid)
    # The PC replay uses uint32 buff IDs within a single battle.
    next_buff_id = 0
    for record in players + enemies:
        for buff in record["buff_list"]:
            next_buff_id += 1
            buff["unique_id"] = next_buff_id
    seed = f"{state['shop_seed']}:{state['round']}:{battle_uid}"
    result, actions = Combat(players, enemies, state, seed).run()
    stage = run["stage_id"]
    name, icon = OPPONENTS[stage]
    info = dict(
        game_type=0,
        result=result,
        battle_uid=battle_uid,
        user_id1=user_id,
        user_id2=999999,
        auto_chessboard_info1=_board(players, run["hp"], run["win_count"], run),
        auto_chessboard_info2=_board(enemies, STAGES[stage]["defeat_num"], 0, run),
        max_group_id=1,
        point=100,
        point_detail=[],
        enemy_name=name,
        enemy_icon=int(icon),
    )
    pending = record_round(state, info)
    pending["last_replay"] = dict(info=info, actions=actions)
    return pending
