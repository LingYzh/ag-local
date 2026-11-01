from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
TEST_DIR = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(TEST_DIR) not in sys.path:
    sys.path.insert(0, str(TEST_DIR))

from test_h07_station_shop import (
    _CountingCodec, _MemorySettingsStore, _ShopConnection, _ShopPlan,
    _balances, _epoch, _shop_values, _NEXT_MONTH, _SCHEMA_PATH,
)
from v5_server.business import h07_station_shop as shop
from v5_server.business.h06_session import SCHEMA_SHA256, SessionError
from v5_server.network.framing import ClientFrame


def _general_values(*, currencies=None, materials=None, include_shop_99=True):
    values = _shop_values(currencies=currencies, materials=materials)
    currency_rows = {row["id"]: row for row in values[15009]["currency_list"]}
    for item_id in (5, 36, 38):
        currency_rows.setdefault(item_id, {"id": item_id, "num": 10000, "time_valid": 0})
    values[15009]["currency_list"] = [
        currency_rows[item_id] for item_id in sorted(currency_rows)
    ]
    if not include_shop_99:
        values[20009]["shop_item_list"] = [
            row for row in values[20009]["shop_item_list"] if row["shop_id"] != 99
        ]
    values[20009]["shop_item_list"].append({
        "shop_id": 10,
        "refresh_times": 0,
        "goods_list": [
            {"goods_id": goods_id, "buy_times": 0,
             "next_refresh_timestamp": _NEXT_MONTH}
            for goods_id in shop.GENERAL_SHOP_RULES
        ],
        "is_need_tag": False,
    })
    return values


