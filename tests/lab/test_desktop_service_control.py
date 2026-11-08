from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from tools.lab import run_local_service as service


OWNER = "123e4567-e89b-42d3-a456-426614174000"
REQUEST = "123e4567-e89b-42d3-a456-426614174001"
MANIFEST_HASH = "a" * 64
PROFILE_HASH = "b" * 64


def _request(command="status", request_id=REQUEST, **overrides):
    value = {
        "version": 1,
        "ownerId": OWNER,
        "requestId": request_id,
        "command": command,
    }
    value.update(overrides)
    return value


def _line(value):
    return json.dumps(value, separators=(",", ":")).encode("utf-8") + b"\n"


class DesktopServiceControlTests(unittest.TestCase):
    def test_prestart_failure_waits_for_parent_pipe_eof(self):
        source = f"""
import importlib.util, sys
spec = importlib.util.spec_from_file_location('local_service', {str(REPOSITORY_ROOT / 'tools/lab/run_local_service.py')!r})
service = importlib.util.module_from_spec(spec)
spec.loader.exec_module(service)
def fail(profile, check, desktop):
    desktop.progress('checking')
    raise service.ServiceError('synthetic-prestart')
service.run = fail
sys.argv = ['run_local_service.py', '--profile', 'unused', '--desktop-control', {OWNER!r}]
raise SystemExit(service.main())
"""
        process = subprocess.Popen(
            [sys.executable, '-B', '-I', '-X', 'utf8', '-c', source],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        try:
            progress = json.loads(process.stdout.readline())
            failure = json.loads(process.stdout.readline())
            self.assertEqual(progress['stage'], 'checking')
            self.assertEqual(failure['code'], 'synthetic-prestart')
            time.sleep(0.1)  # Parent receives failure before closing its pipe.
            process.stdin.close()
            process.stdin = None
            stdout, stderr = process.communicate(timeout=5)
            self.assertEqual(process.returncode, 1)
            self.assertEqual(stdout, b'')
            self.assertEqual(stderr, b'')
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            for stream in (process.stdin, process.stdout, process.stderr):
                if stream is not None:
                    stream.close()

    def test_valid_status_and_shutdown_requests_queue_before_eof(self):
        control = service.DesktopControl(
            OWNER,
            io.StringIO((_line(_request()) + _line(_request("shutdown", "123e4567-e89b-42d3-a456-426614174002"))).decode()),
            io.StringIO(),
        )
        control._read_requests()

        self.assertFalse(control.error)
        self.assertTrue(control.closed)
        self.assertEqual(control.requests.qsize(), 2)
        self.assertEqual(control.requests.get_nowait()["command"], "status")
        self.assertEqual(control.requests.get_nowait()["command"], "shutdown")

    def test_invalid_requests_are_rejected_without_echoing_input(self):
        valid = _request()
        duplicate_id = _line(valid) + _line(valid)
        cases = {
            "wrong owner": _line(_request(ownerId="123e4567-e89b-42d3-a456-426614174099")),
            "wrong version": _line(_request(version=True)),
            "extra field": _line(_request(privateToken="dummy-secret")),
            "unknown command": _line(_request(command="restart")),
            "duplicate request UUID": duplicate_id,
            "duplicate JSON key": b'{"version":1,"ownerId":"' + OWNER.encode() + b'","requestId":"' + REQUEST.encode() + b'","command":"status","command":"shutdown"}\n',
            "nonfinite number": b'{"version":NaN,"ownerId":"' + OWNER.encode() + b'","requestId":"' + REQUEST.encode() + b'","command":"status"}\n',
            "oversized line": b" " * (service.MAX_CONTROL_BYTES + 1) + b"\n",
            "missing newline": _line(valid).rstrip(b"\n"),
        }
        for label, payload in cases.items():
            with self.subTest(case=label):
                output = io.StringIO()
                control = service.DesktopControl(OWNER, io.StringIO(payload.decode()), output)
                control._read_requests()
                self.assertTrue(control.error)
                self.assertTrue(control.closed)
                self.assertEqual(output.getvalue(), "")
                self.assertNotIn("dummy-secret", output.getvalue())

    def test_request_queue_is_bounded(self):
        requests = b"".join(
            _line(_request(request_id=f"123e4567-e89b-42d3-a456-{index:012d}"))
            for index in range(1, 34)
        )
        control = service.DesktopControl(OWNER, io.StringIO(requests.decode()), io.StringIO())
        control._read_requests()

        self.assertTrue(control.error)
        self.assertTrue(control.closed)
        self.assertEqual(control.requests.qsize(), 32)

    def test_parent_eof_fails_at_startup_safety_boundary(self):
        control = service.DesktopControl(OWNER, io.StringIO(""), io.StringIO())
        control._read_requests()

        with self.assertRaises(service.ServiceError) as caught:
            control.check_parent()
        self.assertEqual(str(caught.exception), "desktop-parent-closed")

    def test_broken_pipe_marks_control_closed_without_raising(self):
        class BrokenOutput:
            def write(self, _value):
                raise BrokenPipeError("dummy-private-output")

            def flush(self):
                pass

        control = service.DesktopControl(OWNER, io.StringIO(), BrokenOutput())
        self.assertFalse(control.send("progress", stage="stopping", at="2026-10-18T00:00:00+00:00"))
        self.assertTrue(control.output_closed)
        self.assertTrue(control.closed)
        self.assertFalse(control.send("stopped"))

    def test_response_is_strict_json_with_owner_and_request_correlation(self):
        output = io.StringIO()
        control = service.DesktopControl(OWNER, io.StringIO(), output)
        snapshot = {"state": "READY", "save": {"revision": 7}}

        control.respond(REQUEST, snapshot)
        raw = output.getvalue()
        self.assertTrue(raw.endswith("\n"))
        response = json.loads(raw)
        self.assertEqual(set(response), {"kind", "version", "ownerId", "requestId", "result"})
        self.assertEqual(response["kind"], "response")
        self.assertEqual(response["version"], 1)
        self.assertEqual(response["ownerId"], OWNER)
        self.assertEqual(response["requestId"], REQUEST)
        self.assertEqual(response["result"], {"ok": True, "value": snapshot})

    def test_snapshot_exposes_only_save_metadata_and_preserves_store_bytes(self):
        private_text = "dummy-account dummy-token private-business-body"
        config = {"format_version": 7, "binding": "synthetic-binding"}
        store = {
            "format_version": 7,
            "binding": "synthetic-binding",
            "revision": 12,
            "role_transactions": [{"synthetic": index} for index in range(3)],
            "private_payload": private_text,
        }
        manifest = {
            "artifacts": {"settings_store_config": {"path": "synthetic", "sha256": MANIFEST_HASH}},
            "listeners": [
                {"capability": "sdk", "address": "127.0.0.1", "port": 12001},
                {"capability": "gateway", "address": "127.0.0.1", "port": 12002},
                {"capability": "authentication", "address": "127.0.0.1", "port": 12003},
            ],
            "cwd": "synthetic-output",
        }
        binding = {"sha256": MANIFEST_HASH}
        with tempfile.TemporaryDirectory() as directory:
            store_path = Path(directory) / "synthetic-v7-store.json"
            before = json.dumps(store, separators=(",", ":")).encode()
            store_path.write_bytes(before)
            profile = {"store_path": str(store_path), "_desktop_profile_sha256": PROFILE_HASH}
            with patch.object(service, "_verified", return_value=json.dumps(config).encode()):
                snapshot = service._service_snapshot(
                    profile, manifest, binding, REQUEST, service.datetime.now(service.timezone.utc),
                    service.datetime.now(service.timezone.utc), "READY",
                )

            encoded = json.dumps(snapshot, sort_keys=True)
            for secret in ("dummy-account", "dummy-token", "private-business-body", "private_payload"):
                self.assertNotIn(secret, encoded)
            self.assertEqual(set(snapshot["save"]), {"verified", "revision", "transactionCount", "updatedAt"})
            self.assertEqual(snapshot["save"]["revision"], 12)
            self.assertEqual(snapshot["save"]["transactionCount"], 3)
            self.assertTrue(snapshot["save"]["verified"])
            self.assertEqual(store_path.read_bytes(), before)
            self.assertEqual(len(snapshot["listeners"]), 3)

    def test_snapshot_rejects_binding_mismatch_and_non_integer_revision(self):
        cases = (
            ({"format_version": 7, "binding": "wrong", "revision": 1, "role_transactions": []}, "store-metadata-invalid"),
            ({"format_version": 7, "binding": "synthetic-binding", "revision": True, "role_transactions": []}, "store-metadata-invalid"),
            ({"format_version": 7, "binding": "synthetic-binding", "revision": -1, "role_transactions": []}, "store-metadata-invalid"),
        )
        with tempfile.TemporaryDirectory() as directory:
            store_path = Path(directory) / "synthetic-v7-store.json"
            profile = {"store_path": str(store_path), "_desktop_profile_sha256": PROFILE_HASH}
            manifest = {
                "artifacts": {"settings_store_config": {"path": "synthetic", "sha256": MANIFEST_HASH}},
                "listeners": [],
                "cwd": "synthetic-output",
            }
            config = {"format_version": 7, "binding": "synthetic-binding"}
            for store, expected_code in cases:
                with self.subTest(store=store):
                    store_path.write_text(json.dumps(store), encoding="utf-8")
                    with patch.object(service, "_verified", return_value=json.dumps(config).encode()):
                        with self.assertRaises(service.ServiceError) as caught:
                            service._service_snapshot(
                                profile, manifest, {"sha256": MANIFEST_HASH}, REQUEST,
                                service.datetime.now(service.timezone.utc),
                                service.datetime.now(service.timezone.utc), "READY",
                            )
                    self.assertEqual(str(caught.exception), expected_code)

    def test_main_machine_failure_uses_fixed_code_and_hides_exception_text(self):
        secret = "dummy-private-profile-and-token"
        stdout = io.StringIO()
        stderr = io.StringIO()
        with patch.object(sys, "argv", ["run_local_service.py", "--profile", "unused.json", "--desktop-control", OWNER]), \
                patch.object(service, "run", side_effect=RuntimeError(secret)), \
                patch.object(service.DesktopControl, "start"), \
                contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            result = service.main()

        self.assertEqual(result, 1)
        self.assertEqual(stderr.getvalue(), "")
        self.assertNotIn(secret, stdout.getvalue())
        event = json.loads(stdout.getvalue())
        self.assertEqual(event, {
            "kind": "failure", "version": 1, "ownerId": OWNER,
            "code": "desktop-controller-failed",
        })


if __name__ == "__main__":
    unittest.main()
