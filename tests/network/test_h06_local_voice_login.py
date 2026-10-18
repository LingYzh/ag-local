from __future__ import annotations

from contextlib import ExitStack
import copy
import hashlib
import json
from pathlib import Path
import sys
from types import MappingProxyType
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = Path(__file__).resolve().parent
for path in (str(ROOT), str(NETWORK_TESTS)):
    if path not in sys.path:
        sys.path.insert(0, path)

import test_h06_local_login as h06_test_support
import test_h05_tls_resources_probe as resource_test_support
from v5_server.business import h05_tls_resources_probe as resources
from v5_server.business import h06_local_login as login
from v5_server.business import h06_local_voice_login as voice


def _synthetic_package() -> bytes:
    return json.dumps(
        {
            "infos": [
                {
                    "name": "ja",
                    "version": voice.VOICE_VERSION,
                    "size": voice.VOICE_PACKAGE_SIZES["ja"],
                },
                {
                    "name": "zh",
                    "version": voice.VOICE_VERSION,
                    "size": voice.VOICE_PACKAGE_SIZES["zh"],
                },
            ]
        },
        separators=(",", ":"),
        allow_nan=False,
    ).encode("ascii")


def _synthetic_entries(language: str, count: int = 3) -> list[str]:
    return [
        f"voice_{language}_{index:03d}.acb|{index:032x}|{index + 1}"
        for index in range(count)
    ]


def _synthetic_index(language: str, entries=None, **updates) -> bytes:
    value = {
        "versionName": language,
        "version": voice.VOICE_VERSION,
        "size": voice.VOICE_PACKAGE_SIZES[language],
        "assetHashList": _synthetic_entries(language) if entries is None else entries,
    }
    value.update(updates)
    return json.dumps(value, separators=(",", ":"), allow_nan=False).encode("ascii")


def _voice_context(package: bytes, indexes: dict[str, bytes]):
    context, identity = h06_test_support._context()
    context = copy.deepcopy(context)
    artifacts = dict(context["artifacts"])
    artifacts.update(
        {
            "voice_package_list": package,
            "voice_hash_ja": indexes["ja"],
            "voice_hash_zh": indexes["zh"],
        }
    )
    context["artifacts"] = artifacts

    manifest = copy.deepcopy(context["manifest"])
    manifest["entry"] = voice.ENTRY
    manifest["required_roles"] = list(voice.ARTIFACT_ROLES)
    manifest["handlers"] = dict(manifest["handlers"])
    manifest["handlers"]["sdk"] = list(voice.HANDLERS)
    declared = dict(manifest["artifacts"])
    for role in ("voice_package_list", "voice_hash_ja", "voice_hash_zh"):
        raw = artifacts[role]
        declared[role] = {
            "path": f"synthetic-{role}.bytes",
            "sha256": hashlib.sha256(raw).hexdigest(),
        }
    manifest["artifacts"] = declared
    context["manifest"] = manifest
    return context, identity


def _synthetic_pins(package: bytes, indexes: dict[str, bytes]):
    stack = ExitStack()
    stack.enter_context(patch.object(voice, "VOICE_PACKAGE_BYTES", len(package)))
    stack.enter_context(
        patch.object(voice, "VOICE_PACKAGE_SHA256", hashlib.sha256(package).hexdigest())
    )
    counts = {language: len(json.loads(raw)["assetHashList"]) for language, raw in indexes.items()}
    stack.enter_context(patch.object(voice, "VOICE_ENTRY_COUNTS", MappingProxyType(counts)))
    index_contracts = {
        language: (
            f"voice_hash_{language}",
            voice.VOICE_HASH_JA_PATH if language == "ja" else voice.VOICE_HASH_ZH_PATH,
            len(raw),
            hashlib.sha256(raw).hexdigest(),
        )
        for language, raw in indexes.items()
    }
    stack.enter_context(
        patch.object(voice, "_VOICE_INDEXES", MappingProxyType(index_contracts))
    )
    return stack


