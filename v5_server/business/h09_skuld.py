"""Pure current-state reducer for the Skuld activity (activity 321201)."""

from __future__ import annotations

import copy
import hashlib
import json
from typing import Any
import uuid

from v5_server.business import h09_skuld_data


ACTIVITY_ID: int = int(h09_skuld_data.CONTRACT["activity_id"])
VALID_ACTIVITY_IDS: frozenset[int] = frozenset((0, ACTIVITY_ID))
NEED_ITEM_ID: int = 76
STATE_VERSION: int = 1

INT32_MAX: int = 0x7FFFFFFF
UINT32_MAX: int = 0xFFFFFFFF
UINT64_MAX: int = 0xFFFFFFFFFFFFFFFF
BID_MAX_EXCLUSIVE: int = 1 << 52

NODE_TYPE_BATTLE: int = 1
NODE_TYPE_PUZZLE: int = 2
STORY_BATTLE_TAG: int = 2

OUTCOME_WIN: int = 1
OUTCOME_LOSS_OR_QUIT: int = 3
VALID_OUTCOMES: frozenset[int] = frozenset((OUTCOME_WIN, OUTCOME_LOSS_OR_QUIT))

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
        "missions",
        "marks",
        "claimed_points",
        "origin",
        "recent_report",
    )
)
IDENTITY_KEYS: frozenset[str] = frozenset(
    (
        "attempt",
        "node_id",
        "real_stage_id",
        "activity_id",
        "story",
        "bid",
        "hero_ids",
    )
)
REQUEST_KEYS: frozenset[str] = frozenset(
    ("dest", "activity_id", "story", "bid", "hero_ids")
)
REPORT_KEYS: frozenset[str] = frozenset(("outcome", "elapsed_ms"))
RECENT_REPORT_KEYS: frozenset[str] = frozenset(
    ("identity", "outcome", "elapsed_ms", "first_reward_status", "items")
)
REWARD_ITEM_KEYS: frozenset[str] = frozenset(("id", "num"))
EFFECT_KEYS: frozenset[str] = frozenset(
    (
        "action",
        "changed",
        "rewards",
        "first_receipts",
        "point_receipts",
        "new_archives",
        "response",
    )
)
PROVIDER_KEYS: frozenset[str] = frozenset(
    ("activity_id", "client_opt", "mission_list", "reward_list", "point")
)
PROVIDER_MISSION_KEYS: frozenset[str] = frozenset(("id", "times"))

DATA_SHA256: str = str(h09_skuld_data.DATA_SHA256)
DATA_SHA: str = DATA_SHA256


