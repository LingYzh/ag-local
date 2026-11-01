from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
NETWORK_ROOT = ROOT / "tests" / "network"
for path in (ROOT, NETWORK_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import test_h07_gear_rpc as gear_rpc_helpers
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec


class ModuleServantRpcCompletionTests(unittest.TestCase):
    """Wire-level checks for module resolve and servant decompose composition.

    Reuse the gear RPC fixture and connection helpers without inheriting its
    TestCase, so its tests are not collected or run a second time.
    """

    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(gear_rpc_helpers._SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _plan(self, path, values):
        return gear_rpc_helpers.GearAtomicRpcTests._plan(self, path, values)

    def _connection(self, plan):
        return gear_rpc_helpers.GearAtomicRpcTests._connection(self, plan)

    def _send(self, connection, command, request):
        return gear_rpc_helpers.GearAtomicRpcTests._send(self, connection, command, request)

    def _fixture_values(self):
        return {
            46011: {"servant_list": [
                {"uid": 101, "id": 2420001, "stage": 1, "is_locked": 0},
                {"uid": 201, "id": 2350001, "stage": 1, "is_locked": 0},
                {"uid": 202, "id": 2450001, "stage": 1, "is_locked": 0},
                {"uid": 203, "id": 2350001, "stage": 1, "is_locked": 0},
            ]},
            17009: {"material_list": [
                {"id": 40201, "num": 7},
                {"id": 41201, "num": 40},
                {"id": 41601, "num": 5},
                {"id": 81011, "num": 8},
            ]},
        }

    def _assert_inventory_precedes_response(self, frames, response_command):
        commands = [frame.command for frame in frames]
        self.assertEqual(commands[-1], response_command)
        self.assertEqual(commands.count(17023), 1, commands)
        inventory_index = commands.index(17023)
        response_index = commands.index(response_command)
        self.assertLess(inventory_index, response_index)
        self.assertLess(frames[inventory_index].server_index, frames[response_index].server_index)
        return self.codec.decode("p17_pb.sc_17023", frames[inventory_index].body)

    def _normal_amounts(self, notification):
        return {row["id"]: row["num"] for row in notification.get("normal_items", [])}

    def test_merge_notifies_new_uid_before_reply_and_reserves_consumed_history(self):
        from v5_server.business.h07_gear_rpc import next_instance_ids
        from v5_server.business.h07_settings_store import _extend_granted_role_targets, SettingsStoreError

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "merge.json"
        values = self._fixture_values()
        values[46011]["servant_list"] += [
            {"uid": 3001, "id": 2520000, "stage": 1, "is_locked": 0},
            {"uid": 3002, "id": 2520000, "stage": 1, "is_locked": 0},
            {"uid": 3010, "id": 2520009, "stage": 1, "is_locked": 0},
        ]
        values[12099] = {"hide_list": []}
        values[52001] = {"servant_info": []}
        plan = self._plan(path, values)
        connection = self._connection(plan)

        def project():
            overlays = {}
            state = plan._role_projection(
                plan._now(), plan._settings_store.snapshot(),
                plan._base_balances, plan._base_sources, provider_overlays=overlays,
            )
            return state, overlays

        result, frames = self._send(connection, 46030, {
            "servant_id": 2520009, "cost_uid_list": [3001],
        })
        self.assertEqual(result, {"result": 0, "servant_uid": 3011})
        inventory = self._assert_inventory_precedes_response(frames, 46031)
        self.assertEqual(inventory["weapon_list"], [
            {"uid": 3001, "item": {"id": 2520000, "num": 0}},
            {"uid": 3011, "item": {"id": 2520009, "num": 1}},
        ])
        self.assertNotIn(46011, [f.command for f in frames])
        state, providers = project()
        self.assertEqual(state[1][2], 9900)
        self.assertEqual(providers[52001]["servant_info"], [{"id": 2520009, "is_view": 0}])
        self.assertEqual(next_instance_ids(plan, plan._settings_store.snapshot(), 1), [3012])

        # The callback can lock its newly acquired instance immediately, and a
        # subsequent domain projector can consume it without resurrecting donors.
        for lock_value in (1, 0):
            result, _ = self._send(connection, 46014, {"uid": 3011, "is_lock": lock_value})
            self.assertEqual(result, {"result": 0})
        result, _ = self._send(connection, 46012, {
            "refined_type": 0, "uid": 3010, "cost_uid": 3011,
        })
        self.assertEqual(result, {"result": 0})
        self.assertEqual(next_instance_ids(plan, plan._settings_store.snapshot(), 1), [3012])
        result, frames = self._send(connection, 46030, {
            "servant_id": 2520009, "cost_uid_list": [3002],
        })
        self.assertEqual(result, {"result": 0, "servant_uid": 3012})
        self._assert_inventory_precedes_response(frames, 46031)
        before_cold = project()
        servant_rows = {r["uid"]: r for r in before_cold[1][46011]["servant_list"]}
        self.assertEqual(servant_rows[3010]["stage"], 2)
        self.assertEqual(servant_rows[3012], {"uid": 3012, "id": 2520009, "stage": 1, "is_locked": 0})
        self.assertTrue({3001, 3002, 3011}.isdisjoint(servant_rows))
        self.assertEqual(before_cold[1][52001]["servant_info"], [{"id": 2520009, "is_view": 0}])
        committed = path.read_bytes()
        for command, request in (
            (46030, {"servant_id": 2520009, "cost_uid_list": [3001]}),
            (46030, {"servant_id": 2520009, "cost_uid_list": [3012, 3012]}),
            (46014, {"uid": 3011, "is_lock": 1}),
        ):
            result, frames = self._send(connection, command, request)
            self.assertEqual(result["result"], 2)
            self.assertEqual([f.command for f in frames], [command + 1])
            self.assertEqual(path.read_bytes(), committed)
            self.assertEqual(connection._state, "initialized")
        capabilities = {"servant_lock": {3011}, "servant_refine": {3011}}
        for uid in (3011, 3013, True, 0x10000000000000000):
            with self.assertRaises(SettingsStoreError):
                _extend_granted_role_targets(deepcopy(capabilities), {
                    "kind": "servant_merge", "request": {"new_uid": uid},
                })
        plan._settings_store.close()
        reopened = self._plan(path, values)
        overlays = {}
        cold_state = reopened._role_projection(
            reopened._now(), reopened._settings_store.snapshot(),
            reopened._base_balances, reopened._base_sources, provider_overlays=overlays,
        )
        self.assertEqual((cold_state, overlays), before_cold)
        self.assertEqual(next_instance_ids(reopened, reopened._settings_store.snapshot(), 1), [3013])
        self.assertEqual(path.read_bytes(), committed)

    def test_module_and_servant_transactions_notify_absolute_wallet_and_cold_replay(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "modules-servants.json"
        values = self._fixture_values()
        plan = self._plan(path, values)
        connection = self._connection(plan)

        initial_settings = deepcopy(plan._settings_store.snapshot())
        initial_archive = path.read_bytes()
        invalid_requests = (
            (14118, {"item_list": [
                {"id": 81011, "num": 1}, {"id": 81011, "num": 1},
            ]}),
            (14118, {"item_list": [{"id": 81011, "num": 99}]}),
            (46032, {"servant_list": [201, 201]}),
        )
        for command, request in invalid_requests:
            result, frames = self._send(connection, command, request)
            with self.subTest(command=command, request=request):
                self.assertEqual(result.get("result"), 2)
                self.assertEqual([frame.command for frame in frames], [command + 1])
                self.assertEqual(connection._state, "initialized")
                self.assertEqual(plan._settings_store.snapshot(), initial_settings)
                self.assertEqual(path.read_bytes(), initial_archive)

        result, _frames = self._send(connection, 46014, {"uid": 201, "is_lock": 1})
        self.assertEqual(result, {"result": 0})
        locked_archive = path.read_bytes()
        result, _frames = self._send(connection, 46032, {"servant_list": [201]})
        self.assertEqual(result.get("result"), 2)
        self.assertEqual(connection._state, "initialized")
        self.assertEqual(path.read_bytes(), locked_archive)
        result, _frames = self._send(connection, 46014, {"uid": 201, "is_lock": 0})
        self.assertEqual(result, {"result": 0})

        result, frames = self._send(connection, 14118, {
            "item_list": [{"id": 81011, "num": 2}],
        })
        self.assertEqual(result, {"result": 0})
        notification = self._assert_inventory_precedes_response(frames, 14119)
        self.assertEqual(self._normal_amounts(notification), {81011: 6, 41601: 13})
        self.assertEqual([frame.command for frame in frames], [17023, 14119])

        result, frames = self._send(connection, 46032, {"servant_list": [201, 202]})
        self.assertEqual(result, {
            "result": 0, "return_list": [{"id": 40201, "num": 4}],
        })
        notification = self._assert_inventory_precedes_response(frames, 46033)
        self.assertEqual(self._normal_amounts(notification), {40201: 11})
        self.assertEqual(notification.get("weapon_list"), [
            {"uid": 201, "item": {"id": 2350001, "num": 0}},
            {"uid": 202, "item": {"id": 2450001, "num": 0}},
        ])
        self.assertEqual([frame.command for frame in frames], [17023, 46033])

        committed_pair = path.read_bytes()
        committed_pair_settings = deepcopy(plan._settings_store.snapshot())
        result, frames = self._send(connection, 14118, {
            "item_list": [
                {"id": 81011, "num": 1}, {"id": 81011, "num": 1},
            ],
        })
        self.assertEqual(result, {"result": 2})
        self.assertEqual([frame.command for frame in frames], [14119])
        self.assertEqual(path.read_bytes(), committed_pair)
        self.assertEqual(plan._settings_store.snapshot(), committed_pair_settings)
        self.assertEqual(connection._state, "initialized")

        result, frames = self._send(connection, 14118, {
            "item_list": [{"id": 81011, "num": 1}],
        })
        self.assertEqual(result, {"result": 0})
        notification = self._assert_inventory_precedes_response(frames, 14119)
        self.assertEqual(self._normal_amounts(notification), {81011: 5, 41601: 17})

        result, frames = self._send(connection, 46032, {"servant_list": [203]})
        self.assertEqual(result, {
            "result": 0, "return_list": [{"id": 40201, "num": 1}],
        })
        notification = self._assert_inventory_precedes_response(frames, 46033)
        self.assertEqual(self._normal_amounts(notification), {40201: 12})
        self.assertEqual(notification.get("weapon_list"), [
            {"uid": 203, "item": {"id": 2350001, "num": 0}},
        ])

        final_archive = path.read_bytes()
        final_settings = deepcopy(plan._settings_store.snapshot())
        self.assertEqual(final_settings["revision"], 6)
        self.assertEqual(len(final_settings["role_transactions"]), 6)
        self.assertEqual(connection._state, "initialized")
        for lock_value in (1, 0):
            result, frames = self._send(connection, 46014, {
                "uid": 201, "is_lock": lock_value,
            })
            self.assertEqual(result, {"result": 2})
            self.assertEqual([frame.command for frame in frames], [46015])
            self.assertEqual(path.read_bytes(), final_archive)
            self.assertEqual(plan._settings_store.snapshot(), final_settings)
            self.assertEqual(connection._state, "initialized")

        overlays = {}
        before_cold = plan._role_projection(
            plan._now(), final_settings, plan._base_balances, plan._base_sources,
            provider_overlays=overlays,
        )
        self.assertEqual(
            {item_id: before_cold[1][item_id] for item_id in (81011, 41601, 40201)},
            {81011: 5, 41601: 17, 40201: 12},
        )
        self.assertEqual(
            {item_id: before_cold[2][item_id] for item_id in (81011, 41601, 40201)},
            {81011: 17009, 41601: 17009, 40201: 17009},
        )
        self.assertEqual(
            {row["uid"] for row in overlays[46011]["servant_list"]}, {101},
        )

        plan._settings_store.close()
        reopened = self._plan(path, values)
        reopened_overlays = {}
        after_cold = reopened._role_projection(
            reopened._now(), reopened._settings_store.snapshot(),
            reopened._base_balances, reopened._base_sources,
            provider_overlays=reopened_overlays,
        )
        self.assertEqual(after_cold, before_cold)
        self.assertEqual(reopened_overlays, overlays)
        self.assertEqual(path.read_bytes(), final_archive)


if __name__ == "__main__":
    unittest.main()
