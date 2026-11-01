from __future__ import annotations

from copy import copy, deepcopy
from datetime import datetime, timedelta, timezone
import unittest

from v5_server.business import h08_configured_shop as shop
from v5_server.business import h08_configured_shop_rules as rules


_ZONE = timezone(timedelta(hours=8))


def _ts(year, month, day, hour=0, minute=0):
    return int(datetime(year, month, day, hour, minute, tzinfo=_ZONE).timestamp())


def _store_goods(shop_id, goods_ids, *, buy_times=0, next_refresh=0):
    return {
        "shop_id": shop_id,
        "refresh_times": 0,
        "goods_list": [
            {"goods_id": goods_id, "buy_times": buy_times,
             "next_refresh_timestamp": next_refresh}
            for goods_id in goods_ids
        ],
        "is_need_tag": 0,
    }


def _one_goods_per_cycle(shop_id):
    groups = {}
    for goods_id, rule in rules.SKU_RULES[shop_id].items():
        cycle = rule["config"].get("refresh_cycle")
        groups.setdefault(cycle, goods_id)
    return groups


class ConfiguredShopTests(unittest.TestCase):
    def test_cached_read_does_not_consume_the_next_daily_reset(self):
        # Role replay borrows a validated checkpoint through a shallow read copy.
        # Reading across a day boundary must leave the historical checkpoint
        # usable for another read or a later purchase replay.
        before = _ts(2026, 10, 27, 12)
        after = _ts(2026, 10, 28, 12)
        values = {
            10503: {"timestamp": before},
            20009: {"shop_item_list": [_store_goods(4, [4034501], buy_times=1)]},
        }
        checkpoint = shop.Projector(values)
        first_read = copy(checkpoint)
        first_read.advance(after)
        second_read = copy(checkpoint)
        second_read.advance(after)
        cold = shop.Projector(values)
        cold.advance(after)
        self.assertEqual(first_read.values(), cold.values())
        self.assertEqual(second_read.values(), cold.values())
        self.assertEqual(checkpoint.values()[20009]["shop_item_list"][0]["goods_list"][0]["buy_times"], 1)
        self.assertEqual(cold.values()[20009]["shop_item_list"][0]["goods_list"][0]["buy_times"], 0)

    def test_rule_catalog_covers_reviewed_store_counts_and_fingerprint(self):
        self.assertEqual(rules.SHOP_IDS, {3, 4, 5, 6, 10, 11, 12, 13, 14, 15, 17, 220, 308})
        self.assertEqual(
            {shop_id: len(rows) for shop_id, rows in rules.SKU_RULES.items()},
            {3: 526, 4: 60, 5: 8, 6: 3, 10: 14, 11: 94, 12: 128, 13: 10,
             14: 53, 15: 108, 17: 26, 220: 5, 308: 10},
        )
        self.assertEqual(shop.RULES_SHA256, rules.RULES_SHA256)
        self.assertEqual(shop.RPC_SPECS, {})
        self.assertEqual(shop.PROVIDER_COMMAND, 20009)
        self.assertEqual(shop.REPLAY_KEY, (20009, "configured_shop"))

    def test_period_boundaries_are_hkt_five_am(self):
        # Monthly rollover, Monday weekly rollover, and daily rollover.
        self.assertNotEqual(
            shop._period_key(_ts(2026, 11, 1, 4, 59), 2),
            shop._period_key(_ts(2026, 11, 1, 5, 0), 2),
        )
        self.assertNotEqual(
            shop._period_key(_ts(2026, 10, 26, 4, 59), 3),
            shop._period_key(_ts(2026, 10, 26, 5, 0), 3),
        )
        self.assertNotEqual(
            shop._period_key(_ts(2026, 10, 26, 4, 59), 4),
            shop._period_key(_ts(2026, 10, 26, 5, 0), 4),
        )
        self.assertEqual(
            shop._next_period_boundary(_ts(2026, 10, 26, 4, 59), 4),
            _ts(2026, 10, 26, 5, 0),
        )

    def test_legacy_catalog_skus_keep_their_static_server_price(self):
        sample_time = _ts(2026, 10, 25, 12)
        limited_rows = 0
        for shop_id, goods in rules.SKU_RULES.items():
            if shop_id not in {6, 10, 11, 12, 13, 14, 15}:
                continue
            for goods_id, rule in goods.items():
                with self.subTest(shop_id=shop_id, goods_id=goods_id):
                    cost = shop._cost_components(rule, sample_time)
                    self.assertTrue(cost)
                    self.assertTrue(all(amount > 0 for amount in cost.values()))
                    if shop_id == 15 and rule["config"].get("is_limit_time_discount") == 1:
                        limited_rows += 1
                        config = rule["config"]
                        start = shop._datetime_from_config(config["cheap_open_time"])
                        stop = shop._datetime_from_config(config["cheap_close_time"])
                        self.assertEqual(cost, {config["cost_id"]: config["cost"]})
                        if config["cheap_cost"] > 0:
                            self.assertEqual(
                                shop._cost_components(rule, start),
                                {config["cheap_cost_id"]: config["cheap_cost"]},
                            )
                            self.assertEqual(
                                shop._cost_components(rule, stop),
                                {config["cheap_cost_id"]: config["cheap_cost"]},
                            )
                        else:
                            with self.assertRaisesRegex(
                                ValueError, "price-contract-unsupported",
                            ):
                                shop._cost_components(rule, start)
                        self.assertEqual(
                            shop._cost_components(rule, stop + 1),
                            {config["cost_id"]: config["cost"]},
                        )
        self.assertEqual(limited_rows, 39)

    def test_shop12_activity_gate_requires_activity9_and_honors_time_bounds(self):
        timestamp = _ts(2026, 10, 25, 12)
        values = {11001: {"activity_list": [
            {"activity_id": 9, "state": 1, "start_time": 0, "stop_time": 0},
        ]}}
        self.assertTrue(shop._activity_available(values, 12, timestamp))
        values[11001]["activity_list"][0]["state"] = 0
        self.assertFalse(shop._activity_available(values, 12, timestamp))
        with self.assertRaisesRegex(ValueError, "activity-provider-missing"):
            shop._activity_available({}, 12, timestamp)

    def test_dynamic_goods_time_window_is_inclusive(self):
        rule = next(
            row for row in rules.SKU_RULES[15].values()
            if row["config"].get("open_time")
        )
        start = shop._datetime_from_config(rule["config"]["open_time"])
        stop = shop._datetime_from_config(rule["config"]["close_time"])
        self.assertTrue(shop._time_available(rule["config"], start))
        self.assertTrue(shop._time_available(rule["config"], stop))
        self.assertFalse(shop._time_available(rule["config"], stop + 1))

    def test_advance_resets_only_month_week_day_cycles_and_preserves_cycle5_deadline(self):
        seed_time = _ts(2026, 10, 25, 12)
        boundary = _ts(2026, 10, 26, 5, 0)
        store_ids = {}
        for shop_id in (10, 11, 13):
            store_ids[shop_id] = _one_goods_per_cycle(shop_id)
        rows = []
        for shop_id, cycle_map in store_ids.items():
            goods_ids = list(cycle_map.values())
            rows.append(_store_goods(
                shop_id, goods_ids, buy_times=7, next_refresh=1794430800,
            ))
        values = {10503: {"timestamp": seed_time},
                  20009: {"shop_item_list": rows}}
        projector = shop.Projector(values)
        projector.advance(boundary)
        after = {
            row["shop_id"]: {good["goods_id"]: good
                             for good in row["goods_list"]}
            for row in projector.values()[20009]["shop_item_list"]
        }
        # Weekly and daily stocks roll at HKT Monday 05:00. Cycle 1 never
        # rolls; cycle 5 keeps the exact server-issued deadline.
        store11 = store_ids[11]
        for cycle, goods_id in store11.items():
            if cycle in (1, 5):
                self.assertEqual(after[11][goods_id]["buy_times"], 7)
            if cycle == 5:
                self.assertEqual(
                    after[11][goods_id]["next_refresh_timestamp"], 1794430800,
                )
        self.assertEqual(after[13][store_ids[13][3]]["buy_times"], 0)
        self.assertEqual(after[13][store_ids[13][3]]["next_refresh_timestamp"],
                         shop._next_period_boundary(boundary, 3))
        self.assertEqual(after[10][store_ids[10][2]]["buy_times"], 7)

    def test_legacy_fixed_batch_observes_all_cycle1_skus_without_regrant(self):
        cycle_rows = _one_goods_per_cycle(11)
        cycle1 = cycle_rows[1]
        cycle5 = cycle_rows[5]
        seed_time = _ts(2026, 10, 25, 12)
        values = {
            10503: {"timestamp": seed_time},
            20009: {"shop_item_list": [
                _store_goods(11, [cycle1, cycle5], next_refresh=1794430800),
            ]},
        }
        projector = shop.Projector(values)
        projector.observe_legacy_transaction({
            "kind": "fixed_shop_purchase", "target_id": 11,
            "items": [{"id": cycle1, "num": 2}, {"id": cycle5, "num": 3}],
            "timestamp": seed_time,
        })
        goods = projector.values()[20009]["shop_item_list"][0]["goods_list"]
        counts = {row["goods_id"]: row["buy_times"] for row in goods}
        self.assertEqual(counts, {cycle1: 2, cycle5: 3})

    def test_rpc_parser_accepts_full_94_sku_shop11_batch(self):
        goods_ids = sorted(rules.SKU_RULES[11])
        request = {
            "shop_id": 11,
            "buy_source": 0,
            "buy_goods_list": [
                {"buy_id": goods_id, "buy_num": 1,
                 "cost_items": [{"id": 1, "num": 1}], "buy_type": 0}
                for goods_id in goods_ids
            ],
        }

        class Connection:
            def _decode_owned_rpc(self, frame, message, code, fields):
                self.asserted = (message, code, fields)
                return request

        parsed = shop._parse_configured_shop_request(Connection(), object())
        self.assertEqual(parsed[0:2], (11, 0))
        self.assertEqual(len(parsed[2]), 94)
        self.assertIsNone(parsed[4])

    def test_shop15_rewards_include_proven_giveback_but_rpc_main_reward_does_not(self):
        transaction = {
            "kind": "configured_shop_purchase", "target_id": 15,
            "items": [{"id": 15000039, "num": 1}],
            "timestamp": 1792921330,
            "request": {"servant_uids": []},
        }
        self.assertEqual(shop._main_rewards_for_items(15, [(15000039, 1)]),
                         [{"id": 104701, "num": 1}])
        self.assertEqual(shop.transaction_rewards(transaction), [
            {"id": 24, "num": 10}, {"id": 104701, "num": 1},
        ])

    def test_level_limit_type6_is_skipped_but_type4_requires_unlocked_hero(self):
        self.assertTrue(shop._level_available({}, {"level_limit": [[6, 99]]}))
        self.assertTrue(shop._level_available(
            {}, {"level_limit": [{"type": 6, "num": 107501}]},
        ))
        own = {"hero_info_list": [{"hero_base_info": {"id": 1001}, "unlock": 1}]}
        self.assertTrue(shop._level_available(own, {"level_limit": [[4, 1001]]}))
        self.assertFalse(shop._level_available(own, {"level_limit": [[4, 1002]]}))

    def test_permanent_owned_skin_or_scene_rejects_before_mutation(self):
        timestamp = _ts(2026, 10, 25, 12)
        cases = [
            (15, 15000001, {
                "hero_info_list": [{
                    "hero_base_info": {"id": 1074}, "unlock": 1,
                    "unlocked_skin": [{"skin_id": 107401, "time": 0}],
                }],
                "piece_list": [],
            }, {"poster_background_list": []}),
            (15, 15010001, {
                "hero_info_list": [], "piece_list": [],
            }, {"poster_background_list": [
                {"id": 6004, "lasted_time": 0, "obtain_time": timestamp},
            ]}),
            (11, 11000030, {
                "hero_info_list": [], "piece_list": [],
            }, {"poster_background_list": [
                {"id": 6003, "lasted_time": 0, "obtain_time": timestamp},
            ]}),
        ]
        for shop_id, goods_id, own, profile in cases:
            with self.subTest(shop_id=shop_id, goods_id=goods_id):
                values = {
                    10503: {"timestamp": timestamp},
                    15009: {"currency_list": [{"id": 24, "num": 1000}]},
                    20009: {"shop_item_list": [
                        _store_goods(shop_id, [goods_id]),
                    ]},
                    32009: profile,
                }
                transaction = {
                    "kind": "configured_shop_purchase", "target_id": shop_id,
                    "items": [{"id": goods_id, "num": 1}],
                    "timestamp": timestamp, "request": {"servant_uids": []},
                }
                balances, sources = {24: 1000, 53014: 1000}, {
                    24: 15009, 53014: 17009,
                }
                before_own = deepcopy(own)
                before_values = deepcopy(values)
                before_balances, before_sources = deepcopy(balances), deepcopy(sources)
                projector = shop.Projector(values)
                before_projected_provider = projector.values()[20009]
                with self.assertRaisesRegex(
                    ValueError, "permanent-asset-already-owned",
                ):
                    projector.apply(transaction, own, values, balances, sources)
                self.assertEqual(own, before_own)
                self.assertEqual(values, before_values)
                self.assertEqual((balances, sources), (before_balances, before_sources))
                self.assertEqual(projector.values()[20009], before_projected_provider)


if __name__ == "__main__":
    unittest.main()
