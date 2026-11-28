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
    def test_sql_engraving_purchase_reuses_the_candidate_grant_and_wallet(self):
        from unittest.mock import patch

        from tests.network.test_h09_rogueteam_run_sql import _borrow_policy10_fixture

        fx = _borrow_policy10_fixture(self)
        plan = fx.plan
        runtime = plan._sqlite_runtime
        runtime.role_state["balances"][41002] = 100
        runtime.role_state["sources"][41002] = 17009
        runtime.role_checkpoint.clear()
        checkpoint = runtime.role_checkpoint
        reused = []
        real_reuse = checkpoint.reuse_role_preview

        def record_reuse(settings, now):
            result = real_reuse(settings, now)
            reused.append(result)
            return result

        real_preview = shop.Projector._preview
        previewed_shop_ids = []

        def count_purchase_preview(projector, transaction, *args, **kwargs):
            if kwargs.get("settle_wallet", True):
                previewed_shop_ids.append(transaction["target_id"])
            return real_preview(projector, transaction, *args, **kwargs)

        before = fx.auth.summary(plan)
        before_revision = plan._settings_store.snapshot()["revision"]
        with patch.object(
            shop.Projector, "_preview", autospec=True,
            side_effect=count_purchase_preview,
        ), patch.object(
            checkpoint, "reuse_role_preview", side_effect=record_reuse,
        ), patch.object(plan, "_role_projection", wraps=plan._role_projection) as projections:
            response, frames, _request = fx.call(20012, {
                "shop_id": 32,
                "buy_source": 0,
                "buy_goods_list": [{
                    "buy_id": 32000015,
                    "buy_num": 1,
                    "cost_items": [{"id": 41002, "num": 15}],
                    "buy_type": 0,
                }],
            })

        self.assertEqual(response["result"], 0)
        self.assertEqual(response["give_items"], [{"id": 540003, "num": 1}])
        self.assertEqual(response["cost_items"], [{"id": 41002, "num": 15}])
        self.assertEqual([frame.command for frame in frames].count(20013), 1)
        self.assertEqual(reused, [True])
        self.assertEqual(previewed_shop_ids, [32])
        self.assertFalse(any(13009 in (call.kwargs.get("provider_commands") or ())
                             for call in projections.call_args_list))

        settings = plan._settings_store.snapshot()
        transaction = settings["role_transactions"][-1]
        equipment_uids = transaction["request"]["equipment_uids"]
        self.assertEqual(len(equipment_uids), 1)
        equip_uid = equipment_uids[0]
        self.assertEqual(transaction["target_id"], 32)
        self.assertEqual(transaction["timestamp"], fx.auth.NOW)
        self.assertEqual(plan._settings_store.snapshot()["revision"], before_revision + 1)
        self.assertEqual(
            fx.auth.summary(plan)["heads"]["role"],
            before["heads"]["role"] + 1,
        )
        self.assertEqual(runtime.role_state["prior_time"], fx.auth.NOW)
        self.assertEqual(runtime.role_state["balances"][41002], 85)
        self.assertEqual(runtime.role_state["sources"][41002], 17009)

        equipment_owner = runtime.role_state["gear_projectors"][13009]
        equipment_rows = equipment_owner._provider["equip_list"]
        purchased = [row for row in equipment_rows if row["equip_id"] == equip_uid]
        self.assertEqual(len(purchased), 1)
        self.assertEqual(purchased[0]["prefab_id"], 540003)

        # Rebuild the read checkpoint at the committed ledger boundary. The
        # purchase remains applied once, with its wallet and owner intact.
        checkpoint.clear()
        balances, sources = plan._sqlite_runtime.daily_wallet(fx.auth.NOW, settings)[1:]
        own, replayed_balances, replayed_sources, row_rewards = plan._role_projection(
            fx.auth.NOW, settings, balances, sources,
        )
        self.assertEqual(replayed_balances[41002], 85)
        self.assertEqual(replayed_sources[41002], 17009)
        self.assertEqual(sum(row["equip_id"] == equip_uid for row in
                             plan._sqlite_runtime.role_checkpoint._entry[3]
                             ["gear_projectors"][13009]._provider["equip_list"]), 1)
        self.assertEqual(row_rewards[-1], [{"id": 540003, "num": 1}])
        self.assertEqual(plan._sqlite_runtime.role_checkpoint._entry[3]["prior_time"], fx.auth.NOW)
        self.assertIsInstance(own, dict)

    def test_engraving_quote_projects_pending_role_facts_in_same_commit(self):
        from unittest.mock import patch
        from tests.network.test_h09_rogueteam_run_sql import _borrow_policy10_fixture
        from v5_server.business import h08_profile

        fixture = _borrow_policy10_fixture(self)
        plan = fixture.plan
        store = plan._settings_store
        runtime = plan._sqlite_runtime
        runtime.role_state["balances"][41002] = 100
        runtime.role_state["sources"][41002] = 17009
        runtime.role_checkpoint.clear()
        original_maintenance = store._maintenance_candidate
        before = runtime.store.heads["role"].count

        def stage_pending(token, now, command):
            original_maintenance(token, now, command)
            if command == 20012:
                history = token["candidate"]["role_transactions"]
                history.append(h08_profile.make_transaction(12030, {"month": 3, "day": 1}, now))
                token["maintenance"] = history.pending

        with patch.object(store, "_maintenance_candidate", side_effect=stage_pending), \
                patch.object(plan, "_role_projection", wraps=plan._role_projection) as projections:
            reply, _, _ = fixture.call(20012, {
                "shop_id": 32, "buy_source": 0, "buy_goods_list": [{
                    "buy_id": 32000015, "buy_num": 1, "buy_type": 0,
                    "cost_items": [{"id": 41002, "num": 15}],
                }],
            })
        self.assertEqual(reply["result"], 0)
        self.assertTrue(any(13009 in (call.kwargs.get("provider_commands") or ())
                            for call in projections.call_args_list))
        rows = list(runtime.store.read_history(runtime.store.heads["role"], before, 2))
        self.assertEqual([row["kind"] for row in rows], ["profile_birthday", "configured_shop_purchase"])
        self.assertEqual(runtime.role_state["balances"][41002], 85)

    def test_shared_engraving_preview_reuses_unchanged_own_and_transfers_equipment(self):
        from unittest.mock import patch

        from v5_server.business import h07_gear_rpc
        from v5_server.business import h08_item_grants

        timestamp = _ts(2026, 11, 19)
        own = {"hero_info_list": [], "piece_list": [], "archives": []}
        equipment_provider = {"equip_list": []}
        values = {
            10503: {"timestamp": timestamp},
            13009: equipment_provider,
            20009: {"shop_item_list": []},
        }
        transaction = {
            "kind": "configured_shop_purchase", "target_id": 32,
            "items": [{"id": 32000015, "num": 1}],
            "timestamp": timestamp,
            "request": {"servant_uids": [], "equipment_uids": [101]},
        }
        real_clone = h07_gear_rpc.clone_provider_value
        cloned = []

        def counted_clone(value, memo=None):
            cloned.append(value)
            return real_clone(value, memo)

        with patch.object(h08_item_grants, "deepcopy", side_effect=counted_clone), \
                patch.object(h07_gear_rpc, "clone_provider_value", side_effect=counted_clone):
            trial, next_own, costs, refunds = shop.Projector(values).preview_for_tasks(
                transaction, own, values, shared=True,
            )

        self.assertIs(next_own, own)
        self.assertEqual(costs, {41002: 15})
        self.assertEqual(refunds, {})
        self.assertEqual(trial._main_rewards, [{"id": 540003, "num": 1}])
        self.assertEqual(sum(value is own for value in cloned), 0)
        self.assertEqual(sum(value is equipment_provider for value in cloned), 1)
        update = trial._provider_updates[13009]
        self.assertIsNot(update, equipment_provider)
        self.assertEqual(len(update["equip_list"]), 1)
        self.assertEqual(values[13009]["equip_list"], [])

        accepted = {}
        with patch.object(h07_gear_rpc, "clone_provider_value", side_effect=counted_clone):
            h07_gear_rpc.accept_provider_updates(
                shop, trial, accepted, transfer_updates=True,
            )
        self.assertIs(accepted[13009]._provider, update)
        self.assertEqual(trial._provider_updates, {})
        self.assertEqual(sum(value is update for value in cloned), 0)

    def test_shop_transient_provider_transfer_preserves_aliases_and_failure_atomicity(self):
        from v5_server.business import h07_gear_rpc

        producer = shop.Projector({20009: {"shop_item_list": []}})
        shared_row = {"nested": []}
        updates = {
            13009: {"equip_list": [shared_row]},
            32009: {"tag_info_list": [shared_row]},
        }
        producer._provider_updates = updates
        accepted = {}
        h07_gear_rpc.accept_provider_updates(
            shop, producer, accepted, transfer_updates=True,
        )
        self.assertIs(
            accepted[13009]._provider["equip_list"][0],
            accepted[32009]._provider["tag_info_list"][0],
        )
        self.assertEqual(producer._provider_updates, {})
        public = {}
        accepted[13009].render_into(public)
        self.assertIsNot(public[13009], accepted[13009]._provider)
        public[13009]["equip_list"][0]["nested"].append("changed")
        self.assertEqual(shared_row["nested"], [])

        bad = {13009: {"equip_list": []}, 99999: {"unexpected": True}}
        producer._provider_updates = bad
        prior = dict(accepted)
        with self.assertRaisesRegex(ValueError, "gear-secondary-provider-invalid"):
            h07_gear_rpc.accept_provider_updates(shop, producer, accepted)
        self.assertEqual(accepted, prior)
        self.assertIs(producer._provider_updates, bad)

    def test_shop_provider_updates_are_detached_by_default(self):
        from v5_server.business import h07_gear_rpc

        producer = shop.Projector({20009: {"shop_item_list": []}})
        inventory = {"equip_list": [{"equip_id": 103}]}
        producer._provider_updates = {13009: inventory}
        accepted = {}
        h07_gear_rpc.accept_provider_updates(shop, producer, accepted)
        self.assertEqual(producer._provider_updates, {})
        self.assertIsNot(accepted[13009]._provider, inventory)
        accepted[13009]._provider["equip_list"][0]["equip_id"] = 104
        self.assertEqual(inventory["equip_list"][0]["equip_id"], 103)

    def test_preview_advance_copy_detaches_provider_only_once(self):
        from unittest.mock import patch

        before = _ts(2026, 10, 27, 12)
        after = _ts(2026, 10, 28, 12)
        values = {
            10503: {"timestamp": before},
            20009: {"shop_item_list": [_store_goods(4, [4034501], buy_times=1)]},
        }
        projector = shop.Projector(values)
        original_row = projector._provider["shop_item_list"][0]["goods_list"][0]
        real_deepcopy = shop.deepcopy
        copied = []

        def counted_deepcopy(value):
            copied.append(value)
            return real_deepcopy(value)

        with patch.object(shop, "deepcopy", side_effect=counted_deepcopy):
            advanced = projector._advance_copy(after)

        self.assertEqual(copied, [projector._provider])
        self.assertIsNot(advanced._provider, projector._provider)
        self.assertEqual(advanced._provider["shop_item_list"][0]["goods_list"][0]["buy_times"], 0)
        self.assertEqual(original_row["buy_times"], 1)

        copied.clear()
        with patch.object(shop, "deepcopy", side_effect=counted_deepcopy):
            older = projector._advance_copy(before - 1)
        self.assertEqual(copied, [projector._provider])
        self.assertIsNot(older._provider, projector._provider)
        older._provider["shop_item_list"][0]["goods_list"][0]["buy_times"] += 1
        self.assertEqual(original_row["buy_times"], 1)

    def test_equipment_provider_borrow_is_scoped_to_read_only_grant_validation(self):
        from v5_server.business.h07_gear_rpc import (
            _GrantedProvider, borrow_equipment_provider_for_readonly_lookup,
        )
        from v5_server.business.h08_item_grants import grant_rewards

        owner = _GrantedProvider(13009, {"equip_list": [{"equip_id": 101}]})
        original = deepcopy(owner._provider)

        public = {}
        owner.render_into(public)
        self.assertIsNot(public[13009], owner._provider)
        public[13009]["equip_list"][0]["equip_id"] = 999
        self.assertEqual(owner._provider, original)

        with borrow_equipment_provider_for_readonly_lookup():
            private = {}
            owner.render_into(private)
            self.assertIs(private[13009], owner._provider)
            with self.assertRaisesRegex(ValueError, "equipment-uid-collision"):
                grant_rewards(
                    {}, private, [{"id": 540003, "num": 1}], _ts(2026, 11, 19),
                    equipment_uids=[101],
                )
            grant = grant_rewards(
                {}, private, [{"id": 540003, "num": 1}], _ts(2026, 11, 19),
                equipment_uids=[102],
            )

        self.assertEqual(owner._provider, original)
        self.assertEqual(grant.provider_updates[13009]["equip_list"][0], {"equip_id": 101})
        self.assertEqual(grant.provider_updates[13009]["equip_list"][-1]["equip_id"], 102)
        detached_again = {}
        owner.render_into(detached_again)
        self.assertIsNot(detached_again[13009], owner._provider)

    def test_public_shop_render_and_response_objects_are_detached(self):
        values = {
            20009: {"shop_item_list": [_store_goods(4, [4034501])]},
        }
        projector = shop.Projector(values)
        provider_before = deepcopy(projector._provider)
        seed_before = deepcopy(values)
        views = [
            projector.response["changed_shop_info"],
            projector.shop_info,
            projector.values()[20009]["shop_item_list"][0],
            projector.render_into(deepcopy(values))[20009]["shop_item_list"][0],
        ]

        for view in views:
            view["goods_list"][0]["buy_times"] = 99
            self.assertEqual(projector._provider, provider_before)
            self.assertEqual(values, seed_before)

    def test_unobserved_generated_clock_preserves_stock_in_the_closed_checkpoint(self):
        from v5_server.business.h09_state_codec import encode_state, decode_state
        from v5_server.network.codec import Codec
        values = {10503: {'timestamp': 0},
                  20009: {'shop_item_list': [_store_goods(4, [4034501], buy_times=1)]}}
        projected = shop.Projector(values)
        self.assertEqual(projected._seed_timestamp, 0)
        self.assertTrue(all(key is None for key in projected._period_keys.values()))
        codec = Codec.__new__(Codec)
        restored = decode_state(encode_state(projected, codec=codec, validate_root=False),
                                codec=codec, validate_root=False)
        restored.advance(_ts(2026, 11, 16, 12))
        projected.advance(_ts(2026, 11, 16, 12))
        self.assertEqual(vars(restored), vars(projected))
        self.assertEqual(projected.values()[20009]['shop_item_list'][0]['goods_list'][0]['buy_times'], 1)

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
        self.assertEqual(rules.SHOP_IDS, {3, 4, 5, 6, 10, 11, 12, 13, 14, 15, 17, 32, 220, 308})
        self.assertEqual(
            {shop_id: len(rows) for shop_id, rows in rules.SKU_RULES.items()},
            {3: 526, 4: 60, 5: 8, 6: 3, 10: 14, 11: 94, 12: 128, 13: 10,
             14: 53, 15: 108, 17: 26, 32: 459, 220: 5, 308: 10},
        )
        self.assertEqual(shop.RULES_SHA256, rules.RULES_SHA256)
        self.assertEqual(shop.RPC_SPECS, {})
        self.assertEqual(shop.PROVIDER_COMMAND, 20009)
        self.assertEqual(shop.REPLAY_KEY, (20009, "configured_shop"))

    def test_purchase_task_candidate_appends_without_cloning_or_scanning_history(self):
        from v5_server.business.h09_history import HistoryHead, HistoryView

        transaction = {"kind": "configured_shop_purchase", "timestamp": 123}
        old_row = {"kind": "prior", "timestamp": 100}
        ledger = [old_row]
        settings = {"revision": 4, "role_transactions": ledger,
                    "unrelated": {"kept": True}}
        candidate = shop._candidate_settings_with_transaction(
            settings, ledger, transaction,
        )
        self.assertIsNot(candidate, settings)
        self.assertIs(candidate["unrelated"], settings["unrelated"])
        self.assertEqual(ledger, [old_row])
        self.assertEqual(candidate["role_transactions"], [old_row, transaction])
        self.assertIs(candidate["role_transactions"][0], old_row)

        reads = []
        head = HistoryHead("save", "commit", "role", 1000, "chain")
        history = HistoryView(
            head, lambda *_args: reads.append(_args) or [], tail=[old_row],
        )
        candidate = shop._candidate_settings_with_transaction(
            settings, history, transaction,
        )
        self.assertEqual(len(history), 1001)
        self.assertEqual(len(candidate["role_transactions"]), 1002)
        self.assertEqual(candidate["role_transactions"][-1], transaction)
        self.assertEqual(reads, [])

        timed_transaction = {"kind": "timed_material_grant", "timestamp": 123}
        candidate = shop._candidate_settings_with_transaction(
            settings, history, [transaction, timed_transaction],
        )
        self.assertEqual(candidate["role_transactions"][-2:], [transaction, timed_transaction])
        self.assertEqual(reads, [])

    def test_thoth_coupon_skin_buy_and_same_order_dlc_commit_atomically(self):
        from tests.network.test_h09_rogueteam_run_sql import _borrow_policy10_fixture
        from v5_server.business import h08_item_use

        for with_dlc in (False, True):
            with self.subTest(with_dlc=with_dlc):
                fixture = _borrow_policy10_fixture(self)
                plan = fixture.plan
                runtime = plan._sqlite_runtime
                runtime.role_state["balances"][24] = 1_000
                runtime.role_state["sources"][24] = 15009
                runtime.role_checkpoint.clear()
                now = fixture.auth.NOW
                goods = [{
                    "buy_id": 15000052, "buy_num": 1,
                    "cost_items": [{"id": 24, "num": 168}], "buy_type": 0,
                }]
                if with_dlc:
                    goods.append({
                        "buy_id": 15010039, "buy_num": 1,
                        "cost_items": [{"id": 24, "num": 49}], "buy_type": 0,
                    })
                revision_before = plan._settings_store.snapshot()["revision"]

                response, frames, _request = fixture.call(20012, {
                    "shop_id": 15, "buy_source": 0, "buy_goods_list": goods,
                })

                self.assertEqual(response["result"], 0)
                rewards = {row["id"] for row in response["give_items"]}
                self.assertIn(109503, rewards)
                self.assertEqual(6057 in rewards, with_dlc)
                self.assertEqual(response["cost_items"], [{
                    "id": 24, "num": 168 + (49 if with_dlc else 0),
                }])
                self.assertEqual(
                    plan._settings_store.snapshot()["revision"], revision_before + 1,
                )
                transactions = plan._settings_store.snapshot()["role_transactions"][-2:]
                purchase, timed_grant = transactions
                self.assertEqual(purchase["kind"], "configured_shop_purchase")
                self.assertEqual(purchase["items"], [
                    {"id": 15000052, "num": 1},
                    *([{"id": 15010039, "num": 1}] if with_dlc else []),
                ])
                expiry = h08_item_use.thoth_discount_coupon_expiry(now)
                self.assertEqual(timed_grant, {
                    "kind": "timed_material_grant", "target_id": 1, "items": [],
                    "timestamp": now, "request": {"rows": [
                        {"id": 41721, "num": 1, "time_valid": expiry},
                    ]},
                })
                coupon_notifications = [
                    item
                    for frame in frames if frame.command == 17023
                    for item in plan._codec.decode("p17_pb.sc_17023", frame.body).get("normal_items", [])
                    if item.get("id") == 41721
                ]
                self.assertEqual(coupon_notifications, [
                    {"id": 41721, "num": 1, "time_valid": expiry},
                ])

                projector = runtime.role_state["gear_projectors"][
                    h08_item_use.REPLAY_KEY
                ]
                self.assertEqual(h08_item_use.active_material_rows(projector, now), [
                    {"id": 41721, "num": 1, "time_valid": expiry},
                ])
                self.assertNotIn(41721, plan._sqlite_runtime.role_state["sources"])

    def test_permanent_scene_lookup_defaults_only_missing_obtain_time_to_zero(self):
        timestamp = _ts(2026, 11, 27, 12)
        self.assertFalse(shop._permanent_asset_owned((21, 6057), {}, {
            32009: {"poster_background_list": [{"id": 6000, "lasted_time": 0}]},
        }, timestamp))
        self.assertFalse(shop._permanent_asset_owned((21, 6057), {}, {
            32009: {"poster_background_list": [{
                "id": 6000, "lasted_time": 0, "obtain_time": 0,
            }]},
        }, timestamp))
        for row in (
            {"id": 6000, "lasted_time": 0, "obtain_time": timestamp + 1},
            {"id": 6000, "lasted_time": 0, "obtain_time": "unknown"},
            {"id": 6000, "obtain_time": 0},
        ):
            with self.subTest(row=row), self.assertRaisesRegex(
                ValueError, "profile-row-invalid",
            ):
                shop._permanent_asset_owned((21, 6057), {}, {
                    32009: {"poster_background_list": [row]},
                }, timestamp)

    def test_static_engraving_shelf_uses_native_templates_and_has_no_live_stock(self):
        from v5_server.business.h07_equipment_rules import PREFABS
        from v5_server.business.h08_item_grants import equipment_reward_count

        values = {20009: {'shop_item_list': []}}
        self.assertEqual(shop.allowed_targets(values), {'configured_shop_purchase': {32}})
        projector = shop.Projector(values)
        self.assertEqual(projector.render_into(values), {20009: {'shop_item_list': []}})
        catalog = rules.SKU_RULES[32]
        self.assertEqual(len(catalog), 459)
        self.assertTrue(set(range(32000400, 32000460)) <= catalog.keys())
        materials = {32000229: (40801, 1), 32000230: (40802, 2), 32000231: (40803, 10)}
        self.assertEqual(catalog[32000015]['reward_id'], 540003)
        for goods_id, rule in catalog.items():
            with self.subTest(goods_id=goods_id):
                if goods_id in materials:
                    reward, cost = materials[goods_id]
                    self.assertEqual(rule['reward_id'], reward)
                    count = 0
                else:
                    self.assertIn(rule['reward_id'], PREFABS)
                    cost, count = 15, 1
                self.assertEqual(equipment_reward_count([{'id': rule['reward_id'], 'num': 1}]), count)
                self.assertEqual(shop._scaled_costs(32, goods_id, 2, _ts(2026, 11, 19)), {41002: 2 * cost})
                self.assertIsNone(projector._check_row(32, goods_id, {}, values,
                    _ts(2026, 11, 19), check_activity=True))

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

    def test_only_two_reviewed_shop15_skus_route_item_41721_to_timed_grants(self):
        from v5_server.business import h08_item_use

        timestamp = _ts(2026, 11, 27, 12)
        expiry = h08_item_use.thoth_discount_coupon_expiry(timestamp)
        for goods_id in (15000047, 15000052):
            transaction = {
                "kind": "configured_shop_purchase", "target_id": 15,
                "items": [{"id": goods_id, "num": 1}],
                "timestamp": timestamp, "request": {"servant_uids": []},
            }
            rewards = shop.transaction_rewards(transaction)
            timed = shop._timed_coupon_grant_transaction(transaction, rewards)
            self.assertEqual(shop._thoth_discount_coupon_count(transaction, rewards), 1)
            self.assertEqual(timed["request"]["rows"], [{
                "id": 41721, "num": 1, "time_valid": expiry,
            }])

        transaction["items"] = [
            {"id": 15000047, "num": 1}, {"id": 15000052, "num": 1},
        ]
        rewards = shop.transaction_rewards(transaction)
        self.assertEqual(shop._thoth_discount_coupon_count(transaction, rewards), 2)
        self.assertEqual(shop._timed_coupon_grant_transaction(
            transaction, rewards,
        )["request"]["rows"], [{
            "id": 41721, "num": 2, "time_valid": expiry,
        }])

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
