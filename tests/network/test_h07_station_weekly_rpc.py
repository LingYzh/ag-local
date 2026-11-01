from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = ROOT / "tests" / "network"
for path in (ROOT, NETWORK_TESTS):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from test_h07_role_collection_rpc import _FakeBaseConnection, _SCHEMA_PATH
from test_h07_station import _mimir_rows, _queue
from test_h07_task_reward_rpc import _TaskRewardPlan, _values as _task_values
from v5_server.business import h07_gear_rpc
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import OwnAccountConnection, OwnAccountPlan
from v5_server.business.h07_settings_store import SettingsStore
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame


_UTC8 = timezone(timedelta(hours=8))
_UINT32_MAX = 0xFFFFFFFF
_CURRENCY_ITEMS = {53: 232400, 54: 20000, 55: 20000, 56: 20000}


def _timestamp(year: int, month: int, day: int, hour: int, minute: int = 0,
               second: int = 0) -> int:
    return int(datetime(year, month, day, hour, minute, second, tzinfo=_UTC8).timestamp())


def _values(now: int, *, weekly: int = 5, reward_state: int = 0,
            queue: list[dict] | None = None) -> dict:
    values = _task_values()
    values[10503] = dict(values[10503], timestamp=now)
    values[15009] = {"currency_list": [
        {"id": item_id, "num": amount, "time_valid": 0}
        for item_id, amount in sorted(_CURRENCY_ITEMS.items())
    ]}
    values[67001] = {
        "mimir": _mimir_rows(),
        "explore_queue": [] if queue is None else deepcopy(queue),
        "weekly_time": weekly,
        "daily_time": 3,
        "weekly_reward_state": reward_state,
        "weekly_scene_open": 1,
        "total_explore_c": 456,
    }
    return values


class _WeeklyRpcHarness:
    def __init__(self, path: Path, codec: Codec, now: int, *, values: dict | None = None):
        self.values = _values(now) if values is None else deepcopy(values)
        fixture_path = path.with_name(path.stem + "-fixture-only.json")
        self.plan = _TaskRewardPlan(fixture_path, codec, self.values)
        original_store = self.plan._settings_store
        allowed_targets = deepcopy(original_store._allowed_role_targets)
        allowed_targets.update(h07_gear_rpc.allowed_targets(self.values))
        original_store.close()
        fixture_path.unlink(missing_ok=True)
        self.plan._settings_store = SettingsStore(
            path, binding=self.plan._settings_binding,
            allowed_skins=original_store._allowed_skins,
            allowed_scenes=original_store._allowed_scenes,
            allowed_bgm=original_store._allowed_bgm,
            allowed_archive_texts=original_store._allowed_archive_texts,
            allowed_mail_ids=original_store._allowed_mail_ids,
            initial_mail_reads=original_store._initial_mail_reads,
            initial_favorites=original_store._initial_favorites,
            allowed_stories=original_store._allowed_stories,
            allowed_trust_heroes=original_store._allowed_trust_heroes,
            allowed_trust_moods=original_store._allowed_trust_moods,
            allowed_relation_groups=original_store._allowed_relation_groups,
            enable_daily_sign=original_store._enable_daily_sign,
            allowed_daily_sign_reward_ids=original_store._allowed_daily_sign_reward_ids,
            enable_continuous_rewards=original_store._enable_continuous_rewards,
            allowed_seven_day_reward_ids=original_store._allowed_seven_day_reward_ids,
            allowed_month_card_reward_ids=original_store._allowed_month_card_reward_ids,
            enable_role_transactions=True,
            allowed_role_targets=allowed_targets,
            allowed_role_item_ids=original_store._allowed_role_item_ids,
        )
        self.plan._now_value = now
        self.plan._role_transactions_enabled = True
        self.plan._base_balances = {
            2: 10, 40202: 3, **_CURRENCY_ITEMS,
        }
        self.plan._base_sources = {
            2: 15009, 40202: 17009,
            **{item_id: 15009 for item_id in _CURRENCY_ITEMS},
        }
        self.plan._role_projection = OwnAccountPlan._role_projection.__get__(self.plan)
        self.connection = OwnAccountConnection(self.plan, _FakeBaseConnection(), "game")
        self.connection._state = "initialized"

    def request(self, index: int, server_index: int) -> tuple[ClientFrame, tuple]:
        frame = ClientFrame(
            67008, index, server_index,
            self.plan._codec.encode("p67_pb.cs_67008", {}), 8,
        )
        return frame, self.connection._handle_extension_rpc(frame)


