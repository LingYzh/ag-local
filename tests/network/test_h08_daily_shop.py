from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = ROOT / "tests" / "network"
if str(NETWORK_TESTS) not in sys.path:
    sys.path.insert(0, str(NETWORK_TESTS))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import test_h07_account_snapshot as snapshot_support

from v5_server.business import h08_daily_shop as domain
from v5_server.business import h08_daily_shop_rules as rules
from v5_server.business.h06_session import SCHEMA_SHA256, SessionEvent
from v5_server.business.h07_settings_store import SettingsStoreError
from v5_server.network.codec import Codec, CodecError
from v5_server.network.framing import ClientFrame


_SCHEMA = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
_REFRESH_PRICE_RESEARCH = (
    ROOT / "qa" / "h08-business-expansion-20261025" / "draw-shop"
    / "shop2-refresh-price-research.json"
)
_UTC8 = timezone(timedelta(hours=8))
_NOW = int(datetime(2026, 10, 25, 6, tzinfo=_UTC8).timestamp())
_SAMPLE_IDS = {
    2001007, 2002005, 2003707, 2004745, 2005471, 2006661, 2007004,
    2008006, 2009005, 2011004, 2012017, 2013003, 2014005,
}
_OLD_POSITION_CHOICES = {1: 2001011, 2: 2002002, 7: 2007002,
                         8: 2008005, 9: 2009009}


def _day_boundary(year=2026, month=10, day=26):
    return int(datetime(year, month, day, 5, tzinfo=_UTC8).timestamp())


def _values(now=_NOW, *, refresh_times=0, existing_shop2=True):
    next_refresh = domain._next_boundary(now)
    shops = [
        {"shop_id": 99, "refresh_times": 0, "goods_list": [], "is_need_tag": False},
        {"shop_id": 10, "refresh_times": 0, "goods_list": [], "is_need_tag": False},
    ]
    if existing_shop2:
        shops.append({
            "shop_id": 2,
            "refresh_times": refresh_times,
            "goods_list": [
                {"goods_id": 2100000 + index, "buy_times": index % 2,
                 "next_refresh_timestamp": next_refresh}
                for index in range(13)
            ],
            "is_need_tag": False,
        })
    return {
        10503: {"timestamp": now},
        15009: {"currency_list": [
            {"id": 1, "num": 1000, "time_valid": 0},
            {"id": 2, "num": 30000, "time_valid": 0},
        ]},
        17009: {"material_list": []},
        13009: {"equip_list": []},
        14009: {"piece_list": []},
        58001: {"furnitures": []},
        20009: {"shop_item_list": shops},
    }


def _inventory(values):
    balances, sources = {}, {}
    for item in values[15009]["currency_list"]:
        balances[item["id"]], sources[item["id"]] = item["num"], 15009
    for item in values[17009]["material_list"]:
        balances[item["id"]], sources[item["id"]] = item["num"], 17009
    return balances, sources


def _buy_tx(goods_id, now=_NOW, quantity=1):
    return {
        "kind": "daily_shop_buy", "target_id": 2,
        "items": [{"id": goods_id, "num": quantity}],
        "timestamp": now, "request": {},
    }


def _asset_buy_tx(goods_id, now=_NOW, quantity=1, *, equipment_uids=()):
    return {
        "kind": "daily_shop_assets_buy", "target_id": 2,
        "items": [{"id": goods_id, "num": quantity}],
        "timestamp": now,
        "request": {"servant_uids": [], "equipment_uids": list(equipment_uids)},
    }


def _refresh_tx(now=_NOW):
    return {"kind": "daily_shop_refresh", "target_id": 2,
            "items": [], "timestamp": now, "request": {}}


class _MemoryStore:
    def __init__(self):
        self.state = {"revision": 0, "role_transactions": []}
        self.fail_commit = False
        self._allowed_role_targets = {"equip_lock": set(), "servant_lock": set()}

    def snapshot(self):
        return deepcopy(self.state)

    def commit_role_transaction(self, transaction, *, expected_revision):
        if self.fail_commit or expected_revision != self.state["revision"]:
            raise SettingsStoreError("revision-conflict")
        self.state["role_transactions"].append(deepcopy(transaction))
        self.state["revision"] += 1


