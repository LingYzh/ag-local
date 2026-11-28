"""Small, process-locked persistence for H07 settings overlays."""
from __future__ import annotations

import copy
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import threading
import secrets
from datetime import date
from collections.abc import Callable


MAX_SETTINGS_BYTES = 256 * 1024
_UINT32_MAX = 0xFFFFFFFF
_UINT64_MAX = 0xFFFFFFFFFFFFFFFF
_MAX_DAILY_SIGN_CLAIMS = 400
_MAX_CONTINUOUS_REWARD_CLAIMS = 400
_MAX_ROLE_TRANSACTIONS = 1024
_MAX_ROLE_TRANSACTION_ITEMS = 32
_ROLE_TRANSACTION_KINDS = frozenset(
    {"newbie_task_observation", "mainline_instance_reward", "hero_proficiency", "favor_gift", "trust_gift", "trust_upgrade", "picture_view", "picture_reward",
     "super_story_read", "hero_story_reward", "archive_wallpaper_hero", "task_reward", "task_instance_reward", "task_provider_reward",
     "task_activity_reward", "stamina_purchase", "gold_purchase", "stamina_dessert", "stamina_item",
     "station_weekly_open", "station_shop_purchase", "general_shop_purchase",
     "fixed_shop_purchase",
     "mail_attachment_claim", "mail_delete",
     "hero_break", "weapon_break", "hero_skill", "hero_attribute", "hero_exp", "weapon_exp", "hero_one_key", "weapon_one_key", "hero_star",
     "passport_level_buy", "passport_reward", "passport_level_buy_v2", "passport_reward_v2",
     "passport_period_adopt", "passport_period_rollover", "passport_period_free_track",
     "passport_local_entitlement", "weak_guide_finish",
     "gm_mail", "gm_message", "gm_chat_read", "timed_material_grant","timed_material_spend",
     "local_product_order"}
)
_BINDING_KEYS = frozenset(
    {"session_config_sha256", "seed_sha256", "content_config_sha256"}
)
_HASH_RE = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)
_HERO_ID_RE = re.compile(r"[1-9][0-9]*\Z", re.ASCII)
_MAIL_ID_RE = re.compile(r"[1-9][0-9]*\Z", re.ASCII)
_ISO_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z", re.ASCII)
_REPARSE_POINT = 0x400

_ACTIVE_PATHS: set[str] = set()
_ACTIVE_PATHS_LOCK = threading.Lock()


