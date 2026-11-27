from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from tools.deploy.first_run import encode, json_new, sqlite_baseline
from tools.lab import local_service_binding as binding


def raw(value):
    return json.dumps(value, sort_keys=True).encode("ascii")


class GeneratedArchiveBindingTests(unittest.TestCase):
    def test_sqlite_baseline_has_a_matching_run_manifest(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            phase = {
                'cwd': str(root),
                'runtime': {'lock': json_new(root / 'lock.json', {})},
                'environment': {'TEMP': str(root), 'TMP': str(root)},
                'artifacts': {'sdk_probe_config': json_new(root / 'probe.json', {})},
            }
            before = deepcopy(phase)
            settings = json_new(root / 'settings-config.json', {'format_version': 8})
            sql_phase = sqlite_baseline(root, phase, settings)
            binding._manifest_run_paths(sql_phase)
            run_manifest = Path(sql_phase['cwd']) / 'binding' / 'phase-manifest.json'
            self.assertEqual(run_manifest.read_bytes(), encode(sql_phase))
            self.assertEqual(sql_phase['artifacts']['settings_store_config'], settings)
            self.assertEqual(phase, before)

    def fixture(self, root):
        seed = {"format_version": 6, "origin": "generated-local-new-account",
                "initialization_policy_sha256": "b" * 64, "preset_sha256": "c" * 64}
        seed_path = root / "seed.json"
        seed_path.write_bytes(raw(seed))
        manifest = {"artifacts": {role: {"sha256": "a" * 64}
                    for role in ("local_session_config", "content_config", "navigation_catalog", "progression_catalog")}}
        manifest["artifacts"]["seed"] = {"path": str(seed_path), "sha256": hashlib.sha256(raw(seed)).hexdigest()}
        store = root / "settings.json"
        store.write_bytes(b"{}")
        config = {"format_version": 7, "path": str(store),
            "binding": {field: manifest["artifacts"][role]["sha256"] for field, role in binding.SETTINGS_BINDING_ROLES.items()},
            "archive_text_policy": {"format_version": 2, "initialization_policy_sha256": "b" * 64,
                "preset_sha256": "c" * 64, "seed_sha256": manifest["artifacts"]["seed"]["sha256"], "archives": {}},
            **{field: "a" * 64 for field in ("navigation_catalog_sha256", "progression_catalog_sha256",
               "daily_sign_asset_sha256", "seven_day_activity_asset_sha256", "reward_capture_sha256", "role_gift_rules_sha256")}}
        return store, config, manifest

    def test_empty_generated_policy_is_bound_to_generated_seed(self):
        with tempfile.TemporaryDirectory() as temporary:
            store, config, manifest = self.fixture(Path(temporary))
            self.assertEqual(binding._validate_settings_config(config, store, manifest, "fixture-invalid"), config)
            for field in ("preset_sha256", "initialization_policy_sha256"):
                bad = deepcopy(config)
                bad["archive_text_policy"][field] = "d" * 64
                with self.subTest(field=field), self.assertRaises(binding.BindingError):
                    binding._validate_settings_config(bad, store, manifest, "fixture-invalid")

    def test_generated_policy_cannot_be_attached_to_old_capture(self):
        with tempfile.TemporaryDirectory() as temporary:
            store, config, manifest = self.fixture(Path(temporary))
            seed = Path(manifest["artifacts"]["seed"]["path"])
            seed.write_bytes(raw({"format_version": 5, "origin": "own-account-capture"}))
            manifest["artifacts"]["seed"]["sha256"] = hashlib.sha256(seed.read_bytes()).hexdigest()
            config["binding"]["seed_sha256"] = manifest["artifacts"]["seed"]["sha256"]
            config["archive_text_policy"]["seed_sha256"] = manifest["artifacts"]["seed"]["sha256"]
            with self.assertRaises(binding.BindingError):
                binding._validate_settings_config(config, store, manifest, "fixture-invalid")

    def test_old_empty_capture_policy_remains_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            store, config, manifest = self.fixture(Path(temporary))
            config["archive_text_policy"] = {"format_version": 1, "capture_sha256": "b" * 64,
                "decoded_sha256": "c" * 64, "seed_sha256": manifest["artifacts"]["seed"]["sha256"], "archives": {}}
            with self.assertRaises(binding.BindingError):
                binding._validate_settings_config(config, store, manifest, "fixture-invalid")


if __name__ == "__main__":
    unittest.main()
