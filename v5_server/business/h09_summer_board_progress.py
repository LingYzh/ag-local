from . import h09_summer_board_board as board
from .h09_summer_board_support import require


def finish_task(active, tid):
    require(type(tid) is int and str(tid) in board.CFG["tasks"], "未知棋盘任务")
    task = next((t for t in active["map"]["task"] if t["id"] == tid), None)
    require(
        task is not None and task["progress"] >= board.CFG["tasks"][str(tid)]["need"],
        "棋盘任务尚未完成或已提交",
    )
    active["map"]["task"].remove(task)
    active["tasks_done"] = sorted(set(active.get("tasks_done", [])) | {tid})
    from .h09_summer_board_movement import Engine

    engine = Engine(active["chapter_id"], active["map"])
    pool = board.CFG["tasks"][str(tid)]["finishevent"]
    if pool:
        engine.pool(pool, 18, [tid])
    return dict(result=0), engine.frames
