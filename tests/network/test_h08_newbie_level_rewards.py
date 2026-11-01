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

from test_h07_role_collection_rpc import _FakeBaseConnection, _SCHEMA_PATH
from test_h07_task_reward_rpc import _TaskRewardPlan, _values as _task_values
from test_h07_task_reward_rpc import _NOW
from tools.research.current_config_tables import plain, read_constant_return
from v5_server.business import h07_gear_rpc, h08_item_grants
from v5_server.business import h08_newbie_level_reward_rules as rules
from v5_server.business import h08_newbie_level_rewards as newbie_rewards
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import OwnAccountConnection, OwnAccountPlan
from v5_server.business.h07_settings_store import SettingsStore
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame


_SOURCE_DIR = ROOT / "qa" / "h08-contract-exhaustion-20261029" / "economy-claims" / "research-assets"
_SOURCE_FILES = {
    name: _SOURCE_DIR / name
    for name in rules.SOURCE_SHA256
}
_UINT32_MAX = 0xFFFFFFFF
_UINT64_MAX = 0xFFFFFFFFFFFFFFFF


def _fixture(*, now: int = _NOW, user_level: int = 60,
             is_completed: int = 0, trigger_time: int | None = None,
             received=(), include_nested: bool = True):
    values = _task_values()
    own = values[14009]
    own["piece_list"] = []
    values[12009] = {"user_level": user_level}
    values[59001] = {
        "is_completed": is_completed,
        "trigger_time": now - 100 if trigger_time is None else trigger_time,
        "unrelated_marker": 404,
    }
    if include_nested:
        values[59001]["newbie_level_reward"] = {
            "received_level_list": list(received),
            "unrelated_nested_marker": 505,
        }
    values[15009] = {"currency_list": [
        {"id": 1, "num": 10}, {"id": 2, "num": 10},
    ]}
    values[17009] = {"material_list": [
        {"id": 40202, "num": 3},
    ]}
    values[46011] = {"servant_list": [{
        "uid": 7001, "id": 2540999, "stage": 1, "is_locked": 0,
    }]}
    values[10503] = {"timestamp": now - 100,
                     "next_weekly_refresh_time": now + 100_000}
    return values


def _normalize_request_message(message: str, payload: dict):
    return f"p{message // 1000}_pb.cs_{message}", payload


class _NewbiePlan(_TaskRewardPlan):
    def __init__(self, path: Path, codec: Codec, values: dict):
        bootstrap_path = path.with_name(path.stem + "-task-bootstrap" + path.suffix)
        super().__init__(bootstrap_path, codec, values)
        self._settings_store.close()
        bootstrap_path.unlink(missing_ok=True)

        allowed = deepcopy(self._settings_store._allowed_role_targets)
        allowed.update(h07_gear_rpc.allowed_targets(values))
        allowed.update(newbie_rewards.allowed_targets(values))
        self._settings_store = SettingsStore(
            path,
            binding=self._settings_binding,
            allowed_skins={},
            allowed_scenes=set(),
            allowed_bgm=set(),
            allowed_role_targets=allowed,
            allowed_stories=set(),
            allowed_role_item_ids={1, 2, 40202},
            enable_daily_sign=True,
            allowed_daily_sign_reward_ids=set(),
            enable_continuous_rewards=True,
            allowed_seven_day_reward_ids=set(),
            allowed_month_card_reward_ids=set(),
            enable_role_transactions=True,
        )
        self._now_value = _NOW
        self._base_balances = {2: 10, 40202: 3}
        self._base_sources = {2: 15009, 40202: 17009}
        self._role_transactions_enabled = True
        self._role_projection = OwnAccountPlan._role_projection.__get__(self)
        self._role_replay_values = OwnAccountPlan._role_replay_values.__get__(self)


class _NewbieRpcHarness:
    def __init__(self, path: Path, codec: Codec, values: dict | None = None):
        self.plan = _NewbiePlan(
            path, codec, _fixture() if values is None else values,
        )
        self.connection = OwnAccountConnection(
            self.plan, _FakeBaseConnection(), "game",
        )
        self.connection._state = "initialized"

    def request(self, command: int, payload: dict):
        message, payload = _normalize_request_message(command, payload)
        body = self.plan._codec.encode(message, payload)
        frame = ClientFrame(
            command,
            self.connection._last_request_index + 1,
            self.connection._highest_server_index,
            body,
            8,
        )
        return frame, self.connection._handle_extension_rpc(frame)

    def request_level(self, level: int):
        return self.request(59004, {"level": level})


