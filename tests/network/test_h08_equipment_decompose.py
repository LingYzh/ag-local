from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
NETWORK = ROOT / "tests" / "network"
for path in (ROOT, NETWORK):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import test_h07_gear_rpc as gear_rpc_helpers
from v5_server.business import h07_equipment_rules as equipment_rules
from v5_server.business import h07_gear_rpc
from v5_server.business import h08_equipment_decompose as decompose
from v5_server.business import h08_equipment_decompose_rules as rules
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec


NOW = 1_798_000_000
PROGRESSION = ROOT / "qa" / "h08-offline-completion-20261028" / "progression"
GAME_SETTING = PROGRESSION / "game_setting-static.json"


def _prefab_for_star(star: int) -> int:
    return next(prefab_id for prefab_id, row in equipment_rules.PREFABS.items()
                if row["star"] == star)


def _row(equip_id: int, star: int, *, exp: int = 0, break_level: int = 0,
         locked: object = False, hero_id: int = 0, **extra) -> dict:
    return {
        "equip_id": equip_id,
        "prefab_id": _prefab_for_star(star),
        "exp": exp,
        "now_break_level": break_level,
        "hero_id": hero_id,
        "is_lock": locked,
        "race": 0,
        "race_preview": 0,
        "enchant_slot_list": [],
        **extra,
    }


def _own(*, equipped: tuple[int, int] | None = None,
         proposed: tuple[int, int] | None = None) -> dict:
    slots = [{"pos": index, "equip_id": 0} for index in range(1, 7)]
    if equipped is not None:
        slots[equipped[1] - 1]["equip_id"] = equipped[0]
    proposals = []
    if proposed is not None:
        proposals = [{"equip": [{"pos": proposed[1], "equip_id": proposed[0]}]}]
    return {
        "hero_info_list": [{
            "hero_base_info": {"id": 1095}, "unlock": 1, "equip": slots,
        }],
        "proposal_list": proposals,
        "own_meta": {"preserve": True},
    }


def _values(rows: list[dict], own: dict | None = None) -> tuple[dict, dict]:
    own = _own() if own is None else own
    ids = set(equipment_rules.ITEM_SOURCES)
    currency_ids = sorted(item for item in ids if equipment_rules.ITEM_SOURCES[item] == 15009)
    material_ids = sorted(item for item in ids if equipment_rules.ITEM_SOURCES[item] == 17009)
    values = {
        13009: {"is_init": 0, "equip_list": deepcopy(rows), "provider_meta": {"preserve": 1}},
        14009: deepcopy(own),
        15009: {"currency_list": [{"id": item, "num": 100_000} for item in currency_ids]},
        17009: {"material_list": [{"id": item, "num": 10_000} for item in material_ids]},
    }
    return values, own


def _balances(values: dict) -> tuple[dict[int, int], dict[int, int]]:
    balances, sources = {}, {}
    for command, field in ((15009, "currency_list"), (17009, "material_list")):
        for row in values[command][field]:
            balances[row["id"]] = row["num"]
            sources[row["id"]] = command
    return balances, sources


class EquipmentDecomposeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(gear_rpc_helpers._SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _plan(self, path, values):
        return gear_rpc_helpers.GearAtomicRpcTests._plan(self, path, values)

    def _connection(self, plan):
        return gear_rpc_helpers.GearAtomicRpcTests._connection(self, plan)

    def _send(self, connection, command, request):
        return gear_rpc_helpers.GearAtomicRpcTests._send(self, connection, command, request)

    def test_frozen_source_rules_and_star_resolve_index_are_exact(self):
        settings = json.loads(GAME_SETTING.read_text(encoding="utf-8"))
        resolve = settings["equip_resolve_num"]["value"]
        expected_by_star = {
            star: ((int(resolve[str(star - 4)]["1"]),
                    int(resolve[str(star - 4)]["2"])),)
            for star in (5, 6, 7)
        }
        self.assertEqual(rules.STAR_RESOLVE_REWARDS, expected_by_star)

        returns = settings["equip_break_cost_return"]["value"]
        expected_cost_ids = {
            int(star): tuple(int(row) for _, row in sorted(
                ((int(index), item_id) for index, item_id in costs.items())))
            for star, costs in returns.items()
        }
        self.assertEqual(expected_cost_ids, equipment_rules.BREAK_COST_RETURN_COST_IDS_BY_STAR)
        star_counts = {}
        for config in equipment_rules.PREFABS.values():
            star_counts[config["star"]] = star_counts.get(config["star"], 0) + 1
        self.assertEqual(star_counts, {2: 492, 3: 492, 4: 492, 5: 3444})
        self.assertEqual(len(rules.STAR_RESOLVE_REWARDS[5]), 1)
        self.assertEqual(rules.STAR_RESOLVE_REWARDS[5], ((41002, 5),))
        self.assertEqual(rules.STAR_RESOLVE_REWARDS[6], ((41002, 10),))
        self.assertEqual(rules.STAR_RESOLVE_REWARDS[7], ((41002, 10),))
        self.assertEqual(decompose.PROVIDER_COMMAND, 13009)
        self.assertEqual(decompose.Projector.PROVIDER_COMMAND, 13009)
        self.assertNotIn("REPLAY_KEY", vars(decompose))
        self.assertEqual(decompose.RPC_SPECS[13024][1:3],
                         ("p13_pb.cs_13024", "p13_pb.sc_13025"))
        self.assertFalse(decompose.NOTIFY_PROVIDER)
        self.assertFalse(decompose.NOTIFY_HERO)
        self.assertTrue(decompose.NO_TASK_EFFECT)
        self.assertEqual(hashlib.sha256(GAME_SETTING.read_bytes()).hexdigest(),
                         "ffb7afba856d24d5dddc6a53fa428cc4895656c9348dd2cbc17bf9c1b75a41ba")

    def test_exp_refund_is_per_equipment_and_uses_exp_not_cached_level(self):
        rows = [
            _row(10, 2, exp=61, level=999),
            _row(11, 2, exp=61, level=0),
        ]
        values, own = _values(rows)
        request = {"equip_id_list": [11, 10]}
        tx = decompose.make_transaction(13024, request, NOW)
        self.assertEqual(tx["request"], {"equip_id_list": [10, 11]})
        trial, candidate, costs, refunds = decompose.Projector(values).preview(tx, own, values)
        self.assertEqual(costs, {})
        self.assertEqual(refunds, {40801: 2})
        self.assertEqual(trial._response["return_mat_list"], [{"id": 40801, "num": 2}])
        self.assertEqual(len(trial._provider["equip_list"]), 0)
        self.assertEqual(candidate, own)

    def test_stage_and_star_refunds_match_frozen_cost_and_resolve_tables(self):
        rows = [
            _row(20, 4, exp=250, break_level=2),
            _row(21, 5, exp=625, break_level=5),
        ]
        values, own = _values(rows)
        tx = decompose.make_transaction(13024, {"equip_id_list": [20, 21]}, NOW)
        trial, _own, costs, refunds = decompose.Projector(values).preview(tx, own, values)
        self.assertEqual(costs, {})
        self.assertEqual(refunds, {
            2: 9_500,
            40501: 42,
            40502: 30,
            40503: 9,
            40504: 24,
            40801: 2,
            40802: 5,
            40803: 3,
            41002: 5,
        })
        self.assertEqual(trial._response["return_mat_list"], [
            {"id": item_id, "num": refunds[item_id]} for item_id in sorted(refunds)
        ])

    def test_ownership_capabilities_survive_later_unlock_unload_or_rule_changes(self):
        rows = [
            _row(30, 2),
            _row(31, 2, locked=True),
            _row(32, 2, hero_id=1095),
            _row(33, 2, prefab_id=999999),
            _row(34, 2),
        ]
        own = _own(equipped=(32, 1), proposed=(34, 2))
        values, _ = _values(rows, own)
        self.assertEqual(decompose.allowed_targets(values),
                         {"equip_decompose": {30, 31, 32, 33, 34}})

    def test_only_prior_equipment_acquisitions_extend_decompose_capabilities(self):
        from v5_server.business.h07_settings_store import _extend_granted_role_targets

        for kind in ("equip_battle", "equip_sweep", "daily_shop_assets_buy", "asset_item_use"):
            with self.subTest(kind=kind):
                targets = {"equip_lock": {30}, "equip_decompose": {30}}
                request = ({"new_equip_ids": [31, 32]} if kind.startswith("equip_")
                           else {"equipment_uids": [31, 32], "servant_uids": []})
                _extend_granted_role_targets(targets, {"kind": kind, "request": request})
                self.assertEqual(targets["equip_decompose"], {30, 31, 32})
                _extend_granted_role_targets(targets, decompose.make_transaction(
                    13024, {"equip_id_list": [999]}, NOW))
                self.assertNotIn(999, targets["equip_decompose"])

    def test_locked_equipped_proposal_and_unknown_rows_reject_atomically(self):
        cases = [
            (_row(40, 2, locked=True), _own(), "equipment-locked"),
            (_row(40, 2, hero_id=1095), _own(), "equipment-equipped"),
            (_row(40, 2), _own(equipped=(40, 1)), "equipment-equipped"),
            (_row(40, 2), _own(proposed=(40, 1)), "equipment-in-proposal"),
            (_row(40, 2, prefab_id=999999), _own(), "equipment-config-or-state-invalid"),
        ]
        for row, own, error in cases:
            with self.subTest(error=error):
                values, own = _values([row], own)
                tx = decompose.make_transaction(13024, {"equip_id_list": [40]}, NOW)
                balances, sources = _balances(values)
                projector = decompose.Projector(values)
                before = deepcopy((values, own, balances, sources,
                                   projector._provider, projector._response))
                with self.assertRaisesRegex(ValueError, error):
                    projector.apply(tx, own, values, balances, sources)
                self.assertEqual((values, own, balances, sources,
                                  projector._provider, projector._response), before)

    def test_request_and_intent_types_are_strict(self):
        for request in (
            {"equip_id_list": []},
            {"equip_id_list": [1, 1]},
            {"equip_id_list": [True]},
            {"equip_id_list": [1.0]},
            {"equip_id_list": [0]},
        ):
            self.assertIsNone(decompose.make_transaction(13024, request, NOW))
        tx = decompose.make_transaction(13024, {"equip_id_list": [1]}, NOW)
        for bad in (True, 1.0):
            invalid = deepcopy(tx)
            invalid["target_id"] = bad
            with self.assertRaisesRegex(ValueError, "intent-invalid"):
                decompose.validate_intent(invalid)
        invalid = deepcopy(tx)
        invalid["request"]["equip_id_list"] = [True]
        with self.assertRaisesRegex(ValueError, "request-invalid"):
            decompose.validate_intent(invalid)

    def test_refund_wallet_conflict_overflow_and_cold_rows_are_atomic(self):
        values, own = _values([_row(50, 5, break_level=5)])
        tx = decompose.make_transaction(13024, {"equip_id_list": [50]}, NOW)
        for changed_item, source, error in (
            (2, 17009, "inventory-source-conflict"),
            (40801, 15009, "inventory-source-conflict"),
        ):
            balances, sources = _balances(values)
            sources[changed_item] = source
            projector = decompose.Projector(values)
            before = deepcopy((values, own, balances, sources,
                               projector._provider, projector._response))
            with self.subTest(source=source, changed_item=changed_item), self.assertRaisesRegex(ValueError, error):
                projector.apply(tx, own, values, balances, sources)
            self.assertEqual((values, own, balances, sources,
                              projector._provider, projector._response), before)

        balances, sources = _balances(values)
        balances[2] = 0xFFFFFFFF
        projector = decompose.Projector(values)
        before = deepcopy((values, own, balances, sources, projector._provider))
        with self.assertRaisesRegex(ValueError, "inventory-overflow"):
            projector.apply(tx, own, values, balances, sources)
        self.assertEqual((values, own, balances, sources, projector._provider), before)

        # A valid source may have no metadata row yet; the durable wallet source
        # reconstructs the ordinary absolute row on cold render.
        values, own = _values([_row(50, 5, break_level=5)])
        values[17009]["material_list"] = [
            row for row in values[17009]["material_list"] if row["id"] != 41002
        ]
        balances, sources = _balances(values)
        balances.pop(41002, None)
        sources.pop(41002, None)
        tx = decompose.make_transaction(13024, {"equip_id_list": [50]}, NOW)
        projector = decompose.Projector(values)
        rewards = projector.apply(tx, own, values, balances, sources)
        self.assertEqual([row for row in rewards if row["id"] == 41002],
                         [{"id": 41002, "num": 5}])
        projected = h07_gear_rpc.preview_values_with_balances(values, balances, sources)
        self.assertEqual([row for row in projected[17009]["material_list"]
                          if row["id"] == 41002], [{"id": 41002, "num": 5}])

    def test_existing_expired_or_duplicate_refund_rows_reject_atomically(self):
        for mutation, error in (
            (lambda values: values[17009]["material_list"].append(
                {"id": 40801, "num": 10_000, "time_valid": NOW + 3600}),
             "inventory-item-duplicate"),
            (lambda values: next(row for row in values[17009]["material_list"]
                                 if row["id"] == 40801).__setitem__(
                                     "time_valid", NOW + 3600),
             "inventory-item-not-permanent"),
            (lambda values: values[17009].pop("material_list"),
             "refund-source-invalid"),
        ):
            with self.subTest(error=error):
                values, own = _values([_row(51, 5, break_level=5)])
                balances, sources = _balances(values)
                mutation(values)
                tx = decompose.make_transaction(13024, {"equip_id_list": [51]}, NOW)
                projector = decompose.Projector(values)
                before = deepcopy((values, own, balances, sources,
                                   projector._provider, projector._response))
                with self.assertRaisesRegex(ValueError, error):
                    projector.apply(tx, own, values, balances, sources)
                self.assertEqual((values, own, balances, sources,
                                  projector._provider, projector._response), before)

    def test_wire_inventory_deletes_and_absolute_wallet_precede_ack_and_cold_replay(self):
        from test_h07_task_reward_rpc import _values as base_values

        original_modules = h07_gear_rpc.modules()
        if decompose not in original_modules:
            active_modules = (*original_modules, decompose)
        else:
            active_modules = original_modules
        own = deepcopy(base_values()[14009])
        own["hero_info_list"][0]["equip"] = [
            {"pos": index, "equip_id": 0} for index in range(1, 7)
        ]
        own["proposal_list"] = []
        rows = [
            _row(70, 4, exp=250, break_level=2),
            _row(71, 5, exp=625, break_level=5),
            _row(72, 2),
        ]
        values, _ = _values(rows, own)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        with patch.object(h07_gear_rpc, "modules", return_value=active_modules):
            path = Path(temporary.name) / "decompose.json"
            plan = self._plan(path, values)
            connection = self._connection(plan)
            # An earlier equipment transaction and the new decompose operation
            # must replay through the same 13009 provider key.
            for lock in (1, 0):
                result, frames = self._send(connection, 13016,
                                            {"equip_id": 72, "is_lock": lock})
                self.assertEqual(result, {"result": 0})
                self.assertEqual([frame.command for frame in frames], [13017])

            result, frames = self._send(connection, 13024, {"equip_id_list": [71, 70]})
            self.assertEqual(result, {"result": 0, "return_mat_list": [
                {"id": 2, "num": 9_500}, {"id": 40501, "num": 42},
                {"id": 40502, "num": 30}, {"id": 40503, "num": 9},
                {"id": 40504, "num": 24}, {"id": 40801, "num": 2},
                {"id": 40802, "num": 5}, {"id": 40803, "num": 3},
                {"id": 41002, "num": 5},
            ]})
            self.assertEqual([frame.command for frame in frames], [17023, 13025])
            inventory = self.codec.decode("p17_pb.sc_17023", frames[0].body)
            self.assertEqual(inventory["equip_list"], [
                {"equip_id": 70, "prefab_id": rows[0]["prefab_id"], "num": 0},
                {"equip_id": 71, "prefab_id": rows[1]["prefab_id"], "num": 0},
            ])
            absolute = {row["id"]: row["num"] for row in inventory["normal_items"]}
            self.assertEqual(absolute, {
                item: plan._base_balances[item] + amount
                for item, amount in {
                    2: 9_500, 40501: 42, 40502: 30, 40503: 9, 40504: 24,
                    40801: 2, 40802: 5, 40803: 3, 41002: 5,
                }.items()
            })
            self.assertNotIn(13009, [frame.command for frame in frames])
            self.assertNotIn(14007, [frame.command for frame in frames])
            # Switch back to the ordinary equipment projector after deletion.
            # It must start from the current domain state and keep donors gone.
            self.assertEqual(self._send(connection, 13016,
                {"equip_id":72,"is_lock":1})[0], {"result":0})

            def project(candidate_plan):
                overlays = {}
                state = candidate_plan._role_projection(
                    candidate_plan._now(), candidate_plan._settings_store.snapshot(),
                    candidate_plan._base_balances, candidate_plan._base_sources,
                    provider_overlays=overlays,
                )
                return state, overlays

            warm = project(plan)
            remaining = {row["equip_id"] for row in warm[1][13009]["equip_list"]}
            self.assertEqual(remaining, {72})
            self.assertTrue(warm[1][13009]["equip_list"][0]["is_lock"])
            committed = path.read_bytes()
            self.assertEqual(self._send(connection, 13024,
                                        {"equip_id_list": [70]})[0]["result"], 2)
            self.assertEqual(self._send(connection, 13024,
                                        {"equip_id_list": [72]})[0]["result"], 2)
            self.assertEqual(path.read_bytes(), committed)
            self.assertEqual(connection._state, "initialized")
            plan._settings_store.close()

            cold = self._plan(path, values)
            self.assertEqual(project(cold), warm)
            self.assertEqual(path.read_bytes(), committed)
            cold._settings_store.close()


if __name__ == "__main__":
    unittest.main()
