"""Kadas race state rules, pinned to the APC 5.0.5 contract."""
from copy import deepcopy
from hashlib import sha256
import json
import uuid

from v5_server.business.h09_kadas_data import CONTRACT as CFG, MOUNTS, CONTRACT_SHA256, MOUNTS_SHA256
ACTIVITY = CFG["activity_id"]
PARENT_ACTIVITY = CFG["parent_activity"]
LIMITED_ACTIVITIES = frozenset(CFG["limited_activities"])
LIMITED_TASKS = frozenset(CFG["limited_tasks"])
STAGES = {int(key): value for key, value in CFG["stages"].items()}
BODIES = {int(key): value for key, value in CFG["bodies"].items()}
OPTIONS = {int(key): value for key, value in CFG["options"].items()}
DEFAULT_BODY = min((ident for ident, row in BODIES.items() if row["is_unlocked"] != 1),
                   key=lambda ident: BODIES[ident]["sort"])
DEFAULT_OPTIONS = [ident for ident, row in OPTIONS.items() if row["is_unlocked"] != 1]
MAX_UINT32 = (1 << 32) - 1
MAX_UINT64 = (1 << 64) - 1
RULES_SOURCE_SHA256 = CONTRACT_SHA256
MOUNTS_SOURCE_SHA256 = MOUNTS_SHA256


class KadasError(ValueError):
    pass


def _fail(code):
    raise KadasError("kadas-" + code)


def _uint(value, label, maximum=MAX_UINT32):
    if type(value) is not int or not 0 <= value <= maximum:
        _fail(label)
    return value


def _save_id(value):
    if type(value) is not str:
        _fail("save-id-invalid")
    try:
        parsed = uuid.UUID(value)
    except (ValueError, AttributeError):
        _fail("save-id-invalid")
    if str(parsed) != value.lower():
        _fail("save-id-invalid")
    return value


