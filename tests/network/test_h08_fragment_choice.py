from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools.research.current_config_tables import plain, read_constant_return
from v5_server.business import h08_item_grant_rules, h08_item_use
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec


ROOT = Path(__file__).resolve().parents[2]
QA = ROOT / "qa" / "h08-contract-exhaustion-20261029" / "fragment-choice-research"
SCHEMA = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
ITEMCFG_SHA256 = "dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09"
ITEMCFG2_SHA256 = "a3457eb6d2084db2d16c132ce895a917136b9e63ec23d1aaee1c0d4258f8bba6"
STORE_ITEM_INFO_SHA256 = "8064350896b7f5e1f09ed8d943cc9953d52d4b8a33678ed270636583043bb069"
OPTIONAL_ITEM_SELECT_SHA256 = "b5c522ec1ca19568be40ef70836d109481ad9ccc1a43d474ce0700d4296594bb"
UINT32_MAX = 0xFFFFFFFF
NOW = 1_792_896_000


def _request(rows):
    return {"use_item_list": [
        {"item_info": {"id": item_id, "num": count}, "use_list": [index]}
        for item_id, count, index in rows
    ]}


def _values(materials, *, own=None):
    result = {17009: {"material_list": deepcopy(materials)}}
    if own is not None:
        result[14009] = deepcopy(own)
    return result


def _balances(values):
    balances = {}
    sources = {}
    for row in values.get(17009, {}).get("material_list", []):
        balances[row["id"]] = row["num"]
        sources[row["id"]] = 17009
    return balances, sources


