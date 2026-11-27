"""Frozen VehicleBall rules from the Nov 9 server and Nov 20 client evidence."""
from __future__ import annotations

from hashlib import sha256
import json
from types import MappingProxyType

from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h08_item_grant_rules import ITEM_RULES

from .h09_vehicle_ball_data import CLIENT_JSON, UPSTREAM_JSON

_EXPECTED_CONTRACT_SHA256 = "cb4a1d02c16ed3fa5692d399b7047bf2327d72349d1978d6c19b3f3f7d99a269"
_EXPECTED_CLIENT_SHA256 = "75e4743875ae9351d3ad18d3b9a9a6f9238a024d2c98eeb7ca786d89201ddb4d"


def _load(text: str, expected_sha256: str) -> dict:
    raw = text.encode("utf-8")
    if sha256(raw).hexdigest() != expected_sha256:
        raise RuntimeError("vehicle-ball-evidence-hash-mismatch")
    value = json.loads(raw.decode("utf-8"))
    if type(value) is not dict:
        raise RuntimeError("vehicle-ball-evidence-invalid")
    return value


_CONTRACT = _load(UPSTREAM_JSON, _EXPECTED_CONTRACT_SHA256)
_CLIENT = _load(CLIENT_JSON, _EXPECTED_CLIENT_SHA256)

ACTIVITY_ID = _CONTRACT["activity_id"]
PARENT_ACTIVITY_ID = _CONTRACT["parent_activity"]
LIMITED_ACTIVITIES = frozenset(_CONTRACT["limited_activities"])
LIMITED_TASK_IDS = frozenset(_CONTRACT["limited_tasks"])
RESIDENT_TASK_IDS = frozenset(_CLIENT["resident_tasks"])
TASK_IDS = RESIDENT_TASK_IDS | LIMITED_TASK_IDS
STAGES = MappingProxyType({int(key): MappingProxyType(value)
                           for key, value in _CLIENT["stages"].items()})
VEHICLES = MappingProxyType({int(key): MappingProxyType(value)
                             for key, value in _CLIENT["vehicles"].items()})
BUFFS = MappingProxyType({int(key): MappingProxyType(value)
                          for key, value in _CLIENT["buffs"].items()})
TASKS = MappingProxyType({int(key): MappingProxyType(value)
                          for key, value in _CLIENT["tasks"].items()
                          if int(key) in TASK_IDS})
WIRE_EXAMPLES = MappingProxyType(_CLIENT["wire_examples"])
SOURCE_BUNDLE_SHA256 = _CLIENT["source_bundle"]
PC_RULES_SHA256 = _EXPECTED_CLIENT_SHA256
CONTRACT_SHA256 = _EXPECTED_CONTRACT_SHA256

if (_CLIENT.get("activity") != ACTIVITY_ID
        or _CLIENT.get("schema") != SCHEMA_SHA256
        or _CLIENT.get("source_bundle") != "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019"
        or set(TASKS) != TASK_IDS
        or len(STAGES) != 4 or len(VEHICLES) != 6 or len(BUFFS) != 19):
    raise RuntimeError("vehicle-ball-evidence-contract-mismatch")

STAGE_IDS = tuple(sorted(STAGES))
PLAYABLE_VEHICLE_IDS = frozenset(ident for ident, row in VEHICLES.items() if row["type"] == 1)
SKILL_IDS = frozenset(ident for ident, row in VEHICLES.items() if row["type"] == 2)
REWARDABLE_BUFF_IDS = frozenset(ident for ident, row in BUFFS.items() if row["reward"])
CONDITION_CLEAR_STAGE = 422001
CONDITION_REWARDABLE_BUFFS = 422002
CONDITION_MERGES = 422003
CONDITION_KILLS = 422004
CONDITION_TASKS = 501


