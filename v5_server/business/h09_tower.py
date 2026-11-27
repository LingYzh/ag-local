"""Pure finite reducer for the type-7 Tower mode.

The reducer uses only the frozen, in-memory catalog in :mod:`h09_tower_data`.
It never reads clocks, randomness, files, accounts, or persistence and it never
grants rewards.  A caller supplies the save UUID and initial timestamp, current
hero IDs, and an outcome from the battle owner.
"""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import uuid

from v5_server.business import h09_tower_data as data


CONTRACT_DOCUMENT = "docs/refactor/tower-engine-contract-20261116.md"
STATE_VERSION = 1
UINT32_MAX = 0xFFFFFFFF
UINT64_MAX = 0xFFFFFFFFFFFFFFFF
MAX_STATE_BYTES = 128 * 1024
MAX_FRONTIER_ROWS = 20
MAX_TEAM_HEROES = 3
OUTCOME_WIN = 1
OUTCOME_LOSS = 3

STATE_KEYS = frozenset({
    "version",
    "save_id",
    "revision",
    "last_time",
    "origin",
    "frontiers",
    "pending",
    "last_resolution",
})
FRONTIER_KEYS = frozenset({"area", "stage"})
PENDING_KEYS = frozenset({
    "token",
    "save_id",
    "revision",
    "battle_id",
    "stage_id",
    "area_id",
    "hero_ids",
    "user_level",
    "frontier_before",
    "begin_time",
})
LAST_RESOLUTION_KEYS = frozenset({
    "attempt",
    "outcome",
    "elapsed_ms",
    "dead_count",
    "settled_revision",
    "settled_time",
})
BEGIN_BODY_KEYS = frozenset({"stage_id", "battle_id", "hero_ids", "user_level"})
SETTLE_BODY_KEYS = frozenset({"token", "outcome", "elapsed_ms", "dead_count"})

RULES_DOCUMENT = {
    'version': 1, 'state_version': STATE_VERSION, 'data_sha256': data.DATA_SHA256,
    'state_fields': sorted(STATE_KEYS), 'pending_fields': sorted(PENDING_KEYS),
    'resolution_fields': sorted(LAST_RESOLUTION_KEYS),
    'begin_fields': sorted(BEGIN_BODY_KEYS), 'settle_fields': sorted(SETTLE_BODY_KEYS),
    'frontiers': 'native per-area cleared prefix; present0 is unstarted; areas independent',
    'origins': 'fresh={} / validated captured / missing_legacy=None rejects actions',
    'entry': 'native/frozen level and prerequisites; exact next floor only; completed floors denied',
    'time': 'caller positive uint32 monotonic time; accepted actions advance last_time; begin token binds time',
    'token': 'save/revision/battle/stage/area/team/level/frontier/begin_time SHA256',
    'settlement': 'active token only; win1 advances own area and declares exact drops; loss3 grants nothing',
    'bounded': 'one pending and one resolution; current/last ID reuse denied; caller unchanged',
    'limits': {'state': MAX_STATE_BYTES, 'frontiers': MAX_FRONTIER_ROWS, 'team': MAX_TEAM_HEROES},
    'economy': 'no grants, UID allocation, EXP, stamina or RNG; original writer owns actual awards',
}
RULES_SHA256 = hashlib.sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
    separators=(',', ':')).encode('ascii')).hexdigest()