def _parser_pins(language: str, raw: bytes, count: int):
    path = voice.VOICE_HASH_JA_PATH if language == "ja" else voice.VOICE_HASH_ZH_PATH
    role = f"voice_hash_{language}"
    return (
        patch.object(
            voice,
            "_VOICE_INDEXES",
            MappingProxyType({language: (role, path, len(raw), hashlib.sha256(raw).hexdigest())}),
        ),
        patch.object(voice, "VOICE_ENTRY_COUNTS", MappingProxyType({language: count})),
    )


def _http_request(target: str, port: int, *, extra=(), host: str | None = None) -> bytes:
    authority = host or f"127.0.0.1:{port}"
    lines = [f"GET {target} HTTP/1.1", f"Host: {authority}"]
    lines.extend(f"{name}: {value}" for name, value in extra)
    return ("\r\n".join(lines) + "\r\n\r\n").encode("ascii")


class H06LocalVoiceValidationTests(unittest.TestCase):
    def test_synthetic_voice_metadata_has_strict_package_and_index_contracts(self):
        package = _synthetic_package()
        indexes = {language: _synthetic_index(language) for language in ("ja", "zh")}
        context, _identity = _voice_context(package, indexes)

        self.assertEqual(len(login.ARTIFACT_ROLES), 13)
        self.assertEqual(len(voice.ARTIFACT_ROLES), 16)
        self.assertEqual(len(login.HANDLERS), 11)
        self.assertEqual(len(voice.HANDLERS), 14)
        self.assertEqual(voice.STAGE_CONTRACT.session_mode, login.MODE)
        self.assertEqual(
            voice.DISABLED_PHASES,
            ["initialization", "hall"],
        )
        with _synthetic_pins(package, indexes):
            fixed, health = voice._stage_resources(context, context["artifacts"])

        self.assertEqual(
            set(fixed),
            {
                resources.RESOURCE_PATH,
                voice.VOICE_PACKAGE_PATH,
                voice.VOICE_HASH_JA_PATH,
                voice.VOICE_HASH_ZH_PATH,
            },
        )
        self.assertEqual(fixed[resources.RESOURCE_PATH], context["artifacts"]["sdk_resource_index"])
        self.assertEqual(health["voice_package_list_sha256"], hashlib.sha256(package).hexdigest())
        self.assertEqual(health["voice_hash_ja_sha256"], hashlib.sha256(indexes["ja"]).hexdigest())
        self.assertEqual(health["voice_hash_zh_sha256"], hashlib.sha256(indexes["zh"]).hexdigest())

    def test_duplicate_keys_nonfinite_values_bad_entries_and_duplicate_names_reject(self):
        valid = _synthetic_index("ja")
        valid_value = json.loads(valid)
        cases = [
            (
                b'{"versionName":"ja","versionName":"ja","version":30700321,"size":1397423,"assetHashList":[]}',
                0,
                "h06-voice-index-ja-duplicate-key",
            ),
            (
                valid.replace(b'"version":30700321', b'"version":NaN'),
                3,
                "h06-voice-index-ja-invalid",
            ),
            (
                _synthetic_index("ja", _synthetic_entries("ja"), futureField=1),
                3,
                "h06-voice-index-fields",
            ),
            (
                _synthetic_index("ja", _synthetic_entries("ja"), version=True),
                3,
                "h06-voice-index-version",
            ),
            (
                _synthetic_index("ja", ["voice_ja.acb|abc|0", *valid_value["assetHashList"][1:]]),
                3,
                "h06-voice-index-entry",
            ),
            (
                _synthetic_index("ja", [valid_value["assetHashList"][0]] * 3),
                3,
                "h06-voice-index-duplicate-name",
            ),
            (
                _synthetic_index(
                    "ja",
                    ["voice_ja_big.awb|" + "a" * 32 + "|2147483648", *valid_value["assetHashList"][1:]],
                ),
                3,
                "h06-voice-index-entry",
            ),
        ]
        for raw, count, expected in cases:
            with self.subTest(expected=expected), ExitStack() as stack:
                for item in _parser_pins("ja", raw, count):
                    stack.enter_context(item)
                with self.assertRaises(resources.ProbeError) as caught:
                    voice._parse_voice_hash_index(
                        raw, language="ja", package_size=voice.VOICE_PACKAGE_SIZES["ja"]
                    )
                self.assertEqual(caught.exception.code, expected)

        duplicate_package = b'{"infos":[],"infos":[]}'
        with patch.object(voice, "VOICE_PACKAGE_BYTES", len(duplicate_package)):
            with self.assertRaises(resources.ProbeError) as caught:
                voice._parse_voice_package_list(duplicate_package)
        self.assertEqual(caught.exception.code, "h06-voice-package-duplicate-key")

        nonfinite_package = (
            b'{"infos":[{"name":"ja","version":NaN,"size":1397423},'
            b'{"name":"zh","version":30700321,"size":6601309}]}'
        )
        with patch.object(voice, "VOICE_PACKAGE_BYTES", len(nonfinite_package)):
            with self.assertRaises(resources.ProbeError) as caught:
                voice._parse_voice_package_list(nonfinite_package)
        self.assertEqual(caught.exception.code, "h06-voice-package-invalid")

    def test_prepare_binds_voice_entry_resources_mode_and_health_without_changing_session_config(self):
        package = _synthetic_package()
        indexes = {language: _synthetic_index(language) for language in ("ja", "zh")}
        context, identity = _voice_context(package, indexes)
        mix_digest = hashlib.sha256(context["artifacts"]["local_mix_identity"]).hexdigest()
        with (
            _synthetic_pins(package, indexes),
            patch.object(
                login._mix_login,
                "_startup_config",
                return_value={"mode": login._mix_login.MODE, "local_mix_identity_sha256": mix_digest},
            ),
            patch.object(
                login._mix_login,
                "prepare_from_binding",
                side_effect=lambda actual, _binding: h06_test_support._fake_prepared(
                    actual, identity, mix_digest
                ),
            ) as prepare_mix,
        ):
            broker, local, prepared, rows = voice.prepare(context)

        self.assertIsNotNone(broker)
        self.assertEqual(set(rows), {"sdk", "gateway", "authentication"})
        self.assertEqual(rows["gateway"]["port"], 18184)
        self.assertEqual(rows["authentication"]["port"], 18185)
        self.assertEqual(prepared.extension.MODE, voice.MODE)
        with self.assertRaises(TypeError):
            prepared.fixed_resources[voice.VOICE_HASH_JA_PATH] = b"mutable"
        self.assertEqual(
            set(prepared.fixed_resources),
            {
                resources.RESOURCE_PATH,
                voice.VOICE_PACKAGE_PATH,
                voice.VOICE_HASH_JA_PATH,
                voice.VOICE_HASH_ZH_PATH,
            },
        )
        self.assertEqual(prepared.fixed_resources[voice.VOICE_HASH_JA_PATH], indexes["ja"])
        self.assertIs(prepare_mix.call_args.args[0], context)
        self.assertEqual(local.account, str(identity.mix_user_id))

        health = json.loads(
            prepared.extension.health_response(
                context["instance_id"], context["manifest_sha256"]
            ).split(b"\r\n\r\n", 1)[1]
        )
        self.assertEqual(len(health), 16)
        self.assertEqual(health["mode"], voice.MODE)
        self.assertEqual(health["voice_package_list_sha256"], hashlib.sha256(package).hexdigest())
        self.assertEqual(health["voice_hash_ja_sha256"], hashlib.sha256(indexes["ja"]).hexdigest())
        self.assertEqual(health["voice_hash_zh_sha256"], hashlib.sha256(indexes["zh"]).hexdigest())
        session_config = json.loads(context["artifacts"]["local_session_config"])
        self.assertEqual(session_config["mode"], login.MODE)
        self.assertEqual(set(session_config["identity"]), set(login.LOCAL_IDENTITY_FIELDS))

    def test_old_h06_default_contract_cannot_admit_voice_roles(self):
        package = _synthetic_package()
        indexes = {language: _synthetic_index(language) for language in ("ja", "zh")}
        context, _identity = _voice_context(package, indexes)
        self.assertEqual(login.DEFAULT_CONTRACT.mode, login.MODE)
        self.assertEqual(login.DEFAULT_CONTRACT.artifact_roles, login.ARTIFACT_ROLES)
        self.assertEqual(login.DEFAULT_CONTRACT.sdk_handlers, login.HANDLERS)
        with patch.object(
            login._mix_login,
            "prepare_from_binding",
            side_effect=AssertionError("voice stage reached Mix preparation through old entry"),
        ):
            with self.assertRaises(resources.ProbeError) as caught:
                login.prepare(context)
        self.assertEqual(caught.exception.code, "h06-entry-binding")

    def test_voice_hash_and_handler_binding_reject_before_mix_or_listener_setup(self):
        package = _synthetic_package()
        indexes = {language: _synthetic_index(language) for language in ("ja", "zh")}
        context, _identity = _voice_context(package, indexes)
        bad = copy.deepcopy(context)
        bad["manifest"]["handlers"]["sdk"][-1] = "GET /pc/resources/voice_hash_ja_30700320.bytes"
        with (
            _synthetic_pins(package, indexes),
            patch.object(login._mix_login, "prepare_from_binding", side_effect=AssertionError("Mix reached")) as mix,
            patch.object(resources, "_load_host_tls_context", side_effect=AssertionError("TLS reached")) as tls,
        ):
            with self.assertRaises(resources.ProbeError) as caught:
                voice.prepare(bad)
        self.assertEqual(caught.exception.code, "h06-handler-binding")
        mix.assert_not_called()
        tls.assert_not_called()

        bad_game_handler = copy.deepcopy(context)
        bad_game_handler["manifest"]["handlers"]["authentication"] = [10042, 10043]
        with (
            _synthetic_pins(package, indexes),
            patch.object(login._mix_login, "prepare_from_binding", side_effect=AssertionError("Mix reached")) as mix,
            patch.object(resources, "_load_host_tls_context", side_effect=AssertionError("TLS reached")) as tls,
        ):
            with self.assertRaises(resources.ProbeError) as caught:
                voice.prepare(bad_game_handler)
        self.assertEqual(caught.exception.code, "h06-handler-binding")
        mix.assert_not_called()
        tls.assert_not_called()

        tampered = copy.deepcopy(context)
        tampered_bytes = tampered["artifacts"]["voice_hash_ja"] + b" "
        tampered["artifacts"]["voice_hash_ja"] = tampered_bytes
        tampered["manifest"]["artifacts"]["voice_hash_ja"]["sha256"] = hashlib.sha256(
            tampered_bytes
        ).hexdigest()
        with (
            _synthetic_pins(package, indexes),
            patch.object(login._mix_login, "prepare_from_binding", side_effect=AssertionError("Mix reached")) as mix,
            patch.object(resources, "_load_host_tls_context", side_effect=AssertionError("TLS reached")) as tls,
        ):
            with self.assertRaises(resources.ProbeError) as caught:
                voice.prepare(tampered)
        self.assertEqual(caught.exception.code, "h06-voice-index-integrity")
        mix.assert_not_called()
        tls.assert_not_called()


