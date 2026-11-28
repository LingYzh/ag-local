"""SQLite role-transaction owner for fixed PC PT Scroll (stage type 61)."""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
import random
import re
import secrets

from . import h09_pt_scroll_rules as rules

PROVIDER_COMMAND = 76151
SEED_KEY = -76151
REPLAY_KEY = (76151, "pt-scroll-v1")
MAINLINE_CLEAR_KIND = "pt_scroll_mainline_clear"
_LEGACY_TRANSACTION_KINDS = frozenset({"pt_scroll_select", "pt_scroll_battle", "pt_scroll_ticket_claim",
                                       "pt_scroll_login"})
TRANSACTION_KINDS = _LEGACY_TRANSACTION_KINDS | {MAINLINE_CLEAR_KIND}
TASK_TRANSACTION_KINDS = frozenset({"pt_scroll_battle", "pt_scroll_login", MAINLINE_CLEAR_KIND})
RPC_SPECS = {
    76152: ("pt_scroll_select", "p76_pb.cs_76152", "p76_pb.sc_76153", {"activity_id", "up_select"}, set()),
    76154: ("pt_scroll_ticket_claim", "p76_pb.cs_76154", "p76_pb.sc_76155",
            {"activity_id", "times", "assignment_id_list"}, {"assignment_id_list"}),
}
NO_TASK_EFFECT = True
EXTRA_PROVIDER_COMMANDS = (13009, 32009, 46011, 58001)
TRANSIENT_PROVIDER_UPDATES = True
NOTIFY_PROVIDER = False
RESULT_ONLY_RESPONSE = False
_MAX = 0xFFFFFFFF
_MAX64 = 0xFFFFFFFFFFFFFFFF
_STATE_FIELDS = {"activity_id", "pool_id", "up_select", "clear_times", "clear_stage_list", "window_end", "day", "claimed_clears",
                 "task_progress", "claimed_task_ids"}

_MAINLINE_TASKS_BY_STAGE: dict[int, dict[int, tuple[int, ...]]] = {}
for _pt_activity_id, _catalog in rules.CATALOG.items():
    _task_activity_id = _catalog["task_activity_id"]
    for _task_id, _task in rules.TASKS_BY_ACTIVITY.get(_task_activity_id, {}).items():
        _params = _task.get("additional_parameter")
        if _task.get("condition") != 401 or type(_params) is not list or len(_params) != 1:
            continue
        _stage_tasks = _MAINLINE_TASKS_BY_STAGE.setdefault(_params[0], {})
        _activity_tasks = list(_stage_tasks.get(_pt_activity_id, ()))
        _activity_tasks.append(_task_id)
        _stage_tasks[_pt_activity_id] = tuple(sorted(_activity_tasks))
MAINLINE_TASK_STAGE_IDS = frozenset(_MAINLINE_TASKS_BY_STAGE)


def mainline_task_stages(activity_id: int) -> tuple[int, ...]:
    return tuple(sorted(stage_id for stage_id, activities in _MAINLINE_TASKS_BY_STAGE.items()
                        if activity_id in activities))


def mainline_recovery_needed(activity_id, stage_ids, window_end, provider_state, task_rows):
    """Check whether a current PT row is missing a historical clear fact."""
    if (type(activity_id) is not int or type(window_end) is not int
            or type(stage_ids) not in (list, tuple, set, frozenset)):
        return False
    saved = (provider_state.get('activities', {}).get(str(activity_id), {})
             if type(provider_state) is dict else {})
    progress = {}
    if type(saved) is dict and saved.get('window_end') == window_end:
        progress.update(saved.get('task_progress', {}))
        claimed = set(saved.get('claimed_task_ids', ()))
    else:
        claimed = set()
    task_catalog = rules.TASKS_BY_ACTIVITY.get(
        rules.CATALOG[activity_id]['task_activity_id'], {}) if activity_id in rules.CATALOG else {}
    for row in task_rows:
        if (type(row) is dict and row.get('id') in task_catalog
                and row.get('expired_timestamp') == window_end):
            task = task_catalog[row['id']]
            value = min(row.get('progress', 0), task['need'])
            if row.get('complete_flag'):
                value = task['need']
            progress[row['id']] = max(progress.get(row['id'], 0), value)
    for stage_id in stage_ids:
        for task_id in _MAINLINE_TASKS_BY_STAGE.get(stage_id, {}).get(activity_id, ()):
            if (task_id not in claimed
                    and progress.get(task_id, 0) < rules.TASK_ROWS[task_id]['need']):
                return True
    return False

RULES_DOCUMENT = {
    "fixed_source_sha256": rules.RULES_SHA256,
    # Keep the existing replay fingerprint stable. The mainline clear event is
    # an additive, state-compatible ledger fact and does not change old rules.
    "transaction_kinds": sorted(_LEGACY_TRANSACTION_KINDS),
    "wire": {str(command): {"request": request, "response": response,
                           "fields": sorted(fields), "repeated": sorted(repeated)}
             for command, (_kind, request, response, fields, repeated) in RPC_SPECS.items()},
    "stage_type": 61,
    "same_role_ledger": True,
    "activity_progress": "clear_stage_list stores configured native stage IDs; clear_times counts only mode=1 clears",
    "task_events": "assignment IDs and conditions are fixed PC AssignmentCfg rows; increment only login, spend, accepted battle drops, exact hero and exact stage clears",
    "task_claims": "daily reset at 05:00 UTC+8, permanent tasks per activity window, two ordinary clears per repeatable ticket",
    "wallet": "timed material batches use the captured activity end; final runs debit oldest eligible ticket batches atomically",
    "equipment": "all rewards use h08_item_grants and reserved role equipment instance IDs",
    "effects": "no dedicated SQL tables or parallel task/equipment/inventory balances",
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True, separators=(",", ":"),
                                 ensure_ascii=True).encode("ascii")).hexdigest()


