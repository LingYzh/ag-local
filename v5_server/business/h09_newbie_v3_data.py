"""Static catalog and policy pins for modern newbie (version 3 / 59011).

This module only depends on Python standard library modules and existing static
business catalogs (`h09_newbie_task_data` and `h08_newbie_level_reward_rules`).
It performs no QA file I/O, clock reads, database access, randomness, or runtime
service registration.
"""
from __future__ import annotations

import copy
import hashlib
import json
from types import MappingProxyType
from typing import Any

from v5_server.business import h08_newbie_level_reward_rules as level_rules
from v5_server.business import h09_newbie_task_data as task_data

NEWBIE_VERSION = 3
UNLOCK_STAGE_ID = 1030007

NATIVE_WINDOW_DAYS = level_rules.NEWBIE_WINDOW_DAYS
NATIVE_WINDOW_SECONDS = level_rules.NEWBIE_WINDOW_SECONDS
SECONDS_PER_DAY = level_rules.SECONDS_PER_DAY
DAY_OFFSET_SECONDS = 10800

MIN_PHASE = 1
MAX_PHASE = 7

# Frozen Alpha-Persei-Cluster local deadline policy (2047-12-31 23:59:59 UTC)
# retained explicitly instead of guessing an unverified live 60-day expiry rule.
LOCAL_COMPLETION_POLICY = "frozen_apc_noob_end_ts_v1"
NOOB_END_TS = 2461420799

SOURCE_BUNDLE_SHA256 = task_data.SOURCE_BUNDLE_SHA256
UPSTREAM_TASK_DATA_SHA256 = task_data.DATA_SHA256
UPSTREAM_LEVEL_RULES_SHA256 = level_rules.RULES_SHA256
SCHEMA_SHA256 = level_rules.SCHEMA_SHA256

_SIGN_CFG_PIN = MappingProxyType(
    {
        "asset_name": "SignCfg.lua",
        "manifest_path": "qa/h07/current-daily-sign-20261018-root/manifest.json",
        "manifest_sha256": "5255953dace6f6a02245fe9ce56ab670fa6b96291b57a5401ec76676032a56d3",
        "manifest_source_sha256": SOURCE_BUNDLE_SHA256,
        "manifest_lua_executed": False,
        "manifest_client_started": False,
        "manifest_network_used": None,
        "raw_path": "qa/h07/current-daily-sign-20261018-root/SignCfg.lua.bytes",
        "raw_sha256": "1e4ad411d26298dc3fc7820093caae7634e42a2eecfa552df47d93cc11140225",
        "trace_path": "qa/h07/current-daily-sign-20261018-root/SignCfg.lua.traces.json",
        "trace_sha256": "3422b8fc16606074f426e2a9806fee0842ce924d8c6e22cbbaaee7117ebacf2a",
        "manifest_asset": MappingProxyType(
            {
                "name": "SignCfg.lua",
                "found": True,
                "sha256": "1e4ad411d26298dc3fc7820093caae7634e42a2eecfa552df47d93cc11140225",
                "bytes": 42184,
                "entry_name": "CAB-win64",
                "path_id": -243098709869274584,
                "object_byte_start": 237915456,
                "prototypes": 1,
                "trace_sha256": "3422b8fc16606074f426e2a9806fee0842ce924d8c6e22cbbaaee7117ebacf2a",
            }
        ),
    }
)

_GAME_SETTING_PIN = MappingProxyType(
    {
        "asset_name": "GameSetting.lua",
        "manifest_path": "qa/h07/osiris-catalog-static-20261114/manifest.json",
        "manifest_sha256": "65557c9a4fd00480b28bf2962f335d23ae1d8122586824f3ae4a232bf8452410",
        "manifest_source_sha256": SOURCE_BUNDLE_SHA256,
        "manifest_lua_executed": False,
        "manifest_client_started": False,
        "manifest_network_used": None,
        "raw_path": "qa/h07/osiris-catalog-static-20261114/GameSetting.lua.bytes",
        "raw_sha256": "42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81",
        "trace_path": "qa/h07/osiris-catalog-static-20261114/GameSetting.lua.traces.json",
        "trace_sha256": "146677d9dfe3d4e5f1ad0b36bd864d32bea41971fe5b7d4bae4af27603dfef15",
        "manifest_asset": MappingProxyType(
            {
                "name": "GameSetting.lua",
                "found": True,
                "sha256": "42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81",
                "bytes": 123079,
                "entry_name": "CAB-win64",
                "path_id": -1199967010278986121,
                "object_byte_start": 211354320,
                "prototypes": 1,
                "trace_sha256": "146677d9dfe3d4e5f1ad0b36bd864d32bea41971fe5b7d4bae4af27603dfef15",
            }
        ),
    }
)

