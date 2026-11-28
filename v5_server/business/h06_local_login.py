"""Combine the accepted local SDK profile with bounded H06 gateway observation."""
from __future__ import annotations

import asyncio
from dataclasses import asdict, dataclass, replace
import hashlib
import hmac
import json
import re
import sys
from pathlib import Path
from types import MappingProxyType
from collections.abc import Mapping

from v5_server.business import h05_tls_mix_login as _mix_login
from v5_server.business import h05_tls_resources_probe as _resources
from v5_server.business.h06_session import (
    SCHEMA_SHA256,
    SessionBroker,
    SessionConfig,
    SessionError,
)
from v5_server.network.codec import Codec
from v5_server.network.framing import (
    FrameDirection,
    FramingError,
    IncrementalFrameDecoder,
    encode_server_frame,
)


MODE = "tls-gateway-observe"
ENTRY = "v5_server.business.h06_local_login"
SERVER_PATH = "/skzy-activity/gateway/get"
SERVER_HANDLER = (
    f"GET https://{_resources.BASE_HOST}{SERVER_PATH}"
    "?action=server&version=307&mixId=<local>"
)
HANDLERS = (*_mix_login.HANDLERS, SERVER_HANDLER)
ARTIFACT_ROLES = _mix_login.ARTIFACT_ROLES + ("schema", "local_session_config")
DISABLED_PHASES = ["initialization", "hall"]
_INITIALIZATION_ENABLED_PHASES = ["sdk", "gateway", "authentication", "initialization"]
_INITIALIZATION_DISABLED_PHASES = ["hall"]


@dataclass(frozen=True, slots=True)
class StageContract:
    mode: str
    entry: str
    artifact_roles: tuple[str, ...]
    sdk_handlers: tuple[str, ...]
    session_mode: str
    broker_mode: str = "gateway"
    authentication_handlers: tuple[int, ...] = (10042,)
    phase: str = "authentication"
    gateway_handlers: tuple[int, ...] = (10038,)


DEFAULT_CONTRACT = StageContract(
    mode=MODE,
    entry=ENTRY,
    artifact_roles=ARTIFACT_ROLES,
    sdk_handlers=HANDLERS,
    session_mode=MODE,
)

# Keep the accepted Mix startup contract public for controllers that build this stage.
CONFIG_FIELDS = _mix_login.CONFIG_FIELDS
MAX_TOKEN_RESPONSE_BYTES = _mix_login.MAX_TOKEN_RESPONSE_BYTES
build_token_response = _mix_login.build_token_response
token_response_bytes = _mix_login.token_response_bytes
_startup_config = _mix_login._startup_config

MAX_LOCAL_SESSION_CONFIG_BYTES = 4096
MAX_LOCAL_IDENTITY_TEXT_LENGTH = 256
MAX_SERVER_QUERY_BYTES = 2048
SERVER_ERROR_CODE = "0"
SERVER_CONFIG: tuple[dict[str, object], ...] = ()
APP_ID = "bd2fc85f8ecd35fd13deec46560bb36a"
PLATFORM_TYPE = 3

LOCAL_IDENTITY_FIELDS = (
    "account",
    "gateway_password",
    "channel_id",
    "app_id",
    "platform_type",
    "server_id",
    "game_ip",
    "game_port",
    "user_id",
)
_APP_ID = re.compile(r"[0-9a-f]{32}\Z")
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")
_DECIMAL = re.compile(r"[0-9]{1,10}\Z")
_BODY_HEADERS = frozenset(
    {
        b"content-type",
        b"content-encoding",
        b"content-language",
        b"content-location",
        b"content-md5",
        b"content-disposition",
        b"digest",
        b"expect",
    }
)

ProbeError = _resources.ProbeError
_DuplicateJsonKey = _resources._DuplicateJsonKey
_RequestRejected = _resources._RequestRejected


def _config_error(code: str) -> None:
    raise ProbeError(code)


def _exact_uint(value: object, bits: int) -> bool:
    return type(value) is int and 0 <= value < (1 << bits)


