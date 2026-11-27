"""Pure synchronous current-state reducer for Osiris Tactical Study (activity 323801)."""

from __future__ import annotations

import copy
from hashlib import sha256
import json
from typing import Any
from uuid import UUID

from . import h09_osiris_data as data

ACTIVITY_ID: int = 323801
PARENT_ACTIVITY_ID: int = 331001
STATE_VERSION: int = 1

UINT32_MAX: int = 0xFFFFFFFF
INT32_MAX: int = 0x7FFFFFFF
UINT64_MAX: int = 0xFFFFFFFFFFFFFFFF
MAX_BID: int = (1 << 52) - 1

OUTCOME_WIN: int = 1
OUTCOME_LOSS: int = 3
VALID_OUTCOMES: frozenset[int] = frozenset((OUTCOME_WIN, OUTCOME_LOSS))
ORIGINS: frozenset[str] = frozenset(("fresh", "captured", "missing_legacy"))

MAX_TEAM_SIZE: int = 3
MIN_TEAM_SIZE: int = 1
MAX_REPORT_STATS: int = 8
VALID_RECORD_IDS: frozenset[int] = frozenset(range(93, 101))

STATE_KEYS: frozenset[str] = frozenset(
    (
        "version",
        "save_id",
        "revision",
        "last_time",
        "next_attempt",
        "pending",
        "stages",
        "claimed_points",
        "mechanic_tasks",
        "origin",
        "recent_report",
    )
)
STAGE_RECORD_KEYS: frozenset[str] = frozenset(("stage_id", "pass_time", "point"))
HERO_REF_KEYS: frozenset[str] = frozenset(("hero_id", "hero_type"))
IDENTITY_KEYS: frozenset[str] = frozenset(
    ("attempt", "real_stage_id", "activity_id", "bid", "hero_refs")
)
REQUEST_KEYS: frozenset[str] = frozenset(
    ("real_stage_id", "activity_id", "bid", "hero_refs")
)
REPORT_KEYS: frozenset[str] = frozenset(
    ("outcome", "elapsed_ms", "stat_ids", "stat_values")
)
RECENT_REPORT_KEYS: frozenset[str] = frozenset(
    (
        "identity",
        "outcome",
        "elapsed_ms",
        "stat_ids",
        "stat_values",
        "score",
        "best_score",
        "mechanic_tasks_added",
    )
)
EFFECT_KEYS: frozenset[str] = frozenset(
    (
        "action",
        "changed",
        "notifications",
        "rewards",
        "point_receipts",
        "mechanic_tasks_added",
        "response",
    )
)
REWARD_ITEM_KEYS: frozenset[str] = frozenset(("id", "num"))
PROVIDER_68171_KEYS: frozenset[str] = frozenset(("pass_stages", "pass_chapters"))
POINT_PROVIDER_60201_KEYS: frozenset[str] = frozenset(
    ("activity_id", "point", "reward_list")
)

FIXED_CLIENT_BUNDLE_SHA256: str = str(data.FIXED_CLIENT_BUNDLE_SHA256)
CONTRACT_SHA256: str = str(data.CONTRACT_SHA256)
NATIVE_STAGES_SHA256: str = str(data.NATIVE_STAGES_SHA256)
NATIVE_CHAPTERS_SHA256: str = str(data.NATIVE_CHAPTERS_SHA256)
NATIVE_HEROES_SHA256: str = str(data.NATIVE_HEROES_SHA256)
TASKS_SHA256: str = str(data.TASKS_SHA256)
ACTIVITY_ROWS_SHA256: str = str(data.ACTIVITY_ROWS_SHA256)
POINT_REWARDS_SHA256: str = str(data.POINT_REWARDS_SHA256)
TRIAL_DATA_SHA256: str = str(data.TRIAL_DATA_SHA256)
SOURCE_PINS_SHA256: str = str(data.SOURCE_PINS_SHA256)
DATA_SHA256: str = str(data.DATA_SHA256)
DATA_SHA: str = DATA_SHA256


def _require_strict_int(value: Any, label: str) -> int:
    if type(value) is not int:
        raise ValueError(f"osiris-invalid-int:{label}")
    return value


def _require_uint32(value: Any, label: str) -> int:
    num = _require_strict_int(value, label)
    if num < 0 or num > UINT32_MAX:
        raise ValueError(f"osiris-uint32-out-of-range:{label}")
    return num


def _require_pos_uint32(value: Any, label: str) -> int:
    num = _require_strict_int(value, label)
    if num < 1 or num > UINT32_MAX:
        raise ValueError(f"osiris-pos-uint32-out-of-range:{label}")
    return num


def _require_uint64(value: Any, label: str) -> int:
    num = _require_strict_int(value, label)
    if num < 0 or num > UINT64_MAX:
        raise ValueError(f"osiris-uint64-out-of-range:{label}")
    return num


def _require_pos_uint64(value: Any, label: str) -> int:
    num = _require_strict_int(value, label)
    if num < 1 or num > UINT64_MAX:
        raise ValueError(f"osiris-pos-uint64-out-of-range:{label}")
    return num


def _require_int32_nonneg(value: Any, label: str) -> int:
    num = _require_strict_int(value, label)
    if num < 0 or num > INT32_MAX:
        raise ValueError(f"osiris-int32-nonneg-out-of-range:{label}")
    return num


def _require_bid(value: Any, label: str) -> int:
    num = _require_strict_int(value, label)
    if num < 1 or num > MAX_BID:
        raise ValueError(f"osiris-invalid-bid:{label}")
    return num


def _require_bool(value: Any, label: str) -> bool:
    if type(value) is not bool:
        raise ValueError(f"osiris-invalid-bool:{label}")
    return value


def _require_save_id(value: Any, label: str) -> str:
    if type(value) is not str:
        raise ValueError(f"osiris-invalid-save-id:{label}")
    try:
        parsed = UUID(value)
    except ValueError as exc:
        raise ValueError(f"osiris-invalid-save-id:{label}") from exc
    if parsed.version != 4 or str(parsed) != value:
        raise ValueError(f"osiris-invalid-uuid4-save-id:{label}")
    return value


def _require_monotonic_uint32(now: Any, last_time: int, label: str) -> int:
    clean_now = _require_uint32(now, label)
    if clean_now < last_time:
        raise ValueError(f"osiris-time-rollback:{clean_now}<{last_time}")
    return clean_now


def _require_activity_id(value: Any, label: str) -> int:
    num = _require_strict_int(value, label)
    if num != ACTIVITY_ID:
        raise ValueError(f"osiris-invalid-activity-id:{label}:{num}")
    return num


def _require_exact_dict(value: Any, expected_keys: frozenset[str], label: str) -> dict[str, Any]:
    if type(value) is not dict or set(value) != expected_keys:
        raise ValueError(f"osiris-invalid-shape:{label}")
    return value


def _require_sorted_unique_known_ids(
    value: Any,
    known_ids: frozenset[int],
    label: str,
    *,
    allow_tuple: bool = False,
) -> list[int]:
    if allow_tuple:
        if type(value) not in (list, tuple):
            raise ValueError(f"osiris-must-be-list-or-tuple:{label}")
    elif type(value) is not list:
        raise ValueError(f"osiris-must-be-list:{label}")
    out: list[int] = []
    prev: int | None = None
    for idx, raw_item in enumerate(value):
        num = _require_strict_int(raw_item, f"{label}[{idx}]")
        if num not in known_ids:
            raise ValueError(f"osiris-unknown-id:{label}:{num}")
        if prev is not None and num <= prev:
            raise ValueError(f"osiris-unsorted-or-duplicate:{label}:{num}")
        prev = num
        out.append(num)
    return out


def _canonical_sha256(value: Any) -> str:
    payload = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("ascii")
    return sha256(payload).hexdigest()