def _validate_catalog() -> tuple[
    dict[str, dict[str, Any]],
    dict[int, dict[str, Any]],
    frozenset[int],
    frozenset[int],
    frozenset[int],
    frozenset[int],
    dict[int, int],
    dict[int, tuple[int, ...]],
    frozenset[int],
    dict[int, tuple[int, ...]],
    dict[int, dict[str, Any]],
]:
    nodes: dict[str, dict[str, Any]] = {}
    nodes_by_int: dict[int, dict[str, Any]] = {}
    battle_node_ids: set[int] = set()
    story_node_ids: set[int] = set()
    normal_node_ids: set[int] = set()
    puzzle_node_ids: set[int] = set()
    story_resource_to_node: dict[int, int] = {}
    expected_heroes_by_battle: dict[int, tuple[int, ...]] = {}

    raw_nodes = h09_skuld_data.CONTRACT["nodes"]
    raw_battles = h09_skuld_data.CONTRACT["battles"]
    native_battles = h09_skuld_data.NATIVE_BATTLES

    for raw_key, row in raw_nodes.items():
        node_id = int(raw_key)
        if str(node_id) != str(raw_key):
            raise RuntimeError(f"non-canonical skuld node key: {raw_key!r}")
        node_type = int(row["type"])
        param = int(row["param"])
        pre_ids = tuple(int(p) for p in row["pre_id"])
        section = int(row["section"])
        reward = int(row["reward"])
        rewards: list[tuple[int, int]] = []
        seen_reward_items: set[int] = set()
        for pair in row["rewards"]:
            if len(pair) != 2:
                raise RuntimeError(f"invalid reward pair for node {node_id}: {pair!r}")
            item_id = int(pair[0])
            num = int(pair[1])
            if item_id <= 0 or num <= 0 or num > UINT32_MAX:
                raise RuntimeError(f"invalid reward values for node {node_id}: {pair!r}")
            if item_id in seen_reward_items:
                raise RuntimeError(f"duplicate reward item {item_id} on node {node_id}")
            seen_reward_items.add(item_id)
            rewards.append((item_id, num))

        entry_row = {
            "node_id": node_id,
            "type": node_type,
            "param": param,
            "pre_id": pre_ids,
            "section": section,
            "reward": reward,
            "rewards": tuple(rewards),
        }
        nodes[str(node_id)] = entry_row
        nodes_by_int[node_id] = entry_row

        if node_type == NODE_TYPE_BATTLE:
            battle_node_ids.add(node_id)
            battle_cfg = raw_battles.get(str(param))
            native_row = native_battles.get(param)
            if battle_cfg is None or native_row is None:
                raise RuntimeError(f"missing battle cfg for node {node_id}: {param}")
            tag = int(battle_cfg["tag"])
            if int(native_row["tag"]) != tag:
                raise RuntimeError(f"battle tag mismatch for {param}")
            raw_hero_list = native_row.get("hero_list", "")
            if tag == STORY_BATTLE_TAG:
                if param in story_resource_to_node:
                    raise RuntimeError(f"duplicate story resource mapping for {param}")
                if raw_hero_list not in ("", []):
                    raise RuntimeError(f"story battle {param} unexpectedly defines hero_list")
                story_node_ids.add(node_id)
                story_resource_to_node[param] = node_id
                expected_heroes_by_battle[param] = ()
            else:
                if not isinstance(raw_hero_list, list):
                    raise RuntimeError(f"normal battle {param} missing list hero_list")
                heroes: list[int] = []
                for hero_pair in raw_hero_list:
                    if not isinstance(hero_pair, list) or len(hero_pair) != 2:
                        raise RuntimeError(f"invalid hero_list pair on battle {param}: {hero_pair!r}")
                    hero_id = int(hero_pair[0])
                    std_id = int(hero_pair[1])
                    if hero_id != 0:
                        if std_id <= 0 or std_id > UINT32_MAX:
                            raise RuntimeError(f"invalid trial standard id on battle {param}: {hero_pair!r}")
                        heroes.append(std_id)
                if not heroes:
                    raise RuntimeError(f"normal battle {param} resolved empty hero_ids")
                normal_node_ids.add(node_id)
                expected_heroes_by_battle[param] = tuple(heroes)
        elif node_type == NODE_TYPE_PUZZLE:
            puzzle_node_ids.add(node_id)
        else:
            raise RuntimeError(f"unsupported skuld node type {node_type} for {node_id}")

    if len(nodes_by_int) != 36 or len(battle_node_ids) != 17 or len(puzzle_node_ids) != 19:
        raise RuntimeError(
            f"unexpected skuld catalog node counts: total={len(nodes_by_int)} "
            f"battle={len(battle_node_ids)} puzzle={len(puzzle_node_ids)}"
        )

    marks = frozenset(int(m) for m in h09_skuld_data.CONTRACT["marks"])
    if marks != frozenset(range(1, 11)):
        raise RuntimeError(f"unexpected skuld marks catalog: {sorted(marks)}")

    archives: dict[int, tuple[int, ...]] = {}
    for raw_aid, arch_row in h09_skuld_data.CONTRACT["archives"].items():
        aid = int(raw_aid)
        req_nodes = tuple(int(n) for n in arch_row["nodes"])
        for n in req_nodes:
            if n not in nodes_by_int:
                raise RuntimeError(f"archive {aid} references unknown node {n}")
        archives[aid] = req_nodes
    if len(archives) != 9:
        raise RuntimeError(f"unexpected skuld archive count: {len(archives)}")

    point_rewards: dict[int, dict[str, Any]] = {}
    for raw_rid, pr_row in h09_skuld_data.POINT_REWARDS.items():
        rid = int(raw_rid)
        if int(pr_row["id"]) != rid:
            raise RuntimeError(f"point reward id mismatch: {raw_rid!r}")
        if int(pr_row["activity_id"]) != ACTIVITY_ID or int(pr_row["need_item_id"]) != NEED_ITEM_ID:
            raise RuntimeError(f"unexpected point reward family on {rid}")
        need = int(pr_row["need"])
        if need <= 0 or need > INT32_MAX:
            raise RuntimeError(f"invalid point threshold {need} on {rid}")
        reward_items: list[tuple[int, int]] = []
        for pair in pr_row["reward_item_list"]:
            if len(pair) != 2:
                raise RuntimeError(f"invalid point reward pair on {rid}: {pair!r}")
            iid = int(pair[0])
            num = int(pair[1])
            if iid <= 0 or num <= 0 or num > UINT32_MAX:
                raise RuntimeError(f"invalid point reward item on {rid}: {pair!r}")
            reward_items.append((iid, num))
        point_rewards[rid] = {
            "id": rid,
            "activity_id": int(pr_row["activity_id"]),
            "need": need,
            "need_item_id": int(pr_row["need_item_id"]),
            "rewards": tuple(reward_items),
        }

    return (
        nodes,
        nodes_by_int,
        frozenset(battle_node_ids),
        frozenset(story_node_ids),
        frozenset(normal_node_ids),
        frozenset(puzzle_node_ids),
        story_resource_to_node,
        expected_heroes_by_battle,
        marks,
        archives,
        point_rewards,
    )


(
    _NODES_BY_KEY,
    _NODES_BY_ID,
    BATTLE_NODE_IDS,
    STORY_NODE_IDS,
    NORMAL_NODE_IDS,
    PUZZLE_NODE_IDS,
    STORY_RESOURCE_TO_NODE,
    EXPECTED_HERO_IDS_BY_BATTLE,
    VALID_MARKS,
    _ARCHIVES,
    _POINT_REWARDS,
) = _validate_catalog()

KNOWN_NODE_KEYS: frozenset[str] = frozenset(_NODES_BY_KEY.keys())
KNOWN_NODE_IDS: frozenset[int] = frozenset(_NODES_BY_ID.keys())
KNOWN_POINT_REWARD_IDS: frozenset[int] = frozenset(_POINT_REWARDS.keys())

