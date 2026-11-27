"""Pure offline current-state engine for Hella Pinball (activity 3840801)."""
from __future__ import annotations

from copy import deepcopy
import re
from uuid import uuid4

from v5_server.business.h09_pinball_rules import (
    ACTIVITY_ID,
    BARRIER_TYPE_BOSS,
    BARRIER_TYPE_CHALLENGE,
    BARRIER_TYPE_NORMAL,
    BASE_LEVEL,
    BATTLES,
    BATTLE_TO_STAGE,
    CONDITION_CHALLENGE_BEST,
    CONDITION_CHALLENGE_POINTS,
    CONDITION_CLEAR_STAGE,
    CONDITION_STORY_HARM,
    MAX_LEVEL,
    NORMAL_STAGES,
    POLICY,
    PinballError,
    RULES_SHA256,
    SCHEMA_SHA256,
    STAGES,
    TASKS,
    UINT32_MAX,
    UINT64_MAX,
    UNLOCKABLE_SKILL_IDS,
    add_uint64,
    eval_task_progress,
    fail,
    positive_int,
    require_bool,
    require_keys,
    require_save_id,
    sha256_json,
    stage_row,
    uint32,
    uint64,
    validate_equip_skills,
    validate_equip_structure,
    validate_stage_playable,
)


STATE_VERSION = 1

ACTION_FINISH = "finish"
ACTION_BOSS_FINISH = "boss_finish"
ACTION_EQUIP = "equip"
ACTIONS = (ACTION_FINISH, ACTION_BOSS_FINISH, ACTION_EQUIP)

STATE_KEYS = (
    "version",
    "save_id",
    "activity_id",
    "revision",
    "performance_sequence",
    "last_time",
    "hai_la_level",
    "cleared_stage_list",
    "unlock_skill_list",
    "select_active_skills",
    "challenge_score",
    "story_harm",
    "challenge_points",
    "statistics_known",
    "legacy_lower_bounds",
)

INTENT_KEYS = (
    "policy",
    "ruleset_sha256",
    "schema_sha256",
    "save_id",
    "state_sha256",
    "revision",
    "performance_sequence",
    "timestamp",
    "action",
    "body",
)

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_NORMAL_STAGE_SET = frozenset(NORMAL_STAGES)
_UNLOCKABLE_SKILL_SET = frozenset(UNLOCKABLE_SKILL_IDS)


def _new_save_id(save_id: str | None) -> str:
    if save_id is None:
        return str(uuid4())
    return require_save_id(save_id, "save_id")


def _strict_int_list(values, label: str, *, allow_duplicates: bool = False) -> list[int]:
    if type(values) is not list:
        fail(f"{label} must be list, got {type(values).__name__}", code="invalid_list")
    seen: set[int] = set()
    out: list[int] = []
    for item in values:
        num = uint32(item, f"{label}[]")
        if not allow_duplicates and num in seen:
            fail(f"{label} contains duplicate id {num}", code="duplicate_id")
        seen.add(num)
        out.append(num)
    return out


def _expected_level_and_skills(cleared_set: set[int] | frozenset[int]) -> tuple[int, list[int]]:
    level = BASE_LEVEL
    unlocked: set[int] = set()
    for stage_id in cleared_set:
        row = STAGES[stage_id]
        if row["lv_up"] > level:
            level = row["lv_up"]
        if row["skill_unlock"] > 0:
            unlocked.add(row["skill_unlock"])
    return level, sorted(unlocked)


def _validate_stage_chain(stage_list: list[int], *, label: str) -> list[int]:
    stage_set = set(stage_list)
    for stage_id in stage_list:
        if stage_id not in _NORMAL_STAGE_SET:
            fail(f"{label} contains non-normal or unknown stage {stage_id}", code="invalid_stage")
        pre_stage = STAGES[stage_id]["pre_stage"]
        if pre_stage != 0 and pre_stage not in stage_set:
            fail(
                f"{label} breaks pre_stage chain: {stage_id} requires {pre_stage}",
                code="broken_pre_stage_chain",
            )
    return sorted(stage_set)


