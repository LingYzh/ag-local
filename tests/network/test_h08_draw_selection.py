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

import test_h07_account_snapshot as snapshot_support
from v5_server.business import h07_gear_rpc, h07_role_transactions, h07_settings_store
from v5_server.business import h08_draw_queries as draw_queries
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import InitializationError
from v5_server.business.h07_gear_rpc import ReplayCheckpoint
from v5_server.network.codec import Codec, CodecError
from v5_server.network.framing import ClientFrame


_SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
_DUPLICATE_PROVIDER_COUNT = 7
_DRAW_ROWS = (
    (5030601, 0, 1053, 1, 1),
    (5030301, 9, 1054, 1, 0),
    (4080101, 6, 0, 0, 0),
    (3200901, 0, 1061, 1, 0),
    (3000801, 30, 1028, 1, 0),
    (10002, 40, 2590000, 10, 0),
)


class H08DrawSelectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        snapshot_support.H07OwnAccountSnapshotTests.setUpClass()
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.fixture = snapshot_support.H07OwnAccountSnapshotTests(methodName="runTest")
        self.fixture.setUp()
        self.addCleanup(self._close_plan)
        self._rig_counter = 0
        self._make_plan(_DUPLICATE_PROVIDER_COUNT)

    def _close_plan(self):
        plan = getattr(self.fixture, "plan", None)
        if plan is not None:
            plan.close()

    def _provider_values(self, *, tagged=True):
        values = snapshot_support._minimum_message(self.codec, "p16_pb.sc_16015")
        values["draw_info_list"] = [
            {"id": pool_id, "ssr_draw_times": ssr, "up": up,
             "up_times": up_times, "is_new": (is_new if tagged else 0)}
            for pool_id, ssr, up, up_times, is_new in _DRAW_ROWS
        ]
        return values

    def _settings_store(self, plan, path):
        values = {row["command"]: row["values"] for row in plan._seed["records"]}
        targets = h07_role_transactions.allowed_role_targets(values[14009])
        targets.update(h07_gear_rpc.allowed_targets(values))
        store = h07_settings_store.SettingsStore(
            path,
            binding=plan._settings_binding,
            allowed_skins={}, allowed_scenes=set(), allowed_bgm=set(),
            allowed_role_targets=targets, allowed_role_item_ids=set(),
            enable_daily_sign=True, allowed_daily_sign_reward_ids=set(),
            enable_continuous_rewards=True, allowed_seven_day_reward_ids=set(),
            allowed_month_card_reward_ids=set(), enable_role_transactions=True,
        )
        plan._settings_store = store
        plan._role_transactions_enabled = True
        plan._daily_sign_enabled = True
        plan._continuous_rewards_enabled = True

        from v5_server.business.h07_continuous_rewards import SEVEN_DAY_ACTIVITY_ID
        daily = next(record["values"] for record in plan._seed["records"]
                     if record["command"] == 11013)
        logical_day = plan._logical_daily_sign_day(plan._now())
        daily.update(year=logical_day.year, month=logical_day.month, day=logical_day.day,
                     sign_list=[])
        seven = next(record["values"] for record in plan._seed["records"]
                     if record["command"] == 11015)
        seven.update(activity_id=SEVEN_DAY_ACTIVITY_ID, sign_count=0, last_sign_time=0)

        def daily_snapshot(now, settings, *, include_role_transactions=True):
            balances, sources = {}, {}
            for command, field in ((15009, "currency_list"), (17009, "material_list")):
                provider = next((record["values"] for record in plan._seed["records"]
                                 if record["command"] == command), {})
                for row in provider.get(field, []):
                    balances[row["id"]] = row["num"]
                    sources[row["id"]] = command
            return plan._logical_daily_sign_day(now), [], balances, sources

        plan._daily_sign_snapshot = daily_snapshot

    def _make_plan(self, provider_count, *, tagged=True, settings_path=None):
        seed = deepcopy(self.fixture.seed)
        plan_value = deepcopy(self.fixture.plan_value)
        for record in seed["records"]:
            if record["command"] == 15009:
                record["values"].setdefault("currency_list", [])
            elif record["command"] == 17009:
                record["values"].setdefault("material_list", [])
        provider_records = [{
            "command": 16015,
            "message": "p16_pb.sc_16015",
            "values": self._provider_values(tagged=tagged),
        } for _ in range(provider_count)]
        provider_items = [{
            "command": 16015,
            "message": "p16_pb.sc_16015",
            "provider": "snapshot",
        } for _ in range(provider_count)]
        seed["records"][-1:-1] = provider_records
        plan_value["items"][-1:-1] = provider_items

        old_plan = getattr(self.fixture, "plan", None)
        if old_plan is not None:
            old_plan.close()
        self.fixture.plan = self.fixture.make_plan(seed=seed, plan=plan_value)
        self.plan = self.fixture.plan
        if settings_path is None:
            settings_path = Path(self.temporary.name) / f"settings-{self._rig_counter}.json"
            self._rig_counter += 1
        settings_path = Path(settings_path)
        self.settings_path = settings_path
        self._settings_store(self.plan, settings_path)
        self.plan._validate_daily_sign_seed()
        self.plan._validate_continuous_reward_seed()
        self.content_before = deepcopy(self.plan._content)
        self.connection = self.fixture._authenticated_game()
        self.init_frames = self.connection.handle(ClientFrame(10200, 0, 0, b"", 8))
        self.assertEqual(self.connection.state, "initialized")
        self.seed_before = deepcopy(self.plan._seed)

    def _frame(self, command, values, *, index=None, server_index=None):
        message = f"p16_pb.cs_{command}"
        body = self.codec.encode(message, values)
        return ClientFrame(
            command,
            0 if command == 16020 else (
                self.connection._last_request_index + 1 if index is None else index
            ),
            self.connection._highest_server_index if server_index is None else server_index,
            body,
            8,
        )

    def _send(self, command, values):
        return self.connection.handle(self._frame(command, values))

    def _provider(self, plan=None):
        target = self.plan if plan is None else plan
        projected = target._provider_values(target._now())
        return next(value for item, value in zip(target._items, projected, strict=True)
                    if item[0] == 16015)

    def _providers(self):
        projected = self.plan._provider_values(self.plan._now())
        return [value for item, value in zip(self.plan._items, projected, strict=True)
                if item[0] == 16015]

    def _snapshot_role_state(self):
        plan = self.plan
        settings = plan._settings_store.snapshot()
        now = plan._now()
        _day, _days, balances, sources = plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        overlays = {}
        own, balances, sources, _rewards = plan._role_projection(
            now, settings, balances, sources, provider_overlays=overlays,
        )
        return own, balances, sources

    def test_all_six_pools_accept_actual_candidate_ids_and_only_mutate_selected_up(self):
        selected = {
            5030601: 1095,
            5030301: 1095,
            4080101: 1066,
            3200901: 1093,
            3000801: 1199,
            10002: 2510000,
        }
        original_provider = deepcopy(self._provider())
        original_role_state = self._snapshot_role_state()
        original_settings = self.plan._settings_store.snapshot()
        start_server_index = self.connection._next_server_index
        for expected_index, (pool_id, item_id) in enumerate(selected.items(), 1):
            replies = self._send(16016, {"id": pool_id, "up": item_id})
            self.assertEqual(len(replies), 1)
            reply, = replies
            self.assertEqual((reply.command, reply.index, reply.server_index),
                             (16017, expected_index, start_server_index + expected_index - 1))
            self.assertEqual(self.codec.decode("p16_pb.sc_16017", reply.body), {"result": 0})
        current = self._provider()
        for provider in self._providers():
            self.assertEqual(provider, current)
        self.assertEqual(self.plan._seed, self.seed_before)
        self.assertEqual(self._snapshot_role_state(), original_role_state)
        self.assertEqual(
            self.plan._settings_store.snapshot()["role_transactions"],
            [{"kind": "draw_up_select", "target_id": pool_id, "items": [],
              "timestamp": self.plan._now(), "request": {"up": item_id}}
             for pool_id, item_id in selected.items()],
        )
        self.assertEqual(self.plan._settings_store.snapshot()["revision"], len(selected))
        self.assertEqual(self.plan._content, self.content_before)
        for old_row, new_row in zip(original_provider["draw_info_list"],
                                    current["draw_info_list"], strict=True):
            pool_id = old_row["id"]
            if pool_id in selected:
                self.assertEqual(new_row["up"], selected[pool_id])
                self.assertEqual(new_row["up_times"], old_row["up_times"] + 1)
                for field in ("ssr_draw_times", "is_new"):
                    self.assertEqual(new_row[field], old_row[field])
            else:
                self.assertEqual(new_row, old_row)
        self.assertEqual(set(current), set(original_provider))
        self.assertEqual(start_server_index + len(selected), self.connection._next_server_index)
        self.assertEqual(original_settings["role_transactions"], [])
        history, = self._send(16012, {"id": 5030301})
        self.assertEqual(history.command, 16013)
        history_result = self.codec.decode("p16_pb.sc_16013", history.body)
        self.assertEqual((history_result["result"], history_result["ssr_draw_times"]), (0, 9))
        self.assertEqual(history_result.get("draw_record_list", []), [])
        for provider in self._providers():
            self.assertEqual(provider, self._provider())

    def test_subpool_id_zero_unknown_pool_and_unknown_choice_are_business_refusals(self):
        before = self.plan._settings_store.snapshot()
        requests = (
            {"id": 5030601, "up": 170022},
            {"id": 5030601, "up": 0},
            {"id": 99999999, "up": 1095},
            {"id": 5030601, "up": 1299},
        )
        for values in requests:
            reply, = self._send(16016, values)
            self.assertEqual(self.codec.decode("p16_pb.sc_16017", reply.body), {"result": 2})
            self.assertEqual(self.connection.state, "initialized")
        self.assertEqual(self.plan._settings_store.snapshot(), before)
        self.assertEqual(self.plan._seed, self.seed_before)

    def test_same_up_is_noop_and_3000801_allows_two_changes_then_blocks(self):
        initial = self.plan._settings_store.snapshot()
        reply, = self._send(16016, {"id": 5030601, "up": 1053})
        self.assertEqual(self.codec.decode("p16_pb.sc_16017", reply.body), {"result": 0})
        self.assertEqual(self.plan._settings_store.snapshot(), initial)

        for item_id in (1199, 1111):
            reply, = self._send(16016, {"id": 3000801, "up": item_id})
            self.assertEqual(self.codec.decode("p16_pb.sc_16017", reply.body), {"result": 0})
        state = self.plan._settings_store.snapshot()
        self.assertEqual(state["role_transactions"][-1]["target_id"], 3000801)
        self.assertEqual(self._provider()["draw_info_list"][4]["up_times"], 3)

        reply, = self._send(16016, {"id": 3000801, "up": 1094})
        self.assertEqual(self.codec.decode("p16_pb.sc_16017", reply.body), {"result": 2})
        self.assertEqual(self.plan._settings_store.snapshot(), state)
        reply, = self._send(16016, {"id": 3000801, "up": 1111})
        self.assertEqual(self.codec.decode("p16_pb.sc_16017", reply.body), {"result": 0})
        self.assertEqual(self.plan._settings_store.snapshot(), state)

    def test_up_counter_uint32_overflow_blocks_only_different_choices(self):
        row = next(row for row in self.plan._seed["records"][-2]["values"]["draw_info_list"]
                   if row["id"] == 5030601)
        row["up_times"] = 0xFFFFFFFF
        for provider in (record for record in self.plan._seed["records"]
                         if record["command"] == 16015):
            provider["values"]["draw_info_list"][0]["up_times"] = 0xFFFFFFFF
        before = self.plan._settings_store.snapshot()
        reply, = self._send(16016, {"id": 5030601, "up": 1095})
        self.assertEqual(self.codec.decode("p16_pb.sc_16017", reply.body), {"result": 2})
        reply, = self._send(16016, {"id": 5030601, "up": 1053})
        self.assertEqual(self.codec.decode("p16_pb.sc_16017", reply.body), {"result": 0})
        self.assertEqual(self.plan._settings_store.snapshot(), before)

    def test_repeated_provider_conflict_or_absence_returns_result_two(self):
        records = [record for record in self.plan._seed["records"]
                   if record["command"] == 16015]
        records[-1]["values"]["draw_info_list"][1]["ssr_draw_times"] += 1
        before = self.plan._settings_store.snapshot()
        reply, = self._send(16016, {"id": 5030601, "up": 1095})
        self.assertEqual(self.codec.decode("p16_pb.sc_16017", reply.body), {"result": 2})
        self.assertEqual(self.plan._settings_store.snapshot(), before)

        self._make_plan(0)
        reply, = self._send(16016, {"id": 5030601, "up": 1095})
        self.assertEqual(self.codec.decode("p16_pb.sc_16017", reply.body), {"result": 2})
        self.assertEqual(self.connection.state, "initialized")
        self.assertEqual(self.plan._seed, self.seed_before)

    def test_up_request_and_response_codec_failures_are_strict_and_do_not_commit(self):
        before_settings = self.plan._settings_store.snapshot()
        before_request = self.connection._last_request_index
        before_server = self.connection._next_server_index
        malformed = ClientFrame(16016, before_request + 1,
                                self.connection._highest_server_index, b"\x80", 8)
        with self.assertRaises(InitializationError):
            self.connection.handle(malformed)
        self.assertEqual(self.connection._last_request_index, before_request)
        self.assertEqual(self.connection._next_server_index, before_server)

        self._make_plan(_DUPLICATE_PROVIDER_COUNT)
        before_settings = self.plan._settings_store.snapshot()
        before_request = self.connection._last_request_index
        before_server = self.connection._next_server_index
        valid = self._frame(16016, {"id": 5030601, "up": 1095})
        original_encode = self.plan._codec.encode

        def fail_reply(message, values):
            if message == "p16_pb.sc_16017":
                raise CodecError("synthetic response failure")
            return original_encode(message, values)

        with patch.object(self.plan._codec, "encode", side_effect=fail_reply):
            with self.assertRaisesRegex(InitializationError, "owned-rpc-response-invalid"):
                self.connection.handle(valid)
        self.assertEqual(self.plan._settings_store.snapshot(), before_settings)
        self.assertEqual(self.connection._last_request_index, before_request)
        self.assertEqual(self.connection._next_server_index, before_server)

    def test_settings_read_and_write_faults_remain_strict_without_success_side_effects(self):
        before_settings = self.plan._settings_store.snapshot()
        before_request = self.connection._last_request_index
        before_server = self.connection._next_server_index
        read_fault = InitializationError("settings-store-io-error")
        with patch.object(self.plan, "_provider_values", side_effect=read_fault):
            with self.assertRaisesRegex(InitializationError, "settings-store-io-error"):
                self._send(16016, {"id": 5030601, "up": 1095})
        self.assertEqual(self.plan._settings_store.snapshot(), before_settings)
        self.assertEqual(self.connection._last_request_index, before_request)
        self.assertEqual(self.connection._next_server_index, before_server)

        self._make_plan(_DUPLICATE_PROVIDER_COUNT)
        before_settings = self.plan._settings_store.snapshot()
        before_request = self.connection._last_request_index
        before_server = self.connection._next_server_index
        before_ack = self.connection._last_ack
        before_events = list(self.connection.events)
        write_fault = InitializationError("settings-store-io-error")
        with patch.object(self.plan, "_save_setting", side_effect=write_fault):
            with self.assertRaisesRegex(InitializationError, "settings-store-io-error"):
                self.connection.handle(self._frame(16020, {"pool_id": 5030601}))
        self.assertEqual(self.plan._settings_store.snapshot(), before_settings)
        self.assertEqual(self.connection._last_request_index, before_request)
        self.assertEqual(self.connection._next_server_index, before_server)
        self.assertEqual(self.connection._last_ack, before_ack)
        self.assertFalse(any(event.code == "draw_new_tag_cleared"
                             for event in self.connection.events[len(before_events):]))

    def test_up_transaction_reopens_from_atomic_store_without_mutating_seed(self):
        seed_before = deepcopy(self.plan._seed)
        reply, = self._send(16016, {"id": 5030601, "up": 1095})
        self.assertEqual(self.codec.decode("p16_pb.sc_16017", reply.body), {"result": 0})
        committed = self.plan._settings_store.snapshot()
        self.assertEqual(committed["revision"], 1)
        self.assertEqual(self.plan._seed, seed_before)
        persisted = self.settings_path.read_bytes()

        self.plan._settings_store.close()
        self.plan._settings_store = None
        self._settings_store(self.plan, self.settings_path)
        self.plan._role_replay_checkpoint = ReplayCheckpoint()
        self.assertEqual(self.settings_path.read_bytes(), persisted)
        provider = self._provider()
        for repeated in self._providers():
            self.assertEqual(repeated, provider)
        first = next(row for row in provider["draw_info_list"] if row["id"] == 5030601)
        self.assertEqual((first["up"], first["up_times"]), (1095, 2))
        self.assertEqual(self.plan._seed, seed_before)

    def test_hidden_new_push_clears_once_without_reply_or_sequence_advance(self):
        before_settings = self.plan._settings_store.snapshot()
        before_provider = deepcopy(self._provider())
        before_request = self.connection._last_request_index
        before_server = self.connection._next_server_index
        before_highest = self.connection._highest_server_index
        frame = self._frame(16020, {"pool_id": 5030601})
        self.assertEqual(self.connection.handle(frame), ())
        self.assertEqual(self.connection.state, "initialized")
        self.assertEqual(self.connection._last_request_index, before_request)
        self.assertEqual(self.connection._next_server_index, before_server)
        self.assertEqual(self.connection._highest_server_index, before_highest)
        self.assertEqual(self.connection._last_ack, before_highest)
        after_settings = self.plan._settings_store.snapshot()
        self.assertEqual(after_settings["revision"], before_settings["revision"] + 1)
        self.assertEqual(after_settings["role_transactions"][-1], {
            "kind": "draw_new_tag_read", "target_id": 5030601, "items": [],
            "timestamp": self.plan._now(), "request": {},
        })
        after_provider = self._provider()
        for old, new in zip(before_provider["draw_info_list"],
                            after_provider["draw_info_list"], strict=True):
            if old["id"] == 5030601:
                self.assertEqual(new["is_new"], 0)
                for field in ("up", "up_times", "ssr_draw_times"):
                    self.assertEqual(new[field], old[field])
            else:
                self.assertEqual(new, old)
        self.assertEqual(self.plan._seed, self.seed_before)
        self.assertEqual(self.connection.events[-1].code, "draw_new_tag_cleared")

        persisted = self.settings_path.read_bytes()
        self.plan._settings_store.close()
        self.plan._settings_store = None
        self._settings_store(self.plan, self.settings_path)
        self.plan._role_replay_checkpoint = ReplayCheckpoint()
        self.assertEqual(self.settings_path.read_bytes(), persisted)
        self.assertEqual(next(row for row in self._provider()["draw_info_list"]
                              if row["id"] == 5030601)["is_new"], 0)
        for provider in self._providers():
            self.assertEqual(provider, self._provider())

    def test_hidden_new_duplicate_unknown_and_flag_zero_are_no_write_pushes(self):
        self.assertEqual(self.connection.handle(self._frame(
            16020, {"pool_id": 5030601},
        )), ())
        before = self.plan._settings_store.snapshot()
        old_index = self.connection._last_request_index
        old_server = self.connection._next_server_index
        self.assertEqual(self.connection.handle(self._frame(
            16020, {"pool_id": 5030601},
        )), ())
        self.assertEqual(self.plan._settings_store.snapshot(), before)
        self.assertEqual(self.connection._last_request_index, old_index)
        self.assertEqual(self.connection._next_server_index, old_server)
        self.assertEqual(self.connection.events[-1].code, "draw_new_tag_unchanged")

        for pool_id, expected_event in ((5030601, "draw_new_tag_unchanged"),
                                        (99999999, "draw_new_tag_unavailable")):
            before = self.plan._settings_store.snapshot()
            old_index = self.connection._last_request_index
            old_server = self.connection._next_server_index
            frame = self._frame(16020, {"pool_id": pool_id})
            self.assertEqual(self.connection.handle(frame), ())
            self.assertEqual(self.plan._settings_store.snapshot(), before)
            self.assertEqual(self.connection._last_request_index, old_index)
            self.assertEqual(self.connection._next_server_index, old_server)
            self.assertEqual(self.connection.events[-1].code, expected_event)

    def test_hidden_new_unknown_pool_keeps_heartbeat_usable_and_updates_only_ack(self):
        old_request = self.connection._last_request_index
        old_next = self.connection._next_server_index
        old_ack = self.connection._last_ack
        before = self.plan._settings_store.snapshot()
        ack = min(self.connection._highest_server_index, old_ack + 1)
        self.assertGreaterEqual(ack, old_ack)
        self.assertEqual(self.connection.handle(self._frame(
            16020, {"pool_id": 99999999}, server_index=ack,
        )), ())
        self.assertEqual(self.connection._last_ack, ack)
        self.assertEqual(self.connection._last_request_index, old_request)
        self.assertEqual(self.connection._next_server_index, old_next)
        self.assertEqual(self.plan._settings_store.snapshot(), before)
        heartbeat = ClientFrame(
            10050, 0, ack, self.codec.encode("p10_pb.cs_10050", {"need_request": 1}), 8,
        )
        reply, = self.connection.handle(heartbeat)
        self.assertEqual((reply.command, reply.index, reply.server_index),
                         (10051, 0, old_next))
        self.assertEqual(self.connection.state, "initialized")

    def test_hidden_new_rejects_bad_ack_index_and_malformed_payload_strictly(self):
        before = self.plan._settings_store.snapshot()
        frame = self._frame(16020, {"pool_id": 5030601},
                            server_index=self.connection._highest_server_index + 1)
        with self.assertRaises(InitializationError):
            self.connection.handle(frame)
        self.assertEqual(self.plan._settings_store.snapshot(), before)

        self._make_plan(_DUPLICATE_PROVIDER_COUNT)
        wrong_index = ClientFrame(
            16020, 1, self.connection._highest_server_index,
            self.codec.encode("p16_pb.cs_16020", {"pool_id": 5030601}), 8,
        )
        with self.assertRaises(InitializationError):
            self.connection.handle(wrong_index)
        self.assertEqual(self.plan._settings_store.snapshot()["revision"], 0)

        self._make_plan(_DUPLICATE_PROVIDER_COUNT)
        malformed = ClientFrame(16020, 0, self.connection._highest_server_index, b"\x80", 8)
        with self.assertRaises(InitializationError):
            self.connection.handle(malformed)
        self.assertEqual(self.plan._settings_store.snapshot()["revision"], 0)

    def test_hidden_new_cas_conflict_and_ledger_limit_are_empty_reply_business_events(self):
        before = self.plan._settings_store.snapshot()
        conflict = InitializationError("settings-store-role-revision-conflict")
        with patch.object(self.plan, "_save_setting", side_effect=conflict):
            self.assertEqual(self.connection.handle(self._frame(
                16020, {"pool_id": 5030601},
            )), ())
        self.assertEqual(self.plan._settings_store.snapshot(), before)
        self.assertEqual(self.connection.events[-1].code, "draw_new_tag_conflict")

        self._make_plan(_DUPLICATE_PROVIDER_COUNT)
        ledger_limit = InitializationError("settings-store-role-ledger-limit")
        with patch.object(self.plan, "_save_setting", side_effect=ledger_limit):
            self.assertEqual(self.connection.handle(self._frame(
                16020, {"pool_id": 5030601},
            )), ())
        self.assertEqual(self.plan._settings_store.snapshot()["revision"], 0)
        self.assertEqual(self.connection.events[-1].code, "draw_new_tag_ledger_limit")


if __name__ == "__main__":
    unittest.main()
