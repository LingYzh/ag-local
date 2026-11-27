"""Bounded ordinary Core Verification state machine.

This module owns only the local protocol DTO and its finite per-save state.
It does not import an account store, battle service, or asset grant owner.
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
import uuid

from v5_server.business import h09_core_verification_data as catalog


VERSION = 1
PERIOD_ANCHOR = 1_700_082_000
PERIOD_SECONDS = 604_800
UINT32_MAX = 0xFFFF_FFFF
BATTLE_ID_LIMIT = 1 << 52
MAX_HERO_ROWS = 512
OUTCOME_WIN = 1
OUTCOME_LOSS = 3

_BOSSES = (1, 2)
_STATE_FIELDS = frozenset({
    "version", "save_id", "period_start", "last_now", "records", "scores",
    "locks", "period_claims", "permanent_claims", "pending", "last_resolution",
})
_RECORD_FIELDS = frozenset({"info_id", "cleared", "min_time_ms"})
_SCORE_FIELDS = frozenset({"info_id", "score"})
_LOCK_FIELDS = frozenset({"boss_type", "hero_ids"})
_PENDING_FIELDS = frozenset({"battle_id", "info_id", "period_start", "hero_ids"})
_RESOLUTION_FIELDS = frozenset({
    "battle_id", "info_id", "period_start", "hero_ids", "outcome",
    "elapsed_ms", "score", "c495_difficulty",
})
_CONTEXT_FIELDS = frozenset({
    "version", "save_id", "now", "user_level", "owned_hero_ids",
})

_RULES = {
    "catalog_data_sha256": catalog.DATA_SHA256,
    "claim_scopes": {
        "period": "type1/type2 current config cycle plus type3 in each absolute period",
        "permanent": "type4 by save UUID and reward ID",
    },
    "clock": {
        "anchor": PERIOD_ANCHOR,
        "period_seconds": PERIOD_SECONDS,
        "timezone_boundary": "UTC+8 Thursday 05:00",
        "refresh_deadline_max": UINT32_MAX,
        "backwards_write": "reject",
        "rollover": "explicit; clear current records/scores/locks/period claims/pending/resolution",
    },
    "entry": {
        "current_infos": 16,
        "stage_type": 0,
        "level_by_difficulty": {"1-2": 60, "3-8": 80},
        "heroes": "owned-only, one-to-three unique, reject opposite-boss lock",
        "battle_id_limit_exclusive": BATTLE_ID_LIMIT,
    },
    "state_bounds": {
        "records": 16,
        "scores": 16,
        "lock_partitions": 2,
        "heroes_per_team": 3,
        "heroes_per_lock_partition": MAX_HERO_ROWS,
        "period_claim_markers": 24,
        "permanent_claim_markers": 24,
        "pending": 1,
        "last_resolution": 1,
    },
    "claims": {
        "max_batch_ids": 48,
        "period_types": [1, 2, 3],
        "permanent_type": 4,
        "condition_rules": {
            "type1": "configured current-cycle Alpha Info condition; highest cleared Alpha difficulty",
            "type2": "configured current-cycle Beta Info condition; highest cleared Beta difficulty",
            "type3": "condition 130020+difficulty; both bosses at target",
            "type4_2001_2008": "condition 130010+difficulty; both bosses at target",
            "type4_2011_2018": "condition 130300+difficulty; Alpha at target",
            "type4_2021_2028": "condition 130310+difficulty; Beta at target",
        },
        "reward_source": "validated catalog rows only; no fallback; aggregate item IDs",
    },
    "outcomes": {"win": OUTCOME_WIN, "loss": OUTCOME_LOSS},
    "reset": {
        "type0": "clear records and locks",
        "type1": "clear locks",
        "both": "clear pending/last resolution and preserve scores and claim markers",
    },
    "score": {
        "unit": "elapsed_ms",
        "difficulty8": "10000+max(0,(3000000-20*elapsed_ms)//1000)",
        "other_difficulties": 0,
    },
    "affix": "only empty selections are accepted",
    "pending": "single current-period archive marker; different bid may replace after cold restart",
    "result_retry": "only identical last payload is cached with changed=false",
}
_RULES_CANONICAL = json.dumps(
    _RULES, ensure_ascii=True, separators=(",", ":"), sort_keys=True,
)
RULES_SHA256 = sha256(_RULES_CANONICAL.encode("ascii")).hexdigest()


def _fail(code: str) -> None:
    raise ValueError("core-normal-" + code)


def _exact_dict(value: object, fields: frozenset[str], label: str) -> dict:
    if type(value) is not dict or set(value) != fields:
        _fail(label + "-shape-invalid")
    return value


def _uint(value: object, *, maximum: int = UINT32_MAX, positive: bool = False) -> bool:
    return (type(value) is int and (value > 0 if positive else value >= 0)
            and value <= maximum)


def _require_uint(
    value: object, label: str, *, maximum: int = UINT32_MAX, positive: bool = False,
) -> int:
    if not _uint(value, maximum=maximum, positive=positive):
        _fail(label + "-invalid")
    return value


def _save_id(value: object) -> str:
    if type(value) is not str:
        _fail("save-id-invalid")
    try:
        parsed = uuid.UUID(value)
    except (ValueError, AttributeError):
        _fail("save-id-invalid")
    if str(parsed) != value:
        _fail("save-id-noncanonical")
    return value


def _timestamp(value: object) -> int:
    if not _uint(value):
        _fail("timestamp-invalid")
    return value


def _period_end(start: int) -> int:
    end = start + PERIOD_SECONDS
    if end > UINT32_MAX:
        _fail("period-deadline-overflow")
    return end


def _period_start_for_timestamp(timestamp: int) -> int:
    index = (timestamp - PERIOD_ANCHOR) // PERIOD_SECONDS
    return PERIOD_ANCHOR + index * PERIOD_SECONDS


def period_start(now: int) -> int:
    """Return the UTC+8 Thursday 05:00 period start for a Unix-second time."""
    timestamp = _timestamp(now)
    start = _period_start_for_timestamp(timestamp)
    _period_end(start)
    return start


def _cycle_for_start(start: int) -> int:
    index = (start - PERIOD_ANCHOR) // PERIOD_SECONDS
    return index % 16 + 1


def _current_infos(cycle: int) -> list[dict]:
    infos: list[dict] = []
    for info_id in sorted(catalog.NORMAL_INFO_IDS):
        row = catalog.get_normal_info(info_id)
        if type(row) is not dict or row.get("id") != info_id:
            raise RuntimeError("core-normal-catalog-info-invalid")
        if row.get("cycle") != cycle:
            continue
        difficulty = row.get("difficult")
        boss_type = row.get("boss_type")
        if (type(difficulty) is not int or difficulty not in range(1, 9)
                or type(boss_type) is not int or boss_type not in _BOSSES
                or row.get("stage_type") != 0):
            raise RuntimeError("core-normal-catalog-info-unsupported")
        expected_level = 60 if difficulty <= 2 else 80
        if row.get("unlock_level") != expected_level:
            raise RuntimeError("core-normal-catalog-level-mismatch")
        stage_id = row.get("stage_id")
        if not _uint(stage_id, positive=True):
            raise RuntimeError("core-normal-catalog-stage-id-invalid")
        battle = catalog.get_normal_battle_stage(stage_id)
        info_ids = catalog.get_normal_battle_info_ids(stage_id)
        if (type(battle) is not dict or type(info_ids) is not list
                or info_id not in info_ids):
            raise RuntimeError("core-normal-catalog-stage-binding-invalid")
        infos.append(row)

    infos.sort(key=lambda row: row["id"])
    ids_by_boss = {
        boss: [row["difficult"] for row in infos if row["boss_type"] == boss]
        for boss in _BOSSES
    }
    if (len(infos) != 16 or ids_by_boss != {1: list(range(1, 9)), 2: list(range(1, 9))}):
        raise RuntimeError("core-normal-catalog-cycle-closure-invalid")
    return infos


def _info(info_id: object, cycle: int) -> dict:
    ident = _require_uint(info_id, "info-id", positive=True)
    row = catalog.get_normal_info(ident)
    if (type(row) is not dict or row.get("cycle") != cycle
            or row.get("stage_type") != 0):
        _fail("info-outside-current-cycle")
    current = {item["id"]: item for item in _current_infos(cycle)}
    info = current.get(ident)
    if info is None:
        _fail("info-outside-current-cycle")
    return info


def _hero_ids(value: object, label: str, *, allow_empty: bool = False) -> list[int]:
    if type(value) is not list or len(value) > MAX_HERO_ROWS:
        _fail(label + "-invalid")
    if not allow_empty and not 1 <= len(value) <= 3:
        _fail(label + "-count-invalid")
    if allow_empty and len(value) > MAX_HERO_ROWS:
        _fail(label + "-count-invalid")
    result = [
        _require_uint(item, label + "-item", positive=True)
        for item in value
    ]
    if len(set(result)) != len(result):
        _fail(label + "-duplicate")
    return result


def _battle_id(value: object) -> int:
    return _require_uint(value, "battle-id", maximum=BATTLE_ID_LIMIT - 1, positive=True)


def _lock_map(locks: list[dict]) -> dict[int, set[int]]:
    return {row["boss_type"]: set(row["hero_ids"]) for row in locks}


def _validate_lineup(
    info: dict, hero_ids: list[int], owned_hero_ids: list[int], locks: list[dict],
) -> None:
    if not 1 <= len(hero_ids) <= 3:
        _fail("hero-team-count-invalid")
    if not set(hero_ids).issubset(owned_hero_ids):
        _fail("hero-not-owned")
    boss_type = info["boss_type"]
    opposite = 2 if boss_type == 1 else 1
    locked = _lock_map(locks)[opposite]
    if locked.intersection(hero_ids):
        _fail("hero-locked-by-opposite-boss")


def _empty_records(cycle: int) -> list[dict]:
    return [
        {"info_id": row["id"], "cleared": False, "min_time_ms": 0}
        for row in _current_infos(cycle)
    ]


def _empty_scores(cycle: int) -> list[dict]:
    return [{"info_id": row["id"], "score": 0} for row in _current_infos(cycle)]


def _empty_locks() -> list[dict]:
    return [{"boss_type": boss, "hero_ids": []} for boss in _BOSSES]


def _cycle_zero_rewards() -> list[dict]:
    rows = catalog.get_normal_rewards_for_cycle(0)
    if type(rows) is not list or len(rows) != 32:
        raise RuntimeError("core-normal-catalog-cycle-zero-invalid")
    return rows


def _current_reward_rows(cycle: int) -> list[dict]:
    rows = catalog.get_normal_rewards_for_cycle(cycle)
    if type(rows) is not list or len(rows) != 16:
        raise RuntimeError("core-normal-catalog-reward-cycle-invalid")
    return rows


def _allowed_claim_ids(cycle: int) -> tuple[set[int], set[int]]:
    period_rows = _current_reward_rows(cycle)
    zero_rows = _cycle_zero_rewards()
    current_ids: set[int] = set()
    permanent_ids: set[int] = set()
    for row in period_rows:
        if (type(row) is not dict or row.get("cycle") != cycle
                or row.get("reward_type") not in (1, 2)):
            raise RuntimeError("core-normal-catalog-current-reward-invalid")
        current_ids.add(row["id"])
    for row in zero_rows:
        if type(row) is not dict or row.get("cycle") != 0:
            raise RuntimeError("core-normal-catalog-zero-reward-invalid")
        if row.get("reward_type") == 3:
            current_ids.add(row["id"])
        elif row.get("reward_type") == 4:
            permanent_ids.add(row["id"])
        else:
            raise RuntimeError("core-normal-catalog-zero-reward-type-invalid")
    if len(current_ids) != 24 or len(permanent_ids) != 24:
        raise RuntimeError("core-normal-catalog-claim-closure-invalid")
    return current_ids, permanent_ids


def _clean_claim_ids(value: object, cycle: int, *, permanent: bool) -> list[int]:
    maximum_count = 24
    if type(value) is not list or len(value) > maximum_count:
        _fail("claim-markers-invalid")
    clean = [_require_uint(item, "claim-id", positive=True) for item in value]
    if len(set(clean)) != len(clean):
        _fail("claim-markers-duplicate")
    period_ids, permanent_ids = _allowed_claim_ids(cycle)
    allowed = permanent_ids if permanent else period_ids
    if not set(clean).issubset(allowed):
        _fail("claim-marker-outside-scope")
    return sorted(clean)


def _clean_records(value: object, cycle: int) -> list[dict]:
    if type(value) is not list or len(value) != 16:
        _fail("records-invalid")
    expected_ids = [row["id"] for row in _current_infos(cycle)]
    found: dict[int, dict] = {}
    for raw in value:
        _exact_dict(raw, _RECORD_FIELDS, "record")
        info_id = _require_uint(raw["info_id"], "record-info-id", positive=True)
        if info_id not in expected_ids or info_id in found:
            _fail("record-info-id-invalid")
        if type(raw["cleared"]) is not bool:
            _fail("record-cleared-invalid")
        min_time_ms = _require_uint(raw["min_time_ms"], "record-time")
        if not raw["cleared"] and min_time_ms != 0:
            _fail("uncleared-record-has-time")
        found[info_id] = {
            "info_id": info_id,
            "cleared": raw["cleared"],
            "min_time_ms": min_time_ms,
        }
    if set(found) != set(expected_ids):
        _fail("records-cycle-closure-invalid")
    return [found[info_id] for info_id in expected_ids]


def _clean_scores(value: object, cycle: int) -> list[dict]:
    if type(value) is not list or len(value) != 16:
        _fail("scores-invalid")
    infos = _current_infos(cycle)
    expected_ids = [row["id"] for row in infos]
    difficulty_by_id = {row["id"]: row["difficult"] for row in infos}
    found: dict[int, int] = {}
    for raw in value:
        _exact_dict(raw, _SCORE_FIELDS, "score")
        info_id = _require_uint(raw["info_id"], "score-info-id", positive=True)
        score = _require_uint(raw["score"], "score-value")
        if info_id not in expected_ids or info_id in found:
            _fail("score-info-id-invalid")
        if difficulty_by_id[info_id] != 8:
            if score != 0:
                _fail("score-outside-difficulty-eight")
        elif score != 0 and not 10_000 <= score <= 13_000:
            _fail("difficulty-eight-score-invalid")
        found[info_id] = score
    if set(found) != set(expected_ids):
        _fail("scores-cycle-closure-invalid")
    return [{"info_id": info_id, "score": found[info_id]} for info_id in expected_ids]


def _clean_locks(value: object) -> list[dict]:
    if type(value) is not list or len(value) != 2:
        _fail("locks-invalid")
    found: dict[int, list[int]] = {}
    for raw in value:
        _exact_dict(raw, _LOCK_FIELDS, "lock")
        boss_type = raw["boss_type"]
        if type(boss_type) is not int or boss_type not in _BOSSES or boss_type in found:
            _fail("lock-boss-invalid")
        hero_ids = _hero_ids(raw["hero_ids"], "lock-hero-ids", allow_empty=True)
        if len(hero_ids) > MAX_HERO_ROWS:
            _fail("lock-hero-count-invalid")
        found[boss_type] = sorted(hero_ids)
    if set(found) != set(_BOSSES):
        _fail("locks-boss-closure-invalid")
    return [{"boss_type": boss, "hero_ids": found[boss]} for boss in _BOSSES]


def _clean_pending(value: object, cycle: int, current_start: int, locks: list[dict]):
    if value is None:
        return None
    raw = _exact_dict(value, _PENDING_FIELDS, "pending")
    battle_id = _battle_id(raw["battle_id"])
    info = _info(raw["info_id"], cycle)
    if raw["period_start"] != current_start or type(raw["period_start"]) is not int:
        _fail("pending-period-invalid")
    hero_ids = _hero_ids(raw["hero_ids"], "pending-hero-ids")
    opposite = 2 if info["boss_type"] == 1 else 1
    if set(hero_ids).intersection(_lock_map(locks)[opposite]):
        _fail("pending-hero-conflicts-with-lock")
    return {
        "battle_id": battle_id,
        "info_id": info["id"],
        "period_start": current_start,
        "hero_ids": hero_ids,
    }


def _score_for(difficulty: int, elapsed_ms: int) -> int:
    if difficulty != 8:
        return 0
    return 10_000 + max(0, (3_000_000 - 20 * elapsed_ms) // 1_000)


def _clean_resolution(value: object, cycle: int, current_start: int) -> dict | None:
    if value is None:
        return None
    raw = _exact_dict(value, _RESOLUTION_FIELDS, "last-resolution")
    battle_id = _battle_id(raw["battle_id"])
    info = _info(raw["info_id"], cycle)
    if type(raw["period_start"]) is not int or raw["period_start"] != current_start:
        _fail("resolution-period-invalid")
    hero_ids = _hero_ids(raw["hero_ids"], "resolution-hero-ids")
    outcome = raw["outcome"]
    if type(outcome) is not int or outcome not in (OUTCOME_WIN, OUTCOME_LOSS):
        _fail("resolution-outcome-invalid")
    elapsed_ms = _require_uint(raw["elapsed_ms"], "resolution-elapsed-ms")
    score = _require_uint(raw["score"], "resolution-score")
    c495_difficulty = raw["c495_difficulty"]
    if c495_difficulty is not None:
        if (type(c495_difficulty) is not int or not 1 <= c495_difficulty <= 8
                or info["boss_type"] != 1 or outcome != OUTCOME_WIN
                or c495_difficulty < info["difficult"]):
            _fail("resolution-c495-invalid")
    if outcome == OUTCOME_LOSS:
        if score != 0 or c495_difficulty is not None:
            _fail("loss-resolution-effect-invalid")
    elif score != _score_for(info["difficult"], elapsed_ms):
        _fail("win-resolution-score-invalid")
    elif info["boss_type"] == 1 and c495_difficulty is None:
        _fail("alpha-resolution-c495-missing")
    elif info["boss_type"] == 2 and c495_difficulty is not None:
        _fail("beta-resolution-c495-present")
    return {
        "battle_id": battle_id,
        "info_id": info["id"],
        "period_start": current_start,
        "hero_ids": hero_ids,
        "outcome": outcome,
        "elapsed_ms": elapsed_ms,
        "score": score,
        "c495_difficulty": c495_difficulty,
    }


def validate_state(state: object) -> dict:
    """Validate and return a canonical, detached copy of the finite JSON DTO."""
    raw = _exact_dict(state, _STATE_FIELDS, "state")
    if type(raw["version"]) is not int or raw["version"] != VERSION:
        _fail("state-version-invalid")
    save_id = _save_id(raw["save_id"])
    start = raw["period_start"]
    if type(start) is not int:
        _fail("state-period-start-invalid")
    if _period_start_for_timestamp(start) != start:
        _fail("state-period-start-unaligned")
    end = _period_end(start)
    last_now = _timestamp(raw["last_now"])
    if not start <= last_now < end or period_start(last_now) != start:
        _fail("state-clock-outside-period")
    cycle = _cycle_for_start(start)
    records = _clean_records(raw["records"], cycle)
    scores = _clean_scores(raw["scores"], cycle)
    locks = _clean_locks(raw["locks"])
    period_claims = _clean_claim_ids(raw["period_claims"], cycle, permanent=False)
    permanent_claims = _clean_claim_ids(raw["permanent_claims"], cycle, permanent=True)
    pending = _clean_pending(raw["pending"], cycle, start, locks)
    last_resolution = _clean_resolution(raw["last_resolution"], cycle, start)
    if (pending is not None and last_resolution is not None
            and pending["battle_id"] == last_resolution["battle_id"]):
        _fail("pending-reuses-last-battle-id")
    return {
        "version": VERSION,
        "save_id": save_id,
        "period_start": start,
        "last_now": last_now,
        "records": records,
        "scores": scores,
        "locks": locks,
        "period_claims": period_claims,
        "permanent_claims": permanent_claims,
        "pending": pending,
        "last_resolution": last_resolution,
    }


def initial_state(save_id: str, now: int) -> dict:
    """Create an empty archive for a newly proven save identity."""
    owner = _save_id(save_id)
    timestamp = _timestamp(now)
    start = period_start(timestamp)
    cycle = _cycle_for_start(start)
    return validate_state({
        "version": VERSION,
        "save_id": owner,
        "period_start": start,
        "last_now": timestamp,
        "records": _empty_records(cycle),
        "scores": _empty_scores(cycle),
        "locks": _empty_locks(),
        "period_claims": [],
        "permanent_claims": [],
        "pending": None,
        "last_resolution": None,
    })


def _provider(state: dict) -> dict:
    cycle = _cycle_for_start(state["period_start"])
    infos = _current_infos(cycle)
    records = {row["info_id"]: row for row in state["records"]}
    scores = {row["info_id"]: row["score"] for row in state["scores"]}
    locks = _lock_map(state["locks"])

    stage_info = []
    for info in infos:
        record = records[info["id"]]
        if record["cleared"]:
            stage_info.append({
                "id": info["id"],
                "sign": 1,
                "min_time": record["min_time_ms"],
                "score": scores[info["id"]],
            })

    lock_rows = []
    for boss in _BOSSES:
        highest_info = next(
            row for row in infos if row["boss_type"] == boss and row["difficult"] == 8
        )
        lock_rows.append({
            "boss_type": boss,
            "hero_list": list(state["locks"][boss - 1]["hero_ids"]),
            "score": scores[highest_info["id"]],
        })

    claimed = sorted(set(state["period_claims"]).union(state["permanent_claims"]))
    return {
        "now_cycle": cycle,
        "next_cycle": cycle % 16 + 1,
        "stage_info": stage_info,
        "reward_list": claimed,
        "lock_list": deepcopy(lock_rows),
        "refresh_timestamp": _period_end(state["period_start"]),
        "affix_list": [],
        "max_score_info": {"lock_list": deepcopy(lock_rows)},
    }


def render(state: object) -> dict:
    """Render the complete native ``sc_75009`` provider snapshot."""
    clean = validate_state(state)
    return _provider(clean)


def _context(value: object) -> dict:
    raw = _exact_dict(value, _CONTEXT_FIELDS, "context")
    if type(raw["version"]) is not int or raw["version"] != VERSION:
        _fail("context-version-invalid")
    owner = _save_id(raw["save_id"])
    now = _timestamp(raw["now"])
    period_start(now)
    user_level = _require_uint(raw["user_level"], "user-level")
    owned = _hero_ids(raw["owned_hero_ids"], "owned-hero-ids", allow_empty=True)
    return {
        "version": VERSION,
        "save_id": owner,
        "now": now,
        "user_level": user_level,
        "owned_hero_ids": owned,
    }


def _battle_identity(pending: dict, cycle: int) -> dict:
    info = _info(pending["info_id"], cycle)
    return {
        "battle_id": pending["battle_id"],
        "info_id": pending["info_id"],
        "period_start": pending["period_start"],
        "stage_id": info["stage_id"],
        "boss_type": info["boss_type"],
        "hero_ids": list(pending["hero_ids"]),
    }


def _effect(
    state: dict, *, changed: bool, configured_rewards: list[dict] | None = None,
    claim_identities: list[dict] | None = None, battle_identity: dict | None = None,
    c495_difficulty: int | None = None, score: int = 0,
) -> dict:
    return {
        "changed": changed,
        "configured_rewards": deepcopy(configured_rewards or []),
        "claim_identities": deepcopy(claim_identities or []),
        "battle_identity": deepcopy(battle_identity),
        "c495_difficulty": c495_difficulty,
        "score": score,
        "push_75009": _provider(state),
    }


def _condition_requirements(row: dict, cycle: int) -> tuple[dict[int, int], bool]:
    """Resolve only the ordinary condition identities closed by the local audit."""
    reward_id = row["id"]
    reward_type = row["reward_type"]
    condition = row["condition"]
    row_cycle = row["cycle"]

    if reward_type in (1, 2):
        if row_cycle != cycle:
            _fail("reward-outside-current-cycle")
        matches = []
        for info in _current_infos(cycle):
            task = catalog.get_normal_task(info["id"])
            if type(task) is dict and task.get("reward_row_id") == reward_id:
                matches.append(info)
        if len(matches) != 1:
            _fail("reward-condition-binding-invalid")
        info = matches[0]
        expected_condition = (113_000 if info["boss_type"] == 1 else 113_010) + info["difficult"]
        if (reward_type != info["boss_type"] or condition != expected_condition
                or row_cycle != info["cycle"]):
            _fail("reward-condition-mismatch")
        return {info["boss_type"]: info["difficult"]}, False

    if row_cycle != 0:
        _fail("cycle-zero-reward-invalid")
    if reward_type == 3 and 1001 <= reward_id <= 1008:
        difficulty = reward_id - 1000
        if condition != 130_020 + difficulty:
            _fail("type-three-condition-mismatch")
        return {1: difficulty, 2: difficulty}, False

    if reward_type == 4:
        if 2001 <= reward_id <= 2008:
            difficulty = reward_id - 2000
            expected_condition = 130_010 + difficulty
            requirements = {1: difficulty, 2: difficulty}
        elif 2011 <= reward_id <= 2018:
            difficulty = reward_id - 2010
            expected_condition = 130_300 + difficulty
            requirements = {1: difficulty}
        elif 2021 <= reward_id <= 2028:
            difficulty = reward_id - 2020
            expected_condition = 130_310 + difficulty
            requirements = {2: difficulty}
        else:
            _fail("type-four-reward-id-invalid")
        if condition != expected_condition:
            _fail("type-four-condition-mismatch")
        return requirements, True

    _fail("reward-type-unsupported")


def _reward_row(reward_id: int, cycle: int) -> tuple[dict, dict[int, int], bool]:
    row = catalog.get_normal_reward(reward_id)
    if (type(row) is not dict
            or set(row) != {"id", "cycle", "reward_type", "condition", "reward"}
            or row.get("id") != reward_id):
        _fail("reward-definition-unavailable")
    for field in ("cycle", "reward_type", "condition"):
        _require_uint(row[field], "reward-" + field)
    requirements, permanent = _condition_requirements(row, cycle)
    allowed_period, allowed_permanent = _allowed_claim_ids(cycle)
    allowed = allowed_permanent if permanent else allowed_period
    if reward_id not in allowed:
        _fail("reward-outside-current-scope")
    reward_list = row["reward"]
    if type(reward_list) is not list or not reward_list:
        _fail("reward-list-unavailable")
    for pair in reward_list:
        if (type(pair) is not list or len(pair) != 2
                or not _uint(pair[0], positive=True)
                or not _uint(pair[1], positive=True)):
            _fail("reward-row-invalid")
    return row, requirements, permanent


def _highest_cleared(records: list[dict], cycle: int, boss_type: int) -> int:
    info_by_id = {row["id"]: row for row in _current_infos(cycle)}
    completed = [
        info_by_id[record["info_id"]]["difficult"]
        for record in records
        if record["cleared"] and info_by_id[record["info_id"]]["boss_type"] == boss_type
    ]
    return max(completed, default=0)


def _aggregated_rewards(rows: list[dict]) -> list[dict]:
    totals: Counter[int] = Counter()
    for row in rows:
        for item_id, amount in row["reward"]:
            totals[item_id] += amount
            if totals[item_id] > UINT32_MAX:
                _fail("aggregate-reward-overflow")
    if not totals:
        _fail("reward-list-empty")
    return [{"id": item_id, "num": totals[item_id]} for item_id in sorted(totals)]


def apply(state: object, action: str, body: object, context: object) -> tuple[dict, dict]:
    """Apply one closed ordinary action and return a new state plus its effect."""
    current = validate_state(state)
    clean_context = _context(context)
    if clean_context["save_id"] != current["save_id"]:
        _fail("save-id-mismatch")
    now = clean_context["now"]
    if now < current["last_now"]:
        _fail("clock-moved-backwards")
    requested_period = period_start(now)
    if type(action) is not str:
        _fail("action-invalid")

    if action == "rollover":
        _exact_dict(body, frozenset(), "rollover-body")
        if requested_period == current["period_start"]:
            return current, _effect(current, changed=False)
        next_state = initial_state(current["save_id"], now)
        next_state["permanent_claims"] = list(current["permanent_claims"])
        next_state = validate_state(next_state)
        return next_state, _effect(next_state, changed=True)

    if requested_period != current["period_start"]:
        _fail("rollover-required")
    cycle = _cycle_for_start(current["period_start"])
    _exact_dict(body, {
        "rollover": frozenset(),
        "begin": frozenset({"battle_id", "info_id", "hero_ids"}),
        "result": frozenset({"battle_id", "outcome", "elapsed_ms"}),
        "reset": frozenset({"type"}),
        "select_affix": frozenset({"boss_type", "affix_list"}),
        "claim": frozenset({"reward_ids"}),
    }.get(action, frozenset()), action + "-body")
    if action not in {"begin", "result", "reset", "select_affix", "claim"}:
        _fail("action-unsupported")

    next_state = deepcopy(current)
    if action == "select_affix":
        boss_type = body["boss_type"]
        if type(boss_type) is not int or boss_type not in _BOSSES:
            _fail("affix-boss-invalid")
        if type(body["affix_list"]) is not list or body["affix_list"]:
            _fail("affix-list-must-be-empty")
        return current, _effect(current, changed=False)

    if action == "begin":
        battle_id = _battle_id(body["battle_id"])
        info = _info(body["info_id"], cycle)
        hero_ids = _hero_ids(body["hero_ids"], "hero-team")
        if clean_context["user_level"] < info["unlock_level"]:
            _fail("user-level-too-low")
        _validate_lineup(info, hero_ids, clean_context["owned_hero_ids"], current["locks"])
        if (current["pending"] is not None
                and current["pending"]["battle_id"] == battle_id):
            _fail("pending-battle-id-reused")
        if (current["last_resolution"] is not None
                and current["last_resolution"]["battle_id"] == battle_id):
            _fail("battle-id-reused")
        next_state["pending"] = {
            "battle_id": battle_id,
            "info_id": info["id"],
            "period_start": current["period_start"],
            "hero_ids": hero_ids,
        }
        next_state["last_now"] = now
        next_state = validate_state(next_state)
        identity = _battle_identity(next_state["pending"], cycle)
        return next_state, _effect(next_state, changed=True, battle_identity=identity)

    if action == "result":
        battle_id = _battle_id(body["battle_id"])
        outcome = body["outcome"]
        if type(outcome) is not int or outcome not in (OUTCOME_WIN, OUTCOME_LOSS):
            _fail("outcome-invalid")
        elapsed_ms = _require_uint(body["elapsed_ms"], "elapsed-ms")
        last = current["last_resolution"]
        if last is not None and last["battle_id"] == battle_id:
            if last["outcome"] != outcome or last["elapsed_ms"] != elapsed_ms:
                _fail("result-replay-payload-mismatch")
            identity = _battle_identity(last, cycle)
            return current, _effect(
                current, changed=False, battle_identity=identity,
                c495_difficulty=last["c495_difficulty"], score=last["score"],
            )

        pending = current["pending"]
        if pending is None or pending["battle_id"] != battle_id:
            _fail("result-without-matching-pending")
        info = _info(pending["info_id"], cycle)
        if pending["period_start"] != requested_period:
            _fail("cross-period-result")
        if clean_context["user_level"] < info["unlock_level"]:
            _fail("user-level-changed-before-result")
        _validate_lineup(info, pending["hero_ids"], clean_context["owned_hero_ids"], current["locks"])

        result_score = _score_for(info["difficult"], elapsed_ms) if outcome == OUTCOME_WIN else 0
        c495_difficulty = None
        if outcome == OUTCOME_WIN:
            record_by_id = {row["info_id"]: row for row in next_state["records"]}
            record = record_by_id[info["id"]]
            was_cleared = record["cleared"]
            record["cleared"] = True
            record["min_time_ms"] = (
                min(record["min_time_ms"], elapsed_ms) if was_cleared else elapsed_ms
            )
            score_by_id = {row["info_id"]: row for row in next_state["scores"]}
            score_by_id[info["id"]]["score"] = max(score_by_id[info["id"]]["score"], result_score)
            lock_by_boss = {row["boss_type"]: row for row in next_state["locks"]}
            lock_by_boss[info["boss_type"]]["hero_ids"] = sorted(
                set(lock_by_boss[info["boss_type"]]["hero_ids"]).union(pending["hero_ids"])
            )
            if info["boss_type"] == 1:
                c495_difficulty = _highest_cleared(next_state["records"], cycle, 1)

        next_state["pending"] = None
        next_state["last_resolution"] = {
            "battle_id": battle_id,
            "info_id": info["id"],
            "period_start": current["period_start"],
            "hero_ids": list(pending["hero_ids"]),
            "outcome": outcome,
            "elapsed_ms": elapsed_ms,
            "score": result_score,
            "c495_difficulty": c495_difficulty,
        }
        next_state["last_now"] = now
        next_state = validate_state(next_state)
        identity = _battle_identity(next_state["last_resolution"], cycle)
        return next_state, _effect(
            next_state, changed=True, battle_identity=identity,
            c495_difficulty=c495_difficulty, score=result_score,
        )

    if action == "reset":
        reset_type = body["type"]
        if type(reset_type) is not int or reset_type not in (0, 1):
            _fail("reset-type-invalid")
        if reset_type == 0:
            next_state["records"] = _empty_records(cycle)
        next_state["locks"] = _empty_locks()
        next_state["pending"] = None
        next_state["last_resolution"] = None
        changed = next_state != current
        if not changed:
            return current, _effect(current, changed=False)
        next_state["last_now"] = now
        next_state = validate_state(next_state)
        return next_state, _effect(next_state, changed=True)

    if action == "claim":
        requested_ids = body["reward_ids"]
        if type(requested_ids) is not list or not requested_ids or len(requested_ids) > 48:
            _fail("claim-request-invalid")
        reward_ids = [_require_uint(item, "claim-reward-id", positive=True) for item in requested_ids]
        if len(set(reward_ids)) != len(reward_ids):
            _fail("claim-request-duplicate")
        period_claimed = set(current["period_claims"])
        permanent_claimed = set(current["permanent_claims"])
        rows: list[dict] = []
        identities: list[dict] = []
        pending_period_claims: list[int] = []
        pending_permanent_claims: list[int] = []
        for reward_id in sorted(reward_ids):
            row, requirements, permanent = _reward_row(reward_id, cycle)
            claimed = permanent_claimed if permanent else period_claimed
            if reward_id in claimed:
                _fail("reward-already-claimed")
            if any(_highest_cleared(current["records"], cycle, boss) < target
                   for boss, target in requirements.items()):
                _fail("reward-condition-not-met")
            rows.append(row)
            if permanent:
                pending_permanent_claims.append(reward_id)
                identities.append({"reward_id": reward_id, "period_start": None})
            else:
                pending_period_claims.append(reward_id)
                identities.append({"reward_id": reward_id, "period_start": current["period_start"]})
        next_state["period_claims"] = sorted(period_claimed.union(pending_period_claims))
        next_state["permanent_claims"] = sorted(permanent_claimed.union(pending_permanent_claims))
        next_state["last_now"] = now
        next_state = validate_state(next_state)
        return next_state, _effect(
            next_state, changed=True,
            configured_rewards=_aggregated_rewards(rows),
            claim_identities=identities,
        )

    _fail("action-unsupported")

