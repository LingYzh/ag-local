from contextlib import ExitStack, nullcontext
from http.client import BadStatusLine
from pathlib import Path
import io
import json
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from tools.lab import run_local_service as service


INSTANCE = "edf0193d-41b9-43c5-bd38-53d6989fcbef"
PROFILE = "a" * 64


class ServiceCliTests(unittest.TestCase):
    def test_busy_client_leaves_owned_service_running_until_the_next_stop(self):
        phase = Mock()
        phase.process.poll.return_value = None
        cli = service.CliConsole()
        lease = Mock(side_effect=[RuntimeError("client-lease-busy"), nullcontext()])
        runtime = SimpleNamespace(Lease=lease, ClientError=RuntimeError)
        with (ExitStack() as guards, patch.object(cli, "send") as send,
              patch("sys.stdin", io.StringIO("status\nstop\nstatus\nstop\n"))):
            result = service._cli_loop(cli, phase, runtime, Path("state"), "test-seed",
                                       lambda: {"state": "READY"}, guards)
        self.assertEqual(result, "command")
        self.assertEqual([call.args[0] for call in send.call_args_list],
                         ["status", "stop-blocked", "status"])
        self.assertEqual(send.call_args_list[1].kwargs, {"code": "client-lease-busy"})
        self.assertEqual(lease.call_count, 2)
        self.assertEqual(phase.status.call_count, 2)
        phase.close.assert_not_called()

    def test_standalone_diagnostics_only_prints_safe_fields_from_bound_run(self):
        with tempfile.TemporaryDirectory() as directory:
            control = Path(directory)
            output = control / ("initialization-login-manual-" + INSTANCE)
            output.mkdir()
            (output / "service-stderr.txt").write_text(json.dumps({
                "event": "phase_rejected", "phase": "initialization", "instance": INSTANCE,
                "code": "h05-local-mix-identity-window"}) + "\n", encoding="ascii")
            (output / "startup-timings.json").write_text(json.dumps({
                "version": 1, "durations_ms": {"phase_start": 15, "private": "hidden"},
                "failed_stage": "phase_start"}), encoding="ascii")
            record = {"instance": INSTANCE, "output": str(output), "profile_sha256": PROFILE,
                      "status": "failed", "failure_code": "owned-process-exited-before-signal",
                      "preview_code": "private payload"}
            (control / "manual-service-current.json").write_text(json.dumps(record), encoding="ascii")
            cli = Mock()
            with (patch.object(service, "load_profile", return_value=({"format_version": 4}, {}, b"", PROFILE)),
                  patch.object(service, "_deployment", return_value={"control_root": directory})):
                self.assertEqual(service._cli_inspect(Path("profile"), cli, "diagnostics"), 0)
            actual = cli.send.call_args.kwargs
            self.assertEqual(actual["state"], "failed")
            self.assertEqual(actual["rejectionCode"], "h05-local-mix-identity-window")
            self.assertEqual(actual["startup"]["failed_stage"], "phase_start")
            self.assertNotIn("preview_code", actual)
            self.assertNotIn("private", actual["startup"]["durations_ms"])

    def test_read_failure_keeps_owner_alive_to_process_verified_stop(self):
        phase = Mock()
        phase.process.poll.return_value = None
        phase.health.side_effect = BadStatusLine("invalid")
        cli = service.CliConsole()
        runtime = SimpleNamespace(Lease=Mock(return_value=nullcontext()), ClientError=RuntimeError)
        with (ExitStack() as guards, patch.object(cli, "send") as send,
              patch("sys.stdin", io.StringIO("status\nstop\n"))):
            result = service._cli_loop(cli, phase, runtime, Path("state"), "test-seed",
                                       lambda: {"state": "READY"}, guards)
        self.assertEqual(result, "command")
        send.assert_called_once_with("command-rejected", code="cli-service-status-unverified")
        runtime.Lease.assert_called_once()

    def test_purchase_submits_once_and_accepts_the_same_order_id_on_retry(self):
        phase, cli = Mock(), Mock()
        phase.gm.return_value = {"ok": True, "value": {"chargedFen": 0}}
        order_id = "f23c8083-0711-4d74-a0da-d705718f5910"
        for _ in range(2):
            service._cli_order(cli, phase, "buy 4171001 " + order_id)
        for call in phase.gm.call_args_list:
            self.assertEqual(call.args[1], {"action": "order", "operation": "purchase",
                                            "orderId": order_id, "productId": 4171001})
        cli.send.assert_any_call("order-receipt", ok=True, value={"chargedFen": 0})
        service._cli_order(cli, phase, "buy 4171001 malformed")
        self.assertEqual(phase.gm.call_count, 2)
        cli.send.assert_called_with("command-rejected", code="cli-order-id-invalid")

    def test_preview_reports_structured_inner_error(self):
        result = SimpleNamespace(returncode=1, stdout='{"error":"certificate-untrusted"}\n')
        with patch.object(service.subprocess, "run", return_value=result):
            with self.assertRaisesRegex(service.ServiceError, "client-launcher-preview-failed") as error:
                service._preview_launcher()
        self.assertEqual(error.exception.preview_code, "certificate-untrusted")


if __name__ == "__main__":
    unittest.main()
