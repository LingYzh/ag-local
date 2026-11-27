"""Runtime provider for a session-bound, own-account H07 snapshot.

This provider consumes only normalized JSON artifacts. Authentication remains
owned by H06 and the provider emits typed protobuf initialization messages.
"""
from __future__ import annotations

import json
import hashlib
import math
import re
import secrets
from copy import deepcopy
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from typing import Callable

from v5_server.business import h07_initialization as _initialization
from v5_server.business.h06_session import (
    SCHEMA_SHA256,
    SERVER_TIME_VERIFY_ANCHOR,
    SessionBroker,
    SessionError,
    SessionEvent,
)
from v5_server.network.codec import Codec, CodecError
from v5_server.network.framing import ClientFrame


CURRENT_TUPLE = _initialization.CURRENT_TUPLE
CURRENT_BUNDLE_SHA256 = _initialization.CURRENT_BUNDLE_SHA256
PLAN_ID = "531-own-account-hall-v1"
ORIGIN = "own-account-capture"
MAX_ARTIFACT_BYTES = 4 * 1024 * 1024
MAX_RECORDS = 256
MAX_RECORD_CODEC_BYTES = 1024 * 1024
MAX_SERVER_INDEX = _initialization.MAX_SERVER_INDEX
_UINT32_MAX = 0xFFFFFFFF
_HASH_RE = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)
_MESSAGE_RE = re.compile(r"p([0-9]{2})_pb\.sc_([0-9]{5})\Z", re.ASCII)
_REQUIRED_COMMANDS = frozenset({
    23009, 12009, 14009, 13009, 15009, 17009, 32009, 46011,
    59001, 11013, 11015, 34023,
})
_FORBIDDEN_COMMANDS = frozenset({10038, 10039, 10042, 10043, 10050, 10051})
_REPEATABLE_COMMANDS = frozenset({24009, 25009, 16015, 68151, 68161, 64031, 60201})
_CLOCK_COMMANDS = frozenset({10503, 10201})
# Frozen ActivityCfg template 433. Its 89801 callback unconditionally indexes
# ActivityCfg[GetModeActivityId(433)], which is nil when every round is closed.
_MODE4_ACTIVITY_IDS = frozenset({4243301, 4343301, 4443301, 4443302, 4443303, 4443304})
_CREDENTIAL_KEY_PARTS = ("token", "password", "secret", "gstoken", "uid_sign")
Clock = Callable[[], int]


class _InvalidJSONConstant(Exception):
    pass


class _InvalidJSONNumber(Exception):
    pass


def _invalid_constant(_value: str):
    raise _InvalidJSONConstant()


def _finite_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise _InvalidJSONNumber()
    return number


def _load_artifact(raw: object, label: str) -> dict:
    if type(raw) is not bytes or len(raw) > MAX_ARTIFACT_BYTES:
        raise _initialization.InitializationError("own-account-%s-bytes-invalid" % label)
    try:
        value = json.loads(
            raw.decode("utf-8", errors="strict"),
            object_pairs_hook=_initialization._json_object,
            parse_constant=_invalid_constant,
            parse_float=_finite_float,
        )
    except (UnicodeError, json.JSONDecodeError, _initialization._DuplicateJSONKey,
            _InvalidJSONConstant, _InvalidJSONNumber, RecursionError, ValueError, OverflowError):
        raise _initialization.InitializationError("own-account-%s-json-invalid" % label) from None
    if type(value) is not dict:
        raise _initialization.InitializationError("own-account-%s-root-invalid" % label)
    return value


def _exact(value: object, keys: set[str], code: str) -> dict:
    if type(value) is not dict or set(value) != keys:
        raise _initialization.InitializationError(code)
    return value


def _positive_uint(value: object, bits: int = 32) -> bool:
    return type(value) is int and 1 <= value < (1 << bits)


def _nonnegative_uint(value: object, bits: int = 32) -> bool:
    return type(value) is int and 0 <= value < (1 << bits)


def _valid_hash(value: object) -> bool:
    return type(value) is str and _HASH_RE.fullmatch(value) is not None


def _check_tuple(value: object, code: str) -> None:
    if (type(value) is not dict or set(value) != set(CURRENT_TUPLE) or
            type(value.get("app")) is not int or
            type(value.get("resource")) is not int or
            type(value.get("version")) is not str or value != CURRENT_TUPLE):
        raise _initialization.InitializationError(code)


def _walk(value: object):
    pending = [value]
    while pending:
        current = pending.pop()
        if type(current) is dict:
            yield current
            pending.extend(current.values())
        elif type(current) is list:
            pending.extend(current)


def _reject_credentials(seed: dict) -> None:
    for item in _walk(seed):
        for key in item:
            folded = key.casefold()
            if folded == "user_id" or any(part in folded for part in _CREDENTIAL_KEY_PARTS):
                raise _initialization.InitializationError("own-account-seed-credential-field-forbidden")


def _validate_clock(clock: object) -> dict:
    value = _exact(
        clock,
        {"timezone_offset_minutes", "daily_refresh_hour"},
        "own-account-content-clock-invalid",
    )
    if (type(value["timezone_offset_minutes"]) is not int or
            value["timezone_offset_minutes"] != 480 or
            type(value["daily_refresh_hour"]) is not int or
            value["daily_refresh_hour"] != 5):
        raise _initialization.InitializationError("own-account-content-clock-invalid")
    return value


def _validate_allowed_ids(value: object, code: str) -> list[int]:
    if (type(value) is not list or not value or len(value) > 4096 or
            any(not _positive_uint(item) for item in value) or len(set(value)) != len(value)):
        raise _initialization.InitializationError(code)
    return value


def _validate_content(content: dict) -> dict:
    version = content.get("format_version")
    source_key = "initialization_policy_sha256" if version == 6 else "source_capture_sha256"
    _exact(
        content,
        {"format_version", "tuple", "bundle_sha256", "clock", "starter",
         "allowed_hero_skins", "allowed_scenes", "allowed_bgm", source_key},
        "own-account-content-shape-invalid",
    )
    if type(content["format_version"]) is not int or content["format_version"] not in (5, 6):
        raise _initialization.InitializationError("own-account-content-format-invalid")
    _check_tuple(content["tuple"], "own-account-content-tuple-invalid")
    if (type(content["bundle_sha256"]) is not str or
            content["bundle_sha256"] != CURRENT_BUNDLE_SHA256):
        raise _initialization.InitializationError("own-account-content-bundle-mismatch")
    if not _valid_hash(content[source_key]):
        raise _initialization.InitializationError("own-account-content-capture-hash-invalid")
    content["clock"] = _validate_clock(content["clock"])
    starter = _exact(
        content["starter"], {"hero_id", "skin_id", "scene_id"},
        "own-account-content-starter-invalid",
    )
    if (not _positive_uint(starter["hero_id"]) or
            not _nonnegative_uint(starter["skin_id"]) or
            not _positive_uint(starter["scene_id"])):
        raise _initialization.InitializationError("own-account-content-starter-invalid")
    allowed = content["allowed_hero_skins"]
    if type(allowed) is not dict or not allowed or len(allowed) > 4096:
        raise _initialization.InitializationError("own-account-content-hero-skins-invalid")
    for hero_key, skin_ids in allowed.items():
        if (type(hero_key) is not str or not hero_key.isascii() or not hero_key.isdecimal() or
                len(hero_key) > 10 or hero_key.startswith("0") or
                not _positive_uint(int(hero_key))):
            raise _initialization.InitializationError("own-account-content-hero-skins-invalid")
        allowed[hero_key] = _validate_allowed_ids(
            skin_ids, "own-account-content-hero-skins-invalid"
        )
    content["allowed_scenes"] = _validate_allowed_ids(
        content["allowed_scenes"], "own-account-content-scenes-invalid"
    )
    content["allowed_bgm"] = _validate_allowed_ids(
        content["allowed_bgm"], "own-account-content-bgm-invalid"
    )
    if _initialization.DEFAULT_SCENE_BGM_ID not in content["allowed_bgm"]:
        raise _initialization.InitializationError("own-account-content-bgm-default-missing")
    if starter["scene_id"] not in content["allowed_scenes"]:
        raise _initialization.InitializationError("own-account-content-starter-scene-invalid")
    if starter["skin_id"] != 0 and starter["skin_id"] not in allowed.get(str(starter["hero_id"]), []):
        raise _initialization.InitializationError("own-account-content-starter-skin-invalid")
    return content


def _validate_record_shape(record: object) -> dict:
    record = _exact(
        record, {"command", "message", "values"},
        "own-account-seed-record-invalid",
    )
    command = record["command"]
    message = record["message"]
    if (not _positive_uint(command) or command < 10000 or command > 99999 or
            command in _FORBIDDEN_COMMANDS or type(message) is not str):
        raise _initialization.InitializationError("own-account-seed-record-invalid")
    match = _MESSAGE_RE.fullmatch(message)
    if match is None or int(match.group(1)) != command // 1000 or int(match.group(2)) != command:
        raise _initialization.InitializationError("own-account-seed-record-namespace-invalid")
    if type(record["values"]) is not dict:
        raise _initialization.InitializationError("own-account-seed-record-values-invalid")
    return record


def _record_id_sets(
    records: list[dict],
) -> tuple[set[int], set[int], set[int], dict[int, set[int]], int, int, int]:
    values_by_command = {record["command"]: record["values"] for record in records}
    hero_values = values_by_command[14009]
    hero_rows = hero_values.get("hero_info_list")
    if type(hero_rows) is not list or not hero_rows:
        raise _initialization.InitializationError("own-account-seed-heroes-invalid")
    heroes: set[int] = set()
    unlocked_by_hero: dict[int, set[int]] = {}
    for row in hero_rows:
        if type(row) is not dict or type(row.get("hero_base_info")) is not dict:
            raise _initialization.InitializationError("own-account-seed-heroes-invalid")
        base = row["hero_base_info"]
        hero_id = base.get("id")
        if not _positive_uint(hero_id) or hero_id in heroes:
            raise _initialization.InitializationError("own-account-seed-heroes-invalid")
        heroes.add(hero_id)
        skins = {hero_id}
        unlocked_skins: set[int] = set()
        rows = row.get("unlocked_skin", [])
        if type(rows) is not list:
            raise _initialization.InitializationError("own-account-seed-skins-invalid")
        for skin in rows:
            if type(skin) is not dict or not _positive_uint(skin.get("skin_id")):
                raise _initialization.InitializationError("own-account-seed-skins-invalid")
            if skin["skin_id"] in unlocked_skins:
                raise _initialization.InitializationError("own-account-seed-skins-invalid")
            unlocked_skins.add(skin["skin_id"])
            skins.add(skin["skin_id"])
        unlocked_by_hero[hero_id] = skins
        for field in ("using_skin", "battle_using_skin"):
            skin_id = base.get(field)
            if not _nonnegative_uint(skin_id) or skin_id not in (0, *skins):
                raise _initialization.InitializationError("own-account-seed-skin-selection-invalid")

    equip_values = values_by_command[13009]
    equip_rows = equip_values.get("equip_list", [])
    if type(equip_rows) is not list:
        raise _initialization.InitializationError("own-account-seed-equipment-invalid")
    equips: set[int] = set()
    for row in equip_rows:
        if type(row) is not dict:
            raise _initialization.InitializationError("own-account-seed-equipment-invalid")
        equip_id = row.get("equip_id")
        if not _positive_uint(equip_id) or equip_id in equips:
            raise _initialization.InitializationError("own-account-seed-equipment-invalid")
        equips.add(equip_id)
        owner = row.get("hero_id", 0)
        if not _nonnegative_uint(owner) or owner != 0 and owner not in heroes:
            raise _initialization.InitializationError("own-account-seed-equipment-reference-invalid")

    servant_values = values_by_command[46011]
    servant_rows = servant_values.get("servant_list", [])
    if type(servant_rows) is not list:
        raise _initialization.InitializationError("own-account-seed-servants-invalid")
    servants: set[int] = set()
    for row in servant_rows:
        if type(row) is not dict:
            raise _initialization.InitializationError("own-account-seed-servants-invalid")
        servant_uid = row.get("uid")
        if not _positive_uint(servant_uid, 64) or servant_uid in servants:
            raise _initialization.InitializationError("own-account-seed-servants-invalid")
        servants.add(servant_uid)

    profile = values_by_command[32009]
    poster_hero = profile.get("poster_girl")
    if (not _positive_uint(poster_hero) or poster_hero not in heroes or
            type(profile.get("heroes")) is not list or not profile["heroes"] or
            any(not _positive_uint(hero_id) or hero_id not in heroes for hero_id in profile["heroes"]) or
            len(set(profile["heroes"])) != len(profile["heroes"])):
        raise _initialization.InitializationError("own-account-seed-poster-hero-invalid")
    # The poster skin is the active skin on its selected owned hero. The caller
    # compares this normalized value with content after validating the allowlist.
    poster_row = next(row for row in hero_rows if row["hero_base_info"]["id"] == poster_hero)
    poster_skin = poster_row["hero_base_info"]["using_skin"]
    poster_skin = poster_hero if poster_skin == 0 else poster_skin
    poster_background = profile.get("poster_background_id")
    if not _positive_uint(poster_background):
        raise _initialization.InitializationError("own-account-seed-poster-scene-invalid")

    for record in records:
        values = record["values"]
        # Validate graph references by the protocol field names in the pinned
        # schema. Zero remains the protocol's empty-slot sentinel.
        for node in _walk(values):
            for key, item in node.items():
                if key == "equip_id" and _positive_uint(item) and item not in equips:
                    raise _initialization.InitializationError("own-account-seed-equipment-reference-invalid")
                if key == "servant_uid" and _positive_uint(item, 64) and item not in servants:
                    raise _initialization.InitializationError("own-account-seed-servant-reference-invalid")
                if key in {"equip_list", "equip_id_list"} and type(item) is list and all(
                        type(reference) is int for reference in item):
                    if any(reference != 0 and reference not in equips for reference in item):
                        raise _initialization.InitializationError(
                            "own-account-seed-equipment-reference-invalid"
                        )
                if key in {"servant_list", "servant_uid_list"} and type(item) is list and all(
                        type(reference) is int for reference in item):
                    if any(reference != 0 and reference not in servants for reference in item):
                        raise _initialization.InitializationError(
                            "own-account-seed-servant-reference-invalid"
                        )

    return heroes, equips, servants, unlocked_by_hero, poster_hero, poster_skin, poster_background


