from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h07_station_shop as shop
from v5_server.business.h06_session import SCHEMA_SHA256, SessionError, SessionEvent
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame


_SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
_UTC8 = timezone(timedelta(hours=8))
_NEXT_MONTH = int(datetime(2026, 11, 1, 5, tzinfo=_UTC8).timestamp())


def _epoch(year=2026, month=10, day=20, hour=6, minute=0):
    return int(datetime(year, month, day, hour, minute, tzinfo=_UTC8).timestamp())


def _shop_values(*, explore=232400, total_explore=0, anchor=None,
                 currencies=None, materials=None, second_shop=True):
    anchor = _epoch() if anchor is None else anchor
    currencies = {2: 10000, 53: explore, 54: 10000, 55: 10000, 56: 10000} if currencies is None else dict(currencies)
    materials = {item_id: 10000 for item_id, source in shop._PROVIDER_BY_ITEM.items()
                 if source == 17009} if materials is None else dict(materials)
    shop_row = {
        "shop_id": 99,
        "refresh_times": 0,
        "goods_list": [
            {"goods_id": goods_id, "buy_times": 0,
             "next_refresh_timestamp": _NEXT_MONTH if rule["refresh_cycle"] == 2 else 0}
            for goods_id, rule in shop.SHOP_RULES.items()
        ],
        "is_need_tag": False,
    }
    rows = [shop_row]
    if second_shop:
        rows.append({
            "shop_id": 7, "refresh_times": 4, "goods_list": [], "is_need_tag": True,
        })
    return {
        10503: {
            "timestamp": anchor,
            "verify_timestamp": 0,
            "next_refresh_time": anchor + 3600,
            "next_weekly_refresh_time": anchor + 86400,
            "next_monthly_refresh_time": _NEXT_MONTH,
        },
        15009: {
            "currency_list": [
                {"id": item_id, "num": amount, "time_valid": 0}
                for item_id, amount in sorted(currencies.items())
            ],
            "last_fatigue_recover_time": anchor,
        },
        17009: {
            "material_list": [
                {"id": item_id, "num": amount}
                for item_id, amount in sorted(materials.items())
            ],
        },
        20009: {"shop_item_list": rows},
        67001: {
            "mimir": [], "explore_queue": [], "weekly_time": 0, "daily_time": 0,
            "weekly_reward_state": 0, "weekly_scene_open": 0,
            "total_explore_c": total_explore,
        },
        28001: {"assignment_list": [
            {"id": 6005, "progress": 0, "complete_flag": 0, "expired_timestamp": 0},
        ]},
    }


def _balances(values):
    result, sources = {}, {}
    for row in values[15009]["currency_list"]:
        result[row["id"]] = row["num"]
        sources[row["id"]] = 15009
    for row in values[17009]["material_list"]:
        result[row["id"]] = row["num"]
        sources[row["id"]] = 17009
    return result, sources


class _MemorySettingsStore:
    def __init__(self):
        self.state = {"revision": 0, "role_transactions": []}
        self.commit_encode_counts = []
        self.codec = None

    def snapshot(self):
        return deepcopy(self.state)

    def commit_role_transaction(self, transaction, *, expected_revision):
        self._commit([transaction], expected_revision)

    def commit_role_transactions(self, transactions, *, expected_revision):
        self._commit(transactions, expected_revision)

    def _commit(self, transactions, expected_revision):
        if expected_revision != self.state["revision"]:
            from v5_server.business.h07_settings_store import SettingsStoreError
            raise SettingsStoreError("revision-conflict")
        if self.codec is not None:
            self.commit_encode_counts.append(self.codec.encode_count)
        self.state["role_transactions"].extend(deepcopy(transactions))
        self.state["revision"] += 1


class _CountingCodec(Codec):
    def __init__(self, schema, schema_sha256):
        super().__init__(schema, schema_sha256)
        self.encode_count = 0

    def encode(self, *args, **kwargs):
        self.encode_count += 1
        return super().encode(*args, **kwargs)


