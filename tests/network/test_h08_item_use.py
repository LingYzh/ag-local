from __future__ import annotations

from collections import Counter
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research.current_config_tables import plain, read_constant_return
from v5_server.business import h08_item_use as item_use
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import InitializationError, OwnAccountConnection
from v5_server.business.h07_settings_store import SettingsStoreError
from v5_server.business import h07_local_resources as local_resources
from v5_server.network.codec import Codec, CodecError
from v5_server.network.framing import ClientFrame
from v5_server.business.h08_mail_catalog import ITEM_ROWS, PROVIDER_BY_ITEM


_SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
_ITEM_CFG_PATH = ROOT / "qa" / "h07" / "current-assets-20261016-d" / "ItemCfg.lua.bytes"
_ITEM_CFG_SHA256 = "dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09"
_CATALOG_SHA256 = "983784cf3209e4d06c3ad107adf6d65f37c97d62e073b11e67cc30f7d8c92c8f"
_NOW = 1_792_896_000
_UINT32_MAX = 0xFFFFFFFF


def _values(*, currencies=None, materials=None):
    return {
        15009: {"currency_list": deepcopy(currencies or [])},
        17009: {"material_list": deepcopy(materials or [])},
    }


def _balances(values):
    balances, sources = {}, {}
    for provider, field in ((15009, "currency_list"), (17009, "material_list"),
                            (58001, "furnitures")):
        for row in values.get(provider, {}).get(field, []):
            ident = row["furniture_id"] if provider == 58001 else row["id"]
            balances[ident] = row["num"]
            sources[ident] = provider
    return balances, sources


class _MemorySettingsStore:
    def __init__(self):
        self.state = {"revision": 0, "role_transactions": []}
        self.fail_commit = None
        self.events = []

    def snapshot(self):
        return deepcopy(self.state)

    def commit_role_transaction(self, transaction, *, expected_revision):
        self.events.append("commit")
        if self.fail_commit is not None:
            raise SettingsStoreError(self.fail_commit)
        if expected_revision != self.state["revision"]:
            raise SettingsStoreError("revision-conflict")
        self.state["role_transactions"].append(deepcopy(transaction))
        self.state["revision"] += 1


class _Plan:
    def __init__(self, codec, values):
        self._codec = codec
        self._values = deepcopy(values)
        self._seed = {"records": [
            {"command": command, "values": deepcopy(value)}
            for command, value in self._values.items()
        ]}
        self._role_transactions_enabled = True
        self._settings_store = _MemorySettingsStore()
        self._settings_store._allowed_role_targets = {
            "servant_lock": {row["uid"] for row in self._values.get(46011, {}).get("servant_list", [])},
            "equip_lock": {row["equip_id"] for row in self._values.get(13009, {}).get("equip_list", [])},
        }
        self._now_value = _NOW
        self.fail_save = None

    def _now(self):
        return self._now_value

    def _daily_sign_snapshot(self, now, settings, *, include_role_transactions=True):
        return None, [], *_balances(self._values)

    def _role_projection(self, now, settings, balances, sources, *, provider_overlays=None):
        from v5_server.business.h07_gear_rpc import preview_values_with_balances
        own = deepcopy(self._values.get(14009, {}))
        values = deepcopy(self._values)
        next_balances, next_sources = dict(balances), dict(sources)
        projector = item_use.Projector(self._values)
        row_rewards = []
        for transaction in settings.get("role_transactions", []):
            if transaction.get("kind") not in item_use.TRANSACTION_KINDS:
                raise ValueError("unexpected-test-transaction")
            row_rewards.append(projector.apply(
                transaction, own, preview_values_with_balances(values, next_balances, next_sources),
                next_balances, next_sources,
            ))
            values.update(projector._provider_updates)
        if provider_overlays is not None:
            provider_overlays.update(values)
        return own, next_balances, next_sources, row_rewards

    def _save_setting(self, kind, *values):
        if kind != "role_transaction":
            raise AssertionError(kind)
        if self.fail_save is not None:
            raise self.fail_save
        transaction, revision = values
        self._settings_store.commit_role_transaction(
            transaction, expected_revision=revision,
        )


class _RecordingCodec:
    def __init__(self, codec, events=None, fail_message=None):
        self._codec = codec
        self.events = [] if events is None else events
        self.fail_message = fail_message

    def decode(self, message, body):
        return self._codec.decode(message, body)

    def encode(self, message, values):
        self.events.append("encode:" + message)
        if message == self.fail_message:
            raise CodecError("synthetic-encode-failure")
        return self._codec.encode(message, values)


def _connection(plan):
    connection = OwnAccountConnection.__new__(OwnAccountConnection)
    connection._plan = plan
    connection._state = "initialized"
    connection.kind = "game"
    connection._events = []
    connection._next_server_index = 1
    connection._last_request_index = 0
    connection._last_ack = 0
    connection._highest_server_index = 0
    return connection


def _request(codec, request, *, index=1):
    body = codec.encode("p17_pb.cs_17012", request)
    frame = ClientFrame(17012, index, 0, body, 8)
    return frame, codec.decode("p17_pb.cs_17012", body)


