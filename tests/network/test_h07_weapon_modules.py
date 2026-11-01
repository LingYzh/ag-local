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

from v5_server.business import h07_character_growth_rules as growth_rules
from v5_server.business import h07_weapon_modules as modules


_EVIDENCE_PATH = ROOT / "qa" / "h08-contract-completion-20261028" / "modules" / "module-contract-evidence.json"
_CONDITION_MAP_PATH = ROOT / "qa" / "h08-contract-completion-20261028" / "conditions" / "hero-module-condition-map.json"
_INPUT_IDS = frozenset({
    81011, 81013, 81015, 81016, 81017, 81019, 81024, 81026, 81027, 81028,
    81032, 81033, 81035, 81037, 81038, 81039, 81041, 81042, 81048, 81050,
    81052, 81055, 81056, 81058, 81059, 81060, 81066, 81067, 81068, 81070,
    81071, 81072, 81080, 81081, 81084, 81093, 81094, 81096, 81097, 81099,
    81111, 81119, 81127, 81132, 81138, 81139, 81148, 81150, 81156, 81158,
    81184, 81199, 81284,
})


def _values(materials=None):
    if materials is None:
        materials = [
            {"id": 81011, "num": 7},
            {"id": 81013, "num": 10},
            {"id": 41601, "num": 400},
        ]
    return {
        14009: {"sentinel": "hero-provider"},
        17009: {"material_list": deepcopy(materials)},
        15009: {"currency_list": [{"id": 2, "num": 999999}]},
    }


def _wallet(values):
    rows = values[17009]["material_list"]
    return (
        {row["id"]: row["num"] for row in rows},
        {row["id"]: 17009 for row in rows},
    )


def _transaction(items, *, now=100):
    return modules.make_transaction(14118, {"item_list": items}, now)


def _upgrade_transaction(hero_id, *, now=100):
    return modules.make_transaction(14116, {"hero_id": hero_id}, now)


def _module_hero(hero_id=1011, *, level=0, assignment=1, unlock=1):
    return {
        "unlock": unlock,
        "weapon_module_assignment": assignment,
        "clear_times": 100,
        "hero_base_info": {
            "id": hero_id,
            "level": 80,
            "star": 400,
            "weapon_module_level": level,
            "weapon": {"exp": growth_rules.WEAPON_LEVEL_EXP_SUM[59]},
        },
    }


def _upgrade_own(hero_id=1011, *, level=0, assignment=1, unlock=1):
    archives = [
        {"archive_id": ontology_id, "video_list": list(plot_ids)}
        for ontology_id, plot_ids in modules._ONTOLOGY_PLOT_IDS.items()
    ]
    return {
        "hero_info_list": [_module_hero(
            hero_id, level=level, assignment=assignment, unlock=unlock,
        )],
        "archives": archives,
    }


def _upgrade_values(hero_id=1011, *, level=0):
    costs = modules._MODULE_UPGRADE_ROWS[hero_id][0][level]
    materials = {}
    for tier in modules._MODULE_UPGRADE_ROWS[hero_id][0]:
        for item_id, amount in tier:
            if item_id != 2:
                materials[item_id] = materials.get(item_id, 0) + amount
    materials = {item_id: amount + 100 for item_id, amount in materials.items()}
    stage_ids = {
        params[0]
        for condition_type, params in modules._MODULE_CONDITION_RULES.values()
        if condition_type in {1011, 5002}
    }
    return {
        17009: {"material_list": [
            {"id": item_id, "num": amount}
            for item_id, amount in sorted(materials.items())
        ]},
        15009: {"currency_list": [{"id": 2, "num": 1_000_000}]},
        24009: {"user_chapter_list": [
            {"id": stage_id, "clear_times": 1}
            for stage_id in sorted(stage_ids)
        ]},
        51001: {"data_list": [{"id": 51048, "data": 1}]},
    }


def _upgrade_wallet(values):
    balances = {row["id"]: row["num"] for row in values[17009]["material_list"]}
    sources = {item_id: 17009 for item_id in balances}
    for row in values[15009]["currency_list"]:
        balances[row["id"]] = row["num"]
        sources[row["id"]] = 15009
    return balances, sources


