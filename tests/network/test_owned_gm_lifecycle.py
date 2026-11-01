"""Exercise the real listeners and owned GM pipe across business errors."""
import asyncio
import contextlib
import json
from io import StringIO
import unittest
from unittest.mock import patch

from tests.network.test_h05_tls_resources_lifecycle import (
    BattleListenerLifecycleTests as Support, _QueuedInput, _Sessions, INSTANCE,
)
from v5_server.business import h05_tls_resources_probe as probe
from v5_server.network.battle_endpoint import BattleEndpoint


class OwnedGmLifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_business_failure_then_view_status_and_graceful_shutdown(self):
        support = Support()
        context, prepared = support._fixture()
        stream = _QueuedInput()
        output, errors = StringIO(), StringIO()
        received = []

        async def handler(payload):
            received.append(payload)
            if payload.get("action") == "send":
                return {"ok": False, "error": {"code": "gm-revision-conflict"}}
            return {"ok": True, "value": {"revision": 2}}

        def send(payload, instance=INSTANCE, request_id="124e4567-e89b-42d3-a456-426614174001"):
            stream._items.put(json.dumps({"command": "gm", "instance": instance,
                "requestId": request_id, "payload": payload}) + "\n")

        with patch.object(probe.sys, "stdin", stream), contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            task = asyncio.create_task(probe.serve(context, prepared,
                additional_listeners=support._tcp_listeners(context),
                datagram_listener=probe.DatagramListener(context["manifest"]["listeners"][3],
                    lambda: BattleEndpoint(_Sessions())), owned_control_handler=handler))
            try:
                await support._wait_for_event(output, task, "ready")
                send({"action": "send"}, instance="wrong-owner")
                await support._wait_for_event(output, task, "control_rejected")
                self.assertEqual(received, [])
                send({"action": "send"})
                first = await support._wait_for_event(output, task, "gm_response")
                self.assertEqual(first["result"]["error"]["code"], "gm-revision-conflict")
                send({"action": "view"}, request_id="124e4567-e89b-42d3-a456-426614174002")
                deadline = asyncio.get_running_loop().time() + 3
                while len([row for row in support._events(output) if row["event"] == "gm_response"]) < 2:
                    self.assertLess(asyncio.get_running_loop().time(), deadline)
                    await asyncio.sleep(0.005)
                stream._items.put(json.dumps({"command": "status", "instance": INSTANCE}) + "\n")
                await support._wait_for_event(output, task, "status")
                stream.shutdown()
                self.assertEqual(await asyncio.wait_for(task, 3), 0)
            finally:
                if not task.done():
                    stream.shutdown()
                    await asyncio.wait_for(task, 3)
        self.assertEqual([item["action"] for item in received], ["send", "view"])
        self.assertEqual(errors.getvalue(), "")
        self.assertEqual(support._events(output)[-1]["event"], "stopped")


if __name__ == "__main__":
    unittest.main()
