from __future__ import annotations

import asyncio
import contextlib
import json
from io import StringIO
import queue
import socket
import sys
import unittest
from unittest.mock import patch

ROOT = __import__("pathlib").Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.network.test_h05_tls_resources_probe import _context
from v5_server.business import h05_tls_resources_probe as probe
from v5_server.network.battle_endpoint import BattleEndpoint


INSTANCE = "synthetic-battle-listener-lifecycle"
MANIFEST_SHA256 = "e" * 64


def _free_port(socket_type: int) -> int:
    with socket.socket(socket.AF_INET, socket_type) as candidate:
        candidate.bind(("127.0.0.1", 0))
        return candidate.getsockname()[1]


def _free_ports() -> tuple[int, int, int, int]:
    selected = []
    while len(selected) < 4:
        port = _free_port(socket.SOCK_DGRAM if len(selected) == 3 else socket.SOCK_STREAM)
        if port not in selected:
            selected.append(port)
    return tuple(selected)


class _QueuedInput:
    def __init__(self):
        self._items: queue.Queue[str] = queue.Queue()

    def readline(self, _size: int = -1) -> str:
        return self._items.get()

    def shutdown(self) -> None:
        self._items.put(
            json.dumps(
                {"command": "shutdown", "instance": INSTANCE},
                separators=(",", ":"),
            ) + "\n"
        )


class _Sessions:
    def current(self):
        return None


