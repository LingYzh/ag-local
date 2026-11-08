from __future__ import annotations

from contextlib import nullcontext
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
for path in (ROOT, ROOT / "tests/network"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import test_h07_gear_rpc as gear_rpc_fixture
import test_h07_station_shop as station_shop_fixture
import test_h08_backhome_details as backhome_fixture
from v5_server.business import h07_gear_rpc, h07_station_shop, h07_task_rewards
from v5_server.business import h08_configured_shop, h08_configured_shop_rules
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_settings_store import SettingsStoreError
from v5_server.network.framing import ClientFrame


class _RecordingReplayCheckpoint(h07_gear_rpc.ReplayCheckpoint):
    def __init__(self):
        super().__init__()
        self.restore_offsets = []

    def restore(self, context, ledger, now, *, read_only=False):
        restored = super().restore(context, ledger, now, read_only=read_only)
        self.restore_offsets.append((
            len(ledger), None if restored is None else restored[1],
        ))
        return restored


class _UncachedCheckpoint:
    def restore(self, context, ledger, now, *, read_only=False):
        return None

    def remember(self, context, ledger, state):
        return None


class _ReplayNavigationCatalog:
    def __init__(self, backhome_details):
        self.backhome_details = backhome_details

    def with_gm(self, _settings):
        return self


class ShopTaskReplayCacheTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = station_shop_fixture._CountingCodec(
            gear_rpc_fixture._SCHEMA_PATH.read_bytes(), SCHEMA_SHA256,
        )

    def _values(self, clothing=False):
        values = station_shop_fixture._shop_values()
        values[58001] = backhome_fixture._home(self.codec)
        configured_goods = (14000004, 14000005)
        values[20009]["shop_item_list"].append({
            "shop_id": 14,
            "refresh_times": 0,
            "is_need_tag": True,
            "goods_list": [
                {"goods_id": goods_id, "buy_times": 0,
                 "next_refresh_timestamp": 0}
                for goods_id in configured_goods
            ],
        })
        materials = {row["id"]: row for row in values[17009]["material_list"]}
        materials.setdefault(41601, {"id": 41601, "num": 100})
        values[17009]["material_list"] = [materials[item_id]
                                           for item_id in sorted(materials)]
        if clothing:
            from test_h07_task_reward_rpc import _values as task_values
            own = task_values()[14009]
            template = own["hero_info_list"][0]
            own["hero_info_list"] = []
            for hero_id in (1074, 1047):
                hero = deepcopy(template)
                hero["hero_base_info"]["id"] = hero_id
                hero["unlocked_skin"] = []
                own["hero_info_list"].append(hero)
            values[14009] = own
            values[32009] = {"poster_background_list": []}
            values[15009]["currency_list"].append({"id": 24, "num": 10000, "time_valid": 0})
            values[20009]["shop_item_list"].append({
                "shop_id": 15, "refresh_times": 0, "is_need_tag": True,
                "goods_list": [{"goods_id": item_id, "buy_times": 0,
                                "next_refresh_timestamp": 0}
                               for item_id in (15000001, 15000039)],
            })
        return values

    def _plan(self, path, clothing=False):
        values = self._values(clothing=clothing)
        plan = gear_rpc_fixture.GearAtomicRpcTests._plan(self, path, values)
        plan._now_value = values[10503]["timestamp"] + 60
        self._attach_backhome_catalog(plan)
        return plan

    def _attach_backhome_catalog(self, plan):
        home = next(row["values"] for row in plan._seed["records"]
                    if row["command"] == 58001)
        catalog = backhome_fixture._catalog(
            self.codec,
            current_home=home,
            seed_records=[backhome_fixture._record(home)],
        )
        plan._navigation_catalog = _ReplayNavigationCatalog(catalog)

    def _prime_initialization_task_cache(self, plan, shop_kind):
        task_values = h07_gear_rpc._seed_values(plan)
        self.assertIn(58003, task_values)
        local_values = (
            h08_configured_shop._seed_values(plan)
            if shop_kind in ("configured", "clothing")
            else h07_station_shop._seed_values(plan)
        )
        self.assertNotIn(58003, local_values)
        settings = plan._settings_store.snapshot()
        checkpoint = _RecordingReplayCheckpoint()
        plan._task_replay_checkpoint = checkpoint
        initialized_values = deepcopy(task_values)
        h07_task_rewards.render_task_overlay(
            initialized_values, settings, plan._now(),
            projection_values=task_values, checkpoint=checkpoint,
        )
        self.assertEqual(checkpoint.restore_offsets, [(0, None)])
        return checkpoint

    def _send_station(self, connection, request):
        frame = ClientFrame(
            20012, connection._last_request_index + 1,
            connection._highest_server_index,
            self.codec.encode("p20_pb.cs_20012", request), 8,
        )
        frames = h07_station_shop.handle_shop_rpc(connection, frame)
        result = self.codec.decode("p20_pb.sc_20013", frames[-1].body)
        return result, frames

    def _requests(self, shop_kind):
        if shop_kind == "clothing":
            return [{"shop_id": 15, "buy_source": 0, "buy_goods_list": [{
                "buy_id": goods_id, "buy_num": 1,
                "cost_items": [{"id": 24, "num": 98}], "buy_type": 0,
            }]} for goods_id in (15000001, 15000039)]
        if shop_kind == "configured":
            rows = []
            for goods_id in (14000004, 14000005):
                rule = h08_configured_shop_rules.SKU_RULES[14][goods_id]
                rows.append({
                    "shop_id": 14,
                    "buy_source": 0,
                    "buy_goods_list": [{
                        "buy_id": goods_id,
                        "buy_num": 1,
                        "cost_items": [{"id": rule["cost_id"],
                                        "num": rule["cost_num"]}],
                        "buy_type": 0,
                    }],
                })
            return rows

        rows = []
        for goods_id in (99000001, 99000002):
            rule = h07_station_shop.SHOP_RULES[goods_id]
            rows.append({
                "shop_id": 99,
                "buy_source": 0,
                "buy_goods_list": [{
                    "buy_id": goods_id,
                    "buy_num": 1,
                    "cost_items": [{"id": rule["cost_id"],
                                    "num": rule["cost_num"]}],
                    "buy_type": 0,
                }],
            })
        return rows

    def _run_sequence(self, shop_kind, *, use_cache, initialize_task_cache=False):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        path = Path(directory) / f"{shop_kind}-{use_cache}.json"
        if shop_kind in ("configured", "clothing"):
            plan = self._plan(path, clothing=shop_kind == "clothing")
            connection = gear_rpc_fixture.GearAtomicRpcTests._connection(self, plan)
        else:
            plan = station_shop_fixture._ShopPlan(self.codec, self._values())
            self._attach_backhome_catalog(plan)
            connection = station_shop_fixture._ShopConnection(plan, self.codec)
        requests = self._requests(shop_kind)
        checkpoint_calls = []
        progress_offsets = []
        replies = []
        original_notifications = h07_task_rewards.task_progress_notifications

        if initialize_task_cache:
            self._prime_initialization_task_cache(plan, shop_kind)

        def capture_notifications(values, before, after, now, *, checkpoint=None):
            checkpoint_calls.append(checkpoint)
            offsets = getattr(checkpoint, "restore_offsets", None)
            start = len(offsets) if offsets is not None else 0
            result = original_notifications(
                values, before, after, now, checkpoint=checkpoint,
            )
            if offsets is not None:
                progress_offsets.append(tuple(offsets[start:]))
            return result

        if use_cache:
            checkpoint_patch = patch.object(
                h07_gear_rpc, "ReplayCheckpoint", _RecordingReplayCheckpoint,
            )
        else:
            checkpoint_patch = nullcontext()
            plan._task_replay_checkpoint = _UncachedCheckpoint()

        with checkpoint_patch:
            with patch.object(
                h07_task_rewards, "task_progress_notifications",
                capture_notifications,
            ):
                for index, request in enumerate(requests):
                    if shop_kind in ("configured", "clothing"):
                        result, frames = gear_rpc_fixture.GearAtomicRpcTests._send(
                            self, connection, 20012, request,
                        )
                    else:
                        result, frames = self._send_station(connection, request)
                    events = getattr(connection, "events", getattr(connection, "_events", []))
                    self.assertEqual(
                        result.get("result"), 0, events[-1] if events else None,
                    )
                    replies.append((result, tuple(
                        (frame.command, frame.index, frame.server_index, frame.body)
                        for frame in frames
                    )))
                    if shop_kind == "clothing" and index == 0:
                        plan._settings_store.commit_skin(1074, 107401)

        task_checkpoint = plan._task_replay_checkpoint
        self.assertEqual(len(checkpoint_calls), 2)
        self.assertTrue(all(item is task_checkpoint for item in checkpoint_calls))
        if use_cache:
            self.assertIsInstance(task_checkpoint, _RecordingReplayCheckpoint)
            self.assertEqual(
                progress_offsets,
                [((0, 0), (1, 0)), ((1, 1), (2, 1))]
                if initialize_task_cache else
                [((0, None), (1, 0)), ((1, 1), (2, 1))],
            )

        settings = plan._settings_store.snapshot()
        self.assertEqual(settings["revision"], 3 if shop_kind == "clothing" else 2)
        if shop_kind == "clothing":
            self.assertEqual(settings["skins"], {"1074": 107401})
            self.assertEqual(settings["battle_skins"], {"1074": 107401})
        self.assertEqual(len(settings["role_transactions"]), 2)
        seed_values = {
            row["command"]: deepcopy(row["values"])
            for row in plan._seed["records"]
        }
        cached_tasks = h07_task_rewards.project_task_state(
            seed_values, settings, plan._now(), checkpoint=task_checkpoint,
        )
        cold_tasks = h07_task_rewards.project_task_state(
            seed_values, settings, plan._now(),
        )
        self.assertEqual(cached_tasks.tasks, cold_tasks.tasks)
        self.assertEqual(cached_tasks.point1, cold_tasks.point1)
        self.assertEqual(cached_tasks.point3, cold_tasks.point3)
        self.assertEqual(
            cached_tasks.tasks[6005]["progress"],
            2 if shop_kind == "station" else 1,
        )
        return {
            "replies": replies,
            "settings": settings,
            "tasks": deepcopy(cached_tasks.tasks),
            "save_bytes": (plan._settings_store._path.read_bytes()
                           if shop_kind in ("configured", "clothing") else None),
        }

    def test_configured_shop_rpc_reuses_checkpoint_and_matches_uncached_replay(self):
        cached = self._run_sequence(
            "configured", use_cache=True, initialize_task_cache=True,
        )
        uncached = self._run_sequence("configured", use_cache=False)
        self.assertEqual(cached, uncached)

    def test_station_shop_rpc_reuses_checkpoint_and_matches_uncached_replay(self):
        cached = self._run_sequence(
            "station", use_cache=True, initialize_task_cache=True,
        )
        uncached = self._run_sequence("station", use_cache=False)
        self.assertEqual(cached, uncached)

    def test_clothing_purchase_and_skin_selection_reuse_checkpoint(self):
        cached = self._run_sequence("clothing", use_cache=True, initialize_task_cache=True)
        uncached = self._run_sequence("clothing", use_cache=False)
        self.assertEqual(cached, uncached)

    def test_clothing_failed_cas_keeps_committed_checkpoint(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        plan = self._plan(Path(directory) / "clothing.json", clothing=True)
        connection = gear_rpc_fixture.GearAtomicRpcTests._connection(self, plan)
        checkpoint = self._prime_initialization_task_cache(plan, "clothing")
        requests = self._requests("clothing")
        first, _ = gear_rpc_fixture.GearAtomicRpcTests._send(self, connection, 20012, requests[0])
        self.assertEqual(first["result"], 0)
        plan._settings_store.commit_skin(1074, 107401)
        before = plan._settings_store.snapshot()
        before_bytes = plan._settings_store._path.read_bytes()
        with patch.object(plan._settings_store, "commit_role_transaction",
                          side_effect=SettingsStoreError("revision-conflict")):
            rejected, _ = gear_rpc_fixture.GearAtomicRpcTests._send(self, connection, 20012, requests[1])
        self.assertEqual(rejected["result"], 2)
        self.assertEqual(plan._settings_store.snapshot(), before)
        self.assertEqual(plan._settings_store._path.read_bytes(), before_bytes)
        values = h07_gear_rpc._seed_values(plan)
        cached = h07_task_rewards.project_task_state(values, before, plan._now(), checkpoint=checkpoint)
        cold = h07_task_rewards.project_task_state(values, before, plan._now())
        self.assertEqual((cached.tasks, cached.point1, cached.point3),
                         (cold.tasks, cold.point1, cold.point3))
        self.assertEqual(checkpoint.restore_offsets[-1], (1, 1))
        accepted, _ = gear_rpc_fixture.GearAtomicRpcTests._send(self, connection, 20012, requests[1])
        self.assertEqual(accepted["result"], 0)

    def test_changed_projection_input_still_invalidates_checkpoint(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        plan = self._plan(Path(directory) / "context.json", clothing=True)
        checkpoint = self._prime_initialization_task_cache(plan, "clothing")
        values = h07_gear_rpc._seed_values(plan)
        changed = deepcopy(values)
        changed[28001]["assignment_list"][0]["progress"] += 1
        settings = plan._settings_store.snapshot()
        cached = h07_task_rewards.project_task_state(changed, settings, plan._now(), checkpoint=checkpoint)
        cold = h07_task_rewards.project_task_state(changed, settings, plan._now())
        self.assertEqual(checkpoint.restore_offsets[-1], (0, None))
        self.assertEqual((cached.tasks, cached.point1, cached.point3),
                         (cold.tasks, cold.point1, cold.point3))

    def test_failed_station_shop_cas_keeps_checkpoint_candidate_out_of_saved_state(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        plan = station_shop_fixture._ShopPlan(self.codec, self._values())
        self._attach_backhome_catalog(plan)
        connection = station_shop_fixture._ShopConnection(plan, self.codec)
        request = self._requests("station")[0]
        before = plan._settings_store.snapshot()
        with patch.object(h07_gear_rpc, "ReplayCheckpoint", _RecordingReplayCheckpoint):
            with patch.object(
                plan._settings_store, "commit_role_transaction",
                side_effect=SettingsStoreError("revision-conflict"),
            ):
                rejected, rejected_frames = self._send_station(connection, request)
        self.assertEqual(rejected, {"result": 2})
        self.assertEqual([frame.command for frame in rejected_frames], [20013])
        self.assertEqual(plan._settings_store.snapshot(), before)

        seed_values = {
            row["command"]: deepcopy(row["values"])
            for row in plan._seed["records"]
        }
        cached = h07_task_rewards.project_task_state(
            seed_values, before, plan._now(),
            checkpoint=plan._task_replay_checkpoint,
        )
        cold = h07_task_rewards.project_task_state(seed_values, before, plan._now())
        self.assertEqual(cached.tasks, cold.tasks)
        self.assertEqual(cached.tasks[6005]["progress"], 0)

        accepted, accepted_frames = self._send_station(connection, request)
        self.assertEqual(accepted.get("result"), 0)
        self.assertIn(28007, [frame.command for frame in accepted_frames])
        self.assertEqual(plan._settings_store.snapshot()["revision"], 1)
        self.assertEqual(
            plan._settings_store.snapshot()["role_transactions"],
            [
                {"kind": "station_shop_purchase", "target_id": 99000001,
                 "items": [{"id": 40802, "num": 1}],
                 "timestamp": plan._now()},
            ],
        )


if __name__ == "__main__":
    unittest.main()