def _validate_seed(seed: dict, content: dict, session_config_sha256: object, codec: Codec, schema_raw: bytes) -> tuple[dict, dict | None]:
    version = seed.get("format_version")
    provenance = ({"initialization_policy_sha256", "preset_sha256"} if version == 6
                  else {"capture_sha256", "snapshot_sha256"})
    _exact(
        seed,
        {"format_version", "tuple", "origin", "session_config_sha256", "records"} | provenance,
        "own-account-seed-shape-invalid",
    )
    if type(seed["format_version"]) is not int or seed["format_version"] not in (5, 6) or seed["format_version"] != content["format_version"]:
        raise _initialization.InitializationError("own-account-seed-format-invalid")
    _check_tuple(seed["tuple"], "own-account-seed-tuple-invalid")
    if seed["origin"] != ("generated-local-new-account" if version == 6 else ORIGIN):
        raise _initialization.InitializationError("own-account-seed-origin-invalid")
    if not _valid_hash(session_config_sha256):
        raise _initialization.InitializationError("own-account-session-hash-invalid")
    if seed["session_config_sha256"] != session_config_sha256:
        raise _initialization.InitializationError("own-account-seed-session-binding-invalid")
    if any(not _valid_hash(seed[key]) for key in provenance):
        raise _initialization.InitializationError("own-account-seed-source-hash-invalid")
    if (seed["initialization_policy_sha256"] != content["initialization_policy_sha256"] if version == 6
            else seed["capture_sha256"] != content["source_capture_sha256"]):
        raise _initialization.InitializationError("own-account-seed-capture-binding-invalid")
    records = seed["records"]
    if type(records) is not list or not records or len(records) > MAX_RECORDS:
        raise _initialization.InitializationError("own-account-seed-records-invalid")
    _reject_credentials(seed)
    for index, record in enumerate(records):
        record = _validate_record_shape(record)
        if record["command"] not in _REPEATABLE_COMMANDS and any(
            record["command"] == prior["command"] for prior in records[:index]
        ):
            raise _initialization.InitializationError("own-account-seed-record-duplicate")
        try:
            encoded = codec.encode(record["message"], record["values"])
        except CodecError:
            raise _initialization.InitializationError("own-account-seed-record-codec-invalid") from None
        if len(encoded) > MAX_RECORD_CODEC_BYTES:
            raise _initialization.InitializationError("own-account-seed-record-codec-too-large")
    generated_expected = None
    if version == 6:
        # The policy digest selects one immutable baseline; v1 remains readable
        # while v2 marks every pinned normal guide in its non-beginner branch.
        from datetime import timezone
        policy_hash = seed["initialization_policy_sha256"]
        policies = {fresh_digest(FRESH_POLICY_V1): FRESH_POLICY_V1,
                    fresh_digest(FRESH_POLICY_V2): FRESH_POLICY_V2,
                    fresh_digest(FRESH_POLICY_V3): FRESH_POLICY_V3,
                    fresh_digest(FRESH_POLICY_V4): FRESH_POLICY_V4,
                    fresh_digest(FRESH_POLICY_V5): FRESH_POLICY_V5,
                    fresh_digest(FRESH_POLICY_V6): FRESH_POLICY_V6,
                    fresh_digest(FRESH_POLICY_V7): FRESH_POLICY_V7,
                    fresh_digest(FRESH_POLICY_V8): FRESH_POLICY_V8,
                    fresh_digest(FRESH_POLICY): FRESH_POLICY}
        policy = policies.get(policy_hash)
        preset = (FRESH_PRESET if policy is FRESH_POLICY else
                  FRESH_PRESET_V6 if policy is FRESH_POLICY_V8 else
                  FRESH_PRESET_V5 if policy is FRESH_POLICY_V7 else
                  FRESH_PRESET_V4 if policy is FRESH_POLICY_V6 else
                  FRESH_PRESET_V3 if policy is FRESH_POLICY_V5 else
                  FRESH_PRESET_V2 if policy is FRESH_POLICY_V4 else FRESH_PRESET_V1)
        if policy is None or seed["preset_sha256"] != fresh_digest(preset):
            raise _initialization.InitializationError("new-account-source-invalid")
        by_command = {row["command"]: row["values"] for row in records}
        try:
            instant = datetime.fromtimestamp(by_command[15009]["last_fatigue_recover_time"], tz=timezone.utc)
            guides = by_command[12011]["mod_guide_list"]
            if type(guides) is not list or any(type(item) is not int for item in guides):
                raise ValueError("invalid generated guides")
            if policy is FRESH_POLICY_V1:
                skipped_guides = [501]
            else:
                from v5_server.business.h08_normal_guides_rules import NORMAL_GUIDE_IDS
                skipped_guides = sorted(NORMAL_GUIDE_IDS)
            if guides not in ([], skipped_guides):
                raise ValueError("invalid generated guides")
            generated_expected = _build_fresh_save(
                preset, session_config_sha256, by_command[23009]["nick"],
                guides == skipped_guides, schema_raw, policy=policy, now=instant)
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError, OSError):
            raise _initialization.InitializationError("new-account-seed-baseline-invalid") from None
        if (fresh_encode(records) != fresh_encode(generated_expected["seed"]["records"]) or
                fresh_encode(content) != fresh_encode(generated_expected["content"])):
            raise _initialization.InitializationError("new-account-seed-baseline-invalid")
    commands = [record["command"] for record in records]
    if not _REQUIRED_COMMANDS.issubset(commands):
        raise _initialization.InitializationError("own-account-seed-required-record-missing")
    if commands.count(10503) != 1 or commands.count(10201) != 1 or commands[-1] != 10201:
        raise _initialization.InitializationError("own-account-seed-clock-order-invalid")
    clock_index = commands.index(10503)
    if clock_index > 7 or clock_index >= len(records) - 1:
        raise _initialization.InitializationError("own-account-seed-clock-order-invalid")
    reference_state = _record_id_sets(records)
    heroes, _equips, _servants, unlocked_by_hero, poster_hero, poster_skin, poster_background = reference_state
    allowed = content["allowed_hero_skins"]
    expected_keys = {str(hero_id) for hero_id in heroes}
    if set(allowed) != expected_keys:
        raise _initialization.InitializationError("own-account-content-hero-skins-account-mismatch")
    for hero_id, skin_ids in unlocked_by_hero.items():
        if not skin_ids.issubset(set(allowed[str(hero_id)])):
            raise _initialization.InitializationError("own-account-content-hero-skins-incomplete")
    if (poster_hero != content["starter"]["hero_id"] or
            poster_skin != content["starter"]["skin_id"] or
            poster_background != content["starter"]["scene_id"] or
            poster_skin != 0 and poster_skin not in allowed[str(poster_hero)] or
            poster_background not in content["allowed_scenes"]):
        raise _initialization.InitializationError("own-account-content-starter-poster-mismatch")
    # Every saved skin is also an owned skin; do not permit content to widen
    # the synchronization allowlist beyond the captured unlock state/base skin.
    for hero_id, skin_ids in unlocked_by_hero.items():
        if set(allowed[str(hero_id)]) != skin_ids:
            raise _initialization.InitializationError("own-account-content-hero-skins-mismatch")
    return seed, generated_expected


def _validate_plan(plan: dict, seed: dict) -> tuple[tuple[int, str, str], ...]:
    _exact(
        plan, {"format_version", "tuple", "plan_id", "trigger", "items"},
        "own-account-plan-shape-invalid",
    )
    if type(plan["format_version"]) is not int or plan["format_version"] != seed["format_version"]:
        raise _initialization.InitializationError("own-account-plan-format-invalid")
    _check_tuple(plan["tuple"], "own-account-plan-tuple-invalid")
    if plan["plan_id"] != ("531-new-account-hall-v1" if seed["format_version"] == 6 else PLAN_ID):
        raise _initialization.InitializationError("own-account-plan-id-invalid")
    trigger = _exact(
        plan["trigger"], {"phase", "command", "message"},
        "own-account-plan-trigger-invalid",
    )
    if (trigger["phase"] != "initialization" or type(trigger["command"]) is not int or
            trigger["command"] != 10200 or trigger["message"] != "p10_pb.cs_10200"):
        raise _initialization.InitializationError("own-account-plan-trigger-invalid")
    records = seed["records"]
    items = plan["items"]
    if type(items) is not list or len(items) != len(records):
        raise _initialization.InitializationError("own-account-plan-items-invalid")
    result = []
    for item, record in zip(items, records, strict=True):
        item = _exact(
            item, {"command", "message", "provider"},
            "own-account-plan-item-invalid",
        )
        command, message = record["command"], record["message"]
        provider = "clock" if command in _CLOCK_COMMANDS else "snapshot"
        if (type(item["command"]) is not int or item["command"] != command or
                item["message"] != message or item["provider"] != provider):
            raise _initialization.InitializationError("own-account-plan-item-invalid")
        result.append((command, provider, message))
    return tuple(result)


