from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
from pathlib import Path
import queue
import socket
import ssl
import sys
from io import StringIO
from types import MappingProxyType
import unittest
from unittest.mock import patch


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from v5_server.business import h05_tls_base_probe as base_probe
from v5_server.business import h05_tls_resources_probe as probe


INSTANCE = "synthetic-resource-probe-instance"
MANIFEST_SHA256 = "f" * 64
RESOURCE_INDEX = bytes(range(64))


def _reserve_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as candidate:
        candidate.bind(("127.0.0.1", 0))
        return candidate.getsockname()[1]


def _request(request_line: str, headers: list[tuple[str, str]], body: bytes = b"") -> bytes:
    lines = [request_line]
    lines.extend(f"{name}: {value}" for name, value in headers)
    return ("\r\n".join(lines) + "\r\n\r\n").encode("ascii") + body


def _synthetic_base_response() -> bytes:
    value = {
        "errorCode": "0",
        "data": {
            "env": "synthetic-resource-env",
            "config": [
                {"key": key, "value": f"synthetic-{key.lower()}"}
                for key in reversed(base_probe.BASE_CONFIG_KEYS)
            ],
        },
    }
    return json.dumps(value, separators=(",", ":")).encode("utf-8")


def _synthetic_update_item(*, install_item: bool, download_url: str | None = None) -> dict:
    item = {
        "createDate": 1760000000,
        "modifyDate": 1760000001,
        "sortWeight": 1,
        "type": "install" if install_item else "noInstall",
        "version": "307" if install_item else "321",
        "versionName": "307" if install_item else "v5.3.1",
        "forceUpdate": install_item,
        "fileSize": 32,
        "disDate": 0,
        "downloadUrl": download_url
        or ("https://synthetic.invalid/install.bin" if install_item else "http://127.0.0.1:1/pc/resources/"),
        "platformType": "pc",
        "enableWhiteList": False,
        "enableFullPub": False,
        "enableGrayPub": False,
        "batchId": 1,
    }
    if not install_item:
        item.update(
            {
                "matchedAppVersion": "307",
                "assethash": probe.ASSET_HASH,
                "extraData": json.dumps({"assethash": probe.ASSET_HASH}, separators=(",", ":")),
            }
        )
    return item


def _synthetic_update_response(port: int, *, resource_origin: str | None = None) -> bytes:
    value = {
        "errorCode": "0",
        "data": [
            _synthetic_update_item(
                install_item=False,
                download_url=resource_origin
                or f"http://127.0.0.1:{port}/pc/resources/",
            ),
            _synthetic_update_item(install_item=True),
        ],
    }
    return json.dumps(value, separators=(",", ":")).encode("utf-8")


def _synthetic_certificate(der: bytes) -> bytes:
    return ssl.DER_cert_to_PEM_cert(der).encode("ascii")


