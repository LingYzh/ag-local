"""Local-PC graduation policy for modern newbie version 3.

The original claims reducer keeps its pinned 315-task graduation contract.
This wrapper preserves that behavior, then allows local offline graduation
after the 309 non-social curriculum tasks and the existing claim milestones
are complete. Callers must pass IDs whose task rows have actually been
claimed; readiness or progress alone is not a completed task claim.
"""
from __future__ import annotations

import copy
import hashlib
import json

from v5_server.business import h09_newbie_task_data as task_catalog
from v5_server.business import h09_newbie_v3 as claims
from v5_server.business import h09_newbie_v3_data as data

EXCLUDED_TASK_IDS = (160198, 172175, 172176, 172250, 172251, 172252)
_EXCLUDED_TASK_ID_SET = frozenset(EXCLUDED_TASK_IDS)
_EXCLUDED_NATIVE_CONDITIONS = (
    (160198, 903),
    (172175, 902),
    (172176, 902),
    (172250, 902),
    (172251, 902),
    (172252, 902),
)

REQUIRED_TASK_IDS = tuple(
    task_id
    for task_id in data.CURRICULUM_TASK_IDS
    if task_id not in _EXCLUDED_TASK_ID_SET
)
_REQUIRED_TASK_ID_SET = frozenset(REQUIRED_TASK_IDS)

_EXPECTED_CLAIMS_RULES_SHA256 = (
    "72a43fe4d983ec665b42784db8a90655a98fba48f52d54a98f379249db6dcc8f"
)
if claims.RULES_SHA256 != _EXPECTED_CLAIMS_RULES_SHA256:
    raise RuntimeError("newbie-v3-completion-original-claims-rules-drift")
if len(data.CURRICULUM_TASK_IDS) != 315 or len(REQUIRED_TASK_IDS) != 309:
    raise RuntimeError("newbie-v3-completion-curriculum-count-drift")
if not _EXCLUDED_TASK_ID_SET <= data.CURRICULUM_TASK_ID_SET:
    raise RuntimeError("newbie-v3-completion-excluded-task-not-in-curriculum")

for _task_id, _expected_condition in _EXCLUDED_NATIVE_CONDITIONS:
    _task_row = task_catalog.get_task(_task_id, strict=True)
    if _task_row["condition"] != _expected_condition:
        raise RuntimeError("newbie-v3-completion-native-condition-drift")

RULES_DOCUMENT = {
    "version": 1,
    "scope_policy": "local_pc_offline_guild_and_joint_operations_disabled",
    "data_sha256": data.DATA_SHA256,
    "task_catalog_sha256": task_catalog.DATA_SHA256,
    "claims_rules_sha256": claims.RULES_SHA256,
    "curriculum_task_count": len(data.CURRICULUM_TASK_IDS),
    "excluded_task_ids": list(EXCLUDED_TASK_IDS),
    "excluded_native_conditions": [
        [task_id, condition] for task_id, condition in _EXCLUDED_NATIVE_CONDITIONS
    ],
    "required_task_ids": list(REQUIRED_TASK_IDS),
    "required_task_count": len(REQUIRED_TASK_IDS),
    "offers_required_by_this_helper": False,
    "completed_task_ids_meaning": "actual_task_claims_not_readiness_or_progress",
    "graduation_claims": {
        "sign_count": data.SIGN_COUNT,
        "level_tiers": list(data.LEVEL_TIERS),
        "progress_tiers": list(data.PROGRESS_TIER_IDS),
    },
    "preserve_original_315_result": True,
    "state_transition": "completed_time=now-1;last_time=now;revision=revision+1",
    "effect_policy": "copy_original_noop_effect_and_set_changed_only",
    "rewards_and_receipts": "none",
    "task_rows_or_state_schema_modified": False,
}
RULES_SHA256 = hashlib.sha256(
    json.dumps(
        RULES_DOCUMENT,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("ascii")
).hexdigest()


def graduate(
    state: dict[str, object],
    completed_task_ids: list[int] | tuple[int, ...],
    now: int,
) -> tuple[dict[str, object], dict[str, object]]:
    """Graduate against real 309 task claims while preserving original checks.

    The original reducer validates the state, timestamp and strict ascending
    task-ID subset first. Its successful 315-task result is returned exactly
    as produced. The local policy only supplements an unchanged result when
    all 309 required IDs and all known claim milestones are already present.
    """
    original_state, original_effect = claims.graduate(
        state, completed_task_ids, now
    )
    if original_effect["changed"]:
        return original_state, original_effect

    task_id_set = frozenset(completed_task_ids)
    if not _REQUIRED_TASK_ID_SET <= task_id_set:
        return original_state, original_effect

    clean = claims.validate(original_state)
    if not claims.is_active(clean, now):
        return original_state, original_effect
    if now <= clean["trigger_time"]:
        return original_state, original_effect
    if clean["sign_times"] != data.SIGN_COUNT:
        return original_state, original_effect
    if clean["claimed_levels"] is None or len(clean["claimed_levels"]) != len(
        data.LEVEL_TIERS
    ):
        return original_state, original_effect
    if clean["claimed_points"] is None or len(clean["claimed_points"]) != len(
        data.PROGRESS_TIER_IDS
    ):
        return original_state, original_effect
    if clean["revision"] >= claims.UINT64_MAX:
        return original_state, original_effect

    new_state = copy.deepcopy(clean)
    new_state["completed_time"] = now - 1
    new_state["last_time"] = now
    new_state["revision"] = clean["revision"] + 1

    effect = copy.deepcopy(original_effect)
    effect["changed"] = True
    return claims.validate(new_state), effect


__all__ = [
    "EXCLUDED_TASK_IDS",
    "REQUIRED_TASK_IDS",
    "RULES_DOCUMENT",
    "RULES_SHA256",
    "graduate",
]
