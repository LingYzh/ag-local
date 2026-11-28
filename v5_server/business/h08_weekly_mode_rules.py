"""Static local rules for the captured Mythic Final and Dream Challenge flows.

The configuration constants below are projections of the frozen resource321
scriptsbundle (SHA256 d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019).
Mythic Final stages are bound to the active local 44021 roster. Dream Challenge
is bounded to advance 102. No Lua is executed and no official progress, claims,
inventory grants, or ranking state is imported.
"""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from v5_server.business import h09_dream_advance_rules as advance_rules
from v5_server.business import h09_mythic_normal_rules as normal_rules
from v5_server.business import h09_dream_normal_data as dream_normal_data
from v5_server.business import h09_dream_normal_rules as dream_normal_rules
from copy import copy
from types import MappingProxyType
from v5_server.network.codec import Codec, CodecError, Field


PROVIDER_COMMAND = 45101
EXTRA_PROVIDER_COMMANDS = (44007, 44009, 44019, 44023, 45001, 45201)
DEPENDENCY_PROVIDER_COMMANDS = (44009, 44019, 44021, 44023, 45001, 45201)
TRANSACTION_KINDS = frozenset({
    "weekly_mode_select", "weekly_boss_select", "weekly_boss_complete",
    "weekly_black_zone_complete", "weekly_mode_reset", "weekly_boss_reset",
    "weekly_black_zone_select", "weekly_black_zone_stage_complete",
    "weekly_black_zone_claim", "weekly_dream_claim",
    "weekly_black_zone_reset",
    "weekly_boss_team",
    "weekly_normal_select", "weekly_normal_read", "weekly_normal_begin", "weekly_normal_complete", "weekly_normal_claim",
    "weekly_dream_normal_begin", "weekly_dream_normal_complete",
    "weekly_dream_normal_reset", "weekly_dream_normal_claim",
})

def apply_codec_extensions(codec):
    """Frozen caller fields and APC's explicitly local p45 compatibility wire."""
    if not isinstance(codec, Codec) or type(getattr(codec, 'messages', None)) is not MappingProxyType:
        raise CodecError('invalid weekly extension codec')
    fields = {}
    for cmd, target in ((45108, 'id'), (45110, 'group_id')):
        fields[f'p45_pb.cs_{cmd}'] = (Field(target, 1, 'uint32', 'required', None),
                                      Field('heroes_cfg', 2, 'uint32', 'repeated', None))
        fields[f'p45_pb.sc_{cmd+1}'] = (Field('result', 1, 'uint32', 'required', None),)
    messages = dict(codec.messages)
    for name, definition in fields.items():
        if name in messages and messages[name] != definition:
            raise CodecError('weekly codec extension collision')
        messages[name] = definition
    clone = copy(codec); clone.messages = MappingProxyType(messages)
    return clone
RPC_SPECS: dict = {}
NO_TASK_EFFECT = True
RESULT_ONLY_RESPONSE = True
NOTIFY_PROVIDER = False

MODE_SELECT = 102
MODE_VALUE = 2
# Local menu compatibility window only. The frozen client requires a future
# absolute deadline; the official cycle cadence and reward rollover are unknown.
# Re-arm from a persisted explicit selection, never from an observation clock.
LOCAL_MENU_WINDOW_SECONDS = 7 * 24 * 60 * 60
FINAL_MYTHIC_DIFFICULTY = 1
FINAL_MYTHIC_STAGE_ID = 3028001
FINAL_MYTHIC_WIRE_DEST = 0
FINAL_MYTHIC_TEAM_NUM = 1
FINAL_MYTHIC_CLEAR_STATE = 1
FINAL_MYTHIC_TIME_LIMIT = 300

# Frozen resource321 MythicFinalCfg, BossChallengeAdvanceCfg, DropCfg and ItemCfg.
# Audited extraction: 810fd44f69de26b4c9c8b769e1460d3d47058f0e35153e474c6a270f56c19c9d.
BLACK_ZONE_RULES = {1: {'rewards': [{'id': 43, 'num': 60},
                 {'id': 41301, 'num': 2},
                 {'id': 25, 'num': 150},
                 {'id': 40701, 'num': 4}],
     'stage_groups': ((3028001,),),
     'team_num': 1,
     'time_limit': 300},
 2: {'rewards': [{'id': 43, 'num': 60},
                 {'id': 41301, 'num': 2},
                 {'id': 25, 'num': 150},
                 {'id': 40701, 'num': 4}],
     'stage_groups': ((3028002,),),
     'team_num': 1,
     'time_limit': 300},
 3: {'rewards': [{'id': 43, 'num': 60},
                 {'id': 41301, 'num': 2},
                 {'id': 25, 'num': 150},
                 {'id': 40701, 'num': 4}],
     'stage_groups': ((3028003,),),
     'team_num': 1,
     'time_limit': 300},
 4: {'rewards': [{'id': 43, 'num': 60},
                 {'id': 41301, 'num': 2},
                 {'id': 25, 'num': 150},
                 {'id': 40701, 'num': 4}],
     'stage_groups': ((3028004,),),
     'team_num': 1,
     'time_limit': 300},
 5: {'rewards': [{'id': 43, 'num': 100},
                 {'id': 41301, 'num': 2},
                 {'id': 25, 'num': 150},
                 {'id': 40701, 'num': 4}],
     'stage_groups': ((3028005,),),
     'team_num': 1,
     'time_limit': 300},
 6: {'rewards': [{'id': 43, 'num': 60}, {'id': 41301, 'num': 1}, {'id': 41302, 'num': 1}],
     'stage_groups': ((3028006,),),
     'team_num': 1,
     'time_limit': 300},
 7: {'rewards': [{'id': 43, 'num': 60}, {'id': 41301, 'num': 1}, {'id': 41302, 'num': 1}],
     'stage_groups': ((3028007,),),
     'team_num': 1,
     'time_limit': 300},
 8: {'rewards': [{'id': 43, 'num': 60}, {'id': 41301, 'num': 1}, {'id': 41302, 'num': 1}],
     'stage_groups': ((3028008,),),
     'team_num': 1,
     'time_limit': 300},
 9: {'rewards': [{'id': 43, 'num': 60}, {'id': 41301, 'num': 1}, {'id': 41302, 'num': 1}],
     'stage_groups': ((3028009,),),
     'team_num': 1,
     'time_limit': 300},
 10: {'rewards': [{'id': 43, 'num': 100},
                  {'id': 41301, 'num': 1},
                  {'id': 41302, 'num': 2},
                  {'id': 41303, 'num': 2}],
      'stage_groups': ((3028010,),),
      'team_num': 1,
      'time_limit': 300},
 11: {'rewards': [{'id': 43, 'num': 60}, {'id': 41301, 'num': 1}, {'id': 41302, 'num': 1}],
      'stage_groups': ((3028011,),),
      'team_num': 1,
      'time_limit': 300},
 12: {'rewards': [{'id': 43, 'num': 60}, {'id': 41301, 'num': 1}, {'id': 41302, 'num': 1}],
      'stage_groups': ((3028012,),),
      'team_num': 1,
      'time_limit': 300},
 13: {'rewards': [{'id': 43, 'num': 60}, {'id': 41301, 'num': 1}, {'id': 41302, 'num': 1}],
      'stage_groups': ((3028013,),),
      'team_num': 1,
      'time_limit': 300},
 14: {'rewards': [{'id': 43, 'num': 60}, {'id': 41301, 'num': 1}, {'id': 41302, 'num': 1}],
      'stage_groups': ((3028014,),),
      'team_num': 1,
      'time_limit': 300},
 15: {'rewards': [{'id': 43, 'num': 100},
                  {'id': 41301, 'num': 1},
                  {'id': 41302, 'num': 2},
                  {'id': 41303, 'num': 2}],
      'stage_groups': ((3028015,),),
      'team_num': 1,
      'time_limit': 300},
 16: {'rewards': [{'id': 43, 'num': 60}, {'id': 41301, 'num': 1}, {'id': 41302, 'num': 1}],
      'stage_groups': ((3028016,),),
      'team_num': 1,
      'time_limit': 300},
 17: {'rewards': [{'id': 43, 'num': 60}, {'id': 41301, 'num': 1}, {'id': 41302, 'num': 1}],
      'stage_groups': ((3028017,),),
      'team_num': 1,
      'time_limit': 300},
 18: {'rewards': [{'id': 43, 'num': 60}, {'id': 41301, 'num': 1}, {'id': 41302, 'num': 1}],
      'stage_groups': ((3028018,),),
      'team_num': 1,
      'time_limit': 300},
 19: {'rewards': [{'id': 43, 'num': 60}, {'id': 41301, 'num': 1}, {'id': 41302, 'num': 1}],
      'stage_groups': ((3028019,),),
      'team_num': 1,
      'time_limit': 300},
 20: {'rewards': [{'id': 43, 'num': 100},
                  {'id': 41301, 'num': 1},
                  {'id': 41302, 'num': 2},
                  {'id': 41303, 'num': 2}],
      'stage_groups': ((3028051, 3028052),
                       (3028053, 3028054),
                       (3028055, 3028056),
                       (3028057, 3028058)),
      'team_num': 2,
      'time_limit': 300},
 21: {'rewards': [{'id': 43, 'num': 60}, {'id': 41301, 'num': 1}, {'id': 41302, 'num': 1}],
      'stage_groups': ((3028022, 3028023),),
      'team_num': 2,
      'time_limit': 300},
 22: {'rewards': [{'id': 43, 'num': 60}, {'id': 41301, 'num': 1}, {'id': 41302, 'num': 1}],
      'stage_groups': ((3028024, 3028025),),
      'team_num': 2,
      'time_limit': 300},
 23: {'rewards': [{'id': 43, 'num': 60}, {'id': 41301, 'num': 1}, {'id': 41302, 'num': 1}],
      'stage_groups': ((3028026, 3028027),),
      'team_num': 2,
      'time_limit': 300},
 24: {'rewards': [{'id': 43, 'num': 60}, {'id': 41301, 'num': 1}, {'id': 41302, 'num': 1}],
      'stage_groups': ((3028028, 3028029),),
      'team_num': 2,
      'time_limit': 300},
 25: {'rewards': [{'id': 43, 'num': 100},
                  {'id': 41301, 'num': 1},
                  {'id': 41302, 'num': 2},
                  {'id': 41303, 'num': 2}],
      'stage_groups': ((3028051, 3028052),
                       (3028053, 3028054),
                       (3028055, 3028056),
                       (3028057, 3028058)),
      'team_num': 2,
      'time_limit': 300},
 26: {'rewards': [{'id': 43, 'num': 50}, {'id': 41301, 'num': 1}, {'id': 41302, 'num': 1}],
      'stage_groups': ((3028032, 3028033),),
      'team_num': 2,
      'time_limit': 300},
 27: {'rewards': [{'id': 43, 'num': 50}, {'id': 41301, 'num': 1}, {'id': 41302, 'num': 1}],
      'stage_groups': ((3028051, 3028052),
                       (3028053, 3028054),
                       (3028055, 3028056),
                       (3028057, 3028058)),
      'team_num': 2,
      'time_limit': 300},
 28: {'rewards': [{'id': 43, 'num': 50}, {'id': 41301, 'num': 1}, {'id': 41302, 'num': 1}],
      'stage_groups': ((3028036, 3028037),),
      'team_num': 2,
      'time_limit': 300},
 29: {'rewards': [{'id': 43, 'num': 50}, {'id': 41301, 'num': 1}, {'id': 41302, 'num': 1}],
      'stage_groups': ((3028038, 3028039),),
      'team_num': 2,
      'time_limit': 300},
 30: {'rewards': [{'id': 43, 'num': 100},
                  {'id': 41301, 'num': 1},
                  {'id': 41302, 'num': 1},
                  {'id': 41303, 'num': 2}],
      'stage_groups': ((3028051, 3028052),
                       (3028053, 3028054),
                       (3028055, 3028056),
                       (3028057, 3028058)),
      'team_num': 2,
      'time_limit': 300}}
