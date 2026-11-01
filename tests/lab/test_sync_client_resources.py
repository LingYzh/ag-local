from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
TOOL_PATH = REPOSITORY_ROOT / "tools/lab/sync-client-resources.py"
SPEC = importlib.util.spec_from_file_location("sync_client_resources", TOOL_PATH)
sync = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = sync
SPEC.loader.exec_module(sync)


def _make_client_root(root: Path, index_bytes: bytes,
                      voice_documents: dict | None = None) -> dict[str, str]:
    index_path = root / sync.INDEX_RELATIVE
    index_path.parent.mkdir(parents=True, exist_ok=True)
    index_path.write_bytes(index_bytes)
    voice_hashes = {}
    for namespace, metadata in sync.VOICE_INDEXES.items():
        language = metadata["language"]
        document = (voice_documents or {}).get(language, {
            "versionName": language,
            "version": 30700321,
            "size": metadata["package_size"],
            "assetHashList": [],
        })
        raw = json.dumps(document, separators=(",", ":")).encode("ascii")
        index_path = root / metadata["index_relative"]
        index_path.parent.mkdir(parents=True, exist_ok=True)
        index_path.write_bytes(raw)
        voice_hashes[namespace] = hashlib.sha256(raw).hexdigest()
    return voice_hashes


