from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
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
    _NOW,
    _SCHEMA_PATH,
)
from v5_server.business import h07_role_transactions as role_transactions
from v5_server.business import h07_settings_store as settings_store
from v5_server.business import h07_passport as passport_rules
from v5_server.business import h07_task_rewards as task_rewards
from v5_server.business import h07_role_stories
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import (
    CURRENT_BUNDLE_SHA256,
    InitializationError,
    OwnAccountConnection,
    OwnAccountPlan,
)
from v5_server.business.h07_progression import ProgressionCatalog
from v5_server.network.codec import Codec, CodecError
from v5_server.network.framing import ClientFrame


_TASK_ID = 100014
_MILESTONE_ID = 120002
_PERMANENT_TASK_ID = 202501
_UNSUPPORTED_EQUIPMENT_TASK_ID = 32901
_BASE_BALANCES = {2: 10, 40202: 3}
_BASE_SOURCES = {2: 15009, 40202: 17009}


def _row(task_id: int, progress: int, *, flag: int = 0, expiry: int = 0):
    return {
        "id": task_id,
        "progress": progress,
        "complete_flag": flag,
        "expired_timestamp": expiry,
    }


def _values(*, progress: int = 50000, milestone_progress: int = 1,
            task_expiry: int = 0, milestone_expiry: int = 0):
    from test_h07_role_collection_rpc import _values as role_values

    values = role_values()
    values[28001] = {
        "assignment_phase": 2,
        "newbie_phase": 3,
        "send_type": 4,
        "assignment_list": [
            _row(_TASK_ID, progress, expiry=task_expiry),
            _row(_MILESTONE_ID, milestone_progress, expiry=milestone_expiry),
        ],
    }
    values[10503] = {
        "timestamp": _NOW - 100,
        "next_weekly_refresh_time": _NOW + 100000,
    }
    values[28019] = {"pt_list": [
        {"activity_pt_id": 1, "active_point": 0, "get_id_list": []},
        {"activity_pt_id": 3, "active_point": 0, "get_id_list": []},
    ]}
    return values


def _permanent_values(*, progress: int = 1, expiry: int = 0, outside_week: bool = False):
    values = _values()
    values[28001]["assignment_list"][0] = _row(_PERMANENT_TASK_ID, progress, expiry=expiry)
    if outside_week:
        values[10503] = {
            "timestamp": _NOW - 200000,
            "next_weekly_refresh_time": _NOW - 100000,
        }
    return values


def _daily_values(*, total_exp: int = 47072, points: int = 0, claimed=(),
                  weekly_points: int = 200, weekly_claimed=(100,),
                  with_point: bool = True, login_flag: int = 0):
    values = _values()
    values[28001]["assignment_list"] = [
        _row(6001, 1, flag=login_flag),
        _row(6002, 1),
        _row(6004, 5),
        _row(100014, 50000, flag=1),
        _row(120002, 2),
        _row(_PERMANENT_TASK_ID, 1, flag=1),
    ]
    values[23009] = {"total_exp": total_exp}
    values[12009] = {"user_level": task_rewards.level_for_total_exp(total_exp)}
    if with_point:
        values[28019] = {"pt_list": [
            {"activity_pt_id": 1, "active_point": points, "get_id_list": list(claimed)},
            {"activity_pt_id": 3, "active_point": weekly_points,
             "get_id_list": list(weekly_claimed)},
        ]}
    else:
        values.pop(28019, None)
    return values


def _passport_weekly_values(*, assignment_rows=None, list_id: int = 20033,
                            is_start: int = 1, start_timestamp: int | None = None,
                            end_timestamp: int | None = None):
    values = _values()
    values[28001]["assignment_list"] = (
        [_row(81006, 50000)] if assignment_rows is None else assignment_rows
    )
    values[10503]["timestamp"] = _NOW - 100
    values[10503]["next_weekly_refresh_time"] = _NOW + 100000
    values[15009] = {"currency_list": [
        {"id": 2, "num": 10}, {"id": 14, "num": 100},
    ]}
    values[17009] = {"material_list": []}
    values[34031] = {
        "battlepass_list_id": list_id,
        "end_timestamp": _NOW + 10000 if end_timestamp is None else end_timestamp,
        "is_start": is_start,
        "next_refresh_timestamp": _NOW + 10000,
        "pay_level": 0,
        "start_timestamp": _NOW - 1000 if start_timestamp is None else start_timestamp,
        "weekly_gain_exp": 0,
    }
    return values


class _TaskRewardPlan(_RoleCollectionPlan):
    def __init__(self, path, codec, values=None, *, progression=False):
        values = _values() if values is None else values
        bootstrap_path = path.with_name(path.stem + "-bootstrap.json")
        super().__init__(bootstrap_path, codec, values)
        self._settings_store.close()
        bootstrap_path.unlink(missing_ok=True)
        self._items.append((28001, "p28_pb", "sc_28001"))
        self._seed = {
            "records": [
                {"command": command, "values": deepcopy(value)}
                for command, value in values.items()
            ]
        }
        binding = {
            "session_config_sha256": "1" * 64,
            "seed_sha256": "2" * 64,
            "content_config_sha256": "3" * 64,
        }
        self._settings_binding = binding
        self._progression_catalog = None
        allowed_stories = set()
        if progression:
            story_rows = [
                {"story_id": story_id, "archive_id": archive_id,
                 "minimum_exp": minimum_exp, "picture_ids": list(pictures)}
                for story_id, (archive_id, minimum_exp, pictures)
                in sorted(h07_role_stories.STORY_RULES.items())
                if archive_id == 1095
            ]
            progression_value = {
                "format_version": 1,
                "tuple": {"version": "5.3.1", "app": 307, "resource": 321},
                "schema_sha256": SCHEMA_SHA256,
                "session_config_sha256": binding["session_config_sha256"],
                "seed_sha256": binding["seed_sha256"],
                "bundle_sha256": CURRENT_BUNDLE_SHA256,
                "source_sha256": {"StoryCfg.lua": "a" * 64},
                "normal_stories": story_rows,
                "trust_heroes": [],
                "moods": [1, 2, 3],
                "relations": [],
            }
            progression_raw = json.dumps(
                progression_value, separators=(",", ":"), allow_nan=False,
            ).encode("utf-8")
            self._progression_catalog = ProgressionCatalog(
                progression_raw, hashlib.sha256(progression_raw).hexdigest(), codec,
                self._seed["records"], binding["seed_sha256"],
                binding["session_config_sha256"], SCHEMA_SHA256,
            )
            self._progression_catalog.enable_role_story_rules(values[14009])
            allowed_stories = self._progression_catalog.allowed_stories
            self._role_projection = OwnAccountPlan._role_projection.__get__(self)
        self._base_balances = dict(_BASE_BALANCES)
        self._base_sources = dict(_BASE_SOURCES)

        allowed_targets = role_transactions.allowed_role_targets(self._values[14009])
        allowed_targets.update(passport_rules.allowed_passport_targets(values))
        seeded_ids = {row["id"] for row in values[28001]["assignment_list"]}
        allowed_targets["task_reward"] = seeded_ids & set(task_rewards.TASK_RULES)
        self._settings_store = settings_store.SettingsStore(
            path,
            binding=binding,
            allowed_skins={},
            allowed_scenes=set(),
            allowed_bgm=set(),
            allowed_role_targets=allowed_targets,
            allowed_stories=allowed_stories,
            allowed_role_item_ids={1},
            enable_daily_sign=True,
            allowed_daily_sign_reward_ids=set(),
            enable_continuous_rewards=True,
            allowed_seven_day_reward_ids=set(),
            allowed_month_card_reward_ids=set(),
            enable_role_transactions=True,
        )

    def _provider_values(self, now):
        values = {
            record["command"]: deepcopy(record["values"])
            for record in self._seed["records"]
        }
        settings = self._settings_store.snapshot()
        if self._progression_catalog is not None:
            self._progression_catalog.apply_overlays(values, settings)
        from v5_server.business.h07_role_collections import render_picture_overlay
        render_picture_overlay(values, settings)
        from v5_server.business.h07_task_rewards import render_task_overlay
        render_task_overlay(values, settings, self._now())
        return tuple(values[command] for command, _provider, _message in self._items)

    def _save_setting(self, kind, *values):
        try:
            if kind == "role_transaction":
                transaction, revision = values
                self._settings_store.commit_role_transaction(
                    transaction, expected_revision=revision
                )
            elif kind == "role_transactions":
                transactions, revision = values
                self._settings_store.commit_role_transactions(
                    transactions, expected_revision=revision
                )
            elif kind == "story_completions":
                self._settings_store.commit_story_completions(*values)
            else:
                raise AssertionError(f"unexpected setting kind: {kind}")
        except settings_store.SettingsStoreError as error:
            raise InitializationError(error.code) from None


class _TaskRewardRpcHarness:
    def __init__(self, path, codec, values=None, *, progression=False):
        self.plan = _TaskRewardPlan(path, codec, values, progression=progression)
        self.plan._role_transactions_enabled = True
        self.connection = OwnAccountConnection(
            self.plan, _FakeBaseConnection(), "game"
        )
        self.connection._state = "initialized"

    def request(self, index, server_index, task_id):
        return self.request_command(28010, index, server_index, {"id": task_id})

    def request_command(self, command, index, server_index, values):
        body = self.plan._codec.encode(f"p28_pb.cs_{command}", values)
        frame = ClientFrame(command, index, server_index, body, 8)
        return frame, self.connection._handle_extension_rpc(frame)