def lower_bounds_from_task_progress(legacy_task_progress) -> dict[str, int]:
    """Compute bounded legacy lower bounds using max(progress) per condition.

    Never sums tier thresholds and never fabricates counts from cleared stages
    or challenge best score.
    """
    bounds = {"story_harm": 0, "challenge_points": 0}
    if legacy_task_progress is None:
        return bounds

    rows: list[tuple[int, int]] = []
    if type(legacy_task_progress) is dict:
        for key, raw in legacy_task_progress.items():
            if type(key) is not int:
                fail(f"legacy_task_progress key must be int, got {key!r}", code="legacy_task_invalid")
            if type(raw) is int:
                rows.append((key, uint64(raw, f"legacy_task_progress[{key}]")))
            elif type(raw) is dict:
                require_keys(
                    raw,
                    ("progress",),
                    optional=("id", "complete_flag", "expired_timestamp"),
                    label=f"legacy_task_progress[{key}]",
                )
                if "id" in raw and raw["id"] != key:
                    fail(
                        f"legacy_task_progress[{key}].id mismatch: {raw['id']!r}",
                        code="legacy_task_invalid",
                    )
                rows.append((key, uint64(raw["progress"], f"legacy_task_progress[{key}].progress")))
            else:
                fail(
                    f"legacy_task_progress[{key}] must be int or task row dict",
                    code="legacy_task_invalid",
                )
    elif type(legacy_task_progress) in (list, tuple):
        for index, raw in enumerate(legacy_task_progress):
            require_keys(
                raw,
                ("id", "progress"),
                optional=("complete_flag", "expired_timestamp"),
                label=f"legacy_task_progress[{index}]",
            )
            task_id = raw["id"]
            if type(task_id) is not int:
                fail(
                    f"legacy_task_progress[{index}].id must be int, got {task_id!r}",
                    code="legacy_task_invalid",
                )
            rows.append((task_id, uint64(raw["progress"], f"legacy_task_progress[{index}].progress")))
    else:
        fail("legacy_task_progress must be dict, list, tuple, or None", code="legacy_task_invalid")

    for task_id, progress in rows:
        task = TASKS.get(task_id)
        if task is None:
            continue
        condition = task["condition"]
        if condition == CONDITION_STORY_HARM:
            if progress > bounds["story_harm"]:
                bounds["story_harm"] = progress
        elif condition == CONDITION_CHALLENGE_POINTS:
            if progress > bounds["challenge_points"]:
                bounds["challenge_points"] = progress
    return bounds


def fresh_state(save_id: str | None = None, now: int = 1, *, fresh: bool = False) -> dict:
    """Create a fresh zero-baseline Hella Pinball state.

    Requires explicit ``fresh=True`` so callers cannot accidentally reset
    legacy state with an implicit default call.
    """
    if fresh is not True:
        fail("fresh_state requires explicit fresh=True", code="fresh_required")
    sid = _new_save_id(save_id)
    ts = uint64(positive_int(now, "now"), "now")
    state = {
        "version": STATE_VERSION,
        "save_id": sid,
        "activity_id": ACTIVITY_ID,
        "revision": 0,
        "performance_sequence": 0,
        "last_time": ts,
        "hai_la_level": BASE_LEVEL,
        "cleared_stage_list": [],
        "unlock_skill_list": [],
        "select_active_skills": [],
        "challenge_score": 0,
        "story_harm": 0,
        "challenge_points": 0,
        "statistics_known": True,
        "legacy_lower_bounds": {"story_harm": 0, "challenge_points": 0},
    }
    return validate_state(state)


