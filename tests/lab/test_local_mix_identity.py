from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest
import uuid


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from v5_server.business import local_mix_identity as mix_module
from v5_server.business import local_sdk_cache_seed as seed_module


FIXED_CLOCK_MS = 1_760_000_000_000
FIXED_SDK_USER_ID = 123_456_789_012_345_678
FIXED_SEED_ID = "123e4567-e89b-42d3-a456-426614174000"
FIXED_IDENTITY_ID = "123e4567-e89b-42d3-b456-426614174001"
FIXED_TOKEN_PREFIX = "a" * 32
FIXED_MIX_USER_ID = 2_345_678_901
FIXED_MIX_TOKEN_PREFIX = "b" * 32
FIXED_SEED_SHA256 = "c" * 64


def _make_seed(**overrides):
    args = {
        "clock_ms": FIXED_CLOCK_MS,
        "token_factory": lambda: "d" * 32,
        "id_factory": lambda: FIXED_SDK_USER_ID,
        "seed_id_factory": lambda: FIXED_SEED_ID,
    }
    args.update(overrides)
    return seed_module.make_seed(**args)


def _make_identity(*, sdk_seed=None, sdk_seed_sha256=FIXED_SEED_SHA256, **overrides):
    args = {
        "clock_ms": FIXED_CLOCK_MS,
        "token_factory": lambda: FIXED_MIX_TOKEN_PREFIX,
        "id_factory": lambda: FIXED_MIX_USER_ID,
        "identity_id_factory": lambda: FIXED_IDENTITY_ID,
    }
    args.update(overrides)
    return mix_module.make_identity(
        _make_seed() if sdk_seed is None else sdk_seed,
        sdk_seed_sha256,
        **args,
    )


