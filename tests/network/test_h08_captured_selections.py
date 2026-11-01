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

from v5_server.business import h07_gear_rpc, h08_captured_selections as selections
from v5_server.business import h08_weekly_mode_rules as weekly_rules
from v5_server.business import h07_settings_store
from v5_server.business.h07_account_snapshot import OwnAccountConnection, OwnAccountPlan
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame

from test_h07_role_collection_rpc import _FakeBaseConnection
from test_h08_seizure_reward_rpc import _SeizureRewardPlan, _values as _reward_values


_SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"


def _values():
    return {
        44019: {
            "difficulty": 1001,
            "open_difficulty_list": [1001, 1002, 1003],
            "is_new_difficulty": 0,
        },
        44023: {
            "now_difficulty": 1,
            "difficulty_id_can_choose": [1, 2, 3],
            "is_new_difficulty": False,
            "receive_reward": [],
            "clear_list": [],
            "challenge_info": [],
        },
        44021: {"stage_list": [
            {"difficulty_id": tier, "stage_id": list(rule["stage_groups"][0])}
            for tier, rule in weekly_rules.BLACK_ZONE_RULES.items()
        ]},
    }


def _selection_values():
    values = _reward_values()
    values.update(_values())
    return values


class _SelectionHarness:
    def __init__(self, path: Path, codec: Codec):
        values = _selection_values()
        self.plan = _SeizureRewardPlan(path, codec, values)
        self.plan._items = [
            (record["command"], "snapshot",
             f"p{record['command'] // 1000}_pb.sc_{record['command']}")
            for record in self.plan._seed["records"]
        ]
        self.plan._provider_values = OwnAccountPlan._provider_values.__get__(
            self.plan, type(self.plan),
        )
        # The inherited seizure-reward fixture bypasses OwnAccountPlan's
        # captured favorite initialization; the generic projection still
        # needs its empty baseline when building provider rows.
        self.plan._initial_favorites = set()
        self.connection = OwnAccountConnection(
            self.plan, _FakeBaseConnection(), "game",
        )
        self.connection._state = "initialized"
        self.codec = codec

    def request(self, command: int, values: dict):
        body = self.codec.encode(f"p{command // 1000}_pb.cs_{command}", values)
        frame = ClientFrame(
            command,
            self.connection._last_request_index + 1,
            self.connection._highest_server_index,
            body,
            8,
        )
        return self.connection._handle_extension_rpc(frame)


def _projected_values(harness: _SelectionHarness) -> dict:
    plan = harness.plan
    now = plan._now()
    settings = plan._settings_store.snapshot()
    _day, _days, balances, sources = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False,
    )
    overlays = {}
    plan._role_projection(
        now, settings, balances, sources,
        provider_overlays=overlays,
        provider_commands={44019, 44023},
    )
    values = {
        record["command"]: deepcopy(record["values"])
        for record in plan._seed["records"]
    }
    values.update(overlays)
    return {command: values[command] for command in (44019, 44023)}