SOURCE_PINS = tuple(task_data.SOURCE_PINS) + (_SIGN_CFG_PIN, _GAME_SETTING_PIN)

FROZEN_APC_PINS = MappingProxyType(
    {
        "qa/upstream-20261109/v5_server/save_generator.py": (
            "525dfe7481a64b43b9d923f6c493a29bc1f440b8ac49476bfba1366e69c58343"
        ),
        "qa/upstream-20261109/v5_server/new_player_service.py": (
            "4401efc50deb38b91efa6a2013756b8c02682a6762840520b8b2bb043347264c"
        ),
        "qa/upstream-20261109/v5_server/new_player_cfg.json": (
            "5eebb334fc938ade43eec5a7615525c8538a44fc12585543a1ebc92b01849e6c"
        ),
        "qa/upstream-20261109/v5_server/newbie_sign_reward_service.py": (
            "691df35f58a39514c6bbaa40b62622e09ecbdee71a5576ba4f5fa8efdf862a51"
        ),
        "qa/upstream-20261109/v5_server/newbie_level_reward_service.py": (
            "33c23edafc06bb16055d7d7d5805c297355a5e0d577e73cb11be728b62bf3ff5"
        ),
        "qa/upstream-20261109/v5_server/newbie_progress_reward_service.py": (
            "2c4f87d99f5eb1bda88eb9f2eaa770e2cb8b655341ddda5f69c6c552fd4400d0"
        ),
    }
)

# Selected 14 sign rows from SignCfg.lua referenced by NoobVersionCfg[3].noob_sign.
# Row 2014 (day=14, [1038, 1]) is omitted by native version 3; row 2015 retains
# its original id=2015 and day=15 without renumbering while sitting at slot 14.
SIGN_SLOTS = (
    MappingProxyType({"slot": 1, "id": 2001, "day": 1, "month": 0, "show_reward": "", "reward": (1037, 1)}),
    MappingProxyType({"slot": 2, "id": 2002, "day": 2, "month": 0, "show_reward": "", "reward": (5, 10)}),
    MappingProxyType({"slot": 3, "id": 2003, "day": 3, "month": 0, "show_reward": "", "reward": (5, 10)}),
    MappingProxyType({"slot": 4, "id": 2004, "day": 4, "month": 0, "show_reward": "", "reward": (11037, 18)}),
    MappingProxyType({"slot": 5, "id": 2005, "day": 5, "month": 0, "show_reward": "", "reward": (1011, 1)}),
    MappingProxyType({"slot": 6, "id": 2006, "day": 6, "month": 0, "show_reward": "", "reward": (11011, 18)}),
    MappingProxyType({"slot": 7, "id": 2007, "day": 7, "month": 0, "show_reward": "", "reward": (19, 10)}),
    MappingProxyType({"slot": 8, "id": 2008, "day": 8, "month": 0, "show_reward": "", "reward": (1019, 1)}),
    MappingProxyType({"slot": 9, "id": 2009, "day": 9, "month": 0, "show_reward": "", "reward": (11019, 18)}),
    MappingProxyType({"slot": 10, "id": 2010, "day": 10, "month": 0, "show_reward": "", "reward": (1027, 1)}),
    MappingProxyType({"slot": 11, "id": 2011, "day": 11, "month": 0, "show_reward": "", "reward": (11027, 18)}),
    MappingProxyType({"slot": 12, "id": 2012, "day": 12, "month": 0, "show_reward": "", "reward": (1080, 1)}),
    MappingProxyType({"slot": 13, "id": 2013, "day": 13, "month": 0, "show_reward": "", "reward": (11080, 18)}),
    MappingProxyType({"slot": 14, "id": 2015, "day": 15, "month": 0, "show_reward": "", "reward": (19, 10)}),
)
SIGN_COUNT = len(SIGN_SLOTS)
SIGN_SLOT_NUMBERS = tuple(row["slot"] for row in SIGN_SLOTS)
SIGN_CONFIG_IDS = tuple(row["id"] for row in SIGN_SLOTS)
SIGN_HERO_ITEM_IDS = (1037, 1011, 1019, 1027, 1080)
_SIGN_BY_SLOT = {row["slot"]: row for row in SIGN_SLOTS}

