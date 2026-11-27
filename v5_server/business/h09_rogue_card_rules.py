"""Pinned PC/APC rules for RogueCard's server-owned lifecycle and tasks."""
from __future__ import annotations

from hashlib import sha256
import json

from .h09_rogue_card_data import (
    CFG, CONFIG_CANONICAL_SHA256, CONFIG_SOURCE_SHA256,
    TASK_CATALOG, TASK_CATALOG_BUNDLE_SHA256, TASK_CATALOG_SOURCE_SHA256,
    ACTIVITY_CONTENT_BUNDLE_SHA256, ACTIVITY_CONTENT_SOURCE_SHA256,
    ACTIVITY_CONTENT_VERSIONS, ROGUE_CARD_ACTIVITIES, ROGUE_CARD_FRESH_TASK_IDS,
    ROGUE_CARD_LOCAL_WINDOW,
)


ACTIVITY_ID = 4142701
PROVIDER_COMMAND = 89601
FRESH_POLICY_VERSION = 13
REPLAY_KEY = (PROVIDER_COMMAND, "rogue_card_v1")
TRANSACTION_KINDS = frozenset({"rogue_card_v1"})
RPC_SPECS = {}
NO_TASK_EFFECT = False
DEPENDENCY_PROVIDER_COMMANDS = ()
EXTRA_PROVIDER_COMMANDS = ()
RENDER_LAST = True
MAX_STATE_BYTES = 1024 * 1024
CONTEXT_KEY = -93

SCHEMA_SHA256 = "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0"
APC_CONFIG_SHA256 = CONFIG_SOURCE_SHA256
PC_BUNDLE_SHA256 = "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019"

if TASK_CATALOG_BUNDLE_SHA256 != PC_BUNDLE_SHA256:
    raise RuntimeError("rogue-card-task-bundle-mismatch")
_canonical_cfg = json.dumps(
    CFG, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False,
).encode("ascii")
if sha256(_canonical_cfg).hexdigest() != CONFIG_CANONICAL_SHA256:
    raise RuntimeError("rogue-card-python-config-mismatch")
if APC_CONFIG_SHA256 != "ac33c2d2e1fecbcdebbeb827471fa3ace5e378ca100aa5c66d47913b04101bf8":
    raise RuntimeError("rogue-card-source-config-hash-unreviewed")

TASKS = TASK_CATALOG
TASK_IDS = frozenset(TASKS)
STORY_TASK_IDS = frozenset(
    ident for ident, row in TASKS.items()
    if row["activity_id"] == ACTIVITY_ID and row["condition"] == 411008
)
PROGRESS_TASK_IDS = frozenset(
    ident for ident, row in TASKS.items() if 411009 <= row["condition"] <= 411018
)
CONDITIONS = frozenset(row["condition"] for row in TASKS.values())

if len(TASKS) != 37 or len(CONDITIONS) != 11 or len(STORY_TASK_IDS) != 7:
    raise RuntimeError("rogue-card-task-catalog-shape-unreviewed")


def fresh_policy_enabled(values):
    fresh = values.get(0) if type(values) is dict else None
    return (type(fresh) is dict and fresh.get("fresh_policy_version") == 10
            and values.get(-83) is True)


