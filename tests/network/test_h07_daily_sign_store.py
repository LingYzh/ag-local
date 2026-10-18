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


_BINDING = {
    "session_config_sha256": "1" * 64,
    "seed_sha256": "2" * 64,
    "content_config_sha256": "3" * 64,
}
_ALLOWED_SKINS = {10: {1, 2}}
_ALLOWED_DAILY_SIGN_REWARDS = {700, 701}


def _open(path, *, enable_daily_sign=False, reward_ids=None):
    return settings_store.SettingsStore(
        path,
        binding=_BINDING,
        allowed_skins=_ALLOWED_SKINS,
        allowed_scenes={3},
        allowed_bgm={4},
        enable_daily_sign=enable_daily_sign,
        allowed_daily_sign_reward_ids=reward_ids,
    )


def _v4_state(**updates):
    state = {
        "format_version": 4,
        "binding": dict(_BINDING),
        "revision": 0,
        "skins": {},
        "battle_skins": {},
        "poster": None,
        "scene": None,
        "bgm": None,
        "archive_text_reads": {},
        "favorite_overrides": {},
        "mail_reads": [],
        "mail_collection": {},
        "story_completions": [],
        "trust_unlocks": {},
        "relation_unlocks": {},
    }
    state.update(updates)
    return state


def _v2_state(**updates):
    state = {
        "format_version": 2,
        "binding": dict(_BINDING),
        "revision": 0,
        "skins": {},
        "battle_skins": {},
        "poster": None,
        "scene": None,
        "bgm": None,
        "archive_text_reads": {},
    }
    state.update(updates)
    return state


def _v3_state(**updates):
    state = {
        **_v2_state(),
        "format_version": 3,
        "favorite_overrides": {},
        "mail_reads": [],
        "mail_collection": {},
    }
    state.update(updates)
    return state


def _v5_state(claims=None, **updates):
    state = _v4_state(**updates)
    state["format_version"] = 5
    state["daily_sign_claims"] = [] if claims is None else claims
    return state


def _write_json(path: Path, state: dict) -> None:
    path.write_text(json.dumps(state, sort_keys=True), encoding="utf-8")


