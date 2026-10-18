#!/usr/bin/env python
"""Synthetic safety tests for the H05 SDK update sample extractor."""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = REPOSITORY_ROOT / "tools" / "evidence" / "extract_sdk_update_sample.py"
SPEC = importlib.util.spec_from_file_location("ag_local_sdk_update_extractor", MODULE_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("could not load SDK update extractor")
extractor = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = extractor
SPEC.loader.exec_module(extractor)


def make_capture(**overrides):
    capture = {
        "format_version": 1,
        "mode": "official_sdk_sample",
        "source_sha256": "a" * 64,
        "source_inputs": dict(extractor.EXPECTED_SOURCE_INPUTS),
        "normal_official_profile": True,
        "raw_log_private": True,
        "laboratory_acceptance": False,
        "network_or_trust_changes": False,
        "client_started": True,
    }
    capture.update(overrides)
    return capture


def make_item(index: int):
    item = {
        "createDate": 1791786000,
        "modifyDate": 1791786000,
        "sortWeight": 10 + index,
        "type": "noInstall" if index == 0 else "install",
        "version": "321" if index == 0 else "307",
        "versionName": "v5.3.1" if index == 0 else "307",
        "forceUpdate": False if index == 0 else True,
        "fileSize": 1024 + index,
        "disDate": 0,
        "downloadUrl": "https://cdn.example.invalid/private/index.bin?token=CANARY_URL_TOKEN",
        "platformType": "pc",
        "enableWhiteList": False,
        "enableFullPub": True,
        "enableGrayPub": False,
        "batchId": 5,
    }
    if index == 0:
        item.update({
            "matchedAppVersion": "307",
            "extraData": json.dumps({"assethash": extractor.ASSET_HASH_WITH_EXTENSION}, separators=(",", ":")),
            "assethash": extractor.ASSET_HASH_WITH_EXTENSION,
        })
    return item


def response_line(items=None):
    if items is None:
        items = [make_item(0), make_item(1)]
    return json.dumps({"errorCode": "0", "data": items}, separators=(",", ":")).encode("utf-8")


def callback_line(items=None, **overrides):
    if items is None:
        items = [make_item(0), make_item(1)]
    callback = {
        "code": 0,
        "callbackType": "UpdateInfoGet",
        "info1": json.dumps(items[0], separators=(",", ":")),
        "info2": json.dumps(items[1], separators=(",", ":")),
    }
    callback.update(overrides)
    return extractor.CALLBACK_PREFIX + b" " + json.dumps(callback, separators=(",", ":")).encode("utf-8")


class ExtractSdkUpdateSampleTests(unittest.TestCase):
    def extract(self, log, capture=None):
        return extractor.extract(log, make_capture() if capture is None else capture)

    def assert_rejected(self, log, capture=None, code=None):
        with self.assertRaises(extractor.ExtractionError) as raised:
            self.extract(log, capture)
        if code is not None:
            self.assertEqual(raised.exception.code, code)

    def test_extracts_exact_response_line_and_redacts_private_values(self):
        response = response_line()
        callback = callback_line()
        account_line = b'{"account":"CANARY_ACCOUNT","token":"CANARY_TOKEN","secret":"CANARY_SECRET"}'
        log = b"boot\n" + account_line + b"\n" + response + b"\r\n" + callback + b"\nend\n"

        result = self.extract(log)
        summary = result["public_summary"]

        self.assertEqual(result["response_bytes"], response)
        self.assertEqual(summary["response_line_number"], 3)
        self.assertEqual(summary["callback_line_number"], 4)
        self.assertEqual(summary["response_sha256"], hashlib.sha256(response).hexdigest())
        self.assertEqual(summary["callback_json_sha256"], hashlib.sha256(callback[len(extractor.CALLBACK_PREFIX) + 1:]).hexdigest())
        self.assertEqual(summary["mapping_verified"], True)
        public_text = json.dumps(summary, sort_keys=True)
        for canary in ("CANARY_ACCOUNT", "CANARY_TOKEN", "CANARY_SECRET", "CANARY_URL_TOKEN", "cdn.example.invalid", "private/index.bin"):
            self.assertNotIn(canary, public_text)
        self.assertEqual(summary["asset_index_filename"], extractor.ASSET_INDEX_FILENAME)
        self.assertEqual(summary["version_tuple"], {
            "matched_app_version": "307",
            "client_version": "307",
            "resource_version": "321",
            "platform": "pc",
        })

    def test_capture_flags_require_real_booleans_and_exact_capture_identity(self):
        for capture in (
            make_capture(client_started=1),
            make_capture(client_started="true"),
            make_capture(raw_log_private=False),
            make_capture(laboratory_acceptance=True),
            make_capture(network_or_trust_changes=1),
            make_capture(mode="laboratory"),
            make_capture(source_inputs={}),
        ):
            with self.subTest(capture=capture):
                self.assert_rejected(response_line() + b"\n" + callback_line(), capture, "capture-identity-invalid"
                                     if capture.get("mode") != "official_sdk_sample"
                                     and capture.get("source_inputs") != {}
                                     else None)

    def test_rejects_stale_tuple_and_reversed_items(self):
        wrong = [make_item(0), make_item(1)]
        wrong[0]["version"] = "320"
        self.assert_rejected(response_line(wrong) + b"\n" + callback_line(wrong), code="update-item-zero-tuple-invalid")

        numeric_version = [make_item(0), make_item(1)]
        numeric_version[0]["version"] = 321
        self.assert_rejected(response_line(numeric_version) + b"\n" + callback_line(numeric_version),
                             code="update-item-string-invalid")

        string_date = [make_item(0), make_item(1)]
        string_date[0]["createDate"] = "2026-10-12"
        self.assert_rejected(response_line(string_date) + b"\n" + callback_line(string_date),
                             code="update-item-integer-invalid")

        missing_asset_suffix = [make_item(0), make_item(1)]
        missing_asset_suffix[0]["assethash"] = extractor.ASSET_HASH
        missing_asset_suffix[0]["extraData"] = json.dumps({"assethash": extractor.ASSET_HASH}, separators=(",", ":"))
        self.assert_rejected(response_line(missing_asset_suffix) + b"\n" + callback_line(missing_asset_suffix),
                             code="update-item-zero-tuple-invalid")

        reversed_items = [make_item(1), make_item(0)]
        self.assert_rejected(response_line(reversed_items) + b"\n" + callback_line(reversed_items))

    def test_rejects_legacy_items_wrapper(self):
        wrapped = json.dumps({
            "errorCode": "0",
            "data": {"items": [make_item(0), make_item(1)]},
        }, separators=(",", ":")).encode("utf-8")
        self.assert_rejected(wrapped + b"\n" + callback_line(), code="update-response-data-invalid")

    def test_rejects_info_mismatch_failed_callback_and_callbacks_beyond_window(self):
        items = [make_item(0), make_item(1)]
        mismatched = callback_line(items, info1=json.dumps(make_item(1), separators=(",", ":")))
        self.assert_rejected(response_line(items) + b"\n" + mismatched, code="update-callback-mapping-invalid")

        failed = callback_line(items, code=1)
        self.assert_rejected(response_line(items) + b"\n" + failed, code="update-callback-code-invalid")

        delayed = response_line(items) + b"\n" + b"noise\n" * 10 + callback_line(items)
        self.assert_rejected(delayed, code="update-callback-count-invalid")

    def test_rejects_duplicate_callback_keys_and_boolean_numeric_callback_data(self):
        items = [make_item(0), make_item(1)]
        callback = callback_line(items)
        callback_json = callback[len(extractor.CALLBACK_PREFIX) + 1:]
        duplicate = callback_json.replace(b'"code":0', b'"code":0,"code":0', 1)
        self.assert_rejected(response_line(items) + b"\n" + extractor.CALLBACK_PREFIX + b" " + duplicate,
                             code="update-callback-json-invalid")

        wrong_numeric_type = [make_item(0), make_item(1)]
        wrong_numeric_type[0]["version"] = True
        self.assert_rejected(response_line(items) + b"\n" + callback_line(wrong_numeric_type),
                             code="update-callback-mapping-invalid")

    def test_rejects_boolean_in_numeric_response_fields(self):
        items = [make_item(0), make_item(1)]
        items[0]["fileSize"] = True
        self.assert_rejected(response_line(items) + b"\n" + callback_line(items),
                             code="update-item-integer-invalid")

    def test_rejects_duplicate_keys_nonfinite_values_and_multiple_pairs(self):
        duplicate = response_line().replace(b'"version":"321"', b'"version":"321","version":"321"', 1)
        self.assert_rejected(duplicate + b"\n" + callback_line(), code="update-response-json-invalid")

        nonfinite = response_line().replace(b'"forceUpdate":false', b'"forceUpdate":NaN', 1)
        self.assert_rejected(nonfinite + b"\n" + callback_line(), code="update-response-json-invalid")

        exponent_overflow = response_line().replace(b'"sortWeight":10', b'"sortWeight":1e9999', 1)
        self.assert_rejected(exponent_overflow + b"\n" + callback_line(), code="update-response-json-invalid")

        pair = response_line() + b"\n" + callback_line()
        self.assert_rejected(pair + b"\n" + pair, code="update-pair-count-invalid")

    def test_unrelated_duplicate_account_json_is_ignored(self):
        account = b'{"account":"CANARY_ACCOUNT","account":"CANARY_ACCOUNT_2","token":"CANARY_TOKEN"}'
        result = self.extract(account + b"\n" + response_line() + b"\n" + callback_line())
        self.assertTrue(result["public_summary"]["mapping_verified"])

    def test_rejects_log_utf8_and_byte_limit(self):
        self.assert_rejected(b"\xff", code="log-utf8-invalid")
        with self.assertRaises(extractor.ExtractionError) as raised:
            extractor.extract(b"x" * (extractor.MAX_LOG_BYTES + 1), make_capture())
        self.assertEqual(raised.exception.code, "log-byte-cap")

    def test_cli_checks_hashes_and_writes_only_new_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "repo"
            qa_base = root / "qa" / "h05" / "tls-startup-20261012-c"
            source_dir = root / "tools" / "lab"
            client_root = root / "client"
            private_run = Path(temporary) / "private-run"
            qa_base.mkdir(parents=True)
            source_dir.mkdir(parents=True)
            client_root.mkdir()
            private_run.mkdir()

            source_script = source_dir / "start-official-sdk-sample.ps1"
            source_script.write_bytes(b"synthetic capture source\n")
            source_hash = hashlib.sha256(source_script.read_bytes()).hexdigest()
            fake_pins = {}
            for index, relative_name in enumerate(extractor.EXPECTED_SOURCE_INPUTS):
                source_path = client_root.joinpath(*relative_name.split("\\"))
                source_path.parent.mkdir(parents=True, exist_ok=True)
                content = ("source-%d" % index).encode("ascii")
                source_path.write_bytes(content)
                fake_pins[relative_name] = hashlib.sha256(content).hexdigest()

            log = private_run / "Player.log"
            capture_path = private_run / "capture.json"
            log_bytes = response_line() + b"\n" + callback_line()
            log.write_bytes(log_bytes)
            capture = make_capture(source_sha256=source_hash, source_inputs=fake_pins)
            capture_path.write_text(json.dumps(capture), encoding="utf-8")
            output = qa_base / "run-a"
            argv = ["--log", str(log), "--capture", str(capture_path), "--expected-log-sha256",
                    hashlib.sha256(log_bytes).hexdigest(), "--output", str(output)]

            stdout = io.StringIO()
            stderr = io.StringIO()
            with mock.patch.object(extractor, "EXPECTED_SOURCE_INPUTS", fake_pins):
                with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                    result = extractor._run_cli(argv, repository_root=root, client_root=client_root)
            self.assertEqual(result, 0)
            self.assertEqual((output / "response.json").read_bytes(), response_line())
            report = json.loads((output / "report.json").read_text(encoding="utf-8"))
            self.assertTrue(report["source_inputs_verified"])
            self.assertEqual(report["public_summary"]["response_sha256"], hashlib.sha256(response_line()).hexdigest())

            stale_output = qa_base / "run-stale"
            stale_argv = list(argv)
            stale_argv[stale_argv.index("--expected-log-sha256") + 1] = "0" * 64
            stale_argv[stale_argv.index("--output") + 1] = str(stale_output)
            with mock.patch.object(extractor, "EXPECTED_SOURCE_INPUTS", fake_pins):
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(stderr):
                    stale_result = extractor._run_cli(stale_argv, repository_root=root, client_root=client_root)
            self.assertEqual(stale_result, 2)
            self.assertFalse(stale_output.exists())

            occupied = qa_base / "occupied"
            occupied.mkdir()
            sentinel = occupied / "keep.txt"
            sentinel.write_text("unchanged", encoding="ascii")
            overwrite_argv = list(argv)
            overwrite_argv[overwrite_argv.index("--output") + 1] = str(occupied)
            with mock.patch.object(extractor, "EXPECTED_SOURCE_INPUTS", fake_pins):
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(stderr):
                    overwrite_result = extractor._run_cli(overwrite_argv, repository_root=root, client_root=client_root)
            self.assertEqual(overwrite_result, 2)
            self.assertEqual(sentinel.read_text(encoding="ascii"), "unchanged")

            outside = Path(temporary) / "outside"
            outside_argv = list(argv)
            outside_argv[outside_argv.index("--output") + 1] = str(outside)
            with mock.patch.object(extractor, "EXPECTED_SOURCE_INPUTS", fake_pins):
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(stderr):
                    outside_result = extractor._run_cli(outside_argv, repository_root=root, client_root=client_root)
            self.assertEqual(outside_result, 2)
            self.assertFalse(outside.exists())

    def test_cli_rejects_stale_source_hash_before_output_creation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "repo"
            qa_base = root / "qa" / "h05" / "tls-startup-20261012-c"
            source_dir = root / "tools" / "lab"
            qa_base.mkdir(parents=True)
            source_dir.mkdir(parents=True)
            private_run = Path(temporary) / "private-run"
            private_run.mkdir()
            client_root = Path(temporary) / "client"
            client_root.mkdir()

            source_script = source_dir / "start-official-sdk-sample.ps1"
            source_script.write_bytes(b"actual source\n")
            fake_pins = {}
            for relative_name in extractor.EXPECTED_SOURCE_INPUTS:
                source_path = client_root.joinpath(*relative_name.split("\\"))
                source_path.parent.mkdir(parents=True, exist_ok=True)
                source_path.write_bytes(b"source")
                fake_pins[relative_name] = hashlib.sha256(b"source").hexdigest()
            log = private_run / "Player.log"
            capture_path = private_run / "capture.json"
            log_bytes = response_line() + b"\n" + callback_line()
            log.write_bytes(log_bytes)
            capture_path.write_text(json.dumps(make_capture(
                source_sha256="0" * 64,
                source_inputs=fake_pins,
            )), encoding="utf-8")
            output = qa_base / "should-not-exist"
            argv = ["--log", str(log), "--capture", str(capture_path), "--expected-log-sha256",
                    hashlib.sha256(log_bytes).hexdigest(), "--output", str(output)]

            with mock.patch.object(extractor, "EXPECTED_SOURCE_INPUTS", fake_pins):
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    result = extractor._run_cli(argv, repository_root=root, client_root=client_root)
            self.assertEqual(result, 2)
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
