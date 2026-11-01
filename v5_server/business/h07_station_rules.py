"""Pinned 307/321 station configuration and the explicit local rule set."""
from __future__ import annotations

from hashlib import sha256
import json


SOURCE_SHA256 = {
    "ExploreAreaCfg.lua": "4fd03d736e329606b4607ce855074b73dcda5c26025c1cf16f37b93f0364c3ba",
    "ExploreEventCfg.lua": "3c8f330c77d4d9454b8468e37d351031d69607eaa4f8c330acb580be7d140678",
    "ExploreLevelCfg.lua": "b6da5e58f696151ee7a8a24064bc6a1c5d2f029cf83c4be877a92886a034433f",
    "ExploreMeowCfg.lua": "04387dac90e46a7e824c46a77e84862804818bbdb56e024764bcb4ab3d015464",
    "ExploreMeowInbornCfg.lua": "7be8de3d67ee170487ec1d23d247255010c27cc1c6d27106dac944a7e66f2b9e",
    "ExploreMeowSkillCfg.lua": "54a3568e24598c76913e033003fac7e646fe6b1fbb6dc3009b63a9577aa5e2aa",
}
TRACE_SHA256 = {
    "AdminCatExploreAction.lua": "2ede6f4fa1df495c0994bdbb1b9065b44a225af86bd2e98a209426c2dfea41da",
    "AdminCatExploreData.lua": "538b683d655f23d96300180704ddd3f9909972275aacf5a26333f05eca15fcf7",
    "AdminCatExploreFinishView.lua": "361e7e080d3283c884ce4dd0fa2f214a84e7e2dac5a16a5018bc6d8d200eaee6",
    "AdminCatExploreMainView.lua": "bc35fadb24052144fc9e37d31938688da5d9856d0d593c71b15ef574b93d091c",
    "AdminCatExploringView.lua": "08c93de2113e42346ce8f2b4a8eb5ccd71e9597224b760f6ac4f80afd9d3b5a0",
}
WEEKLY_SOURCE_SHA256 = {
    "GameSetting.lua": "42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81",
}

_AREA_ROWS = (
    (10001, ((53, 50), (54, 60), (56, 8)), 18, (10001, 10002, 10003, 10004, 10005)),
    (10002, ((53, 50), (55, 12), (56, 12)), 21, (20001, 20002, 20003, 20004, 20005)),
    (10003, ((53, 50), (54, 80), (55, 18)), 24, (30001, 30002, 30003, 30004, 30005)),
    (10004, ((53, 50), (54, 100)), 27, (40001, 40002, 40003, 40004, 40005)),
    (10005, ((53, 50), (55, 22)), 30, (50001, 50002, 50003, 50004, 50005)),
)
AREA_CONFIG = {
    area_id: {
        "reward": rewards,
        "event_probability": probability,
        "event": events,
    }
    for area_id, rewards, probability, events in _AREA_ROWS
}

_EVENT_TEMPLATE = ((1, 5), (2, 8), (2, 10), (1, 10), (1, 15))
EVENT_CONFIG = {
    zone + index: {"effect_type": effect_type, "percent": percent}
    for zone in (10000, 20000, 30000, 40000, 50000)
    for index, (effect_type, percent) in enumerate(_EVENT_TEMPLATE, 1)
}

_MEOW_ROWS = (
    (10001, 10001, 10001, (10001,), ()),
    (10002, 10002, 10002, (10002,), ((56, 600),)),
    (10003, 10003, 10003, (10003,), ((56, 700),)),
    (10004, 10004, 10004, (10004,), ((56, 800),)),
    (10005, 10005, 10005, (10005,), ((56, 900),)),
)
MEOW_CONFIG = {
    mimir_id: {
        "skill_id": skill_id,
        "inborn_id": inborn_id,
        "area_recommend": recommended_areas,
        "unlock_consume": consume,
    }
    for mimir_id, skill_id, inborn_id, recommended_areas, consume in _MEOW_ROWS
}

