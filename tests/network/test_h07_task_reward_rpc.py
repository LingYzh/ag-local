from __future__ import annotations

from copy import deepcopy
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

from test_h07_role_collection_rpc import (
    _FakeBaseConnection,
    _RoleCollectionPlan,
    _NOW,
    _SCHEMA_PATH,
)
from v5_server.business import h07_role_transactions as role_transactions
from v5_server.business import h07_settings_store as settings_store
from v5_server.business import h07_task_rewards as task_rewards
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import InitializationError, OwnAccountConnection
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame


_TASK_ID = 100014
_MILESTONE_ID = 120002
_BASE_BALANCES = {2: 10, 35: 20, 40202: 3}
_BASE_SOURCES = {2: 15009, 35: 15009, 40202: 17009}


def _row(task_id: int, progress: int, *, flag: int = 0, expiry: int = 0):
    return {
        "id": task_id,
        "progress": progress,
        "complete_flag": flag,
        "expired_timestamp": expiry,
    }


def _values(*, progress: int = 50000, milestone_progress: int = 1,
            task_expiry: int = 0, milestone_expiry: int = 0):
    from test_h07_role_collection_rpc import _values as role_values

    values = role_values()
    values[28001] = {
        "assignment_phase": 2,
        "newbie_phase": 3,
        "send_type": 4,
        "assignment_list": [
            _row(_TASK_ID, progress, expiry=task_expiry),
            _row(_MILESTONE_ID, milestone_progress, expiry=milestone_expiry),
        ],
    }
    values[10503] = {
        "timestamp": _NOW - 100,
        "next_weekly_refresh_time": _NOW + 100000,
    }
    return values


class _TaskRewardPlan(_RoleCollectionPlan):
    def __init__(self, path, codec, values=None):
        values = _values() if values is None else values
        bootstrap_path = path.with_name(path.stem + "-bootstrap.json")
        super().__init__(bootstrap_path, codec, values)
        self._settings_store.close()
        bootstrap_path.unlink(missing_ok=True)
        self._items.append((28001, "p28_pb", "sc_28001"))
        self._seed = {
            "records": [
                {"command": command, "values": deepcopy(value)}
                for command, value in values.items()
            ]
        }
        self._base_balances = dict(_BASE_BALANCES)
        self._base_sources = dict(_BASE_SOURCES)

        allowed_targets = role_transactions.allowed_role_targets(self._values[14009])
        seeded_ids = {row["id"] for row in values[28001]["assignment_list"]}
        allowed_targets["task_reward"] = seeded_ids & set(task_rewards.TASK_RULES)
        self._settings_store = settings_store.SettingsStore(
            path,
            binding={
                "session_config_sha256": "1" * 64,
                "seed_sha256": "2" * 64,
                "content_config_sha256": "3" * 64,
            },
            allowed_skins={},
            allowed_scenes=set(),
            allowed_bgm=set(),
            allowed_role_targets=allowed_targets,
            allowed_role_item_ids={1},
            enable_daily_sign=True,
            allowed_daily_sign_reward_ids=set(),
            enable_continuous_rewards=True,
            allowed_seven_day_reward_ids=set(),
            allowed_month_card_reward_ids=set(),
            enable_role_transactions=True,
        )

    def _provider_values(self, now):
        values = {
            record["command"]: deepcopy(record["values"])
            for record in self._seed["records"]
        }
        from v5_server.business.h07_task_rewards import render_task_overlay
        render_task_overlay(values, self._settings_store.snapshot())
        return tuple(values[command] for command, _provider, _message in self._items)

    def _save_setting(self, kind, *values):
        if kind != "role_transaction":
            raise AssertionError(f"unexpected setting kind: {kind}")
        transaction, revision = values
        try:
            self._settings_store.commit_role_transaction(
                transaction, expected_revision=revision
            )
        except settings_store.SettingsStoreError as error:
            raise InitializationError(error.code) from None


class _TaskRewardRpcHarness:
    def __init__(self, path, codec, values=None):
        self.plan = _TaskRewardPlan(path, codec, values)
        self.plan._role_transactions_enabled = True
        self.connection = OwnAccountConnection(
            self.plan, _FakeBaseConnection(), "game"
        )
        self.connection._state = "initialized"

    def request(self, index, server_index, task_id):
        body = self.plan._codec.encode("p28_pb.cs_28010", {"id": task_id})
        frame = ClientFrame(28010, index, server_index, body, 8)
        return frame, self.connection._handle_extension_rpc(frame)


