"""Regression tests for the native canteen furniture provider shape."""
from copy import deepcopy
from datetime import datetime, timezone
import unittest

from v5_server.business import (
    h08_backhome_details,
    h08_canteen_business,
    h09_receipts,
)


NOW = int(datetime(2026, 11, 10, 12, 0, tzinfo=timezone.utc).timestamp())


def _fixture(*, level=1, balance=100_000):
    own = {"hero_info_list": [], "archives": []}
    home, rich = h08_backhome_details.fresh_backhome(own, NOW)
    for row in home["canteen_furnitures"]:
        row["level"] = level
    return own, {58001: home, 58003: rich}, {2: balance}, {2: 15009}


class CanteenFurnitureUpgradeTests(unittest.TestCase):
    def test_upgrade_debits_item2_and_renders_root_level_furniture(self):
        own, values, balances, sources = _fixture()
        original = deepcopy(values)
        request = {"uid": 1}
        transaction = h08_canteen_business.make_transaction(58116, request, NOW)
        projector = h08_canteen_business.Projector(values)

        projector.apply(transaction, own, values, balances, sources)
        rendered = projector.render_into(deepcopy(values))
        furniture = next(row for row in rendered[58001]["canteen_furnitures"]
                         if row["uid"] == 1)
        canteen = next(row for row in rendered[58001]["canteens"] if row["id"] == 4)
        dto = projector.private_response_dto()

        self.assertEqual(furniture["level"], 2)
        self.assertNotIn("canteen_furnitures", canteen)
        self.assertEqual(balances[2], 50_000)
        self.assertEqual(sources[2], 15009)
        self.assertEqual(values, original)
        self.assertEqual(
            h08_canteen_business.response_for_transition(58116, request, transaction, dto),
            {"result": 0},
        )
        self.assertEqual(
            h08_canteen_business.notifications_for_transition(58116, transaction, dto),
            [(17023, "p17_pb.sc_17023", {"normal_items": [{"id": 2, "num": 50_000}]})],
        )

    def test_max_level_and_insufficient_balance_reject_without_mutation(self):
        for level, balance, error in (
            (3, 100_000, "furniture-upgrade-max-level"),
            (1, 49_999, "furniture-upgrade-currency-unavailable"),
        ):
            with self.subTest(level=level, balance=balance):
                own, values, balances, sources = _fixture(level=level, balance=balance)
                projector = h08_canteen_business.Projector(values)
                before_projector = deepcopy(projector.__dict__)
                before_values = deepcopy(values)
                before_balances = dict(balances)
                before_sources = dict(sources)
                transaction = h08_canteen_business.make_transaction(
                    58116, {"uid": 1}, NOW,
                )

                with self.assertRaisesRegex(ValueError, error):
                    projector.apply(transaction, own, values, balances, sources)

                self.assertEqual(projector.__dict__, before_projector)
                self.assertEqual(values, before_values)
                self.assertEqual(balances, before_balances)
                self.assertEqual(sources, before_sources)

    def test_repeatable_item2_upgrade_has_explicit_sqlite_no_reward_receipt_policy(self):
        classification = h09_receipts._role_kind_classification(
            "canteen_furniture_upgraded",
        )
        self.assertEqual(
            classification,
            ("no_receipt", "repeatable-item2-debit-without-reward-receipt"),
        )


if __name__ == "__main__":
    unittest.main()