def _validate_catalog() -> dict[str, Any]:
    """Verify imported static catalog hashes and structural invariants."""
    if _canonical_sha256(data.CONTRACT) != CONTRACT_SHA256:
        raise RuntimeError("osiris-contract-sha256-mismatch")
    if _canonical_sha256(data.NATIVE_STAGES) != NATIVE_STAGES_SHA256:
        raise RuntimeError("osiris-native-stages-sha256-mismatch")
    if _canonical_sha256(data.NATIVE_CHAPTERS) != NATIVE_CHAPTERS_SHA256:
        raise RuntimeError("osiris-native-chapters-sha256-mismatch")
    if _canonical_sha256(data.NATIVE_HEROES) != NATIVE_HEROES_SHA256:
        raise RuntimeError("osiris-native-heroes-sha256-mismatch")
    if _canonical_sha256(data.TASKS) != TASKS_SHA256:
        raise RuntimeError("osiris-tasks-sha256-mismatch")
    if _canonical_sha256(data.ACTIVITY_ROWS) != ACTIVITY_ROWS_SHA256:
        raise RuntimeError("osiris-activity-rows-sha256-mismatch")
    if _canonical_sha256(data.POINT_REWARDS) != POINT_REWARDS_SHA256:
        raise RuntimeError("osiris-point-rewards-sha256-mismatch")
    if _canonical_sha256(data.TRIAL_DATA) != TRIAL_DATA_SHA256:
        raise RuntimeError("osiris-trial-data-sha256-mismatch")
    if _canonical_sha256(
        {"files": data.SOURCE_PINS, "bundle": data.BUNDLE_EVIDENCE}
    ) != SOURCE_PINS_SHA256:
        raise RuntimeError("osiris-source-pins-sha256-mismatch")
    if _canonical_sha256(
        {
            "CONTRACT": data.CONTRACT,
            "NATIVE_STAGES": data.NATIVE_STAGES,
            "NATIVE_CHAPTERS": data.NATIVE_CHAPTERS,
            "NATIVE_HEROES": data.NATIVE_HEROES,
            "TASKS": data.TASKS,
            "ACTIVITY_ROWS": data.ACTIVITY_ROWS,
            "POINT_REWARDS": data.POINT_REWARDS,
            "TRIAL_DATA": data.TRIAL_DATA,
        }
    ) != DATA_SHA256 or data.DATA_SHA != DATA_SHA256:
        raise RuntimeError("osiris-data-sha256-mismatch")

    contract = copy.deepcopy(data.CONTRACT)
    if _require_strict_int(contract.get("activity_id"), "contract.activity_id") != ACTIVITY_ID:
        raise RuntimeError("osiris-contract-activity-mismatch")
    if _require_strict_int(contract.get("parent_activity"), "contract.parent_activity") != PARENT_ACTIVITY_ID:
        raise RuntimeError("osiris-contract-parent-activity-mismatch")
    if ACTIVITY_ID not in data.ACTIVITY_ROWS:
        raise RuntimeError("osiris-activity-row-missing")

    scoring = contract.get("scoring")
    if (
        type(scoring) is not dict
        or scoring.get("kind") != "private_time_bonus_v1"
        or _require_uint32(scoring.get("base_point"), "scoring.base_point") != 800000
        or _require_uint32(scoring.get("base_time"), "scoring.base_time") != 120000
        or _require_pos_uint32(scoring.get("base_factor"), "scoring.base_factor") != 5
    ):
        raise RuntimeError("osiris-scoring-contract-mismatch")

    contract_records = contract.get("records")
    if type(contract_records) is not dict or frozenset(int(k) for k in contract_records) != VALID_RECORD_IDS:
        raise RuntimeError("osiris-records-contract-mismatch")

    chapters: dict[int, dict[str, Any]] = {}
    lesson_chapters: list[int] = []
    sandbox_chapters: list[int] = []
    for raw_cid, raw_chap in data.NATIVE_CHAPTERS.items():
        cid = _require_pos_uint32(raw_cid, "chapter_key")
        chap = copy.deepcopy(raw_chap)
        if _require_pos_uint32(chap.get("id"), "chapter.id") != cid:
            raise RuntimeError(f"osiris-chapter-id-mismatch:{cid}")
        ctype = _require_strict_int(chap.get("type"), "chapter.type")
        if ctype == 1:
            lesson_chapters.append(cid)
        elif ctype == 2:
            sandbox_chapters.append(cid)
        else:
            raise RuntimeError(f"osiris-chapter-unknown-type:{cid}:{ctype}")
        chapters[cid] = chap
    if sorted(lesson_chapters) != [1, 2, 3, 4, 5, 6] or sorted(sandbox_chapters) != [7]:
        raise RuntimeError("osiris-chapters-count-mismatch")

    stages: dict[int, dict[str, Any]] = {}
    normal_stage_ids: list[int] = []
    sandbox_stage_ids: list[int] = []
    chapter_stages_mut: dict[int, list[int]] = {cid: [] for cid in chapters}
    for raw_sid, raw_stage in data.NATIVE_STAGES.items():
        sid = _require_pos_uint32(raw_sid, "stage_key")
        st = copy.deepcopy(raw_stage)
        if _require_pos_uint32(st.get("stage_id"), "stage.stage_id") != sid:
            raise RuntimeError(f"osiris-stage-id-mismatch:{sid}")
        if _require_strict_int(st.get("activity_id"), "stage.activity_id") != ACTIVITY_ID:
            raise RuntimeError(f"osiris-stage-activity-mismatch:{sid}")
        cid = _require_pos_uint32(st.get("chapter_id"), "stage.chapter_id")
        if cid not in chapters:
            raise RuntimeError(f"osiris-stage-unknown-chapter:{sid}:{cid}")
        rank = _require_strict_int(st.get("rank_activity"), "stage.rank_activity")
        if rank not in (0, 1):
            raise RuntimeError(f"osiris-stage-invalid-rank:{sid}:{rank}")
        if (chapters[cid]["type"] == 1 and rank != 0) or (chapters[cid]["type"] == 2 and rank != 1):
            raise RuntimeError(f"osiris-stage-chapter-type-mismatch:{sid}:{cid}")
        _require_uint32(st.get("pre_stage"), "stage.pre_stage")
        _require_uint32(st.get("unlock_charactor"), "stage.unlock_charactor")
        if rank == 0:
            normal_stage_ids.append(sid)
        else:
            sandbox_stage_ids.append(sid)
        chapter_stages_mut[cid].append(sid)
        stages[sid] = st

    if len(stages) != 24 or len(normal_stage_ids) != 18 or len(sandbox_stage_ids) != 6:
        raise RuntimeError("osiris-stages-count-mismatch")
    for cid, sids in chapter_stages_mut.items():
        expected_len = 3 if chapters[cid]["type"] == 1 else 6
        if len(sids) != expected_len:
            raise RuntimeError(f"osiris-chapter-stage-count-mismatch:{cid}")

    # Verify all pre_stage references exist (or 0) and chain is acyclic from root.
    for sid, st in stages.items():
        pre = st["pre_stage"]
        if pre != 0 and pre not in stages:
            raise RuntimeError(f"osiris-stage-unknown-pre-stage:{sid}:{pre}")
        if st["rank_activity"] == 1 and pre not in normal_stage_ids:
            raise RuntimeError(f"osiris-sandbox-pre-stage-not-normal:{sid}:{pre}")
    reachable: set[int] = set()
    frontier = [sid for sid, st in stages.items() if st["pre_stage"] == 0]
    while frontier:
        cur = frontier.pop()
        if cur in reachable:
            continue
        reachable.add(cur)
        for nxt_id, nxt_st in stages.items():
            if nxt_st["pre_stage"] == cur:
                frontier.append(nxt_id)
    if reachable != set(stages):
        raise RuntimeError("osiris-stage-prereq-graph-disconnected")

    heroes_by_char_id: dict[int, dict[str, Any]] = {}
    heroes_by_base_id: dict[int, dict[str, Any]] = {}
    initial_unlock_base_ids: list[int] = []
    leader_base_ids: list[int] = []
    support_base_ids: list[int] = []
    for raw_hid, raw_hero in data.NATIVE_HEROES.items():
        char_id = _require_pos_uint32(raw_hid, "hero_char_id")
        hero = copy.deepcopy(raw_hero)
        if _require_pos_uint32(hero.get("charactor_id"), "hero.charactor_id") != char_id:
            raise RuntimeError(f"osiris-hero-charactor-id-mismatch:{char_id}")
        base_id = _require_pos_uint32(hero.get("hero_id"), "hero.hero_id")
        if base_id in heroes_by_base_id:
            raise RuntimeError(f"osiris-hero-duplicate-base-id:{base_id}")
        ctype = _require_strict_int(hero.get("charactor_type"), "hero.charactor_type")
        if ctype not in (1, 2):
            raise RuntimeError(f"osiris-hero-invalid-type:{char_id}:{ctype}")
        init_unlock = _require_strict_int(hero.get("initial_unlock"), "hero.initial_unlock")
        if init_unlock not in (0, 1):
            raise RuntimeError(f"osiris-hero-invalid-initial-unlock:{char_id}")
        if init_unlock == 1:
            initial_unlock_base_ids.append(base_id)
        if ctype == 1:
            leader_base_ids.append(base_id)
        else:
            support_base_ids.append(base_id)
        heroes_by_char_id[char_id] = hero
        heroes_by_base_id[base_id] = hero

    if len(heroes_by_char_id) != 16:
        raise RuntimeError("osiris-heroes-count-mismatch")
    trial_std = data.TRIAL_DATA.get("standard")
    if type(trial_std) is not dict or set(trial_std) != {str(cid) for cid in heroes_by_char_id}:
        raise RuntimeError("osiris-trial-standard-mismatch")
    for char_id, hero in heroes_by_char_id.items():
        trial_row = trial_std[str(char_id)]
        if (
            _require_pos_uint32(trial_row.get("id"), "trial.id") != char_id
            or _require_pos_uint32(trial_row.get("hero_id"), "trial.hero_id") != hero["hero_id"]
        ):
            raise RuntimeError(f"osiris-trial-hero-id-mismatch:{char_id}")

    contract_heroes = contract.get("heroes")
    if type(contract_heroes) is not dict or {int(k) for k in contract_heroes} != set(heroes_by_base_id):
        raise RuntimeError("osiris-contract-heroes-mismatch")
    for base_str, chero in contract_heroes.items():
        base_id = int(base_str)
        hero = heroes_by_base_id[base_id]
        if (
            chero.get("charactor_id") != hero["charactor_id"]
            or chero.get("charactor_type") != hero["charactor_type"]
            or chero.get("initial_unlock") != hero["initial_unlock"]
        ):
            raise RuntimeError(f"osiris-contract-hero-row-mismatch:{base_id}")

    unlockable_base_ids = {
        st["unlock_charactor"] for st in stages.values() if st["unlock_charactor"] != 0
    }
    if not unlockable_base_ids.issubset(set(heroes_by_base_id)):
        raise RuntimeError("osiris-stage-unlock-unknown-hero")
    locked_base_ids = {
        base_id for base_id, hero in heroes_by_base_id.items() if hero["initial_unlock"] == 0
    }
    if unlockable_base_ids != locked_base_ids:
        raise RuntimeError("osiris-locked-heroes-unreachable")

    # Mechanic tasks (condition 340004..340009 -> records 93..98).
    mech_records_raw = contract.get("mechanic_records")
    if type(mech_records_raw) is not dict or len(mech_records_raw) != 6:
        raise RuntimeError("osiris-mechanic-records-mismatch")
    mech_cond_to_record: dict[int, int] = {}
    for cond_str, rec_id in mech_records_raw.items():
        cond = _require_strict_int(int(cond_str), "mech_cond")
        rec = _require_strict_int(rec_id, "mech_rec")
        if cond < 340004 or cond > 340009 or rec not in VALID_RECORD_IDS:
            raise RuntimeError(f"osiris-mechanic-record-invalid:{cond}:{rec}")
        mech_cond_to_record[cond] = rec

    mech_tasks_by_stage: dict[int, list[dict[str, int]]] = {sid: [] for sid in sandbox_stage_ids}
    mech_task_stage_map: dict[int, int] = {}
    for raw_tid, raw_task in data.TASKS.items():
        tid = _require_pos_uint32(raw_tid, "task_id")
        cond = _require_strict_int(raw_task.get("condition"), "task.condition")
        if 340004 <= cond <= 340009:
            params = raw_task.get("additional_parameter")
            if (
                type(params) is not list
                or len(params) != 2
                or any(type(p) is not int for p in params)
            ):
                raise RuntimeError(f"osiris-mechanic-task-invalid-params:{tid}")
            target_stage, threshold = params
            if target_stage not in mech_tasks_by_stage or threshold <= 0:
                raise RuntimeError(f"osiris-mechanic-task-invalid-target:{tid}")
            rec_id = mech_cond_to_record.get(cond)
            if rec_id is None:
                raise RuntimeError(f"osiris-mechanic-task-missing-record:{tid}:{cond}")
            mech_tasks_by_stage[target_stage].append(
                {
                    "task_id": tid,
                    "condition": cond,
                    "record_id": rec_id,
                    "threshold": threshold,
                }
            )
            mech_task_stage_map[tid] = target_stage
    if len(mech_task_stage_map) != 6:
        raise RuntimeError("osiris-mechanic-task-count-mismatch")

    point_rewards: dict[int, dict[str, Any]] = {}
    seen_needs: set[int] = set()
    for raw_rid, raw_row in data.POINT_REWARDS.items():
        rid = _require_pos_uint32(raw_rid, "point_reward_id")
        row = copy.deepcopy(raw_row)
        if _require_pos_uint32(row.get("id"), "point_reward.id") != rid:
            raise RuntimeError(f"osiris-point-reward-id-mismatch:{rid}")
        if _require_strict_int(row.get("activity_id"), "point_reward.activity_id") != ACTIVITY_ID:
            raise RuntimeError(f"osiris-point-reward-activity-mismatch:{rid}")
        if _require_strict_int(row.get("need_item_id"), "point_reward.need_item_id") != 0:
            raise RuntimeError(f"osiris-point-reward-need-item-mismatch:{rid}")
        need = _require_pos_uint32(row.get("need"), "point_reward.need")
        if need < 1 or need > 18 or need in seen_needs:
            raise RuntimeError(f"osiris-point-reward-need-invalid:{rid}:{need}")
        seen_needs.add(need)
        reward_list = row.get("reward_item_list")
        if type(reward_list) is not list or not reward_list:
            raise RuntimeError(f"osiris-point-reward-empty-items:{rid}")
        clean_items: list[tuple[int, int]] = []
        for entry_pair in reward_list:
            if type(entry_pair) is not list or len(entry_pair) != 2:
                raise RuntimeError(f"osiris-point-reward-bad-item:{rid}")
            iid = _require_pos_uint32(entry_pair[0], "reward.item_id")
            num = _require_pos_uint32(entry_pair[1], "reward.num")
            clean_items.append((iid, num))
        row["clean_items"] = tuple(clean_items)
        point_rewards[rid] = row
    if len(point_rewards) != 18 or seen_needs != set(range(1, 19)):
        raise RuntimeError("osiris-point-rewards-count-mismatch")

    return {
        "stages": stages,
        "chapters": chapters,
        "chapter_stages": {cid: tuple(sorted(sids)) for cid, sids in chapter_stages_mut.items()},
        "normal_stage_ids": frozenset(normal_stage_ids),
        "sandbox_stage_ids": frozenset(sandbox_stage_ids),
        "all_stage_ids": frozenset(stages),
        "lesson_chapter_ids": frozenset(lesson_chapters),
        "sandbox_chapter_ids": frozenset(sandbox_chapters),
        "all_chapter_ids": frozenset(chapters),
        "heroes_by_char_id": heroes_by_char_id,
        "heroes_by_base_id": heroes_by_base_id,
        "known_base_hero_ids": frozenset(heroes_by_base_id),
        "known_trial_hero_ids": frozenset(heroes_by_char_id),
        "initial_unlock_hero_ids": frozenset(initial_unlock_base_ids),
        "leader_base_hero_ids": frozenset(leader_base_ids),
        "support_base_hero_ids": frozenset(support_base_ids),
        "mechanic_tasks_by_stage": {
            sid: tuple(sorted(entries, key=lambda row: row["task_id"]))
            for sid, entries in mech_tasks_by_stage.items()
        },
        "mechanic_task_stage_map": mech_task_stage_map,
        "mechanic_task_ids": frozenset(mech_task_stage_map),
        "point_rewards": point_rewards,
        "known_point_reward_ids": frozenset(point_rewards),
        "base_point": int(scoring["base_point"]),
        "base_time": int(scoring["base_time"]),
        "base_factor": int(scoring["base_factor"]),
    }


