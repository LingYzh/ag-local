from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = ROOT / "tests" / "network"
for _path in (ROOT, NETWORK_TESTS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from v5_server.business import h08_expired_materials as expired
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame


_SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
_UINT32_MAX = 0xFFFF_FFFF
_EXPECTED_EXPIRED_RULES = {
    20006: None,
    41721: None,
    20013: (2, 10_000), 20014: (2, 20_000), 20015: (2, 40_000),
    20016: (2, 10_000), 20017: (2, 20_000), 20018: (2, 40_000),
    20019: (2, 10_000), 20020: (2, 20_000), 20021: (2, 40_000),
    53012: (2, 100), 53013: (2, 100), 53016: (2, 100), 53017: (2, 100),
    53022: (2, 1_000), 53027: (2, 100), 53028: (2, 100), 53029: (2, 50),
    53032: (2, 100), 53033: (2, 100), 53078: (2, 1), 53079: (2, 100),
    53080: (2, 100), 53083: (2, 100), 53084: (2, 100), 53085: (2, 100),
    53086: (2, 100), 53087: (2, 4), 53092: (2, 100), 53098: (2, 100),
    53103: (2, 100), 53104: (2, 100), 53108: (2, 100), 53113: (2, 100),
    53117: (2, 100), 53119: (2, 100), 53125: (2, 100), 53128: (2, 100),
    53150: (2, 100), 53152: (2, 100), 53153: (2, 100), 53160: (2, 100),
    53161: (2, 100), 53163: (2, 100), 53184: (2, 100), 53186: (2, 100),
    53192: (2, 100), 53195: (2, 100), 53197: (2, 100), 53204: (2, 100),
    53213: (2, 100), 53214: (2, 100), 53221: (2, 100), 54006: (2, 100),
    54049: (2, 1), 54063: (2, 10), 54116: (2, 1),
}


def _values(rows=None) -> dict:
    return {
        15009: {"currency_list": [{"id": 2, "num": 1_000}]},
        17007: {
            "invalid_item_list": deepcopy(rows if rows is not None else [
                {"id": 53153, "num": 2, "time_valid": 0},
                {"id": 54116, "num": 3, "time_valid": 0},
                {"id": 20006, "num": 4, "time_valid": 0},
            ]),
            "provider_extension": {"preserve": [1, "opaque"]},
        },
        # This is an effective same-ID normal material row; 17018 must leave it intact.
        17009: {"material_list": [{"id": 53153, "num": 17, "time_valid": 0}]},
    }


def _inventory(values: dict) -> tuple[dict[int, int], dict[int, int]]:
    balances, sources = {}, {}
    for command, field in ((15009, "currency_list"), (17009, "material_list")):
        for row in values[command][field]:
            balances[row["id"]] = row["num"]
            sources[row["id"]] = command
    return balances, sources


def _transaction(request=None, timestamp: int = 1) -> dict:
    transaction = expired.make_transaction(
        17018, {} if request is None else request, timestamp,
    )
    if transaction is None:
        raise AssertionError("valid expired-material request was rejected")
    return transaction


class ExpiredMaterialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def test_pinned_itemcfg_rules_and_wire_contract(self):
        self.assertEqual(expired.PROVIDER_COMMAND, 17007)
        self.assertEqual(expired.TRANSACTION_KINDS, frozenset({"expired_material_claim"}))
        self.assertTrue(expired.RESULT_ONLY_RESPONSE)
        self.assertTrue(expired.NO_TASK_EFFECT)
        self.assertFalse(getattr(expired, "NOTIFY_PROVIDER", False))
        self.assertEqual(expired.SOURCE_ITEMCFG_SHA256,
                         "dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09")
        self.assertEqual(expired.EXPIRED_ITEM_EXCHANGE_RULES, _EXPECTED_EXPIRED_RULES)
        self.assertEqual(len(expired.EXPIRED_ITEM_EXCHANGE_RULES), 58)
        self.assertEqual(len(expired.RULES_SHA256), 64)
        self.assertEqual(expired.RPC_SPECS[17018], (
            "expired_material_claim", "p17_pb.cs_17018", "p17_pb.sc_17019",
            {"nothing"}, set(),
        ))

        self.assertEqual(expired._normalized_request(17018, {}), {})
        self.assertEqual(expired._normalized_request(17018, {"nothing": 0}), {})
        encoded = self.codec.encode("p17_pb.cs_17018", {"nothing": 0})
        self.assertEqual(self.codec.decode("p17_pb.cs_17018", encoded), {"nothing": 0})
        response = self.codec.decode(
            "p17_pb.sc_17019", self.codec.encode("p17_pb.sc_17019", {"result": 0}),
        )
        self.assertEqual(response, {"result": 0})
        self.assertEqual(expired.allowed_targets(_values()), {"expired_material_claim": {1}})
        self.assertEqual(expired.allowed_targets({}), {"expired_material_claim": set()})

        for request in ({"nothing": 1}, {"nothing": True}, {"extra": 0}, None):
            with self.subTest(request=request):
                self.assertIsNone(expired.make_transaction(17018, request, 1))
        self.assertIsNone(expired.make_transaction(17018, {}, 0))

    def test_all_pinned_exchange_items_are_claimable_with_exact_aggregate(self):
        rows = [
            {"id": item_id, "num": 1}
            for item_id in sorted(_EXPECTED_EXPIRED_RULES)
        ]
        values = _values(rows)
        original_materials = deepcopy(values[17009]["material_list"])
        balances, sources = _inventory(values)
        projector = expired.Projector(values)

        rewards = projector.apply(_transaction(), {}, values, balances, sources)

        self.assertEqual(rewards, [{"id": 2, "num": 215_067}])
        self.assertEqual(balances[2], 216_067)
        self.assertEqual(sources[2], 15009)
        self.assertEqual(projector.render_into({})[17007]["invalid_item_list"], [])
        self.assertEqual(values[17009]["material_list"], original_materials)

    def test_expired_thoth_discount_coupon_clears_without_refund(self):
        time_valid = 1_796_500_000
        values = _values([{"id": 41721, "num": 2, "time_valid": time_valid}])
        original_values = deepcopy(values)
        balances, sources = _inventory(values)
        projector = expired.Projector(values)

        rewards = projector.apply(_transaction(), {}, values, balances, sources)

        self.assertEqual(rewards, [])
        self.assertEqual(balances, {2: 1_000, 53153: 17})
        self.assertEqual(sources, {2: 15009, 53153: 17009})
        self.assertEqual(projector.render_into({})[17007]["invalid_item_list"], [])
        self.assertEqual(values[17009], original_values[17009])

    def test_preview_aggregates_only_pinned_conversions_and_apply_clears_authoritative_queue(self):
        values = _values()
        original_values = deepcopy(values)
        balances, sources = _inventory(values)
        own = {"keep": [3]}
        transaction = _transaction({"nothing": 0})

        projector = expired.Projector(values)
        trial, own_candidate, costs, refunds = projector.preview(
            transaction, own, values,
        )
        self.assertEqual(costs, {})
        self.assertEqual(refunds, {2: 203})
        self.assertEqual(own_candidate, own)
        self.assertIsNot(own_candidate, own)
        self.assertEqual(trial.render_into({})[17007]["invalid_item_list"], [])
        self.assertEqual(projector.render_into({})[17007]["invalid_item_list"],
                         original_values[17007]["invalid_item_list"])

        rewards = projector.apply(transaction, own, values, balances, sources)
        self.assertEqual(rewards, [{"id": 2, "num": 203}])
        self.assertEqual(balances[2], 1_203)
        self.assertEqual(sources[2], 15009)
        rendered = projector.render_into({})
        self.assertEqual(rendered[17007]["invalid_item_list"], [])
        self.assertEqual(rendered[17007]["provider_extension"], {"preserve": [1, "opaque"]})
        self.assertEqual(values, original_values)
        self.assertEqual(balances[53153], 17)
        self.assertEqual(sources[53153], 17009)

        # Replay from the same initial snapshot derives the same absolute wallet result.
        replay_balances, replay_sources = _inventory(original_values)
        replay = expired.Projector(original_values)
        self.assertEqual(replay.apply(transaction, own, original_values,
                                      replay_balances, replay_sources), rewards)
        self.assertEqual(replay_balances, balances)
        self.assertEqual(replay_sources, sources)
        self.assertEqual(replay.render_into({}), rendered)

    def test_no_conversion_and_empty_claims_are_idempotent(self):
        values = _values([{"id": 20006, "num": 3}])
        balances, sources = _inventory(values)
        projector = expired.Projector(values)
        before = deepcopy((values, balances, sources))

        trial, _own, costs, refunds = projector.preview(_transaction(), {}, values)
        self.assertEqual((costs, refunds), ({}, {}))
        self.assertEqual(trial.render_into({})[17007]["invalid_item_list"], [])
        self.assertEqual(projector.apply(_transaction(), {}, values, balances, sources), [])
        self.assertEqual(projector.render_into({})[17007]["invalid_item_list"], [])
        self.assertEqual((values, balances, sources), before)

        empty_values = _values([])
        empty_balances, empty_sources = _inventory(empty_values)
        empty_projector = expired.Projector(empty_values)
        empty_before = deepcopy((empty_projector.render_into({}), empty_balances, empty_sources))
        for _ in range(2):
            self.assertEqual(empty_projector.apply(
                _transaction(), {}, empty_values, empty_balances, empty_sources,
            ), [])
        self.assertEqual((empty_projector.render_into({}), empty_balances, empty_sources),
                         empty_before)

    def test_unknown_or_malformed_rows_fail_closed_without_mutation(self):
        bad_rows = (
            [{"id": 99999, "num": 1}],
            [{"id": 53153, "num": 0}],
            [{"id": 53153, "num": True}],
            [{"id": 53153, "num": 1, "extra": 1}],
            [{"id": 53153}],
        )
        for rows in bad_rows:
            with self.subTest(rows=rows):
                values = _values(rows)
                balances, sources = _inventory(values)
                projector = expired.Projector(values)
                before = deepcopy((values, balances, sources, projector.render_into({})))
                with self.assertRaises(ValueError):
                    projector.apply(_transaction(), {}, values, balances, sources)
                self.assertEqual((values, balances, sources, projector.render_into({})), before)

    def test_refund_and_balance_overflow_are_atomic(self):
        values = _values([{"id": 53153, "num": 2}])
        balances, sources = _inventory(values)
        balances[2] = _UINT32_MAX - 199
        projector = expired.Projector(values)
        before = deepcopy((values, balances, sources, projector.render_into({})))
        with self.assertRaisesRegex(ValueError, "inventory-overflow"):
            projector.apply(_transaction(), {}, values, balances, sources)
        self.assertEqual((values, balances, sources, projector.render_into({})), before)

        balances[2] = 1_000
        sources[2] = 17009
        before = deepcopy((values, balances, sources, projector.render_into({})))
        with self.assertRaisesRegex(ValueError, "inventory-source-conflict"):
            projector.apply(_transaction(), {}, values, balances, sources)
        self.assertEqual((values, balances, sources, projector.render_into({})), before)

    def test_duplicate_quantities_and_aggregate_overflow_are_checked(self):
        values = _values([
            {"id": 53153, "num": 1}, {"id": 53153, "num": 2},
        ])
        projector = expired.Projector(values)
        _trial, _own, costs, refunds = projector.preview(_transaction(), {}, values)
        self.assertEqual(costs, {})
        self.assertEqual(refunds, {2: 300})

        overflow_values = _values([
            {"id": 53153, "num": _UINT32_MAX}, {"id": 53153, "num": 1},
        ])
        with self.assertRaisesRegex(ValueError, "item-quantity-overflow"):
            expired.Projector(overflow_values).preview(_transaction(), {}, overflow_values)

        reward_overflow_values = _values([{"id": 53153, "num": _UINT32_MAX}])
        with self.assertRaisesRegex(ValueError, "refund-overflow"):
            expired.Projector(reward_overflow_values).preview(
                _transaction(), {}, reward_overflow_values,
            )


class ExpiredMaterialRpcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _harness(self, path: Path, rows=None):
        from test_h07_role_collection_rpc import _FakeBaseConnection
        from test_h07_task_reward_rpc import _TaskRewardPlan, _values as task_values
        from v5_server.business.h07_account_snapshot import OwnAccountConnection, OwnAccountPlan
        from v5_server.business.h07_gear_rpc import allowed_targets
        from v5_server.business.h07_settings_store import SettingsStore

        values = task_values()
        values[15009] = {"currency_list": [{"id": 2, "num": 1_000}]}
        values[17007] = {"invalid_item_list": deepcopy([] if rows is None else rows)}
        values[17009] = {"material_list": [{"id": 53153, "num": 17, "time_valid": 0}]}
        plan = _TaskRewardPlan(path.with_name(path.stem + "-fixture-only.json"), self.codec, values)
        plan._settings_store.close()
        allowed = deepcopy(plan._settings_store._allowed_role_targets)
        allowed.update(allowed_targets(values))
        plan._settings_store = SettingsStore(
            path,
            binding=plan._settings_binding,
            allowed_skins={},
            allowed_scenes=set(),
            allowed_bgm=set(),
            allowed_role_targets=allowed,
            allowed_role_item_ids={1, 53153},
            enable_daily_sign=True,
            allowed_daily_sign_reward_ids=set(),
            enable_continuous_rewards=True,
            allowed_seven_day_reward_ids=set(),
            allowed_month_card_reward_ids=set(),
            enable_role_transactions=True,
        )
        plan._base_balances = {
            row["id"]: row["num"]
            for command, field in ((15009, "currency_list"), (17009, "material_list"))
            for row in values[command][field]
        }
        plan._base_sources = {
            row["id"]: command
            for command, field in ((15009, "currency_list"), (17009, "material_list"))
            for row in values[command][field]
        }
        plan._role_projection = OwnAccountPlan._role_projection.__get__(plan)
        self.addCleanup(plan._settings_store.close)
        connection = OwnAccountConnection(plan, _FakeBaseConnection(), "game")
        connection._state = "initialized"
        return plan, connection

    def _request(self, connection, request=None):
        request = {"nothing": 0} if request is None else request
        body = self.codec.encode("p17_pb.cs_17018", request)
        frame = ClientFrame(
            17018,
            connection._last_request_index + 1,
            connection._highest_server_index,
            body,
            8,
        )
        return frame, connection._handle_extension_rpc(frame)

    def test_claim_pushes_only_inventory_before_result_then_repeats_without_write(self):
        from test_h07_role_collection_rpc import _NOW

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        rows = [
            {"id": 53153, "num": 2, "time_valid": 0},
            {"id": 54116, "num": 3, "time_valid": 0},
            {"id": 20006, "num": 4, "time_valid": 0},
        ]
        path = Path(temporary.name) / "settings.json"
        plan, connection = self._harness(path, rows)
        from test_h07_role_collection_rpc import _NOW

        before_values = {
            row["command"]: deepcopy(row["values"])
            for row in plan._seed["records"]
        }
        body = self.codec.encode("p17_pb.cs_17018", {"nothing": 0})
        self.assertEqual(body, b"\x08\x00")
        frame = ClientFrame(17018, 1, 0, body, 8)
        replies = connection._handle_extension_rpc(frame)
        self.assertEqual([reply.command for reply in replies], [17023, 17019])
        self.assertLess(replies[0].server_index, replies[1].server_index)
        inventory = self.codec.decode("p17_pb.sc_17023", replies[0].body)
        self.assertEqual(inventory, {"normal_items": [{"id": 2, "num": 1_203}]})
        self.assertEqual(self.codec.decode("p17_pb.sc_17019", replies[1].body), {"result": 0})
        self.assertEqual(connection._state, "initialized")

        committed = plan._settings_store._path.read_bytes()
        first = plan._settings_store.snapshot()
        self.assertEqual(first["revision"], 1)
        self.assertEqual(len(first["role_transactions"]), 1)
        self.assertEqual(first["role_transactions"][0]["kind"], "expired_material_claim")
        self.assertEqual(first["role_transactions"][0]["request"], {})

        overlays = {}
        _own, balances, sources, _rewards = plan._role_projection(
            _NOW, first, plan._base_balances, plan._base_sources,
            provider_overlays=overlays,
        )
        self.assertEqual(overlays[17007]["invalid_item_list"], [])
        self.assertNotIn(17009, overlays)
        self.assertEqual((balances[53153], sources[53153]), (17, 17009))
        self.assertEqual(balances[2], 1_203)
        self.assertEqual(before_values[17009]["material_list"], [
            {"id": 53153, "num": 17, "time_valid": 0},
        ])
        self.assertEqual({
            row["command"]: row["values"] for row in plan._seed["records"]
        }[17009], before_values[17009])

        _retry, repeated = self._request(connection)
        self.assertEqual([reply.command for reply in repeated], [17019])
        self.assertEqual(self.codec.decode("p17_pb.sc_17019", repeated[0].body), {"result": 0})
        self.assertEqual(plan._settings_store.snapshot(), first)
        self.assertEqual(plan._settings_store._path.read_bytes(), committed)

    def test_cold_empty_provider_and_invalid_request_do_not_write(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "empty.json"
        plan, connection = self._harness(path, [])
        original_settings = plan._settings_store.snapshot()
        original_file = plan._settings_store._path.read_bytes()
        frame, replies = self._request(connection)
        self.assertEqual(frame.body, b"\x08\x00")
        self.assertEqual([reply.command for reply in replies], [17019])
        self.assertEqual(self.codec.decode("p17_pb.sc_17019", replies[0].body), {"result": 0})
        self.assertEqual(plan._settings_store.snapshot(), original_settings)
        self.assertEqual(plan._settings_store._path.read_bytes(), original_file)
        self.assertEqual(connection._state, "initialized")

        invalid = self.codec.encode("p17_pb.cs_17018", {"nothing": 1})
        bad_frame = ClientFrame(17018, 2, connection._highest_server_index, invalid, 8)
        bad_replies = connection._handle_extension_rpc(bad_frame)
        self.assertEqual([reply.command for reply in bad_replies], [17019])
        self.assertEqual(self.codec.decode("p17_pb.sc_17019", bad_replies[0].body), {"result": 2})
        self.assertEqual(plan._settings_store.snapshot(), original_settings)
        self.assertEqual(plan._settings_store._path.read_bytes(), original_file)
        self.assertEqual(connection._state, "initialized")

    def test_response_encoding_and_settings_cas_failures_leave_store_unwritten(self):
        from v5_server.business.h07_account_snapshot import InitializationError
        from v5_server.business.h07_settings_store import SettingsStoreError
        from v5_server.network.codec import CodecError

        for failure in ("codec", "cas"):
            with self.subTest(failure=failure):
                temporary = tempfile.TemporaryDirectory()
                self.addCleanup(temporary.cleanup)
                path = Path(temporary.name) / "settings.json"
                rows = [{"id": 53153, "num": 2, "time_valid": 0}]
                plan, connection = self._harness(path, rows)
                original_settings = plan._settings_store.snapshot()
                original_file = plan._settings_store._path.read_bytes()
                if failure == "codec":
                    encode = self.codec.encode

                    def fail_ack(message, values):
                        if message == "p17_pb.sc_17019":
                            raise CodecError("synthetic response failure")
                        return encode(message, values)

                    with patch.object(self.codec, "encode", side_effect=fail_ack):
                        with self.assertRaises(InitializationError):
                            self._request(connection)
                else:
                    with patch.object(
                        plan._settings_store,
                        "commit_role_transaction",
                        side_effect=SettingsStoreError("settings-store-role-revision-conflict"),
                    ):
                        _frame, replies = self._request(connection)
                    self.assertEqual([reply.command for reply in replies], [17019])
                    self.assertEqual(self.codec.decode("p17_pb.sc_17019", replies[0].body), {"result": 2})
                    self.assertEqual(connection._state, "initialized")
                self.assertEqual(plan._settings_store.snapshot(), original_settings)
                self.assertEqual(plan._settings_store._path.read_bytes(), original_file)


if __name__ == "__main__":
    unittest.main()