def _encode_object(value):
    return json.dumps(
        value,
        ensure_ascii=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("ascii")


class LocalMixIdentityTests(unittest.TestCase):
    def test_default_factory_generates_fresh_values_and_round_trips_canonically(self):
        seed = _make_seed()
        first = mix_module.make_identity(seed, FIXED_SEED_SHA256)
        second = mix_module.make_identity(seed, FIXED_SEED_SHA256)

        self.assertIsInstance(first, mix_module.LocalMixIdentity)
        self.assertNotEqual(first.identity_id, second.identity_id)
        self.assertNotEqual(first.mix_user_id, second.mix_user_id)
        self.assertNotEqual(first.mix_token, second.mix_token)
        for identity in (first, second):
            self.assertEqual(identity.sdk_seed_id, seed.seed_id)
            self.assertEqual(identity.sdk_seed_sha256, FIXED_SEED_SHA256)
            self.assertTrue(
                mix_module.MIN_MIX_USER_ID
                <= identity.mix_user_id
                <= mix_module.MAX_MIX_USER_ID
            )
            self.assertEqual(len(str(identity.mix_user_id)), 10)
            self.assertGreater(identity.mix_user_id, 2_147_483_647)
            self.assertRegex(identity.mix_token, r"\A[0-9a-f]{32}\.[0-9]{10}\Z")
            self.assertEqual(identity.mix_token[33:], str(identity.mix_user_id))
            self.assertEqual(str(uuid.UUID(identity.identity_id)), identity.identity_id)
            self.assertEqual(uuid.UUID(identity.identity_id).version, 4)
            self.assertRegex(str(identity.created_unix_ms), r"\A[0-9]{13}\Z")

            raw = mix_module.serialize_identity(identity)
            self.assertNotIn(b"\xef\xbb\xbf", raw[:3])
            self.assertEqual(raw.decode("ascii").encode("ascii"), raw)
            self.assertEqual(
                raw,
                json.dumps(
                    identity.to_object(),
                    ensure_ascii=True,
                    allow_nan=False,
                    separators=(",", ":"),
                    sort_keys=True,
                ).encode("ascii"),
            )
            self.assertEqual(
                mix_module.parse_identity(
                    raw,
                    expected_sdk_seed_id=seed.seed_id,
                    expected_sdk_seed_sha256=FIXED_SEED_SHA256,
                ),
                identity,
            )

    def test_injected_factories_produce_exact_nine_key_envelope(self):
        seed = _make_seed()
        identity = _make_identity(sdk_seed=seed, clock_ms=lambda: FIXED_CLOCK_MS)
        expected = {
            "format_version": 2,
            "tuple": {"app": 307, "resource": 321, "version": "5.3.1"},
            "origin": "generated-local-mix-identity",
            "identity_id": FIXED_IDENTITY_ID,
            "created_unix_ms": FIXED_CLOCK_MS,
            "sdk_seed_id": FIXED_SEED_ID,
            "sdk_seed_sha256": FIXED_SEED_SHA256,
            "mix_user_id": FIXED_MIX_USER_ID,
            "mix_token": f"{FIXED_MIX_TOKEN_PREFIX}.{FIXED_MIX_USER_ID}",
        }

        self.assertEqual(identity.to_object(), expected)
        self.assertEqual(set(identity.to_object()), mix_module.IDENTITY_KEYS)
        self.assertEqual(set(identity.to_object()["tuple"]), mix_module.TUPLE_KEYS)
        self.assertEqual(
            mix_module.parse_identity(
                _encode_object(expected),
                expected_sdk_seed_id=FIXED_SEED_ID,
                expected_sdk_seed_sha256=FIXED_SEED_SHA256,
            ),
            identity,
        )

    def test_factory_rejects_bad_clock_id_token_and_uuid_values(self):
        for timestamp in (999_999_999_999, 10_000_000_000_000):
            with self.subTest(timestamp=timestamp), self.assertRaises(ValueError):
                _make_identity(clock_ms=timestamp)
        for timestamp in (True, "1760000000000"):
            with self.subTest(timestamp=timestamp), self.assertRaises(TypeError):
                _make_identity(clock_ms=timestamp)

        for mix_user_id in (
            True,
            100_000_000,
            999_999_999,
            1_000_000_000,
            2_147_483_647,
            10_000_000_000,
            "2345678901",
        ):
            with self.subTest(mix_user_id=mix_user_id), self.assertRaises(ValueError):
                _make_identity(id_factory=lambda value=mix_user_id: value)

        for token_prefix in (
            "A" * 32,
            "a" * 31,
            "a" * 33,
            "g" * 32,
            b"a" * 32,
        ):
            with self.subTest(token_prefix=token_prefix), self.assertRaises(ValueError):
                _make_identity(token_factory=lambda value=token_prefix: value)

        for identity_id in (
            "123e4567-e89b-12d3-a456-426614174000",
            "123E4567-E89B-42D3-B456-426614174001",
            "not-a-uuid",
            uuid.UUID(FIXED_IDENTITY_ID).int,
        ):
            with self.subTest(identity_id=identity_id), self.assertRaises(ValueError):
                _make_identity(identity_id_factory=lambda value=identity_id: value)

        with self.assertRaises(TypeError):
            mix_module.make_identity(_make_seed(), FIXED_SEED_SHA256, clock_ms="now")
        with self.assertRaises(TypeError):
            mix_module.make_identity(_make_seed(), FIXED_SEED_SHA256, id_factory=7)

    def test_factory_accepts_int64_boundary_ids_and_binds_ten_digit_suffix(self):
        for mix_user_id in (2_147_483_648, 9_999_999_999):
            with self.subTest(mix_user_id=mix_user_id):
                identity = _make_identity(id_factory=lambda value=mix_user_id: value)
                self.assertEqual(identity.mix_user_id, mix_user_id)
                self.assertEqual(
                    identity.mix_token,
                    f"{FIXED_MIX_TOKEN_PREFIX}.{mix_user_id}",
                )
                self.assertEqual(identity.mix_token[33:], str(mix_user_id))
                self.assertRegex(identity.mix_token, r"\A[0-9a-f]{32}\.[0-9]{10}\Z")

    def test_v2_rejects_legacy_v1_and_all_int32_compatible_mix_ids(self):
        base = _make_identity().to_object()
        legacy_v1 = {**base, "format_version": 1}
        with self.assertRaises(ValueError):
            mix_module.parse_identity(
                _encode_object(legacy_v1),
                expected_sdk_seed_id=FIXED_SEED_ID,
                expected_sdk_seed_sha256=FIXED_SEED_SHA256,
            )

        for mix_user_id in (
            100_000_000,
            234_567_890,
            999_999_999,
            1_000_000_000,
            2_147_483_647,
        ):
            with self.subTest(mix_user_id=mix_user_id), self.assertRaises(ValueError):
                legacy_width = {
                    **base,
                    "mix_user_id": mix_user_id,
                    "mix_token": f"{FIXED_MIX_TOKEN_PREFIX}.{mix_user_id}",
                }
                mix_module.parse_identity(
                    _encode_object(legacy_width),
                    expected_sdk_seed_id=FIXED_SEED_ID,
                    expected_sdk_seed_sha256=FIXED_SEED_SHA256,
                )

    def test_parse_rejects_duplicate_keys_bom_bad_utf8_nonfinite_and_oversize(self):
        identity = _make_identity()
        valid = mix_module.serialize_identity(identity)
        invalid_payloads = (
            b'{"format_version":1,"format_version":1}',
            b"\xef\xbb\xbf" + valid,
            b"\xff",
            b'{"created_unix_ms":NaN}',
            b'{"created_unix_ms":Infinity}',
            valid.replace(
                b'"created_unix_ms":1760000000000',
                b'"created_unix_ms":1e9999',
            ),
            b" " * (mix_module.MAX_IDENTITY_BYTES + 1),
        )
        for payload in invalid_payloads:
            with self.subTest(payload=payload[:48]), self.assertRaises(ValueError):
                mix_module.parse_identity(
                    payload,
                    expected_sdk_seed_id=FIXED_SEED_ID,
                    expected_sdk_seed_sha256=FIXED_SEED_SHA256,
                )

        with self.assertRaises(TypeError):
            mix_module.parse_identity(
                bytearray(valid),
                expected_sdk_seed_id=FIXED_SEED_ID,
                expected_sdk_seed_sha256=FIXED_SEED_SHA256,
            )

    def test_parse_rejects_wrong_schema_types_bounds_and_token_binding(self):
        base = _make_identity().to_object()
        invalid_objects = (
            {**base, "extra": True},
            {key: value for key, value in base.items() if key != "mix_token"},
            {**base, "format_version": True},
            {**base, "format_version": 1},
            {**base, "format_version": 3},
            {**base, "origin": "official-mix-identity"},
            {**base, "tuple": [307, 321, "5.3.1"]},
            {**base, "tuple": {**base["tuple"], "extra": 1}},
            {**base, "tuple": {**base["tuple"], "app": True}},
            {**base, "tuple": {**base["tuple"], "app": "307"}},
            {**base, "tuple": {**base["tuple"], "resource": 322}},
            {**base, "tuple": {**base["tuple"], "version": False}},
            {**base, "tuple": {**base["tuple"], "version": "5.3.2"}},
            {**base, "identity_id": "123e4567-e89b-12d3-a456-426614174000"},
            {**base, "created_unix_ms": False},
            {**base, "created_unix_ms": "1760000000000"},
            {**base, "created_unix_ms": 999_999_999_999},
            {**base, "created_unix_ms": 10_000_000_000_000},
            {**base, "sdk_seed_id": "123e4567-e89b-12d3-a456-426614174000"},
            {**base, "sdk_seed_sha256": "C" * 64},
            {**base, "mix_user_id": True},
            {**base, "mix_user_id": 2_147_483_647},
            {**base, "mix_user_id": 234_567_890},
            {**base, "mix_user_id": 999_999_999},
            {**base, "mix_user_id": 1_000_000_000},
            {**base, "mix_user_id": 10_000_000_000},
            {**base, "mix_token": f"{FIXED_MIX_TOKEN_PREFIX}.234567891"},
            {**base, "mix_token": f"{FIXED_MIX_TOKEN_PREFIX}.{FIXED_MIX_USER_ID + 1}"},
            {**base, "mix_token": f"{'B' * 32}.{FIXED_MIX_USER_ID}"},
        )
        for value in invalid_objects:
            with self.subTest(value=value), self.assertRaises(ValueError):
                mix_module.parse_identity(
                    _encode_object(value),
                    expected_sdk_seed_id=FIXED_SEED_ID,
                    expected_sdk_seed_sha256=FIXED_SEED_SHA256,
                )

    def test_parse_requires_matching_expected_seed_id_and_hash(self):
        raw = mix_module.serialize_identity(_make_identity())
        with self.assertRaises(ValueError):
            mix_module.parse_identity(
                raw,
                expected_sdk_seed_id="123e4567-e89b-42d3-b456-426614174001",
                expected_sdk_seed_sha256=FIXED_SEED_SHA256,
            )
        with self.assertRaises(ValueError):
            mix_module.parse_identity(
                raw,
                expected_sdk_seed_id=FIXED_SEED_ID,
                expected_sdk_seed_sha256="e" * 64,
            )
        with self.assertRaises(ValueError):
            mix_module.parse_identity(
                raw,
                expected_sdk_seed_id=FIXED_SEED_ID,
                expected_sdk_seed_sha256="E" * 64,
            )

    def test_value_object_is_immutable_and_repr_hides_identity_and_token(self):
        identity = _make_identity()
        rendered = repr(identity)
        self.assertEqual(rendered, "LocalMixIdentity(<redacted>)")
        for secret_or_identifier in (
            identity.identity_id,
            str(identity.mix_user_id),
            identity.mix_token,
            identity.sdk_seed_id,
            identity.sdk_seed_sha256,
        ):
            self.assertNotIn(secret_or_identifier, rendered)

        with self.assertRaises(AttributeError):
            identity.mix_user_id = 987_654_321

    def test_response_has_exact_typed_shape_and_keeps_sdk_and_mix_ids_distinct(self):
        seed = _make_seed()
        identity = _make_identity(sdk_seed=seed)
        response = mix_module.build_mix_response(identity, seed, FIXED_SEED_SHA256)
        expected = {
            "errorCode": "0",
            "data": {
                "id": FIXED_MIX_USER_ID,
                "createDate": FIXED_CLOCK_MS,
                "modifyDate": FIXED_CLOCK_MS,
                "gameId": 3,
                "channelId": 9,
                "channelUserId": str(FIXED_SDK_USER_ID),
                "token": f"{FIXED_MIX_TOKEN_PREFIX}.{FIXED_MIX_USER_ID}",
                "expireDate": FIXED_CLOCK_MS + 30 * 24 * 60 * 60 * 1000,
                "enableLogin": True,
                "enablePay": False,
                "enableNewRole": False,
                "totalRecharge": 0,
                "registerFlag": False,
                "inviteLimit": False,
                "targetChannelId": 9,
            },
        }
        self.assertEqual(response, expected)
        self.assertIs(type(response["errorCode"]), str)
        self.assertEqual(set(response["data"]), {
            "id",
            "createDate",
            "modifyDate",
            "gameId",
            "channelId",
            "channelUserId",
            "token",
            "expireDate",
            "enableLogin",
            "enablePay",
            "enableNewRole",
            "totalRecharge",
            "registerFlag",
            "inviteLimit",
            "targetChannelId",
        })
        for key in (
            "id",
            "createDate",
            "modifyDate",
            "gameId",
            "channelId",
            "expireDate",
            "totalRecharge",
            "targetChannelId",
        ):
            self.assertIs(type(response["data"][key]), int)
        for key in ("enableLogin", "enablePay", "enableNewRole", "registerFlag", "inviteLimit"):
            self.assertIs(type(response["data"][key]), bool)
        for key in ("channelUserId", "token"):
            self.assertIs(type(response["data"][key]), str)
        self.assertEqual(response["data"]["channelUserId"], str(seed.sdk_user_id))
        self.assertNotEqual(response["data"]["channelUserId"], str(identity.mix_user_id))

        encoded = json.dumps(
            response,
            ensure_ascii=True,
            allow_nan=False,
            separators=(",", ":"),
        )
        encoded_id = str(identity.mix_user_id)
        self.assertIn(f'"id":{encoded_id},', encoded)
        self.assertNotIn(f'"id":"{encoded_id}"', encoded)
        self.assertNotIn(f'"id":{encoded_id}.', encoded)
        decoded = json.loads(encoded)
        self.assertIs(type(decoded["data"]["id"]), int)
        self.assertEqual(decoded["data"]["id"], identity.mix_user_id)
        self.assertRegex(decoded["data"]["token"], r"\A[0-9a-f]{32}\.[0-9]{10}\Z")
        self.assertEqual(decoded["data"]["token"].rsplit(".", 1)[1], encoded_id)

    def test_response_rejects_foreign_sdk_seed_reference(self):
        seed = _make_seed()
        identity = _make_identity(sdk_seed=seed)
        with self.assertRaises(ValueError):
            mix_module.build_mix_response(identity, seed, "e" * 64)
        with self.assertRaises(TypeError):
            mix_module.build_mix_response(identity, object(), FIXED_SEED_SHA256)


if __name__ == "__main__":
    unittest.main()
