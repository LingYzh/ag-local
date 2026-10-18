"""Serve a local synthetic captcha flow and observe one password request shape."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, replace
import hashlib
import json
import re
import ssl
import sys
from types import MappingProxyType

from v5_server.business import h05_tls_resources_probe as _resources


OPEN_HOST = _resources.OPEN_HOST
OPEN_AUTHORITY = _resources.OPEN_AUTHORITY
WEB_HOST = "webstatic.ys4fun.com"
WEB_AUTHORITY = f"{WEB_HOST}:443"
HEALTH_HANDLER = _resources.HEALTH_HANDLER
CONNECT_BASE_HANDLER = _resources.CONNECT_BASE_HANDLER
CONNECT_UPDATE_HANDLER = _resources.CONNECT_UPDATE_HANDLER
BASE_HANDLER = _resources.BASE_HANDLER
UPDATE_HANDLER = _resources.UPDATE_HANDLER
RESOURCE_HANDLER = _resources.RESOURCE_HANDLER
CONNECT_WEB_HANDLER = f"CONNECT {WEB_AUTHORITY}"
CAPTCHA_INIT_PATH = "/sdk-api/pass/captcha/init"
CAPTCHA_PAGE_PATH = "/gameweb/prod/geetest.html"
ACCOUNT_LOGIN_PATH = "/sdk-api/pass/user/login"
CAPTCHA_INIT_HANDLER = f"POST https://{OPEN_HOST}{CAPTCHA_INIT_PATH}"
CAPTCHA_PAGE_HANDLER = f"GET https://{WEB_HOST}{CAPTCHA_PAGE_PATH}"
ACCOUNT_LOGIN_HANDLER = f"OBSERVE POST https://{OPEN_HOST}{ACCOUNT_LOGIN_PATH}"

MODE = "tls-captcha-bridge"
ENTRY = "v5_server.business.h05_tls_captcha_bridge"
ARTIFACT_ROLES = _resources.ARTIFACT_ROLES + (
    "web_tls_certificate_pem",
    "web_tls_private_key_pem",
    "sdk_captcha_response",
    "sdk_captcha_page",
)
DISABLED_PHASES = list(_resources.DISABLED_PHASES)
HANDLERS = (
    CONNECT_BASE_HANDLER,
    CONNECT_UPDATE_HANDLER,
    HEALTH_HANDLER,
    BASE_HANDLER,
    UPDATE_HANDLER,
    RESOURCE_HANDLER,
    CONNECT_WEB_HANDLER,
    CAPTCHA_INIT_HANDLER,
    CAPTCHA_PAGE_HANDLER,
    ACCOUNT_LOGIN_HANDLER,
)

# Public appId retained for the Mix update-version fixture; captcha-init appId
# is observed as an opaque value and is not bound to this identifier.
APP_ID = "bd2fc85f8ecd35fd13deec46560bb36a"
PINNED_CAPTCHA_PAGE_SHA256 = "65ea16833570cec2e6a9b687ef078804aa496447ad3e5dca6354cc8f5fc1d0fa"
MAX_CONFIG_BYTES = _resources.MAX_CONFIG_BYTES
MAX_CAPTCHA_RESPONSE_BYTES = 16 * 1024
MAX_CAPTCHA_PAGE_BYTES = 32 * 1024
MAX_REQUEST_BODY_BYTES = _resources.MAX_CAPTCHA_BODY_BYTES
CAPTCHA_FORM_FIELDS = ("appId", "timestamp", "nonce", "signature")
ACCOUNT_LOGIN_FIELDS = (
    "appId",
    "channelId",
    "platformType",
    "regionNo",
    "account",
    "username",
    "phone",
    "phoneNumber",
    "mobile",
    "password",
    "pwd",
    "captchaId",
    "captcha",
    "captchaData",
    "captchaValidate",
    "geetest_challenge",
    "geetest_validate",
    "geetest_seccode",
    "timestamp",
    "nonce",
    "signature",
    "loginType",
    "type",
)

_CONFIG_FIELDS = frozenset(
    {
        "format_version",
        "tuple",
        "mode",
        "base_certificate_der_sha256",
        "open_certificate_der_sha256",
        "base_response_sha256",
        "update_response_sha256",
        "resource_index_sha256",
        "web_certificate_der_sha256",
        "captcha_response_sha256",
        "captcha_page_sha256",
    }
)
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")
_HEX_32 = re.compile(r"[0-9a-f]{32}\Z")
_DECIMAL_13 = re.compile(r"[0-9]{13}\Z")
_NONCE = re.compile(r"[A-Za-z0-9]{1,64}\Z")
_SIGNATURE = re.compile(r"[0-9A-Fa-f]{32}\Z")
_EXTERNAL_URL = re.compile(
    rb"https?://|\b(?:src|href|action)\s*=\s*['\"]\s*(?:https?:)?//|"
    rb"\burl\(\s*['\"]?\s*(?:https?:)?//|@import\b",
    re.IGNORECASE,
)
_CONNECT_WEB_LINE = f"{CONNECT_WEB_HANDLER} HTTP/1.1".encode("ascii")
_WEB_HOST_BYTES = frozenset({WEB_HOST.encode("ascii"), WEB_AUTHORITY.encode("ascii")})
_OPEN_HOST_BYTES = frozenset({OPEN_HOST.encode("ascii"), OPEN_AUTHORITY.encode("ascii")})
_WEB_PATH = CAPTCHA_PAGE_PATH.encode("ascii")
_CAPTCHA_INIT_BYTES = CAPTCHA_INIT_PATH.encode("ascii")
_ACCOUNT_LOGIN_BYTES = ACCOUNT_LOGIN_PATH.encode("ascii")
_CSP = (
    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
    "connect-src 'none'; img-src 'none'; font-src 'none'; object-src 'none'; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)

ProbeError = _resources.ProbeError
_DuplicateJsonKey = _resources._DuplicateJsonKey
_RequestRejected = _resources._RequestRejected


def _startup_config(raw: bytes) -> dict:
    if type(raw) is not bytes or len(raw) > MAX_CONFIG_BYTES:
        raise ProbeError("h05-config-size")
    try:
        config = _resources._base._decode_json(raw)
    except _DuplicateJsonKey:
        raise ProbeError("h05-config-duplicate-key") from None
    except (ValueError, UnicodeError, RecursionError):
        raise ProbeError("h05-config-invalid") from None
    if type(config) is not dict or set(config) != _CONFIG_FIELDS:
        raise ProbeError("h05-config-fields")
    if type(config["format_version"]) is not int or config["format_version"] != 1:
        raise ProbeError("h05-config-version")
    version_tuple = config["tuple"]
    if (
        type(version_tuple) is not dict
        or set(version_tuple) != {"app", "resource", "version"}
        or type(version_tuple["app"]) is not int
        or type(version_tuple["resource"]) is not int
        or type(version_tuple["version"]) is not str
        or version_tuple != {"app": 307, "resource": 321, "version": "5.3.1"}
    ):
        raise ProbeError("h05-config-tuple")
    if type(config["mode"]) is not str or config["mode"] != MODE:
        raise ProbeError("h05-config-mode")
    for name in _CONFIG_FIELDS - {"format_version", "tuple", "mode"}:
        if type(config[name]) is not str or _SHA256.fullmatch(config[name]) is None:
            raise ProbeError("h05-config-digest")
    return config


def _validate_captcha_response(raw: bytes, expected_sha256: str):
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_CAPTCHA_RESPONSE_BYTES:
        raise ProbeError("h05-captcha-response-size")
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ProbeError("h05-captcha-response-hash")
    try:
        response = _resources._base._decode_json(raw)
    except _DuplicateJsonKey:
        raise ProbeError("h05-captcha-response-duplicate-key") from None
    except (ValueError, UnicodeError, RecursionError):
        raise ProbeError("h05-captcha-response-invalid") from None
    if type(response) is not dict or set(response) != {"errorCode", "data"}:
        raise ProbeError("h05-captcha-response-shape")
    if type(response["errorCode"]) is not str or response["errorCode"] != "0":
        raise ProbeError("h05-captcha-response-code")
    data = response["data"]
    if type(data) is not dict or set(data) != {"providerType", "success", "clientInitParam"}:
        raise ProbeError("h05-captcha-response-data")
    if (
        type(data["providerType"]) is not str
        or data["providerType"] != "geetest_v3"
        or type(data["success"]) is not bool
        or data["success"] is not True
    ):
        raise ProbeError("h05-captcha-response-data")
    params = data["clientInitParam"]
    if type(params) is not dict or set(params) != {
        "success",
        "captchaId",
        "challenge",
        "geetestUserId",
        "newFailback",
        "offline",
    }:
        raise ProbeError("h05-captcha-response-client-init")
    if (
        type(params["success"]) is not bool
        or params["success"] is not True
        or type(params["newFailback"]) is not bool
        or params["newFailback"] is not True
        or type(params["offline"]) is not bool
        or params["offline"] is not False
        or any(type(params[name]) is not str or _HEX_32.fullmatch(params[name]) is None for name in ("captchaId", "challenge", "geetestUserId"))
    ):
        raise ProbeError("h05-captcha-response-client-init")
    return raw, params["captchaId"], params["challenge"]


def _validate_captcha_page(raw: bytes, expected_sha256: str) -> bytes:
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_CAPTCHA_PAGE_BYTES:
        raise ProbeError("h05-captcha-page-size")
    digest = hashlib.sha256(raw).hexdigest()
    if digest != expected_sha256 or digest != PINNED_CAPTCHA_PAGE_SHA256:
        raise ProbeError("h05-captcha-page-hash")
    try:
        raw.decode("utf-8", errors="strict")
    except UnicodeError:
        raise ProbeError("h05-captcha-page-encoding") from None
    if _EXTERNAL_URL.search(raw):
        raise ProbeError("h05-captcha-page-external-resource")
    return raw


@dataclass(frozen=True)
class _CaptchaBridgeExtension:
    base_response: bytes
    update_response: bytes
    captcha_response: bytes
    captcha_page: bytes
    captcha_id: str
    challenge: str
    web_certificate_thumbprint: str
    web_certificate_der_sha256: str
    captcha_response_sha256: str
    captcha_page_sha256: str

    MODE = MODE

    def parse_plain_header(self, raw: bytes, instance: str):
        request_line, headers = _resources._base._header_parts(raw)
        if request_line == _CONNECT_WEB_LINE:
            if headers.get(b"host") != WEB_AUTHORITY.encode("ascii"):
                raise _RequestRejected(reason="connect-host")
            return "web"
        return _resources._parse_plain_header(raw, instance)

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
                "web_certificate_thumbprint": self.web_certificate_thumbprint,
                "web_certificate_der_sha256": self.web_certificate_der_sha256,
                "captcha_response_sha256": self.captcha_response_sha256,
                "captcha_page_sha256": self.captcha_page_sha256,
            },
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("ascii")
        return _http_response(200, "OK", "application/json", body, cache_control="no-store")

    async def handle_request(self, reader, raw: bytes, role: str) -> _resources.ExtensionResult:
        target = _request_target(raw)
        path = target.partition(b"?")[0] if target is not None else b""
        if role == "web":
            return self._handle_page(raw, target)
        if role == "update" and path == _CAPTCHA_INIT_BYTES:
            return await self._handle_captcha_init(reader, raw)
        if role == "update" and path == _ACCOUNT_LOGIN_BYTES:
            return await self._handle_account_login(reader, raw)
        route = _resources._parse_tls_header(raw, role)
        response = (
            _resources._json_response(self.base_response)
            if route == "base"
            else _resources._json_response(self.update_response)
        )
        return _resources.ExtensionResult(response, route, status=200)

    def _handle_page(self, raw: bytes, target: bytes | None) -> _resources.ExtensionResult:
        request_line, headers = _resources._base._header_parts(raw)
        parts = request_line.split(b" ")
        if (
            len(parts) != 3
            or parts[0] != b"GET"
            or parts[2] != b"HTTP/1.1"
            or headers.get(b"host") not in _WEB_HOST_BYTES
            or target is None
            or b"#" in target
        ):
            raise _RequestRejected(404, reason="captcha-page-request")
        path, separator, query = target.partition(b"?")
        if path != _WEB_PATH or not separator:
            raise _RequestRejected(404, reason="captcha-page-route")
        if not _page_query_matches(query, self.captcha_id, self.challenge):
            raise _RequestRejected(reason="captcha-page-query")
        response = _http_response(
            200,
            "OK",
            "text/html; charset=utf-8",
            self.captcha_page,
            cache_control="no-store",
            extra_headers=(
                ("Content-Security-Policy", _CSP),
                ("Referrer-Policy", "no-referrer"),
                ("X-Content-Type-Options", "nosniff"),
            ),
        )
        return _resources.ExtensionResult(response, "captcha-page", status=200)

    async def _handle_captcha_init(self, reader, raw: bytes) -> _resources.ExtensionResult:
        candidate = _resources._body_request_header(
            raw,
            "update",
            expected_path=_CAPTCHA_INIT_BYTES,
            allowed_methods=(b"POST",),
            allow_query=False,
            minimum_body_bytes=1,
        )
        if candidate is None:
            return _resources.ExtensionResult(
                _resources.REFUSAL_RESPONSE,
                "captcha-init",
                (("sdk_captcha_request_shape", _shape_event("captcha-init", "invalid")),),
                status=400,
            )
        method, body_bytes, body_format, headers = candidate
        if body_bytes > MAX_REQUEST_BODY_BYTES:
            return _resources.ExtensionResult(
                _resources.REFUSAL_RESPONSE,
                "captcha-init",
                (("sdk_captcha_request_shape", _shape_event("captcha-init", "oversized", method, body_format, body_bytes)),),
                status=400,
            )
        if _media_type(headers.get(b"content-type", b"")) != "form":
            return _resources.ExtensionResult(
                _resources.REFUSAL_RESPONSE,
                "captcha-init",
                (("sdk_captcha_request_shape", _shape_event("captcha-init", "unsupported", method, body_format, body_bytes)),),
                status=400,
            )
        body, state = await _read_body(reader, body_bytes)
        if state != "read":
            return _resources.ExtensionResult(
                _resources.REFUSAL_RESPONSE,
                "captcha-init",
                (("sdk_captcha_request_shape", _shape_event("captcha-init", state, method, body_format, body_bytes)),),
                status=400,
            )
        values = {}
        try:
            fields, unknown_count, values = _resources._captcha_form_shape_values(
                body, CAPTCHA_FORM_FIELDS, require_equals=True
            )
            structurally_valid = (
                unknown_count == 0
                and {item["name"] for item in fields} == set(CAPTCHA_FORM_FIELDS)
                and set(values) == set(CAPTCHA_FORM_FIELDS)
            )
            valid = structurally_valid and _captcha_values_are_bounded(values)
        except (
            _DuplicateJsonKey,
            _RequestRejected,
            ValueError,
            UnicodeError,
            RecursionError,
            OverflowError,
        ):
            fields, unknown_count, valid = [], 0, False
        if not valid:
            extras = _captcha_metadata(values) if values else None
            return _resources.ExtensionResult(
                _resources.REFUSAL_RESPONSE,
                "captcha-init",
                (("sdk_captcha_request_shape", _shape_event(
                    "captcha-init", "invalid", method, body_format, body_bytes,
                    fields, unknown_count, extras,
                )),),
                status=400,
            )
        return _resources.ExtensionResult(
            _json_response(self.captcha_response),
            "captcha-init",
            (("sdk_captcha_request_shape", _shape_event(
                "captcha-init", "parsed", method, body_format, body_bytes,
                fields, unknown_count, _captcha_metadata(values),
            )),),
            status=200,
        )

    async def _handle_account_login(self, reader, raw: bytes) -> _resources.ExtensionResult:
        candidate = _resources._body_request_header(
            raw,
            "update",
            expected_path=_ACCOUNT_LOGIN_BYTES,
            allowed_methods=(b"POST",),
            allow_query=False,
            minimum_body_bytes=1,
        )
        if candidate is None:
            return _resources.ExtensionResult(
                _resources.REFUSAL_RESPONSE,
                "account-login",
                (("sdk_account_login_observed", _shape_event("account-login", "invalid")),),
                status=400,
            )
        method, body_bytes, body_format, headers = candidate
        if body_bytes > MAX_REQUEST_BODY_BYTES:
            state = "oversized"
            fields, unknown_count = [], 0
        elif _media_type(headers.get(b"content-type", b"")) not in {"json", "form"}:
            state = "unsupported"
            fields, unknown_count = [], 0
        else:
            body, read_state = await _read_body(reader, body_bytes)
            if read_state != "read":
                state = read_state
                fields, unknown_count = [], 0
            else:
                try:
                    media_type = _media_type(headers.get(b"content-type", b""))
                    if media_type == "json":
                        fields, unknown_count, _values = _resources._captcha_json_shape_values(
                            body, ACCOUNT_LOGIN_FIELDS
                        )
                    else:
                        fields, unknown_count, _values = _resources._captcha_form_shape_values(
                            body, ACCOUNT_LOGIN_FIELDS, require_equals=True
                        )
                    state = "parsed"
                except (
                    _DuplicateJsonKey,
                    _RequestRejected,
                    ValueError,
                    UnicodeError,
                    RecursionError,
                    OverflowError,
                ):
                    state = "invalid"
                    fields, unknown_count = [], 0
        return _resources.ExtensionResult(
            _resources.REFUSAL_RESPONSE,
            "account-login",
            (("sdk_account_login_observed", _shape_event("account-login", state, method, body_format, body_bytes, fields, unknown_count)),),
            status=400,
        )

def prepare(context) -> _resources._Prepared:
    """Validate the exact 12-artifact captcha stage before any listener starts."""
    binding = _resources.prepare_context_binding(
        context,
        entry=ENTRY,
        artifact_roles=ARTIFACT_ROLES,
        handlers=HANDLERS,
    )
    artifacts = binding.artifacts
    config = _startup_config(artifacts["sdk_probe_config"])
    prepared = _resources.prepare_resources(context, config)

    web_certificate_pem = artifacts["web_tls_certificate_pem"]
    web_private_key_pem = artifacts["web_tls_private_key_pem"]
    web_der = _resources._base._certificate_der(web_certificate_pem)
    web_der_sha256 = hashlib.sha256(web_der).hexdigest()
    if web_der_sha256 != config["web_certificate_der_sha256"]:
        raise ProbeError("h05-web-certificate-hash")
    captcha_response, captcha_id, challenge = _validate_captcha_response(
        artifacts["sdk_captcha_response"], config["captcha_response_sha256"]
    )
    captcha_page = _validate_captcha_page(
        artifacts["sdk_captcha_page"], config["captcha_page_sha256"]
    )
    web_context = _resources._load_host_tls_context(
        web_certificate_pem, web_private_key_pem, binding.cwd, WEB_HOST
    )
    extension = _CaptchaBridgeExtension(
        base_response=prepared.base_response,
        update_response=prepared.update_response,
        captcha_response=captcha_response,
        captcha_page=captcha_page,
        captcha_id=captcha_id,
        challenge=challenge,
        web_certificate_thumbprint=hashlib.sha1(web_der).hexdigest().upper(),
        web_certificate_der_sha256=web_der_sha256,
        captcha_response_sha256=config["captcha_response_sha256"],
        captcha_page_sha256=config["captcha_page_sha256"],
    )
    tls_contexts = MappingProxyType({**prepared.tls_contexts, "web": web_context})
    return replace(prepared, tls_contexts=tls_contexts, extension=extension)


def _shape_event(
    request_kind: str,
    state: str,
    method: str | None = None,
    body_format: str | None = None,
    body_bytes: int | None = None,
    fields: list | None = None,
    unknown_field_count: int = 0,
    extras: dict[str, object] | None = None,
) -> MappingProxyType:
    values = {
        "request_kind": request_kind,
        "observation_state": state,
        "fields": fields if fields is not None else [],
        "unknown_field_count": unknown_field_count,
    }
    if method is not None:
        values["method"] = method
    if body_format is not None:
        values["body_format"] = body_format
    if body_bytes is not None:
        values["body_bytes"] = min(MAX_REQUEST_BODY_BYTES + 1, body_bytes)
    if request_kind == "captcha-init" and extras is not None:
        values.update(extras)
    return MappingProxyType(values)


def _captcha_values_are_bounded(values: dict[str, str]) -> bool:
    if set(values) != set(CAPTCHA_FORM_FIELDS):
        return False
    for name in CAPTCHA_FORM_FIELDS:
        value = values.get(name)
        if (
            type(value) is not str
            or not value
            or not value.strip()
            or len(value) > 128
            or any(ord(character) < 32 or ord(character) == 127 for character in value)
        ):
            return False
    return True


def _captcha_metadata(values: dict[str, str]) -> dict[str, object]:
    known_values = {
        name: values[name]
        for name in CAPTCHA_FORM_FIELDS
        if type(values.get(name)) is str
    }
    field_metadata = [
        {
            "name": name,
            "length": min(129, len(value)),
            "decimal": value.isascii() and value.isdecimal(),
            "ascii_alnum": value.isascii() and value.isalnum(),
        }
        for name, value in known_values.items()
    ]
    return {
        "field_metadata": field_metadata,
        "legacy_constraint_checks": {
            "appId_matches_legacy": known_values.get("appId") == APP_ID,
            "timestamp_matches_legacy": _DECIMAL_13.fullmatch(
                known_values.get("timestamp", "")
            ) is not None,
            "nonce_matches_legacy": _NONCE.fullmatch(
                known_values.get("nonce", "")
            ) is not None,
            "signature_matches_legacy": _SIGNATURE.fullmatch(
                known_values.get("signature", "")
            ) is not None,
        },
    }


def _request_target(raw: bytes) -> bytes | None:
    if type(raw) is not bytes:
        return None
    request_line = raw.split(b"\r\n", 1)[0]
    parts = request_line.split(b" ")
    if len(parts) != 3:
        return None
    return parts[1]


def _page_query_matches(raw_query: bytes, captcha_id: str, challenge: str) -> bool:
    try:
        _resources._validate_percent_escapes(raw_query)
        values = {}
        for pair in raw_query.split(b"&"):
            if pair.count(b"=") != 1:
                return False
            raw_name, raw_value = pair.split(b"=", 1)
            if not raw_name:
                return False
            key = _resources._percent_decode(raw_name.replace(b"+", b" ")).decode("ascii", errors="strict")
            value = _resources._percent_decode(raw_value.replace(b"+", b" ")).decode("ascii", errors="strict")
            if key not in {"captchaId", "challenge", "success", "lang"} or key in values:
                return False
            values[key] = value
    except (UnicodeError, _RequestRejected, ValueError):
        return False
    return (
        set(values) in (
            {"captchaId", "challenge", "success"},
            {"captchaId", "challenge", "success", "lang"},
        )
        and values.get("captchaId") == captcha_id
        and values.get("challenge") == challenge
        and values.get("success") == "true"
        and values.get("lang", "zh-cn") == "zh-cn"
    )


def _media_type(raw: bytes) -> str:
    if type(raw) is not bytes:
        return "unsupported"
    pieces = [piece.strip(b" \t").lower() for piece in raw.split(b";")]
    if pieces and pieces[0] == b"application/json":
        if len(pieces) == 1 or pieces == [pieces[0], b"charset=utf-8"]:
            return "json"
    if pieces[0] == b"application/x-www-form-urlencoded":
        if len(pieces) == 1 or pieces == [pieces[0], b"charset=utf-8"]:
            return "form"
    return "unsupported"


async def _read_body(reader, body_bytes: int) -> tuple[bytes, str]:
    try:
        body = await asyncio.wait_for(
            reader.readexactly(body_bytes), timeout=_resources.REQUEST_TIMEOUT_SECONDS
        )
    except asyncio.TimeoutError:
        return b"", "timeout"
    except asyncio.IncompleteReadError:
        return b"", "eof"
    except (OSError, ConnectionError, ssl.SSLError, RuntimeError):
        return b"", "eof"
    return body, "read"


def _http_response(
    status: int,
    reason: str,
    content_type: str,
    body: bytes,
    *,
    cache_control: str,
    extra_headers: tuple[tuple[str, str], ...] = (),
) -> bytes:
    head = [
        f"HTTP/1.1 {status} {reason}",
        f"Content-Type: {content_type}",
        f"Cache-Control: {cache_control}",
        f"Content-Length: {len(body)}",
        "Connection: close",
    ]
    head.extend(f"{name}: {value}" for name, value in extra_headers)
    return "\r\n".join(head).encode("ascii") + b"\r\n\r\n" + body


def _json_response(body: bytes) -> bytes:
    return _http_response(200, "OK", "application/json", body, cache_control="no-store")


def run(context):
    return _run_bound(context)


def _run_bound(context) -> int:
    try:
        prepared = prepare(context)
        _resources._runtime_identity(context)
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
