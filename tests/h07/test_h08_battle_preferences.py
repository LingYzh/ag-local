from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h08_battle_preferences as preferences


_OWN = {"unchanged": True}


class H08BattlePreferencesTests(unittest.TestCase):
    def test_make_transaction_accepts_only_captured_type_and_binary_sign(self):
        self.assertEqual(
            preferences.make_transaction(13054, {"type": 2, "sign": 1}, 100),
            {
                "kind": "battle_auto_decompose",
                "target_id": 2,
                "items": [],
                "timestamp": 100,
                "request": {"type": 2, "sign": 1},
            },
        )
        for request in (
            {"type": 1, "sign": 1},
            {"type": 3, "sign": 1},
            {"type": True, "sign": 1},
            {"type": 2, "sign": True},
            {"type": 2, "sign": 2},
            {"type": 2, "sign": 0, "extra": 1},
        ):
            with self.subTest(request=request):
                self.assertIsNone(preferences.make_transaction(13054, request, 100))
        self.assertIsNone(preferences.make_transaction(13053, {"type": 2, "sign": 1}, 100))
        self.assertIsNone(preferences.make_transaction(13054, {"type": 2, "sign": 1}, 0))

    def test_provider_targets_and_sign_changes_are_canonical_and_preserve_others(self):
        values = {13057: {"type_list": [2, 1, 77], "future_field": {"keep": 1}}}
        original_values = deepcopy(values)
        self.assertEqual(
            preferences.allowed_targets(values),
            {"battle_auto_decompose": {2}},
        )
        projector = preferences.Projector(values)

        disable = preferences.make_transaction(13054, {"type": 2, "sign": 0}, 100)
        disabled, own, costs, refunds = projector.preview(disable, _OWN, values)
        rendered = disabled.render_into({})
        self.assertEqual(rendered[13057], {
            "type_list": [1, 77],
            "future_field": {"keep": 1},
        })
        self.assertEqual(own, _OWN)
        self.assertEqual(costs, {})
        self.assertEqual(refunds, {})

        enable = preferences.make_transaction(13054, {"type": 2, "sign": 1}, 101)
        enabled, _own, _costs, _refunds = disabled.preview(enable, _OWN, values)
        self.assertEqual(enabled.render_into({})[13057]["type_list"], [1, 2, 77])
        self.assertEqual(values, original_values)

    def test_apply_is_preference_only_and_idempotent(self):
        values = {13057: {"type_list": [2, 1]}}
        projector = preferences.Projector(values)
        own = deepcopy(_OWN)
        balances = {2: 4}
        sources = {2: 15009}

        no_op = preferences.make_transaction(13054, {"type": 2, "sign": 1}, 100)
        self.assertEqual(projector.apply(no_op, own, values, balances, sources), [])
        self.assertEqual(projector.render_into({})[13057]["type_list"], [1, 2])

        disable = preferences.make_transaction(13054, {"type": 2, "sign": 0}, 101)
        self.assertEqual(projector.apply(disable, own, values, balances, sources), [])
        self.assertEqual(projector.render_into({})[13057]["type_list"], [1])
        self.assertEqual(projector.apply(disable, own, values, balances, sources), [])
        self.assertEqual(projector.render_into({})[13057]["type_list"], [1])

        self.assertEqual(own, _OWN)
        self.assertEqual(balances, {2: 4})
        self.assertEqual(sources, {2: 15009})
        self.assertTrue(preferences.NOTIFY_PROVIDER)
        self.assertTrue(preferences.RESULT_ONLY_RESPONSE)
        self.assertTrue(preferences.NO_TASK_EFFECT)

    def test_unknown_requests_malformed_intents_and_provider_duplicates_reject(self):
        invalid = [
            {"kind": "battle_auto_decompose", "target_id": 3, "items": [],
             "timestamp": 100, "request": {"type": 3, "sign": 1}},
            {"kind": "battle_auto_decompose", "target_id": 2, "items": [],
             "timestamp": 100, "request": {"type": 2, "sign": 2}},
            {"kind": "battle_auto_decompose", "target_id": 2, "items": [],
             "timestamp": 100, "request": {"type": 1, "sign": 1}},
        ]
        for transaction in invalid:
            with self.subTest(transaction=transaction):
                with self.assertRaises(ValueError):
                    preferences.validate_intent(transaction)

        duplicate_provider = {13057: {"type_list": [1, 2, 2]}}
        self.assertEqual(preferences.allowed_targets(duplicate_provider), {})
        projector = preferences.Projector(duplicate_provider)
        enable = preferences.make_transaction(13054, {"type": 2, "sign": 1}, 100)
        with self.assertRaises(ValueError):
            projector.preview(enable, _OWN, duplicate_provider)


if __name__ == "__main__":
    unittest.main()
