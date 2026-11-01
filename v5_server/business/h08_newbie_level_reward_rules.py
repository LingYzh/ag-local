"""Pinned client rules for the five 59004 newbie level reward rows."""
from __future__ import annotations

from hashlib import sha256
import json
from types import MappingProxyType


BUNDLE_SHA256 = "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019"
SCHEMA_SHA256 = "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0"
SOURCE_SHA256 = MappingProxyType({
    "GameSetting.lua.bytes": "42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81",
    "GameSetting.lua.traces.json": "146677d9dfe3d4e5f1ad0b36bd864d32bea41971fe5b7d4bae4af27603dfef15",
    "ActivityNewbieData.lua.bytes": "a41cb81125842442732529915ad930dc05fb869b80073975c6a67ffe639f0a51",
    "ActivityNewbieData.lua.traces.json": "43d8e583ca0529aa86c4e04f56dd557d210bb86b06384e04fed602a74db82ddd",
    "ActivityNewbieAction.lua.bytes": "499aa8387a302891d79baebdd646827f8712d6510fb403c5fbe691ed26a80941",
    "ActivityNewbieAction.lua.traces.json": "c990eb7a7aa18e4f21a284f1556dcdab0ceb9b758ba75977662d77a974d40770",
    "ActivityData.lua.bytes": "565e7d3e27c699ac8a5087328b13743038845f1fc870d492bd3145c8f6cfbc96",
    "ActivityData.lua.traces.json": "5047c78f4eee908e1a2edf3917ee7b6f12ab16f9bfffefb840b64f328a8e3d04",
    "TimeMgr.lua.bytes": "52394a096baaffe273e4ddb1364056eb0e16aad76f13dcb1a77297d6c8510d69",
    "TimeMgr.lua.traces.json": "2a1c0287727891ba06a1be4b862bf5fce896f3729f535d6f8849b56d3325a693",
})

NEWBIE_WINDOW_DAYS = 60
SECONDS_PER_DAY = 24 * 60 * 60
NEWBIE_WINDOW_SECONDS = NEWBIE_WINDOW_DAYS * SECONDS_PER_DAY

# (level, reward item ID, quantity), read from GameSetting.levelup_reward.
_ROWS = (
    (20, 11084, 12),
    (30, 11084, 18),
    (40, 11084, 30),
    (50, 11084, 90),
    (60, 2540999, 1),
)
REWARD_ROWS = MappingProxyType({level: (item_id, amount)
                                for level, item_id, amount in _ROWS})
SUPPORTED_LEVELS = frozenset(REWARD_ROWS)
REWARD_LISTS = MappingProxyType({
    level: (MappingProxyType({"id": item_id, "num": amount}),)
    for level, item_id, amount in _ROWS
})

RULES_DOCUMENT = {
    "bundle_sha256": BUNDLE_SHA256,
    "schema_sha256": SCHEMA_SHA256,
    "source_sha256": dict(SOURCE_SHA256),
    "newbie_window_days": NEWBIE_WINDOW_DAYS,
    "newbie_window_seconds": NEWBIE_WINDOW_SECONDS,
    "rows": {str(level): {"id": item_id, "num": amount}
             for level, item_id, amount in _ROWS},
    "eligibility": {
        "is_completed": [0, 1],
        "trigger_time": "positive and <= request server timestamp",
        "deadline": "request server timestamp < trigger_time + 60 days",
        "user_level": "12009.user_level >= requested configured level",
        "received": "requested level not in 59001.newbie_level_reward.received_level_list",
    },
    "provider_effect": "append only the requested level; preserve unrelated provider and nested fields",
    "reward_router": "h08_item_grants.grant_rewards; no wallet currency/material balance changes",
    "uid_policy": "59004 has only level; server reserves ordered servant UID for level 60",
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


__all__ = [
    "BUNDLE_SHA256", "NEWBIE_WINDOW_DAYS", "NEWBIE_WINDOW_SECONDS",
    "REWARD_LISTS", "REWARD_ROWS", "RULES_DOCUMENT", "RULES_SHA256",
    "SCHEMA_SHA256", "SECONDS_PER_DAY", "SOURCE_SHA256", "SUPPORTED_LEVELS",
]
