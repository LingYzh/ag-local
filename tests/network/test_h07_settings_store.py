from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import subprocess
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
_ALLOWED_SKINS = {100: {10, 11}, 101: {20}}
_ALLOWED_SCENES = {3, 4}
_ALLOWED_BGM = {7, 8}
_ALLOWED_ARCHIVE_TEXTS = {50: {1, 2, 3}, 51: {2, 5}}
_ALLOWED_MAIL_IDS = {1000, 1001, 0xFFFFFFFFFFFFFFFF}
_INITIAL_MAIL_READS = {1000}
_INITIAL_FAVORITES = {101}
_ALLOWED_STORIES = {200, 201, 202}
_ALLOWED_TRUST_HEROES = {100, 101}
_ALLOWED_TRUST_MOODS = {1, 2, 3}
_ALLOWED_RELATION_GROUPS = {500: {1, 2}, 501: {2, 3}}
_DEFAULT = object()


def _open(path, *, binding=None, allowed_skins=None, allowed_scenes=None,
          allowed_bgm=None, allowed_archive_texts=_DEFAULT,
          allowed_mail_ids=_DEFAULT, initial_mail_reads=None,
          initial_favorites=None, allowed_stories=_DEFAULT,
          allowed_trust_heroes=_DEFAULT, allowed_trust_moods=_DEFAULT,
          allowed_relation_groups=_DEFAULT):
    # The test helper opts into a nonempty immutable baseline; the public
    # constructor itself defaults each new baseline to empty.
    return settings_store.SettingsStore(
        path,
        binding=_BINDING if binding is None else binding,
        allowed_skins=_ALLOWED_SKINS if allowed_skins is None else allowed_skins,
        allowed_scenes=_ALLOWED_SCENES if allowed_scenes is None else allowed_scenes,
        allowed_bgm=_ALLOWED_BGM if allowed_bgm is None else allowed_bgm,
        allowed_archive_texts=(
            _ALLOWED_ARCHIVE_TEXTS
            if allowed_archive_texts is _DEFAULT
            else allowed_archive_texts
        ),
        allowed_mail_ids=(
            _ALLOWED_MAIL_IDS if allowed_mail_ids is _DEFAULT else allowed_mail_ids
        ),
        initial_mail_reads=(
            _INITIAL_MAIL_READS if initial_mail_reads is None else initial_mail_reads
        ),
        initial_favorites=(
            _INITIAL_FAVORITES if initial_favorites is None else initial_favorites
        ),
        allowed_stories=(
            _ALLOWED_STORIES if allowed_stories is _DEFAULT else allowed_stories
        ),
        allowed_trust_heroes=(
            _ALLOWED_TRUST_HEROES
            if allowed_trust_heroes is _DEFAULT else allowed_trust_heroes
        ),
        allowed_trust_moods=(
            _ALLOWED_TRUST_MOODS
            if allowed_trust_moods is _DEFAULT else allowed_trust_moods
        ),
        allowed_relation_groups=(
            _ALLOWED_RELATION_GROUPS
            if allowed_relation_groups is _DEFAULT else allowed_relation_groups
        ),
    )


