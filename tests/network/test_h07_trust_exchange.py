from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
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

from test_h07_role_collection_rpc import _FakeBaseConnection, _NOW, _SCHEMA_PATH
from test_h07_task_reward_rpc import _TaskRewardPlan, _values as _task_values
from v5_server.business import h07_trust_exchange as trust_exchange
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import (
    InitializationError,
    OwnAccountConnection,
    OwnAccountPlan,
)
from v5_server.business.h07_gear_rpc import allowed_targets as gear_allowed_targets
from v5_server.business.h07_settings_store import SettingsStoreError
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame


_SCHEMA_SHA256 = "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0"
_LOCAL_ZONE = timezone(timedelta(hours=8))
_INPUTS = frozenset((*range(50001, 50037), *range(50039, 50067)))


def _next_daily_boundary(timestamp: int) -> int:
    local = datetime.fromtimestamp(timestamp, _LOCAL_ZONE)
    next_day = (local - timedelta(hours=5)).date() + timedelta(days=1)
    return int(datetime.combine(next_day, datetime.min.time(), _LOCAL_ZONE)
               .replace(hour=5).timestamp())


def _make_values(*, input_counts=None, output_counts=None, quota=None,
                 seed_timestamp=_NOW - 100, timed_rows=None):
    values = _task_values()
    values[10503] = {
        "timestamp": seed_timestamp,
        "next_weekly_refresh_time": seed_timestamp + 100000,
    }
    values[15009] = {"currency_list": []}
    input_counts = {50001: 8} if input_counts is None else dict(input_counts)
    output_counts = {} if output_counts is None else dict(output_counts)
    timed_rows = {} if timed_rows is None else dict(timed_rows)
    inventory = {**input_counts, **output_counts}
    values[17009] = {"material_list": [
        ({"id": item_id, "num": amount, **(
            {"time_valid": timed_rows[item_id]} if item_id in timed_rows else {}
        )})
        for item_id, amount in sorted(inventory.items())
    ]}
    values[73005] = {} if quota is None else {"limit_list": [
        {"item_id": item_id, "use": used} for item_id, used in sorted(quota.items())
    ]}
    return values


def _wallet_from_values(values):
    rows = values[17009]["material_list"]
    return ({row["id"]: row["num"] for row in rows},
            {row["id"]: 17009 for row in rows})


class _TrustHarness:
    def __init__(self, path: Path, codec: Codec, values: dict, now: int):
        self.plan = _TaskRewardPlan(path, codec, values)
        self.plan._role_transactions_enabled = True
        self.plan._role_projection = OwnAccountPlan._role_projection.__get__(self.plan)
        self.plan._now_value = now
        self.plan._base_balances, self.plan._base_sources = _wallet_from_values(values)
        # This changes only the temporary store's allowed intent set. The test
        # still uses the production SettingsStore, codec, connection router,
        # and role projector; startup/admission registration remains out of scope.
        self.plan._settings_store._allowed_role_targets.update(gear_allowed_targets(values))
        self.connection = OwnAccountConnection(
            self.plan, _FakeBaseConnection(), "game",
        )
        self.connection._state = "initialized"

    def close(self):
        self.plan._settings_store.close()

    def send(self, index: int, values: dict, *, server_index: int | None = None):
        if server_index is None:
            server_index = self.connection._highest_server_index
        body = self.plan._codec.encode("p73_pb.cs_73010", values)
        frame = ClientFrame(73010, index, server_index, body, 8)
        return self.connection._handle_extension_rpc(frame)


