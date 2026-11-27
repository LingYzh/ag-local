"""Bounded pure state engine for the native Hodur activity.

This module intentionally has no persistence, transport, clock, roster, or task
claim dependencies. Callers supply an integer timestamp and a battle ID.
"""

from copy import deepcopy
from hashlib import sha256
import json
import uuid

from v5_server.business import h09_hodur_data as _data


ACTIVITY_ID = 3941101
VERSION = 1
U32_MAX = 0xFFFFFFFF
U64_MAX = 0xFFFFFFFFFFFFFFFF
MAX_STATE_BYTES = 128 * 1024
ORIGINS = frozenset({"fresh", "captured", "missing_legacy"})

_PROJECTIONS = _data.get_native_projections()
_CHAPTERS = {int(key): value for key, value in _PROJECTIONS["chapters"].items()}
_STAGES = {int(key): value for key, value in _PROJECTIONS["stages"].items()}
_EVENTS = {int(key): value for key, value in _PROJECTIONS["events"].items()}
_OPTIONS = {int(key): value for key, value in _PROJECTIONS["options"].items()}
_AFFIXES = {int(key): value for key, value in _PROJECTIONS["affixes"].items()}
_NORMAL_CHAPTERS = tuple(chapter for chapter, row in sorted(_CHAPTERS.items()) if row["chapter_type"] == 1)
_CHALLENGE_CHAPTER = next(chapter for chapter, row in _CHAPTERS.items() if row["chapter_type"] == 2)
_NORMAL_STAGE_IDS = frozenset(stage for stage, row in _STAGES.items() if row["chapter_id"] in _NORMAL_CHAPTERS)
_CHALLENGE_STAGE_IDS = tuple(_CHAPTERS[_CHALLENGE_CHAPTER]["stages"])
_OPTION_EVENT = {option: event for event, row in _EVENTS.items() for option in row["options"]}
_EVENT_CHAPTER = {}
for _stage_id, _stage_row in _STAGES.items():
    _event_lock = _stage_row["event_lock"]
    if _event_lock:
        _EVENT_CHAPTER[_event_lock] = _stage_row["chapter_id"]
for _event_id, _event_row in _EVENTS.items():
    if _event_id not in _EVENT_CHAPTER:
        _condition = int(_event_row["condition"])
        if _condition:
            _EVENT_CHAPTER[_event_id] = _STAGES[_condition]["chapter_id"]
        else:
            _EVENT_CHAPTER[_event_id] = next(
                chapter for chapter, row in _CHAPTERS.items()
                if chapter != _CHALLENGE_CHAPTER and any(
                    option in row.get("options", []) for option in _event_row["options"]
                )
            ) if any("options" in row for row in _CHAPTERS.values()) else 0

_SCORING = _data.get_scoring_calibration()
_TASKS = tuple(_data.get_resident_tasks())

RULES_DOCUMENT = json.dumps(
    {
        "engine": "h09_hodur_v1",
        "data_sha256": _data.DATA_SHA256,
        "policy": {
            "history_unlock": "previous_normal_chapter_stage_key_presence",
            "current_unlock": "same_run_previous_result_one_and_event_option",
            "normal_reset": "retain_stage_keys_as_zero_and_events_ever",
            "challenge_score": "private_reward_calibrated_v1_local_compatibility_only",
            "challenge_affixes": "unique_known_ids",
            "challenge_token": "save_revision_generation_battle_stage_team_affixes",
            "side_effects": "no_inventory_grants_or_task_claims",
        },
    },
    sort_keys=True,
    separators=(",", ":"),
)
RULES_SHA256 = sha256(RULES_DOCUMENT.encode("ascii")).hexdigest()


class HodurError(ValueError):
    """Invalid Hodur state, action, or captured input."""


def _fail(reason):
    raise HodurError(reason)


def _is_int(value):
    return type(value) is int


def _uint(value, name, maximum=U32_MAX, minimum=0):
    if not _is_int(value) or not minimum <= value <= maximum:
        _fail(f"{name}-must-be-integer-in-{minimum}..{maximum}")
    return value


def _exact_keys(value, required, optional=(), name="object"):
    if type(value) is not dict:
        _fail(f"{name}-must-be-object")
    keys = set(value)
    required = set(required)
    optional = set(optional)
    if not required <= keys or keys - required - optional:
        _fail(f"{name}-fields-invalid")


def _canonical_uuid(value):
    if type(value) is not str:
        _fail("save-id-must-be-canonical-uuid")
    try:
        parsed = uuid.UUID(value)
    except (ValueError, AttributeError):
        _fail("save-id-must-be-canonical-uuid")
    if str(parsed) != value:
        _fail("save-id-must-be-canonical-uuid")
    return value


def _plain_json_size(value, name):
    try:
        encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    except (TypeError, ValueError, OverflowError):
        _fail(f"{name}-not-json-like")
    if len(encoded) > MAX_STATE_BYTES:
        _fail(f"{name}-exceeds-128-kib")


def _chapter_key(chapter_id):
    return str(chapter_id)


def _stage_key(stage_id):
    return str(stage_id)


def _empty_normal(chapter_id):
    return {
        "chapter_id": chapter_id,
        "generation": 0,
        "options": [],
        "heroes": [],
        "clears": {},
        "events_ever": [],
    }


def _empty_challenge():
    return {
        "active": False,
        "generation": 0,
        "resume_blocked": "",
        "affixes": [],
        "heroes": [],
        "scores": {},
        "stage_best": {},
        "best_score": 0,
        "best_affixes": 0,
        "last_status": [],
        "last_stage": 0,
        "last_result": 0,
        "score_list": [0, 0, 0, 0],
        "retry_stage": 0,
    }


def _empty_state(save_id, now, origin):
    return {
        "version": VERSION,
        "save_id": save_id,
        "revision": 0,
        "last_time": now,
        "origin": origin,
        "normal": {str(chapter): _empty_normal(chapter) for chapter in _NORMAL_CHAPTERS},
        "challenge": _empty_challenge(),
        "pending": None,
        "last_resolution": None,
    }


def _valid_hp_rows(rows, name, *, allow_empty=True):
    if type(rows) is not list or (not allow_empty and not rows) or len(rows) > 3:
        _fail(f"{name}-must-have-zero-to-three-rows")
    seen = set()
    clean = []
    for row in rows:
        _exact_keys(row, ("hero_id", "hero_blood", "hero_max_blood"), name=name + "-row")
        hero_id = _uint(row["hero_id"], name + "-hero-id", minimum=1)
        hp = _uint(row["hero_blood"], name + "-hero-blood")
        maximum = _uint(row["hero_max_blood"], name + "-hero-max-blood", minimum=1)
        if hp > maximum or hero_id in seen:
            _fail(f"{name}-row-duplicate-or-hp-invalid")
        seen.add(hero_id)
        clean.append({"hero_id": hero_id, "hero_blood": hp, "hero_max_blood": maximum})
    return clean