class H07GeneralShopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = _CountingCodec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def setUp(self):
        self.codec.encode_count = 0

    def _record(self, goods_id, quantity=1, *, cost=None):
        rule = shop.GENERAL_SHOP_RULES[goods_id]
        return {
            "buy_id": goods_id,
            "buy_num": quantity,
            "cost_items": [cost or {
                "id": rule["cost_id"], "num": rule["cost_num"] * quantity,
            }],
            "buy_type": 0,
        }

    def _rpc(self, plan, rows, *, shop_id=10, buy_source=0):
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

    def _tx(self, goods_id, *, kind="general_shop_purchase", quantity=1, timestamp=None):
        rules = shop.GENERAL_SHOP_RULES if kind == "general_shop_purchase" else shop.SHOP_RULES
        return {
            "kind": kind,
            "target_id": goods_id,
            "items": [{"id": rules[goods_id]["reward_id"], "num": quantity}],
            "timestamp": _epoch() if timestamp is None else timestamp,
        }

    def test_rule_table_has_all_fourteen_pinned_shop10_skus(self):
        expected = (
            (10000001, 2, 400, 5, -1), (10000002, 22002, 1, 5, 40),
            (10000003, 40414, 1, 20, 5), (10000004, 40413, 1, 10, 5),
            (10000005, 40412, 1, 5, 10), (10000006, 40411, 2, 5, 10),
            (10000007, 40203, 1, 20, 20), (10000008, 40103, 1, 20, 30),
            (10000009, 40803, 1, 20, 25), (10000010, 41601, 1, 20, 25),
            (10000011, 40603, 1, 30, 20), (10000012, 5, 1, 100, 6),
            (10000013, 38, 1, 100, 4), (10000014, 41401, 1, 40, 15),
        )
        self.assertEqual(len(shop.RULES_SHA256), 64)
        self.assertEqual(shop.GENERAL_SHOP_SOURCE_SHA256,
                         "7db074971db4146e5450312c14f89f9d6958f532ac3c0d11b9b17d8b1e5f00ba")
        self.assertEqual(set(shop.allowed_shop_targets()), {
            "station_shop_purchase", "general_shop_purchase", "fixed_shop_purchase",
        })
        self.assertEqual(set(shop.allowed_shop_targets()["general_shop_purchase"]),
                         {row[0] for row in expected})
        for goods_id, reward_id, reward_num, cost_num, limit_num in expected:
            self.assertEqual(shop.GENERAL_SHOP_RULES[goods_id], {
                "shop_id": 10, "reward_id": reward_id, "reward_num": reward_num,
                "cost_id": 36, "cost_num": cost_num, "limit_num": limit_num,
                "refresh_cycle": 2,
            })

    def test_all_fourteen_skus_project_configured_rewards_and_charge_currency_36(self):
        values = _general_values()
        balances, sources = _balances(values)
        projector = shop.ShopProjector(values)
        for goods_id, rule in shop.GENERAL_SHOP_RULES.items():
            with self.subTest(goods_id=goods_id):
                rewards = projector.apply(self._tx(goods_id), balances, sources)
                self.assertEqual(rewards, [{
                    "id": rule["reward_id"], "num": rule["reward_num"],
                }])
                self.assertEqual(sources[36], 15009)
        state10 = next(row for row in projector.values()[20009]["shop_item_list"]
                       if row["shop_id"] == 10)
        self.assertEqual({row["goods_id"]: row["buy_times"] for row in state10["goods_list"]},
                         {goods_id: 1 for goods_id in shop.GENERAL_SHOP_RULES})

    def test_shop10_month_boundary_limit_and_shop99_interleaving(self):
        values = _general_values()
        state10 = next(row for row in values[20009]["shop_item_list"] if row["shop_id"] == 10)
        row10 = next(row for row in state10["goods_list"] if row["goods_id"] == 10000002)
        row10["buy_times"] = 40
        before = shop.ShopProjector(values)
        before.advance(_NEXT_MONTH - 1)
        rows = before.values()[20009]["shop_item_list"]
        self.assertEqual(next(row for row in next(row for row in rows if row["shop_id"] == 10)["goods_list"]
                              if row["goods_id"] == 10000002)["buy_times"], 40)
        before.advance(_NEXT_MONTH)
        rows = before.values()[20009]["shop_item_list"]
        self.assertEqual(next(row for row in next(row for row in rows if row["shop_id"] == 10)["goods_list"]
                              if row["goods_id"] == 10000002)["buy_times"], 0)
        self.assertEqual(next(row for row in rows if row["shop_id"] == 7)["refresh_times"], 4)

        unlimited_values = _general_values()
        state10 = next(row for row in unlimited_values[20009]["shop_item_list"]
                       if row["shop_id"] == 10)
        unlimited_row = next(row for row in state10["goods_list"]
                             if row["goods_id"] == 10000001)
        unlimited_row["buy_times"] = 5000
        unlimited = shop.ShopProjector(unlimited_values)
        self.assertEqual(unlimited.apply(self._tx(10000001)), [{"id": 2, "num": 400}])
        self.assertEqual(next(row for row in next(row for row in unlimited.values()[20009]["shop_item_list"]
                                                  if row["shop_id"] == 10)["goods_list"]
                              if row["goods_id"] == 10000001)["buy_times"], 5001)
        unlimited.advance(_NEXT_MONTH)
        self.assertEqual(next(row for row in next(row for row in unlimited.values()[20009]["shop_item_list"]
                                                  if row["shop_id"] == 10)["goods_list"]
                              if row["goods_id"] == 10000001)["buy_times"], 0)

        values = _general_values()
        state10 = next(row for row in values[20009]["shop_item_list"] if row["shop_id"] == 10)
        next(row for row in state10["goods_list"] if row["goods_id"] == 10000002)["buy_times"] = 40
        projector = shop.ShopProjector(values)
        with self.assertRaisesRegex(ValueError, "station-shop-purchase-limit"):
            projector.apply(self._tx(10000002))

        for goods_id, rule in shop.GENERAL_SHOP_RULES.items():
            if rule["limit_num"] == -1:
                continue
            with self.subTest(limit_sku=goods_id):
                limited = shop.ShopProjector(_general_values())
                limited.apply(self._tx(goods_id, quantity=rule["limit_num"]))
                with self.assertRaisesRegex(ValueError, "station-shop-purchase-limit"):
                    limited.apply(self._tx(goods_id))

        replay = shop.ShopProjector(_general_values())
        replay.apply(self._tx(99000001, kind="station_shop_purchase"))
        replay.apply(self._tx(10000006))
        rows = replay.values()[20009]["shop_item_list"]
        self.assertEqual(next(row for row in next(row for row in rows if row["shop_id"] == 99)["goods_list"]
                              if row["goods_id"] == 99000001)["buy_times"], 1)
        self.assertEqual(next(row for row in next(row for row in rows if row["shop_id"] == 10)["goods_list"]
                              if row["goods_id"] == 10000006)["buy_times"], 1)

    def test_shop10_succeeds_without_item53_while_shop99_remains_gated(self):
        values = _general_values(include_shop_99=False)
        values[15009]["currency_list"] = [
            row for row in values[15009]["currency_list"] if row["id"] != 53
        ]
        balances, sources = _balances(values)
        self.assertEqual(shop.ShopProjector(values).apply(
            self._tx(10000006), balances, sources,
        ), [{"id": 40411, "num": 2}])

        values = _general_values()
        values[15009]["currency_list"] = [
            row for row in values[15009]["currency_list"] if row["id"] != 53
        ]
        station = {
            "kind": "station_shop_purchase", "target_id": 99000001,
            "items": [{"id": 40802, "num": 1}], "timestamp": _epoch(),
        }
        with self.assertRaisesRegex(ValueError, "station-shop-level-currency-source-missing"):
            shop.ShopProjector(values).apply(station, *_balances(values))

        values = _general_values()
        values.pop(10503)
        with self.assertRaisesRegex(ValueError, "station-shop-clock-provider-missing"):
            shop.ShopProjector(values).apply(self._tx(10000006))

    def test_wrong_shop_kind_cross_store_sku_and_duplicate_rows_reject(self):
        projector = shop.ShopProjector(_general_values())
        for transaction in (
            {"kind": "general_shop_purchase", "target_id": 99000001,
             "items": [{"id": 40802, "num": 1}], "timestamp": _epoch()},
            {"kind": "station_shop_purchase", "target_id": 10000001,
             "items": [{"id": 2, "num": 1}], "timestamp": _epoch()},
        ):
            with self.subTest(kind=transaction["kind"], target=transaction["target_id"]):
                with self.assertRaisesRegex(ValueError, "station-shop-transaction-unsupported"):
                    projector.apply(transaction)

        values = _general_values()
        state10 = next(row for row in values[20009]["shop_item_list"] if row["shop_id"] == 10)
        state10["goods_list"].append(deepcopy(state10["goods_list"][0]))
        with self.assertRaisesRegex(ValueError, "station-shop-goods-state-invalid"):
            shop.ShopProjector(values).apply(self._tx(10000006))

    def test_settings_store_binds_general_kind_to_its_own_reward_and_quantity(self):
        from v5_server.business.h07_settings_store import SettingsStoreError, _normalize_role_transaction

        allowed = shop.allowed_shop_targets()
        item_ids = set(shop._PROVIDER_BY_ITEM)
        valid = self._tx(10000006)
        normalized = _normalize_role_transaction(
            valid, allowed_role_targets=allowed, allowed_role_item_ids=item_ids,
            invalid_code="settings-store-transaction-invalid",
        )
        self.assertEqual(normalized, valid)
        for transaction in (
            {"kind": "general_shop_purchase", "target_id": 99000001,
             "items": [{"id": 40802, "num": 1}], "timestamp": _epoch()},
            {"kind": "station_shop_purchase", "target_id": 10000006,
             "items": [{"id": 40411, "num": 1}], "timestamp": _epoch()},
            {"kind": "general_shop_purchase", "target_id": 10000006,
             "items": [{"id": 40411, "num": 1000}], "timestamp": _epoch()},
        ):
            with self.subTest(target=transaction["target_id"], items=transaction["items"]):
                with self.assertRaises(SettingsStoreError):
                    _normalize_role_transaction(
                        transaction, allowed_role_targets=allowed,
                        allowed_role_item_ids=item_ids,
                        invalid_code="settings-store-transaction-invalid",
                    )

    def test_shop10_rpc_matches_observed_push_order_and_task_progress(self):
        values = _general_values(currencies={2: 10000, 36: 500})
        materials = {row["id"]: row["num"] for row in values[17009]["material_list"]}
        materials[40411] = 7
        values[17009]["material_list"] = [
            {"id": item_id, "num": amount} for item_id, amount in sorted(materials.items())
        ]
        plan = _ShopPlan(self.codec, values)
        connection, frames = self._rpc(plan, [self._record(10000006)])
        self.assertEqual([frame.command for frame in frames], [17023, 17023, 28007, 20013])
        self.assertEqual(self._decode(frames[0]), {"normal_items": [{"id": 36, "num": 495}]})
        self.assertEqual(self._decode(frames[1]), {"normal_items": [{"id": 40411, "num": 9}]})
        self.assertEqual(self._decode(frames[2]), {"progress_list": [{
            "id": 6005, "progress": 1, "complete_flag": 0, "expired_timestamp": 0,
        }]})
        self.assertEqual(self._decode(frames[3]), {
            "result": 0, "give_items": [{"id": 40411, "num": 2}],
            "cost_items": [{"id": 36, "num": 5}],
        })
        self.assertEqual(plan._settings_store.snapshot()["role_transactions"], [{
            "kind": "general_shop_purchase", "target_id": 10000006,
            "items": [{"id": 40411, "num": 1}], "timestamp": plan._now(),
        }])
        from v5_server.business import h07_task_rewards as tasks
        seed_values = {
            row["command"]: deepcopy(row["values"])
            for row in plan._seed["records"]
        }
        task = tasks.project_task_state(
            seed_values, plan._settings_store.snapshot(), plan._now(),
        ).tasks[6005]
        self.assertEqual(task["progress"], 1)
        self.assertEqual(connection._events[-1].reason, "updated")

    def test_price_insufficiency_overflow_duplicate_and_missing_store_do_not_write(self):
        cases = (
            (_general_values(), [self._record(10000006, cost={"id": 36, "num": 4})]),
            (_general_values(currencies={2: 10000, 36: 4}), [self._record(10000006)]),
        )
        for values, records in cases:
            with self.subTest(records=records):
                plan = _ShopPlan(self.codec, values)
                _connection, frames = self._rpc(plan, records)
                self.assertEqual(self._decode(frames[-1]), {"result": 2})
                self.assertEqual(plan._settings_store.state["role_transactions"], [])

        values = _general_values()
        materials = {row["id"]: row["num"] for row in values[17009]["material_list"]}
        materials[40411] = 0xFFFFFFFF
        values[17009]["material_list"] = [
            {"id": item_id, "num": amount} for item_id, amount in sorted(materials.items())
        ]
        plan = _ShopPlan(self.codec, values)
        _connection, frames = self._rpc(plan, [self._record(10000006)])
        self.assertEqual(self._decode(frames[-1]), {"result": 2})
        self.assertEqual(plan._settings_store.state["role_transactions"], [])

        plan = _ShopPlan(self.codec, _general_values())
        record = self._record(10000006)
        _connection, frames = self._rpc(plan, [record, deepcopy(record)])
        self.assertEqual(self._decode(frames[-1]), {"result": 2})
        self.assertEqual(plan._settings_store.state["role_transactions"], [])

        plan = _ShopPlan(self.codec, _general_values())
        plan._values[20009]["shop_item_list"] = [
            row for row in plan._values[20009]["shop_item_list"] if row["shop_id"] != 10
        ]
        _connection, frames = self._rpc(plan, [self._record(10000006)])
        self.assertEqual(self._decode(frames[-1]), {"result": 2})
        self.assertEqual(plan._settings_store.state["role_transactions"], [])

    def test_cas_and_response_encoding_failures_leave_store_unchanged(self):
        from v5_server.business.h07_settings_store import SettingsStoreError
        from v5_server.network.codec import CodecError

        class CasFailStore(_MemorySettingsStore):
            def _commit(self, transactions, expected_revision):
                raise SettingsStoreError("revision-conflict")

        plan = _ShopPlan(self.codec, _general_values())
        plan._settings_store = CasFailStore()
        before = plan._settings_store.snapshot()
        _connection, frames = self._rpc(plan, [self._record(10000006)])
        self.assertEqual(self._decode(frames[-1]), {"result": 2})
        self.assertEqual(plan._settings_store.snapshot(), before)

        plan = _ShopPlan(self.codec, _general_values())
        before = plan._settings_store.snapshot()
        body = self.codec.encode("p20_pb.cs_20012", {
            "shop_id": 10, "buy_source": 0,
            "buy_goods_list": [self._record(10000006)],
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
        self.assertEqual(plan._settings_store.snapshot(), before)

    def test_overlay_replays_shop10_and_shop99_counters_without_touching_other_rows(self):
        values = _general_values()
        before_shop7 = deepcopy(next(row for row in values[20009]["shop_item_list"]
                                     if row["shop_id"] == 7))
        settings = {"role_transactions": [
            self._tx(99000001, kind="station_shop_purchase"),
            self._tx(10000006, timestamp=_epoch() + 1),
        ]}
        shop.render_shop_overlay(values, settings, _epoch() + 2)
        rows = values[20009]["shop_item_list"]
        state99 = next(row for row in rows if row["shop_id"] == 99)
        state10 = next(row for row in rows if row["shop_id"] == 10)
        self.assertEqual(next(row for row in state99["goods_list"]
                              if row["goods_id"] == 99000001)["buy_times"], 1)
        self.assertEqual(next(row for row in state10["goods_list"]
                              if row["goods_id"] == 10000006)["buy_times"], 1)
        self.assertEqual(next(row for row in rows if row["shop_id"] == 7), before_shop7)

        values = _general_values(include_shop_99=False)
        values[15009]["currency_list"] = [
            row for row in values[15009]["currency_list"] if row["id"] != 53
        ]
        state10 = next(row for row in values[20009]["shop_item_list"] if row["shop_id"] == 10)
        next(row for row in state10["goods_list"]
             if row["goods_id"] == 10000006)["buy_times"] = 3
        shop.render_shop_overlay(values, {"role_transactions": []}, _NEXT_MONTH)
        self.assertEqual(next(row for row in next(row for row in values[20009]["shop_item_list"]
                                                  if row["shop_id"] == 10)["goods_list"]
                              if row["goods_id"] == 10000006)["buy_times"], 0)

    def test_cold_role_projection_replays_shop10_wallet_and_task_together(self):
        from v5_server.business.h07_role_transactions import project_role_transactions
        from v5_server.business.h07_task_rewards import project_task_state

        values = _general_values(currencies={2: 10000, 36: 500})
        values[14009] = {"hero_info_list": [], "archives": []}
        transaction = self._tx(10000006)
        settings = {"revision": 1, "role_transactions": [transaction]}
        balances, sources = _balances(values)
        _own, projected, projected_sources, rewards = project_role_transactions(
            values, settings, _epoch() + 60, balances, sources,
        )
        self.assertEqual(rewards, [[{"id": 40411, "num": 2}]])
        self.assertEqual((projected[36], projected[40411]), (495, 10002))
        self.assertEqual(projected_sources[36], 15009)
        self.assertEqual(projected_sources[40411], 17009)
        task = project_task_state(values, settings, _epoch() + 60).tasks[6005]
        self.assertEqual(task["progress"], 1)

    def test_task_fingerprint_adds_general_event_without_changing_station_event(self):
        from v5_server.business import h07_task_rewards as tasks

        events = tasks._rules_metadata()["task_progress_events"]
        self.assertEqual(events["station_shop_purchase"], [
            99, 6005, 600, 1, "one-event-per-accepted-sku-intent",
        ])
        self.assertEqual(events["general_shop_purchase"], [
            10, 6005, 600, 1, "one-event-per-accepted-sku-intent",
        ])
        self.assertEqual(events["fixed_shop_purchase"], [
            11, 6005, 600, 1, "one-event-per-accepted-batch-intent",
        ])
        self.assertEqual(len(tasks.RULES_SHA256), 64)


if __name__ == "__main__":
    unittest.main()
