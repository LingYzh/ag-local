from __future__ import annotations

from datetime import date, timedelta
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


_BINDING = {
    "session_config_sha256": "1" * 64,
    "seed_sha256": "2" * 64,
    "content_config_sha256": "3" * 64,
}
_ALLOWED_SKINS = {10: {100}}
_ALLOWED_ARCHIVE_TEXTS = {20: {1}}
_ALLOWED_MAIL_IDS = {30}
_ALLOWED_STORIES = {40}
_ALLOWED_TRUST_HEROES = {10}
_ALLOWED_TRUST_MOODS = {1}
_ALLOWED_RELATION_GROUPS = {50: {1}}
_ALLOWED_DAILY_REWARDS = {60}
_ALLOWED_SEVEN_DAY_REWARDS = {70}
_ALLOWED_MONTH_CARD_REWARDS = {80}


def _v4_state(**updates):
    state = {
        "format_version": 4,
        "binding": dict(_BINDING),
        "revision": 12,
        "skins": {"10": 100},
        "battle_skins": {"10": 0},
        "poster": 10,
        "scene": 1,
        "bgm": 2,
        "archive_text_reads": {"20": [1]},
        "favorite_overrides": {"10": True},
        "mail_reads": [30],
        "mail_collection": {
            "30": {"collected": True, "collect_date": 20261018}
        },
        "story_completions": [40],
        "trust_unlocks": {"10": 1},
        "relation_unlocks": {"50": [1]},
    }
    state.update(updates)
    return state


def _v5_state(**updates):
    state = _v4_state(format_version=5)
    state["daily_sign_claims"] = [
        {"day": "2026-10-17", "reward_id": 60, "reward_num": 2}
    ]
    state.update(updates)
    return state


def _v6_state(**updates):
    state = _v5_state(format_version=6)
    state["seven_day_sign_claims"] = []
    state["monthly_card_claims"] = []
    state.update(updates)
    return state