_CATALOG = _validate_catalog()

_STAGES: dict[int, dict[str, Any]] = _CATALOG["stages"]
_CHAPTERS: dict[int, dict[str, Any]] = _CATALOG["chapters"]
CHAPTER_STAGE_MAP: dict[int, tuple[int, ...]] = _CATALOG["chapter_stages"]
NORMAL_STAGE_IDS: frozenset[int] = _CATALOG["normal_stage_ids"]
SANDBOX_STAGE_IDS: frozenset[int] = _CATALOG["sandbox_stage_ids"]
ALL_STAGE_IDS: frozenset[int] = _CATALOG["all_stage_ids"]
LESSON_CHAPTER_IDS: frozenset[int] = _CATALOG["lesson_chapter_ids"]
SANDBOX_CHAPTER_IDS: frozenset[int] = _CATALOG["sandbox_chapter_ids"]
ALL_CHAPTER_IDS: frozenset[int] = _CATALOG["all_chapter_ids"]

_HEROES_BY_CHAR_ID: dict[int, dict[str, Any]] = _CATALOG["heroes_by_char_id"]
_HEROES_BY_BASE_ID: dict[int, dict[str, Any]] = _CATALOG["heroes_by_base_id"]
KNOWN_BASE_HERO_IDS: frozenset[int] = _CATALOG["known_base_hero_ids"]
KNOWN_TRIAL_HERO_IDS: frozenset[int] = _CATALOG["known_trial_hero_ids"]
INITIAL_UNLOCK_HERO_IDS: frozenset[int] = _CATALOG["initial_unlock_hero_ids"]
LEADER_BASE_HERO_IDS: frozenset[int] = _CATALOG["leader_base_hero_ids"]
SUPPORT_BASE_HERO_IDS: frozenset[int] = _CATALOG["support_base_hero_ids"]

