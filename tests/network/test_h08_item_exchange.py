from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research.current_config_tables import plain, read_constant_return
from v5_server.business import h08_item_exchange as exchange
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec


_ASSETS = ROOT / "qa" / "h08-evidence-implementation-20261027" / "progression-remaining" / "assets-01"
_ITEMS = ROOT / "qa" / "h07" / "current-assets-20261016-d" / "ItemCfg.lua.bytes"
_SCHEMA = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
_EXPECTED_EXCHANGE_SHA256 = "4a6b697b1b4c1e3b945b6a0eb42df66192ea4bc362bf8d04cbe63c0be0b2da03"
_EXPECTED_ITEM_SHA256 = "dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09"


def _values(exchange_id: int, *, input_num: int = 10, output_num: int = 0,
            input_extra: dict | None = None, output_extra: dict | None = None) -> dict:
    _kind, output_id, _output_per, input_id, _input_per = exchange.STATIC_RECIPES[exchange_id]
    input_row = {"id": input_id, "num": input_num}
    output_row = {"id": output_id, "num": output_num}
    if input_extra:
        input_row.update(input_extra)
    if output_extra:
        output_row.update(output_extra)
    return {17009: {"material_list": [input_row, output_row]}}


class H08ItemExchangeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA.read_bytes(), SCHEMA_SHA256)

    def test_recipes_match_frozen_literal_config_and_permanent_item_rows(self):
        exchange_raw = (_ASSETS / "ItemExchangeCfg.lua.bytes").read_bytes()
        self.assertEqual(sha256(exchange_raw).hexdigest(), _EXPECTED_EXCHANGE_SHA256)
        config = plain(read_constant_return("ItemExchangeCfg.lua", exchange_raw))
        numeric = {int(key): row for key, row in config.items() if key.isdigit()}
        activity_free = {
            ident: row for ident, row in numeric.items()
            if row.get("activity_id") == 0
        }
        configured = {
            ident: (row["type"], row["item_id"], row["num"],
                    row["cost"][0][0], row["cost"][0][1])
            for ident, row in activity_free.items()
        }
        self.assertEqual(configured, exchange.STATIC_RECIPES)
        self.assertEqual(len(activity_free), 18)
        self.assertEqual(set(numeric) - set(activity_free),
                         set(exchange.BLOCKED_ACTIVITY_RECIPES))
        self.assertEqual({ident: row["activity_id"] for ident, row in numeric.items()
                          if row.get("activity_id", 0) != 0},
                         exchange.BLOCKED_ACTIVITY_RECIPES)

        item_raw = _ITEMS.read_bytes()
        self.assertEqual(sha256(item_raw).hexdigest(), _EXPECTED_ITEM_SHA256)
        items = plain(read_constant_return("ItemCfg.lua", item_raw))
        relevant_ids = exchange.PERMANENT_ITEM_IDS
        configured_items = {
            int(key): row for key, row in items.items()
            if key.isdigit() and type(row) is dict and row.get("id") in relevant_ids
        }
        self.assertEqual(set(configured_items), relevant_ids)
        for item_id, row in configured_items.items():
            with self.subTest(item_id=item_id):
                self.assertNotIn("time", row)
                self.assertNotIn("time_exchange_item", row)

    def test_rpc_schema_and_exact_request_response_contract(self):
        kind, request_message, response_message, fields, repeated = exchange.RPC_SPECS[15022]
        self.assertEqual(kind, "item_exchange")
        self.assertEqual(request_message, "p15_pb.cs_15022")
        self.assertEqual(response_message, "p15_pb.sc_15023")
        self.assertEqual(fields, {"exchange_id", "num"})
        self.assertEqual(repeated, set())
        request = {"exchange_id": 3001301, "num": 2}
        self.assertEqual(self.codec.decode(request_message, self.codec.encode(request_message, request)),
                         request)
        response = {"result": 0, "reward_list": [{"id": 30013, "num": 2}]}
        self.assertEqual(self.codec.decode(response_message, self.codec.encode(response_message, response)),
                         response)
        self.assertTrue(exchange.validate_response(15022, request, response))
        self.assertFalse(exchange.validate_response(15022, request, {
            "result": False, "reward_list": response["reward_list"],
        }))
        self.assertFalse(exchange.validate_response(15022, request, {
            "result": 0, "reward_list": [{"id": 30013, "num": True}],
        }))

    def test_two_direction_recipe_projects_cost_reward_and_17009_wallet(self):
        values = _values(3001301, input_num=10, output_num=3)
        before_values = deepcopy(values)
        balances = {30012: 10, 30013: 3}
        sources = {30012: 17009, 30013: 17009}
        projector = exchange.Projector(values)
        request = {"exchange_id": 3001301, "num": 2}
        transaction = exchange.make_transaction(15022, request, 1_800_000_000)
        self.assertEqual(transaction, {
            "kind": "item_exchange", "target_id": 3001301, "items": [],
            "timestamp": 1_800_000_000, "request": request,
        })

        candidate, own, costs, rewards = projector.preview(transaction, {}, values)
        self.assertEqual(own, {})
        self.assertEqual(costs, {30012: 4})
        self.assertEqual(rewards, {30013: 2})
        self.assertEqual(projector._response, {"result": 0, "reward_list": []})
        self.assertIsNone(projector._provider)
        candidate_values = deepcopy(values)
        self.assertIs(candidate.render_into(candidate_values), candidate_values)
        self.assertEqual(candidate_values, values)

        self.assertEqual(projector.apply(transaction, {}, values, balances, sources),
                         [{"id": 30013, "num": 2}])
        self.assertEqual(balances, {30012: 6, 30013: 5})
        self.assertEqual(sources, {30012: 17009, 30013: 17009})
        self.assertEqual(projector._response, {
            "result": 0, "reward_list": [{"id": 30013, "num": 2}],
        })
        self.assertEqual(values, before_values)

        # A second new business frame is another exchange, and reads the wallet
        # after the first transaction rather than resetting it from the seed.
        second = exchange.make_transaction(15022, request, 1_800_000_001)
        latest_values = _values(3001301, input_num=6, output_num=5)
        projector.apply(second, {}, latest_values, balances, sources)
        self.assertEqual(balances, {30012: 2, 30013: 7})

    def test_all_fixed_recipe_directions_produce_exact_cost_and_reward(self):
        for exchange_id, (_kind, output_id, output_per, input_id, input_per) in exchange.STATIC_RECIPES.items():
            with self.subTest(exchange_id=exchange_id):
                values = _values(exchange_id, input_num=input_per, output_num=0)
                balances = {input_id: input_per, output_id: 0}
                sources = {item_id: 17009 for item_id in balances}
                projector = exchange.Projector(values)
                transaction = exchange.make_transaction(
                    15022, {"exchange_id": exchange_id, "num": 1}, 1_800_000_000,
                )
                self.assertIsNotNone(transaction)
                projector.apply(transaction, {}, values, balances, sources)
                self.assertEqual(balances, {input_id: 0, output_id: output_per})
                self.assertEqual(projector._response, {
                    "result": 0,
                    "reward_list": [{"id": output_id, "num": output_per}],
                })

    def test_activity_unknown_invalid_quantity_and_bad_intent_are_rejected(self):
        for ident in (*exchange.BLOCKED_ACTIVITY_RECIPES, 123456789):
            self.assertIsNone(exchange.make_transaction(
                15022, {"exchange_id": ident, "num": 1}, 1_800_000_000,
            ))
        self.assertIsNone(exchange.make_transaction(
            15022, {"exchange_id": 3001301, "num": True}, 1_800_000_000,
        ))
        self.assertIsNone(exchange.make_transaction(
            15022, {"exchange_id": 3001301, "num": 0}, 1_800_000_000,
        ))
        self.assertIsNone(exchange.make_transaction(
            15022, {"exchange_id": 3001301, "num": 0x80000000}, 1_800_000_000,
        ))
        malformed = exchange.make_transaction(
            15022, {"exchange_id": 3001301, "num": 1}, 1_800_000_000,
        )
        malformed["target_id"] = 3001301.0
        with self.assertRaisesRegex(ValueError, "item-exchange-intent-invalid"):
            exchange.validate_intent(malformed)

    def test_insufficient_or_expiring_inputs_fail_without_mutation(self):
        tx = exchange.make_transaction(
            15022, {"exchange_id": 3001301, "num": 2}, 1_800_000_000,
        )
        for values, balances, sources in (
            (_values(3001301, input_num=3), {30012: 3, 30013: 0},
             {30012: 17009, 30013: 17009}),
            (_values(3001301, input_num=10, input_extra={"time_valid": 1}),
             {30012: 10, 30013: 0}, {30012: 17009, 30013: 17009}),
        ):
            with self.subTest(values=values):
                original_balances, original_sources = deepcopy(balances), deepcopy(sources)
                projector = exchange.Projector(values)
                original_response = deepcopy(projector._response)
                with self.assertRaises(ValueError):
                    projector.apply(tx, {}, values, balances, sources)
                self.assertEqual(balances, original_balances)
                self.assertEqual(sources, original_sources)
                self.assertEqual(projector._response, original_response)

    def test_wallet_conflicts_and_overflow_fail_atomically(self):
        tx = exchange.make_transaction(
            15022, {"exchange_id": 3001301, "num": 1}, 1_800_000_000,
        )
        cases = (
            (_values(3001301), {30012: 2, 30013: 0},
             {30012: 15009, 30013: 17009}, "wallet-source-conflict"),
            (_values(3001301, output_num=7), {30012: 2, 30013: 8},
             {30012: 17009, 30013: 17009}, "wallet-provider-conflict"),
            (_values(3001301, input_num=2, output_num=exchange.UINT32_MAX),
             {30012: 2, 30013: exchange.UINT32_MAX},
             {30012: 17009, 30013: 17009}, "output-overflow"),
        )
        for values, balances, sources, expected_error in cases:
            with self.subTest(expected_error=expected_error):
                before_balances, before_sources = deepcopy(balances), deepcopy(sources)
                projector = exchange.Projector(values)
                with self.assertRaisesRegex(ValueError, expected_error):
                    projector.apply(tx, {}, values, balances, sources)
                self.assertEqual(balances, before_balances)
                self.assertEqual(sources, before_sources)


if __name__ == "__main__":
    unittest.main()