def _context(
    port: int,
    *,
    phase: str = "sdk",
    entry: str | None = None,
    handler_list: list[str] | None = None,
    resource_origin: str | None = None,
    resource_index: bytes = RESOURCE_INDEX,
    config_updates: dict | None = None,
    manifest_updates: dict | None = None,
    artifacts_updates: dict | None = None,
) -> dict:
    base_certificate = _synthetic_certificate(b"synthetic-base-certificate-der")
    open_certificate = _synthetic_certificate(b"synthetic-open-certificate-der")
    base_response = _synthetic_base_response()
    update_response = _synthetic_update_response(port, resource_origin=resource_origin)
    artifact_bytes = {
        "sdk_probe_config": b"",
        "base_tls_certificate_pem": base_certificate,
        "base_tls_private_key_pem": b"synthetic-base-private-key",
        "open_tls_certificate_pem": open_certificate,
        "open_tls_private_key_pem": b"synthetic-open-private-key",
        "sdk_base_response": base_response,
        "sdk_update_response": update_response,
        "sdk_resource_index": resource_index,
    }
    if artifacts_updates:
        artifact_bytes.update(artifacts_updates)
    config = {
        "format_version": 1,
        "tuple": {"app": 307, "resource": 321, "version": "5.3.1"},
        "mode": probe.MODE,
        "base_certificate_der_sha256": hashlib.sha256(b"synthetic-base-certificate-der").hexdigest(),
        "open_certificate_der_sha256": hashlib.sha256(b"synthetic-open-certificate-der").hexdigest(),
        "base_response_sha256": hashlib.sha256(base_response).hexdigest(),
        "update_response_sha256": hashlib.sha256(update_response).hexdigest(),
        "resource_index_sha256": hashlib.sha256(resource_index).hexdigest(),
    }
    if config_updates:
        config.update(config_updates)
    artifact_bytes["sdk_probe_config"] = json.dumps(config, separators=(",", ":")).encode("utf-8")
    artifact_specs = {
        role: {"path": f"synthetic-{role}.bin", "sha256": hashlib.sha256(raw).hexdigest()}
        for role, raw in artifact_bytes.items()
    }
    handlers = [
        probe.CONNECT_BASE_HANDLER,
        probe.CONNECT_UPDATE_HANDLER,
        probe.HEALTH_HANDLER,
        probe.BASE_HANDLER,
        probe.UPDATE_HANDLER,
        probe.RESOURCE_HANDLER,
    ]
    if handler_list is not None:
        handlers = handler_list
    manifest = {
        "phase": phase,
        "entry": probe.ENTRY if entry is None else entry,
        "disabled_phases": list(probe.DISABLED_PHASES),
        "required_roles": list(probe.ARTIFACT_ROLES),
        "artifacts": artifact_specs,
        "listeners": [{"capability": "sdk", "address": "127.0.0.1", "port": port}],
        "handlers": {"sdk": handlers},
        "cwd": str(REPOSITORY_ROOT.resolve()),
    }
    if manifest_updates:
        manifest.update(manifest_updates)
    return {
        "manifest": manifest,
        "artifacts": MappingProxyType(artifact_bytes),
        "instance_id": INSTANCE,
        "manifest_sha256": MANIFEST_SHA256,
        "hall_passed": False,
    }


class _QueuedInput:
    def __init__(self):
        self._items: queue.Queue[str | None] = queue.Queue()
        self._pending = ""

    def feed(self, value: str) -> None:
        self._items.put(value)

    def readline(self, size: int = -1) -> str:
        while True:
            newline = self._pending.find("\n")
            if newline >= 0 and (size < 0 or newline + 1 <= size):
                line, self._pending = self._pending[: newline + 1], self._pending[newline + 1 :]
                return line
            if size >= 0 and len(self._pending) >= size:
                line, self._pending = self._pending[:size], self._pending[size:]
                return line
            value = self._items.get()
            if value is None:
                line, self._pending = self._pending, ""
                return line
            self._pending += value


