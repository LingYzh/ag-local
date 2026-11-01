"""Client-aligned mail expiry projections and soft RPC failures."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
NETWORK_TESTS = str(ROOT / "tests" / "network")
if NETWORK_TESTS not in sys.path:
    sys.path.insert(0, NETWORK_TESTS)

import test_h07_navigation as nav_fixture
from v5_server.network.framing import ClientFrame


OLD_LOG_NOW = 1_793_207_344
EXPECTED_OLD_EXPIRED_IDS = {
    281475045250030,
    900000000001,
    900000000002,
    900000000003,
    900000000004,
}


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError("mail-expiry-helper-load-failed")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class H08MailExpiryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        nav_fixture.H07NavigationTests.setUpClass()
        cls.codec = nav_fixture.H07NavigationTests.codec

    def _rpc(self, connection, command, request_name, request, response_name, index, ack):
        body = self.codec.encode(request_name, request)
        responses = connection.handle(ClientFrame(command, index, ack, body, 8))
        self.assertEqual(len(responses), 1)
        for response in responses:
            connection.response_sent(response, responses)
        return responses[0], self.codec.decode(response_name, responses[0].body)

    def _make_deadline_runtime(self, start_now: int, deadline: int):
        harness = nav_fixture.H07NavigationTests("runTest")
        harness.setUp()
        harness.now = start_now
        original_catalog_value = nav_fixture._catalog_value

        def deadline_catalog(codec, **kwargs):
            value = original_catalog_value(codec, **kwargs)
            value["inbox"]["mail_list"][0]["timeout_timestamp"] = deadline
            value["inbox"]["mail_list"][1]["timeout_timestamp"] = deadline
            value["inbox"]["mail_list"][2]["timeout_timestamp"] = deadline + 1_000
            return value

        with patch.object(nav_fixture, "_catalog_value", side_effect=deadline_catalog):
            fixture, connection, init_frames = harness.make_runtime()
        for response in init_frames:
            connection.response_sent(response, init_frames)
        return harness, fixture, connection, init_frames

    def test_expired_detail_and_collection_soft_errors_keep_session_usable(self):
        deadline = 1_900_000_000
        start_now = deadline - 1
        harness, fixture, connection, init_frames = self._make_deadline_runtime(
            start_now, deadline,
        )
        self.addCleanup(harness.doCleanups)
        plan = fixture.plan
        expired_id, other_expired_id, future_id = nav_fixture.MAIL_IDS
        ack = init_frames[-1].server_index
        index = 1

        # Create a collection while the mail is still valid, then cross its exact
        # deadline using the fixture clock without changing stored timestamps.
        response, values = self._rpc(
            connection, 30014, "p30_pb.cs_30014",
            {"mail_id": expired_id, "opt": 1}, "p30_pb.sc_30015", index, ack,
        )
        self.assertEqual(values["result"], 0)
        self.assertEqual(values["collect_mail"]["id"], expired_id)
        ack, index = response.server_index, index + 1
        fixture.now[0] = deadline

        state_before_detail = plan._settings_store.snapshot()
        response, values = self._rpc(
            connection, 30008, "p30_pb.cs_30008", {"id": expired_id},
            "p30_pb.sc_30009", index, ack,
        )
        self.assertEqual(values, {"result": 2})
        self.assertEqual(plan._settings_store.snapshot(), state_before_detail)
        self.assertEqual(connection.state, "initialized")
        ack, index = response.server_index, index + 1

        # A new expired favorite is also a soft failure and does not write.
        state_before_favorite = plan._settings_store.snapshot()
        response, values = self._rpc(
            connection, 30014, "p30_pb.cs_30014",
            {"mail_id": other_expired_id, "opt": 1}, "p30_pb.sc_30015", index, ack,
        )
        self.assertEqual(values, {"result": 2})
        self.assertEqual(plan._settings_store.snapshot(), state_before_favorite)
        self.assertEqual(connection.state, "initialized")
        ack, index = response.server_index, index + 1

        # The already collected expired mail remains readable in the collection
        # archive and can be removed there.
        response, values = self._rpc(
            connection, 30022, "p30_pb.cs_30022", {"mail_id": expired_id},
            "p30_pb.sc_30023", index, ack,
        )
        self.assertEqual(values["result"], 0)
        self.assertEqual(values["detail_info"]["id"], expired_id)
        ack, index = response.server_index, index + 1
        response, values = self._rpc(
            connection, 30014, "p30_pb.cs_30014",
            {"mail_id": expired_id, "opt": 0}, "p30_pb.sc_30015", index, ack,
        )
        self.assertEqual(values, {"result": 0})
        ack, index = response.server_index, index + 1
        self.assertEqual(
            plan._navigation_catalog.render_collection(plan._settings_store.snapshot())[
                "collect_total_num"
            ],
            0,
        )

        # Heartbeat and normal mail operations still work after the expired
        # detail's result=2; future details continue to persist a read mark.
        heartbeat = connection.handle(ClientFrame(
            10050, 0, ack, self.codec.encode("p10_pb.cs_10050", {"need_request": 1}), 8,
        ))
        self.assertEqual([frame.command for frame in heartbeat], [10051])
        for frame in heartbeat:
            connection.response_sent(frame, heartbeat)
        ack = heartbeat[-1].server_index
        response, values = self._rpc(
            connection, 30002, "p30_pb.cs_30002", {}, "p30_pb.sc_30003", index, ack,
        )
        returned_ids = {row["id"] for row in values["mail_list"]}
        self.assertEqual(returned_ids, {future_id})
        self.assertEqual(values["total_num"], 1)
        ack, index = response.server_index, index + 1
        response, values = self._rpc(
            connection, 30008, "p30_pb.cs_30008", {"id": future_id},
            "p30_pb.sc_30009", index, ack,
        )
        self.assertEqual(values["result"], 0)
        self.assertEqual(values["detail_info"]["id"], future_id)
        self.assertEqual(connection.state, "initialized")

    def test_current_frozen_catalog_filters_five_and_cold_reopens_identically(self):
        inventory = _load_module(
            "h08_mail_expiry_inventory",
            ROOT / "qa" / "h08-contract-exhaustion-20261029" / "inventory.py",
        )
        perf = inventory.load(
            "h08_mail_expiry_perf",
            "qa/h08-task-station-perf-20261025/perf-after.py",
        )
        modes = inventory.load(
            "h08_mail_expiry_modes",
            "qa/h08-credentialless-modes-20261025/modes-integration.py",
        )
        helper = perf.load_resource_helper("after")
        profile, _manifest_raw, _manifest, artifacts = helper.replay._profile_artifacts()
        config = helper.replay._session_config(artifacts["local_session_config"])
        formal = Path(profile["store_path"])
        formal_raw = formal.read_bytes()
        baseline = json.loads(
            (ROOT / "qa" / "h08-contract-exhaustion-20261029" / "baseline.json").read_bytes()
        )
        fixture_raw = (
            ROOT / "qa" / "h08-contract-exhaustion-20261029" / "before" / "settings.json"
        ).read_bytes()
        self.assertEqual(hashlib.sha256(fixture_raw).hexdigest(), baseline["save_sha256"])
        state = json.loads(fixture_raw)
        self.assertEqual((state["revision"], len(state["role_transactions"])), (576, 481))
        now = json.loads((ROOT / "qa" / "h08-contract-exhaustion-20261029"
                          / "integration.json").read_bytes())["timestamp"]

        def open_case(label):
            directory = tempfile.TemporaryDirectory(prefix="ag-mail-expiry-cold-")
            self.addCleanup(directory.cleanup)
            _store, plan, _connection = perf.make_plan(
                helper, artifacts, config, fixture_raw, now, directory.name,
            )
            self.addCleanup(plan.close)
            modes.snapshot(helper, plan)
            settings = plan._settings_store.snapshot()
            catalog = plan._navigation_catalog.with_gm(settings)
            historical_inbox = catalog.render_inbox(settings, now=OLD_LOG_NOW)
            historical_summary = catalog.render_summary(settings, now=OLD_LOG_NOW)
            expired_ids = {
                row["id"] for row in catalog._inbox["mail_list"]
                if catalog.is_mail_expired(row["id"], OLD_LOG_NOW) is True
            }
            self.assertEqual(expired_ids, EXPECTED_OLD_EXPIRED_IDS)
            self.assertEqual(historical_inbox["total_num"], 13)
            self.assertEqual(historical_summary["total_number"], 13)

            connection, init_frames = modes.init_authenticated(plan, config, now)
            initialization_summary = modes.decode(plan, 30001, init_frames)
            self.assertEqual(initialization_summary["total_number"], 13)
            rpc_list = modes.decode(plan, 30003, modes.send_rpc(plan, connection, 30002, {}))
            rpc_ids = {row["id"] for row in rpc_list["mail_list"]}
            self.assertEqual(rpc_ids & EXPECTED_OLD_EXPIRED_IDS, set())
            self.assertEqual(rpc_list["total_num"], 13)
            before = plan._settings_store.snapshot()
            soft_errors = {}
            for mail_id in sorted(EXPECTED_OLD_EXPIRED_IDS):
                reply = modes.decode(
                    plan, 30009,
                    modes.send_rpc(plan, connection, 30008, {"id": mail_id}),
                )
                soft_errors[mail_id] = reply
                self.assertEqual(reply, {"result": 2})
                self.assertEqual(plan._settings_store.snapshot(), before)
            after_list = modes.decode(plan, 30003, modes.send_rpc(plan, connection, 30002, {}))
            after_ids = {row["id"] for row in after_list["mail_list"]}
            self.assertEqual(after_ids, rpc_ids)
            self.assertEqual(connection.state, "initialized")

            collection = catalog.render_collection(settings)
            self.assertEqual([row["id"] for row in collection["collect_mail_list"]], [165])
            result = {
                "expired_ids": sorted(expired_ids),
                "visible_ids": sorted(rpc_ids),
                "summary": historical_summary,
                "wire_total": rpc_list["total_num"],
                "soft_errors": {str(key): value for key, value in soft_errors.items()},
                "collection_ids": [row["id"] for row in collection["collect_mail_list"]],
                "provider_count": len(plan._items),
            }
            self.assertEqual(formal.read_bytes(), formal_raw)
            return result

        warm = open_case("warm")
        cold = open_case("cold")
        self.assertEqual(warm, cold)
        self.assertEqual(formal.read_bytes(), formal_raw)
        self.assertEqual(hashlib.sha256(fixture_raw).hexdigest(), baseline["save_sha256"])


if __name__ == "__main__":
    unittest.main()
