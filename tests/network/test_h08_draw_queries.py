from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "tests" / "network") not in sys.path:
    sys.path.insert(0, str(ROOT / "tests" / "network"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import test_h07_account_snapshot as snapshot_support
import test_h08_draw_selection as selection_support
from v5_server.business import h08_draw_queries as draw_queries
from v5_server.business import h08_draw_details_rules as draw_details
from v5_server.business.h07_account_snapshot import InitializationError, OwnAccountConnection
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec, CodecError
from v5_server.network.framing import ClientFrame


_SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
_DRAW_ROWS = (
    (5030601, 17),
    (5030301, 23),
    (3000801, 31),
    (4080101, 42),
    (10002, 56),
    (3200901, 63),
)
_DUPLICATE_PROVIDER_COUNT = 7
_NATIVE_UPS = {
    5030601: 1053,
    5030301: 1054,
    3000801: 1028,
    4080101: 1015,
    10002: 2590000,
    3200901: 1061,
}


class H08DrawQueriesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        snapshot_support.H07OwnAccountSnapshotTests.setUpClass()
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def setUp(self):
        self.fixture = snapshot_support.H07OwnAccountSnapshotTests(methodName="runTest")
        self.fixture.setUp()
        self.codec = self.fixture.plan._codec
        self._install_rig(_DUPLICATE_PROVIDER_COUNT)

    def _provider_values(self):
        values = snapshot_support._minimum_message(self.codec, "p16_pb.sc_16015")
        values["draw_info_list"] = [
            {
                "id": pool_id,
                "ssr_draw_times": ssr_draw_times,
                "up": index % 2,
                "up_times": index + 3,
                "is_new": index % 2,
            }
            for index, (pool_id, ssr_draw_times) in enumerate(_DRAW_ROWS)
        ]
        return values

    def _install_rig(self, provider_count: int):
        seed = deepcopy(self.fixture.seed)
        plan_value = deepcopy(self.fixture.plan_value)
        provider_items = []
        provider_records = []
        for _ in range(provider_count):
            provider_records.append({
                "command": 16015,
                "message": "p16_pb.sc_16015",
                "values": self._provider_values(),
            })
            provider_items.append({
                "command": 16015,
                "message": "p16_pb.sc_16015",
                "provider": "snapshot",
            })
        seed["records"][-1:-1] = provider_records
        plan_value["items"][-1:-1] = provider_items

        old_plan = getattr(self.fixture, "plan", None)
        if old_plan is not None:
            old_plan.close()
        self.fixture.plan = self.fixture.make_plan(seed=seed, plan=plan_value)
        self.addCleanup(self.fixture.plan.close)
        self.plan = self.fixture.plan
        self.connection = self.fixture._authenticated_game()
        self.init_frames = self.connection.handle(ClientFrame(10200, 0, 0, b"", 8))
        self.assertEqual(self.connection.state, "initialized")
        self.seed_before = deepcopy(self.plan._seed)
        self.content_before = deepcopy(self.plan._content)

    def _frame(self, command: int, pool_id: int, *, index: int | None = None):
        request_message = f"p16_pb.cs_{command}"
        next_index = self.connection._last_request_index + 1 if index is None else index
        body = self.codec.encode(request_message, {"id": pool_id})
        return ClientFrame(
            command, next_index, self.connection._highest_server_index, body, 8,
        )

    def _decoded_response(self, response, command: int):
        return self.codec.decode(f"p16_pb.sc_{command + 1}", response.body)

    def _projected_values_with_up(self, up_by_pool: dict[int, int]):
        original_project = self.plan._provider_values

        def projected_values(now):
            values = [deepcopy(item) for item in original_project(now)]
            for provider in values:
                rows = provider.get("draw_info_list")
                if type(rows) is not list:
                    continue
                for row in rows:
                    if type(row) is dict and row.get("id") in up_by_pool:
                        row["up"] = up_by_pool[row["id"]]
            return tuple(values)

        return patch.object(self.plan, "_provider_values", side_effect=projected_values)

    def test_history_query_uses_each_local_provider_pool_and_returns_empty_local_history(self):
        first_server_index = self.connection._next_server_index
        with patch.object(self.plan, "_save_setting", wraps=self.plan._save_setting) as save_setting:
            results = []
            for expected_index, (pool_id, expected_ssr) in enumerate(_DRAW_ROWS, 1):
                frame = self._frame(16012, pool_id, index=expected_index)
                response, = draw_queries.handle_draw_query_rpc(self.connection, frame)
                decoded = self._decoded_response(response, 16012)
                self.assertEqual((response.command, response.index, response.server_index),
                                 (16013, expected_index, first_server_index + expected_index - 1))
                self.assertEqual(decoded.get("result"), 0)
                self.assertEqual(decoded.get("ssr_draw_times"), expected_ssr)
                self.assertEqual(decoded.get("draw_record_list", []), [])
                results.append(decoded["ssr_draw_times"])
            save_setting.assert_not_called()

        self.assertEqual(results, [value for _pool_id, value in _DRAW_ROWS])
        self.assertEqual(self.plan._seed, self.seed_before)
        self.assertEqual(self.plan._content, self.content_before)
        self.assertIsNone(self.plan._settings_store)
        self.assertEqual(self.connection._last_request_index, len(_DRAW_ROWS))

    def test_history_query_uses_projected_ssr_draw_times(self):
        original_project = self.plan._provider_values
        target_pool_id = _DRAW_ROWS[0][0]

        def projected_values(now):
            values = [deepcopy(item) for item in original_project(now)]
            for provider in values:
                if provider.get("draw_info_list"):
                    provider["draw_info_list"][0]["ssr_draw_times"] = 91
            return tuple(values)

        with patch.object(self.plan, "_provider_values", side_effect=projected_values):
            response, = draw_queries.handle_draw_query_rpc(
                self.connection, self._frame(16012, target_pool_id),
            )

        decoded = self._decoded_response(response, 16012)
        self.assertEqual(decoded.get("result"), 0)
        self.assertEqual(decoded.get("ssr_draw_times"), 91)
        self.assertEqual(decoded.get("draw_record_list", []), [])

    def test_unknown_or_invalid_pool_returns_business_result_without_state_write(self):
        before_seed = deepcopy(self.plan._seed)
        before_index = self.connection._last_request_index
        with patch.object(self.plan, "_save_setting", wraps=self.plan._save_setting) as save_setting:
            for offset, pool_id in enumerate((99999999, 0), 1):
                frame = self._frame(16012, pool_id, index=before_index + offset)
                response, = draw_queries.handle_draw_query_rpc(self.connection, frame)
                self.assertEqual(self._decoded_response(response, 16012), {"result": 2})
            save_setting.assert_not_called()
        self.assertEqual(self.plan._seed, before_seed)
        self.assertEqual(self.connection._last_request_index, before_index + 2)

    def test_missing_draw_provider_returns_result_two(self):
        self._install_rig(0)
        frame = self._frame(16012, _DRAW_ROWS[0][0])
        response, = draw_queries.handle_draw_query_rpc(self.connection, frame)
        self.assertEqual(self._decoded_response(response, 16012), {"result": 2})
        self.assertEqual(self.plan._seed, self.seed_before)

    def test_conflicting_duplicate_pool_state_returns_result_two(self):
        providers = [record for record in self.plan._seed["records"]
                     if record["command"] == 16015]
        self.assertEqual(len(providers), _DUPLICATE_PROVIDER_COUNT)
        providers[-1]["values"]["draw_info_list"][0]["ssr_draw_times"] += 1
        before_seed = deepcopy(self.plan._seed)
        frame = self._frame(16012, _DRAW_ROWS[0][0])
        response, = draw_queries.handle_draw_query_rpc(self.connection, frame)
        self.assertEqual(self._decoded_response(response, 16012), {"result": 2})
        self.assertEqual(self.plan._seed, before_seed)

    def test_malformed_local_draw_provider_returns_result_two(self):
        provider = next(record for record in self.plan._seed["records"]
                        if record["command"] == 16015)
        provider["values"]["draw_info_list"][0]["ssr_draw_times"] = True
        before_seed = deepcopy(self.plan._seed)
        frame = self._frame(16012, _DRAW_ROWS[0][0])
        response, = draw_queries.handle_draw_query_rpc(self.connection, frame)
        self.assertEqual(self._decoded_response(response, 16012), {"result": 2})
        self.assertEqual(self.plan._seed, before_seed)

    def test_pool_details_returns_all_six_generated_local_responses_read_only(self):
        before_seed = deepcopy(self.plan._seed)
        before_content = deepcopy(self.plan._content)
        responses = []
        with (self._projected_values_with_up(_NATIVE_UPS),
              patch.object(self.plan, "_save_setting", wraps=self.plan._save_setting) as save_setting):
            for index, pool_id in enumerate(draw_details.POOL_IDS, 1):
                frame = self._frame(16018, pool_id, index=index)
                response, = draw_queries.handle_draw_query_rpc(self.connection, frame)
                decoded = self._decoded_response(response, 16018)
                self.assertEqual((response.command, response.index), (16019, index))
                self.assertEqual(decoded, draw_details.build_response_values(
                    pool_id, _NATIVE_UPS[pool_id], draw_queries._POOL_CANDIDATES[pool_id],
                ))
                self.assertEqual(decoded["result"], 0)
                if pool_id == 10002:
                    self.assertNotIn("s_up_item", decoded["pool_details"])
                else:
                    self.assertEqual(len(decoded["pool_details"]["s_up_item"]), 1)
                responses.append(decoded)
            save_setting.assert_not_called()

        self.assertEqual(len(responses), 6)
        self.assertEqual(self.plan._seed, before_seed)
        self.assertEqual(self.plan._content, before_content)
        self.assertIsNone(self.plan._settings_store)
        self.assertEqual(self.connection._last_request_index, 6)

    def test_pool_details_uses_current_projected_up_after_selection_changes(self):
        before_seed = deepcopy(self.plan._seed)
        before_content = deepcopy(self.plan._content)
        selected_pool = 5030601
        with self._projected_values_with_up({selected_pool: 1095}):
            response, = draw_queries.handle_draw_query_rpc(
                self.connection, self._frame(16018, selected_pool),
            )

        decoded = self._decoded_response(response, 16018)
        self.assertEqual(decoded["result"], 0)
        self.assertEqual(decoded["pool_details"]["s_up_item"], [2034])
        self.assertNotIn(2034, decoded["pool_details"]["s_other_item"])
        self.assertIn(2055, decoded["pool_details"]["s_other_item"])
        self.assertEqual(self.plan._seed, before_seed)
        self.assertEqual(self.plan._content, before_content)

    def test_pool_details_reads_real_16016_role_transaction_projection(self):
        selection_support.H08DrawSelectionTests.setUpClass()
        fixture = selection_support.H08DrawSelectionTests(methodName="runTest")
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        pool_id = 5030601
        selected_up = 1095
        original_provider = fixture._provider()
        self.assertEqual(next(row for row in original_provider["draw_info_list"]
                              if row["id"] == pool_id)["up"], 1053)
        fixture._send(16016, {"id": pool_id, "up": selected_up})
        projected_provider = fixture._provider()
        self.assertEqual(next(row for row in projected_provider["draw_info_list"]
                              if row["id"] == pool_id)["up"], selected_up)
        self.assertEqual(next(record["values"] for record in fixture.plan._seed["records"]
                              if record["command"] == 16015)["draw_info_list"][0]["up"], 1053)

        before_seed = deepcopy(fixture.plan._seed)
        before_content = deepcopy(fixture.plan._content)
        before_settings = fixture.plan._settings_store.snapshot()
        with patch.object(fixture.plan, "_save_setting", wraps=fixture.plan._save_setting) as save_setting:
            frame = fixture._frame(16018, {"id": pool_id})
            response, = draw_queries.handle_draw_query_rpc(fixture.connection, frame)
            save_setting.assert_not_called()

        decoded = fixture.codec.decode("p16_pb.sc_16019", response.body)
        self.assertEqual(decoded["result"], 0)
        self.assertEqual(decoded["pool_details"]["s_up_item"], [2034])
        self.assertEqual(fixture.plan._seed, before_seed)
        self.assertEqual(fixture.plan._content, before_content)
        self.assertEqual(fixture.plan._settings_store.snapshot(), before_settings)

    def test_zero_or_unknown_projected_up_returns_business_result_two(self):
        before_seed = deepcopy(self.plan._seed)
        unavailable = {5030601: 0, 5030301: 999999, 4080101: 0, 10002: 0}
        with self._projected_values_with_up(unavailable):
            for index, pool_id in enumerate(unavailable, 1):
                response, = draw_queries.handle_draw_query_rpc(
                    self.connection, self._frame(16018, pool_id, index=index),
                )
                self.assertEqual(self._decoded_response(response, 16018), {"result": 2})
        self.assertEqual(self.plan._seed, before_seed)

    def test_missing_projected_pool_returns_business_result_two(self):
        original_project = self.plan._provider_values
        target_pool_id = _DRAW_ROWS[0][0]

        def projected_values(now):
            values = [deepcopy(item) for item in original_project(now)]
            for provider in values:
                rows = provider.get("draw_info_list")
                if type(rows) is not list:
                    continue
                provider["draw_info_list"] = [
                    row for row in rows
                    if row["id"] != target_pool_id
                ]
            return tuple(values)

        with patch.object(self.plan, "_provider_values", side_effect=projected_values):
            response, = draw_queries.handle_draw_query_rpc(
                self.connection, self._frame(16018, target_pool_id),
            )
        self.assertEqual(self._decoded_response(response, 16018), {"result": 2})

    def test_unknown_or_invalid_pool_details_returns_business_result_two(self):
        before_seed = deepcopy(self.plan._seed)
        before_index = self.connection._last_request_index
        with patch.object(self.plan, "_save_setting", wraps=self.plan._save_setting) as save_setting:
            for offset, pool_id in enumerate((99999999, 0), 1):
                frame = self._frame(16018, pool_id, index=before_index + offset)
                response, = draw_queries.handle_draw_query_rpc(self.connection, frame)
                self.assertEqual(self._decoded_response(response, 16018), {"result": 2})
            save_setting.assert_not_called()
        self.assertEqual(self.plan._seed, before_seed)
        self.assertEqual(self.connection._last_request_index, before_index + 2)

    def test_missing_draw_provider_returns_result_two_for_pool_details(self):
        self._install_rig(0)
        frame = self._frame(16018, _DRAW_ROWS[0][0])
        response, = draw_queries.handle_draw_query_rpc(self.connection, frame)
        self.assertEqual(self._decoded_response(response, 16018), {"result": 2})
        self.assertEqual(self.plan._seed, self.seed_before)

    def test_conflicting_duplicate_provider_returns_result_two_for_pool_details(self):
        providers = [record for record in self.plan._seed["records"]
                     if record["command"] == 16015]
        self.assertEqual(len(providers), _DUPLICATE_PROVIDER_COUNT)
        providers[-1]["values"]["draw_info_list"][0]["up"] = 1095
        before_seed = deepcopy(self.plan._seed)
        frame = self._frame(16018, _DRAW_ROWS[0][0])
        response, = draw_queries.handle_draw_query_rpc(self.connection, frame)
        self.assertEqual(self._decoded_response(response, 16018), {"result": 2})
        self.assertEqual(self.plan._seed, before_seed)

    def test_well_formed_refusal_through_real_connection_keeps_heartbeat_sequence(self):
        original = OwnAccountConnection._handle_extension_rpc

        def route_draw_query(connection, frame):
            response = draw_queries.handle_draw_query_rpc(connection, frame)
            return original(connection, frame) if response is None else response

        frame = self._frame(16018, _DRAW_ROWS[0][0])
        with patch.object(OwnAccountConnection, "_handle_extension_rpc", route_draw_query):
            response, = self.connection.handle(frame)
            self.assertEqual((response.command, response.index), (16019, frame.index))
            self.assertEqual(self._decoded_response(response, 16018), {"result": 2})
            heartbeat, = self.connection.handle(ClientFrame(
                10050, 0, response.server_index,
                self.codec.encode("p10_pb.cs_10050", {"need_request": 1}), 8,
            ))

        self.assertEqual((heartbeat.command, heartbeat.index, heartbeat.server_index),
                         (10051, 0, response.server_index + 1))
        self.assertEqual(self.codec.decode("p10_pb.sc_10051", heartbeat.body)["state"], 0)
        self.assertEqual(self.connection.state, "initialized")
        self.assertEqual(self.plan._seed, self.seed_before)

    def test_malformed_request_remains_a_strict_protocol_error(self):
        previous_request_index = self.connection._last_request_index
        previous_server_index = self.connection._next_server_index
        frame = ClientFrame(16012, previous_request_index + 1,
                            self.connection._highest_server_index, b"\x80", 8)
        with self.assertRaises(InitializationError):
            draw_queries.handle_draw_query_rpc(self.connection, frame)
        self.assertEqual(self.connection._last_request_index, previous_request_index)
        self.assertEqual(self.connection._next_server_index, previous_server_index)

    def test_malformed_pool_details_request_remains_a_strict_protocol_error(self):
        previous_request_index = self.connection._last_request_index
        previous_server_index = self.connection._next_server_index
        frame = ClientFrame(16018, previous_request_index + 1,
                            self.connection._highest_server_index, b"\x80", 8)
        with self.assertRaises(InitializationError):
            draw_queries.handle_draw_query_rpc(self.connection, frame)
        self.assertEqual(self.connection._last_request_index, previous_request_index)
        self.assertEqual(self.connection._next_server_index, previous_server_index)

    def test_invalid_pool_details_header_and_request_index_remain_fatal(self):
        previous_request_index = self.connection._last_request_index
        previous_server_index = self.connection._next_server_index
        body = self.codec.encode("p16_pb.cs_16018", {"id": _DRAW_ROWS[0][0]})
        frames = (
            ClientFrame(16018, previous_request_index,
                        self.connection._highest_server_index, body, 8),
            ClientFrame(16018, previous_request_index + 1, 0xFFFF, body, 8),
        )
        for frame in frames:
            with self.assertRaises(InitializationError):
                draw_queries.handle_draw_query_rpc(self.connection, frame)
            self.assertEqual(self.connection._last_request_index, previous_request_index)
            self.assertEqual(self.connection._next_server_index, previous_server_index)

    def test_response_encoding_error_is_not_softened_or_saved(self):
        frame = self._frame(16012, _DRAW_ROWS[0][0])
        previous_request_index = self.connection._last_request_index
        previous_server_index = self.connection._next_server_index
        original_encode = self.codec.encode

        def fail_response(message, values):
            if message == "p16_pb.sc_16013":
                raise CodecError("synthetic response encoding failure")
            return original_encode(message, values)

        with patch.object(self.plan, "_save_setting", wraps=self.plan._save_setting) as save_setting:
            with patch.object(self.codec, "encode", side_effect=fail_response):
                with self.assertRaisesRegex(InitializationError, "owned-rpc-response-invalid"):
                    draw_queries.handle_draw_query_rpc(self.connection, frame)
            save_setting.assert_not_called()

        self.assertEqual(self.connection._last_request_index, previous_request_index)
        self.assertEqual(self.connection._next_server_index, previous_server_index)
        self.assertEqual(self.plan._seed, self.seed_before)


if __name__ == "__main__":
    unittest.main()