# Level reward tiers from GameSetting.levelup_reward via h08_newbie_level_reward_rules.
# Level 60 keeps raw item_id 2540999 (servant); UID allocation stays in outer bridge.
LEVEL_TIERS = tuple(sorted(level_rules.SUPPORTED_LEVELS))
LEVEL_TIER_SET = frozenset(LEVEL_TIERS)
LEVEL_REWARDS = MappingProxyType(dict(level_rules.REWARD_ROWS))
LEVEL_SERVANT_ITEM_IDS = (2540999,)

# 1-based point progress tiers from NoobVersionCfg[3].noob_task_progress_reward
# matching frozen new_player_service.py sc_59014 tier indexing (1..7).
PROGRESS_TIERS = (
    MappingProxyType({"tier_id": 1, "threshold": 10, "reward": (11039, 18)}),
    MappingProxyType({"tier_id": 2, "threshold": 20, "reward": (11039, 20)}),
    MappingProxyType({"tier_id": 3, "threshold": 30, "reward": (11039, 20)}),
    MappingProxyType({"tier_id": 4, "threshold": 45, "reward": (11039, 30)}),
    MappingProxyType({"tier_id": 5, "threshold": 60, "reward": (11039, 50)}),
    MappingProxyType({"tier_id": 6, "threshold": 75, "reward": (11039, 80)}),
    MappingProxyType({"tier_id": 7, "threshold": 90, "reward": (11039, 100)}),
)
PROGRESS_TIER_IDS = tuple(row["tier_id"] for row in PROGRESS_TIERS)
PROGRESS_TIER_ID_SET = frozenset(PROGRESS_TIER_IDS)
_PROGRESS_BY_TIER = {row["tier_id"]: row for row in PROGRESS_TIERS}

# Task ID sets from h09_newbie_task_data (version 3).
MAIN_TASK_TYPE = 603
ADVANCED_TASK_TYPES = (604, 605, 606)
OFFER_TASK_TYPE = 10

_NOOB_V3_RAW = task_data.get_version(NEWBIE_VERSION, strict=True)
MAIN_TASK_IDS = tuple(sorted(task_data.TYPE_TASK_IDS[MAIN_TASK_TYPE]))
MAIN_TASK_ID_SET = frozenset(MAIN_TASK_IDS)

ADVANCED_TASK_IDS = tuple(
    sorted(
        tid
        for task_type in ADVANCED_TASK_TYPES
        for tid in task_data.TYPE_TASK_IDS[task_type]
    )
)
ADVANCED_TASK_ID_SET = frozenset(ADVANCED_TASK_IDS)

CURRICULUM_TASK_IDS = tuple(sorted(MAIN_TASK_ID_SET | ADVANCED_TASK_ID_SET))
CURRICULUM_TASK_ID_SET = frozenset(CURRICULUM_TASK_IDS)

OFFER_TASK_IDS = tuple(sorted(task_data.TYPE_TASK_IDS[OFFER_TASK_TYPE]))
OFFER_TASK_ID_SET = frozenset(OFFER_TASK_IDS)


def _plain_json(value: Any) -> Any:
    if isinstance(value, MappingProxyType):
        return {k: _plain_json(v) for k, v in value.items()}
    if isinstance(value, dict):
        return {k: _plain_json(v) for k, v in value.items()}
    if isinstance(value, tuple):
        return [_plain_json(v) for v in value]
    if isinstance(value, list):
        return [_plain_json(v) for v in value]
    return value


