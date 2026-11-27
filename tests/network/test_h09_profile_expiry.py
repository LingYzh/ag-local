from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h08_profile
from v5_server.business import h09_profile_expiry as expiry

_NOW = 1_793_000_000
_SAVE_ID = "123e4567-e89b-42d3-a456-426614174000"


def _row(item_id: int, lasted_time: int = 0) -> dict:
    return {"id": item_id, "obtain_time": _NOW - 100, "lasted_time": lasted_time}


def _provider() -> dict:
    return {
        "icon": 2200008,
        "icon_frame": 2946,
        "icon_list": [_row(2200008, _NOW), _row(2110841)],
        "icon_frame_list": [_row(2946, _NOW), _row(2001)],
        "sign": "preserve",
    }


def _values(provider: dict | None = None, save_id: str = _SAVE_ID) -> dict:
    return {
        32009: deepcopy(_provider() if provider is None else provider),
        -78: {"version": 1, "save_id": save_id},
    }


def _transaction(provider: dict | None = None, *, save_id: str = _SAVE_ID) -> dict:
    result = expiry.make_transaction(
        _provider() if provider is None else provider, _NOW, save_id,
    )
    if result is None:
        raise AssertionError("expected due profile selection")
    return result


class ProfileExpiryTests(unittest.TestCase):
    def test_preview_requires_a_real_owner_map_and_boolean_sharing_mode(self):
        projected = h08_profile.Projector({32009: _provider()})
        before = deepcopy(vars(projected))
        for own, shared in ((None, False), (True, False), ({}, 1), ({}, 'yes')):
            with self.subTest(own=own, shared=shared), self.assertRaisesRegex(ValueError, 'projection-invalid'):
                expiry.preview(projected, _transaction(), own, _values(), shared=shared)
        self.assertEqual(vars(projected), before)

    def test_rules_pin_native_defaults_sources_and_local_only_portrait_fallback(self):
        self.assertEqual(
            expiry.RULES_SHA256,
            "118bdda132edf60e7af865d4a69fe5ce460363c4c014cfa4ac6ad4716caec19d",
        )
        self.assertEqual(expiry.RULES_DOCUMENT["native_defaults"]["icon"]["id"], 2110841)
        self.assertEqual(expiry.RULES_DOCUMENT["native_defaults"]["icon_frame"]["id"], 2001)
        self.assertFalse(expiry.RULES_DOCUMENT["local_fallback"]["native_portrait_fallback_claimed"])
        self.assertEqual(
            expiry.RULES_DOCUMENT["native_evidence_pins"]["source_bundle_sha256"],
            "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
        )

    def test_minimal_frame_and_portrait_due_preview(self):
        provider = _provider()
        before = deepcopy(provider)
        transaction = expiry.make_transaction(provider, _NOW, _SAVE_ID)

        self.assertEqual(
            expiry.plan(provider, _NOW),
            [
                {"field": "icon", "from": 2200008, "to": 2110841, "expires": _NOW},
                {"field": "icon_frame", "from": 2946, "to": 2001, "expires": _NOW},
            ],
        )
        self.assertEqual(provider, before)
        self.assertIsNotNone(transaction)
        projector = h08_profile.Projector({32009: provider})
        values = {32009: provider, -78: {"version": 1, "save_id": _SAVE_ID}}
        next_projector, next_own, costs, refunds = expiry.preview(
            projector, transaction, {"sentinel": []}, values,
        )

        self.assertIsInstance(next_projector, h08_profile.Projector)
        self.assertEqual(next_projector._provider["icon"], 2110841)
        self.assertEqual(next_projector._provider["icon_frame"], 2001)
        self.assertEqual(next_projector._provider["icon_list"], provider["icon_list"])
        self.assertEqual(next_projector._provider["icon_frame_list"], provider["icon_frame_list"])
        self.assertEqual(next_projector._provider["sign"], "preserve")
        self.assertEqual(next_own, {"sentinel": []})
        self.assertIsNot(next_own, values)
        self.assertEqual(costs, {})
        self.assertEqual(refunds, {})
        self.assertEqual(provider, before)

    def test_exact_profile_ownership_deadline_predicate_matches_h08(self):
        for lasted_time, owned in (
            (0, True), (_NOW - 1, False), (_NOW, False), (_NOW + 1, True),
        ):
            provider = {
                "icon": 77,
                "icon_list": [_row(77, lasted_time), _row(2110841)],
            }
            with self.subTest(lasted_time=lasted_time):
                self.assertEqual(
                    h08_profile._owned_asset(provider, "icon_list", 77, _NOW),
                    owned,
                )
                changes = expiry.plan(provider, _NOW)
                self.assertEqual(bool(changes), not owned)
                if changes:
                    self.assertEqual(changes[0]["expires"], lasted_time)
                    self.assertEqual(changes[0]["to"], 2110841)

    def test_same_deadline_is_valid_before_and_expired_at_or_after_it(self):
        provider = {
            "icon": 77,
            "icon_list": [_row(77, _NOW), _row(2110841)],
        }
        self.assertTrue(h08_profile._owned_asset(provider, "icon_list", 77, _NOW - 1))
        self.assertEqual(expiry.plan(provider, _NOW - 1), [])
        self.assertFalse(h08_profile._owned_asset(provider, "icon_list", 77, _NOW))
        self.assertEqual(expiry.plan(provider, _NOW)[0]["expires"], _NOW)
        self.assertFalse(h08_profile._owned_asset(provider, "icon_list", 77, _NOW + 1))
        self.assertEqual(expiry.plan(provider, _NOW + 1)[0]["expires"], _NOW)

    def test_unknown_missing_row_or_missing_list_is_not_expired(self):
        for provider in (
            {"icon": 88, "icon_list": [_row(2110841)]},
            {"icon": 88},
            {"icon_frame": 2946},
            {"icon": 0, "icon_list": [_row(2200008, _NOW)]},
        ):
            with self.subTest(provider=provider):
                before = deepcopy(provider)
                self.assertEqual(expiry.plan(provider, _NOW), [])
                self.assertEqual(provider, before)

    def test_no_due_selection_returns_no_transaction(self):
        provider = {
            "icon": 2110841,
            "icon_frame": 2001,
            "icon_list": [_row(2110841)],
            "icon_frame_list": [_row(2001)],
        }
        before = deepcopy(provider)
        self.assertEqual(expiry.plan(provider, _NOW), [])
        self.assertIsNone(expiry.make_transaction(provider, _NOW, _SAVE_ID))
        self.assertEqual(provider, before)

    def test_native_defaults_require_permanent_ownership_and_local_icon_fallback(self):
        provider = {
            "icon": 99,
            "icon_frame": 98,
            "icon_list": [
                _row(99, _NOW), _row(2110841, _NOW - 1),
                _row(44), _row(33),
            ],
            "icon_frame_list": [_row(98, _NOW), _row(2946)],
        }
        self.assertEqual(
            expiry.plan(provider, _NOW),
            [
                {"field": "icon", "from": 99, "to": 33, "expires": _NOW},
                {"field": "icon_frame", "from": 98, "to": 0, "expires": _NOW},
            ],
        )

    def test_no_permanently_owned_icon_fails_without_partial_changes(self):
        provider = {
            "icon": 99,
            "icon_frame": 98,
            "icon_list": [_row(99, _NOW)],
            "icon_frame_list": [_row(98, _NOW), _row(2001)],
        }
        before = deepcopy(provider)
        with self.assertRaisesRegex(ValueError, "no-permanent-icon-fallback"):
            expiry.plan(provider, _NOW)
        self.assertEqual(provider, before)

    def test_frame_default_missing_clears_even_when_another_permanent_frame_exists(self):
        provider = {
            "icon_frame": 98,
            "icon_frame_list": [_row(98, _NOW), _row(2946)],
        }
        self.assertEqual(
            expiry.plan(provider, _NOW),
            [{"field": "icon_frame", "from": 98, "to": 0, "expires": _NOW}],
        )

    def test_all_present_rows_are_strictly_validated_without_input_mutation(self):
        invalid_providers = []
        for bad_row in (
            {"id": True, "obtain_time": _NOW - 1, "lasted_time": _NOW},
            {"id": 77, "obtain_time": True, "lasted_time": _NOW},
            {"id": 77, "obtain_time": _NOW + 1, "lasted_time": _NOW},
            {"id": 77, "obtain_time": _NOW - 1, "lasted_time": True},
            {"id": 0x1_0000_0000, "obtain_time": _NOW - 1, "lasted_time": _NOW},
            {"id": 77, "obtain_time": _NOW - 1, "lasted_time": 0x1_0000_0000},
        ):
            invalid_providers.append({"icon": 77, "icon_list": [bad_row]})
        invalid_providers.extend((
            {"icon": 77, "icon_list": [_row(77), _row(77, _NOW)]},
            {"icon": 77, "icon_list": None},
            {"icon": True, "icon_list": [_row(77)]},
            {"icon": 0x1_0000_0000, "icon_list": [_row(77)]},
        ))
        for provider in invalid_providers:
            with self.subTest(provider=provider):
                before = deepcopy(provider)
                with self.assertRaises(ValueError):
                    expiry.plan(provider, _NOW)
                self.assertEqual(provider, before)

        for bad_now in (True, 0, 0x1_0000_0000):
            provider = _provider()
            before = deepcopy(provider)
            with self.subTest(now=bad_now), self.assertRaises(ValueError):
                expiry.plan(provider, bad_now)
            self.assertEqual(provider, before)

    def test_make_transaction_is_closed_uuid4_and_hashes_only_profile_state(self):
        provider = _provider()
        transaction = _transaction(provider)
        self.assertEqual(
            set(transaction), {"kind", "target_id", "items", "timestamp", "request"},
        )
        self.assertEqual(set(transaction["request"]), {
            "save_id", "before_sha256", "after_sha256", "changes", "rules_sha256",
        })
        self.assertEqual(transaction["request"]["save_id"], _SAVE_ID)
        self.assertNotEqual(
            transaction["request"]["before_sha256"],
            transaction["request"]["after_sha256"],
        )
        self.assertEqual(
            [set(row) for row in transaction["request"]["changes"]],
            [{"field", "from", "to", "expires"}] * 2,
        )
        self.assertNotIn("provider", transaction)
        self.assertNotIn("values", transaction["request"])

        unrelated = deepcopy(provider)
        unrelated.update({"sign": "changed", "heroes": [123], "other": {"x": 1}})
        same_digest_tx = _transaction(unrelated)
        self.assertEqual(
            transaction["request"]["before_sha256"],
            same_digest_tx["request"]["before_sha256"],
        )
        self.assertEqual(
            transaction["request"]["after_sha256"],
            same_digest_tx["request"]["after_sha256"],
        )

        altered_right = deepcopy(provider)
        altered_right["icon_list"][1]["obtain_time"] = _NOW - 101
        changed_digest_tx = _transaction(altered_right)
        self.assertNotEqual(
            transaction["request"]["before_sha256"],
            changed_digest_tx["request"]["before_sha256"],
        )

        extra_row_field = deepcopy(provider)
        extra_row_field["icon_list"][0]["native_extension"] = {"variant": 1}
        extra_row_tx = _transaction(extra_row_field)
        self.assertNotEqual(
            transaction["request"]["before_sha256"],
            extra_row_tx["request"]["before_sha256"],
        )

        for bad_save_id in (
            "123e4567-e89b-12d3-a456-426614174000",
            _SAVE_ID.upper(),
            "fixture",
        ):
            with self.subTest(save_id=bad_save_id), self.assertRaises(ValueError):
                expiry.make_transaction(provider, _NOW, bad_save_id)

    def test_preview_recomputes_state_and_refuses_stale_or_cross_save_intents(self):
        provider = _provider()
        transaction = _transaction(provider)
        owner = h08_profile.Projector({32009: provider})
        own = {"marker": [1]}
        values = _values(provider)
        before_owner = deepcopy(owner.__dict__)
        before_own = deepcopy(own)
        before_values = deepcopy(values)

        forged = deepcopy(transaction)
        forged["request"]["changes"][0]["to"] = 123456
        expiry.validate_intent(forged)  # structurally valid, but not trusted
        for bad_tx, live_values in (
            (forged, values),
            (transaction, _values(provider, "123e4567-e89b-42d3-a456-426614174001")),
        ):
            with self.subTest(tx=bad_tx, live=live_values[-78]), self.assertRaises(ValueError):
                expiry.preview(owner, bad_tx, own, live_values)
            self.assertEqual(owner.__dict__, before_owner)
            self.assertEqual(own, before_own)
        self.assertEqual(values, before_values)

        for invalid_context in (
            {"version": True, "save_id": _SAVE_ID},
            {"version": 1, "save_id": _SAVE_ID, "extra": 1},
            {"version": 1, "save_id": _SAVE_ID.upper()},
        ):
            bad_values = _values(provider)
            bad_values[-78] = invalid_context
            with self.subTest(context=invalid_context), self.assertRaises(ValueError):
                expiry.preview(owner, transaction, own, bad_values)
            self.assertEqual(owner.__dict__, before_owner)

        renewed = deepcopy(provider)
        renewed["icon_list"][0]["lasted_time"] = _NOW + 1
        renewed["icon_frame_list"][0]["lasted_time"] = _NOW + 1
        stale_values = _values(renewed)
        stale_owner = h08_profile.Projector({32009: renewed})
        with self.assertRaisesRegex(ValueError, "stale-no-expired-choice"):
            expiry.preview(stale_owner, transaction, own, stale_values)

        still_expired_but_changed = deepcopy(provider)
        still_expired_but_changed["icon_list"][0]["lasted_time"] = _NOW - 1
        stale_values = _values(still_expired_but_changed)
        stale_owner = h08_profile.Projector({32009: still_expired_but_changed})
        with self.assertRaisesRegex(ValueError, "stale-state"):
            expiry.preview(stale_owner, transaction, own, stale_values)

    def test_preview_uses_live_values_when_original_projector_has_no_provider(self):
        provider = _provider()
        transaction = _transaction(provider)
        projector = h08_profile.Projector({})
        values = _values(provider)
        own = {"sentinel": 1}
        next_projector, shared_own, costs, refunds = expiry.preview(
            projector, transaction, own, values, shared=True,
        )
        self.assertIs(shared_own, own)
        self.assertEqual(next_projector._provider["icon"], 2110841)
        self.assertEqual(costs, {})
        self.assertEqual(refunds, {})
        self.assertIsNone(projector._provider)
        self.assertEqual(values[32009], provider)

    def test_preview_uses_projector_current_provider_before_values_fallback(self):
        provider = _provider()
        transaction = _transaction(provider)
        projector = h08_profile.Projector({32009: provider})
        values = _values({"icon": 9}, _SAVE_ID)
        candidate, _own, _costs, _refunds = expiry.preview(
            projector, transaction, {}, values,
        )
        self.assertEqual(candidate._provider["icon"], 2110841)
        self.assertEqual(candidate._provider["icon_frame"], 2001)
        self.assertEqual(candidate._provider["icon_list"], provider["icon_list"])

    def test_preview_hash_and_intent_tampering_reject_without_mutation(self):
        provider = _provider()
        owner = h08_profile.Projector({32009: provider})
        own = {"history": [3]}
        values = _values(provider)
        baselines = (deepcopy(owner.__dict__), deepcopy(own), deepcopy(values))
        base = _transaction(provider)
        variants = []
        for key, value in (
            ("before_sha256", "0" * 64),
            ("after_sha256", "1" * 64),
            ("rules_sha256", "0" * 64),
        ):
            bad = deepcopy(base)
            bad["request"][key] = value
            variants.append(bad)
        bad = deepcopy(base)
        bad["request"]["changes"][0]["expires"] = _NOW + 1
        variants.append(bad)
        bad = deepcopy(base)
        bad["target_id"] = True
        variants.append(bad)
        bad = deepcopy(base)
        bad["request"]["extra"] = 7
        variants.append(bad)

        for bad in variants:
            with self.subTest(tx=bad), self.assertRaises(ValueError):
                expiry.preview(owner, bad, own, values)
            self.assertEqual(owner.__dict__, baselines[0])
            self.assertEqual(own, baselines[1])
            self.assertEqual(values, baselines[2])

    def test_preview_returns_detached_projector_and_copies_owner_unless_shared(self):
        provider = _provider()
        transaction = _transaction(provider)
        projector = h08_profile.Projector({32009: provider})
        own = {"values": [1]}
        values = _values(provider)
        next_projector, next_own, costs, refunds = expiry.preview(
            projector, transaction, own, values,
        )
        self.assertIsNot(next_projector, projector)
        self.assertIsNot(next_projector._provider, projector._provider)
        self.assertIsNot(next_own, own)
        self.assertEqual(projector._provider["icon"], 2200008)
        self.assertEqual(projector._response, {"result": 0})
        self.assertEqual(costs, {})
        self.assertEqual(refunds, {})

        _next, shared_own, _costs, _refunds = expiry.preview(
            projector, transaction, own, values, shared=True,
        )
        self.assertIs(shared_own, own)

    def test_apply_updates_only_selection_and_is_atomic_on_reject(self):
        provider = _provider()
        transaction = _transaction(provider)
        projector = h08_profile.Projector({32009: provider})
        own = {"data": [1]}
        values = _values(provider)
        balances = {"currency": [1]}
        sources = {"sources": [2]}
        before_own = deepcopy(own)
        before_values = deepcopy(values)
        before_balances = deepcopy(balances)
        before_sources = deepcopy(sources)
        before_provider = deepcopy(projector._provider)

        self.assertEqual(
            expiry.apply(projector, transaction, own, values, balances, sources), [],
        )
        expected = deepcopy(before_provider)
        expected["icon"] = 2110841
        expected["icon_frame"] = 2001
        self.assertEqual(projector._provider, expected)
        self.assertEqual(projector._response, {"result": 0})
        self.assertEqual(own, before_own)
        self.assertEqual(values, before_values)
        self.assertEqual(balances, before_balances)
        self.assertEqual(sources, before_sources)

        failing_projector = h08_profile.Projector({32009: provider})
        failing_baseline = deepcopy(failing_projector.__dict__)
        forged = deepcopy(transaction)
        forged["request"]["after_sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            expiry.apply(failing_projector, forged, own, values, balances, sources)
        self.assertEqual(failing_projector.__dict__, failing_baseline)
        self.assertEqual(own, before_own)
        self.assertEqual(values, before_values)
        self.assertEqual(balances, before_balances)
        self.assertEqual(sources, before_sources)

    def test_transaction_validator_rejects_bad_fields_types_order_and_hashes(self):
        base = _transaction()
        variants = []
        for field, value in (
            ("kind", "other"),
            ("timestamp", True),
            ("timestamp", 0x1_0000_0000),
        ):
            bad = deepcopy(base)
            bad[field] = value
            variants.append(bad)
        request_bad_values = (
            ("save_id", "123e4567-e89b-12d3-a456-426614174000"),
            ("before_sha256", "A" * 64),
            ("after_sha256", "bad"),
            ("rules_sha256", True),
            ("changes", []),
        )
        for field, value in request_bad_values:
            bad = deepcopy(base)
            bad["request"][field] = value
            variants.append(bad)
        for malformed_change in (
            {"field": "unknown", "from": 9, "to": 8, "expires": _NOW},
            {"field": "icon", "from": True, "to": 8, "expires": _NOW},
            {"field": "icon", "from": 9, "to": True, "expires": _NOW},
            {"field": "icon", "from": 9, "to": 8, "expires": True},
            {"field": "icon", "from": 9, "to": 8, "expires": _NOW + 1},
            {"field": "icon", "from": 9, "to": 8, "expires": _NOW, "extra": 1},
        ):
            bad = deepcopy(base)
            bad["request"]["changes"] = [malformed_change]
            variants.append(bad)
        bad = deepcopy(base)
        bad["request"]["changes"].reverse()
        variants.append(bad)

        for bad in variants:
            with self.subTest(tx=bad), self.assertRaises(ValueError):
                expiry.validate_intent(bad)


if __name__ == "__main__":
    unittest.main()
