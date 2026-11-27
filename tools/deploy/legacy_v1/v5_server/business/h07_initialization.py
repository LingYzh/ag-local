"""Bounded local H07 initialization responses for the 531 hall trial.

The module accepts only reviewed current-client artifacts and one of four fixed
initialization plans. It adds no listener; bounded resume is enabled only for
fresh H06 tickets explicitly bound to the last delivered H07 server cursor.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import threading
import weakref
from contextlib import nullcontext
from copy import deepcopy
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Callable, Literal

from v5_server.business.h06_session import (
    SCHEMA_SHA256,
    SERVER_TIME_VERIFY_ANCHOR,
    SessionBroker,
    SessionError,
    SessionEvent,
)
from v5_server.network.codec import Codec, CodecError
from v5_server.network.framing import ClientFrame, ServerFrame, FramingError, encode_server_frame


CURRENT_TUPLE = {"app": 307, "resource": 321, "version": "5.3.1"}
CURRENT_BUNDLE_SHA256 = "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019"
HERO_ID = 1084
SKIN_ID = 1084
STAR_ID = 100
SCENE_ID = 6000
KNOWN_ALTERNATE_DEFAULT_SCENE_ID = 6100
DEFAULT_SCENE_BGM_ID = 4
GUIDE_IDS = (501,)
HERO_SKILL_IDS = (1084101, 1084201, 1084202, 1084203, 1084209, 1084305)
DAILY_REFRESH_HOUR = 5
PLAN_ID = "531-minimal-hall-probe-v1"
PLAN_ID_V2 = "531-minimal-hall-probe-v2"
PLAN_ID_V3 = "531-minimal-hall-probe-v3"
PLAN_ID_V4 = "531-minimal-hall-probe-v4"
ORIGIN = "generated-local-minimal-hall-seed"
MAX_ARTIFACT_BYTES = 1024 * 1024
MAX_SCHEMA_BYTES = 32 * 1024 * 1024  # Codec's existing bound; current H06 IR is larger than 1 MiB.
MAX_TEXT_BYTES = 4096
MAX_SERVER_INDEX = 0xFFFF
MAX_GATEWAY_RELOGIN_REQUESTS = 64
MAX_AUXILIARY_PUSHES = 256
MAX_TELEMETRY_FRAME_BYTES = 16 * 1024
MAX_STAY_TIME_RECORDS = 64
MAX_STAY_TIME_ID_BYTES = 128
MAX_TELEMETRY_EVENT_CHARS = 128
MAX_TELEMETRY_EVENT_BYTES = 512
MAX_TELEMETRY_ATTRIBUTE_BYTES = 8 * 1024
MAX_TELEMETRY_JSON_DEPTH = 16
MAX_TELEMETRY_JSON_NODES = 1024
_UINT32_MAX = 0xFFFFFFFF
_HASH_RE = re.compile(r"[0-9a-f]{64}\Z")
_ID_RE = re.compile(r"[a-z][a-z0-9-]{0,63}\Z", re.ASCII)
_DEFAULT_CLOCK = lambda: int(datetime.now(timezone.utc).timestamp())

Clock = Callable[[], int]
ConnectionKind = Literal["gateway", "game"]

_REQUIRED_SOURCE_ASSETS = (
    "HeroCfg.lua",
    "GameSetting.lua",
    "SkinCfg.lua",
    "GuideBaseCfg.lua",
)

_ITEMS = (
    (10503, "clock.refresh", "p10_pb.sc_10503"),
    (23009, "seed.player", "p23_pb.sc_23009"),
    (12009, "seed.level", "p12_pb.sc_12009"),
    (12001, "seed.story", "p12_pb.sc_12001"),
    (12011, "seed.guides", "p12_pb.sc_12011"),
    (12111, "seed.weak_guides", "p12_pb.sc_12111"),
    (15009, "seed.currency", "p15_pb.sc_15009"),
    (14009, "seed.hero", "p14_pb.sc_14009"),
    (10201, "clock.initialize", "p10_pb.sc_10201"),
)
_ITEMS_V2 = _ITEMS[:8] + (
    (28001, "seed.resident_tasks", "p28_pb.sc_28001"),
    _ITEMS[8],
)
_ITEMS_V3 = _ITEMS_V2[:9] + (
    (28837, "seed.qworld_functions", "p28_pb.sc_28837"),
    _ITEMS_V2[9],
)
_ITEMS_V4 = _ITEMS_V3[:8] + (
    (32009, "seed.profile", "p32_pb.sc_32009"),
) + _ITEMS_V3[8:]
_RESIDENT_TASK_ACTIVITY_IDS = (4243101,)
_RESIDENT_TASK_IDS = (50101001, 50101002, 50101003, 50101004)
_PROFILE_DEFAULTS = {
    "avatar_id": 2110841,
    "avatar_frame_id": 2001,
    "sticker_background_id": 4002,
    "card_background_id": 8001,
    "chat_bubble_id": 9001,
    "table_setting": {
        "pattern_id": 0,
        "pattern_scope": 1,
        "switch_frequency": 1,
        "entry_time": 1,
    },
}
_PROFILE_EMPTY_LIST_FIELDS = (
    "icon_list",
    "icon_frame_list",
    "sticker_show_info",
    "all_background_list",
    "all_sticker_list",
    "poster_background_list",
    "info_list",
    "today_send_like",
    "information_background_list",
    "tag_info_list",
    "used_tag_list",
    "chat_bubble_list",
    "random_info",
    "all_foreground_list",
    "admitted_suit_reaward_list",
    "game_icon",
    "table_setting_module",
)

_CODEC_LOCK = threading.Lock()
_CURRENT_CODEC: Codec | None = None


@dataclass
class _ResumeState:
    generation: int
    latest_server_index: int = 0
    active_connection: object | None = None
    active_generation: int = -1
    pending_gateway_connection: object | None = None
    pending_resume_ticket: str | None = None
    pending_game_response_connection: object | None = None
    pending_game_response_generation: int = -1


class InitializationError(SessionError):
    """Fixed-code, local H07 rejection; no guessed wire error is emitted."""


class _DuplicateJSONKey(Exception):
    pass


class _InvalidJSONConstant(Exception):
    pass


class _InvalidJSONNumber(Exception):
    pass


def _json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateJSONKey()
        result[key] = value
    return result


def _reject_constant(_value):
    raise _InvalidJSONConstant()


def _finite_json_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise _InvalidJSONNumber()
    return number


def _valid_telemetry_json(raw: str) -> bool:
    try:
        value = json.loads(
            raw,
            object_pairs_hook=_json_object,
            parse_constant=_reject_constant,
            parse_float=_finite_json_float,
        )
    except (json.JSONDecodeError, _DuplicateJSONKey, _InvalidJSONConstant,
            _InvalidJSONNumber, RecursionError, ValueError, OverflowError):
        return False

    pending = [(value, 0)]
    nodes = 0
    while pending:
        current, depth = pending.pop()
        nodes += 1
        if nodes > MAX_TELEMETRY_JSON_NODES:
            return False
        if type(current) is dict:
            child_depth = depth + 1
            if child_depth > MAX_TELEMETRY_JSON_DEPTH:
                return False
            pending.extend((child, child_depth) for child in current.values())
        elif type(current) is list:
            child_depth = depth + 1
            if child_depth > MAX_TELEMETRY_JSON_DEPTH:
                return False
            pending.extend((child, child_depth) for child in current)
    return True


def _load_json(raw: object, label: str) -> dict:
    if type(raw) is not bytes or len(raw) > MAX_ARTIFACT_BYTES:
        raise InitializationError("%s-bytes-invalid" % label)
    try:
        value = json.loads(
            raw.decode("utf-8", errors="strict"),
            object_pairs_hook=_json_object,
            parse_constant=_reject_constant,
        )
    except (UnicodeError, json.JSONDecodeError, _DuplicateJSONKey,
            _InvalidJSONConstant, RecursionError, ValueError):
        raise InitializationError("%s-json-invalid" % label) from None
    if type(value) is not dict:
        raise InitializationError("%s-root-invalid" % label)
    return value


def _exact_keys(value: object, expected: set[str], code: str) -> dict:
    if type(value) is not dict or set(value) != expected:
        raise InitializationError(code)
    return value


def _matches_expected_tree(value: object, expected: object) -> bool:
    """Match a fixed nested artifact while distinguishing bool from int."""
    if type(expected) is dict:
        return (type(value) is dict and set(value) == set(expected) and
                all(_matches_expected_tree(value[key], expected[key]) for key in expected))
    if type(expected) is list:
        return (type(value) is list and len(value) == len(expected) and
                all(_matches_expected_tree(actual, wanted)
                    for actual, wanted in zip(value, expected, strict=True)))
    return type(value) is type(expected) and value == expected


def _profile_seed_expected(profile_defaults: dict) -> dict:
    return {
        "sign": "",
        "heroes": [HERO_ID],
        "poster_girl": HERO_ID,
        "icon": profile_defaults["avatar_id"],
        "icon_frame": profile_defaults["avatar_frame_id"],
        "sticker_background": profile_defaults["sticker_background_id"],
        "poster_background_id": SCENE_ID,
        "likes": 0,
        "information_background_id": profile_defaults["card_background_id"],
        "chat_bubble": profile_defaults["chat_bubble_id"],
        "table_setting": dict(profile_defaults["table_setting"]),
        **{key: [] for key in _PROFILE_EMPTY_LIST_FIELDS},
    }


def _uint(value: object, bits: int = 32) -> bool:
    return type(value) is int and 0 <= value < (1 << bits)


def _bounded_text(value: object, *, max_chars: int = 1024, max_bytes: int = MAX_TEXT_BYTES) -> bool:
    if type(value) is not str or not value or not value.strip() or len(value) > max_chars:
        return False
    try:
        encoded = value.encode("utf-8", errors="strict")
    except UnicodeError:
        return False
    return len(encoded) <= max_bytes


def _valid_hash(value: object) -> bool:
    return type(value) is str and _HASH_RE.fullmatch(value) is not None


def _check_format_tuple(value: dict, code: str, expected_version: int | None = None) -> int:
    version = value.get("format_version")
    if type(version) is not int or version not in (1, 2, 3, 4):
        raise InitializationError(code)
    if expected_version is not None and version != expected_version:
        raise InitializationError(code)
    if value.get("tuple") != CURRENT_TUPLE:
        raise InitializationError(code)
    # JSON booleans compare equal to integers in Python, so check exact types.
    tuple_value = value["tuple"]
    if (type(tuple_value) is not dict or set(tuple_value) != set(CURRENT_TUPLE) or
            type(tuple_value.get("app")) is not int or
            type(tuple_value.get("resource")) is not int or
            type(tuple_value.get("version")) is not str):
        raise InitializationError(code)
    return version


def _decode_artifact(raw: bytes, label: str) -> dict:
    return _load_json(raw, label)


def _load_current_codec(schema_raw: object) -> Codec:
    global _CURRENT_CODEC
    if type(schema_raw) is not bytes or len(schema_raw) > MAX_SCHEMA_BYTES:
        raise InitializationError("initialization-schema-bytes-invalid")
    digest = hashlib.sha256(schema_raw).hexdigest()
    if digest != SCHEMA_SHA256:
        raise InitializationError("initialization-schema-hash-mismatch")
    with _CODEC_LOCK:
        if _CURRENT_CODEC is None:
            try:
                _CURRENT_CODEC = Codec(schema_raw, SCHEMA_SHA256)
            except CodecError:
                raise InitializationError("initialization-schema-invalid") from None
        return _CURRENT_CODEC


def _validate_content(content: dict) -> dict:
    version = content.get("format_version") if type(content) is dict else None
    expected_keys = {
        "format_version", "tuple", "source", "starter", "guide_policy", "clock", "hypotheses"
    }
    if type(version) is int and version == 2:
        expected_keys.add("resident_tasks")
    elif type(version) is int and version == 3:
        expected_keys.update(("resident_tasks", "qworld_functions"))
    elif type(version) is int and version == 4:
        expected_keys.update(("resident_tasks", "qworld_functions", "profile_defaults"))
    _exact_keys(
        content,
        expected_keys,
        "initialization-content-shape-invalid",
    )
    version = _check_format_tuple(content, "initialization-content-tuple-invalid")

    source = _exact_keys(
        content["source"], {"bundle_sha256", "assets"}, "initialization-content-source-invalid"
    )
    if source["bundle_sha256"] != CURRENT_BUNDLE_SHA256:
        raise InitializationError("initialization-content-bundle-mismatch")
    assets = source["assets"]
    if type(assets) is not dict or not set(_REQUIRED_SOURCE_ASSETS).issubset(assets):
        raise InitializationError("initialization-content-assets-invalid")
    for name, digest in assets.items():
        if not _bounded_text(name, max_chars=128, max_bytes=256) or not _valid_hash(digest):
            raise InitializationError("initialization-content-assets-invalid")

    starter = _exact_keys(
        content["starter"],
        {"hero_id", "skin_id", "star", "scene_id", "skill_ids", "trust"},
        "initialization-content-starter-invalid",
    )
    if (starter["hero_id"] != HERO_ID or starter["skin_id"] != SKIN_ID or
            starter["star"] != STAR_ID or starter["scene_id"] != SCENE_ID):
        raise InitializationError("initialization-content-starter-invalid")
    if any(type(starter[key]) is not int for key in ("hero_id", "skin_id", "star", "scene_id")):
        raise InitializationError("initialization-content-starter-invalid")
    skill_ids = starter["skill_ids"]
    if (type(skill_ids) is not list or tuple(skill_ids) != HERO_SKILL_IDS or
            len(skill_ids) > 32 or
            any(not _uint(skill_id) or skill_id == 0 for skill_id in skill_ids) or
            len(set(skill_ids)) != len(skill_ids)):
        raise InitializationError("initialization-content-skills-invalid")
    trust = _exact_keys(
        starter["trust"], {"level", "exp", "mood"}, "initialization-content-trust-invalid"
    )
    if trust != {"level": 0, "exp": 0, "mood": 1} or any(type(v) is not int for v in trust.values()):
        raise InitializationError("initialization-content-trust-invalid")

    guide = _exact_keys(
        content["guide_policy"], {"completed", "weak_completed"}, "initialization-content-guide-invalid"
    )
    if guide["completed"] != list(GUIDE_IDS) or guide["weak_completed"] != []:
        raise InitializationError("initialization-content-guide-invalid")
    if type(guide["completed"]) is not list or any(type(v) is not int for v in guide["completed"]):
        raise InitializationError("initialization-content-guide-invalid")

    clock = _exact_keys(
        content["clock"], {"timezone_offset_minutes", "daily_refresh_hour"},
        "initialization-content-clock-invalid",
    )
    if (type(clock["timezone_offset_minutes"]) is not int or
            clock["timezone_offset_minutes"] != 480 or
            type(clock["daily_refresh_hour"]) is not int or
            clock["daily_refresh_hour"] != DAILY_REFRESH_HOUR):
        raise InitializationError("initialization-content-clock-invalid")

    hypotheses = content["hypotheses"]
    if (type(hypotheses) is not list or not hypotheses or len(hypotheses) > 64 or
            any(not _bounded_text(item, max_chars=512, max_bytes=2048) for item in hypotheses)):
        raise InitializationError("initialization-content-hypotheses-invalid")
    if version in (2, 3, 4):
        resident_tasks = _exact_keys(
            content["resident_tasks"], {"activity_ids", "task_ids"},
            "initialization-content-resident-tasks-invalid",
        )
        activity_ids = resident_tasks["activity_ids"]
        task_ids = resident_tasks["task_ids"]
        if (type(activity_ids) is not list or tuple(activity_ids) != _RESIDENT_TASK_ACTIVITY_IDS or
                any(type(value) is not int for value in activity_ids) or
                type(task_ids) is not list or tuple(task_ids) != _RESIDENT_TASK_IDS or
                any(not _uint(value) or value == 0 for value in task_ids) or
                len(set(task_ids)) != len(task_ids)):
            raise InitializationError("initialization-content-resident-tasks-invalid")
    if version in (3, 4):
        qworld = _exact_keys(
            content["qworld_functions"], {"unlocked_ids"},
            "initialization-content-qworld-functions-invalid",
        )
        if type(qworld["unlocked_ids"]) is not list or qworld["unlocked_ids"] != []:
            raise InitializationError("initialization-content-qworld-functions-invalid")
    if version == 4 and not _matches_expected_tree(content["profile_defaults"], _PROFILE_DEFAULTS):
        raise InitializationError("initialization-content-profile-defaults-invalid")
    return content


def _validate_seed(seed: dict, content: dict, session_config_sha256: object) -> dict:
    version = content["format_version"]
    expected_keys = {
        "format_version", "tuple", "origin", "session_config_sha256", "player", "hero_id",
        "completed_guides", "weak_completed_guides", "story_list", "currency_list",
    }
    if version in (2, 3, 4):
        expected_keys.add("task_list")
    if version in (3, 4):
        expected_keys.add("qworld_unlocked_functions")
    if version == 4:
        expected_keys.add("profile")
    _exact_keys(
        seed,
        expected_keys,
        "initialization-seed-shape-invalid",
    )
    _check_format_tuple(seed, "initialization-seed-tuple-invalid", expected_version=version)
    if seed["origin"] != ORIGIN:
        raise InitializationError("initialization-seed-origin-invalid")
    if (not _valid_hash(session_config_sha256) or
            type(seed["session_config_sha256"]) is not str or
            seed["session_config_sha256"] != session_config_sha256):
        raise InitializationError("initialization-seed-session-binding-invalid")
    player = _exact_keys(
        seed["player"], {"nick", "total_exp", "plot_progress", "original_level"},
        "initialization-seed-player-invalid",
    )
    if (not _bounded_text(player["nick"], max_chars=32, max_bytes=96) or
            player["total_exp"] != 0 or player["plot_progress"] != 0 or
            player["original_level"] != 1 or
            any(type(player[key]) is not int for key in ("total_exp", "plot_progress", "original_level"))):
        raise InitializationError("initialization-seed-player-invalid")
    if type(seed["hero_id"]) is not int or seed["hero_id"] != HERO_ID:
        raise InitializationError("initialization-seed-hero-invalid")
    guides = content["guide_policy"]
    if (seed["completed_guides"] != guides["completed"] or
            seed["weak_completed_guides"] != guides["weak_completed"] or
            seed["story_list"] != [] or seed["currency_list"] != []):
        raise InitializationError("initialization-seed-scope-invalid")
    for key in ("completed_guides", "weak_completed_guides", "story_list", "currency_list"):
        if type(seed[key]) is not list:
            raise InitializationError("initialization-seed-scope-invalid")
    if version in (2, 3, 4):
        task_list = seed["task_list"]
        if type(task_list) is not list or len(task_list) != len(_RESIDENT_TASK_IDS):
            raise InitializationError("initialization-seed-resident-tasks-invalid")
        for task, task_id in zip(task_list, _RESIDENT_TASK_IDS, strict=True):
            task = _exact_keys(
                task, {"id", "progress", "complete_flag", "expired_timestamp"},
                "initialization-seed-resident-tasks-invalid",
            )
            if (type(task["id"]) is not int or task["id"] != task_id or
                    any(type(task[field]) is not int or task[field] != 0
                        for field in ("progress", "complete_flag", "expired_timestamp"))):
                raise InitializationError("initialization-seed-resident-tasks-invalid")
    if version in (3, 4):
        if (type(seed["qworld_unlocked_functions"]) is not list or
                seed["qworld_unlocked_functions"] != []):
            raise InitializationError("initialization-seed-qworld-functions-invalid")
    if version == 4 and not _matches_expected_tree(
            seed["profile"], _profile_seed_expected(content["profile_defaults"])):
        raise InitializationError("initialization-seed-profile-invalid")
    return seed


def _validate_plan(plan: dict, expected_version: int) -> dict:
    _exact_keys(
        plan, {"format_version", "tuple", "plan_id", "trigger", "items"},
        "initialization-plan-shape-invalid",
    )
    _check_format_tuple(plan, "initialization-plan-tuple-invalid", expected_version=expected_version)
    items_expected = {
        1: _ITEMS,
        2: _ITEMS_V2,
        3: _ITEMS_V3,
        4: _ITEMS_V4,
    }[expected_version]
    plan_id = {
        1: PLAN_ID,
        2: PLAN_ID_V2,
        3: PLAN_ID_V3,
        4: PLAN_ID_V4,
    }[expected_version]
    if plan["plan_id"] != plan_id:
        raise InitializationError("initialization-plan-id-invalid")
    trigger = _exact_keys(
        plan["trigger"], {"phase", "command", "message"}, "initialization-plan-trigger-invalid"
    )
    if trigger != {"phase": "initialization", "command": 10200, "message": "p10_pb.cs_10200"}:
        raise InitializationError("initialization-plan-trigger-invalid")
    if type(trigger["command"]) is not int:
        raise InitializationError("initialization-plan-trigger-invalid")
    items = plan["items"]
    if type(items) is not list or len(items) != len(items_expected):
        raise InitializationError("initialization-plan-items-invalid")
    prior_ids: set[str] = set()
    for item, expected in zip(items, items_expected, strict=True):
        item = _exact_keys(
            item,
            {"id", "command", "message", "trigger", "preconditions", "after", "provider",
             "necessity", "evidence", "failure", "fixture", "verified_scope"},
            "initialization-plan-item-invalid",
        )
        command, provider, message = expected
        if (not _ID_RE.fullmatch(item["id"] if type(item["id"]) is str else "") or
                item["id"] in prior_ids or type(item["command"]) is not int or
                item["command"] != command or item["message"] != message or
                item["provider"] != provider or item["trigger"] != "after_cs_10200" or
                item["preconditions"] != ["authenticated", "local_seed_bound"] or
                item["failure"] != "abort_connection" or
                item["verified_scope"] != "static_candidate"):
            raise InitializationError("initialization-plan-item-invalid")
        if (not _bounded_text(item["necessity"], max_chars=512, max_bytes=2048) or
                not _bounded_text(item["fixture"], max_chars=512, max_bytes=2048)):
            raise InitializationError("initialization-plan-item-invalid")
        evidence = item["evidence"]
        if (type(evidence) is not list or not evidence or len(evidence) > 32 or
                any(not _bounded_text(entry, max_chars=512, max_bytes=2048) for entry in evidence)):
            raise InitializationError("initialization-plan-item-invalid")
        after = item["after"]
        if (type(after) is not list or
                any(type(reference) is not str or reference not in prior_ids for reference in after) or
                len(after) != len(set(after))):
            raise InitializationError("initialization-plan-dependency-invalid")
        prior_ids.add(item["id"])
    return plan


def _unix_seconds(value: datetime) -> int:
    return int(value.timestamp())


class InitializationPlan:
    """Validate manifest-bound artifacts and serve one fixed local seed."""

    def __init__(
        self,
        schema_raw: bytes,
        content_raw: bytes,
        seed_raw: bytes,
        plan_raw: bytes,
        *,
        session_config_sha256: str,
        clock: Clock | None = None,
    ) -> None:
        if not _valid_hash(session_config_sha256):
            raise InitializationError("initialization-session-hash-invalid")
        content = _validate_content(_decode_artifact(content_raw, "initialization-content"))
        seed = _validate_seed(
            _decode_artifact(seed_raw, "initialization-seed"), content, session_config_sha256
        )
        plan = _validate_plan(
            _decode_artifact(plan_raw, "initialization-plan"), content["format_version"]
        )
        if clock is not None and not callable(clock):
            raise InitializationError("initialization-clock-invalid")
        self._clock = _DEFAULT_CLOCK if clock is None else clock
        self._codec = _load_current_codec(schema_raw)
        self._content = content
        self._seed = seed
        self._plan = plan
        self._initialize_resume_state()
        self._items = {
            1: _ITEMS,
            2: _ITEMS_V2,
            3: _ITEMS_V3,
            4: _ITEMS_V4,
        }[content["format_version"]]
        # Fail before a listener is created if the validated starter cannot encode.
        self._encode_provider_bodies(self._now())

    def _initialize_resume_state(self) -> None:
        """Initialize H07-only broker cursor and active-connection tracking."""
        self._resume_lock = threading.RLock()
        self._resume_states = weakref.WeakKeyDictionary()

    def _resume_state(self, broker: SessionBroker) -> _ResumeState:
        """Return per-broker H07 cursor and lease state under the plan lock."""
        with self._resume_lock:
            state = self._resume_states.get(broker)
            generation = broker.resume_generation
            if state is None:
                state = _ResumeState(generation=generation)
                self._resume_states[broker] = state
            elif state.generation != generation:
                # A newer bound ticket invalidates old H07 connections while
                # preserving the last cursor that was actually delivered.
                state.generation = generation
            return state

    def _now(self) -> int:
        try:
            value = self._clock()
        except Exception:
            raise InitializationError("initialization-clock-failed") from None
        if type(value) is not int or not 1 <= value <= _UINT32_MAX:
            raise InitializationError("initialization-clock-out-of-range")
        return value

    def _local_zone(self) -> timezone:
        return timezone(timedelta(minutes=self._content["clock"]["timezone_offset_minutes"]))

    def _daily_boundary(self, now: int) -> int:
        zone = self._local_zone()
        local = datetime.fromtimestamp(now, zone)
        boundary = local.replace(
            hour=self._content["clock"]["daily_refresh_hour"], minute=0, second=0, microsecond=0
        )
        if boundary.timestamp() <= now:
            boundary += timedelta(days=1)
        return _unix_seconds(boundary)

    def _weekly_boundary(self, now: int) -> int:
        zone = self._local_zone()
        local = datetime.fromtimestamp(now, zone)
        monday = local.date() - timedelta(days=local.weekday())
        boundary = datetime.combine(
            monday,
            time(hour=self._content["clock"]["daily_refresh_hour"], tzinfo=zone),
        )
        if boundary.timestamp() <= now:
            boundary += timedelta(days=7)
        return _unix_seconds(boundary)

    def _monthly_boundary(self, now: int) -> int:
        zone = self._local_zone()
        local = datetime.fromtimestamp(now, zone)
        boundary = datetime.combine(
            date(local.year, local.month, 1),
            time(hour=self._content["clock"]["daily_refresh_hour"], tzinfo=zone),
        )
        if boundary.timestamp() <= now:
            if local.month == 12:
                next_month = date(local.year + 1, 1, 1)
            else:
                next_month = date(local.year, local.month + 1, 1)
            boundary = datetime.combine(
                next_month,
                time(hour=self._content["clock"]["daily_refresh_hour"], tzinfo=zone),
            )
        return _unix_seconds(boundary)

    def _monday_midnight(self, now: int) -> int:
        zone = self._local_zone()
        local = datetime.fromtimestamp(now, zone)
        monday = local.date() - timedelta(days=local.weekday())
        return _unix_seconds(datetime.combine(monday, time(tzinfo=zone)))

    def _hero_record(self) -> dict:
        starter = self._content["starter"]
        skill_rows = [
            {"skill_id": skill_id, "skill_level": 1}
            for skill_id in starter["skill_ids"]
        ]
        trust = dict(starter["trust"])
        trust["relation"] = {"tier_list": []}
        hero_base = {
            "id": HERO_ID,
            "level": 1,
            "star": starter["star"],
            "exp": 0,
            "skill": skill_rows,
            "weapon": {"exp": 0, "breakthrough": 0},
            "using_astrolabe": [],
            "unlock_astrolabe": [],
            "using_skin": starter["skin_id"],
            "break_level": 0,
            "exclusive_skill_list": [],
            "weapon_module_level": 0,
            "skill_intensify_attribute_list": [],
            "battle_using_skin": starter["skin_id"],
        }
        return {
            "hero_base_info": hero_base,
            "unlock": 1,
            "equip": [],
            "clear_times": 0,
            "clear_mission_list": [],
            "unlocked_skin": [{"skin_id": starter["skin_id"], "time": 0}],
            "weapon_module_assignment": 0,
            "trust": trust,
        }

    def _provider_values(self, now: int) -> tuple[dict, ...]:
        player = self._seed["player"]
        starter = self._content["starter"]
        next_refresh = self._daily_boundary(now)
        next_weekly = self._weekly_boundary(now)
        next_monthly = self._monthly_boundary(now)
        monday_midnight = self._monday_midnight(now)
        values = (
            {
                "timestamp": now,
                "verify_timestamp": SERVER_TIME_VERIFY_ANCHOR,
                "next_refresh_time": next_refresh,
                "next_weekly_refresh_time": next_weekly,
                "next_monthly_refresh_time": next_monthly,
            },
            {
                "total_exp": 0,
                "nick": player["nick"],
                "hero_num": 1,
                "plot_progress": 0,
                "is_changed_nick": 0,
                "system_change_nick_times": 0,
            },
            {"user_level": 1},
            {"story_list": []},
            {"mod_guide_list": list(self._seed["completed_guides"])},
            {"mod_guide_list": list(self._seed["weak_completed_guides"])},
            {"currency_list": [], "last_fatigue_recover_time": now},
            {
                "hero_info_list": [self._hero_record()],
                "proposal_list": [],
                "archives": [],
                "piece_list": [],
                "favorites": [],
            },
            {
                "timestamp": now,
                "monday_0oclock_timestamp": monday_midnight,
                "verify_timestamp": SERVER_TIME_VERIFY_ANCHOR,
            },
        )
        version = self._content["format_version"]
        if version == 1:
            return values
        resident_tasks = {
            "assignment_list": [dict(item) for item in self._seed["task_list"]],
            "send_type": 0,
            "newbie_phase": 1,
            "assignment_phase": 1,
        }
        if version == 2:
            return values[:8] + (resident_tasks,) + values[8:]
        qworld_functions = {"sys_id_list": []}
        if version == 3:
            return values[:8] + (resident_tasks, qworld_functions) + values[8:]
        profile = deepcopy(self._seed["profile"])
        return values[:8] + (profile, resident_tasks, qworld_functions) + values[8:]

    def _encode_provider_bodies(self, now: int) -> tuple[bytes, ...]:
        bodies = []
        try:
            for (_command, _provider, message), values in zip(
                self._items, self._provider_values(now), strict=True
            ):
                bodies.append(self._codec.encode(message, values))
        except CodecError:
            raise InitializationError("initialization-provider-encoding-failed") from None
        return tuple(bodies)

    def new_connection(self, broker: SessionBroker, kind: ConnectionKind) -> "InitializationConnection":
        if not isinstance(broker, SessionBroker):
            raise InitializationError("session-broker-required")
        if kind not in ("gateway", "game"):
            raise InitializationError("invalid-connection-kind")
        base = broker.new_connection(kind, "authentication")
        return InitializationConnection(self, base, kind)


class InitializationConnection:
    """One H07 connection layered over an unmodified H06 authentication handler."""

    def __init__(self, plan: InitializationPlan, base, kind: ConnectionKind) -> None:
        self._plan = plan
        self._base = base
        self.kind = kind
        self._state = "open"
        self._events: list[SessionEvent] = []
        self._base_event_offset = 0
        self._next_server_index = 1
        self._highest_server_index = 0
        self._last_ack = 0
        self._last_request_index = 0
        self._gateway_relogin_count = 0
        self._resume_generation = -1
        self._resume_server_index = 0
        self._pending_resume_ticket: str | None = None
        self._pending_resume_action: str | None = None
        self._pending_response_batch: tuple[ServerFrame, ...] | None = None
        self._pending_response_offset = 0
        self._home_scene_confirmed = False
        self._selected_bgm_id = 0
        self._using_skin = plan._content["starter"]["skin_id"]
        self._auxiliary_push_count = 0
        # Per-connection count only; this is not persisted as a daily or lifetime total.
        self._poster_touch_count = 0
        self._lock = threading.Lock()

    @property
    def state(self) -> str:
        if self._state == "failed" or self._base.state == "failed":
            return "failed"
        return self._state

    @property
    def events(self) -> tuple[SessionEvent, ...]:
        return tuple(self._events)

    def close(self) -> None:
        """Release only this H07 connection's current-generation game lease."""
        with self._lock, self._plan._resume_lock:
            if self._state == "closed":
                return
            state = self._plan._resume_state(self._base._broker)
            if (state.active_connection is self and
                    state.active_generation == self._resume_generation):
                state.active_connection = None
                state.active_generation = -1
            if state.pending_gateway_connection is self:
                state.pending_gateway_connection = None
                state.pending_resume_ticket = None
            if (state.pending_game_response_connection is self and
                    state.pending_game_response_generation == self._resume_generation):
                state.pending_game_response_connection = None
                state.pending_game_response_generation = -1
            self._pending_resume_ticket = None
            self._pending_resume_action = None
            self._pending_response_batch = None
            self._pending_response_offset = 0
            if self._state != "failed":
                self._state = "closed"

    def responses_sent(self, responses: tuple[ServerFrame, ...]) -> None:
        """Test/helper API matching a complete transport write of one response tuple."""
        for response in responses:
            self.response_sent(response, responses)

    def prepare_notifications(self, notifications) -> tuple[ServerFrame, ...]:
        """Pre-encode an owned, unsolicited batch without publishing its cursor."""
        with self._lock, self._plan._resume_lock:
            state = self._plan._resume_state(self._base._broker)
            if (self.kind != "game" or self.state != "initialized"
                    or state.active_connection is not self
                    or state.active_generation != self._resume_generation
                    or state.generation != self._resume_generation
                    or self._pending_response_batch is not None):
                raise InitializationError("notification-session-unavailable")
            if type(notifications) is not list or not 1 <= len(notifications) <= 64:
                raise InitializationError("notification-batch-invalid")
            if self._next_server_index + len(notifications) - 1 > MAX_SERVER_INDEX:
                raise InitializationError("server-index-exhausted")
            try:
                return tuple(self._server_frame(command, self._plan._codec.encode(message, values),
                            self._next_server_index + offset)
                    for offset, (command, message, values) in enumerate(notifications))
            except CodecError:
                raise InitializationError("notification-body-invalid") from None

    def publish_notifications(self, responses: tuple[ServerFrame, ...]) -> None:
        """Reserve a preflighted batch after the corresponding durable commit."""
        with self._lock, self._plan._resume_lock:
            state = self._plan._resume_state(self._base._broker)
            if (not responses or self.state != "initialized"
                    or state.active_connection is not self
                    or state.generation != self._resume_generation
                    or state.active_generation != self._resume_generation
                    or self._pending_response_batch is not None
                    or any(response.index != 0 or response.server_index != self._next_server_index + offset
                           for offset, response in enumerate(responses))):
                raise InitializationError("notification-session-unavailable")
            self._highest_server_index = responses[-1].server_index
            self._next_server_index = responses[-1].server_index + 1
            self._pending_response_batch = responses
            self._pending_response_offset = 0
            state.pending_game_response_connection = self
            state.pending_game_response_generation = self._resume_generation

    def response_sent(
        self, response: ServerFrame, responses: tuple[ServerFrame, ...]
    ) -> None:
        """Commit one H07 cursor only after its encoded frame drained successfully."""
        with self._lock, self._plan._resume_lock:
            if responses is not self._pending_response_batch:
                raise InitializationError("response-batch-not-pending")
            if (self._pending_response_offset >= len(responses) or
                    responses[self._pending_response_offset] is not response):
                self._reject(response.command, "response-batch-order-invalid")
            state = self._plan._resume_state(self._base._broker)
            if self.kind == "gateway" and self._pending_resume_ticket is not None:
                if len(responses) != 1:
                    self._reject(response.command, "gateway-relogin-response-invalid")
                if response.command != 10039:
                    self._reject(response.command, "gateway-relogin-response-invalid")
                if self._pending_resume_action == "new-session":
                    if response.index != 0 or response.server_index != 0:
                        self._reject(response.command, "gateway-new-session-response-invalid")
                    cursor = 0
                    if cursor + len(self._plan._items) > MAX_SERVER_INDEX:
                        self._reject(10038, "server-index-exhausted")
                    try:
                        generation = self._base._broker._bind_ticket_resume_server_index(
                            self._pending_resume_ticket, cursor
                        )
                    except SessionError as error:
                        self._reject(10038, error.code)
                    state.generation = generation
                    state.latest_server_index = 0
                    self._resume_generation = generation
                    # A fresh gateway login explicitly starts a new game session.
                    # Old connections cannot clear or publish into the new lease.
                    state.active_connection = None
                    state.active_generation = -1
                    state.pending_game_response_connection = None
                    state.pending_game_response_generation = -1
                    state.pending_gateway_connection = None
                    state.pending_resume_ticket = None
                    self._pending_resume_ticket = None
                    self._pending_resume_action = None
                    self._pending_response_batch = None
                    self._pending_response_offset = 0
                    return
                if self._pending_resume_action != "resume":
                    self._reject(response.command, "gateway-ticket-transition-invalid")
                if (state.pending_gateway_connection is not self or
                        state.pending_resume_ticket != self._pending_resume_ticket):
                    self._reject(None, "gateway-relogin-transition-stale")
                cursor = state.latest_server_index
                if cursor + len(self._plan._items) > MAX_SERVER_INDEX:
                    self._reject(10038, "server-index-exhausted")
                try:
                    generation = self._base._broker._bind_ticket_resume_server_index(
                        self._pending_resume_ticket, cursor
                    )
                except SessionError as error:
                    self._reject(10038, error.code)
                state.generation = generation
                self._resume_generation = generation
                state.pending_gateway_connection = None
                state.pending_resume_ticket = None
                self._pending_resume_ticket = None
                self._pending_resume_action = None
                self._pending_response_batch = None
                self._pending_response_offset = 0
                return
            if self.kind == "game":
                if (type(response.server_index) is not int or
                        not 0 <= response.server_index <= MAX_SERVER_INDEX):
                    self._reject(response.command, "response-server-index-invalid")
                if (state.active_connection is self and
                        state.active_generation == self._resume_generation and
                        state.generation == self._resume_generation):
                    if response.server_index < state.latest_server_index:
                        self._reject(response.command, "response-server-index-stale")
                    state.latest_server_index = response.server_index
                    if self._state == "authenticated":
                        self._resume_server_index = response.server_index
                        self._base._resume_server_index = response.server_index
            self._pending_response_offset += 1
            if self._pending_response_offset == len(responses):
                if (self.kind == "game" and
                        state.pending_game_response_connection is self and
                        state.pending_game_response_generation == self._resume_generation):
                    state.pending_game_response_connection = None
                    state.pending_game_response_generation = -1
                self._pending_response_batch = None
                self._pending_response_offset = 0

    def _release_active_lease(self) -> None:
        with self._plan._resume_lock:
            state = self._plan._resume_state(self._base._broker)
            if (state.active_connection is self and
                    state.active_generation == self._resume_generation):
                state.active_connection = None
                state.active_generation = -1

    def _discard_pending_output(self) -> None:
        with self._plan._resume_lock:
            state = self._plan._resume_state(self._base._broker)
            if state.pending_gateway_connection is self:
                state.pending_gateway_connection = None
                state.pending_resume_ticket = None
            if (state.pending_game_response_connection is self and
                    state.pending_game_response_generation == self._resume_generation):
                state.pending_game_response_connection = None
                state.pending_game_response_generation = -1
            self._pending_resume_ticket = None
            self._pending_resume_action = None
            self._pending_response_batch = None

    def _ensure_current_game_lease(self, command: int | None) -> None:
        state = self._plan._resume_state(self._base._broker)
        if state.pending_gateway_connection is not None:
            self._reject(command, "gateway-relogin-transition-pending")
        if (state.active_connection is not self or
                state.active_generation != self._resume_generation or
                state.generation != self._resume_generation):
            self._reject(command, "stale-game-connection")

    def _sync_base_events(self) -> None:
        """Append new H06 records at the time they occur, preserving one chronology."""
        base_events = self._base.events
        for record in base_events[self._base_event_offset:]:
            self._events.append(record)
        self._base_event_offset = len(base_events)

    def _phase(self) -> str:
        if self.kind == "gateway":
            return "gateway"
        if self._state in {"authenticated", "initialized"}:
            return "initialization"
        return "authentication"

    def _reject(self, command: int | None, code: str) -> None:
        phase = self._phase_for_failure()
        self._state = "failed"
        self._events.append(SessionEvent(phase, command, code))
        raise InitializationError(code)

    def _phase_for_failure(self) -> str:
        if self.kind == "gateway":
            return "gateway"
        if self._state in {"authenticated", "initialized"}:
            return "initialization"
        return "authentication"

    def _validate_initial_header(self, frame: ClientFrame) -> None:
        if (not isinstance(frame, ClientFrame) or type(frame.marker) is not int or frame.marker != 8 or
                type(frame.index) is not int or frame.index != 0 or
                type(frame.server_index) is not int or frame.server_index != 0 or
                type(frame.body) is not bytes):
            command = frame.command if isinstance(frame, ClientFrame) and type(frame.command) is int else None
            self._reject(command, "unsupported-initialization-prefix")

    def _validate_resume_header(
        self, frame: ClientFrame, *, expected_server_index: int | None = None
    ) -> None:
        command = frame.command if isinstance(frame, ClientFrame) and type(frame.command) is int else None
        if (not isinstance(frame, ClientFrame) or type(frame.marker) is not int or frame.marker != 8 or
                type(frame.index) is not int or frame.index != 0 or
                type(frame.server_index) is not int or
                not 0 <= frame.server_index <= MAX_SERVER_INDEX or
                type(frame.body) is not bytes):
            self._reject(command, "unsupported-initialization-prefix")
        if expected_server_index is not None and frame.server_index != expected_server_index:
            self._reject(command, "invalid-resume-server-index")

    def _validate_game_auth_request(self, frame: ClientFrame) -> object:
        self._validate_resume_header(frame)
        state = self._plan._resume_state(self._base._broker)
        if state.pending_gateway_connection is not None:
            self._reject(frame.command, "gateway-relogin-transition-pending")
        if frame.server_index != state.latest_server_index:
            self._reject(frame.command, "resume-cursor-mismatch")
        try:
            values = self._plan._codec.decode("p10_pb.cs_10042", frame.body)
            ticket = self._base._broker._validate_game_request(values)
        except SessionError as error:
            self._reject(frame.command, error.code)
        except CodecError:
            self._reject(frame.command, "protobuf-decode-failed")
        if ticket.resume_bound:
            if (ticket.resume_generation != state.generation or
                    ticket.resume_server_index != state.latest_server_index):
                self._reject(frame.command, "ticket-resume-stale")
        elif state.generation != 0 or state.latest_server_index != 0:
            self._reject(frame.command, "resume-ticket-required")
        if frame.server_index != ticket.resume_server_index:
            self._reject(frame.command, "ticket-resume-server-index-mismatch")
        if (state.active_connection is not None and
                state.active_generation == state.generation):
            self._reject(frame.command, "parallel-game-connection")
        return ticket

    def _validate_postauth_header(self, frame: ClientFrame, *, heartbeat: bool) -> None:
        command = frame.command if isinstance(frame, ClientFrame) and type(frame.command) is int else None
        if (not isinstance(frame, ClientFrame) or type(frame.marker) is not int or frame.marker not in (7, 8) or
                type(frame.index) is not int or not 0 <= frame.index <= MAX_SERVER_INDEX or
                type(frame.server_index) is not int or type(frame.body) is not bytes):
            self._reject(command, "invalid-postauthentication-header")
        if heartbeat and frame.index != 0:
            self._reject(command, "invalid-postauthentication-header")
        if frame.server_index < self._last_ack or frame.server_index > self._highest_server_index:
            self._reject(command, "invalid-server-acknowledgement")

    def _server_frame(
        self, command: int, body: bytes, server_index: int, *, index: int = 0
    ) -> ServerFrame:
        return ServerFrame(command=command, index=index, server_index=server_index, body=body, compress=0)

    def _handle_extension_rpc(self, frame: ClientFrame) -> tuple[ServerFrame, ...] | None:
        """Allow a provider to handle narrowly scoped post-initialization RPCs."""
        return None

    def _handle_skin_selection(self, frame: ClientFrame) -> tuple[ServerFrame, ...]:
        self._validate_postauth_header(frame, heartbeat=False)
        if not 1 <= frame.index <= MAX_SERVER_INDEX or frame.index <= self._last_request_index:
            self._reject(frame.command, "invalid-skin-selection-request-index")
        try:
            request = self._plan._codec.decode("p14_pb.cs_14034", frame.body)
        except CodecError:
            self._reject(frame.command, "skin-selection-payload-invalid")
        hero_id = request.get("hero_id")
        skin_id = request.get("skin_id")
        if hero_id != HERO_ID or skin_id not in (0, HERO_ID):
            self._reject(frame.command, "skin-selection-not-supported")
        normalized_skin_id = 0 if skin_id == HERO_ID else skin_id

        server_index = self._next_server_index
        if server_index > MAX_SERVER_INDEX:
            self._reject(frame.command, "server-index-exhausted")
        try:
            body = self._plan._codec.encode("p14_pb.sc_14035", {"result": 0})
        except CodecError:
            self._reject(frame.command, "skin-selection-response-invalid")
        response = self._server_frame(14035, body, server_index, index=frame.index)

        # Commit only after the complete reply has encoded successfully.
        self._using_skin = normalized_skin_id
        self._last_request_index = frame.index
        self._last_ack = frame.server_index
        self._highest_server_index = server_index
        self._next_server_index = server_index + 1
        self._events.append(SessionEvent("initialization", 14034, "base_skin_selected"))
        return (response,)

    def _handle_hero_info_query(self, frame: ClientFrame) -> tuple[ServerFrame, ...]:
        """Acknowledge an owned-hero info query without retaining its hero ID."""
        self._validate_postauth_header(frame, heartbeat=False)
        if not 1 <= frame.index <= MAX_SERVER_INDEX or frame.index <= self._last_request_index:
            self._reject(frame.command, "invalid-hero-info-request-index")
        try:
            request = self._plan._codec.decode("p14_pb.cs_14042", frame.body)
        except CodecError:
            self._reject(frame.command, "hero-info-payload-invalid")
        hero_id = request.get("hero_id")
        if type(hero_id) is not int:
            self._reject(frame.command, "hero-info-payload-invalid")
        if self._plan._content["format_version"] in (5, 6):
            allowed_heroes = self._plan._content["allowed_hero_skins"]
            is_owned = str(hero_id) in allowed_heroes
        else:
            is_owned = hero_id == HERO_ID
        if not is_owned:
            self._reject(frame.command, "hero-info-not-owned")

        server_index = self._next_server_index
        if server_index > MAX_SERVER_INDEX:
            self._reject(frame.command, "server-index-exhausted")
        try:
            body = self._plan._codec.encode("p14_pb.sc_14043", {"result": 0})
        except CodecError:
            self._reject(frame.command, "hero-info-response-invalid")
        response = self._server_frame(14043, body, server_index, index=frame.index)

        # The request is informational only; commit only the RPC sequence, never its ID.
        self._last_request_index = frame.index
        self._last_ack = frame.server_index
        self._highest_server_index = server_index
        self._next_server_index = server_index + 1
        self._events.append(SessionEvent("initialization", 14042, "local_hero_info_acknowledged"))
        return (response,)

    def _handle_poster_touch(self, frame: ClientFrame) -> tuple[ServerFrame, ...]:
        """Acknowledge the current client's empty touch RPC with local-only accounting."""
        self._validate_postauth_header(frame, heartbeat=False)
        if not 1 <= frame.index <= MAX_SERVER_INDEX or frame.index <= self._last_request_index:
            self._reject(frame.command, "invalid-poster-touch-request-index")
        if frame.body != b"":
            self._reject(frame.command, "poster-touch-payload-not-empty")
        try:
            request = self._plan._codec.decode("p32_pb.cs_32054", frame.body)
        except CodecError:
            self._reject(frame.command, "poster-touch-payload-invalid")
        if request != {}:
            self._reject(frame.command, "poster-touch-payload-invalid")
        if self._poster_touch_count >= _UINT32_MAX:
            self._reject(frame.command, "poster-touch-limit-exceeded")

        server_index = self._next_server_index
        if server_index > MAX_SERVER_INDEX:
            self._reject(frame.command, "server-index-exhausted")
        try:
            body = self._plan._codec.encode("p32_pb.sc_32055", {"result": 0})
        except CodecError:
            self._reject(frame.command, "poster-touch-response-invalid")
        response = self._server_frame(32055, body, server_index, index=frame.index)

        # Commit request/sequence/counter state only after the complete reply encodes.
        self._last_request_index = frame.index
        self._last_ack = frame.server_index
        self._highest_server_index = server_index
        self._next_server_index = server_index + 1
        self._poster_touch_count += 1
        self._events.append(SessionEvent("initialization", 32054, "local_poster_touch_acknowledged"))
        return (response,)

    def _handle_gateway_relogin(self, frame: ClientFrame) -> tuple[ServerFrame, ...]:
        self._validate_postauth_header(frame, heartbeat=False)
        if frame.marker != 8 or frame.index != 0:
            self._reject(frame.command, "invalid-gateway-relogin-header")
        if self._gateway_relogin_count >= MAX_GATEWAY_RELOGIN_REQUESTS:
            self._reject(frame.command, "gateway-relogin-limit-exceeded")

        resume_state = self._plan._resume_state(self._base._broker)
        if self._resume_generation != resume_state.generation:
            self._reject(frame.command, "stale-gateway-connection")
        if resume_state.pending_gateway_connection is not None:
            self._reject(frame.command, "gateway-relogin-transition-pending")
        if resume_state.pending_game_response_connection is not None:
            self._reject(frame.command, "game-response-send-pending")
        if resume_state.latest_server_index + len(self._plan._items) > MAX_SERVER_INDEX:
            self._reject(frame.command, "server-index-exhausted")

        server_index = self._next_server_index
        if server_index > MAX_SERVER_INDEX:
            self._reject(frame.command, "server-index-exhausted")

        # H06 handlers are one-shot. Revalidate the complete original request on a fresh base.
        new_base = self._base._broker.new_connection("gateway", "authentication")
        retry_frame = ClientFrame(10038, 0, 0, frame.body, 8)
        self._base = new_base
        self._base_event_offset = 0
        try:
            response = self._base.handle(retry_frame)
        finally:
            self._sync_base_events()
        if response is None or response.command != 10039:
            self._reject(frame.command, "gateway-relogin-response-missing")
        try:
            ticket_values = self._plan._codec.decode("p10_pb.sc_10039", response.body)
        except CodecError:
            self._reject(frame.command, "gateway-relogin-ticket-invalid")
        gstoken = ticket_values.get("gstoken")
        if type(gstoken) is not str or not gstoken:
            self._reject(frame.command, "gateway-relogin-ticket-invalid")
        wrapped = self._server_frame(10039, response.body, server_index)

        resume_state.pending_gateway_connection = self
        resume_state.pending_resume_ticket = gstoken
        self._pending_resume_ticket = gstoken
        self._pending_resume_action = "resume"
        self._last_ack = frame.server_index
        self._highest_server_index = server_index
        self._next_server_index = server_index + 1
        self._gateway_relogin_count += 1
        self._events.append(SessionEvent("gateway", 10038, "gateway_relogin_ticket_issued"))
        return (wrapped,)

    def _validate_auxiliary_push_header(self, frame: ClientFrame) -> None:
        self._validate_postauth_header(frame, heartbeat=False)
        if frame.index != 0:
            self._reject(frame.command, "invalid-auxiliary-push-index")
        if self._auxiliary_push_count >= MAX_AUXILIARY_PUSHES:
            self._reject(frame.command, "auxiliary-push-limit-exceeded")

    def _accept_auxiliary_push(self, frame: ClientFrame, event_code: str) -> tuple[ServerFrame, ...]:
        self._last_ack = frame.server_index
        self._auxiliary_push_count += 1
        self._events.append(SessionEvent("initialization", frame.command, event_code))
        return ()

    def _handle_poster_selection_push(self, frame: ClientFrame) -> tuple[ServerFrame, ...]:
        self._validate_auxiliary_push_header(frame)
        try:
            request = self._plan._codec.decode("p32_pb.cs_32132", frame.body)
        except CodecError:
            self._reject(frame.command, "poster-selection-payload-invalid")
        if (request.get("background_id") != SCENE_ID or
                request.get("hero_id") != HERO_ID):
            self._reject(frame.command, "poster-selection-not-supported")
        return self._accept_auxiliary_push(frame, "poster_selection_confirmed")

    def _handle_chat_ui_notification_push(self, frame: ClientFrame) -> tuple[ServerFrame, ...]:
        self._validate_auxiliary_push_header(frame)
        try:
            request = self._plan._codec.decode("p27_pb.cs_27012", frame.body)
        except CodecError:
            self._reject(frame.command, "chat-presence-payload-invalid")
        if request.get("operation") != 2:
            self._reject(frame.command, "chat-presence-not-supported")
        return self._accept_auxiliary_push(frame, "chat_ui_notification_local_accepted")

    def _handle_empty_chat_receipt_push(self, frame: ClientFrame) -> tuple[ServerFrame, ...]:
        self._validate_auxiliary_push_header(frame)
        try:
            request = self._plan._codec.decode("p19_pb.cs_19036", frame.body)
        except CodecError:
            self._reject(frame.command, "empty-chat-receipt-payload-invalid")
        if request.get("msg_id_list", []) != [] or request.get("channel") != 2:
            self._reject(frame.command, "empty-chat-receipt-not-supported")
        return self._accept_auxiliary_push(frame, "empty_chat_receipt_accepted")

    def _handle_telemetry_push(self, frame: ClientFrame) -> tuple[ServerFrame, ...]:
        self._validate_auxiliary_push_header(frame)
        if len(frame.body) > MAX_TELEMETRY_FRAME_BYTES:
            self._reject(frame.command, "local-telemetry-payload-too-large")
        try:
            request = self._plan._codec.decode("p38_pb.cs_38014", frame.body)
        except CodecError:
            self._reject(frame.command, "local-telemetry-payload-invalid")
        records = request.get("log_list", [])
        if type(records) is not list or len(records) != 1:
            self._reject(frame.command, "local-telemetry-shape-unsupported")
        record = records[0]
        event_name = record.get("event_name")
        attribute_json = record.get("attribute_json")
        if (type(event_name) is not str or not event_name or
                len(event_name) > MAX_TELEMETRY_EVENT_CHARS or
                type(attribute_json) is not str):
            self._reject(frame.command, "local-telemetry-record-invalid")
        try:
            event_bytes = event_name.encode("utf-8", errors="strict")
            attribute_bytes = attribute_json.encode("utf-8", errors="strict")
        except UnicodeError:
            self._reject(frame.command, "local-telemetry-record-invalid")
        if (len(event_bytes) > MAX_TELEMETRY_EVENT_BYTES or
                len(attribute_bytes) > MAX_TELEMETRY_ATTRIBUTE_BYTES or
                not _valid_telemetry_json(attribute_json)):
            self._reject(frame.command, "local-telemetry-record-invalid")
        # The source strings and parsed value are intentionally not retained.
        return self._accept_auxiliary_push(frame, "local_telemetry_discarded")

    def _handle_stay_time_push(self, frame: ClientFrame) -> tuple[ServerFrame, ...]:
        """Bounded local handling for the current client's one-way stay-time push."""
        self._validate_auxiliary_push_header(frame)
        if len(frame.body) > MAX_TELEMETRY_FRAME_BYTES:
            self._reject(frame.command, "local-stay-time-payload-too-large")
        try:
            request = self._plan._codec.decode("p38_pb.cs_38016", frame.body)
        except CodecError:
            self._reject(frame.command, "local-stay-time-payload-invalid")
        records = request.get("log_list", [])
        if type(records) is not list or len(records) > MAX_STAY_TIME_RECORDS:
            self._reject(frame.command, "local-stay-time-shape-unsupported")
        for record in records:
            if type(record) is not dict or set(record) != {"id", "time"}:
                self._reject(frame.command, "local-stay-time-record-invalid")
            record_id = record["id"]
            duration = record["time"]
            if (type(record_id) is not str or not record_id or
                    type(duration) is not int or not 0 <= duration <= _UINT32_MAX):
                self._reject(frame.command, "local-stay-time-record-invalid")
            try:
                record_id_bytes = record_id.encode("utf-8", errors="strict")
            except UnicodeError:
                self._reject(frame.command, "local-stay-time-record-invalid")
            if len(record_id_bytes) > MAX_STAY_TIME_ID_BYTES:
                self._reject(frame.command, "local-stay-time-record-invalid")
        # IDs and durations are deliberately neither retained nor logged.
        return self._accept_auxiliary_push(frame, "local_stay_time_discarded")

    def _handle_home_scene(self, frame: ClientFrame) -> tuple[ServerFrame, ...]:
        self._validate_postauth_header(frame, heartbeat=False)
        if not 1 <= frame.index <= MAX_SERVER_INDEX or frame.index <= self._last_request_index:
            self._reject(frame.command, "invalid-home-scene-request-index")
        try:
            request = self._plan._codec.decode("p32_pb.cs_32108", frame.body)
        except CodecError:
            self._reject(frame.command, "home-scene-payload-invalid")
        scene_id = request.get("poster_background_id")
        if type(scene_id) is not int:
            self._reject(frame.command, "home-scene-not-supported")
        if scene_id != self._plan._content["starter"]["scene_id"]:
            code = (
                "home-scene-other-client-default-unsupported"
                if scene_id == KNOWN_ALTERNATE_DEFAULT_SCENE_ID
                else "home-scene-not-supported"
            )
            self._reject(frame.command, code)

        server_index = self._next_server_index
        if server_index > MAX_SERVER_INDEX:
            self._reject(frame.command, "server-index-exhausted")
        try:
            body = self._plan._codec.encode("p32_pb.sc_32109", {"result": 0})
        except CodecError:
            self._reject(frame.command, "home-scene-response-invalid")
        response = self._server_frame(32109, body, server_index, index=frame.index)

        # Commit request and sequence state only after both bodies have validated.
        self._last_request_index = frame.index
        self._last_ack = frame.server_index
        self._highest_server_index = server_index
        self._next_server_index = server_index + 1
        self._home_scene_confirmed = True
        self._events.append(SessionEvent("initialization", 32108, "home_scene_default_confirmed"))
        return (response,)

    def _handle_home_bgm(self, frame: ClientFrame) -> tuple[ServerFrame, ...]:
        self._validate_postauth_header(frame, heartbeat=False)
        if not 1 <= frame.index <= MAX_SERVER_INDEX or frame.index <= self._last_request_index:
            self._reject(frame.command, "invalid-home-bgm-request-index")
        if not self._home_scene_confirmed:
            self._reject(frame.command, "home-bgm-before-home-scene")
        try:
            request = self._plan._codec.decode("p12_pb.cs_12026", frame.body)
        except CodecError:
            self._reject(frame.command, "home-bgm-payload-invalid")
        music_id = request.get("id")
        if type(music_id) is not int or music_id != DEFAULT_SCENE_BGM_ID:
            self._reject(frame.command, "home-bgm-not-supported")

        server_index = self._next_server_index
        if server_index > MAX_SERVER_INDEX:
            self._reject(frame.command, "server-index-exhausted")
        try:
            body = self._plan._codec.encode("p12_pb.sc_12027", {"result": 0})
        except CodecError:
            self._reject(frame.command, "home-bgm-response-invalid")
        response = self._server_frame(12027, body, server_index, index=frame.index)

        # Commit local selection and sequence state only after response encoding.
        self._selected_bgm_id = music_id
        self._last_request_index = frame.index
        self._last_ack = frame.server_index
        self._highest_server_index = server_index
        self._next_server_index = server_index + 1
        self._events.append(SessionEvent("initialization", 12026, "home_default_bgm_selected"))
        return (response,)

    def _handle_heartbeat(self, frame: ClientFrame) -> tuple[ServerFrame, ...]:
        self._validate_postauth_header(frame, heartbeat=True)
        try:
            request = self._plan._codec.decode("p10_pb.cs_10050", frame.body)
        except CodecError:
            self._reject(frame.command, "heartbeat-payload-invalid")
        need_request = request.get("need_request")
        if type(need_request) is not int or need_request not in (0, 1):
            self._reject(frame.command, "heartbeat-request-invalid")
        now = self._plan._now()
        server_index = self._next_server_index
        if server_index > MAX_SERVER_INDEX:
            self._reject(frame.command, "server-index-exhausted")
        try:
            body = self._plan._codec.encode(
                "p10_pb.sc_10051",
                {"state": 0, "timestamp": now, "verify_timestamp": SERVER_TIME_VERIFY_ANCHOR},
            )
        except CodecError:
            self._reject(frame.command, "heartbeat-response-invalid")
        response = self._server_frame(10051, body, server_index)
        notifications = []
        pending_signature = None
        from v5_server.business.h07_settings_store import SettingsStoreError
        try:
            from v5_server.business.h08_canteen_business import heartbeat_snapshot
            snapshot = (heartbeat_snapshot(self._plan, now)
                        if self.kind == "game" and self._state == "initialized" else None)
        except (ValueError, InitializationError, SettingsStoreError):
            # A business projection error must not invalidate the heartbeat.
            # No account data or exception text is written to diagnostics.
            self._events.append(SessionEvent(self._phase(), 10050, "canteen_business_tick_skipped"))
            snapshot = None
        if snapshot is not None:
            tick, business, ingredients = snapshot
            prior = getattr(self, "_canteen_business_push", None)
            if prior is None or tick > prior[0]:
                prior_ingredients = {} if prior is None else prior[1]
                changed = [{"id": item, "num": amount} for item, amount in sorted(ingredients.items())
                           if prior_ingredients.get(item) != amount]
                values = []
                if changed:
                    values.append((17023, "p17_pb.sc_17023", {"back_home_list": changed}))
                values.append((58023, "p58_pb.sc_58023", business))
                if server_index + len(values) <= MAX_SERVER_INDEX:
                    for offset, (command, message, payload) in enumerate(values, 1):
                        push_body = self._plan._codec.encode(message, payload)
                        notifications.append(self._server_frame(command, push_body, server_index + offset, index=0))
                    pending_signature = (tick, ingredients)
        self._last_ack = frame.server_index
        self._highest_server_index = server_index + len(notifications)
        self._next_server_index = self._highest_server_index + 1
        if pending_signature is not None:
            self._canteen_business_push = pending_signature
        self._events.append(SessionEvent(self._phase(), 10050, "heartbeat_replied"))
        return (response, *notifications)

    def _handle_initialization(self, frame: ClientFrame) -> tuple[ServerFrame, ...]:
        # H06 owns and validates the exact old-prefix 10200 boundary.
        try:
            boundary = self._base.handle(frame)
        except SessionError:
            self._sync_base_events()
            self._state = "failed"
            raise
        self._sync_base_events()
        if boundary is not None:
            self._reject(10200, "initialization-boundary-response-unexpected")
        now = self._plan._now()
        transaction = getattr(self._plan, '_actual_login_transaction', None)
        context = transaction(now) if callable(transaction) else nullcontext(None)
        with context as token:
            frames, last_index = self._prepare_initialization_frames(now)
            if token is not None:
                # A body may encode successfully yet exceed a wire frame limit.
                # Count an actual login only after every required frame fits.
                try:
                    for outbound in frames:
                        encode_server_frame(outbound)
                except FramingError:
                    self._reject(10200, 'initialization-frame-encoding-failed')
                self._plan._commit_actual_login(token)
        self._highest_server_index = last_index
        self._next_server_index = last_index + 1
        self._last_ack = frame.server_index
        self._state = "initialized"
        self._events.append(SessionEvent("initialization", 10200, "initialization_batch_ready"))
        return frames

    def _prepare_initialization_frames(self, now: int) -> tuple[tuple[ServerFrame, ...], int]:
        bodies = self._plan._encode_provider_bodies(now)
        records = list(zip(self._plan._items, bodies, strict=True))
        select_record = getattr(self._plan, "_initialization_record_enabled", None)
        if callable(select_record):
            selected = []
            for record in records:
                command = record[0][0]
                enabled = select_record(command, now)
                if type(enabled) is not bool:
                    raise InitializationError("initialization-record-selection-invalid")
                if enabled:
                    selected.append(record)
                else:
                    self._events.append(SessionEvent(
                        "initialization", command, "inactive_activity_initialization_skipped",
                    ))
            records = selected
        login_notification = getattr(self._plan, '_actual_login_initialization_notification', None)
        if callable(login_notification):
            try:
                notification = login_notification()
                if notification is not None:
                    command, message, values = notification
                    position = next((index for index, record in enumerate(records)
                                     if record[0][0] == 10201), len(records))
                    records.insert(position, ((command, None, message), self._plan._codec.encode(message, values)))
            except (CodecError, ValueError):
                self._reject(10200, 'actual-login-initialization-invalid')
        if getattr(self._plan, "_role_transactions_enabled", False):
            from v5_server.business.h08_weekly_modes import initialization_notifications as weekly_notifications
            try:
                for command, message, values in weekly_notifications(self._plan):
                    records.append(((command, None, message), self._plan._codec.encode(message, values)))
            except (CodecError, ValueError):
                self._reject(10200, "weekly-initialization-invalid")
            from v5_server.business.h08_gm import initialization_notifications
            try:
                for command, message, values in initialization_notifications(self._plan):
                    records.append(((command, None, message), self._plan._codec.encode(message, values)))
            except (CodecError, ValueError):
                self._reject(10200, "gm-initialization-invalid")
        last_index = self._next_server_index + len(records) - 1
        if last_index > MAX_SERVER_INDEX:
            self._reject(10200, "server-index-exhausted")
        # Every body is encoded before the response batch or connection state is exposed.
        frames = tuple(
            self._server_frame(command, body, self._next_server_index + offset)
            for offset, ((command, _provider, _message), body) in enumerate(records)
        )
        return frames, last_index

    def handle(self, frame: ClientFrame) -> tuple[ServerFrame, ...]:
        with self._lock, self._plan._resume_lock:
            command = frame.command if isinstance(frame, ClientFrame) and type(frame.command) is int else None
            if self.state in {"failed", "closed"}:
                self._reject(command, "connection-closed")
            try:
                responses = self._dispatch_frame(frame, command)
                self._pending_response_batch = responses if responses else None
                if responses and self.kind == "game":
                    state = self._plan._resume_state(self._base._broker)
                    if (state.active_connection is self and
                            state.active_generation == self._resume_generation and
                            state.generation == self._resume_generation):
                        if (state.pending_game_response_connection is not None and
                                state.pending_game_response_connection is not self):
                            self._reject(command, "game-response-send-pending")
                        state.pending_game_response_connection = self
                        state.pending_game_response_generation = self._resume_generation
                return responses
            except InitializationError as error:
                if self._state != "failed":
                    phase = self._phase_for_failure()
                    self._events.append(SessionEvent(phase, command, error.code))
                    self._state = "failed"
                self._discard_pending_output()
                self._release_active_lease()
                raise
            except SessionError:
                self._state = "failed"
                self._discard_pending_output()
                self._release_active_lease()
                raise

    def _dispatch_frame(
        self, frame: ClientFrame, command: int | None
    ) -> tuple[ServerFrame, ...]:
        if self.kind == "gateway" and self._state == "open":
            if command != 10038:
                self._reject(command, "unsupported-client-command")
            self._validate_initial_header(frame)
            try:
                response = self._base.handle(frame)
            finally:
                self._sync_base_events()
            if response is None or response.command != 10039:
                self._reject(command, "gateway-response-missing")
            try:
                ticket_values = self._plan._codec.decode("p10_pb.sc_10039", response.body)
            except CodecError:
                self._reject(command, "gateway-ticket-invalid")
            gstoken = ticket_values.get("gstoken")
            if type(gstoken) is not str or not gstoken:
                self._reject(command, "gateway-ticket-invalid")
            state = self._plan._resume_state(self._base._broker)
            # A new launcher begins at cursor zero, but only after the issued
            # ticket's response has been drained by the transport.
            self._pending_resume_ticket = gstoken
            self._pending_resume_action = "new-session"
            self._resume_generation = state.generation
            self._state = "gateway_issued"
            self._events.append(SessionEvent("gateway", 10038, "new_session_ticket_issued"))
            return (response,)

        if self.kind == "game" and self._state == "open":
            if command != 10042:
                self._reject(command, "unsupported-client-command")
            ticket = self._validate_game_auth_request(frame)
            state = self._plan._resume_state(self._base._broker)
            try:
                response = self._base.handle(frame)
            finally:
                self._sync_base_events()
            if response is None:
                self._reject(command, "authentication-response-missing")
            if response.server_index != ticket.resume_server_index:
                self._reject(command, "authentication-resume-response-mismatch")
            state.active_connection = self
            state.active_generation = state.generation
            self._resume_generation = state.generation
            self._resume_server_index = ticket.resume_server_index
            self._last_ack = ticket.resume_server_index
            self._highest_server_index = ticket.resume_server_index
            self._next_server_index = ticket.resume_server_index + 1
            self._state = "authenticated"
            return (response,)

        if self.kind == "gateway" and self._state == "gateway_issued":
            state = self._plan._resume_state(self._base._broker)
            if self._resume_generation != state.generation:
                self._reject(command, "stale-gateway-connection")
            if command == 10038:
                return self._handle_gateway_relogin(frame)
            if command != 10050:
                self._validate_postauth_header(frame, heartbeat=False)
                self._reject(command, "unsupported-client-command")
            return self._handle_heartbeat(frame)

        if self.kind == "game" and self._state == "authenticated":
            self._ensure_current_game_lease(command)
            if command == 10200:
                self._validate_resume_header(
                    frame, expected_server_index=self._resume_server_index
                )
                return self._handle_initialization(frame)
            self._validate_postauth_header(frame, heartbeat=command == 10050)
            if command == 10050:
                return self._handle_heartbeat(frame)
            self._reject(command, "unsupported-client-command")

        if self.kind == "game" and self._state == "initialized":
            self._ensure_current_game_lease(command)
            extension_reply = self._handle_extension_rpc(frame)
            if extension_reply is not None:
                return extension_reply
            if command == 14042 and self._plan._content["format_version"] in (3, 4, 5, 6):
                return self._handle_hero_info_query(frame)
            if command == 32054 and self._plan._content["format_version"] in (3, 4, 5, 6):
                return self._handle_poster_touch(frame)
            if command == 14034 and self._plan._content["format_version"] in (3, 4, 5, 6):
                return self._handle_skin_selection(frame)
            if command == 32108 and self._plan._content["format_version"] in (3, 4, 5, 6):
                return self._handle_home_scene(frame)
            if command == 12026 and self._plan._content["format_version"] in (3, 4, 5, 6):
                return self._handle_home_bgm(frame)
            if command == 32132 and self._plan._content["format_version"] in (3, 4, 5, 6):
                return self._handle_poster_selection_push(frame)
            if command == 27012 and self._plan._content["format_version"] in (3, 4, 5, 6):
                return self._handle_chat_ui_notification_push(frame)
            if command == 19036 and self._plan._content["format_version"] in (3, 4, 5, 6):
                return self._handle_empty_chat_receipt_push(frame)
            if command == 38014 and self._plan._content["format_version"] in (3, 4, 5, 6):
                return self._handle_telemetry_push(frame)
            if command == 38016 and self._plan._content["format_version"] in (3, 4, 5, 6):
                return self._handle_stay_time_push(frame)
            if command != 10050:
                self._validate_postauth_header(frame, heartbeat=False)
                self._reject(command, "unsupported-client-command")
            return self._handle_heartbeat(frame)

        self._reject(command, "unsupported-client-command")


__all__ = ["InitializationError", "InitializationPlan", "InitializationConnection"]


def load_initialization_plan(schema_raw, content_raw, seed_raw, plan_raw, *, session_config_sha256, clock=None):
    """Select an explicit artifact generation without weakening either contract."""
    content = _load_json(content_raw, "initialization-content")
    if content.get("format_version") in (5, 6):
        from v5_server.business.h07_account_snapshot import OwnAccountPlan
        implementation = OwnAccountPlan
    else:
        implementation = InitializationPlan
    return implementation(schema_raw, content_raw, seed_raw, plan_raw,
                          session_config_sha256=session_config_sha256, clock=clock)