_MECHANIC_TASKS_BY_STAGE: dict[int, tuple[dict[str, int], ...]] = _CATALOG[
    "mechanic_tasks_by_stage"
]
MECHANIC_TASK_STAGE_MAP: dict[int, int] = _CATALOG["mechanic_task_stage_map"]
MECHANIC_TASK_IDS: frozenset[int] = _CATALOG["mechanic_task_ids"]

_POINT_REWARDS: dict[int, dict[str, Any]] = _CATALOG["point_rewards"]
KNOWN_POINT_REWARD_IDS: frozenset[int] = _CATALOG["known_point_reward_ids"]

_BASE_POINT: int = _CATALOG["base_point"]
_BASE_TIME: int = _CATALOG["base_time"]
_BASE_FACTOR: int = _CATALOG["base_factor"]

RULES_DOCUMENT: dict[str, Any] = {
    "version": STATE_VERSION,
    "module": "v5_server/business/h09_osiris.py",
    "activity_id": ACTIVITY_ID,
    "parent_activity_id": PARENT_ACTIVITY_ID,
    "data_sha256": DATA_SHA256,
    "contract_sha256": CONTRACT_SHA256,
    "native_stages_sha256": NATIVE_STAGES_SHA256,
    "native_chapters_sha256": NATIVE_CHAPTERS_SHA256,
    "native_heroes_sha256": NATIVE_HEROES_SHA256,
    "tasks_sha256": TASKS_SHA256,
    "activity_rows_sha256": ACTIVITY_ROWS_SHA256,
    "point_rewards_sha256": POINT_REWARDS_SHA256,
    "trial_data_sha256": TRIAL_DATA_SHA256,
    "source_pins_sha256": SOURCE_PINS_SHA256,
    "fixed_client_bundle_sha256": FIXED_CLIENT_BUNDLE_SHA256,
    "schemas": {
        "state_keys": sorted(STATE_KEYS),
        "stage_record_keys": sorted(STAGE_RECORD_KEYS),
        "hero_ref_keys": sorted(HERO_REF_KEYS),
        "identity_keys": sorted(IDENTITY_KEYS),
        "request_keys": sorted(REQUEST_KEYS),
        "report_keys": sorted(REPORT_KEYS),
        "recent_report_keys": sorted(RECENT_REPORT_KEYS),
        "effect_keys": sorted(EFFECT_KEYS),
        "reward_item_keys": sorted(REWARD_ITEM_KEYS),
        "provider_68171_keys": sorted(PROVIDER_68171_KEYS),
        "point_provider_60201_keys": sorted(POINT_PROVIDER_60201_KEYS),
    },
    "limits": {
        "uint32_max": UINT32_MAX,
        "int32_max": INT32_MAX,
        "uint64_max": UINT64_MAX,
        "max_bid": MAX_BID,
        "min_team_size": MIN_TEAM_SIZE,
        "max_team_size": MAX_TEAM_SIZE,
        "max_report_stats": MAX_REPORT_STATS,
        "valid_record_ids": sorted(VALID_RECORD_IDS),
        "valid_outcomes": sorted(VALID_OUTCOMES),
    },
    "apis": {
        "init": "init(save_id, now, *, provider=None, point_provider=None, fresh=False) -> state",
        "validate": "validate(state) -> canonical_state",
        "render": "render(state) -> {'pass_stages': [...], 'pass_chapters': [...]}",
        "point_payload": "point_payload(state) -> {'activity_id': 323801, 'point': int, 'reward_list': [...]}",
        "entry": "entry(state, stage, activity, hero_refs, *, owned_heroes=()) -> real_stage_id",
        "begin": "begin(state, request, now, *, owned_heroes=()) -> new_state",
        "settle": "settle(state, identity, report, now, *, limited_active=False) -> (new_state, effect)",
        "claim_points": "claim_points(state, ids, now, *, receipt_points=()) -> (new_state, effect)",
    },
    "progression_policy": {
        "normal_stage_count": len(NORMAL_STAGE_IDS),
        "sandbox_stage_count": len(SANDBOX_STAGE_IDS),
        "sandbox_requires_all_18_normal_and_pre_stage": True,
        "normal_stage_point_fixed_zero": True,
        "normal_repeat_win_updates_pass_time": True,
        "sandbox_scoring_kind": "private_time_bonus_v1",
        "sandbox_base_point": _BASE_POINT,
        "sandbox_base_time_ms": _BASE_TIME,
        "sandbox_base_factor": _BASE_FACTOR,
        "sandbox_zero_ms_no_bonus": True,
        "sandbox_best_update_cmp": "ge_updates_point_and_pass_time",
        "sandbox_lower_score_keeps_best_but_68177_emits_current": True,
        "loss_or_quit_clears_pending_only": True,
    },
    "hero_policy": {
        "lineup_size_range": [MIN_TEAM_SIZE, MAX_TEAM_SIZE],
        "slot_0_role": "charactor_type == 1 leader",
        "slot_1_2_role": "charactor_type == 2 support",
        "unlock_source": "initial_unlock == 1 or cleared stage.unlock_charactor",
        "hero_type_1": "permanent baseHero id in explicit owned_heroes (unique pos ints)",
        "hero_type_2": "trial standard charactor_id mapped to baseHero; battle-only no grant",
        "unique_base_hero_across_lineup": True,
    },
    "mechanic_policy": {
        "conditions": [340004, 340005, 340006, 340007, 340008, 340009],
        "trigger_requires": "win + sandbox stage + limited_active is True + counter >= threshold",
        "no_request_override": True,
        "no_internal_parent_331001_window_read": True,
        "finite_ascending_task_ids": sorted(MECHANIC_TASK_IDS),
    },
    "point_policy": {
        "point_derived_from": "count of unique cleared stages among 18 normal stages",
        "non_wallet_no_deduction": True,
        "known_tiers": sorted(KNOWN_POINT_REWARD_IDS),
        "atomic_batch": True,
        "refuses_missing_legacy": True,
        "refuses_claimed_or_receipt_points": True,
        "no_inherited_claim_backfill": True,
        "rewards_merged_ascending_item_id_u32_checked": True,
        "point_receipts_sorted_ascending": True,
        "notifications_sc_60107_shape": "{'reward_info_list': point_receipts}",
        "no_absolute_wallet_or_asset_notifications": True,
    },
    "compatibility_policy": {
        "origins": sorted(ORIGINS),
        "fresh_rejects_non_empty_providers": True,
        "non_fresh_missing_68171_or_323801_60201_is_missing_legacy": True,
        "missing_legacy_retains_trusted_stages_and_claimed_ids": True,
        "foreign_activity_60201_rejected": True,
        "captured_requires_both_providers_non_fresh": True,
        "captured_sandbox_score_preserved_without_local_recompute": True,
        "provider_pass_chapters_subset_of_derived_lesson_chapters": True,
        "no_stage_fabrication_from_chapters": True,
        "point_provider_point_matches_normal_clear_count_when_68171_present": True,
        "adapter_owns_battle_type_routing": True,
        "activity_id_strict_323801": True,
    },
    "invariants": {
        "bid_non_reuse_across_pending_and_recent_report": True,
        "cold_orphan_pending_replaceable_with_new_bid": True,
        "monotonic_uint32_last_time": True,
        "bool_rejected_everywhere_int_expected": True,
        "uint64_revision_and_attempt_overflow_rejected": True,
        "recent_report_bounded_single_slot_no_full_history": True,
        "pure_no_clock_rng_io_sql_task_mutation": True,
        "caller_inputs_never_mutated": True,
    },
}
RULES_CANONICAL_JSON: str = json.dumps(
    RULES_DOCUMENT,
    sort_keys=True,
    separators=(",", ":"),
    ensure_ascii=True,
)
RULES_SHA256: str = sha256(RULES_CANONICAL_JSON.encode("ascii")).hexdigest()


def _normal_clear_count(stages: dict[str, dict[str, int]]) -> int:
    return sum(1 for sid in NORMAL_STAGE_IDS if str(sid) in stages)


def _derive_pass_chapters(stages: dict[str, dict[str, int]]) -> list[int]:
    passed: list[int] = []
    for cid in sorted(LESSON_CHAPTER_IDS):
        if all(str(sid) in stages for sid in CHAPTER_STAGE_MAP[cid]):
            passed.append(cid)
    return passed