_SKILL_ROWS = (
    (10001, 3, (5, 10, 15, 20, 25, 30, 35, 40, 45, 50)),
    (10002, 3, (5, 10, 15, 20, 25, 30, 35, 40, 45, 50)),
    (10003, 3, (5, 10, 15, 20, 25, 30, 35, 40, 45, 50)),
    (10004, 3, (5, 10, 15, 20, 25, 30, 35, 40, 45, 50)),
    (10005, 3, (5, 10, 15, 20, 25, 30, 35, 40, 45, 50)),
)
SKILL_CONFIG = {
    skill_id: {"skill_type": skill_type, "effect": effect}
    for skill_id, skill_type, effect in _SKILL_ROWS
}

# Complete nested constants from the frozen ExploreMeowCfg/SkillCfg tables.
# Conditions use lifetime collected exploration coins, not the spendable wallet.
MEOW_UNLOCK_CONDITIONS = {
    10001: (), 10002: ((56, 400),), 10003: ((56, 2400),),
    10004: ((56, 6000),), 10005: ((56, 16000),),
}
SKILL_UP_COSTS = {
    skill_id: tuple(((56, amount),) for amount in
                    (300, 300, 400, 400, 500, 500, 600, 600, 700))
    for skill_id in SKILL_CONFIG
}

INBORN_CONFIG = {
    10001: {"area_id": 10001, "percent": 30},
    10002: {"area_id": 10002, "percent": 30},
    10003: {"area_id": 10003, "percent": 30},
    10004: {"area_id": 10004, "percent": 30},
    10005: {"area_id": 10005, "percent": 30},
}

_LEVEL_ROWS = (
    (1, 2400, 1, (10001,), (10001,), 4),
    (2, 20000, 2, (10001, 10002), (10001, 10002), 8),
    (3, 60000, 3, (10001, 10002, 10003), (10001, 10002, 10003), 10),
    (4, 150000, 4, (10001, 10002, 10003, 10004), (10001, 10002, 10003, 10004), 12),
    (5, 0, 5, (10001, 10002, 10003, 10004, 10005),
     (10001, 10002, 10003, 10004, 10005), 20),
)
_level_threshold = 0
_level_config = {}
for _level_id, _exp, _amount, _areas, _meows, _hours in _LEVEL_ROWS:
    _level_config[_level_id] = {
        "minimum_exp": _level_threshold,
        "exp": _exp,
        "amount": _amount,
        "area": _areas,
        "meow": _meows,
        "time": _hours,
    }
    _level_threshold += _exp
LEVEL_CONFIG = _level_config
del _level_threshold, _level_config, _level_id, _exp, _amount, _areas, _meows, _hours

_WEEKLY_REWARD_ROWS = (
    (1, ((55, 100), (54, 300))),
    (2, ((55, 300), (54, 600))),
    (3, ((55, 400), (54, 800))),
    (4, ((55, 600), (54, 1000))),
    (5, ((55, 800), (54, 1200))),
)
WEEKLY_REWARD_CONFIG = {
    level: rewards for level, rewards in _WEEKLY_REWARD_ROWS
}
WEEKLY_TIME_MULTIPLIERS = (0, 1, 2, 3, 4, 6, 8, 10)
WEEKLY_REWARD_CLAIM_POLICY = "claim-once-any-time-before-local-week-reset-when-weekly_time-is-1-through-7"