def _parse_local_session_config(
    raw: bytes, *, expected_mode: str = MODE, broker_mode: str = "gateway"
) -> tuple[dict[str, object], SessionConfig]:
    if type(broker_mode) is not str or broker_mode not in {"gateway", "authentication"}:
        _config_error("h06-local-session-config-broker-mode")
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_LOCAL_SESSION_CONFIG_BYTES:
        _config_error("h06-local-session-config-size")
    try:
        value = _resources._base._decode_json(raw)
    except _DuplicateJsonKey:
        _config_error("h06-local-session-config-duplicate-key")
    except (ValueError, UnicodeError, RecursionError, OverflowError):
        _config_error("h06-local-session-config-invalid")
    if type(value) is not dict or set(value) != {
        "format_version",
        "tuple",
        "mode",
        "local_mix_identity_sha256",
        "identity",
    }:
        _config_error("h06-local-session-config-fields")
    if type(value["format_version"]) is not int or value["format_version"] != 1:
        _config_error("h06-local-session-config-version")
    tuple_value = value["tuple"]
    if (
        type(tuple_value) is not dict
        or set(tuple_value) != {"app", "resource", "version"}
        or type(tuple_value.get("app")) is not int
        or tuple_value["app"] != 307
        or type(tuple_value.get("resource")) is not int
        or tuple_value["resource"] != 321
        or type(tuple_value.get("version")) is not str
        or tuple_value["version"] != "5.3.1"
    ):
        _config_error("h06-local-session-config-tuple")
    if type(expected_mode) is not str or value["mode"] != expected_mode:
        _config_error("h06-local-session-config-mode")
    mix_digest = value["local_mix_identity_sha256"]
    if type(mix_digest) is not str or _SHA256.fullmatch(mix_digest) is None:
        _config_error("h06-local-session-config-mix-digest")

    identity_fields = (
        LOCAL_IDENTITY_FIELDS
        if broker_mode == "gateway"
        else (*LOCAL_IDENTITY_FIELDS, "register_timestamp", "uid_sign")
    )
    identity = value["identity"]
    if type(identity) is not dict or set(identity) != set(identity_fields):
        _config_error("h06-local-session-config-identity-fields")
    for name in ("account", "gateway_password", "app_id", "game_ip"):
        item = identity[name]
        if type(item) is not str or not item or len(item) > MAX_LOCAL_IDENTITY_TEXT_LENGTH:
            _config_error("h06-local-session-config-identity-type")
        try:
            item.encode("utf-8", errors="strict")
        except UnicodeError:
            _config_error("h06-local-session-config-identity-text")
    if (
        type(identity["account"]) is not str
        or _DECIMAL.fullmatch(identity["account"]) is None
        or type(identity["gateway_password"]) is not str
        or not identity["gateway_password"].isascii()
        or type(identity["app_id"]) is not str
        or _APP_ID.fullmatch(identity["app_id"]) is None
        or type(identity["game_ip"]) is not str
        or identity["game_ip"] != "127.0.0.1"
    ):
        _config_error("h06-local-session-config-identity-value")
    integer_limits = {
        "channel_id": (32, 9),
        "platform_type": (32, None),
        "server_id": (32, None),
        "game_port": (16, None),
        "user_id": (64, None),
    }
    if broker_mode == "authentication":
        integer_limits["register_timestamp"] = (32, None)
    for name, (bits, expected) in integer_limits.items():
        item = identity[name]
        if not _exact_uint(item, bits) or (expected is not None and item != expected):
            _config_error("h06-local-session-config-identity-integer")
    if broker_mode == "authentication" and (
        identity["register_timestamp"] == 0
        or type(identity["uid_sign"]) is not str
        or re.fullmatch(r"[0-9a-f]{32}", identity["uid_sign"]) is None
    ):
        _config_error("h06-local-session-config-authentication-identity")
    if not 1 <= identity["game_port"] <= 65535:
        _config_error("h06-local-session-config-identity-integer")
    if identity["app_id"] != APP_ID:
        _config_error("h06-local-session-config-app-id")
    if identity["platform_type"] != PLATFORM_TYPE:
        _config_error("h06-local-session-config-platform")
    try:
        local = SessionConfig(**identity)
    except (SessionError, TypeError, ValueError):
        _config_error("h06-local-session-config-identity-invalid")
    return value, local


def build_server_response(session: SessionConfig, gateway_port: int) -> bytes:
    """Build the one-row local server list; keep the envelope isolated for evidence updates."""
    if not isinstance(session, SessionConfig):
        raise SessionError("explicit-local-session-config-required")
    if type(gateway_port) is not int or not 1 <= gateway_port <= 65535:
        raise SessionError("invalid-local-gateway-port-config")
    row = {
        "serverId": str(session.server_id),
        "ip": "127.0.0.1",
        "port": gateway_port,
        "maintain": False,
        "maintainReason": "",
        "env": "local",
        "newServerFlag": 1,
        "serverName": "AG Local",
        "config": [dict(item) for item in SERVER_CONFIG],
    }
    return json.dumps(
        {"data": [row], "errorCode": SERVER_ERROR_CODE},
        ensure_ascii=True,
        allow_nan=False,
        separators=(",", ":"),
    ).encode("ascii")


