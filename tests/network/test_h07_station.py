from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h07_station as station
from v5_server.business import h07_station_rules as rules


_UTC8 = timezone(timedelta(hours=8))
_UINT32_MAX = 0xFFFFFFFF
_ASSET_ROOT = ROOT / "qa" / "h07"
_CONFIG_DIR = _ASSET_ROOT / "current-station-contract-20261020-a"
_INBORN_DIR = _ASSET_ROOT / "current-station-inborn-20261020-a"
_WEEKLY_CONFIG_DIR = _ASSET_ROOT / "current-assets-20261016-b"


def _epoch(day: int = 21, hour: int = 6, minute: int = 0, *, month: int = 10) -> int:
    return int(datetime(2026, month, day, hour, minute, tzinfo=_UTC8).timestamp())


def _mimir_rows(skill_level: int = 10) -> list[dict]:
    return [
        {"mimir_id": mimir_id,
         "skill": [{"skill_id": row["skill_id"], "skill_level": skill_level}]}
        for mimir_id, row in sorted(rules.MEOW_CONFIG.items())
    ]


def _queue(area_id: int = 10001, mimir_id: int = 10001, hours: int = 20,
           start: int | None = None, events: list[dict] | None = None) -> dict:
    start = _epoch() if start is None else start
    return {
        "area_id": area_id,
        "mimir_id": mimir_id,
        "start_time": start,
        "stop_time": start + hours * 3600,
        "target_explore_hour": hours,
        "explore_event": [] if events is None else deepcopy(events),
    }


def _values(*, experience: int = 232400, anchor: int | None = None,
            queue: list[dict] | None = None, daily: int = 0, weekly: int = 0,
            weekly_reward: int = 0, weekly_scene: int = 0,
            total_explore: int = 100) -> dict:
    anchor = _epoch() if anchor is None else anchor
    return {
        10503: {"timestamp": anchor},
        14009: {"hero_info_list": []},
        15009: {
            "currency_list": [
                {"id": item_id, "num": amount, "time_valid": 0}
                for item_id, amount in sorted({
                    53: experience, 54: 10000, 55: 10000, 56: 10000,
                }.items())
            ],
        },
        67001: {
            "mimir": _mimir_rows(),
            "explore_queue": [] if queue is None else deepcopy(queue),
            "weekly_time": weekly,
            "daily_time": daily,
            "weekly_reward_state": weekly_reward,
            "weekly_scene_open": weekly_scene,
            "total_explore_c": total_explore,
        },
    }


def _balances(values: dict) -> tuple[dict[int, int], dict[int, int]]:
    balances = {row["id"]: row["num"] for row in values[15009]["currency_list"]}
    sources = {item_id: 15009 for item_id in balances}
    return balances, sources


def _transaction(command: int, request: dict, timestamp: int,
                 seed: str = "00000000000000000000000000000000") -> dict:
    transaction = station.make_transaction(command, request, timestamp)
    if transaction is None:
        raise AssertionError("valid fixture request was rejected")
    if "rng_seed" in transaction:
        transaction["rng_seed"] = seed
    return transaction


def _seed_for_event(event_id: int) -> str:
    for index in range(10000):
        seed = f"{index:032x}"
        if station._draw_event(10001, seed) == event_id:
            return seed
    raise AssertionError(f"no fixture seed produced event {event_id}")


def _seed_without_event() -> str:
    for index in range(10000):
        seed = f"{index:032x}"
        if station._draw_event(10001, seed) == 0:
            return seed
    raise AssertionError("no fixture seed produced an empty event")


