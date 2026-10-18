from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
from types import MappingProxyType
import unittest
from unittest.mock import patch


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = Path(__file__).resolve().parent
for search_path in (REPOSITORY_ROOT, NETWORK_TESTS):
    if str(search_path) not in sys.path:
        sys.path.insert(0, str(search_path))

from test_h05_tls_resources_probe import _RunningProbe, _context, _request, _reserve_loopback_port
from v5_server.business import h05_tls_base_probe as base_probe
from v5_server.business import h05_tls_resources_probe as probe


OPENSSL = Path(r"C:\Program Files\Git\usr\bin\openssl.exe")
HEADER_SENTINEL = "AUTHORIZATION_VALUE_SENTINEL_8452"
QUERY_SENTINEL = "URL_QUERY_VALUE_SENTINEL_9173"
CAPTCHA_QUERY_SENTINEL = "CAPTCHA_QUERY_VALUE_SENTINEL_2741"
LOGIN_BODY = (
    b'{"username":"LOGIN_USERNAME_SENTINEL_1427",'
    b'"password":"LOGIN_PASSWORD_SENTINEL_6381",'
    b'"authorization":"LOGIN_AUTHORIZATION_SENTINEL_9504"}'
)


class H05RequestRejectionDiagnosticsTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        if not OPENSSL.is_file():
            raise unittest.SkipTest("Git for Windows OpenSSL is unavailable")
        cls._temporary = tempfile.TemporaryDirectory(prefix="ag-local-h05-diagnostic-test-")
        cls.fixture_dir = Path(cls._temporary.name)
        cls.certificate_path = cls.fixture_dir / "synthetic-cert.pem"
        cls.private_key_path = cls.fixture_dir / "synthetic-key.pem"
        result = subprocess.run(
            [
                str(OPENSSL),
                "req",
                "-x509",
                "-newkey",
                "rsa:2048",
                "-nodes",
                "-keyout",
                str(cls.private_key_path),
                "-out",
                str(cls.certificate_path),
                "-days",
                "1",
                "-subj",
                "/CN=synthetic-resource-probe.invalid",
            ],
            cwd=cls.fixture_dir,
            capture_output=True,
            check=False,
            timeout=30,
        )
        if result.returncode != 0:
            cls._temporary.cleanup()
            raise RuntimeError("synthetic diagnostic TLS fixture generation failed")
        cls.certificate_pem = cls.certificate_path.read_bytes()
        cls.private_key_pem = cls.private_key_path.read_bytes()

    @classmethod
    def tearDownClass(cls):
        temporary = getattr(cls, "_temporary", None)
        if temporary is not None:
            temporary.cleanup()

    def _synthetic_tls_context(self, port: int):
        certificate_der = ssl.PEM_cert_to_DER_cert(self.certificate_pem.decode("ascii"))
        context = _context(
            port,
            artifacts_updates={
                "base_tls_certificate_pem": self.certificate_pem,
                "base_tls_private_key_pem": self.private_key_pem,
                "open_tls_certificate_pem": self.certificate_pem,
                "open_tls_private_key_pem": self.private_key_pem,
            },
            config_updates={
                "base_certificate_der_sha256": hashlib.sha256(certificate_der).hexdigest(),
                "open_certificate_der_sha256": hashlib.sha256(certificate_der).hexdigest(),
            },
        )
        context["manifest"]["cwd"] = str(self.fixture_dir.resolve())
        for role, raw in context["artifacts"].items():
            context["manifest"]["artifacts"][role]["sha256"] = hashlib.sha256(raw).hexdigest()
        return context, probe.prepare(context)

    def _assert_captcha_shape(
        self,
        event: dict,
        *,
        method: str,
        body_format: str,
        state: str,
        fields: list[dict],
        unknown_field_count: int,
        body_bytes: int | None,
    ) -> None:
        expected_keys = {
            "event",
            "instance",
            "connection",
            "role",
            "request_kind",
            "method",
            "body_format",
            "observation_state",
            "fields",
            "unknown_field_count",
        }
        if body_bytes is not None:
            expected_keys.add("body_bytes")
            self.assertEqual(event.get("body_bytes"), body_bytes)
        self.assertEqual(set(event), expected_keys)
        self.assertEqual(event["event"], "sdk_captcha_request_shape")
        self.assertEqual(event["role"], "update")
        self.assertEqual(event["request_kind"], "captcha-init")
        self.assertEqual(event["method"], method)
        self.assertEqual(event["body_format"], body_format)
        self.assertEqual(event["observation_state"], state)
        self.assertEqual(event["fields"], fields)
        self.assertEqual(event["unknown_field_count"], unknown_field_count)

    def test_header_rejection_reasons_are_fixed_and_never_include_values(self):
        ordinary = ("Host", "127.0.0.1:18431")
        cases = [
            (
                "cookie",
                _request("GET /synthetic HTTP/1.1", [ordinary, ("Cookie", HEADER_SENTINEL)]),
                "header-forbidden-cookie",
            ),
            (
                "authorization",
                _request("GET /synthetic HTTP/1.1", [ordinary, ("Authorization", HEADER_SENTINEL)]),
                "header-forbidden-authorization",
            ),
            (
                "proxy-authorization",
                _request("GET /synthetic HTTP/1.1", [ordinary, ("Proxy-Authorization", HEADER_SENTINEL)]),
                "header-forbidden-proxy-authorization",
            ),
            (
                "duplicate",
                _request(
                    "GET /synthetic HTTP/1.1",
                    [ordinary, ("X-Diagnostic", HEADER_SENTINEL), ("x-diagnostic", "second")],
                ),
                "header-duplicate",
            ),
            (
                "non-ascii",
                b"GET /synthetic HTTP/1.1\r\nHost: 127.0.0.1:18431\r\nX-Test: \xff\r\n\r\n",
                "header-syntax",
            ),
            (
                "control-character",
                b"GET /synthetic HTTP/1.1\r\nHost: 127.0.0.1:18431\r\nX-Test: value\x01\r\n\r\n",
                "header-syntax",
            ),
            (
                "nonzero-content-length",
                _request("GET /synthetic HTTP/1.1", [ordinary, ("Content-Length", "1")]),
                "header-content-length",
            ),
            (
                "transfer-encoding",
                _request("GET /synthetic HTTP/1.1", [ordinary, ("Transfer-Encoding", "chunked")]),
                "header-forbidden-transfer-encoding",
            ),
            (
                "framing",
                b"GET /synthetic HTTP/1.1\r\nHost: 127.0.0.1:18431\r\n",
                "header-framing",
            ),
        ]
        for name, raw, expected_reason in cases:
            with self.subTest(case=name):
                with self.assertRaises(base_probe._RequestRejected) as caught:
                    base_probe._header_parts(raw)
                self.assertEqual(caught.exception.reason, expected_reason)
                self.assertIn(caught.exception.reason, base_probe.REJECTION_REASONS)
                rendered = f"{caught.exception!r} {caught.exception}"
                self.assertNotIn(HEADER_SENTINEL, rendered)
                self.assertNotIn(QUERY_SENTINEL, rendered)

        forced = base_probe._RequestRejected(reason=HEADER_SENTINEL)
        self.assertEqual(forced.reason, "request-shape")
        self.assertNotIn(HEADER_SENTINEL, repr(forced))

    def test_tls_parser_reason_codes_cover_host_line_target_method_route_and_query(self):
        valid_query = (
            "platformType=pc&appId=bd2fc85f8ecd35fd13deec46560bb36a&channelId=9&"
            "timestamp=1760000000123&nonce=SyntheticNonce987&signature=0123456789abcdef0123456789abcdef"
        )
        valid_target = f"{probe.UPDATE_PATH}?{valid_query}"
        cases = [
            (
                "host",
                _request(f"GET {valid_target} HTTP/1.1", [("Host", "synthetic.invalid")]),
                "tls-host",
                400,
                "version",
            ),
            (
                "request-line",
                _request(f"GET {valid_target} HTTP/1.0", [("Host", probe.OPEN_HOST)]),
                "tls-request-line",
                400,
                "version",
            ),
            (
                "fragment",
                _request(f"GET {valid_target}#synthetic-fragment HTTP/1.1", [("Host", probe.OPEN_HOST)]),
                "tls-fragment",
                400,
                "version",
            ),
            (
                "target-encoding",
                _request(f"GET {valid_target}&x=%G0 HTTP/1.1", [("Host", probe.OPEN_HOST)]),
                "tls-target-encoding",
                400,
                "version",
            ),
            (
                "absolute-target",
                _request(
                    f"GET https://{probe.OPEN_HOST}{valid_target} HTTP/1.1",
                    [("Host", probe.OPEN_HOST)],
                ),
                "tls-absolute-target",
                400,
                "other",
            ),
            (
                "method",
                _request(f"POST {valid_target} HTTP/1.1", [("Host", probe.OPEN_HOST)]),
                "tls-method",
                404,
                "version",
            ),
            (
                "route",
                _request("GET /synthetic/unknown HTTP/1.1", [("Host", probe.OPEN_HOST)]),
                "tls-route",
                404,
                "other",
            ),
            (
                "captcha-init-classification",
                _request(
                    "GET /sdk-api/pass/captcha/init?secret=" + QUERY_SENTINEL + " HTTP/1.1",
                    [("Host", probe.OPEN_HOST)],
                ),
                "tls-route",
                404,
                "captcha-init",
            ),
            (
                "query",
                _request(f"GET {probe.UPDATE_PATH} HTTP/1.1", [("Host", probe.OPEN_HOST)]),
                "tls-query",
                400,
                "version",
            ),
        ]
        for name, raw, expected_reason, expected_status, expected_kind in cases:
            with self.subTest(case=name):
                with self.assertRaises(base_probe._RequestRejected) as caught:
                    probe._parse_tls_header(raw, "update")
                self.assertEqual(caught.exception.reason, expected_reason)
                self.assertEqual(caught.exception.status, expected_status)
                self.assertIn(caught.exception.reason, base_probe.REJECTION_REASONS)
                self.assertEqual(probe._sdk_request_kind(raw), expected_kind)

    def test_observed_sdk_paths_have_fixed_private_safe_classifications(self):
        cases = (
            ("/sdk-api/pass/game/notice/getCurrent", "sdk-notice"),
            ("/mix-sdk-api/pass/game/notice/getCurrent", "mix-notice"),
            ("/mix-sdk-api/pass/game/channelext/getAgeTip", "age-tip"),
            ("/sdk-api/pass/gamecfg/getInfo", "game-config"),
            ("/mix-sdk-api/pass/game/activate/log/add", "activation-log"),
            ("/mix-sdk-api/pass/game/client/log/add", "client-log"),
            ("/mix-sdk-api/auth/game/data/upload", "game-data-upload"),
        )
        for path, expected_kind in cases:
            with self.subTest(path=path):
                raw = _request(
                    f"GET {path}?secret={QUERY_SENTINEL} HTTP/1.1",
                    [("Host", probe.OPEN_HOST)],
                )
                self.assertEqual(probe._sdk_request_kind(raw), expected_kind)
        self.assertEqual(
            probe._sdk_request_kind(
                f"GET /sdk-api/pass/game/unknown?secret={QUERY_SENTINEL} HTTP/1.1\r\n".encode("ascii")
            ),
            "other",
        )
        self.assertEqual(probe._sdk_request_kind(b"GET /sdk-api/pass/gamecfg/getInfo\r\n"), "other")
        self.assertEqual(probe._sdk_request_kind(b"malformed request"), "other")
        self.assertEqual(probe._sdk_request_kind(None), "unavailable")

    async def test_active_tls_rejection_events_only_expose_fixed_kind_and_reason(self):
        port = _reserve_loopback_port()
        certificate_der = ssl.PEM_cert_to_DER_cert(self.certificate_pem.decode("ascii"))
        context = _context(
            port,
            artifacts_updates={
                "base_tls_certificate_pem": self.certificate_pem,
                "base_tls_private_key_pem": self.private_key_pem,
                "open_tls_certificate_pem": self.certificate_pem,
                "open_tls_private_key_pem": self.private_key_pem,
            },
            config_updates={
                "base_certificate_der_sha256": hashlib.sha256(certificate_der).hexdigest(),
                "open_certificate_der_sha256": hashlib.sha256(certificate_der).hexdigest(),
            },
        )
        context["manifest"]["cwd"] = str(self.fixture_dir.resolve())
        artifacts = dict(context["artifacts"])
        for role, raw in artifacts.items():
            context["manifest"]["artifacts"][role]["sha256"] = hashlib.sha256(raw).hexdigest()
        prepared = probe.prepare(context)
        valid_query = (
            "platformType=pc&appId=bd2fc85f8ecd35fd13deec46560bb36a&channelId=9&"
            "timestamp=1760000000123&nonce=SyntheticNonce987&signature=0123456789abcdef0123456789abcdef"
        )
        malformed_query = valid_query.replace(
            "0123456789abcdef0123456789abcdef", QUERY_SENTINEL
        )
        login_cases = (
            ("/sdk-api/pass/user/login", "account-login"),
            ("/sdk-api/pass/user/loginByToken", "token-login"),
            ("/mix-sdk-api/pass/user/login", "mix-login"),
        )
        observed_get_cases = (
            ("/sdk-api/pass/game/notice/getCurrent", "sdk-notice"),
            ("/mix-sdk-api/pass/game/notice/getCurrent", "mix-notice"),
            ("/mix-sdk-api/pass/game/channelext/getAgeTip", "age-tip"),
            ("/sdk-api/pass/gamecfg/getInfo", "game-config"),
            ("/mix-sdk-api/pass/game/activate/log/add", "activation-log"),
            ("/mix-sdk-api/pass/game/client/log/add", "client-log"),
            ("/mix-sdk-api/auth/game/data/upload", "game-data-upload"),
        )

        async with _RunningProbe(context, prepared) as running:
            valid_response = await _tls_exchange(
                port,
                _request(
                    f"GET {probe.UPDATE_PATH}?{valid_query} HTTP/1.1",
                    [("Host", probe.OPEN_HOST)],
                ),
                server_name=probe.OPEN_HOST,
            )
            self.assertIn(b"HTTP/1.1 200 OK\r\n", valid_response)
            self.assertEqual(valid_response.split(b"\r\n\r\n", 1)[1], context["artifacts"]["sdk_update_response"])
            self.assertEqual((await running.next_event("update_response_sent"))["role"], "update")

            rejected_query = await _tls_exchange(
                port,
                _request(
                    f"GET {probe.UPDATE_PATH}?{malformed_query} HTTP/1.1",
                    [("Host", probe.OPEN_HOST)],
                ),
                server_name=probe.OPEN_HOST,
            )
            self.assertEqual(rejected_query, probe.REFUSAL_RESPONSE)
            query_event = await running.next_event("request_rejected")
            self._assert_safe_tls_rejection(query_event, "tls-query", "version")

            rejected_header = await _tls_exchange(
                port,
                _request(
                    f"GET {probe.UPDATE_PATH}?{valid_query} HTTP/1.1",
                    [("Host", probe.OPEN_HOST), ("Authorization", HEADER_SENTINEL)],
                ),
                server_name=probe.OPEN_HOST,
            )
            self.assertEqual(rejected_header, probe.REFUSAL_RESPONSE)
            header_event = await running.next_event("request_rejected")
            self._assert_safe_tls_rejection(
                header_event, "header-forbidden-authorization", "version"
            )

            for path, request_kind in login_cases:
                with self.subTest(login_path=path):
                    rejected_login = await _tls_exchange(
                        port,
                        _request(
                            f"POST {path} HTTP/1.1",
                            [
                                ("Host", probe.OPEN_HOST),
                                ("Content-Type", "application/json"),
                                ("Content-Length", str(len(LOGIN_BODY))),
                            ],
                            LOGIN_BODY,
                        ),
                        server_name=probe.OPEN_HOST,
                    )
                    self.assertEqual(rejected_login, probe.REFUSAL_RESPONSE)
                    login_event = await running.next_event("request_rejected")
                    self._assert_safe_tls_rejection(
                        login_event, "header-content-length", request_kind
                    )

            for path, request_kind in observed_get_cases:
                with self.subTest(observed_get_path=path):
                    rejected_get = await _tls_exchange(
                        port,
                        _request(
                            f"GET {path}?secret={QUERY_SENTINEL} HTTP/1.1",
                            [
                                ("Host", probe.OPEN_HOST),
                                ("Content-Type", "application/octet-stream"),
                                ("Content-Length", "1"),
                            ],
                            b"x",
                        ),
                        server_name=probe.OPEN_HOST,
                    )
                    self.assertEqual(rejected_get, probe.REFUSAL_RESPONSE)
                    observed_event = await running.next_event("request_rejected")
                    self._assert_safe_tls_rejection(
                        observed_event, "header-content-length", request_kind
                    )

            output = running.output.getvalue()
            self.assertNotIn(HEADER_SENTINEL, output)
            self.assertNotIn(QUERY_SENTINEL, output)
            self.assertNotIn(valid_query, output)
            for value in (
                b"LOGIN_USERNAME_SENTINEL_1427",
                b"LOGIN_PASSWORD_SENTINEL_6381",
                b"LOGIN_AUTHORIZATION_SENTINEL_9504",
            ):
                self.assertNotIn(value.decode("ascii"), output)

    async def test_captcha_init_json_and_form_shapes_expose_only_fixed_metadata(self):
        port = _reserve_loopback_port()
        context, prepared = self._synthetic_tls_context(port)
        json_body = json.dumps(
            {
                "appId": "JSON_APPID_VALUE_SENTINEL_1001",
                "channelId": 9,
                "timestamp": 1760000000123,
                "nonce": "JSON_NONCE_VALUE_SENTINEL_1002",
                "signature": "JSON_SIGNATURE_VALUE_SENTINEL_1003",
                "platformType": True,
                "providerType": None,
                "businessType": 1.5,
                "type": {"secret": "JSON_NESTED_VALUE_SENTINEL_1004"},
                "gameId": ["JSON_ARRAY_VALUE_SENTINEL_1005"],
                "version": "JSON_VERSION_VALUE_SENTINEL_1006",
                "sdkVersion": False,
                "regionNo": None,
                "data": {"password": "JSON_PASSWORD_VALUE_SENTINEL_1007"},
                "params": ["JSON_PARAMS_VALUE_SENTINEL_1008"],
                "UNKNOWN_FIELD_NAME_SENTINEL_1009": "UNKNOWN_FIELD_VALUE_SENTINEL_1010",
            },
            separators=(",", ":"),
        ).encode("utf-8")
        form_body = (
            b"appId=FORM_APPID_VALUE_SENTINEL_1011&"
            b"nonce=FORM_NONCE_VALUE_SENTINEL_1012&"
            b"FORM_PASSWORD_FIELDNAME_SENTINEL_1013=FORM_PASSWORD_VALUE_SENTINEL_1014&"
            b"FORM_UNKNOWN_FIELDNAME_SENTINEL_1015=FORM_UNKNOWN_VALUE_SENTINEL_1016&"
            b"type=FORM_TYPE_VALUE_SENTINEL_1017"
        )

        async with _RunningProbe(context, prepared) as running:
            json_response = await _tls_exchange(
                port,
                _request(
                    f"POST {probe._CAPTCHA_INIT_PATH.decode('ascii')}?token={CAPTCHA_QUERY_SENTINEL} HTTP/1.1",
                    [
                        ("Host", probe.OPEN_HOST),
                        ("Content-Type", "application/json; charset=utf-8"),
                        ("Content-Length", str(len(json_body))),
                    ],
                    json_body,
                ),
                server_name=probe.OPEN_HOST,
            )
            self.assertEqual(json_response, probe.REFUSAL_RESPONSE)
            json_shape = await running.next_event("sdk_captcha_request_shape")
            expected_json_fields = [
                {"name": "appId", "value_type": "string"},
                {"name": "channelId", "value_type": "integer"},
                {"name": "timestamp", "value_type": "integer"},
                {"name": "nonce", "value_type": "string"},
                {"name": "signature", "value_type": "string"},
                {"name": "platformType", "value_type": "boolean"},
                {"name": "providerType", "value_type": "null"},
                {"name": "businessType", "value_type": "number"},
                {"name": "type", "value_type": "object"},
                {"name": "gameId", "value_type": "array"},
                {"name": "version", "value_type": "string"},
                {"name": "sdkVersion", "value_type": "boolean"},
                {"name": "regionNo", "value_type": "null"},
                {"name": "data", "value_type": "object"},
                {"name": "params", "value_type": "array"},
            ]
            self._assert_captcha_shape(
                json_shape,
                method="POST",
                body_format="json",
                state="parsed",
                fields=expected_json_fields,
                unknown_field_count=1,
                body_bytes=len(json_body),
            )
            json_rejection = await running.next_event("request_rejected")
            self._assert_safe_tls_rejection(json_rejection, "header-content-length", "captcha-init")

            form_response = await _tls_exchange(
                port,
                _request(
                    f"GET {probe._CAPTCHA_INIT_PATH.decode('ascii')}?token={CAPTCHA_QUERY_SENTINEL} HTTP/1.1",
                    [
                        ("Host", probe.OPEN_AUTHORITY),
                        ("Content-Type", "application/x-www-form-urlencoded"),
                        ("Content-Length", str(len(form_body))),
                    ],
                    form_body,
                ),
                server_name=probe.OPEN_HOST,
            )
            self.assertEqual(form_response, probe.REFUSAL_RESPONSE)
            form_shape = await running.next_event("sdk_captcha_request_shape")
            self._assert_captcha_shape(
                form_shape,
                method="GET",
                body_format="form",
                state="parsed",
                fields=[
                    {"name": "appId", "value_type": "string"},
                    {"name": "nonce", "value_type": "string"},
                    {"name": "type", "value_type": "string"},
                ],
                unknown_field_count=2,
                body_bytes=len(form_body),
            )
            form_rejection = await running.next_event("request_rejected")
            self._assert_safe_tls_rejection(form_rejection, "header-content-length", "captcha-init")

            output = running.output.getvalue()
            for sentinel in (
                CAPTCHA_QUERY_SENTINEL,
                "JSON_APPID_VALUE_SENTINEL_1001",
                "JSON_NONCE_VALUE_SENTINEL_1002",
                "JSON_SIGNATURE_VALUE_SENTINEL_1003",
                "JSON_NESTED_VALUE_SENTINEL_1004",
                "JSON_ARRAY_VALUE_SENTINEL_1005",
                "JSON_VERSION_VALUE_SENTINEL_1006",
                "JSON_PASSWORD_VALUE_SENTINEL_1007",
                "JSON_PARAMS_VALUE_SENTINEL_1008",
                "UNKNOWN_FIELD_NAME_SENTINEL_1009",
                "UNKNOWN_FIELD_VALUE_SENTINEL_1010",
                "FORM_APPID_VALUE_SENTINEL_1011",
                "FORM_NONCE_VALUE_SENTINEL_1012",
                "FORM_PASSWORD_FIELDNAME_SENTINEL_1013",
                "FORM_PASSWORD_VALUE_SENTINEL_1014",
                "FORM_UNKNOWN_FIELDNAME_SENTINEL_1015",
                "FORM_UNKNOWN_VALUE_SENTINEL_1016",
                "FORM_TYPE_VALUE_SENTINEL_1017",
            ):
                self.assertNotIn(sentinel, output)

    async def test_captcha_init_invalid_oversized_unsupported_and_timeout_states(self):
        port = _reserve_loopback_port()
        context, prepared = self._synthetic_tls_context(port)
        malformed_cases = (
            (
                "duplicate-json-key",
                "application/json",
                b'{"nonce":"JSON_DUPLICATE_NONCE_SENTINEL_1021",'
                b'"nonce":"JSON_DUPLICATE_SECRET_SENTINEL_1022"}',
                "json",
            ),
            (
                "duplicate-form-key",
                "application/x-www-form-urlencoded",
                b"nonce=FORM_DUPLICATE_NONCE_SENTINEL_1023&"
                b"n%6fnce=FORM_DUPLICATE_SECRET_SENTINEL_1024",
                "form",
            ),
            (
                "too-many-form-pairs",
                "application/x-www-form-urlencoded",
                b"&".join(f"field{index}=VALUE_{index}".encode("ascii") for index in range(65)),
                "form",
            ),
            (
                "invalid-form-escape",
                "application/x-www-form-urlencoded",
                b"nonce=BAD%G0FORM_SENTINEL_1025",
                "form",
            ),
        )

        async with _RunningProbe(context, prepared) as running:
            for name, content_type, body, body_format in malformed_cases:
                with self.subTest(case=name):
                    response = await _tls_exchange(
                        port,
                        _request(
                            f"POST {probe._CAPTCHA_INIT_PATH.decode('ascii')} HTTP/1.1",
                            [
                                ("Host", probe.OPEN_HOST),
                                ("Content-Type", content_type),
                                ("Content-Length", str(len(body))),
                            ],
                            body,
                        ),
                        server_name=probe.OPEN_HOST,
                    )
                    self.assertEqual(response, probe.REFUSAL_RESPONSE)
                    shape = await running.next_event("sdk_captcha_request_shape")
                    self._assert_captcha_shape(
                        shape,
                        method="POST",
                        body_format=body_format,
                        state="invalid",
                        fields=[],
                        unknown_field_count=0,
                        body_bytes=len(body),
                    )
                    rejection = await running.next_event("request_rejected")
                    self._assert_safe_tls_rejection(
                        rejection, "header-content-length", "captcha-init"
                    )

            oversized_response = await _tls_exchange(
                port,
                _request(
                    f"POST {probe._CAPTCHA_INIT_PATH.decode('ascii')} HTTP/1.1",
                    [
                        ("Host", probe.OPEN_HOST),
                        ("Content-Type", "application/json"),
                        ("Content-Length", str(probe.MAX_CAPTCHA_BODY_BYTES + 1)),
                    ],
                ),
                server_name=probe.OPEN_HOST,
            )
            self.assertEqual(oversized_response, probe.REFUSAL_RESPONSE)
            oversized_shape = await running.next_event("sdk_captcha_request_shape")
            self._assert_captcha_shape(
                oversized_shape,
                method="POST",
                body_format="json",
                state="oversized",
                fields=[],
                unknown_field_count=0,
                body_bytes=None,
            )
            oversized_rejection = await running.next_event("request_rejected")
            self._assert_safe_tls_rejection(
                oversized_rejection, "header-content-length", "captcha-init"
            )

            unsupported_response = await _tls_exchange(
                port,
                _request(
                    f"POST {probe._CAPTCHA_INIT_PATH.decode('ascii')} HTTP/1.1",
                    [
                        ("Host", probe.OPEN_HOST),
                        ("Content-Type", "text/plain"),
                        ("Content-Length", "8"),
                    ],
                ),
                server_name=probe.OPEN_HOST,
            )
            self.assertEqual(unsupported_response, probe.REFUSAL_RESPONSE)
            unsupported_shape = await running.next_event("sdk_captcha_request_shape")
            self._assert_captcha_shape(
                unsupported_shape,
                method="POST",
                body_format="unsupported",
                state="unsupported",
                fields=[],
                unknown_field_count=0,
                body_bytes=8,
            )
            unsupported_rejection = await running.next_event("request_rejected")
            self._assert_safe_tls_rejection(
                unsupported_rejection, "header-content-length", "captcha-init"
            )

            with patch.object(probe, "REQUEST_TIMEOUT_SECONDS", 0.03):
                timeout_response = await _tls_exchange(
                    port,
                    _request(
                        f"POST {probe._CAPTCHA_INIT_PATH.decode('ascii')} HTTP/1.1",
                        [
                            ("Host", probe.OPEN_HOST),
                            ("Content-Type", "application/json"),
                            ("Content-Length", "4"),
                        ],
                    ),
                    server_name=probe.OPEN_HOST,
                )
            self.assertEqual(timeout_response, probe.REFUSAL_RESPONSE)
            timeout_shape = await running.next_event("sdk_captcha_request_shape")
            self._assert_captcha_shape(
                timeout_shape,
                method="POST",
                body_format="json",
                state="timeout",
                fields=[],
                unknown_field_count=0,
                body_bytes=4,
            )
            timeout_rejection = await running.next_event("request_rejected")
            self._assert_safe_tls_rejection(
                timeout_rejection, "header-content-length", "captcha-init"
            )

            no_shape_cases = (
                (
                    "wrong-host",
                    [
                        ("Content-Length", "1"),
                        ("Host", "wrong.invalid"),
                        ("Content-Type", "application/json"),
                    ],
                ),
                (
                    "forbidden-header-after-length",
                    [
                        ("Host", probe.OPEN_HOST),
                        ("Content-Type", "application/json"),
                        ("Content-Length", "1"),
                        ("Authorization", HEADER_SENTINEL),
                    ],
                ),
                (
                    "duplicate-header-after-length",
                    [
                        ("Host", probe.OPEN_HOST),
                        ("Content-Type", "application/json"),
                        ("Content-Length", "1"),
                        ("X-Diagnostic", HEADER_SENTINEL),
                        ("x-diagnostic", "second-value"),
                    ],
                ),
                (
                    "duplicate-content-length",
                    [
                        ("Host", probe.OPEN_HOST),
                        ("Content-Type", "application/json"),
                        ("Content-Length", "1"),
                        ("Content-Length", "2"),
                    ],
                ),
            )
            for name, headers in no_shape_cases:
                with self.subTest(no_shape_case=name):
                    shape_count_before = running.output.getvalue().count(
                        '"event":"sdk_captcha_request_shape"'
                    )
                    response = await _tls_exchange(
                        port,
                        _request(
                            f"POST {probe._CAPTCHA_INIT_PATH.decode('ascii')} HTTP/1.1",
                            headers,
                        ),
                        server_name=probe.OPEN_HOST,
                    )
                    self.assertEqual(response, probe.REFUSAL_RESPONSE)
                    rejection = await running.next_event("request_rejected")
                    self._assert_safe_tls_rejection(
                        rejection, "header-content-length", "captcha-init"
                    )
                    self.assertEqual(
                        running.output.getvalue().count('"event":"sdk_captcha_request_shape"'),
                        shape_count_before,
                    )

            output = running.output.getvalue()
            for sentinel in (
                HEADER_SENTINEL,
                CAPTCHA_QUERY_SENTINEL,
                "JSON_DUPLICATE_NONCE_SENTINEL_1021",
                "JSON_DUPLICATE_SECRET_SENTINEL_1022",
                "FORM_DUPLICATE_NONCE_SENTINEL_1023",
                "FORM_DUPLICATE_SECRET_SENTINEL_1024",
                "BAD%G0FORM_SENTINEL_1025",
            ):
                self.assertNotIn(sentinel, output)

    async def test_captcha_init_eof_and_cancellation_are_bounded_and_cleaned_up(self):
        port = _reserve_loopback_port()
        context, prepared = self._synthetic_tls_context(port)
        async with _RunningProbe(context, prepared) as running:
            _reader, writer = await _tls_open_request(
                port,
                _request(
                    f"POST {probe._CAPTCHA_INIT_PATH.decode('ascii')} HTTP/1.1",
                    [
                        ("Host", probe.OPEN_HOST),
                        ("Content-Type", "application/json"),
                        ("Content-Length", "4"),
                    ],
                ),
                server_name=probe.OPEN_HOST,
            )
            await running.next_event("tls_established")
            await asyncio.sleep(0.05)
            writer.transport.abort()
            eof_shape = await running.next_event("sdk_captcha_request_shape")
            self._assert_captcha_shape(
                eof_shape,
                method="POST",
                body_format="json",
                state="eof",
                fields=[],
                unknown_field_count=0,
                body_bytes=4,
            )
            await running.next_event("request_rejected")

            shape_count_before_cancel = running.output.getvalue().count(
                '"event":"sdk_captcha_request_shape"'
            )
            with patch.object(probe, "REQUEST_TIMEOUT_SECONDS", 30.0):
                reader, writer = await _tls_open_request(
                    port,
                    _request(
                        f"POST {probe._CAPTCHA_INIT_PATH.decode('ascii')} HTTP/1.1",
                        [
                            ("Host", probe.OPEN_HOST),
                            ("Content-Type", "application/json"),
                            ("Content-Length", "4"),
                        ],
                    ),
                    server_name=probe.OPEN_HOST,
                )
                await running.next_event("tls_established")
                await asyncio.sleep(0.05)
                running.send_shutdown()
                self.assertEqual(await asyncio.wait_for(running.task, timeout=2.0), 0)
            writer.close()
            try:
                await asyncio.wait_for(writer.wait_closed(), timeout=1.0)
            except (asyncio.TimeoutError, OSError, ConnectionError, ssl.SSLError):
                pass
            self.assertEqual(await asyncio.wait_for(reader.read(), timeout=1.0), b"")
            self.assertEqual(
                running.output.getvalue().count('"event":"sdk_captcha_request_shape"'),
                shape_count_before_cancel,
            )

    def _assert_safe_tls_rejection(self, event: dict, reason: str, request_kind: str) -> None:
        self.assertEqual(
            set(event),
            {"event", "instance", "connection", "role", "status", "reason", "request_kind"},
        )
        self.assertEqual(event["event"], "request_rejected")
        self.assertEqual(event["role"], "update")
        self.assertEqual(event["status"], 400)
        self.assertEqual(event["reason"], reason)
        self.assertIn(event["reason"], base_probe.REJECTION_REASONS)
        self.assertEqual(event["request_kind"], request_kind)
        self.assertIn(
            event["request_kind"],
            {
                "base",
                "version",
                "other",
                "unavailable",
                "account-login",
                "token-login",
                "mix-login",
                "captcha-init",
                "sdk-notice",
                "mix-notice",
                "age-tip",
                "game-config",
                "activation-log",
                "client-log",
                "game-data-upload",
            },
        )


