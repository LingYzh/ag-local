from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = Path(__file__).resolve().parent
for path in (str(ROOT), str(NETWORK_TESTS)):
    if path not in sys.path:
        sys.path.insert(0, path)

import test_h07_local_initialization as initialization_support
import test_h06_local_login as login_support
import test_h06_local_voice_login as voice_support
from v5_server.business import h05_tls_resources_probe as resources
from v5_server.business import h06_local_login as login
from v5_server.business import h06_local_voice_login as voice
from v5_server.business import h07_local_initialization as initialization


OPEN_HOST = "open.ys4fun.com"
APP_ID = "0123456789abcdef0123456789abcdef"
TIMESTAMP = "1760000000123"
NONCE = "PublicNonce123"
SIGNATURE = "syntactically-valid-but-unverified"
SECRET_SENTINEL = "public-query-secret-sentinel"


def _request(
    target: str,
    *,
    method: str = "GET",
    version: str = "HTTP/1.1",
    host: str = OPEN_HOST,
    headers: tuple[tuple[str, str], ...] = (),
) -> bytes:
    lines = [f"{method} {target} {version}", f"Host: {host}"]
    lines.extend(f"{name}: {value}" for name, value in headers)
    return ("\r\n".join(lines) + "\r\n\r\n").encode("ascii")


def _status(response: bytes) -> int:
    return int(response.split(b" ", 2)[1])


def _body(response: bytes) -> bytes:
    return response.split(b"\r\n\r\n", 1)[1]


def _mix_query(*, include_platform: bool = False) -> str:
    values = [
        f"appId={APP_ID}",
        f"timestamp={TIMESTAMP}",
        f"nonce={NONCE}",
        "channelId=9",
        f"signature={SIGNATURE}",
    ]
    if include_platform:
        values.append("platformType=3")
    return "&".join(values)


class _BodyReader:
    def __init__(self, body: bytes):
        self.body = body

    async def readexactly(self, size: int) -> bytes:
        if len(self.body) < size:
            raise asyncio.IncompleteReadError(self.body, size)
        result, self.body = self.body[:size], self.body[size:]
        return result


class _TimeoutReader:
    async def readexactly(self, _size: int) -> bytes:
        raise asyncio.TimeoutError()


