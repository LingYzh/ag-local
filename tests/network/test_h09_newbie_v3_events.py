from copy import deepcopy
import unittest

from tests.network.test_h07_character_growth import _hero, _own, _values
from v5_server.business import h07_character_growth as growth
from v5_server.business import h07_character_growth_rules as rules
from v5_server.business import h07_servants as servants
from v5_server.business import h09_newbie_v3_events as events
from v5_server.business import h09_newbie_v3_tasks as tasks
from tests.network.test_h07_servants import fixture_values as servant_fixture_values
from tests.network.test_h07_servants import owned_state as servant_owned_state
from tests.network.test_h07_equipment import _fixture as equipment_fixture
from tests.network.test_h07_equipment import _HIGH_LEVEL, _material_plan
from tests.network.test_h07_equipment_enchant import _fixture as enchant_fixture, _tx as enchant_tx
from v5_server.business import h07_equipment as equipment
from v5_server.business import h07_equipment_rules as equipment_rules
from v5_server.business import h07_equipment_enchant as enchant
from v5_server.business import h07_favor_gifts as favor_gifts
from v5_server.business import h07_local_resources as local_resources
from v5_server.business import h07_station_shop as station_shop
from v5_server.business import h08_configured_shop as configured_shop
from v5_server.business import h08_daily_shop as daily_shop
from v5_server.business import h08_draw_queries as draw_queries
from v5_server.business import h08_shop_read_marks as shop_read_marks
from v5_server.business import h09_draw_rules as draw_rules


