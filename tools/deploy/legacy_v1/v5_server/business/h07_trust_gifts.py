"""Pure rules recovered from the current H07 client bundle for trust gifts/upgrades.

This module deliberately owns no inventory or persistence. Callers validate and
commit the item transaction around these deterministic projections.
"""

from __future__ import annotations

import copy
import hashlib
import json
from typing import Any


SOURCE_SHA256 = {
    "bundle": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
    "OFFICIAL_ROLE_DETAIL_CAPTURE": "94971e1304aa2c6541379e223113a777a27ba4c9139cc030406cc1ddd6f22d11",
    "ArchiveAction.lua": "f33a6bf774bdc1d21594253b7ae0a9975dfe9ba67a38dbd297f1895472a0c313",
    "HeroData.lua": "d18ac9a3f7856a31fb1cf9dfb3f0ace3ee5de7c3a030b4b2941b0e1dcee4a507",
    "HeroTrustCfg.lua": "6ac274e036a8c8b8bd4bf7e497d7bb4c021a780d7cd4fa3e9d8a6fd530f6aac4",
    "HeroTrustLevelCfg.lua": "e22e4b0a0b0e02d090581fbe79976abaaf8d5658ec25c97e7e423b85af595b26",
    "HeroTrustMoodCfg.lua": "63382b0209441574d56987df34d564bf3a3991ab1f82520ab30fab5110728067",
    "BackHomeCfg.lua": "3bbf853bc475c4d40b4a29d0d697b712ccd1f7cca4ea24bd3fd90b1f4d27c938",
    "BackHomeFurniture.lua": "6f8b6ba1c60a1c3256e0793a88d49fa822d24230d32f3b6f4ac1b758e4199e5a",
    "ItemCfg.lua": "dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09",
    "GameSetting.lua": "42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81",
    "ConditionCfg.lua": "22ab87299cd856bfc7a0fb8e2b447883668ca51a25ba1815f72deb8f103ed580",
    "P08Support.lua": "b5c1c80a3408c48b134fd225d9e9c6d3447de26d2145050be7390043658bf65f",
    "HeroTools.lua": "7116103716b455f65a77ce0a7a6d9b3157e5c07447425ba148d7d23829ec6d30",
    "HeroCfg.lua": "a506de2244fc4b9b8f88dfad45ec5445c83a07df4e3b8b876f8b7d4c152e414f",
    "HeroRecordCfg.lua": "d4dd9c9016b12bf4fc3d7f7a331305f74c6c8e543bf2b5c2d4f06e2f49eaad0c",
    "HeroFileGiftPage.lua": "b9f9cc122ad7722f95a8237665e65b3c48ae1324b7d3e20bf45fa62854718b02",
    "BattleTeachData.lua": "1205e2462eab30d3cfb41e8fa49ad87a3e4776fcc90ec61979dbfbda5c9eefcc",
    "DormData.lua": "bddc73c8cc0aa8bd00023dc8bfa7ae49e802d79ce31f86691b186420ed3f2e6e",
    "DormDataTemplate.lua": "5f464511b05aad9d677b1e56561c5a4a4914191d70e8896919ef6cabe10742b9",
}

_HERO_ARCHIVE_IDS = {
    1011: 1011,
    1019: 1019,
    1022: 1022,
    1028: 1028,
    1033: 1033,
    1039: 1039,
    1041: 1041,
    1048: 1048,
    1049: 1049,
    1050: 1050,
    1066: 1066,
    1075: 1075,
    1081: 1081,
    1084: 1084,
    1093: 1093,
    1095: 1095,
    1099: 1099,
    1111: 1011,
    1119: 1019,
    1127: 1027,
    1133: 1033,
    1139: 1039,
    1148: 1048,
    1150: 1050,
    1184: 1084,
    1199: 1099,
    1284: 1084,
}
_HERO_IDS = frozenset(_HERO_ARCHIVE_IDS)

_LEVEL_EXP_CAPS = {1: 1500, 2: 1700, 3: 2300, 4: 2500, 5: 0}
_LEVEL_SUBTYPE2_GIFTS = {
    1: (30012, 30013),
    2: (30013, 30014),
    3: (30014, 30015),
    4: (30015,),
    5: (30015,),
}
_MOOD_RATES = {1: 1000, 2: 1100, 3: 1300}
_MOOD_RATE_SCALE = 1000
_SUBTYPE1_GIFT_BASE_EXP = 20
_SUBTYPE2_GIFT_BASE_EXP = {30012: 40, 30013: 80, 30014: 160, 30015: 320}
_SUBTYPE1_GIFT_IDS = tuple(range(50001, 50037)) + tuple(range(50039, 50067))
_GIFT_EXP_BASE = {
    **{item_id: _SUBTYPE1_GIFT_BASE_EXP for item_id in _SUBTYPE1_GIFT_IDS},
    **_SUBTYPE2_GIFT_BASE_EXP,
}