RULES_DOCUMENT: dict[str, Any] = {
    "version": STATE_VERSION,
    "activity_id": ACTIVITY_ID,
    "need_item_id": NEED_ITEM_ID,
    "data_sha256": DATA_SHA256,
    "contract_sha256": h09_skuld_data.CONTRACT_SHA256,
    "point_rewards_sha256": h09_skuld_data.POINT_REWARDS_SHA256,
    "source_pins_sha256": h09_skuld_data.SOURCE_PINS_SHA256,
    "catalog_counts": {
        "logical_nodes": len(KNOWN_NODE_IDS),
        "battle_nodes": len(BATTLE_NODE_IDS),
        "story_nodes": len(STORY_NODE_IDS),
        "normal_nodes": len(NORMAL_NODE_IDS),
        "puzzle_nodes": len(PUZZLE_NODE_IDS),
        "native_battles": len(h09_skuld_data.NATIVE_BATTLES),
        "unreferenced_native_battles": len(h09_skuld_data.UNREFERENCED_NATIVE_BATTLE_IDS),
        "archives": len(_ARCHIVES),
        "marks": len(VALID_MARKS),
        "point_rewards": len(_POINT_REWARDS),
    },
    "schema": {
        "state_keys": sorted(STATE_KEYS),
        "identity_keys": sorted(IDENTITY_KEYS),
        "request_keys": sorted(REQUEST_KEYS),
        "report_keys": sorted(REPORT_KEYS),
        "recent_report_keys": sorted(RECENT_REPORT_KEYS),
        "effect_keys": sorted(EFFECT_KEYS),
        "provider_keys": sorted(PROVIDER_KEYS),
    },
    "local_policies": {
        "state_boundaries": (
            "Closed current-state dict only; never stores wallet item 76 point balance, "
            "owned heroes, full battle history, or derived/cross-account archives. "
            "Wallet point arguments accepted strictly in 0..INT32_MAX."
        ),
        "provider_modes": (
            "fresh=True accepts only None, {}, or an all-empty zero-point 24051 provider and produces origin='fresh'. "
            "fresh=False with a 24051 provider requires activity_id=321201, forbids unknown keys, duplicates, "
            "bool-as-int, and out-of-range integers, preserves captured mission times verbatim without "
            "resetting or fabricating prerequisites, and produces origin='captured'. "
            "fresh=False with provider=None produces origin='missing_legacy'."
        ),
        "missing_legacy_conservatism": (
            "origin='missing_legacy' records newly cleared missions and allows marks, "
            "but never mints node first-clear rewards and rejects all claim_points requests."
        ),
        "entry_and_begin": (
            "activity_id must strictly equal 0 or 321201. story=True accepts only resource IDs directly "
            "referenced by type=1 nodes with BattleSkuldStageCfg.tag==2 and requires hero_ids=[]. "
            "story=False accepts only type=1 logical node IDs with tag!=2 (1002, 1006, 1026) and requires "
            "hero_ids matching non-zero pairs' second standard hero IDs in original order without granting "
            "permanent hero ownership. All pre_id must already exist in missions (AND). Unreferenced native "
            "battle IDs are rejected. begin uses bid in 1..2**52-1, enforces monotonic now >= last_time, "
            "next_attempt and revision, rejects reusing pending or recent_report bid, and explicitly replaces "
            "any abandoned cold orphan pending slot."
        ),
        "settle_policy": (
            "Requires active pending and strict identity == pending. Only ModeReport outcomes 1 (win) and 3 "
            "(loss/quit) are accepted; story battles arrive via outer 54034->54032 callback with locally "
            "authorized outcome=1 without UDP. Win clears/increments node times (saturating at uint32 max), "
            "mints node first-clear rewards once only if previously uncleared, absent from finite receipt_nodes "
            "snapshot, and origin != 'missing_legacy'. Loss/quit does not clear the node. Both clear pending "
            "and write bounded recent_report. Duplicate settle without pending raises ValueError; outer layer "
            "serves read-only cached replay responses."
        ),
        "puzzle_policy": (
            "complete_puzzle accepts only type=2 logical nodes whose pre_id are all in missions. "
            "Repeatable calls increment mission times saturating at uint32 max without permanent body-level "
            "dedup; only first-clear rewards dedup against missions, finite receipt_nodes snapshot, and origin."
        ),
        "mark_policy": (
            "set_mark accepts known marks 1..10 without prerequisite fabrication; duplicate mark is a strict "
            "no-op keeping revision and last_time unchanged."
        ),
        "point_claim_policy": (
            "claim_points validates non-empty unique known Skuld point reward IDs (32120101..32120110) with "
            "activity_id=321201 and need_item_id=76, wallet point >= each need (point is not deducted), and "
            "whole-batch atomicity against state.claimed_points and finite receipt_ids snapshot. Aggregates "
            "reward_item_list canonically sorted ascending by item_id with uint32 saturation/overflow guard, "
            "returns point_receipts in request order for outer 60107 delta push, and refuses missing_legacy."
        ),
        "node_reward_order": (
            "Node first-clear rewards preserve CONTRACT.nodes[str(node)].rewards item order as [{id, num}]."
        ),
        "live_push_and_window": (
            "Reducer never emits full sc_24051 live push on callbacks (client updates local level/mark state) "
            "and holds no wall clock, RNG, SQL, file IO, or permanent receipt writer; outer root enforces "
            "activity/window scheduling, SQLite single-writer persistence, and multi-account archive merging."
        ),
    },
}

RULES_CANONICAL_JSON: str = json.dumps(
    RULES_DOCUMENT,
    ensure_ascii=True,
    separators=(",", ":"),
    sort_keys=True,
)
RULES_SHA256: str = hashlib.sha256(RULES_CANONICAL_JSON.encode("utf-8")).hexdigest()


def _require_strict_int(value: Any, label: str) -> int:
    if type(value) is not int:
        raise ValueError(f"skuld-{label}-must-be-strict-int")
    return value


def _require_bool(value: Any, label: str) -> bool:
    if type(value) is not bool:
        raise ValueError(f"skuld-{label}-must-be-bool")
    return value


def _require_int_range(value: Any, low: int, high: int, label: str) -> int:
    num = _require_strict_int(value, label)
    if num < low or num > high:
        raise ValueError(f"skuld-{label}-out-of-range")
    return num


def _require_uint32(value: Any, label: str) -> int:
    return _require_int_range(value, 0, UINT32_MAX, label)


def _require_pos_uint32(value: Any, label: str) -> int:
    return _require_int_range(value, 1, UINT32_MAX, label)


def _require_int32_nonneg(value: Any, label: str) -> int:
    return _require_int_range(value, 0, INT32_MAX, label)


def _require_uint64(value: Any, label: str) -> int:
    return _require_int_range(value, 0, UINT64_MAX, label)


def _require_pos_uint64(value: Any, label: str) -> int:
    return _require_int_range(value, 1, UINT64_MAX, label)


def _require_bid(value: Any, label: str) -> int:
    return _require_int_range(value, 1, BID_MAX_EXCLUSIVE - 1, label)


def _require_monotonic_uint32(now: Any, floor: int, label: str = "now") -> int:
    clean_now = _require_uint32(now, label)
    if clean_now < floor:
        raise ValueError(f"skuld-{label}-clock-rollback")
    return clean_now


def _require_save_id(value: Any, label: str = "save_id") -> str:
    if type(value) is not str:
        raise ValueError(f"skuld-{label}-must-be-str")
    if value != value.lower():
        raise ValueError(f"skuld-{label}-must-be-canonical-lowercase-uuid4")
    try:
        parsed = uuid.UUID(value)
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValueError(f"skuld-{label}-invalid-uuid4") from exc
    if parsed.version != 4 or str(parsed) != value:
        raise ValueError(f"skuld-{label}-must-be-canonical-uuid4")
    return value


