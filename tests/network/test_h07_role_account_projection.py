"""Full own-account projection with a synthetic v6 save and v7 gift ledger."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
for directory in (ROOT, ROOT / "tests/network"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import test_h07_continuous_rewards_rpc as fixtures
from v5_server.business.h07_account_snapshot import InitializationError
from v5_server.business.h07_role_transactions import RULES_SHA256
from v5_server.network.framing import ClientFrame


class H07RoleAccountProjectionTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.H07ContinuousRewardsRpcTests("runTest")
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.base = self.fixture.base
        self.base.plan.close()
        values = {row["command"]: row["values"] for row in self.base.fixture.seed["records"]}
        hero = values[14009]["hero_info_list"][0]
        self.assertEqual(hero["hero_base_info"]["id"], 1084)
        hero["trust"].update(level=1, exp=0, mood=3)
        values[17009]["material_list"].extend([
            {"id": 50048, "num": 64}, {"id": 30013, "num": 645},
        ])
        self.fixture._build_plan()
        self.config = json.loads(self.fixture.config_raw)
        self.config.update(format_version=7, role_gift_rules_sha256=RULES_SHA256)
        self.base.plan.close()
        self.plan = self._open(self.config)
        self.addCleanup(lambda: self.plan.close())
        self.game, self.frames = self.base._initialized_game()

    def _open(self, config):
        fixture = self.base.fixture
        plan = fixture.make_plan(seed=fixture.seed, plan=fixture.plan_value)
        for raw, method in ((self.base.nav_raw, plan.configure_navigation),
                            (self.base.progression_raw, plan.configure_progression)):
            method(raw, hashlib.sha256(raw).hexdigest())
        try:
            plan.configure_settings(json.dumps(config).encode())
        except BaseException:
            plan.close()
            raise
        fixture.plan = plan
        return plan

    def _decoded_values(self):
        return {row[0]: value for row, value in zip(
            self.plan._items, self.plan._provider_values(self.plan._now()), strict=True)}

    def test_gift_survives_provider_reopen_and_preserves_selected_skin(self):
        self.plan._settings_store.commit_skin(1084, 1085)
        before = self._decoded_values()
        ack = self.frames[-1].server_index
        frames = self.game.handle(ClientFrame(73012, 2, ack, self.base.codec.encode(
            "p73_pb.cs_73012", {"hero_id": 1084, "item_list": [{"id": 50048, "num": 5}]},
        ), 8))
        self.assertEqual([frame.command for frame in frames], [17023, 14007, 73013])
        pushed = self.base.codec.decode("p14_pb.sc_14007", frames[1].body)["hero"]
        self.assertEqual(pushed["hero_base_info"]["using_skin"], 1085)
        self.assertEqual(pushed["trust"]["exp"], 130)
        after = self._decoded_values()
        materials = {row["id"]: row["num"] for row in after[17009]["material_list"]}
        self.assertEqual((materials[50048], materials[30013]), (59, 645))
        self.assertEqual(after[15009], before[15009])
        old_bytes = self.base.settings_path.read_bytes()
        self.plan.close()
        self.plan = self._open(self.config)
        self.assertEqual(self._decoded_values(), after)
        self.assertEqual(self.base.settings_path.read_bytes(), old_bytes)
        self.assertEqual(self.plan._effective_trust(1084, self.plan._settings_store.snapshot())["exp"], 130)

    def test_bad_rule_digest_fails_before_migrating_or_opening_store(self):
        self.plan.close()
        before = self.base.settings_path.read_bytes()
        invalid = deepcopy(self.config)
        invalid["role_gift_rules_sha256"] = "0" * 64
        with self.assertRaises(InitializationError) as caught:
            self._open(invalid)
        self.assertEqual(caught.exception.code, "role-gift-rules-binding-invalid")
        self.assertEqual(self.base.settings_path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
