"""Static rules, bounds, and validation primitives for Hella Pinball (activity 3840801)."""
from __future__ import annotations

import hashlib
import json
from types import MappingProxyType
from uuid import UUID


ACTIVITY_ID = 3840801
ACTIVE_SLOTS = 2
BASE_LEVEL = 1
MAX_LEVEL = 13

BARRIER_TYPE_NORMAL = 1
BARRIER_TYPE_BOSS = 2
BARRIER_TYPE_CHALLENGE = 3

SKILL_TYPE_ACTIVE = 1
SKILL_TYPE_PASSIVE = 2
UNLOCKABLE_SKILL_TYPES = (SKILL_TYPE_ACTIVE, SKILL_TYPE_PASSIVE)

CONDITION_CLEAR_STAGE = 392001
CONDITION_STORY_HARM = 392002
CONDITION_CHALLENGE_BEST = 392003
CONDITION_CHALLENGE_POINTS = 392004
TASK_CONDITIONS = (
    CONDITION_CLEAR_STAGE,
    CONDITION_STORY_HARM,
    CONDITION_CHALLENGE_BEST,
    CONDITION_CHALLENGE_POINTS,
)

UINT32_MAX = 0xFFFFFFFF
UINT64_MAX = 0xFFFFFFFFFFFFFFFF

SCHEMA_SHA256 = "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0"
PINBALL_CONTRACT_SHA256 = "3c5623028352e63c201524cb1a59f13dbc2ac9d5fa2d890533acb9dfdf6307b5"
UPSTREAM_SERVICE_SHA256 = "0cd13b1aa0bd651c8db1aac204927d33e487b4c1046f3e27c8e18bee8f899312"
UPSTREAM_VERIFY_SHA256 = "46dce04c188041792b467da29872f1d06a4c65b9a355c7b5d7bb959d6c595a0e"
ASSIGNMENT_CFG_SHA256 = "52f2e4d7678df9ac28b4108d3a7932067c38ed362907b20209ff8a30542169ab"
ASSIGNMENT_CFG2_SHA256 = "1f76972c5257b1c47a23fb86270e2f0a60c296c19c8b6a388e6b1eab0cf4946b"
IDENTITY_NOTE_SHA256 = "ca6b5bfa127afe85bc7a30380aee87319f6ae985eb9f6706902f2e93330c4f6f"

LUA_SOURCE_SHA256 = MappingProxyType(
    {
        "decompiled_v2/x64/game/config/pinballstagecfg.lua": (
            "d5e1d7efede5bca6664561cf68d2fd8522b397b03ddc2e99ff603f580b950996"
        ),
        "decompiled_v2/x64/game/config/pinballskillcfg.lua": (
            "6635ed8e8843857859b414b8f732497312510d56bc5cf1b8f4f69f00512bd233"
        ),
        "decompiled_v2/x64/game/views/activity/submodule/pinball/hellapinball/hellapinballheroview.lua": (
            "88dee5af62ad977c5c230a8d3ef992e08a8127da62f1147d26129f935cea190c"
        ),
        "decompiled_v2/x64/game/config/battlehellapinballstagecfg.lua": (
            "f92e83b8b0d2b1483c4b1448dc71e6e2229552aa4f0a683b927c061b0d1b1f3f"
        ),
    }
)

