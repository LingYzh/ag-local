from __future__ import annotations

import hashlib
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

from tools.lab import local_service_binding as binding


ARTIFACT_ROLES = (
    "sdk_probe_config",
    "base_tls_certificate_pem",
    "base_tls_private_key_pem",
    "open_tls_certificate_pem",
    "open_tls_private_key_pem",
    "sdk_base_response",
    "sdk_update_response",
    "sdk_resource_index",
    "local_sdk_cache_seed",
    "sdk_token_response",
    "local_mix_identity",
    "schema",
    "local_session_config",
    "voice_package_list",
    "voice_hash_ja",
    "voice_hash_zh",
    "content_config",
    "seed",
    "login_plan",
    "settings_store_config",
    "navigation_catalog",
    "progression_catalog",
)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def write_raw(path: Path, raw: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)


def json_raw(value: object, *, pretty: bool = True) -> bytes:
    if pretty:
        return (json.dumps(value, ensure_ascii=True, indent=2, allow_nan=False) + "\n").encode("ascii")
    return (json.dumps(value, ensure_ascii=True, separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")


class LocalServiceBindingTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory(prefix="local-service-binding-")
        self.root = Path(self._temp.name)
        self.data_root = self.root / "data"
        self.data_root.mkdir()
        self.store_path = self.root / "saves" / "settings.json"
        write_raw(self.store_path, json_raw({"format_version": 7, "revision": 9021, "values": {}}))
        self.sdk_data_config_raw = b'{"format_version":1,"client":"fixture"}\n'

        self.asset_root = self.root / "assets"
        self.asset_root.mkdir()
        self.seed_id = "123e4567-e89b-42d3-a456-426614174000"
        self.guard_bytes = {
            "local-sdk-cache-seed.json": json_raw({"seed_id": self.seed_id, "format_version": 1}),
            "local-initialization-session.json": json_raw({"mode": "tls-local-initialization"}),
            "local-hall-seed-v5.json": json_raw({"format_version": 5, "seed": "fixture"}),
            "h07-content-config-v5.json": json_raw({"format_version": 5, "content": "fixture"}),
            "sdk-initialization-login-config.json": self.sdk_data_config_raw,
        }
        self.guard_bytes["SDK-cache-ownership.json"] = json_raw(
            {
                "sdk_acceptance_confirmed": False,
                "seed_sha256": sha(self.guard_bytes["local-sdk-cache-seed.json"]),
                "seed_id": self.seed_id,
            }
        )
        self.guard_hashes = {}
        for name, raw in self.guard_bytes.items():
            write_raw(self.data_root / name, raw)
            self.guard_hashes[name] = sha(raw)

        self.role_bytes = {
            role: (f"artifact:{role}\n".encode("ascii"))
            for role in ARTIFACT_ROLES
            if role not in ("sdk_probe_config", "settings_store_config")
        }
        self.role_bytes["local_sdk_cache_seed"] = self.guard_bytes["local-sdk-cache-seed.json"]
        self.role_bytes["local_session_config"] = self.guard_bytes["local-initialization-session.json"]
        self.role_bytes["seed"] = self.guard_bytes["local-hall-seed-v5.json"]
        self.role_bytes["content_config"] = self.guard_bytes["h07-content-config-v5.json"]
        self.artifact_paths = {}
        for role, raw in self.role_bytes.items():
            path = self.asset_root / f"{role}.bin"
            write_raw(path, raw)
            self.artifact_paths[role] = path

        self.runtime_root = self.root / "runtime"
        self.runtime_root.mkdir()
        self.python_path = self.runtime_root / "python.exe"
        self.runtime_file = self.runtime_root / "runtime.bin"
        self.bootstrap_path = self.root / "phase_runtime.py"
        write_raw(self.python_path, b"python runtime fixture\n")
        write_raw(self.runtime_file, b"runtime file fixture\n")
        write_raw(self.bootstrap_path, b"bootstrap fixture\n")
        self.windows_root = self.root / "windows"
        self.windows_root.mkdir()
        self.module_paths = {}
        for index in range(32):
            name = f"fixture.module_{index:02d}"
            path = self.root / "modules" / f"module_{index:02d}.py"
            write_raw(path, f"# module {index}\n".encode("ascii"))
            self.module_paths[name] = path

        self.default_config_path, self.default_config_raw = self.make_settings_config(
            "settings-config-v1.json", "1" * 64
        )
        self.current_manifest, self.current_manifest_raw = self.make_run("baseline")
        self.template_raw = self.make_template(self.current_manifest, self.current_manifest_raw)
        self._seed_data_files()

    def tearDown(self) -> None:
        self._temp.cleanup()

    def make_settings_config(self, name: str, daily_hash: str) -> tuple[Path, bytes]:
        config_path = self.asset_root / name
        artifacts = {
            role: sha(raw)
            for role, raw in self.role_bytes.items()
        }
        config = {
            "format_version": 7,
            "path": str(self.store_path),
            "binding": {
                "session_config_sha256": artifacts["local_session_config"],
                "seed_sha256": artifacts["seed"],
                "content_config_sha256": artifacts["content_config"],
            },
            "archive_text_policy": {
                "format_version": 1,
                "capture_sha256": "2" * 64,
                "decoded_sha256": "3" * 64,
                "seed_sha256": artifacts["seed"],
                "archives": {"1": [1, 2]},
            },
            "navigation_catalog_sha256": artifacts["navigation_catalog"],
            "progression_catalog_sha256": artifacts["progression_catalog"],
            "daily_sign_asset_sha256": daily_hash,
            "seven_day_activity_asset_sha256": "4" * 64,
            "reward_capture_sha256": "5" * 64,
            "role_gift_rules_sha256": "6" * 64,
        }
        raw = json_raw(config)
        write_raw(config_path, raw)
        return config_path, raw

    def make_run(self, name: str, config_path: Path | None = None, config_raw: bytes | None = None) -> tuple[dict, bytes]:
        config_path = config_path or self.default_config_path
        config_raw = config_raw or self.default_config_raw
        cwd = self.root / "runs" / name
        temp_dir = cwd / "binding" / "temp"
        temp_dir.mkdir(parents=True)
        sdk_config_path = cwd / "sdk-probe-config.json"
        lock_path = cwd / "binding" / "runtime-lock.json"
        sdk_raw = b'{"format_version":1,"mode":"local"}\n'
        lock_raw = b'{"format_version":1,"site_enabled":false}\n'
        write_raw(sdk_config_path, sdk_raw)
        write_raw(lock_path, lock_raw)

        artifact_rows = {}
        for role in ARTIFACT_ROLES:
            if role == "sdk_probe_config":
                artifact_path, raw = sdk_config_path, sdk_raw
            elif role == "settings_store_config":
                artifact_path, raw = config_path, config_raw
            else:
                artifact_path = self.artifact_paths[role]
                raw = self.role_bytes[role]
            artifact_rows[role] = {"path": str(artifact_path), "sha256": sha(raw)}

        modules = {
            name: {"path": str(path), "sha256": sha(path.read_bytes())}
            for name, path in self.module_paths.items()
        }
        handlers = {
            "sdk": list(range(10000, 10021)),
            "gateway": [10038, 10050],
            "authentication": list(range(20000, 20039)),
        }
        manifest = {
            "format_version": 2,
            "phase": "initialization",
            "disabled_phases": ["hall"],
            "listeners": [
                {"capability": "sdk", "address": "127.0.0.1", "port": 18183},
                {"capability": "gateway", "address": "127.0.0.1", "port": 18184},
                {"capability": "authentication", "address": "127.0.0.1", "port": 18185},
            ],
            "handlers": handlers,
            "entry": "v5_server.business.h07_local_initialization",
            "required_roles": list(ARTIFACT_ROLES),
            "artifacts": artifact_rows,
            "modules": modules,
            "runtime": {
                "executable": {"path": str(self.python_path), "sha256": sha(self.python_path.read_bytes())},
                "base_prefix": str(self.runtime_root),
                "search_paths": [str(self.runtime_root)],
                "files": [{"path": str(self.runtime_file), "sha256": sha(self.runtime_file.read_bytes())}],
                "lock": {"path": str(lock_path), "sha256": sha(lock_raw)},
            },
            "environment": {
                "SYSTEMROOT": str(self.windows_root),
                "WINDIR": str(self.windows_root),
                "TEMP": str(temp_dir),
                "TMP": str(temp_dir),
            },
            "cwd": str(cwd),
            "bootstrap": {"path": str(self.bootstrap_path), "sha256": sha(self.bootstrap_path.read_bytes())},
            "enabled_phases": ["sdk", "gateway", "authentication", "initialization"],
        }
        raw = json_raw(manifest)
        write_raw(cwd / "binding" / "phase-manifest.json", raw)
        return manifest, raw

    def make_template(self, manifest: dict, manifest_raw: bytes) -> bytes:
        plan = {field: "fixture" for field in binding.PLAN_FIELDS}
        for field in binding.PLAN_FIELDS:
            if field.endswith("sha256"):
                plan[field] = "a" * 64
        plan.update(
            {
                "format_version": 7,
                "tuple": {"app": 307, "resource": 321, "version": "5.3.1"},
                "address": "127.0.0.1",
                "port": 18183,
                "gateway_port": 18184,
                "game_port": 18185,
                "instance_id": "123e4567-e89b-42d3-a456-426614174001",
                "manifest_sha256": sha(manifest_raw),
                "local_seed_id": self.seed_id,
                "probe_mode": "tls-local-initialization",
            }
        )
        for role, field in binding.ROLE_HEALTH.items():
            plan[field] = manifest["artifacts"][role]["sha256"]
        plan["settings_store_config_sha256"] = manifest["artifacts"]["settings_store_config"]["sha256"]
        return json_raw(plan)

    def _seed_data_files(self) -> None:
        plan = json.loads(self.template_raw)
        plan["instance_id"] = "123e4567-e89b-42d3-a456-426614174002"
        plan["manifest_sha256"] = sha(self.current_manifest_raw)
        plan["settings_store_config_sha256"] = sha(self.default_config_raw)
        self.template_raw = json_raw(plan)
        write_raw(self.data_root / binding.PLAN_NAME, self.template_raw)
        write_raw(self.data_root / binding.MANIFEST_NAME, self.current_manifest_raw)
        write_raw(self.data_root / binding.SDK_CONFIG_NAME, self.sdk_data_config_raw)
        write_raw(self.data_root / binding.SETTINGS_CONFIG_NAME, self.default_config_raw)

    def data_snapshot(self) -> dict[str, bytes]:
        return {name: (self.data_root / name).read_bytes() for name in binding.DATA_BINDING_NAMES}

    def call_install(
        self,
        manifest: dict,
        manifest_raw: bytes,
        instance: str = "123e4567-e89b-42d3-a456-426614174010",
        template_raw: bytes | None = None,
        guard_hashes: dict[str, str] | None = None,
    ) -> dict:
        return binding.install_client_binding(
            self.data_root,
            manifest,
            manifest_raw,
            instance,
            template_raw or self.template_raw,
            guard_hashes or self.guard_hashes,
            self.store_path,
        )

    def test_prepared_manifest_allows_only_isolated_run_paths(self) -> None:
        actual, _ = self.make_run("prepared")
        binding.validate_prepared_manifest(actual, self.current_manifest)

        drift = json.loads(json.dumps(actual))
        drift["artifacts"]["content_config"]["sha256"] = "f" * 64
        with self.assertRaises(binding.BindingError) as caught:
            binding.validate_prepared_manifest(drift, self.current_manifest)
        self.assertEqual(caught.exception.code, "manifest-drift")

    def test_second_manual_start_with_same_config_changes_only_instance_and_manifest(self) -> None:
        save_before = self.store_path.read_bytes()
        first, first_raw = self.make_run("manual-first")
        self.call_install(first, first_raw, "123e4567-e89b-42d3-a456-426614174010")
        first_plan = json.loads((self.data_root / binding.PLAN_NAME).read_bytes())

        second, second_raw = self.make_run("manual-second")
        binding.validate_prepared_manifest(second, first)
        result = self.call_install(second, second_raw, "123e4567-e89b-42d3-a456-426614174011")
        second_plan = json.loads((self.data_root / binding.PLAN_NAME).read_bytes())
        changed = {field for field in first_plan if first_plan[field] != second_plan[field]}
        self.assertEqual(changed, {"instance_id", "manifest_sha256"})
        self.assertEqual(result["module_count"], 32)
        self.assertEqual(result["authentication_handler_count"], 39)
        self.assertTrue(result["save_unchanged"])
        self.assertNotIn("save", result)
        self.assertEqual(self.store_path.read_bytes(), save_before)

    def test_strict_json_rejects_duplicate_nonfinite_and_out_of_range_values(self) -> None:
        for raw in (
            b'{"value":1,"value":2}',
            b'{"value":NaN}',
            b'{"value":9223372036854775808}',
        ):
            with self.subTest(raw=raw):
                with self.assertRaises(binding.BindingError) as caught:
                    binding._strict_json(raw, 128, "test-json-invalid")
                self.assertEqual(caught.exception.code, "test-json-invalid")

    def test_invalid_template_guard_missing_config_and_manifest_drift_do_not_write_data(self) -> None:
        cases = []

        run, raw = self.make_run("invalid-template")
        template = json.loads(self.template_raw)
        template["port"] = 9999
        cases.append((run, raw, json_raw(template), self.guard_hashes, "plan-template-drift"))

        run, raw = self.make_run("invalid-guard")
        bad_guards = dict(self.guard_hashes)
        bad_guards["h07-content-config-v5.json"] = "0" * 64
        cases.append((run, raw, self.template_raw, bad_guards, "guard-template-mismatch"))

        run, raw = self.make_run("missing-config")
        missing = json.loads(json.dumps(run))
        missing_config = self.asset_root / "missing-settings-config.json"
        missing["artifacts"]["settings_store_config"]["path"] = str(missing_config)
        missing_raw = json_raw(missing)
        write_raw(Path(missing["cwd"]) / "binding" / "phase-manifest.json", missing_raw)
        cases.append((missing, missing_raw, self.template_raw, self.guard_hashes, "file-unavailable"))

        run, raw = self.make_run("manifest-drift")
        disk_manifest = Path(run["cwd"]) / "binding" / "phase-manifest.json"
        write_raw(disk_manifest, raw + b" ")
        cases.append((run, raw, self.template_raw, self.guard_hashes, "manifest-drift"))

        for index, (manifest, manifest_raw, template_raw, guards, code) in enumerate(cases):
            with self.subTest(index=index):
                before = self.data_snapshot()
                with self.assertRaises(binding.BindingError) as caught:
                    self.call_install(
                        manifest,
                        manifest_raw,
                        f"123e4567-e89b-42d3-a456-4266141740{20 + index:02d}",
                        template_raw,
                        guards,
                    )
                self.assertEqual(caught.exception.code, code)
                self.assertEqual(self.data_snapshot(), before)

    def test_replace_failure_rolls_back_manifest_and_existing_shared_config(self) -> None:
        alternate_config_path, alternate_config_raw = self.make_settings_config(
            "settings-config-v2.json", "7" * 64
        )
        manifest, manifest_raw = self.make_run(
            "replace-failure", alternate_config_path, alternate_config_raw
        )
        before = self.data_snapshot()
        old_shared_config = before[binding.SETTINGS_CONFIG_NAME]
        original_replace = binding.os.replace

        def fail_plan_replace(source, destination):
            if Path(destination).name == binding.PLAN_NAME:
                raise OSError("injected replacement failure")
            return original_replace(source, destination)

        with patch.object(binding.os, "replace", side_effect=fail_plan_replace):
            with self.assertRaises(binding.BindingError) as caught:
                self.call_install(manifest, manifest_raw, "123e4567-e89b-42d3-a456-426614174030")
        self.assertEqual(caught.exception.code, "install-failed")
        after = self.data_snapshot()
        self.assertEqual(after, before)
        self.assertEqual(after[binding.SETTINGS_CONFIG_NAME], old_shared_config)
        backup = Path(manifest["cwd"]) / "previous-client-binding"
        self.assertEqual((backup / binding.SETTINGS_CONFIG_NAME).read_bytes(), old_shared_config)
        self.assertEqual((backup / f"save-{self.store_path.name}").read_bytes(), self.store_path.read_bytes())
        self.assertTrue(list(Path(manifest["cwd"]).glob("client-binding-failure-*.json")))

    def test_keyboard_interrupt_rolls_back_and_propagates(self) -> None:
        alternate_config_path, alternate_config_raw = self.make_settings_config(
            "settings-config-interrupt.json", "9" * 64
        )
        manifest, manifest_raw = self.make_run(
            "replace-interrupt", alternate_config_path, alternate_config_raw
        )
        before = self.data_snapshot()
        save_before = self.store_path.read_bytes()
        original_replace = binding.os.replace

        def interrupt_plan_replace(source, destination):
            if Path(destination).name == binding.PLAN_NAME:
                raise KeyboardInterrupt
            return original_replace(source, destination)

        with patch.object(binding.os, "replace", side_effect=interrupt_plan_replace):
            with self.assertRaises(KeyboardInterrupt):
                self.call_install(manifest, manifest_raw, "123e4567-e89b-42d3-a456-426614174032")

        self.assertEqual(self.data_snapshot(), before)
        self.assertEqual(self.store_path.read_bytes(), save_before)
        self.assertTrue(list(Path(manifest["cwd"]).glob("client-binding-failure-*.json")))

    def test_rollback_preserves_an_external_data_update(self) -> None:
        alternate_config_path, alternate_config_raw = self.make_settings_config(
            "settings-config-v3.json", "8" * 64
        )
        manifest, manifest_raw = self.make_run(
            "external-update", alternate_config_path, alternate_config_raw
        )
        external_manifest = b'{"external_update":true}\n'
        original_replace = binding.os.replace

        def external_change_then_fail(source, destination):
            if Path(destination).name == binding.PLAN_NAME:
                write_raw(self.data_root / binding.MANIFEST_NAME, external_manifest)
                raise OSError("injected concurrent DATA update")
            return original_replace(source, destination)

        with patch.object(binding.os, "replace", side_effect=external_change_then_fail):
            with self.assertRaises(binding.BindingError):
                self.call_install(manifest, manifest_raw, "123e4567-e89b-42d3-a456-426614174031")
        self.assertEqual((self.data_root / binding.MANIFEST_NAME).read_bytes(), external_manifest)
        self.assertEqual((self.data_root / binding.PLAN_NAME).read_bytes(), self.template_raw)
        self.assertEqual(
            (self.data_root / binding.SETTINGS_CONFIG_NAME).read_bytes(), self.default_config_raw
        )
        self.assertEqual(self.store_path.read_bytes(), json_raw({"format_version": 7, "revision": 9021, "values": {}}))


if __name__ == "__main__":
    unittest.main()