class H07TaskRewardRpcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _decode(self, command, frame):
        return self.codec.decode(f"p{command // 1000}_pb.sc_{command}", frame.body)

    def _harness(self, temporary, values=None, *, progression=False):
        harness = _TaskRewardRpcHarness(
            Path(temporary.name) / "settings.json", self.codec, values,
            progression=progression,
        )
        self.addCleanup(harness.plan._settings_store.close)
        return harness

    def _adopt_passport_period_before_snapshot_expiry(self, harness, values):
        projector = passport_rules.PassportProjector(values)
        intents = passport_rules.period_maintenance_intents(projector, _NOW - 20)
        self.assertEqual([row["kind"] for row in intents], [
            "passport_period_adopt", "passport_period_free_track",
        ])
        revision = harness.plan._settings_store.snapshot()["revision"]
        for transaction in intents:
            harness.plan._settings_store.commit_role_transaction(
                transaction, expected_revision=revision,
            )
            revision += 1
        return harness.plan._settings_store.snapshot()

    def _assert_business_rejection(self, harness, command, payload):
        response_commands = {28010: 28011, 28014: 28015, 28016: 28017}
        _request, frames = harness.request_command(command, 1, 0, payload)
        self.assertEqual([frame.command for frame in frames], [response_commands[command]])
        reply = self._decode(response_commands[command], frames[-1])
        self.assertEqual(reply["result"], 2)
        self.assertEqual(reply.get("reward_list", []), [])
        self.assertEqual(harness.connection._state, "initialized")
        self.assertEqual((harness.connection._last_request_index,
                          harness.connection._last_ack,
                          harness.connection._highest_server_index,
                          harness.connection._next_server_index), (1, 0, 1, 2))
        return frames

    def test_claim_notifies_milestone_and_absolute_inventory_then_reopens_overlay(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _values()
        harness = self._harness(temporary, values)

        _request, frames = harness.request(1, 0, _TASK_ID)
        self.assertEqual(
            [(frame.command, frame.index, frame.server_index) for frame in frames],
            [(28007, 0, 1), (17023, 0, 2), (28011, 1, 3)],
        )
        self.assertEqual(self._decode(28007, frames[0])["progress_list"],
                         [_row(_MILESTONE_ID, 2)])
        inventory = self._decode(17023, frames[1])["normal_items"]
        self.assertEqual(inventory, [
            {"id": 2, "num": 510}, {"id": 40202, "num": 4},
        ])
        self.assertEqual(self._decode(28011, frames[-1]), {
            "result": 0,
            "reward_list": [{"id": 35, "num": 40}, {"id": 2, "num": 500},
                            {"id": 40202, "num": 1}],
        })
        committed = harness.plan._settings_store.snapshot()
        self.assertEqual(committed["revision"], 1)
        self.assertEqual(committed["role_transactions"], [{
            "kind": "task_reward", "target_id": _TASK_ID, "items": [], "timestamp": _NOW,
        }])

        harness.plan._settings_store.close()
        reopened = self._harness(temporary)
        reopened_settings = reopened.plan._settings_store.snapshot()
        provider = dict(zip(
            (command for command, _provider, _message in reopened.plan._items),
            reopened.plan._provider_values(_NOW), strict=True,
        ))
        self.assertEqual(provider[28001]["assignment_phase"], 2)
        self.assertEqual(provider[28001]["newbie_phase"], 3)
        self.assertEqual(provider[28001]["send_type"], 4)
        self.assertEqual(provider[28001]["assignment_list"], [
            _row(_TASK_ID, 50000, flag=1), _row(_MILESTONE_ID, 2),
        ])
        own, balances, sources, _rewards = reopened.plan._role_projection(
            _NOW, reopened_settings, dict(_BASE_BALANCES), dict(_BASE_SOURCES)
        )
        self.assertEqual(own["hero_info_list"][0]["hero_base_info"]["id"], 1095)
        self.assertEqual(balances, {2: 510, 40202: 4})
        self.assertEqual(sources, _BASE_SOURCES)
        provider_values = deepcopy(values)
        task_rewards.render_task_overlay(provider_values, reopened_settings, _NOW)
        self.assertEqual(provider_values[28019]["pt_list"][1], {
            "activity_pt_id": 3, "active_point": 40, "get_id_list": [],
        })

    def test_permanent_task_rpc_commits_replays_and_duplicate_is_empty_outside_week(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _permanent_values(outside_week=True)
        harness = self._harness(temporary, values)

        _request, frames = harness.request(1, 0, _PERMANENT_TASK_ID)
        self.assertEqual(
            [(frame.command, frame.index, frame.server_index) for frame in frames],
            [(17023, 0, 1), (28011, 1, 2)],
        )
        self.assertEqual(self._decode(17023, frames[0])["normal_items"], [
            {"id": 1, "num": 150}, {"id": 2, "num": 30010}, {"id": 40103, "num": 20},
        ])
        self.assertEqual(self._decode(28011, frames[-1]), {
            "result": 0,
            "reward_list": [
                {"id": 1, "num": 150}, {"id": 40103, "num": 20}, {"id": 2, "num": 30000},
            ],
        })
        self.assertNotIn(28007, [frame.command for frame in frames])
        committed = harness.plan._settings_store.snapshot()
        self.assertEqual(committed["revision"], 1)
        self.assertEqual(committed["role_transactions"], [{
            "kind": "task_reward", "target_id": _PERMANENT_TASK_ID,
            "items": [], "timestamp": _NOW,
        }])

        _repeat, repeated = harness.request(2, frames[-1].server_index, _PERMANENT_TASK_ID)
        self.assertEqual([frame.command for frame in repeated], [28011])
        repeated_reply = self._decode(28011, repeated[-1])
        self.assertEqual(repeated_reply["result"], 0)
        self.assertEqual(repeated_reply.get("reward_list", []), [])
        self.assertEqual(harness.plan._settings_store.snapshot(), committed)

        harness.plan._settings_store.close()
        reopened = self._harness(temporary, values)
        reopened_settings = reopened.plan._settings_store.snapshot()
        provider = dict(zip(
            (command for command, _provider, _message in reopened.plan._items),
            reopened.plan._provider_values(_NOW), strict=True,
        ))
        self.assertEqual(provider[28001]["assignment_list"], [
            _row(_PERMANENT_TASK_ID, 1, flag=1), _row(_MILESTONE_ID, 1),
        ])
        self.assertEqual(reopened_settings["revision"], 1)
        own, balances, sources, rewards = reopened.plan._role_projection(
            _NOW, reopened_settings, dict(_BASE_BALANCES), dict(_BASE_SOURCES)
        )
        self.assertEqual(own["hero_info_list"][0]["hero_base_info"]["id"], 1095)
        self.assertEqual(balances, {1: 150, 2: 30010, 40103: 20, 40202: 3})
        self.assertEqual(sources, {**_BASE_SOURCES, 1: 15009, 40103: 17009})
        self.assertEqual(rewards, [[
            {"id": 1, "num": 150}, {"id": 40103, "num": 20}, {"id": 2, "num": 30000},
        ]])

    def test_daily_single_claim_pushes_absolute_total_exp_and_replays_idempotently(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _daily_values(total_exp=47072)
        harness = self._harness(temporary, values)

        _request, frames = harness.request(1, 0, 6001)
        self.assertEqual([frame.command for frame in frames], [17023, 28011])
        push = self._decode(17023, frames[0])
        self.assertEqual(push["normal_items"], [
            {"id": 12, "num": 47082}, {"id": 20002, "num": 1},
        ])
        self.assertEqual(self._decode(28011, frames[-1])["reward_list"], [
            {"id": 12, "num": 10}, {"id": 20002, "num": 1},
        ])
        committed = harness.plan._settings_store.snapshot()
        self.assertEqual(committed["role_transactions"], [{
            "kind": "task_reward", "target_id": 6001, "items": [], "timestamp": _NOW,
        }])

        _repeat, repeated = harness.request(2, frames[-1].server_index, 6001)
        self.assertEqual([frame.command for frame in repeated], [28011])
        self.assertEqual(self._decode(28011, repeated[-1]).get("reward_list", []), [])
        self.assertEqual(harness.plan._settings_store.snapshot(), committed)
        self.assertNotIn(17023, [frame.command for frame in repeated])

        provider_values = deepcopy(values)
        task_rewards.render_task_overlay(
            provider_values, committed, harness.plan._now(),
        )
        self.assertEqual(provider_values[23009]["total_exp"], 47082)
        self.assertEqual(provider_values[12009]["user_level"], 80)
        self.assertEqual(provider_values[28001]["assignment_list"][0], _row(6001, 1, flag=1))

    def test_daily_xp_level_crossing_adds_pinned_fatigue_reward(self):
        values = _daily_values(total_exp=49527)
        projector = task_rewards.TaskProjector(values)
        balances = {item: 0 for item in task_rewards.ITEM_SOURCES}
        sources = dict(task_rewards.ITEM_SOURCES)

        rewards, progress = projector.claim_task(
            {"id": 6001, "timestamp": _NOW}, balances, sources,
        )

        self.assertEqual(projector.total_exp, 49537)
        self.assertEqual(projector.user_level, 81)
        self.assertEqual(balances[4], 240)
        self.assertEqual(balances[20002], 1)
        self.assertEqual(rewards, [{"id": 12, "num": 10}, {"id": 20002, "num": 1}])
        self.assertEqual(progress, [])

    def test_daily_same_id_can_be_claimed_after_05_refresh_without_resetting_other_types(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        local_tz = timezone(timedelta(hours=8))
        local_now = datetime.fromtimestamp(_NOW, local_tz)
        boundary = local_now.replace(hour=5, minute=0, second=0, microsecond=0)
        if local_now >= boundary:
            boundary += timedelta(days=1)
        day1 = int(boundary.timestamp()) - 1
        day2 = day1 + 1
        values = _daily_values()
        values[10503]["timestamp"] = day1 - 100
        harness = self._harness(temporary, values)
        harness.plan._now_value = day1

        _request, first_frames = harness.request(1, 0, 6001)
        self.assertEqual([frame.command for frame in first_frames], [17023, 28011])
        harness.plan._now_value = day2
        _request, frames = harness.request(2, first_frames[-1].server_index, 6001)
        self.assertEqual([frame.command for frame in frames], [17023, 28011])
        committed = harness.plan._settings_store.snapshot()
        self.assertEqual([row["target_id"] for row in committed["role_transactions"]], [6001, 6001])

        provider_values = deepcopy(values)
        task_rewards.render_task_overlay(provider_values, committed, day2)
        rows = {row["id"]: row for row in provider_values[28001]["assignment_list"]}
        self.assertEqual(rows[6001], _row(6001, 1, flag=1))
        self.assertEqual(rows[6002], _row(6002, 0))
        self.assertEqual(rows[6004], _row(6004, 0))
        self.assertEqual(rows[100014], _row(100014, 50000, flag=1))
        self.assertEqual(rows[_PERMANENT_TASK_ID], _row(_PERMANENT_TASK_ID, 1, flag=1))
        self.assertEqual(rows[_MILESTONE_ID], _row(_MILESTONE_ID, 2))

        _repeat, repeated = harness.request(3, frames[-1].server_index, 6001)
        self.assertEqual([frame.command for frame in repeated], [28011])
        self.assertEqual(harness.plan._settings_store.snapshot(), committed)

    def test_daily_batch_includes_old_box_and_task_rewards_without_replaying_history(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _daily_values(points=20)
        harness = self._harness(temporary, values)

        _prior_request, prior_frames = harness.request(1, 0, 6001)
        self.assertEqual(self._decode(28011, prior_frames[-1])["reward_list"], [
            {"id": 12, "num": 10}, {"id": 20002, "num": 1},
        ])

        _request, frames = harness.request_command(
            28014, 2, prior_frames[-1].server_index,
            {"id_list": [6002], "type": 6},
        )
        self.assertEqual([frame.command for frame in frames], [17023, 28015])
        inventory = self._decode(17023, frames[0])["normal_items"]
        self.assertEqual(inventory, [
            {"id": 1, "num": 5}, {"id": 2, "num": 510},
            {"id": 12, "num": 47092}, {"id": 40301, "num": 50},
        ])
        reply = self._decode(28015, frames[-1])
        self.assertEqual(reply["reward_list"], [
            {"id": 1, "num": 5}, {"id": 2, "num": 500},
            {"id": 40301, "num": 50},
            {"id": 22, "num": 20}, {"id": 12, "num": 10},
        ])
        committed = harness.plan._settings_store.snapshot()
        self.assertEqual(
            [(row["kind"], row["target_id"]) for row in committed["role_transactions"]],
            [("task_reward", 6001), ("task_activity_reward", 10020),
             ("task_reward", 6002)],
        )

        provider_values = deepcopy(values)
        task_rewards.render_task_overlay(provider_values, committed, _NOW)
        self.assertEqual(provider_values[28019]["pt_list"][0], {
            "activity_pt_id": 1, "active_point": 40, "get_id_list": [20],
        })

        _box, box_frames = harness.request_command(
            28016, 3, frames[-1].server_index,
            {"need_active_point": 40, "activity_pt_id": 1},
        )
        self.assertEqual([frame.command for frame in box_frames], [17023, 28017])
        self.assertEqual(self._decode(28017, box_frames[-1])["reward_list"], [
            {"id": 1, "num": 5}, {"id": 2, "num": 500}, {"id": 40102, "num": 3},
        ])
        committed = harness.plan._settings_store.snapshot()
        self.assertEqual(committed["role_transactions"][-1]["target_id"], 10040)
        self.assertEqual(committed["revision"], 3)

        harness.plan._settings_store.close()
        reopened = self._harness(temporary, values)
        reopened_settings = reopened.plan._settings_store.snapshot()
        provider_values = deepcopy(values)
        task_rewards.render_task_overlay(provider_values, reopened_settings, _NOW)
        self.assertEqual(provider_values[28019]["pt_list"][0], {
            "activity_pt_id": 1, "active_point": 40, "get_id_list": [20, 40],
        })
        seed_values = {
            record["command"]: deepcopy(record["values"])
            for record in reopened.plan._seed["records"]
        }
        _day, _days, initial, sources = reopened.plan._daily_sign_snapshot(
            _NOW, reopened_settings, include_role_transactions=False,
        )
        _own, balances, _sources, _rewards = reopened.plan._role_projection(
            _NOW, reopened_settings, initial, sources, values=seed_values,
        )
        self.assertEqual(balances[1], 10)
        self.assertEqual(balances[2], 1010)
        self.assertEqual(balances[40301], 50)
        self.assertEqual(balances[40102], 3)
        before = reopened.plan._settings_store.snapshot()
        before_bytes = (Path(temporary.name) / "settings.json").read_bytes()
        self._assert_business_rejection(
            reopened, 28016,
            {"need_active_point": 40, "activity_pt_id": 1},
        )
        self.assertEqual(reopened.plan._settings_store.snapshot(), before)
        self.assertEqual((Path(temporary.name) / "settings.json").read_bytes(), before_bytes)

    def test_daily_batch_with_only_old_box_returns_box_once(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _daily_values(points=20)
        for row in values[28001]["assignment_list"]:
            if row["id"] in (6001, 6002, 6004):
                row["complete_flag"] = 1
        harness = self._harness(temporary, values)

        _request, frames = harness.request_command(
            28014, 1, 0, {"id_list": [], "type": 6},
        )
        self.assertEqual([frame.command for frame in frames], [17023, 28015])
        self.assertEqual(self._decode(28015, frames[-1])["reward_list"], [
            {"id": 1, "num": 5}, {"id": 2, "num": 500},
            {"id": 40301, "num": 50},
        ])
        committed = harness.plan._settings_store.snapshot()
        self.assertEqual(
            [(row["kind"], row["target_id"]) for row in committed["role_transactions"]],
            [("task_activity_reward", 10020)],
        )

        _repeat, repeated = harness.request_command(
            28014, 2, frames[-1].server_index, {"id_list": [], "type": 6},
        )
        self.assertEqual([frame.command for frame in repeated], [28015])
        repeated_reply = self._decode(28015, repeated[-1])
        self.assertEqual(repeated_reply["result"], 0)
        self.assertEqual(repeated_reply.get("reward_list", []), [])
        self.assertEqual(harness.plan._settings_store.snapshot(), committed)

    def test_daily_activity_box_explicit_claim_is_idempotent_after_reopen(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _daily_values(points=20)
        harness = self._harness(temporary, values)
        payload = {"need_active_point": 20, "activity_pt_id": 1}

        _request, frames = harness.request_command(28016, 1, 0, payload)
        self.assertEqual([frame.command for frame in frames], [17023, 28017])
        self.assertEqual(self._decode(28017, frames[-1]), {
            "result": 0,
            "reward_list": [
                {"id": 1, "num": 5}, {"id": 2, "num": 500},
                {"id": 40301, "num": 50},
            ],
        })
        committed = harness.plan._settings_store.snapshot()
        self.assertEqual(committed["revision"], 1)
        self.assertEqual(committed["role_transactions"][-1]["target_id"], 10020)

        provider_values = deepcopy(values)
        task_rewards.render_task_overlay(provider_values, committed, _NOW)
        self.assertEqual(provider_values[28019]["pt_list"][0], {
            "activity_pt_id": 1, "active_point": 20, "get_id_list": [20],
        })

        _duplicate, duplicate_frames = harness.request_command(
            28016, 2, frames[-1].server_index, payload,
        )
        self.assertEqual([frame.command for frame in duplicate_frames], [28017])
        duplicate_reply = self._decode(28017, duplicate_frames[-1])
        self.assertEqual(duplicate_reply["result"], 2)
        self.assertEqual(duplicate_reply.get("reward_list", []), [])
        self.assertEqual(harness.plan._settings_store.snapshot(), committed)

        harness.plan._settings_store.close()
        reopened = self._harness(temporary, values)
        reopened_settings = reopened.plan._settings_store.snapshot()
        provider_values = deepcopy(values)
        task_rewards.render_task_overlay(provider_values, reopened_settings, _NOW)
        self.assertEqual(provider_values[28019]["pt_list"][0], {
            "activity_pt_id": 1, "active_point": 20, "get_id_list": [20],
        })
        path = Path(temporary.name) / "settings.json"
        before_bytes = path.read_bytes()
        self._assert_business_rejection(reopened, 28016, payload)
        self.assertEqual(reopened.plan._settings_store.snapshot(), committed)
        self.assertEqual(path.read_bytes(), before_bytes)

    def test_daily_batch_newly_reached_box_waits_for_explicit_box_claim(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _daily_values(points=0)
        harness = self._harness(temporary, values)
        _request, frames = harness.request_command(
            28014, 1, 0, {"id_list": [6002], "type": 6},
        )
        self.assertEqual([frame.command for frame in frames], [17023, 28015])
        self.assertEqual(
            [(row["kind"], row["target_id"])
             for row in harness.plan._settings_store.snapshot()["role_transactions"]],
            [("task_reward", 6002)],
        )
        reply = self._decode(28015, frames[-1])
        self.assertEqual([row["id"] for row in reply["reward_list"]], [22, 12])
        self.assertNotIn(28019, [frame.command for frame in frames])

    def test_weekly_batch_includes_preexisting_box_reward_and_keeps_point35_out_of_inventory(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _values()
        values[28019]["pt_list"][1] = {
            "activity_pt_id": 3, "active_point": 100, "get_id_list": [],
        }
        harness = self._harness(temporary, values)

        _request, frames = harness.request_command(
            28014, 1, 0, {"id_list": [100014], "type": 5},
        )
        self.assertEqual([frame.command for frame in frames], [17023, 28007, 28015])
        inventory = self._decode(17023, frames[0])["normal_items"]
        self.assertEqual(inventory, [
            {"id": 1, "num": 200}, {"id": 2, "num": 10510},
            {"id": 40202, "num": 4},
        ])
        self.assertNotIn(35, {row["id"] for row in inventory})
        progress = self._decode(28007, frames[1])["progress_list"]
        self.assertEqual(progress, [_row(_MILESTONE_ID, 2)])
        reply = self._decode(28015, frames[-1])
        self.assertEqual(reply["reward_list"], [
            {"id": 1, "num": 200}, {"id": 2, "num": 10000},
            {"id": 35, "num": 40}, {"id": 2, "num": 500},
            {"id": 40202, "num": 1},
        ])
        committed = harness.plan._settings_store.snapshot()
        self.assertEqual(
            [(row["kind"], row["target_id"]) for row in committed["role_transactions"]],
            [("task_activity_reward", 30100), ("task_reward", 100014)],
        )

        projected = deepcopy(values)
        task_rewards.render_task_overlay(projected, committed, _NOW)
        self.assertEqual(projected[28019]["pt_list"][1], {
            "activity_pt_id": 3, "active_point": 140, "get_id_list": [100],
        })
        self.assertNotIn(28019, [frame.command for frame in frames])

        harness.plan._settings_store.close()
        reopened = self._harness(temporary, values)
        reopened_settings = reopened.plan._settings_store.snapshot()
        projected = deepcopy(values)
        task_rewards.render_task_overlay(projected, reopened_settings, _NOW)
        self.assertEqual(projected[28019]["pt_list"][1]["active_point"], 140)
        self.assertEqual(projected[28019]["pt_list"][1]["get_id_list"], [100])
        own, balances, sources, _rewards = reopened.plan._role_projection(
            _NOW, reopened_settings, dict(_BASE_BALANCES), dict(_BASE_SOURCES)
        )
        self.assertEqual(balances, {1: 200, 2: 10510, 40202: 4})
        self.assertNotIn(35, balances)
        self.assertEqual(sources[1], 15009)

    def test_weekly_batch_does_not_autoclaim_threshold_reached_by_this_batch(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _values()
        values[28019]["pt_list"][1] = {
            "activity_pt_id": 3, "active_point": 180, "get_id_list": [100],
        }
        harness = self._harness(temporary, values)
        _request, frames = harness.request_command(
            28014, 1, 0, {"id_list": [100014], "type": 5},
        )
        self.assertEqual([frame.command for frame in frames], [17023, 28007, 28015])
        committed = harness.plan._settings_store.snapshot()
        self.assertEqual(
            [(row["kind"], row["target_id"]) for row in committed["role_transactions"]],
            [("task_reward", 100014)],
        )
        projected = deepcopy(values)
        task_rewards.render_task_overlay(projected, committed, _NOW)
        self.assertEqual(projected[28019]["pt_list"][1], {
            "activity_pt_id": 3, "active_point": 220, "get_id_list": [100],
        })
        self.assertNotIn(28019, [frame.command for frame in frames])

        _box, box_frames = harness.request_command(
            28016, 2, frames[-1].server_index,
            {"need_active_point": 200, "activity_pt_id": 3},
        )
        self.assertEqual([frame.command for frame in box_frames], [17023, 28017])
        self.assertEqual(self._decode(28017, box_frames[-1])["reward_list"], [
            {"id": 1, "num": 200}, {"id": 40301, "num": 200},
            {"id": 40701, "num": 3},
        ])

    def test_weekly_explicit_box_returns_and_persists_full_type10_reward(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _values()
        values[28019]["pt_list"][1] = {
            "activity_pt_id": 3, "active_point": 400,
            "get_id_list": [100, 200, 300],
        }
        harness = self._harness(temporary, values)
        _request, frames = harness.request_command(
            28016, 1, 0, {"need_active_point": 400, "activity_pt_id": 3},
        )
        self.assertEqual([frame.command for frame in frames], [17023, 28017])
        self.assertEqual(self._decode(28017, frames[-1])["reward_list"], [
            {"id": 1, "num": 200}, {"id": 30013, "num": 12},
            {"id": 40701, "num": 2},
        ])
        self.assertEqual(self._decode(17023, frames[0])["normal_items"], [
            {"id": 1, "num": 200}, {"id": 30013, "num": 12},
            {"id": 40701, "num": 2},
        ])
        self.assertNotIn(28019, [frame.command for frame in frames])
        committed = harness.plan._settings_store.snapshot()
        self.assertEqual(committed["role_transactions"][-1], {
            "kind": "task_activity_reward", "target_id": 30400,
            "items": [], "timestamp": _NOW,
        })

        harness.plan._settings_store.close()
        reopened = self._harness(temporary, values)
        provider_values = deepcopy(values)
        task_rewards.render_task_overlay(
            provider_values, reopened.plan._settings_store.snapshot(), _NOW,
        )
        self.assertEqual(provider_values[28019]["pt_list"][1], {
            "activity_pt_id": 3, "active_point": 400,
            "get_id_list": [100, 200, 300, 400],
        })
        own, balances, sources, _rewards = reopened.plan._role_projection(
            _NOW, reopened.plan._settings_store.snapshot(),
            dict(_BASE_BALANCES), dict(_BASE_SOURCES),
        )
        self.assertEqual(balances[30013], 12)
        self.assertEqual(balances[40701], 2)
        self.assertEqual(sources[30013], 17009)

    def test_task_claim_replays_persisted_story_pictures_through_real_projection(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _daily_values()
        values[52001]["plot_info"] = []
        values[52001]["inbetweening_info"] = []
        harness = self._harness(temporary, values, progression=True)
        harness.plan._base_balances[1] = 100
        harness.plan._base_sources[1] = 15009

        def send(command, message, payload):
            request = ClientFrame(
                command,
                harness.connection._last_request_index + 1,
                harness.connection._highest_server_index,
                self.codec.encode(message, payload),
                8,
            )
            return harness.connection._handle_extension_rpc(request)

        settings_path = Path(temporary.name) / "settings.json"
        before = harness.plan._settings_store.snapshot()
        before_bytes = settings_path.read_bytes()
        with self.assertRaises(InitializationError) as caught:
            send(52014, "p52_pb.cs_52014", {"id": 2109501, "type": 6})
        self.assertEqual(caught.exception.code, "role-picture-not-unlocked")
        self.assertEqual(harness.plan._settings_store.snapshot(), before)
        self.assertEqual(settings_path.read_bytes(), before_bytes)

        story_ids = (210950101, 210950102, 210950103, 210950104)
        for story_id in story_ids:
            frames = send(12002, "p12_pb.cs_12002", {"story_id": story_id})
            self.assertEqual(frames[-1].command, 12003)
        completed = harness.plan._settings_store.snapshot()
        self.assertEqual(completed["story_completions"], list(story_ids))
        projected = {
            command: value for command, value in zip(
                (item[0] for item in harness.plan._items),
                harness.plan._provider_values(_NOW), strict=True,
            )
        }
        picture = next(row for row in projected[52001]["inbetweening_info"]
                       if row["id"] == 2109501)
        self.assertEqual((picture["is_view"], picture["is_receive"]), (0, 0))

        view_frames = send(
            52014, "p52_pb.cs_52014", {"id": 2109501, "type": 6},
        )
        self.assertEqual(self._decode(52015, view_frames[-1]), {"result": 0})
        reward_frames = send(
            52004, "p52_pb.cs_52004", {"id_list": [2109501]},
        )
        self.assertEqual(self._decode(52005, reward_frames[-1]), {
            "result": 0, "item_list": [{"id": 1, "num": 20}],
        })
        picture_transactions = harness.plan._settings_store.snapshot()["role_transactions"]
        self.assertEqual(
            [(row["kind"], row["target_id"]) for row in picture_transactions],
            [("picture_view", 2109501), ("picture_reward", 2109501)],
        )

        single_frames = send(
            28010, "p28_pb.cs_28010", {"id": 6001},
        )
        self.assertEqual(self._decode(28011, single_frames[-1])["reward_list"], [
            {"id": 12, "num": 10}, {"id": 20002, "num": 1},
        ])
        batch_frames = send(
            28014, "p28_pb.cs_28014", {"id_list": [6002], "type": 6},
        )
        self.assertEqual(self._decode(28015, batch_frames[-1])["reward_list"], [
            {"id": 22, "num": 20}, {"id": 12, "num": 10},
        ])
        box_frames = send(
            28016, "p28_pb.cs_28016",
            {"need_active_point": 20, "activity_pt_id": 1},
        )
        self.assertEqual(self._decode(28017, box_frames[-1])["reward_list"], [
            {"id": 1, "num": 5}, {"id": 2, "num": 500}, {"id": 40301, "num": 50},
        ])
        committed = harness.plan._settings_store.snapshot()
        self.assertEqual(
            [(row["kind"], row["target_id"]) for row in committed["role_transactions"]],
            [("picture_view", 2109501), ("picture_reward", 2109501),
             ("task_reward", 6001), ("task_reward", 6002),
             ("task_activity_reward", 10020)],
        )

        harness.plan._settings_store.close()
        reopened = self._harness(temporary, values, progression=True)
        reopened.plan._base_balances[1] = 100
        reopened.plan._base_sources[1] = 15009
        reopened_settings = reopened.plan._settings_store.snapshot()
        own, balances, sources, row_rewards = reopened.plan._role_projection(
            _NOW, reopened_settings, dict(reopened.plan._base_balances),
            dict(reopened.plan._base_sources),
        )
        self.assertEqual(own["hero_info_list"][0]["hero_base_info"]["id"], 1095)
        self.assertEqual(balances[1], 125)
        self.assertEqual((balances[2], balances[40301]), (510, 50))
        self.assertEqual(sources[1], 15009)
        self.assertEqual(sum(row[0]["num"] for row in row_rewards
                             if row and row[0]["id"] == 1), 25)
        self.assertEqual(task_rewards.project_task_state(
            {row["command"]: row["values"] for row in reopened.plan._seed["records"]},
            reopened_settings, _NOW,
        ).total_exp, 47092)
        reopened_provider = {
            command: value for command, value in zip(
                (item[0] for item in reopened.plan._items),
                reopened.plan._provider_values(_NOW), strict=True,
            )
        }
        final_picture = next(row for row in reopened_provider[52001]["inbetweening_info"]
                             if row["id"] == 2109501)
        self.assertEqual((final_picture["is_view"], final_picture["is_receive"]), (1, 1))
        self.assertEqual(reopened_settings, committed)

        _repeat, repeat_frames = reopened.request(1, 0, 6001)
        self.assertEqual([frame.command for frame in repeat_frames], [28011])
        self.assertEqual(self._decode(28011, repeat_frames[-1]).get("reward_list", []), [])
        self.assertEqual(reopened.plan._settings_store.snapshot(), committed)

    def test_task_batch_rejects_duplicates_cross_type_ids_and_passport_daily_without_disconnect(self):
        cases = (
            ({"id_list": [6002, 6002], "type": 6}, "batch-duplicate-id"),
            ({"id_list": [100014], "type": 6}, "batch-task-unsupported"),
            ({"id_list": [6002], "type": 5}, "batch-task-unsupported"),
        )
        for payload, code in cases:
            temporary = tempfile.TemporaryDirectory()
            self.addCleanup(temporary.cleanup)
            harness = self._harness(temporary, _daily_values())
            before = harness.plan._settings_store.snapshot()
            with self.subTest(code=code):
                self._assert_business_rejection(harness, 28014, payload)
                self.assertEqual(harness.plan._settings_store.snapshot(), before)

    def test_explicit_batch_type_zero_claims_daily_tasks_without_activity_boxes(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _daily_values(points=20)
        harness = self._harness(temporary, values)
        before = harness.plan._settings_store.snapshot()

        encoded = self.codec.encode(
            "p28_pb.cs_28014", {"id_list": [6002], "type": 0},
        )
        self.assertEqual(
            self.codec.decode("p28_pb.cs_28014", encoded),
            {"id_list": [6002], "type": 0},
        )
        _request, frames = harness.request_command(
            28014, 1, 0, {"id_list": [6002], "type": 0},
        )

        self.assertEqual([frame.command for frame in frames], [17023, 28015])
        self.assertEqual(self._decode(28015, frames[-1])["reward_list"], [
            {"id": 22, "num": 20}, {"id": 12, "num": 10},
        ])
        committed = harness.plan._settings_store.snapshot()
        self.assertEqual(committed["revision"], before["revision"] + 1)
        self.assertEqual(committed["role_transactions"], [{
            "kind": "task_reward", "target_id": 6002, "items": [], "timestamp": _NOW,
        }])
        projected = task_rewards.project_task_state(values, committed, _NOW)
        self.assertEqual(projected.point1["active_point"], 40)
        self.assertEqual(projected.point1["get_id_list"], [])

    def test_explicit_batch_type_zero_allows_mixed_supported_task_types(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _passport_weekly_values(assignment_rows=[
            _row(6002, 1), _row(100014, 50000), _row(81006, 50000),
        ])
        values[23009] = {"total_exp": 47072}
        values[12009] = {"user_level": task_rewards.level_for_total_exp(47072)}
        harness = self._harness(temporary, values)

        _request, frames = harness.request_command(
            28014, 1, 0, {"id_list": [6002, 100014, 81006], "type": 0},
        )

        self.assertEqual([frame.command for frame in frames], [17023, 28015])
        self.assertEqual(self._decode(28015, frames[-1])["reward_list"], [
            {"id": 22, "num": 20}, {"id": 12, "num": 10},
            {"id": 35, "num": 40}, {"id": 2, "num": 500}, {"id": 40202, "num": 1},
            {"id": 14, "num": 800},
        ])
        settings = harness.plan._settings_store.snapshot()
        self.assertEqual([row["target_id"] for row in settings["role_transactions"]],
                         [6002, 100014, 81006])
        self.assertTrue(all(row["kind"] == "task_reward"
                            for row in settings["role_transactions"]))

    def test_empty_explicit_batch_type_zero_is_a_noop(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary, _daily_values(points=20))
        before = harness.plan._settings_store.snapshot()
        path = Path(temporary.name) / "settings.json"
        before_bytes = path.read_bytes()

        _request, frames = harness.request_command(
            28014, 1, 0, {"id_list": [], "type": 0},
        )

        self.assertEqual([frame.command for frame in frames], [28015])
        reply = self._decode(28015, frames[-1])
        self.assertEqual(reply["result"], 0)
        self.assertEqual(reply.get("reward_list", []), [])
        self.assertEqual(harness.plan._settings_store.snapshot(), before)
        self.assertEqual(path.read_bytes(), before_bytes)
        self.assertEqual(harness.connection._state, "initialized")

    def test_explicit_batch_type_zero_rejects_invalid_or_ineligible_rows_atomically(self):
        cases = (
            ("unknown", _daily_values(), [999999]),
            ("unseeded", _daily_values(), [6009]),
            ("incomplete", _daily_values(), [6004]),
            ("mixed-incomplete", _daily_values(), [6002, 6004]),
            ("expired", _daily_values(), [6002]),
            ("duplicate", _daily_values(), [6002, 6002]),
        )
        for label, values, ids in cases:
            if label in {"incomplete", "mixed-incomplete"}:
                next(row for row in values[28001]["assignment_list"]
                     if row["id"] == 6004)["progress"] = 4
            if label == "expired":
                next(row for row in values[28001]["assignment_list"]
                     if row["id"] == 6002)["expired_timestamp"] = _NOW - 1
            with self.subTest(case=label):
                temporary = tempfile.TemporaryDirectory()
                self.addCleanup(temporary.cleanup)
                harness = self._harness(temporary, values)
                before = harness.plan._settings_store.snapshot()
                path = Path(temporary.name) / "settings.json"
                before_bytes = path.read_bytes()

                self._assert_business_rejection(
                    harness, 28014, {"id_list": ids, "type": 0},
                )

                self.assertEqual(harness.plan._settings_store.snapshot(), before)
                self.assertEqual(path.read_bytes(), before_bytes)

    def test_explicit_batch_type_zero_rejects_activity_and_expired_passport_tasks(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _daily_values()
        activity_id = 999001
        values[28001]["assignment_list"].append(_row(activity_id, 1))
        with patch.dict(task_rewards.TASK_RULES, {
                activity_id: (5, 1, ((2, 1),), 1),
        }):
            harness = self._harness(temporary, values)
            before = harness.plan._settings_store.snapshot()
            path = Path(temporary.name) / "settings.json"
            before_bytes = path.read_bytes()
            self._assert_business_rejection(
                harness, 28014, {"id_list": [activity_id], "type": 0},
            )

        self.assertEqual(harness.plan._settings_store.snapshot(), before)
        self.assertEqual(path.read_bytes(), before_bytes)

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        expired = _passport_weekly_values(
            assignment_rows=[_row(6002, 1), _row(81006, 50000)],
            end_timestamp=_NOW - 1,
        )
        expired[23009] = {"total_exp": 47072}
        expired[12009] = {"user_level": task_rewards.level_for_total_exp(47072)}
        harness = self._harness(temporary, expired)
        before = harness.plan._settings_store.snapshot()
        path = Path(temporary.name) / "settings.json"
        before_bytes = path.read_bytes()

        self._assert_business_rejection(
            harness, 28014, {"id_list": [6002, 81006], "type": 0},
        )

        self.assertEqual(harness.plan._settings_store.snapshot(), before)
        self.assertEqual(path.read_bytes(), before_bytes)

    def test_activity_box_rejects_unknown_threshold_and_missing_point_provider(self):
        cases = (
            (_daily_values(points=30), {"need_active_point": 25, "activity_pt_id": 1}, "activity-box-unsupported"),
            (_daily_values(points=0), {"need_active_point": 20, "activity_pt_id": 1}, "activity-point-required"),
            (_daily_values(with_point=False), {"need_active_point": 20, "activity_pt_id": 1}, "activity-point-provider"),
        )
        for values, payload, code in cases:
            temporary = tempfile.TemporaryDirectory()
            self.addCleanup(temporary.cleanup)
            harness = self._harness(temporary, values)
            before = harness.plan._settings_store.snapshot()
            with self.subTest(code=code):
                self._assert_business_rejection(harness, 28016, payload)
                self.assertEqual(harness.plan._settings_store.snapshot(), before)

    def test_daily_batch_encoding_failure_is_atomic(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary, _daily_values())
        path = Path(temporary.name) / "settings.json"
        before_bytes = path.read_bytes()
        before = harness.plan._settings_store.snapshot()
        request = ClientFrame(
            28014, 1, 0,
            self.codec.encode("p28_pb.cs_28014", {"id_list": [6002], "type": 6}), 8,
        )
        codec = harness.plan._codec
        original_encode = codec.encode

        def fail_batch_reply(message, values):
            if message == "p28_pb.sc_28015":
                raise CodecError("synthetic response encode failure")
            return original_encode(message, values)

        with patch.object(codec, "encode", side_effect=fail_batch_reply):
            with self.assertRaises(InitializationError) as caught:
                harness.connection._handle_extension_rpc(request)
        self.assertEqual(caught.exception.code, "owned-rpc-response-invalid")
        self.assertEqual(harness.plan._settings_store.snapshot(), before)
        self.assertEqual(path.read_bytes(), before_bytes)
        self.assertEqual((harness.connection._last_request_index,
                          harness.connection._last_ack,
                          harness.connection._highest_server_index,
                          harness.connection._next_server_index), (0, 0, 0, 1))

    def test_daily_batch_stale_revision_and_ledger_limit_leave_claim_uncommitted(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary, _daily_values())
        path = Path(temporary.name) / "settings.json"
        request = ClientFrame(
            28014, 1, 0,
            self.codec.encode("p28_pb.cs_28014", {"id_list": [6001], "type": 6}), 8,
        )
        save_setting = harness.plan._save_setting
        concurrent = {}

        def inject_concurrent_claim(kind, *values):
            if not concurrent:
                harness.plan._settings_store.commit_role_transaction(
                    {"kind": "task_reward", "target_id": 6002,
                     "items": [], "timestamp": _NOW},
                    expected_revision=0,
                )
                concurrent["state"] = harness.plan._settings_store.snapshot()
                concurrent["bytes"] = path.read_bytes()
            return save_setting(kind, *values)

        with patch.object(harness.plan, "_save_setting", side_effect=inject_concurrent_claim):
            frames = harness.connection._handle_extension_rpc(request)
        self.assertEqual(self._decode(28015, frames[-1])["result"], 2)
        self.assertEqual(harness.plan._settings_store.snapshot(), concurrent["state"])
        self.assertEqual(path.read_bytes(), concurrent["bytes"])
        self.assertEqual([row["target_id"] for row in concurrent["state"]["role_transactions"]], [6002])
        self.assertEqual((harness.connection._last_request_index,
                          harness.connection._last_ack,
                          harness.connection._highest_server_index,
                          harness.connection._next_server_index), (1, 0, 1, 2))
        self.assertEqual(harness.connection._state, "initialized")

        limited_dir = tempfile.TemporaryDirectory()
        self.addCleanup(limited_dir.cleanup)
        limited = self._harness(limited_dir, _daily_values())
        limited_store = limited.plan._settings_store
        limited_store.commit_role_transaction(
            {"kind": "task_reward", "target_id": 6002,
             "items": [], "timestamp": _NOW},
            expected_revision=0,
        )
        before = limited_store.snapshot()
        before_bytes = (Path(limited_dir.name) / "settings.json").read_bytes()
        limited_request = ClientFrame(
            28014, 1, 0,
            self.codec.encode("p28_pb.cs_28014", {"id_list": [6001], "type": 6}), 8,
        )
        with patch.object(settings_store, "_MAX_ROLE_TRANSACTIONS", 1):
            limited_frames = limited.connection._handle_extension_rpc(limited_request)
        self.assertEqual(self._decode(28015, limited_frames[-1])["result"], 2)
        self.assertEqual(limited_store.snapshot(), before)
        self.assertEqual((Path(limited_dir.name) / "settings.json").read_bytes(), before_bytes)
        self.assertEqual((limited.connection._last_request_index,
                          limited.connection._last_ack,
                          limited.connection._highest_server_index,
                          limited.connection._next_server_index), (1, 0, 1, 2))
        self.assertEqual(limited.connection._state, "initialized")

    def test_weekly_task_can_be_claimed_past_snapshot_week_until_its_row_expires(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _values()
        values[10503]["next_weekly_refresh_time"] = _NOW - 1
        harness = self._harness(temporary, values)
        _request, frames = harness.request(1, 0, _TASK_ID)
        self.assertEqual(frames[-1].command, 28011)
        self.assertEqual(self._decode(28011, frames[-1])["reward_list"][0],
                         {"id": 35, "num": 40})
        self.assertEqual(harness.plan._settings_store.snapshot()["revision"], 1)

    def test_permanent_wrong_source_and_excluded_equipment_task_return_business_rejection(self):
        cases = (
            (_permanent_values(outside_week=True), _PERMANENT_TASK_ID, {40103: 15009},
             "task-item-source"),
            (_values(), _UNSUPPORTED_EQUIPMENT_TASK_ID, {}, "task-not-supported"),
        )
        for values, task_id, source_overrides, expected_code in cases:
            with self.subTest(task_id=task_id):
                temporary = tempfile.TemporaryDirectory()
                self.addCleanup(temporary.cleanup)
                if task_id == _UNSUPPORTED_EQUIPMENT_TASK_ID:
                    values[28001]["assignment_list"].append(_row(task_id, 1))
                harness = self._harness(temporary, values)
                harness.plan._base_sources.update(source_overrides)
                before_bytes = (Path(temporary.name) / "settings.json").read_bytes()
                self._assert_business_rejection(harness, 28010, {"id": task_id})
                self.assertEqual(harness.plan._settings_store.snapshot()["revision"], 0)
                self.assertEqual((Path(temporary.name) / "settings.json").read_bytes(), before_bytes)

    def test_repeat_claim_is_empty_without_commit_and_old_request_index_is_rejected(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)
        _first, first_frames = harness.request(1, 0, _TASK_ID)
        committed = harness.plan._settings_store.snapshot()

        _repeat, repeated = harness.request(2, first_frames[-1].server_index, _TASK_ID)
        self.assertEqual([(frame.command, frame.index) for frame in repeated], [(28011, 2)])
        repeated_reply = self._decode(28011, repeated[-1])
        self.assertEqual(repeated_reply["result"], 0)
        self.assertEqual(repeated_reply.get("reward_list", []), [])
        self.assertEqual(harness.plan._settings_store.snapshot(), committed)

        old = ClientFrame(28010, 2, repeated[-1].server_index,
                          self.codec.encode("p28_pb.cs_28010", {"id": _TASK_ID}), 8)
        fresh = OwnAccountConnection(harness.plan, _FakeBaseConnection(), "game")
        fresh._state = "initialized"
        fresh._last_request_index = 2
        fresh._last_ack = repeated[-1].server_index
        fresh._highest_server_index = repeated[-1].server_index
        fresh._next_server_index = repeated[-1].server_index + 1
        with self.assertRaises(InitializationError) as caught:
            fresh._handle_extension_rpc(old)
        self.assertEqual(caught.exception.code, "invalid-owned-rpc-request-index")

    def test_ineligible_unseeded_expired_and_overflow_claims_return_business_rejection(self):
        cases = (
            (_values(progress=49999), _TASK_ID, "task-progress-required"),
            (_permanent_values(progress=0), _PERMANENT_TASK_ID, "task-progress-required"),
            (_values(), 999999, "task-not-supported"),
            (_values(task_expiry=_NOW - 1), _TASK_ID, "task-expired"),
            (_permanent_values(expiry=_NOW - 1, outside_week=True),
             _PERMANENT_TASK_ID, "task-expired"),
            (_values(), 100013, "task-not-supported"),
        )
        for values, task_id, expected_code in cases:
            with self.subTest(code=expected_code, task_id=task_id):
                temporary = tempfile.TemporaryDirectory()
                self.addCleanup(temporary.cleanup)
                harness = self._harness(temporary, values)
                path = Path(temporary.name) / "settings.json"
                before_bytes = path.read_bytes()
                before = harness.plan._settings_store.snapshot()
                self._assert_business_rejection(harness, 28010, {"id": task_id})
                self.assertEqual(path.read_bytes(), before_bytes)
                self.assertEqual(harness.plan._settings_store.snapshot(), before)

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        overflow_values = _values()
        overflow_values[28019]["pt_list"][1]["active_point"] = 0xFFFFFFFF - 39
        overflow = self._harness(temporary, overflow_values)
        self._assert_business_rejection(overflow, 28010, {"id": _TASK_ID})
        self.assertEqual(overflow.plan._settings_store.snapshot()["revision"], 0)
        self.assertEqual((overflow.connection._last_request_index,
                          overflow.connection._last_ack,
                          overflow.connection._highest_server_index,
                          overflow.connection._next_server_index), (1, 0, 1, 2))

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        conflict = self._harness(temporary)
        conflict.plan._base_sources[2] = 17009
        self._assert_business_rejection(conflict, 28010, {"id": _TASK_ID})
        self.assertEqual(conflict.plan._settings_store.snapshot()["revision"], 0)
        self.assertEqual((conflict.connection._last_request_index,
                          conflict.connection._last_ack,
                          conflict.connection._highest_server_index,
                          conflict.connection._next_server_index), (1, 0, 1, 2))

    def test_unknown_item_namespace_and_missing_weekly_point_provider_are_rejected(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)
        with patch.dict(task_rewards.ITEM_SOURCES, {49999: 17009}), \
             patch.dict(task_rewards.TASK_RULES, {
                 _TASK_ID: (11, 50000, ((49999, 1),), 0),
             }):
            self._assert_business_rejection(harness, 28010, {"id": _TASK_ID})
        self.assertEqual(harness.plan._settings_store.snapshot()["revision"], 0)

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _values()
        values.pop(28019)
        harness = self._harness(temporary, values)
        before_bytes = (Path(temporary.name) / "settings.json").read_bytes()
        self._assert_business_rejection(harness, 28010, {"id": _TASK_ID})
        self.assertEqual(harness.plan._settings_store.snapshot()["revision"], 0)
        self.assertEqual((Path(temporary.name) / "settings.json").read_bytes(), before_bytes)

    def test_passport_weekly_claim_pays_xp_without_weekly_points_and_replays_once(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _passport_weekly_values(assignment_rows=[
            _row(81006, 50000), _row(100014, 250), _row(_MILESTONE_ID, 1),
        ])
        values[28019]["pt_list"][1]["active_point"] = 75
        harness = self._harness(temporary, values)
        harness.plan._base_balances[14] = 100
        harness.plan._base_sources[14] = 15009

        _request, frames = harness.request(1, 0, 81006)
        self.assertEqual([frame.command for frame in frames], [17023, 28011])
        self.assertEqual(self._decode(17023, frames[0])["normal_items"], [
            {"id": 14, "num": 900},
        ])
        self.assertEqual(self._decode(28011, frames[-1]), {
            "result": 0, "reward_list": [{"id": 14, "num": 800}],
        })
        self.assertNotIn(28007, [frame.command for frame in frames])
        committed = harness.plan._settings_store.snapshot()
        self.assertEqual(committed["role_transactions"], [{
            "kind": "task_reward", "target_id": 81006, "items": [], "timestamp": _NOW,
        }])

        task_state = task_rewards.project_task_state(values, committed, _NOW)
        self.assertEqual(task_state.tasks[81006], _row(81006, 50000, flag=1))
        self.assertEqual(task_state.tasks[100014], _row(100014, 250))
        self.assertEqual(task_state.tasks[_MILESTONE_ID], _row(_MILESTONE_ID, 1))
        self.assertEqual(task_state.point3["active_point"], 75)
        passport_values = deepcopy(values)
        passport_rules.render_passport_overlay(passport_values, committed, _NOW)
        self.assertEqual(passport_values[34031]["weekly_gain_exp"], 800)
        self.assertEqual(passport_values[34031]["pay_level"], 0)

        _repeat, repeated = harness.request(2, frames[-1].server_index, 81006)
        self.assertEqual([frame.command for frame in repeated], [28011])
        repeated_reply = self._decode(28011, repeated[-1])
        self.assertEqual(repeated_reply["result"], 0)
        self.assertEqual(repeated_reply.get("reward_list", []), [])
        self.assertEqual(harness.plan._settings_store.snapshot(), committed)

        harness.plan._settings_store.close()
        reopened = self._harness(temporary, values)
        reopened.plan._base_balances[14] = 100
        reopened.plan._base_sources[14] = 15009
        replayed_passport = deepcopy(values)
        passport_rules.render_passport_overlay(
            replayed_passport, reopened.plan._settings_store.snapshot(), _NOW,
        )
        self.assertEqual(replayed_passport[34031]["weekly_gain_exp"], 800)
        replayed_tasks = task_rewards.project_task_state(
            values, reopened.plan._settings_store.snapshot(), _NOW,
        )
        self.assertEqual(replayed_tasks.tasks[81006]["complete_flag"], 1)

    def test_passport_weekly_batch_is_atomic_and_does_not_claim_activity_boxes(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _passport_weekly_values(assignment_rows=[
            _row(81001, 2), _row(81002, 1), _row(81003, 2),
            _row(100014, 10), _row(_MILESTONE_ID, 1),
        ])
        values[28019]["pt_list"][1]["active_point"] = 100
        harness = self._harness(temporary, values)
        harness.plan._base_balances[14] = 0
        harness.plan._base_sources[14] = 15009

        _request, frames = harness.request_command(
            28014, 1, 0, {"id_list": [81001, 81002], "type": 8},
        )

        self.assertEqual([frame.command for frame in frames], [17023, 28015])
        self.assertEqual(self._decode(28015, frames[-1]), {
            "result": 0,
            "reward_list": [{"id": 14, "num": 1000}, {"id": 14, "num": 1000}],
        })
        self.assertEqual(self._decode(17023, frames[0])["normal_items"], [
            {"id": 14, "num": 2000},
        ])
        self.assertNotIn(28007, [frame.command for frame in frames])
        settings = harness.plan._settings_store.snapshot()
        self.assertEqual([row["target_id"] for row in settings["role_transactions"]],
                         [81001, 81002])
        self.assertTrue(all(row["kind"] == "task_reward"
                            for row in settings["role_transactions"]))
        task_state = task_rewards.project_task_state(values, settings, _NOW)
        self.assertEqual(task_state.point3["active_point"], 100)
        self.assertEqual(task_state.tasks[100014], _row(100014, 10))
        self.assertEqual(task_state.tasks[_MILESTONE_ID], _row(_MILESTONE_ID, 1))

    def test_passport_weekly_claim_uses_adopted_period_after_seed_expiry_and_cold_reopens(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _passport_weekly_values(assignment_rows=[
            _row(81001, 2), _row(81002, 1),
        ], end_timestamp=_NOW - 10)
        values[34031]["pay_level"] = 201
        harness = self._harness(temporary, values)
        harness.plan._base_balances[14] = 0
        harness.plan._base_sources[14] = 15009
        self._adopt_passport_period_before_snapshot_expiry(harness, values)

        _request, frames = harness.request_command(
            28014, 1, 0, {"id_list": [81001], "type": 8},
        )
        self.assertEqual(self._decode(28015, frames[-1]), {
            "result": 0, "reward_list": [{"id": 14, "num": 1000}],
        })
        committed = harness.plan._settings_store.snapshot()
        self.assertEqual(committed["revision"], 3)
        self.assertEqual([row["kind"] for row in committed["role_transactions"]], [
            "passport_period_adopt", "passport_period_free_track", "task_reward",
        ])

        harness.plan._settings_store.close()
        reopened = self._harness(temporary, values)
        reopened.plan._base_balances[14] = 0
        reopened.plan._base_sources[14] = 15009
        _request, cold_frames = reopened.request_command(
            28014, 1, 0, {"id_list": [81002], "type": 8},
        )
        self.assertEqual(self._decode(28015, cold_frames[-1]), {
            "result": 0, "reward_list": [{"id": 14, "num": 1000}],
        })
        self.assertEqual(reopened.plan._settings_store.snapshot()["revision"], 4)

    def test_passport_mixed_batch_repeated_claims_are_noops_and_only_new_rows_commit(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _passport_weekly_values(assignment_rows=[
            _row(71001, 1), _row(81001, 2), _row(81002, 1),
        ], end_timestamp=_NOW - 10)
        values[34031]["pay_level"] = 201
        harness = self._harness(temporary, values)
        harness.plan._base_balances[14] = 0
        harness.plan._base_sources[14] = 15009
        self._adopt_passport_period_before_snapshot_expiry(harness, values)

        _request, first = harness.request_command(
            28014, 1, 0, {"id_list": [71001, 81001], "type": 90001},
        )
        self.assertEqual(self._decode(28015, first[-1])["reward_list"], [
            {"id": 14, "num": 200}, {"id": 14, "num": 1000},
        ])
        committed = harness.plan._settings_store.snapshot()

        _request, repeated = harness.request_command(
            28014, 2, first[-1].server_index,
            {"id_list": [71001, 81001], "type": 90001},
        )
        repeated_reply = self._decode(28015, repeated[-1])
        self.assertEqual(repeated_reply["result"], 0)
        self.assertEqual(repeated_reply.get("reward_list", []), [])
        self.assertEqual(harness.plan._settings_store.snapshot(), committed)

        _request, mixed = harness.request_command(
            28014, 3, repeated[-1].server_index,
            {"id_list": [71001, 81002], "type": 90001},
        )
        self.assertEqual(self._decode(28015, mixed[-1]), {
            "result": 0, "reward_list": [{"id": 14, "num": 1000}],
        })
        after = harness.plan._settings_store.snapshot()
        self.assertEqual(after["revision"], committed["revision"] + 1)
        self.assertEqual([row["target_id"] for row in after["role_transactions"]
                          if row["kind"] == "task_reward"], [71001, 81001, 81002])

    def test_passport_mixed_batch_rejects_invalid_tail_without_claiming_repeat_prefix(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _passport_weekly_values(assignment_rows=[_row(71001, 1)])
        harness = self._harness(temporary, values)
        harness.plan._base_balances[14] = 0
        harness.plan._base_sources[14] = 15009
        _request, first = harness.request_command(
            28014, 1, 0, {"id_list": [71001], "type": 90001},
        )
        committed = harness.plan._settings_store.snapshot()
        path = Path(temporary.name) / "settings.json"
        before_bytes = path.read_bytes()

        _request, rejected = harness.request_command(
            28014, 2, first[-1].server_index,
            {"id_list": [71001, 999999], "type": 90001},
        )

        self.assertEqual(self._decode(28015, rejected[-1]), {"result": 2})
        self.assertEqual(harness.plan._settings_store.snapshot(), committed)
        self.assertEqual(path.read_bytes(), before_bytes)

    def test_passport_owner_period_batch_failure_keeps_the_whole_claim_atomic(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _passport_weekly_values(assignment_rows=[
            _row(81001, 2), _row(81002, 1, expiry=_NOW - 1),
        ], end_timestamp=_NOW - 10)
        values[34031]["pay_level"] = 201
        harness = self._harness(temporary, values)
        harness.plan._base_balances[14] = 0
        harness.plan._base_sources[14] = 15009
        self._adopt_passport_period_before_snapshot_expiry(harness, values)
        before = harness.plan._settings_store.snapshot()
        path = Path(temporary.name) / "settings.json"
        before_bytes = path.read_bytes()

        self._assert_business_rejection(
            harness, 28014, {"id_list": [81001, 81002], "type": 8},
        )

        self.assertEqual(harness.plan._settings_store.snapshot(), before)
        self.assertEqual(path.read_bytes(), before_bytes)

    def test_passport_mixed_type_claims_daily_and_weekly_atomically(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _passport_weekly_values(assignment_rows=[
            _row(71001, 1), _row(81001, 2), _row(6001, 1),
        ])
        harness = self._harness(temporary, values)
        harness.plan._base_balances[14] = 0
        harness.plan._base_sources[14] = 15009
        before = harness.plan._settings_store.snapshot()
        _request, frames = harness.request_command(
            28014, 1, 0, {"id_list": [71001, 81001], "type": 90001},
        )
        self.assertEqual([frame.command for frame in frames], [17023, 28015])
        self.assertEqual(self._decode(28015, frames[-1])["result"], 0)
        self.assertEqual(self._decode(17023, frames[0])["normal_items"], [{"id": 14, "num": 1200}])
        state = harness.plan._settings_store.snapshot()
        self.assertEqual(state["revision"], before["revision"] + 1)
        self.assertEqual([x["target_id"] for x in state["role_transactions"]], [71001, 81001])
        projected = task_rewards.project_task_state(values, state, _NOW)
        self.assertEqual(projected.tasks[6001]["complete_flag"], 0)
        self.assertEqual(projected.point1["active_point"], 0)
        self.assertEqual(projected.point3["active_point"], 0)

    def test_passport_mixed_type_rejects_ordinary_daily_without_partial_claim(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _passport_weekly_values(assignment_rows=[_row(71001, 1), _row(6001, 1)])
        harness = self._harness(temporary, values)
        before = harness.plan._settings_store.snapshot()
        _request, frames = harness.request_command(
            28014, 1, 0, {"id_list": [71001, 6001], "type": 90001},
        )
        self.assertEqual(self._decode(28015, frames[-1])["result"], 2)
        self.assertEqual(harness.plan._settings_store.snapshot(), before)
        self.assertEqual(harness.connection._state, "initialized")

    def test_passport_mixed_empty_list_is_noop_and_requires_active_season(self):
        for expired in (False, True):
            with self.subTest(expired=expired):
                temporary = tempfile.TemporaryDirectory()
                self.addCleanup(temporary.cleanup)
                values = _passport_weekly_values(assignment_rows=[_row(71001, 1)])
                if expired:
                    values[34031]["end_timestamp"] = _NOW - 1
                harness = self._harness(temporary, values)
                before = harness.plan._settings_store.snapshot()
                _request, frames = harness.request_command(
                    28014, 1, 0, {"id_list": [], "type": 90001},
                )
                self.assertEqual(self._decode(28015, frames[-1])["result"], 2 if expired else 0)
                self.assertEqual(harness.plan._settings_store.snapshot(), before)
                self.assertEqual(harness.connection._state, "initialized")

    def test_passport_weekly_empty_batch_accepts_codec_omitted_id_list_as_noop(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _passport_weekly_values(assignment_rows=[_row(81006, 0)])
        harness = self._harness(temporary, values)
        before = harness.plan._settings_store.snapshot()
        encoded = self.codec.encode(
            "p28_pb.cs_28014", {"id_list": [], "type": 8},
        )
        self.assertEqual(
            self.codec.decode("p28_pb.cs_28014", encoded), {"type": 8},
        )
        frame = ClientFrame(28014, 1, 0, encoded, 8)

        frames = harness.connection._handle_extension_rpc(frame)

        self.assertEqual([result.command for result in frames], [28015])
        reply = self._decode(28015, frames[-1])
        self.assertEqual(reply["result"], 0)
        self.assertEqual(reply.get("reward_list", []), [])
        self.assertEqual(harness.plan._settings_store.snapshot(), before)
        self.assertEqual(harness.connection._state, "initialized")
        self.assertEqual((harness.connection._last_request_index,
                          harness.connection._last_ack,
                          harness.connection._highest_server_index,
                          harness.connection._next_server_index), (1, 0, 1, 2))

    def test_passport_weekly_empty_batch_still_requires_current_season(self):
        cases = (
            ("expired", {"end_timestamp": _NOW - 1}),
            ("inactive", {"is_start": 0}),
            ("wrong-season", {"battlepass_list_id": 20034}),
        )
        for label, changes in cases:
            with self.subTest(gate=label):
                temporary = tempfile.TemporaryDirectory()
                self.addCleanup(temporary.cleanup)
                values = _passport_weekly_values(assignment_rows=[_row(81006, 0)])
                values[34031].update(changes)
                harness = self._harness(temporary, values)
                before = harness.plan._settings_store.snapshot()
                path = Path(temporary.name) / "settings.json"
                before_bytes = path.read_bytes()
                encoded = self.codec.encode(
                    "p28_pb.cs_28014", {"id_list": [], "type": 8},
                )
                self.assertEqual(
                    self.codec.decode("p28_pb.cs_28014", encoded), {"type": 8},
                )
                request = ClientFrame(28014, 1, 0, encoded, 8)

                frames = harness.connection._handle_extension_rpc(request)

                self.assertEqual([frame.command for frame in frames], [28015])
                reply = self._decode(28015, frames[-1])
                self.assertEqual(reply["result"], 2)
                self.assertEqual(reply.get("reward_list", []), [])
                self.assertEqual(harness.plan._settings_store.snapshot(), before)
                self.assertEqual(path.read_bytes(), before_bytes)
                self.assertEqual(harness.connection._state, "initialized")
                self.assertEqual((harness.connection._last_request_index,
                                  harness.connection._last_ack,
                                  harness.connection._highest_server_index,
                                  harness.connection._next_server_index), (1, 0, 1, 2))

    def test_passport_weekly_batch_failure_keeps_session_and_does_not_commit_first_task(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _passport_weekly_values(assignment_rows=[
            _row(81001, 2), _row(81002, 1, expiry=_NOW - 1),
        ])
        harness = self._harness(temporary, values)
        before = harness.plan._settings_store.snapshot()
        path = Path(temporary.name) / "settings.json"
        before_bytes = path.read_bytes()

        self._assert_business_rejection(
            harness, 28014, {"id_list": [81001, 81002], "type": 8},
        )

        self.assertEqual(harness.plan._settings_store.snapshot(), before)
        self.assertEqual(path.read_bytes(), before_bytes)
        _request, frames = harness.request(2, 1, 81001)
        self.assertEqual([frame.command for frame in frames], [17023, 28011])
        self.assertEqual(self._decode(28011, frames[-1])["reward_list"], [
            {"id": 14, "num": 1000},
        ])
        self.assertEqual([row["target_id"] for row in
                          harness.plan._settings_store.snapshot()["role_transactions"]],
                         [81001])

    def test_passport_weekly_claim_requires_the_current_active_season_window(self):
        cases = (
            ("missing", None),
            ("old-list", {"list_id": 20034}),
            ("inactive", {"is_start": 0}),
            ("before-start", {"start_timestamp": _NOW + 1,
                               "end_timestamp": _NOW + 10000}),
            ("expired", {"start_timestamp": _NOW - 1000,
                          "end_timestamp": _NOW - 1}),
        )
        for label, changes in cases:
            with self.subTest(gate=label):
                temporary = tempfile.TemporaryDirectory()
                self.addCleanup(temporary.cleanup)
                values = _passport_weekly_values(assignment_rows=[_row(81006, 50000)])
                if changes is None:
                    values.pop(34031)
                else:
                    if "list_id" in changes:
                        values[34031]["battlepass_list_id"] = changes["list_id"]
                    values[34031].update({
                        key: value for key, value in changes.items() if key != "list_id"
                    })
                harness = self._harness(temporary, values)
                before = harness.plan._settings_store.snapshot()
                self._assert_business_rejection(harness, 28010, {"id": 81006})
                self.assertEqual(harness.plan._settings_store.snapshot(), before)

    def test_passport_weekly_batch_response_encoding_failure_is_atomic(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _passport_weekly_values(assignment_rows=[_row(81001, 2)])
        harness = self._harness(temporary, values)
        path = Path(temporary.name) / "settings.json"
        before_bytes = path.read_bytes()
        before = harness.plan._settings_store.snapshot()
        request = ClientFrame(
            28014, 1, 0,
            self.codec.encode("p28_pb.cs_28014", {"id_list": [81001], "type": 8}), 8,
        )
        codec = harness.plan._codec
        original_encode = codec.encode

        def fail_weekly_batch_reply(message, payload):
            if message == "p28_pb.sc_28015":
                raise CodecError("synthetic passport weekly encode failure")
            return original_encode(message, payload)

        with patch.object(codec, "encode", side_effect=fail_weekly_batch_reply):
            with self.assertRaises(InitializationError) as caught:
                harness.connection._handle_extension_rpc(request)

        self.assertEqual(caught.exception.code, "owned-rpc-response-invalid")
        self.assertEqual(harness.plan._settings_store.snapshot(), before)
        self.assertEqual(path.read_bytes(), before_bytes)
        self.assertEqual((harness.connection._last_request_index,
                          harness.connection._last_ack,
                          harness.connection._highest_server_index,
                          harness.connection._next_server_index), (0, 0, 0, 1))

    def test_passport_weekly_batch_stale_revision_returns_business_rejection(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _passport_weekly_values(assignment_rows=[
            _row(81001, 2), _row(81002, 1),
        ])
        harness = self._harness(temporary, values)
        path = Path(temporary.name) / "settings.json"
        request = ClientFrame(
            28014, 1, 0,
            self.codec.encode("p28_pb.cs_28014", {"id_list": [81001], "type": 8}), 8,
        )
        original_save = harness.plan._save_setting
        concurrent = {}

        def inject_concurrent_claim(kind, *setting_values):
            if not concurrent:
                harness.plan._settings_store.commit_role_transaction(
                    {"kind": "task_reward", "target_id": 81002,
                     "items": [], "timestamp": _NOW},
                    expected_revision=0,
                )
                concurrent["snapshot"] = harness.plan._settings_store.snapshot()
                concurrent["bytes"] = path.read_bytes()
            return original_save(kind, *setting_values)

        with patch.object(harness.plan, "_save_setting", side_effect=inject_concurrent_claim):
            frames = harness.connection._handle_extension_rpc(request)

        self.assertEqual([frame.command for frame in frames], [28015])
        self.assertEqual(self._decode(28015, frames[-1])["result"], 2)
        self.assertEqual(harness.plan._settings_store.snapshot(), concurrent["snapshot"])
        self.assertEqual(path.read_bytes(), concurrent["bytes"])
        self.assertEqual([row["target_id"] for row in
                          concurrent["snapshot"]["role_transactions"]], [81002])
        self.assertEqual(harness.connection._state, "initialized")
        self.assertEqual((harness.connection._last_request_index,
                          harness.connection._last_ack,
                          harness.connection._highest_server_index,
                          harness.connection._next_server_index), (1, 0, 1, 2))

    def test_atomic_replace_failure_leaves_no_claim_and_same_request_retries_once(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)
        path = Path(temporary.name) / "settings.json"
        request = ClientFrame(28010, 1, 0,
                              self.codec.encode("p28_pb.cs_28010", {"id": _TASK_ID}), 8)
        before_bytes = path.read_bytes()
        before_state = harness.plan._settings_store.snapshot()
        with patch("v5_server.business.h07_settings_store.os.replace",
                   side_effect=OSError("synthetic write failure")):
            with self.assertRaises(InitializationError) as caught:
                harness.connection._handle_extension_rpc(request)
        self.assertEqual(caught.exception.code, "settings-store-io-error")
        self.assertEqual(path.read_bytes(), before_bytes)
        self.assertEqual(harness.plan._settings_store.snapshot(), before_state)
        self.assertEqual((harness.connection._last_request_index,
                          harness.connection._last_ack,
                          harness.connection._highest_server_index,
                          harness.connection._next_server_index), (0, 0, 0, 1))

        frames = harness.connection._handle_extension_rpc(request)
        self.assertEqual([frame.command for frame in frames], [28007, 17023, 28011])
        self.assertEqual(harness.plan._settings_store.snapshot()["revision"], 1)
        self.assertEqual(len(harness.plan._settings_store.snapshot()["role_transactions"]), 1)


if __name__ == "__main__":
    unittest.main()
