"""Plan or create an isolated current-user instance from a pinned legacy v2 profile.

The importer never copies or writes the formal save. Preview is the default.
Applying requires an explicit private-parent attestation; this program does not
inspect or change ACLs, registry keys, certificates, firewall rules, or clients.
"""
from __future__ import annotations

import argparse
import ast
import base64
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import types
import uuid

ROOT = Path(__file__).resolve().parents[2]
HASH = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)
UUID4 = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\Z", re.ASCII)
SID_COMPONENT = re.compile(r"(?:0|[1-9][0-9]*)\Z", re.ASCII)
CURRENT_USER_FIELDS = {
    "format_version", "installation_id", "strategy", "application_root", "data_root",
    "control_root", "client_root", "client_logs_root", "reference_root", "runtime_root",
    "network_guard_path", "base_certificate_directory", "open_certificate_directory",
    "prior_summary_path", "prior_run_directory", "state_root", "registry_key", "adapter_manifest_path",
    "current_user_sid",
}
LEGACY_DEPLOYMENT_FIELDS = {
    "format_version", "installation_id", "strategy", "application_root", "data_root",
    "control_root", "client_root", "client_logs_root", "reference_root", "lab_root", "runtime_root",
    "account_name", "account_profile", "account_ownership_path", "network_guard_path",
    "base_certificate_directory", "open_certificate_directory", "prior_summary_path", "prior_run_directory",
}
PROFILE_FIELDS_V2 = {
    "format_version", "python", "approved_manifest", "client_plan_template", "launch_files",
    "guard_hashes", "data_root", "store_path", "ttl_seconds", "deployment_instance",
}
PROFILE_FIELDS_V3 = (PROFILE_FIELDS_V2 - {"deployment_instance"}) | {
    "deployment_instance", "client_adapter_manifest",
}
V2_LAUNCH_PATHS = (
    "tools/lab/run_local_service.py", "tools/lab/local_service_binding.py",
    "tools/lab/run_sdk_initialization_login.py", "tools/runtime/build_phase_manifest.py",
    "tools/lab/start-local-service.ps1", "tools/lab/start-client-initialization-login.ps1",
    "Start-Local-Service.bat", "tools/lab/deployment_instance.py", "tools/lab/deployment-instance.ps1",
    "tools/lab/deployment-client-verification.ps1", "tools/lab/client-network-guard.ps1",
)
V3_LAUNCH_PATHS = V2_LAUNCH_PATHS + (
    "tools/lab/current_user_client.py", "tools/lab/current_user_runtime.py",
    "tools/lab/start-current-user-client.ps1", "tools/lab/login_state_policy.py",
)
V4_LAUNCH_PATHS = V3_LAUNCH_PATHS + ("tools/deploy/save_storage.py",)
SQLITE_MODULE_PATHS = {
    "v5_server.business." + name: "v5_server/business/" + name + ".py"
    for name in ("h09_history", "h09_sqlite_schema", "h09_sqlite_store", "h09_state_schema",
                 "h09_state_codec", "h09_state_parts", "h09_runtime_state", "h09_settings_store", "h09_receipts",
                 "h09_confirmed_effects", "h09_actual_login")
}
CORE_BUSINESS_MODULE_PATHS = {
    'v5_server.business.' + name: 'v5_server/business/' + name + '.py'
    for name in ('h09_draw_rules', 'h08_chapter19_map', 'h08_chapter19_rules',
                 'h08_chapter_v2_map', 'h08_chapter_v2_map_rules',
                 'h09_hero_appearance', 'h09_hero_appearance_rules',
                 'h09_resident_music', 'h09_resident_music_rules',
                 'h09_newbie_task_data', 'h09_newbie_lifecycle',
                 'h09_ash', 'h09_ash_data', 'h09_ash_projector', 'h09_ash_adapter',
                 'h09_ash_battle', 'h09_ash_receipts', 'h09_ash_shared_progress',
                 'h09_skuld', 'h09_skuld_data', 'h09_skuld_projector', 'h09_skuld_adapter',
                 'h09_skuld_battle', 'h09_skuld_receipts', 'h09_skuld_shared_progress',
                 'h09_osiris', 'h09_osiris_data', 'h09_osiris_seed', 'h09_osiris_projector', 'h09_osiris_adapter', 'h09_osiris_battle', 'h09_osiris_receipts', 'h09_osiris_shared_progress',
                 'h09_newbie_v3', 'h09_newbie_v3_data', 'h09_newbie_v3_grants', 'h09_newbie_v3_tasks', 'h09_newbie_v3_facts', 'h09_newbie_v3_events', 'h09_newbie_v3_projector', 'h09_newbie_v3_adapter', 'h09_newbie_v3_receipts',
                 'h09_newbie_v3_completion',
    'h09_hodur_data', 'h09_hodur', 'h09_hodur_projector', 'h09_hodur_tasks', 'h09_hodur_adapter', 'h09_hodur_battle', 'h09_hodur_receipts',
    'h09_tower_data', 'h09_tower', 'h09_tower_grants', 'h09_tower_projector', 'h09_tower_tasks', 'h09_tower_adapter', 'h09_tower_battle', 'h09_tower_receipts',
    'h09_teaching_data', 'h09_teaching_player', 'h09_teaching_progress', 'h09_teaching_owner', 'h09_teaching_tasks', 'h09_teaching_adapter', 'h09_teaching_battle', 'h09_teaching_receipts',
    'h09_birthday_rules',
    'h09_profile_expiry',
    'h09_core_verification_data', 'h09_core_verification_grants', 'h09_core_normal',
    'h09_core_normal_projector', 'h09_core_normal_receipts', 'h09_core_normal_adapter', 'h09_core_normal_battle',
    'h09_core_verification_conditions', 'h09_core_challenge_scope', 'h09_core_challenge',
    'h09_core_challenge_projector', 'h09_core_challenge_adapter', 'h09_core_challenge_battle',
                 'h09_dream_advance_rules', 'h09_dream_normal_data', 'h09_dream_normal_rules', 'h09_mythic_normal_rules', 'h09_newbie_sign',
                 'h09_warchess', 'h09_warchess_rules', 'h09_warchess_hex_rules', 'h09_warchess_data_rules',
                 'h09_warchess_data_maps_a', 'h09_warchess_data_maps_b',
                 'h09_warchess_adapter', 'h09_warchess_battle',
                 'h09_backhome_skill_rules', 'h09_backhome_skills', 'h09_canteen_human',
                 'h09_canteen_human_receipts', 'h09_canteen_staff',
                 'h09_polyhedron', 'h09_polyhedron_rules', 'h09_polyhedron_data_contract',
                 'h09_polyhedron_data_cfg', 'h09_polyhedron_data_catalog', 'h09_polyhedron_data_trials',
                 'h09_polyhedron_projector', 'h09_polyhedron_adapter', 'h09_polyhedron_receipts', 'h09_polyhedron_battle',
                 'h09_polyhedron_task_rules', 'h09_pinball', 'h09_pinball_rules',
                 'h09_pinball_projector', 'h09_pinball_adapter', 'h09_pinball_receipts', 'h09_pinball_task_rules',
                 'h09_dorm_skill_effects', 'h09_pinball_battle_rules', 'h09_pinball_battle', 'h09_chapter_empty_team',
                 'h09_rogueteam_activity_rules', 'h09_rogueteam_intents',
                 'h09_rogueteam_outside', 'h09_rogueteam_point_rules',
                 'h09_rogueteam_progression', 'h09_rogueteam_progression_data',
                 'h09_rogueteam_projector', 'h09_rogueteam_random',
                 'h09_rogueteam_receipts', 'h09_rogueteam_adapter',
                 'h09_rogueteam_rules', 'h09_rogueteam_data', 'h09_rogueteam_event_data',
                 'h09_rogueteam', 'h09_rogueteam_events', 'h09_rogueteam_pool301',
                 'h09_rogueteam_heroes', 'h09_rogueteam_trial_rules', 'h09_rogueteam_controls',
                 'h09_rogueteam_preparation', 'h09_rogueteam_tactics', 'h09_rogueteam_tactic_bag',
                 'h09_rogueteam_task_data', 'h09_rogueteam_task_rules', 'h09_rogueteam_active',
                 'h09_rogueteam_run_state', 'h09_rogueteam_run_actions', 'h09_rogueteam_shared_progress',
                 'h09_rogueteam_run_facts', 'h09_rogueteam_presentation', 'h09_rogueteam_battle_actions',
                 'h09_rogueteam_window_actions', 'h09_rogueteam_player', 'h09_rogueteam_battle',
                 'h09_rogueteam_room_actions', 'h09_birthday_mail',
                 'h09_vehicle_ball', 'h09_vehicle_ball_adapter', 'h09_vehicle_ball_data',
                 'h09_vehicle_ball_projector', 'h09_vehicle_ball_receipts', 'h09_vehicle_ball_rules', 'h09_vehicle_ball_task_rules',
                 'h09_summer_pub', 'h09_summer_pub_adapter', 'h09_summer_pub_battle', 'h09_summer_pub_data',
                 'h09_summer_pub_projector', 'h09_summer_pub_receipts', 'h09_summer_pub_tasks', 'h09_summer_pub_teams',
                 'h08_chapter_eleven_rules', 'h08_ordinary_chapters',
    'h09_kadas_adapter', 'h09_kadas_data', 'h09_kadas_projector', 'h09_kadas_race', 'h09_kadas_task_rules',
    'h09_autochess_adapter', 'h09_autochess_battle', 'h09_autochess_combat',
    'h09_autochess_combat_data', 'h09_autochess_enemy', 'h09_autochess_enemy_data',
    'h09_autochess_positions', 'h09_autochess_preparation', 'h09_autochess_progress',
    'h09_autochess_progress_data', 'h09_autochess_projector', 'h09_autochess_props',
    'h09_autochess_receipts', 'h09_autochess_round', 'h09_autochess_session',
    'h09_autochess_shop', 'h09_autochess_shop_data',
    'h09_summer_board_activity', 'h09_summer_board_adapter', 'h09_summer_board_battle',
    'h09_summer_board_board', 'h09_summer_board_chance', 'h09_summer_board_data',
    'h09_summer_board_games', 'h09_summer_board_movement', 'h09_summer_board_nested',
    'h09_summer_board_npc', 'h09_summer_board_points', 'h09_summer_board_progress',
    'h09_summer_board_projector', 'h09_summer_board_props', 'h09_summer_board_session',
    'h09_summer_board_support',
                 'h09_quanzhou', 'h09_quanzhou_adapter', 'h09_quanzhou_battle', 'h09_quanzhou_data',
                 'h09_quanzhou_projector', 'h09_quanzhou_receipts', 'h09_quanzhou_trial_data',
                 'h09_quanzhou_contract_data',
                 'h09_rogue_card_adapter', 'h09_rogue_card_data', 'h09_rogue_card_projector',
                 'h09_rogue_card_receipts', 'h09_rogue_card_rules', 'h09_rogue_card_task_rules', 'h09_profile_expiry_notices',
                 'h09_sphero_adapter', 'h09_sphero_battle', 'h09_sphero_data',
                 'h09_sphero_leisure_data', 'h09_sphero_projector', 'h09_sphero_receipts',
                 'h08_return_rewards', 'h08_return_rewards_rules',
    'h09_pt_scroll', 'h09_pt_scroll_battle', 'h09_pt_scroll_data', 'h09_pt_scroll_rules', 'h08_idol_rank', 'h08_idol_weekly', 'h09_rhythm_game', 'h09_limited_draw', 'h09_limited_draw_data',
    'h09_cultivate_data', 'h09_cultivate_hero', 'h09_cultivate_adapter', 'h09_canteen_manual_receipts', 'h09_draw_regression_tasks', 'h09_local_orders')
}
PROVENANCE_TOOLS = (
    "tools/lab/initialize-client-sdk-cache.ps1", "tools/lab/client-certificate-trust.ps1",
    "tools/lab/client-startup-certificate-trust.ps1",
)
PROVENANCE_TEMPLATE_FIELDS = {
    "tools/lab/initialize-client-sdk-cache.ps1": "cache_initializer_sha256",
    "tools/lab/client-certificate-trust.ps1": "trust_tool_sha256",
    "tools/lab/client-startup-certificate-trust.ps1": "open_trust_tool_sha256",
}
GUARD_NAMES = {
    "SDK-cache-ownership.json", "local-sdk-cache-seed.json", "local-initialization-session.json",
    "local-hall-seed-v5.json", "h07-content-config-v5.json", "sdk-initialization-login-config.json",
}
PRIOR_NAMES = ("profile-probe.json", "helper-status.json", "client-observation.json")
DATA_ARTIFACT_PATHS = {
    "sdk_token_response": "sdk-token-response.json", "local_mix_identity": "local-mix-identity-v2.json",
    "local_session_config": "local-initialization-session.json", "content_config": "h07-content-config-v5.json",
    "seed": "local-hall-seed-v5.json", "login_plan": "h07-login-plan-v5.json",
    "settings_store_config": "h07-settings-store-config-v7.json",
    "navigation_catalog": "h07-navigation-catalog-v4-supplies-20261022.json",
    "progression_catalog": "h07-progression-catalog-v1.json",
    "voice_package_list": "voice_package_list_307_321.bytes",
    "voice_hash_ja": "voice_hash_ja_30700321.bytes", "voice_hash_zh": "voice_hash_zh_30700321.bytes",
}
HEALTH_ROLES = {
    "sdk_token_response": "sdk_token_response_sha256", "local_mix_identity": "local_mix_identity_sha256",
    "local_session_config": "local_session_config_sha256", "schema": "schema_sha256",
    "voice_package_list": "voice_package_list_sha256", "voice_hash_ja": "voice_hash_ja_sha256",
    "voice_hash_zh": "voice_hash_zh_sha256", "content_config": "content_config_sha256",
    "seed": "seed_sha256", "login_plan": "login_plan_sha256",
    "settings_store_config": "settings_store_config_sha256", "navigation_catalog": "navigation_catalog_sha256",
    "progression_catalog": "progression_catalog_sha256",
}
SUPPORTED_CLIENT_POLICY = "tools/lab/client-network-guard.ps1"
MODULE_NAME = re.compile(r"v5_server(?:\.[A-Za-z0-9_]+)*\Z", re.ASCII)
MAX_PROFILE_BYTES = 128 * 1024
MAX_JSON_BYTES = 16 * 1024 * 1024
MAX_RUNTIME_FILES = 100_000
MAX_TOTAL_COPY_BYTES = 32 * 1024 * 1024 * 1024
MAX_SINGLE_COPY_BYTES = 2 * 1024 * 1024 * 1024


