"""Contracts recovered from the remaining official remote shop catalog."""
from copy import deepcopy
import unittest

from v5_server.business import h08_configured_shop as shop
from v5_server.business import h08_configured_shop_rules as rules

NOW = 1793030400


def fixture(shop_id, goods_ids, *, ordinary=20, free=10, paid=1000):
    own = {'hero_info_list': [], 'piece_list': []}
    values = {
        10503: {'timestamp': NOW},
        12009: {'user_level': 100},
        15009: {'currency_list': [
            {'id': 1, 'num': ordinary}, {'id': 2, 'num': 1000},
            {'id': 31, 'num': paid}, {'id': 32, 'num': free}]},
        17009: {'material_list': []},
        32009: {'icon_list': [], 'poster_background_list': []},
        20009: {'shop_item_list': [{'shop_id': shop_id, 'refresh_times': 0,
            'is_need_tag': 0, 'goods_list': [{'goods_id': ident, 'buy_times': 0,
                'next_refresh_timestamp': 0} for ident in goods_ids]}]},
    }
    return own, values


def intent(shop_id, goods_id, quantity=1):
    return {'kind': 'configured_shop_purchase', 'target_id': shop_id,
        'items': [{'id': goods_id, 'num': quantity}], 'timestamp': NOW,
        'request': {'servant_uids': []}}


class RemainingShopTests(unittest.TestCase):
    def test_level_pack_requires_current_account_level_at_the_boundary(self):
        rule = rules.SKU_RULES[4][4031205]
        self.assertFalse(shop._level_available({}, rule['config'], {12009: {'user_level': 4}}))
        self.assertTrue(shop._level_available({}, rule['config'], {12009: {'user_level': 5}}))
        with self.assertRaisesRegex(ValueError, 'level-provider-missing'):
            shop._level_available({}, rule['config'], {})

    def test_skin_bundle_uses_recharge_description_and_not_conflicting_itemcfg(self):
        # Both tables exist, but ShopAction selects RechargeShopDescriptionCfg.
        self.assertEqual(shop.transaction_rewards(intent(4, 3001085)), [
            {'id': 5, 'num': 10}, {'id': 20003, 'num': 5}, {'id': 106604, 'num': 1}])

    def test_discount_is_the_frozen_cheap_quote_not_a_second_percentage(self):
        _, values = fixture(4, [4034517], free=10000)
        self.assertEqual(shop._purchase_quote(4, 4034517, 1, NOW, values),
                         [{'id': 32, 'num': 5600}])
        self.assertEqual(shop._purchase_costs(4, [(4034517, 1)], NOW, values), {32: 5600})

    def test_type2_quote_keeps_zero_primary_row_and_recomputes_pooled_debits(self):
        _, values = fixture(17, [17000002], ordinary=20, free=10, paid=1000)
        self.assertEqual(shop._purchase_quote(17, 17000002, 1, NOW, values),
                         [{'id': 1, 'num': 20}, {'id': 32, 'num': 960}])
        self.assertEqual(shop._purchase_costs(17, [(17000002, 1)], NOW, values),
                         {1: 20, 32: 10, 31: 950})
        values[15009]['currency_list'][0]['num'] = 0
        self.assertEqual(shop._purchase_quote(17, 17000002, 1, NOW, values),
                         [{'id': 1, 'num': 0}, {'id': 32, 'num': 980}])

    def test_free_quote_has_a_zero_row_but_no_wallet_debit(self):
        _, values = fixture(308, [200010000])
        self.assertEqual(shop._purchase_quote(308, 200010000, 1, NOW, values),
                         [{'id': 32, 'num': 0}])
        self.assertEqual(shop._purchase_costs(308, [(200010000, 1)], NOW, values), {})

    def test_type2_batch_allocates_pre_request_primary_balance_only_once(self):
        _, values = fixture(17, [17000002, 17000003], ordinary=100, free=2000, paid=0)
        for sku in (17000002, 17000003):
            self.assertEqual(shop._purchase_quote(17, sku, 1, NOW, values),
                             [{'id': 1, 'num': 100}, {'id': 32, 'num': 880}])
        self.assertEqual(shop._purchase_costs(17, [(17000002, 1), (17000003, 1)], NOW, values),
                         {1: 100, 32: 1860})

    def test_missing_repeated_skin_field_is_empty_and_grant_is_durable(self):
        from v5_server.business import h08_item_grants as grants
        own, values = fixture(17, [17000002])
        # The approved provider omits this repeated protobuf field for heroes
        # who own only their default skin (including hero 1058).
        own['hero_info_list'] = [{'hero_base_info': {'id': 1058}, 'unlock': 1}]
        before = deepcopy(own)
        result = grants.grant_rewards(own, values, [{'id': 105804, 'num': 1}], NOW)
        self.assertEqual(result.own['hero_info_list'][0]['unlocked_skin'],
                         [{'skin_id': 105804, 'time': 0}])
        self.assertEqual(result.own['hero_info_list'][0]['unlock'], 1)
        self.assertEqual(own, before)

    def test_chain_free_reward_requires_the_paid_predecessor_and_is_atomic(self):
        own, values = fixture(308, [200010001, 200010002, 200010003])
        projection = shop.Projector(values)
        original = projection.values()
        with self.assertRaisesRegex(ValueError, 'prerequisite-not-purchased'):
            projection.preview(intent(308, 200010003), own, values)
        self.assertEqual(projection.values(), original)
        self.assertEqual(values[20009], original[20009])
        first, _, costs, refunds = projection.preview(intent(308, 200010001), own, values)
        self.assertEqual(costs, {})
        self.assertEqual(refunds, {1: 100})
        self.assertEqual(first.values()[20009]['shop_item_list'][0]['goods_list'][0]['buy_times'], 1)
        # The following free tier still requires the intervening paid tier.
        current_values = first.render_into(deepcopy(values))
        with self.assertRaisesRegex(ValueError, 'prerequisite-not-purchased'):
            first.preview(intent(308, 200010003), own, current_values)

    def test_periodic_and_rmb_rows_cannot_fall_through_to_stack_grants(self):
        with self.assertRaisesRegex(ValueError, 'fulfillment-unsupported'):
            shop.transaction_rewards(intent(4, 4034511))
        paid_sku = next(ident for ident, rule in rules.SKU_RULES[3].items()
                        if rule['config'].get('cost_type') == 1)
        with self.assertRaises(ValueError):
            shop.validate_intent(intent(3, paid_sku))

    def test_pooled_funds_cannot_be_replaced_by_this_purchase_rewards(self):
        own, values = fixture(308, [200010001, 200010002], ordinary=0, free=5, paid=5)
        values[20009]['shop_item_list'][0]['goods_list'][0]['buy_times'] = 1
        original_own, original_values = deepcopy(own), deepcopy(values)
        with self.assertRaisesRegex(ValueError, 'wallet-cost-unavailable'):
            shop.Projector(values).preview(intent(308, 200010002), own, values)
        self.assertEqual(own, original_own)
        self.assertEqual(values, original_values)


if __name__ == '__main__':
    unittest.main()