class OwnAccountPlan(_initialization.InitializationPlan):
    """Validate, bind and serve a complete own-account initialization snapshot."""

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
            raise _initialization.InitializationError("own-account-session-hash-invalid")
        content = _validate_content(_load_artifact(content_raw, "content"))
        codec = _initialization._load_current_codec(schema_raw)
        seed, generated_expected = _validate_seed(
            _load_artifact(seed_raw, "seed"), content, session_config_sha256, codec, schema_raw
        )
        plan = _load_artifact(plan_raw, "plan")
        items = _validate_plan(plan, seed)
        if generated_expected is not None and fresh_encode(plan) != fresh_encode(generated_expected["plan"]):
            raise _initialization.InitializationError("new-account-plan-baseline-invalid")
        if clock is not None and not callable(clock):
            raise _initialization.InitializationError("initialization-clock-invalid")
        self._clock = _initialization._DEFAULT_CLOCK if clock is None else clock
        self._codec = codec
        self._content = content
        self._seed = seed
        self._plan = plan
        self._generated_expected = generated_expected
        if generated_expected is not None:
            seed_sha = hashlib.sha256(seed_raw).hexdigest()
            generated_expected["navigation"]["seed_sha256"] = seed_sha
            generated_expected["progression"]["seed_sha256"] = seed_sha
        self._items = items
        self._initialize_resume_state()
        self._settings_store = None
        self._navigation_catalog = None
        self._progression_catalog = None
        self._daily_sign_enabled = False
        self._continuous_rewards_enabled = False
        self._role_transactions_enabled = False
        self._trust_mood_factory = secrets.choice
        self._settings_binding = {
            "session_config_sha256": session_config_sha256,
            "seed_sha256": hashlib.sha256(seed_raw).hexdigest(),
            "content_config_sha256": hashlib.sha256(content_raw).hexdigest(),
        }
        own_account_values = next(
            record["values"] for record in seed["records"] if record["command"] == 14009
        )
        initial_favorites = own_account_values.get("favorites", [])
        owned_heroes = {
            hero["hero_base_info"]["id"]
            for hero in own_account_values["hero_info_list"]
        }
        if (type(initial_favorites) is not list or
                any(type(hero) is not int or hero not in owned_heroes for hero in initial_favorites) or
                len(set(initial_favorites)) != len(initial_favorites)):
            raise InitializationError("own-account-favorites-invalid")
        self._initial_favorites = set(initial_favorites)
        self._archive_ids = {
            archive["archive_id"] for archive in own_account_values.get("archives", [])
        }
        self._allowed_archive_texts: dict[int, set[int]] = {}
        self._baseline_archive_texts: dict[int, set[int]] = {}
        for archive in own_account_values.get("archives", []):
            archive_id = archive["archive_id"]
            slots = {
                slot for slot in archive.get("text_list", [])
                if type(slot) is int and 1 <= slot <= 5
            }
            if slots:
                self._allowed_archive_texts[archive_id] = slots
        self._encode_provider_bodies(self._now())

    def configure_navigation(self, catalog_raw: bytes, expected_sha256: str) -> None:
        """Validate the independently bound navigation catalog before storage/listeners."""
        from v5_server.business.h07_navigation import NavigationCatalog
        if self._navigation_catalog is not None or self._settings_store is not None:
            raise InitializationError("navigation-catalog-already-configured")
        navigation_value = _load_artifact(catalog_raw, "navigation")
        if (self._generated_expected is not None and
                fresh_encode(navigation_value) != fresh_encode(self._generated_expected["navigation"])):
            raise InitializationError("navigation-catalog-generated-baseline-invalid")
        if self._seed["format_version"] == 6:
            if (navigation_value.get("format_version") != 4 or
                    any(navigation_value.get(k) != self._seed[k] for k in
                        ("initialization_policy_sha256", "preset_sha256"))):
                raise InitializationError("navigation-catalog-generated-binding-invalid")
        elif navigation_value.get("format_version") == 4:
            raise InitializationError("navigation-catalog-generated-binding-invalid")
        self._navigation_catalog = NavigationCatalog(
            catalog_raw, expected_sha256=expected_sha256, codec=self._codec,
            seed_records=self._seed["records"],
            seed_sha256=self._settings_binding["seed_sha256"],
            session_config_sha256=self._settings_binding["session_config_sha256"],
            schema_sha256=SCHEMA_SHA256,
        )

    def configure_progression(self, catalog_raw: bytes, expected_sha256: str) -> None:
        """Bind the bounded progression rules before loading the mutable save."""
        from v5_server.business.h07_progression import ProgressionCatalog
        if self._progression_catalog is not None or self._settings_store is not None:
            raise InitializationError("progression-catalog-already-configured")
        progression_value = _load_artifact(catalog_raw, "progression")
        if (self._generated_expected is not None and
                fresh_encode(progression_value) != fresh_encode(self._generated_expected["progression"])):
            raise InitializationError("progression-catalog-generated-baseline-invalid")
        if progression_value.get("format_version") != (2 if self._seed["format_version"] == 6 else 1):
            raise InitializationError("progression-catalog-generated-binding-invalid")
        if (self._seed["format_version"] == 6 and progression_value.get("source_sha256") !=
                {"local-policy": self._seed["initialization_policy_sha256"],
                 "public-preset": self._seed["preset_sha256"]}):
            raise InitializationError("progression-catalog-generated-binding-invalid")
        self._progression_catalog = ProgressionCatalog(
            catalog_raw, expected_sha256=expected_sha256, codec=self._codec,
            seed_records=self._seed["records"],
            seed_sha256=self._settings_binding["seed_sha256"],
            session_config_sha256=self._settings_binding["session_config_sha256"],
            schema_sha256=SCHEMA_SHA256,
        )

    def configure_settings(self, config_raw: bytes) -> None:
        """Bind immutable store configuration to a separately mutable local save."""
        from v5_server.business.h07_settings_store import SettingsStore, SettingsStoreError
        if self._settings_store is not None:
            raise InitializationError("settings-store-already-configured")
        config = _load_artifact(config_raw, "settings-config")
        if type(config) is not dict or type(config.get("format_version")) is not int:
            raise InitializationError("settings-store-config-invalid")
        version = config["format_version"]
        sqlite_save_id = None
        if version == 8:
            if (config.get('storage_kind') != 'sqlite-events-v1'
                    or type(config.get('save_id')) is not str):
                raise InitializationError('settings-store-config-invalid')
            sqlite_save_id = config['save_id']
            config = {key:value for key,value in config.items() if key not in ('storage_kind','save_id')}
            config['format_version'] = 7
            version = 7
            from v5_server.business.h09_settings_store import SQLiteSettingsStore
            SettingsStore = lambda path, **options: SQLiteSettingsStore(
                path,plan=self,save_id=sqlite_save_id,**options)
        expected_keys = (
            {"format_version", "path", "binding"}
            if version == 1 else
            {"format_version", "path", "binding", "archive_text_policy"}
            if version == 2 else
            {"format_version", "path", "binding", "archive_text_policy", "navigation_catalog_sha256"}
            if version == 3 else
            {"format_version", "path", "binding", "archive_text_policy", "navigation_catalog_sha256", "progression_catalog_sha256"}
            if version == 4 else
            {"format_version", "path", "binding", "archive_text_policy", "navigation_catalog_sha256", "progression_catalog_sha256", "daily_sign_asset_sha256"}
            if version == 5 else
            {"format_version", "path", "binding", "archive_text_policy", "navigation_catalog_sha256", "progression_catalog_sha256", "daily_sign_asset_sha256", "seven_day_activity_asset_sha256", "reward_capture_sha256"}
            if version == 6 else
            {"format_version", "path", "binding", "archive_text_policy", "navigation_catalog_sha256", "progression_catalog_sha256", "daily_sign_asset_sha256", "seven_day_activity_asset_sha256", "reward_capture_sha256", "role_gift_rules_sha256"}
            if version == 7 else set()
        )
        if (not expected_keys or set(config) != expected_keys or
                type(config["path"]) is not str or config["binding"] != self._settings_binding):
            raise InitializationError("settings-store-config-invalid")
        allowed_archive_texts = {
            archive_id: set(slots)
            for archive_id, slots in self._allowed_archive_texts.items()
        }
        # Ordinary heart-link text uses a common favor-level gate for every
        # current archive. Captured overrides and prior reads remain preserved.
        from v5_server.business.h07_archive_texts import eligible_archive_texts
        own_values = next(row["values"] for row in self._seed["records"] if row["command"] == 14009)
        if version == 7:
            from v5_server.business.h07_favor_gifts import ensure_owned_archives
            from v5_server.business.h07_role_transactions import RULES_SHA256
            if config["role_gift_rules_sha256"] != RULES_SHA256:
                raise InitializationError("role-gift-rules-binding-invalid")
            own_values = deepcopy(own_values)
            ensure_owned_archives(own_values)
            self._archive_ids = {archive["archive_id"] for archive in own_values.get("archives", [])}
        try:
            current_texts = eligible_archive_texts(own_values)
        except ValueError:
            raise InitializationError("archive-text-seed-invalid") from None
        for archive_id, slots in current_texts.items():
            allowed_archive_texts.setdefault(archive_id, set()).update(slots)
        if version in (3, 4, 5, 6, 7) and (
                self._navigation_catalog is None or
                not _valid_hash(config["navigation_catalog_sha256"]) or
                config["navigation_catalog_sha256"] != self._navigation_catalog.sha256):
            raise InitializationError("navigation-catalog-settings-binding-invalid")
        if version in (4, 5, 6, 7) and (
                self._progression_catalog is None or
                not _valid_hash(config["progression_catalog_sha256"]) or
                config["progression_catalog_sha256"] != self._progression_catalog.sha256):
            raise InitializationError("progression-catalog-settings-binding-invalid")
        if version in (5, 6, 7):
            from v5_server.business.h07_daily_sign_rewards import (
                SIGN_CFG_ASSET_SHA256, SIGN_CFG_BUNDLE_SHA256, supported_reward_ids,
            )
            if (config["daily_sign_asset_sha256"] != SIGN_CFG_ASSET_SHA256 or
                    SIGN_CFG_BUNDLE_SHA256 != CURRENT_BUNDLE_SHA256):
                raise InitializationError("daily-sign-config-binding-invalid")
            self._validate_daily_sign_seed()
        continuous_reward_ids = None
        if version in (6, 7):
            from v5_server.business.h07_continuous_rewards import (
                CURRENT_BUNDLE_SHA256 as REWARD_BUNDLE_SHA256,
                OFFICIAL_REWARD_CAPTURE_SHA256,
                SEVEN_DAY_ACTIVITY_ASSET_SHA256,
                supported_reward_ids as continuous_supported_reward_ids,
            )
            if (config["seven_day_activity_asset_sha256"] != SEVEN_DAY_ACTIVITY_ASSET_SHA256 or
                    config["reward_capture_sha256"] != OFFICIAL_REWARD_CAPTURE_SHA256 or
                    REWARD_BUNDLE_SHA256 != CURRENT_BUNDLE_SHA256):
                raise InitializationError("continuous-rewards-config-binding-invalid")
            self._validate_continuous_reward_seed()
            continuous_reward_ids = continuous_supported_reward_ids()
        if version in (2, 3, 4, 5, 6, 7):
            generated = self._seed["format_version"] == 6
            policy_keys = ({"format_version", "initialization_policy_sha256", "preset_sha256", "seed_sha256", "archives"}
                           if generated else {"format_version", "capture_sha256", "decoded_sha256", "seed_sha256", "archives"})
            policy = _exact(
                config["archive_text_policy"],
                policy_keys,
                "settings-archive-text-policy-invalid",
            )
            if (type(policy["format_version"]) is not int or policy["format_version"] != (2 if generated else 1) or
                    (generated and (policy["initialization_policy_sha256"] != self._seed["initialization_policy_sha256"] or
                                    policy["preset_sha256"] != self._seed["preset_sha256"])) or
                    (not generated and (not _valid_hash(policy["capture_sha256"]) or
                                        not _valid_hash(policy["decoded_sha256"]))) or
                    policy["seed_sha256"] != self._settings_binding["seed_sha256"] or
                    type(policy["archives"]) is not dict or len(policy["archives"]) > 4096):
                raise InitializationError("settings-archive-text-policy-invalid")
            for archive_key, slots in policy["archives"].items():
                if (type(archive_key) is not str or not archive_key.isascii() or
                        not archive_key.isdecimal() or archive_key.startswith("0") or
                        len(archive_key) > 10 or not _positive_uint(int(archive_key)) or
                        int(archive_key) not in self._archive_ids or type(slots) is not list or
                        not slots or len(slots) > 5 or
                        any(type(slot) is not int or not 1 <= slot <= 5 for slot in slots) or
                        slots != sorted(set(slots))):
                    raise InitializationError("settings-archive-text-policy-invalid")
                allowed_archive_texts.setdefault(int(archive_key), set()).update(slots)
        role_targets, role_items = None, None
        if version == 7:
            from v5_server.business import h07_favor_gifts as favor_rules
            from v5_server.business import h07_trust_gifts as trust_rules
            from v5_server.business.h07_role_transactions import allowed_role_targets
            from v5_server.business.h07_role_transactions import RULES_SHA256 as role_rules_sha256
            if config["role_gift_rules_sha256"] != role_rules_sha256:
                raise InitializationError("role-gift-rules-binding-invalid")
            if self._progression_catalog is not None:
                self._progression_catalog.enable_role_story_rules(own_values)
            role_targets = allowed_role_targets(own_values)
            from v5_server.business.h07_gear_rpc import allowed_targets as gear_targets
            from v5_server.business.h07_gear_rpc import _seed_values
            role_targets.update(gear_targets(_seed_values(self)))
            from v5_server.business.h07_passport import allowed_passport_targets
            role_targets.update(allowed_passport_targets(
                {row["command"]: row["values"] for row in self._seed["records"]}))
            from v5_server.business.h07_client_guides import allowed_guide_targets
            role_targets.update(allowed_guide_targets(
                {row["command"]: row["values"] for row in self._seed["records"]}))
            from v5_server.business.h07_mail_attachments import allowed_mail_targets, allowed_mail_delete_targets
            if self._navigation_catalog is not None:
                role_targets["mail_attachment_claim"] = allowed_mail_targets(self._navigation_catalog)
                role_targets["mail_delete"] = allowed_mail_delete_targets(self._navigation_catalog)
            from v5_server.business import h07_task_rewards as task_rules
            task_values = next((row["values"] for row in self._seed["records"] if row["command"] == 28001), {})
            try:
                role_targets["task_reward"] = set(task_rules.initial_task_state(
                    task_values.get("assignment_list", []))) & set(task_rules.TASK_RULES)
                role_targets["task_activity_reward"] = set(task_rules.ACTIVITY_BOX_TARGETS)
            except ValueError:
                raise InitializationError("task-state-invalid") from None
            role_items = set(trust_rules.supported_item_ids()) | set(favor_rules.supported_item_ids())
            from v5_server.business import h07_local_resources as resource_rules
            role_items.update(resource_rules.POTION_RULES)
            from v5_server.business import h07_station_shop as shop_rules
            role_items.update(rule["reward_id"] for rule in shop_rules.SHOP_RULES.values())
            role_items.update(rule["reward_id"] for rule in shop_rules.GENERAL_SHOP_RULES.values())
            from v5_server.business.h07_character_growth import allowed_growth_item_ids
            role_items.update(allowed_growth_item_ids())
            self._baseline_archive_texts = {
                archive_id: set(slots) for archive_id, slots in allowed_archive_texts.items()
            }
            for archive_id in role_targets["favor_gift"]:
                allowed_archive_texts.setdefault(archive_id, set()).update(range(1, 6))
        else:
            self._baseline_archive_texts = {
                archive_id: set(slots) for archive_id, slots in allowed_archive_texts.items()
            }
        try:
            self._settings_store = SettingsStore(
                config["path"], binding=self._settings_binding,
                allowed_skins={int(k): set(v) for k, v in self._content["allowed_hero_skins"].items()},
                allowed_scenes=set(self._content["allowed_scenes"]),
                allowed_bgm=set(self._content["allowed_bgm"]),
                allowed_archive_texts=allowed_archive_texts,
                allowed_mail_ids=(self._navigation_catalog.allowed_mail_ids
                                  if self._navigation_catalog is not None else set()),
                initial_mail_reads=(self._navigation_catalog.initial_mail_reads
                                    if self._navigation_catalog is not None else set()),
                initial_favorites=self._initial_favorites,
                allowed_stories=(self._progression_catalog.allowed_stories
                                 if self._progression_catalog is not None else set()),
                allowed_trust_heroes=(self._progression_catalog.allowed_trust_heroes
                                      if self._progression_catalog is not None else set()),
                allowed_trust_moods=(self._progression_catalog.allowed_trust_moods
                                     if self._progression_catalog is not None else set()),
                allowed_relation_groups=(self._progression_catalog.allowed_relation_groups
                                          if self._progression_catalog is not None else {}),
                enable_daily_sign=version in (5, 6, 7),
                allowed_daily_sign_reward_ids=(supported_reward_ids() if version in (5, 6, 7) else None),
                enable_continuous_rewards=version in (6, 7),
                allowed_seven_day_reward_ids=continuous_reward_ids,
                allowed_month_card_reward_ids=({1} if version in (6, 7) else None),
                enable_role_transactions=version == 7,
                allowed_role_targets=role_targets,
                allowed_role_item_ids=role_items,
            )
            self._daily_sign_enabled = version in (5, 6, 7)
            self._continuous_rewards_enabled = version in (6, 7)
            self._role_transactions_enabled = version == 7
            self._allowed_archive_texts = allowed_archive_texts
            if sqlite_save_id is not None:
                self._settings_store.attach_runtime()
            if version == 7:
                try:
                    self._validate_persisted_archive_text_reads()
                except InitializationError:
                    raise
                except Exception:
                    raise InitializationError("settings-store-state-invalid") from None
            self._encode_provider_bodies(self._now())
        except SettingsStoreError as error:
            self.close()
            raise InitializationError(error.code) from None
        except Exception:
            self.close()
            raise

    def close(self) -> None:
        images = getattr(self, "_sdk_images", None)
        if images is not None:
            images.close()
            self._sdk_images = None
        if self._settings_store is not None:
            self._settings_store.close()
            self._settings_store = None
        self._daily_sign_enabled = False
        self._continuous_rewards_enabled = False
        self._role_transactions_enabled = False
        self._sqlite_runtime = None

    def _validate_daily_sign_seed(self) -> None:
        values = next(
            record["values"] for record in self._seed["records"]
            if record["command"] == 11013
        )
        try:
            seed_day = date(values["year"], values["month"], values["day"])
        except (KeyError, TypeError, ValueError):
            raise InitializationError("daily-sign-seed-invalid") from None
        days = values["sign_list"]
        if (type(days) is not list or len(days) > seed_day.day or
                any(type(day) is not int or not 1 <= day <= seed_day.day for day in days) or
                len(set(days)) != len(days)):
            raise InitializationError("daily-sign-seed-invalid")
        self._daily_sign_seed_day = seed_day
        self._daily_sign_seed_days = frozenset(days)

    def _validate_continuous_reward_seed(self) -> None:
        from v5_server.business.h07_continuous_rewards import SEVEN_DAY_ACTIVITY_ID

        seven = next(record["values"] for record in self._seed["records"]
                     if record["command"] == 11015)
        month_card = next(record["values"] for record in self._seed["records"]
                          if record["command"] == 34023)
        if (seven.get("activity_id") != SEVEN_DAY_ACTIVITY_ID or
                type(seven.get("sign_count")) is not int or
                not 0 <= seven["sign_count"] <= _UINT32_MAX or
                type(seven.get("last_sign_time")) is not int or
                not 0 <= seven["last_sign_time"] <= _UINT32_MAX or
                (seven["sign_count"] > 0 and seven["last_sign_time"] == 0) or
                type(month_card.get("monthly_card_num")) is not int or
                not 0 <= month_card["monthly_card_num"] <= 100 or
                type(month_card.get("monthly_card_timestamp")) is not int or
                not 0 <= month_card["monthly_card_timestamp"] <= _UINT32_MAX or
                type(month_card.get("is_sign")) is not int or
                month_card["is_sign"] not in (0, 1)):
            raise InitializationError("continuous-rewards-seed-invalid")
        if seven["last_sign_time"] and self._logical_daily_sign_day(
                seven["last_sign_time"]) > self._daily_sign_seed_day:
            raise InitializationError("continuous-rewards-seed-invalid")
        self._seven_sign_seed = deepcopy(seven)
        self._month_card_seed = deepcopy(month_card)

    def _claim_day_start(self, claimed_day: date) -> int:
        return int(datetime(
            claimed_day.year, claimed_day.month, claimed_day.day,
            self._content["clock"]["daily_refresh_hour"],
            tzinfo=self._local_zone(),
        ).timestamp())

    def _continuous_reward_state(
        self, logical_day: date, settings: dict,
    ) -> tuple[int, int, int, list[tuple[int, int]]]:
        """Verify persisted reward rows and derive the two independent sign states."""
        runtime = getattr(self, '_sqlite_runtime', None)
        if runtime is not None:
            return runtime.continuous_state(logical_day, settings)
        from v5_server.business.h07_continuous_rewards import (
            MONTHLY_CARD_REWARD, SEVEN_DAY_ACTIVITY_ID, reward_for_cumulative_sign,
        )

        count = self._seven_sign_seed["sign_count"]
        last_time = self._seven_sign_seed["last_sign_time"]
        last_day = (self._logical_daily_sign_day(last_time) if last_time else None)
        awarded: list[tuple[int, int]] = []
        for claim in settings["seven_day_sign_claims"]:
            claimed_day = date.fromisoformat(claim["day"])
            if (self._claim_before_seed(claimed_day) or claimed_day > logical_day or
                    (last_day is not None and claimed_day <= last_day) or
                    claim["activity_id"] != SEVEN_DAY_ACTIVITY_ID):
                raise InitializationError("seven-day-sign-claim-day-invalid")
            try:
                expected = reward_for_cumulative_sign(SEVEN_DAY_ACTIVITY_ID, count + 1)
            except ValueError:
                raise InitializationError("seven-day-sign-claim-reward-invalid") from None
            if expected != (claim["reward_id"], claim["reward_num"]):
                raise InitializationError("seven-day-sign-claim-reward-invalid")
            count += 1
            last_time = self._claim_day_start(claimed_day)
            last_day = claimed_day
            awarded.append(expected)

        month_signed = (self._month_card_seed["is_sign"]
                        if logical_day == self._daily_sign_seed_day else 0)
        for claim in settings["monthly_card_claims"]:
            claimed_day = date.fromisoformat(claim["day"])
            if (claimed_day <= self._daily_sign_seed_day or claimed_day > logical_day or
                    self._month_card_seed["monthly_card_num"] == 0 or
                    self._month_card_seed["monthly_card_timestamp"] < self._claim_day_start(claimed_day)):
                raise InitializationError("monthly-card-claim-day-invalid")
            if (claim["reward_id"], claim["reward_num"]) != MONTHLY_CARD_REWARD:
                raise InitializationError("monthly-card-claim-reward-invalid")
            awarded.append(MONTHLY_CARD_REWARD)
            if claimed_day == logical_day:
                month_signed = 1
        return count, last_time, month_signed, awarded

    def _logical_daily_sign_day(self, now: int) -> date:
        local = datetime.fromtimestamp(now, self._local_zone())
        return (local - timedelta(hours=self._content["clock"]["daily_refresh_hour"])).date()

    def _claim_before_seed(self, claimed_day: date) -> bool:
        return (claimed_day < self._daily_sign_seed_day if self._seed["format_version"] == 6
                else claimed_day <= self._daily_sign_seed_day)

    def _sign_reward_balance(self, balances, sources, item_id, amount, error):
        """Validate a reward against its inventory namespace before mutation or commit."""
        if self._seed["format_version"] == 6:
            from v5_server.business.h08_item_grants import wallet_provider
            provider = wallet_provider(item_id)
            if (provider not in (15009, 17009) or
                    (item_id in sources and sources[item_id] != provider) or
                    ((item_id in balances) != (item_id in sources))):
                raise InitializationError(error)
            limit = (1 << 31) - 1 if provider == 15009 else _UINT32_MAX
            current = balances.get(item_id, 0)
            if current < 0 or current > limit - amount:
                raise InitializationError(error)
            return provider, current + amount
        if item_id not in sources or item_id not in balances or balances[item_id] > _UINT32_MAX - amount:
            raise InitializationError(error)
        return sources[item_id], balances[item_id] + amount

    def _daily_sign_snapshot(self, now: int, settings: dict, *, include_role_transactions: bool = True) -> tuple[date, list[int], dict[int, int], dict[int, int]]:
        """Derive sign days and absolute inventory from the immutable seed and claims."""
        runtime = getattr(self, '_sqlite_runtime', None)
        if runtime is not None:
            return runtime.daily_snapshot(now, settings, include_role_transactions=include_role_transactions)
        from v5_server.business.h07_daily_sign_rewards import reward_for

        logical_day = self._logical_daily_sign_day(now)
        if logical_day < self._daily_sign_seed_day:
            raise InitializationError("daily-sign-clock-before-seed")
        seed_month = (self._daily_sign_seed_day.year, self._daily_sign_seed_day.month)
        current_month = (logical_day.year, logical_day.month)
        days = set(self._daily_sign_seed_days if current_month == seed_month else ())
        balances: dict[int, int] = {}
        sources: dict[int, int] = {}
        for command, field in ((15009, "currency_list"), (17009, "material_list")):
            value = next(
                record["values"] for record in self._seed["records"]
                if record["command"] == command
            )
            for item in value[field]:
                item_id, count = item["id"], item["num"]
                if item_id in balances:
                    raise InitializationError("daily-sign-seed-inventory-duplicate")
                balances[item_id] = count
                sources[item_id] = command
        if self._role_transactions_enabled:
            dorm = next((record["values"] for record in self._seed["records"]
                         if record["command"] == 58001), {})
            for furniture in dorm.get("furnitures", []):
                item_id, count = furniture["furniture_id"], furniture["num"]
                if item_id in balances:
                    raise InitializationError("role-inventory-namespace-conflict")
                balances[item_id] = count
                sources[item_id] = 58001
            for ingredient in dorm.get("ingredients", []):
                if (type(ingredient) is not dict or type(ingredient.get("id")) is not int
                        or not 1 <= ingredient["id"] <= _UINT32_MAX
                        or type(ingredient.get("num")) is not int
                        or not 0 <= ingredient["num"] <= _UINT32_MAX):
                    raise InitializationError("role-inventory-ingredient-invalid")
                item_id, count = ingredient["id"], ingredient["num"]
                if item_id in balances:
                    raise InitializationError("role-inventory-namespace-conflict")
                balances[item_id] = count
                sources[item_id] = 58001
        monthly_counts: dict[tuple[int, int], int] = {seed_month: len(self._daily_sign_seed_days)}
        for claim in settings["daily_sign_claims"]:
            claimed_day = date.fromisoformat(claim["day"])
            if self._claim_before_seed(claimed_day) or claimed_day > logical_day:
                raise InitializationError("daily-sign-claim-day-invalid")
            month = (claimed_day.year, claimed_day.month)
            ordinal = monthly_counts.get(month, 0) + 1
            try:
                reward = reward_for(claimed_day.month, ordinal)
            except ValueError:
                raise InitializationError("daily-sign-claim-reward-invalid") from None
            if reward != (claim["reward_id"], claim["reward_num"]):
                raise InitializationError("daily-sign-claim-reward-invalid")
            monthly_counts[month] = ordinal
            item_id, amount = reward
            provider, balance = self._sign_reward_balance(balances, sources, item_id, amount, "daily-sign-inventory-unavailable")
            balances[item_id], sources[item_id] = balance, provider
            if month == current_month:
                days.add(claimed_day.day)
        if self._continuous_rewards_enabled:
            _count, _last, _month_signed, awarded = self._continuous_reward_state(
                logical_day, settings,
            )
            for item_id, amount in awarded:
                provider, balance = self._sign_reward_balance(balances, sources, item_id, amount, "continuous-rewards-inventory-unavailable")
                balances[item_id], sources[item_id] = balance, provider
        if include_role_transactions and self._role_transactions_enabled:
            _own, balances, sources, _rewards = self._role_projection(now, settings, balances, sources)
        return logical_day, sorted(days), balances, sources

    def _apply_role_provider_overlays(self, values, settings, now):
        """Apply the persisted provider overlays used by role replay inputs."""
        own = values.get(14009)
        if type(own) is dict:
            favorites = set(getattr(self, "_initial_favorites", ()))
            for hero, enabled in settings.get("favorite_overrides", {}).items():
                if enabled:
                    favorites.add(int(hero))
                else:
                    favorites.discard(int(hero))
            if favorites or "favorites" in own:
                own["favorites"] = sorted(favorites)
            for hero in own.get("hero_info_list", []):
                base = hero.get("hero_base_info", {})
                hero_id = base.get("id")
                if hero_id is None:
                    continue
                for field, key in (("using_skin", "skins"),
                                   ("battle_using_skin", "battle_skins")):
                    selected = settings.get(key, {}).get(str(hero_id))
                    if selected is not None:
                        base[field] = selected
            archives = own.get("archives")
            if type(archives) is list:
                for archive in archives:
                    saved = settings.get("archive_text_reads", {}).get(
                        str(archive.get("archive_id")),
                    )
                    if saved:
                        archive["text_list"] = sorted(
                            set(archive.get("text_list", ())) | set(saved)
                        )

        profile = values.get(32009)
        if type(profile) is dict:
            if settings.get("poster") is not None:
                profile["poster_girl"] = settings["poster"]
            if settings.get("scene") is not None:
                profile["poster_background_id"] = settings["scene"]

        bgm = values.get(12029)
        if type(bgm) is dict and settings.get("bgm") is not None:
            bgm["id"] = settings["bgm"]

        navigation = values.get(30001)
        navigation_catalog = getattr(self, "_navigation_catalog", None)
        if type(navigation) is dict and navigation_catalog is not None:
            catalog = navigation_catalog
            if getattr(self, "_role_transactions_enabled", False):
                catalog = catalog.with_gm(settings)
            navigation.clear()
            navigation.update(catalog.render_summary(settings, now=now))

    def _role_replay_values(self, settings, now=None):
        """Build the stable normalized input shared by initialization and RPC replay."""
        if now is None:
            now = self._now()
        copied_commands = {14009, 12001, 52001, 30001, 32009, 12029}
        values = {
            row["command"]: (deepcopy(row["values"])
                             if row["command"] in copied_commands else row["values"])
            for row in self._seed["records"]
        }
        if getattr(self, "_role_transactions_enabled", False) and 14009 in values:
            from v5_server.business.h07_favor_gifts import ensure_owned_archives
            ensure_owned_archives(values[14009])
        progression_catalog = getattr(self, "_progression_catalog", None)
        if progression_catalog is not None:
            progression_catalog.apply_overlays(values, settings)
        OwnAccountPlan._apply_role_provider_overlays(self, values, settings, now)
        if getattr(self, '_sqlite_runtime', None) is not None:
            values[17027] = self._sqlite_runtime.actual_login_provider()
        from v5_server.business.h08_backhome_details import enrich_replay_values
        return enrich_replay_values(self, values)

    @contextmanager
    def _actual_login_transaction(self, now):
        runtime = getattr(self, '_sqlite_runtime', None)
        if runtime is None:
            yield None
            return
        from v5_server.business.h07_settings_store import SettingsStoreError
        try:
            with self._settings_store.actual_login_transaction(now) as token:
                yield token
        except SettingsStoreError as error:
            raise InitializationError(error.code) from None

    def _commit_actual_login(self, token):
        from v5_server.business.h07_settings_store import SettingsStoreError
        try:
            self._settings_store.commit_actual_login(token)
        except SettingsStoreError as error:
            raise InitializationError(error.code) from None

    def _actual_login_initialization_notification(self):
        runtime = getattr(self, '_sqlite_runtime', None)
        if runtime is None or any(item[0] == 17027 for item in self._items):
            return None
        return 17027, 'p17_pb.sc_17027', runtime.actual_login_provider()

    def _role_projection(self, now, settings, balances, sources, *, values=None,
                         provider_overlays=None, provider_commands=None, private_projectors=None):
        from v5_server.business.h07_role_transactions import project_role_transactions
        from v5_server.business.h07_gear_rpc import ReplayCheckpoint, with_chapter_progress
        if not hasattr(self, "_role_replay_checkpoint"):
            self._role_replay_checkpoint = ReplayCheckpoint()
        runtime = getattr(self, '_sqlite_runtime', None)
        if runtime is not None:
            runtime.activate(settings)
        apply_skin_selection = values is None
        replay_settings = settings
        if apply_skin_selection:
            # Selection is a live UI overlay, not historical economic input.
            # Keep the seed skin fields in the replay context so different
            # seed accounts still have distinct checkpoints.
            replay_settings = {key: value for key, value in settings.items()
                               if key not in ("skins", "battle_skins")}
            values = OwnAccountPlan._role_replay_values(self, replay_settings, now)
        values = with_chapter_progress(values, self._seed["records"])
        try:
            navigation_catalog = getattr(self, "_navigation_catalog", None)
            if getattr(self, "_role_transactions_enabled", False) and navigation_catalog is not None:
                navigation_catalog = navigation_catalog.with_gm(settings)
            result = project_role_transactions(values, replay_settings, now, balances, sources,
                                               navigation_catalog=navigation_catalog,
                                               provider_overlays=provider_overlays,
                                               checkpoint=self._role_replay_checkpoint,
                                               provider_commands=provider_commands,
                                               private_projectors=private_projectors,
                                               transition_observer=(runtime.observe_transition if runtime is not None
                                                   else getattr(self, '_migration_transition_observer', None)))
            if runtime is not None and provider_overlays is not None:
                # Selections remain live settings even when a domain owns the
                # rest of a materialized shared profile provider.
                profile = provider_overlays.get(32009)
                if profile is not None:
                    if settings.get('poster') is not None:
                        profile['poster_girl'] = settings['poster']
                    if settings.get('scene') is not None:
                        profile['poster_background_id'] = settings['scene']
                if 12029 in provider_overlays and settings.get('bgm') is not None:
                    provider_overlays[12029]['id'] = settings['bgm']
            if apply_skin_selection or runtime is not None:
                own = result[0]
                seed_ids = {row.get("hero_base_info", {}).get("id")
                            for row in values[14009].get("hero_info_list", [])}
                for hero in own.get("hero_info_list", []):
                    base = hero.get("hero_base_info", {})
                    hero_id = base.get("id")
                    if hero_id not in seed_ids:
                        continue
                    for field, key in (("using_skin", "skins"),
                                       ("battle_using_skin", "battle_skins")):
                        selected = settings.get(key, {}).get(str(hero_id))
                        if selected is not None:
                            base[field] = selected
            return result
        except ValueError as error:
            raise InitializationError(str(error)) from None

    def _effective_trust(self, hero_id, settings):
        if not self._role_transactions_enabled:
            return self._progression_catalog.effective_trust(hero_id, settings)
        now = self._now()
        _day, _days, balances, sources = self._daily_sign_snapshot(now, settings, include_role_transactions=False)
        own, _balances, _sources, _rewards = self._role_projection(now, settings, balances, sources)
        hero = next((row for row in own["hero_info_list"] if row["hero_base_info"]["id"] == hero_id), None)
        return None if hero is None else deepcopy(hero["trust"])

    def _effective_archive(self, archive_id, settings):
        """Return one archive after progression overlays and favor-gift replay."""
        if type(archive_id) is not int or archive_id not in self._archive_ids:
            return None
        if self._role_transactions_enabled:
            now = self._now()
            _day, _days, balances, sources = self._daily_sign_snapshot(
                now, settings, include_role_transactions=False,
            )
            own, _balances, _sources, _rewards = self._role_projection(
                now, settings, balances, sources,
            )
        else:
            own = next(
                deepcopy(row["values"]) for row in self._seed["records"]
                if row["command"] == 14009
            )
            if self._progression_catalog is not None:
                values = {14009: own}
                self._progression_catalog.apply_overlays(values, settings)
                own = values[14009]
        archive = next(
            (row for row in own.get("archives", []) if row.get("archive_id") == archive_id),
            None,
        )
        return None if archive is None else deepcopy(archive)

    def _effective_archive_index(self, settings):
        """Build the effective archive lookup once for persisted read validation."""
        if self._role_transactions_enabled:
            now = self._now()
            _day, _days, balances, sources = self._daily_sign_snapshot(
                now, settings, include_role_transactions=False,
            )
            own, _balances, _sources, _rewards = self._role_projection(
                now, settings, balances, sources,
            )
        else:
            own = next(
                deepcopy(row["values"]) for row in self._seed["records"]
                if row["command"] == 14009
            )
            if self._progression_catalog is not None:
                values = {14009: own}
                self._progression_catalog.apply_overlays(values, settings)
                own = values[14009]

        archives = {}
        for archive in own.get("archives", []):
            archive_id = archive.get("archive_id")
            if archive_id in self._archive_ids and archive_id not in archives:
                archives[archive_id] = archive
        return archives

    def _validate_persisted_archive_text_reads(self) -> None:
        from v5_server.business.h07_archive_texts import MINIMUM_EXP
        from v5_server.business.h07_settings_store import SettingsStoreError

        if self._settings_store is None:
            return
        try:
            settings = self._settings_store.snapshot()
        except SettingsStoreError as error:
            raise InitializationError(error.code) from None
        saved_reads = settings["archive_text_reads"]
        if not saved_reads:
            return

        archives = self._effective_archive_index(settings)
        for archive_key, saved_slots in saved_reads.items():
            archive_id = int(archive_key)
            archive = archives.get(archive_id)
            if archive is None:
                readable = set(self._baseline_archive_texts.get(archive_id, set()))
            else:
                readable = set(self._baseline_archive_texts.get(archive_id, set()))
                exp = archive.get("exp")
                if type(exp) is not int or not 0 <= exp <= 0xFFFFFFFF:
                    raise InitializationError("archive-text-seed-invalid")
                readable.update(
                    slot for slot, minimum in enumerate(MINIMUM_EXP, 1) if exp >= minimum
                )
            if not set(saved_slots).issubset(readable):
                raise InitializationError("settings-store-state-invalid")

    def _save_setting(self, kind: str, *values: object) -> None:
        # Pure legacy plan tests may omit storage. The live stage requires configure_settings.
        if self._settings_store is None:
            return
        from v5_server.business.h07_settings_store import SettingsStoreError
        try:
            if kind == "skin":
                self._settings_store.commit_skin(*values)
            elif kind == "battle_skin":
                self._settings_store.commit_battle_skin(*values)
            elif kind == "poster":
                self._settings_store.commit_poster(*values)
            elif kind == "archive_texts":
                self._settings_store.commit_archive_texts(*values)
            elif kind == "favorite":
                self._settings_store.commit_favorite(*values)
            elif kind == "mail_read":
                self._settings_store.commit_mail_read(*values)
            elif kind == "mail_collection":
                self._settings_store.commit_mail_collection(*values)
            elif kind == "story_completions":
                self._settings_store.commit_story_completions(*values)
            elif kind == "trust_unlock":
                self._settings_store.commit_trust_unlock(*values)
            elif kind == "relation_unlock":
                self._settings_store.commit_relation_unlock(*values)
            elif kind == "role_transaction":
                transaction, revision = values
                self._settings_store.commit_role_transaction(transaction, expected_revision=revision)
            elif kind == "role_transactions":
                transactions, revision = values
                self._settings_store.commit_role_transactions(transactions, expected_revision=revision)
            elif kind == "scene":
                self._settings_store.commit_scene(*values)
            elif kind == "bgm":
                self._settings_store.commit_bgm(*values)
            else:
                raise InitializationError("settings-kind-invalid")
        except SettingsStoreError as error:
            raise InitializationError(error.code) from None

    def _provider_values(self, now: int) -> tuple[dict, ...]:
        values = [deepcopy(record["values"]) for record in self._seed["records"]]
        if self._role_transactions_enabled:
            from v5_server.business.h07_favor_gifts import ensure_owned_archives
            for item, value in zip(self._items, values, strict=True):
                if item[0] == 14009:
                    ensure_owned_archives(value)
        if self._settings_store is not None:
            from v5_server.business.h07_settings_store import SettingsStoreError
            try:
                settings = self._settings_store.snapshot()
            except SettingsStoreError as error:
                raise InitializationError(error.code) from None
            if self._role_transactions_enabled:
                from v5_server.business.h07_favor_gifts import ensure_owned_archives
                for item, value in zip(self._items, values, strict=True):
                    if item[0] == 14009:
                        ensure_owned_archives(value)
            by_command = {item[0]: value for item, value in zip(self._items, values, strict=True)}
            OwnAccountPlan._apply_role_provider_overlays(self, by_command, settings, now)
            if self._progression_catalog is not None:
                self._progression_catalog.apply_overlays(
                    by_command, settings
                )
            if self._daily_sign_enabled:
                logical_day, signed_days, balances, sources = self._daily_sign_snapshot(now, settings, include_role_transactions=False)
                if self._role_transactions_enabled:
                    by_command = {item[0]: value for item, value in zip(self._items, values, strict=True)}
                    gear_providers = {}
                    own, balances, sources, _rewards = self._role_projection(
                        now, settings, balances, sources,
                        provider_overlays=gear_providers,
                    )
                    by_command[14009].clear()
                    by_command[14009].update(own)
                    for command, projected in gear_providers.items():
                        if command == 20009:
                            # Merge this one-shop patch after the existing
                            # station/shop-10 renderer below.
                            continue
                        if command == 16015:
                            # Draw state is repeated as complete snapshots in
                            # initialization. Every copy must expose the same
                            # accepted selection, including after cold replay.
                            for item, chunk in zip(self._items, values, strict=True):
                                if item[0] == command:
                                    chunk.clear()
                                    chunk.update(deepcopy(projected))
                            continue
                        if command not in by_command:
                            if command == 45101:
                                # A derived45101 notification supplements the
                                # frozen196 seed entries after local selection;
                                # do not invent an imported seed record here.
                                continue
                            if command == 58003:
                                # Rich layouts live in the reviewed catalog
                                # plus typed intents. Serve them on 58002;
                                # keep the frozen login push sequence intact.
                                continue
                            raise InitializationError("gear-provider-missing")
                        if command in (24009, 25009):
                            # Preserve the original chapter wire chunks.
                            field = "user_chapter_list" if command == 24009 else "daily_battle_list"
                            chapters = projected[field]
                            by_id = {row["id"]: row for row in chapters}
                            if len(by_id) != len(chapters):
                                raise InitializationError("chapter-progress-duplicate")
                            chapter_chunks = []
                            initial_ids = set()
                            for item, chunk in zip(self._items, values, strict=True):
                                if item[0] == command:
                                    chapter_chunks.append(chunk)
                                    initial_ids.update(row["id"] for row in chunk.get(field, []))
                                    chunk[field] = [deepcopy(by_id[row["id"]])
                                        for row in chunk.get(field, [])]
                            # A first clear can create progress absent from the
                            # imported snapshot. Retain every original chunk,
                            # and append new rows once to the final summary.
                            created = [row for row in chapters if row["id"] not in initial_ids]
                            if created:
                                if not chapter_chunks:
                                    raise InitializationError("chapter-progress-chunk-missing")
                                chapter_chunks[-1][field].extend(deepcopy(created))
                            continue
                        by_command[command].clear()
                        by_command[command].update(projected)
                    if 53001 in by_command:
                        from v5_server.business.h08_achievement import advance_provider
                        try:
                            achievement = advance_provider(by_command, own, now)
                        except ValueError:
                            raise InitializationError("achievement-provider-invalid") from None
                        by_command[53001].clear()
                        by_command[53001].update(achievement)
                    from v5_server.business.h07_role_collections import render_picture_overlay
                    try:
                        render_picture_overlay(by_command, settings)
                    except ValueError:
                        raise InitializationError("role-picture-state-invalid") from None
                    from v5_server.business.h07_task_rewards import render_task_overlay
                    try:
                        from v5_server.business.h07_client_guides import render_guide_overlay
                        render_guide_overlay(by_command, settings, now)
                        from v5_server.business.h07_passport import render_passport_overlay
                        # Both task renderers replay the immutable assignment rows.
                        # Passport must read them before the task overlay replaces them.
                        render_passport_overlay(by_command, settings, now)
                        from v5_server.business.h07_gear_rpc import ReplayCheckpoint, _seed_values
                        if not hasattr(self, "_task_replay_checkpoint"):
                            self._task_replay_checkpoint = ReplayCheckpoint()
                        task_values = _seed_values(self)
                        render_task_overlay(
                            by_command, settings, now,
                            projection_values=task_values,
                            checkpoint=self._task_replay_checkpoint,
                        )
                        from v5_server.business.h07_local_resources import render_resource_overlay
                        # Resource replay uses only these metadata providers.
                        # Its detached return map need not clone every unrelated
                        # hero, equipment and chapter provider in the account.
                        resource_input = {command: by_command[command]
                            for command in (10503, 12045, 15007, 12089, 67001, 15009, 17009)
                            if command in by_command}
                        resource_values = render_resource_overlay(resource_input, settings, now)
                        for command in (12045, 15007, 12089, 67001):
                            if command in by_command and command in resource_values:
                                by_command[command].clear()
                                by_command[command].update(resource_values[command])
                        from v5_server.business.h07_station_shop import render_shop_overlay
                        render_shop_overlay(by_command, settings, now)
                        if 20009 in gear_providers:
                            from v5_server.business.h07_gear_rpc import merge_shop_provider
                            from v5_server.business.h08_configured_shop_rules import SHOP_IDS
                            runtime = getattr(self, '_sqlite_runtime', None)
                            if runtime is not None:
                                candidates = {row['shop_id'] for row in gear_providers[20009].get('shop_item_list',[])}
                                read_shop_ids = runtime.shop_read_ids(settings,candidates)
                            else:
                                read_shop_ids = {row["target_id"] for row in settings["role_transactions"]
                                                 if row["kind"] == "shop_read_mark"}
                            merged_shop = merge_shop_provider(
                                by_command.get(20009), gear_providers[20009],
                                {2, *SHOP_IDS, *read_shop_ids},
                            )
                            by_command[20009].clear()
                            by_command[20009].update(merged_shop)
                    except ValueError:
                        raise InitializationError("task-state-invalid") from None
                continuous = (self._continuous_reward_state(logical_day, settings)
                              if self._continuous_rewards_enabled else None)
                for (command, _provider, _message), value in zip(self._items, values, strict=True):
                    if command == 11013:
                        value.update({
                            "year": logical_day.year,
                            "month": logical_day.month,
                            "day": logical_day.day,
                            "sign_list": signed_days,
                        })
                    elif command == 11015 and continuous is not None:
                        value["sign_count"], value["last_sign_time"] = continuous[:2]
                    elif command == 34023 and continuous is not None:
                        value["is_sign"] = continuous[2]
                    elif command == 43001 and self._role_transactions_enabled:
                        from v5_server.business.h07_battle_target import current_provider
                        value.update(current_provider(value, now))
                    elif command == 15009:
                        for item in value["currency_list"]:
                            item["num"] = balances[item["id"]]
                        existing = {item["id"] for item in value["currency_list"]}
                        value["currency_list"].extend(
                            {"id": item_id, "num": balances[item_id]} for item_id in sorted(balances)
                            if sources[item_id] == 15009 and item_id not in existing
                        )
                    elif command == 17009:
                        for item in value["material_list"]:
                            item["num"] = balances[item["id"]]
                        existing = {item["id"] for item in value["material_list"]}
                        value["material_list"].extend(
                            {"id": item_id, "num": balances[item_id]} for item_id in sorted(balances)
                            if sources[item_id] == 17009 and item_id not in existing
                        )
                    elif command == 58001 and self._role_transactions_enabled:
                        from v5_server.business.h07_gear_rpc import preview_values_with_balances
                        try:
                            current = preview_values_with_balances({58001:value}, balances, sources)[58001]
                        except ValueError:
                            raise InitializationError("role-inventory-namespace-conflict") from None
                        if current is not value:
                            value.clear()
                            value.update(current)
        runtime = getattr(self, '_sqlite_runtime', None)
        if runtime is not None:
            for position, (item, value) in enumerate(zip(self._items, values, strict=True)):
                if item[0] == 17027:
                    values[position] = runtime.actual_login_provider(value)
        for position, ((command, provider, _message), value) in enumerate(
                zip(self._items, values, strict=True)):
            if provider != "clock":
                continue
            if command == 10503:
                value = {
                    "timestamp": now,
                    "verify_timestamp": SERVER_TIME_VERIFY_ANCHOR,
                    "next_refresh_time": self._daily_boundary(now),
                    "next_weekly_refresh_time": self._weekly_boundary(now),
                    "next_monthly_refresh_time": self._monthly_boundary(now),
                }
            elif command == 10201:
                value = {
                    "timestamp": now,
                    "monday_0oclock_timestamp": self._monday_midnight(now),
                    "verify_timestamp": SERVER_TIME_VERIFY_ANCHOR,
                }
            else:
                raise _initialization.InitializationError("own-account-clock-provider-invalid")
            values[position] = value
        return tuple(values)

    def _initialization_record_enabled(self, command: int, now: int) -> bool:
        """Keep closed mode-4 data out of the client's unsafe initialization callback.

        The complete captured seed remains available for replay. This only
        selects wire notifications, without opening activities or changing
        their dates, progress, rewards, or persistent state.
        """
        if command != 89801:
            return True
        if type(now) is not int or not 1 <= now <= _UINT32_MAX:
            raise InitializationError("initialization-clock-invalid")
        provider = next((row["values"] for row in self._seed["records"]
                         if row["command"] == 11001), {})
        rows = provider.get("activity_list", [])
        if type(rows) is not list:
            raise InitializationError("initialization-activity-provider-invalid")
        for row in rows:
            if (type(row) is not dict or row.get("template") != 433
                    or row.get("activity_id") not in _MODE4_ACTIVITY_IDS):
                continue
            stop, state = row.get("stop_time"), row.get("state")
            if (type(stop) is not int or not 0 <= stop <= _UINT32_MAX
                    or type(state) is not int or not 0 <= state <= _UINT32_MAX):
                raise InitializationError("initialization-activity-provider-invalid")
            # Exact ActivityDataTemplate.IsActivitying: stop=0 is open;
            # otherwise state=1 and now<=stop. It does not check start_time.
            if stop == 0 or (state == 1 and now <= stop):
                return True
        return False

    def new_connection(self, broker: SessionBroker, kind: _initialization.ConnectionKind):
        if not isinstance(broker, SessionBroker):
            raise _initialization.InitializationError("session-broker-required")
        if kind not in ("gateway", "game"):
            raise _initialization.InitializationError("invalid-connection-kind")
        base = broker.new_connection(kind, "authentication")
        return OwnAccountConnection(self, base, kind)


