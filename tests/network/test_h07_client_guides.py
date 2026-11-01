from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = ROOT / "tests" / "network"
for _path in (ROOT, NETWORK_TESTS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from test_h07_role_collection_rpc import (
    _FakeBaseConnection,
    _SCHEMA_PATH,
    _values as _collection_values,
)
from v5_server.business import h07_client_guides as guide_rules
from v5_server.business import h07_role_transactions as role_transactions
from v5_server.business import h07_settings_store as settings_store
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import (
    InitializationError,
    OwnAccountConnection,
)
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame


_NOW = 1_800_000_000
_PROVIDER_COMMANDS = ((14009, "p14_pb", "sc_14009"), (12111, "p12_pb", "sc_12111"))


def _values(*, guides=(), include_provider=True):
    values = _collection_values()
    if include_provider:
        values[12111] = {"mod_guide_list": list(guides)}
    return values


class _GuidePlan:
    def __init__(self, path, codec, values):
        self._codec = codec
        self._now_value = _NOW
        self._values = deepcopy(values)
        self._items = [item for item in _PROVIDER_COMMANDS if item[0] in self._values]
        self._seed = {"records": [
            {"command": command, "values": deepcopy(self._values[command])}
            for command, _provider, _message in self._items
        ]}
        self._content = {"starter": {"skin_id": 1}}
        self._role_transactions_enabled = True
        self._base_balances = {1: 100}
        self._base_sources = {1: 15009}
        targets = role_transactions.allowed_role_targets(self._values[14009])
        targets.update(guide_rules.allowed_guide_targets(self._values))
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
            allowed_role_targets=targets,
            allowed_role_item_ids={1},
            enable_daily_sign=True,
            allowed_daily_sign_reward_ids=set(),
            enable_continuous_rewards=True,
            allowed_seven_day_reward_ids=set(),
            allowed_month_card_reward_ids=set(),
            enable_role_transactions=True,
        )

    def _now(self):
        return self._now_value

    def _provider_values(self, now):
        values = deepcopy(self._values)
        guide_rules.render_guide_overlay(values, self._settings_store.snapshot(), now)
        return tuple(values[command] for command, _provider, _message in self._items)

    def _daily_sign_snapshot(self, now, settings, *, include_role_transactions=True):
        return None, [], dict(self._base_balances), dict(self._base_sources)

    def _role_projection(self, now, settings, balances, sources, *, values=None):
        provider_values = self._values if values is None else values
        return role_transactions.project_role_transactions(
            provider_values, settings, now, balances, sources,
        )

    def _save_setting(self, kind, *values):
        if kind != "role_transaction":
            raise AssertionError(f"unexpected setting kind: {kind}")
        transaction, revision = values
        try:
            self._settings_store.commit_role_transaction(
                transaction, expected_revision=revision,
            )
        except settings_store.SettingsStoreError as error:
            raise InitializationError(error.code) from None


class _GuideHarness:
    def __init__(self, path, codec, values=None):
        self.plan = _GuidePlan(path, codec, _values() if values is None else values)
        self.connection = OwnAccountConnection(
            self.plan, _FakeBaseConnection(), "game",
        )
        self.connection._state = "initialized"

    def request(self, guide_id, index, server_index):
        body = self.plan._codec.encode(
            "p12_pb.cs_12112", {"mod_guide_id": guide_id},
        )
        frame = ClientFrame(12112, index, server_index, body, 8)
        return frame, self.connection._handle_extension_rpc(frame)


