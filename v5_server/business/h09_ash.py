"""Pure current-state reducer for the Ash shooting activity (3639701 / battle type 89)."""

from __future__ import annotations

import copy
import hashlib
import json
from typing import Any
from uuid import UUID

from v5_server.business import h09_ash_data

UINT32_MAX = 0xFFFFFFFF
UINT64_MAX = 0xFFFFFFFFFFFFFFFF
BID_MAX_EXCLUSIVE = 1 << 52

STAGE_TYPE_NORMAL = 1
STAGE_TYPE_FLOWER = 2

FILM_ITEM_ID = 79
FILM_ITEM_TYPE = 1
FILM_WALLET_PROVIDER = 15009
BATTLE_TYPE = 89

ACTIVITY_ID = int(h09_ash_data.CONTRACT["activity_id"])
HERO_REF_ID = int(h09_ash_data.TRIAL_DATA["standard"]["614201"]["id"])
POINTS_PER_ENEMY = int(h09_ash_data.CONTRACT["scoring"]["points_per_enemy"])

STAGES_BY_KEY: dict[str, dict[str, int]] = {
    str(key): {str(k): int(v) for k, v in row.items()}
    for key, row in h09_ash_data.CONTRACT["stages"].items()
}
LOGICAL_STAGE_IDS: frozenset[int] = frozenset(int(key) for key in STAGES_BY_KEY)
NORMAL_STAGE_IDS: frozenset[int] = frozenset(
    int(key) for key, row in STAGES_BY_KEY.items() if row["type"] == STAGE_TYPE_NORMAL
)
FLOWER_STAGE_IDS: tuple[int, ...] = tuple(
    sorted(int(key) for key, row in STAGES_BY_KEY.items() if row["type"] == STAGE_TYPE_FLOWER)
)
if len(FLOWER_STAGE_IDS) != 1:
    raise RuntimeError("h09_ash_data must define exactly one flower stage")
FLOWER_STAGE_ID = FLOWER_STAGE_IDS[0]
REAL_TO_LOGICAL: dict[int, int] = dict(h09_ash_data.REAL_TO_LOGICAL)

SKILLS: dict[int, int] = {
    int(key): int(threshold)
    for key, threshold in h09_ash_data.CONTRACT["skills"].items()
}
NOTICES: dict[int, int] = {
    int(key): int(threshold)
    for key, threshold in h09_ash_data.CONTRACT["notices"].items()
}

ORIGINS: frozenset[str] = frozenset(("fresh", "captured", "missing_legacy"))
FIRST_REWARD_STATUSES: frozenset[str] = frozenset(
    ("none", "granted", "indexed", "inherited", "unknown")
)

STATE_KEYS: frozenset[str] = frozenset(
    (
        "version",
        "save_id",
        "revision",
        "last_time",
        "next_attempt",
        "pending",
        "stages",
        "notices",
        "origin",
        "recent_report",
    )
)
PENDING_KEYS: frozenset[str] = frozenset(
    (
        "attempt",
        "logical_stage_id",
        "real_stage_id",
        "activity_id",
        "opts",
        "bid",
        "hero_ids",
    )
)
REQUEST_KEYS: frozenset[str] = frozenset(
    ("real_stage_id", "activity_id", "opts", "bid", "hero_ids")
)
REPORT_KEYS: frozenset[str] = frozenset(
    ("outcome", "elapsed_ms", "enemy_dead_num")
)
RECENT_REPORT_KEYS: frozenset[str] = frozenset(
    (
        "attempt",
        "bid",
        "logical_stage_id",
        "real_stage_id",
        "outcome",
        "point",
        "best_point",
        "film_granted",
        "first_reward_status",
    )
)

