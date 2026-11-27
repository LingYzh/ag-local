from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = ROOT / "tests" / "network"
for path in (ROOT, NETWORK_TESTS):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import test_h07_daily_sign_rpc as daily_fixtures
import test_h07_navigation as navigation_fixtures
import test_h07_progression as progression_fixtures
from v5_server.business.h07_account_snapshot import InitializationError
from v5_server.business.h07_continuous_rewards import (
    OFFICIAL_REWARD_CAPTURE_SHA256,
    SEVEN_DAY_ACTIVITY_ASSET_SHA256,
)
from v5_server.network.framing import ClientFrame


def _bytes(value: object) -> bytes:
    return json.dumps(value, separators=(",", ":"), allow_nan=False).encode("utf-8")


class H07ContinuousRewardsRpcTests(unittest.TestCase):
    def setUp(self):
        daily_fixtures.H07DailySignRpcTests.setUpClass()
        self.base = daily_fixtures.H07DailySignRpcTests("runTest")
        self.base.setUp()
        self.addCleanup(self.base.doCleanups)
        self.base.plan.close()
        self.base.now[0] = daily_fixtures._epoch(2026, 10, 6, 5)
        values = {
            record["command"]: record["values"]
            for record in self.base.fixture.seed["records"]
        }
        values[11015].update({
            "activity_id": 4400101, "sign_count": 5,
            "last_sign_time": daily_fixtures._epoch(2026, 10, 5, 5),
        })
        values[34023].update({
            "monthly_card_num": 1,
            "monthly_card_timestamp": daily_fixtures._epoch(2030, 1, 1, 5),
            "is_sign": 1,
        })
        values[15009]["currency_list"].extend([
            {"id": 1, "num": 400},
            {"id": 24, "num": 50},
            {"id": 32, "num": 1000},
        ])
        self._build_plan()
        self.game, self.initial_frames = self.base._initialized_game()

    @property
    def plan(self):
        return self.base.plan

    def _build_plan(self):
        base = self.base
        base.fixture.plan = base.fixture.make_plan(
            seed=base.fixture.seed, plan=base.fixture.plan_value,
        )
        binding = base.plan._settings_binding
        if base.settings_path.exists():
            existing = json.loads(base.settings_path.read_text(encoding="utf-8"))
            existing["binding"] = binding
            base.settings_path.write_bytes(_bytes(existing))
        nav_value = navigation_fixtures._catalog_value(
            base.codec,
            session_sha256=binding["session_config_sha256"],
            seed_sha256=binding["seed_sha256"],
        )
        base.nav_raw = _bytes(nav_value)
        base.plan.configure_navigation(base.nav_raw, hashlib.sha256(base.nav_raw).hexdigest())
        progression = progression_fixtures.H07ProgressionTests("runTest")
        progression.setUpClass()
        progression.setUp()
        progression_value = progression.value.copy()
        progression_value["session_config_sha256"] = binding["session_config_sha256"]
        progression_value["seed_sha256"] = binding["seed_sha256"]
        base.progression_raw = _bytes(progression_value)
        base.plan.configure_progression(
            base.progression_raw, hashlib.sha256(base.progression_raw).hexdigest(),
        )
        config = json.loads(base.settings_config)
        config.update({
            "format_version": 6,
            "binding": binding,
            "navigation_catalog_sha256": base.plan._navigation_catalog.sha256,
            "progression_catalog_sha256": base.plan._progression_catalog.sha256,
            "seven_day_activity_asset_sha256": SEVEN_DAY_ACTIVITY_ASSET_SHA256,
            "reward_capture_sha256": OFFICIAL_REWARD_CAPTURE_SHA256,
        })
        config["archive_text_policy"]["seed_sha256"] = binding["seed_sha256"]
        base.settings_config = _bytes(config)
        self.config_raw = _bytes(config)
        base.plan.configure_settings(self.config_raw)

    def _request(self, command: int, index: int, ack: int, values: dict):
        message = f"p{command // 1000}_pb.cs_{command}"
        body = self.base.codec.encode(message, values)
        return self.game.handle(ClientFrame(command, index, ack, body, 8))

    def _decode(self, command: int, frame):
        return self.base.codec.decode(f"p{command // 1000}_pb.sc_{command}", frame.body)

    def test_activity_sign_shares_seven_day_receipt(self):
        first = self._request(11081, 1, self.initial_frames[-1].server_index,
                              {'activity_id': 4400101})
        self.assertEqual([f.command for f in first], [17023, 11082])
        self.assertEqual(self._decode(11082, first[-1]), {
            'result': 0, 'sign_num': 6, 'today_buy_num': 0, 'left_sign_time': 0,
            'item_list': [{'id': 24, 'num': 100}]})
        saved = self.plan._settings_store.snapshot()
        second = self._request(11010, 2, first[-1].server_index, {'activity_id': 4400101})
        self.assertEqual([f.command for f in second], [11011])
        self.assertEqual(self.plan._settings_store.snapshot(), saved)

    def test_all_three_claims_are_independent_and_survive_reopen(self):
        initial = self.base._decode_initial(self.initial_frames)
        self.assertEqual(initial[11015]["sign_count"], 5)
        self.assertEqual(initial[34023]["is_sign"], 0)
        self.assertEqual(initial[15009]["currency_list"], [
            {"id": 2, "num": 123}, {"id": 1, "num": 400},
            {"id": 24, "num": 50}, {"id": 32, "num": 1000},
        ])

        ack = self.initial_frames[-1].server_index
        daily = self._request(11010, 1, ack, {"activity_id": 3})
        self.assertEqual([f.command for f in daily], [17023, 11011])
        self.assertEqual(self._decode(11011, daily[-1])["item_list"], [
            {"id": 20002, "num": 1},
        ])

        monthly = self._request(34024, 2, daily[-1].server_index, {})
        self.assertEqual([(f.command, f.index) for f in monthly], [(17023, 0), (34025, 2)])
        self.assertEqual(self._decode(17023, monthly[0]), {
            "normal_items": [{"id": 1, "num": 490}],
        })
        self.assertEqual(self._decode(34025, monthly[-1]), {
            "result": 0, "is_sign": 1, "reward_list": [{"id": 1, "num": 90}],
        })

        seven = self._request(11010, 3, monthly[-1].server_index, {"activity_id": 4400101})
        self.assertEqual([(f.command, f.index) for f in seven], [(17023, 0), (11011, 3)])
        self.assertEqual(self._decode(17023, seven[0]), {
            "normal_items": [{"id": 24, "num": 150}],
        })
        self.assertEqual(self._decode(11011, seven[-1]), {
            "result": 0, "item_list": [{"id": 24, "num": 100}],
        })
        state = self.plan._settings_store.snapshot()
        self.assertEqual(state["format_version"], 6)
        self.assertEqual(state["revision"], 3)
        self.assertEqual(len(state["daily_sign_claims"]), 1)
        self.assertEqual(len(state["monthly_card_claims"]), 1)
        self.assertEqual(len(state["seven_day_sign_claims"]), 1)

        self.plan.close()
        self._build_plan()
        reopened_game, frames = self.base._initialized_game()
        reopened = self.base._decode_initial(frames)
        self.assertEqual(reopened[11013]["sign_list"], [1, 2, 3, 4, 5, 6])
        self.assertEqual(reopened[11015]["sign_count"], 6)
        self.assertEqual(reopened[34023]["is_sign"], 1)
        self.assertEqual(reopened[15009]["currency_list"][1:3], [
            {"id": 1, "num": 490}, {"id": 24, "num": 150},
        ])
        before = self.plan._settings_store.snapshot()
        dup_month = reopened_game.handle(ClientFrame(
            34024, 1, frames[-1].server_index,
            self.base.codec.encode("p34_pb.cs_34024", {}), 8,
        ))
        self.assertEqual([f.command for f in dup_month], [34025])
        self.assertEqual(self._decode(34025, dup_month[0])["result"], 1)
        dup_seven = reopened_game.handle(ClientFrame(
            11010, 2, dup_month[-1].server_index,
            self.base.codec.encode("p11_pb.cs_11010", {"activity_id": 4400101}), 8,
        ))
        self.assertEqual([f.command for f in dup_seven], [11011])
        self.assertEqual(self._decode(11011, dup_seven[0])["result"], 1)
        self.assertEqual(self.plan._settings_store.snapshot(), before)

    def test_before_boundary_and_unsupported_activity_fail_closed(self):
        self.base.now[0] = daily_fixtures._epoch(2026, 10, 6, 4, 59, 59)
        game, frames = self.base._initialized_game()
        before = self.base._decode_initial(frames)
        self.assertEqual(before[34023]["is_sign"], 1)
        self.assertEqual(before[11015]["sign_count"], 5)
        self.assertEqual(before[11015]["last_sign_time"], daily_fixtures._epoch(2026, 10, 5, 5))
        month = game.handle(ClientFrame(
            34024, 1, frames[-1].server_index,
            self.base.codec.encode("p34_pb.cs_34024", {}), 8,
        ))
        self.assertEqual([f.command for f in month], [34025])
        self.assertEqual(self._decode(34025, month[0])["result"], 1)

        self.base.now[0] = daily_fixtures._epoch(2026, 10, 6, 5)
        game, frames = self.base._initialized_game()
        state = self.plan._settings_store.snapshot()
        with self.assertRaises(InitializationError) as caught:
            game.handle(ClientFrame(
                11010, 1, frames[-1].server_index,
                self.base.codec.encode("p11_pb.cs_11010", {"activity_id": 4400102}), 8,
            ))
        self.assertEqual(caught.exception.code, "daily-sign-activity-not-supported")
        self.assertEqual(self.plan._settings_store.snapshot(), state)

    def test_seventh_day_uses_packaged_reward_and_month_card_resets_next_day(self):
        first = self._request(
            11010, 1, self.initial_frames[-1].server_index,
            {"activity_id": 4400101},
        )
        self.assertEqual(self._decode(11011, first[-1])["item_list"], [
            {"id": 24, "num": 100},
        ])
        self.base.now[0] = daily_fixtures._epoch(2026, 10, 7, 5)
        self.plan.close()
        self._build_plan()
        self.game, frames = self.base._initialized_game()
        before = self.base._decode_initial(frames)
        self.assertEqual(before[11015]["sign_count"], 6)
        self.assertEqual(before[34023]["is_sign"], 0)
        seventh = self._request(11010, 1, frames[-1].server_index,
                                {"activity_id": 4400101})
        self.assertEqual(self._decode(17023, seventh[0]), {
            "normal_items": [{"id": 32, "num": 3000}],
        })
        self.assertEqual(self._decode(11011, seventh[-1])["item_list"], [
            {"id": 32, "num": 2000},
        ])
        month = self._request(34024, 2, seventh[-1].server_index, {})
        self.assertEqual(self._decode(34025, month[-1])["reward_list"], [
            {"id": 1, "num": 90},
        ])
        self.plan.close()
        self._build_plan()
        _game, reopened_frames = self.base._initialized_game()
        after = self.base._decode_initial(reopened_frames)
        self.assertEqual(after[11015]["sign_count"], 7)
        self.assertEqual(after[34023]["is_sign"], 1)
        self.assertEqual(after[15009]["currency_list"][3], {"id": 32, "num": 3000})

    def test_repeated_seven_day_claims_cross_two_cycles_and_survive_reopen(self):
        from v5_server.business.h07_continuous_rewards import reward_for_seven_day

        seed_values = {row["command"]: row["values"] for row in self.base.fixture.seed["records"]}
        seed_values[15009]["currency_list"].append({"id": 38, "num": 0})
        seed_values[17009]["material_list"].append({"id": 20003, "num": 0})
        expected_total = 0
        for cumulative_count in range(6, 16):
            self.base.now[0] = daily_fixtures._epoch(2026, 10, cumulative_count, 5)
            self.plan.close()
            self._build_plan()
            self.game, frames = self.base._initialized_game()
            initial = self.base._decode_initial(frames)
            self.assertEqual(initial[11015]["sign_count"], cumulative_count - 1)
            response = self._request(11010, 1, frames[-1].server_index,
                                     {"activity_id": 4400101})
            item_id, amount = reward_for_seven_day(4400101, (cumulative_count - 1) % 7 + 1)
            self.assertEqual(self._decode(11011, response[-1]), {
                "result": 0, "item_list": [{"id": item_id, "num": amount}],
            })
            if item_id == 38:
                expected_total += amount
            before_duplicate = self.base.settings_path.read_bytes()
            duplicate = self._request(11010, 2, response[-1].server_index,
                                      {"activity_id": 4400101})
            self.assertEqual([frame.command for frame in duplicate], [11011])
            self.assertEqual(self._decode(11011, duplicate[-1]), {"result": 1})
            self.assertEqual(self.base.settings_path.read_bytes(), before_duplicate)
            heartbeat = self._request(10050, 0, duplicate[-1].server_index, {"need_request": 1})
            self.assertEqual(heartbeat[-1].command, 10051)
        self.plan.close()
        self._build_plan()
        _game, frames = self.base._initialized_game()
        providers = self.base._decode_initial(frames)
        self.assertEqual(providers[11015]["sign_count"], 15)
        self.assertEqual(len(self.plan._settings_store.snapshot()["seven_day_sign_claims"]), 10)
        ticket = next(row for row in providers[15009]["currency_list"] if row["id"] == 38)
        initial_ticket = next(row for row in self.base.fixture.seed["records"]
                              if row["command"] == 15009)["values"]["currency_list"]
        initial_ticket = next(row["num"] for row in initial_ticket if row["id"] == 38)
        self.assertEqual(ticket["num"], initial_ticket + expected_total)


if __name__ == "__main__":
    unittest.main()
