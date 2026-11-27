import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import types
import unittest
import sys
from unittest.mock import patch
import uuid


ROOT = Path(__file__).resolve().parents[2]
IMPORTER_PATH = ROOT / "tools/deploy/import_current_user_instance.py"
SPEC = importlib.util.spec_from_file_location("import_current_user_instance", IMPORTER_PATH)
IMPORTER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(IMPORTER)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def write(path, raw):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return path


def json_bytes(value):
    return (json.dumps(value, indent=2, ensure_ascii=True) + "\n").encode("utf-8")


class CurrentUserImporterTests(unittest.TestCase):
    def test_published_module_upgrades_require_complete_new_closure(self):
        from tools.lab.local_service_binding import (CORE_SQLITE_MODULE_NAMES, CURRENT_SQLITE_MODULE_NAMES,
            PRE_ACTUAL_LOGIN_SQLITE_MODULE_NAMES, CURRENT_MODULE_NAMES, PRE_BIRTHDAY_MAIL_SQLITE_MODULE_NAMES)
        expected={name:name.replace('.','/')+'.py' for name in CORE_SQLITE_MODULE_NAMES}
        for source in (CURRENT_MODULE_NAMES,PRE_ACTUAL_LOGIN_SQLITE_MODULE_NAMES,CURRENT_SQLITE_MODULE_NAMES):
            selected,added=IMPORTER.select_source_modules(expected,source,{})
            self.assertEqual(set(selected),set(source));self.assertEqual(added,set())
            missing=set(expected)-set(source)
            selected,added=IMPORTER.select_source_modules(expected,source,{name:'a'*64 for name in missing},allow_upgrade=True)
            self.assertEqual(set(selected),set(expected));self.assertEqual(added,missing)
            with self.assertRaisesRegex(ValueError,'workspace-module-upgrade-incomplete'):
                IMPORTER.select_source_modules(expected,source,{next(iter(missing)):'a'*64},allow_upgrade=True)
        self.assertEqual(len(PRE_BIRTHDAY_MAIL_SQLITE_MODULE_NAMES), 317)
        selected, added = IMPORTER.select_source_modules(expected, PRE_BIRTHDAY_MAIL_SQLITE_MODULE_NAMES, {}, allow_upgrade=True)
        self.assertEqual(set(selected), PRE_BIRTHDAY_MAIL_SQLITE_MODULE_NAMES)
        self.assertEqual(added, set())
        missing = set(expected) - PRE_BIRTHDAY_MAIL_SQLITE_MODULE_NAMES
        selected, added = IMPORTER.select_source_modules(expected, PRE_BIRTHDAY_MAIL_SQLITE_MODULE_NAMES,
                                                          {name: 'a' * 64 for name in missing}, allow_upgrade=True)
        self.assertEqual(set(selected), set(expected))
        self.assertEqual(added, missing)
        from tools.lab.local_service_binding import PRE_BIRTHDAY_SQLITE_MODULE_NAMES
        self.assertEqual(len(PRE_BIRTHDAY_SQLITE_MODULE_NAMES), 316)
        selected, added = IMPORTER.select_source_modules(expected, PRE_BIRTHDAY_SQLITE_MODULE_NAMES, {}, allow_upgrade=True)
        self.assertEqual(set(selected), PRE_BIRTHDAY_SQLITE_MODULE_NAMES)
        self.assertEqual(added, set())
        missing = set(expected) - PRE_BIRTHDAY_SQLITE_MODULE_NAMES
        selected, added = IMPORTER.select_source_modules(expected, PRE_BIRTHDAY_SQLITE_MODULE_NAMES,
                                                          {name: 'a' * 64 for name in missing}, allow_upgrade=True)
        self.assertEqual(set(selected), set(expected))
        self.assertEqual(added, missing)
        with self.assertRaisesRegex(ValueError, 'workspace-module-upgrade-incomplete'):
            IMPORTER.select_source_modules(expected, PRE_BIRTHDAY_SQLITE_MODULE_NAMES,
                                           {'v5_server.business.h09_birthday_mail': 'a' * 64}, allow_upgrade=True)
        unknown=set(CURRENT_SQLITE_MODULE_NAMES)-{'v5_server.business.h07_navigation'}
        with self.assertRaisesRegex(ValueError,'workspace-source-contract-mismatch'):
            IMPORTER.select_source_modules(expected,unknown,{},allow_upgrade=True)

    def test_sqlite_reader_limits_output(self):
        self.assertEqual(IMPORTER._run_sqlite_reader([sys.executable, "-c", "print('ok')"]).strip(), b"ok")
        with self.assertRaisesRegex(ValueError, "sqlite-reference-invalid"):
            IMPORTER._run_sqlite_reader([sys.executable, "-c", "print('x' * 20000)"])

    def test_sqlite_reference_checks_pins_and_never_reads_store_bytes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            helper = write(root / "application/tools/deploy/save_storage.py", b"pinned helper")
            interpreter = write(root / "python.exe", b"pinned interpreter")
            save = write(root / "active.sqlite3", b"must not hash")
            profile = {"format_version": 4, "store_kind": "sqlite-events-v1", "store_path": str(save),
                       "launch_files": {"tools/deploy/save_storage.py": sha(helper.read_bytes())},
                       "python": {"path": str(interpreter), "sha256": sha(interpreter.read_bytes())}}
            result = {"verified": True, "revision": 3, "transactionCount": 22, "updatedAt": "2026-01-01T00:00:00Z"}
            original_digest = IMPORTER.digest_file
            def guarded(path):
                self.assertNotEqual(Path(path), save)
                return original_digest(path)
            with patch.object(IMPORTER, "digest_file", side_effect=guarded), \
                    patch.object(IMPORTER, "_run_sqlite_reader", return_value=json_bytes(result)):
                self.assertEqual(result, IMPORTER.inspect_sqlite_reference(
                    root / "profile.json", "1" * 64, profile, root / "application"))
            profile["launch_files"]["tools/deploy/save_storage.py"] = "0" * 64
            with self.assertRaisesRegex(ValueError, "sqlite-helper-pin-invalid"):
                IMPORTER.inspect_sqlite_reference(root / "profile.json", "1" * 64, profile, root / "application")

    def test_current_layout_matches_deployment_reader_and_excludes_legacy_fields(self):
        deployment_path = ROOT / "tools/lab/deployment_instance.py"
        namespace = types.ModuleType("deployment_instance_fixture")
        namespace.__file__ = str(deployment_path)
        raw = deployment_path.read_bytes()
        exec(compile(raw, str(deployment_path), "exec"), namespace.__dict__)
        self.assertEqual(IMPORTER.CURRENT_USER_FIELDS, namespace.CURRENT_USER_FIELDS)
        self.assertEqual(19, len(IMPORTER.CURRENT_USER_FIELDS))

        with tempfile.TemporaryDirectory() as temporary:
            source = self._legacy_layout(Path(temporary))
            layout = IMPORTER.make_current_layout(
                Path(temporary) / "out",
                source,
                "b3e2054d-efe1-4819-9c28-e1219329e68f",
                "S-1-5-21-1001",
            )
            self.assertEqual(IMPORTER.CURRENT_USER_FIELDS, set(layout))
            self.assertEqual(
                Path(layout["data_root"]) / "client-state" / layout["installation_id"],
                Path(layout["state_root"]),
            )
            self.assertEqual(
                "Software\\AGLocal\\Instances\\" + layout["installation_id"] + "\\PlayerPrefs",
                layout["registry_key"],
            )
            self.assertEqual(str(Path(layout["reference_root"]) / "prior"), layout["prior_run_directory"])
            self.assertTrue({
                "account_name", "account_profile", "account_ownership_path", "lab_root",
            }.isdisjoint(layout))

    def test_layout_rejects_incomplete_legacy_source_and_invalid_sid(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = self._legacy_layout(Path(temporary))
            source.pop("account_name")
            with self.assertRaisesRegex(ValueError, "legacy-deployment-invalid"):
                IMPORTER.make_current_layout(
                    Path(temporary) / "out",
                    source,
                    "b3e2054d-efe1-4819-9c28-e1219329e68f",
                    "S-1-5-21-1001",
                )
            source = self._legacy_layout(Path(temporary))
            with self.assertRaisesRegex(ValueError, "sid-invalid"):
                IMPORTER.make_current_layout(
                    Path(temporary) / "out",
                    source,
                    "b3e2054d-efe1-4819-9c28-e1219329e68f",
                    "AnnaC",
                )

    def test_destination_collision_and_original_low_namespace_separation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            existing = root / "existing"
            existing.mkdir()
            with self.assertRaisesRegex(ValueError, "destination-exists"):
                IMPORTER.validate_destination(str(existing))

            low_namespace = root / "low" / "yongshi" / "AetherGazer"
            destination = root / "low"
            with self.assertRaisesRegex(ValueError, "state-overlaps-original-game-namespace"):
                IMPORTER.assert_local_low_disjoint(
                    destination, destination / "data" / "client-state" / "id", low_namespace,
                )
            destination = root / "out"
            with self.assertRaisesRegex(ValueError, "state-overlaps-original-game-namespace"):
                IMPORTER.assert_local_low_disjoint(
                    destination, low_namespace / "new-state", low_namespace,
                )

    def test_release_build_artifact_hashes_and_evidence_binding(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            adapter_raw = b"synthetic adapter"
            broker_raw = b"synthetic broker"
            admission = {
                "format_version": 1,
                "adapterSha256": sha(adapter_raw),
                "labWarmPassed": True,
                "labColdPassed": True,
                "labCleanupPassed": True,
                "sourceSdkUnchanged": True,
                "sourcePrivatePrefsUnchanged": True,
                "ownedExitVerified": True,
                "formalSaveUnchanged": True,
            }
            admission_raw = json_bytes(admission)
            file_bytes = {
                "adapter.dll": adapter_raw,
                "broker.exe": broker_raw,
                "lab-admission.json": admission_raw,
                "test-probe.exe": b"synthetic probe",
                "build-pins.h": b"synthetic pins",
                "web-probe.dll": b"synthetic web probe",
            }
            for name, raw in file_bytes.items():
                write(root / name, raw)
            build_result = {
                "format_version": 1,
                "files": {name: sha(raw) for name, raw in file_bytes.items()},
                "sources": {"broker.cpp": "1" * 64},
                "currentUserGameAdmitted": True,
                "labAdmissionSha256": sha(admission_raw),
            }
            write(root / "build-result.json", json_bytes(build_result))
            result = IMPORTER.verify_adapter_build(str(root), "2" * 64)
            self.assertEqual(sha(adapter_raw), result["files"]["adapter.dll"]["sha256"])
            self.assertEqual(sha(broker_raw), result["files"]["broker.exe"]["sha256"])
            self.assertEqual(sha(admission_raw), result["lab_admission_sha256"])
            self.assertEqual(result["qualification_sha256"], sha(result["qualification_raw"]))
            self.assertNotIn(str(root), result["qualification_raw"].decode("utf-8"))
            (root / "broker.exe").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "adapter-build-file-hash-mismatch"):
                IMPORTER.verify_adapter_build(str(root), "2" * 64)

    def test_process_network_admission_hashes_every_input_without_copying_paths_to_qualification(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "build"
            root.mkdir()
            adapter_raw = b"synthetic adapter"
            broker_raw = b"synthetic broker"
            adapter_sha = sha(adapter_raw)
            lab_admission = {
                "format_version": 1,
                "adapterSha256": adapter_sha,
                "labWarmPassed": True,
                "labColdPassed": True,
                "labCleanupPassed": True,
                "sourceSdkUnchanged": True,
                "sourcePrivatePrefsUnchanged": True,
                "ownedExitVerified": True,
                "formalSaveUnchanged": True,
            }
            lab_raw = json_bytes(lab_admission)
            lab_path = write(root / "lab-admission.json", lab_raw)
            adapter_path = write(root / "adapter.dll", adapter_raw)
            broker_path = write(root / "broker.exe", broker_raw)
            evidence_root = Path(temporary) / "private-evidence"
            evidence_root.mkdir()
            inputs = []
            for index in range(4):
                evidence_path = write(evidence_root / f"proof-{index}.bin", f"proof-{index}".encode())
                inputs.append({"path": str(evidence_path), "sha256": sha(evidence_path.read_bytes())})
            network_admission = {
                "format_version": 1,
                "adapterSha256": adapter_sha,
                "processNetworkGuardPassed": True,
                "loopbackPassed": True,
                "nonLoopbackBlocked": True,
                "postExitNetworkUnchanged": True,
                "inputs": inputs,
                "review_note": "extra review metadata is permitted",
            }
            network_raw = json_bytes(network_admission)
            network_path = write(root / "network-admission.json", network_raw)
            files = {
                "adapter.dll": adapter_raw,
                "broker.exe": broker_raw,
                "lab-admission.json": lab_raw,
                "network-admission.json": network_raw,
            }
            build_result = {
                "format_version": 1,
                "files": {name: sha(raw) for name, raw in files.items()},
                "sources": {"broker.cpp": "1" * 64},
                "currentUserGameAdmitted": True,
                "labAdmissionSha256": sha(lab_raw),
                "processNetworkGuardPolicy": "process-loopback-v1",
                "networkAdmissionSha256": sha(network_raw),
            }
            write(root / "build-result.json", json_bytes(build_result))

            result = IMPORTER.verify_adapter_build(
                str(root), "2" * 64, require_process_network=True,
            )
            qualification_text = result["qualification_raw"].decode("utf-8")
            self.assertEqual(sha(network_raw), result["network_admission_sha256"])
            self.assertIn("process_network_policy", qualification_text)
            self.assertIn(sha(network_raw), qualification_text)
            self.assertNotIn(str(evidence_root), qualification_text)
            self.assertEqual(network_path, result["files"]["network-admission.json"]["path"])

            inputs[0]["sha256"] = "0" * 64
            network_raw = json_bytes(network_admission)
            network_path.write_bytes(network_raw)
            build_result["files"]["network-admission.json"] = sha(network_raw)
            build_result["networkAdmissionSha256"] = sha(network_raw)
            write(root / "build-result.json", json_bytes(build_result))
            with self.assertRaisesRegex(ValueError, "input-hash-mismatch"):
                IMPORTER.verify_adapter_build(str(root), "2" * 64, require_process_network=True)

    def test_lab_admission_accepts_truthful_formal_save_preservation_modes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            adapter_raw = b"synthetic adapter"
            broker_raw = b"synthetic broker"
            adapter_sha = sha(adapter_raw)
            write(root / "adapter.dll", adapter_raw)
            write(root / "broker.exe", broker_raw)
            base_admission = {
                "format_version": 1,
                "adapterSha256": adapter_sha,
                "labWarmPassed": True,
                "labColdPassed": True,
                "labCleanupPassed": True,
                "sourceSdkUnchanged": True,
                "sourcePrivatePrefsUnchanged": True,
                "ownedExitVerified": True,
            }

            def verify(formal_fields):
                admission = dict(base_admission, **formal_fields)
                admission_raw = json_bytes(admission)
                write(root / "lab-admission.json", admission_raw)
                build_result = {
                    "format_version": 1,
                    "files": {
                        "adapter.dll": sha(adapter_raw),
                        "broker.exe": sha(broker_raw),
                        "lab-admission.json": sha(admission_raw),
                    },
                    "sources": {"broker.cpp": "1" * 64},
                    "currentUserGameAdmitted": True,
                    "labAdmissionSha256": sha(admission_raw),
                }
                write(root / "build-result.json", json_bytes(build_result))
                return IMPORTER.verify_adapter_build(str(root), "2" * 64)

            unchanged = verify({"formalSaveUnchanged": True})
            self.assertIn("formal-save-unchanged", unchanged["qualification"]["validation_items"])
            self.assertNotIn("formal-save-preserved", unchanged["qualification"]["validation_items"])

            preserved = verify({
                "formalSaveUnchanged": False,
                "formalSavePreserved": True,
                "formalTransactionPrefixPreserved": True,
            })
            self.assertIn("formal-save-preserved", preserved["qualification"]["validation_items"])
            self.assertNotIn("formal-save-unchanged", preserved["qualification"]["validation_items"])

            for invalid_fields in (
                {"formalSaveUnchanged": False, "formalSavePreserved": True},
                {"formalSaveUnchanged": False, "formalTransactionPrefixPreserved": True},
                {"formalSaveUnchanged": False, "formalSavePreserved": True,
                 "formalTransactionPrefixPreserved": False},
            ):
                with self.assertRaisesRegex(ValueError, "lab-admission-check-failed"):
                    verify(invalid_fields)

    def test_planning_is_read_only_and_never_copies_the_formal_store(self):
        with tempfile.TemporaryDirectory() as temporary:
            fixture = self._planner_fixture(Path(temporary))
            before_store = fixture["store_path"].read_bytes()
            destination = fixture["destination"]
            with (
                patch.object(IMPORTER, "ROOT", fixture["workspace"]),
                patch.object(IMPORTER, "load_source_profile", return_value=fixture["source"]),
                patch.object(IMPORTER, "workspace_contract", return_value=(
                    IMPORTER.V3_LAUNCH_PATHS, fixture["expected_modules"], fixture["client_sha256"],
                )),
                patch.object(IMPORTER, "verify_runtime_inventory", return_value=fixture["runtime"]),
                patch.object(IMPORTER, "verify_adapter_build", return_value=fixture["adapter_build"]),
            ):
                plan = IMPORTER.build_import_plan(
                    str(fixture["profile_path"]), fixture["source"]["profile_sha256"],
                    str(destination), str(fixture["adapter_build"]["root"]),
                    sid="S-1-5-21-1001",
                    installation_id="b3e2054d-efe1-4819-9c28-e1219329e68f",
                    low_namespace=fixture["low_namespace"],
                )
                summary = IMPORTER.plan_summary(plan)
            self.assertFalse(destination.exists())
            self.assertEqual(before_store, fixture["store_path"].read_bytes())
            self.assertEqual(summary["store_sha256_before"], summary["store_sha256_after"])
            self.assertFalse(summary["writes_performed"])
            self.assertFalse(summary["service_or_client_started"])
            self.assertNotIn(str(fixture["store_path"]), json.dumps(summary))
            self.assertFalse(any(row["source"] == fixture["store_path"] for row in plan["copies"].values()))

    def test_workspace_module_drift_requires_an_explicit_exact_update_pin(self):
        with tempfile.TemporaryDirectory() as temporary:
            fixture = self._planner_fixture(Path(temporary))
            module_name, relative = next(iter(fixture["expected_modules"].items()))
            source_module = fixture["source"]["source_app"] / relative
            workspace_module = fixture["workspace"] / relative
            old_sha = sha(source_module.read_bytes())
            new_bytes = b"explicitly approved workspace module update"
            new_sha = sha(new_bytes)
            workspace_module.write_bytes(new_bytes)

            def plan_with(module_updates):
                with (
                    patch.object(IMPORTER, "ROOT", fixture["workspace"]),
                    patch.object(IMPORTER, "load_source_profile", return_value=fixture["source"]),
                    patch.object(IMPORTER, "workspace_contract", return_value=(
                        IMPORTER.V3_LAUNCH_PATHS, fixture["expected_modules"], fixture["client_sha256"],
                    )),
                    patch.object(IMPORTER, "verify_runtime_inventory", return_value=fixture["runtime"]),
                    patch.object(IMPORTER, "verify_adapter_build", return_value=fixture["adapter_build"]),
                ):
                    return IMPORTER.build_import_plan(
                        str(fixture["profile_path"]), fixture["source"]["profile_sha256"],
                        str(fixture["destination"]), str(fixture["adapter_build"]["root"]),
                        sid="S-1-5-21-1001",
                        installation_id="b3e2054d-efe1-4819-9c28-e1219329e68f",
                        low_namespace=fixture["low_namespace"],
                        module_updates=module_updates,
                    )

            with self.assertRaisesRegex(ValueError, "workspace-business-module-changed"):
                plan_with(None)

            plan = plan_with({module_name: new_sha})
            self.assertEqual(old_sha, sha(source_module.read_bytes()))
            self.assertEqual(new_sha, plan["module_hashes"][module_name])
            copied_module = plan["copies"][IMPORTER.os.path.normcase(
                str(fixture["destination"] / "application" / relative),
            )]
            self.assertEqual(workspace_module, copied_module["source"])
            expected_updates = [{
                "module": module_name,
                "old_sha256": old_sha,
                "new_sha256": new_sha,
            }]
            self.assertEqual(expected_updates, plan["approved_module_updates"])
            self.assertEqual(expected_updates, IMPORTER.plan_summary(plan)["approved_module_updates"])
            self.assertEqual(fixture["source"]["store_sha256"], plan["store_sha256"])
            self.assertFalse(fixture["destination"].exists())

            with self.assertRaisesRegex(ValueError, "module-update-sha-mismatch"):
                plan_with({module_name: "f" * 64})
            with self.assertRaisesRegex(ValueError, "module-update-unknown"):
                plan_with({"v5_server.business.unapproved": new_sha})
            with self.assertRaisesRegex(ValueError, "module-update-sha-invalid"):
                plan_with({module_name: "not-a-sha256"})

            argument = f"{module_name}={new_sha}"
            with self.assertRaisesRegex(ValueError, "module-update-duplicate"):
                IMPORTER.parse_module_updates([argument, argument])

    def test_process_network_plan_uses_selected_client_and_generates_bound_receipt(self):
        with tempfile.TemporaryDirectory() as temporary:
            fixture = self._planner_fixture(Path(temporary))
            selected_client = Path(temporary) / "official-client"
            selected_client.mkdir()
            write(selected_client / "AetherGazer.exe", b"supported synthetic client")
            receipt = {
                "format_version": 2,
                "policy": "process-loopback-v1",
                "client_root": str(selected_client),
                "client_build": "native-hotfix-20261020-307-321",
                "client_images": {"AetherGazer.exe": fixture["client_sha256"]},
                "adapter_sha256": fixture["adapter_build"]["files"]["adapter.dll"]["sha256"],
                "broker_sha256": fixture["adapter_build"]["files"]["broker.exe"]["sha256"],
                "configuration_lifetime": "owned-client-process",
            }
            receipt_raw = json_bytes(receipt)
            with (
                patch.object(IMPORTER, "ROOT", fixture["workspace"]),
                patch.object(IMPORTER, "load_source_profile", return_value=fixture["source"]),
                patch.object(IMPORTER, "workspace_contract", return_value=(
                    IMPORTER.V3_LAUNCH_PATHS, fixture["expected_modules"], fixture["client_sha256"],
                )),
                patch.object(IMPORTER, "verify_runtime_inventory", return_value=fixture["runtime"]),
                patch.object(IMPORTER, "verify_adapter_build", return_value=fixture["adapter_build"]),
                patch.object(IMPORTER, "_make_process_network_receipt", return_value=(receipt, receipt_raw)),
            ):
                plan = IMPORTER.build_import_plan(
                    str(fixture["profile_path"]), fixture["source"]["profile_sha256"],
                    str(fixture["destination"]), str(fixture["adapter_build"]["root"]),
                    sid="S-1-5-21-1001",
                    installation_id="b3e2054d-efe1-4819-9c28-e1219329e68f",
                    low_namespace=fixture["low_namespace"],
                    client_root=str(selected_client), process_network=True,
                )
            network_path = plan["layout"]["network_guard_path"]
            self.assertEqual(str(selected_client), plan["layout"]["client_root"])
            self.assertEqual(receipt_raw, plan["generated"][network_path])
            self.assertFalse(any(row["source"] == fixture["source"]["source_layout"]["network_guard_path"]
                                 for row in plan["copies"].values()))
            self.assertEqual(2, plan["adapter_manifest"]["format_version"])
            self.assertEqual(sha(receipt_raw), plan["adapter_manifest"]["network_policy"]["receipt_sha256"])
            self.assertEqual("process-loopback-v1", plan["adapter_manifest"]["network_policy"]["mode"])
            self.assertFalse(fixture["destination"].exists())

    def _legacy_layout(self, root):
        return {
            "format_version": 1,
            "installation_id": "1a3d4d10-135b-4ee6-80a3-4beff6649d7e",
            "strategy": "legacy-account",
            "application_root": str(root / "application"),
            "data_root": str(root / "data"),
            "control_root": str(root / "control"),
            "client_root": str(root / "client"),
            "client_logs_root": str(root / "client-logs"),
            "reference_root": str(root / "reference"),
            "lab_root": str(root),
            "runtime_root": str(root / "runtime"),
            "account_name": "AGLocalLab",
            "account_profile": str(root / "profile"),
            "account_ownership_path": str(root / "reference" / "ownership" / "account.json"),
            "network_guard_path": str(root / "reference" / "ownership" / "network.json"),
            "base_certificate_directory": str(root / "reference" / "ownership" / "base-certificate"),
            "open_certificate_directory": str(root / "reference" / "ownership" / "open-certificate"),
            "prior_summary_path": str(root / "reference" / "prior" / "summary.json"),
            "prior_run_directory": str(root / "reference" / "prior" / "run"),
        }

    def _planner_fixture(self, root):
        workspace = root / "workspace"
        source_root = root / "source"
        source_app = source_root / "application"
        source_control = source_root / "control"
        source_data = source_root / "data"
        source_reference = source_root / "reference"
        source_runtime = source_root / "runtime"
        client_root = root / "client"
        destination = root / "new-instance"
        for path in (workspace, source_app, source_control, source_data, source_reference,
                     source_runtime, client_root, root / "store-parent"):
            path.mkdir(parents=True, exist_ok=True)

        client_sha = write(client_root / "AetherGazer.exe", b"supported synthetic client")
        client_hash = sha(b"supported synthetic client")
        module_relative = "v5_server/business/test_module.py"
        bootstrap_relative = "v5_server/bootstrap/phase_runtime.py"
        schema_relative = "v5_server/artifacts/app307-resource321-static/schema.json"
        module_bytes = b"module bytes"
        bootstrap_bytes = b"bootstrap bytes"
        schema_bytes = b"schema bytes"
        write(workspace / module_relative, module_bytes)
        write(source_app / module_relative, module_bytes)
        write(workspace / bootstrap_relative, bootstrap_bytes)
        write(source_app / bootstrap_relative, bootstrap_bytes)
        write(workspace / schema_relative, schema_bytes)
        write(source_app / schema_relative, schema_bytes)

        for relative in IMPORTER.V3_LAUNCH_PATHS:
            write(workspace / Path(*relative.split("/")), ("launch:" + relative).encode("ascii"))
        for relative in IMPORTER.PROVENANCE_TOOLS:
            write(source_app / Path(*relative.split("/")), ("provenance:" + relative).encode("ascii"))

        guard_hashes = {}
        for name in IMPORTER.GUARD_NAMES:
            raw = ("guard:" + name).encode("ascii")
            write(source_data / name, raw)
            guard_hashes[name] = sha(raw)
        seed_raw = b"guard:local-sdk-cache-seed.json"
        seed_sha = sha(seed_raw)

        ownership_dir = source_reference / "ownership"
        base_cert = ownership_dir / "base-certificate"
        open_cert = ownership_dir / "open-certificate"
        prior = source_reference / "prior"
        prior_run = prior / "old-run"
        for directory in (ownership_dir, base_cert, open_cert, prior_run):
            directory.mkdir(parents=True, exist_ok=True)
        network_guard = write(ownership_dir / "network_guard_path.json", b"read-only network evidence")
        account_ownership = write(ownership_dir / "account_ownership.json", b"legacy evidence")
        cert_hashes = {}
        for directory, key in ((base_cert, "certificate_der_sha256"),
                               (base_cert, "trust_ownership_sha256"),
                               (open_cert, "open_certificate_der_sha256"),
                               (open_cert, "open_trust_ownership_sha256")):
            filename = "server-cert.cer" if "der" in key else "trust-ownership.json"
            raw = ("evidence:" + key).encode("ascii")
            write(directory / filename, raw)
            cert_hashes[key] = sha(raw)

        prior_rows = []
        for name in IMPORTER.PRIOR_NAMES:
            raw = ("prior:" + name).encode("ascii")
            write(prior_run / name, raw)
            digest = sha(raw)
            prior_rows.append({"name": name, "sha256": digest})
        summary_raw = json_bytes({"input_records": prior_rows})
        prior_summary = write(prior / "summary.json", summary_raw)

        artifacts_root = source_reference / "artifacts"
        probe_path = write(artifacts_root / "sdk-probe-config.json", b"{}")
        settings_path = write(artifacts_root / "settings-store-config.json", b"{}")
        seed_path = source_data / "local-sdk-cache-seed.json"
        schema_path = source_app / schema_relative
        module_path = source_app / module_relative
        bootstrap_path = source_app / bootstrap_relative
        artifact_specs = {
            "sdk_probe_config": {"path": str(probe_path), "sha256": sha(probe_path.read_bytes())},
            "settings_store_config": {"path": str(settings_path), "sha256": sha(settings_path.read_bytes())},
            "local_sdk_cache_seed": {"path": str(seed_path), "sha256": seed_sha},
            "schema": {"path": str(schema_path), "sha256": sha(schema_path.read_bytes())},
        }
        template_fields = [
            "format_version", "tuple", "address", "port", "instance_id", "manifest_sha256", "prior_run_id",
            "prior_summary_sha256", "probe_mode", "certificate_thumbprint", "certificate_der_sha256",
            "trust_ownership_sha256", "trust_tool_sha256", "base_response_sha256", "open_certificate_thumbprint",
            "open_certificate_der_sha256", "open_trust_ownership_sha256", "open_trust_tool_sha256",
            "update_response_sha256", "resource_index_sha256", "local_sdk_cache_seed_sha256", "local_seed_id",
            "cache_initializer_sha256", "sdk_token_response_sha256", "local_mix_identity_sha256",
            "local_session_config_sha256", "schema_sha256", "gateway_port", "game_port",
            "voice_package_list_sha256", "voice_hash_ja_sha256", "voice_hash_zh_sha256",
            "content_config_sha256", "seed_sha256", "login_plan_sha256", "settings_store_config_sha256",
            "navigation_catalog_sha256", "progression_catalog_sha256",
        ]
        template = {key: "0" * 64 for key in template_fields}
        template.update({
            "format_version": 1,
            "tuple": "5.3.1-307-321",
            "address": "127.0.0.1",
            "port": 0,
            "instance_id": "0" * 36,
            "manifest_sha256": "0" * 64,
            "prior_run_id": "0" * 36,
            "prior_summary_sha256": sha(summary_raw),
            "certificate_der_sha256": cert_hashes["certificate_der_sha256"],
            "trust_ownership_sha256": cert_hashes["trust_ownership_sha256"],
            "open_certificate_der_sha256": cert_hashes["open_certificate_der_sha256"],
            "open_trust_ownership_sha256": cert_hashes["open_trust_ownership_sha256"],
            "cache_initializer_sha256": sha((source_app / IMPORTER.PROVENANCE_TOOLS[0]).read_bytes()),
            "trust_tool_sha256": sha((source_app / IMPORTER.PROVENANCE_TOOLS[1]).read_bytes()),
            "open_trust_tool_sha256": sha((source_app / IMPORTER.PROVENANCE_TOOLS[2]).read_bytes()),
            "local_sdk_cache_seed_sha256": seed_sha,
            "local_seed_id": "9be2a27c-72c1-4d2b-8d31-891cd2e9d2ca",
            "schema_sha256": sha(schema_bytes),
        })
        template_raw = json_bytes(template)
        template_path = write(source_control / "client-plan-template.json", template_raw)

        runtime_exe = write(source_runtime / "python.exe", b"synthetic runtime executable")
        runtime_lock_raw = json_bytes({
            "format_version": 1, "implementation": "CPython", "python": "3.13.0",
            "installed_dependencies": [], "site_enabled": False,
        })
        runtime_lock = write(source_control / "runtime-lock.json", runtime_lock_raw)
        source_runtime.joinpath("Lib").mkdir()
        python_sha = sha(runtime_exe.read_bytes())
        runtime = {
            "base": source_runtime,
            "inventory": {"python.exe": {"sha256": python_sha, "source": runtime_exe,
                                         "size": runtime_exe.stat().st_size}},
            "total_size": runtime_exe.stat().st_size,
            "search_paths": [str(source_runtime / "Lib")],
            "lock_path": runtime_lock,
            "lock_sha256": sha(runtime_lock_raw),
            "lock_raw": runtime_lock_raw,
            "lock": json.loads(runtime_lock_raw),
        }

        old_layout = self._legacy_layout(source_root)
        old_layout.update({
            "application_root": str(source_app),
            "data_root": str(source_data),
            "control_root": str(source_control),
            "client_root": str(client_root),
            "client_logs_root": str(source_root / "client-logs"),
            "reference_root": str(source_reference),
            "lab_root": str(source_root),
            "runtime_root": str(source_runtime),
            "account_ownership_path": str(account_ownership),
            "network_guard_path": str(network_guard),
            "base_certificate_directory": str(base_cert),
            "open_certificate_directory": str(open_cert),
            "prior_summary_path": str(prior_summary),
            "prior_run_directory": str(prior_run),
        })

        module_sha = sha(module_bytes)
        bootstrap_sha = sha(bootstrap_bytes)
        approved = {
            "format_version": 3,
            "phase": "initialization",
            "entry": "v5_server.business.h07_local_initialization",
            "listeners": [],
            "handlers": {},
            "bootstrap": {"path": str(bootstrap_path), "sha256": bootstrap_sha},
            "modules": {
                "v5_server.business.test_module": {"path": str(module_path), "sha256": module_sha},
            },
            "artifacts": artifact_specs,
            "runtime": {"fixture": True},
        }
        source_profile_raw = b"fixture profile bytes"
        profile_path = write(source_control / "profile.json", source_profile_raw)
        approved_path = write(source_control / "approved" / "binding" / "phase-manifest.json", b"fixture approved")
        deployment_path = write(source_control / "deployment.json", b"fixture deployment")
        store_path = write(root / "store-parent" / "formal-store.bin", b"formal save sentinel")
        profile = {
            "format_version": 2,
            "python": {"path": str(runtime_exe), "sha256": python_sha},
            "approved_manifest": {"path": str(approved_path), "sha256": sha(approved_path.read_bytes())},
            "client_plan_template": {"path": str(template_path), "sha256": sha(template_raw)},
            "launch_files": {},
            "guard_hashes": guard_hashes,
            "data_root": str(source_data),
            "store_path": str(store_path),
            "ttl_seconds": None,
            "deployment_instance": {"path": str(deployment_path), "sha256": sha(deployment_path.read_bytes())},
        }
        source = {
            "profile_path": profile_path,
            "profile_raw": source_profile_raw,
            "profile_sha256": sha(source_profile_raw),
            "profile": profile,
            "approved_path": approved_path,
            "approved_sha256": sha(approved_path.read_bytes()),
            "approved": approved,
            "deployment_path": deployment_path,
            "deployment_sha256": sha(deployment_path.read_bytes()),
            "source_layout": old_layout,
            "template_raw": template_raw,
            "template": template,
            "source_control": source_control,
            "source_app": source_app,
            "source_data": source_data,
            "source_reference": source_reference,
            "source_runtime": source_runtime,
            "store_path": store_path,
            "store_sha256": sha(store_path.read_bytes()),
        }

        build_root = root / "adapter-build"
        build_root.mkdir()
        adapter_path = write(build_root / "adapter.dll", b"adapter bytes")
        broker_path = write(build_root / "broker.exe", b"broker bytes")
        build_result_path = write(build_root / "build-result.json", b"fixture build result")
        qualification_raw = json_bytes({"format_version": 1})
        adapter_build = {
            "root": build_root,
            "build_result_path": build_result_path,
            "build_result_sha256": sha(build_result_path.read_bytes()),
            "lab_admission_sha256": "4" * 64,
            "files": {
                "adapter.dll": {"path": adapter_path, "sha256": sha(adapter_path.read_bytes())},
                "broker.exe": {"path": broker_path, "sha256": sha(broker_path.read_bytes())},
            },
            "qualification": {"format_version": 1},
            "qualification_raw": qualification_raw,
            "qualification_sha256": sha(qualification_raw),
            "client_sha256": client_hash,
        }
        return {
            "workspace": workspace,
            "source": source,
            "destination": destination,
            "profile_path": profile_path,
            "store_path": store_path,
            "client_sha256": client_hash,
            "expected_modules": {"v5_server.business.test_module": module_relative},
            "runtime": runtime,
            "adapter_build": adapter_build,
            "low_namespace": root / "real-low" / "yongshi" / "AetherGazer",
        }


if __name__ == "__main__":
    unittest.main()
