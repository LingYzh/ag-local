"""Pure finite claims reducer for modern newbie (version 3 / 59011).

This reducer holds only compact finite progress/claim state, produces raw
configured rewards and permanent receipts without touching asset ownership, hero
duplicate conversion, servant UID reservation, wallet balances, paid recharge
rights, SQL storage, clocks, RNG, or live notification queues.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
from typing import Any
import uuid

from v5_server.business import h09_newbie_v3_data as data

STATE_VERSION = 1
UINT32_MAX = 0xFFFFFFFF
UINT64_MAX = 0xFFFFFFFFFFFFFFFF
MAX_STATE_BYTES = 65536

ORIGINS = frozenset({"fresh", "captured", "missing_legacy"})
ACTIONS = frozenset(
    {"activate", "claim_sign", "claim_level", "claim_progress", "graduate"}
)

STATE_KEYS = frozenset(
    {
        "version",
        "save_id",
        "revision",
        "last_time",
        "newbie_version",
        "trigger_time",
        "completed_time",
        "phase_floor",
        "sign_times",
        "last_sign_time",
        "claimed_levels",
        "claimed_points",
        "origin",
    }
)

EFFECT_KEYS = frozenset(
    {
        "action",
        "changed",
        "rewards",
        "sign_receipts",
        "level_receipts",
        "point_receipts",
        "response",
    }
)

PROVIDER_REQUIRED_KEYS = frozenset({"completed_time", "max_phase", "version_id"})
PROVIDER_OPTIONAL_KEYS = frozenset(
    {"trigger_time", "newbie_sign", "newbie_level_reward", "got_pt_id_list"}
)
PROVIDER_KEYS = PROVIDER_REQUIRED_KEYS | PROVIDER_OPTIONAL_KEYS
SIGN_BLOCK_KEYS = frozenset({"now_sign_times", "last_sign_timestamp"})
LEVEL_BLOCK_KEYS = frozenset({"received_level_list"})

_UUID4_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
)


def _fail(code: str) -> None:
    raise ValueError(f"newbie-v3-{code}")


def _check_basic_tree(
    value: Any,
    *,
    label: str,
    max_bytes: int = MAX_STATE_BYTES,
    allow_tuples: bool = False,
) -> None:
    active: set[int] = set()
    seq_types: tuple[type, ...] = (list, tuple) if allow_tuples else (list,)

    def walk(node: Any, depth: int) -> None:
        if depth > 64:
            _fail(f"{label}-depth-exceeded")
        typ = type(node)
        if typ in (type(None), bool, int, str):
            return
        if typ not in (*seq_types, dict):
            _fail(f"{label}-invalid-type")
        ident = id(node)
        if ident in active:
            _fail(f"{label}-cycle")
        active.add(ident)
        try:
            if typ in seq_types:
                for item in node:
                    walk(item, depth + 1)
            else:
                for key, item in node.items():
                    if type(key) is not str:
                        _fail(f"{label}-non-str-key")
                    walk(item, depth + 1)
        finally:
            active.remove(ident)

    walk(value, 0)
    encoded = json.dumps(
        value,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("ascii")
    if len(encoded) > max_bytes:
        _fail(f"{label}-size-exceeded")


def _require_strict_int(value: Any, label: str) -> int:
    if type(value) is not int:
        _fail(f"{label}-must-be-int")
    return value


def _require_uint32(value: Any, label: str) -> int:
    clean = _require_strict_int(value, label)
    if clean < 0 or clean > UINT32_MAX:
        _fail(f"{label}-out-of-uint32-range")
    return clean


def _require_pos_uint32(value: Any, label: str) -> int:
    clean = _require_strict_int(value, label)
    if clean <= 0 or clean > UINT32_MAX:
        _fail(f"{label}-must-be-positive-uint32")
    return clean


def _require_uint64(value: Any, label: str) -> int:
    clean = _require_strict_int(value, label)
    if clean < 0 or clean > UINT64_MAX:
        _fail(f"{label}-out-of-uint64-range")
    return clean


def _require_uuid4(value: Any, label: str) -> str:
    if type(value) is not str or not _UUID4_RE.fullmatch(value):
        _fail(f"{label}-must-be-canonical-uuid4")
    parsed = uuid.UUID(value)
    if parsed.version != 4 or str(parsed) != value:
        _fail(f"{label}-must-be-canonical-uuid4")
    return value


def _require_strict_ascending_subset(
    values: Any,
    allowed_set: frozenset[int],
    label: str,
    *,
    allow_types: tuple[type, ...] = (list, tuple),
) -> list[int]:
    if type(values) not in allow_types:
        _fail(f"{label}-invalid-container")
    out: list[int] = []
    prev: int | None = None
    for idx, raw_item in enumerate(values):
        item = _require_strict_int(raw_item, f"{label}[{idx}]")
        if item not in allowed_set:
            _fail(f"{label}-unknown-id:{item}")
        if prev is not None and item <= prev:
            _fail(f"{label}-not-strictly-ascending:{item}")
        out.append(item)
        prev = item
    return out


def _require_unique_subset_list(
    values: Any,
    allowed_set: frozenset[int],
    label: str,
) -> list[int]:
    if type(values) is not list:
        _fail(f"{label}-must-be-list")
    seen: set[int] = set()
    for idx, raw_item in enumerate(values):
        item = _require_strict_int(raw_item, f"{label}[{idx}]")
        if item not in allowed_set:
            _fail(f"{label}-unknown-id:{item}")
        if item in seen:
            _fail(f"{label}-duplicate-id:{item}")
        seen.add(item)
    return sorted(seen)


def _canonical_sha256(obj: Any) -> str:
    encoded = json.dumps(
        obj,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


RULES_DOCUMENT = {
    "state_version": STATE_VERSION,
    "newbie_version": data.NEWBIE_VERSION,
    "unlock_stage_id": data.UNLOCK_STAGE_ID,
    "local_completion_policy": data.LOCAL_COMPLETION_POLICY,
    "noob_end_ts": data.NOOB_END_TS,
    "day_boundary": "utc+8_05_00_(ts+10800)//86400",
    "max_state_bytes": MAX_STATE_BYTES,
    "state_keys": sorted(STATE_KEYS),
    "effect_keys": sorted(EFFECT_KEYS),
    "origins": sorted(ORIGINS),
    "actions": sorted(ACTIONS),
    "provider_required_keys": sorted(PROVIDER_REQUIRED_KEYS),
    "provider_optional_keys": sorted(PROVIDER_OPTIONAL_KEYS),
    "sign_slots": data.SIGN_COUNT,
    "level_tiers": list(data.LEVEL_TIERS),
    "progress_tiers": list(data.PROGRESS_TIER_IDS),
    "main_task_count": len(data.MAIN_TASK_IDS),
    "curriculum_task_count": len(data.CURRICULUM_TASK_IDS),
    "offer_task_count_excluded": len(data.OFFER_TASK_IDS),
    "data_sha256": data.DATA_SHA256,
}
RULES_SHA256 = _canonical_sha256(RULES_DOCUMENT)


def day(ts: int) -> int:
    """Return game day index resetting at UTC+8 05:00."""
    clean_ts = _require_uint32(ts, "ts")
    return (clean_ts + data.DAY_OFFSET_SECONDS) // data.SECONDS_PER_DAY


def _phase_for_clean_state(clean: dict[str, Any], clean_now: int) -> int:
    trigger_time = clean["trigger_time"]
    phase_floor = clean["phase_floor"]
    if trigger_time == 0 or clean_now < trigger_time:
        return phase_floor
    day_offset = day(clean_now) - day(trigger_time) + 1
    derived = max(data.MIN_PHASE, min(data.MAX_PHASE, day_offset))
    return max(phase_floor, derived)


def _is_active_clean(clean: dict[str, Any], clean_now: int) -> bool:
    if clean["origin"] == "missing_legacy":
        return False
    trigger_time = clean["trigger_time"]
    return trigger_time > 0 and trigger_time <= clean_now < clean["completed_time"]


def phase_for_now(state: dict[str, Any], now: int) -> int:
    """Compute effective phase within 1..7 respecting captured floor."""
    clean = validate(state)
    clean_now = _require_uint32(now, "now")
    return _phase_for_clean_state(clean, clean_now)


def is_active(state: dict[str, Any], now: int) -> bool:
    """Return True iff state is fresh/captured and trigger <= now < completed_time."""
    clean = validate(state)
    clean_now = _require_uint32(now, "now")
    return _is_active_clean(clean, clean_now)


def validate(state: Any) -> dict[str, Any]:
    """Validate finite invariants and return a detached canonical state copy."""
    _check_basic_tree(state, label="state", max_bytes=MAX_STATE_BYTES)
    if type(state) is not dict or set(state.keys()) != STATE_KEYS:
        _fail("state-keys-invalid")

    version = _require_strict_int(state["version"], "version")
    if version != STATE_VERSION:
        _fail(f"version-invalid:{version}")

    save_id = _require_uuid4(state["save_id"], "save_id")
    revision = _require_uint64(state["revision"], "revision")
    last_time = _require_uint32(state["last_time"], "last_time")

    newbie_version = _require_strict_int(state["newbie_version"], "newbie_version")
    if newbie_version != data.NEWBIE_VERSION:
        _fail(f"newbie_version-invalid:{newbie_version}")

    trigger_time = _require_uint32(state["trigger_time"], "trigger_time")
    completed_time = _require_uint32(state["completed_time"], "completed_time")

    phase_floor = _require_strict_int(state["phase_floor"], "phase_floor")
    if phase_floor < data.MIN_PHASE or phase_floor > data.MAX_PHASE:
        _fail(f"phase_floor-out-of-range:{phase_floor}")

    origin = state["origin"]
    if type(origin) is not str or origin not in ORIGINS:
        _fail(f"origin-invalid:{origin}")

    raw_sign_times = state["sign_times"]
    raw_last_sign = state["last_sign_time"]
    if (raw_sign_times is None) != (raw_last_sign is None):
        _fail("sign-fields-partial-none")
    if raw_sign_times is not None:
        sign_times = _require_strict_int(raw_sign_times, "sign_times")
        if sign_times < 0 or sign_times > data.SIGN_COUNT:
            _fail(f"sign_times-out-of-range:{sign_times}")
        last_sign_time = _require_uint32(raw_last_sign, "last_sign_time")
        if sign_times == 0 and last_sign_time != 0:
            _fail("zero-sign-with-nonzero-timestamp")
        if last_sign_time > last_time:
            _fail("last_sign_time-exceeds-last_time")
    else:
        sign_times = None
        last_sign_time = None

    raw_levels = state["claimed_levels"]
    if raw_levels is None:
        claimed_levels: list[int] | None = None
    else:
        claimed_levels = _require_strict_ascending_subset(
            raw_levels, data.LEVEL_TIER_SET, "claimed_levels", allow_types=(list,)
        )

    raw_points = state["claimed_points"]
    if raw_points is None:
        claimed_points: list[int] | None = None
    else:
        claimed_points = _require_strict_ascending_subset(
            raw_points, data.PROGRESS_TIER_ID_SET, "claimed_points", allow_types=(list,)
        )

    if origin == "missing_legacy":
        if trigger_time != 0 or completed_time != 0 or phase_floor != 1:
            _fail("missing_legacy-nonzero-lifecycle")
        if (
            sign_times is not None
            or last_sign_time is not None
            or claimed_levels is not None
            or claimed_points is not None
        ):
            _fail("missing_legacy-non-none-history")
    elif origin == "fresh":
        if phase_floor != 1:
            _fail("fresh-phase_floor-must-be-1")
        if (
            sign_times is None
            or last_sign_time is None
            or claimed_levels is None
            or claimed_points is None
        ):
            _fail("fresh-unknown-fields-forbidden")
        if trigger_time == 0:
            if (
                completed_time != 0
                or sign_times != 0
                or last_sign_time != 0
                or claimed_levels
                or claimed_points
            ):
                _fail("fresh-dormant-contains-claims-or-deadline")
        else:
            if last_time < trigger_time:
                _fail("fresh-last_time-below-trigger_time")
            if trigger_time >= data.NOOB_END_TS:
                _fail("fresh-trigger-not-below-deadline")
            if completed_time < trigger_time or completed_time > data.NOOB_END_TS:
                _fail("fresh-completed_time-out-of-bounds")
            if sign_times > 0 and last_sign_time < trigger_time:
                _fail("fresh-sign-before-trigger")
            if sign_times > 0 and last_sign_time == 0:
                _fail("fresh-nonzero-sign-with-zero-timestamp")
    elif origin == "captured":
        if claimed_points is None:
            _fail("captured-claimed_points-must-be-list")

    clean = {
        "version": version,
        "save_id": save_id,
        "revision": revision,
        "last_time": last_time,
        "newbie_version": newbie_version,
        "trigger_time": trigger_time,
        "completed_time": completed_time,
        "phase_floor": phase_floor,
        "sign_times": sign_times,
        "last_sign_time": last_sign_time,
        "claimed_levels": claimed_levels,
        "claimed_points": claimed_points,
        "origin": origin,
    }
    _check_basic_tree(clean, label="state", max_bytes=MAX_STATE_BYTES)
    return copy.deepcopy(clean)


def init(
    save_id: str,
    now: int,
    *,
    provider: dict[str, Any] | None = None,
    fresh: bool = False,
) -> dict[str, Any]:
    """Construct validated initial state from fresh empty/dormant or 59011 provider."""
    clean_save_id = _require_uuid4(save_id, "save_id")
    clean_now = _require_uint32(now, "now")
    if type(fresh) is not bool:
        _fail("fresh-must-be-bool")

    if provider is None:
        if fresh:
            return validate(
                {
                    "version": STATE_VERSION,
                    "save_id": clean_save_id,
                    "revision": 0,
                    "last_time": clean_now,
                    "newbie_version": data.NEWBIE_VERSION,
                    "trigger_time": 0,
                    "completed_time": 0,
                    "phase_floor": 1,
                    "sign_times": 0,
                    "last_sign_time": 0,
                    "claimed_levels": [],
                    "claimed_points": [],
                    "origin": "fresh",
                }
            )
        return validate(
            {
                "version": STATE_VERSION,
                "save_id": clean_save_id,
                "revision": 0,
                "last_time": clean_now,
                "newbie_version": data.NEWBIE_VERSION,
                "trigger_time": 0,
                "completed_time": 0,
                "phase_floor": 1,
                "sign_times": None,
                "last_sign_time": None,
                "claimed_levels": None,
                "claimed_points": None,
                "origin": "missing_legacy",
            }
        )

    _check_basic_tree(provider, label="provider", max_bytes=MAX_STATE_BYTES)
    if type(provider) is not dict:
        _fail("provider-must-be-dict")
    keys = set(provider.keys())
    if not (PROVIDER_REQUIRED_KEYS <= keys <= PROVIDER_KEYS):
        _fail("provider-keys-invalid")

    version_id = _require_strict_int(provider["version_id"], "provider.version_id")
    if version_id != data.NEWBIE_VERSION:
        _fail(f"provider-unsupported-version:{version_id}")

    completed_time = _require_uint32(
        provider["completed_time"], "provider.completed_time"
    )
    raw_max_phase = _require_strict_int(provider["max_phase"], "provider.max_phase")
    if raw_max_phase < 0 or raw_max_phase > data.MAX_PHASE:
        _fail(f"provider-max_phase-out-of-range:{raw_max_phase}")

    trigger_time = (
        _require_uint32(provider["trigger_time"], "provider.trigger_time")
        if "trigger_time" in provider
        else 0
    )

    if "newbie_sign" in provider:
        raw_sign = provider["newbie_sign"]
        if type(raw_sign) is not dict or set(raw_sign.keys()) != SIGN_BLOCK_KEYS:
            _fail("provider-newbie_sign-invalid")
        sign_times = _require_strict_int(
            raw_sign["now_sign_times"], "provider.newbie_sign.now_sign_times"
        )
        if sign_times < 0 or sign_times > data.SIGN_COUNT:
            _fail(f"provider-sign_times-out-of-range:{sign_times}")
        last_sign_time = _require_uint32(
            raw_sign["last_sign_timestamp"], "provider.newbie_sign.last_sign_timestamp"
        )
        if sign_times == 0 and last_sign_time != 0:
            _fail("provider-zero-sign-with-nonzero-timestamp")
    else:
        sign_times = None
        last_sign_time = None

    if "newbie_level_reward" in provider:
        raw_lvl = provider["newbie_level_reward"]
        if type(raw_lvl) is not dict or not (set(raw_lvl.keys()) <= LEVEL_BLOCK_KEYS):
            _fail("provider-newbie_level_reward-invalid")
        if "received_level_list" in raw_lvl:
            claimed_levels: list[int] | None = _require_unique_subset_list(
                raw_lvl["received_level_list"],
                data.LEVEL_TIER_SET,
                "provider.newbie_level_reward.received_level_list",
            )
        else:
            claimed_levels = []
    else:
        claimed_levels = None

    if "got_pt_id_list" in provider:
        claimed_points = _require_unique_subset_list(
            provider["got_pt_id_list"],
            data.PROGRESS_TIER_ID_SET,
            "provider.got_pt_id_list",
        )
    else:
        claimed_points = []

    if fresh:
        if (
            trigger_time != 0
            or completed_time != 0
            or raw_max_phase != 1
            or sign_times != 0
            or last_sign_time != 0
            or claimed_levels != []
            or claimed_points != []
        ):
            _fail("fresh-provider-not-dormant-phase1-unclaimed")
        return validate(
            {
                "version": STATE_VERSION,
                "save_id": clean_save_id,
                "revision": 0,
                "last_time": clean_now,
                "newbie_version": data.NEWBIE_VERSION,
                "trigger_time": 0,
                "completed_time": 0,
                "phase_floor": 1,
                "sign_times": 0,
                "last_sign_time": 0,
                "claimed_levels": [],
                "claimed_points": [],
                "origin": "fresh",
            }
        )

    phase_floor = 1 if raw_max_phase == 0 else raw_max_phase
    watermark = clean_now
    if last_sign_time is not None and last_sign_time > watermark:
        watermark = last_sign_time

    return validate(
        {
            "version": STATE_VERSION,
            "save_id": clean_save_id,
            "revision": 0,
            "last_time": watermark,
            "newbie_version": data.NEWBIE_VERSION,
            "trigger_time": trigger_time,
            "completed_time": completed_time,
            "phase_floor": phase_floor,
            "sign_times": sign_times,
            "last_sign_time": last_sign_time,
            "claimed_levels": claimed_levels,
            "claimed_points": claimed_points,
            "origin": "captured",
        }
    )


def render(state: dict[str, Any], now: int) -> dict[str, Any] | None:
    """Project owned 59011 fields with derived max_phase, or None for missing_legacy."""
    clean = validate(state)
    clean_now = _require_uint32(now, "now")
    if clean_now < clean["last_time"]:
        _fail("render-now-below-last_time")

    if clean["origin"] == "missing_legacy":
        return None

    rendered: dict[str, Any] = {
        "completed_time": clean["completed_time"],
        "trigger_time": clean["trigger_time"],
        "max_phase": _phase_for_clean_state(clean, clean_now),
        "got_pt_id_list": list(clean["claimed_points"] or []),
        "version_id": data.NEWBIE_VERSION,
    }
    if clean["sign_times"] is not None:
        rendered["newbie_sign"] = {
            "now_sign_times": clean["sign_times"],
            "last_sign_timestamp": clean["last_sign_time"],
        }
    if clean["claimed_levels"] is not None:
        rendered["newbie_level_reward"] = {
            "received_level_list": list(clean["claimed_levels"]),
        }
    _check_basic_tree(rendered, label="render", max_bytes=MAX_STATE_BYTES)
    return rendered


def _make_effect(
    *,
    action: str,
    changed: bool,
    rewards: list[dict[str, int]] | None = None,
    sign_receipts: list[int] | None = None,
    level_receipts: list[int] | None = None,
    point_receipts: list[int] | None = None,
    response: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if action not in ACTIONS:
        _fail(f"effect-unknown-action:{action}")
    if type(changed) is not bool:
        _fail("effect-changed-must-be-bool")
    effect = {
        "action": action,
        "changed": changed,
        "rewards": [] if rewards is None else copy.deepcopy(rewards),
        "sign_receipts": [] if sign_receipts is None else list(sign_receipts),
        "level_receipts": [] if level_receipts is None else list(level_receipts),
        "point_receipts": [] if point_receipts is None else list(point_receipts),
        "response": None if response is None else copy.deepcopy(response),
    }
    _check_basic_tree(effect, label="effect", max_bytes=MAX_STATE_BYTES)
    return effect


def _require_transition_now(clean: dict[str, Any], now: Any) -> int:
    clean_now = _require_pos_uint32(now, "now")
    if clean_now < clean["last_time"]:
        _fail("now-below-last_time")
    return clean_now


def _require_next_revision(clean: dict[str, Any]) -> int:
    if clean["revision"] >= UINT64_MAX:
        _fail("revision-uint64-overflow")
    return clean["revision"] + 1


def activate(
    state: dict[str, Any], stage_id: int, now: int
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Server-only accepted-fact activation after stage 1030007 clear."""
    clean = validate(state)
    clean_stage = _require_pos_uint32(stage_id, "stage_id")
    if clean_stage != data.UNLOCK_STAGE_ID:
        _fail(f"activate-unexpected-stage:{clean_stage}")
    if clean["origin"] != "fresh":
        _fail(f"activate-disallowed-origin:{clean['origin']}")

    clean_now = _require_transition_now(clean, now)
    if clean_now >= data.NOOB_END_TS:
        _fail("activate-now-not-below-deadline")

    if clean["trigger_time"] > 0:
        return copy.deepcopy(clean), _make_effect(action="activate", changed=False)

    next_rev = _require_next_revision(clean)
    new_state = copy.deepcopy(clean)
    new_state["trigger_time"] = clean_now
    new_state["completed_time"] = data.NOOB_END_TS
    new_state["last_time"] = clean_now
    new_state["revision"] = next_rev
    return validate(new_state), _make_effect(action="activate", changed=True)