class SettingsStoreError(RuntimeError):
    """A fixed-code store failure that carries no path or setting values."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class _DuplicateKey(Exception):
    pass


class _InvalidConstant(Exception):
    pass


def _reject_constant(_value: str):
    raise _InvalidConstant()


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateKey()
        result[key] = value
    return result


def _is_uint(value: object, maximum: int) -> bool:
    return type(value) is int and 0 <= value <= maximum


def _is_reparse(st: os.stat_result) -> bool:
    return stat.S_ISLNK(st.st_mode) or bool(
        getattr(st, "st_file_attributes", 0) & _REPARSE_POINT
    )


def _canonical_path(path: object) -> Path:
    try:
        raw = os.fspath(path)
    except (TypeError, ValueError, OSError):
        raise SettingsStoreError("settings-store-path-invalid") from None
    if (
        type(raw) is not str
        or not raw
        or "\x00" in raw
        or not os.path.isabs(raw)
        or os.path.normpath(raw) != raw
        or Path(raw).suffix != ".json"
    ):
        raise SettingsStoreError("settings-store-path-invalid")
    if os.name == "nt" and raw.startswith(("\\\\?\\", "\\\\.\\")):
        raise SettingsStoreError("settings-store-path-invalid")
    return Path(raw)


def _copy_binding(binding: object) -> dict[str, str]:
    if type(binding) is not dict or set(binding) != _BINDING_KEYS:
        raise SettingsStoreError("settings-store-binding-invalid")
    result = {}
    for key in _BINDING_KEYS:
        value = binding[key]
        if type(value) is not str or _HASH_RE.fullmatch(value) is None:
            raise SettingsStoreError("settings-store-binding-invalid")
        result[key] = value
    return result


def _copy_allowed_skins(allowed_skins: object) -> dict[int, set[int]]:
    if type(allowed_skins) is not dict:
        raise SettingsStoreError("settings-store-ownership-invalid")
    result: dict[int, set[int]] = {}
    for hero_id, skin_ids in allowed_skins.items():
        if (
            type(hero_id) is not int
            or not 1 <= hero_id <= _UINT32_MAX
            or type(skin_ids) is not set
            or any(
                type(skin_id) is not int
                or not 1 <= skin_id <= _UINT32_MAX
                for skin_id in skin_ids
            )
        ):
            raise SettingsStoreError("settings-store-ownership-invalid")
        result[hero_id] = set(skin_ids)
    return result


def _copy_allowed_scenes(allowed_scenes: object) -> set[int]:
    if type(allowed_scenes) is not set or any(
        type(scene_id) is not int or not 1 <= scene_id <= _UINT32_MAX
        for scene_id in allowed_scenes
    ):
        raise SettingsStoreError("settings-store-ownership-invalid")
    return set(allowed_scenes)


def _copy_allowed_bgm(allowed_bgm: object) -> set[int]:
    if type(allowed_bgm) is not set or any(
        type(bgm_id) is not int or not 1 <= bgm_id <= _UINT32_MAX
        for bgm_id in allowed_bgm
    ):
        raise SettingsStoreError("settings-store-ownership-invalid")
    return set(allowed_bgm)


def _copy_allowed_archive_texts(
    allowed_archive_texts: object,
) -> dict[int, set[int]]:
    if allowed_archive_texts is None:
        return {}
    if type(allowed_archive_texts) is not dict:
        raise SettingsStoreError("settings-store-ownership-invalid")
    result: dict[int, set[int]] = {}
    for archive_id, slots in allowed_archive_texts.items():
        if (
            type(archive_id) is not int
            or not 1 <= archive_id <= _UINT32_MAX
            or type(slots) is not set
            or any(type(slot) is not int or not 1 <= slot <= 5 for slot in slots)
        ):
            raise SettingsStoreError("settings-store-ownership-invalid")
        result[archive_id] = set(slots)
    return result


def _copy_allowed_mail_ids(allowed_mail_ids: object) -> set[int]:
    if allowed_mail_ids is None:
        return set()
    if type(allowed_mail_ids) is not set or any(
        type(mail_id) is not int or not 1 <= mail_id <= _UINT64_MAX
        for mail_id in allowed_mail_ids
    ):
        raise SettingsStoreError("settings-store-ownership-invalid")
    return set(allowed_mail_ids)


def _copy_allowed_ids(value: object) -> set[int]:
    if value is None:
        return set()
    if type(value) is not set or any(
        type(item) is not int or not 1 <= item <= _UINT32_MAX for item in value
    ):
        raise SettingsStoreError("settings-store-ownership-invalid")
    return set(value)


def _validate_daily_sign_day(value: object) -> str:
    if type(value) is not str or _ISO_DATE_RE.fullmatch(value) is None:
        raise SettingsStoreError("settings-store-daily-sign-invalid")
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise SettingsStoreError("settings-store-daily-sign-invalid") from None
    if parsed.isoformat() != value:
        raise SettingsStoreError("settings-store-daily-sign-invalid")
    return value


def _copy_allowed_relation_groups(value: object) -> dict[int, set[int]]:
    if value is None:
        return {}
    if type(value) is not dict:
        raise SettingsStoreError("settings-store-ownership-invalid")
    result = {}
    for node_id, groups in value.items():
        if (
            type(node_id) is not int
            or not 1 <= node_id <= _UINT32_MAX
            or type(groups) is not set
            or any(type(group) is not int or not 1 <= group <= _UINT32_MAX for group in groups)
        ):
            raise SettingsStoreError("settings-store-ownership-invalid")
        result[node_id] = set(groups)
    return result


def _copy_allowed_role_targets(value: object) -> dict[str, set[int]]:
    if value is None:
        return {}
    if type(value) is not dict:
        raise SettingsStoreError("settings-store-ownership-invalid")
    result: dict[str, set[int]] = {}
    from v5_server.business.h07_gear_rpc import module_for_kind
    for kind, target_ids in value.items():
        if (
            type(kind) is not str
            or (kind not in _ROLE_TRANSACTION_KINDS and module_for_kind(kind) is None)
            or type(target_ids) is not set
            or any(
                type(target_id) is not int
                or not 1 <= target_id <= (_UINT64_MAX if kind in {
                    "mail_attachment_claim", "mail_delete", "servant_lock", "servant_refine",
                    "chapter_map_move"} else _UINT32_MAX)
                for target_id in target_ids
            )
        ):
            raise SettingsStoreError("settings-store-ownership-invalid")
        result[kind] = set(target_ids)
    return result


def _copy_initial_ids(value: object, allowed: set[int]) -> set[int]:
    if value is None:
        return set()
    if type(value) is not set or any(
        type(item) is not int or not 1 <= item <= _UINT64_MAX or item not in allowed
        for item in value
    ):
        raise SettingsStoreError("settings-store-ownership-invalid")
    return set(value)


def _lstat(path: Path, *, allow_missing: bool) -> os.stat_result | None:
    try:
        return os.lstat(path)
    except FileNotFoundError:
        if allow_missing:
            return None
        raise SettingsStoreError("settings-store-path-invalid") from None
    except OSError:
        raise SettingsStoreError("settings-store-io-error") from None


def _check_parent(path: Path) -> None:
    parts = path.parent.parts
    if not parts:
        raise SettingsStoreError("settings-store-parent-invalid")
    current = Path(parts[0])
    for index in range(len(parts)):
        if index:
            current /= parts[index]
        st = _lstat(current, allow_missing=False)
        if st is None or _is_reparse(st):
            raise SettingsStoreError("settings-store-reparse-point")
        if not stat.S_ISDIR(st.st_mode):
            raise SettingsStoreError("settings-store-parent-invalid")
    if os.name != "nt" and stat.S_IMODE(st.st_mode) & 0o077:
        raise SettingsStoreError("settings-store-parent-not-private")


def _check_leaf(path: Path, *, allow_missing: bool) -> bool:
    st = _lstat(path, allow_missing=allow_missing)
    if st is None:
        return False
    if _is_reparse(st):
        raise SettingsStoreError("settings-store-reparse-point")
    if not stat.S_ISREG(st.st_mode):
        raise SettingsStoreError("settings-store-path-invalid")
    return True


def _read_json(raw: bytes) -> object:
    try:
        return json.loads(
            raw.decode("utf-8", errors="strict"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
    except (
        UnicodeError,
        json.JSONDecodeError,
        _DuplicateKey,
        _InvalidConstant,
        RecursionError,
        ValueError,
        OverflowError,
    ):
        raise SettingsStoreError("settings-store-state-invalid") from None


def _validate_stored_binding(
    stored_binding: object, binding: dict[str, str]
) -> None:
    if (
        type(stored_binding) is not dict
        or set(stored_binding) != _BINDING_KEYS
        or any(
            type(stored_binding[key]) is not str
            or _HASH_RE.fullmatch(stored_binding[key]) is None
            for key in _BINDING_KEYS
        )
    ):
        raise SettingsStoreError("settings-store-state-invalid")
    if stored_binding != binding:
        raise SettingsStoreError("settings-store-binding-mismatch")


def _validate_skins(
    skins: object, allowed_skins: dict[int, set[int]]
) -> dict[str, int]:
    if type(skins) is not dict:
        raise SettingsStoreError("settings-store-state-invalid")
    normalized = {}
    for hero_key, skin_id in skins.items():
        if (
            type(hero_key) is not str
            or _HERO_ID_RE.fullmatch(hero_key) is None
            or len(hero_key) > 10
            or type(skin_id) is not int
            or not 0 <= skin_id <= _UINT32_MAX
        ):
            raise SettingsStoreError("settings-store-state-invalid")
        hero_id = int(hero_key)
        if str(hero_id) != hero_key or hero_id not in allowed_skins:
            raise SettingsStoreError("settings-store-value-not-owned")
        if skin_id != 0 and skin_id not in allowed_skins[hero_id]:
            raise SettingsStoreError("settings-store-value-not-owned")
        normalized[hero_key] = skin_id
    return normalized


def _validate_common_values(
    state: dict,
    *,
    binding: dict[str, str],
    allowed_skins: dict[int, set[int]],
    allowed_scenes: set[int],
    allowed_bgm: set[int],
) -> tuple[int, dict[str, int], int | None, int | None]:
    _validate_stored_binding(state["binding"], binding)
    revision = state["revision"]
    if not _is_uint(revision, _UINT64_MAX):
        raise SettingsStoreError("settings-store-state-invalid")
    skins = _validate_skins(state["skins"], allowed_skins)
    scene = state["scene"]
    bgm = state["bgm"]
    if scene is not None and (
        type(scene) is not int
        or not 1 <= scene <= _UINT32_MAX
        or scene not in allowed_scenes
    ):
        raise SettingsStoreError("settings-store-value-not-owned")
    if bgm is not None and (
        type(bgm) is not int
        or not 1 <= bgm <= _UINT32_MAX
        or bgm not in allowed_bgm
    ):
        raise SettingsStoreError("settings-store-value-not-owned")
    return revision, skins, scene, bgm


def _validate_v1_state(
    state: object,
    *,
    binding: dict[str, str],
    allowed_skins: dict[int, set[int]],
    allowed_scenes: set[int],
    allowed_bgm: set[int],
) -> dict:
    required = {"format_version", "binding", "revision", "skins", "scene", "bgm"}
    if type(state) is not dict or set(state) != required:
        raise SettingsStoreError("settings-store-state-invalid")
    if type(state["format_version"]) is not int or state["format_version"] != 1:
        raise SettingsStoreError("settings-store-state-invalid")
    revision, normalized_skins, scene, bgm = _validate_common_values(
        state,
        binding=binding,
        allowed_skins=allowed_skins,
        allowed_scenes=allowed_scenes,
        allowed_bgm=allowed_bgm,
    )
    return {
        "format_version": 1,
        "binding": dict(binding),
        "revision": revision,
        "skins": normalized_skins,
        "scene": scene,
        "bgm": bgm,
    }


def _validate_v2_state(
    state: object,
    *,
    binding: dict[str, str],
    allowed_skins: dict[int, set[int]],
    allowed_scenes: set[int],
    allowed_bgm: set[int],
    allowed_archive_texts: dict[int, set[int]],
) -> dict:
    required = {
        "format_version",
        "binding",
        "revision",
        "skins",
        "battle_skins",
        "poster",
        "scene",
        "bgm",
        "archive_text_reads",
    }
    if type(state) is not dict or set(state) != required:
        raise SettingsStoreError("settings-store-state-invalid")
    if type(state["format_version"]) is not int or state["format_version"] != 2:
        raise SettingsStoreError("settings-store-state-invalid")
    revision, skins, scene, bgm = _validate_common_values(
        state,
        binding=binding,
        allowed_skins=allowed_skins,
        allowed_scenes=allowed_scenes,
        allowed_bgm=allowed_bgm,
    )
    battle_skins = _validate_skins(state["battle_skins"], allowed_skins)
    poster = state["poster"]
    if poster is not None and (
        type(poster) is not int
        or not 1 <= poster <= _UINT32_MAX
        or poster not in allowed_skins
    ):
        raise SettingsStoreError("settings-store-value-not-owned")
    archive_text_reads = state["archive_text_reads"]
    if type(archive_text_reads) is not dict:
        raise SettingsStoreError("settings-store-state-invalid")
    normalized_reads = {}
    for archive_key, slots in archive_text_reads.items():
        if (
            type(archive_key) is not str
            or _HERO_ID_RE.fullmatch(archive_key) is None
            or len(archive_key) > 10
            or str(int(archive_key)) != archive_key
            or type(slots) is not list
            or not slots
            or any(type(slot) is not int or not 1 <= slot <= 5 for slot in slots)
            or slots != sorted(set(slots))
        ):
            raise SettingsStoreError("settings-store-state-invalid")
        archive_id = int(archive_key)
        if archive_id not in allowed_archive_texts or not set(slots).issubset(
            allowed_archive_texts[archive_id]
        ):
            raise SettingsStoreError("settings-store-value-not-owned")
        normalized_reads[archive_key] = list(slots)
    return {
        "format_version": 2,
        "binding": dict(binding),
        "revision": revision,
        "skins": skins,
        "battle_skins": battle_skins,
        "poster": poster,
        "scene": scene,
        "bgm": bgm,
        "archive_text_reads": normalized_reads,
    }


def _validate_v3_state(
    state: object,
    *,
    binding: dict[str, str],
    allowed_skins: dict[int, set[int]],
    allowed_scenes: set[int],
    allowed_bgm: set[int],
    allowed_archive_texts: dict[int, set[int]],
    allowed_mail_ids: set[int],
) -> dict:
    required = {
        "format_version", "binding", "revision", "skins", "battle_skins",
        "poster", "scene", "bgm", "archive_text_reads", "favorite_overrides",
        "mail_reads", "mail_collection",
    }
    if type(state) is not dict or set(state) != required:
        raise SettingsStoreError("settings-store-state-invalid")
    if type(state["format_version"]) is not int or state["format_version"] != 3:
        raise SettingsStoreError("settings-store-state-invalid")

    # Reuse the exact v2 validation for every pre-existing field.
    v2_state = {key: state[key] for key in required - {"favorite_overrides", "mail_reads", "mail_collection"}}
    v2_state["format_version"] = 2
    normalized = _validate_v2_state(
        v2_state,
        binding=binding,
        allowed_skins=allowed_skins,
        allowed_scenes=allowed_scenes,
        allowed_bgm=allowed_bgm,
        allowed_archive_texts=allowed_archive_texts,
    )

    favorite_overrides = state["favorite_overrides"]
    if type(favorite_overrides) is not dict:
        raise SettingsStoreError("settings-store-state-invalid")
    normalized_favorites = {}
    for hero_key, enabled in favorite_overrides.items():
        if (
            type(hero_key) is not str
            or _HERO_ID_RE.fullmatch(hero_key) is None
            or len(hero_key) > 10
            or str(int(hero_key)) != hero_key
            or type(enabled) is not bool
        ):
            raise SettingsStoreError("settings-store-state-invalid")
        if int(hero_key) not in allowed_skins:
            raise SettingsStoreError("settings-store-value-not-owned")
        normalized_favorites[hero_key] = enabled

    mail_reads = state["mail_reads"]
    if (
        type(mail_reads) is not list
        or any(type(mail_id) is not int or not 1 <= mail_id <= _UINT64_MAX for mail_id in mail_reads)
        or mail_reads != sorted(set(mail_reads))
    ):
        raise SettingsStoreError("settings-store-state-invalid")
    if not set(mail_reads).issubset(allowed_mail_ids):
        raise SettingsStoreError("settings-store-value-not-owned")

    mail_collection = state["mail_collection"]
    if type(mail_collection) is not dict:
        raise SettingsStoreError("settings-store-state-invalid")
    normalized_collection = {}
    for mail_key, record in mail_collection.items():
        if (
            type(mail_key) is not str
            or _MAIL_ID_RE.fullmatch(mail_key) is None
            or len(mail_key) > 20
            or str(int(mail_key)) != mail_key
            or type(record) is not dict
            or set(record) != {"collected", "collect_date"}
            or type(record["collected"]) is not bool
            or not _is_uint(record["collect_date"], _UINT32_MAX)
            or (record["collected"] and record["collect_date"] == 0)
            or (not record["collected"] and record["collect_date"] != 0)
        ):
            raise SettingsStoreError("settings-store-state-invalid")
        mail_id = int(mail_key)
        if mail_id > _UINT64_MAX:
            raise SettingsStoreError("settings-store-state-invalid")
        if mail_id not in allowed_mail_ids:
            raise SettingsStoreError("settings-store-value-not-owned")
        normalized_collection[mail_key] = {
            "collected": record["collected"],
            "collect_date": record["collect_date"],
        }

    normalized.update(
        {
            "format_version": 3,
            "favorite_overrides": normalized_favorites,
            "mail_reads": list(mail_reads),
            "mail_collection": normalized_collection,
        }
    )
    return normalized


def _validate_v4_state(
    state: object,
    *,
    binding: dict[str, str],
    allowed_skins: dict[int, set[int]],
    allowed_scenes: set[int],
    allowed_bgm: set[int],
    allowed_archive_texts: dict[int, set[int]],
    allowed_mail_ids: set[int],
    allowed_stories: set[int],
    allowed_trust_heroes: set[int],
    allowed_trust_moods: set[int],
    allowed_relation_groups: dict[int, set[int]],
) -> dict:
    required = {
        "format_version",
        "binding",
        "revision",
        "skins",
        "battle_skins",
        "poster",
        "scene",
        "bgm",
        "archive_text_reads",
        "favorite_overrides",
        "mail_reads",
        "mail_collection",
        "story_completions",
        "trust_unlocks",
        "relation_unlocks",
    }
    if type(state) is not dict or set(state) != required:
        raise SettingsStoreError("settings-store-state-invalid")
    if type(state["format_version"]) is not int or state["format_version"] != 4:
        raise SettingsStoreError("settings-store-state-invalid")

    v3_fields = {"story_completions", "trust_unlocks", "relation_unlocks"}
    v3_state = {key: state[key] for key in required - v3_fields}
    v3_state["format_version"] = 3
    normalized = _validate_v3_state(
        v3_state,
        binding=binding,
        allowed_skins=allowed_skins,
        allowed_scenes=allowed_scenes,
        allowed_bgm=allowed_bgm,
        allowed_archive_texts=allowed_archive_texts,
        allowed_mail_ids=allowed_mail_ids,
    )

    story_completions = state["story_completions"]
    if (
        type(story_completions) is not list
        or any(
            type(story_id) is not int or not 1 <= story_id <= _UINT32_MAX
            for story_id in story_completions
        )
        or story_completions != sorted(set(story_completions))
    ):
        raise SettingsStoreError("settings-store-state-invalid")
    if not set(story_completions).issubset(allowed_stories):
        raise SettingsStoreError("settings-store-value-not-owned")

    trust_unlocks = state["trust_unlocks"]
    if type(trust_unlocks) is not dict:
        raise SettingsStoreError("settings-store-state-invalid")
    normalized_trust = {}
    for hero_key, mood in trust_unlocks.items():
        if (
            type(hero_key) is not str
            or _HERO_ID_RE.fullmatch(hero_key) is None
            or len(hero_key) > 10
            or str(int(hero_key)) != hero_key
            or type(mood) is not int
            or not 1 <= mood <= _UINT32_MAX
        ):
            raise SettingsStoreError("settings-store-state-invalid")
        hero_id = int(hero_key)
        if hero_id > _UINT32_MAX:
            raise SettingsStoreError("settings-store-state-invalid")
        if hero_id not in allowed_trust_heroes or mood not in allowed_trust_moods:
            raise SettingsStoreError("settings-store-value-not-owned")
        normalized_trust[hero_key] = mood

    relation_unlocks = state["relation_unlocks"]
    if type(relation_unlocks) is not dict:
        raise SettingsStoreError("settings-store-state-invalid")
    normalized_relation = {}
    for node_key, groups in relation_unlocks.items():
        if (
            type(node_key) is not str
            or _HERO_ID_RE.fullmatch(node_key) is None
            or len(node_key) > 10
            or str(int(node_key)) != node_key
            or type(groups) is not list
            or any(
                type(group) is not int or not 1 <= group <= _UINT32_MAX
                for group in groups
            )
            or groups != sorted(set(groups))
        ):
            raise SettingsStoreError("settings-store-state-invalid")
        node_id = int(node_key)
        if node_id > _UINT32_MAX:
            raise SettingsStoreError("settings-store-state-invalid")
        if (
            node_id not in allowed_relation_groups
            or not set(groups).issubset(allowed_relation_groups[node_id])
        ):
            raise SettingsStoreError("settings-store-value-not-owned")
        normalized_relation[node_key] = list(groups)

    normalized.update(
        {
            "format_version": 4,
            "story_completions": list(story_completions),
            "trust_unlocks": normalized_trust,
            "relation_unlocks": normalized_relation,
        }
    )
    return normalized


def _validate_v5_state(
    state: object,
    *,
    binding: dict[str, str],
    allowed_skins: dict[int, set[int]],
    allowed_scenes: set[int],
    allowed_bgm: set[int],
    allowed_archive_texts: dict[int, set[int]],
    allowed_mail_ids: set[int],
    allowed_stories: set[int],
    allowed_trust_heroes: set[int],
    allowed_trust_moods: set[int],
    allowed_relation_groups: dict[int, set[int]],
    allowed_daily_sign_reward_ids: set[int],
) -> dict:
    required = {
        "format_version",
        "binding",
        "revision",
        "skins",
        "battle_skins",
        "poster",
        "scene",
        "bgm",
        "archive_text_reads",
        "favorite_overrides",
        "mail_reads",
        "mail_collection",
        "story_completions",
        "trust_unlocks",
        "relation_unlocks",
        "daily_sign_claims",
    }
    if type(state) is not dict or set(state) != required:
        raise SettingsStoreError("settings-store-state-invalid")
    if type(state["format_version"]) is not int or state["format_version"] != 5:
        raise SettingsStoreError("settings-store-state-invalid")

    v4_state = {key: value for key, value in state.items() if key != "daily_sign_claims"}
    v4_state["format_version"] = 4
    normalized = _validate_v4_state(
        v4_state,
        binding=binding,
        allowed_skins=allowed_skins,
        allowed_scenes=allowed_scenes,
        allowed_bgm=allowed_bgm,
        allowed_archive_texts=allowed_archive_texts,
        allowed_mail_ids=allowed_mail_ids,
        allowed_stories=allowed_stories,
        allowed_trust_heroes=allowed_trust_heroes,
        allowed_trust_moods=allowed_trust_moods,
        allowed_relation_groups=allowed_relation_groups,
    )

    claims = state["daily_sign_claims"]
    if type(claims) is not list or len(claims) > _MAX_DAILY_SIGN_CLAIMS:
        raise SettingsStoreError("settings-store-state-invalid")
    normalized_claims = []
    previous_day = None
    for claim in claims:
        if type(claim) is not dict or set(claim) != {"day", "reward_id", "reward_num"}:
            raise SettingsStoreError("settings-store-state-invalid")
        try:
            day = _validate_daily_sign_day(claim["day"])
        except SettingsStoreError:
            raise SettingsStoreError("settings-store-state-invalid") from None
        reward_id = claim["reward_id"]
        reward_num = claim["reward_num"]
        if (
            not _is_uint(reward_id, _UINT32_MAX)
            or reward_id == 0
            or not _is_uint(reward_num, _UINT32_MAX)
            or reward_num == 0
        ):
            raise SettingsStoreError("settings-store-state-invalid")
        if reward_id not in allowed_daily_sign_reward_ids:
            raise SettingsStoreError("settings-store-value-not-owned")
        if previous_day is not None and day <= previous_day:
            raise SettingsStoreError("settings-store-state-invalid")
        normalized_claims.append(
            {"day": day, "reward_id": reward_id, "reward_num": reward_num}
        )
        previous_day = day

    normalized["format_version"] = 5
    normalized["daily_sign_claims"] = normalized_claims
    return normalized


def _validate_continuous_reward_claims(
    claims: object,
    *,
    reward_fields: tuple[str, ...],
    allowed_reward_ids: set[int],
) -> list[dict]:
    if type(claims) is not list or len(claims) > _MAX_CONTINUOUS_REWARD_CLAIMS:
        raise SettingsStoreError("settings-store-state-invalid")
    expected_fields = {"day", *reward_fields}
    normalized = []
    previous_day = None
    for claim in claims:
        if type(claim) is not dict or set(claim) != expected_fields:
            raise SettingsStoreError("settings-store-state-invalid")
        try:
            day = _validate_daily_sign_day(claim["day"])
        except SettingsStoreError:
            raise SettingsStoreError("settings-store-state-invalid") from None
        if previous_day is not None and day <= previous_day:
            raise SettingsStoreError("settings-store-state-invalid")
        for field in reward_fields:
            value = claim[field]
            if not _is_uint(value, _UINT32_MAX) or value == 0:
                raise SettingsStoreError("settings-store-state-invalid")
        if claim["reward_id"] not in allowed_reward_ids:
            raise SettingsStoreError("settings-store-value-not-owned")
        normalized_claim = {"day": day}
        for field in reward_fields:
            normalized_claim[field] = claim[field]
        normalized.append(normalized_claim)
        previous_day = day
    return normalized


def _validate_v6_state(
    state: object,
    *,
    binding: dict[str, str],
    allowed_skins: dict[int, set[int]],
    allowed_scenes: set[int],
    allowed_bgm: set[int],
    allowed_archive_texts: dict[int, set[int]],
    allowed_mail_ids: set[int],
    allowed_stories: set[int],
    allowed_trust_heroes: set[int],
    allowed_trust_moods: set[int],
    allowed_relation_groups: dict[int, set[int]],
    allowed_daily_sign_reward_ids: set[int],
    allowed_seven_day_reward_ids: set[int],
    allowed_month_card_reward_ids: set[int],
) -> dict:
    continuous_fields = {"seven_day_sign_claims", "monthly_card_claims"}
    if type(state) is not dict or set(state) != {
        "format_version",
        "binding",
        "revision",
        "skins",
        "battle_skins",
        "poster",
        "scene",
        "bgm",
        "archive_text_reads",
        "favorite_overrides",
        "mail_reads",
        "mail_collection",
        "story_completions",
        "trust_unlocks",
        "relation_unlocks",
        "daily_sign_claims",
        *continuous_fields,
    }:
        raise SettingsStoreError("settings-store-state-invalid")
    if type(state["format_version"]) is not int or state["format_version"] != 6:
        raise SettingsStoreError("settings-store-state-invalid")

    v5_state = {key: value for key, value in state.items() if key not in continuous_fields}
    v5_state["format_version"] = 5
    normalized = _validate_v5_state(
        v5_state,
        binding=binding,
        allowed_skins=allowed_skins,
        allowed_scenes=allowed_scenes,
        allowed_bgm=allowed_bgm,
        allowed_archive_texts=allowed_archive_texts,
        allowed_mail_ids=allowed_mail_ids,
        allowed_stories=allowed_stories,
        allowed_trust_heroes=allowed_trust_heroes,
        allowed_trust_moods=allowed_trust_moods,
        allowed_relation_groups=allowed_relation_groups,
        allowed_daily_sign_reward_ids=allowed_daily_sign_reward_ids,
    )
    normalized["format_version"] = 6
    normalized["seven_day_sign_claims"] = _validate_continuous_reward_claims(
        state["seven_day_sign_claims"],
        reward_fields=("activity_id", "reward_id", "reward_num"),
        allowed_reward_ids=allowed_seven_day_reward_ids,
    )
    normalized["monthly_card_claims"] = _validate_continuous_reward_claims(
        state["monthly_card_claims"],
        reward_fields=("reward_id", "reward_num"),
        allowed_reward_ids=allowed_month_card_reward_ids,
    )
    return normalized


def _normalize_role_transaction(
    transaction: object,
    *,
    allowed_role_targets: dict[str, set[int]],
    allowed_role_item_ids: set[int],
    invalid_code: str,
) -> dict:
    if type(transaction) is not dict:
        raise SettingsStoreError(invalid_code)
    if transaction.get('kind') == 'local_product_order':
        from v5_server.business.h09_local_orders import validate_transaction
        try:
            return validate_transaction(transaction)
        except (TypeError, ValueError):
            raise SettingsStoreError(invalid_code) from None
    if transaction.get('kind') in {'passport_period_adopt', 'passport_period_rollover',
                                   'passport_period_free_track'}:
        from v5_server.business.h07_passport import weekly_period_start
        kind = transaction['kind']
        request = transaction.get('request')
        fields = {'period_start', 'premium_until'} if kind == 'passport_period_adopt' else {'period_start'}
        timestamp = transaction.get('timestamp')
        if (set(transaction) != {'kind', 'target_id', 'items', 'timestamp', 'request'}
                or type(transaction.get('target_id')) is not int or transaction['target_id'] != 1
                or transaction.get('items') != [] or type(request) is not dict or set(request) != fields
                or not _is_uint(timestamp, _UINT32_MAX) or timestamp == 0
                or type(request.get('period_start')) is not int
                or request['period_start'] != weekly_period_start(timestamp)
                or (kind == 'passport_period_adopt' and not _is_uint(request['premium_until'], _UINT32_MAX))):
            raise SettingsStoreError(invalid_code)
        if 1 not in allowed_role_targets.get(kind, set()):
            raise SettingsStoreError('settings-store-value-not-owned')
        return copy.deepcopy(transaction)
    if transaction.get('kind') == 'newbie_task_observation':
        from .h09_newbie_v3_events import validate_user_observation
        try:
            validate_user_observation(transaction)
        except ValueError:
            raise SettingsStoreError(invalid_code) from None
        if 3 not in allowed_role_targets.get('newbie_task_observation', set()):
            raise SettingsStoreError('settings-store-value-not-owned')
        return copy.deepcopy(transaction)
    if transaction.get('kind') in ('timed_material_grant','timed_material_spend'):
        from v5_server.business import h08_item_use
        try:
            h08_item_use.validate_intent(transaction)
        except ValueError:
            raise SettingsStoreError(invalid_code) from None
        if transaction['target_id'] not in allowed_role_targets.get(transaction['kind'], set()):
            raise SettingsStoreError('settings-store-value-not-owned')
        return copy.deepcopy(transaction)
    if transaction.get('kind') == 'mainline_instance_reward':
        from v5_server.business.h08_item_grants import validate_mainline_instance_transaction
        try:
            validate_mainline_instance_transaction(transaction)
        except ValueError:
            raise SettingsStoreError(invalid_code) from None
        if transaction['target_id'] not in allowed_role_targets.get('chapter_mainline_clear', set()):
            raise SettingsStoreError('settings-store-value-not-owned')
        return copy.deepcopy(transaction)
    if transaction.get('kind') == 'hero_proficiency':
        from v5_server.business.h07_role_transactions import validate_proficiency_transaction
        try:
            validate_proficiency_transaction(transaction)
        except ValueError:
            raise SettingsStoreError(invalid_code) from None
        battle_kind = transaction['request']['battle_kind']
        if transaction['target_id'] not in allowed_role_targets.get(battle_kind, set()):
            raise SettingsStoreError('settings-store-value-not-owned')
        return copy.deepcopy(transaction)
    if transaction.get('kind') == 'task_provider_reward':
        from v5_server.business.h08_item_grants import validate_task_provider_transaction
        try:
            validate_task_provider_transaction(transaction)
        except ValueError:
            raise SettingsStoreError(invalid_code) from None
        if transaction['target_id'] not in allowed_role_targets.get('task_provider_reward', set()):
            raise SettingsStoreError('settings-store-value-not-owned')
        return copy.deepcopy(transaction)
    if transaction.get("kind") == "task_instance_reward":
        from v5_server.business.h08_item_grants import validate_task_instance_transaction
        try:
            validate_task_instance_transaction(transaction)
        except ValueError:
            raise SettingsStoreError(invalid_code) from None
        if transaction["target_id"] not in allowed_role_targets.get("task_instance_reward", set()):
            raise SettingsStoreError("settings-store-value-not-owned")
        return copy.deepcopy(transaction)
    if transaction.get("kind") == "task_reward":
        from v5_server.business.h08_item_grants import task_instance_rewards, task_provider_rewards
        try:
            if task_instance_rewards(transaction.get("target_id")) or task_provider_rewards(transaction.get("target_id")):
                raise SettingsStoreError(invalid_code)
        except ValueError:
            raise SettingsStoreError(invalid_code) from None
    from v5_server.business.h07_gear_rpc import module_for_kind, validate_transaction
    gear_module = module_for_kind(transaction.get("kind"))
    if gear_module is not None:
        try:
            validate_transaction(transaction)
        except ValueError:
            raise SettingsStoreError(invalid_code) from None
        if transaction["target_id"] not in allowed_role_targets.get(transaction["kind"], set()):
            raise SettingsStoreError("settings-store-value-not-owned")
        return copy.deepcopy(transaction)
    if transaction.get("kind") == "fixed_shop_purchase":
        from v5_server.business.h07_station_shop import _validate_transaction
        try:
            normalized = _validate_transaction(transaction)
        except ValueError:
            raise SettingsStoreError(invalid_code) from None
        if normalized["target_id"] not in allowed_role_targets.get(
                "fixed_shop_purchase", set()):
            raise SettingsStoreError("settings-store-value-not-owned")
        return copy.deepcopy(normalized)
    fields = {"kind", "target_id", "items", "timestamp"}
    if transaction.get("kind") == "hero_one_key":
        fields |= {"level", "break_list"}
    elif transaction.get("kind") == "weapon_one_key":
        fields |= {"level", "breakthrough_times"}
    elif (transaction.get("kind") == "task_reward"
          and type(transaction.get("target_id")) is int):
        from .h09_draw_regression_tasks import TASK_IDS
        if transaction["target_id"] in TASK_IDS and "request" in transaction:
            fields.add("request")
            request = transaction["request"]
            timestamp = transaction.get("timestamp")
            window_end = request.get("window_end") if type(request) is dict else None
            from .h08_return_rewards_rules import TRIGGER_TIME_DAYS
            duration = TRIGGER_TIME_DAYS[2] * 86400
            if (type(request) is not dict or set(request) != {"window_end"}
                    or not _is_uint(window_end, _UINT32_MAX) or window_end == 0
                    or not _is_uint(timestamp, _UINT32_MAX) or timestamp == 0
                    or not window_end - duration <= timestamp < window_end):
                raise SettingsStoreError(invalid_code)
    if set(transaction) != fields:
        raise SettingsStoreError(invalid_code)
    kind = transaction["kind"]
    target_id = transaction["target_id"]
    timestamp = transaction["timestamp"]
    items = transaction["items"]
    if type(kind) is not str or kind not in _ROLE_TRANSACTION_KINDS:
        raise SettingsStoreError(invalid_code)
    if not _is_uint(target_id, _UINT64_MAX if kind in {"mail_attachment_claim", "mail_delete"} else _UINT32_MAX) or target_id == 0:
        raise SettingsStoreError(invalid_code)
    if target_id not in allowed_role_targets.get(kind, set()):
        raise SettingsStoreError("settings-store-value-not-owned")
    if not _is_uint(timestamp, _UINT32_MAX) or timestamp == 0:
        raise SettingsStoreError(invalid_code)
    if type(items) is not list or len(items) > _MAX_ROLE_TRANSACTION_ITEMS:
        raise SettingsStoreError(invalid_code)

    normalized_items = []
    previous_item_id = 0
    for item in items:
        if type(item) is not dict or set(item) != {"id", "num"}:
            raise SettingsStoreError(invalid_code)
        item_id = item["id"]
        item_num = item["num"]
        if (
            not _is_uint(item_id, _UINT32_MAX)
            or item_id == 0
            or not _is_uint(item_num, _UINT32_MAX)
            or item_num == 0
            or item_id <= previous_item_id
        ):
            raise SettingsStoreError(invalid_code)
        if kind not in {"hero_skill", "hero_attribute", "passport_level_buy", "passport_reward", "passport_level_buy_v2", "passport_reward_v2"} and item_id not in allowed_role_item_ids:
            raise SettingsStoreError("settings-store-value-not-owned")
        normalized_items.append({"id": item_id, "num": item_num})
        previous_item_id = item_id

    required_items = {
        "favor_gift", "trust_gift", "stamina_item", "station_shop_purchase",
        "general_shop_purchase", "hero_exp", "weapon_exp", "hero_one_key",
        "weapon_one_key", "hero_skill", "hero_attribute", "passport_level_buy", "passport_level_buy_v2",
    }
    optional_items = {"passport_reward", "passport_reward_v2"}
    if (kind in required_items and not normalized_items) or (
        kind not in required_items | optional_items and normalized_items
    ):
        raise SettingsStoreError(invalid_code)
    if kind == "stamina_item" and (
        len(normalized_items) != 1
        or normalized_items[0]["id"] != target_id
        or normalized_items[0]["num"] > 999
    ):
        raise SettingsStoreError(invalid_code)
    if kind in {"station_shop_purchase", "general_shop_purchase"}:
        # The item num is a purchase quantity, not a caller-selected reward.
        # Runtime replay derives the price and reward from the pinned SKU rule.
        from v5_server.business.h07_station_shop import GENERAL_SHOP_RULES, SHOP_RULES
        rules = SHOP_RULES if kind == "station_shop_purchase" else GENERAL_SHOP_RULES
        rule = rules.get(target_id)
        if (rule is None or len(normalized_items) != 1
                or normalized_items[0]["id"] != rule["reward_id"]
                or normalized_items[0]["num"] > 999):
            raise SettingsStoreError(invalid_code)
    if kind in {"hero_break", "weapon_break", "hero_skill", "hero_attribute", "hero_exp", "weapon_exp", "hero_one_key", "weapon_one_key", "hero_star"}:
        from v5_server.business.h07_character_growth import validate_intent_shape
        if not validate_intent_shape(transaction):
            raise SettingsStoreError(invalid_code)
    if kind == "weak_guide_finish":
        from v5_server.business.h07_client_guides import validate_guide_transaction
        try:
            validate_guide_transaction(transaction)
        except ValueError:
            raise SettingsStoreError(invalid_code) from None
    if kind in {"passport_level_buy", "passport_level_buy_v2"} and (
            target_id != 1 or len(normalized_items) != 1
            or normalized_items[0]["id"] != 14 or normalized_items[0]["num"] > 70):
        raise SettingsStoreError(invalid_code)
    if kind in {"passport_reward", "passport_reward_v2"} and (
            not 33001 <= target_id <= 33070
            or normalized_items not in ([], [{"id": 1, "num": 1}])):
        raise SettingsStoreError(invalid_code)
    normalized = {
        "kind": kind,
        "target_id": target_id,
        "items": normalized_items,
        "timestamp": timestamp,
    }
    if kind == "hero_one_key":
        normalized.update(level=transaction["level"], break_list=sorted(transaction["break_list"]))
    elif kind == "weapon_one_key":
        normalized.update(level=transaction["level"], breakthrough_times=transaction["breakthrough_times"])
    elif kind == "task_reward" and "request" in transaction:
        normalized["request"] = copy.deepcopy(transaction["request"])
    return normalized


def equipment_grant_targets():
    from v5_server.business import h07_equipment, h07_equipment_enchant
    return (h07_equipment.TRANSACTION_KINDS - {"equip_wear"}
            | h07_equipment_enchant.TRANSACTION_KINDS | {"equip_decompose"})


def _extend_granted_role_targets(targets: dict[str, set[int]], transaction: dict) -> None:
    """Admit only identifiers granted by an earlier normalized acquisition.

    This is a ledger-shape capability, not a substitute for domain validation:
    account replay checks first clear, prerequisites and the current next UID.
    A lock/refine request cannot introduce its own ownership capability.
    Hero targets can also be admitted by a prior validated hero acquisition.
    """
    if transaction['kind'] == 'tower_v1':
        from . import h09_tower_projector as tower
        from . import h07_equipment, h07_equipment_enchant
        from .h08_hero_choice import hero_targets
        try:
            tower.validate_intent(transaction)
            for row in transaction['items']:
                if row['id'] == 1139:
                    for kind, ids in hero_targets(1139, allow_choice_templates=True).items():
                        targets.setdefault(kind, set()).update(ids)
            allocation = transaction['request']['allocation']
            equipment_kinds = (h07_equipment.TRANSACTION_KINDS - {'equip_wear'}
                               | h07_equipment_enchant.TRANSACTION_KINDS | {'equip_decompose'})
            for namespace, lock_kind, kinds, maximum in (
                ('equipment', 'equip_lock', equipment_kinds, _UINT32_MAX),
                ('servant', 'servant_lock', ('servant_lock', 'servant_refine'), _UINT64_MAX),
            ):
                next_uid = _capability_max(targets.setdefault(lock_kind, set())) + 1
                for uid in allocation[namespace + '_uids']:
                    if type(uid) is not int or uid != next_uid or uid > maximum:
                        raise ValueError('tower-uid-invalid')
                    for kind in kinds:
                        targets.setdefault(kind, set()).add(uid)
                    next_uid += 1
        except (ValueError, KeyError, TypeError):
            raise SettingsStoreError('settings-store-state-invalid') from None
    elif transaction['kind'] == 'newbie_v3':
        from . import h09_newbie_v3_projector as modern
        from . import h09_newbie_v3_data as modern_data
        from .h08_hero_choice import hero_targets
        try:
            modern.validate_intent(transaction)
            action, body = transaction['request']['action'], transaction['request']['body']
            if action == modern.ACTION_CLAIM_SIGN:
                for row in transaction['items']:
                    if row['id'] in modern_data.SIGN_HERO_ITEM_IDS:
                        for kind, ids in hero_targets(row['id'], allow_choice_templates=True).items():
                            targets.setdefault(kind, set()).update(ids)
            if action == modern.ACTION_CLAIM_LEVEL:
                reserved = targets.setdefault('servant_lock', set())
                next_uid = _capability_max(reserved) + 1
                for uid in body['servant_uids']:
                    if type(uid) is not int or uid != next_uid or uid > _UINT64_MAX:
                        raise ValueError('newbie-v3-uid-invalid')
                    for kind in ('servant_lock', 'servant_refine'):
                        targets.setdefault(kind, set()).add(uid)
                    next_uid += 1
        except (ValueError, KeyError, TypeError):
            raise SettingsStoreError('settings-store-state-invalid') from None
    elif transaction['kind'] == 'newbie_sign_claim':
        from v5_server.business import h09_newbie_sign
        from v5_server.business.h08_hero_choice import hero_targets
        try:
            h09_newbie_sign.validate_intent(transaction)
            hero_id = h09_newbie_sign.REWARDS[transaction['target_id'] - 1][0]
            if hero_id in h09_newbie_sign.HEROES:
                for kind, ids in hero_targets(hero_id, allow_choice_templates=True).items():
                    targets.setdefault(kind, set()).update(ids)
        except (ValueError, KeyError, TypeError):
            raise SettingsStoreError('settings-store-state-invalid') from None
    elif transaction['kind'] == 'draw_execute':
        from v5_server.business import h08_draw_queries, h09_draw_rules
        from v5_server.business.h08_hero_choice import hero_targets
        try:
            h08_draw_queries.validate_intent(transaction)
            hero_ids = set(h09_draw_rules.STANDARD_S + h09_draw_rules.LIMITED_S
                           + h09_draw_rules.A_HEROES + h09_draw_rules.B_HEROES)
            for row in transaction['request']['rows']:
                if type(row) is not dict or type(row.get('id')) is not int:
                    raise ValueError('draw-row-invalid')
                if row['id'] in hero_ids:
                    for kind, ids in hero_targets(row['id'], allow_choice_templates=True).items():
                        targets.setdefault(kind, set()).update(ids)
            reserved = targets.setdefault('servant_lock', set())
            next_uid = _capability_max(reserved) + 1
            for uid in transaction['request']['servant_uids']:
                if type(uid) is not int or uid != next_uid or uid > _UINT64_MAX:
                    raise ValueError('draw-uid-invalid')
                for kind in ('servant_lock', 'servant_refine'):
                    targets.setdefault(kind, set()).add(uid)
                next_uid += 1
        except (ValueError, KeyError, TypeError):
            raise SettingsStoreError('settings-store-state-invalid') from None
    elif transaction["kind"] == "hero_item_use":
        from v5_server.business.h08_hero_choice import earned_hero_targets
        try:
            earned = earned_hero_targets(transaction)
        except ValueError:
            raise SettingsStoreError("settings-store-state-invalid") from None
        for kind, ids in earned.items():
            targets.setdefault(kind, set()).update(ids)
    elif transaction["kind"] == "hero_fragment_unlock":
        from v5_server.business.h07_hero_fragment_exchange import validate_intent
        from v5_server.business.h08_hero_choice import hero_targets
        try:
            validate_intent(transaction)
            earned = hero_targets(transaction["target_id"], allow_choice_templates=True)
        except ValueError:
            raise SettingsStoreError("settings-store-state-invalid") from None
        for kind, ids in earned.items():
            targets.setdefault(kind, set()).update(ids)
        from v5_server.business.h07_archive_texts import ARCHIVE_HERO_IDS
        from v5_server.business import h07_favor_gifts, h07_role_archive_rules, h07_role_stories
        hero_id = transaction["target_id"]
        targets.setdefault("archive_wallpaper_hero", set()).add(hero_id)
        if hero_id in h07_role_archive_rules.HERO_STORY_REWARDS:
            targets.setdefault("hero_story_reward", set()).add(hero_id)
        for archive_id, forms in ARCHIVE_HERO_IDS.items():
            if hero_id in forms:
                from v5_server.business.h07_role_collections import allowed_picture_targets
                pictures = allowed_picture_targets({"hero_info_list": [{"hero_base_info": {"id": hero_id},
                    "unlock": 1}], "archives": [{"archive_id": archive_id}]})
                for kind in ("picture_view", "picture_reward"):
                    targets.setdefault(kind, set()).update(pictures)
                if archive_id in h07_favor_gifts.supported_archive_ids():
                    targets.setdefault("favor_gift", set()).add(archive_id)
                    targets.setdefault("super_story_read", set()).update(
                        story for story, rule in h07_role_stories.SUPER_STORY_PICTURES.items()
                        if rule[0] == archive_id)
    elif (transaction["kind"] == "chapter_mainline_clear"
            and transaction["target_id"] == 1030007
            and transaction["request"]["first_clear"]):
        from v5_server.business.h08_hero_choice import hero_targets
        for hero_id in (1039, 1148):
            for kind, ids in hero_targets(hero_id).items():
                targets.setdefault(kind, set()).update(ids)
    elif (transaction["kind"] == "chapter_mainline_clear"
            and transaction["target_id"] == 1030101
            and transaction["request"]["first_clear"]):
        uid = transaction["request"]["servant_uid"]
        targets.setdefault("servant_lock", set()).add(uid)
        targets.setdefault("servant_refine", set()).add(uid)
    elif transaction["kind"] in {"equip_battle", "equip_sweep"}:
        from v5_server.business import h07_equipment, h07_equipment_enchant
        kinds = (h07_equipment.TRANSACTION_KINDS - {"equip_wear"}
                 | h07_equipment_enchant.TRANSACTION_KINDS | {"equip_decompose"})
        # Capabilities retain consumed identifiers. A later drop therefore
        # cannot reuse the highest UID after that equipment was melted.
        reserved = targets.setdefault("equip_lock", set())
        next_uid = _capability_max(reserved) + 1
        for uid in transaction["request"]["new_equip_ids"]:
            if uid != next_uid:
                raise SettingsStoreError("settings-store-state-invalid")
            for kind in kinds:
                targets.setdefault(kind, set()).add(uid)
            next_uid += 1
    elif transaction["kind"] in ('mainline_instance_reward', 'pt_scroll_battle'):
        from v5_server.business import h07_equipment, h07_equipment_enchant
        kinds = (h07_equipment.TRANSACTION_KINDS - {'equip_wear'}
                 | h07_equipment_enchant.TRANSACTION_KINDS | {'equip_decompose'})
        reserved = targets.setdefault('equip_lock', set())
        next_uid = _capability_max(reserved) + 1
        for uid in transaction['request']['equipment_uids']:
            if type(uid) is not int or uid != next_uid or uid > _UINT32_MAX:
                raise SettingsStoreError('settings-store-state-invalid')
            for kind in kinds:
                targets.setdefault(kind, set()).add(uid)
            next_uid += 1
    elif transaction["kind"] == "sphero_battle_v1":
        equipment_uids = transaction["request"].get("equipment_uids", [])
        if type(equipment_uids) is not list:
            raise SettingsStoreError("settings-store-state-invalid")
        if equipment_uids:
            from v5_server.business import h07_equipment, h07_equipment_enchant
            kinds = (h07_equipment.TRANSACTION_KINDS - {"equip_wear"}
                     | h07_equipment_enchant.TRANSACTION_KINDS | {"equip_decompose"})
            reserved = targets.setdefault("equip_lock", set())
            next_uid = _capability_max(reserved) + 1
            for uid in equipment_uids:
                if type(uid) is not int or uid != next_uid or uid > _UINT32_MAX:
                    raise SettingsStoreError("settings-store-state-invalid")
                for kind in kinds:
                    targets.setdefault(kind, set()).add(uid)
                next_uid += 1
    elif transaction["kind"] == "servant_merge":
        reserved = targets.setdefault("servant_lock", set())
        uid = transaction["request"]["new_uid"]
        if (type(uid) is not int or uid != _capability_max(reserved) + 1
                or uid > 0xFFFFFFFFFFFFFFFF):
            raise SettingsStoreError("settings-store-state-invalid")
        for kind in ("servant_lock", "servant_refine"):
            targets.setdefault(kind, set()).add(uid)
    elif transaction["kind"] in {
            "configured_shop_purchase", "daily_shop_assets_buy", "asset_item_use",
            "newbie_level_reward", "task_instance_reward"}:
        reserved = targets.setdefault("servant_lock", set())
        next_uid = _capability_max(reserved) + 1
        for uid in transaction["request"]["servant_uids"]:
            if type(uid) is not int or uid != next_uid or uid > 0xFFFFFFFFFFFFFFFF:
                raise SettingsStoreError("settings-store-state-invalid")
            for kind in ("servant_lock", "servant_refine"):
                targets.setdefault(kind, set()).add(uid)
            next_uid += 1
        if (transaction["kind"] in {"daily_shop_assets_buy", "asset_item_use", "task_instance_reward"}
                or (transaction["kind"] == "configured_shop_purchase"
                    and "equipment_uids" in transaction["request"])):
            kinds = equipment_grant_targets()
            equipment_reserved = targets.setdefault("equip_lock", set())
            next_uid = _capability_max(equipment_reserved) + 1
            for uid in transaction["request"]["equipment_uids"]:
                if type(uid) is not int or uid != next_uid or uid > _UINT32_MAX:
                    raise SettingsStoreError("settings-store-state-invalid")
                for kind in kinds:
                    targets.setdefault(kind, set()).add(uid)
                next_uid += 1
    elif transaction["kind"] == "gm_mail":
        if transaction["attachments"]:
            targets.setdefault("mail_attachment_claim", set()).add(transaction["mail_id"])
        else:
            targets.setdefault("mail_delete", set()).add(transaction["mail_id"])
    elif transaction["kind"] == "gm_message":
        targets.setdefault("gm_chat_read", set()).add(transaction["message_id"])


def _capability_max(values):
    maximum = getattr(values, 'maximum', None)
    return maximum if type(maximum) is int else max(values, default=0)


def _validate_role_transactions(
    transactions: object,
    *,
    allowed_role_targets: dict[str, set[int]],
    allowed_role_item_ids: set[int],
) -> list[dict]:
    if type(transactions) is not list or len(transactions) > _MAX_ROLE_TRANSACTIONS:
        raise SettingsStoreError("settings-store-state-invalid")
    normalized = []
    previous_timestamp = 0
    targets = {kind: set(ids) for kind, ids in allowed_role_targets.items()}
    for transaction in transactions:
        item = _normalize_role_transaction(
            transaction,
            allowed_role_targets=targets,
            allowed_role_item_ids=allowed_role_item_ids,
            invalid_code="settings-store-state-invalid",
        )
        if item["timestamp"] < previous_timestamp:
            raise SettingsStoreError("settings-store-state-invalid")
        if item['kind'] == 'chapter_map_advance':
            from v5_server.business.h08_chapter_v2_map import validate_advance_chain
            try:
                validate_advance_chain(normalized[-2] if len(normalized) > 1 else None,
                                       normalized[-1] if normalized else None, item)
            except ValueError:
                raise SettingsStoreError('settings-store-state-invalid') from None
        if item['kind'] == 'mainline_instance_reward':
            from v5_server.business.h08_item_grants import validate_mainline_instance_pair
            try:
                validate_mainline_instance_pair(normalized[-1] if normalized else None, item)
            except ValueError:
                raise SettingsStoreError('settings-store-state-invalid') from None
        if item['kind'] == 'hero_proficiency':
            from v5_server.business.h07_role_transactions import validate_proficiency_pair
            try:
                validate_proficiency_pair(normalized[-1] if normalized else None, item)
            except ValueError:
                raise SettingsStoreError('settings-store-state-invalid') from None
        if item['kind'] == 'local_product_order':
            from v5_server.business.h09_local_orders import validate_pair
            try:
                validate_pair(normalized[-1] if normalized else None, item)
            except ValueError:
                raise SettingsStoreError('settings-store-state-invalid') from None
        normalized.append(item)
        _extend_granted_role_targets(targets, item)
        previous_timestamp = item["timestamp"]
    return normalized


def earned_selection_capabilities(allowed_skins, allowed_scenes, ledger):
    """Extend selection rights from normalized, catalog-backed acquisitions."""
    skins = {hero_id: set(ids) for hero_id, ids in allowed_skins.items()}
    scenes = set(allowed_scenes)
    for transaction in ledger:
        if (transaction.get("kind") == "chapter_mainline_clear" and
                transaction.get("target_id") == 1030007 and
                transaction.get("request", {}).get("first_clear") is True):
            for hero_id in (1039, 1148):
                skins.setdefault(hero_id, set()).add(hero_id)
            continue
        if transaction.get("kind") not in {"configured_shop_purchase", "asset_item_use"}:
            continue
        from v5_server.business.h08_item_grants import permanent_selections
        if transaction["kind"] == "configured_shop_purchase":
            from v5_server.business.h08_configured_shop import transaction_rewards
            rewards = transaction_rewards(transaction)
        else:
            from v5_server.business.h08_item_use import _effects
            _costs, items = _effects(transaction)
            rewards = [{"id": item_id, "num": amount} for item_id, amount in items.items()]
        gained_skins, gained_scenes = permanent_selections(rewards)
        for hero_id, ids in gained_skins.items():
            skins.setdefault(hero_id, set()).update(ids)
        scenes.update(gained_scenes)
    return skins, scenes


def _validate_v7_state(
    state: object,
    *,
    binding: dict[str, str],
    allowed_skins: dict[int, set[int]],
    allowed_scenes: set[int],
    allowed_bgm: set[int],
    allowed_archive_texts: dict[int, set[int]],
    allowed_mail_ids: set[int],
    allowed_stories: set[int],
    allowed_trust_heroes: set[int],
    allowed_trust_moods: set[int],
    allowed_relation_groups: dict[int, set[int]],
    allowed_daily_sign_reward_ids: set[int],
    allowed_seven_day_reward_ids: set[int],
    allowed_month_card_reward_ids: set[int],
    allowed_role_targets: dict[str, set[int]],
    allowed_role_item_ids: set[int],
    initial_mail_reads: set[int] = frozenset(),
) -> dict:
    if type(state) is not dict or set(state) != {
        "format_version",
        "binding",
        "revision",
        "skins",
        "battle_skins",
        "poster",
        "scene",
        "bgm",
        "archive_text_reads",
        "favorite_overrides",
        "mail_reads",
        "mail_collection",
        "story_completions",
        "trust_unlocks",
        "relation_unlocks",
        "daily_sign_claims",
        "seven_day_sign_claims",
        "monthly_card_claims",
        "role_transactions",
    }:
        raise SettingsStoreError("settings-store-state-invalid")
    if type(state["format_version"]) is not int or state["format_version"] != 7:
        raise SettingsStoreError("settings-store-state-invalid")

    role_transactions = _validate_role_transactions(
        state["role_transactions"],
        allowed_role_targets=allowed_role_targets,
        allowed_role_item_ids=allowed_role_item_ids,
    )
    from v5_server.business import h08_gm
    try:
        h08_gm.validate_ledger(role_transactions, base_mail_ids=allowed_mail_ids)
    except ValueError:
        raise SettingsStoreError("settings-store-state-invalid") from None
    dynamic_mail_ids = h08_gm.mail_ids_from_ledger(role_transactions)
    try:
        allowed_skins, allowed_scenes = earned_selection_capabilities(
            allowed_skins, allowed_scenes, role_transactions,
        )
    except ValueError:
        raise SettingsStoreError("settings-store-state-invalid") from None
    v6_state = {key: value for key, value in state.items() if key != "role_transactions"}
    v6_state["format_version"] = 6
    normalized = _validate_v6_state(
        v6_state,
        binding=binding,
        allowed_skins=allowed_skins,
        allowed_scenes=allowed_scenes,
        allowed_bgm=allowed_bgm,
        allowed_archive_texts=allowed_archive_texts,
        allowed_mail_ids=set(allowed_mail_ids) | dynamic_mail_ids,
        allowed_stories=allowed_stories,
        allowed_trust_heroes=allowed_trust_heroes,
        allowed_trust_moods=allowed_trust_moods,
        allowed_relation_groups=allowed_relation_groups,
        allowed_daily_sign_reward_ids=allowed_daily_sign_reward_ids,
        allowed_seven_day_reward_ids=allowed_seven_day_reward_ids,
        allowed_month_card_reward_ids=allowed_month_card_reward_ids,
    )
    normalized["format_version"] = 7
    normalized["role_transactions"] = role_transactions
    _validate_deleted_mail_state(normalized, initial_mail_reads)
    return normalized


def _validate_deleted_mail_state(state: dict, initial_mail_reads: set[int]) -> None:
    deleted = [row["target_id"] for row in state["role_transactions"]
               if row.get("kind") == "mail_delete"]
    if (len(deleted) != len(set(deleted)) or
            not set(deleted).issubset(set(state["mail_reads"]) | set(initial_mail_reads)) or
            any(state["mail_collection"].get(str(mail_id), {}).get("collected") is True
                for mail_id in deleted)):
        raise SettingsStoreError("settings-store-state-invalid")


def _upgrade_daily_sign_state(state: dict) -> dict:
    return {
        **state,
        "format_version": 5,
        "daily_sign_claims": [],
    }


def _upgrade_continuous_rewards_state(state: dict) -> dict:
    return {
        **state,
        "format_version": 6,
        "seven_day_sign_claims": [],
        "monthly_card_claims": [],
    }


def _upgrade_role_transactions_state(state: dict) -> dict:
    return {
        **state,
        "format_version": 7,
        "role_transactions": [],
    }


def _serialize(state: dict) -> bytes:
    try:
        raw = json.dumps(
            state,
            ensure_ascii=True,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeError, OverflowError):
        raise SettingsStoreError("settings-store-state-invalid") from None
    if len(raw) > MAX_SETTINGS_BYTES:
        raise SettingsStoreError("settings-store-state-too-large")
    return raw


class SettingsStore:
    """Persist binding-checked H07 settings and optional reward claims."""

    def __init__(
        self,
        path,
        *,
        binding: dict[str, str],
        allowed_skins: dict[int, set[int]],
        allowed_scenes: set[int],
        allowed_bgm: set[int],
        allowed_archive_texts: dict[int, set[int]] | None = None,
        allowed_mail_ids: set[int] | None = None,
        initial_mail_reads: set[int] | None = None,
        initial_favorites: set[int] | None = None,
        allowed_stories: set[int] | None = None,
        allowed_trust_heroes: set[int] | None = None,
        allowed_trust_moods: set[int] | None = None,
        allowed_relation_groups: dict[int, set[int]] | None = None,
        enable_daily_sign: bool = False,
        allowed_daily_sign_reward_ids: set[int] | None = None,
        enable_continuous_rewards: bool = False,
        allowed_seven_day_reward_ids: set[int] | None = None,
        allowed_month_card_reward_ids: set[int] | None = None,
        enable_role_transactions: bool = False,
        allowed_role_targets: dict[str, set[int]] | None = None,
        allowed_role_item_ids: set[int] | None = None,
    ) -> None:
        self._path = _canonical_path(path)
        self._lock_path = Path(str(self._path) + ".lock")
        self._binding = _copy_binding(binding)
        self._allowed_skins = _copy_allowed_skins(allowed_skins)
        self._allowed_scenes = _copy_allowed_scenes(allowed_scenes)
        self._allowed_bgm = _copy_allowed_bgm(allowed_bgm)
        self._allowed_archive_texts = _copy_allowed_archive_texts(
            allowed_archive_texts
        )
        self._allowed_mail_ids = _copy_allowed_mail_ids(allowed_mail_ids)
        self._initial_mail_reads = _copy_initial_ids(
            initial_mail_reads, self._allowed_mail_ids
        )
        self._initial_favorites = _copy_initial_ids(
            initial_favorites, set(self._allowed_skins)
        )
        self._allowed_stories = _copy_allowed_ids(allowed_stories)
        self._allowed_trust_heroes = _copy_allowed_ids(allowed_trust_heroes)
        self._allowed_trust_moods = _copy_allowed_ids(allowed_trust_moods)
        self._allowed_relation_groups = _copy_allowed_relation_groups(
            allowed_relation_groups
        )
        if type(enable_daily_sign) is not bool:
            raise SettingsStoreError("settings-store-daily-sign-invalid")
        self._enable_daily_sign = enable_daily_sign
        self._allowed_daily_sign_reward_ids = _copy_allowed_ids(
            allowed_daily_sign_reward_ids
        )
        if type(enable_continuous_rewards) is not bool:
            raise SettingsStoreError("settings-store-continuous-rewards-invalid")
        if enable_continuous_rewards and not self._enable_daily_sign:
            raise SettingsStoreError("settings-store-continuous-rewards-invalid")
        self._enable_continuous_rewards = enable_continuous_rewards
        self._allowed_seven_day_reward_ids = _copy_allowed_ids(
            allowed_seven_day_reward_ids
        )
        self._allowed_month_card_reward_ids = _copy_allowed_ids(
            allowed_month_card_reward_ids
        )
        self._allowed_role_targets = _copy_allowed_role_targets(allowed_role_targets)
        self._allowed_role_item_ids = _copy_allowed_ids(allowed_role_item_ids)
        if type(enable_role_transactions) is not bool or (
            enable_role_transactions
            and (not self._enable_daily_sign or not self._enable_continuous_rewards)
        ):
            raise SettingsStoreError("settings-store-role-transactions-invalid")
        self._enable_role_transactions = enable_role_transactions
        self._mutex = threading.RLock()
        self._closed = False
        self._state: dict | None = None
        self._digest: bytes | None = None
        self._lock_fd: int | None = None
        self._process_key = os.path.normcase(str(self._path))
        self._reserved = False

        with _ACTIVE_PATHS_LOCK:
            if self._process_key in _ACTIVE_PATHS:
                raise SettingsStoreError("settings-store-locked")
            _ACTIVE_PATHS.add(self._process_key)
            self._reserved = True
        try:
            self._check_paths()
            self._acquire_file_lock()
            target_exists, _lock_exists = self._check_paths()
            if target_exists:
                raw = self._read_target()
                parsed = _read_json(raw)
                version = parsed.get("format_version") if type(parsed) is dict else None
                if (
                    type(parsed) is dict
                    and type(parsed.get("format_version")) is int
                    and parsed.get("format_version") == 1
                ):
                    legacy = _validate_v1_state(
                        parsed,
                        binding=self._binding,
                        allowed_skins=self._allowed_skins,
                        allowed_scenes=self._allowed_scenes,
                        allowed_bgm=self._allowed_bgm,
                    )
                    migrated = {
                        "format_version": 4,
                        "binding": dict(self._binding),
                        "revision": legacy["revision"],
                        "skins": dict(legacy["skins"]),
                        "battle_skins": dict(legacy["skins"]),
                        "poster": None,
                        "scene": legacy["scene"],
                        "bgm": legacy["bgm"],
                        "archive_text_reads": {},
                        "favorite_overrides": {},
                        "mail_reads": [],
                        "mail_collection": {},
                        "story_completions": [],
                        "trust_unlocks": {},
                        "relation_unlocks": {},
                    }
                    if self._enable_daily_sign:
                        migrated = _upgrade_daily_sign_state(migrated)
                    if self._enable_continuous_rewards:
                        migrated = _upgrade_continuous_rewards_state(migrated)
                    if self._enable_role_transactions:
                        migrated = _upgrade_role_transactions_state(migrated)
                    self._digest = self._atomic_write(
                        migrated,
                        expected_digest=hashlib.sha256(raw).digest(),
                        must_be_absent=False,
                    )
                    self._state = migrated
                elif version == 2:
                    legacy = _validate_v2_state(
                        parsed,
                        binding=self._binding,
                        allowed_skins=self._allowed_skins,
                        allowed_scenes=self._allowed_scenes,
                        allowed_bgm=self._allowed_bgm,
                        allowed_archive_texts=self._allowed_archive_texts,
                    )
                    migrated = {
                        "format_version": 4,
                        "binding": dict(self._binding),
                        "revision": legacy["revision"],
                        "skins": dict(legacy["skins"]),
                        "battle_skins": dict(legacy["battle_skins"]),
                        "poster": legacy["poster"],
                        "scene": legacy["scene"],
                        "bgm": legacy["bgm"],
                        "archive_text_reads": copy.deepcopy(legacy["archive_text_reads"]),
                        "favorite_overrides": {},
                        "mail_reads": [],
                        "mail_collection": {},
                        "story_completions": [],
                        "trust_unlocks": {},
                        "relation_unlocks": {},
                    }
                    if self._enable_daily_sign:
                        migrated = _upgrade_daily_sign_state(migrated)
                    if self._enable_continuous_rewards:
                        migrated = _upgrade_continuous_rewards_state(migrated)
                    if self._enable_role_transactions:
                        migrated = _upgrade_role_transactions_state(migrated)
                    self._digest = self._atomic_write(
                        migrated,
                        expected_digest=hashlib.sha256(raw).digest(),
                        must_be_absent=False,
                    )
                    self._state = migrated
                elif version == 3:
                    legacy = _validate_v3_state(
                        parsed,
                        binding=self._binding,
                        allowed_skins=self._allowed_skins,
                        allowed_scenes=self._allowed_scenes,
                        allowed_bgm=self._allowed_bgm,
                        allowed_archive_texts=self._allowed_archive_texts,
                        allowed_mail_ids=self._allowed_mail_ids,
                    )
                    migrated = {
                        **legacy,
                        "format_version": 4,
                        "story_completions": [],
                        "trust_unlocks": {},
                        "relation_unlocks": {},
                    }
                    if self._enable_daily_sign:
                        migrated = _upgrade_daily_sign_state(migrated)
                    if self._enable_continuous_rewards:
                        migrated = _upgrade_continuous_rewards_state(migrated)
                    if self._enable_role_transactions:
                        migrated = _upgrade_role_transactions_state(migrated)
                    self._digest = self._atomic_write(
                        migrated,
                        expected_digest=hashlib.sha256(raw).digest(),
                        must_be_absent=False,
                    )
                    self._state = migrated
                elif version == 5:
                    if not self._enable_daily_sign:
                        raise SettingsStoreError("settings-store-state-invalid")
                    state_v5 = _validate_v5_state(
                        parsed,
                        binding=self._binding,
                        allowed_skins=self._allowed_skins,
                        allowed_scenes=self._allowed_scenes,
                        allowed_bgm=self._allowed_bgm,
                        allowed_archive_texts=self._allowed_archive_texts,
                        allowed_mail_ids=self._allowed_mail_ids,
                        allowed_stories=self._allowed_stories,
                        allowed_trust_heroes=self._allowed_trust_heroes,
                        allowed_trust_moods=self._allowed_trust_moods,
                        allowed_relation_groups=self._allowed_relation_groups,
                        allowed_daily_sign_reward_ids=self._allowed_daily_sign_reward_ids,
                    )
                    if self._enable_continuous_rewards:
                        migrated = _upgrade_continuous_rewards_state(state_v5)
                        if self._enable_role_transactions:
                            migrated = _upgrade_role_transactions_state(migrated)
                        self._digest = self._atomic_write(
                            migrated,
                            expected_digest=hashlib.sha256(raw).digest(),
                            must_be_absent=False,
                        )
                        self._state = migrated
                    else:
                        self._state = state_v5
                        self._digest = hashlib.sha256(raw).digest()
                elif version == 6:
                    if not self._enable_daily_sign or not self._enable_continuous_rewards:
                        raise SettingsStoreError("settings-store-state-invalid")
                    validated_v6 = _validate_v6_state(
                        parsed,
                        binding=self._binding,
                        allowed_skins=self._allowed_skins,
                        allowed_scenes=self._allowed_scenes,
                        allowed_bgm=self._allowed_bgm,
                        allowed_archive_texts=self._allowed_archive_texts,
                        allowed_mail_ids=self._allowed_mail_ids,
                        allowed_stories=self._allowed_stories,
                        allowed_trust_heroes=self._allowed_trust_heroes,
                        allowed_trust_moods=self._allowed_trust_moods,
                        allowed_relation_groups=self._allowed_relation_groups,
                        allowed_daily_sign_reward_ids=self._allowed_daily_sign_reward_ids,
                        allowed_seven_day_reward_ids=self._allowed_seven_day_reward_ids,
                        allowed_month_card_reward_ids=self._allowed_month_card_reward_ids,
                    )
                    if self._enable_role_transactions:
                        # The v6 validator establishes validity; this migration
                        # changes only the format marker and adds an empty ledger.
                        migrated = _upgrade_role_transactions_state(parsed)
                        self._digest = self._atomic_write(
                            migrated,
                            expected_digest=hashlib.sha256(raw).digest(),
                            must_be_absent=False,
                        )
                        self._state = migrated
                    else:
                        self._state = validated_v6
                        self._digest = hashlib.sha256(raw).digest()
                elif version == 7:
                    if not self._enable_role_transactions:
                        raise SettingsStoreError("settings-store-state-invalid")
                    self._state = _validate_v7_state(
                        parsed,
                        binding=self._binding,
                        allowed_skins=self._allowed_skins,
                        allowed_scenes=self._allowed_scenes,
                        allowed_bgm=self._allowed_bgm,
                        allowed_archive_texts=self._allowed_archive_texts,
                        allowed_mail_ids=self._allowed_mail_ids,
                        allowed_stories=self._allowed_stories,
                        allowed_trust_heroes=self._allowed_trust_heroes,
                        allowed_trust_moods=self._allowed_trust_moods,
                        allowed_relation_groups=self._allowed_relation_groups,
                        allowed_daily_sign_reward_ids=self._allowed_daily_sign_reward_ids,
                        allowed_seven_day_reward_ids=self._allowed_seven_day_reward_ids,
                        allowed_month_card_reward_ids=self._allowed_month_card_reward_ids,
                        allowed_role_targets=self._allowed_role_targets,
                        allowed_role_item_ids=self._allowed_role_item_ids,
                        initial_mail_reads=self._initial_mail_reads,
                    )
                    self._digest = hashlib.sha256(raw).digest()
                else:
                    state_v4 = _validate_v4_state(
                        parsed,
                        binding=self._binding,
                        allowed_skins=self._allowed_skins,
                        allowed_scenes=self._allowed_scenes,
                        allowed_bgm=self._allowed_bgm,
                        allowed_archive_texts=self._allowed_archive_texts,
                        allowed_mail_ids=self._allowed_mail_ids,
                        allowed_stories=self._allowed_stories,
                        allowed_trust_heroes=self._allowed_trust_heroes,
                        allowed_trust_moods=self._allowed_trust_moods,
                        allowed_relation_groups=self._allowed_relation_groups,
                    )
                    if self._enable_daily_sign:
                        migrated = _upgrade_daily_sign_state(state_v4)
                        if self._enable_continuous_rewards:
                            migrated = _upgrade_continuous_rewards_state(migrated)
                        if self._enable_role_transactions:
                            migrated = _upgrade_role_transactions_state(migrated)
                        self._digest = self._atomic_write(
                            migrated,
                            expected_digest=hashlib.sha256(raw).digest(),
                            must_be_absent=False,
                        )
                        self._state = migrated
                    else:
                        self._state = state_v4
                        self._digest = hashlib.sha256(raw).digest()
            else:
                initial = {
                    "format_version": 4,
                    "binding": dict(self._binding),
                    "revision": 0,
                    "skins": {},
                    "battle_skins": {},
                    "poster": None,
                    "scene": None,
                    "bgm": None,
                    "archive_text_reads": {},
                    "favorite_overrides": {},
                    "mail_reads": [],
                    "mail_collection": {},
                    "story_completions": [],
                    "trust_unlocks": {},
                    "relation_unlocks": {},
                }
                if self._enable_daily_sign:
                    initial = _upgrade_daily_sign_state(initial)
                if self._enable_continuous_rewards:
                    initial = _upgrade_continuous_rewards_state(initial)
                if self._enable_role_transactions:
                    initial = _upgrade_role_transactions_state(initial)
                self._digest = self._atomic_write(
                    initial, expected_digest=None, must_be_absent=True
                )
                self._state = initial
        except SettingsStoreError:
            self._release_resources()
            raise
        except OSError:
            self._release_resources()
            raise SettingsStoreError("settings-store-io-error") from None
        except Exception:
            self._release_resources()
            raise

    def _check_paths(self) -> tuple[bool, bool]:
        _check_parent(self._path)
        target_exists = _check_leaf(self._path, allow_missing=True)
        lock_exists = _check_leaf(self._lock_path, allow_missing=True)
        return target_exists, lock_exists

    def _open_regular(self, path: Path, flags: int) -> int:
        self._check_paths()
        nofollow = getattr(os, "O_NOFOLLOW", 0)
        binary = getattr(os, "O_BINARY", 0)
        try:
            fd = os.open(path, flags | nofollow | binary)
        except FileNotFoundError:
            raise SettingsStoreError("settings-store-file-missing") from None
        except OSError:
            raise SettingsStoreError("settings-store-io-error") from None
        try:
            st = os.fstat(fd)
            if _is_reparse(st):
                raise SettingsStoreError("settings-store-reparse-point")
            if not stat.S_ISREG(st.st_mode):
                raise SettingsStoreError("settings-store-path-invalid")
            return fd
        except Exception:
            os.close(fd)
            raise

    def _acquire_file_lock(self) -> None:
        flags = os.O_RDWR | os.O_CREAT
        flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
        try:
            fd = os.open(self._lock_path, flags, 0o600)
        except OSError as error:
            if getattr(error, "errno", None) == errno.ELOOP:
                raise SettingsStoreError("settings-store-reparse-point") from None
            raise SettingsStoreError("settings-store-io-error") from None
        try:
            st = os.fstat(fd)
            if _is_reparse(st):
                raise SettingsStoreError("settings-store-reparse-point")
            if not stat.S_ISREG(st.st_mode):
                raise SettingsStoreError("settings-store-path-invalid")
            if st.st_size == 0:
                os.lseek(fd, 0, os.SEEK_SET)
                os.write(fd, b"\x00")
                os.fsync(fd)
            os.lseek(fd, 0, os.SEEK_SET)
            if os.name == "nt":
                import msvcrt

                try:
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                except OSError as error:
                    if error.errno in {
                        errno.EACCES,
                        errno.EAGAIN,
                        getattr(errno, "EDEADLK", errno.EACCES),
                    } or getattr(error, "winerror", None) == 33:
                        raise SettingsStoreError("settings-store-locked") from None
                    raise SettingsStoreError("settings-store-io-error") from None
            else:
                import fcntl

                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise SettingsStoreError("settings-store-locked") from None
                except OSError as error:
                    if error.errno in {errno.EACCES, errno.EAGAIN}:
                        raise SettingsStoreError("settings-store-locked") from None
                    raise SettingsStoreError("settings-store-io-error") from None
            self._lock_fd = fd
        except Exception:
            os.close(fd)
            raise

    def _read_target(self) -> bytes:
        if not _check_leaf(self._path, allow_missing=True):
            raise SettingsStoreError("settings-store-file-missing")
        fd = self._open_regular(self._path, os.O_RDONLY)
        try:
            st = os.fstat(fd)
            if st.st_size > MAX_SETTINGS_BYTES:
                raise SettingsStoreError("settings-store-state-too-large")
            chunks = []
            total = 0
            while total <= MAX_SETTINGS_BYTES:
                chunk = os.read(fd, min(65536, MAX_SETTINGS_BYTES + 1 - total))
                if not chunk:
                    break
                chunks.append(chunk)
                total += len(chunk)
                if total > MAX_SETTINGS_BYTES:
                    raise SettingsStoreError("settings-store-state-too-large")
            return b"".join(chunks)
        except OSError:
            raise SettingsStoreError("settings-store-io-error") from None
        finally:
            os.close(fd)

    def _assert_unchanged(self, expected_digest: bytes) -> None:
        try:
            raw = self._read_target()
        except SettingsStoreError as error:
            if error.code in {
                "settings-store-file-missing",
                "settings-store-state-too-large",
            }:
                raise SettingsStoreError("settings-store-external-change") from None
            raise
        if hashlib.sha256(raw).digest() != expected_digest:
            raise SettingsStoreError("settings-store-external-change")

    def _atomic_write(
        self,
        state: dict,
        *,
        expected_digest: bytes | None,
        must_be_absent: bool,
    ) -> bytes:
        raw = _serialize(state)
        self._check_paths()
        temp_path: Path | None = None
        fd: int | None = None
        try:
            for _attempt in range(16):
                temp_path = self._path.with_name(
                    ".h07-settings-" + secrets.token_hex(16) + ".tmp"
                )
                flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
                flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
                try:
                    fd = os.open(temp_path, flags, 0o600)
                    break
                except FileExistsError:
                    temp_path = None
            if fd is None or temp_path is None:
                raise SettingsStoreError("settings-store-io-error")
            stream = os.fdopen(fd, "wb")
            fd = None
            with stream:
                written = stream.write(raw)
                if written != len(raw):
                    raise SettingsStoreError("settings-store-io-error")
                stream.flush()
                os.fsync(stream.fileno())

            self._check_paths()
            if must_be_absent:
                if _check_leaf(self._path, allow_missing=True):
                    raise SettingsStoreError("settings-store-external-change")
            else:
                if expected_digest is None:
                    raise SettingsStoreError("settings-store-state-invalid")
                self._assert_unchanged(expected_digest)
            _check_leaf(temp_path, allow_missing=False)
            os.replace(temp_path, self._path)
            temp_path = None
            return hashlib.sha256(raw).digest()
        except SettingsStoreError:
            raise
        except OSError:
            raise SettingsStoreError("settings-store-io-error") from None
        finally:
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    raise SettingsStoreError("settings-store-io-error") from None
            if temp_path is not None and os.path.lexists(temp_path):
                try:
                    os.unlink(temp_path)
                except OSError:
                    raise SettingsStoreError("settings-store-io-error") from None

    def _ensure_open(self) -> None:
        if self._closed:
            raise SettingsStoreError("settings-store-closed")

    def snapshot(self) -> dict:
        with self._mutex:
            self._ensure_open()
            return copy.deepcopy(self._state)

    def _commit(self, mutation: Callable[[dict], bool]) -> dict:
        with self._mutex:
            self._ensure_open()
            if self._state is None or self._digest is None:
                raise SettingsStoreError("settings-store-state-invalid")
            updated = copy.deepcopy(self._state)
            changed = mutation(updated)
            if not changed:
                self._assert_unchanged(self._digest)
                return copy.deepcopy(self._state)
            if self._state["revision"] >= _UINT64_MAX:
                raise SettingsStoreError("settings-store-revision-exhausted")
            self._assert_unchanged(self._digest)
            updated["revision"] += 1
            new_digest = self._atomic_write(
                updated,
                expected_digest=self._digest,
                must_be_absent=False,
            )
            self._state = updated
            self._digest = new_digest
            return copy.deepcopy(updated)

    def commit_skin(self, hero_id: int, skin_id: int) -> dict:
        def update(state: dict) -> bool:
            allowed, _scenes = self.selection_capabilities(state)
            if (
                type(hero_id) is not int
                or hero_id not in allowed
                or type(skin_id) is not int
                or not 0 <= skin_id <= _UINT32_MAX
                or (skin_id != 0 and skin_id not in allowed[hero_id])
            ):
                raise SettingsStoreError("settings-store-value-not-owned")
            hero_key = str(hero_id)
            state["skins"][hero_key] = skin_id
            state["battle_skins"][hero_key] = skin_id
            return True

        return self._commit(update)

    def commit_battle_skin(self, hero_id: int, skin_id: int) -> dict:
        def update(state: dict) -> bool:
            allowed, _scenes = self.selection_capabilities(state)
            if (
                type(hero_id) is not int
                or hero_id not in allowed
                or type(skin_id) is not int
                or not 0 <= skin_id <= _UINT32_MAX
                or (skin_id != 0 and skin_id not in allowed[hero_id])
            ):
                raise SettingsStoreError("settings-store-value-not-owned")
            state["battle_skins"][str(hero_id)] = skin_id
            return True

        return self._commit(update)

    def commit_poster(self, hero_id: int) -> dict:
        def update(state: dict) -> bool:
            allowed, _scenes = self.selection_capabilities(state)
            if (
                type(hero_id) is not int
                or not 1 <= hero_id <= _UINT32_MAX
                or hero_id not in allowed
            ):
                raise SettingsStoreError("settings-store-value-not-owned")
            state["poster"] = hero_id
            return True

        return self._commit(update)

    def commit_archive_texts(self, archive_id: int, slots: list[int]) -> dict:
        def update(state: dict) -> bool:
            if (
                type(archive_id) is not int
                or not 1 <= archive_id <= _UINT32_MAX
                or archive_id not in self._allowed_archive_texts
                or type(slots) is not list
                or not slots
                or any(type(slot) is not int or not 1 <= slot <= 5 for slot in slots)
                or len(set(slots)) != len(slots)
                or not set(slots).issubset(self._allowed_archive_texts[archive_id])
            ):
                raise SettingsStoreError("settings-store-value-not-owned")
            archive_key = str(archive_id)
            old_slots = set(state["archive_text_reads"].get(archive_key, []))
            merged = sorted(old_slots | set(slots))
            if merged == sorted(old_slots):
                return False
            state["archive_text_reads"][archive_key] = merged
            return True

        return self._commit(update)

    def commit_favorite(self, hero_id: int, enabled: bool) -> dict:
        def update(state: dict) -> bool:
            if (
                type(hero_id) is not int
                or not 1 <= hero_id <= _UINT32_MAX
                or hero_id not in self._allowed_skins
                or type(enabled) is not bool
            ):
                raise SettingsStoreError("settings-store-value-not-owned")
            hero_key = str(hero_id)
            current = state["favorite_overrides"].get(
                hero_key, hero_id in self._initial_favorites
            )
            if current is enabled:
                return False
            if enabled is (hero_id in self._initial_favorites):
                state["favorite_overrides"].pop(hero_key, None)
            else:
                state["favorite_overrides"][hero_key] = enabled
            return True

        return self._commit(update)

    def commit_mail_read(self, mail_id: int) -> dict:
        def update(state: dict) -> bool:
            from v5_server.business.h08_gm import mail_ids_from_ledger
            allowed_mail_ids = self._allowed_mail_ids | mail_ids_from_ledger(
                state.get("role_transactions", []),
            )
            if (
                type(mail_id) is not int
                or not 1 <= mail_id <= _UINT64_MAX
                or mail_id not in allowed_mail_ids
                or any(row.get("kind") == "mail_delete" and row.get("target_id") == mail_id
                       for row in state.get("role_transactions", []))
            ):
                raise SettingsStoreError("settings-store-value-not-owned")
            if mail_id in self._initial_mail_reads or mail_id in state["mail_reads"]:
                return False
            state["mail_reads"] = sorted([*state["mail_reads"], mail_id])
            return True

        return self._commit(update)

    def commit_mail_collection(
        self, mail_id: int, collected: bool, collect_date: int
    ) -> dict:
        def update(state: dict) -> bool:
            from v5_server.business.h08_gm import mail_ids_from_ledger
            allowed_mail_ids = self._allowed_mail_ids | mail_ids_from_ledger(
                state.get("role_transactions", []),
            )
            if (
                type(mail_id) is not int
                or not 1 <= mail_id <= _UINT64_MAX
                or mail_id not in allowed_mail_ids
                or any(row.get("kind") == "mail_delete" and row.get("target_id") == mail_id
                       for row in state.get("role_transactions", []))
                or type(collected) is not bool
                or not _is_uint(collect_date, _UINT32_MAX)
                or (collected and collect_date == 0)
                or (not collected and collect_date != 0)
            ):
                raise SettingsStoreError("settings-store-value-not-owned")
            mail_key = str(mail_id)
            previous = state["mail_collection"].get(
                mail_key, {"collected": False, "collect_date": 0}
            )
            if previous["collected"] is collected:
                return False
            state["mail_collection"][mail_key] = {
                "collected": collected,
                "collect_date": collect_date,
            }
            return True

        return self._commit(update)

    def commit_story_completions(self, stories: list[int]) -> dict:
        def update(state: dict) -> bool:
            if (
                type(stories) is not list
                or any(
                    type(story_id) is not int
                    or not 1 <= story_id <= _UINT32_MAX
                    or story_id not in self._allowed_stories
                    for story_id in stories
                )
            ):
                raise SettingsStoreError("settings-store-value-not-owned")
            merged = sorted(set(state["story_completions"]) | set(stories))
            if merged == state["story_completions"]:
                return False
            state["story_completions"] = merged
            return True

        return self._commit(update)

    def commit_trust_unlock(self, hero_id: int, mood: int) -> dict:
        def update(state: dict) -> bool:
            if (
                type(hero_id) is not int
                or not 1 <= hero_id <= _UINT32_MAX
                or hero_id not in self._allowed_trust_heroes
                or type(mood) is not int
                or not 1 <= mood <= _UINT32_MAX
                or mood not in self._allowed_trust_moods
            ):
                raise SettingsStoreError("settings-store-value-not-owned")
            hero_key = str(hero_id)
            previous = state["trust_unlocks"].get(hero_key)
            if previous == mood:
                return False
            if previous is not None:
                raise SettingsStoreError("settings-store-value-conflict")
            state["trust_unlocks"][hero_key] = mood
            return True

        return self._commit(update)

    def commit_relation_unlock(self, node_id: int, group_index: int) -> dict:
        def update(state: dict) -> bool:
            if (
                type(node_id) is not int
                or not 1 <= node_id <= _UINT32_MAX
                or node_id not in self._allowed_relation_groups
                or type(group_index) is not int
                or not 1 <= group_index <= _UINT32_MAX
                or group_index not in self._allowed_relation_groups[node_id]
            ):
                raise SettingsStoreError("settings-store-value-not-owned")
            node_key = str(node_id)
            old_groups = set(state["relation_unlocks"].get(node_key, []))
            if group_index in old_groups:
                return False
            state["relation_unlocks"][node_key] = sorted(old_groups | {group_index})
            return True

        return self._commit(update)

    def commit_role_transaction(
        self, transaction: dict, *, expected_revision: int
    ) -> dict:
        return self.commit_role_transactions([transaction], expected_revision=expected_revision)

    def commit_role_transactions(
        self, transactions: list[dict], *, expected_revision: int
    ) -> dict:
        """Commit one bounded RPC's role changes together, using one file CAS."""
        with self._mutex:
            self._ensure_open()
            if not self._enable_role_transactions:
                raise SettingsStoreError("settings-store-role-transactions-disabled")
            if not _is_uint(expected_revision, _UINT64_MAX):
                raise SettingsStoreError("settings-store-revision-invalid")
            if type(transactions) is not list or not 1 <= len(transactions) <= 128:
                raise SettingsStoreError("settings-store-role-transaction-invalid")
            def update(state: dict) -> bool:
                if state["revision"] != expected_revision:
                    raise SettingsStoreError(
                        "settings-store-role-revision-conflict"
                    )
                if len(state["role_transactions"]) + len(transactions) > _MAX_ROLE_TRANSACTIONS:
                    raise SettingsStoreError("settings-store-role-ledger-limit")
                targets = {kind: set(ids) for kind, ids in self._allowed_role_targets.items()}
                for earlier in state["role_transactions"]:
                    _extend_granted_role_targets(targets, earlier)
                normalized = []
                for transaction in transactions:
                    item = _normalize_role_transaction(
                        transaction, allowed_role_targets=targets,
                        allowed_role_item_ids=self._allowed_role_item_ids,
                        invalid_code="settings-store-role-transaction-invalid",
                    )
                    if item['kind'] == 'chapter_map_advance':
                        from v5_server.business.h08_chapter_v2_map import validate_advance_chain
                        try:
                            validate_advance_chain(normalized[-2] if len(normalized) > 1 else None,
                                                   normalized[-1] if normalized else None, item)
                        except ValueError:
                            raise SettingsStoreError('settings-store-role-transaction-invalid') from None
                    if item['kind'] == 'mainline_instance_reward':
                        from v5_server.business.h08_item_grants import validate_mainline_instance_pair
                        try:
                            validate_mainline_instance_pair(normalized[-1] if normalized else None, item)
                        except ValueError:
                            raise SettingsStoreError('settings-store-role-transaction-invalid') from None
                    if item['kind'] == 'pt_scroll_mainline_clear':
                        from v5_server.business import h09_pt_scroll
                        history = state['role_transactions']
                        previous = normalized[-1] if normalized else (history[-1] if history else None)
                        before_previous = (normalized[-2] if len(normalized) > 1 else
                            history[-1] if normalized and history else
                            history[-2] if len(history) > 1 else None)
                        try:
                            h09_pt_scroll.validate_mainline_predecessors(previous, before_previous, item)
                        except ValueError:
                            raise SettingsStoreError('settings-store-role-transaction-invalid') from None
                    if item['kind'] == 'hero_proficiency':
                        from v5_server.business.h07_role_transactions import validate_proficiency_pair
                        try:
                            validate_proficiency_pair(normalized[-1] if normalized else None, item)
                        except ValueError:
                            raise SettingsStoreError('settings-store-role-transaction-invalid') from None
                    normalized.append(item)
                    _extend_granted_role_targets(targets, item)
                previous = (state["role_transactions"][-1]["timestamp"]
                            if state["role_transactions"] else 0)
                for transaction in normalized:
                    if transaction["timestamp"] < previous:
                        raise SettingsStoreError("settings-store-role-transaction-invalid")
                    previous = transaction["timestamp"]
                updated_transactions = [*state["role_transactions"], *normalized]
                candidate = dict(state, role_transactions=updated_transactions)
                _validate_deleted_mail_state(candidate, self._initial_mail_reads)
                from v5_server.business import h08_gm
                try:
                    h08_gm.validate_ledger(
                        updated_transactions, base_mail_ids=self._allowed_mail_ids,
                    )
                except ValueError:
                    raise SettingsStoreError("settings-store-role-transaction-invalid") from None
                state["role_transactions"].extend(copy.deepcopy(normalized))
                return True

            return self._commit(update)

    def commit_daily_sign(
        self,
        day: str,
        reward_id: int,
        reward_num: int,
        *,
        expected_revision: int | None = None,
    ) -> tuple[dict, bool]:
        """Persist one claim for the supplied logical UTC+8 05:00 day."""
        with self._mutex:
            self._ensure_open()
            if not self._enable_daily_sign:
                raise SettingsStoreError("settings-store-daily-sign-disabled")
            if expected_revision is not None and not _is_uint(
                expected_revision, _UINT64_MAX
            ):
                raise SettingsStoreError("settings-store-revision-invalid")
            day = _validate_daily_sign_day(day)
            if (
                type(reward_id) is not int
                or not 1 <= reward_id <= _UINT32_MAX
                or type(reward_num) is not int
                or not 1 <= reward_num <= _UINT32_MAX
            ):
                raise SettingsStoreError("settings-store-daily-sign-invalid")
            if reward_id not in self._allowed_daily_sign_reward_ids:
                raise SettingsStoreError("settings-store-value-not-owned")

            added = False

            def update(state: dict) -> bool:
                nonlocal added
                if (
                    expected_revision is not None
                    and state["revision"] != expected_revision
                ):
                    raise SettingsStoreError("settings-store-value-conflict")
                for claim in state["daily_sign_claims"]:
                    if claim["day"] == day:
                        if (
                            claim["reward_id"] == reward_id
                            and claim["reward_num"] == reward_num
                        ):
                            return False
                        raise SettingsStoreError("settings-store-value-conflict")
                if len(state["daily_sign_claims"]) >= _MAX_DAILY_SIGN_CLAIMS:
                    raise SettingsStoreError("settings-store-daily-sign-full")
                state["daily_sign_claims"] = sorted(
                    [
                        *state["daily_sign_claims"],
                        {
                            "day": day,
                            "reward_id": reward_id,
                            "reward_num": reward_num,
                        },
                    ],
                    key=lambda claim: claim["day"],
                )
                added = True
                return True

            return self._commit(update), added

    def _commit_continuous_reward(
        self,
        claim_list: str,
        claim: dict,
        *,
        reward_fields: tuple[str, ...],
        allowed_reward_ids: set[int],
        expected_revision: int | None,
    ) -> tuple[dict, bool]:
        with self._mutex:
            self._ensure_open()
            if not self._enable_continuous_rewards:
                raise SettingsStoreError("settings-store-continuous-rewards-disabled")
            if expected_revision is not None and not _is_uint(
                expected_revision, _UINT64_MAX
            ):
                raise SettingsStoreError("settings-store-revision-invalid")
            try:
                day = _validate_daily_sign_day(claim.get("day"))
            except SettingsStoreError:
                raise SettingsStoreError("settings-store-continuous-rewards-invalid") from None
            normalized_claim = {"day": day}
            if set(claim) != {"day", *reward_fields}:
                raise SettingsStoreError("settings-store-continuous-rewards-invalid")
            for field in reward_fields:
                value = claim[field]
                if not _is_uint(value, _UINT32_MAX) or value == 0:
                    raise SettingsStoreError("settings-store-continuous-rewards-invalid")
                normalized_claim[field] = value
            if normalized_claim["reward_id"] not in allowed_reward_ids:
                raise SettingsStoreError("settings-store-value-not-owned")

            added = False

            def update(state: dict) -> bool:
                nonlocal added
                if (
                    expected_revision is not None
                    and state["revision"] != expected_revision
                ):
                    raise SettingsStoreError("settings-store-value-conflict")
                for existing in state[claim_list]:
                    if existing["day"] == day:
                        if existing == normalized_claim:
                            return False
                        raise SettingsStoreError("settings-store-value-conflict")
                if len(state[claim_list]) >= _MAX_CONTINUOUS_REWARD_CLAIMS:
                    raise SettingsStoreError("settings-store-continuous-rewards-full")
                state[claim_list] = sorted(
                    [*state[claim_list], normalized_claim],
                    key=lambda stored_claim: stored_claim["day"],
                )
                added = True
                return True

            return self._commit(update), added

    def commit_seven_day_sign(
        self,
        day: str,
        activity_id: int,
        reward_id: int,
        reward_num: int,
        *,
        expected_revision: int | None = None,
    ) -> tuple[dict, bool]:
        return self._commit_continuous_reward(
            "seven_day_sign_claims",
            {
                "day": day,
                "activity_id": activity_id,
                "reward_id": reward_id,
                "reward_num": reward_num,
            },
            reward_fields=("activity_id", "reward_id", "reward_num"),
            allowed_reward_ids=self._allowed_seven_day_reward_ids,
            expected_revision=expected_revision,
        )

    def commit_monthly_card_sign(
        self,
        day: str,
        reward_id: int,
        reward_num: int,
        *,
        expected_revision: int | None = None,
    ) -> tuple[dict, bool]:
        return self._commit_continuous_reward(
            "monthly_card_claims",
            {"day": day, "reward_id": reward_id, "reward_num": reward_num},
            reward_fields=("reward_id", "reward_num"),
            allowed_reward_ids=self._allowed_month_card_reward_ids,
            expected_revision=expected_revision,
        )

    def selection_capabilities(self, state=None):
        if state is None:
            state = self.snapshot()
        return earned_selection_capabilities(
            self._allowed_skins, self._allowed_scenes, state.get("role_transactions", []),
        )

    def commit_scene(self, scene_id: int) -> dict:
        def update(state: dict) -> bool:
            _skins, allowed = self.selection_capabilities(state)
            if (
                type(scene_id) is not int
                or not 1 <= scene_id <= _UINT32_MAX
                or scene_id not in allowed
            ):
                raise SettingsStoreError("settings-store-value-not-owned")
            if state["scene"] == scene_id:
                return False
            state["scene"] = scene_id
            return True

        return self._commit(update)

    def commit_bgm(self, bgm_id: int) -> dict:
        def update(state: dict) -> bool:
            if (
                type(bgm_id) is not int
                or not 1 <= bgm_id <= _UINT32_MAX
                or bgm_id not in self._allowed_bgm
            ):
                raise SettingsStoreError("settings-store-value-not-owned")
            if state["bgm"] == bgm_id:
                return False
            state["bgm"] = bgm_id
            return True

        return self._commit(update)

    def _release_resources(self) -> None:
        error = None
        fd, self._lock_fd = self._lock_fd, None
        if fd is not None:
            try:
                if os.name == "nt":
                    import msvcrt

                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                error = SettingsStoreError("settings-store-io-error")
            finally:
                try:
                    os.close(fd)
                except OSError:
                    error = SettingsStoreError("settings-store-io-error")
        if self._reserved:
            with _ACTIVE_PATHS_LOCK:
                _ACTIVE_PATHS.discard(self._process_key)
            self._reserved = False
        if error is not None:
            raise error

    def close(self) -> None:
        with self._mutex:
            if self._closed:
                return
            self._closed = True
            self._release_resources()

    def __enter__(self):
        with self._mutex:
            self._ensure_open()
            return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
        return False


__all__ = ["MAX_SETTINGS_BYTES", "SettingsStore", "SettingsStoreError"]