class H06LocalVoiceResourceRouteTests(unittest.TestCase):
    def test_exact_resources_support_origin_absolute_and_range_requests(self):
        package = _synthetic_package()
        indexes = {language: _synthetic_index(language) for language in ("ja", "zh")}
        context, _identity = _voice_context(package, indexes)
        with _synthetic_pins(package, indexes):
            fixed, _health = voice._stage_resources(context, context["artifacts"])

        port = 18321
        targets = (
            voice.VOICE_PACKAGE_PATH,
            voice.VOICE_HASH_JA_PATH,
            voice.VOICE_HASH_ZH_PATH,
        )
        for target in targets:
            with self.subTest(target=target):
                expected = fixed[target]
                head, body, status, start, end = resources._resource_reply(
                    _http_request(target, port), port, b"old-index", fixed
                )
                self.assertEqual(status, 200)
                self.assertEqual((start, end), (0, len(expected) - 1))
                self.assertEqual(body.tobytes(), expected)
                self.assertIn(f"Content-Length: {len(expected)}".encode("ascii"), head)

        absolute = f"http://127.0.0.1:{port}{voice.VOICE_HASH_ZH_PATH}"
        head, body, status, _start, _end = resources._resource_reply(
            _http_request(absolute, port), port, b"old-index", fixed
        )
        self.assertEqual(status, 200)
        self.assertEqual(body.tobytes(), fixed[voice.VOICE_HASH_ZH_PATH])

        selected = fixed[voice.VOICE_HASH_JA_PATH]
        head, body, status, start, end = resources._resource_reply(
            _http_request(voice.VOICE_HASH_JA_PATH, port, extra=(("Range", "bytes=-5"),)),
            port,
            b"old-index",
            fixed,
        )
        self.assertEqual(status, 206)
        self.assertEqual((start, end), (len(selected) - 5, len(selected) - 1))
        self.assertEqual(body.tobytes(), selected[-5:])
        self.assertIn(
            f"Content-Range: bytes {len(selected) - 5}-{len(selected) - 1}/{len(selected)}".encode(
                "ascii"
            ),
            head,
        )

    def test_unknown_versions_and_audio_assets_are_404_and_default_resource_map_stays_old_only(self):
        package = _synthetic_package()
        indexes = {language: _synthetic_index(language) for language in ("ja", "zh")}
        context, _identity = _voice_context(package, indexes)
        with _synthetic_pins(package, indexes):
            fixed, _health = voice._stage_resources(context, context["artifacts"])

        port = 18322
        for target in (
            "/pc/resources/voice_hash_ja_30700320.bytes",
            "/pc/resources/voice_package_list_307_320.bytes",
            "/pc/resources/voice/zh/abcd/ef/abcdef.ys",
        ):
            with self.subTest(target=target):
                result = resources._resource_reply(
                    _http_request(target, port), port, b"old-index", fixed
                )
                self.assertEqual(result[2], 404)
                self.assertEqual(result[1].tobytes(), b"")

        old_head, old_body, old_status, _start, _end = resources._resource_reply(
            _http_request(resources.RESOURCE_PATH, port), port, b"old-index"
        )
        self.assertEqual(old_status, 200)
        self.assertEqual(old_body.tobytes(), b"old-index")
        voice_result = resources._resource_reply(
            _http_request(voice.VOICE_PACKAGE_PATH, port), port, b"old-index"
        )
        self.assertEqual(voice_result[2], 404)