class H08NewbieLevelRewardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema_bytes = _SCHEMA_PATH.read_bytes()
        cls.codec = Codec(cls.schema_bytes, SCHEMA_SHA256)

    def _harness(self, temporary, values=None):
        harness = _NewbieRpcHarness(
            Path(temporary.name) / "newbie-level-settings.json",
            self.codec,
            values,
        )
        self.addCleanup(harness.plan._settings_store.close)
        return harness

    def _decode(self, message: str, frame):
        return self.codec.decode(message, frame.body)

    def _assert_atomic_rejection(self, values, level: int, *, now: int = _NOW):
        transaction = newbie_rewards.make_transaction(59004, {"level": level}, now)
        if transaction is None:
            transaction = {
                "kind": "newbie_level_reward",
                "target_id": level,
                "items": [],
                "timestamp": now,
                "request": {"level": level, "servant_uids": []},
            }
        own = values[14009]
        balances, sources = {2: 10, 40202: 3}, {2: 15009, 40202: 17009}
        before_values = deepcopy(values)
        before_own = deepcopy(own)
        before_balances, before_sources = deepcopy(balances), deepcopy(sources)
        projector = newbie_rewards.Projector(values)
        before_provider = deepcopy(projector._provider)
        with self.assertRaises(ValueError):
            projector.apply(transaction, own, values, balances, sources)
        self.assertEqual(values, before_values)
        self.assertEqual(own, before_own)
        self.assertEqual(balances, before_balances)
        self.assertEqual(sources, before_sources)
        self.assertEqual(projector._provider, before_provider)
        self.assertFalse(projector._touched)

    def test_pinned_sources_config_schema_and_59004_wire_caller(self):
        self.assertEqual(
            hashlib.sha256(self.schema_bytes).hexdigest(), rules.SCHEMA_SHA256,
        )
        self.assertEqual(SCHEMA_SHA256, rules.SCHEMA_SHA256)
        manifest = json.loads((_SOURCE_DIR / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["source_sha256"], rules.BUNDLE_SHA256)
        for source_name, path in _SOURCE_FILES.items():
            with self.subTest(source=source_name):
                self.assertEqual(
                    hashlib.sha256(path.read_bytes()).hexdigest(),
                    rules.SOURCE_SHA256[source_name],
                )

        game_setting = plain(read_constant_return(
            "GameSetting", _SOURCE_FILES["GameSetting.lua.bytes"].read_bytes(),
        ))
        self.assertEqual(game_setting["levelup_reward"]["value"], [
            [20, [11084, 12]], [30, [11084, 18]], [40, [11084, 30]],
            [50, [11084, 90]], [60, [2540999, 1]],
        ])
        self.assertEqual(game_setting["newbie_time_limit"]["value"], [60])
        self.assertEqual(rules.NEWBIE_WINDOW_SECONDS, 60 * 24 * 60 * 60)
        self.assertEqual(set(rules.REWARD_ROWS), {20, 30, 40, 50, 60})
        for level, (item_id, amount) in rules.REWARD_ROWS.items():
            item = h08_item_grants.ITEM_RULES[item_id]
            with self.subTest(level=level):
                if level < 60:
                    self.assertEqual((item["type"], item["hero_id"]), (3, 1084))
                else:
                    self.assertEqual((item["type"], item["servant_id"]), (9, 2540999))
                self.assertGreater(amount, 0)

        action = json.loads(
            _SOURCE_FILES["ActivityNewbieAction.lua.traces.json"].read_text(encoding="utf-8"),
        )
        action_sender = {row["pc"]: row for row in action[7]["instructions"]}
        self.assertEqual(action_sender[4]["number"], 59004)
        self.assertEqual(action_sender[6]["literal"], "level")
        self.assertEqual(action_sender[7]["number"], 59005)

        data = json.loads(
            _SOURCE_FILES["ActivityNewbieData.lua.traces.json"].read_text(encoding="utf-8"),
        )
        all_finished = {row["pc"]: row for row in data[4]["instructions"]}
        self.assertEqual(all_finished[0]["literal"], "isCompleted_")
        self.assertEqual((all_finished[2]["opcode"], all_finished[3]["opcode"]),
                         ("ISLT", "JMP"))
        self.assertEqual((all_finished[4]["opcode"], all_finished[4]["c"]),
                         ("KPRI", 1))
        self.assertEqual((all_finished[6]["opcode"], all_finished[6]["c"]),
                         ("KPRI", 2))
        window_check = {row["pc"]: row for row in data[5]["instructions"]}
        self.assertEqual(window_check[0]["literal"], "trigger_time")
        self.assertEqual(window_check[4]["literal"], "newbie_time_limit")
        self.assertEqual(window_check[7]["opcode"], "MULVN")
        self.assertEqual((window_check[14]["number"], window_check[15]["opcode"]),
                         (2, "CALL"))
        self.assertEqual(window_check[20]["literal"], "GetServerTime")
        self.assertEqual(window_check[24]["opcode"], "ISLT")

        time_mgr = json.loads(
            _SOURCE_FILES["TimeMgr.lua.traces.json"].read_text(encoding="utf-8"),
        )
        time_rows = {row["pc"]: row for row in time_mgr[32]["instructions"]}
        self.assertEqual(time_rows[11]["number"], 24)
        self.assertEqual((time_rows[19]["number"], time_rows[24]["number"]),
                         (60, 60))

        request_message, request_payload = "p59_pb.cs_59004", {"level": 20}
        self.assertEqual(self.codec.decode(
            request_message, self.codec.encode(request_message, request_payload),
        ), request_payload)
        response_message = "p59_pb.sc_59005"
        response_payload = {"result": 0, "reward_list": [{"id": 11084, "num": 12}]}
        self.assertEqual(self.codec.decode(
            response_message, self.codec.encode(response_message, response_payload),
        ), response_payload)
        self.assertEqual(newbie_rewards.RPC_SPECS[59004][3:], ({"level"}, set()))

    def test_all_five_rows_grant_via_standard_item_router_and_preserve_provider_fields(self):
        values = _fixture()
        before_provider = deepcopy(values[59001])
        before_own = deepcopy(values[14009])
        balances, sources = {2: 10, 40202: 3}, {2: 15009, 40202: 17009}
        initial_balances, initial_sources = deepcopy(balances), deepcopy(sources)
        projector = newbie_rewards.Projector(values)

        for level in (20, 30, 40, 50, 60):
            with self.subTest(level=level):
                if level == 60:
                    transaction = newbie_rewards._make_transaction(
                        59004, {"level": level}, _NOW, [7002],
                    )
                else:
                    transaction = newbie_rewards.make_transaction(
                        59004, {"level": level}, _NOW,
                    )
                rewards = projector.apply(
                    transaction, values[14009], values, balances, sources,
                )
                item_id, amount = rules.REWARD_ROWS[level]
                self.assertEqual(rewards, [{"id": item_id, "num": amount}])
                self.assertEqual(projector._response, {
                    "result": 0, "reward_list": [{"id": item_id, "num": amount}],
                })
                self.assertTrue(newbie_rewards.validate_response(
                    59004, {"level": level}, projector._response,
                ))

        projected_values = projector.render_into({59001: deepcopy(before_provider)})
        self.assertEqual(projected_values[59001]["unrelated_marker"], 404)
        self.assertEqual(projected_values[59001]["newbie_level_reward"], {
            "received_level_list": [20, 30, 40, 50, 60],
            "unrelated_nested_marker": 505,
        })
        self.assertEqual(values[59001], before_provider)
        self.assertEqual(values[14009]["piece_list"], [{"id": 1084, "num": 150}])
        self.assertEqual(values[14009]["hero_info_list"], before_own["hero_info_list"])
        self.assertEqual(projector._provider_updates[46011]["servant_list"][-1], {
            "uid": 7002, "id": 2540999, "stage": 1, "is_locked": 0,
        })
        self.assertEqual(projector._notifications[-1], (
            17023, "p17_pb.sc_17023",
            {"weapon_list": [{"uid": 7002, "item": {"id": 2540999, "num": 1}}]},
        ))
        self.assertEqual(balances, initial_balances)
        self.assertEqual(sources, initial_sources)

    def test_eligibility_window_boundaries_completion_level_and_duplicate_are_atomic(self):
        for completed in (0, 1):
            values = _fixture(is_completed=completed)
            transaction = newbie_rewards.make_transaction(59004, {"level": 20}, _NOW)
            reward_list = newbie_rewards.Projector(values).apply(
                transaction, values[14009], values, {2: 10}, {2: 15009},
            )
            self.assertEqual(reward_list, [{"id": 11084, "num": 12}])

        at_trigger = _fixture(trigger_time=_NOW)
        self.assertEqual(newbie_rewards.Projector(at_trigger).preview(
            newbie_rewards.make_transaction(59004, {"level": 20}, _NOW),
            at_trigger[14009], at_trigger,
        )[0]._response["reward_list"], [{"id": 11084, "num": 12}])

        trigger = _NOW - rules.NEWBIE_WINDOW_SECONDS
        edge_now = trigger + rules.NEWBIE_WINDOW_SECONDS - 1
        edge_values = _fixture(now=edge_now, trigger_time=trigger)
        self.assertEqual(
            newbie_rewards.Projector(edge_values).preview(
                newbie_rewards.make_transaction(59004, {"level": 20}, edge_now),
                edge_values[14009], edge_values,
            )[0]._response["reward_list"],
            [{"id": 11084, "num": 12}],
        )

        deadline = trigger + rules.NEWBIE_WINDOW_SECONDS
        boundary_values = _fixture(now=deadline, trigger_time=trigger)
        self._assert_atomic_rejection(boundary_values, 20, now=deadline)
        for label, values in (
            ("future trigger", _fixture(trigger_time=_NOW + 1)),
            ("zero trigger", _fixture(trigger_time=0)),
            ("incomplete", _fixture(is_completed=2)),
            ("low level", _fixture(user_level=19)),
            ("already received", _fixture(received=(20,))),
        ):
            with self.subTest(gate=label):
                self._assert_atomic_rejection(values, 20)

        unknown = newbie_rewards.make_transaction(59004, {"level": 61}, _NOW)
        self.assertIsNone(unknown)

    def test_static_cap_is_independent_of_eligibility_and_empty_repeated_is_legal(self):
        for values in (
            _fixture(is_completed=2, received=(20,)),
            _fixture(trigger_time=0, include_nested=False),
            _fixture(include_nested=False),
        ):
            self.assertEqual(
                newbie_rewards.allowed_targets(values)["newbie_level_reward"],
                set(rules.SUPPORTED_LEVELS),
            )
        for provider in (
            None,
            {"is_completed": 0, "newbie_level_reward": None},
            {"is_completed": True},
            {"is_completed": 0, "newbie_level_reward": {"received_level_list": [True]}},
        ):
            targets = newbie_rewards.allowed_targets({59001: provider})
            self.assertEqual(targets["newbie_level_reward"], set())

    def test_fragment_overflow_and_servant_uid_collision_fail_without_partial_changes(self):
        overflow = _fixture()
        overflow[14009]["piece_list"] = [{"id": 1084, "num": _UINT32_MAX - 5}]
        self._assert_atomic_rejection(overflow, 20)

        collision = _fixture()
        collision[46011]["servant_list"].append({
            "uid": 7002, "id": 2540999, "stage": 1, "is_locked": 0,
        })
        transaction = newbie_rewards._make_transaction(
            59004, {"level": 60}, _NOW, [7002],
        )
        own = collision[14009]
        before_values, before_own = deepcopy(collision), deepcopy(own)
        projector = newbie_rewards.Projector(collision)
        with self.assertRaisesRegex(ValueError, "servant-uid-collision"):
            projector.apply(transaction, own, collision, {2: 10}, {2: 15009})
        self.assertEqual(collision, before_values)
        self.assertEqual(own, before_own)
        self.assertFalse(projector._touched)

    def test_real_rpc_all_rows_empty_repeated_baseline_cold_lock_and_uid_nonreuse(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _fixture(include_nested=False)
        harness = self._harness(temporary, values)
        seed_before = deepcopy(harness.plan._seed)
        allowed = harness.plan._settings_store._allowed_role_targets
        self.assertEqual(allowed["newbie_level_reward"], set(rules.SUPPORTED_LEVELS))

        for level in (20, 30, 40, 50, 60):
            _request, frames = harness.request_level(level)
            self.assertEqual([frame.command for frame in frames], [17023, 59005])
            push = self._decode("p17_pb.sc_17023", frames[0])
            item_id, amount = rules.REWARD_ROWS[level]
            if level == 60:
                self.assertEqual(push, {
                    "weapon_list": [{"uid": 7002, "item": {"id": 2540999, "num": 1}}],
                })
            else:
                expected_count = sum(rules.REWARD_ROWS[row][1]
                                     for row in (20, 30, 40, 50)
                                     if row <= level)
                self.assertEqual(push, {
                    "normal_items": [{"id": item_id, "num": expected_count}],
                })
            self.assertEqual(self._decode("p59_pb.sc_59005", frames[-1]), {
                "result": 0, "reward_list": [{"id": item_id, "num": amount}],
            })

        self.assertEqual(harness.plan._seed, seed_before)
        settings = harness.plan._settings_store.snapshot()
        self.assertEqual(settings["revision"], 5)
        self.assertEqual(settings["role_transactions"][-1], {
            "kind": "newbie_level_reward", "target_id": 60, "items": [],
            "timestamp": _NOW,
            "request": {"level": 60, "servant_uids": [7002]},
        })
        state_path = harness.plan._settings_store._path
        committed_bytes = state_path.read_bytes()
        overlays = {}
        own, balances, sources, rewards = harness.plan._role_projection(
            _NOW, settings, harness.plan._base_balances,
            harness.plan._base_sources, provider_overlays=overlays,
            provider_commands={59001, 46011},
        )
        self.assertEqual(overlays[59001]["newbie_level_reward"]["received_level_list"],
                         [20, 30, 40, 50, 60])
        self.assertEqual([row["uid"] for row in overlays[46011]["servant_list"]],
                         [7001, 7002])
        self.assertEqual(own["piece_list"], [{"id": 1084, "num": 150}])
        self.assertEqual(balances, harness.plan._base_balances)
        self.assertEqual(sources, harness.plan._base_sources)
        self.assertEqual(rewards, [
            [{"id": 11084, "num": 12}], [{"id": 11084, "num": 18}],
            [{"id": 11084, "num": 30}], [{"id": 11084, "num": 90}],
            [{"id": 2540999, "num": 1}],
        ])

        harness.plan._settings_store.close()
        reopened = self._harness(temporary, values)
        cold_settings = reopened.plan._settings_store.snapshot()
        self.assertEqual(state_path.read_bytes(), committed_bytes)
        self.assertEqual(cold_settings, settings)
        self.assertEqual(h07_gear_rpc.next_instance_ids(
            reopened.plan, cold_settings, 1, "servant",
        ), [7003])

        _request, lock_frames = reopened.request(46014, {"uid": 7002, "is_lock": 1})
        self.assertEqual([frame.command for frame in lock_frames], [46015])
        self.assertEqual(self._decode("p46_pb.sc_46015", lock_frames[-1]), {"result": 0})
        cold_settings = reopened.plan._settings_store.snapshot()
        self.assertEqual(cold_settings["revision"], 6)
        overlays = {}
        reopened.plan._role_projection(
            _NOW, cold_settings, reopened.plan._base_balances,
            reopened.plan._base_sources, provider_overlays=overlays,
            provider_commands={59001, 46011},
        )
        self.assertEqual(
            next(row for row in overlays[46011]["servant_list"] if row["uid"] == 7002)["is_locked"],
            1,
        )
        self.assertEqual(h07_gear_rpc.next_instance_ids(
            reopened.plan, cold_settings, 1, "servant",
        ), [7003])
        self.assertEqual(values[59001], {"is_completed": 0, "trigger_time": _NOW - 100,
                                         "unrelated_marker": 404})

    def test_rpc_business_gates_and_unknown_level_return_result_two_without_writes(self):
        cases = (
            ("expired", _fixture(now=_NOW,
                                  trigger_time=_NOW - rules.NEWBIE_WINDOW_SECONDS), 20),
            ("future", _fixture(trigger_time=_NOW + 1), 20),
            ("not graduated", _fixture(is_completed=2), 20),
            ("low level", _fixture(user_level=19), 20),
            ("duplicate", _fixture(received=(20,)), 20),
            ("unknown", _fixture(), 61),
        )
        for name, values, level in cases:
            with self.subTest(gate=name):
                temporary = tempfile.TemporaryDirectory()
                self.addCleanup(temporary.cleanup)
                harness = self._harness(temporary, values)
                state_before = harness.plan._settings_store.snapshot()
                path = harness.plan._settings_store._path
                bytes_before = path.read_bytes()
                own_before, seed_before = deepcopy(values[14009]), deepcopy(harness.plan._seed)
                _request, frames = harness.request_level(level)
                self.assertEqual([frame.command for frame in frames], [59005])
                response = self._decode("p59_pb.sc_59005", frames[-1])
                self.assertEqual(response.get("result"), 2)
                self.assertEqual(response.get("reward_list", []), [])
                self.assertEqual(harness.plan._settings_store.snapshot(), state_before)
                self.assertEqual(path.read_bytes(), bytes_before)
                self.assertEqual(values[14009], own_before)
                self.assertEqual(harness.plan._seed, seed_before)
                self.assertEqual(harness.connection._state, "initialized")


if __name__ == "__main__":
    unittest.main()
