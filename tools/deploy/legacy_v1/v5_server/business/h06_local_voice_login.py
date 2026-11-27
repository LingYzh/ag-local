"""Serve the fixed 307.00321 voice indexes during the H06 gateway observation stage."""
from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from types import MappingProxyType

from v5_server.business import h05_tls_resources_probe as _resources
from v5_server.business import h06_local_login as _login


MODE = "tls-gateway-voice-observe"
ENTRY = "v5_server.business.h06_local_voice_login"

VOICE_PACKAGE_LIST = "voice_package_list_307_321.bytes"
VOICE_HASH_JA = "voice_hash_ja_30700321.bytes"
VOICE_HASH_ZH = "voice_hash_zh_30700321.bytes"

VOICE_PACKAGE_PATH = f"/pc/resources/{VOICE_PACKAGE_LIST}"
VOICE_HASH_JA_PATH = f"/pc/resources/{VOICE_HASH_JA}"
VOICE_HASH_ZH_PATH = f"/pc/resources/{VOICE_HASH_ZH}"

VOICE_PACKAGE_SHA256 = "91e9b8bac5aaf8ea1de1cd287b2abee261c8023d5e4acf05539f997bc64fabc9"
VOICE_HASH_JA_SHA256 = "6546a6c6e405e22c9e5d068c30b2fe9d4bc543a060108a0900ab55086d4132ee"
VOICE_HASH_ZH_SHA256 = "c3785aa94114cbe0b8394fff74ed241136de84ce1bea869a72d62ee4958c3550"

VOICE_PACKAGE_BYTES = 107
VOICE_HASH_JA_BYTES = 52_342
VOICE_HASH_ZH_BYTES = 317_410
VOICE_VERSION = 30_700_321
VOICE_PACKAGE_SIZES = MappingProxyType({"ja": 1_397_423, "zh": 6_601_309})
VOICE_ENTRY_COUNTS = MappingProxyType({"ja": 835, "zh": 4_922})
MAX_VOICE_ASSET_BYTES = (1 << 31) - 1
MAX_VOICE_ENTRY_BYTES = 128

ARTIFACT_ROLES = _login.ARTIFACT_ROLES + (
    "voice_package_list",
    "voice_hash_ja",
    "voice_hash_zh",
)
HANDLERS = _login.HANDLERS + (
    f"GET {VOICE_PACKAGE_PATH}",
    f"GET {VOICE_HASH_JA_PATH}",
    f"GET {VOICE_HASH_ZH_PATH}",
)
DISABLED_PHASES = list(_login.DISABLED_PHASES)
STAGE_CONTRACT = _login.StageContract(
    mode=MODE,
    entry=ENTRY,
    artifact_roles=ARTIFACT_ROLES,
    sdk_handlers=HANDLERS,
    session_mode=_login.MODE,
)

_VOICE_INDEXES = MappingProxyType(
    {
        "ja": ("voice_hash_ja", VOICE_HASH_JA_PATH, VOICE_HASH_JA_BYTES, VOICE_HASH_JA_SHA256),
        "zh": ("voice_hash_zh", VOICE_HASH_ZH_PATH, VOICE_HASH_ZH_BYTES, VOICE_HASH_ZH_SHA256),
    }
)
_VOICE_ENTRY = re.compile(
    r"(?P<filename>[A-Za-z0-9_-][A-Za-z0-9_.-]{0,250}\.(?:acb|awb))"
    r"\|(?P<md5>[0-9A-Fa-f]{32})\|(?P<size>[1-9][0-9]{0,9})\Z"
)


def _voice_error(code: str) -> None:
    raise _resources.ProbeError(code)


def _decode_voice_json(raw: bytes, name: str):
    try:
        return _resources._base._decode_json(raw)
    except _resources._DuplicateJsonKey:
        _voice_error(f"h06-voice-{name}-duplicate-key")
    except (ValueError, UnicodeError, RecursionError, OverflowError):
        _voice_error(f"h06-voice-{name}-invalid")


def _parse_voice_package_list(raw: bytes) -> Mapping[str, int]:
    if type(raw) is not bytes or len(raw) != VOICE_PACKAGE_BYTES:
        _voice_error("h06-voice-package-size")
    value = _decode_voice_json(raw, "package")
    if type(value) is not dict or set(value) != {"infos"}:
        _voice_error("h06-voice-package-fields")
    infos = value["infos"]
    if type(infos) is not list or len(infos) != 2:
        _voice_error("h06-voice-package-infos")
    sizes: dict[str, int] = {}
    for info, language in zip(infos, ("ja", "zh"), strict=True):
        if (
            type(info) is not dict
            or set(info) != {"name", "version", "size"}
            or type(info["name"]) is not str
            or info["name"] != language
            or type(info["version"]) is not int
            or info["version"] != VOICE_VERSION
            or type(info["size"]) is not int
            or info["size"] != VOICE_PACKAGE_SIZES[language]
        ):
            _voice_error("h06-voice-package-info")
        sizes[language] = info["size"]
    return MappingProxyType(sizes)