def _build_catalog() -> tuple[dict[int, tuple[int, ...]], dict[int, dict], dict[int, int], dict[int, int]]:
    """Build immutable lookup tables from the catalog's detached getters."""
    area_sections: dict[int, tuple[int, ...]] = {}
    stage_rows: dict[int, dict] = {}
    stage_area: dict[int, int] = {}
    stage_index: dict[int, int] = {}

    for area_id in sorted(data.AREA_IDS):
        area = data.get_area(area_id)
        if type(area) is not dict or area.get("id") != area_id or area.get("type") != 7:
            raise RuntimeError("tower-catalog-invalid-area")
        raw_sections = area.get("section_id_list")
        if type(raw_sections) is not list or len(raw_sections) != 10:
            raise RuntimeError("tower-catalog-invalid-area-sections")
        sections = tuple(raw_sections)
        if any(type(stage_id) is not int for stage_id in sections) or len(set(sections)) != len(sections):
            raise RuntimeError("tower-catalog-invalid-area-stage-ids")
        area_sections[area_id] = sections
        for index, stage_id in enumerate(sections):
            if stage_id in stage_rows:
                raise RuntimeError("tower-catalog-stage-in-multiple-areas")
            row = data.get_stage(stage_id)
            if type(row) is not dict or row.get("native", {}).get("id") != stage_id:
                raise RuntimeError("tower-catalog-invalid-stage")
            graph = row.get("apc_graph")
            if type(graph) is not dict or graph.get("chapter_id") != area_id or graph.get("stage_type") != 7:
                raise RuntimeError("tower-catalog-invalid-stage-graph")
            if row["native"].get("level") != graph.get("level"):
                raise RuntimeError("tower-catalog-level-mismatch")
            stage_rows[stage_id] = row
            stage_area[stage_id] = area_id
            stage_index[stage_id] = index

    if (
        set(stage_rows) != set(data.STAGE_IDS)
        or len(area_sections) != MAX_FRONTIER_ROWS
        or len(stage_rows) != 200
    ):
        raise RuntimeError("tower-catalog-incomplete")
    return area_sections, stage_rows, stage_area, stage_index


AREA_SECTIONS, STAGE_ROWS, STAGE_AREA, STAGE_INDEX = _build_catalog()
AREA_IDS = frozenset(AREA_SECTIONS)
STAGE_IDS = frozenset(STAGE_ROWS)


def _fail(code: str, detail: str) -> ValueError:
    return ValueError(f"tower-{code}: {detail}")


def _check_wire_size(value: object, code: str, name: str) -> None:
    try:
        encoded = json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    except (TypeError, ValueError, OverflowError, RecursionError, UnicodeError) as exc:
        raise _fail(code, f"{name} is not a finite JSON value") from exc
    if len(encoded) > MAX_STATE_BYTES:
        raise _fail(code, f"{name} exceeds {MAX_STATE_BYTES} bytes")


def _exact_int(value: object, code: str, name: str) -> int:
    if type(value) is not int:
        raise _fail(code, f"{name} must be exact int")
    return value


def _uint32(value: object, code: str, name: str) -> int:
    number = _exact_int(value, code, name)
    if number < 0 or number > UINT32_MAX:
        raise _fail(code, f"{name} out of uint32 range")
    return number


def _pos_uint32(value: object, code: str, name: str) -> int:
    number = _uint32(value, code, name)
    if number == 0:
        raise _fail(code, f"{name} must be positive")
    return number


def _uint64(value: object, code: str, name: str) -> int:
    number = _exact_int(value, code, name)
    if number < 0 or number > UINT64_MAX:
        raise _fail(code, f"{name} out of uint64 range")
    return number


def _pos_uint64(value: object, code: str, name: str) -> int:
    number = _uint64(value, code, name)
    if number == 0:
        raise _fail(code, f"{name} must be positive")
    return number


def _require_exact_keys(value: object, expected: frozenset[str], code: str, name: str) -> dict:
    if type(value) is not dict:
        raise _fail(code, f"{name} must be dict")
    keys = set(value)
    if keys != expected:
        extra = sorted(str(key) for key in keys - expected)
        missing = sorted(str(key) for key in expected - keys)
        raise _fail(code, f"{name} exact keys mismatch extra={extra} missing={missing}")
    return value


def _uuid4(value: object, code: str, name: str) -> str:
    if type(value) is not str:
        raise _fail(code, f"{name} must be canonical UUID4 text")
    try:
        parsed = uuid.UUID(value)
    except (ValueError, AttributeError) as exc:
        raise _fail(code, f"{name} must be canonical UUID4 text") from exc
    if parsed.version != 4 or str(parsed) != value:
        raise _fail(code, f"{name} must be canonical UUID4 text")
    return value


def _frontier_stage(frontiers: dict[str, int] | None, area_id: int) -> int | None:
    if frontiers is None:
        return None
    return frontiers.get(str(area_id))


def _frontier_position(area_id: int, stage_id: int) -> int:
    if stage_id == 0:
        return -1
    if STAGE_AREA.get(stage_id) != area_id:
        return -2
    return STAGE_INDEX[stage_id]


