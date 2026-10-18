from __future__ import annotations

import contextlib
import hashlib
import io
import json
from pathlib import Path
import socket
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from tools.lab import run_local_service as service


INSTANCE = "123e4567-e89b-42d3-a456-426614174000"
MANIFEST_HASH = "a" * 64
FALSE_FLAGS = {
    "sdk_passed": False,
    "business_passed": False,
    "business_acceptance": False,
    "hall_passed": False,
}


def _event(name, **overrides):
    value = {
        "event": name,
        "instance": INSTANCE,
        "manifest_sha256": MANIFEST_HASH,
        "mode": service.MODE,
        "capabilities": list(service.CAPABILITIES),
        **FALSE_FLAGS,
    }
    value.update(overrides)
    return value


class FakeInput:
    def __init__(self):
        self.lines = []
        self.closed = False

    def write(self, value):
        self.lines.append(value)

    def flush(self):
        pass

    def close(self):
        self.closed = True


class FakeProcess:
    def __init__(self):
        self.stdin = FakeInput()
        self.stdout = io.StringIO()
        self.returncode = None
        self.wait_called = False

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        self.wait_called = True
        self.returncode = 0
        return 0

    def kill(self):
        raise AssertionError("kill must never be used")

    def terminate(self):
        raise AssertionError("terminate must never be used")