class H07PublicSdkQueryTests(unittest.TestCase):
    def setUp(self):
        self.context, self.mix_identity, self.package, self.indexes = (
            initialization_support._initialization_context()
        )
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        config = json.dumps({'path': str(Path(temp.name) / 'settings.json')}).encode()
        self.context['artifacts']['settings_store_config'] = config
        self.context['manifest']['artifacts']['settings_store_config']['sha256'] = hashlib.sha256(config).hexdigest()
        mix_digest = hashlib.sha256(
            self.context["artifacts"]["local_mix_identity"]
        ).hexdigest()
        with (
            voice_support._synthetic_pins(self.package, self.indexes),
            patch.object(
                login._mix_login,
                "_startup_config",
                return_value={
                    "mode": login._mix_login.MODE,
                    "local_mix_identity_sha256": mix_digest,
                },
            ),
            patch.object(
                login._mix_login,
                "prepare_from_binding",
                side_effect=lambda actual, _binding: login_support._fake_prepared(
                    actual, self.mix_identity, mix_digest
                ),
            ),
            patch.object(initialization, "InitializationPlan", return_value=Mock()),
            patch.object(initialization._sdk_images, "LocalImageStore"),
        ):
            _broker, _local, self.prepared, _rows, _plan = initialization.prepare(
                self.context
            )
        self.extension = self.prepared.extension
        self.assertIsInstance(self.extension, initialization._sdk_images.SdkImageExtension)
        self.public_extension = self.extension.delegate
        self.assertIsInstance(self.public_extension, initialization._PublicSdkQueriesExtension)
        self.delegate = self.public_extension._extension._mix_extension

    def _call(
        self,
        raw: bytes,
        *,
        role: str = "update",
        body: bytes = b"",
        reader=None,
    ):
        body_reader = _BodyReader(body) if reader is None else reader
        return asyncio.run(self.extension.handle_request(body_reader, raw, role))

    def _assert_body_event(self, result, expected):
        self.assertEqual(len(result.events), 1)
        self.assertEqual(result.events[0][0], "sdk_public_query_request_shape")
        values = dict(result.events[0][1])
        self.assertEqual(
            set(values), {"method", "body_format", "body_bytes", "field_count"}
        )
        self.assertEqual(values, expected)
        return values

    def test_contract_appends_the_exact_public_sdk_handlers(self):
        self.assertEqual(
            initialization.PUBLIC_QUERY_HANDLERS,
            (
                "GET https://open.ys4fun.com/sdk-api/pass/gamecfg/getInfo",
                "GET https://open.ys4fun.com/sdk-api/pass/game/notice/getCurrent",
                "GET https://open.ys4fun.com/mix-sdk-api/pass/game/channelext/getAgeTip",
                "GET https://open.ys4fun.com/mix-sdk-api/pass/game/notice/getCurrent",
                "POST https://open.ys4fun.com/sdk-api/pass/gamecfg/getInfo",
                "POST https://open.ys4fun.com/sdk-api/pass/game/notice/getCurrent",
                "GET https://open.ys4fun.com/mix-sdk-api/pass/game/agreementupdate/getLatest",
            ),
        )
        self.assertEqual(initialization.HANDLERS, (*voice.HANDLERS, *initialization.PUBLIC_QUERY_HANDLERS, *initialization.SDK_IMAGE_HANDLERS))
        self.assertEqual(initialization.SDK_IMAGE_HANDLERS, initialization._sdk_images.HANDLERS)
        self.assertEqual(len(initialization.HANDLERS), 24)
        self.assertIn(38016, initialization.STAGE_CONTRACT.authentication_handlers)

    def test_all_four_public_routes_return_the_fixed_bodies(self):
        cases = (
            (
                "/sdk-api/pass/gamecfg/getInfo?sysNum=db74490714b447a28942cec32e0d286c&deployId=d320ed48319944b8b928803b1d49cde6",
                "game-config",
                initialization._PUBLIC_CONFIG_RESPONSE,
            ),
            (
                "/sdk-api/pass/game/notice/getCurrent",
                "sdk-notice",
                b'{"errorCode":"0"}',
            ),
            (
                "/mix-sdk-api/pass/game/channelext/getAgeTip?" + _mix_query(),
                "age-tip",
                b'{"errorCode":"0","data":""}',
            ),
            (
                "/mix-sdk-api/pass/game/notice/getCurrent?" + _mix_query(include_platform=True),
                "mix-notice",
                b'{"errorCode":"0"}',
            ),
            (
                "/mix-sdk-api/pass/game/agreementupdate/getLatest?" + _mix_query(),
                "agreement-update",
                initialization._PUBLIC_AGREEMENT_UPDATE_RESPONSE,
            ),
        )
        for target, request_kind, body in cases:
            with self.subTest(request_kind=request_kind):
                result = self._call(_request(target))
                self.assertIs(type(result), resources.ExtensionResult)
                self.assertEqual(result.status, 200)
                self.assertEqual(result.request_kind, request_kind)
                self.assertEqual(_status(result.response), 200)
                self.assertEqual(_body(result.response), body)
                if request_kind in {"game-config", "sdk-notice"}:
                    self._assert_body_event(
                        result,
                        {
                            "method": "GET",
                            "body_format": "none",
                            "body_bytes": 0,
                            "field_count": 0,
                        },
                    )
                else:
                    self.assertEqual(result.events, ())
                if request_kind == "agreement-update":
                    self.assertEqual(
                        hashlib.sha256(_body(result.response)).hexdigest(),
                        "370e3c2e5086f42da70d22b75e8c9f337854349a7e6682a0050a759a589e6ec0",
                    )

    def test_game_config_and_notice_accept_only_the_documented_empty_query_forms(self):
        for target in (
            "/sdk-api/pass/gamecfg/getInfo",
            "/sdk-api/pass/gamecfg/getInfo?",
            "/sdk-api/pass/game/notice/getCurrent?",
        ):
            with self.subTest(target=target):
                result = self._call(_request(target))
                self.assertEqual(result.status, 200)

    def test_known_routes_reject_wrong_host_role_and_method(self):
        cases = (
            (_request("/sdk-api/pass/gamecfg/getInfo", host="wrong.invalid"), "update"),
            (_request("/sdk-api/pass/gamecfg/getInfo"), "base"),
            (_request("/mix-sdk-api/pass/game/channelext/getAgeTip?" + _mix_query(), method="POST"), "update"),
            (_request("/sdk-api/pass/gamecfg/getInfo", version="HTTP/1.0"), "update"),
        )
        for raw, role in cases:
            with self.subTest(role=role, request=raw.split(b"\r\n", 1)[0]):
                result = self._call(raw, role=role)
                self.assertEqual(result.status, 400)
                self.assertEqual(result.response, resources.REFUSAL_RESPONSE)

    def test_known_routes_reject_body_framing_headers(self):
        cases = (
            (("Content-Length", "1"),),
            (("Transfer-Encoding", "chunked"),),
            (("Content-Encoding", "gzip"),),
        )
        for headers in cases:
            with self.subTest(headers=headers):
                result = self._call(
                    _request("/sdk-api/pass/gamecfg/getInfo", headers=headers)
                )
                self.assertEqual(result.status, 400)
                self.assertEqual(result.response, resources.REFUSAL_RESPONSE)

    def test_empty_content_length_and_content_type_are_allowed(self):
        cases = (
            (("Content-Length", "0"),),
            (("Content-Type", "application/json"),),
            (("Content-Length", "0"), ("Content-Type", "application/json")),
        )
        for headers in cases:
            with self.subTest(headers=headers):
                result = self._call(
                    _request("/sdk-api/pass/gamecfg/getInfo", headers=headers)
                )
                self.assertEqual(result.status, 200)

    def test_game_config_and_sdk_notice_accept_bounded_json_and_form_bodies_for_get_and_post(self):
        json_body = (
            b'{"device":"pc","detail":"'
            + SECRET_SENTINEL.encode("ascii")
            + b'","count":3,"enabled":true,"note":null}'
        )
        form_body = (
            b"region=pc&payload=" + SECRET_SENTINEL.encode("ascii") + b"&enabled=true"
        )
        cases = (
            (
                "POST",
                "/sdk-api/pass/gamecfg/getInfo?sysNum=db74490714b447a28942cec32e0d286c&deployId=d320ed48319944b8b928803b1d49cde6",
                "application/json; charset=utf-8",
                json_body,
                "game-config",
                5,
            ),
            (
                "GET",
                "/sdk-api/pass/gamecfg/getInfo",
                "application/x-www-form-urlencoded",
                form_body,
                "game-config",
                3,
            ),
            (
                "POST",
                "/sdk-api/pass/game/notice/getCurrent",
                "application/x-www-form-urlencoded",
                form_body,
                "sdk-notice",
                3,
            ),
            (
                "GET",
                "/sdk-api/pass/game/notice/getCurrent",
                "application/json",
                json_body,
                "sdk-notice",
                5,
            ),
        )
        for method, path, content_type, body, request_kind, field_count in cases:
            with self.subTest(method=method, path=path):
                raw = _request(
                    path,
                    method=method,
                    headers=(
                        ("Content-Length", str(len(body))),
                        ("Content-Type", content_type),
                    ),
                )
                result = self._call(raw, body=body)
                self.assertEqual(result.status, 200)
                self.assertEqual(result.request_kind, request_kind)
                expected_response = (
                    initialization._PUBLIC_CONFIG_RESPONSE
                    if request_kind == "game-config"
                    else b'{"errorCode":"0"}'
                )
                self.assertEqual(_body(result.response), expected_response)
                self._assert_body_event(
                    result,
                    {
                        "method": method,
                        "body_format": "json" if content_type.startswith("application/json") else "form",
                        "body_bytes": len(body),
                        "field_count": field_count,
                    },
                )
                self.assertNotIn(SECRET_SENTINEL.encode("ascii"), result.response)
                self.assertNotIn(SECRET_SENTINEL, repr(result.events))

    def test_game_config_and_sdk_notice_reject_malformed_or_unbounded_json_and_form_bodies(self):
        json_cases = (
            b'{"duplicate":1,"duplicate":2}',
            b'{"nested":{"key":1}}',
            b'{"array":[1,2]}',
            json.dumps({f"f{index}": index for index in range(33)}).encode("ascii"),
            json.dumps({"k" * 65: "value"}).encode("ascii"),
            json.dumps({"field": "v" * 2049}).encode("ascii"),
            b"not-json",
        )
        for body in json_cases:
            with self.subTest(body_prefix=body[:48]):
                result = self._call(
                    _request(
                        "/sdk-api/pass/gamecfg/getInfo",
                        method="POST",
                        headers=(
                            ("Content-Length", str(len(body))),
                            ("Content-Type", "application/json"),
                        ),
                    ),
                    body=body,
                )
                self.assertEqual(result.status, 400)
                self._assert_body_event(
                    result,
                    {
                        "method": "POST",
                        "body_format": "json",
                        "body_bytes": len(body),
                        "field_count": 0,
                    },
                )

        form_cases = (
            b"duplicate=1&duplicate=2",
            b"bad=%G0",
            b"bad=%FF",
            b"&empty-key=value",
            b"&".join(f"f{index}=v".encode("ascii") for index in range(33)),
            b"k" * 65 + b"=value",
            b"field=" + b"v" * 2049,
        )
        for body in form_cases:
            with self.subTest(body_prefix=body[:48]):
                result = self._call(
                    _request(
                        "/sdk-api/pass/gamecfg/getInfo",
                        method="POST",
                        headers=(
                            ("Content-Length", str(len(body))),
                            ("Content-Type", "application/x-www-form-urlencoded"),
                        ),
                    ),
                    body=body,
                )
                self.assertEqual(result.status, 400)
                self._assert_body_event(
                    result,
                    {
                        "method": "POST",
                        "body_format": "form",
                        "body_bytes": len(body),
                        "field_count": 0,
                    },
                )

    def test_game_config_and_sdk_notice_reject_unsupported_format_oversize_truncation_and_timeout(self):
        oversized = b"x" * (16 * 1024 + 1)
        unsupported = _request(
            "/sdk-api/pass/gamecfg/getInfo",
            method="POST",
            headers=(
                ("Content-Length", "1"),
                ("Content-Type", "text/plain"),
            ),
        )
        result = self._call(unsupported, body=b"x")
        self.assertEqual(result.status, 400)
        self._assert_body_event(
            result,
            {
                "method": "POST",
                "body_format": "unsupported",
                "body_bytes": 1,
                "field_count": 0,
            },
        )

        large_raw = _request(
            "/sdk-api/pass/gamecfg/getInfo",
            method="POST",
            headers=(
                ("Content-Length", str(len(oversized))),
                ("Content-Type", "application/json"),
            ),
        )
        result = self._call(large_raw)
        self.assertEqual(result.status, 400)
        self._assert_body_event(
            result,
            {
                "method": "POST",
                "body_format": "json",
                "body_bytes": 16 * 1024 + 1,
                "field_count": 0,
            },
        )

        small_body = b'{"field":"value"}'
        small_raw = _request(
            "/sdk-api/pass/game/notice/getCurrent",
            method="POST",
            headers=(
                ("Content-Length", str(len(small_body))),
                ("Content-Type", "application/json"),
            ),
        )
        for reader in (_BodyReader(b"{"), _TimeoutReader()):
            with self.subTest(reader=type(reader).__name__):
                result = self._call(small_raw, reader=reader)
                self.assertEqual(result.status, 400)
                self._assert_body_event(
                    result,
                    {
                        "method": "POST",
                        "body_format": "json",
                        "body_bytes": len(small_body),
                        "field_count": 0,
                    },
                )

        no_length_post = self._call(
            _request("/sdk-api/pass/gamecfg/getInfo", method="POST")
        )
        self.assertEqual(no_length_post.status, 400)

    def test_mix_notice_remains_get_only(self):
        result = self._call(
            _request(
                "/mix-sdk-api/pass/game/notice/getCurrent?"
                + _mix_query(include_platform=True),
                method="POST",
            )
        )
        self.assertEqual(result.status, 400)
        self.assertEqual(result.request_kind, "mix-notice")
        self.assertEqual(result.events, ())

    def test_mix_query_rejects_duplicates_bad_percent_unknown_keys_and_oversize(self):
        valid = _mix_query()
        cases = (
            "/mix-sdk-api/pass/game/channelext/getAgeTip?" + valid + "&channelId=9",
            "/mix-sdk-api/pass/game/channelext/getAgeTip?appId=%G0&timestamp="
            + TIMESTAMP
            + "&nonce="
            + NONCE
            + "&channelId=9&signature="
            + SIGNATURE,
            "/mix-sdk-api/pass/game/channelext/getAgeTip?" + valid + "&extra=value",
            "/mix-sdk-api/pass/game/channelext/getAgeTip?appId="
            + ("a" * 2050)
            + "&timestamp="
            + TIMESTAMP
            + "&nonce="
            + NONCE
            + "&channelId=9&signature="
            + SIGNATURE,
        )
        for target in cases:
            with self.subTest(target=target[:90]):
                result = self._call(_request(target))
                self.assertEqual(result.status, 400)
                self.assertEqual(result.response, resources.REFUSAL_RESPONSE)

    def test_other_invalid_public_queries_are_rejected_without_echoing_values(self):
        cases = (
            ("/sdk-api/pass/gamecfg/getInfo?sysNum=only-one-field", "game-config"),
            (
                "/sdk-api/pass/gamecfg/getInfo?sysNum=x&deployId=y&extra="
                + SECRET_SENTINEL,
                "game-config",
            ),
            (
                "/sdk-api/pass/game/notice/getCurrent?secret=" + SECRET_SENTINEL,
                "sdk-notice",
            ),
            ("/mix-sdk-api/pass/game/notice/getCurrent?" + _mix_query(), "mix-notice"),
            (
                "/mix-sdk-api/pass/game/channelext/getAgeTip?"
                + _mix_query().replace("channelId=9", "channelId=8"),
                "age-tip",
            ),
        )
        for target, request_kind in cases:
            with self.subTest(target=target[:90]):
                result = self._call(_request(target))
                self.assertEqual(result.status, 400)
                self.assertEqual(result.request_kind, request_kind)
                if request_kind in {"game-config", "sdk-notice"}:
                    self._assert_body_event(
                        result,
                        {
                            "method": "GET",
                            "body_format": "none",
                            "body_bytes": 0,
                            "field_count": 0,
                        },
                    )
                else:
                    self.assertEqual(result.events, ())
                self.assertNotIn(SECRET_SENTINEL.encode("ascii"), result.response)
                self.assertNotIn(SECRET_SENTINEL, repr(result.events))

    def test_unknown_routes_and_health_are_forwarded_to_the_existing_extension(self):
        raw = _request(
            "/sdk-api/pass/game/activate/log/add?secret=" + SECRET_SENTINEL
        )
        result = self._call(raw)
        self.assertEqual(result.request_kind, "base")
        self.assertEqual(self.delegate._delegated, 1)

        self.assertIsNone(
            self.extension.parse_plain_header(b"GET /health HTTP/1.1\r\n\r\n", "instance")
        )
        self.assertEqual(self.delegate._delegated, 1)

        health = self.extension.health_response("instance-1", "a" * 64)
        value = json.loads(_body(health))
        self.assertEqual(value["mode"], initialization.MODE)
        self.assertEqual(value["instance"], "instance-1")
        self.assertIn("login_plan_sha256", value)
        self.assertNotIn(SECRET_SENTINEL, health.decode("ascii"))


if __name__ == "__main__":
    unittest.main()
