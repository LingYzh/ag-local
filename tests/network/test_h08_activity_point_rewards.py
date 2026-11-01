from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = ROOT / "tests" / "network"
for path in (ROOT, NETWORK_TESTS):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from v5_server.business import h08_activity_point_rewards as activity_rewards
from v5_server.business import h08_activity_point_reward_rules as rules
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec


NOW = 1_798_000_000
SCHEMA = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
CFG_DIR = ROOT / "qa" / "h08-weekly-tiers-rewards-20261026" / "reward-research" / "asset-extract-tables"
ACTION_DIR = ROOT / "qa" / "h08-offline-completion-20261028" / "economy" / "bundle-history-assets"
WINDOW_DIR = ROOT / "qa" / "h08-contract-exhaustion-20261029" / "economy-claims" / "research-assets"


def _activity_row(*, start: int = 0, stop: int = 0, state: int = 1) -> dict:
    return {
        "activity_id": rules.ACTIVITY_ID,
        "start_time": start,
        "stop_time": stop,
        "state": state,
        "theme": 36,
        "template": 397,
        "sub_activity_id_list": [3639801, 3600401],
    }


def _values(*, point: int = 0, receipts: list[int] | None = None,
            activity_rows: list[dict] | None = None, start: int = 0,
            stop: int = 0, state: int = 1,
            currency1: int = 1000, currency2: int = 40000,
            material40103: int = 100, material79: int = 5) -> dict:
    activity_provider = {"activity_id": rules.ACTIVITY_ID, "point": point}
    if receipts is not None:
        activity_provider["reward_list"] = list(receipts)
    rows = [_activity_row(start=start, stop=stop, state=state)] if activity_rows is None else activity_rows
    return {
        60201: activity_provider,
        11001: {"activity_list": deepcopy(rows)},
        15009: {"currency_list": [
            {"id": 1, "num": currency1}, {"id": 2, "num": currency2},
        ]},
        17009: {"material_list": [
            {"id": 40103, "num": material40103}, {"id": 79, "num": material79},
        ]},
    }


def _wallet(values: dict) -> tuple[dict[int, int], dict[int, int]]:
    balances = {
        row["id"]: row["num"]
        for command, field in ((15009, "currency_list"), (17009, "material_list"))
        for row in values[command][field]
    }
    sources = {
        row["id"]: command
        for command, field in ((15009, "currency_list"), (17009, "material_list"))
        for row in values[command][field]
    }
    return balances, sources


def _rewards(ids: list[int]) -> list[dict[str, int]]:
    return [
        {"id": item_id, "num": amount}
        for reward_id in ids
        for item_id, amount in rules.REWARD_ROWS[reward_id]["reward_item_list"]
    ]