class ModernGrowthEventTests(unittest.TestCase):
    def test_omega_counter_requires_final_leg_and_uses_tier_lower_bound(self):
        from v5_server.business import h08_weekly_mode_rules as weekly

        now = 1794603600
        values = weekly.fresh_mythic_providers(now)
        values[44023]['now_difficulty'] = 20
        start = weekly.Projector(values)
        start.advance_periods(now, values)
        selection = weekly.black_zone_battle_selection(values, 1)
        first = weekly.make_black_zone_complete_transaction(selection, 1, 40, now)
        partial, _, _, _ = start.preview(first, {}, values)
        self.assertEqual(events.weekly_clear_increments(first, start, partial, values), {})
        after_first = dict(values)
        after_first[44023] = partial._provider_updates[44023]
        selection = weekly.black_zone_battle_selection(after_first, 2)
        final = weekly.make_black_zone_complete_transaction(selection, 1, 40, now)
        complete, _, _, _ = partial.preview(final, {}, after_first)
        self.assertEqual(events.weekly_clear_increments(final, partial, complete, after_first),
                         dict.fromkeys(range(172264, 172274), 1))
        cleared = dict(after_first)
        cleared[44023] = complete._provider_updates[44023]
        self.assertEqual(events.weekly_clear_increments(final, complete, complete, cleared), {})

    def test_seizure_counter_requires_new_accepted_victory_not_failed_score(self):
        from tests.network.test_h08_seizure_rewards import _values as score_values, _RESET
        from v5_server.business import h08_seizure_rewards as score
        from v5_server.network.battle_report import BattleReport
        now = _RESET + 7200
        values = score_values()
        values[10503] = {'timestamp': now}
        before = score.Projector(values)
        victory = score.make_score_transaction(BattleReport(7001, 1001, 1, 1000, 1), now,
                                                stage_id=3070101)
        accepted, _, _, _ = before.preview(victory, {}, values)
        result = events.seizure_clear_increments(victory, before, accepted)
        expected_ids = {ident for ident in tasks.ALL_IDS
                        if tasks.native_task(ident)['condition'] == 405
                        and 205 in tasks.native_task(ident)['additional_parameter']}
        self.assertEqual(set(result), expected_ids)
        self.assertTrue(all(value == 1 for value in result.values()))
        self.assertEqual(len(result), 6)
        failed = score.make_score_transaction(BattleReport(7002, 1001, 3, 1000, 1), now,
                                               stage_id=3070101)
        lost, _, _, _ = before.preview(failed, {}, values)
        self.assertEqual(events.seizure_clear_increments(failed, before, lost), {})
        with self.assertRaises(ValueError):
            events.seizure_clear_increments(victory, accepted, accepted)
        with self.assertRaises(ValueError):
            events.seizure_clear_increments(victory, before, lost)

    def test_dream_star_reward_requires_original_accepted_six_star_claim(self):
        from v5_server.business import h08_weekly_mode_rules as weekly
        from v5_server.business import h09_dream_normal_rules as dream
        now = 1794603600
        period = weekly.period_bounds('dream', now)[0]
        state = dream.initial(period, weekly.dream_normal_day(now), 3,
                              {'3': [5001, 5002], '4': [5009, 5010, 5023]})
        for stage in (3010101, 3010102):
            state = dream.begin(state, stage, [1084], period, state['generation'])
            state = dream.complete(state, stage, [1084], period, state['generation'], 1, 1000, 0)
        before = weekly.Projector({})
        before._dream_normal_state = deepcopy(state)
        values = {45201: {'mode': 1}}
        tx = {'kind': 'weekly_dream_normal_claim', 'target_id': 6,
              'items': [], 'timestamp': now,
              'request': {'area_id': 3, 'period_id': period, 'generation': state['generation']}}
        after, _, _, _ = before.preview(tx, {}, values)
        original = deepcopy(state)
        self.assertEqual(events.dream_star_claim_increments(tx, before, after), {160195: 1})
        self.assertEqual(before._dream_normal_state, original)
        # A ready six-star reward has not been claimed.
        with self.assertRaises(ValueError):
            events.dream_star_claim_increments(tx, before, before)
        with self.assertRaises(ValueError):
            events.dream_star_claim_increments(tx, after, after)
        three_tx = deepcopy(tx)
        three_tx['target_id'] = 3
        three_after, _, _, _ = before.preview(three_tx, {}, values)
        self.assertEqual(events.dream_star_claim_increments(three_tx, before, three_after), {})
        mismatched = deepcopy(after)
        mismatched._dream_normal_state['area_id'] = 4
        with self.assertRaises(ValueError):
            events.dream_star_claim_increments(tx, before, mismatched)

    def test_native_user_actions_require_exact_server_intent_and_owned_hero(self):
        own = _own(_hero(level=1))
        for command, ident in ((32042, 160185), (32044, 160212)):
            tx = {'kind': events.USER_ACTION_KIND, 'target_id': 3, 'items': [],
                  'timestamp': 1790000000, 'request': {'command': command, 'hero_id': 1012}}
            self.assertEqual(events.user_action_increments(tx, own), {ident: 1})
            for invalid in (dict(tx, target_id=True), dict(tx, timestamp=True),
                    dict(tx, items=[{'id': 1, 'num': 100}]),
                    dict(tx, request={'command': 32042, 'hero_id': 999999}),
                    dict(tx, request={'command': 32042, 'hero_id': 1012, 'progress': 1}),
                    dict(tx, request={'command': 14102, 'hero_id': 1012})):
                with self.assertRaises(ValueError):
                    events.user_action_increments(invalid, own)

    def test_costs_count_successful_consumption_even_when_level_reward_refills_stamina(self):
        costs = {4: 80, 2: 1200, 40601: 2}
        original = deepcopy(costs)
        result = events.currency_cost_increments(costs)
        self.assertEqual(result[160147], 80)
        self.assertEqual(result[110008], 1200)
        self.assertEqual(costs, original)
        self.assertEqual(events.currency_cost_increments({4: 0}), {})
        for invalid in ({True: 1}, {4: True}, {4: -1}, {0: 1}, {2: 0x100000000}):
            with self.assertRaises(ValueError):
                events.currency_cost_increments(invalid)

    def test_original_break_and_one_key_count_actual_steps_but_wear_does_not(self):
        values, own = equipment_fixture()
        tx = equipment.make_transaction(13022, {'equip_id': 13}, 1790000000)
        next_projector, _, _, _ = equipment.Projector(values).preview(tx, own, values)
        after = next_projector.render_into(dict(values))
        self.assertEqual(events.equipment_increments(tx, values, after), {110010: 1, 160180: 1})
        # An actual multi-break preview proves three steps, not the request's
        # numeric declaration in isolation.
        row = next(r for r in values[13009]['equip_list'] if r['equip_id'] == 13)
        row.update(prefab_id=_HIGH_LEVEL, exp=0, now_break_level=0)
        required_exp = equipment_rules.EXP_THRESHOLDS[5][30]
        tx = equipment.make_transaction(13058, {'equip_id': 13, 'equip_list': [],
            'mat_list': _material_plan(required_exp), 'target_level': 31, 'break_times': 3}, 1790000001)
        next_projector, _, _, _ = equipment.Projector(values).preview(tx, own, values)
        after = next_projector.render_into(dict(values))
        self.assertEqual(events.equipment_increments(tx, values, after), {110010: 3, 160180: 3})
        forged = deepcopy(after)
        next(r for r in forged[13009]['equip_list'] if r['equip_id'] == 13)['now_break_level'] = True
        with self.assertRaises(ValueError):
            events.equipment_increments(tx, values, forged)
        wear = equipment.make_transaction(13012, {'equip_id': 10, 'hero_id': 222, 'pos': 1}, 1790000002)
        worn, _, _, _ = equipment.Projector(values).preview(wear, own, values)
        self.assertEqual(events.equipment_increments(wear, values, worn.render_into(dict(values))), {})

    def test_original_enchant_roll_counts_once_and_confirm_or_discard_does_not(self):
        values, own, _, _ = enchant_fixture()
        tx = enchant_tx(13028, {'equip_id': 7001, 'enchant_slot_id': 1, 'pool_id': 3, 'lock_type': 0})
        projected, _, _, _ = enchant.Projector(values).preview(tx, own, values)
        after = projected.render_into(dict(values))
        result = events.equipment_increments(tx, values, after)
        self.assertEqual(len(result), 15)
        self.assertTrue(all(amount == 1 for amount in result.values()))
        for command, request in ((13030, {'equip_id': 7001, 'enchant_slot_id': 1,
                'confirm': True, 'preview_index': 4}),
                (13044, {'equip_id': 7001, 'enchant_slot_id': 1})):
            confirm = enchant_tx(command, request)
            confirmed, _, _, _ = projected.preview(confirm, own, after)
            self.assertEqual(events.equipment_increments(confirm, after, confirmed.render_into(dict(after))), {})

    def test_successful_race_roll_counts_but_its_confirmation_does_not(self):
        values, own, _, _ = enchant_fixture()
        row = values[13009]['equip_list'][0]
        # Native race refresh is only available to the supported five-star row.
        row.update(prefab_id=_HIGH_LEVEL, exp=equipment_rules.EXP_THRESHOLDS[5][39], now_break_level=3)
        tx = enchant_tx(13032, {'equip_id': 7001})
        projected, _, _, _ = enchant.Projector(values).preview(tx, own, values)
        after = projected.render_into(dict(values))
        result = events.equipment_increments(tx, values, after)
        self.assertEqual(len(result), 9)
        confirm = enchant_tx(13034, {'equip_id': 7001, 'confirm': True})
        confirmed, _, _, _ = projected.preview(confirm, own, after)
        self.assertEqual(events.equipment_increments(confirm, after, confirmed.render_into(dict(after))), {})

    def test_native_offer_counts_only_type6_task_claim_not_passport_or_box(self):
        self.assertEqual(events.daily_claim_increments(6001, 6), {110001: 1, 110003: 1, 110006: 1})
        self.assertEqual(events.daily_claim_increments(71001, 7), {})
        self.assertEqual(events.daily_claim_increments(10020, 0), {})
        with self.assertRaises(ValueError):
            events.daily_claim_increments(6001, True)

    def tx(self, kind):
        return {'kind': kind, 'target_id': 1012, 'items': [], 'timestamp': 1790000000}

    def test_original_hero_break_and_actual_cost_are_counted_without_mutation(self):
        own, values, tx = _own(_hero(level=20, break_level=0)), _values(user_level=20), self.tx('hero_break')
        after, costs = growth.preview_growth_transaction(tx, own, values)
        before = deepcopy((own, after, costs, tx))
        result = events.growth_increments(tx, own, after, costs)
        self.assertEqual(result[160152], 1)
        self.assertEqual(result[160206], 1)
        self.assertEqual(result[110008], costs[2])
        self.assertNotIn(160179, result)
        self.assertEqual((own, after, costs, tx), before)

    def test_original_weapon_break_is_distinct_from_hero_break(self):
        own = _own(_hero(level=20, weapon_exp=rules.WEAPON_LEVEL_EXP_SUM[19]))
        tx = self.tx('weapon_break')
        after, costs = growth.preview_growth_transaction(tx, own, _values(user_level=30))
        result = events.growth_increments(tx, own, after, costs)
        self.assertEqual(result[160179], 1)
        self.assertEqual(result[160192], 1)
        self.assertNotIn(160152, result)

    def test_actual_growth_cost_does_not_read_wallet_balance(self):
        tx = {'kind': 'weapon_exp', 'target_id': 1012, 'items': [{'id': 40203, 'num': 1}],
              'timestamp': 1790000000}
        own = _own(_hero(level=1, exp=0))
        after, costs = growth.preview_growth_transaction(tx, own, _values(user_level=20))
        result = events.growth_increments(tx, own, after, costs)
        self.assertEqual(result[110008], costs[2])
        self.assertNotIn(110002, result)  # no stamina was consumed
        self.assertNotIn(160152, result)
        hero_tx = dict(tx, kind='hero_exp', items=[{'id': 40102, 'num': 1}])
        hero_after, hero_costs = growth.preview_growth_transaction(hero_tx, own, _values(user_level=20))
        self.assertNotIn(2, hero_costs)  # this original operation has no gold cost
        self.assertEqual(events.growth_increments(hero_tx, own, hero_after, hero_costs), {})

    def test_rejected_or_forged_counter_and_bool_cost_fail_closed(self):
        tx, own = self.tx('hero_break'), _own(_hero(level=20, break_level=0))
        after, costs = growth.preview_growth_transaction(tx, own, _values(user_level=20))
        with self.assertRaises(ValueError):
            events.growth_increments(tx, own, own, costs)
        for bad in ({2: True}, {True: 1}, {2: -1}, {2: 0x100000000}):
            with self.assertRaises(ValueError):
                events.growth_increments(tx, own, after, bad)
        forged = deepcopy(after)
        forged['hero_info_list'][0]['hero_base_info']['break_level'] = 2
        with self.assertRaises(ValueError):
            events.growth_increments(tx, own, forged, costs)

    def test_accepted_servant_refines_increment_c209_once_for_both_types(self):
        type1_values = servant_fixture_values()
        type1_tx = servants.make_transaction(
            46012, {'refined_type': 1, 'uid': 101}, 1790000100,
        )
        type0_values = servant_fixture_values()
        type0_values[46011]['servant_list'].append({
            'uid': 301, 'id': 2350001, 'stage': 5, 'is_locked': 0,
        })
        type0_tx = servants.make_transaction(
            46012, {'refined_type': 0, 'uid': 101, 'cost_uid': 301}, 1790000101,
        )
        expected = {
            ident: 1 for ident in tasks.ALL_IDS
            if tasks.native_task(ident)['condition'] == 209
        }
        self.assertEqual(len(expected), 8)

        for values, transaction in ((type1_values, type1_tx), (type0_values, type0_tx)):
            own = servant_owned_state(values)
            original = deepcopy((values, own, transaction))
            projected, _candidate_own, _costs, _refunds = servants.Projector(values).preview(
                transaction, own, values,
            )
            after = deepcopy(values)
            after[46011] = projected._provider
            after_before = deepcopy(after)
            result = events.servant_refine_increments(transaction, values, after)
            self.assertEqual(result, expected)
            target_uid = transaction['request']['uid']
            before_target = next(
                row for row in values[46011]['servant_list'] if row['uid'] == target_uid
            )
            after_target = next(
                row for row in after[46011]['servant_list'] if row['uid'] == target_uid
            )
            self.assertEqual(after_target['stage'], before_target['stage'] + 1)
            if transaction['request']['refined_type'] == 0:
                self.assertNotIn(transaction['request']['cost_uid'], {
                    row['uid'] for row in after[46011]['servant_list']
                })
            self.assertEqual((values, own, transaction), original)
            self.assertEqual(after, after_before)

    def test_servant_refine_delta_rejects_forged_shape_provider_and_counter(self):
        values = servant_fixture_values()
        tx = servants.make_transaction(46012, {'refined_type': 1, 'uid': 101}, 1790000200)
        own = servant_owned_state(values)
        projected, _own, _costs, _refunds = servants.Projector(values).preview(tx, own, values)
        after = deepcopy(values)
        after[46011] = projected._provider
        before_input = deepcopy((values, after, tx))
        self.assertEqual(len(events.servant_refine_increments(tx, values, after)), 8)
        self.assertEqual((values, after, tx), before_input)

        bad_kind = servants.make_transaction(46014, {'uid': 101, 'is_lock': 1}, 1790000201)
        with self.assertRaises(ValueError):
            events.servant_refine_increments(bad_kind, values, after)
        forged_target = deepcopy(tx)
        forged_target['target_id'] = 999
        with self.assertRaises(ValueError):
            events.servant_refine_increments(forged_target, values, after)
        forged_uid = deepcopy(tx)
        forged_uid['target_id'] = 999
        forged_uid['request']['uid'] = 999
        with self.assertRaises(ValueError):
            events.servant_refine_increments(forged_uid, values, after)
        boolean_uid = deepcopy(tx)
        boolean_uid['target_id'] = True
        boolean_uid['request']['uid'] = True
        with self.assertRaises(ValueError):
            events.servant_refine_increments(boolean_uid, values, after)
        with self.assertRaises(ValueError):
            events.servant_refine_increments(tx, {}, after)
        with self.assertRaises(ValueError):
            events.servant_refine_increments(tx, values, {})

        wrong_stage = deepcopy(after)
        target = next(row for row in wrong_stage[46011]['servant_list'] if row['uid'] == 101)
        target['stage'] += 1
        with self.assertRaisesRegex(ValueError, 'servant-stage-mismatch'):
            events.servant_refine_increments(tx, values, wrong_stage)
        boolean_stage = deepcopy(after)
        target = next(row for row in boolean_stage[46011]['servant_list'] if row['uid'] == 101)
        target['stage'] = True
        with self.assertRaises(ValueError):
            events.servant_refine_increments(tx, values, boolean_stage)

    def test_type0_refine_requires_accepted_donor_consumption(self):
        values = servant_fixture_values()
        values[46011]['servant_list'].append({
            'uid': 301, 'id': 2350001, 'stage': 5, 'is_locked': 0,
        })
        tx = servants.make_transaction(
            46012, {'refined_type': 0, 'uid': 101, 'cost_uid': 301}, 1790000300,
        )
        own = servant_owned_state(values)
        projected, _own, _costs, _refunds = servants.Projector(values).preview(tx, own, values)
        after = deepcopy(values)
        after[46011] = projected._provider
        self.assertEqual(len(events.servant_refine_increments(tx, values, after)), 8)

        donor_not_consumed = deepcopy(after)
        donor_not_consumed[46011]['servant_list'].append(
            next(row for row in values[46011]['servant_list'] if row['uid'] == 301),
        )
        with self.assertRaisesRegex(ValueError, 'servant-donor-mismatch'):
            events.servant_refine_increments(tx, values, donor_not_consumed)