class H07ClientGuideRulesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def test_overlay_accepts_valid_one_key_intent_without_changing_guide_history(self):
        values = {12111: {"mod_guide_list": [1005]}}
        intent = {"kind": "hero_one_key", "target_id": 1070, "timestamp": _NOW,
                  "level": 91, "break_list": [], "items": [{"id": 40104, "num": 3}]}
        expected = deepcopy(values)
        guide_rules.render_guide_overlay(values, {"role_transactions": [intent]}, _NOW)
        self.assertEqual(values, expected)
        for changes in ({"level": True}, {"break_list": [0, 0]}, {"unknown": 1}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                guide_rules.render_guide_overlay(values, {
                    "role_transactions": [dict(intent, **changes)],
                }, _NOW)
            self.assertEqual(values, expected)

    def test_targets_are_bounded_by_the_12111_provider_and_current_config(self):
        values = _values()
        targets = guide_rules.allowed_guide_targets(values)
        self.assertEqual(targets, {"weak_guide_finish": set(guide_rules.WEAK_GUIDE_IDS)})
        self.assertEqual(len(guide_rules.WEAK_GUIDE_IDS), 31)
        self.assertIn(3001, targets["weak_guide_finish"])
        self.assertEqual(guide_rules.allowed_guide_targets(_values(include_provider=False)), {})
        self.assertEqual(
            guide_rules.allowed_guide_targets({12111: {"mod_guide_list": "bad"}}), {},
        )

    def test_transaction_requires_exact_no_reward_shape_and_legal_id(self):
        guide_rules.validate_guide_transaction({
            "kind": "weak_guide_finish", "target_id": 3001,
            "items": [], "timestamp": _NOW,
        })
        invalid = (
            {"kind": "weak_guide_finish", "target_id": 3001,
             "items": [], "timestamp": _NOW, "extra": 1},
            {"kind": "weak_guide_finish", "target_id": 0,
             "items": [], "timestamp": _NOW},
            {"kind": "weak_guide_finish", "target_id": 999999,
             "items": [], "timestamp": _NOW},
            {"kind": "weak_guide_finish", "target_id": True,
             "items": [], "timestamp": _NOW},
            {"kind": "weak_guide_finish", "target_id": 3001,
             "items": [{"id": 1, "num": 1}], "timestamp": _NOW},
            {"kind": "weak_guide_finish", "target_id": 3001,
             "items": [], "timestamp": 0},
        )
        for transaction in invalid:
            with self.subTest(transaction=transaction):
                with self.assertRaises(ValueError):
                    guide_rules.validate_guide_transaction(transaction)

    def test_overlay_appends_once_and_only_changes_the_weak_guide_provider(self):
        values = _values(guides=[1005])
        settings = {"role_transactions": [
            {"kind": "weak_guide_finish", "target_id": 3001,
             "items": [], "timestamp": _NOW},
        ]}
        before = deepcopy(values)
        guide_rules.render_guide_overlay(values, settings, _NOW)
        self.assertEqual(values[12111], {"mod_guide_list": [1005, 3001]})
        self.assertEqual(values[14009], before[14009])

    def test_overlay_rejects_duplicate_history_or_duplicate_ledger_atomically(self):
        values = _values(guides=[3001])
        before = deepcopy(values)
        settings = {"role_transactions": [
            {"kind": "weak_guide_finish", "target_id": 3001,
             "items": [], "timestamp": _NOW},
        ]}
        with self.assertRaisesRegex(ValueError, "weak-guide-duplicate-transaction"):
            guide_rules.render_guide_overlay(values, settings, _NOW)
        self.assertEqual(values, before)

        values = _values()
        settings["role_transactions"].append({
            "kind": "weak_guide_finish", "target_id": 3001,
            "items": [], "timestamp": _NOW,
        })
        with self.assertRaisesRegex(ValueError, "weak-guide-duplicate-transaction"):
            guide_rules.render_guide_overlay(values, settings, _NOW)
        self.assertEqual(values[12111], {"mod_guide_list": []})


class H07ClientGuideRpcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _harness(self, temporary, values=None):
        harness = _GuideHarness(
            Path(temporary.name) / "settings.json", self.codec, values,
        )
        self.addCleanup(harness.plan._settings_store.close)
        return harness

    def _decode(self, frame):
        return self.codec.decode("p12_pb.sc_12113", frame.body)

    def test_guide_finish_is_saved_without_rewards_and_replays_on_provider(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary, _values(guides=[1005]))
        _request, frames = harness.request(3001, 1, 0)
        self.assertEqual([(row.command, row.index, row.server_index) for row in frames],
                         [(12113, 1, 1)])
        self.assertEqual(self._decode(frames[-1]), {"result": 0})
        state = harness.plan._settings_store.snapshot()
        self.assertEqual(state["revision"], 1)
        self.assertEqual(state["role_transactions"], [{
            "kind": "weak_guide_finish", "target_id": 3001,
            "items": [], "timestamp": _NOW,
        }])
        self.assertEqual(harness.plan._base_balances, {1: 100})
        self.assertEqual(harness.plan._provider_values(_NOW)[1], {
            "mod_guide_list": [1005, 3001],
        })

        before_repeat = harness.plan._settings_store.snapshot()
        _repeat, repeat_frames = harness.request(3001, 2, frames[-1].server_index)
        self.assertEqual([row.command for row in repeat_frames], [12113])
        self.assertEqual(self._decode(repeat_frames[-1]), {"result": 0})
        self.assertEqual(harness.plan._settings_store.snapshot(), before_repeat)

        harness.plan._settings_store.close()
        reopened = _GuidePlan(
            Path(temporary.name) / "settings.json", self.codec,
            _values(guides=[1005]),
        )
        self.addCleanup(reopened._settings_store.close)
        self.assertEqual(reopened._provider_values(_NOW)[1], {
            "mod_guide_list": [1005, 3001],
        })

    def test_completed_guide_is_idempotent_and_does_not_write(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary, _values(guides=[3001]))
        before = harness.plan._settings_store.snapshot()
        _request, frames = harness.request(3001, 1, 0)
        self.assertEqual([row.command for row in frames], [12113])
        self.assertEqual(self._decode(frames[-1]), {"result": 0})
        self.assertEqual(harness.plan._settings_store.snapshot(), before)
        self.assertEqual(harness.connection._last_request_index, 1)

    def test_unknown_target_or_missing_provider_returns_result_two_and_keeps_session(self):
        cases = (
            (999999, _values()),
            (0, _values()),
            (3001, _values(include_provider=False)),
            (3001, {**_values(), 12111: {"unexpected": []}}),
        )
        for guide_id, values in cases:
            with self.subTest(guide_id=guide_id, has_provider=12111 in values):
                temporary = tempfile.TemporaryDirectory()
                self.addCleanup(temporary.cleanup)
                harness = self._harness(temporary, values)
                before = harness.plan._settings_store.snapshot()
                _request, frames = harness.request(guide_id, 1, 0)
                self.assertEqual([row.command for row in frames], [12113])
                self.assertEqual(self._decode(frames[-1]), {"result": 2})
                self.assertEqual(harness.plan._settings_store.snapshot(), before)
                self.assertEqual(harness.connection._last_request_index, 1)
                self.assertEqual(harness.connection._state, "initialized")

    def test_cas_conflict_returns_result_two_without_committing_the_request(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)
        original_save = harness.plan._save_setting

        def inject_conflict(kind, *args):
            if harness.plan._settings_store.snapshot()["revision"] == 0:
                harness.plan._settings_store.commit_role_transaction({
                    "kind": "weak_guide_finish", "target_id": 1201,
                    "items": [], "timestamp": _NOW,
                }, expected_revision=0)
            return original_save(kind, *args)

        harness.plan._save_setting = inject_conflict
        _request, frames = harness.request(3001, 1, 0)
        self.assertEqual([row.command for row in frames], [12113])
        self.assertEqual(self._decode(frames[-1]), {"result": 2})
        state = harness.plan._settings_store.snapshot()
        self.assertEqual(state["revision"], 1)
        self.assertEqual([row["target_id"] for row in state["role_transactions"]], [1201])
        self.assertEqual(harness.connection._last_request_index, 1)


if __name__ == "__main__":
    unittest.main()