class _ShopPlan:
    def __init__(self, codec, values, *, now=None):
        self._codec = codec
        self._now_value = values[10503]["timestamp"] + 60 if now is None else now
        self._seed = {"records": [
            {"command": command, "values": deepcopy(value)}
            for command, value in values.items()
        ]}
        self._values = deepcopy(values)
        self._role_transactions_enabled = True
        self._settings_store = _MemorySettingsStore()
        self._settings_store.codec = codec
        self._base_balances, self._base_sources = _balances(values)

    def _now(self):
        return self._now_value

    def _daily_sign_snapshot(self, now, settings, *, include_role_transactions=True):
        return None, [], dict(self._base_balances), dict(self._base_sources)

    def _role_projection(self, now, settings, balances, sources):
        projector = shop.ShopProjector(self._values)
        next_balances, next_sources = dict(balances), dict(sources)
        rewards = []
        for transaction in settings.get("role_transactions", []):
            if transaction.get("kind") in shop.TRANSACTION_KINDS:
                rewards.append(projector.apply(transaction, next_balances, next_sources))
            else:
                rewards.append([])
        return {}, next_balances, next_sources, rewards

    def _save_setting(self, kind, *values):
        if kind == "role_transaction":
            transaction, revision = values
            self._settings_store.commit_role_transaction(
                transaction, expected_revision=revision,
            )
        elif kind == "role_transactions":
            transactions, revision = values
            self._settings_store.commit_role_transactions(
                transactions, expected_revision=revision,
            )
        else:
            raise AssertionError(kind)


class _ShopConnection:
    def __init__(self, plan, codec):
        self._plan = plan
        self._codec = codec
        self._next_server_index = 1
        self._last_request_index = 0
        self._last_ack = 0
        self._highest_server_index = 0
        self._events = []

    def _decode_owned_rpc(self, frame, message, code, fields):
        request = self._codec.decode(message, frame.body)
        if set(request) != fields:
            self._reject(frame.command, code)
        return request

    def _reject(self, command, code):
        self._events.append(SessionEvent("initialization", command, code))
        raise SessionError(code)

    @staticmethod
    def _server_frame(command, body, server_index, *, index):
        return SimpleNamespace(
            command=command, body=body, server_index=server_index, index=index,
        )