DREAM_REWARDS = {10000: [{'id': 1, 'num': 50}, {'id': 41, 'num': 8}, {'id': 37, 'num': 26}],
 13000: [{'id': 1, 'num': 50}, {'id': 41, 'num': 8}, {'id': 37, 'num': 26}],
 16000: [{'id': 1, 'num': 50}, {'id': 41, 'num': 8}, {'id': 37, 'num': 26}],
 19000: [{'id': 1, 'num': 50}, {'id': 41, 'num': 6}, {'id': 37, 'num': 18}],
 22000: [{'id': 1, 'num': 50}, {'id': 41, 'num': 6}, {'id': 37, 'num': 18}],
 25000: [{'id': 1, 'num': 50}, {'id': 41, 'num': 6}, {'id': 37, 'num': 18}],
 28000: [{'id': 1, 'num': 100}, {'id': 41, 'num': 4}, {'id': 37, 'num': 12}],
 31000: [{'id': 42, 'num': 5}, {'id': 41, 'num': 4}, {'id': 37, 'num': 12}],
 34000: [{'id': 42, 'num': 5}, {'id': 41, 'num': 4}, {'id': 37, 'num': 12}],
 37000: [{'id': 42, 'num': 5}, {'id': 41, 'num': 2}],
 40000: [{'id': 42, 'num': 5}, {'id': 41, 'num': 2}],
 43000: [{'id': 42, 'num': 5}, {'id': 41, 'num': 2}],
 46000: [{'id': 42, 'num': 5}, {'id': 41, 'num': 2}]}
REWARD_ITEM_SOURCES = {1: 15009,
 25: 15009,
 37: 15009,
 41: 15009,
 42: 15009,
 43: 15009,
 40701: 17009,
 41301: 17009,
 41302: 17009,
 41303: 17009}

# Static BossChallengeAdvanceCfg[102].difficult_point is a seven-element
# 1-based Lua array. Each amount is config-derived; the battle report never
# supplies a score.
DIFFICULTY_POINTS = (7000, 8500, 10000, 11000, 12000, 13000, 14000)
MAX_AFFIX_COUNT = 2

# Static BossChallengeAdvancePoolCfg rows for the four bosses observed in the
# selected advance. The time pools are empty in all four rows.
BOSS_RULES = {
    80009: {
        "stage_id": 3012203, "boss_id": 22203,
        "affix_pool": (99410, 99330, 99340, 99380), "time_pool": (),
    },
    80010: {
        "stage_id": 3012306, "boss_id": 22306,
        "affix_pool": (9940, 9933, 9935, 9937), "time_pool": (),
    },
    80011: {
        "stage_id": 3012307, "boss_id": 22307,
        "affix_pool": (9941, 9933, 9934, 9938), "time_pool": (),
    },
    80012: {
        "stage_id": 3012309, "boss_id": 22309,
        "affix_pool": (9943, 9933, 9934, 9937), "time_pool": (),
    },
}
_LEGACY_BOSS_IDS = tuple(BOSS_RULES)
ALL_BOSS_RULES = {**advance_rules.POOL, **BOSS_RULES}

# Static ActivityAffixPoolCfg point values for the union of the four pools.
AFFIX_POINTS = {
    9933: 1500, 9934: 1500, 9935: 1500, 9937: 1500, 9938: 1500,
    9940: 1500, 9941: 1500, 9943: 1500,
    99330: 4000, 99340: 4000, 99380: 4000, 99410: 4000,
}
AFFIX_POINTS = {**advance_rules.AFFIX_POINTS, **AFFIX_POINTS}

DIFFICULTY_LIST = (3, 4, 101, 102)
BOSS_IDS = _LEGACY_BOSS_IDS
_UINT32_MAX = 0xFFFF_FFFF

