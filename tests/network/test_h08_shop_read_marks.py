from copy import deepcopy
import unittest

from v5_server.business import h08_shop_read_marks as marks


class ShopReadMarksTests(unittest.TestCase):
    def setUp(self):
        self.values = {20009: {"shop_item_list": [
            {"shop_id": 1, "is_need_tag": True, "refresh_times": 2,
             "goods_list": [{"goods_id": 10, "buy_times": 3}]},
            {"shop_id": 14, "is_need_tag": True, "refresh_times": 0, "goods_list": []},
        ]}}
        self.transaction = marks.make_transaction(20020, {"shop_id": 1}, 100)

    def test_clear_one_tag_without_changing_source_own_or_wallet(self):
        original = deepcopy(self.values)
        own, balances, sources = {"owned": True}, {2: 25}, {2: 15009}
        projector = marks.Projector(self.values)
        self.assertEqual(projector.apply(self.transaction, own, self.values, balances, sources), [])
        output = projector.render_into(deepcopy(self.values))
        expected = deepcopy(original)
        expected[20009]["shop_item_list"][0]["is_need_tag"] = False
        self.assertEqual(output, expected)
        self.assertEqual(self.values, original)
        self.assertEqual((own, balances, sources), ({"owned": True}, {2: 25}, {2: 15009}))

    def test_render_preserves_intervening_purchase_refresh_and_unrelated_shop(self):
        projector = marks.Projector(self.values)
        projector.apply(self.transaction, {}, self.values, {}, {})
        current = deepcopy(self.values)
        current[20009]["shop_item_list"][0]["refresh_times"] = 10
        current[20009]["shop_item_list"][0]["goods_list"][0]["buy_times"] = 9
        current[20009]["shop_item_list"][1]["goods_list"].append({"goods_id": 88})
        expected = deepcopy(current)
        expected[20009]["shop_item_list"][0]["is_need_tag"] = False
        self.assertEqual(projector.render_into(current), expected)
        current[20009]["shop_item_list"][0]["goods_list"][0]["buy_times"] = 100
        self.assertNotEqual(projector._provider, current[20009])

    def test_repeated_clear_has_no_further_provider_effect(self):
        projector = marks.Projector(self.values)
        projector.apply(self.transaction, {}, self.values, {}, {})
        after = projector.render_into(deepcopy(self.values))
        next_projector, own, costs, refunds = projector.preview(self.transaction, {}, after)
        self.assertEqual(next_projector.render_into(deepcopy(after)), after)
        self.assertEqual((own, costs, refunds), ({}, {}, {}))

    def test_unknown_shop_and_invalid_rows_are_atomic(self):
        projector = marks.Projector(self.values)
        original = deepcopy(projector.__dict__)
        bad = marks.make_transaction(20020, {"shop_id": 999}, 100)
        with self.assertRaises(ValueError):
            projector.apply(bad, {}, self.values, {}, {})
        self.assertEqual(projector.__dict__, original)
        for mutation in (lambda rows: rows.append(deepcopy(rows[0])),
                         lambda rows: rows[0].update(is_need_tag=1)):
            values = deepcopy(self.values)
            mutation(values[20009]["shop_item_list"])
            self.assertEqual(marks.allowed_targets(values), {"shop_read_mark": set()})
            with self.assertRaises(ValueError):
                projector.apply(self.transaction, {}, values, {}, {})
            self.assertEqual(projector.__dict__, original)

    def test_strict_request_and_intent(self):
        for command, request, now in (
            (True, {"shop_id": 1}, 100), (20020, {"shop_id": True}, 100),
            (20020, {"shop_id": 0}, 100), (20020, {"shop_id": 1, "extra": 2}, 100),
            (20020, {"shop_id": 1}, True), (20020, {"shop_id": 1}, 2**32),
        ):
            self.assertIsNone(marks.make_transaction(command, request, now))
        for key, value in (("items", [{"id": 2, "num": 1}]), ("request", {"x": 1}),
                           ("target_id", True), ("timestamp", 0)):
            bad = dict(self.transaction, **{key: value})
            with self.assertRaises(ValueError):
                marks.validate_intent(bad)


if __name__ == '__main__':
    unittest.main()
