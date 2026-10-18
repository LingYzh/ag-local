from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path
import runpy
import shutil
import socket
import sys
import tempfile
import time
import unittest
import uuid
from unittest.mock import patch

from v5_server.business import h06_service
from v5_server.business.h06_session import SCHEMA_SHA256, SERVER_TIME_VERIFY_ANCHOR
from v5_server.network.codec import Codec
from v5_server.network.framing import (
    ClientFrame,
    decode_server_frame,
    encode_client_frame,
)


ROOT = Path(__file__).resolve().parents[2]
QA_ROOT = ROOT / "qa"
SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
BUILDER_PATH = ROOT / "tools" / "runtime" / "build_phase_manifest.py"
PHASE_RUNTIME_PATH = ROOT / "v5_server" / "bootstrap" / "phase_runtime.py"

STARTUP_TIMEOUT = 120
EVENT_TIMEOUT = 12
IO_TIMEOUT = 12
STOP_TIMEOUT = 20


def _identity(game_port: int) -> dict:
    return {
        "account": "ag-local-h06-service-test",
        "gateway_password": "synthetic-h06-gateway-secret",
        "channel_id": 17,
        "app_id": "ag-local-app-531",
        "platform_type": 4,
        "server_id": 9,
        "game_ip": "127.0.0.1",
        "game_port": game_port,
        "user_id": (1 << 63) + 17,
        "register_timestamp": 1_700_000_000,
        "uid_sign": "synthetic-local-signature",
    }


def _session_config(game_port: int, *, mode: str = "authentication") -> dict:
    return {
        "format_version": 1,
        "tuple": {"app": 307, "resource": 321, "version": "5.3.1"},
        "mode": mode,
        "identity": _identity(game_port),
    }


def _edit_config(context: dict, update) -> None:
    value = json.loads(context["artifacts"]["session_config"])
    update(value)
    context["artifacts"]["session_config"] = json.dumps(
        value, separators=(",", ":")
    ).encode("utf-8")


def _prepare_context(*, mode: str = "authentication") -> dict:
    schema = SCHEMA_PATH.read_bytes()
    session_config = json.dumps(
        _session_config(18105, mode=mode), separators=(",", ":")
    ).encode("utf-8")
    manifest = {
        "phase": "authentication",
        "listeners": [
            {"capability": "gateway", "address": "127.0.0.1", "port": 18104},
            {"capability": "authentication", "address": "127.0.0.1", "port": 18105},
        ],
        "handlers": {
            "gateway": [10038],
            "authentication": [10042, 10200]
            if mode == "authentication"
            else [10042],
        },
        "artifacts": {
            "schema": {
                "path": str(SCHEMA_PATH.resolve()),
                "sha256": hashlib.sha256(schema).hexdigest(),
            },
            "session_config": {
                "path": "synthetic-session-config.json",
                "sha256": hashlib.sha256(session_config).hexdigest(),
            },
        },
    }
    return {
        "manifest": manifest,
        "artifacts": {"schema": schema, "session_config": session_config},
    }


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _reserve_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as candidate:
        candidate.bind(("127.0.0.1", 0))
        return candidate.getsockname()[1]


def _client_packet(command: int, body: bytes) -> bytes:
    return encode_client_frame(
        ClientFrame(command=command, index=0, server_index=0, body=body, marker=8)
    )


async def _read_server_frame(reader: asyncio.StreamReader):
    prefix = await asyncio.wait_for(reader.readexactly(2), timeout=IO_TIMEOUT)
    declared = int.from_bytes(prefix, "big")
    remainder = await asyncio.wait_for(reader.readexactly(declared), timeout=IO_TIMEOUT)
    return decode_server_frame(prefix + remainder)