class StationBusinessTests(unittest.TestCase):
    def test_imported_shortened_queue_preserves_deadline_and_does_not_block_other_areas(self):
        now = _epoch()
        ordinary = _queue(10001, 10001, 12, start=now-50000)
        shortened = _queue(10005, 10005, 12, start=now-50000)
        shortened['stop_time'] = shortened['start_time'] + 34560
        values = _values(anchor=now-100, queue=[ordinary, shortened])
        own = deepcopy(values[14009])
        balances, sources = _balances(values)
        projector = station.Projector(values)
        self.assertTrue(station.allowed_targets(values)['station_finish'])
        projector.apply(_transaction(67006, {'area_id':10001}, now), own, values, balances, sources)
        self.assertEqual(projector._provider['explore_queue'], [shortened])
        projector.apply(_transaction(67006, {'area_id':10005}, now), own, values, balances, sources)
        self.assertEqual(projector._provider['explore_queue'], [])
        self.assertEqual(projector._provider['daily_time'], 2)

    def test_all_pinned_config_and_client_trace_hashes_match_local_assets(self):
        expected_sources = {
            "ExploreAreaCfg.lua": "4fd03d736e329606b4607ce855074b73dcda5c26025c1cf16f37b93f0364c3ba",
            "ExploreEventCfg.lua": "3c8f330c77d4d9454b8468e37d351031d69607eaa4f8c330acb580be7d140678",
            "ExploreLevelCfg.lua": "b6da5e58f696151ee7a8a24064bc6a1c5d2f029cf83c4be877a92886a034433f",
            "ExploreMeowCfg.lua": "04387dac90e46a7e824c46a77e84862804818bbdb56e024764bcb4ab3d015464",
            "ExploreMeowInbornCfg.lua": "7be8de3d67ee170487ec1d23d247255010c27cc1c6d27106dac944a7e66f2b9e",
            "ExploreMeowSkillCfg.lua": "54a3568e24598c76913e033003fac7e646fe6b1fbb6dc3009b63a9577aa5e2aa",
        }
        expected_traces = {
            "AdminCatExploreAction.lua": "2ede6f4fa1df495c0994bdbb1b9065b44a225af86bd2e98a209426c2dfea41da",
            "AdminCatExploreData.lua": "538b683d655f23d96300180704ddd3f9909972275aacf5a26333f05eca15fcf7",
            "AdminCatExploreFinishView.lua": "361e7e080d3283c884ce4dd0fa2f214a84e7e2dac5a16a5018bc6d8d200eaee6",
            "AdminCatExploreMainView.lua": "bc35fadb24052144fc9e37d31938688da5d9856d0d593c71b15ef574b93d091c",
            "AdminCatExploringView.lua": "08c93de2113e42346ce8f2b4a8eb5ccd71e9597224b760f6ac4f80afd9d3b5a0",
        }
        self.assertEqual(rules.SOURCE_SHA256, expected_sources)
        self.assertEqual(rules.TRACE_SHA256, expected_traces)
        self.assertEqual(rules.WEEKLY_SOURCE_SHA256, {
            "GameSetting.lua": "42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81",
        })
        for name, expected in expected_sources.items():
            source_dir = _INBORN_DIR if name == "ExploreMeowInbornCfg.lua" else _CONFIG_DIR
            actual = hashlib.sha256((source_dir / f"{name}.bytes").read_bytes()).hexdigest()
            self.assertEqual(actual, expected, name)
        for name, expected in expected_traces.items():
            actual = hashlib.sha256((_CONFIG_DIR / f"{name}.traces.json").read_bytes()).hexdigest()
            self.assertEqual(actual, expected, name)
        actual_setting = hashlib.sha256(
            (_WEEKLY_CONFIG_DIR / "GameSetting.lua.bytes").read_bytes()
        ).hexdigest()
        self.assertEqual(actual_setting, rules.WEEKLY_SOURCE_SHA256["GameSetting.lua"])
        canonical = json.dumps(
            rules._rules_document(), sort_keys=True, separators=(",", ":"), ensure_ascii=True,
        ).encode("ascii")
        self.assertEqual(hashlib.sha256(canonical).hexdigest(), station.RULES_SHA256)

    def test_rpc_specs_seed_validation_and_allowed_targets(self):
        self.assertEqual(station.RPC_SPECS[67004], (
            "station_dispatch", "p67_pb.cs_67004", "p67_pb.sc_67005",
            {"area_id", "hour_time", "mimir_id"}, set(),
        ))
        self.assertEqual(station.RPC_SPECS[67006], (
            "station_finish", "p67_pb.cs_67006", "p67_pb.sc_67007",
            {"area_id"}, set(),
        ))
        self.assertEqual(station.RPC_SPECS[67008], (
            "station_weekly_reward", "p67_pb.cs_67008", "p67_pb.sc_67009",
            set(), set(),
        ))
        values = _values()
        expected = set(rules.AREA_CONFIG)
        self.assertEqual(station.allowed_targets(values), {
            "station_dispatch": expected, "station_finish": expected,
            "station_weekly_reward": {1},
            "station_skill": set(rules.MEOW_CONFIG),
            "station_unlock": set(rules.MEOW_CONFIG),
        })
        self.assertEqual(station.allowed_targets({}), {})
        request = {"area_id": 10001, "hour_time": 4, "mimir_id": 10001}
        transaction = station.make_transaction(67004, request, _epoch())
        self.assertEqual(set(transaction), {
            "kind", "target_id", "items", "timestamp", "request", "rng_seed",
        })
        self.assertEqual(len(transaction["rng_seed"]), 32)
        self.assertTrue(all(char in "0123456789abcdef" for char in transaction["rng_seed"]))
        station.validate_intent(transaction)
        weekly = station.make_transaction(67008, {}, _epoch())
        self.assertEqual(weekly, {
            "kind": "station_weekly_reward", "target_id": 1, "items": [],
            "timestamp": _epoch(), "request": {},
        })
        station.validate_intent(weekly)
        with self.assertRaises(ValueError):
            station.validate_intent({**weekly, "rng_seed": "0" * 32})
        self.assertIsNone(station.make_transaction(67008, {"area_id": 1}, _epoch()))
        self.assertIsNone(station.make_transaction(67004, {**request, "wire_seed": "x"}, _epoch()))
        with self.assertRaises(ValueError):
            station.validate_intent({**transaction, "rng_seed": "not-wire-owned"})

    def test_weekly_reward_uses_each_level_and_weekly_count_multiplier(self):
        base_by_level = {
            1: {55: 100, 54: 300},
            2: {55: 300, 54: 600},
            3: {55: 400, 54: 800},
            4: {55: 600, 54: 1000},
            5: {55: 800, 54: 1200},
        }
        minimum_exp_by_level = {1: 0, 2: 2400, 3: 22400, 4: 82400, 5: 232400}
        multipliers = {1: 1, 2: 2, 3: 3, 4: 4, 5: 6, 6: 8, 7: 10}
        anchor = _epoch()
        for level_id, base in base_by_level.items():
            for weekly_time, multiplier in multipliers.items():
                with self.subTest(level=level_id, weekly_time=weekly_time):
                    values = _values(
                        experience=0, anchor=anchor,
                        weekly=weekly_time, daily=3, weekly_scene=1, total_explore=456,
                    )
                    queue = _queue(start=anchor)
                    values[67001]["explore_queue"] = [queue]
                    own = deepcopy(values[14009])
                    balances, sources = _balances(values)
                    balances[53] = minimum_exp_by_level[level_id]
                    projector = station.Projector(values)
                    transaction = _transaction(67008, {}, anchor)
                    applied = projector.apply(transaction, own, values, balances, sources)
                    expected = {item_id: amount * multiplier for item_id, amount in base.items()}
                    self.assertEqual(
                        applied,
                        [{"id": item_id, "num": amount}
                         for item_id, amount in sorted(expected.items())],
                    )
                    self.assertEqual(projector._response, {
                        "result": 0,
                        "reward_list": [
                            {"id": item_id, "num": amount}
                            for item_id, amount in expected.items()
                        ],
                    })
                    self.assertEqual(projector._provider["weekly_reward_state"], 1)
                    self.assertEqual(projector._provider["weekly_time"], weekly_time)
                    self.assertEqual(projector._provider["daily_time"], 3)
                    self.assertEqual(projector._provider["weekly_scene_open"], 1)
                    self.assertEqual(projector._provider["total_explore_c"], 456)
                    self.assertEqual(projector._provider["explore_queue"], [queue])
                    self.assertEqual(projector._provider["mimir"], values[67001]["mimir"])
                    self.assertEqual(own, values[14009])
                    for item_id, amount in expected.items():
                        self.assertEqual(balances[item_id], 10000 + amount)

    def test_weekly_reward_requires_current_week_progress_and_is_repeat_safe(self):
        anchor = _epoch()
        for weekly, state in ((0, 0), (8, 0), (1, 1)):
            with self.subTest(weekly_time=weekly, weekly_reward_state=state):
                values = _values(anchor=anchor, weekly=weekly, weekly_reward=state)
                own = deepcopy(values[14009])
                balances, sources = _balances(values)
                projector = station.Projector(values)
                transaction = _transaction(67008, {}, anchor)
                initial = (
                    deepcopy(projector._provider), deepcopy(own),
                    dict(balances), dict(sources),
                )
                with self.assertRaisesRegex(ValueError, "station-weekly-reward-unavailable"):
                    projector.apply(transaction, own, values, balances, sources)
                self.assertEqual(
                    (projector._provider, own, balances, sources), initial,
                )

        values = _values(anchor=anchor, weekly=3)
        own = deepcopy(values[14009])
        balances, sources = _balances(values)
        projector = station.Projector(values)
        transaction = _transaction(67008, {}, anchor)
        projector.apply(transaction, own, values, balances, sources)
        initial = (
            deepcopy(projector._provider), deepcopy(own), dict(balances), dict(sources),
        )
        with self.assertRaisesRegex(ValueError, "station-weekly-reward-unavailable"):
            projector.apply(transaction, own, values, balances, sources)
        self.assertEqual((projector._provider, own, balances, sources), initial)

    def test_weekly_reward_inventory_failures_are_atomic(self):
        anchor = _epoch()
        for conflict, overflow in ((True, False), (False, True)):
            with self.subTest(conflict=conflict, overflow=overflow):
                values = _values(anchor=anchor, weekly=4)
                own = deepcopy(values[14009])
                balances, sources = _balances(values)
                if conflict:
                    sources[55] = 17009
                    expected = "inventory-source-conflict"
                else:
                    balances[54] = _UINT32_MAX
                    expected = "inventory-overflow"
                projector = station.Projector(values)
                transaction = _transaction(67008, {}, anchor)
                initial = (
                    deepcopy(projector._provider), deepcopy(own),
                    dict(balances), dict(sources),
                )
                with self.assertRaisesRegex(ValueError, expected):
                    projector.apply(transaction, own, values, balances, sources)
                self.assertEqual(
                    (projector._provider, own, balances, sources), initial,
                )

    def test_dispatch_requires_unlocked_unique_available_targets_and_capacity(self):
        anchor = _epoch()
        values = _values(experience=0, anchor=anchor)
        own = {"sample": [1]}
        balances, sources = _balances(values)
        projector = station.Projector(values)
        transaction = _transaction(67004, {
            "area_id": 10001, "hour_time": 4, "mimir_id": 10001,
        }, anchor)
        rewards = projector.apply(transaction, own, values, balances, sources)
        self.assertEqual(rewards, [])
        self.assertEqual(own, {"sample": [1]})
        queue = projector._provider["explore_queue"]
        self.assertEqual(queue, [{
            "area_id": 10001, "mimir_id": 10001, "start_time": anchor,
            "stop_time": anchor + 4 * 3600, "target_explore_hour": 4,
            "explore_event": [],
        }])

        for request in (
            {"area_id": 10002, "hour_time": 4, "mimir_id": 10002},
        ):
            tx = _transaction(67004, request, anchor + 1)
            with self.assertRaises(ValueError):
                projector.preview(tx, own, values)
        too_long = _transaction(67004, {
            "area_id": 10001, "hour_time": 5, "mimir_id": 10001,
        }, anchor + 1)
        fresh_projector = station.Projector(values)
        with self.assertRaisesRegex(ValueError, "hour-time-locked"):
            fresh_projector.preview(too_long, own, values)

        occupied_values = _values(anchor=anchor, queue=[_queue(start=anchor)])
        occupied_projector = station.Projector(occupied_values)
        duplicate_area = _transaction(67004, {
            "area_id": 10001, "hour_time": 4, "mimir_id": 10002,
        }, anchor + 1)
        duplicate_cat = _transaction(67004, {
            "area_id": 10002, "hour_time": 4, "mimir_id": 10001,
        }, anchor + 1)
        with self.assertRaisesRegex(ValueError, "area-already-exploring"):
            occupied_projector.preview(duplicate_area, own, occupied_values)
        with self.assertRaisesRegex(ValueError, "mimir-already-exploring"):
            occupied_projector.preview(duplicate_cat, own, occupied_values)

        full_values = _values(anchor=anchor, queue=[
            _queue(area_id=10000 + index, mimir_id=10000 + index, start=anchor)
            for index in range(1, 6)
        ])
        full_projector = station.Projector(full_values)
        full_tx = _transaction(67004, {
            "area_id": 10001, "hour_time": 4, "mimir_id": 10001,
        }, anchor + 1)
        with self.assertRaisesRegex(ValueError, "queue-capacity"):
            full_projector.preview(full_tx, own, full_values)

    def test_public_preview_is_detached_and_shared_preview_reuses_own_only(self):
        anchor = _epoch()
        queue = _queue(
            area_id=10002, mimir_id=10002, hours=4, start=anchor,
            events=[{"time": 1, "address_id": 2, "content_id": 3}],
        )
        values = _values(anchor=anchor, queue=[queue])
        own = {"sample": {"count": 1}}
        projector = station.Projector(values)
        tx = _transaction(67004, {
            "area_id": 10001, "hour_time": 4, "mimir_id": 10001,
        }, anchor)
        before = deepcopy((values, own, projector._provider, projector._response))

        public, public_own, _costs, _rewards = projector.preview(tx, own, values)
        public._provider["explore_queue"][0]["explore_event"][0]["time"] = 0
        public._provider["explore_queue"].append({"area_id": 99999})
        public_own["sample"]["count"] = 99
        self.assertEqual((values, own, projector._provider, projector._response), before)

        shared, shared_own, _costs, _rewards = projector.preview(
            tx, own, values, shared=True,
        )
        self.assertIs(shared_own, own)
        self.assertIsNot(shared._provider, projector._provider)
        self.assertIsNot(shared._provider["explore_queue"], projector._provider["explore_queue"])
        self.assertIsNot(shared._provider["explore_queue"][0], projector._provider["explore_queue"][0])
        self.assertIsNot(
            shared._provider["explore_queue"][0]["explore_event"],
            projector._provider["explore_queue"][0]["explore_event"],
        )
        self.assertEqual((values, own, projector._provider, projector._response), before)

        rendered = projector.render_into({})
        rendered[station.PROVIDER_COMMAND]["explore_queue"][0]["explore_event"][0]["time"] = 0
        self.assertEqual(projector._provider, before[2])

    def test_shared_failed_preview_and_apply_leave_all_inputs_unchanged(self):
        anchor = _epoch()
        values = _values(experience=0, anchor=anchor)
        own = {"sample": [1]}
        projector = station.Projector(values)
        tx = _transaction(67004, {
            "area_id": 10001, "hour_time": 5, "mimir_id": 10001,
        }, anchor)
        balances, sources = _balances(values)
        before = deepcopy((values, own, projector._provider, projector._response,
                           projector._last_timestamp, projector._daily_key,
                           projector._weekly_key, balances, sources))
        with self.assertRaisesRegex(ValueError, "hour-time-locked"):
            projector.preview(tx, own, values, shared=True)
        self.assertEqual((values, own, projector._provider, projector._response,
                          projector._last_timestamp, projector._daily_key,
                          projector._weekly_key, balances, sources), before)

        finish_values = _values(
            anchor=anchor, queue=[_queue(start=anchor)], total_explore=100,
        )
        finish_own = {"sample": [2]}
        finish_projector = station.Projector(finish_values)
        finish_balances, finish_sources = _balances(finish_values)
        finish_sources[54] = 17009
        finish_tx = _transaction(
            67006, {"area_id": 10001}, anchor + 20 * 3600,
            _seed_without_event(),
        )
        finish_before = deepcopy((finish_values, finish_own, finish_projector._provider,
                                  finish_projector._response, finish_projector._last_timestamp,
                                  finish_projector._daily_key, finish_projector._weekly_key,
                                  finish_balances, finish_sources))
        with self.assertRaisesRegex(ValueError, "inventory-source-conflict"):
            finish_projector.apply(
                finish_tx, finish_own, finish_values, finish_balances, finish_sources,
            )
        self.assertEqual((finish_values, finish_own, finish_projector._provider,
                          finish_projector._response, finish_projector._last_timestamp,
                          finish_projector._daily_key, finish_projector._weekly_key,
                          finish_balances, finish_sources), finish_before)

    def test_finish_rejects_early_then_returns_config_rewards_and_response(self):
        anchor = _epoch()
        queue = _queue(hours=20, start=anchor)
        values = _values(anchor=anchor, queue=[queue], weekly=6, total_explore=100)
        own = {"kept": True}
        balances, sources = _balances(values)
        tx_early = _transaction(67006, {"area_id": 10001}, queue["stop_time"] - 1)
        projector = station.Projector(values)
        before_provider = deepcopy(projector._provider)
        with self.assertRaisesRegex(ValueError, "queue-not-finished"):
            projector.apply(tx_early, own, values, balances, sources)
        self.assertEqual(projector._provider, before_provider)
        self.assertEqual(own, {"kept": True})
        self.assertEqual(balances, _balances(values)[0])

        seed = _seed_without_event()
        tx = _transaction(67006, {"area_id": 10001}, queue["stop_time"], seed)
        next_projector, own_after, costs, rewards = projector.preview(tx, own, values)
        self.assertEqual(costs, {})
        self.assertEqual(rewards, {53: 1300, 54: 2160, 56: 288})
        self.assertEqual(next_projector._response, {
            "result": 0,
            "event_id": 0,
            "reward_list": [
                {"id": 53, "num": 1300}, {"id": 54, "num": 2160},
                {"id": 56, "num": 288},
            ],
        })
        self.assertEqual(own_after, own)
        self.assertEqual(projector._provider["explore_queue"], [queue])

        applied = projector.apply(tx, own, values, balances, sources)
        self.assertEqual(applied, next_projector._response["reward_list"])
        self.assertEqual(projector._provider["explore_queue"], [])
        self.assertEqual(projector._provider["daily_time"], 1)
        self.assertEqual(projector._provider["weekly_time"], 7)
        self.assertEqual(projector._provider["total_explore_c"], 388)
        self.assertEqual({item_id: balances[item_id] for item_id in rewards}, {
            item_id: _balances(values)[0][item_id] + amount
            for item_id, amount in rewards.items()
        })
        self.assertEqual(station.task_progress({"kind": "station_finish"}, rewards), {
            100016: 0,
        })
        with self.assertRaisesRegex(ValueError, "queue-not-found"):
            projector.preview(tx, own, values)

    def test_per_item_floor_and_event_effect_type_are_applied(self):
        anchor = _epoch()
        queue = _queue(hours=1, start=anchor)
        values = _values(anchor=anchor, queue=[queue])
        own = {}
        no_event_tx = _transaction(67006, {"area_id": 10001}, queue["stop_time"],
                                   _seed_without_event())
        no_event_projector, _own, _costs, no_event_rewards = station.Projector(values).preview(
            no_event_tx, own, values,
        )
        self.assertEqual(no_event_projector._response["event_id"], 0)
        self.assertEqual(no_event_rewards, {53: 65, 54: 78, 56: 10})

        exp_event_tx = _transaction(67006, {"area_id": 10001}, queue["stop_time"],
                                    _seed_for_event(10002))
        exp_event_projector, _own, _costs, exp_event_rewards = station.Projector(values).preview(
            exp_event_tx, own, values,
        )
        self.assertEqual(exp_event_projector._response["event_id"], 10002)
        self.assertEqual(exp_event_rewards, {53: 69, 54: 78, 56: 10})

        token_event_tx = _transaction(67006, {"area_id": 10001}, queue["stop_time"],
                                      _seed_for_event(10001))
        token_event_projector, _own, _costs, token_event_rewards = station.Projector(values).preview(
            token_event_tx, own, values,
        )
        self.assertEqual(token_event_projector._response["event_id"], 10001)
        self.assertEqual(token_event_rewards, {53: 65, 54: 81, 56: 10})
        self.assertEqual(set(token_event_rewards), {item_id for item_id, _ in rules.AREA_CONFIG[10001]["reward"]})

    def test_fixed_seed_reopens_to_identical_event_and_reward(self):
        anchor = _epoch()
        queue = _queue(hours=9, start=anchor)
        values = _values(anchor=anchor, queue=[queue])
        tx = _transaction(67006, {"area_id": 10001}, queue["stop_time"], "0123456789abcdef0123456789abcdef")
        first = station.Projector(values).preview(tx, {}, values)[0]._response
        reopened = station.Projector(deepcopy(values)).preview(tx, {}, deepcopy(values))[0]._response
        self.assertEqual(first, reopened)

    def test_daily_and_weekly_boundaries_reset_counters_but_keep_queue(self):
        before_sunday_reset = int(datetime(2026, 10, 25, 4, 59, tzinfo=_UTC8).timestamp())
        sunday_reset = int(datetime(2026, 10, 25, 5, 0, tzinfo=_UTC8).timestamp())
        monday_reset = int(datetime(2026, 10, 26, 5, 0, tzinfo=_UTC8).timestamp())
        queue = _queue(start=before_sunday_reset)
        values = _values(
            anchor=before_sunday_reset, queue=[queue], daily=4, weekly=6,
            weekly_reward=2, weekly_scene=1,
        )
        projector = station.Projector(values)
        projector.advance(sunday_reset)
        after_sunday = projector._provider
        self.assertEqual(after_sunday["daily_time"], 0)
        self.assertEqual(after_sunday["weekly_time"], 6)
        self.assertEqual(after_sunday["weekly_reward_state"], 2)
        self.assertEqual(after_sunday["weekly_scene_open"], 1)
        self.assertEqual(after_sunday["explore_queue"], [queue])

        projector.advance(monday_reset)
        after_monday = projector._provider
        self.assertEqual(after_monday["daily_time"], 0)
        self.assertEqual(after_monday["weekly_time"], 0)
        self.assertEqual(after_monday["weekly_reward_state"], 0)
        self.assertEqual(after_monday["weekly_scene_open"], 0)
        self.assertEqual(after_monday["explore_queue"], [queue])

    def test_weekly_time_counts_only_first_finish_in_a_local_day(self):
        anchor = _epoch()
        queues = [
            _queue(area_id=10001, mimir_id=10001, hours=4, start=anchor),
            _queue(area_id=10002, mimir_id=10002, hours=5, start=anchor),
        ]
        values = _values(anchor=anchor, queue=queues)
        projector = station.Projector(values)
        own = {}
        balances, sources = _balances(values)
        for area_id in (10001, 10002):
            transaction = _transaction(
                67006, {"area_id": area_id}, anchor + 7 * 3600,
                _seed_without_event(),
            )
            projector.apply(transaction, own, values, balances, sources)
        self.assertEqual(projector._provider["daily_time"], 2)
        self.assertEqual(projector._provider["weekly_time"], 1)
        self.assertEqual(projector._provider["explore_queue"], [])

    def test_source_conflict_and_overflow_leave_all_inputs_unchanged(self):
        anchor = _epoch()
        queue = _queue(start=anchor)
        values = _values(anchor=anchor, queue=[queue])
        tx = _transaction(67006, {"area_id": 10001}, queue["stop_time"], _seed_without_event())
        for conflict, overflow in ((True, False), (False, True)):
            projector = station.Projector(values)
            own = {"unchanged": [1]}
            balances, sources = _balances(values)
            if conflict:
                sources[54] = 17009
            else:
                balances[53] = _UINT32_MAX
            initial_provider = deepcopy(projector._provider)
            initial_own = deepcopy(own)
            initial_balances = dict(balances)
            initial_sources = dict(sources)
            expected = "inventory-source-conflict" if conflict else "inventory-overflow"
            with self.assertRaisesRegex(ValueError, expected):
                projector.apply(tx, own, values, balances, sources)
            self.assertEqual(projector._provider, initial_provider)
            self.assertEqual(own, initial_own)
            self.assertEqual(balances, initial_balances)
            self.assertEqual(sources, initial_sources)

    def test_task_progress_reports_only_defined_station_events(self):
        dispatch = {"kind": "station_dispatch"}
        finish = {"kind": "station_finish"}
        self.assertEqual(station.task_progress(dispatch), {6014: 1})
        self.assertEqual(station.task_progress(finish, {39: 7}), {100016: 7})
        self.assertEqual(station.task_progress(finish, {53: 20}), {100016: 0})
        self.assertEqual(station.task_progress({"kind": "station_weekly_reward"}), {})
        self.assertEqual(station.task_progress({"kind": "station_skill"}), {})


if __name__ == "__main__":
    unittest.main()
