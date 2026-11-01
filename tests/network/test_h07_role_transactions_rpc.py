from __future__ import annotations

from copy import deepcopy
from contextlib import ExitStack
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

from v5_server.business import h07_role_transactions as role_transactions
from v5_server.business import h07_settings_store as settings_store
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import (
    InitializationError,
    OwnAccountConnection,
)
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame


_HERO_ID = 1095
_NOW = 1_800_000_000
_FIRST_TIME = 1_700_000_000
_SECOND_TIME = 1_700_000_001
_SCHEMA_PATH = (
    Path(__file__).resolve().parents[2]
    / "v5_server"
    / "artifacts"
    / "app307-resource321-static"
    / "schema.json"
)


def _values(*, unlock=1, level=1, exp=0, mood=3):
    own = {
        "hero_info_list": [
            {
                "hero_base_info": {
                    "id": _HERO_ID,
                    "level": 0,
                    "star": 0,
                    "exp": 0,
                    "weapon": {"exp": 0, "breakthrough": 0, "servant_uid": 7001},
                    "using_skin": 0,
                    "break_level": 0,
                    "weapon_module_level": 0,
                    "battle_using_skin": 0,
                },
                "unlock": unlock,
                "clear_times": 0,
                "weapon_module_assignment": 0,
                "trust": {
                    "level": level,
                    "exp": exp,
                    "mood": mood,
                    "relation": {},
                },
                "unlocked_skin": [
                    {"skin_id": _HERO_ID, "time": 0},
                    {"skin_id": _HERO_ID + 1, "time": 0},
                ],
                "equip": [{"pos": 1, "equip_id": 9001}],
            }
        ],
        "archives": [{"archive_id": _HERO_ID, "exp": 1000}],
    }
    return {14009: own}


def _upgrade_values():
    values = _values(exp=1500)
    values[47003] = {
        "hero_teaching_list": [
            {
                "hero_id": _HERO_ID,
                "stage_list": [{"id": 4031095, "clear_times": 1}],
            }
        ]
    }
    values[58001] = {
        "backhome_hero": [
            {"archives_id": _HERO_ID, "total_feed_times": 1}
        ]
    }
    return values


def _gift(kind, item_id, num, timestamp):
    return {
        "kind": kind,
        "target_id": _HERO_ID,
        "items": [{"id": item_id, "num": num}],
        "timestamp": timestamp,
    }


def _allowed_role_targets(own):
    return role_transactions.allowed_role_targets(own)


def _project_role_transactions(values, settings, now, balances, sources, **kwargs):
    return role_transactions.project_role_transactions(
        values, settings, now, balances, sources, **kwargs
    )


class _FakeBaseConnection:
    state = "authenticated"
    events = ()


class _RoleTransactionPlan:
    def __init__(self, path, codec, values):
        self._codec = codec
        self._now_value = _NOW
        self._values = deepcopy(values)
        self._seed = {"records": [{"command": command, "values": deepcopy(value)}
                                  for command, value in values.items()]}
        self._base_balances = {50048: 64, 30013: 645}
        self._base_sources = {50048: 17009, 30013: 17009}
        own = self._values[14009]
        self._role_transactions_enabled = True
        self._content = {"starter": {"skin_id": 1}}
        self._settings_store = settings_store.SettingsStore(
            path,
            binding={
                "session_config_sha256": "1" * 64,
                "seed_sha256": "2" * 64,
                "content_config_sha256": "3" * 64,
            },
            allowed_skins={},
            allowed_scenes=set(),
            allowed_bgm=set(),
            allowed_role_targets=_allowed_role_targets(own),
            allowed_role_item_ids=set(self._base_balances),
            enable_daily_sign=True,
            allowed_daily_sign_reward_ids=set(),
            enable_continuous_rewards=True,
            allowed_seven_day_reward_ids=set(),
            allowed_month_card_reward_ids=set(),
            enable_role_transactions=True,
        )

    def _now(self):
        return self._now_value

    def _daily_sign_snapshot(self, now, settings, *, include_role_transactions=True):
        return (
            None,
            [],
            dict(self._base_balances),
            dict(self._base_sources),
        )

    def _role_projection(self, now, settings, balances, sources, **kwargs):
        try:
            return _project_role_transactions(
                self._values, settings, now, balances, sources, **kwargs
            )
        except ValueError as error:
            raise InitializationError(str(error)) from None

    def _save_setting(self, kind, *values):
        if kind != "role_transaction":
            raise AssertionError(f"unexpected setting kind: {kind}")
        transaction, revision = values
        try:
            self._settings_store.commit_role_transaction(
                transaction, expected_revision=revision
            )
        except settings_store.SettingsStoreError as error:
            raise InitializationError(error.code) from None


