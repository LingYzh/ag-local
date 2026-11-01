from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h07_settings_store as settings_store
from tests.network.test_h07_continuous_rewards_store import (
    _ALLOWED_ARCHIVE_TEXTS,
    _ALLOWED_DAILY_REWARDS,
    _ALLOWED_MAIL_IDS,
    _ALLOWED_MONTH_CARD_REWARDS,
    _ALLOWED_RELATION_GROUPS,
    _ALLOWED_SEVEN_DAY_REWARDS,
    _ALLOWED_SKINS,
    _ALLOWED_STORIES,
    _ALLOWED_TRUST_HEROES,
    _ALLOWED_TRUST_MOODS,
    _BINDING,
    _v4_state,
    _v5_state,
    _v6_state,
)
from tests.network.test_h07_settings_store import (
    _legacy_state,
    _v2_state,
    _v3_state,
)


_ALLOWED_ROLE_TARGETS = {
    "favor_gift": {10},
    "trust_gift": {10},
    "trust_upgrade": {10},
}
_ALLOWED_ROLE_ITEM_IDS = {90, 91}


def _store_options(**overrides):
    options = {
        "binding": _BINDING,
        "allowed_skins": _ALLOWED_SKINS,
        "allowed_scenes": {1},
        "allowed_bgm": {2},
        "allowed_archive_texts": _ALLOWED_ARCHIVE_TEXTS,
        "allowed_mail_ids": _ALLOWED_MAIL_IDS,
        "allowed_stories": _ALLOWED_STORIES,
        "allowed_trust_heroes": _ALLOWED_TRUST_HEROES,
        "allowed_trust_moods": _ALLOWED_TRUST_MOODS,
        "allowed_relation_groups": _ALLOWED_RELATION_GROUPS,
        "enable_daily_sign": True,
        "allowed_daily_sign_reward_ids": _ALLOWED_DAILY_REWARDS,
        "enable_continuous_rewards": True,
        "allowed_seven_day_reward_ids": _ALLOWED_SEVEN_DAY_REWARDS,
        "allowed_month_card_reward_ids": _ALLOWED_MONTH_CARD_REWARDS,
        "enable_role_transactions": True,
        "allowed_role_targets": _ALLOWED_ROLE_TARGETS,
        "allowed_role_item_ids": _ALLOWED_ROLE_ITEM_IDS,
    }
    options.update(overrides)
    return options


def _v7_state(**updates):
    state = _v6_state(format_version=7)
    state["role_transactions"] = []
    state.update(updates)
    return state


def _favor_gift(*, timestamp=100, target_id=10, items=None):
    return {
        "kind": "favor_gift",
        "target_id": target_id,
        "items": [{"id": 90, "num": 2}] if items is None else items,
        "timestamp": timestamp,
    }


def _trust_upgrade(*, timestamp=100, target_id=10, items=None):
    return {
        "kind": "trust_upgrade",
        "target_id": target_id,
        "items": [] if items is None else items,
        "timestamp": timestamp,
    }


def _fixed_shop_purchase(*, timestamp=100, items=None, target_id=11):
    return {
        "kind": "fixed_shop_purchase",
        "target_id": target_id,
        "items": [
            {"id": 11000001, "num": 2},
            {"id": 11000038, "num": 1},
        ] if items is None else items,
        "timestamp": timestamp,
    }


