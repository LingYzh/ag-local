from __future__ import annotations

from copy import deepcopy
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = ROOT / "tests" / "network"
for _path in (ROOT, NETWORK_TESTS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from test_h07_role_collection_rpc import _FakeBaseConnection, _SCHEMA_PATH
from test_h07_task_reward_rpc import _TaskRewardPlan, _values as task_values
from v5_server.business import h07_role_transactions as role_transactions
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import InitializationError, OwnAccountConnection
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame
from v5_server.business import h08_polyhedron_redpoint as redpoint


_NOW = 1_800_000_000


def _provider(*, activity_id: object = 4407301, is_new: object = 1) -> dict:
    return {
        "activity_id": activity_id,
        "already_challenge_times": 2,
        "beacon_id_list": [1, 3],
        "clear_difficulty_list": [1, 2],
        "decision": 4,
        "game": {"floor": 7, "seed": 109},
        "is_new": is_new,
        "manual": 1,
        "terminal": 0,
        "unlocked_hero_list": [101, 105],
        "extra_provider_metadata": {"keep": ["all", "fields"]},
    }


def _transaction(activity_id: int = 4407301) -> dict:
    return {
        "kind": "polyhedron_redpoint",
        "target_id": activity_id,
        "items": [],
        "timestamp": _NOW,
        "request": {},
    }


class PolyhedronRedpointIntentTests(unittest.TestCase):
    def test_rules_document_binds_full_source_hashes_and_rpc_contract(self):
        self.assertEqual(redpoint.RPC_SPECS[18034], (
            "polyhedron_redpoint", "p18_pb.cs_18034", "p18_pb.sc_18035", set(), set(),
        ))
        self.assertEqual(redpoint.RULES_DOCUMENT["source_sha256"]["full_upstream_operations_py"],
                         "99643f41b164ac88072d70b8a32b33623a379cdc572a71c76742079f21893394")
        self.assertEqual(len(redpoint.RULES_SHA256), 64)

    def test_transaction_uses_only_the_authoritative_seed_activity(self):
        provider = _provider()
        values = {18001: provider}
        transaction = redpoint.make_transaction_from_seed(18034, {}, _NOW, values)
        self.assertEqual(transaction, _transaction())
        self.assertIsNone(redpoint.make_transaction(18034, {}, _NOW))
        self.assertEqual(redpoint.allowed_targets(values), {"polyhedron_redpoint": {4407301}})
        self.assertIsNone(redpoint.make_transaction_from_seed(18034, {"activity_id": 5}, _NOW, values))
        self.assertIsNone(redpoint.make_transaction_from_seed(18034, {}, 0, values))
        self.assertIsNone(redpoint.make_transaction_from_seed(18035, {}, _NOW, values))

    def test_missing_or_malformed_authority_fails_closed(self):
        for provider in (None, {}, _provider(activity_id=True), _provider(activity_id=0),
                         _provider(is_new=True), _provider(is_new=2), _provider(is_new=None)):
            with self.subTest(provider=provider):
                values = {} if provider is None else {18001: provider}
                self.assertIsNone(redpoint.make_transaction_from_seed(18034, {}, _NOW, values))
                self.assertEqual(redpoint.allowed_targets(values), {"polyhedron_redpoint": set()})


class PolyhedronRedpointProjectorTests(unittest.TestCase):
    def test_clear_preserves_every_other_provider_field_and_detaches_render(self):
        source = _provider()
        original = deepcopy(source)
        values = {18001: source}
        own = {"untouched": [{"x": 1}]}
        balances, sources = {1: 7}, {1: 15009}
        projector = redpoint.Projector(values)

        trial, own_candidate, costs, refunds = projector.preview(
            _transaction(), own, values,
        )
        expected = deepcopy(original)
        expected["is_new"] = 0
        self.assertEqual(trial._provider, expected)
        self.assertEqual(own_candidate, own)
        self.assertIsNot(own_candidate, own)
        self.assertEqual((costs, refunds), ({}, {}))
        self.assertEqual(source, original)
        self.assertEqual(own, {"untouched": [{"x": 1}]})
        self.assertEqual((balances, sources), ({1: 7}, {1: 15009}))

        rendered = trial.render_into({18001: {"old": True}})
        self.assertEqual(rendered[18001], expected)
        rendered[18001]["game"]["floor"] = 99
        self.assertEqual(trial._provider, expected)

    def test_duplicate_is_noop_and_wrong_activity_cannot_clear(self):
        already_read = _provider(is_new=0)
        values = {18001: already_read}
        projector = redpoint.Projector(values)
        before = deepcopy(projector._provider)
        balances, sources = {}, {}
        self.assertEqual(projector.apply(_transaction(), {}, values, balances, sources), [])
        self.assertEqual(projector._provider, before)
        self.assertEqual((balances, sources), ({}, {}))

        with self.assertRaisesRegex(ValueError, "activity-mismatch"):
            redpoint.Projector({18001: _provider()}).preview(
                _transaction(4407302), {}, {18001: _provider()},
            )

    def test_transaction_shape_and_related_provider_fields_are_strict(self):
        transaction = _transaction()
        malformed = dict(transaction, request={"unused": 0})
        with self.assertRaisesRegex(ValueError, "intent-invalid"):
            redpoint.validate_intent(malformed)
        for provider in (_provider(activity_id=True), _provider(is_new=False),
                         _provider(is_new=3)):
            values = {18001: provider}
            with self.subTest(provider=provider):
                with self.assertRaisesRegex(ValueError, "provider-identity-invalid"):
                    redpoint.Projector(values).preview(transaction, {}, values)


class PolyhedronRedpointRpcIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _open_harness(self, path: Path):
        values = task_values()
        values[18001] = _provider()
        original = role_transactions.allowed_role_targets

        def allowed_targets(own):
            targets = original(own)
            targets["polyhedron_redpoint"] = {values[18001]["activity_id"]}
            return targets

        with patch.object(
                role_transactions, "allowed_role_targets", side_effect=allowed_targets):
            plan = _TaskRewardPlan(path, self.codec, values, progression=True)
        plan._role_transactions_enabled = True
        connection = OwnAccountConnection(
            plan, _FakeBaseConnection(), "game",
        )
        connection._state = "initialized"
        return plan, connection

    def _send(self, connection, *, index: int, server_index: int = 0):
        body = self.codec.encode("p18_pb.cs_18034", {})
        self.assertEqual(self.codec.decode("p18_pb.cs_18034", body), {})
        frame = ClientFrame(18034, index, server_index, body, 8)
        return connection._handle_extension_rpc(frame)

    def _decode_response(self, frame):
        return self.codec.decode("p18_pb.sc_18035", frame.body)

    @staticmethod
    def _projected_provider(plan):
        settings = plan._settings_store.snapshot()
        _day, _days, balances, sources = plan._daily_sign_snapshot(
            plan._now(), settings, include_role_transactions=False,
        )
        overlays = {}
        plan._role_projection(
            plan._now(), settings, balances, sources,
            provider_overlays=overlays, provider_commands={18001},
        )
        return overlays.get(18001, plan._values[18001])

    def test_real_codec_durable_cold_replay_repeat_noop_and_bad_index(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "settings.json"
            plan, connection = self._open_harness(path)
            original_seed = deepcopy(plan._seed)
            original_provider = deepcopy(plan._values[18001])

            first = self._send(connection, index=1)
            self.assertEqual([frame.command for frame in first], [18035])
            self.assertEqual(self._decode_response(first[0]), {"result": 0})
            self.assertEqual((first[0].index, first[0].server_index), (1, 1))
            committed = plan._settings_store.snapshot()
            self.assertEqual(committed["revision"], 1)
            self.assertEqual(committed["role_transactions"], [_transaction()])
            expected_provider = deepcopy(original_provider)
            expected_provider["is_new"] = 0
            self.assertEqual(self._projected_provider(plan), expected_provider)
            self.assertEqual(plan._seed, original_seed)
            self.assertEqual(plan._values[18001], original_provider)
            self.assertEqual(plan._base_balances, {2: 10, 40202: 3})
            self.assertEqual(connection._last_request_index, 1)
            self.assertEqual(connection._highest_server_index, 1)

            # A fresh request index after the durable marker is already clear
            # succeeds without another ledger revision or provider push.
            repeat = self._send(connection, index=2, server_index=1)
            self.assertEqual([frame.command for frame in repeat], [18035])
            self.assertEqual(self._decode_response(repeat[0]), {"result": 0})
            self.assertEqual((repeat[0].index, repeat[0].server_index), (2, 2))
            self.assertEqual(plan._settings_store.snapshot(), committed)

            # Reusing the same request index is rejected before persistence.
            with self.assertRaisesRegex(
                    InitializationError, "invalid-owned-rpc-request-index"):
                self._send(connection, index=2, server_index=2)
            self.assertEqual(plan._settings_store.snapshot(), committed)
            plan._settings_store.close()

            reopened, cold_connection = self._open_harness(path)
            self.assertEqual(reopened._settings_store.snapshot(), committed)
            self.assertEqual(self._projected_provider(reopened)["is_new"], 0)
            cold_repeat = self._send(cold_connection, index=1)
            self.assertEqual([frame.command for frame in cold_repeat], [18035])
            self.assertEqual(self._decode_response(cold_repeat[0]), {"result": 0})
            self.assertEqual(reopened._settings_store.snapshot(), committed)
            reopened._settings_store.close()


if __name__ == "__main__":
    unittest.main()
