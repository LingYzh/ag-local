"""GM extends the existing owned pipe without weakening lifecycle identity."""
import io
import asyncio
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import ModuleType
from unittest.mock import Mock, patch
import unittest

from tools.lab import run_local_service as service
from v5_server.business import h07_local_initialization as initialization
from tests.lab.test_run_local_service import FakeProcess, INSTANCE, MANIFEST_HASH


REQUEST_ID = "124e4567-e89b-42d3-a456-426614174001"
_GBK_PIPE_READER = r'''
import json
import queue
import sys
import time
from tools.lab import run_local_service as service

control = service.DesktopControl("123e4567-e89b-42d3-a456-426614174000")
control.start()
deadline = time.monotonic() + 5
while not control.closed and time.monotonic() < deadline:
    time.sleep(0.005)
try:
    request = control.requests.get_nowait()
    result = {"accepted": True, "error": control.error,
              "stdin_encoding": sys.stdin.encoding, "payload": request["payload"]}
except queue.Empty:
    result = {"accepted": False, "error": control.error,
              "stdin_encoding": sys.stdin.encoding}
sys.stdout.write(json.dumps(result, ensure_ascii=True, separators=(",", ":")) + "\n")
'''
_NODE_PIPE_BRIDGE = r'''
const { spawn } = require('node:child_process');
const chunks = [];
process.stdin.on('data', chunk => chunks.push(chunk));
process.stdin.on('end', () => {
    const environment = {
        ...process.env,
        PYTHONIOENCODING: 'gbk:strict',
        PYTHONUTF8: '0',
    };
    const child = spawn(environment.PIPE_TEST_PYTHON,
        ['-B', '-c', environment.PIPE_TEST_READER],
        { env: environment, stdio: ['pipe', 'pipe', 'pipe'] });
    let spawnFailed = false;
    child.stdout.pipe(process.stdout);
    child.stderr.pipe(process.stderr);
    child.on('error', () => { spawnFailed = true; });
    child.on('close', code => { process.exitCode = spawnFailed || code === null ? 1 : code; });
    const raw = Buffer.concat(chunks);
    if (environment.PIPE_TEST_MODE === 'hold-open') {
        child.stdin.write(Buffer.from(raw.toString('utf8'), 'utf8'));
    } else if (environment.PIPE_TEST_MODE === 'raw') {
        child.stdin.end(raw);
    } else {
        child.stdin.end(Buffer.from(raw.toString('utf8'), 'utf8'));
    }
});
'''
_OPEN_PIPE_READER = r'''
import json
import sys
import time
from tools.lab import run_local_service as service

owner = "123e4567-e89b-42d3-a456-426614174000"
control = service.DesktopControl(owner)
control.start()
items = [control.requests.get(timeout=5) for _ in range(3)]
deadline = time.monotonic() + 2
while not control.closed and time.monotonic() < deadline:
    time.sleep(0.005)
mail = items[1]["payload"]["payload"]
result = {
    "commands": [item["command"] for item in items],
    "stdin_encoding": sys.stdin.encoding,
    "reader_closed": control.closed,
    "reader_error": control.error,
    "unicode_round_trip": mail == {
        "kind": "mail", "title": "\u5408\u6210\u4ef6\u90ae",
        "sender": "\u00c9quipe fran\u00e7aise",
        "body": "\u4e2d\u6587 / d\u00e9j\u00e0 / \U0001f6f0\ufe0f",
        "expiryDays": 30, "attachments": []
    }
}
sys.stdout.write(json.dumps(result, ensure_ascii=True, separators=(",", ":")) + "\n")
sys.stdout.flush()
'''