def fail(code: str) -> None:
    raise ValueError(code)


def _pairs(rows):
    result = {}
    for key, value in rows:
        if key in result:
            fail("duplicate-json-key")
        result[key] = value
    return result


def parse_json(raw: bytes, limit: int = MAX_JSON_BYTES):
    if type(raw) is not bytes or len(raw) > limit:
        fail("json-size-invalid")
    try:
        return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_pairs,
                          parse_constant=lambda _value: fail("invalid-json-number"))
    except (UnicodeError, ValueError, RecursionError):
        fail("invalid-json")


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _as_absolute(value) -> Path:
    if type(value) is not str or not value or "\x00" in value:
        fail("path-invalid")
    path = Path(value)
    if (not path.is_absolute() or ".." in path.parts or str(path) != value
            or (os.name == "nt" and (value.startswith(("\\\\", "//")) or not path.drive))):
        fail("path-invalid")
    return path


def _check_plain_components(path: Path) -> None:
    for part in (path, *path.parents):
        try:
            info = part.lstat()
        except OSError:
            fail("path-unavailable")
        if part.is_symlink() or getattr(info, "st_file_attributes", 0) & 0x400:
            fail("reparse-path")


def existing_path(value, *, directory: bool = False) -> Path:
    path = _as_absolute(str(value))
    _check_plain_components(path)
    try:
        if path.resolve(strict=True) != path or (not path.is_dir() if directory else not path.is_file()):
            fail("path-invalid")
    except OSError:
        fail("path-unavailable")
    return path


def read_stable(path: Path, limit: int) -> bytes:
    path = existing_path(path)
    try:
        with path.open("rb") as stream:
            before = os.fstat(stream.fileno())
            if before.st_size < 0 or before.st_size > limit:
                fail("input-size-invalid")
            raw = stream.read(before.st_size + 1)
            after = os.fstat(stream.fileno())
        final = path.lstat()
    except OSError:
        fail("input-unavailable")
    identity = lambda value: (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns)
    if (len(raw) != before.st_size or identity(before) != identity(after)
            or identity(before) != identity(final)):
        fail("input-drift")
    return raw


def digest_file(path: Path) -> str:
    path = existing_path(path)
    result = hashlib.sha256()
    try:
        with path.open("rb") as stream:
            before = os.fstat(stream.fileno())
            while True:
                block = stream.read(1024 * 1024)
                if not block:
                    break
                result.update(block)
            after = os.fstat(stream.fileno())
        final = path.lstat()
    except OSError:
        fail("input-unavailable")
    identity = lambda value: (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns)
    if identity(before) != identity(after) or identity(before) != identity(final):
        fail("input-drift")
    return result.hexdigest()


def verified_file(spec) -> tuple[Path, str]:
    if (type(spec) is not dict or set(spec) != {"path", "sha256"}
            or type(spec["sha256"]) is not str or not HASH.fullmatch(spec["sha256"])
            or type(spec["path"]) is not str):
        fail("file-binding-invalid")
    path = existing_path(spec["path"])
    actual = digest_file(path)
    if actual != spec["sha256"]:
        fail("file-binding-changed")
    return path, actual


def _within(path: Path, root: Path, *, strict: bool = False) -> bool:
    try:
        relative = path.relative_to(root)
    except ValueError:
        return False
    return not strict or relative.parts != ()


def validate_destination(value) -> Path:
    destination = _as_absolute(value)
    parent = existing_path(destination.parent, directory=True)
    if destination == parent or os.path.lexists(destination):
        fail("destination-exists")
    try:
        if destination.resolve(strict=False) != destination:
            fail("destination-noncanonical")
    except OSError:
        fail("destination-invalid")
    return destination


def _path_overlaps(left: Path, right: Path) -> bool:
    left_norm = os.path.normcase(str(left)).rstrip("\\/").casefold()
    right_norm = os.path.normcase(str(right)).rstrip("\\/").casefold()
    separator = os.sep.casefold()
    return (left_norm == right_norm or left_norm.startswith(right_norm + separator)
            or right_norm.startswith(left_norm + separator))


def assert_destination_disjoint(destination: Path, protected: list[Path]) -> None:
    for path in protected:
        if _path_overlaps(destination, path):
            fail("destination-overlaps-input")


def assert_local_low_disjoint(destination: Path, state_root: Path, source_namespace: Path) -> None:
    if _path_overlaps(destination, source_namespace) or _path_overlaps(state_root, source_namespace):
        fail("state-overlaps-original-game-namespace")


def _valid_sid(value) -> bool:
    if type(value) is not str or not value.isascii() or len(value) > 183:
        return False
    parts = value.split("-")
    if len(parts) < 4 or parts[:2] != ["S", "1"] or len(parts) > 18:
        return False
    if any(not SID_COMPONENT.fullmatch(part) for part in parts[2:]):
        return False
    try:
        authority = int(parts[2])
        subauthorities = [int(part) for part in parts[3:]]
    except ValueError:
        return False
    return authority <= 0xFFFFFFFFFFFF and all(part <= 0xFFFFFFFF for part in subauthorities)


def current_token_sid() -> str:
    if os.name != "nt":
        fail("windows-token-required")

    class SID_AND_ATTRIBUTES(ctypes.Structure):
        _fields_ = [("Sid", ctypes.c_void_p), ("Attributes", wintypes.DWORD)]

    class TOKEN_USER(ctypes.Structure):
        _fields_ = [("User", SID_AND_ATTRIBUTES)]

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi32.OpenProcessToken.restype = wintypes.BOOL
    advapi32.GetTokenInformation.argtypes = [
        wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
    ]
    advapi32.GetTokenInformation.restype = wintypes.BOOL
    advapi32.ConvertSidToStringSidW.argtypes = [wintypes.LPVOID, ctypes.POINTER(wintypes.LPWSTR)]
    advapi32.ConvertSidToStringSidW.restype = wintypes.BOOL
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.LocalFree.argtypes = [wintypes.LPVOID]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), 0x0008, ctypes.byref(token)):
        fail("token-open-failed")
    sid_text = wintypes.LPWSTR()
    try:
        size = wintypes.DWORD()
        advapi32.GetTokenInformation(token, 1, None, 0, ctypes.byref(size))
        if not size.value:
            fail("token-user-unavailable")
        buffer = ctypes.create_string_buffer(size.value)
        if not advapi32.GetTokenInformation(token, 1, buffer, size, ctypes.byref(size)):
            fail("token-user-unavailable")
        user = ctypes.cast(buffer, ctypes.POINTER(TOKEN_USER)).contents
        if not advapi32.ConvertSidToStringSidW(user.User.Sid, ctypes.byref(sid_text)):
            fail("token-sid-unavailable")
        result = ctypes.wstring_at(sid_text)
    finally:
        if sid_text:
            kernel32.LocalFree(sid_text)
        kernel32.CloseHandle(token)
    if not _valid_sid(result):
        fail("token-sid-invalid")
    return result