class _RecoverableBusinessRejection(_initialization.InitializationError):
    """A validated business refusal which has not changed connection state."""


_RECOVERABLE_BUSINESS_CODES = frozenset({
    "unsupported-client-command", "daily-sign-activity-not-supported",
    "daily-sign-reward-unavailable", "monthly-card-entitlement-unavailable",
    "archive-text-read-not-supported", "voice-check-role-not-owned",
    "battle-skin-not-supported", "poster-girl-not-owned", "skin-selection-not-supported",
    "home-scene-not-supported", "home-bgm-not-supported", "home-bgm-before-home-scene",
    "poster-selection-not-supported", "chat-presence-not-supported", "hero-info-not-owned",
    "poster-touch-limit-exceeded", "resource-type-unsupported",
    "progression-story-not-supported", "progression-archive-read-not-supported",
    "progression-trust-not-supported", "progression-trust-mood-unavailable",
    "progression-relation-not-supported", "progression-relation-tier-locked",
    "role-picture-type-not-supported", "role-picture-not-unlocked",
    "role-wallpaper-not-supported", "role-hero-story-not-supported",
    "role-super-story-not-supported", "passport-status-unavailable",
})

# BackHomeAction.GetAllVisitDataResponse checks result before using visit/gift
# fields. These typed values complete an error packet, not a successful house
# or visitor snapshot. Keep the exception explicit rather than defaulting all
# unknown required fields across the protocol.
_BUSINESS_ERROR_REQUIRED_DEFAULTS = {
    58058: {"is_have_gift": False},
    # Cricket callbacks test result before reading these schema-required fields.
    58160: {"prepare_info": {}, "attacker_skin_id": 0, "defender_skin_id": 0},
    58164: {"battle_result": 0},
    58166: {"fatigue": 0, "attribute_value": 0},
    58184: {"prepare_info": {}, "attacker_skin_id": 0, "defender_skin_id": 0,
            "stage_id": 0, "battle_result": 0,
            "attacker_data": {"sum_score": 0, "peculiarity_score": 0,
                              "skill_add_score": 0, "skill_decrease_score": 0},
            "defender_data": {"sum_score": 0, "peculiarity_score": 0,
                              "skill_add_score": 0, "skill_decrease_score": 0}},
    58186: {"prepare_info": {}, "attacker_skin_id": 0, "defender_skin_id": 0},
}


