"""Serve a local Mix profile after one seed-bound SDK callback is validated."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field, replace
import hashlib
import json
import re
import sys
import time
from types import MappingProxyType

from v5_server.business import h05_tls_resources_probe as _resources
from v5_server.business import h05_tls_token_login as _token
from v5_server.business import local_mix_identity as _mix
from v5_server.business import local_sdk_cache_seed as _seed


MODE = "tls-mix-login"
ENTRY = "v5_server.business.h05_tls_mix_login"
TOKEN_LOGIN_PATH = _token.TOKEN_LOGIN_PATH
MIX_LOGIN_PATH = _token.MIX_LOGIN_PATH
POLICY_PATH = _token.POLICY_PATH
TOKEN_LOGIN_HANDLER = _token.TOKEN_LOGIN_HANDLER
MIX_LOGIN_GET_HANDLER = _token.MIX_LOGIN_GET_HANDLER
MIX_LOGIN_POST_HANDLER = f"POST https://{_resources.OPEN_HOST}{MIX_LOGIN_PATH}"
POLICY_HANDLER = _token.POLICY_HANDLER

ARTIFACT_ROLES = _token.ARTIFACT_ROLES + ("local_mix_identity",)
DISABLED_PHASES = list(_token.DISABLED_PHASES)
HANDLERS = (
    *_token.HANDLERS[:8],
    MIX_LOGIN_POST_HANDLER,
    POLICY_HANDLER,
)

MAX_CONFIG_BYTES = _token.MAX_CONFIG_BYTES
MAX_TOKEN_RESPONSE_BYTES = _token.MAX_TOKEN_RESPONSE_BYTES
MAX_QUERY_BYTES = _token.MAX_QUERY_BYTES
MAX_BODY_BYTES = _token.MAX_BODY_BYTES
MAX_FORM_PAIRS = _token.MAX_FORM_PAIRS
MAX_JSON_DEPTH = _token.MAX_JSON_DEPTH
MAX_JSON_NODES = _token.MAX_JSON_NODES
MAX_STRING_LENGTH_METADATA = _token.MAX_STRING_LENGTH_METADATA
MAX_SEED_AGE_MS = _token.MAX_SEED_AGE_MS
MAX_CLOCK_SKEW_MS = _token.MAX_CLOCK_SKEW_MS
MAX_MIX_IDENTITY_AGE_MS = _mix.MIX_EXPIRY_MS

CONFIG_FIELDS = _token.CONFIG_FIELDS | frozenset({"local_mix_identity_sha256"})
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")
_APP_ID = re.compile(r"[0-9a-f]{32}\Z")
_TIMESTAMP = re.compile(r"[0-9]{13}\Z")
_NONCE = re.compile(r"[A-Za-z0-9]{6}\Z")
_SIGNATURE = re.compile(r"[0-9a-f]{32}\Z")
_SDK_UID = re.compile(r"[0-9]{18}\Z")
_FORM_FIELDS = frozenset(
    {"appId", "channelId", "timestamp", "nonce", "signature", "channelLoginRespInfo"}
)
_REJECTION_REASONS = frozenset(
    {
        "none",
        "parse",
        "oversized",
        "body-read",
        "method",
        "query",
        "encoding",
        "fields",
        "app-id-format",
        "channel-id",
        "timestamp-format",
        "clock-window",
        "nonce-format",
        "signature-format",
        "channel-response",
        "sdk-identity-mismatch",
        "seed-window",
        "identity-window",
    }
)

ProbeError = _resources.ProbeError
_DuplicateJsonKey = _resources._DuplicateJsonKey
_RequestRejected = _resources._RequestRejected

# The public SDK profile builder remains available to the controller contract.
build_token_response = _token.build_token_response
token_response_bytes = _token.token_response_bytes


def build_channel_response(seed: _seed.LocalSdkCacheSeed) -> dict[str, object]:
    """Build the exact native SDK callback wrapper used to bind a Mix request."""
    profile = _token.build_token_response(seed)["data"]
    present_fields = (
        "userId",
        "phone",
        "nickName",
        "gender",
        "token",
        "realNameValid",
        "inviteLimit",
        "realNameValidResult",
        "adult",
        "guest",
        "realNameUpdateLimit",
        "securityValid",
        "regionNo",
    )
    data = {name: profile[name] for name in present_fields}
    data.update(
        {
            "headUrl": None,
            "indulgeLimitStatus": None,
            "logoffApply": None,
        }
    )
    return {"errorCode": "0", "errorMsg": None, "data": data}


def _startup_config(raw: bytes) -> dict[str, object]:
    if type(raw) is not bytes or len(raw) > MAX_CONFIG_BYTES:
        raise ProbeError("h05-config-size")
    try:
        config = _resources._base._decode_json(raw)
    except _DuplicateJsonKey:
        raise ProbeError("h05-config-duplicate-key") from None
    except (ValueError, UnicodeError, RecursionError):
        raise ProbeError("h05-config-invalid") from None
    if type(config) is not dict or set(config) != CONFIG_FIELDS:
        raise ProbeError("h05-config-fields")
    if type(config.get("mode")) is not str or config["mode"] != MODE:
        raise ProbeError("h05-config-mode")
    if type(config.get("local_mix_identity_sha256")) is not str or _SHA256.fullmatch(
        config["local_mix_identity_sha256"]
    ) is None:
        raise ProbeError("h05-config-digest")

    # Validate every legacy field with the frozen token-login schema on a copy.
    # The actual input config remains bound to tls-mix-login in its artifact.
    legacy_config = dict(config)
    legacy_config.pop("local_mix_identity_sha256")
    legacy_config["mode"] = _token.MODE
    legacy_raw = json.dumps(
        legacy_config,
        ensure_ascii=True,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("ascii")
    _token._startup_config(legacy_raw)
    return config


def _identity_time_valid(identity: _mix.LocalMixIdentity, now_ms: int) -> bool:
    return (
        identity.created_unix_ms <= now_ms + MAX_CLOCK_SKEW_MS
        and now_ms - identity.created_unix_ms <= MAX_MIX_IDENTITY_AGE_MS
    )


def _seed_time_valid(seed: _seed.LocalSdkCacheSeed, now_ms: int) -> bool:
    return (
        seed.created_unix_ms <= now_ms + MAX_CLOCK_SKEW_MS
        and now_ms - seed.created_unix_ms <= MAX_SEED_AGE_MS
    )


def _strict_equal(actual: object, expected: object) -> bool:
    return _token._strict_equal(actual, expected)


def _channel_identity_matches(
    envelope: object, seed: _seed.LocalSdkCacheSeed
) -> tuple[bool, bool]:
    if type(envelope) is not dict or type(envelope.get("data")) is not dict:
        return False, False
    data = envelope["data"]
    token_value = data.get("token")
    token_match = _token._matches_seed_token([token_value], seed.sdk_token)
    user_id = data.get("userId")
    user_id_match = (
        type(user_id) is int
        and _SDK_UID.fullmatch(str(user_id)) is not None
        and user_id == seed.sdk_user_id
    )
    return token_match, user_id_match


def _parse_channel_response(value: object) -> dict[str, object]:
    if type(value) is not str:
        raise ValueError
    raw = value.encode("utf-8", errors="strict")
    parsed = _token._decode_mix_json(raw)
    if type(parsed) is not dict:
        raise ValueError
    return parsed


def _mix_rejection_reason(
    *,
    method: str,
    body_format: str,
    query_present: bool,
    values: dict[str, object],
    unknown_fields: int,
    channel_response: dict[str, object] | None,
    seed: _seed.LocalSdkCacheSeed,
    identity: _mix.LocalMixIdentity,
    now_ms: int,
    lease_issued_ms: int | None = None,
) -> str:
    if method != "POST":
        return "method"
    if query_present:
        return "query"
    if body_format != "form":
        return "encoding"
    if unknown_fields or set(values) != _FORM_FIELDS:
        return "fields"

    app_id = values["appId"]
    channel_id = values["channelId"]
    timestamp = values["timestamp"]
    nonce = values["nonce"]
    signature = values["signature"]
    if type(app_id) is not str or _APP_ID.fullmatch(app_id) is None:
        return "app-id-format"
    if type(channel_id) is not str or channel_id != "9":
        return "channel-id"
    if type(timestamp) is not str or _TIMESTAMP.fullmatch(timestamp) is None:
        return "timestamp-format"
    if abs(int(timestamp) - now_ms) > MAX_CLOCK_SKEW_MS:
        return "clock-window"
    if type(nonce) is not str or _NONCE.fullmatch(nonce) is None:
        return "nonce-format"
    if type(signature) is not str or _SIGNATURE.fullmatch(signature) is None:
        return "signature-format"
    if channel_response is None:
        return "channel-response"

    expected = build_channel_response(seed)
    if (
        set(channel_response) != {"errorCode", "errorMsg", "data"}
        or type(channel_response.get("data")) is not dict
        or set(channel_response["data"]) != set(expected["data"])
    ):
        return "channel-response"
    response_data = channel_response["data"]
    token_match, user_id_match = _channel_identity_matches(channel_response, seed)
    if not token_match or not user_id_match:
        return "sdk-identity-mismatch"
    if not _strict_equal(channel_response, expected):
        return "channel-response"
    if lease_issued_ms is None:
        if not _seed_time_valid(seed, now_ms):
            return "seed-window"
        if not _identity_time_valid(identity, now_ms):
            return "identity-window"
    elif not -MAX_CLOCK_SKEW_MS <= now_ms - lease_issued_ms <= min(MAX_SEED_AGE_MS, MAX_MIX_IDENTITY_AGE_MS):
        return "identity-window"
    return "none"


@dataclass(frozen=True, slots=True)
class _MixLoginExtension(_token._TokenLoginExtension):
    local_mix_identity: _mix.LocalMixIdentity = field(repr=False)
    local_mix_identity_sha256: str
    mix_response: bytes = field(repr=False)
    _mix_sdk_seed: _seed.LocalSdkCacheSeed = field(repr=False)
    lease_issued_ms: int | None = None

    MODE = MODE

    def health_response(self, instance: str, digest: str) -> bytes:
        body = json.dumps(
            {
                "instance": instance,
                "manifest_sha256": digest,
                "mode": self.MODE,
                "sdk_passed": False,
                "business_passed": False,
                "business_acceptance": False,
                "hall_passed": False,
                "local_sdk_cache_seed_sha256": self.local_sdk_cache_seed_sha256,
                "local_seed_id": self.local_seed_id,
                "sdk_token_response_sha256": self.sdk_token_response_sha256,
                "local_mix_identity_sha256": self.local_mix_identity_sha256,
            },
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("ascii")
        return _resources._json_response(body)

    async def _handle_mix_login(self, reader, raw: bytes) -> _resources.ExtensionResult:
        header = _token._mix_request_header(raw, "update")
        target = _token._token_probe._request_target(raw)
        query_present = target is not None and b"?" in target
        body = b""
        values: dict[str, object] = {}
        unknown_fields = 0
        channel_response: dict[str, object] | None = None
        local_seed_token_matched = False
        local_sdk_user_id_matched = False
        state = header.invalid_state or "parsed"
        rejection_reason: str | None = None

        if header.invalid_state is not None:
            rejection_reason = (
                "oversized" if header.invalid_state == "oversized" else "parse"
            )
        elif header.method != "POST":
            rejection_reason = "method"
        elif query_present:
            rejection_reason = "query"
        elif header.body_format != "form":
            rejection_reason = "encoding"
        else:
            if header.body_bytes:
                body, read_state = await _token._token_probe._read_body(
                    reader, header.body_bytes
                )
                if read_state != "read":
                    state = read_state
                    rejection_reason = (
                        "oversized" if read_state == "oversized" else "body-read"
                    )
            else:
                rejection_reason = "fields"

            if rejection_reason is None:
                try:
                    _fields, unknown_fields, values = _token._parse_form_object(
                        body, _FORM_FIELDS
                    )
                    state = "parsed"
                    if unknown_fields or set(values) != _FORM_FIELDS:
                        rejection_reason = "fields"
                    else:
                        try:
                            channel_response = _parse_channel_response(
                                values["channelLoginRespInfo"]
                            )
                        except (
                            _DuplicateJsonKey,
                            _RequestRejected,
                            ValueError,
                            UnicodeError,
                            RecursionError,
                            OverflowError,
                            TypeError,
                        ):
                            state = "invalid"
                            rejection_reason = "parse"
                        if channel_response is not None:
                            (
                                local_seed_token_matched,
                                local_sdk_user_id_matched,
                            ) = _channel_identity_matches(
                                channel_response, self._mix_sdk_seed
                            )
                except (
                    _DuplicateJsonKey,
                    _RequestRejected,
                    ValueError,
                    UnicodeError,
                    RecursionError,
                    OverflowError,
                    TypeError,
                ):
                    values = {}
                    unknown_fields = 0
                    channel_response = None
                    local_seed_token_matched = False
                    local_sdk_user_id_matched = False
                    state = "invalid"
                    rejection_reason = "parse"

        if rejection_reason is None:
            rejection_reason = _mix_rejection_reason(
                method=header.method,
                body_format=header.body_format,
                query_present=query_present,
                values=values,
                unknown_fields=unknown_fields,
                channel_response=channel_response,
                seed=self._mix_sdk_seed,
                identity=self.local_mix_identity,
                now_ms=time.time_ns() // 1_000_000,
                lease_issued_ms=self.lease_issued_ms,
            )
        if rejection_reason not in _REJECTION_REASONS:
            rejection_reason = "parse"
            state = "invalid"

        request_contract_matched = rejection_reason == "none"
        event = MappingProxyType(
            {
                "method": header.method,
                "body_format": header.body_format,
                "body_bytes": min(MAX_BODY_BYTES + 1, header.body_bytes),
                "observation_state": state,
                "request_contract_matched": request_contract_matched,
                "contract_rejection_reason": rejection_reason,
                "local_seed_token_matched": bool(local_seed_token_matched),
                "local_sdk_user_id_matched": bool(local_sdk_user_id_matched),
                "app_id_authenticated": False,
                "signature_authenticated": False,
                "response_kind": "local-mix-profile" if request_contract_matched else "refusal",
            }
        )
        if request_contract_matched:
            return _resources.ExtensionResult(
                _resources._json_response(self.mix_response),
                "mix-login",
                (("sdk_mix_login_request_shape", event),),
                status=200,
            )
        return _resources.ExtensionResult(
            _resources.REFUSAL_RESPONSE,
            "mix-login",
            (("sdk_mix_login_request_shape", event),),
            status=400,
        )

def prepare_from_binding(context, binding, *, renew_local_login=False) -> _resources._Prepared:
    """Prepare Mix-backed SDK responses from an already validated real context binding."""
    if (
        type(context) is not dict
        or type(binding) is not _resources._ContextBinding
        or type(context.get("manifest")) is not dict
        or binding.artifacts is not context.get("artifacts")
        or binding.cwd != context["manifest"].get("cwd")
    ):
        raise ProbeError("h05-context-invalid")
    _resources._sdk_listener_row(
        context["manifest"].get("listeners"), binding.row
    )
    artifacts = binding.artifacts
    if not set(ARTIFACT_ROLES).issubset(artifacts):
        raise ProbeError("h05-artifact-role-set")
    config = _startup_config(artifacts["sdk_probe_config"])

    seed_bytes = artifacts["local_sdk_cache_seed"]
    if type(seed_bytes) is not bytes or len(seed_bytes) > _seed.MAX_SEED_BYTES:
        raise ProbeError("h05-local-seed-size")
    seed_hash = hashlib.sha256(seed_bytes).hexdigest()
    if seed_hash != config["local_sdk_cache_seed_sha256"]:
        raise ProbeError("h05-local-seed-hash")
    try:
        seed = _seed.parse_seed(seed_bytes)
    except (ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
        raise ProbeError("h05-local-seed-invalid") from None

    token_response = _token._validate_token_response(
        artifacts["sdk_token_response"], config["sdk_token_response_sha256"], seed
    )
    identity_bytes = artifacts["local_mix_identity"]
    if type(identity_bytes) is not bytes or len(identity_bytes) > _mix.MAX_IDENTITY_BYTES:
        raise ProbeError("h05-local-mix-identity-size")
    identity_hash = hashlib.sha256(identity_bytes).hexdigest()
    if identity_hash != config["local_mix_identity_sha256"]:
        raise ProbeError("h05-local-mix-identity-hash")
    try:
        identity = _mix.parse_identity(
            identity_bytes,
            expected_sdk_seed_id=seed.seed_id,
            expected_sdk_seed_sha256=seed_hash,
        )
    except (ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
        raise ProbeError("h05-local-mix-identity-invalid") from None
    now_ms = time.time_ns() // 1_000_000
    lease_issued_ms = None
    if renew_local_login:
        # The bound save keeps its provisioned local identity. A verified
        # local service startup issues a separate, finite login lease.
        if seed.created_unix_ms > now_ms + MAX_CLOCK_SKEW_MS:
            raise ProbeError("h05-local-seed-window")
        if identity.created_unix_ms > now_ms + MAX_CLOCK_SKEW_MS:
            raise ProbeError("h05-local-mix-identity-window")
        lease_issued_ms = now_ms
    elif not _identity_time_valid(identity, now_ms):
        raise ProbeError("h05-local-mix-identity-window")

    mix_response_object = _mix.build_mix_response(identity, seed, seed_hash)
    if lease_issued_ms is not None:
        mix_response_object["data"].update(
            modifyDate=max(identity.created_unix_ms, lease_issued_ms),
            expireDate=lease_issued_ms + MAX_MIX_IDENTITY_AGE_MS,
        )
    mix_response = json.dumps(
        mix_response_object,
        ensure_ascii=True,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("ascii")
    policy_response = _token._policy_response_bytes(token_response)
    prepared = _resources.prepare_resources(
        context, config, sdk_listener=binding.row
    )
    extension = _MixLoginExtension(
        base_response=prepared.base_response,
        update_response=prepared.update_response,
        token_response=token_response,
        policy_response=policy_response,
        local_seed_id=seed.seed_id,
        local_sdk_cache_seed_sha256=seed_hash,
        sdk_token_response_sha256=config["sdk_token_response_sha256"],
        local_seed_token=seed.sdk_token,
        local_seed_created_unix_ms=seed.created_unix_ms if lease_issued_ms is None else lease_issued_ms,
        local_mix_identity=identity,
        local_mix_identity_sha256=identity_hash,
        mix_response=mix_response,
        _mix_sdk_seed=seed,
        lease_issued_ms=lease_issued_ms,
    )
    return replace(prepared, extension=extension)


def prepare(context) -> _resources._Prepared:
    """Bind all token-stage artifacts plus one seed-bound local Mix identity."""
    binding = _resources.prepare_context_binding(
        context,
        entry=ENTRY,
        artifact_roles=ARTIFACT_ROLES,
        handlers=HANDLERS,
    )
    return prepare_from_binding(context, binding)


def runtime_identity(context):
    """Expose the shared service's manifest-bound runtime identity check."""
    return _resources._runtime_identity(context)


def run(context) -> int:
    """Validate all bound inputs before entering the shared loopback TLS listener."""
    try:
        prepared = prepare(context)
        runtime_identity(context)
    except ProbeError as error:
        code = error.code
    except (KeyError, TypeError, ValueError, OSError):
        code = "h05-context-invalid"
    else:
        return asyncio.run(_resources.serve(context, prepared))
    instance = context.get("instance_id") if type(context) is dict else None
    if not _resources._base._valid_instance(instance):
        instance = "unavailable"
    print(
        json.dumps(
            {"event": "phase_rejected", "instance": instance, "phase": "sdk", "code": code},
            separators=(",", ":"),
        ),
        file=sys.stderr,
        flush=True,
    )
    return 1