def _valid_refs(refs, name, *, allow_empty=False):
    if type(refs) is not list or len(refs) > 3 or (not allow_empty and not refs):
        _fail(f"{name}-must-have-one-to-three-references")
    clean = []
    seen = set()
    for ref in refs:
        ref = _uint(ref, name + "-reference", minimum=1)
        if ref in seen:
            _fail(f"{name}-duplicate-reference")
        clean.append(ref)
        seen.add(ref)
    return clean


def _valid_id_list(values, allowed, name, *, maximum=None, sort=False):
    if type(values) is not list or (maximum is not None and len(values) > maximum):
        _fail(f"{name}-must-be-bounded-list")
    seen = set()
    clean = []
    for value in values:
        value = _uint(value, name + "-id", minimum=1)
        if value not in allowed or value in seen:
            _fail(f"{name}-unknown-or-duplicate-id")
        seen.add(value)
        clean.append(value)
    return sorted(clean) if sort else clean


def _validate_option_selection(chapter_id, options, events_ever):
    if type(options) is not list or len(options) > len(_EVENTS):
        _fail("normal-options-invalid")
    seen_events = set()
    for option_id in options:
        option_id = _uint(option_id, "normal-option-id", minimum=1)
        event_id = _OPTION_EVENT.get(option_id)
        if event_id is None or _EVENT_CHAPTER.get(event_id) != chapter_id or event_id in seen_events:
            _fail("normal-option-chapter-or-event-invalid")
        seen_events.add(event_id)
    if type(events_ever) is not list or len(events_ever) > len(_EVENTS):
        _fail("normal-events-ever-invalid")
    seen = set()
    for event_id in events_ever:
        event_id = _uint(event_id, "normal-event-id", minimum=1)
        if event_id not in _EVENTS or _EVENT_CHAPTER.get(event_id) != chapter_id or event_id in seen:
            _fail("normal-event-ever-chapter-or-duplicate-invalid")
        seen.add(event_id)
    if not seen_events <= seen:
        _fail("normal-selected-event-missing-from-ever-set")
    if events_ever != sorted(events_ever):
        _fail("normal-events-ever-not-canonical")


def _normal_progress_keys(record):
    return set(record["clears"])


def _validate_state_inner(state):
    _exact_keys(
        state,
        ("version", "save_id", "revision", "last_time", "origin", "normal", "challenge", "pending", "last_resolution"),
        name="state",
    )
    if state["version"] != VERSION or not _is_int(state["version"]):
        _fail("unsupported-state-version")
    _canonical_uuid(state["save_id"])
    _uint(state["revision"], "revision")
    _uint(state["last_time"], "last-time", minimum=1)
    if type(state["origin"]) is not str or state["origin"] not in ORIGINS:
        _fail("origin-invalid")
    normal = state["normal"]
    if type(normal) is not dict or set(normal) != {str(chapter) for chapter in _NORMAL_CHAPTERS}:
        _fail("normal-chapter-set-invalid")
    for chapter_id in _NORMAL_CHAPTERS:
        record = normal[str(chapter_id)]
        _exact_keys(record, ("chapter_id", "generation", "options", "heroes", "clears", "events_ever"), name="normal-record")
        if record["chapter_id"] != chapter_id or not _is_int(record["chapter_id"]):
            _fail("normal-chapter-id-invalid")
        _uint(record["generation"], "normal-generation")
        _validate_option_selection(chapter_id, record["options"], record["events_ever"])
        _valid_hp_rows(record["heroes"], "normal-heroes")
        clears = record["clears"]
        if type(clears) is not dict or len(clears) > len(_CHAPTERS[chapter_id]["stages"]):
            _fail("normal-clears-invalid")
        allowed_stages = set(_CHAPTERS[chapter_id]["stages"])
        for key, result in clears.items():
            if type(key) is not str or len(key) > 10 or not key.isdecimal() or str(int(key)) != key or int(key) not in allowed_stages:
                _fail("normal-clear-stage-invalid")
            if not _is_int(result) or result not in (0, 1):
                _fail("normal-clear-result-invalid")
    _validate_challenge(state["challenge"])
    _validate_pending(state)
    _validate_resolution(state["last_resolution"])
    _plain_json_size(state, "state")


def _validate_score_map(value, name, *, positive=False):
    if type(value) is not dict or len(value) > len(_CHALLENGE_STAGE_IDS):
        _fail(f"{name}-invalid")
    for key, score in value.items():
        if type(key) is not str or len(key) > 10 or not key.isdecimal() or str(int(key)) != key or int(key) not in _CHALLENGE_STAGE_IDS:
            _fail(f"{name}-stage-invalid")
        _uint(score, name + "-score", minimum=1 if positive else 0)


def _validate_challenge(challenge):
    _exact_keys(
        challenge,
        ("active", "generation", "resume_blocked", "affixes", "heroes", "scores", "stage_best", "best_score",
         "best_affixes", "last_status", "last_stage", "last_result", "score_list", "retry_stage"),
        name="challenge-record",
    )
    if type(challenge["active"]) is not bool:
        _fail("challenge-active-invalid")
    _uint(challenge["generation"], "challenge-generation")
    blocked = challenge["resume_blocked"]
    if type(blocked) is not str or len(blocked) > 128:
        _fail("challenge-resume-block-invalid")
    canonical_affixes = _valid_id_list(challenge["affixes"], _AFFIXES, "challenge-affixes", maximum=len(_AFFIXES), sort=True)
    if challenge["affixes"] != canonical_affixes:
        _fail("challenge-affixes-not-canonical")
    _valid_hp_rows(challenge["heroes"], "challenge-heroes")
    _valid_hp_rows(challenge["last_status"], "challenge-last-status")
    _validate_score_map(challenge["scores"], "challenge-current-scores", positive=True)
    _validate_score_map(challenge["stage_best"], "challenge-stage-best", positive=True)
    _uint(challenge["best_score"], "challenge-best-score")
    _uint(challenge["best_affixes"], "challenge-best-affixes", maximum=len(_AFFIXES))
    last_stage = challenge["last_stage"]
    retry_stage = challenge["retry_stage"]
    if not _is_int(last_stage) or (last_stage != 0 and last_stage not in _CHALLENGE_STAGE_IDS):
        _fail("challenge-last-stage-invalid")
    if not _is_int(retry_stage) or (retry_stage != 0 and retry_stage not in _CHALLENGE_STAGE_IDS):
        _fail("challenge-retry-stage-invalid")
    if not _is_int(challenge["last_result"]) or challenge["last_result"] not in (0, 1):
        _fail("challenge-last-result-invalid")
    score_list = challenge["score_list"]
    if type(score_list) is not list or len(score_list) != 4:
        _fail("challenge-score-parts-invalid")
    for part in score_list:
        _uint(part, "challenge-score-part")
    current_total = sum(challenge["scores"].values())
    if current_total > U32_MAX:
        _fail("challenge-current-total-overflow")
    keys = set(challenge["scores"])
    prefix = {_stage_key(stage) for stage in _CHALLENGE_STAGE_IDS[:len(keys)]}
    if challenge["active"] and not blocked and keys != prefix:
        _fail("challenge-current-scores-not-prefix")
    if not challenge["active"]:
        if (challenge["affixes"] or challenge["heroes"] or challenge["scores"] or challenge["last_status"]
                or last_stage or challenge["last_result"] or retry_stage or score_list != [0, 0, 0, 0] or blocked):
            _fail("inactive-challenge-has-current-run-data")
    else:
        if not challenge["heroes"] and not blocked:
            _fail("active-challenge-team-missing")
        if retry_stage and not challenge["last_status"] and not blocked:
            _fail("challenge-retry-status-missing")
        if challenge["last_stage"] == 0 and keys and not blocked:
            _fail("active-challenge-score-prefix-without-last-stage")