class H08CapturedSelectionsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def test_rpc_specs_match_static_schema(self):
        specs = {
            44016: ("p44_pb.cs_44016", "p44_pb.sc_44017", {"difficulty"}),
            44024: ("p44_pb.cs_44024", "p44_pb.sc_44025", {"difficulty_id"}),
        }
        for command, (request_message, response_message, request_fields) in specs.items():
            kind, actual_request, actual_response, fields, repeated = selections.RPC_SPECS[command]
            with self.subTest(command=command):
                self.assertEqual((actual_request, actual_response, fields, repeated),
                                 (request_message, response_message, request_fields, set()))
                encoded = self.codec.encode(request_message, {next(iter(fields)): 1})
                self.assertEqual(self.codec.decode(request_message, encoded),
                                 {next(iter(fields)): 1})
                response = self.codec.encode(response_message, {"result": 0})
                self.assertEqual(self.codec.decode(response_message, response), {"result": 0})
                self.assertIn(kind, selections.TRANSACTION_KINDS)

    def test_allowed_targets_come_from_both_active_provider_lists(self):
        values = _values()
        self.assertEqual(selections.allowed_targets(values), {
            "mythic_difficulty": {1001, 1002, 1003},
            "mythic_final_difficulty": {1, 2, 3},
        })

        malformed = deepcopy(values)
        malformed[44019]["open_difficulty_list"] = [1001, 1001]
        self.assertEqual(selections.allowed_targets(malformed), {
            "mythic_difficulty": set(),
            "mythic_final_difficulty": set(),
        })

    def test_primary_selection_updates_only_44019_and_preserves_other_fields(self):
        values = _values()
        before = deepcopy(values)
        transaction = selections.make_transaction(44016, {"difficulty": 1002}, 1_800_000_000)
        self.assertEqual(transaction, {
            "kind": "mythic_difficulty",
            "target_id": 1002,
            "items": [],
            "timestamp": 1_800_000_000,
            "request": {"difficulty": 1002},
        })

        projector = selections.Projector(values)
        trial, _own, costs, refunds = projector.preview(transaction, {}, values)
        self.assertEqual(costs, {})
        self.assertEqual(refunds, {})
        projected = deepcopy(values)
        trial.render_into(projected)
        self.assertEqual(projected[44019]["difficulty"], 1002)
        self.assertEqual(projected[44019]["open_difficulty_list"], before[44019]["open_difficulty_list"])
        self.assertEqual(projected[44019]["is_new_difficulty"], before[44019]["is_new_difficulty"])
        self.assertEqual(projected[44023], before[44023])

        with self.assertRaisesRegex(ValueError, "mythic-choice-not-open"):
            projector.preview(
                selections.make_transaction(44016, {"difficulty": 9999}, 1_800_000_001),
                {}, values,
            )

    def test_secondary_selection_is_a_separate_persistable_provider_update(self):
        values = _values()
        transaction = selections.make_transaction(44024, {"difficulty_id": 2}, 1_800_000_000)
        projector = selections.Projector(values)
        projector.apply(transaction, {}, values, {}, {})
        self.assertEqual(projector._provider["difficulty"], 1001)
        self.assertEqual(projector._provider_updates[44023]["now_difficulty"], 2)
        self.assertEqual(projector._provider_updates[44023]["difficulty_id_can_choose"], [1, 2, 3])

        projectors = {44019: projector}
        h07_gear_rpc.accept_provider_updates(selections, projector, projectors)
        replayed = h07_gear_rpc.replay_provider_values(values, projectors)
        self.assertEqual(replayed[44023]["now_difficulty"], 2)
        self.assertEqual(replayed[44019]["difficulty"], 1001)

        with self.assertRaisesRegex(ValueError, "mythic-final-choice-not-open"):
            projector.preview(
                selections.make_transaction(44024, {"difficulty_id": 9999}, 1_800_000_001),
                {}, replayed,
            )

    def test_primary_and_secondary_intents_replay_without_clobbering_each_other(self):
        values = _values()
        projectors = {}
        intents = [
            selections.make_transaction(44024, {"difficulty_id": 3}, 1_800_000_000),
            selections.make_transaction(44016, {"difficulty": 1003}, 1_800_000_001),
        ]
        for transaction in intents:
            replayed = h07_gear_rpc.replay_provider_values(values, projectors)
            projector = projectors.get(44019)
            if projector is None:
                projector = selections.Projector(replayed)
            projector.apply(transaction, {}, replayed, {}, {})
            projectors[44019] = projector
            h07_gear_rpc.accept_provider_updates(selections, projector, projectors)

        replayed = h07_gear_rpc.replay_provider_values(values, projectors)
        output = {}
        projectors[44019].render_into(output)
        self.assertEqual(output[44019]["difficulty"], 1003)
        self.assertEqual(replayed[44023]["now_difficulty"], 3)

    def test_both_selection_intents_roundtrip_through_bound_role_ledger(self):
        values = _values()
        targets = selections.allowed_targets(values)
        transactions = [
            selections.make_transaction(44016, {"difficulty": 1002}, 1_800_000_000),
            selections.make_transaction(44024, {"difficulty_id": 2}, 1_800_000_001),
        ]
        original = h07_gear_rpc.module_for_kind

        def module_for_kind(kind):
            if kind in selections.TRANSACTION_KINDS:
                return selections
            return original(kind)

        with tempfile.TemporaryDirectory(prefix="h08-captured-selection-") as directory:
            path = Path(directory) / "settings.json"

            def open_store():
                return h07_settings_store.SettingsStore(
                    path,
                    binding={
                        "session_config_sha256": "1" * 64,
                        "seed_sha256": "2" * 64,
                        "content_config_sha256": "3" * 64,
                    },
                    allowed_skins={}, allowed_scenes=set(), allowed_bgm=set(),
                    enable_daily_sign=True, allowed_daily_sign_reward_ids=set(),
                    enable_continuous_rewards=True,
                    allowed_seven_day_reward_ids=set(), allowed_month_card_reward_ids=set(),
                    enable_role_transactions=True,
                    allowed_role_targets=targets, allowed_role_item_ids=set(),
                )

            with patch.object(h07_gear_rpc, "module_for_kind", side_effect=module_for_kind):
                store = open_store()
                try:
                    store.commit_role_transactions(transactions, expected_revision=0)
                    self.assertEqual(store.snapshot()["revision"], 1)
                finally:
                    store.close()

                reopened = open_store()
                try:
                    self.assertEqual(reopened.snapshot()["role_transactions"], transactions)
                    self.assertEqual(reopened.snapshot()["revision"], 1)
                finally:
                    reopened.close()

    def test_secondary_only_rpc_persists_revision_and_replays_after_cold_open(self):
        with tempfile.TemporaryDirectory(prefix="h08-captured-selection-profile-") as directory:
            path = Path(directory) / "settings.json"
            harness = _SelectionHarness(path, self.codec)
            try:
                before_state = harness.plan._settings_store.snapshot()
                before = _projected_values(harness)
                self.assertEqual(before_state["revision"], 0)
                self.assertEqual(before[44023]["now_difficulty"], 1)

                response = harness.request(44024, {"difficulty_id": 2})
                self.assertEqual([frame.command for frame in response], [44023, 44025])
                pushed_provider = self.codec.decode("p44_pb.sc_44023", response[0].body)
                self.assertEqual(pushed_provider["now_difficulty"], 2)
                self.assertEqual(pushed_provider.get("challenge_info", []), [])
                self.assertEqual(
                    self.codec.decode("p44_pb.sc_44025", response[-1].body),
                    {"result": 0},
                )
                self.assertEqual(harness.connection._state, "initialized")
                committed = harness.plan._settings_store.snapshot()
                self.assertEqual(committed["revision"], 1)
                self.assertEqual(committed["role_transactions"], [{
                    "kind": "weekly_black_zone_select",
                    "target_id": 2,
                    "items": [],
                    "timestamp": harness.plan._now(),
                    "request": {"difficulty_id": 2},
                }])
                after = _projected_values(harness)
                self.assertEqual(after[44019]["difficulty"], before[44019]["difficulty"])
                self.assertEqual(after[44023]["now_difficulty"], 2)

                harness.plan._settings_store.close()
                cold = _SelectionHarness(path, self.codec)
                try:
                    reopened = cold.plan._settings_store.snapshot()
                    self.assertEqual(reopened["revision"], 1)
                    self.assertEqual(reopened["role_transactions"], committed["role_transactions"])
                    cold_values = _projected_values(cold)
                    self.assertEqual(cold_values[44019]["difficulty"], before[44019]["difficulty"])
                    self.assertEqual(cold_values[44023]["now_difficulty"], 2)
                finally:
                    cold.plan._settings_store.close()
            finally:
                if not harness.plan._settings_store._closed:
                    harness.plan._settings_store.close()

    def test_intent_rejects_field_mismatch_and_zero_choice(self):
        self.assertIsNone(selections.make_transaction(44016, {"difficulty": 0}, 1_800_000_000))
        self.assertIsNone(selections.make_transaction(
            44024, {"difficulty_id": 1, "unexpected": 2}, 1_800_000_000
        ))
        transaction = selections.make_transaction(44016, {"difficulty": 1002}, 1_800_000_000)
        transaction["request"]["difficulty"] = 1003
        with self.assertRaisesRegex(ValueError, "request-invalid"):
            selections.validate_intent(transaction)


if __name__ == "__main__":
    unittest.main()