STAGES = MappingProxyType(
    {
        stage_id: MappingProxyType(row)
        for stage_id, row in {
            40601: {
                "activity_id": 3840801,
                "pre_stage": 0,
                "lv_up": 2,
                "skill_unlock": 40603,
                "barrier_type": 1,
                "barrier_id": 5300101,
            },
            40602: {
                "activity_id": 3840801,
                "pre_stage": 40601,
                "lv_up": 3,
                "skill_unlock": 40607,
                "barrier_type": 1,
                "barrier_id": 5300102,
            },
            40603: {
                "activity_id": 3840801,
                "pre_stage": 40602,
                "lv_up": 4,
                "skill_unlock": 40610,
                "barrier_type": 1,
                "barrier_id": 5300103,
            },
            40604: {
                "activity_id": 3840801,
                "pre_stage": 40603,
                "lv_up": 5,
                "skill_unlock": 40613,
                "barrier_type": 1,
                "barrier_id": 5300104,
            },
            40605: {
                "activity_id": 3840801,
                "pre_stage": 40604,
                "lv_up": 6,
                "skill_unlock": 40604,
                "barrier_type": 2,
                "barrier_id": 5300105,
            },
            40606: {
                "activity_id": 3840801,
                "pre_stage": 40605,
                "lv_up": 7,
                "skill_unlock": 40608,
                "barrier_type": 1,
                "barrier_id": 5300106,
            },
            40607: {
                "activity_id": 3840801,
                "pre_stage": 40606,
                "lv_up": 8,
                "skill_unlock": 40611,
                "barrier_type": 1,
                "barrier_id": 5300107,
            },
            40608: {
                "activity_id": 3840801,
                "pre_stage": 40607,
                "lv_up": 9,
                "skill_unlock": 40605,
                "barrier_type": 1,
                "barrier_id": 5300108,
            },
            40609: {
                "activity_id": 3840801,
                "pre_stage": 40608,
                "lv_up": 10,
                "skill_unlock": 40609,
                "barrier_type": 1,
                "barrier_id": 5300109,
            },
            40610: {
                "activity_id": 3840801,
                "pre_stage": 40609,
                "lv_up": 11,
                "skill_unlock": 40606,
                "barrier_type": 1,
                "barrier_id": 5300110,
            },
            40611: {
                "activity_id": 3840801,
                "pre_stage": 40610,
                "lv_up": 12,
                "skill_unlock": 40612,
                "barrier_type": 1,
                "barrier_id": 5300111,
            },
            40612: {
                "activity_id": 3840801,
                "pre_stage": 40611,
                "lv_up": 13,
                "skill_unlock": 40615,
                "barrier_type": 1,
                "barrier_id": 5300112,
            },
            40650: {
                "activity_id": 3840801,
                "pre_stage": 0,
                "lv_up": 0,
                "skill_unlock": 0,
                "barrier_type": 3,
                "barrier_id": 0,
            },
        }.items()
    }
)

NORMAL_STAGES = tuple(
    sid
    for sid, row in STAGES.items()
    if row["barrier_type"] in (BARRIER_TYPE_NORMAL, BARRIER_TYPE_BOSS)
)
BOSS_STAGES = tuple(
    sid for sid, row in STAGES.items() if row["barrier_type"] == BARRIER_TYPE_BOSS
)
CHALLENGE_STAGES = tuple(
    sid for sid, row in STAGES.items() if row["barrier_type"] == BARRIER_TYPE_CHALLENGE
)
STAGE_IMPLIED_SKILLS = MappingProxyType(
    {sid: row["skill_unlock"] for sid, row in STAGES.items() if row["skill_unlock"] > 0}
)

SKILLS = MappingProxyType(
    {
        skill_id: MappingProxyType(row)
        for skill_id, row in {
            40601: {"activity_id": 3840801, "skill_type": 3, "skill_group": 0},
            40602: {"activity_id": 3840801, "skill_type": 3, "skill_group": 0},
            40603: {"activity_id": 3840801, "skill_type": 1, "skill_group": 0},
            40604: {"activity_id": 3840801, "skill_type": 1, "skill_group": 0},
            40605: {"activity_id": 3840801, "skill_type": 1, "skill_group": 0},
            40606: {"activity_id": 3840801, "skill_type": 1, "skill_group": 0},
            40607: {"activity_id": 3840801, "skill_type": 2, "skill_group": 1},
            40608: {"activity_id": 3840801, "skill_type": 2, "skill_group": 1},
            40609: {"activity_id": 3840801, "skill_type": 2, "skill_group": 1},
            40610: {"activity_id": 3840801, "skill_type": 2, "skill_group": 2},
            40611: {"activity_id": 3840801, "skill_type": 2, "skill_group": 2},
            40612: {"activity_id": 3840801, "skill_type": 2, "skill_group": 2},
            40613: {"activity_id": 3840801, "skill_type": 2, "skill_group": 3},
            40614: {"activity_id": 3840801, "skill_type": 2, "skill_group": 3},
            40615: {"activity_id": 3840801, "skill_type": 2, "skill_group": 3},
            40616: {"activity_id": 3840801, "skill_type": 4, "skill_group": 4},
            40617: {"activity_id": 3840801, "skill_type": 4, "skill_group": 4},
            40618: {"activity_id": 3840801, "skill_type": 4, "skill_group": 4},
            40619: {"activity_id": 3840801, "skill_type": 4, "skill_group": 5},
            40620: {"activity_id": 3840801, "skill_type": 4, "skill_group": 5},
            40621: {"activity_id": 3840801, "skill_type": 4, "skill_group": 5},
            40622: {"activity_id": 3840801, "skill_type": 4, "skill_group": 6},
            40623: {"activity_id": 3840801, "skill_type": 4, "skill_group": 6},
            40624: {"activity_id": 3840801, "skill_type": 4, "skill_group": 6},
            40625: {"activity_id": 3840801, "skill_type": 6, "skill_group": 0},
            40626: {"activity_id": 3840801, "skill_type": 6, "skill_group": 0},
            40627: {"activity_id": 3840801, "skill_type": 3, "skill_group": 0},
            40628: {"activity_id": 3840801, "skill_type": 3, "skill_group": 0},
        }.items()
    }
)

