from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h07_task_rewards
from v5_server.business import h07_gear_rpc
from v5_server.business import h08_achievement_rules
from v5_server.business import h08_race_collect as race_collect
from v5_server.business import h08_race_collect_rules as race_rules


NOW = 1_798_000_000
PROGRESSION = ROOT / "qa" / "h08-offline-completion-20261028" / "progression"
COLLECT_CFG = PROGRESSION / "contract-tables" / "CollectHeroRaceCfg.lua.json"
HERO_CFG = PROGRESSION / "contract-tables" / "HeroCfg.lua.json"


def _values(*, claimed: dict[int, list[int]] | None = None) -> dict:
    claimed = ({1: [3, 6, 9], 2: [3, 6, 9], 3: [3, 6],
                4: [3, 6], 5: [3, 6, 9], 9: [3, 6]}
               if claimed is None else claimed)
    rows = [
        {"race_type": race, "cnt_list": list(counts),
         **({"row_meta": {"keep": race}} if race == 4 else {})}
        for race, counts in claimed.items()
    ]
    rows.append({"race_type": 777, "cnt_list": [99], "future_field": "preserve"})
    return {
        52025: {"hero_race_collect": rows, "provider_meta": {"version": 8}},
        15009: {"currency_list": [
            {"id": 1, "num": 100, "time_valid": 0},
            {"id": 2, "num": 10_000, "time_valid": 0},
        ]},
        17009: {"material_list": [{"id": 40103, "num": 4}]},
    }


def _own(counts: dict[int, int], *, locked_race1: int = 0) -> dict:
    ids_by_race: dict[int, list[int]] = {}
    for hero_id, race in race_rules.HERO_RACE.items():
        ids_by_race.setdefault(race, []).append(hero_id)
    rows = []
    for race, amount in counts.items():
        rows.extend({"unlock": 1, "hero_base_info": {"id": hero_id}}
                    for hero_id in ids_by_race[race][:amount])
    if locked_race1:
        rows.extend({"unlock": 0, "hero_base_info": {"id": hero_id}}
                    for hero_id in ids_by_race[1][:locked_race1])
    return {"hero_info_list": rows}


def _tx(request: dict):
    return race_collect.make_transaction(52022, request, NOW)


def _balances():
    return ({1: 100, 2: 10_000, 40103: 4},
            {1: 15009, 2: 15009, 40103: 17009})


