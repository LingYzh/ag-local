"""Pure reducer rules for ordinary Dream 3/4 (weekly boss challenge normal).

Pure deterministic functions operating on canonical ``_dream_normal_state``
dicts without clocks, RNG, SQLite writers, or file I/O. Static catalog data
comes exclusively from :mod:`v5_server.business.h09_dream_normal_data`.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json

from v5_server.business import h09_dream_normal_data as data

CONTRACT_DOCUMENT = "docs/refactor/dream-normal-rules-contract-20261114.md"
STATE_VERSION = 1
WEEK_SECONDS = 604800
UTC_PLUS_8 = timezone(timedelta(hours=8))

UINT32_MAX = 0xFFFFFFFF
UINT64_MAX = 0xFFFFFFFFFFFFFFFF
MAX_USED_HEROES = 1024
TEAM_SLOT_COUNT = 3
MAX_STAGES_PER_GROUP = 5
MAX_ELAPSED_MS_THREE_STAR = 180000
MAX_DEAD_COUNT_TWO_STAR = 1
OUTCOME_WIN = 1
OUTCOME_LOSS = 3

STATE_KEYS = frozenset({
    "version",
    "period_id",
    "daily_id",
    "area_id",
    "rosters",
    "groups",
    "claimed",
    "use_times",
    "generation",
})
ROSTER_KEYS = frozenset({"3", "4"})
GROUP_ROW_KEYS = frozenset({
    "group_id",
    "finish_stage",
    "used_heroes",
    "last_heroes_cfg",
    "star_info",
    "unlock_timestamp",
})
STAR_ROW_KEYS = frozenset({"stage_id", "star_list"})
PROVIDER_KEYS = frozenset({
    "area_id",
    "boss_challenge_list",
    "receive_star_list",
    "use_times",
})
PROVIDER_REQUIRED_KEYS = frozenset({
    "area_id",
    "boss_challenge_list",
    "receive_star_list",
})

AREA_BOSS_NUMS = {
    aid: int(data.AREAS[aid]["boss_nums"]) for aid in data.AREA_IDS
}
AREA_ALLOWED_GROUPS = {
    aid: frozenset(data.AREAS[aid]["boss_groups"]) for aid in data.AREA_IDS
}
AREA_REWARDS = {
    aid: {
        int(entry["star"]): [
            {"id": int(d[0]), "num": int(d[1])} for d in entry["drops"]
        ]
        for entry in data.AREAS[aid]["rewards"]
    }
    for aid in data.AREA_IDS
}
VALID_REWARD_STARS = frozenset(
    star for rewards in AREA_REWARDS.values() for star in rewards
)

GROUP_TO_AREA = {}
for _aid, _gids in AREA_ALLOWED_GROUPS.items():
    for _gid in _gids:
        GROUP_TO_AREA[_gid] = _aid

GROUP_STAGES = {
    gid: tuple(info["stages"]) for gid, info in data.GROUPS.items()
}
GROUP_STAGE_SET = {
    gid: frozenset(stages) for gid, stages in GROUP_STAGES.items()
}
STAGE_TO_GROUP = {
    stage_id: gid
    for gid, stages in GROUP_STAGES.items()
    for stage_id in stages
}

RULES_DOCUMENT: dict[str, object] = {
    "mode": "dream_normal_3_4",
    "contract_document": CONTRACT_DOCUMENT,
    "data_sha256": data.DATA_SHA256,
    "state_schema": {
        "version": STATE_VERSION,
        "top_level_keys": sorted(STATE_KEYS),
        "area_ids": sorted(data.AREA_IDS),
        "area_boss_nums": {"3": AREA_BOSS_NUMS[3], "4": AREA_BOSS_NUMS[4]},
        "roster_keys": sorted(ROSTER_KEYS),
        "max_groups": 5,
        "group_row_keys": sorted(GROUP_ROW_KEYS),
        "star_row_keys": sorted(STAR_ROW_KEYS),
        "provider_keys": sorted(PROVIDER_KEYS),
        "max_used_heroes": MAX_USED_HEROES,
        "team_slot_count": TEAM_SLOT_COUNT,
        "max_stages_per_group": MAX_STAGES_PER_GROUP,
        "strict_types": {
            "exact_int_reject_bool": True,
            "uint32_max": UINT32_MAX,
            "uint64_max": UINT64_MAX,
            "error_prefix": "dream-normal-",
            "reject_extra_fields": True,
            "reject_progress_dict_in_star_info": True,
            "no_finish_stage_three_star_synthesis": True,
            "immutable_inputs": True,
            "detached_outputs": True,
            "zero_rng_clock_io": True,
        },
    },
    "calendar": {
        "timezone": "UTC+8",
        "period_boundary": "thursday_05_00",
        "daily_boundary": "daily_05_00",
        "week_seconds": WEEK_SECONDS,
        "daily_within_period": "period_id <= daily_id < period_id + 604800",
        "advance_daily": "clear_use_times_only_preserve_groups_claims_generation",
        "advance_weekly": (
            "require_trusted_rosters_reset_all_groups_claims_use_times_"
            "keep_area_increment_generation"
        ),
        "advance_rollback": "never_regress_watermarks_preserve_state_and_generation",
    },
    "rosters_and_stage_identity": {
        "rosters_source": "trusted_caller_supplied_distinct_groups_per_area",
        "stage_entry_policy": (
            "unique_stage_belongs_to_current_area_visible_roster_no_server_prerequisite_"
            "gate_allow_any_stage_order_and_replay"
        ),
        "adopt_policy": (
            "preserve_valid_visible_roster_earned_star_bits_claims_use_times_"
            "fill_other_area_from_rosters_normalize_empty_last_heroes_cfg_to_zeros_"
            "reject_invalid_or_unknown_with_progress_provider"
        ),
    },
    "team_ownership_and_locks": {
        "team_guard": (
            "current_area_group_exact_3_slots_unique_nonzero_all_in_owned_"
            "disjoint_from_other_current_area_groups_used_heroes"
        ),
        "battle_hero_ids": "1_to_3_unique_positive_uint32",
        "lock_scope": "pairwise_disjoint_across_groups_within_same_area_only",
        "used_heroes_update": "non_cumulative_replace_with_winning_battle_hero_ids",
    },
    "star_evaluation_and_overwrite": {
        "win_outcome": OUTCOME_WIN,
        "loss_outcome": OUTCOME_LOSS,
        "max_dead_count_two_star": MAX_DEAD_COUNT_TWO_STAR,
        "max_elapsed_ms_three_star": MAX_ELAPSED_MS_THREE_STAR,
        "conditions": [
            {"star_id": 1, "rule": "outcome == 1"},
            {"star_id": 2, "rule": "outcome == 1 and dead_count <= 1"},
            {"star_id": 3, "rule": "outcome == 1 and elapsed_ms <= 180000"},
        ],
        "loss_behavior": (
            "bits_all_zero_54033_all_zero_increment_generation_only_"
            "keep_use_times_finish_stage_used_heroes_star_info"
        ),
        "win_behavior": (
            "increment_generation_and_use_times_set_finish_stage_to_actual_stage_"
            "replace_used_heroes_overwrite_stage_star_list_even_if_lower_"
            "preserve_all_other_stage_bits"
        ),
    },
    "claims_and_reset": {
        "area_reward_stars": {
            "3": sorted(AREA_REWARDS[3]),
            "4": sorted(AREA_REWARDS[4]),
        },
        "claimed_scope": "shared_across_areas_ascending_unique_valid_reward_stars",
        "claim_guard": (
            "star_in_current_area_reward_table_and_current_area_total_stars_gte_star_"
            "and_not_already_claimed"
        ),
        "reset_guard": (
            "reject_if_any_period_claim_exists_clear_finish_stage_used_heroes_star_info_"
            "preserve_last_heroes_cfg_no_use_times_refund"
        ),
    },
    "generation": {
        "initial": 0,
        "adopt": 0,
        "increment_on": [
            "select_actual_area_change",
            "begin",
            "complete_win_or_loss",
            "reset",
            "claim",
            "advance_weekly_rollover",
        ],
        "preserve_on": [
            "select_same_area",
            "team",
            "advance_daily_same_period",
            "advance_clock_rollback",
        ],
    },
}

RULES_SHA256 = hashlib.sha256(
    json.dumps(
        RULES_DOCUMENT,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
).hexdigest()


def _fail(code: str, detail: str) -> ValueError:
    return ValueError(f"dream-normal-{code}: {detail}")


def _exact_int(value: object, code: str, name: str) -> int:
    if type(value) is not int:
        raise _fail(code, f"{name} must be exact int, got {type(value).__name__}")
    return value


def _uint32(value: object, code: str, name: str) -> int:
    num = _exact_int(value, code, name)
    if num < 0 or num > UINT32_MAX:
        raise _fail(code, f"{name} out of uint32 range: {num}")
    return num


def _pos_uint32(value: object, code: str, name: str) -> int:
    num = _uint32(value, code, name)
    if num <= 0:
        raise _fail(code, f"{name} must be positive uint32: {num}")
    return num


def _uint64(value: object, code: str, name: str) -> int:
    num = _exact_int(value, code, name)
    if num < 0 or num > UINT64_MAX:
        raise _fail(code, f"{name} out of uint64 range: {num}")
    return num


def _require_exact_keys(
    obj: object, expected: frozenset[str], code: str, name: str
) -> dict:
    if type(obj) is not dict:
        raise _fail(code, f"{name} must be dict, got {type(obj).__name__}")
    keys = set(obj.keys())
    if keys != expected:
        extra = sorted(str(k) for k in keys - expected)
        missing = sorted(str(k) for k in expected - keys)
        raise _fail(
            code,
            f"{name} exact keys mismatch extra={extra} missing={missing}",
        )
    return obj


def _to_utc8(ts: int, code: str, name: str) -> datetime:
    try:
        return datetime.fromtimestamp(ts, UTC_PLUS_8)
    except (OSError, OverflowError, ValueError) as exc:
        raise _fail(code, f"{name} invalid timestamp {ts}: {exc}") from exc


def _validate_period_id(value: object, code: str = "invalid-period") -> int:
    ts = _pos_uint32(value, code, "period_id")
    dt = _to_utc8(ts, code, "period_id")
    if (dt.weekday(), dt.hour, dt.minute, dt.second, dt.microsecond) != (
        3,
        5,
        0,
        0,
        0,
    ):
        raise _fail(
            code,
            f"period_id {ts} ({dt.isoformat()}) is not Thursday 05:00 UTC+8",
        )
    return ts


def _validate_daily_id(
    value: object, period_id: int, code: str = "invalid-daily"
) -> int:
    ts = _pos_uint32(value, code, "daily_id")
    dt = _to_utc8(ts, code, "daily_id")
    if (dt.hour, dt.minute, dt.second, dt.microsecond) != (5, 0, 0, 0):
        raise _fail(
            code,
            f"daily_id {ts} ({dt.isoformat()}) is not 05:00 UTC+8",
        )
    if ts < period_id or ts >= period_id + WEEK_SECONDS:
        raise _fail(
            code,
            f"daily_id {ts} outside period [{period_id}, {period_id + WEEK_SECONDS})",
        )
    return ts


def _validate_area_id(value: object, code: str = "invalid-area") -> int:
    aid = _exact_int(value, code, "area_id")
    if aid not in AREA_BOSS_NUMS:
        raise _fail(code, f"unsupported area_id {aid}")
    return aid


def _validate_roster_list(
    area_id: int, raw: object, code: str = "invalid-rosters"
) -> list[int]:
    if type(raw) is not list:
        raise _fail(code, f"rosters['{area_id}'] must be list")
    expected_len = AREA_BOSS_NUMS[area_id]
    if len(raw) != expected_len:
        raise _fail(
            code,
            f"rosters['{area_id}'] must have {expected_len} groups, got {len(raw)}",
        )
    allowed = AREA_ALLOWED_GROUPS[area_id]
    seen: set[int] = set()
    cleaned: list[int] = []
    for item in raw:
        gid = _pos_uint32(item, code, f"rosters['{area_id}'] group_id")
        if gid not in allowed:
            raise _fail(
                code,
                f"group {gid} does not belong to area {area_id}",
            )
        if gid in seen:
            raise _fail(
                code,
                f"duplicate group {gid} in rosters['{area_id}']",
            )
        seen.add(gid)
        cleaned.append(gid)
    return cleaned


def _validate_rosters(raw: object, code: str = "invalid-rosters") -> dict[str, list[int]]:
    obj = _require_exact_keys(raw, ROSTER_KEYS, code, "rosters")
    return {
        "3": _validate_roster_list(3, obj["3"], code),
        "4": _validate_roster_list(4, obj["4"], code),
    }


def _validate_used_heroes(
    raw: object, code: str, name: str
) -> list[int]:
    if type(raw) is not list:
        raise _fail(code, f"{name} must be list")
    if len(raw) > MAX_USED_HEROES:
        raise _fail(code, f"{name} exceeds max {MAX_USED_HEROES} entries")
    seen: set[int] = set()
    cleaned: list[int] = []
    for hero_raw in raw:
        hero_id = _pos_uint32(hero_raw, code, f"{name} hero_id")
        if hero_id in seen:
            raise _fail(code, f"duplicate hero {hero_id} in {name}")
        seen.add(hero_id)
        cleaned.append(hero_id)
    return cleaned


def _validate_heroes_cfg(
    raw: object, code: str, name: str, *, allow_empty: bool = False
) -> list[int]:
    if type(raw) is not list:
        raise _fail(code, f"{name} must be list")
    if allow_empty and len(raw) == 0:
        return [0, 0, 0]
    if len(raw) != TEAM_SLOT_COUNT:
        raise _fail(
            code,
            f"{name} must have exact {TEAM_SLOT_COUNT} slots, got {len(raw)}",
        )
    seen_non_zero: set[int] = set()
    cleaned: list[int] = []
    for slot_raw in raw:
        hero_id = _uint32(slot_raw, code, f"{name} slot")
        if hero_id != 0:
            if hero_id in seen_non_zero:
                raise _fail(code, f"duplicate hero {hero_id} in {name}")
            seen_non_zero.add(hero_id)
        cleaned.append(hero_id)
    return cleaned


def _validate_star_info(
    gid: int, raw: object, code: str, name: str
) -> list[dict[str, object]]:
    if type(raw) is not list:
        raise _fail(code, f"{name} must be list")
    if len(raw) > MAX_STAGES_PER_GROUP:
        raise _fail(code, f"{name} exceeds max {MAX_STAGES_PER_GROUP} rows")
    valid_stages = GROUP_STAGE_SET[gid]
    seen_stages: set[int] = set()
    cleaned: list[dict[str, object]] = []
    for row_raw in raw:
        row = _require_exact_keys(row_raw, STAR_ROW_KEYS, code, f"{name} row")
        stage_id = _pos_uint32(row["stage_id"], code, "star_info.stage_id")
        if stage_id not in valid_stages:
            raise _fail(
                code,
                f"stage {stage_id} does not belong to group {gid}",
            )
        if stage_id in seen_stages:
            raise _fail(
                code,
                f"duplicate stage {stage_id} in group {gid} star_info",
            )
        seen_stages.add(stage_id)
        bits_raw = row["star_list"]
        if type(bits_raw) is not list or len(bits_raw) != 3:
            raise _fail(
                code,
                f"star_list for stage {stage_id} must be list of exact 3 bits",
            )
        bits: list[int] = []
        for bit_raw in bits_raw:
            bit = _exact_int(bit_raw, code, "star_list bit")
            if bit not in (0, 1):
                raise _fail(
                    code,
                    f"star_list bit for stage {stage_id} must be 0 or 1, got {bit}",
                )
            bits.append(bit)
        cleaned.append({"stage_id": stage_id, "star_list": bits})
    return cleaned


def _validate_group_row(
    raw: object,
    code: str,
    name: str,
    *,
    expected_gid: int | None = None,
    allow_empty_cfg: bool = False,
) -> dict[str, object]:
    row = _require_exact_keys(raw, GROUP_ROW_KEYS, code, name)
    gid = _pos_uint32(row["group_id"], code, f"{name}.group_id")
    if gid not in GROUP_STAGES:
        raise _fail(code, f"unknown group_id {gid}")
    if expected_gid is not None and gid != expected_gid:
        raise _fail(
            code,
            f"group key {expected_gid} mismatches row group_id {gid}",
        )
    finish_stage = _uint32(row["finish_stage"], code, f"{name}.finish_stage")
    if finish_stage != 0 and finish_stage not in GROUP_STAGE_SET[gid]:
        raise _fail(
            code,
            f"finish_stage {finish_stage} does not belong to group {gid}",
        )
    used_heroes = _validate_used_heroes(
        row["used_heroes"], code, f"{name}.used_heroes"
    )
    last_heroes_cfg = _validate_heroes_cfg(
        row["last_heroes_cfg"],
        code,
        f"{name}.last_heroes_cfg",
        allow_empty=allow_empty_cfg,
    )
    star_info = _validate_star_info(gid, row["star_info"], code, f"{name}.star_info")
    unlock_ts = _uint32(row["unlock_timestamp"], code, f"{name}.unlock_timestamp")
    return {
        "group_id": gid,
        "finish_stage": finish_stage,
        "used_heroes": used_heroes,
        "last_heroes_cfg": last_heroes_cfg,
        "star_info": star_info,
        "unlock_timestamp": unlock_ts,
    }


def _empty_group_row(gid: int) -> dict[str, object]:
    return {
        "group_id": gid,
        "finish_stage": 0,
        "used_heroes": [],
        "last_heroes_cfg": [0, 0, 0],
        "star_info": [],
        "unlock_timestamp": 0,
    }


def _check_area_lock_uniqueness(
    area_id: int, roster: list[int], groups: dict[str, dict[str, object]], code: str
) -> None:
    used_owner: dict[int, int] = {}
    for gid in roster:
        row = groups.get(str(gid))
        if row is None:
            continue
        for hero_id in row["used_heroes"]:
            prev_gid = used_owner.get(hero_id)
            if prev_gid is not None and prev_gid != gid:
                raise _fail(
                    code,
                    f"hero {hero_id} locked in multiple area {area_id} groups "
                    f"({prev_gid}, {gid})",
                )
            used_owner[hero_id] = gid


def validate(state: dict) -> dict:
    """Validate and return a detached deep copy of pure ``_dream_normal_state``."""
    obj = _require_exact_keys(state, STATE_KEYS, "invalid-state", "state")
    version = _exact_int(obj["version"], "invalid-state", "version")
    if version != STATE_VERSION:
        raise _fail("invalid-state", f"unsupported version {version}")
    period_id = _validate_period_id(obj["period_id"], "invalid-state")
    daily_id = _validate_daily_id(obj["daily_id"], period_id, "invalid-state")
    area_id = _validate_area_id(obj["area_id"], "invalid-state")
    rosters = _validate_rosters(obj["rosters"], "invalid-state")
    union_gids = set(rosters["3"]) | set(rosters["4"])

    raw_groups = obj["groups"]
    if type(raw_groups) is not dict:
        raise _fail("invalid-state", "groups must be dict")
    if len(raw_groups) > 5:
        raise _fail("invalid-state", f"groups count {len(raw_groups)} exceeds 5")
    cleaned_groups: dict[str, dict[str, object]] = {}
    for key, row_raw in raw_groups.items():
        if type(key) is not str or not key.isdigit():
            raise _fail("invalid-state", f"group key must be numeric str, got {key!r}")
        gid = int(key)
        if str(gid) != key or gid not in union_gids:
            raise _fail("invalid-state", f"group key {key!r} not in active rosters")
        cleaned_groups[key] = _validate_group_row(
            row_raw, "invalid-state", f"groups[{key!r}]", expected_gid=gid
        )

    _check_area_lock_uniqueness(3, rosters["3"], cleaned_groups, "invalid-state")
    _check_area_lock_uniqueness(4, rosters["4"], cleaned_groups, "invalid-state")

    raw_claimed = obj["claimed"]
    if type(raw_claimed) is not list:
        raise _fail("invalid-state", "claimed must be list")
    cleaned_claimed: list[int] = []
    prev_star: int | None = None
    for star_raw in raw_claimed:
        star = _pos_uint32(star_raw, "invalid-state", "claimed star")
        if star not in VALID_REWARD_STARS:
            raise _fail("invalid-state", f"invalid claimed reward star {star}")
        if prev_star is not None and star <= prev_star:
            raise _fail(
                "invalid-state",
                f"claimed must be strictly ascending unique, saw {prev_star} then {star}",
            )
        prev_star = star
        cleaned_claimed.append(star)

    use_times = _uint32(obj["use_times"], "invalid-state", "use_times")
    generation = _uint64(obj["generation"], "invalid-state", "generation")
    return {
        "version": STATE_VERSION,
        "period_id": period_id,
        "daily_id": daily_id,
        "area_id": area_id,
        "rosters": rosters,
        "groups": cleaned_groups,
        "claimed": cleaned_claimed,
        "use_times": use_times,
        "generation": generation,
    }


def _build_fresh_groups(rosters: dict[str, list[int]]) -> dict[str, dict[str, object]]:
    groups: dict[str, dict[str, object]] = {}
    for gid in rosters["3"] + rosters["4"]:
        groups[str(gid)] = _empty_group_row(gid)
    return groups


def initial(period_id: int, daily_id: int, area_id: int, rosters: dict) -> dict:
    """Create initial canonical ``_dream_normal_state`` from caller-supplied rosters."""
    clean_period = _validate_period_id(period_id)
    clean_daily = _validate_daily_id(daily_id, clean_period)
    clean_area = _validate_area_id(area_id)
    clean_rosters = _validate_rosters(rosters)
    return {
        "version": STATE_VERSION,
        "period_id": clean_period,
        "daily_id": clean_daily,
        "area_id": clean_area,
        "rosters": clean_rosters,
        "groups": _build_fresh_groups(clean_rosters),
        "claimed": [],
        "use_times": 0,
        "generation": 0,
    }


def adopt(provider_dict: dict, period_id: int, daily_id: int, rosters: dict) -> dict:
    """Adopt a valid 45001-like provider into pure state, filling the other area from rosters."""
    if type(provider_dict) is not dict:
        raise _fail("adopt-invalid-provider", "provider must be dict")
    keys = set(provider_dict.keys())
    if not PROVIDER_REQUIRED_KEYS.issubset(keys):
        missing = sorted(str(k) for k in PROVIDER_REQUIRED_KEYS - keys)
        raise _fail("adopt-invalid-provider", f"provider missing keys {missing}")
    extra = sorted(str(k) for k in keys - PROVIDER_KEYS)
    if extra:
        raise _fail("adopt-invalid-provider", f"provider extra keys {extra}")

    clean_period = _validate_period_id(period_id, "adopt-invalid-period")
    clean_daily = _validate_daily_id(daily_id, clean_period, "adopt-invalid-daily")
    clean_rosters = _validate_rosters(rosters, "adopt-invalid-rosters")

    area_id = _validate_area_id(provider_dict["area_id"], "adopt-invalid-provider")
    other_area = 4 if area_id == 3 else 3
    use_times = _uint32(
        provider_dict.get("use_times", 0), "adopt-invalid-provider", "use_times"
    )

    raw_claims = provider_dict["receive_star_list"]
    if type(raw_claims) is not list:
        raise _fail("adopt-invalid-provider", "receive_star_list must be list")
    seen_claims: set[int] = set()
    for star_raw in raw_claims:
        star = _pos_uint32(star_raw, "adopt-invalid-provider", "receive_star_list star")
        if star not in VALID_REWARD_STARS:
            raise _fail(
                "adopt-invalid-provider", f"unknown reward star {star} in provider"
            )
        if star in seen_claims:
            raise _fail(
                "adopt-invalid-provider", f"duplicate reward star {star} in provider"
            )
        seen_claims.add(star)

    raw_rows = provider_dict["boss_challenge_list"]
    if type(raw_rows) is not list:
        raise _fail("adopt-invalid-provider", "boss_challenge_list must be list")

    adopted_rows: dict[str, dict[str, object]] = {}
    if len(raw_rows) == 0:
        visible_roster = list(clean_rosters[str(area_id)])
        for gid in visible_roster:
            adopted_rows[str(gid)] = _empty_group_row(gid)
    else:
        expected_len = AREA_BOSS_NUMS[area_id]
        if len(raw_rows) != expected_len:
            raise _fail(
                "adopt-invalid-provider",
                f"area {area_id} provider must have {expected_len} rows, got {len(raw_rows)}",
            )
        allowed_groups = AREA_ALLOWED_GROUPS[area_id]
        visible_roster = []
        seen_gids: set[int] = set()
        for idx, row_raw in enumerate(raw_rows):
            row = _validate_group_row(
                row_raw,
                "adopt-invalid-provider",
                f"boss_challenge_list[{idx}]",
                allow_empty_cfg=True,
            )
            gid = row["group_id"]
            if gid not in allowed_groups:
                raise _fail(
                    "adopt-invalid-provider",
                    f"group {gid} does not belong to area {area_id}",
                )
            if gid in seen_gids:
                raise _fail(
                    "adopt-invalid-provider", f"duplicate group {gid} in provider"
                )
            seen_gids.add(gid)
            visible_roster.append(gid)
            adopted_rows[str(gid)] = row

    final_rosters = {
        str(area_id): visible_roster,
        str(other_area): list(clean_rosters[str(other_area)]),
    }
    _check_area_lock_uniqueness(
        area_id, visible_roster, adopted_rows, "adopt-invalid-provider"
    )

    for gid in final_rosters[str(other_area)]:
        adopted_rows[str(gid)] = _empty_group_row(gid)

    return {
        "version": STATE_VERSION,
        "period_id": clean_period,
        "daily_id": clean_daily,
        "area_id": area_id,
        "rosters": final_rosters,
        "groups": adopted_rows,
        "claimed": sorted(seen_claims),
        "use_times": use_times,
        "generation": 0,
    }


def provider(state: dict) -> dict:
    """Project current visible area roster rows plus shared claims and use_times to 45001 dict."""
    s = validate(state)
    area_id = s["area_id"]
    rows = []
    for gid in s["rosters"][str(area_id)]:
        row = s["groups"].get(str(gid))
        rows.append(deepcopy(row) if row is not None else _empty_group_row(gid))
    return {
        "use_times": s["use_times"],
        "boss_challenge_list": rows,
        "receive_star_list": list(s["claimed"]),
        "area_id": area_id,
    }


def select(state: dict, area_id: int) -> dict:
    """Switch active area (3 or 4), retaining all progress and bumping generation only on change."""
    s = validate(state)
    target_area = _validate_area_id(area_id)
    if target_area == s["area_id"]:
        return s
    s["area_id"] = target_area
    s["generation"] = _uint64(
        s["generation"] + 1, "generation-overflow", "generation"
    )
    return s


def _ensure_group_row(s: dict, gid: int) -> dict:
    key = str(gid)
    row = s["groups"].get(key)
    if row is None:
        row = _empty_group_row(gid)
        s["groups"][key] = row
    return row


def _require_current_area_group(s: dict, group_id: object, code: str) -> int:
    gid = _pos_uint32(group_id, code, "group_id")
    current_roster = s["rosters"][str(s["area_id"])]
    if gid not in current_roster:
        raise _fail(
            code,
            f"group {gid} is not in current area {s['area_id']} roster {current_roster}",
        )
    return gid


def _validate_owned_set(owned: object, code: str) -> set[int]:
    if type(owned) not in (set, frozenset, list, tuple):
        raise _fail(
            code,
            f"owned must be set/frozenset/list/tuple, got {type(owned).__name__}",
        )
    result: set[int] = set()
    for hero_raw in owned:
        result.add(_pos_uint32(hero_raw, code, "owned hero_id"))
    return result


def _check_cross_group_locks(
    s: dict, target_gid: int, hero_ids: list[int], code: str
) -> None:
    if not hero_ids:
        return
    hero_set = set(hero_ids)
    for other_gid in s["rosters"][str(s["area_id"])]:
        if other_gid == target_gid:
            continue
        other_row = s["groups"].get(str(other_gid))
        if other_row is None:
            continue
        locked = hero_set & set(other_row["used_heroes"])
        if locked:
            raise _fail(
                code,
                f"heroes {sorted(locked)} already locked by group {other_gid}",
            )


def team(state: dict, group_id: int, heroes_cfg: list[int], owned: object) -> dict:
    """Set 3-slot team preset for a group in current area after ownership and lock checks."""
    s = validate(state)
    gid = _require_current_area_group(s, group_id, "team-invalid-group")
    cfg = _validate_heroes_cfg(heroes_cfg, "team-invalid-cfg", "heroes_cfg")
    owned_set = _validate_owned_set(owned, "team-invalid-owned")
    non_zero = [hid for hid in cfg if hid != 0]
    missing = [hid for hid in non_zero if hid not in owned_set]
    if missing:
        raise _fail("team-unowned-hero", f"heroes not owned: {missing}")
    _check_cross_group_locks(s, gid, non_zero, "team-hero-locked")
    row = _ensure_group_row(s, gid)
    row["last_heroes_cfg"] = cfg
    return s


def _validate_battle_heroes(hero_ids: object, code: str) -> list[int]:
    if type(hero_ids) not in (list, tuple):
        raise _fail(code, f"hero_ids must be list or tuple, got {type(hero_ids).__name__}")
    if not (1 <= len(hero_ids) <= TEAM_SLOT_COUNT):
        raise _fail(
            code,
            f"hero_ids must contain 1..{TEAM_SLOT_COUNT} heroes, got {len(hero_ids)}",
        )
    seen: set[int] = set()
    cleaned: list[int] = []
    for raw in hero_ids:
        hid = _pos_uint32(raw, code, "hero_id")
        if hid in seen:
            raise _fail(code, f"duplicate hero {hid} in battle lineup")
        seen.add(hid)
        cleaned.append(hid)
    return cleaned


def _prepare_battle_action(
    state: dict,
    stage_id: int,
    hero_ids: list[int],
    period_id: int,
    generation: int,
    code_prefix: str,
) -> tuple[dict, int, int, list[int]]:
    s = validate(state)
    clean_period = _validate_period_id(period_id, f"{code_prefix}-invalid-period")
    if clean_period != s["period_id"]:
        raise _fail(
            f"{code_prefix}-period-mismatch",
            f"period_id {clean_period} != state period_id {s['period_id']}",
        )
    clean_gen = _uint64(generation, f"{code_prefix}-invalid-generation", "generation")
    if clean_gen != s["generation"]:
        raise _fail(
            f"{code_prefix}-generation-mismatch",
            f"generation {clean_gen} != state generation {s['generation']}",
        )
    clean_stage = _pos_uint32(stage_id, f"{code_prefix}-invalid-stage", "stage_id")
    gid = STAGE_TO_GROUP.get(clean_stage)
    if gid is None:
        raise _fail(f"{code_prefix}-unknown-stage", f"unknown stage_id {clean_stage}")
    current_roster = s["rosters"][str(s["area_id"])]
    if gid not in current_roster:
        raise _fail(
            f"{code_prefix}-wrong-area",
            f"stage {clean_stage} group {gid} not in current area {s['area_id']}",
        )
    clean_heroes = _validate_battle_heroes(hero_ids, f"{code_prefix}-invalid-heroes")
    _check_cross_group_locks(s, gid, clean_heroes, f"{code_prefix}-hero-locked")
    return s, gid, clean_stage, clean_heroes


def begin(
    state: dict,
    stage_id: int,
    hero_ids: list[int],
    period_id: int,
    generation: int,
) -> dict:
    """Validate stage identity in current roster, lineup, locks, period, and generation, then bump generation."""
    s, _, _, _ = _prepare_battle_action(
        state, stage_id, hero_ids, period_id, generation, "begin"
    )
    s["generation"] = _uint64(
        s["generation"] + 1, "generation-overflow", "generation"
    )
    return s


def evaluate(
    stage_id: int, outcome: int, elapsed_ms: int, dead_count: int
) -> tuple[list[int], list[dict[str, int]]]:
    """Compute actual [b1, b2, b3] star bits and p54_pb.star progress rows from catalog rules."""
    clean_stage = _pos_uint32(stage_id, "evaluate-invalid-stage", "stage_id")
    if clean_stage not in STAGE_TO_GROUP:
        raise _fail("evaluate-unknown-stage", f"unknown stage_id {clean_stage}")
    clean_outcome = _exact_int(outcome, "evaluate-invalid-outcome", "outcome")
    if clean_outcome not in (OUTCOME_WIN, OUTCOME_LOSS):
        raise _fail(
            "evaluate-invalid-outcome",
            f"outcome must be 1 or 3, got {clean_outcome}",
        )
    clean_elapsed = _uint32(elapsed_ms, "evaluate-invalid-elapsed", "elapsed_ms")
    clean_dead = _uint32(dead_count, "evaluate-invalid-dead", "dead_count")

    if clean_outcome == OUTCOME_LOSS:
        bits = [0, 0, 0]
    else:
        conditions = data.STARS[clean_stage]
        if len(conditions) != 3:
            raise _fail(
                "evaluate-catalog-mismatch",
                f"unexpected star conditions for stage {clean_stage}",
            )
        bit1 = 1
        bit2 = 1 if clean_dead <= MAX_DEAD_COUNT_TWO_STAR else 0
        bit3 = 1 if clean_elapsed <= MAX_ELAPSED_MS_THREE_STAR else 0
        bits = [bit1, bit2, bit3]

    rows = [
        {
            "star_id": idx + 1,
            "now_progress": bit,
            "need_progress": 1,
            "is_achieve": bit,
        }
        for idx, bit in enumerate(bits)
    ]
    return bits, rows


def complete(
    state: dict,
    stage_id: int,
    hero_ids: list[int],
    period_id: int,
    generation: int,
    outcome: int,
    elapsed_ms: int,
    dead_count: int,
) -> dict:
    """Apply battle outcome after verifying stage identity, lineup, locks, period, and generation."""
    s, gid, clean_stage, clean_heroes = _prepare_battle_action(
        state, stage_id, hero_ids, period_id, generation, "complete"
    )
    bits, _ = evaluate(clean_stage, outcome, elapsed_ms, dead_count)
    s["generation"] = _uint64(
        s["generation"] + 1, "generation-overflow", "generation"
    )
    if outcome == OUTCOME_LOSS:
        return s

    if s["use_times"] >= UINT32_MAX:
        raise _fail("use-times-overflow", "use_times would exceed uint32")
    s["use_times"] += 1
    row = _ensure_group_row(s, gid)
    row["finish_stage"] = clean_stage
    row["used_heroes"] = clean_heroes

    updated = False
    for entry in row["star_info"]:
        if entry["stage_id"] == clean_stage:
            entry["star_list"] = bits
            updated = True
            break
    if not updated:
        row["star_info"].append({"stage_id": clean_stage, "star_list": bits})
    return s


def reset(state: dict, group_id: int) -> dict:
    """Clear finish_stage, used_heroes, and star_info for a current-area group if nothing is claimed."""
    s = validate(state)
    gid = _require_current_area_group(s, group_id, "reset-invalid-group")
    if s["claimed"]:
        raise _fail(
            "reset-claimed-exists",
            "cannot reset group once any period reward star has been claimed",
        )
    row = _ensure_group_row(s, gid)
    row["finish_stage"] = 0
    row["used_heroes"] = []
    row["star_info"] = []
    s["generation"] = _uint64(
        s["generation"] + 1, "generation-overflow", "generation"
    )
    return s


def _area_total_stars(s: dict, area_id: int) -> int:
    total = 0
    for gid in s["rosters"][str(area_id)]:
        row = s["groups"].get(str(gid))
        if row is None:
            continue
        stage_bits: dict[int, list[int]] = {}
        for entry in row["star_info"]:
            stage_bits[entry["stage_id"]] = entry["star_list"]
        for bits in stage_bits.values():
            total += sum(bits)
    return total


def claim(state: dict, star: int) -> tuple[dict, list[dict[str, int]]]:
    """Claim a shared reward star tier satisfied by current area's total stars."""
    s = validate(state)
    clean_star = _pos_uint32(star, "claim-invalid-star", "star")
    area_id = s["area_id"]
    reward_map = AREA_REWARDS[area_id]
    if clean_star not in reward_map:
        raise _fail(
            "claim-invalid-star",
            f"star {clean_star} is not in area {area_id} reward table",
        )
    if clean_star in s["claimed"]:
        raise _fail(
            "claim-already-claimed",
            f"star {clean_star} already claimed in period {s['period_id']}",
        )
    total_stars = _area_total_stars(s, area_id)
    if total_stars < clean_star:
        raise _fail(
            "claim-insufficient-stars",
            f"area {area_id} total stars {total_stars} < required {clean_star}",
        )
    s["claimed"] = sorted([*s["claimed"], clean_star])
    s["generation"] = _uint64(
        s["generation"] + 1, "generation-overflow", "generation"
    )
    return s, deepcopy(reward_map[clean_star])


