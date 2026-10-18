from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
import uuid
from unittest.mock import patch


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from v5_server.business import local_sdk_cache_seed as seed_module


BUILDER_PATH = REPOSITORY_ROOT / "tools" / "lab" / "build_local_sdk_cache_seed.py"
BUILDER_SPEC = importlib.util.spec_from_file_location("ag_local_sdk_cache_seed_builder", BUILDER_PATH)
if BUILDER_SPEC is None or BUILDER_SPEC.loader is None:
    raise RuntimeError("could not load local SDK cache seed builder")
builder = importlib.util.module_from_spec(BUILDER_SPEC)
sys.modules[BUILDER_SPEC.name] = builder
BUILDER_SPEC.loader.exec_module(builder)


FIXED_CLOCK_MS = 1_760_000_000_000
FIXED_USER_ID = 123_456_789_012_345_678
FIXED_SEED_ID = "123e4567-e89b-42d3-a456-426614174000"
FIXED_TOKEN_PREFIX = "a" * 32


def _make_fixed_seed(**overrides):
    args = {
        "clock_ms": FIXED_CLOCK_MS,
        "token_factory": lambda: FIXED_TOKEN_PREFIX,
        "id_factory": lambda: FIXED_USER_ID,
        "seed_id_factory": lambda: FIXED_SEED_ID,
    }
    args.update(overrides)
    return seed_module.make_seed(**args)