def claim_sign(
    state: dict[str, Any],
    now: int,
    *,
    receipt_signs: tuple[int, ...] | list[int] = (),
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Claim next sequential newbie daily sign slot (1..14), no missed-day backfill."""
    clean = validate(state)
    clean_now = _require_transition_now(clean, now)
    receipts = _require_strict_ascending_subset(
        receipt_signs, set(data.SIGN_SLOT_NUMBERS), "receipt_signs"
    )

    if clean["origin"] == "missing_legacy":
        _fail("claim_sign-missing-legacy")
    if not _is_active_clean(clean, clean_now):
        _fail("claim_sign-not-active")
    if clean["sign_times"] is None or clean["last_sign_time"] is None:
        _fail("claim_sign-unknown-sign-history")
    if clean["sign_times"] > 0 and clean["last_sign_time"] == 0:
        _fail("claim_sign-unknown-last-sign-day")

    next_slot = clean["sign_times"] + 1
    if next_slot > data.SIGN_COUNT:
        _fail("claim_sign-all-slots-claimed")
    if next_slot in receipts:
        _fail(f"claim_sign-receipt-already-indexed:{next_slot}")
    if clean["last_sign_time"] > 0 and day(clean["last_sign_time"]) >= day(clean_now):
        _fail("claim_sign-already-signed-today")

    next_rev = _require_next_revision(clean)
    rewards = data.get_sign_reward(next_slot)

    new_state = copy.deepcopy(clean)
    new_state["sign_times"] = next_slot
    new_state["last_sign_time"] = clean_now
    new_state["last_time"] = clean_now
    new_state["revision"] = next_rev

    effect = _make_effect(
        action="claim_sign",
        changed=True,
        rewards=rewards,
        sign_receipts=[next_slot],
        response={"result": 0, "reward_list": rewards},
    )
    return validate(new_state), effect


def claim_level(
    state: dict[str, Any],
    level: int,
    user_level: int,
    now: int,
    *,
    receipt_levels: tuple[int, ...] | list[int] = (),
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Claim one configured level milestone while activity completed_time window is active."""
    clean = validate(state)
    clean_level = _require_strict_int(level, "level")
    if clean_level not in data.LEVEL_TIER_SET:
        _fail(f"claim_level-unknown-level:{clean_level}")
    clean_user_level = _require_uint32(user_level, "user_level")
    clean_now = _require_transition_now(clean, now)
    receipts = _require_strict_ascending_subset(
        receipt_levels, data.LEVEL_TIER_SET, "receipt_levels"
    )

    if clean["origin"] == "missing_legacy":
        _fail("claim_level-missing-legacy")
    if not _is_active_clean(clean, clean_now):
        _fail("claim_level-not-active")
    if clean["claimed_levels"] is None:
        _fail("claim_level-unknown-level-history")
    if clean_user_level < clean_level:
        _fail(f"claim_level-insufficient-user-level:{clean_user_level}<{clean_level}")
    if clean_level in clean["claimed_levels"]:
        _fail(f"claim_level-duplicate-state:{clean_level}")
    if clean_level in receipts:
        _fail(f"claim_level-duplicate-receipt:{clean_level}")

    next_rev = _require_next_revision(clean)
    rewards = data.get_level_reward(clean_level, strict=True)
    assert rewards is not None

    new_state = copy.deepcopy(clean)
    new_state["claimed_levels"] = sorted([*clean["claimed_levels"], clean_level])
    new_state["last_time"] = clean_now
    new_state["revision"] = next_rev

    effect = _make_effect(
        action="claim_level",
        changed=True,
        rewards=rewards,
        level_receipts=[clean_level],
        response={"result": 0, "reward_list": rewards},
    )
    return validate(new_state), effect


def claim_progress(
    state: dict[str, Any],
    tier_id: int,
    main_claimed_ids: list[int] | tuple[int, ...],
    now: int,
    *,
    receipt_points: tuple[int, ...] | list[int] = (),
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Claim one 1-based main task progress reward tier (1..7)."""
    clean = validate(state)
    clean_tier = _require_strict_int(tier_id, "tier_id")
    if clean_tier not in data.PROGRESS_TIER_ID_SET:
        _fail(f"claim_progress-unknown-tier:{clean_tier}")
    clean_main_ids = _require_strict_ascending_subset(
        main_claimed_ids, data.MAIN_TASK_ID_SET, "main_claimed_ids"
    )
    clean_now = _require_transition_now(clean, now)
    receipts = _require_strict_ascending_subset(
        receipt_points, data.PROGRESS_TIER_ID_SET, "receipt_points"
    )

    if clean["origin"] == "missing_legacy":
        _fail("claim_progress-missing-legacy")
    if not _is_active_clean(clean, clean_now):
        _fail("claim_progress-not-active")
    if clean["claimed_points"] is None:
        _fail("claim_progress-unknown-point-history")
    if clean_tier in clean["claimed_points"]:
        _fail(f"claim_progress-duplicate-state:{clean_tier}")
    if clean_tier in receipts:
        _fail(f"claim_progress-duplicate-receipt:{clean_tier}")

    tier = data.get_progress_tier(clean_tier, strict=True)
    assert tier is not None
    if len(clean_main_ids) < tier["threshold"]:
        _fail(
            f"claim_progress-insufficient-claimed-tasks:{len(clean_main_ids)}<{tier['threshold']}"
        )

    next_rev = _require_next_revision(clean)
    rewards = tier["rewards"]

    new_state = copy.deepcopy(clean)
    new_state["claimed_points"] = sorted([*clean["claimed_points"], clean_tier])
    new_state["last_time"] = clean_now
    new_state["revision"] = next_rev

    effect = _make_effect(
        action="claim_progress",
        changed=True,
        rewards=rewards,
        point_receipts=[clean_tier],
        response={"result": 0, "reward_list": rewards},
    )
    return validate(new_state), effect


def graduate(
    state: dict[str, Any],
    completed_task_ids: list[int] | tuple[int, ...],
    now: int,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Close completed_time to now-1 iff active and all 315 curriculum IDs + all claims completed."""
    clean = validate(state)
    clean_tasks = _require_strict_ascending_subset(
        completed_task_ids, data.CURRICULUM_TASK_ID_SET, "completed_task_ids"
    )
    clean_now = _require_transition_now(clean, now)

    if not _is_active_clean(clean, clean_now):
        return copy.deepcopy(clean), _make_effect(action="graduate", changed=False)

    all_curriculum_done = len(clean_tasks) == len(data.CURRICULUM_TASK_IDS)
    all_signs_done = clean["sign_times"] == data.SIGN_COUNT
    all_levels_done = (
        clean["claimed_levels"] is not None
        and len(clean["claimed_levels"]) == len(data.LEVEL_TIERS)
    )
    all_points_done = (
        clean["claimed_points"] is not None
        and len(clean["claimed_points"]) == len(data.PROGRESS_TIERS)
    )

    if not (
        all_curriculum_done and all_signs_done and all_levels_done and all_points_done
    ):
        return copy.deepcopy(clean), _make_effect(action="graduate", changed=False)

    if clean_now <= clean["trigger_time"]:
        _fail("graduate-now-must-exceed-trigger")

    next_rev = _require_next_revision(clean)
    new_state = copy.deepcopy(clean)
    new_state["completed_time"] = clean_now - 1
    new_state["last_time"] = clean_now
    new_state["revision"] = next_rev

    return validate(new_state), _make_effect(action="graduate", changed=True)


__all__ = [
    "ACTIONS",
    "EFFECT_KEYS",
    "LEVEL_BLOCK_KEYS",
    "MAX_STATE_BYTES",
    "ORIGINS",
    "PROVIDER_KEYS",
    "PROVIDER_OPTIONAL_KEYS",
    "PROVIDER_REQUIRED_KEYS",
    "RULES_DOCUMENT",
    "RULES_SHA256",
    "SIGN_BLOCK_KEYS",
    "STATE_KEYS",
    "STATE_VERSION",
    "UINT32_MAX",
    "UINT64_MAX",
    "activate",
    "claim_level",
    "claim_progress",
    "claim_sign",
    "day",
    "graduate",
    "init",
    "is_active",
    "phase_for_now",
    "render",
    "validate",
]