def _server_response_status(status: int) -> bytes:
    if status == 404:
        return _resources.NOT_FOUND_RESPONSE
    return _resources.REFUSAL_RESPONSE


class _LocalLoginExtension:
    MODE = MODE

    def __init__(
        self,
        mix_extension,
        *,
        local_session_config_sha256: str,
        schema_sha256: str,
        server_response: bytes,
        mix_user_id: int,
        mode: str = MODE,
        health_fields: Mapping[str, str] | None = None,
    ) -> None:
        self._mix_extension = mix_extension
        self.local_session_config_sha256 = local_session_config_sha256
        self.schema_sha256 = schema_sha256
        self.server_response = server_response
        self.mix_user_id = mix_user_id
        self.MODE = mode
        self.health_fields = MappingProxyType(dict(health_fields or {}))

    def __getattr__(self, name):
        return getattr(self._mix_extension, name)

    def health_response(self, instance: str, digest: str) -> bytes:
        response = self._mix_extension.health_response(instance, digest)
        _head, separator, raw = response.partition(b"\r\n\r\n")
        if not separator:
            raise _RequestRejected(reason="health-response")
        try:
            value = _resources._base._decode_json(raw)
        except (ValueError, UnicodeError, RecursionError):
            raise _RequestRejected(reason="health-response") from None
        if type(value) is not dict:
            raise _RequestRejected(reason="health-response")
        value["mode"] = self.MODE
        value["local_session_config_sha256"] = self.local_session_config_sha256
        value["schema_sha256"] = self.schema_sha256
        value.update(self.health_fields)
        body = json.dumps(value, separators=(",", ":"), ensure_ascii=True).encode("ascii")
        return _resources._json_response(body)

    def parse_plain_header(self, raw: bytes, instance: str):
        return self._mix_extension.parse_plain_header(raw, instance)

    async def handle_request(self, reader, raw: bytes, role: str):
        target = _mix_login._token._token_probe._request_target(raw)
        if target is not None:
            path = target.partition(b"?")[0]
            # The pinned native hotfix requests app 308 while retaining the
            # frozen 307/321 scripts and index. Only its fixed startup gateway
            # query aliases the existing local response; identity is unchanged.
            hotfix_base = _resources.BASE_PATH_QUERY.replace("version=307", "version=308").encode("ascii")
            if role == "base" and target == hotfix_base:
                first, separator, remainder = raw.partition(b"\r\n")
                canonical = first.replace(hotfix_base, _resources.BASE_PATH_QUERY.encode("ascii"), 1) + separator + remainder
                _resources._parse_tls_header(canonical, role)
                result = await self._mix_extension.handle_request(reader, canonical, role)
                return _resources.ExtensionResult(
                    result.response, result.request_kind,
                    result.events + (("sdk_gateway_version_compatibility", MappingProxyType({
                        "requested_app": 308, "local_app": 307, "local_resource": 321,
                    })),), result.status,
                )
            if (
                role == "base"
                and target == _resources.BASE_PATH_QUERY.encode("ascii")
            ):
                return await self._mix_extension.handle_request(reader, raw, role)
            if path == SERVER_PATH.encode("ascii"):
                return self._handle_server_request(raw, role)
        return await self._mix_extension.handle_request(reader, raw, role)

    def _handle_server_request(self, raw: bytes, role: str):
        try:
            request_line, headers = _resources._base._header_parts(raw)
        except _RequestRejected:
            raise
        parts = request_line.split(b" ")
        if (
            len(parts) != 3
            or parts[2] != b"HTTP/1.1"
            or parts[0] != b"GET"
            or role != "base"
            or headers.get(b"host") != _resources.BASE_HOST.encode("ascii")
        ):
            return _resources.ExtensionResult(
                _server_response_status(400), "server-list", status=400
            )
        if any(name in headers for name in _BODY_HEADERS):
            return _resources.ExtensionResult(
                _server_response_status(400), "server-list", status=400
            )
        target = parts[1]
        path, separator, query = target.partition(b"?")
        if path != SERVER_PATH.encode("ascii") or not separator:
            return _resources.ExtensionResult(
                _server_response_status(404), "server-list", status=404
            )
        if len(query) > MAX_SERVER_QUERY_BYTES:
            return _resources.ExtensionResult(
                _server_response_status(400), "server-list", status=400
            )
        try:
            _resources._validate_percent_escapes(query)
            values: dict[str, str] = {}
            for pair in query.split(b"&"):
                if pair.count(b"=") != 1:
                    raise ValueError
                raw_key, raw_value = pair.split(b"=", 1)
                key = _resources._percent_decode(raw_key).decode("ascii", errors="strict")
                value = _resources._percent_decode(raw_value).decode("ascii", errors="strict")
                if not key or not value or key in values:
                    raise ValueError
                values[key] = value
        except (ValueError, UnicodeError, _RequestRejected):
            return _resources.ExtensionResult(
                _server_response_status(400), "server-list", status=400
            )
        if set(values) != {"action", "version", "mixId"}:
            return _resources.ExtensionResult(
                _server_response_status(400), "server-list", status=400
            )
        if values["action"] != "server" or values["version"] not in ("307", "308"):
            return _resources.ExtensionResult(
                _server_response_status(404), "server-list", status=404
            )
        if values["mixId"] != str(self.mix_user_id):
            return _resources.ExtensionResult(
                _server_response_status(400), "server-list", status=400
            )
        metadata = MappingProxyType(
            {"request_contract_matched": True, "response_kind": "local-server-list"}
        )
        events = (("sdk_server_list_request_shape", metadata),)
        if values["version"] == "308":
            events += (("sdk_gateway_version_compatibility", MappingProxyType({
                "requested_app": 308, "local_app": 307, "local_resource": 321,
            })),)
        return _resources.ExtensionResult(
            _resources._json_response(self.server_response),
            "server-list",
            events,
            status=200,
        )


