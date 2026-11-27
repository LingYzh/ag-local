"""Acquisition identifiers remain reserved after their live rows disappear."""
from types import SimpleNamespace
import unittest

from v5_server.business.h07_gear_rpc import next_instance_ids, preview_values_with_balances
from v5_server.business.h07_settings_store import (
    SettingsStoreError, _extend_granted_role_targets,
)


class InstanceReservationsTest(unittest.TestCase):
    def test_grant_preview_sees_prior_furniture_and_material_earnings(self):
        values = {17009: {"material_list": [{"id": 40001, "num": 2, "time_valid": 0}]},
                  58001: {"furnitures": [{"furniture_id": 952203, "num": 3, "give_num": 2}]}}
        result = preview_values_with_balances(values,
            {40001: 8, 40002: 4, 952203: 11, 952207: 2},
            {40001: 17009, 40002: 17009, 952203: 58001, 952207: 58001})
        self.assertEqual(result[17009]["material_list"], [
            {"id": 40001, "num": 8, "time_valid": 0}, {"id": 40002, "num": 4}])
        self.assertEqual(result[58001]["furnitures"], [
            {"furniture_id": 952203, "num": 11, "give_num": 2},
            {"furniture_id": 952207, "num": 2, "give_num": 0}])
        self.assertEqual(values[58001]["furnitures"][0]["num"], 3)

    def test_consumed_servants_remain_reserved_and_can_be_refined(self):
        initial = {"servant_lock": {7}, "servant_refine": {7}}
        plan = SimpleNamespace(_settings_store=SimpleNamespace(_allowed_role_targets=initial))
        acquisition = {"kind": "configured_shop_purchase", "request": {"servant_uids": [8, 9]}}
        state = {"role_transactions": [acquisition,
                 {"kind": "servant_refine", "target_id": 8, "request": {}}]}
        self.assertEqual(next_instance_ids(plan, state, 2), [10, 11])
        self.assertEqual(initial, {"servant_lock": {7}, "servant_refine": {7}})
        targets = {kind: set(ids) for kind, ids in initial.items()}
        _extend_granted_role_targets(targets, acquisition)
        self.assertEqual(targets["servant_refine"], {7, 8, 9})

    def test_reused_or_skipped_identifiers_are_rejected(self):
        for values in ([7], [9], [8, 8], [True]):
            with self.subTest(values=values), self.assertRaises(SettingsStoreError):
                _extend_granted_role_targets({"servant_lock": {7}}, {
                    "kind": "configured_shop_purchase", "request": {"servant_uids": values},
                })

    def test_consecutive_engraving_purchases_reserve_equipment_across_transactions(self):
        from v5_server.business.h09_receipts import extract_role_capability_delta
        maximum = {"servant": 7, "equipment": 2338}
        for expected in ([2339, 2340], [2341]):
            purchase = {"kind": "configured_shop_purchase", "target_id": 32,
                        "request": {"servant_uids": [], "equipment_uids": expected}}
            delta = extract_role_capability_delta(purchase, highwater=maximum)
            self.assertEqual(delta["granted"]["equip_lock"], expected)
            self.assertEqual(delta["granted"]["equip_decompose"], expected)
            self.assertEqual(delta["highwater"], {"servant": 7, "equipment": expected[-1]})
            maximum = delta["highwater"]
        with self.assertRaises(SettingsStoreError):
            _extend_granted_role_targets({"equip_lock": {2341}}, purchase)

    def test_overflow_and_absent_capabilities_are_rejected(self):
        plan = SimpleNamespace(_settings_store=SimpleNamespace(
            _allowed_role_targets={"servant_lock": {0xFFFFFFFFFFFFFFFF}}))
        with self.assertRaises(ValueError):
            next_instance_ids(plan, {"role_transactions": []}, 1)
        with self.assertRaises(ValueError):
            next_instance_ids(SimpleNamespace(), {"role_transactions": []}, 1)


if __name__ == "__main__":
    unittest.main()
