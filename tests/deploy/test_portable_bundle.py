from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools.deploy import build_portable_bundle as bundle


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


class PortableBundleTests(unittest.TestCase):
    def test_core_modules_and_handler_upgrade_are_exact_and_do_not_mutate_source(self):
        from tools.lab import local_service_binding as binding
        source={'sdk':['fixture'],'gateway':[10038,10050],
                'authentication':list(binding.CURRENT_AUTHENTICATION_HANDLERS),
                'battle_udp':list(binding.CURRENT_BATTLE_UDP_HANDLERS)}
        new=bundle.core_handlers_for_modules(binding.CORE_SQLITE_MODULE_NAMES,source,upgrade=True)
        self.assertEqual(tuple(new['authentication']),binding.CORE_AUTHENTICATION_HANDLERS)
        self.assertEqual(tuple(source['authentication']),binding.CURRENT_AUTHENTICATION_HANDLERS)
        bundle.core_handlers_for_modules(binding.CORE_SQLITE_MODULE_NAMES,new)
        for historical in (binding.PRE_CORE_SEASON_TIP_AUTHENTICATION_HANDLERS,
                           binding.PRE_BUSINESS_INTEGRATION_AUTHENTICATION_HANDLERS,
                           binding.PRE_BIG_MONTH_CARD_AUTHENTICATION_HANDLERS):
            previous = {**source, 'authentication': list(historical)}
            self.assertEqual(bundle.core_handlers_for_modules(binding.CORE_SQLITE_MODULE_NAMES, previous, upgrade=True), new)
        with self.assertRaisesRegex(ValueError,'core-handler-closure'):
            bundle.core_handlers_for_modules(binding.CORE_SQLITE_MODULE_NAMES,source)
        with self.assertRaisesRegex(ValueError,'core-module-closure'):
            bundle.core_handlers_for_modules(binding.CORE_SQLITE_MODULE_NAMES-{'v5_server.business.h09_draw_rules'},new)

    def test_runtime_timezone_filename_with_plus_is_portable(self):
        value = "runtime/tcl/tcl8.6/tzdata/Etc/GMT+0"
        self.assertEqual(bundle._portable_relative(value), value)
        self.assertEqual(bundle._portable_relative("runtime/Doc/html/.buildinfo"), "runtime/Doc/html/.buildinfo")
        for unsafe in ("runtime/../GMT+0", "runtime/C:/GMT+0", "runtime/GMT+0 "):
            with self.subTest(path=unsafe), self.assertRaises(ValueError):
                bundle._portable_relative(unsafe)

    def fixture_context(self, base: Path, destination: Path) -> dict:
        source_root = base / "sources"
        source_root.mkdir()
        profile_path = base / "profile.fixture"
        store_path = base / "store.fixture"
        profile_path.write_bytes(b"synthetic profile input")
        store_path.write_bytes(b"synthetic store input")

        def put(relative: str, raw: bytes) -> dict:
            path = source_root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
            return {"source": path, "sha256": _sha(raw), "size": len(raw)}

        launch_paths = ("tools/lab/run_local_service.py", "tools/lab/start-current-user-client.ps1")
        launch = {path: put(path, ("launch:" + path).encode("ascii")) for path in launch_paths}
        module_name = "v5_server.business.h07_local_initialization"
        module_relative = "v5_server/business/h07_local_initialization.py"
        module = put(module_relative, b"# fixture module\n")
        bootstrap = put("v5_server/bootstrap/phase_runtime.py", b"# fixture bootstrap\n")
        runtime_base = source_root / "runtime"
        python = put("runtime/python.exe", b"synthetic-python-runtime")
        site = put("runtime/Lib/site.py", b"# fixture runtime library\n")
        lock_raw = json.dumps({
            "format_version": 1, "implementation": "CPython", "python": "3.x",
            "installed_dependencies": [], "site_enabled": False,
        }, sort_keys=True).encode("ascii")
        lock = put("runtime/lock.json", lock_raw)
        artifacts = {}
        for role in bundle.PUBLIC_ARTIFACT_ROLES:
            artifacts[role] = put(f"public/{role}.json", (role + " public fixture").encode("ascii"))
        broker = put("native/broker.exe", b"synthetic broker")
        adapter = put("native/adapter.dll", b"synthetic adapter")
        extra = put("tools/deploy/fresh_save.py", b"# fixture helper\n")
        qualification = json.dumps({
            "format_version": 1, "tuple": "5.3.1-307-321",
            "artifact_sha256": {"broker.exe": broker["sha256"], "adapter.dll": adapter["sha256"]},
            "client_sha256": "a" * 64, "original_evidence_sha256": "b" * 64,
            "validation_items": ["current-user-game-admitted", "process-network-guard-passed"],
        }, sort_keys=True, separators=(",", ":")).encode("ascii")
        listeners = [
            {"capability": "sdk", "address": "127.0.0.1", "port": 19001},
            {"capability": "gateway", "address": "127.0.0.1", "port": 19002},
            {"capability": "authentication", "address": "127.0.0.1", "port": 19003},
            {"capability": "battle_udp", "address": "127.0.0.1", "port": 19004},
        ]
        handlers = {row["capability"]: [row["capability"] + "_handler"] for row in listeners}
        handlers['sdk'] = ['POST https://open.ys4fun.com/sdk-api/pass/user/login']
        handlers['gateway'] = [10038, 10050]
        approved = {
            "phase": "initialization", "entry": module_name, "listeners": listeners,
            "handlers": handlers,
        }
        return {
            "destination": destination,
            "app_root": source_root,
            "profile_path": profile_path,
            "store_path": store_path,
            "store_sha256": _sha(store_path.read_bytes()),
            "launch_paths": launch_paths,
            "launch_sources": {path: source_root / path for path in launch_paths},
            "launch_hashes": {path: launch[path]["sha256"] for path in launch_paths},
            "launch_updates": {},
            "profile": {"launch_files": {path: launch[path]["sha256"] for path in launch_paths}},
            "profile_sha256": _sha(profile_path.read_bytes()),
            "approved": approved,
            "modules": {module_name: {**module, "relative": module_relative}},
            "bootstrap": {**bootstrap, "target": "application/v5_server/bootstrap/phase_runtime.py"},
            "runtime": {
                "base": runtime_base,
                "inventory": {
                    "python.exe": {**python, "source": source_root / "runtime/python.exe"},
                    "Lib/site.py": {**site, "source": source_root / "runtime/Lib/site.py"},
                },
                "search_paths": [runtime_base / "python314.zip", runtime_base / "Lib", runtime_base],
                "lock_path": source_root / "runtime/lock.json",
                "lock_sha256": lock["sha256"],
            },
            "build": {
                "client_sha256": "a" * 64, "qualification_sha256": _sha(qualification),
                "qualification_raw": qualification,
                "files": {
                    "broker.exe": {"path": broker["source"], "sha256": broker["sha256"]},
                    "adapter.dll": {"path": adapter["source"], "sha256": adapter["sha256"]},
                },
            },
            "network_receipt": {"client_build": "baseline"},
            "artifacts": {
                role: {**row, "target": f"artifacts/{role}/{role}.json"}
                for role, row in artifacts.items()
            },
            "extra_rows": [{**extra, "target": "application/tools/deploy/fresh_save.py"}],
            "protected": [],
            "module_updates": {},
        }

    def make_plan(self, base: Path, destination: Path) -> dict:
        context = self.fixture_context(base, destination)
        with patch.object(bundle, "_validated_source_context", return_value=context):
            return bundle.build_portable_plan("unused-profile", "c" * 64,
                                              "unused-adapter-build", str(destination),
                                              extra_files={})

    def test_plan_is_path_free_and_does_not_write_destination(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            destination = base / "bundle"
            plan = self.make_plan(base, destination)
            self.assertFalse(destination.exists())
            manifest = plan["manifest"]
            self.assertEqual(manifest["format_version"], 1)
            self.assertEqual(manifest["runtime"]["root"], "runtime")
            self.assertEqual(manifest["runtime"]["search_paths"],
                             ["runtime/python314.zip", "runtime/Lib", "runtime"])
            self.assertEqual(manifest["runtime"]["lock"]["path"], "evidence/runtime-lock.json")
            self.assertIsNone(manifest["preset"])
            self.assertTrue(all("\\" not in row["path"] and not Path(row["path"]).is_absolute()
                                for row in manifest["files"]))
            self.assertNotIn(str(base), plan["manifest_raw"].decode("ascii"))
            self.assertEqual({row["role"] for row in manifest["files"]} - bundle.FILE_ROLES, set())

    def test_sqlite_bundle_plan_rechecks_header_without_hashing_database(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            context = self.fixture_context(base, base / "bundle")
            summary = {"verified": True, "revision": 9, "transactionCount": 123, "updatedAt": "2026-01-01T00:00:00+00:00"}
            context["sqlite_summary"] = summary
            context["store_sha256"] = None
            with patch.object(bundle, "_validated_source_context", return_value=context):
                plan = bundle.build_portable_plan("unused", "c" * 64, "unused", str(base / "bundle"))
            real_digest = bundle._IMPORTER.digest_file
            def safe_digest(path):
                self.assertNotEqual(Path(path), context["store_path"])
                return real_digest(path)
            with patch.object(bundle._IMPORTER, "digest_file", side_effect=safe_digest), \
                    patch.object(bundle, "_sqlite_summary", return_value=summary):
                bundle._assert_sources_unchanged(plan)
            with patch.object(bundle, "_sqlite_summary", return_value={**summary, "revision": 10}):
                with self.assertRaisesRegex(ValueError, "formal-store-changed-during-plan"):
                    bundle._assert_sources_unchanged(plan)

    def test_sqlite_bundle_contains_reviewed_runtime_and_helper_without_save(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            context = self.fixture_context(base, base / "bundle")
            for name, relative in bundle._IMPORTER.SQLITE_MODULE_PATHS.items():
                file = context["app_root"] / relative
                file.parent.mkdir(parents=True, exist_ok=True)
                raw = ("# " + name).encode("ascii")
                file.write_bytes(raw)
                context["modules"][name] = {"source": file, "sha256": _sha(raw), "relative": relative}
            helper = "tools/deploy/save_storage.py"
            helper_path = context["app_root"] / helper
            helper_path.parent.mkdir(parents=True, exist_ok=True)
            helper_path.write_bytes(b"# helper")
            context["launch_paths"] += (helper,)
            context["launch_sources"][helper] = helper_path
            context["launch_hashes"][helper] = _sha(b"# helper")
            context["sqlite_summary"] = {"verified": True, "revision": 1, "transactionCount": 0,
                                         "updatedAt": "2026-01-01T00:00:00Z"}
            context["store_sha256"] = None
            with patch.object(bundle, "_validated_source_context", return_value=context):
                plan = bundle.build_portable_plan("unused", "c" * 64, "unused", str(base / "bundle"))
            self.assertTrue(set(bundle._IMPORTER.SQLITE_MODULE_PATHS) <= set(plan["manifest"]["modules"]))
            self.assertIn("application/" + helper, plan["copies"])
            self.assertNotIn(context["store_path"], {row["source"] for row in plan["copies"].values()})

    def test_apply_creates_exclusive_bundle_and_verifies_exact_inventory(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            destination = base / "bundle"
            plan = self.make_plan(base, destination)
            result = bundle.apply_bundle_plan(plan)
            self.assertTrue(result["verified"])
            self.assertEqual(result["file_count"], len(plan["copies"]))
            self.assertEqual(bundle.verify_bundle(destination), result)

    def test_apply_rechecks_synthetic_profile_and_store_inputs(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            destination = base / "bundle"
            plan = self.make_plan(base, destination)
            (base / "store.fixture").write_bytes(b"changed store input")
            with self.assertRaisesRegex(ValueError, "formal-store-changed-during-plan"):
                bundle.apply_bundle_plan(plan)
            self.assertFalse(destination.exists())

    def test_manifest_rejects_traversal_and_private_roles(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            plan = self.make_plan(base, base / "bundle")
            manifest = json.loads(plan["manifest_raw"])
            manifest["files"][0]["path"] = "../outside"
            with self.assertRaises(ValueError):
                bundle.validate_manifest_shape(manifest)
            manifest = json.loads(plan["manifest_raw"])
            manifest["files"][0]["role"] = "sdk-token-response"
            with self.assertRaises(ValueError):
                bundle.validate_manifest_shape(manifest)

    def test_launch_update_parser_is_explicit_and_allowlisted(self):
        digest = "d" * 64
        relative = "tools/lab/local_service_binding.py"
        self.assertEqual(bundle.parse_launch_updates([f"{relative}={digest}"]),
                         {relative: digest})
        with self.assertRaises(ValueError):
            bundle.parse_launch_updates([f"{relative}={digest}", f"{relative}={digest}"])
        with self.assertRaises(ValueError):
            bundle.validate_launch_updates({"tools/other.py": digest}, (relative,))
        with self.assertRaises(ValueError):
            bundle.validate_launch_updates({relative: "bad"}, (relative,))

    def test_verify_rejects_tamper_and_unlisted_file(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            destination = base / "bundle"
            plan = self.make_plan(base, destination)
            bundle.apply_bundle_plan(plan)
            first = next(iter(plan["copies"].values()))
            (destination / first["path"]).write_bytes(b"tampered")
            with self.assertRaises(ValueError):
                bundle.verify_bundle(destination)
            (destination / first["path"]).write_bytes(first["source"].read_bytes())
            (destination / "unexpected.txt").write_bytes(b"unlisted")
            with self.assertRaises(ValueError):
                bundle.verify_bundle(destination)


if __name__ == "__main__":
    unittest.main()
