"""SummerBoard role transitions using a deterministic per-action random stream."""

from copy import deepcopy
from . import (
    h09_summer_board_board as board,
    h09_summer_board_chance as chance,
    h09_summer_board_games as games,
    h09_summer_board_movement as movement,
    h09_summer_board_nested as nested,
    h09_summer_board_progress as progress,
    h09_summer_board_props as props,
)
from .h09_summer_board_support import require, rng, random_stream

MAP_FIELDS = ("turn", "hero", "floor", "object", "ban_dir", "task")
COMMANDS = (
    85000,
    85010,
    85012,
    85014,
    85016,
    85018,
    85020,
    85022,
    85024,
    85026,
    85028,
    85036,
    85038,
)


def initial():
    return dict(completed=[], finished_tasks=[], active=None, sequence=0)


def validate(state):
    require(
        type(state.get("sequence")) is int and state["sequence"] >= 0,
        "棋盘事务序号损坏",
    )
    for key, catalog in (
        ("completed", board.LEVELS),
        ("finished_tasks", {int(k) for k in board.CFG["tasks"]}),
    ):
        rows = state.get(key)
        require(
            isinstance(rows, list)
            and all(type(v) is int and v in catalog for v in rows)
            and len(set(rows)) == len(rows),
            "棋盘历史记录损坏",
        )
    active = state["active"]
    if active is None:
        return
    require(
        active["chapter_id"] in board.LEVELS
        and isinstance(active["run_id"], str)
        and len(active["run_id"]) == 32,
        "棋盘对局标识损坏",
    )
    board._validate_map(active["map"])
    for hero in active["map"]["hero"]:
        chance.validate(hero)
    movement.validate_active(active)
    props.validate(active)
    games.validate_active(active)
    nested.validate(active)
    submitted = active.get("tasks_done", [])
    require(
        isinstance(submitted, list)
        and len(set(submitted)) == len(submitted)
        and set(submitted) <= set(board.CFG["map_tasks"][str(active["chapter_id"])]),
        "棋盘任务提交记录损坏",
    )


def record_facts(state, events):
    active = state["active"]
    chapter = active["chapter_id"]
    reached = {
        row["id"]
        for row in active["map"]["task"]
        if row["progress"] >= board.CFG["tasks"][str(row["id"])]["need"]
    }
    done = reached | set(active.get("tasks_done", []))
    state["finished_tasks"] = sorted(set(state["finished_tasks"]) | done)
    if board.attribute(board.player(active["map"]), 7):
        require(
            set(board.CFG["map_tasks"][str(chapter)]) <= done,
            "棋盘终点任务尚未全部完成",
        )
        if chapter not in state["completed"]:
            state["completed"].append(chapter)
            rows = [
                dict(
                    id=int(key),
                    data=int(all(i in state["completed"] for i in cfg["params"])),
                )
                for key, cfg in board.CFG["conditions"].items()
                if chapter in cfg["params"]
            ]
            if rows:
                events.append((51001, dict(data_list=rows)))


def roll(active):
    hero = board.player(active["map"])
    require(all(board.attribute(hero, k) == 0 for k in (5, 7, 8)), "当前无法掷骰")
    require(
        not hero["chance"]["chance_id"] and not hero["tmp_item"],
        "请先完成棋盘事件或选择道具",
    )
    count, size, fixed = (board.attribute(hero, k) for k in (2, 1, 3))
    require(1 <= count <= 2 and 1 <= size <= 6 and 0 <= fixed <= 6, "棋盘骰子参数损坏")
    dice = [
        active.get("prop_dice") or fixed or rng().randint(1, size) for _ in range(count)
    ]
    board.set_attribute(hero, 5, sum(dice))
    board.set_attribute(hero, 8, 1)
    return dict(result=0, dice_list=dice), []


def apply(state, command, body):
    active = state["active"]
    if command == 85000:
        chapter = body.get("chapter_id")
        require(
            type(chapter) is int
            and chapter in board.LEVELS
            and board.unlocked(state, chapter),
            "棋盘章节未开放",
        )
        if active is not None:
            require(active["chapter_id"] == chapter, "请先结束当前探索")
            return dict(
                result=0, map={k: deepcopy(active["map"][k]) for k in MAP_FIELDS}
            ), []
        current = board.new_map(chapter)
        wire = deepcopy(current)
        events = board.bootstrap(chapter, current)
        state["active"] = dict(
            chapter_id=chapter,
            run_id=format(rng().getrandbits(128), "032x"),
            map=current,
        )
        return dict(result=0, map=wire), events
    require(active is not None, "当前没有棋盘探索")
    if command == 85010:
        return dict(result=0), movement.move(active, body.get("next_pos"))
    if command == 85012:
        return roll(active)
    if command == 85014:
        paths, events = movement.end_turn(active)
        return dict(result=0, npc_path_list=paths), events
    if command == 85026:
        return progress.finish_task(active, body.get("task_id"))
    if command == 85028:
        return dict(result=0), []
    if command == 85038:
        return games.roll(active)
    return chance.apply(active, command, body)


def transition(stored, command, body, owner):
    require(
        type(command) is int and command in COMMANDS and isinstance(body, dict),
        "未知棋盘操作",
    )
    require(isinstance(owner, str) and owner, "缺少存档身份")
    validate(stored)
    state = deepcopy(stored)
    with random_stream(f"{owner}/{state['sequence']}/{command}"):
        reply, events = apply(state, command, body)
    record_facts(state, events)
    if command == 85028:
        state["active"] = None
    if state != stored:
        state["sequence"] += 1
    validate(state)
    frames = [event if isinstance(event, tuple) else (85031, event) for event in events]
    frames.append((command + 1, reply))
    return state, frames