def _validate_pending(state):
    pending = state["pending"]
    if pending is None:
        return
    _exact_keys(
        pending,
        ("token", "kind", "battle_id", "activity_id", "chapter_id", "stage_id", "generation", "state_revision",
         "team", "affixes", "before", "retry"),
        name="pending-attempt",
    )
    token = pending["token"]
    if type(token) is not str or len(token) != 64 or any(char not in "0123456789abcdef" for char in token):
        _fail("pending-token-invalid")
    if type(pending["kind"]) is not str or pending["kind"] not in ("normal", "challenge"):
        _fail("pending-kind-invalid")
    _uint(pending["battle_id"], "pending-battle-id", maximum=U64_MAX, minimum=1)
    if pending["activity_id"] != ACTIVITY_ID or not _is_int(pending["activity_id"]):
        _fail("pending-activity-invalid")
    _uint(pending["generation"], "pending-generation")
    if pending["state_revision"] != state["revision"] or not _is_int(pending["state_revision"]):
        _fail("pending-revision-stale")
    if type(pending["retry"]) is not bool:
        _fail("pending-retry-invalid")
    team = _valid_refs(pending["team"], "pending-team", allow_empty=pending["kind"] == "normal")
    affixes = _valid_id_list(pending["affixes"], _AFFIXES, "pending-affixes", maximum=len(_AFFIXES), sort=True)
    if pending["affixes"] != affixes:
        _fail("pending-affixes-not-canonical")
    before = _valid_hp_rows(pending["before"], "pending-before")
    if pending["kind"] == "normal":
        chapter_id = pending["chapter_id"]
        stage_id = pending["stage_id"]
        if (not _is_int(chapter_id) or not _is_int(stage_id) or chapter_id not in _NORMAL_CHAPTERS
                or _STAGES.get(stage_id, {}).get("chapter_id") != chapter_id):
            _fail("pending-normal-stage-invalid")
        if pending["generation"] != state["normal"][str(chapter_id)]["generation"]:
            _fail("pending-normal-generation-stale")
        if pending["affixes"] or pending["retry"]:
            _fail("pending-normal-fields-invalid")
        configured_team = sorted({int(row["standard_id"]) for row in (_data.get_battle_trial_refs(stage_id) or [])})
        if set(team) != set(configured_team) or before:
            _fail("pending-normal-team-binding-invalid")
    else:
        if (not _is_int(pending["chapter_id"]) or not _is_int(pending["stage_id"])
                or pending["chapter_id"] != _CHALLENGE_CHAPTER or pending["stage_id"] not in _CHALLENGE_STAGE_IDS):
            _fail("pending-challenge-stage-invalid")
        challenge = state["challenge"]
        if not challenge["active"] or pending["generation"] != challenge["generation"]:
            _fail("pending-challenge-generation-stale")
        if affixes != challenge["affixes"] or not team:
            _fail("pending-challenge-binding-invalid")
        if len(before) != len(challenge["heroes"]):
            _fail("pending-challenge-hp-baseline-invalid")
        before_ids = {row["hero_id"] for row in before}
        if before_ids != {row["hero_id"] for row in challenge["heroes"]}:
            _fail("pending-challenge-team-baseline-mismatch")
        if {row["hero_id"] for row in before if row["hero_blood"] > 0} != set(team):
            _fail("pending-challenge-living-team-binding-invalid")
        if pending["retry"] != (challenge["retry_stage"] == pending["stage_id"]):
            _fail("pending-challenge-retry-binding-invalid")
    token_context = {key: value for key, value in pending.items() if key != "token"}
    if pending["token"] != _token_for(state, token_context):
        _fail("pending-token-binding-invalid")


def _validate_resolution(value):
    if value is None:
        return
    _exact_keys(value, ("action", "battle_id", "stage_id", "result", "score", "token"), name="last-resolution")
    if value["action"] not in ("normal_result", "challenge_result") or type(value["action"]) is not str:
        _fail("last-resolution-action-invalid")
    _uint(value["battle_id"], "last-resolution-battle-id", maximum=U64_MAX, minimum=1)
    stage_id = value["stage_id"]
    if not _is_int(stage_id) or stage_id not in _STAGES:
        _fail("last-resolution-stage-invalid")
    if (value["action"] == "normal_result" and stage_id not in _NORMAL_STAGE_IDS) or (
            value["action"] == "challenge_result" and stage_id not in _CHALLENGE_STAGE_IDS):
        _fail("last-resolution-action-stage-mismatch")
    _uint(value["result"], "last-resolution-result", maximum=1)
    _uint(value["score"], "last-resolution-score")
    token = value["token"]
    if type(token) is not str or len(token) != 64 or any(char not in "0123456789abcdef" for char in token):
        _fail("last-resolution-token-invalid")


def validate(state):
    """Validate a complete version 1 DTO. Return True when it is valid."""
    _validate_state_inner(state)
    return True


def _as_uint_id(value, name, allowed):
    value = _uint(value, name, minimum=1)
    if value not in allowed:
        _fail(f"{name}-unknown")
    return value


