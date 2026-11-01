from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h08_accumulate_sign as accumulate
from v5_server.business import h08_item_grant_rules as grant_rules
from v5_server.business import h08_item_grants as grants
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec


_SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
_NOW = 1_793_000_000
_UINT32_MAX = 0xFFFFFFFF


def _values(*, version: int = 2, login_days: int = 6,
            open_sign: bool = False, award_ids: list[int] | None = None,
            include_award_ids: bool = False) -> dict:
    provider = {
        "version": version,
        "open_sign": open_sign,
        "login_days": login_days,
        "extension": {"preserve": [1, "x"]},
    }
    if include_award_ids or award_ids:
        provider["award_ids"] = [] if award_ids is None else list(award_ids)
    return {
        17027: provider,
        15009: {"currency_list": [
            {"id": 24, "num": 100}, {"id": 38, "num": 100},
        ]},
        17009: {"material_list": [
            {"id": 30206, "num": 2}, {"id": 41201, "num": 100},
        ]},
    }


def _wallet(values: dict) -> tuple[dict[int, int], dict[int, int]]:
    balances, sources = {}, {}
    for command, field in ((15009, "currency_list"), (17009, "material_list")):
        for row in values[command][field]:
            balances[row["id"]] = row["num"]
            sources[row["id"]] = command
    return balances, sources


def _transaction(command: int, request: dict, values: dict, now: int = _NOW) -> dict:
    transaction = accumulate.make_transaction_from_seed(command, request, now, values)
    if transaction is None:
        raise AssertionError("valid frozen cumulative-sign intent was rejected")
    return transaction


class AccumulateSignTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def test_frozen_rpc_shapes_and_supported_fixed_reward_catalog(self):
        self.assertEqual(accumulate.PROVIDER_COMMAND, 17027)
        self.assertEqual(accumulate.RPC_SPECS[17028], (
            "accumulate_sign_open", "p17_pb.cs_17028", "p17_pb.sc_17029", set(), set(),
        ))
        self.assertEqual(accumulate.RPC_SPECS[17030], (
            "accumulate_sign_reward", "p17_pb.cs_17030", "p17_pb.sc_17031",
            {"id_list"}, {"id_list"},
        ))
        self.assertEqual(set(accumulate.TRANSACTION_KINDS), {
            "accumulate_sign_open", "accumulate_sign_reward",
        })
        self.assertTrue(accumulate.NO_TASK_EFFECT)
        self.assertFalse(accumulate.NOTIFY_PROVIDER)
        self.assertEqual(len(accumulate.RULES_SHA256), 64)
        self.assertEqual(grants.wallet_provider(38), 15009)
        self.assertEqual(grants.wallet_provider(24), 15009)
        self.assertEqual(grants.wallet_provider(41201), 17009)
        self.assertEqual(grants.wallet_provider(30082), 17009)
        self.assertEqual(grants.wallet_provider(30206), 17009)
        self.assertTrue({24, 38, 41201, 30082, 30206}.issubset(grant_rules.ITEM_RULES))
        self.assertEqual(len(accumulate.RULES_DOCUMENT["rewards_v1"]), 8)
        self.assertEqual(len(accumulate.RULES_DOCUMENT["rewards_v2"]), 8)

        request_open = self.codec.decode(
            "p17_pb.cs_17028", self.codec.encode("p17_pb.cs_17028", {}),
        )
        self.assertEqual(request_open, {})
        response_open = {"result": 0}
        self.assertTrue(accumulate.validate_response(17028, {}, response_open))
        self.assertFalse(accumulate.validate_response(
            17028, {}, {"result": 0, "item": []},
        ))
        self.assertEqual(self.codec.decode(
            "p17_pb.sc_17029", self.codec.encode("p17_pb.sc_17029", response_open),
        ), response_open)
        request_rewards = {"id_list": [9, 10, 13]}
        self.assertEqual(self.codec.decode(
            "p17_pb.cs_17030", self.codec.encode("p17_pb.cs_17030", request_rewards),
        ), request_rewards)
        response_rewards = {"result": 0, "item": [
            {"id": 38, "num": 10}, {"id": 41201, "num": 20},
            {"id": 38, "num": 10}, {"id": 24, "num": 30},
        ]}
        self.assertTrue(accumulate.validate_response(17030, request_rewards, response_rewards))
        self.assertEqual(self.codec.decode(
            "p17_pb.sc_17031", self.codec.encode("p17_pb.sc_17031", response_rewards),
        ), response_rewards)

    def test_open_marker_uses_same_provider_and_is_idempotent(self):
        values = _values()
        before = deepcopy(values)
        transaction = _transaction(17028, {}, values)
        self.assertEqual(transaction["target_id"], 2)
        balances, sources = _wallet(values)
        original_balances, original_sources = deepcopy(balances), deepcopy(sources)
        projector = accumulate.Projector(values)

        opened_preview = projector.preview(transaction, {}, values)
        self.assertEqual(opened_preview[0]._response, {"result": 0})
        self.assertTrue(accumulate.validate_response(
            17028, {}, opened_preview[0]._response,
        ))
        self.assertEqual(projector.apply(transaction, {}, values, balances, sources), [])
        projected = projector.render_into({})[17027]
        self.assertTrue(projected["open_sign"])
        self.assertEqual(projected["login_days"], 6)
        self.assertNotIn("award_ids", projected)
        self.assertEqual(projected["extension"], before[17027]["extension"])
        self.assertEqual(values, before)
        self.assertEqual(balances, original_balances)
        self.assertEqual(sources, original_sources)
        self.assertEqual(projector._response, {"result": 0})

        # Replaying the same successful open action produces no state change.
        same = projector.render_into({})[17027]
        self.assertEqual(projector.apply(transaction, {}, values, balances, sources), [])
        self.assertEqual(projector.render_into({})[17027], same)

    def test_version_two_reward_claim_appends_awards_and_routes_currency_and_material(self):
        values = _values(login_days=200)
        original = deepcopy(values)
        transaction = _transaction(17030, {"id_list": [9, 10, 13]}, values)
        balances, sources = _wallet(values)
        original_balances = deepcopy(balances)
        projector = accumulate.Projector(values)

        returned = projector.apply(transaction, {}, values, balances, sources)
        expected_items = [
            {"id": 38, "num": 10}, {"id": 41201, "num": 20},
            {"id": 38, "num": 10}, {"id": 24, "num": 30},
        ]
        self.assertEqual(returned, expected_items)
        self.assertEqual(projector._response, {"result": 0, "item": expected_items})
        provider = projector.render_into({})[17027]
        self.assertEqual(provider["award_ids"], [9, 10, 13])
        self.assertEqual(provider["login_days"], 200)
        self.assertEqual(provider["version"], 2)
        self.assertFalse(provider["open_sign"])
        self.assertEqual(provider["extension"], original[17027]["extension"])
        self.assertEqual(values, original)
        self.assertEqual(balances[38], original_balances[38] + 20)
        self.assertEqual(balances[24], original_balances[24] + 30)
        self.assertEqual(balances[41201], original_balances[41201] + 20)
        self.assertEqual(sources[38], 15009)
        self.assertEqual(sources[24], 15009)
        self.assertEqual(sources[41201], 17009)

    def test_package_item_reward_uses_the_existing_material_grant_route(self):
        values = _values(login_days=320)
        transaction = _transaction(17030, {"id_list": [16]}, values)
        balances, sources = _wallet(values)
        before = balances[30206]
        projector = accumulate.Projector(values)
        self.assertEqual(projector.apply(transaction, {}, values, balances, sources), [
            {"id": 30206, "num": 1},
        ])
        self.assertEqual(balances[30206], before + 1)
        self.assertEqual(sources[30206], 17009)
        self.assertEqual(projector.render_into({})[17027]["award_ids"], [16])

    def test_version_one_eight_rows_are_fixed_and_use_stack_wallet_routes(self):
        values = _values(version=1, login_days=320)
        transaction = _transaction(17030, {"id_list": list(range(1, 9))}, values)
        self.assertEqual(transaction["target_id"], 1)
        balances, sources = _wallet(values)
        projector = accumulate.Projector(values)
        expected = [
            {"id": 38, "num": 10}, {"id": 41201, "num": 20},
            {"id": 38, "num": 10}, {"id": 41201, "num": 20},
            {"id": 38, "num": 10}, {"id": 24, "num": 30},
            {"id": 41201, "num": 20}, {"id": 24, "num": 30},
            {"id": 30082, "num": 1},
        ]
        self.assertEqual(projector.apply(transaction, {}, values, balances, sources), expected)
        self.assertEqual(projector._response, {"result": 0, "item": expected})
        provider = projector.render_into({})[17027]
        self.assertEqual(provider["award_ids"], list(range(1, 9)))
        self.assertEqual(provider["version"], 1)
        self.assertEqual(provider["login_days"], 320)
        self.assertEqual(balances[38], 130)
        self.assertEqual(balances[24], 160)
        self.assertEqual(balances[41201], 160)
        self.assertEqual(balances[30082], 1)
        self.assertEqual(sources[38], 15009)
        self.assertEqual(sources[24], 15009)
        self.assertEqual(sources[41201], 17009)
        self.assertEqual(sources[30082], 17009)

    def test_ineligible_duplicate_mixed_and_unknown_batch_fails_without_mutation(self):
        low = _values(login_days=40)
        for request in (
            {"id_list": [9, 10]},
            {"id_list": [9, 9]},
            {"id_list": [9, 999]},
            {"id_list": []},
            {"id_list": [True]},
        ):
            with self.subTest(request=request):
                self.assertIsNone(accumulate.make_transaction_from_seed(
                    17030, request, _NOW, low,
                ))

        values = _values(login_days=120, award_ids=[9])
        for ids in ([9], [10, 9], [9, 11]):
            with self.subTest(ids=ids):
                transaction = accumulate.make_transaction(17030, {"id_list": ids}, _NOW)
                self.assertIsNotNone(transaction)
                balances, sources = _wallet(values)
                before = (deepcopy(values), deepcopy(balances), deepcopy(sources))
                projector = accumulate.Projector(values)
                with self.assertRaisesRegex(ValueError, "already-claimed"):
                    projector.apply(transaction, {}, values, balances, sources)
                self.assertEqual(values, before[0])
                self.assertEqual(balances, before[1])
                self.assertEqual(sources, before[2])
                self.assertEqual(projector.render_into({}), {17027: values[17027]})

        unsupported = _values(version=3, login_days=400)
        self.assertIsNone(accumulate.make_transaction_from_seed(17028, {}, _NOW, unsupported))
        self.assertIsNone(accumulate.make_transaction_from_seed(
            17030, {"id_list": [9]}, _NOW, unsupported,
        ))
        v1 = _values(version=1, login_days=400)
        self.assertIsNone(accumulate.make_transaction_from_seed(
            17030, {"id_list": [1, 9]}, _NOW, v1,
        ))
        self.assertIsNone(accumulate.make_transaction_from_seed(
            17030, {"id_list": [9]}, _NOW, v1,
        ))

    def test_v1_open_uses_provider_version_and_target(self):
        values = _values(version=1, open_sign=True)
        transaction = _transaction(17028, {}, values)
        self.assertEqual(transaction["target_id"], 1)
        projector = accumulate.Projector(values)
        self.assertEqual(projector.apply(transaction, {}, values, {}, {}), [])
        self.assertEqual(projector._response, {"result": 0})
        self.assertEqual(projector.render_into({})[17027], values[17027])

    def test_wallet_overflow_rejects_reward_and_all_state_is_unchanged(self):
        values = _values(login_days=40)
        values[15009]["currency_list"][1]["num"] = _UINT32_MAX - 5
        balances, sources = _wallet(values)
        before = (deepcopy(values), deepcopy(balances), deepcopy(sources))
        projector = accumulate.Projector(values)
        with self.assertRaisesRegex(ValueError, "wallet-balance-overflow"):
            projector.apply(_transaction(17030, {"id_list": [9]}, values),
                            {}, values, balances, sources)
        self.assertEqual(values, before[0])
        self.assertEqual(balances, before[1])
        self.assertEqual(sources, before[2])
        self.assertEqual(projector.render_into({}), {17027: values[17027]})


if __name__ == "__main__":
    unittest.main()