class H07ContinuousRewardsStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="h07-continuous-rewards-")
        self.directory = Path(self.temp.name)
        self.path = self.directory / "settings.json"

    def tearDown(self):
        self.temp.cleanup()

    def _open(self, path=None, **overrides):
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
            "enable_daily_sign": False,
            "allowed_daily_sign_reward_ids": _ALLOWED_DAILY_REWARDS,
            "enable_continuous_rewards": False,
            "allowed_seven_day_reward_ids": _ALLOWED_SEVEN_DAY_REWARDS,
            "allowed_month_card_reward_ids": _ALLOWED_MONTH_CARD_REWARDS,
        }
        options.update(overrides)
        return settings_store.SettingsStore(self.path if path is None else path, **options)

    def _write_state(self, state):
        self.path.write_bytes(settings_store._serialize(state))

    def _assert_error(self, expected_code, operation):
        with self.assertRaises(settings_store.SettingsStoreError) as caught:
            operation()
        self.assertEqual(caught.exception.code, expected_code)

    def test_v5_to_v6_migration_preserves_everything_and_keeps_revision(self):
        previous = _v5_state()
        self._write_state(previous)

        store = self._open(
            enable_daily_sign=True,
            enable_continuous_rewards=True,
        )
        expected = dict(previous)
        expected["format_version"] = 6
        expected["seven_day_sign_claims"] = []
        expected["monthly_card_claims"] = []
        self.assertEqual(store.snapshot(), expected)
        self.assertEqual(store.snapshot()["revision"], previous["revision"])
        self.assertEqual(json.loads(self.path.read_bytes()), expected)
        store.close()

    def test_migration_replace_failure_leaves_v5_bytes_unchanged(self):
        previous = _v5_state()
        original = settings_store._serialize(previous)
        self.path.write_bytes(original)

        with patch.object(settings_store.os, "replace", side_effect=OSError("failure")):
            self._assert_error(
                "settings-store-io-error",
                lambda: self._open(
                    enable_daily_sign=True,
                    enable_continuous_rewards=True,
                ),
            )
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(
            sorted(item.name for item in self.directory.iterdir()),
            ["settings.json", "settings.json.lock"],
        )

    def test_opt_out_keeps_v4_and_v5_behavior(self):
        fresh = self._open()
        self.assertEqual(fresh.snapshot()["format_version"], 4)
        self.assertNotIn("seven_day_sign_claims", fresh.snapshot())
        fresh.close()

        previous = _v5_state()
        original = settings_store._serialize(previous)
        self.path.write_bytes(original)
        daily_store = self._open(
            enable_daily_sign=True,
            allowed_daily_sign_reward_ids=_ALLOWED_DAILY_REWARDS,
        )
        self.assertEqual(daily_store.snapshot(), previous)
        self.assertEqual(self.path.read_bytes(), original)
        daily_store.close()

    def test_opening_v6_requires_continuous_rewards_opt_in(self):
        self._write_state(_v6_state())
        self._assert_error(
            "settings-store-state-invalid",
            lambda: self._open(enable_daily_sign=True),
        )

    def test_continuous_reward_configuration_is_strict(self):
        cases = (
            ({"enable_continuous_rewards": 1}, "settings-store-continuous-rewards-invalid"),
            ({"enable_continuous_rewards": True}, "settings-store-continuous-rewards-invalid"),
            (
                {
                    "enable_daily_sign": True,
                    "enable_continuous_rewards": True,
                    "allowed_seven_day_reward_ids": {True},
                },
                "settings-store-ownership-invalid",
            ),
            (
                {
                    "enable_daily_sign": True,
                    "enable_continuous_rewards": True,
                    "allowed_month_card_reward_ids": {0},
                },
                "settings-store-ownership-invalid",
            ),
            (
                {
                    "enable_daily_sign": True,
                    "enable_continuous_rewards": True,
                    "allowed_month_card_reward_ids": [80],
                },
                "settings-store-ownership-invalid",
            ),
        )
        for options, expected_code in cases:
            with self.subTest(options=options):
                self._assert_error(
                    expected_code,
                    lambda options=options: self._open(**options),
                )

    def test_claims_are_sorted_idempotent_and_cas_protected(self):
        store = self._open(
            enable_daily_sign=True,
            enable_continuous_rewards=True,
            allowed_daily_sign_reward_ids=_ALLOWED_DAILY_REWARDS,
        )
        first, added = store.commit_seven_day_sign(
            "2026-10-20", 700, 70, 3, expected_revision=0
        )
        self.assertTrue(added)
        self.assertEqual(first["revision"], 1)

        earlier, added = store.commit_seven_day_sign(
            "2026-10-18", 700, 70, 3, expected_revision=1
        )
        self.assertTrue(added)
        self.assertEqual(earlier["revision"], 2)
        self.assertEqual(
            [claim["day"] for claim in earlier["seven_day_sign_claims"]],
            ["2026-10-18", "2026-10-20"],
        )

        duplicate, added = store.commit_seven_day_sign(
            "2026-10-18", 700, 70, 3, expected_revision=2
        )
        self.assertFalse(added)
        self.assertEqual(duplicate, earlier)
        self._assert_error(
            "settings-store-value-conflict",
            lambda: store.commit_seven_day_sign(
                "2026-10-18", 701, 70, 3, expected_revision=2
            ),
        )
        self._assert_error(
            "settings-store-value-conflict",
            lambda: store.commit_monthly_card_sign(
                "2026-10-19", 80, 1, expected_revision=1
            ),
        )
        self._assert_error(
            "settings-store-revision-invalid",
            lambda: store.commit_monthly_card_sign(
                "2026-10-19", 80, 1, expected_revision=True
            ),
        )

        monthly, added = store.commit_monthly_card_sign(
            "2026-10-19", 80, 1, expected_revision=2
        )
        self.assertTrue(added)
        self.assertEqual(monthly["revision"], 3)
        repeated, added = store.commit_monthly_card_sign(
            "2026-10-19", 80, 1, expected_revision=3
        )
        self.assertFalse(added)
        self.assertEqual(repeated, monthly)
        store.close()

    def test_claims_persist_across_reopen_and_v5_claim_remains(self):
        previous = _v5_state()
        self._write_state(previous)
        options = {
            "enable_daily_sign": True,
            "enable_continuous_rewards": True,
        }
        store = self._open(**options)
        first, added = store.commit_seven_day_sign("2026-10-18", 700, 70, 3)
        self.assertTrue(added)
        daily, added = store.commit_daily_sign("2026-10-20", 60, 4)
        self.assertTrue(added)
        self.assertEqual(daily["format_version"], 6)
        second, added = store.commit_monthly_card_sign("2026-10-19", 80, 1)
        self.assertTrue(added)
        store.close()

        reopened = self._open(**options)
        self.assertEqual(reopened.snapshot(), second)
        expected_daily_claims = [
            *previous["daily_sign_claims"],
            {"day": "2026-10-20", "reward_id": 60, "reward_num": 4},
        ]
        self.assertEqual(
            reopened.snapshot()["daily_sign_claims"],
            expected_daily_claims,
        )
        self.assertEqual(reopened.snapshot()["seven_day_sign_claims"], first["seven_day_sign_claims"])
        reopened.close()

    def test_invalid_claim_values_and_disabled_calls_fail_without_mutation(self):
        old_store = self._open(enable_daily_sign=True)
        self._assert_error(
            "settings-store-continuous-rewards-disabled",
            lambda: old_store.commit_seven_day_sign("2026-10-18", 700, 70, 1),
        )
        old_store.close()

        store = self._open(
            enable_daily_sign=True,
            enable_continuous_rewards=True,
        )
        before = store.snapshot()
        before_bytes = self.path.read_bytes()
        invalid = (
            lambda: store.commit_seven_day_sign("2026-02-30", 700, 70, 1),
            lambda: store.commit_seven_day_sign("2026-10-18", True, 70, 1),
            lambda: store.commit_seven_day_sign("2026-10-18", 0, 70, 1),
            lambda: store.commit_seven_day_sign("2026-10-18", 700, True, 1),
            lambda: store.commit_seven_day_sign("2026-10-18", 700, 70, 0),
            lambda: store.commit_seven_day_sign("2026-10-18", 700, 70, 0x100000000),
            lambda: store.commit_monthly_card_sign("2026-10-18", 80, True),
        )
        for operation in invalid:
            with self.subTest(operation=operation):
                self._assert_error("settings-store-continuous-rewards-invalid", operation)
                self.assertEqual(store.snapshot(), before)
                self.assertEqual(self.path.read_bytes(), before_bytes)
        self._assert_error(
            "settings-store-value-not-owned",
            lambda: store.commit_seven_day_sign("2026-10-18", 700, 999, 1),
        )
        self._assert_error(
            "settings-store-value-not-owned",
            lambda: store.commit_monthly_card_sign("2026-10-18", 999, 1),
        )
        self.assertEqual(store.snapshot(), before)
        store.close()

    def test_v6_tampering_is_rejected(self):
        valid_seven_day = {
            "day": "2026-10-18",
            "activity_id": 700,
            "reward_id": 70,
            "reward_num": 1,
        }
        valid_monthly = {"day": "2026-10-18", "reward_id": 80, "reward_num": 1}
        cases = (
            (
                _v6_state(seven_day_sign_claims=[valid_seven_day, valid_seven_day]),
                "settings-store-state-invalid",
            ),
            (
                _v6_state(
                    seven_day_sign_claims=[
                        dict(valid_seven_day, day="2026-10-20"),
                        dict(valid_seven_day, day="2026-10-18"),
                    ]
                ),
                "settings-store-state-invalid",
            ),
            (
                _v6_state(seven_day_sign_claims=[dict(valid_seven_day, activity_id=True)]),
                "settings-store-state-invalid",
            ),
            (
                _v6_state(seven_day_sign_claims=[dict(valid_seven_day, reward_num=0)]),
                "settings-store-state-invalid",
            ),
            (
                _v6_state(seven_day_sign_claims=[dict(valid_seven_day, reward_id=999)]),
                "settings-store-value-not-owned",
            ),
            (
                _v6_state(monthly_card_claims=[dict(valid_monthly, day="2026-2-01")]),
                "settings-store-state-invalid",
            ),
            (
                _v6_state(monthly_card_claims=[dict(valid_monthly, reward_num=True)]),
                "settings-store-state-invalid",
            ),
            (
                _v6_state(monthly_card_claims=[dict(valid_monthly, activity_id=700)]),
                "settings-store-state-invalid",
            ),
        )
        for state, expected_code in cases:
            with self.subTest(state=state):
                self._write_state(state)
                original = self.path.read_bytes()
                self._assert_error(
                    expected_code,
                    lambda: self._open(
                        enable_daily_sign=True,
                        enable_continuous_rewards=True,
                    ),
                )
                self.assertEqual(self.path.read_bytes(), original)

    def test_claim_lists_are_bounded_on_load_and_commit(self):
        start = date(2000, 1, 1)
        full_claims = [
            {
                "day": (start + timedelta(days=index)).isoformat(),
                "activity_id": 700,
                "reward_id": 70,
                "reward_num": 1,
            }
            for index in range(settings_store._MAX_CONTINUOUS_REWARD_CLAIMS)
        ]
        state = _v6_state(seven_day_sign_claims=full_claims)
        self._write_state(state)
        store = self._open(
            enable_daily_sign=True,
            enable_continuous_rewards=True,
        )
        before = store.snapshot()
        self._assert_error(
            "settings-store-continuous-rewards-full",
            lambda: store.commit_seven_day_sign("2002-01-01", 700, 70, 1),
        )
        self.assertEqual(store.snapshot(), before)
        store.close()

        over_limit = _v6_state(
            seven_day_sign_claims=[
                {
                    "day": (start + timedelta(days=index)).isoformat(),
                    "activity_id": 700,
                    "reward_id": 70,
                    "reward_num": 1,
                }
                for index in range(settings_store._MAX_CONTINUOUS_REWARD_CLAIMS + 1)
            ]
        )
        self._write_state(over_limit)
        self._assert_error(
            "settings-store-state-invalid",
            lambda: self._open(
                enable_daily_sign=True,
                enable_continuous_rewards=True,
            ),
        )


if __name__ == "__main__":
    unittest.main()
