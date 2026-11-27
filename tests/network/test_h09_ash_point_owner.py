from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h08_activity_point_rewards as ash_points


ASH_ACTIVITY_ID = 3639701
ASH_REWARD_ID = 363970101


def _ash_provider(**overrides) -> dict:
    provider = {
        "activity_id": ASH_ACTIVITY_ID,
        "point": 80,
        "reward_list": [ASH_REWARD_ID],
    }
    provider.update(overrides)
    return provider


class AshPointOwnerTests(unittest.TestCase):
    def test_seed_selector_chooses_ash_row_in_either_order_and_detaches_it(self):
        ash = _ash_provider(extra_schema_field={"kept": True})
        other_activity = {
            "activity_id": 12345,
            "point": "opaque legacy value",
            "reward_list": [True],
        }
        for records in (
            [
                {"command": 60201, "values": other_activity},
                {"command": 60201, "values": ash},
            ],
            [
                {"command": 60201, "values": ash},
                {"command": 60201, "values": other_activity},
            ],
        ):
            with self.subTest(order=[row["values"]["activity_id"] for row in records]):
                before = deepcopy(records)
                selected = ash_points.select_seed_provider(records)
                self.assertEqual(selected, ash)
                self.assertIsNot(selected, ash)
                selected["reward_list"].append(999)
                self.assertEqual(records, before)

    def test_seed_selector_rejects_duplicate_ash_rows(self):
        records = [
            {"command": 60201, "values": _ash_provider()},
            {"command": 60201, "values": _ash_provider(point=90)},
        ]
        with self.assertRaisesRegex(ValueError, "seed-provider-duplicate"):
            ash_points.select_seed_provider(records)

    def test_seed_selector_strictly_validates_ash_and_ignores_other_activities(self):
        malformed_ash = _ash_provider(reward_list=[True])
        with self.assertRaisesRegex(ValueError, "provider-receipts-invalid"):
            ash_points.select_seed_provider([
                {"command": 60201, "values": malformed_ash},
            ])

        self.assertIsNone(ash_points.select_seed_provider([
            {"command": 60201, "values": {
                "activity_id": 12345,
                "point": True,
                "reward_list": [False],
            }},
        ]))

    def test_constructor_rejects_malformed_ash_but_ignores_other_activity(self):
        with self.assertRaisesRegex(ValueError, "provider-point-invalid"):
            ash_points.Projector({60201: _ash_provider(point=True)})

        other = {"activity_id": 12345, "point": True, "reward_list": [False]}
        before = deepcopy(other)
        projector = ash_points.Projector({60201: other})
        self.assertIsNone(projector._provider)
        self.assertFalse(projector.observe_ash_balance(5))
        self.assertEqual(other, before)

    def test_observation_updates_point_and_preserves_claims_and_extra_fields(self):
        provider = _ash_provider(
            reward_list=[ASH_REWARD_ID, 363970102],
            extra_schema_field={"nested": [1, 2]},
        )
        values = {60201: provider}
        before = deepcopy(values)
        projector = ash_points.Projector(values)

        self.assertTrue(projector.observe_ash_balance(120))
        self.assertEqual(values, before)
        expected = deepcopy(provider)
        expected["point"] = 120
        rendered = projector.render_into({})
        self.assertEqual(rendered, {60201: expected})
        self.assertEqual(provider, before[60201])

    def test_observation_changes_only_point_when_optional_receipt_field_is_absent(self):
        provider = {"activity_id": ASH_ACTIVITY_ID, "point": 8, "opaque": "preserve"}
        projector = ash_points.Projector({60201: provider})

        self.assertTrue(projector.observe_ash_balance(9))
        self.assertEqual(projector.render_into({}), {
            60201: {"activity_id": ASH_ACTIVITY_ID, "point": 9, "opaque": "preserve"},
        })

    def test_fresh_missing_provider_is_created_with_empty_receipts(self):
        values = {11001: {"activity_list": []}}
        before = deepcopy(values)
        projector = ash_points.Projector(values)

        self.assertTrue(projector.observe_ash_balance(0, fresh=True))
        self.assertEqual(values, before)
        self.assertEqual(projector.render_into({}), {
            60201: {
                "activity_id": ASH_ACTIVITY_ID,
                "point": 0,
                "reward_list": [],
            },
        })

    def test_missing_legacy_provider_does_not_rebuild_claim_history(self):
        values = {11001: {"activity_list": []}}
        before = deepcopy(values)
        projector = ash_points.Projector(values)

        self.assertFalse(projector.observe_ash_balance(12, fresh=False))
        self.assertIsNone(projector._provider)
        self.assertEqual(values, before)
        with self.assertRaisesRegex(ValueError, "render-provider-invalid"):
            projector.render_into({})

    def test_invalid_observed_balance_is_atomic(self):
        initial = _ash_provider(point=77, extra_schema_field={"keep": True})
        for point in (True, 1.0, -1, ash_points.INT32_MAX + 1, 0x1_0000_0000):
            with self.subTest(point=point):
                projector = ash_points.Projector({60201: initial})
                before = deepcopy(projector._provider)
                with self.assertRaisesRegex(ValueError, "provider-point-invalid"):
                    projector.observe_ash_balance(point)
                self.assertEqual(projector._provider, before)

        missing = ash_points.Projector({})
        with self.assertRaisesRegex(ValueError, "provider-point-invalid"):
            missing.observe_ash_balance(True, fresh=True)
        self.assertIsNone(missing._provider)

    def test_observation_accepts_int32_boundaries(self):
        projector = ash_points.Projector({})
        self.assertTrue(projector.observe_ash_balance(0, fresh=True))
        self.assertTrue(projector.observe_ash_balance(ash_points.INT32_MAX))
        self.assertEqual(projector._provider["point"], ash_points.INT32_MAX)


if __name__ == "__main__":
    unittest.main()