RULES_DOCUMENT = {
    "format_version": 2,
    'dream_normal': {'data_sha256': dream_normal_data.DATA_SHA256,
                     'rules_sha256': dream_normal_rules.RULES_SHA256,
                     'state': 'explicit optional schema4 _dream_normal_state; old DTOs retain closed readers',
                     'roster': 'APC legacy cycle Random sample prepared once, two area rosters pinned in intent/period fact; no RNG on same-period cold restore',
                     'wire': 'type10 current visible group unique dest; 45001 bits and 54033 progress separate',
                     'fresh_menu': 'same empty45201 rendered by legacy and SQL observation; immutable seed unchanged',
                     'receipt': 'weekly_dream_normal_claim,star,period; no area in permanent key',
                     'atomicity': 'owned typed begin/complete/reset/claim; body and frame preflight before original sole SQLite CAS'},
    "bundle_sha256": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
    "advance_101_sources": {"tables": advance_rules.SOURCE_SCORE_SHA256,
                            "drops": advance_rules.SOURCE_DROP_SHA256,
                            "projected_data_sha256": sha256(json.dumps(
                                [advance_rules.POOL, advance_rules.AFFIX_POINTS, advance_rules.REWARDS_101],
                                sort_keys=True, separators=(',', ':')).encode('ascii')).hexdigest(),
                            "roster": "period-seeded local Random sample captured in intent"},
    "boss_team_wire": "45108/45110 fields follow frozen caller and APC local field-number compatibility, not an official protocol capture; owned heroes only, other boss locks rejected",
    "normal_sources": {"stars": normal_rules.SOURCE_STARS_SHA256,
                       "rewards": normal_rules.SOURCE_REWARDS_SHA256,
                       "projected_data_sha256": sha256(json.dumps([normal_rules.STARS, normal_rules.REWARDS],
                           sort_keys=True, separators=(',', ':')).encode('ascii')).hexdigest(),
                       "policy": "exact validated report conditions, shared period star rewards, known seed only"},
    "static_tables": [
        "MythicFinalCfg[1..30]", "BattleMythicFinalCfg", "DropCfg[220601..220613]", "ItemCfg",
        "BossChallengeAdvanceCfg[102]", "BossChallengeAdvancePoolCfg[80009..80012]",
        "ActivityAffixPoolCfg", "StageChallengeConditionPoolCfg",
    ],
    "mode_scope": {
        "black_zone": {"tiers": BLACK_ZONE_RULES, "stage_roster": "active local 44021; exact static group",
                       "dest": "single team 0 or 1; multiple teams 1..team_num", "index": 0,
                       "time": "300 seconds shared by the ordered legs; subtract completed preceding teams",
                       "replay": "replaying an earlier leg invalidates later challenge rows, preserving historical clear/paid claims",
                       "clear": "all teams in the selected roster; no inferred lower-tier clears",
                       "selection": "new typed intent clears challenge_info only when changing tier",
                       "legacy": "saved tier1 completion and captured selection intents retain their meaning",
                       "fresh": "configured first stage group per tier; start at tier 1 with all tiers selectable"},
        "dream_reconstruction": {
            "advance_id": 102, "boss_ids": list(BOSS_IDS),
            "advance_101": "three distinct frozen pool bosses selected once per period and persisted in intent or weekly_period_v2",
            "difficulty_index_range": [1, len(DIFFICULTY_POINTS)],
            "max_affixes_per_boss": MAX_AFFIX_COUNT,
            "time_index_list": [],
        },
    },
    "black_zone_provider": {
        "required_fields": ["difficulty_id_can_choose", "is_new_difficulty", "now_difficulty"],
        "omitted_repeated_fields_default_empty": ["challenge_info", "clear_list", "receive_reward"],
        "present_repeated_fields": "must be correctly typed lists with unique uint32 values or valid unique team rows",
    },
    "score": {
        "formula": "difficult_point[difficulty_index] + sum(selected affix points)",
        "difficulty_points": list(DIFFICULTY_POINTS),
        "affix_points": {str(key): value for key, value in sorted(AFFIX_POINTS.items())},
        "stage_condition_points": 0,
        "note": "All four captured boss configs have empty time_pool; selection requires no time condition.",
    },
    "initial_local_state": "advance 102, captured four-boss roster, zero max points, empty claims; never copied from an official profile",
    "claims": {"black_zone": "SQLite: all configured tiers up to the highest clear, minus receive_reward; legacy intents retain exact clears",
               "dream_rewards": DREAM_REWARDS, "sources": REWARD_ITEM_SOURCES,
               "dream_eligibility": "sum of local boss max_point >= threshold",
               "reset": "paid claims survive boss/mode reset and re-selection",
               "rollover": "SQLite Dream week begins Thursday 05:00 UTC+8; dated inherited progress expires only after its last possible old period",
               "grant": "one typed intent, config-derived inventory, uint32/source checks, encode before CAS"},
    "local_intents": {
        "weekly_black_zone_complete": {
            "target_id": 1, "difficulty_id": FINAL_MYTHIC_DIFFICULTY,
            "team_id": FINAL_MYTHIC_TEAM_NUM, "outcome": 1,
            "use_seconds": "derived from immutable battle session report elapsed_ms // 1000",
            "effect": "idempotently add clear_list difficulty and update only the selected team's clear state/time",
            "tier_guard": "commit only while projected now_difficulty remains 1; reject stale-tier settlement without a transaction and keep the battle session retryable",
            "repeat_wins": "retain the last successful duration; do not minimize",
            "exit": "outcome 3 creates no progress intent",
            "compatibility_note": "team_id 1 and clear_state 1 are local compatibility values; the client checks row presence",
        },
        "weekly_mode_reset": {
            "target_id": MODE_SELECT, "request": {},
            "effect": "clear the selected advance and set menu mode to zero while preserving refresh time and difficulty list; a later selection creates a fresh roster",
        },
        "weekly_boss_reset": {
            "request": {"boss_id": "one captured boss id"},
            "effect": "clear only max_point and used_heroes for the selected boss",
        },
    },
    "cold_initialization": "Supplement seed batch with local45101 only after persisted mode selection; never mode2 without advance state.",
    "menu_clock": {
        "local_window_seconds": LOCAL_MENU_WINDOW_SECONDS,
        "rearm": "expired deadline at weekly_mode_select.timestamp only; preserve future deadline",
        "official_cycle_cadence_known": False,
        "automatic_score_reset_or_rewards": False,
    },
    "sqlite_period_policy": {
        "source": "APC f8e56eb boss_challenge_cycle.py and mythic_cycle.py; local compatibility",
        "dream": "Thursday 05:00 UTC+8",
        "mythic": "Monday and Thursday 05:00 UTC+8",
        "adoption": "preserve visible progress and paid rewards; adopt current period once",
        "rollover": "reset period scores and claims, preserve difficulty choices and immutable receipts",
        "rollback": "never lower an adopted period; reject old-period battle reports",
        "legacy_json": "retain existing explicit selection window until migrated to SQLite",
        "attempt_identity": "period, monotone per-family generation, team, stage and ordered hero IDs",
        "attempt_invalidation": "successful selection/reset/completion advances generation; 44026 clears only current team queue",
    },
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


class WeeklyModeError(ValueError):
    """Invalid local mode selection, provider, or typed intent."""


@dataclass(frozen=True, slots=True)
class WeeklyBattleSelection:
    """Immutable selection bound to a single issued battle session."""

    mode: str
    advance_id: int
    boss_id: int
    stage_id: int
    wire_dest: int
    difficulty_index: int
    affix_ids: tuple[int, ...]
    time_ids: tuple[int, ...]
    period_id: int | None = None
    generation: int | None = None
    hero_ids: tuple[int, ...] = ()


def period_bounds(family, timestamp):
    """Explicit UTC+8 calendar boundaries, independent of host time zone."""
    if family not in ('dream','mythic') or not _uint(timestamp,positive=True):
        _fail('period-clock-invalid')
    current = datetime.fromtimestamp(timestamp,timezone(timedelta(hours=8)))
    days = (3,) if family == 'dream' else (0,3)
    previous,following = [],[]
    for weekday in days:
        start = (current-timedelta(days=(current.weekday()-weekday)%7)).replace(
            hour=5,minute=0,second=0,microsecond=0)
        if start > current:
            start -= timedelta(days=7)
        previous.append(int(start.timestamp()))
        following.append(int((start+timedelta(days=7)).timestamp()))
    return max(previous),min(following)


def inherited_dream_period(deadline, role_watermark):
    """Bound undated inherited Dream progress by the captured clock and last durable Role event."""
    if not _uint(deadline, positive=True) or deadline <= 1 or not _uint(role_watermark):
        return None
    if period_bounds('dream', deadline - 1)[1] != deadline:
        return None
    return period_bounds('dream', max(deadline - 1, role_watermark))[0]


def _fail(code: str) -> None:
    raise WeeklyModeError("weekly-mode-" + code)


def _uint(value: object, *, positive: bool = False) -> bool:
    return (type(value) is int and (value >= 1 if positive else value >= 0)
            and value <= _UINT32_MAX)


def _id_list(value: object, *, maximum: int, label: str) -> list[int]:
    if (type(value) is not list or len(value) > maximum
            or any(not _uint(item, positive=True) for item in value)
            or len(value) != len(set(value))):
        _fail(label + "-invalid")
    return list(value)


def _team_list(value, *, maximum=3):
    if (type(value) is not list or len(value) > maximum or any(not _uint(i) for i in value)
            or len([i for i in value if i]) != len({i for i in value if i})):
        _fail('team-invalid')
    return list(value)


def initial_boss_row(boss_id: int) -> dict:
    if boss_id not in ALL_BOSS_RULES:
        _fail("boss-unsupported")
    # These are local defaults, not copied official progress. The required
    # timestamp and history arrays have no captured user-specific values.
    return {
        "id": boss_id,
        "unlock_timestamp": 0,
        "max_point": 0,
        "used_heroes": [],
        "last_heroes_cfg": [],
        "affix_index_list": [],
        "time_index_list": [],
        "diffculty_index": 1,
    }


def initial_provider(advance_id=MODE_SELECT, roster=None) -> dict:
    """Build the deterministic local provider after selecting advance 102."""
    return {
        "advance_id": advance_id,
        "boss_list": [initial_boss_row(boss_id) for boss_id in (_LEGACY_BOSS_IDS if roster is None else roster)],
        "receive_point_list": [],
    }


def validate_mode_provider(provider: object) -> dict:
    if type(provider) is not dict or set(provider) != {
            "advance_id", "boss_list", "receive_point_list"}:
        _fail("provider-invalid")
    if provider["advance_id"] not in (101, MODE_SELECT) or type(provider["advance_id"]) is not int:
        _fail("advance-unavailable")
    rows = provider["boss_list"]
    ids = [row.get('id') for row in rows if type(row) is dict] if type(rows) is list else []
    if (type(rows) is not list or len(ids) != len(rows) or any(type(i) is not int for i in ids)
            or len(ids) != len(set(ids))
            or (provider['advance_id'] == MODE_SELECT and ids != list(_LEGACY_BOSS_IDS))
            or (provider['advance_id'] == 101 and (len(ids) != 3 or any(i not in ALL_BOSS_RULES for i in ids)))):
        _fail("boss-roster-invalid")
    current_rewards = advance_rules.REWARDS_101 if provider['advance_id'] == 101 else DREAM_REWARDS
    points = _id_list(provider["receive_point_list"], maximum=len(current_rewards), label="received-points")
    if any(point not in current_rewards for point in points):
        _fail("cycle-claim-state-unavailable")
    for row in rows:
        if type(row) is not dict or set(row) != {
                "id", "unlock_timestamp", "max_point", "used_heroes",
                "last_heroes_cfg", "affix_index_list", "time_index_list",
                "diffculty_index"}:
            _fail("boss-row-invalid")
        boss_id = row["id"]
        if (type(boss_id) is not int or boss_id not in ALL_BOSS_RULES
                or not _uint(row["unlock_timestamp"])
                or not _uint(row["max_point"])
                or not _uint(row["diffculty_index"], positive=True)
                or row["diffculty_index"] > len(DIFFICULTY_POINTS)):
            _fail("boss-row-invalid")
        _id_list(row["used_heroes"], maximum=8, label="used-heroes")
        _team_list(row["last_heroes_cfg"], maximum=8)
        affixes = _id_list(row["affix_index_list"], maximum=MAX_AFFIX_COUNT,
                           label="affixes")
        if any(affix not in ALL_BOSS_RULES[boss_id]["affix_pool"] for affix in affixes):
            _fail("affix-unavailable")
        times = _id_list(row["time_index_list"], maximum=0, label="times")
        if any(value not in ALL_BOSS_RULES[boss_id]["time_pool"] for value in times):
            _fail("time-unavailable")
    return deepcopy(provider)


_BLACK_ZONE_REQUIRED_FIELDS = frozenset({
    "difficulty_id_can_choose", "now_difficulty", "is_new_difficulty",
})
_BLACK_ZONE_REPEATED_FIELDS = frozenset({
    "receive_reward", "clear_list", "challenge_info",
})
_BLACK_ZONE_PROVIDER_FIELDS = _BLACK_ZONE_REQUIRED_FIELDS | _BLACK_ZONE_REPEATED_FIELDS
_BLACK_ZONE_CHALLENGE_FIELDS = frozenset({"team_id", "clear_state", "use_time"})


def validate_black_zone_provider(provider: object) -> dict:
    """Validate the captured 44023 shape while retaining unowned local fields."""
    if type(provider) is not dict or not _BLACK_ZONE_REQUIRED_FIELDS.issubset(provider):
        _fail("black-zone-provider-invalid")
    if not _uint(provider["now_difficulty"]):
        _fail("black-zone-provider-invalid")
    state = deepcopy(provider)
    for field in _BLACK_ZONE_REPEATED_FIELDS:
        state.setdefault(field, [])
    choices = _id_list(state["difficulty_id_can_choose"], maximum=4096,
                       label="black-zone-difficulties")
    if any(tier not in BLACK_ZONE_RULES for tier in choices):
        _fail("black-zone-tier-unavailable")
    _id_list(state["receive_reward"], maximum=4096,
             label="black-zone-receive-reward")
    _id_list(state["clear_list"], maximum=4096,
             label="black-zone-clear-list")
    if type(state["is_new_difficulty"]) is not bool:
        _fail("black-zone-provider-invalid")
    challenge_info = state["challenge_info"]
    if type(challenge_info) is not list or len(challenge_info) > 4096:
        _fail("black-zone-challenge-info-invalid")
    seen_teams = set()
    for row in challenge_info:
        if (type(row) is not dict or not _BLACK_ZONE_CHALLENGE_FIELDS.issubset(row)
                or not _uint(row["team_id"], positive=True)
                or not _uint(row["clear_state"])
                or not _uint(row["use_time"]) or row["team_id"] in seen_teams):
            _fail("black-zone-challenge-info-invalid")
        seen_teams.add(row["team_id"])
    return state


def black_zone_notification_provider(provider: object) -> dict:
    """Strip non-protocol local metadata before encoding the 44023 notification."""
    state = validate_black_zone_provider(provider)
    result = {key: deepcopy(state[key]) for key in _BLACK_ZONE_PROVIDER_FIELDS}
    result["difficulty_id_can_choose"] = sorted(BLACK_ZONE_RULES)
    result["challenge_info"] = [
        {key: deepcopy(row[key]) for key in _BLACK_ZONE_CHALLENGE_FIELDS}
        for row in state["challenge_info"]
    ]
    return result


def local_black_zone_roster(roster):
    """Retain the active rotation and fill missing tiers from the local client configuration."""
    if type(roster) is not dict or type(roster.get('stage_list', [])) is not list:
        return roster
    stages = roster.get('stage_list', [])
    existing = {row['difficulty_id'] for row in stages
                if type(row) is dict and type(row.get('difficulty_id')) is int}
    missing = [dict(difficulty_id=tier, stage_id=list(rule['stage_groups'][0]))
               for tier, rule in sorted(BLACK_ZONE_RULES.items()) if tier not in existing]
    return dict(roster, stage_list=[*stages, *missing]) if missing else roster


def normal_seed(values):
    status, progress = values.get(44019), values.get(44009)
    if type(status) is not dict or type(progress) is not dict:
        return None
    difficulty = status.get('difficulty')
    if type(difficulty) is not int:
        _fail('normal-difficulty-invalid')
    # r705 and earlier captures can arrive before a normal tier has been
    # selected (0), or with the old 1001 family active. Those providers remain
    # owned by the captured selector until a supported 1..13 tier is chosen.
    # Once one is active, keep every client-provided option verbatim; the
    # normal-mode projector only interprets its configured 1..13 subset.
    if difficulty in (0, 1001):
        return None
    if difficulty not in normal_rules.REWARDS:
        _fail('normal-difficulty-invalid')
    allowed = _id_list(status.get('open_difficulty_list', []), maximum=4096, label='normal-difficulties')
    if difficulty not in allowed:
        _fail('normal-difficulty-invalid')
    stars = _id_list(progress.get('main_partition_star_list', []), maximum=3, label='normal-stars')
    claimed = _id_list(progress.get('star_reward_provide_list', []), maximum=3, label='normal-claims')
    cleared = _id_list(progress.get('clear_partition_id_list', []), maximum=52, label='normal-clears')
    if any(x not in (1, 2, 3) for x in stars + claimed) or type(status.get('is_new_difficulty')) is not bool:
        _fail('normal-provider-invalid')
    return {'difficulty':difficulty, 'allowed':allowed, 'new':status['is_new_difficulty'],
            'stars':{str(difficulty):stars}, 'claimed':claimed, 'cleared':cleared, 'generation':0}


def normal_providers(state):
    if (type(state) is not dict or set(state) != {'difficulty','allowed','new','stars','claimed','cleared','generation'}
            or type(state['difficulty']) is not int or state['difficulty'] not in normal_rules.REWARDS
            or type(state['new']) is not bool or not _uint(state['generation'])
            or type(state['stars']) is not dict or len(state['stars']) > 13):
        _fail('normal-state-invalid')
    allowed = _id_list(state['allowed'], maximum=4096, label='normal-difficulties')
    if state['difficulty'] not in allowed:
        _fail('normal-state-invalid')
    for key, value in state['stars'].items():
        if type(key) is not str or not key.isdigit() or str(int(key)) != key or int(key) not in normal_rules.REWARDS:
            _fail('normal-state-invalid')
        if any(x not in (1,2,3) for x in _id_list(value, maximum=3, label='normal-stars')):
            _fail('normal-state-invalid')
    claimed = _id_list(state['claimed'], maximum=3, label='normal-claims')
    cleared = _id_list(state['cleared'], maximum=52, label='normal-clears')
    valid_clears = set(range(1,14)) | {difficulty * 100 + sub for difficulty in range(1,14) for sub in (1,2,3)}
    if any(x not in (1,2,3) for x in claimed) or any(x not in valid_clears for x in cleared):
        _fail('normal-state-invalid')
    return ({'difficulty':state['difficulty'], 'open_difficulty_list':allowed,
             'is_new_difficulty':state['new']},
            {'clear_partition_id_list':cleared,
             'main_partition_star_list':list(state['stars'].get(str(state['difficulty']), [])),
             'star_reward_provide_list':claimed})


def fresh_mythic_providers(now):
    normal = {'difficulty': 1, 'allowed': [1], 'new': False, 'stars': {},
              'claimed': [], 'cleared': [], 'generation': 0}
    status, progress = normal_providers(normal)
    return {
        44007: {
            'difficulty_list': [{
                'difficulty': difficulty,
                'main_partition': {'partition': difficulty, 'stage_id': 3026000 + difficulty},
                'sub_partition_list': [
                    {'partition': difficulty * 100 + offset,
                     'stage_id': 3027000 + (difficulty - 1) * 3 + offset}
                    for offset in (1, 2, 3)],
            } for difficulty in normal_rules.REWARDS],
            'superiority_affix_list': [], 'inferiority_affix_list': [],
            'mythic_ultimate_affix_list': [], 'recommend_team': [],
            'next_refresh_timestamp': period_bounds('mythic', now)[1],
        },
        44009: progress,
        44019: status,
        44021: local_black_zone_roster({'stage_list': []}),
        44023: {'difficulty_id_can_choose': sorted(BLACK_ZONE_RULES), 'now_difficulty': 1,
                'receive_reward': [], 'clear_list': [], 'is_new_difficulty': False,
                'challenge_info': []},
    }


def score_for_selection(boss_id: int, difficulty_index: int,
                        affix_ids: object, time_ids: object = ()) -> int:
    """Calculate the local max-point value from frozen configuration only."""
    rule = ALL_BOSS_RULES.get(boss_id) if type(boss_id) is int else None
    if rule is None:
        _fail("boss-unsupported")
    if (type(difficulty_index) is not int or not 1 <= difficulty_index <= len(DIFFICULTY_POINTS)):
        _fail("difficulty-unavailable")
    if type(affix_ids) not in (tuple, list):
        _fail("affix-list-invalid")
    affixes = list(affix_ids)
    if (len(affixes) > MAX_AFFIX_COUNT
            or any(type(value) is not int or value not in rule["affix_pool"] for value in affixes)
            or len(affixes) != len(set(affixes))):
        _fail("affix-unavailable")
    if type(time_ids) not in (tuple, list) or list(time_ids):
        _fail("time-unavailable")
    score = DIFFICULTY_POINTS[difficulty_index - 1] + sum(AFFIX_POINTS[value] for value in affixes)
    if score > _UINT32_MAX:
        _fail("score-overflow")
    return score


def battle_selection(provider: object, boss_id: int) -> WeeklyBattleSelection:
    state = validate_mode_provider(provider)
    row = next((item for item in state["boss_list"] if item["id"] == boss_id), None)
    if row is None:
        _fail("boss-unavailable")
    rule = ALL_BOSS_RULES[boss_id]
    affixes = tuple(row["affix_index_list"])
    times = tuple(row["time_index_list"])
    difficulty = row["diffculty_index"]
    score_for_selection(boss_id, difficulty, affixes, times)
    return WeeklyBattleSelection(
        "dream_reconstruction", state['advance_id'], boss_id, rule["stage_id"],
        rule["stage_id"], difficulty, affixes, times,
    )


def initial_black_zone_selection() -> WeeklyBattleSelection:
    return WeeklyBattleSelection(
        "black_zone", 1, 0, FINAL_MYTHIC_STAGE_ID, FINAL_MYTHIC_WIRE_DEST,
        FINAL_MYTHIC_DIFFICULTY, (), (),
    )


def black_zone_stages(values: object, tier: object) -> tuple[int, ...]:
    """Use the served roster, never invent a rotation from nested config groups."""
    if type(values) is not dict or type(tier) is not int or tier not in BLACK_ZONE_RULES:
        _fail("black-zone-tier-unavailable")
    roster = values.get(44021)
    if type(roster) is not dict or type(roster.get("stage_list")) is not list:
        _fail("black-zone-roster-invalid")
    rows = [row for row in roster["stage_list"] if type(row) is dict
            and type(row.get("difficulty_id")) is int and row["difficulty_id"] == tier]
    if len(rows) != 1:
        _fail("black-zone-roster-invalid")
    stages = tuple(_id_list(rows[0].get("stage_id"), maximum=8, label="black-zone-stages"))
    rule = BLACK_ZONE_RULES[tier]
    if len(stages) != rule["team_num"] or stages not in rule["stage_groups"]:
        _fail("black-zone-stage-group-unavailable")
    return stages


def black_zone_battle_selection(values: object, wire_dest: object, index: object = 0) -> WeeklyBattleSelection:
    provider = validate_black_zone_provider(values.get(44023) if type(values) is dict else None)
    tier = provider["now_difficulty"]
    stages = black_zone_stages(values, tier)
    if type(wire_dest) is not int or type(index) is not int or index != 0:
        _fail("black-zone-team-invalid")
    team = 1 if len(stages) == 1 and wire_dest == 0 else wire_dest
    if not 1 <= team <= len(stages):
        _fail("black-zone-team-invalid")
    done = {row["team_id"] for row in provider["challenge_info"] if row["clear_state"] != 0}
    if any(previous not in done for previous in range(1, team)):
        _fail("black-zone-previous-team-incomplete")
    spent = sum(row["use_time"] for row in provider["challenge_info"]
                if row["team_id"] < team and row["clear_state"] != 0)
    if spent >= BLACK_ZONE_RULES[tier]["time_limit"]:
        _fail("black-zone-time-exhausted")
    if tier == 1 and wire_dest == 0:
        return initial_black_zone_selection()
    return WeeklyBattleSelection("black_zone", tier, team, stages[team - 1], wire_dest, tier, (), ())


def _new_transaction(kind: str, target: int, request: dict, now: object) -> dict | None:
    if not _uint(now, positive=True):
        return None
    transaction = {"kind": kind, "target_id": target, "request": request,
                   "items": [], "timestamp": now}
    try:
        validate_intent(transaction)
    except WeeklyModeError:
        return None
    return transaction


def make_black_zone_select_transaction(tier: object, now: object) -> dict | None:
    return _new_transaction("weekly_black_zone_select", tier, {"difficulty_id": tier}, now)


def select_black_zone_tier(values, tier):
    provider = validate_black_zone_provider(values.get(44023))
    black_zone_stages(values, tier)
    changed = provider["now_difficulty"] != tier
    if changed:
        provider["now_difficulty"] = tier
        provider["challenge_info"] = []
    return provider, changed


def make_black_zone_reset_transaction(now: object) -> dict | None:
    return _new_transaction("weekly_black_zone_reset", 1, {}, now)


def claim_ids(command: int, request: dict, values: dict, *, cumulative_black_zone=False) -> list[int]:
    """Derive eligible IDs from projected progress and paid claims."""
    if command in (44028, 44030):
        provider = validate_black_zone_provider(values.get(44023))
        cleared = provider['clear_list']
        if cumulative_black_zone:
            maximum = max(cleared, default=0)
            cleared = [tier for tier in BLACK_ZONE_RULES if tier <= maximum]
        eligible = sorted((set(cleared) & BLACK_ZONE_RULES.keys()) - set(provider['receive_reward']))
        requested = request.get("difficulty_id") if command == 44028 else None
    elif command in (45102, 45112):
        provider = validate_mode_provider(values.get(45101))
        score = sum(row["max_point"] for row in provider["boss_list"])
        reward_table = advance_rules.REWARDS_101 if provider['advance_id'] == 101 else DREAM_REWARDS
        eligible = [point for point in sorted(reward_table)
                    if point <= score and point not in provider["receive_point_list"]]
        requested = request.get("point") if command == 45102 else None
    else:
        _fail("claim-command-invalid")
    if command in (44028, 45102):
        if type(requested) is not int or requested not in eligible:
            _fail("claim-not-eligible")
        return [requested]
    return eligible


def claim_rewards(black_zone: bool, ids: list[int], *, advance_id=MODE_SELECT) -> list[dict]:
    totals = {}
    for claim_id in ids:
        rewards = BLACK_ZONE_RULES[claim_id]["rewards"] if black_zone else (advance_rules.REWARDS_101 if advance_id == 101 else DREAM_REWARDS)[claim_id]
        for row in rewards:
            totals[row["id"]] = totals.get(row["id"], 0) + row["num"]
            if not _uint(totals[row["id"]], positive=True):
                _fail("claim-reward-overflow")
    return [{"id": item_id, "num": amount} for item_id, amount in sorted(totals.items())]


def make_claim_transaction(command: int, request: dict, values: dict, now: object, *, period_id=None) -> dict | None:
    ids = claim_ids(command, request, values, cumulative_black_zone=period_id is not None)
    if not ids:
        return None
    black = command in (44028, 44030)
    intent = {'claim_ids':ids}
    if period_id is not None:
        intent['period_id'] = period_id
    return _new_transaction("weekly_black_zone_claim" if black else "weekly_dream_claim",
                            1 if black else values[45101]['advance_id'], intent, now)


def dream_normal_day(now):
    if not _uint(now, positive=True):
        _fail('dream-normal-clock-invalid')
    return ((now + 3 * 3600) // 86400) * 86400 - 3 * 3600


def prepare_dream_normal_rosters(period):
    """Server preparation only; replay/ordinary cold reads use persisted rosters."""
    if not _uint(period, positive=True) or period_bounds('dream', period)[0] != period:
        _fail('dream-normal-period-invalid')
    from random import Random
    cycle = (period - 1700000000) // 604800
    return {str(area): Random(cycle * 10007 + 45001).sample(
        dream_normal_data.AREAS[area]['boss_groups'], dream_normal_data.AREAS[area]['boss_nums'])
        for area in dream_normal_data.AREA_IDS}


def make_mode_select_transaction(select: object, now: object, *, roster=None, normal_rosters=None) -> dict | None:
    if type(select) is not int or select not in DIFFICULTY_LIST or not _uint(now, positive=True):
        return None
    request = {'select': select}
    if select in dream_normal_data.AREA_IDS:
        period = period_bounds('dream', now)[0]
        request.update(period_id=period, rosters=(prepare_dream_normal_rosters(period)
                       if normal_rosters is None else deepcopy(normal_rosters)))
    elif select == 101:
        from random import Random
        period = period_bounds('dream', now)[0]
        selected = (Random(period * 10007 + 45101).sample(sorted(ALL_BOSS_RULES), 3)
                    if roster is None else list(roster))
        request.update(period_id=period, roster=selected)
    tx = {"kind": "weekly_mode_select", "target_id": select,
          "items": [], "timestamp": now, "request": request}
    validate_intent(tx)
    return tx


def make_boss_select_transaction(boss_id: object, affix_ids: object,
                                 time_ids: object, difficulty: object,
                                 now: object) -> dict | None:
    if (type(boss_id) is not int or boss_id not in ALL_BOSS_RULES
            or type(difficulty) is not int or not _uint(now, positive=True)
            or type(affix_ids) not in (list, tuple) or type(time_ids) not in (list, tuple)):
        return None
    request = {"id": boss_id, "affix_index_list": list(affix_ids),
               "time_index_list": list(time_ids), "diffculty_index": difficulty}
    tx = {"kind": "weekly_boss_select", "target_id": boss_id,
          "items": [], "timestamp": now, "request": request}
    try:
        validate_intent(tx)
    except WeeklyModeError:
        return None
    return tx


def make_boss_team_transaction(mode, target, heroes, now):
    if (type(mode) is not int or mode not in (1, 2) or not _uint(target, positive=True)
            or not _uint(now, positive=True)):
        return None
    try:
        team = _team_list(heroes)
    except WeeklyModeError:
        return None
    return {'kind':'weekly_boss_team', 'target_id':target, 'items':[], 'timestamp':now,
            'request':{'mode':mode, 'heroes_cfg':team}}


def make_boss_complete_transaction(selection: WeeklyBattleSelection,
                                   outcome: object, now: object) -> dict | None:
    if (type(selection) is not WeeklyBattleSelection
            or selection.mode != "dream_reconstruction"
            or type(outcome) is not int or outcome != 1
            or not _uint(now, positive=True)):
        return None
    request = {
        "id": selection.boss_id,
        "affix_index_list": list(selection.affix_ids),
        "time_index_list": list(selection.time_ids),
        "diffculty_index": selection.difficulty_index,
        "outcome": outcome,
    }
    if selection.hero_ids:
        request['hero_ids'] = list(selection.hero_ids)
    tx = {"kind": "weekly_boss_complete", "target_id": selection.boss_id,
          "items": [], "timestamp": now, "request": request}
    try:
        validate_intent(tx)
    except WeeklyModeError:
        return None
    return tx


def make_dream_normal_transaction(action, target, state, now, **details):
    if action not in ('begin', 'complete', 'reset', 'claim'):
        _fail('dream-normal-action-invalid')
    from v5_server.business import h09_dream_normal_rules as dream_normal
    current = dream_normal.validate(state)
    tx = {'kind': 'weekly_dream_normal_' + action, 'target_id': target,
          'items': [], 'timestamp': now, 'request': {
              'area_id': current['area_id'], 'period_id': current['period_id'],
              'generation': current['generation'], **details}}
    validate_intent(tx)
    return tx


def make_black_zone_complete_transaction(selection: WeeklyBattleSelection,
                                         outcome: object, use_seconds: object,
                                         now: object) -> dict | None:
    expected = initial_black_zone_selection()
    if (type(selection) is not WeeklyBattleSelection or selection.mode != "black_zone"
            or type(outcome) is not int or outcome != 1
            or not _uint(use_seconds)
            or not _uint(now, positive=True)):
        return None
    if selection != expected:
        if (selection.difficulty_index != selection.advance_id
                or selection.affix_ids != () or selection.time_ids != ()):
            return None
        return _new_transaction("weekly_black_zone_stage_complete", selection.advance_id, {
            "difficulty_id": selection.advance_id, "team_id": selection.boss_id,
            "stage_id": selection.stage_id, "wire_dest": selection.wire_dest,
            "outcome": 1, "use_seconds": use_seconds,
        }, now)
    tx = {
        "kind": "weekly_black_zone_complete", "target_id": FINAL_MYTHIC_DIFFICULTY,
        "items": [], "timestamp": now,
        "request": {
            "difficulty_id": FINAL_MYTHIC_DIFFICULTY,
            "team_id": FINAL_MYTHIC_TEAM_NUM,
            "outcome": 1,
            "use_seconds": use_seconds,
        },
    }
    validate_intent(tx)
    return tx


def make_mode_reset_transaction(now: object) -> dict | None:
    if not _uint(now, positive=True):
        return None
    tx = {"kind": "weekly_mode_reset", "target_id": MODE_SELECT,
          "items": [], "timestamp": now, "request": {}}
    validate_intent(tx)
    return tx


def make_boss_reset_transaction(boss_id: object, now: object) -> dict | None:
    if type(boss_id) is not int or boss_id not in ALL_BOSS_RULES or not _uint(now, positive=True):
        return None
    tx = {"kind": "weekly_boss_reset", "target_id": boss_id,
          "items": [], "timestamp": now, "request": {"boss_id": boss_id}}
    validate_intent(tx)
    return tx


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict or set(transaction) != {
            "kind", "target_id", "items", "timestamp", "request"}
            or transaction.get("kind") not in TRANSACTION_KINDS
            or not _uint(transaction.get("target_id"), positive=True)
            or not _uint(transaction.get("timestamp"), positive=True)
            or type(transaction.get("items")) is not list
            or transaction["items"] != [] or type(transaction.get("request")) is not dict):
        _fail("intent-invalid")
    kind, target, request = transaction["kind"], transaction["target_id"], transaction["request"]
    if 'oath_hero_ids' in request:
        from .h08_oath_story_read_rules import WEEKLY_WIN_KINDS
        heroes = request['oath_hero_ids']
        if (kind not in WEEKLY_WIN_KINDS or request.get('outcome') != 1
                or ('hero_ids' in request and heroes != request['hero_ids'])):
            _fail('complete-team-invalid')
        if (type(heroes) is not list or not 1 <= len(heroes) <= 3
                or any(not _uint(hero, positive=True) for hero in heroes) or len(set(heroes)) != len(heroes)):
            _fail('complete-team-invalid')
        request = {key: value for key, value in request.items() if key != 'oath_hero_ids'}
    if kind.startswith('weekly_dream_normal_'):
        action = kind.removeprefix('weekly_dream_normal_')
        fields = {'area_id', 'period_id', 'generation'}
        if action in ('begin', 'complete'):
            fields |= {'battle_id', 'hero_ids'}
        if action == 'complete':
            fields |= {'outcome', 'elapsed_ms', 'dead_count'}
        if (set(request) != fields or type(request['area_id']) is not int
                or request['area_id'] not in dream_normal_data.AREA_IDS
                or type(request['period_id']) is not int
                or request['period_id'] != period_bounds('dream', transaction['timestamp'])[0]
                or type(request['generation']) is not int or not 0 <= request['generation'] < 1 << 64):
            _fail('dream-normal-intent-invalid')
        if action in ('begin', 'complete'):
            heroes = _team_list(request['hero_ids'])
            if (target not in dream_normal_data.STAGE_IDS or not heroes or 0 in heroes
                    or type(request['battle_id']) is not int or not 1 <= request['battle_id'] < 1 << 52):
                _fail('dream-normal-battle-intent-invalid')
        if action == 'complete' and (type(request['outcome']) is not int
                or request['outcome'] not in (1, 3) or not _uint(request['elapsed_ms'])
                or not _uint(request['dead_count'])):
            _fail('dream-normal-report-intent-invalid')
        if action == 'reset' and target not in dream_normal_data.AREAS[request['area_id']]['boss_groups']:
            _fail('dream-normal-reset-intent-invalid')
        if action == 'claim' and target not in {r['star'] for r in dream_normal_data.AREAS[request['area_id']]['rewards']}:
            _fail('dream-normal-claim-intent-invalid')
        return
    if kind == "weekly_black_zone_select":
        if (target not in BLACK_ZONE_RULES or set(request) != {"difficulty_id"}
                or type(request["difficulty_id"]) is not int or request["difficulty_id"] != target):
            _fail("black-zone-select-intent-invalid")
        return
    if kind == "weekly_black_zone_reset":
        if target != 1 or request != {}:
            _fail("black-zone-reset-intent-invalid")
        return
    if kind == "weekly_black_zone_stage_complete":
        if (target not in BLACK_ZONE_RULES or set(request) != {
                "difficulty_id", "team_id", "stage_id", "wire_dest", "outcome", "use_seconds"}
                or any(type(request[key]) is not int for key in request)
                or request["difficulty_id"] != target or request["outcome"] != 1
                or not _uint(request["use_seconds"])):
            _fail("black-zone-stage-intent-invalid")
        rule = BLACK_ZONE_RULES[target]
        team = request["team_id"]
        if (not 1 <= team <= rule["team_num"]
                or request["use_seconds"] > rule["time_limit"]
                or request["wire_dest"] not in ({0, 1} if rule["team_num"] == 1 else {team})
                or not any(group[team - 1] == request["stage_id"] for group in rule["stage_groups"])):
            _fail("black-zone-stage-intent-invalid")
        return
    if kind in ("weekly_black_zone_claim", "weekly_dream_claim"):
        black = kind == "weekly_black_zone_claim"
        if target not in ({1} if black else {101, MODE_SELECT}) or set(request) not in ({"claim_ids"},{"claim_ids","period_id"}):
            _fail("claim-intent-invalid")
        if 'period_id' in request:
            family = 'mythic' if black else 'dream'
            if (not _uint(request['period_id'],positive=True)
                    or request['period_id'] != period_bounds(family,transaction['timestamp'])[0]):
                _fail('claim-period-invalid')
        ids = _id_list(request["claim_ids"], maximum=30 if black else 13, label="claim-ids")
        if (not ids or ids != sorted(ids)
                or any(claim_id not in (BLACK_ZONE_RULES if black else advance_rules.REWARDS_101 if target == 101 else DREAM_REWARDS) for claim_id in ids)):
            _fail("claim-intent-invalid")
        return
    if kind == "weekly_mode_select":
        if target in dream_normal_data.AREA_IDS:
            if (set(request) != {'select', 'period_id', 'rosters'}
                    or type(request['select']) is not int or request['select'] != target
                    or request['period_id'] != period_bounds('dream', transaction['timestamp'])[0]):
                _fail('dream-normal-select-intent-invalid')
            from v5_server.business import h09_dream_normal_rules as dream_normal
            dream_normal.initial(request['period_id'], dream_normal_day(transaction['timestamp']),
                                 target, request['rosters'])
            return
        if target == MODE_SELECT and request == {'select': MODE_SELECT}:
            return
        if (target != 101 or set(request) != {'select', 'period_id', 'roster'} or request['select'] != 101
                or request['period_id'] != period_bounds('dream', transaction['timestamp'])[0]
                or type(request['roster']) is not list or len(request['roster']) != 3
                or any(type(i) is not int or i not in ALL_BOSS_RULES for i in request['roster'])
                or len(set(request['roster'])) != 3):
            _fail("mode-intent-invalid")
        return
    if kind == "weekly_mode_reset":
        if request != {} or target != MODE_SELECT:
            _fail("mode-reset-intent-invalid")
        return
    if kind in ('weekly_normal_select', 'weekly_normal_read', 'weekly_normal_begin', 'weekly_normal_claim', 'weekly_normal_complete'):
        if kind == 'weekly_normal_select':
            if target not in normal_rules.REWARDS or request != {}:
                _fail('normal-intent-invalid')
        elif kind == 'weekly_normal_read':
            if target != 1 or request != {}:
                _fail('normal-intent-invalid')
        elif kind == 'weekly_normal_claim':
            if (target not in (1,2,3) or set(request) != {'difficulty','period_id'}
                    or type(request['difficulty']) is not int or request['difficulty'] not in normal_rules.REWARDS
                    or request['period_id'] != period_bounds('mythic', transaction['timestamp'])[0]):
                _fail('normal-claim-intent-invalid')
        elif kind == 'weekly_normal_begin':
            if (set(request) != {'difficulty','period_id','generation','battle_id','hero_ids'}
                    or normal_rules.partition(target)[0] != request['difficulty']
                    or request['period_id'] != period_bounds('mythic', transaction['timestamp'])[0]
                    or not _uint(request['generation']) or type(request['battle_id']) is not int
                    or not 1 <= request['battle_id'] < 1 << 64):
                _fail('normal-begin-intent-invalid')
            heroes = _team_list(request['hero_ids'])
            if not heroes or any(not hero for hero in heroes):
                _fail('normal-begin-intent-invalid')
        else:
            fields = {'difficulty','period_id','generation','battle_id','outcome','elapsed_ms','stat_ids','stat_values','hero_ids'}
            if (set(request) != fields or normal_rules.partition(target)[0] != request['difficulty']
                    or request['period_id'] != period_bounds('mythic', transaction['timestamp'])[0]
                    or not _uint(request['generation']) or type(request['battle_id']) is not int
                    or not 1 <= request['battle_id'] < 1 << 64 or request['outcome'] not in (1,3)
                    or type(request['outcome']) is not int or not _uint(request['elapsed_ms'])
                    or type(request['stat_ids']) is not list or type(request['stat_values']) is not list
                    or not 1 <= len(request['stat_ids']) <= 256
                    or len(request['stat_ids']) != len(request['stat_values'])
                    or any(not _uint(x) for x in request['stat_ids'] + request['stat_values'])
                    or len(set(request['stat_ids'])) != len(request['stat_ids'])):
                _fail('normal-complete-intent-invalid')
            heroes = _team_list(request['hero_ids'])
            if not heroes or any(not hero for hero in heroes):
                _fail('normal-complete-intent-invalid')
        return
    if kind == 'weekly_boss_team':
        if (set(request) != {'mode', 'heroes_cfg'} or type(request['mode']) is not int
                or request['mode'] not in (1, 2) or not _uint(target, positive=True)):
            _fail('team-intent-invalid')
        _team_list(request['heroes_cfg'])
        return
    if kind == "weekly_black_zone_complete":
        if (target != FINAL_MYTHIC_DIFFICULTY
                or set(request) != {"difficulty_id", "team_id", "outcome", "use_seconds"}
                or type(request.get("difficulty_id")) is not int
                or request.get("difficulty_id") != FINAL_MYTHIC_DIFFICULTY
                or type(request.get("team_id")) is not int
                or request.get("team_id") != FINAL_MYTHIC_TEAM_NUM
                or type(request.get("outcome")) is not int or request["outcome"] != 1
                or not _uint(request.get("use_seconds"))):
            _fail("black-zone-complete-intent-invalid")
        return
    if kind == "weekly_boss_reset":
        if (set(request) != {"boss_id"} or type(request.get("boss_id")) is not int
                or request["boss_id"] != target or target not in ALL_BOSS_RULES):
            _fail("boss-reset-intent-invalid")
        return
    fields = {"id", "affix_index_list", "time_index_list", "diffculty_index"}
    if kind == "weekly_boss_complete":
        fields |= {"outcome"}
        if 'hero_ids' in request:
            fields.add('hero_ids')
            heroes = _team_list(request['hero_ids'])
            if not heroes or any(not hero for hero in heroes):
                _fail('complete-team-invalid')
    if (set(request) != fields or type(request.get("id")) is not int
            or request["id"] != target or target not in ALL_BOSS_RULES):
        _fail("boss-intent-invalid")
    if (type(request.get("diffculty_index")) is not int
            or not 1 <= request["diffculty_index"] <= len(DIFFICULTY_POINTS)):
        _fail("difficulty-unavailable")
    score_for_selection(target, request["diffculty_index"],
                        request["affix_index_list"], request["time_index_list"])
    if (kind == "weekly_boss_complete"
            and (type(request.get("outcome")) is not int or request["outcome"] != 1)):
        _fail("complete-intent-invalid")


def validate_transaction(transaction: object) -> None:
    validate_intent(transaction)


def allowed_targets(values: object) -> dict[str, set[int]]:
    normal = values.get(45001) if type(values) is dict else None
    rows = normal.get('boss_challenge_list') if type(normal) is dict else None
    normal_targets = ({row['group_id'] for row in rows if type(row) is dict
                       and _uint(row.get('group_id'), positive=True)} if type(rows) is list else set())
    return {
        "weekly_mode_select": set(DIFFICULTY_LIST),
        "weekly_boss_select": set(ALL_BOSS_RULES),
        "weekly_boss_complete": set(ALL_BOSS_RULES),
        "weekly_black_zone_complete": {FINAL_MYTHIC_DIFFICULTY},
        "weekly_mode_reset": {MODE_SELECT},
        "weekly_boss_reset": set(ALL_BOSS_RULES),
        "weekly_black_zone_select": set(BLACK_ZONE_RULES),
        "weekly_black_zone_reset": {1},
        "weekly_black_zone_stage_complete": set(BLACK_ZONE_RULES),
        "weekly_black_zone_claim": {1},
        "weekly_dream_claim": {101, MODE_SELECT},
        "weekly_boss_team": set(ALL_BOSS_RULES) | set(dream_normal_data.GROUPS) | normal_targets,
        "weekly_normal_select": set(normal_rules.REWARDS),
        "weekly_normal_read": {1},
        "weekly_normal_claim": {1,2,3},
        "weekly_normal_complete": set(normal_rules.STARS) | set(range(3027001,3027040)),
        "weekly_normal_begin": set(normal_rules.STARS) | set(range(3027001,3027040)),
        "weekly_dream_normal_begin": set(dream_normal_data.STAGE_IDS),
        "weekly_dream_normal_complete": set(dream_normal_data.STAGE_IDS),
        "weekly_dream_normal_reset": set(dream_normal_data.GROUPS),
        "weekly_dream_normal_claim": {r['star'] for a in dream_normal_data.AREAS.values() for r in a['rewards']},
    }


class Projector:
    """Replay only local selections and computed best-point state."""

    def __init__(self, values: object):
        # Never seed this state from an account provider. The local roster and
        # best points are created only by the local mode-select intent.
        self._provider = None
        self._provider_updates: dict[int, dict] = {}
        self._response = {"result": 0}
        # Paid rewards are independent of resettable scores/selected mode.
        self._paid_points: set[int] = set()
        self._paid_points_101: set[int] = set()
        self._advance_states: dict = {}
        self._normal_state = None
        self._dream_normal_state = None
        self._period_state: dict = {}
        self._attempt_generation: dict = {}

    def advance_periods(self,now,values,*,roster_101=None,hold_101=False,
                        normal_rosters=None,hold_normal=False,legacy_dream_period=None):
        """Adopt or roll current SQL state forward without replaying old periods.

        Called only on detached SQLite candidates. First adoption preserves
        progress unless a captured calendar boundary and the Role watermark
        place the inherited Dream state before the current period.
        """
        # Read-only replay memos may borrow this transient dict from the
        # persisted projector. Rollover replaces provider rows below, so copy
        # only the small map before its first writes and keep its values shared.
        self._provider_updates = dict(getattr(self, '_provider_updates', {}))
        state = deepcopy(getattr(self,'_period_state',{}))
        status = values.get(44019)
        normal = getattr(self, '_normal_state', None)
        if (type(status) is dict and type(normal) is dict
                and status.get('difficulty') != normal.get('difficulty')):
            # The old captured 44016 selector can move into or out of a
            # difficulty this projector does not own. Rebuild the supported
            # normal state from the selected provider instead of retaining a
            # stale difficulty across SQLite checkpoint restoration.
            self._normal_state = None
        if getattr(self, '_normal_state', None) is None:
            # Historical captures may contain a mode or difficulty outside
            # this implementation's catalog. Preserve those wire providers and
            # let an actual normal-mode intent reject them, rather than making
            # unrelated projections or login depend on unsupported state.
            try:
                self._normal_state = normal_seed(values)
            except ValueError:
                self._normal_state = None
        if (type(state) is not dict or set(state)-{'dream','mythic'}
                or any(not _uint(start,positive=True) or period_bounds(family,start)[0] != start
                       for family,start in state.items())):
            _fail('period-state-invalid')
        changes = []
        for family,present in (('dream',45201 in values or self._provider is not None),
                               ('mythic',44023 in values or 44019 in values)):
            if not present:
                continue
            start,_end = period_bounds(family,now)
            previous = state.get(family)
            if family == 'dream' and previous is None and legacy_dream_period is not None and legacy_dream_period < start:
                previous = legacy_dream_period
            if previous is not None and start < previous:
                continue
            has_101 = ((type(self._provider) is dict and self._provider.get('advance_id') == 101)
                       or 101 in getattr(self, '_advance_states', {}))
            if (family == 'dream' and previous is not None and start > previous
                    and ((has_101 and hold_101)
                         or (getattr(self, '_dream_normal_state', None) is not None and hold_normal))):
                continue
            if previous != start:
                if previous is not None:
                    if family == 'dream':
                        if has_101 and (type(roster_101) is not list or len(roster_101) != 3
                                        or len(set(roster_101)) != 3 or any(i not in ALL_BOSS_RULES for i in roster_101)):
                            _fail('period-roster-invalid')
                        active_101 = type(self._provider) is dict and self._provider.get('advance_id') == 101
                        self._paid_points = set()
                        self._paid_points_101 = set()
                        self._advance_states = {}
                        if self._provider is not None:
                            self._provider = initial_provider(101, roster_101) if active_101 else initial_provider()
                        if has_101 and not active_101:
                            self._advance_states[101] = initial_provider(101, roster_101)
                    else:
                        if 44023 in values:
                            black = validate_black_zone_provider(values[44023])
                            black.update(receive_reward=[],clear_list=[],challenge_info=[])
                            self._provider_updates[44023] = black
                        normal = getattr(self, '_normal_state', None)
                        if normal is not None:
                            normal_providers(normal)
                            normal.update(stars={}, claimed=[], cleared=[], generation=normal['generation'] + 1)
                            status, progress = normal_providers(normal)
                            self._provider_updates.update({44019:status, 44009:progress})
                state[family] = start
                changes.append({'family':family,'previous_period':previous,'period_id':start,
                                'adopted':previous is None})
            # A future watermark survives a clock rollback, including its UI
            # deadline. Updating a deadline does not mint a new period.
            held = state[family]
            deadline = period_bounds(family,held)[1]
            if family == 'dream' and type(values.get(45201)) is dict:
                menu = deepcopy(values[45201])
                menu['next_refresh_time'] = deadline
                self._provider_updates[45201] = menu
            if family == 'dream' and getattr(self, '_dream_normal_state', None) is not None:
                from v5_server.business import h09_dream_normal_rules as dream_normal
                self._dream_normal_state = dream_normal.advance(
                    self._dream_normal_state, held, dream_normal_day(now), normal_rosters)
                self._provider_updates[45001] = dream_normal.provider(self._dream_normal_state)
            if family == 'mythic' and type(values.get(44007)) is dict:
                clock = deepcopy(values[44007])
                clock['next_refresh_timestamp'] = deadline
                self._provider_updates[44007] = clock
        self._period_state = state
        return changes

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", object, dict, dict]:
        validate_intent(transaction)
        if type(values) is not dict:
            _fail("projection-values-invalid")
        trial = deepcopy(self)
        trial._provider_updates = {}
        kind = transaction["kind"]
        request = transaction["request"]
        rewards = []
        if kind == "weekly_mode_select":
            selected = request['select']
            if selected in dream_normal_data.AREA_IDS:
                from v5_server.business import h09_dream_normal_rules as dream_normal
                normal = getattr(trial, '_dream_normal_state', None)
                if normal is None:
                    existing = values.get(45001)
                    normal = (dream_normal.adopt(existing, request['period_id'],
                              dream_normal_day(transaction['timestamp']), request['rosters'])
                              if existing is not None else dream_normal.initial(request['period_id'],
                              dream_normal_day(transaction['timestamp']), selected, request['rosters']))
                normal = dream_normal.advance(normal, request['period_id'],
                    dream_normal_day(transaction['timestamp']), request['rosters'])
                trial._dream_normal_state = dream_normal.select(normal, selected)
            else:
                states = deepcopy(getattr(trial, '_advance_states', {}))
                if trial._provider is not None:
                    old = validate_mode_provider(trial._provider)
                    states[old['advance_id']] = old
                provider = (validate_mode_provider(states[selected]) if selected in states
                            else initial_provider(selected, request.get('roster')))
                trial._advance_states = states
                paid = getattr(trial, '_paid_points_101', set()) if selected == 101 else trial._paid_points
                provider['receive_point_list'] = sorted(paid)
                trial._provider = provider
            mode = values.get(45201)
            if (type(mode) is not dict
                    or set(mode) != {"mode", "next_refresh_time", "difficulty_list"}
                    or not _uint(mode.get("mode"))
                    or not _uint(mode.get("next_refresh_time"))
                    or type(mode.get("difficulty_list")) is not list
                    or tuple(mode["difficulty_list"]) != DIFFICULTY_LIST):
                _fail("menu-provider-invalid")
            mode_provider = deepcopy(mode)
            mode_provider["mode"] = 1 if selected in dream_normal_data.AREA_IDS else MODE_VALUE
            selected_at = transaction["timestamp"]
            if 'dream' in getattr(trial,'_period_state',{}):
                mode_provider['next_refresh_time'] = period_bounds('dream',trial._period_state['dream'])[1]
            elif mode_provider["next_refresh_time"] <= selected_at:
                deadline = selected_at + LOCAL_MENU_WINDOW_SECONDS
                if not _uint(deadline, positive=True):
                    _fail("menu-clock-overflow")
                mode_provider["next_refresh_time"] = deadline
            trial._provider_updates = {45201: mode_provider}
            if selected in dream_normal_data.AREA_IDS:
                trial._provider_updates[45001] = dream_normal.provider(trial._dream_normal_state)
        elif kind.startswith('weekly_dream_normal_'):
            from v5_server.business import h09_dream_normal_rules as dream_normal
            normal = dream_normal.validate(getattr(trial, '_dream_normal_state', None))
            if (type(values.get(45201)) is not dict or values[45201].get('mode') != 1
                    or normal['area_id'] != request['area_id'] or normal['period_id'] != request['period_id']
                    or normal['generation'] != request['generation']):
                _fail('dream-normal-state-stale')
            action = kind.removeprefix('weekly_dream_normal_')
            if action in ('begin', 'complete'):
                if type(own) is not dict or type(own.get('hero_info_list')) is not list:
                    _fail('dream-normal-own-invalid')
                owned = {row.get('hero_base_info', {}).get('id') for row in own['hero_info_list']
                         if type(row) is dict and row.get('unlock') == 1 and type(row.get('hero_base_info')) is dict}
                if any(hero not in owned for hero in request['hero_ids']):
                    _fail('dream-normal-hero-not-owned')
                common = (normal, transaction['target_id'], request['hero_ids'],
                          request['period_id'], request['generation'])
                normal = (dream_normal.begin(*common) if action == 'begin' else dream_normal.complete(
                    *common, request['outcome'], request['elapsed_ms'], request['dead_count']))
            elif action == 'reset':
                normal = dream_normal.reset(normal, transaction['target_id'])
            else:
                normal, rewards = dream_normal.claim(normal, transaction['target_id'])
            trial._dream_normal_state = normal
            trial._provider_updates = {45001: dream_normal.provider(normal)}
        elif kind == "weekly_black_zone_select":
            provider, _ = select_black_zone_tier(values, request["difficulty_id"])
            trial._provider_updates = {44023: provider}
        elif kind == "weekly_black_zone_reset":
            provider = validate_black_zone_provider(values.get(44023))
            provider['challenge_info'] = []
            trial._provider_updates = {44023: provider}
        elif kind in ('weekly_normal_select', 'weekly_normal_read', 'weekly_normal_begin', 'weekly_normal_claim', 'weekly_normal_complete'):
            normal = deepcopy(getattr(trial, '_normal_state', None))
            if normal is None:
                normal = normal_seed(values)
            if normal is None:
                _fail('normal-provider-unavailable')
            normal_providers(normal)
            if kind == 'weekly_normal_select':
                if transaction['target_id'] not in normal['allowed']:
                    _fail('normal-difficulty-not-open')
                if normal['difficulty'] != transaction['target_id']:
                    normal['difficulty'] = transaction['target_id']
                    normal['generation'] += 1
            elif kind == 'weekly_normal_read':
                normal['new'] = False
            elif kind == 'weekly_normal_claim':
                if (request['difficulty'] != normal['difficulty']
                        or request['period_id'] != getattr(trial, '_period_state', {}).get('mythic')
                        or transaction['target_id'] in normal['claimed']
                        or len(normal['stars'].get(str(normal['difficulty']), [])) < transaction['target_id']):
                    _fail('normal-claim-not-eligible')
                normal['claimed'] = sorted(normal['claimed'] + [transaction['target_id']])
                rewards = deepcopy(normal_rules.REWARDS[normal['difficulty']])
            elif kind == 'weekly_normal_begin':
                if (request['difficulty'] != normal['difficulty'] or request['generation'] != normal['generation']
                        or request['period_id'] != getattr(trial, '_period_state', {}).get('mythic')):
                    _fail('normal-battle-stale')
                normal['generation'] += 1
            else:
                difficulty, partition_id, main = normal_rules.partition(transaction['target_id'])
                if (difficulty != normal['difficulty'] or request['generation'] != normal['generation']
                        or request['period_id'] != getattr(trial, '_period_state', {}).get('mythic')):
                    _fail('normal-battle-stale')
                from types import SimpleNamespace
                report = SimpleNamespace(outcome=request['outcome'], elapsed_ms=request['elapsed_ms'],
                                         stat_ids=tuple(request['stat_ids']), stat_values=tuple(request['stat_values']))
                achieved, _rows = normal_rules.evaluate(transaction['target_id'], report)
                if main:
                    previous = normal['stars'].get(str(difficulty), [])
                    normal['stars'][str(difficulty)] = sorted(set(previous) | {i+1 for i, yes in enumerate(achieved) if yes})
                if request['outcome'] == 1 and partition_id not in normal['cleared']:
                    normal['cleared'] = sorted(normal['cleared'] + [partition_id])
                    required = {difficulty, *(difficulty * 100 + offset for offset in (1, 2, 3))}
                    if (values.get(0) == {'fresh_policy_version': 10}
                            and difficulty + 1 in normal_rules.REWARDS
                            and difficulty + 1 not in normal['allowed']
                            and required.issubset(normal['cleared'])):
                        normal['allowed'] = sorted(normal['allowed'] + [difficulty + 1])
                        normal['new'] = True
                normal['generation'] += 1
            trial._normal_state = normal
            status, progress = normal_providers(normal)
            trial._provider_updates = {44019:status, 44009:progress}
        elif kind == 'weekly_boss_team':
            mode = request['mode']
            menu = values.get(45201)
            if type(menu) is not dict or menu.get('mode') != mode:
                _fail('team-mode-mismatch')
            if mode == 1 and getattr(trial, '_dream_normal_state', None) is not None:
                from v5_server.business import h09_dream_normal_rules as dream_normal
                owned = {row.get('hero_base_info', {}).get('id') for row in own.get('hero_info_list', [])
                         if type(row) is dict and row.get('unlock') == 1 and type(row.get('hero_base_info')) is dict}
                trial._dream_normal_state = dream_normal.team(trial._dream_normal_state,
                    transaction['target_id'], request['heroes_cfg'], owned)
                trial._provider_updates = {45001: dream_normal.provider(trial._dream_normal_state)}
                trial._response = {'result': 0}
                return trial, own if shared else deepcopy(own), {}, {}
            provider = validate_mode_provider(trial._provider) if mode == 2 else deepcopy(values.get(45001))
            key = 'id' if mode == 2 else 'group_id'
            rows = provider.get('boss_list' if mode == 2 else 'boss_challenge_list') if type(provider) is dict else None
            if type(rows) is not list or len(rows) > 64:
                _fail('team-provider-invalid')
            chosen = [row for row in rows if type(row) is dict and row.get(key) == transaction['target_id']]
            if len(chosen) != 1:
                _fail('team-target-unavailable')
            team = _team_list(request['heroes_cfg'])
            if type(own) is not dict or type(own.get('hero_info_list')) is not list:
                _fail('team-own-invalid')
            owned = {row.get('hero_base_info', {}).get('id') for row in own.get('hero_info_list', [])
                     if type(row) is dict and row.get('unlock') == 1 and type(row.get('hero_base_info')) is dict}
            if any(hero and hero not in owned for hero in team):
                _fail('team-hero-not-owned')
            for row in rows:
                if (type(row) is not dict or type(row.get('used_heroes')) is not list
                        or any(not _uint(hero) for hero in row['used_heroes'])):
                    _fail('team-provider-invalid')
                if row is not chosen[0] and set(team) & (set(row['used_heroes']) - {0}):
                    _fail('team-hero-locked')
            chosen[0]['last_heroes_cfg'] = team
            if mode == 2:
                trial._provider = validate_mode_provider(provider)
            else:
                trial._provider_updates = {45001:provider}
        elif kind in ("weekly_black_zone_claim", "weekly_dream_claim"):
            black = kind == "weekly_black_zone_claim"
            family = 'mythic' if black else 'dream'
            adopted = getattr(trial,'_period_state',{}).get(family)
            if adopted is not None and request.get('period_id') != adopted:
                _fail('claim-period-mismatch')
            claim_values = dict(values)
            if not black:
                claim_values[45101] = validate_mode_provider(trial._provider)
            eligible = claim_ids(44030 if black else 45112, {}, claim_values,
                                 cumulative_black_zone=request.get('period_id') is not None)
            ids = request["claim_ids"]
            if any(claim_id not in eligible for claim_id in ids):
                _fail("claim-not-eligible")
            if not black and transaction['target_id'] != claim_values[45101]['advance_id']:
                _fail('claim-advance-mismatch')
            rewards = claim_rewards(black, ids, advance_id=transaction['target_id'])
            if black:
                provider = validate_black_zone_provider(values.get(44023))
                provider["receive_reward"] = sorted(set(provider["receive_reward"]) | set(ids))
                trial._provider_updates = {44023: provider}
            else:
                if transaction['target_id'] == 101:
                    trial._paid_points_101 = set(getattr(trial, '_paid_points_101', set()))
                    trial._paid_points_101.update(ids)
                    paid = trial._paid_points_101
                else:
                    trial._paid_points.update(ids)
                    paid = trial._paid_points
                provider = validate_mode_provider(trial._provider)
                provider["receive_point_list"] = sorted(paid)
                trial._provider = provider
        elif kind == "weekly_black_zone_stage_complete":
            provider = validate_black_zone_provider(values.get(44023))
            selection = black_zone_battle_selection(values, request["wire_dest"])
            if (selection.advance_id != request["difficulty_id"]
                    or selection.boss_id != request["team_id"]
                    or selection.stage_id != request["stage_id"]):
                _fail("black-zone-stage-mismatch")
            team = request["team_id"]
            spent = sum(row["use_time"] for row in provider["challenge_info"]
                        if row["team_id"] < team and row["clear_state"] != 0)
            if request["use_seconds"] > BLACK_ZONE_RULES[selection.advance_id]["time_limit"] - spent:
                _fail("black-zone-time-exhausted")
            # Replaying an earlier leg starts a new continuation from that leg.
            # Historical clear/paid rewards remain earned; later team rows no
            # longer describe this attempt and must not consume its budget.
            provider["challenge_info"] = [row for row in provider["challenge_info"]
                                          if row["team_id"] <= team]
            row = next((row for row in provider["challenge_info"] if row["team_id"] == team), None)
            if row is None:
                row = {"team_id": team}
                provider["challenge_info"].append(row)
            row.update(clear_state=FINAL_MYTHIC_CLEAR_STATE, use_time=request["use_seconds"])
            done = {row["team_id"] for row in provider["challenge_info"] if row["clear_state"] != 0}
            stages = black_zone_stages(values, selection.advance_id)
            if (all(team in done for team in range(1, len(stages) + 1))
                    and selection.advance_id not in provider["clear_list"]):
                provider["clear_list"].append(selection.advance_id)
            trial._provider_updates = {44023: provider}
        elif kind == "weekly_black_zone_complete":
            provider = validate_black_zone_provider(values.get(44023))
            if provider["now_difficulty"] != FINAL_MYTHIC_DIFFICULTY:
                _fail("black-zone-tier-mismatch")
            if FINAL_MYTHIC_DIFFICULTY not in provider["clear_list"]:
                provider["clear_list"].append(FINAL_MYTHIC_DIFFICULTY)
            row = next((item for item in provider["challenge_info"]
                        if item["team_id"] == FINAL_MYTHIC_TEAM_NUM), None)
            if row is None:
                row = {"team_id": FINAL_MYTHIC_TEAM_NUM}
                provider["challenge_info"].append(row)
            row["clear_state"] = FINAL_MYTHIC_CLEAR_STATE
            row["use_time"] = request["use_seconds"]
            trial._provider_updates = {44023: provider}
        else:
            if kind == "weekly_mode_reset":
                if (trial._provider is None
                        and (getattr(trial, '_dream_normal_state', None) is None
                             or values.get(45201, {}).get('mode') != 1)):
                    _fail('mode-reset-unselected')
                if getattr(trial, '_dream_normal_state', None) is not None:
                    from v5_server.business import h09_dream_normal_rules as dream_normal
                    if dream_normal.validate(trial._dream_normal_state)['claimed']:
                        _fail('dream-normal-reset-after-claim')
                mode = values.get(45201)
                if (type(mode) is not dict
                        or set(mode) != {"mode", "next_refresh_time", "difficulty_list"}
                        or not _uint(mode.get("mode"))
                        or not _uint(mode.get("next_refresh_time"))
                        or type(mode.get("difficulty_list")) is not list
                        or tuple(mode["difficulty_list"]) != DIFFICULTY_LIST):
                    _fail("menu-provider-invalid")
                mode_provider = deepcopy(mode)
                mode_provider["mode"] = 0
                trial._provider = None
                trial._advance_states = {}
                trial._provider_updates = {45201: mode_provider}
            else:
                provider = validate_mode_provider(trial._provider)
                boss_id = request["id"] if kind in (
                    "weekly_boss_select", "weekly_boss_complete",
                ) else request["boss_id"]
                row = next((item for item in provider["boss_list"] if item["id"] == boss_id), None)
                if row is None:
                    _fail("boss-unavailable")
                if kind == "weekly_boss_select":
                    row["affix_index_list"] = list(request["affix_index_list"])
                    row["time_index_list"] = list(request["time_index_list"])
                    row["diffculty_index"] = request["diffculty_index"]
                elif kind == "weekly_boss_complete":
                    heroes = request.get('hero_ids')
                    if heroes is not None:
                        for other in provider['boss_list']:
                            if other['id'] != boss_id and set(heroes) & set(other['used_heroes']):
                                _fail('team-hero-locked')
                        row['used_heroes'] = sorted(set(row['used_heroes']) | set(heroes))
                        if len(row['used_heroes']) > 8:
                            _fail('team-hero-limit')
                    points = score_for_selection(
                        boss_id, request["diffculty_index"],
                        request["affix_index_list"], request["time_index_list"],
                    )
                    row["max_point"] = max(row["max_point"], points)
                else:
                    row["max_point"] = 0
                    row["used_heroes"] = []
                trial._provider = provider
        generation_family = None
        if kind in ("weekly_black_zone_select", "weekly_black_zone_reset",
                    "weekly_black_zone_stage_complete", "weekly_black_zone_complete"):
            generation_family = 'mythic'
        elif kind in ("weekly_mode_select", "weekly_mode_reset", "weekly_boss_select",
                      "weekly_boss_reset", "weekly_boss_complete", "weekly_boss_team"):
            generation_family = 'dream'
        if generation_family is not None:
            generations = deepcopy(getattr(trial, '_attempt_generation', {}))
            if (type(generations) is not dict or set(generations) - {'mythic', 'dream'}
                    or any(type(v) is not int or not 0 <= v < 0xffffffffffffffff
                           for v in generations.values())):
                _fail('attempt-generation-invalid')
            generations[generation_family] = generations.get(generation_family, 0) + 1
            trial._attempt_generation = generations
        trial._response = {"result": 0, "item_list": rewards} if rewards else {"result": 0}
        own_candidate = own if shared else deepcopy(own)
        return trial, own_candidate, {}, {}

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict]:
        if (type(balances) is not dict or type(sources) is not dict
                or balances is sources):
            _fail("inventory-invalid")
        trial, _own, costs, refunds = self.preview(transaction, own, values, shared=True)
        if costs or refunds:
            _fail("unexpected-inventory-effect")
        rewards = deepcopy(trial._response.get("item_list", []))
        next_balances, next_sources = dict(balances), dict(sources)
        for row in rewards:
            item_id, amount = row["id"], row["num"]
            source = REWARD_ITEM_SOURCES[item_id]
            provider = values.get(source)
            field = "currency_list" if source == 15009 else "material_list"
            if type(provider) is not dict or type(provider.get(field)) is not list:
                _fail("inventory-provider-missing")
            if ((item_id in next_balances) != (item_id in next_sources)
                    or (item_id in next_sources and
                        (type(next_sources[item_id]) is not int or next_sources[item_id] != source))):
                _fail("inventory-source-conflict")
            current = next_balances.get(item_id, 0)
            if not _uint(current) or current > _UINT32_MAX - amount:
                _fail("inventory-overflow")
            next_balances[item_id], next_sources[item_id] = current + amount, source
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        self._provider = trial._provider
        self._provider_updates = trial._provider_updates
        self._response = trial._response
        self._paid_points = trial._paid_points
        self._paid_points_101 = set(getattr(trial, '_paid_points_101', set()))
        self._advance_states = deepcopy(getattr(trial, '_advance_states', {}))
        self._normal_state = deepcopy(getattr(trial, '_normal_state', None))
        self._dream_normal_state = deepcopy(getattr(trial, '_dream_normal_state', None))
        self._period_state = deepcopy(getattr(trial,'_period_state',{}))
        self._attempt_generation = deepcopy(getattr(trial,'_attempt_generation',{}))
        return rewards

    def render_into(self, values: object) -> dict:
        if type(values) is not dict:
            _fail("render-values-invalid")
        if self._provider is not None:
            values[PROVIDER_COMMAND] = validate_mode_provider(self._provider)
        return values