class _RunningProbe:
    def __init__(self, context: dict, prepared):
        self.context = context
        self.prepared = prepared
        self.control_input = _QueuedInput()
        self.output = StringIO()
        self.stderr = StringIO()
        self.task: asyncio.Task | None = None
        self._line_index = 0
        self._stdin_patch = None
        self._stdout_redirect = None
        self._stderr_redirect = None
        self._loop = None
        self._previous_exception_handler = None
        self._previous_debug = None
        self._baseline_tasks = set()
        self._loop_errors = []

    async def __aenter__(self):
        self._loop = asyncio.get_running_loop()
        self._previous_exception_handler = self._loop.get_exception_handler()
        self._previous_debug = self._loop.get_debug()
        self._baseline_tasks = set(asyncio.all_tasks(self._loop))
        self._loop.set_debug(False)
        self._loop.set_exception_handler(self._capture_loop_exception)
        self._stdin_patch = patch.object(probe.sys, "stdin", self.control_input)
        self._stdin_patch.start()
        self._stdout_redirect = contextlib.redirect_stdout(self.output)
        self._stdout_redirect.__enter__()
        self._stderr_redirect = contextlib.redirect_stderr(self.stderr)
        self._stderr_redirect.__enter__()
        self.task = asyncio.create_task(probe.serve(self.context, self.prepared))
        await self.next_event("ready")
        return self

    async def __aexit__(self, exc_type, exc, tb):
        try:
            if self.task is not None and not self.task.done():
                self.send_shutdown()
                try:
                    await asyncio.wait_for(self.task, timeout=3.0)
                except (asyncio.TimeoutError, Exception):
                    self.task.cancel()
                    await asyncio.gather(self.task, return_exceptions=True)
            await asyncio.sleep(0)
        finally:
            if self._loop is not None:
                self._loop.set_exception_handler(self._previous_exception_handler)
                self._loop.set_debug(self._previous_debug)
            if self._stderr_redirect is not None:
                self._stderr_redirect.__exit__(None, None, None)
            if self._stdout_redirect is not None:
                self._stdout_redirect.__exit__(None, None, None)
            if self._stdin_patch is not None:
                self._stdin_patch.stop()
        if exc_type is None:
            self.assert_clean()

    def _capture_loop_exception(self, _loop, context):
        self._loop_errors.append(context)

    async def next_event(self, expected: str, timeout: float = 3.0) -> dict:
        deadline = asyncio.get_running_loop().time() + timeout
        while asyncio.get_running_loop().time() < deadline:
            lines = self.output.getvalue().splitlines()
            while self._line_index < len(lines):
                value = json.loads(lines[self._line_index])
                self._line_index += 1
                if value.get("event") == expected:
                    return value
            if self.task is not None and self.task.done():
                break
            await asyncio.sleep(0.005)
        raise AssertionError(f"timed out waiting for {expected!r}")

    def send_shutdown(self) -> None:
        self.control_input.feed(
            json.dumps({"command": "shutdown", "instance": INSTANCE}, separators=(",", ":"))
            + "\n"
        )

    def assert_clean(self) -> None:
        if self._loop_errors:
            messages = [item.get("message", "unhandled loop exception") for item in self._loop_errors]
            raise AssertionError(f"asyncio loop reported unhandled errors: {messages!r}")
        if self.stderr.getvalue():
            raise AssertionError(f"unexpected stderr during probe shutdown: {self.stderr.getvalue()!r}")
        if self._loop is not None:
            pending = [
                task
                for task in asyncio.all_tasks(self._loop)
                if task not in self._baseline_tasks
                and task is not asyncio.current_task()
                and not task.done()
            ]
            if pending:
                raise AssertionError(f"probe left pending asyncio tasks: {[task.get_name() for task in pending]!r}")


class _FailingWriter:
    def __init__(self, failure):
        self.failure = failure
        self.started = asyncio.Event()
        self.writes = []

    def write(self, value):
        self.writes.append(bytes(value))

    async def drain(self):
        self.started.set()
        if self.failure == "oserror":
            raise OSError("synthetic write failure")
        if self.failure == "slow":
            await asyncio.sleep(1.0)
        elif self.failure == "cancel":
            await asyncio.Event().wait()