class GmOwnedControlTests(unittest.TestCase):
    def _line(self, **overrides):
        return json.dumps({"version": 1, "ownerId": INSTANCE,
            "requestId": REQUEST_ID, "command": "gm", "payload": {"action": "view"},
            **overrides}) + "\n"

    def test_gm_uses_exact_owned_envelope_and_duplicate_ids_are_rejected(self):
        control = service.DesktopControl(INSTANCE, io.StringIO(self._line()), io.StringIO())
        control._read_requests()
        self.assertFalse(control.error)
        self.assertEqual(control.requests.get_nowait()["payload"], {"action": "view"})
        replay = service.DesktopControl(INSTANCE, io.StringIO(self._line() * 2), io.StringIO())
        replay._read_requests()
        self.assertTrue(replay.error)
        self.assertEqual(replay.requests.qsize(), 1)

    def test_arbitrary_commands_owner_payload_and_extra_arguments_cannot_cross_pipe(self):
        for overrides in ({"command": "shell"}, {"ownerId": REQUEST_ID},
                          {"payload": "status"}, {"path": "private.json"}):
            with self.subTest(overrides=tuple(overrides)):
                control = service.DesktopControl(INSTANCE, io.StringIO(self._line(**overrides)), io.StringIO())
                control._read_requests()
                self.assertTrue(control.error)
                self.assertTrue(control.requests.empty())

    def _read_through_gbk_text_stdio(self, raw, *, pass_raw=False):
        environment = os.environ.copy()
        node = shutil.which("node")
        if node is None:
            self.skipTest("Node.js is required for the supervisor-to-Python pipe test.")
        environment["PIPE_TEST_PYTHON"] = sys.executable
        environment["PIPE_TEST_READER"] = _GBK_PIPE_READER
        environment["PIPE_TEST_MODE"] = "raw" if pass_raw else "utf8"
        completed = subprocess.run(
            [node, "-e", _NODE_PIPE_BRIDGE], input=raw,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=service.ROOT,
            env=environment, timeout=15, check=False)
        self.assertEqual(completed.returncode, 0)
        return json.loads(completed.stdout.decode("ascii"))

    def test_utf8_byte_pipe_round_trips_chinese_french_and_emoji_under_gbk_stdio(self):
        request = {
            "version": 1, "ownerId": INSTANCE, "requestId": REQUEST_ID,
            "command": "gm",
            "payload": {"action": "send", "payload": {
                "kind": "mail", "title": "合成测试邮件", "sender": "Équipe française",
                "body": "中文 / déjà reçu / 🛰️", "expiryDays": 30, "attachments": [],
            }},
        }
        wire = (json.dumps(request, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")

        result = self._read_through_gbk_text_stdio(wire)

        self.assertEqual(result["stdin_encoding"].lower(), "gbk")
        self.assertTrue(result["accepted"])
        self.assertFalse(result["error"])
        self.assertEqual(result["payload"], request["payload"])

    def test_invalid_utf8_in_the_control_pipe_is_rejected(self):
        prefix = (f'{{"version":1,"ownerId":"{INSTANCE}","requestId":"{REQUEST_ID}",'
                  '"command":"gm","payload":{"body":"').encode("ascii")
        wire = prefix + b"\xff" + b'"}}\n'

        result = self._read_through_gbk_text_stdio(wire, pass_raw=True)

        self.assertEqual(result["stdin_encoding"].lower(), "gbk")
        self.assertFalse(result["accepted"])
        self.assertTrue(result["error"])

    def test_started_reader_returns_on_shutdown_while_parent_pipe_stays_open(self):
        node = shutil.which("node")
        if node is None:
            self.skipTest("Node.js is required for the supervisor-to-Python pipe test.")
        environment = os.environ.copy()
        environment.update({
            "PIPE_TEST_PYTHON": sys.executable,
            "PIPE_TEST_READER": _OPEN_PIPE_READER,
            "PIPE_TEST_MODE": "hold-open",
        })
        owner = "123e4567-e89b-42d3-a456-426614174000"
        mail = {
            "kind": "mail", "title": "\u5408\u6210\u4ef6\u90ae",
            "sender": "\u00c9quipe fran\u00e7aise",
            "body": "\u4e2d\u6587 / d\u00e9j\u00e0 / \U0001f6f0\ufe0f",
            "expiryDays": 30, "attachments": [],
        }
        frames = [
            {"version": 1, "ownerId": owner,
             "requestId": "124e4567-e89b-42d3-a456-426614174001", "command": "status"},
            {"version": 1, "ownerId": owner,
             "requestId": "124e4567-e89b-42d3-a456-426614174002",
             "command": "gm", "payload": {"action": "send", "payload": mail}},
            {"version": 1, "ownerId": owner,
             "requestId": "124e4567-e89b-42d3-a456-426614174003", "command": "shutdown"},
        ]
        wire = b"".join(
            (json.dumps(frame, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
            for frame in frames)
        completed = subprocess.run(
            [node, "-e", _NODE_PIPE_BRIDGE], input=wire, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, cwd=service.ROOT, env=environment,
            timeout=15, check=False)
        self.assertEqual(completed.returncode, 0, completed.stderr.decode("utf-8", errors="replace"))
        self.assertEqual(completed.stderr, b"")
        child = json.loads(completed.stdout.decode("ascii"))
        self.assertEqual(child["commands"], ["status", "gm", "shutdown"])
        self.assertEqual(child["stdin_encoding"].lower(), "gbk")
        self.assertTrue(child["reader_closed"])
        self.assertFalse(child["reader_error"])
        self.assertTrue(child["unicode_round_trip"])

    def test_utf8_wire_size_limit_counts_bytes(self):
        request = {"version": 1, "ownerId": INSTANCE, "requestId": REQUEST_ID,
                   "command": "gm", "payload": {"body": "é" * (service.MAX_CONTROL_BYTES // 2)}}
        wire = (json.dumps(request, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        self.assertGreater(len(wire), service.MAX_CONTROL_BYTES)

        control = service.DesktopControl(INSTANCE, io.BytesIO(wire), io.StringIO())
        control._read_requests()

        self.assertTrue(control.error)
        self.assertTrue(control.requests.empty())

    def _phase(self):
        phase = service.OwnedPhase({}, {"sha256": MANIFEST_HASH}, Path("unused"), INSTANCE)
        phase.process = FakeProcess()
        phase.verified = True
        return phase

    def test_business_conflict_returns_result_without_losing_verified_process(self):
        phase = self._phase()
        result = {"ok": False, "error": {"code": "gm-revision-conflict"}}
        phase.events.put({"event": "gm_response", "instance": INSTANCE,
                          "requestId": REQUEST_ID, "result": result})
        self.assertEqual(phase.gm(REQUEST_ID, {"action": "view"}), result)
        sent = json.loads(phase.process.stdin.lines[0])
        self.assertEqual(sent["instance"], INSTANCE)
        self.assertEqual(sent["requestId"], REQUEST_ID)
        self.assertTrue(phase.verified)
        self.assertIsNone(phase.process.poll())

    def test_wrong_correlation_or_unbounded_error_is_protocol_failure(self):
        for response_id, result in (
            (INSTANCE, {"ok": True, "value": {"revision": 1}}),
            (REQUEST_ID, {"ok": False, "error": {"code": "private secret"}}),
            (REQUEST_ID, {"ok": False, "error": {"code": "gm-invalid", "detail": "secret"}}),
        ):
            with self.subTest(response_id=response_id):
                phase = self._phase()
                phase.events.put({"event": "gm_response", "instance": INSTANCE,
                                  "requestId": response_id, "result": result})
                with self.assertRaises(service.ServiceError):
                    phase.gm(REQUEST_ID, {"action": "view"})

    def test_order_error_codes_are_accepted_by_private_gm_response(self):
        phase = self._phase()
        result = {"ok": False, "error": {"code": "order-coupon-unavailable"}}
        phase.events.put({"event": "gm_response", "instance": INSTANCE,
                          "requestId": REQUEST_ID, "result": result})
        self.assertEqual(phase.gm(REQUEST_ID, {
            "action": "order", "operation": "purchase",
            "orderId": "124e4567-e89b-42d3-a456-426614174002", "productId": 4171002,
        }), result)

    def _orders_module(self, catalog, prepared, receipt):
        module = ModuleType("v5_server.business.h09_local_orders")

        class LocalOrderError(RuntimeError):
            def __init__(self, code):
                self.code = code

        module.LocalOrderError = LocalOrderError
        module.catalog = Mock(return_value=catalog)
        module.prepare_purchase = Mock(return_value=prepared)
        module.commit_purchase = Mock(return_value=receipt)
        return module

    def test_order_catalog_and_purchase_use_service_contract_and_preserve_local_receipt(self):
        catalog = {"revision": 17, "products": [{"productId": 4171001,
            "name": "戒指", "listedPriceFen": 4900, "currency": "CNY",
            "kind": "payment", "grants": [{"id": 41710, "num": 1}]}],
            "coupon": {"available": True, "itemId": 41721, "expiresAt": 1900000000, "count": 1}}
        prepared = {"receipt": {}, "notifications": [], "expected_revision": 17,
                    "transactions": [], "duplicate": False}
        receipt = {"orderId": "124e4567-e89b-42d3-a456-426614174002", "status": "fulfilled",
                   "duplicate": False, "productId": 4171001, "listedPriceFen": 4900,
                   "currency": "CNY", "discountFen": 0, "finalPriceFen": 4900,
                   "chargedFen": 0, "actualRecharge": False, "couponItemId": None,
                   "grants": [{"id": 41710, "num": 1}], "revision": 18}
        orders = self._orders_module(catalog, prepared, receipt)
        events = []
        control = initialization._OwnedGmControl(object(), lambda name, **values: events.append((name, values)))
        order_id = "124e4567-e89b-42d3-a456-426614174002"
        with patch("v5_server.business.h09_local_orders", orders, create=True):
            catalog_response = asyncio.run(control.execute({"action": "order", "operation": "catalog"}))
            purchase_response = asyncio.run(control.execute({"action": "order", "operation": "purchase",
                "orderId": order_id, "productId": 4171001}))

        self.assertEqual(catalog_response, {"ok": True, "value": catalog})
        orders.catalog.assert_called_once_with(control.plan)
        orders.prepare_purchase.assert_called_once_with(control.plan, {"orderId": order_id, "productId": 4171001})
        orders.commit_purchase.assert_called_once_with(control.plan, prepared)
        self.assertEqual(purchase_response["value"]["delivery"], "next-login")
        self.assertEqual(purchase_response["value"]["chargedFen"], 0)
        self.assertIs(purchase_response["value"]["actualRecharge"], False)
        self.assertEqual(purchase_response["value"]["grants"], [{"id": 41710, "num": 1}])
        self.assertEqual(events[-1][0], "local_order_committed")

    def test_order_online_delivery_commits_before_push_and_marks_delivery(self):
        from v5_server.network.framing import ServerFrame

        timeline = []

        class Codec:
            def encode(self, _message, _values):
                return b"local-order-push"

        class Connection:
            kind = "game"
            state = "initialized"

            def prepare_notifications(self, pushes):
                self.pushes = pushes
                return [ServerFrame(command=30001, index=1, server_index=1,
                                    body=b"local-order-push", compress=0)]

            def publish_notifications(self, _frames):
                timeline.append("publish")

            def response_sent(self, _response, _frames):
                timeline.append("sent")

            def close(self):
                timeline.append("close")

        class Writer:
            def is_closing(self):
                return False

            def write(self, _frame):
                timeline.append("write")

            async def drain(self):
                timeline.append("drain")

            def close(self):
                timeline.append("writer-close")

        pushes = [(30001, "p30_pb.sc_30001", {"result": 0})]
        prepared = {"receipt": {}, "notifications": pushes, "expected_revision": 17,
                    "transactions": [], "duplicate": False}
        receipt = {"orderId": "124e4567-e89b-42d3-a456-426614174002", "status": "fulfilled",
                   "duplicate": False, "productId": 4171001, "listedPriceFen": 4900,
                   "currency": "CNY", "discountFen": 0, "finalPriceFen": 4900,
                   "chargedFen": 0, "actualRecharge": False, "couponItemId": None,
                   "grants": [{"id": 41710, "num": 1}], "revision": 18}
        orders = self._orders_module({}, prepared, receipt)
        orders.commit_purchase.side_effect = lambda *_args: timeline.append("commit") or receipt
        connection, writer = Connection(), Writer()
        events = []
        control = initialization._OwnedGmControl(
            type("Plan", (), {"_codec": Codec()})(),
            lambda name, **values: events.append((name, values)))
        control.connections[connection] = writer

        with patch("v5_server.business.h09_local_orders", orders, create=True):
            result = asyncio.run(control.execute({"action": "order", "operation": "purchase",
                "orderId": receipt["orderId"], "productId": 4171001}))

        self.assertEqual(timeline, ["commit", "publish", "write", "drain", "sent"])
        self.assertEqual(result["value"]["delivery"], "online")
        self.assertEqual(connection.pushes, pushes)
        self.assertEqual(events[-1][1]["delivery"], "online")

    def test_order_retry_does_not_replay_notifications_and_malformed_order_is_rejected(self):
        prepared = {"receipt": {}, "notifications": [], "expected_revision": 18,
                    "transactions": [], "duplicate": True}
        receipt = {"orderId": "124e4567-e89b-42d3-a456-426614174002", "status": "fulfilled",
                   "duplicate": True, "productId": 4171001, "listedPriceFen": 4900,
                   "currency": "CNY", "discountFen": 0, "finalPriceFen": 4900,
                   "chargedFen": 0, "actualRecharge": False, "couponItemId": None,
                   "grants": [{"id": 41710, "num": 1}], "revision": 18}
        orders = self._orders_module({}, prepared, receipt)
        control = initialization._OwnedGmControl(object(), lambda *_args, **_values: None)
        with patch("v5_server.business.h09_local_orders", orders, create=True):
            duplicate = asyncio.run(control.execute({"action": "order", "operation": "purchase",
                "orderId": receipt["orderId"], "productId": 4171001}))
            invalid = asyncio.run(control.execute({"action": "order", "operation": "purchase",
                "orderId": receipt["orderId"], "productId": 4171001, "priceFen": 1}))

        self.assertIs(duplicate["value"]["duplicate"], True)
        self.assertEqual(duplicate["value"]["delivery"], "next-login")
        self.assertEqual(invalid, {"ok": False, "error": {"code": "order-invalid-request"}})
        orders.commit_purchase.assert_called_once_with(control.plan, prepared)

    def test_unverified_child_cannot_receive_gm_or_bypass_shutdown_contract(self):
        phase = self._phase()
        phase.verified = False
        with self.assertRaises(service.ServiceError):
            phase.gm(REQUEST_ID, {"action": "view"})
        self.assertEqual(phase.process.stdin.lines, [])

    def test_large_catalog_reply_survives_owned_pump_and_desktop_output(self):
        from v5_server.business.h08_mail_catalog import DISPLAY_ITEMS
        result = {"ok": True, "value": {"revision": 1, "items": list(DISPLAY_ITEMS),
                  "characters": [], "history": []}}
        event = {"event": "gm_response", "instance": INSTANCE,
                 "requestId": REQUEST_ID, "result": result}
        line = json.dumps(event, ensure_ascii=True) + "\n"
        self.assertGreater(len(line), service.MAX_CONTROL_BYTES)
        self.assertLess(len(line), service.MAX_CONTROL_RESPONSE_BYTES)
        phase = self._phase()
        phase.journal = io.StringIO()
        phase.process.stdout = io.StringIO(line)
        phase._pump()
        self.assertEqual(phase.gm(REQUEST_ID, {"action": "view"}), result)
        output = io.StringIO()
        control = service.DesktopControl(INSTANCE, io.StringIO(), output)
        self.assertTrue(control.send("gm-response", requestId=REQUEST_ID, result=result))
        self.assertEqual(json.loads(output.getvalue())["result"], result)

    def test_response_budget_does_not_enlarge_command_budget(self):
        oversized = "x" * (service.MAX_CONTROL_BYTES + 1)
        control = service.DesktopControl(INSTANCE, io.StringIO(
            self._line(payload={"action": "view", "extra": oversized})), io.StringIO())
        control._read_requests()
        self.assertTrue(control.error)
        self.assertTrue(control.requests.empty())
        with self.assertRaisesRegex(service.ServiceError, "desktop-response-too-large"):
            control.send("gm-response", value="x" * service.MAX_CONTROL_RESPONSE_BYTES)
        phase = self._phase()
        phase.journal = io.StringIO()
        phase.process.stdout = io.StringIO("x" * (service.MAX_CONTROL_RESPONSE_BYTES + 1) + "\n")
        phase._pump()
        self.assertEqual(phase.events.get_nowait(), {"event": "invalid-record"})


if __name__ == "__main__":
    unittest.main()