RULES_DOCUMENT: dict[str, Any] = {
    "schema_version": 1,
    "module": "v5_server.business.h09_ash",
    "data_sha256": h09_ash_data.DATA_SHA256,
    "activity_id": ACTIVITY_ID,
    "battle_type": BATTLE_TYPE,
    "hero_ref_ids": [HERO_REF_ID],
    "item_79": {
        "item_id": FILM_ITEM_ID,
        "item_type": FILM_ITEM_TYPE,
        "wallet_provider": FILM_WALLET_PROVIDER,
        "consumed_on_skill_or_notice": False,
        "mirrored_grants_allowed": False,
        "stored_in_state": False,
    },
    "state_schema": {
        "version": 1,
        "origins": ["fresh", "captured", "missing_legacy"],
        "max_stage_records": len(STAGES_BY_KEY),
        "max_notices": len(NOTICES),
        "max_pending": 1,
        "max_recent_report": 1,
        "counters": {
            "revision": "uint64",
            "last_time": "uint32_monotonic",
            "next_attempt": "positive_uint64",
        },
        "identity_keys": sorted(PENDING_KEYS),
        "bid_bounds": {
            "min": 1,
            "max_exclusive": BID_MAX_EXCLUSIVE,
        },
    },
    "stages": {
        "total_logical_stages": len(STAGES_BY_KEY),
        "normal_stage_count": len(NORMAL_STAGE_IDS),
        "flower_stage_id": FLOWER_STAGE_ID,
        "normal_first_film_total": sum(
            row["film"]
            for row in STAGES_BY_KEY.values()
            if row["type"] == STAGE_TYPE_NORMAL
        ),
        "flower_unlock_requires_all_normal": True,
    },
    "opts_policy": {
        "protobuf_omission": [],
        "max_rows": 1,
        "allowed_key": 1,
        "max_skills_per_row": 1,
        "skill_thresholds": {str(k): SKILLS[k] for k in sorted(SKILLS)},
    },
    "first_reward_policy": {
        "eligible_origins": ["fresh", "captured"],
        "requires_not_in_stages": True,
        "requires_not_in_receipt_stages": True,
        "receipt_before_record_status": "indexed",
        "captured_existing_clear_status": "inherited",
        "repeat_clear_status": "none",
        "missing_legacy_behavior": "record_clear_without_mint_and_mark_unknown",
        "statuses": ["none", "granted", "indexed", "inherited", "unknown"],
    },
    "scoring_policy": {
        "normal_point_rendered_and_stored": 0,
        "normal_loss_or_quit": "clear_pending_update_recent_no_clear_no_film",
        "flower_outcomes_recorded": [1, 3],
        "flower_points_per_enemy": POINTS_PER_ENEMY,
        "flower_missing_enemy_dead_num": 0,
        "flower_point_cap": UINT32_MAX,
        "flower_state_aggregation": "max",
        "flower_notification_point": "current_actual",
    },
    "notifications_policy": {
        "sc_68183_on_normal_first_record_only": True,
        "sc_68183_on_every_flower_settle": True,
        "sc_68183_frame": [68183, "p68_pb.sc_68183", "pass_stage"],
        "root_owns_derived_frames": [54033, 17023],
    },
    "notices_policy": {
        "notice_thresholds": {str(k): NOTICES[k] for k in sorted(NOTICES)},
        "repeat_read_is_noop_and_readonly": True,
        "no_wallet_or_momotalk_backfill": True,
    },
    "cold_purity": {
        "initial_and_render_do_not_clear_pending_or_bump_counters": True,
        "no_io_sql_clock_rng_wallet_writes": True,
        "inputs_immutable": True,
    },
}