class OwnAccountConnection(_initialization.InitializationConnection):
    """Own-account selections and local chat room layered over H06 auth."""

    def _business_error_spec(self, command):
        """Use frozen complete errors, including explicitly verified extra fields."""
        if type(command) is not int or command < 11000:
            return None
        namespace = f"p{command // 1000}_pb"
        request_message = f"{namespace}.cs_{command}"
        reply_message = f"{namespace}.sc_{command + 1}"
        messages = getattr(self._plan._codec, "messages", {})
        request_fields = messages.get(request_message)
        reply_fields = messages.get(reply_message)
        if request_fields is None or reply_fields is None:
            return None
        result = next((field for field in reply_fields if field.name == "result"), None)
        if result is None or result.label == "repeated" or result.type not in ("int32", "uint32"):
            return None
        extras = {field.name: field for field in reply_fields
                  if field.label == "required" and field.name != "result"}
        defaults = _BUSINESS_ERROR_REQUIRED_DEFAULTS.get(command, {})
        if set(extras) != set(defaults):
            return None
        expected_types = {"bool": bool, "uint32": int, "uint64": int, "message": dict}
        if any(field.type not in expected_types
               or type(defaults[name]) is not expected_types[field.type]
               for name, field in extras.items()):
            return None
        if extras:
            try:
                self._plan._codec.encode(reply_message, {"result": 2, **defaults})
            except (AttributeError, CodecError, TypeError, ValueError):
                return None
        return request_message, reply_message

    @staticmethod
    def _business_error_values(command):
        return {"result": 2, **_BUSINESS_ERROR_REQUIRED_DEFAULTS.get(command, {})}

    def _reject(self, command, code):
        frame = getattr(self, "_recoverable_business_frame", None)
        if (frame is not None and command == frame.command
                and code in _RECOVERABLE_BUSINESS_CODES
                and self._business_error_spec(command) is not None):
            raise _RecoverableBusinessRejection(code)
        return super()._reject(command, code)

    def _dispatch_frame(self, frame, command):
        if (self.kind != "game" or self._state != "initialized"
                or not getattr(self._plan, "_role_transactions_enabled", False)
                or not isinstance(frame, ClientFrame) or frame.index == 0
                or self._business_error_spec(command) is None):
            return super()._dispatch_frame(frame, command)
        # Authentication, lease, framing, monotonic request indexes and ACKs
        # remain fatal. Only ordinary business semantics enter the soft path.
        self._ensure_current_game_lease(command)
        self._validate_postauth_header(frame, heartbeat=False)
        if not 1 <= frame.index <= MAX_SERVER_INDEX or frame.index <= self._last_request_index:
            self._reject(command, "invalid-owned-rpc-request-index")
        self._recoverable_business_frame = frame
        try:
            try:
                return super()._dispatch_frame(frame, command)
            except _RecoverableBusinessRejection as error:
                spec = self._business_error_spec(command)
                if spec is None:
                    raise
                request_message, reply_message = spec
                # A missing implementation still requires a valid request for
                # its frozen schema. Never reinterpret corrupt protobuf as a
                # business refusal or fabricate fields in a successful reply.
                try:
                    self._plan._codec.decode(request_message, frame.body)
                except CodecError:
                    self._recoverable_business_frame = None
                    self._reject(command, "business-request-payload-invalid")
                return self._encode_owned_rpc_reply(
                    frame, command + 1, reply_message,
                    "business_contract_pending" if error.code == "unsupported-client-command"
                    else "business_operation_rejected",
                    response_values=self._business_error_values(command),
                )
        finally:
            self._recoverable_business_frame = None

    def _handle_poster_touch(self, frame: ClientFrame):
        if getattr(self._plan, "_role_transactions_enabled", False):
            from v5_server.business.h07_gear_rpc import handle_gear_rpc
            response = handle_gear_rpc(self, frame)
            if response is not None:
                return response
        return super()._handle_poster_touch(frame)

    def _handle_extension_rpc(self, frame: ClientFrame):
        if self._plan._role_transactions_enabled and frame.command == 32038:
            from v5_server.business.h08_profile import handle_layout_rpc
            return handle_layout_rpc(self, frame)
        if self._plan._role_transactions_enabled and frame.command in (19034, 19036):
            from v5_server.business.h08_gm import handle_chat_rpc
            return handle_chat_rpc(self, frame)
        if self._plan._role_transactions_enabled and frame.command in (54030, 54032, 54300, 54034, 54038):
            from v5_server.business.h08_seizure_battle import handle_battle_rpc
            return handle_battle_rpc(self, frame)
        if self._plan._role_transactions_enabled:
            from v5_server.business.h08_backhome_details import handle_backhome_query_rpc
            response = handle_backhome_query_rpc(self, frame)
            if response is not None:
                return response
            from v5_server.business.h08_configured_shop import handle_configured_shop_rpc
            response = handle_configured_shop_rpc(self, frame)
            if response is not None:
                return response
            from v5_server.business.h08_daily_shop import handle_daily_shop_rpc
            response = handle_daily_shop_rpc(self, frame)
            if response is not None:
                return response
            from v5_server.business.h08_achievement import handle_achievement_rpc
            response = handle_achievement_rpc(self, frame)
            if response is not None:
                return response
            from v5_server.business.h08_weekly_modes import handle_weekly_mode_rpc
            response = handle_weekly_mode_rpc(self, frame)
            if response is not None:
                return response
            from v5_server.business.h08_draw_queries import handle_draw_query_rpc
            response = handle_draw_query_rpc(self, frame)
            if response is not None:
                return response
            from v5_server.business.h08_captured_queries import handle_captured_queries_rpc
            response = handle_captured_queries_rpc(self, frame)
            if response is not None:
                return response
            from v5_server.business.h07_mimir_plans import handle_apply_rpc
            response = handle_apply_rpc(self, frame)
            if response is not None:
                return response
            from v5_server.business.h07_hero_fragment_exchange import handle_rpc as handle_fragment_exchange
            response = handle_fragment_exchange(self, frame)
            if response is not None:
                return response
            from v5_server.business.h07_gear_rpc import handle_gear_rpc, handle_pending_rpc
            response = handle_gear_rpc(self, frame)
            if response is not None:
                return response
            response = handle_pending_rpc(self, frame)
            if response is not None:
                return response
        if not isinstance(frame, ClientFrame):
            return None
        if self._plan._role_transactions_enabled:
            from v5_server.business.h07_client_guides import handle_guide_rpc
            response = handle_guide_rpc(self, frame)
            if response is not None:
                return response
            from v5_server.business.h07_character_growth import handle_growth_rpc
            response = handle_growth_rpc(self, frame)
            if response is not None:
                return response
            from v5_server.business.h07_passport import handle_passport_rpc
            response = handle_passport_rpc(self, frame)
            if response is not None:
                return response
            from v5_server.business.h07_mail_attachments import handle_mail_rpc
            response = handle_mail_rpc(self, frame)
            if response is not None:
                return response
            from v5_server.business.h07_station_shop import handle_shop_rpc
            response = handle_shop_rpc(self, frame)
            if response is not None:
                return response
            from v5_server.business.h07_local_resources import handle_resource_rpc
            response = handle_resource_rpc(self, frame)
            if response is not None:
                return response
            from v5_server.business.h07_task_rewards import handle_task_rpc
            response = handle_task_rpc(self, frame)
            if response is not None:
                return response
            from v5_server.business.h07_role_transactions import handle_archive_rpc
            response = handle_archive_rpc(self, frame)
            if response is not None:
                return response
            from v5_server.business.h07_role_collections import handle_collection_rpc
            response = handle_collection_rpc(self, frame)
            if response is not None:
                return response
            from v5_server.business.h07_role_transactions import handle_role_rpc
            response = handle_role_rpc(self, frame)
            if response is not None:
                return response
        if self._plan._progression_catalog is not None:
            from v5_server.business.h07_progression import handle_progression_rpc
            response = handle_progression_rpc(self, frame)
            if response is not None:
                return response
        if self._plan._navigation_catalog is not None:
            from v5_server.business.h07_navigation import handle_navigation_rpc
            response = handle_navigation_rpc(self, frame)
            if response is not None:
                return response
        handlers = {
            11010: self._handle_daily_sign,
            34024: self._handle_monthly_card_sign,
            14102: self._handle_archive_texts_read,
            32044: self._handle_voice_check,
            14046: self._handle_battle_skin_selection,
            32016: self._handle_poster_girl_selection,
        }
        handler = handlers.get(frame.command)
        return None if handler is None else handler(frame)

    def _decode_owned_rpc(self, frame: ClientFrame, message: str, code: str, fields: set[str],
                          *, repeated_fields: set[str] | None = None,
                          optional_fields: set[str] | None = None):
        self._validate_postauth_header(frame, heartbeat=False)
        if not 1 <= frame.index <= MAX_SERVER_INDEX or frame.index <= self._last_request_index:
            self._reject(frame.command, "invalid-owned-rpc-request-index")
        try:
            request = self._plan._codec.decode(message, frame.body)
        except CodecError:
            self._reject(frame.command, code)
        repeated = set() if repeated_fields is None else repeated_fields
        optional = repeated | (set() if optional_fields is None else optional_fields)
        if not optional.issubset(fields) or set(request) - fields or fields - set(request) - optional:
            self._reject(frame.command, code)
        # Protobuf omits empty repeated fields on the wire. Normalize only the
        # specifically declared list fields; required scalars stay strict.
        for field in repeated:
            request.setdefault(field, [])
        return request

    def _encode_owned_rpc_reply(
        self,
        frame: ClientFrame,
        response_command: int,
        response_message: str,
        event_code: str,
        *,
        setting: tuple[str, tuple] | None = None,
        response_values: dict | None = None,
        notifications: list[tuple[int, str, dict]] | None = None,
    ) -> tuple:
        server_index = self._next_server_index
        pushes = [] if notifications is None else notifications
        if type(pushes) is not list or len(pushes) > 8:
            self._reject(frame.command, "owned-rpc-notifications-invalid")
        if server_index + len(pushes) > MAX_SERVER_INDEX:
            self._reject(frame.command, "server-index-exhausted")
        try:
            prepared = []
            for position, (command, message, values) in enumerate(pushes):
                push_body = self._plan._codec.encode(message, values)
                prepared.append(self._server_frame(command, push_body, server_index + position, index=0))
            body = self._plan._codec.encode(
                response_message, {"result": 0} if response_values is None else response_values
            )
        except CodecError:
            self._reject(frame.command, "owned-rpc-response-invalid")
        response_index = server_index + len(pushes)
        response = self._server_frame(response_command, body, response_index, index=frame.index)
        if setting is not None:
            kind, values = setting
            self._plan._save_setting(kind, *values)
        self._last_request_index = frame.index
        self._last_ack = frame.server_index
        self._highest_server_index = response_index
        self._next_server_index = response_index + 1
        self._events.append(SessionEvent("initialization", frame.command, event_code))
        return (*prepared, response)

    def _handle_daily_sign(self, frame: ClientFrame) -> tuple:
        request = self._decode_owned_rpc(
            frame, "p11_pb.cs_11010", "daily-sign-payload-invalid", {"activity_id"}
        )
        if not self._plan._daily_sign_enabled:
            self._reject(frame.command, "daily-sign-activity-not-supported")
        if request["activity_id"] != 3:
            if (self._plan._continuous_rewards_enabled and
                    request["activity_id"] == self._plan._seven_sign_seed["activity_id"]):
                return self._handle_seven_day_sign(frame)
            self._reject(frame.command, "daily-sign-activity-not-supported")
        from v5_server.business.h07_daily_sign_rewards import reward_for
        from v5_server.business.h07_settings_store import SettingsStoreError

        store = self._plan._settings_store
        if store is None:
            self._reject(frame.command, "daily-sign-store-missing")
        try:
            settings = store.snapshot()
        except SettingsStoreError as error:
            self._reject(frame.command, error.code)
        now = self._plan._now()
        logical_day, signed_days, balances, sources = self._plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        already_signed = logical_day.day in signed_days
        if not already_signed:
            if self._plan._role_transactions_enabled:
                _own, balances, sources, _rewards = self._plan._role_projection(
                    now, settings, balances, sources,
                )
            try:
                reward_id, reward_num = reward_for(logical_day.month, len(signed_days) + 1)
            except ValueError:
                self._reject(frame.command, "daily-sign-reward-unavailable")
            try:
                _provider, new_balance = self._plan._sign_reward_balance(
                    balances, sources, reward_id, reward_num, "daily-sign-inventory-unavailable")
            except InitializationError:
                self._reject(frame.command, "daily-sign-inventory-unavailable")

        server_index = self._next_server_index
        if server_index + (0 if already_signed else 1) > MAX_SERVER_INDEX:
            self._reject(frame.command, "server-index-exhausted")
        try:
            duplicate_body = self._plan._codec.encode(
                "p11_pb.sc_11011", {"result": 1, "item_list": []}
            )
            if not already_signed:
                inventory_body = self._plan._codec.encode(
                    "p17_pb.sc_17023", {
                        "normal_items": [{"id": reward_id, "num": new_balance}],
                    },
                )
                success_body = self._plan._codec.encode(
                    "p11_pb.sc_11011", {
                        "result": 0,
                        "item_list": [{"id": reward_id, "num": reward_num}],
                    },
                )
        except CodecError:
            self._reject(frame.command, "daily-sign-response-invalid")

        added = False
        if not already_signed:
            try:
                _state, added = store.commit_daily_sign(
                    logical_day.isoformat(), reward_id, reward_num,
                    expected_revision=settings["revision"],
                )
            except SettingsStoreError as error:
                self._reject(frame.command, error.code)
        if added:
            frames = (
                self._server_frame(17023, inventory_body, server_index, index=0),
                self._server_frame(11011, success_body, server_index + 1, index=frame.index),
            )
            code = "daily_sign_claimed"
        else:
            frames = (self._server_frame(11011, duplicate_body, server_index, index=frame.index),)
            code = "daily_sign_already_claimed"
        self._last_request_index = frame.index
        self._last_ack = frame.server_index
        self._highest_server_index = server_index + len(frames) - 1
        self._next_server_index = server_index + len(frames)
        self._events.append(SessionEvent("initialization", frame.command, code))
        return frames

    def _handle_seven_day_sign(self, frame: ClientFrame) -> tuple:
        from v5_server.business.h07_continuous_rewards import reward_for_cumulative_sign
        from v5_server.business.h07_settings_store import SettingsStoreError

        store = self._plan._settings_store
        if store is None or not self._plan._continuous_rewards_enabled:
            self._reject(frame.command, "seven-day-sign-store-missing")
        try:
            settings = store.snapshot()
        except SettingsStoreError as error:
            self._reject(frame.command, error.code)
        now = self._plan._now()
        logical_day, _days, balances, sources = self._plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        count, last_time, _month_signed, _awarded = self._plan._continuous_reward_state(
            logical_day, settings,
        )
        already_signed = bool(last_time and self._plan._logical_daily_sign_day(last_time) == logical_day)
        activity_id = self._plan._seven_sign_seed["activity_id"]
        if not already_signed:
            if self._plan._role_transactions_enabled:
                _own, balances, sources, _rewards = self._plan._role_projection(
                    now, settings, balances, sources,
                )
            try:
                reward_id, reward_num = reward_for_cumulative_sign(activity_id, count + 1)
            except ValueError:
                body = self._plan._codec.encode(
                    "p11_pb.sc_11011", {"result": 2, "item_list": []},
                )
                if self._next_server_index > MAX_SERVER_INDEX:
                    self._reject(frame.command, "server-index-exhausted")
                return self._finish_continuous_reward(
                    frame, (self._server_frame(
                        11011, body, self._next_server_index, index=frame.index,
                    ),), "seven_day_sign_unavailable",
                )
            try:
                _provider, new_balance = self._plan._sign_reward_balance(
                    balances, sources, reward_id, reward_num, "seven-day-sign-inventory-unavailable")
            except InitializationError:
                self._reject(frame.command, "seven-day-sign-inventory-unavailable")
        server_index = self._next_server_index
        if server_index + (0 if already_signed else 1) > MAX_SERVER_INDEX:
            self._reject(frame.command, "server-index-exhausted")
        try:
            duplicate_body = self._plan._codec.encode(
                "p11_pb.sc_11011", {"result": 1, "item_list": []},
            )
            if not already_signed:
                inventory_body = self._plan._codec.encode(
                    "p17_pb.sc_17023", {"normal_items": [{"id": reward_id, "num": new_balance}]},
                )
                success_body = self._plan._codec.encode(
                    "p11_pb.sc_11011", {
                        "result": 0, "item_list": [{"id": reward_id, "num": reward_num}],
                    },
                )
        except CodecError:
            self._reject(frame.command, "seven-day-sign-response-invalid")
        added = False
        if not already_signed:
            try:
                _state, added = store.commit_seven_day_sign(
                    logical_day.isoformat(), activity_id, reward_id, reward_num,
                    expected_revision=settings["revision"],
                )
            except SettingsStoreError as error:
                self._reject(frame.command, error.code)
        frames = (
            (self._server_frame(17023, inventory_body, server_index, index=0),
             self._server_frame(11011, success_body, server_index + 1, index=frame.index))
            if added else
            (self._server_frame(11011, duplicate_body, server_index, index=frame.index),)
        )
        return self._finish_continuous_reward(frame, frames,
            "seven_day_sign_claimed" if added else "seven_day_sign_already_claimed")

    def _handle_monthly_card_sign(self, frame: ClientFrame) -> tuple:
        from v5_server.business.h07_continuous_rewards import MONTHLY_CARD_REWARD
        from v5_server.business.h07_settings_store import SettingsStoreError

        self._decode_owned_rpc(frame, "p34_pb.cs_34024", "monthly-card-payload-invalid", set())
        store = self._plan._settings_store
        if store is None or not self._plan._continuous_rewards_enabled:
            self._reject(frame.command, "monthly-card-store-missing")
        try:
            settings = store.snapshot()
        except SettingsStoreError as error:
            self._reject(frame.command, error.code)
        now = self._plan._now()
        logical_day, _days, balances, sources = self._plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        _count, _last, month_signed, _awarded = self._plan._continuous_reward_state(
            logical_day, settings,
        )
        already_signed = month_signed == 1
        if not already_signed:
            if self._plan._role_transactions_enabled:
                _own, balances, sources, _rewards = self._plan._role_projection(
                    now, settings, balances, sources,
                )
            if (self._plan._month_card_seed["monthly_card_num"] == 0 or
                    self._plan._month_card_seed["monthly_card_timestamp"] < self._plan._claim_day_start(logical_day)):
                self._reject(frame.command, "monthly-card-entitlement-unavailable")
            reward_id, reward_num = MONTHLY_CARD_REWARD
            if reward_id not in sources or balances[reward_id] > _UINT32_MAX - reward_num:
                self._reject(frame.command, "monthly-card-inventory-unavailable")
            new_balance = balances[reward_id] + reward_num
        server_index = self._next_server_index
        if server_index + (0 if already_signed else 1) > MAX_SERVER_INDEX:
            self._reject(frame.command, "server-index-exhausted")
        try:
            duplicate_body = self._plan._codec.encode(
                "p34_pb.sc_34025", {"result": 1, "is_sign": 1, "reward_list": []},
            )
            if not already_signed:
                inventory_body = self._plan._codec.encode(
                    "p17_pb.sc_17023", {"normal_items": [{"id": reward_id, "num": new_balance}]},
                )
                success_body = self._plan._codec.encode(
                    "p34_pb.sc_34025", {
                        "result": 0, "is_sign": 1,
                        "reward_list": [{"id": reward_id, "num": reward_num}],
                    },
                )
        except CodecError:
            self._reject(frame.command, "monthly-card-response-invalid")
        added = False
        if not already_signed:
            try:
                _state, added = store.commit_monthly_card_sign(
                    logical_day.isoformat(), reward_id, reward_num,
                    expected_revision=settings["revision"],
                )
            except SettingsStoreError as error:
                self._reject(frame.command, error.code)
        frames = (
            (self._server_frame(17023, inventory_body, server_index, index=0),
             self._server_frame(34025, success_body, server_index + 1, index=frame.index))
            if added else
            (self._server_frame(34025, duplicate_body, server_index, index=frame.index),)
        )
        return self._finish_continuous_reward(frame, frames,
            "monthly_card_claimed" if added else "monthly_card_already_claimed")

    def _finish_continuous_reward(
        self, frame: ClientFrame, frames: tuple, code: str,
    ) -> tuple:
        self._last_request_index = frame.index
        self._last_ack = frame.server_index
        self._highest_server_index = self._next_server_index + len(frames) - 1
        self._next_server_index += len(frames)
        self._events.append(SessionEvent("initialization", frame.command, code))
        return frames

    def _owned_hero_ids(self) -> set[int]:
        return {
            hero["hero_base_info"]["id"]
            for entry in self._plan._seed["records"] if entry["command"] == 14009
            for hero in entry["values"]["hero_info_list"]
        }

    def _handle_archive_texts_read(self, frame: ClientFrame) -> tuple:
        request = self._decode_owned_rpc(
            frame, "p14_pb.cs_14102", "archive-text-read-payload-invalid",
            {"archive_id", "text_list"},
        )
        archive_id, slots = request.get("archive_id"), request.get("text_list")
        allowed_slots = self._plan._allowed_archive_texts.get(archive_id, set())
        if self._plan._role_transactions_enabled:
            from v5_server.business.h07_archive_texts import MINIMUM_EXP
            from v5_server.business.h07_settings_store import SettingsStoreError

            try:
                settings = self._plan._settings_store.snapshot()
            except SettingsStoreError as error:
                self._reject(frame.command, error.code)
            archive = self._plan._effective_archive(archive_id, settings)
            allowed_slots = set(self._plan._baseline_archive_texts.get(archive_id, set()))
            if archive is not None:
                exp = archive.get("exp")
                if type(exp) is not int or not 0 <= exp <= 0xFFFFFFFF:
                    self._reject(frame.command, "archive-text-seed-invalid")
                allowed_slots.update(
                    slot for slot, minimum in enumerate(MINIMUM_EXP, 1) if exp >= minimum
                )
        if (type(archive_id) is not int or archive_id not in self._plan._archive_ids or
                type(slots) is not list or not slots or len(slots) > 5 or
                any(type(slot) is not int or not 1 <= slot <= 5 for slot in slots) or
                len(set(slots)) != len(slots) or
                not set(slots).issubset(allowed_slots)):
            self._reject(frame.command, "archive-text-read-not-supported")
        return self._encode_owned_rpc_reply(
            frame, 14103, "p14_pb.sc_14103", "archive_texts_read",
            setting=("archive_texts", (archive_id, slots)),
        )

    def _handle_voice_check(self, frame: ClientFrame) -> tuple:
        request = self._decode_owned_rpc(
            frame, "p32_pb.cs_32044", "voice-check-payload-invalid", {"role_id"}
        )
        role_id = request.get("role_id")
        if type(role_id) is not int or role_id not in self._owned_hero_ids():
            self._reject(frame.command, "voice-check-role-not-owned")
        return self._encode_owned_rpc_reply(
            frame, 32045, "p32_pb.sc_32045", "owned_voice_check_acknowledged"
        )

    def _owned_selection_capabilities(self):
        store = getattr(self._plan, "_settings_store", None)
        if store is not None:
            return store.selection_capabilities()
        return ({int(hero): set(ids) for hero, ids in
                 self._plan._content["allowed_hero_skins"].items()},
                set(self._plan._content["allowed_scenes"]))

    def _handle_battle_skin_selection(self, frame: ClientFrame) -> tuple:
        request = self._decode_owned_rpc(
            frame, "p14_pb.cs_14046", "battle-skin-payload-invalid", {"hero_id", "skin_id"}
        )
        hero_id, skin_id = request.get("hero_id"), request.get("skin_id")
        allowed = self._owned_selection_capabilities()[0].get(hero_id)
        if (type(hero_id) is not int or hero_id not in self._owned_hero_ids() or
                type(skin_id) is not int or
                (skin_id != 0 and (allowed is None or skin_id not in allowed))):
            self._reject(frame.command, "battle-skin-not-supported")
        return self._encode_owned_rpc_reply(
            frame, 14047, "p14_pb.sc_14047", "owned_battle_skin_selected",
            setting=("battle_skin", (hero_id, skin_id)),
        )

    def _handle_poster_girl_selection(self, frame: ClientFrame) -> tuple:
        request = self._decode_owned_rpc(
            frame, "p32_pb.cs_32016", "poster-girl-payload-invalid", {"poster_girl"}
        )
        poster_girl = request.get("poster_girl")
        if type(poster_girl) is not int or poster_girl not in self._owned_hero_ids():
            self._reject(frame.command, "poster-girl-not-owned")
        return self._encode_owned_rpc_reply(
            frame, 32017, "p32_pb.sc_32017", "owned_poster_selected",
            setting=("poster", (poster_girl,)),
        )

    def _handle_skin_selection(self, frame: ClientFrame):
        self._validate_postauth_header(frame, heartbeat=False)
        if not 1 <= frame.index <= MAX_SERVER_INDEX or frame.index <= self._last_request_index:
            self._reject(frame.command, "invalid-skin-selection-request-index")
        try:
            request = self._plan._codec.decode("p14_pb.cs_14034", frame.body)
        except CodecError:
            self._reject(frame.command, "skin-selection-payload-invalid")
        hero_id, skin_id = request.get("hero_id"), request.get("skin_id")
        allowed = self._owned_selection_capabilities()[0].get(hero_id)
        heroes = {
            hero["hero_base_info"]["id"]
            for entry in self._plan._seed["records"] if entry["command"] == 14009
            for hero in entry["values"]["hero_info_list"]
        }
        if (type(hero_id) is not int or hero_id not in heroes or type(skin_id) is not int or
                skin_id != 0 and (allowed is None or skin_id not in allowed)):
            self._reject(frame.command, "skin-selection-not-supported")
        server_index = self._next_server_index
        if server_index > MAX_SERVER_INDEX:
            self._reject(frame.command, "server-index-exhausted")
        try:
            body = self._plan._codec.encode("p14_pb.sc_14035", {"result": 0})
        except CodecError:
            self._reject(frame.command, "skin-selection-response-invalid")
        response = self._server_frame(14035, body, server_index, index=frame.index)
        self._plan._save_setting("skin", hero_id, skin_id)
        self._using_skin = skin_id
        self._last_request_index = frame.index
        self._last_ack = frame.server_index
        self._highest_server_index = server_index
        self._next_server_index = server_index + 1
        self._events.append(SessionEvent("initialization", 14034, "owned_skin_selected"))
        return (response,)

    def _handle_home_scene(self, frame: ClientFrame):
        self._validate_postauth_header(frame, heartbeat=False)
        if not 1 <= frame.index <= MAX_SERVER_INDEX or frame.index <= self._last_request_index:
            self._reject(frame.command, "invalid-home-scene-request-index")
        try:
            request = self._plan._codec.decode("p32_pb.cs_32108", frame.body)
        except CodecError:
            self._reject(frame.command, "home-scene-payload-invalid")
        scene_id = request.get("poster_background_id")
        if type(scene_id) is not int or scene_id not in self._owned_selection_capabilities()[1]:
            self._reject(frame.command, "home-scene-not-supported")
        server_index = self._next_server_index
        if server_index > MAX_SERVER_INDEX:
            self._reject(frame.command, "server-index-exhausted")
        try:
            body = self._plan._codec.encode("p32_pb.sc_32109", {"result": 0})
        except CodecError:
            self._reject(frame.command, "home-scene-response-invalid")
        response = self._server_frame(32109, body, server_index, index=frame.index)
        self._plan._save_setting("scene", scene_id)
        self._last_request_index = frame.index
        self._last_ack = frame.server_index
        self._highest_server_index = server_index
        self._next_server_index = server_index + 1
        self._home_scene_confirmed = True
        self._events.append(SessionEvent("initialization", 32108, "owned_home_scene_confirmed"))
        return (response,)

    def _handle_home_bgm(self, frame: ClientFrame):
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
        if type(music_id) is not int or music_id not in self._plan._content["allowed_bgm"]:
            self._reject(frame.command, "home-bgm-not-supported")
        server_index = self._next_server_index
        if server_index > MAX_SERVER_INDEX:
            self._reject(frame.command, "server-index-exhausted")
        try:
            body = self._plan._codec.encode("p12_pb.sc_12027", {"result": 0})
        except CodecError:
            self._reject(frame.command, "home-bgm-response-invalid")
        response = self._server_frame(12027, body, server_index, index=frame.index)
        if self._plan._settings_store is not None and not any(item[0] == 12029 for item in self._plan._items):
            self._reject(frame.command, "settings-bgm-provider-missing")
        self._plan._save_setting("bgm", music_id)
        self._selected_bgm_id = music_id
        self._last_request_index = frame.index
        self._last_ack = frame.server_index
        self._highest_server_index = server_index
        self._next_server_index = server_index + 1
        self._events.append(SessionEvent("initialization", 12026, "owned_home_bgm_selected"))
        return (response,)

    def _handle_poster_selection_push(self, frame: ClientFrame):
        self._validate_auxiliary_push_header(frame)
        try:
            request = self._plan._codec.decode("p32_pb.cs_32132", frame.body)
        except CodecError:
            self._reject(frame.command, "poster-selection-payload-invalid")
        background_id = request.get("background_id")
        skin_id = request.get("hero_id")
        skins, scenes = self._owned_selection_capabilities()
        owned = {skin for skin_ids in skins.values()
                 for skin in skin_ids}
        if (type(background_id) is not int or background_id not in scenes or
                type(skin_id) is not int or skin_id not in owned):
            self._reject(frame.command, "poster-selection-not-supported")
        return self._accept_auxiliary_push(frame, "owned_poster_selection_confirmed")

    def _handle_chat_ui_notification_push(self, frame: ClientFrame):
        self._validate_auxiliary_push_header(frame)
        try:
            request = self._plan._codec.decode("p27_pb.cs_27012", frame.body)
        except CodecError:
            self._reject(frame.command, "chat-presence-payload-invalid")
        operation = request.get("operation")
        if type(operation) is not int:
            self._reject(frame.command, "chat-presence-not-supported")
        if operation == 2:
            return self._accept_auxiliary_push(frame, "chat_ui_notification_local_accepted")
        if operation != 1:
            self._reject(frame.command, "chat-presence-not-supported")
        server_index = self._next_server_index
        last_server_index = server_index + 1
        if last_server_index > MAX_SERVER_INDEX:
            self._reject(frame.command, "server-index-exhausted")
        try:
            joined_body = self._plan._codec.encode("p27_pb.sc_27013", {"result": 0})
            room_body = self._plan._codec.encode("p27_pb.sc_27005", {"room_id": 1})
        except CodecError:
            self._reject(frame.command, "chat-room-response-invalid")
        responses = (
            self._server_frame(27013, joined_body, server_index, index=frame.index),
            self._server_frame(27005, room_body, last_server_index, index=frame.index),
        )
        self._last_ack = frame.server_index
        self._auxiliary_push_count += 1
        self._highest_server_index = last_server_index
        self._next_server_index = last_server_index + 1
        self._events.append(SessionEvent("initialization", 27012, "local_chat_room_created"))
        return responses

