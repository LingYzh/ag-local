from __future__ import annotations

import os
from pathlib import Path
import tempfile
import sys
import unittest

if sys.platform == "win32":
    from tools.lab import current_user_runtime as runtime


@unittest.skipUnless(sys.platform == "win32", "Windows client launcher")
class GameConfigSyncTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / "instance-state"
        self.root.mkdir()
        self.source = self.base / "standard-game"
        self.source.mkdir()

    @property
    def target(self):
        return self.root / "LocalLow" / "yongshi" / "AetherGazer" / "sys_config.ini"

    def test_missing_source_keeps_instance_config(self):
        self.target.parent.mkdir(parents=True)
        self.target.write_bytes(b"instance config")

        runtime.sync_game_config(self.root, self.source)

        self.assertEqual(self.target.read_bytes(), b"instance config")

    def test_copies_only_sys_config_and_preserves_other_sdk_files(self):
        source_config = self.source / "sys_config.ini"
        source_config.write_bytes(b"standard config\x00\xff")
        (self.source / "ys_prefs.json").write_bytes(b"official cache")
        other = self.root / "LocalLow" / "yongshi" / "AetherGazer" / "ys_prefs.json"
        other.parent.mkdir(parents=True)
        other.write_bytes(b"instance cache")

        runtime.sync_game_config(self.root, self.source)

        self.assertEqual(self.target.read_bytes(), source_config.read_bytes())
        self.assertEqual(other.read_bytes(), b"instance cache")

    def test_identical_bytes_leave_target_mtime_unchanged(self):
        raw = b"same config"
        (self.source / "sys_config.ini").write_bytes(raw)
        self.target.parent.mkdir(parents=True)
        self.target.write_bytes(raw)
        fixed_ns = 1_600_000_000_123_456_789
        os.utime(self.target, ns=(fixed_ns, fixed_ns))
        before_ns = self.target.stat().st_mtime_ns

        runtime.sync_game_config(self.root, self.source)

        self.assertEqual(self.target.stat().st_mtime_ns, before_ns)

    def test_next_launch_uses_changed_standard_settings(self):
        original = self.source / "sys_config.ini"
        self.target.parent.mkdir(parents=True)
        original.write_bytes(b'{"isLocalization":false}')
        runtime.sync_game_config(self.root, self.source)
        self.assertEqual(self.target.read_bytes(), original.read_bytes())

        new_settings = b'{"isLocalization":true}'
        original.write_bytes(new_settings)
        runtime.sync_game_config(self.root, self.source)
        self.assertEqual(self.target.read_bytes(), new_settings)
        self.assertEqual(original.read_bytes(), new_settings)

    def test_source_reparse_point_is_rejected_without_following(self):
        outside = self.base / "outside.ini"
        outside.write_bytes(b"outside")
        source_config = self.source / "sys_config.ini"
        try:
            source_config.symlink_to(outside)
        except (OSError, NotImplementedError) as error:
            self.skipTest(f"file symlinks are unavailable: {error}")
        with self.assertRaises(runtime.ClientError):
            runtime.sync_game_config(self.root, self.source)
        self.assertFalse(self.target.exists())
        self.assertEqual(outside.read_bytes(), b"outside")

    def test_target_reparse_point_is_rejected_without_following(self):
        (self.source / "sys_config.ini").write_bytes(b"new config")
        outside = self.base / "outside.ini"
        outside.write_bytes(b"outside")
        self.target.parent.mkdir(parents=True)
        try:
            self.target.symlink_to(outside)
        except (OSError, NotImplementedError) as error:
            self.skipTest(f"file symlinks are unavailable: {error}")

        with self.assertRaises(runtime.ClientError):
            runtime.sync_game_config(self.root, self.source)
        self.assertEqual(outside.read_bytes(), b"outside")


if __name__ == "__main__":
    unittest.main()
