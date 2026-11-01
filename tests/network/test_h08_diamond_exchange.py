from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = ROOT / "tests" / "network"
for _path in (ROOT, NETWORK_TESTS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from v5_server.business import h08_diamond_exchange as exchange
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec


_SCHEMA = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
_ECONOMY_ASSETS = ROOT / "qa" / "h08-contract-exhaustion-20261029" / "economy-assets"
_MAP_ASSETS = ROOT / "qa" / "h08-contract-exhaustion-20261029" / "currency-mapping-assets"
_MAPPING_CONSTANTS = ROOT / "qa" / "h08-contract-exhaustion-20261029" / "currency-map-constants.json"
_POPUP_CONSTANTS = ROOT / "qa" / "h08-contract-exhaustion-20261029" / "currency-popup-constants.json"
_SHOP_TOOLS = (
    ROOT / "qa" / "h08-offline-completion-20261028" / "economy"
    / "bundle-ui-contract-assets" / "ShopTools.lua.bytes"
)


def _values(*, free=0, windows=0, ios=0, diamonds=0, include=(32, 31, 30, 1)):
    numbers = {32: free, 31: windows, 30: ios, 1: diamonds}
    rows = [
        {"id": currency_id, "num": numbers[currency_id], "time_valid": 0}
        for currency_id in include
    ]
    return {15009: {"currency_list": rows}}


def _wallet(values):
    rows = values[15009]["currency_list"]
    balances = {row["id"]: row["num"] for row in rows}
    sources = {row["id"]: 15009 for row in rows}
    return balances, sources


class H08DiamondExchangeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA.read_bytes(), SCHEMA_SHA256)

    def test_frozen_caller_schema_and_currency_mapping(self):
        self.assertEqual(SCHEMA_SHA256, exchange.SCHEMA_SHA256)
        economy_manifest = json.loads((_ECONOMY_ASSETS / "manifest.json").read_text(encoding="utf-8"))
        map_manifest = json.loads((_MAP_ASSETS / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(economy_manifest["source_sha256"], exchange.SOURCE_BUNDLE_SHA256)
        self.assertFalse(economy_manifest["lua_executed"])
        self.assertFalse(economy_manifest["client_started"])
        self.assertFalse(economy_manifest["network_used"])
        self.assertEqual(map_manifest["source_sha256"], exchange.SOURCE_BUNDLE_SHA256)

        for name, digest in (
            ("CurrencyAction.lua", exchange.SOURCE_SHA256["CurrencyAction.lua"]),
            ("CurrencyConst.lua", exchange.SOURCE_SHA256["CurrencyConst.lua"]),
            ("RechargeDiamondExchangeView.lua",
             exchange.SOURCE_SHA256["RechargeDiamondExchangeView.lua"]),
        ):
            record = next(row for row in economy_manifest["assets"] if row["name"] == name)
            raw = (_ECONOMY_ASSETS / f"{name}.bytes").read_bytes()
            self.assertEqual(sha256(raw).hexdigest(), digest)
            self.assertEqual(record["sha256"], digest)
            if name in exchange.SOURCE_TRACE_SHA256:
                self.assertEqual(record["trace_sha256"], exchange.SOURCE_TRACE_SHA256[name])
        map_record = next(row for row in map_manifest["assets"]
                          if row["name"] == "CurrencyIdMapCfg.lua")
        self.assertEqual(
            sha256((_MAP_ASSETS / "CurrencyIdMapCfg.lua.bytes").read_bytes()).hexdigest(),
            exchange.SOURCE_SHA256["CurrencyIdMapCfg.lua"],
        )
        self.assertEqual(map_record["sha256"], exchange.SOURCE_SHA256["CurrencyIdMapCfg.lua"])
        self.assertEqual(map_record["trace_sha256"],
                         exchange.SOURCE_TRACE_SHA256["CurrencyIdMapCfg.lua"])
        self.assertEqual(sha256(_SHOP_TOOLS.read_bytes()).hexdigest(),
                         exchange.SOURCE_SHA256["ShopTools.lua"])

        mapping = json.loads(_MAPPING_CONSTANTS.read_text(encoding="utf-8"))
        ids = {
            row["value"]["id"]: row["value"]["item_id"]
            for row in mapping["matches"]
            if type(row.get("value")) is dict
            and row["value"].get("id") in {
                "CURRENCY_TYPE_RECHARGE_DIAMOND_FREE",
                "CURRENCY_TYPE_RECHARGE_DIAMOND_NOT_IOS",
                "CURRENCY_TYPE_RECHARGE_DIAMOND_IOS",
                "CURRENCY_TYPE_DIAMOND",
            }
        }
        self.assertEqual(ids, {
            "CURRENCY_TYPE_RECHARGE_DIAMOND_FREE": 32,
            "CURRENCY_TYPE_RECHARGE_DIAMOND_NOT_IOS": 31,
            "CURRENCY_TYPE_RECHARGE_DIAMOND_IOS": 30,
            "CURRENCY_TYPE_DIAMOND": 1,
        })
        popup = json.loads(_POPUP_CONSTANTS.read_text(encoding="utf-8"))
        constants = [row["value"] for row in popup["matches"]
                     if row.get("prototype") == 26 and row.get("gc_index") == 9]
        self.assertEqual(constants, [{"useBaseNum": 1, "getBaseNum": 1}])

        trace = json.loads((_ECONOMY_ASSETS / "CurrencyAction.lua.traces.json")
                           .read_text(encoding="utf-8"))
        request_proto = next(row for row in trace if row["prototype"] == 10)
        literals = {inst.get("pc"): inst.get("literal")
                    for inst in request_proto["instructions"]}
        numbers = {inst.get("pc"): inst.get("number")
                   for inst in request_proto["instructions"]}
        self.assertEqual(numbers[4], 15020)
        self.assertEqual(literals[6], "num")
        self.assertEqual(numbers[7], 15021)
        self.assertEqual(literals[9], "OnBuyDiamond")
        callback = next(row for row in trace if row["prototype"] == 11)
        callback_literals = {inst.get("literal") for inst in callback["instructions"]}
        self.assertIn("ON_BUY_DIAMOND", callback_literals)
        self.assertIn("SHOP_BUY_CALLBACK", callback_literals)
        self.assertNotIn("reward_list", callback_literals)

        kind, request_message, response_message, fields, repeated = exchange.RPC_SPECS[15020]
        self.assertEqual(kind, "diamond_exchange")
        self.assertEqual(request_message, "p15_pb.cs_15020")
        self.assertEqual(response_message, "p15_pb.sc_15021")
        self.assertEqual(fields, {"num"})
        self.assertEqual(repeated, set())
        request = {"num": 7}
        response = {"result": 0, "reward_list": [{"id": 1, "num": 7}]}
        self.assertEqual(self.codec.decode(
            request_message, self.codec.encode(request_message, request)), request)
        self.assertEqual(self.codec.decode(
            response_message, self.codec.encode(response_message, response)), response)
        self.assertTrue(exchange.validate_response(15020, request, response))
        self.assertEqual(exchange.allowed_targets({}), {"diamond_exchange": {1}})
        self.assertFalse(exchange.NOTIFY_HERO)
        self.assertFalse(exchange.NOTIFY_PROVIDER)
        self.assertTrue(exchange.NO_TASK_EFFECT)
        self.assertEqual(exchange.RULES_DOCUMENT["exchange"]["input_order"], [32, 31, 30])
        self.assertIn("not an observed official-server deduction order",
                      exchange.RULES_DOCUMENT["exchange"]["local_deduction_policy"])
        self.assertEqual(exchange.RULES_DOCUMENT["evidence"]["shop_popup_constant"]["useId"],
                         "CurrencyConst.RECHARGE_DIAMOND_FREE")
        self.assertEqual(exchange.RULES_DOCUMENT["evidence"]["shop_popup_constant"]["getId"],
                         "CurrencyConst.DIAMOND")

    def test_exchange_deducts_free_windows_then_ios_and_grants_one_to_one(self):
        values = _values(free=2, windows=4, ios=3, diamonds=100)
        before_values = deepcopy(values)
        balances, sources = _wallet(values)
        transaction = exchange.make_transaction(15020, {"num": 7}, 1_800_000_000)
        self.assertEqual(transaction, {
            "kind": "diamond_exchange", "target_id": 1, "items": [],
            "timestamp": 1_800_000_000, "request": {"num": 7},
        })

        projector = exchange.Projector(values)
        candidate, own, costs, rewards = projector.preview(transaction, {}, values)
        self.assertEqual(own, {})
        self.assertEqual(costs, {32: 2, 31: 4, 30: 1})
        self.assertEqual(rewards, {1: 7})
        self.assertEqual(projector._response, {"result": 0, "reward_list": []})
        self.assertEqual(candidate._response, {
            "result": 0, "reward_list": [{"id": 1, "num": 7}],
        })
        self.assertIsNone(projector._provider)
        self.assertEqual(projector.apply(transaction, {}, values, balances, sources),
                         [{"id": 1, "num": 7}])
        self.assertEqual(balances, {32: 0, 31: 0, 30: 2, 1: 107})
        self.assertEqual(sources, {32: 15009, 31: 15009, 30: 15009, 1: 15009})
        self.assertEqual(projector._response, candidate._response)
        self.assertEqual(values, before_values)

    def test_missing_zero_currency_rows_are_materialized_from_shared_wallet(self):
        values = _values(free=5, include=(32,))
        balances, sources = _wallet(values)
        transaction = exchange.make_transaction(15020, {"num": 3}, 1_800_000_000)
        projector = exchange.Projector(values)
        self.assertEqual(projector.apply(transaction, {}, values, balances, sources),
                         [{"id": 1, "num": 3}])
        self.assertEqual(balances, {32: 2, 1: 3})
        self.assertEqual(sources, {32: 15009, 1: 15009})

    def test_bad_requests_and_malformed_results_are_rejected_strictly(self):
        for request in (
            {"num": True}, {"num": 0}, {"num": -1}, {"num": 0x1_0000_0000},
            {"num": 1, "payment": 1}, {},
        ):
            with self.subTest(request=request):
                self.assertIsNone(exchange.make_transaction(15020, request, 1_800_000_000))
        self.assertIsNone(exchange.make_transaction(True, {"num": 1}, 1_800_000_000))
        self.assertIsNone(exchange.make_transaction(15020, {"num": 1}, True))
        tx = exchange.make_transaction(15020, {"num": 1}, 1_800_000_000)
        expected = {"result": 0, "reward_list": [{"id": 1, "num": 1}]}
        self.assertTrue(exchange.validate_response(15020, {"num": 1}, expected))
        for response in (
            {"result": False, "reward_list": expected["reward_list"]},
            {"result": 0, "reward_list": [{"id": True, "num": 1}]},
            {"result": 0, "reward_list": [{"id": 1, "num": True}]},
            {"result": 0, "reward_list": [{"id": 1, "num": 2}]},
            {"result": 0, "reward_list": []},
            {"result": 0, "reward_list": expected["reward_list"], "extra": 1},
            {"result": 2, "reward_list": []},
        ):
            with self.subTest(response=response):
                self.assertFalse(exchange.validate_response(15020, {"num": 1}, response))
        self.assertEqual(exchange.failure_response(15020, {"num": True}, 2), {
            "result": 2, "reward_list": [],
        })
        self.assertEqual(exchange.failure_response(15020, {"num": 1}, 0), {
            "result": 2, "reward_list": [],
        })
        self.assertFalse(exchange.validate_response(
            15020, tx["request"], exchange.failure_response(15020, tx["request"], 2),
        ))

    def test_insufficient_overflow_duplicate_expiry_and_wallet_conflict_fail_atomically(self):
        tx = exchange.make_transaction(15020, {"num": 3}, 1_800_000_000)
        cases = []

        values = _values(free=1, windows=1, ios=0, diamonds=50)
        cases.append((values, *_wallet(values), "currency-insufficient"))

        values = _values(free=3, diamonds=exchange.INT32_MAX)
        cases.append((values, *_wallet(values), "diamond-overflow"))

        values = _values(free=5)
        values[15009]["currency_list"].append({"id": 32, "num": 5, "time_valid": 0})
        cases.append((values, *_wallet(_values(free=5)), "currency-row-duplicate"))

        values = _values(free=5, windows=5)
        values[15009]["currency_list"][1]["time_valid"] = 123
        cases.append((values, *_wallet(_values(free=5, windows=5)), "currency-not-permanent"))

        values = _values(free=5)
        wrong_sources = _wallet(values)[1]
        wrong_sources[32] = 17009
        cases.append((values, _wallet(values)[0], wrong_sources, "wallet-source-conflict"))

        values = _values(free=5)
        mismatched_sources = _wallet(values)[1]
        mismatched_sources.pop(32)
        cases.append((values, _wallet(values)[0], mismatched_sources, "wallet-invalid"))

        values = _values(free=5)
        mismatched_balances = _wallet(values)[0]
        mismatched_balances[32] = 4
        cases.append((values, mismatched_balances, _wallet(values)[1], "wallet-provider-conflict"))

        values = _values(free=5)
        no_input_row = _wallet(values)[0]
        no_input_row.pop(32)
        cases.append((values, no_input_row, _wallet(values)[1], "wallet-invalid"))

        for values, balances, sources, expected_error in cases:
            with self.subTest(expected_error=expected_error):
                before_values = deepcopy(values)
                before_balances, before_sources = deepcopy(balances), deepcopy(sources)
                projector = exchange.Projector(values)
                before_response = deepcopy(projector._response)
                with self.assertRaisesRegex(ValueError, expected_error):
                    projector.apply(tx, {}, values, balances, sources)
                self.assertEqual(values, before_values)
                self.assertEqual(balances, before_balances)
                self.assertEqual(sources, before_sources)
                self.assertEqual(projector._response, before_response)

    def test_cold_replay_interleaves_diamond_exchange_with_existing_item_exchange(self):
        from test_h07_role_checkpoint import _combined_fixture, _wallet as fixture_wallet
        from v5_server.business import h07_gear_rpc as gear
        from v5_server.business import h07_role_transactions as role_transactions
        from v5_server.business import h08_item_exchange as item_exchange

        self.assertIs(gear.module_for_kind("diamond_exchange"), exchange)
        values, _own, _balances, _sources, timestamp = _combined_fixture()
        currency_by_id = {
            row["id"]: row for row in values[15009]["currency_list"]
        }
        currency_by_id[1] = {"id": 1, "num": 100, "time_valid": 0}
        currency_by_id[32] = {"id": 32, "num": 2, "time_valid": 0}
        currency_by_id[31] = {"id": 31, "num": 4, "time_valid": 0}
        currency_by_id[30] = {"id": 30, "num": 3, "time_valid": 0}
        values[15009]["currency_list"] = [currency_by_id[key] for key in sorted(currency_by_id)]

        material_by_id = {
            row["id"]: row for row in values[17009]["material_list"]
        }
        material_by_id[30012] = {"id": 30012, "num": 5}
        material_by_id[30013] = {"id": 30013, "num": 0}
        values[17009]["material_list"] = [material_by_id[key] for key in sorted(material_by_id)]
        balances, sources = fixture_wallet(values)

        ledger = [
            item_exchange.make_transaction(
                15022, {"exchange_id": 3001301, "num": 1}, timestamp + 1,
            ),
            exchange.make_transaction(15020, {"num": 6}, timestamp + 2),
            item_exchange.make_transaction(
                15022, {"exchange_id": 3001301, "num": 1}, timestamp + 3,
            ),
            exchange.make_transaction(15020, {"num": 2}, timestamp + 4),
        ]
        self.assertTrue(all(row is not None for row in ledger))
        settings = {"role_transactions": ledger}
        first_overlays = {}
        first = role_transactions.project_role_transactions(
            values, settings, timestamp + 20, balances, sources,
            provider_overlays=first_overlays,
        )
        cold_overlays = {}
        cold = role_transactions.project_role_transactions(
            values, settings, timestamp + 20, balances, sources,
            provider_overlays=cold_overlays,
        )
        self.assertEqual(first, cold)
        self.assertEqual(first[1][32], 0)
        self.assertEqual(first[1][31], 0)
        self.assertEqual(first[1][30], 1)
        self.assertEqual(first[1][1], 108)
        self.assertEqual(first[1][30012], 1)
        self.assertEqual(first[1][30013], 2)
        self.assertEqual(first[2][1], 15009)
        self.assertEqual(first[2][32], 15009)
        self.assertEqual(first[2][31], 15009)
        self.assertEqual(first[2][30], 15009)
        self.assertEqual(first[2][30012], 17009)
        self.assertEqual(first[2][30013], 17009)
        self.assertEqual(first[3], [
            [{"id": 30013, "num": 1}],
            [{"id": 1, "num": 6}],
            [{"id": 30013, "num": 1}],
            [{"id": 1, "num": 2}],
        ])


if __name__ == "__main__":
    unittest.main()