ACTIVE_SKILL_IDS = tuple(
    sid for sid, row in SKILLS.items() if row["skill_type"] == SKILL_TYPE_ACTIVE
)
PASSIVE_SKILL_IDS = tuple(
    sid for sid, row in SKILLS.items() if row["skill_type"] == SKILL_TYPE_PASSIVE
)
UNLOCKABLE_SKILL_IDS = tuple(
    sid for sid, row in SKILLS.items() if row["skill_type"] in UNLOCKABLE_SKILL_TYPES
)

BATTLES = MappingProxyType(
    {
        5300105: MappingProxyType(
            {"type": 603, "cost": 0, "hero_exp": 0, "user_exp": 0}
        )
    }
)

BATTLE_TO_STAGE = MappingProxyType(
    {
        row["barrier_id"]: sid
        for sid, row in STAGES.items()
        if row["barrier_type"] == BARRIER_TYPE_BOSS and row["barrier_id"] in BATTLES
    }
)


def _task(
    task_id: int,
    source_table: str,
    activity_id: int,
    task_type: int,
    condition: int,
    need: int,
    additional_parameter: tuple[int, ...],
    reward: tuple[tuple[int, int], ...],
    unlock_condition: tuple[int, int] = (1, 100),
) -> tuple[int, MappingProxyType]:
    return (
        task_id,
        MappingProxyType(
            {
                "id": task_id,
                "source_table": source_table,
                "activity_id": activity_id,
                "type": task_type,
                "condition": condition,
                "need": need,
                "additional_parameter": additional_parameter,
                "phase": 0,
                "pre_id": 0,
                "unlock_condition": unlock_condition,
                "reward": reward,
            }
        ),
    )