def _normal_record_from_capture(chapter_id, source, *, native=None):
    record = _empty_normal(chapter_id)
    if source is not None:
        _exact_keys(source, (), ("chapter_id", "generation", "options", "heroes", "clears", "events_ever"), name="captured-normal")
        if "chapter_id" in source and (not _is_int(source["chapter_id"]) or source["chapter_id"] != chapter_id):
            _fail("captured-normal-chapter-mismatch")
        if "generation" in source:
            record["generation"] = _uint(source["generation"], "captured-normal-generation")
        if "options" in source:
            options = source["options"]
            if type(options) is not list or len(options) > len(_EVENTS):
                _fail("captured-normal-options-invalid")
            record["options"] = deepcopy(options)
        if "heroes" in source:
            record["heroes"] = _valid_hp_rows(source["heroes"], "captured-normal-heroes")
        if "clears" in source:
            clears = source["clears"]
            if type(clears) is not dict or len(clears) > len(_CHAPTERS[chapter_id]["stages"]):
                _fail("captured-normal-clears-invalid")
            record["clears"] = deepcopy(clears)
        if "events_ever" in source:
            events_ever = source["events_ever"]
            if type(events_ever) is not list or len(events_ever) > len(_EVENTS):
                _fail("captured-normal-events-ever-invalid")
            record["events_ever"] = deepcopy(events_ever)
    if native is not None:
        _exact_keys(native, (), ("normal_stage_id", "normal_option_info", "normal_hero_stage_info", "normal_boss_id_list"), name="captured-native-normal")
        if native.get("normal_stage_id", chapter_id) != chapter_id:
            _fail("captured-native-normal-chapter-mismatch")
        if "normal_option_info" in native:
            if type(native["normal_option_info"]) is not list or len(native["normal_option_info"]) > len(_EVENTS):
                _fail("captured-native-normal-options-invalid")
            record["options"] = deepcopy(native["normal_option_info"])
        if "normal_hero_stage_info" in native:
            record["heroes"] = _valid_hp_rows(native["normal_hero_stage_info"], "captured-native-normal-heroes")
        if "normal_boss_id_list" in native:
            clears = {}
            rows = native["normal_boss_id_list"]
            if type(rows) is not list or len(rows) > len(_CHAPTERS[chapter_id]["stages"]):
                _fail("captured-native-normal-clears-invalid")
            for row in rows:
                _exact_keys(row, ("boss_id", "result"), name="captured-native-normal-clear")
                stage_id = _as_uint_id(row["boss_id"], "captured-normal-boss", set(_CHAPTERS[chapter_id]["stages"]))
                result = _uint(row["result"], "captured-normal-result", maximum=1)
                if str(stage_id) in clears:
                    _fail("captured-native-normal-clear-duplicate")
                clears[str(stage_id)] = result
            record["clears"] = clears
    if type(record["events_ever"]) is list and type(record["options"]) is list:
        if any(not _is_int(event_id) for event_id in record["events_ever"]):
            _fail("captured-normal-events-ever-invalid")
        if len(set(record["events_ever"])) != len(record["events_ever"]):
            _fail("captured-normal-events-ever-duplicate")
        represented = {_OPTION_EVENT[option] for option in record["options"] if _is_int(option) and option in _OPTION_EVENT}
        record["events_ever"] = sorted(set(record["events_ever"]) | represented)
    record["chapter_id"] = chapter_id
    return record


def _normalise_score_map(value, name, *, positive=False):
    if type(value) is not dict or len(value) > len(_CHALLENGE_STAGE_IDS):
        _fail(f"{name}-must-be-object")
    out = {}
    for key, score in value.items():
        if _is_int(key):
            key = str(key)
        if type(key) is not str or len(key) > 10 or not key.isdecimal() or str(int(key)) != key:
            _fail(f"{name}-stage-key-invalid")
        stage_id = _as_uint_id(int(key), name + "-stage", set(_CHALLENGE_STAGE_IDS))
        canonical_key = str(stage_id)
        if canonical_key in out:
            _fail(f"{name}-duplicate-stage")
        out[canonical_key] = _uint(score, name + "-score", minimum=1 if positive else 0)
    return out


def _challenge_from_capture(source, *, native=None, private=False):
    challenge = _empty_challenge()
    if source is not None:
        allowed = ("active", "generation", "resume_blocked", "affixes", "heroes", "scores", "stage_best", "best_score",
                   "best_affixes", "last_status", "last_stage", "last_result", "score_list", "retry_stage", "run_id", "revision")
        _exact_keys(source, (), allowed, name="captured-challenge")
        if "active" in source:
            if type(source["active"]) is not bool:
                _fail("captured-challenge-active-invalid")
            challenge["active"] = source["active"]
        if "generation" in source:
            challenge["generation"] = _uint(source["generation"], "captured-challenge-generation")
        if "resume_blocked" in source:
            blocked = source["resume_blocked"]
            if type(blocked) is not str or len(blocked) > 128:
                _fail("captured-challenge-resume-block-invalid")
            challenge["resume_blocked"] = blocked
        if "affixes" in source:
            challenge["affixes"] = _valid_id_list(source["affixes"], _AFFIXES, "captured-challenge-affixes", maximum=len(_AFFIXES), sort=True)
        if "heroes" in source:
            challenge["heroes"] = _valid_hp_rows(source["heroes"], "captured-challenge-heroes")
        if "scores" in source:
            challenge["scores"] = _normalise_score_map(source["scores"], "captured-challenge-scores", positive=True)
        if "stage_best" in source:
            challenge["stage_best"] = _normalise_score_map(source["stage_best"], "captured-challenge-stage-best", positive=True)
        if "best_score" in source:
            challenge["best_score"] = _uint(source["best_score"], "captured-challenge-best-score")
        if "best_affixes" in source:
            challenge["best_affixes"] = _uint(source["best_affixes"], "captured-challenge-best-affixes", maximum=len(_AFFIXES))
        if "last_status" in source:
            challenge["last_status"] = _valid_hp_rows(source["last_status"], "captured-challenge-last-status")
        for field in ("last_stage", "retry_stage"):
            if field in source:
                value = source[field]
                if value != 0:
                    value = _as_uint_id(value, "captured-challenge-" + field.replace("_", "-"), set(_CHALLENGE_STAGE_IDS))
                challenge[field] = value
        if "last_result" in source:
            challenge["last_result"] = _uint(source["last_result"], "captured-challenge-last-result", maximum=1)
        if "score_list" in source:
            values = source["score_list"]
            if type(values) is not list or len(values) != 4:
                _fail("captured-challenge-score-parts-invalid")
            challenge["score_list"] = [_uint(part, "captured-challenge-score-part") for part in values]
        if "revision" in source:
            _uint(source["revision"], "captured-challenge-source-revision")
        if "run_id" in source and type(source["run_id"]) is not str:
            _fail("captured-challenge-run-id-invalid")
    if native is not None:
        _exact_keys(native, (), ("challenge_stage_id", "challenge_buff_info", "challenge_max_score", "challenge_hero_stage_info",
                                 "challenge_boss_list", "last_status", "score_list"), name="captured-native-challenge")
        if native.get("challenge_stage_id", _CHALLENGE_CHAPTER) != _CHALLENGE_CHAPTER:
            _fail("captured-native-challenge-id-invalid")
        if "challenge_buff_info" in native:
            if type(native["challenge_buff_info"]) is not list or len(native["challenge_buff_info"]) > len(_AFFIXES):
                _fail("captured-native-challenge-affixes-invalid")
            challenge["affixes"] = deepcopy(native["challenge_buff_info"])
        if "challenge_hero_stage_info" in native:
            challenge["heroes"] = _valid_hp_rows(native["challenge_hero_stage_info"], "captured-native-challenge-heroes")
        if "last_status" in native:
            challenge["last_status"] = _valid_hp_rows(native["last_status"], "captured-native-challenge-last-status")
        if "score_list" in native:
            if type(native["score_list"]) is not list or len(native["score_list"]) != 4:
                _fail("captured-native-challenge-score-parts-invalid")
            challenge["score_list"] = deepcopy(native["score_list"])
        if "challenge_max_score" in native:
            challenge["best_score"] = max(challenge["best_score"], _uint(native["challenge_max_score"], "captured-challenge-best-score"))
        if "challenge_boss_list" in native:
            scores = {}
            best = {}
            rows = native["challenge_boss_list"]
            if type(rows) is not list or len(rows) > len(_CHALLENGE_STAGE_IDS):
                _fail("captured-native-challenge-boss-list-invalid")
            for row in rows:
                _exact_keys(row, ("boss_id", "score", "max_score"), name="captured-native-challenge-boss")
                stage_id = _as_uint_id(row["boss_id"], "captured-challenge-boss", set(_CHALLENGE_STAGE_IDS))
                score = _uint(row["score"], "captured-challenge-score")
                max_score = _uint(row["max_score"], "captured-challenge-max-score")
                if str(stage_id) in best:
                    _fail("captured-native-challenge-boss-duplicate")
                if score:
                    scores[str(stage_id)] = score
                if max_score:
                    best[str(stage_id)] = max_score
            challenge["scores"] = scores
            merged_best = dict(challenge["stage_best"])
            for key, value in best.items():
                merged_best[key] = max(value, merged_best.get(key, 0))
            challenge["stage_best"] = merged_best
    challenge["affixes"] = _valid_id_list(challenge["affixes"], _AFFIXES, "captured-challenge-affixes", maximum=len(_AFFIXES), sort=True)
    challenge["heroes"] = _valid_hp_rows(challenge["heroes"], "captured-challenge-heroes")
    challenge["last_status"] = _valid_hp_rows(challenge["last_status"], "captured-challenge-last-status")
    challenge["scores"] = _normalise_score_map(challenge["scores"], "captured-challenge-scores", positive=True)
    challenge["stage_best"] = _normalise_score_map(challenge["stage_best"], "captured-challenge-stage-best", positive=True)
    challenge["best_score"] = _uint(challenge["best_score"], "captured-challenge-best-score")
    challenge["best_affixes"] = _uint(challenge["best_affixes"], "captured-challenge-best-affixes", maximum=len(_AFFIXES))
    challenge["last_stage"] = challenge["last_stage"]
    if challenge["last_stage"] != 0:
        challenge["last_stage"] = _as_uint_id(challenge["last_stage"], "captured-challenge-last-stage", set(_CHALLENGE_STAGE_IDS))
    challenge["last_result"] = _uint(challenge["last_result"], "captured-challenge-last-result", maximum=1)
    challenge["retry_stage"] = challenge["retry_stage"]
    if challenge["retry_stage"] != 0:
        challenge["retry_stage"] = _as_uint_id(challenge["retry_stage"], "captured-challenge-retry-stage", set(_CHALLENGE_STAGE_IDS))
    if type(challenge["score_list"]) is not list or len(challenge["score_list"]) != 4:
        _fail("captured-challenge-score-parts-invalid")
    challenge["score_list"] = [_uint(part, "captured-challenge-score-part") for part in challenge["score_list"]]
    if type(challenge["active"]) is not bool:
        _fail("captured-challenge-active-invalid")
    if type(challenge["resume_blocked"]) is not str:
        _fail("captured-challenge-resume-block-invalid")
    _uint(challenge["generation"], "captured-challenge-generation")
    evidence = bool(challenge["affixes"] or challenge["heroes"] or challenge["scores"])
    challenge["active"] = challenge["active"] or evidence
    if challenge["active"] and not private and native is not None:
        challenge["resume_blocked"] = "captured-challenge-private-attempt-context-unavailable"
    if challenge["active"]:
        keys = set(challenge["scores"])
        prefix = {_stage_key(stage) for stage in _CHALLENGE_STAGE_IDS[:len(keys)]}
        if keys != prefix:
            challenge["resume_blocked"] = challenge["resume_blocked"] or "captured-challenge-current-scores-not-prefix"
        if not challenge["heroes"]:
            challenge["resume_blocked"] = challenge["resume_blocked"] or "captured-challenge-team-unavailable"
        if challenge["last_stage"] == 0 and keys:
            challenge["resume_blocked"] = challenge["resume_blocked"] or "captured-challenge-last-stage-unavailable"
    else:
        challenge = _empty_challenge() | {
            "generation": challenge["generation"],
            "stage_best": challenge["stage_best"],
            "best_score": challenge["best_score"],
            "best_affixes": challenge["best_affixes"],
        }
    return challenge