def current_local_low_game_namespace() -> Path:
    if os.name != "nt":
        fail("windows-known-folder-required")
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    ole32 = ctypes.WinDLL("ole32", use_last_error=True)
    shell32.SHGetKnownFolderPath.argtypes = [
        wintypes.LPVOID, wintypes.DWORD, wintypes.HANDLE, ctypes.POINTER(wintypes.LPWSTR),
    ]
    shell32.SHGetKnownFolderPath.restype = ctypes.c_long
    ole32.CoTaskMemFree.argtypes = [wintypes.LPVOID]
    folder_id = ctypes.create_string_buffer(uuid.UUID("A520A1A4-1780-4FF6-BD18-167343C5AF16").bytes_le, 16)
    value = wintypes.LPWSTR()
    if shell32.SHGetKnownFolderPath(folder_id, 0, None, ctypes.byref(value)) != 0 or not value.value:
        fail("known-folder-unavailable")
    try:
        low = existing_path(value.value, directory=True)
    finally:
        ole32.CoTaskMemFree(value)
    path = low
    for part in ("yongshi", "AetherGazer"):
        path = path / part
        if os.path.lexists(path):
            try:
                info = path.lstat()
            except OSError:
                fail("source-game-namespace-unavailable")
            if (path.is_symlink() or getattr(info, "st_file_attributes", 0) & 0x400
                    or not path.is_dir()):
                fail("source-game-namespace-kind-invalid")
    return path


def _add_copy(copies: dict[str, dict], source: Path, target: Path, expected: str | None = None) -> None:
    source = existing_path(source)
    actual = digest_file(source)
    if expected is not None and actual != expected:
        fail("file-binding-changed")
    try:
        size = source.stat().st_size
    except OSError:
        fail("input-unavailable")
    if size > MAX_SINGLE_COPY_BYTES:
        fail("copy-file-size-limit")
    key = os.path.normcase(str(target))
    previous = copies.get(key)
    if previous is not None:
        if previous["sha256"] != actual:
            fail("destination-collision")
        return
    copies[key] = {"source": source, "target": target, "sha256": actual, "size": size}


def _strict_uuid4(value) -> str:
    if type(value) is not str or not UUID4.fullmatch(value):
        fail("installation-id-invalid")
    return value


def make_current_layout(destination: Path, source_layout: dict, installation_id: str, sid: str,
                        client_root: str | None = None) -> dict:
    installation_id = _strict_uuid4(installation_id)
    if not _valid_sid(sid):
        fail("sid-invalid")
    if type(source_layout) is not dict or set(source_layout) != LEGACY_DEPLOYMENT_FIELDS:
        fail("legacy-deployment-invalid")
    if (source_layout.get("format_version") != 1 or source_layout.get("strategy") != "legacy-account"
            or source_layout.get("installation_id") is None):
        fail("legacy-deployment-invalid")
    destination = Path(destination)
    selected_client_root_text = (str(existing_path(client_root, directory=True)) if client_root is not None
                                 else source_layout["client_root"])
    app = destination / "application"
    data = destination / "data"
    control = destination / "control"
    reference = destination / "reference"
    state = data / "client-state" / installation_id
    layout = {
        "format_version": 2,
        "installation_id": installation_id,
        "strategy": "current-user-lightweight",
        "application_root": str(app),
        "data_root": str(data),
        "control_root": str(control),
        "client_root": selected_client_root_text,
        "client_logs_root": str(destination / "client-logs"),
        "reference_root": str(reference),
        "runtime_root": str(destination / "runtime"),
        "network_guard_path": str(reference / "ownership" / "network_guard_path.json"),
        "base_certificate_directory": str(reference / "ownership" / "base-certificate"),
        "open_certificate_directory": str(reference / "ownership" / "open-certificate"),
        "prior_summary_path": str(reference / "prior" / "summary.json"),
        "prior_run_directory": str(reference / "prior"),
        "state_root": str(state),
        "registry_key": "Software\\AGLocal\\Instances\\" + installation_id + "\\PlayerPrefs",
        "adapter_manifest_path": str(app / "tools" / "launcher" / "native" / "adapter-manifest.json"),
        "current_user_sid": sid,
    }
    if set(layout) != CURRENT_USER_FIELDS:
        fail("current-layout-fields-invalid")
    if (layout["registry_key"] != f"Software\\AGLocal\\Instances\\{installation_id}\\PlayerPrefs"
            or Path(layout["state_root"]) != Path(layout["data_root"]) / "client-state" / installation_id
            or not _within(Path(layout["state_root"]), Path(layout["data_root"]), strict=True)
            or not _within(Path(layout["adapter_manifest_path"]), Path(layout["application_root"]), strict=True)):
        fail("current-layout-binding-invalid")
    if any(field in layout for field in ("account_name", "account_profile", "account_ownership_path", "lab_root")):
        fail("current-layout-legacy-field")
    return layout


def _ast_named_value(tree: ast.AST, name: str):
    rows = []
    for node in getattr(tree, "body", []):
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(isinstance(target, ast.Name) and target.id == name for target in targets):
                rows.append(node.value)
    if len(rows) != 1:
        fail("source-constant-contract-invalid")
    return rows[0]


def _tuple_constant(node, assignments: dict[str, ast.AST]):
    if isinstance(node, ast.Name):
        if node.id not in assignments:
            fail("source-constant-contract-invalid")
        return _tuple_constant(assignments[node.id], assignments)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _tuple_constant(node.left, assignments) + _tuple_constant(node.right, assignments)
    if isinstance(node, (ast.Tuple, ast.List)):
        values = []
        for child in node.elts:
            value = _tuple_constant(child, assignments)
            values.extend(value if isinstance(value, tuple) else (value,))
        return tuple(values)
    if isinstance(node, ast.Constant) and type(node.value) is str:
        return node.value
    fail("source-constant-contract-invalid")


def workspace_contract(*, sqlite: bool = False) -> tuple[tuple[str, ...], dict[str, str], str]:
    service_path = ROOT / "tools/lab/run_local_service.py"
    service_tree = ast.parse(read_stable(service_path, 2 * 1024 * 1024))
    names = ("LAUNCH_PATHS", "V2_LAUNCH_PATHS", "V3_LAUNCH_PATHS", "V4_LAUNCH_PATHS")
    assignments = {name: _ast_named_value(service_tree, name) for name in names}
    launch_paths = _tuple_constant(assignments["V4_LAUNCH_PATHS" if sqlite else "V3_LAUNCH_PATHS"], assignments)
    if len(set(launch_paths)) != len(launch_paths) or set(launch_paths) != set(V4_LAUNCH_PATHS if sqlite else V3_LAUNCH_PATHS):
        fail("workspace-v3-launch-set-invalid")
    module_path = ROOT / "tools/lab/run_sdk_initialization_login.py"
    module_tree = ast.parse(read_stable(module_path, 2 * 1024 * 1024))
    expected_modules = ast.literal_eval(_ast_named_value(module_tree, "MODULE_PATHS"))
    if (type(expected_modules) is not dict or not expected_modules
            or any(type(name) is not str or type(path) is not str for name, path in expected_modules.items())):
        fail("module-contract-invalid")
    if any(expected_modules.get(name) != path for name, path in SQLITE_MODULE_PATHS.items()):
        fail("sqlite-module-contract-invalid")
    if any(expected_modules.get(name) != path for name, path in CORE_BUSINESS_MODULE_PATHS.items()):
        fail('core-module-contract-invalid')
    policy = read_stable(ROOT / SUPPORTED_CLIENT_POLICY, 512 * 1024).decode("utf-8-sig")
    pattern = re.compile(r"@\{Name='game';\s*Path=\(Join-Path \$taskRoot 'AetherGazer\.exe'\);\s*SHA='([0-9a-f]{64})'\}")
    matches = pattern.findall(policy)
    if len(matches) != 1:
        fail("supported-client-policy-invalid")
    return launch_paths, expected_modules, matches[0]


def select_source_modules(expected_modules, source_modules, updates, *, allow_upgrade=False):
    """Recognize only complete published closures; require every added pin."""
    expected, actual = set(expected_modules), set(source_modules)
    if actual == expected:
        return expected_modules, set()
    legacy_core = expected - set(CORE_BUSINESS_MODULE_PATHS)
    candidates = [legacy_core, legacy_core - {'v5_server.business.h09_actual_login'},
                  legacy_core - set(SQLITE_MODULE_PATHS)]
    previous = expected - {'v5_server.business.h09_local_orders'}
    candidates.append(previous)
    previous = previous - {'v5_server.business.h09_draw_regression_tasks'}
    candidates.append(previous)
    previous = previous - {
        'v5_server.business.h09_cultivate_data', 'v5_server.business.h09_cultivate_hero',
        'v5_server.business.h09_cultivate_adapter', 'v5_server.business.h09_canteen_manual_receipts',
    }
    candidates.append(previous)
    previous = previous - {'v5_server.business.h08_ordinary_chapters'}
    candidates.append(previous)
    previous = previous - {'v5_server.business.h08_idol_rank', 'v5_server.business.h08_idol_weekly', 'v5_server.business.h09_rhythm_game', 'v5_server.business.h09_limited_draw', 'v5_server.business.h09_limited_draw_data'}
    candidates.append(previous)
    for prefix in ('h09_pt_scroll', 'h08_return_rewards', 'h09_sphero_', 'h09_profile_expiry_notices', 'h09_rogue_card_', 'h09_quanzhou', 'h09_summer_board_', 'h09_autochess_', 'h09_kadas',
                   'h08_chapter_eleven_rules', 'h09_summer_pub', 'h09_vehicle_ball',
                   'h09_birthday_mail', 'h09_birthday_rules'):
        previous = {name for name in previous
                    if not name.startswith('v5_server.business.' + prefix)}
        candidates.append(previous)
    if actual not in candidates:
        fail('workspace-source-contract-mismatch')
    additions = expected - actual
    requested = set(updates or {})
    if allow_upgrade and additions & requested:
        if not additions <= requested:
            fail('workspace-module-upgrade-incomplete')
        return expected_modules, additions
    return {name:path for name,path in expected_modules.items() if name in actual}, set()


