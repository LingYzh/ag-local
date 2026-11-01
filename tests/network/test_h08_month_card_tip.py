from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h08_month_card_tip as month_card
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec


_SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
_NOW = 1_793_000_000


def _values(expire_tip: int = 0) -> dict:
    return {
        34101: {
            "buy_timestamp": 0,
            "is_expire_tip": expire_tip,
            "is_sign": 0,
            "template_id": 2,
            "total_sign_times": 0,
            "provider_extension": {"preserve": [1, "x"]},
        },
    }


class MonthCardTipTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def test_frozen_rpc_shape_and_seed_binding(self):
        self.assertEqual(month_card.PROVIDER_COMMAND, 34101)
        self.assertEqual(month_card.RPC_SPECS[34116], (
            "month_card_expiry_tip_clear", "p34_pb.cs_34116", "p34_pb.sc_34117",
            set(), set(),
        ))
        self.assertTrue(month_card.NO_TASK_EFFECT)
        self.assertFalse(month_card.NOTIFY_PROVIDER)
        self.assertEqual(len(month_card.RULES_SHA256), 64)
        self.assertIsNone(month_card.make_transaction(34116, {}, _NOW))
        self.assertIsNone(month_card.make_transaction_from_seed(
            34116, {}, _NOW, {},
        ))
        request = self.codec.decode(
            "p34_pb.cs_34116", self.codec.encode("p34_pb.cs_34116", {}),
        )
        self.assertEqual(request, {})
        response = {"result": 0}
        self.assertEqual(self.codec.decode(
            "p34_pb.sc_34117", self.codec.encode("p34_pb.sc_34117", response),
        ), response)

    def test_success_clears_only_tip_field_and_preserves_provider_extension(self):
        values = _values(expire_tip=1)
        original = deepcopy(values)
        transaction = month_card.make_transaction_from_seed(34116, {}, _NOW, values)
        self.assertEqual(transaction, {
            "kind": "month_card_expiry_tip_clear",
            "target_id": 1,
            "items": [],
            "timestamp": _NOW,
            "request": {},
        })
        balances, sources = {24: 10}, {24: 15009}
        old_balances, old_sources = deepcopy(balances), deepcopy(sources)
        projector = month_card.Projector(values)
        self.assertEqual(projector.apply(transaction, {}, values, balances, sources), [])
        provider = projector.render_into({})[34101]
        self.assertEqual(provider["is_expire_tip"], 0)
        self.assertEqual({key: value for key, value in provider.items() if key != "is_expire_tip"},
                         {key: value for key, value in original[34101].items()
                          if key != "is_expire_tip"})
        self.assertEqual(values, original)
        self.assertEqual((balances, sources), (old_balances, old_sources))

    def test_zero_tip_is_successful_noop_without_reward_or_provider_push(self):
        values = _values(expire_tip=0)
        transaction = month_card.make_transaction_from_seed(34116, {}, _NOW, values)
        balances, sources = {}, {}
        projector = month_card.Projector(values)
        before = projector.render_into({})
        self.assertEqual(projector.apply(transaction, {}, values, balances, sources), [])
        self.assertEqual(projector.render_into({}), before)
        self.assertEqual(projector._response, {"result": 0})
        self.assertFalse(month_card.NOTIFY_PROVIDER)

    def test_invalid_provider_and_request_fail_closed(self):
        self.assertIsNone(month_card.make_transaction_from_seed(34116, {"extra": 1}, _NOW, _values()))
        self.assertIsNone(month_card.make_transaction_from_seed(34116, {}, _NOW, {34101: {}}))
        transaction = month_card.make_transaction_from_seed(34116, {}, _NOW, _values())
        transaction["target_id"] = 0
        with self.assertRaisesRegex(ValueError, "intent-invalid"):
            month_card.validate_intent(transaction)


if __name__ == "__main__":
    unittest.main()
