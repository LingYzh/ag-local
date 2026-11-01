from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = ROOT / "tests" / "network"
for _path in (ROOT, NETWORK_TESTS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from v5_server.business import h07_gear_rpc
from v5_server.business import h08_unclaimed_tips as tips
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame

from test_h07_role_collection_rpc import _FakeBaseConnection, _SCHEMA_PATH


_NOW = 1_793_200_000
_RUN2_DECODED = Path(
    r"C:\Users\AnnaC\AppData\Local\AGLocal\official-sdk"
    r"\812b111c-ac9e-4005-9324-ccf373a04da5\analysis-20261031T085741Z-88529ced"
    r"\decoded.json"
)
_SOURCE_PATHS = {
    "PlayerAction_sha256": ROOT / "qa/h08-offline-completion-20261028/modes/extracted/PlayerAction.lua.bytes",
    "PlayerAction_trace_sha256": ROOT / "qa/h08-offline-completion-20261028/modes/extracted/PlayerAction.lua.traces.json",
    "PlayerData_sha256": ROOT / "qa/h08-offline-completion-20261028/modes/extracted-data/PlayerData.lua.bytes",
    "PlayerData_trace_sha256": ROOT / "qa/h08-offline-completion-20261028/modes/extracted-data/PlayerData.lua.traces.json",
    "BossAdvanceSwitchView_sha256": ROOT / "qa/h08-offline-completion-20261028/modes/candidate-ui-assets/BossAdvanceSwitchView.lua.bytes",
    "BossAdvanceSwitchView_trace_sha256": ROOT / "qa/h08-offline-completion-20261028/modes/candidate-ui-assets/BossAdvanceSwitchView.lua.traces.json",
    "BossSwitchView_sha256": ROOT / "qa/h08-offline-completion-20261028/modes/candidate-ui-assets/BossSwitchView.lua.bytes",
    "BossSwitchView_trace_sha256": ROOT / "qa/h08-offline-completion-20261028/modes/candidate-ui-assets/BossSwitchView.lua.traces.json",
    "MailConst_sha256": ROOT / "qa/h08-offline-completion-20261028/modes/candidate-const-assets/MailConst.lua.bytes",
    "MailConst_trace_sha256": ROOT / "qa/h08-offline-completion-20261028/modes/candidate-const-assets/MailConst.lua.traces.json",
}


def _provider() -> dict:
    return {
        "reward": [
            {"id": 1, "stage": 4},
            {"id": 2, "stage": 0},
            {"id": 3, "stage": 2},
        ],
        "provider_extension": {"preserve": ["opaque", 7]},
    }


class _InterleavedProviderUpdate:
    PROVIDER_COMMAND = 12023
    RENDER_LAST = False

    def __init__(self, value):
        self._provider = deepcopy(value)

    def replay_into(self, values):
        values[self.PROVIDER_COMMAND] = deepcopy(self._provider)
        return values

    def render_into(self, values):
        values[self.PROVIDER_COMMAND] = deepcopy(self._provider)
        return values


class UnclaimedTipTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _plan(self, path: Path, provider: dict):
        from test_h07_task_reward_rpc import _TaskRewardPlan, _values
        from v5_server.business.h07_account_snapshot import OwnAccountConnection, OwnAccountPlan
        from v5_server.business.h07_settings_store import SettingsStore

        values = _values()
        values[tips.PROVIDER_COMMAND] = deepcopy(provider)
        fixture_path = path.with_name(path.stem + "-bootstrap.json")
        plan = _TaskRewardPlan(fixture_path, self.codec, values)
        plan._settings_store.close()
        fixture_path.unlink(missing_ok=True)

        allowed = deepcopy(plan._settings_store._allowed_role_targets)
        allowed.update(tips.allowed_targets(values))
        plan._settings_store = SettingsStore(
            path,
            binding=plan._settings_binding,
            allowed_skins={}, allowed_scenes=set(), allowed_bgm=set(),
            allowed_role_targets=allowed, allowed_role_item_ids={1},
            enable_daily_sign=True, allowed_daily_sign_reward_ids=set(),
            enable_continuous_rewards=True, allowed_seven_day_reward_ids=set(),
            allowed_month_card_reward_ids=set(), enable_role_transactions=True,
        )
        plan._role_projection = OwnAccountPlan._role_projection.__get__(plan)
        plan._role_transactions_enabled = True
        connection = OwnAccountConnection(
            plan, _FakeBaseConnection(), "game",
        )
        connection._state = "initialized"
        return plan, connection

    def _send(self, connection, command: int, request: dict):
        frame = ClientFrame(
            command,
            connection._last_request_index + 1,
            connection._highest_server_index,
            self.codec.encode(f"p{command // 1000}_pb.cs_{command}", request),
            8,
        )
        frames = connection._handle_extension_rpc(frame)
        response = self.codec.decode(
            f"p{command // 1000}_pb.sc_{command + 1}", frames[-1].body,
        )
        return response, frames

    def test_frozen_rpc_schema_rules_and_result_only_flags(self):
        self.assertEqual(tips.PROVIDER_COMMAND, 12023)
        self.assertEqual(tips.REPLAY_KEY, (12023, "unclaimed_tip_read"))
        self.assertEqual(tips.RPC_SPECS[12024], (
            "unclaimed_tip_read", "p12_pb.cs_12024", "p12_pb.sc_12025",
            {"id"}, set(),
        ))
        self.assertTrue(tips.NO_TASK_EFFECT)
        self.assertTrue(tips.RESULT_ONLY_RESPONSE)
        self.assertFalse(tips.NOTIFY_PROVIDER)
        self.assertFalse(tips.NOTIFY_HERO)
        self.assertEqual(tips.DEPENDENCY_PROVIDER_COMMANDS, ())
        self.assertEqual(tips.EXTRA_PROVIDER_COMMANDS, ())
        self.assertEqual(len(tips.RULES_SHA256), 64)
        self.assertEqual(
            hashlib.sha256(json.dumps(
                tips.RULES_DOCUMENT, sort_keys=True, separators=(",", ":"),
                ensure_ascii=True,
            ).encode("ascii")).hexdigest(),
            tips.RULES_SHA256,
        )

        request = {"id": 2}
        request_bytes = self.codec.encode("p12_pb.cs_12024", request)
        self.assertEqual(self.codec.decode("p12_pb.cs_12024", request_bytes), request)
        response = {"result": 0}
        response_bytes = self.codec.encode("p12_pb.sc_12025", response)
        self.assertEqual(self.codec.decode("p12_pb.sc_12025", response_bytes), response)
        self.assertTrue(tips.validate_response(12024, request, response))
        self.assertFalse(tips.validate_response(12024, request, {"result": 0, "items": []}))
        self.assertEqual(tips.failure_response(12024, request, 0), {"result": 2})
        self.assertIsNone(tips.make_transaction(12024, request, _NOW))

    def test_rules_hash_pins_frozen_sources_and_the_sanitized_wire_sample(self):
        source = tips.RULES_DOCUMENT["source"]
        for label, path in _SOURCE_PATHS.items():
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), source[label])
        self.assertEqual(SCHEMA_SHA256, source["schema_sha256"])

        raw = _RUN2_DECODED.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),
                         tips.RULES_DOCUMENT["sample"]["decoded_sha256"])
        capture = json.loads(raw)
        rows = sorted(capture["rows"],
                      key=lambda row: (row.get("timestamp_ns", 0), row.get("ordinal", 0)))
        initial = next(row for row in rows if row.get("command") == 12023)
        self.assertIn({"id": 2, "stage": 0}, initial["values"]["reward"])
        requests = [row for row in rows if row.get("command") == 12024]
        responses = [row for row in rows if row.get("command") == 12025]
        self.assertEqual(len(requests), 1)
        self.assertEqual(len(responses), 1)
        request, response = requests[0], responses[0]
        self.assertEqual(request["values"], {"id": 2})
        self.assertEqual(response["values"], {"result": 0})
        self.assertLess(initial["timestamp_ns"], request["timestamp_ns"])
        self.assertLess(request["timestamp_ns"], response["timestamp_ns"])
        self.assertFalse(any(
            row.get("command") == 12023 and row.get("timestamp_ns", 0) > request["timestamp_ns"]
            for row in rows
        ))

    def test_seed_rows_are_capabilities_stage_zero_is_present_and_unknown_is_not(self):
        values = {12023: _provider()}
        self.assertEqual(tips.allowed_targets(values), {"unclaimed_tip_read": {1, 2, 3}})
        transaction = tips.make_transaction_from_seed(12024, {"id": 2}, _NOW, values)
        self.assertEqual(transaction, {
            "kind": "unclaimed_tip_read",
            "target_id": 2,
            "items": [],
            "timestamp": _NOW,
            "request": {"id": 2},
        })
        self.assertIsNone(tips.make_transaction_from_seed(12024, {"id": 999}, _NOW, values))
        self.assertIsNone(tips.make_transaction_from_seed(12024, {"id": 2, "extra": 1}, _NOW, values))
        self.assertEqual(tips.allowed_targets({12023: {"reward": []}}),
                         {"unclaimed_tip_read": set()})
        self.assertIsNone(tips.make_transaction_from_seed(
            12024, {"id": 2}, _NOW, {12023: {"reward": []}},
        ))
        self.assertEqual(tips.allowed_targets({}), {"unclaimed_tip_read": set()})

    def test_projector_removes_one_id_and_preserves_other_rows_fields_and_wallets(self):
        values = {12023: _provider()}
        original = deepcopy(values)
        own = {"hero_info_list": [{"unlock": 1}]}
        balances, sources = {2: 10}, {2: 15009}
        transaction = tips.make_transaction_from_seed(12024, {"id": 2}, _NOW, values)
        projector = tips.Projector(values)
        self.assertEqual(projector.apply(transaction, own, values, balances, sources), [])

        expected = deepcopy(original)
        expected[12023]["reward"] = [
            {"id": 1, "stage": 4}, {"id": 3, "stage": 2},
        ]
        self.assertEqual(projector.render_into({}), expected)
        self.assertEqual(values, original)
        self.assertEqual(own, {"hero_info_list": [{"unlock": 1}]})
        self.assertEqual((balances, sources), ({2: 10}, {2: 15009}))

        # Reapplying the same intent is accepted as a local no-op.
        before = projector.render_into({})
        self.assertEqual(projector.apply(transaction, own, values, balances, sources), [])
        self.assertEqual(projector.render_into({}), before)

    def test_render_last_overlay_preserves_interleaved_provider_update(self):
        seed = {12023: _provider()}
        transaction = tips.make_transaction_from_seed(12024, {"id": 2}, _NOW, seed)
        reader = tips.Projector(seed)
        self.assertEqual(reader.apply(transaction, {}, seed, {}, {}), [])

        updated = {
            "reward": [
                {"id": 1, "stage": 5},
                {"id": 2, "stage": 0},
                {"id": 3, "stage": 2},
                {"id": 4, "stage": 1},
            ],
            "provider_extension": {"preserve": ["updated", 9]},
            "new_provider_field": {"keep": True},
        }
        interleaved = h07_gear_rpc.replay_provider_values(
            {12023: deepcopy(seed[12023])},
            {12023: _InterleavedProviderUpdate(updated), tips.REPLAY_KEY: reader},
        )
        self.assertEqual(interleaved[12023], {
            "reward": [
                {"id": 1, "stage": 5},
                {"id": 3, "stage": 2},
                {"id": 4, "stage": 1},
            ],
            "provider_extension": {"preserve": ["updated", 9]},
            "new_provider_field": {"keep": True},
        })
        self.assertEqual(seed[12023], _provider())

    def test_temp_settings_store_reopen_and_duplicate_rpc_do_not_write(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "unclaimed-tips.json"
        provider = _provider()
        plan, connection = self._plan(path, provider)
        self.addCleanup(plan._settings_store.close)

        response, frames = self._send(connection, 12024, {"id": 2})
        self.assertEqual(response, {"result": 0})
        self.assertEqual([frame.command for frame in frames], [12025])
        committed = path.read_bytes()
        state = plan._settings_store.snapshot()
        self.assertEqual(state["revision"], 1)
        self.assertEqual(len(state["role_transactions"]), 1)
        self.assertEqual(state["role_transactions"][0]["target_id"], 2)

        response, frames = self._send(connection, 12024, {"id": 2})
        self.assertEqual(response, {"result": 0})
        self.assertEqual([frame.command for frame in frames], [12025])
        self.assertEqual(path.read_bytes(), committed)
        self.assertEqual(plan._settings_store.snapshot()["revision"], 1)
        self.assertEqual(len(plan._settings_store.snapshot()["role_transactions"]), 1)

        response, frames = self._send(connection, 12024, {"id": 999})
        self.assertEqual(response, {"result": 2})
        self.assertEqual([frame.command for frame in frames], [12025])
        self.assertEqual(connection._state, "initialized")
        self.assertEqual(path.read_bytes(), committed)

        plan._settings_store.close()
        reopened, _connection = self._plan(path, provider)
        self.addCleanup(reopened._settings_store.close)
        reopened_state = reopened._settings_store.snapshot()
        self.assertEqual(reopened_state["revision"], 1)
        self.assertEqual(len(reopened_state["role_transactions"]), 1)
        overlays = {}
        reopened._role_projection(
            reopened._now(), reopened_state, reopened._base_balances,
            reopened._base_sources, provider_overlays=overlays,
            provider_commands={12023},
        )
        self.assertEqual(overlays[12023]["reward"], [
            {"id": 1, "stage": 4}, {"id": 3, "stage": 2},
        ])
        self.assertEqual(overlays[12023]["provider_extension"],
                         provider["provider_extension"])

    def test_empty_provider_and_malformed_rows_fail_softly_without_projector_write(self):
        empty = {12023: {"reward": [], "metadata": "keep"}}
        self.assertEqual(tips.allowed_targets(empty), {"unclaimed_tip_read": set()})
        self.assertIsNone(tips.make_transaction_from_seed(12024, {"id": 2}, _NOW, empty))

        for rewards in (
            [{"id": True, "stage": 0}],
            [{"id": 2, "stage": True}],
            [{"id": 2, "stage": 0, "unexpected": 1}],
            [{"id": 2, "stage": 0}, {"id": 2, "stage": 1}],
            "not-a-list",
        ):
            bad = {12023: {"reward": rewards, "metadata": "preserve"}}
            self.assertEqual(tips.allowed_targets(bad), {"unclaimed_tip_read": set()})
            self.assertIsNone(tips.make_transaction_from_seed(
                12024, {"id": 2}, _NOW, bad,
            ))

        values = {12023: _provider()}
        projector = tips.Projector(values)
        before = deepcopy(projector.__dict__)
        malformed_transaction = tips.make_transaction_from_seed(
            12024, {"id": 2}, _NOW, values,
        )
        malformed_transaction["request"] = {"id": True}
        with self.assertRaisesRegex(ValueError, "unclaimed-tip-intent-invalid"):
            projector.apply(malformed_transaction, {}, values, {}, {})
        self.assertEqual(projector.__dict__, before)
        self.assertEqual(values, {12023: _provider()})

        for bad_provider in (
            {"reward": []},
            {"reward": [{"id": 2, "stage": True}]},
        ):
            with self.subTest(provider=bad_provider):
                temporary = tempfile.TemporaryDirectory()
                self.addCleanup(temporary.cleanup)
                path = Path(temporary.name) / "soft-reject.json"
                plan, connection = self._plan(path, bad_provider)
                self.addCleanup(plan._settings_store.close)
                before_file = path.read_bytes()
                response, frames = self._send(connection, 12024, {"id": 2})
                self.assertEqual(response, {"result": 2})
                self.assertEqual([frame.command for frame in frames], [12025])
                self.assertEqual(connection._state, "initialized")
                self.assertEqual(path.read_bytes(), before_file)


if __name__ == "__main__":
    unittest.main()