class H07TaskRewardRpcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _decode(self, command, frame):
        return self.codec.decode(f"p{command // 1000}_pb.sc_{command}", frame.body)

    def _harness(self, temporary, values=None):
        harness = _TaskRewardRpcHarness(
            Path(temporary.name) / "settings.json", self.codec, values
        )
        self.addCleanup(harness.plan._settings_store.close)
        return harness

    def test_claim_notifies_milestone_and_absolute_inventory_then_reopens_overlay(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)

        _request, frames = harness.request(1, 0, _TASK_ID)
        self.assertEqual(
            [(frame.command, frame.index, frame.server_index) for frame in frames],
            [(28007, 0, 1), (17023, 0, 2), (28011, 1, 3)],
        )
        self.assertEqual(self._decode(28007, frames[0])["progress_list"],
                         [_row(_MILESTONE_ID, 2)])
        inventory = self._decode(17023, frames[1])["normal_items"]
        self.assertEqual(inventory, [
            {"id": 2, "num": 510}, {"id": 35, "num": 60}, {"id": 40202, "num": 4},
        ])
        self.assertEqual(self._decode(28011, frames[-1]), {
            "result": 0,
            "reward_list": [{"id": 35, "num": 40}, {"id": 2, "num": 500},
                            {"id": 40202, "num": 1}],
        })
        committed = harness.plan._settings_store.snapshot()
        self.assertEqual(committed["revision"], 1)
        self.assertEqual(committed["role_transactions"], [{
            "kind": "task_reward", "target_id": _TASK_ID, "items": [], "timestamp": _NOW,
        }])

        harness.plan._settings_store.close()
        reopened = self._harness(temporary)
        reopened_settings = reopened.plan._settings_store.snapshot()
        provider = dict(zip(
            (command for command, _provider, _message in reopened.plan._items),
            reopened.plan._provider_values(_NOW), strict=True,
        ))
        self.assertEqual(provider[28001]["assignment_phase"], 2)
        self.assertEqual(provider[28001]["newbie_phase"], 3)
        self.assertEqual(provider[28001]["send_type"], 4)
        self.assertEqual(provider[28001]["assignment_list"], [
            _row(_TASK_ID, 50000, flag=1), _row(_MILESTONE_ID, 2),
        ])
        own, balances, sources, _rewards = reopened.plan._role_projection(
            _NOW, reopened_settings, dict(_BASE_BALANCES), dict(_BASE_SOURCES)
        )
        self.assertEqual(own["hero_info_list"][0]["hero_base_info"]["id"], 1095)
        self.assertEqual(balances, {2: 510, 35: 60, 40202: 4})
        self.assertEqual(sources, _BASE_SOURCES)

    def test_repeat_claim_is_empty_without_commit_and_old_request_index_is_rejected(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)
        _first, first_frames = harness.request(1, 0, _TASK_ID)
        committed = harness.plan._settings_store.snapshot()

        _repeat, repeated = harness.request(2, first_frames[-1].server_index, _TASK_ID)
        self.assertEqual([(frame.command, frame.index) for frame in repeated], [(28011, 2)])
        repeated_reply = self._decode(28011, repeated[-1])
        self.assertEqual(repeated_reply["result"], 0)
        self.assertEqual(repeated_reply.get("reward_list", []), [])
        self.assertEqual(harness.plan._settings_store.snapshot(), committed)

        old = ClientFrame(28010, 2, repeated[-1].server_index,
                          self.codec.encode("p28_pb.cs_28010", {"id": _TASK_ID}), 8)
        fresh = OwnAccountConnection(harness.plan, _FakeBaseConnection(), "game")
        fresh._state = "initialized"
        fresh._last_request_index = 2
        fresh._last_ack = repeated[-1].server_index
        fresh._highest_server_index = repeated[-1].server_index
        fresh._next_server_index = repeated[-1].server_index + 1
        with self.assertRaises(InitializationError) as caught:
            fresh._handle_extension_rpc(old)
        self.assertEqual(caught.exception.code, "invalid-owned-rpc-request-index")

    def test_ineligible_unseeded_expired_wrong_week_and_overflow_claims_do_not_commit(self):
        cases = (
            (_values(progress=49999), _TASK_ID, "task-progress-required"),
            (_values(), 999999, "task-not-supported"),
            (_values(task_expiry=_NOW - 1), _TASK_ID, "task-expired"),
            (_values(), 100013, "task-not-supported"),
        )
        for values, task_id, expected_code in cases:
            with self.subTest(code=expected_code, task_id=task_id):
                temporary = tempfile.TemporaryDirectory()
                self.addCleanup(temporary.cleanup)
                harness = self._harness(temporary, values)
                path = Path(temporary.name) / "settings.json"
                before_bytes = path.read_bytes()
                before = harness.plan._settings_store.snapshot()
                with self.assertRaises(InitializationError) as caught:
                    harness.request(1, 0, task_id)
                self.assertIn(expected_code, caught.exception.code)
                self.assertEqual(path.read_bytes(), before_bytes)
                self.assertEqual(harness.plan._settings_store.snapshot(), before)
                self.assertEqual((harness.connection._last_request_index,
                                  harness.connection._last_ack,
                                  harness.connection._highest_server_index,
                                  harness.connection._next_server_index), (0, 0, 0, 1))

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        overflow = self._harness(temporary)
        overflow.plan._base_balances[35] = 0xFFFFFFFF - 39
        with self.assertRaises(InitializationError) as caught:
            overflow.request(1, 0, _TASK_ID)
        self.assertIn("task-item-overflow", caught.exception.code)
        self.assertEqual(overflow.plan._settings_store.snapshot()["revision"], 0)
        self.assertEqual((overflow.connection._last_request_index,
                          overflow.connection._last_ack,
                          overflow.connection._highest_server_index,
                          overflow.connection._next_server_index), (0, 0, 0, 1))

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        conflict = self._harness(temporary)
        conflict.plan._base_sources[35] = 17009
        with self.assertRaises(InitializationError) as caught:
            conflict.request(1, 0, _TASK_ID)
        self.assertIn("task-item-source", caught.exception.code)
        self.assertEqual(conflict.plan._settings_store.snapshot()["revision"], 0)
        self.assertEqual((conflict.connection._last_request_index,
                          conflict.connection._last_ack,
                          conflict.connection._highest_server_index,
                          conflict.connection._next_server_index), (0, 0, 0, 1))

    def test_wrong_week_and_unknown_item_namespace_are_rejected(self):
        for values, item_id, source, expected in (
            (_values(), None, None, "task-snapshot-week-unavailable"),
            (_values(), 49999, 17009, "task-unsupported"),
        ):
            temporary = tempfile.TemporaryDirectory()
            self.addCleanup(temporary.cleanup)
            harness = self._harness(temporary, values)
            if expected == "task-snapshot-week-unavailable":
                harness.plan._seed["records"][-1]["values"]["next_weekly_refresh_time"] = _NOW - 1
                harness.plan._values[10503]["next_weekly_refresh_time"] = _NOW - 1
            else:
                with patch.dict(task_rewards.ITEM_SOURCES, {item_id: source}), \
                     patch.dict(task_rewards.TASK_RULES, {
                         _TASK_ID: (11, 50000, ((item_id, 1),), 0),
                     }):
                    # A type-11 task without a known ItemCfg reward namespace cannot be paid.
                    with self.assertRaises(InitializationError) as caught:
                        harness.request(1, 0, _TASK_ID)
                    self.assertIn("unsupported", caught.exception.code)
                continue
            with self.assertRaises(InitializationError) as caught:
                harness.request(1, 0, _TASK_ID)
            self.assertIn(expected, caught.exception.code)
            self.assertEqual(harness.plan._settings_store.snapshot()["revision"], 0)

    def test_atomic_replace_failure_leaves_no_claim_and_same_request_retries_once(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)
        path = Path(temporary.name) / "settings.json"
        request = ClientFrame(28010, 1, 0,
                              self.codec.encode("p28_pb.cs_28010", {"id": _TASK_ID}), 8)
        before_bytes = path.read_bytes()
        before_state = harness.plan._settings_store.snapshot()
        with patch("v5_server.business.h07_settings_store.os.replace",
                   side_effect=OSError("synthetic write failure")):
            with self.assertRaises(InitializationError) as caught:
                harness.connection._handle_extension_rpc(request)
        self.assertEqual(caught.exception.code, "settings-store-io-error")
        self.assertEqual(path.read_bytes(), before_bytes)
        self.assertEqual(harness.plan._settings_store.snapshot(), before_state)
        self.assertEqual((harness.connection._last_request_index,
                          harness.connection._last_ack,
                          harness.connection._highest_server_index,
                          harness.connection._next_server_index), (0, 0, 0, 1))

        frames = harness.connection._handle_extension_rpc(request)
        self.assertEqual([frame.command for frame in frames], [28007, 17023, 28011])
        self.assertEqual(harness.plan._settings_store.snapshot()["revision"], 1)
        self.assertEqual(len(harness.plan._settings_store.snapshot()["role_transactions"]), 1)


if __name__ == "__main__":
    unittest.main()