_TASK_ROWS = [
    _task(60525, "AssignmentCfg", 0, 211, 392001, 1, (40603,), ((41302, 50),), (30, 100)),
    _task(60526, "AssignmentCfg", 0, 211, 392001, 1, (40606,), ((40603, 100),), (30, 100)),
    _task(60527, "AssignmentCfg", 0, 211, 392001, 1, (40609,), ((40104, 80),), (30, 100)),
    _task(60528, "AssignmentCfg", 0, 211, 392001, 1, (40612,), ((1, 300),), (30, 100)),
    _task(150461, "AssignmentCfg2", 3820001, 402, 392001, 1, (40606,), ((53999, 50),)),
    _task(150462, "AssignmentCfg2", 3820001, 402, 392001, 1, (40609,), ((53999, 50),)),
    _task(150463, "AssignmentCfg2", 3820001, 402, 392001, 1, (40612,), ((53999, 50),)),
    *[
        _task(
            40604000 + index,
            "AssignmentCfg2",
            3840801,
            3002,
            392001,
            1,
            (40600 + index,),
            ((1, 40), (40104, 5), (2, 30000)),
        )
        for index in range(1, 13)
    ],
    *[
        _task(
            40605000 + index,
            "AssignmentCfg2",
            3800410,
            3002,
            392001,
            1,
            (40600 + index,),
            ((1, 40), (40504, 20), (40102, 30)),
        )
        for index in range(1, 7)
    ],
    *[
        _task(
            40605000 + index,
            "AssignmentCfg2",
            3800410,
            3002,
            392001,
            1,
            (40600 + index,),
            ((1, 40), (40414, 5), (40103, 10)),
        )
        for index in range(7, 13)
    ],
    _task(
        40605013,
        "AssignmentCfg2",
        3800411,
        3002,
        392002,
        9000,
        (1,),
        ((1, 50), (40603, 20), (40803, 10)),
    ),
    _task(
        40605014,
        "AssignmentCfg2",
        3800411,
        3002,
        392002,
        30000,
        (1,),
        ((1, 50), (40301, 1000), (40803, 10)),
    ),
    _task(
        40605015,
        "AssignmentCfg2",
        3800411,
        3002,
        392002,
        70000,
        (1,),
        ((1, 50), (40603, 30), (40803, 10)),
    ),
    _task(
        40605016,
        "AssignmentCfg2",
        3800411,
        3002,
        392002,
        100000,
        (1,),
        ((1, 50), (41401, 5), (40803, 10)),
    ),
    _task(
        40605017,
        "AssignmentCfg2",
        3800412,
        3002,
        392004,
        50000,
        (3,),
        ((1, 60), (40701, 20), (40202, 30)),
    ),
    _task(
        40605018,
        "AssignmentCfg2",
        3800412,
        3002,
        392004,
        100000,
        (3,),
        ((1, 60), (41302, 20), (40203, 20)),
    ),
    _task(
        40605019,
        "AssignmentCfg2",
        3800412,
        3002,
        392003,
        1,
        (3, 60000),
        ((1, 60), (41303, 5), (40603, 10)),
    ),
    _task(
        40607002,
        "AssignmentCfg2",
        3800407,
        9,
        392001,
        1,
        (40609,),
        ((14, 1500),),
    ),
]

TASKS = MappingProxyType(dict(_TASK_ROWS))


class PinballError(ValueError):
    """Domain validation error carrying a stable machine-readable reason code."""

    def __init__(self, message: str, *, code: str = "pinball_invalid") -> None:
        super().__init__(message)
        self.code = code


def fail(message: str, *, code: str = "pinball_invalid") -> None:
    raise PinballError(message, code=code)


def _freeze_for_json(value):
    if isinstance(value, MappingProxyType) or isinstance(value, dict):
        return {str(k): _freeze_for_json(v) for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))}
    if isinstance(value, (list, tuple)):
        return [_freeze_for_json(item) for item in value]
    return value


def canonical_json(value) -> str:
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"), sort_keys=True)


def sha256_json(value) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


RULES_DOCUMENT = MappingProxyType(
    {
        "version": 1,
        "activity_id": ACTIVITY_ID,
        "active_slots": ACTIVE_SLOTS,
        "base_level": BASE_LEVEL,
        "max_level": MAX_LEVEL,
        "schema_sha256": SCHEMA_SHA256,
        "source_sha256": {
            "pinball_contract": PINBALL_CONTRACT_SHA256,
            "assignment_cfg": ASSIGNMENT_CFG_SHA256,
            "assignment_cfg2": ASSIGNMENT_CFG2_SHA256,
            **dict(LUA_SOURCE_SHA256),
        },
        "stages": _freeze_for_json(STAGES),
        "skills": _freeze_for_json(SKILLS),
        "battles": _freeze_for_json(BATTLES),
        "tasks": _freeze_for_json(TASKS),
    }
)
RULES_SHA256 = sha256_json(_freeze_for_json(RULES_DOCUMENT))
POLICY = MappingProxyType(
    {
        "version": 1,
        "ruleset_sha256": RULES_SHA256,
        "schema_sha256": SCHEMA_SHA256,
        "identity_binding": ("save_id", "state_sha256", "revision", "performance_sequence"),
    }
)