class SyncClientResourcesTests(unittest.TestCase):
    def test_index_rows_deduplicate_same_hash_and_reject_conflicting_sizes(self):
        digest = "a" * 32
        assets, row_count = sync._parse_assets({
            "assetHashList": [f"one/path.ys|{digest}|10", f"two/path.ys|{digest}|10"],
        })
        self.assertEqual(row_count, 2)
        self.assertEqual(len(assets), 1)
        self.assertEqual(assets[0]["relative_path"], f"a/a/{digest}.ys")
        self.assertEqual(assets[0]["logical_paths"], ["one/path.ys", "two/path.ys"])

        with self.assertRaisesRegex(sync.SyncError, "index-hash-size-conflict"):
            sync._parse_assets({
                "assetHashList": [f"one/path.ys|{digest}|10", f"two/path.ys|{digest}|11"],
            })
        with self.assertRaisesRegex(sync.SyncError, "resource-path-invalid"):
            sync._resource_file(Path("D:/client"), "../unknown.ys")

    def test_inventory_only_hashes_missing_target_candidates(self):
        payload = b"indexed bundle bytes"
        digest = hashlib.md5(payload).hexdigest()
        index_document = {
            "appVersion": 307,
            "versionName": "v5.3.1",
            "channel": 0,
            "buildCode": 321,
            "dlc": 0,
            "assetHashList": [f"sample/path.ys|{digest}|{len(payload)}"],
        }
        index_bytes = json.dumps(index_document, separators=(",", ":")).encode("ascii")
        index_sha = hashlib.sha256(index_bytes).hexdigest()

        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source"
            target = Path(directory) / "target"
            voice_hashes = _make_client_root(source, index_bytes)
            _make_client_root(target, index_bytes)
            relative = Path(digest[0]) / digest[1] / f"{digest}.ys"
            source_resource = source / sync.RESOURCE_RELATIVE / relative
            source_resource.parent.mkdir(parents=True)
            source_resource.write_bytes(payload)

            with (patch.object(sync, "SOURCE_ROOT", source),
                  patch.object(sync, "TARGET_ROOT", target)):
                inventory = sync.build_inventory(
                    source, target, expected_index_sha256=index_sha,
                    expected_voice_index_sha256=voice_hashes, check_processes=False
                )

            self.assertEqual(inventory["inventory_counts"]["target_missing"], 1)
            self.assertEqual(inventory["inventory_counts"]["copy_candidates"], 1)
            self.assertEqual(inventory["inventory_counts"]["copy_candidate_bytes"], len(payload))
            self.assertEqual(inventory["copy_candidates"][0]["source_sha256"],
                             hashlib.sha256(payload).hexdigest())

            target_resource = target / sync.RESOURCE_RELATIVE / relative
            target_resource.parent.mkdir(parents=True)
            target_resource.write_bytes(b"x" * len(payload))
            with (patch.object(sync, "SOURCE_ROOT", source),
                  patch.object(sync, "TARGET_ROOT", target),
                  patch.object(sync, "_hash_file", side_effect=AssertionError("existing file hashed"))):
                second = sync.build_inventory(
                    source, target, expected_index_sha256=index_sha,
                    expected_voice_index_sha256=voice_hashes, check_processes=False
                )
            self.assertEqual(second["inventory_counts"]["copy_candidates"], 0)
            self.assertEqual(second["inventory_counts"]["target_existing_correct_size_hash_not_rechecked"], 1)

    def test_copy_is_staged_verified_and_never_overwrites_existing_target(self):
        payload = b"small verified bundle"
        digest = hashlib.md5(payload).hexdigest()
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / f"{digest}.ys"
            target = Path(directory) / "target.ys"
            source.write_bytes(payload)
            candidate = {
                "relative_path": f"{digest[0]}/{digest[1]}/{digest}.ys",
                "expected_md5": digest,
                "expected_size": len(payload),
                "source_sha256": hashlib.sha256(payload).hexdigest(),
            }

            result = sync._copy_one(source, target, candidate)
            self.assertEqual(target.read_bytes(), payload)
            self.assertTrue(result["verified"])
            self.assertEqual(result["md5"], digest)
            self.assertEqual(result["sha256"], hashlib.sha256(payload).hexdigest())

            target.write_bytes(b"keep-existing")
            previous = target.read_bytes()
            with self.assertRaisesRegex(sync.SyncError, "target-already-exists"):
                sync._copy_one(source, target, candidate)
            self.assertEqual(target.read_bytes(), previous)

    def test_failed_stage_validation_removes_temporary_file(self):
        payload = b"source content does not match the pinned md5"
        digest = hashlib.md5(payload).hexdigest()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.ys"
            target = root / "target.ys"
            source.write_bytes(payload)
            candidate = {
                "namespace": "voice:ja",
                "relative_path": f"{digest[0]}/{digest[1]}/{digest}.ys",
                "expected_md5": "0" * 32,
                "expected_size": len(payload),
                "source_sha256": hashlib.sha256(payload).hexdigest(),
            }
            with self.assertRaisesRegex(sync.SyncError, "source-copy-validation-failed"):
                sync._copy_one(source, target, candidate)
            self.assertFalse(target.exists())
            self.assertEqual(list(root.glob("*.sync-stage-*.tmp")), [])

    def test_plan_hash_binds_roots_index_and_source_sha(self):
        candidate = [{
            "namespace": "windows",
            "index_sha256": "c" * 64,
            "relative_path": "a/b/" + "a" * 32 + ".ys",
            "expected_md5": "a" * 32,
            "expected_size": 1,
            "source_sha256": "b" * 64,
            "logical_paths": ["sample/path.ys"],
        }]
        indexes = {"windows": "c" * 64, "voice:ja": "d" * 64, "voice:zh": "e" * 64}
        first = sync._plan_hash(Path("D:/source"), Path("D:/target"), indexes, candidate)
        self.assertEqual(first, sync._plan_hash(Path("D:/source"), Path("D:/target"), indexes, candidate))
        self.assertNotEqual(first, sync._plan_hash(Path("D:/source"), Path("D:/other"), indexes, candidate))
        self.assertNotEqual(first, sync._plan_hash(
            Path("D:/source"), Path("D:/target"), {**indexes, "voice:ja": "f" * 64}, candidate
        ))
        voice_candidate = [{**candidate[0], "namespace": "voice:ja", "index_sha256": "d" * 64}]
        self.assertNotEqual(first, sync._plan_hash(
            Path("D:/source"), Path("D:/target"), indexes, voice_candidate
        ))

    def test_voice_assets_are_indexed_and_routed_by_language_namespace(self):
        main = json.dumps({
            "appVersion": 307, "versionName": "v5.3.1", "channel": 0,
            "buildCode": 321, "dlc": 0, "assetHashList": [],
        }, separators=(",", ":")).encode("ascii")
        payload = b"same hash can exist in separate resource namespaces"
        digest = hashlib.md5(payload).hexdigest()
        documents = {
            language: {
                "versionName": language,
                "version": 30700321,
                "size": metadata["package_size"],
                "assetHashList": [f"sample_{language}.acb|{digest}|{len(payload)}"],
            }
            for namespace, metadata in sync.VOICE_INDEXES.items()
            for language in (metadata["language"],)
        }
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source"
            target = Path(directory) / "target"
            voice_hashes = _make_client_root(source, main, documents)
            _make_client_root(target, main, documents)
            relative = Path(digest[0]) / digest[1] / f"{digest}.ys"
            for namespace in sync.VOICE_INDEXES:
                source_resource = source / sync._resource_root(namespace) / relative
                source_resource.parent.mkdir(parents=True, exist_ok=True)
                source_resource.write_bytes(payload)
            with (patch.object(sync, "SOURCE_ROOT", source),
                  patch.object(sync, "TARGET_ROOT", target)):
                inventory = sync.build_inventory(
                    source, target, expected_index_sha256=hashlib.sha256(main).hexdigest(),
                    expected_voice_index_sha256=voice_hashes, check_processes=False
                )
            self.assertEqual(inventory["inventory_counts"]["copy_candidates"], 2)
            self.assertEqual(
                {candidate["namespace"] for candidate in inventory["copy_candidates"]},
                {"voice:ja", "voice:zh"},
            )
            self.assertEqual(
                inventory["inventory_by_namespace"]["voice:ja"]["copy_candidates"], 1
            )
            self.assertEqual(
                inventory["inventory_by_namespace"]["voice:zh"]["copy_candidates"], 1
            )
            for namespace in sync.VOICE_INDEXES:
                self.assertEqual(
                    sync._resource_file(source, f"{digest[0]}/{digest[1]}/{digest}.ys", namespace),
                    source / sync._resource_root(namespace) / relative,
                )

    def test_client_exit_receipt_must_pair_start_and_zero_exit(self):
        with tempfile.TemporaryDirectory() as directory:
            logs = Path(directory)
            run_id = "123e4567-e89b-42d3-a456-426614174000"
            run = logs / f"initialization-login-{run_id}"
            run.mkdir()
            common = {
                "operationId": "operation",
                "runId": run_id,
                "instanceId": sync.SERVICE_INSTANCE,
                "manifestSha256": "a" * 64,
                "startedAt": "2026-10-23T00:00:00Z",
            }
            (run / "desktop-client-started.json").write_text(json.dumps(common), encoding="ascii")
            exited = {**common, "exitedAt": "2026-10-23T00:01:00Z", "exitCode": 0}
            receipt = run / "desktop-client-exited.json"
            receipt.write_text(json.dumps(exited), encoding="ascii")
            with patch.object(sync, "CLIENT_LOG_ROOT", logs):
                self.assertEqual(sync._validate_client_exit_receipt(receipt)["run_id"], run_id)
                exited["exitCode"] = 1
                receipt.write_text(json.dumps(exited), encoding="ascii")
                with self.assertRaisesRegex(sync.SyncError, "client-not-verified-exited"):
                    sync._validate_client_exit_receipt(receipt)

    def test_service_receipt_requires_graceful_close_and_closed_listener(self):
        with tempfile.TemporaryDirectory() as directory:
            receipt = Path(directory) / "controller-report.json"
            current = Path(directory) / "manual-service-current.json"
            report = {
                "instance": sync.SERVICE_INSTANCE,
                "passed": True,
                "shutdown_requested": True,
                "graceful_shutdown_exit_code": 0,
                "listener_closed_by_exclusive_bind": True,
                "client_started": False,
                "forced_termination": False,
            }
            receipt.write_text(json.dumps(report), encoding="ascii")
            current_report = {
                "instance": sync.SERVICE_INSTANCE,
                "status": "stopped",
                "passed": True,
                "graceful_shutdown_exit_code": 0,
                "shutdown_requested": True,
                "forced_termination": False,
            }
            current.write_text(json.dumps(current_report), encoding="ascii")
            with (patch.object(sync, "SERVICE_STOP_RECEIPT", receipt),
                  patch.object(sync, "MANUAL_SERVICE_CURRENT_RECEIPT", current)):
                self.assertEqual(sync._validate_service_stop_receipt(receipt)["instance"],
                                 sync.SERVICE_INSTANCE)
                report["forced_termination"] = True
                receipt.write_text(json.dumps(report), encoding="ascii")
                with self.assertRaisesRegex(sync.SyncError, "service-not-verified-stopped"):
                    sync._validate_service_stop_receipt(receipt)
                report["forced_termination"] = False
                receipt.write_text(json.dumps(report), encoding="ascii")
                current_report["status"] = "running"
                current.write_text(json.dumps(current_report), encoding="ascii")
                with self.assertRaisesRegex(sync.SyncError, "current-service-not-verified-stopped"):
                    sync._validate_service_stop_receipt(receipt)

    def test_exclusive_apply_receipt_never_overwrites(self):
        with tempfile.TemporaryDirectory() as directory:
            receipt = Path(directory) / "receipt.json"
            sync._write_json_exclusive(receipt, {"passed": True})
            previous = receipt.read_bytes()
            with self.assertRaisesRegex(sync.SyncError, "apply-receipt-already-exists"):
                sync._write_json_exclusive(receipt, {"passed": False})
            self.assertEqual(receipt.read_bytes(), previous)


if __name__ == "__main__":
    unittest.main()