def adopt_state(
    save_id: str | None,
    provider_89401: dict,
    now: int = 1,
    *,
    trusted_baseline: dict | None = None,
    legacy_task_progress=None,
) -> dict:
    """Adopt a captured sc_89401 snapshot with strict verification and honest stat bounds.

    Real progress in ``provider_89401`` is strictly validated and preserved.
    Cumulative stats (``story_harm``, ``challenge_points``) are NEVER inferred
    from ``challenge_score`` or ``stage_list``: callers either supply an
    explicit ``trusted_baseline`` (setting ``statistics_known=True``) or omit it
    (setting ``statistics_known=False`` and optionally seeding finite lower
    bounds from ``legacy_task_progress`` using max per condition).
    """
    sid = _new_save_id(save_id)
    ts = uint64(positive_int(now, "now"), "now")
    require_keys(
        provider_89401,
        ("hai_la_level", "stage_list", "skills", "select_active_skills", "challenge_score"),
        label="provider_89401",
    )

    hai_la_level = uint32(provider_89401["hai_la_level"], "provider_89401.hai_la_level")
    raw_stages = _strict_int_list(provider_89401["stage_list"], "provider_89401.stage_list")
    raw_skills = _strict_int_list(provider_89401["skills"], "provider_89401.skills")
    raw_active = _strict_int_list(
        provider_89401["select_active_skills"], "provider_89401.select_active_skills"
    )
    challenge_score = uint32(provider_89401["challenge_score"], "provider_89401.challenge_score")

    cleared = _validate_stage_chain(raw_stages, label="provider_89401.stage_list")
    cleared_set = frozenset(cleared)
    expected_level, expected_skills = _expected_level_and_skills(cleared_set)

    for skill_id in raw_skills:
        if skill_id not in _UNLOCKABLE_SKILL_SET:
            fail(f"provider_89401.skills contains invalid/non-unlockable skill {skill_id}", code="invalid_skill")
    if sorted(raw_skills) != expected_skills:
        fail(
            "provider_89401.skills does not match stage unlocks implied by stage_list",
            code="skills_stage_mismatch",
        )
    if hai_la_level != expected_level:
        fail(
            f"provider_89401.hai_la_level={hai_la_level} does not match expected {expected_level}",
            code="level_stage_mismatch",
        )

    unlocked_set = frozenset(expected_skills)
    active = validate_equip_skills(unlocked_set, raw_active)

    if challenge_score > 0 and not all(sid_n in cleared_set for sid_n in NORMAL_STAGES):
        fail(
            "provider_89401.challenge_score cannot be positive before all normal stages are cleared",
            code="challenge_before_normal_clear",
        )

    lower_bounds = lower_bounds_from_task_progress(legacy_task_progress)
    if trusted_baseline is not None:
        require_keys(
            trusted_baseline,
            ("story_harm", "challenge_points"),
            label="trusted_baseline",
        )
        story_harm = uint64(trusted_baseline["story_harm"], "trusted_baseline.story_harm")
        challenge_points = uint64(
            trusted_baseline["challenge_points"], "trusted_baseline.challenge_points"
        )
        if story_harm < lower_bounds["story_harm"] or challenge_points < lower_bounds["challenge_points"]:
            fail("trusted_baseline cannot be smaller than legacy_task_progress lower bounds", code="baseline_below_lower_bound")
        statistics_known = True
    else:
        story_harm = lower_bounds["story_harm"]
        challenge_points = lower_bounds["challenge_points"]
        statistics_known = False

    state = {
        "version": STATE_VERSION,
        "save_id": sid,
        "activity_id": ACTIVITY_ID,
        "revision": 0,
        "performance_sequence": 0,
        "last_time": ts,
        "hai_la_level": hai_la_level,
        "cleared_stage_list": cleared,
        "unlock_skill_list": expected_skills,
        "select_active_skills": active,
        "challenge_score": challenge_score,
        "story_harm": story_harm,
        "challenge_points": challenge_points,
        "statistics_known": statistics_known,
        "legacy_lower_bounds": lower_bounds,
    }
    return validate_state(state)