def _run_sqlite_reader(arguments: list[str]) -> bytes:
    process = subprocess.Popen(arguments, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL,
                               creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    captured = []
    def read_output():
        raw = process.stdout.read(16 * 1024 + 1)
        captured.append(raw)
        if len(raw) > 16 * 1024:
            try:
                process.kill()
            except ProcessLookupError:
                pass
    reader = threading.Thread(target=read_output, daemon=True)
    reader.start()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
        raise
    finally:
        reader.join(timeout=2)
        process.stdout.close()
    if reader.is_alive() or process.returncode != 0 or not captured or len(captured[0]) > 16 * 1024:
        fail("sqlite-reference-invalid")
    return captured[0]


def inspect_sqlite_reference(profile_path: Path, profile_sha256: str, profile: dict, app_root: Path) -> dict:
    """Inspect a pinned existing v4 save without copying, rewriting or activating it."""
    if (type(profile) is not dict or profile.get("format_version") != 4
            or profile.get("store_kind") != "sqlite-events-v1"):
        fail("sqlite-reference-profile-invalid")
    helper = existing_path(app_root / "tools/deploy/save_storage.py")
    pin = profile.get("launch_files", {}).get("tools/deploy/save_storage.py")
    if type(pin) is not str or not HASH.fullmatch(pin) or digest_file(helper) != pin:
        fail("sqlite-helper-pin-invalid")
    interpreter, _ = verified_file(profile.get("python"))
    try:
        raw = _run_sqlite_reader([str(interpreter), "-I", "-S", "-B", "-X", "utf8", str(helper),
                                  "--profile", str(profile_path), "--profile-sha", profile_sha256])
        value = parse_json(raw, 16 * 1024)
    except (OSError, subprocess.SubprocessError, ValueError):
        fail("sqlite-reference-invalid")
    if (type(value) is not dict or set(value) != {"verified", "revision", "transactionCount", "updatedAt"}
            or value["verified"] is not True or type(value["revision"]) is not int
            or not 0 <= value["revision"] <= 2**53 - 1 or type(value["transactionCount"]) is not int
            or not 0 <= value["transactionCount"] <= 2**53 - 1 or type(value["updatedAt"]) is not str):
        fail("sqlite-reference-invalid")
    return value


def require_source_runtime(profile: dict) -> None:
    python_spec = profile.get("python")
    if type(python_spec) is not dict or type(python_spec.get("path")) is not str:
        fail("source-python-binding-invalid")
    try:
        interpreter = Path(sys.executable).resolve(strict=True)
        expected = Path(python_spec["path"]).resolve(strict=True)
    except OSError:
        fail("source-python-unavailable")
    if (interpreter != expected or sys.flags.isolated != 1 or not sys.dont_write_bytecode
            or getattr(sys.flags, "utf8_mode", 0) != 1):
        fail("source-python-flags-invalid")


def load_source_profile(source_profile: str, expected_sha256: str, *, enforce_source_runtime: bool = True) -> dict:
    profile_path = existing_path(source_profile)
    profile_raw = read_stable(profile_path, MAX_PROFILE_BYTES)
    profile_sha = sha256_bytes(profile_raw)
    if type(expected_sha256) is not str or not HASH.fullmatch(expected_sha256) or profile_sha != expected_sha256:
        fail("source-profile-hash-mismatch")
    preliminary = parse_json(profile_raw, MAX_PROFILE_BYTES)
    if (type(preliminary) is not dict or set(preliminary) != PROFILE_FIELDS_V2
            or type(preliminary.get("format_version")) is not int or preliminary["format_version"] != 2
            or type(preliminary.get("deployment_instance")) is not dict
            or type(preliminary.get("launch_files")) is not dict
            or type(preliminary["launch_files"].get("tools/lab/run_local_service.py")) is not str):
        fail("source-profile-v2-required")
    if enforce_source_runtime:
        require_source_runtime(preliminary)
    store_path = existing_path(preliminary.get("store_path"))
    store_sha_before_loader = digest_file(store_path)

    source_control = profile_path.parent
    if source_control.name.lower() != "control":
        fail("source-layout-location-invalid")
    source_instance = source_control.parent
    source_app = existing_path(source_instance / "application", directory=True)
    loader_path = existing_path(source_app / "tools/lab/run_local_service.py")
    loader_expected = preliminary["launch_files"]["tools/lab/run_local_service.py"]
    if not HASH.fullmatch(loader_expected) or digest_file(loader_path) != loader_expected:
        fail("source-loader-pin-mismatch")

    # The source loader is executed as pinned bytes with the original __file__,
    # so its ROOT and deployment checks remain bound to the source application.
    loader_raw = read_stable(loader_path, 2 * 1024 * 1024)
    loader = types.ModuleType("verified_source_run_local_service")
    loader.__file__ = str(loader_path)
    exec(compile(loader_raw, str(loader_path), "exec"), loader.__dict__)
    try:
        loaded_profile, approved, template_raw, loaded_sha = loader.load_profile(str(profile_path))
        source_layout = loader._deployment(loaded_profile)
    except Exception:
        fail("source-profile-loader-rejected")
    if digest_file(store_path) != store_sha_before_loader:
        fail("formal-store-changed-during-load")
    if loaded_sha != profile_sha or loaded_profile != preliminary:
        fail("source-profile-drift")
    if (type(source_layout) is not dict or set(source_layout) != LEGACY_DEPLOYMENT_FIELDS
            or type(source_layout.get("format_version")) is not int or source_layout["format_version"] != 1
            or source_layout.get("strategy") != "legacy-account"
            or source_layout.get("application_root") != str(source_app)
            or source_layout.get("control_root") != str(source_control)
            or source_layout.get("data_root") != loaded_profile.get("data_root")):
        fail("source-deployment-v1-required")
    if (type(approved) is not dict or approved.get("format_version") != 3
            or approved.get("phase") != "initialization"
            or approved.get("entry") != "v5_server.business.h07_local_initialization"
            or type(approved.get("runtime")) is not dict
            or type(approved.get("modules")) is not dict or type(approved.get("artifacts")) is not dict):
        fail("source-approved-manifest-invalid")
    template = parse_json(template_raw, 128 * 1024)
    if type(template) is not dict or len(template) != 38:
        fail("source-plan-template-invalid")
    approved_path, approved_sha = verified_file(loaded_profile["approved_manifest"])
    deployment_path, deployment_sha = verified_file(loaded_profile["deployment_instance"])
    if loaded_profile.get("store_path") != str(store_path):
        fail("source-store-path-changed")
    store_sha = store_sha_before_loader
    if (not _within(approved_path, source_control, strict=True) or deployment_path.parent != source_control
            or not _within(profile_path, source_control)):
        fail("source-control-location-invalid")
    return {
        "profile_path": profile_path,
        "profile_raw": profile_raw,
        "profile_sha256": profile_sha,
        "profile": loaded_profile,
        "approved_path": approved_path,
        "approved_sha256": approved_sha,
        "approved": approved,
        "deployment_path": deployment_path,
        "deployment_sha256": deployment_sha,
        "source_layout": source_layout,
        "template_raw": template_raw,
        "template": template,
        "source_control": source_control,
        "source_app": source_app,
        "source_data": existing_path(source_layout["data_root"], directory=True),
        "source_reference": existing_path(source_layout["reference_root"], directory=True),
        "source_runtime": existing_path(source_layout["runtime_root"], directory=True),
        "store_path": store_path,
        "store_sha256": store_sha,
    }


def _register_copy(copies: dict[str, dict], source: Path, target: Path,
                   expected_sha256: str, size: int) -> None:
    key = os.path.normcase(str(target))
    previous = copies.get(key)
    if previous is not None:
        if previous["sha256"] != expected_sha256:
            fail("destination-collision")
        return
    if type(expected_sha256) is not str or not HASH.fullmatch(expected_sha256):
        fail("file-binding-invalid")
    if type(size) is not int or size < 0 or size > MAX_SINGLE_COPY_BYTES:
        fail("copy-file-size-limit")
    copies[key] = {"source": source, "target": target, "sha256": expected_sha256, "size": size}


def _safe_relative_app_path(value: str) -> Path:
    if (type(value) is not str or not value or value.startswith(("/", "\\"))
            or "\\" in value or ":" in value or "\x00" in value):
        fail("application-relative-path-invalid")
    parts = value.split("/")
    if any(part in ("", ".", "..") for part in parts):
        fail("application-relative-path-invalid")
    return Path(*parts)


def _copy_and_record(copies: dict[str, dict], source: Path, target: Path,
                     expected: str | None = None) -> str:
    _add_copy(copies, source, target, expected)
    row = copies[os.path.normcase(str(target))]
    return row["sha256"]


def _check_prior_evidence(source_layout: dict, template: dict, copies: dict, destination: Path) -> str:
    summary_path = existing_path(source_layout["prior_summary_path"])
    summary_raw = read_stable(summary_path, MAX_JSON_BYTES)
    summary_sha = sha256_bytes(summary_raw)
    if summary_sha != template.get("prior_summary_sha256"):
        fail("prior-summary-hash-mismatch")
    summary = parse_json(summary_raw)
    records = summary.get("input_records") if type(summary) is dict else None
    if type(records) is not list:
        fail("prior-records-invalid")
    selected = [row for row in records if type(row) is dict and row.get("name") in PRIOR_NAMES]
    if len(selected) != len(PRIOR_NAMES) or {row.get("name") for row in selected} != set(PRIOR_NAMES):
        fail("prior-records-invalid")
    source_run = existing_path(source_layout["prior_run_directory"], directory=True)
    for row in selected:
        expected = row.get("sha256")
        if type(expected) is not str or not HASH.fullmatch(expected):
            fail("prior-record-hash-invalid")
        _add_copy(copies, source_run / row["name"], destination / "reference" / "prior" / row["name"], expected)
    _add_copy(copies, summary_path, destination / "reference" / "prior" / "summary.json",
              template["prior_summary_sha256"])
    return summary_sha


def _certificate_evidence(source_layout: dict, template: dict, copies: dict, destination: Path) -> None:
    expected_rows = (
        ("base_certificate_directory", "base-certificate", "server-cert.cer", "certificate_der_sha256"),
        ("base_certificate_directory", "base-certificate", "trust-ownership.json", "trust_ownership_sha256"),
        ("open_certificate_directory", "open-certificate", "server-cert.cer", "open_certificate_der_sha256"),
        ("open_certificate_directory", "open-certificate", "trust-ownership.json", "open_trust_ownership_sha256"),
    )
    for source_field, target_dir, name, template_field in expected_rows:
        source_dir = existing_path(source_layout[source_field], directory=True)
        expected = template.get(template_field)
        if type(expected) is not str or not HASH.fullmatch(expected):
            fail("certificate-evidence-pin-invalid")
        _add_copy(copies, source_dir / name,
                  destination / "reference" / "ownership" / target_dir / name, expected)


def _supported_client_sha(source_layout: dict, expected: str, client_root: Path | None = None) -> str:
    if not HASH.fullmatch(expected):
        fail("supported-client-policy-invalid")
    selected_root = existing_path(client_root if client_root is not None else source_layout["client_root"],
                                  directory=True)
    executable = existing_path(selected_root / "AetherGazer.exe")
    actual = digest_file(executable)
    if actual != expected:
        fail("supported-client-hash-mismatch")
    return actual


def _make_adapter_manifest(destination: Path, build: dict, policy_sha256: str,
                           network_receipt_sha256: str | None = None) -> tuple[dict, bytes]:
    if type(policy_sha256) is not str or not HASH.fullmatch(policy_sha256):
        fail("adapter-policy-hash-invalid")
    if network_receipt_sha256 is not None and not HASH.fullmatch(network_receipt_sha256):
        fail("adapter-network-receipt-hash-invalid")
    adapter = {
        "format_version": 2 if network_receipt_sha256 is not None else 1,
        "tuple": "5.3.1-307-321",
        "abi_version": 1,
        "broker": {"path": "tools/launcher/native/broker.exe",
                   "sha256": build["files"]["broker.exe"]["sha256"]},
        "adapter": {"path": "tools/launcher/native/adapter.dll",
                    "sha256": build["files"]["adapter.dll"]["sha256"]},
        "policy": {"path": "tools/lab/login_state_policy.py", "sha256": policy_sha256},
        "client_sha256": build["client_sha256"],
        "qualification_sha256": build["qualification_sha256"],
    }
    if network_receipt_sha256 is not None:
        adapter["network_policy"] = {
            "mode": "process-loopback-v1",
            "receipt_sha256": network_receipt_sha256,
        }
    raw = (json.dumps(adapter, indent=2, ensure_ascii=True) + "\n").encode("utf-8")
    return adapter, raw


def _deployment_instance_helpers() -> dict:
    source_path = existing_path(ROOT / "tools" / "lab" / "deployment_instance.py")
    source_raw = read_stable(source_path, 512 * 1024)
    namespace = {"__name__": "_current_user_import_deployment_instance", "__file__": str(source_path)}
    try:
        exec(compile(source_raw, str(source_path), "exec"), namespace)
    except (SyntaxError, ValueError, TypeError):
        fail("deployment-instance-helper-invalid")
    if not callable(namespace.get("identify_client_images")):
        fail("deployment-instance-helper-incomplete")
    return namespace


def _make_process_network_receipt(client_root: Path, build: dict) -> tuple[dict, bytes]:
    helper = _deployment_instance_helpers()
    client_sha256 = build["client_sha256"]
    adapter_sha256 = build["files"]["adapter.dll"]["sha256"]
    broker_sha256 = build["files"]["broker.exe"]["sha256"]
    identified = helper["identify_client_images"](client_root, client_sha256)
    receipt = {
        "format_version": 2,
        "policy": "process-loopback-v1",
        "client_root": str(client_root),
        "client_build": identified["client_build"],
        "client_images": identified["client_images"],
        "adapter_sha256": adapter_sha256,
        "broker_sha256": broker_sha256,
        "configuration_lifetime": "owned-client-process",
    }
    raw = (json.dumps(receipt, indent=2, ensure_ascii=True) + "\n").encode("utf-8")
    return receipt, raw


def _source_launch_files(launch_paths: tuple[str, ...], copies: dict, app_root: Path) -> dict[str, str]:
    result = {}
    for relative in launch_paths:
        app_relative = _safe_relative_app_path(relative)
        source = existing_path(ROOT / app_relative)
        expected = digest_file(source)
        _add_copy(copies, source, app_root / app_relative, expected)
        result[relative] = expected
    return result


def parse_module_updates(values: list[str] | None) -> dict[str, str]:
    if values is None:
        return {}
    if type(values) is not list:
        fail("module-update-arguments-invalid")
    updates = {}
    for value in values:
        if type(value) is not str or value.count("=") != 1:
            fail("module-update-argument-invalid")
        name, expected_sha256 = value.split("=", 1)
        if not MODULE_NAME.fullmatch(name):
            fail("module-update-name-invalid")
        if name in updates:
            fail("module-update-duplicate")
        if not HASH.fullmatch(expected_sha256):
            fail("module-update-sha-invalid")
        updates[name] = expected_sha256
    return updates


def _validate_module_updates(value, known_modules: dict[str, str]) -> dict[str, str]:
    if value is None:
        return {}
    if type(value) is not dict:
        fail("module-updates-invalid")
    updates = {}
    for name, expected_sha256 in value.items():
        if type(name) is not str or not MODULE_NAME.fullmatch(name):
            fail("module-update-name-invalid")
        if name not in known_modules:
            fail("module-update-unknown")
        if type(expected_sha256) is not str or not HASH.fullmatch(expected_sha256):
            fail("module-update-sha-invalid")
        updates[name] = expected_sha256
    return updates


def _module_contract(approved: dict, expected_modules: dict[str, str], copies: dict,
                     app_root: Path, source_app: Path,
                     module_updates: dict[str, str] | None = None) -> tuple[dict, dict, list[dict]]:
    if set(approved["modules"]) != set(expected_modules):
        fail("module-contract-mismatch")
    updates = _validate_module_updates(module_updates, expected_modules)
    module_paths, module_hashes = {}, {}
    approved_module_updates = []
    for name, relative in expected_modules.items():
        if not MODULE_NAME.fullmatch(name):
            fail("module-name-invalid")
        relative_path = _safe_relative_app_path(relative)
        spec = approved["modules"][name]
        source_module = source_app / relative_path
        workspace_module = ROOT / relative_path
        if (type(spec) is not dict or set(spec) != {"path", "sha256"}
                or spec.get("path") != str(source_module)
                or type(spec.get("sha256")) is not str or not HASH.fullmatch(spec["sha256"])):
            fail("module-binding-invalid")
        source = existing_path(source_module)
        old_sha256 = digest_file(source)
        if old_sha256 != spec["sha256"]:
            fail("source-module-hash-mismatch")
        workspace = existing_path(workspace_module)
        workspace_sha256 = digest_file(workspace)
        if name in updates:
            new_sha256 = updates[name]
            if workspace_sha256 != new_sha256:
                fail("module-update-sha-mismatch")
            copy_source, actual = workspace, new_sha256
            approved_module_updates.append({
                "module": name,
                "old_sha256": old_sha256,
                "new_sha256": new_sha256,
            })
        else:
            if workspace_sha256 != old_sha256:
                fail("workspace-business-module-changed")
            copy_source, actual = source, old_sha256
        if actual != digest_file(copy_source):
            fail("workspace-business-module-changed")
        _add_copy(copies, copy_source, app_root / relative_path, actual)
        module_paths[name] = str(app_root / relative_path)
        module_hashes[name] = actual
    approved_module_updates.sort(key=lambda row: row["module"])
    return module_paths, module_hashes, approved_module_updates


def build_import_plan(source_profile: str, source_profile_sha256: str, destination: str,
                      adapter_build: str, *, sid: str | None = None,
                      installation_id: str | None = None, enforce_source_runtime: bool = True,
                      low_namespace: Path | None = None, client_root: str | None = None,
                      process_network: bool = False,
                      module_updates: dict[str, str] | None = None) -> dict:
    destination_path = validate_destination(destination)
    if type(process_network) is not bool:
        fail("process-network-mode-invalid")
    if client_root is not None and not process_network:
        fail("client-root-requires-process-network")
    if process_network and client_root is None:
        fail("process-network-client-root-required")
    source = load_source_profile(source_profile, source_profile_sha256,
                                 enforce_source_runtime=enforce_source_runtime)
    layout_source = source["source_layout"]
    source_client_root = existing_path(layout_source["client_root"], directory=True)
    selected_client_root = existing_path(client_root, directory=True) if process_network else source_client_root
    launch_paths, expected_modules, supported_client_sha = workspace_contract()
    expected_modules, _additions = select_source_modules(expected_modules, source['approved']['modules'], module_updates)
    actual_client_sha = _supported_client_sha(layout_source, supported_client_sha, selected_client_root)
    module_updates = _validate_module_updates(module_updates, expected_modules)
    sid = current_token_sid() if sid is None else sid
    installation_id = str(uuid.uuid4()) if installation_id is None else installation_id
    layout = make_current_layout(destination_path, layout_source, installation_id, sid,
                                 str(selected_client_root) if process_network else None)
    if low_namespace is None:
        low_namespace = current_local_low_game_namespace()
    else:
        low_namespace = Path(low_namespace)
    assert_local_low_disjoint(destination_path, Path(layout["state_root"]), low_namespace)
    runtime = verify_runtime_inventory(source["approved"]["runtime"], source["profile"]["python"])
    build = (verify_adapter_build(adapter_build, actual_client_sha, require_process_network=True)
             if process_network else verify_adapter_build(adapter_build, actual_client_sha))

    protected = [
        ROOT, source["source_app"], source["source_control"], source["source_data"],
        source["source_reference"], source["source_runtime"], source_client_root, selected_client_root,
        source["profile_path"], source["approved_path"], source["deployment_path"],
        source["store_path"], runtime["base"], build["root"], build["build_result_path"],
    ]
    assert_destination_disjoint(destination_path, protected)

    copies: dict[str, dict] = {}
    app_root = destination_path / "application"
    launch = _source_launch_files(launch_paths, copies, app_root)
    for relative, template_field in PROVENANCE_TEMPLATE_FIELDS.items():
        expected = source["template"].get(template_field)
        if type(expected) is not str or not HASH.fullmatch(expected):
            fail("provenance-tool-pin-invalid")
        _add_copy(copies, source["source_app"] / relative, app_root / relative, expected)

    module_paths, module_hashes, approved_module_updates = _module_contract(
        source["approved"], expected_modules, copies, app_root, source["source_app"], module_updates,
    )
    bootstrap_spec = source["approved"].get("bootstrap")
    bootstrap_path, bootstrap_sha = verified_file(bootstrap_spec)
    bootstrap_relative = Path("v5_server/bootstrap/phase_runtime.py")
    expected_bootstrap = source["source_app"] / bootstrap_relative
    if bootstrap_path != expected_bootstrap or digest_file(existing_path(ROOT / bootstrap_relative)) != bootstrap_sha:
        fail("bootstrap-path-invalid")
    _add_copy(copies, bootstrap_path, app_root / bootstrap_relative, bootstrap_sha)

    artifacts = {}
    for role, spec in source["approved"]["artifacts"].items():
        if (type(role) is not str or not re.fullmatch(r"[a-z][a-z0-9_]*", role)
                or type(spec) is not dict):
            fail("artifact-role-invalid")
        artifact_path, artifact_sha = verified_file(spec)
        if role == "schema":
            schema_relative = Path("v5_server/artifacts/app307-resource321-static/schema.json")
            schema_path = source["source_app"] / schema_relative
            if artifact_path != schema_path or digest_file(existing_path(ROOT / schema_relative)) != artifact_sha:
                fail("schema-path-invalid")
            _add_copy(copies, schema_path, app_root / schema_relative, artifact_sha)
        artifact_target = destination_path / "reference" / "imported" / role / artifact_path.name
        _add_copy(copies, artifact_path, artifact_target, artifact_sha)
        artifacts[role] = str(artifact_target)
    if "sdk_probe_config" not in artifacts or "settings_store_config" not in artifacts:
        fail("source-artifacts-incomplete")
    probe_run_id = str(uuid.uuid4())
    run_directory = destination_path / "control" / ("initialization-login-approved-" + probe_run_id)
    probe_target = run_directory / "sdk-probe-config.json"
    probe_source, probe_sha = verified_file(source["approved"]["artifacts"]["sdk_probe_config"])
    _add_copy(copies, probe_source, probe_target, probe_sha)
    artifacts["sdk_probe_config"] = str(probe_target)

    for role, spec in source["approved"]["artifacts"].items():
        if role == "settings_store_config":
            continue
        template_field = HEALTH_ROLES.get(role)
        if template_field is not None and source["template"].get(template_field) != spec.get("sha256"):
            fail("source-template-artifact-mismatch")

    guard_hashes = {}
    generated = {}
    ownership = {
        "format_version": 2,
        "seed_id": source["template"].get("local_seed_id"),
        "seed_sha256": source["template"].get("local_sdk_cache_seed_sha256"),
        "sdk_acceptance_confirmed": False,
        "current_user_sid": sid,
        "installation_id": installation_id,
    }
    if (type(ownership["seed_id"]) is not str or not UUID4.fullmatch(ownership["seed_id"])
            or type(ownership["seed_sha256"]) is not str or not HASH.fullmatch(ownership["seed_sha256"])):
        fail("source-seed-binding-invalid")
    if ownership["seed_sha256"] != source["approved"]["artifacts"].get("local_sdk_cache_seed", {}).get("sha256"):
        fail("source-seed-hash-mismatch")
    ownership_raw = (json.dumps(ownership, indent=2, ensure_ascii=True) + "\n").encode("utf-8")
    ownership_target = destination_path / "data" / "SDK-cache-ownership.json"
    generated[str(ownership_target)] = ownership_raw
    guard_hashes["SDK-cache-ownership.json"] = sha256_bytes(ownership_raw)
    for name in sorted(GUARD_NAMES - {"SDK-cache-ownership.json"}):
        expected = source["profile"]["guard_hashes"].get(name)
        if type(expected) is not str or not HASH.fullmatch(expected):
            fail("source-guard-pin-invalid")
        guard_source = existing_path(source["source_data"] / name)
        _add_copy(copies, guard_source, destination_path / "data" / name, expected)
        guard_hashes[name] = expected
    if guard_hashes["local-sdk-cache-seed.json"] != ownership["seed_sha256"]:
        fail("source-seed-guard-mismatch")

    network_receipt = None
    network_receipt_raw = None
    network_receipt_sha256 = None
    if process_network:
        network_receipt, network_receipt_raw = _make_process_network_receipt(selected_client_root, build)
        network_receipt_sha256 = sha256_bytes(network_receipt_raw)
        generated[layout["network_guard_path"]] = network_receipt_raw
    else:
        network_guard = existing_path(layout_source["network_guard_path"])
        _add_copy(copies, network_guard, Path(layout["network_guard_path"]))
    _certificate_evidence(layout_source, source["template"], copies, destination_path)
    prior_sha = _check_prior_evidence(layout_source, source["template"], copies, destination_path)
    if prior_sha != source["template"]["prior_summary_sha256"]:
        fail("prior-summary-binding-invalid")

    template_source, template_sha = verified_file(source["profile"]["client_plan_template"])
    template_target = destination_path / "control" / "client-plan-template.json"
    _add_copy(copies, template_source, template_target, template_sha)

    runtime_base_target = destination_path / "runtime"
    runtime_lock_target = destination_path / "control" / "approved-runtime-lock.json"
    _add_copy(copies, runtime["lock_path"], runtime_lock_target, runtime["lock_sha256"])
    runtime_specs = []
    runtime_inventory = {}
    for relative, row in runtime["inventory"].items():
        relative_path = Path(relative)
        if relative_path.is_absolute() or ".." in relative_path.parts:
            fail("source-runtime-relative-path-invalid")
        target = runtime_base_target / relative_path
        _register_copy(copies, row["source"], target, row["sha256"], row["size"])
        runtime_inventory[relative] = row["sha256"]
        runtime_specs.append({"path": str(target), "sha256": row["sha256"]})
    runtime_specs.sort(key=lambda row: row["path"])
    runtime_search_paths = []
    for path in runtime["search_paths"]:
        try:
            relative = Path(path).relative_to(runtime["base"])
        except ValueError:
            fail("source-runtime-search-path-invalid")
        runtime_search_paths.append(str(runtime_base_target / relative))
    rebased_runtime = {
        "executable": {"path": str(runtime_base_target / "python.exe"),
                       "sha256": runtime_inventory["python.exe"]},
        "base_prefix": str(runtime_base_target),
        "search_paths": runtime_search_paths,
        "files": runtime_specs,
        "lock": {"path": str(runtime_lock_target), "sha256": runtime["lock_sha256"]},
    }
    if (len(copies) > MAX_RUNTIME_FILES + 512
            or sum(row["size"] for row in copies.values()) > MAX_TOTAL_COPY_BYTES):
        fail("copy-plan-size-limit")

    native_dir = app_root / "tools" / "launcher" / "native"
    adapter_manifest, adapter_manifest_raw = _make_adapter_manifest(
        destination_path, build, launch["tools/lab/login_state_policy.py"], network_receipt_sha256)
    adapter_manifest_path = Path(layout["adapter_manifest_path"])
    if adapter_manifest_path != native_dir / "adapter-manifest.json":
        fail("adapter-manifest-layout-invalid")
    generated[str(adapter_manifest_path)] = adapter_manifest_raw
    qualification_target = destination_path / "reference" / "imported" / "native-qualification" / "qualification-summary.json"
    generated[str(qualification_target)] = build["qualification_raw"]
    _add_copy(copies, build["files"]["adapter.dll"]["path"], native_dir / "adapter.dll",
              build["files"]["adapter.dll"]["sha256"])
    _add_copy(copies, build["files"]["broker.exe"]["path"], native_dir / "broker.exe",
              build["files"]["broker.exe"]["sha256"])
    client_copy = selected_client_root / "AetherGazer.exe"
    if digest_file(client_copy) != build["client_sha256"]:
        fail("supported-client-changed")

    store_sha_after = digest_file(source["store_path"])
    if store_sha_after != source["store_sha256"]:
        fail("formal-store-changed-during-plan")
    for path, expected in ((source["profile_path"], source["profile_sha256"]),
                           (source["approved_path"], source["approved_sha256"]),
                           (source["deployment_path"], source["deployment_sha256"])):
        if digest_file(path) != expected:
            fail("source-binding-changed-during-plan")
    return {
        "destination": destination_path,
        "low_namespace": low_namespace,
        "source": source,
        "installation_id": installation_id,
        "current_user_sid": sid,
        "layout": layout,
        "copies": copies,
        "generated": generated,
        "launch": launch,
        "modules": module_paths,
        "module_hashes": module_hashes,
        "approved_module_updates": approved_module_updates,
        "bootstrap_sha256": bootstrap_sha,
        "artifacts": artifacts,
        "guard_hashes": guard_hashes,
        "runtime": runtime,
        "runtime_inventory": runtime_inventory,
        "runtime_search_paths": runtime_search_paths,
        "rebased_runtime": rebased_runtime,
        "run_id": probe_run_id,
        "run_directory": run_directory,
        "template_path": template_target,
        "template_sha256": template_sha,
        "adapter_build": build,
        "adapter_manifest": adapter_manifest,
        "adapter_manifest_raw": adapter_manifest_raw,
        "adapter_manifest_sha256": sha256_bytes(adapter_manifest_raw),
        "process_network": process_network,
        "selected_client_root": selected_client_root,
        "network_receipt": network_receipt,
        "network_receipt_raw": network_receipt_raw,
        "network_receipt_sha256": network_receipt_sha256,
        "qualification_sha256": build["qualification_sha256"],
        "store_sha256": source["store_sha256"],
        "store_sha256_after": store_sha_after,
        "total_copy_bytes": sum(row["size"] for row in copies.values()),
    }


def _ensure_directory(root: Path, directory: Path) -> None:
    try:
        relative = directory.relative_to(root)
    except ValueError:
        fail("output-outside-destination")
    current = root
    for component in relative.parts:
        current = current / component
        if os.path.lexists(current):
            try:
                info = current.lstat()
            except OSError:
                fail("output-directory-unavailable")
            if (current.is_symlink() or getattr(info, "st_file_attributes", 0) & 0x400
                    or not current.is_dir()):
                fail("output-directory-kind-invalid")
        else:
            try:
                current.mkdir()
            except OSError:
                fail("output-directory-create-failed")
            _check_plain_components(current)


def _write_new(root: Path, target: Path, raw: bytes) -> str:
    _ensure_directory(root, target.parent)
    if os.path.lexists(target):
        fail("output-file-collision")
    try:
        with target.open("xb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
    except OSError:
        fail("output-file-create-failed")
    if digest_file(target) != sha256_bytes(raw):
        fail("output-file-hash-mismatch")
    return sha256_bytes(raw)


def _copy_new(root: Path, row: dict) -> None:
    source, target, expected = row["source"], row["target"], row["sha256"]
    _ensure_directory(root, target.parent)
    if os.path.lexists(target):
        fail("output-file-collision")
    if digest_file(source) != expected:
        fail("copy-source-changed")
    try:
        with existing_path(source).open("rb") as reader, target.open("xb") as writer:
            shutil.copyfileobj(reader, writer, 1024 * 1024)
            writer.flush()
            os.fsync(writer.fileno())
    except OSError:
        fail("copy-failed")
    if digest_file(target) != expected or digest_file(source) != expected:
        fail("copy-hash-mismatch")


def _verify_source_snapshot(plan: dict) -> None:
    source = plan["source"]
    for path, expected in (
        (source["profile_path"], source["profile_sha256"]),
        (source["approved_path"], source["approved_sha256"]),
        (source["deployment_path"], source["deployment_sha256"]),
        (source["store_path"], source["store_sha256"]),
    ):
        if digest_file(path) != expected:
            fail("source-binding-changed")
    fresh_build = verify_adapter_build(str(plan["adapter_build"]["root"]), plan["adapter_build"]["client_sha256"])
    if (fresh_build["build_result_sha256"] != plan["adapter_build"]["build_result_sha256"]
            or fresh_build["lab_admission_sha256"] != plan["adapter_build"]["lab_admission_sha256"]
            or {name: row["sha256"] for name, row in fresh_build["files"].items()} !=
            {name: row["sha256"] for name, row in plan["adapter_build"]["files"].items()}):
        fail("adapter-build-changed")
    if current_token_sid() != plan["current_user_sid"]:
        fail("current-user-token-changed")
    if current_local_low_game_namespace() != plan["low_namespace"]:
        fail("current-user-low-folder-changed")
    assert_local_low_disjoint(plan["destination"], Path(plan["layout"]["state_root"]),
                              plan["low_namespace"])


def _load_target_profile(plan: dict, profile_path: Path) -> None:
    python_path = Path(plan["destination"]) / "runtime" / "python.exe"
    service_relative = "tools/lab/run_local_service.py"
    validation_code = (
        "import hashlib,json,sys,types\n"
        "from pathlib import Path\n"
        "profile_path=Path(sys.argv[1])\n"
        "profile=json.loads(profile_path.read_bytes().decode('utf-8-sig'))\n"
        "layout=json.loads(Path(profile['deployment_instance']['path']).read_bytes().decode('utf-8-sig'))\n"
        "app=Path(layout['application_root'])\n"
        f"service=app / {service_relative!r}\n"
        "raw=service.read_bytes()\n"
        "expected=profile['launch_files']['tools/lab/run_local_service.py']\n"
        "if hashlib.sha256(raw).hexdigest()!=expected: raise SystemExit(41)\n"
        "module=types.ModuleType('current_user_pinned_service')\n"
        "module.__file__=str(service)\n"
        "exec(compile(raw,str(service),'exec'),module.__dict__)\n"
        "module.load_profile(str(profile_path))\n"
        "print('validated')\n"
    )
    environment = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR") if key in os.environ}
    try:
        result = subprocess.run(
            [str(python_path), "-B", "-I", "-X", "utf8", "-c", validation_code, str(profile_path)],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            cwd=str(Path(plan["layout"]["application_root"])), env=environment,
            check=False, timeout=180,
        )
    except (OSError, subprocess.SubprocessError):
        fail("target-profile-validation-unavailable")
    if result.returncode != 0 or result.stdout.strip() != b"validated":
        fail("target-profile-validation-failed")


def _validate_generated_manifest(plan: dict, binding: dict) -> dict:
    manifest_path = Path(binding["path"])
    raw = read_stable(manifest_path, MAX_JSON_BYTES)
    if sha256_bytes(raw) != binding["sha256"]:
        fail("generated-manifest-hash-invalid")
    manifest = parse_json(raw)
    approved = plan["source"]["approved"]
    destination = plan["destination"]
    runtime_root = destination / "runtime"
    if (type(manifest) is not dict or manifest.get("format_version") != 3
            or manifest.get("phase") != approved["phase"] or manifest.get("entry") != approved["entry"]
            or manifest.get("listeners") != approved["listeners"] or manifest.get("handlers") != approved["handlers"]
            or manifest.get("runtime", {}).get("base_prefix") != str(runtime_root)
            or manifest.get("runtime", {}).get("search_paths") != plan["runtime_search_paths"]):
        fail("generated-manifest-contract-mismatch")
    observed_runtime = {}
    for spec in manifest["runtime"]["files"]:
        if type(spec) is not dict or set(spec) != {"path", "sha256"}:
            fail("generated-runtime-inventory-invalid")
        path = Path(spec["path"])
        try:
            relative = str(path.relative_to(runtime_root))
        except ValueError:
            fail("generated-runtime-outside-root")
        observed_runtime[relative] = spec["sha256"]
    if observed_runtime != plan["runtime_inventory"]:
        fail("generated-runtime-inventory-mismatch")
    expected_executable = {
        "path": str(runtime_root / "python.exe"),
        "sha256": plan["runtime_inventory"]["python.exe"],
    }
    if manifest["runtime"].get("executable") != expected_executable:
        fail("generated-runtime-executable-mismatch")
    if set(manifest.get("modules", {})) != set(plan["module_hashes"]):
        fail("generated-modules-mismatch")
    if any(manifest["modules"][name].get("sha256") != digest
           for name, digest in plan["module_hashes"].items()):
        fail("generated-module-hash-mismatch")
    if set(manifest.get("artifacts", {})) != set(approved["artifacts"]):
        fail("generated-artifacts-mismatch")
    if any(manifest["artifacts"][role].get("sha256") != spec["sha256"]
           for role, spec in approved["artifacts"].items()):
        fail("generated-artifact-hash-mismatch")
    if manifest.get("bootstrap", {}).get("sha256") != plan["bootstrap_sha256"]:
        fail("generated-bootstrap-hash-mismatch")
    generated_lock = Path(manifest["runtime"]["lock"]["path"])
    if read_stable(generated_lock, 65536) != plan["runtime"]["lock_raw"]:
        fail("generated-runtime-lock-mismatch")
    return manifest


def apply_import_plan(plan: dict, *, private_parent_ready: bool) -> dict:
    if private_parent_ready is not True:
        fail("private-parent-attestation-required")
    destination = validate_destination(str(plan["destination"]))
    if destination != plan["destination"]:
        fail("destination-changed")
    _verify_source_snapshot(plan)

    try:
        destination.mkdir(exist_ok=False)
    except OSError:
        fail("destination-create-failed")
    for name in ("application", "data", "control", "client-logs", "reference", "runtime"):
        _ensure_directory(destination, destination / name)
    _ensure_directory(destination, Path(plan["layout"]["state_root"]))

    for row in plan["copies"].values():
        _copy_new(destination, row)
    for target_text, raw in plan["generated"].items():
        _write_new(destination, Path(target_text), raw)

    app_root = Path(plan["layout"]["application_root"])
    builder_path = app_root / "tools/runtime/build_phase_manifest.py"
    builder_expected = plan["launch"]["tools/runtime/build_phase_manifest.py"]
    builder_raw = read_stable(builder_path, 2 * 1024 * 1024)
    if sha256_bytes(builder_raw) != builder_expected:
        fail("copied-builder-changed")
    builder = types.ModuleType("current_user_manifest_builder")
    builder.__file__ = str(builder_path)
    exec(compile(builder_raw, str(builder_path), "exec"), builder.__dict__)

    run = plan["run_directory"]
    binding_output = run / "binding"
    config = {
        "phase": plan["source"]["approved"]["phase"],
        "entry": plan["source"]["approved"]["entry"],
        "modules": plan["modules"],
        "artifacts": plan["artifacts"],
        "listeners": plan["source"]["approved"]["listeners"],
        "handlers": plan["source"]["approved"]["handlers"],
    }
    python_path = destination / "runtime" / "python.exe"
    binding, _environment = builder.build(
        config, python_path, plan["runtime_inventory"]["python.exe"],
        binding_output, run, approved_runtime=plan["rebased_runtime"],
    )
    manifest = _validate_generated_manifest(plan, binding)

    initial_plan = parse_json(plan["source"]["template_raw"], 128 * 1024)
    if len(initial_plan) != 38:
        fail("initial-plan-template-invalid")
    initial_plan.update(
        instance_id=plan["run_id"],
        manifest_sha256=binding["sha256"],
        settings_store_config_sha256=manifest["artifacts"]["settings_store_config"]["sha256"],
    )
    initial_data = {
        "sdk-initialization-login.json":
            (json.dumps(initial_plan, indent=2, ensure_ascii=True) + "\n").encode("utf-8"),
        "sdk-initialization-login-phase-manifest.json": read_stable(Path(binding["path"]), MAX_JSON_BYTES),
    }
    for role, filename in DATA_ARTIFACT_PATHS.items():
        artifact = manifest["artifacts"].get(role)
        if type(artifact) is not dict:
            fail("initial-data-artifact-missing")
        source_path, actual = verified_file(artifact)
        if actual != plan["source"]["approved"]["artifacts"][role]["sha256"]:
            fail("initial-data-artifact-changed")
        initial_data[filename] = read_stable(source_path, MAX_SINGLE_COPY_BYTES)
    for filename, raw in initial_data.items():
        target = destination / "data" / filename
        if os.path.lexists(target):
            if existing_path(target) != target or digest_file(target) != sha256_bytes(raw):
                fail("initial-data-collision")
        else:
            _write_new(destination, target, raw)

    deployment_path = destination / "control" / "deployment.json"
    deployment_raw = (json.dumps(plan["layout"], indent=2, ensure_ascii=True) + "\n").encode("utf-8")
    deployment_sha = _write_new(destination, deployment_path, deployment_raw)
    profile = dict(plan["source"]["profile"])
    profile.update({
        "format_version": 3,
        "python": manifest["runtime"]["executable"],
        "approved_manifest": binding,
        "client_plan_template": {
            "path": str(plan["template_path"]), "sha256": plan["template_sha256"],
        },
        "launch_files": plan["launch"],
        "guard_hashes": plan["guard_hashes"],
        "data_root": plan["layout"]["data_root"],
        "deployment_instance": {"path": str(deployment_path), "sha256": deployment_sha},
        "client_adapter_manifest": {
            "path": plan["layout"]["adapter_manifest_path"],
            "sha256": plan["adapter_manifest_sha256"],
        },
    })
    if set(profile) != PROFILE_FIELDS_V3:
        fail("generated-profile-fields-invalid")
    profile_raw = (json.dumps(profile, indent=2, ensure_ascii=True) + "\n").encode("utf-8")
    profile_path = destination / "control" / "profile.json"
    profile_sha = _write_new(destination, profile_path, profile_raw)
    desktop = {
        "version": 1,
        "profilePath": str(profile_path),
        "profileSha256": profile_sha,
        "entryPoint": str(app_root / "tools/lab/run_local_service.py"),
    }
    desktop_path = destination / "control" / "desktop-runtime.json"
    _write_new(destination, desktop_path, (json.dumps(desktop, indent=2, ensure_ascii=True) + "\n").encode("utf-8"))

    _load_target_profile(plan, profile_path)
    if digest_file(plan["source"]["store_path"]) != plan["store_sha256"]:
        fail("formal-store-changed-during-apply")
    _verify_source_snapshot(plan)
    return {
        "mode": "applied",
        "destination": str(destination),
        "installation_id": plan["installation_id"],
        "profile_sha256": profile_sha,
        "deployment_sha256": deployment_sha,
        "adapter_manifest_sha256": plan["adapter_manifest_sha256"],
        "qualification_sha256": plan["qualification_sha256"],
        "approved_module_updates": plan["approved_module_updates"],
        "store_sha256_before": plan["store_sha256"],
        "store_sha256_after": digest_file(plan["source"]["store_path"]),
        "copied_files": len(plan["copies"]),
        "runtime_files": len(plan["runtime_inventory"]),
        "copied_bytes": plan["total_copy_bytes"],
    }


def plan_summary(plan: dict) -> dict:
    return {
        "mode": "preview",
        "destination": str(plan["destination"]),
        "installation_id": plan["installation_id"],
        "current_user_sid_validated": _valid_sid(plan["current_user_sid"]),
        "source_profile_sha256": plan["source"]["profile_sha256"],
        "source_approved_manifest_sha256": plan["source"]["approved_sha256"],
        "source_deployment_sha256": plan["source"]["deployment_sha256"],
        "store_sha256_before": plan["store_sha256"],
        "store_sha256_after": plan["store_sha256_after"],
        "adapter_sha256": plan["adapter_build"]["files"]["adapter.dll"]["sha256"],
        "broker_sha256": plan["adapter_build"]["files"]["broker.exe"]["sha256"],
        "lab_admission_sha256": plan["adapter_build"]["lab_admission_sha256"],
        "process_network_policy": ("process-loopback-v1" if plan["process_network"] else None),
        "client_build": (plan["network_receipt"]["client_build"] if plan["network_receipt"] else None),
        "qualification_sha256": plan["qualification_sha256"],
        "adapter_manifest_sha256": plan["adapter_manifest_sha256"],
        "approved_module_updates": plan["approved_module_updates"],
        "runtime_files": len(plan["runtime_inventory"]),
        "copy_files": len(plan["copies"]) + len(plan["generated"]),
        "copy_bytes": plan["total_copy_bytes"],
        "writes_performed": False,
        "service_or_client_started": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-profile", required=True)
    parser.add_argument("--source-profile-sha256", required=True)
    parser.add_argument("--destination", required=True)
    parser.add_argument("--adapter-build", required=True)
    parser.add_argument("--client-root")
    parser.add_argument("--process-network", action="store_true")
    parser.add_argument("--module-update", action="append", default=[])
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--private-parent-ready", action="store_true")
    args = parser.parse_args(argv)
    if args.apply and not args.private_parent_ready:
        parser.error("--apply requires --private-parent-ready")
    if args.client_root is not None and not args.process_network:
        parser.error("--client-root requires --process-network")
    if args.process_network and args.client_root is None:
        parser.error("--process-network requires --client-root")
    try:
        if os.name != "nt":
            fail("windows-required")
        module_updates = parse_module_updates(args.module_update)
        plan = build_import_plan(
            args.source_profile, args.source_profile_sha256, args.destination, args.adapter_build,
            client_root=args.client_root, process_network=args.process_network,
            module_updates=module_updates,
        )
        result = (apply_import_plan(plan, private_parent_ready=args.private_parent_ready)
                  if args.apply else plan_summary(plan))
        print(json.dumps(result, ensure_ascii=True, sort_keys=True))
        return 0
    except (OSError, ValueError, TypeError, subprocess.SubprocessError) as error:
        code = str(error)
        safe_code = code if re.fullmatch(r"[a-z0-9-]{1,96}", code) else "import-plan-rejected"
        print(json.dumps({"error": safe_code}, separators=(",", ":")))
        return 1


def verify_runtime_inventory(approved_runtime: dict, profile_python: dict) -> dict:
    required = {"executable", "base_prefix", "search_paths", "files", "lock"}
    if type(approved_runtime) is not dict or set(approved_runtime) != required:
        fail("source-runtime-invalid")
    if approved_runtime["executable"] != profile_python:
        fail("source-runtime-executable-mismatch")
    base = existing_path(approved_runtime["base_prefix"], directory=True)
    if str(base) != approved_runtime["base_prefix"]:
        fail("source-runtime-base-invalid")
    rows = approved_runtime["files"]
    if type(rows) is not list or not rows or len(rows) > MAX_RUNTIME_FILES:
        fail("source-runtime-file-list-invalid")
    inventory = {}
    total_size = 0
    for spec in rows:
        source, actual = verified_file(spec)
        try:
            relative = source.relative_to(base)
        except ValueError:
            fail("source-runtime-file-outside-base")
        key = str(relative)
        if key in inventory:
            fail("source-runtime-file-duplicate")
        size = source.stat().st_size
        if size > MAX_SINGLE_COPY_BYTES:
            fail("source-runtime-file-size-limit")
        total_size += size
        inventory[key] = {"sha256": actual, "source": source, "size": size}
    if total_size > MAX_TOTAL_COPY_BYTES:
        fail("source-runtime-total-size-limit")
    actual_files = set()
    def traversal_error(error):
        raise error
    try:
        for directory, dirs, files in os.walk(base, followlinks=False, onerror=traversal_error):
            for name in (*dirs, *files):
                item = Path(directory) / name
                info = item.lstat()
                if item.is_symlink() or getattr(info, "st_file_attributes", 0) & 0x400:
                    fail("source-runtime-reparse")
            actual_files.update(str((Path(directory) / name).relative_to(base)) for name in files)
    except OSError:
        fail("source-runtime-inventory-unavailable")
    if actual_files != set(inventory) or "python.exe" not in inventory:
        fail("source-runtime-file-set-changed")
    paths = approved_runtime["search_paths"]
    if (type(paths) is not list or not paths or len(set(paths)) != len(paths)
            or any(type(path) is not str or not _within(Path(path), base) for path in paths)):
        fail("source-runtime-search-path-invalid")
    runtime_lock, lock_sha = verified_file(approved_runtime["lock"])
    lock_raw = read_stable(runtime_lock, 65536)
    lock = parse_json(lock_raw, 65536)
    if (type(lock) is not dict
            or set(lock) != {"format_version", "implementation", "python", "installed_dependencies", "site_enabled"}
            or type(lock["format_version"]) is not int or lock["format_version"] != 1
            or type(lock["implementation"]) is not str or not lock["implementation"]
            or type(lock["python"]) is not str or not lock["python"]
            or lock["installed_dependencies"] != [] or type(lock["installed_dependencies"]) is not list
            or lock["site_enabled"] is not False):
        fail("source-runtime-lock-invalid")
    if profile_python.get("path") != str(base / "python.exe") or inventory["python.exe"]["sha256"] != profile_python.get("sha256"):
        fail("source-runtime-python-file-mismatch")
    return {
        "base": base, "inventory": inventory, "total_size": total_size,
        "search_paths": list(paths), "lock_path": runtime_lock, "lock_sha256": lock_sha,
        "lock_raw": lock_raw, "lock": lock,
    }


def _verify_network_admission(build: dict, files: dict) -> tuple[dict, str]:
    if (build.get("processNetworkGuardPolicy") != "process-loopback-v1"
            or type(build.get("networkAdmissionSha256")) is not str
            or not HASH.fullmatch(build["networkAdmissionSha256"])
            or "network-admission.json" not in files
            or files["network-admission.json"]["sha256"] != build["networkAdmissionSha256"]):
        fail("adapter-network-admission-binding-invalid")
    admission_raw = read_stable(files["network-admission.json"]["path"], MAX_JSON_BYTES)
    if sha256_bytes(admission_raw) != build["networkAdmissionSha256"]:
        fail("adapter-network-admission-hash-mismatch")
    admission = parse_json(admission_raw)
    required_true = (
        "processNetworkGuardPassed", "loopbackPassed", "nonLoopbackBlocked", "postExitNetworkUnchanged",
    )
    if (type(admission) is not dict or type(admission.get("format_version")) is not int
            or admission["format_version"] != 1
            or admission.get("adapterSha256") != files["adapter.dll"]["sha256"]
            or any(admission.get(name) is not True for name in required_true)
            or type(admission.get("inputs")) is not list
            or not 4 <= len(admission["inputs"]) <= 64):
        fail("adapter-network-admission-invalid")
    input_paths = set()
    for row in admission["inputs"]:
        if (type(row) is not dict or set(row) != {"path", "sha256"}
                or type(row["path"]) is not str or type(row["sha256"]) is not str
                or not HASH.fullmatch(row["sha256"])):
            fail("adapter-network-admission-input-invalid")
        absolute_input = _as_absolute(row["path"])
        if os.name == "nt" and any(":" in part for part in absolute_input.parts[1:]):
            fail("adapter-network-admission-input-invalid")
        input_path = existing_path(absolute_input)
        if str(input_path) in input_paths:
            fail("adapter-network-admission-input-duplicate")
        input_paths.add(str(input_path))
        if digest_file(input_path) != row["sha256"]:
            fail("adapter-network-admission-input-hash-mismatch")
    return admission, build["networkAdmissionSha256"]


def verify_adapter_build(build_directory: str, client_sha256: str, *,
                         require_process_network: bool = False) -> dict:
    if type(client_sha256) is not str or not HASH.fullmatch(client_sha256):
        fail("supported-client-hash-invalid")
    root = existing_path(build_directory, directory=True)
    build_result_path = existing_path(root / "build-result.json")
    build_raw = read_stable(build_result_path, 128 * 1024)
    build = parse_json(build_raw, 128 * 1024)
    if (type(build) is not dict or build.get("format_version") != 1
            or build.get("currentUserGameAdmitted") is not True
            or type(build.get("files")) is not dict
            or type(build.get("sources")) is not dict
            or type(build.get("labAdmissionSha256")) is not str
            or not HASH.fullmatch(build["labAdmissionSha256"])):
        fail("adapter-build-not-qualified")
    files = {}
    for name, expected in build["files"].items():
        if (type(name) is not str or not name or Path(name).name != name or name in (".", "..")
                or type(expected) is not str or not HASH.fullmatch(expected)):
            fail("adapter-build-file-map-invalid")
        path = existing_path(root / name)
        actual = digest_file(path)
        if actual != expected:
            fail("adapter-build-file-hash-mismatch")
        files[name] = {"path": path, "sha256": actual, "size": path.stat().st_size}
    if not {"lab-admission.json", "broker.exe", "adapter.dll"} <= set(files):
        fail("adapter-build-required-files-missing")
    evidence_sha = build["labAdmissionSha256"]
    if files["lab-admission.json"]["sha256"] != evidence_sha:
        fail("adapter-lab-admission-binding-mismatch")
    admission_raw = read_stable(files["lab-admission.json"]["path"], MAX_JSON_BYTES)
    admission = parse_json(admission_raw)
    if (type(admission) is not dict or admission.get("format_version") != 1
            or admission.get("adapterSha256") != files["adapter.dll"]["sha256"]):
        fail("adapter-lab-admission-invalid")
    required_checks = {
        "labWarmPassed", "labColdPassed", "labCleanupPassed", "sourceSdkUnchanged",
        "sourcePrivatePrefsUnchanged", "ownedExitVerified",
    }
    if any(admission.get(name) is not True for name in required_checks):
        fail("adapter-lab-admission-check-failed")
    formal_save_unchanged = admission.get("formalSaveUnchanged") is True
    formal_save_preserved = (
        admission.get("formalSavePreserved") is True
        and admission.get("formalTransactionPrefixPreserved") is True
    )
    if not (formal_save_unchanged or formal_save_preserved):
        fail("adapter-lab-admission-check-failed")
    network_admission = None
    network_admission_sha256 = None
    if require_process_network:
        network_admission, network_admission_sha256 = _verify_network_admission(build, files)
    source_pins = build["sources"]
    if (not source_pins or any(type(name) is not str or not name or type(digest) is not str or not HASH.fullmatch(digest)
                               for name, digest in source_pins.items())):
        fail("adapter-build-source-pins-invalid")
    validations = [
        "current-user-game-admitted", "lab-warm-passed", "lab-cold-passed", "lab-cleanup-passed",
        "source-sdk-unchanged", "source-private-prefs-unchanged", "owned-exit-verified",
        "formal-save-unchanged" if formal_save_unchanged else "formal-save-preserved",
    ]
    qualification = {
        "format_version": 1,
        "tuple": "5.3.1-307-321",
        "artifact_sha256": {"broker.exe": files["broker.exe"]["sha256"],
                            "adapter.dll": files["adapter.dll"]["sha256"]},
        "client_sha256": client_sha256,
        "original_evidence_sha256": evidence_sha,
        "validation_items": validations,
    }
    if require_process_network:
        validations.extend((
            "process-network-guard-passed", "loopback-passed", "non-loopback-blocked",
            "post-exit-network-unchanged",
        ))
        qualification["validation_items"] = validations
        qualification["process_network_policy"] = "process-loopback-v1"
        qualification["original_network_admission_sha256"] = network_admission_sha256
    qualification_raw = (json.dumps(qualification, indent=2, ensure_ascii=True) + "\n").encode("utf-8")
    return {
        "root": root, "build_result_path": build_result_path,
        "build_result_sha256": sha256_bytes(build_raw), "build": build, "files": files,
        "lab_admission_sha256": evidence_sha, "qualification": qualification,
        "qualification_raw": qualification_raw, "qualification_sha256": sha256_bytes(qualification_raw),
        "client_sha256": client_sha256,
        "process_network_policy": ("process-loopback-v1" if require_process_network else None),
        "network_admission": network_admission,
        "network_admission_sha256": network_admission_sha256,
    }


if __name__ == "__main__":
    raise SystemExit(main())