def _fail(code: str) -> None:
    raise ValueError("pt-scroll-" + code)


def _uint(value: object, *, positive: bool = False, maximum: int = _MAX) -> bool:
    return type(value) is int and (value > 0 if positive else value >= 0) and value <= maximum


def _empty_state() -> dict:
    return {"activities": {}}


def _validated_state(value: object) -> dict:
    if type(value) is not dict or set(value) != {"activities"} or type(value["activities"]) is not dict:
        _fail("state-invalid")
    result = {}
    if len(value["activities"]) > len(rules.CATALOG):
        _fail("state-size-invalid")
    for key, raw in value["activities"].items():
        if type(key) is not str or not key.isdecimal() or int(key) not in rules.CATALOG:
            _fail("state-activity-invalid")
        if type(raw) is not dict or set(raw) != _STATE_FIELDS:
            _fail("state-row-invalid")
        aid = int(key)
        task_ids = set(rules.TASKS_BY_ACTIVITY.get(rules.CATALOG[aid]["task_activity_id"], {}))
        if (raw["activity_id"] != aid or not _uint(raw["pool_id"])
                or not _uint(raw["up_select"]) or not _uint(raw["clear_times"])
                or type(raw["clear_stage_list"]) is not list
                or len(raw["clear_stage_list"]) > len(rules.CATALOG[aid]["stages"])
                or any(not _uint(stage_id, positive=True) or stage_id not in rules.STAGE_IDS
                       or rules.STAGE_IDS[stage_id][0] != aid for stage_id in raw["clear_stage_list"])
                or any(not _uint(raw[field]) for field in ('window_end','day','claimed_clears'))
                or len(raw["clear_stage_list"]) != len(set(raw["clear_stage_list"]))
                or type(raw["task_progress"]) is not dict
                or set(raw["task_progress"]) - task_ids
                or any(not _uint(value) for value in raw["task_progress"].values())
                or type(raw["claimed_task_ids"]) is not list
                or set(raw["claimed_task_ids"]) - task_ids
                or len(raw["claimed_task_ids"]) != len(set(raw["claimed_task_ids"]))):
            _fail("state-row-invalid")
        result[key] = deepcopy(raw)
    return {"activities": result}


def _row(state: dict, activity_id: int) -> dict:
    key = str(activity_id)
    if key not in state["activities"]:
        state["activities"][key] = {"activity_id": activity_id, "pool_id": 0, "up_select": 0,
            "clear_times": 0, "clear_stage_list": [], "task_progress": {},
            "claimed_task_ids": [], "window_end": 0, "day": 0, "claimed_clears": 0}
    return state["activities"][key]


def _window_row(state: dict, activity_id: int, window_end: int) -> dict:
    result = _row(state, activity_id)
    if result["window_end"] != window_end:
        state["activities"].pop(str(activity_id))
        result = _row(state, activity_id)
        result["window_end"] = window_end
    return result


def _drop_roll(activity_id: int, dest: int, times: int, seed: str,
               first_clear: bool = False) -> list[list[dict]]:
    stage = rules.CATALOG[activity_id]["stages"][str(dest)]
    cfg = rules.DROP_CFG.get(str(stage["drop_lib"]))
    if type(cfg) is not dict:
        _fail("drop-config-missing")
    rng = random.Random(int(seed, 16))
    groups = []
    for attempt in range(times):
        is_first_clear = first_clear and attempt == 0
        gains = []
        # Match middleware.stage_drop: a nonempty first-clear base replaces
        # repeat random/weight drops; an empty base uses the repeat branch.
        branch = cfg.get("base", []) if is_first_clear and cfg.get("base") else None
        for name in (("base",) if branch is not None else ("random",)):
            for item in (branch if branch is not None else cfg.get(name, [])):
                if type(item) not in (list, tuple) or len(item) < 2:
                    _fail("drop-row-invalid")
                item_id, amount = item[:2]
                chance = item[2] if len(item) > 2 else 100
                if chance >= 100 or (chance > 0 and rng.randint(1, 100) <= chance):
                    gains.append({"id": item_id, "num": amount})
        entries = ([] if branch is not None else
                   [entry for entry in cfg.get("weight", []) if type(entry) in (list, tuple) and len(entry) >= 3])
        count = 0 if branch is not None else cfg.get("weight_count", cfg.get("count", 1 if entries else 0))
        if type(count) is not int or count < 0 or count > 16:
            _fail("drop-count-invalid")
        total = sum(entry[2] for entry in entries)
        if entries and total > 0:
            for _ in range(count):
                roll = rng.randint(1, total)
                for item_id, amount, weight, *_rest in entries:
                    roll -= weight
                    if roll <= 0:
                        gains.append({"id": item_id, "num": amount})
                        break
        groups.append(gains)
    return groups