class H06ServicePrepareTests(unittest.TestCase):
    def test_prepare_accepts_explicit_local_authentication_binding(self):
        context = _prepare_context()

        with patch.object(h06_service.asyncio, "start_server") as start_server:
            broker, mode, rows = h06_service.prepare(context)

        self.assertEqual(mode, "authentication")
        self.assertEqual(set(rows), {"gateway", "authentication"})
        self.assertEqual(rows["authentication"]["port"], 18105)
        self.assertIsNotNone(broker)
        start_server.assert_not_called()

    def test_prepare_rejects_binding_deviations_before_any_listener(self):
        cases = []

        bad = _prepare_context()
        _edit_config(bad, lambda value: value.update(mode="hall"))
        cases.append(("mode", bad, "h06-config-mode"))

        bad = _prepare_context()
        bad["manifest"]["phase"] = "gateway"
        cases.append(("phase", bad, "h06-game-listener-binding"))

        bad = _prepare_context()
        bad["manifest"]["handlers"]["authentication"] = [10043]
        cases.append(("handler", bad, "h06-handler-binding"))

        bad = _prepare_context()
        bad["manifest"]["artifacts"]["schema"]["sha256"] = "0" * 64
        cases.append(("schema", bad, "h06-schema-binding"))

        bad = _prepare_context()
        _edit_config(
            bad,
            lambda value: value["tuple"].update(resource=322),
        )
        cases.append(("tuple", bad, "h06-config-tuple"))

        bad = _prepare_context()
        _edit_config(
            bad,
            lambda value: value["identity"].update(account="external-account"),
        )
        cases.append(("local-identity-role", bad, "h06-local-account-required"))

        bad = _prepare_context()
        _edit_config(
            bad,
            lambda value: value["identity"].update(role="official"),
        )
        cases.append(("identity-fields", bad, "h06-config-identity-fields"))

        bad = _prepare_context()
        bad["artifacts"].pop("session_config")
        cases.append(("artifact-role-set", bad, "h06-artifact-role-set"))

        with patch.object(h06_service.asyncio, "start_server") as start_server:
            for name, context, expected_code in cases:
                with self.subTest(binding=name):
                    with self.assertRaises(h06_service.SessionError) as caught:
                        h06_service.prepare(context)
                    self.assertEqual(caught.exception.code, expected_code)
            start_server.assert_not_called()