def _validate_frontiers(raw: object, code: str) -> dict[str, int] | None:
    if raw is None:
        return None
    if type(raw) is not dict:
        raise _fail(code, "frontiers must be dict or None")
    if len(raw) > MAX_FRONTIER_ROWS:
        raise _fail(code, f"frontiers exceeds {MAX_FRONTIER_ROWS} rows")
    rows: dict[str, int] = {}
    for raw_area, raw_stage in raw.items():
        if type(raw_area) is not str or not raw_area.isdigit():
            raise _fail(code, "frontier keys must be canonical decimal area strings")
        area_id = _pos_uint32(int(raw_area), code, "frontier area")
        if str(area_id) != raw_area:
            raise _fail(code, "frontier keys must be canonical decimal area strings")
        stage_id = _uint32(raw_stage, code, f"frontiers[{raw_area}]")
        if area_id not in AREA_IDS:
            raise _fail(code, f"unknown frontier area {area_id}")
        if stage_id != 0 and STAGE_AREA.get(stage_id) != area_id:
            raise _fail(code, f"frontier stage {stage_id} does not belong to area {area_id}")
        rows[str(area_id)] = stage_id
    return {key: rows[key] for key in sorted(rows, key=int)}


def _frontiers_from_provider(raw: object, code: str) -> dict[str, int]:
    provider = _require_exact_keys(raw, frozenset({"info_list"}), code, "provider41001")
    info_list = provider["info_list"]
    if type(info_list) is not list:
        raise _fail(code, "provider41001.info_list must be list")
    if len(info_list) > MAX_FRONTIER_ROWS:
        raise _fail(code, f"provider41001.info_list exceeds {MAX_FRONTIER_ROWS} rows")
    frontiers: dict[str, int] = {}
    for index, raw_row in enumerate(info_list):
        row = _require_exact_keys(raw_row, FRONTIER_KEYS, code, f"provider41001.info_list[{index}]")
        area_id = _pos_uint32(row["area"], code, f"provider41001.info_list[{index}].area")
        stage_id = _uint32(row["stage"], code, f"provider41001.info_list[{index}].stage")
        key = str(area_id)
        if area_id not in AREA_IDS:
            raise _fail(code, f"unknown provider area {area_id}")
        if key in frontiers:
            raise _fail(code, f"duplicate provider area {area_id}")
        frontiers[key] = stage_id
    return _validate_frontiers(frontiers, code)


def _validate_heroes(raw: object, code: str, name: str) -> list[int]:
    if type(raw) is not list:
        raise _fail(code, f"{name} must be list")
    if not 1 <= len(raw) <= MAX_TEAM_HEROES:
        raise _fail(code, f"{name} must contain 1 to {MAX_TEAM_HEROES} hero IDs")
    seen: set[int] = set()
    heroes: list[int] = []
    for value in raw:
        hero_id = _pos_uint64(value, code, f"{name} hero ID")
        if hero_id in seen:
            raise _fail(code, f"duplicate hero ID in {name}")
        seen.add(hero_id)
        heroes.append(hero_id)
    return heroes


def _user_level(value: object, code: str, name: str = "user_level") -> int:
    level = _exact_int(value, code, name)
    if not 1 <= level <= 100:
        raise _fail(code, f"{name} must be in 1..100")
    return level


def _token_source(pending: dict) -> dict:
    return {
        "save_id": pending["save_id"],
        "revision": pending["revision"],
        "battle_id": pending["battle_id"],
        "stage_id": pending["stage_id"],
        "area_id": pending["area_id"],
        "hero_ids": pending["hero_ids"],
        "user_level": pending["user_level"],
        "frontier_before": pending["frontier_before"],
        "begin_time": pending["begin_time"],
    }