def _freeze_json(value: Any) -> Any:
    """Recursively freeze a JSON tree without changing its canonical JSON form."""
    if isinstance(value, MappingProxyType):
        return MappingProxyType({k: _freeze_json(v) for k, v in value.items()})
    if isinstance(value, dict):
        return MappingProxyType({k: _freeze_json(v) for k, v in value.items()})
    if isinstance(value, (tuple, list)):
        return tuple(_freeze_json(v) for v in value)
    return value


def _require_strict_int(value: Any, label: str) -> int:
    if type(value) is not int:
        raise ValueError(f"newbie-v3-data-{label}-must-be-int")
    return value


def _canonical_sha256(obj: Any) -> str:
    encoded = json.dumps(
        _plain_json(obj),
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


DATA_DOCUMENT = _freeze_json({
    "newbie_version": NEWBIE_VERSION,
    "unlock_stage_id": UNLOCK_STAGE_ID,
    "native_window_days": NATIVE_WINDOW_DAYS,
    "native_window_seconds": NATIVE_WINDOW_SECONDS,
    "local_completion_policy": LOCAL_COMPLETION_POLICY,
    "noob_end_ts": NOOB_END_TS,
    "day_boundary": "utc+8_05_00_(ts+10800)//86400",
    "phase_bounds": [MIN_PHASE, MAX_PHASE],
    "source_bundle_sha256": SOURCE_BUNDLE_SHA256,
    "upstream_task_data_sha256": UPSTREAM_TASK_DATA_SHA256,
    "upstream_level_rules_sha256": UPSTREAM_LEVEL_RULES_SHA256,
    "schema_sha256": SCHEMA_SHA256,
    "source_pins": _plain_json(SOURCE_PINS),
    "frozen_apc_pins": _plain_json(FROZEN_APC_PINS),
    "noob_version_3": copy.deepcopy(_NOOB_V3_RAW),
    "sign_slots": _plain_json(SIGN_SLOTS),
    "level_rewards": [[lvl, list(LEVEL_REWARDS[lvl])] for lvl in LEVEL_TIERS],
    "progress_tiers": _plain_json(PROGRESS_TIERS),
    "main_task_type": MAIN_TASK_TYPE,
    "main_task_ids": list(MAIN_TASK_IDS),
    "advanced_task_types": list(ADVANCED_TASK_TYPES),
    "advanced_task_ids": list(ADVANCED_TASK_IDS),
    "curriculum_task_ids": list(CURRICULUM_TASK_IDS),
    "offer_task_type": OFFER_TASK_TYPE,
    "offer_task_ids": list(OFFER_TASK_IDS),
    "policy_notes": {
        "completion_window_differs_from_native_60d": (
            "Qualification uses completed_time window (default local NOOB_END_TS=2461420799 "
            "or captured completed_time), while GameSetting.newbie_time_limit=[60] is pinned "
            "as documented native baseline."
        ),
        "raw_rewards_only": (
            "Pure claims return raw configured rewards (sign heroes 1037/1011/1019/1027/1080 "
            "and level-60 servant 2540999); duplicate-to-18-fragment conversion, servant UID "
            "allocation, wallet/profile updates, and paid newbie_recharge_reward remain outer."
        ),
        "offer_tasks_excluded_from_curriculum_graduation": (
            "Type 10 offers (110001..110015) are tracked as a separate 15-task family and "
            "are not required by curriculum graduation (315 IDs = 91 main + 224 advanced)."
        ),
    },
})
DATA_SHA256 = _canonical_sha256(DATA_DOCUMENT)


def get_version_3() -> dict[str, Any]:
    """Return a detached copy of native NoobVersionCfg row 3."""
    return copy.deepcopy(_NOOB_V3_RAW)


def get_source_pins() -> list[dict[str, Any]]:
    """Return detached source manifest and hash pin records."""
    return _plain_json(SOURCE_PINS)


def get_sign_slot(slot: int, *, strict: bool = True) -> dict[str, Any] | None:
    """Return detached SignCfg slot row (1..14) without renumbering day/id."""
    clean_slot = _require_strict_int(slot, "sign_slot")
    row = _SIGN_BY_SLOT.get(clean_slot)
    if row is None:
        if strict:
            raise ValueError(f"newbie-v3-data-unknown-sign-slot:{clean_slot}")
        return None
    out = _plain_json(row)
    out["reward"] = list(row["reward"])
    return out


def get_sign_reward(slot: int) -> list[dict[str, int]]:
    """Return raw reward_list entry [{'id': item_id, 'num': count}] for slot 1..14."""
    row = get_sign_slot(slot, strict=True)
    assert row is not None
    item_id, amount = row["reward"]
    return [{"id": item_id, "num": amount}]


def get_level_reward(level: int, *, strict: bool = True) -> list[dict[str, int]] | None:
    """Return raw reward_list entry for level tier (20/30/40/50/60)."""
    clean_level = _require_strict_int(level, "level")
    pair = LEVEL_REWARDS.get(clean_level)
    if pair is None:
        if strict:
            raise ValueError(f"newbie-v3-data-unknown-level:{clean_level}")
        return None
    return [{"id": pair[0], "num": pair[1]}]


def get_progress_tier(tier_id: int, *, strict: bool = True) -> dict[str, Any] | None:
    """Return detached progress reward tier (1..7) with threshold and raw rewards."""
    clean_tier = _require_strict_int(tier_id, "tier_id")
    row = _PROGRESS_BY_TIER.get(clean_tier)
    if row is None:
        if strict:
            raise ValueError(f"newbie-v3-data-unknown-progress-tier:{clean_tier}")
        return None
    item_id, amount = row["reward"]
    return {
        "tier_id": clean_tier,
        "threshold": row["threshold"],
        "reward": [item_id, amount],
        "rewards": [{"id": item_id, "num": amount}],
    }


def get_progress_reward(tier_id: int) -> list[dict[str, int]]:
    """Return raw reward_list entry [{'id': 11039, 'num': count}] for tier 1..7."""
    tier = get_progress_tier(tier_id, strict=True)
    assert tier is not None
    return copy.deepcopy(tier["rewards"])


def get_catalog_contract() -> dict[str, Any]:
    """Return a detached canonical snapshot of DATA_DOCUMENT plus DATA_SHA256."""
    doc = _plain_json(DATA_DOCUMENT)
    doc["data_sha256"] = DATA_SHA256
    return doc


__all__ = [
    "ADVANCED_TASK_IDS",
    "ADVANCED_TASK_ID_SET",
    "ADVANCED_TASK_TYPES",
    "CURRICULUM_TASK_IDS",
    "CURRICULUM_TASK_ID_SET",
    "DATA_DOCUMENT",
    "DATA_SHA256",
    "DAY_OFFSET_SECONDS",
    "FROZEN_APC_PINS",
    "LEVEL_REWARDS",
    "LEVEL_SERVANT_ITEM_IDS",
    "LEVEL_TIERS",
    "LEVEL_TIER_SET",
    "LOCAL_COMPLETION_POLICY",
    "MAIN_TASK_IDS",
    "MAIN_TASK_ID_SET",
    "MAIN_TASK_TYPE",
    "MAX_PHASE",
    "MIN_PHASE",
    "NATIVE_WINDOW_DAYS",
    "NATIVE_WINDOW_SECONDS",
    "NEWBIE_VERSION",
    "NOOB_END_TS",
    "OFFER_TASK_IDS",
    "OFFER_TASK_ID_SET",
    "OFFER_TASK_TYPE",
    "PROGRESS_TIERS",
    "PROGRESS_TIER_IDS",
    "PROGRESS_TIER_ID_SET",
    "SCHEMA_SHA256",
    "SECONDS_PER_DAY",
    "SIGN_CONFIG_IDS",
    "SIGN_COUNT",
    "SIGN_HERO_ITEM_IDS",
    "SIGN_SLOTS",
    "SIGN_SLOT_NUMBERS",
    "SOURCE_BUNDLE_SHA256",
    "SOURCE_PINS",
    "UNLOCK_STAGE_ID",
    "UPSTREAM_LEVEL_RULES_SHA256",
    "UPSTREAM_TASK_DATA_SHA256",
    "get_catalog_contract",
    "get_level_reward",
    "get_progress_reward",
    "get_progress_tier",
    "get_sign_reward",
    "get_sign_slot",
    "get_source_pins",
    "get_version_3",
]