def _validate_frozen_rows() -> None:
    if set(STAGES) != {50101, 50102, 50103, 50104}:
        raise RuntimeError("vehicle-ball-stage-set-invalid")
    if set(VEHICLES) != {50111, 50112, 50113, 50121, 50122, 50123}:
        raise RuntimeError("vehicle-ball-vehicle-set-invalid")
    if set(BUFFS) != {1001, 1002, 1003, 1004, 2001, 2002, 2003, 2004, 2005,
                      3001, 3002, 3003, 3004, 3005, 4001, 4002, 5001, 5002, 5004}:
        raise RuntimeError("vehicle-ball-buff-set-invalid")
    if len(RESIDENT_TASK_IDS) != 4 or len(LIMITED_TASK_IDS) != 24:
        raise RuntimeError("vehicle-ball-task-set-invalid")
    for ident, row in TASKS.items():
        if row["condition"] not in (CONDITION_CLEAR_STAGE, CONDITION_REWARDABLE_BUFFS,
                                     CONDITION_MERGES, CONDITION_KILLS, CONDITION_TASKS):
            raise RuntimeError("vehicle-ball-task-condition-invalid")
        for item, _amount in row["reward"]:
            if item not in ITEM_RULES:
                raise RuntimeError("vehicle-ball-task-reward-unknown")


_validate_frozen_rows()

# The two non-wallet rewards are exact profile additions; all other supported
# task reward items route through the common inventory providers.
PROFILE_TASK_REWARDS = MappingProxyType({
    ident: tuple(tuple(item) for item in row["reward"]
                 if ITEM_RULES[item[0]]["type"] in (11, 12))
    for ident, row in TASKS.items()
    if any(ITEM_RULES[item[0]]["type"] in (11, 12) for item in row["reward"])
})
_WALLET_TYPES = {1: 15009, 4: 17009, 5: 17009, 6: 17009,
                 10: 17009, 14: 17009, 20: 17009}
_item_sources = {}
for _task in TASKS.values():
    for _item, _amount in _task["reward"]:
        _type = ITEM_RULES[_item]["type"]
        if _type in _WALLET_TYPES:
            _item_sources[_item] = _WALLET_TYPES[_type]
        elif _type not in (7, 9, 11, 12):
            raise RuntimeError("vehicle-ball-task-reward-route-invalid")
ITEM_SOURCES = MappingProxyType(_item_sources)

RULES_DOCUMENT = {
    "format": 1,
    "kind": "vehicle_ball_v1",
    "activity_id": ACTIVITY_ID,
    "parent_activity_id": PARENT_ACTIVITY_ID,
    "limited_activities": sorted(LIMITED_ACTIVITIES),
    "limited_task_ids": sorted(LIMITED_TASK_IDS),
    "resident_task_ids": sorted(RESIDENT_TASK_IDS),
    "source_bundle_sha256": SOURCE_BUNDLE_SHA256,
    "schema_sha256": SCHEMA_SHA256,
    "contract_sha256": CONTRACT_SHA256,
    "pc_rules_sha256": PC_RULES_SHA256,
    "stages": [[ident, dict(row)] for ident, row in sorted(STAGES.items())],
    "vehicles": [[ident, dict(row)] for ident, row in sorted(VEHICLES.items())],
    "buffs": [[ident, dict(row)] for ident, row in sorted(BUFFS.items())],
    "tasks": [[ident, dict(row)] for ident, row in sorted(TASKS.items())],
    "item_sources": sorted(ITEM_SOURCES.items()),
    "profile_task_rewards": [[ident, [list(item) for item in rewards]]
                              for ident, rewards in sorted(PROFILE_TASK_REWARDS.items())],
    "transport_dedupe": (
        "one accepted monotonic connection request index is one event; identical payloads at later "
        "indices are true repeated plays; the wire has no cross-reconnect play nonce"
    ),
    "buff_unlock": "claim flag is monotonic; repeated 89709 unlock cannot reset a claimed buff",
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
    separators=(",", ":"), ensure_ascii=True).encode("ascii")).hexdigest()


__all__ = [
    "ACTIVITY_ID", "PARENT_ACTIVITY_ID", "LIMITED_ACTIVITIES", "LIMITED_TASK_IDS",
    "RESIDENT_TASK_IDS", "TASK_IDS", "STAGES", "STAGE_IDS", "VEHICLES",
    "PLAYABLE_VEHICLE_IDS", "SKILL_IDS", "BUFFS", "REWARDABLE_BUFF_IDS", "TASKS",
    "ITEM_SOURCES", "PROFILE_TASK_REWARDS", "WIRE_EXAMPLES", "CONDITION_CLEAR_STAGE",
    "CONDITION_REWARDABLE_BUFFS", "CONDITION_MERGES", "CONDITION_KILLS",
    "CONDITION_TASKS", "RULES_DOCUMENT", "RULES_SHA256", "CONTRACT_SHA256",
    "PC_RULES_SHA256", "SOURCE_BUNDLE_SHA256",
]