def _load_captured(state, captured):
    if type(captured) is not dict:
        _fail("captured-must-be-object")
    if "normal_stage_info" in captured or "challenge_stage_info" in captured:
        _exact_keys(captured, ("normal_stage_info", "challenge_stage_info"), ("private",), name="captured-native-snapshot")
        normal_rows = captured["normal_stage_info"]
        challenge_rows = captured["challenge_stage_info"]
        if type(normal_rows) is not list or len(normal_rows) > len(_NORMAL_CHAPTERS):
            _fail("captured-native-normal-list-invalid")
        if type(challenge_rows) is not list or len(challenge_rows) != 1:
            _fail("captured-native-challenge-list-invalid")
        native_normal = {}
        for row in normal_rows:
            _exact_keys(row, (), ("normal_stage_id", "normal_option_info", "normal_hero_stage_info", "normal_boss_id_list"), name="captured-native-normal")
            chapter_id = _as_uint_id(row.get("normal_stage_id"), "captured-native-chapter", set(_NORMAL_CHAPTERS))
            if str(chapter_id) in native_normal:
                _fail("captured-native-normal-duplicate-chapter")
            native_normal[str(chapter_id)] = row
        private = captured.get("private", {})
        _exact_keys(private, (), ("normal", "challenge"), name="captured-private")
        private_normal = private.get("normal", {})
        if type(private_normal) is not dict or set(private_normal) - {str(c) for c in _NORMAL_CHAPTERS}:
            _fail("captured-private-normal-invalid")
        for chapter_id in _NORMAL_CHAPTERS:
            source = private_normal.get(str(chapter_id))
            native = native_normal.get(str(chapter_id))
            state["normal"][str(chapter_id)] = _normal_record_from_capture(chapter_id, source, native=native)
        private_challenge = private.get("challenge")
        state["challenge"] = _challenge_from_capture(private_challenge, native=challenge_rows[0], private=private_challenge is not None)
        return
    _exact_keys(captured, (), ("normal", "challenge"), name="captured-normalized")
    normal_source = captured.get("normal", {})
    if type(normal_source) is not dict or set(normal_source) - {str(c) for c in _NORMAL_CHAPTERS}:
        _fail("captured-normalized-normal-invalid")
    for chapter_id in _NORMAL_CHAPTERS:
        state["normal"][str(chapter_id)] = _normal_record_from_capture(chapter_id, normal_source.get(str(chapter_id)))
    state["challenge"] = _challenge_from_capture(captured.get("challenge"), private=captured.get("challenge") is not None)


def init(save_id, now, *, origin="fresh", captured=None):
    """Create a bounded state, optionally preserving a captured provider snapshot.

    Use origin='missing_legacy' when the old provider is absent. Such an empty
    state records uncertainty and cannot satisfy history gates by implication.
    """
    save_id = _canonical_uuid(save_id)
    now = _uint(now, "now", minimum=1)
    if type(origin) is not str or origin not in ORIGINS:
        _fail("origin-invalid")
    if origin == "fresh" and captured is not None:
        _fail("fresh-origin-cannot-have-capture")
    state = _empty_state(save_id, now, origin)
    if captured is not None:
        _load_captured(state, captured)
    validate(state)
    return deepcopy(state)


