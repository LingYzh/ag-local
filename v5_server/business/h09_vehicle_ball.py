"""Pure VehicleBall progression engine for activity 4243101."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from uuid import UUID

from v5_server.business import h09_vehicle_ball_rules as rules

STATE_VERSION = 1
POLICY_VERSION = 1
UINT32_MAX = 0xFFFFFFFF
UINT64_MAX = 0xFFFFFFFFFFFFFFFF

ACTION_SETTLE = "settle"
ACTION_SELECT = "select_vehicle"
ACTION_UNLOCK_BUFF = "unlock_buff"
ACTION_CLAIM_BUFF = "claim_buff"
ACTIONS = frozenset({ACTION_SETTLE, ACTION_SELECT, ACTION_UNLOCK_BUFF, ACTION_CLAIM_BUFF})
_STATE_FIELDS = frozenset({"version", "save_id", "activity_id", "revision", "play_sequence",
    "last_time", "stages", "using_vehicle", "unlock_buffs", "kills", "merges",
    "legacy_statistics_known"})
_EVENT_FIELDS = frozenset({"policy", "ruleset_sha256", "schema_sha256", "save_id",
    "state_sha256", "revision", "play_sequence", "timestamp", "action", "body"})
_ACTION_FIELDS = {
    ACTION_SETTLE: frozenset({"activity_id", "stage_id", "kv_list", "buffs", "is_pass"}),
    ACTION_SELECT: frozenset({"activity_id", "vehicle"}),
    ACTION_UNLOCK_BUFF: frozenset({"activity_id", "buff_id"}),
    ACTION_CLAIM_BUFF: frozenset({"activity_id", "buff_id"}),
}


class VehicleBallError(ValueError):
    pass


def _fail(code: str) -> None:
    raise VehicleBallError("vehicle-ball-" + code)


def _uint(value, maximum=UINT32_MAX, *, positive=False) -> int:
    if type(value) is not int or (value <= 0 if positive else value < 0) or value > maximum:
        _fail("invalid-integer")
    return value


def _save_id(value) -> str:
    if type(value) is not str:
        _fail("save-id-invalid")
    try:
        parsed = UUID(value)
    except (ValueError, AttributeError):
        _fail("save-id-invalid")
    if parsed.version != 4 or str(parsed) != value:
        _fail("save-id-invalid")
    return value


def canonical_json(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False).encode("ascii")


def state_sha256(state: dict) -> str:
    return sha256(canonical_json(state)).hexdigest()


def _strict_id_list(values, allowed, label):
    if type(values) is not list or len(values) > len(allowed):
        _fail(label + "-invalid")
    out, seen = [], set()
    for item in values:
        ident = _uint(item, positive=True)
        if ident not in allowed or ident in seen:
            _fail(label + "-invalid")
        seen.add(ident)
        out.append(ident)
    return sorted(out)


def validate_state(state: dict) -> dict:
    if type(state) is not dict or set(state) != _STATE_FIELDS:
        _fail("state-invalid")
    if type(state["version"]) is not int or state["version"] != STATE_VERSION:
        _fail("state-version-invalid")
    _save_id(state["save_id"])
    if type(state["activity_id"]) is not int or state["activity_id"] != rules.ACTIVITY_ID:
        _fail("state-activity-invalid")
    _uint(state["revision"], UINT64_MAX)
    _uint(state["play_sequence"], UINT64_MAX)
    _uint(state["last_time"], UINT64_MAX, positive=True)
    if type(state["legacy_statistics_known"]) is not bool:
        _fail("state-statistics-invalid")
    stages = _strict_id_list(state["stages"], frozenset(rules.STAGES), "state-stages")
    for stage in stages:
        index = rules.STAGE_IDS.index(stage)
        if any(required not in stages for required in rules.STAGE_IDS[:index]):
            _fail("state-stage-chain-invalid")
    vehicle = _uint(state["using_vehicle"], positive=True)
    if vehicle not in rules.PLAYABLE_VEHICLE_IDS:
        _fail("state-vehicle-invalid")
    required_stage = rules.VEHICLES[vehicle]["unlock_stage"]
    if required_stage and required_stage not in stages:
        _fail("state-vehicle-locked")
    if type(state["unlock_buffs"]) is not list or len(state["unlock_buffs"]) > len(rules.BUFFS):
        _fail("state-buffs-invalid")
    buffs = []
    seen_buffs = set()
    for row in state["unlock_buffs"]:
        if (type(row) is not dict or set(row) != {"key", "value"}
                or type(row.get("key")) is not int or row["key"] not in rules.BUFFS
                or type(row.get("value")) is not int or row["value"] not in (0, 1)
                or row["key"] in seen_buffs):
            _fail("state-buffs-invalid")
        seen_buffs.add(row["key"])
        buffs.append({"key": row["key"], "value": row["value"]})
    if buffs != sorted(buffs, key=lambda row: row["key"]):
        _fail("state-buffs-order-invalid")
    _uint(state["kills"], UINT64_MAX)
    _uint(state["merges"], UINT64_MAX)
    normalized = deepcopy(state)
    normalized["stages"] = stages
    return normalized


def fresh_state(save_id: str, now: int, *, fresh: bool) -> dict:
    if fresh is not True:
        _fail("fresh-required")
    state = {
        "version": STATE_VERSION,
        "save_id": _save_id(save_id),
        "activity_id": rules.ACTIVITY_ID,
        "revision": 0,
        "play_sequence": 0,
        "last_time": _uint(now, UINT64_MAX, positive=True),
        "stages": [],
        "using_vehicle": 50111,
        "unlock_buffs": [],
        "kills": 0,
        "merges": 0,
        "legacy_statistics_known": True,
    }
    return validate_state(state)


def adopt_state(save_id: str, provider: dict, now: int, legacy_task_progress=None) -> dict:
    if type(provider) is not dict:
        _fail("provider-invalid")
    if not set(provider).issubset({"stages", "using_vehicle", "unlock_buffs"}):
        _fail("provider-invalid")
    stages = _strict_id_list(provider.get("stages", []), frozenset(rules.STAGES), "provider-stages")
    for stage in stages:
        index = rules.STAGE_IDS.index(stage)
        if any(required not in stages for required in rules.STAGE_IDS[:index]):
            _fail("provider-stage-chain-invalid")
    vehicle = provider.get("using_vehicle", 50111)
    if type(vehicle) is not int or vehicle not in rules.PLAYABLE_VEHICLE_IDS:
        vehicle = 50111
    if rules.VEHICLES[vehicle]["unlock_stage"] not in (0, *stages):
        vehicle = 50111
    raw_buffs = provider.get("unlock_buffs", [])
    if type(raw_buffs) is not list or len(raw_buffs) > len(rules.BUFFS):
        _fail("provider-buffs-invalid")
    buffs = {}
    for row in raw_buffs:
        if (type(row) is not dict or set(row) != {"key", "value"}
                or type(row.get("key")) is not int or row["key"] not in rules.BUFFS
                or type(row.get("value")) is not int or row["value"] not in (0, 1)):
            _fail("provider-buffs-invalid")
        buffs[row["key"]] = max(buffs.get(row["key"], 0), row["value"])
    merges = 0
    if type(legacy_task_progress) is dict:
        for task_id, raw in legacy_task_progress.items():
            task = rules.TASKS.get(task_id) if type(task_id) is int else None
            if task is None or task["condition"] != rules.CONDITION_MERGES:
                continue
            if type(raw) is int:
                progress = raw
            elif type(raw) is dict and set(raw).issubset({"id", "progress", "complete_flag", "expired_timestamp"}):
                progress = raw.get("progress")
            else:
                continue
            if type(progress) is int and progress >= 0:
                merges = max(merges, min(progress, UINT64_MAX))
    state = {
        "version": STATE_VERSION,
        "save_id": _save_id(save_id),
        "activity_id": rules.ACTIVITY_ID,
        "revision": 0,
        "play_sequence": 0,
        "last_time": _uint(now, UINT64_MAX, positive=True),
        "stages": stages,
        "using_vehicle": vehicle,
        "unlock_buffs": [{"key": key, "value": value} for key, value in sorted(buffs.items())],
        "kills": 0,
        "merges": merges,
        # Older 422004 rows counted stage wins and are not a trustworthy kill baseline.
        "legacy_statistics_known": False,
    }
    return validate_state(state)


def render(state: dict) -> dict:
    state = validate_state(state)
    return {"stages": list(state["stages"]), "using_vehicle": state["using_vehicle"],
            "unlock_buffs": deepcopy(state["unlock_buffs"])}


def _validate_counts(kv_list) -> tuple[int, int]:
    if type(kv_list) is not list or len(kv_list) > 2:
        _fail("settlement-kv-invalid")
    counts = {}
    for row in kv_list:
        if (type(row) is not dict or set(row) != {"key", "value"}
                or type(row.get("key")) is not int or row["key"] not in (1, 2)
                or row["key"] in counts):
            _fail("settlement-kv-invalid")
        counts[row["key"]] = _uint(row["value"])
    return counts.get(1, 0), counts.get(2, 0)


def validate_body(action: str, body: dict) -> dict:
    if type(action) is not str or action not in ACTIONS or type(body) is not dict:
        _fail("action-invalid")
    if set(body) != _ACTION_FIELDS[action]:
        _fail("request-fields-invalid")
    if type(body.get("activity_id")) is not int or body["activity_id"] != rules.ACTIVITY_ID:
        _fail("activity-invalid")
    result = deepcopy(body)
    if action == ACTION_SETTLE:
        stage = _uint(body["stage_id"], positive=True)
        if stage not in rules.STAGES:
            _fail("stage-invalid")
        _validate_counts(body["kv_list"])
        if type(body["buffs"]) is not list or len(body["buffs"]) > len(rules.BUFFS):
            _fail("buffs-invalid")
        if any(type(buff) is not int or buff not in rules.BUFFS for buff in body["buffs"]):
            _fail("buffs-invalid")
        if type(body["is_pass"]) is not int or body["is_pass"] not in (0, 1):
            _fail("pass-invalid")
    elif action == ACTION_SELECT:
        vehicle = _uint(body["vehicle"], positive=True)
        if vehicle not in rules.PLAYABLE_VEHICLE_IDS:
            _fail("vehicle-invalid")
    else:
        buff = _uint(body["buff_id"], positive=True)
        if buff not in rules.BUFFS:
            _fail("buff-invalid")
    return result


def prepare_intent(state: dict, action: str, body: dict, timestamp: int) -> dict:
    state = validate_state(state)
    ts = _uint(timestamp, UINT64_MAX, positive=True)
    if ts < state["last_time"]:
        _fail("time-rollback")
    request = validate_body(action, body)
    event = {
        "policy": POLICY_VERSION,
        "ruleset_sha256": rules.RULES_SHA256,
        "schema_sha256": rules.SCHEMA_SHA256,
        "save_id": state["save_id"],
        "state_sha256": state_sha256(state),
        "revision": state["revision"],
        "play_sequence": state["play_sequence"],
        "timestamp": ts,
        "action": action,
        "body": request,
    }
    validate_intent(event)
    return event


def validate_intent(event: dict) -> dict:
    if type(event) is not dict or set(event) != _EVENT_FIELDS:
        _fail("intent-invalid")
    if type(event["policy"]) is not int or event["policy"] != POLICY_VERSION:
        _fail("intent-invalid")
    if event["ruleset_sha256"] != rules.RULES_SHA256:
        _fail("intent-rules-invalid")
    from v5_server.business.h06_session import SCHEMA_SHA256
    if event["schema_sha256"] != SCHEMA_SHA256:
        _fail("intent-schema-invalid")
    _save_id(event["save_id"])
    if (type(event["state_sha256"]) is not str or len(event["state_sha256"]) != 64
            or any(ch not in "0123456789abcdef" for ch in event["state_sha256"])):
        _fail("intent-hash-invalid")
    _uint(event["revision"], UINT64_MAX)
    _uint(event["play_sequence"], UINT64_MAX)
    _uint(event["timestamp"], UINT64_MAX, positive=True)
    validate_body(event["action"], event["body"])
    return deepcopy(event)


def apply_intent(state: dict, event: dict) -> tuple[dict, dict]:
    before = validate_state(state)
    checked = validate_intent(event)
    if (checked["save_id"] != before["save_id"] or checked["revision"] != before["revision"]
            or checked["play_sequence"] != before["play_sequence"]
            or checked["state_sha256"] != state_sha256(before)
            or checked["timestamp"] < before["last_time"]):
        _fail("stale-intent")
    action, body, timestamp = checked["action"], checked["body"], checked["timestamp"]
    after = deepcopy(before)
    stage_added = False
    buff_added = False
    reward_list = []
    buffs = {row["key"]: row["value"] for row in after["unlock_buffs"]}
    if action == ACTION_SETTLE:
        stage = body["stage_id"]
        index = rules.STAGE_IDS.index(stage)
        if any(required not in after["stages"] for required in rules.STAGE_IDS[:index]):
            _fail("stage-prerequisite")
        kills, merges = _validate_counts(body["kv_list"])
        if after["kills"] > UINT64_MAX - kills or after["merges"] > UINT64_MAX - merges:
            _fail("statistics-overflow")
        after["kills"] += kills
        after["merges"] += merges
        for buff in body["buffs"]:
            buffs.setdefault(buff, 0)
        if body["is_pass"] == 1 and stage not in after["stages"]:
            after["stages"].append(stage)
            after["stages"].sort()
            stage_added = True
        after["play_sequence"] += 1
    elif action == ACTION_SELECT:
        vehicle = body["vehicle"]
        required_stage = rules.VEHICLES[vehicle]["unlock_stage"]
        if required_stage and required_stage not in after["stages"]:
            _fail("vehicle-locked")
        after["using_vehicle"] = vehicle
    elif action == ACTION_UNLOCK_BUFF:
        buff = body["buff_id"]
        if buff not in buffs:
            buffs[buff] = 0
            buff_added = True
    else:
        buff = body["buff_id"]
        reward = rules.BUFFS[buff]["reward"]
        if not reward:
            _fail("buff-reward-unavailable")
        if buff not in buffs:
            _fail("buff-locked")
        if buffs[buff] != 0:
            _fail("buff-already-claimed")
        buffs[buff] = 1
        reward_list = [{"id": reward[0], "num": reward[1]}]
    after["unlock_buffs"] = [{"key": key, "value": value} for key, value in sorted(buffs.items())]
    after["last_time"] = timestamp
    if after["revision"] == UINT64_MAX or (action == ACTION_SETTLE and after["play_sequence"] > UINT64_MAX):
        _fail("sequence-overflow")
    after["revision"] += 1
    after = validate_state(after)
    previous_provider, next_provider = render(before), render(after)
    effects = {
        "action": action,
        "before_sha256": state_sha256(before),
        "after_sha256": state_sha256(after),
        "provider_changed": previous_provider != next_provider,
        "provider_89701": next_provider,
        "stage_added": body["stage_id"] if action == ACTION_SETTLE and stage_added else None,
        "buff_added": body["buff_id"] if action == ACTION_UNLOCK_BUFF and buff_added else None,
        "reward_list": reward_list,
    }
    return after, effects


__all__ = ["VehicleBallError", "STATE_VERSION", "POLICY_VERSION", "ACTION_SETTLE",
    "ACTION_SELECT", "ACTION_UNLOCK_BUFF", "ACTION_CLAIM_BUFF", "ACTIONS",
    "fresh_state", "adopt_state", "render", "validate_state", "state_sha256",
    "validate_body", "prepare_intent", "validate_intent", "apply_intent"]