class LocalSdkCacheSeedTests(unittest.TestCase):
    def test_generates_fresh_identity_and_binds_token_to_it(self):
        first = seed_module.make_seed()
        second = seed_module.make_seed()

        self.assertIsInstance(first, seed_module.LocalSdkCacheSeed)
        self.assertNotEqual(first.seed_id, second.seed_id)
        self.assertNotEqual(first.sdk_user_id, second.sdk_user_id)
        self.assertNotEqual(first.sdk_token, second.sdk_token)
        for seed in (first, second):
            self.assertEqual(len(str(seed.sdk_user_id)), 18)
            self.assertTrue(10**17 <= seed.sdk_user_id <= 9 * 10**17 - 1)
            self.assertRegex(seed.sdk_token, r"\A[0-9a-f]{32}\.[0-9]{18}\Z")
            self.assertEqual(seed.sdk_token[33:], str(seed.sdk_user_id))
            self.assertEqual(str(uuid.UUID(seed.seed_id)), seed.seed_id)
            self.assertEqual(uuid.UUID(seed.seed_id).version, 4)
            self.assertRegex(str(seed.created_unix_ms), r"\A[0-9]{13}\Z")

    def test_factories_make_exact_seed_envelope(self):
        seed = _make_fixed_seed(clock_ms=lambda: FIXED_CLOCK_MS)
        expected = {
            "format_version": 1,
            "tuple": {"app": 307, "resource": 321, "version": "5.3.1"},
            "origin": "generated-local-sdk-cache",
            "seed_id": FIXED_SEED_ID,
            "created_unix_ms": FIXED_CLOCK_MS,
            "sdk_user_id": FIXED_USER_ID,
            "sdk_token": f"{FIXED_TOKEN_PREFIX}.{FIXED_USER_ID}",
            "phone": "13800000000",
            "password": "AGLab001",
        }
        self.assertEqual(seed.to_object(), expected)
        self.assertEqual(seed_module.validate_seed(expected), seed)

    def test_generated_seed_enforces_timestamp_and_identifier_bounds(self):
        for timestamp in (999_999_999_999, 4_102_444_800_001, True, "1760000000000"):
            with self.subTest(timestamp=timestamp), self.assertRaises((TypeError, ValueError)):
                _make_fixed_seed(clock_ms=timestamp)

        for timestamp in (1_000_000_000_000, seed_module.MAX_CREATED_UNIX_MS):
            with self.subTest(timestamp=timestamp):
                self.assertEqual(_make_fixed_seed(clock_ms=timestamp).created_unix_ms, timestamp)

        for user_id in (True, 99_999_999_999_999_999, 900_000_000_000_000_000, "123456789012345678"):
            with self.subTest(user_id=user_id), self.assertRaises(ValueError):
                _make_fixed_seed(id_factory=lambda value=user_id: value)

        for user_id in (seed_module.MIN_SDK_USER_ID, seed_module.MAX_SDK_USER_ID):
            with self.subTest(user_id=user_id):
                self.assertEqual(
                    _make_fixed_seed(id_factory=lambda value=user_id: value).sdk_user_id,
                    user_id,
                )

    def test_rejects_invalid_token_and_seed_id_factories(self):
        for prefix in ("A" * 32, "a" * 31, "a" * 33, "g" * 32, b"a" * 32):
            with self.subTest(prefix=prefix), self.assertRaises(ValueError):
                _make_fixed_seed(token_factory=lambda value=prefix: value)

        for seed_id in (
            "123e4567-e89b-12d3-a456-426614174000",
            "123E4567-E89B-42D3-A456-426614174000",
            "not-a-uuid",
            uuid.UUID(FIXED_SEED_ID).int,
        ):
            with self.subTest(seed_id=seed_id), self.assertRaises(ValueError):
                _make_fixed_seed(seed_id_factory=lambda value=seed_id: value)

    def test_cache_object_has_two_preferences_and_exact_typed_account(self):
        seed = _make_fixed_seed()
        cache = seed.cache_object()

        self.assertEqual(set(cache), {"YS_SDK_TOKEN_KEY", "YS_SDK_ACCOUNT"})
        self.assertEqual(cache["YS_SDK_TOKEN_KEY"], seed.sdk_token)
        self.assertIs(type(cache["YS_SDK_TOKEN_KEY"]), str)
        self.assertIs(type(cache["YS_SDK_ACCOUNT"]), str)

        account_array = json.loads(cache["YS_SDK_ACCOUNT"])
        self.assertIs(type(account_array), list)
        self.assertEqual(len(account_array), 1)
        account = account_array[0]
        self.assertEqual(
            list(account),
            ["areaCode", "phone", "password", "lastLoginTime", "token", "isTimeout"],
        )
        self.assertEqual(account, {
            "areaCode": 86,
            "phone": "13800000000",
            "password": "AGLab001",
            "lastLoginTime": FIXED_CLOCK_MS,
            "token": seed.sdk_token,
            "isTimeout": False,
        })
        self.assertIs(type(account["areaCode"]), int)
        self.assertIs(type(account["phone"]), str)
        self.assertIs(type(account["password"]), str)
        self.assertIs(type(account["lastLoginTime"]), int)
        self.assertIs(type(account["token"]), str)
        self.assertIs(type(account["isTimeout"]), bool)
        self.assertEqual(
            cache["YS_SDK_ACCOUNT"],
            json.dumps([account], ensure_ascii=False, separators=(",", ":")),
        )

    def test_serializers_are_canonical_utf8_and_round_trip(self):
        seed = _make_fixed_seed()
        seed_bytes = seed_module.serialize_seed(seed)
        cache_bytes = seed_module.serialize_cache(seed)

        self.assertNotIn(b"\xef\xbb\xbf", seed_bytes[:3])
        self.assertEqual(seed_bytes.decode("utf-8").encode("utf-8"), seed_bytes)
        self.assertEqual(seed_module.parse_seed(seed_bytes), seed)
        self.assertEqual(
            seed_bytes,
            json.dumps(
                seed.to_object(),
                ensure_ascii=False,
                allow_nan=False,
                separators=(",", ":"),
                sort_keys=True,
            ).encode("utf-8"),
        )
        self.assertEqual(
            cache_bytes,
            json.dumps(
                seed.cache_object(),
                ensure_ascii=False,
                allow_nan=False,
                separators=(",", ":"),
                sort_keys=True,
            ).encode("utf-8"),
        )

    def test_parse_seed_rejects_duplicate_keys_bom_bad_utf8_constants_and_oversize(self):
        invalid_payloads = (
            b'{"format_version":1,"format_version":1}',
            b"\xef\xbb\xbf{}",
            b"\xff",
            b'{"format_version":NaN}',
            b" " * (seed_module.MAX_SEED_BYTES + 1),
        )
        for payload in invalid_payloads:
            with self.subTest(payload=payload[:40]), self.assertRaises(ValueError):
                seed_module.parse_seed(payload)

        with self.assertRaises(TypeError):
            seed_module.parse_seed(bytearray(b"{}"))

    def test_validation_rejects_extra_keys_official_looking_values_and_mismatches(self):
        valid = _make_fixed_seed().to_object()

        with self.assertRaises(ValueError):
            seed_module.validate_seed({**valid, "official": True})

        official_looking = dict(valid)
        official_looking["origin"] = "official-sdk-cache"
        with self.assertRaises(ValueError):
            seed_module.validate_seed(official_looking)

        flat_schema = dict(valid)
        flat_schema.pop("tuple")
        flat_schema.update({"app": 307, "resource": 321, "version": "5.3.1"})
        with self.assertRaises(ValueError):
            seed_module.validate_seed(flat_schema)

        extra_tuple_key = dict(valid)
        extra_tuple_key["tuple"] = {**valid["tuple"], "extra": "rejected"}
        with self.assertRaises(ValueError):
            seed_module.validate_seed(extra_tuple_key)

        mismatches = (
            {**valid, "sdk_token": f"{'b' * 32}.{FIXED_USER_ID + 1}"},
            {**valid, "sdk_user_id": True},
            {**valid, "format_version": True},
            {**valid, "tuple": [307, 321, "5.3.1"]},
            {**valid, "tuple": {**valid["tuple"], "app": True}},
            {**valid, "tuple": {**valid["tuple"], "app": "307"}},
            {**valid, "tuple": {**valid["tuple"], "resource": 322}},
            {**valid, "tuple": {**valid["tuple"], "resource": "321"}},
            {**valid, "tuple": {**valid["tuple"], "version": False}},
            {**valid, "tuple": {**valid["tuple"], "version": "5.3.2"}},
            {**valid, "phone": "15500000000"},
            {**valid, "password": "password"},
            {**valid, "created_unix_ms": False},
        )
        for value in mismatches:
            with self.subTest(value=value), self.assertRaises(ValueError):
                seed_module.validate_seed(value)

    def test_value_object_is_immutable_and_repr_hides_all_identity_values(self):
        seed = _make_fixed_seed()
        rendered = repr(seed)
        self.assertEqual(rendered, "LocalSdkCacheSeed(<redacted>)")
        for secret_or_identifier in (
            seed.seed_id,
            str(seed.sdk_user_id),
            seed.sdk_token,
            seed.phone,
            seed.password,
        ):
            self.assertNotIn(secret_or_identifier, rendered)

        with self.assertRaises(AttributeError):
            seed.sdk_user_id = 987654321098765432

    def test_cli_create_new_writes_one_local_artifact_and_prints_no_credentials(self):
        with tempfile.TemporaryDirectory() as temp_directory:
            base = Path(temp_directory)
            output_directory = base / "approved-output"
            copy_directory = base / "approved-lab-copy"
            output_directory.mkdir()
            copy_directory.mkdir()
            output_path = output_directory / "seed.json"
            copy_path = copy_directory / "local-sdk-cache-seed.json"

            stdout = io.StringIO()
            stderr = io.StringIO()
            with (
                patch.object(builder, "OUTPUT_DIRECTORY", output_directory),
                patch.object(builder, "LAB_COPY_PATH", copy_path),
                contextlib.redirect_stdout(stdout),
                contextlib.redirect_stderr(stderr),
            ):
                self.assertEqual(builder.main(["--output", str(output_path), "--lab-copy", str(copy_path)]), 0)

            artifact = output_path.read_bytes()
            self.assertEqual(artifact, copy_path.read_bytes())
            parsed = seed_module.parse_seed(artifact)
            summary = json.loads(stdout.getvalue())
            self.assertEqual(
                set(summary),
                {"seed_id", "artifact_bytes", "artifact_sha256"},
            )
            self.assertEqual(summary["seed_id"], parsed.seed_id)
            self.assertEqual(summary["artifact_bytes"], len(artifact))
            self.assertEqual(summary["artifact_sha256"], hashlib.sha256(artifact).hexdigest())
            for secret in (str(parsed.sdk_user_id), parsed.sdk_token, parsed.phone, parsed.password):
                self.assertNotIn(secret, stdout.getvalue())

            before = output_path.read_bytes()
            stdout = io.StringIO()
            stderr = io.StringIO()
            with (
                patch.object(builder, "OUTPUT_DIRECTORY", output_directory),
                patch.object(builder, "LAB_COPY_PATH", copy_path),
                contextlib.redirect_stdout(stdout),
                contextlib.redirect_stderr(stderr),
            ):
                self.assertEqual(builder.main(["--output", str(output_path)]), 1)
            self.assertEqual(output_path.read_bytes(), before)
            self.assertEqual(stdout.getvalue(), "")
            self.assertTrue(stderr.getvalue())

    def test_cli_refuses_out_of_scope_paths_and_has_no_identity_override_options(self):
        with tempfile.TemporaryDirectory() as temp_directory:
            base = Path(temp_directory)
            output_directory = base / "approved-output"
            copy_directory = base / "approved-lab-copy"
            output_directory.mkdir()
            copy_directory.mkdir()
            output_path = output_directory / "seed.json"
            copy_path = copy_directory / "local-sdk-cache-seed.json"

            stdout = io.StringIO()
            stderr = io.StringIO()
            with (
                patch.object(builder, "OUTPUT_DIRECTORY", output_directory),
                patch.object(builder, "LAB_COPY_PATH", copy_path),
                contextlib.redirect_stdout(stdout),
                contextlib.redirect_stderr(stderr),
            ):
                with self.assertRaises(SystemExit):
                    builder.main(["--output", str(output_path), "--sdk-token", "caller-value"])
            self.assertFalse(output_path.exists())

            stdout = io.StringIO()
            stderr = io.StringIO()
            with (
                patch.object(builder, "OUTPUT_DIRECTORY", output_directory),
                patch.object(builder, "LAB_COPY_PATH", copy_path),
                contextlib.redirect_stdout(stdout),
                contextlib.redirect_stderr(stderr),
            ):
                self.assertEqual(builder.main(["--output", str(output_path.parent / ".." / "escape.json")]), 1)
            self.assertFalse(output_path.exists())
            self.assertEqual(stdout.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