def get_contract():
    return _data.get_contract()


def get_native_projections():
    return _data.get_native_projections()


def get_chapter_row(chapter_id):
    return _data.get_chapter_row(chapter_id)


def get_stage_row(stage_id):
    return _data.get_stage_row(stage_id)


def get_event_row(event_id):
    return _data.get_event_row(event_id)


def get_option_row(option_id):
    return _data.get_option_row(option_id)


def get_battle_row(stage_id):
    return _data.get_battle_row(stage_id)


def get_public_buff_row(buff_id):
    return _data.get_public_buff_row(buff_id)


def get_affix_row(affix_id):
    return _data.get_affix_row(affix_id)


def get_resident_tasks():
    return _data.get_resident_tasks()


def _check_activity(activity_id):
    if not _is_int(activity_id) or activity_id != ACTIVITY_ID:
        _fail("hodur-activity-id-invalid")


def _check_normal_chapter(state, chapter_id, activity_id):
    _check_activity(activity_id)
    chapter_id = _as_uint_id(chapter_id, "normal-chapter-id", set(_NORMAL_CHAPTERS))
    previous = _CHAPTERS[chapter_id]["previous_chapter"]
    while previous:
        record = state["normal"][str(previous)]
        required = {_stage_key(stage) for stage in _CHAPTERS[previous]["stages"]}
        if not required <= set(record["clears"]):
            _fail("normal-previous-chapter-history-incomplete")
        previous = _CHAPTERS[previous]["previous_chapter"]
    return chapter_id


def normal_entry_plan(state, activity_id, stage_id):
    """Return a read-only entry plan for one ordinary stage."""
    validate(state)
    _check_activity(activity_id)
    stage_id = _as_uint_id(stage_id, "normal-stage-id", _NORMAL_STAGE_IDS)
    config = _STAGES[stage_id]
    chapter_id = config["chapter_id"]
    chapter_id = _check_normal_chapter(state, chapter_id, activity_id)
    record = state["normal"][str(chapter_id)]
    previous = config["previous_stage"]
    if previous and record["clears"].get(str(previous)) != 1:
        _fail("normal-current-run-previous-stage-incomplete")
    event_lock = config["event_lock"]
    if event_lock and not any(option in _EVENTS[event_lock]["options"] for option in record["options"]):
        _fail("normal-current-run-event-not-selected")
    condition = _EVENTS[event_lock]["condition"] if event_lock else 0
    if condition and record["clears"].get(str(condition)) != 1:
        _fail("normal-event-condition-stage-incomplete")
    trial_refs = _data.get_battle_trial_refs(stage_id) or []
    default_team = sorted({int(row["standard_id"]) for row in trial_refs})
    return {
        "activity_id": ACTIVITY_ID,
        "chapter_id": chapter_id,
        "stage_id": stage_id,
        "generation": record["generation"],
        "previous_stage": previous,
        "event_lock": event_lock,
        "selected_options": list(record["options"]),
        "buff_ids": [int(_OPTIONS[option]["buff_id"]) for option in record["options"]],
        "trial_refs": trial_refs,
        "default_team": default_team,
        "heroes": deepcopy(record["heroes"]),
    }


def challenge_entry_plan(state, activity_id, stage_id, team, affixes):
    """Return a read-only entry plan for one four-boss challenge stage."""
    validate(state)
    _check_activity(activity_id)
    stage_id = _as_uint_id(stage_id, "challenge-stage-id", set(_CHALLENGE_STAGE_IDS))
    team = _valid_refs(team, "challenge-team")
    affixes = _valid_id_list(affixes, _AFFIXES, "challenge-affixes", maximum=len(_AFFIXES), sort=True)
    challenge = state["challenge"]
    stage_index = _CHALLENGE_STAGE_IDS.index(stage_id)
    if not challenge["active"]:
        for chapter_id in _NORMAL_CHAPTERS:
            record = state["normal"][str(chapter_id)]
            required = {_stage_key(stage) for stage in _CHAPTERS[chapter_id]["stages"]}
            if not required <= set(record["clears"]):
                _fail("challenge-requires-all-normal-history-keys")
        if stage_index != 0:
            _fail("challenge-new-run-must-start-at-first-stage")
        before = [{"hero_id": ref, "hero_blood": 1000000, "hero_max_blood": 1000000} for ref in team]
        retry = False
    else:
        if challenge["resume_blocked"]:
            _fail(challenge["resume_blocked"])
        if affixes != challenge["affixes"]:
            _fail("challenge-active-affixes-locked")
        count = len(challenge["scores"])
        next_stage = stage_index == count and count < len(_CHALLENGE_STAGE_IDS)
        retry_failed = challenge["last_stage"] == stage_id and challenge["last_result"] == 0 and stage_index == count
        retry_success = (challenge["last_stage"] == stage_id and challenge["last_result"] == 1
                         and stage_index == count - 1)
        retry_abandoned = challenge["retry_stage"] == stage_id and stage_index == count
        retry = retry_failed or retry_success or retry_abandoned
        if not next_stage and not retry:
            _fail("challenge-stage-order-invalid")
        baseline = challenge["last_status"] if retry else challenge["heroes"]
        if retry and not baseline:
            _fail("challenge-retry-status-unavailable")
        living = {row["hero_id"] for row in baseline if row["hero_blood"] > 0}
        if set(team) != living:
            _fail("challenge-team-must-match-living-references")
        by_id = {row["hero_id"]: row for row in baseline}
        before = [deepcopy(by_id[ref]) for ref in team]
        before.extend(deepcopy(row) for row in baseline if row["hero_id"] not in living)
    return {
        "activity_id": ACTIVITY_ID,
        "chapter_id": _CHALLENGE_CHAPTER,
        "stage_id": stage_id,
        "stage_index": stage_index,
        "generation": challenge["generation"],
        "active": challenge["active"],
        "team": team,
        "affixes": affixes,
        "before": before,
        "retry": retry,
    }


def _render_normal(chapter_id, record):
    return {
        "normal_stage_id": chapter_id,
        "normal_option_info": list(record["options"]),
        "normal_hero_stage_info": deepcopy(record["heroes"]),
        "normal_boss_id_list": [
            {"boss_id": stage_id, "result": record["clears"][str(stage_id)]}
            for stage_id in _CHAPTERS[chapter_id]["stages"] if str(stage_id) in record["clears"]
        ],
    }


def _render_challenge(challenge):
    return {
        "challenge_stage_id": _CHALLENGE_CHAPTER,
        "challenge_buff_info": list(challenge["affixes"]),
        "challenge_max_score": challenge["best_score"],
        "challenge_hero_stage_info": deepcopy(challenge["heroes"]),
        "challenge_boss_list": [
            {
                "boss_id": stage_id,
                "score": challenge["scores"].get(str(stage_id), 0),
                "max_score": challenge["stage_best"].get(str(stage_id), 0),
            }
            for stage_id in _CHALLENGE_STAGE_IDS
        ],
        "last_status": deepcopy(challenge["last_status"]),
        "score_list": list(challenge["score_list"]),
    }