def _require_exact_dict(value: Any, expected_keys: frozenset[str], label: str) -> dict[str, Any]:
    if type(value) is not dict:
        raise ValueError(f"skuld-{label}-must-be-dict")
    for k in value:
        if type(k) is not str:
            raise ValueError(f"skuld-{label}-non-str-key")
    keys = frozenset(value.keys())
    if keys != expected_keys:
        missing = sorted(expected_keys - keys)
        extra = sorted(keys - expected_keys)
        raise ValueError(f"skuld-{label}-key-mismatch:missing={missing}:extra={extra}")
    return value


def _require_subset_dict(value: Any, allowed_keys: frozenset[str], label: str) -> dict[str, Any]:
    if type(value) is not dict:
        raise ValueError(f"skuld-{label}-must-be-dict")
    for k in value:
        if type(k) is not str:
            raise ValueError(f"skuld-{label}-non-str-key")
    extra = sorted(frozenset(value.keys()) - allowed_keys)
    if extra:
        raise ValueError(f"skuld-{label}-unknown-keys:{extra}")
    return value


def _require_sorted_unique_known_ids(
    values: Any,
    known_ids: frozenset[int],
    label: str,
    *,
    allow_tuple: bool = False,
) -> list[int]:
    if allow_tuple:
        if type(values) not in (list, tuple):
            raise ValueError(f"skuld-{label}-must-be-list-or-tuple")
    elif type(values) is not list:
        raise ValueError(f"skuld-{label}-must-be-list")
    result: list[int] = []
    prev: int | None = None
    for idx, raw_item in enumerate(values):
        item = _require_strict_int(raw_item, f"{label}[{idx}]")
        if item not in known_ids:
            raise ValueError(f"skuld-{label}-unknown-id:{item}")
        if prev is not None:
            if item == prev:
                raise ValueError(f"skuld-{label}-duplicate-id:{item}")
            if item < prev:
                raise ValueError(f"skuld-{label}-unsorted-id:{item}")
        prev = item
        result.append(item)
    return result


def _require_activity_id(value: Any, label: str = "activity_id") -> int:
    aid = _require_strict_int(value, label)
    if aid not in VALID_ACTIVITY_IDS:
        raise ValueError(f"skuld-{label}-invalid:{aid}")
    return aid


def _node_first_rewards(node_id: int) -> list[dict[str, int]]:
    row = _NODES_BY_ID[node_id]
    return [{"id": item_id, "num": num} for item_id, num in row["rewards"]]


def _archive_ids_from_missions(missions: dict[str, int]) -> list[int]:
    cleared = {int(key) for key in missions}
    unlocked = [
        aid
        for aid, req_nodes in _ARCHIVES.items()
        if all(node_id in cleared for node_id in req_nodes)
    ]
    unlocked.sort()
    return unlocked


def _saturating_increment_u32(prev: int) -> int:
    if prev >= UINT32_MAX:
        return UINT32_MAX
    return prev + 1


def _validate_identity(
    identity: Any,
    *,
    next_attempt: int,
    missions: dict[str, int] | None = None,
    require_prereqs: bool = False,
    label: str = "identity",
) -> dict[str, Any]:
    raw = _require_exact_dict(identity, IDENTITY_KEYS, label)
    attempt = _require_pos_uint64(raw["attempt"], f"{label}.attempt")
    if attempt >= next_attempt:
        raise ValueError(f"skuld-{label}-attempt-not-below-next-attempt")
    node_id = _require_strict_int(raw["node_id"], f"{label}.node_id")
    if node_id not in BATTLE_NODE_IDS:
        raise ValueError(f"skuld-{label}-node-not-battle:{node_id}")
    node_cfg = _NODES_BY_ID[node_id]
    real_stage_id = _require_strict_int(raw["real_stage_id"], f"{label}.real_stage_id")
    if real_stage_id != node_cfg["param"]:
        raise ValueError(f"skuld-{label}-real-stage-mismatch")
    activity_id = _require_activity_id(raw["activity_id"], f"{label}.activity_id")
    story = _require_bool(raw["story"], f"{label}.story")
    expected_story = node_id in STORY_NODE_IDS
    if story is not expected_story:
        raise ValueError(f"skuld-{label}-story-flag-mismatch")
    bid = _require_bid(raw["bid"], f"{label}.bid")

    raw_heroes = raw["hero_ids"]
    if type(raw_heroes) is not list:
        raise ValueError(f"skuld-{label}.hero_ids-must-be-list")
    clean_heroes = [_require_uint32(h, f"{label}.hero_ids[{i}]") for i, h in enumerate(raw_heroes)]
    expected_heroes = list(EXPECTED_HERO_IDS_BY_BATTLE[real_stage_id])
    if clean_heroes != expected_heroes:
        raise ValueError(f"skuld-{label}-hero-ids-mismatch")

    if require_prereqs and missions is not None:
        for pre_id in node_cfg["pre_id"]:
            if str(pre_id) not in missions:
                raise ValueError(f"skuld-{label}-missing-prereq:{pre_id}")

    return {
        "attempt": attempt,
        "node_id": node_id,
        "real_stage_id": real_stage_id,
        "activity_id": activity_id,
        "story": story,
        "bid": bid,
        "hero_ids": clean_heroes,
    }


def _validate_reward_items_list(items: Any, label: str) -> list[dict[str, int]]:
    if type(items) is not list:
        raise ValueError(f"skuld-{label}-must-be-list")
    clean: list[dict[str, int]] = []
    for idx, entry in enumerate(items):
        raw = _require_exact_dict(entry, REWARD_ITEM_KEYS, f"{label}[{idx}]")
        item_id = _require_pos_uint32(raw["id"], f"{label}[{idx}].id")
        num = _require_pos_uint32(raw["num"], f"{label}[{idx}].num")
        clean.append({"id": item_id, "num": num})
    return clean


