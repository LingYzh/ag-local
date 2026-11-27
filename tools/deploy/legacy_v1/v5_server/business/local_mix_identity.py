"""Create and validate a synthetic local Mix identity.

This module is a pure value model. The response flags and dates below are
fictional policy for a local PC experiment; they are not evidence that a
native client accepts this response or that it matches an official service.
All identity values and tokens are generated locally.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
import re
import secrets
import time
from typing import Callable
import uuid

from .local_sdk_cache_seed import LocalSdkCacheSeed


FORMAT_VERSION = 2
APP_ID = 307
RESOURCE_ID = 321
CLIENT_VERSION = "5.3.1"
ORIGIN = "generated-local-mix-identity"

MAX_IDENTITY_BYTES = 8192
MIN_CREATED_UNIX_MS = 1_000_000_000_000
MAX_CREATED_UNIX_MS = 9_999_999_999_999
MIN_MIX_USER_ID = 2_147_483_648
MAX_MIX_USER_ID = 9_999_999_999
MIX_TOKEN_PREFIX_LENGTH = 32
MIX_TOKEN_LENGTH = 43
MIX_EXPIRY_MS = 30 * 24 * 60 * 60 * 1000

IDENTITY_KEYS = frozenset(
    {
        "format_version",
        "tuple",
        "origin",
        "identity_id",
        "created_unix_ms",
        "sdk_seed_id",
        "sdk_seed_sha256",
        "mix_user_id",
        "mix_token",
    }
)
TUPLE_KEYS = frozenset({"app", "resource", "version"})

_LOWER_HEX_PREFIX = re.compile(r"[0-9a-f]{32}\Z")
_LOWER_SHA256 = re.compile(r"[0-9a-f]{64}\Z")
_MIX_TOKEN = re.compile(r"[0-9a-f]{32}\.[0-9]{10}\Z")


def _require_exact_int(value: object, name: str) -> int:
    if type(value) is not int:
        raise ValueError(f"{name} must be an integer")
    return value


def _validate_uuid4(value: object, name: str) -> str:
    if type(value) is not str:
        raise ValueError(f"{name} must be a UUID4 string")
    try:
        parsed = uuid.UUID(value)
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValueError(f"{name} must be a UUID4 string") from exc
    if str(parsed) != value or parsed.version != 4 or parsed.variant != uuid.RFC_4122:
        raise ValueError(f"{name} must be a canonical UUID4 string")
    return value


def _validate_sdk_seed_sha256(value: object) -> str:
    if type(value) is not str or not _LOWER_SHA256.fullmatch(value):
        raise ValueError("sdk_seed_sha256 must be 64 lowercase hexadecimal characters")
    return value


def _validate_identity_values(
    *,
    identity_id: object,
    created_unix_ms: object,
    sdk_seed_id: object,
    sdk_seed_sha256: object,
    mix_user_id: object,
    mix_token: object,
) -> tuple[str, int, str, str, int, str]:
    checked_identity_id = _validate_uuid4(identity_id, "identity_id")
    checked_created_unix_ms = _require_exact_int(created_unix_ms, "created_unix_ms")
    if not MIN_CREATED_UNIX_MS <= checked_created_unix_ms <= MAX_CREATED_UNIX_MS:
        raise ValueError("created_unix_ms must be a positive 13-digit timestamp")

    checked_sdk_seed_id = _validate_uuid4(sdk_seed_id, "sdk_seed_id")
    checked_sdk_seed_sha256 = _validate_sdk_seed_sha256(sdk_seed_sha256)

    checked_mix_user_id = _require_exact_int(mix_user_id, "mix_user_id")
    if not MIN_MIX_USER_ID <= checked_mix_user_id <= MAX_MIX_USER_ID:
        raise ValueError("mix_user_id must be a 10-digit integer above Int32.MaxValue")
    if (
        type(mix_token) is not str
        or len(mix_token) != MIX_TOKEN_LENGTH
        or not _MIX_TOKEN.fullmatch(mix_token)
    ):
        raise ValueError(
            "mix_token must be 32 lowercase hexadecimal characters, a dot, and a 10-digit ID"
        )
    if mix_token[MIX_TOKEN_PREFIX_LENGTH + 1 :] != str(checked_mix_user_id):
        raise ValueError("mix_token ID suffix must match mix_user_id")

    return (
        checked_identity_id,
        checked_created_unix_ms,
        checked_sdk_seed_id,
        checked_sdk_seed_sha256,
        checked_mix_user_id,
        mix_token,
    )


@dataclass(frozen=True, slots=True, repr=False)
class LocalMixIdentity:
    """Validated synthetic Mix values, with IDs and credentials hidden in repr."""

    identity_id: str
    created_unix_ms: int
    sdk_seed_id: str
    sdk_seed_sha256: str
    mix_user_id: int
    mix_token: str

    def __post_init__(self) -> None:
        _validate_identity_values(
            identity_id=self.identity_id,
            created_unix_ms=self.created_unix_ms,
            sdk_seed_id=self.sdk_seed_id,
            sdk_seed_sha256=self.sdk_seed_sha256,
            mix_user_id=self.mix_user_id,
            mix_token=self.mix_token,
        )

    def __repr__(self) -> str:
        return "LocalMixIdentity(<redacted>)"

    def to_object(self) -> dict[str, object]:
        """Return the exact nine-key local identity envelope as a fresh mapping."""
        return {
            "format_version": FORMAT_VERSION,
            "tuple": {
                "app": APP_ID,
                "resource": RESOURCE_ID,
                "version": CLIENT_VERSION,
            },
            "origin": ORIGIN,
            "identity_id": self.identity_id,
            "created_unix_ms": self.created_unix_ms,
            "sdk_seed_id": self.sdk_seed_id,
            "sdk_seed_sha256": self.sdk_seed_sha256,
            "mix_user_id": self.mix_user_id,
            "mix_token": self.mix_token,
        }


def _validate_identity_object(data: object) -> LocalMixIdentity:
    if type(data) is not dict:
        raise ValueError("identity must be a JSON object")
    if any(type(key) is not str for key in data):
        raise ValueError("identity keys must be strings")
    if frozenset(data) != IDENTITY_KEYS or len(data) != len(IDENTITY_KEYS):
        raise ValueError("identity has missing or unexpected keys")

    if _require_exact_int(data["format_version"], "format_version") != FORMAT_VERSION:
        raise ValueError("unsupported format_version")
    tuple_data = data["tuple"]
    if type(tuple_data) is not dict or any(type(key) is not str for key in tuple_data):
        raise ValueError("tuple must be an object with exact SDK tuple fields")
    if frozenset(tuple_data) != TUPLE_KEYS or len(tuple_data) != len(TUPLE_KEYS):
        raise ValueError("tuple has missing or unexpected keys")
    if _require_exact_int(tuple_data["app"], "tuple.app") != APP_ID:
        raise ValueError("app must be the local 307 trial value")
    if _require_exact_int(tuple_data["resource"], "tuple.resource") != RESOURCE_ID:
        raise ValueError("resource must be the local 321 trial value")
    if type(tuple_data["version"]) is not str or tuple_data["version"] != CLIENT_VERSION:
        raise ValueError("version must be the local 5.3.1 trial value")
    if type(data["origin"]) is not str or data["origin"] != ORIGIN:
        raise ValueError("origin must identify a generated local Mix identity")

    values = _validate_identity_values(
        identity_id=data["identity_id"],
        created_unix_ms=data["created_unix_ms"],
        sdk_seed_id=data["sdk_seed_id"],
        sdk_seed_sha256=data["sdk_seed_sha256"],
        mix_user_id=data["mix_user_id"],
        mix_token=data["mix_token"],
    )
    return LocalMixIdentity(*values)


def _reject_duplicate_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _reject_json_constant(value: str) -> object:
    raise ValueError(f"invalid JSON constant: {value}")


def _parse_finite_float(value: str) -> float:
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError("non-finite JSON number is not allowed")
    return parsed


def _validate_sdk_seed_reference(
    sdk_seed: object, sdk_seed_sha256: object
) -> tuple[str, str]:
    if type(sdk_seed) is not LocalSdkCacheSeed:
        raise TypeError("sdk_seed must be a LocalSdkCacheSeed")
    checked_sha256 = _validate_sdk_seed_sha256(sdk_seed_sha256)
    checked_seed_id = _validate_uuid4(sdk_seed.seed_id, "sdk_seed.seed_id")
    return checked_seed_id, checked_sha256


def make_identity(
    sdk_seed: LocalSdkCacheSeed,
    sdk_seed_sha256: str,
    clock_ms: int | Callable[[], int] | None = None,
    token_factory: Callable[[], str] | None = None,
    id_factory: Callable[[], int] | None = None,
    identity_id_factory: Callable[[], str | uuid.UUID] | None = None,
) -> LocalMixIdentity:
    """Create a fresh local Mix identity tied to the supplied SDK seed reference.

    ``sdk_seed_sha256`` records a caller-supplied digest. The caller is
    responsible for computing it from the actual local seed file bytes; this
    pure model cannot establish that provenance. ``token_factory`` supplies
    the 32-character lowercase hexadecimal token prefix.
    """
    sdk_seed_id, checked_sha256 = _validate_sdk_seed_reference(
        sdk_seed, sdk_seed_sha256
    )

    if clock_ms is None:
        created_unix_ms: object = time.time_ns() // 1_000_000
    elif type(clock_ms) is int:
        created_unix_ms = clock_ms
    elif callable(clock_ms):
        created_unix_ms = clock_ms()
    else:
        raise TypeError("clock_ms must be an integer, callable, or None")

    if id_factory is None:
        mix_user_id = secrets.randbelow(MAX_MIX_USER_ID - MIN_MIX_USER_ID + 1) + MIN_MIX_USER_ID
    else:
        if not callable(id_factory):
            raise TypeError("id_factory must be callable")
        mix_user_id = id_factory()

    prefix_factory = (lambda: secrets.token_hex(16)) if token_factory is None else token_factory
    if not callable(prefix_factory):
        raise TypeError("token_factory must be callable")
    token_prefix = prefix_factory()
    if type(token_prefix) is not str or not _LOWER_HEX_PREFIX.fullmatch(token_prefix):
        raise ValueError("token_factory must return 32 lowercase hexadecimal characters")

    uuid_factory = uuid.uuid4 if identity_id_factory is None else identity_id_factory
    if not callable(uuid_factory):
        raise TypeError("identity_id_factory must be callable")
    generated_identity_id = uuid_factory()
    if type(generated_identity_id) is uuid.UUID:
        generated_identity_id = str(generated_identity_id)

    values = _validate_identity_values(
        identity_id=generated_identity_id,
        created_unix_ms=created_unix_ms,
        sdk_seed_id=sdk_seed_id,
        sdk_seed_sha256=checked_sha256,
        mix_user_id=mix_user_id,
        mix_token=f"{token_prefix}.{mix_user_id}",
    )
    return LocalMixIdentity(*values)


def serialize_identity(identity: LocalMixIdentity) -> bytes:
    """Serialize the exact local identity envelope as canonical ASCII JSON."""
    if type(identity) is not LocalMixIdentity:
        raise TypeError("identity must be a LocalMixIdentity")
    # Revalidate at the serialization boundary in case a caller bypassed the
    # frozen dataclass guard with low-level object mutation.
    _validate_identity_values(
        identity_id=identity.identity_id,
        created_unix_ms=identity.created_unix_ms,
        sdk_seed_id=identity.sdk_seed_id,
        sdk_seed_sha256=identity.sdk_seed_sha256,
        mix_user_id=identity.mix_user_id,
        mix_token=identity.mix_token,
    )
    return json.dumps(
        identity.to_object(),
        ensure_ascii=True,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("ascii")


def parse_identity(
    rawbytes: bytes,
    *,
    expected_sdk_seed_id: str,
    expected_sdk_seed_sha256: str,
) -> LocalMixIdentity:
    """Strictly parse a bounded identity document tied to the expected SDK seed."""
    if type(rawbytes) is not bytes:
        raise TypeError("rawbytes must be bytes")
    if len(rawbytes) > MAX_IDENTITY_BYTES:
        raise ValueError("identity document is too large")
    if rawbytes.startswith(b"\xef\xbb\xbf"):
        raise ValueError("UTF-8 BOM is not allowed")

    checked_expected_seed_id = _validate_uuid4(
        expected_sdk_seed_id, "expected_sdk_seed_id"
    )
    checked_expected_sha256 = _validate_sdk_seed_sha256(
        expected_sdk_seed_sha256
    )
    try:
        text = rawbytes.decode("utf-8", errors="strict")
        value = json.loads(
            text,
            object_pairs_hook=_reject_duplicate_pairs,
            parse_constant=_reject_json_constant,
            parse_float=_parse_finite_float,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("identity must be strict UTF-8 JSON") from exc

    identity = _validate_identity_object(value)
    if identity.sdk_seed_id != checked_expected_seed_id:
        raise ValueError("identity references a different SDK seed ID")
    if identity.sdk_seed_sha256 != checked_expected_sha256:
        raise ValueError("identity references a different SDK seed hash")
    return identity


def build_mix_response(
    identity: LocalMixIdentity,
    sdk_seed: LocalSdkCacheSeed,
    sdk_seed_sha256: str,
) -> dict[str, object]:
    """Build the fictional PC experiment response shape for the local Mix model.

    The flags, channel values, and 30-day expiry policy are explicitly local
    experiment choices. The Mix ID remains a JSON integer and is bounded to
    the local v2 range above Int32.MaxValue. Nothing here claims that the
    native client accepts the response or that it reproduces an official one.
    """
    if type(identity) is not LocalMixIdentity:
        raise TypeError("identity must be a LocalMixIdentity")
    seed_id, checked_sha256 = _validate_sdk_seed_reference(sdk_seed, sdk_seed_sha256)
    _validate_identity_values(
        identity_id=identity.identity_id,
        created_unix_ms=identity.created_unix_ms,
        sdk_seed_id=identity.sdk_seed_id,
        sdk_seed_sha256=identity.sdk_seed_sha256,
        mix_user_id=identity.mix_user_id,
        mix_token=identity.mix_token,
    )
    if identity.sdk_seed_id != seed_id:
        raise ValueError("identity references a different SDK seed ID")
    if identity.sdk_seed_sha256 != checked_sha256:
        raise ValueError("identity references a different SDK seed hash")

    created_unix_ms = identity.created_unix_ms
    return {
        "errorCode": "0",
        "data": {
            "id": identity.mix_user_id,
            "createDate": created_unix_ms,
            "modifyDate": created_unix_ms,
            "gameId": 3,
            "channelId": 9,
            "channelUserId": str(sdk_seed.sdk_user_id),
            "token": identity.mix_token,
            "expireDate": created_unix_ms + MIX_EXPIRY_MS,
            "enableLogin": True,
            "enablePay": False,
            "enableNewRole": False,
            "totalRecharge": 0,
            "registerFlag": False,
            "inviteLimit": False,
            "targetChannelId": 9,
        },
    }