class ModernBusinessEventTests(unittest.TestCase):
    def test_draw_execute_counts_original_fixed_rows_but_confirm_and_queries_do_not(self):
        from tests.network.test_h08_item_grants import (
            _NOW as draw_now, _own as draw_own, _values as draw_values,
        )

        values = draw_values()
        pool_id, up = 5030301, 1054
        values[16015] = {"draw_info_list": [{
            "id": pool_id, "ssr_draw_times": 0, "up": up,
            "up_times": 1, "is_new": 0,
        }]}
        own = draw_own()
        for count in (1, 10):
            low_row = {"id": 2310001, "rarity": 3, "rebate": 10}
            rows = ([deepcopy(low_row)] if count == 1 else
                    [deepcopy(low_row) for _ in range(9)]
                    + [{"id": 1048, "rarity": 4, "rebate": 20}])
            transaction = {
                "kind": "draw_execute", "target_id": pool_id, "items": [],
                "timestamp": draw_now,
                "request": {
                    "intent_id": f"{count:032x}", "policy": draw_rules.POLICY,
                    "up": up, "cost": {"id": 38, "num": count},
                    "rows": rows,
                    "servant_uids": list(range(
                        1, 1 + sum(row["id"] >= 2_000_000 for row in rows),
                    )),
                },
            }
            original = deepcopy((transaction, values, own))
            draw_queries.validate_intent(transaction)
            accepted, accepted_own, _costs, _rewards = draw_queries.Projector(values).preview(
                transaction, own, values,
            )
            self.assertEqual(events.draw_increments(transaction), {160158: count})

            confirm = {
                "kind": "draw_confirm", "target_id": pool_id, "items": [],
                "timestamp": draw_now,
                "request": {"intent_id": transaction["request"]["intent_id"]},
            }
            accepted.preview(confirm, accepted_own, values)
            self.assertEqual(events.draw_increments(confirm), {})
            self.assertEqual((transaction, values, own), original)

        invalid_rows = deepcopy(transaction)
        invalid_rows["request"]["rows"] = True
        with self.assertRaises(ValueError):
            events.draw_increments(invalid_rows)
        invalid_shape = deepcopy(transaction)
        invalid_shape["request"]["rows"] = [{}]
        with self.assertRaises(ValueError):
            draw_queries.Projector(values).preview(invalid_shape, own, values)

    def test_accepted_shop_purchase_intents_count_once_and_excluded_intents_count_zero(self):
        from tests.network.test_h07_general_shop import _general_values
        from tests.network.test_h07_local_resources import _values as resource_values
        from tests.network.test_h07_station_shop import _balances, _epoch
        from tests.network.test_h08_configured_shop import _store_goods
        from tests.network.test_h08_daily_shop import (
            _NOW as daily_now, _asset_buy_tx, _buy_tx, _refresh_tx,
            _values as daily_values,
        )
        from tests.network.test_h08_item_grants import (
            _own as grant_own, _values as grant_values,
        )

        native_c600 = {
            task_id: (row["need"], tuple(row["additional_parameter"]))
            for task_id in tasks.ALL_IDS
            for row in (tasks.native_task(task_id),)
            if row["condition"] == 600
        }
        self.assertEqual(native_c600, {160146: (1, (0, 0))})

        values = _general_values()
        fixed_ids = sorted(station_shop.FIXED_SHOP_RULES)[:2]
        values[20009]["shop_item_list"].append({
            "shop_id": 11, "refresh_times": 0,
            "goods_list": [{
                "goods_id": goods_id, "buy_times": 0,
                "next_refresh_timestamp": 0,
            } for goods_id in sorted(station_shop.FIXED_SHOP_RULES)],
            "is_need_tag": False,
        })
        timestamp = _epoch()
        legacy_transactions = [
            {
                "kind": "station_shop_purchase", "target_id": 99000001,
                "items": [{
                    "id": station_shop.SHOP_RULES[99000001]["reward_id"],
                    "num": 2,
                }], "timestamp": timestamp,
            },
            {
                "kind": "general_shop_purchase", "target_id": 10000006,
                "items": [{
                    "id": station_shop.GENERAL_SHOP_RULES[10000006]["reward_id"],
                    "num": 2,
                }], "timestamp": timestamp,
            },
            {
                "kind": "fixed_shop_purchase", "target_id": 11,
                "items": [{"id": goods_id, "num": 1} for goods_id in fixed_ids],
                "timestamp": timestamp,
            },
        ]
        for transaction in legacy_transactions:
            before_values = deepcopy(values)
            before_transaction = deepcopy(transaction)
            station_shop.ShopProjector(values).apply(
                transaction, *_balances(values),
            )
            self.assertEqual(events.shop_increments(transaction), {160146: 1})
            self.assertEqual((values, transaction), (before_values, before_transaction))

        configured_values = grant_values()
        configured_values[10503] = {"timestamp": 1_793_000_000}
        configured_values[20009] = {
            "shop_item_list": [_store_goods(6, [6000001])],
        }
        configured_tx = {
            "kind": "configured_shop_purchase", "target_id": 6,
            "items": [{"id": 6000001, "num": 2}],
            "timestamp": configured_values[10503]["timestamp"],
            "request": {"servant_uids": []},
        }
        configured_shop.validate_intent(configured_tx)
        configured_shop.Projector(configured_values).preview(
            configured_tx, grant_own(), configured_values,
        )
        self.assertEqual(events.shop_increments(configured_tx), {160146: 1})

        daily_source = daily_values()
        daily_buys = (
            _buy_tx(2002002),
            _asset_buy_tx(2003195, equipment_uids=[77]),
        )
        for transaction in daily_buys:
            projector = daily_shop.Projector(daily_source)
            projector.advance(daily_now)
            daily_shop.validate_intent(transaction)
            projector.preview(
                transaction, deepcopy(daily_source[14009]), daily_source,
            )
            self.assertEqual(events.shop_increments(transaction), {160146: 1})

        refresh = _refresh_tx()
        refresh_projector = daily_shop.Projector(daily_source)
        refresh_projector.advance(daily_now)
        refresh_projector.preview(refresh, daily_source[14009], daily_source)
        self.assertEqual(events.shop_increments(refresh), {})

        read = shop_read_marks.make_transaction(
            20020, {"shop_id": 2}, daily_now,
        )
        shop_read_marks.Projector(daily_source).preview(read, {}, daily_source)
        self.assertEqual(events.shop_increments(read), {})

        resource_state = resource_values()
        for kind, target in (("gold_purchase", 2), ("stamina_purchase", 1)):
            transaction = {
                "kind": kind, "target_id": target, "items": [],
                "timestamp": resource_state[10503]["timestamp"],
            }
            local_resources.ResourceProjector(resource_state).apply(transaction)
            self.assertEqual(events.shop_increments(transaction), {})

        malformed_shop = deepcopy(legacy_transactions[0])
        malformed_shop["items"][0]["num"] = True
        with self.assertRaises(ValueError):
            events.shop_increments(malformed_shop)
        with self.assertRaises(ValueError):
            events.shop_increments({
                "kind": "unlisted_purchase", "target_id": 1,
                "items": [], "timestamp": timestamp,
            })

    def test_favor_gift_uses_actual_gift_count_when_exp_caps_and_rejects_forgery(self):
        before = {
            "archive_id": 1011, "exp": 995,
            "gift_list": [{"id": 50003, "num": 7}],
            "text_list": [1],
        }
        items = [{"id": 50003, "num": 2}]
        transaction = {
            "kind": "favor_gift", "target_id": 1011,
            "items": deepcopy(items), "timestamp": 1_793_000_000,
        }
        after = favor_gifts.favor_gift(1011, before, items)
        self.assertEqual(after["exp"], 1000)
        self.assertEqual(after["gift_list"], [{"id": 50003, "num": 9}])
        original = deepcopy((transaction, before, after))
        self.assertEqual(events.favor_gift_increments(transaction, before, after), {160159: 2})
        self.assertEqual((transaction, before, after), original)

        forged_count = deepcopy(after)
        forged_count["gift_list"][0]["num"] = 8
        with self.assertRaisesRegex(ValueError, "favor-archive-mismatch"):
            events.favor_gift_increments(transaction, before, forged_count)
        bool_forgery = deepcopy(after)
        bool_forgery["gift_list"][0]["num"] = True
        with self.assertRaisesRegex(ValueError, "favor-archive-mismatch"):
            events.favor_gift_increments(transaction, before, bool_forgery)

        invalid_gift = deepcopy(transaction)
        invalid_gift["items"][0]["num"] = True
        with self.assertRaises(ValueError):
            events.favor_gift_increments(invalid_gift, before, after)
        trust_gift = dict(transaction, kind="trust_gift")
        with self.assertRaises(ValueError):
            events.favor_gift_increments(trust_gift, before, after)