class H07RoleTransactionStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="h07-role-transactions-")
        self.directory = Path(self.temp.name)
        self.path = self.directory / "settings.json"

    def tearDown(self):
        self.temp.cleanup()

    def _open(self, path=None, **overrides):
        return settings_store.SettingsStore(
            self.path if path is None else path,
            **_store_options(**overrides),
        )

    def _write_state(self, state, path=None):
        target = self.path if path is None else Path(path)
        target.write_bytes(settings_store._serialize(state))

    def _assert_error(self, code, operation):
        with self.assertRaises(settings_store.SettingsStoreError) as caught:
            operation()
        self.assertEqual(caught.exception.code, code)

    def test_one_key_growth_keeps_typed_fields_and_old_intents_on_reopen(self):
        options = {
            "allowed_role_targets": {**_ALLOWED_ROLE_TARGETS, "hero_one_key": {1012}},
            "allowed_role_item_ids": _ALLOWED_ROLE_ITEM_IDS | {40104},
        }
        store = self._open(**options)
        store.commit_role_transaction(_favor_gift(), expected_revision=0)
        intent = {"kind": "hero_one_key", "target_id": 1012, "timestamp": 101,
                  "level": 40, "break_list": [1, 0], "items": [{"id": 40104, "num": 5}]}
        store.commit_role_transaction(intent, expected_revision=1)
        expected = dict(intent, break_list=[0, 1])
        self.assertEqual(store.snapshot()["role_transactions"], [_favor_gift(), expected])
        self.assertEqual(store.snapshot()["revision"], 2)
        before = self.path.read_bytes()
        store.close()
        reopened = self._open(**options)
        self.assertEqual(reopened.snapshot()["role_transactions"], [_favor_gift(), expected])
        self.assertEqual(self.path.read_bytes(), before)
        reopened.close()

    def test_one_key_growth_invalid_or_missing_typed_fields_never_write(self):
        store = self._open(
            allowed_role_targets={"hero_one_key": {1012}}, allowed_role_item_ids={40104},
        )
        intent = {"kind": "hero_one_key", "target_id": 1012, "timestamp": 100,
                  "level": 30, "break_list": [0], "items": [{"id": 40104, "num": 3}]}
        cases = [dict(intent, level=True), dict(intent, level=0), dict(intent, level=101),
                 dict(intent, break_list=[True]), dict(intent, break_list=[0, 0]),
                 dict(intent, extra=1), dict(intent, items=[])]
        for field in ("level", "break_list"):
            candidate = dict(intent)
            del candidate[field]
            cases.append(candidate)
        before = self.path.read_bytes()
        for candidate in cases:
            with self.subTest(candidate=candidate):
                with self.assertRaises(settings_store.SettingsStoreError):
                    store.commit_role_transaction(candidate, expected_revision=0)
                self.assertEqual(store.snapshot()["revision"], 0)
                self.assertEqual(self.path.read_bytes(), before)
        store.close()

    def test_one_key_metadata_does_not_relax_other_intent_shapes(self):
        store = self._open()
        before = self.path.read_bytes()
        for extra in ({"level": 30}, {"break_list": [0]}):
            with self.assertRaises(settings_store.SettingsStoreError):
                store.commit_role_transaction(dict(_favor_gift(), **extra), expected_revision=0)
            self.assertEqual(self.path.read_bytes(), before)
        store.close()

    def test_v6_migrates_to_v7_preserving_fields_and_revision_then_reopens(self):
        previous = _v6_state()
        self._write_state(previous)

        store = self._open()
        expected = dict(previous)
        expected["format_version"] = 7
        expected["role_transactions"] = []
        self.assertEqual(store.snapshot(), expected)
        self.assertEqual(store.snapshot()["revision"], previous["revision"])
        self.assertEqual(json.loads(self.path.read_bytes()), expected)
        store.close()

        reopened = self._open()
        self.assertEqual(reopened.snapshot(), expected)
        reopened.close()

    def test_v4_and_v5_migrate_through_continuous_state_to_v7(self):
        previous_v4 = _v4_state()
        self._write_state(previous_v4)
        store_v4 = self._open()
        expected_v4 = dict(previous_v4)
        expected_v4.update(
            {
                "format_version": 7,
                "daily_sign_claims": [],
                "seven_day_sign_claims": [],
                "monthly_card_claims": [],
                "role_transactions": [],
            }
        )
        self.assertEqual(store_v4.snapshot(), expected_v4)
        store_v4.close()

        previous_v5 = _v5_state()
        self._write_state(previous_v5)
        store_v5 = self._open()
        expected_v5 = dict(previous_v5)
        expected_v5.update(
            {
                "format_version": 7,
                "seven_day_sign_claims": [],
                "monthly_card_claims": [],
                "role_transactions": [],
            }
        )
        self.assertEqual(store_v5.snapshot(), expected_v5)
        store_v5.close()

    def test_v1_to_v3_migrate_through_v6_to_v7(self):
        legacy_states = (
            _legacy_state(binding=_BINDING, revision=5),
            _v2_state(binding=_BINDING, revision=5),
            _v3_state(binding=_BINDING, revision=5),
        )
        for index, legacy_state in enumerate(legacy_states, start=1):
            path = self.directory / f"legacy-v{index}.json"
            self._write_state(legacy_state, path=path)
            with self.subTest(version=index):
                store = self._open(path)
                migrated = store.snapshot()
                self.assertEqual(migrated["format_version"], 7)
                self.assertEqual(migrated["revision"], 5)
                self.assertEqual(migrated["daily_sign_claims"], [])
                self.assertEqual(migrated["seven_day_sign_claims"], [])
                self.assertEqual(migrated["monthly_card_claims"], [])
                self.assertEqual(migrated["role_transactions"], [])
                store.close()

    def test_role_transactions_require_daily_and_continuous_features(self):
        self._assert_error(
            "settings-store-role-transactions-invalid",
            lambda: self._open(
                enable_daily_sign=False,
                enable_continuous_rewards=False,
            ),
        )
        self._assert_error(
            "settings-store-role-transactions-invalid",
            lambda: self._open(enable_continuous_rewards=False),
        )

    def test_disabled_store_rejects_v7(self):
        self._write_state(_v7_state())
        self._assert_error(
            "settings-store-state-invalid",
            lambda: self._open(enable_role_transactions=False),
        )

    def test_three_transaction_kinds_allow_equal_timestamp_and_duplicate_payload(self):
        store = self._open()
        favor = _favor_gift()
        first = store.commit_role_transaction(favor, expected_revision=0)
        second = store.commit_role_transaction(favor, expected_revision=1)
        third = store.commit_role_transaction(
            {
                "kind": "trust_gift",
                "target_id": 10,
                "items": [{"id": 91, "num": 1}],
                "timestamp": 100,
            },
            expected_revision=2,
        )
        fourth = store.commit_role_transaction(
            _trust_upgrade(), expected_revision=3
        )

        self.assertEqual(first["revision"], 1)
        self.assertEqual(second["revision"], 2)
        self.assertEqual(third["revision"], 3)
        self.assertEqual(fourth["revision"], 4)
        self.assertEqual(
            fourth["role_transactions"], [favor, favor, third["role_transactions"][2], _trust_upgrade()]
        )
        store.close()

    def test_fixed_shop_batch_roundtrips_without_whitelisting_sku_as_inventory(self):
        targets = {**_ALLOWED_ROLE_TARGETS, "fixed_shop_purchase": {11}}
        options = {
            "allowed_role_targets": targets,
            "allowed_role_item_ids": _ALLOWED_ROLE_ITEM_IDS,
        }
        from v5_server.business.h07_station_shop import _PROVIDER_BY_ITEM
        self.assertFalse({11000001, 11000038} & set(_PROVIDER_BY_ITEM))
        store = self._open(**options)
        valid = _fixed_shop_purchase()
        committed = store.commit_role_transaction(valid, expected_revision=0)
        self.assertEqual(committed["revision"], 1)
        self.assertEqual(committed["role_transactions"], [valid])
        before = store.snapshot()
        self._assert_error(
            "settings-store-role-revision-conflict",
            lambda: store.commit_role_transaction(valid, expected_revision=0),
        )
        self.assertEqual(store.snapshot(), before)
        saved_bytes = self.path.read_bytes()
        store.close()
        reopened = self._open(**options)
        self.assertEqual(reopened.snapshot(), before)
        self.assertEqual(self.path.read_bytes(), saved_bytes)
        reopened.close()

    def test_fixed_shop_shape_is_strict_and_does_not_relax_generic_item_whitelist(self):
        store = self._open(
            allowed_role_targets={**_ALLOWED_ROLE_TARGETS, "fixed_shop_purchase": {11}},
            allowed_role_item_ids=_ALLOWED_ROLE_ITEM_IDS,
        )
        valid = _fixed_shop_purchase()
        before = self.path.read_bytes()
        invalid = (
            {**valid, "target_id": 10},
            {**valid, "items": [{"id": 11000038, "num": 1}, {"id": 11000001, "num": 2}]},
            {**valid, "items": [{"id": 11000001, "num": 2}, {"id": 11000001, "num": 1}]},
            {**valid, "items": [{"id": 11000050, "num": 1}]},
            {**valid, "items": [{"id": 11000001, "num": True}]},
            {**valid, "items": [{"id": 11000001, "num": 1000}]},
            {**valid, "items": [{"id": 11000001, "num": 1, "extra": 1}]},
            {**valid, "timestamp": True},
            {**valid, "extra": 1},
        )
        for candidate in invalid:
            with self.subTest(candidate=candidate):
                with self.assertRaises(settings_store.SettingsStoreError):
                    store.commit_role_transaction(candidate, expected_revision=0)
                self.assertEqual(store.snapshot()["revision"], 0)
                self.assertEqual(store.snapshot()["role_transactions"], [])
                self.assertEqual(self.path.read_bytes(), before)
        store.close()

    def test_invalid_transaction_shape_ownership_counts_and_types_are_rejected(self):
        store = self._open()
        invalid_transactions = (
            (
                {**_favor_gift(), "extra": True},
                "settings-store-role-transaction-invalid",
            ),
            (
                _favor_gift(target_id=True),
                "settings-store-role-transaction-invalid",
            ),
            (
                _favor_gift(target_id=999),
                "settings-store-value-not-owned",
            ),
            (
                _favor_gift(items=[{"id": 999, "num": 1}]),
                "settings-store-value-not-owned",
            ),
            (
                _favor_gift(items=[{"id": 90, "num": True}]),
                "settings-store-role-transaction-invalid",
            ),
            (
                _favor_gift(items=[{"id": 90, "num": 1, "extra": 0}]),
                "settings-store-role-transaction-invalid",
            ),
            (
                _favor_gift(items=[{"id": 90, "num": 1}, {"id": 90, "num": 2}]),
                "settings-store-role-transaction-invalid",
            ),
            (
                _favor_gift(items=[{"id": 90, "num": 1}] * 33),
                "settings-store-role-transaction-invalid",
            ),
            (
                _favor_gift(timestamp=False),
                "settings-store-role-transaction-invalid",
            ),
            (
                _favor_gift(items=[]),
                "settings-store-role-transaction-invalid",
            ),
            (
                _trust_upgrade(items=[{"id": 90, "num": 1}]),
                "settings-store-role-transaction-invalid",
            ),
        )
        for transaction, expected_code in invalid_transactions:
            with self.subTest(transaction=transaction):
                self._assert_error(
                    expected_code,
                    lambda transaction=transaction: store.commit_role_transaction(
                        transaction, expected_revision=0
                    ),
                )
                self.assertEqual(store.snapshot()["revision"], 0)
                self.assertEqual(store.snapshot()["role_transactions"], [])

        store.commit_role_transaction(_favor_gift(timestamp=200), expected_revision=0)
        self._assert_error(
            "settings-store-role-transaction-invalid",
            lambda: store.commit_role_transaction(
                _trust_upgrade(timestamp=199), expected_revision=1
            ),
        )
        self.assertEqual(store.snapshot()["revision"], 1)
        store.close()

    def test_v7_persisted_ledger_validation_rejects_bad_shapes_and_bounds(self):
        cases = (
            ([{"kind": "favor_gift"}], "settings-store-state-invalid"),
            (
                [{**_favor_gift(), "extra": 1}],
                "settings-store-state-invalid",
            ),
            (
                [_favor_gift(target_id=999)],
                "settings-store-value-not-owned",
            ),
            (
                [_favor_gift(items=[{"id": 999, "num": 1}])],
                "settings-store-value-not-owned",
            ),
            (
                [_favor_gift(items=[{"id": 90, "num": False}])],
                "settings-store-state-invalid",
            ),
            (
                [_favor_gift(items=[{"id": 90, "num": 1, "extra": 2}])],
                "settings-store-state-invalid",
            ),
            (
                [_favor_gift(items=[{"id": 90, "num": 1}] * 33)],
                "settings-store-state-invalid",
            ),
            (
                [
                    _favor_gift(timestamp=200),
                    _trust_upgrade(timestamp=199),
                ],
                "settings-store-state-invalid",
            ),
            (
                [_trust_upgrade(timestamp=100) for _ in range(1025)],
                "settings-store-state-invalid",
            ),
        )
        for index, (transactions, expected_code) in enumerate(cases):
            path = self.directory / f"invalid-{index}.json"
            self._write_state(
                _v7_state(role_transactions=transactions), path=path
            )
            with self.subTest(index=index):
                self._assert_error(expected_code, lambda path=path: self._open(path))

    def test_expected_revision_and_ledger_limit_errors_do_not_mutate_state(self):
        store = self._open()
        original = store.snapshot()
        self._assert_error(
            "settings-store-role-revision-conflict",
            lambda: store.commit_role_transaction(
                _favor_gift(), expected_revision=1
            ),
        )
        self.assertEqual(store.snapshot(), original)
        store.close()

        full_path = self.directory / "full.json"
        full_state = _v7_state(
            role_transactions=[_trust_upgrade(timestamp=100) for _ in range(1024)]
        )
        self._write_state(full_state, path=full_path)
        full_store = self._open(full_path)
        full_before = full_store.snapshot()
        full_bytes = full_path.read_bytes()
        self._assert_error(
            "settings-store-role-ledger-limit",
            lambda: full_store.commit_role_transaction(
                _trust_upgrade(timestamp=100), expected_revision=12
            ),
        )
        self.assertEqual(full_store.snapshot(), full_before)
        self.assertEqual(full_path.read_bytes(), full_bytes)
        full_store.close()

    def test_external_cas_and_write_failure_leave_memory_unchanged(self):
        store = self._open()
        before = store.snapshot()
        external = dict(before)
        external["bgm"] = 2
        external_bytes = settings_store._serialize(external)
        self.path.write_bytes(external_bytes)
        self._assert_error(
            "settings-store-external-change",
            lambda: store.commit_role_transaction(
                _favor_gift(), expected_revision=0
            ),
        )
        self.assertEqual(store.snapshot(), before)
        self.assertEqual(self.path.read_bytes(), external_bytes)
        store.close()

        failure_path = self.directory / "write-failure.json"
        failing_store = self._open(failure_path)
        failure_before = failing_store.snapshot()
        failure_bytes = failure_path.read_bytes()
        with patch.object(settings_store.os, "replace", side_effect=OSError("failure")):
            self._assert_error(
                "settings-store-io-error",
                lambda: failing_store.commit_role_transaction(
                    _favor_gift(), expected_revision=0
                ),
            )
        self.assertEqual(failing_store.snapshot(), failure_before)
        self.assertEqual(failure_path.read_bytes(), failure_bytes)
        self.assertEqual(
            sorted(item.name for item in self.directory.glob(".h07-settings-*.tmp")),
            [],
        )
        failing_store.close()

    def test_v7_keeps_existing_settings_and_daily_continuous_claims_working(self):
        store = self._open()
        self.assertEqual(store.snapshot()["format_version"], 7)

        store.commit_skin(10, 100)
        store.commit_archive_texts(20, [1])
        store.commit_mail_read(30)
        store.commit_story_completions([40])
        daily_state, daily_added = store.commit_daily_sign(
            "2026-10-18", 60, 2, expected_revision=4
        )
        seven_day_state, seven_day_added = store.commit_seven_day_sign(
            "2026-10-18", 700, 70, 3, expected_revision=5
        )
        monthly_state, monthly_added = store.commit_monthly_card_sign(
            "2026-10-18", 80, 1, expected_revision=6
        )

        self.assertTrue(daily_added)
        self.assertTrue(seven_day_added)
        self.assertTrue(monthly_added)
        self.assertEqual(monthly_state["revision"], 7)
        self.assertEqual(monthly_state["skins"], {"10": 100})
        self.assertEqual(monthly_state["archive_text_reads"], {"20": [1]})
        self.assertEqual(monthly_state["mail_reads"], [30])
        self.assertEqual(monthly_state["story_completions"], [40])
        self.assertEqual(len(daily_state["daily_sign_claims"]), 1)
        self.assertEqual(len(seven_day_state["seven_day_sign_claims"]), 1)
        self.assertEqual(len(monthly_state["monthly_card_claims"]), 1)
        self.assertEqual(monthly_state["role_transactions"], [])
        store.close()


if __name__ == "__main__":
    unittest.main()