def _validated_manifest_binding(context, contract: StageContract = DEFAULT_CONTRACT):
    if (
        type(contract) is not StageContract
        or type(contract.mode) is not str
        or not contract.mode
        or type(contract.entry) is not str
        or not contract.entry
        or type(contract.artifact_roles) is not tuple
        or not contract.artifact_roles
        or any(type(role) is not str or not role for role in contract.artifact_roles)
        or len(set(contract.artifact_roles)) != len(contract.artifact_roles)
        or type(contract.sdk_handlers) is not tuple
        or any(type(handler) is not str or not handler for handler in contract.sdk_handlers)
        or len(set(contract.sdk_handlers)) != len(contract.sdk_handlers)
        or type(contract.session_mode) is not str
        or not contract.session_mode
        or type(contract.phase) is not str
        or contract.phase not in {"authentication", "initialization"}
        or type(contract.broker_mode) is not str
        or contract.broker_mode not in {"gateway", "authentication"}
        or type(contract.authentication_handlers) is not tuple
        or any(type(handler) is not int for handler in contract.authentication_handlers)
        or type(contract.gateway_handlers) is not tuple
        or any(type(handler) is not int for handler in contract.gateway_handlers)
    ):
        _config_error("h06-stage-contract-invalid")
    if contract.phase == "authentication":
        expected_gateway_handlers = (10038,)
        expected_authentication_handlers = (
            (10042,) if contract.broker_mode == "gateway" else (10042, 10200)
        )
        allowed_authentication_handlers = (expected_authentication_handlers,)
    else:
        if contract.broker_mode != "authentication":
            _config_error("h06-stage-contract-invalid")
        expected_gateway_handlers = (10038, 10050)
        expected_authentication_handlers = (
            10042, 10200, 10050, 32108, 12026, 14034, 32132, 19036, 27012,
            38014, 38016, 32054, 14042, 14102, 32044, 14046, 32016,
            30002, 30008, 30020, 30014, 30022, 14106, 14108,
            12002, 14104, 73020, 73016, 11010, 34024, 73012, 73014,
            14100, 52004, 52014, 71106, 71108, 71114,
            28010, 28014, 28016, 12046, 15016, 17012, 67012, 20012,
            30004, 14036, 46018, 14030, 14044, 34030, 34032, 34036,
            12112, 14014, 46016, 34034, 14120,
            13012, 13014, 13016, 13022, 13058, 46012, 46014, 46020, 46034,
            67002, 67004, 67006, 67008, 67010, 13028, 13030, 13032, 13034,
            13044, 13046, 13052, 13060, 50002, 50018, 14026, 14028, 14038, 14040, 50008, 50010, 50012, 13026, 13036, 13038, 13040, 63002, 63010, 43002, 43004, 35014, 54030, 54032, 54300, 54034, 17018, 24014, 13054,
            54038, 15024, 19030, 32042, 56002, 44016, 44024, 42004, 42002, 69002,
            32012, 32014, 32032, 32034, 32114, 32116, 32120,
            32038, 32056, 19034,
            91002, 91006, 91014, 91016,
            16012, 16018, 53004, 53006, 45202, 45104, 45102, 45112,
            20014, 20016, 45204, 45106, 44028, 44030, 18034, 16016, 16020, 14012, 30006, 50014, 13018, 14032, 73010, 14118, 46032, 14116, 46030, 20020, 15012, 14112, 14114, 15022, 58218, 52022, 58126, 58200, 88312, 30018, 17028, 17030, 34116, 13024,
            34012, 34118, 71116, 44014, 44032, 15020,
            73022, 52016, 52018, 73018, 59004, 60054, 68156,
            14510,
            58002, 58058, 63000, 58054, 12024, 58010, 58180, 58216,
            58018, 58164, 58186, 58102, 12012, 58104, 58114, 58106, 58100, 58012, 58138,
        )
        # Keep the published 205-command stage intact. The candidate PC core
        # uses exact tuples paired with its full module closure by the deployment validator.
        core_additions = (
            16010, 14016, 50006, 50016, 14512, 14514, 14516,
            58130, 58132, 58134, 58136, 58166, 44026,
            24030, 24032, 24034, 24036, 24038, 24062, 24064, 24066, 24068,
            14110, 14122, 34110, 34114, 11081, 61048, 61050,
            45108, 45110, 45004, 45006, 44010, 44012, 59002, 59006,
            49002, 49004, 49006, 49008, 49016, 49024,
            18010, 18012, 18014, 18016, 18018, 18020, 18022, 18024, 18026, 18028, 18030, 18032,
            66000, 66002, 66004, 66034, 66036, 66038,
            12120, 89402, 89404, 88030, 88100, 88306, 88300, 88316, 88008, 88200, 88202, 88218,
            88004, 88024, 88102, 88222, 88224, 24052, 24054, 59012, 59014, 89422, 89424, 89426,
        )
        original_core = (*expected_authentication_handlers, *core_additions, 75006, 75010, 75012,
                         89018, 89030, 89434, 89804, 89016, 89022, 89028, 89034,
                         89432, 89436, 89802, 89806, 89014, 89026)
        season_tip_core = (*original_core, 89036, 89038, 89438)
        # These three published manifests predate admission of 34114. Keep
        # their exact tuples in step with local_service_binding's upgrade path.
        historical_core = tuple(command for command in original_core if command != 34114)
        historical_season = (*historical_core, 89036, 89038, 89438)
        allowed_authentication_handlers = (
            expected_authentication_handlers,
            historical_core,
            historical_season,
            (*historical_season, 88212, 23012),
            (*expected_authentication_handlers, *core_additions),
            (*expected_authentication_handlers, *core_additions, 75006, 75010, 75012),
            (*expected_authentication_handlers, *core_additions, 75006, 75010, 75012,
             89018, 89030, 89434, 89804),
            original_core,
            season_tip_core,
            (*season_tip_core, 88212),
            (*season_tip_core, 88212, 23012),
            (*season_tip_core, 88212, 23012, 12030),
            (*season_tip_core, 88212, 23012, 12030, 89702, 89704, 89706, 89708),
            (*season_tip_core, 88212, 23012, 12030, 89702, 89704, 89706, 89708, 89002, 89004, 89006, 89008, 84332, 84334),
            (*season_tip_core, 88212, 23012, 12030, 89702, 89704, 89706, 89708, 89002, 89004, 89006, 89008, 84332, 84334,
             89102, 89104, 89108, 89116, 89118, 89120, 89122, 89126, 89128, 89130, 89138, 89142, 89144, 89146, 89148),
            (*season_tip_core, 88212, 23012, 12030, 89702, 89704, 89706, 89708, 89002, 89004, 89006, 89008, 84332, 84334,
             89102, 89104, 89108, 89116, 89118, 89120, 89122, 89126, 89128, 89130, 89138, 89142, 89144, 89146, 89148,
             85000, 85010, 85012, 85014, 85016, 85018, 85020, 85022, 85024, 85026, 85028, 85036, 85038),
            (*season_tip_core, 88212, 23012, 12030, 89702, 89704, 89706, 89708, 89002, 89004, 89006, 89008, 84332, 84334,
             89102, 89104, 89108, 89116, 89118, 89120, 89122, 89126, 89128, 89130, 89138, 89142, 89144, 89146, 89148,
             85000, 85010, 85012, 85014, 85016, 85018, 85020, 85022, 85024, 85026, 85028, 85036, 85038, 58198),
            (*season_tip_core, 88212, 23012, 12030, 89702, 89704, 89706, 89708, 89002, 89004, 89006, 89008, 84332, 84334,
             89102, 89104, 89108, 89116, 89118, 89120, 89122, 89126, 89128, 89130, 89138, 89142, 89144, 89146, 89148,
             85000, 85010, 85012, 85014, 85016, 85018, 85020, 85022, 85024, 85026, 85028, 85036, 85038, 58198, 32058),
            (*season_tip_core, 88212, 23012, 12030, 89702, 89704, 89706, 89708, 89002, 89004, 89006, 89008, 84332, 84334,
             89102, 89104, 89108, 89116, 89118, 89120, 89122, 89126, 89128, 89130, 89138, 89142, 89144, 89146, 89148,
             85000, 85010, 85012, 85014, 85016, 85018, 85020, 85022, 85024, 85026, 85028, 85036, 85038, 58198, 32058, 32068, 32070),
            (*season_tip_core, 88212, 23012, 12030, 89702, 89704, 89706, 89708, 89002, 89004, 89006, 89008, 84332, 84334,
             89102, 89104, 89108, 89116, 89118, 89120, 89122, 89126, 89128, 89130, 89138, 89142, 89144, 89146, 89148,
             85000, 85010, 85012, 85014, 85016, 85018, 85020, 85022, 85024, 85026, 85028, 85036, 85038, 58198, 32058, 32068, 32070, 32122, 32124, 32126, 32128, 32130),
            (*season_tip_core, 88212, 23012, 12030, 89702, 89704, 89706, 89708, 89002, 89004, 89006, 89008, 84332, 84334,
             89102, 89104, 89108, 89116, 89118, 89120, 89122, 89126, 89128, 89130, 89138, 89142, 89144, 89146, 89148,
             85000, 85010, 85012, 85014, 85016, 85018, 85020, 85022, 85024, 85026, 85028, 85036, 85038, 58198, 32058, 32068, 32070, 32122, 32124, 32126, 32128, 32130, 79602, 28820, 28822, 28830, 28832, 28834),
        )
        with_special_view = (*allowed_authentication_handlers[-1], 32134)
        with_common_plan = (*with_special_view, 13042)
        with_rogue_card = (*with_common_plan, 89602, 89604, 89606, 89608, 89610, 89612, 89616, 89618, 89620, 89622, 89624, 89626, 89628)
        with_expiry = (*with_rogue_card, 32040, 32060, 32064, 32112, 32206, 32208)
        with_sphero = (*with_expiry, 83003, 83005, 83007, 83009, 83011, 83013, 83018, 83022, 83024, 83040, 83126, 59016, 59018, 59020, 59022, 59024)
        with_dorm_templates = (*with_sphero, 58040, 58142, 58144)
        allowed_authentication_handlers += (with_special_view, with_common_plan, with_rogue_card, with_expiry,
            with_sphero, with_dorm_templates, (*with_dorm_templates, 58146), (*with_dorm_templates, 58146, 58174),
            (*with_dorm_templates, 58146, 58174, 58024), (*with_dorm_templates, 58146, 58174, 58024, 62012, 62016), (*with_dorm_templates, 58146, 58174, 58024, 62012, 62016, 62020),
            (*with_dorm_templates, 58146, 58174, 58024, 62012, 62016, 62020, 76152, 76154),
            (*with_dorm_templates, 58146, 58174, 58024, 62012, 62016, 62020, 76152, 76154, 58154, 58192, 68152, 68186))
        allowed_authentication_handlers += ((*allowed_authentication_handlers[-1], 64078, 64084, 58116, 58108, 58120, 63006),)
    if (
        contract.gateway_handlers != expected_gateway_handlers
        or contract.authentication_handlers not in allowed_authentication_handlers
    ):
        _config_error("h06-stage-contract-invalid")
    if type(context) is not dict:
        _config_error("h06-context-invalid")
    manifest = context.get("manifest")
    artifacts = context.get("artifacts")
    if type(manifest) is not dict or not isinstance(artifacts, Mapping):
        _config_error("h06-context-invalid")
    if manifest.get("phase") != contract.phase:
        _config_error("h06-phase-binding")
    if contract.phase == "authentication":
        if manifest.get("disabled_phases") != DISABLED_PHASES:
            _config_error("h06-disabled-phase-binding")
    else:
        if type(manifest.get("format_version")) is not int or manifest["format_version"] not in (2, 3):
            _config_error("h06-phase-format-binding")
        if manifest.get("enabled_phases") != _INITIALIZATION_ENABLED_PHASES:
            _config_error("h06-enabled-phase-binding")
        if manifest.get("disabled_phases") != _INITIALIZATION_DISABLED_PHASES:
            _config_error("h06-disabled-phase-binding")
    if manifest.get("entry") != contract.entry:
        _config_error("h06-entry-binding")
    required_roles = manifest.get("required_roles")
    if (
        type(required_roles) is not list
        or required_roles != list(contract.artifact_roles)
    ):
        _config_error("h06-artifact-role-set")
    declared = manifest.get("artifacts")
    if (
        type(declared) is not dict
        or set(declared) != set(contract.artifact_roles)
        or set(artifacts) != set(contract.artifact_roles)
    ):
        _config_error("h06-artifact-role-set")
    for role in contract.artifact_roles:
        spec = declared[role]
        raw = artifacts[role]
        if (
            type(spec) is not dict
            or set(spec) != {"path", "sha256"}
            or type(spec["path"]) is not str
            or not spec["path"]
            or type(spec["sha256"]) is not str
            or _SHA256.fullmatch(spec["sha256"]) is None
            or type(raw) is not bytes
            or hashlib.sha256(raw).hexdigest() != spec["sha256"]
        ):
            _config_error("h06-artifact-link-invalid")
    schema_spec = declared["schema"]
    if schema_spec["sha256"] != SCHEMA_SHA256:
        _config_error("h06-schema-binding")

    listeners = manifest.get("listeners")
    battle_enabled = contract.phase == "initialization" and manifest.get("format_version") == 3
    expected_capabilities = {"sdk", "gateway", "authentication"} | ({"battle_udp"} if battle_enabled else set())
    if type(listeners) is not list or len(listeners) != len(expected_capabilities):
        _config_error("h06-listener-capabilities")
    rows: dict[str, dict[str, object]] = {}
    ports = set()
    for row in listeners:
        if (
            type(row) is not dict
            or set(row) != {"capability", "address", "port"}
            or type(row.get("capability")) is not str
            or row["capability"] not in expected_capabilities
            or row["capability"] in rows
            or row["address"] != "127.0.0.1"
            or type(row["port"]) is not int
            or not 1 <= row["port"] <= 65535
            or row["port"] in ports
        ):
            _config_error("h06-listener-capabilities")
        rows[row["capability"]] = row
        ports.add(row["port"])
    if set(rows) != expected_capabilities:
        _config_error("h06-listener-capabilities")
    expected_handlers = {
        "sdk": list(contract.sdk_handlers),
        "gateway": list(contract.gateway_handlers),
        "authentication": list(contract.authentication_handlers),
    }
    if battle_enabled:
        expected_handlers["battle_udp"] = [100, 123, 130, 132]
    if manifest.get("handlers") != expected_handlers:
        _config_error("h06-handler-binding")
    cwd = manifest.get("cwd")
    if type(cwd) is not str or not Path(cwd).is_absolute():
        _config_error("h06-cwd-binding")
    if context.get("hall_passed", False) is not False:
        _config_error("h06-context-invalid")
    return manifest, artifacts, rows, cwd