class H07TrustExchangeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _harness(self, temporary, values=None, *, now=_NOW):
        harness = _TrustHarness(
            Path(temporary.name) / "trust-settings.json", self.codec,
            _make_values() if values is None else values, now,
        )
        self.addCleanup(harness.close)
        return harness

    def _decode(self, command, frame):
        return self.codec.decode(f"p{command // 1000}_pb.sc_{command}", frame.body)

    def _request(self, inputs, target=30012, quantity=1):
        return {
            "use_item_list": inputs,
            "reward_item_list": [{"id": target, "num": quantity}],
        }

    def test_frozen_input_ids_ratios_caps_and_source_hashes_are_bound(self):
        self.assertEqual(trust_exchange.INPUT_GIFT_IDS, _INPUTS)
        self.assertEqual(len(trust_exchange.INPUT_GIFT_IDS), 64)
        self.assertTrue(set(trust_exchange.OUTPUT_RATIOS).isdisjoint(_INPUTS))
        self.assertEqual(trust_exchange.OUTPUT_RATIOS, {
            30012: 4, 30013: 8, 30014: 16, 30015: 32,
        })
        self.assertEqual(trust_exchange.DAILY_OUTPUT_CAPS, {
            30012: 30, 30013: 20, 30014: 15, 30015: 10,
        })
        self.assertEqual(trust_exchange.RULES_DOCUMENT["scope"],
                         "Bounded local compatibility derived from frozen client rules; official success capture unavailable.")
        self.assertEqual(trust_exchange.RULES_DOCUMENT["sources"]["ItemCfg.lua"]["asset_sha256"],
                         "dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09")
        raw = json.dumps(trust_exchange.RULES_DOCUMENT, sort_keys=True,
                         separators=(",", ":"), ensure_ascii=True).encode("ascii")
        self.assertEqual(hashlib.sha256(raw).hexdigest(), trust_exchange.RULES_SHA256)
        source_table = ROOT / "qa" / "h08-evidence-implementation-20261027" / "trust-exchange" / "source-table.json"
        source_raw = source_table.read_bytes()
        self.assertEqual(hashlib.sha256(source_raw).hexdigest(),
                         "8f8878c8d0e5207f1b92f7428dfc7d6c195b88eca0f49fcc140f6082964e903b")
        recovered = json.loads(source_raw)
        rows = recovered["client_selection_contract"]["item_rows"]
        self.assertEqual({row["id"] for row in rows}, _INPUTS)
        self.assertTrue(all(row["type"] == 10 and row["sub_type"] == 1
                            and row["rare"] == 4 for row in rows))
        self.assertEqual(recovered["excluded_target_products"], [
            {"id": 30012, "type": 10, "sub_type": 2, "rare": 2,
             "reason": "UI picker requires subtype 1; this is the conversion output item"},
            {"id": 30013, "type": 10, "sub_type": 2, "rare": 3,
             "reason": "UI picker requires subtype 1; this is the conversion output item"},
            {"id": 30014, "type": 10, "sub_type": 2, "rare": 4,
             "reason": "UI picker requires subtype 1; this is the conversion output item"},
            {"id": 30015, "type": 10, "sub_type": 2, "rare": 5,
             "reason": "UI picker requires subtype 1; this is the conversion output item"},
        ])
        for target_id, ratio in trust_exchange.OUTPUT_RATIOS.items():
            tx = trust_exchange.make_transaction(
                73010,
                {"use_item_list": [{"id": 50001, "num": ratio}],
                 "reward_item_list": [{"id": target_id, "num": 1}]},
                _NOW,
            )
            self.assertEqual(tx["target_id"], target_id)

    def test_real_73010_rpc_mixes_eligible_ids_and_sends_absolute_wallet_before_result(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _make_values(input_counts={50001: 5, 50002: 4}, output_counts={30012: 2})
        harness = self._harness(temporary, values)

        frames = harness.send(1, self._request([
            {"id": 50002, "num": 1}, {"id": 50001, "num": 3},
        ]))
        self.assertEqual([frame.command for frame in frames], [17023, 73011])
        self.assertEqual(self._decode(73011, frames[-1]), {"result": 0})
        inventory = self._decode(17023, frames[0])
        self.assertEqual(inventory["normal_items"], [
            {"id": 30012, "num": 3},
            {"id": 50001, "num": 2},
            {"id": 50002, "num": 3},
        ])
        state = harness.plan._settings_store.snapshot()
        self.assertEqual(state["revision"], 1)
        self.assertEqual(state["role_transactions"], [{
            "kind": "trust_gift_exchange", "target_id": 30012,
            "items": [{"id": 50001, "num": 3}, {"id": 50002, "num": 1}],
            "timestamp": _NOW,
        }])
        self.assertNotIn("reward_item_list", state["role_transactions"][0])
        self.assertEqual(harness.connection._state, "initialized")
        self.assertEqual(harness.connection._events[-1].code, "trust_gifts_exchanged")

        # Re-projecting one committed ledger prefix is cache-stable; it cannot
        # apply either the wallet delta or quota a second time.
        settings = harness.plan._settings_store.snapshot()
        first = harness.plan._role_projection(
            _NOW, settings, dict(harness.plan._base_balances),
            dict(harness.plan._base_sources), provider_overlays={},
        )
        second = harness.plan._role_projection(
            _NOW, settings, dict(harness.plan._base_balances),
            dict(harness.plan._base_sources), provider_overlays={},
        )
        self.assertEqual(first, second)
        self.assertEqual(first[1][30012], 3)

    def test_forged_reward_output_product_input_and_malformed_rows_reject_without_write(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary, _make_values(input_counts={50001: 20}))
        path = harness.plan._settings_store._path
        before_state = harness.plan._settings_store.snapshot()
        before_bytes = path.read_bytes()
        invalid_requests = [
            self._request([{"id": 50001, "num": 4}], target=30013, quantity=1),
            self._request([{"id": 30012, "num": 4}], target=30012, quantity=1),
            self._request([{"id": 50001, "num": 2}, {"id": 50001, "num": 2}]),
            self._request([{"id": 50001, "num": 0}]),
            self._request([{"id": 50001, "num": 5}]),
            {"use_item_list": [{"id": 50001, "num": 4}],
             "reward_item_list": [{"id": 30012, "num": 1}, {"id": 30012, "num": 1}]},
        ]
        for index, request in enumerate(invalid_requests, 1):
            frames = harness.send(index, request)
            self.assertEqual([frame.command for frame in frames], [73011])
            self.assertEqual(self._decode(73011, frames[-1]), {"result": 2})
            self.assertEqual(harness.connection._state, "initialized")
            self.assertEqual(harness.plan._settings_store.snapshot(), before_state)
            self.assertEqual(path.read_bytes(), before_bytes)
        self.assertIsNone(trust_exchange.make_transaction(
            73010,
            {"use_item_list": [{"id": True, "num": 4}],
             "reward_item_list": [{"id": 30012, "num": 1}]},
            _NOW,
        ))

    def test_daily_cap_allows_equality_and_rejects_next_output_atomically(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _make_values(input_counts={50001: 124})
        harness = self._harness(temporary, values)
        accepted = harness.send(1, self._request([{"id": 50001, "num": 120}], quantity=30))
        self.assertEqual(self._decode(73011, accepted[-1]), {"result": 0})
        after_first = harness.plan._settings_store.snapshot()
        path = harness.plan._settings_store._path
        bytes_after_first = path.read_bytes()
        rejected = harness.send(2, self._request([{"id": 50001, "num": 4}], quantity=1))
        self.assertEqual([frame.command for frame in rejected], [73011])
        self.assertEqual(self._decode(73011, rejected[-1]), {"result": 2})
        self.assertEqual(path.read_bytes(), bytes_after_first)
        self.assertEqual(harness.plan._settings_store.snapshot(), after_first)
        overlays = {}
        _own, balances, _sources, _rewards = harness.plan._role_projection(
            _NOW, after_first, dict(harness.plan._base_balances),
            dict(harness.plan._base_sources), provider_overlays=overlays,
        )
        self.assertEqual(overlays[73005]["limit_list"], [{"item_id": 30012, "use": 30}])
        self.assertEqual(balances[50001], 4)
        self.assertEqual(balances[30012], 30)

    def test_nonzero_seed_quota_resets_at_utc8_0500_and_cold_replay_keeps_old_wallet_delta(self):
        boundary = _next_daily_boundary(_NOW)
        seed_time = boundary - 1000
        old_transaction_time = boundary - 500
        values = _make_values(
            input_counts={50001: 8}, output_counts={30012: 0},
            quota={30012: 29}, seed_timestamp=seed_time,
        )
        values[73005] = {"limit_list": [{"item_id": 30012, "use": 29}]}
        temp_first = tempfile.TemporaryDirectory()
        self.addCleanup(temp_first.cleanup)
        harness = self._harness(temp_first, values, now=boundary + 10)
        request = self._request([{"id": 50001, "num": 4}])
        frames = harness.send(1, request)
        self.assertEqual(self._decode(73011, frames[-1]), {"result": 0})
        overlays = {}
        _own, balances, _sources, _rewards = harness.plan._role_projection(
            boundary + 10, harness.plan._settings_store.snapshot(),
            dict(harness.plan._base_balances), dict(harness.plan._base_sources),
            provider_overlays=overlays,
        )
        self.assertEqual(overlays[73005]["limit_list"], [{"item_id": 30012, "use": 1}])
        self.assertEqual(balances[30012], 1)

        # Even with an empty ledger, a provider overlay must advance the seed
        # quota through the daily boundary before returning the current state.
        temp_zero = tempfile.TemporaryDirectory()
        self.addCleanup(temp_zero.cleanup)
        zero_values = _make_values(
            input_counts={50001: 4}, quota={30012: 7}, seed_timestamp=seed_time,
        )
        zero = self._harness(temp_zero, zero_values, now=boundary + 10)
        zero_overlay = {}
        zero._own, _zero_balances, _zero_sources, _zero_rewards = zero.plan._role_projection(
            boundary + 10, zero.plan._settings_store.snapshot(),
            dict(zero.plan._base_balances), dict(zero.plan._base_sources),
            provider_overlays=zero_overlay,
        )
        self.assertEqual(zero_overlay[73005]["limit_list"], [])

        # A persisted spend from the previous logical day still changes the
        # wallet on cold replay, but the current-day counter has reset to zero.
        temp_second = tempfile.TemporaryDirectory()
        self.addCleanup(temp_second.cleanup)
        cold_values = _make_values(
            input_counts={50001: 4}, output_counts={30012: 0},
            quota={30012: 7}, seed_timestamp=seed_time,
        )
        cold = self._harness(temp_second, cold_values, now=boundary + 10)
        transaction = {
            "kind": "trust_gift_exchange", "target_id": 30012,
            "items": [{"id": 50001, "num": 4}], "timestamp": old_transaction_time,
        }
        cold.plan._settings_store.commit_role_transaction(transaction, expected_revision=0)
        settings = cold.plan._settings_store.snapshot()
        reset_overlay = {}
        _own, cold_balances, _sources, rows = cold.plan._role_projection(
            boundary + 10, settings, dict(cold.plan._base_balances),
            dict(cold.plan._base_sources), provider_overlays=reset_overlay,
        )
        self.assertEqual(rows, [[{"id": 30012, "num": 1}]])
        self.assertEqual(cold_balances[50001], 0)
        self.assertEqual(cold_balances[30012], 1)
        self.assertEqual(reset_overlay[73005]["limit_list"], [])

    def test_timed_input_source_conflict_and_overflow_fail_before_any_mutation(self):
        cases = (
            (_make_values(input_counts={50001: 4}, timed_rows={50001: 100}),
             {50001: 4}, {50001: 17009}, "timed-input"),
            (_make_values(input_counts={50001: 4}),
             {50001: 4}, {50001: 15009}, "input-source-conflict"),
            (_make_values(input_counts={50001: 4}, output_counts={30012: 0xFFFFFFFF}),
             {50001: 4, 30012: 0xFFFFFFFF}, {50001: 17009, 30012: 17009}, "overflow"),
        )
        transaction = {
            "kind": "trust_gift_exchange", "target_id": 30012,
            "items": [{"id": 50001, "num": 4}], "timestamp": _NOW,
        }
        for values, balances, sources, _name in cases:
            projector = trust_exchange.Projector(values)
            own = deepcopy(values[14009])
            own_before, balances_before, sources_before = deepcopy(own), dict(balances), dict(sources)
            projector_before = (deepcopy(projector._provider), dict(projector._uses), projector._last_advance)
            with self.assertRaises(ValueError):
                projector.apply(transaction, own, values, balances, sources)
            self.assertEqual(own, own_before)
            self.assertEqual(balances, balances_before)
            self.assertEqual(sources, sources_before)
            self.assertEqual((projector._provider, projector._uses, projector._last_advance),
                             projector_before)

        # A timed row unrelated to the spent gift remains untouched; the input
        # itself is still required to be permanent.
        unrelated = _make_values(input_counts={50001: 4, 50002: 9}, timed_rows={50002: 123})
        projector = trust_exchange.Projector(unrelated)
        own = deepcopy(unrelated[14009])
        balances, sources = _wallet_from_values(unrelated)
        self.assertEqual(projector.apply(transaction, own, unrelated, balances, sources),
                         [{"id": 30012, "num": 1}])
        self.assertEqual(unrelated[17009]["material_list"][1],
                         {"id": 50002, "num": 9, "time_valid": 123})

    def test_missing_or_malformed_provider_clock_and_material_disable_capability(self):
        values = _make_values()
        self.assertEqual(gear_allowed_targets(values)["trust_gift_exchange"],
                         {30012, 30013, 30014, 30015})
        for altered in (
            {key: value for key, value in values.items() if key != 73005},
            {key: value for key, value in values.items() if key != 10503},
            {key: value for key, value in values.items() if key != 17009},
            {**values, 73005: {"limit_list": [{"item_id": 99999, "use": 0}]}},
            {**values, 73005: {"limit_list": [
                {"item_id": 30012, "use": 1}, {"item_id": 30012, "use": 1},
            ]}},
            {**values, 73005: {"limit_list": [{"item_id": 30012, "use": 31}]}},
        ):
            self.assertNotIn("trust_gift_exchange", gear_allowed_targets(altered))
        with self.assertRaises(ValueError):
            trust_exchange.Projector({key: value for key, value in values.items()
                                     if key != 73005})
        clockless = {key: value for key, value in values.items() if key != 10503}
        with self.assertRaises(ValueError):
            trust_exchange.Projector(clockless)
        projector = trust_exchange.Projector(values)
        before = (deepcopy(projector._provider), dict(projector._uses), projector._last_advance)
        with self.assertRaisesRegex(ValueError, "clock-stale"):
            projector.advance(values[10503]["timestamp"] - 1)
        self.assertEqual((projector._provider, projector._uses, projector._last_advance), before)

    def test_cas_conflict_returns_rejection_without_write_or_disconnect(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)
        path = harness.plan._settings_store._path
        before = path.read_bytes()
        with patch.object(
                harness.plan._settings_store, "commit_role_transaction",
                side_effect=SettingsStoreError("settings-store-role-revision-conflict")):
            frames = harness.send(1, self._request([{"id": 50001, "num": 4}]))
        self.assertEqual([frame.command for frame in frames], [73011])
        self.assertEqual(self._decode(73011, frames[-1]), {"result": 2})
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(harness.connection._state, "initialized")


if __name__ == "__main__":
    unittest.main()