class ModernBattleEventTests(unittest.TestCase):
    def test_station_dispatch_is_the_only_native_condition9_fact(self):
        from tests.network.test_h07_station import (
            _epoch, _queue, _transaction, _values,
        )
        from v5_server.business import h07_station as station
        from v5_server.business import h07_station_rules as station_rules

        now = _epoch()
        values = _values(anchor=now)
        own = deepcopy(values[14009])
        dispatch = _transaction(67004, {
            "area_id": 10001, "hour_time": 4, "mimir_id": 10001,
        }, now)
        original = deepcopy((values, own, dispatch))
        accepted, _, _, _ = station.Projector(values).preview(dispatch, own, values)
        after = accepted.render_into(deepcopy(values))
        self.assertEqual(events.station_dispatch_increments(dispatch), {160145: 1})
        self.assertEqual((values, own, dispatch), original)

        finished_values = _values(anchor=now, queue=[
            _queue(start=now - 4 * 3600, hours=4),
        ])
        finish = _transaction(67006, {"area_id": 10001}, now)
        station.Projector(finished_values).preview(
            finish, finished_values[14009], finished_values,
        )
        self.assertEqual(events.station_dispatch_increments(finish), {})

        weekly_values = _values(anchor=now, weekly=1)
        weekly = _transaction(67008, {}, now)
        station.Projector(weekly_values).preview(
            weekly, weekly_values[14009], weekly_values,
        )
        self.assertEqual(events.station_dispatch_increments(weekly), {})

        skill_values = _values(anchor=now)
        mimir = skill_values[67001]["mimir"][0]
        mimir["skill"][0]["skill_level"] = 1
        skill = _transaction(67002, {
            "mimir_id": mimir["mimir_id"], "skill_id": mimir["skill"][0]["skill_id"],
        }, now)
        station.Projector(skill_values).preview(
            skill, skill_values[14009], skill_values,
        )
        self.assertEqual(events.station_dispatch_increments(skill), {})

        unlock_values = _values(anchor=now)
        unlock_id = next(iter(station_rules.LEVEL_CONFIG[5]["meow"]))
        unlock_values[67001]["mimir"] = [
            row for row in unlock_values[67001]["mimir"]
            if row["mimir_id"] != unlock_id
        ]
        unlock = _transaction(67010, {"mimir_id": unlock_id}, now)
        station.Projector(unlock_values).preview(
            unlock, unlock_values[14009], unlock_values,
        )
        self.assertEqual(events.station_dispatch_increments(unlock), {})

        with self.assertRaises(ValueError):
            events.station_dispatch_increments({
                "kind": "station_read", "target_id": 1, "items": [],
                "timestamp": now, "request": {},
            })
        malformed = deepcopy(dispatch)
        malformed["request"]["area_id"] = True
        with self.assertRaises(ValueError):
            events.station_dispatch_increments(malformed)
        self.assertEqual(after[67001]["explore_queue"][-1]["area_id"], 10001)

    def test_battle_c405_uses_only_source_supported_chapters_and_request_count(self):
        from tests.network.test_h08_resource_battle_rpc import values as resource_values
        from tests.network.test_h08_equip_battles import (
            fixture as equip_values, transaction as equip_transaction,
        )
        from tests.network.test_h08_joint_rotation import (
            battle as joint_transaction, values as joint_values,
        )
        from v5_server.business import h08_equip_battle_rules as equip_rules
        from v5_server.business import h08_equip_battles as equip_battles
        from v5_server.business import h08_joint_rotation as joint
        from v5_server.business import h08_resource_battle_rules as resource_rules
        from v5_server.business import h08_resource_battles as resource_battles

        expected_resource_chapters = {2011, 2012, 2013, 2014, 2015, 2016, 204}
        self.assertEqual(
            {row["chapter_id"] for row in resource_rules.STAGES.values()
             if row["battle_type"] == 2},
            expected_resource_chapters,
        )
        self.assertEqual({row["chapter_id"] for row in equip_rules.STAGES.values()}, {202})
        self.assertEqual(
            {resource_rules.STAGES[stage]["chapter_id"] for stage in joint.STAGE_IDS},
            {203},
        )
        self.assertEqual(events._BATTLE_C405_CHAPTERS,
                         expected_resource_chapters | {202, 203})

        source = resource_values()
        now = source[15009]["last_fatigue_recover_time"]
        for chapter in sorted(expected_resource_chapters):
            stage_id = next(
                stage_id for stage_id, row in resource_rules.STAGES.items()
                if row["chapter_id"] == chapter
            )
            for sweep in (False, True):
                tx = resource_battles.make_transaction(
                    stage_id, 10000 + chapter + int(sweep), now,
                    battle_times=2, sweep=sweep,
                )
                self.assertIsNotNone(tx)
                tx["request"]["rng_seed"] = "0123456789abcdef0123456789abcdef"
                original = deepcopy((tx, source))
                resource_battles.Projector(source).preview(
                    tx, source[14009], source,
                )
                expected = {
                    ident: 2 for ident in tasks.ALL_IDS
                    for row in (tasks.native_task(ident),)
                    if row["condition"] == 405 and chapter in row["additional_parameter"]
                }
                self.assertEqual(events.battle_clear_increments(tx), expected)
                self.assertEqual((tx, source), original)
                self.assertNotIn(160173, events.battle_clear_increments(tx))
                self.assertNotIn(172143, events.battle_clear_increments(tx))

        values, own, _, _ = equip_values()
        for sweep in (False, True):
            tx = equip_transaction(
                values, stage_id=2020011, count=2, sweep=sweep,
                seed="00000000000000000000000000000001",
                battle_id=200 + int(sweep),
            )
            equip_battles.Projector(values).preview(tx, own, values)
            expected = {
                ident: 2 for ident in tasks.ALL_IDS
                for row in (tasks.native_task(ident),)
                if row["condition"] == 405 and 202 in row["additional_parameter"]
            }
            self.assertEqual(events.battle_clear_increments(tx), expected)

        joint_source = joint_values()
        joint_stage = next(
            stage for stage in joint.STAGE_IDS
            if resource_rules.STAGES[stage]["rotation_group"] == 2
        )
        for sweep in (False, True):
            tx = joint_transaction(group=2, count=3, sweep=sweep)
            tx["request"]["rng_seed"] = "0123456789abcdef0123456789abcdef"
            self.assertEqual(tx["target_id"], joint_stage)
            joint.Projector(joint_source).preview(tx, joint_source[14009], joint_source)
            self.assertEqual(events.battle_clear_increments(tx), {160220: 3})

        bad_count = deepcopy(tx)
        bad_count["request"]["battle_times"] = True
        with self.assertRaises(ValueError):
            events.battle_clear_increments(bad_count)
        with self.assertRaises(ValueError):
            events.battle_clear_increments({
                "kind": "resource_query", "target_id": 2010101,
                "items": [], "timestamp": now, "request": {},
            })

    def test_equipment_facts_require_actual_new_uid_delta_and_sweep_5star(self):
        from tests.network.test_h08_equip_battles import (
            fixture as equip_values, transaction as equip_transaction,
        )
        from tests.network.test_h08_daily_shop import (
            _NOW as shop_now, _asset_buy_tx, _values as shop_values,
        )
        from tests.network.test_h08_item_grants import _own as grant_own, _values as grant_values
        from v5_server.business import h08_daily_shop as daily_shop
        from v5_server.business import h08_equip_battles as equip_battles
        from v5_server.business import h08_item_grant_rules as grant_rules
        from v5_server.business import h08_item_use as item_use

        expected_c301 = {
            ident: 1 for ident in tasks.ALL_IDS
            for row in (tasks.native_task(ident),)
            if row["condition"] == 301 and row["additional_parameter"] == [5]
        }
        values, own, _, _ = equip_values()
        original_equip_state = deepcopy((values, own))
        for sweep in (False, True):
            before = deepcopy(values)
            tx = equip_transaction(
                values, stage_id=2020075, count=1, sweep=sweep,
                seed="00000000000000000000000000000002",
                battle_id=300 + int(sweep),
            )
            trial, _, _, _ = equip_battles.Projector(values).preview(tx, own, values)
            after = deepcopy(values)
            after[13009] = deepcopy(trial._provider_updates[13009])
            actual_new_uids = sorted(
                {row["equip_id"] for row in after[13009]["equip_list"]}
                - {row["equip_id"] for row in before[13009]["equip_list"]}
            )
            self.assertEqual(actual_new_uids, tx["request"]["new_equip_ids"])
            result = events.equipment_acquisition_increments(tx, before, after)
            self.assertEqual(result, {**expected_c301, **({160223: 1} if sweep else {})})
            self.assertEqual((values, own), original_equip_state)

        # A real lower-difficulty sweep has no five-star output, so c481 stays
        # at zero even though the source projector remains valid.
        no_five_values, no_five_own, _, _ = equip_values()
        no_five_tx = equip_transaction(
            no_five_values, stage_id=2020011, count=1, sweep=True,
            seed="00000000000000000000000000000001", battle_id=303,
        )
        no_five_trial, _, _, _ = equip_battles.Projector(no_five_values).preview(
            no_five_tx, no_five_own, no_five_values,
        )
        no_five_after = deepcopy(no_five_values)
        no_five_after[13009] = deepcopy(no_five_trial._provider_updates[13009])
        self.assertNotIn(160223, events.equipment_acquisition_increments(
            no_five_tx, no_five_values, no_five_after,
        ))

        shop_source = shop_values()
        shop_source[13009] = {"is_init": 0, "equip_list": []}
        original_shop_source = deepcopy(shop_source)
        shop_tx = _asset_buy_tx(2003195, equipment_uids=[77])
        shop_projector = daily_shop.Projector(shop_source)
        shop_projector.advance(shop_now)
        shop_trial, _, _, _ = shop_projector.preview(
            shop_tx, deepcopy(shop_source[14009]), shop_source,
        )
        shop_after = deepcopy(shop_source)
        shop_after[13009] = deepcopy(shop_trial._provider_updates[13009])
        self.assertEqual(
            sorted({row["equip_id"] for row in shop_after[13009]["equip_list"]}
                   - {row["equip_id"] for row in shop_source[13009]["equip_list"]}),
            [77],
        )
        self.assertEqual(events.equipment_acquisition_increments(
            shop_tx, shop_source, shop_after,
        ), {})  # this configured shop output is known four-star gear
        self.assertEqual(shop_source, original_shop_source)

        # The accepted local asset-choice source currently contains no type-7
        # output. Keep it a validated no-op and reject no fact from a forged
        # after-provider UID difference.
        for options in item_use.ASSET_CHOICE_PACKAGES.values():
            self.assertTrue(all(grant_rules.ITEM_RULES[item_id]["type"] != 7
                                for item_id, _count in options))
        item_values, item_own = grant_values(), grant_own()
        original_item_state = deepcopy((item_values, item_own))
        item_tx = item_use.make_transaction(17012, {"use_item_list": [{
            "item_info": {"id": 30024, "num": 1}, "use_list": [1],
        }]}, 1_793_000_000)
        self.assertEqual(item_tx["kind"], "asset_item_use")
        item_trial, _, _, _ = item_use.Projector(item_values).preview(
            item_tx, item_own, item_values,
        )
        item_after = deepcopy(item_values)
        item_after.update(deepcopy(item_trial._provider_updates))
        self.assertEqual(events.equipment_acquisition_increments(
            item_tx, item_values, item_after,
        ), {})
        forged_asset_after = deepcopy(item_after)
        forged_asset_after[13009]["equip_list"].append({
            "equip_id": 90001, "prefab_id": 410001, "exp": 0,
            "hero_id": 0, "is_lock": False, "now_break_level": 0,
            "race": 0, "enchant_slot_list": [],
        })
        self.assertEqual(events.equipment_acquisition_increments(
            item_tx, item_values, forged_asset_after,
        ), {})
        self.assertEqual((item_values, item_own), original_item_state)

        forged = deepcopy(after)
        forged[13009]["equip_list"].append({
            "equip_id": 99999, "prefab_id": 410001, "exp": 0,
            "hero_id": 0, "is_lock": False, "now_break_level": 0,
            "race": 0, "enchant_slot_list": [],
        })
        with self.assertRaisesRegex(ValueError, "equipment-uid-mismatch"):
            events.equipment_acquisition_increments(tx, before, forged)

        malformed = deepcopy(tx)
        malformed["request"]["new_equip_ids"] = [True]
        with self.assertRaises(ValueError):
            events.equipment_acquisition_increments(malformed, before, after)
        duplicate_provider = deepcopy(after)
        duplicate_provider[13009]["equip_list"].append(
            deepcopy(duplicate_provider[13009]["equip_list"][-1]),
        )
        with self.assertRaises(ValueError):
            events.equipment_acquisition_increments(tx, before, duplicate_provider)


if __name__ == '__main__':
    unittest.main()
