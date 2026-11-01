"""Cross-domain claims through the real codec, CAS store and cold replay."""
from collections import Counter
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
for path in (ROOT, ROOT / "tests/network"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import test_h07_gear_rpc as helpers
from test_h08_recharge_rewards import _values
from v5_server.business import h08_item_grants as grants
from v5_server.business import h08_recharge_rewards_rules as rules
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec


class ContractExhaustionRpcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(helpers._SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _plan(self, path, values):
        from v5_server.business.h07_account_snapshot import OwnAccountPlan
        plan = helpers.GearAtomicRpcTests._plan(self, path, values)
        plan._role_replay_values = OwnAccountPlan._role_replay_values.__get__(plan)
        return plan

    def _connection(self, plan):
        return helpers.GearAtomicRpcTests._connection(self, plan)

    def _send(self, connection, command, values):
        return helpers.GearAtomicRpcTests._send(self, connection, command, values)

    @staticmethod
    def _project(plan):
        overlays = {}
        state = plan._role_projection(plan._now(), plan._settings_store.snapshot(),
            plan._base_balances, plan._base_sources, provider_overlays=overlays)
        return state, overlays

    def test_all_total_and_version_rewards_preserve_wallet_and_profile_cold(self):
        values = _values(total_num=30000, time_num=1000)
        directory = self.enterContext(tempfile.TemporaryDirectory())
        path = Path(directory) / "claims.json"
        plan = self._plan(path, values)
        connection = self._connection(plan)
        seed = deepcopy(plan._seed)
        expected_wallet = Counter()
        expected_profiles = {}
        for command, ids, rows, receipt in (
            (34012, list(rules.TOTAL_IDS_BY_VERSION[2]), rules.TOTAL_RECHARGE_ROWS,
             "receive_total_recharge_list"),
            (34118, list(rules.VERSION_IDS_BY_VERSION[2]), rules.VERSION_RECHARGE_ROWS,
             "receive_time_limit_recharge_list"),
        ):
            rewards = [{"id": item, "num": num}
                       for ident in ids for item, num in rows[ident][2]]
            response, frames = self._send(connection, command, {"id_list": ids})
            self.assertEqual(response, {"result": 0, receipt: ids, "reward_list": rewards})
            self.assertEqual([f.command for f in frames], [17023, 17023, command + 1])
            profile_note, wallet_note = [self.codec.decode("p17_pb.sc_17023", f.body)
                                        for f in frames if f.command == 17023]
            current_profiles = []
            for row in rewards:
                item, num = row["id"], row["num"]
                if grants.wallet_provider(item) in (15009, 17009):
                    expected_wallet[item] += num
                else:
                    field = {11: "icon_list", 12: "icon_frame_list",
                             23: "information_background_list", 26: "chat_bubble_list"}[
                                 grants.ITEM_RULES[item]["type"]]
                    expected_profiles.setdefault(field, []).append(item)
                    current_profiles.append({"id": item, "num": 1, "time_valid": 0})
            self.assertCountEqual(profile_note["normal_items"], current_profiles)
            state, overlays = self._project(plan)
            self.assertEqual(state[1], dict(expected_wallet))
            self.assertEqual(state[2], {item: grants.wallet_provider(item)
                                      for item in expected_wallet})
            changed_ids = {row["id"] for row in wallet_note["normal_items"]}
            self.assertFalse(changed_ids & {row["id"] for row in current_profiles})
            for row in wallet_note["normal_items"]:
                self.assertEqual(row["num"], expected_wallet[row["id"]])
            for field, ids_in_field in expected_profiles.items():
                self.assertEqual([row["id"] for row in overlays[32009][field]], ids_in_field)
            self.assertEqual(overlays[32009]["profile_meta"], {"keep": True})
            self.assertEqual(overlays[34007]["provider_meta"], {"keep": "metadata"})
            committed = path.read_bytes()
            repeated, repeated_frames = self._send(connection, command, {"id_list": ids})
            self.assertEqual(repeated["result"], 2)
            self.assertEqual([f.command for f in repeated_frames], [command + 1])
            self.assertEqual(path.read_bytes(), committed)
            self.assertEqual(connection._state, "initialized")
        self.assertEqual(plan._seed, seed)
        warm = self._project(plan)
        self.assertEqual(len(plan._settings_store.snapshot()["role_transactions"]), 2)
        plan._settings_store.close()
        cold = self._plan(path, values)
        self.assertEqual(self._project(cold), warm)
        self.assertEqual(path.read_bytes(), committed)

    def test_profile_and_receipt_are_not_committed_when_wallet_overflows(self):
        values = _values(total_num=30000)
        values[17009] = {"material_list": [{"id": 40604, "num": 0xFFFFFFFF}]}
        directory = self.enterContext(tempfile.TemporaryDirectory())
        path = Path(directory) / "overflow.json"
        plan = self._plan(path, values)
        connection = self._connection(plan)
        before = (path.read_bytes(), self._project(plan))
        for ids in ([22], [24], [25]):
            response, frames = self._send(connection, 34012, {"id_list": ids})
            self.assertEqual(response["result"], 2)
            self.assertEqual([f.command for f in frames], [34013])
            self.assertEqual((path.read_bytes(), self._project(plan)), before)
            self.assertEqual(connection._state, "initialized")

    def test_signed_currency_cold_wire_limit_rejects_before_profile_or_ledger_commit(self):
        values = _values(total_num=30000)
        values[15009] = {"currency_list": [{"id": 38, "num": 0x7FFFFFFF}]}
        directory = self.enterContext(tempfile.TemporaryDirectory())
        path = Path(directory) / "signed-overflow.json"
        plan = self._plan(path, values)
        connection = self._connection(plan)
        before = (path.read_bytes(), self._project(plan))
        response, frames = self._send(connection, 34012, {"id_list": [11, 22]})
        self.assertEqual(response["result"], 2)
        self.assertEqual([f.command for f in frames], [34013])
        self.assertEqual((path.read_bytes(), self._project(plan)), before)
        self.assertEqual(self._send(connection, 34012, {"id_list": [22]})[0]["result"], 0)
        self.assertEqual(connection._state, "initialized")

    def test_newbie_reward_uses_level_earned_by_an_earlier_task_claim(self):
        from test_h07_task_reward_rpc import _daily_values
        from test_h08_newbie_level_rewards import _fixture
        from v5_server.business import h07_task_rewards as tasks
        threshold = sum(tasks.USER_LEVEL_EXP[:19])
        values = _daily_values(total_exp=threshold - 5)
        self.assertEqual(values[12009]["user_level"], 19)
        newbie = _fixture()
        values[59001] = newbie[59001]
        values[14009]["piece_list"] = []
        directory = self.enterContext(tempfile.TemporaryDirectory())
        path = Path(directory) / "new-level.json"
        plan = self._plan(path, values)
        connection = self._connection(plan)
        self.assertEqual(self._send(connection, 59004, {"level": 20})[0]["result"], 2)
        self.assertEqual(self._send(connection, 28010, {"id": 6001})[0]["result"], 0)
        response, frames = self._send(connection, 59004, {"level": 20})
        self.assertEqual(response["result"], 0)
        self.assertEqual([f.command for f in frames], [17023, 59005])
        state, overlays = self._project(plan)
        self.assertEqual(next(r for r in state[0]["piece_list"] if r["id"] == 1084)["num"], 12)
        self.assertEqual(overlays[59001]["newbie_level_reward"]["received_level_list"], [20])
        committed, warm = path.read_bytes(), self._project(plan)
        plan._settings_store.close()
        cold = self._plan(path, values)
        self.assertEqual(self._project(cold), warm)
        self.assertEqual(path.read_bytes(), committed)


if __name__ == "__main__":
    unittest.main()