def _validate_recent_report(
    recent_report: Any,
    *,
    next_attempt: int,
    pending: dict[str, Any] | None,
    missions: dict[str, int],
    origin: str,
) -> dict[str, Any] | None:
    if recent_report is None:
        return None
    raw = _require_exact_dict(recent_report, RECENT_REPORT_KEYS, "recent_report")
    clean_identity = _validate_identity(
        raw["identity"],
        next_attempt=next_attempt,
        label="recent_report.identity",
    )
    if pending is not None:
        if clean_identity["attempt"] >= pending["attempt"]:
            raise ValueError("skuld-recent-report-attempt-not-before-pending")
        if clean_identity["bid"] == pending["bid"]:
            raise ValueError("skuld-recent-report-bid-collides-with-pending")

    outcome = _require_strict_int(raw["outcome"], "recent_report.outcome")
    if outcome not in VALID_OUTCOMES:
        raise ValueError(f"skuld-recent-report-invalid-outcome:{outcome}")
    elapsed_ms = _require_uint32(raw["elapsed_ms"], "recent_report.elapsed_ms")
    status = raw["first_reward_status"]
    if type(status) is not str or status not in FIRST_REWARD_STATUSES:
        raise ValueError("skuld-recent-report-invalid-first-reward-status")
    items = _validate_reward_items_list(raw["items"], "recent_report.items")

    if outcome == OUTCOME_LOSS_OR_QUIT:
        if status != "none" or items:
            raise ValueError("skuld-recent-report-loss-must-not-grant-items")
    else:
        node_key = str(clean_identity["node_id"])
        if node_key not in missions:
            raise ValueError("skuld-recent-report-win-node-missing-from-missions")
        if status == "granted":
            if origin == "missing_legacy":
                raise ValueError("skuld-missing-legacy-cannot-have-granted-report")
            if items != _node_first_rewards(clean_identity["node_id"]):
                raise ValueError("skuld-recent-report-granted-items-mismatch")
        else:
            if items:
                raise ValueError("skuld-recent-report-non-granted-must-have-empty-items")
            if status == "inherited" and origin != "captured":
                raise ValueError("skuld-recent-report-inherited-requires-captured-origin")
            if status == "unknown" and origin != "missing_legacy":
                raise ValueError("skuld-recent-report-unknown-requires-missing-legacy-origin")
            if status == "none" and origin == "missing_legacy":
                raise ValueError("skuld-recent-report-missing-legacy-win-must-not-be-none")

    return {
        "identity": clean_identity,
        "outcome": outcome,
        "elapsed_ms": elapsed_ms,
        "first_reward_status": status,
        "items": items,
    }


def _parse_provider(provider: Any, *, fresh: bool) -> tuple[dict[str, int], list[int], list[int], str]:
    if fresh:
        if provider is not None:
            raw = _require_subset_dict(provider, PROVIDER_KEYS, "provider")
            if "activity_id" in raw:
                if _require_strict_int(raw["activity_id"], "provider.activity_id") != ACTIVITY_ID:
                    raise ValueError("skuld-provider-invalid-activity-id")
            if "point" in raw:
                if _require_uint32(raw["point"], "provider.point") != 0:
                    raise ValueError("skuld-fresh-provider-must-have-zero-point")
            if "client_opt" in raw:
                if type(raw["client_opt"]) is not list or raw["client_opt"]:
                    raise ValueError("skuld-fresh-provider-must-have-empty-client-opt")
            if "mission_list" in raw:
                if type(raw["mission_list"]) is not list or raw["mission_list"]:
                    raise ValueError("skuld-fresh-provider-must-have-empty-mission-list")
            if "reward_list" in raw:
                if type(raw["reward_list"]) is not list or raw["reward_list"]:
                    raise ValueError("skuld-fresh-provider-must-have-empty-reward-list")
        return {}, [], [], "fresh"

    if provider is None:
        return {}, [], [], "missing_legacy"

    raw = _require_subset_dict(provider, PROVIDER_KEYS, "provider")
    if "activity_id" not in raw:
        raise ValueError("skuld-captured-provider-missing-activity-id")
    if _require_strict_int(raw["activity_id"], "provider.activity_id") != ACTIVITY_ID:
        raise ValueError("skuld-provider-invalid-activity-id")
    if "point" in raw:
        _require_uint32(raw["point"], "provider.point")

    raw_marks = raw.get("client_opt", [])
    if type(raw_marks) is not list:
        raise ValueError("skuld-provider.client_opt-must-be-list")
    seen_marks: set[int] = set()
    for idx, raw_mark in enumerate(raw_marks):
        mark = _require_strict_int(raw_mark, f"provider.client_opt[{idx}]")
        if mark not in VALID_MARKS:
            raise ValueError(f"skuld-provider-unknown-mark:{mark}")
        if mark in seen_marks:
            raise ValueError(f"skuld-provider-duplicate-mark:{mark}")
        seen_marks.add(mark)
    marks = sorted(seen_marks)

    raw_missions = raw.get("mission_list", [])
    if type(raw_missions) is not list:
        raise ValueError("skuld-provider.mission_list-must-be-list")
    missions_int: dict[int, int] = {}
    for idx, item in enumerate(raw_missions):
        m_dict = _require_exact_dict(item, PROVIDER_MISSION_KEYS, f"provider.mission_list[{idx}]")
        node_id = _require_strict_int(m_dict["id"], f"provider.mission_list[{idx}].id")
        if node_id not in KNOWN_NODE_IDS:
            raise ValueError(f"skuld-provider-unknown-mission:{node_id}")
        if node_id in missions_int:
            raise ValueError(f"skuld-provider-duplicate-mission:{node_id}")
        times = _require_pos_uint32(m_dict["times"], f"provider.mission_list[{idx}].times")
        missions_int[node_id] = times
    missions = {str(nid): missions_int[nid] for nid in sorted(missions_int)}

    raw_rewards = raw.get("reward_list", [])
    if type(raw_rewards) is not list:
        raise ValueError("skuld-provider.reward_list-must-be-list")
    seen_rewards: set[int] = set()
    for idx, raw_rid in enumerate(raw_rewards):
        rid = _require_strict_int(raw_rid, f"provider.reward_list[{idx}]")
        if rid not in KNOWN_POINT_REWARD_IDS:
            raise ValueError(f"skuld-provider-unknown-reward:{rid}")
        if rid in seen_rewards:
            raise ValueError(f"skuld-provider-duplicate-reward:{rid}")
        seen_rewards.add(rid)
    claimed_points = sorted(seen_rewards)

    return missions, marks, claimed_points, "captured"


