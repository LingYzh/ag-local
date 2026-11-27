from . import h09_summer_board_board as board
from .h09_summer_board_support import require

KINDS = (3, 7, 8, 10, 11, 12, 13)


def open_local(engine, cid):
    # Tangram StartGame requires template objects even though chess mode never
    # sends standalone progress requests. Preserve the existing activity owner.
    if board.CFG["chances"][str(cid)]["type"] == 12:
        engine.frames.append(
            (
                86008,
                dict(
                    activity_id=2800019,
                    tangram_info_list=[
                        dict(stage_id=i, tips_id_list=[], is_animation_finish=False)
                        for i in (3001, 3002)
                    ],
                ),
            )
        )


def reserved(kind, dest):
    return (
        kind == 75
        or (kind == 74 and dest == 0)
        or (kind == 70 and dest in (1, 10))
        or (
            kind in (72, 73)
            and any(
                v["type"] == kind and v["dest"] == dest
                for v in board.CFG["nested"].values()
            )
        )
    )


def finish(active, cfg, result, score):
    require(cfg["type"] in KINDS, "不是嵌套小游戏")
    if (
        result == 0
        and board.CFG["nested"][
            str(board.player(active["map"])["chance"]["chance_id"])
        ]["type"]
    ):
        require(
            active["map"].get("nested_result", {}).get("win") is True,
            "尚无当前小游戏的成功结算",
        )
    if cfg["type"] in (8, 10, 11, 12, 13):
        require(score == 0, "此小游戏不提交棋盘分数")
    else:
        require(0 <= score <= 0x7FFFFFFF, "小游戏分数非法")
    # Bubble and Tangram are local bridges without a network start/result pair.
    for key in ("nested_token", "nested_bid", "nested_result"):
        active["map"].pop(key, None)


def validate(active):
    hero = board.player(active["map"])
    cfg = board.CFG["chances"].get(str(hero["chance"]["chance_id"]), {})
    if cfg.get("type") in KINDS:
        require(
            isinstance(active["map"].get("nested_token"), str)
            and bool(active["map"]["nested_token"]),
            "棋盘小游戏身份损坏",
        )
    else:
        require(
            not any(
                k in active["map"]
                for k in ("nested_token", "nested_bid", "nested_result")
            ),
            "棋盘小游戏身份残留",
        )
