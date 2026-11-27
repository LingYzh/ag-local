"""Pinned fixed reward and weekly-clock rules for equip-seizure claims."""
from __future__ import annotations

from hashlib import sha256
import json

BUNDLE_SHA256 = "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019"
REWARD_ASSET_SHA256 = "e9e96df423f62017da9cd48d9d03a90fcb5a87175e4149d6913f629a17978121"
ITEM_ASSET_SHA256 = "dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09"

# ItemCfg type 1 maps to 15009.currency_list; type 6 maps to 17009.material_list.
ITEM_TYPES = {2: 1, 47: 1, 40504: 6}
ITEM_SOURCES = {2: 15009, 47: 15009, 40504: 17009}

# Parsed from EquipSeizurePointRewardCfg.lua in the pinned current bundle.
REWARD_RULES = {
    10001: {"need": 2000, "items": ((40504, 4), (2, 2000))},
    10002: {"need": 4000, "items": ((40504, 4), (2, 2000))},
    10003: {"need": 6000, "items": ((40504, 4), (2, 2000))},
    10004: {"need": 8000, "items": ((40504, 6), (2, 2000))},
    10005: {"need": 10000, "items": ((40504, 6), (2, 2000))},
    10006: {"need": 12000, "items": ((40504, 6), (2, 2000))},
    10007: {"need": 14000, "items": ((40504, 6), (2, 2000))},
    10008: {"need": 16000, "items": ((40504, 6), (2, 2000))},
    10009: {"need": 18000, "items": ((40504, 6), (2, 2000))},
    10010: {"need": 20000, "items": ((2, 2000), (47, 20))},
    10011: {"need": 22000, "items": ((2, 2000), (47, 20))},
    10012: {"need": 24000, "items": ((2, 2000), (47, 20))},
}

WEEKLY_RESET_WEEKDAY = 3  # Thursday, datetime.weekday(): Monday=0.
WEEKLY_RESET_HOUR_UTC8 = 5
WEEKLY_RESET_MINUTE = 0
UTC8_OFFSET_SECONDS = 8 * 60 * 60
WEEK_SECONDS = 7 * 24 * 60 * 60

# Static/wire evidence pinned for score persistence. All 26 seizure map
# trigger assets in the pinned map bundle reference the same SeizureStage
# FlowCanvas graph, which records statistic 42 once at entry and at wave
# boundaries. Runtime scoring evidence is limited to stage 3070120; this
# shared-graph scope supports the configured stage range but does not imply
# that every stage was separately sampled.
SUPPORTED_STAGE_IDS = tuple(range(3070101, 3070127))
DEFAULT_SCORE_STAGE_ID = 3070120
# Kept as a compatibility alias for the default sampled stage.
SCORE_STAGE_ID = DEFAULT_SCORE_STAGE_ID
SCORE_STAT_ID = 42
SCORE_PER_WAVE = 300
# Legacy JSON projector guard only; SQLite stores battle ids in a persistent index.
SCORE_SETTLED_BATTLE_LIMIT = 1024
SCORE_DAY_SHIFT_SECONDS = 3 * 60 * 60
WEEKDAY_CHALLENGE_RATE = 1.0
WEEKEND_CHALLENGE_RATE = 1.2
SCORE_MAP_BUNDLE_SHA256 = "a544b9e8c571f1fdd6a3235c9fc037f0118f27dcad01af87caa17e0cbb2b45b2"
SCORE_SHARED_GRAPH_BUNDLE_SHA256 = "51048b1bf84faf58d4e68fa401c0972369171c89e5051897ed352757147d61dc"
SCORE_ASSET_INDEX_SHA256 = "35bc1339644d9940d10e22edf24cd6dd0e5208de917162b27e1e3ba0749eddda"
SCORE_WIRE_DECODED_SHA256 = "cbc8dfa86dd70f7e7a7c9223f76ca758988e77070ae3ad868317259886b73a76"
SCORE_WIRE_LEGACY_DECODED_SHA256 = "c7e1e8fe9813efa152696d013c36abcb22e47d44c5d36f3a7fc04816871d5557"
SCORE_GAMESETTING_SHA256 = "42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81"
SCORE_TIPS_SHA256 = "70ffda8db141b364bec2c94a738436e5f946f243736509259373b92a0a93c400"

_RULES_DOCUMENT = {
    "bundle_sha256": BUNDLE_SHA256,
    "reward_asset_sha256": REWARD_ASSET_SHA256,
    "item_asset_sha256": ITEM_ASSET_SHA256,
    "item_types": ITEM_TYPES,
    "item_sources": ITEM_SOURCES,
    "rewards": [
        {"id": reward_id, "need": rule["need"], "items": rule["items"]}
        for reward_id, rule in sorted(REWARD_RULES.items())
    ],
    "weekly_reset": {
        "anchor_field": "refresh_timestamp",
        "weekday": WEEKLY_RESET_WEEKDAY,
        "hour_utc8": WEEKLY_RESET_HOUR_UTC8,
        "minute": WEEKLY_RESET_MINUTE,
        "period_seconds": WEEK_SECONDS,
        "timezone_offset_seconds": UTC8_OFFSET_SECONDS,
        "advance_policy": "provider-anchor-plus-whole-weeks",
        "expire_policy": "reset-score-and-claims-before-eligibility",
    },
    "score_clock": {
        "default_stage_id": DEFAULT_SCORE_STAGE_ID,
        "supported_stage_ids": SUPPORTED_STAGE_IDS,
        "stage_scope_policy": "all-configured-seizure-maps-share-static-SeizureStage-graph;runtime-sample-only-3070120",
        "wave_stat_id": SCORE_STAT_ID,
        "score_per_wave": SCORE_PER_WAVE,
        "score_provider": 35011,
        "seed_clock_provider": 10503,
        "seed_clock_field": "timestamp",
        "daily_reset_hour_utc8": 5,
        "logical_day_shift_seconds": SCORE_DAY_SHIFT_SECONDS,
        "missing_seed_clock_policy": "initialize-only-when-today-max-is-zero;otherwise-reject-score",
        "same_day_update_policy": "weekly-sum-adds-only-positive-daily-record-improvement",
        "weekend_challenge_rate": WEEKEND_CHALLENGE_RATE,
        "weekday_challenge_rate": WEEKDAY_CHALLENGE_RATE,
        "weekend_score_rate_policy": "base-300-per-wave-times-6/5-with-exact-integer-result",
        "settled_battle_id_capacity": {
            "legacy_json_dict_max_entries": SCORE_SETTLED_BATTLE_LIMIT,
            "sqlite_persistent_index_lifetime_count_limit": None,
            "sqlite_persistent_index_storage_policy": "bounded-by-global-store-limits",
        },
        "battle_id_policy": "positive-uint64-unique-across-local-ledger-replay",
        "evidence_sha256": {
            "stage_map_bundle": SCORE_MAP_BUNDLE_SHA256,
            "shared_flow_graph_bundle": SCORE_SHARED_GRAPH_BUNDLE_SHA256,
            "build321_asset_index": SCORE_ASSET_INDEX_SHA256,
            "sanitized_type53_results": SCORE_WIRE_DECODED_SHA256,
            "legacy_sanitized_type53_result": SCORE_WIRE_LEGACY_DECODED_SHA256,
            "GameSetting.lua.bytes": SCORE_GAMESETTING_SHA256,
            "TipsCfg.lua.bytes": SCORE_TIPS_SHA256,
        },
    },
}
RULES_SHA256 = sha256(json.dumps(
    _RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()
del _RULES_DOCUMENT