InitializationError = _initialization.InitializationError

__all__ = ["InitializationError", "OwnAccountPlan", "OwnAccountConnection"]


# Shared generated-new-account policy and canonical construction.
def fresh_encode(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n').encode('ascii')


def fresh_digest(value):
    return hashlib.sha256(fresh_encode(value)).hexdigest()


# Frozen client GameSetting / HeroCfg defaults; no account data.
FRESH_PRESET_V1 = {
    'format_version': 1, 'bundle_sha256': CURRENT_BUNDLE_SHA256,
    'hero_id': 1084, 'star': 100, 'scene_ids': [6000, 6100], 'bgm_ids': [4],
    'profile': {'icon': 2110841, 'icon_frame': 2001, 'sticker_background': 4002,
                'information_background_id': 8001, 'chat_bubble': 9001,
                'table_setting': {'pattern_id': 0, 'pattern_scope': 1, 'switch_frequency': 1, 'entry_time': 1}},
    'resident_tasks': [50101001, 50101002, 50101003, 50101004],
}
FRESH_PRESET_V2 = {**FRESH_PRESET_V1, 'format_version': 2, 'bgm_ids': [4, 201],
                'scene_default_bgm': {'6000': 4, '6100': 201},
                'source_sha256': {'HomeSceneSettingCfg.lua': 'bf7a7a876b75624a499e735b85f5ad336d9705383f8a0cf6b7dbf18372017780',
                                  'MusicRecordCfg.lua': 'bc9793b2c63339895e1b5b2a0a6a3fd6178885a3948303e9e60d423dd55ecd27'}}
FRESH_PRESET_V3 = {**FRESH_PRESET_V2, 'format_version': 3,
                'scene_entitlements': [{'id': 6000, 'lasted_time': 0}, {'id': 6100, 'lasted_time': 0}]}
# Public server-available system IDs, extracted from the pinned 10600 capture.
FRESH_PRESET_V4 = {**FRESH_PRESET_V3, 'format_version': 4,
    'open_system': [20, 101, 201, 203, 204, 205, 206, 207, 208, 209, 210, 211,
                    221, 231, 235, 301, 302, 303, 304, 305, 306, 307, 308, 309,
                    311, 312, 313, 314, 316, 330, 331, 332, 333, 334, 335, 336,
                    337, 341, 342, 343, 344, 345, 346, 401, 501, 510, 511, 512,
                    513, 601, 701, 702, 703, 801, 802, 803, 804, 901, 902, 904,
                    905, 1001, 1101, 1201, 1301, 1401, 1501, 1601, 1701, 1702,
                    1802, 1803, 1901, 1903, 2001, 2101, 2201, 2301, 2302, 2401,
                    2402, 2404, 2405, 2501, 2510, 2511, 2512, 2513, 2514, 2515,
                    2601, 2801, 2901, 3001, 3101, 3110, 3120, 9901, 9902, 9903,
                    9904, 9905, 9907, 9908, 9909, 9910, 9911, 9912, 10101, 10102,
                    10301, 10401, 10501, 10601, 10701, 10702, 10703, 10704, 11102,
                    20001, 20002],
    'system_capture_sha256': 'b7c9aef770d30634352d2fd40ef7f139377b90fdbeca36c48da1ce6cee8ef3da',
    'system_seed_sha256': '2c5a3c0c576e33160ec2acb10c257f195d7a46db6b1f3671f7ad52ddf15c2cfc'}
FRESH_PRESET_V5 = {**FRESH_PRESET_V4, 'format_version': 5,
    'month_card_display_template_id': 1,
    'month_card_source_sha256': {
        'BigMonthCardAction.lua': 'a6e2676b3a5141eff8e8a5b652c5fd0c829c8bc573c918c1a652651260339d41',
        'BigMonthCardData.lua': 'f784850b520606591790a44faf29fe6c2fbfccf4e0afea14d39c732371e69428',
        'BigMonthCardPage.lua': 'a9fe35e48baaabe97f20a810700ba2cf20bc14de14ac9074d80eca07b9ff23ba',
        'BigMonthCardAccumulationCfg.lua': '11c84ece745eeb49fc51ffd0cf25eba57593daa858681d9ce51abb717e4025bd'}}
FRESH_PRESET_V6 = {**FRESH_PRESET_V5, 'format_version': 6,
    'activity_point_ids': [1, 3]}
FRESH_PRESET = {**FRESH_PRESET_V6, 'format_version': 7,
    'resident_sign_activities': [
        {'activity_id': 3, 'start_time': 0, 'stop_time': 0, 'state': 1, 'theme': 0, 'template': 2, 'sub_activity_id_list': []},
        {'activity_id': 4400101, 'start_time': 0, 'stop_time': 0, 'state': 1, 'theme': 44, 'template': 1, 'sub_activity_id_list': []}],
    'activity_data_template_sha256': '794c63e6e7764eba16bb442e718f77e7434749e7aafec6c86afab366ff8fe02c'}
FRESH_POLICY_V1 = {'format_version': 1, 'name': 'local-new-account', 'starter': 1084,
          'branches': ['tutorial', 'skip-prologue'], 'starting_fatigue': 100,
          'skip_stages': list(range(1030001, 1030008)), 'starter_account_exp': 0}
FRESH_POLICY_V2 = {**FRESH_POLICY_V1, 'format_version': 2,
                'skip_guide_policy': 'non-beginner-all-normal-guides',
                'normal_guide_rules_sha256': '3fe3e709f600884939adc725556369d72d7b3317c1051549176cdfb42c190155'}
FRESH_POLICY_V3 = {**FRESH_POLICY_V2, 'format_version': 3,
                   'bgm_provider_command': 12029, 'default_bgm_id': 4}
FRESH_POLICY_V4 = {**FRESH_POLICY_V3, 'format_version': 4,
                   'scene_bgm_policy': 'owned-scene-default-music'}
FRESH_POLICY_V5 = {**FRESH_POLICY_V4, 'format_version': 5,
                'scene_ownership_policy': 'project-default-scene-entitlements'}
FRESH_POLICY_V6 = {**FRESH_POLICY_V5, 'format_version': 6,
                'system_open_policy': 'pinned-server-available-systems'}
FRESH_POLICY_V7 = {**FRESH_POLICY_V6, 'format_version': 7,
                'month_card_policy': 'empty-entitlement-valid-display-template'}
FRESH_POLICY_V8 = {**FRESH_POLICY_V7, 'format_version': 8,
                'basic_provider_policy': 'empty-local-new-account'}
FRESH_POLICY = {**FRESH_POLICY_V8, 'format_version': 9,
                'sign_activity_policy': 'local-permanent-sign-directory'}


def _fresh_minimum(codec, name, depth=0):
    if depth > 32:
        raise ValueError('recursive schema')
    result = {}
    for f in codec.messages[name]:
        if f.label == 'repeated':
            result[f.name] = []
        elif f.label == 'required':
            if f.ref:
                result[f.name] = _fresh_minimum(codec, f.ref, depth + 1)
            elif f.type == 'string':
                result[f.name] = ''
            elif f.type == 'bytes':
                raise ValueError('bytes fields are not JSON defaults')
            elif f.type == 'bool':
                result[f.name] = False
            elif f.type in ('float', 'double'):
                result[f.name] = 0.0
            else:
                result[f.name] = 0
    return result


def build_fresh_save(preset, session_sha256, nickname, skip_prologue, schema_raw, *, now=None):
    return _build_fresh_save(preset, session_sha256, nickname, skip_prologue, schema_raw,
                             policy=FRESH_POLICY, now=now)


def _build_fresh_save(preset, session_sha256, nickname, skip_prologue, schema_raw, *, policy, now=None):
    from datetime import timezone
    from v5_server.business.h07_favor_gifts import ensure_owned_archives
    from v5_server.business.h08_item_grants import _locked_hero_row
    from v5_server.business.h07_continuous_rewards import SEVEN_DAY_ACTIVITY_ID
    if fresh_digest(policy) not in (fresh_digest(FRESH_POLICY_V1), fresh_digest(FRESH_POLICY_V2),
                                     fresh_digest(FRESH_POLICY_V3), fresh_digest(FRESH_POLICY_V4),
                                     fresh_digest(FRESH_POLICY_V5), fresh_digest(FRESH_POLICY_V6),
                                     fresh_digest(FRESH_POLICY_V7), fresh_digest(FRESH_POLICY_V8), fresh_digest(FRESH_POLICY)):
        raise ValueError('unsupported initialization policy')
    if policy['format_version'] >= 2:
        from v5_server.business.h08_normal_guides_rules import NORMAL_GUIDE_IDS, RULES_SHA256
        if RULES_SHA256 != policy['normal_guide_rules_sha256']:
            raise ValueError('normal guide rules mismatch')
    expected_preset = (FRESH_PRESET if policy['format_version'] == 9 else
                       FRESH_PRESET_V6 if policy['format_version'] == 8 else
                       FRESH_PRESET_V5 if policy['format_version'] == 7 else
                       FRESH_PRESET_V4 if policy['format_version'] == 6 else
                       FRESH_PRESET_V3 if policy['format_version'] == 5 else
                       FRESH_PRESET_V2 if policy['format_version'] == 4 else FRESH_PRESET_V1)
    if fresh_encode(preset) != fresh_encode(expected_preset):
        raise ValueError('unsupported preset')
    if not isinstance(session_sha256, str) or not re.fullmatch(r'[0-9a-f]{64}', session_sha256):
        raise ValueError('invalid session fresh_digest')
    if type(skip_prologue) is not bool:
        raise ValueError('invalid skip policy')
    if not isinstance(nickname, str):
        raise ValueError('invalid nickname')
    # Keep a bounded UTF-8 string without splitting a code point.
    nickname = ''.join(c for c in nickname if c.isprintable()).strip()
    while len(nickname.encode('utf-8')) > 30:
        nickname = nickname[:-1]
    if not nickname:
        nickname = 'Player'
    codec = _initialization._load_current_codec(schema_raw)
    instant = datetime.now(timezone.utc) if now is None else now
    day = (instant.astimezone(timezone(timedelta(hours=8))) - timedelta(hours=5)).date()
    policy_sha, preset_sha = fresh_digest(policy), fresh_digest(preset)
    commands = [10503, 23009, 12009, 12001, 12011, 12111, 15009, 14009, 13009,
                17009, 32009, 46011, 59001, 11013, 11015, 34023, 30001, 28001, 28837, 24009, 10201]
    if policy['format_version'] >= 6:
        commands.insert(commands.index(12009), 10600)
    if policy['format_version'] >= 7:
        commands.insert(commands.index(34023) + 1, 34101)
    if policy['format_version'] >= 8:
        for after, added in ((13009, [13057]), (17009, [17007]),
                             (24009, [24017, 24043, 24045]), (30001, [30017]),
                             (28001, [28019]), (34101, [52001, 52021, 63005])):
            index = commands.index(after) + 1
            commands[index:index] = added
    if policy['format_version'] >= 3:
        commands.insert(-1, policy['bgm_provider_command'])
    if policy['format_version'] >= 8:
        order = [10503, 23009, 10600, 12009, 12001, 12011, 12111, 12029, 28837,
                 17009, 17007, 15009, 13009, 13057, 14009, 24009, 24017, 24043,
                 24045, 30001, 30017, 32009, 28001, 28019, 46011, 34023, 34101,
                 52001, 52021, 11013, 11015, 59001, 63005, 10201]
        if len(commands) != len(order) or set(commands) != set(order):
            raise ValueError('unexpected fresh provider order')
        commands = order
    if policy['format_version'] >= 9:
        commands.insert(commands.index(11013), 11001)
    records = []
    for command in commands:
        message = 'p%d_pb.sc_%d' % (command // 1000, command)
        records.append({'command': command, 'message': message, 'values': _fresh_minimum(codec, message)})
    values = {r['command']: r['values'] for r in records}
    values[23009].update(nick=nickname, hero_num=1)
    values[12009]['user_level'] = 1
    if policy['format_version'] >= 6:
        values[10600]['open_system'] = list(preset['open_system'])
    if policy['format_version'] >= 7:
        values[34101]['template_id'] = preset['month_card_display_template_id']
    if policy['format_version'] >= 8:
        values[28019]['pt_list'] = [{'activity_pt_id': ident, 'active_point': 0, 'get_id_list': []}
                                   for ident in preset['activity_point_ids']]
    if policy['format_version'] >= 9:
        values[11001]['activity_list'] = deepcopy(preset['resident_sign_activities'])
    if policy['format_version'] >= 3:
        values[12029]['id'] = policy['default_bgm_id']
    hero = _locked_hero_row(1084)
    if hero['hero_base_info']['star'] != 100:
        raise ValueError('starter template mismatch')
    hero['unlock'] = 1
    values[14009]['hero_info_list'] = [hero]
    fatigue = 100
    if skip_prologue:
        from v5_server.business.h08_prologue_rules import STAGES
        from v5_server.business.h08_story_rules import MAINLINE_STAGES
        from v5_server.business.h07_task_rewards import level_for_total_exp, FATIGUE_UPGRADE_REWARD
        stages = [STAGES[i] for i in range(1030001, 1030008)]
        exp = sum(stage['user_exp'] for stage in stages)
        level = level_for_total_exp(exp)
        fatigue += sum(FATIGUE_UPGRADE_REWARD[i - 1] for i in range(2, level + 1))
        fatigue -= sum(stage['cost'] for stage in stages)
        values[23009].update(total_exp=exp, hero_num=3)
        values[12011]['mod_guide_list'] = (sorted(NORMAL_GUIDE_IDS) if policy['format_version'] >= 2 else [501])
        values[24009]['user_chapter_list'] = [
            {'id': i, 'clear_times': 1, 'star_list': [1, 1, 1]} for i in range(1030001, 1030008)]
        rewards = dict(MAINLINE_STAGES[1030007]['rewards'])
        for hero_id in (1039, 1148):
            if rewards.pop(hero_id) != 1:
                raise ValueError('first-clear hero rule mismatch')
            new_hero = _locked_hero_row(hero_id)
            new_hero['unlock'] = 1
            values[14009]['hero_info_list'].append(new_hero)
        values[15009]['currency_list'] = [{'id': i, 'num': rewards.pop(i)} for i in (1, 2)]
        values[17009]['material_list'] = [{'id': i, 'num': rewards.pop(i)} for i in (40102, 40301)]
        if rewards:
            raise ValueError('unexpected first-clear reward')
    values[15009]['currency_list'].append({'id': 4, 'num': fatigue})
    values[15009]['last_fatigue_recover_time'] = int(instant.timestamp())
    ensure_owned_archives(values[14009])
    values[32009].update(preset['profile'], heroes=[1084], poster_girl=1084, poster_background_id=6000)
    if policy['format_version'] >= 5:
        values[32009]['poster_background_list'] = deepcopy(preset['scene_entitlements'])
    values[11013].update(year=day.year, month=day.month, day=day.day)
    values[11015]['activity_id'] = SEVEN_DAY_ACTIVITY_ID
    values[28001]['assignment_list'] = [dict(id=i, progress=0, complete_flag=0, expired_timestamp=0) for i in preset['resident_tasks']]
    content = {'format_version': 6, 'tuple': dict(CURRENT_TUPLE), 'bundle_sha256': CURRENT_BUNDLE_SHA256,
               'clock': {'timezone_offset_minutes': 480, 'daily_refresh_hour': 5},
               'starter': {'hero_id': 1084, 'skin_id': 1084, 'scene_id': 6000},
               'allowed_hero_skins': {str(row['hero_base_info']['id']): [row['hero_base_info']['id']] for row in values[14009]['hero_info_list']}, 'allowed_scenes': preset['scene_ids'],
               'allowed_bgm': preset['bgm_ids'], 'initialization_policy_sha256': policy_sha}
    seed = {'format_version': 6, 'tuple': dict(CURRENT_TUPLE), 'origin': 'generated-local-new-account',
            'session_config_sha256': session_sha256, 'initialization_policy_sha256': policy_sha,
            'preset_sha256': preset_sha, 'records': records}
    plan = {'format_version': 6, 'tuple': dict(CURRENT_TUPLE), 'plan_id': '531-new-account-hall-v1',
            'trigger': {'phase': 'initialization', 'command': 10200, 'message': 'p10_pb.cs_10200'},
            'items': [{'command': r['command'], 'message': r['message'],
                       'provider': 'clock' if r['command'] in (10503, 10201) else 'snapshot'} for r in records]}
    seed_sha = fresh_digest(seed)
    common = {'tuple': dict(CURRENT_TUPLE), 'schema_sha256': SCHEMA_SHA256,
              'session_config_sha256': session_sha256, 'seed_sha256': seed_sha}
    nav = {**common, 'format_version': 4, 'initialization_policy_sha256': policy_sha, 'preset_sha256': preset_sha,
           'inbox': {'mail_list': [], 'total_num': 0}, 'details': [], 'collect_details': [],
           'initial_collection': {'collect_mail_list': [], 'collect_total_num': 0}}
    archives = values[14009]['archives']
    from v5_server.business.h07_archive_texts import ARCHIVE_HERO_IDS
    owned = {row['hero_base_info']['id'] for row in values[14009]['hero_info_list']}
    trust_rows = sorted([{'hero_id': hero_id, 'archive_id': archive['archive_id'], 'minimum_exp': 0}
                         for archive in archives for hero_id in ARCHIVE_HERO_IDS[archive['archive_id']]
                         if hero_id in owned], key=lambda row: row['hero_id'])
    progression = {**common, 'format_version': 2, 'bundle_sha256': CURRENT_BUNDLE_SHA256,
                   'source_sha256': {'local-policy': policy_sha, 'public-preset': preset_sha},
                   'normal_stories': [], 'trust_heroes': trust_rows,
                   'moods': [1, 2, 3], 'relations': []}
    return {'content': content, 'seed': seed, 'plan': plan, 'navigation': nav, 'progression': progression}