def advance(
    state: dict, period_id: int, daily_id: int, rosters: dict | None = None
) -> dict:
    """Advance daily/weekly watermarks monotonically without regressing on clock rollback."""
    s = validate(state)
    clean_period = _validate_period_id(period_id, "advance-invalid-period")
    clean_daily = _validate_daily_id(daily_id, clean_period, "advance-invalid-daily")
    clean_rosters = (
        _validate_rosters(rosters, "advance-invalid-rosters")
        if rosters is not None
        else None
    )

    cur_period = s["period_id"]
    cur_daily = s["daily_id"]

    if clean_period < cur_period:
        return s
    if clean_period == cur_period:
        if clean_daily <= cur_daily:
            return s
        s["daily_id"] = clean_daily
        s["use_times"] = 0
        return s

    if clean_rosters is None:
        raise _fail(
            "advance-missing-rosters",
            "new weekly period requires non-None rosters",
        )
    s["period_id"] = clean_period
    s["daily_id"] = clean_daily
    s["rosters"] = clean_rosters
    s["groups"] = _build_fresh_groups(clean_rosters)
    s["claimed"] = []
    s["use_times"] = 0
    s["generation"] = _uint64(
        s["generation"] + 1, "generation-overflow", "generation"
    )
    return s


__all__ = [
    "CONTRACT_DOCUMENT",
    "RULES_DOCUMENT",
    "RULES_SHA256",
    "STATE_VERSION",
    "WEEK_SECONDS",
    "UTC_PLUS_8",
    "validate",
    "initial",
    "adopt",
    "provider",
    "select",
    "team",
    "begin",
    "complete",
    "reset",
    "claim",
    "evaluate",
    "advance",
]