_STUDY_STAGE_BY_HERO = {
    1011: 4031011,
    1019: 4031019,
    1022: 4031022,
    1028: 4031028,
    1033: 4031033,
    1039: 4031039,
    1041: 4031041,
    1048: 4031048,
    1049: 4031049,
    1050: 4031050,
    1066: 4031066,
    1075: 4031075,
    1081: 4031081,
    1084: 4031084,
    1093: 4031093,
    1095: 4031095,
    1099: 4031099,
    1111: 4031111,
    1119: 4031119,
    1127: 4031127,
    1133: 4031133,
    1139: 4031139,
    1148: 4031148,
    1150: 4031150,
    1184: 4031184,
    1199: 4031199,
    1284: 4031284,
}
_MASTERY_LEVEL_MAX = 100

_UPGRADE_CONDITIONS_BY_LEVEL = {
    1: (2101, 5108),
    2: (5101, 5109),
    3: (5102, 5110),
    4: (5103, 5111),
    5: (),
}
_CONDITION_CFG = {
    2101: (1008, ()),
    5101: (1004, (20,)),
    5102: (1004, (50,)),
    5103: (1004, (100,)),
    5108: (8023, (1,)),
    5109: (8023, (2,)),
    5110: (8023, (3,)),
    5111: (8023, (4,)),
}
_LEVEL1_TO3_REWARDS = {1: (1, 50), 2: (1, 80), 3: (1, 100)}
_LEVEL4_REWARD_BY_HERO = {
    1011: (950016, 1),
    1019: (950023, 1),
    1022: (950039, 1),
    1028: (950018, 1),
    1033: (950034, 1),
    1039: (950020, 1),
    1041: (950017, 1),
    1048: (950009, 1),
    1049: (950036, 1),
    1050: (950027, 1),
    1066: (950010, 1),
    1075: (950030, 1),
    1081: (950025, 1),
    1084: (950043, 1),
    1093: (950026, 1),
    1095: (950037, 1),
    1099: (950013, 1),
    1111: (950015, 1),
    1119: (950022, 1),
    1127: (950019, 1),
    1133: (950029, 1),
    1139: (950021, 1),
    1148: (950014, 1),
    1150: (950028, 1),
    1184: (1, 800),
    1199: (950007, 1),
    1284: (1, 800),
}
# Each exact HeroTrustCfg reward is present in current BackHomeFurniture,
# absent from ItemCfg, and uses the same furniture inventory as sampled 950037.
# This is a table intersection, never an ID-prefix classification.
FURNITURE_REWARD_IDS = frozenset({
    950007, 950009, 950010, 950013, 950014, 950015, 950016, 950017, 950018,
    950019, 950020, 950021, 950022, 950023, 950025, 950026, 950027, 950028,
    950029, 950030, 950034, 950036, 950037, 950039, 950043,
})


def _rules_metadata() -> dict[str, Any]:
    hero_rules = []
    for hero_id in sorted(_HERO_IDS):
        levels = []
        for level in range(1, 6):
            if level <= 3:
                reward = _LEVEL1_TO3_REWARDS[level]
            elif level == 4:
                reward = _LEVEL4_REWARD_BY_HERO[hero_id]
            else:
                reward = ()
            levels.append(
                [
                    level,
                    list(_UPGRADE_CONDITIONS_BY_LEVEL[level]),
                    list(reward),
                ]
            )
        hero_rules.append([hero_id, _HERO_ARCHIVE_IDS[hero_id], _STUDY_STAGE_BY_HERO[hero_id], levels])

    return {
        "hero_rules": hero_rules,
        "level_exp_caps": [[level, _LEVEL_EXP_CAPS[level]] for level in sorted(_LEVEL_EXP_CAPS)],
        "subtype2_gift_lists": [
            [level, list(_LEVEL_SUBTYPE2_GIFTS[level])] for level in sorted(_LEVEL_SUBTYPE2_GIFTS)
        ],
        "mood_rates": [[mood, _MOOD_RATES[mood]] for mood in sorted(_MOOD_RATES)],
        "mood_rate_scale": _MOOD_RATE_SCALE,
        "gift_base_exp": [[item_id, _GIFT_EXP_BASE[item_id]] for item_id in sorted(_GIFT_EXP_BASE)],
        "gift_item_subtypes": [
            [[item_id, 1] for item_id in _SUBTYPE1_GIFT_IDS]
            + [[item_id, 2] for item_id in sorted(_SUBTYPE2_GIFT_BASE_EXP)]
        ][0],
        "condition_cfg": [
            [condition_id, condition_type, list(params)]
            for condition_id, (condition_type, params) in sorted(_CONDITION_CFG.items())
        ],
        "mastery_level_max": _MASTERY_LEVEL_MAX,
        "trust_upgrade_exp_comparator": 2,
        "trust_gift_exp_clamp": 1,
        "trust_max_level": 5,
        "supported_upgrade_reward_item_ids": [1, *sorted(FURNITURE_REWARD_IDS)],
        "supported_furniture_reward_item_ids": sorted(FURNITURE_REWARD_IDS),
    }