def validate(state: dict[str, Any]) -> dict[str, Any]:
    """Validate and return a deep-detached canonical Skuld state copy."""
    raw = _require_exact_dict(state, STATE_KEYS, "state")

    if _require_strict_int(raw["version"], "state.version") != STATE_VERSION:
        raise ValueError("skuld-state-invalid-version")
    save_id = _require_save_id(raw["save_id"], "state.save_id")
    revision = _require_uint64(raw["revision"], "state.revision")
    last_time = _require_uint32(raw["last_time"], "state.last_time")
    next_attempt = _require_pos_uint64(raw["next_attempt"], "state.next_attempt")

    origin = raw["origin"]
    if type(origin) is not str or origin not in ORIGINS:
        raise ValueError("skuld-state-invalid-origin")

    raw_missions = raw["missions"]
    if type(raw_missions) is not dict:
        raise ValueError("skuld-state.missions-must-be-dict")
    parsed_missions: dict[int, int] = {}
    for k, v in raw_missions.items():
        if type(k) is not str or k not in KNOWN_NODE_KEYS:
            raise ValueError(f"skuld-state-invalid-mission-key:{k!r}")
        times = _require_pos_uint32(v, f"state.missions[{k!r}]")
        parsed_missions[int(k)] = times
    missions = {str(nid): parsed_missions[nid] for nid in sorted(parsed_missions)}

    marks = _require_sorted_unique_known_ids(raw["marks"], VALID_MARKS, "state.marks")
    claimed_points = _require_sorted_unique_known_ids(
        raw["claimed_points"], KNOWN_POINT_REWARD_IDS, "state.claimed_points"
    )
    if origin == "missing_legacy" and claimed_points:
        raise ValueError("skuld-missing-legacy-cannot-hold-claimed-points")

    pending = None
    if raw["pending"] is not None:
        pending = _validate_identity(
            raw["pending"],
            next_attempt=next_attempt,
            missions=missions,
            require_prereqs=True,
            label="state.pending",
        )

    recent_report = _validate_recent_report(
        raw["recent_report"],
        next_attempt=next_attempt,
        pending=pending,
        missions=missions,
        origin=origin,
    )

    return {
        "version": STATE_VERSION,
        "save_id": save_id,
        "revision": revision,
        "last_time": last_time,
        "next_attempt": next_attempt,
        "pending": pending,
        "missions": missions,
        "marks": marks,
        "claimed_points": claimed_points,
        "origin": origin,
        "recent_report": recent_report,
    }


def init(
    save_id: str,
    now: int,
    *,
    provider: dict[str, Any] | None = None,
    fresh: bool = False,
) -> dict[str, Any]:
    """Initialize a Skuld current state from a fresh seed, 24051 snapshot, or missing legacy."""
    clean_save_id = _require_save_id(save_id, "save_id")
    clean_now = _require_uint32(now, "now")
    clean_fresh = _require_bool(fresh, "fresh")
    missions, marks, claimed_points, origin = _parse_provider(provider, fresh=clean_fresh)
    state = {
        "version": STATE_VERSION,
        "save_id": clean_save_id,
        "revision": 0,
        "last_time": clean_now,
        "next_attempt": 1,
        "pending": None,
        "missions": missions,
        "marks": marks,
        "claimed_points": claimed_points,
        "origin": origin,
        "recent_report": None,
    }
    return validate(state)


def render(state: dict[str, Any], point: int) -> dict[str, Any]:
    """Render the exact sc_24051 response dict without mutating state."""
    clean = validate(state)
    clean_point = _require_int32_nonneg(point, "point")
    return {
        "activity_id": ACTIVITY_ID,
        "client_opt": list(clean["marks"]),
        "mission_list": [
            {"id": int(k), "times": clean["missions"][k]}
            for k in sorted(clean["missions"], key=int)
        ],
        "reward_list": list(clean["claimed_points"]),
        "point": clean_point,
    }


def archive_ids(state: dict[str, Any]) -> list[int]:
    """Derive sorted unlocked Skuld archive IDs from cleared missions."""
    clean = validate(state)
    return _archive_ids_from_missions(clean["missions"])


def entry(state: dict[str, Any], dest: int, activity: int, *, story: bool = False) -> int:
    """Validate Skuld battle admission and return canonical logical node ID."""
    clean = validate(state)
    clean_dest = _require_strict_int(dest, "dest")
    _require_activity_id(activity, "activity")
    clean_story = _require_bool(story, "story")

    if clean_story:
        node_id = STORY_RESOURCE_TO_NODE.get(clean_dest)
        if node_id is None:
            raise ValueError(f"skuld-entry-invalid-story-dest:{clean_dest}")
    else:
        if clean_dest not in NORMAL_NODE_IDS:
            raise ValueError(f"skuld-entry-invalid-normal-dest:{clean_dest}")
        node_id = clean_dest

    node_cfg = _NODES_BY_ID[node_id]
    for pre_id in node_cfg["pre_id"]:
        if str(pre_id) not in clean["missions"]:
            raise ValueError(f"skuld-entry-missing-prereq:{pre_id}")

    return node_id