def _valid_reward_rows(rows: object) -> list[dict]:
    if type(rows) is not list or len(rows) > 256:
        _fail("reward-list-invalid")
    result = []
    for row in rows:
        if (type(row) is not dict or set(row) != {"id", "num"}
                or not _uint(row.get("id"), positive=True)
                or not _uint(row.get("num"), positive=True)):
            _fail("reward-row-invalid")
        result.append({"id": row["id"], "num": row["num"]})
    return result


def _resolved_groups(activity_id: int, dest: int, times: int, seed: str,
                     mode: int, suit: int, first_clear: bool = False) -> list[list[dict]]:
    groups = _drop_roll(activity_id, dest, times, seed, first_clear)
    if mode != 2:
        return groups
    rotation = rules.CATALOG[activity_id]["rotation"]
    if not any(suit in row["suits"] for row in rotation.values()):
        _fail("suit-invalid")
    rng = random.Random(int(seed, 16) ^ 0x50545343524F4C4C)
    parts = [500000 + position * 10000 + suit for position in range(1, 7)]
    return [[row for row in group if row["id"] not in (35004, 35005)]
            + [{"id": rng.choice(parts), "num": 1}] for group in groups]


def validate_intent(transaction: object) -> None:
    fields = {"kind", "target_id", "items", "timestamp", "request"}
    if (type(transaction) is not dict or set(transaction) != fields
            or transaction.get("kind") not in TRANSACTION_KINDS
            or not _uint(transaction.get("target_id"), positive=True)
            or not _uint(transaction.get("timestamp"), positive=True)
            or type(transaction.get("items")) is not list):
        _fail("intent-invalid")
    req = transaction["request"]
    kind = transaction["kind"]
    if type(req) is not dict:
        _fail("request-invalid")
    if kind == "pt_scroll_select":
        if (set(req) != {"activity_id", "pool_id", "up_select"}
                or not _uint(req.get("activity_id"), positive=True)
                or req["activity_id"] not in rules.CATALOG
                or not _uint(req.get("pool_id"), positive=True)
                or not _uint(req.get("up_select"), positive=True)
                or transaction["target_id"] != req["activity_id"] or transaction["items"]):
            _fail("select-invalid")
        rotation = next((row for row in rules.CATALOG[req["activity_id"]]["rotation"].values()
                         if row["id"] == req["pool_id"]), None)
        if rotation is None or req["up_select"] not in rotation["suits"]:
            _fail("select-invalid")
    elif kind == "pt_scroll_battle":
        expected = {"activity_id", "battle_id", "battle_times", "hero_ids", "dest",
                    "stage_type", "mode", "suit", "rng_seed", "equipment_uids", "elapsed_ms",
                    "dead_count", "drop_groups", "first_clear", "activity_verified"}
        if (set(req) != expected or not _uint(req.get("activity_id"), positive=True)
                or req["activity_id"] not in rules.CATALOG
                or not _uint(req.get("battle_id"), positive=True, maximum=_MAX64)
                or not _uint(req.get("battle_times"), positive=True, maximum=10)
                or type(req.get("hero_ids")) is not list or len(req["hero_ids"]) > 3
                or any(not _uint(ident, positive=True) for ident in req["hero_ids"])
                or len(req["hero_ids"]) != len(set(req["hero_ids"]))
                or not _uint(req.get("dest"), positive=True)
                or not _uint(req.get("stage_type")) or req["stage_type"] != 61
                or req.get("mode") not in (1, 2)
                or not _uint(req.get("suit"))
                or type(req.get("rng_seed")) is not str
                or re.fullmatch(r"[0-9a-f]{32}", req["rng_seed"]) is None
                or type(req.get("equipment_uids")) is not list
                or any(not _uint(uid, positive=True) for uid in req["equipment_uids"])
                or not _uint(req.get("elapsed_ms")) or not _uint(req.get("dead_count"))
                or type(req.get("first_clear")) is not bool
                or req.get("activity_verified") is not True
                or type(req.get("drop_groups")) is not list
                or transaction["target_id"] not in rules.STAGE_IDS
                or rules.STAGE_IDS[transaction["target_id"]][0] != req["activity_id"]
                or rules.STAGE_IDS[transaction["target_id"]][1] != req["dest"]
                or rules.STAGE_IDS[transaction["target_id"]][2]["mode"] != req["mode"]
                or len(req["equipment_uids"]) != len(set(req["equipment_uids"]))):
            _fail("battle-invalid")
        expected_groups = _resolved_groups(req["activity_id"], req["dest"], req["battle_times"],
                                           req["rng_seed"], req["mode"], req["suit"], req["first_clear"])
        if req["drop_groups"] != expected_groups:
            _fail("drop-proof-invalid")
        expected_items = [row for group in expected_groups for row in group
                          if row["id"] not in rules.TIMED_ITEM_ACTIVITY]
        if transaction["items"] != expected_items:
            _fail("item-proof-invalid")
        if req["mode"] == 2 and transaction["target_id"] not in rules.STAGE_IDS:
            _fail("ticket-stage-invalid")
    elif kind == "pt_scroll_ticket_claim":
        if (set(req) != {"activity_id", "times", "task_ids","window_end","claimed_clears"}
                or not _uint(req.get('window_end')) or not _uint(req.get('claimed_clears'))
                or (not req.get('times') and not req.get('task_ids'))
                or not _uint(req.get("activity_id"), positive=True)
                or req["activity_id"] not in rules.CATALOG
                or not _uint(req.get("times"), maximum=_MAX)
                or type(req.get("task_ids")) is not list
                or any(not _uint(task, positive=True) or task not in rules.TASK_ROWS
                       or rules.TASK_ROWS[task]["activity_id"] != rules.CATALOG[req["activity_id"]]["task_activity_id"]
                       for task in req["task_ids"])
                or len(req["task_ids"]) != len(set(req["task_ids"]))
                or transaction["target_id"] != req["activity_id"]):
            _fail("ticket-claim-invalid")
        _valid_reward_rows(transaction["items"])
        task_rewards = _task_rewards(req["task_ids"])
        expected = Counter({row["id"]: row["num"] for row in task_rewards})
        if req["times"]:
            stage = next(row for row in rules.CATALOG[req["activity_id"]]["stages"].values()
                         if row["mode"] == 2)
            expected[stage["cost"][0]] += stage["cost"][1] * req["times"]
        if transaction["items"] != [{"id": ident, "num": amount}
                                     for ident, amount in sorted(expected.items())]:
            _fail("ticket-reward-proof-invalid")
    elif kind == "pt_scroll_login":
        if (set(req) != {"activity_id", "day", "activity_verified","window_end"}
                or not _uint(req.get('window_end'))
                or not _uint(req.get("activity_id"), positive=True)
                or req["activity_id"] not in rules.CATALOG
                or not _uint(req.get("day"), positive=True)
                or req.get("activity_verified") is not True or transaction["items"]):
            _fail("login-invalid")
    elif kind == MAINLINE_CLEAR_KIND:
        expected = {"activity_id", "battle_id", "window_start", "window_end"}
        activity_id = req.get("activity_id")
        window_start, window_end = req.get("window_start"), req.get("window_end")
        if (set(req) != expected or transaction["items"]
                or not _uint(activity_id, positive=True) or activity_id not in rules.CATALOG
                or activity_id not in _MAINLINE_TASKS_BY_STAGE.get(transaction["target_id"], {})
                or not _uint(req.get("battle_id"), positive=True, maximum=_MAX64)
                or not _uint(window_start) or not _uint(window_end, positive=True)
                or not window_start <= transaction["timestamp"] < window_end):
            _fail("mainline-clear-invalid")
    else:
        _fail("kind-unsupported")


