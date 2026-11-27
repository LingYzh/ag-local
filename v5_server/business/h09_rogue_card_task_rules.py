"""Exact PC RogueCard task projection rules for active task-owner rows."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json

from . import h09_rogue_card_rules as rules


TASKS = rules.TASKS
TASK_IDS = rules.TASK_IDS
STORY_TASK_IDS = rules.STORY_TASK_IDS
PROGRESS_TASK_IDS = rules.PROGRESS_TASK_IDS
_COUNTER_FIELDS = {
    411010: "use_card_num",
    411011: "discard_num",
    411012: "use_gold_num",
    411013: "use_enhance_num",
    411014: "gain_joker_num",
    411015: "use_a_num",
}

RULES_DOCUMENT = {
    "format": 1,
    "kind": "rogue_card_task_progress_v1",
    "source_sha256": rules.TASK_CATALOG_SOURCE_SHA256,
    "task_ids": sorted(TASK_IDS),
    "conditions": sorted(rules.CONDITIONS),
    "source_semantics": {
        "411008": "one story completion for the thread in additional_parameter[0]",
        "411009": "successful challenge wins filtered by deck wildcard 0 and minimum difficulty",
        "411010-411015": "cumulative settlement counters",
        "411016": "hand_type_contain_num[-3] (flush)",
        "411017": "hand_type_contain_num[-4] (straight)",
        "411018": "distinct viewed type-3 miscellaneous posts",
    },
    "eligibility": "only rows present in the task owner, incomplete and not expired; catalog-only rows are never manufactured",
    "legacy": "task-specific lower bounds are captured as private mode offsets on the first observed active row",
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _fail(code: str) -> None:
    rules.fail("task-" + code)


def select_rows(tasks: dict[int, dict]) -> list[dict]:
    if type(tasks) is not dict:
        _fail("owner-invalid")
    rows = []
    for task_id in sorted(TASK_IDS):
        row = tasks.get(task_id)
        if row is not None:
            if type(row) is not dict or row.get("id") != task_id:
                _fail("row-invalid")
            rows.append(deepcopy(row))
    return rows


def _maps(rows):
    if type(rows) is not list or len(rows) > len(TASK_IDS):
        _fail("rows-invalid")
    result = {}
    for raw in rows:
        if (type(raw) is not dict or type(raw.get("id")) is not int
                or raw["id"] not in TASK_IDS or raw["id"] in result):
            _fail("rows-invalid")
        row = deepcopy(raw)
        if (type(row.get("progress")) is not int or row["progress"] < 0
                or type(row.get("complete_flag")) is not int or row["complete_flag"] not in (0, 1)
                or type(row.get("expired_timestamp")) is not int or row["expired_timestamp"] < 0):
            _fail("row-invalid")
        result[row["id"]] = row
    return result


def _active(row, timestamp: int) -> bool:
    return (row["complete_flag"] == 0
            and (row["expired_timestamp"] == 0 or timestamp < row["expired_timestamp"]))


def _challenge_parameters(value):
    if (type(value) is not list or len(value) != 2
            or type(value[0]) is not int or type(value[1]) is not int
            or not 0 <= value[0] <= 4 or not 0 <= value[1] <= 6):
        return None
    return value[0], value[1]


def _current_total(task_id: int, state: dict, provider: dict) -> int:
    rule = TASKS[task_id]
    condition = rule["condition"]
    if condition == 411008:
        params = rule["additional_parameter"]
        if type(params) is not list or len(params) != 1 or type(params[0]) is not int:
            return 0
        finished = provider.get("story", {}).get("finish_thread_list", [])
        return int(type(finished) is list and params[0] in finished)
    if condition == 411009:
        params = _challenge_parameters(rule["additional_parameter"])
        if params is None:
            return 0
        deck, minimum_diff = params
        total = 0
        for key, count in state["statistics"]["wins"].items():
            actual = key.split(":")
            if (len(actual) == 2 and actual[0].isdecimal() and actual[1].isdecimal()
                    and (deck == 0 or deck == int(actual[0]))
                    and int(actual[1]) >= minimum_diff):
                total += count
        return total
    if condition in _COUNTER_FIELDS:
        return state["statistics"]["counters"].get(str(condition), 0)
    if condition == 411016:
        return state["statistics"]["counters"].get("411016", 0)
    if condition == 411017:
        return state["statistics"]["counters"].get("411017", 0)
    if condition == 411018:
        view = provider.get("story", {}).get("view_thread_list", [])
        return len({tid for tid in view if type(tid) is int
                    and (post := rules.CFG["posts"].get(str(tid))) is not None
                    and post.get("type") == 3}) if type(view) is list else 0
    _fail("condition-unsupported")


def _total_with_offset(task_id: int, state: dict, provider: dict) -> int:
    current = _current_total(task_id, state, provider)
    row = TASKS[task_id]
    if row["condition"] == 411018:
        return current
    offsets = state["statistics"].get("offsets")
    if type(offsets) is not dict:
        _fail("offsets-invalid")
    return current + offsets.get(str(task_id), 0)


def capture_offsets(state: dict, task_rows: list[dict]) -> bool:
    """Pin the preexisting task progress before new cumulative stats are added."""
    offsets = state["statistics"].get("offsets")
    if type(offsets) is not dict:
        _fail("offsets-invalid")
    changed = False
    provider = state["provider"]
    for task_id, row in _maps(task_rows).items():
        if TASKS[task_id]["condition"] == 411018 or str(task_id) in offsets:
            continue
        current = _current_total(task_id, state, provider)
        prior = max(0, row["progress"] - current)
        if prior:
            offsets[str(task_id)] = prior
            changed = True
        else:
            offsets[str(task_id)] = 0
            changed = True
    return changed


def project_rows(before_rows: list[dict], projector, timestamp: int) -> list[dict]:
    """Apply cumulative APC progress to already activated task rows only."""
    from . import h09_rogue_card_projector as mode
    if (type(projector) is not mode.Projector or type(timestamp) is not int or timestamp <= 0):
        _fail("projection-proof-invalid")
    projector.validate_current()
    before = _maps(before_rows)
    state = projector._state
    if type(state) is not dict:
        return [before[key] for key in sorted(before)]
    provider = state["provider"]
    after = deepcopy(before)
    for task_id, row in before.items():
        if not _active(row, timestamp):
            continue
        need = TASKS[task_id]["need"]
        target = min(need, max(row["progress"], _total_with_offset(task_id, state, provider)))
        if target > row["progress"]:
            after[task_id]["progress"] = target
    return [after[key] for key in sorted(after)]


def transition_progress(transaction: dict, before_projector, after_projector,
                         before_rows: list[dict], timestamp: int) -> list[dict]:
    from . import h09_rogue_card_projector as mode
    if (type(transaction) is not dict or transaction.get("kind") != "rogue_card_v1"
            or transaction.get("timestamp") != timestamp
            or type(before_projector) is not mode.Projector
            or type(after_projector) is not mode.Projector):
        _fail("transition-invalid")
    mode.validate_intent(transaction)
    after_projector.validate_current()
    state = after_projector._state
    intent = transaction["request"]["intent"]
    if (type(state) is not dict or state.get("save_id") != intent.get("save_id")
            or after_projector._changed is not True):
        return [deepcopy(row) for row in before_rows]
    return project_rows(before_rows, after_projector, timestamp)

def claimable(task_id: int, row: dict, timestamp: int) -> bool:
    return (type(task_id) is int and task_id in TASKS and type(row) is dict
            and _active(row, timestamp))


__all__ = [
    "TASKS", "TASK_IDS", "STORY_TASK_IDS", "PROGRESS_TASK_IDS", "RULES_DOCUMENT",
    "RULES_SHA256", "select_rows", "capture_offsets", "project_rows",
    "transition_progress", "claimable",
]