RULES_SHA256: str = hashlib.sha256(
    json.dumps(
        RULES_DOCUMENT,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
).hexdigest()


def _require_strict_int(value: Any, code: str) -> int:
    if type(value) is not int:
        raise ValueError(code)
    return value


def _require_uint32(value: Any, code: str) -> int:
    num = _require_strict_int(value, code)
    if num < 0 or num > UINT32_MAX:
        raise ValueError(code)
    return num


def _require_uint64(value: Any, code: str) -> int:
    num = _require_strict_int(value, code)
    if num < 0 or num > UINT64_MAX:
        raise ValueError(code)
    return num


def _require_pos_uint64(value: Any, code: str) -> int:
    num = _require_uint64(value, code)
    if num < 1:
        raise ValueError(code)
    return num


def _require_bid(value: Any, code: str = "ash-invalid-bid") -> int:
    num = _require_strict_int(value, code)
    if num < 1 or num >= BID_MAX_EXCLUSIVE:
        raise ValueError(code)
    return num


def _require_uuid4(value: Any, code: str = "ash-invalid-save-id") -> str:
    if type(value) is not str:
        raise ValueError(code)
    try:
        parsed = UUID(value)
    except ValueError as exc:
        raise ValueError(code) from exc
    if parsed.version != 4 or str(parsed) != value:
        raise ValueError(code)
    return value


def _require_exact_keys(
    mapping: Any, expected: frozenset[str], code: str
) -> dict[str, Any]:
    if type(mapping) is not dict:
        raise ValueError(code)
    for key in mapping:
        if type(key) is not str:
            raise ValueError(code)
    if frozenset(mapping.keys()) != expected:
        raise ValueError(code)
    return mapping


def _validate_hero_ids(hero_ids: Any) -> list[int]:
    if type(hero_ids) is not list or len(hero_ids) != 1:
        raise ValueError("ash-invalid-hero-ids")
    ref_id = _require_strict_int(hero_ids[0], "ash-invalid-hero-ids")
    if ref_id != HERO_REF_ID:
        raise ValueError("ash-invalid-hero-ids")
    return [HERO_REF_ID]


def _validate_opts(
    opts: Any, *, film: int | None = None
) -> list[dict[str, Any]]:
    if type(opts) is not list:
        raise ValueError("ash-invalid-opts")
    if len(opts) > 1:
        raise ValueError("ash-invalid-opts-count")
    if not opts:
        return []
    row = _require_exact_keys(opts[0], frozenset(("key", "value")), "ash-invalid-opts-row")
    key = _require_strict_int(row["key"], "ash-invalid-opts-key")
    if key != 1:
        raise ValueError("ash-invalid-opts-key")
    value = row["value"]
    if type(value) is not list or len(value) > 1:
        raise ValueError("ash-invalid-opts-value")
    if not value:
        return [{"key": 1, "value": []}]
    skill_id = _require_strict_int(value[0], "ash-invalid-skill-id")
    if skill_id not in SKILLS:
        raise ValueError("ash-unknown-skill-id")
    if film is not None and film < SKILLS[skill_id]:
        raise ValueError("ash-insufficient-film-for-skill")
    return [{"key": 1, "value": [skill_id]}]


def _validate_stage_pair(
    logical_stage_id: Any, real_stage_id: Any, code_prefix: str
) -> tuple[int, int, dict[str, int]]:
    logical_id = _require_strict_int(
        logical_stage_id, f"{code_prefix}-logical-stage-id"
    )
    real_id = _require_strict_int(
        real_stage_id, f"{code_prefix}-real-stage-id"
    )
    cfg = h09_ash_data.get_stage(logical_id)
    if cfg is None:
        raise ValueError(f"{code_prefix}-unknown-logical-stage")
    if REAL_TO_LOGICAL.get(real_id) != logical_id or int(cfg["stage_id"]) != real_id:
        raise ValueError(f"{code_prefix}-stage-mismatch")
    return logical_id, real_id, STAGES_BY_KEY[str(logical_id)]


def _validate_identity_dict(raw: Any, code_prefix: str) -> dict[str, Any]:
    data = _require_exact_keys(raw, PENDING_KEYS, f"{code_prefix}-shape")
    attempt = _require_pos_uint64(data["attempt"], f"{code_prefix}-attempt")
    logical_id, real_id, _ = _validate_stage_pair(
        data["logical_stage_id"], data["real_stage_id"], code_prefix
    )
    activity_id = _require_strict_int(
        data["activity_id"], f"{code_prefix}-activity-id"
    )
    if activity_id != ACTIVITY_ID:
        raise ValueError(f"{code_prefix}-activity-id")
    opts = _validate_opts(data["opts"], film=None)
    bid = _require_bid(data["bid"], f"{code_prefix}-bid")
    hero_ids = _validate_hero_ids(data["hero_ids"])
    return {
        "attempt": attempt,
        "logical_stage_id": logical_id,
        "real_stage_id": real_id,
        "activity_id": activity_id,
        "opts": opts,
        "bid": bid,
        "hero_ids": hero_ids,
    }


def _validate_stages_map(raw_stages: Any) -> dict[str, dict[str, int]]:
    if type(raw_stages) is not dict:
        raise ValueError("ash-invalid-stages")
    if len(raw_stages) > len(STAGES_BY_KEY):
        raise ValueError("ash-stages-overflow")
    normalized: dict[str, dict[str, int]] = {}
    for key, row in raw_stages.items():
        if type(key) is not str or key not in STAGES_BY_KEY:
            raise ValueError("ash-unknown-stage-record")
        record = _require_exact_keys(
            row, frozenset(("point",)), "ash-invalid-stage-record"
        )
        point = _require_uint32(record["point"], "ash-invalid-stage-point")
        cfg = STAGES_BY_KEY[key]
        if cfg["type"] == STAGE_TYPE_NORMAL and point != 0:
            raise ValueError("ash-normal-stage-point-must-be-zero")
        normalized[key] = {"point": point}
    return normalized


def _validate_state_notices(raw_notices: Any) -> list[int]:
    if type(raw_notices) is not list:
        raise ValueError("ash-invalid-notices")
    if len(raw_notices) > len(NOTICES):
        raise ValueError("ash-notices-overflow")
    cleaned: list[int] = []
    prev: int | None = None
    for item in raw_notices:
        notice_id = _require_strict_int(item, "ash-invalid-notice-id")
        if notice_id not in NOTICES:
            raise ValueError("ash-unknown-notice-id")
        if prev is not None and notice_id <= prev:
            raise ValueError("ash-notices-not-strictly-sorted")
        cleaned.append(notice_id)
        prev = notice_id
    return cleaned


def _validate_recent_report(
    raw: Any,
    *,
    next_attempt: int,
    pending: dict[str, Any] | None,
    stages: dict[str, dict[str, int]],
    origin: str,
) -> dict[str, Any] | None:
    if raw is None:
        return None
    data = _require_exact_keys(
        raw, RECENT_REPORT_KEYS, "ash-invalid-recent-report"
    )
    attempt = _require_pos_uint64(data["attempt"], "ash-invalid-recent-attempt")
    if attempt >= next_attempt:
        raise ValueError("ash-recent-attempt-exceeds-next")
    if pending is not None and attempt >= pending["attempt"]:
        raise ValueError("ash-recent-attempt-not-before-pending")
    bid = _require_bid(data["bid"], "ash-invalid-recent-bid")
    if pending is not None and bid == pending["bid"]:
        raise ValueError("ash-recent-bid-collides-pending")
    logical_id, real_id, cfg = _validate_stage_pair(
        data["logical_stage_id"],
        data["real_stage_id"],
        "ash-invalid-recent",
    )
    outcome = _require_strict_int(data["outcome"], "ash-invalid-recent-outcome")
    if outcome not in (1, 3):
        raise ValueError("ash-invalid-recent-outcome")
    point = _require_uint32(data["point"], "ash-invalid-recent-point")
    best_point = _require_uint32(
        data["best_point"], "ash-invalid-recent-best-point"
    )
    film_granted = _require_uint32(
        data["film_granted"], "ash-invalid-recent-film-granted"
    )
    status = data["first_reward_status"]
    if type(status) is not str or status not in FIRST_REWARD_STATUSES:
        raise ValueError("ash-invalid-recent-first-reward-status")

    stage_key = str(logical_id)
    if cfg["type"] == STAGE_TYPE_NORMAL:
        if point != 0 or best_point != 0:
            raise ValueError("ash-invalid-recent-normal-point")
        if outcome == 3:
            if film_granted != 0 or status != "none":
                raise ValueError("ash-invalid-recent-loss-reward")
        else:
            if stage_key not in stages:
                raise ValueError("ash-recent-win-missing-stage-record")
            if status == "granted":
                if origin == "missing_legacy" or film_granted != cfg["film"]:
                    raise ValueError("ash-invalid-recent-granted-film")
            else:
                if film_granted != 0:
                    raise ValueError("ash-invalid-recent-nonzero-film")
                if status == "inherited" and origin != "captured":
                    raise ValueError("ash-invalid-recent-inherited-origin")
                if status == "unknown" and origin != "missing_legacy":
                    raise ValueError("ash-invalid-recent-unknown-origin")
    else:
        if stage_key not in stages:
            raise ValueError("ash-recent-flower-missing-stage-record")
        if best_point < point or best_point != stages[stage_key]["point"]:
            raise ValueError("ash-invalid-recent-flower-best-point")
        if film_granted != 0 or status != "none":
            raise ValueError("ash-invalid-recent-flower-reward")

    return {
        "attempt": attempt,
        "bid": bid,
        "logical_stage_id": logical_id,
        "real_stage_id": real_id,
        "outcome": outcome,
        "point": point,
        "best_point": best_point,
        "film_granted": film_granted,
        "first_reward_status": status,
    }


def validate(state: dict[str, Any]) -> dict[str, Any]:
    """Validate and return a detached deep copy of an Ash run state."""
    data = _require_exact_keys(state, STATE_KEYS, "ash-invalid-state-shape")
    version = _require_strict_int(data["version"], "ash-invalid-version")
    if version != 1:
        raise ValueError("ash-unsupported-version")
    save_id = _require_uuid4(data["save_id"])
    revision = _require_uint64(data["revision"], "ash-invalid-revision")
    last_time = _require_uint32(data["last_time"], "ash-invalid-last-time")
    next_attempt = _require_pos_uint64(
        data["next_attempt"], "ash-invalid-next-attempt"
    )
    origin = data["origin"]
    if type(origin) is not str or origin not in ORIGINS:
        raise ValueError("ash-invalid-origin")
    stages = _validate_stages_map(data["stages"])
    notices = _validate_state_notices(data["notices"])

    raw_pending = data["pending"]
    if raw_pending is None:
        pending = None
    else:
        pending = _validate_identity_dict(raw_pending, "ash-invalid-pending")
        if pending["attempt"] >= next_attempt:
            raise ValueError("ash-pending-attempt-exceeds-next")

    recent_report = _validate_recent_report(
        data["recent_report"],
        next_attempt=next_attempt,
        pending=pending,
        stages=stages,
        origin=origin,
    )
    return copy.deepcopy(
        {
            "version": 1,
            "save_id": save_id,
            "revision": revision,
            "last_time": last_time,
            "next_attempt": next_attempt,
            "pending": pending,
            "stages": stages,
            "notices": notices,
            "origin": origin,
            "recent_report": recent_report,
        }
    )


def _parse_captured_provider(provider: Any) -> dict[str, dict[str, int]]:
    if type(provider) is not dict:
        raise ValueError("ash-invalid-provider-shape")
    for key in provider:
        if type(key) is not str:
            raise ValueError("ash-invalid-provider-shape")
    if not frozenset(provider.keys()).issubset(frozenset(("pass_stages",))):
        raise ValueError("ash-invalid-provider-extra-keys")
    raw_rows = provider.get("pass_stages", [])
    if type(raw_rows) is not list:
        raise ValueError("ash-invalid-provider-pass-stages")

    stages: dict[str, dict[str, int]] = {}
    for item in raw_rows:
        row = _require_exact_keys(
            item, frozenset(("stage_id", "point")), "ash-invalid-provider-row"
        )
        logical_id = _require_strict_int(
            row["stage_id"], "ash-invalid-provider-stage-id"
        )
        raw_point = _require_uint32(row["point"], "ash-invalid-provider-point")
        stage_key = str(logical_id)
        if stage_key not in STAGES_BY_KEY:
            raise ValueError("ash-unknown-provider-stage-id")
        if stage_key in stages:
            raise ValueError("ash-duplicate-provider-stage-id")
        cfg = STAGES_BY_KEY[stage_key]
        stored_point = 0 if cfg["type"] == STAGE_TYPE_NORMAL else raw_point
        stages[stage_key] = {"point": stored_point}
    return stages


def _parse_initial_notices(notices: Any) -> list[int]:
    if notices is None:
        return []
    if type(notices) is not dict:
        raise ValueError("ash-invalid-initial-notices-shape")
    for key in notices:
        if type(key) is not str:
            raise ValueError("ash-invalid-initial-notices-shape")
    if not frozenset(notices.keys()).issubset(frozenset(("momotalk_list",))):
        raise ValueError("ash-invalid-initial-notices-extra-keys")
    raw_list = notices.get("momotalk_list", [])
    if type(raw_list) is not list:
        raise ValueError("ash-invalid-initial-notices-list")
    seen: set[int] = set()
    for item in raw_list:
        notice_id = _require_strict_int(item, "ash-invalid-initial-notice-id")
        if notice_id not in NOTICES:
            raise ValueError("ash-unknown-initial-notice-id")
        if notice_id in seen:
            raise ValueError("ash-duplicate-initial-notice-id")
        seen.add(notice_id)
    return sorted(seen)


def initial(
    save_id: str,
    now: int,
    *,
    provider: dict[str, Any] | None = None,
    fresh: bool = False,
    notices: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Construct an initial validated Ash run state."""
    clean_save_id = _require_uuid4(save_id)
    clean_now = _require_uint32(now, "ash-invalid-now")
    if type(fresh) is not bool:
        raise ValueError("ash-invalid-fresh-flag")

    parsed_notices = _parse_initial_notices(notices)

    if fresh:
        if provider is not None:
            parsed_provider = _parse_captured_provider(provider)
            if parsed_provider:
                raise ValueError("ash-fresh-requires-empty-provider")
        if parsed_notices:
            raise ValueError("ash-fresh-requires-empty-notices")
        origin = "fresh"
        stages: dict[str, dict[str, int]] = {}
    elif provider is not None:
        origin = "captured"
        stages = _parse_captured_provider(provider)
    else:
        origin = "missing_legacy"
        stages = {}

    return validate(
        {
            "version": 1,
            "save_id": clean_save_id,
            "revision": 0,
            "last_time": clean_now,
            "next_attempt": 1,
            "pending": None,
            "stages": stages,
            "notices": parsed_notices,
            "origin": origin,
            "recent_report": None,
        }
    )


def render(state: dict[str, Any]) -> dict[str, list[dict[str, int]]]:
    """Render state to a canonical 68181 pass_stages payload without mutation."""
    clean = validate(state)
    pass_stages: list[dict[str, int]] = []
    for logical_id in sorted(int(key) for key in clean["stages"]):
        stage_key = str(logical_id)
        cfg = STAGES_BY_KEY[stage_key]
        point = 0 if cfg["type"] == STAGE_TYPE_NORMAL else clean["stages"][stage_key]["point"]
        pass_stages.append({"stage_id": logical_id, "point": point})
    return {"pass_stages": pass_stages}


def render_notices(state: dict[str, Any]) -> dict[str, list[int]]:
    """Render state notices to a canonical 12119 momotalk_list payload."""
    clean = validate(state)
    return {"momotalk_list": list(clean["notices"])}


def _validate_entry_inputs(
    clean_state: dict[str, Any],
    real_stage_id: int,
    activity_id: int,
    opts: list[dict[str, Any]],
    film: int,
) -> tuple[int, list[dict[str, Any]]]:
    clean_real = _require_strict_int(real_stage_id, "ash-invalid-real-stage-id")
    logical_id = REAL_TO_LOGICAL.get(clean_real)
    if logical_id is None:
        raise ValueError("ash-unknown-real-stage-id")
    clean_activity = _require_strict_int(activity_id, "ash-invalid-activity-id")
    if clean_activity != ACTIVITY_ID:
        raise ValueError("ash-invalid-activity-id")
    clean_film = _require_uint32(film, "ash-invalid-film")

    cfg = STAGES_BY_KEY[str(logical_id)]
    if int(cfg["activity_id"]) != clean_activity or int(cfg["stage_id"]) != clean_real:
        raise ValueError("ash-stage-contract-mismatch")

    front_unlock_id = int(cfg["front_unlock_id"])
    if front_unlock_id != 0 and str(front_unlock_id) not in clean_state["stages"]:
        raise ValueError("ash-stage-locked")

    if cfg["type"] == STAGE_TYPE_FLOWER:
        for normal_id in NORMAL_STAGE_IDS:
            if str(normal_id) not in clean_state["stages"]:
                raise ValueError("ash-flower-requires-all-normal-stages")

    normalized_opts = _validate_opts(opts, film=clean_film)
    return logical_id, normalized_opts


def entry(
    state: dict[str, Any],
    real_stage_id: int,
    activity_id: int,
    opts: list[dict[str, Any]],
    film: int,
) -> int:
    """Read-only admission check returning the canonical logical_stage_id."""
    clean_state = validate(state)
    logical_id, _ = _validate_entry_inputs(
        clean_state, real_stage_id, activity_id, opts, film
    )
    return logical_id


def begin(
    state: dict[str, Any],
    request: dict[str, Any],
    now: int,
    film: int,
) -> dict[str, Any]:
    """Validate stage entry and begin/replace the active pending battle slot."""
    clean = validate(state)
    clean_now = _require_uint32(now, "ash-invalid-now")
    if clean_now < clean["last_time"]:
        raise ValueError("ash-time-rollback")
    clean_film = _require_uint32(film, "ash-invalid-film")
    if clean["revision"] >= UINT64_MAX:
        raise ValueError("ash-revision-overflow")
    if clean["next_attempt"] >= UINT64_MAX:
        raise ValueError("ash-next-attempt-overflow")

    req = _require_exact_keys(request, REQUEST_KEYS, "ash-invalid-request")
    hero_ids = _validate_hero_ids(req["hero_ids"])
    bid = _require_bid(req["bid"])
    if clean["pending"] is not None and bid == clean["pending"]["bid"]:
        raise ValueError("ash-bid-reuses-pending")
    if clean["recent_report"] is not None and bid == clean["recent_report"]["bid"]:
        raise ValueError("ash-bid-reuses-recent-report")

    logical_id, normalized_opts = _validate_entry_inputs(
        clean, req["real_stage_id"], req["activity_id"], req["opts"], clean_film
    )
    attempt = clean["next_attempt"]
    clean["pending"] = {
        "attempt": attempt,
        "logical_stage_id": logical_id,
        "real_stage_id": req["real_stage_id"],
        "activity_id": req["activity_id"],
        "opts": normalized_opts,
        "bid": bid,
        "hero_ids": hero_ids,
    }
    clean["next_attempt"] = attempt + 1
    clean["revision"] += 1
    clean["last_time"] = clean_now
    return validate(clean)


def _validate_receipt_stages(receipt_stages: Any) -> frozenset[int]:
    if type(receipt_stages) not in (tuple, list):
        raise ValueError("ash-invalid-receipt-stages")
    if len(receipt_stages) > len(STAGES_BY_KEY):
        raise ValueError("ash-receipt-stages-overflow")
    prev: int | None = None
    seen: set[int] = set()
    for item in receipt_stages:
        stage_id = _require_strict_int(item, "ash-invalid-receipt-stage-id")
        if stage_id not in LOGICAL_STAGE_IDS:
            raise ValueError("ash-unknown-receipt-stage-id")
        if prev is not None and stage_id <= prev:
            raise ValueError("ash-receipt-stages-not-strictly-sorted")
        seen.add(stage_id)
        prev = stage_id
    return frozenset(seen)


def _validate_report(report: Any) -> tuple[int, int, int | None]:
    data = _require_exact_keys(report, REPORT_KEYS, "ash-invalid-report-shape")
    outcome = _require_strict_int(data["outcome"], "ash-invalid-report-outcome")
    if outcome not in (1, 3):
        raise ValueError("ash-invalid-report-outcome")
    elapsed_ms = _require_uint32(
        data["elapsed_ms"], "ash-invalid-report-elapsed-ms"
    )
    raw_kills = data["enemy_dead_num"]
    kills: int | None
    if raw_kills is None:
        kills = None
    else:
        kills = _require_uint32(raw_kills, "ash-invalid-report-enemy-dead-num")
    return outcome, elapsed_ms, kills


def _sc_68183_triple(logical_id: int, point: int) -> tuple[int, str, dict[str, Any]]:
    return (
        68183,
        "p68_pb.sc_68183",
        {"pass_stage": {"stage_id": logical_id, "point": point}},
    )


def settle(
    state: dict[str, Any],
    identity: dict[str, Any],
    report: dict[str, Any],
    now: int,
    film: int,
    *,
    receipt_stages: tuple[int, ...] | list[int] = (),
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Commit a single pending battle settlement and emit pure domain effects."""
    clean = validate(state)
    clean_now = _require_uint32(now, "ash-invalid-now")
    if clean_now < clean["last_time"]:
        raise ValueError("ash-time-rollback")
    clean_film = _require_uint32(film, "ash-invalid-film")
    if clean["revision"] >= UINT64_MAX:
        raise ValueError("ash-revision-overflow")
    if clean["pending"] is None:
        raise ValueError("ash-no-pending-battle")

    checked_identity = _validate_identity_dict(identity, "ash-invalid-identity")
    if checked_identity != clean["pending"]:
        raise ValueError("ash-identity-mismatch")

    outcome, _elapsed_ms, kills = _validate_report(report)
    receipt_set = _validate_receipt_stages(receipt_stages)

    logical_id = clean["pending"]["logical_stage_id"]
    real_id = clean["pending"]["real_stage_id"]
    attempt = clean["pending"]["attempt"]
    bid = clean["pending"]["bid"]
    stage_key = str(logical_id)
    cfg = STAGES_BY_KEY[stage_key]

    rewards: list[dict[str, int]] = []
    first_receipts: list[int] = []
    notifications: list[tuple[int, str, dict[str, Any]]] = []
    film_granted = 0

    if cfg["type"] == STAGE_TYPE_NORMAL:
        actual_point = 0
        best_point = 0
        if outcome == 3:
            first_reward_status = "none"
        else:
            was_cleared = stage_key in clean["stages"]
            has_receipt = logical_id in receipt_set
            clean["stages"][stage_key] = {"point": 0}
            if not was_cleared:
                notifications.append(_sc_68183_triple(logical_id, 0))
                if has_receipt:
                    first_reward_status = "indexed"
                elif clean["origin"] == "missing_legacy":
                    first_reward_status = "unknown"
                else:
                    grant_num = int(cfg["film"])
                    film_granted = grant_num
                    first_reward_status = "granted"
                    if grant_num > 0:
                        rewards.append({"id": FILM_ITEM_ID, "num": grant_num})
                        first_receipts.append(logical_id)
            else:
                if clean["origin"] == "captured":
                    first_reward_status = "inherited"
                elif has_receipt:
                    first_reward_status = "indexed"
                elif clean["origin"] == "missing_legacy":
                    first_reward_status = "unknown"
                else:
                    first_reward_status = "none"
    else:
        raw_kills = 0 if kills is None else kills
        actual_point = min(UINT32_MAX, raw_kills * POINTS_PER_ENEMY)
        prev_best = clean["stages"].get(stage_key, {}).get("point", 0)
        best_point = max(prev_best, actual_point)
        clean["stages"][stage_key] = {"point": best_point}
        first_reward_status = "none"
        notifications.append(_sc_68183_triple(logical_id, actual_point))

    film_after = clean_film + film_granted
    if film_after > UINT32_MAX:
        raise ValueError("ash-film-overflow")

    clean["pending"] = None
    clean["revision"] += 1
    clean["last_time"] = clean_now
    clean["recent_report"] = {
        "attempt": attempt,
        "bid": bid,
        "logical_stage_id": logical_id,
        "real_stage_id": real_id,
        "outcome": outcome,
        "point": actual_point,
        "best_point": best_point,
        "film_granted": film_granted,
        "first_reward_status": first_reward_status,
    }
    next_state = validate(clean)
    effects = {
        "rewards": rewards,
        "first_receipts": first_receipts,
        "notifications": notifications,
        "film_after": film_after,
    }
    return next_state, effects


def read_notice(
    state: dict[str, Any],
    notice_id: int,
    now: int,
    film: int,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Confirm reading a configured notice when film threshold is satisfied."""
    clean = validate(state)
    clean_notice = _require_strict_int(notice_id, "ash-invalid-notice-id")
    if clean_notice not in NOTICES:
        raise ValueError("ash-unknown-notice-id")
    clean_now = _require_uint32(now, "ash-invalid-now")
    if clean_now < clean["last_time"]:
        raise ValueError("ash-time-rollback")
    clean_film = _require_uint32(film, "ash-invalid-film")
    if clean_film < NOTICES[clean_notice]:
        raise ValueError("ash-insufficient-film-for-notice")

    effects: dict[str, Any] = {
        "rewards": [],
        "first_receipts": [],
        "notifications": [],
        "film_after": clean_film,
    }
    if clean_notice in clean["notices"]:
        return clean, effects

    if clean["revision"] >= UINT64_MAX:
        raise ValueError("ash-revision-overflow")
    clean["notices"] = sorted([*clean["notices"], clean_notice])
    clean["revision"] += 1
    clean["last_time"] = clean_now
    return validate(clean), effects