def validate_state(state: dict) -> dict:
    """Validate finite pure pinball state invariants without mutating input."""
    require_keys(state, STATE_KEYS, label="state")
    if type(state["version"]) is not int or state["version"] != STATE_VERSION:
        fail(f"unsupported state version: {state['version']!r}", code="invalid_version")
    require_save_id(state["save_id"], "state.save_id")
    if type(state["activity_id"]) is not int or state["activity_id"] != ACTIVITY_ID:
        fail(f"invalid state activity_id: {state['activity_id']!r}", code="wrong_activity")

    revision = uint64(state["revision"], "state.revision")
    perf_seq = uint64(state["performance_sequence"], "state.performance_sequence")
    if perf_seq > revision:
        fail("state.performance_sequence cannot exceed state.revision", code="sequence_exceeds_revision")
    uint64(positive_int(state["last_time"], "state.last_time"), "state.last_time")

    level = uint32(state["hai_la_level"], "state.hai_la_level")
    if level < BASE_LEVEL or level > MAX_LEVEL:
        fail(f"state.hai_la_level out of range {BASE_LEVEL}..{MAX_LEVEL}: {level}", code="invalid_level")

    cleared = _strict_int_list(state["cleared_stage_list"], "state.cleared_stage_list")
    canonical_cleared = _validate_stage_chain(cleared, label="state.cleared_stage_list")
    if cleared != canonical_cleared:
        fail("state.cleared_stage_list must be strictly sorted", code="unsorted_stages")

    unlocked = _strict_int_list(state["unlock_skill_list"], "state.unlock_skill_list")
    for skill_id in unlocked:
        if skill_id not in _UNLOCKABLE_SKILL_SET:
            fail(f"state.unlock_skill_list contains invalid skill {skill_id}", code="invalid_skill")
    if unlocked != sorted(unlocked):
        fail("state.unlock_skill_list must be strictly sorted", code="unsorted_skills")

    expected_level, expected_skills = _expected_level_and_skills(frozenset(canonical_cleared))
    if unlocked != expected_skills or level != expected_level:
        fail("state level/skills inconsistent with cleared_stage_list", code="state_inconsistent")

    active = validate_equip_skills(frozenset(unlocked), list(state["select_active_skills"]))
    challenge_score = uint32(state["challenge_score"], "state.challenge_score")
    if challenge_score > 0 and not all(sid in canonical_cleared for sid in NORMAL_STAGES):
        fail("state.challenge_score > 0 without all normal stages cleared", code="state_inconsistent")

    story_harm = uint64(state["story_harm"], "state.story_harm")
    challenge_points = uint64(state["challenge_points"], "state.challenge_points")
    require_bool(state["statistics_known"], "state.statistics_known")

    bounds = require_keys(
        state["legacy_lower_bounds"],
        ("story_harm", "challenge_points"),
        label="state.legacy_lower_bounds",
    )
    lb_harm = uint64(bounds["story_harm"], "state.legacy_lower_bounds.story_harm")
    lb_points = uint64(bounds["challenge_points"], "state.legacy_lower_bounds.challenge_points")
    if lb_harm > story_harm or lb_points > challenge_points:
        fail("state legacy_lower_bounds exceed cumulative counters", code="lower_bound_inconsistent")

    return {
        "version": STATE_VERSION,
        "save_id": state["save_id"],
        "activity_id": ACTIVITY_ID,
        "revision": revision,
        "performance_sequence": perf_seq,
        "last_time": state["last_time"],
        "hai_la_level": level,
        "cleared_stage_list": list(canonical_cleared),
        "unlock_skill_list": list(expected_skills),
        "select_active_skills": active,
        "challenge_score": challenge_score,
        "story_harm": story_harm,
        "challenge_points": challenge_points,
        "statistics_known": state["statistics_known"],
        "legacy_lower_bounds": {"story_harm": lb_harm, "challenge_points": lb_points},
    }


def state_sha256(state: dict) -> str:
    canonical_state = validate_state(state)
    return sha256_json(canonical_state)


def render(state: dict) -> dict:
    """Render wire-ready p89_pb.sc_89401 payload from validated pure state."""
    checked = validate_state(state)
    return {
        "hai_la_level": checked["hai_la_level"],
        "stage_list": list(checked["cleared_stage_list"]),
        "skills": list(checked["unlock_skill_list"]),
        "select_active_skills": list(checked["select_active_skills"]),
        "challenge_score": checked["challenge_score"],
    }


def battle_entry_stage(state: dict, dest: int, activity_id: int = ACTIVITY_ID) -> tuple[int, dict]:
    """Validate battle entry (dest=5300105, type=603) against pure pinball state."""
    checked = validate_state(state)
    if type(activity_id) is not int or activity_id != ACTIVITY_ID:
        fail(f"invalid activity_id for pinball battle entry: {activity_id!r}", code="wrong_activity")
    if type(dest) is not int or dest not in BATTLE_TO_STAGE:
        fail(f"unknown pinball battle dest: {dest!r}", code="unknown_battle_dest")
    stage_id = BATTLE_TO_STAGE[dest]
    validate_stage_playable(frozenset(checked["cleared_stage_list"]), stage_id, from_battle=True)
    return stage_id, dict(BATTLES[dest])


