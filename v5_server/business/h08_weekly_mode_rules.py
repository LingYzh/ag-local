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


PROVIDER_COMMAND = 45101
EXTRA_PROVIDER_COMMANDS = (44023, 45201)
DEPENDENCY_PROVIDER_COMMANDS = (44021, 44023, 45201)
TRANSACTION_KINDS = frozenset({
    "weekly_mode_select", "weekly_boss_select", "weekly_boss_complete",
    "weekly_black_zone_complete", "weekly_mode_reset", "weekly_boss_reset",
    "weekly_black_zone_select", "weekly_black_zone_stage_complete",
    "weekly_black_zone_claim", "weekly_dream_claim",
})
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

# Static ActivityAffixPoolCfg point values for the union of the four pools.
AFFIX_POINTS = {
    9933: 1500, 9934: 1500, 9935: 1500, 9937: 1500, 9938: 1500,
    9940: 1500, 9941: 1500, 9943: 1500,
    99330: 4000, 99340: 4000, 99380: 4000, 99410: 4000,
}

DIFFICULTY_LIST = (3, 4, 101, 102)
BOSS_IDS = tuple(BOSS_RULES)
_UINT32_MAX = 0xFFFF_FFFF

RULES_DOCUMENT = {
    "format_version": 2,
    "bundle_sha256": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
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
                       "legacy": "saved tier1 completion and captured selection intents retain their meaning"},
        "dream_reconstruction": {
            "advance_id": 102, "boss_ids": list(BOSS_IDS),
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
    "claims": {"black_zone": "clear_list minus receive_reward, static reward_list",
               "dream_rewards": DREAM_REWARDS, "sources": REWARD_ITEM_SOURCES,
               "dream_eligibility": "sum of local boss max_point >= threshold",
               "reset": "paid claims survive boss/mode reset and re-selection",
               "rollover": "no automatic reward rollover inferred from local menu deadline",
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


def initial_boss_row(boss_id: int) -> dict:
    if boss_id not in BOSS_RULES:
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


def initial_provider() -> dict:
    """Build the deterministic local provider after selecting advance 102."""
    return {
        "advance_id": MODE_SELECT,
        "boss_list": [initial_boss_row(boss_id) for boss_id in BOSS_IDS],
        "receive_point_list": [],
    }


def validate_mode_provider(provider: object) -> dict:
    if type(provider) is not dict or set(provider) != {
            "advance_id", "boss_list", "receive_point_list"}:
        _fail("provider-invalid")
    if provider["advance_id"] != MODE_SELECT or type(provider["advance_id"]) is not int:
        _fail("advance-unavailable")
    rows = provider["boss_list"]
    if type(rows) is not list or [row.get("id") for row in rows if type(row) is dict] != list(BOSS_IDS):
        _fail("boss-roster-invalid")
    points = _id_list(provider["receive_point_list"], maximum=len(DREAM_REWARDS), label="received-points")
    if any(point not in DREAM_REWARDS for point in points):
        _fail("cycle-claim-state-unavailable")
    for row in rows:
        if type(row) is not dict or set(row) != {
                "id", "unlock_timestamp", "max_point", "used_heroes",
                "last_heroes_cfg", "affix_index_list", "time_index_list",
                "diffculty_index"}:
            _fail("boss-row-invalid")
        boss_id = row["id"]
        if (type(boss_id) is not int or boss_id not in BOSS_RULES
                or not _uint(row["unlock_timestamp"])
                or not _uint(row["max_point"])
                or not _uint(row["diffculty_index"], positive=True)
                or row["diffculty_index"] > len(DIFFICULTY_POINTS)):
            _fail("boss-row-invalid")
        _id_list(row["used_heroes"], maximum=8, label="used-heroes")
        _id_list(row["last_heroes_cfg"], maximum=8, label="last-heroes")
        affixes = _id_list(row["affix_index_list"], maximum=MAX_AFFIX_COUNT,
                           label="affixes")
        if any(affix not in BOSS_RULES[boss_id]["affix_pool"] for affix in affixes):
            _fail("affix-unavailable")
        times = _id_list(row["time_index_list"], maximum=0, label="times")
        if any(value not in BOSS_RULES[boss_id]["time_pool"] for value in times):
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
    if not choices or any(tier not in BLACK_ZONE_RULES for tier in choices):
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
    result["challenge_info"] = [
        {key: deepcopy(row[key]) for key in _BLACK_ZONE_CHALLENGE_FIELDS}
        for row in state["challenge_info"]
    ]
    return result


def score_for_selection(boss_id: int, difficulty_index: int,
                        affix_ids: object, time_ids: object = ()) -> int:
    """Calculate the local max-point value from frozen configuration only."""
    rule = BOSS_RULES.get(boss_id) if type(boss_id) is int else None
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
    rule = BOSS_RULES[boss_id]
    affixes = tuple(row["affix_index_list"])
    times = tuple(row["time_index_list"])
    difficulty = row["diffculty_index"]
    score_for_selection(boss_id, difficulty, affixes, times)
    return WeeklyBattleSelection(
        "dream_reconstruction", MODE_SELECT, boss_id, rule["stage_id"],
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
    if tier not in provider["difficulty_id_can_choose"]:
        _fail("black-zone-tier-unselected")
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


def claim_ids(command: int, request: dict, values: dict) -> list[int]:
    """Derive eligible IDs from projected progress and paid claims."""
    if command in (44028, 44030):
        provider = validate_black_zone_provider(values.get(44023))
        eligible = sorted(set(provider["clear_list"]) - set(provider["receive_reward"]))
        eligible = [tier for tier in eligible if tier in BLACK_ZONE_RULES]
        requested = request.get("difficulty_id") if command == 44028 else None
    elif command in (45102, 45112):
        provider = validate_mode_provider(values.get(45101))
        score = sum(row["max_point"] for row in provider["boss_list"])
        eligible = [point for point in sorted(DREAM_REWARDS)
                    if point <= score and point not in provider["receive_point_list"]]
        requested = request.get("point") if command == 45102 else None
    else:
        _fail("claim-command-invalid")
    if command in (44028, 45102):
        if type(requested) is not int or requested not in eligible:
            _fail("claim-not-eligible")
        return [requested]
    return eligible


def claim_rewards(black_zone: bool, ids: list[int]) -> list[dict]:
    totals = {}
    for claim_id in ids:
        rewards = BLACK_ZONE_RULES[claim_id]["rewards"] if black_zone else DREAM_REWARDS[claim_id]
        for row in rewards:
            totals[row["id"]] = totals.get(row["id"], 0) + row["num"]
            if not _uint(totals[row["id"]], positive=True):
                _fail("claim-reward-overflow")
    return [{"id": item_id, "num": amount} for item_id, amount in sorted(totals.items())]


def make_claim_transaction(command: int, request: dict, values: dict, now: object) -> dict | None:
    ids = claim_ids(command, request, values)
    if not ids:
        return None
    black = command in (44028, 44030)
    return _new_transaction("weekly_black_zone_claim" if black else "weekly_dream_claim",
                            1 if black else MODE_SELECT, {"claim_ids": ids}, now)


def make_mode_select_transaction(select: object, now: object) -> dict | None:
    if type(select) is not int or select != MODE_SELECT or not _uint(now, positive=True):
        return None
    tx = {"kind": "weekly_mode_select", "target_id": MODE_SELECT,
          "items": [], "timestamp": now, "request": {"select": select}}
    validate_intent(tx)
    return tx


def make_boss_select_transaction(boss_id: object, affix_ids: object,
                                 time_ids: object, difficulty: object,
                                 now: object) -> dict | None:
    if (type(boss_id) is not int or boss_id not in BOSS_RULES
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
    tx = {"kind": "weekly_boss_complete", "target_id": selection.boss_id,
          "items": [], "timestamp": now, "request": request}
    try:
        validate_intent(tx)
    except WeeklyModeError:
        return None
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
    if type(boss_id) is not int or boss_id not in BOSS_RULES or not _uint(now, positive=True):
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
    if kind == "weekly_black_zone_select":
        if (target not in BLACK_ZONE_RULES or set(request) != {"difficulty_id"}
                or type(request["difficulty_id"]) is not int or request["difficulty_id"] != target):
            _fail("black-zone-select-intent-invalid")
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
        if target != (1 if black else MODE_SELECT) or set(request) != {"claim_ids"}:
            _fail("claim-intent-invalid")
        ids = _id_list(request["claim_ids"], maximum=30 if black else 13, label="claim-ids")
        if (not ids or ids != sorted(ids)
                or any(claim_id not in (BLACK_ZONE_RULES if black else DREAM_REWARDS) for claim_id in ids)):
            _fail("claim-intent-invalid")
        return
    if kind == "weekly_mode_select":
        if set(request) != {"select"} or request["select"] != MODE_SELECT or target != MODE_SELECT:
            _fail("mode-intent-invalid")
        return
    if kind == "weekly_mode_reset":
        if request != {} or target != MODE_SELECT:
            _fail("mode-reset-intent-invalid")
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
                or request["boss_id"] != target or target not in BOSS_RULES):
            _fail("boss-reset-intent-invalid")
        return
    fields = {"id", "affix_index_list", "time_index_list", "diffculty_index"}
    if kind == "weekly_boss_complete":
        fields |= {"outcome"}
    if (set(request) != fields or type(request.get("id")) is not int
            or request["id"] != target or target not in BOSS_RULES):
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
    return {
        "weekly_mode_select": {MODE_SELECT},
        "weekly_boss_select": set(BOSS_IDS),
        "weekly_boss_complete": set(BOSS_IDS),
        "weekly_black_zone_complete": {FINAL_MYTHIC_DIFFICULTY},
        "weekly_mode_reset": {MODE_SELECT},
        "weekly_boss_reset": set(BOSS_IDS),
        "weekly_black_zone_select": set(BLACK_ZONE_RULES),
        "weekly_black_zone_stage_complete": set(BLACK_ZONE_RULES),
        "weekly_black_zone_claim": {1},
        "weekly_dream_claim": {MODE_SELECT},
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
            provider = (validate_mode_provider(trial._provider)
                        if trial._provider is not None else initial_provider())
            provider["receive_point_list"] = sorted(trial._paid_points)
            mode = values.get(45201)
            if (type(mode) is not dict
                    or set(mode) != {"mode", "next_refresh_time", "difficulty_list"}
                    or not _uint(mode.get("mode"))
                    or not _uint(mode.get("next_refresh_time"))
                    or type(mode.get("difficulty_list")) is not list
                    or tuple(mode["difficulty_list"]) != DIFFICULTY_LIST):
                _fail("menu-provider-invalid")
            mode_provider = deepcopy(mode)
            mode_provider["mode"] = MODE_VALUE
            selected_at = transaction["timestamp"]
            if mode_provider["next_refresh_time"] <= selected_at:
                deadline = selected_at + LOCAL_MENU_WINDOW_SECONDS
                if not _uint(deadline, positive=True):
                    _fail("menu-clock-overflow")
                mode_provider["next_refresh_time"] = deadline
            trial._provider = provider
            trial._provider_updates = {45201: mode_provider}
        elif kind == "weekly_black_zone_select":
            provider = validate_black_zone_provider(values.get(44023))
            tier = request["difficulty_id"]
            if tier not in provider["difficulty_id_can_choose"]:
                _fail("black-zone-choice-not-open")
            black_zone_stages(values, tier)
            if provider["now_difficulty"] != tier:
                provider["now_difficulty"] = tier
                provider["challenge_info"] = []
            trial._provider_updates = {44023: provider}
        elif kind in ("weekly_black_zone_claim", "weekly_dream_claim"):
            black = kind == "weekly_black_zone_claim"
            claim_values = dict(values)
            if not black:
                claim_values[45101] = validate_mode_provider(trial._provider)
            eligible = claim_ids(44030 if black else 45112, {}, claim_values)
            ids = request["claim_ids"]
            if any(claim_id not in eligible for claim_id in ids):
                _fail("claim-not-eligible")
            rewards = claim_rewards(black, ids)
            if black:
                provider = validate_black_zone_provider(values.get(44023))
                provider["receive_reward"] = sorted(set(provider["receive_reward"]) | set(ids))
                trial._provider_updates = {44023: provider}
            else:
                trial._paid_points.update(ids)
                provider = validate_mode_provider(trial._provider)
                provider["receive_point_list"] = sorted(trial._paid_points)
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
            provider = validate_mode_provider(trial._provider)
            if kind == "weekly_mode_reset":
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
                trial._provider_updates = {45201: mode_provider}
            else:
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
                    points = score_for_selection(
                        boss_id, request["diffculty_index"],
                        request["affix_index_list"], request["time_index_list"],
                    )
                    row["max_point"] = max(row["max_point"], points)
                else:
                    row["max_point"] = 0
                    row["used_heroes"] = []
                trial._provider = provider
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