def _parse_voice_hash_index(raw: bytes, *, language: str, package_size: int) -> None:
    if language not in VOICE_ENTRY_COUNTS or type(package_size) is not int:
        _voice_error("h06-voice-index-contract")
    _artifact_role, _path, expected_bytes, _digest = _VOICE_INDEXES[language]
    if type(raw) is not bytes or len(raw) != expected_bytes:
        _voice_error("h06-voice-index-size")
    value = _decode_voice_json(raw, f"index-{language}")
    if type(value) is not dict or set(value) != {
        "versionName",
        "version",
        "size",
        "assetHashList",
    }:
        _voice_error("h06-voice-index-fields")
    if (
        type(value["versionName"]) is not str
        or value["versionName"] != language
        or type(value["version"]) is not int
        or value["version"] != VOICE_VERSION
        or type(value["size"]) is not int
        or value["size"] != package_size
        or package_size != VOICE_PACKAGE_SIZES[language]
    ):
        _voice_error("h06-voice-index-version")
    entries = value["assetHashList"]
    if type(entries) is not list or len(entries) != VOICE_ENTRY_COUNTS[language]:
        _voice_error("h06-voice-index-entry-count")
    filenames = set()
    for entry in entries:
        if type(entry) is not str or not 1 <= len(entry) <= MAX_VOICE_ENTRY_BYTES:
            _voice_error("h06-voice-index-entry")
        try:
            entry.encode("ascii", errors="strict")
        except UnicodeError:
            _voice_error("h06-voice-index-entry")
        match = _VOICE_ENTRY.fullmatch(entry)
        if match is None:
            _voice_error("h06-voice-index-entry")
        filename = match.group("filename")
        size_text = match.group("size")
        if len(filename) > 255:
            _voice_error("h06-voice-index-entry")
        try:
            asset_size = int(size_text)
        except ValueError:
            _voice_error("h06-voice-index-entry")
        if not 1 <= asset_size <= MAX_VOICE_ASSET_BYTES:
            _voice_error("h06-voice-index-entry")
        if filename in filenames:
            _voice_error("h06-voice-index-duplicate-name")
        filenames.add(filename)


def _stage_resources(context, artifacts):
    """Validate the public voice artifacts from the bound context before TLS setup."""
    if (
        type(context) is not dict
        or context.get("artifacts") is not artifacts
        or not isinstance(artifacts, Mapping)
    ):
        _voice_error("h06-voice-context-invalid")

    package = artifacts.get("voice_package_list")
    if (
        type(package) is not bytes
        or len(package) != VOICE_PACKAGE_BYTES
        or hashlib.sha256(package).hexdigest() != VOICE_PACKAGE_SHA256
    ):
        _voice_error("h06-voice-package-integrity")
    package_sizes = _parse_voice_package_list(package)

    voice_resources: dict[str, bytes] = {}
    health_fields = {
        "voice_package_list_sha256": VOICE_PACKAGE_SHA256,
    }
    for language, (role, path, expected_bytes, expected_sha256) in _VOICE_INDEXES.items():
        raw = artifacts.get(role)
        if (
            type(raw) is not bytes
            or len(raw) != expected_bytes
            or hashlib.sha256(raw).hexdigest() != expected_sha256
        ):
            _voice_error("h06-voice-index-integrity")
        _parse_voice_hash_index(
            raw, language=language, package_size=package_sizes[language]
        )
        voice_resources[path] = raw
        health_fields[f"{role}_sha256"] = expected_sha256

    old_resource_index = artifacts.get("sdk_resource_index")
    if (
        type(old_resource_index) is not bytes
        or not 1 <= len(old_resource_index) <= _resources.MAX_RESOURCE_INDEX_BYTES
    ):
        _voice_error("h06-voice-base-resource-invalid")
    fixed_resources = {
        _resources.RESOURCE_PATH: old_resource_index,
        VOICE_PACKAGE_PATH: package,
        **voice_resources,
    }
    return MappingProxyType(fixed_resources), MappingProxyType(health_fields)


def prepare(context):
    """Validate this exact voice stage before loading the shared H06 listeners."""
    return _login.prepare_common(
        context,
        contract=STAGE_CONTRACT,
        stage_resources=_stage_resources,
    )


def run(context):
    """Run voice-resource observation on the shared H06 service lifecycle."""
    return _login.run_prepared(context, prepare_fn=prepare)
