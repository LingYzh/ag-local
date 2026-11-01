from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h07_local_resources as resources
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame


_SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
_ZONE = timezone(timedelta(hours=8))


def _local_epoch(year, month, day, hour, minute=0):
    return int(datetime(year, month, day, hour, minute, tzinfo=_ZONE).timestamp())


def _values(*, anchor=None, stamina=700, potion_count=2, station_open=0, dessert_got=False):
    anchor = _local_epoch(2026, 10, 19, 6) if anchor is None else anchor
    return {
        10503: {
            "timestamp": anchor,
            "verify_timestamp": anchor,
            "next_refresh_time": anchor + 23 * 3600,
            "next_weekly_refresh_time": anchor + 6 * 86400,
            "next_monthly_refresh_time": anchor + 12 * 86400,
        },
        12045: {
            "daily_fatigue_dessert_list": [
                {"type": 11, "is_got": dessert_got},
                {"type": 18, "is_got": dessert_got},
            ],
        },
        15007: {"left_time_coin": 0, "left_time_fatigue": 0},
        12089: {
            "is_first_draw": 0,
            "is_first_draw_limited": 0,
            "is_first_draw_lucky": 0,
            "total_buy_fatigue_times": 0,
        },
        67001: {
            "mimir": [],
            "explore_queue": [],
            "weekly_time": 0,
            "daily_time": 0,
            "weekly_reward_state": 0,
            "weekly_scene_open": station_open,
            "total_explore_c": 0,
        },
        15009: {
            "currency_list": [
                {"id": 1, "num": 100, "time_valid": 0},
                {"id": 4, "num": stamina, "time_valid": 0},
            ],
            "last_fatigue_recover_time": anchor,
        },
        17009: {
            "material_list": [
                {"id": 20001, "num": potion_count},
            ],
        },
    }


class _MemorySettingsStore:
    def __init__(self):
        self.state = {"revision": 0, "role_transactions": []}

    def snapshot(self):
        return deepcopy(self.state)

    def commit_role_transaction(self, transaction, *, expected_revision):
        if expected_revision != self.state["revision"]:
            raise RuntimeError("revision-conflict")
        self.state["role_transactions"].append(deepcopy(transaction))
        self.state["revision"] += 1

    def commit_role_transactions(self, transactions, *, expected_revision):
        if expected_revision != self.state["revision"]:
            raise RuntimeError("revision-conflict")
        self.state["role_transactions"].extend(deepcopy(transactions))
        self.state["revision"] += 1


class _ResourcePlan:
    def __init__(self, codec, values, *, now=None, balances=None, sources=None):
        self._codec = codec
        self._now_value = values[10503]["timestamp"] + 60 if now is None else now
        self._values = deepcopy(values)
        self._seed = {"records": [
            {"command": command, "values": deepcopy(value)}
            for command, value in values.items()
        ]}
        self._role_transactions_enabled = True
        self._settings_store = _MemorySettingsStore()
        materials = values.get(17009, {}).get("material_list", [])
        currencies = values.get(15009, {}).get("currency_list", [])
        material_counts = {
            row["id"]: row["num"] for row in materials
            if type(row) is dict and type(row.get("id")) is int and type(row.get("num")) is int
        }
        currency_counts = {
            row["id"]: row["num"] for row in currencies
            if type(row) is dict and type(row.get("id")) is int and type(row.get("num")) is int
        }
        self._balances = ({**currency_counts, **material_counts}
                          if balances is None else dict(balances))
        self._sources = ({1: 15009, 4: 15009,
                          **{item_id: 17009 for item_id in material_counts}}
                         if sources is None else dict(sources))

    def _now(self):
        return self._now_value

    def _daily_sign_snapshot(self, now, settings, *, include_role_transactions=True):
        return None, [], dict(self._balances), dict(self._sources)

    def _role_projection(self, now, settings, balances, sources):
        projector = resources.ResourceProjector(self._values)
        next_balances, next_sources = dict(balances), dict(sources)
        row_rewards = []
        for transaction in settings.get("role_transactions", []):
            if transaction.get("kind") in resources.TRANSACTION_KINDS:
                row_rewards.append(projector.apply(transaction, next_balances, next_sources))
            else:
                row_rewards.append([])
        return {}, next_balances, next_sources, row_rewards

    def _save_setting(self, kind, *values):
        if kind == "role_transaction":
            transaction, revision = values
            self._settings_store.commit_role_transaction(
                transaction, expected_revision=revision,
            )
        elif kind == "role_transactions":
            transactions, revision = values
            self._settings_store.commit_role_transactions(
                transactions, expected_revision=revision,
            )
        else:
            raise AssertionError(kind)