class H05TLSResourcesProbeTests(unittest.IsolatedAsyncioTestCase):
    def prepare(self, context):
        sentinel_context = object()
        with patch.object(probe, "_load_host_tls_context", return_value=sentinel_context) as loader:
            prepared = probe.prepare(context)
        self.assertEqual(loader.call_count, 2)
        return prepared

    def test_prepare_rejects_empty_update_data_with_matching_response_hash(self):
        empty_update_response = json.dumps(
            {"errorCode": "0", "data": []}, separators=(",", ":")
        ).encode("utf-8")
        context = _context(
            _reserve_loopback_port(),
            config_updates={
                "update_response_sha256": hashlib.sha256(empty_update_response).hexdigest(),
            },
            artifacts_updates={"sdk_update_response": empty_update_response},
        )

        with (
            patch.object(probe, "_load_host_tls_context", side_effect=AssertionError("TLS loaded")) as loader,
            self.assertRaises(probe.ProbeError) as caught,
        ):
            probe.prepare(context)

        self.assertEqual(caught.exception.code, "h05-update-response-data")
        loader.assert_not_called()

    def test_prepare_rejects_binding_integrity_origin_and_tuple_errors_before_tls_or_listener(self):
        port = _reserve_loopback_port()
        cases = [
            ("phase", _context(port, phase="gateway"), "h05-phase-binding"),
            ("entry", _context(port, entry="v5_server.business.other"), "h05-entry-binding"),
            (
                "handler",
                _context(port, handler_list=[probe.HEALTH_HANDLER]),
                "h05-handler-binding",
            ),
            (
                "origin",
                _context(port, resource_origin="http://127.0.0.1:1/pc/resources/"),
                "h05-resource-origin-binding",
            ),
            (
                "index-hash",
                _context(port, config_updates={"resource_index_sha256": "0" * 64}),
                "h05-resource-index-hash",
            ),
            ("index-size", _context(port, resource_index=b""), "h05-resource-index-size"),
            (
                "index-too-large",
                _context(port, resource_index=b"x" * (probe.MAX_RESOURCE_INDEX_BYTES + 1)),
                "h05-resource-index-size",
            ),
            (
                "tuple",
                _context(port, config_updates={"tuple": {"app": 307, "resource": 320, "version": "5.3.1"}}),
                "h05-config-tuple",
            ),
            (
                "artifact-role",
                _context(port, manifest_updates={"required_roles": list(probe.ARTIFACT_ROLES[:-1])}),
                "h05-artifact-role-set",
            ),
            (
                "config-mode",
                _context(port, config_updates={"mode": "tls-startup"}),
                "h05-config-mode",
            ),
        ]
        for name, context, expected_code in cases:
            with self.subTest(case=name):
                with (
                    patch.object(probe, "_load_host_tls_context", side_effect=AssertionError("TLS loaded")) as loader,
                    patch.object(asyncio, "start_server") as listener,
                    self.assertRaises(probe.ProbeError) as caught,
                ):
                    probe.prepare(context)
                self.assertEqual(caught.exception.code, expected_code)
                loader.assert_not_called()
                listener.assert_not_called()

    def test_unknown_sdk_phase_cannot_report_success_or_start_listener(self):
        context = _context(_reserve_loopback_port(), phase="unknown-sdk")
        with (
            patch.object(probe, "_load_host_tls_context", side_effect=AssertionError("TLS loaded")) as loader,
            patch.object(asyncio, "start_server") as listener,
            contextlib.redirect_stdout(StringIO()) as output,
            contextlib.redirect_stderr(StringIO()) as error_output,
        ):
            result = probe.run(context)
        loader.assert_not_called()
        listener.assert_not_called()
        self.assertNotEqual(result, 0)
        self.assertIn('"event":"phase_rejected"', error_output.getvalue())
        self.assertNotIn('"event":"ready"', output.getvalue())

    async def test_serves_exact_resource_bytes_and_headers_for_origin_and_exact_loopback_absolute_form(self):
        port = _reserve_loopback_port()
        context = _context(port)
        prepared = self.prepare(context)
        async with _RunningProbe(context, prepared) as running:
            requests = [
                _request(
                    f"GET {probe.RESOURCE_PATH} HTTP/1.1",
                    [("Host", f"127.0.0.1:{port}")],
                ),
                _request(
                    f"GET http://127.0.0.1:{port}{probe.RESOURCE_PATH} HTTP/1.1",
                    [("Host", f"127.0.0.1:{port}")],
                ),
            ]
            for raw_request in requests:
                with self.subTest(form="absolute" if b" http://" in raw_request else "origin"):
                    response = await _exchange(port, raw_request)
                    head, body = response.split(b"\r\n\r\n", 1)
                    expected_head = (
                        b"HTTP/1.1 200 OK\r\n"
                        b"Content-Type: application/octet-stream\r\n"
                        b"Cache-Control: no-store\r\n"
                        b"Accept-Ranges: bytes\r\n"
                        + b"Content-Length: "
                        + str(len(RESOURCE_INDEX)).encode("ascii")
                        + b"\r\nConnection: close"
                    )
                    self.assertEqual(head, expected_head)
                    self.assertEqual(body, RESOURCE_INDEX)
            self.assertNotIn(RESOURCE_INDEX.hex(), running.output.getvalue())

    async def test_single_suffix_open_and_end_clipped_ranges_return_exact_slices(self):
        port = _reserve_loopback_port()
        context = _context(port)
        async with _RunningProbe(context, self.prepare(context)):
            cases = [
                ("suffix", "bytes=-5", 59, 63),
                ("open", "bytes=3-", 3, 63),
                ("end-clipped", "bytes=20-999", 20, 63),
            ]
            for name, value, start, end in cases:
                with self.subTest(range=name):
                    response = await _exchange(
                        port,
                        _request(
                            f"GET {probe.RESOURCE_PATH} HTTP/1.1",
                            [("Host", f"127.0.0.1:{port}"), ("Range", value)],
                        ),
                    )
                    head, body = response.split(b"\r\n\r\n", 1)
                    self.assertTrue(head.startswith(b"HTTP/1.1 206 Partial Content\r\n"))
                    self.assertIn(
                        b"Content-Range: bytes "
                        + str(start).encode("ascii")
                        + b"-"
                        + str(end).encode("ascii")
                        + b"/64",
                        head,
                    )
                    self.assertEqual(body, RESOURCE_INDEX[start : end + 1])
                    self.assertIn(b"Accept-Ranges: bytes", head)
                    self.assertIn(b"Content-Length: " + str(end - start + 1).encode("ascii"), head)

    async def test_malformed_and_multiple_ranges_are_refused_and_unsatisfiable_range_is_416(self):
        port = _reserve_loopback_port()
        context = _context(port)
        async with _RunningProbe(context, self.prepare(context)):
            for value in ("bytes=", "bytes=-0", "bytes=x-y", "bytes=1-2,4-5"):
                with self.subTest(range=value):
                    response = await _exchange(
                        port,
                        _request(
                            f"GET {probe.RESOURCE_PATH} HTTP/1.1",
                            [("Host", f"127.0.0.1:{port}"), ("Range", value)],
                        ),
                    )
                    self.assertEqual(response, probe.REFUSAL_RESPONSE)

            response = await _exchange(
                port,
                _request(
                    f"GET {probe.RESOURCE_PATH} HTTP/1.1",
                    [("Host", f"127.0.0.1:{port}"), ("Range", "bytes=64-")],
                ),
            )
            self.assertEqual(
                response,
                b"HTTP/1.1 416 Range Not Satisfiable\r\n"
                b"Content-Length: 0\r\n"
                b"Content-Range: bytes */64\r\n"
                b"Connection: close\r\n\r\n",
            )

    async def test_unknown_resource_is_404(self):
        port = _reserve_loopback_port()
        context = _context(port)
        async with _RunningProbe(context, self.prepare(context)):
            response = await _exchange(
                port,
                _request(
                    "GET /pc/resources/unknown-voice-synthetic.bytes HTTP/1.1",
                    [("Host", f"127.0.0.1:{port}")],
                ),
            )
        self.assertEqual(response, probe.NOT_FOUND_RESPONSE)

    async def test_bad_host_method_version_target_duplicate_headers_and_body_are_refused(self):
        port = _reserve_loopback_port()
        context = _context(port)
        requests = [
            ("wrong-host", _request(f"GET {probe.RESOURCE_PATH} HTTP/1.1", [("Host", "localhost")])),
            ("method", _request(f"POST {probe.RESOURCE_PATH} HTTP/1.1", [("Host", f"127.0.0.1:{port}")])),
            ("version", _request(f"GET {probe.RESOURCE_PATH} HTTP/1.0", [("Host", f"127.0.0.1:{port}")])),
            ("query", _request(f"GET {probe.RESOURCE_PATH}?x=1 HTTP/1.1", [("Host", f"127.0.0.1:{port}")])),
            ("fragment", _request(f"GET {probe.RESOURCE_PATH}#frag HTTP/1.1", [("Host", f"127.0.0.1:{port}")])),
            (
                "credentials",
                _request(
                    f"GET http://user:pass@127.0.0.1:{port}{probe.RESOURCE_PATH} HTTP/1.1",
                    [("Host", f"127.0.0.1:{port}")],
                ),
            ),
            (
                "foreign-absolute-origin",
                _request(
                    f"GET http://elsewhere.invalid{probe.RESOURCE_PATH} HTTP/1.1",
                    [("Host", f"127.0.0.1:{port}")],
                ),
            ),
            (
                "duplicate-host",
                _request(
                    f"GET {probe.RESOURCE_PATH} HTTP/1.1",
                    [("Host", f"127.0.0.1:{port}"), ("Host", f"127.0.0.1:{port}")],
                ),
            ),
            (
                "duplicate-range",
                _request(
                    f"GET {probe.RESOURCE_PATH} HTTP/1.1",
                    [("Host", f"127.0.0.1:{port}"), ("Range", "bytes=0-1"), ("Range", "bytes=2-3")],
                ),
            ),
            (
                "body",
                _request(
                    f"GET {probe.RESOURCE_PATH} HTTP/1.1",
                    [("Host", f"127.0.0.1:{port}"), ("Content-Length", "1")],
                    b"x",
                ),
            ),
            (
                "transfer-encoding",
                _request(
                    f"GET {probe.RESOURCE_PATH} HTTP/1.1",
                    [("Host", f"127.0.0.1:{port}"), ("Transfer-Encoding", "chunked")],
                ),
            ),
        ]
        async with _RunningProbe(context, self.prepare(context)):
            for name, raw_request in requests:
                with self.subTest(request=name):
                    self.assertEqual(await _exchange(port, raw_request), probe.REFUSAL_RESPONSE)

    async def test_header_timeout_is_bounded(self):
        port = _reserve_loopback_port()
        context = _context(port)
        async with _RunningProbe(context, self.prepare(context)) as running:
            with patch.object(base_probe, "REQUEST_TIMEOUT_SECONDS", 0.03):
                reader, writer = await asyncio.open_connection("127.0.0.1", port)
                writer.write(b"GET /pc/resources/")
                await writer.drain()
                response = await asyncio.wait_for(reader.read(), timeout=0.5)
            writer.close()
            await writer.wait_closed()
            self.assertEqual(response, probe.REFUSAL_RESPONSE)

            self.assertIn('"event":"request_rejected"', running.output.getvalue())

    async def test_shutdown_cancels_open_connection_and_cleans_tasks(self):
        port = _reserve_loopback_port()
        context = _context(port)
        async with _RunningProbe(context, self.prepare(context)) as running:
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            writer.write(b"GET /pc/resources/")
            await writer.drain()
            await asyncio.sleep(0)

            running.send_shutdown()
            self.assertEqual(await asyncio.wait_for(running.task, timeout=2.0), 0)
            self.assertEqual(await asyncio.wait_for(reader.read(), timeout=1.0), b"")
            writer.close()
            await writer.wait_closed()
            self.assertNotIn(RESOURCE_INDEX.hex(), running.output.getvalue())

    async def test_resource_write_failure_timeout_and_cancellation_are_bounded(self):
        header = b"synthetic-header"
        body = memoryview(b"synthetic-resource-body")

        failing = _FailingWriter("oserror")
        self.assertFalse(await probe._write_resource(failing, header, body))

        slow = _FailingWriter("slow")
        with patch.object(probe, "RESOURCE_WRITE_TIMEOUT_SECONDS", 0.03):
            self.assertFalse(
                await asyncio.wait_for(probe._write_resource(slow, header, body), timeout=0.5)
            )

        blocked = _FailingWriter("cancel")
        task = asyncio.create_task(probe._write_resource(blocked, header, body))
        await asyncio.wait_for(blocked.started.wait(), timeout=0.5)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await asyncio.wait_for(task, timeout=0.5)


async def _exchange(port: int, raw_request: bytes) -> bytes:
    reader, writer = await asyncio.wait_for(
        asyncio.open_connection("127.0.0.1", port), timeout=1.0
    )
    try:
        writer.write(raw_request)
        await asyncio.wait_for(writer.drain(), timeout=1.0)
        return await asyncio.wait_for(reader.read(), timeout=2.0)
    finally:
        writer.close()
        try:
            await asyncio.wait_for(writer.wait_closed(), timeout=1.0)
        except (asyncio.TimeoutError, OSError, ConnectionError, ssl.SSLError):
            pass


if __name__ == "__main__":
    unittest.main()
