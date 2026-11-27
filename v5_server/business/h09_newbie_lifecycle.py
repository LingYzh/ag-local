"""Pure legacy 59001 v1 newbie activation overlay and contract rules."""

from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json

from v5_server.business import (
    h08_newbie_level_reward_rules,
    h09_newbie_sign,
    h09_newbie_task_data,
)

MAX_UINT32 = 0xFFFFFFFF
_MAX_RECEIVED_LEVELS = 256
_ACTIVE_COMPLETION_STATES = frozenset((0, 1))

_RECHARGE_BRANCH_SCHEMAS = {
    "first_recharge_reward": (
        ("first_gear_recharge_reward", "now_sign_times", "last_sign_timestamp"),
        ("second_gear_recharge_flag", "is_new_recharge_6", "is_new_recharge_18"),
    ),
    "first_monthly_card_reward": (
        ("sign_times",),
        (
            "flag",
            "role_reward_flag",
            "sign_reward_flag",
            "is_new_tag_role_reward",
            "is_new_tag_sign_reward",
        ),
    ),
    "first_battlepass_reward": (
        ("first_battlepass_reward",),
        ("is_new_battlepass_reward",),
    ),
}

RULES_DOCUMENT = {
    "feature": "legacy_59001_v1_activation",
    "provider_command": 59001,
    "schema_family": "legacy_v1_59001_only",
    "modern_59011_emitted": False,
    "native_catalog_data_sha": h09_newbie_task_data.DATA_SHA,
    "native_catalog_bundle_sha256": h09_newbie_task_data.SOURCE_BUNDLE_SHA256,
    "native_catalog_source_pins": {
        entry["asset_name"]: {
            "raw_sha256": entry["raw_sha256"],
            "trace_sha256": entry["trace_sha256"],
        }
        for entry in h09_newbie_task_data.SOURCE_PINS
    },
    "level_reward_schema_sha256": h08_newbie_level_reward_rules.SCHEMA_SHA256,
    "level_reward_rules_sha256": h08_newbie_level_reward_rules.RULES_SHA256,
    "newbie_sign_rules_sha256": h09_newbie_sign.RULES_SHA256,
    "durable_anchor_source": "TaskProjector.anchor_only",
    "secondary_counters_or_projector_fields": False,
    "time_or_clock_or_sql_or_history_reads": False,
    "non_fresh_policy": "never backfill trigger_time on non-fresh accounts; only preserve and validate",
    "fresh_activation_policy": (
        "when fresh is True and anchor is a persisted positive uint32, set trigger_time=anchor "
        "only if trigger_time is absent or int 0 and is_completed in {0, 1}"
    ),
    "missing_anchor_policy": "do not guess or derive trigger_time from server now or seed creation time when anchor is None",
    "existing_trigger_policy": "preserve any existing positive uint32 trigger_time verbatim even when 60-day window has expired",
    "completed_or_closed_policy": "do not activate when is_completed >= 2; preserve sibling claimed/recharge/sign state untouched",
    "ownership_boundary": (
        "read-only derived activation overlay for candidate role and persisted anchor render; "
        "claim/paid/sign/graduation mutations remain with their respective owners"
    ),
    "qualification_window_days": h08_newbie_level_reward_rules.NEWBIE_WINDOW_DAYS,
    "qualification_window_seconds": h08_newbie_level_reward_rules.NEWBIE_WINDOW_SECONDS,
    "deferred_scopes": [
        "task_phase_course_unlock_pending_TaskTools_evidence",
        "59002_and_sign_and_60_day_qualification_semantics_unchanged",
        "59011_cumulative_rewards_not_invented",
    ],
}
RULES_SHA256 = sha256(
    json.dumps(RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
).hexdigest()


def _require_uint32(value: object, label: str) -> int:
    if type(value) is not int or value < 0 or value > MAX_UINT32:
        raise ValueError(f"newbie-activation-invalid-{label}")
    return value


def _require_positive_uint32(value: object, label: str) -> int:
    if type(value) is not int or value < 1 or value > MAX_UINT32:
        raise ValueError(f"newbie-activation-invalid-{label}")
    return value


def _require_bool(value: object, label: str) -> bool:
    if type(value) is not bool:
        raise ValueError(f"newbie-activation-invalid-{label}")
    return value


def _validate_newbie_sign(sign_state: object) -> None:
    if type(sign_state) is not dict:
        raise ValueError("newbie-activation-invalid-newbie-sign")
    _require_uint32(sign_state.get("now_sign_times"), "newbie-sign-now-sign-times")
    _require_uint32(sign_state.get("last_sign_timestamp"), "newbie-sign-last-sign-timestamp")


def _validate_newbie_level_reward(level_state: object) -> None:
    if type(level_state) is not dict:
        raise ValueError("newbie-activation-invalid-newbie-level-reward")
    if "received_level_list" not in level_state:
        return
    received = level_state["received_level_list"]
    if type(received) is not list or len(received) > _MAX_RECEIVED_LEVELS:
        raise ValueError("newbie-activation-invalid-received-level-list")
    for item in received:
        _require_uint32(item, "received-level-item")


def _validate_newbie_recharge_reward(recharge_state: object) -> None:
    if type(recharge_state) is not dict:
        raise ValueError("newbie-activation-invalid-newbie-recharge-reward")
    for branch_name, (uint_fields, bool_fields) in _RECHARGE_BRANCH_SCHEMAS.items():
        if branch_name not in recharge_state:
            continue
        branch = recharge_state[branch_name]
        if type(branch) is not dict:
            raise ValueError(f"newbie-activation-invalid-{branch_name}")
        for field in uint_fields:
            if field in branch:
                _require_uint32(branch[field], f"{branch_name}-{field}")
        for field in bool_fields:
            if field in branch:
                _require_bool(branch[field], f"{branch_name}-{field}")


def _validate_provider(provider: object) -> tuple[int, int | None]:
    if type(provider) is not dict:
        raise ValueError("newbie-activation-invalid-provider")
    is_completed = _require_uint32(provider.get("is_completed"), "is-completed")
    trigger_time: int | None = None
    if "trigger_time" in provider:
        trigger_time = _require_uint32(provider["trigger_time"], "trigger-time")
    if "newbie_sign" in provider:
        _validate_newbie_sign(provider["newbie_sign"])
    if "newbie_level_reward" in provider:
        _validate_newbie_level_reward(provider["newbie_level_reward"])
    if "newbie_recharge_reward" in provider:
        _validate_newbie_recharge_reward(provider["newbie_recharge_reward"])
    return is_completed, trigger_time


def activation_overlay(provider: dict, anchor: int | None, *, fresh: bool = False) -> dict:
    """Return a detached 59001 dict with legacy v1 trigger_time derived only from persisted anchor."""
    is_fresh = _require_bool(fresh, "fresh")
    if anchor is not None:
        anchor = _require_positive_uint32(anchor, "anchor")
    is_completed, trigger_time = _validate_provider(provider)
    result = deepcopy(provider)
    if (
        is_fresh
        and anchor is not None
        and is_completed in _ACTIVE_COMPLETION_STATES
        and (trigger_time is None or trigger_time == 0)
    ):
        result["trigger_time"] = anchor
    return result


__all__ = [
    "RULES_DOCUMENT",
    "RULES_SHA256",
    "activation_overlay",
]