def render(state):
    """Render the native 89421 data object without changing state."""
    validate(state)
    payload = {
        "normal_stage_info": [_render_normal(chapter, state["normal"][str(chapter)]) for chapter in _NORMAL_CHAPTERS],
        "challenge_stage_info": [_render_challenge(state["challenge"])],
    }
    _plain_json_size(payload, "rendered-payload")
    return deepcopy(payload)


def _next_revision(state):
    if state["revision"] >= U32_MAX:
        _fail("state-revision-overflow")
    return state["revision"] + 1


def _check_now(state, now):
    now = _uint(now, "now", minimum=1)
    if now < state["last_time"]:
        _fail("timestamp-rollback")
    return now


def _normalize_hp_for_team(rows, team, name, *, required):
    if rows is None and not required:
        return None
    clean = _valid_hp_rows(rows, name, allow_empty=not required)
    if not clean and not required:
        return None
    expected = set(team)
    if required and not clean:
        _fail(f"{name}-required")
    if clean and {row["hero_id"] for row in clean} != expected:
        _fail(f"{name}-must-match-attempt-team")
    return {row["hero_id"]: row for row in clean}


def _token_for(state, context):
    payload = {"save_id": state["save_id"], **context}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return sha256(canonical).hexdigest()


def _make_pending(state, *, kind, battle_id, chapter_id, stage_id, generation, team, affixes=(), before=(), retry=False):
    revision = state["revision"]
    token_context = {
        "kind": kind,
        "battle_id": battle_id,
        "activity_id": ACTIVITY_ID,
        "chapter_id": chapter_id,
        "stage_id": stage_id,
        "generation": generation,
        "state_revision": revision,
        "team": list(team),
        "affixes": list(affixes),
        "before": deepcopy(list(before)),
        "retry": retry,
    }
    return {"token": _token_for(state, token_context), **token_context}


def _task_lower_bounds(state):
    historical = set()
    for chapter_id in _NORMAL_CHAPTERS:
        historical.update(state["normal"][str(chapter_id)]["clears"])
    lower_bounds = []
    for task in _TASKS:
        params = task.get("additional_parameter")
        if (task.get("condition") == 400004 and task.get("need") == 1 and type(params) is list and len(params) == 1
                and _is_int(params[0]) and str(params[0]) in historical):
            lower_bounds.append({"task_id": task["id"], "progress": 1})
    return lower_bounds


def _effect(action, *, changed, response=None, push=None, state=None, pending_token=None):
    result = {"action": action, "changed": changed, "response": deepcopy(response),
              "push_89421": deepcopy(push), "task_lower_bounds": _task_lower_bounds(state) if state is not None else [],
              "pending_token": pending_token}
    _plain_json_size(result, "effect")
    return result


def _check_body_keys(body, required, optional=()):
    _exact_keys(body, required, optional, name="action-body")


def _body_battle_id(body):
    return _uint(body["battle_id"], "battle-id", maximum=U64_MAX, minimum=1)


def _assert_new_battle_id(state, battle_id):
    if state["pending"] is not None and state["pending"]["battle_id"] == battle_id:
        _fail("battle-id-already-pending")


def _selected_affixes(values):
    return _valid_id_list(values, _AFFIXES, "challenge-affixes", maximum=len(_AFFIXES), sort=True)


def _score(report, affixes):
    if type(report) is not dict:
        _fail("challenge-score-report-must-be-object")
    _exact_keys(report, (), ("battle_time", "total_hitted_num"), name="challenge-score-report")
    milliseconds = report.get("battle_time")
    hits = report.get("total_hitted_num")
    if milliseconds is not None:
        _uint(milliseconds, "battle-time")
    if hits is not None:
        _uint(hits, "total-hitted-num")
    stage_count = len(_CHALLENGE_STAGE_IDS)
    floor = (_SCORING["clear_floor"] + stage_count * _SCORING["dimensions"] - 1) // (stage_count * _SCORING["dimensions"])
    parts = [floor] * _SCORING["dimensions"]
    if _is_int(milliseconds) and milliseconds > 0:
        limit = _SCORING["time_bonus_limit_ms"]
        parts[0] += floor * max(0, limit - milliseconds) // limit
    if _is_int(hits) and hits >= 0:
        limit = _SCORING["hit_bonus_limit"]
        parts[1] += floor * max(0, limit - hits) // limit
    efficiency = 100 + sum(_AFFIXES[affix]["point"] for affix in affixes)
    score = sum(parts) * efficiency // 100
    if score > U32_MAX:
        _fail("challenge-stage-score-overflow")
    return score, parts