RULES_SHA256 = hashlib.sha256(
    json.dumps(_rules_metadata(), sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
).hexdigest()


def supported_item_ids() -> set[int]:
    """Return the item IDs present in current trust gift metadata."""
    return set(_GIFT_EXP_BASE)


def supported_hero_ids() -> set[int]:
    """Return all heroes present in the current HeroTrustCfg table."""
    return set(_HERO_IDS)


def _fail(code: str) -> None:
    raise ValueError(f"trust-{code}")


def _uint(value: Any, code: str, *, positive: bool = False) -> int:
    if type(value) is not int or value < (1 if positive else 0) or value > 0xFFFFFFFF:
        _fail(code)
    return value


def _hero_id(value: Any) -> int:
    value = _uint(value, "hero-id", positive=True)
    if value not in _HERO_IDS:
        _fail("hero-unsupported")
    return value


def _trust_state(trust: Any, *, mood_required: bool) -> tuple[dict[str, Any], int, int, int | None]:
    if type(trust) is not dict or "level" not in trust or "exp" not in trust:
        _fail("trust-state")
    level = _uint(trust["level"], "trust-level", positive=True)
    exp = _uint(trust["exp"], "trust-exp")
    if level not in _LEVEL_EXP_CAPS or exp > _LEVEL_EXP_CAPS[level]:
        _fail("trust-state")

    mood: int | None = None
    if mood_required:
        if "mood" not in trust:
            _fail("trust-mood")
        mood = _uint(trust["mood"], "trust-mood", positive=True)
        if mood not in _MOOD_RATES:
            _fail("trust-mood")

    try:
        copied = copy.deepcopy(trust)
    except Exception:
        _fail("trust-state")
    if type(copied) is not dict:
        _fail("trust-state")
    return copied, level, exp, mood


def trust_gift(hero_id: int, trust: dict, items: list[dict]) -> dict:
    """Project a trust gift onto a copied trust record; inventory is caller-owned."""
    _hero_id(hero_id)
    updated, level, exp, mood = _trust_state(trust, mood_required=True)
    if level >= 5:
        _fail("level-max")
    cap = _LEVEL_EXP_CAPS[level]
    if exp >= cap:
        _fail("exp-full")

    if type(items) is not list or not 1 <= len(items) <= 32:
        _fail("items")
    seen: set[int] = set()
    added_exp = 0
    for item in items:
        if type(item) is not dict or set(item) != {"id", "num"}:
            _fail("item-shape")
        item_id = _uint(item["id"], "item-id", positive=True)
        num = _uint(item["num"], "item-num", positive=True)
        if item_id in seen:
            _fail("item-duplicate")
        seen.add(item_id)
        base_exp = _GIFT_EXP_BASE.get(item_id)
        if base_exp is None:
            _fail("item-unsupported")
        if item_id in _SUBTYPE2_GIFT_BASE_EXP and item_id not in _LEVEL_SUBTYPE2_GIFTS[level]:
            _fail("item-level")
        per_unit_exp = (base_exp * _MOOD_RATES[mood]) // _MOOD_RATE_SCALE
        added_exp += per_unit_exp * num

    updated["exp"] = min(cap, exp + added_exp)
    return updated


def _provider(context: Any, command_id: int) -> dict[str, Any]:
    if type(context) is not dict:
        _fail("state-unavailable")
    command_keys = [key for key in (command_id, str(command_id)) if key in context]
    if not command_keys:
        _fail("state-unavailable")
    if len(command_keys) > 1:
        _fail("state-ambiguous")
    provider = context[command_keys[0]]
    if type(provider) is not dict:
        _fail("state-invalid")
    return provider


def _teaching_clear_times(context: Any, hero_id: int, stage_id: int) -> int:
    provider = _provider(context, 47003)
    rows = provider.get("hero_teaching_list", [])
    if type(rows) is not list:
        _fail("state-invalid")

    hero_rows: list[dict[str, Any]] = []
    seen_heroes: set[int] = set()
    for row in rows:
        if type(row) is not dict or "hero_id" not in row:
            _fail("state-invalid")
        row_hero_id = _uint(row["hero_id"], "state-invalid", positive=True)
        if row_hero_id in seen_heroes:
            _fail("state-ambiguous")
        seen_heroes.add(row_hero_id)
        if row_hero_id == hero_id:
            hero_rows.append(row)
    if not hero_rows:
        return 0

    stage_rows = hero_rows[0].get("stage_list", [])
    if type(stage_rows) is not list:
        _fail("state-invalid")
    seen_stages: set[int] = set()
    target_clear_times = 0
    for row in stage_rows:
        if type(row) is not dict or "id" not in row or "clear_times" not in row:
            _fail("state-invalid")
        row_stage_id = _uint(row["id"], "state-invalid", positive=True)
        clear_times = _uint(row["clear_times"], "state-invalid")
        if row_stage_id in seen_stages:
            _fail("state-ambiguous")
        seen_stages.add(row_stage_id)
        if row_stage_id == stage_id:
            target_clear_times = clear_times
    return target_clear_times


def _dorm_total_feed_times(context: Any, hero_id: int) -> int:
    provider = _provider(context, 58001)
    rows = provider.get("backhome_hero", [])
    if type(rows) is not list:
        _fail("state-invalid")

    archive_id = _HERO_ARCHIVE_IDS[hero_id]
    matches: list[dict[str, Any]] = []
    for row in rows:
        if type(row) is not dict or "archives_id" not in row:
            _fail("state-invalid")
        row_archive_id = _uint(row["archives_id"], "state-invalid", positive=True)
        if row_archive_id == archive_id:
            matches.append(row)
    if len(matches) > 1:
        _fail("state-ambiguous")
    if not matches:
        return 0

    total = matches[0].get("total_feed_times", 0)
    return _uint(total, "state-invalid")


def _hero_clear_times(hero_id: int, hero: Any) -> int:
    if type(hero) is not dict:
        _fail("hero-state")
    hero_base = hero.get("hero_base_info")
    if type(hero_base) is not dict or "id" not in hero_base:
        _fail("hero-state")
    if _uint(hero_base["id"], "hero-state", positive=True) != hero_id:
        _fail("hero-mismatch")
    if "clear_times" not in hero:
        _fail("hero-state")
    return _uint(hero["clear_times"], "hero-state")


def _condition_met(condition_id: int, hero_id: int, clear_times: int, context: Any) -> bool:
    condition = _CONDITION_CFG.get(condition_id)
    if condition is None:
        _fail("condition-unsupported")
    condition_type, params = condition
    if condition_type == 1004:
        proficiency = min(clear_times, _MASTERY_LEVEL_MAX)
        return proficiency >= params[0]
    if condition_type == 1008:
        stage_id = _STUDY_STAGE_BY_HERO[hero_id]
        return _teaching_clear_times(context, hero_id, stage_id) > 0
    if condition_type == 8023:
        return _dorm_total_feed_times(context, hero_id) >= params[0]
    _fail("condition-unsupported")


def trust_upgrade(
    hero_id: int,
    hero: dict,
    archive: dict,
    trust: dict,
    *,
    context: dict | None = None,
) -> tuple[dict, list[dict[str, int]]]:
    """Project a trust level-up, including every current configured condition.

    The archive record is part of the caller's transaction contract. Current
    upgrade predicates do not inspect its fields; dorm predicates resolve the
    base archive ID through HeroRecordCfg metadata above.
    """
    hero_id = _hero_id(hero_id)
    if type(archive) is not dict:
        _fail("archive-state")
    updated, level, exp, _ = _trust_state(trust, mood_required=False)
    if level >= 5:
        _fail("level-max")
    if exp < _LEVEL_EXP_CAPS[level]:
        _fail("exp-required")

    clear_times = _hero_clear_times(hero_id, hero)
    conditions = _UPGRADE_CONDITIONS_BY_LEVEL[level]
    condition_results = [
        _condition_met(condition_id, hero_id, clear_times, context)
        for condition_id in conditions
    ]
    if not all(condition_results):
        _fail("condition-unmet")

    if level <= 3:
        reward_id, reward_num = _LEVEL1_TO3_REWARDS[level]
    else:
        reward_id, reward_num = _LEVEL4_REWARD_BY_HERO[hero_id]
    if reward_id != 1 and reward_id not in FURNITURE_REWARD_IDS:
        _fail("upgrade-reward-state-unavailable")
    updated["level"] = level + 1
    updated["exp"] = 0
    return updated, [{"id": reward_id, "num": reward_num}]


__all__ = [
    "RULES_SHA256",
    "SOURCE_SHA256",
    "FURNITURE_REWARD_IDS",
    "supported_hero_ids",
    "supported_item_ids",
    "trust_gift",
    "trust_upgrade",
]