class H07StationShopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = _CountingCodec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def setUp(self):
        self.codec.encode_count = 0

    def _transaction(self, goods_id, timestamp, quantity=1):
        return {
            "kind": "station_shop_purchase",
            "target_id": goods_id,
            "items": [{"id": shop.SHOP_RULES[goods_id]["reward_id"], "num": quantity}],
            "timestamp": timestamp,
        }

    def _request_record(self, goods_id, quantity=1, *, cost=None, buy_type=0):
        rule = shop.SHOP_RULES[goods_id]
        return {
            "buy_id": goods_id,
            "buy_num": quantity,
            "cost_items": [cost or {"id": rule["cost_id"], "num": rule["cost_num"] * quantity}],
            "buy_type": buy_type,
        }

    def _rpc(self, plan, request, *, index=1):
        body = self.codec.encode("p20_pb.cs_20012", request)
        frame = ClientFrame(20012, index, 0, body, 8)
        connection = _ShopConnection(plan, self.codec)
        return connection, frame, shop.handle_shop_rpc(connection, frame)

    def _decode_frame(self, frame):
        message = {
            17023: "p17_pb.sc_17023",
            28007: "p28_pb.sc_28007",
            20013: "p20_pb.sc_20013",
        }[frame.command]
        return self.codec.decode(message, frame.body)

    def _diagnostic(self, connection):
        self.assertTrue(connection._events)
        event = connection._events[-1]
        self.assertIs(type(event), shop.ShopDiagnosticEvent)
        return event

    def _assert_result2_frame(self, frames, *, index=1):
        self.assertEqual(len(frames), 1)
        frame = frames[0]
        self.assertEqual(
            (frame.command, frame.index, frame.server_index, getattr(frame, "compress", 0), frame.body),
            (20013, index, 1, 0, self.codec.encode("p20_pb.sc_20013", {"result": 2})),
        )

    def test_pinned_rule_table_has_all_nineteen_active_rows(self):
        self.assertEqual(len(shop.RULES_SHA256), 64)
        self.assertEqual(set(shop.allowed_shop_targets()), {
            "station_shop_purchase", "general_shop_purchase", "fixed_shop_purchase",
        })
        self.assertEqual(shop.allowed_shop_targets()["station_shop_purchase"], set(range(99000001, 99000020)))
        self.assertEqual(shop.allowed_shop_targets()["general_shop_purchase"], set(range(10000001, 10000015)))
        self.assertEqual(shop.allowed_shop_targets()["fixed_shop_purchase"], {11})
        self.assertEqual(set(shop.TRANSACTION_KINDS), {
            "station_shop_purchase", "general_shop_purchase", "fixed_shop_purchase",
        })
        self.assertEqual(set(shop.SHOP_RULES[99000017]), {
            "reward_id", "reward_num", "cost_id", "cost_num", "limit_num",
            "refresh_cycle", "level_limit",
        })
        for goods_id, rule in shop.SHOP_RULES.items():
            with self.subTest(goods_id=goods_id):
                self.assertEqual(rule["refresh_cycle"], 1 if 99000015 <= goods_id <= 99000018 else 2)
                self.assertGreaterEqual(rule["level_limit"], 1)
                self.assertGreaterEqual(rule["reward_num"], 1)
                if rule["limit_num"] != -1:
                    self.assertGreaterEqual(rule["limit_num"], 1)
        self.assertEqual(shop.SHOP_RULES[99000017]["reward_num"], 100)
        self.assertEqual(shop.SHOP_RULES[99000019]["cost_num"], 8000)

    def test_exploration_level_uses_projected_currency_53_at_each_exact_boundary(self):
        cases = (
            (99000005, 2400),
            (99000007, 22400),
            (99000009, 82400),
            (99000011, 232400),
        )
        for goods_id, threshold in cases:
            rule = shop.SHOP_RULES[goods_id]
            with self.subTest(goods_id=goods_id, side="below"):
                values = _shop_values(explore=threshold - 1, total_explore=0xFFFFFFFF)
                balances, sources = _balances(values)
                projector = shop.ShopProjector(values)
                before = deepcopy((projector.values(), balances, sources))
                with self.assertRaisesRegex(ValueError, "exploration-level-required"):
                    projector.apply(self._transaction(goods_id, values[10503]["timestamp"] + 1), balances, sources)
                self.assertEqual((projector.values(), balances, sources), before)
            with self.subTest(goods_id=goods_id, side="at threshold"):
                values = _shop_values(explore=threshold, total_explore=0)
                balances, sources = _balances(values)
                rewards = shop.ShopProjector(values).apply(
                    self._transaction(goods_id, values[10503]["timestamp"] + 1), balances, sources,
                )
                self.assertEqual(rewards, [{"id": rule["reward_id"], "num": rule["reward_num"]}])

    def test_each_limited_sku_allows_last_purchase_and_rejects_over_limit(self):
        for goods_id, rule in shop.SHOP_RULES.items():
            if rule["limit_num"] == -1:
                continue
            with self.subTest(goods_id=goods_id):
                values = _shop_values()
                row = next(row for row in values[20009]["shop_item_list"][0]["goods_list"]
                           if row["goods_id"] == goods_id)
                row["buy_times"] = rule["limit_num"] - 1
                balances, sources = _balances(values)
                projector = shop.ShopProjector(values)
                projector.apply(self._transaction(goods_id, values[10503]["timestamp"] + 1), balances, sources)
                self.assertEqual(projector.values()[20009]["shop_item_list"][0]["goods_list"][goods_id - 99000001]["buy_times"], rule["limit_num"])
                with self.assertRaisesRegex(ValueError, "purchase-limit"):
                    projector.apply(self._transaction(goods_id, values[10503]["timestamp"] + 2), balances, sources)

    def test_sqlite_preview_borrows_shelf_until_purchase_or_monthly_refresh(self):
        from v5_server.business.h09_runtime_state import RuntimeCheckpoint

        values = _shop_values()
        balances, sources = _balances(values)
        original = shop.ShopProjector(values)
        role = {'shop_projector': original}
        initial = original.values()
        candidate = deepcopy(role, RuntimeCheckpoint._readonly_memo(role))['shop_projector']
        self.assertIsNot(candidate, original)
        self.assertIs(candidate._shop_provider, original._shop_provider)
        self.assertIs(candidate._currency_provider, original._currency_provider)
        candidate.apply(self._transaction(99000001, _epoch() + 1), balances, sources)
        self.assertNotEqual(candidate.values(), initial)
        self.assertEqual(original.values(), initial)
        bought = candidate.values()
        role = {'shop_projector': candidate}
        later = deepcopy(role, RuntimeCheckpoint._readonly_memo(role))['shop_projector']
        later.advance(_NEXT_MONTH)
        self.assertNotEqual(later.values(), bought)
        public = later.render_into({})
        public[20009].clear()
        self.assertTrue(later.values()[20009])
        self.assertEqual(candidate.values(), bought)
        self.assertEqual(original.values(), initial)

    def test_monthly_rows_reset_at_utc8_first_0500_and_unlimited_rows_do_not(self):
        anchor = _epoch(2026, 10, 31, 4, 50)
        values = _shop_values(anchor=anchor)
        balances, sources = _balances(values)
        projector = shop.ShopProjector(values)
        projector.apply(self._transaction(99000001, _epoch(2026, 10, 31, 4, 59)), balances, sources)
        projector.apply(self._transaction(99000015, _epoch(2026, 10, 31, 4, 59)), balances, sources)
        projector.advance(_epoch(2026, 11, 1, 4, 59))
        state = projector.values()[20009]["shop_item_list"][0]
        self.assertEqual(state["goods_list"][0]["buy_times"], 1)
        self.assertEqual(state["goods_list"][14]["buy_times"], 1)
        projector.advance(_epoch(2026, 11, 1, 5, 0))
        state = projector.values()[20009]["shop_item_list"][0]
        self.assertEqual(state["goods_list"][0]["buy_times"], 0)
        self.assertEqual(state["goods_list"][14]["buy_times"], 1)
        self.assertEqual(state["goods_list"][0]["next_refresh_timestamp"],
                         int(datetime(2026, 12, 1, 5, tzinfo=_UTC8).timestamp()))

    def test_projector_failure_does_not_mutate_metadata_balances_or_sources(self):
        values = _shop_values()
        balances, sources = _balances(values)
        balances[55] = 0
        projector = shop.ShopProjector(values)
        original = (projector.values(), deepcopy(balances), deepcopy(sources))
        with self.assertRaisesRegex(ValueError, "inventory-insufficient"):
            projector.apply(self._transaction(99000017, values[10503]["timestamp"] + 1), balances, sources)
        self.assertEqual((projector.values(), balances, sources), original)

        values = _shop_values(currencies={2: 0, 53: 232400, 54: 10000, 55: 10000, 56: 10000},
                              materials={**{item: 100 for item, source in shop._PROVIDER_BY_ITEM.items() if source == 17009},
                                         40103: 0})
        balances, sources = _balances(values)
        balances[40103] = 0xFFFFFFFF
        projector = shop.ShopProjector(values)
        before = (projector.values(), deepcopy(balances), deepcopy(sources))
        with self.assertRaisesRegex(ValueError, "inventory-overflow"):
            projector.apply(self._transaction(99000005, values[10503]["timestamp"] + 1), balances, sources)
        self.assertEqual((projector.values(), balances, sources), before)

    def test_missing_item53_source_or_reward_provider_is_fail_closed(self):
        values = _shop_values()
        balances, sources = _balances(values)
        sources.pop(53)
        with self.assertRaisesRegex(ValueError, "level-currency-source-missing"):
            shop.ShopProjector(values).apply(
                self._transaction(99000001, values[10503]["timestamp"] + 1), balances, sources,
            )
        values = _shop_values()
        del values[17009]
        balances, sources = _balances(_shop_values())
        with self.assertRaisesRegex(ValueError, "material-provider-missing"):
            shop.ShopProjector(values).apply(
                self._transaction(99000005, values[10503]["timestamp"] + 1), balances, sources,
            )

    def test_expiring_level_currency_and_wrong_currency_namespace_fail_atomically(self):
        values = _shop_values()
        values[15009]["currency_list"] = [
            {**row, "time_valid": 123}
            if row["id"] == 53 else row
            for row in values[15009]["currency_list"]
        ]
        original_values = deepcopy(values)
        projector = shop.ShopProjector(values)
        before_projector = projector.values()
        with self.assertRaisesRegex(ValueError, "level-currency-expiring"):
            projector.apply(
                self._transaction(99000001, values[10503]["timestamp"] + 1),
            )
        self.assertEqual(values, original_values)
        self.assertEqual(projector.values(), before_projector)

        values = _shop_values()
        balances, sources = _balances(values)
        sources[54] = 17009
        original_balances, original_sources = deepcopy(balances), deepcopy(sources)
        projector = shop.ShopProjector(values)
        before_projector = projector.values()
        with self.assertRaisesRegex(ValueError, "inventory-namespace-conflict"):
            projector.apply(
                self._transaction(99000001, values[10503]["timestamp"] + 1),
                balances, sources,
            )
        self.assertEqual(values, _shop_values())
        self.assertEqual(projector.values(), before_projector)
        self.assertEqual(balances, original_balances)
        self.assertEqual(sources, original_sources)

    def test_shop_overlay_mutates_only_shop99_and_replays_from_immutable_seed(self):
        values = _shop_values()
        seed = deepcopy(values)
        held_shop_provider = values[20009]
        timestamp = values[10503]["timestamp"] + 1
        settings = {"role_transactions": [self._transaction(99000017, timestamp)]}
        result = shop.render_shop_overlay(values, settings, timestamp + 10)
        self.assertIs(result, values)
        self.assertIs(values[20009], held_shop_provider)
        self.assertEqual(seed[20009]["shop_item_list"][0]["goods_list"][16]["buy_times"], 0)
        shops = values[20009]["shop_item_list"]
        state99 = next(row for row in shops if row["shop_id"] == 99)
        state7 = next(row for row in shops if row["shop_id"] == 7)
        self.assertEqual(state99["goods_list"][16]["buy_times"], 1)
        self.assertEqual(state7, seed[20009]["shop_item_list"][1])

        legacy_fixture = {10503: {"timestamp": 0}, 14009: {"hero_info_list": []}}
        before = deepcopy(legacy_fixture)
        shop.render_shop_overlay(legacy_fixture, {"role_transactions": []}, _epoch())
        self.assertEqual(legacy_fixture, before)

    def test_shop_overlay_rejects_clock_regression(self):
        values = _shop_values()
        timestamp = values[10503]["timestamp"] + 2
        settings = {"role_transactions": [self._transaction(99000017, timestamp)]}
        with self.assertRaisesRegex(ValueError, "transaction-time-invalid"):
            shop.render_shop_overlay(values, settings, timestamp - 1)

    def test_successful_three_sku_rpc_uses_real_schema_and_orders_pushes_before_reply(self):
        values = _shop_values()
        plan = _ShopPlan(self.codec, values)
        records = [
            self._request_record(99000017),
            self._request_record(99000005),
            self._request_record(99000016),
        ]
        connection, _request, frames = self._rpc(plan, {
            "shop_id": 99, "buy_source": 0, "buy_goods_list": records,
        })
        self.assertEqual([frame.command for frame in frames], [17023, 28007, 20013])
        inventory = self._decode_frame(frames[0])
        self.assertEqual(inventory["normal_items"], [
            {"id": 2, "num": 10100}, {"id": 54, "num": 8001},
            {"id": 55, "num": 9900}, {"id": 56, "num": 9990},
            {"id": 40103, "num": 10001},
        ])
        progress = self._decode_frame(frames[1])
        self.assertEqual(progress["progress_list"], [
            {"id": 6005, "progress": 3, "complete_flag": 0, "expired_timestamp": 0},
        ])
        response = self._decode_frame(frames[2])
        self.assertEqual(response, {
            "result": 0,
            "give_items": [{"id": 2, "num": 100}, {"id": 54, "num": 1},
                           {"id": 40103, "num": 1}],
            "cost_items": [{"id": 54, "num": 2000}, {"id": 55, "num": 100},
                            {"id": 56, "num": 10}],
        })
        self.assertEqual(len(plan._settings_store.state["role_transactions"]), 3)
        self.assertEqual(plan._settings_store.commit_encode_counts, [4])  # request plus all three replies were encoded.
        self.assertEqual(connection._next_server_index, 4)
        diagnostic = self._diagnostic(connection)
        self.assertEqual(diagnostic.reason, "updated")
        self.assertEqual((diagnostic.shop_id, diagnostic.buy_source, diagnostic.row_count), (99, 0, 3))
        self.assertEqual(diagnostic.buy_rows, (
            (99000017, 1, 0), (99000005, 1, 0), (99000016, 1, 0),
        ))

    def test_second_order_insufficient_balance_rolls_back_entire_rpc_batch(self):
        values = _shop_values(currencies={2: 100, 53: 232400, 54: 0, 55: 100, 56: 100})
        plan = _ShopPlan(self.codec, values)
        before = plan._settings_store.snapshot()
        _connection, _request, frames = self._rpc(plan, {
            "shop_id": 99, "buy_source": 0,
            "buy_goods_list": [self._request_record(99000017), self._request_record(99000005)],
        })
        self.assertEqual([frame.command for frame in frames], [20013])
        self.assertEqual(self._decode_frame(frames[0]), {"result": 2})
        self.assertEqual(plan._settings_store.snapshot(), before)

    def test_unknown_duplicate_or_mismatched_request_fails_without_writing(self):
        values = _shop_values()
        variants = (
            {"shop_id": 98, "buy_source": 0,
             "buy_goods_list": [self._request_record(99000001)]},
            {"shop_id": 99, "buy_source": 1,
             "buy_goods_list": [self._request_record(99000001)]},
            {"shop_id": 99, "buy_source": 0,
             "buy_goods_list": [{"buy_id": 12345, "buy_num": 1,
                                 "cost_items": [{"id": 54, "num": 1}], "buy_type": 0}]},
            {"shop_id": 99, "buy_source": 0,
             "buy_goods_list": [self._request_record(99000001, cost={"id": 54, "num": 1})]},
            {"shop_id": 99, "buy_source": 0,
             "buy_goods_list": [self._request_record(99000001), self._request_record(99000001)]},
            {"shop_id": 99, "buy_source": 0,
             "buy_goods_list": [self._request_record(99000001, quantity=1000)]},
        )
        reasons = (
            "unsupported-shop", "unsupported-source", "unknown-sku", "cost-mismatch",
            "duplicate-rows", "invalid-quantity",
        )
        for request, reason in zip(variants, reasons, strict=True):
            with self.subTest(reason=reason):
                plan = _ShopPlan(self.codec, values)
                before = plan._settings_store.snapshot()
                connection, _request, frames = self._rpc(plan, request)
                self.assertEqual([frame.command for frame in frames], [20013])
                self.assertEqual(self._decode_frame(frames[0]), {"result": 2})
                self.assertEqual(plan._settings_store.snapshot(), before)
                self._assert_result2_frame(frames)
                self.assertEqual(self._diagnostic(connection).reason, reason)

    def test_unsupported_buy_type_cost_mismatch_and_store_unavailable_are_distinct(self):
        values = _shop_values()
        cases = (
            ({"shop_id": 99, "buy_source": 0,
              "buy_goods_list": [self._request_record(99000001, buy_type=1)]}, "unsupported-buy-type"),
            ({"shop_id": 99, "buy_source": 0,
              "buy_goods_list": [self._request_record(99000001, cost={"id": 54, "num": 2})]}, "cost-mismatch"),
        )
        for request, reason in cases:
            with self.subTest(reason=reason):
                plan = _ShopPlan(self.codec, values)
                before = plan._settings_store.snapshot()
                connection, _request, frames = self._rpc(plan, request)
                self._assert_result2_frame(frames)
                self.assertEqual(plan._settings_store.snapshot(), before)
                self.assertEqual(self._diagnostic(connection).reason, reason)

        plan = _ShopPlan(self.codec, values)
        plan._settings_store = None
        connection, _request, frames = self._rpc(plan, {
            "shop_id": 99, "buy_source": 0,
            "buy_goods_list": [self._request_record(99000001)],
        })
        self._assert_result2_frame(frames)
        self.assertEqual(self._diagnostic(connection).reason, "store-unavailable")

    def test_projection_rejections_use_fixed_allowlisted_reasons_and_do_not_write(self):
        values = _shop_values(currencies={2: 10000, 53: 232400, 54: 0, 55: 10000, 56: 10000})
        plan = _ShopPlan(self.codec, values)
        before = plan._settings_store.snapshot()
        connection, _request, frames = self._rpc(plan, {
            "shop_id": 99, "buy_source": 0,
            "buy_goods_list": [self._request_record(99000001)],
        })
        self._assert_result2_frame(frames)
        self.assertEqual(plan._settings_store.snapshot(), before)
        self.assertEqual(self._diagnostic(connection).reason, "insufficient-balance")

        values = _shop_values()
        sku = 99000002
        row = next(row for row in values[20009]["shop_item_list"][0]["goods_list"]
                   if row["goods_id"] == sku)
        row["buy_times"] = shop.SHOP_RULES[sku]["limit_num"]
        plan = _ShopPlan(self.codec, values)
        connection, _request, frames = self._rpc(plan, {
            "shop_id": 99, "buy_source": 0,
            "buy_goods_list": [self._request_record(sku)],
        })
        self._assert_result2_frame(frames)
        self.assertEqual(self._diagnostic(connection).reason, "purchase-limit")
        self.assertEqual(plan._settings_store.state["role_transactions"], [])

        plan = _ShopPlan(self.codec, _shop_values())
        before = plan._settings_store.snapshot()
        plan._role_projection = lambda *_args: ({}, {}, {}, [])
        connection, _request, frames = self._rpc(plan, {
            "shop_id": 99, "buy_source": 0,
            "buy_goods_list": [self._request_record(99000001)],
        })
        self._assert_result2_frame(frames)
        self.assertEqual(plan._settings_store.snapshot(), before)
        self.assertEqual(self._diagnostic(connection).reason, "projection-rejected")

        plan = _ShopPlan(self.codec, _shop_values())
        plan._role_projection = lambda *_args: (_ for _ in ()).throw(
            ValueError("private-projection-detail"),
        )
        connection, _request, frames = self._rpc(plan, {
            "shop_id": 99, "buy_source": 0,
            "buy_goods_list": [self._request_record(99000001)],
        })
        self._assert_result2_frame(frames)
        self.assertEqual(self._diagnostic(connection).reason, "projection-rejected")
        self.assertNotIn("private-projection-detail", repr(connection._events))

    def test_diagnostic_event_construction_failure_keeps_original_response(self):
        plan = _ShopPlan(self.codec, _shop_values())
        before = plan._settings_store.snapshot()
        with patch.object(shop, "_shop_diagnostic_event", side_effect=RuntimeError("private")):
            connection, _request, frames = self._rpc(plan, {
                "shop_id": 98, "buy_source": 0,
                "buy_goods_list": [self._request_record(99000001)],
            })
        self._assert_result2_frame(frames)
        self.assertEqual(plan._settings_store.snapshot(), before)
        self.assertIs(type(connection._events[-1]), SessionEvent)

    def test_commit_cas_rejection_keeps_response_and_read_only_save_unchanged(self):
        from v5_server.business.h07_settings_store import SettingsStoreError

        class CasFailStore(_MemorySettingsStore):
            def _commit(self, transactions, expected_revision):
                raise SettingsStoreError("revision-conflict")

        plan = _ShopPlan(self.codec, _shop_values())
        plan._settings_store = CasFailStore()
        before = plan._settings_store.snapshot()
        connection, _request, frames = self._rpc(plan, {
            "shop_id": 99, "buy_source": 0,
            "buy_goods_list": [self._request_record(99000001)],
        })
        self._assert_result2_frame(frames)
        self.assertEqual(plan._settings_store.snapshot(), before)
        self.assertEqual(self._diagnostic(connection).reason, "commit-rejected")

    def test_overlong_and_malformed_rows_only_record_bounded_verified_scalars(self):
        values = _shop_values()
        plan = _ShopPlan(self.codec, values)
        request = {
            "shop_id": 99, "buy_source": 0,
            "buy_goods_list": [self._request_record(99000001) for _ in range(20)],
        }
        connection, _request, frames = self._rpc(plan, request)
        self._assert_result2_frame(frames)
        diagnostic = self._diagnostic(connection)
        self.assertEqual((diagnostic.reason, diagnostic.row_count, diagnostic.buy_rows),
                         ("invalid-rows", 20, ()))

        oversized = self._request_record(99000001)
        oversized["buy_num"] = 0xFFFFFFFF
        request = {
            "shop_id": 99, "buy_source": 0,
            "buy_goods_list": [oversized],
        }
        connection, _request, frames = self._rpc(plan, request)
        self._assert_result2_frame(frames)
        diagnostic = self._diagnostic(connection)
        self.assertEqual(diagnostic.reason, "invalid-quantity")
        self.assertEqual(diagnostic.buy_rows, ((99000001, 0xFFFFFFFF, 0),))

        valid_frame = self.codec.encode("p20_pb.cs_20012", {
            "shop_id": 99, "buy_source": 0,
            "buy_goods_list": [self._request_record(99000001)],
        })
        connection = _ShopConnection(plan, self.codec)
        frame = ClientFrame(20012, 1, 0, valid_frame, 8)
        with patch.object(self.codec, "decode", return_value={
            "shop_id": 99,
            "buy_source": 0,
            "buy_goods_list": [{
                "buy_id": 99000001,
                "buy_num": 0x100000000,
                "buy_type": True,
                "cost_items": [{"id": 54, "num": 300, "private_text": "do-not-log-cost"}],
            }],
        }):
            with self.assertRaisesRegex(SessionError, "station-shop-item-shape-invalid"):
                shop.handle_shop_rpc(connection, frame)
        diagnostic = self._diagnostic(connection)
        self.assertEqual((diagnostic.shop_id, diagnostic.buy_source), (99, 0))
        self.assertEqual(diagnostic.buy_rows, ((99000001, None, None),))
        self.assertNotIn("do-not-log-cost", repr(connection._events))

        connection = _ShopConnection(plan, self.codec)
        with patch.object(self.codec, "decode", return_value={
            "shop_id": True,
            "buy_source": 0,
            "buy_goods_list": [self._request_record(99000001)],
        }):
            frame = ClientFrame(20012, 1, 0, valid_frame, 8)
            frames = shop.handle_shop_rpc(connection, frame)
        self._assert_result2_frame(frames)
        diagnostic = self._diagnostic(connection)
        self.assertEqual((diagnostic.reason, diagnostic.shop_id), ("unsupported-shop", None))

    def test_crossing_limit_and_uint_balance_cap_return_result2_without_commit(self):
        values = _shop_values()
        sku = 99000002
        row = next(row for row in values[20009]["shop_item_list"][0]["goods_list"]
                   if row["goods_id"] == sku)
        row["buy_times"] = shop.SHOP_RULES[sku]["limit_num"]
        plan = _ShopPlan(self.codec, values)
        _connection, _request, frames = self._rpc(plan, {
            "shop_id": 99, "buy_source": 0,
            "buy_goods_list": [self._request_record(sku)],
        })
        self.assertEqual(self._decode_frame(frames[0]), {"result": 2})
        self.assertEqual(plan._settings_store.state["role_transactions"], [])

        currencies = {2: 0xFFFFFFFF, 53: 232400, 54: 10000, 55: 10000, 56: 10000}
        plan = _ShopPlan(self.codec, _shop_values(currencies=currencies))
        _connection, _request, frames = self._rpc(plan, {
            "shop_id": 99, "buy_source": 0,
            "buy_goods_list": [self._request_record(99000017)],
        })
        self.assertEqual(self._decode_frame(frames[0]), {"result": 2})
        self.assertEqual(plan._settings_store.state["role_transactions"], [])


if __name__ == "__main__":
    unittest.main()