def _validate_action_body(action: str, body: dict) -> dict:
    if type(action) is not str or action not in ACTIONS:
        fail(f"unsupported pinball action: {action!r}", code="unsupported_action")

    if action == ACTION_FINISH:
        require_keys(body, ("stage_id", "score", "harm"), label="finish.body")
        stage_id = uint32(body["stage_id"], "finish.body.stage_id")
        row = stage_row(stage_id)
        if row["barrier_type"] == BARRIER_TYPE_BOSS:
            fail(f"boss stage {stage_id} cannot settle via cs_89402 finish", code="boss_requires_battle")
        score = uint32(body["score"], "finish.body.score")
        harm = uint32(body["harm"], "finish.body.harm")
        return {"stage_id": stage_id, "score": score, "harm": harm}

    if action == ACTION_BOSS_FINISH:
        require_keys(
            body,
            ("stage_id", "barrier_id", "from_battle"),
            optional=("score", "harm", "win"),
            label="boss_finish.body",
        )
        stage_id = uint32(body["stage_id"], "boss_finish.body.stage_id")
        barrier_id = uint32(body["barrier_id"], "boss_finish.body.barrier_id")
        from_battle = require_bool(body["from_battle"], "boss_finish.body.from_battle")
        if not from_battle:
            fail("boss_finish requires from_battle=True", code="boss_requires_battle")
        row = stage_row(stage_id)
        if row["barrier_type"] != BARRIER_TYPE_BOSS or barrier_id != row["barrier_id"] or barrier_id not in BATTLES:
            fail(
                f"invalid boss stage/barrier pair ({stage_id}, {barrier_id})",
                code="invalid_boss_battle",
            )
        win = require_bool(body.get("win", True), "boss_finish.body.win")
        if not win:
            fail("boss_finish requires winning battle outcome", code="boss_battle_not_won")
        score = uint32(body.get("score", 0), "boss_finish.body.score")
        harm = uint32(body.get("harm", 0), "boss_finish.body.harm")
        out = {
            "stage_id": stage_id,
            "barrier_id": barrier_id,
            "from_battle": True,
            "score": score,
            "harm": harm,
            "win": True,
        }
        return out

    require_keys(body, ("activity_id", "skill_list"), label="equip.body")
    activity_id = uint32(body["activity_id"], "equip.body.activity_id")
    if activity_id != ACTIVITY_ID:
        fail(f"equip activity_id must be {ACTIVITY_ID}, got {activity_id}", code="wrong_activity")
    skill_list = validate_equip_structure(body["skill_list"])
    return {"activity_id": activity_id, "skill_list": skill_list}


def _check_transition(checked_state: dict, action: str, clean_body: dict, now: int) -> None:
    if now < checked_state["last_time"]:
        fail(
            f"timestamp {now} regresses before state.last_time {checked_state['last_time']}",
            code="timestamp_regression",
        )
    cleared_set = frozenset(checked_state["cleared_stage_list"])
    unlocked_set = frozenset(checked_state["unlock_skill_list"])

    if action == ACTION_FINISH:
        stage_id = clean_body["stage_id"]
        row = validate_stage_playable(cleared_set, stage_id, from_battle=False)
        if row["barrier_type"] == BARRIER_TYPE_NORMAL:
            add_uint64(checked_state["story_harm"], clean_body["harm"], "story_harm")
        elif row["barrier_type"] == BARRIER_TYPE_CHALLENGE:
            add_uint64(checked_state["challenge_points"], clean_body["score"], "challenge_points")
        return

    if action == ACTION_BOSS_FINISH:
        validate_stage_playable(cleared_set, clean_body["stage_id"], from_battle=True)
        return

    validate_equip_skills(unlocked_set, clean_body["skill_list"])