RULES_DOCUMENT = {
    "format": 3,
    "kind": "rogue_card_v1",
    "activity_id": ACTIVITY_ID,
    "provider_command": PROVIDER_COMMAND,
    "replay_key": list(REPLAY_KEY),
    "transaction_kinds": sorted(TRANSACTION_KINDS),
    "pc_bundle_sha256": PC_BUNDLE_SHA256,
    "schema_sha256": SCHEMA_SHA256,
    "apc_config_sha256": APC_CONFIG_SHA256,
    "apc_config_canonical_sha256": CONFIG_CANONICAL_SHA256,
    "activity_content_bundle_sha256": ACTIVITY_CONTENT_BUNDLE_SHA256,
    "activity_content_source_sha256": ACTIVITY_CONTENT_SOURCE_SHA256,
    "activity_content_versions": list(ACTIVITY_CONTENT_VERSIONS),
    "activity_tree": {str(ident): dict(row, children=list(row["children"]))
                       for ident, row in ROGUE_CARD_ACTIVITIES.items()},
    "fresh_activity_local_window": ROGUE_CARD_LOCAL_WINDOW,
    "fresh_v13_task_ids": sorted(ROGUE_CARD_FRESH_TASK_IDS),
    "pc_task_catalog_sha256": TASK_CATALOG_SOURCE_SHA256,
    "task_rows": len(TASKS),
    "task_conditions": sorted(CONDITIONS),
    "activity_task_ids": sorted(STORY_TASK_IDS),
    "save_contract": "save snapshot body is opaque except stage_id and challenge deck/difficulty binding; check_sum is accepted as an opaque string because its algorithm is not evidenced",
    "ownership": "mode state and task deltas are replayed through the same role transaction and dual task owner; each owner mutates only its private copy",
    "task_contract": "use the exact 37 PC AssignmentCfg rows; story condition 411008 matches additional_parameter thread IDs; conditions 411009-411018 use APC deck/difficulty win and settlement counter semantics, only for task rows already present and incomplete in the current task owner",
    "task_window": "progress only updates existing incomplete unexpired task-owner rows; fresh V13 creates only the 26 catalog rows under the verified activity tree; the other 11 catalog rows are never synthesized",
    "activity_schedule_gap": "ActivityContentCfg supplies the exact seven activity templates and children but no official start/stop schedule; fresh V13 uses the explicit local offline window (0, 0xffffffff), which is not claimed as official timing",
    "rewards": "task claims use the existing 28010 task transaction and SQL receipt owner; verified ItemCfg type-20 routes grant material 17009, type-26 profile route uses 32009, and type-8/type-21 permanent ownership uses the existing item/profile owners; unresolved item 30013 fails closed",
    "lifecycle": "story and challenge have independent battle leases, snapshots, rollback points and receipts; battle ids must match the active mode and are invalidated at settlement/interruption/restart",
    "legacy": "adopt and patch the existing 89601 provider without discarding unknown keys, nonempty collection/status arrays, or omitted optional repeated fields",
    "max_state_bytes": MAX_STATE_BYTES,
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


class RogueCardError(ValueError):
    def __init__(self, code: str):
        self.code = "rogue-card-" + code
        super().__init__(self.code)


def fail(code: str) -> None:
    raise RogueCardError(code)


def uint(value, label: str, *, positive: bool = False, maximum: int = 0xFFFFFFFF):
    if type(value) is not int or value < int(positive) or value > maximum:
        fail(label + "-invalid")
    return value


def require_save_id(value):
    if (type(value) is not str or len(value) != 36
            or value[8] != "-" or value[13] != "-" or value[18] != "-" or value[23] != "-"
            or any(ch not in "0123456789abcdef" for ch in value.replace("-", ""))):
        fail("save-id-invalid")
    return value


def canonical_bytes(value: dict) -> bytes:
    try:
        raw = json.dumps(value, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=True, allow_nan=False).encode("ascii")
    except (TypeError, ValueError, RecursionError):
        fail("state-invalid")
    if len(raw) > MAX_STATE_BYTES:
        fail("state-size")
    return raw


__all__ = [
    "CFG", "TASKS", "TASK_IDS", "STORY_TASK_IDS", "PROGRESS_TASK_IDS", "CONDITIONS",
    "ACTIVITY_ID", "PROVIDER_COMMAND", "FRESH_POLICY_VERSION", "fresh_policy_enabled",
    "REPLAY_KEY", "TRANSACTION_KINDS",
    "ROGUE_CARD_ACTIVITIES", "ROGUE_CARD_FRESH_TASK_IDS", "ROGUE_CARD_LOCAL_WINDOW",
    "RPC_SPECS", "NO_TASK_EFFECT", "DEPENDENCY_PROVIDER_COMMANDS", "EXTRA_PROVIDER_COMMANDS",
    "RENDER_LAST", "MAX_STATE_BYTES", "CONTEXT_KEY", "RULES_DOCUMENT", "RULES_SHA256",
    "RogueCardError", "fail", "uint", "require_save_id", "canonical_bytes",
]