def _unlocked_base_hero_ids(stages: dict[str, dict[str, int]]) -> set[int]:
    unlocked = set(INITIAL_UNLOCK_HERO_IDS)
    for sid_key in stages:
        unlock_id = _STAGES[int(sid_key)]["unlock_charactor"]
        if unlock_id != 0:
            unlocked.add(unlock_id)
    return unlocked


def _compute_score(stage_id: int, elapsed_ms: int) -> int:
    if _STAGES[stage_id]["rank_activity"] == 0:
        return 0
    bonus = max(0, _BASE_TIME - elapsed_ms) * _BASE_FACTOR if elapsed_ms > 0 else 0
    return min(UINT32_MAX, _BASE_POINT + bonus)


def _validate_owned_heroes(owned_heroes: Any) -> frozenset[int]:
    if type(owned_heroes) not in (list, tuple):
        raise ValueError("osiris-owned-heroes-must-be-list-or-tuple")
    seen: set[int] = set()
    for idx, raw_hid in enumerate(owned_heroes):
        hid = _require_pos_uint32(raw_hid, f"owned_heroes[{idx}]")
        if hid in seen:
            raise ValueError(f"osiris-owned-heroes-duplicate:{hid}")
        seen.add(hid)
    return frozenset(seen)


def _validate_hero_refs(
    hero_refs: Any,
    *,
    unlocked_heroes: set[int] | None,
    owned_set: frozenset[int] | None,
    label: str,
) -> list[dict[str, int]]:
    if type(hero_refs) is not list:
        raise ValueError(f"osiris-hero-refs-must-be-list:{label}")
    if not (MIN_TEAM_SIZE <= len(hero_refs) <= MAX_TEAM_SIZE):
        raise ValueError(f"osiris-hero-refs-invalid-length:{label}:{len(hero_refs)}")

    clean_refs: list[dict[str, int]] = []
    seen_base_heroes: set[int] = set()
    for pos, raw_ref in enumerate(hero_refs):
        ref = _require_exact_dict(raw_ref, HERO_REF_KEYS, f"{label}[{pos}]")
        hero_id = _require_pos_uint32(ref["hero_id"], f"{label}[{pos}].hero_id")
        hero_type = _require_strict_int(ref["hero_type"], f"{label}[{pos}].hero_type")
        if hero_type == 1:
            hero_cfg = _HEROES_BY_BASE_ID.get(hero_id)
            if hero_cfg is None:
                raise ValueError(f"osiris-unknown-permanent-hero:{label}:{hero_id}")
            base_hero_id = hero_id
            if owned_set is not None and base_hero_id not in owned_set:
                raise ValueError(f"osiris-hero-not-owned:{label}:{base_hero_id}")
        elif hero_type == 2:
            hero_cfg = _HEROES_BY_CHAR_ID.get(hero_id)
            if hero_cfg is None:
                raise ValueError(f"osiris-unknown-trial-hero:{label}:{hero_id}")
            base_hero_id = hero_cfg["hero_id"]
        else:
            raise ValueError(f"osiris-invalid-hero-type:{label}:{hero_type}")

        expected_role = 1 if pos == 0 else 2
        if hero_cfg["charactor_type"] != expected_role:
            raise ValueError(f"osiris-hero-role-mismatch:{label}:pos={pos}:hero={base_hero_id}")

        if unlocked_heroes is not None and base_hero_id not in unlocked_heroes:
            raise ValueError(f"osiris-hero-locked:{label}:{base_hero_id}")

        if base_hero_id in seen_base_heroes:
            raise ValueError(f"osiris-duplicate-base-hero:{label}:{base_hero_id}")
        seen_base_heroes.add(base_hero_id)
        clean_refs.append({"hero_id": hero_id, "hero_type": hero_type})

    return clean_refs


def _validate_stage_record(raw_rec: Any, *, expected_sid: int | None, label: str) -> dict[str, int]:
    rec = _require_exact_dict(raw_rec, STAGE_RECORD_KEYS, label)
    sid = _require_pos_uint32(rec["stage_id"], f"{label}.stage_id")
    if sid not in ALL_STAGE_IDS:
        raise ValueError(f"osiris-unknown-stage-id:{label}:{sid}")
    if expected_sid is not None and sid != expected_sid:
        raise ValueError(f"osiris-stage-key-mismatch:{label}:{expected_sid}!={sid}")
    pass_time = _require_uint32(rec["pass_time"], f"{label}.pass_time")
    point = _require_uint32(rec["point"], f"{label}.point")
    if _STAGES[sid]["rank_activity"] == 0 and point != 0:
        raise ValueError(f"osiris-normal-stage-nonzero-point:{label}:{sid}:{point}")
    return {"stage_id": sid, "pass_time": pass_time, "point": point}


def _validate_stages_dict(raw_stages: Any) -> dict[str, dict[str, int]]:
    if type(raw_stages) is not dict:
        raise ValueError("osiris-state.stages-must-be-dict")
    parsed: dict[int, dict[str, int]] = {}
    for key, raw_rec in raw_stages.items():
        if type(key) is not str:
            raise ValueError(f"osiris-state.stages-key-must-be-str:{key!r}")
        if not key.isdigit() or str(int(key)) != key:
            raise ValueError(f"osiris-state.stages-noncanonical-key:{key!r}")
        sid = int(key)
        if sid not in ALL_STAGE_IDS:
            raise ValueError(f"osiris-state.stages-unknown-id:{sid}")
        parsed[sid] = _validate_stage_record(raw_rec, expected_sid=sid, label=f"state.stages[{key!r}]")
    return {str(sid): parsed[sid] for sid in sorted(parsed)}


def _validate_stage_admission(
    stages: dict[str, dict[str, int]],
    stage_id: int,
    activity_id: int,
) -> dict[str, Any]:
    clean_stage_id = _require_strict_int(stage_id, "stage")
    if clean_stage_id not in ALL_STAGE_IDS:
        raise ValueError(f"osiris-unknown-stage:{clean_stage_id}")
    _require_activity_id(activity_id, "activity")
    cfg = _STAGES[clean_stage_id]
    if cfg["activity_id"] != ACTIVITY_ID:
        raise ValueError(f"osiris-stage-activity-mismatch:{clean_stage_id}")
    pre_stage = cfg["pre_stage"]
    if pre_stage != 0 and str(pre_stage) not in stages:
        raise ValueError(f"osiris-entry-missing-pre-stage:{pre_stage}")
    if cfg["rank_activity"] == 1 and _normal_clear_count(stages) != len(NORMAL_STAGE_IDS):
        raise ValueError("osiris-sandbox-requires-all-normal-stages")
    return cfg


def _validate_identity(
    raw_identity: Any,
    *,
    next_attempt: int,
    stages: dict[str, dict[str, int]],
    require_prereqs: bool,
    label: str,
) -> dict[str, Any]:
    raw = _require_exact_dict(raw_identity, IDENTITY_KEYS, label)
    attempt = _require_pos_uint64(raw["attempt"], f"{label}.attempt")
    if attempt >= next_attempt:
        raise ValueError(f"osiris-identity-attempt-out-of-bounds:{label}:{attempt}>={next_attempt}")
    real_stage_id = _require_pos_uint32(raw["real_stage_id"], f"{label}.real_stage_id")
    if real_stage_id not in ALL_STAGE_IDS:
        raise ValueError(f"osiris-identity-unknown-stage:{label}:{real_stage_id}")
    activity_id = _require_activity_id(raw["activity_id"], f"{label}.activity_id")
    bid = _require_bid(raw["bid"], f"{label}.bid")

    unlocked = _unlocked_base_hero_ids(stages) if require_prereqs else None
    hero_refs = _validate_hero_refs(
        raw["hero_refs"],
        unlocked_heroes=unlocked,
        owned_set=None,
        label=f"{label}.hero_refs",
    )
    if require_prereqs:
        _validate_stage_admission(stages, real_stage_id, activity_id)

    return {
        "attempt": attempt,
        "real_stage_id": real_stage_id,
        "activity_id": activity_id,
        "bid": bid,
        "hero_refs": hero_refs,
    }