def _dispatcher_values():
    anchor = _NOW - 60
    return {
        10503: {
            "timestamp": anchor, "verify_timestamp": anchor,
            "next_refresh_time": anchor + 23 * 3600,
            "next_weekly_refresh_time": anchor + 6 * 86400,
            "next_monthly_refresh_time": anchor + 12 * 86400,
        },
        12045: {"daily_fatigue_dessert_list": [
            {"type": 11, "is_got": False}, {"type": 18, "is_got": False},
        ]},
        15007: {"left_time_coin": 0, "left_time_fatigue": 0},
        12089: {
            "is_first_draw": 0, "is_first_draw_limited": 0,
            "is_first_draw_lucky": 0, "total_buy_fatigue_times": 0,
        },
        67001: {
            "mimir": [], "explore_queue": [], "weekly_time": 0,
            "daily_time": 0, "weekly_reward_state": 0,
            "weekly_scene_open": 0, "total_explore_c": 0,
        },
        15009: {"currency_list": [
            {"id": 1, "num": 100, "time_valid": 0},
            {"id": 2, "num": 0, "time_valid": 0},
            {"id": 4, "num": 700, "time_valid": 0},
        ], "last_fatigue_recover_time": anchor},
        17009: {"material_list": [
            {"id": 20001, "num": 2}, {"id": 22001, "num": 1},
        ]},
    }


class _DispatcherPlan(_Plan):
    def __init__(self, codec):
        super().__init__(codec, _dispatcher_values())

    def _role_projection(self, now, settings, balances, sources):
        own = {}
        next_balances, next_sources = dict(balances), dict(sources)
        item_projector = item_use.Projector(self._values)
        resource_projector = local_resources.ResourceProjector(self._values)
        row_rewards = []
        for transaction in settings.get("role_transactions", []):
            if transaction.get("kind") in local_resources.TRANSACTION_KINDS:
                row_rewards.append(resource_projector.apply(
                    transaction, next_balances, next_sources,
                ))
            elif transaction.get("kind") == "ordinary_item_use":
                row_rewards.append(item_projector.apply(
                    transaction, own, self._values, next_balances, next_sources,
                ))
            else:
                raise ValueError("unexpected-dispatcher-transaction")
        return own, next_balances, next_sources, row_rewards


