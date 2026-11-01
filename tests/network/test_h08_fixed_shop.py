from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
TESTS = ROOT / "tests" / "network"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

from test_h07_general_shop import _general_values
from test_h08_daily_shop import _NOW as _DAILY_NOW, _buy_tx as _daily_buy_tx, _values as _daily_values
from test_h07_station_shop import (
    _CountingCodec, _MemorySettingsStore, _ShopConnection, _ShopPlan, _balances, _epoch,
    _SCHEMA_PATH,
)
from v5_server.business import h07_station_shop as shop
from v5_server.business import h07_task_rewards as tasks
from v5_server.business.h06_session import SCHEMA_SHA256, SessionError
from v5_server.network.codec import CodecError
from v5_server.network.framing import ClientFrame


class H08FixedShopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = _CountingCodec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _values(self, *, currencies=None, materials=None):
        values = _general_values(currencies=currencies, materials=materials)
        fixed_rows = [
            {"goods_id": goods_id, "buy_times": 0, "next_refresh_timestamp": 0}
            for goods_id in shop.FIXED_SHOP_RULES
        ]
        other_ids = [*range(11000005, 11000038), *range(11000039, 11000095)]
        self.assertEqual(len(other_ids), 89)
        fixed_rows.extend(
            {"goods_id": goods_id, "buy_times": 0, "next_refresh_timestamp": 0}
            for goods_id in other_ids
        )
        values[20009]["shop_item_list"].append({
            "shop_id": 11, "refresh_times": 7,
            "goods_list": fixed_rows, "is_need_tag": True,
        })
        return values

    def _transaction(self, rows, timestamp=None):
        return {
            "kind": "fixed_shop_purchase", "target_id": 11,
            "items": sorted(
                ({"id": goods_id, "num": quantity} for goods_id, quantity in rows),
                key=lambda item: item["id"],
            ),
            "timestamp": _epoch() if timestamp is None else timestamp,
        }

    def _record(self, goods_id, quantity=1, *, cost=None, buy_type=0):
        rule = shop.FIXED_SHOP_RULES.get(goods_id)
        cost_id = 53014 if rule is None else rule["cost_id"]
        cost_num = 16 if rule is None else rule["cost_num"]
        return {
            "buy_id": goods_id,
            "buy_num": quantity,
            "cost_items": [cost or {"id": cost_id, "num": cost_num * quantity}],
            "buy_type": buy_type,
        }

    def _rpc(self, plan, rows, *, shop_id=11, buy_source=0):
        body = self.codec.encode("p20_pb.cs_20012", {
            "shop_id": shop_id, "buy_source": buy_source, "buy_goods_list": rows,
        })
        frame = ClientFrame(20012, 1, 0, body, 8)
        connection = _ShopConnection(plan, self.codec)
        return connection, shop.handle_shop_rpc(connection, frame)

    def _decode(self, frame):
        message = {
            17023: "p17_pb.sc_17023",
            28007: "p28_pb.sc_28007",
            20013: "p20_pb.sc_20013",
        }[frame.command]
        return self.codec.decode(message, frame.body)

    def _shop11(self, values):
        return next(row for row in values[20009]["shop_item_list"] if row["shop_id"] == 11)

    def test_five_fixed_skus_match_pinned_static_rows_and_sources(self):
        expected = {
            11000001: (40301, 10, 53014, 16),
            11000002: (40803, 1, 53014, 60),
            11000003: (40203, 1, 53014, 80),
            11000004: (40103, 1, 53014, 80),
            11000038: (40603, 1, 53014, 120),
        }
        self.assertEqual(set(shop.FIXED_SHOP_RULES), set(expected))
        self.assertEqual(shop.FIXED_SHOP_SOURCE_SHA256, {
            "ShopCfg2.lua": "7db074971db4146e5450312c14f89f9d6958f532ac3c0d11b9b17d8b1e5f00ba",
            "ShopListCfg.lua": "de5391dd407548c6bb462475a7aa0bf9bea7a296b7841ee98e318cbf2445b0e0",
        })
        self.assertEqual(shop._PROVIDER_BY_ITEM[53014], 17009)
        self.assertEqual(shop.SOURCE_SHA256["ItemCfg.lua"],
                         "dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09")
        self.assertEqual(set(shop.allowed_shop_targets()["fixed_shop_purchase"]), {11})
        for goods_id, (reward_id, reward_num, cost_id, cost_num) in expected.items():
            self.assertEqual(shop.FIXED_SHOP_RULES[goods_id], {
                "shop_id": 11, "reward_id": reward_id, "reward_num": reward_num,
                "cost_id": cost_id, "cost_num": cost_num, "limit_num": -1,
                "refresh_cycle": 1, "shop_refresh": 1, "activity_id": 0,
                "cost_type": 0, "cost_item_type": 6, "reward_item_type": 6,
            })
        metadata = shop._rules_document()["fixed_shop"]
        self.assertFalse(metadata["monthly_rollover"])
        self.assertEqual(len(shop.RULES_SHA256), 64)

    def test_single_and_multi_sku_batches_project_exact_costs_rewards_and_counters(self):
        values = self._values()
        balances, sources = _balances(values)
        projector = shop.ShopProjector(values)
        one = self._transaction([(11000001, 2)])
        self.assertEqual(projector.apply(one, balances, sources), [{"id": 40301, "num": 20}])
        self.assertEqual((balances[53014], balances[40301]), (9968, 10020))
        multi = self._transaction([(11000002, 3), (11000003, 4), (11000038, 2)], _epoch() + 1)
        self.assertEqual(projector.apply(multi, balances, sources), [
            {"id": 40803, "num": 3}, {"id": 40203, "num": 4},
            {"id": 40603, "num": 2},
        ])
        self.assertEqual(balances[53014], 9968 - 180 - 320 - 240)
        self.assertEqual((balances[40803], balances[40203], balances[40603]),
                         (10003, 10004, 10002))
        state = self._shop11(projector.values())
        self.assertEqual({row["goods_id"]: row["buy_times"] for row in state["goods_list"]
                          if row["goods_id"] in shop.FIXED_SHOP_RULES}, {
            11000001: 2, 11000002: 3, 11000003: 4, 11000004: 0, 11000038: 2,
        })
        self.assertEqual((state["refresh_times"], state["is_need_tag"]), (7, True))
        self.assertTrue(all(row["next_refresh_timestamp"] == 0
                            for row in state["goods_list"]
                            if row["goods_id"] in shop.FIXED_SHOP_RULES))
        projector.advance(_epoch(2026, 11, 1, 5, 0))
        after_cycle = self._shop11(projector.values())
        self.assertEqual({row["goods_id"]: row["buy_times"] for row in after_cycle["goods_list"]
                          if row["goods_id"] in shop.FIXED_SHOP_RULES}, {
            11000001: 2, 11000002: 3, 11000003: 4, 11000004: 0, 11000038: 2,
        })
        self.assertTrue(all(row["next_refresh_timestamp"] == 0
                            for row in after_cycle["goods_list"]
                            if row["goods_id"] in shop.FIXED_SHOP_RULES))

    def test_partial_shop11_update_keeps_other_rows_shops_and_provider_values(self):
        values = self._values()
        before_other_shops = deepcopy([
            row for row in values[20009]["shop_item_list"] if row["shop_id"] != 11
        ])
        before_other_goods = deepcopy([
            row for row in self._shop11(values)["goods_list"]
            if row["goods_id"] not in shop.FIXED_SHOP_RULES
        ])
        before_values = deepcopy({key: value for key, value in values.items() if key != 20009})
        shop.render_shop_overlay(values, {
            "role_transactions": [
                {"kind": "station_shop_purchase", "target_id": 99000001,
                 "items": [{"id": 40802, "num": 1}], "timestamp": _epoch()},
                {"kind": "general_shop_purchase", "target_id": 10000006,
                 "items": [{"id": 40411, "num": 2}], "timestamp": _epoch() + 1},
                self._transaction([(11000001, 3), (11000038, 1)], _epoch() + 2),
                {"kind": "daily_shop_purchase", "target_id": 2,
                 "items": [{"id": 25001, "num": 4}], "timestamp": _epoch() + 3},
            ]
        }, _epoch() + 4)
        after_other_shops = [
            row for row in values[20009]["shop_item_list"] if row["shop_id"] != 11
        ]
        before_by_id = {row["shop_id"]: row for row in before_other_shops}
        after_by_id = {row["shop_id"]: row for row in after_other_shops}
        self.assertEqual(after_by_id[7], before_by_id[7])
        self.assertEqual(
            next(row for row in after_by_id[99]["goods_list"] if row["goods_id"] == 99000001)["buy_times"],
            1,
        )
        self.assertEqual(
            next(row for row in after_by_id[10]["goods_list"] if row["goods_id"] == 10000006)["buy_times"],
            2,
        )
        self.assertEqual([
            row for row in self._shop11(values)["goods_list"]
            if row["goods_id"] not in shop.FIXED_SHOP_RULES
        ], before_other_goods)
        self.assertEqual({row["goods_id"]: row["buy_times"] for row in self._shop11(values)["goods_list"]
                          if row["goods_id"] in shop.FIXED_SHOP_RULES}, {
            11000001: 3, 11000002: 0, 11000003: 0, 11000004: 0, 11000038: 1,
        })
        self.assertEqual({key: value for key, value in values.items() if key != 20009}, before_values)

    def test_malformed_batch_missing_sku_source_conflict_insufficient_and_overflow_are_atomic(self):
        valid = self._transaction([(11000001, 1), (11000002, 2)])
        malformed = (
            {**valid, "items": [{"id": 11000002, "num": 1}, {"id": 11000001, "num": 1}]},
            {**valid, "items": [{"id": 11000001, "num": 1}, {"id": 11000001, "num": 1}]},
            {**valid, "items": [{"id": 11000050, "num": 1}]},
            {**valid, "items": [{"id": 11000001, "num": 0}]},
            {**valid, "items": [{"id": 11000001, "num": 1000}]},
            {**valid, "items": [{"id": 11000001, "num": True}]},
            {**valid, "target_id": 10},
        )
        for transaction in malformed:
            with self.subTest(transaction=transaction):
                projector = shop.ShopProjector(self._values())
                balances, sources = _balances(self._values())
                before = (projector.values(), deepcopy(balances), deepcopy(sources))
                with self.assertRaises(ValueError):
                    projector.apply(transaction, balances, sources)
                self.assertEqual((projector.values(), balances, sources), before)

        for failure in ("missing", "source", "insufficient", "buy-overflow", "reward-overflow"):
            values = self._values()
            balances, sources = _balances(values)
            transaction = self._transaction([(11000001, 1)])
            if failure == "missing":
                self._shop11(values)["goods_list"] = [
                    row for row in self._shop11(values)["goods_list"]
                    if row["goods_id"] != 11000001
                ]
            elif failure == "source":
                sources[53014] = 15009
            elif failure == "insufficient":
                balances[53014] = 0
            elif failure == "buy-overflow":
                next(row for row in self._shop11(values)["goods_list"]
                     if row["goods_id"] == 11000001)["buy_times"] = 0xFFFFFFFF
            elif failure == "reward-overflow":
                balances[40301] = 0xFFFFFFFF
            projector = shop.ShopProjector(values)
            before = (projector.values(), deepcopy(balances), deepcopy(sources))
            with self.subTest(failure=failure), self.assertRaises(ValueError):
                projector.apply(transaction, balances, sources)
            self.assertEqual((projector.values(), balances, sources), before)

    def test_fixed_rpc_batches_once_updates_absolute_inventory_and_task_once(self):
        values = self._values(currencies={2: 10000, 36: 500})
        plan = _ShopPlan(self.codec, values)
        connection, frames = self._rpc(plan, [
            self._record(11000001, 2), self._record(11000002, 3),
        ])
        self.assertEqual([frame.command for frame in frames], [17023, 17023, 17023, 28007, 20013])
        by_item = {self._decode(frame)["normal_items"][0]["id"]: self._decode(frame)["normal_items"][0]["num"]
                   for frame in frames[:3]}
        self.assertEqual(by_item, {53014: 9788, 40301: 10020, 40803: 10003})
        self.assertEqual(self._decode(frames[3]), {"progress_list": [{
            "id": 6005, "progress": 1, "complete_flag": 0, "expired_timestamp": 0,
        }]})
        self.assertEqual(self._decode(frames[4]), {
            "result": 0,
            "give_items": [{"id": 40301, "num": 20}, {"id": 40803, "num": 3}],
            "cost_items": [{"id": 53014, "num": 212}],
        })
        saved = plan._settings_store.snapshot()["role_transactions"]
        self.assertEqual(saved, [self._transaction([(11000001, 2), (11000002, 3)], plan._now())])
        seed = {row["command"]: deepcopy(row["values"]) for row in plan._seed["records"]}
        projected = tasks.project_task_state(seed, plan._settings_store.snapshot(), plan._now())
        self.assertEqual(projected.tasks[6005]["progress"], 1)
        self.assertEqual(connection._events[-1].reason, "updated")

    def test_task_projector_counts_fixed_batch_once_and_rejects_bad_batch_shape(self):
        values = self._values()
        projector = tasks.TaskProjector(values)
        transaction = self._transaction([(11000001, 999), (11000038, 999)])
        changed = projector.observe_transaction(transaction)
        self.assertEqual(changed[0]["progress"], 1)
        before = deepcopy(projector.tasks)
        with self.assertRaisesRegex(ValueError, "progress-event-unsupported"):
            projector.observe_transaction({
                **transaction,
                "items": [{"id": 11000038, "num": 1}, {"id": 11000001, "num": 1}],
                "timestamp": transaction["timestamp"] + 1,
            })
        self.assertEqual(projector.tasks, before)

    def test_fixed_rpc_rejects_unknown_mixed_duplicate_bad_price_and_missing_rows(self):
        invalid_cases = (
            ([self._record(11000005)], "unknown"),
            ([self._record(11000001), self._record(11000039)], "mixed-asset"),
            ([self._record(11000001, cost={"id": 53014, "num": 15})], "price"),
            ([self._record(11000001), self._record(11000001)], "duplicate"),
            ([self._record(11000001, quantity=0)], "zero"),
            ([self._record(11000001, quantity=1000)], "large"),
        )
        for rows, label in invalid_cases:
            plan = _ShopPlan(self.codec, self._values())
            before = plan._settings_store.snapshot()
            _connection, frames = self._rpc(plan, rows)
            with self.subTest(label=label):
                self.assertEqual(self._decode(frames[-1]), {"result": 2})
                self.assertEqual(plan._settings_store.snapshot(), before)

        values = self._values()
        self._shop11(values)["goods_list"] = [
            row for row in self._shop11(values)["goods_list"]
            if row["goods_id"] != 11000001
        ]
        plan = _ShopPlan(self.codec, values)
        before = plan._settings_store.snapshot()
        _connection, frames = self._rpc(plan, [self._record(11000001)])
        self.assertEqual(self._decode(frames[-1]), {"result": 2})
        self.assertEqual(plan._settings_store.snapshot(), before)

    def test_fixed_rpc_cas_and_response_encode_failures_do_not_commit(self):
        from v5_server.business.h07_settings_store import SettingsStoreError

        class CasFailStore(_MemorySettingsStore):
            def _commit(self, transactions, expected_revision):
                raise SettingsStoreError("revision-conflict")

        plan = _ShopPlan(self.codec, self._values())
        cas_store = CasFailStore()
        cas_store.codec = self.codec
        plan._settings_store = cas_store
        before = cas_store.snapshot()
        _connection, frames = self._rpc(plan, [self._record(11000001)])
        self.assertEqual(self._decode(frames[-1]), {"result": 2})
        self.assertEqual(cas_store.snapshot(), before)

        plan = _ShopPlan(self.codec, self._values())
        encode_store = _MemorySettingsStore()
        encode_store.codec = self.codec
        plan._settings_store = encode_store
        before = encode_store.snapshot()
        body = self.codec.encode("p20_pb.cs_20012", {
            "shop_id": 11, "buy_source": 0,
            "buy_goods_list": [self._record(11000001)],
        })
        frame = ClientFrame(20012, 1, 0, body, 8)
        connection = _ShopConnection(plan, self.codec)
        encode = self.codec.encode

        def fail_reply(message, values):
            if message == "p20_pb.sc_20013":
                raise CodecError("test-codec-failure")
            return encode(message, values)

        with patch.object(self.codec, "encode", side_effect=fail_reply):
            with self.assertRaisesRegex(SessionError, "station-shop-response-invalid"):
                shop.handle_shop_rpc(connection, frame)
        self.assertEqual(encode_store.snapshot(), before)

    def test_settings_shape_is_one_sorted_batch_and_replay_is_cold_stable(self):
        transaction = self._transaction([(11000001, 2), (11000038, 1)])
        self.assertEqual(shop._validate_transaction(transaction), transaction)
        from v5_server.business.h07_role_transactions import project_role_transactions
        values = self._values()
        values[14009] = {"hero_info_list": [], "archives": []}
        settings = {"revision": 1, "role_transactions": [transaction]}
        balances, sources = _balances(values)
        first = project_role_transactions(values, settings, _epoch() + 10, balances, sources)
        second = project_role_transactions(values, settings, _epoch() + 10, balances, sources)
        self.assertEqual(first, second)
        self.assertEqual(first[3], [[{"id": 40301, "num": 20}, {"id": 40603, "num": 1}]])
        for invalid in (
            {**transaction, "items": [{"id": 11000001, "num": 1}, {"id": 11000038, "num": 1, "x": 1}]},
            {**transaction, "items": [{"id": 11000001, "num": 1}] * 2},
        ):
            with self.assertRaises(ValueError):
                shop._validate_transaction(invalid)

    def test_mixed_legacy_and_daily_shop_ledger_keeps_shop2_and_old_targets(self):
        from v5_server.business.h07_role_transactions import project_role_transactions

        values = self._values()
        values[10503]["timestamp"] = _DAILY_NOW
        values[14009] = {"hero_info_list": [], "archives": []}
        daily_seed = _daily_values(_DAILY_NOW)
        values[20009]["shop_item_list"].append(deepcopy(next(
            row for row in daily_seed[20009]["shop_item_list"] if row["shop_id"] == 2
        )))
        values[15009]["currency_list"].append({
            "id": 1, "num": 1000, "time_valid": 0,
        })
        values[15009]["currency_list"].sort(key=lambda row: row["id"])
        transactions = [
            {"kind": "station_shop_purchase", "target_id": 99000001,
             "items": [{"id": 40802, "num": 1}], "timestamp": _DAILY_NOW},
            _daily_buy_tx(2002002, now=_DAILY_NOW + 1),
            {"kind": "general_shop_purchase", "target_id": 10000006,
             "items": [{"id": 40411, "num": 1}], "timestamp": _DAILY_NOW + 2},
            self._transaction([(11000001, 1)], _DAILY_NOW + 3),
        ]
        settings = {"revision": 4, "role_transactions": transactions}
        balances, sources = _balances(values)
        _own, projected, _projected_sources, rewards = project_role_transactions(
            values, settings, _DAILY_NOW + 10, balances, sources,
        )
        self.assertEqual(rewards, [
            [{"id": 40802, "num": 1}], [{"id": 40202, "num": 1}],
            [{"id": 40411, "num": 2}], [{"id": 40301, "num": 10}],
        ])
        self.assertEqual((projected[54], projected[2], projected[36],
                          projected[53014], projected[40301]),
                         (9700, 9200, 9995, 9984, 10010))
        replayed = project_role_transactions(
            values, settings, _DAILY_NOW + 10, balances, sources,
        )
        self.assertEqual(replayed[1], projected)
        self.assertEqual(replayed[3], rewards)


if __name__ == "__main__":
    unittest.main()