__all__ = [
    "AFFIX_POINTS", "BLACK_ZONE_RULES", "DREAM_REWARDS", "REWARD_ITEM_SOURCES",
    "BOSS_IDS", "BOSS_RULES", "DEPENDENCY_PROVIDER_COMMANDS",
    "DIFFICULTY_POINTS", "DIFFICULTY_LIST", "EXTRA_PROVIDER_COMMANDS",
    "FINAL_MYTHIC_DIFFICULTY", "FINAL_MYTHIC_STAGE_ID", "FINAL_MYTHIC_TIME_LIMIT",
    "FINAL_MYTHIC_WIRE_DEST", "FINAL_MYTHIC_CLEAR_STATE", "LOCAL_MENU_WINDOW_SECONDS", "MAX_AFFIX_COUNT", "MODE_SELECT", "MODE_VALUE",
    "NO_TASK_EFFECT", "NOTIFY_PROVIDER", "PROVIDER_COMMAND", "RESULT_ONLY_RESPONSE",
    "RPC_SPECS", "RULES_DOCUMENT", "RULES_SHA256", "TRANSACTION_KINDS",
    "WeeklyBattleSelection", "WeeklyModeError", "Projector", "allowed_targets",
    "battle_selection", "black_zone_battle_selection", "black_zone_stages",
    "black_zone_notification_provider", "initial_black_zone_selection", "initial_boss_row",
    "initial_provider", "make_black_zone_complete_transaction", "make_boss_complete_transaction",
    "make_boss_reset_transaction", "make_boss_select_transaction", "make_mode_reset_transaction",
    "make_mode_select_transaction", "score_for_selection", "validate_black_zone_provider",
    "make_black_zone_select_transaction", "make_claim_transaction", "claim_ids", "claim_rewards",
    "validate_intent", "validate_mode_provider", "validate_transaction",
]