def make_select_transaction(activity_id: object, suit: object, now: object) -> dict | None:
    if (type(activity_id) is not int or activity_id not in rules.CATALOG
            or not _uint(suit, positive=True) or not _uint(now, positive=True)):
        return None
    rotation = rules.rotation(activity_id, now)
    if suit not in rotation["suits"]:
        return None
    tx = {"kind": "pt_scroll_select", "target_id": activity_id, "items": [],
          "timestamp": now, "request": {"activity_id": activity_id, "pool_id": rotation["id"],
                                          "up_select": suit}}
    validate_intent(tx)
    return tx


def make_login_transaction(activity_id: int, day: int, now: int, end: int) -> dict:
    tx = {"kind": "pt_scroll_login", "target_id": activity_id, "items": [],
          "timestamp": now, "request": {"activity_id": activity_id, "day": day,
          "activity_verified": True, "window_end":end}}
    validate_intent(tx)
    return tx


def validate_mainline_pair(battle: object, transaction: object) -> None:
    """Bind a PT condition-401 event to its accepted mainline clear."""
    validate_intent(transaction)
    from . import h08_story_replay as chapters
    chapters.validate_intent(battle)
    request = transaction["request"]
    battle_request = battle["request"]
    if (battle.get("kind") != "chapter_mainline_clear"
            or battle.get("target_id") != transaction["target_id"]
            or battle.get("timestamp") != transaction["timestamp"]
            or battle_request.get("outcome") != 1
            or battle_request.get("battle_id") != request["battle_id"]):
        _fail("mainline-clear-pair-invalid")


def validate_mainline_chain(ledger: object, position: int) -> None:
    """Validate the PT fact against its clear, allowing the chapter map fact between them."""
    if type(position) is not int or position < 2:
        _fail("mainline-clear-pair-invalid")
    try:
        transaction = ledger[position - 1]
        battle = ledger[position - 2]
    except (IndexError, KeyError, TypeError):
        _fail("mainline-clear-pair-invalid")
    before_battle = None
    if type(battle) is dict and battle.get("kind") == "chapter_map_advance":
        if position < 3:
            _fail("mainline-clear-pair-invalid")
        try:
            before_battle = ledger[position - 3]
        except (IndexError, KeyError, TypeError):
            _fail("mainline-clear-pair-invalid")
    validate_mainline_predecessors(battle, before_battle, transaction)


def validate_mainline_predecessors(previous: object, before_previous: object,
                                   transaction: object) -> None:
    """Validate a PT fact from the bounded role-ledger tail."""
    battle = previous
    if type(previous) is dict and previous.get("kind") == "chapter_map_advance":
        if (previous.get("target_id") != transaction.get("target_id")
                or previous.get("timestamp") != transaction.get("timestamp")):
            _fail("mainline-clear-pair-invalid")
        battle = before_previous
    validate_mainline_pair(battle, transaction)