class _RoleRpcHarness:
    def __init__(self, path, codec, values):
        self.plan = _RoleTransactionPlan(path, codec, values)
        self.connection = OwnAccountConnection(
            self.plan, _FakeBaseConnection(), "game"
        )
        self.connection._state = "initialized"

    def request(self, command, index, server_index, values):
        body = self.plan._codec.encode(
            f"p{command // 1000}_pb.cs_{command}", values
        )
        frame = ClientFrame(command, index, server_index, body, 8)
        return frame, self.connection._handle_extension_rpc(frame)


class H07RoleTransactionsProjectionTests(unittest.TestCase):
    def test_supported_unlocked_hero_is_exposed_as_role_target(self):
        targets = _allowed_role_targets(_values()[14009])
        self.assertEqual(targets["trust_gift"], {_HERO_ID})
        self.assertEqual(targets["trust_upgrade"], {_HERO_ID})
        self.assertEqual(targets["favor_gift"], {_HERO_ID})

    def test_gifts_replay_deterministically_without_mutating_inputs(self):
        values = _values()
        settings = {
            "role_transactions": [
                _gift("trust_gift", 50048, 5, _FIRST_TIME),
                _gift("trust_gift", 30013, 14, _SECOND_TIME),
            ]
        }
        balances = {50048: 64, 30013: 645}
        sources = {50048: 17009, 30013: 17009}
        original = deepcopy((values, settings, balances, sources))

        first_gift = _project_role_transactions(
            values,
            {"role_transactions": [settings["role_transactions"][0]]},
            _NOW,
            balances,
            sources,
        )
        self.assertEqual(first_gift[0]["hero_info_list"][0]["trust"]["exp"], 130)
        self.assertEqual(first_gift[1], {50048: 59, 30013: 645})

        first = _project_role_transactions(values, settings, _NOW, balances, sources)
        second = _project_role_transactions(values, settings, _NOW, balances, sources)

        own, final_balances, final_sources, row_rewards = first
        hero = own["hero_info_list"][0]
        self.assertEqual(hero["trust"], {
            "level": 1,
            "exp": 1500,
            "mood": 3,
            "relation": {},
        })
        self.assertEqual(final_balances, {50048: 59, 30013: 631})
        self.assertEqual(final_sources, sources)
        self.assertEqual(row_rewards, [[], []])
        self.assertEqual(second, first)
        self.assertEqual((values, settings, balances, sources), original)

    def test_permanent_task_transaction_replays_outside_snapshot_week(self):
        from v5_server.business import h07_task_rewards as task_rules

        values = _values()
        values[28001] = {"assignment_list": [
            {"id": 202501, "progress": 1, "complete_flag": 0, "expired_timestamp": 0},
            {"id": 120002, "progress": 1, "complete_flag": 0, "expired_timestamp": 0},
        ]}
        values[10503] = {
            "timestamp": _FIRST_TIME,
            "next_weekly_refresh_time": _FIRST_TIME + 100,
        }
        transaction = {
            "kind": "task_reward", "target_id": 202501, "items": [], "timestamp": _NOW,
        }
        settings = {"role_transactions": [transaction]}
        balances = {2: 10}
        sources = {2: 15009}
        original = deepcopy((values, settings, balances, sources))

        own, projected, projected_sources, row_rewards = role_transactions.project_role_transactions(
            values, settings, _NOW, balances, sources,
        )

        self.assertEqual(own["hero_info_list"][0]["hero_base_info"]["id"], _HERO_ID)
        self.assertEqual(projected, {1: 150, 2: 30010, 40103: 20})
        self.assertEqual(projected_sources, {1: 15009, 2: 15009, 40103: 17009})
        self.assertEqual(row_rewards, [[
            {"id": 1, "num": 150}, {"id": 40103, "num": 20}, {"id": 2, "num": 30000},
        ]])
        tasks = task_rules.projected_task_state(values, settings)
        self.assertEqual(tasks[202501]["complete_flag"], 1)
        self.assertEqual(tasks[120002], {
            "id": 120002, "progress": 1, "complete_flag": 0, "expired_timestamp": 0,
        })
        self.assertEqual((values, settings, balances, sources), original)

        weekly_values = deepcopy(values)
        weekly_values[28001]["assignment_list"] = [
            {"id": 100014, "progress": 50000, "complete_flag": 0, "expired_timestamp": 0},
        ]
        weekly_values[28019] = {"pt_list": [
            {"activity_pt_id": 3, "active_point": 0, "get_id_list": []},
        ]}
        weekly_settings = {"role_transactions": [{
            "kind": "task_reward", "target_id": 100014, "items": [], "timestamp": _NOW,
        }]}
        current = task_rules.project_task_state(weekly_values, {"role_transactions": []}, _NOW)
        self.assertEqual(current.tasks[100014]["progress"], 0)
        with self.assertRaisesRegex(ValueError, "task-progress-required"):
            role_transactions.project_role_transactions(
                weekly_values, weekly_settings, _NOW, {2: 0, 35: 0, 40202: 0},
                {2: 15009, 35: 15009, 40202: 17009},
            )

    def test_insufficient_inventory_rejects_without_mutating_inputs(self):
        values = _values()
        settings = {
            "role_transactions": [_gift("trust_gift", 50048, 5, _FIRST_TIME)]
        }
        balances = {50048: 4}
        sources = {50048: 17009}
        original = deepcopy((values, settings, balances, sources))

        with self.assertRaisesRegex(ValueError, "role-gift-inventory-insufficient"):
            _project_role_transactions(values, settings, _NOW, balances, sources)

        self.assertEqual((values, settings, balances, sources), original)

    def test_locked_hero_unknown_gift_and_full_experience_fail_closed(self):
        cases = (
            (
                _values(unlock=0),
                _gift("trust_gift", 50048, 1, _FIRST_TIME),
                "role-transaction-hero-not-owned",
            ),
            (
                _values(),
                _gift("trust_gift", 0xFFFFFFFF, 1, _FIRST_TIME),
                None,
            ),
            (
                _values(exp=1500),
                _gift("trust_gift", 50048, 1, _FIRST_TIME),
                None,
            ),
        )
        for values, transaction, expected_error in cases:
            with self.subTest(expected_error=expected_error, values=values):
                settings = {"role_transactions": [transaction]}
                balances = {50048: 1, 0xFFFFFFFF: 1}
                original = deepcopy((values, settings, balances))
                with self.assertRaises(ValueError) as caught:
                    _project_role_transactions(
                        values, settings, _NOW, balances, {}
                    )
                if expected_error is not None:
                    self.assertEqual(str(caught.exception), expected_error)
                self.assertEqual((values, settings, balances), original)

    def test_future_transaction_timestamp_is_rejected(self):
        values = _values()
        settings = {
            "role_transactions": [_gift("trust_gift", 50048, 1, _NOW + 1)]
        }
        balances = {50048: 1}

        with self.assertRaisesRegex(ValueError, "role-transaction-time-invalid"):
            _project_role_transactions(values, settings, _NOW, balances, {})

    def test_upgrade_without_known_conditions_rejects_without_rewards(self):
        values = _values()
        settings = {
            "role_transactions": [
                {
                    "kind": "trust_upgrade",
                    "target_id": _HERO_ID,
                    "items": [],
                    "timestamp": _FIRST_TIME,
                }
            ]
        }
        balances = {50048: 64, 30013: 645}
        sources = dict(balances)
        original = deepcopy((values, settings, balances, sources))

        with self.assertRaises(ValueError):
            _project_role_transactions(values, settings, _NOW, balances, sources)

        self.assertEqual((values, settings, balances, sources), original)