class H07DailySignStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="h07-daily-sign-")
        self.directory = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_default_store_remains_v4_and_rejects_v5(self):
        path = self.directory / "settings.json"
        store = _open(path)
        state = store.snapshot()
        self.assertEqual(state["format_version"], 4)
        self.assertNotIn("daily_sign_claims", state)
        with self.assertRaises(settings_store.SettingsStoreError) as caught:
            store.commit_daily_sign("2026-10-18", 700, 1)
        self.assertEqual(caught.exception.code, "settings-store-daily-sign-disabled")
        store.close()

        _write_json(path, _v5_state())
        with self.assertRaises(settings_store.SettingsStoreError) as caught:
            _open(path)
        self.assertEqual(caught.exception.code, "settings-store-state-invalid")

    def test_opted_in_store_migrates_v1_through_v4_to_v5(self):
        legacy_states = {
            1: {
                "format_version": 1,
                "binding": dict(_BINDING),
                "revision": 8,
                "skins": {"10": 1},
                "scene": 3,
                "bgm": 4,
            },
            2: _v2_state(revision=8, skins={"10": 1}, scene=3, bgm=4),
            3: _v3_state(revision=8, skins={"10": 1}, scene=3, bgm=4),
            4: _v4_state(revision=8, skins={"10": 1}, scene=3, bgm=4),
        }
        for version, legacy in legacy_states.items():
            with self.subTest(version=version):
                path = self.directory / f"settings-v{version}.json"
                _write_json(path, legacy)
                store = _open(
                    path,
                    enable_daily_sign=True,
                    reward_ids=_ALLOWED_DAILY_SIGN_REWARDS,
                )
                state = store.snapshot()
                self.assertEqual(state["format_version"], 5)
                self.assertEqual(state["binding"], _BINDING)
                self.assertEqual(state["revision"], 8)
                self.assertEqual(state["skins"], {"10": 1})
                self.assertEqual(state["scene"], 3)
                self.assertEqual(state["bgm"], 4)
                self.assertEqual(state["daily_sign_claims"], [])
                self.assertEqual(json.loads(path.read_text(encoding="utf-8")), state)
                store.close()

    def test_v4_migration_replace_failure_keeps_original_file(self):
        path = self.directory / "settings-v4.json"
        _write_json(path, _v4_state(revision=9, skins={"10": 1}))
        original_bytes = path.read_bytes()
        with patch.object(settings_store.os, "replace", side_effect=OSError("failed")):
            with self.assertRaises(settings_store.SettingsStoreError) as caught:
                _open(
                    path,
                    enable_daily_sign=True,
                    reward_ids=_ALLOWED_DAILY_SIGN_REWARDS,
                )
        self.assertEqual(caught.exception.code, "settings-store-io-error")
        self.assertEqual(path.read_bytes(), original_bytes)

    def test_out_of_order_claim_calls_remain_chronologically_sorted(self):
        path = self.directory / "settings.json"
        store = _open(
            path,
            enable_daily_sign=True,
            reward_ids=_ALLOWED_DAILY_SIGN_REWARDS,
        )
        store.commit_daily_sign("2026-10-19", 701, 1)
        updated, added = store.commit_daily_sign("2026-10-18", 700, 1)
        self.assertTrue(added)
        self.assertEqual(
            [claim["day"] for claim in updated["daily_sign_claims"]],
            ["2026-10-18", "2026-10-19"],
        )
        store.close()

    def test_new_opted_in_store_and_claim_roundtrip(self):
        path = self.directory / "settings.json"
        store = _open(
            path,
            enable_daily_sign=True,
            reward_ids=_ALLOWED_DAILY_SIGN_REWARDS,
        )
        self.assertEqual(store.snapshot()["format_version"], 5)
        updated, added = store.commit_daily_sign("2026-10-18", 700, 2)
        self.assertTrue(added)
        self.assertEqual(updated["revision"], 1)
        self.assertEqual(
            updated["daily_sign_claims"],
            [{"day": "2026-10-18", "reward_id": 700, "reward_num": 2}],
        )
        store.close()

        reopened = _open(
            path,
            enable_daily_sign=True,
            reward_ids=_ALLOWED_DAILY_SIGN_REWARDS,
        )
        self.assertEqual(reopened.snapshot(), updated)
        reopened.close()

    def test_same_day_duplicate_is_idempotent_and_conflicts_fail_closed(self):
        path = self.directory / "settings.json"
        store = _open(
            path,
            enable_daily_sign=True,
            reward_ids=_ALLOWED_DAILY_SIGN_REWARDS,
        )
        first, added = store.commit_daily_sign("2026-10-18", 700, 2)
        self.assertTrue(added)
        before_bytes = path.read_bytes()
        duplicate, added = store.commit_daily_sign("2026-10-18", 700, 2)
        self.assertFalse(added)
        self.assertEqual(duplicate, first)
        self.assertEqual(duplicate["revision"], first["revision"])
        self.assertEqual(path.read_bytes(), before_bytes)

        for reward_id, reward_num in ((701, 2), (700, 3)):
            with self.subTest(reward_id=reward_id, reward_num=reward_num):
                with self.assertRaises(settings_store.SettingsStoreError) as caught:
                    store.commit_daily_sign("2026-10-18", reward_id, reward_num)
                self.assertEqual(caught.exception.code, "settings-store-value-conflict")
                self.assertEqual(store.snapshot(), first)
                self.assertEqual(path.read_bytes(), before_bytes)
        store.close()

    def test_expected_revision_rejects_stale_claim_without_write(self):
        path = self.directory / "settings.json"
        store = _open(
            path,
            enable_daily_sign=True,
            reward_ids=_ALLOWED_DAILY_SIGN_REWARDS,
        )
        first, added = store.commit_daily_sign("2026-10-18", 700, 1)
        self.assertTrue(added)
        before_bytes = path.read_bytes()

        with self.assertRaises(settings_store.SettingsStoreError) as caught:
            store.commit_daily_sign(
                "2026-10-18", 700, 1, expected_revision=first["revision"] - 1
            )
        self.assertEqual(caught.exception.code, "settings-store-value-conflict")
        self.assertEqual(store.snapshot(), first)
        self.assertEqual(path.read_bytes(), before_bytes)

        for invalid_revision in (True, -1, 0x1_0000_0000_0000_0000):
            with self.subTest(expected_revision=invalid_revision):
                with self.assertRaises(settings_store.SettingsStoreError) as caught:
                    store.commit_daily_sign(
                        "2026-10-19", 701, 1, expected_revision=invalid_revision
                    )
                self.assertEqual(caught.exception.code, "settings-store-revision-invalid")
                self.assertEqual(store.snapshot(), first)
                self.assertEqual(path.read_bytes(), before_bytes)

        updated, added = store.commit_daily_sign(
            "2026-10-19", 701, 1, expected_revision=first["revision"]
        )
        self.assertTrue(added)
        self.assertEqual(updated["revision"], first["revision"] + 1)
        store.close()

    def test_invalid_inputs_and_foreign_reward_do_not_change_state(self):
        path = self.directory / "settings.json"
        store = _open(
            path,
            enable_daily_sign=True,
            reward_ids=_ALLOWED_DAILY_SIGN_REWARDS,
        )
        before_state = store.snapshot()
        before_bytes = path.read_bytes()
        invalid_calls = (
            ("2026-2-01", 700, 1, "settings-store-daily-sign-invalid"),
            ("2026-02-30", 700, 1, "settings-store-daily-sign-invalid"),
            ("2026-10-18", 700, 0, "settings-store-daily-sign-invalid"),
            ("2026-10-18", 999, 1, "settings-store-value-not-owned"),
        )
        for day, reward_id, reward_num, expected_code in invalid_calls:
            with self.subTest(day=day, reward_id=reward_id, reward_num=reward_num):
                with self.assertRaises(settings_store.SettingsStoreError) as caught:
                    store.commit_daily_sign(day, reward_id, reward_num)
                self.assertEqual(caught.exception.code, expected_code)
                self.assertEqual(store.snapshot(), before_state)
                self.assertEqual(path.read_bytes(), before_bytes)
        store.close()

    def test_v5_rejects_malformed_injected_unsorted_and_foreign_claims(self):
        invalid_claim_sets = (
            ([{"day": "2026-2-01", "reward_id": 700, "reward_num": 1}], "settings-store-state-invalid"),
            ([{"day": "2026-10-18", "reward_id": 700, "reward_num": 1, "grant": True}], "settings-store-state-invalid"),
            ([{"day": "2026-10-18", "reward_id": 999, "reward_num": 1}], "settings-store-value-not-owned"),
            (
                [
                    {"day": "2026-10-19", "reward_id": 700, "reward_num": 1},
                    {"day": "2026-10-18", "reward_id": 701, "reward_num": 1},
                ],
                "settings-store-state-invalid",
            ),
        )
        for index, (claims, expected_code) in enumerate(invalid_claim_sets):
            with self.subTest(index=index):
                path = self.directory / f"invalid-{index}.json"
                _write_json(path, _v5_state(claims=claims))
                with self.assertRaises(settings_store.SettingsStoreError) as caught:
                    _open(
                        path,
                        enable_daily_sign=True,
                        reward_ids=_ALLOWED_DAILY_SIGN_REWARDS,
                    )
                self.assertEqual(caught.exception.code, expected_code)

    def test_claim_commit_uses_existing_compare_and_swap_guard(self):
        path = self.directory / "settings.json"
        store = _open(
            path,
            enable_daily_sign=True,
            reward_ids=_ALLOWED_DAILY_SIGN_REWARDS,
        )
        external_state = store.snapshot()
        external_state["scene"] = 3
        _write_json(path, external_state)

        with self.assertRaises(settings_store.SettingsStoreError) as caught:
            store.commit_daily_sign("2026-10-18", 700, 1)
        self.assertEqual(caught.exception.code, "settings-store-external-change")
        self.assertEqual(store.snapshot()["daily_sign_claims"], [])
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), external_state)
        store.close()


if __name__ == "__main__":
    unittest.main()