def make_mainline_transactions(battle: object, values: object) -> list[dict]:
    """Create window-bound PT task facts from one accepted mainline win."""
    from . import h08_story_replay as chapters
    if (type(battle) is not dict or battle.get("kind") != "chapter_mainline_clear"
            or battle.get("target_id") not in MAINLINE_TASK_STAGE_IDS):
        return []
    chapters.validate_intent(battle)
    stage_id, now = battle["target_id"], battle["timestamp"]
    raw_activities = values.get(11001, {}) if type(values) is dict else {}
    activities = rules.activity_overlay(raw_activities, now)
    result = []
    for activity_id in sorted(_MAINLINE_TASKS_BY_STAGE[stage_id]):
        if not rules.is_open({11001: activities}, activity_id, now):
            continue
        rows = [row for row in activities.get("activity_list", [])
                if type(row) is dict and row.get("activity_id") == activity_id]
        if len(rows) != 1:
            continue
        window_start, window_end = rows[0].get("start_time"), rows[0].get("stop_time")
        if (not _uint(window_start) or not _uint(window_end, positive=True)
                or not window_start <= now < window_end):
            continue
        transaction = {
            "kind": MAINLINE_CLEAR_KIND,
            "target_id": stage_id,
            "items": [],
            "timestamp": now,
            "request": {
                "activity_id": activity_id,
                "battle_id": battle["request"]["battle_id"],
                "window_start": window_start,
                "window_end": window_end,
            },
        }
        validate_mainline_pair(battle, transaction)
        result.append(transaction)
    return result


def _task_rewards(task_ids: list[int]) -> list[dict]:
    totals = Counter()
    for task_id in task_ids:
        for item_id, amount in rules.TASK_ROWS[task_id].get("reward", []):
            totals[item_id] += amount
    return [{"id": item_id, "num": amount} for item_id, amount in sorted(totals.items())]


def make_transaction_for_plan(command, request, now, plan, settings):
    owner = plan._sqlite_runtime.role_state['gear_projectors'].get(REPLAY_KEY)
    row = owner._provider['activities'].get(str(request.get('activity_id'))) if owner else None
    if row is None:
        return None
    return make_transaction(command, request, now, row)


def make_transaction(command: int, request: dict, now: int, state: dict) -> dict | None:
    if command == 76152:
        return make_select_transaction(request.get("activity_id"), request.get("up_select"), now)
    if command != 76154:
        return None
    aid, times = request.get("activity_id"), request.get("times")
    task_ids = request.get("assignment_id_list")
    if (type(aid) is not int or aid not in rules.CATALOG or not _uint(times)
            or type(task_ids) is not list or len(task_ids) > 128
            or any(type(task_id) is not int for task_id in task_ids)
            or len(task_ids) != len(set(task_ids))):
        return None
    allowed = rules.TASKS_BY_ACTIVITY.get(rules.CATALOG[aid]["task_activity_id"], {})
    if any(task_id not in allowed for task_id in task_ids):
        return None
    items = _task_rewards(task_ids)
    if times:
        stage = next(row for row in rules.CATALOG[aid]["stages"].values() if row["mode"] == 2)
        ticket, per_claim = stage["cost"]
        totals = Counter({row["id"]: row["num"] for row in items})
        totals[ticket] += per_claim * times
        items = [{"id": item_id, "num": amount} for item_id, amount in sorted(totals.items())]
    tx = {"kind": "pt_scroll_ticket_claim", "target_id": aid, "items": items,
          "timestamp": now, "request": {"activity_id": aid, "times": times,
          "task_ids": list(task_ids),"window_end":state['window_end'],"claimed_clears":state['claimed_clears']}}
    validate_intent(tx)
    return tx


def supplemental_transactions(command: int, request: dict, transaction: dict,
                              values: dict, now: int) -> list[dict]:
    """Route fixed temporary assignment rewards through the shared expiry owner."""
    if command != 76154:
        return []
    timed = rules.timed_material_rows([transaction["items"]],
        values.get(11001, {}).get("activity_list", []), now, request["activity_id"])
    if not timed:
        return []
    from v5_server.business import h08_item_use
    extra = h08_item_use.make_timed_material_transaction(timed, now)
    if extra is None:
        raise ValueError("pt-scroll-task-timed-grant-invalid")
    return [extra]


def validate_response(command: int, request: dict, response: dict) -> bool:
    return type(response) is dict and response.get("result") == 0


def make_battle_transaction(activity_id: int, dest: int, battle_id: int, now: int,
                            *, times: int, heroes: list[int], mode: int,
                            elapsed_ms: int, dead_count: int, up_select: int = 0,
                            reserve=None,
                            first_clear: bool = False,
                            activity_verified: bool = False) -> dict:
    seed = secrets.token_hex(16)
    stage = rules.CATALOG[activity_id]["stages"][str(dest)]
    rotation = rules.rotation(activity_id, now)
    if mode == 2:
        suit = up_select if up_select in rotation["suits"] else rotation["suits"][0]
        if not suit:
            _fail("suit-unavailable")
    else:
        suit = 0
    groups = _resolved_groups(activity_id, dest, times, seed, mode, suit, first_clear)
    items = [row for group in groups for row in group
             if row["id"] not in rules.TIMED_ITEM_ACTIVITY]
    from v5_server.business.h08_item_grants import equipment_reward_count
    expected_uid_count = equipment_reward_count(items)
    equipment_uids = reserve(expected_uid_count) if expected_uid_count else []
    if len(equipment_uids) != expected_uid_count:
        _fail("equipment-reservation-invalid")
    tx = {"kind": "pt_scroll_battle", "target_id": rules.STAGE_DESTS[dest][1]["stage_id"],
          "items": items, "timestamp": now,
          "request": {"activity_id": activity_id, "battle_id": battle_id,
              "battle_times": times, "hero_ids": list(heroes), "dest": dest,
              "stage_type": 61, "mode": mode, "suit": suit, "rng_seed": seed,
              "equipment_uids": equipment_uids, "elapsed_ms": elapsed_ms,
              "dead_count": dead_count, "drop_groups": groups, "first_clear": first_clear,
              "activity_verified": activity_verified}}
    validate_intent(tx)
    return tx