def _checked_state_tree(value):
    active = set()

    def walk(node, depth):
        if depth > 32:
            _fail("state-depth")
        if type(node) in (type(None), bool, int, str):
            return
        if type(node) not in (dict, list):
            _fail("state-shape")
        marker = id(node)
        if marker in active:
            _fail("state-cycle")
        active.add(marker)
        try:
            if type(node) is list:
                for item in node:
                    walk(item, depth + 1)
            else:
                for key, item in node.items():
                    if type(key) is not str:
                        _fail("state-key")
                    walk(item, depth + 1)
        finally:
            active.remove(marker)

    walk(value, 0)
    try:
        encoded = json.dumps(value, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii")
    except (TypeError, ValueError, RecursionError):
        _fail("state-shape")
    if len(encoded) > 131072:
        _fail("state-size")


def unlocked(missions):
    bodies = {ident for ident, row in BODIES.items() if row["is_unlocked"] != 1}
    options = set(DEFAULT_OPTIONS)
    for stage in missions:
        config = STAGES.get(stage)
        if config is None:
            continue
        for kind, item in config["rewards"]:
            (bodies if kind == 3 else options).add(item)
    return bodies, options


def _safe_build(body, parts, unlocked_options):
    if type(body) is not int or body not in BODIES:
        return None
    if type(parts) is not list:
        _fail("tank-build-invalid")
    info = BODIES[body]
    accepted = [item for item in parts if type(item) is int and item in unlocked_options]
    return [item for kind, slot in ((1, "weapon_slots"), (2, "equip_slots"))
            for item in [item for item in accepted if OPTIONS[item]["item_type"] == kind][:info[slot]]]


def _base_stats(legacy_task_progress):
    points = 0
    kills = {}
    if type(legacy_task_progress) is not dict:
        _fail("legacy-task-progress-invalid")
    from v5_server.business.h09_kadas_task_rules import TASKS
    for task_id, entry in legacy_task_progress.items():
        if type(task_id) is not int or task_id not in TASKS:
            continue
        progress = entry if type(entry) is int else entry.get("progress") if type(entry) is dict else None
        if type(progress) is not int or progress < 0:
            continue
        row = TASKS[task_id]
        if row["condition"] == 423006:
            points = max(points, progress)
        elif row["condition"] == 423004 and len(row["additional_parameter"]) == 1:
            ident = str(row["additional_parameter"][0])
            kills[ident] = max(kills.get(ident, 0), progress)
    return {"points": points, "kills": kills}


def fresh_state(save_id, now=1):
    ts = _uint(now, "now-invalid", MAX_UINT64)
    return {
        "version": 1,
        "save_id": _save_id(save_id),
        "activity_id": ACTIVITY,
        "tank_id": DEFAULT_BODY,
        "mission_list": [],
        "tank_info": {str(DEFAULT_BODY): list(DEFAULT_OPTIONS)},
        "round": 0,
        "max_score": -1,
        "points": 0,
        "report_sequence": 0,
        "kills": {},
        "last_time": ts,
    }


def adopt_state(save_id, provider, now, *, legacy_task_progress=None):
    _save_id(save_id)
    _uint(now, "now-invalid", MAX_UINT64)
    if type(provider) is not dict:
        _fail("provider-invalid")
    activity = provider.get("activity_id", ACTIVITY)
    if type(activity) is not int or activity != ACTIVITY:
        _fail("activity-mismatch")
    raw_missions = provider.get("mission_list", [])
    if type(raw_missions) is not list:
        _fail("mission-list-invalid")
    missions = sorted({stage for stage in raw_missions if type(stage) is int and stage in STAGES})
    unlocked_bodies, unlocked_options = unlocked(missions)
    raw_builds = provider.get("tank_info", [])
    if type(raw_builds) is not list:
        _fail("tank-info-invalid")
    builds = {}
    for entry in raw_builds:
        if type(entry) is not dict:
            _fail("tank-build-invalid")
        body = entry.get("tank_id")
        if type(body) is not int or body not in unlocked_bodies:
            continue
        parts = _safe_build(body, entry.get("weapon_list", []), unlocked_options)
        builds[str(body)] = parts
    tank_id = provider.get("tank_id", DEFAULT_BODY)
    if type(tank_id) is not int or tank_id not in unlocked_bodies:
        tank_id = DEFAULT_BODY
    builds.setdefault(str(tank_id), list(DEFAULT_OPTIONS))
    challenge = provider.get("challenge_stage_info", {})
    if challenge is None:
        challenge = {}
    if type(challenge) is not dict:
        _fail("challenge-info-invalid")
    round_num = challenge.get("round", 0)
    max_score = challenge.get("max_score", -1)
    if type(round_num) is not int:
        round_num = 0
    if type(max_score) is not int:
        max_score = -1
    stats = _base_stats(legacy_task_progress or {})
    return {
        "version": 1,
        "save_id": save_id,
        "activity_id": ACTIVITY,
        "tank_id": tank_id,
        "mission_list": missions,
        "tank_info": builds,
        "round": max(0, round_num),
        "max_score": max(-1, min(0x7FFFFFFF, max_score)),
        "points": stats["points"],
        "report_sequence": 0,
        "kills": stats["kills"],
        "last_time": _uint(now, "now-invalid", MAX_UINT64),
    }


def validate_state(state):
    fields = {"version", "save_id", "activity_id", "tank_id", "mission_list", "tank_info",
              "round", "max_score", "points", "report_sequence", "kills", "last_time"}
    if type(state) is not dict or set(state) != fields:
        _fail("state-invalid")
    _checked_state_tree(state)
    if state["version"] != 1 or type(state["version"]) is not int:
        _fail("state-version")
    _save_id(state["save_id"])
    if type(state["activity_id"]) is not int or state["activity_id"] != ACTIVITY:
        _fail("activity-mismatch")
    _uint(state["tank_id"], "tank-id-invalid")
    if state["tank_id"] not in BODIES:
        _fail("tank-id-invalid")
    if type(state["mission_list"]) is not list or len(state["mission_list"]) > len(STAGES):
        _fail("mission-list-invalid")
    if state["mission_list"] != sorted(set(state["mission_list"])) or any(
            type(stage) is not int or stage not in STAGES for stage in state["mission_list"]):
        _fail("mission-list-invalid")
    bodies, options = unlocked(state["mission_list"])
    if type(state["tank_info"]) is not dict or len(state["tank_info"]) > len(BODIES):
        _fail("tank-info-invalid")
    for body_key, parts in state["tank_info"].items():
        if type(body_key) is not str or not body_key.isdigit():
            _fail("tank-info-invalid")
        body = int(body_key)
        if body not in bodies or type(parts) is not list:
            _fail("tank-info-invalid")
        mount = BODIES[body]
        if (sum(OPTIONS.get(item, {}).get("item_type") == 1 for item in parts) > mount["weapon_slots"]
                or sum(OPTIONS.get(item, {}).get("item_type") == 2 for item in parts) > mount["equip_slots"]
                or any(type(item) is not int or item not in options for item in parts)):
            _fail("tank-build-invalid")
    if state["tank_id"] not in bodies or str(state["tank_id"]) not in state["tank_info"]:
        _fail("selected-tank-invalid")
    if type(state["round"]) is not int or state["round"] < 0:
        _fail("round-invalid")
    if type(state["max_score"]) is not int or not -1 <= state["max_score"] <= 0x7FFFFFFF:
        _fail("score-invalid")
    _uint(state["points"], "points-invalid", MAX_UINT64)
    _uint(state["report_sequence"], "report-sequence-invalid", MAX_UINT64)
    if type(state["kills"]) is not dict or len(state["kills"]) > len(OPTIONS):
        _fail("kills-invalid")
    for key, value in state["kills"].items():
        if type(key) is not str or not key.isdigit() or int(key) not in OPTIONS or OPTIONS[int(key)]["item_type"] != 1:
            _fail("kills-invalid")
        _uint(value, "kills-invalid", MAX_UINT64)
    _uint(state["last_time"], "last-time-invalid", MAX_UINT64)
    return deepcopy(state)


def render(state):
    state = validate_state(state)
    return {
        "activity_id": ACTIVITY,
        "tank_id": state["tank_id"],
        "mission_list": list(state["mission_list"]),
        "tank_info": [{"tank_id": int(body), "weapon_list": list(parts)}
                      for body, parts in sorted(state["tank_info"].items(), key=lambda item: int(item[0]))],
        "challenge_stage_info": {"round": state["round"], "max_score": state["max_score"]},
    }


def _intent_fields(intent):
    if type(intent) is not dict or type(intent.get("action")) is not str:
        _fail("intent-invalid")
    action = intent["action"]
    if action == "settle":
        required = {"action", "save_id", "activity_id", "stage_id", "result", "round", "score", "kill_num"}
        if set(intent) != required:
            _fail("intent-invalid")
        _save_id(intent["save_id"])
        if type(intent["activity_id"]) is not int or intent["activity_id"] != ACTIVITY:
            _fail("activity-mismatch")
        _uint(intent["stage_id"], "stage-id-invalid")
        if intent["stage_id"] not in STAGES:
            _fail("stage-id-invalid")
        if type(intent["result"]) is not int or intent["result"] not in (0, 1):
            _fail("result-invalid")
        for key in ("round", "score", "kill_num"):
            _uint(intent[key], key + "-invalid")
        if STAGES[intent["stage_id"]]["mode_type"] == 4 and intent["score"] > 0x7FFFFFFF:
            _fail("challenge-score-overflow")
        return action
    if action == "modify":
        required = {"action", "save_id", "activity_id", "tank_id", "weapon_list"}
        if set(intent) != required:
            _fail("intent-invalid")
        _save_id(intent["save_id"])
        if type(intent["activity_id"]) is not int or intent["activity_id"] != ACTIVITY:
            _fail("activity-mismatch")
        _uint(intent["tank_id"], "tank-id-invalid")
        if intent["tank_id"] not in BODIES or type(intent["weapon_list"]) is not list:
            _fail("tank-build-invalid")
        if len(intent["weapon_list"]) > 16 or any(type(item) is not int or item not in OPTIONS for item in intent["weapon_list"]):
            _fail("weapon-list-invalid")
        return action
    _fail("intent-action-invalid")


def apply_intent(before, intent, now):
    state = validate_state(before)
    action = _intent_fields(intent)
    ts = _uint(now, "now-invalid", MAX_UINT64)
    if intent["save_id"] != state["save_id"]:
        _fail("save-mismatch")
    after = deepcopy(state)
    if action == "settle":
        if after["report_sequence"] >= MAX_UINT64:
            _fail("report-sequence-overflow")
        after["report_sequence"] += 1
        stage = intent["stage_id"]
        stage_cfg = STAGES[stage]
        missions = set(after["mission_list"])
        if stage_cfg["pre_stage"] and stage_cfg["pre_stage"] not in missions:
            _fail("prerequisite-missing")
        if stage_cfg["mode_type"] == 4 and any(
                config["mode_type"] == 1 and ident not in missions
                for ident, config in STAGES.items()):
            _fail("challenge-locked")
        if intent["result"] == 0 and stage not in missions:
            after["mission_list"].append(stage)
            after["mission_list"].sort()
        if stage_cfg["mode_type"] == 4:
            after["round"] = max(after["round"], intent["round"])
            after["max_score"] = max(after["max_score"], intent["score"])
            total = after["points"] + intent["score"]
            if total > MAX_UINT64:
                _fail("points-overflow")
            after["points"] = total
        if stage_cfg["mode_type"] != 5 and intent["kill_num"]:
            selected = set(after["tank_info"][str(after["tank_id"])])
            for option in set(selected):
                if OPTIONS[option]["item_type"] != 1:
                    continue
                key = str(option)
                total = after["kills"].get(key, 0) + intent["kill_num"]
                if total > MAX_UINT64:
                    _fail("kills-overflow")
                after["kills"][key] = total
        after["last_time"] = ts
    else:
        body = intent["tank_id"]
        bodies, options = unlocked(after["mission_list"])
        parts = intent["weapon_list"]
        if body not in bodies or any(item not in options for item in parts):
            _fail("tank-or-option-locked")
        if (sum(OPTIONS[item]["item_type"] == 1 for item in parts) > BODIES[body]["weapon_slots"]
                or sum(OPTIONS[item]["item_type"] == 2 for item in parts) > BODIES[body]["equip_slots"]):
            _fail("mount-overflow")
        if sum(OPTIONS[item]["cost"] for item in parts) > BODIES[body]["cost"]:
            _fail("load-overflow")
        ordered = [item for kind in (1, 2) for item in parts if OPTIONS[item]["item_type"] == kind]
        after["tank_info"][str(body)] = ordered
        after["tank_id"] = body
        after["last_time"] = ts
    after = validate_state(after)
    effects = {
        "action": action,
        "provider": render(after),
        "provider_notification": action == "settle",
        "changed": state != after,
        "stage_cleared": intent["stage_id"] if action == "settle" and intent["result"] == 0 else None,
        "challenge_score": intent["score"] if action == "settle" and STAGES[intent["stage_id"]]["mode_type"] == 4 else None,
        "kills": intent["kill_num"] if action == "settle" else 0,
    }
    return after, effects


def validate_transition_request(transaction, proof, after_projector):
    from v5_server.business.h09_sqlite_store import canonical
    from v5_server.business.h09_kadas_projector import Projector
    if (type(proof) is not dict
            or set(proof) != {"transaction", "before_projector", "after_projector", "values"}
            or canonical(proof.get("transaction")) != canonical(transaction)
            or type(proof.get("before_projector")) is not Projector
            or type(after_projector) is not Projector
            or proof.get("after_projector") is not after_projector
            or type(proof.get("values")) is not dict):
        _fail("transition-proof-invalid")
    intent = transaction.get("request", {}).get("intent") if type(transaction) is dict else None
    _intent_fields(intent)
    try:
        expected, balances, sources = proof["before_projector"].preview(
            transaction, {}, proof["values"], {}, {})
    except (KeyError, TypeError, ValueError, AttributeError):
        _fail("transition-proof-invalid")
    if (canonical(expected.__dict__) != canonical(after_projector.__dict__)
            or balances != {} or sources != {}):
        _fail("transition-state-invalid")
    return expected