EXPERIENCE_ITEM_ID = 53
TOKEN_ITEM_IDS = frozenset({54, 55, 56})
SKILL_TYPE_ITEMS = {3: TOKEN_ITEM_IDS}
EVENT_TYPE_ITEMS = {1: TOKEN_ITEM_IDS, 2: frozenset({EXPERIENCE_ITEM_ID})}
INVENTORY_ITEM_SOURCES = {53: 15009, 54: 15009, 55: 15009, 56: 15009}
TOTAL_EXPLORE_C_ITEM_ID = 56
HOUR_RESET_LOCAL = 5
WEEK_START_ISO_DAY = 1
RNG_ALGORITHM = "sha256-counter-u64-rejection-v1"
RNG_DOMAIN = "h07-station-rng-v1"
EVENT_ALGORITHM = "one-percent-check-then-uniform-config-pool"
REWARD_ALGORITHM = "per-hour-times-hours-times-additive-typed-percent-floor-per-item"
LOCAL_TIMEZONE = "UTC+08:00"


def _rules_document() -> dict:
    return {
        "source_sha256": SOURCE_SHA256,
        "trace_sha256": TRACE_SHA256,
        "weekly_source_sha256": WEEKLY_SOURCE_SHA256,
        "areas": _AREA_ROWS,
        "events": [
            [event_id, row["effect_type"], row["percent"]]
            for event_id, row in sorted(EVENT_CONFIG.items())
        ],
        "meows": _MEOW_ROWS,
        "skills": _SKILL_ROWS,
        "skill_upgrade_costs": SKILL_UP_COSTS,
        "meow_unlock_conditions": MEOW_UNLOCK_CONDITIONS,
        "inborn": [
            [mimir_id, row["area_id"], row["percent"]]
            for mimir_id, row in sorted(INBORN_CONFIG.items())
        ],
        "levels": _LEVEL_ROWS,
        "item_types": {
            "experience": EXPERIENCE_ITEM_ID,
            "tokens": sorted(TOKEN_ITEM_IDS),
            "skill_type_items": {
                key: sorted(value) for key, value in sorted(SKILL_TYPE_ITEMS.items())
            },
            "event_type_items": {
                key: sorted(value) for key, value in sorted(EVENT_TYPE_ITEMS.items())
            },
            "inventory_sources": INVENTORY_ITEM_SOURCES,
            "total_explore_c_item": TOTAL_EXPLORE_C_ITEM_ID,
        },
        "queue": {
            "fields": ["area_id", "mimir_id", "target_explore_hour", "start_time",
                       "stop_time", "explore_event"],
            "timeline_fields": ["time", "address_id", "content_id"],
            "new_queue_timeline": "empty-repeated-list",
        },
        "periods": {
            "timezone": LOCAL_TIMEZONE,
            "daily_reset_local_hour": HOUR_RESET_LOCAL,
            "weekly_reset": "monday-at-daily-reset",
            "finish_counters": "daily-finish-count-and-one-weekly-increment-per-day",
            "weekly_reward_claim": WEEKLY_REWARD_CLAIM_POLICY,
            "weekly_reward_time_rule_difference": (
                "client-check-helper-returns-true-for-game-server-week-0-or-1-and-action-can-send-67008-unconditionally; "
                "local-claim-requires-weekly_time-1-through-7"
            ),
            "weekly_reward_persistence": (
                "after-period-advance-claim-sets-only-weekly_reward_state; retain-weekly_time-daily_time-queue-total_explore_c; "
                "old-week-progress-does-not-carry-or-auto-claim"
            ),
        },
        "weekly_rewards": {
            "base_by_level": _WEEKLY_REWARD_ROWS,
            "weekly_time_multipliers": WEEKLY_TIME_MULTIPLIERS,
            "currency_items": [55, 54],
        },
        "algorithms": {
            "rng": RNG_ALGORITHM,
            "rng_domain": RNG_DOMAIN,
            "events": EVENT_ALGORITHM,
            "rewards": REWARD_ALGORITHM,
            "hour_validation": "positive-integer-at-most-level-time",
            "recommendation": "bonus-only-not-dispatch-gate",
            "unconfigured_rewards": "not-generated",
            "imported_queue_duration": "retain-positive-server-deadline-at-most-target-hours; historical-shortened-queues-supported",
        },
    }


RULES_SHA256 = sha256(json.dumps(
    _rules_document(), sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()