class H06ServiceIsolatedIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_isolated_tcp_gateway_auth_boundary_and_control_lifecycle(self):
        QA_ROOT.mkdir(exist_ok=True)
        if QA_ROOT.is_symlink() or getattr(QA_ROOT.lstat(), "st_file_attributes", 0) & 0x400:
            self.fail("QA root must be an ordinary directory")
        workspace = Path(
            tempfile.mkdtemp(prefix="h06-service-it-", dir=str(QA_ROOT))
        ).resolve()
        stdout_lines: list[bytes] = []
        stderr_lines: list[bytes] = []
        event_queue: asyncio.Queue = asyncio.Queue()
        process = None
        pump_tasks: list[asyncio.Task] = []
        client_writers: list[asyncio.StreamWriter] = []
        ready_verified = False
        status_verified = False
        shutdown_sent = False
        completed = False
        instance_id = str(uuid.uuid4())
        manifest_sha256 = None

        def diagnostics() -> str:
            stdout = b"".join(stdout_lines).decode("utf-8", errors="replace")
            stderr = b"".join(stderr_lines).decode("utf-8", errors="replace")
            return "stdout:\n%s\nstderr:\n%s" % (stdout, stderr)

        async def pump_stdout() -> None:
            assert process is not None and process.stdout is not None
            while True:
                line = await process.stdout.readline()
                if not line:
                    await event_queue.put(None)
                    return
                stdout_lines.append(line)
                try:
                    value = json.loads(line.decode("utf-8", errors="strict"))
                except (UnicodeError, json.JSONDecodeError):
                    value = {"event": "invalid-json-output", "raw": line.decode("utf-8", errors="replace")}
                await event_queue.put(value)

        async def pump_stderr() -> None:
            assert process is not None and process.stderr is not None
            while True:
                line = await process.stderr.readline()
                if not line:
                    return
                stderr_lines.append(line)

        async def next_event(expected: str, timeout: float = EVENT_TIMEOUT) -> dict:
            try:
                value = await asyncio.wait_for(event_queue.get(), timeout=timeout)
            except asyncio.TimeoutError as error:
                raise AssertionError(
                    "timed out waiting for %r event\n%s" % (expected, diagnostics())
                ) from error
            if value is None:
                raise AssertionError(
                    "service stdout closed while waiting for %r\n%s"
                    % (expected, diagnostics())
                )
            if not isinstance(value, dict) or value.get("event") != expected:
                raise AssertionError(
                    "expected event %r, got %r\n%s"
                    % (expected, value, diagnostics())
                )
            return value

        async def send_control(command: str) -> None:
            assert process is not None and process.stdin is not None
            request = json.dumps(
                {"command": command, "instance": instance_id}, separators=(",", ":")
            ).encode("ascii") + b"\n"
            process.stdin.write(request)
            await asyncio.wait_for(process.stdin.drain(), timeout=IO_TIMEOUT)

        try:
            source_config = _session_config(_reserve_loopback_port())
            gateway_port = _reserve_loopback_port()
            game_port = source_config["identity"]["game_port"]
            while gateway_port == game_port:
                gateway_port = _reserve_loopback_port()
            source_config["identity"]["game_port"] = game_port
            session_config_path = workspace / "session-config.json"
            session_config_path.write_text(
                json.dumps(source_config, separators=(",", ":")), encoding="utf-8"
            )

            binding_output = workspace / "binding"
            trial_cwd = workspace / "cwd"
            trial_cwd.mkdir()
            modules = {
                "v5_server": ROOT / "v5_server" / "__init__.py",
                "v5_server.business": ROOT / "v5_server" / "business" / "__init__.py",
                "v5_server.business.h06_session": ROOT / "v5_server" / "business" / "h06_session.py",
                "v5_server.business.h06_service": ROOT / "v5_server" / "business" / "h06_service.py",
                "v5_server.network": ROOT / "v5_server" / "network" / "__init__.py",
                "v5_server.network.codec": ROOT / "v5_server" / "network" / "codec.py",
                "v5_server.network.framing": ROOT / "v5_server" / "network" / "framing.py",
            }
            listeners = [
                {"capability": "gateway", "address": "127.0.0.1", "port": gateway_port},
                {"capability": "authentication", "address": "127.0.0.1", "port": game_port},
            ]
            build_config = {
                "phase": "authentication",
                "entry": "v5_server.business.h06_service",
                "modules": modules,
                "artifacts": {
                    "schema": SCHEMA_PATH,
                    "session_config": session_config_path,
                },
                "listeners": listeners,
                "handlers": {"gateway": [10038], "authentication": [10042, 10200]},
            }

            build = runpy.run_path(str(BUILDER_PATH))["build"]
            interpreter = Path(sys.executable).resolve(strict=True)
            manifest_spec, environment = build(
                build_config,
                interpreter,
                _sha256_file(interpreter),
                binding_output,
                trial_cwd,
            )
            manifest_sha256 = manifest_spec["sha256"]
            manifest = json.loads(
                Path(manifest_spec["path"]).read_text(encoding="utf-8")
            )
            self.assertGreater(len(manifest["runtime"]["files"]), 100)
            self.assertEqual(manifest["runtime"]["lock"]["sha256"], _sha256_file(
                Path(manifest["runtime"]["lock"]["path"])
            ))

            process = await asyncio.create_subprocess_exec(
                str(interpreter),
                "-I",
                "-S",
                "-B",
                str(PHASE_RUNTIME_PATH),
                "--manifest",
                manifest_spec["path"],
                "--manifest-sha256",
                manifest_sha256,
                "--instance-id",
                instance_id,
                cwd=str(trial_cwd),
                env=environment,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            pump_tasks = [
                asyncio.create_task(pump_stdout()),
                asyncio.create_task(pump_stderr()),
            ]

            ready = await next_event("ready", STARTUP_TIMEOUT)
            self.assertEqual(ready["instance"], instance_id)
            self.assertEqual(ready["manifest_sha256"], manifest_sha256)
            self.assertEqual(ready["capabilities"], ["authentication", "gateway"])
            self.assertEqual(ready["mode"], "authentication")
            self.assertIs(ready["hall_passed"], False)
            ready_verified = True

            await send_control("status")
            status = await next_event("status")
            self.assertEqual(status["instance"], instance_id)
            self.assertEqual(status["manifest_sha256"], manifest_sha256)
            self.assertEqual(status["capabilities"], ["authentication", "gateway"])
            self.assertEqual(status["mode"], "authentication")
            self.assertIs(status["hall_passed"], False)
            status_verified = True

            schema_bytes = SCHEMA_PATH.read_bytes()
            codec = Codec(schema_bytes, SCHEMA_SHA256)
            identity = source_config["identity"]
            gateway_reader, gateway_writer = await asyncio.wait_for(
                asyncio.open_connection("127.0.0.1", gateway_port), timeout=IO_TIMEOUT
            )
            client_writers.append(gateway_writer)
            gateway_request = codec.encode(
                "p10_pb.cs_10038",
                {
                    "channel_id": identity["channel_id"],
                    "account": identity["account"],
                    "timestamp": int(time.time()),
                    "token": identity["gateway_password"],
                    "app_id": identity["app_id"],
                    "platform_type": identity["platform_type"],
                },
            )
            gateway_writer.write(_client_packet(10038, gateway_request))
            await asyncio.wait_for(gateway_writer.drain(), timeout=IO_TIMEOUT)
            gateway_response = await _read_server_frame(gateway_reader)
            gateway_request_event = await next_event("phase_request")
            gateway_response_event = await next_event("phase_response_sent")
            self.assertEqual(gateway_request_event["phase"], "gateway")
            self.assertEqual(gateway_request_event["command"], 10038)
            self.assertEqual(gateway_request_event["code"], "gateway_ticket_issued")
            self.assertEqual(gateway_response_event["command"], 10039)
            self.assertEqual(gateway_response.command, 10039)
            self.assertEqual(
                (gateway_response.index, gateway_response.server_index, gateway_response.compress),
                (0, 0, 0),
            )
            ticket = codec.decode("p10_pb.sc_10039", gateway_response.body)
            self.assertEqual(ticket["result"], 0)
            self.assertEqual(ticket["server_id"], identity["server_id"])
            self.assertEqual(ticket["ip"], "127.0.0.1")
            self.assertEqual(ticket["port"], game_port)
            self.assertEqual(ticket["user_id"], identity["user_id"])
            self.assertTrue(ticket["gstoken"])

            gateway_writer.close()
            await asyncio.wait_for(gateway_writer.wait_closed(), timeout=IO_TIMEOUT)

            game_reader, game_writer = await asyncio.wait_for(
                asyncio.open_connection("127.0.0.1", game_port), timeout=IO_TIMEOUT
            )
            client_writers.append(game_writer)
            auth_request = codec.encode(
                "p10_pb.cs_10042",
                {
                    "channel_id": identity["channel_id"],
                    "server_id": identity["server_id"],
                    "account": identity["account"],
                    "user_id": identity["user_id"],
                    "timestamp": ticket["timestamp"],
                    "gstoken": ticket["gstoken"],
                    "type": 0,
                    "platform_type": identity["platform_type"],
                    "client_vs": "307",
                    "resource_vs": "321",
                },
            )
            game_writer.write(_client_packet(10042, auth_request))
            await asyncio.wait_for(game_writer.drain(), timeout=IO_TIMEOUT)
            auth_response = await _read_server_frame(game_reader)
            auth_request_event = await next_event("phase_request")
            auth_response_event = await next_event("phase_response_sent")
            self.assertEqual(auth_request_event["phase"], "authentication")
            self.assertEqual(auth_request_event["command"], 10042)
            self.assertEqual(auth_request_event["code"], "local_auth_accepted")
            self.assertEqual(auth_response_event["command"], 10043)
            self.assertEqual(auth_response.command, 10043)
            self.assertEqual(
                (auth_response.index, auth_response.server_index, auth_response.compress),
                (0, 0, 0),
            )
            auth_values = codec.decode("p10_pb.sc_10043", auth_response.body)
            self.assertEqual(auth_values["result"], 0)
            self.assertEqual(auth_values["register_timestamp"], identity["register_timestamp"])
            self.assertEqual(auth_values["verify_timestamp"], SERVER_TIME_VERIFY_ANCHOR)
            self.assertEqual(auth_values["uid_sign"], identity["uid_sign"])

            boundary = codec.encode("p10_pb.cs_10200", {})
            game_writer.write(_client_packet(10200, boundary))
            await asyncio.wait_for(game_writer.drain(), timeout=IO_TIMEOUT)
            boundary_event = await next_event("phase_request")
            self.assertEqual(boundary_event["phase"], "initialization_boundary")
            self.assertEqual(boundary_event["command"], 10200)
            self.assertEqual(boundary_event["code"], "boundary_10200")
            try:
                unsolicited = await asyncio.wait_for(game_reader.read(1), timeout=0.3)
            except asyncio.TimeoutError:
                unsolicited = None
            self.assertIsNone(unsolicited, "service sent data after the 10200 boundary")

            game_writer.close()
            await asyncio.wait_for(game_writer.wait_closed(), timeout=IO_TIMEOUT)
            await send_control("shutdown")
            shutdown_sent = True
            stopped = await next_event("stopped", STOP_TIMEOUT)
            self.assertEqual(stopped["instance"], instance_id)
            self.assertIs(stopped["hall_passed"], False)
            return_code = await asyncio.wait_for(process.wait(), timeout=STOP_TIMEOUT)
            self.assertEqual(return_code, 0, diagnostics())
            await asyncio.gather(*pump_tasks, return_exceptions=True)

            for port in (gateway_port, game_port):
                try:
                    probe_reader, probe_writer = await asyncio.wait_for(
                        asyncio.open_connection("127.0.0.1", port), timeout=1
                    )
                except (ConnectionRefusedError, OSError):
                    continue
                else:
                    probe_writer.close()
                    await probe_writer.wait_closed()
                    self.fail("listener remained reachable on loopback port %d" % port)

            completed = True
        finally:
            for writer in client_writers:
                if not writer.is_closing():
                    writer.close()
                try:
                    await asyncio.wait_for(writer.wait_closed(), timeout=IO_TIMEOUT)
                except (OSError, asyncio.TimeoutError):
                    pass

            if process is not None and process.returncode is None:
                try:
                    if process.stdin is not None and not process.stdin.is_closing():
                        if ready_verified:
                            if not shutdown_sent:
                                await send_control("shutdown")
                                shutdown_sent = True
                        else:
                            process.stdin.close()
                    await asyncio.wait_for(
                        process.wait(),
                        timeout=STOP_TIMEOUT if ready_verified else STARTUP_TIMEOUT,
                    )
                except (OSError, asyncio.TimeoutError):
                    if ready_verified and status_verified and process.returncode is None:
                        # This is the exact child handle created above, after its private instance
                        # and manifest were independently confirmed by ready and status events.
                        process.terminate()
                        try:
                            await asyncio.wait_for(process.wait(), timeout=STOP_TIMEOUT)
                        except asyncio.TimeoutError:
                            pass

            if pump_tasks:
                try:
                    await asyncio.wait_for(
                        asyncio.gather(*pump_tasks, return_exceptions=True), timeout=5
                    )
                except asyncio.TimeoutError:
                    for task in pump_tasks:
                        if not task.done():
                            task.cancel()
                    await asyncio.gather(*pump_tasks, return_exceptions=True)

            if completed:
                resolved = workspace.resolve(strict=True)
                if resolved.parent != QA_ROOT.resolve(strict=True) or not resolved.name.startswith(
                    "h06-service-it-"
                ):
                    raise RuntimeError("refusing cleanup outside the test-owned QA workspace")
                shutil.rmtree(resolved)
            elif workspace.exists():
                (workspace / "service.stdout.jsonl").write_bytes(b"".join(stdout_lines))
                (workspace / "service.stderr.log").write_bytes(b"".join(stderr_lines))
                report = {
                    "instance_id": instance_id,
                    "manifest_sha256": manifest_sha256,
                    "ready_verified": ready_verified,
                    "status_verified": status_verified,
                    "shutdown_sent": shutdown_sent,
                    "process_returncode": None if process is None else process.returncode,
                }
                (workspace / "test-diagnostics.json").write_text(
                    json.dumps(report, indent=2), encoding="utf-8"
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)