def begin(state: dict[str, Any], request: dict[str, Any], now: int) -> dict[str, Any]:
    """Open or replace a pending battle identity after entry & trial lineup checks."""
    clean = validate(state)
    clean_now = _require_monotonic_uint32(now, clean["last_time"], "now")
    if clean["revision"] >= UINT64_MAX:
        raise ValueError("skuld-revision-overflow")
    if clean["next_attempt"] >= UINT64_MAX:
        raise ValueError("skuld-next-attempt-overflow")

    raw_req = _require_exact_dict(request, REQUEST_KEYS, "request")
    activity_id = _require_activity_id(raw_req["activity_id"], "request.activity_id")
    story = _require_bool(raw_req["story"], "request.story")
    bid = _require_bid(raw_req["bid"], "request.bid")

    raw_heroes = raw_req["hero_ids"]
    if type(raw_heroes) is not list:
        raise ValueError("skuld-request.hero_ids-must-be-list")
    clean_heroes = [_require_uint32(h, f"request.hero_ids[{i}]") for i, h in enumerate(raw_heroes)]

    node_id = entry(clean, raw_req["dest"], activity_id, story=story)
    real_stage_id = _NODES_BY_ID[node_id]["param"]
    expected_heroes = list(EXPECTED_HERO_IDS_BY_BATTLE[real_stage_id])
    if clean_heroes != expected_heroes:
        raise ValueError("skuld-begin-hero-ids-mismatch")

    if clean["pending"] is not None and clean["pending"]["bid"] == bid:
        raise ValueError("skuld-begin-bid-reuses-pending")
    if clean["recent_report"] is not None and clean["recent_report"]["identity"]["bid"] == bid:
        raise ValueError("skuld-begin-bid-reuses-recent-report")

    attempt = clean["next_attempt"]
    new_state = copy.deepcopy(clean)
    new_state["revision"] = clean["revision"] + 1
    new_state["last_time"] = clean_now
    new_state["next_attempt"] = attempt + 1
    new_state["pending"] = {
        "attempt": attempt,
        "node_id": node_id,
        "real_stage_id": real_stage_id,
        "activity_id": activity_id,
        "story": story,
        "bid": bid,
        "hero_ids": expected_heroes,
    }
    return validate(new_state)


def _resolve_node_first_clear(
    *,
    node_id: int,
    was_cleared: bool,
    origin: str,
    receipt_node_set: set[int],
) -> tuple[str, list[dict[str, int]], list[int]]:
    if node_id in receipt_node_set:
        return "indexed", [], []
    if not was_cleared:
        if origin == "missing_legacy":
            return "unknown", [], []
        rewards = _node_first_rewards(node_id)
        return "granted", rewards, [node_id]
    if origin == "captured":
        return "inherited", [], []
    if origin == "missing_legacy":
        return "unknown", [], []
    return "none", [], []


def _make_effect(
    *,
    action: str,
    changed: bool,
    rewards: list[dict[str, int]],
    first_receipts: list[int],
    point_receipts: list[int],
    new_archives: list[int],
    response: dict[str, Any],
) -> dict[str, Any]:
    return {
        "action": action,
        "changed": changed,
        "rewards": copy.deepcopy(rewards),
        "first_receipts": list(first_receipts),
        "point_receipts": list(point_receipts),
        "new_archives": list(new_archives),
        "response": copy.deepcopy(response),
    }


