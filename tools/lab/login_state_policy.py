"""Versioned scope decisions for the lightweight login adapter.

This module contains no registry/file I/O and does not enable current-user
launching. Unknown state requires investigation; it is never implicitly shared.
The native adapter and its readiness protocol must be verified separately.
"""
from __future__ import annotations

import ntpath
import re


FORMAT_VERSION = 1
PRIVATE_PREFS = frozenset({"UserID", "UserPwd", "AccountID", "SelectServer",
                           "RegionServerId", "SERVER_DEFAULT_SELECT_INDEX"})
SHARED_PREFS = frozenset({"allowHDR", "allowMSAA", "text_language", "voice_language",
                         "UnityGraphicsQuality", "UnitySelectMonitor",
                         "Screenmanager Fullscreen mode Default", "Screenmanager Fullscreen mode",
                         "Screenmanager Window Position X", "Screenmanager Window Position Y",
                         "Screenmanager Native RefreshRate Numerator", "Screenmanager Native RefreshRate Denominator",
                         "Screenmanager Resolution Width", "Screenmanager Resolution Height",
                         "Screenmanager Resolution Width Default", "Screenmanager Resolution Height Default",
                         "Screenmanager Resolution Use Native Default", "Screenmanager Resolution Window Width",
                         "Screenmanager Resolution Window Height", "Screenmanager Resolution Use Native"})
SDK_FILES = frozenset({"ys_prefs.json", "ys_mix_prefs.json"})
GAME_CONFIG_FILES = frozenset({"sys_config.ini"})


def playerpref_scope(value_name: str) -> str:
    """Recognize the logical key and Unity's observed name_h<decimal> shape.

    Exact case and a complete suffix are intentional: near matches do not gain
    permission to read an official identity value. Values are never an input.
    """
    if type(value_name) is not str or not value_name or "\x00" in value_name:
        raise ValueError("invalid-playerpref-name")
    for name in PRIVATE_PREFS:
        if value_name == name or re.fullmatch(re.escape(name) + r"_h[0-9]{1,10}", value_name):
            return "private-login"
    for name in SHARED_PREFS:
        if value_name == name or re.fullmatch(re.escape(name) + r"_h[0-9]{1,10}", value_name):
            return "shared-preference"
    return "unclassified"


def sdk_file_scope(relative_path: str) -> str:
    """Classify a name relative to the exact game LocalLow directory.

    Relative traversal, absolute paths, ADS and device paths are invalid. A
    private directory adapter must still cover file enumeration and all actual
    temporary/rename/delete operations; this function does not do that work.
    """
    if type(relative_path) is not str or not relative_path or "\x00" in relative_path:
        raise ValueError("invalid-sdk-relative-path")
    normalized = relative_path.replace("/", "\\")
    if ntpath.isabs(normalized) or ntpath.splitdrive(normalized)[0] or ":" in normalized:
        raise ValueError("invalid-sdk-relative-path")
    if any(part in ("", ".", "..") for part in normalized.split("\\")):
        raise ValueError("invalid-sdk-relative-path")
    if normalized.lower() in SDK_FILES:
        return "private-login"
    if normalized.lower() in GAME_CONFIG_FILES:
        return "private-game-config"
    if normalized.lower() == "player-browser.log":
        return "private-log"
    return "unclassified"


def manifest() -> dict:
    return {"format_version": FORMAT_VERSION,
            "private_playerprefs": sorted(PRIVATE_PREFS),
            "shared_playerprefs": sorted(SHARED_PREFS),
            "private_sdk_files": sorted(SDK_FILES),
            "private_game_config_files": sorted(GAME_CONFIG_FILES),
            "unclassified_action": "private-until-classified",
            "native_adapter_ready": False,
            "current_user_game_admitted": False}