async def _tls_exchange(port: int, raw_request: bytes, *, server_name: str) -> bytes:
    reader, writer = await _tls_open_request(port, raw_request, server_name=server_name)
    try:
        return await asyncio.wait_for(reader.read(), timeout=3.0)
    finally:
        writer.close()
        try:
            await asyncio.wait_for(writer.wait_closed(), timeout=1.0)
        except (asyncio.TimeoutError, OSError, ConnectionError, ssl.SSLError):
            pass


async def _tls_open_request(port: int, raw_request: bytes, *, server_name: str):
    reader, writer = await asyncio.wait_for(
        asyncio.open_connection("127.0.0.1", port), timeout=2.0
    )
    client_context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    client_context.check_hostname = False
    client_context.verify_mode = ssl.CERT_NONE
    client_context.set_alpn_protocols(["http/1.1"])
    try:
        writer.write(
            _request(
                f"CONNECT {probe.OPEN_AUTHORITY} HTTP/1.1",
                [("Host", probe.OPEN_AUTHORITY)],
            )
        )
        await asyncio.wait_for(writer.drain(), timeout=2.0)
        connect_response = await asyncio.wait_for(
            reader.readuntil(b"\r\n\r\n"), timeout=2.0
        )
        if connect_response != probe.CONNECT_RESPONSE:
            raise AssertionError(f"unexpected synthetic CONNECT response: {connect_response!r}")
        await asyncio.wait_for(
            writer.start_tls(client_context, server_hostname=server_name), timeout=3.0
        )
        writer.write(raw_request)
        await asyncio.wait_for(writer.drain(), timeout=2.0)
        return reader, writer
    except BaseException:
        writer.close()
        try:
            await asyncio.wait_for(writer.wait_closed(), timeout=1.0)
        except (asyncio.TimeoutError, OSError, ConnectionError, ssl.SSLError):
            pass
        raise


if __name__ == "__main__":
    unittest.main()