def prepare_common(
    context,
    *,
    contract: StageContract = DEFAULT_CONTRACT,
    stage_resources=None,
    renew_local_login=False,
):
    """Prepare an H06-family stage from its actual, contract-bound context."""
    manifest, artifacts, rows, cwd = _validated_manifest_binding(context, contract)
    fixed_resources = None
    health_fields = MappingProxyType({})
    if stage_resources is not None:
        try:
            built_resources, built_health_fields = stage_resources(context, artifacts)
        except ProbeError:
            raise
        except (KeyError, TypeError, ValueError, UnicodeError, RecursionError, OverflowError):
            _config_error("h06-stage-resources-invalid")
        if (
            not isinstance(built_resources, Mapping)
            or not isinstance(built_health_fields, Mapping)
            or any(
                type(path) is not str
                or not path.startswith("/pc/resources/")
                or len(path) > 256
                or type(raw) is not bytes
                or len(raw) > _resources.MAX_RESOURCE_INDEX_BYTES
                for path, raw in built_resources.items()
            )
            or any(
                type(name) is not str
                or not name
                or len(name) > 128
                or type(value) is not str
                or len(value) > 128
                for name, value in built_health_fields.items()
            )
        ):
            _config_error("h06-stage-resources-invalid")
        fixed_resources = MappingProxyType(dict(built_resources))
        health_fields = MappingProxyType(dict(built_health_fields))
    config = _mix_login._startup_config(artifacts["sdk_probe_config"])
    if config["mode"] != _mix_login.MODE:
        _config_error("h06-sdk-config-mode")
    local_config_value, local = _parse_local_session_config(
        artifacts["local_session_config"],
        expected_mode=contract.session_mode,
        broker_mode=contract.broker_mode,
    )
    local_session_config_sha256 = hashlib.sha256(
        artifacts["local_session_config"]
    ).hexdigest()
    if local_config_value["local_mix_identity_sha256"] != config["local_mix_identity_sha256"]:
        _config_error("h06-local-session-mix-binding")
    if local.game_port != rows["authentication"]["port"]:
        _config_error("h06-game-listener-binding")
    binding = _resources._ContextBinding(
        MappingProxyType(dict(rows["sdk"])), artifacts, cwd
    )
    mix_options = {'renew_local_login': True} if renew_local_login else {}
    prepared = _mix_login.prepare_from_binding(context, binding, **mix_options)
    local_mix = prepared.extension.local_mix_identity
    if (
        local.account != str(local_mix.mix_user_id)
        or not hmac.compare_digest(local.gateway_password, local_mix.mix_token)
    ):
        _config_error("h06-local-session-mix-binding")
    broker = SessionBroker(Codec(artifacts["schema"], SCHEMA_SHA256), local)
    server_response = build_server_response(local, rows["gateway"]["port"])
    prepared = replace(
        prepared,
        fixed_resources=fixed_resources,
        extension=_LocalLoginExtension(
            prepared.extension,
            local_session_config_sha256=local_session_config_sha256,
            schema_sha256=SCHEMA_SHA256,
            server_response=server_response,
            mix_user_id=local_mix.mix_user_id,
            mode=contract.mode,
            health_fields=health_fields,
        ),
    )
    return broker, local, prepared, rows