class H06LocalVoiceResourceServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_shared_listener_serves_voice_range_through_bounded_writer(self):
        package = _synthetic_package()
        indexes = {language: _synthetic_index(language) for language in ("ja", "zh")}
        voice_context, _identity = _voice_context(package, indexes)
        with _synthetic_pins(package, indexes):
            fixed, _health = voice._stage_resources(
                voice_context, voice_context["artifacts"]
            )

        port = resource_test_support._reserve_loopback_port()
        service_context = resource_test_support._context(port)
        prepared = resources._Prepared(
            row=MappingProxyType(dict(service_context["manifest"]["listeners"][0])),
            tls_contexts=MappingProxyType({}),
            base_response=b"{}",
            update_response=b"{}",
            resource_index=voice_context["artifacts"]["sdk_resource_index"],
            fixed_resources=fixed,
        )
        async with resource_test_support._RunningProbe(service_context, prepared):
            response = await resource_test_support._exchange(
                port,
                resource_test_support._request(
                    f"GET {voice.VOICE_HASH_ZH_PATH} HTTP/1.1",
                    [
                        ("Host", f"127.0.0.1:{port}"),
                        ("Range", "bytes=1-4"),
                    ],
                ),
            )
            head, body = response.split(b"\r\n\r\n", 1)
            self.assertTrue(head.startswith(b"HTTP/1.1 206 Partial Content\r\n"))
            self.assertIn(
                f"Content-Range: bytes 1-4/{len(indexes['zh'])}".encode("ascii"),
                head,
            )
            self.assertEqual(body, indexes["zh"][1:5])

            unknown = await resource_test_support._exchange(
                port,
                resource_test_support._request(
                    "GET /pc/resources/voice_hash_zh_30700320.bytes HTTP/1.1",
                    [("Host", f"127.0.0.1:{port}")],
                ),
            )
            self.assertEqual(unknown, resources.NOT_FOUND_RESPONSE)


if __name__ == "__main__":
    unittest.main()
