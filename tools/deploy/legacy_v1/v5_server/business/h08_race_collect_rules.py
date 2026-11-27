"""Frozen HeroRaceCollect configuration and inventory routes."""
from __future__ import annotations

from hashlib import sha256
import json

from v5_server.business import h08_achievement_rules as hero_rules


SOURCE_SHA256 = {
    "bundle": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
    "schema": "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0",
    "HeroRaceCollectAction.lua": "0e43bc38cab09684733c4212922c2a941865797aaff9b60f5b2ad9cdeb05eff7",
    "HeroRaceCollectData.lua": "741adfd8e86aae189e6a3ecc2b936eb6b911701154d9707c049a0d50bb7e1e4d",
    "CollectHeroRaceCfg.lua": "30454e8aa055d9a2278282db53a9ea57b87aa7c124c63b7188e64ed8b7f4b121",
    "HeroCfg.lua": "a506de2244fc4b9b8f88dfad45ec5445c83a07df4e3b8b876f8b7d4c152e414f",
    "item_sources": "h07_task_rewards.ITEM_SOURCES",
    "item_cfg": "dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09",
}

# Keyed by race_type, then the actual configured cnt threshold. The wire field
# is a count (3/6/9/12), never the one-based CollectHeroRaceCfg tier ordinal.
REWARDS: dict[int, dict[int, tuple[tuple[int, int], ...]]] = {
    1: {
        3: ((1, 30), (40103, 1), (2, 1000)),
        6: ((1, 30), (40103, 1), (2, 1000)),
        9: ((1, 30), (40103, 1), (2, 1000)),
        12: ((1, 30), (40103, 1), (2, 1000)),
    },
    2: {
        3: ((1, 30), (40103, 1), (2, 1000)),
        6: ((1, 30), (40103, 1), (2, 1000)),
        9: ((1, 30), (40103, 1), (2, 1000)),
    },
    3: {
        3: ((1, 30), (40103, 1), (2, 1000)),
        6: ((1, 30), (40103, 1), (2, 1000)),
        9: ((1, 30), (40103, 1), (2, 1000)),
        12: ((1, 30), (40103, 1), (2, 1000)),
    },
    4: {
        3: ((1, 30), (40103, 1), (2, 1000)),
        6: ((1, 30), (40103, 1), (2, 1000)),
        9: ((1, 30), (40103, 1), (2, 1000)),
    },
    5: {
        3: ((1, 30), (40103, 1), (2, 1000)),
        6: ((1, 30), (40103, 1), (2, 1000)),
        9: ((1, 30), (40103, 1), (2, 1000)),
    },
    9: {
        3: ((1, 30), (40103, 1), (2, 1000)),
        6: ((1, 30), (40103, 1), (2, 1000)),
    },
}

HERO_RACE: dict[int, int] = dict(hero_rules.HERO_RACE)
ITEM_SOURCES: dict[int, int] = {1: 15009, 2: 15009, 40103: 17009}
SOURCE_FIELDS: dict[int, str] = {15009: "currency_list", 17009: "material_list"}
MAX_BATCH_CLAIMS = sum(len(rows) for rows in REWARDS.values())

RULES_DOCUMENT = {
    "source_sha256": SOURCE_SHA256,
    "provider_command": 52025,
    "request_command": 52022,
    "response_command": 52023,
    "provider_field": "hero_race_collect[].{race_type,cnt_list}",
    "claim_key": "actual cnt_list count threshold, not tier ordinal",
    "claim_thresholds": {
        str(race): sorted(thresholds) for race, thresholds in sorted(REWARDS.items())
    },
    "reward_by_race_and_actual_cnt": {
        str(race): {
            str(cnt): [list(item) for item in reward]
            for cnt, reward in sorted(thresholds.items())
        }
        for race, thresholds in sorted(REWARDS.items())
    },
    "hero_race_source_count": len(HERO_RACE),
    "item_sources": {str(item): provider for item, provider in sorted(ITEM_SOURCES.items())},
    "batch_policy": "atomic local result=2 on malformed, repeated, claimed, or ineligible entry; no writes",
    "provider_policy": "require 52025 state; preserve unrelated races and metadata; never synthesize an empty baseline",
    "success_push": "17023 absolute inventory before 52023 result/item_list; no extra 52025 notification",
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()

