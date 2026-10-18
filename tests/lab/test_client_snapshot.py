#!/usr/bin/env python
"""Synthetic safety tests for the H04 offline client snapshot helper."""

from __future__ import annotations

import importlib.util
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = REPOSITORY_ROOT / "tools" / "lab" / "client_snapshot.py"
SPEC = importlib.util.spec_from_file_location("ag_local_client_snapshot", MODULE_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("could not load client snapshot helper")
client_snapshot = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = client_snapshot
SPEC.loader.exec_module(client_snapshot)


class ClientSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def make_source(self) -> Path:
        source = self.root / "source"
        (source / "nested" / "empty").mkdir(parents=True)
        (source / "alpha.bin").write_bytes(b"\x00alpha\xff")
        (source / "nested" / "beta.txt").write_bytes(b"beta text\n")
        return source

    def scan(self, root: Path, **overrides):
        values = {
            "max_files": 100,
            "max_bytes": 1024 * 1024,
            "max_directories": 100,
        }
        values.update(overrides)
        return client_snapshot.scan_tree(str(root), **values)

    def test_ordinary_clone_preserves_files_and_empty_directories(self):
        source = self.make_source()
        before = self.scan(source)
        self.assertTrue(client_snapshot.snapshot_is_clean(before))
        destination = self.root / "clone"

        copied = client_snapshot.copy_snapshot(before, str(destination))
        after = self.scan(destination)
        comparison = client_snapshot.compare_snapshot_content(before, after)

        self.assertEqual(copied["copiedFileCount"], 2)
        self.assertTrue(comparison["matches"])
        self.assertEqual((destination / "alpha.bin").read_bytes(), b"\x00alpha\xff")
        self.assertTrue((destination / "nested" / "empty").is_dir())
        self.assertFalse(copied["hardlinksCreated"])
        self.assertFalse(copied["junctionsCreated"])

    def test_source_tampering_after_snapshot_stops_copy(self):
        source = self.root / "source"
        source.mkdir()
        target = source / "same-size.bin"
        target.write_bytes(b"first")
        before = self.scan(source)
        original = before["files"][0]

        target.write_bytes(b"other")
        os.utime(target, ns=(original["atimeNs"], original["mtimeNs"]))
        destination = self.root / "clone"
        with self.assertRaisesRegex(client_snapshot.SnapshotFailure, "source-changed|copied-bytes-differ"):
            client_snapshot.copy_snapshot(before, str(destination))

    def test_reparse_entry_is_recorded_and_never_followed(self):
        source = self.root / "source"
        source.mkdir()
        candidate = source / "synthetic-reparse.bin"
        candidate.write_bytes(b"must not be hashed")
        candidate_file_id = os.lstat(candidate).st_ino
        real_is_reparse = client_snapshot._is_reparse

        def mark_candidate_reparse(st):
            return real_is_reparse(st) or int(getattr(st, "st_ino", 0)) == candidate_file_id

        with mock.patch.object(client_snapshot, "_is_reparse", side_effect=mark_candidate_reparse):
            snapshot = self.scan(source)
        issue_codes = {issue["code"] for issue in snapshot["issues"]}
        self.assertFalse(client_snapshot.snapshot_is_clean(snapshot))
        self.assertIn("reparse-entry", issue_codes)
        self.assertEqual(snapshot["fileCount"], 0)

    def test_hardlinked_file_is_rejected(self):
        source = self.root / "source"
        source.mkdir()
        first = source / "first.bin"
        second = source / "second.bin"
        first.write_bytes(b"shared")
        try:
            os.link(first, second)
        except OSError as exc:
            self.skipTest("hardlink creation is unavailable: %s" % exc)

        snapshot = self.scan(source)
        issue_codes = {issue["code"] for issue in snapshot["issues"]}
        self.assertFalse(client_snapshot.snapshot_is_clean(snapshot))
        self.assertTrue({"hardlink-detected", "duplicate-file-id"} & issue_codes)

    def test_traversal_error_is_retained_and_makes_snapshot_incomplete(self):
        source = self.root / "source"
        blocked = source / "blocked"
        blocked.mkdir(parents=True)
        (blocked / "inside.bin").write_bytes(b"data")
        real_scandir = os.scandir

        def fail_blocked(path):
            if os.path.normcase(os.path.abspath(os.fspath(path))) == os.path.normcase(str(blocked)):
                raise PermissionError("synthetic traversal denial")
            return real_scandir(path)

        with mock.patch.object(client_snapshot.os, "scandir", side_effect=fail_blocked):
            snapshot = self.scan(source)

        self.assertFalse(snapshot["complete"])
        self.assertEqual(len(snapshot["errors"]), 1)
        self.assertEqual(snapshot["errors"][0]["code"], "directory-traversal-failed")
        self.assertIn("synthetic traversal denial", snapshot["errors"][0]["detail"])

    def test_file_limit_fails_closed(self):
        source = self.root / "source"
        source.mkdir()
        (source / "one.bin").write_bytes(b"1")
        (source / "two.bin").write_bytes(b"2")

        snapshot = self.scan(source, max_files=1)

        self.assertFalse(snapshot["complete"])
        self.assertIn("file-limit-exceeded", {issue["code"] for issue in snapshot["issues"]})

    def test_source_comparison_ignores_access_time_but_checks_identity_and_content(self):
        source = self.root / "source"
        source.mkdir()
        (source / "data.bin").write_bytes(b"stable")
        before = self.scan(source)
        after = self.scan(source)
        after["files"][0]["atimeNs"] += 1
        self.assertTrue(client_snapshot.compare_source_snapshots(before, after)["matches"])

        after["files"][0]["sha256"] = "0" * 64
        comparison = client_snapshot.compare_source_snapshots(before, after)
        self.assertFalse(comparison["matches"])
        self.assertEqual(comparison["content"]["changedFiles"], ["data.bin"])

    def test_path_handle_comparison_normalizes_only_windows_execute_bits_and_ctime(self):
        path_metadata = {
            "sizeBytes": 128,
            "mode": stat.S_IFREG | 0o777,
            "device": 7,
            "fileId": 11,
            "linkCount": 1,
            "fileAttributes": 0x20,
            "mtimeNs": 100,
            "ctimeNs": 200,
        }
        handle_metadata = dict(path_metadata)
        handle_metadata["mode"] = stat.S_IFREG | 0o666
        handle_metadata["ctimeNs"] = 900

        self.assertTrue(
            client_snapshot._path_handle_metadata_matches(
                path_metadata,
                handle_metadata,
                windows=True,
            )
        )
        self.assertFalse(
            client_snapshot._path_handle_metadata_matches(
                path_metadata,
                handle_metadata,
                windows=False,
            )
        )

        for field, value in (
            ("sizeBytes", 129),
            ("device", 8),
            ("fileId", 12),
            ("linkCount", 2),
            ("fileAttributes", 0x21),
            ("mtimeNs", 101),
            ("mode", stat.S_IFREG | 0o600),
            ("mode", stat.S_IFDIR | 0o666),
        ):
            with self.subTest(field=field, value=value):
                changed = dict(handle_metadata)
                changed[field] = value
                self.assertFalse(
                    client_snapshot._path_handle_metadata_matches(
                        path_metadata,
                        changed,
                        windows=True,
                    )
                )

    def test_same_handle_comparison_keeps_creation_time_stable(self):
        before = {
            "sizeBytes": 4,
            "mode": stat.S_IFREG | 0o666,
            "device": 1,
            "fileId": 2,
            "linkCount": 1,
            "fileAttributes": 0x20,
            "atimeNs": 10,
            "mtimeNs": 20,
            "ctimeNs": 30,
        }
        after = dict(before)
        after["atimeNs"] = 99
        self.assertTrue(client_snapshot._same_handle_metadata_matches(before, after))

        after["ctimeNs"] += 1
        self.assertFalse(client_snapshot._same_handle_metadata_matches(before, after))

    def test_directory_comparison_ignores_only_provider_dependent_size(self):
        before = {
            "sizeBytes": 4096,
            "mode": stat.S_IFDIR | 0o777,
            "device": 1,
            "fileId": 2,
            "linkCount": 1,
            "fileAttributes": 0x10,
            "atimeNs": 10,
            "mtimeNs": 20,
            "ctimeNs": 30,
        }
        after = dict(before)
        after["sizeBytes"] = 8192
        self.assertTrue(client_snapshot._directory_metadata_matches(before, after))

        for field in client_snapshot._DIRECTORY_STABILITY_FIELDS:
            with self.subTest(field=field):
                changed = dict(after)
                changed[field] = changed[field] + 1
                self.assertFalse(
                    client_snapshot._directory_metadata_matches(before, changed)
                )

    def test_directory_entry_membership_change_during_scan_fails_closed(self):
        source = self.make_source()
        changed = False

        def add_late_entry(_progress):
            nonlocal changed
            if not changed:
                changed = True
                (source / "late.bin").write_bytes(b"late entry")

        snapshot = self.scan(
            source,
            progress=add_late_entry,
            phase="membership-test",
            progress_files=1,
            progress_bytes=1024,
        )

        self.assertFalse(client_snapshot.snapshot_is_clean(snapshot))
        self.assertIn(
            "directory-entry-membership-changed-during-scan",
            {issue["code"] for issue in snapshot["issues"]},
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