def apply(state, action, body, now):
    """Apply one bounded action and return (detached_state, detached_effect).

    Rejected actions raise HodurError and leave every input unchanged.
    """
    validate(state)
    now = _check_now(state, now)
    if type(action) is not str:
        _fail("action-must-be-string")
    new_state = deepcopy(state)
    response = None
    push = None
    pending_token = None
    changed = True

    if action == "normal_select":
        _check_body_keys(body, ("activity_id", "chapter_id", "option_id"))
        _check_activity(body["activity_id"])
        chapter_id = _check_normal_chapter(new_state, body["chapter_id"], body["activity_id"])
        option_id = _as_uint_id(body["option_id"], "normal-option-id", set(_OPTIONS))
        event_id = _OPTION_EVENT[option_id]
        if _EVENT_CHAPTER.get(event_id) != chapter_id:
            _fail("normal-option-does-not-belong-to-chapter")
        if new_state["pending"] is not None:
            _fail("attempt-pending-cannot-select-event")
        record = new_state["normal"][str(chapter_id)]
        if any(option in _EVENTS[event_id]["options"] for option in record["options"]):
            _fail("normal-event-already-selected-this-run")
        condition = _EVENTS[event_id]["condition"]
        if condition and record["clears"].get(str(condition)) != 1:
            _fail("normal-event-condition-stage-incomplete")
        record["options"].append(option_id)
        if event_id not in record["events_ever"]:
            record["events_ever"].append(event_id)
            record["events_ever"].sort()
        response = {"result": 0, "round": len(record["options"])}

    elif action == "normal_reset":
        _check_body_keys(body, ("activity_id", "chapter_id"))
        chapter_id = _check_normal_chapter(new_state, body["chapter_id"], body["activity_id"])
        record = new_state["normal"][str(chapter_id)]
        if record["generation"] >= U32_MAX:
            _fail("normal-generation-overflow")
        record["options"] = []
        record["heroes"] = []
        record["clears"] = {stage: 0 for stage in record["clears"]}
        record["generation"] += 1
        new_state["pending"] = None
        response = {"result": 0}

    elif action == "normal_begin":
        _check_body_keys(body, ("activity_id", "stage_id", "battle_id"), ("team",))
        battle_id = _body_battle_id(body)
        _assert_new_battle_id(new_state, battle_id)
        plan = normal_entry_plan(new_state, body["activity_id"], body["stage_id"])
        team = _valid_refs(body["team"], "normal-team") if "team" in body else list(plan["default_team"])
        if not team:
            _fail("normal-stage-has-no-configured-team")
        # Ordinary stages are configured for battle-only trial standards. The
        # caller may pass the same normalized references, but cannot substitute a roster.
        if set(team) != set(plan["default_team"]):
            _fail("normal-team-does-not-match-native-trial-refs")
        revision = _next_revision(new_state)
        new_state["revision"] = revision
        new_state["last_time"] = now
        new_state["pending"] = _make_pending(
            new_state, kind="normal", battle_id=battle_id, chapter_id=plan["chapter_id"], stage_id=plan["stage_id"],
            generation=plan["generation"], team=team,
        )
        pending_token = new_state["pending"]["token"]

    elif action == "normal_result":
        _check_body_keys(body, ("token", "result"), ("hp",))
        pending = new_state["pending"]
        if pending is None or pending["kind"] != "normal" or body["token"] != pending["token"]:
            _fail("normal-result-token-stale")
        result = _uint(body["result"], "normal-result", maximum=1)
        record = new_state["normal"][str(pending["chapter_id"])]
        before_clears = deepcopy(record["clears"])
        before_heroes = deepcopy(record["heroes"])
        if result == 1:
            hp = _normalize_hp_for_team(body.get("hp"), pending["team"], "normal-result-hp", required=False)
            record["clears"][str(pending["stage_id"])] = 1
            if hp is not None:
                record["heroes"] = [hp[ref] for ref in pending["team"]]
        elif "hp" in body:
            _fail("normal-loss-does-not-accept-hp")
        score = 0
        progress_changed = result == 1 and (record["clears"] != before_clears or record["heroes"] != before_heroes)
        new_state["pending"] = None
        new_state["last_resolution"] = {
            "action": action, "battle_id": pending["battle_id"], "stage_id": pending["stage_id"],
            "result": result, "score": score, "token": pending["token"],
        }
        if progress_changed:
            push = render(new_state)
        response = None

    elif action == "challenge_begin":
        _check_body_keys(body, ("activity_id", "stage_id", "battle_id", "team", "affixes"))
        battle_id = _body_battle_id(body)
        _assert_new_battle_id(new_state, battle_id)
        affixes = _selected_affixes(body["affixes"])
        plan = challenge_entry_plan(new_state, body["activity_id"], body["stage_id"], body["team"], affixes)
        challenge = new_state["challenge"]
        if not plan["active"]:
            if challenge["generation"] >= U32_MAX:
                _fail("challenge-generation-overflow")
            challenge["active"] = True
            challenge["generation"] += 1
            challenge["resume_blocked"] = ""
            challenge["affixes"] = list(plan["affixes"])
            challenge["heroes"] = deepcopy(plan["before"])
            challenge["scores"] = {}
            challenge["last_status"] = deepcopy(plan["before"])
            challenge["last_stage"] = 0
            challenge["last_result"] = 0
            challenge["score_list"] = [0, 0, 0, 0]
            challenge["retry_stage"] = 0
        else:
            if plan["retry"]:
                challenge["scores"].pop(str(plan["stage_id"]), None)
                challenge["retry_stage"] = plan["stage_id"]
                challenge["heroes"] = deepcopy(plan["before"])
            else:
                challenge["retry_stage"] = 0
        revision = _next_revision(new_state)
        new_state["revision"] = revision
        new_state["last_time"] = now
        new_state["pending"] = _make_pending(
            new_state, kind="challenge", battle_id=battle_id, chapter_id=_CHALLENGE_CHAPTER, stage_id=plan["stage_id"],
            generation=challenge["generation"], team=plan["team"], affixes=plan["affixes"], before=plan["before"], retry=plan["retry"],
        )
        pending_token = new_state["pending"]["token"]
        push = render(new_state)

    elif action == "challenge_result":
        _check_body_keys(body, ("token", "result", "hp"), ("battle_time", "total_hitted_num"))
        pending = new_state["pending"]
        if pending is None or pending["kind"] != "challenge" or body["token"] != pending["token"]:
            _fail("challenge-result-token-stale")
        result = _uint(body["result"], "challenge-result", maximum=1)
        for name in ("battle_time", "total_hitted_num"):
            if name in body:
                _uint(body[name], name.replace("_", "-"))
        hp = _normalize_hp_for_team(body["hp"], pending["team"], "challenge-result-hp", required=True)
        challenge = new_state["challenge"]
        stage_id = pending["stage_id"]
        challenge["heroes"] = [hp.get(row["hero_id"], row) for row in pending["before"]]
        challenge["last_status"] = deepcopy(pending["before"])
        challenge["last_stage"] = stage_id
        challenge["last_result"] = result
        challenge["retry_stage"] = 0
        score = 0
        if result == 1:
            score, parts = _score({key: body[key] for key in ("battle_time", "total_hitted_num") if key in body}, pending["affixes"])
            challenge["scores"][str(stage_id)] = score
            challenge["stage_best"][str(stage_id)] = max(score, challenge["stage_best"].get(str(stage_id), 0))
            challenge["score_list"] = parts
            if len(challenge["scores"]) == len(_CHALLENGE_STAGE_IDS):
                challenge["best_affixes"] = max(challenge["best_affixes"], len(challenge["affixes"]))
        if sum(challenge["scores"].values()) > U32_MAX:
            _fail("challenge-current-total-overflow")
        new_state["pending"] = None
        new_state["last_resolution"] = {
            "action": action, "battle_id": pending["battle_id"], "stage_id": stage_id,
            "result": result, "score": score, "token": pending["token"],
        }
        push = render(new_state)

    elif action == "challenge_settle":
        _check_body_keys(body, ("activity_id",))
        _check_activity(body["activity_id"])
        challenge = new_state["challenge"]
        if not challenge["active"]:
            _fail("challenge-not-active")
        challenge["best_score"] = max(challenge["best_score"], sum(challenge["scores"].values()))
        if challenge["generation"] >= U32_MAX:
            _fail("challenge-generation-overflow")
        challenge["generation"] += 1
        challenge["active"] = False
        challenge["resume_blocked"] = ""
        challenge["affixes"] = []
        challenge["heroes"] = []
        challenge["scores"] = {}
        challenge["last_status"] = []
        challenge["last_stage"] = 0
        challenge["last_result"] = 0
        challenge["score_list"] = [0, 0, 0, 0]
        challenge["retry_stage"] = 0
        new_state["pending"] = None
        response = {"result": 0}

    else:
        _fail("unknown-hodur-action")

    if changed:
        new_state["revision"] = _next_revision(new_state) if new_state["revision"] == state["revision"] else new_state["revision"]
        new_state["last_time"] = now
    validate(new_state)
    effect = _effect(action, changed=changed, response=response, push=push, state=new_state, pending_token=pending_token)
    return deepcopy(new_state), deepcopy(effect)