def settle(
    state: dict[str, Any],
    identity: dict[str, Any],
    report: dict[str, Any],
    now: int,
    *,
    receipt_nodes: tuple[int, ...] | list[int] = (),
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Settle the active pending battle against exact identity and outcome (1 or 3)."""
    clean = validate(state)
    clean_now = _require_monotonic_uint32(now, clean["last_time"], "now")
    if clean["revision"] >= UINT64_MAX:
        raise ValueError("skuld-revision-overflow")
    if clean["pending"] is None:
        raise ValueError("skuld-settle-without-pending")

    clean_identity = _validate_identity(
        identity,
        next_attempt=clean["next_attempt"],
        missions=clean["missions"],
        require_prereqs=True,
        label="identity",
    )
    if clean_identity != clean["pending"]:
        raise ValueError("skuld-settle-identity-mismatch")

    raw_report = _require_exact_dict(report, REPORT_KEYS, "report")
    outcome = _require_strict_int(raw_report["outcome"], "report.outcome")
    if outcome not in VALID_OUTCOMES:
        raise ValueError(f"skuld-settle-invalid-outcome:{outcome}")
    elapsed_ms = _require_uint32(raw_report["elapsed_ms"], "report.elapsed_ms")

    receipt_node_list = _require_sorted_unique_known_ids(
        receipt_nodes, KNOWN_NODE_IDS, "receipt_nodes", allow_tuple=True
    )
    receipt_node_set = set(receipt_node_list)

    before_archives = set(_archive_ids_from_missions(clean["missions"]))
    new_state = copy.deepcopy(clean)
    new_state["pending"] = None
    new_state["revision"] = clean["revision"] + 1
    new_state["last_time"] = clean_now

    node_id = clean_identity["node_id"]
    if outcome == OUTCOME_WIN:
        node_key = str(node_id)
        was_cleared = node_key in clean["missions"]
        prev_times = clean["missions"].get(node_key, 0)
        new_state["missions"][node_key] = _saturating_increment_u32(prev_times)
        first_status, rewards, first_receipts = _resolve_node_first_clear(
            node_id=node_id,
            was_cleared=was_cleared,
            origin=clean["origin"],
            receipt_node_set=receipt_node_set,
        )
    else:
        first_status = "none"
        rewards = []
        first_receipts = []

    new_state["recent_report"] = {
        "identity": copy.deepcopy(clean_identity),
        "outcome": outcome,
        "elapsed_ms": elapsed_ms,
        "first_reward_status": first_status,
        "items": copy.deepcopy(rewards),
    }

    validated_after = validate(new_state)
    after_archives = set(_archive_ids_from_missions(validated_after["missions"]))
    new_archives = sorted(after_archives - before_archives)

    effect = _make_effect(
        action="settle",
        changed=True,
        rewards=rewards,
        first_receipts=first_receipts,
        point_receipts=[],
        new_archives=new_archives,
        response={},
    )
    return validated_after, effect


def complete_puzzle(
    state: dict[str, Any],
    node: int,
    now: int,
    *,
    receipt_nodes: tuple[int, ...] | list[int] = (),
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Complete a repeatable type=2 puzzle node after prerequisite validation."""
    clean = validate(state)
    clean_now = _require_monotonic_uint32(now, clean["last_time"], "now")
    if clean["revision"] >= UINT64_MAX:
        raise ValueError("skuld-revision-overflow")

    node_id = _require_strict_int(node, "node")
    if node_id not in PUZZLE_NODE_IDS:
        raise ValueError(f"skuld-puzzle-invalid-node:{node_id}")

    node_cfg = _NODES_BY_ID[node_id]
    for pre_id in node_cfg["pre_id"]:
        if str(pre_id) not in clean["missions"]:
            raise ValueError(f"skuld-puzzle-missing-prereq:{pre_id}")

    receipt_node_list = _require_sorted_unique_known_ids(
        receipt_nodes, KNOWN_NODE_IDS, "receipt_nodes", allow_tuple=True
    )
    receipt_node_set = set(receipt_node_list)

    before_archives = set(_archive_ids_from_missions(clean["missions"]))
    new_state = copy.deepcopy(clean)
    node_key = str(node_id)
    was_cleared = node_key in clean["missions"]
    prev_times = clean["missions"].get(node_key, 0)
    new_state["missions"][node_key] = _saturating_increment_u32(prev_times)
    new_state["revision"] = clean["revision"] + 1
    new_state["last_time"] = clean_now

    _, rewards, first_receipts = _resolve_node_first_clear(
        node_id=node_id,
        was_cleared=was_cleared,
        origin=clean["origin"],
        receipt_node_set=receipt_node_set,
    )

    validated_after = validate(new_state)
    after_archives = set(_archive_ids_from_missions(validated_after["missions"]))
    new_archives = sorted(after_archives - before_archives)

    effect = _make_effect(
        action="complete_puzzle",
        changed=True,
        rewards=rewards,
        first_receipts=first_receipts,
        point_receipts=[],
        new_archives=new_archives,
        response={"result": 0, "reward_list": copy.deepcopy(rewards)},
    )
    return validated_after, effect


def set_mark(state: dict[str, Any], key: int, now: int) -> tuple[dict[str, Any], dict[str, Any]]:
    """Record a known client_opt mark (1..10); duplicates are strict no-ops."""
    clean = validate(state)
    clean_now = _require_monotonic_uint32(now, clean["last_time"], "now")
    clean_key = _require_strict_int(key, "key")
    if clean_key not in VALID_MARKS:
        raise ValueError(f"skuld-mark-unknown:{clean_key}")

    if clean_key in clean["marks"]:
        return clean, _make_effect(
            action="set_mark",
            changed=False,
            rewards=[],
            first_receipts=[],
            point_receipts=[],
            new_archives=[],
            response={"result": 0},
        )

    if clean["revision"] >= UINT64_MAX:
        raise ValueError("skuld-revision-overflow")

    new_state = copy.deepcopy(clean)
    new_state["marks"] = sorted([*clean["marks"], clean_key])
    new_state["revision"] = clean["revision"] + 1
    new_state["last_time"] = clean_now
    validated_after = validate(new_state)

    return validated_after, _make_effect(
        action="set_mark",
        changed=True,
        rewards=[],
        first_receipts=[],
        point_receipts=[],
        new_archives=[],
        response={"result": 0},
    )


def claim_points(
    state: dict[str, Any],
    reward_ids: list[int] | tuple[int, ...],
    now: int,
    point: int,
    *,
    receipt_ids: tuple[int, ...] | list[int] = (),
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Atomically claim Skuld item-76 threshold rewards without deducting wallet point."""
    clean = validate(state)
    clean_now = _require_monotonic_uint32(now, clean["last_time"], "now")
    clean_point = _require_int32_nonneg(point, "point")

    if clean["origin"] == "missing_legacy":
        raise ValueError("skuld-claim-points-forbidden-on-missing-legacy")
    if clean["revision"] >= UINT64_MAX:
        raise ValueError("skuld-revision-overflow")

    if type(reward_ids) not in (list, tuple):
        raise ValueError("skuld-reward-ids-must-be-list-or-tuple")
    if not reward_ids:
        raise ValueError("skuld-reward-ids-must-be-non-empty")

    receipt_id_set = set(
        _require_sorted_unique_known_ids(
            receipt_ids, KNOWN_POINT_REWARD_IDS, "receipt_ids", allow_tuple=True
        )
    )
    claimed_set = set(clean["claimed_points"])

    clean_reward_ids: list[int] = []
    seen_req: set[int] = set()
    item_totals: dict[int, int] = {}

    for idx, raw_rid in enumerate(reward_ids):
        rid = _require_strict_int(raw_rid, f"reward_ids[{idx}]")
        if rid not in KNOWN_POINT_REWARD_IDS:
            raise ValueError(f"skuld-claim-points-unknown-id:{rid}")
        if rid in seen_req:
            raise ValueError(f"skuld-claim-points-duplicate-id:{rid}")
        seen_req.add(rid)
        if rid in claimed_set:
            raise ValueError(f"skuld-claim-points-already-claimed:{rid}")
        if rid in receipt_id_set:
            raise ValueError(f"skuld-claim-points-already-indexed:{rid}")

        row = _POINT_REWARDS[rid]
        if row["activity_id"] != ACTIVITY_ID or row["need_item_id"] != NEED_ITEM_ID:
            raise ValueError(f"skuld-claim-points-mixed-family:{rid}")
        if clean_point < row["need"]:
            raise ValueError(f"skuld-claim-points-insufficient-point:{rid}")

        clean_reward_ids.append(rid)
        for item_id, num in row["rewards"]:
            new_total = item_totals.get(item_id, 0) + num
            if new_total > UINT32_MAX:
                raise ValueError(f"skuld-claim-points-reward-overflow:{item_id}")
            item_totals[item_id] = new_total

    canonical_rewards = [
        {"id": item_id, "num": item_totals[item_id]}
        for item_id in sorted(item_totals)
    ]

    new_state = copy.deepcopy(clean)
    new_state["claimed_points"] = sorted(claimed_set | seen_req)
    new_state["revision"] = clean["revision"] + 1
    new_state["last_time"] = clean_now
    validated_after = validate(new_state)

    effect = _make_effect(
        action="claim_points",
        changed=True,
        rewards=canonical_rewards,
        first_receipts=[],
        point_receipts=clean_reward_ids,
        new_archives=[],
        response={"result": 0, "reward_list": copy.deepcopy(canonical_rewards)},
    )
    return validated_after, effect