class H07RoleTransactionsRpcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _decode(self, command, frame):
        return self.codec.decode(f"p{command // 1000}_pb.sc_{command}", frame.body)

    def test_favor_gift_updates_affection_achievement_live_and_after_cold_replay(self):
        with tempfile.TemporaryDirectory() as directory, ExitStack() as cleanup:
            values = _values()
            values[14009]["archives"][0]["exp"] = 90
            values[10503] = {"timestamp": _NOW - 1}
            values[53001] = {"achievement_list": [
                {"id": 11801, "progress": 0, "complete_flag": 0, "achieve_time": 0},
            ]}
            harness = _RoleRpcHarness(Path(directory) / 'settings.json', self.codec, values)
            cleanup.callback(harness.plan._settings_store.close)
            _request, frames = harness.request(14100, 1, 0, {
                "archive_id": _HERO_ID, "gift_list": [{"id": 50048, "num": 1}],
            })
            self.assertEqual([frame.command for frame in frames], [17023, 53003, 14101])
            update = self._decode(53003, frames[1])["achievement_progress"][0]
            self.assertEqual((update['id'], update['progress'], update['achieve_time']), (11801, 1, _NOW))
            overlays = {}
            harness.plan._role_projection(_NOW + 10, harness.plan._settings_store.snapshot(),
                                         harness.plan._base_balances, harness.plan._base_sources,
                                         provider_overlays=overlays, provider_commands={53001})
            self.assertEqual(overlays[53001]['achievement_list'][0], update)

    def test_trust_gifts_commit_in_wire_order_and_replay_after_reopen(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "settings.json"
        harness = _RoleRpcHarness(path, self.codec, _values())
        self.addCleanup(harness.plan._settings_store.close)

        first_request, first = harness.request(
            73012,
            1,
            0,
            {"hero_id": _HERO_ID, "item_list": [{"id": 50048, "num": 5}]},
        )
        self.assertEqual(
            [(frame.command, frame.index, frame.server_index) for frame in first],
            [(17023, 0, 1), (14007, 0, 2), (73013, 1, 3)],
        )
        self.assertEqual(
            self._decode(17023, first[0])["normal_items"],
            [{"id": 50048, "num": 59}],
        )
        pushed_hero = self._decode(14007, first[1])["hero"]
        self.assertIn("hero_base_info", pushed_hero)
        self.assertNotIn("base_info", pushed_hero)
        self.assertEqual(pushed_hero["trust"]["exp"], 130)
        self.assertEqual(self._decode(73013, first[-1])["result"], 0)

        _second_request, second = harness.request(
            73012,
            2,
            first[-1].server_index,
            {"hero_id": _HERO_ID, "item_list": [{"id": 30013, "num": 14}]},
        )
        self.assertEqual(
            [(frame.command, frame.index, frame.server_index) for frame in second],
            [(17023, 0, 4), (14007, 0, 5), (73013, 2, 6)],
        )
        self.assertEqual(
            self._decode(17023, second[0])["normal_items"],
            [{"id": 30013, "num": 631}],
        )
        pushed_hero = self._decode(14007, second[1])["hero"]
        self.assertEqual(pushed_hero["trust"]["exp"], 1500)
        self.assertEqual(self._decode(73013, second[-1])["result"], 0)

        before_duplicate = harness.plan._settings_store.snapshot()
        cursor_before_duplicate = (
            harness.connection._last_request_index,
            harness.connection._last_ack,
            harness.connection._highest_server_index,
            harness.connection._next_server_index,
        )
        duplicate_request = ClientFrame(
            first_request.command,
            first_request.index,
            second[-1].server_index,
            first_request.body,
            first_request.marker,
        )
        with self.assertRaises(InitializationError) as caught:
            harness.connection._handle_extension_rpc(duplicate_request)
        self.assertEqual(caught.exception.code, "invalid-owned-rpc-request-index")
        self.assertEqual(harness.plan._settings_store.snapshot(), before_duplicate)
        self.assertEqual(
            (
                harness.connection._last_request_index,
                harness.connection._last_ack,
                harness.connection._highest_server_index,
                harness.connection._next_server_index,
            ),
            cursor_before_duplicate,
        )

        harness.plan._settings_store.close()
        reopened = _RoleRpcHarness(path, self.codec, _values())
        self.addCleanup(reopened.plan._settings_store.close)
        reopened_settings = reopened.plan._settings_store.snapshot()
        self.assertEqual(reopened_settings["revision"], 2)
        self.assertEqual(len(reopened_settings["role_transactions"]), 2)
        own, balances, _sources, _rewards = reopened.plan._role_projection(
            _NOW,
            reopened_settings,
            reopened.plan._base_balances,
            reopened.plan._base_sources,
        )
        self.assertEqual(own["hero_info_list"][0]["trust"]["exp"], 1500)
        self.assertEqual(balances, {50048: 59, 30013: 631})
        reopened.plan._settings_store.close()

    def test_failed_store_write_preserves_request_and_server_cursors(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "settings.json"
        harness = _RoleRpcHarness(path, self.codec, _values())
        self.addCleanup(harness.plan._settings_store.close)
        request_body = self.codec.encode(
            "p73_pb.cs_73012",
            {"hero_id": _HERO_ID, "item_list": [{"id": 50048, "num": 5}]},
        )
        request = ClientFrame(73012, 1, 0, request_body, 8)
        before_bytes = path.read_bytes()
        before_state = harness.plan._settings_store.snapshot()
        before_cursors = (
            harness.connection._last_request_index,
            harness.connection._last_ack,
            harness.connection._highest_server_index,
            harness.connection._next_server_index,
        )

        with patch(
            "v5_server.business.h07_settings_store.os.replace",
            side_effect=OSError("synthetic write failure"),
        ):
            with self.assertRaises(InitializationError) as caught:
                harness.connection._handle_extension_rpc(request)
        self.assertEqual(caught.exception.code, "settings-store-io-error")
        self.assertEqual(path.read_bytes(), before_bytes)
        self.assertEqual(harness.plan._settings_store.snapshot(), before_state)
        self.assertEqual(
            (
                harness.connection._last_request_index,
                harness.connection._last_ack,
                harness.connection._highest_server_index,
                harness.connection._next_server_index,
            ),
            before_cursors,
        )

        retry = harness.connection._handle_extension_rpc(request)
        self.assertEqual(
            [(frame.command, frame.index, frame.server_index) for frame in retry],
            [(17023, 0, 1), (14007, 0, 2), (73013, 1, 3)],
        )
        self.assertEqual(harness.plan._settings_store.snapshot()["revision"], 1)
        harness.plan._settings_store.close()

    def test_trust_upgrade_commits_reward_and_replays_without_duplicate_award(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "settings.json"
        values = _upgrade_values()
        harness = _RoleRpcHarness(path, self.codec, values)
        self.addCleanup(harness.plan._settings_store.close)
        harness.plan._base_balances[1] = 1365
        harness.plan._base_sources[1] = 15009

        request, frames = harness.request(73014, 1, 0, {"hero_id": _HERO_ID})
        self.assertEqual(
            [(frame.command, frame.index, frame.server_index) for frame in frames],
            [(17023, 0, 1), (71113, 0, 2), (73015, 1, 3)],
        )
        self.assertNotIn(14007, [frame.command for frame in frames])
        self.assertEqual(self._decode(71113, frames[1]), {
            "archive_id": _HERO_ID, "index_list": [1],
        })
        self.assertEqual(
            self._decode(17023, frames[0])["normal_items"],
            [{"id": 1, "num": 1415}],
        )
        self.assertEqual(
            self._decode(73015, frames[-1]),
            {"result": 0, "reward_list": [{"id": 1, "num": 50}]},
        )
        committed = harness.plan._settings_store.snapshot()
        self.assertEqual(committed["revision"], 1)
        self.assertEqual(
            committed["role_transactions"],
            [{
                "kind": "trust_upgrade",
                "target_id": _HERO_ID,
                "items": [],
                "timestamp": _NOW,
            }],
        )

        before_duplicate = harness.plan._settings_store.snapshot()
        duplicate = ClientFrame(
            request.command,
            request.index,
            frames[-1].server_index,
            request.body,
            request.marker,
        )
        with self.assertRaises(InitializationError) as caught:
            harness.connection._handle_extension_rpc(duplicate)
        self.assertEqual(caught.exception.code, "invalid-owned-rpc-request-index")
        self.assertEqual(harness.plan._settings_store.snapshot(), before_duplicate)

        # Exercise the next request index from the successful response cursor on
        # a fresh connection, since a rejected RPC marks its connection failed.
        next_connection = OwnAccountConnection(
            harness.plan, _FakeBaseConnection(), "game"
        )
        next_connection._state = "initialized"
        next_connection._last_request_index = 1
        next_connection._last_ack = frames[-1].server_index
        next_connection._highest_server_index = frames[-1].server_index
        next_connection._next_server_index = frames[-1].server_index + 1
        next_body = self.codec.encode("p73_pb.cs_73014", {"hero_id": _HERO_ID})
        next_request = ClientFrame(
            73014, 2, frames[-1].server_index, next_body, 8
        )
        with self.assertRaises(InitializationError) as caught:
            next_connection._handle_extension_rpc(next_request)
        self.assertEqual(caught.exception.code, "trust-exp-required")
        self.assertEqual(harness.plan._settings_store.snapshot(), before_duplicate)

        harness.plan._settings_store.close()
        reopened = _RoleRpcHarness(path, self.codec, values)
        self.addCleanup(reopened.plan._settings_store.close)
        reopened.plan._base_balances[1] = 1365
        reopened.plan._base_sources[1] = 15009
        settings = reopened.plan._settings_store.snapshot()
        own, balances, _sources, rewards = reopened.plan._role_projection(
            _NOW,
            settings,
            reopened.plan._base_balances,
            reopened.plan._base_sources,
        )
        self.assertEqual(own["hero_info_list"][0]["trust"]["level"], 2)
        self.assertEqual(own["hero_info_list"][0]["trust"]["exp"], 0)
        self.assertEqual(balances[1], 1415)
        self.assertEqual(rewards, [[{"id": 1, "num": 50}]])

    def test_level_five_reward_uses_furniture_namespace_and_unlocks_archive(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _upgrade_values()
        hero = values[14009]["hero_info_list"][0]
        hero["trust"].update(level=4, exp=2500)
        hero["clear_times"] = 100
        values[58001]["backhome_hero"][0]["total_feed_times"] = 4
        values[58001]["furnitures"] = []
        harness = _RoleRpcHarness(Path(temporary.name) / "settings.json", self.codec, values)
        self.addCleanup(harness.plan._settings_store.close)
        _request, frames = harness.request(73014, 1, 0, {"hero_id": _HERO_ID})
        self.assertEqual([row.command for row in frames], [17023, 71113, 71111, 73015])
        self.assertEqual(self._decode(17023, frames[0]), {
            "back_home_list": [{"id": 950037, "num": 1, "give_num": 0}],
        })
        self.assertEqual(self._decode(71113, frames[1]), {"archive_id": 1095, "index_list": [2]})
        self.assertEqual(self._decode(71111, frames[2]), {"hero_id_list": [1095]})
        own, balances, sources, _rewards = harness.plan._role_projection(
            _NOW, harness.plan._settings_store.snapshot(),
            harness.plan._base_balances, harness.plan._base_sources,
        )
        self.assertEqual((balances[950037], sources[950037]), (1, 58001))
        self.assertEqual(own["hero_info_list"][0]["trust"]["level"], 5)

    def test_all_configured_heroes_use_their_level_five_reward_namespace(self):
        from v5_server.business.h07_trust_gifts import _LEVEL4_REWARD_BY_HERO, _HERO_ARCHIVE_IDS
        for hero_id, (reward_id, amount) in _LEVEL4_REWARD_BY_HERO.items():
            with self.subTest(hero_id=hero_id), tempfile.TemporaryDirectory() as directory:
                values = _upgrade_values()
                hero = values[14009]["hero_info_list"][0]
                hero["hero_base_info"]["id"] = hero_id
                hero["trust"].update(level=4, exp=2500)
                hero["clear_times"] = 100
                values[14009]["archives"][0]["archive_id"] = _HERO_ARCHIVE_IDS[hero_id]
                values[58001] = {"backhome_hero": [
                    {"archives_id": _HERO_ARCHIVE_IDS[hero_id], "total_feed_times": 4}
                ], "furnitures": []}
                harness = _RoleRpcHarness(Path(directory) / "settings.json", self.codec, values)
                try:
                    _request, frames = harness.request(73014, 1, 0, {"hero_id": hero_id})
                    inventory = self._decode(17023, frames[0])
                    if reward_id == 1:
                        self.assertEqual(inventory, {"normal_items": [{"id": 1, "num": amount}]})
                    else:
                        self.assertEqual(inventory, {"back_home_list": [
                            {"id": reward_id, "num": amount, "give_num": 0}
                        ]})
                    self.assertEqual(self._decode(73015, frames[-1]), {
                        "result": 0, "reward_list": [{"id": reward_id, "num": amount}],
                    })
                finally:
                    harness.plan._settings_store.close()

    def test_furniture_reward_rejects_normal_item_namespace_without_commit(self):
        with tempfile.TemporaryDirectory() as directory:
            values = _upgrade_values()
            hero = values[14009]["hero_info_list"][0]
            hero["trust"].update(level=4, exp=2500)
            hero["clear_times"] = 100
            values[58001]["backhome_hero"][0]["total_feed_times"] = 4
            path = Path(directory) / "settings.json"
            harness = _RoleRpcHarness(path, self.codec, values)
            try:
                harness.plan._base_balances[950037] = 2
                harness.plan._base_sources[950037] = 17009
                before = path.read_bytes()
                with self.assertRaises(InitializationError) as caught:
                    harness.request(73014, 1, 0, {"hero_id": _HERO_ID})
                self.assertEqual(caught.exception.code, "role-inventory-namespace-conflict")
                self.assertEqual(path.read_bytes(), before)
                self.assertEqual(harness.plan._settings_store.snapshot()["revision"], 0)
            finally:
                harness.plan._settings_store.close()


if __name__ == "__main__":
    unittest.main()