class H08FragmentChoiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(SCHEMA.read_bytes(), SCHEMA_SHA256)
        cls.itemcfg = plain(read_constant_return(
            "ItemCfg.lua", (QA / "ItemCfg.lua.bytes").read_bytes(),
        ))
        cls.itemcfg2 = plain(read_constant_return(
            "ItemCfg2.lua", (QA / "ItemCfg2.lua.bytes").read_bytes(),
        ))
        cls.source_report = json.loads((QA / "config-and-traces.json").read_text(encoding="utf-8"))
        cls.caller_assets = QA.parent / "special-choice-callers" / "assets"
        cls.store_item_info_traces = json.loads(
            (cls.caller_assets / "StoreItemInfo.lua.traces.json").read_text(encoding="utf-8"),
        )
        cls.optional_item_select_traces = json.loads(
            (cls.caller_assets / "OptionalItemSelectView.lua.traces.json").read_text(encoding="utf-8"),
        )

    def test_all_516_options_match_frozen_cfg2_and_fragment_catalog_in_order(self):
        self.assertEqual(h08_item_use._SOURCE_ITEMCFG_SHA256, ITEMCFG_SHA256)
        self.assertEqual(h08_item_use._SOURCE_ITEMCFG2_SHA256, ITEMCFG2_SHA256)
        self.assertEqual(h08_item_use._SOURCE_STORE_ITEM_INFO_SHA256, STORE_ITEM_INFO_SHA256)
        self.assertEqual(h08_item_use._SOURCE_OPTIONAL_ITEM_SELECT_VIEW_SHA256,
                         OPTIONAL_ITEM_SELECT_SHA256)
        self.assertEqual(self.source_report["sources_sha256"]["ItemCfg.lua.bytes"], ITEMCFG_SHA256)
        self.assertEqual(self.source_report["sources_sha256"]["ItemCfg2.lua.bytes"], ITEMCFG2_SHA256)
        self.assertEqual(set(h08_item_use.FRAGMENT_MULTI_CHOICE_PACKAGES),
                         {30009, 30026, 30090, 30203})
        self.assertEqual(h08_item_use.FRAGMENT_MULTI_CHOICE_PACKAGES,
                         {item_id: tuple(tuple(option) for option in self.itemcfg[str(item_id)]["param"])
                          for item_id in (30009, 30026, 30090, 30203)})
        self.assertEqual(sum(map(len, h08_item_use.FRAGMENT_MULTI_CHOICE_PACKAGES.values())), 86)
        self.assertTrue({30009, 30026, 30090, 30203} <= set(h08_item_use.ASSET_CHOICE_PACKAGES))
        self.assertEqual(h08_item_use.TASK_TRANSACTION_KINDS, frozenset({"asset_item_use"}))
        self.assertEqual(h08_item_use.RULES_DOCUMENT["sources"]["ItemCfg2.lua"], ITEMCFG2_SHA256)
        self.assertEqual(h08_item_use.RULES_DOCUMENT["sources"]["StoreItemInfo.lua"],
                         STORE_ITEM_INFO_SHA256)
        self.assertEqual(h08_item_use.RULES_DOCUMENT["sources"]["OptionalItemSelectView.lua"],
                         OPTIONAL_ITEM_SELECT_SHA256)
        self.assertEqual(h08_item_use.RULES_DOCUMENT["multi_box_fragment_choice_packages"], [
            [item_id, [list(option) for option in h08_item_use.FRAGMENT_MULTI_CHOICE_PACKAGES[item_id]]]
            for item_id in sorted(h08_item_use.FRAGMENT_MULTI_CHOICE_PACKAGES)
        ])
        self.assertEqual(h08_item_use.RULES_DOCUMENT["limits"]["multi_box_choice_count"], 999)
        self.assertEqual(h08_item_use.RULES_DOCUMENT["limits"]["selection_index_base"], 1)

        for item_id, options in h08_item_use.FRAGMENT_MULTI_CHOICE_PACKAGES.items():
            config = self.itemcfg[str(item_id)]
            self.assertEqual((config["type"], config["sub_type"], config["use"]), (5, 516, 1))
            self.assertNotIn("time", config)
            self.assertEqual(config["param"], [list(option) for option in options])
            self.assertTrue(options)
            self.assertEqual(len({reward_id for reward_id, _amount in options}), len(options))
            for reward_id, amount in options:
                reward = self.itemcfg2[str(reward_id)]
                rule = h08_item_grant_rules.ITEM_RULES[reward_id]
                self.assertEqual((reward["type"], reward["sub_type"]), (3, 0))
                self.assertNotIn("time", reward)
                self.assertEqual(rule["type"], 3)
                self.assertIs(type(rule.get("hero_id")), int)
                self.assertGreater(amount, 0)

        self.assertEqual({box: {amount for _reward, amount in options}
                          for box, options in h08_item_use.FRAGMENT_MULTI_CHOICE_PACKAGES.items()},
                         {30009: {1}, 30026: {1}, 30090: {5}, 30203: {10}})
        self.assertNotIn(30054, h08_item_use.ASSET_CHOICE_PACKAGES)
        self.assertEqual(h08_item_use._PACKAGE_SOURCES[30054], 17009)

    def test_all_servant_choice_rows_and_selector_callers_match_frozen_sources(self):
        expected = {
            item_id: tuple(tuple(option) for option in self.itemcfg[str(item_id)]["param"])
            for item_id in h08_item_use.SERVANT_CHOICE_PACKAGES
        }
        self.assertEqual(h08_item_use.SERVANT_CHOICE_PACKAGES, expected)
        self.assertEqual(set(h08_item_use.SERVANT_CHOICE_PACKAGES), {
            30023, 30025, 30030, 30033, 30034, 30036, 30037, 30038, 30039,
            30046, 30070, 30071, 30076, 30077, 30081, 30083, 30085, 30086,
            30087, 30088, 30205, 30208,
        })
        self.assertEqual(sum(map(len, expected.values())), 296)
        for item_id, options in expected.items():
            config = self.itemcfg[str(item_id)]
            self.assertEqual((config["type"], config["sub_type"], config["use"]), (5, 515, 1))
            self.assertNotIn("time", config)
            for reward_id, amount in options:
                reward = self.itemcfg2[str(reward_id)]
                rule = h08_item_grant_rules.ITEM_RULES[reward_id]
                self.assertEqual((reward["type"], reward["sub_type"]), (9, 0))
                self.assertNotIn("time", reward)
                self.assertEqual((rule["type"], rule["servant_id"]), (9, reward_id))
                self.assertEqual(amount, 1)
        self.assertEqual(h08_item_use.RULES_DOCUMENT["multi_box_servant_choice_packages"], [
            [item_id, [list(option) for option in h08_item_use.SERVANT_CHOICE_PACKAGES[item_id]]]
            for item_id in sorted(h08_item_use.SERVANT_CHOICE_PACKAGES)
        ])
        self.assertEqual(h08_item_use.RULES_DOCUMENT["limits"]["servant_instances_per_transaction"],
                         4096)

        store_proto = next(row for row in self.store_item_info_traces
                           if row.get("prototype") == 15)
        store_ops = {row["pc"]: row for row in store_proto["instructions"]}
        self.assertEqual(store_ops[31]["literal"], "HERO_OPTIONAL_ONE")
        self.assertEqual((store_ops[32]["opcode"], store_ops[33]["opcode"]), ("ISNEV", "JMP"))
        self.assertEqual(store_ops[58]["literal"], "optionalItemSelect")
        self.assertEqual(store_ops[69]["literal"], "selectNum")
        servant_proto = next(row for row in self.store_item_info_traces
                             if row.get("prototype") == 12)
        servant_ops = {row["pc"]: row for row in servant_proto["instructions"]}
        self.assertEqual(servant_ops[35]["literal"], "WeaponServantCfg")
        selector_proto = next(row for row in self.optional_item_select_traces
                              if row.get("prototype") == 7)
        selector_ops = {row["pc"]: row for row in selector_proto["instructions"]}
        self.assertEqual(selector_ops[165]["literal"], "num")
        self.assertEqual(selector_ops[173]["literal"], "trueIndex_")
        qty_proto = next(row for row in self.optional_item_select_traces
                         if row.get("prototype") == 18)
        qty_ops = {row["pc"]: row for row in qty_proto["instructions"]}
        self.assertEqual(qty_ops[16]["literal"], "selectNum")
        self.assertEqual(qty_ops[20]["literal"], "useNum_")
        slider_proto = next(row for row in self.optional_item_select_traces
                            if row.get("prototype") == 26)
        slider_ops = {row["pc"]: row for row in slider_proto["instructions"]}
        self.assertEqual(slider_ops[30]["literal"], "getItemNum")
        self.assertEqual(slider_ops[34]["literal"], "maxValue")

    def test_selected_first_and_last_rows_apply_exact_configured_fragments(self):
        for box_id, options in h08_item_use.FRAGMENT_MULTI_CHOICE_PACKAGES.items():
            for index in sorted({1, len(options)}):
                item_id, amount = options[index - 1]
                hero_id = h08_item_grant_rules.ITEM_RULES[item_id]["hero_id"]
                with self.subTest(box=box_id, index=index):
                    values = _values([{"id": box_id, "num": 1}])
                    own = {"piece_list": []}
                    balances, sources = _balances(values)
                    transaction = h08_item_use.make_transaction(
                        17012, _request([(box_id, 1, index)]), NOW,
                    )
                    self.assertIsNotNone(transaction)
                    self.assertEqual(transaction["kind"], "asset_item_use")
                    result = h08_item_use.Projector(values).apply(
                        transaction, own, values, balances, sources,
                    )
                    self.assertEqual(result, [{"id": item_id, "num": amount}])
                    self.assertEqual(own["piece_list"], [{"id": hero_id, "num": amount}])
                    self.assertEqual(balances[box_id], 0)

    def test_every_option_and_multibox_batch_uses_index_and_per_box_quantity(self):
        for box_id, options in h08_item_use.FRAGMENT_MULTI_CHOICE_PACKAGES.items():
            for index, (item_id, amount) in enumerate(options, 1):
                hero_id = h08_item_grant_rules.ITEM_RULES[item_id]["hero_id"]
                with self.subTest(box=box_id, index=index):
                    values = _values([{"id": box_id, "num": 1}])
                    own = {"piece_list": []}
                    balances, sources = _balances(values)
                    transaction = h08_item_use.make_transaction(
                        17012, _request([(box_id, 1, index)]), NOW,
                    )
                    result = h08_item_use.Projector(values).apply(
                        transaction, own, values, balances, sources,
                    )
                    self.assertEqual(result, [{"id": item_id, "num": amount}])
                    self.assertEqual(own["piece_list"], [{"id": hero_id, "num": amount}])

        rows = [(30009, 3, 1), (30026, 2, 2), (30090, 4, 4), (30203, 5, 2)]
        materials = [{"id": box, "num": count} for box, count, _index in rows]
        values = _values(materials)
        own = {"piece_list": []}
        balances, sources = _balances(values)
        transaction = h08_item_use.make_transaction(17012, _request(rows), NOW)
        result = h08_item_use.Projector(values).apply(
            transaction, own, values, balances, sources,
        )
        expected = {}
        expected_pieces = {}
        for box, count, index in rows:
            item_id, per_box = h08_item_use.FRAGMENT_MULTI_CHOICE_PACKAGES[box][index - 1]
            amount = per_box * count
            expected[item_id] = expected.get(item_id, 0) + amount
            hero_id = h08_item_grant_rules.ITEM_RULES[item_id]["hero_id"]
            expected_pieces[hero_id] = expected_pieces.get(hero_id, 0) + amount
            self.assertEqual(balances[box], 0)
        self.assertEqual(result, [{"id": item_id, "num": amount}
                                  for item_id, amount in sorted(expected.items())])
        self.assertEqual(own["piece_list"], [{"id": hero_id, "num": amount}
                                              for hero_id, amount in sorted(expected_pieces.items())])

    def test_multi_box_fragment_and_servant_bounds_leave_legacy_choices_single_use(self):
        valid = h08_item_use.make_transaction(17012, _request([(30009, 999, 1)]), NOW)
        self.assertIsNotNone(valid)
        costs, rewards = h08_item_use._effects(valid)
        self.assertEqual(costs, {30009: 999})
        self.assertEqual(rewards, {11075: 999})
        servant = h08_item_use.make_transaction(17012, _request([(30023, 999, 1)]), NOW)
        self.assertIsNotNone(servant)
        self.assertEqual(h08_item_use._effects(servant), ({30023: 999}, {2530003: 999}))
        self.assertIsNone(h08_item_use.make_transaction(17012, _request([(30009, 1000, 1)]), NOW))
        self.assertIsNone(h08_item_use.make_transaction(17012, _request([(30009, 1, 0)]), NOW))
        self.assertIsNone(h08_item_use.make_transaction(
            17012, {"use_item_list": [{"item_info": {"id": 30009, "num": 1},
                                       "use_list": [1, 2]}]}, NOW,
        ))
        self.assertIsNone(h08_item_use.make_transaction(17012, _request([(30009, 1, 34)]), NOW))
        self.assertIsNone(h08_item_use.make_transaction(17012, _request([(30023, 1000, 1)]), NOW))
        self.assertIsNone(h08_item_use.make_transaction(17012, _request([(30024, 2, 1)]), NOW))
        self.assertIsNone(h08_item_use.make_transaction(17012, _request([(30059, 2, 1)]), NOW))
        self.assertEqual(h08_item_use.make_transaction(17012, _request([(30021, 1, 1)]), NOW)["kind"], "hero_item_use")
        self.assertIsNone(h08_item_use.make_transaction(17012, _request([(30021, 2, 1)]), NOW))
        self.assertIsNone(h08_item_use.make_transaction(17012, _request([(30047, 1, 1)]), NOW))

    def test_each_servant_box_first_and_last_option_creates_separate_uid_instance(self):
        for box_id, options in h08_item_use.SERVANT_CHOICE_PACKAGES.items():
            for index in sorted({1, len(options)}):
                item_id, amount = options[index - 1]
                with self.subTest(box=box_id, index=index):
                    values = _values([{"id": box_id, "num": 1}], own={"hero_info_list": []})
                    values[46011] = {"servant_list": []}
                    transaction = h08_item_use.make_transaction(
                        17012, _request([(box_id, 1, index)]), NOW,
                    )
                    transaction["request"]["servant_uids"] = [70001]
                    own = deepcopy(values[14009])
                    balances, sources = _balances(values)
                    projector = h08_item_use.Projector(values)
                    result = projector.apply(transaction, own, values, balances, sources)
                    self.assertEqual(result, [{"id": item_id, "num": amount}])
                    self.assertEqual(projector._provider_updates[46011]["servant_list"], [{
                        "uid": 70001, "id": item_id, "stage": 1, "is_locked": 0,
                    }])
                    self.assertEqual(projector._notifications[0][2]["weapon_list"], [{
                        "uid": 70001, "item": {"id": item_id, "num": 1},
                    }])

        transaction = h08_item_use.make_transaction(
            17012, _request([(30023, 2, 1)]), NOW,
        )
        self.assertEqual(h08_item_use._effects(transaction), ({30023: 2}, {2530003: 2}))
        transaction["request"]["servant_uids"] = [70001, 70002]
        values = _values([{"id": 30023, "num": 2}], own={"hero_info_list": []})
        values[46011] = {"servant_list": []}
        own = deepcopy(values[14009])
        balances, sources = _balances(values)
        projector = h08_item_use.Projector(values)
        projector.apply(transaction, own, values, balances, sources)
        rows = projector._provider_updates[46011]["servant_list"]
        self.assertEqual([row["uid"] for row in rows], [70001, 70002])
        self.assertEqual([row["id"] for row in rows], [2530003, 2530003])

    def test_mixed_fragment_servant_batch_is_atomic_when_one_source_is_short(self):
        transaction = h08_item_use.make_transaction(
            17012, _request([(30009, 1, 1), (30023, 1, 1)]), NOW,
        )
        transaction["request"]["servant_uids"] = [70001]
        values = _values([{"id": 30009, "num": 1}, {"id": 30023, "num": 0}],
                         own={"piece_list": [], "hero_info_list": []})
        values[46011] = {"servant_list": []}
        own = deepcopy(values[14009])
        balances, sources = _balances(values)
        projector = h08_item_use.Projector(values)
        before = (deepcopy(values), deepcopy(own), deepcopy(balances), deepcopy(sources),
                  deepcopy(projector.__dict__))
        with self.assertRaisesRegex(ValueError, "source-insufficient-or-invalid"):
            projector.apply(transaction, own, values, balances, sources)
        self.assertEqual((values, own, balances, sources, projector.__dict__), before)

    def test_insufficient_mixed_batch_and_fragment_overflow_are_atomic(self):
        transaction = h08_item_use.make_transaction(
            17012, _request([(30009, 1, 1), (30026, 1, 2)]), NOW,
        )
        values = _values([{"id": 30009, "num": 1}, {"id": 30026, "num": 0}])
        own = {"piece_list": []}
        balances, sources = _balances(values)
        projector = h08_item_use.Projector(values)
        before = (deepcopy(values), deepcopy(own), deepcopy(balances), deepcopy(sources),
                  deepcopy(projector.__dict__))
        with self.assertRaisesRegex(ValueError, "source-insufficient-or-invalid"):
            projector.apply(transaction, own, values, balances, sources)
        self.assertEqual((values, own, balances, sources, projector.__dict__), before)

        values = _values([{"id": 30009, "num": 2}], own={
            "piece_list": [{"id": 1075, "num": UINT32_MAX - 1}],
        })
        own = deepcopy(values[14009])
        balances, sources = _balances(values)
        projector = h08_item_use.Projector(values)
        before = (deepcopy(values), deepcopy(own), deepcopy(balances), deepcopy(sources),
                  deepcopy(projector.__dict__))
        overflow = h08_item_use.make_transaction(
            17012, _request([(30009, 2, 1)]), NOW,
        )
        with self.assertRaisesRegex(ValueError, "fragment-balance-overflow"):
            projector.apply(overflow, own, values, balances, sources)
        self.assertEqual((values, own, balances, sources, projector.__dict__), before)

    def test_real_rpc_codec_settings_cold_replay_and_task_shadow_fragment_star(self):
        from tests.network import test_h07_character_growth, test_h07_gear_rpc

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        fixture = test_h07_gear_rpc.GearAtomicRpcTests()
        fixture.codec = self.codec
        fixture.addCleanup = lambda *_args, **_kwargs: None
        own = test_h07_character_growth._own(test_h07_character_growth._hero(1075))
        own["hero_info_list"][0]["hero_base_info"]["star"] = 100
        own["piece_list"] = []
        extra = {
            14009: own,
            17009: {"material_list": [
                {"id": 30009, "num": 2}, {"id": 30026, "num": 2},
                {"id": 30203, "num": 2}, {"id": 41201, "num": 40},
            ]},
        }
        settings_path = Path(temporary.name) / "fragment-choice-settings.json"
        stores = []
        try:
            plan = test_h07_gear_rpc.GearAtomicRpcTests._plan(fixture, settings_path, extra)
            stores.append(plan._settings_store)
            connection = test_h07_gear_rpc.GearAtomicRpcTests._connection(fixture, plan)
            result, replies = test_h07_gear_rpc.GearAtomicRpcTests._send(
                fixture, connection, 17012, {
                    "use_item_list": [{"item_info": {"id": 30009, "num": 2},
                                       "use_list": [1]}],
                },
            )
            self.assertEqual(result, {"result": 0, "drop_list": [{"id": 11075, "num": 2}]})
            self.assertEqual([row.command for row in replies], [17023, 17023, 17013])
            pushes = [self.codec.decode("p17_pb.sc_17023", row.body) for row in replies[:2]]
            self.assertEqual(pushes, [
                {"normal_items": [{"id": 11075, "num": 2}]},
                {"normal_items": [{"id": 30009, "num": 0}]},
            ])
            saved = plan._settings_store.snapshot()
            self.assertEqual(saved["revision"], 1)
            self.assertEqual(saved["role_transactions"][0]["kind"], "asset_item_use")
            self.assertEqual(saved["role_transactions"][0]["request"]["use_item_list"], [
                {"id": 30009, "num": 2, "selection_index": 1},
            ])

            plan._settings_store.close()
            cold = test_h07_gear_rpc.GearAtomicRpcTests._plan(fixture, settings_path, extra)
            stores.append(cold._settings_store)
            cold_state = cold._settings_store.snapshot()
            own_after_use, balances, sources, row_rewards = cold._role_projection(
                cold._now(), cold_state, dict(cold._base_balances), dict(cold._base_sources),
            )
            self.assertEqual(row_rewards, [[{"id": 11075, "num": 2}]])
            self.assertEqual(own_after_use["piece_list"], [{"id": 1075, "num": 2}])
            self.assertEqual((balances[30009], sources[30009]), (0, 17009))

            cold_connection = test_h07_gear_rpc.GearAtomicRpcTests._connection(fixture, cold)
            with patch.object(h08_item_use, "TASK_TRANSACTION_KINDS", frozenset()):
                rejected, rejected_frames = test_h07_gear_rpc.GearAtomicRpcTests._send(
                    fixture, cold_connection, 14012, {"id": 1075},
                )
            self.assertEqual(rejected, {"result": 2})
            self.assertEqual(rejected_frames[-1].command, 14013)
            self.assertEqual(cold._settings_store.snapshot()["revision"], 1)

            upgraded, upgrade_frames = test_h07_gear_rpc.GearAtomicRpcTests._send(
                fixture, cold_connection, 14012, {"id": 1075},
            )
            self.assertEqual(upgraded, {"result": 0})
            self.assertIn(14019, [row.command for row in upgrade_frames])
            self.assertEqual(cold._settings_store.snapshot()["revision"], 2)
            final_state = cold._settings_store.snapshot()
            self.assertEqual([row["kind"] for row in final_state["role_transactions"]],
                             ["asset_item_use", "hero_star"])

            cold._settings_store.close()
            replay = test_h07_gear_rpc.GearAtomicRpcTests._plan(fixture, settings_path, extra)
            stores.append(replay._settings_store)
            replay_own, replay_balances, replay_sources, replay_rewards = replay._role_projection(
                replay._now(), replay._settings_store.snapshot(),
                dict(replay._base_balances), dict(replay._base_sources),
            )
            hero = next(row for row in replay_own["hero_info_list"]
                        if row["hero_base_info"]["id"] == 1075)
            self.assertEqual(hero["hero_base_info"]["star"], 101)
            self.assertEqual(replay_own["piece_list"], [{"id": 1075, "num": 0}])
            self.assertEqual(replay_balances[2], 9_900)
            self.assertEqual(replay_sources[2], 15009)
            self.assertEqual(replay_rewards[-1], [])
        finally:
            for store in reversed(stores):
                try:
                    store.close()
                except Exception:
                    pass

    def test_servant_choice_rpc_allocates_unique_uids_cold_locks_refines_and_caps_batch(self):
        from tests.network import test_h07_gear_rpc

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        fixture = test_h07_gear_rpc.GearAtomicRpcTests()
        fixture.codec = self.codec
        fixture.addCleanup = lambda *_args, **_kwargs: None
        settings_path = Path(temporary.name) / "servant-choice-settings.json"
        extra = {17009: {"material_list": [
            {"id": 30025, "num": 2}, {"id": 41201, "num": 40},
        ]}}
        stores = []
        try:
            plan = test_h07_gear_rpc.GearAtomicRpcTests._plan(fixture, settings_path, extra)
            stores.append(plan._settings_store)
            connection = test_h07_gear_rpc.GearAtomicRpcTests._connection(fixture, plan)
            result, replies = test_h07_gear_rpc.GearAtomicRpcTests._send(
                fixture, connection, 17012, {
                    "use_item_list": [{"item_info": {"id": 30025, "num": 2},
                                       "use_list": [1]}],
                },
            )
            self.assertEqual(result, {"result": 0, "drop_list": [{"id": 2510999, "num": 2}]})
            self.assertEqual([row.command for row in replies], [17023, 17023, 17013])
            grant_push = self.codec.decode("p17_pb.sc_17023", replies[0].body)
            servant_rows = grant_push["weapon_list"]
            self.assertEqual([row["item"]["id"] for row in servant_rows], [2510999, 2510999])
            uids = [row["uid"] for row in servant_rows]
            self.assertEqual(len(set(uids)), 2)
            self.assertEqual(self.codec.decode("p17_pb.sc_17023", replies[1].body), {
                "normal_items": [{"id": 30025, "num": 0}],
            })
            saved = plan._settings_store.snapshot()
            self.assertEqual(saved["revision"], 1)
            self.assertEqual(saved["role_transactions"][0]["request"]["servant_uids"], uids)

            plan._settings_store.close()
            cold = test_h07_gear_rpc.GearAtomicRpcTests._plan(fixture, settings_path, extra)
            stores.append(cold._settings_store)
            cold_state = cold._settings_store.snapshot()
            _own, balances, sources, row_rewards = cold._role_projection(
                cold._now(), cold_state, dict(cold._base_balances), dict(cold._base_sources),
            )
            self.assertEqual(row_rewards, [[{"id": 2510999, "num": 2}]])
            self.assertEqual((balances[30025], sources[30025]), (0, 17009))
            cold_connection = test_h07_gear_rpc.GearAtomicRpcTests._connection(fixture, cold)
            locked, lock_frames = test_h07_gear_rpc.GearAtomicRpcTests._send(
                fixture, cold_connection, 46014, {"uid": uids[0], "is_lock": 1},
            )
            self.assertEqual(locked, {"result": 0})
            self.assertEqual(lock_frames[-1].command, 46015)

            cold._settings_store.close()
            locked_plan = test_h07_gear_rpc.GearAtomicRpcTests._plan(fixture, settings_path, extra)
            stores.append(locked_plan._settings_store)
            overlays = {}
            locked_own, _balances_after_lock, _sources_after_lock, _rewards = locked_plan._role_projection(
                locked_plan._now(), locked_plan._settings_store.snapshot(),
                dict(locked_plan._base_balances), dict(locked_plan._base_sources),
                provider_overlays=overlays,
            )
            locked_row = next(row for row in overlays[46011]["servant_list"]
                              if row["uid"] == uids[0])
            self.assertEqual(locked_row["is_locked"], 1)
            target_row = next(row for row in overlays[46011]["servant_list"]
                              if row["uid"] == uids[1])
            self.assertEqual((target_row["stage"], target_row["is_locked"]), (1, 0))

            lock_connection = test_h07_gear_rpc.GearAtomicRpcTests._connection(fixture, locked_plan)
            refined, refine_frames = test_h07_gear_rpc.GearAtomicRpcTests._send(
                fixture, lock_connection, 46012, {"refined_type": 1, "uid": uids[1]},
            )
            self.assertEqual(refined, {"result": 0})
            self.assertEqual(refine_frames[-1].command, 46013)
            self.assertEqual(locked_plan._settings_store.snapshot()["revision"], 3)

            locked_plan._settings_store.close()
            refined_plan = test_h07_gear_rpc.GearAtomicRpcTests._plan(fixture, settings_path, extra)
            stores.append(refined_plan._settings_store)
            final_overlays = {}
            _own, final_balances, final_sources, final_rewards = refined_plan._role_projection(
                refined_plan._now(), refined_plan._settings_store.snapshot(),
                dict(refined_plan._base_balances), dict(refined_plan._base_sources),
                provider_overlays=final_overlays,
            )
            servant_rows = {row["uid"]: row for row in final_overlays[46011]["servant_list"]}
            self.assertEqual(servant_rows[uids[0]]["is_locked"], 1)
            self.assertEqual((servant_rows[uids[1]]["stage"], servant_rows[uids[1]]["is_locked"]),
                             (2, 0))
            self.assertEqual(final_balances[2], 8_000)
            self.assertEqual(final_sources[2], 15009)
            self.assertEqual(final_balances[41201], 39)
            self.assertEqual(final_sources[41201], 17009)
            self.assertEqual(len(final_rewards), 3)
        finally:
            for store in reversed(stores):
                try:
                    store.close()
                except Exception:
                    pass

        overflow_fixture = test_h07_gear_rpc.GearAtomicRpcTests()
        overflow_fixture.codec = self.codec
        overflow_fixture.addCleanup = lambda *_args, **_kwargs: None
        overflow_path = Path(temporary.name) / "servant-choice-overflow-settings.json"
        package_ids = sorted(h08_item_use.SERVANT_CHOICE_PACKAGES)[:5]
        overflow_extra = {17009: {"material_list": [
            *[{"id": item_id, "num": 999} for item_id in package_ids],
            {"id": 41201, "num": 40},
        ]}}
        overflow_plan = test_h07_gear_rpc.GearAtomicRpcTests._plan(
            overflow_fixture, overflow_path, overflow_extra,
        )
        try:
            overflow_connection = test_h07_gear_rpc.GearAtomicRpcTests._connection(
                overflow_fixture, overflow_plan,
            )
            request = {"use_item_list": [
                {"item_info": {"id": item_id, "num": 999}, "use_list": [1]}
                for item_id in package_ids
            ]}
            rejected, overflow_frames = test_h07_gear_rpc.GearAtomicRpcTests._send(
                overflow_fixture, overflow_connection, 17012, request,
            )
            self.assertEqual(rejected, {"result": 2})
            self.assertEqual([row.command for row in overflow_frames], [17013])
            overflow_state = overflow_plan._settings_store.snapshot()
            self.assertEqual(overflow_state["revision"], 0)
            self.assertEqual(overflow_state["role_transactions"], [])
        finally:
            overflow_plan._settings_store.close()


if __name__ == "__main__":
    unittest.main()