class _Plan:
    def __init__(self, values, now=_NOW):
        self._values = deepcopy(values)
        self._seed = {"records": [
            {"command": command, "values": deepcopy(value)}
            for command, value in values.items()
        ]}
        self._now_value = now
        self._settings_store = _MemoryStore()
        self._role_transactions_enabled = True
        self._balances, self._sources = _inventory(values)
        self._codec = Codec(_SCHEMA.read_bytes(), SCHEMA_SHA256)

    def _now(self):
        return self._now_value

    def _daily_sign_snapshot(self, now, settings, *, include_role_transactions=True):
        return domain._logical_day(now), [], dict(self._balances), dict(self._sources)

    def _role_projection(self, now, settings, balances, sources, *,
                         provider_overlays=None, provider_commands=None):
        from v5_server.business.h07_gear_rpc import (
            accept_provider_updates, preview_values_with_balances,
            replay_provider_values,
        )
        projector = domain.Projector(self._values)
        secondary_projectors = {}
        own = deepcopy(self._values.get(14009, {}))
        next_balances, next_sources = dict(balances), dict(sources)
        rewards = []
        for transaction in settings.get("role_transactions", []):
            if transaction.get("kind") in domain.TRANSACTION_KINDS:
                transaction_values = replay_provider_values(
                    self._values, secondary_projectors,
                )
                if transaction.get("kind") == "daily_shop_assets_buy":
                    transaction_values = preview_values_with_balances(
                        transaction_values, next_balances, next_sources,
                    )
                rewards.append(projector.apply(
                    transaction, own, transaction_values,
                    next_balances, next_sources,
                ))
                accept_provider_updates(domain, projector, secondary_projectors)
            else:
                rewards.append([])
        projector.advance(now)
        if provider_overlays is not None:
            projector.render_into(provider_overlays)
            for secondary in secondary_projectors.values():
                secondary.render_into(provider_overlays)
        return own, next_balances, next_sources, rewards

    def _save_setting(self, kind, *values):
        if kind != "role_transaction":
            raise AssertionError(kind)
        transaction, revision = values
        self._settings_store.commit_role_transaction(
            transaction, expected_revision=revision,
        )


class _Connection:
    def __init__(self, plan):
        self._plan = plan
        self._last_request_index = 0
        self._last_ack = 0
        self._next_server_index = 1
        self._highest_server_index = 0
        self._events = []

    def _decode_owned_rpc(self, frame, message, code, fields, repeated_fields=None):
        request = self._plan._codec.decode(message, frame.body)
        repeated = set() if repeated_fields is None else set(repeated_fields)
        if (set(request) - fields or fields - set(request) - repeated):
            raise ValueError(code)
        for field in repeated:
            request.setdefault(field, [])
        return request

    @staticmethod
    def _server_frame(command, body, server_index, *, index):
        return SimpleNamespace(command=command, body=body,
                               server_index=server_index, index=index)

    def _encode_owned_rpc_reply(self, frame, response_command, response_message,
                                event_code, *, setting=None, response_values=None,
                                notifications=None):
        pushes = [] if notifications is None else notifications
        prepared = []
        for offset, (command, message, values) in enumerate(pushes):
            body = self._plan._codec.encode(message, values)
            prepared.append(self._server_frame(
                command, body, self._next_server_index + offset, index=0,
            ))
        body = self._plan._codec.encode(response_message, response_values)
        response_index = self._next_server_index + len(prepared)
        response = self._server_frame(
            response_command, body, response_index, index=frame.index,
        )
        if setting is not None:
            kind, values = setting
            self._plan._save_setting(kind, *values)
        self._last_request_index = frame.index
        self._last_ack = frame.server_index
        self._highest_server_index = response_index
        self._next_server_index = response_index + 1
        self._events.append(SessionEvent("initialization", frame.command, event_code))
        return (*prepared, response)