def prepare_intent(state: dict, action: str, body: dict, now: int) -> dict:
    """Bind a validated request to current state identity (save_id, state_sha256, revision, perf_seq)."""
    checked = validate_state(state)
    ts = uint64(positive_int(now, "now"), "now")
    clean_body = _validate_action_body(action, body)
    _check_transition(checked, action, clean_body, ts)

    next_perf_seq = (
        checked["performance_sequence"] + 1
        if action in (ACTION_FINISH, ACTION_BOSS_FINISH)
        else checked["performance_sequence"]
    )
    intent = {
        "policy": POLICY["version"],
        "ruleset_sha256": RULES_SHA256,
        "schema_sha256": SCHEMA_SHA256,
        "save_id": checked["save_id"],
        "state_sha256": sha256_json(checked),
        "revision": checked["revision"],
        "performance_sequence": next_perf_seq,
        "timestamp": ts,
        "action": action,
        "body": clean_body,
    }
    return validate_intent(intent)


def validate_intent(intent: dict) -> dict:
    """Validate structure, version pins, types, and body schema of a prepared intent."""
    require_keys(intent, INTENT_KEYS, label="intent")
    if type(intent["policy"]) is not int or intent["policy"] != POLICY["version"]:
        fail(f"unsupported intent policy: {intent['policy']!r}", code="invalid_policy")
    if intent["ruleset_sha256"] != RULES_SHA256:
        fail("intent ruleset_sha256 mismatch", code="ruleset_mismatch")
    if intent["schema_sha256"] != SCHEMA_SHA256:
        fail("intent schema_sha256 mismatch", code="schema_mismatch")

    save_id = require_save_id(intent["save_id"], "intent.save_id")
    state_hash = intent["state_sha256"]
    if type(state_hash) is not str or not _HEX64_RE.match(state_hash):
        fail(f"intent.state_sha256 invalid: {state_hash!r}", code="invalid_state_sha256")

    revision = uint64(intent["revision"], "intent.revision")
    perf_seq = uint64(intent["performance_sequence"], "intent.performance_sequence")
    ts = uint64(positive_int(intent["timestamp"], "intent.timestamp"), "intent.timestamp")
    clean_body = _validate_action_body(intent["action"], intent["body"])

    if intent["action"] == ACTION_EQUIP and perf_seq > revision:
        fail("equip intent performance_sequence exceeds revision", code="sequence_exceeds_revision")
    if intent["action"] in (ACTION_FINISH, ACTION_BOSS_FINISH) and perf_seq == 0:
        fail("play intent performance_sequence must be >= 1", code="invalid_performance_sequence")

    return {
        "policy": POLICY["version"],
        "ruleset_sha256": RULES_SHA256,
        "schema_sha256": SCHEMA_SHA256,
        "save_id": save_id,
        "state_sha256": state_hash,
        "revision": revision,
        "performance_sequence": perf_seq,
        "timestamp": ts,
        "action": intent["action"],
        "body": clean_body,
    }


def task_observations(state: dict) -> dict:
    """Return typed pure pinball observations covering conditions 392001..392004."""
    checked = validate_state(state)
    return {
        "cleared_stages": list(checked["cleared_stage_list"]),
        "story_harm": checked["story_harm"],
        "challenge_points": checked["challenge_points"],
        "challenge_score": checked["challenge_score"],
        "statistics_known": checked["statistics_known"],
        "legacy_lower_bounds": dict(checked["legacy_lower_bounds"]),
        "conditions": {
            CONDITION_CLEAR_STAGE: {sid: 1 for sid in checked["cleared_stage_list"]},
            CONDITION_STORY_HARM: {1: checked["story_harm"]},
            CONDITION_CHALLENGE_BEST: {3: checked["challenge_score"]},
            CONDITION_CHALLENGE_POINTS: {3: checked["challenge_points"]},
        },
    }