def _sync_upgrade_provider(values, balances):
    for row in values[17009]["material_list"]:
        row["num"] = balances.get(row["id"], 0)
    for row in values[15009]["currency_list"]:
        row["num"] = balances.get(row["id"], 0)


class H07WeaponModuleTests(unittest.TestCase):
    def test_contract_metadata_and_evidence_hashes_are_bound(self):
        self.assertEqual(modules.PROVIDER_COMMAND, 14009)
        self.assertEqual(modules.REPLAY_KEY, "weapon_modules")
        self.assertEqual(modules.DEPENDENCY_PROVIDER_COMMANDS, (17009, 15009, 24009, 51001))
        self.assertTrue(modules.RESULT_ONLY_RESPONSE)
        self.assertTrue(modules.NO_TASK_EFFECT)
        self.assertFalse(modules.NOTIFY_HERO)
        self.assertFalse(modules.NOTIFY_PROVIDER)
        self.assertEqual(modules.TRANSACTION_KINDS, {"module_material_resolve", "weapon_module_upgrade"})
        self.assertEqual(modules.TASK_TRANSACTION_KINDS, {"weapon_module_upgrade"})
        self.assertEqual(modules.RPC_SPECS[14116], (
            "weapon_module_upgrade", "p14_pb.cs_14116", "p14_pb.sc_14117",
            {"hero_id"}, set(),
        ))
        self.assertEqual(modules.RPC_SPECS[14118], (
            "module_material_resolve", "p14_pb.cs_14118", "p14_pb.sc_14119",
            {"item_list"}, {"item_list"},
        ))
        action_evidence = modules.RULES_DOCUMENT["opcode_evidence"]["HeroAction.lua"]
        self.assertIn("proto83_pc4_9", action_evidence)
        self.assertIn("proto82_pc10_11", action_evidence)
        self.assertIn("proto80_pc5_20", action_evidence)
        evidence_raw = _EVIDENCE_PATH.read_bytes()
        self.assertEqual(hashlib.sha256(evidence_raw).hexdigest(), modules.RULES_DOCUMENT["evidence_json_sha256"])
        evidence = json.loads(evidence_raw)
        self.assertEqual(set(evidence["module_piece_ids"]), modules._INPUT_ITEM_IDS)
        self.assertEqual(evidence["subtype_constant"]["reverse_gc_index"], 30)
        self.assertEqual(evidence["subtype_constant"]["value"], 617)
        self.assertEqual(evidence["derived_table_sha256"], modules.RULES_DOCUMENT["table_sha256"])
        for name, digests in modules.RULES_DOCUMENT["sources"].items():
            self.assertEqual(digests, {
                "asset_sha256": evidence["source_hashes"][name]["asset_sha256"],
                "trace_sha256": evidence["source_hashes"][name]["trace_sha256"],
            })
        for schema in evidence["rpc_schema"].values():
            self.assertEqual(schema["source_sha256"], modules.RULES_DOCUMENT["rpc"]["response_source_sha256"])
            self.assertEqual(schema["bundle_sha256"], modules.RULES_DOCUMENT["bundle_sha256"])
        self.assertEqual(evidence["rpc_schema"]["p14_pb.cs_14118"]["fields"], [{
            "name": "item_list", "number": 1, "label": "repeated",
            "type": "message", "ref": "item_hrl_pb.item_net_rec",
        }])
        self.assertEqual(evidence["rpc_schema"]["p14_pb.sc_14119"]["fields"], [{
            "name": "result", "number": 1, "label": "required", "type": "uint32", "ref": None,
        }])
        self.assertEqual(evidence["rpc_schema"]["p14_pb.cs_14116"]["fields"], [{
            "name": "hero_id", "number": 1, "label": "required", "type": "uint32", "ref": None,
        }])
        self.assertFalse(modules.RULES_DOCUMENT["module_upgrade"]["official_success_capture"])
        self.assertEqual(
            modules.RULES_DOCUMENT["module_upgrade"]["configuration_indexing"],
            "Lua config arrays are one-based; Python static cost/condition tuples are zero-based, so module level 0 reads Lua row 1 and Python row 0",
        )
        self.assertEqual(
            modules.RULES_DOCUMENT["condition_evidence"]["growth_rules_dependency"]["growth_rules_sha256"],
            modules.growth.RULES_SHA256,
        )
        self.assertEqual(
            modules.RULES_DOCUMENT["condition_evidence"]["growth_rules_dependency"]["base_growth_rules_sha256"],
            modules.growth.BASE_RULES_SHA256,
        )
        condition_raw = _CONDITION_MAP_PATH.read_bytes()
        self.assertEqual(
            hashlib.sha256(condition_raw).hexdigest(),
            modules.RULES_DOCUMENT["condition_evidence"]["condition_map_sha256"],
        )
        condition_evidence = json.loads(condition_raw)
        self.assertEqual(
            condition_evidence["source_sha256"],
            modules.RULES_DOCUMENT["condition_evidence"]["condition_map_sources"],
        )
        numeric_rows = evidence["weapon_module_config"]["numeric_hero_rows"]
        condition_heroes = {
            int(row["hero_id"]): row for row in condition_evidence["heroes"]
        }
        self.assertEqual(set(numeric_rows), {str(hero_id) for hero_id in condition_heroes})
        for hero_id_text, numeric_row in numeric_rows.items():
            hero_id = int(hero_id_text)
            tiers = condition_heroes[hero_id]["tiers"]
            costs = tuple(
                tuple((int(item_id), int(amount)) for item_id, amount in tier)
                for tier in numeric_row["cost"]
            )
            conditions = tuple(
                tuple(int(condition["id"]) for condition in tier)
                for tier in tiers
            )
            config_conditions = tuple(
                tuple(int(condition_id) for condition_id in tier)
                if type(tier) is list else ()
                for tier in numeric_row["condition"]
            )
            self.assertEqual(costs, modules._MODULE_UPGRADE_ROWS[hero_id][0])
            self.assertEqual(conditions, config_conditions)
            self.assertEqual(conditions, modules._MODULE_UPGRADE_ROWS[hero_id][1])
            for tier in tiers:
                for condition in tier:
                    self.assertEqual(
                        modules._MODULE_CONDITION_RULES[condition["id"]],
                        (condition["type"], tuple(condition["params"])),
                    )
        ontology_plots = {
            int(row["ontology_hero_id"]): tuple(
                int(plot_id) for plot_id in row["hero_record_plot_id"]
            )
            for row in condition_evidence["module_type_5001_condition_to_ontology_and_plot_ids"]
        }
        self.assertEqual(ontology_plots, modules._ONTOLOGY_PLOT_IDS)
        self.assertEqual(
            {record[0] for record in modules._MODULE_CONDITION_RULES.values()},
            {1001, 1003, 1004, 1007, 1011, 5001, 5002, 5003},
        )
        canonical = json.dumps(modules.RULES_DOCUMENT, sort_keys=True,
                               separators=(",", ":"), ensure_ascii=True).encode("ascii")
        self.assertEqual(hashlib.sha256(canonical).hexdigest(), modules.RULES_SHA256)

    def test_14116_request_and_intent_use_the_frozen_result_only_shape(self):
        tx = _upgrade_transaction(1011, now=123)
        self.assertEqual(tx, {
            "kind": "weapon_module_upgrade",
            "target_id": 1011,
            "items": [],
            "timestamp": 123,
        })
        for request in (
            {},
            {"hero_id": True},
            {"hero_id": 999999},
            {"hero_id": 1011, "items": []},
        ):
            with self.subTest(request=request):
                self.assertIsNone(modules.make_transaction(14116, request, 123))
        self.assertIsNone(modules.make_transaction(14116, {"hero_id": 1011}, True))
        for invalid in (
            {**tx, "items": [{"id": 81011, "num": 1}]},
            {**tx, "target_id": True},
            {**tx, "timestamp": 0},
            {**tx, "extra": 1},
        ):
            with self.subTest(intent=invalid), self.assertRaises(ValueError):
                modules.validate_intent(invalid)

    def test_14116_preview_uses_current_tier_cost_and_advances_only_the_detached_hero(self):
        projector = modules.Projector()
        for level in range(3):
            own = _upgrade_own(level=level)
            values = _upgrade_values(level=level)
            own_before, values_before = deepcopy(own), deepcopy(values)
            tx = _upgrade_transaction(1011, now=100 + level)
            next_projector, candidate, costs, rewards = projector.preview(tx, own, values)
            expected = {}
            for item_id, amount in modules._MODULE_UPGRADE_ROWS[1011][0][level]:
                expected[item_id] = expected.get(item_id, 0) + amount
            self.assertEqual(costs, expected)
            self.assertEqual(rewards, {})
            self.assertEqual(
                candidate["hero_info_list"][0]["hero_base_info"]["weapon_module_level"],
                level + 1,
            )
            self.assertEqual(own, own_before)
            self.assertEqual(values, values_before)
            self.assertIsNot(next_projector, projector)
        for level in (3, 4):
            with self.subTest(level=level), self.assertRaises(ValueError):
                projector.preview(
                    _upgrade_transaction(1011),
                    _upgrade_own(level=level),
                    _upgrade_values(level=2),
                )

    def test_each_frozen_condition_type_obeys_its_raw_consumer_boundary(self):
        representatives = {}
        for hero_id, (_costs, tiers) in modules._MODULE_UPGRADE_ROWS.items():
            for tier in tiers:
                for condition_id in tier:
                    condition_type, params = modules._MODULE_CONDITION_RULES[condition_id]
                    representatives.setdefault(condition_type, (hero_id, condition_id, params))

        self.assertEqual(set(representatives), {1001, 1003, 1004, 1007, 1011, 5001, 5002, 5003})
        for condition_type, (hero_id, condition_id, params) in representatives.items():
            own = _upgrade_own(hero_id)
            hero_row = own["hero_info_list"][0]
            base = hero_row["hero_base_info"]
            values = _upgrade_values(hero_id)
            threshold = params[0]
            with self.subTest(condition_type=condition_type, condition_id=condition_id):
                if condition_type == 1001:
                    base["level"] = threshold - 1
                    self.assertFalse(modules._condition_reached(condition_id, hero_row, base, own, values))
                    base["level"] = threshold
                elif condition_type == 1003:
                    base["star"] = threshold * 100 - 1
                    self.assertFalse(modules._condition_reached(condition_id, hero_row, base, own, values))
                    base["star"] = threshold * 100
                elif condition_type == 1004:
                    hero_row["clear_times"] = threshold - 1
                    self.assertFalse(modules._condition_reached(condition_id, hero_row, base, own, values))
                    hero_row["clear_times"] = threshold
                elif condition_type == 1007:
                    base["weapon"]["exp"] = growth_rules.WEAPON_LEVEL_EXP_SUM[threshold - 2]
                    self.assertFalse(modules._condition_reached(condition_id, hero_row, base, own, values))
                    base["weapon"]["exp"] = growth_rules.WEAPON_LEVEL_EXP_SUM[threshold - 1]
                elif condition_type == 5001:
                    ontology_id = params[0]
                    archive = next(row for row in own["archives"] if row["archive_id"] == ontology_id)
                    archive["video_list"].pop()
                    self.assertFalse(modules._condition_reached(condition_id, hero_row, base, own, values))
                    archive["video_list"] = list(modules._ONTOLOGY_PLOT_IDS[ontology_id])
                elif condition_type in {1011, 5002}:
                    stage_id = params[0]
                    stage = next(row for row in values[24009]["user_chapter_list"] if row["id"] == stage_id)
                    stage["clear_times"] = 0
                    self.assertFalse(modules._condition_reached(condition_id, hero_row, base, own, values))
                    stage["clear_times"] = 1
                elif condition_type == 5003:
                    history = next(row for row in values[51001]["data_list"] if row["id"] == condition_id)
                    history["data"] = params[2] - 1
                    self.assertFalse(modules._condition_reached(condition_id, hero_row, base, own, values))
                    history["data"] = params[2]
                self.assertTrue(modules._condition_reached(condition_id, hero_row, base, own, values))

    def test_14116_apply_spends_exact_costs_and_commits_only_after_validation(self):
        own = _upgrade_own()
        values = _upgrade_values()
        balances, sources = _upgrade_wallet(values)
        own_before, values_before = deepcopy(own), deepcopy(values)
        costs = {}
        for item_id, amount in modules._MODULE_UPGRADE_ROWS[1011][0][0]:
            costs[item_id] = costs.get(item_id, 0) + amount
        wallet_before = deepcopy(balances), deepcopy(sources)
        result = modules.Projector().apply(
            _upgrade_transaction(1011), own, values, balances, sources,
        )
        self.assertEqual(result, [])
        self.assertEqual(own["hero_info_list"][0]["hero_base_info"]["weapon_module_level"], 1)
        for item_id, amount in costs.items():
            self.assertEqual(balances[item_id], wallet_before[0][item_id] - amount)
            self.assertEqual(sources[item_id], 15009 if item_id == 2 else 17009)
        self.assertEqual(values, values_before)
        self.assertEqual(own["archives"], own_before["archives"])
        self.assertEqual(own["hero_info_list"][0]["weapon_module_assignment"], 1)
        self.assertEqual(own["hero_info_list"][0]["clear_times"], 100)
        self.assertEqual(own["hero_info_list"][0]["hero_base_info"]["id"], 1011)

        cases = []
        locked = _upgrade_own(unlock=0)
        cases.append((locked, values, balances, sources))
        unassigned = _upgrade_own(assignment=0)
        cases.append((unassigned, values, balances, sources))
        unmet = _upgrade_own()
        unmet["hero_info_list"][0]["hero_base_info"]["weapon"]["exp"] = 0
        cases.append((unmet, values, balances, sources))
        for bad_own, bad_values, bad_balances, bad_sources in cases:
            bad_own, bad_values = deepcopy(bad_own), deepcopy(bad_values)
            bad_balances, bad_sources = deepcopy(bad_balances), deepcopy(bad_sources)
            before = deepcopy((bad_own, bad_values, bad_balances, bad_sources))
            with self.assertRaises(ValueError):
                modules.Projector().apply(
                    _upgrade_transaction(1011), bad_own, bad_values,
                    bad_balances, bad_sources,
                )
            self.assertEqual((bad_own, bad_values, bad_balances, bad_sources), before)

    def test_14116_two_tier_apply_replays_cold_to_the_same_own_and_wallet(self):
        initial = (
            _upgrade_own(level=0),
            _upgrade_values(level=0),
        )
        start_balances, start_sources = _upgrade_wallet(initial[1])
        intents = [_upgrade_transaction(1011, now=100), _upgrade_transaction(1011, now=101)]

        def replay(seed):
            own, values = deepcopy(seed[0]), deepcopy(seed[1])
            balances, sources = _upgrade_wallet(values)
            for intent in intents:
                modules.Projector().apply(intent, own, values, balances, sources)
                _sync_upgrade_provider(values, balances)
            return own, values, balances, sources

        first = replay(initial)
        cold = replay(initial)
        self.assertEqual(first, cold)
        self.assertEqual(first[0]["hero_info_list"][0]["hero_base_info"]["weapon_module_level"], 2)
        total_costs = {}
        for level in (0, 1):
            for item_id, amount in modules._MODULE_UPGRADE_ROWS[1011][0][level]:
                total_costs[item_id] = total_costs.get(item_id, 0) + amount
        for item_id, amount in total_costs.items():
            self.assertEqual(first[2][item_id], start_balances[item_id] - amount)
        self.assertEqual(
            {row["id"]: row["num"] for row in first[1][17009]["material_list"]},
            {item_id: value for item_id, value in first[2].items() if item_id != 2},
        )
        self.assertEqual(first[1][15009]["currency_list"], [{"id": 2, "num": first[2][2]}])
        for item_id in set(start_balances) - {2}:
            self.assertEqual(first[3][item_id], start_sources[item_id])
        self.assertEqual(first[3][2], 15009)

    def test_task_projection_uses_real_costs_but_skips_external_gates_and_stops_at_three(self):
        own = _upgrade_own()
        own["hero_info_list"][0]["hero_base_info"].update(level=1, star=0)
        own["hero_info_list"][0]["hero_base_info"]["weapon"]["exp"] = 0
        values = {}
        before = deepcopy((own, values))
        for level in range(3):
            _projector, own, costs, rewards = modules.Projector().preview_for_tasks(
                _upgrade_transaction(1011, now=100 + level), own, values,
            )
            expected = {}
            for item_id, amount in modules._MODULE_UPGRADE_ROWS[1011][0][level]:
                expected[item_id] = expected.get(item_id, 0) + amount
            self.assertEqual(costs, expected)
            self.assertEqual(rewards, {})
            self.assertEqual(own["hero_info_list"][0]["hero_base_info"]["weapon_module_level"], level + 1)
        self.assertEqual(values, before[1])
        with self.assertRaises(ValueError):
            modules.Projector().preview_for_tasks(
                _upgrade_transaction(1011, now=104), own, values,
            )

    def test_allowed_targets_are_static_capabilities_not_dynamic_eligibility(self):
        all_heroes = [
            _module_hero(hero_id, level=3, assignment=0, unlock=0)
            for hero_id in sorted(modules._MODULE_UPGRADE_ROWS)
        ]
        targets = modules.allowed_targets({14009: {"hero_info_list": all_heroes}})
        self.assertEqual(targets, {
            "weapon_module_upgrade": set(modules._MODULE_UPGRADE_ROWS),
        })

    def test_14116_apply_rejects_timed_cost_rows_and_bad_wallet_sources_atomically(self):
        for mode in ("timed", "source", "insufficient"):
            values = _upgrade_values()
            own = _upgrade_own()
            balances, sources = _upgrade_wallet(values)
            cost_id = next(
                item_id for item_id, _amount in modules._MODULE_UPGRADE_ROWS[1011][0][0]
                if item_id != 2
            )
            if mode == "timed":
                next(row for row in values[17009]["material_list"] if row["id"] == cost_id)["time_valid"] = 1
            elif mode == "source":
                sources[cost_id] = 15009
            else:
                balances[cost_id] = 0
                next(row for row in values[17009]["material_list"] if row["id"] == cost_id)["num"] = 0
            before = deepcopy((own, values, balances, sources))
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                modules.Projector().apply(
                    _upgrade_transaction(1011), own, values, balances, sources,
                )
            self.assertEqual((own, values, balances, sources), before)

    def test_input_allowlist_is_exactly_frozen_module_piece_set(self):
        self.assertEqual(modules._INPUT_ITEM_IDS, _INPUT_IDS)
        self.assertEqual(len(_INPUT_IDS), 53)
        self.assertEqual(modules.RULES_DOCUMENT["input_rules"]["item_type"], 6)
        self.assertEqual(modules.RULES_DOCUMENT["input_rules"]["item_sub_type"], 617)

    def test_make_transaction_sorts_rows_and_derives_only_server_refund(self):
        tx = _transaction([{"id": 81013, "num": 3}, {"id": 81011, "num": 2}])
        self.assertEqual(tx, {
            "kind": "module_material_resolve",
            "target_id": 1,
            "items": [{"id": 81011, "num": 2}, {"id": 81013, "num": 3}],
            "timestamp": 100,
        })
        self.assertNotIn("reward", tx)
        self.assertNotIn("reward_item_list", tx)
        self.assertEqual(modules._refund_amount(tx["items"]), 20)

    def test_request_shape_empty_unknown_duplicate_zero_bool_and_output_reentry_reject(self):
        bad_requests = [
            (14118, {"item_list": []}, 100),
            (14118, {"item_list": [{"id": 70001, "num": 1}]}, 100),
            (14118, {"item_list": [{"id": 81011, "num": 1}, {"id": 81011, "num": 1}]}, 100),
            (14118, {"item_list": [{"id": 81011, "num": 0}]}, 100),
            (14118, {"item_list": [{"id": True, "num": 1}]}, 100),
            (14118, {"item_list": [{"id": 41601, "num": 1}]}, 100),
            (14118, {"item_list": [{"id": 81011, "num": 1}], "reward": 4}, 100),
            (True, {"item_list": [{"id": 81011, "num": 1}]}, 100),
            (14118, {"item_list": [{"id": 81011, "num": 1}]}, True),
        ]
        for command, request, now in bad_requests:
            with self.subTest(request=request, command=command, now=now):
                self.assertIsNone(modules.make_transaction(command, request, now))

    def test_request_and_intent_reject_total_and_refund_overflow(self):
        self.assertIsNone(_transaction([{"id": 81011, "num": modules.UINT32_MAX}]))
        self.assertIsNone(_transaction([{"id": 81011, "num": modules.UINT32_MAX // 4 + 1}]))
        tx = _transaction([{"id": 81011, "num": 1}, {"id": 81013, "num": 1}])
        malformed = deepcopy(tx)
        malformed["items"].reverse()
        with self.assertRaises(ValueError):
            modules.validate_intent(malformed)
        malformed = deepcopy(tx)
        malformed["reward"] = {"id": 41601, "num": 4}
        with self.assertRaises(ValueError):
            modules.validate_intent(malformed)
        malformed = deepcopy(tx)
        malformed["target_id"] = 41601
        with self.assertRaises(ValueError):
            modules.validate_intent(malformed)

    def test_preview_returns_deep_candidate_and_validated_cost_and_refund_without_mutation(self):
        values = _values()
        own = {"hero_info_list": [{"sentinel": [1]}]}
        before_values, before_own = deepcopy(values), deepcopy(own)
        projector = modules.Projector(values)
        tx = _transaction([{"id": 81011, "num": 2}, {"id": 81013, "num": 3}])
        trial, candidate_own, costs, rewards = projector.preview(tx, own, values)
        self.assertIsNot(trial, projector)
        self.assertEqual(candidate_own, own)
        self.assertIsNot(candidate_own, own)
        self.assertEqual(costs, {81011: 2, 81013: 3})
        self.assertEqual(rewards, {41601: 20})
        candidate_own["hero_info_list"][0]["sentinel"].append(2)
        self.assertEqual(own, before_own)
        self.assertEqual(values, before_values)
        self.assertIsNone(projector._provider)

    def test_apply_consumes_permanent_17009_stacks_and_credits_four_per_unit(self):
        values = _values()
        own = {"hero_info_list": [{"id": 1084}]}
        balances, sources = _wallet(values)
        before_values, before_own = deepcopy(values), deepcopy(own)
        projector = modules.Projector(values)
        tx = _transaction([{"id": 81013, "num": 3}, {"id": 81011, "num": 2}])
        rewards = projector.apply(tx, own, values, balances, sources)
        self.assertEqual(rewards, [{"id": 41601, "num": 20}])
        self.assertEqual(balances, {81011: 5, 81013: 7, 41601: 420})
        self.assertEqual(sources, {81011: 17009, 81013: 17009, 41601: 17009})
        self.assertEqual(values, before_values)
        self.assertEqual(own, before_own)
        self.assertIsNone(projector._provider)

    def test_render_and_replay_leave_own_provider_overlay_unchanged(self):
        projector = modules.Projector()
        values = {14009: {"hero_info_list": [{"id": 1084}]}}
        before = deepcopy(values)
        self.assertIs(projector.render_into(values), values)
        self.assertEqual(values, before)
        self.assertIs(projector.replay_into(values), values)
        self.assertEqual(values, before)
        self.assertIsNone(projector._provider)
        with self.assertRaises(ValueError):
            projector.render_into([])
        with self.assertRaises(ValueError):
            projector.replay_into(None)

    def test_expired_input_and_expired_output_reject_before_publication(self):
        tx = _transaction([{"id": 81011, "num": 1}])
        for materials in (
            [{"id": 81011, "num": 2, "time_valid": 1}, {"id": 41601, "num": 5}],
            [{"id": 81011, "num": 2}, {"id": 41601, "num": 5, "time_valid": 10}],
        ):
            values = _values(materials)
            own = {"unchanged": True}
            balances, sources = _wallet(values)
            snapshot = (deepcopy(values), deepcopy(own), deepcopy(balances), deepcopy(sources))
            with self.subTest(materials=materials), self.assertRaises(ValueError):
                modules.Projector().apply(tx, own, values, balances, sources)
            self.assertEqual((values, own, balances, sources), snapshot)

    def test_empty_unknown_insufficient_and_malformed_inventory_reject(self):
        tx = _transaction([{"id": 81011, "num": 2}])
        cases = [
            ([], "material-provider-missing-or-invalid"),
            ([{"id": 81011, "num": 1}], "input-insufficient"),
            ([{"id": 81011, "num": 4}, {"id": 81011, "num": 4}], "material-row-invalid"),
            ([{"id": 70001, "num": 5}], "material-missing"),
        ]
        for materials, _expected_reason in cases:
            values = _values(materials)
            own = {"unchanged": True}
            balances, sources = _wallet(values)
            snapshot = (deepcopy(values), deepcopy(own), deepcopy(balances), deepcopy(sources))
            with self.subTest(materials=materials), self.assertRaises(ValueError):
                modules.Projector().apply(tx, own, values, balances, sources)
            self.assertEqual((values, own, balances, sources), snapshot)

    def test_wallet_source_conflict_provider_conflict_and_missing_wallet_reject_atomically(self):
        values = _values()
        own = {"stable": [1]}
        tx = _transaction([{"id": 81011, "num": 1}])
        cases = [
            ({81011: 7, 81013: 10, 41601: 400}, {81011: 15009, 81013: 17009, 41601: 17009}),
            ({81011: 6, 81013: 10, 41601: 400}, {81011: 17009, 81013: 17009, 41601: 17009}),
            ({81013: 10, 41601: 400}, {81013: 17009, 41601: 17009}),
            ({81011: 7, 81013: 10, 41601: 400}, {81011: 17009, 81013: 17009, 41601: 15009}),
        ]
        for balances, sources in cases:
            original_balances, original_sources = deepcopy(balances), deepcopy(sources)
            snapshot = (deepcopy(values), deepcopy(own))
            with self.subTest(balances=balances, sources=sources), self.assertRaises(ValueError):
                modules.Projector().apply(tx, own, values, balances, sources)
            self.assertEqual((values, own), snapshot)
            self.assertEqual(balances, original_balances)
            self.assertEqual(sources, original_sources)

    def test_output_wallet_overflow_and_same_wallet_maps_reject_atomically(self):
        values = _values([
            {"id": 81011, "num": 1},
            {"id": 41601, "num": modules.UINT32_MAX - 3},
        ])
        own = {"stable": True}
        balances, sources = _wallet(values)
        tx = _transaction([{"id": 81011, "num": 1}])
        snapshot = (deepcopy(values), deepcopy(own), deepcopy(balances), deepcopy(sources))
        with self.assertRaises(ValueError):
            modules.Projector().apply(tx, own, values, balances, sources)
        self.assertEqual((values, own, balances, sources), snapshot)

        same_map = {81011: 1, 41601: 0}
        before = deepcopy(same_map)
        with self.assertRaises(ValueError):
            modules.Projector().apply(tx, own, _values(), same_map, same_map)
        self.assertEqual(same_map, before)

    def test_allowed_targets_requires_owned_hero_and_material_provider(self):
        values = _values()
        self.assertEqual(modules.allowed_targets(values), {"module_material_resolve": {1}})
        self.assertEqual(modules.allowed_targets({17009: values[17009]}), {})
        self.assertEqual(modules.allowed_targets({14009: {}, 17009: {"material_list": []}}),
                         {"module_material_resolve": {1}})
        self.assertEqual(modules.allowed_targets({
            14009: {}, 17009: {"material_list": [{"id": True, "num": 1}]},
        }), {})

    def test_timed_inventory_schema_requires_non_boolean_uint(self):
        for time_valid in (True, -1, 1.0, "0"):
            values = _values([{"id": 81011, "num": 1, "time_valid": time_valid}])
            with self.subTest(time_valid=time_valid), self.assertRaises(ValueError):
                modules.Projector().preview(
                    _transaction([{"id": 81011, "num": 1}]), {}, values,
                )


if __name__ == "__main__":
    unittest.main()
