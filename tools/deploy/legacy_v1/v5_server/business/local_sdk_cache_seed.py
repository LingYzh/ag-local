"""Generate and validate synthetic local SDK cache seed artifacts.

All identities and credentials in this module are generated for local
experiments. They are not read from or derived from an SDK profile.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import re
import secrets
import time
from typing import Callable
import uuid


FORMAT_VERSION = 1
APP_ID = 307
RESOURCE_ID = 321
CLIENT_VERSION = "5.3.1"
ORIGIN = "generated-local-sdk-cache"
PHONE = "13800000000"
PASSWORD = "AGLab001"

MAX_SEED_BYTES = 8192
MIN_CREATED_UNIX_MS = 1_000_000_000_000  # A 13-digit timestamp within 2000-2100.
MAX_CREATED_UNIX_MS = 4_102_444_800_000  # 2100-01-01T00:00:00Z.
MIN_SDK_USER_ID = 10**17
MAX_SDK_USER_ID = 9 * 10**17 - 1

SEED_KEYS = frozenset(
    {
        "format_version",
        "tuple",
        "origin",
        "seed_id",
        "created_unix_ms",
        "sdk_user_id",
        "sdk_token",
        "phone",
        "password",
    }
)
TUPLE_KEYS = frozenset({"app", "resource", "version"})

_LOWER_HEX_PREFIX = re.compile(r"[0-9a-f]{32}\Z")
_SDK_TOKEN = re.compile(r"[0-9a-f]{32}\.[0-9]{18}\Z")


def _require_exact_int(value: object, name: str) -> int:
    if type(value) is not int:
        raise ValueError(f"{name} must be an integer")
    return value


def _validate_seed_id(value: object) -> str:
    if type(value) is not str:
        raise ValueError("seed_id must be a UUID4 string")
    try:
        parsed = uuid.UUID(value)
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValueError("seed_id must be a UUID4 string") from exc
    if str(parsed) != value or parsed.version != 4 or parsed.variant != uuid.RFC_4122:
        raise ValueError("seed_id must be a canonical UUID4 string")
    return value


def _validate_seed_values(
    *,
    seed_id: object,
    created_unix_ms: object,
    sdk_user_id: object,
    sdk_token: object,
    phone: object,
    password: object,
) -> tuple[str, int, int, str, str, str]:
    checked_seed_id = _validate_seed_id(seed_id)

    checked_created_unix_ms = _require_exact_int(created_unix_ms, "created_unix_ms")
    if not MIN_CREATED_UNIX_MS <= checked_created_unix_ms <= MAX_CREATED_UNIX_MS:
        raise ValueError("created_unix_ms must be a 13-digit timestamp within 2000-2100")

    checked_sdk_user_id = _require_exact_int(sdk_user_id, "sdk_user_id")
    if not MIN_SDK_USER_ID <= checked_sdk_user_id <= MAX_SDK_USER_ID:
        raise ValueError("sdk_user_id must be an 18-digit positive integer")

    if (
        type(sdk_token) is not str
        or len(sdk_token) != 51
        or not _SDK_TOKEN.fullmatch(sdk_token)
    ):
        raise ValueError(
            "sdk_token must be 32 lowercase hexadecimal characters, a dot, and an 18-digit ID"
        )
    if sdk_token[33:] != str(checked_sdk_user_id):
        raise ValueError("sdk_token ID suffix must match sdk_user_id")

    if type(phone) is not str or phone != PHONE:
        raise ValueError("phone must be the fixed local experimental phone value")
    if type(password) is not str or password != PASSWORD:
        raise ValueError("password must be the fixed local experimental password value")

    return (
        checked_seed_id,
        checked_created_unix_ms,
        checked_sdk_user_id,
        sdk_token,
        phone,
        password,
    )


@dataclass(frozen=True, slots=True, repr=False)
class LocalSdkCacheSeed:
    """Validated synthetic seed values, with identifiers redacted from repr."""

    seed_id: str
    created_unix_ms: int
    sdk_user_id: int
    sdk_token: str
    phone: str
    password: str

    def __post_init__(self) -> None:
        _validate_seed_values(
            seed_id=self.seed_id,
            created_unix_ms=self.created_unix_ms,
            sdk_user_id=self.sdk_user_id,
            sdk_token=self.sdk_token,
            phone=self.phone,
            password=self.password,
        )

    def __repr__(self) -> str:
        return "LocalSdkCacheSeed(<redacted>)"

    def to_object(self) -> dict[str, object]:
        """Return the exact JSON seed envelope as a fresh mapping."""
        return {
            "format_version": FORMAT_VERSION,
            "tuple": {
                "app": APP_ID,
                "resource": RESOURCE_ID,
                "version": CLIENT_VERSION,
            },
            "origin": ORIGIN,
            "seed_id": self.seed_id,
            "created_unix_ms": self.created_unix_ms,
            "sdk_user_id": self.sdk_user_id,
            "sdk_token": self.sdk_token,
            "phone": self.phone,
            "password": self.password,
        }

    def cache_object(self) -> dict[str, str]:
        """Return the two local SDK preference values, with account JSON encoded as a string."""
        account = {
            "areaCode": 86,
            "phone": self.phone,
            "password": self.password,
            "lastLoginTime": self.created_unix_ms,
            "token": self.sdk_token,
            "isTimeout": False,
        }
        return {
            "YS_SDK_TOKEN_KEY": self.sdk_token,
            "YS_SDK_ACCOUNT": json.dumps(
                [account], ensure_ascii=False, separators=(",", ":"), allow_nan=False
            ),
        }


def validate_seed(data: object) -> LocalSdkCacheSeed:
    """Validate an exact seed document and return its immutable value object."""
    if type(data) is not dict:
        raise ValueError("seed must be a JSON object")
    if any(type(key) is not str for key in data):
        raise ValueError("seed keys must be strings")
    if frozenset(data) != SEED_KEYS or len(data) != len(SEED_KEYS):
        raise ValueError("seed has missing or unexpected keys")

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
        raise ValueError("origin must identify a generated local SDK cache")

    values = _validate_seed_values(
        seed_id=data["seed_id"],
        created_unix_ms=data["created_unix_ms"],
        sdk_user_id=data["sdk_user_id"],
        sdk_token=data["sdk_token"],
        phone=data["phone"],
        password=data["password"],
    )
    return LocalSdkCacheSeed(*values)


def make_seed(
    clock_ms: int | Callable[[], int] | None = None,
    token_factory: Callable[[], str] | None = None,
    id_factory: Callable[[], int] | None = None,
    seed_id_factory: Callable[[], str | uuid.UUID] | None = None,
) -> LocalSdkCacheSeed:
    """Create a fresh seed from local time and cryptographically secure randomness.

    ``token_factory`` supplies the 32-character lowercase hexadecimal token
    prefix. The final SDK token appends ``.<sdk_user_id>``.
    """
    if clock_ms is None:
        created_unix_ms: object = time.time_ns() // 1_000_000
    elif type(clock_ms) is int:
        created_unix_ms = clock_ms
    elif callable(clock_ms):
        created_unix_ms = clock_ms()
    else:
        raise TypeError("clock_ms must be an integer, callable, or None")

    uid_factory = secrets.randbelow if id_factory is None else id_factory
    if id_factory is None:
        sdk_user_id = uid_factory(8 * 10**17) + MIN_SDK_USER_ID
    else:
        if not callable(uid_factory):
            raise TypeError("id_factory must be callable")
        sdk_user_id = uid_factory()

    prefix_factory = (lambda: secrets.token_hex(16)) if token_factory is None else token_factory
    if not callable(prefix_factory):
        raise TypeError("token_factory must be callable")
    token_prefix = prefix_factory()
    if type(token_prefix) is not str or not _LOWER_HEX_PREFIX.fullmatch(token_prefix):
        raise ValueError("token_factory must return 32 lowercase hexadecimal characters")

    uuid_factory = uuid.uuid4 if seed_id_factory is None else seed_id_factory
    if not callable(uuid_factory):
        raise TypeError("seed_id_factory must be callable")
    generated_seed_id = uuid_factory()
    if type(generated_seed_id) is uuid.UUID:
        generated_seed_id = str(generated_seed_id)

    values = _validate_seed_values(
        seed_id=generated_seed_id,
        created_unix_ms=created_unix_ms,
        sdk_user_id=sdk_user_id,
        sdk_token=f"{token_prefix}.{sdk_user_id}",
        phone=PHONE,
        password=PASSWORD,
    )
    return LocalSdkCacheSeed(*values)


def serialize_seed(seed: LocalSdkCacheSeed) -> bytes:
    """Serialize the exact seed envelope as canonical compact UTF-8 JSON."""
    if type(seed) is not LocalSdkCacheSeed:
        raise TypeError("seed must be a LocalSdkCacheSeed")
    return json.dumps(
        seed.to_object(),
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def serialize_cache(seed: LocalSdkCacheSeed) -> bytes:
    """Serialize the two-key SDK cache object as canonical compact UTF-8 JSON."""
    if type(seed) is not LocalSdkCacheSeed:
        raise TypeError("seed must be a LocalSdkCacheSeed")
    return json.dumps(
        seed.cache_object(),
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def _reject_duplicate_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _reject_json_constant(value: str) -> object:
    raise ValueError(f"invalid JSON constant: {value}")


def parse_seed(rawbytes: bytes) -> LocalSdkCacheSeed:
    """Strictly parse a bounded UTF-8 seed artifact and validate its schema."""
    if type(rawbytes) is not bytes:
        raise TypeError("rawbytes must be bytes")
    if len(rawbytes) > MAX_SEED_BYTES:
        raise ValueError("seed document is too large")
    if rawbytes.startswith(b"\xef\xbb\xbf"):
        raise ValueError("UTF-8 BOM is not allowed")
    try:
        text = rawbytes.decode("utf-8", errors="strict")
        value = json.loads(
            text,
            object_pairs_hook=_reject_duplicate_pairs,
            parse_constant=_reject_json_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("seed must be strict UTF-8 JSON") from exc
    return validate_seed(value)