def prepare(context):
    """Validate the original H06 stage contract before loading its listeners."""
    return prepare_common(context)


async def _serve_tcp_connection(
    reader, writer, broker, kind: str, capability: str, event, *, broker_mode: str = "gateway"
) -> None:
    handler = broker.new_connection(kind, broker_mode)
    decoder = IncrementalFrameDecoder(FrameDirection.CLIENT)
    last_command = None
    try:
        while True:
            chunk = await asyncio.wait_for(reader.read(4096), timeout=30)
            if not chunk:
                decoder.finish()
                return
            for frame in decoder.feed(chunk):
                last_command = frame.command
                response = handler.handle(frame)
                record = handler.events[-1]
                event("phase_request", capability=capability, **asdict(record))
                if response is not None:
                    writer.write(encode_server_frame(response))
                    await asyncio.wait_for(writer.drain(), timeout=5)
                    event(
                        "phase_response_sent",
                        capability=capability,
                        command=response.command,
                    )
    except SessionError:
        record = handler.events[-1]
        event("connection_rejected", capability=capability, **asdict(record))
    except (FramingError, asyncio.TimeoutError, OSError, ConnectionError):
        event(
            "connection_rejected",
            capability=capability,
            phase=(
                "gateway" if kind == "gateway"
                else "game_observation" if broker_mode == "gateway"
                else "initialization_boundary" if handler.state == "authenticated"
                else "authentication"
            ),
            command=last_command,
            code="tcp-input-invalid-or-timeout",
        )


