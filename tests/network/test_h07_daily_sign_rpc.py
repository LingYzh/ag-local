from __future__ import annotations

import copy
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = ROOT / "tests" / "network"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(NETWORK_TESTS) not in sys.path:
    sys.path.insert(0, str(NETWORK_TESTS))

import test_h07_account_snapshot as account_fixtures
import test_h07_navigation as navigation_fixtures
import test_h07_progression as progression_fixtures
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import InitializationError
from v5_server.business.h07_daily_sign_rewards import SIGN_CFG_ASSET_SHA256
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame


SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
UTC_PLUS_8 = timezone(timedelta(hours=8))


def _json_bytes(value: object) -> bytes:
    return json.dumps(value, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _epoch(year: int, month: int, day: int, hour: int, minute: int = 0,
           second: int = 0) -> int:
    return int(datetime(year, month, day, hour, minute, second,
                        tzinfo=UTC_PLUS_8).timestamp())


class H07DailySignRpcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema_raw = SCHEMA_PATH.read_bytes()
        cls.codec = Codec(cls.schema_raw, SCHEMA_SHA256)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="h07-daily-sign-rpc-")
        self.addCleanup(self.temp.cleanup)
        self.fixture = account_fixtures.H07OwnAccountSnapshotTests("runTest")
        self.fixture.setUpClass()
        self.fixture.setUp()
        self.fixture.plan.close()
        self.fixture.now[0] = _epoch(2026, 10, 6, 5)
        self.now = self.fixture.now

        seed = copy.deepcopy(self.fixture.seed)
        plan_value = copy.deepcopy(self.fixture.plan_value)
        values_by_command = {record["command"]: record["values"] for record in seed["records"]}
        sign_state = values_by_command[11013]
        sign_state.update({"year": 2026, "month": 10, "day": 5, "sign_list": [1, 2, 3, 4, 5]})
        values_by_command[15009]["currency_list"] = [{"id": 2, "num": 123}]
        values_by_command[17009]["material_list"] = [{"id": 20002, "num": 3}]

        summary = account_fixtures._minimum_message(self.codec, "p30_pb.sc_30001")
        summary.update({"total_number": 3, "unread_number": 1})
        extra_records = [
            account_fixtures._record(self.codec, 30001, summary),
            account_fixtures._record(self.codec, 12001, {"story_list": []}),
            account_fixtures._record(
                self.codec, 52001, {"plot_info": [], "inbetweening_info": []}
            ),
        ]
        for record in extra_records:
            seed["records"].insert(-1, record)
            plan_value["items"].insert(-1, {
                "command": record["command"],
                "message": record["message"],
                "provider": "snapshot",
            })

        self.fixture.seed = seed
        self.fixture.plan_value = plan_value
        self.settings_path = Path(self.temp.name) / "settings.json"
        self._build_plan_and_store()
        self.addCleanup(self._close_current_plan)

        self.game, self.initial_frames = self._initialized_game()

    @property
    def plan(self):
        return self.fixture.plan

    def _close_current_plan(self):
        plan = getattr(self.fixture, "plan", None)
        if plan is not None:
            plan.close()

    def _build_plan_and_store(self):
        self.fixture.plan = self.fixture.make_plan(
            seed=self.fixture.seed, plan=self.fixture.plan_value
        )
        binding = self.plan._settings_binding

        nav_value = navigation_fixtures._catalog_value(
            self.codec,
            session_sha256=binding["session_config_sha256"],
            seed_sha256=binding["seed_sha256"],
        )
        self.nav_raw = _json_bytes(nav_value)
        self.plan.configure_navigation(
            self.nav_raw, hashlib.sha256(self.nav_raw).hexdigest()
        )

        progression = progression_fixtures.H07ProgressionTests("runTest")
        progression.setUpClass()
        progression.setUp()
        progression_value = copy.deepcopy(progression.value)
        progression_value["session_config_sha256"] = binding["session_config_sha256"]
        progression_value["seed_sha256"] = binding["seed_sha256"]
        self.progression_raw = _json_bytes(progression_value)
        self.plan.configure_progression(
            self.progression_raw, hashlib.sha256(self.progression_raw).hexdigest()
        )

        self.settings_config = _json_bytes({
            "format_version": 5,
            "path": str(self.settings_path.resolve()),
            "binding": binding,
            "archive_text_policy": {
                "format_version": 1,
                "capture_sha256": "a" * 64,
                "decoded_sha256": "b" * 64,
                "seed_sha256": binding["seed_sha256"],
                "archives": {"880001": [1]},
            },
            "navigation_catalog_sha256": self.plan._navigation_catalog.sha256,
            "progression_catalog_sha256": self.plan._progression_catalog.sha256,
            "daily_sign_asset_sha256": SIGN_CFG_ASSET_SHA256,
        })
        self.plan.configure_settings(self.settings_config)

    def _initialized_game(self):
        game = self.fixture._authenticated_game()
        frames = game.handle(ClientFrame(10200, 0, 0, b"", 8))
        expected_commands = [item[0] for item in self.plan._items]
        if self.plan._role_transactions_enabled:
            from v5_server.business.h08_weekly_modes import initialization_notifications
            expected_commands.extend(
                command for command, _message, _values
                in initialization_notifications(self.plan, now=self.plan._now())
            )
        self.assertEqual([frame.command for frame in frames], expected_commands)
        return game, frames

    def _decode_initial(self, frames):
        return {
            frame.command: self.codec.decode(
                "p%d_pb.sc_%d" % (frame.command // 1000, frame.command), frame.body
            )
            for frame in frames
        }

    def _claim(self, game, index: int, ack: int, *, activity_id: int = 3,
               body: bytes | None = None):
        if body is None:
            body = self.codec.encode("p11_pb.cs_11010", {"activity_id": activity_id})
        return game.handle(ClientFrame(11010, index, ack, body, 8))

    def _reopen_plan(self):
        self.plan.close()
        self._build_plan_and_store()

    def test_activity_sign_shares_daily_receipt_and_survives_reopen(self):
        body = self.codec.encode('p11_pb.cs_11081', {'activity_id': 3})
        ack = self.initial_frames[-1].server_index
        first = self.game.handle(ClientFrame(11081, 1, ack, body, 8))
        self.assertEqual([frame.command for frame in first], [17023, 11082])
        value = self.codec.decode('p11_pb.sc_11082', first[-1].body)
        self.assertEqual(value, {'result': 0, 'sign_num': 6, 'today_buy_num': 0,
                                 'left_sign_time': 0, 'item_list': [{'id': 20002, 'num': 1}]})
        saved = self.plan._settings_store.snapshot()
        duplicate = self._claim(self.game, 2, first[-1].server_index)
        self.assertEqual([frame.command for frame in duplicate], [11011])
        self.assertEqual(self.plan._settings_store.snapshot(), saved)
        self._reopen_plan()
        game, frames = self._initialized_game()
        repeated = game.handle(ClientFrame(11081, 1, frames[-1].server_index, body, 8))
        self.assertEqual([frame.command for frame in repeated], [11082])
        self.assertEqual(self.codec.decode('p11_pb.sc_11082', repeated[0].body), value)

    def test_claim_sends_typed_absolute_inventory_push_then_reward_and_updates_overlays(self):
        initial = self._decode_initial(self.initial_frames)
        self.assertEqual(
            (initial[11013]["year"], initial[11013]["month"], initial[11013]["day"]),
            (2026, 10, 6),
        )
        self.assertEqual(initial[11013]["sign_list"], [1, 2, 3, 4, 5])
        self.assertEqual(initial[15009]["currency_list"], [{"id": 2, "num": 123}])
        self.assertEqual(initial[17009]["material_list"], [{"id": 20002, "num": 3}])

        ack = self.initial_frames[-1].server_index
        replies = self._claim(self.game, 1, ack)
        self.assertEqual(
            [(frame.command, frame.index, frame.server_index) for frame in replies],
            [(17023, 0, ack + 1), (11011, 1, ack + 2)],
        )
        inventory = self.codec.decode("p17_pb.sc_17023", replies[0].body)
        result = self.codec.decode("p11_pb.sc_11011", replies[1].body)
        self.assertEqual(inventory, {"normal_items": [{"id": 20002, "num": 4}]})
        self.assertEqual(result, {"result": 0, "item_list": [{"id": 20002, "num": 1}]})
        self.assertEqual(
            self.plan._settings_store.snapshot()["daily_sign_claims"],
            [{"day": "2026-10-06", "reward_id": 20002, "reward_num": 1}],
        )

        self._reopen_plan()
        self.assertEqual(
            self.plan._settings_store.snapshot()["daily_sign_claims"],
            [{"day": "2026-10-06", "reward_id": 20002, "reward_num": 1}],
        )
        _game, reopened_frames = self._initialized_game()
        reopened = self._decode_initial(reopened_frames)
        self.assertEqual(reopened[11013]["sign_list"], [1, 2, 3, 4, 5, 6])
        self.assertEqual(reopened[15009]["currency_list"], [{"id": 2, "num": 123}])
        self.assertEqual(reopened[17009]["material_list"], [{"id": 20002, "num": 4}])

    def test_duplicate_same_day_returns_nonzero_without_second_inventory_grant(self):
        ack = self.initial_frames[-1].server_index
        first = self._claim(self.game, 1, ack)
        self.assertEqual([frame.command for frame in first], [17023, 11011])
        committed = self.plan._settings_store.snapshot()

        duplicate = self._claim(self.game, 2, first[-1].server_index)
        self.assertEqual(
            [(frame.command, frame.index, frame.server_index) for frame in duplicate],
            [(11011, 2, first[-1].server_index + 1)],
        )
        duplicate_result = self.codec.decode("p11_pb.sc_11011", duplicate[0].body)
        self.assertEqual(duplicate_result.get("result"), 1)
        self.assertEqual(duplicate_result.get("item_list", []), [])
        self.assertEqual(self.plan._settings_store.snapshot(), committed)

    def test_v4_store_migrates_to_v5_and_claim_survives_plan_reopen(self):
        self.plan.close()
        legacy = {
            "format_version": 4,
            "binding": self.plan._settings_binding,
            "revision": 9,
            "skins": {},
            "battle_skins": {},
            "poster": None,
            "scene": 6000,
            "bgm": 7,
            "archive_text_reads": {},
            "favorite_overrides": {},
            "mail_reads": [],
            "mail_collection": {},
            "story_completions": [],
            "trust_unlocks": {},
            "relation_unlocks": {},
        }
        self.settings_path.write_text(json.dumps(legacy), encoding="utf-8")
        self._build_plan_and_store()
        migrated = self.plan._settings_store.snapshot()
        self.assertEqual(migrated["format_version"], 5)
        self.assertEqual(migrated["revision"], 9)
        self.assertEqual(migrated["scene"], 6000)
        self.assertEqual(migrated["bgm"], 7)
        self.assertEqual(migrated["daily_sign_claims"], [])

        game, initial = self._initialized_game()
        replies = self._claim(game, 1, initial[-1].server_index)
        self.assertEqual([frame.command for frame in replies], [17023, 11011])
        self._reopen_plan()
        state = self.plan._settings_store.snapshot()
        self.assertEqual(state["daily_sign_claims"], [
            {"day": "2026-10-06", "reward_id": 20002, "reward_num": 1}
        ])
        _game, reopened_frames = self._initialized_game()
        reopened = self._decode_initial(reopened_frames)
        self.assertEqual(reopened[11013]["sign_list"], [1, 2, 3, 4, 5, 6])
        self.assertEqual(reopened[17009]["material_list"], [{"id": 20002, "num": 4}])

    def test_logical_day_changes_at_utc_plus_8_five_am_boundary(self):
        self.now[0] = _epoch(2026, 10, 6, 4, 59, 59)
        before_game, before_frames = self._initialized_game()
        before = self._decode_initial(before_frames)
        self.assertEqual(
            (before[11013]["year"], before[11013]["month"], before[11013]["day"]),
            (2026, 10, 5),
        )
        self.assertEqual(before[11013]["sign_list"], [1, 2, 3, 4, 5])
        duplicate = self._claim(before_game, 1, before_frames[-1].server_index)
        self.assertEqual([frame.command for frame in duplicate], [11011])
        self.assertEqual(self.codec.decode("p11_pb.sc_11011", duplicate[0].body)["result"], 1)

        self.now[0] = _epoch(2026, 10, 6, 5)
        boundary_game, boundary_frames = self._initialized_game()
        boundary = self._decode_initial(boundary_frames)
        self.assertEqual(
            (boundary[11013]["year"], boundary[11013]["month"], boundary[11013]["day"]),
            (2026, 10, 6),
        )
        self.assertEqual(boundary[11013]["sign_list"], [1, 2, 3, 4, 5])
        success = self._claim(boundary_game, 1, boundary_frames[-1].server_index)
        self.assertEqual([frame.command for frame in success], [17023, 11011])

    def test_unsupported_activity_and_malformed_payload_fail_closed(self):
        for activity_id, body, expected_code in (
            (2, None, "daily-sign-activity-not-supported"),
            (None, b"\xff", "daily-sign-payload-invalid"),
        ):
            with self.subTest(expected_code=expected_code):
                game, frames = self._initialized_game()
                before = self.plan._settings_store.snapshot()
                with self.assertRaises(InitializationError) as caught:
                    self._claim(
                        game, 1, frames[-1].server_index,
                        activity_id=3 if activity_id is None else activity_id,
                        body=body,
                    )
                self.assertEqual(caught.exception.code, expected_code)
                self.assertEqual(game.state, "failed")
                self.assertEqual(self.plan._settings_store.snapshot(), before)


if __name__ == "__main__":
    unittest.main()