class BattleListenerLifecycleTests(unittest.IsolatedAsyncioTestCase):
    def _fixture(self):
        sdk_port, gateway_port, authentication_port, battle_port = _free_ports()
        context = _context(sdk_port)
        manifest = context["manifest"]
        manifest.update(
            format_version=3,
            phase="initialization",
            entry="v5_server.business.h07_local_initialization",
            listeners=[
                {"capability": "sdk", "address": "127.0.0.1", "port": sdk_port},
                {"capability": "gateway", "address": "127.0.0.1", "port": gateway_port},
                {"capability": "authentication", "address": "127.0.0.1", "port": authentication_port},
                {"capability": "battle_udp", "address": "127.0.0.1", "port": battle_port},
            ],
            handlers={
                "sdk": list(manifest["handlers"]["sdk"]),
                "gateway": [10038, 10050],
                "authentication": [10042, 10200],
                "battle_udp": [100, 123, 130, 132],
            },
        )
        context["instance_id"] = INSTANCE
        context["manifest_sha256"] = MANIFEST_SHA256
        config = probe._startup_config(context["artifacts"]["sdk_probe_config"])
        with patch.object(probe, "_load_host_tls_context", return_value=object()):
            prepared = probe.prepare_resources(
                context,
                config,
                sdk_listener=manifest["listeners"][0],
            )
        return context, prepared

    @staticmethod
    async def _unused_tcp_handler(_reader, _writer):
        return None

    def _tcp_listeners(self, context):
        rows = context["manifest"]["listeners"]
        return (
            probe.AdditionalListener("gateway", rows[1], self._unused_tcp_handler),
            probe.AdditionalListener("authentication", rows[2], self._unused_tcp_handler),
        )

    @staticmethod
    def _assert_port_free(port: int, socket_type: int) -> None:
        with socket.socket(socket.AF_INET, socket_type) as candidate:
            candidate.bind(("127.0.0.1", port))

    @staticmethod
    def _events(output: StringIO) -> list[dict]:
        return [json.loads(line) for line in output.getvalue().splitlines() if line]

    async def _wait_for_event(self, output: StringIO, task: asyncio.Task, expected: str) -> dict:
        deadline = asyncio.get_running_loop().time() + 3
        while asyncio.get_running_loop().time() < deadline:
            for item in self._events(output):
                if item.get("event") == expected:
                    return item
            if task.done():
                break
            await asyncio.sleep(0.005)
        raise AssertionError(f"timed out waiting for {expected!r}")

    async def test_v3_requires_a_datagram_factory_before_opening_listeners(self):
        context, prepared = self._fixture()
        with self.assertRaises(probe.ProbeError) as missing:
            await probe.serve(
                context,
                prepared,
                additional_listeners=self._tcp_listeners(context),
            )
        self.assertEqual(missing.exception.code, "h08-datagram-listener-required")

        udp_row = context["manifest"]["listeners"][3]
        with self.assertRaises(probe.ProbeError) as invalid:
            await probe.serve(
                context,
                prepared,
                additional_listeners=self._tcp_listeners(context),
                datagram_listener=probe.DatagramListener(udp_row, None),
            )
        self.assertEqual(invalid.exception.code, "h08-datagram-listener-binding")

    async def test_udp_bind_failure_emits_no_ready_and_releases_prior_tcp_listeners(self):
        context, prepared = self._fixture()
        udp_row = context["manifest"]["listeners"][3]
        occupied = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        occupied.bind(("127.0.0.1", udp_row["port"]))
        created = []

        def factory():
            endpoint = BattleEndpoint(_Sessions())
            created.append(endpoint)
            return endpoint

        output = StringIO()
        stderr = StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(stderr):
            result = await probe.serve(
                context,
                prepared,
                additional_listeners=self._tcp_listeners(context),
                datagram_listener=probe.DatagramListener(udp_row, factory),
            )
        try:
            events = self._events(output)
            self.assertEqual(result, 1)
            self.assertFalse(any(item["event"] == "ready" for item in events))
            failed = next(item for item in events if item["event"] == "listener_failed")
            self.assertEqual(failed["capability"], "battle_udp")
            self.assertEqual(failed["code"], "listener-unavailable")
            self.assertEqual(events[-1]["event"], "stopped")
            self.assertEqual(stderr.getvalue(), "")
            self.assertEqual(created, [])
            for row in context["manifest"]["listeners"][:3]:
                self._assert_port_free(row["port"], socket.SOCK_STREAM)
            with self.assertRaises(OSError):
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as candidate:
                    candidate.bind(("127.0.0.1", udp_row["port"]))
        finally:
            occupied.close()

    async def test_shutdown_closes_real_battle_endpoint_and_releases_all_ports(self):
        context, prepared = self._fixture()
        udp_row = context["manifest"]["listeners"][3]
        created: list[BattleEndpoint] = []

        def factory():
            endpoint = BattleEndpoint(_Sessions())
            created.append(endpoint)
            return endpoint

        control_input = _QueuedInput()
        output = StringIO()
        stderr = StringIO()
        with (
            patch.object(probe.sys, "stdin", control_input),
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(stderr),
        ):
            task = asyncio.create_task(
                probe.serve(
                    context,
                    prepared,
                    additional_listeners=self._tcp_listeners(context),
                    datagram_listener=probe.DatagramListener(udp_row, factory),
                )
            )
            try:
                ready = await self._wait_for_event(output, task, "ready")
                self.assertIn("battle_udp", ready["capabilities"])
                await asyncio.sleep(0.07)  # let the endpoint's bounded ticker run once
                control_input.shutdown()
                self.assertEqual(await asyncio.wait_for(task, timeout=3), 0)
            finally:
                if not task.done():
                    control_input.shutdown()
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)

        events = self._events(output)
        self.assertEqual(events[-1]["event"], "stopped")
        self.assertEqual(stderr.getvalue(), "")
        self.assertEqual(len(created), 1)
        self.assertIsNone(created[0].transport)
        self.assertTrue(callable(created[0].close))
        self.assertTrue(callable(created[0].wait_closed))
        for row in context["manifest"]["listeners"]:
            socket_type = socket.SOCK_DGRAM if row["capability"] == "battle_udp" else socket.SOCK_STREAM
            self._assert_port_free(row["port"], socket_type)

    async def test_additional_listener_limit_releases_on_each_client_disconnect(self):
        context, prepared = self._fixture()
        rows = context["manifest"]["listeners"]
        udp_row = rows[3]
        control_input = _QueuedInput()
        output = StringIO()
        accepted = 0
        clients = []

        async def echo_one(reader, writer):
            nonlocal accepted
            await reader.readexactly(1)
            accepted += 1
            writer.write(b"y")
            await writer.drain()

        async def one_connection(_reader, _writer):
            return None

        def factory():
            return BattleEndpoint(_Sessions())

        listeners = (
            probe.AdditionalListener("gateway", rows[1], echo_one, max_connections=1),
            probe.AdditionalListener("authentication", rows[2], one_connection),
        )
        with (
            patch.object(probe.sys, "stdin", control_input),
            contextlib.redirect_stdout(output),
        ):
            task = asyncio.create_task(probe.serve(
                context,
                prepared,
                additional_listeners=listeners,
                datagram_listener=probe.DatagramListener(udp_row, factory),
            ))
            try:
                await self._wait_for_event(output, task, "ready")
                for _ in range(12):
                    reader, writer = await asyncio.open_connection("127.0.0.1", rows[1]["port"])
                    clients.append(writer)
                    writer.write(b"x")
                    await writer.drain()
                    self.assertEqual(
                        await asyncio.wait_for(reader.readexactly(1), timeout=2), b"y"
                    )
                    writer.close()
                    await writer.wait_closed()
                    await asyncio.sleep(0.005)
                control_input.shutdown()
                self.assertEqual(await asyncio.wait_for(task, timeout=3), 0)
            finally:
                if not task.done():
                    control_input.shutdown()
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
                for writer in clients:
                    if not writer.is_closing():
                        writer.close()
                        await writer.wait_closed()

        events = self._events(output)
        self.assertEqual(accepted, 12)
        self.assertFalse(any(item.get("event") == "listener_connection_rejected" for item in events))
        for row in context["manifest"]["listeners"]:
            socket_type = socket.SOCK_DGRAM if row["capability"] == "battle_udp" else socket.SOCK_STREAM
            self._assert_port_free(row["port"], socket_type)


if __name__ == "__main__":
    unittest.main()