def _normalize_existing_tasks(existing_tasks) -> dict[int, dict]:
    if existing_tasks is None:
        return {}
    if type(existing_tasks) is not dict:
        fail("existing_tasks must be dict[int, dict] or None", code="invalid_existing_tasks")
    normalized: dict[int, dict] = {}
    for key, raw in existing_tasks.items():
        if type(key) is not int or key < 1:
            fail(f"existing_tasks key must be positive int, got {key!r}", code="invalid_existing_tasks")
        require_keys(
            raw,
            ("progress",),
            optional=("id", "complete_flag", "expired_timestamp"),
            label=f"existing_tasks[{key}]",
        )
        if "id" in raw and (type(raw["id"]) is not int or raw["id"] != key):
            fail(f"existing_tasks[{key}].id mismatch", code="invalid_existing_tasks")
        normalized[key] = {
            "id": key,
            "progress": uint32(raw["progress"], f"existing_tasks[{key}].progress"),
            "complete_flag": uint32(raw.get("complete_flag", 0), f"existing_tasks[{key}].complete_flag"),
            "expired_timestamp": uint32(
                raw.get("expired_timestamp", 0), f"existing_tasks[{key}].expired_timestamp"
            ),
        }
    return normalized


def project_tasks(
    state: dict,
    existing_tasks: dict[int, dict] | None = None,
    *,
    now: int | None = None,
) -> tuple[dict[int, dict], list[dict]]:
    """Project all 39 static pinball tasks into non-regressing Assignment rows."""
    checked = validate_state(state)
    check_time = checked["last_time"] if now is None else uint64(positive_int(now, "now"), "now")
    existing = _normalize_existing_tasks(existing_tasks)
    cleared_set = frozenset(checked["cleared_stage_list"])

    projected: dict[int, dict] = {}
    changed_rows: list[dict] = []
    for task_id, row in sorted(TASKS.items()):
        prev = existing.get(
            task_id,
            {"id": task_id, "progress": 0, "complete_flag": 0, "expired_timestamp": 0},
        )
        current_row = dict(prev)
        expired = prev["expired_timestamp"] != 0 and check_time > prev["expired_timestamp"]
        if prev["complete_flag"] == 0 and not expired:
            observed = eval_task_progress(
                row,
                cleared_set=cleared_set,
                challenge_score=checked["challenge_score"],
                story_harm=checked["story_harm"],
                challenge_points=checked["challenge_points"],
            )
            if observed > prev["progress"]:
                current_row["progress"] = observed
                changed_rows.append(dict(current_row))
        projected[task_id] = current_row
    return projected, changed_rows


def task_notification(changed_rows: list[dict]) -> dict | None:
    if not changed_rows:
        return None
    return {"progress_list": [dict(row) for row in changed_rows]}