class H08ItemUseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def test_wish_box_records_a_server_roll_and_replays_without_rerolling(self):
        req = {"use_item_list": [{"item_info": {"id": 30041, "num": 2}}]}
        with patch("random.SystemRandom.choices", return_value=[0, 3]):
            tx = item_use.make_transaction(17012, req, _NOW)
        with patch("random.SystemRandom.choices", side_effect=AssertionError("reroll")):
            self.assertEqual(item_use._effects(deepcopy(tx)), ({30041: 2}, {2530000: 1, 1: 4000}))
        req["use_item_list"][0]["use_list"] = [1]
        self.assertIsNone(item_use.make_transaction(17012, req, _NOW))

    def test_hodur_voucher_uses_the_skin_from_itemcfg2(self):
        from v5_server.business.h08_item_grants import ITEM_RULES
        rule = ITEM_RULES[1037011]
        self.assertEqual((rule["source_table"], rule["param"]["1"]), ("ItemCfg2", 103701))
        request = {"use_item_list": [{"item_info": {"id": 1037011, "num": 1}}]}
        transaction = item_use.make_transaction(17012, request, _NOW)
        self.assertEqual(transaction["kind"], "asset_item_use")
        self.assertEqual(item_use.FIXED_SKIN_VOUCHERS[1037011], ((rule["param"]["1"], 1),))

    def test_frozen_config_matches_all_enabled_fixed_and_choice_packages(self):
        raw = _ITEM_CFG_PATH.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), _ITEM_CFG_SHA256)
        items = plain(read_constant_return("ItemCfg.lua", raw))
        configured = {
            int(key): row for key, row in items.items()
            if key.isdigit() and type(row) is dict and row.get("id") in (
                set(item_use.FIXED_PACKAGES) | set(item_use.CHOICE_PACKAGES)
            )
        }
        expected_ids = (set(item_use.FIXED_PACKAGES) - set(item_use.FIXED_SKIN_VOUCHERS)) | set(item_use.CHOICE_PACKAGES)
        self.assertEqual(set(configured), expected_ids)
        self.assertEqual(len(expected_ids), 57)

        for item_id, (reward_id, amount) in item_use.FIXED_CURRENCY_PACKAGES.items():
            row = configured[item_id]
            self.assertEqual((row["type"], row["sub_type"], row["use"]), (4, 402, 1))
            self.assertNotIn("time", row)
            self.assertEqual(row["param"], [[reward_id, amount]])
        for item_id, rewards in item_use.FIXED_MATERIAL_PACKAGES.items():
            row = configured[item_id]
            self.assertEqual((row['type'], row['sub_type'], row['use'], row['limit']), (5, 501, 1, 0))
            self.assertNotIn('time', row)
            self.assertEqual(row['param'], [list(reward) for reward in rewards])
        for item_id, options in item_use.CHOICE_PACKAGES.items():
            row = configured[item_id]
            subtype = (516 if item_id in item_use.FRAGMENT_MULTI_CHOICE_PACKAGES
                       else 515 if item_id in item_use.SERVANT_CHOICE_PACKAGES
                       else 508 if 30091 <= item_id <= 30097 else 504)
            self.assertEqual((row["type"], row["sub_type"], row["use"]), (5, subtype, 1))
            self.assertNotIn("time", row)
            self.assertEqual(row["param"], [list(option) for option in options])

        for item_id, rewards in item_use.FIXED_FURNITURE_PACKAGES.items():
            self.assertEqual(configured[item_id]['param'], [list(row) for row in rewards])
            self.assertEqual((configured[item_id]['type'], configured[item_id]['sub_type'],
                              configured[item_id]['use']), (5, 501 if item_id == 30064 else 518, 1))
            self.assertNotIn('time', configured[item_id])
        choices = [options for item_id, options in item_use.CHOICE_PACKAGES.items()
                   if 30091 <= item_id <= 30097]
        self.assertEqual(Counter(map(len, choices)), Counter({2: 4, 8: 3}))
        self.assertEqual(sum(map(len, choices)), 32)
        rows = {row["id"]: row for row in ITEM_ROWS}
        self.assertEqual(item_use._ITEM_CATALOG_SHA256, _CATALOG_SHA256)
        for item_id in expected_ids:
            self.assertEqual(PROVIDER_BY_ITEM[item_id], 17009)
            self.assertEqual(rows[item_id]["provider"], 17009)
        for reward_id, provider_id in item_use._OUTPUT_PROVIDERS.items():
            if reward_id not in PROVIDER_BY_ITEM:
                self.assertTrue(90007 <= reward_id <= 90010 or 91020 <= reward_id <= 91024
                                or 952201 <= reward_id <= 952231
                                or 952601 <= reward_id <= 952620)
                self.assertIn(provider_id, (17009, 58001))
                continue
            self.assertEqual(PROVIDER_BY_ITEM[reward_id], provider_id)
            self.assertEqual(rows[reward_id]["provider"], provider_id)
        self.assertEqual(item_use.RPC_SPECS, {})
        self.assertEqual(item_use.TRANSACTION_KINDS, frozenset({"ordinary_item_use", "asset_item_use", "hero_item_use",
            "timed_item_choice", "timed_item_activate", "timed_item_expire",
            "timed_material_grant", "timed_material_spend"}))
        self.assertTrue(item_use.NO_TASK_EFFECT)
        self.assertEqual(item_use.TASK_TRANSACTION_KINDS, frozenset({"asset_item_use"}))

    def test_target_requires_the_17009_material_list(self):
        self.assertEqual(item_use.allowed_targets(_values()), {kind: {1} for kind in item_use.TRANSACTION_KINDS})
        self.assertEqual(item_use.allowed_targets({17009: {}}), {})
        self.assertEqual(item_use.allowed_targets({17009: {"material_list": None}}), {})

    def test_furniture_box_preserves_gift_counts_and_replays_without_seed_mutation(self):
        values = _values(materials=[{"id": 30064, "num": 2}])
        values[58001] = {"furnitures": [
            {"furniture_id": 952203, "num": 6, "give_num": 2},
        ]}
        original = deepcopy(values)
        plan = _Plan(self.codec, values)
        connection = _connection(plan)
        frame, request = _request(self.codec, {"use_item_list": [
            {"item_info": {"id": 30064, "num": 1}},
        ]})
        replies = item_use.handle_item_use_rpc(connection, frame, request)
        push = self.codec.decode("p17_pb.sc_17023", replies[0].body)
        self.assertNotIn("normal_items", push)
        rows = {row["id"]: row for row in push["back_home_list"]}
        self.assertEqual(rows[952203], {"id": 952203, "num": 10, "give_num": 2})
        self.assertEqual(rows[952207], {"id": 952207, "num": 2, "give_num": 0})
        _own, balances, sources, _rewards = plan._role_projection(
            _NOW, plan._settings_store.snapshot(), *_balances(values),
        )
        self.assertEqual((balances[952203], sources[952203], balances[30064]), (10, 58001, 1))
        self.assertEqual(values, original)
        self.assertEqual(plan._settings_store.state["revision"], 1)

    def test_furniture_overflow_is_atomic_and_bad_gift_metadata_is_rejected(self):
        values = _values(materials=[{"id": 30064, "num": 1}])
        values[58001] = {"furnitures": [
            {"furniture_id": 952203, "num": _UINT32_MAX - 3, "give_num": 9},
        ]}
        tx = item_use.make_transaction(17012, {"use_item_list": [
            {"item_info": {"id": 30064, "num": 1}},
        ]}, _NOW)
        balances, sources = _balances(values)
        before = deepcopy((values, balances, sources))
        with self.assertRaisesRegex(ValueError, "reward-overflow"):
            item_use.Projector(values).apply(tx, {}, values, balances, sources)
        self.assertEqual((values, balances, sources), before)
        values[58001]["furnitures"][0]["give_num"] = True
        with self.assertRaisesRegex(ValueError, "provider-item-invalid"):
            item_use.Projector(values).apply(tx, {}, values, balances, sources)

    def test_servant_choice_uses_server_uid_and_is_replayable(self):
        values = _values(materials=[{"id": 30059, "num": 2}])
        values[14009] = {"hero_info_list": []}
        values[46011] = {"servant_list": []}
        plan = _Plan(self.codec, values)
        connection = _connection(plan)
        frame, request = _request(self.codec, {"use_item_list": [
            {"item_info": {"id": 30059, "num": 1}, "use_list": [1]},
        ]})
        replies = item_use.handle_item_use_rpc(connection, frame, request)
        result = self.codec.decode("p17_pb.sc_17013", replies[-1].body)
        self.assertEqual(result, {"result": 0, "drop_list": [{"id": 2540006, "num": 1}]})
        weapon_rows = [row for reply in replies if reply.command == 17023
                       for row in self.codec.decode("p17_pb.sc_17023", reply.body).get("weapon_list", [])]
        self.assertEqual(weapon_rows, [{"uid": 1, "item": {"id": 2540006, "num": 1}}])
        saved = plan._settings_store.snapshot()
        self.assertEqual(saved["role_transactions"][0]["request"]["servant_uids"], [1])
        overlays = {}
        plan._role_projection(_NOW, saved, *_balances(values), provider_overlays=overlays)
        self.assertEqual(overlays[46011]["servant_list"], [
            {"uid": 1, "id": 2540006, "stage": 1, "is_locked": 0}])
        self.assertEqual(values[46011]["servant_list"], [])

    def test_transactions_store_only_normalized_use_intent(self):
        fixed = item_use.make_transaction(17012, {"use_item_list": [{
            "item_info": {"id": 22003, "num": 1, "time_valid": 0},
        }]}, _NOW)
        self.assertEqual(fixed, {
            "kind": "ordinary_item_use", "target_id": 1, "items": [],
            "timestamp": _NOW,
            "request": {"use_item_list": [{"id": 22003, "num": 1}]},
        })
        choice = item_use.make_transaction(17012, {"use_item_list": [{
            "item_info": {"id": 30091, "num": 1, "time_valid": 0},
            "use_list": [8],
        }]}, _NOW)
        self.assertEqual(choice["request"], {
            "use_item_list": [{"id": 30091, "num": 1, "selection_index": 8}],
        })
        item_use.validate_intent(choice)
        self.assertNotIn("drop_list", choice["request"])
        self.assertNotIn("reward", choice["request"])
        self.assertNotIn("time_valid", choice["request"]["use_item_list"][0])

    def test_request_rejects_unverified_or_malformed_shapes(self):
        cases = (
            {"use_item_list": []},
            {"use_item_list": [{"item_info": {"id": 30091, "num": 0}, "use_list": [1]}]},
            {"use_item_list": [{"item_info": {"id": 30091, "num": 2}, "use_list": [1]}]},
            {"use_item_list": [{"item_info": {"id": 30091, "num": 1}, "use_list": []}]},
            {"use_item_list": [{"item_info": {"id": 30091, "num": 1}, "use_list": [0]}]},
            {"use_item_list": [{"item_info": {"id": 30091, "num": 1}, "use_list": [9]}]},
            {"use_item_list": [{"item_info": {"id": 30091, "num": 1}, "use_list": [40309]}]},
            {"use_item_list": [{"item_info": {"id": 30091, "num": 1}, "use_list": [1, 2]}]},
            {"use_item_list": [{"item_info": {"id": 22003, "num": 1}, "use_list": [1]}]},
            {"use_item_list": [{"item_info": {"id": 22003, "num": 1000}}]},
            {"use_item_list": [{"item_info": {"id": 20001, "num": 1}, "use_list": []}]},
            {"use_item_list": [{"item_info": {"id": 30049, "num": 1}, "use_list": [1]}]},
            {"use_item_list": [{"item_info": {"id": 30054, "num": 1}, "use_list": [1]}]},
            {"use_item_list": [{"item_info": {"id": 30091, "num": 1, "time_valid": 1}, "use_list": [1]}]},
            {"use_item_list": [{"item_info": {"id": 30091, "num": True}, "use_list": [1]}]},
            {"use_item_list": [{"item_info": {"id": True, "num": 1}, "use_list": [1]}]},
            {"use_item_list": [{"item_info": {"id": 30091, "num": 1}, "use_list": [True]}]},
            {"use_item_list": [{"item_info": {"id": 30091, "num": 1, "convert_from": {"id": 2, "num": 1}}, "use_list": [1]}]},
            {"use_item_list": [
                {"item_info": {"id": 22001, "num": 1}},
                {"item_info": {"id": 22001, "num": 1}},
            ]},
            {"use_item_list": [{"item_info": {"id": 22001, "num": 1}},
                                {"item_info": {"id": 20001, "num": 1}}]},
        )
        for request in cases:
            with self.subTest(request=request):
                self.assertIsNone(item_use.make_transaction(17012, request, _NOW))
        self.assertIsNone(item_use.make_transaction(17012, {"use_item_list": [{
            "item_info": {"id": 22001, "num": 1},
        }]}, True))
        self.assertIsNone(item_use.make_transaction(17009, {"use_item_list": []}, _NOW))

    def test_projector_applies_fixed_multi_count_as_the_local_per_box_rule(self):
        values = _values(currencies=[{"id": 2, "num": 5}],
                         materials=[{"id": 22002, "num": 4}])
        tx = item_use.make_transaction(17012, {"use_item_list": [{
            "item_info": {"id": 22002, "num": 3}, "use_list": [],
        }]}, _NOW)
        trial, own_candidate, costs, refunds = item_use.Projector(values).preview(tx, {"x": 1}, values)
        self.assertEqual(own_candidate, {"x": 1})
        self.assertEqual(costs, {22002: 3})
        self.assertEqual(refunds, {2: 6_000})
        self.assertIsNone(trial._provider)
        own, balances, sources = {"x": 1}, {2: 5, 22002: 4}, {2: 15009, 22002: 17009}
        rewards = trial.apply(tx, own, values, balances, sources)
        self.assertEqual(rewards, [{"id": 2, "num": 6_000}])
        self.assertEqual(balances, {2: 6_005, 22002: 1})
        self.assertEqual(sources, {2: 15009, 22002: 17009})
        self.assertEqual(own, {"x": 1})
        self.assertEqual(trial.render_into(values), values)

    def test_projector_allows_a_durably_granted_source_absent_from_original_seed(self):
        values = _values(currencies=[], materials=[])
        tx = item_use.make_transaction(17012, {"use_item_list": [{
            "item_info": {"id": 22002, "num": 1},
        }]}, _NOW)
        balances, sources = {22002: 1}, {22002: 17009}
        rewards = item_use.Projector(values).apply(tx, {}, values, balances, sources)
        self.assertEqual(rewards, [{"id": 2, "num": 2_000}])
        self.assertEqual(balances, {22002: 0, 2: 2_000})
        self.assertEqual(sources, {22002: 17009, 2: 15009})

    def test_fixed_material_crates_aggregate_frozen_rewards_and_commit_once(self):
        ids = (30032, 30061, 30062, 30063)
        values = _values(currencies=[{'id': ident, 'num': 100} for ident in (2, 25, 43)],
                         materials=[{'id': ident, 'num': 3} for ident in ids])
        untouched = deepcopy(values)
        config = plain(read_constant_return('ItemCfg.lua', _ITEM_CFG_PATH.read_bytes()))
        expected = {}
        for ident in ids:
            for reward_id, amount in config[str(ident)]['param']:
                expected[reward_id] = expected.get(reward_id, 0) + amount * 2
        plan = _Plan(self.codec, values)
        connection = _connection(plan)
        frame, request = _request(self.codec, {'use_item_list': [
            {'item_info': {'id': ident, 'num': 2}, 'use_list': []} for ident in ids
        ]})
        replies = item_use.handle_item_use_rpc(connection, frame, request)
        self.assertEqual([row.command for row in replies], [17023, 17023, 17013])
        reply = self.codec.decode('p17_pb.sc_17013', replies[-1].body)
        self.assertEqual(reply, {'result': 0, 'drop_list': [
            {'id': ident, 'num': amount} for ident, amount in sorted(expected.items())]})
        state = plan._settings_store.snapshot()
        self.assertEqual(state['revision'], 1)
        self.assertEqual(len(state['role_transactions']), 1)
        _own, balances, _sources, rewards = plan._role_projection(
            _NOW, state, *_balances(values))
        self.assertEqual(rewards[-1], reply['drop_list'])
        self.assertTrue(all(balances[ident] == 1 for ident in ids))
        for ident, amount in expected.items():
            self.assertEqual(balances[ident], amount + (100 if ident in (2, 25, 43) else 0))
        self.assertEqual(values, untouched)

    def test_fixed_material_crate_late_currency_overflow_has_no_partial_rewards(self):
        values = _values(currencies=[{'id': 2, 'num': 0xFFFFFFFF}],
                         materials=[{'id': 30032, 'num': 1}])
        balances, sources = _balances(values)
        before = deepcopy((values, balances, sources))
        transaction = item_use.make_transaction(17012, {'use_item_list': [
            {'item_info': {'id': 30032, 'num': 1}}]}, _NOW)
        with self.assertRaisesRegex(ValueError, 'reward-overflow'):
            item_use.Projector(values).apply(transaction, {}, values, balances, sources)
        self.assertEqual((values, balances, sources), before)

    def test_projector_choice_rewards_are_configured_and_use_one_based_index(self):
        for item_id, options in item_use.CHOICE_PACKAGES.items():
            if item_id in item_use.ASSET_CHOICE_PACKAGES:
                continue
            for index, (reward_id, amount) in enumerate(options, 1):
                provider = item_use._OUTPUT_PROVIDERS[reward_id]
                values = _values(
                    currencies=[{"id": reward_id, "num": 0}] if provider == 15009 else [],
                    materials=[{"id": item_id, "num": 1}]
                    + ([{"id": reward_id, "num": 0}] if provider == 17009 else []),
                )
                tx = item_use.make_transaction(17012, {"use_item_list": [{
                    "item_info": {"id": item_id, "num": 1}, "use_list": [index],
                }]}, _NOW)
                balances, sources = _balances(values)
                rewards = item_use.Projector(values).apply(tx, {}, values, balances, sources)
                self.assertEqual(rewards, [{"id": reward_id, "num": amount}])
                self.assertEqual(balances[reward_id], amount)
                self.assertEqual(balances[item_id], 0)

    def test_projector_preflights_all_rows_and_does_not_mutate_any_input_on_failure(self):
        values = _values(currencies=[{"id": 2, "num": 0}], materials=[
            {"id": 22001, "num": 2}, {"id": 22002, "num": 0},
        ])
        tx = item_use.make_transaction(17012, {"use_item_list": [
            {"item_info": {"id": 22001, "num": 1}},
            {"item_info": {"id": 22002, "num": 1}},
        ]}, _NOW)
        projector = item_use.Projector(values)
        own = {"keep": [1]}
        balances, sources = {2: 0, 22001: 2, 22002: 0}, {
            2: 15009, 22001: 17009, 22002: 17009,
        }
        before = (deepcopy(own), deepcopy(values), deepcopy(balances), deepcopy(sources),
                  projector._provider, deepcopy(projector._response))
        with self.assertRaisesRegex(ValueError, "source-insufficient-or-invalid"):
            projector.apply(tx, own, values, balances, sources)
        self.assertEqual((own, values, balances, sources, projector._provider,
                          projector._response), before)

    def test_projector_rejects_missing_source_conflicts_expiry_and_reward_overflow(self):
        tx_fixed = item_use.make_transaction(17012, {"use_item_list": [{
            "item_info": {"id": 22003, "num": 1},
        }]}, _NOW)
        good_values = _values(currencies=[{"id": 2, "num": 0}],
                              materials=[{"id": 22003, "num": 1}])
        cases = (
            (good_values, {}, {}, "source-insufficient-or-invalid"),
            (good_values, {22003: 1}, {22003: 15009}, "source-insufficient-or-invalid"),
            (good_values, {22003: 1}, {}, "source-insufficient-or-invalid"),
            (_values(currencies=[{"id": 2, "num": 0}], materials=[
                {"id": 22003, "num": 1, "time_valid": 5},
            ]), {2: 0, 22003: 1}, {2: 15009, 22003: 17009}, "provider-item-invalid"),
            (good_values, {_UINT32_MAX: 0, 2: _UINT32_MAX - 4_999, 22003: 1},
             {_UINT32_MAX: 17009, 2: 15009, 22003: 17009}, "reward-overflow"),
            (good_values, {2: 0, 22003: 1}, {2: 17009, 22003: 17009},
             "inventory-source-conflict"),
            (_values(currencies=None, materials=[{"id": 22003, "num": 1}]) | {
                15009: {"currency_list": None},
            },
             {22003: 1}, {22003: 17009}, "inventory-provider-unavailable"),
        )
        for values, balances, sources, reason in cases:
            with self.subTest(reason=reason, values=values):
                projector = item_use.Projector(values)
                own = {"sentinel": [1]}
                before = (deepcopy(own), deepcopy(values), deepcopy(balances), deepcopy(sources),
                          projector._provider, deepcopy(projector._response))
                with self.assertRaisesRegex(ValueError, reason):
                    projector.apply(tx_fixed, own, values, balances, sources)
                self.assertEqual((own, values, balances, sources, projector._provider,
                                  projector._response), before)

    def test_handler_replays_fixed_capture_and_encodes_reward_then_source_then_result(self):
        values = _values(currencies=[{"id": 2, "num": 6_108_580}],
                         materials=[{"id": 22003, "num": 2_870}])
        plan = _Plan(self.codec, values)
        connection = _connection(plan)
        frame, request = _request(self.codec, {"use_item_list": [{
            "item_info": {"id": 22003, "num": 1, "time_valid": 0},
        }]})
        replies = item_use.handle_item_use_rpc(connection, frame, request)
        self.assertEqual([row.command for row in replies], [17023, 17023, 17013])
        self.assertEqual([(row.index, row.server_index) for row in replies],
                         [(0, 1), (0, 2), (1, 3)])
        self.assertEqual(self.codec.decode("p17_pb.sc_17023", replies[0].body), {
            "normal_items": [{"id": 2, "num": 6_113_580}],
        })
        self.assertEqual(self.codec.decode("p17_pb.sc_17023", replies[1].body), {
            "normal_items": [{"id": 22003, "num": 2_869}],
        })
        self.assertEqual(self.codec.decode("p17_pb.sc_17013", replies[2].body), {
            "result": 0, "drop_list": [{"id": 2, "num": 5_000}],
        })
        state = plan._settings_store.snapshot()
        self.assertEqual(state["revision"], 1)
        self.assertEqual(state["role_transactions"][0]["request"], {
            "use_item_list": [{"id": 22003, "num": 1}],
        })
        self.assertEqual(connection._events[-1].code, "ordinary_item_used")

    def test_handler_replays_choice_capture_with_index_eight_and_exact_delta(self):
        values = _values(materials=[{"id": 30091, "num": 305}])
        plan = _Plan(self.codec, values)
        connection = _connection(plan)
        frame, request = _request(self.codec, {"use_item_list": [{
            "item_info": {"id": 30091, "num": 1, "time_valid": 0},
            "use_list": [8],
        }]})
        replies = item_use.handle_item_use_rpc(connection, frame, request)
        self.assertEqual([row.command for row in replies], [17023, 17023, 17013])
        self.assertEqual(self.codec.decode("p17_pb.sc_17023", replies[0].body), {
            "normal_items": [{"id": 40309, "num": 10}],
        })
        self.assertEqual(self.codec.decode("p17_pb.sc_17023", replies[1].body), {
            "normal_items": [{"id": 30091, "num": 304}],
        })
        self.assertEqual(self.codec.decode("p17_pb.sc_17013", replies[2].body), {
            "result": 0, "drop_list": [{"id": 40309, "num": 10}],
        })
        self.assertEqual(plan._settings_store.snapshot()["role_transactions"][0]["request"], {
            "use_item_list": [{"id": 30091, "num": 1, "selection_index": 8}],
        })

    def test_handler_commits_multiple_distinct_packages_once_and_aggregates_delta(self):
        values = _values(currencies=[{"id": 2, "num": 100}], materials=[
            {"id": 22001, "num": 2}, {"id": 30094, "num": 1},
        ])
        plan = _Plan(self.codec, values)
        connection = _connection(plan)
        frame, request = _request(self.codec, {"use_item_list": [
            {"item_info": {"id": 22001, "num": 2}, "use_list": []},
            {"item_info": {"id": 30094, "num": 1}, "use_list": [2]},
        ]})
        replies = item_use.handle_item_use_rpc(connection, frame, request)
        self.assertEqual([row.command for row in replies], [17023, 17023, 17013])
        self.assertEqual(self.codec.decode("p17_pb.sc_17023", replies[0].body), {
            "normal_items": [{"id": 2, "num": 2_100}, {"id": 40415, "num": 60}],
        })
        self.assertEqual(self.codec.decode("p17_pb.sc_17023", replies[1].body), {
            "normal_items": [{"id": 22001, "num": 0}, {"id": 30094, "num": 0}],
        })
        self.assertEqual(self.codec.decode("p17_pb.sc_17013", replies[2].body), {
            "result": 0,
            "drop_list": [{"id": 2, "num": 2_000}, {"id": 40415, "num": 60}],
        })
        state = plan._settings_store.snapshot()
        self.assertEqual((state["revision"], len(state["role_transactions"])), (1, 1))
        self.assertEqual(len(state["role_transactions"][0]["request"]["use_item_list"]), 2)

    def test_handler_rejects_without_partial_effect_or_task_notification(self):
        values = _values(currencies=[{"id": 2, "num": 0}], materials=[
            {"id": 22001, "num": 2}, {"id": 30091, "num": 1},
        ])
        plan = _Plan(self.codec, values)
        # The second row asks for a second choice box; the valid first row must
        # not consume its source or create a partial reward.
        connection = _connection(plan)
        frame, request = _request(self.codec, {"use_item_list": [
            {"item_info": {"id": 22001, "num": 1}},
            {"item_info": {"id": 30091, "num": 2}, "use_list": [1]},
        ]})
        replies = item_use.handle_item_use_rpc(connection, frame, request)
        self.assertEqual([row.command for row in replies], [17013])
        self.assertEqual(self.codec.decode("p17_pb.sc_17013", replies[0].body), {"result": 2})
        self.assertEqual(plan._settings_store.snapshot(), {"revision": 0, "role_transactions": []})

    def test_success_encodes_both_notifications_and_response_before_role_cas(self):
        events = []
        recording = _RecordingCodec(self.codec, events)
        values = _values(currencies=[{"id": 2, "num": 0}], materials=[{"id": 22001, "num": 1}])
        plan = _Plan(recording, values)
        plan._settings_store.events = events
        connection = _connection(plan)
        frame, request = _request(self.codec, {"use_item_list": [{
            "item_info": {"id": 22001, "num": 1},
        }]})
        replies = item_use.handle_item_use_rpc(connection, frame, request)
        self.assertEqual([row.command for row in replies], [17023, 17023, 17013])
        self.assertEqual(events, [
            "encode:p17_pb.sc_17023", "encode:p17_pb.sc_17023",
            "encode:p17_pb.sc_17013", "commit",
        ])

    def test_cas_rejection_returns_result_two_without_inventory_frames_or_write(self):
        events = []
        recording = _RecordingCodec(self.codec, events)
        values = _values(currencies=[{"id": 2, "num": 0}], materials=[{"id": 22001, "num": 1}])
        plan = _Plan(recording, values)
        plan._settings_store.events = events
        plan._settings_store.fail_commit = "revision-conflict"
        connection = _connection(plan)
        frame, request = _request(self.codec, {"use_item_list": [{
            "item_info": {"id": 22001, "num": 1},
        }]})
        replies = item_use.handle_item_use_rpc(connection, frame, request)
        self.assertEqual([row.command for row in replies], [17013])
        self.assertEqual(self.codec.decode("p17_pb.sc_17013", replies[0].body), {"result": 2})
        self.assertEqual(plan._settings_store.snapshot(), {"revision": 0, "role_transactions": []})
        self.assertEqual(events, [
            "encode:p17_pb.sc_17023", "encode:p17_pb.sc_17023",
            "encode:p17_pb.sc_17013", "commit", "encode:p17_pb.sc_17013",
        ])

    def test_response_encode_failure_never_commits_intent(self):
        recording = _RecordingCodec(self.codec, fail_message="p17_pb.sc_17023")
        values = _values(currencies=[{"id": 2, "num": 0}], materials=[{"id": 22001, "num": 1}])
        plan = _Plan(recording, values)
        connection = _connection(plan)
        frame, request = _request(self.codec, {"use_item_list": [{
            "item_info": {"id": 22001, "num": 1},
        }]})
        with self.assertRaises(InitializationError):
            item_use.handle_item_use_rpc(connection, frame, request)
        self.assertEqual(plan._settings_store.snapshot(), {"revision": 0, "role_transactions": []})
        self.assertEqual(connection._last_request_index, 0)

    def test_role_cas_initialization_error_returns_result_two_after_full_encoding(self):
        events = []
        recording = _RecordingCodec(self.codec, events)
        values = _values(currencies=[{"id": 2, "num": 0}], materials=[{"id": 22001, "num": 1}])
        plan = _Plan(recording, values)
        plan._settings_store.events = events
        plan.fail_save = InitializationError("settings-store-role-revision-conflict")
        connection = _connection(plan)
        frame, request = _request(self.codec, {"use_item_list": [{
            "item_info": {"id": 22001, "num": 1},
        }]})
        replies = item_use.handle_item_use_rpc(connection, frame, request)
        self.assertEqual([row.command for row in replies], [17013])
        self.assertEqual(self.codec.decode("p17_pb.sc_17013", replies[0].body), {"result": 2})
        self.assertEqual(plan._settings_store.snapshot(), {"revision": 0, "role_transactions": []})
        self.assertEqual(events, [
            "encode:p17_pb.sc_17023", "encode:p17_pb.sc_17023",
            "encode:p17_pb.sc_17013", "encode:p17_pb.sc_17013",
        ])

    def test_resource_dispatcher_keeps_potions_and_routes_packages_atomically(self):
        plan = _DispatcherPlan(self.codec)
        connection = _connection(plan)
        potion_frame, potion_request = _request(self.codec, {"use_item_list": [{
            "item_info": {"id": 20001, "num": 1},
        }]})
        replies = local_resources.handle_resource_rpc(connection, potion_frame)
        self.assertEqual([row.command for row in replies], [17023, 17013])
        self.assertEqual(self.codec.decode("p17_pb.sc_17023", replies[0].body), {
            "normal_items": [{"id": 4, "num": 730}, {"id": 20001, "num": 1}],
        })
        self.assertEqual(self.codec.decode("p17_pb.sc_17013", replies[1].body), {
            "result": 0, "drop_list": [{"id": 4, "num": 30}],
        })
        self.assertEqual(plan._settings_store.snapshot()["role_transactions"][0]["kind"], "stamina_item")

        mixed_frame, _ = _request(self.codec, {"use_item_list": [
            {"item_info": {"id": 20001, "num": 1}},
            {"item_info": {"id": 22001, "num": 1}},
        ]}, index=2)
        before = plan._settings_store.snapshot()
        replies = local_resources.handle_resource_rpc(connection, mixed_frame)
        self.assertEqual([row.command for row in replies], [17013])
        self.assertEqual(self.codec.decode("p17_pb.sc_17013", replies[0].body), {"result": 2})
        self.assertEqual(plan._settings_store.snapshot(), before)
        self.assertEqual(len(connection._events), 2)

        unknown_frame, _ = _request(self.codec, {"use_item_list": [{
            "item_info": {"id": 999999, "num": 1},
        }]}, index=3)
        replies = local_resources.handle_resource_rpc(connection, unknown_frame)
        self.assertEqual([row.command for row in replies], [17013])
        self.assertEqual(self.codec.decode("p17_pb.sc_17013", replies[0].body), {"result": 2})
        self.assertEqual(plan._settings_store.snapshot(), before)


if __name__ == "__main__":
    unittest.main()