def uint32(value, label: str = "value") -> int:
    if type(value) is not int or value < 0 or value > UINT32_MAX:
        fail(f"{label} must be uint32 (0..{UINT32_MAX}), got {value!r}", code="uint32_invalid")
    return value


def uint64(value, label: str = "value") -> int:
    if type(value) is not int or value < 0 or value > UINT64_MAX:
        fail(f"{label} must be uint64 (0..{UINT64_MAX}), got {value!r}", code="uint64_invalid")
    return value


def positive_int(value, label: str = "value") -> int:
    if type(value) is not int or value < 1:
        fail(f"{label} must be positive int, got {value!r}", code="positive_int_invalid")
    return value


def require_bool(value, label: str = "value") -> bool:
    if type(value) is not bool:
        fail(f"{label} must be strict bool, got {value!r}", code="bool_invalid")
    return value


def add_uint64(current: int, delta: int, label: str = "counter") -> int:
    cur = uint64(current, f"{label}.current")
    inc = uint64(delta, f"{label}.delta")
    total = cur + inc
    if total > UINT64_MAX:
        fail(f"{label} overflows uint64: {cur} + {inc} > {UINT64_MAX}", code="uint64_overflow")
    return total


def is_save_id(value) -> bool:
    if type(value) is not str:
        return False
    try:
        parsed = UUID(value)
    except (ValueError, AttributeError):
        return False
    return parsed.version == 4 and str(parsed) == value


def require_save_id(value, label: str = "save_id") -> str:
    if not is_save_id(value):
        fail(f"{label} must be canonical UUID4 string, got {value!r}", code="save_id_invalid")
    return value


def require_keys(mapping, required, optional=(), *, label: str = "payload") -> dict:
    if type(mapping) is not dict:
        fail(f"{label} must be dict, got {type(mapping).__name__}", code="mapping_invalid")
    for key in mapping:
        if type(key) is not str:
            fail(f"{label} key {key!r} must be str", code="unknown_field")
    req_set = frozenset(required)
    opt_set = frozenset(optional)
    allowed = req_set | opt_set
    unknown = sorted(set(mapping) - allowed)
    if unknown:
        fail(f"{label} contains unknown fields: {unknown}", code="unknown_field")
    missing = sorted(req_set - set(mapping))
    if missing:
        fail(f"{label} missing required fields: {missing}", code="missing_field")
    return mapping


def stage_row(stage_id) -> MappingProxyType:
    if type(stage_id) is not int or stage_id not in STAGES:
        fail(f"unknown stage_id: {stage_id!r}", code="unknown_stage")
    return STAGES[stage_id]


def skill_row(skill_id) -> MappingProxyType:
    if type(skill_id) is not int or skill_id not in SKILLS:
        fail(f"unknown skill_id: {skill_id!r}", code="unknown_skill")
    return SKILLS[skill_id]


def validate_stage_playable(cleared_set: set[int] | frozenset[int], stage_id: int, *, from_battle: bool = False) -> MappingProxyType:
    row = stage_row(stage_id)
    if type(from_battle) is not bool:
        fail(f"from_battle must be bool, got {from_battle!r}", code="bool_invalid")
    barrier_type = row["barrier_type"]
    if barrier_type == BARRIER_TYPE_BOSS:
        if not from_battle:
            fail(f"boss stage {stage_id} must settle from_battle=True", code="boss_requires_battle")
    elif from_battle:
        fail(f"non-boss stage {stage_id} cannot settle with from_battle=True", code="from_battle_only_for_boss")
    pre_stage = row["pre_stage"]
    if pre_stage != 0 and pre_stage not in cleared_set:
        fail(f"stage {stage_id} requires pre_stage {pre_stage}", code="pre_stage_not_cleared")
    if barrier_type == BARRIER_TYPE_CHALLENGE:
        missing = [sid for sid in NORMAL_STAGES if sid not in cleared_set]
        if missing:
            fail(
                f"challenge stage {stage_id} requires all normal stages cleared (missing {missing[0]})",
                code="challenge_requires_all_normal",
            )
    return row