def run_prepared(context, *, prepare_fn, broker_mode: str = "gateway"):
    """Run a prepared H06-family stage through the shared SDK/TCP lifecycle."""
    try:
        if type(broker_mode) is not str or broker_mode not in {"gateway", "authentication"}:
            _config_error("h06-broker-mode-invalid")
        broker, _local, prepared, rows = prepare_fn(context)
        instance, _digest = _resources._runtime_identity(context)
    except ProbeError as error:
        code = error.code
    except (SessionError, KeyError, TypeError, ValueError, OSError):
        code = "h06-context-invalid"
    else:
        def event(name, **values):
            print(
                json.dumps(
                    {"event": name, "instance": instance, **values},
                    separators=(",", ":"),
                ),
                flush=True,
            )

        def gateway(reader, writer):
            return _serve_tcp_connection(
                reader,
                writer,
                broker,
                "gateway",
                "gateway",
                event,
                broker_mode=broker_mode,
            )

        def authentication(reader, writer):
            return _serve_tcp_connection(
                reader,
                writer,
                broker,
                "game",
                "authentication",
                event,
                broker_mode=broker_mode,
            )

        listeners = (
            _resources.AdditionalListener("gateway", rows["gateway"], gateway),
            _resources.AdditionalListener(
                "authentication", rows["authentication"], authentication
            ),
        )
        return asyncio.run(
            _resources.serve(context, prepared, additional_listeners=listeners)
        )
    instance = context.get("instance_id") if type(context) is dict else None
    if not _resources._base._valid_instance(instance):
        instance = "unavailable"
    manifest = context.get("manifest") if type(context) is dict else None
    phase = manifest.get("phase") if type(manifest) is dict else None
    if type(phase) is not str or phase not in {"sdk", "gateway", "authentication"}:
        phase = "unknown"
    print(
        json.dumps(
            {"event": "phase_rejected", "instance": instance, "phase": phase, "code": code},
            separators=(",", ":"),
        ),
        file=sys.stderr,
        flush=True,
    )
    return 1


def run(context):
    """Run the original H06 stage with its immutable default contract."""
    return run_prepared(context, prepare_fn=prepare)