def _make_token(pending: dict) -> str:
    payload = json.dumps(
        _token_source(pending),
        ensure_ascii=True,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("ascii")
    return hashlib.sha256(payload).hexdigest()


def _clear_stage(frontiers: dict[str, int], area_id: int, stage_id: int) -> dict[str, int]:
    rows = deepcopy(frontiers)
    rows[str(area_id)] = stage_id
    return {key: rows[key] for key in sorted(rows, key=int)}


def _is_cleared(frontiers: dict[str, int] | None, stage_id: int) -> bool:
    if frontiers is None:
        return False
    area_id = STAGE_AREA.get(stage_id)
    if area_id is None:
        return False
    frontier = _frontier_stage(frontiers, area_id)
    return frontier is not None and _frontier_position(area_id, frontier) >= STAGE_INDEX[stage_id]


def _dependency_ready(state: dict, stage_id: int, graph: dict) -> bool:
    frontiers = state["frontiers"]

    # Tower's frozen catalog currently has no cross-chapter prerequisites, but
    # preserve the original server rule if any are added to a future catalog.
    for chapter_id in graph["chapter_pre"]:
        sections = AREA_SECTIONS.get(chapter_id)
        if sections is None or not _is_cleared(frontiers, sections[-1]):
            return False
    for stage_id in graph["pre"]:
        if stage_id not in STAGE_AREA or not _is_cleared(frontiers, stage_id):
            return False

    incoming = [
        candidate
        for candidate, row in STAGE_ROWS.items()
        if stage_id in row["apc_graph"]["next"]
    ]
    if incoming:
        return any(_is_cleared(frontiers, stage_id) for stage_id in incoming)
    if graph["chapter_first"]:
        return True
    previous = graph["previous"]
    return bool(previous and _is_cleared(frontiers, previous))


def _entry_plan(state: dict, stage_id: int, user_level: int) -> dict:
    row = STAGE_ROWS[stage_id]
    graph = row["apc_graph"]
    area_id = STAGE_AREA[stage_id]
    native_level = row["native"]["level"]
    required_level = graph["level"]
    frontier = _frontier_stage(state["frontiers"], area_id)
    if state["frontiers"] is None:
        frontier_position = None
    elif frontier is None or frontier == 0:
        frontier_position = -1
    else:
        frontier_position = _frontier_position(area_id, frontier)
    target_position = STAGE_INDEX[stage_id]
    next_stage_id = None
    if frontier_position is not None and frontier_position + 1 < len(AREA_SECTIONS[area_id]):
        next_stage_id = AREA_SECTIONS[area_id][frontier_position + 1]

    reason: str | None = None
    if native_level != required_level:
        # Catalog validation also checks this on import. Keep a fail-closed
        # guard here so a changed catalog cannot accidentally weaken entry.
        reason = "catalog-level-mismatch"
    elif user_level < required_level:
        reason = "level-too-low"
    elif state["frontiers"] is None:
        reason = "progress-unknown"
    elif frontier_position is not None and frontier_position >= target_position:
        reason = "stage-already-cleared"
    elif frontier_position is None or target_position != frontier_position + 1:
        reason = "frontier-gap"
    elif not _dependency_ready(state, stage_id, graph):
        reason = "dependency-not-cleared"

    return {
        "allowed": reason is None,
        "reason": reason,
        "stage_id": stage_id,
        "area_id": area_id,
        "required_level": required_level,
        "user_level": user_level,
        "frontier_stage": frontier,
        "next_stage_id": next_stage_id,
    }


def _validate_pending(
    raw: object,
    *,
    save_id: str,
    state_revision: int,
    last_time: int,
    frontiers: dict[str, int] | None,
    code: str,
    current: bool,
) -> dict | None:
    if raw is None:
        return None
    pending = _require_exact_keys(raw, PENDING_KEYS, code, "pending")
    token = pending["token"]
    if type(token) is not str or len(token) != 64 or any(ch not in "0123456789abcdef" for ch in token):
        raise _fail(code, "pending token must be lowercase SHA-256 hex")
    pending_save_id = _uuid4(pending["save_id"], code, "pending.save_id")
    if pending_save_id != save_id:
        raise _fail(code, "pending save ID does not match state")
    revision = _uint64(pending["revision"], code, "pending.revision")
    if revision == 0 or revision >= UINT64_MAX:
        raise _fail(code, "pending.revision must leave room for settlement")
    if current and revision != state_revision:
        raise _fail(code, "pending revision does not match state revision")
    if not current and revision > state_revision:
        raise _fail(code, "historical attempt revision exceeds state revision")
    battle_id = _pos_uint64(pending["battle_id"], code, "pending.battle_id")
    stage_id = _pos_uint32(pending["stage_id"], code, "pending.stage_id")
    area_id = _pos_uint32(pending["area_id"], code, "pending.area_id")
    if area_id not in AREA_IDS or STAGE_AREA.get(stage_id) != area_id:
        raise _fail(code, "pending stage does not belong to area")
    heroes = _validate_heroes(pending["hero_ids"], code, "pending.hero_ids")
    level = _user_level(pending["user_level"], code, "pending.user_level")
    before_raw = pending["frontier_before"]
    before = None if before_raw is None else _uint32(before_raw, code, "pending.frontier_before")
    if before != 0 and STAGE_AREA.get(before) != area_id:
        if before is not None:
            raise _fail(code, "pending frontier does not belong to area")
    before_position = -1 if before is None or before == 0 else _frontier_position(area_id, before)
    if before_position < -1 or STAGE_INDEX[stage_id] != before_position + 1:
        raise _fail(code, "pending stage is not the next floor after its bound frontier")
    begin_time = _pos_uint32(pending["begin_time"], code, "pending.begin_time")
    if begin_time > last_time or (current and begin_time != last_time):
        raise _fail(code, "pending begin time does not match state time")
    graph = STAGE_ROWS[stage_id]["apc_graph"]
    if level < graph["level"] or STAGE_ROWS[stage_id]["native"]["level"] != graph["level"]:
        raise _fail(code, "pending user level does not meet frozen stage level")
    if frontiers is not None and not _dependency_ready({"frontiers": frontiers}, stage_id, graph):
        raise _fail(code, "pending stage prerequisites are not cleared")
    if current:
        if frontiers is None or _frontier_stage(frontiers, area_id) != before:
            raise _fail(code, "pending frontier does not match state")
        plan = _entry_plan(state={"frontiers": frontiers}, stage_id=stage_id, user_level=level)
        if not plan["allowed"]:
            raise _fail(code, f"pending entry is no longer valid: {plan['reason']}")

    cleaned = {
        "token": token,
        "save_id": pending_save_id,
        "revision": revision,
        "battle_id": battle_id,
        "stage_id": stage_id,
        "area_id": area_id,
        "hero_ids": heroes,
        "user_level": level,
        "frontier_before": before,
        "begin_time": begin_time,
    }
    if _make_token(cleaned) != token:
        raise _fail(code, "pending token binding is invalid")
    return cleaned


def _validate_last_resolution(
    raw: object,
    *,
    save_id: str,
    state_revision: int,
    last_time: int,
    frontiers: dict[str, int] | None,
    code: str,
) -> dict | None:
    if raw is None:
        return None
    resolution = _require_exact_keys(raw, LAST_RESOLUTION_KEYS, code, "last_resolution")
    attempt = _validate_pending(
        resolution["attempt"],
        save_id=save_id,
        state_revision=state_revision,
        last_time=last_time,
        frontiers=frontiers,
        code=code,
        current=False,
    )
    outcome = _exact_int(resolution["outcome"], code, "last_resolution.outcome")
    if outcome not in (OUTCOME_WIN, OUTCOME_LOSS):
        raise _fail(code, "last_resolution outcome must be win(1) or loss(3)")
    elapsed_ms = _uint32(resolution["elapsed_ms"], code, "last_resolution.elapsed_ms")
    dead_count = _uint32(resolution["dead_count"], code, "last_resolution.dead_count")
    settled_revision = _uint64(resolution["settled_revision"], code, "last_resolution.settled_revision")
    settled_time = _pos_uint32(resolution["settled_time"], code, "last_resolution.settled_time")
    if settled_revision != attempt["revision"] + 1 or settled_revision > state_revision:
        raise _fail(code, "last_resolution revision chain is invalid")
    if settled_time < attempt["begin_time"] or settled_time > last_time:
        raise _fail(code, "last_resolution time chain is invalid")
    if frontiers is None:
        raise _fail(code, "last_resolution cannot exist with unknown progress")
    expected_frontier = attempt["stage_id"] if outcome == OUTCOME_WIN else attempt["frontier_before"]
    if _frontier_stage(frontiers, attempt["area_id"]) != expected_frontier:
        raise _fail(code, "last_resolution does not match current area frontier")
    return {
        "attempt": attempt,
        "outcome": outcome,
        "elapsed_ms": elapsed_ms,
        "dead_count": dead_count,
        "settled_revision": settled_revision,
        "settled_time": settled_time,
    }


def validate(state: object) -> dict:
    """Validate the version-1 finite DTO and return a detached copy."""
    if type(state) is not dict:
        raise _fail("invalid-state", "state must be dict")
    _check_wire_size(state, "invalid-state", "state")
    obj = _require_exact_keys(state, STATE_KEYS, "invalid-state", "state")
    version = _exact_int(obj["version"], "invalid-state", "version")
    if version != STATE_VERSION:
        raise _fail("invalid-state", f"unsupported version {version}")
    save_id = _uuid4(obj["save_id"], "invalid-state", "save_id")
    revision = _uint64(obj["revision"], "invalid-state", "revision")
    last_time = _uint32(obj["last_time"], "invalid-state", "last_time")
    origin = obj["origin"]
    if type(origin) is not str or origin not in {"fresh", "captured", "missing_legacy"}:
        raise _fail("invalid-state", "origin must be fresh, captured, or missing_legacy")
    frontiers = _validate_frontiers(obj["frontiers"], "invalid-state")
    if origin == "missing_legacy":
        if frontiers is not None:
            raise _fail("invalid-state", "missing_legacy frontiers must remain None")
    elif frontiers is None:
        raise _fail("invalid-state", f"{origin} frontiers must be known")
    if origin == "fresh" and any(stage_id == 0 for stage_id in frontiers.values()):
        raise _fail("invalid-state", "fresh origin cannot contain captured unstarted rows")

    # A temporary shell with only the progress field is sufficient for
    # validating a pending entry's read-only plan.
    pending = _validate_pending(
        obj["pending"],
        save_id=save_id,
        state_revision=revision,
        last_time=last_time,
        frontiers=frontiers,
        code="invalid-state",
        current=True,
    )
    last_resolution = _validate_last_resolution(
        obj["last_resolution"],
        save_id=save_id,
        state_revision=revision,
        last_time=last_time,
        frontiers=frontiers,
        code="invalid-state",
    )
    if origin == "missing_legacy" and (pending is not None or last_resolution is not None or revision != 0):
        raise _fail("invalid-state", "missing_legacy cannot contain actions")
    if pending is not None and last_resolution is not None:
        if pending["revision"] <= last_resolution["settled_revision"]:
            raise _fail("invalid-state", "pending attempt must follow last resolution")
        if pending["battle_id"] == last_resolution["attempt"]["battle_id"]:
            raise _fail("invalid-state", "pending battle ID reuses last resolution")
        if pending["begin_time"] < last_resolution["settled_time"]:
            raise _fail("invalid-state", "pending time precedes last resolution")
    if pending is not None and pending["begin_time"] != last_time:
        raise _fail("invalid-state", "state time must end at pending begin")
    if pending is None and last_resolution is not None:
        if revision != last_resolution["settled_revision"]:
            raise _fail("invalid-state", "state revision must end at last resolution")
        if last_time != last_resolution["settled_time"]:
            raise _fail("invalid-state", "state time must end at last resolution")
    if pending is None and last_resolution is None and revision != 0:
        raise _fail("invalid-state", "state without actions must have revision zero")

    cleaned = {
        "version": STATE_VERSION,
        "save_id": save_id,
        "revision": revision,
        "last_time": last_time,
        "origin": origin,
        "frontiers": frontiers,
        "pending": pending,
        "last_resolution": last_resolution,
    }
    _check_wire_size(cleaned, "invalid-state", "state")
    return cleaned


def init(
    origin: str,
    provider41001: object = None,
    *,
    save_id: str,
    last_time: int = 0,
) -> dict:
    """Create a new DTO without clock or UUID generation.

    ``provider41001`` is the full 41001 value
    ``{"info_list": [{"area": int, "stage": int}, ...]}`` for a captured
    origin, ``None`` for fresh or absent-legacy origins. The caller supplies
    UUID4 and last_time.
    """
    if type(origin) is not str or origin not in {"fresh", "captured", "missing_legacy"}:
        raise _fail("invalid-init", "origin must be fresh, captured, or missing_legacy")
    save_id = _uuid4(save_id, "invalid-init", "save_id")
    last_time = _uint32(last_time, "invalid-init", "last_time")
    if origin == "fresh":
        if provider41001 is not None:
            raise _fail("invalid-init", "fresh origin requires provider41001=None")
        frontiers = {}
    elif origin == "captured":
        if provider41001 is None:
            raise _fail("invalid-init", "captured origin requires an explicit provider object")
        _check_wire_size(provider41001, "invalid-init", "provider41001")
        frontiers = _frontiers_from_provider(provider41001, "invalid-init")
    else:
        if provider41001 is not None:
            raise _fail("invalid-init", "missing_legacy origin requires provider41001=None")
        frontiers = None

    state = {
        "version": STATE_VERSION,
        "save_id": save_id,
        "revision": 0,
        "last_time": last_time,
        "origin": origin,
        "frontiers": frontiers,
        "pending": None,
        "last_resolution": None,
    }
    return validate(state)


def render(state: object) -> dict | None:
    """Return the full detached 41001 provider, or ``None`` if legacy-unknown."""
    clean = validate(state)
    if clean["frontiers"] is None:
        return None
    rows = [
        {"area": int(area_key), "stage": clean["frontiers"][area_key]}
        for area_key in sorted(clean["frontiers"], key=int)
    ]
    return {"info_list": rows}


def get_frontiers(state: object) -> dict[str, int] | None:
    """Return detached current frontiers (``None`` means unknown legacy)."""
    return deepcopy(validate(state)["frontiers"])


def get_pending(state: object) -> dict | None:
    """Return the detached current pending attempt, if any."""
    return deepcopy(validate(state)["pending"])


def get_last_resolution(state: object) -> dict | None:
    """Return the detached most recent resolution, if any."""
    return deepcopy(validate(state)["last_resolution"])


def entry_plan(state: object, stage_id: object, user_level: object) -> dict:
    """Return a read-only entry decision for a native Tower stage.

    Invalid values and unknown stages raise ``ValueError``.  A known but
    blocked floor returns ``allowed=False`` and a stable ``reason`` code.
    """
    clean = validate(state)
    stage_id = _pos_uint32(stage_id, "invalid-entry", "stage_id")
    user_level = _user_level(user_level, "invalid-entry")
    if stage_id not in STAGE_IDS:
        raise _fail("invalid-entry", f"unknown Tower stage {stage_id}")
    return deepcopy(_entry_plan(clean, stage_id, user_level))


def _next_revision(revision: int, code: str) -> int:
    if revision >= UINT64_MAX:
        raise _fail(code, "revision overflow")
    return revision + 1


def _parse_action(action: object, body: object) -> tuple[str, dict]:
    if type(action) is not str or action not in {"begin", "settle"}:
        raise _fail("invalid-action", "action must be begin or settle")
    expected = BEGIN_BODY_KEYS if action == "begin" else SETTLE_BODY_KEYS
    clean_body = _require_exact_keys(body, expected, "invalid-action", f"{action}.body")
    _check_wire_size({"action": action, "body": clean_body}, "invalid-action", "action")
    return action, clean_body


def _begin(clean: dict, body: dict, now: int) -> tuple[dict, dict]:
    stage_id = _pos_uint32(body["stage_id"], "invalid-begin", "stage_id")
    if stage_id not in STAGE_IDS:
        raise _fail("invalid-begin", f"unknown Tower stage {stage_id}")
    battle_id = _pos_uint64(body["battle_id"], "invalid-begin", "battle_id")
    hero_ids = _validate_heroes(body["hero_ids"], "invalid-begin", "hero_ids")
    user_level = _user_level(body["user_level"], "invalid-begin")
    plan = _entry_plan(clean, stage_id, user_level)
    if not plan["allowed"]:
        raise _fail("entry-denied", str(plan["reason"]))

    current = clean["pending"]
    last_resolution = clean["last_resolution"]
    if current is not None and current["battle_id"] == battle_id:
        raise _fail("duplicate-battle", "battle ID matches current pending attempt")
    if last_resolution is not None and last_resolution["attempt"]["battle_id"] == battle_id:
        raise _fail("duplicate-battle", "battle ID matches last resolution")

    revision = _next_revision(clean["revision"], "invalid-begin")
    if revision == UINT64_MAX:
        # A begin is a two-step transaction: reserve revision space for the
        # mandatory settle edge so an accepted attempt can always resolve.
        raise _fail("invalid-begin", "revision overflow would prevent settlement")
    area_id = STAGE_AREA[stage_id]
    frontier_before = _frontier_stage(clean["frontiers"], area_id)
    pending = {
        "token": "",
        "save_id": clean["save_id"],
        "revision": revision,
        "battle_id": battle_id,
        "stage_id": stage_id,
        "area_id": area_id,
        "hero_ids": hero_ids,
        "user_level": user_level,
        "frontier_before": frontier_before,
        "begin_time": now,
    }
    pending["token"] = _make_token(pending)
    new_state = deepcopy(clean)
    new_state["revision"] = revision
    new_state["last_time"] = now
    new_state["pending"] = pending
    new_state = validate(new_state)
    effect = {
        "action": "begin",
        "changed": True,
        "rewards": [],
        "pending_token": pending["token"],
    }
    _check_wire_size(effect, "invalid-effect", "effect")
    return new_state, effect


def _settle(clean: dict, body: dict, now: int) -> tuple[dict, dict]:
    token = body["token"]
    if type(token) is not str or len(token) != 64 or any(ch not in "0123456789abcdef" for ch in token):
        raise _fail("invalid-settle", "token must be lowercase SHA-256 hex")
    outcome = _exact_int(body["outcome"], "invalid-settle", "outcome")
    if outcome not in (OUTCOME_WIN, OUTCOME_LOSS):
        raise _fail("invalid-settle", "outcome must be win(1) or loss(3)")
    elapsed_ms = _uint32(body["elapsed_ms"], "invalid-settle", "elapsed_ms")
    dead_count = _uint32(body["dead_count"], "invalid-settle", "dead_count")
    pending = clean["pending"]
    if pending is None:
        last_resolution = clean["last_resolution"]
        if last_resolution is not None and last_resolution["attempt"]["token"] == token:
            raise _fail("duplicate-result", "token already has the last resolution")
        raise _fail("stale-result", "no matching pending attempt")
    if pending["token"] != token:
        raise _fail("stale-result", "token does not match current pending attempt")

    revision = _next_revision(clean["revision"], "invalid-settle")
    last_resolution = {
        "attempt": deepcopy(pending),
        "outcome": outcome,
        "elapsed_ms": elapsed_ms,
        "dead_count": dead_count,
        "settled_revision": revision,
        "settled_time": now,
    }
    new_state = deepcopy(clean)
    new_state["revision"] = revision
    new_state["last_time"] = now
    new_state["pending"] = None
    new_state["last_resolution"] = last_resolution

    effect = {
        "action": "settle",
        "changed": True,
        "rewards": [],
        "pending_token": None,
    }
    if outcome == OUTCOME_WIN:
        new_state["frontiers"] = _clear_stage(
            clean["frontiers"], pending["area_id"], pending["stage_id"]
        )
        effect["rewards"] = deepcopy(STAGE_ROWS[pending["stage_id"]]["rewards"])
        effect["clear_fact"] = {
            "kind": "tower_stage_clear",
            "area_id": pending["area_id"],
            "stage_id": pending["stage_id"],
            "battle_id": pending["battle_id"],
        }

    new_state = validate(new_state)
    if outcome == OUTCOME_WIN:
        effect["provider41001"] = render(new_state)
    _check_wire_size(effect, "invalid-effect", "effect")
    return new_state, effect


def apply(state: object, action: object, body: object, now: object) -> tuple[dict, dict]:
    """Apply an exact ``begin`` or ``settle`` action at caller-supplied time.

    ``now`` must be a positive uint32 at least the state's ``last_time``. An
    accepted action writes that time; begin also binds it into the attempt
    token. The input state and body are never modified. Begin replaces an
    abandoned pending attempt, but battle IDs matching the current pending or
    the last resolution are rejected. Settlement requires the active token.
    """
    clean = validate(state)
    kind, clean_body = _parse_action(action, body)
    now = _pos_uint32(now, "invalid-time", "now")
    if now < clean["last_time"]:
        raise _fail("clock-rollback", "now precedes state last_time")
    if kind == "begin":
        return _begin(clean, clean_body, now)
    return _settle(clean, clean_body, now)


__all__ = [
    "AREA_IDS",
    "AREA_SECTIONS",
    "CONTRACT_DOCUMENT",
    "LAST_RESOLUTION_KEYS",
    "MAX_STATE_BYTES",
    "OUTCOME_LOSS",
    "OUTCOME_WIN",
    "PENDING_KEYS",
    "RULES_DOCUMENT",
    "RULES_SHA256",
    "STATE_KEYS",
    "STATE_VERSION",
    "STAGE_IDS",
    "UINT32_MAX",
    "UINT64_MAX",
    "apply",
    "entry_plan",
    "get_frontiers",
    "get_last_resolution",
    "get_pending",
    "init",
    "render",
    "validate",
]