def _validate_report(raw_report: Any) -> dict[str, Any]:
    raw = _require_exact_dict(raw_report, REPORT_KEYS, "report")
    outcome = _require_strict_int(raw["outcome"], "report.outcome")
    if outcome not in VALID_OUTCOMES:
        raise ValueError(f"osiris-report-invalid-outcome:{outcome}")
    elapsed_ms = _require_uint32(raw["elapsed_ms"], "report.elapsed_ms")

    raw_ids = raw["stat_ids"]
    raw_values = raw["stat_values"]
    if type(raw_ids) is not list:
        raise ValueError("osiris-report.stat_ids-must-be-list")
    if type(raw_values) is not list:
        raise ValueError("osiris-report.stat_values-must-be-list")
    if len(raw_ids) > MAX_REPORT_STATS:
        raise ValueError(f"osiris-report.stat_ids-exceeds-max:{len(raw_ids)}")
    if len(raw_ids) != len(raw_values):
        raise ValueError("osiris-report-stats-length-mismatch")

    stat_ids: list[int] = []
    seen_ids: set[int] = set()
    for idx, raw_id in enumerate(raw_ids):
        rid = _require_strict_int(raw_id, f"report.stat_ids[{idx}]")
        if rid not in VALID_RECORD_IDS:
            raise ValueError(f"osiris-report-unknown-record-id:{rid}")
        if rid in seen_ids:
            raise ValueError(f"osiris-report-duplicate-record-id:{rid}")
        seen_ids.add(rid)
        stat_ids.append(rid)

    stat_values: list[int] = [
        _require_int32_nonneg(val, f"report.stat_values[{idx}]")
        for idx, val in enumerate(raw_values)
    ]

    return {
        "outcome": outcome,
        "elapsed_ms": elapsed_ms,
        "stat_ids": stat_ids,
        "stat_values": stat_values,
    }


def _validate_recent_report(
    raw_recent: Any,
    *,
    next_attempt: int,
    pending: dict[str, Any] | None,
    stages: dict[str, dict[str, int]],
    mechanic_tasks: list[int],
) -> dict[str, Any] | None:
    if raw_recent is None:
        return None
    raw = _require_exact_dict(raw_recent, RECENT_REPORT_KEYS, "state.recent_report")
    ident = _validate_identity(
        raw["identity"],
        next_attempt=next_attempt,
        stages=stages,
        require_prereqs=False,
        label="state.recent_report.identity",
    )
    if pending is not None:
        if ident["attempt"] >= pending["attempt"]:
            raise ValueError("osiris-recent-report-attempt-not-before-pending")
        if ident["bid"] == pending["bid"]:
            raise ValueError("osiris-recent-report-bid-collides-with-pending")

    clean_rep = _validate_report(
        {
            "outcome": raw["outcome"],
            "elapsed_ms": raw["elapsed_ms"],
            "stat_ids": raw["stat_ids"],
            "stat_values": raw["stat_values"],
        }
    )
    score = _require_uint32(raw["score"], "state.recent_report.score")
    best_score = _require_uint32(raw["best_score"], "state.recent_report.best_score")
    added = _require_sorted_unique_known_ids(
        raw["mechanic_tasks_added"],
        MECHANIC_TASK_IDS,
        "state.recent_report.mechanic_tasks_added",
    )

    stage_id = ident["real_stage_id"]
    stage_key = str(stage_id)
    if clean_rep["outcome"] == OUTCOME_LOSS:
        if score != 0 or best_score != 0 or added:
            raise ValueError("osiris-recent-report-loss-must-have-zero-score-and-tasks")
    else:
        if stage_key not in stages:
            raise ValueError("osiris-recent-report-win-stage-missing-from-stages")
        expected_score = _compute_score(stage_id, clean_rep["elapsed_ms"])
        if score != expected_score:
            raise ValueError(f"osiris-recent-report-score-mismatch:{score}!={expected_score}")
        if _STAGES[stage_id]["rank_activity"] == 0:
            if best_score != 0 or added:
                raise ValueError("osiris-recent-report-normal-win-nonzero-best-or-tasks")
        else:
            stored_point = stages[stage_key]["point"]
            if best_score != stored_point or best_score < score:
                raise ValueError("osiris-recent-report-sandbox-best-score-inconsistent")
            if not set(added).issubset(set(mechanic_tasks)):
                raise ValueError("osiris-recent-report-added-tasks-missing-from-state")
            if any(MECHANIC_TASK_STAGE_MAP[tid] != stage_id for tid in added):
                raise ValueError("osiris-recent-report-added-task-stage-mismatch")

    return {
        "identity": ident,
        "outcome": clean_rep["outcome"],
        "elapsed_ms": clean_rep["elapsed_ms"],
        "stat_ids": clean_rep["stat_ids"],
        "stat_values": clean_rep["stat_values"],
        "score": score,
        "best_score": best_score,
        "mechanic_tasks_added": added,
    }


def _parse_68171_provider(provider: Any) -> dict[str, dict[str, int]] | None:
    if provider is None:
        return None
    raw = _require_exact_dict(provider, PROVIDER_68171_KEYS, "provider")
    raw_stages = raw["pass_stages"]
    raw_chapters = raw["pass_chapters"]
    if type(raw_stages) is not list:
        raise ValueError("osiris-provider.pass_stages-must-be-list")
    if type(raw_chapters) is not list:
        raise ValueError("osiris-provider.pass_chapters-must-be-list")

    parsed_stages: dict[int, dict[str, int]] = {}
    for idx, raw_row in enumerate(raw_stages):
        rec = _validate_stage_record(
            raw_row, expected_sid=None, label=f"provider.pass_stages[{idx}]"
        )
        sid = rec["stage_id"]
        if sid in parsed_stages:
            raise ValueError(f"osiris-provider-duplicate-stage:{sid}")
        parsed_stages[sid] = rec

    stages = {str(sid): parsed_stages[sid] for sid in sorted(parsed_stages)}
    derived_chapters = set(_derive_pass_chapters(stages))
    seen_chapters: set[int] = set()
    for idx, raw_cid in enumerate(raw_chapters):
        cid = _require_strict_int(raw_cid, f"provider.pass_chapters[{idx}]")
        if cid not in LESSON_CHAPTER_IDS:
            raise ValueError(f"osiris-provider-unknown-chapter:{cid}")
        if cid in seen_chapters:
            raise ValueError(f"osiris-provider-duplicate-chapter:{cid}")
        if cid not in derived_chapters:
            raise ValueError(f"osiris-provider-chapter-not-complete:{cid}")
        seen_chapters.add(cid)
    return stages


def _parse_60201_point_provider(point_provider: Any) -> tuple[int, list[int]] | None:
    if point_provider is None:
        return None
    raw = _require_exact_dict(
        point_provider, POINT_PROVIDER_60201_KEYS, "point_provider"
    )
    _require_activity_id(raw["activity_id"], "point_provider.activity_id")
    point = _require_strict_int(raw["point"], "point_provider.point")
    if point < 0 or point > len(NORMAL_STAGE_IDS):
        raise ValueError(f"osiris-point-provider-point-out-of-range:{point}")
    raw_rewards = raw["reward_list"]
    if type(raw_rewards) is not list or len(raw_rewards) > len(_POINT_REWARDS):
        raise ValueError("osiris-point-provider.reward_list-invalid")
    seen: set[int] = set()
    for idx, raw_rid in enumerate(raw_rewards):
        rid = _require_strict_int(raw_rid, f"point_provider.reward_list[{idx}]")
        if rid not in KNOWN_POINT_REWARD_IDS:
            raise ValueError(f"osiris-point-provider-unknown-reward:{rid}")
        if rid in seen:
            raise ValueError(f"osiris-point-provider-duplicate-reward:{rid}")
        seen.add(rid)
    return point, sorted(seen)


def _make_effect(
    *,
    action: str,
    changed: bool,
    notifications: list[tuple[int, str, dict[str, Any]]],
    rewards: list[dict[str, int]],
    point_receipts: list[int],
    mechanic_tasks_added: list[int],
    response: dict[str, Any] | None,
) -> dict[str, Any]:
    return {
        "action": action,
        "changed": changed,
        "notifications": notifications,
        "rewards": rewards,
        "point_receipts": point_receipts,
        "mechanic_tasks_added": mechanic_tasks_added,
        "response": response,
    }


def init(
    save_id: str,
    now: int,
    *,
    provider: dict[str, Any] | None = None,
    point_provider: dict[str, Any] | None = None,
    fresh: bool = False,
) -> dict[str, Any]:
    """Initialize Osiris current state from fresh seed, dual providers, or missing legacy."""
    clean_save_id = _require_save_id(save_id, "save_id")
    clean_now = _require_uint32(now, "now")
    clean_fresh = _require_bool(fresh, "fresh")

    parsed_stages = _parse_68171_provider(provider)
    parsed_point = _parse_60201_point_provider(point_provider)

    if clean_fresh:
        if parsed_stages:
            raise ValueError("osiris-fresh-requires-empty-stages")
        if parsed_point is not None and (parsed_point[0] != 0 or parsed_point[1]):
            raise ValueError("osiris-fresh-requires-zero-point-and-empty-rewards")
        origin = "fresh"
        stages: dict[str, dict[str, int]] = {}
        claimed_points: list[int] = []
    else:
        if parsed_stages is not None and parsed_point is not None:
            normal_count = _normal_clear_count(parsed_stages)
            if parsed_point[0] != normal_count:
                raise ValueError(
                    f"osiris-provider-point-count-mismatch:{parsed_point[0]}!={normal_count}"
                )
            origin = "captured"
        else:
            origin = "missing_legacy"
        stages = {} if parsed_stages is None else parsed_stages
        claimed_points = [] if parsed_point is None else parsed_point[1]

    state = {
        "version": STATE_VERSION,
        "save_id": clean_save_id,
        "revision": 0,
        "last_time": clean_now,
        "next_attempt": 1,
        "pending": None,
        "stages": stages,
        "claimed_points": claimed_points,
        "mechanic_tasks": [],
        "origin": origin,
        "recent_report": None,
    }
    return validate(state)