def _state(binding=None, **updates):
    state = {
        "format_version": 4,
        "binding": dict(_BINDING if binding is None else binding),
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


def _v2_state(binding=None, **updates):
    state = {
        "format_version": 2,
        "binding": dict(_BINDING if binding is None else binding),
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


def _v3_state(binding=None, **updates):
    state = {
        "format_version": 3,
        "binding": dict(_BINDING if binding is None else binding),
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
    }
    state.update(updates)
    return state


def _legacy_state(binding=None, **updates):
    state = {
        "format_version": 1,
        "binding": dict(_BINDING if binding is None else binding),
        "revision": 0,
        "skins": {},
        "scene": None,
        "bgm": None,
    }
    state.update(updates)
    return state


class H07SettingsStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="h07-settings-")
        self.directory = Path(self.temp.name)
        self.path = self.directory / "settings.json"

    def tearDown(self):
        self.temp.cleanup()

    def test_roundtrip_reopen_and_deep_snapshot(self):
        store = _open(self.path)
        initial = store.snapshot()
        self.assertEqual(
            initial,
            {
                "format_version": 4,
                "binding": _BINDING,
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
            },
        )
        initial["binding"]["seed_sha256"] = "changed"
        initial["skins"]["100"] = 11
        self.assertEqual(store.snapshot()["binding"], _BINDING)
        self.assertEqual(store.snapshot()["skins"], {})

        store.commit_skin(100, 0)
        store.commit_skin(101, 20)
        store.commit_scene(4)
        store.commit_bgm(8)
        expected = {
            "format_version": 4,
            "binding": _BINDING,
            "revision": 4,
            "skins": {"100": 0, "101": 20},
            "battle_skins": {"100": 0, "101": 20},
            "poster": None,
            "scene": 4,
            "bgm": 8,
            "archive_text_reads": {},
            "favorite_overrides": {},
            "mail_reads": [],
            "mail_collection": {},
            "story_completions": [],
            "trust_unlocks": {},
            "relation_unlocks": {},
        }
        self.assertEqual(store.snapshot(), expected)
        store.close()

        reopened = _open(self.path)
        self.assertEqual(reopened.snapshot(), expected)
        reopened.close()

    def test_repeated_home_selection_does_not_write_or_advance_revision(self):
        store = _open(self.path)
        try:
            store.commit_scene(4)
            baseline = store.commit_bgm(8)
            saved_bytes = self.path.read_bytes()
            with patch.object(store, '_atomic_write', side_effect=AssertionError('redundant write')):
                for _ in range(25):
                    self.assertEqual(store.commit_scene(4), baseline)
                    self.assertEqual(store.commit_bgm(8), baseline)
            self.assertEqual(self.path.read_bytes(), saved_bytes)
            self.assertEqual(store.snapshot()['revision'], 2)
            changed = store.commit_scene(3)
            self.assertEqual(changed['revision'], 3)
        finally:
            store.close()

    def test_close_releases_single_writer_lock(self):
        store = _open(self.path)
        with self.assertRaises(settings_store.SettingsStoreError) as caught:
            _open(self.path)
        self.assertEqual(caught.exception.code, "settings-store-locked")
        store.close()
        reopened = _open(self.path)
        reopened.close()

    def test_os_lock_blocks_another_process(self):
        store = _open(self.path)
        module_path = str(Path(settings_store.__file__).resolve())
        child_code = (
            "import importlib.util,sys; "
            "spec=importlib.util.spec_from_file_location('store',sys.argv[2]); "
            "m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m); "
            "binding={'session_config_sha256':'1'*64,'seed_sha256':'2'*64,"
            "'content_config_sha256':'3'*64}; "
            "try_: None"
        )
        # Keep the child program simple and independent of this test module's imports.
        child_code = child_code.replace(
            "try_: None",
            "\ntry:\n m.SettingsStore(sys.argv[1],binding=binding,"
            "allowed_skins={100:{10,11},101:{20}},allowed_scenes={3,4},"
            "allowed_bgm={7,8})\n print('acquired')\n"
            "except m.SettingsStoreError as e:\n print(e.code)",
        )
        try:
            result = subprocess.run(
                [sys.executable, "-I", "-B", "-c", child_code, str(self.path), module_path],
                check=False,
                capture_output=True,
                text=True,
                timeout=20,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), "settings-store-locked")
        finally:
            store.close()

    def test_process_restart_persists_scene_and_bgm_and_releases_lock(self):
        module_path = str(Path(settings_store.__file__).resolve())
        writer_code = r'''
import importlib.util, os, sys
sys.path.insert(0, sys.argv[3])
spec = importlib.util.spec_from_file_location("store", sys.argv[2])
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
binding = {
    "session_config_sha256": "1" * 64,
    "seed_sha256": "2" * 64,
    "content_config_sha256": "3" * 64,
}
store = m.SettingsStore(
    sys.argv[1], binding=binding, allowed_skins={100: {10, 11}, 101: {20}},
    allowed_scenes={3, 4}, allowed_bgm={7, 8},
    allowed_archive_texts={50: {1, 2, 3}, 51: {2, 5}},
    allowed_mail_ids={1000, 1001, 0xFFFFFFFFFFFFFFFF},
    initial_mail_reads={1000}, initial_favorites={101},
    allowed_stories={200, 201, 202}, allowed_trust_heroes={100, 101},
    allowed_trust_moods={1, 2, 3}, allowed_relation_groups={500: {1, 2}, 501: {2, 3}}
)
store.commit_scene(4)
store.commit_bgm(8)
store.commit_archive_texts(50, [2])
store.commit_favorite(100, True)
store.commit_mail_read(1001)
store.commit_mail_collection(1001, True, 123456)
store.commit_story_completions([200, 201])
store.commit_trust_unlock(100, 2)
store.commit_relation_unlock(500, 1)
os._exit(0)
'''
        writer = subprocess.run(
            [sys.executable, "-I", "-B", "-c", writer_code, str(self.path), module_path,
             str(Path(module_path).parents[2])],
            check=False,
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(writer.returncode, 0, writer.stderr)

        reader_code = r'''
import importlib.util, json, sys
sys.path.insert(0, sys.argv[3])
spec = importlib.util.spec_from_file_location("store", sys.argv[2])
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
binding = {
    "session_config_sha256": "1" * 64,
    "seed_sha256": "2" * 64,
    "content_config_sha256": "3" * 64,
}
store = m.SettingsStore(
    sys.argv[1], binding=binding, allowed_skins={100: {10, 11}, 101: {20}},
    allowed_scenes={3, 4}, allowed_bgm={7, 8},
    allowed_archive_texts={50: {1, 2, 3}, 51: {2, 5}},
    allowed_mail_ids={1000, 1001, 0xFFFFFFFFFFFFFFFF},
    initial_mail_reads={1000}, initial_favorites={101},
    allowed_stories={200, 201, 202}, allowed_trust_heroes={100, 101},
    allowed_trust_moods={1, 2, 3}, allowed_relation_groups={500: {1, 2}, 501: {2, 3}}
)
print(json.dumps(store.snapshot(), sort_keys=True))
store.close()
'''
        reader = subprocess.run(
            [sys.executable, "-I", "-B", "-c", reader_code, str(self.path), module_path,
             str(Path(module_path).parents[2])],
            check=False,
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(reader.returncode, 0, reader.stderr)
        self.assertEqual(
            json.loads(reader.stdout),
            {
                "format_version": 4,
                "binding": _BINDING,
                "revision": 9,
                "skins": {},
                "battle_skins": {},
                "poster": None,
                "scene": 4,
                "bgm": 8,
                "archive_text_reads": {"50": [2]},
                "favorite_overrides": {"100": True},
                "mail_reads": [1001],
                "mail_collection": {"1001": {"collected": True, "collect_date": 123456}},
                "story_completions": [200, 201],
                "trust_unlocks": {"100": 2},
                "relation_unlocks": {"500": [1]},
            },
        )

    def test_display_skin_link_and_independent_battle_skin(self):
        store = _open(self.path)
        store.commit_battle_skin(100, 11)
        self.assertEqual(store.snapshot()["skins"], {})
        self.assertEqual(store.snapshot()["battle_skins"], {"100": 11})

        store.commit_skin(100, 10)
        state = store.snapshot()
        self.assertEqual(state["skins"], {"100": 10})
        self.assertEqual(state["battle_skins"], {"100": 10})
        self.assertEqual(state["revision"], 2)
        store.close()

    def test_poster_requires_owned_hero(self):
        store = _open(self.path)
        store.commit_poster(101)
        self.assertEqual(store.snapshot()["poster"], 101)
        before_state = store.snapshot()
        before_bytes = self.path.read_bytes()
        with self.assertRaises(settings_store.SettingsStoreError) as caught:
            store.commit_poster(999)
        self.assertEqual(caught.exception.code, "settings-store-value-not-owned")
        self.assertEqual(store.snapshot(), before_state)
        self.assertEqual(self.path.read_bytes(), before_bytes)
        store.close()

    def test_archive_reads_merge_idempotently_and_roundtrip(self):
        store = _open(self.path)
        store.commit_archive_texts(50, [3, 1])
        self.assertEqual(store.snapshot()["archive_text_reads"], {"50": [1, 3]})
        before = store.snapshot()
        before_bytes = self.path.read_bytes()
        with patch.object(settings_store.os, "replace") as replace:
            repeated = store.commit_archive_texts(50, [1])
            replace.assert_not_called()
        self.assertEqual(repeated, before)
        self.assertEqual(self.path.read_bytes(), before_bytes)

        merged = store.commit_archive_texts(50, [2])
        self.assertEqual(merged["archive_text_reads"], {"50": [1, 2, 3]})
        self.assertEqual(merged["revision"], before["revision"] + 1)
        store.close()

        reopened = _open(self.path)
        self.assertEqual(reopened.snapshot(), merged)
        reopened.close()

    def test_archive_text_allowlist_defaults_to_empty(self):
        store = _open(self.path, allowed_archive_texts=None)
        self.assertEqual(store.snapshot()["archive_text_reads"], {})
        with self.assertRaises(settings_store.SettingsStoreError) as caught:
            store.commit_archive_texts(50, [1])
        self.assertEqual(caught.exception.code, "settings-store-value-not-owned")
        store.close()

    def test_favorite_overrides_respect_baseline_and_are_idempotent(self):
        store = _open(self.path)
        initial = store.snapshot()
        before_bytes = self.path.read_bytes()
        with patch.object(settings_store.os, "replace") as replace:
            unchanged = store.commit_favorite(101, True)
            replace.assert_not_called()
        self.assertEqual(unchanged, initial)
        self.assertEqual(self.path.read_bytes(), before_bytes)

        first = store.commit_favorite(100, True)
        self.assertEqual(first["favorite_overrides"], {"100": True})
        self.assertEqual(first["revision"], initial["revision"] + 1)
        second = store.commit_favorite(100, False)
        self.assertEqual(second["favorite_overrides"], {})
        self.assertEqual(second["revision"], first["revision"] + 1)

        baseline_off = store.commit_favorite(101, False)
        self.assertEqual(baseline_off["favorite_overrides"], {"101": False})
        baseline_on = store.commit_favorite(101, True)
        self.assertEqual(baseline_on["favorite_overrides"], {})
        self.assertEqual(baseline_on["revision"], baseline_off["revision"] + 1)
        store.close()

    def test_mail_read_and_collection_state_semantics(self):
        store = _open(self.path)
        initial = store.snapshot()
        before_bytes = self.path.read_bytes()
        with patch.object(settings_store.os, "replace") as replace:
            unchanged = store.commit_mail_read(1000)
            replace.assert_not_called()
        self.assertEqual(unchanged, initial)
        self.assertEqual(self.path.read_bytes(), before_bytes)

        read = store.commit_mail_read(1001)
        self.assertEqual(read["mail_reads"], [1001])
        self.assertEqual(read["revision"], initial["revision"] + 1)
        self.assertEqual(store.commit_mail_read(1001), read)

        # Collection state remains separate from read state.
        collected = store.commit_mail_collection(1001, True, 123)
        self.assertEqual(collected["mail_reads"], [1001])
        self.assertEqual(collected["mail_collection"], {
            "1001": {"collected": True, "collect_date": 123}
        })
        repeated = store.commit_mail_collection(1001, True, 456)
        self.assertEqual(repeated, collected)
        cancelled = store.commit_mail_collection(1001, False, 0)
        self.assertEqual(cancelled["mail_collection"], {
            "1001": {"collected": False, "collect_date": 0}
        })
        false_repeat = store.commit_mail_collection(1001, False, 0)
        self.assertEqual(false_repeat, cancelled)
        store.close()

    def test_story_completions_merge_idempotently_and_reopen(self):
        store = _open(self.path)
        first = store.commit_story_completions([202, 200, 202])
        self.assertEqual(first["story_completions"], [200, 202])
        self.assertEqual(first["revision"], 1)
        raw = self.path.read_bytes()
        with patch.object(settings_store.os, "replace") as replace:
            repeated = store.commit_story_completions([200, 202])
            replace.assert_not_called()
        self.assertEqual(repeated, first)
        self.assertEqual(self.path.read_bytes(), raw)
        merged = store.commit_story_completions([201])
        self.assertEqual(merged["story_completions"], [200, 201, 202])
        self.assertEqual(merged["revision"], 2)
        store.close()
        reopened = _open(self.path)
        self.assertEqual(reopened.snapshot(), merged)
        reopened.close()

    def test_trust_unlock_is_first_write_idempotent_and_conflict_safe(self):
        store = _open(self.path)
        first = store.commit_trust_unlock(100, 2)
        self.assertEqual(first["trust_unlocks"], {"100": 2})
        raw = self.path.read_bytes()
        with patch.object(settings_store.os, "replace") as replace:
            repeated = store.commit_trust_unlock(100, 2)
            replace.assert_not_called()
        self.assertEqual(repeated, first)
        self.assertEqual(self.path.read_bytes(), raw)
        with self.assertRaises(settings_store.SettingsStoreError) as caught:
            store.commit_trust_unlock(100, 3)
        self.assertEqual(caught.exception.code, "settings-store-value-conflict")
        self.assertEqual(store.snapshot(), first)
        self.assertEqual(self.path.read_bytes(), raw)
        store.close()

    def test_relation_unlock_merges_sorted_groups_idempotently(self):
        store = _open(self.path)
        first = store.commit_relation_unlock(500, 2)
        self.assertEqual(first["relation_unlocks"], {"500": [2]})
        second = store.commit_relation_unlock(500, 1)
        self.assertEqual(second["relation_unlocks"], {"500": [1, 2]})
        raw = self.path.read_bytes()
        with patch.object(settings_store.os, "replace") as replace:
            repeated = store.commit_relation_unlock(500, 2)
            replace.assert_not_called()
        self.assertEqual(repeated, second)
        self.assertEqual(self.path.read_bytes(), raw)
        store.close()

    def test_v4_completion_arguments_reject_unowned_and_noncanonical_values(self):
        store = _open(self.path)
        before = store.snapshot()
        raw = self.path.read_bytes()
        invalid = (
            lambda: store.commit_story_completions((200,)),
            lambda: store.commit_story_completions([True]),
            lambda: store.commit_story_completions([0]),
            lambda: store.commit_story_completions([203]),
            lambda: store.commit_story_completions([0x100000000]),
            lambda: store.commit_trust_unlock(True, 1),
            lambda: store.commit_trust_unlock(999, 1),
            lambda: store.commit_trust_unlock(100, True),
            lambda: store.commit_trust_unlock(100, 4),
            lambda: store.commit_relation_unlock(True, 1),
            lambda: store.commit_relation_unlock(999, 1),
            lambda: store.commit_relation_unlock(500, True),
            lambda: store.commit_relation_unlock(500, 3),
        )
        for operation in invalid:
            with self.subTest(operation=operation):
                with self.assertRaises(settings_store.SettingsStoreError) as caught:
                    operation()
                self.assertEqual(caught.exception.code, "settings-store-value-not-owned")
                self.assertEqual(store.snapshot(), before)
                self.assertEqual(self.path.read_bytes(), raw)
        store.close()

    def test_v4_state_validation_rejects_bad_completion_records(self):
        cases = (
            (_state(story_completions=[True]), "settings-store-state-invalid"),
            (_state(story_completions=[0]), "settings-store-state-invalid"),
            (_state(story_completions=[202, 200]), "settings-store-state-invalid"),
            (_state(story_completions=[200, 200]), "settings-store-state-invalid"),
            (_state(story_completions=[203]), "settings-store-value-not-owned"),
            (_state(trust_unlocks={"0100": 1}), "settings-store-state-invalid"),
            (_state(trust_unlocks={"4294967296": 1}), "settings-store-state-invalid"),
            (_state(trust_unlocks={"100": True}), "settings-store-state-invalid"),
            (_state(trust_unlocks={"999": 1}), "settings-store-value-not-owned"),
            (_state(trust_unlocks={"100": 4}), "settings-store-value-not-owned"),
            (_state(relation_unlocks={"0500": [1]}), "settings-store-state-invalid"),
            (_state(relation_unlocks={"4294967296": [1]}), "settings-store-state-invalid"),
            (_state(relation_unlocks={"500": [2, 1]}), "settings-store-state-invalid"),
            (_state(relation_unlocks={"500": [1, 1]}), "settings-store-state-invalid"),
            (_state(relation_unlocks={"501": [1]}), "settings-store-value-not-owned"),
            (_state(relation_unlocks={"500": [3]}), "settings-store-value-not-owned"),
        )
        for malformed, expected_code in cases:
            with self.subTest(expected_code=expected_code):
                raw = json.dumps(malformed).encode("utf-8")
                self.path.write_bytes(raw)
                with self.assertRaises(settings_store.SettingsStoreError) as caught:
                    _open(self.path)
                self.assertEqual(caught.exception.code, expected_code)
                self.assertEqual(self.path.read_bytes(), raw)
                self.path.unlink()

    def test_v4_migration_write_failure_keeps_original(self):
        store = _open(self.path)
        store.close()
        original = _v3_state(
            revision=17,
            skins={"100": 10},
            battle_skins={"101": 20},
            poster=100,
            scene=4,
            bgm=8,
            archive_text_reads={"50": [2]},
            favorite_overrides={"100": True},
            mail_reads=[1001],
            mail_collection={"1000": {"collected": True, "collect_date": 123}},
        )
        raw = json.dumps(original).encode("utf-8")
        self.path.write_bytes(raw)
        with patch.object(settings_store.os, "replace", side_effect=OSError("failure")):
            with self.assertRaises(settings_store.SettingsStoreError) as caught:
                _open(self.path)
        self.assertEqual(caught.exception.code, "settings-store-io-error")
        self.assertEqual(self.path.read_bytes(), raw)

    def test_new_completion_write_failure_keeps_state_and_file(self):
        store = _open(self.path)
        before = store.snapshot()
        raw = self.path.read_bytes()
        with patch.object(settings_store.os, "replace", side_effect=OSError("failure")):
            with self.assertRaises(settings_store.SettingsStoreError) as caught:
                store.commit_story_completions([200])
        self.assertEqual(caught.exception.code, "settings-store-io-error")
        self.assertEqual(store.snapshot(), before)
        self.assertEqual(self.path.read_bytes(), raw)
        self.assertEqual(
            sorted(item.name for item in self.directory.iterdir()),
            ["settings.json", "settings.json.lock"],
        )
        store.close()

    def test_v2_migration_preserves_nondefault_state_and_adds_v4_fields(self):
        legacy = _v2_state(
            revision=13,
            skins={"100": 11},
            battle_skins={"101": 20},
            poster=100,
            scene=4,
            bgm=8,
            archive_text_reads={"50": [1, 3]},
        )
        self.path.write_text(json.dumps(legacy), encoding="utf-8")
        store = _open(self.path)
        expected = {
            **legacy,
            "format_version": 4,
            "favorite_overrides": {},
            "mail_reads": [],
            "mail_collection": {},
            "story_completions": [],
            "trust_unlocks": {},
            "relation_unlocks": {},
        }
        self.assertEqual(store.snapshot(), expected)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), expected)
        store.close()

    def test_v3_migration_preserves_all_fields_and_revision(self):
        legacy = _v3_state(
            revision=17,
            skins={"100": 10},
            battle_skins={"101": 20},
            poster=100,
            scene=4,
            bgm=8,
            archive_text_reads={"50": [2]},
            favorite_overrides={"100": True},
            mail_reads=[1001],
            mail_collection={"1000": {"collected": True, "collect_date": 123}},
        )
        self.path.write_text(json.dumps(legacy), encoding="utf-8")
        expected = {
            **legacy,
            "format_version": 4,
            "story_completions": [],
            "trust_unlocks": {},
            "relation_unlocks": {},
        }
        store = _open(self.path)
        self.assertEqual(store.snapshot(), expected)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), expected)
        store.close()

    def test_v3_unowned_value_is_not_migrated(self):
        legacy = _v3_state(revision=11, skins={"100": 99})
        raw = json.dumps(legacy).encode("utf-8")
        self.path.write_bytes(raw)
        with self.assertRaises(settings_store.SettingsStoreError) as caught:
            _open(self.path)
        self.assertEqual(caught.exception.code, "settings-store-value-not-owned")
        self.assertEqual(self.path.read_bytes(), raw)

    def test_v2_malformed_or_unowned_state_is_not_migrated(self):
        cases = (
            (_v2_state(battle_skins={"100": 99}), "settings-store-value-not-owned"),
            (_v2_state(archive_text_reads={"50": [5]}), "settings-store-value-not-owned"),
            (_v2_state(extra=True), "settings-store-state-invalid"),
        )
        for legacy, expected_code in cases:
            with self.subTest(expected_code=expected_code):
                raw = json.dumps(legacy).encode("utf-8")
                self.path.write_bytes(raw)
                with self.assertRaises(settings_store.SettingsStoreError) as caught:
                    _open(self.path)
                self.assertEqual(caught.exception.code, expected_code)
                self.assertEqual(self.path.read_bytes(), raw)
                self.path.unlink()

    def test_v2_binding_mismatch_and_migration_write_failure_keep_original(self):
        mismatch = _v2_state(binding=dict(_BINDING, seed_sha256="4" * 64))
        raw = json.dumps(mismatch).encode("utf-8")
        self.path.write_bytes(raw)
        with self.assertRaises(settings_store.SettingsStoreError) as caught:
            _open(self.path)
        self.assertEqual(caught.exception.code, "settings-store-binding-mismatch")
        self.assertEqual(self.path.read_bytes(), raw)
        self.path.unlink()

        legacy = _v2_state(revision=9, skins={"100": 11}, battle_skins={"101": 20})
        raw = json.dumps(legacy).encode("utf-8")
        self.path.write_bytes(raw)
        with patch.object(settings_store.os, "replace", side_effect=OSError("failure")):
            with self.assertRaises(settings_store.SettingsStoreError) as caught:
                _open(self.path)
        self.assertEqual(caught.exception.code, "settings-store-io-error")
        self.assertEqual(self.path.read_bytes(), raw)

    def test_old_constructor_defaults_new_baselines_to_empty(self):
        store = settings_store.SettingsStore(
            self.path,
            binding=_BINDING,
            allowed_skins=_ALLOWED_SKINS,
            allowed_scenes=_ALLOWED_SCENES,
            allowed_bgm=_ALLOWED_BGM,
        )
        self.assertEqual(store.commit_favorite(100, False)["favorite_overrides"], {})
        with self.assertRaises(settings_store.SettingsStoreError):
            store.commit_mail_read(1)
        with self.assertRaises(settings_store.SettingsStoreError):
            store.commit_story_completions([200])
        with self.assertRaises(settings_store.SettingsStoreError):
            store.commit_trust_unlock(100, 1)
        with self.assertRaises(settings_store.SettingsStoreError):
            store.commit_relation_unlock(500, 1)
        self.assertEqual(store.snapshot()["favorite_overrides"], {})
        store.close()

    def test_v4_state_validation_rejects_bad_favorite_and_mail_values(self):
        cases = (
            (_state(favorite_overrides={"0100": True}), "settings-store-state-invalid"),
            (_state(favorite_overrides={"100": 1}), "settings-store-state-invalid"),
            (_state(favorite_overrides={"999": True}), "settings-store-value-not-owned"),
            (_state(mail_reads=[True]), "settings-store-state-invalid"),
            (_state(mail_reads=[0]), "settings-store-state-invalid"),
            (_state(mail_reads=[0x10000000000000000]), "settings-store-state-invalid"),
            (_state(mail_reads=[1001, 1000]), "settings-store-state-invalid"),
            (_state(mail_reads=[1002]), "settings-store-value-not-owned"),
            (_state(mail_collection={"01001": {"collected": True, "collect_date": 1}}),
             "settings-store-state-invalid"),
            (_state(mail_collection={"1001": {"collected": 1, "collect_date": 1}}),
             "settings-store-state-invalid"),
            (_state(mail_collection={"1001": {"collected": True, "collect_date": 0}}),
             "settings-store-state-invalid"),
            (_state(mail_collection={"1001": {"collected": False, "collect_date": 1}}),
             "settings-store-state-invalid"),
            (_state(mail_collection={"18446744073709551616": {"collected": True, "collect_date": 1}}),
             "settings-store-state-invalid"),
            (_state(mail_collection={"1002": {"collected": True, "collect_date": 1}}),
             "settings-store-value-not-owned"),
        )
        for malformed, expected_code in cases:
            with self.subTest(expected_code=expected_code, state=malformed):
                self.path.write_text(json.dumps(malformed), encoding="utf-8")
                raw = self.path.read_bytes()
                with self.assertRaises(settings_store.SettingsStoreError) as caught:
                    _open(self.path)
                self.assertEqual(caught.exception.code, expected_code)
                self.assertEqual(self.path.read_bytes(), raw)
                self.path.unlink()

    def test_new_mail_and_favorite_arguments_are_strictly_validated(self):
        store = _open(self.path)
        before = store.snapshot()
        before_bytes = self.path.read_bytes()
        invalid = (
            lambda: store.commit_favorite(True, True),
            lambda: store.commit_favorite(999, True),
            lambda: store.commit_favorite(100, 1),
            lambda: store.commit_mail_read(True),
            lambda: store.commit_mail_read(0),
            lambda: store.commit_mail_read(1002),
            lambda: store.commit_mail_read(0x10000000000000000),
            lambda: store.commit_mail_collection(1001, True, 0),
            lambda: store.commit_mail_collection(1001, True, True),
            lambda: store.commit_mail_collection(1001, True, 0x100000000),
            lambda: store.commit_mail_collection(1001, False, 1),
            lambda: store.commit_mail_collection(1001, False, -1),
            lambda: store.commit_mail_collection(1002, True, 1),
            lambda: store.commit_mail_collection(True, True, 1),
        )
        for operation in invalid:
            with self.subTest(operation=operation):
                with self.assertRaises(settings_store.SettingsStoreError) as caught:
                    operation()
                self.assertEqual(caught.exception.code, "settings-store-value-not-owned")
                self.assertEqual(store.snapshot(), before)
                self.assertEqual(self.path.read_bytes(), before_bytes)
        store.close()

    def test_v1_migration_preserves_nondefault_state_and_links_skins(self):
        legacy = _legacy_state(
            revision=7,
            skins={"100": 11, "101": 0},
            scene=4,
            bgm=8,
        )
        self.path.write_text(json.dumps(legacy), encoding="utf-8")

        store = _open(self.path)
        expected = {
            "format_version": 4,
            "binding": _BINDING,
            "revision": 7,
            "skins": {"100": 11, "101": 0},
            "battle_skins": {"100": 11, "101": 0},
            "poster": None,
            "scene": 4,
            "bgm": 8,
            "archive_text_reads": {},
            "favorite_overrides": {},
            "mail_reads": [],
            "mail_collection": {},
            "story_completions": [],
            "trust_unlocks": {},
            "relation_unlocks": {},
        }
        self.assertEqual(store.snapshot(), expected)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), expected)
        store.close()

    def test_v1_binding_mismatch_is_rejected_without_migration(self):
        other_binding = dict(_BINDING, seed_sha256="4" * 64)
        legacy = _legacy_state(binding=other_binding, skins={"100": 11})
        raw = json.dumps(legacy).encode("utf-8")
        self.path.write_bytes(raw)
        with self.assertRaises(settings_store.SettingsStoreError) as caught:
            _open(self.path)
        self.assertEqual(caught.exception.code, "settings-store-binding-mismatch")
        self.assertEqual(self.path.read_bytes(), raw)

    def test_v1_malformed_or_unowned_state_is_not_migrated(self):
        cases = (
            (_legacy_state(skins={"100": 99}), "settings-store-value-not-owned"),
            (_legacy_state(extra=True), "settings-store-state-invalid"),
        )
        for legacy, expected_code in cases:
            with self.subTest(expected_code=expected_code):
                raw = json.dumps(legacy).encode("utf-8")
                self.path.write_bytes(raw)
                with self.assertRaises(settings_store.SettingsStoreError) as caught:
                    _open(self.path)
                self.assertEqual(caught.exception.code, expected_code)
                self.assertEqual(self.path.read_bytes(), raw)
                self.path.unlink()

    def test_v1_migration_replace_failure_keeps_legacy_file(self):
        legacy = _legacy_state(revision=3, skins={"100": 10}, scene=3, bgm=7)
        raw = json.dumps(legacy).encode("utf-8")
        self.path.write_bytes(raw)
        with patch.object(settings_store.os, "replace", side_effect=OSError("failure")):
            with self.assertRaises(settings_store.SettingsStoreError) as caught:
                _open(self.path)
        self.assertEqual(caught.exception.code, "settings-store-io-error")
        self.assertEqual(self.path.read_bytes(), raw)
        self.assertEqual(
            sorted(item.name for item in self.directory.iterdir()),
            ["settings.json", "settings.json.lock"],
        )
        reopened = _open(self.path)
        self.assertEqual(reopened.snapshot()["format_version"], 4)
        reopened.close()

    def test_invalid_arguments_and_unowned_values_fail_without_mutation(self):
        store = _open(self.path)
        before_bytes = self.path.read_bytes()
        before_state = store.snapshot()
        invalid_commits = (
            lambda: store.commit_skin(True, 10),
            lambda: store.commit_skin(100, True),
            lambda: store.commit_skin(999, 10),
            lambda: store.commit_skin(100, 99),
            lambda: store.commit_battle_skin(True, 10),
            lambda: store.commit_battle_skin(100, 99),
            lambda: store.commit_poster(True),
            lambda: store.commit_poster(999),
            lambda: store.commit_scene(True),
            lambda: store.commit_scene(999),
            lambda: store.commit_bgm(False),
            lambda: store.commit_bgm(999),
            lambda: store.commit_archive_texts(999, [1]),
            lambda: store.commit_archive_texts(True, [1]),
            lambda: store.commit_archive_texts(50, []),
            lambda: store.commit_archive_texts(50, (1,)),
            lambda: store.commit_archive_texts(50, [1, 1]),
            lambda: store.commit_archive_texts(50, [True]),
            lambda: store.commit_archive_texts(50, [6]),
            lambda: store.commit_archive_texts(50, [4]),
        )
        for commit in invalid_commits:
            with self.subTest(commit=commit):
                with self.assertRaises(settings_store.SettingsStoreError) as caught:
                    commit()
                self.assertEqual(caught.exception.code, "settings-store-value-not-owned")
                self.assertEqual(store.snapshot(), before_state)
                self.assertEqual(self.path.read_bytes(), before_bytes)
        store.close()

    def test_invalid_constructor_binding_and_ownership(self):
        bad_bindings = (
            {},
            dict(_BINDING, extra="4" * 64),
            dict(_BINDING, seed_sha256="A" * 64),
            dict(_BINDING, seed_sha256=True),
        )
        for binding in bad_bindings:
            with self.subTest(binding=binding):
                with self.assertRaises(settings_store.SettingsStoreError) as caught:
                    _open(self.path, binding=binding)
                self.assertEqual(caught.exception.code, "settings-store-binding-invalid")

        invalid_ownership = (
            ("allowed_skins", {True: {10}}),
            ("allowed_skins", {100: {True}}),
            ("allowed_scenes", {True}),
            ("allowed_bgm", {True}),
            ("allowed_archive_texts", {True: {1}}),
            ("allowed_archive_texts", {50: {True}}),
            ("allowed_archive_texts", {0: {1}}),
            ("allowed_archive_texts", {50: {6}}),
            ("allowed_mail_ids", {True}),
            ("allowed_mail_ids", {0}),
            ("initial_mail_reads", {1002}),
            ("initial_favorites", {999}),
            ("allowed_stories", {True}),
            ("allowed_stories", {0}),
            ("allowed_trust_heroes", {True}),
            ("allowed_trust_moods", {0}),
            ("allowed_relation_groups", {True: {1}}),
            ("allowed_relation_groups", {500: {True}}),
            ("allowed_relation_groups", {500: {0}}),
        )
        for name, invalid in invalid_ownership:
            kwargs = {name: invalid}
            with self.subTest(ownership=name):
                with self.assertRaises(settings_store.SettingsStoreError) as caught:
                    _open(self.path, **kwargs)
                self.assertEqual(caught.exception.code, "settings-store-ownership-invalid")

    def test_invalid_paths_are_rejected(self):
        for path in ("relative.json", self.directory / "settings.txt", self.directory / "x/../settings.json"):
            with self.subTest(path=path):
                with self.assertRaises(settings_store.SettingsStoreError) as caught:
                    _open(path)
                self.assertEqual(caught.exception.code, "settings-store-path-invalid")

    def test_corrupt_or_noncanonical_state_is_rejected(self):
        cases = {
            "duplicate top field": b'{"format_version":1,"format_version":1}',
            "duplicate nested field": (
                b'{"format_version":1,"binding":{"session_config_sha256":"'
                + b'1' * 64
                + b'","session_config_sha256":"'
                + b'1' * 64
                + b'","seed_sha256":"'
                + b'2' * 64
                + b'","content_config_sha256":"'
                + b'3' * 64
                + b'"},"revision":0,"skins":{},"scene":null,"bgm":null}'
            ),
            "unknown field": json.dumps(_state(extra=1)).encode("ascii"),
            "NaN": b'{"format_version":NaN}',
            "invalid UTF-8": b"\xff",
            "boolean revision": json.dumps(_state(revision=True)).encode("ascii"),
            "noncanonical hero key": json.dumps(_state(skins={"0100": 10})).encode("ascii"),
            "unowned skin": json.dumps(_state(skins={"100": 12})).encode("ascii"),
            "unowned battle skin": json.dumps(
                _state(battle_skins={"100": 12})
            ).encode("ascii"),
            "boolean poster": json.dumps(_state(poster=True)).encode("ascii"),
            "unowned poster": json.dumps(_state(poster=999)).encode("ascii"),
            "unowned scene": json.dumps(_state(scene=9)).encode("ascii"),
            "boolean bgm": json.dumps(_state(bgm=True)).encode("ascii"),
            "unowned bgm": json.dumps(_state(bgm=9)).encode("ascii"),
            "noncanonical archive key": json.dumps(
                _state(archive_text_reads={"050": [1]})
            ).encode("ascii"),
            "unsorted archive slots": json.dumps(
                _state(archive_text_reads={"50": [3, 1]})
            ).encode("ascii"),
            "duplicate archive slots": json.dumps(
                _state(archive_text_reads={"50": [1, 1]})
            ).encode("ascii"),
            "unowned archive": json.dumps(
                _state(archive_text_reads={"52": [1]})
            ).encode("ascii"),
            "unowned archive slot": json.dumps(
                _state(archive_text_reads={"50": [5]})
            ).encode("ascii"),
            "oversized": b" " * (settings_store.MAX_SETTINGS_BYTES + 1),
        }
        for label, raw in cases.items():
            with self.subTest(case=label):
                self.path.write_bytes(raw)
                with self.assertRaises(settings_store.SettingsStoreError) as caught:
                    _open(self.path)
                self.assertIn(
                    caught.exception.code,
                    {"settings-store-state-invalid", "settings-store-value-not-owned",
                     "settings-store-state-too-large"},
                )
                self.path.unlink()

    def test_binding_mismatch_is_rejected(self):
        other_binding = dict(_BINDING, seed_sha256="4" * 64)
        self.path.write_text(json.dumps(_state(binding=other_binding)), encoding="utf-8")
        with self.assertRaises(settings_store.SettingsStoreError) as caught:
            _open(self.path)
        self.assertEqual(caught.exception.code, "settings-store-binding-mismatch")

    def test_external_change_fails_closed_without_changing_memory(self):
        store = _open(self.path)
        before_state = store.snapshot()
        self.path.write_bytes(b'{"external":"change"}')
        external_bytes = self.path.read_bytes()
        with self.assertRaises(settings_store.SettingsStoreError) as caught:
            store.commit_scene(3)
        self.assertEqual(caught.exception.code, "settings-store-external-change")
        self.assertEqual(store.snapshot(), before_state)
        self.assertEqual(self.path.read_bytes(), external_bytes)
        store.close()

    def test_replace_failure_keeps_previous_state_and_cleans_temp(self):
        store = _open(self.path)
        old_bytes = self.path.read_bytes()
        old_state = store.snapshot()
        with patch.object(settings_store.os, "replace", side_effect=OSError("failure")):
            with self.assertRaises(settings_store.SettingsStoreError) as caught:
                store.commit_bgm(7)
        self.assertEqual(caught.exception.code, "settings-store-io-error")
        self.assertEqual(self.path.read_bytes(), old_bytes)
        self.assertEqual(store.snapshot(), old_state)
        self.assertEqual(sorted(item.name for item in self.directory.iterdir()),
                         ["settings.json", "settings.json.lock"])
        store.close()

    def test_symlink_target_and_lock_are_rejected_when_supported(self):
        target = self.directory / "target.json"
        target.write_bytes(b"{}")
        try:
            self.path.symlink_to(target)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are unavailable")
        with self.assertRaises(settings_store.SettingsStoreError) as caught:
            _open(self.path)
        self.assertEqual(caught.exception.code, "settings-store-reparse-point")
        self.path.unlink()

        lock_path = Path(str(self.path) + ".lock")
        try:
            lock_path.symlink_to(target)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are unavailable")
        with self.assertRaises(settings_store.SettingsStoreError) as caught:
            _open(self.path)
        self.assertEqual(caught.exception.code, "settings-store-reparse-point")

    def test_symlink_parent_is_rejected_when_supported(self):
        real_parent = self.directory / "real"
        real_parent.mkdir()
        linked_parent = self.directory / "linked"
        try:
            linked_parent.symlink_to(real_parent, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("directory symlinks are unavailable")
        with self.assertRaises(settings_store.SettingsStoreError) as caught:
            _open(linked_parent / "settings.json")
        self.assertEqual(caught.exception.code, "settings-store-reparse-point")

    def test_closed_store_rejects_operations(self):
        store = _open(self.path)
        store.close()
        for operation in (store.snapshot, lambda: store.commit_skin(100, 10),
                          lambda: store.commit_battle_skin(100, 10),
                          lambda: store.commit_poster(100),
                          lambda: store.commit_archive_texts(50, [1]),
                          lambda: store.commit_story_completions([200]),
                          lambda: store.commit_trust_unlock(100, 1),
                          lambda: store.commit_relation_unlock(500, 1),
                          lambda: store.commit_scene(3), lambda: store.commit_bgm(7)):
            with self.subTest(operation=operation):
                with self.assertRaises(settings_store.SettingsStoreError) as caught:
                    operation()
                self.assertEqual(caught.exception.code, "settings-store-closed")


if __name__ == "__main__":
    unittest.main()
