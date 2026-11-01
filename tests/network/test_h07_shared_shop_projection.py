"""Independent shop domains must retain each other's ledger-order views."""
from copy import deepcopy
from types import SimpleNamespace
import unittest

from v5_server.business import h07_gear_rpc as gear


def shop(ident, count):
    return {"shop_id": ident, "refresh_times": 0, "is_need_tag": False,
            "goods_list": [{"goods_id": ident * 100, "buy_times": count,
                            "next_refresh_timestamp": 0}]}


class SharedShopProjectionTests(unittest.TestCase):
    def test_domains_have_distinct_checkpoint_keys(self):
        daily = SimpleNamespace(PROVIDER_COMMAND=20009)
        configured = SimpleNamespace(PROVIDER_COMMAND=20009, REPLAY_KEY=(20009, "configured"))
        self.assertNotEqual(gear.projector_key(daily), gear.projector_key(configured))

    def test_partial_patches_keep_both_domains_and_unrelated_rows(self):
        seed = {"shop_item_list": [shop(2, 0), shop(11, 0), shop(99, 3)]}
        original = deepcopy(seed)

        class PartialProjector:
            def __init__(self, ident, count):
                self._provider = {"shop_item_list": [shop(ident, count)]}
                self.ident = ident

            def replay_into(self, values):
                values[20009] = gear.merge_shop_provider(
                    values[20009], self._provider, {self.ident}, detached=False)

        domains = {(20009, "configured"): PartialProjector(11, 7),
                   20009: PartialProjector(2, 1)}
        result = gear.replay_provider_values({20009: seed}, domains)
        self.assertEqual(result[20009]["shop_item_list"],
                         [shop(2, 1), shop(11, 7), shop(99, 3)])
        self.assertEqual(seed, original)
        detached = gear.merge_shop_provider(result[20009],
                                            {"shop_item_list": [shop(11, 8)]}, {11})
        detached["shop_item_list"][2]["goods_list"][0]["buy_times"] = 999
        self.assertEqual(seed, original)

    def test_patch_cannot_replace_another_domains_shop(self):
        with self.assertRaisesRegex(ValueError, "patch-invalid"):
            gear.merge_shop_provider({"shop_item_list": [shop(2, 0)]},
                                     {"shop_item_list": [shop(99, 0)]}, {2})

    def test_duplicate_base_or_patch_is_rejected(self):
        for base, patch in (([shop(2, 0)] * 2, [shop(2, 1)]),
                            ([shop(2, 0)], [shop(2, 1)] * 2)):
            with self.assertRaises(ValueError):
                gear.merge_shop_provider({"shop_item_list": base},
                                         {"shop_item_list": patch}, {2})


if __name__ == "__main__":
    unittest.main()