def validate(state: dict[str, Any]) -> dict[str, Any]:
    """Validate and return a canonical deep-detached copy of Osiris state."""
    raw = _require_exact_dict(state, STATE_KEYS, "state")
    if _require_strict_int(raw["version"], "state.version") != STATE_VERSION:
        raise ValueError("osiris-state-invalid-version")
    save_id = _require_save_id(raw["save_id"], "state.save_id")
    revision = _require_uint64(raw["revision"], "state.revision")
    last_time = _require_uint32(raw["last_time"], "state.last_time")
    next_attempt = _require_pos_uint64(raw["next_attempt"], "state.next_attempt")

    origin = raw["origin"]
    if type(origin) is not str or origin not in ORIGINS:
        raise ValueError(f"osiris-state-invalid-origin:{origin!r}")

    stages = _validate_stages_dict(raw["stages"])
    claimed_points = _require_sorted_unique_known_ids(
        raw["claimed_points"], KNOWN_POINT_REWARD_IDS, "state.claimed_points"
    )
    mechanic_tasks = _require_sorted_unique_known_ids(
        raw["mechanic_tasks"], MECHANIC_TASK_IDS, "state.mechanic_tasks"
    )

    if origin == "fresh" and revision == 0:
        if (
            next_attempt != 1
            or raw["pending"] is not None
            or stages
            or claimed_points
            or mechanic_tasks
            or raw["recent_report"] is not None
        ):
            raise ValueError("osiris-fresh-revision0-must-be-empty")

    pending: dict[str, Any] | None = None
    if raw["pending"] is not None:
        pending = _validate_identity(
            raw["pending"],
            next_attempt=next_attempt,
            stages=stages,
            require_prereqs=True,
            label="state.pending",
        )

    recent_report = _validate_recent_report(
        raw["recent_report"],
        next_attempt=next_attempt,
        pending=pending,
        stages=stages,
        mechanic_tasks=mechanic_tasks,
    )

    return {
        "version": STATE_VERSION,
        "save_id": save_id,
        "revision": revision,
        "last_time": last_time,
        "next_attempt": next_attempt,
        "pending": pending,
        "stages": stages,
        "claimed_points": claimed_points,
        "mechanic_tasks": mechanic_tasks,
        "origin": origin,
        "recent_report": recent_report,
    }


def render(state: dict[str, Any]) -> dict[str, Any]:
    """Render sc_68171 payload without mutating state."""
    clean = validate(state)
    return {
        "pass_stages": [
            dict(clean["stages"][str(sid)])
            for sid in sorted(int(k) for k in clean["stages"])
        ],
        "pass_chapters": _derive_pass_chapters(clean["stages"]),
    }


def point_payload(state: dict[str, Any]) -> dict[str, Any]:
    """Render sc_60201 payload without mutating state."""
    clean = validate(state)
    return {
        "activity_id": ACTIVITY_ID,
        "point": _normal_clear_count(clean["stages"]),
        "reward_list": list(clean["claimed_points"]),
    }


def entry(
    state: dict[str, Any],
    stage: int,
    activity: int,
    hero_refs: list[dict[str, int]],
    *,
    owned_heroes: tuple[int, ...] | list[int] = (),
) -> int:
    """Validate stage admission and lineup rules without mutating state."""
    clean = validate(state)
    owned_set = _validate_owned_heroes(owned_heroes)
    _validate_stage_admission(clean["stages"], stage, activity)
    unlocked = _unlocked_base_hero_ids(clean["stages"])
    _validate_hero_refs(
        hero_refs,
        unlocked_heroes=unlocked,
        owned_set=owned_set,
        label="hero_refs",
    )
    return stage


def begin(
    state: dict[str, Any],
    request: dict[str, Any],
    now: int,
    *,
    owned_heroes: tuple[int, ...] | list[int] = (),
) -> dict[str, Any]:
    """Validate request and open or replace the single pending battle identity slot."""
    clean = validate(state)
    clean_now = _require_monotonic_uint32(now, clean["last_time"], "now")
    if clean["revision"] >= UINT64_MAX:
        raise ValueError("osiris-revision-overflow")
    if clean["next_attempt"] >= UINT64_MAX:
        raise ValueError("osiris-next-attempt-overflow")

    owned_set = _validate_owned_heroes(owned_heroes)
    req = _require_exact_dict(request, REQUEST_KEYS, "request")
    real_stage_id = _require_pos_uint32(req["real_stage_id"], "request.real_stage_id")
    activity_id = _require_activity_id(req["activity_id"], "request.activity_id")
    bid = _require_bid(req["bid"], "request.bid")

    if clean["pending"] is not None and bid == clean["pending"]["bid"]:
        raise ValueError("osiris-bid-reuses-pending")
    if (
        clean["recent_report"] is not None
        and bid == clean["recent_report"]["identity"]["bid"]
    ):
        raise ValueError("osiris-bid-reuses-recent-report")

    _validate_stage_admission(clean["stages"], real_stage_id, activity_id)
    unlocked = _unlocked_base_hero_ids(clean["stages"])
    clean_hero_refs = _validate_hero_refs(
        req["hero_refs"],
        unlocked_heroes=unlocked,
        owned_set=owned_set,
        label="request.hero_refs",
    )

    attempt = clean["next_attempt"]
    new_state = copy.deepcopy(clean)
    new_state["pending"] = {
        "attempt": attempt,
        "real_stage_id": real_stage_id,
        "activity_id": ACTIVITY_ID,
        "bid": bid,
        "hero_refs": clean_hero_refs,
    }
    new_state["next_attempt"] = attempt + 1
    new_state["revision"] = clean["revision"] + 1
    new_state["last_time"] = clean_now
    return validate(new_state)