def allowed_targets(values: object) -> dict[str, set[int]]:
    if type(values) is not dict or type(values.get(11001)) is not dict:
        return {kind: set() for kind in TRANSACTION_KINDS}
    return {
        "pt_scroll_select": set(rules.CATALOG),
        "pt_scroll_battle": set(rules.STAGE_IDS),
        "pt_scroll_ticket_claim": set(rules.CATALOG),
        "pt_scroll_login": set(rules.CATALOG),
        MAINLINE_CLEAR_KIND: set(MAINLINE_TASK_STAGE_IDS),
    }


def seed_context(records, activities, mainline_clears=()):
    """Keep source activity dates and all native per-activity frames during replay."""
    return {
        "activities": activities,
        "mainline_clears": list(mainline_clears),
        "states": [r["values"] for r in records if r["command"] == PROVIDER_COMMAND],
        "tasks": [task for r in records if r["command"] == 28001
                  for task in r["values"].get("assignment_list", ()) if task["id"] in rules.TASK_ROWS],
    }


def with_mainline_clear_context(values, store, now, before_seq):
    """Attach active-window legacy clears only for PT role projections."""
    if type(values) is not dict or type(now) is not int:
        return values
    context = values.get(SEED_KEY)
    if type(context) is not dict:
        return values
    activities = values.get(11001)
    if type(activities) is not dict or type(activities.get('activity_list')) is not list:
        return values
    recovered = []
    for activity in activities['activity_list']:
        aid = activity.get('activity_id') if type(activity) is dict else None
        if (type(aid) is not int or aid not in rules.CATALOG
                or not rules.is_open({11001: {'activity_list': [activity]}}, aid, now)):
            continue
        stages = mainline_task_stages(aid)
        start, end = activity.get('start_time'), activity.get('stop_time')
        if not stages or not _uint(start) or not _uint(end, positive=True) or start >= end:
            continue
        cleared = store.query_mainline_clear_stages(
            stages, start, end, observed_at=now, before_seq=before_seq)
        if cleared:
            recovered.append({'activity_id': aid, 'window_start': start,
                              'window_end': end, 'stage_ids': cleared})
    result = dict(values)
    result[SEED_KEY] = dict(context, mainline_clears=recovered)
    return result


def _recover_mainline_progress(state, activity_id, window, context):
    if type(window) is not dict:
        return
    start, end = window.get('start_time'), window.get('stop_time')
    if not _uint(start) or not _uint(end, positive=True) or start >= end:
        return
    matching = next((row for row in context.get('mainline_clears', ())
                     if type(row) is dict and row.get('activity_id') == activity_id
                     and row.get('window_start') == start and row.get('window_end') == end), None)
    if matching is None or type(matching.get('stage_ids')) is not list:
        return
    row = _window_row(state, activity_id, end)
    for stage_id in matching['stage_ids']:
        task_ids = _MAINLINE_TASKS_BY_STAGE.get(stage_id, {}).get(activity_id, ())
        for task_id in task_ids:
            task = rules.TASK_ROWS[task_id]
            row['task_progress'][task_id] = max(
                row['task_progress'].get(task_id, 0), task['need'])


