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
    _SCHEMA_PATH,
    _values as _collection_values,
)
from v5_server.business import h07_passport as passport_rules
from v5_server.business import h07_role_transactions as role_transactions
from v5_server.business import h07_settings_store as settings_store
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import InitializationError, OwnAccountConnection
from v5_server.network.codec import Codec, CodecError
from v5_server.network.framing import ClientFrame


_NOW = 1_792_203_896
_START = 1_789_592_401
_END = 1_794_430_800


def _passport_values(*, xp=None, pay_level=201):
    values = _collection_values()
    currency = [{"id": 1, "num": 1980}]
    if xp is not None:
        currency.append({"id": 14, "num": xp})
    values.update({
        10503: {"timestamp": _NOW},
        15009: {"currency_list": currency},
        17009: {"material_list": [{"id": 20003, "num": 4}]},
        28001: {"assignment_list": []},
        34031: {
            "battlepass_list_id": 20033,
            "end_timestamp": _END,
            "is_start": 1,
            "next_refresh_timestamp": _END,
            "pay_level": pay_level,
            "start_timestamp": _START,
            "weekly_gain_exp": 0,
        },
    })
    return values


class _PassportPlan(_RoleCollectionPlan):
    def __init__(self, path, codec, values):
        super().__init__(path, codec, values)
        self._now_value = _NOW
        self._values = deepcopy(values)
        self._base_balances = {1: 1980, 20003: 4}
        self._base_sources = {1: 15009, 20003: 17009}
        for row in values.get(15009, {}).get("currency_list", []):
            if row.get("id") == passport_rules.XP_ITEM_ID:
                self._base_balances[passport_rules.XP_ITEM_ID] = row["num"]
                self._base_sources[passport_rules.XP_ITEM_ID] = 15009
                break
        self._items.extend([
            (10503, "p10_pb", "sc_10503"),
            (15009, "p15_pb", "sc_15009"),
            (17009, "p17_pb", "sc_17009"),
            (28001, "p28_pb", "sc_28001"),
            (34031, "p34_pb", "sc_34031"),
        ])
        self._seed = {
            "records": [
                {"command": command, "values": deepcopy(value)}
                for command, value in values.items()
            ]
        }
        self._settings_store.close()
        binding = {
            "session_config_sha256": "1" * 64,
            "seed_sha256": "2" * 64,
            "content_config_sha256": "3" * 64,
        }
        targets = role_transactions.allowed_role_targets(self._values[14009])
        targets.update(passport_rules.allowed_passport_targets(values))
        self._settings_store = settings_store.SettingsStore(
            path,
            binding=binding,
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

    def _provider_values(self, now):
        values = deepcopy(self._values)
        state = self._settings_store.snapshot()
        passport_rules.render_passport_overlay(values, state, now)
        return tuple(values[command] for command, _provider, _message in self._items)

    def _save_setting(self, kind, *values):
        try:
            if kind == "role_transaction":
                transaction, revision = values
                self._settings_store.commit_role_transaction(
                    transaction, expected_revision=revision,
                )
            elif kind == "role_transactions":
                transactions, revision = values
                self._settings_store.commit_role_transactions(
                    transactions, expected_revision=revision,
                )
            else:
                raise AssertionError(f"unexpected setting kind: {kind}")
        except settings_store.SettingsStoreError as error:
            raise InitializationError(error.code) from None


class H07PassportRpcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _harness(self, temporary, *, values=None):
        plan = _PassportPlan(
            Path(temporary.name) / "settings.json", self.codec,
            _passport_values() if values is None else values,
        )
        self.addCleanup(plan._settings_store.close)
        connection = OwnAccountConnection(plan, _FakeBaseConnection(), "game")
        connection._state = "initialized"
        return plan, connection

    def _request(self, plan, connection, command, index, server_index, values=None):
        message = f"p34_pb.cs_{command}"
        body = plan._codec.encode(message, {} if values is None else values)
        frame = ClientFrame(command, index, server_index, body, 8)
        return frame, connection._handle_extension_rpc(frame)

    def _decode(self, command, frame):
        return self.codec.decode(f"p34_pb.sc_{command}", frame.body)

    def test_status_query_returns_replayed_status_without_result_or_cas(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        plan, connection = self._harness(temporary)
        _request, frames = self._request(plan, connection, 34030, 1, 0)
        self.assertEqual([(row.command, row.index, row.server_index) for row in frames],
                         [(34031, 1, 1)])
        response = self._decode(34031, frames[0])
        self.assertEqual(response["battlepass_list_id"], 20033)
        self.assertNotIn("result", response)
        self.assertEqual(plan._settings_store.snapshot()["revision"], 0)

    def test_buy_level_and_paid_claim_return_absolute_items_and_replay(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        plan, connection = self._harness(temporary)
        _buy, buy_frames = self._request(
            plan, connection, 34036, 1, 0, {"num": 1},
        )
        self.assertEqual([frame.command for frame in buy_frames], [17023, 34037])
        self.assertEqual(self._decode(34037, buy_frames[-1]), {"result": 0})
        inventory = self.codec.decode("p17_pb.sc_17023", buy_frames[0].body)
        self.assertEqual(inventory["normal_items"], [
            {"id": 1, "num": 1830}, {"id": 14, "num": 1000},
        ])

        _claim, claim_frames = self._request(
            plan, connection, 34032, 2, buy_frames[-1].server_index,
            {"id": 33001, "is_pay": 1},
        )
        self.assertEqual([frame.command for frame in claim_frames], [17023, 34033])
        claim = self._decode(34033, claim_frames[-1])
        self.assertEqual(claim["result"], 0)
        self.assertEqual(claim["reward_list"], [
            {"id": 20003, "num": 2}, {"id": 1, "num": 1000},
        ])
        self.assertEqual(claim["receive_info"], [
            {"id": 33001, "is_pay": 0}, {"id": 33001, "is_pay": 1},
        ])

        state = plan._settings_store.snapshot()
        self.assertEqual(state["revision"], 2)
        self.assertEqual([row["kind"] for row in state["role_transactions"]], [
            "passport_level_buy", "passport_reward",
        ])
        _status_request, status_frames = self._request(
            plan, connection, 34030, 3, claim_frames[-1].server_index,
        )
        status = self._decode(34031, status_frames[-1])
        self.assertEqual(status["weekly_gain_exp"], 1000)
        self.assertEqual(status["receive_info"], claim["receive_info"])
        self.assertEqual(plan._settings_store.snapshot(), state)

    def test_duplicate_claim_returns_success_with_empty_reward_and_keeps_session(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        plan, connection = self._harness(temporary)
        _buy, buy_frames = self._request(
            plan, connection, 34036, 1, 0, {"num": 1},
        )
        _claim, claim_frames = self._request(
            plan, connection, 34032, 2, buy_frames[-1].server_index,
            {"id": 33001, "is_pay": 1},
        )
        before = plan._settings_store.snapshot()
        _repeat, repeat_frames = self._request(
            plan, connection, 34032, 3, claim_frames[-1].server_index,
            {"id": 33001, "is_pay": 1},
        )
        self.assertEqual([frame.command for frame in repeat_frames], [34033])
        repeat = self._decode(34033, repeat_frames[-1])
        self.assertEqual(repeat["result"], 0)
        self.assertEqual(repeat.get("reward_list", []), [])
        self.assertEqual(repeat["receive_info"], [
            {"id": 33001, "is_pay": 0}, {"id": 33001, "is_pay": 1},
        ])
        self.assertEqual(plan._settings_store.snapshot(), before)
        self.assertEqual((connection._last_request_index, connection._last_ack),
                         (3, repeat_frames[-1].server_index - 1))

    def test_bulk_claim_aggregates_paid_rewards_and_reopens_from_one_ledger_revision(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "settings.json"
        values = _passport_values(xp=3000)
        plan, connection = self._harness(temporary, values=values)

        _request, frames = self._request(plan, connection, 34034, 1, 0)
        self.assertEqual([frame.command for frame in frames], [17023, 34035])
        self.assertEqual([(frame.index, frame.server_index) for frame in frames],
                         [(0, 1), (1, 2)])
        inventory = self.codec.decode("p17_pb.sc_17023", frames[0].body)
        self.assertEqual(inventory["normal_items"], [
            {"id": 1, "num": 2980},
            {"id": 20003, "num": 6},
            {"id": 53014, "num": 660},
            {"id": 53193, "num": 5},
        ])
        response = self._decode(34035, frames[-1])
        self.assertEqual(response, {
            "result": 0,
            "receive_info": [
                {"id": 33001, "is_pay": 0}, {"id": 33001, "is_pay": 1},
                {"id": 33002, "is_pay": 0}, {"id": 33002, "is_pay": 1},
                {"id": 33003, "is_pay": 0}, {"id": 33003, "is_pay": 1},
            ],
            "reward_list": [
                {"id": 1, "num": 1000},
                {"id": 20003, "num": 2},
                {"id": 53014, "num": 660},
                {"id": 53193, "num": 5},
            ],
        })
        saved = plan._settings_store.snapshot()
        self.assertEqual(saved["revision"], 1)
        self.assertEqual(len(saved["role_transactions"]), 3)
        self.assertTrue(all(row["kind"] == "passport_reward"
                            for row in saved["role_transactions"]))

        plan._settings_store.close()
        reopened_targets = role_transactions.allowed_role_targets(plan._values[14009])
        reopened_targets.update(passport_rules.allowed_passport_targets(values))
        reopened_store = settings_store.SettingsStore(
            path,
            binding={
                "session_config_sha256": "1" * 64,
                "seed_sha256": "2" * 64,
                "content_config_sha256": "3" * 64,
            },
            allowed_skins={},
            allowed_scenes=set(),
            allowed_bgm=set(),
            allowed_role_targets=reopened_targets,
            allowed_role_item_ids={1},
            enable_daily_sign=True,
            allowed_daily_sign_reward_ids=set(),
            enable_continuous_rewards=True,
            allowed_seven_day_reward_ids=set(),
            allowed_month_card_reward_ids=set(),
            enable_role_transactions=True,
        )
        self.addCleanup(reopened_store.close)
        plan._settings_store = reopened_store
        replayed = deepcopy(values)
        passport_rules.render_passport_overlay(
            replayed, reopened_store.snapshot(), _NOW,
        )
        self.assertEqual(replayed[34031]["receive_info"], response["receive_info"])
        _day, _days, balances, sources = plan._daily_sign_snapshot(
            _NOW, reopened_store.snapshot(), include_role_transactions=False,
        )
        _own, projected, _projected_sources, _row_rewards = plan._role_projection(
            _NOW, reopened_store.snapshot(), balances, sources,
        )
        self.assertEqual({item_id: projected[item_id] for item_id in (1, 20003, 53014, 53193)},
                         {1: 2980, 20003: 6, 53014: 660, 53193: 5})

    def test_bulk_claim_at_level_seventy_saves_seventy_intents_in_one_revision(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        plan, connection = self._harness(
            temporary, values=_passport_values(xp=70_000),
        )
        _request, frames = self._request(plan, connection, 34034, 1, 0)
        self.assertEqual([frame.command for frame in frames], [17023, 34035])
        response = self._decode(34035, frames[-1])
        state = plan._settings_store.snapshot()
        self.assertEqual(state["revision"], 1)
        self.assertEqual(len(state["role_transactions"]), 70)
        self.assertEqual(len(response["receive_info"]), 140)
        self.assertEqual(response["receive_info"][0], {"id": 33001, "is_pay": 0})
        self.assertEqual(response["receive_info"][-1], {"id": 33070, "is_pay": 1})
        reward_ids = [row["id"] for row in response["reward_list"]]
        self.assertEqual(reward_ids, sorted(set(reward_ids)))

    def test_bulk_claim_uses_free_track_when_paid_entitlement_is_locked(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        plan, connection = self._harness(
            temporary, values=_passport_values(xp=2000, pay_level=0),
        )
        _request, frames = self._request(plan, connection, 34034, 1, 0)
        self.assertEqual([frame.command for frame in frames], [17023, 34035])
        response = self._decode(34035, frames[-1])
        self.assertEqual(response["receive_info"], [
            {"id": 33001, "is_pay": 0}, {"id": 33002, "is_pay": 0},
        ])
        self.assertEqual(response["reward_list"], [
            {"id": 20003, "num": 2}, {"id": 53014, "num": 80},
        ])
        self.assertEqual(plan._settings_store.snapshot()["revision"], 1)

    def test_bulk_claim_finishes_only_paid_track_after_free_claim(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        plan, connection = self._harness(
            temporary, values=_passport_values(xp=1000),
        )
        _free, free_frames = self._request(
            plan, connection, 34032, 1, 0, {"id": 33001, "is_pay": 0},
        )
        _bulk, frames = self._request(
            plan, connection, 34034, 2, free_frames[-1].server_index,
        )
        self.assertEqual([frame.command for frame in frames], [17023, 34035])
        response = self._decode(34035, frames[-1])
        self.assertEqual(response["receive_info"], [
            {"id": 33001, "is_pay": 0}, {"id": 33001, "is_pay": 1},
        ])
        self.assertEqual(response["reward_list"], [{"id": 1, "num": 1000}])
        state = plan._settings_store.snapshot()
        self.assertEqual(state["revision"], 2)
        self.assertEqual([row["items"] for row in state["role_transactions"]], [
            [], [{"id": 1, "num": 1}],
        ])

    def test_bulk_claim_with_no_reached_levels_returns_empty_without_write(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        plan, connection = self._harness(
            temporary, values=_passport_values(xp=999),
        )
        before = plan._settings_store.snapshot()
        _request, frames = self._request(plan, connection, 34034, 1, 0)
        self.assertEqual([frame.command for frame in frames], [34035])
        response = self._decode(34035, frames[-1])
        self.assertEqual(response["result"], 0)
        self.assertEqual(response.get("receive_info", []), [])
        self.assertEqual(response.get("reward_list", []), [])
        self.assertEqual(plan._settings_store.snapshot(), before)

    def test_bulk_duplicate_returns_full_receive_info_without_write(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        plan, connection = self._harness(
            temporary, values=_passport_values(xp=1000, pay_level=0),
        )
        _first, first_frames = self._request(plan, connection, 34034, 1, 0)
        before = plan._settings_store.snapshot()
        _repeat, repeat_frames = self._request(
            plan, connection, 34034, 2, first_frames[-1].server_index,
        )
        self.assertEqual([frame.command for frame in repeat_frames], [34035])
        response = self._decode(34035, repeat_frames[-1])
        self.assertEqual(response["result"], 0)
        self.assertEqual(response["receive_info"], [{"id": 33001, "is_pay": 0}])
        self.assertEqual(response.get("reward_list", []), [])
        self.assertEqual(plan._settings_store.snapshot(), before)

    def test_bulk_claim_rejects_expired_empty_passport_season(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _passport_values(xp=0)
        values[34031]["end_timestamp"] = _NOW - 1
        plan, connection = self._harness(temporary, values=values)
        before = plan._settings_store.snapshot()
        _request, frames = self._request(plan, connection, 34034, 1, 0)
        self.assertEqual([frame.command for frame in frames], [34035])
        self.assertEqual(self._decode(34035, frames[-1]), {"result": 2})
        self.assertEqual(plan._settings_store.snapshot(), before)
        self.assertEqual(connection._state, "initialized")

    def test_bulk_claim_overflow_and_provider_conflict_return_result_two_atomically(self):
        cases = (
            ("overflow", {20003: 0xFFFFFFFF - 1}, {20003: 17009}),
            ("provider-conflict", {20003: 0}, {20003: 15009}),
        )
        for label, balances, sources in cases:
            with self.subTest(label=label):
                temporary = tempfile.TemporaryDirectory()
                self.addCleanup(temporary.cleanup)
                plan, connection = self._harness(
                    temporary, values=_passport_values(xp=1000, pay_level=0),
                )
                plan._base_balances.update(balances)
                plan._base_sources.update(sources)
                before = plan._settings_store.snapshot()
                _request, frames = self._request(plan, connection, 34034, 1, 0)
                self.assertEqual([frame.command for frame in frames], [34035])
                self.assertEqual(self._decode(34035, frames[-1]), {"result": 2})
                self.assertEqual(plan._settings_store.snapshot(), before)
                self.assertEqual(connection._state, "initialized")

    def test_bulk_reward_aggregation_guards_u32_and_sorts_item_ids(self):
        self.assertEqual(passport_rules._aggregate_bulk_rewards([
            {"id": 53014, "num": 3}, {"id": 1, "num": 7},
            {"id": 53014, "num": 5},
        ]), [
            {"id": 1, "num": 7}, {"id": 53014, "num": 8},
        ])
        with self.assertRaisesRegex(ValueError, "bulk-reward-overflow"):
            passport_rules._aggregate_bulk_rewards([
                {"id": 1, "num": 0xFFFFFFFF}, {"id": 1, "num": 1},
            ])

    def test_bulk_claim_compare_and_swap_conflict_never_sends_inventory_push(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        plan, connection = self._harness(
            temporary, values=_passport_values(xp=1000),
        )
        original_save = plan._save_setting

        def inject_conflict(kind, *args):
            if plan._settings_store.snapshot()["revision"] == 0:
                plan._settings_store.commit_role_transaction({
                    "kind": "passport_reward", "target_id": 33001,
                    "items": [], "timestamp": _NOW,
                }, expected_revision=0)
            return original_save(kind, *args)

        plan._save_setting = inject_conflict
        _request, frames = self._request(plan, connection, 34034, 1, 0)
        self.assertEqual([frame.command for frame in frames], [34035])
        self.assertEqual(self._decode(34035, frames[-1]), {"result": 2})
        state = plan._settings_store.snapshot()
        self.assertEqual(state["revision"], 1)
        self.assertEqual(len(state["role_transactions"]), 1)
        self.assertEqual(state["role_transactions"][0]["items"], [])
        self.assertEqual(connection._state, "initialized")
        self.assertEqual(connection._last_request_index, 1)

    def test_bulk_claim_ledger_limit_never_writes_or_sends_inventory_push(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        plan, connection = self._harness(
            temporary, values=_passport_values(xp=1000),
        )
        before = plan._settings_store.snapshot()
        before["role_transactions"] = [{
            "kind": "unknown-test-marker", "target_id": 1, "items": [],
            "timestamp": _NOW,
        } for _ in range(1024)]
        original_snapshot = plan._settings_store.snapshot
        plan._settings_store.snapshot = lambda: deepcopy(before)
        _request, frames = self._request(plan, connection, 34034, 1, 0)
        self.assertEqual([frame.command for frame in frames], [34035])
        self.assertEqual(self._decode(34035, frames[-1]), {"result": 2})
        self.assertEqual(original_snapshot()["revision"], 0)
        self.assertEqual(connection._state, "initialized")

    def test_bulk_claim_response_encode_failure_sends_nothing_and_does_not_save(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        plan, connection = self._harness(
            temporary, values=_passport_values(xp=1000),
        )
        before = plan._settings_store.snapshot()
        original_encode = plan._codec.encode

        def fail_bulk_reply(message, values):
            if message == "p34_pb.sc_34035":
                raise CodecError("synthetic bulk response encode failure")
            return original_encode(message, values)

        with patch.object(plan._codec, "encode", side_effect=fail_bulk_reply):
            with self.assertRaises(InitializationError) as caught:
                self._request(plan, connection, 34034, 1, 0)
        self.assertEqual(caught.exception.code, "owned-rpc-response-invalid")
        self.assertEqual(plan._settings_store.snapshot(), before)
        self.assertEqual((connection._last_request_index,
                          connection._last_ack,
                          connection._highest_server_index,
                          connection._next_server_index), (0, 0, 0, 1))

    def test_passport_task_xp_accepts_types_seven_eight_and_explicit_season_nine(self):
        from v5_server.business import h07_task_rewards as task_rules

        projector = passport_rules.PassportProjector(_passport_values())
        transaction = {
            "kind": "task_reward", "target_id": 81006,
            "items": [], "timestamp": _NOW,
        }
        for task_type in (7, 8):
            with self.subTest(task_type=task_type), patch.dict(
                task_rules.TASK_RULES,
                {81006: (task_type, "fixture", ((14, 500),))},
            ):
                current = passport_rules.PassportProjector(_passport_values())
                current.observe_rewards(transaction, [{"id": 14, "num": 500}])
                self.assertEqual(current.xp_balance, 500)
        for task_id in (91001, 91002):
            with self.subTest(task_id=task_id):
                current = passport_rules.PassportProjector(_passport_values())
                current.observe_rewards(
                    {**transaction, "target_id": task_id},
                    [{"id": 14, "num": 5000}],
                )
                self.assertEqual(current.xp_balance, 5000)
        with patch.dict(task_rules.TASK_RULES,
                        {999999: (9, 1, ((14, 5000),), 0)}):
            with self.assertRaisesRegex(ValueError, "task-xp-derived-reward"):
                projector.observe_rewards(
                    {**transaction, "target_id": 999999},
                    [{"id": 14, "num": 5000}],
                )

    def test_business_rejections_return_result_two_without_committing_or_dropping_session(self):
        cases = (
            (34036, {"num": 0}, _passport_values(), 34037),
            (34036, {"num": 1}, _passport_values(), 34037, {1: 0}),
            (34032, {"id": 33001, "is_pay": 1}, _passport_values(xp=1000, pay_level=0), 34033, {14: 1000}),
            (34032, {"id": 999999, "is_pay": 0}, _passport_values(), 34033),
        )
        for case in cases:
            command, payload, values, response = case[:4]
            balance_override = case[4] if len(case) == 5 else None
            with self.subTest(command=command, payload=payload):
                temporary = tempfile.TemporaryDirectory()
                self.addCleanup(temporary.cleanup)
                plan, connection = self._harness(temporary, values=values)
                if balance_override is not None:
                    plan._base_balances.update(balance_override)
                before = plan._settings_store.snapshot()
                _request, frames = self._request(plan, connection, command, 1, 0, payload)
                self.assertEqual([frame.command for frame in frames], [response])
                self.assertEqual(self._decode(response, frames[-1]), {"result": 2})
                self.assertEqual(plan._settings_store.snapshot(), before)
                self.assertEqual((connection._last_request_index, connection._last_ack),
                                 (1, 0))

    def test_compare_and_swap_conflict_returns_result_two_and_preserves_open_session(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        plan, connection = self._harness(temporary)
        original_save = plan._save_setting

        def inject_conflict(kind, *args):
            if plan._settings_store.snapshot()["revision"] == 0:
                plan._settings_store.commit_role_transaction({
                    "kind": "passport_level_buy", "target_id": 1,
                    "items": [{"id": 14, "num": 1}], "timestamp": _NOW,
                }, expected_revision=0)
            return original_save(kind, *args)

        plan._save_setting = inject_conflict
        _request, frames = self._request(
            plan, connection, 34036, 1, 0, {"num": 1},
        )
        self.assertEqual([frame.command for frame in frames], [34037])
        self.assertEqual(self._decode(34037, frames[-1]), {"result": 2})
        self.assertEqual(plan._settings_store.snapshot()["revision"], 1)
        self.assertEqual([row["kind"] for row in plan._settings_store.snapshot()["role_transactions"]],
                         ["passport_level_buy"])
        self.assertEqual(connection._last_request_index, 1)


if __name__ == "__main__":
    unittest.main()