class ActivityPointRewardModelTests(unittest.TestCase):
    def test_static_source_hashes_and_all_ten_config_rows(self):
        from tools.research.current_config_tables import plain, read_constant_return

        expected_sources = (
            (CFG_DIR / "ActivityPointRewardCfg.lua.bytes", rules.ACTIVITY_POINT_REWARD_CFG_SHA256),
            (CFG_DIR / "ActivityPointRewardCfg.lua.traces.json", rules.ACTIVITY_POINT_REWARD_CFG_TRACE_SHA256),
            (ACTION_DIR / "ActivityAccumulativeData.lua.bytes", rules.ACTIVITY_ACCUMULATIVE_DATA_SHA256),
            (ACTION_DIR / "ActivityAccumulativeData.lua.traces.json", rules.ACTIVITY_ACCUMULATIVE_DATA_TRACE_SHA256),
            (ACTION_DIR / "ActivityAccumulativeAction.lua.bytes", rules.ACTIVITY_ACCUMULATIVE_ACTION_SHA256),
            (ACTION_DIR / "ActivityAccumulativeAction.lua.traces.json", rules.ACTIVITY_ACCUMULATIVE_ACTION_TRACE_SHA256),
            (WINDOW_DIR / "ActivityDataTemplate.lua.bytes", rules.ACTIVITY_DATA_TEMPLATE_SHA256),
            (WINDOW_DIR / "ActivityDataTemplate.lua.traces.json", rules.ACTIVITY_DATA_TEMPLATE_TRACE_SHA256),
            (SCHEMA, rules.SCHEMA_SHA256),
        )
        for path, digest in expected_sources:
            self.assertEqual(sha256(path.read_bytes()).hexdigest(), digest, path.name)

        table = plain(read_constant_return(
            "ActivityPointRewardCfg.lua",
            (CFG_DIR / "ActivityPointRewardCfg.lua.bytes").read_bytes(),
        ))
        actual = {
            int(key): row for key, row in table.items()
            if str(key).isdigit() and row.get("activity_id") == rules.ACTIVITY_ID
        }
        expected = {
            reward_id: {
                **{key: value for key, value in row.items() if key != "reward_item_list"},
                "reward_item_list": [list(item) for item in row["reward_item_list"]],
            }
            for reward_id, row in rules.REWARD_ROWS.items()
        }
        self.assertEqual(actual, expected)
        self.assertEqual(table["get_id_list_by_activity_id"][str(rules.ACTIVITY_ID)],
                         list(rules.REWARD_IDS))

        for relative in (
            "qa/h08-weekly-tiers-rewards-20261026/reward-research/asset-extract-tables/manifest.json",
            "qa/h08-offline-completion-20261028/economy/bundle-history-assets/manifest.json",
            "qa/h08-contract-exhaustion-20261029/economy-claims/research-assets/manifest.json",
        ):
            manifest = json.loads((ROOT / relative).read_text(encoding="utf-8"))
            self.assertEqual(manifest["source_sha256"], rules.BUNDLE_SHA256)

        data_trace = json.loads(
            (ACTION_DIR / "ActivityAccumulativeData.lua.traces.json").read_text(encoding="utf-8")
        )
        get_list = data_trace[6]["instructions"]
        self.assertEqual((get_list[12]["literal"], get_list[15]["literal"],
                          get_list[16]["opcode"], get_list[22]["literal"],
                          get_list[27]["number"], get_list[28]["literal"]),
                         ("drawNum", "need", "ISGT", "taskList", 2, "state"))

        action_trace = json.loads(
            (ACTION_DIR / "ActivityAccumulativeAction.lua.traces.json").read_text(encoding="utf-8")
        )
        submit = action_trace[2]["instructions"]
        self.assertEqual((submit[3]["literal"], submit[7]["literal"],
                          submit[8]["number"], submit[10]["number"],
                          submit[11]["opcode"]),
                         ("point_reward_id_list", "SendWithLoadingNew", 60054, 60055, "FNEW"))
        callback = action_trace[1]["instructions"]
        self.assertEqual((callback[5]["literal"], callback[6]["literal"],
                          callback[8]["literal"], callback[10]["literal"]),
                         ("getReward2", "reward_list", "ActivityAccumulativeData", "RefreshData"))

        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        messages = {message["name"]: message for message in schema["messages"]}
        self.assertEqual([(field["name"], field["label"], field["type"])
                          for field in messages["p60_pb.cs_60054"]["fields"]],
                         [("point_reward_id_list", "repeated", "uint32")])
        self.assertEqual([(field["name"], field["label"], field["type"])
                          for field in messages["p60_pb.sc_60055"]["fields"]],
                         [("result", "required", "uint32"), ("reward_list", "repeated", "message")])
        self.assertEqual([(field["name"], field["label"], field["type"])
                          for field in messages["p60_pb.sc_60201"]["fields"]],
                         [("activity_id", "required", "uint32"),
                          ("point", "required", "uint32"),
                          ("reward_list", "repeated", "uint32")])
        self.assertEqual(next(field["type"] for field in messages["p15_pb.currency_net_rec"]["fields"]
                              if field["name"] == "num"), "int32")
        self.assertEqual(next(field["type"] for field in messages["item_hrl_pb.material_net_rec"]["fields"]
                              if field["name"] == "num"), "uint32")

        # The frozen IsActivitying trace returns true for stopTime==0 and only
        # applies stopTime/state checks for a nonzero stop time.
        window_trace = json.loads(
            (WINDOW_DIR / "ActivityDataTemplate.lua.traces.json").read_text(encoding="utf-8")
        )[1]["instructions"]
        self.assertEqual((window_trace[5]["literal"], window_trace[6]["opcode"],
                          window_trace[8]["opcode"], window_trace[8]["c"]),
                         ("stopTime", "ISNEN", "KPRI", 2))
        self.assertEqual((window_trace[11]["opcode"], window_trace[14]["opcode"],
                          window_trace[14]["d"], window_trace[16]["c"]),
                         ("ISGT", "ISEQN", 1, 1))
        self.assertFalse(any(row.get("literal") == "startTime" for row in window_trace))

    def test_cap_is_static_but_request_and_provider_shapes_are_strict(self):
        values = _values(point=0, receipts=[50401])
        self.assertEqual(activity_rewards.allowed_targets(values), {
            "activity_point_reward": set(rules.REWARD_IDS),
        })
        self.assertIsNone(activity_rewards.make_transaction(
            60054, {"point_reward_id_list": []}, NOW,
        ))
        self.assertIsNone(activity_rewards.make_transaction(
            60054, {"point_reward_id_list": [rules.REWARD_IDS[0], rules.REWARD_IDS[0]]}, NOW,
        ))
        for bad in (
            [True], [0], [50401], [0x1_0000_0000], ["363970101"],
        ):
            self.assertIsNone(activity_rewards.make_transaction(
                60054, {"point_reward_id_list": bad}, NOW,
            ), bad)
        self.assertEqual(activity_rewards.allowed_targets({
            **values, 60201: {"activity_id": 504, "point": 100},
        })["activity_point_reward"], set())
        self.assertEqual(activity_rewards.allowed_targets({
            **values, 11001: {"activity_list": []},
        })["activity_point_reward"], set())
        malformed_provider = _values(point=10)
        malformed_provider[60201]["point"] = True
        self.assertEqual(activity_rewards.allowed_targets(malformed_provider)["activity_point_reward"], set())
        malformed_provider[60201] = {"activity_id": rules.ACTIVITY_ID, "point": 10,
                                     "reward_list": [True]}
        self.assertEqual(activity_rewards.allowed_targets(malformed_provider)["activity_point_reward"], set())
        duplicate_rows = [_activity_row(), _activity_row()]
        self.assertEqual(activity_rewards.allowed_targets(_values(
            activity_rows=duplicate_rows,
        ))["activity_point_reward"], set())

    def test_point_thresholds_batch_order_and_receipt_only_provider_effect(self):
        one_id = rules.REWARD_IDS[0]
        values = _values(point=9)
        transaction = activity_rewards.make_transaction(
            60054, {"point_reward_id_list": [one_id]}, NOW,
        )
        with self.assertRaises(ValueError):
            activity_rewards.Projector(values).preview(transaction, {}, values)

        values = _values(point=10, receipts=[50401])
        transaction = activity_rewards.make_transaction(
            60054, {"point_reward_id_list": [one_id]}, NOW,
        )
        projector = activity_rewards.Projector(values)
        candidate, _own, costs, refunds = projector.preview(transaction, {}, values)
        self.assertEqual(costs, {})
        self.assertEqual(refunds, {})
        self.assertEqual(candidate._response, {"result": 0, "reward_list": _rewards([one_id])})
        self.assertEqual(candidate._provider["reward_list"], [50401, one_id])
        self.assertEqual(candidate._provider["point"], 10)
        self.assertEqual(values[60201], {"activity_id": rules.ACTIVITY_ID,
                                         "point": 10, "reward_list": [50401]})

        request_ids = [rules.REWARD_IDS[1], rules.REWARD_IDS[0]]
        values = _values(point=20, receipts=[50401])
        transaction = activity_rewards.make_transaction(
            60054, {"point_reward_id_list": request_ids}, NOW,
        )
        balances, sources = _wallet(values)
        before_balances, before_sources = dict(balances), dict(sources)
        projector = activity_rewards.Projector(values)
        actual = projector.apply(transaction, {}, values, balances, sources)
        self.assertEqual(actual, _rewards(request_ids))
        self.assertEqual(projector._provider["reward_list"], [50401, *request_ids])
        self.assertEqual(projector._provider["point"], 20)
        self.assertEqual(values[60201]["point"], 20)
        self.assertEqual(balances, {1: before_balances[1] + 100,
                                    2: before_balances[2] + 40000,
                                    40103: before_balances[40103] + 20,
                                    79: before_balances[79]})
        self.assertEqual(sources, before_sources)

        transaction = activity_rewards.make_transaction(
            60054, {"point_reward_id_list": [rules.REWARD_IDS[1]]}, NOW,
        )
        with self.assertRaises(ValueError):
            projector.apply(transaction, {}, values, balances, sources)

    def test_activity_window_matches_frozen_stop_time_predicate(self):
        reward_id = rules.REWARD_IDS[0]
        tx = activity_rewards.make_transaction(
            60054, {"point_reward_id_list": [reward_id]}, NOW,
        )
        cases = (
            (_values(point=10, stop=0, state=0), True),
            (_values(point=10, start=NOW + 50, stop=NOW, state=1), True),
            (_values(point=10, stop=NOW + 1, state=1), True),
            (_values(point=10, stop=NOW - 1, state=1), False),
            (_values(point=10, stop=NOW + 1, state=0), False),
        )
        for values, expected in cases:
            with self.subTest(values=values[11001]["activity_list"][0]):
                projector = activity_rewards.Projector(values)
                if expected:
                    trial, _own, _costs, _refunds = projector.preview(tx, {}, values)
                    self.assertEqual(trial._response["result"], 0)
                else:
                    with self.assertRaises(ValueError):
                        projector.preview(tx, {}, values)

        malformed = _values(point=10)
        malformed[11001]["activity_list"][0].pop("state")
        with self.assertRaises(ValueError):
            activity_rewards.Projector(malformed).preview(tx, {}, malformed)

    def test_batch_failures_and_currency_or_material_overflow_are_atomic(self):
        ids = [rules.REWARD_IDS[0], rules.REWARD_IDS[1]]
        base = _values(point=20)
        transaction = activity_rewards.make_transaction(
            60054, {"point_reward_id_list": ids}, NOW,
        )

        failure_values = (
            _values(point=19),
            _values(point=20, receipts=[ids[1]]),
            _values(point=20, activity_rows=[_activity_row(), _activity_row()]),
        )
        for values in failure_values:
            balances, sources = _wallet(values)
            original = (deepcopy(values), dict(balances), dict(sources))
            projector = activity_rewards.Projector(values)
            with self.assertRaises(ValueError):
                projector.apply(transaction, {}, values, balances, sources)
            self.assertEqual((values, balances, sources), original)
            self.assertEqual(projector._provider, values[60201])

        for kwargs in (
            {"currency1": activity_rewards.INT32_MAX - 49},
            {"material40103": activity_rewards.UINT32_MAX - 9},
        ):
            values = _values(point=10, **kwargs)
            transaction_one = activity_rewards.make_transaction(
                60054, {"point_reward_id_list": [rules.REWARD_IDS[0]]}, NOW,
            )
            balances, sources = _wallet(values)
            original = (deepcopy(values), dict(balances), dict(sources))
            projector = activity_rewards.Projector(values)
            with self.assertRaises(ValueError):
                projector.apply(transaction_one, {}, values, balances, sources)
            self.assertEqual((values, balances, sources), original)
            self.assertEqual(projector._provider, values[60201])

        values = _values(point=10, currency1=activity_rewards.INT32_MAX - 50,
                         material40103=activity_rewards.UINT32_MAX - 10)
        transaction_one = activity_rewards.make_transaction(
            60054, {"point_reward_id_list": [rules.REWARD_IDS[0]]}, NOW,
        )
        balances, sources = _wallet(values)
        activity_rewards.Projector(values).apply(
            transaction_one, {}, values, balances, sources,
        )
        self.assertEqual(balances[1], activity_rewards.INT32_MAX)
        self.assertEqual(balances[40103], activity_rewards.UINT32_MAX)


class ActivityPointRewardRpcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from test_h07_role_collection_rpc import _SCHEMA_PATH
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _with_module(self):
        from v5_server.business import h07_gear_rpc as gear
        modules = tuple(module for module in gear.modules() if module is not activity_rewards)
        return patch.object(gear, "modules", return_value=(*modules, activity_rewards))

    def _plan(self, path: Path, values: dict):
        from test_h07_gear_rpc import GearAtomicRpcTests
        return GearAtomicRpcTests._plan(self, path, values)

    def _connection(self, plan):
        from test_h07_gear_rpc import GearAtomicRpcTests
        return GearAtomicRpcTests._connection(self, plan)

    def _send(self, connection, command: int, values: dict):
        from test_h07_gear_rpc import GearAtomicRpcTests
        return GearAtomicRpcTests._send(self, connection, command, values)

    @staticmethod
    def _project(plan):
        overlays = {}
        state = plan._role_projection(
            plan._now(), plan._settings_store.snapshot(), plan._base_balances,
            plan._base_sources, provider_overlays=overlays,
        )
        return state, overlays

    def test_real_rpc_grants_full_batch_and_cold_replays_receipts_and_wallet(self):
        request_ids = list(reversed(rules.REWARD_IDS))
        # This explicit positive fixture omits the empty repeated receipt field.
        values = _values(point=100)
        directory = self.enterContext(tempfile.TemporaryDirectory())
        with self._with_module():
            path = Path(directory) / "activity-point.json"
            plan = self._plan(path, values)
            connection = self._connection(plan)
            initial = deepcopy(plan._seed)
            response, frames = self._send(connection, 60054, {
                "point_reward_id_list": request_ids,
            })
            self.assertEqual(response, {"result": 0, "reward_list": _rewards(request_ids)})
            self.assertEqual([frame.command for frame in frames], [17023, 60055])
            wallet_note = self.codec.decode(
                "p17_pb.sc_17023", frames[0].body,
            )
            self.assertEqual(wallet_note, {"normal_items": [
                {"id": 1, "num": 1500},
                {"id": 2, "num": 240000},
                {"id": 40103, "num": 200},
            ]})
            self.assertEqual(plan._seed, initial)
            warm = self._project(plan)
            self.assertEqual(warm[0][1], {1: 1500, 2: 240000, 40103: 200, 79: 5})
            self.assertEqual(warm[0][1][79], 5)
            self.assertEqual(warm[0][2], {1: 15009, 2: 15009, 40103: 17009, 79: 17009})
            self.assertEqual(warm[1][60201]["reward_list"], request_ids)
            self.assertEqual(warm[1][60201]["point"], 100)
            committed = path.read_bytes()
            rejected, reject_frames = self._send(connection, 60054, {
                "point_reward_id_list": [rules.REWARD_IDS[0]],
            })
            self.assertEqual(rejected.get("result"), 2)
            self.assertEqual(rejected.get("reward_list", []), [])
            self.assertEqual([frame.command for frame in reject_frames], [60055])
            self.assertEqual(path.read_bytes(), committed)
            self.assertEqual(connection._state, "initialized")
            plan._settings_store.close()

            cold = self._plan(path, values)
            self.assertEqual(self._project(cold), warm)
            self.assertEqual(path.read_bytes(), committed)
            cold._settings_store.close()

    def test_real_rpc_rejects_mixed_threshold_and_wire_overflow_without_writes(self):
        cases = (
            (_values(point=19), [rules.REWARD_IDS[0], rules.REWARD_IDS[1]]),
            (_values(point=10, currency1=activity_rewards.INT32_MAX - 49),
             [rules.REWARD_IDS[0]]),
            (_values(point=10, receipts=[rules.REWARD_IDS[0]]),
             [rules.REWARD_IDS[0], rules.REWARD_IDS[1]]),
            (_values(point=100), [rules.REWARD_IDS[0], rules.REWARD_IDS[0]]),
            (_values(point=100), [50401]),
        )
        directory = self.enterContext(tempfile.TemporaryDirectory())
        with self._with_module():
            for index, (values, ids) in enumerate(cases):
                with self.subTest(index=index):
                    path = Path(directory) / f"rejected-{index}.json"
                    plan = self._plan(path, values)
                    connection = self._connection(plan)
                    original = (path.read_bytes(), deepcopy(plan._settings_store.snapshot()),
                                self._project(plan))
                    response, frames = self._send(connection, 60054, {
                        "point_reward_id_list": ids,
                    })
                    self.assertEqual(response.get("result"), 2)
                    # Empty protobuf repeated fields are omitted on the wire.
                    self.assertEqual(response.get("reward_list", []), [])
                    self.assertEqual([frame.command for frame in frames], [60055])
                    self.assertEqual((path.read_bytes(), plan._settings_store.snapshot(),
                                      self._project(plan)), original)
                    self.assertEqual(connection._state, "initialized")
                    plan._settings_store.close()


if __name__ == "__main__":
    unittest.main()