class Projector:
    PROVIDER_COMMAND = PROVIDER_COMMAND

    def __init__(self, values: object):
        raw = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        self._provider = _validated_state(raw) if type(raw) is dict and 'activities' in raw else _empty_state()
        context = values.get(SEED_KEY, {}) if type(values) is dict else {}
        native = [] if type(raw) is dict and 'activities' in raw else context.get('states', [raw])
        for raw in native:
            if type(raw) is not dict or raw.get('activity_id') not in rules.CATALOG:
                continue
            aid = raw['activity_id']
            row = _row(self._provider,aid)
            row.update(pool_id=raw.get('index',0),up_select=raw.get('up_select',0),
                       clear_times=raw.get('clear_times',0),clear_stage_list=list(raw.get('clear_stage_list',[])))
            observed = next((r for r in context.get('activities', values.get(11001,{})).get('activity_list',[]) if r['activity_id']==aid),None)
            if observed:
                row['window_end'] = observed['stop_time']
            tasks = rules.TASKS_BY_ACTIVITY.get(rules.CATALOG[aid]['task_activity_id'],{})
            for data in context.get('tasks', values.get(28001,{}).get('assignment_list',[])):
                if data['id'] in tasks and data.get('expired_timestamp') == row['window_end']:
                    row['task_progress'][data['id']] = min(data['progress'], tasks[data['id']]['need'])
                    if data['complete_flag'] and data['id'] not in row['claimed_task_ids']:
                        row['claimed_task_ids'].append(data['id'])
        self._provider_updates = {}
        self._response = {"result": 0}

    @property
    def response(self):
        return deepcopy(self._response)

    def discard_provider_updates(self):
        self._provider_updates = {}

    def preview(self, transaction, own, values, *, shared=False):
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-invalid")
        request = transaction["request"]
        now, aid = transaction["timestamp"], request.get("activity_id")
        kind = transaction["kind"]
        captured = values.get(SEED_KEY, {}).get('activities', values.get(11001, {}))
        activities = rules.activity_overlay(captured, now)
        if kind != MAINLINE_CLEAR_KIND and not rules.is_open({11001:activities}, aid, now):
            _fail("activity-closed")
        state = deepcopy(self._provider)
        context = values.get(SEED_KEY, {})
        active_window = next((row for row in activities.get('activity_list', [])
                              if type(row) is dict and row.get('activity_id') == aid
                              and row.get('start_time', 0) <= now < row.get('stop_time', 0)), None)
        if kind != MAINLINE_CLEAR_KIND:
            _recover_mainline_progress(state, aid, active_window, context)
        result = _row(state, aid)
        costs, refunds, candidate = {}, {}, own if shared else deepcopy(own)
        updates, response = {}, {"result": 0}
        if kind == "pt_scroll_select":
            result["pool_id"], result["up_select"] = request["pool_id"], request["up_select"]
        elif kind == "pt_scroll_login":
            end = request['window_end']
            if not any(r['activity_id'] == aid and r['stop_time'] == end for r in activities['activity_list']):
                _fail('login-window-invalid')
            result = _window_row(state, aid, end)
            if result['day'] != request['day']:
                daily = {i for i in rules.TASKS_BY_ACTIVITY.get(rules.CATALOG[aid]['task_activity_id'],{})
                         if result['day'] and rules.TASK_ROWS[i]['type'] == 3001}
                result['claimed_task_ids'] = [i for i in result['claimed_task_ids'] if i not in daily]
                result['task_progress'] = {i:p for i,p in result['task_progress'].items() if i not in daily}
                result['day'] = request['day']
                for task_id, amount in rules.task_events(transaction).items():
                    task_row = rules.TASK_ROWS[task_id]
                    current = result["task_progress"].get(task_id, 0)
                    result["task_progress"][task_id] = min(task_row["need"], current + amount)
        elif kind == MAINLINE_CLEAR_KIND:
            result = _window_row(state, aid, request["window_end"])
            for task_id in _MAINLINE_TASKS_BY_STAGE[transaction["target_id"]][aid]:
                task = rules.TASK_ROWS[task_id]
                current = result["task_progress"].get(task_id, 0)
                result["task_progress"][task_id] = min(task["need"], current + 1)
        elif kind == "pt_scroll_battle":
            if request["mode"] == 1:
                if result["clear_times"] > _MAX - request["battle_times"]:
                    _fail("clear-overflow")
                result["clear_times"] += request["battle_times"]
            stage = rules.CATALOG[aid]["stages"][str(request["dest"])]
            stage_id = stage["stage_id"]
            first_clear = stage_id not in result["clear_stage_list"]
            if stage_id not in result["clear_stage_list"]:
                result["clear_stage_list"].append(stage_id)
                result["clear_stage_list"].sort()
            cost_id, cost_num = stage["cost"]
            if cost_id not in rules.TIMED_ITEM_ACTIVITY:
                costs[cost_id] = cost_num * request["battle_times"]
            grant_result = None
            if transaction["items"]:
                from v5_server.business.h08_item_grants import grant_rewards
                grant_result = grant_rewards(candidate, values, transaction["items"], now,
                                             equipment_uids=request["equipment_uids"],
                                             share_unchanged_own=shared)
                candidate = grant_result.own
                updates.update(grant_result.provider_updates)
                refunds.update(grant_result.wallet_rewards)
                response["reward_list"] = [dict(id=item, num=count)
                    for item, count in sorted(grant_result.wallet_rewards.items())]
            response["drop_groups"] = deepcopy(request["drop_groups"])
            # transaction proof and projection use the same first-clear view.
            if request["first_clear"] != first_clear:
                _fail("first-clear-proof-invalid")
            for task_id, amount in rules.task_events(transaction).items():
                task = rules.TASK_ROWS[task_id]
                current = result["task_progress"].get(task_id, 0)
                result["task_progress"][task_id] = min(task["need"], current + amount)
        elif kind == "pt_scroll_ticket_claim":
            if request['window_end'] != result['window_end'] or request['claimed_clears'] != result['claimed_clears']:
                _fail('claim-version-invalid')
            matching_windows = [row for row in activities.get('activity_list', [])
                                if type(row) is dict and row.get('activity_id') == aid]
            if (len(matching_windows) != 1
                    or matching_windows[0].get('stop_time') != result['window_end']):
                _fail('claim-window-invalid')
            spend = request["times"] * 2
            if spend > result["clear_times"]:
                _fail("ticket-count-invalid")
            if request["times"] != result["clear_times"] // 2:
                _fail("ticket-count-must-claim-all")
            for task_id in request["task_ids"]:
                task_row = rules.TASK_ROWS[task_id]
                if (task_id in result["claimed_task_ids"]
                        or result["task_progress"].get(task_id, 0) < task_row["need"]):
                    _fail("task-not-claimable")
                result["claimed_task_ids"].append(task_id)
            result["claimed_task_ids"].sort()
            result["clear_times"] -= spend
            result["claimed_clears"] += spend
            if transaction["items"]:
                from v5_server.business.h08_item_grants import grant_rewards
                temporary = set(rules.TIMED_ITEM_ACTIVITY)
                permanent = [row for row in transaction["items"] if row["id"] not in temporary]
                if permanent:
                    grant_result = grant_rewards(candidate, values, permanent, now,
                                                 share_unchanged_own=shared)
                    candidate = grant_result.own
                    updates.update(grant_result.provider_updates)
                    refunds.update(grant_result.wallet_rewards)
                timed = rules.timed_material_rows([transaction["items"]],
                    activities.get("activity_list", []), now, aid)
                response["reward_list"] = ([dict(id=item, num=count)
                    for item, count in sorted(refunds.items())] +
                    [dict(id=row["id"], num=row["num"], time_valid=row["time_valid"])
                     for row in timed])
        trial = deepcopy(self)
        trial._provider = state
        trial._provider_updates = updates
        trial._response = response
        return trial, candidate, costs, refunds

    def apply(self, transaction, own, values, balances, sources):
        if type(balances) is not dict or type(sources) is not dict or balances is sources:
            _fail("inventory-invalid")
        trial, candidate, costs, refunds = self.preview(transaction, own, values, shared=True)
        next_balances, next_sources = dict(balances), dict(sources)
        for item_id, amount in costs.items():
            if (not _uint(next_balances.get(item_id)) or next_balances[item_id] < amount
                    or item_id not in next_sources):
                _fail("cost-insufficient")
            next_balances[item_id] -= amount
        for item_id, amount in refunds.items():
            source = 15009 if item_id in (1, 2, 4) else 17009
            old = next_balances.get(item_id, 0)
            if not _uint(old) or old > _MAX - amount:
                _fail("balance-overflow")
            next_balances[item_id] = old + amount
            next_sources[item_id] = source
        self.__dict__.update(trial.__dict__)
        if candidate is not own:
            own.clear(); own.update(candidate)
        balances.clear(); balances.update(next_balances)
        sources.clear(); sources.update(next_sources)
        return [{"id": ident, "num": amount} for ident, amount in sorted(refunds.items())]

    def render_into(self, values: object):
        if type(values) is not dict:
            _fail("render-invalid")
        values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values