def validate_equip_structure(skill_list) -> list[int]:
    if type(skill_list) is not list:
        fail(f"skill_list must be list, got {type(skill_list).__name__}", code="invalid_skill_list")
    if len(skill_list) > ACTIVE_SLOTS:
        fail(f"skill_list exceeds active slot limit {ACTIVE_SLOTS}", code="too_many_active_skills")
    seen: set[int] = set()
    validated: list[int] = []
    for raw_id in skill_list:
        row = skill_row(raw_id)
        if row["activity_id"] != ACTIVITY_ID:
            fail(f"skill {raw_id} belongs to activity {row['activity_id']}", code="wrong_activity")
        if raw_id in seen:
            fail(f"duplicate active skill {raw_id}", code="duplicate_active_skill")
        if row["skill_type"] != SKILL_TYPE_ACTIVE:
            fail(
                f"skill {raw_id} has skill_type={row['skill_type']}; only active skill_type=1 can be equipped",
                code="skill_not_active",
            )
        seen.add(raw_id)
        validated.append(raw_id)
    return validated


def validate_equip_skills(unlocked_set: set[int] | frozenset[int], skill_list) -> list[int]:
    validated = validate_equip_structure(skill_list)
    for raw_id in validated:
        if raw_id not in unlocked_set:
            fail(f"skill {raw_id} is not unlocked", code="skill_not_unlocked")
    return validated


def eval_task_progress(
    task_row: MappingProxyType | dict,
    *,
    cleared_set: set[int] | frozenset[int],
    challenge_score: int,
    story_harm: int,
    challenge_points: int,
) -> int:
    condition = task_row["condition"]
    params = task_row["additional_parameter"]
    need = task_row["need"]
    if condition == CONDITION_CLEAR_STAGE:
        return 1 if params[0] in cleared_set else 0
    if condition == CONDITION_STORY_HARM:
        return min(story_harm, need)
    if condition == CONDITION_CHALLENGE_BEST:
        threshold = params[1]
        return 1 if challenge_score >= threshold else 0
    if condition == CONDITION_CHALLENGE_POINTS:
        return min(challenge_points, need)
    fail(f"unsupported pinball condition: {condition!r}", code="unsupported_task_condition")


__all__ = [
    "ACTIVITY_ID",
    "ACTIVE_SLOTS",
    "BASE_LEVEL",
    "MAX_LEVEL",
    "BARRIER_TYPE_NORMAL",
    "BARRIER_TYPE_BOSS",
    "BARRIER_TYPE_CHALLENGE",
    "SKILL_TYPE_ACTIVE",
    "SKILL_TYPE_PASSIVE",
    "UNLOCKABLE_SKILL_TYPES",
    "CONDITION_CLEAR_STAGE",
    "CONDITION_STORY_HARM",
    "CONDITION_CHALLENGE_BEST",
    "CONDITION_CHALLENGE_POINTS",
    "TASK_CONDITIONS",
    "UINT32_MAX",
    "UINT64_MAX",
    "SCHEMA_SHA256",
    "PINBALL_CONTRACT_SHA256",
    "UPSTREAM_SERVICE_SHA256",
    "UPSTREAM_VERIFY_SHA256",
    "ASSIGNMENT_CFG_SHA256",
    "ASSIGNMENT_CFG2_SHA256",
    "IDENTITY_NOTE_SHA256",
    "LUA_SOURCE_SHA256",
    "STAGES",
    "NORMAL_STAGES",
    "BOSS_STAGES",
    "CHALLENGE_STAGES",
    "STAGE_IMPLIED_SKILLS",
    "SKILLS",
    "ACTIVE_SKILL_IDS",
    "PASSIVE_SKILL_IDS",
    "UNLOCKABLE_SKILL_IDS",
    "BATTLES",
    "BATTLE_TO_STAGE",
    "TASKS",
    "RULES_DOCUMENT",
    "RULES_SHA256",
    "POLICY",
    "PinballError",
    "fail",
    "canonical_json",
    "sha256_json",
    "uint32",
    "uint64",
    "positive_int",
    "require_bool",
    "add_uint64",
    "is_save_id",
    "require_save_id",
    "require_keys",
    "stage_row",
    "skill_row",
    "validate_stage_playable",
    "validate_equip_structure",
    "validate_equip_skills",
    "eval_task_progress",
]