def apply_intent(
    state: dict,
    intent: dict,
    *,
    existing_tasks: dict[int, dict] | None = None,
) -> tuple[dict, dict]:
    """Deterministically apply a bound intent to current state, returning (after, effects)."""
    before = validate_state(state)
    checked_intent = validate_intent(intent)
    before_sha = sha256_json(before)

    if checked_intent["save_id"] != before["save_id"]:
        fail("intent.save_id mismatch", code="save_id_mismatch")
    if checked_intent["revision"] != before["revision"]:
        fail(
            f"stale intent revision {checked_intent['revision']} != state revision {before['revision']}",
            code="stale_intent",
        )
    if checked_intent["state_sha256"] != before_sha:
        fail("stale or mismatched intent state_sha256", code="stale_intent")

    action = checked_intent["action"]
    expected_perf_seq = (
        before["performance_sequence"] + 1
        if action in (ACTION_FINISH, ACTION_BOSS_FINISH)
        else before["performance_sequence"]
    )
    if checked_intent["performance_sequence"] != expected_perf_seq:
        fail(
            f"intent.performance_sequence {checked_intent['performance_sequence']} != expected {expected_perf_seq}",
            code="sequence_mismatch",
        )

    body = checked_intent["body"]
    ts = checked_intent["timestamp"]
    _check_transition(before, action, body, ts)

    after = deepcopy(before)
    after["revision"] = before["revision"] + 1
    after["performance_sequence"] = expected_perf_seq
    after["last_time"] = ts

    newly_cleared: int | None = None
    newly_unlocked: int | None = None
    delta_harm = 0
    delta_challenge_points = 0
    challenge_score_improved = False
    ack_packet: dict | None = None

    if action == ACTION_FINISH:
        stage_id = body["stage_id"]
        row = STAGES[stage_id]
        barrier_type = row["barrier_type"]
        if barrier_type == BARRIER_TYPE_NORMAL:
            delta_harm = body["harm"]
            after["story_harm"] = add_uint64(before["story_harm"], delta_harm, "story_harm")
            if stage_id not in before["cleared_stage_list"]:
                newly_cleared = stage_id
                after["cleared_stage_list"] = sorted([*before["cleared_stage_list"], stage_id])
            if row["lv_up"] > after["hai_la_level"]:
                after["hai_la_level"] = row["lv_up"]
            unlock_id = row["skill_unlock"]
            if unlock_id > 0 and unlock_id not in after["unlock_skill_list"]:
                newly_unlocked = unlock_id
                after["unlock_skill_list"] = sorted([*after["unlock_skill_list"], unlock_id])
        elif barrier_type == BARRIER_TYPE_CHALLENGE:
            delta_challenge_points = body["score"]
            after["challenge_points"] = add_uint64(
                before["challenge_points"], delta_challenge_points, "challenge_points"
            )
            if body["score"] > after["challenge_score"]:
                after["challenge_score"] = body["score"]
                challenge_score_improved = True
        ack_packet = {"cmd": 89403, "schema": "p89_pb.sc_89403", "body": {"result": 0}}
    elif action == ACTION_BOSS_FINISH:
        stage_id = body["stage_id"]
        row = STAGES[stage_id]
        if stage_id not in before["cleared_stage_list"]:
            newly_cleared = stage_id
            after["cleared_stage_list"] = sorted([*before["cleared_stage_list"], stage_id])
        if row["lv_up"] > after["hai_la_level"]:
            after["hai_la_level"] = row["lv_up"]
        unlock_id = row["skill_unlock"]
        if unlock_id > 0 and unlock_id not in after["unlock_skill_list"]:
            newly_unlocked = unlock_id
            after["unlock_skill_list"] = sorted([*after["unlock_skill_list"], unlock_id])
    else:
        after["select_active_skills"] = list(body["skill_list"])
        ack_packet = {"cmd": 89405, "schema": "p89_pb.sc_89405", "body": {"result": 0}}

    validated_after = validate_state(after)
    after_sha = sha256_json(validated_after)
    before_89401 = render(before)
    after_89401 = render(validated_after)
    provider_changed = before_89401 != after_89401

    projected_all, changed_task_rows = project_tasks(
        validated_after, existing_tasks=existing_tasks, now=ts
    )
    notif_28007 = task_notification(changed_task_rows)

    notifications: list[dict] = []
    if provider_changed:
        notifications.append({"cmd": 89401, "schema": "p89_pb.sc_89401", "body": after_89401})
    if notif_28007 is not None:
        notifications.append({"cmd": 28007, "schema": "p28_pb.sc_28007", "body": notif_28007})

    effects = {
        "action": action,
        "revision": validated_after["revision"],
        "performance_sequence": validated_after["performance_sequence"],
        "before_sha256": before_sha,
        "after_sha256": after_sha,
        "provider_changed": provider_changed,
        "provider_89401": after_89401,
        "ack": ack_packet,
        "notifications": notifications,
        "stage_cleared": newly_cleared,
        "unlocked_skill": newly_unlocked,
        "delta_story_harm": delta_harm,
        "delta_challenge_points": delta_challenge_points,
        "challenge_score_improved": challenge_score_improved,
        "task_observations": task_observations(validated_after),
        "projected_tasks": projected_all,
        "task_progress_rows": changed_task_rows,
        "task_notification_28007": notif_28007,
    }
    return validated_after, effects


__all__ = [
    "STATE_VERSION",
    "ACTION_FINISH",
    "ACTION_BOSS_FINISH",
    "ACTION_EQUIP",
    "ACTIONS",
    "STATE_KEYS",
    "INTENT_KEYS",
    "PinballError",
    "lower_bounds_from_task_progress",
    "fresh_state",
    "adopt_state",
    "validate_state",
    "state_sha256",
    "render",
    "battle_entry_stage",
    "prepare_intent",
    "validate_intent",
    "task_observations",
    "project_tasks",
    "task_notification",
    "apply_intent",
]