def login_frames(provider: object, activities: object, now: int, encode) -> list[tuple[int, str, dict]]:
    if type(activities) is not list:
        return []
    state = _validated_state(provider) if provider is not None else _empty_state()
    frames = []
    for entry in activities:
        aid = entry.get("activity_id") if type(entry) is dict else None
        if type(aid) is not int or aid not in rules.CATALOG or not rules.is_open({11001: {"activity_list": [entry]}}, aid, now):
            continue
        row = state["activities"].get(str(aid), {"activity_id": aid, "pool_id": 0,
            "up_select": 0, "clear_times": 0, "clear_stage_list": []})
        rot = rules.rotation(aid, now)
        frames.append((76151, "p76_pb.sc_76151", {"activity_id": aid,
            "index": rot["id"], "buff_id": rot["default_buff"],
            "up_select": row["up_select"] if row["pool_id"] == rot["id"] else 0,
            "clear_times": row["clear_times"], "clear_stage_list": list(row["clear_stage_list"])}))
    return frames


def task_rows(state, aid):
    row = state['activities'].get(str(aid))
    if row is None:
        return []
    catalog = rules.TASKS_BY_ACTIVITY.get(rules.CATALOG[aid]['task_activity_id'],{})
    return [dict(id=i,progress=row['task_progress'].get(i,0),complete_flag=int(i in row['claimed_task_ids']),
                 expired_timestamp=row['window_end']) for i in sorted(catalog)]


def state_notifications(before, after, aid, activities, now):
    own_activity = [row for row in activities if row['activity_id'] == aid]
    notices = login_frames(after, own_activity, now, None)
    old = {r['id']: r for r in task_rows(before or _empty_state(), aid)}
    progress = [r for r in task_rows(after, aid) if r != old.get(r['id'])]
    if progress:
        notices.append((28007, 'p28_pb.sc_28007', {'progress_list': progress}))
    return notices


def material_notifications(plan, transactions, own, values):
    from . import h08_item_use
    owner = plan._sqlite_runtime.role_state['gear_projectors'].get(h08_item_use.REPLAY_KEY)
    changed = {}
    for transaction in transactions:
        if owner is None:
            owner = h08_item_use.Projector(values)
        owner, _, _, _ = owner.preview(transaction, own, values, shared=True)
        for _, _, fields in owner._notifications:
            for item in fields['normal_items']:
                changed[(item['id'], item['time_valid'])] = item
    return [(17023, 'p17_pb.sc_17023', {'normal_items': list(changed.values())})] if changed else []


__all__ = ["PROVIDER_COMMAND", "REPLAY_KEY", "RPC_SPECS", "RULES_DOCUMENT", "RULES_SHA256",
           "MAINLINE_CLEAR_KIND", "MAINLINE_TASK_STAGE_IDS", "TASK_TRANSACTION_KINDS",
           "TRANSACTION_KINDS", "Projector", "allowed_targets", "mainline_task_stages",
           "login_frames", "make_battle_transaction", "make_select_transaction", "make_transaction",
           "make_login_transaction", "make_mainline_transactions", "task_progress", "validate_mainline_pair",
           "validate_mainline_chain", "validate_mainline_predecessors", "validate_response",
           "validate_intent"]

task_progress = rules.task_events