class DailyShopRulesTests(unittest.TestCase):
    def test_frozen_table_covers_legacy_rows_and_all_unconditional_asset_slots(self):
        from collections import Counter

        self.assertEqual(len(rules.SHOP_RULES), 1975)
        self.assertEqual(len(rules._ROWS), 59)
        self.assertEqual(len(rules._ASSET_ROWS), 1916)
        self.assertEqual(Counter(row["reward_type"] for row in rules.SHOP_RULES.values()),
                         {6: 59, 7: 1824, 3: 92})
        self.assertEqual(set(rules.POSITIONS), {1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 13, 14})
        self.assertEqual(set(rules.FILTERED_POSITION_REASONS), {10})
        self.assertEqual(set(domain.TRANSACTION_KINDS), {
            "daily_shop_assets_buy", "daily_shop_buy", "daily_shop_refresh",
        })
        self.assertEqual(domain.TASK_TRANSACTION_KINDS, frozenset({"daily_shop_assets_buy"}))
        self.assertTrue(domain.NO_TASK_EFFECT)
        self.assertTrue(domain.REPLAY_TASK_STATE)
        self.assertEqual(domain.RPC_SPECS, {})
        self.assertEqual(rules.CONFIGURED_REFRESH_LIMIT, 20)
        price_evidence = json.loads(_REFRESH_PRICE_RESEARCH.read_text(encoding="utf-8"))
        self.assertEqual(
            rules.REFRESH_PRICE_SOURCE_SHA256,
            price_evidence["provenance"]["assets"]["GameCurrencyBuySetting.lua"]["sha256"],
        )
        self.assertEqual(rules.REFRESH_PRICE_SOURCE, "GameCurrencyBuySetting.lua")
        expected_prices = tuple(
            row["shop_money_refresh"]
            for row in price_evidence["refresh_pricing"]["price_by_refresh_count"]
        )
        self.assertEqual(rules.MANUAL_REFRESH_COST_ID, 1)
        self.assertEqual(rules.MANUAL_REFRESH_COST_BY_COUNT, expected_prices)
        self.assertEqual(rules.MANUAL_REFRESH_COST_BY_COUNT,
                         (10, 10, 20, 20, 30, 30, 40, 40) + (50,) * 12)
        for row in rules.SHOP_RULES.values():
            self.assertEqual(row["shop_id"], 2)
            self.assertEqual(row["refresh_cycle"], 4)
            self.assertEqual(row["shop_refresh"], 1)
            self.assertIn(row["cost_id"], (1, 2))
            self.assertEqual(row["cost_provider"], 15009)
            self.assertGreater(row["cost_num"], 0)
            self.assertEqual(row["reward_provider"], {
                3: 14009, 6: 17009, 7: 13009,
            }[row["reward_type"]])
        self.assertEqual(
            rules.SOURCE_SHA256["ShopCfg2.lua"],
            "7db074971db4146e5450312c14f89f9d6958f532ac3c0d11b9b17d8b1e5f00ba",
        )

    def test_domain_is_disabled_when_seed_has_no_unique_shop2(self):
        self.assertEqual(domain.allowed_targets(_values(existing_shop2=False)), {})
        duplicate = _values()
        duplicate[20009]["shop_item_list"].append(
            deepcopy(duplicate[20009]["shop_item_list"][-1])
        )
        self.assertEqual(domain.allowed_targets(duplicate), {})
        self.assertEqual(domain.allowed_targets({}), {})
        self.assertEqual(set(domain.allowed_targets(_values())), set(domain.TRANSACTION_KINDS))

    def test_seed_values_merge_all_chapter_and_daily_battle_chunks(self):
        plan = _Plan(_values())
        chapter_chunks = [
            {"command": 24009, "values": {"user_chapter_list": [
                {"id": 1030007, "clear_times": 1},
            ]}},
            {"command": 24009, "values": {"user_chapter_list": [
                {"id": 1030102, "clear_times": 1},
            ]}},
        ]
        battle_chunks = [
            {"command": 25009, "values": {"daily_battle_list": [
                {"id": 4010101, "clear_times": 1},
            ]}},
            {"command": 25009, "values": {"daily_battle_list": [
                {"id": 4020101, "clear_times": 1},
            ]}},
        ]
        original = deepcopy(chapter_chunks + battle_chunks)
        plan._seed["records"].extend(chapter_chunks + battle_chunks)

        merged = domain._seed_values(plan)

        self.assertEqual(
            [row["id"] for row in merged[24009]["user_chapter_list"]],
            [1030007, 1030102],
        )
        self.assertEqual(
            [row["id"] for row in merged[25009]["daily_battle_list"]],
            [4010101, 4020101],
        )
        self.assertEqual(chapter_chunks + battle_chunks, original)

    def test_intents_are_canonical_and_never_carry_prices_stock_or_rewards(self):
        good = _buy_tx(2002002)
        domain.validate_intent(good)
        domain.validate_intent(_refresh_tx())
        for mutation in (
            {"client_price": 1}, {"stock": [2002002]},
            {"selected_reward": 40102},
        ):
            bad = deepcopy(good)
            bad["request"].update(mutation)
            with self.subTest(extra=mutation), self.assertRaisesRegex(ValueError, "intent-invalid"):
                domain.validate_intent(bad)
        bad = deepcopy(good)
        bad["items"][0]["num"] = True
        with self.assertRaisesRegex(ValueError, "buy-intent-invalid"):
            domain.validate_intent(bad)
        bad = deepcopy(good)
        bad["items"][0]["id"] = 2009999
        with self.assertRaisesRegex(ValueError, "buy-intent-invalid"):
            domain.validate_intent(bad)

    def test_initial_stock_uses_seeded_weighted_candidates_and_partial_merge(self):
        source = _values()
        original = deepcopy(source)
        first = domain.Projector(source)
        second = domain.Projector(source)
        first.advance(_NOW)
        second.advance(_NOW)
        shop = first.shop_info
        self.assertEqual(len(shop["goods_list"]), 13)
        ids = [row["goods_id"] for row in shop["goods_list"]]
        self.assertEqual(ids, [row["goods_id"] for row in second.shop_info["goods_list"]])
        self.assertTrue(set(ids).isdisjoint(_SAMPLE_IDS))
        self.assertEqual({rules.SHOP_RULES[ident]["position"] for ident in ids}, set(rules.POSITIONS))
        self.assertEqual(
            {position: domain._seeded_candidate(first._cycle_day, 0, position)["goods_id"]
             for position in _OLD_POSITION_CHOICES},
            _OLD_POSITION_CHOICES,
        )
        self.assertEqual(len({row["next_refresh_timestamp"] for row in shop["goods_list"]}), 1)
        self.assertEqual(len(first._provider["shop_item_list"]), 1)
        self.assertEqual(source, original)

        merged_values = {20009: deepcopy(source[20009])}
        domain.merge_provider(merged_values[20009], first._provider)
        self.assertEqual([row["shop_id"] for row in merged_values[20009]["shop_item_list"]],
                         [99, 10, 2])
        self.assertEqual(source[20009]["shop_item_list"][2]["goods_list"][0]["goods_id"], 2100000)
        self.assertEqual(len(domain.merge_provider({}, first._provider)["shop_item_list"]), 1)

        duplicate = deepcopy(source[20009])
        duplicate["shop_item_list"].append(deepcopy(duplicate["shop_item_list"][-1]))
        with self.assertRaisesRegex(ValueError, "shop-state-duplicate"):
            domain.merge_provider(duplicate, first._provider)

    def test_purchase_uses_frozen_cost_and_limit_and_is_atomic(self):
        source = _values()
        original = deepcopy(source)
        projector = domain.Projector(source)
        projector.advance(_NOW)
        own = {}
        balances, sources = _inventory(source)
        transaction = _buy_tx(2002002)
        # For this pinned seed and cycle, position 2 selects the three-per-day SKU.
        self.assertIn(2002002, {row["goods_id"] for row in projector.shop_info["goods_list"]})
        rewards = projector.apply(transaction, own, source, balances, sources)
        self.assertEqual(rewards, [{"id": 40202, "num": 1}])
        self.assertEqual(balances[2], 29200)
        self.assertEqual(balances[40202], 1)
        self.assertEqual(sources[40202], 17009)
        self.assertEqual(next(row["buy_times"] for row in projector.shop_info["goods_list"]
                             if row["goods_id"] == 2002002), 1)
        projector.apply(transaction, own, source, balances, sources)
        projector.apply(transaction, own, source, balances, sources)
        before = (deepcopy(projector._provider), dict(balances), dict(sources))
        with self.assertRaisesRegex(ValueError, "purchase-limit"):
            projector.apply(transaction, own, source, balances, sources)
        self.assertEqual((projector._provider, balances, sources), before)
        self.assertEqual(source, original)

    def test_asset_preview_routes_four_star_equipment_and_fragments_without_rng(self):
        from v5_server.business import h08_item_grant_rules as item_rules

        source = _values()
        projector = domain.Projector(source)
        projector.advance(_NOW)
        equipment_id = 2003195
        equipment_rule = rules.SHOP_RULES[equipment_id]
        self.assertEqual(equipment_rule["reward_type"], 7)
        trial, own, costs, rewards = projector.preview(
            _asset_buy_tx(equipment_id, equipment_uids=[77]),
            deepcopy(source[14009]), source,
        )
        self.assertEqual(costs, {2: 12000})
        self.assertEqual(rewards, [{"id": equipment_rule["reward_id"], "num": 1}])
        self.assertEqual(trial._provider_updates[13009]["equip_list"][0]["equip_id"], 77)
        self.assertEqual(trial._grant_notifications[0][2]["equip_list"][0]["equip_id"], 77)
        self.assertEqual(own, source[14009])

        fragment_projector = domain.Projector(source)
        fragment_projector.advance(_NOW)
        fragment_id = 2011012
        fragment_rule = rules.SHOP_RULES[fragment_id]
        self.assertEqual(fragment_rule["reward_type"], 3)
        fragment_trial, fragment_own, fragment_costs, fragment_rewards = fragment_projector.preview(
            _asset_buy_tx(fragment_id), deepcopy(source[14009]), source,
        )
        hero_id = item_rules.ITEM_RULES[fragment_rule["reward_id"]]["hero_id"]
        self.assertEqual(fragment_costs, {2: 8000})
        self.assertEqual(fragment_rewards, [{"id": fragment_rule["reward_id"], "num": 1}])
        self.assertEqual(fragment_own["piece_list"], [{"id": hero_id, "num": 1}])
        self.assertEqual(fragment_trial._provider_updates, {})
        self.assertEqual(fragment_trial._grant_notifications[0][2]["normal_items"], [
            {"id": fragment_rule["reward_id"], "num": 1},
        ])

    def test_legacy_shop_intents_do_not_backfill_gold_task_progress(self):
        from v5_server.business.h07_task_rewards import TaskProjector

        source = _values()
        source[28001] = {"assignment_list": [
            {"id": 100014, "progress": 49000, "complete_flag": 0,
             "expired_timestamp": 0},
            {"id": 81006, "progress": 49000, "complete_flag": 0,
             "expired_timestamp": 0},
            {"id": 6005, "progress": 0, "complete_flag": 0,
             "expired_timestamp": 0},
        ]}
        projector = TaskProjector(source)
        old_buy_changes = projector.observe_transaction(_buy_tx(2002002))
        self.assertEqual(old_buy_changes, [])
        self.assertEqual(projector.tasks[100014]["progress"], 49000)
        self.assertEqual(projector.tasks[81006]["progress"], 49000)
        self.assertEqual(projector.tasks[6005]["progress"], 0)

        projector = TaskProjector(source)
        refresh_changes = projector.observe_transaction(_refresh_tx())
        self.assertEqual(refresh_changes, [])
        self.assertEqual(projector.tasks[100014]["progress"], 49000)
        self.assertEqual(projector.tasks[81006]["progress"], 49000)

        projector = TaskProjector(source)
        new_buy_changes = projector.observe_transaction(_asset_buy_tx(2002002))
        self.assertEqual({row["id"] for row in new_buy_changes}, {100014, 81006, 6005})
        self.assertEqual(projector.tasks[100014]["progress"], 49800)
        self.assertEqual(projector.tasks[81006]["progress"], 49800)
        self.assertEqual(projector.tasks[6005]["progress"], 1)

    def test_insufficient_wallet_and_unselected_goods_do_not_mutate_any_state(self):
        source = _values()
        projector = domain.Projector(source)
        projector.advance(_NOW)
        own = {"untouched": True}
        balances = {1: 100, 2: 799}
        sources = {1: 15009, 2: 15009}
        before = (deepcopy(projector._provider), deepcopy(own), dict(balances), dict(sources))
        with self.assertRaisesRegex(ValueError, "currency-insufficient"):
            projector.apply(_buy_tx(2002002), own, source, balances, sources)
        self.assertEqual((projector._provider, own, balances, sources), before)
        current = {row["goods_id"] for row in projector.shop_info["goods_list"]}
        unselected = next(
            row["goods_id"] for row in rules.RULES_BY_POSITION[3]
            if row["goods_id"] not in current
        )
        bad = _buy_tx(unselected)
        with self.assertRaisesRegex(ValueError, "good-not-in-current-stock"):
            projector.apply(bad, own, source, balances, sources)
        self.assertEqual((projector._provider, own, balances, sources), before)

    def test_all_twenty_manual_refresh_prices_and_twenty_first_is_atomic_refusal(self):
        source = _values()
        projector = domain.Projector(source)
        projector.advance(_NOW)
        before_ids = [row["goods_id"] for row in projector.shop_info["goods_list"]]
        own = {}
        balances, sources = _inventory(source)
        spent = 0
        for count, price in enumerate(rules.MANUAL_REFRESH_COST_BY_COUNT):
            self.assertEqual(projector.apply(
                _refresh_tx(_NOW + count), own, source, balances, sources,
            ), [])
            spent += price
            self.assertEqual(balances[1], 1000 - spent)
            self.assertEqual(projector.shop_info["refresh_times"], count + 1)
        after_ids = [row["goods_id"] for row in projector.shop_info["goods_list"]]
        self.assertNotEqual(before_ids, after_ids)
        before = (deepcopy(projector._provider), dict(balances), dict(sources))
        with self.assertRaisesRegex(ValueError, "refresh-limit"):
            projector.apply(_refresh_tx(_NOW + 20), own, source, balances, sources)
        self.assertEqual((projector._provider, balances, sources), before)

    def test_daily_boundary_resets_stock_purchase_counts_and_refresh_count(self):
        before_boundary = int(datetime(2026, 10, 25, 4, 59, tzinfo=_UTC8).timestamp())
        boundary = _day_boundary(2026, 10, 25)
        source = _values(before_boundary)
        projector = domain.Projector(source)
        projector.advance(before_boundary)
        active_id = projector.shop_info["goods_list"][0]["goods_id"]
        rule = rules.SHOP_RULES[active_id]
        balances, sources = _inventory(source)
        projector.apply(_buy_tx(active_id, before_boundary), {}, source, balances, sources)
        self.assertEqual(next(row["buy_times"] for row in projector.shop_info["goods_list"]
                             if row["goods_id"] == active_id), 1)
        projector.apply(_refresh_tx(before_boundary), {}, source, balances, sources)
        projector.apply(_refresh_tx(before_boundary + 1), {}, source, balances, sources)
        before_boundary_refresh_balance = balances[1]
        self.assertEqual(projector.shop_info["refresh_times"], 2)
        projector.advance(boundary - 1)
        self.assertEqual(projector.shop_info["refresh_times"], 2)
        projector.advance(boundary)
        next_shop = projector.shop_info
        self.assertEqual(next_shop["refresh_times"], 0)
        self.assertEqual({row["buy_times"] for row in next_shop["goods_list"]}, {0})
        self.assertEqual({row["next_refresh_timestamp"] for row in next_shop["goods_list"]},
                         {_day_boundary(2026, 10, 26)})
        projector.apply(_refresh_tx(boundary), {}, source, balances, sources)
        self.assertEqual(balances[1], before_boundary_refresh_balance - 10)
        self.assertEqual(projector.shop_info["refresh_times"], 1)
        self.assertEqual(rule["position"], rules.SHOP_RULES[active_id]["position"])
        projector.advance(boundary + 3 * 86400)
        self.assertEqual(projector.shop_info["refresh_times"], 0)
        self.assertEqual({row["next_refresh_timestamp"] for row in projector.shop_info["goods_list"]},
                         {domain._next_boundary(boundary + 3 * 86400)})


class DailyShopRpcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA.read_bytes(), SCHEMA_SHA256)

    def _connection(self):
        plan = _Plan(_values())
        return _Connection(plan)

    def _frame(self, connection, command, request, index=1):
        message = f"p{command // 1000}_pb.cs_{command}"
        return ClientFrame(command, index, 0, self.codec.encode(message, request), 8)

    def _decode(self, connection, frame):
        return [
            (part.command, part.index, part.server_index,
             self.codec.decode({
                 17023: "p17_pb.sc_17023", 20005: "p20_pb.sc_20005",
                 20013: "p20_pb.sc_20013", 20015: "p20_pb.sc_20015",
                 20017: "p20_pb.sc_20017", 28007: "p28_pb.sc_28007",
             }[part.command], part.body))
            for part in domain.handle_daily_shop_rpc(connection, frame)
        ]

    def test_shop2_purchase_uses_real_schema_and_commits_only_canonical_intent(self):
        connection = self._connection()
        request = {
            "buy_goods_list": [{"buy_id": 2002002, "buy_num": 1,
                                "cost_items": [{"id": 2, "num": 800}], "buy_type": 0}],
            "shop_id": 2, "buy_source": 0,
        }
        decoded = self._decode(connection, self._frame(connection, 20012, request))
        self.assertEqual([row[0] for row in decoded], [17023, 20013])
        self.assertNotIn(20005, [row[0] for row in decoded])
        self.assertEqual(decoded[-1][3], {
            "result": 0, "give_items": [{"id": 40202, "num": 1}],
            "cost_items": [{"id": 2, "num": 800}],
        })
        committed = connection._plan._settings_store.state["role_transactions"]
        self.assertEqual(len(committed), 1)
        self.assertEqual(committed[0], _asset_buy_tx(2002002))
        self.assertEqual(connection._plan._settings_store.state["revision"], 1)
        queried = self._decode(connection, self._frame(
            connection, 20016, {}, index=2,
        ))
        self.assertEqual([row[0] for row in queried], [20005, 20017])
        queried_shop = queried[0][3]["changed_shop_info"]
        self.assertEqual(queried_shop["shop_id"], 2)
        self.assertEqual(len(queried_shop["goods_list"]), 13)
        self.assertEqual(next(row["buy_times"] for row in queried_shop["goods_list"]
                              if row["goods_id"] == 2002002), 1)

    def test_equipment_shop_buy_reserves_uid_and_merges_grant_with_absolute_wallet_push(self):
        connection = self._connection()
        request = {
            "buy_goods_list": [{
                "buy_id": 2003195, "buy_num": 1,
                "cost_items": [{"id": 2, "num": 12000}], "buy_type": 0,
            }],
            "shop_id": 2, "buy_source": 0,
        }
        decoded = self._decode(connection, self._frame(connection, 20012, request))
        self.assertEqual([row[0] for row in decoded], [17023, 20013])
        notification = decoded[0][3]
        self.assertEqual(notification["equip_list"][0]["equip_id"], 1)
        self.assertEqual(notification["normal_items"], [{"id": 2, "num": 18000}])
        self.assertEqual(decoded[-1][3], {
            "result": 0, "give_items": [{"id": 420022, "num": 1}],
            "cost_items": [{"id": 2, "num": 12000}],
        })
        transaction, = connection._plan._settings_store.state["role_transactions"]
        self.assertEqual(transaction, _asset_buy_tx(2003195, equipment_uids=[1]))

        overlays = {}
        connection._plan._role_projection(
            _NOW, connection._plan._settings_store.snapshot(),
            *connection._plan._daily_sign_snapshot(_NOW, {}, include_role_transactions=False)[2:],
            provider_overlays=overlays,
        )
        self.assertEqual(overlays[13009]["equip_list"][0]["equip_id"], 1)

    def test_asset_buy_pushes_one_task_progress_update_and_refresh_does_not(self):
        connection = self._connection()
        task_rows = [
            {"id": task_id, "progress": progress, "complete_flag": 0,
             "expired_timestamp": 0}
            for task_id, progress in ((6005, 0), (100014, 49000), (81006, 49000))
        ]
        task_provider = {"assignment_list": task_rows}
        connection._plan._values[28001] = deepcopy(task_provider)
        connection._plan._seed["records"].append(
            {"command": 28001, "values": deepcopy(task_provider)},
        )
        purchase = {
            "buy_goods_list": [{"buy_id": 2002002, "buy_num": 1,
                                "cost_items": [{"id": 2, "num": 800}], "buy_type": 0}],
            "shop_id": 2, "buy_source": 0,
        }
        bought = self._decode(connection, self._frame(connection, 20012, purchase))
        self.assertEqual([row[0] for row in bought], [17023, 28007, 20013])
        self.assertEqual(bought[1][3]["progress_list"], [
            {"id": 6005, "progress": 1, "complete_flag": 0,
             "expired_timestamp": 0},
            {"id": 81006, "progress": 49800, "complete_flag": 0,
             "expired_timestamp": 0},
            {"id": 100014, "progress": 49800, "complete_flag": 0,
             "expired_timestamp": 0},
        ])

        refreshed = self._decode(connection, self._frame(
            connection, 20014, {"shop_id": 2}, index=2,
        ))
        self.assertNotIn(28007, [row[0] for row in refreshed])

    def test_manual_refresh_pushes_wallet_and_single_shop_info_without_client_choice(self):
        connection = self._connection()
        decoded = self._decode(connection, self._frame(connection, 20014, {"shop_id": 2}))
        self.assertEqual([row[0] for row in decoded], [17023, 20005, 20015])
        self.assertEqual(decoded[0][3]["normal_items"], [{"id": 1, "num": 990}])
        self.assertEqual(decoded[-1][3], {"result": 0})
        committed = connection._plan._settings_store.state["role_transactions"]
        self.assertEqual(committed, [_refresh_tx()])
        self.assertEqual(decoded[1][3]["changed_shop_info"]["refresh_times"], 1)

    def test_rpc_refreshes_charge_full_price_table_and_refuse_attempt_21_without_write(self):
        connection = self._connection()
        balance = 1000
        spent = 0
        for count, price in enumerate(rules.MANUAL_REFRESH_COST_BY_COUNT):
            decoded = self._decode(connection, self._frame(
                connection, 20014, {"shop_id": 2}, index=count + 1,
            ))
            self.assertEqual([row[0] for row in decoded], [17023, 20005, 20015])
            spent += price
            balance -= price
            self.assertEqual(decoded[0][3]["normal_items"], [{"id": 1, "num": balance}])
            self.assertEqual(decoded[1][3]["changed_shop_info"]["refresh_times"], count + 1)
            self.assertEqual(decoded[-1][3], {"result": 0})
        self.assertEqual(spent, 800)
        state_before = deepcopy(connection._plan._settings_store.state)
        denied = self._decode(connection, self._frame(
            connection, 20014, {"shop_id": 2}, index=21,
        ))
        self.assertEqual(denied, [(20015, 21, 61, {"result": 2})])
        self.assertEqual(connection._plan._settings_store.state, state_before)
        queried = self._decode(connection, self._frame(
            connection, 20016, {}, index=22,
        ))
        self.assertEqual([row[0] for row in queried], [20005, 20017])
        self.assertEqual(queried[0][3]["changed_shop_info"]["refresh_times"], 20)

    def test_20016_is_read_only_and_returns_only_shop2_wrapper(self):
        connection = self._connection()
        decoded = self._decode(connection, self._frame(connection, 20016, {}))
        self.assertEqual([row[0] for row in decoded], [20005, 20017])
        self.assertEqual(decoded[-1][3], {"timestamp": _NOW, "result": 0})
        self.assertEqual(connection._plan._settings_store.state["role_transactions"], [])
        self.assertEqual(connection._plan._settings_store.state["revision"], 0)
        self.assertEqual(decoded[0][3]["changed_shop_info"]["shop_id"], 2)

    def test_unknown_shop_and_mismatched_cost_are_no_write_business_rejections(self):
        connection = self._connection()
        unknown = self._frame(connection, 20012, {
            "buy_goods_list": [], "shop_id": 10, "buy_source": 0,
        })
        self.assertIsNone(domain.handle_daily_shop_rpc(connection, unknown))
        bad = self._frame(connection, 20012, {
            "buy_goods_list": [{"buy_id": 2002002, "buy_num": 1,
                                "cost_items": [{"id": 2, "num": 799}], "buy_type": 0}],
            "shop_id": 2, "buy_source": 0,
        })
        result = self._decode(connection, bad)
        self.assertEqual(result, [(20013, 1, 1, {"result": 2})])
        self.assertEqual(connection._plan._settings_store.state["role_transactions"], [])
        self.assertEqual(connection._next_server_index, 2)

    def test_encoding_and_cas_failures_do_not_write_a_partial_transaction(self):
        connection = self._connection()
        request = {
            "buy_goods_list": [{"buy_id": 2002002, "buy_num": 1,
                                "cost_items": [{"id": 2, "num": 800}], "buy_type": 0}],
            "shop_id": 2, "buy_source": 0,
        }
        frame = self._frame(connection, 20012, request)
        original = connection._plan._codec.encode
        def fail_response(message, values):
            if message == "p20_pb.sc_20013":
                raise CodecError("synthetic")
            return original(message, values)
        with patch.object(connection._plan._codec, "encode", side_effect=fail_response):
            with self.assertRaises(CodecError):
                domain.handle_daily_shop_rpc(connection, frame)
        self.assertEqual(connection._plan._settings_store.state["role_transactions"], [])
        self.assertEqual(connection._last_request_index, 0)

        connection = self._connection()
        connection._plan._settings_store.fail_commit = True
        result = self._decode(connection, self._frame(connection, 20014, {"shop_id": 2}))
        self.assertEqual(result[-1][3], {"result": 2})
        self.assertEqual(connection._plan._settings_store.state["role_transactions"], [])
        self.assertEqual(connection._plan._settings_store.state["revision"], 0)

    def test_real_owned_connection_routes_business_refusal_and_heartbeat_survives(self):
        snapshot_support.H07OwnAccountSnapshotTests.setUpClass()
        fixture = snapshot_support.H07OwnAccountSnapshotTests(methodName="runTest")
        fixture.setUp()
        connection = fixture._authenticated_game()
        connection.handle(ClientFrame(10200, 0, 0, b"", 8))
        fixture.plan._role_transactions_enabled = True
        seed_before = deepcopy(fixture.plan._seed)

        request = {"shop_id": 2, "buy_source": 1}
        frame = ClientFrame(
            20012, 1, connection._highest_server_index,
            fixture.codec.encode("p20_pb.cs_20012", request), 8,
        )
        response, = connection.handle(frame)
        self.assertEqual((response.command, response.index), (20013, 1))
        self.assertEqual(fixture.codec.decode("p20_pb.sc_20013", response.body), {"result": 2})
        self.assertEqual(connection.state, "initialized")
        self.assertEqual(fixture.plan._seed, seed_before)

        beat = ClientFrame(
            10050, 0, connection._highest_server_index,
            fixture.codec.encode("p10_pb.cs_10050", {"need_request": 1}), 8,
        )
        heartbeat, = connection.handle(beat)
        self.assertEqual(heartbeat.command, 10051)
        self.assertEqual(connection.state, "initialized")


if __name__ == "__main__":
    unittest.main()