class RaceCollectRuleTests(unittest.TestCase):
    def test_frozen_rows_match_all_19_configured_thresholds_and_rewards(self):
        collect = json.loads(COLLECT_CFG.read_text(encoding="utf-8"))
        configured = {}
        for key, row in collect.items():
            if not key.isdecimal() or type(row) is not dict or "hero_race" not in row:
                continue
            configured.setdefault(row["hero_race"], {})[row["need"]] = tuple(
                (row["reward"][str(order)]["1"], row["reward"][str(order)]["2"])
                for order in sorted(int(key) for key in row["reward"])
            )
        self.assertEqual(configured, race_rules.REWARDS)
        self.assertEqual(sum(map(len, configured.values())), 19)
        self.assertEqual(sorted(configured[4]), [3, 6, 9])
        self.assertNotIn(12, configured[4])
        self.assertEqual(race_rules.MAX_BATCH_CLAIMS, 19)

        hero_cfg = json.loads(HERO_CFG.read_text(encoding="utf-8"))
        expected_races = {
            row["id"]: row["race"]
            for key, row in hero_cfg.items()
            if key.isdecimal() and type(row) is dict and "race" in row
        }
        self.assertEqual(expected_races, race_rules.HERO_RACE)
        self.assertEqual(race_rules.HERO_RACE, h08_achievement_rules.HERO_RACE)
        self.assertEqual(race_rules.ITEM_SOURCES,
                         {item_id: h07_task_rewards.ITEM_SOURCES[item_id]
                          for item_id in (1, 2, 40103)})

    def test_source_hashes_and_rpc_envelope_are_pinned(self):
        cfg_bytes = COLLECT_CFG.read_bytes()
        self.assertEqual(hashlib.sha256(cfg_bytes).hexdigest(),
                         "7301017f8aba92d2eda8268dabd45d44fc58250fefb2f24301ac10c75b0ca217")
        self.assertEqual(race_collect.PROVIDER_COMMAND, 52025)
        self.assertEqual(race_collect.Projector.PROVIDER_COMMAND, 52025)
        self.assertEqual(race_collect.DEPENDENCY_PROVIDER_COMMANDS, (14009,))
        self.assertEqual(race_collect.RPC_SPECS[52022][1:3],
                         ("p52_pb.cs_52022", "p52_pb.sc_52023"))
        self.assertTrue(race_collect.RESULT_ONLY_RESPONSE is False)
        self.assertFalse(race_collect.NOTIFY_PROVIDER)
        self.assertFalse(race_collect.NOTIFY_HERO)

    def test_actual_cnt_threshold_is_used_and_unlocks_ignore_locked_heroes(self):
        request = {"collect_info_list": [{"race_type": 3, "cnt_list": [9]}]}
        self.assertIsNone(_tx({"collect_info_list": [{"race_type": 4, "cnt_list": [12]}]}))
        tx = _tx(request)
        self.assertIsNotNone(tx)
        values = _values()
        own = _own({3: 8}, locked_race1=12)
        balances, sources = _balances()
        projector = race_collect.Projector(values)
        before = deepcopy((values, own, balances, sources))

        with self.assertRaisesRegex(ValueError, "heroes-insufficient"):
            projector.apply(tx, own, values, balances, sources)
        self.assertEqual((values, own, balances, sources), before)

        ordinal_request = {"collect_info_list": [{"race_type": 3, "cnt_list": [3]}]}
        ordinal_tx = _tx(ordinal_request)
        before = deepcopy((values, own, balances, sources, projector._provider))
        with self.assertRaisesRegex(ValueError, "already-claimed"):
            projector.apply(ordinal_tx, own, values, balances, sources)
        self.assertEqual((values, own, balances, sources, projector._provider), before)

        own = _own({3: 9}, locked_race1=12)
        rewards = projector.apply(tx, own, values, balances, sources)
        self.assertEqual(rewards, [{"id": 1, "num": 30}, {"id": 40103, "num": 1},
                                   {"id": 2, "num": 1000}])
        self.assertEqual(balances, {1: 130, 2: 11_000, 40103: 5})
        self.assertEqual(sources, {1: 15009, 2: 15009, 40103: 17009})
        rendered = {}
        projector.render_into(rendered)
        rendered_rows = {row["race_type"]: row
                         for row in rendered[52025]["hero_race_collect"]}
        self.assertEqual(rendered_rows[3]["cnt_list"], [3, 6, 9])
        self.assertEqual(rendered[52025]["provider_meta"], {"version": 8})
        self.assertEqual(rendered[52025]["hero_race_collect"][-1],
                         {"race_type": 777, "cnt_list": [99], "future_field": "preserve"})
        self.assertEqual(rendered_rows[4]["row_meta"], {"keep": 4})

    def test_successful_batch_returns_each_configured_reward_and_updates_claims(self):
        values = _values()
        request = {"collect_info_list": [
            {"race_type": 3, "cnt_list": [9]},
            {"race_type": 4, "cnt_list": [9]},
        ]}
        tx = _tx(request)
        own = _own({3: 9, 4: 9})
        balances, sources = _balances()
        projector = race_collect.Projector(values)
        rewards = projector.apply(tx, own, values, balances, sources)
        self.assertEqual(rewards, [
            {"id": 1, "num": 30}, {"id": 40103, "num": 1}, {"id": 2, "num": 1000},
            {"id": 1, "num": 30}, {"id": 40103, "num": 1}, {"id": 2, "num": 1000},
        ])
        self.assertEqual(balances, {1: 160, 2: 12_000, 40103: 6})
        rendered = {}
        projector.render_into(rendered)
        rows = {row["race_type"]: row["cnt_list"]
                for row in rendered[52025]["hero_race_collect"]}
        self.assertEqual(rows[3], [3, 6, 9])
        self.assertEqual(rows[4], [3, 6, 9])
        self.assertTrue(race_collect.validate_response(52022, request,
                                                       {"result": 0, "item_list": rewards}))

    def test_invalid_duplicate_claimed_or_unqualified_batch_is_atomic(self):
        invalid_requests = [
            {"collect_info_list": [
                {"race_type": 3, "cnt_list": [9]},
                {"race_type": 3, "cnt_list": [9]},
            ]},
            {"collect_info_list": [{"race_type": 3, "cnt_list": [9, 9]}]},
        ]
        for request in invalid_requests:
            with self.subTest(request=request):
                self.assertIsNone(_tx(request))

        for request, own, error in [
            ({"collect_info_list": [{"race_type": 5, "cnt_list": [3]}]},
             _own({5: 9}), "already-claimed"),
            ({"collect_info_list": [
                {"race_type": 3, "cnt_list": [9]},
                {"race_type": 4, "cnt_list": [9]},
            ]}, _own({3: 9, 4: 8}), "heroes-insufficient"),
        ]:
            values = _values()
            balances, sources = _balances()
            projector = race_collect.Projector(values)
            before = deepcopy((values, own, balances, sources, projector._provider,
                               projector._response))
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                projector.apply(_tx(request), own, values, balances, sources)
            self.assertEqual((values, own, balances, sources, projector._provider,
                              projector._response), before)

    def test_provider_is_authoritative_and_missing_state_is_never_synthesized(self):
        tx = _tx({"collect_info_list": [{"race_type": 3, "cnt_list": [9]}]})
        own = _own({3: 9})
        balances, sources = _balances()
        projector = race_collect.Projector({15009: {}, 17009: {}})
        self.assertEqual(race_collect.allowed_targets({}), {"race_collect_reward": set()})
        with self.assertRaisesRegex(ValueError, "authoritative-provider-missing"):
            projector.apply(tx, own, {15009: {}, 17009: {}}, balances, sources)
        self.assertIsNone(projector._provider)

    def test_inventory_source_conflict_and_uint32_overflow_are_atomic(self):
        tx = _tx({"collect_info_list": [{"race_type": 3, "cnt_list": [9]}]})
        own = _own({3: 9})
        cases = [
            ({1: 100, 2: 10_000, 40103: 4}, {1: 17009, 2: 15009, 40103: 17009},
             "inventory-source-conflict"),
            ({1: 0xFFFFFFFF, 2: 10_000, 40103: 4},
             {1: 15009, 2: 15009, 40103: 17009}, "inventory-overflow"),
        ]
        for initial_balances, initial_sources, error in cases:
            values = _values()
            balances, sources = deepcopy(initial_balances), deepcopy(initial_sources)
            projector = race_collect.Projector(values)
            before = deepcopy((values, own, balances, sources, projector._provider))
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                projector.apply(tx, own, values, balances, sources)
            self.assertEqual((values, own, balances, sources, projector._provider), before)

    def test_inventory_rows_must_be_unique_and_permanent_missing_rows_render_from_wallet(self):
        tx = _tx({"collect_info_list": [{"race_type": 3, "cnt_list": [9]}]})
        own = _own({3: 9})
        invalid_values = []
        expired = _values()
        expired[15009]["currency_list"][0]["time_valid"] = 123
        invalid_values.append((expired, "inventory-item-not-permanent"))

        duplicate_currency = _values()
        duplicate_currency[15009]["currency_list"].append(
            deepcopy(duplicate_currency[15009]["currency_list"][0]))
        invalid_values.append((duplicate_currency, "inventory-item-duplicate"))

        duplicate_material = _values()
        duplicate_material[17009]["material_list"].append(
            deepcopy(duplicate_material[17009]["material_list"][0]))
        invalid_values.append((duplicate_material, "inventory-item-duplicate"))

        expired_material = _values()
        expired_material[17009]["material_list"][0]["time_valid"] = 123
        invalid_values.append((expired_material, "inventory-item-not-permanent"))

        for values, error in invalid_values:
            balances, sources = _balances()
            projector = race_collect.Projector(values)
            before = deepcopy((values, own, balances, sources, projector._provider,
                               projector._response))
            with self.subTest(error=error, values=values), self.assertRaisesRegex(ValueError, error):
                projector.apply(tx, own, values, balances, sources)
            self.assertEqual((values, own, balances, sources, projector._provider,
                              projector._response), before)

        for item_id in (1, 2):
            values = _values()
            values[15009]["currency_list"] = [
                row for row in values[15009]["currency_list"] if row["id"] != item_id
            ]
            balances, sources = _balances()
            projector = race_collect.Projector(values)
            projector.apply(tx, own, values, balances, sources)
            projected = h07_gear_rpc.preview_values_with_balances(values, balances, sources)
            currency_rows = projected[15009]["currency_list"]
            self.assertEqual([row for row in currency_rows if row["id"] == item_id], [
                {"id": item_id, "num": balances[item_id]},
            ])

        values = _values()
        values[17009]["material_list"] = []
        balances, sources = _balances()
        projector = race_collect.Projector(values)
        projector.apply(tx, own, values, balances, sources)
        projected = h07_gear_rpc.preview_values_with_balances(values, balances, sources)
        material_rows = projected[17009]["material_list"]
        self.assertEqual([row for row in material_rows if row["id"] == 40103],
                         [{"id": 40103, "num": 5}])

    def test_wallet_source_shape_and_provider_replay_are_checked(self):
        tx = _tx({"collect_info_list": [{"race_type": 3, "cnt_list": [9]}]})
        own = _own({3: 9})
        invalid_wallets = [
            ({1: 100, 2: 10_000, 40103: 4}, {2: 15009, 40103: 17009},
             "inventory-source-missing"),
            ({1: 100, 2: 10_000, 40103: 4},
             {1: 15009, 2: 15009, 40103: 15009}, "inventory-source-conflict"),
        ]
        for initial_balances, initial_sources, error in invalid_wallets:
            values = _values()
            balances, sources = deepcopy(initial_balances), deepcopy(initial_sources)
            projector = race_collect.Projector(values)
            before = deepcopy((values, own, balances, sources, projector._provider,
                               projector._response))
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                projector.apply(tx, own, values, balances, sources)
            self.assertEqual((values, own, balances, sources, projector._provider,
                              projector._response), before)

        values = _values()
        balances, sources = _balances()
        projector = race_collect.Projector(values)
        before_values = deepcopy(values)
        projector.apply(tx, own, values, balances, sources)
        replayed = h07_gear_rpc.replay_provider_values(values, {52025: projector})
        replay_rows = {row["race_type"]: row
                       for row in replayed[52025]["hero_race_collect"]}
        self.assertEqual(replay_rows[3]["cnt_list"], [3, 6, 9])
        self.assertEqual(values, before_values)

    def test_request_and_provider_metadata_and_response_shapes_are_strict(self):
        values = _values()
        self.assertEqual(race_collect.allowed_targets(values), {"race_collect_reward": {1}})
        self.assertIsNone(_tx({"collect_info_list": []}))
        self.assertIsNone(_tx({"collect_info_list": [{"race_type": 42, "cnt_list": [3]}]}))
        self.assertFalse(race_collect.validate_response(52022,
                                                       {"collect_info_list": []},
                                                       {"result": 0, "item_list": []}))
        self.assertEqual(race_collect.failure_response(52022, {}, 2),
                         {"result": 2, "item_list": []})

        malformed = deepcopy(values)
        malformed[52025]["hero_race_collect"].append(
            {"race_type": 4, "cnt_list": [12]})
        with self.assertRaisesRegex(ValueError, "provider-row-invalid"):
            race_collect.Projector(malformed).preview(
                _tx({"collect_info_list": [{"race_type": 3, "cnt_list": [9]}]}),
                _own({3: 9}), malformed,
            )


if __name__ == "__main__":
    unittest.main()