def settle(
    state: dict[str, Any],
    identity: dict[str, Any],
    report: dict[str, Any],
    now: int,
    *,
    limited_active: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Settle the active pending battle identity using a verified outcome and report."""
    clean = validate(state)
    clean_now = _require_monotonic_uint32(now, clean["last_time"], "now")
    clean_limited = _require_bool(limited_active, "limited_active")
    if clean["revision"] >= UINT64_MAX:
        raise ValueError("osiris-revision-overflow")
    if clean["pending"] is None:
        raise ValueError("osiris-no-pending-battle")

    clean_identity = _validate_identity(
        identity,
        next_attempt=clean["next_attempt"],
        stages=clean["stages"],
        require_prereqs=False,
        label="identity",
    )
    if clean_identity != clean["pending"]:
        raise ValueError("osiris-settle-identity-mismatch")

    clean_report = _validate_report(report)
    new_state = copy.deepcopy(clean)
    new_state["pending"] = None
    new_state["revision"] = clean["revision"] + 1
    new_state["last_time"] = clean_now

    if clean_report["outcome"] == OUTCOME_LOSS:
        new_state["recent_report"] = {
            "identity": copy.deepcopy(clean_identity),
            "outcome": OUTCOME_LOSS,
            "elapsed_ms": clean_report["elapsed_ms"],
            "stat_ids": list(clean_report["stat_ids"]),
            "stat_values": list(clean_report["stat_values"]),
            "score": 0,
            "best_score": 0,
            "mechanic_tasks_added": [],
        }
        effect = _make_effect(
            action="settle",
            changed=True,
            notifications=[],
            rewards=[],
            point_receipts=[],
            mechanic_tasks_added=[],
            response=None,
        )
        return validate(new_state), effect

    stage_id = clean_identity["real_stage_id"]
    stage_key = str(stage_id)
    stage_cfg = _STAGES[stage_id]
    is_first = stage_key not in clean["stages"]
    old_chapters = set(_derive_pass_chapters(clean["stages"]))
    old_count = _normal_clear_count(clean["stages"])

    current_score = _compute_score(stage_id, clean_report["elapsed_ms"])
    current_rec = {
        "stage_id": stage_id,
        "pass_time": clean_report["elapsed_ms"],
        "point": current_score,
    }
    if is_first or current_score >= clean["stages"][stage_key]["point"]:
        new_stages_int = {int(k): dict(v) for k, v in clean["stages"].items()}
        new_stages_int[stage_id] = dict(current_rec)
        new_state["stages"] = {
            str(sid): new_stages_int[sid] for sid in sorted(new_stages_int)
        }
        best_score = current_score
    else:
        best_score = clean["stages"][stage_key]["point"]

    mechanic_tasks_added: list[int] = []
    if stage_cfg["rank_activity"] == 1 and clean_limited:
        counters = dict(zip(clean_report["stat_ids"], clean_report["stat_values"]))
        existing_tasks = set(clean["mechanic_tasks"])
        for rule in _MECHANIC_TASKS_BY_STAGE[stage_id]:
            if counters.get(rule["record_id"], 0) >= rule["threshold"]:
                if rule["task_id"] not in existing_tasks:
                    mechanic_tasks_added.append(rule["task_id"])
                    existing_tasks.add(rule["task_id"])
        mechanic_tasks_added.sort()
        new_state["mechanic_tasks"] = sorted(existing_tasks)

    new_chapters = sorted(set(_derive_pass_chapters(new_state["stages"])) - old_chapters)
    new_count = _normal_clear_count(new_state["stages"])

    notifications: list[tuple[int, str, dict[str, Any]]] = []
    if is_first:
        notifications.append(
            (68173, "p68_pb.sc_68173", {"pass_stages": [dict(current_rec)]})
        )
    if new_chapters:
        notifications.append(
            (68175, "p68_pb.sc_68175", {"pass_chapters": list(new_chapters)})
        )
    notifications.append(
        (68177, "p68_pb.sc_68177", {"pass_stage": dict(current_rec)})
    )
    if new_count != old_count:
        notifications.append(
            (
                60105,
                "p60_pb.sc_60105",
                {"score_info_list": [{"key": ACTIVITY_ID, "score": new_count}]},
            )
        )
        notifications.append(
            (
                60201,
                "p60_pb.sc_60201",
                {
                    "activity_id": ACTIVITY_ID,
                    "point": new_count,
                    "reward_list": list(new_state["claimed_points"]),
                },
            )
        )

    new_state["recent_report"] = {
        "identity": copy.deepcopy(clean_identity),
        "outcome": OUTCOME_WIN,
        "elapsed_ms": clean_report["elapsed_ms"],
        "stat_ids": list(clean_report["stat_ids"]),
        "stat_values": list(clean_report["stat_values"]),
        "score": current_score,
        "best_score": best_score,
        "mechanic_tasks_added": list(mechanic_tasks_added),
    }
    effect = _make_effect(
        action="settle",
        changed=True,
        notifications=notifications,
        rewards=[],
        point_receipts=[],
        mechanic_tasks_added=list(mechanic_tasks_added),
        response=None,
    )
    return validate(new_state), effect


def claim_points(
    state: dict[str, Any],
    ids: list[int] | tuple[int, ...],
    now: int,
    *,
    receipt_points: tuple[int, ...] | list[int] = (),
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Atomically claim Osiris study threshold rewards without deducting points."""
    clean = validate(state)
    clean_now = _require_monotonic_uint32(now, clean["last_time"], "now")
    if clean["origin"] == "missing_legacy":
        raise ValueError("osiris-claim-points-forbidden-on-missing-legacy")
    if clean["revision"] >= UINT64_MAX:
        raise ValueError("osiris-revision-overflow")

    if type(ids) not in (list, tuple):
        raise ValueError("osiris-claim-ids-must-be-list-or-tuple")
    if not ids:
        raise ValueError("osiris-claim-ids-must-be-non-empty")

    receipt_set = set(
        _require_sorted_unique_known_ids(
            receipt_points, KNOWN_POINT_REWARD_IDS, "receipt_points", allow_tuple=True
        )
    )
    claimed_set = set(clean["claimed_points"])
    derived_count = _normal_clear_count(clean["stages"])

    seen_req: set[int] = set()
    item_totals: dict[int, int] = {}
    for idx, raw_rid in enumerate(ids):
        rid = _require_strict_int(raw_rid, f"ids[{idx}]")
        if rid not in KNOWN_POINT_REWARD_IDS:
            raise ValueError(f"osiris-claim-points-unknown-id:{rid}")
        if rid in seen_req:
            raise ValueError(f"osiris-claim-points-duplicate-id:{rid}")
        seen_req.add(rid)
        if rid in claimed_set:
            raise ValueError(f"osiris-claim-points-already-claimed:{rid}")
        if rid in receipt_set:
            raise ValueError(f"osiris-claim-points-already-indexed:{rid}")

        row = _POINT_REWARDS[rid]
        if row["activity_id"] != ACTIVITY_ID or row["need_item_id"] != 0:
            raise ValueError(f"osiris-claim-points-row-invalid:{rid}")
        if derived_count < row["need"]:
            raise ValueError(f"osiris-claim-points-insufficient-count:{rid}")

        for item_id, num in row["clean_items"]:
            _require_pos_uint32(item_id, f"reward.item_id:{rid}")
            _require_pos_uint32(num, f"reward.num:{rid}")
            new_total = item_totals.get(item_id, 0) + num
            if new_total > UINT32_MAX:
                raise ValueError(f"osiris-claim-points-reward-overflow:{item_id}")
            item_totals[item_id] = new_total

    point_receipts = sorted(seen_req)
    canonical_rewards = [
        {"id": item_id, "num": item_totals[item_id]}
        for item_id in sorted(item_totals)
    ]

    new_state = copy.deepcopy(clean)
    new_state["claimed_points"] = sorted(claimed_set | seen_req)
    new_state["revision"] = clean["revision"] + 1
    new_state["last_time"] = clean_now

    effect = _make_effect(
        action="claim_points",
        changed=True,
        notifications=[
            (
                60107,
                "p60_pb.sc_60107",
                {"reward_info_list": list(point_receipts)},
            )
        ],
        rewards=canonical_rewards,
        point_receipts=point_receipts,
        mechanic_tasks_added=[],
        response={"result": 0, "reward_list": copy.deepcopy(canonical_rewards)},
    )
    return validate(new_state), effect


__all__ = [
    "ACTIVITY_ID",
    "PARENT_ACTIVITY_ID",
    "STATE_VERSION",
    "UINT32_MAX",
    "INT32_MAX",
    "UINT64_MAX",
    "MAX_BID",
    "OUTCOME_WIN",
    "OUTCOME_LOSS",
    "VALID_OUTCOMES",
    "ORIGINS",
    "MAX_TEAM_SIZE",
    "MIN_TEAM_SIZE",
    "MAX_REPORT_STATS",
    "VALID_RECORD_IDS",
    "STATE_KEYS",
    "STAGE_RECORD_KEYS",
    "HERO_REF_KEYS",
    "IDENTITY_KEYS",
    "REQUEST_KEYS",
    "REPORT_KEYS",
    "RECENT_REPORT_KEYS",
    "EFFECT_KEYS",
    "REWARD_ITEM_KEYS",
    "PROVIDER_68171_KEYS",
    "POINT_PROVIDER_60201_KEYS",
    "CHAPTER_STAGE_MAP",
    "NORMAL_STAGE_IDS",
    "SANDBOX_STAGE_IDS",
    "ALL_STAGE_IDS",
    "LESSON_CHAPTER_IDS",
    "SANDBOX_CHAPTER_IDS",
    "ALL_CHAPTER_IDS",
    "KNOWN_BASE_HERO_IDS",
    "KNOWN_TRIAL_HERO_IDS",
    "INITIAL_UNLOCK_HERO_IDS",
    "LEADER_BASE_HERO_IDS",
    "SUPPORT_BASE_HERO_IDS",
    "MECHANIC_TASK_STAGE_MAP",
    "MECHANIC_TASK_IDS",
    "KNOWN_POINT_REWARD_IDS",
    "FIXED_CLIENT_BUNDLE_SHA256",
    "CONTRACT_SHA256",
    "NATIVE_STAGES_SHA256",
    "NATIVE_CHAPTERS_SHA256",
    "NATIVE_HEROES_SHA256",
    "TASKS_SHA256",
    "ACTIVITY_ROWS_SHA256",
    "POINT_REWARDS_SHA256",
    "TRIAL_DATA_SHA256",
    "SOURCE_PINS_SHA256",
    "DATA_SHA256",
    "DATA_SHA",
    "RULES_DOCUMENT",
    "RULES_CANONICAL_JSON",
    "RULES_SHA256",
    "init",
    "validate",
    "render",
    "point_payload",
    "entry",
    "begin",
    "settle",
    "claim_points",
]