class _ResourceConnection:
    def __init__(self, plan, codec):
        self._plan = plan
        self._codec = codec
        self._next_server_index = 1
        self._last_request_index = 0
        self._last_ack = 0
        self._highest_server_index = 0
        self._events = []

    def _decode_owned_rpc(self, frame, message, code, fields):
        request = self._codec.decode(message, frame.body)
        if set(request) != fields:
            self._reject(frame.command, code)
        return request

    def _reject(self, command, code):
        raise AssertionError((command, code))

    @staticmethod
    def _server_frame(command, body, server_index, *, index):
        return SimpleNamespace(
            command=command, body=body, server_index=server_index, index=index,
        )


class H07LocalResourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _transaction(self, kind, target_id, timestamp, items=None):
        return {
            "kind": kind,
            "target_id": target_id,
            "items": [] if items is None else items,
            "timestamp": timestamp,
        }

    def _rpc(self, plan, command, message, request_values, *, index=1):
        body = self.codec.encode(message, request_values)
        frame = ClientFrame(command, index, 0, body, 8)
        connection = _ResourceConnection(plan, self.codec)
        return connection, frame, resources.handle_resource_rpc(connection, frame)

    def _decode(self, command, frame):
        return self.codec.decode(f"p{command // 1000}_pb.sc_{command}", frame.body)

    def test_rule_targets_potions_and_hash_are_pinned(self):
        self.assertEqual(len(resources.RULES_SHA256), 64)
        self.assertEqual(resources.POTION_RULES[20001], 30)
        self.assertEqual(resources.POTION_RULES[20003], 120)
        self.assertNotIn(10009, resources.POTION_RULES)
        self.assertEqual(resources.allowed_resource_targets(), {
            "stamina_purchase": {1},
            "gold_purchase": {2},
            "stamina_dessert": {11, 18},
            "stamina_item": set(resources.POTION_RULES),
            "station_weekly_open": {1},
        })

    def test_station_open_is_idempotent_and_weekly_reset_is_monday_0500(self):
        anchor = _local_epoch(2026, 10, 18, 6)  # Sunday
        values = _values(anchor=anchor, station_open=1)
        before = deepcopy(values)
        projector = resources.ResourceProjector(values)
        monday_0459 = _local_epoch(2026, 10, 19, 4, 59)
        projector.advance(monday_0459)
        self.assertEqual(projector.values()[67001]["weekly_scene_open"], 1)
        monday_0500 = _local_epoch(2026, 10, 19, 5)
        projector.advance(monday_0500)
        self.assertEqual(projector.values()[67001]["weekly_scene_open"], 0)
        rewards = projector.apply(self._transaction(
            "station_weekly_open", 1, monday_0500 + 1,
        ))
        self.assertEqual(rewards, [])
        self.assertEqual(projector.values()[67001]["weekly_scene_open"], 1)
        self.assertEqual(values, before)  # metadata-only projection never mutates seed

    def test_daily_flags_reset_at_0500_and_seed_claim_survives_within_day(self):
        anchor = _local_epoch(2026, 10, 19, 6)
        values = _values(anchor=anchor, dessert_got=True)
        values[15007]["left_time_fatigue"] = 4
        projector = resources.ResourceProjector(values)
        projector.advance(_local_epoch(2026, 10, 20, 4, 59))
        self.assertTrue(projector.values()[12045]["daily_fatigue_dessert_list"][0]["is_got"])
        projector.advance(_local_epoch(2026, 10, 20, 5))
        self.assertEqual(
            projector.values()[12045]["daily_fatigue_dessert_list"],
            [{"type": 11, "is_got": False}, {"type": 18, "is_got": False}],
        )
        self.assertEqual(projector.values()[15007]["left_time_fatigue"], 0)

    def test_dessert_deadlines_are_strict_and_keep_prior_refresh_window_until_0500(self):
        for dessert_type, hour in ((11, 11), (18, 18)):
            deadline = _local_epoch(2026, 10, 20, hour)
            with self.subTest(dessert_type=dessert_type):
                self.assertTrue(resources.daily_dessert_is_eligible(
                    _local_epoch(2026, 10, 20, 0), dessert_type,
                ))
                self.assertTrue(resources.daily_dessert_is_eligible(
                    _local_epoch(2026, 10, 20, 4, 59), dessert_type,
                ))
                self.assertFalse(resources.daily_dessert_is_eligible(
                    _local_epoch(2026, 10, 20, 5), dessert_type,
                ))
                self.assertFalse(resources.daily_dessert_is_eligible(deadline - 1, dessert_type))
                self.assertFalse(resources.daily_dessert_is_eligible(deadline, dessert_type))
                self.assertTrue(resources.daily_dessert_is_eligible(deadline + 1, dessert_type))

        values = _values(anchor=_local_epoch(2026, 10, 19, 6))
        projector = resources.ResourceProjector(values)
        claim_time = _local_epoch(2026, 10, 20, 4, 59)
        self.assertEqual(projector.apply(self._transaction(
            "stamina_dessert", 11, claim_time,
        )), [{"id": 4, "num": 30}])
        self.assertTrue(projector.values()[12045]["daily_fatigue_dessert_list"][0]["is_got"])
        projector.advance(_local_epoch(2026, 10, 20, 5))
        self.assertFalse(projector.values()[12045]["daily_fatigue_dessert_list"][0]["is_got"])

    def test_potion_apply_is_atomic_and_returns_derived_stamina(self):
        values = _values(stamina=700, potion_count=2)
        seed_before = deepcopy(values)
        balances = {1: 100, 4: 700, 20001: 2}
        sources = {1: 15009, 4: 15009, 20001: 17009}
        projector = resources.ResourceProjector(values)
        rewards = projector.apply(
            self._transaction("stamina_item", 20001, values[10503]["timestamp"] + 1,
                              [{"id": 20001, "num": 2}]),
            balances,
            sources,
        )
        self.assertEqual(rewards, [{"id": 4, "num": 60}])
        self.assertEqual(balances, {1: 100, 4: 760, 20001: 0})
        self.assertEqual(sources, {1: 15009, 4: 15009, 20001: 17009})
        self.assertEqual(values, seed_before)

    def test_insufficient_or_overflow_potion_does_not_mutate_inputs(self):
        values = _values(stamina=990, potion_count=0)
        transaction = self._transaction(
            "stamina_item", 20001, values[10503]["timestamp"] + 1,
            [{"id": 20001, "num": 1}],
        )
        projector = resources.ResourceProjector(values)
        balances = {1: 100, 4: 990, 20001: 0}
        sources = {1: 15009, 4: 15009, 20001: 17009}
        before_balances, before_sources = deepcopy(balances), deepcopy(sources)
        with self.assertRaisesRegex(ValueError, "resource-inventory-insufficient"):
            projector.apply(transaction, balances, sources)
        self.assertEqual(balances, before_balances)
        self.assertEqual(sources, before_sources)

        values = _values(stamina=990, potion_count=1)
        projector = resources.ResourceProjector(values)
        balances = {1: 100, 4: 990, 20001: 1}
        sources = {1: 15009, 4: 15009, 20001: 17009}
        before_balances, before_sources = deepcopy(balances), deepcopy(sources)
        with self.assertRaisesRegex(ValueError, "resource-stamina-cap"):
            projector.apply(transaction, balances, sources)
        self.assertEqual(balances, before_balances)
        self.assertEqual(sources, before_sources)

    def test_missing_inventory_provider_rejects_without_mutating_seed(self):
        values = _values()
        values.pop(17009)
        before = deepcopy(values)
        projector = resources.ResourceProjector(values)
        balances = {1: 100, 4: 700, 20001: 1}
        sources = {1: 15009, 4: 15009, 20001: 17009}
        with self.assertRaisesRegex(ValueError, "resource-provider-missing"):
            projector.apply(self._transaction(
                "stamina_item", 20001, values[10503]["timestamp"] + 1,
                [{"id": 20001, "num": 1}],
            ), balances, sources)
        self.assertEqual(values, before)
        self.assertEqual(balances, {1: 100, 4: 700, 20001: 1})

    def test_purchase_uses_preincrement_tier_at_third_and_tenth_purchase(self):
        for starting_count, expected_cost in ((2, 50), (9, 200)):
            with self.subTest(starting_count=starting_count):
                values = _values(stamina=700)
                values[15007]["left_time_fatigue"] = starting_count
                projector = resources.ResourceProjector(values)
                balances = {1: 500, 4: 700}
                sources = {1: 15009, 4: 15009}
                rewards = projector.apply(
                    self._transaction(
                        "stamina_purchase", 1,
                        values[10503]["timestamp"] + 1,
                    ),
                    balances,
                    sources,
                )
                self.assertEqual(rewards, [{"id": 4, "num": 60}])
                self.assertEqual(balances[1], 500 - expected_cost)
                self.assertEqual(balances[4], 760)
                self.assertEqual(projector.values()[15007]["left_time_fatigue"], starting_count + 1)
                self.assertEqual(projector.values()[12089]["total_buy_fatigue_times"], 1)

    def test_purchase_tenth_limit_rejects_without_mutating_any_state(self):
        values = _values(stamina=700)
        values[15007]["left_time_fatigue"] = 10
        projector = resources.ResourceProjector(values)
        balances = {1: 500, 4: 700}
        sources = {1: 15009, 4: 15009}
        before_values = projector.values()
        before_balances, before_sources = deepcopy(balances), deepcopy(sources)
        with self.assertRaisesRegex(ValueError, "resource-purchase-limit"):
            projector.apply(
                self._transaction(
                    "stamina_purchase", 1,
                    values[10503]["timestamp"] + 1,
                ),
                balances,
                sources,
            )
        self.assertEqual(projector.values(), before_values)
        self.assertEqual(balances, before_balances)
        self.assertEqual(sources, before_sources)

    def test_overlay_replays_without_mutating_seed_or_settings(self):
        values = _values()
        transaction = self._transaction(
            "station_weekly_open", 1, values[10503]["timestamp"] + 1,
        )
        settings = {"role_transactions": [transaction]}
        values_before, settings_before = deepcopy(values), deepcopy(settings)
        rendered = resources.render_resource_overlay(
            values, settings, values[10503]["timestamp"] + 2,
        )
        self.assertEqual(rendered[67001]["weekly_scene_open"], 1)
        self.assertEqual(values, values_before)
        self.assertEqual(settings, settings_before)

    def test_overlay_tolerates_missing_or_zero_clock_only_without_resource_intents(self):
        for clock_mode in ("missing", "zero"):
            values = _values()
            if clock_mode == "missing":
                values.pop(10503)
            else:
                values[10503]["timestamp"] = 0
            values_before = deepcopy(values)
            unrelated_settings = {"role_transactions": [{
                "kind": "favor_gift", "target_id": 1084,
                "items": [{"id": 50002, "num": 1}], "timestamp": 1,
            }]}
            self.assertEqual(
                resources.render_resource_overlay(values, unrelated_settings, 1),
                values_before,
            )
            with self.assertRaises(ValueError):
                resources.render_resource_overlay(values, {"role_transactions": [{
                    "kind": "station_weekly_open", "target_id": 1,
                    "items": [], "timestamp": 1,
                }]}, 1)

    def test_rpc_station_commit_and_duplicate_are_atomic(self):
        values = _values()
        plan = _ResourcePlan(self.codec, values)
        connection, frame, replies = self._rpc(
            plan, 67012, "p67_pb.cs_67012", {},
        )
        self.assertEqual([row.command for row in replies], [67013])
        self.assertEqual(self._decode(67013, replies[0]), {"result": 0})
        committed = plan._settings_store.snapshot()["role_transactions"]
        self.assertEqual([row["kind"] for row in committed], ["station_weekly_open"])

        connection2 = _ResourceConnection(plan, self.codec)
        duplicate = ClientFrame(67012, 2, 0, self.codec.encode("p67_pb.cs_67012", {}), 8)
        replies = resources.handle_resource_rpc(connection2, duplicate)
        self.assertEqual([row.command for row in replies], [67013])
        self.assertEqual(self._decode(67013, replies[0]), {"result": 0})
        self.assertEqual(len(plan._settings_store.snapshot()["role_transactions"]), 1)

    def test_rpc_potion_emits_absolute_inventory_then_drop_list(self):
        values = _values(stamina=700, potion_count=1)
        plan = _ResourcePlan(self.codec, values)
        connection, frame, replies = self._rpc(
            plan, 17012, "p17_pb.cs_17012",
            {"use_item_list": [{"item_info": {"id": 20001, "num": 1}, "use_list": []}]},
        )
        self.assertEqual([row.command for row in replies], [17023, 17013])
        self.assertEqual(self._decode(17023, replies[0])["normal_items"], [
            {"id": 4, "num": 730}, {"id": 20001, "num": 0},
        ])
        self.assertEqual(self._decode(17013, replies[1]), {
            "result": 0, "drop_list": [{"id": 4, "num": 30}],
        })
        self.assertEqual(len(plan._settings_store.snapshot()["role_transactions"]), 1)

    def test_rpc_item_intent_allows_a_second_purchase_of_the_same_potion(self):
        values = _values(stamina=700, potion_count=2)
        plan = _ResourcePlan(self.codec, values)
        connection = _ResourceConnection(plan, self.codec)
        frames = []
        for index in (1, 2):
            body = self.codec.encode("p17_pb.cs_17012", {
                "use_item_list": [{
                    "item_info": {"id": 20001, "num": 1},
                    "use_list": [],
                }],
            })
            request = ClientFrame(17012, index, 0, body, 8)
            frames.append(resources.handle_resource_rpc(connection, request))
        self.assertEqual([row.command for row in frames[0]], [17023, 17013])
        self.assertEqual([row.command for row in frames[1]], [17023, 17013])
        self.assertEqual(len(plan._settings_store.snapshot()["role_transactions"]), 2)
        final_balances = plan._role_projection(
            plan._now(), plan._settings_store.snapshot(),
            *plan._daily_sign_snapshot(plan._now(), plan._settings_store.snapshot())[-2:],
        )[1]
        self.assertEqual(final_balances[4], 760)
        self.assertEqual(final_balances[20001], 0)

    def test_rpc_multiple_potion_types_commit_atomically_and_replay_after_restart(self):
        values = _values(stamina=700, potion_count=2)
        values[17009]["material_list"].append({"id": 20002, "num": 1})
        plan = _ResourcePlan(self.codec, values)
        request_values = {"use_item_list": [
            {"item_info": {"id": 20001, "num": 2}, "use_list": []},
            {"item_info": {"id": 20002, "num": 1}, "use_list": []},
        ]}
        _connection, _frame, replies = self._rpc(
            plan, 17012, "p17_pb.cs_17012", request_values,
        )
        self.assertEqual([row.command for row in replies], [17023, 17013])
        self.assertEqual(self._decode(17023, replies[0])["normal_items"], [
            {"id": 4, "num": 820},
            {"id": 20001, "num": 0},
            {"id": 20002, "num": 0},
        ])
        self.assertEqual(self._decode(17013, replies[1]), {
            "result": 0, "drop_list": [{"id": 4, "num": 120}],
        })
        committed = plan._settings_store.snapshot()
        self.assertEqual(len(committed["role_transactions"]), 2)
        self.assertEqual([row["target_id"] for row in committed["role_transactions"]], [20001, 20002])

        restarted = _ResourcePlan(self.codec, values)
        restarted._settings_store.state = deepcopy(committed)
        settings, now = restarted._settings_store.snapshot(), restarted._now()
        _day, _days, initial, sources = restarted._daily_sign_snapshot(now, settings)
        _own, balances, final_sources, _rewards = restarted._role_projection(
            now, settings, initial, sources,
        )
        self.assertEqual((balances[4], balances[20001], balances[20002]), (820, 0, 0))
        self.assertEqual((final_sources[4], final_sources[20001], final_sources[20002]),
                         (15009, 17009, 17009))

    def test_rpc_second_potion_insufficient_or_batch_cap_returns_result2_without_write(self):
        insufficient = _values(stamina=700, potion_count=1)
        insufficient[17009]["material_list"].append({"id": 20002, "num": 0})
        over_cap = _values(stamina=940, potion_count=1)
        over_cap[17009]["material_list"].append({"id": 20002, "num": 1})
        request_values = {"use_item_list": [
            {"item_info": {"id": 20001, "num": 1}, "use_list": []},
            {"item_info": {"id": 20002, "num": 1}, "use_list": []},
        ]}
        for values in (insufficient, over_cap):
            plan = _ResourcePlan(self.codec, values)
            _connection, _frame, replies = self._rpc(
                plan, 17012, "p17_pb.cs_17012", request_values,
            )
            self.assertEqual([row.command for row in replies], [17013])
            self.assertEqual(self._decode(17013, replies[0]), {"result": 2})
            self.assertEqual(plan._settings_store.snapshot()["role_transactions"], [])

    def test_rpc_duplicate_potion_ids_are_rejected_as_one_atomic_request(self):
        values = _values(stamina=700, potion_count=2)
        plan = _ResourcePlan(self.codec, values)
        _connection, _frame, replies = self._rpc(
            plan, 17012, "p17_pb.cs_17012", {"use_item_list": [
                {"item_info": {"id": 20001, "num": 1}, "use_list": []},
                {"item_info": {"id": 20001, "num": 1}, "use_list": []},
            ]},
        )
        self.assertEqual([row.command for row in replies], [17013])
        self.assertEqual(self._decode(17013, replies[0]), {"result": 2})
        self.assertEqual(plan._settings_store.snapshot()["role_transactions"], [])

    def test_rpc_potion_overflow_and_missing_provider_return_result2_without_write(self):
        for values in (_values(stamina=990, potion_count=1),
                       _values(stamina=700, potion_count=0),
                       {key: value for key, value in _values(stamina=700).items() if key != 17009}):
            plan = _ResourcePlan(self.codec, values)
            _connection, _frame, replies = self._rpc(
                plan, 17012, "p17_pb.cs_17012",
                {"use_item_list": [{"item_info": {"id": 20001, "num": 1}, "use_list": []}]},
            )
            self.assertEqual([row.command for row in replies], [17013])
            self.assertEqual(self._decode(17013, replies[0]), {"result": 2})
            self.assertEqual(plan._settings_store.snapshot()["role_transactions"], [])

    def test_rpc_purchase_succeeds_and_dessert_observes_release_time(self):
        values = _values()
        plan = _ResourcePlan(self.codec, values)
        _connection, _frame, replies = self._rpc(
            plan, 15016, "p15_pb.cs_15016", {"num": 0},
        )
        self.assertEqual([row.command for row in replies], [17023, 15007, 12089, 15017])
        self.assertEqual(self._decode(15007, replies[1]), {
            "left_time_coin": 0, "left_time_fatigue": 1,
        })
        self.assertEqual(self._decode(12089, replies[2])["total_buy_fatigue_times"], 1)
        self.assertEqual(self._decode(15017, replies[3]), {
            "result": 0, "reward_list": [{"id": 4, "num": 60}],
        })
        self.assertEqual(len(plan._settings_store.snapshot()["role_transactions"]), 1)
        self.assertEqual(plan._settings_store.snapshot()["role_transactions"][0]["kind"], "stamina_purchase")

        plan = _ResourcePlan(self.codec, _values())
        _connection, _frame, replies = self._rpc(
            plan, 12046, "p12_pb.cs_12046", {"type": 11},
        )
        self.assertEqual(self._decode(12047, replies[0]), {"result": 2})
        self.assertEqual(plan._settings_store.snapshot()["role_transactions"], [])

    def test_rpc_dessert_opens_one_second_after_1100_and_pushes_updated_state(self):
        values = _values()
        plan = _ResourcePlan(self.codec, values, now=_local_epoch(2026, 10, 19, 11) + 1)
        _connection, _frame, replies = self._rpc(
            plan, 12046, "p12_pb.cs_12046", {"type": 11},
        )
        self.assertEqual([row.command for row in replies], [17023, 12047, 12045])
        self.assertEqual(self._decode(12047, replies[1]), {"result": 0})
        self.assertEqual(self._decode(12045, replies[2])["daily_fatigue_dessert_list"], [
            {"type": 11, "is_got": True}, {"type": 18, "is_got": False},
        ])
        self.assertEqual(len(plan._settings_store.snapshot()["role_transactions"]), 1)

    def test_rpc_purchase_notifies_existing_task_6006_after_response(self):
        values = _values()
        values[28001] = {"assignment_list": [{
            "id": 6006, "progress": 0, "complete_flag": 0,
            "expired_timestamp": 0,
        }]}
        plan = _ResourcePlan(self.codec, values)
        _connection, _frame, replies = self._rpc(
            plan, 15016, "p15_pb.cs_15016", {"num": 0},
        )
        self.assertEqual([row.command for row in replies], [17023, 15007, 12089, 15017, 28007])
        self.assertEqual(self._decode(15017, replies[3]), {
            "result": 0, "reward_list": [{"id": 4, "num": 60}],
        })
        self.assertEqual(self._decode(28007, replies[4]), {
            "progress_list": [{
                "id": 6006, "progress": 1, "complete_flag": 0,
                "expired_timestamp": 0,
            }],
        })

    def test_rpc_unaffordable_purchase_does_not_write_or_notify_task(self):
        values = _values()
        values[28001] = {"assignment_list": [{
            "id": 6006, "progress": 0, "complete_flag": 0,
            "expired_timestamp": 0,
        }]}
        plan = _ResourcePlan(self.codec, values, balances={1: 0, 4: 700},
                             sources={1: 15009, 4: 15009})
        _connection, _frame, replies = self._rpc(
            plan, 15016, "p15_pb.cs_15016", {"num": 0},
        )
        self.assertEqual([row.command for row in replies], [15017])
        self.assertEqual(self._decode(15017, replies[0]), {"result": 2})
        self.assertEqual(plan._settings_store.snapshot()["role_transactions"], [])

    def test_rpc_already_claimed_dessert_returns_success_without_a_transaction(self):
        values = _values(dessert_got=True)
        plan = _ResourcePlan(self.codec, values)
        _connection, _frame, replies = self._rpc(
            plan, 12046, "p12_pb.cs_12046", {"type": 11},
        )
        self.assertEqual(self._decode(12047, replies[0]), {"result": 0})
        self.assertEqual(plan._settings_store.snapshot()["role_transactions"], [])


if __name__ == "__main__":
    unittest.main()