class RunLocalServiceTests(unittest.TestCase):
    def test_json_rejects_duplicate_keys_nonfinite_numbers_and_bad_utf8(self):
        cases = (
            (b'{"token":"first","token":"dummy-secret"}', "duplicate-json-key"),
            (b'{"value":NaN}', "invalid-json-number"),
            (b'{"value":\xff}', "invalid-json"),
        )
        for raw, code in cases:
            with self.subTest(code=code), self.assertRaises(service.ServiceError) as caught:
                service._json(raw)
            self.assertEqual(str(caught.exception), code)

    def test_verified_file_rejects_hash_drift(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "approved.json"
            path.write_bytes(b'{"approved":true}')
            spec = {"path": str(path), "sha256": hashlib.sha256(b"different").hexdigest()}
            with self.assertRaises(service.ServiceError) as caught:
                service._verified(spec)
            self.assertEqual(str(caught.exception), "approved-file-changed")

    def test_busy_port_is_rejected_without_closing_external_socket(self):
        listener = socket.socket()
        try:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
            with self.assertRaises(service.ServiceError) as caught:
                service.assert_ports_free([{"address": "127.0.0.1", "port": port}])
            self.assertEqual(str(caught.exception), "service-port-in-use")
            self.assertNotEqual(listener.fileno(), -1)
            self.assertEqual(listener.getsockname(), ("127.0.0.1", port))
        finally:
            listener.close()

    def test_owned_phase_accepts_exact_ready_and_status_identity(self):
        phase = service.OwnedPhase({}, {"sha256": MANIFEST_HASH}, Path("unused"), INSTANCE)
        phase.process = FakeProcess()
        phase.events.put(_event("ready"))
        phase.events.put(_event("status"))
        phase.events.put(_event("status"))
        self.assertEqual(phase.expect("ready"), _event("ready"))
        self.assertEqual(phase.expect("status"), _event("status"))
        self.assertEqual(phase.status(), _event("status"))
        self.assertEqual(json.loads(phase.process.stdin.lines[0])["command"], "status")

    def test_owned_phase_rejects_wrong_order_and_mismatched_contract(self):
        wrong_order = service.OwnedPhase({}, {"sha256": MANIFEST_HASH}, Path("unused"), INSTANCE)
        wrong_order.events.put(_event("status"))
        with self.assertRaises(service.ServiceError) as caught:
            wrong_order.expect("ready")
        self.assertEqual(str(caught.exception), "private-lifecycle-order-invalid")

        wrong_contract = service.OwnedPhase({}, {"sha256": MANIFEST_HASH}, Path("unused"), INSTANCE)
        wrong_contract.events.put(_event("ready", instance="123e4567-e89b-42d3-a456-426614174001"))
        with self.assertRaises(service.ServiceError) as caught:
            wrong_contract.expect("ready")
        self.assertEqual(str(caught.exception), "private-lifecycle-identity-invalid")

        wrong_contract.events.put(_event("ready", manifest_sha256="b" * 64))
        with self.assertRaises(service.ServiceError) as caught:
            wrong_contract.expect("ready")
        self.assertEqual(str(caught.exception), "private-lifecycle-contract-invalid")

    def test_close_checks_status_then_stopped_exit_eof_stderr_and_bind(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            (output / "service-stderr.txt").write_bytes(b"")
            process = FakeProcess()
            phase = service.OwnedPhase({"listeners": []}, {"sha256": MANIFEST_HASH}, output, INSTANCE)
            phase.process = process
            phase.process.stdout = io.StringIO(
                json.dumps(_event("status")) + "\n" + json.dumps(_event("stopped")) + "\n"
            )
            phase.stderr = (output / "service-stderr.txt").open("ab")
            phase.journal = io.StringIO()
            phase.verified = True
            phase.thread = threading.Thread(target=phase._pump)
            phase.thread.start()
            phase.thread.join(timeout=2)
            self.assertFalse(phase.thread.is_alive(), "event pump should finish at stdout EOF")
            with patch.object(service, "assert_ports_free") as bind_check:
                phase.close()

            commands = [json.loads(line)["command"] for line in process.stdin.lines]
            self.assertEqual(commands, ["status", "shutdown"])
            self.assertTrue(process.wait_called)
            self.assertFalse(phase.thread.is_alive())
            self.assertTrue(phase.stopped)
            self.assertEqual(process.returncode, 0)
            self.assertTrue(process.stdin.closed)
            self.assertEqual((output / "service-stderr.txt").stat().st_size, 0)
            bind_check.assert_called_once_with([])

    def test_main_generic_failure_hides_exception_text(self):
        token = "dummy-private-token-value"
        stdout = io.StringIO()
        stderr = io.StringIO()
        with patch.object(sys, "argv", ["run_local_service.py", "--profile", "unused.json"]), \
                patch.object(service, "run", side_effect=RuntimeError(token)), \
                contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            result = service.main()
        self.assertEqual(result, 1)
        self.assertNotIn(token, stdout.getvalue() + stderr.getvalue())
        self.assertIn("RuntimeError", stderr.getvalue())
        self.assertIn("private run directory", stderr.getvalue())

    def test_main_service_error_prints_only_fixed_code(self):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with patch.object(sys, "argv", ["run_local_service.py", "--profile", "unused.json"]), \
                patch.object(service, "run", side_effect=service.ServiceError("approved-file-changed")), \
                contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            result = service.main()
        self.assertEqual(result, 1)
        self.assertEqual(stderr.getvalue(), "Local service unavailable: approved-file-changed.\n")

    def test_build_arguments_uses_only_approved_artifact_paths_and_has_prepare_contract(self):
        role_names = {
            "local_seed": "local_sdk_cache_seed", "token_response": "sdk_token_response",
            "mix_identity": "local_mix_identity", "session_config": "local_session_config",
            "certificate": "base_tls_certificate_pem", "private_key": "base_tls_private_key_pem",
            "base_response": "sdk_base_response", "open_certificate": "open_tls_certificate_pem",
            "open_private_key": "open_tls_private_key_pem", "update_response": "sdk_update_response",
            "resource_index": "sdk_resource_index",
            **{name: name for name in (
                "schema", "voice_package_list", "voice_hash_ja", "voice_hash_zh", "content_config",
                "seed", "login_plan", "settings_store_config", "navigation_catalog", "progression_catalog",
            )},
        }
        approved = {
            "artifacts": {
                role: {"path": f"D:/approved/{role}.dat", "sha256": "c" * 64}
                for role in set(role_names.values())
            },
            "listeners": [
                {"capability": "sdk", "port": 12001},
                {"capability": "gateway", "port": 12002},
                {"capability": "authentication", "port": 12003},
            ],
        }
        profile = {"python": {"path": "D:/venv/python.exe", "sha256": "d" * 64}, "ttl_seconds": 900}
        template = {"certificate_der_sha256": "e" * 64, "open_certificate_der_sha256": "f" * 64}
        args = service.build_arguments(profile, approved, template, Path("D:/private/output"))

        prepare_paths = (
            "python", "output", "local_seed", "certificate", "private_key", "base_response",
            "open_certificate", "open_private_key", "update_response", "resource_index", "token_response",
            "mix_identity", "schema", "session_config", "voice_package_list", "voice_hash_ja",
            "voice_hash_zh", "content_config", "seed", "login_plan", "settings_store_config",
            "navigation_catalog", "progression_catalog",
        )
        for name in prepare_paths:
            with self.subTest(argument=name):
                self.assertTrue(hasattr(args, name))
        self.assertEqual(str(args.local_seed), "D:\\approved\\local_sdk_cache_seed.dat")
        self.assertEqual(str(args.python), "D:\\venv\\python.exe")
        self.assertEqual((args.port, args.gateway_port, args.game_port), (12001, 12002, 12003))
        self.assertEqual(args.mode, service.MODE)
        self.assertFalse(args.self_test)
        for name in (
            "python_sha256", "certificate_der_sha256", "open_certificate_der_sha256", "base_response_sha256",
            "update_response_sha256", "resource_index_sha256", "token_response_sha256", "mix_identity_sha256",
            "session_config_sha256", "content_config_sha256", "seed_sha256", "login_plan_sha256",
            "settings_store_config_sha256", "navigation_catalog_sha256", "progression_catalog_sha256",
        ):
            self.assertTrue(hasattr(args, name), name)


if __name__ == "__main__":
    unittest.main()