class H07StationWeeklyRpcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _harness(self, path: Path, now: int, *, values: dict | None = None):
        harness = _WeeklyRpcHarness(path, self.codec, now, values=values)
        self.addCleanup(harness.plan._settings_store.close)
        return harness

    def _project_current(self, plan):
        settings = plan._settings_store.snapshot()
        _day, _days, balances, sources = plan._daily_sign_snapshot(
            plan._now(), settings, include_role_transactions=False,
        )
        overlays = {}
        projection = plan._role_projection(
            plan._now(), settings, balances, sources, provider_overlays=overlays,
        )
        return projection, overlays

    def _decode(self, command: int, frame):
        return self.codec.decode(f"p{command // 1000}_pb.sc_{command}", frame.body)

    def test_weekly_claim_persists_wallet_and_provider_once_across_warm_and_cold_replay(self):
        now = _timestamp(2026, 10, 25, 6)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "settings.json"
        harness = self._harness(path, now)
        plan, connection = harness.plan, harness.connection

        # Populate the replay checkpoint before the mutation, then exercise it again
        # through the real extension handler and after a fresh plan reopens the ledger.
        self._project_current(plan)
        self.assertTrue(hasattr(plan, "_role_replay_checkpoint"))
        _request, frames = harness.request(1, 0)
        self.assertEqual([frame.command for frame in frames], [17023, 67001, 67009])
        inventory = self._decode(17023, frames[0])
        self.assertEqual(inventory["normal_items"], [
            {"id": 54, "num": 27200}, {"id": 55, "num": 24800},
        ])
        provider = self._decode(67001, frames[1])
        self.assertEqual((provider["weekly_time"], provider["weekly_reward_state"]), (5, 1))
        response = self._decode(67009, frames[-1])
        self.assertEqual(response, {
            "result": 0,
            "reward_list": [{"id": 55, "num": 4800}, {"id": 54, "num": 7200}],
        })
        self.assertNotIn(28007, [frame.command for frame in frames])
        self.assertEqual(connection._state, "initialized")

        committed = path.read_bytes()
        saved = plan._settings_store.snapshot()
        self.assertEqual(saved["revision"], 1)
        self.assertEqual(len(saved["role_transactions"]), 1)
        self.assertEqual(saved["role_transactions"][0], {
            "kind": "station_weekly_reward", "target_id": 1, "items": [],
            "timestamp": now, "request": {},
        })
        _request, duplicate = harness.request(2, frames[-1].server_index)
        self.assertEqual([frame.command for frame in duplicate], [67009])
        self.assertEqual(self._decode(67009, duplicate[-1]), {"result": 2})
        self.assertEqual(connection._state, "initialized")
        self.assertEqual(path.read_bytes(), committed)
        self.assertEqual(plan._settings_store.snapshot(), saved)

        plan._settings_store.close()
        reopened = self._harness(path, now)
        projection, overlays = self._project_current(reopened.plan)
        self.assertEqual(overlays[67001]["weekly_time"], 5)
        self.assertEqual(overlays[67001]["weekly_reward_state"], 1)
        self.assertEqual(projection[1][54], 27200)
        self.assertEqual(projection[1][55], 24800)
        reopened_bytes = path.read_bytes()
        _request, cold_duplicate = reopened.request(1, 0)
        self.assertEqual(self._decode(67009, cold_duplicate[-1]), {"result": 2})
        self.assertEqual([frame.command for frame in cold_duplicate], [67009])
        self.assertEqual(path.read_bytes(), reopened_bytes)

    def test_monday_0500_reset_discards_old_week_and_requires_a_new_finish(self):
        before = _timestamp(2026, 10, 26, 4, 59, 59)
        boundary = _timestamp(2026, 10, 26, 5)
        ready_queue = _queue(start=boundary - 4 * 3600)
        ready_queue["stop_time"] = boundary
        ready_queue["target_explore_hour"] = 4
        values = _values(before, weekly=7, queue=[ready_queue])
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "boundary.json"
        harness = self._harness(path, before, values=values)

        _request, old_week_claim = harness.request(1, 0)
        self.assertEqual(self._decode(67009, old_week_claim[-1])["result"], 0)
        self.assertEqual(self._decode(67001, old_week_claim[1])["weekly_time"], 7)
        committed = path.read_bytes()

        harness.plan._now_value = boundary
        _request, too_early_new_week = harness.request(2, old_week_claim[-1].server_index)
        self.assertEqual([frame.command for frame in too_early_new_week], [67009])
        self.assertEqual(self._decode(67009, too_early_new_week[-1]), {"result": 2})
        self.assertEqual(path.read_bytes(), committed)
        self.assertEqual(harness.plan._settings_store.snapshot()["revision"], 1)

        finish = ClientFrame(
            67006, 3, too_early_new_week[-1].server_index,
            self.codec.encode("p67_pb.cs_67006", {"area_id": 10001}), 8,
        )
        finish_frames = harness.connection._handle_extension_rpc(finish)
        self.assertEqual(self._decode(67007, finish_frames[-1])["result"], 0)
        finished_provider = self._decode(67001, next(f for f in finish_frames if f.command == 67001))
        self.assertEqual((finished_provider["daily_time"], finished_provider["weekly_time"]), (1, 1))
        self.assertEqual(finished_provider["weekly_reward_state"], 0)

        new_week_request = ClientFrame(
            67008, 4, finish_frames[-1].server_index,
            self.codec.encode("p67_pb.cs_67008", {}), 8,
        )
        new_week_claim = harness.connection._handle_extension_rpc(new_week_request)
        self.assertEqual([frame.command for frame in new_week_claim], [17023, 67001, 67009])
        self.assertEqual(self._decode(67009, new_week_claim[-1]), {
            "result": 0,
            "reward_list": [{"id": 55, "num": 800}, {"id": 54, "num": 1200}],
        })
        new_provider = self._decode(67001, new_week_claim[1])
        self.assertEqual((new_provider["weekly_time"], new_provider["weekly_reward_state"]), (1, 1))
        self.assertEqual(new_provider["daily_time"], 1)
        self.assertEqual(new_provider["total_explore_c"], finished_provider["total_explore_c"])
        self.assertEqual(new_provider["weekly_scene_open"], finished_provider["weekly_scene_open"])
        self.assertEqual(new_provider.get("explore_queue", []),
                         finished_provider.get("explore_queue", []))
        self.assertEqual(harness.plan._settings_store.snapshot()["revision"], 3)
        committed_after_new_week_claim = path.read_bytes()
        repeated = ClientFrame(
            67008, 5, new_week_claim[-1].server_index,
            self.codec.encode("p67_pb.cs_67008", {}), 8,
        )
        repeated_frames = harness.connection._handle_extension_rpc(repeated)
        self.assertEqual([frame.command for frame in repeated_frames], [67009])
        self.assertEqual(self._decode(67009, repeated_frames[-1]), {"result": 2})
        self.assertEqual(path.read_bytes(), committed_after_new_week_claim)

    def test_source_conflict_and_uint32_overflow_reject_without_commit_or_push(self):
        now = _timestamp(2026, 10, 25, 6)
        for conflict in (True, False):
            with self.subTest(source_conflict=conflict):
                temporary = tempfile.TemporaryDirectory()
                self.addCleanup(temporary.cleanup)
                path = Path(temporary.name) / "reject.json"
                harness = self._harness(path, now)
                if conflict:
                    harness.plan._base_sources[55] = 17009
                else:
                    harness.plan._base_balances[54] = _UINT32_MAX
                before = harness.plan._settings_store.snapshot()
                raw = path.read_bytes()
                _request, frames = harness.request(1, 0)
                self.assertEqual([frame.command for frame in frames], [67009])
                self.assertEqual(self._decode(67009, frames[-1]), {"result": 2})
                self.assertEqual(harness.connection._state, "initialized")
                self.assertEqual(harness.plan._settings_store.snapshot(), before)
                self.assertEqual(path.read_bytes(), raw)


if __name__ == "__main__":
    unittest.main()
